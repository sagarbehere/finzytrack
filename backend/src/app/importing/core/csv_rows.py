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
cell never exhausts the sidecar), then marked ` [cut short]`. **No line is held past that** (`LINE_LIMIT`; S1509
security red team RT-2: a 32 MB line was held whole, four bytes a character after one emoji): the text is read a block
at a time and split at its line breaks here; a longer line keeps its first 131,072 characters and lets the rest go: a
cut line then has no cells, a body line refuses the file, naming its line (the XLSX reader's own row bound). A cut
line never makes the file unreadable except by its bytes.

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
import re
from collections import deque
from collections.abc import Buffer, Callable, Iterable, Iterator
from dataclasses import dataclass
from typing import Final, override

from app.importing.core.buckets import CUT_SHORT, RAW_LIMIT, UnreadableFile
from app.importing.core.rows import OpenRows, Part, SourceRow
from app.importing.rules.model import TabularRule

__all__ = ["LINE_LIMIT", "UnreadableFile", "csv_rows", "open_csv"]

LINE_LIMIT: Final = RAW_LIMIT
"""The longest physical line read whole (S1509 RT-2): a body line longer refuses the file; a cut line keeps its first
`RAW_LIMIT` characters and has no cells."""
_READ: Final = 1 << 13
_BREAK: Final = re.compile(r"\r\n|\r|\n")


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
        wanted = _Wanted()
        yield from _rows(_lines(text, separator, wanted), separator, skip_start, skip_end, wanted)
    except UnicodeDecodeError:
        msg = "The file is not text in the rule's encoding."
        raise UnreadableFile(msg) from None


def _rows(
    lines: Iterator[_Line], separator: str, skip_start: int, skip_end: int, wanted: _Wanted
) -> Iterator[SourceRow]:
    header = 0
    quoted = False
    while header < skip_start:
        wanted.quoted = quoted  # a header line past the limit has its quotes followed from this state
        line = next(lines, None)
        if line is None:
            return  # the file ended inside the header
        header += 1
        quoted = bool(line.quote_open) if isinstance(line, _Long) else _quote_open(quoted, line, separator)
        yield _cut(Part.HEADER, line, separator, quoted)
    wanted.quoted = None  # body and footer lines: their quote state is never read (fix round 3, P-1)
    held: deque[_Line] = deque()

    def body() -> Iterator[str]:
        passed = 0  # the body's lines given to `csv` so far
        for line in lines:
            held.append(line)
            if len(held) > skip_end:
                given = held.popleft()  # the empty last line too: `csv` reads it as the empty record v0.3 counted
                passed += 1
                if isinstance(given, _Long):
                    msg = (
                        f"The file's line {header + passed} holds more than {LINE_LIMIT:,} characters, which no "
                        "statement row does."
                    )
                    raise UnreadableFile(msg)
                yield given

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


@dataclass(frozen=True, slots=True)
class _Long:
    """A physical line longer than `LINE_LIMIT` characters: its first `RAW_LIMIT`, no line break (S1509 RT-2), and
    for a header line, whether a quoted cell is open at its end, read over the whole line as it streamed by from the
    state the header reached before it (S1509 fix round 2, verifier F-2: the header's boundary check); None for any
    other line (fix round 3, P-1)."""

    head: str
    quote_open: bool | None


type _Line = str | _Long


class _Wanted:
    """Whether a long line's quotes are followed, and from which state (`quoted`; None: not followed): `_rows` sets it
    before it takes each header line, so only a header line is scanned, from the state the header has reached (S1509
    fix round 3, verifier P-1: scanning every long line from both states cost about 100 s a gigabyte)."""

    __slots__ = ("quoted",)

    def __init__(self) -> None:
        self.quoted: bool | None = None


class _QuoteScan:
    """`_quote_open` over a line given in pieces (module docstring, "The header's quote state"): a quote opens a cell
    at the line's start or right after a separator, `""` inside a quoted cell is a quote, any other quote closes it."""

    __slots__ = ("_at_start", "_pending", "_quoted", "_separator")

    def __init__(self, separator: str, *, quoted: bool) -> None:
        self._separator = separator
        self._quoted = quoted
        self._pending = False  # inside a quoted cell, a quote that closes it unless a quote follows
        self._at_start = True

    def feed(self, text: str) -> None:
        at = 0
        while at < len(text):
            if self._quoted:
                if self._pending:
                    self._pending = False
                    if text[at] == '"':
                        at += 1  # an escaped quote
                        continue
                    self._quoted = self._at_start = False  # the quote before closed the cell
                    continue
                close = text.find('"', at)
                if close < 0:
                    return
                self._pending, at = True, close + 1
            elif self._at_start and text[at] == '"':
                self._quoted, self._at_start, at = True, False, at + 1
            else:  # the next quote that opens a cell: one right after a separator (one find, not one per separator)
                opening = text.find(self._separator + '"', at)
                if opening < 0:
                    self._at_start = text.endswith(self._separator)  # the next piece's first character starts a cell
                    return
                self._quoted, self._at_start, at = True, False, opening + len(self._separator) + 1

    def open(self) -> bool:
        """Whether a quoted cell is still open after the text fed (a pending quote closed it)."""
        return self._quoted and not self._pending


def _segments(text: io.TextIOWrapper) -> Iterator[tuple[str, bool]]:
    """The text in pieces of at most `_READ` characters, each with whether it ends a line (a CR that ends a read waits
    for the next, so a CRLF split by a read stays one break)."""
    carry = ""
    while chunk := text.read(_READ):
        chunk = carry + chunk
        carry = ""
        if chunk.endswith("\r"):
            chunk, carry = chunk[:-1], "\r"
        start = 0
        for found in _BREAK.finditer(chunk):
            yield chunk[start : found.end()], True
            start = found.end()
        if start < len(chunk):
            yield chunk[start:], False
    if carry:
        yield carry, True


def _lines(text: io.TextIOWrapper, separator: str, wanted: _Wanted) -> Iterator[_Line]:
    """The text's physical lines, each with its line break, the first without a byte order mark, then the empty last
    line (`""`, which no other line is: each holds a line break or, the last, a character) when the text ends with a
    line break; a file that is a byte order mark alone has no line. A line longer than `LINE_LIMIT` characters is a
    `_Long` holding its first `RAW_LIMIT` and, for a header line (`wanted`), its quote state at its end; the rest is
    read (a header line's quotes followed) and let go, so a line costs at most the limit (S1509 RT-2: a 32 MB line was
    held whole, four bytes a character after one emoji)."""
    pieces: list[str] = []
    size = 0
    long = False
    scan: _QuoteScan | None = None
    head = ""
    first = True
    broken = False
    for read, ends in _segments(text):
        piece = read.removeprefix("\ufeff") if first else read
        first = False
        if not long:
            pieces.append(piece)
            size += len(piece)
            if size > LINE_LIMIT + 2:  # past the limit whatever its break (at most two characters)
                joined = "".join(pieces)
                head, scan, long = joined[:RAW_LIMIT], _scan(separator, wanted, joined), True
                pieces.clear()
        elif scan is not None:
            scan.feed(piece)
        if not ends:
            continue
        if long:
            yield _Long(head, None if scan is None else scan.open())
        else:
            yield _whole("".join(pieces), separator, wanted)
        pieces.clear()
        size = 0
        long, scan = False, None
        broken = True
    if long:
        yield _Long(head, None if scan is None else scan.open())
    elif line := "".join(pieces):
        yield _whole(line, separator, wanted)
    elif broken:
        yield ""


def _scan(separator: str, wanted: _Wanted, text: str) -> _QuoteScan | None:
    """A scan of a header line's quotes from the state the header reached, fed `text`; None for any other line."""
    if wanted.quoted is None:
        return None
    scan = _QuoteScan(separator, quoted=wanted.quoted)
    scan.feed(text)
    return scan


def _whole(line: str, separator: str, wanted: _Wanted) -> _Line:
    """A line read whole: itself, or a `_Long` when it passes the limit by a character or two."""
    if len(line.removesuffix("\n").removesuffix("\r")) <= LINE_LIMIT:
        return line
    scan = _scan(separator, wanted, line)
    return _Long(line[:RAW_LIMIT], None if scan is None else scan.open())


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


def _cut(part: Part, line: _Line, separator: str, quote_open: bool) -> SourceRow:
    """A header or footer line: its text without its line break, kept up to the limit, and its cells read alone,
    leniently (the empty last line has none); a line past `LINE_LIMIT` has no cells, only its first characters."""
    if isinstance(line, _Long):
        return SourceRow(part, None, line.head + CUT_SHORT, quote_open)
    text = line.removesuffix("\n").removesuffix("\r")
    kept = text if len(text) <= RAW_LIMIT else text[:RAW_LIMIT] + CUT_SHORT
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
