"""One stream of an OLE2 compound file (MS-CFB), read strictly and bounded (A-import slice I2, B.3's security row, T9;
BL-0512; CAP-IMP-XLS; S0332).

The old binary XLS of Excel 97-2003 is a compound file: a small file system of 512-byte sectors, whose sector table
(the FAT), master table (the DIFAT), directory and short-stream table each chain sectors by number. The workbook's
records live in its `Workbook` stream (`Book` in Excel 5/95's). `root_stream(data, names)` finds the first of `names`
among the root storage's own entries and gives its bytes, so the spreadsheet reader (`old_xls`) hands xlrd the bare
record stream and xlrd's own compound-file reader never runs on a file's bytes: it walks the directory's tree
recursively with no visited mark, so a directory whose entries name one sibling twice costs time and memory that
double with each entry (S0332 brief, Decisions).

**Every chain is bounded by the file**: each sector is read at most once in all (one mark per sector, shared by the
master table, the sector table, the directory, the short-stream table, the short-stream container and the stream; a
second visit refuses the file), every sector number lies inside the file, the directory's tree is walked without
recursion and each entry visited once, and a stream reads only the sectors its stated size needs. So reading costs
time and memory linear in the file's size, and nothing is allocated for a size the file states before the sectors
that hold it are found. A short stream (under 4,096 bytes) is read from the short-stream container through the
short-stream table, each short sector read at most once.

Refused as damaged (`UnreadableFile(DAMAGED)`): a file shorter than its header, a header whose signature, byte order,
sector sizes or short-stream cutoff are not version 3's (512-byte sectors, 64-byte short sectors, 4,096-byte cutoff;
version 4's 4,096-byte sectors are not read: Excel 97-2003 writes version 3); a sector number outside the file or met
twice; a chain ending before its stream's stated size; a directory entry whose name is not UTF-16 or whose length is
not an even number of bytes up to 64; a root entry that is not a root; two of the root's entries with one name (names
compare as MS-CFB compares them: in capitals); a wanted name that is a storage, not a stream. A file with none of the
wanted names gives None (the caller says what it is not).
"""

from __future__ import annotations

import struct
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from app.importing.core.buckets import UnreadableFile
from app.importing.core.sheet_rows import DAMAGED

__all__ = ["SIGNATURE", "root_stream"]

SIGNATURE: Final = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_HEADER: Final = 512
_SECTOR: Final = 512
_SHORT_SECTOR: Final = 64
_CUTOFF: Final = 4096
_ENTRY: Final = 128
_END: Final = 0xFFFFFFFE
_FREE: Final = 0xFFFFFFFF
_NO_ENTRY: Final = 0xFFFFFFFF
_STORAGE: Final = 1
_STREAM: Final = 2
_ROOT: Final = 5
_IDS_PER_SECTOR: Final = _SECTOR // 4


@dataclass(frozen=True, slots=True)
class _Entry:
    name: str
    kind: int
    left: int
    right: int
    child: int
    start: int
    size: int


def root_stream(data: bytes, names: Sequence[str]) -> bytes | None:
    """The bytes of the first of `names` that is one of the root storage's own entries, or None when none is (module
    docstring); raises `UnreadableFile` for a file that is not a sound version-3 compound file."""
    reader = _Reader(data)
    entries = reader.directory()
    found: dict[str, _Entry] = {}
    for entry in reader.root_entries(entries):
        key = entry.name.upper()
        if key in found:
            raise UnreadableFile(DAMAGED)  # one name twice: which stream is meant is not stated
        found[key] = entry
    for name in names:
        entry = found.get(name.upper())
        if entry is None:
            continue
        if entry.kind != _STREAM:
            raise UnreadableFile(DAMAGED)
        if entry.size < _CUTOFF:
            return reader.short_stream(entries[0], entry.start, entry.size)
        return reader.stream(entry.start, entry.size)
    return None


class _Reader:
    """A version-3 compound file's tables, read once each (module docstring)."""

    def __init__(self, data: bytes) -> None:
        if len(data) < _HEADER or data[:8] != SIGNATURE:
            raise UnreadableFile(DAMAGED)
        byte_order, sector_shift, short_shift = struct.unpack_from("<HHH", data, 28)
        cutoff, self._first_short_table, _, first_master, _ = struct.unpack_from("<IIIII", data, 56)
        if (byte_order, sector_shift, short_shift, cutoff) != (0xFFFE, 9, 6, _CUTOFF):
            raise UnreadableFile(DAMAGED)
        self._data = data
        self._count = (len(data) - _HEADER + _SECTOR - 1) // _SECTOR
        self._seen = bytearray(self._count)
        self._first_directory = struct.unpack_from("<I", data, 48)[0]
        table_sectors = [s for s in struct.unpack_from("<109I", data, 76) if s not in (_FREE, _END)]
        sector = first_master
        while sector not in (_END, _FREE):
            ids = self._ids(self._take(sector))
            table_sectors.extend(s for s in ids[:-1] if s not in (_FREE, _END))
            sector = ids[-1]
        table: list[int] = []
        for sector in table_sectors:
            table.extend(self._ids(self._take(sector)))
        self._table = table

    def _take(self, sector: int) -> bytes:
        """A whole sector, marked read; a number outside the file, or one read before, refuses the file."""
        if sector >= self._count or self._seen[sector]:
            raise UnreadableFile(DAMAGED)
        self._seen[sector] = 1
        start = _HEADER + sector * _SECTOR
        piece = self._data[start : start + _SECTOR]
        if len(piece) != _SECTOR:
            raise UnreadableFile(DAMAGED)  # a table sector cut short by the file's end
        return piece

    @staticmethod
    def _ids(sector: bytes) -> tuple[int, ...]:
        return struct.unpack(f"<{_IDS_PER_SECTOR}I", sector)

    def _chain(self, first: int, needed: int | None) -> bytes:
        """The sectors chained from `first`, each read once: `needed` of them (a stream's stated size), or all until
        the chain's end."""
        pieces: list[bytes] = []
        sector = first
        while needed is None or len(pieces) < needed:
            if sector == _END and needed is None:
                break
            if sector >= len(self._table) or sector >= self._count or self._seen[sector]:
                raise UnreadableFile(DAMAGED)  # past the file, past the table, met twice, or the chain ended early
            self._seen[sector] = 1
            start = _HEADER + sector * _SECTOR
            pieces.append(self._data[start : start + _SECTOR])
            sector = self._table[sector]
        return b"".join(pieces)

    def stream(self, first: int, size: int) -> bytes:
        held = self._chain(first, (size + _SECTOR - 1) // _SECTOR)
        if len(held) < size:
            raise UnreadableFile(DAMAGED)  # the last sector cut short by the file's end
        return held[:size]

    def directory(self) -> list[_Entry]:
        raw = self._chain(self._first_directory, None)
        entries = [_entry(raw[i : i + _ENTRY]) for i in range(0, len(raw) - _ENTRY + 1, _ENTRY)]
        if not entries or entries[0].kind != _ROOT:
            raise UnreadableFile(DAMAGED)
        return entries

    @staticmethod
    def root_entries(entries: list[_Entry]) -> list[_Entry]:
        """The root storage's own entries: its child's tree of siblings, walked without recursion, each entry once."""
        out: list[_Entry] = []
        visited: set[int] = {0}
        stack = [entries[0].child]
        while stack:
            number = stack.pop()
            if number == _NO_ENTRY:
                continue
            if number >= len(entries) or number in visited:
                raise UnreadableFile(DAMAGED)
            visited.add(number)
            entry = entries[number]
            if entry.kind not in (_STORAGE, _STREAM):
                raise UnreadableFile(DAMAGED)
            out.append(entry)
            stack.extend((entry.left, entry.right))
        return out

    def short_stream(self, root: _Entry, first: int, size: int) -> bytes:
        """A stream under the cutoff: its short sectors in the root's container, chained by the short-stream table."""
        container = self._chain(root.start, (root.size + _SECTOR - 1) // _SECTOR)[: root.size]
        table_bytes = self._chain(self._first_short_table, None)
        table = struct.unpack(f"<{len(table_bytes) // 4}I", table_bytes[: len(table_bytes) // 4 * 4])
        count = len(container) // _SHORT_SECTOR
        seen = bytearray(count)
        pieces: list[bytes] = []
        sector = first
        for _ in range((size + _SHORT_SECTOR - 1) // _SHORT_SECTOR):
            if sector >= len(table) or sector >= count or seen[sector]:
                raise UnreadableFile(DAMAGED)
            seen[sector] = 1
            start = sector * _SHORT_SECTOR
            pieces.append(container[start : start + _SHORT_SECTOR])
            sector = table[sector]
        held = b"".join(pieces)
        if len(held) < size:
            raise UnreadableFile(DAMAGED)  # the container ends inside the stream
        return held[:size]


def _entry(raw: bytes) -> _Entry:
    """A directory entry (MS-CFB 2.6.1); the size's high 32 bits are not read (version 3)."""
    length = struct.unpack_from("<H", raw, 64)[0]
    kind = raw[66]
    left, right, child = struct.unpack_from("<III", raw, 68)
    start, size = struct.unpack_from("<II", raw, 116)
    if kind == 0:
        return _Entry("", 0, _NO_ENTRY, _NO_ENTRY, _NO_ENTRY, 0, 0)  # an unused entry
    if length % 2 or not 2 <= length <= 64:
        raise UnreadableFile(DAMAGED)
    try:
        name = raw[: length - 2].decode("utf-16-le")
    except UnicodeDecodeError:
        raise UnreadableFile(DAMAGED) from None
    return _Entry(name, kind, left, right, child, start, size)
