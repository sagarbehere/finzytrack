"""A CSV file's rows, read as a stream from its bytes (A-import slice I1; B.2 "What each step costs": linear in the
rows, never the whole file in memory).

`csv_rows(chunks, encoding, separator)` decodes the bytes in the rule's encoding (strictly: a byte that is not text
in it makes the file unreadable, never a replacement character in an amount) and splits them into rows with
Python's `csv` module (double quotes; a quoted cell may hold the separator or a line break). A UTF-8 byte order mark
at the start is dropped. **Rows are counted as v0.3 counted them** (PapaParse with blank lines kept): every blank
line is a row, and so is the empty record after a file's last line break, so a v0.3 rule's `skip_lines_end` still
skips the same rows (A-import inventory V 3.10, 3.12; S0282's characterisation).

A file that cannot be read raises `UnreadableFile`, with a reason that quotes nothing of the file: bytes that are
not text in the encoding, or text the CSV reader refuses in strict mode: a quote still open at the end of the file
(it would swallow every row after it into one cell, S0282 V-01), text after a closing quote in the same cell
(`"ACME" INC`), or one cell beyond `csv.field_size_limit()`, 128 KiB (A-import B.3: a hostile file never exhausts the
sidecar). The message names the line of the file where the refused row starts (each record's start is tracked from
`csv.reader.line_num`, S0282 R3-07), where an unclosed quote opened, and the three causes together, since the module
does not say which one it met (stated limit; RT2-F7). A quote
closed later than it should be, so that one cell holds whole rows, is the reader's to list (`tabular`,
`cell_has_line_break`).
"""

from __future__ import annotations

import codecs
import csv
import io
from collections.abc import Buffer, Iterable, Iterator
from typing import override

from app.importing.core.buckets import UnreadableFile

__all__ = ["UnreadableFile", "csv_rows"]


def csv_rows(chunks: Iterable[bytes], encoding: str, separator: str) -> Iterator[list[str]]:
    """The rows of the CSV file whose bytes `chunks` yields, in order (module docstring)."""
    if codecs.lookup(encoding).name == "utf-8":
        encoding = "utf-8-sig"
    text = io.TextIOWrapper(io.BufferedReader(_Chunks(chunks)), encoding=encoding, errors="strict", newline="")
    ends = _LastLine(text)
    reader = csv.reader(ends, delimiter=separator, strict=True)
    ended = 0  # the physical line the last whole record ended on; the next record starts after it (R3-07)
    try:
        for record in reader:
            yield record
            ended = reader.line_num
    except UnicodeDecodeError:
        msg = "The file is not text in the rule's encoding."
        raise UnreadableFile(msg) from None
    except csv.Error:
        msg = (
            f"The file is not a CSV file this rule can read: the row that starts at line {ended + 1} of the file has a "
            "quote that is not closed, text after a closing quote, or a cell far too long."
        )
        raise UnreadableFile(msg) from None
    if ends.last.endswith(("\r", "\n")):
        yield []


class _LastLine:
    """The text's lines, as they are (line breaks kept), remembering the last one."""

    def __init__(self, text: Iterable[str]) -> None:
        self._text = text
        self.last = ""

    def __iter__(self) -> Iterator[str]:
        for line in self._text:
            self.last = line
            yield line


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
