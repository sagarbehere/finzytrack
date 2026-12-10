"""A CSV file's rows from its bytes, counted as v0.3 counted them (`app.importing.core.csv_rows`; A-import slice I1;
inventory V 3.10, 3.12; B.2 "What each step costs"; B.3: a hostile file never exhausts the sidecar).

v0.3's counts are characterised: PapaParse 5.5.3 (`skipEmptyLines: false`, as `useCsvParser.ts` calls it) gives
three records for `a,b LF c,d LF` (the last empty), two without the last LF, five for `a,b LF LF c,d LF LF`, three
for `a CRLF b CRLF` and for `a CR b CR`, none for an empty text and two for a lone LF (S0282's probe under node,
legacy HEAD 0b2f855d).
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from app.importing.core.csv_rows import UnreadableFile, csv_rows

pytestmark = pytest.mark.cap("CAP-IMP-CSV")


def rows(data: bytes, encoding: str = "utf-8", separator: str = ",", chunk: int = 0) -> list[list[str]]:
    chunks = [data[i : i + chunk] for i in range(0, len(data), chunk)] if chunk else [data]
    return list(csv_rows(chunks, encoding, separator))


@pytest.mark.parametrize(
    ("text", "count"),
    [
        (b"a,b\nc,d\n", 3),
        (b"a,b\nc,d", 2),
        (b"a,b\n\nc,d\n\n", 5),
        (b"a\r\nb\r\n", 3),
        (b"a\rb\r", 3),
        (b"", 0),
        (b"\n", 2),
    ],
)
def test_rows_are_counted_as_v03_counted_them(text: bytes, count: int) -> None:
    assert len(rows(text)) == count


def test_the_record_after_the_last_line_break_is_empty() -> None:
    assert rows(b"a,b\nc,d\n") == [["a", "b"], ["c", "d"], []]


@pytest.mark.parametrize("chunk", [1, 2, 3, 5, 64])
def test_line_ends_split_across_chunks_give_the_same_rows(chunk: int) -> None:
    data = b'a,"x\r\ny",b\r\nc,d\re,f\n\r\ng,"h,i"\r\n'
    assert rows(data, chunk=chunk) == rows(data) == [["a", "x\r\ny", "b"], ["c", "d"], ["e", "f"], [], ["g", "h,i"], []]


def test_a_quoted_cell_holds_the_separator_a_quote_and_a_line_break() -> None:
    assert rows(b'"1,5";"say ""hi""";"two\nlines"\n', separator=";") == [["1,5", 'say "hi"', "two\nlines"], []]


def test_the_rules_separator_splits_the_cells() -> None:
    assert rows(b"a;b,c\tz\n", separator=";")[0] == ["a", "b,c\tz"]
    assert rows(b"a;b,c\tz\n", separator="\t")[0] == ["a;b,c", "z"]


def test_a_utf8_byte_order_mark_is_dropped() -> None:
    assert rows("\ufeffDate,Amount\n".encode())[0] == ["Date", "Amount"]
    assert rows("\ufeffDate,Amount\n".encode(), encoding="UTF8")[0] == ["Date", "Amount"]


def test_the_rules_encoding_decodes_the_bytes() -> None:
    assert rows("Café,€5\n".encode("cp1252"), encoding="cp1252")[0] == ["Café", "€5"]
    assert rows("Café\n".encode("latin-1"), encoding="latin-1")[0] == ["Café"]


@pytest.mark.parametrize(
    ("data", "encoding"),
    [
        ("Café\n".encode("latin-1"), "utf-8"),
        (b"ok\n\xff\xfe\n", "utf-8"),
        (b"\x80", "ascii"),
    ],
)
def test_bytes_that_are_not_text_in_the_encoding_make_the_file_unreadable(data: bytes, encoding: str) -> None:
    """Strict: never a replacement character in an amount or a payee."""
    with pytest.raises(UnreadableFile, match="encoding"):
        rows(data, encoding=encoding)


def test_a_cell_beyond_the_csv_limit_makes_the_file_unreadable() -> None:
    """B.3: a quote never closed swallows the rest of the file into one cell; the reader stops at the limit."""
    with pytest.raises(UnreadableFile, match="far too long"):
        rows(b'2026-03-02,"' + b"x" * 200_000 + b"\n2026-03-03,1.00\n")


def test_the_reason_quotes_nothing_of_the_file() -> None:
    with pytest.raises(UnreadableFile) as caught:
        rows("SECRETWORD Café\n".encode("latin-1"))
    assert "SECRETWORD" not in caught.value.message


def test_rows_stream_from_the_chunks() -> None:
    """B.2: the file is never read whole; the first row comes before the last chunk is read."""
    read: list[int] = []

    def chunks() -> Iterator[bytes]:
        for n in range(100_000):
            read.append(n)
            yield b"2026-03-02,1.00\n" * 100

    stream = csv_rows(chunks(), "utf-8", ",")
    assert next(stream) == ["2026-03-02", "1.00"]
    assert len(read) < 10


@pytest.mark.parametrize(
    "data",
    [
        b'01/03/2026,-10.00,"ACME\n02/03/2026,-20.00,SHOP\n03/03/2026,-30.00,CAFE\n',
        b'01/03/2026,-10.00,"ACME',
        b'01/03/2026,"-10.00"x,ACME\n',
    ],
)
def test_a_quote_that_is_never_closed_or_is_followed_by_text_makes_the_file_unreadable(data: bytes) -> None:
    """S0282 V-01, RT-F1 (INV-14): an open quote at the end of the file would swallow every row after it into one
    cell; strict mode refuses the file instead of hiding the rows."""
    with pytest.raises(UnreadableFile, match="quote"):
        rows(data)


def test_an_unclosed_quote_is_named_by_the_line_where_its_row_starts() -> None:
    """S0282 R3-07: the refusal names the line where the row with the open quote starts, not the file's end."""
    with pytest.raises(UnreadableFile, match="starts at line 2 of the file"):
        rows(b'01/03/2026,-1.00,A\n02/03/2026,-2.00,"B\n03/03/2026,-3.00,C\n04/03/2026,-4.00,D\n')
