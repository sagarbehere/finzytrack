#!/usr/bin/env python3
"""Retro tally (BL-1025, S1028): sums the slice journals' `## Retro` lines for the periodic reflection (PROCESS.md §9).

Usage: python3 scripts/retro_tally.py [--journal-dir DIR] [--from N] [--to N] [--slices] [--json]

Reads every `S<nnnn>-*.md` in the journal folder (default `design/journal/`) whose slice number lies in
[--from, --to] (both optional, inclusive; `S1000` is 1000), takes its `## Retro` section (up to the next `## `
heading; a line in parentheses only, the template's note, is skipped) and reads, per slice:
  - build and fix minutes: `Build 40 min`, `build about 6 h`, `Build ~49 min`, `build 2 h 30 min`; `no fix round`
    is 0 fix minutes;
  - verifier rounds: `1 verifier round`, `One verifier round`, `no verifier round`, `Verifier rounds 1` (the number
    ending its clause), and `rounds 1` only as a whole clause; a number in prose ("rounds 2 and 3", "red team
    rounds 2") is not read;
  - findings: `0H/1M/2L`, `0H / 6M / 7L`, `H0/M1/L4`, `findings 0` (none);
  - each process check, from a clause (the text between commas or semicolons) that is one of: `<name> <n> catch
    [words] / <n> false positive [words]`, the same swapped, `<name> <n> catch / <n>` (anywhere in the section);
    `<name> <n> / <n>` in a sentence that carries a checks label (`Process checks:`, `Checks fired:`) or a counted
    clause; `<name> <n> catch` or `<name> <n> false positive` alone is **half-stated**: the one number is counted,
    the clause is listed as half-stated, the other number is not guessed; `none fired` is a parsed "no check
    fired". A name of more than eight words is prose, not a check. In a sentence with a checks label, bare names
    of at most four words just before a counted clause share its count ("invariants, capabilities, gate timer 0 /
    0" counts all three); a trailing "0 false positives" after catch-only clauses gives each of them 0 (a non-zero
    shared count cannot be split and is listed).
Parenthesised text is read through (removed) before the fields are read. A field stated twice with different values
is **ambiguous** and not counted. A clause that names a catch or a false positive (`<n> catch`, `false positive`), or
a short-form-looking clause after a checks label, that does not parse is **not parsed**: listed by file, never
counted. Check names are matched to the known checks only through the explicit alias table `ALIASES` (case, back
quotes, spacing and a leading "the", "and" or "plus" aside); any other name is kept as written and marked unknown,
so a typo is never merged into another check.

The report states its inventory (PROCESS.md §3 step 4): the files read, the non-slice journals left outside (exit
records, reviews), the slices out of range, and for the slices in range those with no Retro section, an empty one,
the four fields (build, fix, rounds, findings) parsed with no problem ("full"), some or a check count ("partial"),
or nothing ("unparsed"); every total says over how many slices it was summed; then every item not counted and
every half-stated clause, by file. It also reads every finding-table row of each journal in range (`| ID |
High/Medium/Low | a-e | ...`, anywhere in the file, one per ID per journal) and gives the counts by severity and
class and the High rows whose next cell is not a `=` pointer to another ID (S1028 verifier F-3). `--slices` adds one
line per slice; `--json` prints the same data as JSON.

Stated limits: the numbers are the authors' own (minutes are estimates, often "about"); a retro that states a
number in words other than the forms above is "not stated", not guessed; a slice whose retro tells several rounds'
findings separately is ambiguous for findings (read it by hand); the catch and false-positive counts are only as
honest as each retro's judgement (IMP-0073, IMP-0093); a short prose clause of at most four words just before a
counted clause in a checks sentence is read as a name; the reviewer behind a finding (round 1, fresh round, red
team) is not told (BL-1073). Reads only; writes nothing. Exit 0, or 2 when the folder is
missing.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
JOURNALS = REPO / "design/journal"

# The process checks, each with the spellings the retros use for it (S0107-S1027 inventory, S1028). The keys are the
# canonical names; a name not listed here is kept as written and marked unknown.
ALIASES: dict[str, tuple[str, ...]] = {
    "invariants": ("invariants", "check_invariants", "check-invariants", "invariants check", "check invariants"),
    "capabilities": ("capabilities", "check_capabilities", "capabilities check"),
    "retired terms": (
        "retired terms",
        "retired-terms",
        "check_retired_terms",
        "retired terms check",
        "retired-terms check",
    ),
    "deferrals": ("deferrals", "check_deferrals", "deferrals check", "deferral check"),
    "push gate": (
        "push gate",
        "push-gate",
        "check_push",
        "pre-push",
        "pre-push hook",
        "full push gate",
        "mid-slice push gate",
        "pre-push mid-slice",
    ),
    "gate timer": ("gate timer", "gate_timer", "gate-timer"),
    "generated": (
        "generated",
        "check_generated",
        "generated check",
        "pre-commit check_generated",
        "pre-commit generated-files check",
    ),
    "privacy scan": ("privacy scan", "privacy_scan", "privacy-scan", "privacy"),
    "staged-file guard": ("staged-file guard", "check_staged", "staged-file statement sniff"),
    "guard hook": ("guard hook", "bash guard", "guard_bash"),
    "heavy gate": ("heavy gate", "heavy-gate", "heavy_gate", "heavy gate load rule"),
    "meta-tests": ("meta-tests", "meta tests", "run_meta_tests"),
    "pyright": (
        "pyright",
        "pyright_platforms",
        "pyright platforms",
        "pyright windows",
        "pyright on windows",
        "pyright strict",
        "pyright on every platform",
    ),
    "mutants": ("mutants", "self-mutation", "hand-off self-mutation", "fix-round mutants"),
    "concept counters": ("concept counters", "concept_counters", "concept counter"),
    "failure modes": ("failure modes", "check_failure_modes", "failure-modes check"),
    "engine boundary": ("engine boundary", "check_engine_boundary"),
    "money dates": ("money dates", "check_money_dates", "money-dates", "money-dates check"),
    "write corpus": ("write corpus", "check_write_corpus"),
    "workflows": ("workflows", "check_workflows"),
    "licences": ("licences", "check_licences", "licence check"),
    "cargo age": ("cargo age", "check_cargo_age", "cargo 14-day check"),
    "globals registry": ("globals registry", "globals", "globals scan"),
    "lint": ("lint", "pre-commit lint", "ruff", "pre-commit ruff", "eslint", "edit-time lint hook", "knip"),
    "axe": ("axe",),
    "gallery e2e": ("gallery e2e", "full gallery run"),
    "tests red on base": ("tests red on base", "tests-fail-on-base", "tests-red-on-base", "base-failure check"),
    "verifier": ("verifier", "verifier doc check"),
}
_ALIAS_INDEX = {alias: canonical for canonical, aliases in ALIASES.items() for alias in aliases}

_WORD_NUMBERS = {"no": 0, "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
_APPROX = r"(?:(?:about|around|roughly|approx(?:imately|\.)?|some|c\.)\s*|~\s*|≈\s*)?"
_DUR = r"(\d+(?:\.\d+)?)\s*(h|hours?|min|minutes?)\b(?:\s*(\d+)\s*(?:min|minutes?)\b)?"
_BUILD = re.compile(rf"\bbuild\s*:?\s*{_APPROX}{_DUR}", re.I)
_FIX = re.compile(rf"\bfix\s*:?\s*{_APPROX}{_DUR}", re.I)
_NO_FIX = re.compile(r"\bno fix(?: rounds?)?\b", re.I)
_ROUNDS = (
    re.compile(r"\b(\d+|no|zero|one|two|three|four|five|six)\s+verifier rounds?\b", re.I),
    re.compile(r"\bverifier rounds\s*:?\s*(\d+)(?=\s*(?:[,;.]|$))", re.I),
)
# A bare `rounds <n>` is read only when it is a whole clause (S0300's "rounds 1"); in prose ("rounds 2 and 3",
# "red team rounds 2") it is not a verifier-round count (S1028 verifier F-1).
_BARE_ROUNDS = re.compile(r"^rounds\s*:?\s*(\d+)$", re.I)
_HML = (
    re.compile(r"\b(\d+)\s*H\s*/\s*(\d+)\s*M\s*/\s*(\d+)\s*L\b"),
    re.compile(r"\bH\s*(\d+)\s*/\s*M\s*(\d+)\s*/\s*L\s*(\d+)\b"),
)
_NO_FINDINGS = re.compile(r"\bfindings\s*:?\s*(?:0|none|no)\b(?!\s*[/HML])", re.I)
_NAME = r"(?P<name>[^\d\s,;:/][^,;:/]*?)"
_CATCH = r"(?P<c>\d+)\s+catch(?:es)?\b"
_FPS = r"(?P<fp>\d+)\s+false[ -]positives?\b"
# Counted forms (both numbers): `<n> catch [words] / <n> false positive [words]`, the same swapped, `<n> catch /
# <n>`, and after a checks label `<n> / <n>`. Half-stated forms (one number, listed as such): `<n> catch`, `<n>
# false positive`, each ending the clause.
_PAIR_FORMS = (
    re.compile(rf"^{_NAME}\s+{_CATCH}[^/]*/\s*{_FPS}.*$", re.I),
    re.compile(rf"^{_NAME}\s+{_FPS}[^/]*/\s*{_CATCH}.*$", re.I),
    re.compile(rf"^{_NAME}\s+{_CATCH}\s*/\s*(?P<fp>\d+)$", re.I),
)
_FULL = _PAIR_FORMS[0]
_SHORT = re.compile(rf"^{_NAME}\s+(?P<c>\d+)\s*/\s*(?P<fp>\d+)$")
_HALF_FORMS = (
    re.compile(rf"^{_NAME}\s+{_CATCH}$", re.I),
    re.compile(rf"^{_NAME}\s+{_FPS}$", re.I),
)
_MAX_NAME_WORDS = 8
_SHARED_FPS = re.compile(r"^(\d+)\s+false[ -]positives?$", re.I)
# A bare check name in a list that shares the next clause's count: letters, `_`, `-`, quotes; at most four words.
_BARE_NAME = re.compile(r"^[A-Za-z_`][A-Za-z_`' -]{0,40}$")
_MAX_BARE_WORDS = 4
_CHECKS_LABEL = re.compile(r"\bchecks?(?: that)?(?: fired)?\s*:", re.I)
_CHECKISH = re.compile(r"\d+\s+catch|\bcatch(?:es)?\s+\d|false[ -]positive", re.I)
_SHORTISH = re.compile(r"\d\s*/|/\s*\d")
_NONE_FIRED = re.compile(r"\bnone fired\b|\bno (?:process )?checks? fired\b", re.I)
_SLICE_FILE = re.compile(r"^S(\d{4})-.+\.md$")
FIELDS = ("build_min", "fix_min", "rounds", "findings")


def slice_number(name: str) -> int | None:
    """The slice number of a journal file name (`S0206-x.md` → 206), or None for a non-slice journal."""
    m = _SLICE_FILE.match(name)
    return int(m.group(1)) if m else None


def canonical_check(name: str) -> tuple[str, bool]:
    """(canonical name, known) for a check name as written; an unknown name is returned cleaned, never merged."""
    clean = re.sub(r"\s+", " ", name.replace("`", "")).strip().lower()
    clean = re.sub(r"^(?:and|the|plus)\s+", "", clean)
    if clean in _ALIAS_INDEX:
        return _ALIAS_INDEX[clean], True
    return clean, False


@dataclass
class Check:
    name: str
    canonical: str
    known: bool
    catch: int | None
    fp: int | None

    @property
    def half(self) -> bool:
        return self.catch is None or self.fp is None


@dataclass
class Retro:
    has_section: bool = False
    empty: bool = False
    build_min: float | None = None
    fix_min: float | None = None
    rounds: int | None = None
    findings: tuple[int, int, int] | None = None
    checks: list[Check] = field(default_factory=list)
    checks_none_fired: bool = False
    problems: list[str] = field(default_factory=list)
    rows: list[tuple[str, str, str, bool]] = field(default_factory=list)  # finding-table rows: ID, severity, class, "="

    @property
    def parsed_fields(self) -> list[str]:
        return [f for f in FIELDS if getattr(self, f) is not None]

    @property
    def status(self) -> str:
        if not self.has_section:
            return "no_retro"
        if self.empty:
            return "empty_retro"
        n = len(self.parsed_fields)
        if n == len(FIELDS) and not self.problems:
            return "full"
        if n or self.checks or self.checks_none_fired:
            return "partial"
        return "unparsed"


def retro_section(text: str) -> str | None:
    """The text of the `## Retro` section (all of them, joined), or None when there is none."""
    parts: list[str] = []
    found = False
    inside = False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = line.strip().lower() == "## retro"
            found = found or inside
            continue
        if inside:
            parts.append(line)
    return "\n".join(parts) if found else None


def _strip_parens(text: str) -> str:
    prev = None
    while prev != text:
        prev = text
        text = re.sub(r"\([^()]*\)", " ", text)
    return text


def _minutes(m: re.Match[str]) -> float:
    value = float(m.group(1))
    if m.group(2).lower().startswith("h"):
        value *= 60
        if m.group(3):
            value += float(m.group(3))
    return int(value) if value == int(value) else value


def _one(values: list, label: str, problems: list[str]):
    distinct = list(dict.fromkeys(values))
    if len(distinct) > 1:
        problems.append(f"{label}: ambiguous, stated as {', '.join(str(v) for v in distinct)}; not counted")
        return None
    return distinct[0] if distinct else None


def parse_retro_text(section: str) -> Retro:
    r = Retro(has_section=True)
    lines = [ln.strip() for ln in section.splitlines()]
    lines = [ln for ln in lines if ln and not (ln.startswith("(") and ln.endswith(")"))]
    if not lines:
        r.empty = True
        return r
    text = " ".join(re.sub(r"^[-*]\s+", "", ln) for ln in lines)
    text = re.sub(r"`([^`]*)`", lambda m: "`" + re.sub(r"[()]", " ", m.group(1)) + "`", text)
    text = _strip_parens(text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([,;.])", r"\1", text)

    r.build_min = _one([_minutes(m) for m in _BUILD.finditer(text)], "build", r.problems)
    fix = [_minutes(m) for m in _FIX.finditer(text)] + [0 for _ in _NO_FIX.finditer(text)]
    r.fix_min = _one(fix, "fix", r.problems)
    rounds: list[int] = []
    for rx in _ROUNDS:
        for m in rx.finditer(text):
            g = m.group(1).lower()
            rounds.append(int(g) if g.isdigit() else _WORD_NUMBERS[g])
    for clause in re.split(r"[,;]\s*|\.\s+|\.$", text):
        m = _BARE_ROUNDS.match(clause.strip())
        if m:
            rounds.append(int(m.group(1)))
    r.rounds = _one(rounds, "verifier rounds", r.problems)
    hml = [tuple(int(x) for x in m.groups()) for rx in _HML for m in rx.finditer(text)]
    hml += [(0, 0, 0) for _ in _NO_FINDINGS.finditer(text)]
    found = _one(hml, "findings", r.problems)
    r.findings = found if found is None else (found[0], found[1], found[2])

    r.checks_none_fired = bool(_NONE_FIRED.search(text))
    for sentence in re.split(r"\.\s+|\.$", text):
        labelled = bool(_CHECKS_LABEL.search(sentence))
        context = labelled
        clauses = [c.strip() for c in re.split(r"[;,]", sentence)]
        if not context:
            context = any(_match_check(_clause_body(c), False) for c in clauses)
        pending: list[str] = []  # bare names before a counted clause: "invariants, capabilities, gate timer 0 / 0"
        in_sentence: list[Check] = []
        list_open = False  # a name list starts only at the checks label or right after a counted clause
        for clause in clauses:
            body = _clause_body(clause)
            at_label = bool(_CHECKS_LABEL.search(clause))
            if not body:
                list_open = at_label
                continue
            m = _match_check(body, context)
            if m:
                groups = m.groupdict()
                catch = int(groups["c"]) if groups.get("c") is not None else None
                fp = int(groups["fp"]) if groups.get("fp") is not None else None
                for raw in [*pending, m.group("name")]:
                    name, known = canonical_check(raw)
                    check = Check(raw.replace("`", "").strip(), name, known, catch, fp)
                    r.checks.append(check)
                    in_sentence.append(check)
                pending = []
                list_open = True
                continue
            shared = _SHARED_FPS.match(body)
            if shared and any(c.fp is None and c.catch is not None for c in in_sentence):
                # "pyright 1 catch, concept_counters 1 catch, 0 false positives": a shared 0 is each one's 0; a
                # shared non-zero count cannot be split, so it is listed (S1028 verifier F-6).
                if int(shared.group(1)) == 0:
                    for c in in_sentence:
                        if c.fp is None and c.catch is not None:
                            c.fp = 0
                else:
                    r.problems.append(f"shared false-positive count not split, not counted: {body!r}")
                pending = []
                list_open = True
                continue
            if labelled and (list_open or at_label) and _BARE_NAME.match(body) and len(body.split()) <= _MAX_BARE_WORDS:
                pending.append(body)
                list_open = True
                continue
            pending = []
            list_open = False
            if _CHECKISH.search(body) or (context and _SHORTISH.search(body) and not _has_hml(body)):
                r.problems.append(f"check clause not parsed, not counted: {body!r}")
                list_open = True  # a check clause, if unread: a name list may follow it
    return r


def _match_check(body: str, context: bool) -> re.Match[str] | None:
    """The first check form the clause matches: the pair forms, the short form after a checks label, then the
    half-stated forms. A name of more than `_MAX_NAME_WORDS` words is prose, not a check name."""
    forms = [*_PAIR_FORMS, *([_SHORT] if context else []), *_HALF_FORMS]
    for rx in forms:
        m = rx.match(body)
        if m and len(m.group("name").split()) <= _MAX_NAME_WORDS:
            return m
    return None


def _has_hml(body: str) -> bool:
    return any(rx.search(body) for rx in _HML)


def _clause_body(clause: str) -> str:
    """A clause without its leading label (`Process checks: `) and joining word, and without a final stop."""
    body = clause.strip().rstrip(".").strip()
    if ":" in body:
        body = body.rsplit(":", 1)[1].strip()
    return re.sub(r"^(?:and|plus)\s+", "", body, flags=re.I)


_FINDING_ROW = re.compile(r"^\|\s*([^|]+?)\s*\|\s*(High|Medium|Low)\s*\|\s*\(?([a-e])\)?\s*\|(.*)$")


def finding_rows(text: str) -> list[tuple[str, str, str, bool]]:
    """The journal's finding-table rows `| ID | High/Medium/Low | a-e | ...`, anywhere in the file, one per ID (the
    first wins), each with whether its next cell starts with `=` (a pointer to the same finding under another ID)."""
    rows: dict[str, tuple[str, str, str, bool]] = {}
    for line in text.splitlines():
        m = _FINDING_ROW.match(line)
        if m and m.group(1) not in rows:
            rows[m.group(1)] = (m.group(1), m.group(2), m.group(3), m.group(4).strip().startswith("="))
    return list(rows.values())


def parse_journal(text: str) -> Retro:
    section = retro_section(text)
    r = Retro() if section is None else parse_retro_text(section)
    r.rows = finding_rows(text)
    return r


@dataclass
class CheckTotal:
    canonical: str
    known: bool
    catch: int = 0
    fp: int = 0
    half: int = 0
    slices: list[str] = field(default_factory=list)
    spellings: set[str] = field(default_factory=set)


class Tally:
    def __init__(self) -> None:
        self.slices: dict[str, Retro] = {}
        self.checks: dict[str, CheckTotal] = {name: CheckTotal(name, True) for name in ALIASES}
        self.problems: dict[str, list[str]] = {}
        self.half: dict[str, list[str]] = {}
        self.inventory: dict = {
            "files": 0,
            "slice_journals": 0,
            "out_of_range": 0,
            "outside": [],
            "no_retro": [],
            "empty_retro": [],
            "full": [],
            "partial": [],
            "unparsed": [],
        }

    def add(self, name: str, retro: Retro) -> None:
        self.slices[name] = retro
        self.inventory["slice_journals"] += 1
        self.inventory[retro.status].append(name)
        if retro.problems:
            self.problems[name] = list(retro.problems)
        for c in retro.checks:
            total = self.checks.setdefault(c.canonical, CheckTotal(c.canonical, c.known))
            total.catch += c.catch or 0
            total.fp += c.fp or 0
            if c.half:
                total.half += 1
                self.half.setdefault(name, []).append(
                    f"{c.name}: {'catch' if c.catch is not None else 'false positive'} counted, "
                    f"{'false positives' if c.catch is not None else 'catches'} not stated"
                )
            total.spellings.add(c.name)
            if name not in total.slices:
                total.slices.append(name)

    def table_counts(self) -> dict:
        """Severity and class counts over the finding-table rows, and the High rows that are not `=` pointers."""
        sev: dict[str, int] = {"High": 0, "Medium": 0, "Low": 0}
        cls: dict[str, int] = dict.fromkeys("abcde", 0)
        highs: list[str] = []
        for name, r in self.slices.items():
            for fid, severity, klass, pointer in r.rows:
                sev[severity] += 1
                cls[klass] += 1
                if severity == "High" and not pointer:
                    highs.append(f"{name[:5]} {fid} ({klass})")
        slices = sum(1 for r in self.slices.values() if r.rows)
        return {"severity": sev, "class": cls, "highs": highs, "slices": slices}

    def field_sum(self, name: str) -> tuple[float, int]:
        values = [getattr(r, name) for r in self.slices.values() if getattr(r, name) is not None]
        total = sum(values)
        return (int(total) if total == int(total) else total), len(values)

    def findings_sum(self) -> tuple[tuple[int, int, int], int]:
        rows = [r.findings for r in self.slices.values() if r.findings is not None]
        return (sum(f[0] for f in rows), sum(f[1] for f in rows), sum(f[2] for f in rows)), len(rows)

    def to_json(self) -> dict:
        (h, m, low), n = self.findings_sum()
        totals: dict = {f: dict(zip(("sum", "slices"), self.field_sum(f))) for f in FIELDS if f != "findings"}
        totals["findings"] = {"H": h, "M": m, "L": low, "slices": n}
        return {
            "inventory": self.inventory,
            "totals": totals,
            "checks": {
                k: {
                    "known": v.known,
                    "catch": v.catch,
                    "false_positive": v.fp,
                    "half_stated": v.half,
                    "slices": v.slices,
                    "spellings": sorted(v.spellings),
                }
                for k, v in sorted(self.checks.items())
            },
            "problems": self.problems,
            "half_stated": self.half,
            "tables": self.table_counts(),
            "slices": {
                name: {
                    "status": r.status,
                    "build_min": r.build_min,
                    "fix_min": r.fix_min,
                    "rounds": r.rounds,
                    "findings": r.findings,
                    "checks_none_fired": r.checks_none_fired,
                    "checks": [[c.canonical, c.catch, c.fp] for c in r.checks],
                }
                for name, r in self.slices.items()
            },
        }


def tally_dir(folder: Path, lo: int | None = None, hi: int | None = None) -> Tally:
    t = Tally()
    for path in sorted(folder.glob("*.md")):
        t.inventory["files"] += 1
        n = slice_number(path.name)
        if n is None:
            t.inventory["outside"].append(path.name)
            continue
        if (lo is not None and n < lo) or (hi is not None and n > hi):
            t.inventory["out_of_range"] += 1
            continue
        t.add(path.name, parse_journal(path.read_text(encoding="utf-8")))
    return t


def report(t: Tally, per_slice: bool) -> str:
    inv = t.inventory
    out = [
        f"Inventory: {inv['files']} journal files; {len(inv['outside'])} outside the slice inventory "
        f"({', '.join(inv['outside']) or 'none'}); {inv['out_of_range']} slices out of range; "
        f"{inv['slice_journals']} slices in range.",
        f"  full {len(inv['full'])}, partial {len(inv['partial'])}, unparsed {len(inv['unparsed'])}, "
        f"empty Retro {len(inv['empty_retro'])}, no Retro {len(inv['no_retro'])}",
    ]
    for key in ("no_retro", "empty_retro", "unparsed"):
        if inv[key]:
            out.append(f"  {key}: {', '.join(inv[key])}")
    out.append("Totals (each over the slices that state it):")
    for f in FIELDS[:-1]:
        s, n = t.field_sum(f)
        out.append(f"  {f}: {s} over {n} slices ({inv['slice_journals'] - n} not stated or ambiguous)")
    (h, m, low), n = t.findings_sum()
    out.append(f"  findings: {h}H/{m}M/{low}L over {n} slices ({inv['slice_journals'] - n} not stated or ambiguous)")
    out.append("Process checks (catch / false positive, slices that report it):")
    for k, v in sorted(t.checks.items(), key=lambda kv: (not kv[1].known, kv[0])):
        tag = "" if v.known else "  [unknown name: not merged into any check]"
        half = f" ({v.half} half-stated)" if v.half else ""
        out.append(f"  {k}: {v.catch} / {v.fp} in {len(v.slices)} slices{half}{tag}")
    none_fired = sum(1 for r in t.slices.values() if r.checks_none_fired)
    with_checks = sum(1 for r in t.slices.values() if r.checks)
    out.append(f"  slices with check counts {with_checks}, 'none fired' {none_fired}")
    count = sum(len(p) for p in t.problems.values())
    out.append(f"Not counted: {count} items in {len(t.problems)} slices")
    for name, problems in t.problems.items():
        for p in problems:
            out.append(f"  {name}: {p}")
    count = sum(len(p) for p in t.half.values())
    out.append(f"Half-stated check clauses (one number counted, the other not stated): {count} in {len(t.half)} slices")
    for name, notes in t.half.items():
        for n in notes:
            out.append(f"  {name}: {n}")
    tc = t.table_counts()
    sev, cls = tc["severity"], tc["class"]
    out.append(
        f"Finding-table rows ({tc['slices']} slices; one per ID per journal): {sev['High']}H/{sev['Medium']}M/"
        f"{sev['Low']}L; classes " + ", ".join(f"({k}) {v}" for k, v in cls.items())
    )
    out.append(f"  distinct Highs (no '=' pointers) {len(tc['highs'])}: {'; '.join(tc['highs']) or 'none'}")
    if per_slice:
        out.append("Per slice: status, build, fix, rounds, findings, checks")
        for name, r in t.slices.items():
            hml = "/".join(str(x) for x in r.findings) if r.findings else "-"
            checks = ", ".join(f"{c.canonical} {_n(c.catch)}/{_n(c.fp)}" for c in r.checks) or (
                "none fired" if r.checks_none_fired else "-"
            )
            out.append(f"  {name}: {r.status}, {r.build_min}, {r.fix_min}, {r.rounds}, {hml}, {checks}")
    return "\n".join(out)


def _n(value: int | None) -> str:
    return "?" if value is None else str(value)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--journal-dir", type=Path, default=JOURNALS)
    ap.add_argument("--from", dest="lo", type=int, help="first slice number (inclusive)")
    ap.add_argument("--to", dest="hi", type=int, help="last slice number (inclusive)")
    ap.add_argument("--slices", action="store_true", help="one line per slice")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if not args.journal_dir.is_dir():
        print(f"retro-tally: no journal folder at {args.journal_dir}", file=sys.stderr)
        return 2
    t = tally_dir(args.journal_dir, args.lo, args.hi)
    print(json.dumps(t.to_json(), indent=1, default=list) if args.json else report(t, args.slices))
    return 0


if __name__ == "__main__":
    sys.exit(main())
