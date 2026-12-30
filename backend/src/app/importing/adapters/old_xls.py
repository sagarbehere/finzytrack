"""The old binary XLS of Excel 97-2003 (BIFF8) as a sheet's rows for the tabular reader
(A-import slice I2, B.2 "Spreadsheets", B.6, B.3's security row, T9; BL-0512; CAP-IMP-XLS; S0332).

`xls_sheet(data, rule)` answers what `spreadsheet._Workbook.sheet` answers for an XLSX: the rule's sheet's range and
its rows (`SheetRow`), which `open_spreadsheet` hands to `extent`, `table` and `grid_rows` as it hands an XLSX's, so
every rule of `app.importing.core.sheet_rows` (a cell read as what it is, the scale its format shows, the side a Dr or
Cr word names, the faults listed in a date or money column, Excel's limits) holds for both formats alike.

**Three readers, each on what it does best** (S0332 Decisions; what xlrd is given: fix round 3):
- `compound_file.root_stream` takes the workbook's record stream out of the OLE2 container, strictly and bounded, so
  xlrd's own container reader (which walks the directory recursively with no visited mark) never runs on a file;
- a scan of the stream's records (`_book`, `_scan`) reads the few facts xlrd keeps no record of or reads loosely: the
  sheets in their order with their kinds (chart sheets counted, as v0.3's SheetJS counted them for `sheet_index`), the
  number formats the file writes itself, the sheet's stated range (`DIMENSIONS`: xlrd keeps only its last row and
  column), its formula cells, whether the sheet says its formulas were not calculated before it was saved
  (`UNCALCED`), and whether the workbook asks for every formula to be calculated again when it is opened (`RECALCID`
  naming engine 0); it reads the records as xlrd reads them (a formula under any of xlrd's three FORMULA codes, a stated
  range under either of its two DIMENSIONS codes, an embedded part opened by any of its four BOF codes and ended at
  its first EOF), so the two never disagree on which cells a sheet has; it bounds what xlrd will build (below);
- **xlrd 2.0.2** reads the records into cells (strings across `CONTINUE` records, the shared strings, RK numbers,
  each cell's format), on the bare stream, with formatting info, one sheet on demand, rows ragged,
  its log discarded. It is given **only the records the reader needs** (`_for_xlrd`, an allow-list): in the global
  part the sheet list, the shared strings, the cell and number formats and the epoch; in a worksheet the cells, a
  text formula's STRING and the records xlrd's FORMULA reader takes before it, the embedded parts' BOFs and the EOF;
  a CONTINUE goes where the record it continues goes. Every other record (defined names, external references, fonts,
  styles, drawings, notes, column widths, merged cells, the sheet's own DIMENSIONS, which the scan reads) reaches xlrd
  as a kind it reads nowhere, its length unchanged, so no handler of xlrd's but those runs on the file (the security
  red team found two of them allocating without limit on a crafted record, RT-1 and RT-2). Stripped, not refused: a
  bank's file holds such records (Excel writes fonts and styles in every workbook, and a defined name for a filter or
  a print area), and the reader never reads them.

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
recalculate a sheet), and every formula of a workbook whose `RECALCID` names engine 0 (MS-XLS: the application
recalculates every formula on open when the id is below its own engine's; Apache POI writes 0 when asked to have Excel
recalculate the workbook, and saves 0 for each formula it did not evaluate; security red team run 2, RT2-1), as an
XLSX's `fullCalcOnLoad`. A real engine's id (LibreOffice writes its own, 0x18D54) or no `RECALCID` (xlwt) reads the
saved results.

**A hostile file never exhausts the sidecar** (A-import B.3; shared-layer §4.3): the container is read as
`compound_file` says (each sector once, linear in the file); every record must lie inside the stream and hold at most
MS-XLS's 8,224 bytes (xlrd takes 65,535); the stream must begin with a workbook's BOF record, so it cannot be a compound
file again; no record kind appears more than 65,536 times in the workbook's global part (the old XLS numbers its cell
formats, fonts, number formats and names with 16 bits, so no workbook needs more; xlrd builds about 1.2 KB for each
24-byte cell format: every kind at its limit costs about 100 MB from a 6 MB file, measured in fix round 3, names and
fonts no longer reaching xlrd; A-import IR13 o); the shared strings (SST), the epoch (DATEMODE) and a number format's
number stand once (xlrd keeps the last), and so does the `RECALCID`, of MS-XLS's 8 bytes (RT2-1), and a number format
holds at most Excel's 255 characters (xlrd tests every format's text with a pattern quadratic in its length); the shared
strings are walked forward as xlrd walks them before it reads them (`_shared_strings`): a negative stated count, a
negative phonetic size (RT-2) or a string past the bytes refuses the file, so xlrd reads each string at least three
bytes after the last, and a text cell must name a string below the table's count (V3-3: xlrd reads the index signed); a
`MULRK` must be 6 + 6 x n bytes for the n >= 1 columns it states (RT2-3: xlrd reads its last column from its end and its
values from its front, so a short one read part of a value as the last column), a text cell of its own (`LABEL`) must be
exactly as long as the characters it states (V4-1: xlrd reads them from what it finds, so a cut record read a cut
amount), and a formula must lie within the sheet's 256 columns (RT2-2); the worksheets' parts lie after the global part
and apart, so each record is rewritten once; a sheet has at most one stated range, before its first cell and within
65,536 rows of 256 columns (the record states rows in 32 bits). A sheet's rows are xlrd's (65,536 rows of 256 columns at
most), each pass over them linear. A cell holding a value costs about 40 to 90 bytes (a shared text 42, a number 49 to
75, a short text of its own 87, the copies of the file included; a longer text of its own costs about three times its
bytes more, 1,655 bytes at 255 characters of two bytes each, verifier V4-3, still about 3 times its file), a formula
cell about 96 (its 30-byte record's copies), so a full sheet about 0.7 to 1.6 GiB, up to about 8 times its file; the
scan notes formula cells a bit each (at most 2 MiB a sheet; RT2-2: a set of them cost about 175 bytes a cell), kept only
when the sheet or the workbook asks for them to be calculated again; the shared strings' rich-text runs, which the
reader never reads, are emptied from xlrd's book before the sheet is read, so a text cell naming one costs no more
(V3-1: xlrd kept about 200 bytes a cell for them); xlrd makes each row as wide as its last cell, at about 13 bytes a
padding cell, so one cell a row in the last column costs up to about 300 times the file (a crafted sheet of one 10-byte
record a row), at most about 210 MB; with no cap on a file's size (A-import IC16) these multiples of the file are the
bound (IR13 o); what a spreadsheet cannot hold (a cell over 32,767 characters, a row over 131,072) refuses the file as
for an XLSX (`sheet_rows`).

**Silence and faults**: nothing is logged or printed (xlrd's log goes nowhere). xlrd raises anything on a damaged file
(an assertion, an index, a struct error), so each call into it is one step (`_step`): any exception it raises, but
running out of memory, refuses the file with the generic reason, quoting nothing; Finzytrack's own code runs outside
those steps, so a bug of its own is an internal error, never taken for the file's (EP-13).

Stated limits (A-import IR13 o): a formula's saved result is read when nothing in the file says it was not calculated:
Apache POI saves 0 for every formula it did not evaluate, and a workbook it writes with neither `UNCALCED` nor a
`RECALCID` of engine 0 reads those zeros as values, where Excel (which recalculates an old XLS on open) shows the real
ones; no marker in the format tells such a zero from a real one (RT2-1; the XLSX reader lists a formula with no saved
result, which POI's XLSX writer leaves out); nothing bounds xlrd's time or memory but these shapes (no child process;
S0332 Decisions); the shared strings cost xlrd up to about 35 times their bytes while it opens the book (rich-text runs
kept for each string; 2 MB measured at 70 MB); a text with runs in its own RSTRING record keeps them, about 34 times the
record; an Excel 5.0/95 workbook (BIFF5) is refused, saying so (refuse first, IMP-0075: no writer at hand makes one to
test with, so its reading could never be tested); a password-protected workbook (a BIFF `FILEPASS`, or an encrypted XLSX
package in an OLE2 file) is refused as damaged, with no specific reason; BIFF2 to BIFF4 files (Excel 2 to 4, before
1995, not compound files) are refused as not a spreadsheet; a compound file of version 4 (4,096-byte sectors) is refused
as damaged; a cell the file gives twice reads the second, as xlrd and SheetJS read it; a rule's `sheet_name` matches
worksheets only (a chart sheet's name is reported as no sheet); a formula whose result is the empty text (what xlwt
writes for every formula) reads as an empty cell, as v0.3 read it.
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
    FORMAT_TOO_LONG,
    FORMULA_NOT_RECALCULATED,
    MAX_FORMAT,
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
_RECALCID: Final = 0x01C1  # MS-XLS 2.4.215: the engine that last calculated the workbook (`dwBuild`; 8 bytes)
_FORMULAS: Final = frozenset({0x0006, 0x0206, 0x0406})  # xlrd's `XL_FORMULA_OPCODES`, read in any version
_CELLS: Final = frozenset(  # the formulas and every other cell record
    {0x0006, 0x0206, 0x0406, 0x00BD, 0x00BE, 0x00D6, 0x00FD, 0x0201, 0x0203, 0x0204, 0x0205, 0x027E}
)
_SST: Final = 0x00FC
_LABELSST: Final = 0x00FD
_MULRK: Final = 0x00BD
_LABEL: Final = 0x0204
_CONTINUE: Final = 0x003C
_ONCE: Final = frozenset({0x00FC, 0x0022, 0x01C1})  # SST, DATEMODE (xlrd keeps the last) and RECALCID: once
_MAX_RECORD: Final = 8_224  # MS-XLS 2.1.4: a record's data; xlrd takes up to 65,535
# The record kinds xlrd is given (module docstring; A-import IR13 o). The global part: EOF, BOUNDSHEET, SST, XF, FORMAT
# and DATEMODE. A worksheet: EOF, xlrd's four BOF codes (an embedded part, which xlrd skips), the cell records, and
# what xlrd's FORMULA reader takes after a text formula (STRING of either code, SHRFMLA, ARRAY, TABLEOP of any code;
# it refuses any other record there). A CONTINUE goes where the record it continues goes.
_GLOBAL_KINDS: Final = frozenset(
    {
        0x000A,  # EOF
        0x0085,  # BOUNDSHEET: the sheets
        0x00FC,  # SST: the shared strings, walked first (`_shared_strings`)
        0x00E0,  # XF: the cell formats
        0x041E,  # FORMAT: the number formats
        0x0022,  # DATEMODE: the epoch
    }
)
_SHEET_KINDS: Final = frozenset(
    {
        0x000A,  # EOF
        0x0009,  # BOF, each of xlrd's four codes: an embedded part, which xlrd skips
        0x0209,  # BOF
        0x0409,  # BOF
        0x0809,  # BOF
        0x0006,  # FORMULA, each of xlrd's three codes
        0x0206,  # FORMULA
        0x0406,  # FORMULA
        0x00BD,  # MULRK
        0x00BE,  # MULBLANK
        0x00D6,  # RSTRING
        0x00FD,  # LABELSST
        0x0201,  # BLANK
        0x0203,  # NUMBER
        0x0204,  # LABEL
        0x0205,  # BOOLERR
        0x027E,  # RK
        0x0207,  # STRING: a text formula's result
        0x0007,  # STRING, BIFF2's code
        0x04BC,  # SHRFMLA, and the five below: what xlrd's FORMULA reader takes before a text formula's STRING
        0x0221,  # ARRAY
        0x0236,  # TABLEOP
        0x0037,  # TABLEOP2
        0x0021,  # ARRAY2
        0x0036,  # TABLEOP, BIFF2's code
    }
)
_NEUTRAL: Final = 0x7FFF  # a kind xlrd 2.0.2 reads nowhere: no kind it names, no BOF, not 0x0000 (a DIMENSIONS to it)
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
    """What the scan of the workbook's global part reads: its sheets in order, the numbers of the formats it writes
    itself, how many shared strings its table holds (the count the walk read; 0 with no table), and whether it asks
    for every formula to be calculated again when it is opened (a `RECALCID` naming engine 0: RT2-1)."""

    sheets: list[_SheetEntry]
    written_formats: frozenset[int]
    strings: int
    recalculate: bool


@dataclass(frozen=True, slots=True)
class _Scan:
    """What the scan of one sheet reads: its stated range, and its formula cells when its saved results cannot be
    vouched for (the sheet holds `UNCALCED`, or the workbook asks for every formula to be calculated again): a bit a
    cell, row by row of 256 columns (at most 2 MiB; RT2-2), empty otherwise."""

    stated: Range | None
    stale: bytearray

    def is_stale(self, row: int, column: int) -> bool:
        """Whether the cell at (row, column), from 0, is a formula whose saved result cannot be vouched for."""
        bit = row * _COLUMNS + column
        return bit >> 3 < len(self.stale) and bool(self.stale[bit >> 3] >> (bit & 7) & 1)


def xls_sheet(data: bytes, rule: TabularRule) -> tuple[Range | None, _Rows]:
    """The rule's sheet's range (its stated range widened to its values) and its rows (module docstring); raises
    `UnreadableFile` when the file cannot be read."""
    stream = root_stream(data, ("Workbook", "Book"))
    if stream is None:
        raise UnreadableFile(DAMAGED)  # no workbook stream: an encrypted package, or another document
    book_facts = _book(stream)  # refuses a stream not beginning with a workbook's BOF before xlrd sees it
    given = _for_xlrd(stream, book_facts)
    book = _step(
        lambda: xlrd.open_workbook(
            file_contents=given,
            formatting_info=True,
            on_demand=True,
            ragged_rows=True,
            logfile=_Discard(),
            verbosity=0,
        )
    )
    # The book's rich-text runs of its shared strings, emptied before the sheet is read: xlrd would otherwise keep an
    # entry for every text cell naming such a string (V3-1, about 200 bytes a cell), and the reader never reads runs;
    # the texts are xlrd's `_sharedstrings`, untouched. Not in xlrd's stubs, so set through the instance's own dict.
    vars(book)["_rich_text_runlist_map"] = {}
    position, worksheet = _choose(book_facts, _step(book.sheet_names), rule.sheet)
    scan = _scan(stream, book_facts.sheets[position].offset, book_facts.strings, recalculate=book_facts.recalculate)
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
    stream's end, or holding more than MS-XLS's 8,224 bytes (RT-3: xlrd takes up to 65,535), refuses the file. The
    caller stops at the end it is looking for."""
    position = start
    while position + 4 <= len(stream):
        kind, length = struct.unpack_from("<HH", stream, position)
        if position + 4 + length > len(stream) or length > _MAX_RECORD:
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
    recalculate = False
    shared: list[memoryview] = []  # the SST's data and its CONTINUE records', as xlrd joins them
    continuing = False
    view = memoryview(stream)
    for kind, at, length in records:
        if kind == _EOF:
            return _Book(sheets, frozenset(written), _shared_strings(shared), recalculate)
        counts[kind] = counts.get(kind, 0) + 1
        if counts[kind] > MAX_OF_A_KIND:
            raise UnreadableFile(_TOO_MANY)
        if kind in _ONCE and counts[kind] > 1:
            raise UnreadableFile(DAMAGED)  # xlrd keeps the last; which one holds is not stated (RT-4, as XLSX's R7-1)
        if kind == _FILEPASS:
            raise UnreadableFile(DAMAGED)  # an encrypted workbook (IR13 o)
        continuing = kind == _SST or (continuing and kind == _CONTINUE)  # xlrd joins the CONTINUEs right after it
        if continuing:
            shared.append(view[at : at + length])
        if kind == _BOUNDSHEET:
            if length < 6:
                raise UnreadableFile(DAMAGED)
            offset, _, sheet_kind = struct.unpack_from("<IBB", stream, at)
            sheets.append(_SheetEntry(offset, sheet_kind))
        elif kind == _FORMAT:
            written.add(_format_number(stream, at, length, written))
        elif kind == _RECALCID:
            if length != 8:
                raise UnreadableFile(DAMAGED)  # MS-XLS's RecalcId is 8 bytes: its kind, 2 reserved, the engine's id
            recalculate = struct.unpack_from("<I", stream, at + 4)[0] == 0  # engine 0: Apache POI's "recalculate all"
    raise UnreadableFile(DAMAGED)  # unreachable: `_records` refuses a stream that ends first


def _format_number(stream: bytes, at: int, length: int, written: set[int]) -> int:
    """A FORMAT record's number. A number given twice refuses the file (RT-4: xlrd keeps the last, so an amount's
    scale would hang on the order), and so does a format longer than Excel's 255 characters, with the XLSX reader's
    reason (RT-3: xlrd tests every format's text with a pattern quadratic in its length, used by a cell or not)."""
    if length < 4:
        raise UnreadableFile(DAMAGED)  # no number and length: xlrd fails on it too
    number, characters = struct.unpack_from("<HH", stream, at)
    if number in written:
        raise UnreadableFile(DAMAGED)
    if characters > MAX_FORMAT:
        raise UnreadableFile(FORMAT_TOO_LONG)
    return number


def _shared_strings(parts: Sequence[memoryview]) -> int:
    """Refuses a table of shared strings (the SST's data, then each of its CONTINUE records') that xlrd would read
    outside its bytes or step back in (RT-2): walked forward as xlrd 2.0.2's `unpack_SST_table` walks it, each string's
    length, option byte, runs and phonetic block where xlrd reads them, a string's characters continued after an
    option byte, its runs only between runs, its phonetic block anywhere. A stated count below 0, or a phonetic size
    below 0 (which sends xlrd back to the same string as many times as the count states), refuses the file; each
    stated string must fit the bytes, so xlrd reads the stated count of strings forward, each at least three bytes on
    from the last, and stops (bytes after the last are not read). The walk is as long as the bytes: a count past them
    is refused when they run out. Returns the stated count (0 with no table), which a text cell's index must stay
    below (`_scan`)."""
    if not parts:
        return 0
    if len(parts[0]) < 8:
        raise UnreadableFile(DAMAGED)
    count = struct.unpack_from("<i", parts[0], 4)[0]
    if count < 0:
        raise UnreadableFile(DAMAGED)
    index, position = 0, 8
    data = parts[0]
    for left in range(count - 1, -1, -1):
        if position + 3 > len(data):
            raise UnreadableFile(DAMAGED)
        characters, options = struct.unpack_from("<HB", data, position)
        position += 3
        runs = phonetic = 0
        if options & 0x08:
            if position + 2 > len(data):
                raise UnreadableFile(DAMAGED)
            runs = struct.unpack_from("<H", data, position)[0]
            position += 2
        if options & 0x04:
            if position + 4 > len(data):
                raise UnreadableFile(DAMAGED)
            phonetic = struct.unpack_from("<i", data, position)[0]
            position += 4
            if phonetic < 0:
                raise UnreadableFile(DAMAGED)  # xlrd would step back (RT-2)
        got = 0
        while True:
            size = 2 if options & 0x01 else 1
            taken = min((len(data) - position) // size, characters - got)
            position += taken * size
            got += taken
            if got == characters:
                break
            index += 1  # the characters go on in the next record, after an option byte of their own
            if index == len(parts) or not parts[index]:
                raise UnreadableFile(DAMAGED)
            data, position = parts[index], 1
            options = data[0]
        for _ in range(runs):
            if position == len(data):
                index += 1
                if index == len(parts):
                    raise UnreadableFile(DAMAGED)
                data, position = parts[index], 0
            if position + 4 > len(data):
                raise UnreadableFile(DAMAGED)
            position += 4
        position += phonetic
        if position >= len(data):
            position -= len(data)
            index += 1
            if index == len(parts):
                if left or position:
                    raise UnreadableFile(DAMAGED)  # strings stated past the bytes, or a phonetic block past them
                return count
            data = parts[index]
            if position > len(data):
                raise UnreadableFile(DAMAGED)  # a phonetic block past the next record: xlrd would skip only one
    return count  # bytes after the last stated string are not read


def _for_xlrd(stream: bytes, book: _Book) -> bytes:
    """The stream as xlrd is given it: in the global part and in each worksheet's part, every record of a kind the
    reader does not need (`_GLOBAL_KINDS`, `_SHEET_KINDS`) takes a kind xlrd reads nowhere (`_NEUTRAL`), so none of
    xlrd's handlers for them runs (RT-1: a crafted defined name made xlrd allocate without limit); a CONTINUE goes where
    the record it continues goes. Lengths are unchanged, so every offset holds. The worksheets' parts lie after the
    global part, apart from each other, so each record is walked once (a writer lays them out so; a crafted overlap
    refuses the file). Chart sheets' parts are not walked: xlrd never reads them."""
    given = bytearray(stream)
    end = _strip(stream, given, 0, _GLOBAL_KINDS, sheet=False)
    for offset in sorted(entry.offset for entry in book.sheets if entry.kind == 0):
        if offset < end:
            raise UnreadableFile(DAMAGED)  # a worksheet inside the global part or inside another worksheet
        end = _strip(stream, given, offset, _SHEET_KINDS, sheet=True)
    return bytes(given)


def _strip(stream: bytes, given: bytearray, start: int, kinds: frozenset[int], *, sheet: bool) -> int:
    """`_for_xlrd` on one part, from its BOF at `start` (kept: the part's reader checks it) to its EOF, read as xlrd
    reads it (in a sheet, an embedded part ends at its first EOF; the global part at its first); where it ends."""
    records = _records(stream, start)
    next(records)
    keep = False  # whether the record a CONTINUE continues is kept
    embedded = False
    for kind, at, length in records:
        if kind != _CONTINUE:
            keep = kind in kinds
        if not keep:
            struct.pack_into("<H", given, at - 4, _NEUTRAL)
        if embedded:
            embedded = kind != _EOF
        elif kind == _EOF:
            return at + length
        elif sheet and kind in _BOFS:
            embedded = True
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


def _scan(stream: bytes, offset: int, strings: int, *, recalculate: bool) -> _Scan:
    """One worksheet's records from its BOF to its EOF, read as xlrd reads them: an embedded part (a chart's) opened by
    any of xlrd's four BOF codes is skipped to its first EOF, with no nesting; a stated range is a `DIMENSIONS` of
    either of xlrd's two codes holding data (an empty one is skipped); a formula a FORMULA record of any of xlrd's
    three codes. What it reads: the one stated range, before any cell; the formula cells, kept only when the sheet
    holds `UNCALCED` or the workbook asks for every formula to be calculated again (`recalculate`), as a bit a cell
    (RT2-2: at most 2 MiB, where a set cost about 175 bytes a formula). Refused as damaged before xlrd reads the sheet:
    a text cell naming a shared string (`LABELSST`) at or past the table's `strings` (V3-3: xlrd reads the index
    signed, so 0xFFFFFFFF would take the table's last string), or one that is not xlrd's 10 bytes; a formula past the
    sheet's 256 columns (RT2-2: xlrd refuses it only when it reads the sheet); a `MULRK` that is not 6 + 6 x n bytes
    for the n >= 1 columns it states (RT2-3: xlrd reads its last column from its last two bytes and its values from the
    front, so a short one reads part of a value as the last column); a `LABEL` that is not 9 + n or 9 + 2 x n bytes for
    the n characters it states, by its flag, or that flags rich text or phonetics (V4-1, `_label_whole`)."""
    if offset + 8 > len(stream):
        raise UnreadableFile(DAMAGED)
    records = _records(stream, offset)
    kind, at, length = next(records)
    if kind != _BOF or length < 4 or struct.unpack_from("<H", stream, at + 2)[0] != _WORKSHEET:
        raise UnreadableFile(DAMAGED)
    embedded = False
    stated: Range | None = None
    dimensions = cells = 0
    formulas = bytearray()  # a bit a cell, rows of 256 columns, grown to the last formula's row
    uncalced = False
    for kind, at, length in records:
        if embedded:
            embedded = kind != _EOF  # xlrd ends an embedded part at its first EOF
            continue
        if kind in _BOFS:
            embedded = True
        elif kind == _EOF:
            return _Scan(stated, formulas if uncalced or recalculate else bytearray())
        elif kind in _DIMENSIONS and length:
            dimensions += 1
            if dimensions > 1 or cells:
                raise UnreadableFile(DAMAGED)  # a second stated range, or one after the cells: which holds is unstated
            stated = _dimensions(stream, at, length)
        elif kind in _CELLS:
            cells += 1
            _cell_record(stream, kind, at, length, strings, formulas)
        elif kind == _UNCALCED:
            uncalced = True
    raise UnreadableFile(DAMAGED)  # unreachable: `_records` refuses a stream that ends first


def _cell_record(stream: bytes, kind: int, at: int, length: int, strings: int, formulas: bytearray) -> None:
    """`_scan`'s checks of one cell record (its docstring), a formula's cell noted in `formulas`."""
    if kind == _LABELSST and (length != 10 or struct.unpack_from("<I", stream, at + 6)[0] >= strings):
        raise UnreadableFile(DAMAGED)
    if kind == _LABEL and not _label_whole(stream, at, length):
        raise UnreadableFile(DAMAGED)
    if kind == _MULRK:
        if length < 12 or (length - 6) % 6:
            raise UnreadableFile(DAMAGED)
        first, last = struct.unpack_from("<H", stream, at + 2)[0], struct.unpack_from("<H", stream, at + length - 2)[0]
        if last - first + 1 != (length - 6) // 6:
            raise UnreadableFile(DAMAGED)
    if kind in _FORMULAS:
        if length < 4:
            raise UnreadableFile(DAMAGED)
        row, column = struct.unpack_from("<HH", stream, at)
        if column >= _COLUMNS:
            raise UnreadableFile(DAMAGED)
        bit = row * _COLUMNS + column
        if len(formulas) <= bit >> 3:
            formulas.extend(bytes((row + 1) * _COLUMNS // 8 - len(formulas)))
        formulas[bit >> 3] |= 1 << (bit & 7)


def _label_whole(stream: bytes, at: int, length: int) -> bool:
    """Whether a BIFF8 `LABEL` holds exactly the text it states (verifier V4-1): its cell (6 bytes), then MS-XLS's
    XLUnicodeString: the character count (2 bytes), a flag byte (bit 0: two bytes a character) and the characters, so
    9 + count x (1 or 2) bytes, with neither the rich-text bit (0x08) nor the phonetic bit (0x04), which that string
    does not carry and past whose sizes xlrd would read. xlrd reads the stated count from the bytes it finds (it slices
    them), so a shorter record read its text cut short and a longer one read only its stated part: an amount 1234.56
    read 1234.50. An empty text may come without its flag byte (8 bytes), as xlrd reads it."""
    if length < 8:  # no whole count: never read the count from the next record's bytes
        return False
    count = struct.unpack_from("<H", stream, at + 6)[0]
    if length == 8:
        return count == 0
    flags = stream[at + 8]
    return not flags & 0x0C and length == 9 + count * (2 if flags & 0x01 else 1)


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
            fault = FORMULA_NOT_RECALCULATED if scan.is_stale(r, c) else None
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
