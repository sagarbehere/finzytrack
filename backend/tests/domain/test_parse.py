"""The kernel's amount and date parsers for import (L3-11; `app.domain.parse`; A-import F6 and B.3 "The parsers
compute money").

Expected values come from the spec: review:L3's D3 cases (`1,234.00 Dr`, `-45.00`, `1.23E+05`, `1.234,56-`,
`31/02/2026`, `05-Oct-2026`), the module's documented sign forms and digit groups, and the calendar. Every form that
must read sits beside one that must not (EP-29).
"""

from __future__ import annotations

import time
from datetime import date
from decimal import Decimal
from functools import partial

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.domain.parse import (
    AMOUNT_CURRENCIES,
    AMOUNT_EMPTY,
    AMOUNT_NOT_A_NUMBER,
    AMOUNT_SCIENTIFIC,
    AMOUNT_SEPARATORS,
    AMOUNT_TWO_SIGNS,
    DATE_EMPTY,
    DATE_NO_SUCH_DAY,
    DATE_NOT_IN_FORMAT,
    DateFormat,
    DecimalMark,
    Unreadable,
    WrittenSign,
    credit_word_in,
    date_format,
    debit_word_in,
    has_digit,
    is_side_word,
    parse_amount,
    parse_date,
    parse_signed_amount,
)
from tests import cpu_time

pytestmark = [pytest.mark.closes("L3-11"), pytest.mark.cap("CAP-IMP-RULES-TABULAR")]

# (text, decimal mark, the amount's exact digits) — each read exactly, with its written scale.
READS = [
    # review:L3 D3: the sign forms v0.3 lost or garbled
    ("1,234.00 Dr", ".", "-1234.00"),
    ("\u221245.00", ".", "-45.00"),
    ("1.234,56-", ",", "-1234.56"),
    ("(12.00)", ".", "-12.00"),
    # the other sign forms
    ("-42.50", ".", "-42.50"),
    ("+5.00", ".", "5.00"),
    ("\u201312.00", ".", "-12.00"),
    ("\ufe6312.00", ".", "-12.00"),
    ("\uff0d12.00", ".", "-12.00"),
    ("12.00-", ".", "-12.00"),
    ("12.00\u2212", ".", "-12.00"),
    ("500.00 Cr", ".", "500.00"),
    ("500.00 CR", ".", "500.00"),
    ("500.00 cr.", ".", "500.00"),
    ("1,234.00Dr", ".", "-1234.00"),
    ("Dr 1,234.00", ".", "-1234.00"),
    ("DR. 12", ".", "-12"),
    ("Cr 7.5", ".", "7.5"),
    # currency marks are not read
    ("$1,234.56", ".", "1234.56"),
    ("-$12.00", ".", "-12.00"),
    ("$-12.00", ".", "-12.00"),
    ("($12.00)", ".", "-12.00"),
    ("\u20b9 1,23,456.78", ".", "123456.78"),
    ("12.00 USD", ".", "12.00"),
    ("INR 1,234.00", ".", "1234.00"),
    ("Rs. 1,234.00", ".", "1234.00"),
    ("Rs 99", ".", "99"),
    ("\u20ac 1.234,56", ",", "1234.56"),
    # digit groups and the decimal mark
    ("7", ".", "7"),
    ("1,234", ".", "1234"),
    ("1,234,567.89", ".", "1234567.89"),
    ("12,34,567.00", ".", "1234567.00"),
    (" 1,50,000.00 ", ".", "150000.00"),
    ("1 234.50", ".", "1234.50"),
    ("1\u00a0234.50", ".", "1234.50"),
    ("1'234.50", ".", "1234.50"),
    ("1.234.567,89", ",", "1234567.89"),
    ("1 234,5", ",", "1234.5"),
    ("-12,00", ",", "-12.00"),
    ("1.234", ",", "1234"),
    ("1.234", ".", "1.234"),
    (".50", ".", "0.50"),
    ("0.12345678", ".", "0.12345678"),
    ("12.", ".", "12"),
    # a zero is never negative
    ("-0.00", ".", "0.00"),
    ("(0.00)", ".", "0.00"),
    ("0.00 Dr", ".", "0.00"),
]

# (text, decimal mark, the reason) — each refused, never read as some other number.
REFUSED = [
    ("1.23E+05", ".", AMOUNT_SCIENTIFIC),
    ("1.23e-2", ".", AMOUNT_SCIENTIFIC),
    ("12,50", ".", AMOUNT_SEPARATORS),
    ("1,2345.00", ".", AMOUNT_SEPARATORS),
    ("1,23,4.00", ".", AMOUNT_SEPARATORS),
    ("1,2,345.00", ".", AMOUNT_SEPARATORS),
    ("1,2345,678.00", ".", AMOUNT_SEPARATORS),
    ("1 2,345.00", ".", AMOUNT_SEPARATORS),
    ("1234,567.00", ".", AMOUNT_SEPARATORS),
    ("1,234 567.00", ".", AMOUNT_SEPARATORS),
    ("1.234.567", ".", AMOUNT_SEPARATORS),
    ("1,234.567", ",", AMOUNT_SEPARATORS),
    ("1.234,56", ".", AMOUNT_SEPARATORS),
    ("12 34", ".", AMOUNT_SEPARATORS),
    ("-(12.00)", ".", AMOUNT_TWO_SIGNS),
    ("-12.00 Dr", ".", AMOUNT_TWO_SIGNS),
    ("(12.00) Cr", ".", AMOUNT_TWO_SIGNS),
    ("+-5", ".", AMOUNT_TWO_SIGNS),
    ("--5", ".", AMOUNT_TWO_SIGNS),
    ("-5-", ".", AMOUNT_TWO_SIGNS),
    ("12.00 Dr Cr", ".", AMOUNT_TWO_SIGNS),
    ("12abc", ".", AMOUNT_NOT_A_NUMBER),
    ("1O0.00", ".", AMOUNT_NOT_A_NUMBER),
    ("Credit 500", ".", AMOUNT_NOT_A_NUMBER),
    ("12/03", ".", AMOUNT_NOT_A_NUMBER),
    ("(12.00", ".", AMOUNT_NOT_A_NUMBER),
    ("\u0661\u0662", ".", AMOUNT_NOT_A_NUMBER),
    ("", ".", AMOUNT_EMPTY),
    ("   ", ".", AMOUNT_EMPTY),
    ("-", ".", AMOUNT_EMPTY),
    ("n/a", ".", AMOUNT_EMPTY),
]


@pytest.mark.parametrize(("text", "mark", "digits"), READS)
def test_an_amount_reads_exactly_with_its_written_scale(text: str, mark: DecimalMark, digits: str) -> None:
    value = parse_amount(text, mark)
    assert isinstance(value, Decimal)
    assert value == Decimal(digits)
    assert str(value) == digits  # the scale as written, and no "-0"


@pytest.mark.parametrize(("text", "mark", "reason"), REFUSED)
def test_an_amount_that_is_not_one_number_is_refused_with_its_reason(
    text: str, mark: DecimalMark, reason: Unreadable
) -> None:
    assert parse_amount(text, mark) == reason


def test_a_refusal_quotes_nothing_of_the_text() -> None:
    """A-import T15: the reason may reach an agent, which never gets the file's own text."""
    cell = "Dr 9,876.54 SECRETWORD"
    refused = parse_amount(cell, ".")
    assert isinstance(refused, Unreadable)
    assert "SECRETWORD" not in refused.message
    assert "9,876" not in refused.message


def test_has_digit_is_the_presence_of_any_digit() -> None:
    assert has_digit(" 0 ")
    assert has_digit("abc1")
    assert not has_digit("")
    assert not has_digit(" - ")
    assert not has_digit("Amount")


_WHOLE = st.integers(min_value=0, max_value=10**15)
_SCALE = st.integers(min_value=0, max_value=6)


def _western(whole: int) -> str:
    return f"{whole:,}"


def _indian(whole: int) -> str:
    digits = str(whole)
    if len(digits) <= 3:
        return digits
    head, tail = digits[:-3], digits[-3:]
    pairs: list[str] = []
    while len(head) > 2:
        pairs.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([head, *pairs, tail])


@given(
    whole=_WHOLE,
    fraction=st.integers(min_value=0, max_value=999_999),
    scale=_SCALE,
    negative=st.booleans(),
    style=st.sampled_from(["minus", "trailing", "parens", "dr", "unicode"]),
    grouping=st.sampled_from(["none", "western", "indian"]),
    mark=st.sampled_from([".", ","]),
    currency=st.sampled_from(["", "$", "EUR "]),
)
def test_property_any_written_amount_reads_back_to_its_value_and_scale(
    whole: int, fraction: int, scale: int, negative: bool, style: str, grouping: str, mark: DecimalMark, currency: str
) -> None:
    """Property: an amount written in any supported sign style, grouping, decimal mark and currency mark reads back
    to exactly its value and written scale (the parser loses no digit and no sign)."""
    frac = str(fraction).rjust(6, "0")[:scale]
    grouped = {"none": str(whole), "western": _western(whole), "indian": _indian(whole)}[grouping]
    if mark == ",":
        grouped = grouped.replace(",", ".")
    body = currency + grouped + (mark + frac if scale else "")
    expected = Decimal(f"{'-' if negative else ''}{whole}{'.' + frac if scale else ''}")
    if negative:
        body = {
            "minus": "-" + body,
            "trailing": body + "-",
            "parens": f"({body})",
            "dr": body + " Dr",
            "unicode": "\u2212" + body,
        }[style]
    value = parse_amount(body, mark)
    assert value == expected
    assert isinstance(value, Decimal)
    assert value.as_tuple().exponent == -scale
    if expected == 0:
        assert not value.is_signed()


def fmt(text: str) -> DateFormat:
    read = date_format(text)
    assert isinstance(read, DateFormat)
    return read


DATES = [
    ("02/03/2026", "%d/%m/%Y", date(2026, 3, 2)),
    ("5/3/2026", "%d/%m/%Y", date(2026, 3, 5)),
    ("03/05/2026", "%m/%d/%Y", date(2026, 3, 5)),
    ("2026-03-04", "%Y-%m-%d", date(2026, 3, 4)),
    ("  2026-03-04 ", "%Y-%m-%d", date(2026, 3, 4)),
    ("05-Oct-2026", "%d-%b-%Y", date(2026, 10, 5)),
    ("06-OCT-2026", "%d-%b-%Y", date(2026, 10, 6)),
    ("06 october 2026", "%d %B %Y", date(2026, 10, 6)),
    ("29/02/2028", "%d/%m/%Y", date(2028, 2, 29)),
    ("20260305", "%Y%m%d", date(2026, 3, 5)),
    ("05032026", "%d%m%Y", date(2026, 3, 5)),
    ("01/02/69", "%d/%m/%y", date(2069, 2, 1)),
    ("01/02/70", "%d/%m/%y", date(1970, 2, 1)),
    ("2026-03-04 23:59:59", "%Y-%m-%d %H:%M:%S", date(2026, 3, 4)),
    ("100% 2026-03-04", "100%% %Y-%m-%d", date(2026, 3, 4)),
]


@pytest.mark.parametrize(("text", "format_", "expected"), DATES)
def test_a_date_reads_in_the_rules_format(text: str, format_: str, expected: date) -> None:
    assert parse_date(text, fmt(format_)) == expected


DATES_REFUSED = [
    ("31/02/2026", "%d/%m/%Y", DATE_NO_SUCH_DAY),  # review:L3 D3: v0.3 read 2026-02-31
    ("29/02/2026", "%d/%m/%Y", DATE_NO_SUCH_DAY),
    ("31/04/2026", "%d/%m/%Y", DATE_NO_SUCH_DAY),
    ("00/03/2026", "%d/%m/%Y", DATE_NO_SUCH_DAY),
    ("05/00/2026", "%d/%m/%Y", DATE_NO_SUCH_DAY),
    ("01/13/2026", "%d/%m/%Y", DATE_NO_SUCH_DAY),
    ("01/01/0000", "%d/%m/%Y", DATE_NO_SUCH_DAY),
    ("06/03/2026 10:22", "%d/%m/%Y", DATE_NOT_IN_FORMAT),  # v0.3 read the date and dropped the rest
    ("2026-03-04", "%d/%m/%Y", DATE_NOT_IN_FORMAT),
    ("06/03/26", "%d/%m/%Y", DATE_NOT_IN_FORMAT),
    ("06/03/202", "%d/%m/%Y", DATE_NOT_IN_FORMAT),
    ("006/03/2026", "%d/%m/%Y", DATE_NOT_IN_FORMAT),
    ("06-03-2026", "%d/%m/%Y", DATE_NOT_IN_FORMAT),
    ("6x/03/2026", "%d/%m/%Y", DATE_NOT_IN_FORMAT),
    ("1122026", "%d%m%Y", DATE_NOT_IN_FORMAT),  # one or two digits each? never guessed
    ("05-Okt-2026", "%d-%b-%Y", DATE_NOT_IN_FORMAT),
    ("05-Octo-2026", "%d-%b-%Y", DATE_NOT_IN_FORMAT),
    ("05 Oct 2026", "%d %B %Y", DATE_NOT_IN_FORMAT),
    ("2026-03-04 24:00:00", "%Y-%m-%d %H:%M:%S", DATE_NOT_IN_FORMAT),
    ("2026-03-04 10:60:00", "%Y-%m-%d %H:%M:%S", DATE_NOT_IN_FORMAT),
    ("2026-03-04 10:00:60", "%Y-%m-%d %H:%M:%S", DATE_NOT_IN_FORMAT),
    ("\u0662\u0660\u0662\u0666-03-04", "%Y-%m-%d", DATE_NOT_IN_FORMAT),
    ("", "%Y-%m-%d", DATE_EMPTY),
    ("   ", "%Y-%m-%d", DATE_EMPTY),
]


@pytest.mark.parametrize(("text", "format_", "reason"), DATES_REFUSED)
def test_a_date_that_does_not_exist_or_fit_is_refused(text: str, format_: str, reason: Unreadable) -> None:
    assert parse_date(text, fmt(format_)) == reason


@pytest.mark.parametrize(
    "format_",
    [
        "%d/%m",
        "%m/%Y",
        "%d/%Y",
        "%Y-%m-%d-%d",
        "%y %Y %m %d",
        "%b %m %d %Y",
        "%Y-%m-%d %I",
        "%Y-%m-%d %p",
        "%j %Y",
        "%Y-%m-%d %",
        "",
        "2026-03-04",
    ],
)
def test_a_format_without_one_year_month_and_day_or_with_an_unknown_directive_is_refused(format_: str) -> None:
    assert isinstance(date_format(format_), Unreadable)


@given(
    st.dates(min_value=date(1, 1, 1), max_value=date(9999, 12, 31)),
    st.sampled_from(["%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%b-%Y", "%d %B %Y", "%Y%m%d", "%d.%m.%Y"]),
)
def test_property_every_existing_date_reads_back_in_every_format(day: date, format_: str) -> None:
    """Property: every date that exists, written in a supported format, reads back to the same date."""
    months = [
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ]
    text = (
        format_.replace("%Y", f"{day.year:04d}")
        .replace("%m", f"{day.month:02d}")
        .replace("%d", f"{day.day:02d}")
        .replace("%b", months[day.month - 1][:3])
        .replace("%B", months[day.month - 1])
    )
    assert parse_date(text, fmt(format_)) == day


@pytest.mark.parametrize(
    "text",
    ["500 DBT", "CHQ 000101", "ABC 500", "500 XYZ", "TOTAL 500", "BAL 500", "REF 12345", "500 EURO", "1,234.00 DEB"],
)
def test_a_word_beside_the_number_that_is_not_an_iso_4217_code_is_refused(text: str) -> None:
    """S0282 RT-F4: only ISO 4217 codes (and Rs) are read as a currency mark; any other word keeps the cell from
    being read as an amount, never dropped."""
    assert parse_amount(text, ".") == AMOUNT_NOT_A_NUMBER


def test_two_different_currency_codes_are_refused_and_iso_codes_read() -> None:
    """S0282 RT-F4."""
    assert parse_amount("USD 500 EUR", ".") == AMOUNT_CURRENCIES
    assert parse_amount("CHF 1'234.50", ".") == Decimal("1234.50")
    assert parse_amount("500.00 GBP", ".") == Decimal("500.00")
    assert parse_amount("EUR500", ".") == Decimal("500")


def test_three_currency_marks_are_refused() -> None:
    assert parse_amount("$$$5", ".") == AMOUNT_NOT_A_NUMBER


@pytest.mark.parametrize(("text", "format_"), [("2026031", "%Y%m%d"), ("2026125", "%Y%m%d"), ("2026311", "%Y%d%m")])
def test_a_compact_date_never_guesses_a_one_digit_month_or_day(text: str, format_: str) -> None:
    """S0282 V-04, RT-F7 (L3-11 "never guessed"): `2026125` may be 25 January or 5 December."""
    assert parse_date(text, fmt(format_)) == DATE_NOT_IN_FORMAT


def test_an_amount_beyond_28_digits_is_exact_with_its_sign() -> None:
    """S0282 RT-F8: the sign is applied with copy_negate, never rounded to the context's 28 digits."""
    digits = "12345678901234567890123456789.12"
    assert str(parse_amount("-" + digits, ".")) == "-" + digits
    assert str(parse_amount(digits + " Dr", ".")) == "-" + digits
    assert parse_signed_amount(digits + " Cr", ".") == (Decimal(digits), WrittenSign.CR)
    assert parse_signed_amount(digits, ".") == (Decimal(digits), WrittenSign.NONE)


@pytest.mark.parametrize("unit", ["-", "$", " ", "(", "Dr ", "USD "])
def test_reading_an_amount_is_linear_in_its_length(unit: str) -> None:
    """S0282 V-02 (A-import B.2 "What each step costs"; B.3: a hostile cell never exhausts the sidecar): a hostile
    cell four times as long takes at most about four times as long (the quadratic peel took sixteen). Relative, never
    a fixed number of seconds (the owner's rule): each cell's cost is this thread's CPU time per read over a window
    (`tests.cpu_time`, S1043: by the wall clock, under 42 busy processes on a 14-core machine, a linear read of the
    large cell measured 9.7-13.9 times the small one in 2 runs of 5, since its reads, never its small cell's, outlast
    a scheduler slice), the small and the large cell in turn, the best of three each, compared against twice the
    linear ratio (and 2 ms, as before). @regression-guard (a steadier measure of unchanged code; it passes on
    2c1afb39)."""
    small_text, large_text = unit * 25_000 + "5", unit * 100_000 + "5"
    clock = time.thread_time  # this test process may hold other tests' threads (`tests.cpu_time`)
    span = cpu_time.window(cpu_time.tick(clock))
    small = large = float("inf")
    for _ in range(3):
        small = min(small, cpu_time.cost(partial(parse_amount, small_text, "."), span, clock))
        large = min(large, cpu_time.cost(partial(parse_amount, large_text, "."), span, clock))
    assert large < 8 * small + 0.002, (small, large)


@pytest.mark.parametrize(
    ("text", "sign"),
    [
        ("12.00", WrittenSign.NONE),
        ("-12.00", WrittenSign.MINUS),
        ("(12.00)", WrittenSign.MINUS),
        ("12.00-", WrittenSign.MINUS),
        ("+12.00", WrittenSign.PLUS),
        ("12.00 Dr", WrittenSign.DR),
        ("Cr 12.00", WrittenSign.CR),
    ],
)
def test_the_written_sign_is_told_apart(text: str, sign: WrittenSign) -> None:
    """Round 2 (owner, 2026-12-10, mixed debit signs): a minus or parentheses is told apart from Dr, which a debit
    column writes as a matter of course."""
    read = parse_signed_amount(text, ".")
    assert not isinstance(read, Unreadable)
    assert read[1] is sign


@pytest.mark.parametrize("text", ["Rs 500", "rs 500", "RS. 500", "500 Rs.", "INR 500 Rs", "Rs. 500 INR"])
def test_rs_is_the_rupee_in_any_case(text: str) -> None:
    """S0282 RT2-F5: `Rs`, in any case, is the same code as INR, so `INR 500 Rs` names one currency."""
    assert parse_amount(text, ".") == Decimal("500")


def test_a_symbol_beside_a_code_reads_and_the_reason_names_codes_only() -> None:
    """S0282 F9: the refusal is for two different codes; a symbol and a code read (stated: not compared)."""
    assert parse_amount("$500 INR", ".") == Decimal("500")
    assert "codes" in AMOUNT_CURRENCIES.message


@pytest.mark.parametrize("code", ["HRK", "CUC", "SLL", "ZWL"])
def test_a_recently_withdrawn_currency_code_beside_an_amount_is_a_currency_mark(code: str) -> None:
    """S0304 fix round 3 (verifier round 4, F3): the parser's codes are `minor_units.ISO_4217_CODES`, which keeps the
    codes withdrawn since 2021, so `HRK 753,45` reads 753.45 with the code dropped, as any code is (A-import IR12 h);
    before, HRK was no code and the cell was refused."""
    assert parse_amount(f"{code} 753,45", ",") == Decimal("753.45")
    assert parse_amount(f"753.45 {code}", ".") == Decimal("753.45")


@pytest.mark.parametrize(
    ("word", "debit", "beside_an_amount"),
    [
        ("Dr", True, "-500.00"),
        ("Cr", False, "500.00"),
        ("Db", True, None),
        ("Debit", True, None),
        ("Credit", False, None),
    ],
)
def test_the_words_that_name_a_side(word: str, debit: bool, beside_an_amount: str | None) -> None:
    """BR-66: the one list. All five name a side in a number format; beside an amount only Dr and Cr are read, and the
    other three leave the amount unread (A-import IR13 c), never with a sign."""
    for text in (word, word.upper(), word.lower()):
        assert (debit_word_in(f" {text}."), credit_word_in(f"INR {text}")) == (debit, not debit)
        assert is_side_word(text)
        for amount in (f"500.00 {text}", f"{text} 500.00"):
            read = parse_amount(amount, ".")
            assert read == (AMOUNT_NOT_A_NUMBER if beside_an_amount is None else Decimal(beside_an_amount)), amount


@pytest.mark.parametrize(
    "text", ["", "D", "C", "Debits", "Credits", "Drs", "DBT", "Cry", "Hydra", "Dr Cr", "Debit Card"]
)
def test_a_text_that_is_not_one_side_word(text: str) -> None:
    assert not is_side_word(text)
    if " " not in text:
        assert not debit_word_in(text)
        assert not credit_word_in(text)
