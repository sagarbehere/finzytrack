"""A CSV file's rows from its bytes, the rule's first and last lines cut off before the CSV reader reads the rest
(`app.importing.core.csv_rows`; A-import slice I1; inventory V 3.10, 3.12; B.2 "What each step costs"; B.3: a hostile
file never exhausts the sidecar; S0290, owner, 2026-12-11: "Count physical lines (Recommended)").

v0.3's counts are characterised: PapaParse 5.5.3 (`skipEmptyLines: false`, as `useCsvParser.ts` calls it) gives
three records for `a,b LF c,d LF` (the last empty), two without the last LF, five for `a,b LF LF c,d LF LF`, three
for `a CRLF b CRLF` and for `a CR b CR`, none for an empty text and two for a lone LF (S0282's probe under node,
legacy HEAD 0b2f855d). A file's physical lines are counted the same way (the empty line after the last line break is
a line), so the counts agree wherever no quoted cell holds a line break.
"""

from __future__ import annotations

import csv
import io
import itertools
from collections.abc import Iterator

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from app.importing.core.csv_rows import UnreadableFile, csv_rows
from app.importing.core.rows import Part, SourceRow
from app.importing.rules.model import RuleRead, TabularRule, read_rule

pytestmark = pytest.mark.cap("CAP-IMP-CSV")

HEADER, BODY, FOOTER = Part.HEADER, Part.BODY, Part.FOOTER


def read(
    data: bytes, encoding: str = "utf-8", separator: str = ",", chunk: int = 0, skip_start: int = 0, skip_end: int = 0
) -> list[SourceRow]:
    chunks = [data[i : i + chunk] for i in range(0, len(data), chunk)] if chunk else [data]
    return list(csv_rows(chunks, rule_for(encoding, separator), skip_start, skip_end))


def rule_for(encoding: str = "utf-8", separator: str = ",") -> TabularRule:
    """A rule reading a file in `encoding` with `separator` (csv_rows takes the rule itself, S0296 fix round 3)."""
    read = read_rule({"name": "C", "columns": {"date": 1, "amount": 2}, "encoding": encoding, "separator": separator})
    assert isinstance(read, RuleRead), read
    return read.rule


def rows(data: bytes, encoding: str = "utf-8", separator: str = ",", chunk: int = 0) -> list[list[str]]:
    """The cells of every row of a file with nothing cut (every row a body row)."""
    out = read(data, encoding, separator, chunk)
    assert all(r.part is BODY and r.text is None and r.cells is not None for r in out), out
    return [list(r.cells or ()) for r in out]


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
    with pytest.raises(UnreadableFile, match=r"far too long|131,072 characters"):  # a line past the limit (S1509)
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

    stream = csv_rows(chunks(), rule_for(), 1, 3)
    assert next(stream) == SourceRow(HEADER, ["2026-03-02", "1.00"], "2026-03-02,1.00")
    assert next(stream) == SourceRow(BODY, ["2026-03-02", "1.00"])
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


# --- S0290: the skip counts cut physical lines (owner, 2026-12-11: "Count physical lines (Recommended)") ---------


def test_the_first_and_last_lines_are_cut_off_with_their_text_and_read_alone() -> None:
    """The first `skip_start` and last `skip_end` physical lines are header and footer rows, each with its text (the
    line break dropped) and its cells read alone; the lines between are the body's rows."""
    assert read(b"Title,,\nDate,Amount\n2026-03-02,-1.00\nEnd\n", skip_start=2, skip_end=2) == [
        SourceRow(HEADER, ["Title", "", ""], "Title,,"),
        SourceRow(HEADER, ["Date", "Amount"], "Date,Amount"),
        SourceRow(BODY, ["2026-03-02", "-1.00"]),
        SourceRow(FOOTER, ["End"], "End"),
        SourceRow(FOOTER, [], ""),  # the empty line after the last line break
    ]


@pytest.mark.parametrize(
    "data",
    [
        b'"Statement March,,,\nDate,Amount\n2026-03-02,-1.00\n2026-03-03,-2.00\n',  # never closed in the header
        b'Account,"Savings,,\nDate,"Amount\n2026-03-02,-1.00\n2026-03-03,-2.00\n',  # closed in the next header line
    ],
)
def test_a_quote_opened_in_the_header_ends_with_its_line(data: bytes) -> None:
    """The owner's reason for the change: a broken quote in the header can never swallow a transaction. A cut line
    is read alone, so its quote ends with it; the body reads as if the header were not there. Fails on the base
    (the quote swallowed the body, or the file was refused)."""
    out = read(data, skip_start=2)
    assert [r.part for r in out] == [HEADER, HEADER, BODY, BODY, BODY]
    assert [r.cells for r in out[2:]] == [["2026-03-02", "-1.00"], ["2026-03-03", "-2.00"], []]
    assert out[0].text is not None
    assert out[0].text.startswith(('"Statement', "Account"))


def test_a_quote_opened_in_the_body_and_closed_in_the_footer_makes_the_file_unreadable() -> None:
    """The body is read alone too: a quote it leaves open at the footer is a quote never closed, named by the line
    where its row starts, counted from the file's first line."""
    with pytest.raises(UnreadableFile, match="starts at line 3 of the file"):
        read(b'Title\n2026-03-02,-1.00\n2026-03-03,"-2.00\nTotal"\n', skip_start=1, skip_end=2)


def test_a_quoted_cell_with_a_line_break_in_the_header_counts_as_its_lines() -> None:
    """The cost the owner accepted: a header whose quoted cell spans two lines needs its count raised by one versus
    v0.3, which counted the CSV's rows."""
    data = b'"Address: FLAT 1\nSOME ROAD"\nDate,Amount\n2026-03-02,-1.00\n'
    out = read(data, skip_start=3)
    assert [(r.part, r.text) for r in out] == [
        (HEADER, '"Address: FLAT 1'),
        (HEADER, 'SOME ROAD"'),
        (HEADER, "Date,Amount"),
        (BODY, None),
        (BODY, None),
    ]
    assert [r.cells for r in out] == [
        ["Address: FLAT 1"],
        ['SOME ROAD"'],
        ["Date", "Amount"],
        ["2026-03-02", "-1.00"],
        [],
    ]


@pytest.mark.parametrize(
    "data",
    [b"A\r\nB\rC\nD,1\r\n", b"A\nB\nC\nD,1\n", b"A\rB\rC\rD,1\r", b"A\r\nB\r\nC\r\nD,1\r\n"],
)
@pytest.mark.parametrize("chunk", [0, 1, 2, 3])
def test_a_line_ends_at_crlf_lf_or_a_lone_cr_also_split_across_chunks(data: bytes, chunk: int) -> None:
    """A physical line ends at CRLF, LF or a lone CR, in any mix (Python's universal newlines, as its CSV reader and
    v0.3's PapaParse split records); CRLF is one line break even when a chunk ends between CR and LF."""
    out = read(data, chunk=chunk, skip_start=3, skip_end=1)
    assert out == [
        SourceRow(HEADER, ["A"], "A"),
        SourceRow(HEADER, ["B"], "B"),
        SourceRow(HEADER, ["C"], "C"),
        SourceRow(BODY, ["D", "1"]),
        SourceRow(FOOTER, [], ""),
    ]


@pytest.mark.parametrize("mark", ["\u2028", "\u2029", "\x85", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e"])
def test_other_unicode_line_separators_are_not_line_breaks(mark: str) -> None:
    """Only CR and LF end a line: the other characters Unicode calls line boundaries are text in a cell, as the CSV
    reader reads them (`str.splitlines` would cut there)."""
    out = read(f"Title{mark}more\n2026-03-02,-1.00\n".encode(), skip_start=1)
    assert out[0] == SourceRow(HEADER, [f"Title{mark}more"], f"Title{mark}more")
    assert out[1] == SourceRow(BODY, ["2026-03-02", "-1.00"])


def test_the_byte_order_mark_is_not_part_of_the_first_line() -> None:
    assert read("\ufeffStatement\n2026-03-02,-1.00\n".encode(), skip_start=1)[0] == SourceRow(
        HEADER, ["Statement"], "Statement"
    )
    utf16 = read("Statement\n2026-03-02,-1.00\n".encode("utf-16"), encoding="utf-16", skip_start=1)
    assert utf16[0] == SourceRow(HEADER, ["Statement"], "Statement")


@pytest.mark.parametrize(
    ("data", "texts"),
    [
        (b"a\nb\n", ["a", "b", ""]),  # the empty line after the last line break is a line
        (b"a\nb", ["a", "b"]),  # no line break at the end: two lines
        (b"a\n\nb\n", ["a", "", "b", ""]),  # a blank line is a line
        (b"\n", ["", ""]),  # a lone line break: two empty lines
        (b"", []),  # no text: no line
    ],
)
def test_lines_are_counted_as_v03_counted_rows(data: bytes, texts: list[str]) -> None:
    """The empty line after a file's last line break is a line, as v0.3 counted its empty record, so a v0.3 rule's
    `skip_lines_end` (the shipped Axis rules' 20 footer rows end on it) cuts the same lines."""
    out = read(data, skip_start=1, skip_end=5)
    assert [r.text for r in out] == texts
    assert [r.part for r in out] == [HEADER, *[FOOTER] * (len(texts) - 1)][: len(texts)]
    assert len(out) == len(rows(data))


def test_counts_larger_than_the_file_cut_every_line_once_the_header_first() -> None:
    out = read(b"a\nb\nc\n", skip_start=2, skip_end=3)
    assert [(r.part, r.text) for r in out] == [(HEADER, "a"), (HEADER, "b"), (FOOTER, "c"), (FOOTER, "")]


@pytest.mark.parametrize(
    ("line", "cells"),
    [
        ('01/03/2026,"TV 55" screen,-500.00,490.00', ["01/03/2026", "TV 55 screen", "-500.00", "490.00"]),
        ('Account,"Savings,,', ["Account", "Savings,,"]),
    ],
)
def test_a_cut_line_strict_csv_refuses_is_read_alone_leniently(line: str, cells: list[str]) -> None:
    """A cut line is never read as the body's rows are: a stray quote in it does not refuse the file; it is read alone
    as a spreadsheet would read it, for the reader's data-row shape check. In the body the same line refuses the
    file (strict CSV)."""
    row = read(f"{line}\n2026-03-02,-1.00\n".encode(), skip_start=1)[0]
    assert (row.part, row.cells, row.text) == (HEADER, cells, line)


def test_a_cut_line_with_a_cell_beyond_the_csv_limit_has_no_cells() -> None:
    """B.3: a cut line is read alone under the same cell limit; beyond it, it has its text and no cells (the reader
    sets it aside)."""
    line = "x" * 200_000
    out = read(f"{line}\n2026-03-02,-1.00\n".encode(), skip_start=1)
    assert out[0] == SourceRow(HEADER, None, line[: 128 * 1024] + " [cut short]")  # the text bounded too (F3)
    assert out[1] == SourceRow(BODY, ["2026-03-02", "-1.00"])


@pytest.mark.parametrize(
    ("header", "states"),
    [
        (['a,"b', "c", 'd",e', "f"], [True, True, False, False]),  # opened, carried, closed
        (['"a', 'b""c', 'd"'], [True, True, False]),  # an escaped quote does not close it
        (['a,b"c', '"x"y,z'], [False, False]),  # a quote inside an unquoted cell is text; text after a close
        (['"a"', '""'], [False, False]),  # closed on its own line; an empty quoted cell
        (['a,""", b'], [True]),  # an escaped quote right after the opening one
        (["x", 'a,"'], [False, True]),  # opened by the line's last character
    ],
)
@pytest.mark.parametrize("separator", [",", ";", "\t"])
def test_each_header_line_says_whether_the_header_read_as_csv_is_inside_a_quote_after_it(
    header: list[str], states: list[bool], separator: str
) -> None:
    """S0290 round 1 (owner, 2026-12-11: "Boundary check (Recommended)"): the cut header lines, read as CSV from the
    file's first line (quote state only, as Python's `csv` reads quotes without its strict mode), say after each line
    whether a quoted cell is still open (`quote_open`); a body or footer row never says it. Fails on a9c5c5fa (no
    such field)."""
    lines = [h.replace(",", separator) for h in header]
    data = "\n".join([*lines, "2026-03-02,-1.00".replace(",", separator), "End"]).encode()
    out = read(data, separator=separator, skip_start=len(lines), skip_end=1)
    assert [r.quote_open for r in out[: len(lines)]] == states
    assert not any(r.quote_open for r in out[len(lines) :])


def test_the_quote_state_agrees_with_pythons_csv_reader() -> None:
    """The header's quote state is the one Python's `csv` (lenient) has after the same lines: a sentinel record after
    them is read as its own row exactly when no quote is open. Every text of up to three lines over a small alphabet
    with a quote, the separator, a letter and line breaks (S0290 round 1). Fails on a9c5c5fa (no such field)."""
    alphabet = ['"', ",", "a"]
    seen = 0
    for n in range(1, 6):
        for chars in itertools.product([*alphabet, "\n"], repeat=n):
            text = "".join(chars)
            lines = io.StringIO(text, newline="").readlines()
            if not lines or text.endswith("\n"):
                continue
            sentinel = list(csv.reader(io.StringIO(text + "\nEND\u00a7\n", newline="")))
            expected = not (sentinel and sentinel[-1] == ["END\u00a7"])
            out = read((text + "\nbody").encode(), skip_start=len(lines))
            assert out[len(lines) - 1].quote_open is expected, (text, out)
            seen += 1
    assert seen > 500


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16", "utf-16-le", "utf-16-be", "utf-32", "utf-32-le", "utf-32-be"])
def test_a_leading_byte_order_mark_is_dropped_in_every_unicode_encoding(encoding: str) -> None:
    """S0290 RT11-F3: Python's `utf-16-le`, `utf-16-be` (and the UTF-32 ones) keep a byte order mark as U+FEFF; it is
    dropped from the first line whatever the encoding, so it is never part of a header line's text or a date's cell.
    Fails on a9c5c5fa for the -le and -be encodings."""
    data = "\ufeff2026-03-02,-1.00\n".encode(encoding)
    if encoding in ("utf-16", "utf-32"):
        data = "2026-03-02,-1.00\n".encode(encoding)  # the codec writes the mark itself
    assert read(data, encoding=encoding)[0] == SourceRow(BODY, ["2026-03-02", "-1.00"])
    assert read(data, encoding=encoding, skip_start=1)[0].text == "2026-03-02,-1.00"


def test_a_mark_inside_the_file_is_text() -> None:
    """S0290 round 1 mutant `bom-stripped-every-line`: only the text's first character can be a byte order mark; a
    U+FEFF that starts a later line (two exports pasted together) is a cell's text, as `csv` reads it, so its date
    does not read and the row is listed, never quietly changed. @regression-guard (kept on a9c5c5fa too)."""
    out = read("\ufeffTitle\n\ufeff2026-03-02,-1.00\n".encode(), skip_start=1)
    assert out[0].text == "Title"
    assert out[1] == SourceRow(BODY, ["\ufeff2026-03-02", "-1.00"])


def test_a_file_that_is_a_byte_order_mark_alone_has_no_line() -> None:
    """As before S0290 round 1 for UTF-8 (read as `utf-8-sig`): a file of only a byte order mark has no line, now in
    any Unicode encoding. Fails on a9c5c5fa for `utf-16-le` (one row); UTF-8 had none there too."""
    assert read("\ufeff".encode()) == []
    assert read("\ufeff".encode("utf-16-le"), encoding="utf-16-le") == []


def test_a_cut_lines_text_is_kept_up_to_the_cell_limit_and_marked_cut_short() -> None:
    """S0290 verifier F3 (A-import B.3: a huge cell never exhausts the sidecar): a cut line's text is kept up to
    128 Ki characters, the CSV cell limit's number, then marked `[cut short]`, whether it has cells or not; a line
    at the limit is kept whole. Fails on a9c5c5fa (kept whole)."""
    limit = 128 * 1024
    many = ",".join(["x"] * (limit // 2 + 10))  # small cells, past the limit in all
    out = read(f"{many}\n{'y' * 300_000}\n{'z' * limit}\n2026-03-02,-1.00\n".encode(), skip_start=3)
    assert out[0].text == many[:limit] + " [cut short]"
    assert out[0].cells is None  # S1509 RT-2: a line past the limit is never held whole, so it is not read as cells
    assert out[1] == SourceRow(HEADER, None, "y" * limit + " [cut short]")
    assert out[2].text == "z" * limit
    assert out[3] == SourceRow(BODY, ["2026-03-02", "-1.00"])


def test_bytes_not_in_the_encoding_in_a_cut_line_still_make_the_file_unreadable() -> None:
    """The whole file is decoded strictly, its cut lines included: never a replacement character anywhere."""
    with pytest.raises(UnreadableFile, match="encoding"):
        read(b"Title \xff\n2026-03-02,-1.00\n", skip_start=1)
    with pytest.raises(UnreadableFile, match="encoding"):
        read(b"2026-03-02,-1.00\nEnd \xff\n", skip_end=2)


def test_a_csv_rule_whose_separator_is_its_decimal_mark_is_refused_before_a_row_is_read() -> None:
    """S0296 fix round 2, R2-7 (V4): read with the default `,`, unquoted decimal-comma amounts split and read short
    (`-12,50` as -12); the CSV reader refuses such a rule, which a spreadsheet reads unchanged."""
    from app.importing.core.csv_rows import open_csv

    comma = read_rule({"name": "C", "columns": {"date": 1, "amount": 2}, "decimal_separator": ","})
    assert isinstance(comma, RuleRead)
    with pytest.raises(UnreadableFile, match="separator"):
        open_csv(lambda: [b"02-03-2026,-12,50\n"], comma.rule)
    semicolon = read_rule(
        {"name": "C", "columns": {"date": 1, "amount": 2}, "decimal_separator": ",", "separator": ";"}
    )
    assert isinstance(semicolon, RuleRead)
    rows = list(open_csv(lambda: [b"02-03-2026;-12,50\n"], semicolon.rule)(0, 0))
    assert [r.cells for r in rows] == [["02-03-2026", "-12,50"], []]


def test_no_csv_is_read_without_the_rules_separator_check() -> None:
    """S0296 fix round 3, V3-3: every way to read a CSV file takes the rule and checks it, so the V4 misread (`-12,50`
    as -12) cannot come back through a caller that passes a separator of its own; the CSV module is the only place in
    the product that reads CSV text (the reader's `_raw_line` only writes it)."""
    import inspect
    import re
    from pathlib import Path

    from app.importing.core import csv_rows as module

    for name in ("csv_rows", "open_csv"):
        params = inspect.signature(getattr(module, name)).parameters
        assert "rule" in params
        assert "separator" not in params
    comma = read_rule({"name": "C", "columns": {"date": 1, "amount": 2}, "decimal_separator": ","})
    assert isinstance(comma, RuleRead)
    with pytest.raises(UnreadableFile, match="separator"):
        csv_rows([b"02-03-2026,-12,50\n"], comma.rule)
    src = Path(module.__file__).resolve().parents[3]
    readers = sorted(
        path.relative_to(src).as_posix()
        for path in src.rglob("*.py")
        if re.search(r"\bcsv\.(reader|DictReader)\(", path.read_text(encoding="utf-8"))
    )
    assert readers == ["app/importing/core/csv_rows.py"]


# --- a line past the limit (S1509 security red team RT-2) ----------------------------------------------------------


def test_a_body_line_past_the_limit_refuses_the_file_naming_its_line() -> None:
    """A line of more than 131,072 characters is never held whole (a 32 MB line held four bytes a character): read
    as a body row, it refuses the file."""
    with pytest.raises(UnreadableFile, match="line 2 holds more than 131,072 characters"):
        rows(b"2026-03-01,1.00\n" + "\U0001f600".encode() + b"a" * 200_000 + b"\n2026-03-03,1.00\n", chunk=7)


def test_a_cut_line_past_the_limit_keeps_its_first_characters_and_no_cells() -> None:
    long = "\U0001f600" + "a" * 200_000
    out = read((long + "\r\n2026-03-01,1.00\r\n").encode(), chunk=5, skip_start=1)
    assert out[0].cells is None
    assert out[0].text == (long[:131_072] + " [cut short]")
    assert [s.cells for s in out[1:]] == [["2026-03-01", "1.00"], []]


@pytest.mark.parametrize("chunk", [1, 2, 3, 7])
def test_a_crlf_split_by_any_read_is_one_line_break(chunk: int) -> None:
    out = read(b"a,1\r\nb,2\rc,3\nd,4\r\n", chunk=chunk)
    assert [s.cells for s in out] == [["a", "1"], ["b", "2"], ["c", "3"], ["d", "4"], []]


def test_a_line_of_exactly_the_limit_is_read_whole() -> None:
    cell = "a" * (131_072 - 2)
    assert rows(f"x,{cell}\r\n".encode()) == [["x", cell], []]


def test_a_crlf_split_by_the_readers_own_read_is_one_line_break() -> None:
    """The text is read a block of characters at a time: a CR that ends one read and an LF that starts the next are
    one break, never an extra empty line."""
    from app.importing.core import csv_rows as module

    size = module._READ  # pyright: ignore[reportPrivateUsage]
    first = "a," + "b" * (size - 3)  # the CR is the read's last character
    out = read(f"{first}\r\nc,d\r\n".encode())
    assert [s.cells for s in out] == [["a", "b" * (size - 3)], ["c", "d"], []]


def test_a_line_past_the_limit_is_never_held_whole() -> None:
    """RT-2: a 16 MB line costs the reader its first 131,072 characters, never the line."""
    import tracemalloc

    data = b"head\n" + b"a" * (16 * 1024 * 1024) + b"\n"
    chunks = [data[i : i + 65_536] for i in range(0, len(data), 65_536)]
    tracemalloc.start()
    try:
        out = list(csv_rows(chunks, rule_for(), 2, 0))
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert out[1].text is not None
    assert out[1].text.endswith(" [cut short]")
    assert peak < 4 * 1024 * 1024


# --- the quote state of a line past the limit (S1509 fix round 2, verifier F-2) ------------------------------------


@given(
    st.text(alphabet='a,;"x', max_size=40),
    st.lists(st.integers(min_value=0, max_value=40), max_size=4),
    st.booleans(),
    st.sampled_from([",", ";"]),
    st.sampled_from(["\n", "\r\n", ""]),
)
@example('a"x', [1], False, ",", "\n")  # a quote mid-cell, right after a cut, is text
@example('a,"b', [2], False, ",", "\n")  # a quote right after a cut that follows a separator opens a cell
@example('"a"', [3], False, ",", "")  # a quote that ends the file's last line closes its cell
@settings(max_examples=500, deadline=None)
def test_the_streamed_quote_state_is_the_whole_lines(
    line: str, cuts: list[int], quoted: bool, separator: str, end: str
) -> None:
    """The scan over a line given in pieces agrees with `_quote_open` over the line whole, wherever it is cut."""
    from app.importing.core import csv_rows as module

    scan = module._QuoteScan(separator, quoted=quoted)  # pyright: ignore[reportPrivateUsage]
    at = 0
    for cut in sorted(c for c in cuts if c <= len(line)):
        scan.feed(line[at:cut])
        at = cut
    scan.feed(line[at:] + end)  # the last line of a file may have no break: a quote that ends it closes its cell
    assert scan.open() is module._quote_open(quoted, line + end, separator)  # pyright: ignore[reportPrivateUsage]


def test_a_header_line_past_the_limit_that_opens_a_quote_lists_the_next_row() -> None:
    """The owner's boundary check (2026-12-11) holds for a header line past the limit: its quote, opened after the
    first 131,072 characters, is followed to the line's end, so the row after the header is listed."""
    data = ("Statement\n" + "x" * 140_000 + ',"memo that spans\n' + 'two lines",2026-03-01,5.00\n').encode()
    out = read(data, chunk=4096, skip_start=2)
    assert [s.quote_open for s in out[:2]] == [False, True]


def test_only_a_header_lines_quotes_are_followed_from_the_headers_state(monkeypatch: pytest.MonkeyPatch) -> None:
    """S1509 fix round 3, verifier P-1: a body or footer line past the limit is never scanned (a body line refuses
    the file, a footer's quote state is unused); a header line is scanned once, from the state the header reached."""
    from app.importing.core import csv_rows as module

    started: list[bool] = []
    real = module._QuoteScan.__init__  # pyright: ignore[reportPrivateUsage]

    def counting(self: object, separator: str, *, quoted: bool) -> None:
        started.append(quoted)
        real(self, separator, quoted=quoted)  # type: ignore[arg-type]

    monkeypatch.setattr(module._QuoteScan, "__init__", counting)  # pyright: ignore[reportPrivateUsage]
    long = "x" * 140_000
    data = f'"open\n{long}\n2026-03-01,1.00\n{long}\n'.encode()
    out = read(data, chunk=8192, skip_start=2, skip_end=2)
    assert started == [True]  # the second header line, from inside the first line's open quote
    assert [s.part for s in out] == [HEADER, HEADER, BODY, FOOTER, FOOTER]
