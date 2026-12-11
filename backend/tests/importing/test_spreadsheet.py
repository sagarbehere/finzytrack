"""XLS and XLSX statements read with a rule through the tabular reader (`app.importing.adapters.spreadsheet`;
A-import slice I2, B.2 "Readers", B.6, B.3's security row, T9; CAP-IMP-XLS; S0296).

The reader opens XLSX with openpyxl in read-only mode (rows streamed, XML through defusedxml) after the zip-bomb guard
reads the archive's directory (the old binary XLS waits for BL-0512); it hands the sheet's rows to the same reader as
CSV (`read_rows`, `grid_rows`), so every bucket rule of I1 holds for sheets. Every file here is invented and built by
`tests/importing/sheets.py`.
"""

from __future__ import annotations

import io
import random
import warnings
import xml.etree.ElementTree
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import defusedxml.ElementTree
import openpyxl
import openpyxl.reader.strings
import openpyxl.worksheet._reader
import openpyxl.xml.functions
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from openpyxl.worksheet._reader import WorkSheetParser

from app.domain.text import UntrustedText
from app.importing.adapters import spreadsheet
from app.importing.adapters.spreadsheet import (
    EXPANSION_RATIO,
    NOT_A_SPREADSHEET,
    OLD_XLS,
    expands_too_far,
    open_spreadsheet,
)
from app.importing.core.buckets import (
    Line,
    NotTransaction,
    NotTransactionWhy,
    Rejected,
    RowOutcome,
    UnreadableFile,
    tally,
)
from app.importing.core.tabular import ColumnsNotConfirmed, read_rows
from app.importing.rules.model import RuleRead, TabularRule, read_rule
from tests.importing import sheets
from tests.importing.sheets import Fmt, Sheet, xlsx

pytestmark = pytest.mark.cap("CAP-IMP-XLS")


def rule(base: dict[str, object], **changes: object) -> TabularRule:
    read = read_rule({**base, **changes})
    assert isinstance(read, RuleRead), read
    return read.rule


def outcomes(data: bytes, r: TabularRule) -> list[RowOutcome]:
    result = read_rows(open_spreadsheet(io.BytesIO(data), r), r)
    assert not isinstance(result, ColumnsNotConfirmed), result
    out = list(result)
    tally(out)  # rows numbered 1..n, every row in one bucket
    return out


def lines(data: bytes, r: TabularRule) -> list[tuple[int, date, Decimal, str, str]]:
    return [(o.row, o.date, o.amount, o.payee.text, o.memo.text) for o in outcomes(data, r) if isinstance(o, Line)]


def _read_all(data: bytes, r: TabularRule) -> None:
    result = read_rows(open_spreadsheet(io.BytesIO(data), r), r)
    if not isinstance(result, ColumnsNotConfirmed):
        list(result)


def refused(data: bytes, r: TabularRule | None = None) -> str:
    with pytest.raises(UnreadableFile) as raised:
        _read_all(data, r or MINIMAL)
    return raised.value.message


MINIMAL = rule({"name": "Minimal", "columns": {"date": 1, "amount": 2}, "column_count": 2})


# --- the v0.3 seed layouts --------------------------------------------------------------------------------------------

D = Decimal
SEEDS: list[tuple[str, dict[str, object], list[Sheet], int, list[tuple[int, date, Decimal, str, str]]]] = [
    (
        "axis-nre",
        sheets.AXIS_NRE_RULE,
        [sheets.AXIS_NRE],
        7,
        [
            (18, date(2026, 3, 2), D("-12000.00"), "CHQ PAID HOUSE PAINTER", "000101"),
            (19, date(2026, 3, 3), D("150000.00"), "INWARD REMITTANCE", ""),
            (20, date(2026, 3, 4), D("-59.00"), "BANK CHARGES", ""),
            (21, date(2026, 3, 5), D("-42.50"), "UPI/P2M/REF0002/TEA STALL", ""),
        ],
    ),
    (
        "axis-nro",
        sheets.AXIS_NRO_RULE,
        [sheets.AXIS_NRO_COVER, sheets.AXIS_NRO],
        7,
        [
            (19, date(2026, 3, 2), D("-420.00"), "UPI/P2M/REF0001/CORNER BAKERY", ""),
            (20, date(2026, 3, 4), D("85000.00"), "NEFT/SALARY NORTHWIND", ""),
            (21, date(2026, 3, 6), D("-25000.00"), "IMPS/P2A/RENT", ""),
            (22, date(2026, 3, 7), D("312.40"), "INT.CREDIT", ""),
        ],
    ),
    (
        "icici-current",
        sheets.ICICI_CURRENT_RULE,
        [sheets.ICICI_CURRENT],
        10,
        [
            (18, date(2026, 3, 2), D("125000.00"), "NEFT-NORTHWIND", "C0001"),
            (19, date(2026, 3, 5), D("-18000.00"), "GST PAYMENT", ""),
            (20, date(2026, 3, 9), D("-40000.50"), "OFFICE RENT", ""),
        ],
    ),
    (
        "icici-savings",
        sheets.ICICI_SAVINGS_RULE,
        [sheets.ICICI_SAVINGS],
        9,
        [
            (14, date(2026, 3, 2), D("-2000"), "ATM WDL", ""),
            (15, date(2026, 3, 3), D("91000.75"), "SALARY", ""),
            (16, date(2026, 3, 8), D("-1234.56"), "ELECTRICITY", ""),
        ],
    ),
]


@pytest.mark.parametrize(("name", "base", "book", "columns", "expected"), SEEDS, ids=[s[0] for s in SEEDS])
def test_a_v03_seed_layout_reads_its_lines(
    name: str,
    base: dict[str, object],
    book: list[Sheet],
    columns: int,
    expected: list[tuple[int, date, Decimal, str, str]],
) -> None:
    del name
    data = xlsx(*book)
    r = rule(base, column_count=columns)
    out = outcomes(data, r)
    assert lines(data, r) == expected
    assert not [o for o in out if isinstance(o, Rejected)]
    skipped = [
        o
        for o in out
        if isinstance(o, NotTransaction) and o.why in (NotTransactionWhy.HEADER, NotTransactionWhy.FOOTER)
    ]
    assert len(skipped) == int(str(base["skip_lines_start"])) + int(str(base["skip_lines_end"]))


def test_a_rule_without_a_column_count_gets_the_title_rows_count_to_confirm() -> None:
    data = xlsx(sheets.AXIS_NRE)
    r = rule(sheets.AXIS_NRE_RULE)
    result = read_rows(open_spreadsheet(io.BytesIO(data), r), r)
    assert isinstance(result, ColumnsNotConfirmed)
    assert result.proposal == 7
    assert result.title_row == 17
    assert result.titles[1] == UntrustedText("Col 2")


# --- which sheet ------------------------------------------------------------------------------------------------------


def test_the_sheet_is_chosen_by_index_or_by_name() -> None:
    first = Sheet("First", [["Date", "Amount"], ["02-03-2026", "-1.00"]])
    second = Sheet("Second", [["Date", "Amount"], ["03-03-2026", "-2.00"]])
    data = xlsx(first, second)
    base: dict[str, object] = {"name": "Two", "columns": {"date": 1, "amount": 2}, "column_count": 2}
    base |= {"skip_lines_start": 1, "date_format": "%d-%m-%Y"}
    assert [ln[2] for ln in lines(data, rule(base))] == [D("-1.00")]
    assert [ln[2] for ln in lines(data, rule(base, sheet_index=1))] == [D("-2.00")]
    assert [ln[2] for ln in lines(data, rule(base, sheet_name="Second"))] == [D("-2.00")]


def test_a_sheet_the_file_does_not_have_makes_it_unreadable_naming_the_rules_sheet() -> None:
    data = xlsx(Sheet("Only", [["x"]]))
    assert refused(data, rule({"name": "N", "columns": {"date": 1, "amount": 2}, "sheet_name": "Statement"})) == (
        'The spreadsheet has no sheet named "Statement".'
    )
    message = refused(data, rule({"name": "N", "columns": {"date": 1, "amount": 2}, "sheet_index": 1}))
    assert "sheet_index 1" in message
    assert "Only" not in message


# --- files that are not spreadsheets -------------------------------------------------------------------------------

DAMAGED = "The file is not a spreadsheet Finzytrack can read: it is damaged, protected, or uses parts it does not read."
NOT_VALID = (
    "The file is not a valid spreadsheet: a row or a column lies beyond the last a spreadsheet has, or a cell holds "
    "more than 32,767 characters."
)


@pytest.mark.parametrize(
    "data",
    [
        b"<html><body><table><tr><td>02-03-2026</td><td>-12.50</td></tr></table></body></html>",
        b"Date\tAmount\n02-03-2026\t-12.50\n",
        b"Date,Amount\n02-03-2026,-12.50\n",
        b"",
        random.Random(7).randbytes(4096),  # noqa: S311 (test data)
        b"%PDF-1.7\n",
    ],
    ids=["html", "tsv", "csv", "empty", "random", "pdf"],
)
def test_a_file_that_is_no_spreadsheet_is_refused_by_its_bytes_whatever_its_name(data: bytes) -> None:
    assert refused(data) == NOT_A_SPREADSHEET


OLE2 = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # an OLE2 compound file: the old binary XLS, or a password-protected one


def test_an_old_xls_or_a_password_protected_workbook_is_refused_with_what_to_do() -> None:
    """BL-0512: the old binary XLS waits for the owner's answer on xlrd's licence (S0296)."""
    assert refused(OLE2 + bytes(504)) == OLD_XLS


def test_a_zip_that_is_no_workbook_or_a_damaged_one_is_refused_quoting_nothing() -> None:
    for data in (
        sheets.rezip({"notes.txt": b"SECRET-NOTE"}),
        xlsx(Sheet("S", [["SECRET-NOTE"]]))[:-200],
        xlsx(Sheet("S", [["SECRET-NOTE"]]))[:300],
    ):
        message = refused(data)
        assert "SECRET" not in message
        assert message


# --- the zip-bomb guard (T9): refused by ratio, never by size -------------------------------------------------------

EXPANDS = "The file would unpack to far more than its own size."


def test_the_guard_is_a_ratio_of_each_members_unpacked_to_packed_size() -> None:
    assert not expands_too_far([(EXPANSION_RATIO * 1000, 1000), (10, 0), (0, 2)])
    assert expands_too_far([(EXPANSION_RATIO * 1000 + 1, 1000)])
    assert expands_too_far([(100, 1000), (EXPANSION_RATIO * 10 + 1, 10)])  # one member is enough
    assert not expands_too_far([(10**12, 10**12 // EXPANSION_RATIO)])  # a large file is no fault


def test_an_archive_with_a_member_that_unpacks_far_beyond_its_size_is_refused_before_it_is_read() -> None:
    bomb = sheets.with_members(xlsx(Sheet("S", [["x"]])), xl__media__bomb_bin=b"\0" * (8 * 1024 * 1024))
    assert refused(bomb) == EXPANDS


def test_a_large_repetitive_statement_reads() -> None:
    titles: list[sheets.Cell] = ["Date", "Amount"]
    row: list[sheets.Cell] = ["02-03-2026", Fmt(-1, "#,##0.00")]
    rows = [titles, *([row] * 20000)]
    data = xlsx(Sheet("S", rows))
    base: dict[str, object] = {"name": "M", "columns": {"date": 1, "amount": 2}, "column_count": 2}
    r = rule(base, skip_lines_start=1, date_format="%d-%m-%Y")
    assert len(lines(data, r)) == 20000


def test_a_member_whose_stated_size_is_smaller_than_its_content_is_refused() -> None:
    padded = sheets.SHEET_XML.format(
        rows='<row r="1"><c r="A1" t="inlineStr"><is><t>x</t></is></c></row>' + " " * 4_000_000
    )
    data = sheets.with_members(xlsx(Sheet("S", [["x"]])), xl__worksheets__sheet1_xml=padded.encode())
    assert refused(data) == EXPANDS  # as stated, the member expands about 1000 times
    lying = sheets.lie_about_size(data, "xl/worksheets/sheet1.xml", 2000)
    message = refused(lying)  # the guard passes the stated size; reading stops at it, and the file is refused
    assert message != EXPANDS


# --- XML entities (defusedxml required, T9) -------------------------------------------------------------------------

LAUGHS = (
    '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">'
    '<!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">'
    '<!ENTITY lol3 "&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;">]>'
)


def test_a_billion_laughs_in_any_xml_part_is_refused() -> None:
    base = xlsx(Sheet("S", [["Date", "Amount"], ["02-03-2026", "-1.00"]]))
    files = sheets.members(base)
    rels = files["xl/_rels/workbook.xml.rels"].decode()
    files["xl/_rels/workbook.xml.rels"] = rels.replace(
        "</Relationships>",
        '<Relationship Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" '
        'Target="sharedStrings.xml" Id="rIdS" /></Relationships>',
    ).encode()
    plain_sst = (
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="1" uniqueCount="1">'
        "<si><t>{}</t></si></sst>"
    )
    types = files["[Content_Types].xml"].decode()
    files["[Content_Types].xml"] = types.replace(
        "</Types>",
        '<Override PartName="/xl/sharedStrings.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml" /></Types>',
    ).encode()
    files["xl/sharedStrings.xml"] = plain_sst.format("SHARED").encode()
    files["xl/worksheets/sheet1.xml"] = sheets.SHEET_XML.format(
        rows='<row r="1"><c r="A1" t="s"><v>0</v></c></row>'
    ).encode()
    one = rule({"name": "One", "columns": {"date": 1, "amount": 2}})
    result = read_rows(open_spreadsheet(io.BytesIO(sheets.rezip(files)), one), one)
    assert isinstance(result, ColumnsNotConfirmed)  # the shared string is read: the part is in use
    sheet = LAUGHS + sheets.SHEET_XML.split("?>", 1)[1].format(
        rows='<row r="1"><c r="A1" t="inlineStr"><is><t>&lol3;</t></is></c></row>'
    )
    workbook = files["xl/workbook.xml"].decode().replace("<workbook", LAUGHS.split("?>", 1)[1] + "<workbook", 1)
    for name, content in (
        ("xl/sharedStrings.xml", LAUGHS + plain_sst.format("&lol3;")),
        ("xl/worksheets/sheet1.xml", sheet),
        ("xl/workbook.xml", workbook),
    ):
        assert "lol" not in refused(sheets.rezip({**files, name: content.encode()}))


def test_an_external_entity_is_never_read(tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("SECRET-CONTENT")
    sheet = f'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY ext SYSTEM "{secret.as_uri()}">]>' + sheets.SHEET_XML.split(
        "?>", 1
    )[1].format(rows='<row r="1"><c r="A1" t="inlineStr"><is><t>&ext;</t></is></c></row>')
    data = sheets.with_members(xlsx(Sheet("S", [["x"]])), xl__worksheets__sheet1_xml=sheet.encode())
    assert "SECRET" not in refused(data)


def test_openpyxl_parses_every_xml_part_with_defusedxml() -> None:
    assert openpyxl.DEFUSEDXML is True
    assert openpyxl.xml.functions.iterparse is defusedxml.ElementTree.iterparse
    # the modules that parse a sheet's rows and its shared strings took `iterparse` when openpyxl was imported
    assert vars(openpyxl.reader.strings)["iterparse"] is defusedxml.ElementTree.iterparse
    assert vars(openpyxl.worksheet._reader)["iterparse"] is defusedxml.ElementTree.iterparse
    assert not openpyxl.LXML  # lxml would parse the other parts (a dependency the lock does not hold)


def test_the_reader_refuses_to_run_when_openpyxl_parses_without_defusedxml(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(openpyxl.xml.functions, "iterparse", xml.etree.ElementTree.iterparse)
    with pytest.raises(RuntimeError, match="defusedxml"):
        open_spreadsheet(io.BytesIO(xlsx(Sheet("S", [["x"]]))), MINIMAL)


# --- what a spreadsheet cannot hold ---------------------------------------------------------------------------------


def test_a_row_past_the_last_a_spreadsheet_has_is_refused() -> None:
    far = '<row r="1048577"><c r="A1048577" t="inlineStr"><is><t>x</t></is></c></row>'
    assert refused(sheets.with_sheet_xml(far)) == NOT_VALID
    last = '<row r="1048576"><c r="A1048576" t="inlineStr"><is><t>x</t></is></c></row>'
    out = outcomes(sheets.with_sheet_xml(last), MINIMAL)
    assert len(out) == 1  # one value: the table is that one row


OUT_OF_ORDER = "The file is not a valid spreadsheet: its rows or cells are out of order or repeated."
C = '<c r="{}"><v>1</v></c>'


@pytest.mark.parametrize(
    "rows",
    [
        f'<row r="2">{C.format("A2")}</row><row r="1">{C.format("A1")}</row>',  # openpyxl's own reader drops row 1
        f'<row r="1">{C.format("A1")}</row><row r="1">{C.format("B1")}</row>',
        f'<row r="1">{C.format("B1")}{C.format("A1")}</row>',
        f'<row r="1">{C.format("A1")}{C.format("A1")}</row>',
        f'<row r="1">{C.format("A2")}</row>',
    ],
    ids=["rows-out-of-order", "row-repeated", "cells-out-of-order", "cell-repeated", "cell-in-another-row"],
)
def test_rows_or_cells_out_of_order_or_repeated_are_refused_never_dropped(rows: str) -> None:
    assert refused(sheets.with_sheet_xml(rows)) == OUT_OF_ORDER


def test_rows_and_cells_the_xml_leaves_out_are_blank() -> None:
    rows = f'<row r="2">{C.format("B2")}</row><row r="4">{C.format("A4")}{C.format("C4")}</row>'
    r = rule({"name": "G", "columns": {"date": 1, "amount": 2}, "column_count": 3})
    out = outcomes(sheets.with_sheet_xml(rows), r)
    assert [o.row for o in out] == [1, 2, 3]  # the table: sheet rows 2 to 4, from column A
    assert isinstance(out[1], NotTransaction)
    assert out[1].why is NotTransactionWhy.BLANK


def test_a_far_row_number_is_refused_before_any_blank_row_is_made(monkeypatch: pytest.MonkeyPatch) -> None:
    made: list[tuple[str, ...]] = []

    def counting(rows: Iterator[tuple[str, ...]]) -> None:
        made.extend(rows)  # the table's first pass, without the core's own row count

    monkeypatch.setattr(spreadsheet, "extent", counting)
    far = '<row r="1000000000"><c r="A1000000000"><v>1</v></c></row>'
    assert refused(sheets.with_sheet_xml(far)) == NOT_VALID
    assert made == []


def test_a_column_past_xfd_is_refused() -> None:
    assert refused(sheets.with_sheet_xml('<row r="1"><c r="XFE1"><v>1</v></c></row>')).startswith(
        "The file is not a valid spreadsheet"
    )
    out = outcomes(sheets.with_sheet_xml('<row r="1"><c r="A1"><v>1</v></c><c r="XFD1"><v>2</v></c></row>'), MINIMAL)
    assert isinstance(out[0], Rejected)  # 16,384 cells against the rule's 2: listed for its width
    assert out[0].why == "row_width"


def test_a_cell_longer_than_a_spreadsheet_allows_is_refused() -> None:
    long = '<row r="1"><c r="A1" t="inlineStr"><is><t>{}</t></is></c></row>'
    letters = random.Random(3)  # noqa: S311 (test data)
    text = "".join(letters.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(32768))
    assert refused(sheets.with_sheet_xml(long.format(text))) == NOT_VALID  # packs as text does: not the ratio guard
    assert len(outcomes(sheets.with_sheet_xml(long.format(text[:-1])), MINIMAL)) == 1


# --- cells ------------------------------------------------------------------------------------------------------------


def test_a_formula_is_read_as_its_saved_result_and_never_computed() -> None:
    rows = (
        '<row r="1"><c r="A1" t="inlineStr"><is><t>02-03-2026</t></is></c><c r="B1"><f>1+1</f><v>-12.5</v></c></row>'
        '<row r="2"><c r="A2" t="inlineStr"><is><t>03-03-2026</t></is></c><c r="B2"><f>1+1</f></c></row>'
    )
    r = rule({"name": "F", "columns": {"date": 1, "amount": 2}, "column_count": 2, "date_format": "%d-%m-%Y"})
    out = outcomes(sheets.with_sheet_xml(rows), r)
    assert isinstance(out[0], Line)
    assert out[0].amount == D("-12.5")  # the saved result, never 2
    assert isinstance(out[1], Rejected)  # no saved result: a dated row with no amount is listed
    assert out[1].why == "amount_missing"


def test_a_rejected_rows_text_is_its_cells_as_read_for_the_window_only() -> None:
    data = xlsx(Sheet("S", [["Date", "Amount"], ["31-02-2026", Fmt(-1.5, "0.00")]]))
    r = rule(
        {
            "name": "R",
            "columns": {"date": 1, "amount": 2},
            "column_count": 2,
            "skip_lines_start": 1,
            "date_format": "%d-%m-%Y",
        }
    )
    out = outcomes(data, r)
    assert isinstance(out[1], Rejected)
    assert out[1].why == "date_no_such_day"
    assert out[1].raw_line == UntrustedText("31-02-2026,-1.50")
    assert "31-02" not in out[1].message


# --- the property: every row in one bucket, XLSX and XLS alike ------------------------------------------------------

CELL = st.one_of(
    st.none(),
    st.sampled_from(["", " ", "02-03-2026", "31-02-2026", "-1.00", "1,234.50", "Dr", "NOTE", "500.00 Cr"]),
    st.integers(min_value=-(10**9), max_value=10**9),
    st.decimals(min_value=-(10**6), max_value=10**6, places=2).map(lambda d: Fmt(float(str(d)), "#,##0.00")),
    st.dates(min_value=date(1990, 1, 1), max_value=date(2060, 12, 31)).map(lambda d: Fmt(d, "dd-mm-yyyy")),
)


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    st.lists(st.lists(CELL, max_size=5), max_size=12),
    st.integers(min_value=0, max_value=3),
    st.integers(min_value=0, max_value=3),
    st.sampled_from([{"amount": 2}, {"amount_debit": 2, "amount_credit": 3}]),
)
def test_every_row_lands_in_one_bucket(grid: list[list[Any]], start: int, end: int, amount: dict[str, int]) -> None:
    r = rule(
        {
            "name": "P",
            "columns": {"date": 1, **amount, "payee": 4},
            "column_count": 4,
            "skip_lines_start": start,
            "skip_lines_end": end,
            "date_format": "%d-%m-%Y",
        }
    )
    out = outcomes(xlsx(Sheet("S", grid)), r)  # `tally`: rows numbered 1..n, each in one bucket
    assert all(o.row <= len(grid) for o in out)


def test_two_interleaved_passes_give_the_same_rows() -> None:
    data = xlsx(sheets.AXIS_NRE)
    r = rule(sheets.AXIS_NRE_RULE, column_count=7)
    open_rows = open_spreadsheet(io.BytesIO(data), r)
    a, b = iter(open_rows(17, 28)), iter(open_rows(17, 28))
    first: list[Any] = []
    second: list[Any] = []
    for x, y in zip(a, b, strict=True):
        first.append(x)
        second.append(y)
    assert first == second
    assert len(first) == 49


# --- silence ---------------------------------------------------------------------------------------------------------


def test_reading_prints_and_warns_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    data = xlsx(sheets.EDGE)
    files = sheets.members(data)  # an extension openpyxl does not read: it warns while parsing the rows
    sheet = files["xl/worksheets/sheet1.xml"].decode()
    ext = '<extLst><ext uri="{CCE6A557-97BC-4b89-ADB6-D9C93CAAB3DF}"/></extLst></worksheet>'
    files["xl/worksheets/sheet1.xml"] = sheet.replace("</worksheet>", ext).encode()
    data = sheets.rezip(files)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        outcomes(data, rule(sheets.EDGE_RULE, column_count=4))
    assert caught == []
    assert capsys.readouterr() == ("", "")


def test_a_fault_inside_the_library_refuses_the_file_never_a_partial_read(monkeypatch: pytest.MonkeyPatch) -> None:
    real = WorkSheetParser.parse

    def broken(self: WorkSheetParser) -> Iterator[Any]:
        rows = real(self)
        yield next(rows)
        msg = "a library fault"
        raise RuntimeError(msg)

    monkeypatch.setattr(WorkSheetParser, "parse", broken)
    data = xlsx(Sheet("S", [["02-03-2026", "-1.00"], ["03-03-2026", "-2.00"]]))
    message = refused(data)
    assert message == DAMAGED
    assert "library fault" not in message


def test_a_fault_in_finzytracks_own_code_is_never_taken_for_the_files(monkeypatch: pytest.MonkeyPatch) -> None:
    """EP-13: only the libraries' calls are caught; a bug of the reader's own is an internal error, never a refusal."""

    def bug(*args: object) -> str:
        del args
        msg = "a bug"
        raise TypeError(msg)

    monkeypatch.setattr(spreadsheet, "cell_text", bug)
    with pytest.raises(TypeError, match="a bug"):
        open_spreadsheet(io.BytesIO(xlsx(Sheet("S", [["x"]]))), MINIMAL)
