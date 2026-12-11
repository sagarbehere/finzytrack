"""A sheet's rows as the text the tabular reader reads (A-import slice I2, B.2 "Readers", IR9; CAP-IMP-XLS; S0296).

A spreadsheet hands over rows of typed cells. The reader (`app.importing.core.tabular`) reads text, as from a CSV
file, so each cell is written as text here (`cell_text`), and the sheet's table is cut out (`extent`, `table`); the
spreadsheet adapter (`app.importing.adapters.spreadsheet`) reads the file and gives the rows to `grid_rows`.

**A typed cell is read as what it is, never as the sheet shows it** (the cell's type is a fact the file states;
v0.3's SheetJS read the shown text, `raw: false`, the characterisation in S0296's journal):
- **a number** from its digits at Excel's precision, 15 significant digits (XLSX and XLS store a number as a binary
  float: 0.1 + 0.2 is stored 0.30000000000000004, which Excel shows and computes as 0.3; INV-06: never a float past
  here), written plainly (no digit groups, no exponent) with the rule's decimal mark and a minus when negative, at the
  scale its number format shows when that is more than its own (`1234.5` under `#,##0.00` is `1234.50`, the scale as
  written, INV-06), never rounded to it (`1234.567` under `0.00` is `1234.567`: the cell's value; Excel shows
  `1234.57`). A whole number under a format of zeros only (`000000`) is padded to it (`000101`, a cheque number, as
  the sheet shows it). A percent or scientific format shows another text than the cell holds (`5%` for 0.05,
  `1.23E+05` for 123456): the cell's value is read. A whole number is exact at any length. Infinity and NaN are
  written as Python writes them, so the reader lists them as no number;
- **a date** (a date cell, or a date and time) as its day, written in the rule's own `date_format` so the reader reads
  it back to that day (`app.domain.parse.write_date`), whatever format the sheet shows it in: the rule's `date_format`
  applies to dates written as text (v0.3's template said so: "If the spreadsheet stores dates as Excel date objects,
  this is ignored"; its parser did not). A day the rule's format cannot write (`%y` outside 1970-2069) is written as
  an ISO date, which does not fit the format, so the row is listed;
- **true and false** as `TRUE` and `FALSE`, an error as its code (`#N/A`), a time as `10:22:00`, a duration as
  Python writes it; **text** as written (no trimming here; the reader trims the fields it reads).

**The table** (`extent`, `table`): its rows run from the sheet's first row holding a value to its last, and its
columns from the first column holding a value in any row, so a v0.3 rule counts the same rows and columns as v0.3
did whenever the file's stated range (`<dimension>`, which SheetJS used) is the range of its values, as programs write
it (a value is a cell whose text is not empty after trimming). A row's empty cells after its last value are not cells
(a sheet has no separator to lose), so a row is padded with empty cells to the rule's `column_count`; a row with a
value beyond it is kept whole, so the reader lists it for its width. Blank rows inside the table are rows.

**What a spreadsheet cannot hold makes the file unreadable** (not a size limit: Excel's own limits, A-import B.3: a
hostile file never exhausts the sidecar): a row past 1,048,576, a column past 16,384 (XFD), a cell of more than 32,767
characters. Each pass checks every row, and a value outside the table found in a later pass (the file changed while it
was read) makes the file unreadable, so no pass drops a row silently.

Stated limits (A-import IR13): a file whose stated range is wider than its values (Excel keeps formatted empty
cells in it) has its table start at the first value, where v0.3 started at the range, so a v0.3 rule's counts may
differ by those empty rows or columns (loud in the cases measured: a date column shifted reads no date, a skip count
off by a row lists the cut transaction); a cell's line break is text, so the reader lists that row, as it lists a
CSV cell holding one (the owner's policy for CSV, applied to sheets).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Final

from app.domain.dates import wall_day
from app.domain.money import plain
from app.domain.parse import DecimalMark, write_date
from app.importing.core.buckets import UnreadableFile
from app.importing.rules.model import TabularRule

__all__ = [
    "MAX_CELL",
    "MAX_COLUMNS",
    "MAX_ROWS",
    "CellValue",
    "Extent",
    "cell_text",
    "decimals_shown",
    "extent",
    "table",
]

type CellValue = str | bool | int | float | date | time | timedelta | None
"""What a spreadsheet library gives for a cell (a `datetime` is a `date`)."""

MAX_ROWS: Final = 1_048_576
MAX_COLUMNS: Final = 16_384
MAX_CELL: Final = 32_767
_NOT_VALID: Final = (
    "The file is not a valid spreadsheet: a row or a column lies beyond the last a spreadsheet has, or a cell holds "
    "more than 32,767 characters."
)
_CHANGED: Final = "The file changed while it was read."
_DIGITS: Final = 15  # Excel's precision: a stored float's digits past the 15th are not the bank's


def cell_text(value: CellValue, number_format: str, rule: TabularRule) -> str:
    """The text the reader reads for a cell holding `value` shown through `number_format` (module docstring)."""
    match value:
        case None:
            return ""
        case bool():
            return "TRUE" if value else "FALSE"
        case str():
            return value
        case int() | float():
            return _number(value, number_format, rule.decimal_mark)
        case date():
            day = wall_day(value)
            clock = (value.hour, value.minute, value.second) if isinstance(value, datetime) else (0, 0, 0)
            return write_date(day, rule.date_format, clock) or day.isoformat()
        case time():
            return value.isoformat()
        case timedelta():
            return str(value)


def _number(value: int | float, number_format: str, mark: DecimalMark) -> str:
    if isinstance(value, float):
        if not math.isfinite(value):
            return str(value)  # not money: written so the reader lists it
        number = Decimal(f"{value:.{_DIGITS}g}")
    else:
        number = Decimal(value)  # exact: a whole number
    if number.is_zero():
        number = number.copy_abs()  # a zero is never negative
    text = plain(number)  # the kernel's one home of a number's plain text (EP-23)
    sign, text = ("-", text[1:]) if text.startswith("-") else ("", text)
    whole, _, fraction = text.partition(".")
    shown = decimals_shown(number_format)
    if shown is not None and len(fraction) < shown:
        fraction += "0" * (shown - len(fraction))
    section = _section(number_format)
    if not fraction and section and set(section) == {"0"}:
        whole = whole.rjust(len(section), "0")  # a zero-padded whole number (`000000`)
    return sign + whole + (mark + fraction if fraction else "")


def decimals_shown(number_format: str) -> int | None:
    """The decimals a number format always shows (its fixed zeros after the point, in its first section), or None
    when it shows no fixed decimals of the cell's value (General, text, percent, scientific, a fraction)."""
    section = _section(number_format)
    if not section or section.casefold() == "general" or any(c in section for c in "%/@Ee"):
        return None
    if "." not in section:
        return 0 if any(c in section for c in "0#?") else None
    shown = 0
    for c in section.partition(".")[2]:
        if c not in "0#?,":
            break
        shown += c == "0"
    return shown


def _section(number_format: str) -> str:
    """The format's first section (positive numbers) without its quoted text, escaped characters, bracketed parts
    (`[Red]`, `[$Rs-4009]`), and the spacing and fill characters (`_)`, `*-`)."""
    out: list[str] = []
    i = 0
    while i < len(number_format):
        c = number_format[i]
        if c == ";":
            break
        if c == '"':
            end = number_format.find('"', i + 1)
            i = len(number_format) if end < 0 else end + 1
            continue
        if c == "[":
            end = number_format.find("]", i + 1)
            i = len(number_format) if end < 0 else end + 1
            continue
        if c in "\\_*":
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out).strip()


@dataclass(frozen=True, slots=True)
class Extent:
    """The sheet's table, in the sheet's own numbers from 1: its first and last rows holding a value and its first
    column holding one."""

    first_row: int
    last_row: int
    first_column: int


def extent(rows: Iterable[Sequence[str]]) -> Extent | None:
    """The table of a sheet whose rows (from row 1, each from column A, as text) are `rows`; None when no cell holds a
    value. Raises `UnreadableFile` for what a spreadsheet cannot hold (module docstring)."""
    first_row = last_row = 0
    first_column = MAX_COLUMNS + 1
    for number, cells in _checked(rows):
        filled = _first_filled(cells)
        if filled:
            first_row = first_row or number
            last_row = number
            first_column = min(first_column, filled)
    return Extent(first_row, last_row, first_column) if first_row else None


def table(rows: Iterable[Sequence[str]], where: Extent | None, column_count: int | None) -> Iterator[tuple[str, ...]]:
    """The table's rows, each from its first column, its empty last cells left out and padded to `column_count`
    (module docstring); `where` is the `extent` of the same rows."""
    for number, cells in _checked(rows):
        if where is None or not where.first_row <= number <= where.last_row:
            if _first_filled(cells):
                raise UnreadableFile(_CHANGED)
            continue
        filled = _first_filled(cells)
        if filled and filled < where.first_column:
            raise UnreadableFile(_CHANGED)
        row = list(cells[where.first_column - 1 :])
        while row and not row[-1].strip():
            row.pop()
        if column_count is not None and len(row) < column_count:
            row.extend([""] * (column_count - len(row)))
        yield tuple(row)


def _checked(rows: Iterable[Sequence[str]]) -> Iterator[tuple[int, Sequence[str]]]:
    for number, cells in enumerate(rows, 1):
        if number > MAX_ROWS or len(cells) > MAX_COLUMNS or any(len(c) > MAX_CELL for c in cells):
            raise UnreadableFile(_NOT_VALID)
        yield number, cells


def _first_filled(cells: Sequence[str]) -> int:
    """The 1-based column of the row's first cell holding a value (0 when none)."""
    return next((n for n, c in enumerate(cells, 1) if c.strip()), 0)
