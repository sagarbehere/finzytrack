"""A CSV file's rows, read as a stream from its bytes, the rule's first and last lines cut off first (A-import slice
I1; B.2 "What each step costs": linear in the rows, never the whole file in memory; S0290).

`csv_rows(chunks, encoding, separator, skip_start, skip_end)` decodes the bytes in the rule's encoding (strictly: a
byte that is not text in it, anywhere in the file, makes the file unreadable, never a replacement character in an
amount) and splits the text into **physical lines**: a line ends at CRLF, LF or a lone CR, in any mix (Python's
universal newlines, as its CSV reader and v0.3's PapaParse end records); no other character ends a line (U+2028,
NEL, a form feed are text). A byte order mark is not part of the first line (UTF-8's is dropped; UTF-16's and
UTF-32's by their codecs). **The empty line after the file's last line break is a line**, as v0.3 counted its empty
record (PapaParse with blank lines kept; A-import inventory V 3.10, 3.12; S0282's characterisation), so a v0.3 rule's
`skip_lines_end` cuts the same lines: the shipped Axis rules' 20 footer rows end on it. An empty file has no line.

**The skip counts cut lines, not CSV rows** (owner, 2026-12-11: "Count physical lines (Recommended)"; `rows`): the
first `skip_start` lines are `HEADER` rows and the last `skip_end` `FOOTER` rows (the header first when the file is
shorter than both), each with its text and its cells read alone; only the lines between are read with Python's `csv`
module as the body's rows (double quotes; a quoted cell may hold the separator or a line break). So a quote opened in
the header ends with its line and never swallows a transaction. Cost: a header or footer whose quoted cell spans
lines (a multi-line address) needs its count raised by one per extra line versus v0.3, which counted CSV rows.

**A cut line is read alone, leniently**: as one row by `csv` without its strict mode, so a stray quote gives cells as
a spreadsheet would (`Account,"Savings,,` is two cells, `01/03/2026,"TV 55" screen,-1.00` three) for the reader's
data-row shape check; a cut line with a cell beyond the cell limit has no cells (`cells` None) and keeps its text. A
cut line never makes the file unreadable except by its bytes.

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

import codecs
import csv
import io
from collections import deque
from collections.abc import Buffer, Iterable, Iterator
from typing import override

from app.importing.core.buckets import UnreadableFile
from app.importing.core.rows import Part, SourceRow

__all__ = ["UnreadableFile", "csv_rows"]


def csv_rows(
    chunks: Iterable[bytes], encoding: str, separator: str, skip_start: int = 0, skip_end: int = 0
) -> Iterator[SourceRow]:
    """The rows of the CSV file whose bytes `chunks` yields, in order, its lines cut by the counts (module doc)."""
    if codecs.lookup(encoding).name == "utf-8":
        encoding = "utf-8-sig"
    text = io.TextIOWrapper(io.BufferedReader(_Chunks(chunks)), encoding=encoding, errors="strict", newline="")
    try:
        yield from _rows(_lines(text), separator, skip_start, skip_end)
    except UnicodeDecodeError:
        msg = "The file is not text in the rule's encoding."
        raise UnreadableFile(msg) from None


def _rows(lines: Iterator[str], separator: str, skip_start: int, skip_end: int) -> Iterator[SourceRow]:
    header = 0
    while header < skip_start:
        line = next(lines, None)
        if line is None:
            return  # the file ended inside the header
        header += 1
        yield _cut(Part.HEADER, line, separator)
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
        yield _cut(Part.FOOTER, line, separator)


def _lines(text: Iterable[str]) -> Iterator[str]:
    """The text's physical lines, each with its line break, then the empty last line (`""`, which no other line is:
    each holds a line break or, the last, a character) when the text ends with a line break."""
    last = ""
    for line in text:
        last = line
        yield line
    if last.endswith(("\r", "\n")):
        yield ""


def _cut(part: Part, line: str, separator: str) -> SourceRow:
    """A header or footer line: its text without its line break, and its cells read alone, leniently (the empty last
    line has none)."""
    text = line.removesuffix("\n").removesuffix("\r")
    try:
        cells = next(csv.reader([text], delimiter=separator), list[str]())
    except csv.Error:  # a cell beyond the limit
        return SourceRow(part, None, text)
    return SourceRow(part, cells, text)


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
