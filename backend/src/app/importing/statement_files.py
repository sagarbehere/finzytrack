"""A statement file's type and its rows by a rule (A-import B.2 `import.parse_file`, "Spreadsheets", "The old binary
XLS"; S1509, BL-1500): what `import.parse_file` reads, besides OFX, from the file the read-by-path port opened.

**The type** comes from the name's extension (the port's list, `EXTENSIONS`) and, for a spreadsheet, from its bytes:
`.ofx` and `.qfx` are OFX; `.csv` is CSV; `.xls` and `.xlsx` are a spreadsheet, read as XLSX when the bytes are a zip
archive and as the old binary XLS when they are an OLE2 file, whichever of the two names it has (B.2: "the file's
bytes say what it is, never its name").

**The head check** (`head_check`; the port runs it before its hash pass, as the OFX reader's `check_head`, S1500
security red team RS-1): a file not of its type is refused from its first bytes, whatever its size: an `.xls` or
`.xlsx` whose bytes are neither a zip archive nor an OLE2 file (`NOT_A_SPREADSHEET`: a web page or a text file saved
under a spreadsheet's name), and a `.csv` whose bytes are one of them (`WORKBOOK_AS_CSV`). A CSV file's text is checked
by its rule's reader as it reads (strict decoding: the first byte that is not text in the rule's encoding refuses the
file).

**The rows** (`outcomes`): the CSV reader (`csv_rows.open_csv`, the file read afresh from its start on each pass) or
the spreadsheet reader (`open_spreadsheet`) through the tabular reader (`tabular.read_rows`); each outcome taken as it
is read (`reading.SourceRows`: the lines, the balance rows and the bucket entries, runs of one kind as one entry;
S1509 RT-2), with the caller's stop check at every row the source gives (T7; S1537), in the survey of the file that
comes first too, and while a proposal is made. What is not asked: the one pass before a spreadsheet's first row (its
shared strings and its extent; the old XLS book). **What it holds** (measured, S1509 fix round 1):
the CSV reader holds one line (at most `csv_rows.LINE_LIMIT` characters) and the rule's footer lines; the XLSX reader
one row and the workbook's shared strings and formats; the old XLS reader the file and xlrd's book; then the lines
(their drafts follow) and one entry per run of rows that are not lines.

**The choice's cost** (`Headers`; S1509 RT-3): a rule's `match.header` is looked for in the file's first header lines,
read once per CSV encoding, or per sheet and separator, the rules name (a sheet's rows through one pass over the sheet
for its extent), shared by every rule that reads the same: at most `HEADER_LINES` lines of `HEADER_WIDTH` characters
each, as the window shows them: a CSV line as the file has it, a sheet's row cell by cell written as one CSV row with
the rule's separator; never the row after them (fix round 2, F-1: the probe reads that row strictly, a footer the rule
reads leniently would hide the header); None when they cannot be read in that encoding or from that sheet. The
caller's stop check runs before each rule's.

`first_line` gives the file's first line for the window when no rule fits (`RULE_NONE_FITS`, T15): a CSV file's
first line read as UTF-8 (a byte that is not is shown as the replacement character), a spreadsheet's first sheet's
first row written as one CSV row; at most `FIRST_LINE_LIMIT` characters, then ` [cut short]`.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Iterator
from typing import BinaryIO, Final

from app.importing.adapters.compound_file import SIGNATURE
from app.importing.adapters.ofx import check_head
from app.importing.adapters.spreadsheet import NOT_A_SPREADSHEET, open_spreadsheet
from app.importing.core.buckets import UnreadableFile
from app.importing.core.csv_rows import open_csv
from app.importing.core.rows import OpenRows, Part, SourceRow
from app.importing.core.tabular import ColumnsNotConfirmed, read_rows, row_text
from app.importing.reading import RAW_LINE_LIMIT, FileKind, SourceRows, cut_short
from app.importing.rules.model import RuleInvalid, TabularRule, read_rule

__all__ = [
    "EXTENSIONS",
    "FIRST_LINE_LIMIT",
    "HEADER_LINES",
    "HEADER_WIDTH",
    "OFX_EXTENSIONS",
    "RULE_EXTENSIONS",
    "WORKBOOK_AS_CSV",
    "FileKind",
    "Headers",
    "Stopped",
    "file_kind",
    "first_line",
    "head_check",
    "outcomes",
]

OFX_EXTENSIONS: Final = frozenset({".ofx", ".qfx"})
_SHEETS: Final = frozenset({".xls", ".xlsx"})
EXTENSIONS: Final = frozenset({".ofx", ".qfx", ".csv", ".xls", ".xlsx"})
"""The files `import.parse_file` reads (its readers' types; shared-layer §4.3: the port's extension list)."""
RULE_EXTENSIONS: Final = EXTENSIONS - OFX_EXTENSIONS
"""Those of them that a parsing rule reads."""
WORKBOOK_AS_CSV: Final = (
    "The file is a spreadsheet saved under a .csv name. Give it its .xlsx or .xls name, or download the bank's CSV."
)
FIRST_LINE_LIMIT: Final = RAW_LINE_LIMIT
HEADER_LINES: Final = 64
"""The most header lines a rule's `match.header` is looked for in (S1509 RT-3)."""
HEADER_WIDTH: Final = 1024
"""The characters of each header line `match.header` reads (S1509 RT-3)."""
_ZIP: Final = b"PK\x03\x04"
_CHUNK: Final = 1 << 20
_HEAD: Final = 8


class Stopped(Exception):
    """The caller's stop check said stop while the rows were read: nothing was read into an import."""


def _suffix(name: str) -> str:
    dot = name.rfind(".")
    return name[dot:].lower() if dot >= 0 else ""


def head_check(name: str) -> Callable[[BinaryIO], None]:
    """The head check for a file of this name's type (module docstring)."""
    suffix = _suffix(name)
    if suffix in OFX_EXTENSIONS:
        return check_head
    if suffix in _SHEETS:
        return _sheet_head
    return _csv_head


def _head(file: BinaryIO) -> bytes:
    file.seek(0)
    head = file.read(_HEAD)
    file.seek(0)
    return head


def _sheet_head(file: BinaryIO) -> None:
    head = _head(file)
    if not (head.startswith(_ZIP) or head == SIGNATURE):
        raise UnreadableFile(NOT_A_SPREADSHEET)


def _csv_head(file: BinaryIO) -> None:
    head = _head(file)
    if head.startswith(_ZIP) or head == SIGNATURE:
        raise UnreadableFile(WORKBOOK_AS_CSV)


def file_kind(name: str, file: BinaryIO) -> FileKind:
    """The file's type (module docstring); the head check has passed."""
    suffix = _suffix(name)
    if suffix in OFX_EXTENSIONS:
        return "ofx"
    if suffix == ".csv":
        return "csv"
    return "xlsx" if _head(file).startswith(_ZIP) else "xls"


def _chunks(file: BinaryIO) -> Iterator[bytes]:
    file.seek(0)
    while piece := file.read(_CHUNK):
        yield piece


def _open(file: BinaryIO, kind: FileKind, rule: TabularRule) -> OpenRows:
    if kind == "csv":
        return open_csv(lambda: _chunks(file), rule)
    return open_spreadsheet(file, rule)


class Headers:
    """The header lines a rule's `match.header` is looked for in (module docstring, "The choice's cost"): read once per
    CSV encoding, or per sheet and separator, the rules name, shared by every rule that reads the same, at most
    `HEADER_LINES` lines of at most `HEADER_WIDTH` characters each; the caller's stop check before each rule
    (`Stopped`)."""

    def __init__(self, file: BinaryIO, kind: FileKind, stopped: Callable[[], bool]) -> None:
        self._file = file
        self._kind: FileKind = kind
        self._stopped = stopped
        self._read: dict[tuple[str | int, str], list[str] | None] = {}

    def __call__(self, rule: TabularRule) -> list[str] | None:
        """`rule`'s header lines (its first `skip_lines_start`, at most `HEADER_LINES`), or None when they cannot be
        read in its encoding or from its sheet."""
        if self._stopped():
            raise Stopped
        key = (rule.encoding, "") if self._kind == "csv" else (rule.sheet, rule.separator)
        if key not in self._read:
            self._read[key] = self._lines(key)
        lines = self._read[key]
        return None if lines is None else lines[: min(rule.skip_start, HEADER_LINES)]

    def _lines(self, key: tuple[str | int, str]) -> list[str] | None:
        where, separator = key
        csv = self._kind == "csv"
        probe = _probe(encoding=str(where)) if csv else _probe(sheet=where, separator=separator)
        if probe is None:
            return None
        try:
            rows = _open(self._file, self._kind, probe)(HEADER_LINES, 0)
            # the first lines only: never the row after them, which the probe would read strictly (fix round 2, F-1)
            return [
                row_text(source, probe).text[:HEADER_WIDTH]
                for source in itertools.islice(rows, HEADER_LINES)
                if source.part is Part.HEADER
            ]
        except (UnreadableFile, ValueError):  # not text in this encoding, no such sheet: no rule reading it fits
            return None


def outcomes(
    file: BinaryIO, kind: FileKind, rule: TabularRule, stopped: Callable[[], bool], *, raw_lines: bool = False
) -> SourceRows | ColumnsNotConfirmed:
    """Every row's outcome by `rule`, taken as they are read (`SourceRows`: no list of every outcome; `raw_lines` as
    there), or the proposal when the rule states no column count; raises `UnreadableFile` for a file the reader refuses
    and `Stopped` at the first row read after `stopped()` says so."""
    read = read_rows(_until(stopped, _open(file, kind, rule)), rule)
    if isinstance(read, ColumnsNotConfirmed):
        return read
    taken = SourceRows(raw_lines=raw_lines)
    for outcome in read:
        taken.add(outcome)
    return taken


def _until(stopped: Callable[[], bool], open_rows: OpenRows) -> OpenRows:
    """The same rows, each given only while `stopped()` says no (`Stopped`)."""

    def rows(skip_start: int, skip_end: int) -> Iterator[SourceRow]:
        for row in open_rows(skip_start, skip_end):
            if stopped():
                raise Stopped
            yield row

    return rows


def _probe(*, encoding: str = "utf-8", sheet: str | int = 0, separator: str = ",") -> TabularRule | None:
    """A rule that reads a file's lines as they are, for its header lines and first line: the given encoding, or sheet
    and separator (a sheet's row is written with the rule's own separator, as the window shows it), nothing else of a
    bank's."""
    spec: dict[str, object] = {"name": "probe", "encoding": encoding, "columns": {"date": 1, "amount": 2}}
    spec["sheet_name" if isinstance(sheet, str) else "sheet_index"] = sheet
    if separator != ",":
        spec["separator"] = separator
    read = read_rule(spec)
    return None if isinstance(read, RuleInvalid) else read.rule


def first_line(file: BinaryIO, kind: FileKind) -> str | None:
    """The file's first line for the window (module docstring), or None when there is none to show."""
    if kind == "csv":
        file.seek(0)
        head = file.read(4 * FIRST_LINE_LIMIT + 4)
        text = head.decode("utf-8", errors="replace").removeprefix("\ufeff")
        line = text.splitlines()[0] if text.splitlines() else ""
    else:
        probe = _probe()
        if probe is None:  # pragma: no cover (a fixed, valid rule)
            return None
        try:
            first = next(iter(_open(file, kind, probe)(1, 0)), None)
        except (UnreadableFile, ValueError):
            return None
        line = "" if first is None else row_text(first, probe).text
    if not line.strip():
        return None
    return cut_short(line)
