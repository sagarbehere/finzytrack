"""The `txn.batch` producer, part 3 (`ledger.core.txn_batch` with `ledger.core.txn_build`; A-transactions TS4; S1011):
deletes by reference, adds by the engine's one transaction builder, the fold of edits, deletes and adds into one plan,
the identity-key refusals (B-J19, INV-21 (c)), and each booking method's sale added (ADR-0031, I-investments
[JR-M12]).

Every expectation comes from Beancount: its own parse of the new text, its own loader on a written copy for the errors
a plan adds (`oracle_new_errors`) and for the lots a sale books, and the mirror's rows for the targets
(`tests/ledger/lookup.py`). Plans go through `contract.prepare`.
"""

from __future__ import annotations

import shutil
import time
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from beancount import loader
from beancount.core import data
from beancount.parser import parser

from ledger_engine.kernel import booked as bk
from ledger_engine.ledger import contract
from ledger_engine.ledger.core import entry_keys, postings, targets, txn_batch, undo
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.policy import DESKTOP
from tests.ledger.lookup import mirror_of
from tests.ledger.test_contract import (
    CORPUS,
    LOAD_CASES,
    SUFFIXES,
    baseline,
    forget_plugins,
    oracle_new_errors,
    strip_entries,
)
from tests.ledger.test_producers_property import record
from tests.ledger.test_txn_batch import PLUGIN_COPY, PLUGIN_RECUR, Ledger, refusal

pytestmark = [
    pytest.mark.inv("INV-01"),
    pytest.mark.inv("INV-02"),
    pytest.mark.inv("INV-03"),
    pytest.mark.inv("INV-21"),
    pytest.mark.inv("INV-22"),
]

HEAD = (
    'option "operating_currency" "USD"\n'
    "2024-01-01 open Assets:Cash USD\n"
    "2024-01-01 open Expenses:Food USD\n"
    "2024-01-01 open Liabilities:Card USD\n"
    "2024-01-01 open Assets:Bank USD\n"
    "\n"
)
LUNCH = '2024-01-05 * "Shop" "lunch"\n  Expenses:Food  10.50 USD\n  Assets:Cash  -10.50 USD\n'
DINNER = '2024-01-06 * "dinner" ; dinner comment\n  Expenses:Food  20 USD\n  Liabilities:Card\n'
IMPORTED = (
    '2024-01-07 * "Grocer" "imported"\n'
    "  Expenses:Food  30.00 USD\n"
    "  Assets:Bank  -30.00 USD\n"
    '    import-key: "v1:ofx:abc"\n'
)
MAIN = HEAD + LUNCH + "\n" + DINNER + "; a comment after the dinner\n\n" + IMPORTED
ADD: dict[str, Any] = {
    "date": "2024-02-01",
    "flag": "*",
    "payee": "Cafe",
    "narration": "coffee",
    "postings": [{"account": "Expenses:Food", "units": "3.50", "commodity": "USD"}, {"account": "Assets:Cash"}],
}
ADD_TEXT = '2024-02-01 * "Cafe" "coffee"\n  Expenses:Food  3.50 USD\n  Assets:Cash\n'


def make(tmp_path: Path, texts: dict[str, str | bytes] | None = None) -> Ledger:
    return Ledger.make(tmp_path, texts or {"main.beancount": MAIN})


def run(lg: Ledger, lookup: bk.Lookup | None = None, **request: Any) -> sd.Produced | se.Refusal:
    found = lookup or lg.mirror().lookup
    return txn_batch.produce(se.Snapshot(lg.files), request, lg.root, found)


def prepared(lg: Ledger, **request: Any) -> contract.Prepared:
    made = run(lg, **request)
    assert isinstance(made, sd.Produced), made
    out = contract.prepare(lg.files, made, lg.root, baseline(lg.root), DESKTOP)
    forget_plugins(lg.folder)
    assert isinstance(out, contract.Prepared), out
    return out


def after(lg: Ledger, name: str = "main.beancount", **request: Any) -> str:
    texts = {f.path: f.text for f in prepared(lg, **request).files}
    return texts.get(lg.path(name), lg.files[lg.path(name)].decode())


def target(lg: Ledger, narration: str, nth: int = 0) -> dict[str, str]:
    return lg.target(narration, nth)


# ---- deletes ------------------------------------------------------------------------------------------------------


def test_a_delete_removes_the_entrys_lines_and_nothing_else(tmp_path: Path) -> None:
    lg = make(tmp_path)
    made = run(lg, deletes=[target(lg, "dinner")])
    assert isinstance(made, sd.Produced), made
    (edit,) = made.plan.edits
    assert isinstance(edit, se.Delete)
    (removal,) = made.intent.removes
    assert removal.target.lineno == 11
    assert after(lg, deletes=[target(lg, "dinner")]) == MAIN.replace(DINNER, "")


def test_several_deletes_in_one_file_and_in_two_files(tmp_path: Path) -> None:
    other = 'include "other.beancount"\n'
    lg = make(tmp_path, {"main.beancount": other + MAIN, "other.beancount": DINNER.replace("dinner", "supper")})
    out = prepared(lg, deletes=[target(lg, "lunch"), target(lg, "imported"), target(lg, "supper")])
    texts = {f.path: f.text for f in out.files}
    assert texts[lg.path()] == other + MAIN.replace(LUNCH, "").replace(IMPORTED, "")
    assert texts[lg.path("other.beancount")] == ""


@pytest.mark.parametrize("final", [True, False])
def test_a_delete_keeps_crlf_and_a_missing_final_newline(tmp_path: Path, final: bool) -> None:
    text = MAIN.replace("\n", "\r\n")
    if not final:
        text = text.removesuffix("\r\n")
    lg = make(tmp_path, {"main.beancount": text.encode()})
    new = after(lg, deletes=[target(lg, "imported")])
    want = text.replace(IMPORTED.replace("\n", "\r\n"), "") if final else text[: text.index("2024-01-07")]
    assert new == want


def test_a_delete_in_a_pushtag_region_removes_only_the_entry(tmp_path: Path) -> None:
    text = HEAD + "pushtag #trip\n" + LUNCH + "\n" + DINNER + "poptag #trip\n"
    lg = make(tmp_path, {"main.beancount": text})
    assert after(lg, deletes=[target(lg, "lunch")]) == text.replace(LUNCH, "")


def test_a_delete_of_a_changed_or_unknown_target_is_refused(tmp_path: Path) -> None:
    lg = make(tmp_path)
    t = target(lg, "dinner")
    refusal(run(lg, deletes=[{**t, "base": "0" * 64}]), se.Reason.TARGET_CHANGED)
    refusal(run(lg, deletes=[{**t, "content_hash": "0" * 64}]), se.Reason.TARGET_CHANGED)


def test_a_delete_of_a_transaction_a_plugin_repeats_is_refused_like_an_edit(tmp_path: Path) -> None:
    lg = Ledger.make(
        tmp_path,
        {
            "main.beancount": 'option "insert_pythonpath" "TRUE"\nplugin "s1011recur"\n' + MAIN,
            "s1011recur.py": PLUGIN_RECUR,
        },
    )
    lg.files = {p: b for p, b in lg.files.items() if p.endswith(".beancount")}
    m = lg.mirror()
    for shown in ("lunch", "lunch month 1"):
        made = run(lg, m.lookup, deletes=[m.target(shown)])
        assert refusal(made, se.Reason.NOT_EDITABLE).detail == targets.PLUGIN
    assert isinstance(run(lg, m.lookup, deletes=[m.target("dinner")]), sd.Produced)


def test_a_delete_through_an_exact_copy_a_plugin_made_removes_its_source(tmp_path: Path) -> None:
    lg = Ledger.make(
        tmp_path,
        {
            "main.beancount": 'option "insert_pythonpath" "TRUE"\nplugin "s1011copy"\n' + MAIN,
            "s1011copy.py": PLUGIN_COPY,
        },
    )
    lg.files = {p: b for p, b in lg.files.items() if p.endswith(".beancount")}
    m = lg.mirror()
    made = run(lg, m.lookup, deletes=[m.target("lunch", 1)])
    assert isinstance(made, sd.Produced), made
    (r,) = made.intent.removes
    assert r.target.lineno == 9


# ---- adds -----------------------------------------------------------------------------------------------------------


def test_an_add_goes_at_the_roots_end(tmp_path: Path) -> None:
    lg = make(tmp_path)
    assert after(lg, adds=[ADD]) == MAIN + "\n" + ADD_TEXT


def test_an_add_is_routed_by_insert_entry(tmp_path: Path) -> None:
    option = '2023-01-01 custom "fava-option" "insert-entry" "Expenses:Food"\n'
    text = HEAD + option + LUNCH
    lg = make(tmp_path, {"main.beancount": text})
    assert after(lg, adds=[ADD]) == HEAD + ADD_TEXT + "\n" + option + LUNCH


def test_several_adds_at_one_point_go_in_date_order(tmp_path: Path) -> None:
    lg = make(tmp_path)
    later = {**ADD, "date": "2024-03-01", "narration": "later"}
    new = after(lg, adds=[later, ADD])
    assert new == MAIN + "\n" + ADD_TEXT + "\n" + ADD_TEXT.replace("2024-02-01", "2024-03-01").replace(
        "coffee", "later"
    )


@pytest.mark.parametrize("final", [True, False])
def test_an_add_keeps_crlf_and_a_missing_final_newline(tmp_path: Path, final: bool) -> None:
    text = MAIN.replace("\n", "\r\n")
    if not final:
        text = text.removesuffix("\r\n")
    lg = make(tmp_path, {"main.beancount": text.encode()})
    new = after(lg, adds=[ADD])
    assert new == text + ("" if final else "\r\n") + "\r\n" + ADD_TEXT.replace("\n", "\r\n").removesuffix(
        "" if final else "\r\n"
    )


def test_an_add_under_a_root_the_ledger_renamed_is_refused(tmp_path: Path) -> None:
    text = 'option "name_assets" "Aktiva"\n' + HEAD.replace("Assets:", "Aktiva:")
    lg = make(tmp_path, {"main.beancount": text})
    refusal(run(lg, adds=[ADD]), se.Reason.BAD_REQUEST)


def test_an_unbalanced_add_is_planned_with_beancounts_error_listed(tmp_path: Path) -> None:
    """ADR-0067: accounting advises."""
    lg = make(tmp_path)
    value = {**ADD, "postings": [{"account": "Expenses:Food", "units": "3.50", "commodity": "USD"}]}
    out = prepared(lg, adds=[value])
    assert [e.type for e in out.new_errors] == ["ValidationError"]


# ---- the fold -------------------------------------------------------------------------------------------------------


def test_edits_deletes_and_adds_fold_into_one_plan(tmp_path: Path) -> None:
    lg = make(tmp_path)
    request: dict[str, Any] = {
        "edits": [{"target": target(lg, "lunch"), "narration": "lunch out"}],
        "deletes": [target(lg, "dinner")],
        "adds": [ADD],
    }
    made = run(lg, **request)
    assert isinstance(made, sd.Produced), made
    assert sorted(type(e).__name__ for e in made.plan.edits) == ["Delete", "Insert", "Replace"]
    assert (len(made.intent.replaces), len(made.intent.removes), len(made.intent.inserts)) == (1, 1, 1)
    new = after(lg, **request)
    assert new == MAIN.replace('"lunch"', '"lunch out"').replace(DINNER, "") + "\n" + ADD_TEXT


def test_a_transaction_both_edited_and_deleted_or_deleted_twice_is_refused(tmp_path: Path) -> None:
    lg = make(tmp_path)
    t = target(lg, "dinner")
    made = run(lg, edits=[{"target": t, "narration": "x"}], deletes=[t])
    assert refusal(made, se.Reason.BAD_REQUEST).detail == txn_batch.BOTH
    assert refusal(run(lg, deletes=[t, t]), se.Reason.BAD_REQUEST).detail == txn_batch.TWICE


@pytest.mark.parametrize(
    "request_",
    [
        {},
        {"edits": []},
        {"edits": [], "deletes": [], "adds": []},
        {"deletes": "x"},
        {"adds": {"date": "2024-01-01"}},
        {"deletes": [{"id": "x"}]},
        {"deletes": [{"id": "x", "content_hash": "y", "base": None}]},
        {"other": []},
        {"adds": [{**ADD, "flag": "xx"}]},
    ],
    ids=str,
)
def test_a_request_of_another_shape_is_refused(tmp_path: Path, request_: dict[str, Any]) -> None:
    lg = make(tmp_path)
    refusal(run(lg, **request_), se.Reason.BAD_REQUEST)


def test_a_saved_delete_and_add_are_undone_to_the_bytes_before(tmp_path: Path) -> None:
    lg = make(tmp_path)
    out = prepared(lg, deletes=[target(lg, "dinner"), target(lg, "lunch")], adds=[ADD])
    saved = {**lg.files, **{f.path: f.text.encode() for f in out.files}}
    for p, b in saved.items():
        Path(p).write_bytes(b)
    made = undo.produce(se.Snapshot(saved), {"change": record("c" * 32, out), "later": []}, lg.root)
    assert isinstance(made, sd.Produced), made
    back = contract.prepare(saved, made, lg.root, Counter(), DESKTOP)
    assert isinstance(back, contract.Prepared), back
    assert {f.path: f.text.encode() for f in back.files} == {lg.root: lg.files[lg.root]}


# ---- identity keys (B-J19, INV-21 (c)) --------------------------------------------------------------------------


def test_a_delete_of_an_imported_transaction_takes_its_key_with_it(tmp_path: Path) -> None:
    lg = make(tmp_path)
    assert after(lg, deletes=[target(lg, "imported")]) == MAIN.replace(IMPORTED, "")


def test_removing_the_posting_that_carries_an_identity_key_is_refused(tmp_path: Path) -> None:
    lg = make(tmp_path)
    t = target(lg, "imported")
    made = run(lg, edits=[{"target": t, "postings": [{"remove": 1}, {"add": {"account": "Assets:Cash"}}]}])
    refusal(made, se.Reason.IDENTITY_KEY)
    # the other posting, and the keyed posting's own parts, still edit
    ok = run(lg, edits=[{"target": t, "postings": [{"remove": 0}, {"index": 1, "account": "Assets:Cash"}]}])
    assert isinstance(ok, sd.Produced), ok


@pytest.mark.parametrize("on", ["transaction", "posting"])
def test_an_add_carrying_an_identity_key_is_refused(tmp_path: Path, on: str) -> None:
    lg = make(tmp_path)
    key = [{"key": "import-key", "kind": "text", "value": "v1:ofx:new"}]
    if on == "transaction":
        value = {**ADD, "meta": key}
    else:
        value = {**ADD, "postings": [{**ADD["postings"][0], "meta": key}, ADD["postings"][1]]}
    refusal(run(lg, adds=[value]), se.Reason.IDENTITY_KEY)


def test_an_add_with_metadata_writes_it_typed(tmp_path: Path) -> None:
    lg = make(tmp_path)
    value = {
        **ADD,
        "meta": [{"key": "memo", "kind": "text", "value": "with Ana"}],
        "postings": [
            {**ADD["postings"][0], "meta": [{"key": "rate", "kind": "number", "value": "1.50"}]},
            ADD["postings"][1],
        ],
    }
    new = after(lg, adds=[value])
    assert new.endswith(
        '2024-02-01 * "Cafe" "coffee"\n  memo: "with Ana"\n  Expenses:Food  3.50 USD\n    rate: 1.50\n  Assets:Cash\n'
    )


# ---- each booking method's sale, added (ADR-0031; I-investments [JR-M12]) ----------------------------------------


def fragment(method: str, lots: int = 2) -> str:
    buys = [
        '2024-01-02 * "buy a"\n  Assets:Broker  10 VTI {100.00 USD, 2024-01-02, "a"}\n  Assets:Cash\n',
        '2024-01-03 * "buy b"\n  Assets:Broker  10 VTI {120.00 USD, 2024-01-03, "b"}\n  Assets:Cash\n',
    ][:lots]
    return (
        'option "operating_currency" "USD"\n'
        "2024-01-01 open Assets:Cash USD\n"
        "2024-01-01 open Income:Gains USD\n"
        f'2024-01-01 open Assets:Broker "{method}"\n\n' + "\n".join(buys)
    )


def sale(cost: dict[str, Any], units: str = "-5") -> dict[str, Any]:
    return {
        "date": "2024-02-01",
        "flag": "*",
        "narration": "sell",
        "postings": [
            {
                "account": "Assets:Broker",
                "units": units,
                "commodity": "VTI",
                "cost": cost,
                "price": {"form": "@", "number": "130.00", "currency": "USD"},
            },
            {"account": "Assets:Cash", "units": str(-130 * int(units)) + ".00", "commodity": "USD"},
            {"account": "Income:Gains"},
        ],
    }


EMPTY: dict[str, Any] = {"form": "{}"}
DATE_B: dict[str, Any] = {"form": "{}", "date": "2024-01-03"}
LABEL_A: dict[str, Any] = {"form": "{}", "label": "a"}
NO_LOT: dict[str, Any] = {"form": "{}", "date": "2024-01-09"}
TOTAL_A: dict[str, Any] = {"form": "{{}}", "total": "500.00", "currency": "USD"}

# (method, lots held, cost spec, units) -> the per-unit costs Beancount books, or the error it reports (it then books
# no posting of the sale). From Beancount 3.2.3 itself (S1011's spike); the test checks each against Beancount's
# loader on the written copy.
BOOKING: list[tuple[str, int, dict[str, Any], str, tuple[str, ...] | str]] = [
    ("FIFO", 2, EMPTY, "-5", ("100.00",)),
    ("FIFO", 2, EMPTY, "-15", ("100.00", "120.00")),
    ("FIFO", 2, DATE_B, "-5", ("120.00",)),
    ("FIFO", 2, NO_LOT, "-5", "ReductionError"),
    ("FIFO", 2, EMPTY, "-25", "AmbiguousMatchError"),
    ("LIFO", 2, EMPTY, "-5", ("120.00",)),
    ("LIFO", 2, LABEL_A, "-5", ("100.00",)),
    ("HIFO", 2, EMPTY, "-5", ("120.00",)),
    ("STRICT", 1, EMPTY, "-5", ("100.00",)),
    ("STRICT", 2, EMPTY, "-5", "AmbiguousMatchError"),
    ("STRICT", 2, DATE_B, "-5", ("120.00",)),
    ("STRICT", 2, LABEL_A, "-5", ("100.00",)),
    ("STRICT", 2, TOTAL_A, "-5", ("100.00",)),
    ("STRICT_WITH_SIZE", 2, EMPTY, "-5", "AmbiguousMatchError"),
    ("STRICT_WITH_SIZE", 2, EMPTY, "-10", ("100.00",)),
    ("NONE", 2, EMPTY, "-5", "InterpolationError"),
    ("NONE", 2, TOTAL_A, "-5", ("100.00",)),
    ("AVERAGE", 2, EMPTY, "-5", "AmbiguousMatchError"),
]


@pytest.mark.parametrize(("method", "lots", "cost", "units", "books"), BOOKING, ids=lambda v: str(v))
def test_an_added_sale_books_as_beancount_books_it_under_each_method(
    tmp_path: Path, method: str, lots: int, cost: dict[str, Any], units: str, books: tuple[str, ...] | str
) -> None:
    """A sale the builder writes is planned whatever Beancount books: its lots by the account's method, or its error
    listed (ADR-0067; the owner, 2026-12-17, "Show later only": a sale Beancount books no posting of is saved with
    its error, never refused). The listed errors are Beancount's own on the written copy."""
    text = fragment(method, lots)
    lg = make(tmp_path, {"main.beancount": text})
    out = prepared(lg, adds=[sale(cost, units)])
    files = {f.path: f.text for f in out.files}
    assert strip_entries(out.new_errors) == oracle_new_errors(lg.folder, tmp_path / "written", files)
    entries, errors, _ = loader.load_file(str(tmp_path / "written" / "main.beancount"))
    (sold,) = [e for e in entries if isinstance(e, data.Transaction) and e.narration == "sell"]
    if isinstance(books, str):
        assert [type(e).__name__ for e in errors] == [books]
        assert sold.postings == []  # Beancount books none of it: BL-1013 is to show such a sale
        return
    assert errors == []
    got = [str(getattr(p.cost, "number", None)) for p in sold.postings if p.account == "Assets:Broker"]
    assert tuple(got) == books


def test_a_buy_at_a_total_cost_with_a_date_and_a_label(tmp_path: Path) -> None:
    lg = make(tmp_path, {"main.beancount": fragment("FIFO", 0)})
    value = {
        "date": "2024-01-04",
        "flag": "*",
        "narration": "bring",
        "postings": [
            {
                "account": "Assets:Broker",
                "units": "10",
                "commodity": "VTI",
                "cost": {"form": "{{}}", "total": "1046.10", "currency": "USD", "date": "2024-01-02", "label": "stmt"},
            },
            {"account": "Assets:Cash", "units": "-1046.10", "commodity": "USD"},
        ],
    }
    out = prepared(lg, adds=[value])
    assert out.new_errors == ()
    (new,) = [f.text for f in out.files]
    assert '  Assets:Broker  10 VTI {{1046.10 USD, 2024-01-02, "stmt"}}\n' in new


# ---- the D1 write corpus ----------------------------------------------------------------------------------------


def corpus_case(case: str, tmp_path: Path) -> str:
    """Each case: its first written transaction deleted and one transaction added on that transaction's first two
    accounts, checked against Beancount's parse and loader; `none` when the case has no transaction with two
    postings, `not editable` for one in an `.asc` file (ADR-0059)."""
    case_dir = tmp_path / "case"
    shutil.copytree(CORPUS / case, case_dir, ignore=shutil.ignore_patterns("__pycache__"))
    suffixes = (*SUFFIXES, ".asc")
    current = {str(p): p.read_bytes() for p in sorted(case_dir.rglob("*")) if p.is_file() and p.name.endswith(suffixes)}
    root = str(case_dir / "main.beancount")
    current = {root: current.pop(root), **current}
    found: tuple[str, data.Transaction] | None = None
    for path, b in current.items():
        for e in parser.parse_string(b.decode(), path)[0]:
            if found is None and isinstance(e, data.Transaction) and len(e.postings) >= 2:
                found = (path, e)
    forget_plugins(case_dir)
    m = mirror_of(root, {p: b for p, b in current.items() if not p.endswith(".asc")})
    forget_plugins(case_dir)
    if found is None:
        return "none"
    path, written = found
    digest = entry_keys.digest(entry_keys.entry_key(written))
    rows = [r for r in m.rows if r["transaction_key_digest"] == digest]
    assert rows, case
    ref = {"id": rows[0]["transaction_id"], "content_hash": rows[0]["transaction_content_hash"], "base": digest}
    first, second = written.postings[0].account, written.postings[1].account
    add = {
        "date": "2099-01-01",
        "flag": "*",
        "narration": "s1011",
        "postings": [{"account": first, "units": "1.00", "commodity": "USD"}, {"account": second}],
    }
    made = txn_batch.produce(se.Snapshot(current), {"deletes": [ref], "adds": [add]}, root, m.lookup)
    if path.endswith(".asc"):
        assert refusal(made, se.Reason.NOT_EDITABLE), case
        return "not editable"
    assert isinstance(made, sd.Produced), (case, made)
    base = baseline(root)
    forget_plugins(case_dir)
    out = contract.prepare(current, made, root, base, DESKTOP)
    forget_plugins(case_dir)
    assert isinstance(out, contract.Prepared), (case, out)
    files = {f.path: f.text for f in out.files}
    assert strip_entries(out.new_errors) == oracle_new_errors(case_dir, tmp_path / "errors", files), case
    want: Counter[str] = Counter()
    got: Counter[str] = Counter()
    for p, b in current.items():
        if p.endswith(".asc"):
            continue
        want += Counter(entry_keys.entry_key(e) for e in parser.parse_string(b.decode(), p)[0])
        got += Counter(entry_keys.entry_key(e) for e in parser.parse_string(files.get(p, b.decode()), p)[0])
    want -= Counter([entry_keys.entry_key(written)])
    added = got - want
    assert sum(added.values()) == 1, case
    assert not (want - got), case
    return "deleted and added"


def test_the_d1_corpus_deletes_a_transaction_and_adds_one_as_beancount_reads_them(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """Every `load` case of the D1 write corpus (no parametrize: a case cannot be switched off by an empty list); the
    counts are the population recorded in the S1011 journal's Hand-off."""
    failures: list[str] = []
    outcomes: Counter[str] = Counter()
    for case in LOAD_CASES:
        try:
            outcomes[corpus_case(case, tmp_path_factory.mktemp(case))] += 1
        except AssertionError as err:
            failures.append(f"{case}: {err}")
    assert failures == []
    assert len(LOAD_CASES) == 17
    assert outcomes == {"deleted and added": 14, "none": 2, "not editable": 1}


# ---- the scale (B.2.8: one sorted pass per file) -----------------------------------------------------------------


def _deletes_seconds(tmp_path: Path, n: int) -> float:
    body = "".join(f'2024-01-{1 + i % 28:02d} * "t{i}"\n  Expenses:Food  1.00 USD\n  Assets:Cash\n\n' for i in range(n))
    lg = make(tmp_path, {"main.beancount": HEAD + body})
    m = lg.mirror()
    refs = [m.target(f"t{i}") for i in range(n)]
    start = time.perf_counter()
    made = run(lg, m.lookup, deletes=refs)
    seconds = time.perf_counter() - start
    assert isinstance(made, sd.Produced), made
    assert len(made.intent.removes) == n
    return seconds


def test_deletes_scale_with_their_count_not_its_square(tmp_path_factory: pytest.TempPathFactory) -> None:
    """Relative, never a fixed number of seconds (owner: relative hang detection): ten times the deletes in one file
    take well under a hundred times as long (linear is about ten)."""
    _deletes_seconds(tmp_path_factory.mktemp("warm"), 50)
    small = _deletes_seconds(tmp_path_factory.mktemp("small"), 200)
    large = _deletes_seconds(tmp_path_factory.mktemp("large"), 2000)
    assert large / small < 40, (small, large)


def test_the_brief_numbers_are_beancounts(tmp_path: Path) -> None:
    """The brief's example: Beancount books the sale's lot and fills in the gain."""
    lg = make(tmp_path, {"main.beancount": fragment("FIFO", 2).replace('"sell"', '"Broker" "sell"')})
    brief = {
        "date": "2024-03-01",
        "flag": "*",
        "payee": "Broker",
        "narration": "sell",
        "postings": [
            {
                "account": "Assets:Broker",
                "units": "-5",
                "commodity": "VTI",
                "cost": {"form": "{}"},
                "price": {"form": "@", "number": "120.00", "currency": "USD"},
            },
            {"account": "Assets:Cash", "units": "600.00", "commodity": "USD"},
            {"account": "Income:Gains"},
        ],
    }
    out = prepared(lg, adds=[brief])
    assert out.new_errors == ()
    assert "  Assets:Broker  -5 VTI {} @ 120.00 USD\n  Assets:Cash  600.00 USD\n  Income:Gains\n" in out.files[0].text
    written = tmp_path / "written.beancount"
    written.write_text(out.files[0].text)
    entries, _, _ = loader.load_file(str(written))
    (sold,) = [e for e in entries if isinstance(e, data.Transaction) and e.narration == "sell"]
    gain = next(p for p in sold.postings if p.account == "Income:Gains")
    assert getattr(gain.units, "number", None) == Decimal("-100.00")  # 5 x (120.00 - 100.00), FIFO's lot


def test_a_request_with_a_key_besides_edits_deletes_and_adds_is_refused(tmp_path: Path) -> None:
    lg = make(tmp_path)
    t = target(lg, "dinner")
    refusal(run(lg, deletes=[t], other=[]), se.Reason.BAD_REQUEST)
    assert isinstance(run(lg, deletes=[t]), sd.Produced)


@pytest.mark.parametrize("key", sorted(txn_batch.IDENTITY_KEYS))
def test_removing_a_posting_that_carries_any_identity_key_is_refused(tmp_path: Path, key: str) -> None:
    """The verifier's F2 (`test_a25_…`): every identity key, not only `import-key`."""
    lg = make(tmp_path, {"main.beancount": MAIN.replace("import-key", key)})
    t = target(lg, "imported")
    made = run(lg, edits=[{"target": t, "postings": [{"remove": 1}, {"add": {"account": "Assets:Cash"}}]}])
    refusal(made, se.Reason.IDENTITY_KEY)


@pytest.mark.parametrize("on", ["transaction", "posting"])
def test_an_adds_account_value_under_a_root_the_ledger_renamed_is_refused_at_the_plan(tmp_path: Path, on: str) -> None:
    """The verifier's F4: held to the ledger's roots as an edit's `account` value is, never left to the contract."""
    text = 'option "name_assets" "Aktiva"\n' + HEAD.replace("Assets:", "Aktiva:")
    lg = make(tmp_path, {"main.beancount": text})
    value = {**ADD, "postings": [ADD["postings"][0], {"account": "Liabilities:Card"}]}
    meta = [{"key": "pair", "kind": "account", "value": "Assets:Cash"}]
    if on == "transaction":
        value["meta"] = meta
    else:
        value["postings"] = [{**value["postings"][0], "meta": meta}, value["postings"][1]]
    refusal(run(lg, adds=[value]), se.Reason.BAD_REQUEST)
    ok = [{"key": "pair", "kind": "account", "value": "Expenses:Food"}]
    near = {**value, "meta": ok, "postings": [ADD["postings"][0], {"account": "Liabilities:Card"}]}
    assert isinstance(run(lg, adds=[near]), sd.Produced)  # a root the ledger did not rename


# ---- units left out under a cost (S1011 red team RT-1) -------------------------------------------------------------


DATELESS_BUY: dict[str, Any] = {
    "date": "2024-01-10",
    "flag": "*",
    "narration": "buy",
    "postings": [
        {
            "account": "Assets:Broker",
            "units": None,
            "commodity": "VTI",
            "cost": {"form": "{}", "per": "100.00", "currency": "USD"},
        },
        {"account": "Assets:Cash", "units": "-300.00", "commodity": "USD"},
    ],
}


def test_beancount_cannot_load_a_dateless_lot_before_a_fifo_sale(tmp_path: Path) -> None:
    """The hazard RT-1 found, Beancount alone: units it fills in under a cost make a lot with no date, and a later
    FIFO reduction makes its loader raise."""
    text = fragment("FIFO", 1) + (
        '\n2024-01-10 * "buy"\n  Assets:Broker  VTI {100.00 USD}\n  Assets:Cash  -300.00 USD\n\n'
        '2024-02-01 * "sell"\n  Assets:Broker  -12 VTI {}\n  Assets:Cash  1320.00 USD\n  Income:Gains\n'
    )
    path = tmp_path / "hazard.beancount"
    path.write_text(text)
    with pytest.raises(TypeError):
        loader.load_file(str(path))


@pytest.mark.parametrize("method", ["FIFO", "LIFO", "HIFO", "STRICT"])
def test_an_add_leaving_units_out_under_a_cost_is_refused(tmp_path: Path, method: str) -> None:
    lg = make(tmp_path, {"main.beancount": fragment(method, 1)})
    made = run(lg, adds=[DATELESS_BUY])
    assert refusal(made, se.Reason.BAD_REQUEST).detail == postings.UNITS_UNDER_COST
    written = {**DATELESS_BUY, "postings": [{**DATELESS_BUY["postings"][0], "units": "3"}, DATELESS_BUY["postings"][1]]}
    assert prepared(lg, adds=[written]).new_errors == ()  # the near miss: the units written


def test_an_edit_leaving_units_out_under_a_cost_is_refused(tmp_path: Path) -> None:
    """The shared rule (`postings.booking_refusal`): TS3's posting edit passes through it too."""
    lg = make(tmp_path, {"main.beancount": fragment("FIFO", 1)})
    t = target(lg, "buy a")
    made = run(
        lg,
        edits=[
            {
                "target": t,
                "postings": [{"index": 0, "units": None}, {"index": 1, "units": "-1000.00", "commodity": "USD"}],
            }
        ],
    )
    assert refusal(made, se.Reason.BAD_REQUEST).detail == postings.UNITS_UNDER_COST
    near = run(lg, edits=[{"target": t, "postings": [{"index": 0, "units": "9"}]}])
    assert isinstance(near, sd.Produced), near


def test_a_posting_already_written_with_units_left_out_under_a_cost_is_left_to_beancount(tmp_path: Path) -> None:
    """As S1010's V2-3 for zero units: only a posting the edit sets or adds is held, so a narration edit of such a
    hand-typed transaction still plans."""
    text = fragment("FIFO", 0) + '2024-01-10 * "buy"\n  Assets:Broker  VTI {100.00 USD}\n  Assets:Cash  -300.00 USD\n'
    lg = make(tmp_path, {"main.beancount": text})
    t = target(lg, "buy")
    assert isinstance(run(lg, edits=[{"target": t, "narration": "bought"}]), sd.Produced)
    made = run(lg, edits=[{"target": t, "postings": [{"index": 1, "account": "Liabilities:Card"}]}])
    assert isinstance(made, sd.Produced), made


def test_an_edit_leaving_units_out_under_a_dateless_per_unit_cost_is_refused(tmp_path: Path) -> None:
    """Round 2, V2-2: the hazard RT-1 names on the edit path (a per-unit cost with no date written: Beancount would
    book a lot with no date), beside the dated case above."""
    text = fragment("FIFO", 0) + '2024-01-10 * "buy"\n  Assets:Broker  3 VTI {100.00 USD}\n  Assets:Cash  -300.00 USD\n'
    lg = make(tmp_path, {"main.beancount": text})
    t = target(lg, "buy")
    made = run(lg, edits=[{"target": t, "postings": [{"index": 0, "units": None}]}])
    assert refusal(made, se.Reason.BAD_REQUEST).detail == postings.UNITS_UNDER_COST
    near = run(lg, edits=[{"target": t, "postings": [{"index": 0, "units": "4"}, {"index": 1, "units": "-400.00"}]}])
    assert isinstance(near, sd.Produced), near
