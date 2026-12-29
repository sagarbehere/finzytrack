"""The import's numbers are exact at every length it reads, and an amount is read against its currency (S1503; the
broad review's E-6 and B-8; INV-06, INV-14).

- **E-6:** Python's default decimal context keeps 28 digits, and unary minus and built-in `sum` round to it:
  `-Decimal('1234567890123456789012345678.91')` is `-1234567890123456789012345679`. OFX allows a 32-character amount,
  so the reader's flip, its closing's day and after sums, the statement check and the draft's other posting must turn
  and add exactly (`app.domain.money`: `negated`, `exact_sum`, `exact_context`). An amount longer than
  `MAX_AMOUNT_DIGITS` (64, what the operations accept and the mirror sums exactly) is refused, `amount_too_long`.
- **B-8:** `parse_amount("1,234", ",")` is 1.234; a USD file under a rule with the wrong decimal mark read 1,234.00 as
  1.234 with no error. The tabular reader now reads every amount against its currency's ISO 4217 minor unit, as the OFX
  reader does (`app.domain.minor_units.fits_minor_unit`): a row whose amount does not fit is listed
  (`amount_minor_unit`), a Balance cell that does not fit is unreadable (a break with its reason).

Every amount here is invented (INV-23).
"""

from __future__ import annotations

import io
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from app.domain.minor_units import fits_minor_unit
from app.domain.money import MAX_AMOUNT_DIGITS, exact_sum, negated
from app.domain.parse import AMOUNT_TOO_LONG, Unreadable, parse_amount, parse_signed_amount
from app.domain.text import UntrustedText
from app.importing.adapters.ofx import read_ofx
from app.importing.adapters.spreadsheet import open_spreadsheet
from app.importing.core.buckets import Line, NotTransaction, NotTransactionWhy, Rejected, RowOutcome
from app.importing.core.csv_rows import open_csv
from app.importing.core.statement import check_balance_column, check_ofx, day_end, no_balance
from app.importing.core.tabular import AMOUNT_MINOR_UNIT, ColumnsNotConfirmed, read_rows
from app.importing.reading import draft_of
from app.importing.rules.model import RuleRead, TabularRule, for_statement, read_rule
from tests.importing.ofx_files import bank, ledgerbal, trn, v1
from tests.importing.sheets import Fmt, Sheet, xlsx

pytestmark = [
    pytest.mark.inv("INV-06"),
    pytest.mark.inv("INV-14"),
    pytest.mark.cap("CAP-IMP-OFX"),
    pytest.mark.cap("CAP-IMP-CSV"),
    pytest.mark.cap("CAP-RECON-IMPORT-CHECK"),
]

D = Decimal
T = UntrustedText("")
BIG = "1234567890123456789012345678.91"  # 30 digits: the E-6 probe; OFX allows it (31 characters)
BIG_PLUS_CENT = "1234567890123456789012345678.92"


def test_the_probe_rounds_in_the_default_context() -> None:  # @characterization: why the fix is needed
    assert str(-D(BIG)) == "-1234567890123456789012345679"


# --- the primitives ---------------------------------------------------------------------------------------------------


def test_negated_is_exact_at_any_length_and_a_zero_has_no_sign() -> None:
    assert str(negated(D(BIG))) == "-" + BIG
    assert str(negated(D("-" + "9" * 70 + ".25"))) == "9" * 70 + ".25"
    assert str(negated(D("0.00"))) == "0.00"
    assert str(negated(D("-0.00"))) == "0.00"


def test_exact_sum_adds_decimals_exactly() -> None:
    assert exact_sum([D(BIG), D("0.01")]) == D(BIG_PLUS_CENT)
    assert str(exact_sum([D(BIG), D("0.01")])) == BIG_PLUS_CENT
    assert str(exact_sum([D("1.50"), "-1.5"])) == "0.00"


def test_an_amount_of_more_than_64_digits_is_refused_and_one_of_64_reads() -> None:
    assert MAX_AMOUNT_DIGITS == 64
    longest = "1" * 62 + ".00"
    assert parse_amount(longest, ".") == D(longest)
    for text in ("1" * 63 + ".00", "-" + "1" * 65, "0." + "0" * 64 + "1"):
        assert parse_amount(text, ".") is AMOUNT_TOO_LONG, text
        assert parse_signed_amount(text, ".") is AMOUNT_TOO_LONG, text
    grouped = "1," + ",".join(["111"] * 20)  # 61 digits: its marks are no digits
    assert parse_amount(grouped + ".00", ".") == D("1" * 61 + ".00")
    assert parse_amount(grouped + ".0000", ".") is AMOUNT_TOO_LONG
    assert AMOUNT_TOO_LONG.why == "amount_too_long"


@pytest.mark.parametrize(
    ("amount", "unit", "fits"),
    [
        ("1.234", 2, False),
        ("1.230", 2, False),  # OFX's rule: never more than two decimals in a 2-decimal currency
        ("0.005", 2, False),
        ("1.23", 2, True),
        ("1.2", 2, True),
        ("7", 2, True),
        ("1500.00", 0, True),  # a 0-decimal currency written with two zero decimals
        ("1500.0", 0, True),
        ("12.5", 0, False),
        ("0.000", 0, False),
        ("0.00", 0, True),
        ("1.234", 3, True),
        ("1.2345", 3, False),
        ("1.2345", 4, True),
        ("1.23456", None, True),
        ("-1.234", 2, False),
        ("1E+3", 2, True),
    ],
)
def test_fits_minor_unit(amount: str, unit: int | None, fits: bool) -> None:
    assert fits_minor_unit(D(amount), unit) is fits


# --- OFX (E-6) --------------------------------------------------------------------------------------------------------


def test_ofx_flips_a_30_digit_amount_and_balance_exactly() -> None:
    data = v1(bank(trn(BIG, posted="20260304"), balance=ledgerbal(BIG, "20260316")))
    (statement,) = read_ofx(io.BytesIO(data), flip=True).statements
    (line,) = [o for o in statement.outcomes if isinstance(o, Line)]
    assert (str(line.amount), str(line.statement_amount)) == ("-" + BIG, BIG)
    closing = statement.closing
    assert closing is not None
    assert not isinstance(closing, Unreadable)
    assert (str(closing.amount), str(closing.statement_amount)) == ("-" + BIG, BIG)


def test_ofx_closing_counts_add_30_digit_lines_exactly() -> None:
    data = v1(
        bank(
            trn(BIG, posted="20260316", fitid="A"),
            trn("0.01", posted="20260316", fitid="B"),
            trn(BIG, posted="20260317", fitid="C", name="LATER"),
            trn("0.01", posted="20260317", fitid="D", name="LATER"),
            end="20260317",
            balance=ledgerbal("1.00", "20260316"),
        )
    )
    (statement,) = read_ofx(io.BytesIO(data), flip=False).statements
    closing = statement.closing
    assert closing is not None
    assert not isinstance(closing, Unreadable)
    assert (str(closing.day_sum), str(closing.after_sum)) == (BIG_PLUS_CENT, BIG_PLUS_CENT)
    (flipped,) = read_ofx(io.BytesIO(data), flip=True).statements
    closing = flipped.closing
    assert closing is not None
    assert not isinstance(closing, Unreadable)
    assert (str(closing.day_sum), str(closing.after_sum)) == ("-" + BIG_PLUS_CENT, "-" + BIG_PLUS_CENT)


# --- the statement check (E-6) ----------------------------------------------------------------------------------------


def _line(row: int, day: str, amount: str, balance: str | None) -> Line:
    a = D(amount)
    return Line(row, date.fromisoformat(day), a, a, T, T, T, None if balance is None else D(balance))


def test_the_balance_column_check_is_exact_over_30_digit_amounts() -> None:
    rows: list[RowOutcome] = [
        NotTransaction(1, NotTransactionWhy.NO_AMOUNT, balance=D("0.00")),
        _line(2, "2026-03-02", BIG, BIG),
        _line(3, "2026-03-03", "0.01", BIG_PLUS_CENT),
    ]
    s = check_balance_column(rows, flip=True)
    assert s.breaks == ()
    assert (str(s.opening), str(s.closing), str(s.lines_sum)) == ("0.00", BIG_PLUS_CENT, BIG_PLUS_CENT)
    assert str(s.closing_ledger_sign) == "-" + BIG_PLUS_CENT


def test_a_break_over_30_digit_amounts_is_off_by_exactly_its_error() -> None:
    rows: list[RowOutcome] = [
        NotTransaction(1, NotTransactionWhy.NO_AMOUNT, balance=D("0.00")),
        _line(2, "2026-03-02", BIG, BIG),
        _line(3, "2026-03-03", "0.01", "1234567890123456789012345678.93"),
    ]
    (one,) = check_balance_column(rows, flip=False).breaks
    assert (str(one.expected), str(one.off_by)) == (BIG_PLUS_CENT, "0.01")


def test_a_worked_out_opening_is_exact() -> None:
    s = check_balance_column([_line(2, "2026-03-02", "0.01", BIG_PLUS_CENT)], flip=False)
    assert str(s.opening) == BIG


def test_day_end_is_exact() -> None:
    assert str(day_end(D("0.00"), [(D(BIG), D(BIG)), (D("0.01"), D(BIG_PLUS_CENT))])) == BIG_PLUS_CENT


def test_the_lines_sum_without_a_balance_and_for_ofx_is_exact() -> None:
    rows: list[RowOutcome] = [_line(2, "2026-03-02", BIG, None), _line(3, "2026-03-03", "0.01", None)]
    assert str(no_balance(rows).lines_sum) == BIG_PLUS_CENT
    s = check_ofx(rows, closing=D("1.00"), closing_ledger=D("1.00"), stated=date(2026, 3, 16), end=date(2026, 3, 17))
    assert str(s.lines_sum) == BIG_PLUS_CENT


def test_a_drafts_other_posting_is_the_exact_negation() -> None:
    draft = draft_of(_line(2, "2026-03-02", BIG, None), source_id="s", anchor="Assets:Bank", currency="EUR")
    assert draft["other"][0]["amount"] == "-" + BIG
    zero = draft_of(_line(2, "2026-03-02", "0.00", None), source_id="s", anchor="Assets:Bank", currency="EUR")
    assert zero["other"][0]["amount"] == "0.00"


# --- the tabular reader against its currency (B-8) --------------------------------------------------------------------


def _rule(data: dict[str, Any]) -> TabularRule:
    read = read_rule({"name": "R", "separator": ";", "date_format": "%Y-%m-%d", **data})
    assert isinstance(read, RuleRead), read
    return read.rule


def _csv(text: str, r: TabularRule, currency: str | None = None) -> list[RowOutcome]:
    r = for_statement(r, currency)
    out = read_rows(open_csv(lambda: [text.encode()], r), r)
    assert not isinstance(out, ColumnsNotConfirmed), out
    return [o for o in out if not (isinstance(o, NotTransaction) and o.why is NotTransactionWhy.BLANK)]


SINGLE = {"columns": {"date": 1, "payee": 2, "amount": 3}, "column_count": 3}


def test_a_usd_amount_read_with_three_decimals_is_listed_at_its_column() -> None:
    """The review's case: a US file (`1,234.00` written `1,234`) under a rule whose decimal mark is `,`."""
    r = _rule({**SINGLE, "decimal_separator": ",", "default_currency": "USD"})
    out = _csv("2026-03-02;SHOP;-1,234\n2026-03-03;CAFE;-12,50\n", r)
    bad, good = out
    assert isinstance(bad, Rejected)
    assert (bad.row, bad.column, bad.why, bad.message) == (1, 3, AMOUNT_MINOR_UNIT.why, AMOUNT_MINOR_UNIT.message)
    assert bad.why == "amount_minor_unit"
    assert isinstance(good, Line)
    assert good.amount == D("-12.50")


@pytest.mark.parametrize(
    ("columns", "row", "column"),
    [
        ({"date": 1, "amount_debit": 2, "amount_credit": 3}, "2026-03-02;1,234;", 2),
        ({"date": 1, "amount_debit": 2, "amount_credit": 3}, "2026-03-02;;1,234", 3),
        ({"date": 1, "amount_debit": 2, "amount_credit": 3}, "2026-03-02;0;1,234", 3),
    ],
    ids=["debit", "credit", "credit-beside-a-zero-debit"],
)
def test_a_debit_or_credit_beyond_the_currency_is_listed(columns: dict[str, int], row: str, column: int) -> None:
    r = _rule({"columns": columns, "column_count": 3, "decimal_separator": ",", "default_currency": "EUR"})
    (bad,) = _csv(row + "\n", r)
    assert isinstance(bad, Rejected)
    assert (bad.column, bad.why) == (column, "amount_minor_unit")


def test_an_amount_a_dr_cr_column_signs_is_checked_too() -> None:
    r = _rule(
        {
            "columns": {"date": 1, "amount": 2, "dr_cr": 3},
            "column_count": 3,
            "dr_cr_values": {"debit": "Dr", "credit": "Cr"},
            "decimal_separator": ",",
            "default_currency": "INR",
        }
    )
    (bad,) = _csv("2026-03-02;1,500;Dr\n", r)
    assert isinstance(bad, Rejected)
    assert (bad.column, bad.why) == (2, "amount_minor_unit")


def test_a_flipped_rule_lists_the_same_amount() -> None:
    r = _rule({**SINGLE, "decimal_separator": ",", "default_currency": "USD", "sign": "flip"})
    (bad,) = _csv("2026-03-02;SHOP;1,234\n", r)
    assert isinstance(bad, Rejected)
    assert bad.why == "amount_minor_unit"


@pytest.mark.parametrize(
    ("currency", "text", "read"),
    [
        ("KWD", "-1,234", "-1.234"),
        ("JPY", "1500,00", "1500.00"),
        ("USD", "-12,5", "-12.5"),
        ("XAU", "1,23456", "1.23456"),
        ("XYZ", "1,234", "1.234"),
        (None, "1,234", "1.234"),
    ],
    ids=["kwd-three", "jpy-zeros", "usd-one", "metal-unchecked", "not-iso-unchecked", "no-currency-unchecked"],
)
def test_an_amount_within_its_currency_or_with_none_to_check_reads(currency: str | None, text: str, read: str) -> None:
    data: dict[str, Any] = {**SINGLE, "decimal_separator": ","}
    if currency is not None:
        data["default_currency"] = currency
    (line,) = _csv(f"2026-03-02;SHOP;{text}\n", _rule(data))
    assert isinstance(line, Line)
    assert str(line.amount) == read


def test_the_callers_currency_is_checked_when_the_rule_states_none() -> None:
    r = _rule({**SINGLE, "decimal_separator": ","})
    (bad,) = _csv("2026-03-02;SHOP;-1,234\n", r, currency="USD")
    assert isinstance(bad, Rejected)
    assert bad.why == "amount_minor_unit"
    (line,) = _csv("2026-03-02;SHOP;-1,234\n", r, currency="KWD")
    assert isinstance(line, Line)


def test_a_callers_currency_other_than_the_rules_is_a_programming_error() -> None:
    r = _rule({**SINGLE, "default_currency": "USD"})
    with pytest.raises(ValueError, match="currency"):
        for_statement(r, "EUR")
    assert for_statement(r, "USD") is r
    assert for_statement(r, None) is r
    assert len(_csv("2026-03-02;SHOP;1.00\n", r, currency="USD")) == 1


def test_a_balance_cell_beyond_the_currency_is_unreadable() -> None:
    r = _rule(
        {
            "columns": {"date": 1, "payee": 2, "amount": 3, "balance": 4},
            "column_count": 4,
            "decimal_separator": ",",
            "default_currency": "USD",
        }
    )
    (line,) = _csv("2026-03-02;SHOP;-12,50;1,234\n", r)
    assert isinstance(line, Line)
    assert isinstance(line.balance, Unreadable)
    assert line.balance.why == "amount_minor_unit"
    (stated,) = check_balance_column([line], flip=False).breaks
    assert stated.reason is not None
    assert stated.reason.why == "amount_minor_unit"


def test_a_balance_only_row_beyond_the_currency_is_listed() -> None:
    r = _rule(
        {
            "columns": {"date": 1, "payee": 2, "amount": 3, "balance": 4},
            "column_count": 4,
            "decimal_separator": ",",
            "default_currency": "USD",
        }
    )
    out = _csv("2026-03-01;OPENING;;1,234\n", r)
    assert not [o for o in out if isinstance(o, NotTransaction) and o.balance is not None]
    # listed with the Balance cell's own reason at its column, never "no amount" (S1503 verifier V-4)
    assert [(o.column, o.why, o.message) for o in out if isinstance(o, Rejected)] == [
        (4, AMOUNT_MINOR_UNIT.why, AMOUNT_MINOR_UNIT.message)
    ]


def test_a_spreadsheet_number_with_three_decimals_under_a_usd_rule_is_listed() -> None:
    data = xlsx(Sheet("S", [["2026-03-02", "SHOP", Fmt(1.234, "0.000")], ["2026-03-03", "CAFE", Fmt(12.5, "0.00")]]))
    r = _rule({**SINGLE, "default_currency": "USD"})
    result = read_rows(open_spreadsheet(io.BytesIO(data), r), r)
    assert not isinstance(result, ColumnsNotConfirmed)
    bad, good = list(result)
    assert isinstance(bad, Rejected)
    assert (bad.column, bad.why) == (3, "amount_minor_unit")
    assert isinstance(good, Line)
    assert good.amount == D("12.50")


def test_the_too_long_message_names_the_bound() -> None:
    assert f" {MAX_AMOUNT_DIGITS} digits" in AMOUNT_TOO_LONG.message


def test_a_balance_only_row_whose_balance_does_not_read_is_listed_with_its_reason() -> None:
    r = _rule({"columns": {"date": 1, "payee": 2, "amount": 3, "balance": 4}, "column_count": 4})
    (bad,) = _csv("2026-03-01;OPENING;;12,50\n", r)  # `12,50` under a `.` rule: its separators do not fit
    assert isinstance(bad, Rejected)
    assert (bad.column, bad.why) == (4, "amount_separators")


def test_a_spreadsheet_reads_the_callers_currency_as_the_rules() -> None:
    """S1503 verifier V-1 (probe p1): one file, one currency, one outcome whether the rule states it or the caller
    gives it: the sheet's money floor and the minor-unit check both read `for_statement`'s rule."""
    data = xlsx(Sheet("S", [["2026-03-02", "SHOP", Fmt(312.416666666667, "#,##0")]]))
    outcomes: list[list[Line | Rejected]] = []
    for r in (_rule({**SINGLE, "default_currency": "USD"}), for_statement(_rule(SINGLE), "USD")):
        result = read_rows(open_spreadsheet(io.BytesIO(data), r), r)
        assert not isinstance(result, ColumnsNotConfirmed)
        outcomes.append([o for o in result if isinstance(o, Line | Rejected)])
    assert outcomes[0] == outcomes[1]
    (line,) = outcomes[0]
    assert isinstance(line, Line)
    assert str(line.amount) == "312.42"


def test_a_general_format_cell_with_more_decimals_than_its_currency_is_listed() -> None:
    """S1503 verifier V-2 (probe p2; A-import IR13 n): a computed cell in General keeps its stored value, more decimals
    than USD has, so it is listed (refuse first: the user gives the cell a format, or fixes the rule), never rounded."""
    data = xlsx(Sheet("S", [["2026-03-02", "SHOP", 312.416666666667]]))
    r = _rule({**SINGLE, "default_currency": "USD"})
    result = read_rows(open_spreadsheet(io.BytesIO(data), r), r)
    assert not isinstance(result, ColumnsNotConfirmed)
    (bad,) = [o for o in result if isinstance(o, Line | Rejected)]
    assert isinstance(bad, Rejected)
    assert (bad.column, bad.why) == (3, "amount_minor_unit")
    assert "number format" in bad.message


def test_a_written_negative_zero_reads_as_zero() -> None:  # S1503 verifier V-3
    assert str(parse_amount("-0.00", ".")) == "0.00"
    read = parse_signed_amount("-0.00", ".")
    assert not isinstance(read, Unreadable)
    assert str(read[0]) == "0.00"


def test_a_flipped_zero_closing_has_no_sign() -> None:  # S1503 verifier V-3
    rows: list[RowOutcome] = [NotTransaction(1, NotTransactionWhy.NO_AMOUNT, balance=D("0.00"))]
    rows.append(_line(2, "2026-03-02", "0.00", "0.00"))
    s = check_balance_column(rows, flip=True)
    assert str(s.closing_ledger_sign) == "0.00"
