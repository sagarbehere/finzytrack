"""Helpers other test modules use, moved out of `tests.ledger.test_contract` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import dataclasses
import datetime
import shutil
import sys
import tomllib
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from beancount import loader
from beancount.core import data
from beancount.parser import parser

from ledger_engine.ledger import contract, overlay
from ledger_engine.ledger.core import entry_keys
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.policy import DESKTOP
from ledger_engine.mirror.core import rows
from tests.ledger import producer as pr

D = datetime.date


CORPUS = Path(__file__).resolve().parents[3] / "corpora" / "ledgers" / "write"


MAIN = "".join(
    [
        'option "operating_currency" "USD"\n',  # 1
        "2024-01-01 open Assets:Cash USD\n",  # 2
        "2024-01-01 open Expenses:Food USD\n",  # 3
        "2024-01-01 open Assets:Bank USD\n",  # 4
        "\n",  # 5
        '2024-01-05 * "Shop" "lunch"\n',  # 6
        "  Expenses:Food  10.50 USD\n",  # 7
        "  Assets:Cash  -10.50 USD\n",  # 8
        "\n",  # 9
        '2024-01-06 * "Shop" "dinner"\n',  # 10
        "  Expenses:Food  4.00 USD\n",  # 11
        "  Assets:Cash\n",  # 12
        "\n",  # 13
        "; a comment\n",  # 14
        "2024-01-10 balance Assets:Cash  -14.50 USD\n",  # 15
    ]
)


LUNCH = se.Target("", 6, D(2024, 1, 5), "txn")


DINNER = se.Target("", 10, D(2024, 1, 6), "txn")


def at(target: se.Target, root: str) -> se.Target:
    return dataclasses.replace(target, path=root)


def ledger(tmp_path: Path, files: Mapping[str, str] | None = None) -> tuple[str, dict[str, bytes]]:
    """The ledger's files written under `tmp_path`, the root `main.beancount`; the snapshot of every file, by its
    absolute path, root first."""
    folder = tmp_path / "L"
    folder.mkdir()
    texts = {"main.beancount": MAIN, **(files or {})}
    for name, text in texts.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(text.encode())
    root = str(folder / "main.beancount")
    return root, {str(folder / n): (folder / n).read_bytes() for n in texts}


def baseline(root: str) -> Counter[str]:
    """The error keys of the disk as it is, as the published mirror holds them (`rows.error_rows` of the load)."""
    loaded = overlay.load(root, {}, DESKTOP)
    assert isinstance(loaded, overlay.Loaded), loaded
    return entry_keys.error_keys(rows.error_rows(loaded.reported))


def tree(folder: Path) -> dict[str, bytes]:
    return {str(p): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def produced(current: Mapping[str, bytes], requests: list[pr.Request]) -> sd.Produced:
    out = pr.produce(se.Snapshot(current), requests)
    assert isinstance(out, sd.Produced), out
    return out


def prep(
    root: str,
    current: Mapping[str, bytes],
    requests: list[pr.Request] | sd.Produced,
    base: Counter[str] | None = None,
    **kw: Any,
) -> contract.Prepared | contract.Refused:
    p = requests if isinstance(requests, sd.Produced) else produced(current, requests)
    return contract.prepare(current, p, root, baseline(root) if base is None else base, DESKTOP, **kw)


def ok(result: contract.Prepared | contract.Refused) -> contract.Prepared:
    assert isinstance(result, contract.Prepared), result
    return result


def refused(result: contract.Prepared | contract.Refused, step: contract.Step, reason: str) -> contract.Refused:
    assert isinstance(result, contract.Refused), result
    assert (result.step, result.reason) == (step, reason), result
    return result


CASES: dict[str, Any] = tomllib.loads((CORPUS / "cases.toml").read_text("utf-8"))


LOAD_CASES = sorted(k for k, v in CASES.items() if v["expect"] == "load")


SUFFIXES = (".beancount", ".bean")


def corpus_requests(case_dir: Path, current: Mapping[str, bytes]) -> list[tuple[str, list[pr.Request]]]:
    """Per case, three producer runs: a note inserted on the first account opened in the root (routed as Fava would,
    else at the root's end), the last entry of the last file deleted, and the first transaction's first posting
    renamed to its second posting's account (where the case has a transaction with two postings)."""
    root = str(case_dir / "main.beancount")
    entries = {p: parser.parse_string(b.decode(), p)[0] for p, b in current.items()}
    out: list[tuple[str, list[pr.Request]]] = []
    opened = next(e for es in entries.values() for e in es if isinstance(e, data.Open))
    out.append(("insert", [pr.InsertReq(f'2099-01-01 note {opened.account} "s0116"\n', root)]))
    last_file = next(p for p in reversed(list(entries)) if entries[p])
    last = entries[last_file][-1]
    assert last.meta is not None
    out.append(("delete", [pr.DeleteReq(se.Target(last_file, int(last.meta["lineno"]), last.date, pr_keyword(last)))]))
    for path, es in entries.items():
        txn = next((e for e in es if isinstance(e, data.Transaction) and len(e.postings) >= 2), None)
        if txn is None or txn.postings[0].account == txn.postings[1].account:
            continue
        first = txn.postings[0]
        assert first.meta is not None
        target = se.Target(path, int(txn.meta["lineno"]), txn.date, "txn")
        line = int(first.meta["lineno"])
        out.append(("token", [pr.TokenReq(target, line, first.account, txn.postings[1].account)]))
        break
    return out


KEYWORDS: dict[type, se.Keyword] = {
    data.Transaction: "txn",
    data.Open: "open",
    data.Close: "close",
    data.Balance: "balance",
    data.Pad: "pad",
    data.Note: "note",
    data.Document: "document",
    data.Price: "price",
    data.Event: "event",
    data.Query: "query",
    data.Custom: "custom",
    data.Commodity: "commodity",
}


def pr_keyword(entry: data.Directive) -> se.Keyword:
    return KEYWORDS[type(entry)]


def forget_plugins(folder: Path) -> None:
    """As a fresh engine would start (engine/CLAUDE.md: one load with plugins per process)."""
    for name, module in list(sys.modules.items()):
        file = getattr(module, "__file__", None)
        if isinstance(file, str) and Path(file).resolve().is_relative_to(folder.resolve()):
            del sys.modules[name]


def oracle_new_errors(case_dir: Path, written: Path, files: Mapping[str, str]) -> Counter[str]:
    """Independent of prepare: the case copied again, the candidate texts written into the copy, Beancount's own
    loader on it, its errors keyed and compared with Beancount's own loader on the case as it is."""
    shutil.copytree(case_dir, written)
    for path, text in files.items():
        (written / Path(path).relative_to(case_dir)).write_bytes(text.encode())
    forget_plugins(case_dir)
    old = loader.load_file(str(case_dir / "main.beancount"))
    forget_plugins(case_dir)
    new = loader.load_file(str(written / "main.beancount"))
    forget_plugins(written)

    # The copy's paths are another folder's: keyed as if they were the case's own; the entries left out (a `document`
    # entry holds the copy's path).
    def plain(made: rows.ErrorRows) -> rows.ErrorRows:
        out: list[rows.Row] = []
        for _, path, line, message, kind, _ in made.errors:
            here = None if path is None else str(path).replace(str(written), str(case_dir))
            out.append((0, here, line, str(message).replace(str(written), str(case_dir)), kind, None))
        return rows.ErrorRows(out, [])

    after = entry_keys.error_keys(plain(rows.error_rows(new[1])))
    return after - entry_keys.error_keys(plain(rows.error_rows(old[1])))


def strip_entries(errors: tuple[contract.NewError, ...]) -> Counter[str]:
    """The new errors keyed as `oracle_new_errors` keys them (the entry left out: the oracle's copy holds other
    paths in its `document` entries)."""
    return entry_keys.error_keys(rows.ErrorRows([(0, e.path, e.line, e.message, e.type, None) for e in errors], []))
