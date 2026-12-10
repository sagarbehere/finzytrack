"""The tabular reader: every row of a file in one bucket, the lines' amounts and dates exact (INV-14; L4-03, L4-04;
CAP-IMP-CSV, CAP-IMP-BUCKETS; `app.importing.core.tabular`; A-import B.2 "The buckets", Finance meaning).

Expected values come from the spec: A-import's worked example (opening 3,732.95, eight lines summing to +1,528.45,
closing 5,261.40, its running balances), the bucket rules of `tabular`'s docstring (from B.2 and INV-14), L4-03's
debit and credit case, D2's sign rules, and hand-checked rows.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterator, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.domain.parse import AMOUNT_NOT_A_NUMBER, AMOUNT_SEPARATORS, DATE_NO_SUCH_DAY, DATE_NOT_IN_FORMAT, Unreadable
from app.domain.text import UntrustedText
from app.importing.core.buckets import Line, NotTransaction, NotTransactionWhy, Rejected, RowOutcome, tally
from app.importing.core.csv_rows import csv_rows
from app.importing.core.tabular import (
    AMOUNT_MISSING,
    CELL_HOLDS_ROWS,
    DEBIT_AND_CREDIT,
    ROW_WIDTH,
    SIGN_CONTRADICTS_COLUMN,
    SKIPPED_READS_AS_LINE,
    read_rows,
)
from app.importing.rules.model import RuleRead, TabularRule, read_rule
from tests.importing import statements

pytestmark = [
    pytest.mark.inv("INV-14"),
    pytest.mark.closes("L4-03"),
    pytest.mark.cap("CAP-IMP-BUCKETS"),
    pytest.mark.cap("CAP-IMP-CSV"),
]

HEADER, FOOTER, BLANK, NO_AMOUNT = (
    NotTransactionWhy.HEADER,
    NotTransactionWhy.FOOTER,
    NotTransactionWhy.BLANK,
    NotTransactionWhy.NO_AMOUNT,
)


def rule(data: dict[str, Any]) -> TabularRule:
    read = read_rule(data)
    assert isinstance(read, RuleRead), read
    return read.rule


def read_csv(text: str, data: dict[str, Any]) -> list[RowOutcome]:
    r = rule(data)
    return list(read_rows(csv_rows([text.encode(r.encoding)], r.encoding, r.separator), r))


def lines(outcomes: list[RowOutcome]) -> list[Line]:
    return [o for o in outcomes if isinstance(o, Line)]


def whys(outcomes: list[RowOutcome]) -> dict[int, NotTransactionWhy]:
    return {o.row: o.why for o in outcomes if isinstance(o, NotTransaction)}


def rejected(outcomes: list[RowOutcome]) -> dict[int, Rejected]:
    return {o.row: o for o in outcomes if isinstance(o, Rejected)}


BALANCE_RULE = {**statements.BOFA_CHECKING_RULE, "columns": {"date": 1, "payee": 2, "amount": 3, "balance": 4}}


def test_the_worked_example_reads_every_line_with_its_balance() -> None:
    """A-import Finance meaning (board 3): the eight lines, their running balances, and every other row bucketed."""
    out = read_csv(statements.BOFA_CHECKING_CSV, BALANCE_RULE)
    got = lines(out)
    assert [(ln.row, ln.date, ln.amount, ln.payee.text) for ln in got] == [
        (9, date(2026, 3, 2), Decimal("-42.50"), "CORNER BAKERY"),
        (10, date(2026, 3, 3), Decimal("-18.20"), "CITY TRANSIT"),
        (11, date(2026, 3, 5), Decimal("2400.00"), "PAYROLL NORTHWIND LTD"),
        (12, date(2026, 3, 7), Decimal("-96.10"), "GREEN GROCER"),
        (13, date(2026, 3, 7), Decimal("-12.00"), "MUSEUM CAFE"),
        (14, date(2026, 3, 10), Decimal("-250.00"), "TRANSFER TO SAVINGS"),
        (15, date(2026, 3, 12), Decimal("-63.75"), "POWER AND LIGHT CO"),
        (16, date(2026, 3, 14), Decimal("-389.00"), "AUTO LOAN PAYMENT"),
    ]
    assert [ln.balance for ln in got] == [
        Decimal(b) for b in ("3690.45", "3672.25", "6072.25", "5976.15", "5964.15", "5714.15", "5650.40", "5261.40")
    ]
    assert sum(ln.amount for ln in got) == Decimal("1528.45")
    assert {ln.amount.as_tuple().exponent for ln in got} == {-2}  # the written scale (INV-06)
    assert whys(out) == {**dict.fromkeys(range(1, 8), HEADER), 8: NO_AMOUNT, 17: BLANK}
    buckets = tally(out)
    assert (buckets.rows, buckets.lines, len(buckets.not_transactions), len(buckets.rejected)) == (17, 8, 9, 0)


def test_a_rule_without_a_balance_column_reads_no_balance() -> None:
    out = read_csv(statements.BOFA_CHECKING_CSV, statements.BOFA_CHECKING_RULE)
    assert {ln.balance for ln in lines(out)} == {None}


def test_debit_and_credit_columns_and_the_footer_counted_as_v03_counted_it() -> None:
    """L4-03 and V 3.10: row 24's withdrawal with "0.00" in the Cr column is -5000.00 (v0.3: +0.00); the twenty
    footer rows end on the empty record after the last line break, so the last line (row 27) is read."""
    out = read_csv(statements.AXIS_NRO_CSV, statements.AXIS_NRO_RULE)
    assert [(ln.row, ln.date, ln.amount) for ln in lines(out)] == [
        (22, date(2026, 3, 2), Decimal("-420.00")),
        (23, date(2026, 3, 4), Decimal("85000.00")),
        (24, date(2026, 3, 5), Decimal("-5000.00")),
        (25, date(2026, 3, 6), Decimal("-25000.00")),
        (27, date(2026, 3, 7), Decimal("312.40")),
    ]
    assert whys(out) == {**dict.fromkeys(range(1, 21), HEADER), **dict.fromkeys(range(28, 48), FOOTER)}
    bad = rejected(out)
    assert list(bad) == [21, 26]
    assert (bad[26].column, bad[26].why) == (1, DATE_NO_SUCH_DAY.why)
    # the seed rule maps no Balance column, so the bank's dated opening row is listed (owner, 2026-12-10)
    assert (bad[21].column, bad[21].why) == (4, AMOUNT_MISSING.why)
    assert tally(out).rows == 47


def test_a_dated_row_with_empty_amounts_and_a_balance_is_not_a_transaction_keeping_its_balance() -> None:
    """Owner, 2026-12-10: "List it; balance-only rows quiet (Recommended)": the opening balance line, with the rule's
    Balance column mapped, is set aside and keeps its balance for the statement check (RT-F6)."""
    columns = {"date": 1, "payee": 3, "amount_debit": 4, "amount_credit": 5, "balance": 6}
    out = read_csv(statements.AXIS_NRO_CSV, {**statements.AXIS_NRO_RULE, "columns": columns})
    assert {o.row: o for o in out}[21] == NotTransaction(21, NO_AMOUNT, Decimal("50000.00"))
    assert list(rejected(out)) == [26]


@pytest.mark.parametrize(
    "row",
    [
        "2026-03-02,n/a,SHOP,12.00",
        "2026-03-02,,SHOP,",
        "2026-03-02,PENDING,SHOP,12.00",
        "2026-03-02,,SHOP",
        "2026-03-02,-,SHOP",
        "2026-03-02",
    ],
)
def test_a_dated_row_without_an_amount_is_listed_unless_only_its_balance_is_written(row: str) -> None:
    """Owner, 2026-12-10: a dated row with no number where the money goes is could-not-be-read, except an empty
    amount beside a written balance (S0282 V-03: an unquoted comma can push text into the amount column)."""
    (out,) = read_csv(row, {"name": "b", "columns": {"date": 1, "amount": 2, "payee": 3, "balance": 4}})
    assert isinstance(out, Rejected)
    assert (out.column, out.why) == (2, AMOUNT_MISSING.why)


def test_a_column_title_row_the_rule_does_not_skip_is_not_a_transaction() -> None:
    """The NRE rule skips 19 rows; row 20 holds the column titles, with no digit where the money goes."""
    out = read_csv(statements.AXIS_NRE_CSV, statements.AXIS_NRE_RULE)
    assert whys(out)[20] == NO_AMOUNT
    assert [(ln.row, ln.amount, ln.memo.text) for ln in lines(out)] == [
        (21, Decimal("-12000.00"), "000101"),
        (22, Decimal("150000.00"), ""),
        (23, Decimal("-59.00"), ""),
    ]
    assert not rejected(out)


@pytest.mark.parametrize(
    ("debit", "credit", "expected"),
    [
        ("500.00", "", "-500.00"),
        ("", "500.00", "500.00"),
        ("-500.00", "", "-500.00"),
        ("500.00", "0.00", "-500.00"),
        ("0.00", "500.00", "500.00"),
        ("0", "0.00", "0.00"),
        ("0.00", "", "0.00"),
        ("500.00", "-", "-500.00"),
        ("-", "500.00", "500.00"),
        ("500.00 Dr", "0.00", "-500.00"),
        ("+0.00", "500.00", "500.00"),
        ("500.00 Dr", "", "-500.00"),
        ("(500.00)", "", "-500.00"),
    ],
)
def test_a_debit_is_money_out_and_a_credit_money_in(debit: str, credit: str, expected: str) -> None:
    out = read_csv(
        f'2026-03-02,"{debit}","{credit}",SHOP\n',
        {"name": "split", "columns": {"date": 1, "amount_debit": 2, "amount_credit": 3, "payee": 4}},
    )
    (line,) = lines(out)
    assert str(line.amount) == expected


@pytest.mark.parametrize(
    ("debit", "credit", "column", "reason"),
    [
        ("500.00", "20.00", 2, DEBIT_AND_CREDIT),
        ("12,50", "", 2, AMOUNT_SEPARATORS),
        ("", "1x", 3, AMOUNT_NOT_A_NUMBER),
        ("1x", "20.00", 2, AMOUNT_NOT_A_NUMBER),
        ("0.00", "1x", 3, AMOUNT_NOT_A_NUMBER),
        ("", "-500.00", 3, SIGN_CONTRADICTS_COLUMN),
        ("", "(500.00)", 3, SIGN_CONTRADICTS_COLUMN),
        ("", "500.00 Dr", 3, SIGN_CONTRADICTS_COLUMN),
        ("500.00 Cr", "", 2, SIGN_CONTRADICTS_COLUMN),
        ("+500.00", "", 2, SIGN_CONTRADICTS_COLUMN),
    ],
)
def test_a_row_with_two_amounts_or_an_unreadable_one_is_rejected_at_its_column(
    debit: str, credit: str, column: int, reason: Unreadable
) -> None:
    out = read_csv(
        f'2026-03-02,"{debit}","{credit}",SHOP\n',
        {"name": "split", "columns": {"date": 1, "amount_debit": 2, "amount_credit": 3, "payee": 4}},
    )
    (bad,) = rejected(out).values()
    assert (bad.column, bad.why, bad.message) == (column, reason.why, reason.message)


def test_a_flipped_rule_writes_the_ledgers_sign_and_keeps_the_files() -> None:
    """A-import Finance meaning: a card file prints the purchase as 42.50; the line is -42.50 on the card account,
    while the statement check adds 42.50 in the file's own sign (D2)."""
    data = {"name": "card", "sign": "flip", "columns": {"date": 1, "amount": 2, "payee": 3, "balance": 4}}
    out = read_csv(
        "2026-03-02,42.50,BOOKSHOP,142.50\n2026-03-03,-100.00,PAYMENT THANK YOU,42.50\n2026-03-04,0.00,ZERO,42.50\n",
        data,
    )
    assert [(ln.amount, ln.statement_amount, ln.balance) for ln in lines(out)] == [
        (Decimal("-42.50"), Decimal("42.50"), Decimal("142.50")),
        (Decimal("100.00"), Decimal("-100.00"), Decimal("42.50")),
        (Decimal("0.00"), Decimal("0.00"), Decimal("42.50")),
    ]
    assert not lines(out)[2].amount.is_signed()


def test_negate_amounts_is_the_same_flip() -> None:
    data = {"name": "card", "negate_amounts": True, "columns": {"date": 1, "amount": 2}}
    (line,) = lines(read_csv("2026-03-02,42.50\n", data))
    assert (line.amount, line.statement_amount) == (Decimal("-42.50"), Decimal("42.50"))


def test_balance_sign_flips_the_balance_only() -> None:
    """D2: a file whose Balance column counts the other way from its amounts."""
    data = {"name": "b", "balance_sign": "flip", "columns": {"date": 1, "amount": 2, "balance": 3}}
    out = read_csv("2026-03-02,-42.50,57.50\n2026-03-03,1.00,0.00\n", data)
    assert [(ln.amount, ln.balance) for ln in lines(out)] == [
        (Decimal("-42.50"), Decimal("-57.50")),
        (Decimal("1.00"), Decimal("0.00")),
    ]
    zero = lines(out)[1].balance
    assert isinstance(zero, Decimal)
    assert not zero.is_signed()


def test_a_balance_cell_that_cannot_be_read_keeps_the_line() -> None:
    """A-import B.2: a balance cell that is not an amount is a break for the statement check, not a rejected line."""
    data = {"name": "b", "columns": {"date": 1, "amount": 2, "balance": 3}}
    out = read_csv('2026-03-02,-42.50,"12,50"\n2026-03-03,-1.00,\n2026-03-04,-1.00,n/a\n', data)
    got = lines(out)
    assert [ln.amount for ln in got] == [Decimal("-42.50"), Decimal("-1.00"), Decimal("-1.00")]
    assert got[0].balance == AMOUNT_SEPARATORS
    assert got[1].balance is None
    assert got[2].balance is None


def test_rejected_rows_name_the_column_and_reason_and_keep_the_raw_line_for_the_window() -> None:
    data = {"name": "r", "date_format": "%d/%m/%Y", "columns": {"date": 1, "amount": 2, "payee": 3}}
    out = read_csv(
        '31/02/2026,10.00,SHOP E\n06/03/2026 10:22,11.00,"SHOP, F"\n,13.00,SHOP H\n08/03/2026,1x,SHOP I\n', data
    )
    bad = rejected(out)
    assert {row: (r.column, r.why) for row, r in bad.items()} == {
        1: (1, DATE_NO_SUCH_DAY.why),
        2: (1, DATE_NOT_IN_FORMAT.why),
        3: (1, "date_empty"),
        4: (2, AMOUNT_NOT_A_NUMBER.why),
    }
    assert bad[2].raw_line == UntrustedText('06/03/2026 10:22,11.00,"SHOP, F"')
    assert all("SHOP" not in r.message for r in bad.values())


@pytest.mark.parametrize(
    ("row", "why"),
    [
        (" ", BLANK),
        (",,,", BLANK),
        ("  ,\t, ", BLANK),
        ("Date,Amount,Payee", NO_AMOUNT),
        ("Closing balance,,", NO_AMOUNT),
        ("Opening balance,-,", NO_AMOUNT),
    ],
)
def test_rows_that_hold_no_money_are_named_not_transactions(row: str, why: NotTransactionWhy) -> None:
    out = read_csv(row, {"name": "n", "columns": {"date": 1, "amount": 2, "payee": 3}})
    assert out == [NotTransaction(1, why)]


@pytest.mark.parametrize(
    "row",
    [
        "2026-03-02,1x,SHOP",
        "Total,1234.00,",
        ",13.00,SHOP",
        "2026-02-30,13.00,SHOP",
        "2026-03-02,1.23E+05,SHOP",
        "2026-03-02,n/a,SHOP",
    ],
)
def test_a_row_with_a_digit_where_the_money_goes_is_never_a_not_transaction(row: str) -> None:
    """INV-14's must-not-pass: a row that may move money is a line or rejected, never set aside unread."""
    (outcome,) = read_csv(row, {"name": "n", "columns": {"date": 1, "amount": 2, "payee": 3}})
    assert isinstance(outcome, Rejected)


def test_a_short_row_reads_its_missing_cells_as_empty() -> None:
    out = read_csv(
        "2026-03-02,-5.00\n2026-03-03\n", {"name": "s", "columns": {"date": 1, "amount": 2, "payee": 5, "balance": 6}}
    )
    assert [(o.row, type(o).__name__) for o in out] == [(1, "Line"), (2, "Rejected"), (3, "NotTransaction")]
    (line,) = lines(out)
    assert (line.payee.text, line.balance) == ("", None)


def test_skip_counts_larger_than_the_file_bucket_every_row_once() -> None:
    out = read_csv(
        "Title\nNote\n",
        {"name": "s", "skip_lines_start": 2, "skip_lines_end": 5, "columns": {"date": 1, "amount": 2}},
    )
    assert out == [NotTransaction(1, HEADER), NotTransaction(2, HEADER), NotTransaction(3, FOOTER)]


def test_the_header_count_wins_over_the_footer_count_for_a_row_in_both() -> None:
    out = read_csv(
        "a\nb\nc\n", {"name": "s", "skip_lines_start": 2, "skip_lines_end": 3, "columns": {"date": 1, "amount": 2}}
    )
    assert whys(out) == {1: HEADER, 2: HEADER, 3: FOOTER, 4: FOOTER}


def test_the_reader_streams_holding_back_only_the_footer() -> None:
    """A-import B.2 "What each step costs": the reader yields each row's outcome before reading far ahead; it holds
    only the last `skip_lines_end` rows."""
    taken: list[int] = []

    def rows() -> Iterator[Sequence[str]]:
        for n in range(1, 1_000_001):
            taken.append(n)
            yield ["2026-03-02", "1.00"]

    stream = read_rows(rows(), rule({"name": "s", "skip_lines_end": 3, "columns": {"date": 1, "amount": 2}}))
    first = next(stream)
    assert first.row == 1
    assert len(taken) == 4  # row 1 and the three rows that might be its footer


ROW_CELLS = st.lists(
    st.sampled_from(
        [
            "",
            " ",
            "2026-03-02",
            "02/03/2026",
            "1.00",
            "-1,234.00",
            "(5)",
            "0.00",
            "1x",
            "Dr 5",
            "abc",
            "-",
            "12,50",
            "31/02/2026",
        ]
    ),
    min_size=0,
    max_size=6,
)


@given(
    rows=st.lists(ROW_CELLS, max_size=40),
    skip_start=st.integers(0, 5),
    skip_end=st.integers(0, 5),
    split=st.booleans(),
    balance=st.booleans(),
    flip=st.booleans(),
)
def test_property_every_row_lands_in_exactly_one_bucket(
    rows: list[list[str]], skip_start: int, skip_end: int, split: bool, balance: bool, flip: bool
) -> None:
    """Property (INV-14): whatever the rows and the rule, one outcome per row, numbered 1 to n in order, and
    `rows = lines + not transactions + rejected`."""
    columns: dict[str, int] = {"date": 1, "payee": 4}
    columns |= {"amount_debit": 2, "amount_credit": 3} if split else {"amount": 2}
    if balance:
        columns["balance"] = 5
    data = {
        "name": "p",
        "skip_lines_start": skip_start,
        "skip_lines_end": skip_end,
        "sign": "flip" if flip else "as_written",
        "columns": columns,
    }
    out = list(read_rows(rows, rule(data)))
    assert [o.row for o in out] == list(range(1, len(rows) + 1))
    buckets = tally(out)
    assert buckets.rows == len(rows) == buckets.lines + len(buckets.not_transactions) + len(buckets.rejected)
    for o in out:
        if isinstance(o, Line):
            assert o.amount == (-o.statement_amount if flip else o.statement_amount)


def test_tally_refuses_a_stream_that_drops_or_repeats_a_row() -> None:
    nt = NotTransaction
    with pytest.raises(ValueError, match="dropped or counted twice"):
        tally([nt(1, BLANK), nt(3, BLANK)])
    with pytest.raises(ValueError, match="dropped or counted twice"):
        tally([nt(1, BLANK), nt(1, BLANK)])
    with pytest.raises(ValueError, match="dropped or counted twice"):
        tally([nt(2, BLANK)])


def test_a_cell_that_holds_rows_is_listed_never_hiding_them() -> None:
    """S0282 RT-F1 repro 2: a quote closed late swallows the rows between into one cell; the row is listed with the
    cell's column, so the user sees the file needs fixing."""
    rule_data = {"name": "q", "date_format": "%d/%m/%Y", "columns": {"date": 1, "amount": 2, "narration": 3}}
    text = '01/03/2026,-10.00,"ACME\n02/03/2026,-20.00,SHOP\n03/03/2026,-30.00,CAFE"\n04/03/2026,500.00,SALARY\n'
    out = read_csv(text, rule_data)
    assert [(r.row, r.column, r.why) for r in rejected(out).values()] == [(1, 3, CELL_HOLDS_ROWS.why)]
    assert [ln.amount for ln in lines(out)] == [Decimal("500.00")]


def test_a_cell_with_a_line_break_and_no_date_after_it_still_reads() -> None:
    out = read_csv('2026-03-02,-1.00,"two\nlines"\n', {"name": "q", "columns": {"date": 1, "amount": 2, "memo": 3}})
    assert [ln.memo.text for ln in lines(out)] == ["two\nlines"]


@pytest.mark.parametrize(
    ("data", "text", "column"),
    [
        (
            {"name": "t", "columns": {"date": 1, "payee": 2, "amount": 3, "balance": 4}},
            "Date,Payee,Amount,Balance\n2026-03-02,SHOP, INC,-42.50,3690.45\n2026-03-03,CAFE,-10.00,3680.45\n",
            5,
        ),
        (
            {"name": "t", "columns": {"date": 1, "payee": 2, "amount_debit": 3, "amount_credit": 4, "balance": 5}},
            "Date,Payee,Dr,Cr,Bal\n2026-03-02,SHOP, INC,42.50,,3690.45\n2026-03-03,CAFE,10.00,,3680.45\n",
            6,
        ),
    ],
)
def test_a_row_shifted_by_an_unquoted_separator_is_listed(data: dict[str, Any], text: str, column: int) -> None:
    """S0282 RT-F2: `SHOP, INC` unquoted pushes every cell one column right, so the amount column would read the
    payee's tail or the balance; the row is wider than the header and is listed, never read with a wrong amount."""
    out = read_csv(text, {**data, "skip_lines_start": 1})
    assert [(r.row, r.column, r.why) for r in rejected(out).values()] == [(2, column, ROW_WIDTH.why)]
    assert [ln.amount for ln in lines(out)] == [Decimal("-10.00")]


def test_the_first_row_sets_the_width_when_nothing_is_skipped_and_trailing_empty_cells_do_not_count() -> None:
    data = {"name": "t", "columns": {"date": 1, "payee": 2, "amount": 3}}
    out = read_csv("2026-03-02,A,-1.00\n2026-03-03,B,-2.00,,\n2026-03-04,C, D,-3.00\n", data)
    assert [ln.row for ln in lines(out)] == [1, 2]
    assert [(r.row, r.why) for r in rejected(out).values()] == [(3, ROW_WIDTH.why)]


@pytest.mark.parametrize(
    ("text", "skip_start", "skip_end", "row"),
    [
        ("Date,Amount\n2026-03-02,-1.00\n2026-03-03,-2.00\n", 2, 0, 2),
        ("2026-03-02,-1.00\n2026-03-14,98.00\nTotal,97.00\n", 0, 3, 2),
    ],
)
def test_a_skipped_row_that_reads_as_a_line_is_listed(text: str, skip_start: int, skip_end: int, row: int) -> None:
    """S0282 RT-F3 (INV-14): a skip count one too large never hides a transaction; the row is listed."""
    data = {
        "name": "s",
        "skip_lines_start": skip_start,
        "skip_lines_end": skip_end,
        "columns": {"date": 1, "amount": 2},
    }
    out = read_csv(text, data)
    assert [(r.row, r.why) for r in rejected(out).values()] == [(row, SKIPPED_READS_AS_LINE.why)]


def test_a_large_amount_keeps_every_digit_through_the_flip_and_the_debit_column() -> None:
    """S0282 RT-F8: beyond 28 digits the sign is applied exactly."""
    digits = "12345678901234567890123456789.12"
    flip = {"name": "c", "sign": "flip", "columns": {"date": 1, "amount": 2}}
    (line,) = lines(read_csv(f"2026-03-02,{digits}\n", flip))
    assert str(line.amount) == "-" + digits
    split = {"name": "s", "columns": {"date": 1, "amount_debit": 2, "amount_credit": 3}}
    (line,) = lines(read_csv(f"2026-03-02,{digits},\n", split))
    assert str(line.amount) == "-" + digits


CSV_CELLS = st.lists(
    st.sampled_from(
        ["", "2026-03-02", "1.00", "-1,234.00", "a,b", 'say "hi"', "two\nlines", "x\n2026-03-03,1.00", "Dr 5", "n/a"]
    ),
    min_size=0,
    max_size=5,
)


@given(rows=st.lists(CSV_CELLS, max_size=25), skip_start=st.integers(0, 3), skip_end=st.integers(0, 3))
def test_property_every_record_of_a_csv_file_lands_in_exactly_one_bucket(
    rows: list[list[str]], skip_start: int, skip_end: int
) -> None:
    """Property (INV-14), through the CSV reader (S0282 V-01): whatever the cells (quotes, separators and line breaks
    inside them), every record the file holds is one outcome, numbered 1 to n, and the counts add up."""
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(rows)
    data = {
        "name": "p",
        "skip_lines_start": skip_start,
        "skip_lines_end": skip_end,
        "columns": {"date": 1, "amount": 2, "payee": 3},
    }
    outcomes = read_csv(out.getvalue(), data)
    records = len(rows) + (1 if rows else 0)  # and the empty record after the last line break, as v0.3 counted it
    assert [o.row for o in outcomes] == list(range(1, records + 1))
    buckets = tally(outcomes)
    assert buckets.rows == records == buckets.lines + len(buckets.not_transactions) + len(buckets.rejected)


def test_a_skipped_row_whose_cell_holds_rows_is_listed() -> None:
    """S0282 V-01: a late-closed quote that starts in a header row swallows rows just as well."""
    text = 'Date,"Notes\n2026-03-02,-1.00"\n2026-03-03,-2.00\n'
    data = {"name": "s", "skip_lines_start": 1, "columns": {"date": 1, "amount": 2}}
    out = read_csv(text, data)
    assert [(r.row, r.column, r.why) for r in rejected(out).values()] == [(1, 2, CELL_HOLDS_ROWS.why)]
