"""A sheet's cells as the text the tabular reader reads, and the sheet's table (`app.importing.core.sheet_rows`;
A-import slice I2, IR9, IR13; S0296).

A typed cell is a fact the file states, so it is read as what it is, never as the sheet happens to show it: a number
from its own digits (the cell's text, never a float) at Excel's 15 significant digits, at the scale its number format
shows, in the rule's decimal mark; a date cell as its day, written in the rule's own `date_format` so the reader reads
it back to that day. v0.3 read every cell as the sheet showed it (SheetJS `raw: false`), the characterisation in the
journal. The table is counted from the sheet's stated range, as v0.3 counted it (fix round 1, V2).
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.domain.parse import DateFormat, Unreadable, date_format, parse_amount, parse_date, write_date
from app.importing.core.buckets import UnreadableFile
from app.importing.core.rows import GridRow
from app.importing.core.sheet_rows import (
    FORMAT_SIDE_UNCHECKED,
    FORMULA_NOT_SAVED,
    MAX_CELL,
    MAX_COLUMNS,
    MAX_ROW_TEXT,
    MAX_ROWS,
    SIGN_SHOWN_DIFFERS,
    Range,
    SheetCell,
    SheetRow,
    cell_text,
    extent,
    is_date_format,
    number_format,
    number_value,
    parse_range,
    serial_datetime,
    shown_by_word,
    shown_scale,
    shown_sign,
    shows_unchecked_side,
    table,
)
from app.importing.rules.model import RuleRead, TabularRule, read_rule

pytestmark = pytest.mark.cap("CAP-IMP-XLS")


def rule(**keys: object) -> TabularRule:
    read = read_rule({"name": "Sheet", "columns": {"date": 1, "amount": 2}, **keys})
    assert isinstance(read, RuleRead), read
    return read.rule


DOT = rule(date_format="%d-%m-%Y")
COMMA = rule(date_format="%d-%m-%Y", decimal_separator=",", separator=";")


def num(text: str) -> Decimal:
    value = number_value(text)
    assert value is not None, text
    return value


# --- numbers --------------------------------------------------------------------------------------------------------

NUMBERS = [
    # (the cell's text as the file writes it, number format, text under a "." rule, text under a "," rule)
    ("1234.5", "General", "1234.5", "1234,5"),
    ("1234.5", "#,##0.00", "1234.50", "1234,50"),
    ("-1234.5", "#,##0.00;(#,##0.00)", "-1234.50", "-1234,50"),
    ("-5", "#,##0.00;[Red]-#,##0.00", "-5.00", "-5,00"),
    ("0.30000000000000004", "0.00", "0.30", "0,30"),  # Excel writes 17 digits; the 16th and 17th are not the bank's
    ("2.9999999999999996", "0.00", "3.00", "3,00"),
    ("1234.567", "0.00", "1234.57", "1234,57"),  # more decimals than shown: as shown, half up (owner; S0320)
    ("7", "0.00", "7.00", "7,00"),
    ("1000", "General", "1000", "1000"),
    ("12345678.9", "#,##0.00", "12345678.90", "12345678,90"),
    ("1234567890123456789", "General", "1234567890123456789", "1234567890123456789"),  # a whole number stays exact
    ("1E-7", "General", "0.0000001", "0,0000001"),
    ("1.2345678901234567E+20", "General", "123456789012346000000", "123456789012346000000"),
    ("0.05", "0%", "0.05", "0,05"),  # a percent shows 5%; the cell holds 0.05
    ("123456", "0.00E+00", "123456", "123456"),  # scientific shows 1.23E+05; the cell holds every digit
    ("99.5", '"Rs" #,##0.00', "99.50", "99,50"),
    ("99.5", "[$\N{INDIAN RUPEE SIGN}-4009] #,##0.00", "99.50", "99,50"),
    ("-0.0", "0.00", "0.00", "0,00"),  # a zero is never negative
    ("0", "General", "0", "0"),
    ("125000", "##,##,##0.00", "125000.00", "125000,00"),
    ("101", "000000", "000101", "000101"),  # a zero-padded whole number (a cheque number)
    ("101.5", "000000", "000102", "000102"),  # as the sheet shows it: rounded to a whole, then padded (S0320)
    ("1234567", "000000", "1234567", "1234567"),
    ("-42", "000000", "-000042", "-000042"),
]


@pytest.mark.parametrize(("value", "fmt", "dot", "comma"), NUMBERS)
def test_a_number_cell_is_its_digits_at_the_scale_its_format_shows(value: str, fmt: str, dot: str, comma: str) -> None:
    assert cell_text(num(value), fmt, DOT) == dot
    assert cell_text(num(value), fmt, COMMA) == comma


@pytest.mark.parametrize(("value", "fmt", "dot", "comma"), NUMBERS)
def test_a_number_cell_reads_back_exactly_under_the_rules_mark(value: str, fmt: str, dot: str, comma: str) -> None:
    del comma
    expected = Decimal(dot)
    for r in (DOT, COMMA):
        read = parse_amount(cell_text(num(value), fmt, r), r.decimal_mark)
        assert read == expected
        assert isinstance(read, Decimal)
        assert read.as_tuple().exponent == expected.as_tuple().exponent  # the written scale (INV-06)


@pytest.mark.parametrize(
    "text",
    [
        "1_000",
        "\N{ARABIC-INDIC DIGIT FIVE}\N{ARABIC-INDIC DIGIT ZERO}\N{ARABIC-INDIC DIGIT ZERO}",
        " 5",
        "5 ",
        "+5",
        "1,000",
        "1.2.3",
        "",
        "NaN",
        "inf",
        "0x10",
        "1e",
        "-",
    ],
)
def test_a_numeric_cells_text_that_excel_would_not_write_is_no_number(text: str) -> None:
    """RT-9: Python's `int` and `float` take `1_000` and other scripts' digits; a cell's number is ASCII digits only."""
    assert number_value(text) is None


@given(st.decimals(min_value=-(10**12), max_value=10**12, places=2, allow_nan=False, allow_infinity=False))
def test_any_two_decimal_amount_excel_writes_reads_back_exactly(amount: Decimal) -> None:
    written = repr(float(str(amount)))  # Excel writes the float it stores, at up to 17 digits
    read = parse_amount(cell_text(num(written), "#,##0.00", DOT), ".")
    assert read == amount
    assert isinstance(read, Decimal)
    assert read.as_tuple().exponent == -2


SCALES = [
    # (format, value, (the decimals the value's section always shows, the most it shows), or None: no stated scale)
    ("General", "1", None),
    ("@", "1", None),
    ("0", "1", (0, 0)),
    ("0.00", "1", (2, 2)),
    ("#,##0.000", "1", (3, 3)),
    ("#,##0.00;(#,##0.00)", "1", (2, 2)),
    ("#,##0.0;[Red]-#,##0.00", "1", (1, 1)),  # a positive value takes the first section
    ("#,##0.0;[Red]-#,##0.00", "-1", (2, 2)),  # a negative value its own (S0320)
    ("#,##0.0", "-1", (1, 1)),  # one section: a negative value takes it too
    ("0.00;;0.00", "-1", None),  # an empty negative section shows no digit: the value is hidden (IR13 c)
    ('0.00;"overdrawn"', "-1", None),  # text only: no digit shown
    ("0.00;(0.00);\\-", "0", (2, 2)),  # a zero keeps the first section's scale (S0320 decision)
    ('"Rs." #,##0.00', "1", (2, 2)),  # a dot inside quoted text is text
    ("[$Rs.-4009] #,##0.00", "1", (2, 2)),  # a dot inside brackets is text
    ("\\.0#,##0", "1", (0, 0)),  # an escaped dot is text
    ("0.00_);(0.00)", "1", (2, 2)),
    ("0.0??", "1", (1, 3)),  # `?` and `#` show a digit only when there is one: fixed zeros, then the most
    ("0.##", "1", (0, 2)),
    ("0.0#,", "1", (1, 2)),  # a digit group mark after the digits is no digit
    ("[>=10000000]##\\,##\\,##\\,##0.00;[>=100000]##\\,##\\,##0.00;##,##0.00", "1", (2, 2)),  # sections agree
    ("[>=1000]0;0.00", "1", None),  # conditions whose sections disagree: not judged (IR13)
    ("0%", "1", None),
    ("0.00%", "1", None),
    ("0.00E+00", "1", None),
    ("# ?/?", "1", None),
    ("", "1", None),
]


@pytest.mark.parametrize(("fmt", "value", "scale"), SCALES)
def test_the_scale_a_number_formats_section_shows(fmt: str, value: str, scale: tuple[int, int] | None) -> None:
    assert shown_scale(fmt, num(value)) == scale


SHOWN = [
    # (the cell's text as the file writes it, number format, the text read under a "." rule): as the sheet shows it,
    # half up (away from zero) as Excel shows it (owner, 2026-12-12: "What the sheet shows (Recommended)"; S0320)
    ("312.416666666667", "0.00", "312.42"),  # a formula's interest: the bank prints 312.42
    ("312.41666666666669", "#,##0.00", "312.42"),  # as Excel writes its double, 17 digits
    ("1.0049999999999999", "0.00", "1.01"),  # Excel's 1.005: 15 significant digits first, then half up
    ("0.125", "0.00", "0.13"),
    ("-0.125", "0.00", "-0.13"),  # away from zero
    ("0.115", "0.00", "0.12"),  # half up, never half even (0.12 either way here)
    ("0.145", "0.00", "0.15"),  # half even would give 0.14
    ("2.5", "0", "3"),
    ("-2.5", "#,##0", "-3"),
    ("1234.567", "#,##0", "1235"),
    ("-1.23456", "0.00;(0.000)", "-1.235"),  # the negative section's scale
    ("-1.23456", "0.000;(0.00)", "-1.23"),
    ("1.23456", "0.000;(0.00)", "1.235"),
    ("-5", "0.0;(0.00)", "-5.00"),  # and its padding
    ("1234.567", "0.0#", "1234.57"),
    ("1234.501", "0.0#", "1234.5"),  # a `#` drops a trailing zero: the sheet shows 1234.5
    ("1234.5", "0.0#", "1234.5"),
    ("1234.5", "0.##", "1234.5"),
    ("1234.996", "0.##", "1235"),  # Excel shows `1235.`; the amount is 1235
    ("99.999", "0.0??", "99.999"),
    ("99.9999", "0.0??", "100.0"),
    ("-0.004", "0.00", "0.00"),  # rounds to zero: a zero is never negative
    ("-0.004", "0.00;(0.00)", "0.00"),
    ("0.004", "0", "0"),
    ("1234567.891", "[>=10000000]##\\,##\\,##\\,##0.00;[>=100000]##\\,##\\,##0.00;##,##0.00", "1234567.89"),
    ("500.555", '#,##0.00" Dr";#,##0.00" Cr"', "500.56"),
    ("-500.555", '#,##0.00" Dr";#,##0.00" Cr"', "-500.56"),
    ("5E-324", "0.00", "0.00"),
    ("123456789012.345", "0.00", "123456789012.35"),  # 15 significant digits, then half up
    ("1234.5678", "0." + "0" * 253, "1234.5678" + "0" * 249),  # more decimals shown than held: padded, as before
]


@pytest.mark.parametrize(("value", "fmt", "dot"), SHOWN)
def test_a_number_cell_with_more_decimals_than_shown_reads_as_the_sheet_shows_it(
    value: str, fmt: str, dot: str
) -> None:
    assert cell_text(num(value), fmt, DOT) == dot
    assert cell_text(num(value), fmt, COMMA) == dot.replace(".", ",")


UNSCALED = [
    # @regression-guard: a format that states no scale keeps the value, at 15 significant digits (IR13)
    ("312.416666666667", "General", "312.416666666667"),  # General's digits follow the column's width
    ("0.05125", "0.00%", "0.05125"),  # a percent shows 5.13%; the cell holds 0.05125
    ("123456.789", "0.00E+00", "123456.789"),
    ("1.375", "# ?/?", "1.375"),
    ("-312.416666666667", "0.00;;0.00", "-312.416666666667"),  # hidden (IR13 c)
    ("-312.416666666667", "0.00;(-)", "-312.416666666667"),  # a section of marks with no digit hides it too
    ("312.416666666667", "[>=1000]0;0.00", "312.416666666667"),  # sections disagree (IR13)
    ("312.416666666667", "@", "312.416666666667"),
]


@pytest.mark.parametrize(("value", "fmt", "dot"), UNSCALED)
def test_a_number_under_a_format_with_no_stated_scale_keeps_its_value(value: str, fmt: str, dot: str) -> None:
    """@regression-guard"""
    assert cell_text(num(value), fmt, DOT) == dot


@given(
    st.decimals(min_value=-(10**12), max_value=10**12, places=6, allow_nan=False, allow_infinity=False),
    st.sampled_from(["0.00", "#,##0.00", "#,##0.00;(#,##0.00)", '#,##0.00" Dr";#,##0.00" Cr"']),
)
def test_any_amount_under_a_two_decimal_format_reads_half_up_to_two_decimals(amount: Decimal, fmt: str) -> None:
    written = repr(float(str(amount)))  # the double Excel stores, at up to 17 digits
    held = num(written)
    expected = held.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    read = parse_amount(cell_text(held, fmt, DOT), ".")
    assert read == (expected if expected != 0 else abs(expected))
    assert isinstance(read, Decimal)
    assert read.as_tuple().exponent == -2


SIGNS = [
    # (format, value, the sign the format shows, or None)
    ("(#,##0.00);#,##0.00", "500", -1),  # RT-5: a positive value in parentheses
    ('#,##0.00" Dr";#,##0.00" Cr"', "500", -1),
    ('#,##0.00" Dr";#,##0.00" Cr"', "-500", 1),
    ("-#,##0.00;#,##0.00", "500", -1),
    ("#,##0.00\\ \\D\\r", "500", -1),  # an escaped Dr
    ("+#,##0.00;-#,##0.00", "-500", -1),
    ("#,##0.00;#,##0.00", "-500", None),  # the format hides the sign: none shown (IR13 c)
    ("#,##0.00", "-500", -1),  # one section: Excel writes the minus itself
    ("#,##0.00", "500", None),
    ('#,##0.00" Cr";#,##0.00" Dr"', "500", 1),
    ("#,##0.00;(#,##0.00)", "-500", -1),
    ('_(* #,##0.00_);_(* (#,##0.00);_(* "-"??_);_(@_)', "500", None),  # accounting: spacing pairs, no sign
    ('_(* #,##0.00_);_(* (#,##0.00);_(* "-"??_);_(@_)', "-500", -1),
    ("[>=100000]##\\,##\\,##0.00;##,##0.00", "500", None),  # conditions: not judged
    ("[<0](#,##0.00);#,##0.00", "500", None),  # a positive value takes the second section here: not judged
    ("0.00", "0", None),
    ('#,##0.00" Dr Cr"', "500", None),  # both: cannot be judged
    ('"Crate" #,##0.00', "500", None),  # a word holding "cr" is no Cr
]


@pytest.mark.parametrize(("fmt", "value", "sign"), SIGNS)
def test_the_sign_a_format_shows(fmt: str, value: str, sign: int | None) -> None:
    assert shown_sign(fmt, num(value)) == sign


@pytest.mark.parametrize(
    ("fmt", "value", "word"),
    [
        ('#,##0.00" Dr";#,##0.00" Cr"', "500", True),  # a side named
        ('#,##0.00" Dr";#,##0.00" Cr"', "-500", True),
        ('#,##0.00 "Debit";#,##0.00 "Credit"', "500", True),
        ("#,##0.00\\ \\D\\r", "500", True),  # an escaped Dr
        ("(#,##0.00);#,##0.00", "500", False),  # parentheses: the number's sign
        ("#,##0.00;(#,##0.00)", "-500", False),
        ("#,##0.00", "-500", False),  # one section: Excel's own minus
        ("+#,##0.00;-#,##0.00", "500", False),
        ('(#,##0.00) "Dr"', "500", False),  # a sign and a word: the sign is shown, so not a word alone
        ('#,##0.00 "Cr"', "-500", False),  # one section: the minus, whatever the word
        ("#,##0.00", "500", False),  # nothing shown
        ("#,##0.00;#,##0.00", "-500", False),
    ],
)
def test_whether_a_format_names_a_side_by_a_word_alone(fmt: str, value: str, word: bool) -> None:
    """R4-2: a debit or credit word alone names a side; a minus, plus or parentheses is the number's own sign."""
    assert shown_by_word(fmt, num(value)) is word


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


SERIALS = [
    # (serial, 1904 epoch, the wall date and time)
    ("46083", False, datetime(2026, 3, 2)),  # noqa: DTZ001
    ("46083.5", False, datetime(2026, 3, 2, 12)),  # noqa: DTZ001
    ("46082.9999999954", False, datetime(2026, 3, 1, 23, 59, 59)),  # noqa: DTZ001 (RT-11: stays on its own day)
    ("1", False, datetime(1900, 1, 1)),  # noqa: DTZ001
    ("59", False, datetime(1900, 2, 28)),  # noqa: DTZ001
    ("61", False, datetime(1900, 3, 1)),  # noqa: DTZ001
    ("44621", True, datetime(2026, 3, 2)),  # noqa: DTZ001 (V5: the 1904 epoch)
    ("0", True, datetime(1904, 1, 1)),  # noqa: DTZ001
    ("2958465", False, datetime(9999, 12, 31)),  # noqa: DTZ001
]


@pytest.mark.parametrize(("serial", "epoch1904", "expected"), SERIALS)
def test_a_serial_is_read_on_the_workbooks_epoch(serial: str, epoch1904: bool, expected: datetime) -> None:
    assert serial_datetime(num(serial), epoch1904) == expected


@pytest.mark.parametrize(
    ("serial", "epoch1904"),
    [("0", False), ("0.5", False), ("60", False), ("60.5", False), ("-1", True), ("2958466", False)],
)
def test_a_serial_that_names_no_day_is_none(serial: str, epoch1904: bool) -> None:
    assert serial_datetime(num(serial), epoch1904) is None


@pytest.mark.parametrize(
    ("fmt", "is_date"),
    [
        ("dd-mm-yyyy", True),
        ("m/d/yy", True),
        ("h:mm", True),
        ("[h]:mm:ss", True),
        ("[h]", True),  # an elapsed time alone
        ('yyyy"年"m"月"', True),
        ("General", False),
        ("0.00", False),
        ('#,##0.00" Dr"', False),  # quoted letters are text
        ("#,##0.00\\ \\D\\r", False),  # escaped letters are text
        ("[$-409]#,##0.00", False),
        ("[Red]0.00", False),
        ("0.00E+00", False),
    ],
)
def test_a_date_format_is_told_by_its_letters_outside_text(fmt: str, is_date: bool) -> None:
    assert is_date_format(fmt) is is_date


# --- the other kinds -------------------------------------------------------------------------------------------------


def test_other_cells_are_text() -> None:
    assert cell_text(True, "General", DOT) == "TRUE"
    assert cell_text(False, "General", DOT) == "FALSE"
    assert cell_text("#N/A", "General", DOT) == "#N/A"
    assert cell_text(None, "General", DOT) == ""
    assert cell_text("  UPI/123 SHOP  ", "General", DOT) == "  UPI/123 SHOP  "  # text as written
    assert cell_text("1,25,000.00", "@", DOT) == "1,25,000.00"


def test_a_number_in_the_date_column_is_not_a_date() -> None:
    assert not isinstance(parse_date(cell_text(num("46090"), "General", DOT), DOT.date_format), date)


def test_a_date_in_an_amount_column_is_not_an_amount() -> None:
    assert not isinstance(parse_amount(cell_text(date(2026, 3, 2), "dd-mm-yyyy", DOT), "."), Decimal)


# --- the table --------------------------------------------------------------------------------------------------------


def c(column: int, text: str, fault: Unreadable | None = None) -> SheetCell:
    return SheetCell(column, text, fault)


def test_parse_range() -> None:
    assert parse_range("A1:G49") == Range(1, 1, 49, 7)
    assert parse_range("$B$3:$E$6") == Range(3, 2, 6, 5)
    assert parse_range("b3:e6") == Range(3, 2, 6, 5)
    for unread in ("A1", "C3:A1", "junk", "", "A0:B2", "A1:B"):
        assert parse_range(unread) is None, unread  # one cell, backwards, unreadable: counted from the values
    with pytest.raises(UnreadableFile):
        parse_range("A1:XFE2")


def test_the_table_is_the_stated_range_as_v03_counted_it() -> None:
    """V2: a stated range from column A (formatted empty cells, as Excel keeps them), values from B: column 1 is A."""
    rows: list[SheetRow] = [(1, [c(2, "Date"), c(3, "Amount")]), (2, [c(2, "02-03-2026"), c(3, "-1.00")])]
    stated = Range(1, 1, 4, 3)
    assert extent(rows, stated) == stated
    assert list(table(rows, stated, rule(column_count=3))) == [
        GridRow(("", "Date", "Amount")),
        GridRow(("", "02-03-2026", "-1.00")),
        GridRow(("", "", "")),  # the stated range's blank last rows, as v0.3 counted them
        GridRow(("", "", "")),
    ]


@pytest.mark.parametrize(
    "outside",
    [(5, [c(2, "late")]), (2, [c(2, "a"), c(5, "right")]), (2, [c(1, "left"), c(2, "a")]), (1, [c(2, "above")])],
    ids=["below", "right", "left", "above"],
)
def test_a_value_outside_the_stated_range_makes_the_file_unreadable(outside: SheetRow) -> None:
    """SheetJS dropped such a value silently, and reading it would move what the rule counts (V2)."""
    stated = Range(2, 2, 3, 3)
    rows = sorted({2: (2, [c(2, "a")]), outside[0]: outside}.values(), key=lambda row: row[0])
    with pytest.raises(UnreadableFile, match="outside the range it states"):
        extent(rows, stated)


def test_without_a_stated_range_the_table_runs_from_its_first_value_to_its_last_row() -> None:
    rows: list[SheetRow] = [
        (2, [c(1, "")]),
        (3, [c(2, "Date"), c(3, "Amount")]),
        (4, [c(2, "02-03-2026"), c(3, "-1.00"), c(5, " ")]),
        (6, [c(3, "note")]),
        (8, [c(1, "  ")]),
    ]
    where = extent(rows, None)
    assert where == Range(3, 2, 6, 3)
    assert list(table(rows, where, rule())) == [
        GridRow(("Date", "Amount")),
        GridRow(("02-03-2026", "-1.00")),
        GridRow(()),
        GridRow(("", "note")),
    ]


def test_rows_are_padded_to_the_rules_column_count_and_a_wider_row_is_kept_whole() -> None:
    rows: list[SheetRow] = [
        (1, [c(1, "Date"), c(2, "Amount"), c(3, "Memo")]),
        (2, [c(1, "02-03-2026"), c(2, "-1.00")]),
        (3, [c(1, "03-03-2026"), c(2, "-2.00"), c(5, "stray")]),
    ]
    where = extent(rows, None)
    assert [row.cells for row in table(rows, where, rule(column_count=3))] == [
        ("Date", "Amount", "Memo"),
        ("02-03-2026", "-1.00", ""),
        ("03-03-2026", "-2.00", "", "", "stray"),  # listed by the reader for its width
    ]


def test_an_empty_cell_far_right_is_no_cell() -> None:
    """RT-3: an empty `<c>` at XFD is not a value, so no row is padded up to it."""
    rows: list[SheetRow] = [(1, [c(1, "02-03-2026"), c(2, "-1.00"), c(MAX_COLUMNS, "")])]
    where = extent(rows, None)
    assert where == Range(1, 1, 1, 2)
    assert [row.cells for row in table(rows, where, rule())] == [("02-03-2026", "-1.00")]


def test_faults_reach_the_reader_only_in_the_columns_it_reads_as_a_date_or_money() -> None:
    r = rule(columns={"date": 1, "amount": 2, "payee": 3, "balance": 4}, column_count=5)
    rows: list[SheetRow] = [
        (
            1,
            [c(1, "02-03-2026"), c(2, "", FORMULA_NOT_SAVED), c(3, "", FORMULA_NOT_SAVED), c(5, "", FORMULA_NOT_SAVED)],
        ),
        (2, [c(1, "03-03-2026"), c(2, "-1.00"), c(4, "99.00", SIGN_SHOWN_DIFFERS)]),
    ]
    out = list(table(rows, extent(rows, None), r))
    assert out[0].faults == ((2, FORMULA_NOT_SAVED),)  # the payee's and an unread column's are not the reader's
    assert out[1].faults == ((4, SIGN_SHOWN_DIFFERS),)


def test_a_sheet_holding_no_value_has_no_table() -> None:
    rows: list[SheetRow] = [(1, []), (2, [c(1, " ")])]
    assert extent(rows, None) is None
    assert list(table(rows, None, rule(column_count=4))) == []


def test_a_row_or_column_or_cell_beyond_what_a_spreadsheet_allows_makes_the_file_unreadable() -> None:
    with pytest.raises(UnreadableFile):
        extent([(MAX_ROWS + 1, [c(1, "x")])], None)
    assert extent([(MAX_ROWS, [c(1, "x")])], None) == Range(MAX_ROWS, 1, MAX_ROWS, 1)
    with pytest.raises(UnreadableFile):
        extent([(1, [c(MAX_COLUMNS + 1, "x")])], None)
    assert extent([(1, [c(MAX_COLUMNS, "x")])], None) == Range(1, MAX_COLUMNS, 1, MAX_COLUMNS)
    with pytest.raises(UnreadableFile):
        extent([(1, [c(1, "x" * (MAX_CELL + 1))])], None)
    assert extent([(1, [c(1, "x" * MAX_CELL)])], None) == Range(1, 1, 1, 1)
    with pytest.raises(UnreadableFile) as refused:
        list(table([(1, [c(1, "x" * (MAX_CELL + 1))])], Range(1, 1, 1, 1), rule()))
    assert "x" not in refused.value.message  # a refusal quotes nothing of the file


def test_a_row_holding_more_text_than_any_statement_row_makes_the_file_unreadable() -> None:
    """RT-1: 16,384 references to one long shared string would cost each pass 537 million characters."""
    long = "y" * MAX_CELL
    cells = [c(n, long) for n in range(1, MAX_ROW_TEXT // MAX_CELL + 2)]
    with pytest.raises(UnreadableFile, match="131,072"):
        extent([(1, cells)], None)
    fits = [c(n, long) for n in range(1, MAX_ROW_TEXT // MAX_CELL + 1)]
    assert extent([(1, fits)], None) is not None


@pytest.mark.parametrize(
    "rows",
    [
        [(2, [c(1, "a")]), (1, [c(1, "b")])],
        [(1, [c(1, "a")]), (1, [c(2, "b")])],
        [(1, [c(2, "a"), c(1, "b")])],
        [(1, [c(1, "a"), c(1, "b")])],
    ],
    ids=["rows-out-of-order", "row-repeated", "cells-out-of-order", "cell-repeated"],
)
def test_rows_or_cells_out_of_order_or_repeated_make_the_file_unreadable(rows: list[SheetRow]) -> None:
    with pytest.raises(UnreadableFile, match="out of order"):
        extent(rows, None)


def test_a_value_outside_the_table_in_a_later_pass_makes_the_file_unreadable_never_a_dropped_row() -> None:
    """The file changed between passes: every pass re-checks the table's extent, so no row is dropped silently."""
    where = Range(2, 2, 3, 2)
    for rows in (
        [(1, [c(1, "x")]), (2, [c(2, "a")]), (3, [c(2, "b")])],  # above the table
        [(2, [c(2, "a")]), (3, [c(2, "b")]), (4, [c(2, "c")])],  # below it
        [(2, [c(2, "a")]), (3, [c(1, "b"), c(2, "c")])],  # left of it
    ):
        with pytest.raises(UnreadableFile, match="changed while it was read"):
            list(table(rows, where, rule()))
    assert [row.cells for row in table([(2, [c(2, "a")]), (3, [c(2, "b")]), (4, [c(2, " ")])], where, rule())] == [
        ("a",),
        ("b",),
    ]
    with pytest.raises(UnreadableFile, match="changed while it was read"):
        list(table([(1, [c(1, "x")])], None, rule()))


# --- fix round 2 ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    ["1E+1000000", "-1E+1000000", "9.999999999999999E+999999", "1E+400", "1E+309", "1E-999999999", "1E-400", "9" * 310],
)
def test_a_number_beyond_a_doubles_range_is_no_number(text: str) -> None:
    """R2-2, R2-4: a stored cell is an IEEE double; past its range the text is no cell Excel wrote."""
    assert number_value(text) is None


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("1.7976931348623157E+308", "1.79769313486232E+308"),
        ("5E-324", "5E-324"),
        ("2.2250738585072014E-308", "2.22507385850720E-308"),
    ],
)
def test_a_number_at_a_doubles_edges_is_read(text: str, value: str) -> None:
    assert number_value(text) == Decimal(value)


def test_a_serial_far_past_any_day_names_none_at_once() -> None:
    assert serial_datetime(num("1E+300"), False) is None
    assert serial_datetime(num("2958466"), True) is None


@pytest.mark.parametrize(
    ("fmt", "value", "sign"),
    [
        ("\\(#,##0.00\\);#,##0.00", "500", -1),
        ('"("#,##0.00")";#,##0.00', "500", -1),
        ("\\-#,##0.00;#,##0.00", "500", -1),
        ('#,##0.00 "Debit";#,##0.00 "Credit"', "500", -1),
        ('#,##0.00 "Debit";#,##0.00 "Credit"', "-500", 1),
        ("_(* \\(#,##0.00\\);_(* #,##0.00_)", "500", -1),
        ("0.00E-00", "500", None),  # RT N13: the exponent's sign is no value sign
        ("0.00E+00", "-500", -1),
        ("#,##0.00*-", "500", None),  # a fill of dashes repeats a character to fill the cell: decoration, no sign
        ("#,##0.00_-", "500", None),  # a space the width of a minus
    ],
)
def test_the_sign_a_format_shows_as_excel_reads_it(fmt: str, value: str, sign: int | None) -> None:
    """RT N4: escaped, quoted and padded forms, as Excel stores its own codes."""
    assert shown_sign(fmt, num(value)) == sign


def test_a_number_formats_facts_are_worked_out_once() -> None:
    fmt = number_format('#,##0.00" Dr";#,##0.00" Cr"')
    assert (fmt.is_date, fmt.positive_scale, fmt.negative_scale) == (False, (2, 2), (2, 2))
    assert (fmt.positive_sign, fmt.negative_sign) == (-1, 1)
    assert (fmt.positive_word, fmt.negative_word) == (True, True)
    assert cell_text(num("1234.5"), fmt, DOT) == "1234.50"
    assert number_format("dd-mm-yyyy").is_date
    with pytest.raises(UnreadableFile, match="longer than 255"):
        number_format("0" * 256)
    assert number_format("0." + "0" * 253).positive_scale == (253, 253)


# --- fix round 3 ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "1E+9999999999999999999",
        "0E+9999999999999999999",
        "0E-9999999999999999999",
        "1.5E-99999999999999999999",
        "1E+1000",
        "9E+308",
        "1.8E+308",
        "1.7976931348623159E+308",
        "4E-324",
        "1E-325",
    ],
)
def test_a_number_past_a_doubles_exact_range_is_no_number(text: str) -> None:
    """RT3-1: an exponent past libmpdec's limit raised InvalidOperation; V3-8: the bound is a double's own range
    (largest 1.7976931348623157E+308, smallest 4.9406564584124654E-324), not the exponent 308."""
    assert number_value(text) is None


@pytest.mark.parametrize("text", ["1.7976931348623157E+308", "5E-324", "4.9406564584124654E-324", "0E+5", "-0E-5"])
def test_a_number_inside_a_doubles_range_is_read(text: str) -> None:
    assert number_value(text) is not None


# --- S0320 fix: never fewer decimals than the currency ------------------------------------------------------------

INR = rule(date_format="%d-%m-%Y", default_currency="INR")
KWD = rule(date_format="%d-%m-%Y", default_currency="KWD")
JPY = rule(date_format="%d-%m-%Y", default_currency="JPY")

FLOORED = [
    # (rule, the cell's text, number format, the money text): at the scale the sheet shows, but never fewer decimals
    # than the rule's currency has (owner, 2026-12-13: "Never fewer than the currency (Recommended)")
    (INR, "1234.5", "#,##0", "1234.50"),  # the sheet shows 1,235; the bank's paise are kept
    (INR, "1234.567", "#,##0", "1234.57"),  # rounded to the currency's two decimals
    (INR, "1234", "0", "1234.00"),
    (INR, "312.416666666667", "0.00", "312.42"),  # the format shows the currency's scale: as before
    (INR, "1234.501", "0.0#", "1234.50"),  # the `#` drops a zero the currency keeps
    (INR, "1234.5678", "0.000", "1234.568"),  # more than the currency: the sheet's scale
    (INR, "-1234.5", "#,##0;(#,##0)", "-1234.50"),
    (KWD, "1.5", "0.00", "1.500"),  # three decimals
    (KWD, "1.23456", "0.00", "1.235"),
    (JPY, "1234.5", "#,##0", "1235"),  # no decimals: as shown
    # no currency to take the decimals from: the sheet's scale when the format shows 2 decimals or more (owner,
    # 2026-12-12: "What the sheet shows"); below 2 the stored value, never rounded, still padded, so no paise are
    # lost (fix round 1, V2/F3; fix round 2, V2-1)
    (DOT, "1234.5", "#,##0", "1234.5"),  # a rule without a currency
    (DOT, "312.416666666667", "0.00", "312.42"),
    (DOT, "1234.567", "0.0#", "1234.57"),  # at most 2 shown: rounded to 2
    (DOT, "1234.5678", "0.000", "1234.568"),
    (DOT, "1234.567", "0.0", "1234.567"),  # 1 shown: the stored value
    (DOT, "-1234.567", "#,##0;(#,##0)", "-1234.567"),
    (DOT, "-1234.567", "#,##0;(#,##0.00)", "-1234.57"),  # the negative's own section shows 2
    (DOT, "-1234.567", "#,##0.00;(#,##0)", "-1234.567"),  # the negative's own section shows none
    (DOT, "1234.5", "#,##0.00", "1234.50"),  # padded to the sheet's fixed zeros, as before
    (rule(date_format="%d-%m-%Y", default_currency="XAU"), "1234.5", "#,##0", "1234.5"),  # no minor unit
    (rule(date_format="%d-%m-%Y", default_currency="inr"), "1234.5", "#,##0", "1234.5"),  # no ISO 4217 code
    (rule(date_format="%d-%m-%Y", default_currency="ABC"), "1234.567", "0.00", "1234.57"),  # not listed: as shown
    (INR, "312.416666666667", "General", "312.416666666667"),  # no stated scale: the stored value, as before
    (INR, "0.05125", "0.00%", "0.05125"),
]


@pytest.mark.parametrize(("r", "value", "fmt", "money"), FLOORED)
def test_a_money_cell_is_never_read_with_fewer_decimals_than_the_currency_has(
    r: TabularRule, value: str, fmt: str, money: str
) -> None:
    assert cell_text(num(value), fmt, r, money=True) == money


def test_a_cell_outside_the_money_columns_keeps_the_sheets_scale() -> None:
    """A reference or a count read as text is what the sheet shows: the currency's decimals are money's (S0320 fix);
    with or without a currency."""
    assert cell_text(num("1234.5"), "#,##0", INR) == "1235"
    assert cell_text(num("1234.5"), "#,##0", DOT) == "1235"
    assert cell_text(num("101"), "000000", INR) == "000101"


@given(
    st.decimals(min_value=-(10**12), max_value=10**12, places=6, allow_nan=False, allow_infinity=False),
    st.sampled_from([("0", 0), ("#,##0", 0), ("0.000", 3), ("#,##0.000;(#,##0.000)", 3), ("0.0", 1)]),
)
def test_any_amount_reads_half_up_at_the_scale_its_format_shows(amount: Decimal, shown: tuple[str, int]) -> None:
    """@regression-guard (red team F6): the half-up rule holds at 0, 1 and 3 decimals too, outside a money column."""
    fmt, places = shown
    held = num(repr(float(str(amount))))  # the double Excel stores, at up to 17 digits
    expected = held.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    read = parse_amount(cell_text(held, fmt, DOT), ".")
    assert read == (expected if expected != 0 else abs(expected))
    assert isinstance(read, Decimal)
    assert read.as_tuple().exponent == -places


@given(
    st.decimals(min_value=-(10**12), max_value=10**12, places=6, allow_nan=False, allow_infinity=False),
    st.sampled_from([(INR, 2), (KWD, 3), (JPY, 0)]),
)
def test_any_money_amount_under_a_whole_number_format_reads_half_up_at_the_currencys_decimals(
    amount: Decimal, currency: tuple[TabularRule, int]
) -> None:
    """@regression-guard (red team F6): in a money column the floor is the currency's minor unit, half up."""
    r, places = currency
    held = num(repr(float(str(amount))))
    expected = held.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    read = parse_amount(cell_text(held, "#,##0", r, money=True), ".")
    assert read == (expected if expected != 0 else abs(expected))
    assert isinstance(read, Decimal)
    assert read.as_tuple().exponent == -places


@pytest.mark.parametrize(
    ("fmt", "unchecked"),
    [
        ('[>0]#,##0.00" Dr";[<0]#,##0.00" Cr"', True),  # verifier V3-1: the condition picks the word
        ('[<0]#,##0.00" Dr";#,##0.00" Cr"', True),
        ("[<0]#,##0.00\\ \\D\\r;#,##0.00", True),  # an escaped Dr
        ('[>=0]#,##0.00 "Debit";#,##0.00', True),  # Debit, Db, Credit as Dr and Cr
        ('[>0]#,##0.00;[<0]#,##0.00;0.00" Db"', True),  # a word in any section
        ('#,##0.00" Cr";[<0]#,##0.00" Dr"', True),  # a condition in a later section only
        ('[>0]#,##0.00" Debit Card";#,##0.00', True),  # a side word among others: still unchecked
        ('[Red][<0]#,##0.00" Dr";#,##0.00" Cr"', True),  # verifier V4-2: a colour before the condition, Excel's order
        ('[Color10][>=0]#,##0.00" Cr";#,##0.00" Dr"', True),
        ("[>=100000]##\\,##\\,##0.00;##,##0.00", False),  # the lakh format: no word
        ('[>0]#,##0.00" Rs";#,##0.00', False),  # a word that names no side
        ('[>0]#,##0.00" Crate";#,##0.00', False),  # a word holding "cr" is no Cr
        ('#,##0.00" Dr";#,##0.00" Cr"', False),  # no condition: judged (`shown_sign`)
        ('[Red]#,##0.00" Dr"', False),  # a colour is no condition
    ],
)
def test_a_format_with_conditions_and_a_side_word_cannot_be_checked(fmt: str, unchecked: bool) -> None:
    """Verifier V3-1 (owner, 2026-12-14: "As recommended for all 5 open questions", option 1): a format with
    conditions picks its section by them, which is never evaluated, so a Dr, Db, Debit, Cr or Credit word in any of
    its sections names a side that cannot be checked."""
    assert shows_unchecked_side(fmt) is unchecked


def test_an_unchecked_side_is_a_fault_only_in_an_amount_debit_or_credit_column() -> None:
    """Verifier V3-1: the cell is listed in the columns a transaction's amount comes from; a Balance (its Dr labels an
    overdraft) and a memo read it (A-import IR13 c)."""

    def cell(column: int) -> SheetCell:
        return SheetCell(column, "500.00", value_sign=1, unchecked_side=True)

    single = rule(columns={"date": 1, "amount": 2, "balance": 3, "memo": 4}, column_count=4)
    rows: list[SheetRow] = [(1, [c(1, "02-03-2026"), cell(2), cell(3), cell(4)])]
    assert next(iter(table(rows, extent(rows, None), single))).faults == ((2, FORMAT_SIDE_UNCHECKED),)
    split = rule(columns={"date": 1, "amount_debit": 2, "amount_credit": 3}, column_count=3)
    rows = [(1, [c(1, "02-03-2026"), cell(2), cell(3)])]
    faults = next(iter(table(rows, extent(rows, None), split))).faults
    assert faults == ((2, FORMAT_SIDE_UNCHECKED), (3, FORMAT_SIDE_UNCHECKED))
