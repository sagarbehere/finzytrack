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
file), which streams the file in O(1) memory.

**The rows** (`read_rows`): the CSV reader (`csv_rows.open_csv`, the file read afresh from its start on each pass) or
the spreadsheet reader (`open_spreadsheet`) through the tabular reader (`tabular.read_rows`); the outcomes listed, with
the caller's stop check every `STOP_EVERY` rows. `header_lines` gives a rule's header lines for its `match.header`
(None when the rule cannot read them: its encoding or sheet wrong); `first_line` gives the file's first line for the
window when no rule fits (`RULE_NONE_FITS`, T15): a CSV file's first line read as UTF-8 (a byte that is not is shown
as the replacement character), a spreadsheet's first sheet's first row written as one CSV row; at most
`FIRST_LINE_LIMIT` characters, then ` [cut short]`.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import BinaryIO, Final

from app.importing.adapters.compound_file import SIGNATURE
from app.importing.adapters.ofx import check_head
from app.importing.adapters.spreadsheet import NOT_A_SPREADSHEET, open_spreadsheet
from app.importing.core.buckets import CUT_SHORT, RowOutcome, UnreadableFile
from app.importing.core.csv_rows import open_csv
from app.importing.core.rows import OpenRows, Part
from app.importing.core.tabular import ColumnsNotConfirmed, read_rows, row_text
from app.importing.reading import SourceKind
from app.importing.rules.model import RuleInvalid, TabularRule, read_rule

__all__ = [
    "EXTENSIONS",
    "FIRST_LINE_LIMIT",
    "OFX_EXTENSIONS",
    "STOP_EVERY",
    "WORKBOOK_AS_CSV",
    "FileKind",
    "Stopped",
    "file_kind",
    "first_line",
    "head_check",
    "header_lines",
    "outcomes",
]

type FileKind = SourceKind
"""A statement file's type (`app.importing.reading.SourceKind`, the source's `kind`)."""

OFX_EXTENSIONS: Final = frozenset({".ofx", ".qfx"})
_SHEETS: Final = frozenset({".xls", ".xlsx"})
EXTENSIONS: Final = frozenset({".ofx", ".qfx", ".csv", ".xls", ".xlsx"})
"""The files `import.parse_file` reads (its readers' types; shared-layer §4.3: the port's extension list)."""
WORKBOOK_AS_CSV: Final = (
    "The file is a spreadsheet saved under a .csv name. Give it its .xlsx or .xls name, or download the bank's CSV."
)
FIRST_LINE_LIMIT: Final = 1024
STOP_EVERY: Final = 1024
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


def header_lines(file: BinaryIO, kind: FileKind, rule: TabularRule) -> list[str] | None:
    """`rule`'s header lines of the file, as the window shows them (module docstring), or None."""
    try:
        lines: list[str] = []
        for source in _open(file, kind, rule)(rule.skip_start, 0):
            if source.part is not Part.HEADER:
                break
            lines.append(row_text(source, rule).text)
    except (UnreadableFile, ValueError):  # the rule cannot read this file's header: it does not fit
        return None
    return lines


def outcomes(
    file: BinaryIO, kind: FileKind, rule: TabularRule, stopped: Callable[[], bool]
) -> list[RowOutcome] | ColumnsNotConfirmed:
    """Every row's outcome by `rule`, or the proposal when the rule states no column count; raises `UnreadableFile`
    for a file the reader refuses and `Stopped` when `stopped()` says so."""
    read = read_rows(_open(file, kind, rule), rule)
    if isinstance(read, ColumnsNotConfirmed):
        return read
    out: list[RowOutcome] = []
    for n, outcome in enumerate(read, 1):
        if n % STOP_EVERY == 0 and stopped():
            raise Stopped
        out.append(outcome)
    return out


def _probe() -> TabularRule | None:
    """The rule a spreadsheet's first row is read with for `first_line`: its first sheet, nothing skipped."""
    read = read_rule({"name": "first line", "columns": {"date": 1, "amount": 2}})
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
    return line if len(line) <= FIRST_LINE_LIMIT else line[:FIRST_LINE_LIMIT] + CUT_SHORT
