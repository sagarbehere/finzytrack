"""The old binary XLS (Excel 97-2003) read with a rule through the tabular reader (`app.importing.adapters.old_xls`,
`compound_file`; A-import slice I2, B.2 "Spreadsheets", B.3's security row, T9; BL-0512; CAP-IMP-XLS; S0332).

A sheet saved as XLS reads as the same sheet saved as XLSX (the property, the seed layouts), and every shape the
reader refuses is refused before xlrd builds anything for it, with the generic reason, quoting nothing; xlrd is given
only the records the reader needs (fix round 3). Every file is invented: written by xlwt
(`tests/importing/old_xls_files.py`), or taken apart and built again there.
"""

from __future__ import annotations

import contextlib
import io
import itertools
import math
import random
import struct
import time
import tracemalloc
import warnings
from collections.abc import Callable, Mapping
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
import xlrd
import xlrd.biffh
import xlrd.book
import xlrd.compdoc
import xlwt
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.importing.adapters import old_xls
from app.importing.adapters.compound_file import root_stream
from app.importing.adapters.old_xls import _NEUTRAL, MAX_OF_A_KIND, _shared_strings  # pyright: ignore[reportPrivateUsage]
from app.importing.adapters.spreadsheet import open_spreadsheet
from app.importing.core.buckets import Line, NotTransaction, NotTransactionWhy, Rejected, RowOutcome, UnreadableFile
from app.importing.core.sheet_rows import CHART, DAMAGED
from app.importing.core.tabular import ColumnsNotConfirmed, read_rows
from app.importing.rules.model import RuleRead, TabularRule, read_rule
from tests.importing import old_xls_files as f
from tests.importing import sheets
from tests.importing.old_xls_files import Book, Breaks, compound, rebuilt, xls
from tests.importing.sheets import Fmt, Sheet, xlsx
from tests.importing.spreadsheet_support import SEEDS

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


def test_a_one_cell_stated_range_is_no_range() -> None:
    """@regression-guard (passes on afb53f3b; kills the verifier's mutant `dims-one-cell`, S0332 V-6): a DIMENSIONS
    of the one cell A1 over values from B3 states nothing, as an XLSX's one-cell range: the table is counted from the
    values, as with no DIMENSIONS at all."""
    data = xls(Sheet("S", [["02-03-2026", Fmt(-1.5, "0.00"), "TEA"]], offset=(2, 1)))

    def drop(book: Book) -> None:
        part = _part(book)
        part[:] = [(kind, data) for kind, data in part if kind != f.DIMENSIONS]

    one_cell = outcomes(rebuilt(data, _restate(f.dimensions(0, 1, 0, 1))))
    assert one_cell == outcomes(rebuilt(data, drop))
    assert [(o.row, o.amount) for o in one_cell if isinstance(o, Line)] == [(1, D("-1.50"))]  # the table starts at B3
    assert not [o for o in one_cell if isinstance(o, NotTransaction)]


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


def test_uncalced_after_the_cells_still_lists_the_formula() -> None:
    """@regression-guard (passes on aa0b9410; S0332 verifier round 4, V4-2, its test adopted; kills its mutant
    `uncalced-late`): MS-XLS puts `UNCALCED` after the sheet's BOF, but the scan does not refuse it later, so it notes
    every formula cell in its one pass and decides at the sheet's EOF (fix round 5); one standing after the formula
    cells still lists them."""

    def change(book: Book) -> None:
        part = _part(book)
        at, xf = _number_at(book, 0, 1)
        part[at] = f.formula(0, 1, xf, 0.0)
        part.insert(len(part) - 1, (f.UNCALCED, b"\x00\x00"))

    out = outcomes(rebuilt(a_sheet(*ROWS), change))
    assert isinstance(out[0], Rejected), out[0]
    assert out[0].why == "formula_not_recalculated"
    assert amounts(rebuilt(a_sheet(*ROWS), change)) == [(2, D("250.00"))]


@pytest.mark.parametrize("opcode", [0x0206, 0x0406], ids=["0x0206", "0x0406"])
def test_a_formula_record_of_another_code_is_a_formula_too(opcode: int) -> None:
    """xlrd reads FORMULA records under three codes in any BIFF version (`XL_FORMULA_OPCODES`: 0x0006, 0x0206,
    0x0406); the scan must know each, or a stale saved zero of an uncalculated sheet reads as an amount (S0332 V-3; the
    verifier's `test_v_f2a`)."""

    def change(book: Book) -> None:
        part = _part(book)
        at, xf = _number_at(book, 0, 1)
        part[at] = (opcode, f.formula(0, 1, xf, 0.0)[1])
        part.insert(1, (f.UNCALCED, b"\x00\x00"))

    out = outcomes(rebuilt(a_sheet(*ROWS), change))
    assert isinstance(out[0], Rejected), out[0]
    assert out[0].why == "formula_not_recalculated"


def _embedded(bof: int, *inside: f.Record) -> list[f.Record]:
    """An embedded part (a chart's, in a worksheet) opened by a BOF of code `bof`, holding `inside`, then its EOF."""
    return [(bof, struct.pack("<HHHHII", 0x0600, 0x0020, 0, 0, 0, 0)), *inside, (f.EOF, b"")]


@pytest.mark.parametrize("nested", [False, True], ids=["flat", "nested"])
@pytest.mark.parametrize("bof", [0x0009, 0x0209, 0x0409, 0x0809], ids=["0x0009", "0x0209", "0x0409", "0x0809"])
def test_an_embedded_part_ends_at_its_first_eof_as_xlrd_ends_it(bof: int, *, nested: bool) -> None:
    """xlrd skips an embedded part opened by any of the four BOF codes to the first EOF, with no nesting; the scan
    must end it there too, or a formula after it, which xlrd reads, escapes the uncalculated listing (S0332 V-3; the
    flat 0x0009 case is the verifier's `test_v_f2b`). Nested, a second BOF inside the part would make a nesting scan
    wait for two EOFs."""

    def change(book: Book) -> None:
        part = _part(book)
        at, xf = _number_at(book, 0, 1)
        del part[at]
        part.insert(1, (f.UNCALCED, b"\x00\x00"))
        inside = _embedded(bof)[:1] if nested else []
        part[len(part) - 1 : len(part) - 1] = [*_embedded(bof, *inside), f.formula(0, 1, xf, 0.0)]

    out = outcomes(rebuilt(a_sheet(*ROWS), change))
    first = next(o for o in out if o.row == 1)
    assert isinstance(first, Rejected), first
    assert first.why == "formula_not_recalculated", first


def test_records_inside_an_embedded_part_are_not_the_sheets() -> None:
    """@regression-guard (passes on afb53f3b; kills the verifier's mutant `scan-depth-skip`, S0332 V-6): a chart
    embedded in a worksheet has records of its own; a stated range inside it, after the sheet's cells, is the chart's,
    so the sheet reads."""

    def change(book: Book) -> None:
        part = _part(book)
        part[len(part) - 1 : len(part) - 1] = _embedded(0x0809, f.dimensions(0, 9, 0, 9))

    assert amounts(rebuilt(a_sheet(*ROWS), change)) == [(1, D("-1.50")), (2, D("250.00"))]


def test_a_stated_range_under_biff2s_code_after_the_cells_refuses_the_file() -> None:
    """xlrd takes a record of code 0x0000 holding data as a DIMENSIONS too (`XL_DIMENSION2`), and one after the cells
    resets its row count; the scan counts it as a stated range (S0332 fix round 1). An empty one is skipped by both."""

    def late(book: Book) -> None:
        part = _part(book)
        part.insert(len(part) - 1, (0x0000, f.dimensions(0, 9, 0, 9)[1]))

    def empty(book: Book) -> None:
        part = _part(book)
        part.insert(len(part) - 1, (0x0000, b""))

    assert refused(rebuilt(a_sheet(*ROWS), late)) == DAMAGED
    assert amounts(rebuilt(a_sheet(*ROWS), empty)) == [(1, D("-1.50")), (2, D("250.00"))]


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


RECALCID = 0x01C1  # MS-XLS 2.4.215 RecalcId: the record's own kind, 2 reserved bytes, the engine's id (`dwBuild`)


def _recalc_id(engine: int, *, body: bytes | None = None, times: int = 1) -> Change:
    """The global part given a `RECALCID` naming calculation engine `engine` (or holding `body`), `times` times."""

    def change(book: Book) -> None:
        data = struct.pack("<HHI", RECALCID, 0, engine) if body is None else body
        book.globals_[-1:-1] = [(RECALCID, data)] * times

    return change


def _both(*changes: Change) -> Change:
    def change(book: Book) -> None:
        for one in changes:
            one(book)

    return change


def test_a_formula_of_a_workbook_that_asks_for_every_formula_to_be_calculated_again_is_listed_in_a_money_column() -> (
    None
):
    """S0332 security red team run 2, RT2-1 (adopted from its probe `p5_recalcid.py`): Apache POI's
    `HSSFWorkbook.setForceFormulaRecalculation(true)` writes a `RECALCID` with engine id 0 in the global part (MS-XLS:
    the application recalculates every formula on open when the id is below its own engine's), and POI saves 0 for a
    formula it did not evaluate. Excel shows the recalculated amount, so the saved 0.00 must never read as one: every
    formula of such a workbook is listed in a date or money column, as a sheet's `UNCALCED` and an XLSX's
    `fullCalcOnLoad` are (failed on 1a627ef8: row 1 read as a Line of 0.00)."""
    data = rebuilt(a_sheet(*ROWS), _both(_amount_as_formula(0.0, uncalced=False), _recalc_id(0)))
    out = outcomes(data)
    assert isinstance(out[0], Rejected), out[0]
    assert out[0].why == "formula_not_recalculated"
    assert amounts(data) == [(2, D("250.00"))]


@pytest.mark.parametrize("engine", [0x18D54, 1, 0xFFFFFFFF], ids=["libreoffice", "one", "highest"])
def test_a_formula_of_a_workbook_naming_a_calculation_engine_reads_its_saved_result(engine: int) -> None:
    """@regression-guard (passes on 1a627ef8; must-not-change for RT2-1): only engine id 0 asks for every formula to be
    calculated again; LibreOffice writes its own engine's id (0x18D54), and a workbook with no `RECALCID` (xlwt's)
    reads its saved results (`test_a_formula_reads_its_saved_result`)."""
    data = rebuilt(a_sheet(*ROWS), _both(_amount_as_formula(312.416666666667, uncalced=False), _recalc_id(engine)))
    assert amounts(data) == [(1, D("312.42")), (2, D("250.00"))]


@pytest.mark.parametrize(
    "change",
    [
        _recalc_id(0, times=2),
        _recalc_id(0x18D54, times=2),
        _both(_recalc_id(0x18D54), _recalc_id(0)),
        _recalc_id(0, body=struct.pack("<HHH", RECALCID, 0, 0)),
        _recalc_id(0, body=struct.pack("<HHIH", RECALCID, 0, 0, 0)),
        _recalc_id(0, body=b""),
    ],
    ids=["twice-engine-0", "twice-alike", "twice-differing", "short", "long", "empty"],
)
def test_a_calculation_engine_stated_twice_or_in_another_length_refuses_the_file_before_xlrd_reads_it(
    change: Change, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RT2-1: whether every formula is to be calculated again hangs on the one `RECALCID` (8 bytes in MS-XLS); a second
    one, or one of another length, is no record a writer makes, so which holds is not stated: refused as damaged, as a
    second epoch is (RT-4). Every case failed on 1a627ef8 (read)."""
    data = rebuilt(a_sheet(*ROWS), _both(_amount_as_formula(0.0, uncalced=False), change))
    monkeypatch.setattr(xlrd, "open_workbook", _never)
    assert refused(data) == DAMAGED


def test_a_formula_in_a_later_row_is_listed_and_the_cell_above_it_reads() -> None:
    """RT2-2 (the formula cells kept a bit a cell, by row and column): row 2's amount made a formula of a workbook
    asking for recalculation is listed, and row 1's amount in the same column, a number, reads (kills the fix round 5
    mutant `bit-row-ignored`, which every row-0 case let survive)."""

    def change(book: Book) -> None:
        part = _part(book)
        at, xf = _number_at(book, 1, 1)
        part[at] = f.formula(1, 1, xf, 0.0)

    data = rebuilt(a_sheet(*ROWS), _both(change, _recalc_id(0)))
    out = outcomes(data)
    assert isinstance(out[1], Rejected), out[1]
    assert out[1].why == "formula_not_recalculated"
    assert amounts(data) == [(1, D("-1.50"))]


@pytest.mark.parametrize("column", [256, 0xFFFF], ids=["256", "65535"])
def test_a_formula_past_the_last_column_refuses_the_file_before_xlrd_reads_the_sheet(
    column: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RT2-2: a sheet has 256 columns (xlrd refuses a cell past them only when it reads the sheet); the scan, which
    notes every formula cell, refuses a FORMULA past them first (failed on 1a627ef8: xlrd read the sheet to refuse
    it)."""
    monkeypatch.setattr(xlrd.book.Book, "get_sheet", _never)
    data = rebuilt(a_sheet(*ROWS), _add_cells(f.formula(0, column, 15, 1.0)))
    assert refused(data) == DAMAGED


def test_a_formula_in_the_last_column_is_one_the_scan_knows() -> None:
    """@regression-guard (passes on 1a627ef8; must-not-change for RT2-2): column 255 (IV) is the sheet's last, so a
    formula there of a sheet holding `UNCALCED`, in a money column, is listed."""

    def change(book: Book) -> None:
        part = _part(book)
        _, xf = _number_at(book, 0, 1)
        part.insert(len(part) - 1, f.formula(0, 255, xf, 0.0))
        part.insert(1, (f.UNCALCED, b"\x00\x00"))

    r = rule(_base(), columns={"date": 1, "amount": 256, "payee": 3}, column_count=256)
    out = outcomes(rebuilt(a_sheet(["02-03-2026", Fmt(-1.5, "0.00"), "TEA"]), change), r)
    assert isinstance(out[0], Rejected), out[0]
    assert out[0].why == "formula_not_recalculated"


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


def _add_cells(*cells: f.Record) -> Change:
    def change(book: Book) -> None:
        part = _part(book)
        part[len(part) - 1 : len(part) - 1] = list(cells)

    return change


def _shared_cells(*texts: tuple[int, str]) -> Change:
    """Text cells in row 0 (column, text), their texts added to the shared strings (split across CONTINUE records
    as Excel splits them; a LABEL record over 8,224 bytes is no valid record, fix round 3)."""

    def change(book: Book) -> None:
        strings = f.shared_strings(book)
        cells = [f.label_sst(0, column, 15, len(strings) + k) for k, (column, _) in enumerate(texts)]
        f.with_sst(book, f.sst([f.Shared(text) for text in [*strings, *(text for _, text in texts)]]))
        _add_cells(*cells)(book)

    return change


def test_a_cell_over_32767_characters_or_a_row_over_131072_refuses_the_file() -> None:
    """@regression-guard (passes on 230c1acc; changed in fix round 3 only because its LABEL records of 32,768 bytes
    are no valid records now, MS-XLS's 8,224-byte limit: the texts now come from the shared strings)."""
    long_cell = rebuilt(a_sheet(*ROWS), _shared_cells((3, "X" * 32_768)))
    assert refused(long_cell).startswith("The file is not a valid spreadsheet: a row or a column lies beyond")
    long_row = rebuilt(a_sheet(*ROWS), _shared_cells(*((c, "Y" * 30_000) for c in range(3, 8))))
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


_PAYEES = (["02-03-2026", Fmt(-1.5, "0.00"), "TEA"], ["03-03-2026", Fmt(2.0, "0.00"), "LAST STRING"])


def _payee_at(index: int, *, length: int = 10) -> Change:
    """Row 1's payee cell given again as a LABELSST naming shared string `index` (read unsigned), `length` bytes."""

    def change(book: Book) -> None:
        part = _part(book)
        body = struct.pack("<HHHI", 0, 2, 15, index)
        part[-1:-1] = [(f.LABELSST, (body + bytes(length))[:length])]

    return change


@pytest.mark.parametrize(
    "index", [0xFFFFFFFF, 0xFFFFFFFE, 0x80000000, 4, 5], ids=["-1", "-2", "-2^31", "count", "past"]
)
def test_a_shared_string_index_past_the_table_refuses_the_file_before_xlrd_reads_the_sheet(
    index: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S0332 verifier round 3, V3-3 (adopted from its probe): a LABELSST naming a string at or past the table's count
    is no cell a writer makes, so the file is damaged, as the XLSX reader refuses an index that is no string of its
    table (`spreadsheet._Sheet._cell`). xlrd reads the index signed, so 0xFFFFFFFF took the table's last string (row 1's
    payee "TEA" read as "LAST STRING"); the scan checks the index against the count the shared-strings walk read,
    before xlrd reads the sheet. The table here holds 4 strings (the two dates, "TEA", "LAST STRING"). Every case
    failed on 07293c04 (`-1` and `-2` read, the others refused only inside xlrd's sheet reader)."""
    monkeypatch.setattr(xlrd.book.Book, "get_sheet", _never)
    data = rebuilt(a_sheet(*_PAYEES), _payee_at(index))
    assert refused(data) == DAMAGED


def test_a_shared_string_cell_in_a_book_with_no_table_refuses_the_file_before_xlrd_reads_the_sheet(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """V3-3: with no shared strings, no index names a string (failed on 07293c04: xlrd read the sheet to refuse it)."""
    monkeypatch.setattr(xlrd.book.Book, "get_sheet", _never)
    data = rebuilt(a_sheet(*_PAYEES), lambda book: f.with_sst(book, []))
    assert refused(data) == DAMAGED


def test_a_shared_string_index_inside_the_table_reads_its_string() -> None:
    """@regression-guard (passes on 07293c04; must-not-change for V3-3): the table's last string, named by its own
    index, reads."""
    data = rebuilt(a_sheet(*_PAYEES), _payee_at(3))
    assert [o.payee.text for o in outcomes(data) if isinstance(o, Line)] == ["LAST STRING", "LAST STRING"]


def test_a_table_with_bytes_after_its_last_string_still_names_its_strings() -> None:
    """@regression-guard (passes on 07293c04; must-not-change for V3-3): bytes after the last stated string are not
    read, and the count the walk read still bounds the index (kills the mutant that loses the count there)."""

    def change(book: Book) -> None:
        records = f.sst([f.Shared(s) for s in f.shared_strings(book)])
        kind, data = records[-1]
        f.with_sst(book, [*records[:-1], (kind, data + bytes(7))])

    data = rebuilt(a_sheet(*_PAYEES), change)
    assert [o.payee.text for o in outcomes(data) if isinstance(o, Line)] == ["TEA", "LAST STRING"]


@pytest.mark.parametrize("length", [9, 11])
def test_a_shared_string_cell_of_another_length_refuses_the_file_before_xlrd_reads_the_sheet(
    length: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """V3-3: a LABELSST is 10 bytes (xlrd unpacks exactly 10); the scan reads its index only from one (failed on
    07293c04: xlrd read the sheet to refuse it)."""
    monkeypatch.setattr(xlrd.book.Book, "get_sheet", _never)
    assert refused(rebuilt(a_sheet(*_PAYEES), _payee_at(0, length=length))) == DAMAGED


MULRK = 0x00BD


def _rk(value: int) -> bytes:
    """An RK value holding the whole number `value`."""
    return struct.pack("<I", (value << 2) | 2)


def _amount_as_mulrk(body: bytes) -> Change:
    """Row 1's amount cell (row 0, column 1) given as a MULRK record of `body` after its row and first column."""

    def change(book: Book) -> None:
        at, _ = _number_at(book, 0, 1)
        _part(book)[at] = (MULRK, struct.pack("<HH", 0, 1) + body)

    return change


_OVERLAP = struct.pack("<H", 15) + struct.pack("<I", (1 << 16) | (123 << 2) | 2)  # p6: no last column of its own


@pytest.mark.parametrize(
    "body",
    [
        _OVERLAP,
        struct.pack("<H", 15) + _rk(7) + struct.pack("<H", 2),
        struct.pack("<H", 15) + _rk(7) + struct.pack("<H", 15) + _rk(8) + struct.pack("<H", 1),
        struct.pack("<H", 15) + _rk(7) + struct.pack("<H", 0),
        struct.pack("<H", 0),
        struct.pack("<H", 15) + _rk(7) + b"\x00" + struct.pack("<H", 1),
        b"",
    ],
    ids=["last-column-in-the-value", "fewer-values", "more-values", "last-before-first", "no-value", "odd", "empty"],
)
def test_a_mulrk_record_whose_length_disagrees_with_its_columns_refuses_the_file_before_xlrd_reads_the_sheet(
    body: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S0332 security red team run 2, RT2-3 (adopted from its probe `p6_shapes.py`): a MULRK holds its row, its first
    column, one cell format and RK value (6 bytes) for each column, and its last column: 6 + 6 x n bytes for n >= 1
    columns from the first to the last. xlrd reads the last column from the record's last two bytes and the values
    from the front, so a record 6 bytes short read its last value's top bytes as the last column and the rest as a
    number (`last-column-in-the-value`: row 1's amount read 16507.00 on 1a627ef8). Any other length is no record a
    writer makes: refused as damaged before xlrd reads the sheet (each case failed on 1a627ef8: read, or refused only
    inside xlrd's sheet reader)."""
    monkeypatch.setattr(xlrd.book.Book, "get_sheet", _never)
    assert refused(rebuilt(a_sheet(*ROWS), _amount_as_mulrk(body))) == DAMAGED


@pytest.mark.parametrize("values", [1, 2], ids=["one", "two"])
def test_a_mulrk_record_of_its_stated_columns_reads_its_values(values: int) -> None:
    """@regression-guard (passes on 1a627ef8; must-not-change for RT2-3): a MULRK of 6 + 6 x n bytes reads its n
    values (`numbers` in the dense test holds 256)."""
    body = b"".join(struct.pack("<H", 15) + _rk(7 + k) for k in range(values)) + struct.pack("<H", values)
    out = outcomes(rebuilt(a_sheet(*ROWS), _amount_as_mulrk(body)))
    assert [(o.row, o.amount) for o in out if isinstance(o, Line)] == [(1, D("7")), (2, D("250.00"))]


LABEL = 0x0204


def _amount_as_label(stated: int, text: bytes, *, flags: int = 0) -> Change:
    """Row 1's amount cell (row 0, column 1) given as a LABEL stating `stated` characters, of flag byte `flags`,
    holding the bytes `text`."""

    def change(book: Book) -> None:
        at, xf = _number_at(book, 0, 1)
        _part(book)[at] = (LABEL, struct.pack("<HHHHB", 0, 1, xf, stated, flags) + text)

    return change


@pytest.mark.parametrize(
    ("stated", "text", "flags"),
    [
        (7, b"1234.5", 0),
        (7, b"-1234", 0),
        (3, b"-1", 0),
        (6, b"1234.56", 0),
        (7, "1234.5".encode("utf-16-le"), 1),
        (7, "1234.56".encode("utf-16-le") + b"\x00", 1),
        (7, "1234.56".encode("utf-16-le"), 0),
        (7, b"1234.56", 1),
        (7, b"\x00\x00" + b"1234.56", 0x08),
        (7, b"\x00\x00\x00\x00" + b"1234.56", 0x04),
        (5, b"12345", 0x08),
        (5, b"12345", 0x04),
    ],
    ids=[
        "one-short",
        "decimals-cut",
        "sign-only-number",
        "one-long",
        "wide-one-short",
        "wide-odd-byte-more",
        "wide-text-flagged-narrow",
        "narrow-text-flagged-wide",
        "rich-text-flag",
        "phonetic-flag",
        "rich-text-flag-exact",
        "phonetic-flag-exact",
    ],
)
def test_a_label_whose_length_disagrees_with_its_text_refuses_the_file_before_xlrd_reads_the_sheet(
    stated: int, text: bytes, flags: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S0332 verifier round 4, V4-1 (its `one-short`, `decimals-cut`, `sign-only-number` and `one-long` cases adopted):
    a LABEL holds its cell (6 bytes) and MS-XLS's XLUnicodeString, a character count, a flag byte (bit 0: two bytes a
    character) and the characters, so 9 + n or 9 + 2 x n bytes, with no rich-text (0x08) or phonetic (0x04) flag, which
    that string does not carry. xlrd reads the stated count from the bytes it finds, so on aa0b9410 a record one byte
    short read row 1's amount 1234.56 as 1234.50 with no fault, `-1234` stated as 7 read -1234, one byte long read
    1234.5, and the flags made xlrd skip two or four bytes of the text. Refused as damaged before xlrd reads the
    sheet."""
    monkeypatch.setattr(xlrd.book.Book, "get_sheet", _never)
    assert refused(rebuilt(a_sheet(*ROWS), _amount_as_label(stated, text, flags=flags))) == DAMAGED


@pytest.mark.parametrize(
    ("length", "count"), [(6, 0), (7, 0), (8, 7)], ids=["no-count", "count-cut", "count-with-no-flag-byte"]
)
def test_a_label_too_short_for_its_count_refuses_the_file_before_xlrd_reads_the_sheet(
    length: int, count: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """V4-1: a LABEL with no whole character count, or stating characters with no flag byte (8 bytes, which only an
    empty text may be), is no record a writer makes."""

    def change(book: Book) -> None:
        at, xf = _number_at(book, 0, 1)
        _part(book)[at] = (LABEL, (struct.pack("<HHHH", 0, 1, xf, count))[:length])

    monkeypatch.setattr(xlrd.book.Book, "get_sheet", _never)
    assert refused(rebuilt(a_sheet(*ROWS), change)) == DAMAGED


@pytest.mark.parametrize("length", [6, 7], ids=["no-count", "count-cut"])
def test_a_label_cut_by_the_end_of_the_stream_refuses_the_file(length: int) -> None:
    """@regression-guard (passes on aa0b9410). V4-1: a LABEL too short for its count that is the stream's last record
    (its sheet's EOF gone) is refused as damaged: every worksheet's part is walked to its EOF before the scan, so the
    scan never reads a LABEL's count past the stream's end (why the mutant `label-short-allowed` is equivalent)."""

    def change(book: Book) -> None:
        part = _part(book)
        _, xf = _number_at(book, 0, 1)
        part[-1:] = [(LABEL, (struct.pack("<HHHH", 0, 2, xf, 0))[:length])]

    assert refused(rebuilt(a_sheet(*ROWS), change)) == DAMAGED


@pytest.mark.parametrize(
    ("stated", "text", "flags"),
    [(7, b"1234.56", 0), (7, "1234.56".encode("utf-16-le"), 1), (7, b"1234.56", 0x02)],
    ids=["narrow", "wide", "reserved-bit"],
)
def test_a_label_of_its_stated_length_reads_its_text(stated: int, text: bytes, flags: int) -> None:
    """@regression-guard (passes on aa0b9410; must-not-change for V4-1): a LABEL of exactly its stated characters,
    one or two bytes each by its flag, reads its text as the amount; a reserved bit of the flag byte, which xlrd
    ignores and which moves no byte, reads too (refusing it could refuse a writer's file for nothing)."""
    data = rebuilt(a_sheet(*ROWS), _amount_as_label(stated, text, flags=flags))
    assert amounts(data) == [(1, D("1234.56")), (2, D("250.00"))]


@pytest.mark.parametrize("body", [b"", b"\x00", b"\x01"], ids=["no-flag-byte", "narrow", "wide"])
def test_an_empty_label_reads_as_an_empty_text(body: bytes) -> None:
    """@regression-guard (passes on aa0b9410; must-not-change for V4-1): an empty LABEL, 8 bytes with no flag byte
    (xlrd reads it so) or 9 with one, gives the payee cell, given again after row 1's text, an empty text."""

    def change(book: Book) -> None:
        part = _part(book)
        part[-1:-1] = [(LABEL, struct.pack("<HHHH", 0, 2, 15, 0) + body)]

    out = outcomes(rebuilt(a_sheet(*ROWS), change))
    assert isinstance(out[0], Line), out[0]
    assert out[0].payee.text == ""
    assert isinstance(out[1], Line), out[1]
    assert out[1].payee.text == "REFUND"


@pytest.mark.parametrize("flags", [0x04, 0x08, 0x0C])
def test_an_empty_label_flagging_rich_text_or_phonetics_refuses_the_file(
    flags: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """V4-1: the flag byte of an empty LABEL is held to the same rule (its string carries no runs or phonetics)."""

    def change(book: Book) -> None:
        part = _part(book)
        part[-1:-1] = [(LABEL, struct.pack("<HHHHB", 0, 2, 15, 0, flags))]

    monkeypatch.setattr(xlrd.book.Book, "get_sheet", _never)
    assert refused(rebuilt(a_sheet(*ROWS), change)) == DAMAGED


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
    records = [(kind, record)] * (MAX_OF_A_KIND + 1)
    if kind == f.FORMAT:  # each number once (a number given twice is refused, fix round 3), the last one past them all
        records = [_format(n % MAX_OF_A_KIND, "0") for n in range(MAX_OF_A_KIND + 1)]

    def change(g: list[f.Record]) -> None:
        g[:] = [g[0], *records, *(r for r in g[1:] if r[0] != f.FORMAT)]

    flood = rebuilt(data, _globals(change))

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


@pytest.mark.parametrize("name", ["Workbook", "Book"])
def test_an_excel_95_workbook_is_refused_saying_so_before_xlrd_reads_it(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Excel 5.0/95 (BIFF5) is refused, saying so: no writer at hand makes one to test with (xlwt writes Excel 97-2003
    only; LibreOffice no longer exports Excel 95, the verifier found), so its reading could never be tested (S0332 V-5;
    the owner's refuse-first policy, IMP-0075)."""
    data = rebuilt(a_sheet(*ROWS), _first((f.BOF, struct.pack("<HHHH", 0x0500, 0x0005, 0x0DBB, 0x07CD))))
    monkeypatch.setattr(xlrd, "open_workbook", _never)
    stream = f.workbook_stream(data)
    assert refused(compound([(name, stream)])) == (
        "The file is an Excel 5.0/95 workbook, which Finzytrack does not read. Open it in a spreadsheet program and "
        "save it as XLSX, or download the bank's CSV."
    )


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


# --- what xlrd is given: the records it needs, and those checked first (S0332 fix round 3) ----------------------------

# The record kinds xlrd may read (A-import IR13 o; the module docstring): in the global part, the sheet list, the
# shared strings, the cell formats, the number formats and the epoch; in a worksheet, the cells, a text formula's
# STRING and the records xlrd's FORMULA reader accepts before it, the embedded parts' BOFs and the EOF; a CONTINUE
# goes where the record it continues goes. Every other record reaches xlrd as a kind it reads nowhere.
GLOBAL_KINDS = frozenset({f.EOF, f.BOUNDSHEET, f.SST, f.XF, f.FORMAT, f.DATEMODE})
SHEET_KINDS = frozenset(
    {f.EOF, 0x0009, 0x0209, 0x0409, 0x0809}
    | {0x0006, 0x0206, 0x0406, 0x00BD, 0x00BE, 0x00D6, 0x00FD, 0x0201, 0x0203, 0x0204, 0x0205, 0x027E}
    | {f.STRING, 0x0007, f.SHRFMLA, 0x0221, 0x0236, 0x0037, 0x0021, 0x0036}
)
NEUTRAL = 0x7FFF
_XLRD_KINDS = frozenset(
    v for k, v in vars(xlrd.biffh).items() if k.startswith("XL_") and isinstance(v, int) and v <= 0xFFFF
)


def _given_to_xlrd(monkeypatch: pytest.MonkeyPatch) -> list[bytes]:
    """The streams the reader hands xlrd, kept as it opens each."""
    given: list[bytes] = []
    real = xlrd.open_workbook

    def keep(*args: Any, **kwargs: Any) -> xlrd.Book:
        given.append(kwargs["file_contents"])
        return real(*args, **kwargs)

    monkeypatch.setattr(xlrd, "open_workbook", keep)
    return given


def test_the_kind_a_stripped_record_gets_is_one_xlrd_reads_nowhere() -> None:
    """The reader's neutral kind is no record kind xlrd 2.0.2 names, nor a BOF (xlrd's global part notes any kind
    ending in 0x09), nor 0x0000, which xlrd reads as a DIMENSIONS."""
    assert NEUTRAL not in _XLRD_KINDS
    assert NEUTRAL & 0xFF != 0x09
    assert _NEUTRAL == NEUTRAL


def _every_other_kind(allowed: frozenset[int], *also_left: int) -> list[f.Record]:
    """A record of every kind xlrd names that `allowed` does not hold (16 zero bytes each), but a BOF, an EOF, a
    CONTINUE and `also_left`; each followed by a CONTINUE of its own."""
    left = allowed | {f.EOF, f.CONTINUE, 0x0009, 0x0209, 0x0409, 0x0809, *also_left}
    out: list[f.Record] = []
    for kind in sorted(_XLRD_KINDS - left):
        out.append((kind, bytes(16)))
        out.append((f.CONTINUE, bytes(16)))
    return out


def test_no_record_of_a_kind_the_reader_does_not_need_reaches_xlrd(monkeypatch: pytest.MonkeyPatch) -> None:
    """The class of RT-1 (S0332 security red team): xlrd's handlers for records the reader never uses (defined names,
    external references, styles, drawings, notes, column widths, merged cells) were one place a crafted record made it
    allocate without limit. Every kind xlrd names, but those the reader needs, is placed in the global part and in the
    sheet (there after an embedded chart's part); none reaches xlrd as itself, a CONTINUE after one goes with it, and
    the sheet reads as without them.
    FILEPASS (refused, an encrypted workbook) and DIMENSIONS after the cells (refused, the scan's rule) are left out."""

    def change(book: Book) -> None:
        book.globals_[-1:-1] = _every_other_kind(GLOBAL_KINDS, f.FILEPASS)
        part = _part(book)
        part[-1:-1] = [*_embedded(0x0809), *_every_other_kind(SHEET_KINDS, 0x0000, f.DIMENSIONS)]

    given = _given_to_xlrd(monkeypatch)
    data = rebuilt(a_sheet(*ROWS), change)
    assert amounts(data) == [(1, D("-1.50")), (2, D("250.00"))]
    seen = f.split(given[-1])
    for allowed, part in ((GLOBAL_KINDS | {f.BOF}, seen.globals_), (SHEET_KINDS, seen.sheets[0])):
        kinds = [kind for kind, _ in part]
        assert set(kinds) <= allowed | {f.CONTINUE, NEUTRAL}, sorted(set(kinds) - allowed)
        for before, kind in itertools.pairwise(kinds):
            assert kind != f.CONTINUE or before in allowed | {f.CONTINUE}, (hex(before), hex(kind))
    sent = f.split(f.workbook_stream(data))
    assert {kind for kind, _ in sent.globals_} - GLOBAL_KINDS  # the file did hold them


def test_a_continue_record_goes_where_the_record_it_continues_goes(monkeypatch: pytest.MonkeyPatch) -> None:
    """The shared strings' CONTINUE records reach xlrd (a table over 8,224 bytes is split, Excel's way); a defined
    name's CONTINUE does not."""
    strings = [f"PAYEE {k:05d} " + "Z" * 40 for k in range(400)]  # some 22 KB: two CONTINUE records

    def change(book: Book) -> None:
        f.with_sst(book, f.sst([f.Shared(s) for s in [*f.shared_strings(book), *strings]]))
        book.globals_[-1:-1] = [f.name("N", b"\x1e\x01\x00"), (f.CONTINUE, bytes(8))]

    given = _given_to_xlrd(monkeypatch)
    data = rebuilt(a_sheet(*ROWS), change)
    assert amounts(data) == [(1, D("-1.50")), (2, D("250.00"))]
    kinds = [kind for kind, _ in f.split(given[-1]).globals_]
    at = kinds.index(f.SST)
    assert kinds[at + 1 : at + 3] == [f.CONTINUE, f.CONTINUE]
    assert kinds[-3:] == [NEUTRAL, NEUTRAL, f.EOF]


def _names_built_from_names() -> bytes:
    """RT-1's shape (S0332 security red team): three defined names, each built from the one before."""
    text = b"\x17" + bytes([255, 0]) + b"x" * 255

    def chain(index: int) -> bytes:
        ref = b"\x23" + struct.pack("<HH", index, 0)  # tName
        return ref + (ref + b"\x08") * 1_359  # tConcat

    def change(book: Book) -> None:
        book.globals_[-1:-1] = [f.name("A", text), f.name("B", chain(1)), f.name("C", chain(2))]

    return rebuilt(a_sheet(*ROWS), change)


def test_defined_names_never_reach_xlrd_so_names_built_from_names_cost_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """RT-1 (S0332 security red team, High): the reader never uses a defined name, so xlrd never sees one; the file
    reads at once, in bounded memory."""

    def never(*args: object, **kwargs: object) -> None:
        del args, kwargs
        pytest.fail("xlrd read a defined name")

    monkeypatch.setattr(xlrd.book.Book, "handle_name", never)
    monkeypatch.setattr(xlrd.book, "evaluate_name_formula", never)
    data = _names_built_from_names()
    started = time.monotonic()
    tracemalloc.start()
    try:
        read = amounts(data)
        _, top = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert read == [(1, D("-1.50")), (2, D("250.00"))]
    assert time.monotonic() - started < 2
    assert top < 32 * 2**20


def _sst_of(records: list[f.Record]) -> bytes:
    return rebuilt(a_sheet(*ROWS), lambda book: f.with_sst(book, records))


def _sst_record(count: int, body: bytes) -> list[f.Record]:
    return [(f.SST, struct.pack("<ii", count, count) + body)]


# RT-2's shape (S0332 security red team): a count far past the bytes, one string with a negative phonetic size
_REWIND_PLAIN = struct.pack("<HBi", 0, 0x04, -7)
_REWIND_RICH = struct.pack("<HBHi", 0, 0x0C, 1, -13) + struct.pack("<HH", 0, 0)


@pytest.mark.parametrize("body", [_REWIND_PLAIN, _REWIND_RICH], ids=["plain", "rich"])
def test_a_shared_string_that_steps_back_is_refused_at_once_before_xlrd_reads_it(
    body: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RT-2 (S0332 security red team, High): the reader walks the shared strings first, forward only, and refuses
    this 3.5 KB file at once."""
    monkeypatch.setattr(xlrd, "open_workbook", _never)
    data = _sst_of(_sst_record(2**31 - 1, body))
    assert len(data) < 4_096
    started = time.monotonic()
    assert refused(data) == DAMAGED
    assert time.monotonic() - started < 1


def _string(text: bytes, options: int = 0) -> bytes:
    return struct.pack("<HB", len(text), options) + text


@pytest.mark.parametrize(
    "records",
    [
        [(f.SST, bytes(4))],
        _sst_record(-1, _string(b"TEA")),
        _sst_record(3, _string(b"TEA") + _string(b"REFUND")),
        _sst_record(1, struct.pack("<HB", 10, 0) + b"TEA"),
        _sst_record(1, struct.pack("<HBH", 3, 0x08, 2) + b"TEA" + struct.pack("<HH", 0, 0)),
        _sst_record(1, struct.pack("<HBi", 3, 0x04, 9) + b"TEA" + bytes(4)),
        [*_sst_record(1, struct.pack("<HBi", 3, 0x04, 30) + b"TEA" + bytes(4)), (f.CONTINUE, bytes(8))],
        _sst_record(1, struct.pack("<HB", 6, 0) + b"REF"),
        [*_sst_record(1, struct.pack("<HB", 6, 0) + b"REF"), (f.CONTINUE, b"")],
        [*_sst_record(1, struct.pack("<HBH", 3, 0x08, 1) + b"TEA" + b"\x00\x00"), (f.CONTINUE, b"\x00\x00")],
        _sst_record(1, struct.pack("<HBi", 0, 0x04, -7)),
        _sst_record(1, struct.pack("<H", 3)),
        [*_sst_record(1, _string(b"TEA")), *_sst_record(1, _string(b"TEA"))],
    ],
    ids=[
        "count-cut",
        "count-negative",
        "count-past-the-strings",
        "characters-past-the-bytes",
        "runs-past-the-bytes",
        "phonetic-past-the-bytes",
        "phonetic-past-the-next-record",
        "a-string-continued-into-nothing",
        "a-string-continued-into-an-empty-record",
        "a-run-split-across-records",
        "phonetic-negative-once",
        "header-cut",
        "two-tables",
    ],
)
def test_shared_strings_that_do_not_fit_their_bytes_are_refused_before_xlrd_reads_them(
    records: list[f.Record], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The stated count, each string's characters, runs and phonetic block must lie inside the table's bytes, read
    forward as xlrd reads them; a second table is a fact stated twice (as an XLSX's, R7-1)."""
    monkeypatch.setattr(xlrd, "open_workbook", _never)
    assert refused(_sst_of(records)) == DAMAGED


def test_shared_strings_with_runs_phonetics_and_continue_records_read() -> None:
    """@regression-guard (passes on 230c1acc; holds the walk to what a writer makes): a table split over CONTINUE
    records, a string's characters continued after an option byte (in one byte a character and in two), runs between
    records, a phonetic block across a record's end, reads as its texts."""
    texts = ["02-03-2026", "TEA ÜBER", "03-03-2026", "REFUND"]
    shared = [
        f.Shared(texts[0], runs=3),
        f.Shared(texts[1], phonetic=bytes(23)),
        f.Shared(texts[2]),
        f.Shared(texts[3], runs=2, phonetic=bytes(9)),
        f.Shared("दिल्ली " * 9),
    ]
    data = _sst_of(f.sst(shared, limit=17))
    assert [(o.row, o.payee.text) for o in outcomes(data) if isinstance(o, Line)] == [(1, "TEA ÜBER"), (2, "REFUND")]


_SHARED = st.builds(
    f.Shared,
    st.text(st.characters(codec="utf-8", exclude_categories=("Cs",), max_codepoint=0xFFFF), max_size=12),
    st.integers(min_value=0, max_value=3),
    st.binary(max_size=12),
)


@settings(max_examples=300, deadline=None)
@given(st.lists(_SHARED, max_size=8), st.integers(min_value=17, max_value=60))
def test_the_walk_takes_a_table_a_writer_makes_exactly_when_xlrd_reads_it(shared: list[f.Shared], limit: int) -> None:
    """A table split as Excel splits one (`old_xls_files.sst`, records of 17 to 60 bytes so every split occurs):
    the walk takes it exactly when xlrd reads it, and then xlrd reads its texts. (xlrd cannot read some splits a
    writer could make, such as a phonetic block that crosses into a record and ends at its end: it moves to the
    next record only once a string, so it then reads the next string past its record; the walk refuses those too.)"""
    records = f.sst(shared, limit=limit)
    datas = [data for _, data in records]
    try:
        _shared_strings([memoryview(d) for d in datas])
        taken = True
    except UnreadableFile:
        taken = False
    try:
        strings, _ = xlrd.book.unpack_SST_table(datas, len(shared))
    except (struct.error, IndexError, AssertionError):
        assert not taken
        return
    assert taken
    assert strings == [s.text for s in shared]


@settings(max_examples=300, deadline=None)
@given(
    st.lists(_SHARED, max_size=6),
    st.integers(min_value=17, max_value=60),
    st.integers(min_value=-3, max_value=3),
    st.lists(st.tuples(st.integers(min_value=0), st.integers(min_value=0, max_value=255)), max_size=4),
)
def test_a_table_the_walk_takes_is_one_xlrd_reads_forward_to_its_stated_count(
    shared: list[f.Shared], limit: int, more: int, damage: list[tuple[int, int]]
) -> None:
    """Whatever the bytes, a table the walk takes makes xlrd read exactly the stated count of strings, each after
    the last, raising nothing but a text it cannot decode."""
    records = f.sst(shared, limit=limit, count=max(len(shared) + more, -1))
    datas = [bytearray(data) for _, data in records]
    for where, value in damage:
        piece = datas[where % len(datas)]
        if piece:
            piece[(where // len(datas)) % len(piece)] = value
    views = [bytes(d) for d in datas]
    try:
        _shared_strings([memoryview(v) for v in views])
    except UnreadableFile:
        return
    count = struct.unpack_from("<i", views[0], 4)[0]
    try:
        strings, _ = xlrd.book.unpack_SST_table(views, count)
    except UnicodeDecodeError:
        return
    assert len(strings) == count


@pytest.mark.parametrize("where", ["globals", "sheet"])
def test_a_record_longer_than_the_format_allows_is_refused_before_xlrd_reads_it(
    where: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RT-3 (S0332 security red team): MS-XLS caps a record's data at 8,224 bytes; a longer one (up to 65,535) fed
    xlrd's quadratic format heuristic. One byte more is refused before xlrd opens the book or loads the sheet; 8,224
    reads."""
    record = (0x00EB, bytes(f.MAX_RECORD + 1))  # a drawing group, which the reader never needs

    def change(size: int) -> Change:
        def inner(book: Book) -> None:
            part = book.globals_ if where == "globals" else _part(book)
            part.insert(len(part) - 1, (record[0], bytes(size)))

        return inner

    assert amounts(rebuilt(a_sheet(*ROWS), change(f.MAX_RECORD))) == [(1, D("-1.50")), (2, D("250.00"))]
    monkeypatch.setattr(xlrd.book.Book, "get_sheet", _never)
    if where == "globals":
        monkeypatch.setattr(xlrd, "open_workbook", _never)
    assert refused(rebuilt(a_sheet(*ROWS), change(f.MAX_RECORD + 1))) == DAMAGED


def _first_format_number(records: list[f.Record]) -> int:
    """The number of the first format the global part writes (xlwt writes 164, General)."""
    return next(struct.unpack_from("<H", data)[0] for kind, data in records if kind == f.FORMAT)


def _format(number: int, code: str) -> f.Record:
    encoded = code.encode("latin-1")
    return f.FORMAT, struct.pack("<HHB", number, len(encoded), 0) + encoded


def test_a_number_format_over_255_characters_is_refused_before_xlrd_reads_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """RT-3: xlrd guesses a date format from every format's text with a quadratic pattern, used by a cell or not; a
    format longer than Excel's 255 characters is refused first, with the XLSX reader's reason; 255 reads."""
    longest = rebuilt(a_sheet(*ROWS), _globals(lambda g: g.insert(len(g) - 1, _format(300, "[" * 255))))
    assert amounts(longest) == [(1, D("-1.50")), (2, D("250.00"))]
    monkeypatch.setattr(xlrd, "open_workbook", _never)
    longer = rebuilt(a_sheet(*ROWS), _globals(lambda g: g.insert(len(g) - 1, _format(300, "[" * 256))))
    assert refused(longer) == "The file is not a valid spreadsheet: a number format is longer than 255 characters."


@pytest.mark.parametrize(
    "change",
    [
        _globals(lambda g: g.insert(len(g) - 1, (f.DATEMODE, struct.pack("<H", 1)))),
        _globals(lambda g: g.insert(len(g) - 1, (f.DATEMODE, struct.pack("<H", 0)))),
        _globals(lambda g: g.insert(len(g) - 1, _format(_first_format_number(g), "0.000"))),
    ],
    ids=["epoch-twice-differing", "epoch-twice-alike", "format-number-twice"],
)
def test_a_fact_the_global_part_states_twice_is_refused_before_xlrd_reads_it(
    change: Change, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RT-4 (S0332 security red team): xlrd keeps the last epoch and the last format of a number, so a second one
    moves every date four years or changes an amount's scale; which one Excel takes is not stated, so the file is
    refused, as an XLSX's second `workbookPr` or a number format id given twice is (R5-2, R7-1)."""
    data = rebuilt(a_sheet(*ROWS), change)
    monkeypatch.setattr(xlrd, "open_workbook", _never)
    assert refused(data) == DAMAGED


def test_two_worksheets_sharing_their_records_refuse_the_file() -> None:
    """Every worksheet's part is rewritten for xlrd once, so parts may not overlap one another or the global part:
    a second worksheet listed at the first one's place, or inside it, is no workbook a writer makes."""
    first = Sheet("First", [["02-03-2026", "-1.00"]])
    second = Sheet("Second", [["03-03-2026", "-2.00"]])
    stream = f.workbook_stream(xls(first, second))
    book = f.split(stream)
    places = [at for at, (kind, _) in enumerate(book.globals_) if kind == f.BOUNDSHEET]
    first_offset = struct.unpack_from("<I", book.globals_[places[0]][1])[0]
    for offset in (first_offset, first_offset + 20, 0):
        parts = list(book.globals_)
        kind, data = parts[places[1]]
        parts[places[1]] = (kind, struct.pack("<I", offset) + data[4:])
        moved = f.biff(parts) + stream[len(f.biff(book.globals_)) :]
        assert refused(compound([("Workbook", moved)])) == DAMAGED, offset


def test_worksheets_laid_out_in_another_order_than_listed_read() -> None:
    """@regression-guard (passes on 230c1acc; the parts are taken in the order they lie, not as listed): a workbook
    whose second sheet's part comes first in the stream reads each sheet."""
    first = Sheet("First", [["02-03-2026", "-1.00"]])
    second = Sheet("Second", [["03-03-2026", "-2.00"]])
    book = f.split(f.workbook_stream(xls(first, second)))
    head = f.biff(book.globals_)
    a, b = (f.biff(part) for part in book.sheets)
    places = [at for at, (kind, _) in enumerate(book.globals_) if kind == f.BOUNDSHEET]
    parts = list(book.globals_)
    for place, offset in zip(places, (len(head) + len(b), len(head)), strict=True):
        kind, data = parts[place]
        parts[place] = (kind, struct.pack("<I", offset) + data[4:])
    swapped = compound([("Workbook", f.biff(parts) + b + a)])
    assert amounts(swapped) == [(1, D("-1.00"))]
    assert amounts(swapped, rule(_base(), sheet_name="Second")) == [(1, D("-2.00"))]


def test_a_text_formula_followed_by_a_shared_formula_reads_its_text() -> None:
    """@regression-guard (passes on 230c1acc; the allow-list keeps what xlrd's FORMULA reader takes next): Excel
    writes a shared formula's SHRFMLA between a text formula and its STRING; xlrd refuses any other record there."""

    def change(book: Book) -> None:
        part = _part(book)
        _, xf = _number_at(book, 0, 1)
        text_result = struct.pack("<HHH", 0, 2, xf) + b"\x00" + bytes(5) + b"\xff\xff" + struct.pack("<HI", 8, 0)
        tokens = b"\x1e\x01\x00"
        part[len(part) - 1 : len(part) - 1] = [
            (f.FORMULA, text_result + struct.pack("<H", len(tokens)) + tokens),
            (f.SHRFMLA, struct.pack("<HHBBxBH", 0, 0, 2, 2, 1, len(tokens)) + tokens),
            (f.STRING, struct.pack("<HB", 5, 0) + b"SHOPS"),
        ]

    data = rebuilt(a_sheet(["02-03-2026", Fmt(-1.5, "0.00")]), change)
    assert [o.payee.text for o in outcomes(data) if isinstance(o, Line)] == ["SHOPS"]


_TOKENS = b"\x1e\x01\x00"  # tInt 1


@pytest.mark.parametrize(
    ("between", "string"),
    [
        ((0x0221, struct.pack("<HHBBBxxxxxH", 0, 0, 2, 2, 0, len(_TOKENS)) + _TOKENS), f.STRING),
        ((0x0236, bytes(16)), f.STRING),
        ((0x0037, bytes(16)), f.STRING),
        ((0x0021, bytes(16)), f.STRING),
        ((0x0036, bytes(16)), f.STRING),
        (None, 0x0007),
    ],
    ids=["ARRAY", "TABLEOP", "TABLEOP2", "ARRAY2", "TABLEOP-biff2", "STRING-biff2"],
)
def test_a_text_formula_with_what_xlrds_formula_reader_takes_reads_its_text(
    between: f.Record | None, string: int
) -> None:
    """@regression-guard (passes on 07293c04; kills the verifier's mutants that strip ARRAY or TABLEOP, S0332 verifier
    round 3, V3-2; its probe for ARRAY adopted, the other kinds added): between a text formula and
    its STRING xlrd's FORMULA reader takes an ARRAY or a TABLEOP of any of its codes (an array or a data-table
    formula), and the STRING under either of its codes; it refuses any other record there. So the allow-list keeps
    each of them: stripping one would refuse a real file (kills the mutants that strip ARRAY or TABLEOP)."""

    def change(book: Book) -> None:
        part = _part(book)
        _, xf = _number_at(book, 0, 1)
        text_result = struct.pack("<HHH", 0, 2, xf) + b"\x00" + bytes(5) + b"\xff\xff" + struct.pack("<HI", 0, 0)
        records = [(f.FORMULA, text_result + struct.pack("<H", len(_TOKENS)) + _TOKENS)]
        records += [between] if between else []
        records += [(string, struct.pack("<HB", 5, 0) + b"SHOPS")]
        part[-1:-1] = records

    data = rebuilt(a_sheet(["02-03-2026", Fmt(-1.5, "0.00")]), change)
    assert [o.payee.text for o in outcomes(data) if isinstance(o, Line)] == ["SHOPS"]


def test_an_rstring_cell_reads_its_text() -> None:
    """@regression-guard (passes on 07293c04; S0332 verifier round 3, V3-2, adopted from its probe): RSTRING is a
    cell record (a text with rich-text runs) the scan counts as a cell; the allow-list keeps it (kills the mutant that
    strips it: xlrd would then never build the cell, and the payee would be dropped silently)."""

    def change(book: Book) -> None:
        text = b"RICH PAYEE"
        body = struct.pack("<HHHHB", 0, 2, 15, len(text), 0) + text + struct.pack("<HHH", 1, 0, 0)
        part = _part(book)
        part[-1:-1] = [(0x00D6, body)]

    data = rebuilt(a_sheet(["02-03-2026", Fmt(-1.5, "0.00")]), change)
    assert [o.payee.text for o in outcomes(data) if isinstance(o, Line)] == ["RICH PAYEE"]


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
        Breaks(kinds={0: 1}),  # the first entry not a root (S0332 V-6)
        Breaks(extra=[("Other", 3)]),  # a tree entry neither a storage nor a stream
        Breaks(extra=[("Other", 5)]),  # a second root in the tree
        Breaks(extra=[("Other", 2)], name_lengths={2: 66}),  # a name past 64 bytes
        Breaks(extra=[("Other", 2)], name_lengths={2: 0}),  # no name
        Breaks(extra=[("Other", 2)], name_lengths={2: 13}),  # an odd length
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
        "root-not-root",
        "tree-kind-3",
        "tree-kind-root",
        "name-too-long",
        "name-empty",
        "name-odd",
    ],
)
def test_a_damaged_compound_file_is_refused_quoting_nothing(breaks: Breaks) -> None:
    """The cases from `root-not-root` on are @regression-guard (pass on afb53f3b; they kill the verifier's mutants
    `root-not-root`, `tree-kind-any` and `name-len-any`, S0332 V-6)."""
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


@pytest.mark.parametrize("cut", [1, 100, 511])
def test_a_sector_table_cut_short_by_the_files_end_is_refused_never_a_struct_error(cut: int) -> None:
    """@regression-guard (passes on afb53f3b; kills the verifier's mutant `take-no-len`, S0332 V-6): the writer puts
    the sector table last, so a file ending inside it leaves a part sector, which refuses the file as damaged, never
    escapes as a `struct.error` (EP-13)."""
    data = compound([("Workbook", _stream())])
    assert refused(data[:-cut]) == DAMAGED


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

    for name in ("number_held", "builtin_formats", "_scan", "_shared_strings", "_for_xlrd"):
        with monkeypatch.context() as patch:
            patch.setattr(old_xls, name, bug)
            with pytest.raises(TypeError, match="a bug"):
                outcomes(a_sheet(*ROWS))


def test_a_number_is_read_from_the_double_at_excels_15_significant_digits() -> None:
    """0.1 + 0.2 is stored as 0.30000000000000004; Excel shows (and XLSX writes) 0.3."""
    assert amounts(a_sheet(["02-03-2026", 0.1 + 0.2])) == [(1, D("0.30"))]
    assert amounts(a_sheet(["02-03-2026", math.ldexp(1, 60)])) == [(1, D("1.15292150460685E+18"))]


def test_a_sheet_of_one_cell_a_row_in_its_last_column_costs_at_most_16_bytes_a_cell() -> None:
    """@regression-guard (passes on afb53f3b; a bound IR13 o states): xlrd's rows are as wide as each row's last
    cell, so one number a row in column IV costs 256 cells a row. The bound held here is per cell, not per file: a
    crafted sheet of one 10-byte record a row costs about 300 times its file (S0332 V-1, V2-2; IR13 o), and the
    format's 65,536 rows of 256 columns cap it at about 210 MB; measured here on 8,192 rows: at most 16 bytes a cell
    (25 MiB measured)."""
    rows = 8_192
    book = xlwt.Workbook()
    ws = book.add_sheet("S")
    for r in range(rows):
        ws.write(r, 255, 1)
    out = io.BytesIO()
    book.save(out)
    data = out.getvalue()
    r = rule(_base(), columns={"date": 1, "amount": 2, "payee": 256}, column_count=256)
    tracemalloc.start()
    try:
        read = outcomes(data, r)
        _, top = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert len(read) == rows
    assert top < rows * 256 * 16


def _dense(rows: int, cells: str) -> bytes:
    """A sheet of `rows` full rows (256 cells each) after the two of `ROWS`: numbers in one MULRK record a row, a
    two-letter text of its own a cell (LABEL), or the one shared string `X`, plain or with a rich-text run, a cell
    (LABELSST)."""

    def change(book: Book) -> None:
        if cells == "numbers":
            run = b"".join(struct.pack("<HI", 15, ((c + 1) << 2) | 2) for c in range(256))
            dense = [(0x00BD, struct.pack("<HH", r, 0) + run + struct.pack("<H", 255)) for r in range(2, 2 + rows)]
        elif cells == "own-texts":
            dense = [
                (0x0204, struct.pack("<HHHHB", r, c, 15, 2, 0) + bytes([65 + r % 26, 65 + c % 26]))
                for r in range(2, 2 + rows)
                for c in range(256)
            ]
        else:
            strings = f.shared_strings(book)
            runs = 1 if cells == "rich-shared-text" else 0
            f.with_sst(book, f.sst([*(f.Shared(s) for s in strings), f.Shared("X", runs=runs)]))
            dense = [f.label_sst(r, c, 15, len(strings)) for r in range(2, 2 + rows) for c in range(256)]
        part = _part(book)
        part[-1:-1] = dense

    return rebuilt(a_sheet(*ROWS), change)


@pytest.mark.parametrize(
    ("cells", "per_cell"),
    [("numbers", 64), ("plain-shared-text", 64), ("rich-shared-text", 64), ("own-texts", 96)],
)
def test_a_dense_sheet_costs_a_bounded_number_of_bytes_a_cell(cells: str, per_cell: int) -> None:
    """S0332 verifier round 3, V3-1 (IR13 o states the bound): a full sheet costs xlrd about 50 bytes a number cell
    (measured 49 to 51, the reader's copies of the file included) and about 90 bytes a short text of its own (87), so
    the format's 65,536 rows of 256 columns cost about 800 MiB of numbers, about 1.4 GiB of short texts: up to about
    8 times the file. A shared string's rich-text runs cost a cell nothing more: xlrd kept a map entry for each such
    cell under `formatting_info` (about 200 bytes; 14 times the file), which the reader never reads, so the book's
    map is emptied before the sheet is read (`old_xls.xls_sheet`). Measured here on 256 full rows, one pass over them;
    "rich-shared-text" failed on 07293c04, the other three are @regression-guard (they hold the stated bound)."""
    rows = 256
    data = _dense(rows, cells)
    tracemalloc.start()
    try:
        _, read = old_xls.xls_sheet(data, RULE)
        count = sum(len(row_cells) for _, row_cells in read())
        _, top = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert count == rows * 256 + 6
    assert top < count * per_cell


def _formula_cells(count: int, *, wide: bool, uncalced: bool) -> bytes:
    """The red team's formula shapes (RT2-2, `p4_formula_set.py`): `count` FORMULA cells after the two rows of `ROWS`,
    256 a row (`inside`), or 65,536 a row, past the sheet's 256 columns (`wide`); with `UNCALCED` when asked."""

    def change(book: Book) -> None:
        part = _part(book)
        width = 65_536 if wide else 256
        part[-1:-1] = [f.formula(2 + k // width, k % width, 15, k + 0.5) for k in range(count)]
        if uncalced:
            part.insert(1, (f.UNCALCED, b"\x00\x00"))

    return rebuilt(a_sheet(*ROWS), change)


@pytest.mark.parametrize("uncalced", [True, False], ids=["recalculation-asked", "not-asked"])
def test_a_sheet_of_formula_cells_costs_a_bounded_number_of_bytes_a_cell(*, uncalced: bool) -> None:
    """S0332 security red team run 2, RT2-2 (its `inside` shape): the scan noted every formula cell in a set, about
    175 bytes a cell (8.8 times the file) whether or not the sheet asked for its formulas to be calculated again; it
    now notes them in a map of a bit a cell (at most 2 MiB, the sheet's 65,536 rows of 256 columns), kept only when
    asked. A formula cell then costs about 96 bytes, the copies of its 30-byte record included (about 3.3 times the
    file; IR13 o). Measured here on 256 full rows: failed on 1a627ef8 (214 bytes a cell)."""
    rows = 256
    data = _formula_cells(rows * 256, wide=False, uncalced=uncalced)
    tracemalloc.start()
    try:
        _, read = old_xls.xls_sheet(data, RULE)
        count = sum(len(row_cells) for _, row_cells in read())
        _, top = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert count == rows * 256 + 6
    assert top < count * 112


def test_formula_cells_past_the_last_column_are_refused_at_the_first_before_the_sheet_costs_anything() -> None:
    """RT2-2 (its `wide` shape): 65,536 FORMULA cells a row past the sheet's 256 columns cost the scan's set about 175
    bytes each before xlrd refused them; the scan now refuses the first one, so the read costs no more than the file's
    copies (measured 3.0 times the file; failed on 1a627ef8 at 8.2 times)."""
    data = _formula_cells(65_536, wide=True, uncalced=True)
    tracemalloc.start()
    try:
        assert refused(data) == DAMAGED
        _, top = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert top < 6 * len(data)


def test_texts_with_their_own_rich_text_runs_cost_at_most_40_times_their_file() -> None:
    """@regression-guard (passes on 07293c04; a bound IR13 o states, S0332 fix round 4): an RSTRING cell (a text with
    rich-text runs in its own record) keeps its runs in xlrd's sheet-level map, which the reader cannot empty before
    the sheet is read; about 34 times the record (measured: 2 MB of RSTRING records of 2,000 runs each at 67 MB).
    Below the 300 times of a sheet of padding. Measured here on 64 such records."""
    runs = 2_000
    body = b"".join(struct.pack("<HH", k % 300 + 300, 300) for k in range(runs))

    def change(book: Book) -> None:
        part = _part(book)
        head = struct.pack("<HHB", 15, 1, 0) + b"A" + struct.pack("<H", runs)
        part[-1:-1] = [(0x00D6, struct.pack("<HH", r, 0) + head + body) for r in range(2, 66)]

    data = rebuilt(a_sheet(*ROWS), change)
    tracemalloc.start()
    try:
        _, read = old_xls.xls_sheet(data, RULE)
        count = sum(len(row_cells) for _, row_cells in read())
        _, top = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert count == 64 + 6
    assert top < 40 * len(data)
