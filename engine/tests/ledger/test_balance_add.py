"""The `balance.add` producer (`ledger.core.balance_add`; intent-table row `balance.add`; ADR-0009; A-accounts AC4,
S2000): one `balance` per listed commodity on the date asked and, when asked, one `pad` the day before, against
Beancount itself (INV-02).

The text and the request rules are tested on the producer alone; the plans through `contract.prepare` on hand-written
ledgers; the D1 write corpus at the end, every `load` case with one check (and its pad) on the case's first opened
account, each checked against Beancount's own loader on a copy with the candidate written.
"""

from __future__ import annotations

import datetime
import hashlib
import shutil
import unicodedata
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from beancount.core import data
from beancount.parser import parser

from ledger_engine.ledger import contract, preview
from ledger_engine.ledger.core import balance_add, entry_keys
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.policy import DESKTOP
from tests.ledger.test_contract import (
    CORPUS,
    LOAD_CASES,
    SUFFIXES,
    baseline,
    forget_plugins,
    ok,
    oracle_new_errors,
    refused,
    strip_entries,
)
from tests.ledger.test_txn_add import beancount_sums, oracle_deltas, ours

pytestmark = [
    pytest.mark.inv("INV-01"),
    pytest.mark.inv("INV-02"),
    pytest.mark.inv("INV-06"),
    pytest.mark.inv("INV-22"),
]

MAIN = (
    'option "operating_currency" "EUR"\n'
    "2024-01-01 open Assets:Bank EUR,USD\n"
    "2024-01-01 open Equity:Adjustments\n"
    "2024-01-01 open Income:Salary\n"
    "\n"
    '2024-01-05 * "Employer" "pay"\n'
    "  Assets:Bank  100.00 EUR\n"
    "  Income:Salary  -100.00 EUR\n"
)


def req(**over: Any) -> dict[str, Any]:
    """A check of 100.00 EUR at the start of 2024-02-01 (the end of 2024-01-31), no pad."""
    base: dict[str, Any] = {
        "account": "Assets:Bank",
        "date": "2024-02-01",
        "amounts": [{"number": "100.00", "commodity": "EUR"}],
        "pad_from": None,
    }
    return {**base, **over}


def amt(number: str = "100.00", commodity: str = "EUR") -> dict[str, Any]:
    return {"number": number, "commodity": commodity}


def write(tmp_path: Path, files: Mapping[str, str] | None = None, main: str = MAIN) -> tuple[str, dict[str, bytes]]:
    folder = tmp_path / "L"
    folder.mkdir()
    texts = {"main.beancount": main, **(files or {})}
    for name, text in texts.items():
        (folder / name).write_bytes(text.encode())
    root = str(folder / "main.beancount")
    return root, {str(folder / n): (folder / n).read_bytes() for n in texts}


def prepare(
    root: str, current: Mapping[str, bytes], request: Mapping[str, Any]
) -> contract.Prepared | contract.Refused:
    made = balance_add.produce(se.Snapshot(current), request, root)
    if isinstance(made, se.Refusal):
        return contract.Refused("plan", str(made.reason), made.path, made.detail)
    return contract.prepare(current, made, root, baseline(root), DESKTOP, baseline_sums=beancount_sums(root))


def texts(**over: Any) -> tuple[str, ...]:
    r = balance_add.request_of(req(**over))
    assert isinstance(r, balance_add.Request), r
    return balance_add.texts_of(r)


# ---- the text ------------------------------------------------------------------------------------------------------


def test_one_check_is_one_balance_line_with_the_amount_as_given() -> None:
    assert texts() == ("2024-02-01 balance Assets:Bank  100.00 EUR\n",)


def test_a_check_of_several_commodities_is_one_line_each_in_the_requests_order() -> None:
    got = texts(amounts=[amt("100.00", "EUR"), amt("-5", "USD")])
    assert got == ("2024-02-01 balance Assets:Bank  100.00 EUR\n", "2024-02-01 balance Assets:Bank  -5 USD\n")


def test_the_pad_is_dated_the_day_before_the_check_and_comes_first() -> None:
    got = texts(pad_from="Equity:Adjustments")
    assert got == (
        "2024-01-31 pad Assets:Bank Equity:Adjustments\n",
        "2024-02-01 balance Assets:Bank  100.00 EUR\n",
    )


def test_one_pad_serves_every_commodity_of_the_check() -> None:
    got = texts(amounts=[amt("1.00", "EUR"), amt("2.00", "USD")], pad_from="Equity:Adjustments")
    assert [t.split()[1] for t in got] == ["pad", "balance", "balance"]


@pytest.mark.parametrize("number", ["6992.505", "-1212.65", "25", "0", "0.000", "1" + "0" * 40 + ".5"])
def test_every_number_is_written_and_read_back_exactly_as_given(number: str) -> None:
    (t,) = texts(amounts=[amt(number)])
    entries, errors, _ = parser.parse_string(t)
    assert errors == []
    (b,) = entries
    assert isinstance(b, data.Balance)
    assert b.amount.number is not None
    assert b.amount.number.as_tuple() == Decimal(number).as_tuple()  # digits and scale: never rounded or padded here
    assert b.tolerance is None
    assert set(b.meta) == {"filename", "lineno"}


# ---- the request rules -------------------------------------------------------------------------------------------

BAD: list[tuple[str, dict[str, Any]]] = [
    ("a key missing", {k: v for k, v in req().items() if k != "pad_from"}),
    ("an extra key", {**req(), "tolerance": "0.01"}),
    ("not a date", req(date="2024-2-1")),
    ("no real date", req(date="2024-02-30")),
    ("the first day with a pad: no day before", req(date="0001-01-01", pad_from="Equity:Adjustments")),
    ("no amounts", req(amounts=[])),
    ("amounts not a list", req(amounts={"number": "1", "commodity": "EUR"})),
    ("more than 100 amounts", req(amounts=[amt("1", f"C{i:03d}") for i in range(101)])),
    ("a commodity twice", req(amounts=[amt("1", "EUR"), amt("2", "EUR")])),
    ("an amount without its commodity", req(amounts=[{"number": "1"}])),
    ("an amount with an extra key", req(amounts=[{"number": "1", "commodity": "EUR", "tolerance": "0.01"}])),
    ("grouping", req(amounts=[amt("1,000.00")])),
    ("a plus sign", req(amounts=[amt("+5")])),
    ("an exponent", req(amounts=[amt("1e3")])),
    ("an expression", req(amounts=[amt("2*3")])),
    ("a number given as a JSON number", req(amounts=[{"number": 5, "commodity": "EUR"}])),
    ("a negative zero", req(amounts=[amt("-0.00")])),
    ("more than 64 digits", req(amounts=[amt("9" * 65)])),
    # Beancount negates a written number in its 28-digit context: a longer negative would be booked rounded (as
    # `txn_add`'s DS-F1), so the read-back refuses it (S2000 self-mutation: `engine-readback-number-loose`)
    ("a negative of more than 28 digits", req(amounts=[amt("-" + "1" * 30 + ".25")])),
    ("an account that is no name", req(account="Assets Bank")),
    ("a commodity with a space", req(amounts=[amt("1", "E UR")])),
    ("a pad source that is no text", req(pad_from=5)),
    ("an account with a zero-width space", req(account="Assets:Bank​")),
    ("a commodity with a joiner", req(amounts=[amt("1", "EUR‍")])),
    ("a pad source not in NFC", req(pad_from=unicodedata.normalize("NFD", "Equity:Café"))),
    ("an account Beancount's grammar refuses", req(account="assets:bank")),
    ("a commodity Beancount's grammar refuses", req(amounts=[amt("1", "eur")])),
]


@pytest.mark.parametrize(("why", "asked"), BAD, ids=[w for w, _ in BAD])
def test_a_request_that_is_not_one_valid_check_is_refused_and_nothing_is_planned(
    why: str, asked: dict[str, Any], tmp_path: Path
) -> None:
    root, current = write(tmp_path)
    out = balance_add.produce(se.Snapshot(current), asked, root)
    assert isinstance(out, se.Refusal), why
    assert out.reason == se.Reason.BAD_REQUEST, (why, out)


GOOD: list[tuple[str, dict[str, Any]]] = [
    ("one amount", req()),
    ("a hundred amounts", req(amounts=[amt("1", f"C{i:03d}") for i in range(100)])),
    ("64 digits", req(amounts=[amt("9" * 64)])),
    ("a zero", req(amounts=[amt("0")])),
    ("a pad from the account itself (Beancount's to judge)", req(pad_from="Assets:Bank")),
    ("the first day without a pad", req(date="0001-01-01")),
    ("an NFC name beyond ASCII", req(account="Assets:Café")),
]


@pytest.mark.parametrize(("why", "asked"), GOOD, ids=[w for w, _ in GOOD])
def test_the_valid_requests_pass_the_rules(why: str, asked: dict[str, Any]) -> None:
    assert isinstance(balance_add.request_of(asked), balance_add.Request), why


def test_read_back_refuses_a_text_beancount_reads_otherwise() -> None:
    """The read-back is the rule, not the shape alone: a text whose parse is not the request is refused."""
    r = balance_add.request_of(req(pad_from="Equity:Adjustments"))
    assert isinstance(r, balance_add.Request)
    pad, check = balance_add.texts_of(r)
    assert balance_add.reads_as(pad, r, None)
    assert balance_add.reads_as(check, r, r.amounts[0])
    assert not balance_add.reads_as(check.replace("100.00", "100.0"), r, r.amounts[0])
    assert not balance_add.reads_as(check.replace("2024-02-01", "2024-02-02"), r, r.amounts[0])
    assert not balance_add.reads_as(check.replace("EUR", "USD"), r, r.amounts[0])
    assert not balance_add.reads_as(check.replace("100.00 EUR", "100.00 ~ 0.01 EUR"), r, r.amounts[0])
    assert not balance_add.reads_as(check + "  memo: 1\n", r, r.amounts[0])
    assert not balance_add.reads_as(pad.replace("2024-01-31", "2024-01-30"), r, None)
    assert not balance_add.reads_as(pad.replace("Equity:Adjustments", "Income:Salary"), r, None)
    assert not balance_add.reads_as(check, r, None)  # a balance is no pad
    assert not balance_add.reads_as(pad, r, r.amounts[0])  # a pad is no balance


# ---- plans through the contract ----------------------------------------------------------------------------------


def test_a_check_goes_to_the_root_files_end_and_nothing_else_changes(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    out = ok(prepare(root, current, req()))
    (f,) = out.files
    assert f.path == root
    assert f.text == MAIN + "\n2024-02-01 balance Assets:Bank  100.00 EUR\n"
    assert out.new_errors == ()
    assert out.net_effect == ()


def test_a_padded_check_writes_the_pad_then_the_checks_and_the_pad_fills_the_difference(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    asked = req(amounts=[amt("130.00")], pad_from="Equity:Adjustments")
    out = ok(prepare(root, current, asked))
    (f,) = out.files
    # at a file's end each new entry follows a blank line (`source_edit`'s rule 5, as for every insert there)
    assert f.text == (
        MAIN + "\n2024-01-31 pad Assets:Bank Equity:Adjustments\n\n2024-02-01 balance Assets:Bank  130.00 EUR\n"
    )
    assert out.new_errors == ()
    assert {(d.account, d.commodity, d.delta) for d in out.net_effect or ()} == {
        ("Assets:Bank", "EUR", "30.00"),
        ("Equity:Adjustments", "EUR", "-30.00"),
    }


def test_the_intended_change_is_exactly_the_inserted_entries(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    asked = req(amounts=[amt("100.00"), amt("0", "USD")], pad_from="Equity:Adjustments")
    made = balance_add.produce(se.Snapshot(current), asked, root)
    assert isinstance(made, sd.Produced)
    r = balance_add.request_of(asked)
    assert isinstance(r, balance_add.Request)
    want = {entry_keys.key_of_text(t, root) for t in balance_add.texts_of(r)}
    assert {i.key for i in made.intent.inserts} == want
    assert len(made.intent.inserts) == 3
    assert made.intent.replaces == ()
    assert made.intent.removes == ()
    assert all(isinstance(e, se.Insert) for e in made.plan.edits)


def test_a_check_that_does_not_agree_is_planned_with_beancounts_error_listed(tmp_path: Path) -> None:
    """ADR-0067: a check that fails is advice ("Save anyway" keeps it as a reminder); Beancount's error is listed
    with the check's account and date, as the guard and the review read it."""
    root, current = write(tmp_path)
    out = ok(prepare(root, current, req(amounts=[amt("90.00")])))
    (e,) = out.new_errors
    assert e.type == "BalanceError"
    assert (e.account, str(e.date)) == ("Assets:Bank", "2024-02-01")


def test_a_check_before_the_account_opens_is_planned_with_the_error_listed(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    out = ok(prepare(root, current, req(date="2023-06-01", amounts=[amt("0.00")])))
    assert {e.type for e in out.new_errors} == {"ValidationError"}


def test_a_pad_the_check_does_not_need_is_planned_with_its_error_listed(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    out = ok(prepare(root, current, req(pad_from="Equity:Adjustments")))
    assert {e.type for e in out.new_errors} == {"PadError"}  # the balance already agrees: the pad is unused


def test_a_new_check_between_a_pad_and_its_old_check_is_planned_and_the_old_check_breaks(tmp_path: Path) -> None:
    """A pad fills up to its next check. A new check placed between an older pad and the check it served takes the
    pad over, so the old check can fail: Beancount's error names it (the guard of shared-layer §3.4 reports it)."""
    main = MAIN + "2024-01-10 pad Assets:Bank Equity:Adjustments\n2024-03-01 balance Assets:Bank  150.00 EUR\n"
    root, current = write(tmp_path, main=main)
    out = ok(prepare(root, current, req(amounts=[amt("100.00")])))
    broken = [e for e in out.new_errors if e.type == "BalanceError"]
    assert [(e.account, str(e.date)) for e in broken] == [("Assets:Bank", "2024-03-01")]


def test_an_insert_entry_option_routes_each_entry_by_its_own_accounts(tmp_path: Path) -> None:
    """Fava's rule per entry: a check by its account; a pad by its account, then its source."""
    option = '2024-01-01 custom "fava-option" "insert-entry" "Assets:Bank"\n'
    bank = "; the bank\n" + option
    main = MAIN + 'include "bank.beancount"\n'
    root, current = write(tmp_path, {"bank.beancount": bank}, main=main)
    out = ok(prepare(root, current, req(amounts=[amt("130.00")], pad_from="Equity:Adjustments")))
    (f,) = out.files
    assert f.path.endswith("bank.beancount")
    assert (f.path, f.pre) in {(p, hashlib.sha256(b).hexdigest()) for p, b in current.items()}  # S2001 F6: no create
    assert f.text == (
        "; the bank\n"
        "2024-01-31 pad Assets:Bank Equity:Adjustments\n\n"
        "2024-02-01 balance Assets:Bank  130.00 EUR\n\n" + option
    )  # before the option line, each new entry followed by a blank line, as Fava puts it


def test_a_pad_routed_by_its_source_goes_to_the_sources_file(tmp_path: Path) -> None:
    option = '2024-01-01 custom "fava-option" "insert-entry" "Equity:Adjustments"\n'
    eq = "; equity\n" + option
    main = MAIN + 'include "eq.beancount"\n'
    root, current = write(tmp_path, {"eq.beancount": eq}, main=main)
    out = ok(prepare(root, current, req(amounts=[amt("130.00")], pad_from="Equity:Adjustments")))
    by = {Path(f.path).name: f.text for f in out.files}
    assert by["eq.beancount"] == "; equity\n2024-01-31 pad Assets:Bank Equity:Adjustments\n\n" + option
    assert by["main.beancount"] == main + "\n2024-02-01 balance Assets:Bank  130.00 EUR\n"


def test_a_root_that_ends_in_a_pushtag_region_is_refused(tmp_path: Path) -> None:
    root, current = write(tmp_path, main=MAIN + "pushtag #trip\n")
    refused(prepare(root, current, req()), "plan", "insert_in_push_region")


def test_in_a_ledger_that_renames_a_root_an_account_under_it_is_refused(tmp_path: Path) -> None:
    """Stated limit (BL-0402, refuse first), as `txn.add`'s: the text is read alone with Beancount's default roots."""
    main = 'option "name_assets" "Activos"\n2024-01-01 open Activos:Caja\n'
    root, current = write(tmp_path, main=main)
    refused(prepare(root, current, req(account="Activos:Caja")), "plan", "bad_request")


def test_the_shipped_producers_include_balance_add() -> None:
    assert preview.PRODUCERS[balance_add.MUTATOR] is balance_add.produce


# ---- the D1 write corpus ------------------------------------------------------------------------------------------


def corpus_request(current: Mapping[str, bytes]) -> dict[str, Any] | None:
    """A check on the case's first opened account after every entry, with a pad from its second, in the first
    currency its `open` names (else USD): a fixed figure, so it agrees only by the pad."""
    opens = [e for p, b in current.items() for e in parser.parse_string(b.decode(), p)[0] if isinstance(e, data.Open)]
    if len(opens) < 2:
        return None
    first = opens[0]
    second = next((o for o in opens if o.account != first.account), None)
    if second is None:
        return None
    commodity = (first.currencies or ["USD"])[0]
    return req(account=first.account, date="2099-01-02", amounts=[amt("12.34", commodity)], pad_from=second.account)


def corpus_case(case: str, tmp_path: Path) -> int:
    case_dir = tmp_path / "case"
    shutil.copytree(CORPUS / case, case_dir, ignore=shutil.ignore_patterns("__pycache__"))
    current = {str(p): p.read_bytes() for p in sorted(case_dir.rglob("*")) if p.is_file() and p.name.endswith(SUFFIXES)}
    root = str(case_dir / "main.beancount")
    current = {root: current.pop(root), **current}
    request = corpus_request(current)
    if request is None:
        return 0
    forget_plugins(case_dir)
    base = baseline(root)
    forget_plugins(case_dir)
    before = beancount_sums(root)
    forget_plugins(case_dir)
    made = balance_add.produce(se.Snapshot(current), request, root)
    assert isinstance(made, sd.Produced), (case, made)
    out = contract.prepare(current, made, root, base, DESKTOP, baseline_sums=before)
    assert isinstance(out, contract.Prepared), (case, out)
    files = {f.path: f.text for f in out.files}
    # S2001 (BL-0001's S0161 trust, verifier F6): the promoted plan never creates a file; it writes only files of the
    # ledger, each at its bytes now. Must not pass: a planned file the snapshot does not hold, or another `pre`.
    assert {f.path: f.pre for f in out.files} == {p: hashlib.sha256(current[p]).hexdigest() for p in files}, case
    expected = oracle_new_errors(case_dir, tmp_path / "errors", files)
    assert strip_entries(out.new_errors) == expected, case
    copy = tmp_path / "written"
    shutil.copytree(case_dir, copy)
    for path, t in files.items():
        (copy / Path(path).relative_to(case_dir)).write_bytes(t.encode())
    forget_plugins(case_dir)
    after = beancount_sums(str(copy / "main.beancount"))
    forget_plugins(copy)
    assert ours(out.net_effect) == oracle_deltas(before, after), case
    # The written entries as Beancount parses them in the copy: exactly one pad and one check, as asked.
    found: list[data.Pad | data.Balance] = []
    for path in sorted(copy.rglob("*")):
        if path.is_file() and path.name.endswith(SUFFIXES):
            found += [
                e
                for e in parser.parse_file(str(path))[0]
                if isinstance(e, data.Pad | data.Balance) and e.date >= datetime.date(2099, 1, 1)
            ]
    assert sorted((type(e).__name__, e.account, e.date) for e in found) == [
        ("Balance", request["account"], datetime.date(2099, 1, 2)),
        ("Pad", request["account"], datetime.date(2099, 1, 1)),
    ], case
    return 1


def test_the_d1_corpus_checks_match_beancounts_errors_and_balances(tmp_path_factory: pytest.TempPathFactory) -> None:
    """Every `load` case of the D1 write corpus (no parametrize: a case cannot be switched off by an empty list); the
    counts are the population recorded in the S2000 journal's Hand-off."""
    failures: list[str] = []
    runs = 0
    for case in LOAD_CASES:
        try:
            runs += corpus_case(case, tmp_path_factory.mktemp(case))
        except AssertionError as e:
            failures.append(f"{case}: {e}")
    assert failures == []
    assert (len(LOAD_CASES), runs) == (17, 17)
