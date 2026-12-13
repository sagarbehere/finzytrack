"""The tabular reader: every row of a file in one bucket, the lines' amounts and dates exact (INV-14; L4-03, L4-04;
CAP-IMP-CSV, CAP-IMP-BUCKETS; `app.importing.core.tabular`; A-import B.2 "The buckets", Finance meaning).

Expected values come from the spec: A-import's worked example (opening 3,732.95, eight lines summing to +1,528.45,
closing 5,261.40, its running balances), the bucket rules of `tabular`'s docstring (from B.2 and INV-14), L4-03's
debit and credit case, D2's sign rules, and hand-checked rows.
"""

from __future__ import annotations

import csv
import dataclasses
import io
import re
from collections.abc import Iterator, Sequence
from datetime import date
from decimal import Decimal
from typing import Any, cast

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.domain.parse import AMOUNT_NOT_A_NUMBER, AMOUNT_SEPARATORS, DATE_NO_SUCH_DAY, DATE_NOT_IN_FORMAT, Unreadable
from app.domain.text import UntrustedText
from app.importing.core.buckets import (
    Line,
    NotTransaction,
    NotTransactionWhy,
    Rejected,
    RowOutcome,
    UnreadableFile,
    tally,
)
from app.importing.core.csv_rows import csv_rows, open_csv
from app.importing.core.rows import GridRow, Part, grid_rows
from app.importing.core.tabular import (
    AMOUNT_MISSING,
    CELL_HAS_LINE_BREAK,
    DEBIT_AND_CREDIT,
    DEBIT_SIGN_MIXED,
    DR_CR_UNKNOWN,
    HEADER_ENDS_IN_QUOTE,
    ROW_WIDTH_WHY,
    SIGN_CONTRADICTS_COLUMN,
    SIGN_CONTRADICTS_DR_CR,
    SKIPPED_READS_AS_LINE,
    ColumnsNotConfirmed,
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
    """The rule, stating its column count: the test's own `column_count`, else the rule's rightmost mapped column (the
    files of these tests are as wide as their rules, unless the test says otherwise)."""
    read = read_rule(data)
    assert isinstance(read, RuleRead), read
    if "column_count" not in data:
        read = read_rule({**data, "column_count": read.rule.columns.highest})
        assert isinstance(read, RuleRead), read
    return read.rule


def read_csv(text: str, data: dict[str, Any]) -> list[RowOutcome]:
    r = rule(data)
    out = read_rows(open_csv(lambda: [text.encode(r.encoding)], r), r)
    assert not isinstance(out, ColumnsNotConfirmed), out
    return list(out)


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
    columns = {"date": 1, "payee": 2, "amount": 3}
    out = read_csv(statements.BOFA_CHECKING_CSV, {**statements.BOFA_CHECKING_RULE, "columns": columns})
    assert {ln.balance for ln in lines(out)} == {None}
    # without its Balance column the bank's dated beginning-balance row is listed (owner, 2026-12-10)
    assert [(r.row, r.why) for r in rejected(out).values()] == [(8, AMOUNT_MISSING.why)]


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
    assert whys(out) == {**dict.fromkeys(range(1, 21), HEADER), 21: NO_AMOUNT, **dict.fromkeys(range(28, 48), FOOTER)}
    bad = rejected(out)
    assert list(bad) == [26]
    assert (bad[26].column, bad[26].why) == (1, DATE_NO_SUCH_DAY.why)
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
        "2026-03-02,,SHOP,",
        "2026-03-02,PENDING,SHOP,12.00",
        "2026-03-02,,SHOP,n/a",
        "2026-03-02,-,SHOP,",
    ],
)
def test_a_dated_row_without_an_amount_is_listed_unless_only_its_balance_is_written(row: str) -> None:
    """Owner, 2026-12-10: a dated row with no number where the money goes is could-not-be-read, except an empty
    amount beside a written balance (S0282 V-03: an unquoted comma can push text into the amount column)."""
    (out,) = read_csv(row, {"name": "b", "columns": {"date": 1, "amount": 2, "payee": 3, "balance": 4}})
    assert isinstance(out, Rejected)
    assert (out.column, out.why) == (2, AMOUNT_MISSING.why)


def test_a_dash_placeholder_beside_a_balance_is_a_balance_only_row() -> None:
    """S0282 F7 (a surviving mutant): `-` is a placeholder, so the row is the quiet balance-only kind."""
    (out,) = read_csv(
        "2026-03-02,-,SHOP,12.00", {"name": "b", "columns": {"date": 1, "amount": 2, "payee": 3, "balance": 4}}
    )
    assert out == NotTransaction(1, NO_AMOUNT, Decimal("12.00"))


@pytest.mark.parametrize("balance", ["see note 1", '"1.000.000,00"', "12-34"])
def test_a_dated_row_whose_balance_cell_does_not_read_as_a_number_is_listed(balance: str) -> None:
    """S0282 RT8-F3 (B.2: a balance-only row is "a dated row whose amount cells are empty and whose Balance cell holds
    a number"): a Balance cell with a digit that does not read as an amount is no balance, so the row is a dated row
    with no amount and is listed (`amount_missing`), never set aside as an opening or closing balance line."""
    out = read_csv(f"02/02/2026,SHOP,,{balance}\n", {**BALANCE_RULE, "date_format": "%d/%m/%Y", "skip_lines_start": 0})
    assert [(r.row, r.why) for r in rejected(out).values()] == [(1, AMOUNT_MISSING.why)]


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


def test_a_row_shorter_than_the_rules_columns_is_listed() -> None:
    """Rounds 4 and 5 (owner, "B: Rule states its columns", "Yes, B as chosen"): a row with fewer cells than the
    rule's `column_count` is cut short or shifted; it is listed, never read with empty cells for what is missing."""
    data = {"name": "s", "column_count": 4, "columns": {"date": 1, "amount": 2, "payee": 3, "memo": 4}}
    out = read_csv("2026-03-02,-5.00,A,\n2026-03-03,-6.00,B,REF\n2026-03-04,-7.00,C\n", data)
    assert [(ln.row, ln.memo.text) for ln in lines(out)] == [(1, ""), (2, "REF")]
    assert [(r.row, r.why) for r in rejected(out).values()] == [(3, ROW_WIDTH_WHY)]


def test_skip_counts_larger_than_the_file_bucket_every_row_once() -> None:
    out = read_csv(
        "Title\nNote\n",
        {"name": "s", "skip_lines_start": 2, "skip_lines_end": 5, "columns": {"date": 1, "amount": 2}},
    )
    assert out == [
        NotTransaction(1, HEADER, raw_line=UntrustedText("Title")),
        NotTransaction(2, HEADER, raw_line=UntrustedText("Note")),
        NotTransaction(3, FOOTER, raw_line=UntrustedText("")),
    ]


def test_the_header_count_wins_over_the_footer_count_for_a_row_in_both() -> None:
    out = read_csv(
        "a\nb\nc\n", {"name": "s", "skip_lines_start": 2, "skip_lines_end": 3, "columns": {"date": 1, "amount": 2}}
    )
    assert whys(out) == {1: HEADER, 2: HEADER, 3: FOOTER, 4: FOOTER}


def test_the_reader_reads_the_file_twice_streaming_holding_back_only_the_footer() -> None:
    """A-import B.2 "What each step costs": a first pass surveys the file (the usual cell count, the debits' signs),
    then the second yields each row's outcome before reading far ahead; it holds only the last `skip_lines_end`
    rows (S0282 fix round 2: two linear passes, never the file in memory)."""
    taken: list[list[int]] = []

    def rows() -> Iterator[Sequence[str]]:
        taken.append([])
        for n in range(1, 10_001):
            taken[-1].append(n)
            yield ["2026-03-02", "1.00"]

    stream = read_rows(
        lambda start, end: grid_rows(rows(), start, end),
        rule({"name": "s", "skip_lines_end": 3, "columns": {"date": 1, "amount": 2}}),
    )
    assert not isinstance(stream, ColumnsNotConfirmed)
    first = next(stream)
    assert first.row == 1
    assert [len(t) for t in taken] == [10_000, 4]  # the whole survey, then row 1 and the three that might be its footer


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
    """Property (INV-14): whatever the rows and the rule, the file is refused as a whole, or there is one outcome per
    row, numbered 1 to n in order, and `rows = lines + not transactions + rejected`."""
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
    read = read_rows(lambda start, end: grid_rows(rows, start, end), rule(data))
    assert not isinstance(read, ColumnsNotConfirmed)
    out = list(read)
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
    text = (
        '01/03/2026,-10.00,"ACME\n02/03/2026,-20.00,SHOP\n03/03/2026,-30.00,CAFE"\n04/03/2026,500.00,SALARY\n'
        "05/03/2026,-1.00,CAFE\n"
    )
    out = read_csv(text, rule_data)
    assert [(r.row, r.column, r.why) for r in rejected(out).values()] == [(1, 3, CELL_HAS_LINE_BREAK.why)]
    assert [ln.amount for ln in lines(out)] == [Decimal("500.00"), Decimal("-1.00")]


@pytest.mark.parametrize(
    "columns", [{"date": 1, "amount": 2, "narration": 3}, {"date": 2, "narration": 3, "amount": 4}]
)
def test_any_cell_with_a_line_break_is_listed_whatever_the_column_order(columns: dict[str, int]) -> None:
    """Owner, 2026-12-10 ("B: Simplify by policy (Recommended)"): a late-closed quote swallows rows whether or not
    the date is the first column (S0282 round 2, F2); a real multi-line narration is listed too (stated)."""
    first = columns == {"date": 1, "amount": 2, "narration": 3}
    text = (
        '01/03/2026,-10.00,"ACME\n02/03/2026,-20.00,SHOP"\n04/03/2026,500.00,SALARY\n05/03/2026,-1.00,CAFE\n'
        if first
        else '1,01/03/2026,"ACME,-10.00\n2,02/03/2026,SHOP,-20.00\n3,03/03/2026,CAFE 12",-30.00\n'
        "4,04/03/2026,SALARY,500.00\n5,05/03/2026,CAFE,-1.00\n"
    )
    out = read_csv(text, {"name": "q", "date_format": "%d/%m/%Y", "columns": columns})
    assert [(r.row, r.why) for r in rejected(out).values()] == [(1, CELL_HAS_LINE_BREAK.why)]
    assert [ln.amount for ln in lines(out)] == [Decimal("500.00"), Decimal("-1.00")]
    assert (
        read_csv(
            '2026-03-02,-1.00,"two\nlines"\n2026-03-03,-1.00,one\n',
            {"name": "q", "columns": {"date": 1, "amount": 2, "memo": 3}},
        )[0].row
        == 1
    )


@pytest.mark.parametrize(
    ("data", "count", "text"),
    [
        (
            {"date": 1, "payee": 2, "amount": 3, "balance": 4},
            4,
            "Date,Payee,Amount,Balance\n2026-03-02,SHOP, INC,-42.50,3690.45\n2026-03-03,CAFE,-10.00,3680.45\n",
        ),
        (
            {"date": 1, "payee": 2, "amount_debit": 3, "amount_credit": 4, "balance": 5},
            5,
            "Date,Payee,Dr,Cr,Bal\n2026-03-02,SHOP, INC,42.50,,3690.45\n2026-03-03,CAFE,10.00,,3680.45\n",
        ),
        (  # the last column, unmapped, is empty on the shifted row: its balance lands beyond the count
            {"date": 1, "payee": 2, "amount_debit": 3, "amount_credit": 4, "balance": 5},
            6,
            "Date,Payee,Dr,Cr,Bal,Remarks\n2026-03-02,SHOP, INC,42.50,,3690.45,X\n2026-03-03,CAFE,10.00,,3680.45,\n",
        ),
        (  # every row padded with trailing separators: the count is the rows' cells (S0282 round 7, exact count)
            {"date": 1, "payee": 2, "amount_debit": 3, "amount_credit": 4, "balance": 5},
            8,
            "Date,Payee,Dr,Cr,Bal,,,\n2026-03-02,SHOP, INC,42.50,,3690.45,,,\n2026-03-03,CAFE,10.00,,3680.45,,,\n",
        ),
        (  # the payee's tail is a number
            {"date": 1, "payee": 2, "amount": 3, "memo": 4},
            4,
            "Date,Payee,Amount,Ref\n2026-03-02,MOBILE RECHARGE, 9876543210,-199.00,R\n2026-03-03,CAFE,-10.00,R\n",
        ),
        (  # a payee ending in a comma
            {"date": 1, "payee": 2, "amount": 3, "balance": 4},
            4,
            "Date,Payee,Amount,Balance\n2026-03-02,ACME,,-500.00,490.00\n2026-03-03,CAFE,-10.00,3680.45\n",
        ),
    ],
)
def test_a_row_shifted_by_an_unquoted_separator_is_listed(data: dict[str, int], count: int, text: str) -> None:
    """S0282 RT-F2, rounds 2-4 (owner, 2026-12-10: "B: Rule states its columns (Recommended)"): an unquoted separator
    pushes a value beyond the rule's column count, so the row is listed, never read with a wrong amount."""
    out = read_csv(text, {"name": "t", "skip_lines_start": 1, "column_count": count, "columns": data})
    bad = rejected(out)
    assert [(r.row, r.why) for r in bad.values()] == [(2, ROW_WIDTH_WHY)]
    assert f"has {count + 1} cells; the rule says {count}" in bad[2].message
    assert len(lines(out)) == 1


def test_a_file_the_rules_separator_does_not_split_lists_every_row() -> None:
    """S0282 RT2-F6, round 4: a semicolon file under a comma rule is one cell a row, fewer than the rule's columns
    need: every row is listed, none read."""
    out = read_csv(
        "Date;Payee;Amount\n2026-03-01;CAFE;-10.00\n2026-03-02;SHOP;-5.00\n",
        {"name": "t", "skip_lines_start": 1, "columns": {"date": 1, "payee": 2, "amount": 3}},
    )
    assert not lines(out)
    assert [(r.row, r.why) for r in rejected(out).values()] == [(2, ROW_WIDTH_WHY), (3, ROW_WIDTH_WHY)]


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


@pytest.mark.parametrize(
    ("data", "body"),
    [
        (  # the date in column 2, debit and credit
            {
                "column_count": 6,
                "columns": {"date": 2, "payee": 3, "amount_debit": 4, "amount_credit": 5, "balance": 6},
            },
            "1,01/02/2026,CAFE,4.50,,995.50\n2,03/02/2026,SHOP,,50.00,1045.50\n",
        ),
        (  # an indicator column
            {
                "column_count": 4,
                "columns": {"date": 1, "payee": 2, "amount": 3, "dr_cr": 4},
                "dr_cr_values": {"debit": "Dr", "credit": "Cr"},
            },
            "01/02/2026,CAFE,4.50,Dr\n03/02/2026,SALARY,1000.00,Cr\n",
        ),
        (  # every row ending with a separator, the count the rows' number of cells
            {"column_count": 4, "columns": {"date": 1, "payee": 2, "amount": 3}},
            "01/02/2026,CAFE,-4.50,\n03/02/2026,SHOP,-50.00,\n",
        ),
    ],
)
@pytest.mark.parametrize("where", ["header", "footer"])
def test_a_clean_transaction_in_a_skip_region_one_too_long_is_listed(
    data: dict[str, Any], body: str, where: str
) -> None:
    """Owner, round 8 ("Stop guessing (Recommended)": "a skipped row that reads completely as a transaction under the
    rule is listed. That catches a skip count that is simply wrong."): a skip count one too large over an undamaged
    transaction lists it, in a header or a footer, in each layout. @regression-guard (listed on 4cc97b9b too; the
    rule round 8 keeps)."""
    first, second = body.splitlines()
    if where == "header":  # the transaction right after the title, the rule skipping it too
        text = f"Title\n{second}\n{first}\nEnd of statement\n"
        skip, target = {"skip_lines_start": 2, "skip_lines_end": 2}, 2
    else:  # the last transaction before the footer, the rule skipping it too
        text = f"Title\n{first}\n{second}\nEnd of statement\n"
        skip, target = {"skip_lines_start": 1, "skip_lines_end": 3}, 3
    out = read_csv(text, {"name": "c", "date_format": "%d/%m/%Y", **skip, **data})
    assert [(r.row, r.why) for r in rejected(out).values()] == [(target, SKIPPED_READS_AS_LINE.why)]
    assert len(lines(out)) == 1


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
    """Property (INV-14), through the CSV reader (S0282 V-01; S0290): whatever the cells (quotes, separators and line
    breaks inside them), the file is refused as a whole exactly when the lines between the cut ones are not strict
    CSV, or there is one outcome per cut line and per record of the rest, numbered 1 to n, and the counts add up.
    The expected count is worked out here from the text itself (lines split at CR, LF or CRLF, the empty line after
    the last line break counted, as v0.3 counted its empty record)."""
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(rows)
    text = out.getvalue()
    data = {
        "name": "p",
        "skip_lines_start": skip_start,
        "skip_lines_end": skip_end,
        "columns": {"date": 1, "amount": 2, "payee": 3},
    }
    physical = re.findall(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+$", text) + ([""] if text.endswith("\n") else [])
    header = min(skip_start, len(physical))
    footer = min(skip_end, len(physical) - header)
    try:
        records = len(list(csv.reader(physical[header : len(physical) - footer], strict=True)))
    except csv.Error:
        with pytest.raises(UnreadableFile):
            read_csv(text, data)
        return
    outcomes = read_csv(text, data)
    expected = header + records + footer
    assert [o.row for o in outcomes] == list(range(1, expected + 1))
    buckets = tally(outcomes)
    assert buckets.rows == expected == buckets.lines + len(buckets.not_transactions) + len(buckets.rejected)
    assert all(o.why in (HEADER, FOOTER) for o in outcomes if isinstance(o, NotTransaction) and o.raw_line)


def test_a_quote_opened_in_a_header_line_never_swallows_a_transaction() -> None:
    """S0290 (owner, 2026-12-11: "Count physical lines (Recommended)"; it replaces S0282 V-01's listing of the header
    row that swallowed rows): the header line is cut off before the CSV reader sees the file, so its open quote ends
    with it; the transaction whose cell closed the quote is read on its own row, and listed there: the header ends
    inside its quote (`header_ends_in_quote`, S0290 round 1, owner: "Boundary check (Recommended)"; the hand-off listed
    it for the stray quote in its amount cell). Fails on the base (row 1 listed as `cell_has_line_break`, the
    transaction inside it)."""
    text = 'Date,"Notes\n2026-03-02,-1.00"\n2026-03-03,-2.00\n'
    data = {"name": "s", "skip_lines_start": 1, "columns": {"date": 1, "amount": 2}}
    out = read_csv(text, data)
    assert out[0] == NotTransaction(1, HEADER, raw_line=UntrustedText('Date,"Notes'))
    assert [(r.row, r.column, r.why) for r in rejected(out).values()] == [(2, 1, HEADER_ENDS_IN_QUOTE.why)]
    assert [(ln.row, ln.amount) for ln in lines(out)] == [(3, Decimal("-2.00"))]


R4_DATA = (
    '01/03/2026,SHOP A,-42.50,"3,690.45",R1\n02/03/2026,SHOP B,-18.20,"3,672.25",R2\n'
    '03/03/2026,PAYROLL,"2,400.00","6,072.25",R3\n'
)
R4_TRUTH = [Decimal("-42.50"), Decimal("-18.20"), Decimal("2400.00")]
DC_RULE = {"name": "dc", "columns": {"date": 1, "payee": 2, "amount_debit": 3, "amount_credit": 4}}


@pytest.mark.parametrize(
    ("debits", "listed"),
    [
        (["500.00", "20.00", "-42.50"], {3}),  # the minus is the fewer kind: a likely reversal
        (["-500.00", "-20.00", "42.50"], {3}),  # the unsigned one is the fewer kind
        (["500.00", "(42.50)", "30.00"], {2}),  # parentheses count as a minus
        (["500.00", "-42.50"], {1, 2}),  # as many of each: both listed
        (["-500.00", "-20.00", "-42.50"], set[int]()),  # every debit with a minus: read as money out
        (["500.00 Dr", "20.00", "30.00"], {1}),  # Dr counts as a minus (S0282 RT5-F6)
        (["-500.00", "-20.00", "30.00 Dr"], set[int]()),  # so a Dr among minus debits is the same kind
        (["5.00 Dr", "6.00 Dr", "7.00"], {3}),  # and an unsigned debit among Dr debits is the fewer kind
    ],
)
def test_debits_mixing_minus_and_unsigned_list_the_fewer_kind(debits: list[str], listed: set[int]) -> None:
    """Owner, 2026-12-10 ("List it when signs are mixed (Recommended)"): a minus on a debit in a file whose debits are
    otherwise unsigned is often a reversal (money back in), so the fewer kind is listed; a tie lists both kinds."""
    text = "".join(f'2026-03-0{n},P{n},"{d}",\n' for n, d in enumerate(debits, 1))
    out = read_csv(text, DC_RULE)
    assert {r.row for r in rejected(out).values() if r.why == DEBIT_SIGN_MIXED.why} == listed
    assert {ln.amount < 0 for ln in lines(out)} <= {True}


def test_a_credit_of_minus_zero_beside_a_debit_reads_the_debit() -> None:
    """S0282 F7 (a surviving mutant): a zero has no sign to contradict its column."""
    (line,) = lines(read_csv("2026-03-02,P,500.00,-0.00\n", DC_RULE))
    assert line.amount == Decimal("-500.00")


def test_a_skipped_row_with_an_impossible_date_and_an_amount_stays_a_footer() -> None:
    """Owner, round 8 ("Stop guessing (Recommended)"; it supersedes round 2's F4 rule): a skipped row is listed only
    when it reads completely as a transaction under the rule; one with an impossible date does not, so it stays a
    footer (a damaged row inside a miscounted footer is two faults: A-import IR12 p)."""
    out = read_csv(
        "2026-03-02,-1.00\n2026-02-30,-5.00\n", {"name": "s", "skip_lines_end": 2, "columns": {"date": 1, "amount": 2}}
    )
    assert not rejected(out)
    assert whys(out) == {2: FOOTER, 3: FOOTER}
    assert [ln.row for ln in lines(out)] == [1]


def test_a_skipped_title_row_with_an_amount_and_no_date_stays_a_header() -> None:
    """BofA's summary rows ("Beginning balance as of 03/01/2026,,3,732.95") carry a number but no date in the date
    column's format: they stay header rows."""
    out = read_csv(statements.BOFA_CHECKING_CSV, BALANCE_RULE)
    assert whys(out) | {} == {**dict.fromkeys(range(1, 8), HEADER), 8: NO_AMOUNT, 17: BLANK}


R3_DC = {
    "skip_lines_start": 1,
    "date_format": "%d/%m/%Y",
    "columns": {"date": 1, "payee": 2, "amount_debit": 3, "amount_credit": 4, "balance": 5},
}
R3_SINGLE = {
    "skip_lines_start": 1,
    "date_format": "%d/%m/%Y",
    "columns": {"date": 1, "payee": 2, "amount": 3, "balance": 4},
}


def _read_or_refused(text: str, data: dict[str, Any]) -> list[RowOutcome] | None:
    try:
        return read_csv(text, {"name": "x", **data})
    except UnreadableFile:
        return None


@pytest.mark.parametrize(
    ("text", "data", "truth"),
    [
        (  # debits from a recurring merchant with an unquoted comma: most rows shifted
            "Date,Description,Debit,Credit,Balance\n"
            "01/04/2026,ACME, INC,500.00,,1000.00\n02/04/2026,ACME, INC,200.00,,800.00\n",
            R3_DC,
            {2: Decimal("-500.00"), 3: Decimal("-200.00")},
        ),
        (  # every amount of 1,000 or more written with an unquoted thousands comma
            "Date,Description,Amount,Balance\n01/04/2026,RENT,-1,500.00,8,500.00\n"
            "02/04/2026,SALARY,5,000.00,13,500.00\n03/04/2026,CAFE,-4.50,13,495.50\n"
            "04/04/2026,EMI,-2,000.00,11,495.50\n",
            R3_SINGLE,
            {2: Decimal("-1500.00"), 3: Decimal("5000.00"), 4: Decimal("-4.50"), 5: Decimal("-2000.00")},
        ),
        (  # the amount column lands on text, the date column on the amount
            "Payee,Memo,Amount,Date\nACME, INC,ref,-500.00,01/04/2026\nACME, INC,ref,-200.00,02/04/2026\n",
            {
                "skip_lines_start": 1,
                "date_format": "%d/%m/%Y",
                "columns": {"payee": 1, "memo": 2, "amount": 3, "date": 4},
            },
            {2: Decimal("-500.00"), 3: Decimal("-200.00")},
        ),
    ],
)
def test_a_majority_of_shifted_rows_against_the_header_is_never_read(
    text: str, data: dict[str, Any], truth: dict[int, Decimal]
) -> None:
    """S0282 R3-01 (owner, 2026-12-10: "(a) Trust the header (Recommended)"): when most rows are shifted the same
    way, their values run past the header's titled columns, so they are listed or the file is refused; no true
    transaction is read with a wrong amount or set aside."""
    out = _read_or_refused(text, data)
    if out is None:
        return
    by_row = {o.row: o for o in out}
    for row, amount in truth.items():
        assert not isinstance(by_row[row], NotTransaction), by_row[row]
        line = by_row[row]
        if isinstance(line, Line):
            assert line.amount == amount


def test_rows_padded_past_the_title_row_are_listed_until_the_count_is_their_number_of_cells() -> None:
    """S0282 round 7 (owner, 2026-12-10: "Exact count (Recommended)"; it reverses round 3's padding): rows that end
    with two separators more than the title row are listed against the title row's 3, the message naming both counts;
    with the count set to the rows' 5 they read."""
    text = "Date,Payee,Amount\n01/03/2026,A,-1.00,,\n02/03/2026,B,-2.00,,\n"
    data = {
        "name": "p",
        "skip_lines_start": 1,
        "date_format": "%d/%m/%Y",
        "columns": {"date": 1, "payee": 2, "amount": 3},
    }
    asked, out = confirm_proposal(text, data)
    assert asked.proposal == 3
    assert not lines(out)
    assert [(r.row, r.column, r.why) for r in rejected(out).values()] == [(2, 4, ROW_WIDTH_WHY), (3, 4, ROW_WIDTH_WHY)]
    assert "The row has 5 cells; the rule says 3." in rejected(out)[2].message
    out = read_csv(text, {**data, "column_count": 5})
    assert [ln.amount for ln in lines(out)] == [Decimal("-1.00"), Decimal("-2.00")]


def test_rows_without_a_digit_do_not_vote_and_are_not_transactions() -> None:
    """S0282 RT3-F2: legends, disclaimers and "Page 1 of 1"-like notes with no digit set no count and are set aside;
    a note with a digit is a row like any other."""
    text = (
        "Date,Payee,Amount\n01/03/2026,A,-1.00\n02/03/2026,B,-2.00\nLegends: UPI - unified payments\n"
        "NEFT - national transfer\nIMPS - immediate\nThis is a computer generated statement\n"
    )
    out = read_csv(
        text,
        {
            "name": "l",
            "skip_lines_start": 1,
            "date_format": "%d/%m/%Y",
            "columns": {"date": 1, "payee": 2, "amount": 3},
        },
    )
    assert len(lines(out)) == 2
    assert not rejected(out)
    assert set(whys(out).values()) == {HEADER, NO_AMOUNT, BLANK}


def test_zero_debits_do_not_count_as_unsigned_debits() -> None:
    """@regression-guard (passes on 519b8537; it kills a mutant or holds what the round must keep): S0282 R3-04 (owner,
    "List it when signs are mixed"): a file whose debits all carry a minus reads normally; the 0.00 debit cells
    of its credit rows are no unsigned debits."""
    text = (
        "01/04/2026,CAFE,-5.00,,995.00\n02/04/2026,SAL,0.00,100.00,1095.00\n"
        "03/04/2026,SAL,0.00,100.00,1195.00\n04/04/2026,SHOP,-6.00,,1189.00\n"
    )
    out = read_csv(text, {"name": "z", **R3_DC, "skip_lines_start": 0})
    assert not rejected(out)


def test_rows_listed_for_their_width_do_not_vote_on_the_debits_signs() -> None:
    """S0282 R3-04 (`signs-all-widths`), round 4: debits of rows listed for their width do not vote on how the file
    writes them."""
    text = (
        "Date,Payee,Debit,Credit\n01/04/2026,A,5.00,\n02/04/2026,B,6.00,\n03/04/2026,C,7.00,\n"
        "04/04/2026,D, X,-8.00,9\n05/04/2026,E, Y,-9.00,9\n"
    )
    out = read_csv(
        text,
        {
            "name": "s",
            "skip_lines_start": 1,
            "date_format": "%d/%m/%Y",
            "columns": {"date": 1, "payee": 2, "amount_debit": 3, "amount_credit": 4},
        },
    )
    assert [ln.amount for ln in lines(out)] == [Decimal("-5.00"), Decimal("-6.00"), Decimal("-7.00")]
    assert {r.why for r in rejected(out).values()} == {ROW_WIDTH_WHY}


def test_a_late_closed_quote_in_a_cr_only_file_is_listed() -> None:
    """@regression-guard (passes on 519b8537; it kills a mutant or holds what the round must keep): S0282 R3-05: a CR-
    only file's swallowing cell holds a lone CR."""
    text = '01/04/2026,"ACME\r02/04/2026,SHOP",5.00,,995.00\r03/04/2026,CAFE,6.00,,989.00\r04/04/2026,X,1.00,,988.00\r'
    out = read_csv(text, {"name": "c", **R3_DC, "skip_lines_start": 0})
    assert isinstance(out[0], Rejected)
    assert out[0].why == CELL_HAS_LINE_BREAK.why


def test_a_statement_with_no_transactions_is_not_refused() -> None:
    """S0282 R3-06: only a preamble whose last line is a key-value pair; nothing to read is no wrong separator."""
    out = read_csv("Bank,X\nAccount,123\nPeriod,April 2026\n", {"name": "e", **R3_DC, "skip_lines_start": 3})
    assert not lines(out)
    assert not rejected(out)


def test_rows_opened_once_are_refused_never_read_as_empty() -> None:
    """S0282 R3-03: `open_rows` must give the rows each time; a one-shot iterator gives none the second time, and
    the reader raises instead of reading an empty file."""
    r = rule({"name": "x", "columns": {"date": 1, "amount": 2}})
    once = csv_rows([b"2026-03-02,-5.00\n2026-03-03,-6.00\n"], r)
    read = read_rows(lambda _start, _end: once, r)
    assert not isinstance(read, ColumnsNotConfirmed)
    with pytest.raises(ValueError, match="same rows each time"):
        list(read)


def test_a_skipped_preamble_with_a_multi_line_address_stays_a_header() -> None:
    """S0282 R3-02, RT3-F5, as S0290 counts lines: a quoted two-line address in the preamble is two header lines (the
    count one more than v0.3's, the cost the owner accepted), each set aside with its text; a quote in a header line
    that would have swallowed the first transaction ends with its line, and the transaction is listed on its own row
    (S0290 round 1: as the row after a header that ends inside a quote, owner, "Boundary check (Recommended)").
    Fails on the base (row 2 was the title row, and the swallowing row 1 was listed)."""
    rule_data = {"name": "a", "date_format": "%d/%m/%Y", "columns": {"date": 1, "payee": 2, "amount": 3}}
    text = '"Address :- FLAT 1\nSOME ROAD"\nDate,Payee,Amount\n01/03/2026,A,-1.00\n'
    out = read_csv(text, {**rule_data, "skip_lines_start": 3})
    assert [(o.row, o.why, o.raw_line) for o in out[:3] if isinstance(o, NotTransaction)] == [
        (1, HEADER, UntrustedText('"Address :- FLAT 1')),
        (2, HEADER, UntrustedText('SOME ROAD"')),
        (3, HEADER, UntrustedText("Date,Payee,Amount")),
    ]
    assert [(ln.row, ln.amount) for ln in lines(out)] == [(4, Decimal("-1.00"))]
    swallowed = 'Date,Payee,"Amount\n01/03/2026,A,-1.00"\n02/03/2026,B,-2.00\n'
    out = read_csv(swallowed, {**rule_data, "skip_lines_start": 1})  # the header ends inside its quote: listed
    assert [(r.row, r.column, r.why) for r in rejected(out).values()] == [(2, 1, HEADER_ENDS_IN_QUOTE.why)]
    assert [(ln.row, ln.amount) for ln in lines(out)] == [(3, Decimal("-2.00"))]


@pytest.mark.parametrize("placeholder", ["-", "NIL", "nil", "N.A.", "N/A", "n/a", "\N{EM DASH}"])
def test_a_placeholder_in_the_other_amount_column_is_empty(placeholder: str) -> None:
    """S0282 RT4-F1: banks write NIL, N.A., N/A or a dash in the empty one of Debit and Credit; it reads as empty."""
    (line,) = lines(read_csv(f'2026-03-02,P,"42.50","{placeholder}"\n', DC_RULE))
    assert line.amount == Decimal("-42.50")


@pytest.mark.parametrize(("debit", "credit", "column"), [("42.50", "SEATTLE", 4), ("AMAZON", "42.50", 3)])
def test_text_in_a_debit_or_credit_cell_lists_the_row(debit: str, credit: str, column: int) -> None:
    """S0282 RT4-F1: 'AMAZON, SEATTLE' unquoted pushes text into Debit or Credit; a non-placeholder text there lists
    the row instead of reading the other cell as the amount (a -500 debit read as +500)."""
    out = read_csv(f"2026-03-02,P,{debit},{credit}\n", DC_RULE)
    assert [(r.row, r.column, r.why) for r in rejected(out).values()] == [(1, column, "amount_not_a_number")]


def test_a_rule_without_a_column_count_reads_no_line_and_proposes_the_title_rows_width() -> None:
    """Round 4 (owner, "B: Rule states its columns (Recommended)"): the reader guesses nothing; a rule with no
    `column_count` gets the proposal to confirm, from the title row (the last skipped row with two or more filled
    cells reaching the rule's columns), with its titles."""
    read = read_rule({"name": "p", "skip_lines_start": 2, "columns": {"date": 1, "payee": 2, "amount": 3}})
    assert isinstance(read, RuleRead)
    text = b"Account,123\nDate,Payee,Amount,Balance,Remarks\n2026-03-02,A,-1.00,9.00,\n"
    out = read_rows(lambda start, end: csv_rows([text], read.rule, start, end), read.rule)
    assert isinstance(out, ColumnsNotConfirmed)
    assert (out.proposal, out.title_row) == (5, 2)
    assert [t.text for t in out.titles] == ["Date", "Payee", "Amount", "Balance", "Remarks"]


def test_without_a_title_row_the_proposal_is_the_most_common_width() -> None:
    read = read_rule({"name": "p", "skip_lines_start": 1, "columns": {"date": 1, "payee": 2, "amount": 3}})
    assert isinstance(read, RuleRead)
    text = b"Account:,X\n2026-03-02,A,-1.00,9\n2026-03-03,B,-2.00,8\n2026-03-04,C, D,-3.00,7\nNotes\n"
    out = read_rows(lambda start, end: csv_rows([text], read.rule, start, end), read.rule)
    assert out == ColumnsNotConfirmed(4, (), None)
    empty = read_rows(lambda start, end: csv_rows([b""], read.rule, start, end), read.rule)
    assert empty == ColumnsNotConfirmed(None, (), None)


@pytest.mark.parametrize(
    ("text", "skip", "count", "truth"),
    [
        (  # verifier R4 F1 A1: the rule skips a key-value preamble, not the titles (they are no amount)
            "Statement of account\nAccount Number,on file\nDate,Payee,Amount,Balance,Ref\n" + R4_DATA,
            2,
            5,
            R4_TRUTH,
        ),
        ("Account:,on file\nDate,Payee,Amount,Balance,Ref\n" + R4_DATA, 1, 5, R4_TRUTH),  # F1 A1b
        (  # F2 A4: notes with digits after the one transaction
            "Date,Payee,Amount,Balance,Ref\n01/03/2026,SHOP A,-42.50,3690.45,R1\n"
            "Page 1 of 1\nCustomer care 1800 123 456\n",
            1,
            5,
            [Decimal("-42.50")],
        ),
    ],
)
def test_files_the_vote_refused_read_once_the_rule_states_its_columns(
    text: str, skip: int, count: int, truth: list[Decimal]
) -> None:
    """S0282 round 3's false refusals (verifier F1, F2): with the column count stated, these files read."""
    data = {
        "name": "r",
        "date_format": "%d/%m/%Y",
        "skip_lines_start": skip,
        "column_count": count,
        "columns": {"date": 1, "payee": 2, "amount": 3, "balance": 4},
    }
    assert [ln.amount for ln in lines(read_csv(text, data))] == truth


def test_a_two_row_header_reads_once_the_rule_states_its_columns() -> None:
    """S0282 verifier R4 F1 A2: a merged 'Amount' title over Debit and Credit, two header rows skipped."""
    text = (
        "Date,Narration,Amount,,Balance\n,,Debit,Credit,\n"
        '01/03/2026,SHOP A,42.50,,"3,690.45"\n02/03/2026,PAYROLL,,"2,400.00","6,090.45"\n'
    )
    data = {
        "name": "h",
        "date_format": "%d/%m/%Y",
        "skip_lines_start": 2,
        "column_count": 5,
        "columns": {"date": 1, "payee": 2, "amount_debit": 3, "amount_credit": 4, "balance": 5},
    }
    assert [ln.amount for ln in lines(read_csv(text, data))] == [Decimal("-42.50"), Decimal("2400.00")]


def test_the_title_row_is_a_row_of_two_or_more_titles_not_a_one_cell_note() -> None:
    """Round 4: a one-cell note after the title row reaches the columns but is no title row."""
    read = read_rule({"name": "p", "skip_lines_start": 2, "columns": {"date": 1, "payee": 2, "amount": 3}})
    assert isinstance(read, RuleRead)
    text = b"Date,Payee,Amount,Bal\n,,,Page 1\n2026-03-02,A,-1.00,9\n"
    out = read_rows(lambda start, end: csv_rows([text], read.rule, start, end), read.rule)
    assert isinstance(out, ColumnsNotConfirmed)
    assert (out.proposal, out.title_row, [t.text for t in out.titles]) == (4, 1, ["Date", "Payee", "Amount", "Bal"])


def test_rows_without_a_digit_do_not_set_the_proposal() -> None:
    read = read_rule({"name": "p", "columns": {"date": 1, "payee": 2, "amount": 3}})
    assert isinstance(read, RuleRead)
    text = b"2026-03-02,A,-1.00,9\n2026-03-03,B,-2.00,8\nNotes\nLegends\nDisclaimer\n"
    out = read_rows(lambda start, end: csv_rows([text], read.rule, start, end), read.rule)
    assert out == ColumnsNotConfirmed(4, (), None)


def test_wide_rows_with_minus_debits_do_not_make_the_debits_mixed() -> None:
    """Round 4: rows listed for a value beyond the column count do not vote on how the file writes its debits, even
    when they outnumber the rows that read."""
    text = (
        "01/04/2026,A,5.00,\n02/04/2026,B,6.00,\n03/04/2026,C,-7.00,,X\n04/04/2026,D,-8.00,,X\n05/04/2026,E,-9.00,,X\n"
    )
    data = {
        "name": "w",
        "date_format": "%d/%m/%Y",
        "columns": {"date": 1, "payee": 2, "amount_debit": 3, "amount_credit": 4},
    }
    out = read_csv(text, data)
    assert [ln.amount for ln in lines(out)] == [Decimal("-5.00"), Decimal("-6.00")]
    assert {r.why for r in rejected(out).values()} == {ROW_WIDTH_WHY}


# Round 5 (owner, 2026-12-10: "Yes, B as chosen; no heuristic (Recommended)"): the proposal is the title row's width,
# never widened; a row with fewer cells than `column_count` is listed; a Dr or Cr in an unmapped column lists the row.


def propose(text: str, data: dict[str, Any]) -> ColumnsNotConfirmed:
    read = read_rule({"name": "p", **data})
    assert isinstance(read, RuleRead), read
    out = read_rows(lambda start, end: csv_rows([text.encode()], read.rule, start, end), read.rule)
    assert isinstance(out, ColumnsNotConfirmed), out
    return out


def confirm_proposal(text: str, data: dict[str, Any]) -> tuple[ColumnsNotConfirmed, list[RowOutcome]]:
    """What the user gets after pressing Yes on Flow 1 step 2b's question."""
    asked = propose(text, data)
    read = read_rule({"name": "p", **data})
    assert isinstance(read, RuleRead)
    out = read_rows(
        lambda start, end: csv_rows([text.encode()], read.rule, start, end),
        dataclasses.replace(read.rule, column_count=asked.proposal),
    )
    assert not isinstance(out, ColumnsNotConfirmed)
    return asked, list(out)


SINGLE3 = {"skip_lines_start": 1, "columns": {"date": 1, "payee": 2, "amount": 3}}


def test_confirming_the_proposal_never_reads_a_thousands_split_amount() -> None:
    """S0282 V5-F1 (High): two amounts written `1,250.00` unquoted split; the title row says 3 columns. Round 4
    widened the proposal to 4 and Yes read -1 and +5."""
    text = "Date,Narration,Amount\n2026-03-01,Rent,-1,250.00\n2026-03-02,Salary,5,000.00\n2026-03-03,Tea,-40.00\n"
    asked, out = confirm_proposal(text, SINGLE3)
    assert asked.proposal == 3
    assert [ln.statement_amount for ln in lines(out)] == [Decimal("-40.00")]
    assert [(r.row, r.why) for r in rejected(out).values()] == [(2, ROW_WIDTH_WHY), (3, ROW_WIDTH_WHY)]


def test_a_tie_does_not_widen_the_proposal() -> None:
    """S0282 V5-F1: one shifted row of two."""
    text = "Date,Narration,Amount\n2026-03-01,Rent,-1,250.00\n2026-03-03,Tea,-40.00\n"
    asked, out = confirm_proposal(text, SINGLE3)
    assert asked.proposal == 3
    assert [ln.statement_amount for ln in lines(out)] == [Decimal("-40.00")]


def test_most_rows_shifted_alike_do_not_widen_the_proposal() -> None:
    """S0282 RT5-F1: 'ACME, 123' unquoted on most rows; the proposal stays the title row's 5, so confirming it lists
    them instead of reading a +500 credit as a -123 debit, on this file and on the bank's later files."""
    cols = {"date": 1, "payee": 2, "amount_debit": 3, "amount_credit": 4, "balance": 5}
    data = {"skip_lines_start": 1, "date_format": "%d/%m/%Y", "columns": cols}
    text = (
        "Date,Payee,Debit,Credit,Balance\n01/03/2026,ACME, 123,,500.00,1500.00\n"
        "02/03/2026,SHOP, 77,,100.00,1600.00\n03/03/2026,CAFE,5.00,,1595.00\n"
    )
    asked, out = confirm_proposal(text, data)
    assert asked.proposal == 5
    assert [ln.statement_amount for ln in lines(out)] == [Decimal("-5.00")]
    assert {r.row for r in rejected(out).values()} == {2, 3}


def test_an_untitled_marker_column_is_not_proposed_so_its_rows_are_listed() -> None:
    """S0282 V5-F2 (High), the red team's Kotak-like file: rows carry Dr or Cr past the titles. The proposal is the
    title row's 3, so the marker is a value beyond the count and every row is listed; `1.00,Dr` is never +1.00."""
    text = "Date,Payee,Amount\n2026-03-02,A,1.00,Dr\n2026-03-03,B,2.00,Cr\n"
    asked, out = confirm_proposal(text, SINGLE3)
    assert (asked.proposal, [t.text for t in asked.titles]) == (3, ["Date", "Payee", "Amount"])
    assert not lines(out)
    assert {r.why for r in rejected(out).values()} == {ROW_WIDTH_WHY}


@pytest.mark.parametrize("marker", ["Dr", "Cr", "DR", "cr", "Dr.", "CR.", " dr "])
def test_without_a_dr_cr_column_a_dr_or_cr_in_an_unmapped_column_is_just_an_unmapped_cell(marker: str) -> None:
    """Owner, 2026-12-10 ("Rule states it (Recommended)": "Why is it even trying to guess anything based on
    spellings?"): round 5's Dr/Cr spelling check is gone. The rule states the layout: a column it does not map is not
    read, and its single amount column is read with its signs as written, as `date_format` is taken as given
    (A-import IR12 c). A file whose sign is in a column of its own is read with `columns.dr_cr` (BL-0502)."""
    out = read_csv(f"2026-03-02,A,1.00,{marker}\n", {"name": "k", "column_count": 4, "columns": SINGLE3["columns"]})
    assert [ln.statement_amount for ln in lines(out)] == [Decimal("1.00")]
    assert not rejected(out)


def test_a_dr_or_cr_in_a_mapped_column_is_its_text() -> None:
    """@regression-guard (passes on f997ebb6; it holds what the round must keep): A payee, narration or memo that is
    just 'DR' is that field's text, not a sign marker."""
    data = {"name": "k", "columns": {"date": 1, "payee": 2, "amount": 3, "memo": 4}}
    (line,) = lines(read_csv("2026-03-02,Dr,-1.00,CR\n", data))
    assert (line.payee.text, line.memo.text) == ("Dr", "CR")


KOTAK_LIKE = (
    "Account Statement,,,,,,,\nSl. No.,Transaction Date,Value Date,Description,Chq / Ref number,Amount,Dr / Cr,"
    "Balance,Dr / Cr\n1,01-03-2026,01-03-2026,UPI/CAFE,123,5.00,DR,995.00,CR\n"
    "2,02-03-2026,02-03-2026,NEFT SALARY,456,1500.00,CR,2495.00,CR\n"
)


def test_a_dr_cr_column_stated_in_the_rule_reads_the_kotak_like_export() -> None:
    """BL-0502 (owner, 2026-12-10: "Rule states it (Recommended)"): the export with a Dr/Cr column after its amount
    reads once the rule names that column and its debit and credit texts; the count is the title row's 9."""
    data = {
        "skip_lines_start": 2,
        "date_format": "%d-%m-%Y",
        "columns": {"date": 2, "narration": 4, "amount": 6, "dr_cr": 7, "balance": 8},
        "dr_cr_values": {"debit": "DR", "credit": "CR"},
    }
    asked, out = confirm_proposal(KOTAK_LIKE, data)
    assert asked.proposal == 9
    assert [(ln.row, ln.amount, ln.balance) for ln in lines(out)] == [
        (3, Decimal("-5.00"), Decimal("995.00")),
        (4, Decimal("1500.00"), Decimal("2495.00")),
    ]
    assert not rejected(out)


def test_the_title_row_holds_letters_never_an_asterisk_row() -> None:
    """S0282 RT5-F7: HDFC's delimited export puts a row of asterisks under its titles; it reaches the columns but is
    no title row."""
    text = (
        "Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.,Closing Balance\n"
        "********,********,********,********,********,********,********\n"
        "01/03/26,UPI-CAFE,0000123,01/03/26,5.00,,995.00\n"
    )
    cols = {"date": 1, "narration": 2, "amount_debit": 5, "amount_credit": 6, "balance": 7}
    asked = propose(text, {"skip_lines_start": 2, "date_format": "%d/%m/%y", "columns": cols})
    assert (asked.proposal, asked.title_row) == (7, 1)
    assert asked.titles[0].text == "Date"


def test_a_two_cell_key_value_row_is_no_title_row() -> None:
    """@regression-guard (passes on f997ebb6; it holds what the round must keep): A preamble's `Account Number,on file`
    holds two cells with letters but does not reach the rule's columns."""
    text = "Account Number,on file\n2026-03-02,A,-1.00,9.00,R1\n2026-03-03,B,-2.00,8.00,R2\n"
    asked = propose(text, {"skip_lines_start": 1, "columns": {"date": 1, "payee": 2, "amount": 3, "balance": 4}})
    assert asked == ColumnsNotConfirmed(5, (), None)


def test_without_a_title_row_the_proposal_is_the_rows_most_common_number_of_cells() -> None:
    """S0282 round 7 (owner, 2026-12-10: "Exact count (Recommended)"; it reverses round 6's last filled cell): every
    row must have exactly the count, so the proposal is the number of cells most rows holding a digit have: a Chase
    card export's empty last Memo is a cell, and it proposes 7; a row whose memo is filled reads too."""
    text = (
        "03/01/2026,03/02/2026,CAFE,Food,Sale,-5.00,\n03/02/2026,03/03/2026,UBER,Travel,Sale,-20.00,\n"
        "03/03/2026,03/04/2026,BOOKS,Shopping,Sale,-9.00,gift\n"
    )
    data = {"date_format": "%m/%d/%Y", "columns": {"date": 1, "payee": 3, "amount": 6}}
    asked, out = confirm_proposal(text, data)
    assert asked == ColumnsNotConfirmed(7, (), None)
    assert [ln.statement_amount for ln in lines(out)] == [Decimal("-5.00"), Decimal("-20.00"), Decimal("-9.00")]


def test_a_headerless_padded_export_never_reads_a_shifted_payee_fragment() -> None:
    """S0282 V6-F1 (High), the verifier's proposed test: a headerless export padded with empty cells; one payee holds
    an unquoted comma and a number. Round 5's count of 6 with padding allowed read row 3 as +42 (the truth is -20.00).
    Under the exact count (S0282 round 7) the proposal is the rows' 6 cells again, and row 3's 7 cells list it."""
    text = "2026-03-01,CAFE,-5.00,,,\n2026-03-02,BAKERY,-7.00,,,\n2026-03-03,SHOP, 42,-20.00,,,\n"
    asked, out = confirm_proposal(text, {"columns": {"date": 1, "payee": 2, "amount": 3}})
    assert asked.proposal == 6
    assert [ln.statement_amount for ln in lines(out)] == [Decimal("-5.00"), Decimal("-7.00")]
    assert [(r.row, r.why) for r in rejected(out).values()] == [(3, ROW_WIDTH_WHY)]


def test_the_title_rows_proposal_is_its_number_of_cells_empty_trailing_ones_included() -> None:
    """S0282 round 7 (owner, 2026-12-10: "Exact count (Recommended)": "a trailing comma counts as a cell"; it reverses
    round 6's V6-F2 test, which held the title row's last filled cell): an export that ends the title row and every
    row with the same separators proposes their number of cells, so its clean rows read and a shifted row is listed
    for its one cell more."""
    text = "Date,Payee,Amount,,,\n2026-03-01,CAFE,-5.00,,,\n2026-03-03,SHOP, 42,-20.00,,,\n"
    asked, out = confirm_proposal(text, SINGLE3)
    assert (asked.proposal, [t.text for t in asked.titles]) == (6, ["Date", "Payee", "Amount", "", "", ""])
    assert [ln.statement_amount for ln in lines(out)] == [Decimal("-5.00")]
    assert [(r.row, r.why) for r in rejected(out).values()] == [(3, ROW_WIDTH_WHY)]


def test_without_a_title_row_the_proposal_is_never_below_the_rules_columns() -> None:
    """S0282 V5-F3, RT5-F3: rows narrower than the rule's rightmost mapped column (a ragged export) never propose a
    count the rule could not hold."""
    text = "2026-03-02,A,-1.00\n2026-03-03,B,-2.00\n2026-03-04,C,-3.00,R1,9.00\n"
    asked = propose(text, {"columns": {"date": 1, "payee": 2, "amount": 3, "balance": 5}})
    assert asked == ColumnsNotConfirmed(5, (), None)


def test_without_a_title_row_a_tie_proposes_the_smaller_count() -> None:
    """A tie between two counts proposes the smaller: rows wider than the count are listed, while a count too large
    would read a shifted row's cells as its columns."""
    text = "2026-03-02,A,-1.00,R1\n2026-03-03,B, C,-2.00,R2\n"
    assert propose(text, {"columns": {"date": 1, "payee": 2, "amount": 3}}) == ColumnsNotConfirmed(4, (), None)
    text = "2026-03-03,B, C,-2.00,R2\n2026-03-02,A,-1.00,R1\n"
    assert propose(text, {"columns": {"date": 1, "payee": 2, "amount": 3}}) == ColumnsNotConfirmed(4, (), None)


@pytest.mark.parametrize(
    ("text", "cols", "count"),
    [
        (  # RT5 S1: the Balance column unmapped; row 2 lost its Payee cell, so its balance would read as the amount
            "01/03/2026,CAFE,-5.00,995.00\n02/03/2026,-20.00,975.00\n",
            {"date": 1, "payee": 2, "amount": 3},
            4,
        ),
        (  # RT5 S2: Ref unmapped; a credit row lost its empty Debit cell, so its credit would read as a debit
            "01/03/2026,CAFE,5.00,,R1\n02/03/2026,SALARY,1000.00,\n",
            {"date": 1, "payee": 2, "amount_debit": 3, "amount_credit": 4},
            5,
        ),
        (  # V5-F3: a row that lost its payee cell; Ref 12345 would read as a credit
            "01/03/2026,Shop,500.00,,REF1\n02/03/2026,500.00,,12345\n",
            {"date": 1, "payee": 2, "amount_debit": 3, "amount_credit": 4},
            5,
        ),
    ],
)
def test_a_row_with_fewer_cells_than_the_column_count_is_listed(text: str, cols: dict[str, int], count: int) -> None:
    """Owner, round 4 ("so malformed rows are detected") and round 5 ("Yes, B as chosen"): a row with fewer cells
    than `column_count` lost a separator or was cut short; it is listed, the message naming its cells and the rule's
    count only (owner, round 8: "Drop the hint")."""
    out = read_csv(text, {"name": "s", "date_format": "%d/%m/%Y", "column_count": count, "columns": cols})
    assert [ln.row for ln in lines(out)] == [1]
    ((row, why, message),) = [(r.row, r.why, r.message) for r in rejected(out).values()]
    assert (row, why) == (2, ROW_WIDTH_WHY)
    cells = text.splitlines()[1].count(",") + 1
    assert message == f"The row has {cells} cells; the rule says {count}."


def test_a_short_row_is_listed_before_it_could_be_a_balance_only_row() -> None:
    """S0282 RT5-F4: the width check comes before the no-amount step, so a short dated row whose amount cells are
    empty and whose balance reads is listed, never set aside as an opening or closing balance."""
    cols = {"date": 1, "payee": 2, "amount_debit": 3, "amount_credit": 4, "balance": 5}
    out = read_csv(
        "01/03/2026,OPENING,,,1000.00\n", {"name": "s", "date_format": "%d/%m/%Y", "column_count": 6, "columns": cols}
    )
    assert [(r.row, r.why) for r in rejected(out).values()] == [(1, ROW_WIDTH_WHY)]


def test_empty_cells_beyond_the_count_list_the_row() -> None:
    """S0282 RT7-F1 (owner, 2026-12-10: "Exact count (Recommended)"; it reverses rounds 4 and 5's padding): empty
    cells beyond `column_count` are cells; the row is listed at the first one, never read."""
    out = read_csv(
        "2026-03-02,A,-1.00,,,\n2026-03-03,B,-2.00,R\n", {"name": "s", "column_count": 4, "columns": SINGLE3["columns"]}
    )
    assert [ln.statement_amount for ln in lines(out)] == [Decimal("-2.00")]
    assert [(r.row, r.column, r.why) for r in rejected(out).values()] == [(1, 5, ROW_WIDTH_WHY)]
    assert rejected(out)[1].message.startswith("The row has 6 cells; the rule says 4.")


def test_a_ragged_export_lists_its_short_rows() -> None:
    """IR12 (e): an export that drops trailing empty cells lists those rows in the body; the message names the row's
    cells and the rule's count (owner, round 8: "Drop the hint")."""
    data = {"name": "s", "column_count": 5, "columns": {"date": 1, "payee": 2, "amount_debit": 3, "amount_credit": 4}}
    out = read_csv("2026-03-02,A,5.00,,R1\n2026-03-03,B,,7.00\n", data)
    assert [ln.row for ln in lines(out)] == [1]
    assert [(r.row, r.column, r.why) for r in rejected(out).values()] == [(2, 5, ROW_WIDTH_WHY)]
    assert rejected(out)[2].message == "The row has 4 cells; the rule says 5."


def test_short_rows_do_not_vote_on_the_debits_signs() -> None:
    """Rows listed for having fewer cells than the count do not decide how the file writes its debits."""
    data = {"name": "s", "column_count": 5, "columns": {"date": 1, "payee": 2, "amount_debit": 3, "amount_credit": 4}}
    text = "2026-03-02,A,5.00,,R\n2026-03-03,B,6.00,,R\n2026-03-04,C,-7.00,\n2026-03-05,D,-8.00,\n2026-03-06,E,-9.00,\n"
    out = read_csv(text, data)
    assert [ln.amount for ln in lines(out)] == [Decimal("-5.00"), Decimal("-6.00")]
    assert {r.why for r in rejected(out).values()} == {ROW_WIDTH_WHY}


# Round 6 (owner, 2026-12-10: "Rule states it (Recommended)" and "All in round 6 (Recommended)"): a rule may name a
# debit/credit indicator column and its texts (BL-0502); nothing is guessed from spellings; a dated row with money in
# the skipped header or footer area is listed when a data row would be.

TYPE5 = {"date": 1, "payee": 2, "amount": 3, "dr_cr": 4, "balance": 5}


def type_rule(debit: object, credit: object, **more: Any) -> dict[str, Any]:
    return {
        "name": "t",
        "date_format": "%d/%m/%Y",
        "columns": TYPE5,
        "dr_cr_values": {"debit": debit, "credit": credit},
        **more,
    }


@pytest.mark.parametrize(
    ("debit", "credit"),
    [
        ("Debit", "Credit"),
        ("D", "C"),
        ("DR", "CR"),
        ("Dr.", "Cr."),
        ("DB", "CR"),
        ("S", "H"),  # Soll/Haben
        ("WITHDRAWAL", "DEPOSIT"),
        ("W", "D"),  # one bank's D is another's credit: only the rule says which
        ("-", "+"),
        (["Debit", "DR"], ["Credit", "CR"]),
    ],
)
def test_an_indicator_column_stated_in_the_rule_signs_each_unsigned_amount(
    debit: str | list[str], credit: str | list[str]
) -> None:
    """BL-0502, S0282 RT6-F1 (High; the red team's L8 layout): the rule names the column and the texts that mean
    debit and credit; a debit is money out, a credit money in. Before, every debit read as money in."""
    first = (debit if isinstance(debit, str) else debit[0]).lower()  # case is ignored
    last = credit if isinstance(credit, str) else credit[-1]
    text = f"01/02/2026,GROCER,100.00, {first} ,900.00\n02/02/2026,PAYROLL,500.00,{last},1400.00\n"
    out = read_csv(text, type_rule(debit, credit))
    assert [(ln.amount, ln.statement_amount) for ln in lines(out)] == [
        (Decimal("-100.00"), Decimal("-100.00")),
        (Decimal("500.00"), Decimal("500.00")),
    ]
    assert not rejected(out)


@pytest.mark.parametrize("cell", ["", "Debit ", "Dr", "C", "REV", "N/A", "-"])
def test_an_indicator_value_the_rule_does_not_name_lists_the_row(cell: str) -> None:
    """BL-0502: any other value in the indicator column, an empty one included, lists the row at that column; no
    spelling is built in, so `Dr` under a rule that says `D` is not a debit."""
    out = read_csv(f'01/02/2026,GROCER,100.00,"{cell}",900.00\n', type_rule("D", ["Credit", "+"]))
    assert not lines(out)
    assert [(r.row, r.column, r.why) for r in rejected(out).values()] == [(1, 4, DR_CR_UNKNOWN.why)]


@pytest.mark.parametrize(
    ("amount", "side"),
    [
        ("+100.00", "D"),  # a plus on a debit contradicts it
        ("100.00 Cr", "D"),
        ("-100.00", "C"),  # a minus on a credit: listed, never read as money in or out
        ("(100.00)", "C"),
        ("100.00 Dr", "C"),
    ],
)
def test_an_amount_whose_sign_contradicts_its_indicator_lists_the_row(amount: str, side: str) -> None:
    """BL-0502: as in a debit or credit column (S0282 RT-F5), a sign written on the amount that contradicts the side
    the indicator states lists the row at the amount's column."""
    out = read_csv(f'01/02/2026,P,"{amount}",{side},900.00\n', type_rule("D", "C"))
    assert not lines(out)
    assert [(r.column, r.why) for r in rejected(out).values()] == [(3, SIGN_CONTRADICTS_DR_CR.why)]


@pytest.mark.parametrize(
    ("amount", "side", "result"),
    [
        ("-100.00", "D", Decimal("-100.00")),  # a minus on a debit agrees
        ("(100.00)", "D", Decimal("-100.00")),
        ("100.00 Dr", "D", Decimal("-100.00")),
        ("+100.00", "C", Decimal("100.00")),
        ("100.00 Cr", "C", Decimal("100.00")),
        ("-0.00", "C", Decimal("0.00")),  # a zero has no sign to contradict its side
        ("+0.00", "D", Decimal("0.00")),
        ("12,50", "D", AMOUNT_SEPARATORS.why),  # an amount the rule cannot read is listed at its column
    ],
)
def test_an_amount_whose_sign_agrees_with_its_indicator_reads(amount: str, side: str, result: object) -> None:
    """@regression-guard (passes on 34fa431b, where these amounts read as written; it holds what the round must keep
    and kills the contradiction check's loosening the other way): a sign that agrees with the indicator's side reads,
    and a zero has no sign to contradict it."""
    out = read_csv(f'01/02/2026,P,"{amount}",{side},900.00\n', type_rule("D", "C"))
    if isinstance(result, Decimal):
        assert [ln.statement_amount for ln in lines(out)] == [result]
    else:
        assert not lines(out)
        assert [(r.column, r.why) for r in rejected(out).values()] == [(3, result)]


@pytest.mark.parametrize(
    ("debits", "listed"),
    [
        (["500.00", "20.00", "-42.50"], {3}),  # the minus is the fewer kind: a likely reversal
        (["-500.00", "-20.00", "42.50"], {3}),
        (["500.00", "-42.50"], {1, 2}),  # as many of each: both listed
        (["500.00 Dr", "20.00", "30.00"], {1}),  # Dr counts as a minus
    ],
)
def test_debits_by_the_indicator_mix_their_signs_as_debit_columns_do(debits: list[str], listed: set[int]) -> None:
    """BL-0502 and the owner's "List it when signs are mixed (Recommended)": the rows the indicator calls debits are
    surveyed as a debit column's amounts are; credits (here a signed `+`) do not vote."""
    text = "".join(f'0{n}/02/2026,P{n},"{d}",D,\n' for n, d in enumerate(debits, 1)) + "09/02/2026,C,+7.00,C,\n"
    out = read_csv(text, type_rule("D", "C"))
    assert {r.row for r in rejected(out).values() if r.why == DEBIT_SIGN_MIXED.why} == listed
    assert lines(out)[-1].amount == Decimal("7.00")


def test_rows_whose_indicator_is_unknown_do_not_vote_on_the_debits_signs() -> None:
    """Rows listed for their indicator are not debits: two minus amounts with an unknown indicator do not make the
    two unsigned debits the fewer kind."""
    text = (
        "01/02/2026,A,5.00,D,\n02/02/2026,B,6.00,D,\n"
        "03/02/2026,C,-7.00,X,\n04/02/2026,D,-8.00,X,\n05/02/2026,E,-9.00,X,\n"
    )
    out = read_csv(text, type_rule("D", "C"))
    assert [ln.amount for ln in lines(out)] == [Decimal("-5.00"), Decimal("-6.00")]
    assert {r.why for r in rejected(out).values()} == {DR_CR_UNKNOWN.why}


def test_an_indicator_rule_under_a_flip_keeps_balance_only_rows() -> None:
    """The indicator names the row's side, money out for a debit, under `sign: flip` too (owner, 2026-12-13: "(b) for
    F1"; in the file's own sign a flipped file counts it the other way), and a dated row with no amount and a balance
    (an opening balance line) stays a balance-only row, its indicator unread."""
    text = "01/02/2026,OPENING,,,1000.00\n02/02/2026,SHOP,40.00,D,960.00\n"
    out = read_csv(text, type_rule("D", "C", sign="flip"))
    assert [(ln.amount, ln.statement_amount) for ln in lines(out)] == [(Decimal("-40.00"), Decimal("40.00"))]
    assert out[0] == NotTransaction(1, NO_AMOUNT, Decimal("1000.00"))


def test_a_dr_cr_column_mapped_as_memo_is_read_as_its_text() -> None:
    """@regression-guard (passes on 34fa431b; it holds what the round must keep): S0282 RT6-F1's memo case, as the
    owner chose: a column the rule maps as memo is the memo; the amounts read as
    written (A-import IR12 c names what shows it: the preview's amounts are all positive, and a mapped Balance column
    breaks the statement check on every debit)."""
    text = "01/02/2026,GROCER,100.00,DR\n02/02/2026,PAYROLL,500.00,CR\n"
    out = read_csv(
        text, {"name": "m", "date_format": "%d/%m/%Y", "columns": {"date": 1, "payee": 2, "amount": 3, "memo": 4}}
    )
    assert [(ln.statement_amount, ln.memo.text) for ln in lines(out)] == [
        (Decimal("100.00"), "DR"),
        (Decimal("500.00"), "CR"),
    ]


SKIP4 = {"date": 1, "payee": 2, "amount": 3, "balance": 4}


@pytest.mark.parametrize(
    ("data", "text", "skip_start", "skip_end", "row"),
    [
        (  # RT6-F2 F2a: the bank's footer one line shorter than the rule's skip_lines_end, over a shifted row
            {"column_count": 4, "columns": SKIP4},
            "Date,Description,Amount,Balance\n01/02/2026,CAFE,-100.00,900.00\n"
            "02/02/2026,HOTEL, PARIS,-450.00,450.00\nGenerated on 03/02/2026\n",
            1,
            3,
            3,
        ),
        (  # RT6-F2 F2b: an export without its title row, the rule skipping one, the first row shifted
            {"column_count": 4, "columns": SKIP4},
            "02/02/2026,HOTEL, PARIS,-450.00,450.00\n03/02/2026,CAFE,-100.00,350.00\n",
            1,
            0,
            1,
        ),
        (  # a separator lost in a skipped row: fewer cells than the count
            {"column_count": 4, "columns": SKIP4},
            "Date,Description,Amount,Balance\n02/02/2026,HOTEL PARIS-450.00,450.00\n03/02/2026,CAFE,-100.00,350.00\n",
            2,
            0,
            2,
        ),
        (  # RT6-F2 (fuzz2 'start'): a shift into the empty last Ref column keeps the width
            {"column_count": 5, "columns": SKIP4},
            "Date,Description,Amount,Balance,Ref\n01/02/2026,SHOP, SEATTLE,-50.00,850.00\n"
            "02/02/2026,CAFE,-1.00,849.00,\n",
            2,
            0,
            2,
        ),
        (  # R7V-F1: a lost separator moved the money left of the amount column
            {"column_count": 4, "columns": {"date": 1, "payee": 2, "narration": 3, "amount": 4}},
            "01/03/2026,CAFE,Lunch,-5.00\n30/03/2026,SHOP Groceries,-50.00\n",
            0,
            2,
            2,
        ),
        (  # R7V-F1 with an indicator column
            {
                "column_count": 5,
                "columns": {"date": 1, "payee": 2, "narration": 3, "amount": 4, "dr_cr": 5},
                "dr_cr_values": {"debit": "Dr", "credit": "Cr"},
            },
            "01/03/2026,CAFE,Lunch,5.00,Dr\n30/03/2026,SALARY ACME,1000.00,Cr\n",
            0,
            2,
            2,
        ),
        (  # R7V-F3: a ragged row two cells short
            {"column_count": 5, "columns": {"date": 1, "payee": 2, "amount_debit": 3, "amount_credit": 4, "memo": 5}},
            "01/03/2026,CAFE,5.00,,ref1\n30/03/2026,SHOP,50.00\n",
            0,
            2,
            2,
        ),
        (  # RT8-F1: the separator after the date lost, the date in column 2
            {
                "column_count": 6,
                "columns": {"date": 2, "payee": 3, "amount_debit": 4, "amount_credit": 5, "balance": 6},
            },
            "Sl No,Date,Description,Debit,Credit,Balance\n1,01/02/2026,CAFE,4.50,,995.50\n"
            "2,03/02/2026SHOP,50.00,,945.50\nEnd of statement\n",
            1,
            3,
            3,
        ),
    ],
)
def test_a_damaged_row_in_a_miscounted_header_or_footer_is_set_aside(
    data: dict[str, Any], text: str, skip_start: int, skip_end: int, row: int
) -> None:
    """Owner, round 8 ("Stop guessing (Recommended)"; it supersedes round 6's "All in round 6" skipped-row rule and
    round 7's narrowing): a skipped row is listed only when it reads completely as a transaction under the rule. A
    transaction row that is damaged (shifted, a separator lost, cut short) and also falls inside a header or footer
    the rule miscounts is two faults at once: it is set aside, a stated limit (A-import IR12 p); the review shows the
    set-aside rows, so a wrong skip count is visible there. Round 9 ("Data-row shape (Recommended)") keeps every case:
    none has the data row's shape (each has another number of cells). @regression-guard for the R7V-F1, R7V-F3 and
    RT8-F1 cases
    (set aside on 4cc97b9b too; they hold the stated limit); the round-6 cases fail on 4cc97b9b, which listed them."""
    out = read_csv(
        text,
        {"name": "s", "date_format": "%d/%m/%Y", "skip_lines_start": skip_start, "skip_lines_end": skip_end, **data},
    )
    assert row not in rejected(out)
    assert whys(out)[row] == (HEADER if row <= skip_start else FOOTER)


@pytest.mark.parametrize(
    "skipped",
    [
        "Date,Description,Amount,Balance",  # the title row
        "Generated on 03/02/2026 at 10:22",  # no date in the date column
        "03/02/2026,Generated by the bank",  # a date and no other digit: no money
        "03/02/2026",
        "Opening Balance,01/02/2026,,1000.00",  # the date is not in the date column
        "28/02/2026,Closing balance,,1000.00",  # a dated balance-only row: no amount, its balance kept
        "Page 1 of 2,,,",
    ],
)
def test_skipped_rows_without_money_in_a_dated_row_stay_set_aside(skipped: str) -> None:
    """@regression-guard (passes on 34fa431b; it holds what the round must keep): controls for S0282 RT6-F2:
    titles, notes, a 'Generated' line and a balance-only line in the skipped area stay `header` and `footer`, whatever
    their width."""
    text = f"{skipped}\n01/02/2026,CAFE,-100.00,900.00\n{skipped}\n"
    data = {
        "name": "s",
        "date_format": "%d/%m/%Y",
        "skip_lines_start": 1,
        "skip_lines_end": 2,
        "column_count": 4,
        "columns": SKIP4,
    }
    out = read_csv(text, data)
    assert not rejected(out)
    assert whys(out) == {1: HEADER, 3: FOOTER, 4: FOOTER}
    assert [ln.row for ln in lines(out)] == [2]


# Round 7 (owner, 2026-12-10: "Exact count (Recommended)"): `column_count` is every row's exact number of cells, a
# trailing separator's empty cell included; a data row with any other number is listed. Round 8 (owner, 2026-12-10:
# "Stop guessing (Recommended)"): a skipped row is listed only when it reads completely as a line under the rule; the
# round-7 controls below (dated preamble and footer lines that are no line) stay set aside.

RT7_RULE = {
    "name": "t",
    "date_format": "%d/%m/%Y",
    "skip_lines_start": 1,
    "columns": {"date": 2, "payee": 3, "amount_debit": 4, "amount_credit": 5},
}
RT7_FILE = (  # the red team's repro_f1: every row ends with a separator; rows 3 and 4 each lost one
    "Sl No,Date,Description,Debit,Credit\n"
    "1,02/03/2026,CAFE,100.00,,\n"
    "2,03/03/2026SHOP,50.00,,\n"  # the separator after the date lost
    "3,04/03/2026,SALARY,1000.00,\n"  # the one between Description and the empty Debit lost (was SALARY,,1000.00,)
    "4,05/03/2026,BAR,5.00,,\n"
)


def test_a_padded_export_that_lost_a_separator_is_never_read_shifted() -> None:
    """S0282 RT7-F1 (High): with padding allowed, the title row's count of 5 read the clean rows and row 4, whose lost
    separator moved its 1,000.00 credit into the Debit column, as a debit: nothing was listed. Under the exact count
    the title row's 5 lists every clean row, each naming its 6 cells and the rule's 5 (owner, round 8: "Drop the
    hint"); with the rows' 6, the two damaged rows are listed and the others read."""
    out = read_csv(RT7_FILE, {**RT7_RULE, "column_count": 5})
    listed = rejected(out)
    assert [(n, listed[n].why) for n in (2, 5)] == [(2, ROW_WIDTH_WHY), (5, ROW_WIDTH_WHY)]
    assert listed[2].message == "The row has 6 cells; the rule says 5."
    assert [ln.row for ln in lines(out)] == [4]  # at a count no clean row has, only the damaged row fits it
    out = read_csv(RT7_FILE, {**RT7_RULE, "column_count": 6})
    assert [(ln.row, ln.amount) for ln in lines(out)] == [(2, Decimal("-100.00")), (5, Decimal("-5.00"))]
    assert [(r.row, r.why) for r in rejected(out).values()] == [(3, ROW_WIDTH_WHY), (4, ROW_WIDTH_WHY)]


def test_a_chase_style_export_lists_every_row_until_the_count_is_the_rows_number_of_cells() -> None:
    """S0282 round 7, the owner's stated cost: Chase's title row has 7 cells and its rows 8 (each ends with a
    separator). Confirming the title row's 7 lists every row with the two counts (owner, round 8: "Drop the hint":
    the user works out the fix in the rule editor); 8 reads them."""
    text = (
        "Details,Posting Date,Description,Amount,Type,Balance,Check or Slip #\n"
        "DEBIT,03/02/2026,CAFE,-5.00,DEBIT_CARD,995.00,,\n"
        "CREDIT,03/03/2026,PAYROLL,100.00,ACH_CREDIT,1095.00,,\n"
    )
    data = {
        "name": "c",
        "date_format": "%m/%d/%Y",
        "skip_lines_start": 1,
        "columns": {"date": 2, "payee": 3, "amount": 4, "balance": 6},
    }
    asked, out = confirm_proposal(text, data)
    assert asked.proposal == 7
    assert not lines(out)
    messages = {r.message for r in rejected(out).values()}
    assert len(messages) == 1
    (message,) = messages
    assert message == "The row has 8 cells; the rule says 7."
    out = read_csv(text, {**data, "column_count": 8})
    assert [ln.statement_amount for ln in lines(out)] == [Decimal("-5.00"), Decimal("100.00")]
    assert not rejected(out)


@pytest.mark.parametrize(
    ("text", "data", "row", "message"),
    [
        (  # a short row
            "2026-03-02,A,5.00,,R1\n2026-03-03,B,,7.00\n",
            {"column_count": 5, "columns": {"date": 1, "payee": 2, "amount_debit": 3, "amount_credit": 4}},
            2,
            "The row has 4 cells; the rule says 5.",
        ),
        (  # a file the separator does not split: one cell a row
            "Date;Payee;Amount\n2026-03-01;CAFE;-10.00\n",
            SINGLE3,
            2,
            "The row has 1 cell; the rule says 3.",
        ),
        (  # S0282 R7V-F2: every amount grouped and unquoted; a count of 4 would read each thousands group as the amount
            "Date,Payee,Amount\n2026-03-01,RENT,-85,000\n2026-03-02,SALARY,250,000\n",
            {**SINGLE3, "column_count": 3},
            2,
            "The row has 4 cells; the rule says 3.",
        ),
    ],
)
def test_the_width_message_names_the_rows_cells_and_the_rules_count_only(
    text: str, data: dict[str, Any], row: int, message: str
) -> None:
    """Owner, round 8 ("Drop the hint": "Always say only 'the row has N cells, the rule says M'. The user works out
    the fix in the rule editor."): round 7's "If every row has N cells, change the rule's column count to N" was
    wrong advice on unquoted grouped amounts (R7V-F2: following it reads every amount as its thousands group), and
    the re-export advice for a short row cannot tell a dropped empty cell from a lost separator or a count set too
    high; the message offers neither."""
    out = read_csv(text, {"name": "s", **data})
    assert rejected(out)[row].message == message


def test_blank_rows_and_the_last_empty_record_stay_blank_whatever_their_number_of_cells() -> None:
    """@regression-guard (passes on 73d22599; it holds what the round must keep): a row of empty cells, an empty line
    and the empty record after the last line break are `blank` under the exact count; no width is checked on them."""
    text = "2026-03-02,A,-1.00\n,,,,,,\n\n ,\n2026-03-03,B,-2.00\n"
    out = read_csv(text, {"name": "b", "columns": SINGLE3["columns"]})
    assert [ln.row for ln in lines(out)] == [1, 5]
    assert whys(out) == {2: BLANK, 3: BLANK, 4: BLANK, 6: BLANK}
    assert not rejected(out)


R6V_RULE = {
    "name": "t",
    "date_format": "%d/%m/%Y",
    "column_count": 6,
    "skip_lines_start": 2,
    "columns": {"date": 1, "payee": 2, "amount_debit": 3, "amount_credit": 4},
}


@pytest.mark.parametrize(
    "preamble", ["03/02/2026,Page 1 of 3", "03/02/2026,Branch code 4521,,,,", "03/02/2026,Customer ID: 12345"]
)
def test_a_dated_preamble_whose_digits_are_left_of_the_money_stays_a_header(preamble: str) -> None:
    """S0282 R6V-F1, the verifier's proposed test: a dated preamble whose only other digits are a page, account or
    customer number left of the money columns does not read as a line; it stays a header, whatever its number of
    cells. @regression-guard (passes on 4cc97b9b; a control round 8 keeps)."""
    out = read_csv(f"{preamble}\nDate,Narration,Debit,Credit,Balance,Ref\n05/02/2026,CAFE,5.00,,995.00,R1\n", R6V_RULE)
    assert not rejected(out)
    assert whys(out) == {1: HEADER, 2: HEADER, 4: BLANK}


RT7_R1 = {"name": "t", "date_format": "%d/%m/%Y", "column_count": 4, "columns": SKIP4}
RT7_R1_NO_BALANCE = {**RT7_R1, "columns": {"date": 1, "payee": 2, "amount": 3}}
RT7_R2 = {
    "name": "t",
    "date_format": "%d/%m/%Y",
    "column_count": 6,
    "columns": {"date": 2, "payee": 3, "amount_debit": 4, "amount_credit": 5, "balance": 6},
}
RT7_BODY1 = "Date,Description,Amount,Balance\n02/03/2026,CAFE,-100.00,900.00\n"
RT7_BODY2 = "Sl No,Date,Description,Debit,Credit,Balance\n1,02/03/2026,CAFE,100.00,,900.00\n"


@pytest.mark.parametrize("data", [RT7_R1, RT7_R1_NO_BALANCE], ids=["balance", "no-balance"])
@pytest.mark.parametrize(
    "skipped",
    [
        "01/03/2026,to,31/03/2026",  # a period: the second date is no amount
        "01/03/2026,31/03/2026",
        "10/12/2026,14:30:05",  # a time
        "10/12/2026,Page 1 of 3",
        "10/12/2026,Branch code 4521",
        "10/12/2026,IFSC: ABCD0001234,,",
        "01/03/2026,Opening Balance,,1000.00",  # empty amount: a balance line, mapped or not
        "01/03/2026,Opening Balance,,1000.00 Cr",
        "31/03/2026,Transactions: 1",
    ],
)
def test_dated_preamble_and_footer_lines_without_money_where_the_money_goes_stay_set_aside(
    skipped: str, data: dict[str, Any]
) -> None:
    """@regression-guard (they pass on 4cc97b9b; controls the round must keep). S0282 RT7-F2 and R6V-F1, kept under
    round 8's rule (owner: "Stop guessing (Recommended)"): none of these dated preamble and footer lines reads as a
    line under the rule (a second date, a time or an identifier where the amount goes, or no amount: a balance line,
    its Balance column mapped or not), so each stays set aside."""
    head = read_csv(f"{skipped}\n{RT7_BODY1}", {**data, "skip_lines_start": 2})
    foot = read_csv(f"{RT7_BODY1}{skipped}\n", {**data, "skip_lines_start": 1, "skip_lines_end": 2})
    assert not rejected(head)
    assert not rejected(foot)
    assert whys(head) == {1: HEADER, 2: HEADER, 4: BLANK}
    assert whys(foot) == {1: HEADER, 3: FOOTER, 4: FOOTER}


@pytest.mark.parametrize(
    "skipped",
    [
        "From,01/03/2026,To,31/03/2026",
        "Period,01/03/2026,to,31/03/2026",
        "Generated on,10/12/2026,at,14:30",
        "Statement Date,10/12/2026",
        "Opening Balance as on,01/03/2026,,,,1000.00",  # a balance line in the right width
        "Customer since,15/06/2019,Cust ID,12345678",  # two cells short: a preamble line, not a row that lost one
        "Account Open Date,15/06/2019,,,,",
    ],
)
def test_preamble_lines_dated_in_the_second_column_stay_set_aside(skipped: str) -> None:
    """@regression-guard (they pass on 4cc97b9b; controls the round must keep). S0282 RT7-F2: banks that number their
    rows put the date in column 2; preamble lines dated there do not read as a line under the rule (round 8: "Stop
    guessing (Recommended)"), so they stay headers."""
    out = read_csv(f"{skipped}\n{RT7_BODY2}", {**RT7_R2, "skip_lines_start": 2})
    assert not rejected(out)
    assert whys(out) == {1: HEADER, 2: HEADER, 4: BLANK}


@pytest.mark.parametrize(
    ("skipped", "listed"),
    [
        ("31/03/2026,Total,-100.00,", True),  # it reads as a line under the rule: listed
        ("01/03/2026,Opening Balance,1000.00", False),  # an amount where the money goes, one cell short
        ("01/03/2026,HOTEL, PARIS,-450.00,", False),  # one cell more, money in it
        ("01/03/2026,SHOP SEATTLE,-50.00", False),
    ],
)
def test_a_skipped_row_is_listed_only_when_it_reads_as_a_line(skipped: str, *, listed: bool) -> None:
    """Owner, round 8 ("Stop guessing (Recommended)": "a skipped row that reads completely as a transaction under the
    rule is listed. That catches a skip count that is simply wrong. Remove the guessing about damaged rows."): a
    footer row of the count's width that reads as a line is listed; rows of another width are set aside, whatever
    money they hold (round 7 listed them; round 9's data-row shape keeps this: another number of cells is no shape).
    @regression-guard for the `Total` case (listed on 4cc97b9b too)."""
    out = read_csv(f"{RT7_BODY1}{skipped}\n", {**RT7_R1_NO_BALANCE, "skip_lines_start": 1, "skip_lines_end": 2})
    assert [(r.row, r.why) for r in rejected(out).values()] == ([(3, SKIPPED_READS_AS_LINE.why)] if listed else [])
    assert whys(out).get(3) == (None if listed else FOOTER)


def test_a_balance_line_with_its_balance_unmapped_is_set_aside_when_skipped_and_listed_in_the_body() -> None:
    """S0282 round 7: a dated row with empty amount cells and a number in a column the rule does not read. In the
    body it is listed (`amount_missing`, the owner's "List it; balance-only rows quiet": quiet only when the rule maps
    the Balance column); in the area the rule skips it stays set aside: its amount cells hold no digit, so it carries no
    money where the rule reads it (round 9: "Data-row shape (Recommended)", with the round-7 controls it keeps)."""
    row = "01/03/2026,Opening Balance,,1000.00"
    body = read_csv(f"{row}\n{RT7_BODY1}", {**RT7_R1_NO_BALANCE, "skip_lines_start": 0})
    assert [(r.row, r.why) for r in rejected(body).values()] == [(1, AMOUNT_MISSING.why)]
    skipped = read_csv(f"{row}\n{RT7_BODY1}", {**RT7_R1_NO_BALANCE, "skip_lines_start": 2})
    assert not rejected(skipped)
    assert whys(skipped)[1] == HEADER


DC5 = {"date": 1, "payee": 2, "amount_debit": 3, "amount_credit": 4, "balance": 5}


@pytest.mark.parametrize(
    ("data", "skipped", "why"),
    [
        (  # money in the Debit column only, nothing right of Credit
            {"columns": {"date": 1, "payee": 2, "amount_debit": 3, "amount_credit": 4}, "column_count": 4},
            "31/03/2026,Total,100.00,",
            SKIPPED_READS_AS_LINE.why,
        ),
        (  # an empty payee fragment (`ACME,`) shifted the credit out of the amount columns: 6 cells, set aside
            {"columns": DC5, "column_count": 5},
            "31/03/2026,ACME,,,50.00,950.00",
            None,
        ),
        (  # a date and an account number left of the money, the account type where the debit goes
            {"columns": DC5, "column_count": 5},
            "31/03/2026,00123456,Savings,,",
            None,
        ),
        (  # a date that reads as a number, right of the amount column, is the date, never money
            {"columns": {"amount": 1, "payee": 2, "date": 3}, "column_count": 3, "date_format": "%Y%m%d"},
            "Total,Statement date,20260331",
            None,
        ),
    ],
)
def test_a_skipped_row_is_read_as_the_body_would_read_it(data: dict[str, Any], skipped: str, why: str | None) -> None:
    """Owner, round 8 ("Stop guessing (Recommended)") and round 9 ("Data-row shape (Recommended)"): a total in the
    Debit column of a row of the count's width reads as a line and is listed; a shifted row of another width, an
    account type where the debit goes and a date that reads as a number elsewhere are not (round 7's edges of its
    money rule, kept as controls). @regression-guard for every case but the `ACME,` one (they hold on 4cc97b9b too);
    that one fails there, which listed it for its width."""
    body = "01/03/2026,CAFE,5.00,,995.00\n" if data["column_count"] == 5 else "01/03/2026,CAFE,5.00,\n"
    if data.get("date_format") == "%Y%m%d":
        body = "-5.00,CAFE,20260301\n"
    out = read_csv(f"{body}{skipped}\n", {"name": "t", "date_format": "%d/%m/%Y", "skip_lines_end": 2, **data})
    assert [(r.row, r.why) for r in rejected(out).values()] == ([(2, why)] if why else [])
    assert [ln.row for ln in lines(out)] == [1]


# Round 9 (owner, 2026-12-11: "Data-row shape (Recommended)"): "A skipped row with exactly the rule's number of cells
# and a date in the rule's date column is treated as a body row: read or listed exactly as the body would. Every other
# skipped row stays header or footer, and damaged rows stay the stated limit you accepted."

R9_DC = {"column_count": 5, "columns": DC5}
R9_DRCR = {
    "column_count": 4,
    "columns": {"date": 1, "payee": 2, "amount": 3, "dr_cr": 4},
    "dr_cr_values": {"debit": "Dr", "credit": "Cr"},
}
R9_SIGNED = {"column_count": 4, "columns": SKIP4}
R9_CASES = [  # (rule, an undamaged row the body lists, another clean row, title, the body's why)
    (
        R9_DC,
        "02/02/2026,REVERSAL CAFE,,-4.50,991.00",
        "01/02/2026,CAFE,4.50,,995.50",
        "T,a,b,c,d",
        SIGN_CONTRADICTS_COLUMN,
    ),
    (R9_DC, "02/02/2026,FX ADJ,1.00,2.00,996.50", "01/02/2026,CAFE,4.50,,995.50", "T,a,b,c,d", DEBIT_AND_CREDIT),
    (R9_DC, "02/02/2026,SHOP,50.00,NA,945.50", "01/02/2026,CAFE,4.50,,995.50", "T,a,b,c,d", AMOUNT_NOT_A_NUMBER),
    (R9_DRCR, "02/02/2026,CAFE REFUND,4.50,REV", "01/02/2026,CAFE,4.50,Dr", "T,,,", DR_CR_UNKNOWN),
    (R9_DRCR, "02/02/2026,CAFE REFUND,-4.50,Cr", "01/02/2026,CAFE,4.50,Dr", "T,,,", SIGN_CONTRADICTS_DR_CR),
]
R9_TWO_LINES = [  # (rule, a row with a two-line narration, another clean row, title, the body's row width when cut)
    (R9_DC, '02/02/2026,"SHOP\nGroceries",50.00,,945.50', "01/02/2026,CAFE,4.50,,995.50", "T,a,b,c,d", 4),
    (R9_SIGNED, '01/03/2026,"Shop\nBranch 2",-10.00,990.00', "02/03/2026,Shop,-5.00,985.00", "T,,,", 3),
]


@pytest.mark.parametrize("where", ["header", "footer"])
@pytest.mark.parametrize(("data", "target", "other", "title", "why"), R9_CASES)
def test_a_skipped_row_of_the_data_row_shape_is_listed_as_the_body_lists_it(
    data: dict[str, Any], target: str, other: str, title: str, why: Unreadable, where: str
) -> None:
    """S0282 R8V-F1 (High) and RT9-F2, owner round 9 ("Data-row shape (Recommended)"): with a skip count one off (a
    single fault), an undamaged row that the body lists (a reversal, debit and credit both filled, a real two-line
    narration, `NA` in an amount cell, an unknown or contradicting Dr/Cr value) was set aside silently as a header or
    footer. A skipped row with the rule's number of cells and a date in its date column is listed exactly as the body
    lists it: the same column, reason and message. Fails on 2c1afb39 (set aside)."""
    if where == "header":
        text, target_row = f"{title}\n{target}\n{other}\nEnd\n", 2
        right, wrong = {"skip_lines_start": 1, "skip_lines_end": 2}, {"skip_lines_start": 2, "skip_lines_end": 2}
    else:
        text, target_row = f"{title}\n{other}\n{target}\nEnd\n", 3
        right, wrong = {"skip_lines_start": 1, "skip_lines_end": 2}, {"skip_lines_start": 1, "skip_lines_end": 3}
    base = {"name": "r9", "date_format": "%d/%m/%Y", **data}
    body = rejected(read_csv(text, {**base, **right}))[target_row]
    assert body.why == why.why  # the control: the body lists it
    skipped = rejected(read_csv(text, {**base, **wrong}))
    assert target_row in skipped, "one fault (the skip count) set an undamaged row aside silently"
    assert skipped[target_row] == body


@pytest.mark.parametrize(("data", "target", "other", "title", "cells"), R9_TWO_LINES)
def test_a_two_line_narration_with_a_skip_count_one_off_is_listed_or_refuses_the_file(
    data: dict[str, Any], target: str, other: str, title: str, cells: int
) -> None:
    """S0282 R8V-F1's two-line narration, as S0290 counts lines (it was one of R9_CASES, listed as the body lists it):
    with the right counts the body lists the row (`cell_has_line_break`); with a header count one line too large its
    first line is cut and set aside, the header ends inside the row's quote, and its second line, the body's first
    row, is listed for that (`header_ends_in_quote`, S0290 round 1, owner: "Boundary check (Recommended)"; the hand-off
    listed it for its width, which a narration left of the realigning cells does not change, RT11-F1); with a footer
    count one too large the body ends inside its quote and the file is
    refused, naming the line where the row starts. Never set aside silently. Fails on the base (listed as row 2,
    `cell_has_line_break`, in both)."""
    base = {"name": "r9", "date_format": "%d/%m/%Y", **data}
    head = f"{title}\n{target}\n{other}\nEnd\n"  # lines: title, the row's two lines, other, End, the last empty one
    body = rejected(read_csv(head, {**base, "skip_lines_start": 1, "skip_lines_end": 2}))
    assert [(r.row, r.why) for r in body.values()] == [(2, CELL_HAS_LINE_BREAK.why)]
    cut = read_csv(head, {**base, "skip_lines_start": 2, "skip_lines_end": 2})
    assert [(r.row, r.why, r.message) for r in rejected(cut).values()] == [
        (3, HEADER_ENDS_IN_QUOTE.why, HEADER_ENDS_IN_QUOTE.message)
    ]
    assert len(next(iter(rejected(cut).values())).raw_line.text.split(",")) == cells  # the row's second line
    tail = f"{title}\n{other}\n{target}\nEnd\n"
    with pytest.raises(UnreadableFile, match="starts at line 3 of the file"):
        read_csv(tail, {**base, "skip_lines_start": 1, "skip_lines_end": 3})


@pytest.mark.parametrize(("data", "target", "other", "title", "cells"), R9_TWO_LINES)
def test_a_two_line_row_whose_every_line_a_count_cuts_is_set_aside(
    data: dict[str, Any], target: str, other: str, title: str, cells: int
) -> None:
    """The stated limit S0290 adds (A-import IR12 r, as replaced): each cut line is read alone, so a transaction with a
    two-line cell whose both lines a miscounted header or footer cuts gives two lines without the data row's shape,
    and both are set aside with their text, where round 9 listed the joined row. It takes two oddities at once (a
    count off by exactly the row's lines and a quoted line break in that transaction, which the body lists anyway,
    IR12 g). Fails on the base, which listed the joined row."""
    del cells
    base = {"name": "r9", "date_format": "%d/%m/%Y", **data}
    head = read_csv(f"{title}\n{target}\n{other}\nEnd\n", {**base, "skip_lines_start": 3, "skip_lines_end": 2})
    assert not rejected(head)
    assert [whys(head)[n] for n in (2, 3)] == [HEADER, HEADER]
    tail = read_csv(f"{title}\n{other}\n{target}\nEnd\n", {**base, "skip_lines_start": 1, "skip_lines_end": 4})
    assert not rejected(tail)
    assert [whys(tail)[n] for n in (3, 4)] == [FOOTER, FOOTER]


@pytest.mark.parametrize(
    ("text", "skip_start"),
    [
        (  # RT9-F1: a quote opened in the title cell, closed by an inch mark in the first transaction's payee
            '"Statement March,,,\nDescription,Date,Amount,Balance\nTV 55",01/03/2026,-500.00,490.00\n'
            "Pay,02/03/2026,100.00,590.00\nRent,03/03/2026,-50.00,540.00\n",
            2,
        ),
        (  # the same export without its title row, the rule skipping one
            '"Statement March,,,\nTV 55",01/03/2026,-500.00,490.00\nPay,02/03/2026,100.00,590.00\n',
            1,
        ),
    ],
)
def test_a_quote_opened_in_a_title_cell_never_swallows_the_first_transaction(text: str, skip_start: int) -> None:
    """S0282 RT9-F1 (High, low likelihood), as S0290 cuts lines: with a text column left of the date, a quote opened in
    a title cell closed in the first transaction's payee (`TV 55"`), so the title rows and that transaction were one
    row (round 9 listed it). The title line is now cut off before the CSV reader sees the file, its quote ends with
    it, and the transactions after the first read as written. The header, read as CSV, ends inside the title's quote,
    so the first transaction is listed for the user to confirm (`header_ends_in_quote`): the false alarm the owner
    accepted with "Boundary check (Recommended)" (S0290 round 1). Fails on the base (row 1 listed, the transaction
    inside it)."""
    data = {
        "name": "q",
        "date_format": "%d/%m/%Y",
        "column_count": 4,
        "skip_lines_start": skip_start,
        "skip_lines_end": 1,
        "columns": {"date": 2, "payee": 1, "amount": 3, "balance": 4},
    }
    out = read_csv(text, data)
    assert [(r.row, r.why) for r in rejected(out).values()] == [(skip_start + 1, HEADER_ENDS_IN_QUOTE.why)]
    assert [(ln.row, ln.payee.text, ln.date, ln.amount) for ln in lines(out)] == [
        (skip_start + 2, "Pay", date(2026, 3, 2), Decimal("100.00")),
        *([(skip_start + 3, "Rent", date(2026, 3, 3), Decimal("-50.00"))] if skip_start == 2 else []),
    ]


@pytest.mark.parametrize("opened", ['Statement,"March 2026,,', '"Statement March,,,', 'Account,"Savings,,'])
def test_a_quote_opened_in_any_title_cell_never_hides_a_transaction(opened: str) -> None:
    """S0282 R9V-F2, the stated limit IR12 r that S0290 removes: a quote opened in a title cell left of the payee's
    column (`Statement,"March 2026,,`) merged the title rows and the first transaction into a row of another number of
    cells, set aside silently. Each title line is now read alone, and the header, read as CSV, ends inside the
    title's quote, so the first transaction is listed for the user to confirm (`header_ends_in_quote`, the false alarm
    the owner accepted with "Boundary check (Recommended)", S0290 round 1); the next reads. Fails on the base (row 1
    `header`, the transaction inside it, for the first case)."""
    text = (
        f'{opened}\nDescription,Date,Amount,Balance\nTV 55",01/03/2026,-500.00,490.00\nPay,02/03/2026,100.00,590.00\n'
    )
    data = {
        "name": "q",
        "date_format": "%d/%m/%Y",
        "column_count": 4,
        "skip_lines_start": 2,
        "skip_lines_end": 1,
        "columns": {"date": 2, "payee": 1, "amount": 3, "balance": 4},
    }
    out = read_csv(text, data)
    assert [(r.row, r.why, r.raw_line) for r in rejected(out).values()] == [
        (3, HEADER_ENDS_IN_QUOTE.why, UntrustedText('"TV 55""",01/03/2026,-500.00,490.00'))
    ]
    assert [(ln.row, ln.payee.text, ln.amount) for ln in lines(out)] == [(4, "Pay", Decimal("100.00"))]
    assert out[0] == NotTransaction(1, HEADER, raw_line=UntrustedText(opened))


def test_a_skip_count_one_off_over_a_line_strict_csv_refuses_lists_it() -> None:
    """S0290: a cut line is read alone leniently, so a transaction with a stray quote (`"TV 55" screen`) that a header
    count one too large covers is read as the body would read its cells and listed (`skipped_row_reads_as_line`); in
    the body the same line refuses the file (strict CSV). Fails on the base (the whole file refused)."""
    text = 'Date,Payee,Amount\n01/03/2026,"TV 55" screen,-500.00\n02/03/2026,Pay,100.00\n'
    data = {"name": "q", "date_format": "%d/%m/%Y", "columns": {"date": 1, "payee": 2, "amount": 3}}
    out = read_csv(text, {**data, "skip_lines_start": 2})
    assert [(r.row, r.why, r.raw_line) for r in rejected(out).values()] == [
        (2, SKIPPED_READS_AS_LINE.why, UntrustedText('01/03/2026,"TV 55" screen,-500.00'))
    ]
    with pytest.raises(UnreadableFile, match="starts at line 2 of the file"):
        read_csv(text, {**data, "skip_lines_start": 1})


def test_a_cut_line_with_no_cells_is_set_aside_with_its_text() -> None:
    """A cut line beyond the cell limit has no cells: it is set aside with its text, never read or listed; the text
    kept is its first 128 Ki characters, marked cut short (S0290 round 1, F3; A-import B.3)."""
    long_line = "01/03/2026," + "x" * 200_000
    out = read_csv(
        f"{long_line}\n02/03/2026,-1.00\n",
        {"name": "l", "date_format": "%d/%m/%Y", "skip_lines_start": 1, "columns": {"date": 1, "amount": 2}},
    )
    assert out[0] == NotTransaction(1, HEADER, raw_line=UntrustedText(long_line[: 128 * 1024] + " [cut short]"))
    assert [ln.row for ln in lines(out)] == [2]


# S0290 round 1 (owner, 2026-12-11: "Boundary check (Recommended)"): "If the cut header lines, read as CSV, end inside
# an open quote, the first body row is listed (the footer side already refuses). This uses one plain fact about the
# file, with no guessing. A row with both lines cut stays the stated limit you accepted."

RT11_CASES = [  # (rule, text, the right skip_lines_start) — a transaction with a two-line cell, the first one
    (  # RT11-F1 case F: the second line starts with a date and a separator, so it realigns under the date column
        {"columns": {"date": 1, "payee": 2, "amount_debit": 3, "amount_credit": 4, "balance": 5}, "column_count": 5},
        'Date,Narration,Debit,Credit,Balance\n01/03/2026,"NEFT CR ACME LTD\n05/03/2026,INV 7781",,"25,000.00",'
        '"1,25,000.00"\n02/03/2026,ATM WDL,"2,000.00",,"1,23,000.00"\n',
        1,
    ),
    (  # RT11-F1 case D, RT11-F2: the payee in column 1, left of every cell that realigns
        {"columns": {"payee": 1, "date": 2, "amount": 3}, "column_count": 3},
        'Description,Date,Amount\n"AMAZON MKTPLACE\nORDER 112-77",01/03/2026,-45.00\nCAFE,02/03/2026,-7.00\n',
        1,
    ),
    (  # verifier F1 (repro_payee2): the payee in column 1, a footer cut too
        {"columns": {"date": 2, "payee": 1, "amount": 3, "balance": 4}, "column_count": 4, "skip_lines_end": 1},
        'Description,Date,Amount,Balance\n"AMAZON\nMARKETPLACE",01/03/2026,-500.00,490.00\n'
        "Pay,02/03/2026,100.00,590.00\n",
        1,
    ),
]


@pytest.mark.parametrize(("data", "text", "right"), RT11_CASES)
def test_a_header_count_one_line_too_large_over_a_two_line_cell_lists_the_rest_of_the_row(
    data: dict[str, Any], text: str, right: int
) -> None:
    """S0290 RT11-F1 (High), RT11-F2 and verifier F1: a header count one line too large cuts only the first line of a
    transaction whose quoted cell spans two lines; its second line, read as the body's first row, realigned and read
    as a line with the wrong date (05/03 for 01/03) or half its payee. The header, read as CSV, now ends inside an
    open quote, so the first body row is listed (`header_ends_in_quote`, whatever it would read as); the rows after
    it read. With the right count the body lists the two-line row itself (`cell_has_line_break`). Fails on a9c5c5fa
    (the second line read as a line)."""
    base = {"name": "rt11", "date_format": "%d/%m/%Y", **data}
    first = right + 1
    control = read_csv(text, {**base, "skip_lines_start": right})
    assert [(r.row, r.why) for r in rejected(control).values()] == [(first, CELL_HAS_LINE_BREAK.why)]
    out = read_csv(text, {**base, "skip_lines_start": right + 1})
    assert [(r.row, r.why, r.column) for r in rejected(out).values()] == [
        (first + 1, HEADER_ENDS_IN_QUOTE.why, data["columns"]["date"])
    ]
    assert whys(out)[first] == HEADER
    assert [ln.row for ln in lines(out)] == [first + 2]


@pytest.mark.parametrize(
    ("text", "skip_end"),
    [
        ('Date,Payee,Amount\n01/03/2026,"Shop\nBranch 2",-10.00\nEnd\n', 3),  # no body: row 3 is the footer's first
        ('Date,Payee,Amount\n01/03/2026,"Shop\n\n', 0),  # the file ends in the quote: row 3 is a blank line
    ],
)
def test_after_a_header_that_ends_inside_a_quote_the_next_row_is_listed_whatever_its_part(
    text: str, skip_end: int
) -> None:
    """S0290 round 1: "the first body row" when the body is empty is the row after the header, the footer's first
    (the rest of the row the header cut may be there); the empty line after the last line break, when the file ends
    inside the header's quote, is listed too. Fails on a9c5c5fa (set aside as a footer row, or a blank row)."""
    data = {"name": "e", "date_format": "%d/%m/%Y", "columns": {"date": 1, "payee": 2, "amount": 3}}
    out = read_csv(text, {**data, "skip_lines_start": 2, "skip_lines_end": skip_end})
    assert [(r.row, r.why) for r in rejected(out).values()] == [(3, HEADER_ENDS_IN_QUOTE.why)]
    assert not lines(out)


def test_a_quote_the_footer_takes_from_the_body_refuses_the_file() -> None:
    """S0290 round 1, the footer side of the boundary check, as the owner was told ("the footer side already
    refuses"): a footer count one line too large cuts the last line of a two-line transaction, the body ends inside
    its quote and the file is refused, naming the line where the row starts. @regression-guard (refused on a9c5c5fa
    too; it holds what the round must keep)."""
    data = {"name": "f", "date_format": "%d/%m/%Y", "columns": {"payee": 1, "date": 2, "amount": 3}}
    text = 'Description,Date,Amount\nCAFE,02/03/2026,-7.00\n"AMAZON\nORDER 1",01/03/2026,-45.00\n'
    assert [ln.row for ln in lines(read_csv(text, {**data, "skip_lines_start": 1, "skip_lines_end": 1}))] == [2]
    with pytest.raises(UnreadableFile, match="starts at line 3 of the file"):
        read_csv(text, {**data, "skip_lines_start": 1, "skip_lines_end": 2})


def test_a_cell_of_three_lines_cut_after_its_first_lists_only_the_next_row() -> None:
    """The stated limit of the boundary check (A-import IR12 r): it lists the first row after the header only, as the
    owner chose, so with a quoted cell of three or more lines whose first line a count cuts, its middle line is listed
    and its last line, read as a body row, may read as a line with half its payee; the listed row beside it shows the
    spot. Listing on until the quote closes would list the whole body after a stray quote in a title line, the false
    alarm the owner did not accept. Fails on a9c5c5fa (the middle line, with no digit, was set aside)."""
    data = {"name": "3", "date_format": "%d/%m/%Y", "columns": {"payee": 1, "date": 2, "amount": 3}}
    text = 'Description,Date,Amount\n"AMAZON\nMKTPLACE\nORDER 1",01/03/2026,-45.00\nCAFE,02/03/2026,-7.00\n'
    out = read_csv(text, {**data, "skip_lines_start": 2})
    assert [(r.row, r.why) for r in rejected(out).values()] == [(3, HEADER_ENDS_IN_QUOTE.why)]
    assert [(ln.row, ln.payee.text) for ln in lines(out)] == [(4, 'ORDER 1"'), (5, "CAFE")]


@pytest.mark.parametrize(
    "title",
    [
        '"Statement, March 2026",,',  # a quoted title cell holding the separator
        'Account,"Savings ""Gold""",',  # escaped quotes inside a quoted cell
        'Note,TV 55" screen,',  # a quote inside an unquoted cell is text: it opens nothing
        '"Bank X\nBranch 2",,',  # a quoted two-line cell whose both lines the count cuts
    ],
)
def test_a_header_whose_quotes_all_close_lists_nothing(title: str) -> None:
    """S0290 round 1: the boundary check fires only when the header, read as CSV, ends inside an open quote; a header
    whose quotes close (or that holds a quote inside an unquoted cell) lists nothing. @regression-guard (nothing
    listed on a9c5c5fa either; it kills the loosening that always lists)."""
    data = {"name": "c", "date_format": "%d/%m/%Y", "columns": {"date": 1, "payee": 2, "amount": 3}}
    text = f"{title}\nDate,Payee,Amount\n01/03/2026,A,-1.00\n02/03/2026,B,-2.00\n"
    out = read_csv(text, {**data, "skip_lines_start": 2 + title.count("\n")})
    assert not rejected(out)
    assert len(lines(out)) == 2


def test_a_title_cell_holding_a_line_break_makes_the_proposal_too_small_and_confirming_it_lists_every_row() -> None:
    """S0290 fix round 2 (the orchestrator's call, IR12 r): the proposal reads each cut header line alone, so a title
    cell holding a quoted line break (`"Value LF Date"`) splits the title row; the proposal is taken from its second
    line and is too small. This is loud: confirming it lists every row for its width. Round 1 joined the lines a quote
    spans (verifier F2) and that join read a stray preamble quote into the title row (V2-F1); reverted. Fails on
    e4311199 (5 columns, title row 1)."""
    data = {"name": "p", "date_format": "%d/%m/%Y", "skip_lines_start": 2, "columns": {"date": 1, "amount": 4}}
    read = read_rule(data)
    assert isinstance(read, RuleRead)
    text = 'Date,"Value\nDate",Description,Amount,Balance\n01/03/2026,01/03/2026,Shop,-10.00,990.00\n'
    out = read_rows(lambda start, end: csv_rows([text.encode()], read.rule, start, end), read.rule)
    assert isinstance(out, ColumnsNotConfirmed)
    assert (out.proposal, [t.text for t in out.titles], out.title_row) == (
        4,
        ['Date"', "Description", "Amount", "Balance"],
        2,
    )
    confirmed = read_csv(text, {**data, "column_count": out.proposal})
    assert [(r.row, r.why) for r in rejected(confirmed).values()] == [(3, ROW_WIDTH_WHY)]
    assert not lines(confirmed)


def test_a_split_title_cell_may_give_the_proposal_from_its_first_line() -> None:
    """S0290 fix round 3, V3-F2 (IR12 r): when the first line of a split title row already reaches the rule's
    rightmost mapped column, that line is the title row and the proposal (4 for 5) comes from it, not from the cell's
    last line. Still too small, so still loud. @regression-guard (the same on a966f53c; it pins the wording of IR12
    r)."""
    read = read_rule({"name": "p", "skip_lines_start": 2, "columns": {"date": 1, "payee": 2, "amount": 3}})
    assert isinstance(read, RuleRead)
    text = 'Date,Payee,Amount,"Value\nDate",Balance\n2026-03-01,A,-1.00,2026-03-01,9.00\n'
    out = read_rows(lambda start, end: csv_rows([text.encode()], read.rule, start, end), read.rule)
    assert isinstance(out, ColumnsNotConfirmed)
    assert (out.proposal, out.title_row) == (4, 1)


def test_a_split_title_whose_both_lines_reach_takes_the_last() -> None:
    """S0290 verifier round 4, V4-F2 (IR12 r): when both lines of a split title row reach the rule's rightmost mapped
    column, the proposal comes from the cell's last line (3 at title row 2), not its first (4 cells). @regression-guard
    (the same on 30a6fa1b; it pins the reworded IR12 r: the cell's last line when it reaches, else its first)."""
    read = read_rule({"name": "p", "skip_lines_start": 2, "columns": {"date": 1, "payee": 2, "amount": 3}})
    assert isinstance(read, RuleRead)
    text = 'Date,Payee,Amount,"Value\nDate",Balance,Memo\n2026-03-01,A,-1.00,x,9.00\n'
    out = read_rows(lambda start, end: csv_rows([text.encode()], read.rule, start, end), read.rule)
    assert isinstance(out, ColumnsNotConfirmed)
    assert (out.proposal, out.title_row) == (3, 2)


def test_a_stray_preamble_quote_closed_by_a_quoted_title_cell_keeps_the_title_row() -> None:
    """S0290 fix round 2, V2-F1: a preamble line that opens with a stray quote and a later title row holding an
    ordinary quoted cell (`"Value, Dt"`) are read apart for the proposal: 6 columns at title row 2, as on 38942c8c.
    Fails on e4311199 (round 1's join: 5 columns at row 1)."""
    read = read_rule(
        {
            "name": "p",
            "date_format": "%d/%m/%Y",
            "skip_lines_start": 2,
            "columns": {"date": 1, "payee": 2, "amount_debit": 4, "amount_credit": 5},
        }
    )
    assert isinstance(read, RuleRead)
    text = (
        b'"HDFC Bank statement\nDate,Narration,"Value, Dt",Debit,Credit,Balance\n'
        b"01/03/2026,Shop,01/03/2026,10.00,,990.00\n"
    )
    out = read_rows(lambda start, end: csv_rows([text], read.rule, start, end), read.rule)
    assert isinstance(out, ColumnsNotConfirmed)
    assert (out.proposal, out.title_row) == (6, 2)


def test_the_proposal_still_finds_the_title_row_after_a_stray_quote() -> None:
    """S0290 round 1: a stray quote never closed in a preamble line does not join it with the title row: each cut
    line is read alone for the proposal (fix round 2 reverted round 1's join). @regression-guard (title row 2 on
    a9c5c5fa and e4311199 too; it kills the loosening that joins to the header's end)."""
    read = read_rule({"name": "p", "skip_lines_start": 2, "columns": {"date": 1, "payee": 2, "amount": 3}})
    assert isinstance(read, RuleRead)
    text = b'Account,"Savings,,\nDate,Payee,Amount,Balance\n2026-03-02,A,-1.00,9.00\n'
    out = read_rows(lambda start, end: csv_rows([text], read.rule, start, end), read.rule)
    assert isinstance(out, ColumnsNotConfirmed)
    assert (out.proposal, out.title_row) == (4, 2)


@pytest.mark.parametrize("where", ["header", "footer"])
@pytest.mark.parametrize(
    "skipped",
    [
        "01/03/2026,Opening Balance,,1000.00",  # a balance line whose Balance reads: quiet in the body too
        '01/03/2026,Opening Balance,,"1,000.00 Cr"',
        "01/03/2026,Opening Balance,-,1000.00",  # a placeholder where the amount goes
        "01/03/2026,Opening Balance,,see note 1",  # no digit where the money goes: no money the rule reads
        "10/12/2026,IFSC: ABCD0001234,,",
        '01/03/2026,"Branch: 12 Some Road\nSome City",,',  # a two-line address, no money where the rule reads it
    ],
)
def test_a_skipped_row_of_the_data_row_shape_without_money_where_the_rule_reads_it_stays_set_aside(
    skipped: str, where: str
) -> None:
    """Owner, round 9 ("Data-row shape (Recommended)"), with the round-7 controls it keeps: a skipped row of the data
    row's shape whose amount cells hold no digit carries no money where the rule reads it. A balance line is quiet in
    the body when its Balance reads; the others are what the body lists as a dated row with no amount (the owner's "List
    it; balance-only rows quiet"), which in the skipped area is a dated preamble or footer line, or a transaction that
    lost its amount (a damaged row, IR12 p): each stays `header` or `footer`. @regression-guard (set aside on 2c1afb39
    too; the round keeps them quiet)."""
    data = {"name": "b", "date_format": "%d/%m/%Y", **R9_SIGNED}
    extra = skipped.count("\n")  # S0290: a two-line row is two lines, each counted
    if where == "header":
        out = read_csv(f"{skipped}\n{RT7_BODY1}", {**data, "skip_lines_start": 2 + extra})
        rows, why = range(1, 2 + extra), HEADER
    else:
        out = read_csv(f"{RT7_BODY1}{skipped}\n", {**data, "skip_lines_start": 1, "skip_lines_end": 2 + extra})
        rows, why = range(3, 4 + extra), FOOTER
    assert not rejected(out)
    assert all(whys(out)[row] == why for row in rows)


def test_header_and_footer_rows_carry_their_text_for_the_window() -> None:
    """S0282 R8V-F2 (Flow 1 step 3, B.7 I10): the window shows the set-aside header and footer rows' text, so a wrong
    skip count is visible. A `header` or `footer` row carries its row as the file has it (`raw_line`, window only:
    an agent gets the count and the row numbers, T15); a blank or `no_amount` row carries none. Fails on 2c1afb39
    (no text)."""
    text = "Statement for March,,\nDate,Payee,Amount\n2026-03-02,CAFE,-1.00\n,,\nClosing,,\nEnd of statement\n"
    out = read_csv(text, {"name": "w", "skip_lines_start": 2, "skip_lines_end": 2, "columns": SINGLE3["columns"]})
    texts = {
        o.row: (o.why, o.raw_line.text if o.raw_line is not None else None)
        for o in out
        if isinstance(o, NotTransaction)
    }
    assert texts == {
        1: (HEADER, "Statement for March,,"),
        2: (HEADER, "Date,Payee,Amount"),
        4: (BLANK, None),
        5: (NO_AMOUNT, None),
        6: (FOOTER, "End of statement"),
        7: (FOOTER, ""),
    }


@pytest.mark.parametrize("where", ["header", "footer"])
@pytest.mark.parametrize(
    "skipped",
    [
        "01/03/2026,SHOP,-50.00,950.00,R1",  # one cell more, money in the amount column
        "01/03/2026,SHOP,-50.00",  # one cell short, money in the amount column
        "30/02/2026,SHOP,-50.00,950.00",  # the count's cells, a date that does not exist
        "Total,,-50.00,950.00",  # the count's cells, no date
    ],
)
def test_a_skipped_row_without_the_data_row_shape_stays_set_aside_whatever_it_holds(skipped: str, where: str) -> None:
    """Owner, round 9 ("Data-row shape (Recommended)"): "Every other skipped row stays header or footer, and damaged
    rows stay the stated limit you accepted" (IR12 p): a skipped row with another number of cells, or without a date in
    the rule's format in its date column, is set aside whatever money it holds. @regression-guard (set aside on
    2c1afb39 too; it kills the mutant that reads a wider row as having the shape)."""
    data = {"name": "w", "date_format": "%d/%m/%Y", **R9_SIGNED}
    if where == "header":
        out, row, why = read_csv(f"{skipped}\n{RT7_BODY1}", {**data, "skip_lines_start": 2}), 1, HEADER
    else:
        out = read_csv(f"{RT7_BODY1}{skipped}\n", {**data, "skip_lines_start": 1, "skip_lines_end": 2})
        row, why = 3, FOOTER
    assert not rejected(out)
    assert whys(out)[row] == why


def test_the_footers_cut_lines_never_vote_on_the_debits_signs() -> None:
    """S0290 mutant `footer-rows-vote-on-debit-signs`: only the body's rows say how the file's debits are written. Two
    debits with a minus and one without in the body list the unsigned one; three unsigned totals in the cut footer
    (no date, so set aside) must not turn the vote and list the minus debits instead."""
    text = (
        "Date,Payee,Debit,Credit\n2026-03-02,A,-1.00,\n2026-03-03,B,-2.00,\n2026-03-04,C,3.00,\n"
        "Total,,5.00,\nTotal,,6.00,\nTotal,,7.00,\n"
    )
    out = read_csv(text, {**DC_RULE, "skip_lines_start": 1, "skip_lines_end": 4})
    assert [(r.row, r.why) for r in rejected(out).values()] == [(4, DEBIT_SIGN_MIXED.why)]


def test_the_headers_cut_lines_never_vote_on_the_debits_signs() -> None:
    """S0290 fix round 3 mutant `survey-header-votes`, the header's mirror of the footer test: three unsigned totals in
    the cut header (no date, so set aside) must not turn the body's vote (two debits with a minus, one without, which
    lists the unsigned one). @regression-guard (green on a966f53c; it kills the mutant that lets header rows vote)."""
    text = (
        "Total,,5.00,\nTotal,,6.00,\nTotal,,7.00,\nDate,Payee,Debit,Credit\n"
        "2026-03-02,A,-1.00,\n2026-03-03,B,-2.00,\n2026-03-04,C,3.00,\n"
    )
    out = read_csv(text, {**DC_RULE, "skip_lines_start": 4})
    assert [(r.row, r.why) for r in rejected(out).values()] == [(7, DEBIT_SIGN_MIXED.why)]


def test_the_row_after_a_header_that_ends_inside_a_quote_never_breaks_a_debit_sign_tie() -> None:
    """S0290 RT12-F1, kept through fix round 3: the row the boundary check lists (`header_ends_in_quote`) may be part
    of a cut row, so its vote alone must never quiet a debit. Here the body's two debits tie (one with a minus, one
    without), so both are listed; counting the boundary row's `-5.00` alone would break the tie and read the minus
    debit. Round 3 surveys with and without its vote and lists the union (owner, 2026-12-11: "Both ways, union
    (Recommended)"): BOTH with UNSIGNED is BOTH. Fails on e4311199 (row 4 read); @regression-guard in round 3
    (green on a966f53c, which left the vote out; it kills the union mutant that keeps only the reading with it)."""
    text = 'Date,Payee,Debit,Credit\n2026-03-01,"SHOP\na,b",-5.00,\n2026-03-02,CAFE,-7.00,\n2026-03-03,BAKERY,3.00,\n'
    out = read_csv(text, {**DC_RULE, "skip_lines_start": 2})
    assert [(r.row, r.why) for r in rejected(out).values()] == [
        (3, HEADER_ENDS_IN_QUOTE.why),
        (4, DEBIT_SIGN_MIXED.why),
        (5, DEBIT_SIGN_MIXED.why),
    ]
    assert not lines(out)


def test_a_boundary_row_narrower_than_the_rule_never_votes() -> None:
    """S0290 verifier round 4, V4-F1 (A-import B.2 step 8): only the body's rows of `column_count` cells say how debits
    are written. The boundary fragment `a,x",-5.00` has 3 cells for 4, so it does not vote even in the reading with
    the boundary row's vote; the body's single unsigned debit is read as money out. @regression-guard (green on
    30a6fa1b; it kills the mutant `width-after-boundary`, which takes the boundary row's vote before the width
    check)."""
    text = 'Date,Payee,Debit,Credit\n2026-03-01,"SHOP\na,x",-5.00\n2026-03-02,A,1.00,\n'
    out = read_csv(text, {**DC_RULE, "skip_lines_start": 2})
    assert [(r.row, r.why) for r in rejected(out).values()] == [(3, HEADER_ENDS_IN_QUOTE.why)]
    assert [(line.row, str(line.amount)) for line in lines(out)] == [(4, "-1.00")]


def test_a_stray_preamble_quote_never_silences_a_mixed_debit() -> None:
    """S0290 fix round 3, V3-F1: with a stray quote never closed in the preamble (the false alarm the owner accepted),
    the boundary row is a real transaction. Its debit `-5.00` and the body's `3.00` say the file's debits are mixed,
    so `3.00` may be a reversal (money in) and is listed. Leaving the boundary row's vote out (round 2) read it
    silently as -3.00; the union of the two readings lists it (owner, 2026-12-11: "Both ways, union
    (Recommended)"). Fails on a966f53c (row 4 read)."""
    text = '"Statement March,,,\nDate,Payee,Debit,Credit\n2026-03-01,SHOP,-5.00,\n2026-03-02,REFUND,3.00,\n'
    out = read_csv(text, {**DC_RULE, "skip_lines_start": 2})
    assert [(r.row, r.why) for r in rejected(out).values()] == [
        (3, HEADER_ENDS_IN_QUOTE.why),
        (4, DEBIT_SIGN_MIXED.why),
    ]
    assert not lines(out)


def test_a_boundary_vote_that_ties_the_debits_lists_both_kinds() -> None:
    """S0290 fix round 3, V3-F1 the other way: without the boundary row's vote the body's debits (two with a minus,
    one without) list the unsigned one; with its unsigned `4.00` they tie, which lists both kinds. The union lists
    both kinds: rows 4, 5 and 6. Fails on a966f53c (only row 6 listed)."""
    text = (
        '"Statement March,,,\nDate,Payee,Debit,Credit\n2026-03-01,SHOP,4.00,\n'
        "2026-03-02,A,-5.00,\n2026-03-03,B,-7.00,\n2026-03-04,C,3.00,\n"
    )
    out = read_csv(text, {**DC_RULE, "skip_lines_start": 2})
    assert [(r.row, r.why) for r in rejected(out).values()] == [
        (3, HEADER_ENDS_IN_QUOTE.why),
        (4, DEBIT_SIGN_MIXED.why),
        (5, DEBIT_SIGN_MIXED.why),
        (6, DEBIT_SIGN_MIXED.why),
    ]


def test_the_boundary_rows_vote_lists_a_dr_cr_debit_too() -> None:
    """S0290 fix round 3, V3-F1 with a `dr_cr` column: the boundary row's minus debit and the body's unsigned debit
    are mixed, so the body's debit is listed. Fails on a966f53c (row 4 read as money out)."""
    data = {
        "name": "d",
        "date_format": "%Y-%m-%d",
        "skip_lines_start": 2,
        "columns": {"date": 1, "payee": 2, "amount": 3, "dr_cr": 4},
        "dr_cr_values": {"debit": "DR", "credit": "CR"},
    }
    text = '"Statement March,,,\nDate,Payee,Amount,Type\n2026-03-01,SHOP,-5.00,DR\n2026-03-02,REFUND,3.00,DR\n'
    out = read_csv(text, data)
    assert [(r.row, r.why) for r in rejected(out).values()] == [
        (3, HEADER_ENDS_IN_QUOTE.why),
        (4, DEBIT_SIGN_MIXED.why),
    ]


def test_the_proposal_takes_its_title_row_from_the_header_never_the_footer() -> None:
    """S0290 mutant `proposal-title-from-footer`: the title row is looked for among the cut header lines only; a
    footer line of titles with another number of cells does not set the proposal."""
    read = read_rule(
        {"name": "p", "skip_lines_start": 1, "skip_lines_end": 2, "columns": {"date": 1, "payee": 2, "amount": 3}}
    )
    assert isinstance(read, RuleRead)
    text = b"Date,Payee,Amount\n2026-03-02,A,-1.00\nGenerated by,Main branch,Head office,Desk\n"
    out = read_rows(lambda start, end: csv_rows([text], read.rule, start, end), read.rule)
    assert isinstance(out, ColumnsNotConfirmed)
    assert (out.proposal, out.title_row) == (3, 1)


def test_grid_rows_cut_the_first_and_last_rows_of_a_grid() -> None:
    """S0290 mutant `grid-header-one-fewer`: a source of rows (a sheet, slice I2) is cut by row: the first
    `skip_start` rows are the header, the last `skip_end` the footer, the header first when the grid is short."""
    grid = [["a"], ["b"], ["c"], ["d"], ["e"]]
    assert [(r.part, list(r.cells or ())) for r in grid_rows(grid, 2, 1)] == [
        (Part.HEADER, ["a"]),
        (Part.HEADER, ["b"]),
        (Part.BODY, ["c"]),
        (Part.BODY, ["d"]),
        (Part.FOOTER, ["e"]),
    ]
    assert [r.part for r in grid_rows(grid[:2], 2, 3)] == [Part.HEADER, Part.HEADER]
    assert all(r.text is None for r in grid_rows(grid, 2, 1))


def test_a_row_its_source_cannot_vouch_for_is_listed_at_its_column_and_never_votes_on_the_debits() -> None:
    """S0296 fix round 1: a spreadsheet's formula with no saved result (or a sign its format contradicts) is listed
    before any other step; its debit is not counted when the file's debits are surveyed for mixed signs."""
    data: dict[str, Any] = {"name": "F", "date_format": "%d-%m-%Y", "column_count": 3}
    data["columns"] = {"date": 1, "amount_debit": 2, "amount_credit": 3}
    stale = Unreadable("formula_not_recalculated", "The saved result may be out of date.")
    rows = [GridRow(("02-03-2026", "10.00", "")), GridRow(("03-03-2026", "-5.00", ""), ((2, stale),))]
    out = list(cast("Iterator[RowOutcome]", read_rows(lambda s, e: grid_rows(rows, s, e), rule(data))))
    assert isinstance(out[0], Line)  # alone, its unsigned debit is no mix: had the faulty row voted, both were listed
    assert out[0].amount == Decimal("-10.00")
    assert isinstance(out[1], Rejected)
    assert (out[1].column, out[1].why) == (2, "formula_not_recalculated")


def test_a_skipped_row_of_the_data_rows_shape_with_a_faulty_cell_is_listed_with_its_fault() -> None:
    data: dict[str, Any] = {"name": "F", "date_format": "%d-%m-%Y", "column_count": 2, "skip_lines_start": 1}
    data["columns"] = {"date": 1, "amount": 2}
    stale = Unreadable("formula_no_saved_value", "No saved result.")
    rows = [GridRow(("02-03-2026", ""), ((2, stale),)), GridRow(("03-03-2026", "-1.00"))]
    out = list(cast("Iterator[RowOutcome]", read_rows(lambda s, e: grid_rows(rows, s, e), rule(data))))
    assert [(o.row, getattr(o, "why", None)) for o in out[:1]] == [(1, NotTransactionWhy.HEADER)]
    shaped = [GridRow(("02-03-2026", "1.00"), ((2, stale),)), GridRow(("03-03-2026", "-1.00"))]
    out = list(cast("Iterator[RowOutcome]", read_rows(lambda s, e: grid_rows(shaped, s, e), rule(data))))
    assert isinstance(out[0], Rejected)
    assert out[0].why == "formula_no_saved_value"


# --- S0321: Dr means money out, under a sign flip too -----------------------------------------------------------------
# Owner, 2026-12-13: "(b) for F1": a Dr or Cr word names its side as written (Dr is money out, Cr money in), in every
# layout and under any `sign`; the flip applies only to amounts that carry no Dr or Cr word.

FLIP_ONE: dict[str, Any] = {"name": "card", "sign": "flip", "columns": {"date": 1, "amount": 2, "payee": 3}}
SPELLINGS = [
    "500.00 Dr",
    "Dr 500.00",
    "500.00 DR.",
    "500.00 dr",
    "500.00 Cr",
    "Cr 500.00",
    "INR 500.00 Dr",
    "500.00 Cr INR",
]


@pytest.mark.parametrize("amount", SPELLINGS)
@pytest.mark.parametrize(
    "sign", [{"sign": "flip"}, {"negate_amounts": True}, {"sign": "as_written"}], ids=["flip", "negate", "as-written"]
)
def test_a_dr_or_cr_word_names_its_side_under_any_sign(amount: str, sign: dict[str, Any]) -> None:
    """Owner, 2026-12-13: "(b) for F1" (S0321 fix round 1): `500.00 Dr` is money out and `500.00 Cr` money in, whether
    the rule flips or not; in the file's own sign (what the statement check adds) a flipped file counts it the other
    way. The as-written cases passed before (Dr was the number's minus)."""
    data = {"name": "card", "columns": {"date": 1, "amount": 2, "payee": 3}, **sign}
    (line,) = lines(read_csv(f"2026-03-02,{amount},SHOP\n", data))
    side = Decimal("-500.00") if "dr" in amount.lower() else Decimal("500.00")
    flipped = "flip" in sign.values() or sign.get("negate_amounts") is True
    assert (line.amount, line.statement_amount) == (side, -side if flipped else side)


def test_a_card_csv_with_plain_purchases_and_cr_payments_reads_under_flip() -> None:
    """Red team F1 (HDFC/SBI-style card statements): purchases are written plain and payments and refunds with `Cr`
    in one amount column. Under `flip` the plain purchase is money out and each `Cr` money in, and the file's own
    signs (the statement check's) count purchases up and payments down, as the card's balance does."""
    text = "2026-03-02,500.00,SHOP\n2026-03-03,1000.00 Cr,PAYMENT THANK YOU\n2026-03-04,25.00 Cr,REFUND\n"
    out = read_csv(text, FLIP_ONE)
    assert not rejected(out)
    assert [(ln.amount, ln.statement_amount) for ln in lines(out)] == [
        (Decimal("-500.00"), Decimal("500.00")),
        (Decimal("1000.00"), Decimal("-1000.00")),
        (Decimal("25.00"), Decimal("-25.00")),
    ]


@pytest.mark.parametrize(
    ("data", "amount", "expected"),
    [
        (FLIP_ONE, "500.00", "-500.00"),  # a number's own sign, flipped as before
        (FLIP_ONE, "-500.00", "500.00"),
        (FLIP_ONE, "(500.00)", "500.00"),
        (FLIP_ONE, "+500.00", "-500.00"),
        (FLIP_ONE, "0.00 Dr", "0.00"),  # a zero has no side: a zero line
        (FLIP_ONE, "0.00 Cr", "0.00"),
    ],
)
def test_a_sign_with_no_word_is_flipped_as_before(data: dict[str, Any], amount: str, expected: str) -> None:
    """@regression-guard: under `flip` a minus, parentheses, a plus or no sign is the number's own and is turned; a
    zero is a zero line, never negative (S0321 changes neither)."""
    (line,) = lines(read_csv(f"2026-03-02,{amount},SHOP\n", data))
    assert str(line.amount) == expected
    if line.amount == 0:
        assert not line.amount.is_signed()


SPLIT_FLIP: dict[str, Any] = {
    "name": "s",
    "sign": "flip",
    "columns": {"date": 1, "amount_debit": 2, "amount_credit": 3},
}


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        ("2026-03-02,500.00 Dr,", ("-500.00", "500.00")),  # the word names the side: money out, not flipped
        ("2026-03-02,,1000.00 Cr", ("1000.00", "-1000.00")),
        ("2026-03-02,Dr 500.00,0.00", ("-500.00", "500.00")),
    ],
)
def test_under_a_flip_a_split_layouts_dr_or_cr_word_names_its_side(row: str, expected: tuple[str, str]) -> None:
    """Owner, 2026-12-13: "(b) for F1" (red team F2, verifier V3): `500.00 Dr` in the debit column is money out under
    `flip` too, never +500."""
    (line,) = lines(read_csv(row + "\n", SPLIT_FLIP))
    assert (str(line.amount), str(line.statement_amount)) == expected


def test_under_a_flip_a_split_layouts_plain_amount_is_still_flipped() -> None:
    """@regression-guard: an amount that carries no Dr or Cr word is flipped, in a split layout too (the owner's (b):
    the flip applies to amounts with no word); a debit column mixing `Dr` and plain amounts lists the fewer kind."""
    (line,) = lines(read_csv("2026-03-02,500.00,\n", SPLIT_FLIP))
    assert (line.amount, line.statement_amount) == (Decimal("500.00"), Decimal("-500.00"))
    out = read_csv("2026-03-02,500.00,\n2026-03-03,300.00,\n2026-03-04,40.00 Dr,\n", SPLIT_FLIP)
    assert [ln.amount for ln in lines(out)] == [Decimal("500.00"), Decimal("300.00")]
    assert [r.why for r in rejected(out).values()] == [DEBIT_SIGN_MIXED.why]


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        ("02/02/2026,SHOP,40.00 Dr,D,960.00", ("-40.00", "40.00")),  # the word and the indicator agree: money out
        ("02/02/2026,SHOP,40.00,D,960.00", ("-40.00", "40.00")),  # the indicator names the side: money out
        ("02/02/2026,REFUND,40.00,C,1000.00", ("40.00", "-40.00")),
        ("02/02/2026,REFUND,40.00 Cr,C,1000.00", ("40.00", "-40.00")),
    ],
)
def test_under_a_flip_an_indicator_names_its_rows_side(row: str, expected: tuple[str, str]) -> None:
    """Owner, 2026-12-13: "(b) for F1" (verifier V3): a `dr_cr` column's debit is money out and its credit money in
    under `flip` too: the indicator is the row's Dr or Cr word, in a column of its own."""
    (line,) = lines(read_csv(row + "\n", type_rule("D", "C", sign="flip")))
    assert (str(line.amount), str(line.statement_amount)) == expected


def test_a_balance_cells_dr_is_its_label_under_a_flip() -> None:
    """@regression-guard: a Balance cell's Dr labels the balance (an overdraft), never a transaction's side; only
    `balance_sign` turns it."""
    balance = {**FLIP_ONE, "columns": {"date": 1, "amount": 2, "payee": 3, "balance": 4}}
    (line,) = lines(read_csv("2026-03-02,10.00,SHOP,75.00 Dr\n", balance))
    assert (line.amount, line.balance) == (Decimal("-10.00"), Decimal("-75.00"))
