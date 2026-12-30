"""The import's statement check (`app.importing.core.statement`; A-import B.2 "The statement check", Part A "Finance
meaning", D1, D2, D5, D16; ADR-0028; CAP-RECON-IMPORT-CHECK's check half; L4-04; S1500).

Spec, from the design (never from the code): with a Balance column, the file's rows are checked in its own order
(reversed when its dates descend), one day's consecutive rows as one group that agrees when the balance before it plus
its amounts equals one of its stated balances; a break names the row (a day of one row) or the day, with the stated
balance, the expected one and "off by" (stated minus expected), and the check goes on from the file's balance, so a
misread row breaks alone; empty balance cells are carried to the next stated one; an unreadable balance cell is a
break with its reason; the opening is the stated opening row when there is one, else the first stated balance minus
its own amount, that row then not checked; rows after the last stated balance are not checked (S0282 RT-F6); the check
runs in the file's own sign and the closing is also given in the ledger's (after the rule's flip); "wrong way round"
when every break is off by twice its own amount. OFX: the closing (LEDGERBAL) is shown, at the end of the day before
DTASOF only when the file proves that day closed (owner, 2026-12-12: "Closed day only if proven (Recommended)"), else
at DTASOF's own date with the count of lines on that day and after it. All numbers come from the design's worked
example (board 3) or are invented (INV-23).
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, time, timedelta
from decimal import Decimal
from itertools import permutations
from random import Random

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.parse import Unreadable
from app.domain.text import UntrustedText
from app.importing.core.buckets import Line, NotTransaction, NotTransactionWhy, Rejected, RowOutcome
from app.importing.core.statement import (
    AFTER_LAST_BALANCE,
    OPENING,
    UNREAD_ROW,
    Break,
    NotChecked,
    check_balance_column,
    check_ofx,
    day_end,
    day_groups,
    no_balance,
)

pytestmark = [pytest.mark.cap("CAP-RECON-IMPORT-CHECK")]

D = Decimal
T = UntrustedText("")

# board 3's file: rows 2-9 (row 1 the header), the opening 3,732.95, each line's amount and the balance after it
BOARD3: tuple[tuple[str, str, str | None], ...] = (
    ("2026-03-02", "-42.50", "3690.45"),
    ("2026-03-03", "-18.20", "3672.25"),
    ("2026-03-05", "2400.00", "6072.25"),
    ("2026-03-06", "-96.10", "5976.15"),
    ("2026-03-07", "-12.00", "5964.15"),
    ("2026-03-09", "-250.00", "5714.15"),
    ("2026-03-11", "-63.75", "5650.40"),
    ("2026-03-14", "-389.00", "5261.40"),
)


def line(row: int, day: str, amount: str, balance: str | Unreadable | None, *, flip: bool = False) -> Line:
    """A read line: `amount` in the file's own sign; the ledger's is its negation under a flip."""
    file_amount = D(amount)
    held = D(balance) if isinstance(balance, str) else balance
    return Line(row, date.fromisoformat(day), -file_amount if flip else file_amount, file_amount, T, T, T, held)


def board3(rows: tuple[tuple[str, str, str | None], ...] = BOARD3, first_row: int = 2) -> list[RowOutcome]:
    return [line(first_row + i, d, a, b) for i, (d, a, b) in enumerate(rows)]


def opening_row(row: int, balance: str) -> NotTransaction:
    return NotTransaction(row, NotTransactionWhy.NO_AMOUNT, balance=D(balance))


# --- every row agrees -------------------------------------------------------------------------------------------------


def test_the_board_3_file_agrees_row_by_row() -> None:
    s = check_balance_column(board3(), flip=False)
    assert s.source == "balance_column"
    assert (s.opening, s.closing, s.as_of) == (D("3732.95"), D("5261.40"), date(2026, 3, 14))
    assert s.lines_sum == D("1528.45")
    assert s.breaks == ()
    # the opening is worked out from the first row, so that row is not checked (the design's words)
    assert s.not_checked == (NotChecked(2, OPENING),)
    assert s.checked_rows == 7
    assert s.sign_reversed is False
    assert s.closing_ledger_sign == D("5261.40")


def test_a_stated_opening_row_is_the_opening_and_every_line_is_checked() -> None:
    rows = [opening_row(1, "3732.95"), *board3()]
    s = check_balance_column(rows, flip=False)
    assert (s.opening, s.closing) == (D("3732.95"), D("5261.40"))
    assert (s.breaks, s.not_checked, s.checked_rows) == ((), (), 8)


def test_a_stated_opening_that_disagrees_breaks_the_first_row() -> None:
    rows = [opening_row(1, "3700.00"), *board3()]
    s = check_balance_column(rows, flip=False)
    # 3,700.00 + (-42.50) = 3,657.50 expected; the file says 3,690.45 after row 2
    assert s.breaks == (Break(row=2, day=None, stated=D("3690.45"), expected=D("3657.50"), off_by=D("32.95")),)
    assert s.checked_rows == 8


def test_a_second_balance_only_row_before_the_lines_is_checked_against_the_first() -> None:
    rows = [opening_row(1, "3732.95"), opening_row(2, "3700.00"), *board3(first_row=3)]
    s = check_balance_column(rows, flip=False)
    assert s.opening == D("3732.95")
    assert s.breaks[0] == Break(row=2, day=None, stated=D("3700.00"), expected=D("3732.95"), off_by=D("-32.95"))


# --- a misread or missing row breaks where it is ----------------------------------------------------------------------


def test_a_misread_amount_breaks_at_its_own_row_and_the_next_row_agrees() -> None:
    rows: list[tuple[str, str, str | None]] = list(BOARD3)
    rows[3] = ("2026-03-06", "-26.10", "5976.15")  # the -96.10 of the file's row 5 misread
    s = check_balance_column(board3(tuple(rows)), flip=False)
    # the design's words: 6,072.25 + (-26.10) = 6,046.15, the file says 5,976.15: off by 70.00, the file is lower
    assert s.breaks == (Break(row=5, day=None, stated=D("5976.15"), expected=D("6046.15"), off_by=D("-70.00")),)
    assert s.sign_reversed is False


def test_an_unreadable_balance_cell_is_a_break_with_its_reason_and_is_carried() -> None:
    why = Unreadable("amount_not_a_number", "The amount is not a number.")
    rows = board3()
    rows[2] = line(4, "2026-03-05", "2400.00", why)
    s = check_balance_column(rows, flip=False)
    assert s.breaks == (Break(row=4, day=None, stated=None, expected=None, off_by=None, reason=why),)
    # row 5 checks rows 4 and 5 together: 3,672.25 + 2,400.00 - 96.10 = 5,976.15
    assert s.checked_rows == 7


def test_empty_balance_cells_are_checked_with_the_next_stated_balance() -> None:
    rows: list[tuple[str, str, str | None]] = list(BOARD3)
    rows[1] = ("2026-03-03", "-18.20", None)
    rows[2] = ("2026-03-05", "2400.00", None)
    s = check_balance_column(board3(tuple(rows)), flip=False)
    assert (s.breaks, s.checked_rows) == ((), 7)
    bad: list[tuple[str, str, str | None]] = list(rows)
    bad[2] = ("2026-03-05", "2300.00", None)  # 100.00 short, shown at the next row that states a balance
    s = check_balance_column(board3(tuple(bad)), flip=False)
    assert s.breaks == (Break(row=5, day=None, stated=D("5976.15"), expected=D("5876.15"), off_by=D("100.00")),)


def test_a_file_with_one_stated_balance_closes_on_it() -> None:
    s = check_balance_column(
        [line(2, "2026-03-02", "-42.50", "3690.45"), line(3, "2026-03-03", "-18.20", None)], flip=False
    )
    assert (s.opening, s.closing, s.as_of, s.checked_rows) == (D("3732.95"), D("3690.45"), date(2026, 3, 2), 0)
    assert s.not_checked == (NotChecked(2, OPENING), NotChecked(3, AFTER_LAST_BALANCE))


def test_rows_after_the_last_stated_balance_are_not_checked() -> None:
    rows: list[tuple[str, str, str | None]] = list(BOARD3)
    rows[6] = ("2026-03-11", "-63.75", None)
    rows[7] = ("2026-03-14", "-389.00", None)
    s = check_balance_column(board3(tuple(rows)), flip=False)
    assert s.not_checked == (
        NotChecked(2, OPENING),
        NotChecked(8, AFTER_LAST_BALANCE),
        NotChecked(9, AFTER_LAST_BALANCE),
    )
    assert (s.closing, s.as_of, s.checked_rows) == (D("5714.15"), date(2026, 3, 9), 5)


# --- one day's rows are one group (D5) --------------------------------------------------------------------------------


def test_one_days_rows_in_any_order_agree_as_a_group() -> None:
    # the bank lists the 7th's two rows newest first: their running balances do not follow the listed order
    rows = (
        ("2026-03-05", "2400.00", "6072.25"),
        ("2026-03-07", "-96.10", "5964.15"),
        ("2026-03-07", "-12.00", "6060.25"),
        ("2026-03-09", "-250.00", "5714.15"),
    )
    s = check_balance_column([opening_row(1, "3672.25"), *board3(rows)], flip=False)
    assert (s.breaks, s.checked_rows, s.closing) == ((), 4, D("5714.15"))


def test_a_day_that_does_not_agree_is_named_with_the_row_that_breaks_its_chain() -> None:
    rows = (
        ("2026-03-05", "2400.00", "6072.25"),
        ("2026-03-07", "-96.10", "5906.15"),
        ("2026-03-07", "-12.00", "5894.15"),
        ("2026-03-09", "-250.00", "5644.15"),
    )
    s = check_balance_column([opening_row(1, "3672.25"), *board3(rows)], flip=False)
    # the design's words: the day's 2 lines add up to -108.10 from 6,072.25, so 5,964.15 was expected; the file's
    # balance after that day is 5,894.15: off by 70.00, the file's balance is lower; the 9th then agrees from it.
    # Row 3 breaks the chain (V-2, owner 2026-12-15): 5,906.15 - (-96.10) = 6,002.25 is no balance of that day
    assert s.breaks == (
        Break(row=3, day=date(2026, 3, 7), stated=D("5894.15"), expected=D("5964.15"), off_by=D("-70.00")),
    )


def test_a_day_whose_sum_lands_on_one_of_its_balances_but_does_not_chain_breaks() -> None:
    # V-2: the owner's "Require the chain (Recommended)" (2026-12-15). The last day's +20.00 misread as 0.00: the
    # day's sum (110.00) is one of its stated balances, but 130.00 - 0.00 is no balance of that day
    rows: list[RowOutcome] = [
        opening_row(1, "100.00"),
        line(2, "2026-03-09", "10.00", "110.00"),
        line(3, "2026-03-09", "0.00", "130.00"),
    ]
    s = check_balance_column(rows, flip=False)
    assert s.breaks == (
        Break(row=3, day=date(2026, 3, 9), stated=D("130.00"), expected=D("110.00"), off_by=D("20.00")),
    )
    assert (s.closing, s.as_of) == (D("130.00"), date(2026, 3, 9))  # the file's own last balance


def test_a_day_listed_newest_first_whose_sum_lands_on_a_balance_ends_at_the_files_end() -> None:
    # V-2's day listed newest first: two balances no other row continues from (130.00 and 110.00); 110.00 is the
    # lines' own sum, so the file's end is 130.00
    rows: list[RowOutcome] = [
        opening_row(1, "100.00"),
        line(2, "2026-03-09", "0.00", "130.00"),  # really +20.00
        line(3, "2026-03-09", "10.00", "110.00"),
    ]
    s = check_balance_column(rows, flip=False)
    assert s.breaks == (
        Break(row=2, day=date(2026, 3, 9), stated=D("130.00"), expected=D("110.00"), off_by=D("20.00")),
    )


def test_rows_that_chain_from_another_balance_than_the_one_before_the_day_break() -> None:
    # 100.00 -> 105.00 -> 100.00 runs from the balance before the day, but the +10.00 row runs from 90.00, which is
    # no balance of the day: no order runs through every row from 100.00
    rows: list[RowOutcome] = [
        opening_row(1, "100.00"),
        line(2, "2026-03-09", "5.00", "105.00"),
        line(3, "2026-03-09", "-5.00", "100.00"),
        line(4, "2026-03-09", "10.00", "100.00"),
    ]
    s = check_balance_column(rows, flip=False)
    assert [(b.row, b.day) for b in s.breaks] == [(4, date(2026, 3, 9))]
    # and a day whose rows form one run, but from another balance than the one before it, does not agree
    assert day_end(D("100"), [(D("5"), D("95")), (D("-5"), D("90"))]) is None


def test_a_misread_on_a_day_listed_out_of_order_breaks_that_day_alone_by_its_own_amount() -> None:
    # V-3: the 7th listed newest first, its -12.00 misread as -11.00: the day's end in the file is 5,964.15 (the
    # balance no other row of the day continues from), so the day is off by 1.00 and the 9th agrees from it
    rows: list[RowOutcome] = [
        opening_row(1, "6072.25"),
        line(2, "2026-03-07", "-96.10", "5964.15"),
        line(3, "2026-03-07", "-11.00", "6060.25"),
        line(4, "2026-03-09", "-250.00", "5714.15"),
    ]
    s = check_balance_column(rows, flip=False)
    assert s.breaks == (
        Break(row=3, day=date(2026, 3, 7), stated=D("5964.15"), expected=D("5965.15"), off_by=D("-1.00")),
    )
    assert (s.closing, s.checked_rows) == (D("5714.15"), 3)


def test_a_day_whose_rows_each_follow_a_balance_but_form_no_one_chain_breaks() -> None:
    # every row's balance minus its amount is a balance of the day, and the sum lands on one, yet no order runs:
    # 100.00 -> 110.00 (+10.00), then +5.00 from 110.00 is 115.00, not 50.00; the day is named, no one row
    rows: list[RowOutcome] = [
        opening_row(1, "100.00"),
        line(2, "2026-03-09", "5.00", "50.00"),
        line(3, "2026-03-09", "-5.00", "45.00"),
        line(4, "2026-03-09", "10.00", "110.00"),
    ]
    s = check_balance_column(rows, flip=False)
    assert [(b.row, b.day) for b in s.breaks] == [(None, date(2026, 3, 9))]


def test_a_day_with_an_empty_balance_cell_is_checked_with_the_next_row_of_the_day_that_has_one() -> None:
    # the carry rule: a row with an empty cell is checked together with the next row (in check order) that states one
    rows: list[RowOutcome] = [
        opening_row(1, "100.00"),
        line(2, "2026-03-09", "10.00", None),
        line(3, "2026-03-09", "20.00", "130.00"),
    ]
    assert check_balance_column(rows, flip=False).breaks == ()


# --- an empty balance cell after a day's stated rows (S1500 finance red team RF-1, RF-3) ------------------------------


def test_a_pending_row_after_its_days_stated_row_is_not_checked_and_breaks_nothing() -> None:
    # P2a: a correct newest-first download made on 16 March; the day's pending card swipe (no balance yet) is listed
    # above its posted line; true balances 1,000.00 -> 980.00 (15th) -> 970.00 (16th)
    rows: list[RowOutcome] = [
        line(1, "2026-03-16", "-4.50", None),
        line(2, "2026-03-16", "-10.00", "970.00"),
        line(3, "2026-03-15", "-20.00", "980.00"),
        opening_row(4, "1000.00"),
    ]
    s = check_balance_column(rows, flip=False)
    assert s.breaks == ()
    assert (s.closing, s.as_of, s.checked_rows) == (D("970.00"), date(2026, 3, 16), 2)
    assert s.not_checked == (NotChecked(1, AFTER_LAST_BALANCE),)  # no stated balance follows it
    # P2b: the same row dated the 17th, a day of its own, is not checked either
    rows[0] = line(1, "2026-03-17", "-4.50", None)
    s = check_balance_column(rows, flip=False)
    assert (s.breaks, s.not_checked, s.closing) == ((), (NotChecked(1, AFTER_LAST_BALANCE),), D("970.00"))


def test_an_empty_cell_after_a_days_stated_row_is_checked_with_the_next_day() -> None:
    # P1-A: true balances 100 -> 110 -> 115 (no cell) -> 116 (the next day); the +5 is carried to the next day
    rows: list[RowOutcome] = [
        opening_row(1, "100"),
        line(2, "2026-03-02", "10", "110"),
        line(3, "2026-03-02", "5", None),
        line(4, "2026-03-03", "1", "116"),
    ]
    s = check_balance_column(rows, flip=False)
    assert (s.breaks, s.checked_rows, s.not_checked) == ((), 3, ())
    assert (s.closing, s.as_of) == (D("116"), date(2026, 3, 3))
    # the carried row misread (+7 for +5) breaks at the next stated balance, never at its own day
    rows[2] = line(3, "2026-03-02", "7", None)
    s = check_balance_column(rows, flip=False)
    assert s.breaks == (Break(row=4, day=None, stated=D("116"), expected=D("118"), off_by=D("-2")),)


def test_a_misread_on_a_day_whose_last_row_has_an_empty_cell_breaks() -> None:
    # P2c: true 100 -> +10 = 110 -> +20 = 130 -> +20 (no cell) = 150; row 3's +20 misread as 0.00. The day's whole sum
    # (130) lands on a stated balance, but 130 is not the day's end: the rows that state a balance must chain
    misread: list[RowOutcome] = [
        opening_row(1, "100.00"),
        line(2, "2026-03-02", "10.00", "110.00"),
        line(3, "2026-03-02", "0.00", "130.00"),
        line(4, "2026-03-02", "20.00", None),
    ]
    s = check_balance_column(misread, flip=False)
    assert s.breaks == (
        Break(row=3, day=date(2026, 3, 2), stated=D("130.00"), expected=D("110.00"), off_by=D("20.00")),
    )
    assert s.not_checked == (NotChecked(4, AFTER_LAST_BALANCE),)
    # P2c': the same file read correctly agrees; the last row, after the day's last stated balance, is not checked
    correct = [*misread[:2], line(3, "2026-03-02", "20.00", "130.00"), misread[3]]
    s = check_balance_column(correct, flip=False)
    assert (s.breaks, s.checked_rows, s.not_checked) == ((), 2, (NotChecked(4, AFTER_LAST_BALANCE),))
    assert (s.closing, s.as_of) == (D("130.00"), date(2026, 3, 2))  # the last stated balance, never a sum


def test_a_break_whose_step_takes_an_empty_cell_names_no_row() -> None:
    # the step (+7 with no cell, +5 to 120.00) breaks the chain; the misread may be either row, so none is named
    rows: list[RowOutcome] = [
        opening_row(1, "100.00"),
        line(2, "2026-03-02", "10.00", "110.00"),
        line(3, "2026-03-02", "7.00", None),  # +5.00 misread
        line(4, "2026-03-02", "5.00", "120.00"),
    ]
    s = check_balance_column(rows, flip=False)
    assert [(b.row, b.day, b.off_by) for b in s.breaks] == [(None, date(2026, 3, 2), D("-2.00"))]
    rows[2] = line(3, "2026-03-02", "5.00", None)
    assert check_balance_column(rows, flip=False).breaks == ()


def test_a_descending_file_with_a_balance_on_one_row_of_a_day_agrees() -> None:
    # the bank prints the balance on the day's newest row (A3) or on its oldest (A4), newest first
    newest: list[RowOutcome] = [
        line(1, "2026-03-03", "1", "116"),
        line(2, "2026-03-02", "5", "115"),
        line(3, "2026-03-02", "10", None),
        opening_row(4, "100"),
    ]
    oldest: list[RowOutcome] = [
        line(1, "2026-03-03", "1", "116"),
        line(2, "2026-03-02", "5", None),
        line(3, "2026-03-02", "10", "110"),
        opening_row(4, "100"),
    ]
    for rows in (newest, oldest):
        s = check_balance_column(rows, flip=False)
        assert (s.breaks, s.checked_rows, s.closing) == ((), 3, D("116"))


def test_an_empty_cell_listed_against_the_files_order_within_its_day_breaks() -> None:
    # stated limit: a row with an empty cell is taken with the next stated row of its day in check order; a bank that
    # lists a day's rows oldest first inside a file whose days run newest first (balance on the day's last row) puts
    # it after that row, so the day breaks, and the next one too, the row carried to it (warnings, never a pass)
    rows: list[RowOutcome] = [
        line(1, "2026-03-03", "1", "116"),
        line(2, "2026-03-02", "10", None),
        line(3, "2026-03-02", "5", "115"),
        opening_row(4, "100"),
    ]
    s = check_balance_column(rows, flip=False)
    assert [(b.row, b.off_by) for b in s.breaks] == [(3, D("10")), (1, D("-10"))]


def test_day_groups_and_day_end_are_the_same_functions_reconcile_uses() -> None:
    days = [date(2026, 3, 1), date(2026, 3, 1), date(2026, 3, 2), date(2026, 3, 1)]
    assert [len(g) for g in day_groups(days, lambda d: d)] == [2, 1, 1]  # consecutive only
    # each row (its amount, its stated balance or None); the day's end when its rows chain from the balance before
    assert day_end(D("100"), [(D("-10"), D("90")), (D("-5"), D("85"))]) == D("85")
    assert day_end(D("100"), [(D("-5"), D("85")), (D("-10"), D("90"))]) == D("85")  # listed in another order
    assert day_end(D("100"), [(D("-10"), D("95")), (D("-5"), D("90"))]) is None
    assert day_end(D("100"), [(D("10"), D("110")), (D("0"), D("130"))]) is None  # the sum lands, no chain (V-2)
    # an empty cell (None) is taken with the next row of the day that states a balance
    assert day_end(D("100"), [(D("-10"), None), (D("-5"), D("85"))]) == D("85")
    assert day_end(D("100"), [(D("-10"), None), (D("-5"), D("90"))]) is None
    # rows after the day's last stated balance are not in its end (they are carried): the end is that balance (RF-1)
    assert day_end(D("100"), [(D("-10"), D("90")), (D("-5"), None)]) == D("90")
    assert day_end(D("100"), [(D("10"), D("110")), (D("0"), D("130")), (D("20"), None)]) is None  # P2c
    assert day_end(D("100"), [(D("-5"), None)]) is None  # no stated balance: no end


# --- the order and the sign -------------------------------------------------------------------------------------------


def test_a_file_whose_dates_descend_is_checked_from_the_bottom() -> None:
    newest_first = [line(2 + i, d, a, b) for i, (d, a, b) in enumerate(reversed(BOARD3))]
    s = check_balance_column(newest_first, flip=False)
    assert (s.opening, s.closing, s.as_of, s.breaks) == (D("3732.95"), D("5261.40"), date(2026, 3, 14), ())
    assert s.not_checked == (NotChecked(9, OPENING),)  # the oldest line, at the bottom of the file


def test_a_card_file_is_checked_in_its_own_sign_and_its_closing_given_in_the_ledgers() -> None:
    # the design's card example: purchases printed positive, the balance what you owe
    rows: list[RowOutcome] = [opening_row(1, "100.00"), line(2, "2026-03-04", "42.50", "142.50", flip=True)]
    s = check_balance_column(rows, flip=True)
    assert (s.breaks, s.opening, s.closing) == ((), D("100.00"), D("142.50"))
    assert s.closing_ledger_sign == D("-142.50")  # "closing balance -142.50 (you owe 142.50)"
    assert s.lines_sum == D("42.50")  # the file's own sign


def test_amounts_the_wrong_way_round_are_named_when_every_break_is_twice_its_amount() -> None:
    rows: list[RowOutcome] = [
        opening_row(1, "100.00"),
        line(2, "2026-03-04", "-42.50", "142.50"),
        line(3, "2026-03-05", "-10.00", "152.50"),
    ]
    s = check_balance_column(rows, flip=False)
    assert [b.off_by for b in s.breaks] == [D("85.00"), D("20.00")]
    assert s.sign_reversed is True


def test_one_sign_misread_among_rows_that_agree_is_not_the_wrong_way_round() -> None:
    # V-1, Part A (D2): "When **every** checked row is off by exactly twice its own amount"; here three rows agree
    # and one refund was read as a purchase: off by 10.00 = -2 x (-5.00), at its own row only
    rows: list[RowOutcome] = [
        opening_row(1, "100.00"),
        line(2, "2026-03-02", "-10.00", "90.00"),
        line(3, "2026-03-03", "-20.00", "70.00"),
        line(4, "2026-03-04", "-5.00", "75.00"),
        line(5, "2026-03-05", "-15.00", "60.00"),
    ]
    s = check_balance_column(rows, flip=False)
    assert [(b.row, b.off_by) for b in s.breaks] == [(4, D("10.00"))]
    assert s.sign_reversed is False


def test_an_unreadable_balance_cell_among_breaks_of_twice_their_amount_is_not_the_wrong_way_round() -> None:
    why = Unreadable("amount_not_a_number", "The amount is not a number.")
    rows: list[RowOutcome] = [
        opening_row(1, "100.00"),
        line(2, "2026-03-04", "-42.50", "142.50"),  # off by 85.00 = 2 x 42.50
        line(3, "2026-03-05", "-5.00", why),
        line(4, "2026-03-06", "-10.00", "157.50"),  # rows 3 and 4: off by 30.00 = 2 x 15.00
    ]
    s = check_balance_column(rows, flip=False)
    assert [b.off_by for b in s.breaks] == [D("85.00"), None, D("30.00")]
    assert s.sign_reversed is False  # a row whose balance cannot be read is not checked, so not "every"


def test_a_day_of_several_rows_the_wrong_way_round_in_any_order_is_off_by_twice_its_sum() -> None:
    # the file prints purchases positive while its balance falls, and lists the day newest first:
    # in the file's sign 100.00 + 30.00 = 130.00 was expected; the day ends at 70.00: off by -60.00 = -2 x 30.00
    rows: list[RowOutcome] = [
        opening_row(1, "100.00"),
        line(2, "2026-03-04", "20.00", "70.00"),
        line(3, "2026-03-04", "10.00", "90.00"),
    ]
    s = check_balance_column(rows, flip=False)
    assert s.breaks == (
        Break(row=None, day=date(2026, 3, 4), stated=D("70.00"), expected=D("130.00"), off_by=D("-60.00")),
    )
    assert s.sign_reversed is True


def test_one_break_that_is_not_twice_its_amount_is_not_the_wrong_way_round() -> None:
    rows: list[RowOutcome] = [
        opening_row(1, "100.00"),
        line(2, "2026-03-04", "-42.50", "142.50"),
        line(3, "2026-03-05", "-10.00", "142.50"),  # off by 10.00, not 20.00
    ]
    assert check_balance_column(rows, flip=False).sign_reversed is False


def test_breaks_with_no_amount_to_double_are_never_the_wrong_way_round() -> None:
    why = Unreadable("amount_not_a_number", "The amount is not a number.")
    rows: list[RowOutcome] = [opening_row(1, "100.00"), line(2, "2026-03-04", "-42.50", why)]
    assert check_balance_column(rows, flip=False).sign_reversed is False


def test_a_file_with_no_balance_says_so() -> None:
    rows = board3(tuple((d, a, None) for d, a, _ in BOARD3))
    s = check_balance_column(rows, flip=False)
    assert s == no_balance(rows)
    assert (s.source, s.opening, s.closing, s.checked_rows, s.breaks) == ("none", None, None, 0, ())
    assert s.lines_sum == D("1528.45")


# --- properties -------------------------------------------------------------------------------------------------------

_cents = st.integers(min_value=-500_000, max_value=500_000).filter(lambda c: c != 0)


@st.composite
def _statements(draw: st.DrawFn) -> tuple[Decimal, list[tuple[date, Decimal]]]:
    opening = D(draw(st.integers(min_value=-(10**7), max_value=10**7))) / 100
    steps = draw(st.lists(st.tuples(st.integers(min_value=0, max_value=2), _cents), min_size=1, max_size=30))
    day = date(2026, 1, 1)
    out: list[tuple[date, Decimal]] = []
    for gap, cents in steps:
        day += timedelta(days=gap)
        out.append((day, D(cents) / 100))
    return opening, out


def _rows(opening: Decimal, lines: list[tuple[date, Decimal]]) -> list[RowOutcome]:
    running = opening
    out: list[RowOutcome] = [opening_row(1, str(opening))]
    for i, (day, amount) in enumerate(lines):
        running += amount
        out.append(Line(i + 2, day, amount, amount, T, T, T, running))
    return out


@settings(max_examples=200, deadline=None)
@given(_statements())
def test_balances_written_from_the_amounts_always_agree(data: tuple[Decimal, list[tuple[date, Decimal]]]) -> None:
    opening, lines = data
    s = check_balance_column(_rows(opening, lines), flip=False)
    assert s.breaks == ()
    assert s.closing == opening + s.lines_sum
    assert s.checked_rows == len(lines)


@settings(max_examples=200, deadline=None)
@given(_statements(), st.data())
def test_one_changed_amount_breaks_only_at_its_day(
    data: tuple[Decimal, list[tuple[date, Decimal]]], pick: st.DataObject
) -> None:
    opening, lines = data
    rows = _rows(opening, lines)
    i = pick.draw(st.integers(min_value=0, max_value=len(lines) - 1))
    delta = D(pick.draw(_cents)) / 100
    old = rows[i + 1]
    assert isinstance(old, Line)
    assert isinstance(old.balance, Decimal)
    rows[i + 1] = Line(old.row, old.date, old.amount + delta, old.statement_amount + delta, T, T, T, old.balance)
    s = check_balance_column(rows, flip=False)
    day = lines[i][0]
    alone = sum(1 for d, _ in lines if d == day) == 1
    if alone:  # a day of one row: exactly one break, at that row
        assert s.breaks == (
            Break(row=old.row, day=None, stated=old.balance, expected=old.balance + delta, off_by=-delta),
        )
    else:  # several rows of one day: it breaks exactly when no order of its rows runs (V-2, the owner's chain)
        start = opening + sum((a for d, a in lines if d < day), D(0))
        today = [(r.statement_amount, r.balance) for r in rows[1:] if isinstance(r, Line) and r.date == day]
        if len(today) > 6:
            return  # the oracle tries every order
        assert any(b.day == day for b in s.breaks) is not _runs(start, today)
        balances = [opening, *(r.balance for r in rows[1:] if isinstance(r, Line) and isinstance(r.balance, Decimal))]
        changed_from = old.balance - old.statement_amount - delta
        flipped = _runs(start, [(-a, b) for a, b in today if isinstance(b, Decimal)])  # reads as the wrong way round
        if len(set(balances)) == len(balances) and changed_from not in balances and not flipped:
            # every balance distinct: the one row that breaks the chain is named, the day is off by the change, and
            # the check goes on from the day's end in the file, so no later day breaks
            end = balances[max(j for j, (d, _) in enumerate(lines) if d == day) + 1]
            assert s.breaks == (Break(row=old.row, day=day, stated=end, expected=end + delta, off_by=-delta),)


@settings(max_examples=200, deadline=None)
@given(_statements(), st.data())
def test_empty_cells_in_a_file_that_agrees_never_break(
    data: tuple[Decimal, list[tuple[date, Decimal]]], pick: st.DataObject
) -> None:
    # RF-3: any balance cells left empty (in check order) still agree; each line is checked or not checked after the
    # last stated balance, and the closing is the last stated balance
    opening, lines = data
    rows = _rows(opening, lines)
    blank = pick.draw(st.lists(st.booleans(), min_size=len(lines), max_size=len(lines)))
    for i, empty in enumerate(blank):
        old = rows[i + 1]
        assert isinstance(old, Line)
        if empty:
            rows[i + 1] = Line(old.row, old.date, old.amount, old.statement_amount, T, T, T, None)
    s = check_balance_column(rows, flip=False)
    assert s.breaks == ()
    stated = [r for r in rows[1:] if isinstance(r, Line) and r.balance is not None]
    after = [r.row for r in rows[1:] if isinstance(r, Line) and r.row > max((x.row for x in stated), default=1)]
    assert s.not_checked == tuple(NotChecked(row, AFTER_LAST_BALANCE) for row in after)
    assert s.checked_rows == len(lines) - len(after)
    assert s.closing == (stated[-1].balance if stated else opening)


def _runs(start: Decimal, rows: list[tuple[Decimal, Decimal | Unreadable | None]]) -> bool:
    """Whether some order of `rows` (amount, stated balance) runs from `start`: the oracle, by every order."""
    for order in permutations(rows):
        running = start
        for amount, balance in order:
            running += amount
            if running != balance:
                break
        else:
            return True
    return False


@settings(max_examples=200, deadline=None)
@given(_statements(), st.randoms(use_true_random=False))
def test_a_days_rows_listed_in_any_order_agree(data: tuple[Decimal, list[tuple[date, Decimal]]], rnd: Random) -> None:
    opening, lines = data
    rows = _rows(opening, lines)
    shuffled: list[RowOutcome] = [rows[0]]
    for group in day_groups(rows[1:], lambda r: r.date if isinstance(r, Line) else date.min):
        rnd.shuffle(group)
        shuffled.extend(group)
    s = check_balance_column(shuffled, flip=False)
    assert (s.breaks, s.closing, s.checked_rows) == ((), opening + s.lines_sum, len(lines))


# --- OFX's closing balance (D16; the owner's answer of 2026-12-12) ----------------------------------------------------


def ofx_lines(*days: str) -> list[RowOutcome]:
    return [line(i + 1, d, "-4.50", None) for i, d in enumerate(days)]


def test_an_ofx_closing_is_at_the_end_of_the_day_before_dtasof_when_the_file_proves_it() -> None:
    s = check_ofx(
        ofx_lines("2026-03-14", "2026-03-15"),
        closing=D("1000.00"),
        closing_ledger=D("1000.00"),
        stated=date(2026, 3, 16),
        end=date(2026, 3, 17),
    )
    assert (s.source, s.closing, s.closing_ledger_sign, s.as_of) == (
        "ofx",
        D("1000.00"),
        D("1000.00"),
        date(2026, 3, 15),
    )
    assert (s.closed_day, s.lines_on_day, s.lines_after, s.breaks, s.checked_rows) == (True, 0, 0, (), 0)
    assert s.lines_sum == D("-9.00")


def test_an_ofx_closing_on_the_first_date_there_is_claims_no_day_before_it() -> None:
    s = check_ofx([], closing=D("1"), closing_ledger=D("1"), stated=date.min, end=date(2026, 3, 17))
    assert (s.as_of, s.closed_day) == (date.min, False)


def test_an_ofx_closing_keeps_dtasofs_time_of_day() -> None:
    # V-12: the owner's wording "1,000.00 on 16 March, as the bank states it (time given: 09:12)" needs the time
    s = check_ofx(
        ofx_lines("2026-03-16"),
        closing=D("1000.00"),
        closing_ledger=D("1000.00"),
        stated=date(2026, 3, 16),
        stated_time=time(9, 12),
        end=date(2026, 3, 16),
    )
    assert (s.as_of, s.closed_day, s.stated_time) == (date(2026, 3, 16), False, time(9, 12))
    untimed = check_ofx(
        ofx_lines("2026-03-14"), closing=D("1"), closing_ledger=D("1"), stated=date(2026, 3, 16), end=None
    )
    assert untimed.stated_time is None


@pytest.mark.parametrize(
    ("days", "end", "rejected", "on_day", "after"),
    [
        (("2026-03-15", "2026-03-16"), date(2026, 3, 17), False, 1, 0),  # case 1a/1b: a line on DTASOF's day
        (("2026-03-14",), date(2026, 3, 16), False, 0, 0),  # the list ends on DTASOF's day: not the whole day
        (("2026-03-14",), date(2026, 3, 14), False, 0, 0),  # the list ends before it
        (("2026-03-14",), None, False, 0, 0),  # no DTEND
        (("2026-03-14",), date(2026, 3, 17), True, 0, 0),  # a row was listed: its date is unknown
    ],
)
def test_an_ofx_closing_not_proven_closed_is_the_banks_figure_at_its_own_date(
    days: tuple[str, ...], end: date | None, rejected: bool, on_day: int, after: int
) -> None:
    rows = ofx_lines(*days)
    if rejected:
        rows.append(Rejected(len(rows) + 1, 0, "ofx_amount", "The amount is not a number.", T))
    s = check_ofx(rows, closing=D("1000.00"), closing_ledger=D("1000.00"), stated=date(2026, 3, 16), end=end)
    assert (s.as_of, s.closed_day, s.lines_on_day, s.lines_after) == (date(2026, 3, 16), False, on_day, after)


def test_lines_dated_after_dtasof_are_counted_and_do_not_undo_a_proven_closed_day() -> None:
    # case 1c: a line after the balance's moment is not in it; the day before DTASOF is still proven closed
    rows = ofx_lines("2026-03-15", "2026-03-20")
    s = check_ofx(
        rows, closing=D("1000.00"), closing_ledger=D("1000.00"), stated=date(2026, 3, 16), end=date(2026, 3, 20)
    )
    assert (s.as_of, s.closed_day, s.lines_on_day, s.lines_after) == (date(2026, 3, 15), True, 0, 1)


def test_an_ofx_closing_is_not_a_closed_day_when_the_files_dates_state_different_zones() -> None:
    # RF-2, P3a: DTASOF written in UTC (16 March 02:00, 21:00 on the 15th in New York), a line written in New York time
    # at 22:00 on the 15th (after the balance was taken): every other proof holds, but the file states two zones, so
    # the day before DTASOF is not proven closed (the owner's "only when the file proves it")
    rows = ofx_lines("2026-03-15")
    proven = check_ofx(
        rows, closing=D("1000.00"), closing_ledger=D("1000.00"), stated=date(2026, 3, 16), end=date(2026, 3, 17)
    )
    assert (proven.closed_day, proven.zones_differ) == (True, False)
    s = check_ofx(
        rows,
        closing=D("1000.00"),
        closing_ledger=D("1000.00"),
        stated=date(2026, 3, 16),
        end=date(2026, 3, 17),
        zones_differ=True,
    )
    assert (s.as_of, s.closed_day, s.zones_differ) == (date(2026, 3, 16), False, True)
    # the counts stay, and `zones_differ` tells the window that a line near DTASOF may or may not be in it (P3b)
    assert (s.lines_on_day, s.lines_after) == (0, 0)


def test_an_ofx_file_with_no_closing_has_nothing_to_check() -> None:
    s = check_ofx(ofx_lines("2026-03-14"), closing=None, closing_ledger=None, stated=None, end=None)
    assert (s.source, s.closing, s.as_of, s.closed_day) == ("none", None, None, None)


def test_an_unreadable_ofx_closing_is_a_break_with_its_reason() -> None:
    why = Unreadable("ofx_balance", "The closing balance is not a number.")
    s = check_ofx(ofx_lines("2026-03-14"), closing=why, closing_ledger=None, stated=None, end=None)
    assert (s.source, s.closing, s.breaks) == ("ofx", None, (Break(None, None, None, None, None, reason=why),))


# --- verifier round 3 (V3-2, V3-4) ------------------------------------------------------------------------------------


def test_a_file_the_wrong_way_round_after_a_day_of_empty_cells_is_named_and_off_by_twice() -> None:
    # V3-2 (D2): true amounts +10 (day 1), +5 (day 2, its cell empty), +2 then +1 (day 3; balances 110, 115, 117, 118),
    # read as -10, -5, -2, -1; day 3 listed newest first. Every checked day is off by twice its own amounts
    rows: list[RowOutcome] = [
        opening_row(1, "100"),
        line(2, "2026-03-01", "-10", "110"),
        line(3, "2026-03-02", "-5", None),
        line(4, "2026-03-03", "-1", "118"),
        line(5, "2026-03-03", "-2", "117"),
    ]
    s = check_balance_column(rows, flip=False)
    assert [(b.day, b.row, b.stated, b.off_by) for b in s.breaks] == [
        (None, 2, D("110"), D("20")),
        (date(2026, 3, 3), None, D("118"), D("16")),
    ]
    assert s.sign_reversed


def test_a_file_the_wrong_way_round_after_a_days_empty_cell_tail_is_named_and_off_by_twice() -> None:
    # V3-2, the carried amount now the empty-cell tail of the day before (RF-1): true +10 (110), +5 (115), +3 (no
    # cell, 118), then +2, +1 (120, 121) listed newest first; read as negatives
    rows: list[RowOutcome] = [
        opening_row(1, "100"),
        line(2, "2026-03-01", "-10", "110"),
        line(3, "2026-03-02", "-5", "115"),
        line(4, "2026-03-02", "-3", None),
        line(5, "2026-03-03", "-1", "121"),
        line(6, "2026-03-03", "-2", "120"),
    ]
    s = check_balance_column(rows, flip=False)
    assert [(b.stated, b.off_by) for b in s.breaks] == [(D("110"), D("20")), (D("115"), D("10")), (D("121"), D("12"))]
    assert s.sign_reversed


def test_a_break_comes_before_the_reason_of_a_row_carried_after_it() -> None:
    # V3-4: the breaks keep check order: the day's break (at its last stated row) before an unreadable cell carried
    # after it
    why = Unreadable("amount_bad", "The balance is not a number.")
    rows: list[RowOutcome] = [
        opening_row(1, "100.00"),
        line(2, "2026-03-02", "10.00", "115.00"),
        line(3, "2026-03-02", "5.00", why),
    ]
    s = check_balance_column(rows, flip=False)
    assert [(b.row, b.reason) for b in s.breaks] == [(2, None), (3, why)]


# --- unread rows (S1520, BL-1563): what a row nobody could read may have changed is compared with nothing -------------


def unread(row: int) -> Rejected:
    return Rejected(row, 3, "amount_not_a_number", "The amount is not a number.", T)


def told(rows: list[RowOutcome]) -> tuple[int, int, bool]:
    """How many lines agree or break, how many breaks there are, and whether the signs are told as reversed."""
    s = check_balance_column(rows, flip=False)
    return s.checked_rows, len(s.breaks), s.sign_reversed


@pytest.mark.parametrize("purchase", ["20.00", "-20.00"], ids=["right signs", "reversed signs"])
@pytest.mark.parametrize("newest_first", [False, True])
def test_an_unread_row_before_a_day_proves_its_signs_neither_way(purchase: str, newest_first: bool) -> None:
    # the backlog's example, a card as printed: 100.00 owed, a payment of 40.00 nobody could read, then a purchase of
    # 20.00 with 80.00 owed. +20.00 is off by -40.00, exactly twice; -20.00 "agrees"
    rows: list[RowOutcome] = [
        line(1, "2026-03-02", "30.00", "100.00"),
        unread(2),
        line(3, "2026-03-04", purchase, "80.00"),
    ]
    if newest_first:
        rows = [line(1, "2026-03-04", purchase, "80.00"), unread(2), line(3, "2026-03-02", "30.00", "100.00")]
    assert told(rows) == (0, 0, False)
    s = check_balance_column(rows, flip=False)
    assert {n.why for n in s.not_checked} == {UNREAD_ROW}
    assert sorted(n.row for n in s.not_checked) == [1, 3]
    assert s.closing == D("80.00")  # the file states it


@pytest.mark.parametrize("purchase", ["20.00", "-20.00"], ids=["right signs", "reversed signs"])
def test_an_unread_row_after_a_day_can_be_that_days_line(purchase: str) -> None:
    # the 4th lists its newest line first: the purchase of 20.00 (80.00 after it), then the unread payment of 40.00
    rows: list[RowOutcome] = [opening_row(1, "100.00"), line(2, "2026-03-04", purchase, "80.00"), unread(3)]
    assert told(rows) == (0, 0, False)


@pytest.mark.parametrize("purchase", ["20.00", "-20.00"], ids=["right signs", "reversed signs"])
def test_a_day_beside_an_unread_row_gives_the_next_day_no_balance_to_start_from(purchase: str) -> None:
    # the 4th lists its newest line first: the unread payment of 40.00 (60.00 after it, unread too), then a purchase of
    # 10.00 with 100.00 after it. The 5th starts from 60.00, which no read row states
    rows: list[RowOutcome] = [
        opening_row(1, "90.00"),
        unread(2),
        line(3, "2026-03-04", "10.00", "100.00"),
        line(4, "2026-03-05", purchase, "80.00"),
    ]
    assert told(rows) == (0, 0, False)


@pytest.mark.parametrize("purchase", ["20.00", "-20.00"], ids=["right signs", "reversed signs"])
def test_an_unread_row_among_a_days_lines_leaves_the_day_unchecked(purchase: str) -> None:
    rows: list[RowOutcome] = [
        opening_row(1, "70.00"),
        line(2, "2026-03-04", "30.00", "100.00"),
        unread(3),
        line(4, "2026-03-04", purchase, "80.00"),
    ]
    assert told(rows) == (0, 0, False)


@pytest.mark.parametrize("purchase", ["20.00", "-20.00"], ids=["right signs", "reversed signs"])
def test_an_unread_row_among_days_with_empty_balance_cells_reaches_the_next_balance(purchase: str) -> None:
    rows: list[RowOutcome] = [
        opening_row(1, "100.00"),
        line(2, "2026-03-03", "0.00", None),
        unread(3),
        line(4, "2026-03-04", "0.00", None),
        line(5, "2026-03-05", purchase, "80.00"),
    ]
    assert told(rows) == (0, 0, False)


def test_the_check_goes_on_past_an_unread_row() -> None:
    outcomes = board3()
    outcomes[3] = unread(5)
    s = check_balance_column(outcomes, flip=False)
    # rows 4 and 6 stand beside it, and row 7 starts from row 6's day
    assert s.not_checked == (NotChecked(2, OPENING), *(NotChecked(n, UNREAD_ROW) for n in (4, 6, 7)))
    assert (s.breaks, s.checked_rows, s.opening, s.closing) == ((), 3, D("3732.95"), D("5261.40"))
    assert s.lines_sum == D("1528.45") - D("-96.10")
    outcomes[6] = line(8, "2026-03-11", "-36.75", "5650.40")  # -63.75 misread: still a break where it is
    s = check_balance_column(outcomes, flip=False)
    assert [(b.row, b.off_by) for b in s.breaks] == [(8, D("-27.00"))]


def test_a_file_listed_newest_first_has_its_unread_row_in_the_same_place() -> None:
    outcomes = board3()
    outcomes[5] = unread(7)
    turned = [replace(x, row=11 - x.row) for x in reversed(outcomes)]
    s = check_balance_column(turned, flip=False)
    assert [11 - n.row for n in s.not_checked if n.why == UNREAD_ROW] == [6, 8, 9]
    assert (s.breaks, s.checked_rows, s.opening, s.closing) == ((), 3, D("3732.95"), D("5261.40"))


def test_a_days_lines_after_its_last_balance_are_carried_or_listed_beside_an_unread_row() -> None:
    rows: list[RowOutcome] = [
        unread(1),
        line(2, "2026-03-03", "1.00", "90.00"),
        line(3, "2026-03-03", "2.00", None),
        line(4, "2026-03-04", "10.00", "102.00"),
        line(5, "2026-03-04", "5.00", None),
        line(6, "2026-03-05", "7.00", "114.00"),
    ]
    s = check_balance_column(rows, flip=False)
    # row 5 comes after the 4th's balance, whose end is known: it is checked with the 5th
    assert s.not_checked == tuple(NotChecked(n, UNREAD_ROW) for n in (2, 3, 4))
    assert (s.checked_rows, s.breaks) == (2, ())


def test_a_balance_only_row_before_an_unread_row_is_still_checked() -> None:
    rows: list[RowOutcome] = [
        opening_row(1, "100.00"),
        line(2, "2026-03-03", "20.00", None),
        opening_row(3, "120.00"),
        unread(4),
        line(5, "2026-03-04", "1.00", "121.00"),
    ]
    s = check_balance_column(rows, flip=False)
    assert (s.checked_rows, s.breaks, s.not_checked) == (1, (), (NotChecked(5, UNREAD_ROW),))


def test_signs_reversed_past_an_unread_row_are_still_told() -> None:
    rows: list[RowOutcome] = [
        line(1, "2026-03-02", "30.00", "100.00"),
        unread(2),
        line(3, "2026-03-04", "5.00", "80.00"),
        line(4, "2026-03-05", "5.00", "85.00"),
        line(5, "2026-03-06", "-20.00", "105.00"),
    ]
    assert told(rows) == (1, 1, True)


def test_a_balance_only_row_after_an_unread_row_starts_the_check_again() -> None:
    # the balance it states is the file's own, so the day after it is checked; the balance itself is compared with none
    rows: list[RowOutcome] = [
        opening_row(1, "100.00"),
        unread(2),
        opening_row(3, "60.00"),
        line(4, "2026-03-04", "20.00", "80.00"),
    ]
    assert told(rows) == (1, 0, False)
    rows[3] = line(4, "2026-03-04", "25.00", "80.00")
    assert told(rows) == (1, 1, False)


def test_no_opening_is_worked_out_across_an_unread_row() -> None:
    first = check_balance_column([unread(1), *board3()], flip=False)
    assert (first.opening, first.opening_ledger_sign, first.closing) == (None, None, D("5261.40"))
    assert first.not_checked == (NotChecked(2, UNREAD_ROW), NotChecked(3, UNREAD_ROW))
    assert (first.checked_rows, first.breaks) == (6, ())
    beside = check_balance_column([line(1, "2026-03-02", "-1.00", "99.00"), unread(2)], flip=False)
    assert (beside.opening, beside.closing, beside.as_of) == (None, D("99.00"), date(2026, 3, 2))
    stated = check_balance_column([opening_row(1, "100.00"), unread(2), *board3(first_row=3)], flip=False)
    assert stated.opening == D("100.00")  # a balance the file states on a row of its own


def test_no_opening_is_worked_out_from_a_day_an_unread_row_ends() -> None:
    rows: list[RowOutcome] = [
        line(1, "2026-03-02", "1.00", "101.00"),
        line(2, "2026-03-02", "2.00", "103.00"),
        unread(3),
    ]
    s = check_balance_column(rows, flip=False)
    assert (s.opening, s.checked_rows, [n.why for n in s.not_checked]) == (None, 0, [UNREAD_ROW, UNREAD_ROW])


@pytest.mark.parametrize("sign", [1, -1], ids=["right signs", "reversed signs"])
def test_a_day_that_chains_both_ways_round_shows_no_end(sign: int) -> None:
    # 100 to 120 to 140 by +20 and +20; turned round, the same balances run from 160 to 140 to 120. The 5th's -10.00
    # (130.00 after it) turned round would "agree" from 120.00
    rows: list[RowOutcome] = [
        unread(1),
        line(2, "2026-03-03", str(sign), "100.00"),
        line(3, "2026-03-04", str(sign * 20), "120.00"),
        line(4, "2026-03-04", str(sign * 20), "140.00"),
        line(5, "2026-03-05", str(sign * -10), "130.00"),
    ]
    assert told(rows) == (0, 0, False)


def test_a_day_whose_lines_do_not_hang_together_shows_no_end() -> None:
    # 90 to 100, and apart from it 50 to 60 to 50: the day is misread, so what follows it starts from nothing known
    rows: list[RowOutcome] = [
        unread(1),
        line(2, "2026-03-03", "1.00", "90.00"),
        line(3, "2026-03-04", "10.00", "100.00"),
        line(4, "2026-03-04", "10.00", "60.00"),
        line(5, "2026-03-04", "-10.00", "50.00"),
        line(6, "2026-03-05", "7.00", "107.00"),
    ]
    s = check_balance_column(rows, flip=False)
    assert (s.checked_rows, [n.row for n in s.not_checked], s.closing) == (0, [2, 3, 4, 5, 6], D("107.00"))


def test_the_closing_of_a_day_whose_end_cannot_be_told_is_not_given() -> None:
    # the unread row parts the day's two chains (100.00 to 90.00, 50.00 to 45.00): either can be the day's end
    rows: list[RowOutcome] = [
        opening_row(1, "100.00"),
        line(2, "2026-03-04", "-10.00", "90.00"),
        unread(3),
        line(4, "2026-03-04", "-5.00", "45.00"),
    ]
    s = check_balance_column(rows, flip=False)
    assert (s.opening, s.closing, s.closing_ledger_sign, s.as_of) == (D("100.00"), None, None, None)


def test_a_day_that_ends_where_it_began_gives_no_end_without_the_balance_before_it() -> None:
    # +10 and -10: the day runs from 90 to 90 or from 100 to 100, and nothing read says which
    rows: list[RowOutcome] = [
        unread(1),
        line(2, "2026-03-03", "1.00", "90.00"),
        line(3, "2026-03-04", "10.00", "100.00"),
        line(4, "2026-03-04", "-10.00", "90.00"),
        line(5, "2026-03-05", "7.00", "107.00"),
        line(6, "2026-03-06", "1.00", "108.00"),
    ]
    s = check_balance_column(rows, flip=False)
    assert (s.checked_rows, s.breaks) == (1, ())
    assert [n.row for n in s.not_checked] == [2, 3, 4, 5]


@settings(max_examples=150, deadline=None)
@given(st.data())
def test_no_verdict_depends_on_what_an_unread_row_held(data: st.DataObject) -> None:
    """The oracle, from the spec: a file's true lines (each day listed oldest or newest line first), some of them
    unread. With the right signs nothing breaks; with every sign turned round, no line that is checked agrees."""
    amounts = data.draw(st.lists(st.sampled_from([-40, -20, -10, 10, 20, 40]), min_size=1, max_size=6))
    days = sorted(data.draw(st.lists(st.integers(1, 5), min_size=len(amounts), max_size=len(amounts))))
    lost = data.draw(st.lists(st.booleans(), min_size=len(amounts), max_size=len(amounts)))
    backwards = data.draw(st.booleans())  # the day's order in the file
    running = 1000
    true: list[tuple[int, int, int, bool]] = []  # its day, its amount, the balance after it, and whether it is unread
    for day, amount, gone in zip(days, amounts, lost, strict=True):
        running += amount
        true.append((day, amount, running, gone))
    listed = [
        x for day in day_groups(true, lambda x: date(2026, 3, x[0])) for x in (reversed(day) if backwards else day)
    ]

    def read(sign: int) -> list[RowOutcome]:
        rows: list[RowOutcome] = [opening_row(1, "1000")]
        for n, (day, amount, balance, gone) in enumerate(listed, 2):
            rows.append(unread(n) if gone else line(n, f"2026-03-0{day}", str(sign * amount), str(balance)))
        return rows

    right = check_balance_column(read(1), flip=False)
    assert (right.breaks, right.sign_reversed) == ((), False)
    turned = check_balance_column(read(-1), flip=False)
    if turned.checked_rows:
        assert turned.breaks
    for s in (right, turned):  # every line read is in one place: checked, or listed as not checked with its reason
        assert s.checked_rows + len(s.not_checked) == sum(not gone for *_, gone in listed)


def test_a_day_of_many_lines_beside_an_unread_row_costs_what_its_lines_do() -> None:
    rows: list[RowOutcome] = [unread(1), line(2, "2026-03-03", "1", "1")]
    balance = 1
    for n in range(3, 20_003):  # by 1 and 2 in turn, so the day chains one way round only
        balance += 1 + n % 2
        rows.append(line(n, "2026-03-04", str(1 + n % 2), str(balance)))
    s = check_balance_column([*rows, line(20_003, "2026-03-05", "1", str(balance + 1))], flip=False)
    assert (s.closing, s.checked_rows, s.breaks) == (D(balance + 1), 1, ())  # a walk per line would not end in minutes
