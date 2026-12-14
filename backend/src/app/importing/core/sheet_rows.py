"""A sheet's rows as the text the tabular reader reads (A-import slice I2, B.2 "Spreadsheets", IR9, IR13; CAP-IMP-XLS;
S0296).

A spreadsheet hands over rows of typed cells. The reader (`app.importing.core.tabular`) reads text, as from a CSV
file, so each cell is written as text here (`cell_text`), the sheet's table is cut out (`extent`, `table`), and the
rows go to `grid_rows` with the cells the file cannot vouch for (`GridRow.faults`). The spreadsheet adapter
(`app.importing.adapters.spreadsheet`) reads the file's parts and gives each row as the cells it holds (`SheetRow`),
sparse: an empty cell is never made, wherever the file puts it.

**A typed cell is read as what it is, never as the sheet shows it** (the cell's type is a fact the file states;
v0.3's SheetJS read the shown text, `raw: false`, the characterisation in S0296's journal):
- **a number** from the file's own digits (`number_value`: a `Decimal` from the cell's text, never a float, and within a
  double's range: `1E+400` or `1E-999999999` is no number Excel stored), at Excel's precision of 15 significant digits
  when the text has a fraction or an exponent (Excel stores a binary float and
  writes up to 17 digits: `0.30000000000000004` is Excel's 0.3), written plainly (no digit groups, no exponent) with
  the rule's decimal mark and a minus when negative, **at the scale its number format shows** (`shown_scale`; INV-06,
  the scale as written is the one the sheet shows): a cell holding fewer decimals is padded (`1234.5` under `#,##0.00`
  is `1234.50`), and one holding more is rounded half up, away from zero, as Excel shows it (`312.416666666667` under
  `0.00` is `312.42`, the figure the bank prints and its balance counts; `-0.125` is `-0.13`; owner, 2026-12-12:
  "What the sheet shows (Recommended)", `design/inbox/answered/20261212-sheet-cell-more-decimals-than-shown.md`,
  S0320; v0.3 read the same figure). The scale is that of the format's section the value takes (a negative value's
  own section when the format has one, as Excel picks it by the stored value; a zero the first section's): its fixed
  zeros after the point, and at most its `0`, `#` and `?` there; a trailing zero a `#` or `?` drops is dropped
  (`1234.501` under `0.0#` is `1234.5`), and a value that rounds to zero is a zero, never negative. In a column the
  rule reads as money (amount, debit, credit, Balance) the scale is never fewer decimals than the rule's currency has
  (ISO 4217's minor unit, `app.domain.minor_units`): `1234.5` shown `1,235` under `#,##0` is `1234.50` in an INR
  rule, so no money is lost (owner, 2026-12-13: "Never fewer than the currency (Recommended)"; S0320 fix). When the
  rule's currency gives no decimals to keep (no currency named, one with no minor unit such as `XAU`, or a code ISO
  4217 does not list such as `inr`), a money cell reads at the scale its section shows when that is 2 decimals or
  more (`312.416666666667` under `0.00` is `312.42`, as above), and keeps its stored value, padded to the sheet's
  fixed zeros, under a section showing fewer (`1234.5` under `#,##0` is `1234.5`), so no paise are lost (fix rounds 1
  and 2, verifier V2 and V2-1; the floor from the import account's currency is BL-0535); the adapter writes that text
  beside the cell's own (`SheetCell.money_text`) and `table` takes it in a money column. A
  section that shows no fixed scale (General, whose digits follow the column's width; text; a percent; scientific; a
  fraction; a section with no digit, which hides the value) keeps the value, as does a format with conditions whose
  sections show different scales (A-import IR13 n). A whole number under a format of zeros only (`000000`) is padded to
  it (`000101`, a cheque number, as the sheet shows it). A percent
  or scientific format shows another text than the cell holds (`5%` for 0.05, `1.23E+05` for 123456): the cell's value
  is read;
- **a date** (a number under a date format, or a `t="d"` cell) as its day, written in the rule's own `date_format` so
  the reader reads it back to that day (`app.domain.parse.write_date`), whatever format the sheet shows it in: the
  rule's `date_format` applies to dates written as text (v0.3's template said so: "If the spreadsheet stores dates as
  Excel date objects, this is ignored"; its parser did not). A serial is read on the workbook's own epoch (1900, with
  Excel's 29 February 1900, or 1904; `serial_datetime`); its day is the serial's whole part, so a time a hair before
  midnight stays on its own day; a serial with no day (below 1 in the 1900 system, Excel's 29 February 1900, past 9999)
  is written as a number, so a date column lists it. A day the rule's format cannot write (`%y` outside 1970-2069) is
  written as an ISO date, which does not fit the format, so the row is listed;
- **true and false** as `TRUE` and `FALSE`, an error as its code (`#N/A`); **text** as written (no trimming here).

**A sign the format shows** (`shown_sign`, `shown_by_word`, `_sign_fault`; S0296 RT-5, red team run 2 N4, V3-6, R4-2):
a number whose format section for it shows a debit or a credit that contradicts what the rule says of it is a fault,
so its row is listed when the cell is in a column the rule reads as money (the user and v0.3 saw the other side): in a
split layout, a credit mark on its debit column or a debit mark on its credit column (a column labelled with its own
side, `" Dr"` on debits, reads); in a `dr_cr` layout, a mark contradicting its row's indicator; in a single amount
column, parentheses, a minus or a plus that the value's own sign does not have; in a Balance column only a sign,
never a word (its Dr labels an overdraft). **A Dr or Cr word alone names its side as written** (owner, 2026-12-13:
"(b) for F1"; S0321 fix round 1): in an amount, debit or credit column, `table` writes the word after the number's
size (`500.00 Dr` for a stored +500 shown so, `1000.00 Cr` for a stored -1000 shown `1,000.00 Cr`), as a CSV writes
it, and the tabular reader reads it as it reads the text: Dr money out, Cr money in, under any rule `sign`; so a
number shown `500.00 Dr` and the text `500.00 Dr` read alike, and a bank's CSV and XLSX read alike with the same
rule. A format's `Db`, `Debit` and `Credit` are read as Dr and Cr, where the amount parser takes only Dr and Cr and
lists a CSV text `500.00 Debit` as not a number (loud; A-import IR13 c). A word is alone
when every other word the section shows is a currency mark the amount parser takes (`Rs.`, `INR`); a debit or credit
word among other words (`"Debit Card "`) is judged as a sign, against the value before any flip, so a mismatch is
listed (RT3-2: loud, never a wrong amount). **A section showing two signs**, a debit or credit word with a minus,
a plus or parentheses (`-500.00 Dr`, `+500.00 Cr`, a one-section format's negative, where Excel writes its own minus
before the word; `shows_two_signs`), is listed in an amount, debit or credit column (`amount_two_signs`), as the CSV
text it shows is (verifier V2-2; S0321 fix round 2); in a Balance column it is judged by its sign only, as below,
and keeps its stored value (A-import IR13 c). The section is read as Excel
reads it: its literal characters, quoted text and escaped characters are all shown (escaped parentheses or minus,
quoted `"("`, `" Dr"`, `"Debit"`), a spacing pair (`_(`) and a fill (`*-`) show no character of their own, and a
scientific exponent's sign (`0.00E-00`) is no value sign. On a positive value, parentheses, a minus or a debit word
(Dr, Db, Debit) show a debit; on a negative one, a plus or a credit word (Cr, Credit) shows a credit, and a one-section
format shows Excel's own minus. A negative value under a format that hides its sign (`#,##0.00;#,##0.00`) has no
marker, so it is read with its own sign (IR13 c). A format with conditions (`[>=100000]`) is not judged for a sign;
one that shows a debit or credit word in any section (`[>0]#,##0.00" Dr";[<0]#,##0.00" Cr"`) is listed in an amount,
debit or credit column (`format_side_unchecked`, `shows_unchecked_side`), never read, as the side its conditions pick
is never worked out (owner, 2026-12-14, option 1; verifier V3-1); a Balance and other columns read its value. Each cell
format's facts are worked out once (`number_format`, `NumberFormat`), and a format longer than Excel's 255 characters
makes the file unreadable (R2-1: a format of a million characters cost 1.9 s for every cell using it).

**The table** (`extent`, `table`; S0296 V2): rows and columns are counted from the sheet's **stated range** (its
`<dimension>`), as v0.3's SheetJS counted them, so a v0.3 rule reads the same rows and columns, the stated range's
blank last rows included. A value outside the stated range makes the file unreadable: SheetJS dropped it silently, and
reading it would move the rows and columns the rule counts. A sheet with no stated range, a range that cannot be read,
or a single-cell one (Apache POI's streaming writer states `A1` for every sheet; v0.3 read nothing past A1 of such a
file) is counted from its values: from the first row and column holding a value to the last row holding one. A value is
a cell whose text is not empty after trimming, or a cell with a fault. A row's empty cells after its last value are not
cells (a sheet has no separator to lose), so a row is padded to the rule's `column_count`, and a row with a value
beyond it is kept whole, so the reader lists it for its width. A row the file leaves out is a blank row.

**What a spreadsheet cannot hold makes the file unreadable** (Excel's own limits, never the file's size: A-import B.3,
the owner's T6-T8): a row past 1,048,576, a column past 16,384 (XFD), a cell of more than 32,767 characters, rows or
cells out of order or repeated (Excel writes them in order, once); and a row whose cells hold more than 131,072
characters in all (the CSV reader's cell limit, 128 Ki: no statement row comes near it, and a row of 16,384 references
to one long shared string would otherwise cost each pass 537 million characters, S0296 RT-1). Each pass checks every
row, and a value outside the table found in a later pass (the file changed while it was read) makes the file
unreadable, so no pass drops a row silently.

Memory and time: a row holds at most its cells with something in them (each at most 32,767 characters, together at
most 131,072 before it is refused); a blank row is made only between two rows the file gives, never for a far row number
before it is checked. Each pass is linear in the rows the table spans.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Context, Decimal
from typing import Final

from app.domain.dates import wall_day
from app.domain.minor_units import minor_unit
from app.domain.money import plain
from app.domain.parse import AMOUNT_TWO_SIGNS, DecimalMark, Unreadable, is_currency_word, write_date
from app.importing.core.buckets import UnreadableFile
from app.importing.core.rows import GridRow
from app.importing.rules.model import DebitCredit, TabularRule

__all__ = [
    "CHART",
    "DAMAGED",
    "FORMAT_SIDE_UNCHECKED",
    "FORMAT_TOO_LONG",
    "FORMULA_NOT_RECALCULATED",
    "FORMULA_NOT_SAVED",
    "MAX_CELL",
    "MAX_COLUMNS",
    "MAX_FORMAT",
    "MAX_ROWS",
    "MAX_ROW_TEXT",
    "NOT_VALID",
    "SIGN_SHOWN_DIFFERS",
    "CellValue",
    "NumberFormat",
    "Range",
    "SheetCell",
    "SheetRow",
    "builtin_formats",
    "cell_text",
    "double_value",
    "extent",
    "is_date_format",
    "no_such_sheet",
    "number_format",
    "number_held",
    "number_value",
    "parse_range",
    "serial_datetime",
    "sheet_cell",
    "sheet_named_twice",
    "shown_by_word",
    "shown_scale",
    "shown_sign",
    "shows_two_signs",
    "shows_unchecked_side",
    "table",
]


def builtin_formats() -> dict[int, str]:
    """The built-in number formats by number, which a workbook uses without writing them (ECMA-376 Part 1, 18.8.30;
    the old binary XLS numbers its built-in formats alike; the East Asian dates as one date). A fresh table each call
    (no module-level mutable state)."""
    return {
        0: "General",
        1: "0",
        2: "0.00",
        3: "#,##0",
        4: "#,##0.00",
        5: '"$"#,##0_);("$"#,##0)',
        6: '"$"#,##0_);[Red]("$"#,##0)',
        7: '"$"#,##0.00_);("$"#,##0.00)',
        8: '"$"#,##0.00_);[Red]("$"#,##0.00)',
        9: "0%",
        10: "0.00%",
        11: "0.00E+00",
        12: "# ?/?",
        13: "# ??/??",
        14: "mm-dd-yy",
        15: "d-mmm-yy",
        16: "d-mmm",
        17: "mmm-yy",
        18: "h:mm AM/PM",
        19: "h:mm:ss AM/PM",
        20: "h:mm",
        21: "h:mm:ss",
        22: "m/d/yy h:mm",
        37: "#,##0 ;(#,##0)",
        38: "#,##0 ;[Red](#,##0)",
        39: "#,##0.00;(#,##0.00)",
        40: "#,##0.00;[Red](#,##0.00)",
        41: '_(* #,##0_);_(* \\(#,##0\\);_(* "-"_);_(@_)',
        42: '_("$"* #,##0_);_("$"* \\(#,##0\\);_("$"* "-"_);_(@_)',
        43: '_(* #,##0.00_);_(* \\(#,##0.00\\);_(* "-"??_);_(@_)',
        44: '_("$"* #,##0.00_);_("$"* \\(#,##0.00\\);_("$"* "-"??_);_(@_)',
        45: "mm:ss",
        46: "[h]:mm:ss",
        47: "mmss.0",
        48: "##0.0E+0",
        49: "@",
        **dict.fromkeys((*range(27, 37), *range(50, 59)), "yyyy-mm-dd"),  # the East Asian built-in dates
    }


type CellValue = str | bool | Decimal | date | None
"""What a sheet's cell holds, as the adapter reads it (a `datetime` is a `date`)."""

MAX_ROWS: Final = 1_048_576
MAX_COLUMNS: Final = 16_384
MAX_CELL: Final = 32_767
MAX_ROW_TEXT: Final = 128 * 1024
NOT_VALID: Final = (
    "The file is not a valid spreadsheet: a row or a column lies beyond the last a spreadsheet has, or a cell holds "
    "more than 32,767 characters."
)
_OUT_OF_ORDER: Final = "The file is not a valid spreadsheet: its rows or cells are out of order or repeated."
_ROW_TOO_LONG: Final = "The file has a row holding more than 131,072 characters in all, which no statement row does."
_OUTSIDE_RANGE: Final = (
    "The file has values outside the range it states for its sheet. Open it in a spreadsheet program and save it again."
)
_CHANGED: Final = "The file changed while it was read."
FORMAT_TOO_LONG: Final = "The file is not a valid spreadsheet: a number format is longer than 255 characters."

DAMAGED: Final = (
    "The file is not a spreadsheet Finzytrack can read: it is damaged, protected, or uses parts it does not read."
)
CHART: Final = "The rule's sheet holds a chart, not a table."


def no_such_sheet(sheet: int | str) -> str:
    """Why a workbook with no sheet the rule names cannot be read (both spreadsheet formats)."""
    if isinstance(sheet, str):
        return f'The spreadsheet has no sheet named "{sheet}".'
    return f"The spreadsheet has no sheet at the rule's sheet_index {sheet} (the first sheet is 0)."


def sheet_named_twice(sheet: str) -> str:
    """Why a workbook with two sheets named exactly as the rule's `sheet_name` cannot be read (R7-3)."""
    return (
        f'The spreadsheet has more than one sheet named "{sheet}". '
        "Rename one of them, or choose the sheet by its number (sheet_index)."
    )


FORMULA_NOT_SAVED: Final = Unreadable(
    "formula_no_saved_value", "The cell is a formula whose result the file did not save."
)
FORMULA_NOT_RECALCULATED: Final = Unreadable(
    "formula_not_recalculated",
    "The workbook says its formulas must be calculated again, so this cell's saved result may be out of date. Open "
    "the file in Excel or LibreOffice, save it, then import it again.",
)
SIGN_SHOWN_DIFFERS: Final = Unreadable(
    "format_sign_differs",
    "The cell's format shows a debit or credit (such as Dr or parentheses) that disagrees with its column or with "
    "the amount's sign.",
)
FORMAT_SIDE_UNCHECKED: Final = Unreadable(
    "format_side_unchecked",
    "The cell's number format has conditions and shows Dr or Cr, which cannot be checked. Change the column's number "
    "format, or export the statement as CSV.",
)

_PRECISION: Final = 15  # Excel's significant digits
_SHOWN_WITHOUT_CURRENCY: Final = 2  # with no currency known, a money cell is rounded only to 2 decimals or more
_LAST_SERIAL: Final = 2958465  # 9999-12-31, Excel's last day
MAX_FORMAT: Final = 255  # Excel's longest number format
_NUMBER: Final = re.compile(r"-?[0-9]+(\.[0-9]+)?([eE][+-]?[0-9]{1,3})?")  # a double's exponent: 3 digits (RT3-1)
_CONDITION: Final = re.compile(r"\[\s*[<>=]")
_DEBIT_WORD: Final = re.compile(r"(?i)(?<![a-z])(dr|db|debit)(?![a-z])")
_CREDIT_WORD: Final = re.compile(r"(?i)(?<![a-z])(cr|credit)(?![a-z])")
_SIDE_WORD: Final = re.compile(r"(?i)dr|db|debit|cr|credit")
_LETTERS: Final = re.compile(r"[^\W\d_]+")
_EXPONENT: Final = re.compile(r"[Ee][+-]")
_DATE_LETTERS: Final = re.compile(r"[dmhysDMHYS]")
_ELAPSED: Final = re.compile(r"(?i)\[(h+|m+|s+)\]")
_RANGE: Final = re.compile(r"\$?([A-Z]{1,3})\$?([0-9]{1,7}):\$?([A-Z]{1,3})\$?([0-9]{1,7})")


@dataclass(frozen=True, slots=True)
class SheetCell:
    """A cell the file gives: its 1-based column in the sheet, its text, why the file cannot vouch for it, and for a
    number the sign its format shows (None: none of its own), the sign of its value (-1, 0, 1), and whether the shown
    sign is a debit or credit word alone (`shown_by_word`), which `table` writes into an amount's text, and whether its
    section shows two signs (`shows_two_signs`), which an amount column lists, and whether its format has conditions
    and shows a debit or credit word (`shows_unchecked_side`), which an amount column lists too."""

    column: int
    text: str
    fault: Unreadable | None = None
    shown_sign: int | None = None
    value_sign: int = 0
    shown_word: bool = False
    money_text: str | None = None  # the text in a money column when it differs (the currency's decimals; S0320 fix)
    two_signs: bool = False
    unchecked_side: bool = False


type SheetRow = tuple[int, Sequence[SheetCell]]
"""A row the file gives: its 1-based number in the sheet and its cells, in the file's order."""


@dataclass(frozen=True, slots=True)
class Range:
    """A block of the sheet, in its own numbers from 1."""

    first_row: int
    first_column: int
    last_row: int
    last_column: int


# --- cells ------------------------------------------------------------------------------------------------------------


def number_value(text: str) -> Decimal | None:
    """The number a numeric cell's text writes (ASCII digits, an optional minus, fraction and exponent; never `1_000`
    or another script's digits, which Python's own `int` would take), at Excel's 15 significant digits when it has a
    fraction or an exponent; None when the text is no such number, or one beyond a double's range (Excel stores every
    number as a double: 4.9406564584124654E-324 to 1.7976931348623157E+308, its size compared exactly), so a hostile
    `1E+1000000` is refused, never an overflow. An exponent has at most 3 digits, as a double's does, so `Decimal`
    never sees one past its own limit (RT3-1: `1E+9999999999999999999` raised InvalidOperation)."""
    if not _NUMBER.fullmatch(text):
        return None
    number = Decimal(text)  # exact: the cell's own written digits, matched above
    if not number.is_zero() and not _within_a_double(number):
        return None  # beyond a double: no cell Excel wrote (S0296 R2-2, R2-4, V3-8)
    if "." in text or "e" in text or "E" in text:
        number = Context(prec=_PRECISION, rounding=ROUND_HALF_EVEN).plus(number).normalize()  # a new context: mutable
    return number


def double_value(value: float) -> Decimal | None:
    """The number a double holds (an old XLS stores a number cell as one), at Excel's 15 significant digits, rounded
    from the double's exact binary value (half to even, as `number_value` rounds a cell's text); None for a NaN or an
    infinity, which Excel never stores (S0332, BL-0512). INV-06's one named exception (owner, 2026-12-14): the double
    is converted here, exactly, where the file is read, and never computed with as a float; `check_money_dates.py`
    allows the `Decimal` of it in this function only, by its name."""
    if not math.isfinite(value):
        return None
    return Context(prec=_PRECISION, rounding=ROUND_HALF_EVEN).plus(Decimal(value)).normalize()  # a new context


def _within_a_double(number: Decimal) -> bool:
    """Whether a non-zero number's size lies in a double's range: 4.9406564584124654E-324 (the smallest subnormal) to
    1.7976931348623157E+308 (the largest), compared exactly as decimals (V3-8)."""
    size = number.copy_abs()
    return Decimal("4.9406564584124654E-324") <= size <= Decimal("1.7976931348623157E+308")


def cell_text(value: CellValue, shown: NumberFormat | str, rule: TabularRule, *, money: bool = False) -> str:
    """The text the reader reads for a cell holding `value` shown through a number format (module docstring); in a
    money column (`money`), a number is never written with fewer decimals than the rule's currency has."""
    match value:
        case None:
            return ""
        case bool():
            return "TRUE" if value else "FALSE"
        case str():
            return value
        case Decimal():
            fmt = shown if isinstance(shown, NumberFormat) else number_format(shown)
            if not money:
                return _number(value, fmt, rule.decimal_mark)
            return _number(value, fmt, rule.decimal_mark, floor=_currency_decimals(rule), money=True)
        case date():
            day = wall_day(value)
            clock = (value.hour, value.minute, value.second) if isinstance(value, datetime) else (0, 0, 0)
            return write_date(day, rule.date_format, clock) or day.isoformat()


def _currency_decimals(rule: TabularRule) -> int | None:
    """The decimals the rule's currency has (ISO 4217's minor unit), or None: no currency, one with no minor unit, or a
    code ISO 4217 does not list (`inr`: a currency is written in capitals, by Beancount and by OFX; it is never
    guessed)."""
    return minor_unit(rule.default_currency) if rule.default_currency is not None else None


def _number(
    value: Decimal, fmt: NumberFormat, mark: DecimalMark, *, floor: int | None = None, money: bool = False
) -> str:
    """A number's text at the scale its section shows; in a money column (`money`) never fewer decimals than `floor`,
    the currency's, and with no floor (no currency known) rounded only to 2 decimals or more, else the stored value
    (S0320 fix rounds 1 and 2, V2 and V2-1)."""
    if not value.is_finite():
        return str(value)  # written so the reader lists it
    scale = fmt.negative_scale if value < 0 else fmt.positive_scale
    if scale is not None and floor is not None:
        scale = (max(scale[0], floor), max(scale[1], floor))  # never fewer than the currency's (S0320 fix)
    exponent = value.as_tuple().exponent  # an int: the value is finite
    rounded = False
    may_round = not money or floor is not None or (scale is not None and scale[1] >= _SHOWN_WITHOUT_CURRENCY)
    if may_round and scale is not None and isinstance(exponent, int) and exponent < -scale[1]:
        value, rounded = _shown(value, scale[1]), True
    if value.is_zero():
        value = value.copy_abs()  # a zero is never negative
    text = plain(value)  # the kernel's one home of a number's plain text (EP-23)
    sign, text = ("-", text[1:]) if text.startswith("-") else ("", text)
    whole, _, fraction = text.partition(".")
    if rounded:
        fraction = fraction.rstrip("0")  # a `#` or `?` shows no trailing zero; the fixed zeros are padded below
    if scale is not None and len(fraction) < scale[0]:
        fraction += "0" * (scale[0] - len(fraction))
    if not fraction and fmt.zero_pad:
        whole = whole.rjust(fmt.zero_pad, "0")  # a zero-padded whole number (`000000`)
    return sign + whole + (mark + fraction if fraction else "")


def _shown(value: Decimal, most: int) -> Decimal:
    """`value` rounded half up (away from zero) to `most` decimals, as Excel shows it; exact, in a context wide enough
    for the value's own digits and a carry, so no quantize ever runs out of digits."""
    context = Context(prec=len(value.as_tuple().digits) + 1, rounding=ROUND_HALF_UP)
    return value.quantize(Decimal(1).scaleb(-most), context=context)


def number_held(number: Decimal, fmt: NumberFormat, date1904: bool) -> tuple[CellValue, NumberFormat, bool]:
    """What a number cell holds as the reader reads it, the format it is written through, and whether the sign its
    format shows is judged (`sheet_cell`): under a date format its day on the workbook's epoch (`serial_datetime`), or,
    when the serial names no day, the number through General, so a date column lists it; else the number through its
    own format, its sign judged. One rule for both spreadsheet formats (XLSX and the old binary XLS, BL-0512)."""
    if not fmt.is_date:
        return number, fmt, True
    when = serial_datetime(number, date1904)
    return (when, fmt, False) if when is not None else (number, number_format("General"), False)


def sheet_cell(
    column: int, held: CellValue, fmt: NumberFormat, rule: TabularRule, fault: Unreadable | None, *, signs: bool
) -> SheetCell | None:
    """A cell as the text the reader reads, with its fault and, for a number whose sign is judged (`signs`), the sign
    facts of its format's section (module docstring); None for a cell holding nothing. Raises `UnreadableFile` for a
    cell over 32,767 characters."""
    text = cell_text(held, fmt, rule)
    if len(text) > MAX_CELL:
        raise UnreadableFile(NOT_VALID)
    if not text and fault is None:
        return None
    shown: int | None = None
    value_sign = 0
    word = two_signs = unchecked = False
    if signs and isinstance(held, Decimal):
        shown = shown_sign(fmt, held)  # judged against the column's side by the table
        word = shown_by_word(fmt, held)
        two_signs = shows_two_signs(fmt, held)
        unchecked = shows_unchecked_side(fmt)
        value_sign = 0 if held.is_zero() else (1 if held > 0 else -1)
    money = cell_text(held, fmt, rule, money=True) if isinstance(held, Decimal) else text
    money_text = money if money != text else None
    return SheetCell(column, text, fault, shown, value_sign, word, money_text, two_signs, unchecked)


type Scale = tuple[int, int]
"""The decimals a format's section shows: its fixed zeros after the point, and the most it shows (with `#` and `?`)."""


@dataclass(frozen=True, slots=True)
class NumberFormat:
    """A number format's facts, worked out once per cell format (`number_format`; S0296 R2-1): whether it shows a
    date, the scale its section for a positive (or zero) and for a negative value shows (`shown_scale`; S0320), the
    width it pads a whole number to with zeros (0 for none), and the sign its section for a positive and for a
    negative value shows (`shown_sign`), and whether that sign is shown only by a debit or credit word
    (`shown_by_word`)."""

    code: str
    is_date: bool
    positive_scale: Scale | None
    negative_scale: Scale | None
    zero_pad: int
    positive_sign: int | None
    negative_sign: int | None
    positive_word: bool = False
    negative_word: bool = False
    positive_two_signs: bool = False
    negative_two_signs: bool = False
    unchecked_side: bool = False


def number_format(code: str) -> NumberFormat:
    """The facts of a number format; raises `UnreadableFile` for one longer than Excel allows (255 characters)."""
    if len(code) > MAX_FORMAT:
        raise UnreadableFile(FORMAT_TOO_LONG)
    section = _stripped(_sections(code)[0])
    positive, negative = _section_mark(code, positive=True), _section_mark(code, positive=False)
    positive_scale, negative_scale = _section_scales(code)
    return NumberFormat(
        code=code,
        is_date=is_date_format(code),
        positive_scale=positive_scale,
        negative_scale=negative_scale,
        zero_pad=len(section) if section and set(section) == {"0"} else 0,
        positive_sign=positive[0] if positive else None,
        negative_sign=negative[0] if negative else None,
        positive_word=positive[1] if positive else False,
        negative_word=negative[1] if negative else False,
        positive_two_signs=_two_signs(code, positive=True),
        negative_two_signs=_two_signs(code, positive=False),
        unchecked_side=_unchecked_side(code),
    )


def shown_scale(shown: NumberFormat | str, value: Decimal) -> Scale | None:
    """The scale the format's section for `value` shows (a negative value's own section when the format has one; a
    zero's is the first section's), or None when it states none (module docstring; S0320)."""
    fmt = shown if isinstance(shown, NumberFormat) else number_format(shown)
    return fmt.negative_scale if value.is_finite() and value < 0 else fmt.positive_scale


def _section_scales(code: str) -> tuple[Scale | None, Scale | None]:
    """The scale of the section a positive (or zero) value takes and of the one a negative value takes. A format with
    conditions picks its section by them, so its scale is the one every section that shows one agrees on, else none."""
    sections = _sections(code)
    if any(_CONDITION.search(s) for s in sections):
        scales = {scale for s in sections if (scale := _scale(s)) is not None}
        agreed = scales.pop() if len(scales) == 1 else None
        return agreed, agreed
    first = _scale(sections[0])
    return first, (_scale(sections[1]) if len(sections) > 1 else first)


def _scale(section: str) -> Scale | None:
    """The decimals a section shows: the fixed zeros after the point and all its `0`, `#` and `?` there; None when it
    shows no fixed decimals of the value (General, text, percent, scientific, a fraction, no digit at all)."""
    shown = _stripped(section)
    if not shown or shown.casefold() == "general" or any(c in shown for c in "%/@Ee"):
        return None
    if "." not in shown:
        return (0, 0) if any(c in shown for c in "0#?") else None
    fixed = most = 0
    for c in shown.partition(".")[2]:
        if c not in "0#?,":
            break
        fixed += c == "0"
        most += c != ","
    return fixed, most


def shown_sign(shown: NumberFormat | str, value: Decimal) -> int | None:
    """The sign the format's section for `value` shows (-1 or +1), or None when it shows none of its own or cannot be
    judged (module docstring)."""
    if not value.is_finite() or value.is_zero():
        return None
    fmt = shown if isinstance(shown, NumberFormat) else number_format(shown)
    return fmt.negative_sign if value < 0 else fmt.positive_sign


def shown_by_word(shown: NumberFormat | str, value: Decimal) -> bool:
    """Whether the sign the format's section for `value` shows is shown only by a debit or credit word (Dr, Cr, Debit,
    Credit) standing alone (no other word but a currency mark), with no minus, plus or parentheses: a side named, not
    a number's sign (`_sign_fault`, `table`; S0296 R4-2, S0321 fix round 1)."""
    if shown_sign(shown, value) is None:
        return False
    fmt = shown if isinstance(shown, NumberFormat) else number_format(shown)
    return fmt.negative_word if value < 0 else fmt.positive_word


def shows_two_signs(shown: NumberFormat | str, value: Decimal) -> bool:
    """Whether the format's section for `value` shows it with two signs, a minus, plus or parentheses and a debit or
    credit word (`-500.00 Dr`; `_two_signs`). A zero takes the first section, which shows two signs only when that
    section itself writes a sign beside a word (`+0.00 Cr`), as the CSV text would."""
    if not value.is_finite():
        return False
    fmt = shown if isinstance(shown, NumberFormat) else number_format(shown)
    return fmt.negative_two_signs if value < 0 else fmt.positive_two_signs


def shows_unchecked_side(shown: NumberFormat | str) -> bool:
    """Whether the format has conditions (`[<0]`) and shows a debit or credit word (Dr, Db, Debit, Cr, Credit) in any
    of its sections: the section a value takes is picked by the conditions, which are never evaluated, so the side
    the word names cannot be checked, and an amount, debit or credit column lists the cell (owner, 2026-12-14: "As
    recommended for all 5 open questions", option 1 of `answered/20261213-conditional-format-side-word.md`;
    verifier V3-1)."""
    fmt = shown if isinstance(shown, NumberFormat) else number_format(shown)
    return fmt.unchecked_side


def _unchecked_side(code: str) -> bool:
    sections = _sections(code)
    if not any(_CONDITION.search(s) for s in sections):
        return False
    shown = " ".join(" ".join(_pieces(s)) for s in sections)
    return bool(_DEBIT_WORD.search(shown) or _CREDIT_WORD.search(shown))


def _section_mark(code: str, *, positive: bool) -> tuple[int, bool] | None:
    """The sign the section a positive (or negative) value takes shows, and whether only a debit or credit word shows
    it, alone among the section's words but currency marks (`is_currency_word`), read as Excel reads a format's text:
    its literal characters, quoted text and escaped characters are all shown; a spacing pair (`_(`) and a fill (`*-`)
    show no character of their own; a scientific exponent's sign (`E-00`) is no value sign."""
    section = _section_shown(code, positive=positive)
    if section is None:
        return None
    shown, excels_minus = section
    if excels_minus:
        return (-1, False)  # one section: Excel writes the minus itself, the number's own sign
    minus = ("(" in shown and ")" in shown) or "-" in shown
    plus = "+" in shown
    debit, credit = bool(_DEBIT_WORD.search(shown)), bool(_CREDIT_WORD.search(shown))
    negative, positive_mark = minus or debit, plus or credit
    if negative == positive_mark:
        return None
    alone = all(_SIDE_WORD.fullmatch(w) or is_currency_word(w) for w in _LETTERS.findall(shown))
    return (-1 if negative else 1), not (minus or plus) and alone


def _section_shown(code: str, *, positive: bool) -> tuple[str, bool] | None:
    """The characters the section a positive (or negative) value takes shows, read as Excel reads a format's text
    (`_section_mark`), and whether Excel writes its own minus before them (a negative value under a one-section
    format); None for a format with conditions, which is not judged."""
    sections = _sections(code)
    if any(_CONDITION.search(s) for s in sections):
        return None
    one = len(sections) < 2
    literal, quoted = _pieces(sections[0] if positive or one else sections[1])
    return _EXPONENT.sub("", literal) + " " + quoted, one and not positive


def _two_signs(code: str, *, positive: bool) -> bool:
    """Whether the section a positive (or negative) value takes shows a debit or credit word and a number's sign
    together (`-500.00 Dr`, `+500.00 Cr`, `(500.00) Dr`; a one-section format's negative, Excel's own minus before a
    word): two signs, which the amount parser lists in a CSV text (verifier V2-2, BL-0537)."""
    section = _section_shown(code, positive=positive)
    if section is None:
        return False
    shown, excels_minus = section
    word = bool(_DEBIT_WORD.search(shown) or _CREDIT_WORD.search(shown))
    sign = excels_minus or ("(" in shown and ")" in shown) or "-" in shown or "+" in shown
    return word and sign


def is_date_format(number_format: str) -> bool:
    """Whether a number shown through this format is a date or a time (Excel's rule: a day, month, year, hour, minute
    or second letter outside quoted text, escapes and brackets; an elapsed time `[h]` counts)."""
    section = _sections(number_format)[0]
    if section.strip().casefold() == "general":
        return False
    if _ELAPSED.search(section):
        return True
    return bool(_DATE_LETTERS.search(_stripped(section)))


def serial_datetime(serial: Decimal, date1904: bool) -> datetime | None:
    """The wall date and time an Excel serial names on the workbook's epoch, its day the serial's whole part; None when
    it names no day (module docstring)."""
    if not serial.is_finite() or serial > _LAST_SERIAL:
        return None  # checked before any arithmetic: a serial of a million digits costs nothing (R2-2)
    if serial < (0 if date1904 else 1) or (not date1904 and 60 <= serial < 61):
        return None
    day = int(serial)
    seconds = min(int(((serial - day) * 86400).to_integral_value(ROUND_HALF_EVEN)), 86399)
    if date1904:
        base = date(1904, 1, 1)
    elif serial < 60:
        base = date(1899, 12, 31)
    else:
        base = date(1899, 12, 30)  # past Excel's 29 February 1900, serial 60, which never was
    try:
        when = base + timedelta(days=day)
    except OverflowError:
        return None
    return datetime.combine(when, time(seconds // 3600, seconds % 3600 // 60, seconds % 60))


def _sections(number_format: str) -> list[str]:
    """The format's sections (positive; negative; zero; text), split at `;` outside quoted text, escapes and
    brackets."""
    sections: list[str] = []
    start = i = 0
    while i < len(number_format):
        c = number_format[i]
        if c == '"':
            end = number_format.find('"', i + 1)
            i = len(number_format) if end < 0 else end + 1
            continue
        if c == "[":
            end = number_format.find("]", i + 1)
            i = len(number_format) if end < 0 else end + 1
            continue
        if c == "\\":
            i += 2
            continue
        if c == ";":
            sections.append(number_format[start:i])
            start = i + 1
        i += 1
    sections.append(number_format[start:])
    return sections


def _pieces(section: str) -> tuple[str, str]:
    """A section's literal characters (outside quotes, escapes and brackets, without the spacing and fill pairs `_x`
    and `*x`), and its quoted and escaped text."""
    literal: list[str] = []
    quoted: list[str] = []
    i = 0
    while i < len(section):
        c = section[i]
        if c == '"':
            end = section.find('"', i + 1)
            end = len(section) if end < 0 else end
            quoted.append(section[i + 1 : end] + " ")
            i = end + 1
        elif c == "[":
            end = section.find("]", i + 1)
            i = len(section) if end < 0 else end + 1
        elif c == "\\":
            quoted.append(section[i + 1 : i + 2])
            i += 2
        elif c in "_*":
            i += 2
        else:
            literal.append(c)
            i += 1
    return "".join(literal), "".join(quoted)


def _stripped(section: str) -> str:
    return _pieces(section)[0].strip()


# --- the table --------------------------------------------------------------------------------------------------------


def parse_range(ref: str) -> Range | None:
    """The block a stated range writes (`A1:G49`), or None when it cannot be read, runs backwards, or is one cell
    (module docstring)."""
    match = _RANGE.fullmatch(ref.strip().upper())
    if match is None:
        return None
    first_column, first_row = _column_number(match[1]), int(match[2])
    last_column, last_row = _column_number(match[3]), int(match[4])
    if not 1 <= first_row <= last_row or not 1 <= first_column <= last_column:
        return None
    if (first_row, first_column) == (last_row, last_column):
        return None
    if last_row > MAX_ROWS or last_column > MAX_COLUMNS:
        raise UnreadableFile(NOT_VALID)
    return Range(first_row, first_column, last_row, last_column)


def _column_number(letters: str) -> int:
    number = 0
    for c in letters:
        number = number * 26 + ord(c) - 64
    return number


def extent(rows: Iterable[SheetRow], stated: Range | None) -> Range | None:
    """The sheet's table: its stated range, refused when a value lies outside it; else the range of its values; None
    for a sheet with no value and no stated range (module docstring). Raises `UnreadableFile` for what a spreadsheet
    cannot hold."""
    first_row = last_row = 0
    first_column = MAX_COLUMNS + 1
    last_column = 0
    for number, cells in _checked(rows):
        held = [cell.column for cell in cells if _holds(cell)]
        if not held:
            continue
        first_row = first_row or number
        last_row = number
        first_column = min(first_column, held[0])
        last_column = max(last_column, held[-1])
    if stated is not None:
        if first_row and not (
            stated.first_row <= first_row
            and last_row <= stated.last_row
            and stated.first_column <= first_column
            and last_column <= stated.last_column
        ):
            raise UnreadableFile(_OUTSIDE_RANGE)
        return stated
    return Range(first_row, first_column, last_row, last_column) if first_row else None


def table(rows: Iterable[SheetRow], where: Range | None, rule: TabularRule) -> Iterator[GridRow]:
    """The table's rows from its first, each from its first column, padded to the rule's `column_count`, with the
    faults of the cells in the columns the rule reads as a date or money (module docstring); `where` is the `extent` of
    the same rows."""
    watched = _money_and_date_columns(rule)
    money = _money_columns(rule)
    amounts = _amount_columns(rule)
    count = rule.column_count or 0
    blank = GridRow(("",) * count)
    expected = where.first_row if where is not None else 0
    for number, cells in _checked(rows):
        held = [cell for cell in cells if _holds(cell)]
        if where is None or not where.first_row <= number <= where.last_row:
            if held:
                raise UnreadableFile(_CHANGED)
            continue
        for _ in range(expected, number):
            yield blank  # a row the file leaves out
        expected = number + 1
        if held and held[0].column < where.first_column:
            raise UnreadableFile(_CHANGED)
        width = held[-1].column - where.first_column + 1 if held else 0
        row = [""] * max(width, count)
        faults: list[tuple[int, Unreadable]] = []
        for cell in held:
            column = cell.column - where.first_column + 1
            text = cell.money_text if cell.money_text is not None and column in money else cell.text
            row[column - 1] = _worded(text, cell) if column in amounts else text
        for cell in held:
            column = cell.column - where.first_column + 1
            if cell.fault is not None:
                fault = cell.fault
            elif cell.two_signs and column in amounts:
                fault = AMOUNT_TWO_SIGNS  # as the CSV text the sheet shows (`-500.00 Dr`) is listed (V2-2)
            elif cell.unchecked_side and column in amounts:
                fault = FORMAT_SIDE_UNCHECKED  # a side word picked by conditions: never read (V3-1)
            else:
                fault = _sign_fault(rule, column, cell, row)
            if fault is not None and column in watched:
                faults.append((column, fault))
        yield GridRow(tuple(row), tuple(faults))
    if where is not None:
        for _ in range(expected, where.last_row + 1):
            yield blank  # the stated range's blank last rows, as v0.3 counted them


def _sign_fault(rule: TabularRule, column: int, cell: SheetCell, row: Sequence[str]) -> Unreadable | None:
    """A number whose format shows a side (a debit or a credit) that contradicts what the rule says of it (S0296 RT-5,
    V3-6, R4-2), judged by the rule's own sign semantics. A minus, plus or parentheses is the number's sign in the
    file; a word alone (Dr, Cr, Debit, Credit) names a side, which a statement means as the ledger counts it (Dr is
    money out of a bank account, a charge on a card):
    - a split layout's debit column holds debits, its credit column credits: a credit mark (Cr, Credit, a plus) on a
      debit or a debit mark (Dr, Debit, parentheses, a minus) on a credit contradicts the column;
    - a `dr_cr` layout's amount takes its side from its row's indicator: a mark contradicting the side the indicator
      names lists the row (one agreeing with it reads, as a CSV `500.00 Dr` there does); an indicator the rule does not
      name is the reader's to list (`dr_cr_unknown`);
    - a single amount column: a minus, plus or parentheses contradicting the value's own sign lists the row; a word
      alone names the side as written and contradicts nothing: `table` writes it into the text, which the tabular
      reader reads as a CSV's `500.00 Dr` (owner, 2026-12-13: "(b) for F1"; S0321 fix round 1);
    - a Balance column is judged by its sign only, never by a word: its Dr or Cr labels the balance (an overdraft),
      not a transaction's side."""
    shown = cell.shown_sign
    if shown is None:
        return None
    cols = rule.columns
    amount = cols.amount
    if column == cols.balance:
        side = None if cell.shown_word else cell.value_sign
    elif isinstance(amount, DebitCredit):
        side = -1 if column == amount.debit else 1 if column == amount.credit else None
    elif column != amount:
        side = None
    elif cols.dr_cr is not None and rule.dr_cr_values is not None:
        side = rule.dr_cr_values.side(row[cols.dr_cr - 1] if cols.dr_cr <= len(row) else "")
    elif cell.shown_word:
        side = None  # the word names the side: `table` writes it into the text, which the reader reads (S0321)
    else:
        side = cell.value_sign
    return SIGN_SHOWN_DIFFERS if side is not None and shown != side else None


def _money_and_date_columns(rule: TabularRule) -> frozenset[int]:
    cols = rule.columns
    return _money_columns(rule) | frozenset(c for c in (cols.date, cols.dr_cr) if c is not None)


def _money_columns(rule: TabularRule) -> frozenset[int]:
    """The columns the rule reads as money: its amount, debit, credit and Balance columns."""
    balance = rule.columns.balance
    return _amount_columns(rule) if balance is None else _amount_columns(rule) | {balance}


def _amount_columns(rule: TabularRule) -> frozenset[int]:
    """The columns the rule reads a transaction's amount from: its amount, or its debit and credit columns."""
    amount = rule.columns.amount
    return frozenset((amount.debit, amount.credit) if isinstance(amount, DebitCredit) else (amount,))


def _worded(text: str, cell: SheetCell) -> str:
    """An amount cell's text with the side its format shows by a word alone (`500.00 Dr`, a stored -1000 shown
    `1,000.00 Cr`) written as that word after the number's size, as a CSV writes it, so the tabular reader reads a
    number and a text alike: the word names the side as written, under any rule `sign` (owner, 2026-12-13: "(b) for
    F1"; S0321 fix round 1). A zero shows no side (`shown_sign`)."""
    if cell.shown_sign is None or not cell.shown_word:
        return text
    return text.removeprefix("-") + (" Dr" if cell.shown_sign < 0 else " Cr")


def _holds(cell: SheetCell) -> bool:
    return cell.fault is not None or bool(cell.text.strip())


def _checked(rows: Iterable[SheetRow]) -> Iterator[SheetRow]:
    last = 0
    for number, cells in rows:
        if number > MAX_ROWS:
            raise UnreadableFile(NOT_VALID)
        if number <= last:
            raise UnreadableFile(_OUT_OF_ORDER)
        last = number
        column = total = 0
        for cell in cells:
            if cell.column > MAX_COLUMNS or len(cell.text) > MAX_CELL:
                raise UnreadableFile(NOT_VALID)
            if cell.column <= column:
                raise UnreadableFile(_OUT_OF_ORDER)
            column = cell.column
            total += len(cell.text)
            if total > MAX_ROW_TEXT:
                raise UnreadableFile(_ROW_TOO_LONG)
        yield number, cells
