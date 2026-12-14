"""A spreadsheet statement's rows for the tabular reader (A-import slice I2, B.2 "Spreadsheets", B.6, B.3's security
row, T9; CAP-IMP-XLS; S0296).

`open_spreadsheet(file, rule)` reads the workbook in `file` (a seekable binary file the caller opened; I4b's
`import.parse_file` reads by path through the platform's read port) and answers `OpenRows` for
`app.importing.core.tabular.read_rows`: the rule's sheet's table, each cell as text (`app.importing.core.sheet_rows`),
cut by the skip counts (`grid_rows`). What the file is comes from its bytes, never its name: a zip archive is read as
XLSX. An OLE2 compound file (the old binary XLS of Excel 97-2003, or a password-protected workbook) is refused with
its own reason for now: B.6's reader for it, xlrd, carries a licence clause that is the owner's to accept
(`design/inbox/20261211-xlrd-licence-old-xls.md`, BL-0512). Anything else, a web page or a text file under an `.xls`
name among them, is refused (`design/inbox/20261211-html-or-text-under-xls-name.md`).

**The reader reads the few parts of the workbook it needs itself** (S0296 fix round 1, V1 and RT-1 to RT-3; it
replaces openpyxl, whose reader builds a whole `<row>` element and every cell of it, holds `styles.xml` and the sheet's
other blocks as trees, and drops a row that comes out of order): the package's relationships, the workbook (its sheets,
its epoch, whether it asks for its formulas to be calculated again), the workbook's relationships, the styles (number
formats and the cell formats that use them), the shared strings and the sheet, each **streamed** through defusedxml's
`iterparse` (a DTD of any kind is refused: no entity, external or not, is ever read), each element let go when it
ends, so a part costs memory for the elements open at that moment, nesting at most 64 deep. Part names are
found as OPC finds them, regardless of case; a name given twice in two cases is refused.
- **The sheet's rows** are read one at a time: a row number past 1,048,576 or out of order is refused before the row
  is read, a cell's column is checked before the cell is kept (out of order, repeated, past XFD: refused), a cell with
  nothing in it is never kept (wherever the file puts it), and a row whose cells hold more than 131,072 characters in
  all is refused as it is read, so one row costs at most that much text and its cells' small records, whatever the
  file says (one element's attributes excepted: the XML parser builds them whole, bounded by the expansion ratio).
  A cell outside a row is refused. **Every part the reader reads is read as the schema places them** (`_owned`; fix
  rounds 2 to 4, RT N8-N10, V3-1, V3-4, R4-1, R4-3; an element in no namespace is not the main one): a relationship only
  as its part root's child, the workbook's sheets only at `sheets/sheet`, the styles' formats only at `numFmts/numFmt`
  and `cellXfs/xf`, a row only as a child of the one `sheetData`, a cell only as a child of a row, its value, formula
  and inline string only as its children, a string's text only in its `si` or in a run of it; an `extLst` and all it
  holds are skipped, never read; a second `sheets`, `workbookPr`, `calcPr`, `numFmts`, `cellXfs` or `dimension`, a
  relationship id or number format id given twice, a second `officeDocument`, `styles` or `sharedStrings` relationship
  (each relationships part read whole first), or a rule's `sheet_name` that two sheets' names equal exactly refuse the
  file (R5-2, R6-1, R7-1 to R7-3); inside `sheetData` and the shared strings every element is in the main namespace and
  one its parent may hold; a second `sheetData`, a row or cell elsewhere, a cell with two values (a `v` and an inline
  string, or two of either) or two formulas, and a string with two texts or a text beside runs refuse the file, never
  read partly. A cell reference's row has at most 7 digits and its column at most 3 letters before either is read as a
  number; a number beyond a double's range (`1E+400`, `1E-999999999`) is refused; an escape naming half a surrogate pair
  is refused; a part declaring an encoding Python does not know is refused (the parser's own `LookupError`, caught in
  its step only).
- **The shared strings** are kept as one text and an offset per string (each string at most 32,767 characters), so they
  cost about their own characters plus eight bytes a string; **the styles** keep each cell format's number format's
  facts, worked out once (`sheet_rows.number_format`: date or not, decimals shown, zero padding, the sign each section
  shows; fix round 2, R2-1), at most 64,000 cell formats and 64,000 number formats (Excel's own limit for cell
  formats), each code at most 255 characters (Excel's limit), else refused.
- **The expansion-ratio guard** (T9): before any part is read, every member of the archive is checked from the zip's
  directory, and the file is refused when one would unpack to more than `EXPANSION_RATIO` (100) times its packed size
  ("The file would unpack to far more than its own size."). This is a ratio, never a size limit (owner, T6-T8: a large
  statement takes long and is read whole). A spreadsheet's XML packs 5 to 15 times (measured on statements of 100 to
  50,000 rows, and a sheet of 50,000 identical rows); a zip bomb packs about 1,000 times. Each member is checked, so a
  bomb diluted by a large incompressible member is still refused. A member packed with anything but deflate (or not
  packed) is refused before any is read: Open XML packs with deflate only (ECMA-376 Part 2), and Python's zipfile
  unpacks an lzma member's whole chunk before cutting it to the size the directory states (S0296 V9: 20 MB from 4 KB),
  where it unpacks deflate a bounded piece at a time. So a lying directory buys a shorter part, which fails to parse
  and is refused (tests).

So the memory a file costs is at most about the shared strings' characters, the styles' formats, one row of text and
the open elements, each bounded by the ratio guard or a limit of Excel's own, never by the file's size.

**Values and formulas**: a cell's saved result is read, never computed. A formula with no saved result, and every
formula of a workbook that says its formulas must be calculated again (`fullCalcOnLoad`, which openpyxl and xlsxwriter
write), is a fault, so a row with one in a date or money column is listed (RT-4: such a cell reads 0 or nothing).

**Silence and faults**: nothing is logged or printed. A fault the libraries raise while reading the file's bytes
(zipfile, zlib, bzip2, lzma, the XML parser, defusedxml's refusals) refuses the file with a generic reason quoting
nothing of it (`_FILE_FAULTS`, caught around each library step only); Finzytrack's own code runs outside those steps, so
a bug of its own is an internal error, never taken for the file's (EP-13).

The sheet is the rule's `sheet_name`, else its `sheet_index` from 0, among every sheet the workbook lists, hidden and
very hidden ones included (as v0.3's SheetJS counted them; hidden rows are read too). A chart sheet chosen is refused,
and so is a sheet whose part is missing or external. A Strict Open XML workbook is refused with what to do.

Stated limits (A-import IR13): the old binary XLS (BL-0512); a password-protected workbook is refused with the old
XLS's reason (both are OLE2 files); a number format's conditional sections (`[>=100000]`) are not judged for a sign; an
XLSX that names a sheet's part with percent-escapes is read by its unescaped name.
"""

from __future__ import annotations

import io
import posixpath
import re
import zipfile
import zlib
from array import array
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import IO, BinaryIO, Final
from urllib.parse import unquote
from xml.etree.ElementTree import Element, ParseError

import defusedxml
import defusedxml.ElementTree

from app.importing.core.buckets import UnreadableFile
from app.importing.core.rows import OpenRows, SourceRow, grid_rows
from app.importing.core.sheet_rows import (
    FORMULA_NOT_RECALCULATED,
    FORMULA_NOT_SAVED,
    MAX_CELL,
    MAX_COLUMNS,
    MAX_ROW_TEXT,
    MAX_ROWS,
    CellValue,
    NumberFormat,
    Range,
    SheetCell,
    SheetRow,
    cell_text,
    extent,
    number_format,
    number_value,
    parse_range,
    serial_datetime,
    shown_by_word,
    shown_sign,
    shows_two_signs,
    shows_unchecked_side,
    table,
)
from app.importing.rules.model import TabularRule

__all__ = ["EXPANSION_RATIO", "NOT_A_SPREADSHEET", "OLD_XLS", "STRICT", "expands_too_far", "open_spreadsheet"]

EXPANSION_RATIO: Final = 100
MAX_FORMATS: Final = 64_000
_MAX_DEPTH: Final = 64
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
STRICT: Final = (
    "Finzytrack cannot read a Strict Open XML spreadsheet. Open it in a spreadsheet program and save it as an Excel "
    "Workbook (XLSX)."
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
_OUTSIDE_ROW: Final = "The file is not a valid spreadsheet: a cell lies outside any row."
_ROW_TOO_LONG: Final = "The file has a row holding more than 131,072 characters in all, which no statement row does."
_TOO_MANY_FORMATS: Final = "The file is not a valid spreadsheet: it has more than 64,000 cell or number formats."
_TOO_DEEP: Final = "The file is not a valid spreadsheet: its parts nest deeper than a spreadsheet's do."
_NO_CHARACTER: Final = "The file is not a valid spreadsheet: a cell holds a character that is no text."
_CHART: Final = "The rule's sheet holds a chart, not a table."
_PACKING: Final = "The file is not a valid spreadsheet: a part is packed in a way spreadsheets never are."
_FILE_FAULTS: Final = (
    zipfile.BadZipFile,
    zlib.error,
    OSError,
    EOFError,
    NotImplementedError,
    RuntimeError,  # zipfile: an encrypted member
    ValueError,  # zipfile: a member whose stated place lies before the file (a negative seek); defusedxml's refusals
    OverflowError,  # zipfile: a zip64 field stating a place past what a seek can reach (V3-2)
    ParseError,
    defusedxml.DefusedXmlException,
)

_MAIN: Final = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_STRICT_MAIN: Final = "http://purl.oclc.org/ooxml/spreadsheetml/main"
_DOC_RELS: Final = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_STRICT_DOC_RELS: Final = "http://purl.oclc.org/ooxml/officeDocument/relationships"
_PKG_RELS: Final = "http://schemas.openxmlformats.org/package/2006/relationships"
_ESCAPE: Final = re.compile(r"_x([0-9A-Fa-f]{4})_")
_CELL_REF: Final = re.compile(r"\$?([A-Z]{1,3})\$?([0-9]{1,7})")  # bounded before `int` (R2-2)
_DIGITS_ONLY: Final = re.compile(r"[0-9]{1,10}")

type _Rows = Callable[[], Iterator[SheetRow]]
"""Gives the sheet's rows as the file has them; a fresh pass each call."""


def open_spreadsheet(file: BinaryIO, rule: TabularRule) -> OpenRows:
    """The rows of the rule's sheet of the workbook in `file`, for `read_rows` (module docstring); raises
    `UnreadableFile` when the file cannot be read."""
    head = file.read(8)
    file.seek(0)
    if head.startswith(_ZIP):
        stated, rows = _Workbook(file).sheet(rule)
    elif head == _OLE2:
        raise UnreadableFile(OLD_XLS)
    else:
        raise UnreadableFile(NOT_A_SPREADSHEET)
    where = extent(rows(), stated)

    def open_rows(skip_start: int, skip_end: int) -> Iterable[SourceRow]:
        return grid_rows(table(rows(), where, rule), skip_start, skip_end)

    return open_rows


def expands_too_far(members: Iterable[tuple[int, int]]) -> bool:
    """Whether a member of an archive, given as `(unpacked size, packed size)` from the zip's directory, unpacks to more
    than `EXPANSION_RATIO` times its packed size (module docstring; T9: a ratio, never a size)."""
    return any(unpacked > EXPANSION_RATIO * max(packed, 1) for unpacked, packed in members)


def _step[T](call: Callable[[], T]) -> T:
    """One library step on the file's bytes; a fault it raises is the file's (module docstring)."""
    try:
        return call()
    except _FILE_FAULTS:
        raise UnreadableFile(_DAMAGED) from None


def _parse_step[T](call: Callable[[], T]) -> T:
    """One step of the XML parser on a part's bytes: also an encoding the part declares that Python does not know
    (`LookupError`, raised by the parser itself; the reader's own code never runs inside; RT N2)."""
    try:
        return call()
    except (*_FILE_FAULTS, LookupError):
        raise UnreadableFile(_DAMAGED) from None


def _events(stream: IO[bytes]) -> Iterator[tuple[str, Element, list[Element]]]:
    """A part's elements as they start and end, with the elements open around them; each element is let go (removed
    from its parent) when it ends, so only the open ones are held."""
    parsed = _parse_step(lambda: defusedxml.ElementTree.iterparse(stream, events=("start", "end"), forbid_dtd=True))
    open_: list[Element] = []
    while (item := _parse_step(lambda: next(parsed, None))) is not None:
        event, element = item
        if event == "start":
            open_.append(element)
            if len(open_) > _MAX_DEPTH:
                raise UnreadableFile(_TOO_DEEP)
            yield event, element, open_
            continue
        yield event, element, open_
        open_.pop()
        if open_:
            open_[-1].remove(element)


def _local(tag: str) -> tuple[str, str]:
    namespace, _, name = tag[1:].partition("}") if tag.startswith("{") else ("", "", tag)
    return namespace, name


def _unescaped(text: str) -> str:
    """Open XML's `_xHHHH_` escapes read (Excel writes them for characters XML cannot hold); an escape that names half
    a surrogate pair is no character, so the file is refused (S0296 red team run 2, N7)."""
    return _ESCAPE.sub(_escaped_character, text)


def _escaped_character(match: re.Match[str]) -> str:
    code = int(match[1], 16)
    if 0xD800 <= code <= 0xDFFF:
        raise UnreadableFile(_NO_CHARACTER)
    return chr(code)


class _SharedStrings:
    """The shared strings as one text and their offsets (module docstring)."""

    def __init__(self, text: str, offsets: array[int]) -> None:
        self._text = text
        self._offsets = offsets

    def __getitem__(self, index: int) -> str:
        if not 0 <= index < len(self._offsets) - 1:
            raise UnreadableFile(_DAMAGED)
        return self._text[self._offsets[index] : self._offsets[index + 1]]


class _Workbook:
    """The parts of an XLSX package the reader needs, found and read as the module docstring says."""

    def __init__(self, file: BinaryIO) -> None:
        archive = _step(lambda: zipfile.ZipFile(file))
        infos = _step(archive.infolist)
        if any(info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) for info in infos):
            raise UnreadableFile(_PACKING)  # Open XML packs with deflate or not at all (ECMA-376 Part 2)
        if expands_too_far((info.file_size, info.compress_size) for info in infos):
            raise UnreadableFile(_EXPANDS)
        self._archive = archive
        self._parts: dict[str, zipfile.ZipInfo] = {}
        for info in infos:
            key = info.filename.casefold()
            if key in self._parts:
                raise UnreadableFile(_DAMAGED)  # one part name twice: which one a reader takes is not stated
            self._parts[key] = info

    def sheet(self, rule: TabularRule) -> tuple[Range | None, _Rows]:
        """The rule's sheet's stated range and its rows."""
        workbook = self._office_document()
        date1904, stale, rel_id = self._workbook(workbook, rule.sheet)
        rels, kinds = self._relationships(workbook)
        target = rels.get(rel_id)
        if target is None or target[2]:
            raise UnreadableFile(_DAMAGED)  # no part, or an external one
        kind, path, _ = target
        if kind == "chartsheet":
            raise UnreadableFile(_CHART)
        if kind != "worksheet" or path.casefold() not in self._parts:
            raise UnreadableFile(_DAMAGED)
        formats = self._styles(kinds.get("styles"))
        strings = self._shared_strings(kinds.get("sharedStrings"))
        sheet = _Sheet(self, path, formats, strings, date1904, stale)
        return sheet.stated(), lambda: sheet.rows(rule)

    def open(self, path: str) -> IO[bytes]:
        info = self._parts.get(path.casefold())
        if info is None:
            raise UnreadableFile(_DAMAGED)
        return _step(lambda: self._archive.open(info))

    def _relations(self, path: str) -> list[tuple[str, str, str, bool]]:
        """A relationships part's entries: id, type, target, external; each only as a child of the part's root, as the
        schema places it (OPC's CT_Relationships; S0296 fix round 4, R4-1's rule for every part read); an id given
        twice refuses the file (an `xsd:ID`: which entry it names is not stated; R6-1). The whole part is read before
        any entry is used, so a repeated id refuses wherever it stands (R7-2)."""
        if path.casefold() not in self._parts:
            return []
        ids: set[str] = set()
        entries: list[tuple[str, str, str, bool]] = []
        with self.open(path) as stream:
            for event, element, open_ in _events(stream):
                if event == "start" and len(open_) == 1 and _local(element.tag) != (_PKG_RELS, "Relationships"):
                    raise UnreadableFile(_DAMAGED)
                if event == "end" and len(open_) == 2 and _local(element.tag) == (_PKG_RELS, "Relationship"):
                    a = element.attrib
                    if a.get("Id", "") in ids:
                        raise UnreadableFile(_DAMAGED)
                    ids.add(a.get("Id", ""))
                    entries.append(
                        (
                            a.get("Id", ""),
                            a.get("Type", ""),
                            a.get("Target", ""),
                            a.get("TargetMode", "").casefold() == "external",
                        )
                    )
        return entries

    def _office_document(self) -> str:
        """The package's one workbook; a second `officeDocument` relationship refuses the file (ECMA-376 allows one;
        R7-1)."""
        found: list[str] = []
        for _, kind, target, external in self._relations("_rels/.rels"):
            if kind.startswith(_STRICT_DOC_RELS):
                raise UnreadableFile(STRICT)
            if kind == f"{_DOC_RELS}/officeDocument" and not external:
                found.append(_resolve("", target))
        if len(found) != 1:
            raise UnreadableFile(_DAMAGED)
        return found[0]

    def _workbook(self, path: str, sheet: int | str) -> tuple[bool, bool, str]:
        """The workbook's epoch (1904 or not), whether it asks for its formulas to be calculated again, and the
        relationship id of the rule's sheet."""
        date1904 = stale = False
        chosen: str | None = None
        count = 0
        named = 0  # the sheets named exactly as the rule's `sheet_name` (R7-3)
        with self.open(path) as stream:
            for event, element, where in _owned(stream, _workbook_part()):
                if event != "end":
                    continue
                if where == ("workbook", "workbookPr"):
                    date1904 = element.get("date1904", "").casefold() in ("1", "true")
                elif where == ("workbook", "calcPr"):
                    stale = element.get("fullCalcOnLoad", "").casefold() in ("1", "true")
                elif where == ("workbook", "sheets", "sheet"):
                    name = element.get("name", "")
                    named += isinstance(sheet, str) and name == sheet
                    found = (sheet == count) if isinstance(sheet, int) else (name == sheet)
                    if found and chosen is None:
                        chosen = element.get(f"{{{_DOC_RELS}}}id", "")
                    count += 1
        if named > 1:
            msg = (
                f'The spreadsheet has more than one sheet named "{sheet}". '
                "Rename one of them, or choose the sheet by its number (sheet_index)."
            )
            raise UnreadableFile(msg)
        if chosen is None:
            if isinstance(sheet, str):
                msg = f'The spreadsheet has no sheet named "{sheet}".'
            else:
                msg = f"The spreadsheet has no sheet at the rule's sheet_index {sheet} (the first sheet is 0)."
            raise UnreadableFile(msg)
        return date1904, stale, chosen

    def _relationships(
        self, workbook: str
    ) -> tuple[dict[str, tuple[str, str, bool]], dict[str, tuple[str, str, bool]]]:
        """The workbook's relationships by id, and its styles and shared strings by kind, in two tables, so an id that
        reads like a kind (`styles`) is only an id (S0296 red team run 2); a second styles or shared strings
        relationship refuses the file (a workbook has at most one of each; R7-1)."""
        folder, name = posixpath.split(workbook)
        by_id: dict[str, tuple[str, str, bool]] = {}
        by_kind: dict[str, tuple[str, str, bool]] = {}
        for rel_id, kind, target, external in self._relations(posixpath.join(folder, "_rels", name + ".rels")):
            short = kind.rsplit("/", 1)[-1] if kind.startswith(_DOC_RELS + "/") else ""
            entry = (short, _resolve(folder, target), external)
            if short in ("styles", "sharedStrings"):
                if short in by_kind:
                    raise UnreadableFile(_DAMAGED)
                by_kind[short] = entry
            by_id.setdefault(rel_id, entry)
        return by_id, by_kind

    def _styles(self, entry: tuple[str, str, bool] | None) -> list[NumberFormat]:
        """Each cell format's number format's facts, by the cell format's number (`s` on a cell), worked out once here
        (S0296 R2-1); a format longer than Excel's 255 characters is refused (`number_format`)."""
        if entry is None or entry[2] or entry[1].casefold() not in self._parts:
            return []
        custom: dict[int, str] = {}
        ids: list[int] = []
        with self.open(entry[1]) as stream:
            for event, element, where in _owned(stream, _styles_part()):
                if event != "end":
                    continue
                if where == ("styleSheet", "numFmts", "numFmt"):
                    if len(custom) >= MAX_FORMATS:
                        raise UnreadableFile(_TOO_MANY_FORMATS)
                    number = element.get("numFmtId", "")
                    if _DIGITS_ONLY.fullmatch(number):
                        if int(number) in custom:
                            raise UnreadableFile(_DAMAGED)  # one id, two formats: which is meant is unstated (R6-1)
                        custom[int(number)] = element.get("formatCode", "General")
                elif where == ("styleSheet", "cellXfs", "xf"):
                    if len(ids) >= MAX_FORMATS:
                        raise UnreadableFile(_TOO_MANY_FORMATS)
                    number = element.get("numFmtId", "0")
                    ids.append(int(number) if _DIGITS_ONLY.fullmatch(number) else 0)
        builtin = _builtin_formats()
        facts = {i: number_format(code) for i, code in custom.items()}  # every custom code checked, used or not
        shared = {i: number_format(builtin.get(i, "General")) for i in set(ids) - set(facts)}
        return [facts[i] if i in facts else shared[i] for i in ids]

    def _shared_strings(self, entry: tuple[str, str, bool] | None) -> _SharedStrings:
        text = io.StringIO()
        offsets = array("Q", [0])
        if entry is not None and not entry[2] and entry[1].casefold() in self._parts:
            pieces: list[str] = []
            length = 0
            with self.open(entry[1]) as stream:
                for event, element, path in _owned(stream, _strings()):
                    if event != "end":
                        continue
                    if path in (("sst", "si", "t"), ("sst", "si", "r", "t")):
                        pieces.append(element.text or "")
                        length += len(pieces[-1])
                        if length > MAX_CELL * 7:  # an escape `_x0041_` is 7 characters for one; checked again below
                            raise UnreadableFile(_NOT_VALID)
                    elif path == ("sst", "si"):
                        string = _unescaped("".join(pieces))
                        pieces, length = [], 0
                        if len(string) > MAX_CELL:
                            raise UnreadableFile(_NOT_VALID)
                        text.write(string)
                        offsets.append(offsets[-1] + len(string))
        return _SharedStrings(text.getvalue(), offsets)


def _builtin_formats() -> dict[int, str]:
    """The built-in number formats by number (ECMA-376 Part 1, 18.8.30; the East Asian dates as one date)."""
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


def _resolve(folder: str, target: str) -> str:
    """A relationship's target as a part name: from the package's root when it starts with `/`, else from `folder`."""
    target = unquote(target)
    path = posixpath.normpath(target.lstrip("/") if target.startswith("/") else posixpath.join(folder, target))
    if path.startswith("..") or path.startswith("/"):
        raise UnreadableFile(_DAMAGED)
    return path


class _Sheet:
    """One worksheet part, read pass by pass (module docstring)."""

    def __init__(
        self,
        book: _Workbook,
        path: str,
        formats: list[NumberFormat],
        strings: _SharedStrings,
        date1904: bool,
        stale: bool,
    ) -> None:
        self._book = book
        self._path = path
        self._formats = formats
        self._strings = strings
        self._date1904 = date1904
        self._stale = stale
        self._general = number_format("General")

    def stated(self) -> Range | None:
        """The range the sheet states (its `<dimension>`), read up to the sheet's data."""
        with self._book.open(self._path) as stream:
            for event, element, path in _owned(stream, _sheet()):
                if event == "start" and path == ("worksheet", "sheetData"):
                    return None
                if event == "end" and path == ("worksheet", "dimension"):
                    return parse_range(element.get("ref", ""))
        return None

    def rows(self, rule: TabularRule) -> Iterator[SheetRow]:
        """The sheet's rows as the file gives them, read only at their schema positions (`_owned`): a row as a child
        of the one `sheetData`, a cell as a child of a row, its value, formula and inline string as its children."""
        number = 0
        cells: list[SheetCell] = []
        column = total = 0
        value: str | None = None
        formula = False
        inline: list[str] = []
        inline_length = 0
        with self._book.open(self._path) as stream:
            for event, element, path in _owned(stream, _sheet()):
                if event == "start":
                    if path == ("worksheet", "sheetData", "row"):
                        number = _row_number(element.get("r"), number)
                        cells, column, total = [], 0, 0
                    elif path == ("worksheet", "sheetData", "c"):
                        raise UnreadableFile(_OUTSIDE_ROW)
                    elif path == _CELL:
                        value, formula, inline, inline_length = None, False, [], 0
                    continue
                if path == (*_CELL, "v"):
                    value = element.text or ""
                elif path == (*_CELL, "f"):
                    formula = True
                elif path in ((*_CELL, "is", "t"), (*_CELL, "is", "r", "t")):
                    inline.append(element.text or "")
                    inline_length += len(inline[-1])
                    if inline_length > MAX_CELL * 7:  # an escape is 7 characters for one; checked again below
                        raise UnreadableFile(_NOT_VALID)
                elif path == _CELL:
                    column = _column(element.get("r"), number, column)
                    cell = self._cell(element.get("t", "n"), element.get("s"), value, formula, inline, column, rule)
                    if cell is not None:
                        total += len(cell.text)
                        if total > MAX_ROW_TEXT:
                            raise UnreadableFile(_ROW_TOO_LONG)
                        cells.append(cell)
                elif path == ("worksheet", "sheetData", "row"):
                    yield number, cells

    def _cell(
        self,
        kind: str,
        style: str | None,
        value: str | None,
        formula: bool,
        inline: list[str],
        column: int,
        rule: TabularRule,
    ) -> SheetCell | None:
        """A cell as the text the reader reads, with its fault; None for a cell holding nothing."""
        fault = None
        if formula and not value and kind not in ("inlineStr", "str"):
            fault = FORMULA_NOT_SAVED  # no `<v>`, or an empty one (openpyxl writes `<f>...</f><v/>`; R2-3)
        elif formula and value is None and kind == "str":
            fault = FORMULA_NOT_SAVED
        elif formula and self._stale:
            fault = FORMULA_NOT_RECALCULATED
        held: CellValue = None
        fmt = self._general
        shown: int | None = None
        value_sign = 0
        word = two_signs = unchecked = False
        match kind:
            case "s":
                if value:
                    if not _DIGITS_ONLY.fullmatch(value):
                        raise UnreadableFile(_DAMAGED)
                    held = self._strings[int(value)]
            case "inlineStr":
                held = _unescaped("".join(inline))
            case "str" | "e":
                held = _unescaped(value) if value is not None and kind == "str" else value
            case "b":
                if value:
                    if value not in ("0", "1"):
                        raise UnreadableFile(_DAMAGED)
                    held = value == "1"
            case "d":
                if value:
                    held = _iso_datetime(value)
            case "n":
                if value:
                    number = number_value(value.strip())
                    if number is None:
                        raise UnreadableFile(_DAMAGED)
                    fmt = self._format(style)
                    when = serial_datetime(number, self._date1904) if fmt.is_date else None
                    if when is not None:
                        held = when
                    elif fmt.is_date:
                        held, fmt = (
                            number,
                            self._general,
                        )  # a serial that names no day: a number, listed in a date column
                    else:
                        held = number
                        shown = shown_sign(fmt, number)  # judged against the column's side by the table
                        word = shown_by_word(fmt, number)
                        two_signs = shows_two_signs(fmt, number)
                        unchecked = shows_unchecked_side(fmt)
                        value_sign = 0 if number.is_zero() else (1 if number > 0 else -1)
            case _:
                raise UnreadableFile(_DAMAGED)
        text = cell_text(held, fmt, rule)
        if len(text) > MAX_CELL:
            raise UnreadableFile(_NOT_VALID)
        if not text and fault is None:
            return None
        money = cell_text(held, fmt, rule, money=True) if isinstance(held, Decimal) else text
        money_text = money if money != text else None
        return SheetCell(column, text, fault, shown, value_sign, word, money_text, two_signs, unchecked)

    def _format(self, style: str | None) -> NumberFormat:
        if style is None or not _DIGITS_ONLY.fullmatch(style) or int(style) >= len(self._formats):
            return self._general
        return self._formats[int(style)]


@dataclass(frozen=True, slots=True)
class _Part:
    """A part the reader reads: its root's name, the path of the region read strictly (every element there in the main
    namespace and one its parent may hold; None for the workbook and the styles, read by path only), and the
    main-namespace names that may stand nowhere else."""

    root: str
    region: tuple[str, ...] | None
    elsewhere: frozenset[str]
    once: frozenset[tuple[str, ...]] = frozenset()  # paths the schema allows once: a second refuses the file (R5-2)


def _sheet() -> _Part:
    """The worksheet part: its rows are read strictly inside the one `sheetData`, and stand nowhere else; its
    `dimension` stands once (CT_Worksheet; R6-1)."""
    rows = frozenset({"sheetData", "row", "c"})
    return _Part("worksheet", ("worksheet", "sheetData"), rows, frozenset({("worksheet", "dimension")}))


def _workbook_part() -> _Part:
    """The workbook part: read by path; its `sheets`, `workbookPr` and `calcPr` stand once (CT_Workbook)."""
    paths = (("workbook", "sheets"), ("workbook", "workbookPr"), ("workbook", "calcPr"))
    return _Part("workbook", None, frozenset(), frozenset(paths))


def _styles_part() -> _Part:
    """The styles part: read by path; its `numFmts` and `cellXfs` stand once (CT_Stylesheet)."""
    return _Part("styleSheet", None, frozenset(), frozenset({("styleSheet", "numFmts"), ("styleSheet", "cellXfs")}))


def _strings() -> _Part:
    """The shared-strings part: read strictly from its root."""
    return _Part("sst", ("sst",), frozenset())


_CELL: Final = ("worksheet", "sheetData", "row", "c")


def _children(parent: str) -> frozenset[str]:
    """The elements an element of a region may hold (ECMA-376 Part 1, 18.3.1 and 18.4). `rPr` holds any of the main
    namespace's run properties, each empty; `extLst` anything, never read."""
    match parent:
        case "sst":
            return frozenset({"si", "extLst"})
        case "sheetData":
            return frozenset({"row", "c"})  # a cell outside a row is refused with its own reason
        case "row":
            return frozenset({"c", "extLst"})
        case "c":
            return frozenset({"f", "v", "is", "extLst"})
        case "si" | "is":
            return frozenset({"t", "r", "rPh", "phoneticPr"})
        case "r":
            return frozenset({"rPr", "t"})
        case "rPh":
            return frozenset({"t"})
        case _:
            return frozenset()


def _owned(stream: IO[bytes], part: _Part) -> Iterator[tuple[str, Element, tuple[str, ...]]]:
    """A part's elements as they start and end, each with its path of local names from the root, read as the schema
    places them (S0296 fix round 3, V3-1): an `extLst` and all it holds are skipped, never read; the root must be the
    part's (a Strict one is refused with what to do); the region is read strictly (`_children`; a cell holds one value,
    a string's `t` stands alone, never beside runs); a second region, or a region's own names elsewhere (a row outside
    `sheetData`), refuse the file. A name in another namespace keeps its namespace in the path, so it matches none."""
    path: list[str] = []
    seen: list[set[str]] = []
    skip_at = 0  # the depth of the `extLst` whose content is skipped (0: none)
    regions = 0
    once_seen: set[tuple[str, ...]] = set()
    for event, element, open_ in _events(stream):
        depth = len(open_)
        if skip_at:
            if event == "end" and depth == skip_at:
                skip_at = 0
                path.pop()
                seen.pop()
            continue
        if event == "end":
            yield event, element, tuple(path)
            path.pop()
            seen.pop()
            continue
        namespace, name = _local(element.tag)
        label = name if namespace == _MAIN else f"{{{namespace}}}{name}"  # no namespace is not the main one (R4-3)
        if depth == 1:
            if namespace == _STRICT_MAIN:
                raise UnreadableFile(STRICT)
            if label != part.root:
                raise UnreadableFile(_DAMAGED)
        parent = path[-1] if path else ""
        if seen:
            _one_of_each(parent, label, seen[-1])
        path.append(label)
        seen.append(set())
        here = tuple(path)
        if here in part.once:
            if here in once_seen:
                raise UnreadableFile(_DAMAGED)  # a second where the schema has one: which is meant is unstated
            once_seen.add(here)
        if part.region is None:
            pass
        elif here == part.region:
            regions += 1
            if regions > 1:
                raise UnreadableFile(_DAMAGED)  # two regions: which one holds the rows is not stated
        elif here[: len(part.region)] == part.region:
            if namespace != _MAIN:
                raise UnreadableFile(_DAMAGED)
            if parent != "rPr" and label not in _children(parent):  # a run property holds nothing: no children
                raise UnreadableFile(_DAMAGED)
        elif label in part.elsewhere:
            raise UnreadableFile(_DAMAGED)  # a row, a cell or a second sheetData where no row stands
        if label == "extLst":
            skip_at = depth  # checked where it stands (above), then never read
            continue
        yield event, element, here


def _one_of_each(parent: str, name: str, seen: set[str]) -> None:
    """A cell holds one value (a `v` or an inline string, never both) and one formula; a string holds its text as one
    `t` or as runs, never both and never two `t` (ECMA-376 Part 1, CT_Cell and CT_Rst; S0296 fix round 3, V3-4)."""
    if parent == "c" and name in ("v", "is", "f"):
        kind = "f" if name == "f" else "value"
        if kind in seen:
            raise UnreadableFile(_DAMAGED)  # two values in one cell: which one is meant is not stated
        seen.add(kind)
    elif parent in ("si", "is") and name in ("t", "r"):
        if "t" in seen or (name == "t" and "r" in seen):
            raise UnreadableFile(_DAMAGED)
        seen.add(name)


def _row_number(given: str | None, last: int) -> int:
    if given is None:
        number = last + 1
    elif _DIGITS_ONLY.fullmatch(given):
        number = int(given)
    else:
        raise UnreadableFile(_DAMAGED)
    if number > MAX_ROWS:
        raise UnreadableFile(_NOT_VALID)
    if number <= last:
        raise UnreadableFile(_OUT_OF_ORDER)
    return number


def _column(reference: str | None, row: int, last: int) -> int:
    if reference is None:
        column = last + 1
    else:
        match = _CELL_REF.fullmatch(reference.upper())
        if match is None:
            raise UnreadableFile(_DAMAGED)
        if int(match[2]) != row:
            raise UnreadableFile(_OUT_OF_ORDER)
        column = 0
        for c in match[1]:
            column = column * 26 + ord(c) - 64
    if column > MAX_COLUMNS:
        raise UnreadableFile(_NOT_VALID)
    if column <= last:
        raise UnreadableFile(_OUT_OF_ORDER)
    return column


def _iso_datetime(text: str) -> datetime:
    """A `t="d"` cell's ISO 8601 date and time as the wall time it writes (a zone offset, when given, is not applied:
    the day written is the day read)."""
    try:
        when = datetime.fromisoformat(text.strip().removesuffix("Z").removesuffix("z"))
    except ValueError:
        raise UnreadableFile(_DAMAGED) from None
    return when.replace(tzinfo=None)
