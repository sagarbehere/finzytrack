"""The `balance.edit` and `balance.delete` producers (`ledger.core.balance_edit`; intent-table rows `balance.edit`,
`balance.delete`; ADR-0009; A-accounts AC4b, MR5-2, MR5-5; S2006): one check changed in place or removed, with its own
pad kept, rewritten, added or removed, against Beancount itself (INV-02) and through the contract (INV-01: every byte
outside the targeted entries unchanged).

The expected texts are written by hand from the request (the bytes the slice protects); Beancount's reading and the
contract's checks are the oracles of each plan.
"""

from __future__ import annotations

import datetime
import shutil
from pathlib import Path
from typing import Any

import pytest
from beancount.parser import parser

from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger import contract, preview
from ledger_engine.ledger.core import balance_add, balance_edit, entry_keys, pads
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.policy import DESKTOP
from tests.ledger.balance_add_support import write
from tests.ledger.balance_edit_support import (
    PAD,
    PADDED,
    check_ref,
    delete_req,
    edit_req,
    entries,
    pad_ref,
    prepare,
)
from tests.ledger.contract_support import CORPUS, LOAD_CASES, SUFFIXES, baseline, forget_plugins, ok, refused

pytestmark = [
    pytest.mark.inv("INV-01"),
    pytest.mark.inv("INV-02"),
    pytest.mark.inv("INV-06"),
    pytest.mark.inv("INV-22"),
]

D = datetime.date
PAD_LINES = '2024-01-31 pad Assets:Bank Equity:Adjustments\n  memo: "from the statement"\n'
CHECK_LINES = '2024-02-01 balance Assets:Bank  130.00 EUR ; the bank says\n  statement: "2024-01"\n'


def the_text(tmp_path: Path, request: dict[str, Any] | None = None, *, main: str = PADDED, delete: bool = False) -> str:
    root, current = write(tmp_path, main=main)
    asked = request if request is not None else (delete_req(current) if delete else edit_req(current))
    out = ok(prepare(root, current, asked, delete=delete))
    (f,) = out.files
    return f.text


# ---- the edit, in place ---------------------------------------------------------------------------------------------


def test_an_amount_edit_changes_only_the_number_and_keeps_comments_metadata_and_the_pad(tmp_path: Path) -> None:
    got = the_text(tmp_path)
    assert got == PADDED.replace("130.00 EUR ; the bank", "140.00 EUR ; the bank")


def test_a_day_edit_moves_the_check_and_its_pad_in_place(tmp_path: Path) -> None:
    root, current = write(tmp_path, main=PADDED)
    asked = edit_req(
        current,
        new={"date": "2024-03-01", "number": "130.00"},
        new_pad={"date": "2024-02-29", "source": PAD},
    )
    (f,) = ok(prepare(root, current, asked)).files
    assert f.text == PADDED.replace("2024-01-31 pad", "2024-02-29 pad").replace(
        "2024-02-01 balance", "2024-03-01 balance"
    )


def test_the_pad_takes_another_source_in_place(tmp_path: Path) -> None:
    root, current = write(tmp_path, main=PADDED)
    asked = edit_req(
        current, new={"date": "2024-02-01", "number": "130.00"}, new_pad={"date": "2024-01-31", "source": "Equity:Old"}
    )
    (f,) = ok(prepare(root, current, asked)).files
    assert f.text == PADDED.replace("Assets:Bank Equity:Adjustments", "Assets:Bank Equity:Old")


def test_a_pad_kept_as_it_is_keeps_its_own_date_when_the_day_does_not_change(tmp_path: Path) -> None:
    main = PADDED.replace("2024-01-31 pad", "2024-01-10 pad")
    root, current = write(tmp_path, main=main)
    asked = edit_req(current, pad=pad_ref(current, "2024-01-10"), new_pad={"date": "2024-01-10", "source": PAD})
    (f,) = ok(prepare(root, current, asked)).files
    assert f.text == main.replace("130.00 EUR ;", "140.00 EUR ;")


def test_removing_the_pad_removes_its_whole_entry(tmp_path: Path) -> None:
    root, current = write(tmp_path, main=PADDED)
    out = ok(prepare(root, current, edit_req(current, new={"date": "2024-02-01", "number": "130.00"}, new_pad=None)))
    (f,) = out.files
    assert f.text == PADDED.replace(PAD_LINES, "")
    assert any(e.type == "BalanceError" for e in out.new_errors)  # no pad now: the check fails (advice, ADR-0067)


def test_adding_a_pad_inserts_it_where_balance_add_puts_one(tmp_path: Path) -> None:
    main = PADDED.replace(PAD_LINES, "")
    root, current = write(tmp_path, main=main)
    asked = edit_req(current, pad=None, new={"date": "2024-02-01", "number": "130.00"})
    (f,) = ok(prepare(root, current, asked)).files
    assert f.text == main + "\n2024-01-31 pad Assets:Bank Equity:Adjustments\n"


def test_the_tolerance_and_a_negative_sign_are_kept_or_replaced_exactly(tmp_path: Path) -> None:
    main = PADDED.replace("130.00 EUR ;", "- 130.00 ~ 0.05 EUR ;")
    root, current = write(tmp_path, main=main)
    asked = edit_req(current, new={"date": "2024-02-01", "number": "-140.50"})
    (f,) = ok(prepare(root, current, asked)).files
    assert f.text == main.replace("- 130.00 ~ 0.05 EUR", "-140.50 ~ 0.05 EUR")


def test_a_number_equal_to_the_written_one_keeps_its_bytes(tmp_path: Path) -> None:
    """`130.0` is another number to Beancount's tolerance (its scale), so it is a change; `130.00` is none."""
    root, current = write(tmp_path, main=PADDED)
    same = edit_req(current, new={"date": "2024-02-01", "number": "130.00"})
    refused(prepare(root, current, same), "plan", "nothing_to_change")
    (f,) = ok(prepare(root, current, edit_req(current, new={"date": "2024-02-01", "number": "130.0"}))).files
    assert f.text == PADDED.replace("130.00 EUR ;", "130.0 EUR ;")


def test_an_expression_amount_is_kept_on_a_day_edit_and_refused_on_a_number_edit(tmp_path: Path) -> None:
    main = PADDED.replace("130.00 EUR ;", "(100 + 30.00) EUR ;")
    root, current = write(tmp_path, main=main)
    ref = check_ref(current)
    day = edit_req(
        current,
        check=ref,
        new={"date": "2024-02-02", "number": ref["number"]},
        new_pad={"date": "2024-02-01", "source": PAD},
    )
    (f,) = ok(prepare(root, current, day)).files
    assert "2024-02-02 balance Assets:Bank  (100 + 30.00) EUR" in f.text
    refused(prepare(root, current, edit_req(current, check=ref)), "plan", "target_not_editable")


def test_a_crlf_file_keeps_its_line_ends(tmp_path: Path) -> None:
    main = PADDED.replace("\n", "\r\n")
    root, current = write(tmp_path, main=main)
    (f,) = ok(prepare(root, current, edit_req(current))).files
    assert f.text == main.replace("130.00 EUR ;", "140.00 EUR ;")


def test_the_check_and_its_pad_in_two_files_are_each_edited_in_their_file(tmp_path: Path) -> None:
    main = PADDED.replace(PAD_LINES, "") + 'include "pads.beancount"\n'
    root, current = write(tmp_path, {"pads.beancount": PAD_LINES}, main=main)
    asked = edit_req(
        current, new={"date": "2024-03-01", "number": "130.00"}, new_pad={"date": "2024-02-29", "source": PAD}
    )
    by = {Path(f.path).name: f.text for f in ok(prepare(root, current, asked)).files}
    assert by == {
        "main.beancount": main.replace("2024-02-01 balance", "2024-03-01 balance"),
        "pads.beancount": PAD_LINES.replace("2024-01-31", "2024-02-29"),
    }


def test_the_intended_change_names_exactly_the_edited_entries(tmp_path: Path) -> None:
    root, current = write(tmp_path, main=PADDED)
    asked = edit_req(
        current, new={"date": "2024-03-01", "number": "1.00"}, new_pad={"date": "2024-02-29", "source": PAD}
    )
    made = balance_edit.produce_edit(se.Snapshot(current), asked, root)
    assert isinstance(made, sd.Produced)
    assert made.intent.inserts == ()
    assert made.intent.removes == ()
    assert sorted(r.target.keyword for r in made.intent.replaces) == ["balance", "pad"]
    assert all(isinstance(e, se.Replace) for e in made.plan.edits)
    assert made.watch == frozenset({"Assets", "Assets:Bank"})


# ---- the target ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("why", "change"),
    [
        ("another digest", {"key_digest": "0" * 64}),
        ("another date", {"date": "2024-02-02"}),
        ("another number", {"number": "130.0"}),
        ("another commodity", {"commodity": "USD"}),
    ],
)
def test_a_check_that_is_not_the_one_read_is_target_changed(why: str, change: dict[str, str], tmp_path: Path) -> None:
    root, current = write(tmp_path, main=PADDED)
    ref = {**check_ref(current), **change}
    refused(prepare(root, current, edit_req(current, check=ref)), "plan", "target_changed")
    refused(prepare(root, current, delete_req(current, check=ref), delete=True), "plan", "target_changed")


def test_a_pad_that_is_not_the_one_read_is_target_changed(tmp_path: Path) -> None:
    root, current = write(tmp_path, main=PADDED)
    for change in ({"key_digest": "1" * 64}, {"source": "Equity:Old"}, {"date": "2024-01-30"}):
        ref = {**pad_ref(current), **change}
        refused(prepare(root, current, edit_req(current, pad=ref)), "plan", "target_changed")
        refused(prepare(root, current, delete_req(current, pad=ref), delete=True), "plan", "target_changed")


def test_a_check_written_twice_alike_is_target_ambiguous(tmp_path: Path) -> None:
    main = PADDED + CHECK_LINES
    root, current = write(tmp_path, main=main)
    one = next(e for e in entries(current) if e.__class__.__name__ == "Balance")
    ref = {
        "date": "2024-02-01",
        "key_digest": entry_keys.digest(entry_keys.entry_key(one)),
        "number": "130.00",
        "commodity": "EUR",
    }
    asked = {
        "account": "Assets:Bank",
        "check": ref,
        "new": {"date": "2024-02-01", "number": "140.00"},
        "pad": None,
        "new_pad": None,
    }
    refused(prepare(root, current, asked), "plan", "target_ambiguous")
    refused(
        prepare(root, current, {"account": "Assets:Bank", "check": ref, "pad": None}, delete=True),
        "plan",
        "target_ambiguous",
    )


def test_a_check_whose_line_a_lineno_key_claims_is_not_editable(tmp_path: Path) -> None:
    main = PADDED.replace('  statement: "2024-01"\n', '  statement: "2024-01"\n  lineno: 3\n')
    root, current = write(tmp_path, main=main)
    refused(prepare(root, current, edit_req(current)), "plan", "target_not_editable")


# ---- the request rules ----------------------------------------------------------------------------------------------

BAD: list[tuple[str, dict[str, Any]]] = [
    ("a key missing", {"check": 1}),
    ("an extra key", {"tolerance": "0.01"}),
    ("a check without its commodity", {"check": {"date": "2024-02-01", "key_digest": "0" * 64, "number": "1"}}),
    (
        "a digest that is not one",
        {"check": {"date": "2024-02-01", "key_digest": "ABC", "number": "1", "commodity": "EUR"}},
    ),
    ("no real date", {"new": {"date": "2024-02-30", "number": "1.00"}}),
    ("a new number with grouping", {"new": {"date": "2024-02-01", "number": "1,000.00"}}),
    ("a new number that is a JSON number", {"new": {"date": "2024-02-01", "number": 5}}),
    ("a new negative zero", {"new": {"date": "2024-02-01", "number": "-0.00"}}),
    ("a new number of 65 digits", {"new": {"date": "2024-02-01", "number": "9" * 65}}),
    ("a written pad not dated the day before", {"new_pad": {"date": "2024-01-30", "source": "Equity:Old"}}),
    ("a pad from the account itself", {"new_pad": {"date": "2024-01-31", "source": "Assets:Bank"}}),
    ("a source with a zero-width space", {"new_pad": {"date": "2024-01-31", "source": "Equity:Old\u200b"}}),
    ("an account Beancount's grammar refuses", {"account": "assets:bank"}),
]


@pytest.mark.parametrize(("why", "over"), BAD, ids=[w for w, _ in BAD])
def test_a_request_that_is_not_one_valid_edit_is_refused(why: str, over: dict[str, Any], tmp_path: Path) -> None:
    root, current = write(tmp_path, main=PADDED)
    asked = edit_req(current, **over)
    if why == "a key missing":
        asked = {k: v for k, v in asked.items() if k != "new_pad"}
    out = balance_edit.produce_edit(se.Snapshot(current), asked, root)
    assert isinstance(out, se.Refusal), why
    assert out.reason in {se.Reason.BAD_REQUEST, se.Reason.TARGET_CHANGED}, (why, out)
    if why != "an account Beancount's grammar refuses":
        assert out.reason == se.Reason.BAD_REQUEST, (why, out)


def test_a_delete_request_has_exactly_its_keys(tmp_path: Path) -> None:
    root, current = write(tmp_path, main=PADDED)
    for asked in ({**delete_req(current), "new": 1}, {k: v for k, v in delete_req(current).items() if k != "pad"}):
        out = balance_edit.produce_delete(se.Snapshot(current), asked, root)
        assert isinstance(out, se.Refusal)
        assert out.reason == se.Reason.BAD_REQUEST


# ---- the delete -----------------------------------------------------------------------------------------------------


def test_a_delete_with_its_pad_removes_both_whole_entries_and_nothing_else(tmp_path: Path) -> None:
    root, current = write(tmp_path, main=PADDED)
    out = ok(prepare(root, current, delete_req(current), delete=True))
    (f,) = out.files
    assert f.text == PADDED.replace(PAD_LINES + CHECK_LINES, "")
    assert out.new_errors == ()
    assert {(d.account, d.delta) for d in out.net_effect or ()} == {("Assets:Bank", "-30.00"), (PAD, "30.00")}


def test_a_delete_without_its_pad_keeps_the_pad_and_beancount_says_it_is_unused(tmp_path: Path) -> None:
    root, current = write(tmp_path, main=PADDED)
    out = ok(prepare(root, current, delete_req(current, pad=None), delete=True))
    (f,) = out.files
    assert f.text == PADDED.replace(CHECK_LINES, "")
    assert {e.type for e in out.new_errors} == {"PadError"}


def test_the_intended_change_of_a_delete_is_exactly_its_removals(tmp_path: Path) -> None:
    root, current = write(tmp_path, main=PADDED)
    made = balance_edit.produce_delete(se.Snapshot(current), delete_req(current), root)
    assert isinstance(made, sd.Produced)
    assert sorted(r.target.keyword for r in made.intent.removes) == ["balance", "pad"]
    assert made.intent.inserts == ()
    assert made.intent.replaces == ()
    assert all(isinstance(e, se.Delete) for e in made.plan.edits)


# ---- what pads fill after the change (M4: the watched accounts) -----------------------------------------------------

USED_UP = (
    'option "operating_currency" "EUR"\n'
    "2024-01-01 open Assets:Bank\n"
    "2024-01-01 open Equity:Adjustments\n"
    "2024-01-01 open Income:Salary\n"
    '2024-01-05 * "Employer" "pay"\n'
    "  Assets:Bank  100.00 EUR\n"
    "  Income:Salary  -100.00 EUR\n"
    "2024-01-31 pad Assets:Bank Equity:Adjustments\n"
    "2024-02-01 balance Assets:Bank  100.00 EUR\n"
    "2024-03-01 balance Assets:Bank  150.00 EUR\n"
)
"""The owner's inbox example: the pad is used up by the agreeing 2024-02-01 check, so the later one fails."""


def test_deleting_the_check_that_used_up_a_pad_reports_the_pads_new_fill(tmp_path: Path) -> None:
    """Beancount hands the pad on to the next check: the plan inserted nothing, and the fill is still reported because
    the pad is on a watched account (the sidecar finds it new against the generation)."""
    root, current = write(tmp_path, main=USED_UP)
    asked = {"account": "Assets:Bank", "check": check_ref(current), "pad": None}
    out = ok(prepare(root, current, asked, delete=True))
    assert out.pads == (
        pads.Fill(D(2024, 1, 31), "Assets:Bank", PAD, "50.00", "EUR", "Assets:Bank", D(2024, 3, 1), False, False),
    )
    assert out.new_errors == ()  # Beancount says nothing: the failing check now passes and the unused pad is used


PARENT_USED_UP = (
    'option "operating_currency" "EUR"\n'
    "2024-01-01 open Assets:Bank\n"
    "2024-01-01 open Assets:Bank:Checking\n"
    "2024-01-01 open Equity:Adjustments\n"
    "2024-01-01 open Income:Salary\n"
    '2024-01-05 * "Employer" "pay"\n'
    "  Assets:Bank:Checking  100.00 EUR\n"
    "  Income:Salary  -100.00 EUR\n"
    "2024-01-31 pad Assets:Bank Equity:Adjustments\n"
    "2024-02-01 balance Assets:Bank:Checking  100.00 EUR\n"
    "2024-03-01 balance Assets:Bank:Checking  150.00 EUR\n"
)
"""The inbox example with the pad on the account above (verifier round 1, V2)."""


def test_deleting_the_check_that_used_up_a_parents_pad_reports_the_parents_new_fill(tmp_path: Path) -> None:
    root, current = write(tmp_path, main=PARENT_USED_UP)
    asked = {"account": "Assets:Bank:Checking", "check": check_ref(current), "pad": None}
    out = ok(prepare(root, current, asked, delete=True))
    assert out.pads == (
        pads.Fill(
            D(2024, 1, 31), "Assets:Bank", PAD, "50.00", "EUR", "Assets:Bank:Checking", D(2024, 3, 1), False, False
        ),
    )


PARENT_TWO_COMMODITIES = (
    'option "operating_currency" "EUR"\n'
    "2024-01-01 open Assets:Bank\n"
    "2024-01-01 open Assets:Bank:Checking\n"
    "2024-01-01 open Assets:Bank:Savings\n"
    "2024-01-01 open Equity:Adjustments\n"
    "2024-01-01 open Income:Salary\n"
    '2024-01-05 * "Employer" "pay"\n'
    "  Assets:Bank:Checking  100.00 EUR\n"
    "  Assets:Bank:Savings  10.00 EUR\n"
    "  Assets:Bank:Savings  5.00 USD\n"
    "  Income:Salary  -110.00 EUR\n"
    "  Income:Salary  -5.00 USD\n"
    "2024-01-10 pad Assets:Bank Equity:Adjustments\n"
    "2024-01-20 balance Assets:Bank:Savings  7.00 USD\n"
    "2024-02-01 balance Assets:Bank:Checking  100.00 EUR\n"
)
"""Red team round 1's a9: the parent's pad fills the Savings USD check (+2.00 USD) and the Checking EUR check (-10.00
EUR: Beancount compares a check with the pad's whole subtree, 110.00 EUR)."""


def test_deleting_a_check_a_parents_pad_filled_leaves_only_the_pads_other_fills(tmp_path: Path) -> None:
    """F1's facts, from Beancount: after the delete the parent's pad still fills the USD check, so Beancount reports
    no unused pad and no new error, and its -10.00 EUR fill is simply gone from the plan's padding. Only the sidecar's
    comparison with the generation's padding (`app.accounts.check_edits`) can say so."""
    root, current = write(tmp_path, main=PARENT_TWO_COMMODITIES)
    before = [e for e in entries(current) if isinstance(e, port.Balance)]
    assert len(before) == 2
    asked = {"account": "Assets:Bank:Checking", "check": check_ref(current), "pad": None}
    out = ok(prepare(root, current, asked, delete=True))
    assert out.pads == (
        pads.Fill(
            D(2024, 1, 10), "Assets:Bank", PAD, "2.00", "USD", "Assets:Bank:Savings", D(2024, 1, 20), False, False
        ),
    )
    assert out.new_errors == ()


def test_a_pad_on_an_account_above_is_watched_and_one_beside_is_not(tmp_path: Path) -> None:
    root, current = write(tmp_path, main=PADDED)
    made = balance_edit.produce_delete(se.Snapshot(current), delete_req(current, account="Assets:Bank"), root)
    assert isinstance(made, sd.Produced)
    assert balance_edit.watched("Assets:Bank:Checking:EUR") == frozenset(
        {"Assets", "Assets:Bank", "Assets:Bank:Checking", "Assets:Bank:Checking:EUR"}
    )
    assert "Assets:Bank2" not in balance_edit.watched("Assets:Bank")


def test_other_producers_watch_nothing(tmp_path: Path) -> None:
    root, current = write(tmp_path)
    made = balance_add.produce(
        se.Snapshot(current),
        {
            "account": "Assets:Bank",
            "date": "2024-02-01",
            "amounts": [{"number": "1", "commodity": "EUR"}],
            "pad_from": None,
        },
        root,
    )
    assert isinstance(made, sd.Produced)
    assert made.watch == frozenset()


def test_the_shipped_producers_include_balance_edit_and_delete() -> None:
    assert preview.PRODUCERS[balance_edit.EDIT] is balance_edit.produce_edit
    assert preview.PRODUCERS[balance_edit.DELETE] is balance_edit.produce_delete


# ---- the D1 write corpus --------------------------------------------------------------------------------------------


def _corpus_case(case: str, tmp_path: Path) -> int:
    """On a copy of the case: `balance.add` saves a padded check on its first opened account (S2000's corpus request),
    then the check is edited (another day, another number: its pad moves with it) and, on the edited bytes, deleted
    with its pad; each plan through `contract.prepare`, and Beancount's parse of the result holds exactly the asked
    entries."""
    case_dir = tmp_path / "case"
    shutil.copytree(CORPUS / case, case_dir, ignore=shutil.ignore_patterns("__pycache__"))
    root = str(case_dir / "main.beancount")

    def current() -> dict[str, bytes]:
        found = {
            str(p): p.read_bytes() for p in sorted(case_dir.rglob("*")) if p.is_file() and p.name.endswith(SUFFIXES)
        }
        return {root: found.pop(root), **found}

    def save(made: sd.Produced | se.Refusal) -> None:
        assert isinstance(made, sd.Produced), (case, made)
        forget_plugins(case_dir)
        base = baseline(root)
        forget_plugins(case_dir)
        out = contract.prepare(current(), made, root, base, DESKTOP)
        assert isinstance(out, contract.Prepared), (case, out)
        for f in out.files:
            Path(f.path).write_bytes(f.text.encode())

    def found() -> list[tuple[str, str, datetime.date]]:
        out: list[tuple[str, str, datetime.date]] = []
        for path, data in current().items():
            out += [
                (type(e).__name__, e.account, e.date)
                for e in parser.parse_string(data.decode(), path)[0]
                if isinstance(e, port.Pad | port.Balance) and e.date >= D(2099, 1, 1)
            ]
        return sorted(out)

    opens = [e for p, b in current().items() for e in parser.parse_string(b.decode(), p)[0] if isinstance(e, port.Open)]
    names = list(dict.fromkeys(o.account for o in opens))
    if len(names) < 2:
        return 0
    account, source = names[0], names[1]
    commodity = (opens[0].currencies or ["USD"])[0]
    amounts = [{"number": "12.34", "commodity": commodity}]
    add = {"account": account, "date": "2099-01-02", "amounts": amounts, "pad_from": source}
    save(balance_add.produce(se.Snapshot(current()), add, root))
    now = current()
    (check,) = [e for e in entries(now) if isinstance(e, port.Balance) and e.date == D(2099, 1, 2)]
    (pad,) = [e for e in entries(now) if isinstance(e, port.Pad) and e.date == D(2099, 1, 1)]
    edit = {
        "account": account,
        "check": {
            "date": "2099-01-02",
            "key_digest": entry_keys.digest(entry_keys.entry_key(check)),
            "number": "12.34",
            "commodity": commodity,
        },
        "new": {"date": "2099-01-06", "number": "56.78"},
        "pad": {"date": "2099-01-01", "key_digest": entry_keys.digest(entry_keys.entry_key(pad)), "source": source},
        "new_pad": {"date": "2099-01-05", "source": source},
    }
    save(balance_edit.produce_edit(se.Snapshot(now), edit, root))
    assert found() == [("Balance", account, D(2099, 1, 6)), ("Pad", account, D(2099, 1, 5))], case
    now = current()
    (check,) = [e for e in entries(now) if isinstance(e, port.Balance) and e.date == D(2099, 1, 6)]
    (pad,) = [e for e in entries(now) if isinstance(e, port.Pad) and e.date == D(2099, 1, 5)]
    delete = {
        "account": account,
        "check": {
            "date": "2099-01-06",
            "key_digest": entry_keys.digest(entry_keys.entry_key(check)),
            "number": "56.78",
            "commodity": commodity,
        },
        "pad": {"date": "2099-01-05", "key_digest": entry_keys.digest(entry_keys.entry_key(pad)), "source": source},
    }
    save(balance_edit.produce_delete(se.Snapshot(now), delete, root))
    assert found() == [], case
    return 1


def test_the_d1_corpus_cases_take_an_edit_and_a_delete(tmp_path_factory: pytest.TempPathFactory) -> None:
    """Every `load` case of the D1 write corpus (no parametrize, as S2000's); the counts are the population recorded
    in the S2006 journal's Hand-off."""
    failures: list[str] = []
    runs = 0
    for case in LOAD_CASES:
        try:
            runs += _corpus_case(case, tmp_path_factory.mktemp(case))
        except AssertionError as e:
            failures.append(f"{case}: {e}")
    assert failures == []
    assert (len(LOAD_CASES), runs) == (17, 17)


def test_a_long_negative_beancount_would_round_is_refused_by_the_read_back(tmp_path: Path) -> None:
    """Beancount negates a written number in its 28-digit context, so a longer negative reads back rounded: refused
    `bad_request`, nothing planned (as `balance_add`'s DS-F1 case)."""
    root, current = write(tmp_path, main=PADDED)
    asked = edit_req(current, new={"date": "2024-02-01", "number": "-" + "1" * 30 + ".25"})
    out = balance_edit.produce_edit(se.Snapshot(current), asked, root)
    assert isinstance(out, se.Refusal)
    assert out.reason == se.Reason.BAD_REQUEST


def test_the_read_back_refuses_a_text_beancount_reads_otherwise() -> None:
    """The read-back is the rule: the old entry with the asked change, its tolerance and metadata as before."""
    text = '2024-02-01 balance Assets:Bank  140.00 ~ 0.05 EUR\n  statement: "2024-01"\n'
    (want,) = port.parse_string(text.encode(), "/x.beancount")[0]
    meta = {"statement": "2024-01"}
    assert balance_edit.reads_back(text, "/x.beancount", want, meta)
    for other in (
        text.replace(" ~ 0.05", ""),  # the tolerance dropped
        text.replace("0.05", "0.050"),  # another tolerance's scale
        text.replace("140.00", "140.0"),  # another scale
        text.replace("2024-01", "2024-02"),  # another metadata value
        text.replace("Assets:Bank", "Assets:Cash"),
    ):
        assert not balance_edit.reads_back(other, "/x.beancount", want, meta), other
    assert not balance_edit.reads_back(text, "/x.beancount", want, {})  # a key the entry did not carry
