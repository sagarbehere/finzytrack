"""A CSV file's rows, read as a stream from its bytes, the rule's first and last lines cut off first (A-import slice
I1; B.2 "What each step costs": linear in the rows, never the whole file in memory; S0290).

`csv_rows(chunks, rule, skip_start, skip_end)` (or `open_csv`, for `read_rows`) decodes the bytes in the rule's encoding
(strictly: a byte that is not text in it, anywhere in the file, makes the file unreadable, never a replacement character
in an amount) and splits the text into **physical lines**: a line ends at CRLF, LF or a lone CR, in any mix (Python's
universal newlines, where its CSV reader also ends records); no other character ends a line (U+2028, NEL, a form feed
are text). v0.3's PapaParse uses one line ending per file, guessed from its first MiB (LF when an LF comes before the
first CR, else CRLF or CR by which most CRs are part of; papaparse 5.5.3 `guessLineEndings`), so in a file that mixes
endings it counts other rows (S0290 verifier F5); a file with one kind of ending is counted alike (no seed rule mixes
them). A byte order mark (U+FEFF) at the start of the text is not part of the first line, whatever the encoding
(`utf-16-le` and `utf-16-be` keep it as text, S0290 RT11-F3); a file that is only a mark has no line. **The empty line
after the file's last line break is a line**, as v0.3 counted its empty record (PapaParse with blank lines kept;
A-import inventory V 3.10, 3.12; S0282's characterisation), so a v0.3 rule's `skip_lines_end` cuts the same lines: the
shipped Axis rules' 20 footer rows end on it. An empty file has no line.

**The skip counts cut lines, not CSV rows** (owner, 2026-12-11: "Count physical lines (Recommended)"; `rows`): the
first `skip_start` lines are `HEADER` rows and the last `skip_end` `FOOTER` rows (the header first when the file is
shorter than both), each with its text and its cells read alone; only the lines between are read with Python's `csv`
module as the body's rows (double quotes; a quoted cell may hold the separator or a line break). So a quote opened in
the header ends with its line and never swallows a transaction. Cost: a header or footer whose quoted cell spans
lines (a multi-line address) needs its count raised by one per extra line versus v0.3, which counted CSV rows.

**The header's quote state** (owner, 2026-12-11: "Boundary check (Recommended)"): each header row says whether the
header lines, read as CSV from the first (quote state only: a quote opens a cell only at its start, `""` inside a
quoted cell is a quote, and any other quote closes it, as `csv` reads quotes without its strict mode), are still
inside a quoted cell after it (`quote_open`). When the last one is, a count that cuts only the first lines of a row
whose quoted cell spans lines has left the rest of that row to the body; the reader lists the row after the header.

**A cut line is read alone, leniently**: as one row by `csv` without its strict mode, so a stray quote gives cells as
a spreadsheet would (`Account,"Savings,,` is two cells, `01/03/2026,"TV 55" screen,-1.00` three) for the reader's
data-row shape check; a cut line with a cell beyond the cell limit has no cells (`cells` None) and keeps its text.
**A cut line's text is kept up to 128 Ki characters** (131,072, the CSV cell limit's number, A-import B.3: a huge
cell never exhausts the sidecar), then marked ` [cut short]`. A cut line never makes the file unreadable except by its
bytes.

**The body is read strictly**, alone: it raises `UnreadableFile`, with a reason that quotes nothing of the file, for
a quote still open where the body ends (at the file's end or at the footer's first line: it would swallow every row
after it into one cell, S0282 V-01), text after a closing quote in the same cell (`"ACME" INC`), or one cell beyond
`csv.field_size_limit()`, 128 KiB (A-import B.3: a hostile file never exhausts the sidecar). The message names the
file's line where the refused row starts, counted from the file's first line (each record's start is tracked from
`csv.reader.line_num`, S0282 R3-07), and the three causes together, since the module does not say which one it met
(stated limit; RT2-F7). A quote closed later than it should be, so that one body cell holds whole rows, is the
reader's to list (`tabular`, `cell_has_line_break`).
"""

from __future__ import annotations

import csv
import io
from collections import deque
from collections.abc import Buffer, Callable, Iterable, Iterator
from typing import Final, override

from app.importing.core.buckets import UnreadableFile
from app.importing.core.rows import OpenRows, Part, SourceRow
from app.importing.rules.model import TabularRule

__all__ = ["UnreadableFile", "csv_rows", "open_csv"]

_TEXT_LIMIT: Final = 128 * 1024  # characters of a cut line's text kept: the CSV cell limit's number (A-import B.3)
_CUT_SHORT: Final = " [cut short]"


def csv_rows(chunks: Iterable[bytes], rule: TabularRule, skip_start: int = 0, skip_end: int = 0) -> Iterator[SourceRow]:
    """The rows of the CSV file whose bytes `chunks` yields, in order, by the rule's encoding and separator, its lines
    cut by the counts (module doc). It takes the rule itself, so no CSV is read with a separator that is the rule's
    decimal mark (S0296 fix round 3, V3-3): such a rule is refused before a row is read (`_check`)."""
    _check(rule)
    return _decoded(chunks, rule.encoding, rule.separator, skip_start, skip_end)


def open_csv(chunks: Callable[[], Iterable[bytes]], rule: TabularRule) -> OpenRows:
    """The rows of the CSV file whose bytes `chunks()` gives afresh on each call, for `read_rows`, by the rule's
    encoding, separator and skip counts; the rule is checked at once (`_check`)."""
    _check(rule)
    return lambda skip_start, skip_end: csv_rows(chunks(), rule, skip_start, skip_end)


def _check(rule: TabularRule) -> None:
    """A rule whose separator is its decimal mark (a `,` decimal mark and no separator stated, which a spreadsheet
    rule may be) is refused: unquoted amounts would split in two and read short (S0296 V4, R2-7, V3-3)."""
    if rule.separator == rule.decimal_mark:
        msg = (
            "The rule's separator is its decimal mark (','), so a CSV file's amounts would split in two. Give the rule "
            "the CSV file's separator (such as ';')."
        )
        raise UnreadableFile(msg)


def _decoded(
    chunks: Iterable[bytes], encoding: str, separator: str, skip_start: int, skip_end: int
) -> Iterator[SourceRow]:
    text = io.TextIOWrapper(io.BufferedReader(_Chunks(chunks)), encoding=encoding, errors="strict", newline="")
    try:
        yield from _rows(_lines(text), separator, skip_start, skip_end)
    except UnicodeDecodeError:
        msg = "The file is not text in the rule's encoding."
        raise UnreadableFile(msg) from None


def _rows(lines: Iterator[str], separator: str, skip_start: int, skip_end: int) -> Iterator[SourceRow]:
    header = 0
    quoted = False
    while header < skip_start:
        line = next(lines, None)
        if line is None:
            return  # the file ended inside the header
        header += 1
        quoted = _quote_open(quoted, line, separator)
        yield _cut(Part.HEADER, line, separator, quoted)
    held: deque[str] = deque()

    def body() -> Iterator[str]:
        for line in lines:
            held.append(line)
            if len(held) > skip_end:
                yield held.popleft()  # the empty last line too: `csv` reads it as the empty record v0.3 counted

    reader = csv.reader(body(), delimiter=separator, strict=True)
    ended = 0  # the body's line the last whole record ended on; the next record starts after it (R3-07)
    try:
        for record in reader:
            yield SourceRow(Part.BODY, record)
            ended = reader.line_num
    except csv.Error:
        msg = (
            f"The file is not a CSV file this rule can read: the row that starts at line {header + ended + 1} of the "
            "file has a quote that is not closed, text after a closing quote, or a cell far too long."
        )
        raise UnreadableFile(msg) from None
    for line in held:
        yield _cut(Part.FOOTER, line, separator, quote_open=False)


def _lines(text: Iterable[str]) -> Iterator[str]:
    """The text's physical lines, each with its line break, the first without a byte order mark, then the empty last
    line (`""`, which no other line is: each holds a line break or, the last, a character) when the text ends with a
    line break."""
    last = ""
    for n, read in enumerate(text):
        line = read.removeprefix("\ufeff") if n == 0 else read
        if not line:
            return  # the file is a byte order mark alone (no other line is empty)
        last = line
        yield line
    if last.endswith(("\r", "\n")):
        yield ""


def _quote_open(quoted: bool, line: str, separator: str) -> bool:
    """Whether a quoted cell is open after `line`, read as CSV from a state that is `quoted` (module docstring): a
    quote opens a cell at the line's start or right after a separator, `""` inside it is a quote, any other quote
    closes it; a quote anywhere else is text."""
    at = 0
    if not quoted and line.startswith('"'):
        quoted, at = True, 1
    while True:
        if quoted:
            close = line.find('"', at)
            if close < 0:
                return True
            if line.startswith('"', close + 1):
                at = close + 2  # an escaped quote
                continue
            quoted, at = False, close + 1
        else:
            opening = line.find(separator + '"', at)
            if opening < 0:
                return False
            quoted, at = True, opening + len(separator) + 1


def _cut(part: Part, line: str, separator: str, quote_open: bool) -> SourceRow:
    """A header or footer line: its text without its line break, kept up to the limit, and its cells read alone,
    leniently (the empty last line has none)."""
    text = line.removesuffix("\n").removesuffix("\r")
    kept = text if len(text) <= _TEXT_LIMIT else text[:_TEXT_LIMIT] + _CUT_SHORT
    try:
        cells = next(csv.reader([text], delimiter=separator), list[str]())
    except csv.Error:  # a cell beyond the limit
        return SourceRow(part, None, kept, quote_open)
    return SourceRow(part, cells, kept, quote_open)


class _Chunks(io.RawIOBase):
    """The byte chunks as a raw stream, read in order, each byte once."""

    def __init__(self, chunks: Iterable[bytes]) -> None:
        super().__init__()
        self._chunks = iter(chunks)
        self._chunk = memoryview(b"")

    @override
    def readable(self) -> bool:
        return True

    @override
    def readinto(self, buffer: Buffer, /) -> int:
        view = memoryview(buffer).cast("B")
        while not self._chunk:
            chunk = next(self._chunks, None)
            if chunk is None:
                return 0
            self._chunk = memoryview(chunk)
        n = min(len(view), len(self._chunk))
        view[:n] = self._chunk[:n]
        self._chunk = self._chunk[n:]
        return n
