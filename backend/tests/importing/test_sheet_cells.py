"""A sheet's cells as the text the tabular reader reads, and the sheet's table (`app.importing.core.sheet_rows`;
A-import slice I2, IR9; S0296).

A typed cell is a fact the file states, so it is read as what it is, never as the sheet happens to show it: a number
from its digits at Excel's 15 significant digits (INV-06: never a float), at the scale its number format shows, in
the rule's decimal mark; a date cell as its day, written in the rule's own `date_format` so the reader reads it back
to that day. v0.3 read every cell as the sheet showed it (SheetJS `raw: false`), the characterisation in the journal.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.domain.parse import DateFormat, date_format, parse_amount, parse_date, write_date
from app.importing.core.buckets import UnreadableFile
from app.importing.core.sheet_rows import (
    MAX_CELL,
    MAX_COLUMNS,
    MAX_ROWS,
    Extent,
    cell_text,
    decimals_shown,
    extent,
    table,
)
from app.importing.rules.model import RuleRead, TabularRule, read_rule

pytestmark = pytest.mark.cap("CAP-IMP-XLS")


def rule(**keys: object) -> TabularRule:
    read = read_rule({"name": "Sheet", "columns": {"date": 1, "amount": 2}, **keys})
    assert isinstance(read, RuleRead), read
    return read.rule


DOT = rule(date_format="%d-%m-%Y")
COMMA = rule(date_format="%d-%m-%Y", decimal_separator=",")


# --- numbers --------------------------------------------------------------------------------------------------------

NUMBERS = [
    # (value, number format, text under a "." rule, text under a "," rule)
    (1234.5, "General", "1234.5", "1234,5"),
    (1234.5, "#,##0.00", "1234.50", "1234,50"),
    (-1234.5, "#,##0.00;(#,##0.00)", "-1234.50", "-1234,50"),
    (-5, "#,##0.00;[Red]-#,##0.00", "-5.00", "-5,00"),
    (0.1 + 0.2, "0.00", "0.30", "0,30"),  # float noise past the 15th digit is not the bank's
    (2.9999999999999996, "0.00", "3.00", "3,00"),
    (1234.567, "0.00", "1234.567", "1234,567"),  # more decimals than shown: the cell's value, never rounded
    (7, "0.00", "7.00", "7,00"),
    (1000, "General", "1000", "1000"),
    (12345678.9, "#,##0.00", "12345678.90", "12345678,90"),
    (1234567890123456789, "General", "1234567890123456789", "1234567890123456789"),  # a whole number stays exact
    (1e-07, "General", "0.0000001", "0,0000001"),
    (1.2345678901234567e20, "General", "123456789012346000000", "123456789012346000000"),
    (0.05, "0%", "0.05", "0,05"),  # a percent shows 5%; the cell holds 0.05
    (123456.0, "0.00E+00", "123456", "123456"),  # scientific shows 1.23E+05; the cell holds every digit
    (99.5, '"Rs" #,##0.00', "99.50", "99,50"),
    (99.5, "[$\N{INDIAN RUPEE SIGN}-4009] #,##0.00", "99.50", "99,50"),
    (-0.0, "0.00", "0.00", "0,00"),  # a zero is never negative
    (0, "General", "0", "0"),
    (125000, "##,##,##0.00", "125000.00", "125000,00"),
    (101, "000000", "000101", "000101"),  # a zero-padded whole number (a cheque number)
    (101.5, "000000", "101.5", "101,5"),  # not whole: not padded
    (1234567, "000000", "1234567", "1234567"),
    (-42, "000000", "-000042", "-000042"),
]


@pytest.mark.parametrize(("value", "fmt", "dot", "comma"), NUMBERS)
def test_a_number_cell_is_its_digits_at_the_scale_its_format_shows(
    value: float, fmt: str, dot: str, comma: str
) -> None:
    assert cell_text(value, fmt, DOT) == dot
    assert cell_text(value, fmt, COMMA) == comma


@pytest.mark.parametrize(("value", "fmt", "dot", "comma"), NUMBERS)
def test_a_number_cell_reads_back_exactly_under_the_rules_mark(value: float, fmt: str, dot: str, comma: str) -> None:
    del comma
    expected = Decimal(dot)
    for r in (DOT, COMMA):
        read = parse_amount(cell_text(value, fmt, r), r.decimal_mark)
        assert read == expected
        assert isinstance(read, Decimal)
        assert read.as_tuple().exponent == expected.as_tuple().exponent  # the written scale (INV-06)


@pytest.mark.parametrize("value", [float("inf"), float("-inf"), float("nan")])
def test_infinity_and_nan_are_not_numbers(value: float) -> None:
    text = cell_text(value, "0.00", DOT)
    assert not isinstance(parse_amount(text, "."), Decimal)


@given(st.decimals(min_value=-(10**12), max_value=10**12, places=2, allow_nan=False, allow_infinity=False))
def test_any_two_decimal_amount_a_sheet_stores_as_a_float_reads_back_exactly(amount: Decimal) -> None:
    stored = float(str(amount))  # how XLSX and XLS store a number cell
    read = parse_amount(cell_text(stored, "#,##0.00", DOT), ".")
    assert read == amount
    assert isinstance(read, Decimal)
    assert read.as_tuple().exponent == -2


DECIMALS = [
    ("General", None),
    ("@", None),
    ("0", 0),
    ("0.00", 2),
    ("#,##0.000", 3),
    ("#,##0.00;(#,##0.00)", 2),
    ("#,##0.0;[Red]-#,##0.00", 1),  # the first section decides
    ('"Rs." #,##0.00', 2),  # a dot inside quoted text is text
    ("[$Rs.-4009] #,##0.00", 2),  # a dot inside brackets is text
    ("\\.0#,##0", 0),  # an escaped dot is text
    ("0.00_);(0.00)", 2),
    ("0.0??", 1),  # only the fixed zeros: `?` and `#` show a digit only when there is one
    ("0.##", 0),
    ("0%", None),
    ("0.00%", None),
    ("0.00E+00", None),
    ("# ?/?", None),
    ("", None),
]


@pytest.mark.parametrize(("fmt", "shown"), DECIMALS)
def test_the_decimals_a_number_format_shows(fmt: str, shown: int | None) -> None:
    assert decimals_shown(fmt) == shown


# --- dates ------------------------------------------------------------------------------------------------------------

FORMATS = ["%d-%m-%Y", "%m/%d/%Y", "%Y%m%d", "%d/%b/%Y", "%d %B %Y", "%d.%m.%y", "%Y-%m-%d %H:%M:%S", "%d-%m-%Y %H:%M"]


@pytest.mark.parametrize("fmt", FORMATS)
@pytest.mark.parametrize(
    "cell",
    [date(2026, 3, 2), datetime(2026, 3, 2), datetime(2026, 3, 2, 10, 22, 5), date(1999, 12, 31)],  # noqa: DTZ001
)
def test_a_date_cell_is_written_in_the_rules_format_and_reads_back_to_its_day(fmt: str, cell: date) -> None:
    r = rule(date_format=fmt)
    text = cell_text(cell, "dd-mm-yyyy", r)
    expected = date(cell.year, cell.month, cell.day)
    assert parse_date(text, r.date_format) == expected


def test_a_date_cell_is_read_whatever_format_the_sheet_shows_it_in() -> None:
    for shown in ("dd-mm-yyyy", "m/d/yy", "dd-mmm-yyyy", "yyyy-mm-dd", "General"):
        assert cell_text(date(2026, 3, 3), shown, DOT) == "03-03-2026"


def test_a_time_in_the_cell_is_written_when_the_format_names_it() -> None:
    r = rule(date_format="%d-%m-%Y %H:%M")
    cell = datetime(2026, 3, 10, 10, 22)  # noqa: DTZ001 (a cell's wall time has no zone)
    assert cell_text(cell, "dd-mm-yyyy hh:mm", r) == "10-03-2026 10:22"


def test_a_date_the_rules_two_digit_year_cannot_write_is_written_as_iso_so_it_is_listed() -> None:
    r = rule(date_format="%d.%m.%y")  # %y writes 1970-2069 only
    for cell in (date(1965, 5, 1), date(2070, 1, 1)):
        text = cell_text(cell, "dd.mm.yy", r)
        assert text == cell.isoformat()
        assert not isinstance(parse_date(text, r.date_format), date)


@given(st.dates(min_value=date(1, 1, 1), max_value=date(9999, 12, 31)), st.sampled_from(FORMATS))
def test_write_date_round_trips_or_says_it_cannot(day: date, fmt: str) -> None:
    f = date_format(fmt)
    assert isinstance(f, DateFormat)
    text = write_date(day, f)
    if text is None:
        assert "%y" in fmt
        assert not 1970 <= day.year <= 2069
    else:
        assert parse_date(text, f) == day


# --- the other kinds -------------------------------------------------------------------------------------------------


def test_other_cells_are_text() -> None:
    assert cell_text(True, "General", DOT) == "TRUE"
    assert cell_text(False, "General", DOT) == "FALSE"
    assert cell_text("#N/A", "General", DOT) == "#N/A"
    assert cell_text(None, "General", DOT) == ""
    assert cell_text("  UPI/123 SHOP  ", "General", DOT) == "  UPI/123 SHOP  "  # text as written
    assert cell_text("1,25,000.00", "@", DOT) == "1,25,000.00"
    assert cell_text(time(10, 22), "hh:mm", DOT) == "10:22:00"
    assert cell_text(timedelta(hours=1, minutes=5), "[h]:mm", DOT) == "1:05:00"


def test_a_number_in_the_date_column_is_not_a_date() -> None:
    assert not isinstance(parse_date(cell_text(46090, "General", DOT), DOT.date_format), date)


def test_a_date_in_an_amount_column_is_not_an_amount() -> None:
    assert not isinstance(parse_amount(cell_text(date(2026, 3, 2), "dd-mm-yyyy", DOT), "."), Decimal)


# --- the table --------------------------------------------------------------------------------------------------------


def test_the_table_starts_at_its_first_row_and_column_holding_a_value_and_ends_at_its_last_row() -> None:
    sheet = [
        (),
        ("", ""),
        ("", "Date", "Amount"),
        ("", "02-03-2026", "-1.00", "", " "),
        (),
        ("", "", "note"),
        ("", "", ""),
        (),
    ]
    ext = extent(sheet)
    assert ext == Extent(first_row=3, last_row=6, first_column=2)
    assert list(table(sheet, ext, None)) == [("Date", "Amount"), ("02-03-2026", "-1.00"), (), ("", "note")]


def test_rows_are_padded_to_the_rules_column_count_and_a_wider_row_is_kept_whole() -> None:
    sheet = [("Date", "Amount", "Memo"), ("02-03-2026", "-1.00"), ("03-03-2026", "-2.00", "", "", "stray")]
    ext = extent(sheet)
    assert list(table(sheet, ext, 3)) == [
        ("Date", "Amount", "Memo"),
        ("02-03-2026", "-1.00", ""),
        ("03-03-2026", "-2.00", "", "", "stray"),  # listed by the reader for its width
    ]


def test_a_sheet_holding_no_value_has_no_table() -> None:
    sheet: list[tuple[str, ...]] = [(), ("", " "), ()]
    assert extent(sheet) is None
    assert list(table(sheet, None, 4)) == []


def test_a_row_or_column_or_cell_beyond_what_a_spreadsheet_allows_makes_the_file_unreadable() -> None:
    with pytest.raises(UnreadableFile):
        extent(() for _ in range(MAX_ROWS + 1))
    assert extent(() for _ in range(MAX_ROWS)) is None  # the last row a spreadsheet has is fine
    with pytest.raises(UnreadableFile):
        extent([("",) * MAX_COLUMNS + ("x",)])
    assert extent([("",) * (MAX_COLUMNS - 1) + ("x",)]) == Extent(1, 1, MAX_COLUMNS)
    with pytest.raises(UnreadableFile):
        extent([("x" * (MAX_CELL + 1),)])
    assert extent([("x" * MAX_CELL,)]) == Extent(1, 1, 1)
    with pytest.raises(UnreadableFile) as refused:
        list(table([("x" * (MAX_CELL + 1),)], Extent(1, 1, 1), None))
    assert "x" not in refused.value.message  # a refusal quotes nothing of the file


def test_a_value_outside_the_table_in_a_later_pass_makes_the_file_unreadable_never_a_dropped_row() -> None:
    """The file changed between passes: every pass re-checks the table's extent, so no row is dropped silently."""
    where = Extent(first_row=2, last_row=3, first_column=2)
    for rows in (
        [("x",), ("", "a"), ("", "b")],  # a value above the table
        [(), ("", "a"), ("", "b"), ("", "c")],  # below it
        [(), ("", "a"), ("b", "c")],  # left of it
    ):
        with pytest.raises(UnreadableFile, match="changed while it was read"):
            list(table(rows, where, None))
    assert list(table([(), ("", "a"), ("", "b"), ("", " ")], where, None)) == [("a",), ("b",)]
    with pytest.raises(UnreadableFile, match="changed while it was read"):
        list(table([("x",)], None, None))
