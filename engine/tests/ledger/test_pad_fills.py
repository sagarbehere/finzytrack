"""What a plan's pads fill, as Beancount's own load of the plan says (S2000 fix round 3; `contract.Prepared.pads`,
`ledger_engine.ledger.core.pads`; the owner, 2026-12-16: "Warn from Beancount's own pad entries (Recommended)" and
"Refuse, same as a new pad (Recommended)").

Beancount's `pad` stays active on its account until the account's next `pad`, and fills the next failing check of every
commodity on the account and the accounts under it: its padding transactions (flag `P`) carry the pad's place in their
meta and the check's place in their postings' meta. The plan's fills are those padding transactions whose pad or whose
check the plan inserted, each with the pad's date, account and source, the amount and commodity, and the check's
account and date. Expected values are Beancount's rule worked by hand from the ledgers below.
"""

from __future__ import annotations

import datetime
from pathlib import Path

import pytest

from ledger_engine.ledger.core import pads
from ledger_engine.ledger.core import source_edit as se
from tests.ledger.balance_add_support import amt, prepare, req, write
from tests.ledger.contract_support import ok

pytestmark = [pytest.mark.inv("INV-22")]

PAD = "Equity:Adjustments"
TWO = (
    'option "operating_currency" "EUR"\n'
    "2024-01-01 open Assets:Bank\n"
    "2024-01-01 open Equity:Adjustments\n"
    "2024-01-01 open Equity:Old\n"
    "2024-01-01 open Income:Salary\n"
    "\n"
    '2024-01-05 * "Employer" "pay"\n'
    "  Assets:Bank  100.00 EUR\n"
    "  Income:Salary  -100.00 EUR\n"
    '2024-01-05 * "Employer" "pay"\n'
    "  Assets:Bank  50.00 USD\n"
    "  Income:Salary  -50.00 USD\n"
)
D = datetime.date


def fills(tmp_path: Path, main: str, **asked: object) -> tuple[pads.Fill, ...]:
    root, current = write(tmp_path, main=main)
    return ok(prepare(root, current, req(**asked))).pads


def test_a_new_pad_filling_its_own_check_is_listed_as_both_new(tmp_path: Path) -> None:
    got = fills(tmp_path, TWO, amounts=[amt("130.00")], pad_from=PAD)
    assert got == (
        pads.Fill(D(2024, 1, 31), "Assets:Bank", PAD, "30.00", "EUR", "Assets:Bank", D(2024, 2, 1), True, True),
    )


def test_a_new_pad_also_fills_a_later_failing_check_of_another_commodity(tmp_path: Path) -> None:
    """Red team RF-1's A: the EUR check agrees, the pad fills the later USD check (70.00 against 50.00): +20.00."""
    main = TWO + "2024-03-10 balance Assets:Bank  70.00 USD\n"
    got = fills(tmp_path, main, amounts=[amt("100.00")], pad_from=PAD)
    assert got == (
        pads.Fill(D(2024, 1, 31), "Assets:Bank", PAD, "20.00", "USD", "Assets:Bank", D(2024, 3, 10), True, False),
    )


def test_a_new_pad_taking_over_an_older_pads_fill_is_listed(tmp_path: Path) -> None:
    """Red team RF2-1 (and X3): an older pad filled the later USD check; the new pad, after it, now does. Its fill is
    listed (the net balance change is zero, so only the padding entries say it)."""
    main = (
        TWO
        + "2024-01-10 pad Assets:Bank Equity:Old\n"
        + "2024-01-15 balance Assets:Bank  100.00 EUR\n"
        + "2024-03-10 balance Assets:Bank  70.00 USD\n"
    )
    got = fills(tmp_path, main, amounts=[amt("100.00")], pad_from=PAD)
    assert got == (
        pads.Fill(D(2024, 1, 31), "Assets:Bank", PAD, "20.00", "USD", "Assets:Bank", D(2024, 3, 10), True, False),
    )


def test_an_older_active_pad_filling_a_new_check_without_a_pad_is_listed(tmp_path: Path) -> None:
    """Verifier X1: the check is proposed without a pad; the account's older pad is still active for USD (its own
    checks never named USD), so Beancount fills the new USD check from it."""
    main = TWO + "2024-01-10 pad Assets:Bank Equity:Old\n" + "2024-01-15 balance Assets:Bank  100.00 EUR\n"
    got = fills(tmp_path, main, amounts=[amt("80.00", "USD")])
    assert got == (
        pads.Fill(
            D(2024, 1, 10), "Assets:Bank", "Equity:Old", "30.00", "USD", "Assets:Bank", D(2024, 2, 1), False, True
        ),
    )


def test_a_pad_on_a_parent_filling_a_sub_accounts_later_check_names_both(tmp_path: Path) -> None:
    main = (
        'option "operating_currency" "EUR"\n'
        "2024-01-01 open Assets:H\n"
        "2024-01-01 open Assets:H:X\n"
        "2024-01-01 open Equity:Adjustments\n"
        "2024-01-01 open Income:Salary\n"
        '2024-01-05 * "in"\n'
        "  Assets:H:X  80.00 EUR\n"
        "  Income:Salary  -80.00 EUR\n"
        '2024-01-05 * "in"\n'
        "  Assets:H:X  40.00 USD\n"
        "  Income:Salary  -40.00 USD\n"
        "2024-03-10 balance Assets:H:X  45.00 USD\n"
    )
    got = fills(tmp_path, main, account="Assets:H", amounts=[amt("80.00")], pad_from=PAD)
    assert got == (
        pads.Fill(D(2024, 1, 31), "Assets:H", PAD, "5.00", "USD", "Assets:H:X", D(2024, 3, 10), True, False),
    )


PARENT = (
    'option "operating_currency" "EUR"\n'
    "2024-01-01 open Assets:H\n"
    "2024-01-01 open Equity:Adjustments\n"
    "2024-01-01 open Income:Salary\n"
    '2024-01-05 * "in"\n'
    "  Assets:H  80.00 EUR\n"
    "  Income:Salary  -80.00 EUR\n"
)


def test_a_parents_pad_reaches_a_sub_account_opened_after_it(tmp_path: Path) -> None:
    """The fact behind counting a sub-account opened after the pad's day (S2000 round 5, owner 2026-12-17: "Count only
    open ones (Recommended)"; the finance red team's PR3): Beancount's pad stays active and fills the later check of a
    sub-account opened after it, booking the fill on the parent."""
    main = PARENT + '2024-03-01 open Assets:H:Late\n2024-03-02 * "in"\n  Assets:H:Late  40.00 USD\n  Income:Salary\n'
    main += "2024-03-10 balance Assets:H:Late  45.00 USD\n"
    got = fills(tmp_path, main, account="Assets:H", amounts=[amt("80.00")], pad_from=PAD)
    assert got == (
        pads.Fill(D(2024, 1, 31), "Assets:H", PAD, "5.00", "USD", "Assets:H:Late", D(2024, 3, 10), True, False),
    )


def test_a_parents_pad_reaches_no_sub_account_closed_by_its_day(tmp_path: Path) -> None:
    """The fact behind not counting a sub-account closed by the pad's day (red team RF4-2): its last valid check is
    dated on or before its close, and a check on the pad's own day sorts before the pad, so the pad fills only the
    parent's own check."""
    main = PARENT + "2024-01-01 open Assets:H:Old\n2024-01-31 balance Assets:H:Old  0.00 EUR\n"
    main += "2024-01-31 close Assets:H:Old\n"
    got = fills(tmp_path, main, account="Assets:H", amounts=[amt("85.00")], pad_from=PAD)
    assert got == (pads.Fill(D(2024, 1, 31), "Assets:H", PAD, "5.00", "EUR", "Assets:H", D(2024, 2, 1), True, True),)


def test_no_fill_when_no_pad_reaches_the_plan(tmp_path: Path) -> None:
    assert fills(tmp_path, TWO, amounts=[amt("100.00")]) == ()
    old_fill = TWO + "2024-01-10 pad Assets:Bank Equity:Old\n" + "2024-01-15 balance Assets:Bank  110.00 EUR\n"
    (tmp_path / "b").mkdir()
    assert fills(tmp_path / "b", old_fill, amounts=[amt("110.00")]) == ()  # the older pad's fill is not the plan's


def test_a_transaction_the_ledger_flags_p_itself_is_no_fill(tmp_path: Path) -> None:
    """Beancount's padding flag `P` may also be written by hand on a transaction: it is no pad's fill, never a fault
    (the producers' property found it: a generated ledger's `P` transaction refused every plan)."""
    main = TWO + '2024-01-06 P "by hand"\n  Assets:Bank  1.00 EUR\n  Income:Salary  -1.00 EUR\n'
    assert fills(tmp_path, main, amounts=[amt("101.00")]) == ()


# ---- which lines the plan inserted (finance red team RF3-1, RF3-2; verifier F2) ------------------------------------


def test_an_older_pad_on_the_last_line_of_a_file_without_a_final_newline_stays_older(tmp_path: Path) -> None:
    """RF3-1: the append to a file with no final newline begins inside its old last line; that line (the account's
    older pad) is not the plan's, so the fill is an older pad's fill of the new check (advice or refusal), never the
    check's own."""
    main = TWO + "2024-01-10 pad Assets:Bank Equity:Old"  # no final newline
    got = fills(tmp_path, main, amounts=[amt("80.00", "USD")])
    assert got == (
        pads.Fill(
            D(2024, 1, 10), "Assets:Bank", "Equity:Old", "30.00", "USD", "Assets:Bank", D(2024, 2, 1), False, True
        ),
    )


def test_an_older_check_on_the_last_line_without_a_final_newline_is_not_the_plans(tmp_path: Path) -> None:
    """RF3-2: an older pad fills the file's last line, an older check; a new check elsewhere does not make that fill
    the plan's."""
    main = TWO + "2024-01-10 pad Assets:Bank Equity:Old\n2024-01-15 balance Assets:Bank  110.00 EUR"
    assert fills(tmp_path, main, account="Assets:Bank", amounts=[amt("50.00", "USD")]) == ()


@pytest.mark.parametrize(
    ("text", "splice", "expected"),
    [
        # an append after a final newline: the blank line before the entry is not counted, the entry's lines are
        ("a\nb\n", se.Splice(4, 4, "", "\nc\nd\n", 4), {4, 5}),
        # an append to a file with no final newline begins inside line 2: line 2 is not the plan's
        ("a\nb", se.Splice(3, 3, "", "\n\nc\n", 3), {4}),
        ("a\r\nb", se.Splice(4, 4, "", "\r\n\r\nc\r\n", 4), {4}),
        # an insert before an existing line: that line (after the insert) is not the plan's (verifier F2)
        ("a\nz\n", se.Splice(2, 2, "", "c\n\n", 2), {2}),
        ("a\n", se.Splice(2, 2, "", "", 2), set[int]()),
    ],
)
def test_the_inserted_lines_are_the_new_entries_lines_only(text: str, splice: se.Splice, expected: set[int]) -> None:
    new = text[: splice.start] + splice.new + text[splice.end :]
    assert pads.inserted_lines({"/L/main": new}, {"/L/main": (splice,)}) == {("/L/main", n) for n in expected}
