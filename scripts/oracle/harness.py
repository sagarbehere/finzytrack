#!/usr/bin/env python3
"""Differential-oracle harness (ADR-0014): apply an intent with the legacy app on a copy, compare its change with
the intended change, and tag every divergence.

Each case runs in a fresh data root (a copy of --ledger-dir plus a seeded legacy config) with its own legacy
process, so no state leaks between cases. The source folder is only read (INV-24). Each case is compared twice:
the parsed entries per file, and Beancount's booked result against the intended ledger booked by Beancount
(`classify.booked`, BL-0275; one more booking of the source's parse per case, and one of the legacy's result with
its tagged classes' causes undone when the two differ or the write brings new Beancount errors: ADR-0014 amendments
of 2026-11-16 and 2026-11-28). Reports carry entry text
only for repo corpora and generated ledgers; for anything else (a copy of a real ledger, T-local) they carry counts,
classes and case IDs only (the booked divergences as a count per check, and the causes undone as a count per class:
no amount, account or lot). A
--ledger-dir that is not a repo corpus must be inside the T-local folder named by FT_LOCAL_TIER_DIR (PROCESS.md
§8; copies.refuse_local_tier_source).

Usage (from the repo root):
    uv run --project scripts/oracle python scripts/oracle/harness.py --demo [--per-mutator 5]
    uv run --project scripts/oracle python scripts/oracle/harness.py --ledger-dir DIR --root-file main.beancount \\
        [--cases cases.json | --per-mutator N] [--mutator balance_add] [--report out.json] [--port 18960]

A case is {"id", "mutator": "update_transaction" | "rename_account" | "import_append" | "balance_add", "params": {...}}:
update_transaction {"txn_id", "entry"}, rename_account {"old", "new"}, import_append {"entries": [...]},
balance_add {"account", "date" (the check's own date), "amount", "currency", "pad_from" (or null)} (S2001).
`--mutator NAME` (repeatable) generates cases for those mutators only.
Exit status: 0 when no case is UNEXPLAINED, 1 otherwise, 2 on a refused input, 3 when a run had to stop
because the copy was not contained (the source changed, or an include escaped the copy).
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import statistics
import subprocess
import sys
import tempfile
import time
import tomllib
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from beancount.core import data
from beancount.core.number import MISSING

import adapters
import classify
import model
import semantic_diff as sd
from copies import legacy_root, mark_generated, may_show_entries, refuse_dir, refuse_local_tier_source, stage_root
from launch_legacy import LegacyApp

MUTATORS = ("update_transaction", "rename_account", "import_append", "balance_add")
DEMO_ANCHOR = "2026-04"  # a fixed calendar, so the demo ledger is byte-identical on every run


def expected_change(before: sd.LedgerSet, case: dict[str, Any]) -> model.Expected:
    p = case["params"]
    match case["mutator"]:
        case "update_transaction":
            return model.update_transaction(before, p["txn_id"], p["entry"])
        case "rename_account":
            return model.rename_account(before, p["old"], p["new"])
        case "import_append":
            return model.import_append(before, p["entries"])
        case "balance_add":
            return model.balance_add(before, p["account"], date.fromisoformat(p["date"]), p["amount"], p["currency"],
                                     p.get("pad_from"))
    raise ValueError(f"unknown mutator {case['mutator']!r}")


INTENT_TABLE = Path(__file__).resolve().parents[2] / "design/specs/write-path/intent-table.toml"
ROW_CLASS = re.compile(r"(I\d+|M\d+|FIX-[A-Z][A-Za-z0-9.]*(?:-\d+)?|CUSTOM-ACCT)\b")


def row_classes(mutator: str, table: Path = INTENT_TABLE) -> frozenset[str]:
    """The divergence classes the intent-table row of harness mutator *mutator* (`model.INTENT_ROWS`) names in its
    `oracle` column: each entry's leading class (`"I2 (glob includes)"` names I2); `none:` and `non-comparable:`
    entries name none. A class outside this set is UNEXPLAINED (`classify.restricted`; S2001 verifier F2)."""
    row_id = model.INTENT_ROWS[mutator]
    with table.open("rb") as f:
        rows = tomllib.load(f)["mutator"]
    (row,) = [r for r in rows if r["id"] == row_id]
    return frozenset(m.group(1) for o in row["oracle"] if (m := ROW_CLASS.match(o)))


def seed_template(work: Path, port: int) -> Path:
    """A legacy config/ seeded by one first start on an empty root; copied into every case root."""
    template = work / "template"
    if not (template / "config/config.yaml").is_file():
        with LegacyApp(template, port):
            pass
    return template


def ledger_files_bytes(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


@dataclass(frozen=True)
class Run:
    """What every case of one run shares."""
    src: Path
    root_file: str
    before: sd.LedgerSet
    facts: sd.LoadFacts
    src_bytes: dict[str, bytes]
    template: Path
    work: Path
    port: int


class Unsafe(Exception):
    """The run cannot be kept on the copy (INV-24); it stops at once."""


CASE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


def check_cases(cases: list[dict[str, Any]]) -> None:
    ids = [c.get("id") for c in cases]
    bad = [i for i in ids if not isinstance(i, str) or not CASE_ID.fullmatch(i)]
    if bad or len(set(ids)) != len(ids):
        raise ValueError(f"case ids must be unique names of letters, digits, '.', '_' and '-': {bad or 'duplicates'}")
    unknown = [c["id"] for c in cases if c.get("mutator") not in MUTATORS]
    if unknown:
        raise ValueError(f"unknown mutator in cases {unknown}")


def check_contained(ledgers: Path, root_file: str) -> sd.LedgerSet:
    """The ledger set at *ledgers*, refusing any include that resolves outside it (a copy must not reach the
    original or anything else)."""
    s = sd.parse_set(ledgers, root_file)
    if s.outside:
        raise Unsafe(f"{len(s.outside)} include(s) of the ledger set resolve outside {ledgers}; refusing to run")
    return s


def assert_source_unchanged(run: Run, case_id: str) -> None:
    """The backstop behind the containment check: the source folder's bytes are those the run started with."""
    if ledger_files_bytes(run.src) != run.src_bytes:
        raise Unsafe(f"case {case_id}: the source ledger folder changed during the run; stopping")


def stray_files(run: Run, ledgers: Path, after: sd.LedgerSet) -> list[classify.Divergence]:
    """Files the legacy app created or changed that the semantic diff cannot see: outside the ledger set, or new and
    holding no entries (I2: a file literally named after a glob pattern)."""
    old, new = run.src_bytes, ledger_files_bytes(ledgers)
    out = []
    for f in sorted(set(old) | set(new)):
        if old.get(f) == new.get(f) or f in run.before.files or (f in after.files and after.files[f].keys):
            continue
        if f not in old and sd.GLOB_CHARS & set(Path(f).name) and not new.get(f, b"").strip():
            out.append(classify.Divergence("I2", f, None, None, "created an empty file named after a glob pattern"))
        else:
            out.append(classify.Divergence("UNEXPLAINED", f, None, None, "a file outside the ledger set changed"))
    return out


def verdict_of(mutator: str, run: Run, expected: model.Expected, after: sd.LedgerSet, after_facts: sd.LoadFacts,
               strays: list[classify.Divergence], status: int, code: str | None) -> classify.Report:
    """The case's report from the legacy's result: `classify.refused` when it answered an error status, else
    `classify.compare`, with the stray files' divergences added, and every class held to the ones the mutator's
    intent-table row names (`classify.restricted`; S2001 verifier F2 and round 2 F-A)."""
    if status >= 400:
        report = classify.refused(run.before, after, expected, run.facts, after_facts, mutator, code)
    else:
        report = classify.compare(run.before, after, expected, run.facts, after_facts)
    report = classify.Report(report.divergences + strays, report.undone)
    return classify.restricted(report, row_classes(mutator))


def run_case(case: dict[str, Any], run: Run) -> dict[str, Any]:
    t0 = time.monotonic()
    out: dict[str, Any] = {"id": case["id"], "mutator": case["mutator"], **({"kind": case["kind"]} if "kind" in case else {})}
    try:
        expected = expected_change(run.before, case)
    except model.NonComparable as err:
        return {**out, "verdict": "NON_COMPARABLE", "note": str(err)}
    req = adapters.ADAPTERS[case["mutator"]](case["params"], run.facts.booked_by_id)
    root = run.work / "cases" / case["id"]
    stage_root(run.src, run.root_file, run.template, root)
    ledgers = root / "data/ledgers"
    check_contained(ledgers, run.root_file)
    t_staged = time.monotonic()
    with LegacyApp(root, run.port):
        t_up = time.monotonic()
        status, body = adapters.send(run.port, req)
    t_done = time.monotonic()
    assert_source_unchanged(run, case["id"])
    after = sd.parse_set(ledgers, run.root_file)
    after_facts = sd.load_facts(ledgers, run.root_file)  # its parse: a class is undone on it (`classify.booked`)
    error = body.get("error") or {}
    error = error if isinstance(error, dict) else {}
    report = verdict_of(case["mutator"], run, expected, after, after_facts, stray_files(run, ledgers, after), status,
                        error.get("code"))
    out |= case_fields(report.divergences, report.undone)
    out |= {"legacy_http": status, "legacy_code": error.get("code"),
            "legacy_message": error.get("message"), "legacy_details": error.get("details"),
            "seconds": {"stage": round(t_staged - t0, 2), "start": round(t_up - t_staged, 2), "write": round(t_done - t_up, 2),
                        "compare": round(time.monotonic() - t_done, 2), "total": round(time.monotonic() - t0, 2)}}
    return out


def case_fields(divergences: list[classify.Divergence], undone: dict[str, int] | None = None) -> dict[str, Any]:
    """A case's verdict, its class counts, its count of booked divergences per check, the count of causes undone per
    class before the booked results were compared again (ADR-0014 amendment of 2026-11-16), and the divergences."""
    report = classify.Report(divergences)
    checks: dict[str, int] = {}
    for d in divergences:
        if d.check != "parsed":
            checks[d.check] = checks.get(d.check, 0) + 1
    return {"verdict": report.verdict, "classes": dict(report.class_counts()), "booked": checks,
            "undone": dict(undone or {}), "divergences": [asdict(d) for d in divergences]}


def redact(result: dict[str, Any]) -> dict[str, Any]:
    """Counts, classes and case IDs only: no entry text, file names, notes or legacy messages."""
    return {k: v for k, v in result.items() if k not in ("divergences", "note", "legacy_message", "legacy_details")}


# --- generated cases (deterministic per seed) ---------------------------------------------------------------------

def _transactions(before: sd.LedgerSet) -> list[Any]:
    return sorted((e for f in before.files.values() for e in f.by_key.values() if isinstance(e, data.Transaction)),
                  key=lambda e: (e.date, sd.canonical_key(e)))


def _render(t: Any) -> str:
    return sd.canonical_key(t)


def gen_updates(before: sd.LedgerSet, n: int, rng: random.Random) -> list[dict[str, Any]]:
    by_id: dict[str, list[Any]] = {}
    for t in _transactions(before):
        if "id" in t.meta:
            by_id.setdefault(t.meta["id"], []).append(t)
    pool = [ts[0] for ts in by_id.values() if len(ts) == 1]
    cases = []
    for i, t in enumerate(rng.sample(pool, min(n, len(pool)))):
        cases.append({"id": f"upd-{i:03d}", "mutator": "update_transaction",
                      "params": {"txn_id": t.meta["id"], "entry": _render(edited(t, i))}})
    return cases


def edited(t: Any, i: int) -> Any:
    """The *i*-th generated edit of transaction *t*, in turn: the narration, the payee and a tag, the date."""
    edit = i % 3
    if edit == 0:
        return t._replace(narration=(t.narration or "") + " (edited)")
    if edit == 1:
        return t._replace(payee="Oracle Payee", tags=frozenset(t.tags) | {"oracle"})
    return t._replace(date=t.date.replace(day=min(t.date.day, 27) + 1))


def gen_renames(before: sd.LedgerSet, n: int, rng: random.Random) -> list[dict[str, Any]]:
    opened = sorted({e.account for f in before.files.values() for e in f.by_key.values() if isinstance(e, data.Open)})
    leaves = [a for a in opened if not any(b.startswith(a + ":") for b in opened)]
    cases = []
    for i, acct in enumerate(rng.sample(leaves, min(n, len(leaves)))):
        new = f"{acct}Oracle"
        cases.append({"id": f"ren-{i:03d}", "mutator": "rename_account", "params": {"old": acct, "new": new}})
    return cases


def gen_imports(before: sd.LedgerSet, n: int, rng: random.Random) -> list[dict[str, Any]]:
    """New two-leg transactions between accounts that are open on the chosen date; the anchor gets `import-key`."""
    txns = [t for t in _transactions(before) if len(t.postings) == 2
            and all(p.units is not MISSING and p.units.number is not MISSING and p.cost is None and p.price is None
                    for p in t.postings) and any(p.account.startswith(adapters.SOURCE_ROOTS) for p in t.postings)]
    cases = []
    for i, t in enumerate(rng.sample(txns, min(n, len(txns)))):
        anchor = next(p for p in t.postings if p.account.startswith(adapters.SOURCE_ROOTS))
        other = next(p for p in t.postings if p is not anchor)
        amount = anchor.units.number
        text = (f'{t.date.isoformat()} * "Oracle Import {i}" "imported line {i}"\n'
                f"  {anchor.account}  {format(amount, 'f')} {anchor.units.currency}\n"
                f'    import-key: "v1:h:oracle{i:03d}"\n'
                f"  {other.account}  {format(-amount, 'f')} {anchor.units.currency}\n")
        cases.append({"id": f"imp-{i:03d}", "mutator": "import_append", "params": {"entries": [text]}})
    return cases


CENT = Decimal("0.01")


BALANCE_KINDS = ("agrees", "padded", "fails", "unused_pad")


def gen_balance_checks(before: sd.LedgerSet, booked: tuple[Any, ...], n: int, rng: random.Random) -> list[dict[str, Any]]:
    """Balance checks (S2001), one kind per case in turn (`BALANCE_KINDS`, starting where the seed says): a check
    that agrees; a padded one (12.34 more than the balance, filled by the pad); one that does not agree (7.77 more, no
    pad: Beancount's BalanceError); and a pad that is not used (the check agrees anyway: Beancount's PadError). The two
    errors are the intended change's own (the intent row's `ack`; ADR-0014 amendment of 2026-12-17), and v0.3 saves
    them too: its gate counts booking errors only. On a leaf asset or liability with postings, no cost, no `pad` and
    no `close`; a padded check comes after the account's last entry, from an equity account open by then that allows
    the currency (else the case is one with no pad). The amount is Beancount's own sum of the booked postings before
    the check's date, written with at least two decimals (the scale the operation sends for a currency, A-accounts
    Finance meaning 8)."""
    opens = {e.account: e for f in before.files.values() for e in f.by_key.values() if isinstance(e, data.Open)}
    closed = {e.account for f in before.files.values() for e in f.by_key.values() if isinstance(e, data.Close)}
    padded = {e.account for f in before.files.values() for e in f.by_key.values() if isinstance(e, data.Pad)}
    leaves = [a for a in sorted(opens) if a.startswith(adapters.SOURCE_ROOTS) and not any(b.startswith(a + ":") for b in opens)
              and a not in closed and a not in padded]
    postings: dict[str, list[tuple[Any, Any]]] = {a: [] for a in leaves}
    last: dict[str, Any] = {}
    for e in booked:
        for p in getattr(e, "postings", ()):
            if p.account in postings:
                postings[p.account].append((e.date, p))
        if isinstance(e, data.Balance) and e.account in postings:
            last[e.account] = max(last.get(e.account, e.date), e.date)
    pool = [a for a in leaves if postings[a] and all(p.cost is None for _, p in postings[a])]
    equity = sorted(a for a in opens if a.startswith("Equity:") and a not in closed)
    cases = []
    first = rng.randrange(len(BALANCE_KINDS))
    for i, acct in enumerate(rng.sample(pool, min(n, len(pool)))):
        kind = BALANCE_KINDS[(i + first) % len(BALANCE_KINDS)]
        currency = postings[acct][0][1].units.currency
        pad = None
        if kind in ("padded", "unused_pad"):
            end = max([d for d, _ in postings[acct]] + ([last[acct]] if acct in last else []))
            day = end + timedelta(days=2)
            pad = next((q for q in equity if opens[q].date <= day - timedelta(days=1)
                        and (not opens[q].currencies or currency in opens[q].currencies)), None)
            if pad is None:
                kind = "agrees" if kind == "unused_pad" else "fails"
        if pad is None:
            day = rng.choice(postings[acct])[0] + timedelta(days=1)
        held = sum((p.units.number for d, p in postings[acct] if d < day and p.units.currency == currency), Decimal(0))
        held += {"padded": Decimal("12.34"), "fails": Decimal("7.77")}.get(kind, Decimal(0))
        exponent = held.as_tuple().exponent
        amount = held.quantize(CENT) if isinstance(exponent, int) and exponent > -2 else held
        cases.append({"id": f"bal-{i:03d}", "mutator": "balance_add", "kind": kind,
                      "params": {"account": acct, "date": day.isoformat(), "amount": format(amount, "f"),
                                 "currency": currency, "pad_from": pad}})
    return cases


def generate_cases(before: sd.LedgerSet, per_mutator: int, seed: int, booked: tuple[Any, ...] = (),
                   mutators: tuple[str, ...] = MUTATORS[:3]) -> list[dict[str, Any]]:
    """Cases for *mutators*, each with its own generator; the default keeps the first three (the runs before S2001
    generate the same cases for the same seed)."""
    rng = random.Random(seed)
    out: list[dict[str, Any]] = []
    for name in mutators:
        match name:
            case "update_transaction":
                out += gen_updates(before, per_mutator, rng)
            case "rename_account":
                out += gen_renames(before, per_mutator, rng)
            case "import_append":
                out += gen_imports(before, per_mutator, rng)
            case "balance_add":
                out += gen_balance_checks(before, booked, per_mutator, rng)
    return out


def generate_demo(work: Path) -> tuple[Path, str]:
    """The legacy demo ledger (synthetic), generated on a fixed calendar into *work*/demo."""
    out = work / "demo"
    out.mkdir(parents=True, exist_ok=True)
    legacy = legacy_root()
    env = {**os.environ, "PYTHONPATH": str(legacy / "backend"), "PYTHONDONTWRITEBYTECODE": "1"}
    subprocess.run([str(legacy / "venv/bin/python"), str(legacy / "backend/scripts/generate_fake.py"),
                    "--anchor", DEMO_ANCHOR, "--buffer", "0", "--out", str(out / "fake.beancount")],
                   cwd=work, env=env, check=True, capture_output=True)
    mark_generated(out)
    return out, "fake.beancount"


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    totals = [r["seconds"]["total"] for r in results if "seconds" in r]
    verdicts: dict[str, int] = {}
    classes: dict[str, int] = {}
    booked: dict[str, int] = {}
    undone: dict[str, int] = {}
    for r in results:
        verdicts[r["verdict"]] = verdicts.get(r["verdict"], 0) + 1
        for c, n in r.get("classes", {}).items():
            classes[c] = classes.get(c, 0) + n
        for c, n in r.get("booked", {}).items():
            booked[c] = booked.get(c, 0) + n
        for c, n in r.get("undone", {}).items():
            undone[c] = undone.get(c, 0) + n
    timing = {}
    if totals:
        q = statistics.quantiles(totals, n=20, method="inclusive") if len(totals) > 1 else totals * 19
        timing = {"p50": round(statistics.median(totals), 2), "p95": round(q[18], 2), "max": max(totals)}
    return {"cases": len(results), "verdicts": verdicts, "classes": classes, "booked": booked, "undone": undone,
            "seconds_per_case": timing}


def refuse_report(report: Path | None, src: Path | None) -> str | None:
    """Why the report may not be written at *report* (INV-24: never into the source folder or a forbidden one)."""
    if report is None:
        return None
    parent = report.resolve().parent
    if src is not None and (parent == src.resolve() or src.resolve() in parent.parents):
        return f"--report {report} is inside the ledger folder; write it elsewhere"
    problem = refuse_dir(parent)
    return f"--report {problem}" if problem else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    src_group = ap.add_mutually_exclusive_group(required=True)
    src_group.add_argument("--demo", action="store_true", help="generate the legacy demo ledger and use it")
    src_group.add_argument("--ledger-dir", type=Path, help="folder holding the ledger set (only read)")
    ap.add_argument("--root-file", help="the root file, relative to --ledger-dir")
    ap.add_argument("--cases", type=Path, help="JSON list of cases; default: generated")
    ap.add_argument("--per-mutator", type=int, default=5)
    ap.add_argument("--mutator", action="append", choices=MUTATORS,
                    help="generate cases for this mutator only (repeatable); default: the first three")
    ap.add_argument("--seed", type=int, default=9)
    ap.add_argument("--port", type=int, default=18960)
    ap.add_argument("--work", type=Path, help="work folder (default: a new temp dir)")
    ap.add_argument("--report", type=Path, help="write the JSON report here")
    args = ap.parse_args(argv)

    def refuse(why: str) -> int:
        print(f"harness: refused: {why}", file=sys.stderr)
        return 2

    if args.ledger_dir and not args.root_file:
        return refuse("--root-file is required with --ledger-dir")
    work = (args.work or Path(tempfile.mkdtemp(prefix="ft-oracle-"))).resolve()
    for problem in (refuse_dir(work), args.ledger_dir and refuse_local_tier_source(args.ledger_dir),
                    refuse_report(args.report, args.ledger_dir)):
        if problem:
            return refuse(problem)
    if args.ledger_dir and (work == args.ledger_dir.resolve() or args.ledger_dir.resolve() in work.parents):
        return refuse("--work is inside the ledger folder")
    cases = json.loads(args.cases.read_text(encoding="utf-8")) if args.cases else None
    try:
        if cases is not None:
            check_cases(cases)
        work.mkdir(parents=True, exist_ok=True)
        src, root_file = generate_demo(work) if args.demo else (args.ledger_dir.resolve(), args.root_file)
        before = check_contained(src, root_file)
    except (ValueError, Unsafe) as err:
        return refuse(str(err))
    show = may_show_entries(src)
    facts = sd.load_facts(src, root_file)
    if cases is None:
        cases = generate_cases(before, args.per_mutator, args.seed, facts.booked,
                               tuple(args.mutator) if args.mutator else MUTATORS[:3])
    run = Run(src, root_file, before, facts, ledger_files_bytes(src), seed_template(work, args.port), work, args.port)
    results = []
    try:
        for case in cases:
            r = run_case(case, run)
            results.append(r if show else redact(r))
            print(f"{r['id']}: {r['verdict']} {r.get('classes', '')} {r.get('seconds', {}).get('total', '')}s", flush=True)
    except Unsafe as err:
        print(f"harness: STOPPED: {err}", file=sys.stderr)
        return 3
    report = {"summary": summarize(results), "entries_shown": show, "results": results}
    if args.report:
        args.report.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    print(json.dumps(report["summary"], indent=1))
    return 1 if any(r["verdict"] == "UNEXPLAINED" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
