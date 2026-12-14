"""The old binary XLS (Excel 97-2003) read with a rule through the tabular reader (`app.importing.adapters.old_xls`,
`compound_file`; A-import slice I2, B.2 "Spreadsheets", B.3's security row, T9; BL-0512; CAP-IMP-XLS; S0332).

A sheet saved as XLS reads as the same sheet saved as XLSX (the property, the seed layouts), and every shape the
reader refuses is refused before xlrd builds anything for it, with the generic reason, quoting nothing. Every file is
invented: written by xlwt (`tests/importing/old_xls_files.py`), or taken apart and built again there.
"""

from __future__ import annotations

import contextlib
import io
import math
import random
import struct
import time
import warnings
from collections.abc import Callable, Mapping
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
import xlrd
import xlrd.book
import xlrd.compdoc
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.importing.adapters import old_xls
from app.importing.adapters.compound_file import root_stream
from app.importing.adapters.old_xls import MAX_OF_A_KIND
from app.importing.adapters.spreadsheet import open_spreadsheet
from app.importing.core.buckets import Line, NotTransaction, NotTransactionWhy, Rejected, RowOutcome, UnreadableFile
from app.importing.core.sheet_rows import CHART, DAMAGED
from app.importing.core.tabular import ColumnsNotConfirmed, read_rows
from app.importing.rules.model import RuleRead, TabularRule, read_rule
from tests.importing import old_xls_files as f
from tests.importing import sheets
from tests.importing.old_xls_files import Book, Breaks, compound, rebuilt, xls
from tests.importing.sheets import Fmt, Sheet, xlsx
from tests.importing.test_spreadsheet import SEEDS

pytestmark = pytest.mark.cap("CAP-IMP-XLS")

type Change = Callable[[Book], None]

D = Decimal


def rule(base: Mapping[str, object], **changes: object) -> TabularRule:
    read = read_rule({**base, **changes})
    assert isinstance(read, RuleRead), read
    return read.rule


RULE = rule(
    {
        "name": "T",
        "columns": {"date": 1, "amount": 2, "payee": 3},
        "column_count": 3,
        "date_format": "%d-%m-%Y",
        "default_currency": "INR",
    }
)


def outcomes(data: bytes, r: TabularRule = RULE) -> list[RowOutcome]:
    result = read_rows(open_spreadsheet(io.BytesIO(data), r), r)
    assert not isinstance(result, ColumnsNotConfirmed), result
    return list(result)


def amounts(data: bytes, r: TabularRule = RULE) -> list[tuple[int, Decimal]]:
    return [(o.row, o.amount) for o in outcomes(data, r) if isinstance(o, Line)]


def refused(data: bytes, r: TabularRule = RULE) -> str:
    with pytest.raises(UnreadableFile) as raised:
        outcomes(data, r)
    return raised.value.message


def a_sheet(*rows: list[Any]) -> bytes:
    return xls(Sheet("S", [list(row) for row in rows]))


ROWS = (["02-03-2026", Fmt(-1.5, "#,##0.00"), "TEA"], ["03-03-2026", Fmt(250.0, "#,##0.00"), "REFUND"])


# --- the same sheet read as XLSX and as XLS ---------------------------------------------------------------------------


@pytest.mark.parametrize(("name", "base", "book", "columns", "expected"), SEEDS, ids=[s[0] for s in SEEDS])
def test_a_v03_seed_layout_saved_as_old_xls_reads_its_lines_as_its_xlsx_does(
    name: str,
    base: dict[str, object],
    book: list[Sheet],
    columns: int,
    expected: list[tuple[int, date, Decimal, str, str]],
) -> None:
    del name
    r = rule(base, column_count=columns)
    old, new = outcomes(xls(*book), r), outcomes(xlsx(*book), r)
    assert old == new
    got = [(o.row, o.date, o.amount, o.payee.text, o.memo.text) for o in old if isinstance(o, Line)]
    assert got == expected


FORMATS = [
    "General",
    "0.00",
    "#,##0.00",
    "#,##0",
    "0.0#",
    "#,##0.00;(#,##0.00)",
    '#,##0.00" Dr";#,##0.00" Cr"',
    '#,##0.00" Cr";#,##0.00" Dr"',
    '#,##0.00" Dr"',
    "[>=100000]##\\,##\\,##0.00;##,##0.00",
    '[>0]#,##0.00" Dr";[<0]#,##0.00" Cr"',
    "0%",
    "0.00E+00",
    "000000",
    "@",
]
NUMBERS = st.one_of(
    st.decimals(min_value=-(10**7), max_value=10**7, places=2).map(lambda d: float(str(d))),
    # a double of 15 significant digits, as Excel shows it, and no subnormal: openpyxl writes 16 digits
    # (`1000000.196371365`, `4.940656458412465e-324`) where Excel writes up to 17, so its text of such a double would
    # round differently from the double itself (IR13 n)
    st.floats(min_value=-1e7, max_value=1e7, allow_nan=False, allow_infinity=False, allow_subnormal=False).map(
        lambda x: float(f"{x:.15g}")
    ),
    st.integers(min_value=-(10**9), max_value=10**9),
)
CELL = st.one_of(
    st.none(),
    st.sampled_from(["", " ", "02-03-2026", "31-02-2026", "-1.00", "1,234.50", "Dr", "NOTE", "500.00 Cr", "Cr"]),
    NUMBERS,
    st.tuples(NUMBERS, st.sampled_from(FORMATS)).map(lambda p: Fmt(p[0], p[1])),
    st.dates(min_value=date(1990, 1, 1), max_value=date(2060, 12, 31)).map(lambda d: Fmt(d, "dd-mm-yyyy")),
    st.dates(min_value=date(1990, 1, 1), max_value=date(2060, 12, 31)).map(lambda d: Fmt(d, "d-mmm-yy")),
)


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    st.lists(st.lists(CELL, max_size=5), max_size=12),
    st.integers(min_value=0, max_value=3),
    st.integers(min_value=0, max_value=3),
    st.sampled_from(
        [
            {"amount": 2, "balance": 5},
            {"amount_debit": 2, "amount_credit": 3},
            {"amount": 2, "dr_cr": 5},
        ]
    ),
    st.sampled_from([None, "INR", "XAU"]),
)
def test_every_sheet_reads_the_same_saved_as_xlsx_and_as_old_xls(
    grid: list[list[Any]], start: int, end: int, columns: dict[str, int], currency: str | None
) -> None:
    """The cell rules of `sheet_rows` (the shown scale, the currency's decimals, a Dr or Cr word, the dates, the
    faults) hold for both formats alike: one rule reads a bank's XLSX and XLS exports to the same rows."""
    base: dict[str, object] = {
        "name": "P",
        "columns": {"date": 1, **columns, "payee": 4},
        "column_count": 5,
        "skip_lines_start": start,
        "skip_lines_end": end,
        "date_format": "%d-%m-%Y",
    }
    if "dr_cr" in columns:
        base["dr_cr_values"] = {"debit": "Dr", "credit": "Cr"}
    if currency is not None:
        base["default_currency"] = currency
    r = rule(base)
    sheet = Sheet("S", grid)
    assert _read_or_refusal(xls(sheet), r) == _read_or_refusal(xlsx(sheet), r)


def _read_or_refusal(data: bytes, r: TabularRule) -> list[RowOutcome] | str:
    try:
        return outcomes(data, r)
    except UnreadableFile as refusal:
        return refusal.message


def test_the_sheet_is_chosen_by_index_or_by_name() -> None:
    first = Sheet("First", [["02-03-2026", "-1.00"]])
    second = Sheet("Second", [["03-03-2026", "-2.00"]])
    data = xls(first, second)
    assert amounts(data) == [(1, D("-1.00"))]
    assert amounts(data, rule(_base(), sheet_index=1)) == [(1, D("-2.00"))]
    assert amounts(data, rule(_base(), sheet_name="Second")) == [(1, D("-2.00"))]


def _base() -> dict[str, object]:
    return {
        "name": "T",
        "columns": {"date": 1, "amount": 2, "payee": 3},
        "column_count": 3,
        "date_format": "%d-%m-%Y",
        "default_currency": "INR",
    }


def test_a_sheet_the_file_does_not_have_names_the_rules_sheet() -> None:
    data = a_sheet(*ROWS)
    assert refused(data, rule(_base(), sheet_name="Statement")) == 'The spreadsheet has no sheet named "Statement".'
    assert refused(data, rule(_base(), sheet_index=3)) == (
        "The spreadsheet has no sheet at the rule's sheet_index 3 (the first sheet is 0)."
    )


def _with_chart_first(book: Book) -> None:
    at = next(i for i, (kind, _) in enumerate(book.globals_) if kind == f.BOUNDSHEET)
    book.globals_.insert(at, f.boundsheet(0, 2, "Chart1"))
    book.sheets.insert(0, f.chart_part())


def test_a_chart_sheet_counts_for_sheet_index_as_v03_counted_it_and_is_refused_when_chosen() -> None:
    data = rebuilt(a_sheet(*ROWS), _with_chart_first)
    assert refused(data, rule(_base(), sheet_index=0)) == CHART
    assert amounts(data, rule(_base(), sheet_index=1)) == [(1, D("-1.50")), (2, D("250.00"))]


def _rename_second_sheet(name: bytes) -> Change:
    def change(book: Book) -> None:
        places = [i for i, (kind, _) in enumerate(book.globals_) if kind == f.BOUNDSHEET]
        kind, data = book.globals_[places[1]]
        book.globals_[places[1]] = (kind, data[:6] + bytes([len(name), 0]) + name)

    return change


def test_two_sheets_named_as_the_rules_sheet_name_refuse_the_file_and_names_differing_in_case_read() -> None:
    two = xls(Sheet("A", [["02-03-2026", "-1.00"]]), Sheet("B", [["03-03-2026", "-2.00"]]))
    same = rebuilt(two, _rename_second_sheet(b"A"))
    assert refused(same, rule(_base(), sheet_name="A")) == (
        'The spreadsheet has more than one sheet named "A". Rename one of them, or choose the sheet by its number '
        "(sheet_index)."
    )
    assert amounts(same, rule(_base(), sheet_index=1)) == [(1, D("-2.00"))]
    cased = rebuilt(two, _rename_second_sheet(b"a"))
    assert amounts(cased, rule(_base(), sheet_name="a")) == [(1, D("-2.00"))]


def _datemode(value: int) -> Change:
    def change(book: Book) -> None:
        book.globals_[:] = [(k, struct.pack("<H", value) if k == 0x0022 else d) for k, d in book.globals_]

    return change


def test_a_1904_workbook_reads_its_dates_on_the_1904_epoch() -> None:
    """The serial 44986 is 2023-03-01 on Excel's 1900 epoch and 2027-03-02 on the 1904 one (four years and a day)."""
    data = a_sheet([Fmt(44986, "dd-mm-yyyy"), Fmt(-1.5, "0.00"), "X"])
    assert [o.date for o in outcomes(data) if isinstance(o, Line)] == [date(2023, 3, 1)]
    mac = rebuilt(data, _datemode(1))
    assert [o.date for o in outcomes(mac) if isinstance(o, Line)] == [date(2027, 3, 2)]


# --- the table: the stated range, widened -----------------------------------------------------------------------------


def _part(book: Book) -> list[f.Record]:
    return book.sheets[0]


def _restate(record: f.Record) -> Change:
    def change(book: Book) -> None:
        part = _part(book)
        part[:] = [record if kind == f.DIMENSIONS else (kind, data) for kind, data in part]

    return change


def test_a_stated_range_wider_than_the_values_counts_its_rows_and_columns_as_v03_did() -> None:
    """DIMENSIONS from A1 over values at B3: the table starts at A1, so row 3 is the first value's (SheetJS)."""
    data = xls(Sheet("S", [["02-03-2026", Fmt(-1.5, "0.00"), "TEA"]], offset=(2, 1)))
    wide = rebuilt(data, _restate(f.dimensions(0, 3, 0, 4)))
    out = outcomes(wide, rule(_base(), columns={"date": 2, "amount": 3, "payee": 4}, column_count=4))
    assert [o.row for o in out if isinstance(o, Line)] == [3]
    assert [o.why for o in out if isinstance(o, NotTransaction)] == [NotTransactionWhy.BLANK] * 2


def test_values_outside_the_stated_range_widen_it_as_sheetjs_read_an_old_xls() -> None:
    narrow = rebuilt(a_sheet(*ROWS), _restate(f.dimensions(0, 1, 0, 1)))
    assert amounts(narrow) == [(1, D("-1.50")), (2, D("250.00"))]


@pytest.mark.parametrize(
    "record",
    [f.dimensions(0, 65_537, 0, 3), f.dimensions(0, 3, 0, 257), f.dimensions(0, 4_000_000_000, 0, 3)],
    ids=["rows", "columns", "four-billion-rows"],
)
def test_a_stated_range_past_the_formats_last_row_or_column_refuses_the_file(record: f.Record) -> None:
    """The old XLS has 65,536 rows of 256 columns; a stated range past them would make the table count blank rows by
    the billion (a DIMENSIONS record states its rows in 32 bits)."""
    started = time.monotonic()
    assert refused(rebuilt(a_sheet(*ROWS), _restate(record))) == (
        "The file is not a valid spreadsheet: a row or a column lies beyond the last a spreadsheet has, or a cell "
        "holds more than 32,767 characters."
    )
    assert time.monotonic() - started < 2


def test_a_second_stated_range_or_one_after_the_cells_refuses_the_file() -> None:
    def twice(book: Book) -> None:
        part = _part(book)
        at = next(i for i, (kind, _) in enumerate(part) if kind == f.DIMENSIONS)
        part.insert(at + 1, f.dimensions(0, 9, 0, 9))

    def late(book: Book) -> None:
        part = _part(book)
        record = next(r for r in part if r[0] == f.DIMENSIONS)
        part.remove(record)
        part.insert(len(part) - 1, record)

    assert refused(rebuilt(a_sheet(*ROWS), twice)) == DAMAGED
    assert refused(rebuilt(a_sheet(*ROWS), late)) == DAMAGED


# --- cells ------------------------------------------------------------------------------------------------------------


_NUMBERS = (f.NUMBER, 0x027E)  # NUMBER and RK: xlwt writes RK for a value RK holds exactly


def _number_at(book: Book, row: int, column: int) -> tuple[int, int]:
    """Where the number cell at (row, column) stands in the first sheet's part, and its cell format."""
    for at, (kind, data) in enumerate(_part(book)):
        if kind in _NUMBERS and struct.unpack_from("<HH", data) == (row, column):
            return at, struct.unpack_from("<H", data, 4)[0]
    raise AssertionError((row, column))


def _amount_as_formula(value: float, *, uncalced: bool) -> Change:
    """The number cell at row 0, column 1 made a formula saving `value`; with `UNCALCED` in the sheet when asked."""

    def change(book: Book) -> None:
        part = _part(book)
        at, xf = _number_at(book, 0, 1)
        part[at] = f.formula(0, 1, xf, value)
        if uncalced:
            part.insert(1, (f.UNCALCED, b"\x00\x00"))

    return change


def test_a_formula_reads_its_saved_result() -> None:
    data = rebuilt(a_sheet(*ROWS), _amount_as_formula(312.416666666667, uncalced=False))
    assert amounts(data) == [(1, D("312.42")), (2, D("250.00"))]


def test_a_formula_of_a_sheet_saved_without_calculating_is_listed_in_a_money_column() -> None:
    """MS-XLS UNCALCED: the sheet's formulas were not calculated before it was saved, so a saved result may be stale
    (Apache POI writes it with cached zeros); as an XLSX's `fullCalcOnLoad`, such a cell is listed, never read."""
    data = rebuilt(a_sheet(*ROWS), _amount_as_formula(0.0, uncalced=True))
    out = outcomes(data)
    assert isinstance(out[0], Rejected)
    assert out[0].why == "formula_not_recalculated"
    assert amounts(data) == [(2, D("250.00"))]


def test_a_formula_outside_a_date_or_money_column_reads_even_uncalculated() -> None:
    def change(book: Book) -> None:
        part = _part(book)
        _, xf = _number_at(book, 0, 1)
        part.insert(len(part) - 1, f.formula(0, 2, xf, 7.0))
        part.insert(1, (f.UNCALCED, b"\x00\x00"))

    data = rebuilt(a_sheet(["02-03-2026", Fmt(-1.5, "0.00")]), change)
    out = outcomes(data)
    assert isinstance(out[0], Line)
    assert out[0].payee.text == "7.00"


@pytest.mark.parametrize(
    "bits", [0x7FF8000000000000, 0x7FF0000000000000, 0xFFF0000000000000], ids=["nan", "+inf", "-inf"]
)
def test_a_number_cell_holding_no_number_refuses_the_file(bits: int) -> None:
    def change(book: Book) -> None:
        at, xf = _number_at(book, 0, 1)
        _part(book)[at] = f.number_bits(0, 1, xf, bits)

    assert refused(rebuilt(a_sheet(["02-03-2026", Fmt(-1.5, "0.00")]), change)) == (
        "The file is not a valid spreadsheet: a number cell holds no number."
    )


def _label(row: int, column: int, text: str) -> f.Record:
    encoded = text.encode("latin-1")
    return 0x0204, struct.pack("<HHHHB", row, column, 15, len(encoded), 0) + encoded


def _add_cells(*cells: f.Record) -> Change:
    def change(book: Book) -> None:
        part = _part(book)
        part[len(part) - 1 : len(part) - 1] = list(cells)

    return change


def test_a_cell_over_32767_characters_or_a_row_over_131072_refuses_the_file() -> None:
    long_cell = rebuilt(a_sheet(*ROWS), _add_cells(_label(0, 3, "X" * 32_768)))
    assert refused(long_cell).startswith("The file is not a valid spreadsheet: a row or a column lies beyond")
    long_row = rebuilt(a_sheet(*ROWS), _add_cells(*(_label(0, c, "Y" * 30_000) for c in range(3, 8))))
    assert refused(long_row) == (
        "The file has a row holding more than 131,072 characters in all, which no statement row does."
    )


def test_true_false_and_errors_read_as_text() -> None:
    def change(book: Book) -> None:
        part = _part(book)
        part[len(part) - 1 : len(part) - 1] = [
            (0x0205, struct.pack("<HHHBB", 0, 2, 15, 1, 0)),
            (0x0205, struct.pack("<HHHBB", 1, 2, 15, 0x2A, 1)),
        ]

    data = rebuilt(a_sheet(["02-03-2026", Fmt(-1.5, "0.00")], ["03-03-2026", Fmt(2.0, "0.00")]), change)
    assert [o.payee.text for o in outcomes(data) if isinstance(o, Line)] == ["TRUE", "#N/A"]


@pytest.mark.parametrize(("value", "is_error"), [(2, 0), (0x99, 1)], ids=["bool-2", "unknown-error"])
def test_a_true_false_or_error_cell_no_writer_makes_refuses_the_file(value: int, is_error: int) -> None:
    cell = (0x0205, struct.pack("<HHHBB", 0, 2, 15, value, is_error))
    assert refused(rebuilt(a_sheet(*ROWS), _add_cells(cell))) == DAMAGED


# --- the workbook's records -------------------------------------------------------------------------------------------


def _globals(change: Callable[[list[f.Record]], None]) -> Change:
    def inner(book: Book) -> None:
        change(book.globals_)

    return inner


def _first(record: f.Record) -> Change:
    """The global part's first record (its BOF) replaced by `record`."""
    return _globals(lambda g: g.__setitem__(0, record))


def _sheet_first(record: f.Record) -> Change:
    def change(book: Book) -> None:
        book.sheets[0][0] = record

    return change


@pytest.mark.parametrize("kind", [f.XF, 0x0031, 0x041E, 0x0018], ids=["XF", "FONT", "FORMAT", "NAME"])
def test_more_than_65536_records_of_a_kind_in_the_global_part_refuse_the_file_before_xlrd_reads_it(
    kind: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A cell format costs xlrd some 1.2 KB from 24 bytes of file, a defined name 1.8 KB (S0332's measure): the old
    XLS numbers formats, fonts and names with 16 bits, so a workbook never needs more than 65,536 of one."""
    data = a_sheet(*ROWS)
    record = next(r for r in f.split(f.workbook_stream(data)).globals_ if r[0] == f.XF)[1]
    flood = rebuilt(data, _globals(lambda g: g.__setitem__(slice(1, 1), [(kind, record)] * (MAX_OF_A_KIND + 1))))

    def never(*args: object, **kwargs: object) -> None:
        del args, kwargs
        pytest.fail("xlrd read a file the scan refuses")

    monkeypatch.setattr(xlrd, "open_workbook", never)
    assert refused(flood) == (
        "The file is not a valid spreadsheet: it holds more formats, fonts or names than a workbook can."
    )


def _never(*args: object, **kwargs: object) -> None:
    del args, kwargs
    pytest.fail("xlrd read what the scan refuses")


def test_an_encrypted_workbook_is_refused_as_damaged_before_xlrd_reads_it(monkeypatch: pytest.MonkeyPatch) -> None:
    data = rebuilt(a_sheet(*ROWS), _globals(lambda g: g.insert(1, (f.FILEPASS, b"\x00\x00"))))
    monkeypatch.setattr(xlrd, "open_workbook", _never)
    assert refused(data) == DAMAGED


_SHEET_CHART = _sheet_first((f.BOF, struct.pack("<HHHHII", 0x0600, 0x0020, 0, 0, 0, 0)))


@pytest.mark.parametrize(
    "change",
    [
        _first((f.BOF, struct.pack("<HHHHII", 0x0600, 0x0010, 0, 0, 0, 0))),
        _first((f.BOF, struct.pack("<HHHHII", 0x0400, 0x0005, 0, 0, 0, 0))),
        _first((0x0009, struct.pack("<HH", 0x0600, 0x0005))),
        _SHEET_CHART,
    ],
    ids=["globals-bof-of-a-sheet", "biff4", "not-a-bof", "sheet-bof-of-a-chart"],
)
def test_a_part_that_does_not_begin_as_its_kind_refuses_the_file_before_xlrd_reads_it(
    change: Change, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = rebuilt(a_sheet(*ROWS), change)
    monkeypatch.setattr(xlrd.book.Book, "get_sheet", _never)  # the scan refuses a sheet before xlrd reads it
    if change is not _SHEET_CHART:
        monkeypatch.setattr(xlrd, "open_workbook", _never)  # and the global part before xlrd opens the book
    assert refused(data) == DAMAGED


def test_a_sheet_offset_past_the_stream_or_a_stream_cut_short_refuses_the_file() -> None:
    stream = f.layout(f.split(f.workbook_stream(a_sheet(*ROWS))))
    place = stream.index(struct.pack("<H", f.BOUNDSHEET))
    past = stream[: place + 4] + struct.pack("<I", 10**6) + stream[place + 8 :]
    assert refused(compound([("Workbook", past)])) == DAMAGED
    for cut in (len(stream) - 3, len(stream) // 2, 30):
        assert refused(compound([("Workbook", stream[:cut])])) == DAMAGED


def test_a_workbook_stream_that_is_no_biff_refuses_the_file_and_never_reaches_xlrds_container_reader(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stream holding a compound file of its own would make xlrd read that one with its own container reader."""
    inner = a_sheet(*ROWS)

    def never(*args: object, **kwargs: object) -> None:
        del args, kwargs
        pytest.fail("xlrd's compound-file reader ran on a file")

    monkeypatch.setattr(xlrd.compdoc, "CompDoc", never)
    assert refused(compound([("Workbook", inner)])) == DAMAGED
    assert refused(compound([("Workbook", b"<html><table></table></html>".ljust(5000))])) == DAMAGED
    assert amounts(inner) == [(1, D("-1.50")), (2, D("250.00"))]  # a sound file: read without it


# --- the compound file ------------------------------------------------------------------------------------------------


def _stream() -> bytes:
    return f.workbook_stream(a_sheet(*ROWS))


def test_a_small_workbook_in_the_short_stream_container_and_one_named_book_read() -> None:
    small = f.layout(f.split(_stream()))
    assert len(small) < 4096
    assert amounts(compound([("Workbook", small)])) == [(1, D("-1.50")), (2, D("250.00"))]
    assert amounts(compound([("Book", _stream())])) == [(1, D("-1.50")), (2, D("250.00"))]
    assert amounts(compound([("\x05SummaryInformation", b"x" * 100), ("Workbook", _stream())])) == [
        (1, D("-1.50")),
        (2, D("250.00")),
    ]


def test_a_directory_whose_entries_name_one_sibling_twice_is_refused_at_once() -> None:
    """xlrd's own reader walks the directory recursively with no visited mark: 40 entries each naming the next as
    both siblings cost it 2**40 steps. Read here, each entry is visited once."""
    depth = 40
    links = {i: (i + 1, i + 1, f.FREE) for i in range(2, depth)}
    breaks = Breaks(links=links, extra=[(f"S{i}", 1) for i in range(2, depth + 1)])
    data = compound([("Workbook", _stream())], breaks)
    started = time.monotonic()
    assert refused(data) == DAMAGED
    assert time.monotonic() - started < 2


@pytest.mark.parametrize(
    "breaks",
    [
        Breaks(links={1: (f.FREE, 1, f.FREE)}),  # an entry its own sibling
        Breaks(links={1: (f.FREE, 9, f.FREE)}),  # a sibling past the directory
        Breaks(links={0: (f.FREE, f.FREE, 7)}),  # the root's child past the directory
        Breaks(table={0: 0}),  # a sector chained to itself
        Breaks(table={0: 10**6}),  # a sector chained past the file
        Breaks(sizes={1: 10**8}),  # a stream stated far larger than its chain
        Breaks(header={28: b"\xff\xfe"}),  # big-endian
        Breaks(header={30: b"\x0c\x00"}),  # version 4's 4,096-byte sectors
        Breaks(header={56: struct.pack("<I", 0)}),  # no short-stream cutoff
        Breaks(header={76: struct.pack("<I", 10**6)}),  # a sector table past the file
        Breaks(extra=[("WORKBOOK", 2)]),  # one name twice, in two cases
        Breaks(kinds={1: 1}),  # the workbook's own entry marked a storage
    ],
    ids=[
        "own-sibling",
        "sibling-past",
        "child-past",
        "chain-loop",
        "chain-past",
        "size-past-chain",
        "big-endian",
        "version-4",
        "no-cutoff",
        "table-past",
        "name-twice",
        "workbook-storage",
    ],
)
def test_a_damaged_compound_file_is_refused_quoting_nothing(breaks: Breaks) -> None:
    data = compound([("Workbook", _stream())], breaks)
    assert refused(data) == DAMAGED


def test_a_loop_in_the_master_table_or_the_directorys_chain_is_refused_at_once() -> None:
    """Chains read to their end (the master table's, the directory's) are bounded only by each sector being read once:
    without the mark, a sector naming itself as the next would be read forever."""
    sound = compound([("Workbook", _stream())])
    count = (len(sound) - 512) // 512
    master = struct.pack("<127I", *([f.FREE] * 127)) + struct.pack("<I", count)  # its next is itself
    looped_master = compound(
        [("Workbook", _stream())], Breaks(appended=[master], header={68: struct.pack("<I", count)})
    )
    directory = struct.unpack_from("<I", sound, 48)[0]
    looped_directory = compound([("Workbook", _stream())], Breaks(table={directory: directory}))
    for data in (looped_master, looped_directory):
        started = time.monotonic()
        assert refused(data) == DAMAGED
        assert time.monotonic() - started < 2


def test_a_password_protected_xlsx_or_another_document_is_refused_as_damaged() -> None:
    """An encrypted XLSX is an OLE2 file holding `EncryptionInfo` and `EncryptedPackage` (MS-OFFCRYPTO); a Word 97
    document holds `WordDocument`: no workbook stream (IR13 o)."""
    encrypted = compound([("EncryptionInfo", b"\x04\x00" * 100), ("EncryptedPackage", b"\x00" * 5000)])
    assert refused(encrypted) == DAMAGED
    assert refused(compound([("WordDocument", b"\x00" * 5000)])) == DAMAGED
    assert root_stream(compound([("WordDocument", b"\x00" * 10)]), ("Workbook",)) is None


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(st.integers(min_value=0, max_value=2**32 - 1), st.integers(min_value=1, max_value=8))
def test_any_damage_to_an_old_xls_reads_or_refuses_never_another_fault(seed: int, flips: int) -> None:
    """Bytes changed anywhere (the container, the records, the cells): the reader reads or refuses with
    `UnreadableFile`; no other exception escapes, and each read is quick."""
    data = bytearray(_SOUND)
    chance = random.Random(seed)  # noqa: S311 - a test's damage, not a secret
    for _ in range(flips):
        data[chance.randrange(len(data))] = chance.randrange(256)
    started = time.monotonic()
    with contextlib.suppress(UnreadableFile):
        outcomes(bytes(data))
    assert time.monotonic() - started < 5


_SOUND = xls(sheets.EDGE)


# --- silence and faults -----------------------------------------------------------------------------------------------


def test_reading_prints_and_warns_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    damaged = bytearray(_SOUND)
    damaged[len(damaged) // 2 : len(damaged) // 2 + 64] = bytes(64)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        outcomes(_SOUND, rule(sheets.EDGE_RULE, column_count=4))
        with contextlib.suppress(UnreadableFile):
            outcomes(bytes(damaged), rule(sheets.EDGE_RULE, column_count=4))
    assert caught == []
    assert capsys.readouterr() == ("", "")


def test_a_fault_inside_xlrd_refuses_the_file_quoting_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        del args, kwargs
        msg = "SECRET a library fault"
        raise AssertionError(msg)

    monkeypatch.setattr(xlrd.sheet.Sheet, "read", broken)
    message = refused(a_sheet(*ROWS))
    assert message == DAMAGED
    assert "SECRET" not in message


def test_running_out_of_memory_inside_xlrd_is_not_taken_for_the_files_fault(monkeypatch: pytest.MonkeyPatch) -> None:
    def exhausted(*args: object, **kwargs: object) -> None:
        del args, kwargs
        raise MemoryError

    monkeypatch.setattr(xlrd.sheet.Sheet, "read", exhausted)
    with pytest.raises(MemoryError):
        outcomes(a_sheet(*ROWS))


def test_a_fault_in_finzytracks_own_code_is_never_taken_for_the_files(monkeypatch: pytest.MonkeyPatch) -> None:
    """EP-13: only xlrd's calls are caught; a bug of the reader's own is an internal error, never a refusal."""

    def bug(*args: object, **kwargs: object) -> None:
        del args, kwargs
        msg = "a bug"
        raise TypeError(msg)

    for name in ("number_held", "builtin_formats", "_scan"):
        with monkeypatch.context() as patch:
            patch.setattr(old_xls, name, bug)
            with pytest.raises(TypeError, match="a bug"):
                outcomes(a_sheet(*ROWS))


def test_a_number_is_read_from_the_double_at_excels_15_significant_digits() -> None:
    """0.1 + 0.2 is stored as 0.30000000000000004; Excel shows (and XLSX writes) 0.3."""
    assert amounts(a_sheet(["02-03-2026", 0.1 + 0.2])) == [(1, D("0.30"))]
    assert amounts(a_sheet(["02-03-2026", math.ldexp(1, 60)])) == [(1, D("1.15292150460685E+18"))]
