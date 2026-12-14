"""The old binary XLS of Excel 97-2003 (BIFF8) as a sheet's rows for the tabular reader
(A-import slice I2, B.2 "Spreadsheets", B.6, B.3's security row, T9; BL-0512; CAP-IMP-XLS; S0332).

`xls_sheet(data, rule)` answers what `spreadsheet._Workbook.sheet` answers for an XLSX: the rule's sheet's range and
its rows (`SheetRow`), which `open_spreadsheet` hands to `extent`, `table` and `grid_rows` as it hands an XLSX's, so
every rule of `app.importing.core.sheet_rows` (a cell read as what it is, the scale its format shows, the side a Dr or
Cr word names, the faults listed in a date or money column, Excel's limits) holds for both formats alike.

**Three readers, each on what it does best** (S0332 Decisions):
- `compound_file.root_stream` takes the workbook's record stream out of the OLE2 container, strictly and bounded, so
  xlrd's own container reader (which walks the directory recursively with no visited mark) never runs on a file;
- a scan of the stream's records (`_book`, `_scan`) reads the few facts xlrd keeps no record of or reads loosely: the
  sheets in their order with their kinds (chart sheets counted, as v0.3's SheetJS counted them for `sheet_index`), the
  number formats the file writes itself, the sheet's stated range (`DIMENSIONS`: xlrd keeps only its last row and
  column), its formula cells, and whether the sheet says its formulas were not calculated before it was saved
  (`UNCALCED`); it reads the records as xlrd reads them (a formula under any of xlrd's three FORMULA codes, a stated
  range under either of its two DIMENSIONS codes, an embedded part opened by any of its four BOF codes and ended at
  its first EOF), so the two never disagree on which cells a sheet has; it bounds what xlrd will build (below);
- **xlrd 2.0.2** reads the records into cells (strings across `CONTINUE` records, the shared strings, RK numbers,
  each cell's format), on the bare stream, with formatting info, one sheet on demand, rows ragged,
  its log discarded.

**A cell is read as the XLSX reader reads it**: a number from the double the file stores, at Excel's 15 significant
digits from its exact value (`double_value`; a NaN or infinity, which Excel never stores, makes the file unreadable),
through the facts of its format (`number_format`, worked out once per format) and `number_held` (a date format gives
the day on the workbook's own epoch; xlrd's own date guess is not used), so a number reads the same in a sheet saved
as XLSX and as XLS; text as written; true and false; an error as its code (`#N/A`).

**The table** is counted as v0.3's SheetJS counted an old XLS: from the sheet's stated range (`DIMENSIONS`), widened to
every value outside it (SheetJS widened it; an XLSX's value outside its stated range is refused instead, as SheetJS
dropped it there). A sheet with no stated range is counted from its values.

**Cells the file cannot vouch for are listed** in a date or money column: every formula of a sheet holding `UNCALCED`
(MS-XLS: its formulas were not calculated before it was saved; Apache POI writes it when asked to have Excel
recalculate), as an XLSX's `fullCalcOnLoad`.

**A hostile file never exhausts the sidecar** (A-import B.3; shared-layer §4.3): the container is read as
`compound_file` says (each sector once, linear in the file); every record must lie inside the stream; the stream must
begin with a workbook's BOF record, so it cannot be a compound file again; no record kind appears more than 65,536 times
in the workbook's global part (the old XLS numbers its cell formats, fonts, number formats and names with 16 bits, so no
workbook needs more; xlrd builds about 1.2 KB for each 24-byte cell format and 1.8 KB for each defined name, so the
kinds at their limit cost some 300 MB, measured in S0332; A-import IR13 o); a sheet has at most one stated range, before
its first cell and within 65,536 rows of 256 columns (the record states rows in 32 bits). A sheet's rows are xlrd's
(65,536 rows of 256 columns at most), each pass over them linear; xlrd makes each row as wide as its last cell, at
about 13 bytes a cell, so one cell a row in the last column costs up to about 300 times the file (a crafted sheet of
one 10-byte record a row), at most about 210 MB at the format's limit (IR13 o); what a spreadsheet cannot hold (a
cell over 32,767 characters, a row over 131,072) refuses the file as for an XLSX (`sheet_rows`).

**Silence and faults**: nothing is logged or printed (xlrd's log goes nowhere). xlrd raises anything on a damaged file
(an assertion, an index, a struct error), so each call into it is one step (`_step`): any exception it raises, but
running out of memory, refuses the file with the generic reason, quoting nothing; Finzytrack's own code runs outside
those steps, so a bug of its own is an internal error, never taken for the file's (EP-13).

Stated limits (A-import IR13 o): an Excel 5.0/95 workbook (BIFF5) is refused, saying so (refuse first, IMP-0075: no
writer at hand makes one to test with, so its reading could never be tested); a password-protected workbook (a BIFF
`FILEPASS`, or an encrypted XLSX package in an OLE2 file) is refused as damaged, with no specific reason; BIFF2 to BIFF4
files (Excel 2 to 4, before 1995, not compound files) are refused as not a spreadsheet; a compound file of version 4
(4,096-byte sectors) is refused as damaged; a cell the file gives twice reads the second, as xlrd and SheetJS read it; a
rule's `sheet_name` matches worksheets only (a chart sheet's name is reported as no sheet); a formula whose result is
the empty text (what xlwt writes for every formula) reads as an empty cell, as v0.3 read it.
"""

from __future__ import annotations

import struct
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, cast

import xlrd
from xlrd.sheet import Sheet

from app.domain.parse import Unreadable
from app.importing.adapters.compound_file import root_stream
from app.importing.core.buckets import UnreadableFile
from app.importing.core.sheet_rows import (
    CHART,
    DAMAGED,
    FORMULA_NOT_RECALCULATED,
    NOT_VALID,
    CellValue,
    NumberFormat,
    Range,
    SheetCell,
    SheetRow,
    builtin_formats,
    double_value,
    extent,
    no_such_sheet,
    number_format,
    number_held,
    sheet_cell,
    sheet_named_twice,
)
from app.importing.rules.model import TabularRule

__all__ = ["MAX_OF_A_KIND", "xls_sheet"]

MAX_OF_A_KIND: Final = 65_536
_BOF: Final = 0x0809
_BOFS: Final = frozenset({0x0009, 0x0209, 0x0409, 0x0809})  # xlrd's `bofcodes`: an embedded part opens with any
_EOF: Final = 0x000A
_BOUNDSHEET: Final = 0x0085
_FORMAT: Final = 0x041E
_FILEPASS: Final = 0x002F
_DIMENSIONS: Final = frozenset({0x0200, 0x0000})  # xlrd's `XL_DIMENSION` and `XL_DIMENSION2`, alike in any version
_UNCALCED: Final = 0x005E
_FORMULAS: Final = frozenset({0x0006, 0x0206, 0x0406})  # xlrd's `XL_FORMULA_OPCODES`, read in any version
_CELLS: Final = frozenset(  # the formulas and every other cell record
    {0x0006, 0x0206, 0x0406, 0x00BD, 0x00BE, 0x00D6, 0x00FD, 0x0201, 0x0203, 0x0204, 0x0205, 0x027E}
)
_GLOBALS: Final = 0x0005
_WORKSHEET: Final = 0x0010
_BIFF8: Final = 0x0600
_BIFF5: Final = 0x0500
_EXCEL_95: Final = (
    "The file is an Excel 5.0/95 workbook, which Finzytrack does not read. Open it in a spreadsheet program and save "
    "it as XLSX, or download the bank's CSV."
)
_ROWS: Final = 65_536  # BIFF8's rows and columns (xlrd's own limits)
_COLUMNS: Final = 256
_TOO_MANY: Final = "The file is not a valid spreadsheet: it holds more formats, fonts or names than a workbook can."
_NOT_A_NUMBER: Final = "The file is not a valid spreadsheet: a number cell holds no number."

type _Rows = Callable[[], Iterator[SheetRow]]


@dataclass(frozen=True, slots=True)
class _SheetEntry:
    """A sheet as the workbook lists it (`BOUNDSHEET`): where its records start and its kind (0 a worksheet)."""

    offset: int
    kind: int


@dataclass(frozen=True, slots=True)
class _Book:
    """What the scan of the workbook's global part reads: its sheets in order, and the numbers of the formats it writes
    itself."""

    sheets: list[_SheetEntry]
    written_formats: frozenset[int]


@dataclass(frozen=True, slots=True)
class _Scan:
    """What the scan of one sheet reads: its stated range, its formula cells (row, column from 0), and whether it says
    its formulas were not calculated before it was saved."""

    stated: Range | None
    formulas: frozenset[tuple[int, int]]
    uncalced: bool


def xls_sheet(data: bytes, rule: TabularRule) -> tuple[Range | None, _Rows]:
    """The rule's sheet's range (its stated range widened to its values) and its rows (module docstring); raises
    `UnreadableFile` when the file cannot be read."""
    stream = root_stream(data, ("Workbook", "Book"))
    if stream is None:
        raise UnreadableFile(DAMAGED)  # no workbook stream: an encrypted package, or another document
    book_facts = _book(stream)  # refuses a stream not beginning with a workbook's BOF before xlrd sees it
    book = _step(
        lambda: xlrd.open_workbook(
            file_contents=stream,
            formatting_info=True,
            on_demand=True,
            ragged_rows=True,
            logfile=_Discard(),
            verbosity=0,
        )
    )
    position, worksheet = _choose(book_facts, _step(book.sheet_names), rule.sheet)
    scan = _scan(stream, book_facts.sheets[position].offset)
    sheet = _step(lambda: book.sheet_by_index(worksheet))
    formats = _formats(book, book_facts.written_formats)
    date1904 = book.datemode == 1

    def rows() -> Iterator[SheetRow]:
        return _rows(sheet, formats, date1904, scan, rule)

    values = extent(rows(), None)
    return _widened(scan.stated, values), rows


def _step[T](call: Callable[[], T]) -> T:
    """One call into xlrd on the file's records: any exception it raises is the file's (a damaged or hostile file makes
    xlrd raise anything), so it refuses the file with the generic reason, quoting nothing; running out of memory is not
    the file's verdict and is raised as it is. Finzytrack's own code never runs inside."""
    try:
        return call()
    except MemoryError:
        raise
    except Exception:  # noqa: BLE001 - reviewed (tests/architecture/test_error_model.py): xlrd on a file's bytes
        raise UnreadableFile(DAMAGED) from None


class _Discard:
    """xlrd's log: every message dropped (the sidecar prints nothing)."""

    def write(self, text: str) -> int:
        return len(text)


def _records(stream: bytes, start: int) -> Iterator[tuple[int, int, int]]:
    """The records from `start`: each record's kind, where its data starts and its length; a record running past the
    stream's end refuses the file. The caller stops at the end it is looking for."""
    position = start
    while position + 4 <= len(stream):
        kind, length = struct.unpack_from("<HH", stream, position)
        if position + 4 + length > len(stream):
            break
        yield kind, position + 4, length
        position += 4 + length
    raise UnreadableFile(DAMAGED)  # the stream ended before the part's EOF record


def _book(stream: bytes) -> _Book:
    """The workbook's global part, from its BOF to its EOF (module docstring)."""
    records = _records(stream, 0)
    kind, at, length = next(records)
    if kind != _BOF or length < 4:
        raise UnreadableFile(DAMAGED)
    biff, part = struct.unpack_from("<HH", stream, at)
    if biff not in (_BIFF8, _BIFF5) or part != _GLOBALS:
        raise UnreadableFile(DAMAGED)
    if biff == _BIFF5:
        raise UnreadableFile(_EXCEL_95)  # Excel 5.0/95: refused, stated (IR13 o)
    counts: dict[int, int] = {}
    sheets: list[_SheetEntry] = []
    written: set[int] = set()
    for kind, at, length in records:
        if kind == _EOF:
            return _Book(sheets, frozenset(written))
        counts[kind] = counts.get(kind, 0) + 1
        if counts[kind] > MAX_OF_A_KIND:
            raise UnreadableFile(_TOO_MANY)
        if kind == _FILEPASS:
            raise UnreadableFile(DAMAGED)  # an encrypted workbook (IR13 o)
        if kind == _BOUNDSHEET:
            if length < 6:
                raise UnreadableFile(DAMAGED)
            offset, _, sheet_kind = struct.unpack_from("<IBB", stream, at)
            sheets.append(_SheetEntry(offset, sheet_kind))
        elif kind == _FORMAT and length >= 2:
            written.add(struct.unpack_from("<H", stream, at)[0])
    raise UnreadableFile(DAMAGED)  # unreachable: `_records` refuses a stream that ends first


def _choose(book: _Book, names: Sequence[str], sheet: int | str) -> tuple[int, int]:
    """The rule's sheet: its place among all the workbook's sheets (chart sheets counted, as v0.3's SheetJS counted
    them) and its number among the worksheets (xlrd's). A chart chosen by `sheet_index` refuses the file with its own
    reason; `sheet_name` matches a worksheet's name exactly, and two such worksheets refuse the file (R7-3)."""
    worksheets = [i for i, entry in enumerate(book.sheets) if entry.kind == 0]
    if len(worksheets) != len(names):
        raise UnreadableFile(DAMAGED)  # the scan and xlrd disagree on the sheets: which is meant is not stated
    if isinstance(sheet, str):
        matches = [i for i, name in enumerate(names) if name == sheet]
        if len(matches) > 1:
            raise UnreadableFile(sheet_named_twice(sheet))
        if not matches:
            raise UnreadableFile(no_such_sheet(sheet))
        return worksheets[matches[0]], matches[0]
    if sheet >= len(book.sheets):
        raise UnreadableFile(no_such_sheet(sheet))
    if book.sheets[sheet].kind != 0:
        raise UnreadableFile(CHART)
    return sheet, worksheets.index(sheet)


def _scan(stream: bytes, offset: int) -> _Scan:
    """One worksheet's records from its BOF to its EOF, read as xlrd reads them: an embedded part (a chart's) opened by
    any of xlrd's four BOF codes is skipped to its first EOF, with no nesting; a stated range is a `DIMENSIONS` of
    either of xlrd's two codes holding data (an empty one is skipped); a formula a FORMULA record of any of xlrd's
    three codes. What it reads: the one stated range, before any cell; the formula cells; whether the sheet holds
    `UNCALCED`."""
    if offset + 8 > len(stream):
        raise UnreadableFile(DAMAGED)
    records = _records(stream, offset)
    kind, at, length = next(records)
    if kind != _BOF or length < 4 or struct.unpack_from("<H", stream, at + 2)[0] != _WORKSHEET:
        raise UnreadableFile(DAMAGED)
    embedded = False
    stated: Range | None = None
    dimensions = cells = 0
    formulas: set[tuple[int, int]] = set()
    uncalced = False
    for kind, at, length in records:
        if embedded:
            embedded = kind != _EOF  # xlrd ends an embedded part at its first EOF
            continue
        if kind in _BOFS:
            embedded = True
        elif kind == _EOF:
            return _Scan(stated, frozenset(formulas), uncalced)
        elif kind in _DIMENSIONS and length:
            dimensions += 1
            if dimensions > 1 or cells:
                raise UnreadableFile(DAMAGED)  # a second stated range, or one after the cells: which holds is unstated
            stated = _dimensions(stream, at, length)
        elif kind in _CELLS:
            cells += 1
            if kind in _FORMULAS:
                if length < 4:
                    raise UnreadableFile(DAMAGED)
                formulas.add(struct.unpack_from("<HH", stream, at))
        elif kind == _UNCALCED:
            uncalced = True
    raise UnreadableFile(DAMAGED)  # unreachable: `_records` refuses a stream that ends first


def _dimensions(stream: bytes, at: int, length: int) -> Range | None:
    """The block a BIFF8 `DIMENSIONS` record states (first row, last row plus one, first column, last column plus one,
    from 0), in the sheet's own numbers from 1; None when it states no cell or one cell, as an XLSX's one-cell range is
    no range (`sheet_rows.parse_range`), so a sheet reads alike in both formats."""
    layout = "<IIHH"
    if length < struct.calcsize(layout):
        raise UnreadableFile(DAMAGED)
    first_row, past_row, first_column, past_column = struct.unpack_from(layout, stream, at)
    if past_row > _ROWS or past_column > _COLUMNS:
        raise UnreadableFile(NOT_VALID)  # past the format's last row or column (32 bits state them)
    if (
        past_row <= first_row
        or past_column <= first_column
        or (past_row - first_row, past_column - first_column) == (1, 1)
    ):
        return None
    return Range(first_row + 1, first_column + 1, past_row, past_column)


def _widened(stated: Range | None, values: Range | None) -> Range | None:
    """The stated range widened to the values, as SheetJS counted an old XLS (module docstring)."""
    if stated is None or values is None:
        return values if stated is None else stated
    return Range(
        min(stated.first_row, values.first_row),
        min(stated.first_column, values.first_column),
        max(stated.last_row, values.last_row),
        max(stated.last_column, values.last_column),
    )


def _formats(book: xlrd.Book, written: frozenset[int]) -> list[NumberFormat]:
    """Each cell format's number format's facts, by the cell format's number: the format the file writes, else the
    built-in one of that number (xlrd's own names for the built-ins are not used, so both readers read one table);
    each worked out once."""
    builtin = builtin_formats()
    facts: dict[str, NumberFormat] = {}
    out: list[NumberFormat] = []
    for xf in book.xf_list:
        key = xf.format_key
        found = book.format_map.get(key)
        code = found.format_str if key in written and found is not None else builtin.get(key, "General")
        if code not in facts:
            facts[code] = number_format(code)
        out.append(facts[code])
    return out


def _rows(
    sheet: Sheet, formats: list[NumberFormat], date1904: bool, scan: _Scan, rule: TabularRule
) -> Iterator[SheetRow]:
    """The sheet's rows holding a cell, in order, each with its cells holding something (`sheet_rows.SheetRow`)."""
    general = number_format("General")
    for r in range(sheet.nrows):
        kinds = sheet.row_types(r)
        values = cast("Sequence[object]", sheet.row_values(r))
        cells: list[SheetCell] = []
        for c, (kind, value) in enumerate(zip(kinds, values, strict=True)):
            if kind in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                continue
            xf = sheet.cell_xf_index(r, c)
            fmt = formats[xf] if 0 <= xf < len(formats) else general
            fault = FORMULA_NOT_RECALCULATED if scan.uncalced and (r, c) in scan.formulas else None
            cell = _cell(kind, value, (fmt, general), date1904, c + 1, fault, rule)
            if cell is not None:
                cells.append(cell)
        if cells:
            yield r + 1, cells


def _cell(
    kind: int,
    value: object,
    formats: tuple[NumberFormat, NumberFormat],
    date1904: bool,
    column: int,
    fault: Unreadable | None,
    rule: TabularRule,
) -> SheetCell | None:
    """A cell xlrd read, as the text the reader reads (module docstring); `formats` is its own format and General."""
    held: CellValue
    fmt, general = formats
    signs = False
    if kind in (xlrd.XL_CELL_NUMBER, xlrd.XL_CELL_DATE) and isinstance(value, int | float):
        held, fmt, signs = number_held(_number(value), fmt, date1904)
    elif kind == xlrd.XL_CELL_TEXT and isinstance(value, str):
        held, fmt = value, general
    elif kind == xlrd.XL_CELL_BOOLEAN and value in (0, 1):
        held, fmt = bool(value), general
    elif kind == xlrd.XL_CELL_ERROR and isinstance(value, int) and value in xlrd.error_text_from_code:
        held, fmt = xlrd.error_text_from_code[value], general
    else:
        raise UnreadableFile(DAMAGED)
    return sheet_cell(column, held, fmt, rule, fault, signs=signs)


def _number(value: float) -> Decimal:
    """The number a number cell stores: a double at Excel's 15 significant digits from its exact value (`double_value`);
    a NaN or an infinity refuses the file. xlrd 2.0.2 gives every number cell as a float, an RK record's too
    (`unpack_RK` returns `float(i)` or `i / 100.0`), so the int branch is never reached through it; it is kept for an
    int, converted as it is."""
    if isinstance(value, int):
        return Decimal(value)  # exact: an int (never given by xlrd 2.0.2, which gives every number as a float)
    number = double_value(value)
    if number is None:
        raise UnreadableFile(_NOT_A_NUMBER)
    return number
