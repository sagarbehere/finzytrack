"""A spreadsheet statement's rows for the tabular reader (A-import slice I2, B.2 "Readers", B.6, B.3's security row,
T9; CAP-IMP-XLS; S0296).

`open_spreadsheet(file, rule)` reads the workbook in `file` (a seekable binary file the caller opened; I4b's
`import.parse_file` reads by path through the platform's read port) and answers `OpenRows` for
`app.importing.core.tabular.read_rows`: the rule's sheet's table, each cell as text (`app.importing.core.sheet_rows`),
cut by the skip counts (`grid_rows`). What the file is comes from its bytes, never its name: a zip archive is read as
XLSX with openpyxl 3.1.5. An OLE2 compound file (the old binary XLS of Excel 97-2003, or a password-protected
workbook) is refused with its own reason for now: B.6's reader for it, xlrd, carries a licence clause that is the
owner's to accept (`design/inbox/20261211-xlrd-licence-old-xls.md`, BL-0512). Anything else, a web page or a text file
under an `.xls` name among them, is refused (`design/inbox/20261211-html-or-text-under-xls-name.md`). The sheet is the
rule's `sheet_name`, else its `sheet_index` from 0, among every sheet of the workbook (chart sheets included, as
v0.3's SheetJS counted them; a chart sheet chosen is refused).

**A hostile file never exhausts the sidecar** (A-import B.3; shared-layer §4.3):
- **the expansion-ratio guard** (T9): before openpyxl reads anything, every member of the archive is checked from the
  zip's directory, and the file is refused when one would unpack to more than `EXPANSION_RATIO` (100) times its packed
  size ("The file would unpack to far more than its own size."). This is a ratio, never a size limit (owner, T6-T8: a
  large statement takes long and is read whole). A spreadsheet's XML packs 5 to 15 times (measured on statements of
  100 to 50,000 rows, and a sheet of 50,000 identical rows); a zip bomb packs about 1,000 times. Each member is
  checked, so a bomb diluted by a large incompressible member is still refused, and the whole file then unpacks to at
  most 100 times its size. Python's zipfile never unpacks a member past the size the directory states and refuses
  one whose content does not match it, so a lying directory cannot get past the guard;
- **XML through defusedxml** (T9): openpyxl parses with defusedxml when it is installed, which refuses any DTD
  entity (a billion laughs, an external entity). The reader refuses to run (`RuntimeError`, an internal fault, never
  the user's file) when openpyxl's parser is not defusedxml's (`OPENPYXL_DEFUSEDXML=False` or defusedxml missing);
- **read-only, streamed**: the sheet's rows are parsed as they are read, never held; formulas are never computed
  (`data_only`: the result the file saved, or an empty cell), external links never followed (`keep_links=False`),
  macros never loaded;
- **what a spreadsheet cannot hold** (`sheet_rows`): a row past 1,048,576, a column past XFD, a cell over 32,767
  characters, and rows or cells out of order or repeated (Excel writes them in order, once; openpyxl's own row reader
  drops the second silently) make the file unreadable; a row the sheet's XML leaves out is a blank row. A row number
  is checked before the blank rows before it are made (a row numbered a billion is refused at once); a column needs no
  such check, since openpyxl reads a coordinate of three letters at most (ZZZ, 18,278), so a row is checked once it is
  built.

**Silence and faults**: nothing is logged or printed; openpyxl's warnings are dropped around each call into it, never
across a yield. Every call into openpyxl and zipfile on the file's bytes goes through one place (`_library`): any
exception there is the file's (a damaged or hostile file makes these libraries raise anything) and refuses the file
with a generic reason, quoting nothing of it, never a partial read passed off as whole. Finzytrack's own code runs
outside it, so a bug of the reader's own is an internal error, never taken for the file's (EP-13).

Stated limits: openpyxl's row parser is used directly (`openpyxl.worksheet._reader.WorkSheetParser`, with the
workbook's date formats and shared strings), since its public row reader drops a row that comes out of order; the
version is pinned, and an upgrade is its own slice (EP-24). `warnings.catch_warnings` changes Python's global filters
for the length of one call, so a warning another thread raises in that moment may go unshown (Python 3.13; nothing in
the product reads warnings).
"""

from __future__ import annotations

import warnings
import zipfile
from collections.abc import Callable, Iterable, Iterator, Sequence
from datetime import datetime
from functools import partial
from typing import IO, Any, BinaryIO, Final, Protocol, cast

import defusedxml.ElementTree
import openpyxl
import openpyxl.xml.functions
from openpyxl.cell.read_only import ReadOnlyCell
from openpyxl.worksheet._read_only import ReadOnlyWorksheet
from openpyxl.worksheet._reader import WorkSheetParser

from app.importing.core.buckets import UnreadableFile
from app.importing.core.rows import OpenRows, SourceRow, grid_rows
from app.importing.core.sheet_rows import MAX_ROWS, CellValue, cell_text, extent, table
from app.importing.rules.model import TabularRule

__all__ = ["EXPANSION_RATIO", "NOT_A_SPREADSHEET", "OLD_XLS", "expands_too_far", "open_spreadsheet"]

EXPANSION_RATIO: Final = 100
_ZIP: Final = b"PK\x03\x04"
_OLE2: Final = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
NOT_A_SPREADSHEET: Final = (
    "The file is not an XLS or XLSX spreadsheet. If your bank's file is a web page or text, open it in a spreadsheet "
    "program and save it as XLSX, or download the bank's CSV."
)
OLD_XLS: Final = (
    "Finzytrack cannot read this kind of spreadsheet yet: an old .xls file (Excel 97-2003) or a password-protected "
    "one. Open it in a spreadsheet program and save it as XLSX without a password, or download the bank's CSV."
)
_DAMAGED: Final = (
    "The file is not a spreadsheet Finzytrack can read: it is damaged, protected, or uses parts it does not read."
)
_EXPANDS: Final = "The file would unpack to far more than its own size."
_NOT_VALID: Final = (
    "The file is not a valid spreadsheet: a row or a column lies beyond the last a spreadsheet has, or a cell holds "
    "more than 32,767 characters."
)
_OUT_OF_ORDER: Final = "The file is not a valid spreadsheet: its rows or cells are out of order or repeated."
_CHART: Final = "The rule's sheet holds a chart, not a table."

type _Rows = Callable[[], Iterator[tuple[str, ...]]]
"""Gives the sheet's rows from row 1, each from column A, as text; a fresh pass each call."""


def open_spreadsheet(file: BinaryIO, rule: TabularRule) -> OpenRows:
    """The rows of the rule's sheet of the workbook in `file`, for `read_rows` (module docstring); raises
    `UnreadableFile` when the file cannot be read."""
    head = file.read(8)
    file.seek(0)
    if head.startswith(_ZIP):
        rows = _xlsx(file, rule)
    elif head == _OLE2:
        raise UnreadableFile(OLD_XLS)
    else:
        raise UnreadableFile(NOT_A_SPREADSHEET)
    where = extent(rows())

    def open_rows(skip_start: int, skip_end: int) -> Iterable[SourceRow]:
        return grid_rows(table(rows(), where, rule.column_count), skip_start, skip_end)

    return open_rows


def expands_too_far(members: Iterable[tuple[int, int]]) -> bool:
    """Whether a member of an archive, given as `(unpacked size, packed size)` from the zip's directory, unpacks to more
    than `EXPANSION_RATIO` times its packed size (module docstring; T9: a ratio, never a size)."""
    return any(unpacked > EXPANSION_RATIO * max(packed, 1) for unpacked, packed in members)


def _library[T](call: Callable[[], T]) -> T:
    """`call()`, a call into openpyxl or zipfile on the file's bytes: any exception it raises is the file's (a
    damaged or hostile file makes these libraries raise anything), so it refuses the file with a generic reason,
    quoting nothing; openpyxl's warnings are dropped for the call's length. Finzytrack's own code never runs inside."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return call()
    except Exception:  # noqa: BLE001 - reviewed (tests/architecture/test_error_model.py): the file's fault
        raise UnreadableFile(_DAMAGED) from None


def _choose(names: Sequence[str], sheet: int | str) -> str:
    if isinstance(sheet, str):
        if sheet not in names:
            msg = f'The spreadsheet has no sheet named "{sheet}".'
            raise UnreadableFile(msg)
        return sheet
    if sheet >= len(names):
        msg = f"The spreadsheet has no sheet at the rule's sheet_index {sheet} (the first sheet is 0)."
        raise UnreadableFile(msg)
    return names[sheet]


# --- XLSX -------------------------------------------------------------------------------------------------------------


def _xlsx(file: BinaryIO, rule: TabularRule) -> _Rows:
    if openpyxl.xml.functions.iterparse is not defusedxml.ElementTree.iterparse:
        msg = "defusedxml is required: openpyxl would parse a spreadsheet's XML without it (A-import T9)"
        raise RuntimeError(msg)

    def sizes() -> list[tuple[int, int]]:
        with zipfile.ZipFile(file) as archive:
            return [(member.file_size, member.compress_size) for member in archive.infolist()]

    if expands_too_far(_library(sizes)):
        raise UnreadableFile(_EXPANDS)
    file.seek(0)
    book = _library(
        lambda: openpyxl.load_workbook(file, read_only=True, data_only=True, keep_links=False, keep_vba=False)
    )
    sheet = cast("object", book[_choose(book.sheetnames, rule.sheet)])  # a chart sheet too, whatever the stubs say
    if not isinstance(sheet, ReadOnlyWorksheet):
        raise UnreadableFile(_CHART)
    return lambda: _xlsx_cells(sheet, rule)


class _SheetParts(Protocol):
    """The parts of a read-only worksheet its own row reader uses (openpyxl 3.1.5; typeshed's stubs leave them out)."""

    _shared_strings: list[str]

    def _get_source(self) -> IO[bytes]: ...


class _BookParts(Protocol):
    """The parts of a read-only workbook its own row reader uses (openpyxl 3.1.5)."""

    epoch: datetime
    _date_formats: set[int]
    _timedelta_formats: set[int]


def _xlsx_cells(sheet: ReadOnlyWorksheet, rule: TabularRule) -> Iterator[tuple[str, ...]]:
    """The sheet's rows from row 1 as text, each row checked before anything is allocated for it (module docstring)."""
    parts = cast("_SheetParts", sheet)
    book = cast("_BookParts", sheet.parent)
    source = _library(parts._get_source)  # pyright: ignore[reportPrivateUsage]
    with source:
        parsed = WorkSheetParser(
            source,
            parts._shared_strings,  # pyright: ignore[reportPrivateUsage]
            data_only=True,
            epoch=book.epoch,
            date_formats=book._date_formats,  # pyright: ignore[reportPrivateUsage]
            timedelta_formats=book._timedelta_formats,  # pyright: ignore[reportPrivateUsage]
        ).parse()
        last = 0
        while (step := _library(lambda: next(parsed, None))) is not None:
            number, cells = step
            if number > MAX_ROWS:
                raise UnreadableFile(_NOT_VALID)
            if number <= last:
                raise UnreadableFile(_OUT_OF_ORDER)
            for _ in range(last + 1, number):
                yield ()  # a row the XML leaves out is a blank row
            last = number
            yield _xlsx_row(sheet, number, cells, rule)


def _xlsx_row(sheet: ReadOnlyWorksheet, number: int, cells: list[dict[str, Any]], rule: TabularRule) -> tuple[str, ...]:
    out: list[str] = []
    for cell in cells:
        column: int = cell["column"]  # at most ZZZ (18,278): openpyxl reads three letters at most
        if cell["row"] != number or column <= len(out):
            raise UnreadableFile(_OUT_OF_ORDER)
        out.extend([""] * (column - 1 - len(out)))
        value: CellValue = cell["value"]
        fmt = "General"
        if isinstance(value, int | float) and not isinstance(value, bool):
            shown = ReadOnlyCell(sheet, number, column, value, cell["data_type"], cell["style_id"])
            fmt = _library(partial(_number_format, shown))
        out.append(cell_text(value, fmt, rule))
    return tuple(out)


def _number_format(cell: ReadOnlyCell) -> str:
    return str(cell.number_format)  # looked up in the workbook's styles by the cell's style number
