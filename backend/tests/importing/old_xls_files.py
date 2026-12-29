"""Old binary XLS files for the old-XLS reader's tests (S0332, BL-0512; INV-23: every value is made up).

`xls(*sheets)` writes the workbook with xlwt 1.3.0 (a test dependency only), as `sheets.xlsx` writes it with openpyxl,
so a test reads one sheet saved both ways. The rest takes such a file apart and builds it again, so a test can give
the reader a shape no writer makes: `workbook_stream` takes the record stream out of the compound file with xlrd's own
compound-file reader (trusted here, on files the tests built: the product never runs it), `records` and `biff` split
and join a stream's records, `layout` lays a workbook's global part and its sheets out again with each `BOUNDSHEET`
pointing at its sheet, `sst` writes a table of shared strings split over CONTINUE records as Excel splits one (and
`shared_strings`, `with_sst` read and replace a workbook's), `name` a defined name, and `compound` writes a version-3
compound file (512-byte sectors; a stream under 4,096 bytes in the short-stream container) holding the given streams,
with hooks to break its directory and sector table.
"""

from __future__ import annotations

import io
import struct
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Final

import xlrd.book
import xlrd.compdoc
import xlwt

from tests.importing.sheets import Fmt, Sheet

BOF: Final = 0x0809
EOF: Final = 0x000A
BOUNDSHEET: Final = 0x0085
DIMENSIONS: Final = 0x0200
NUMBER: Final = 0x0203
FORMULA: Final = 0x0006
UNCALCED: Final = 0x005E
XF: Final = 0x00E0
FILEPASS: Final = 0x002F
SST: Final = 0x00FC
CONTINUE: Final = 0x003C
NAME: Final = 0x0018
DATEMODE: Final = 0x0022
FORMAT: Final = 0x041E
LABELSST: Final = 0x00FD
STRING: Final = 0x0207
SHRFMLA: Final = 0x04BC
MAX_RECORD: Final = 8_224  # MS-XLS 2.1.4: a record's data
END: Final = 0xFFFFFFFE
FREE: Final = 0xFFFFFFFF
FAT_SECTOR: Final = 0xFFFFFFFD

type Record = tuple[int, bytes]


def xls(*sheets: Sheet) -> bytes:
    """An old binary XLS (BIFF8) workbook holding `sheets` in order."""
    book = xlwt.Workbook()
    styles: dict[str, xlwt.XFStyle] = {}

    def style(fmt: str) -> xlwt.XFStyle:
        if fmt not in styles:
            styles[fmt] = xlwt.easyxf(num_format_str=fmt)
        return styles[fmt]

    for sheet in sheets:
        ws = book.add_sheet(sheet.name)
        for r, row in enumerate(sheet.rows, sheet.offset[0]):
            for c, cell in enumerate(row, sheet.offset[1]):
                value, fmt = (cell.value, cell.number_format) if isinstance(cell, Fmt) else (cell, None)
                if value is None:
                    continue
                if fmt is None and isinstance(value, datetime):
                    fmt = "yyyy-mm-dd hh:mm:ss"
                elif fmt is None and isinstance(value, date):
                    fmt = "yyyy-mm-dd"
                if fmt is None:
                    ws.write(r, c, value)
                else:
                    ws.write(r, c, value, style(fmt))
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


class _Discard:
    def write(self, text: str) -> int:
        return len(text)


def workbook_stream(data: bytes) -> bytes:
    """The `Workbook` stream of a compound file the tests built."""
    doc = xlrd.compdoc.CompDoc(data, logfile=_Discard())
    mem, base, length = doc.locate_named_stream("Workbook")
    assert mem is not None
    return bytes(mem[base : base + length])


def records(stream: bytes) -> list[Record]:
    """A stream's records, in order (the zero padding after the last one dropped)."""
    out: list[Record] = []
    position = 0
    while position + 4 <= len(stream) and stream[position:].strip(b"\x00"):
        kind, length = struct.unpack_from("<HH", stream, position)
        out.append((kind, stream[position + 4 : position + 4 + length]))
        position += 4 + length
    return out


def biff(parts: list[Record]) -> bytes:
    return b"".join(struct.pack("<HH", kind, len(data)) + data for kind, data in parts)


@dataclass
class Book:
    """A workbook's records: its global part and each sheet's part, each from its BOF to its EOF."""

    globals_: list[Record]
    sheets: list[list[Record]] = field(default_factory=lambda: [])


def split(stream: bytes) -> Book:
    parts: list[list[Record]] = []
    current: list[Record] = []
    depth = 0
    for kind, data in records(stream):
        current.append((kind, data))
        depth += kind == BOF
        depth -= kind == EOF
        if depth == 0:
            parts.append(current)
            current = []
    return Book(parts[0], parts[1:])


def layout(book: Book) -> bytes:
    """The stream of `book`, each `BOUNDSHEET` (in order) pointing at the sheet part of its place, so a test may add,
    drop or change records freely; a `BOUNDSHEET` beyond the sheet parts keeps its own offset."""
    head = biff(book.globals_)
    offsets: list[int] = []
    position = len(head)
    for part in book.sheets:
        offsets.append(position)
        position += len(biff(part))
    fixed: list[Record] = []
    k = 0
    for kind, data in book.globals_:
        if kind == BOUNDSHEET and k < len(offsets):
            data = struct.pack("<I", offsets[k]) + data[4:]
            k += 1
        fixed.append((kind, data))
    return biff(fixed) + b"".join(biff(part) for part in book.sheets)


def rebuilt(data: bytes, change: Callable[[Book], None]) -> bytes:
    """An xlwt workbook with its records changed by `change`, in a new compound file."""
    book = split(workbook_stream(data))
    change(book)
    return compound([("Workbook", layout(book))])


def boundsheet(offset: int, kind: int, name: str) -> Record:
    """A BIFF8 `BOUNDSHEET`: offset, visible, the sheet's kind (0 worksheet, 2 chart), its name a byte a character."""
    encoded = name.encode("latin-1")
    return BOUNDSHEET, struct.pack("<IBBBB", offset, 0, kind, len(encoded), 0) + encoded


def chart_part() -> list[Record]:
    """A chart sheet's part: a BOF of a chart (0x0020) and its EOF."""
    return [(BOF, struct.pack("<HHHHII", 0x0600, 0x0020, 0, 0, 0, 0)), (EOF, b"")]


def number(row: int, column: int, xf: int, value: float) -> Record:
    return NUMBER, struct.pack("<HHHd", row, column, xf, value)


def number_bits(row: int, column: int, xf: int, bits: int) -> Record:
    return NUMBER, struct.pack("<HHHQ", row, column, xf, bits)


def formula(row: int, column: int, xf: int, value: float) -> Record:
    """A FORMULA cell whose saved result is `value`, its formula `=1` (a one-token integer)."""
    tokens = b"\x1e\x01\x00"  # ptgInt 1
    return FORMULA, struct.pack("<HHHdHI", row, column, xf, value, 0, 0) + struct.pack("<H", len(tokens)) + tokens


def name(text: str, tokens: bytes) -> Record:
    """A BIFF8 defined name (`NAME`) called `text` (a byte a character), its formula the parsed `tokens`."""
    encoded = text.encode("latin-1")
    head = struct.pack("<HBBHHH4B", 0, 0, len(encoded), len(tokens), 0, 0, 0, 0, 0, 0)
    return NAME, head + b"\x00" + encoded + tokens


def label_sst(row: int, column: int, xf: int, index: int) -> Record:
    """A text cell holding shared string `index` (`LABELSST`)."""
    return LABELSST, struct.pack("<HHHI", row, column, xf, index)


@dataclass(frozen=True)
class Shared:
    """One shared string: its text, how many rich-text runs it states and its phonetic block's bytes."""

    text: str
    runs: int = 0
    phonetic: bytes = b""


def sst(strings: list[Shared], limit: int = MAX_RECORD, count: int | None = None) -> list[Record]:
    """The shared strings as an SST record and its CONTINUE records, none holding more than `limit` bytes, split as
    Excel splits them and as xlrd reads them back: a string's header never split, its characters continued after an
    option byte, its runs only between runs, its phonetic block anywhere. `count` states another number of strings.
    `limit` is at least 17, so the first string's header fits the SST record itself, as xlrd needs (it moves to the
    next record only after a string)."""
    assert limit >= 17
    parts = [bytearray(struct.pack("<ii", len(strings), len(strings) if count is None else count))]

    def room() -> int:
        return limit - len(parts[-1])

    for one in strings:
        wide = any(ord(c) > 0xFF for c in one.text)
        options = (0x01 if wide else 0) | (0x08 if one.runs else 0) | (0x04 if one.phonetic else 0)
        header = struct.pack("<HB", len(one.text), options)
        header += struct.pack("<H", one.runs) if one.runs else b""
        header += struct.pack("<i", len(one.phonetic)) if one.phonetic else b""
        if room() < len(header):
            parts.append(bytearray())
        parts[-1] += header
        text, size = one.text, 2 if wide else 1
        while True:
            n = min(len(text), room() // size)
            parts[-1] += text[:n].encode("utf-16-le" if wide else "latin-1")
            text = text[n:]
            if not text:
                break
            parts.append(bytearray([0x01 if wide else 0]))
        for k in range(one.runs):
            if room() < 4:
                parts.append(bytearray())
            parts[-1] += struct.pack("<HH", k, 0)
        phonetic = one.phonetic
        while phonetic:
            if not room():
                parts.append(bytearray())
            n = min(len(phonetic), room())
            parts[-1] += phonetic[:n]
            phonetic = phonetic[n:]
    return [(SST, bytes(parts[0])), *((CONTINUE, bytes(part)) for part in parts[1:])]


def shared_strings(book: Book) -> list[str]:
    """The shared strings of a workbook the tests built, as xlrd reads them (trusted here, as `workbook_stream`)."""
    datas: list[bytes] = []
    for kind, data in book.globals_:
        if kind == SST or (datas and kind == CONTINUE):
            datas.append(data)
        elif datas:
            break
    if not datas:
        return []
    strings, _ = xlrd.book.unpack_SST_table(datas, struct.unpack_from("<i", datas[0], 4)[0])
    return strings


def with_sst(book: Book, records: list[Record]) -> None:
    """The global part's shared strings (its SST and their CONTINUE records) replaced by `records`."""
    kept: list[Record] = []
    dropping = False
    for kind, data in book.globals_:
        dropping = kind == SST or (dropping and kind == CONTINUE)
        if not dropping:
            kept.append((kind, data))
    kept[-1:-1] = records
    book.globals_[:] = kept


def dimensions(first_row: int, past_row: int, first_column: int, past_column: int) -> Record:
    return DIMENSIONS, struct.pack("<IIHHH", first_row, past_row, first_column, past_column, 0)


# --- compound files ---------------------------------------------------------------------------------------------------


@dataclass
class Breaks:
    """Ways to break a compound file the writer builds: directory links (`entry -> (left, right, child)`), extra
    directory entries, sector-table entries to overwrite, header fields to overwrite (offset -> bytes)."""

    links: dict[int, tuple[int, int, int]] = field(default_factory=lambda: {})
    extra: list[tuple[str, int]] = field(default_factory=lambda: [])  # (name, kind) entries, no data
    table: dict[int, int] = field(default_factory=lambda: {})
    header: dict[int, bytes] = field(default_factory=lambda: {})
    sizes: dict[int, int] = field(default_factory=lambda: {})  # entry -> a stated size to write instead
    kinds: dict[int, int] = field(default_factory=lambda: {})  # entry -> a kind instead (1 a storage; 0 is the root)
    name_lengths: dict[int, int] = field(default_factory=lambda: {})  # entry -> a name length to write instead
    appended: list[bytes] = field(default_factory=lambda: [])  # sectors after the last, in no chain


def _entry(
    name: str, kind: int, left: int, right: int, child: int, start: int, size: int, length: int | None = None
) -> bytes:
    encoded = (name + "\x00").encode("utf-16-le") if name else b""
    raw = encoded.ljust(64, b"\x00") + struct.pack("<HBB", len(encoded) if length is None else length, kind, 1)
    raw += struct.pack("<III", left, right, child) + bytes(16) + bytes(4) + bytes(16)
    raw += struct.pack("<II", start, size) + bytes(4)
    assert len(raw) == 128
    return raw


def compound(streams: list[tuple[str, bytes]], breaks: Breaks | None = None) -> bytes:
    """A version-3 compound file holding `streams` as the root's entries (a chain of right siblings), each stream of
    4,096 bytes or more in sectors of its own, each smaller one in the short-stream container."""
    br = breaks or Breaks()
    sectors: list[bytes] = []
    table: list[int] = []

    def place(data: bytes) -> int:
        if not data:
            return END
        first = len(sectors)
        chunks = [data[i : i + 512].ljust(512, b"\x00") for i in range(0, len(data), 512)]
        for i, chunk in enumerate(chunks):
            sectors.append(chunk)
            table.append(first + i + 1 if i + 1 < len(chunks) else END)
        return first

    short_data = b""
    short_table: list[int] = []
    starts: list[tuple[int, int]] = []
    for _, data in streams:
        if len(data) >= 4096:
            starts.append((place(data), len(data)))
            continue
        first = len(short_data) // 64
        pieces = [data[i : i + 64].ljust(64, b"\x00") for i in range(0, len(data), 64)]
        for i, piece in enumerate(pieces):
            short_data += piece
            short_table.append(first + i + 1 if i + 1 < len(pieces) else END)
        starts.append((first if pieces else END, len(data)))
    root_start = place(short_data)
    short_bytes = b"".join(struct.pack("<I", s) for s in short_table)
    short_first = place(short_bytes)
    entries: list[bytes] = []
    names = [(name, 2) for name, _ in streams] + br.extra
    count = len(names)
    for i, (name, kind) in enumerate(names, 1):
        start, size = starts[i - 1] if i - 1 < len(starts) else (END, 0)
        left, right, child = br.links.get(i, (FREE, i + 1 if i < count else FREE, FREE))
        entries.append(
            _entry(
                name, br.kinds.get(i, kind), left, right, child, start, br.sizes.get(i, size), br.name_lengths.get(i)
            )
        )
    root_links = br.links.get(0, (FREE, FREE, 1 if count else FREE))
    root = _entry("Root Entry", br.kinds.get(0, 5), *root_links, root_start, len(short_data))
    directory_first = place(b"".join([root, *entries]))
    fat_count = 1
    while (len(sectors) + fat_count) > fat_count * 128:
        fat_count += 1
    fat_first = len(sectors)
    table.extend([FAT_SECTOR] * fat_count)
    table.extend([FREE] * (fat_count * 128 - len(table)))
    for k, v in br.table.items():
        table[k] = v
    fat = b"".join(struct.pack("<I", s) for s in table)
    for i in range(fat_count):
        sectors.append(fat[i * 512 : (i + 1) * 512])
    difat = [fat_first + i for i in range(fat_count)] + [FREE] * (109 - fat_count)
    header = bytearray(512)
    header[0:8] = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    struct.pack_into("<HHHHH", header, 24, 0x3E, 3, 0xFFFE, 9, 6)
    struct.pack_into(
        "<IIIIIIII",
        header,
        44,
        fat_count,
        directory_first,
        0,
        4096,
        short_first if short_table else END,
        (len(short_bytes) + 511) // 512,
        END,
        0,
    )
    struct.pack_into("<109I", header, 76, *difat)
    for offset, raw in br.header.items():
        header[offset : offset + len(raw)] = raw
    return bytes(header) + b"".join(sectors) + b"".join(raw.ljust(512, b"\x00") for raw in br.appended)
