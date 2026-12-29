"""XLS and XLSX statements read with a rule through the tabular reader (`app.importing.adapters.spreadsheet`;
A-import slice I2, B.2 "Readers", B.6, B.3's security row, T9; CAP-IMP-XLS; S0296).

The reader reads an XLSX's parts itself, each streamed through defusedxml, after the zip-bomb guard reads the archive's
directory (the old binary XLS: `test_old_xls.py`, S0332); it hands the sheet's rows to the same reader as CSV
(`read_rows`, `grid_rows`), so every bucket rule of I1 holds for sheets. The memory tests measure the reader's peak
with tracemalloc, against a bound stated in each (fix round 1: V1, RT-1 to RT-3). Every file here is invented and
built by `tests/importing/sheets.py`.
"""

from __future__ import annotations

import contextlib
import io
import random
import struct
import tracemalloc
import warnings
import zipfile
import zlib
from collections.abc import Callable, Iterator, Mapping
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any
from xml.etree.ElementTree import ParseError as xml_parse_error
from xml.sax.saxutils import quoteattr

import defusedxml.ElementTree
import openpyxl
import pytest
from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st
from openpyxl.chart import BarChart, Reference
from openpyxl.utils import get_column_letter
from openpyxl.utils.datetime import CALENDAR_MAC_1904

from app.domain.text import UntrustedText
from app.importing.adapters import spreadsheet
from app.importing.adapters.spreadsheet import (
    EXPANSION_RATIO,
    NOT_A_SPREADSHEET,
    STRICT,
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
from app.importing.core.csv_rows import open_csv
from app.importing.core.tabular import ColumnsNotConfirmed, read_rows
from app.importing.rules.model import RuleRead, TabularRule, read_rule
from tests.importing import sheets
from tests.importing.sheets import Fmt, Sheet, xlsx

pytestmark = pytest.mark.cap("CAP-IMP-XLS")


def rule(base: Mapping[str, object], **changes: object) -> TabularRule:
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


def test_an_ole2_file_is_read_as_an_old_xls_and_one_holding_nothing_is_refused_as_damaged() -> None:
    """BL-0512 (S0332): an OLE2 file goes to the old-XLS reader (`test_old_xls.py`), never refused by its signature."""
    assert refused(OLE2 + bytes(504)) == DAMAGED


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


def test_every_part_is_parsed_by_defusedxml_with_no_dtd_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, object]] = []
    real = defusedxml.ElementTree.iterparse

    def spy(source: object, **kwargs: object) -> object:
        calls.append(kwargs)
        return real(source, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(defusedxml.ElementTree, "iterparse", spy)
    outcomes(xlsx(Sheet("S", [["02-03-2026", "-1.00"]])), MINIMAL)
    assert len(calls) >= 4  # the package's and the workbook's relationships, the workbook, the styles, the sheet
    assert all(call.get("forbid_dtd") is True for call in calls)


def test_a_dtd_with_no_entity_is_refused() -> None:
    sheet = '<?xml version="1.0"?><!DOCTYPE worksheet []>' + sheets.SHEET_XML.split("?>", 1)[1].format(rows="")
    data = sheets.with_members(xlsx(Sheet("S", [["x"]])), xl__worksheets__sheet1_xml=sheet.encode())
    assert refused(data) == DAMAGED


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
    made: list[object] = []

    def counting(rows: Iterator[object], stated: object) -> None:
        del stated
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


FORMULAS = (
    '<row r="1"><c r="A1" t="inlineStr"><is><t>02-03-2026</t></is></c><c r="B1"><f>1+1</f><v>-12.5</v></c></row>'
    '<row r="2"><c r="A2" t="inlineStr"><is><t>03-03-2026</t></is></c><c r="B2"><f>1+1</f></c></row>'
)
DATED = {"name": "F", "columns": {"date": 1, "amount": 2}, "column_count": 2, "date_format": "%d-%m-%Y"}


def test_a_formula_is_read_as_its_saved_result_and_one_with_none_is_listed() -> None:
    out = outcomes(sheets.with_sheet_xml(FORMULAS, calc=False), rule(DATED))
    assert isinstance(out[0], Line)
    assert out[0].amount == D("-12.5")  # the saved result, never computed
    assert isinstance(out[1], Rejected)
    assert (out[1].column, out[1].why) == (2, "formula_no_saved_value")  # RT-4: never a 0 or an empty amount


def test_every_formula_of_a_workbook_that_asks_to_be_calculated_again_is_listed() -> None:
    """RT-4: openpyxl and xlsxwriter write `fullCalcOnLoad`, and xlsxwriter saves 0 for a formula's result."""
    rows = FORMULAS.replace("<v>-12.5</v>", "<v>0</v>")
    out = outcomes(sheets.with_sheet_xml(rows), rule(DATED))
    assert [(o.row, getattr(o, "why", None)) for o in out] == [
        (1, "formula_not_recalculated"),
        (2, "formula_no_saved_value"),
    ]


def test_a_debit_formula_with_no_result_beside_a_zero_credit_is_listed_never_a_zero_line() -> None:
    rows = (
        '<row r="1"><c r="A1" t="inlineStr"><is><t>02-03-2026</t></is></c><c r="B1"><f>C1*2</f></c>'
        '<c r="C1"><v>0</v></c></row>'
    )
    r = rule({**DATED, "columns": {"date": 1, "amount_debit": 2, "amount_credit": 3}, "column_count": 3})
    out = outcomes(sheets.with_sheet_xml(rows, calc=False), r)
    assert isinstance(out[0], Rejected)
    assert out[0].why == "formula_no_saved_value"


def test_a_formula_in_a_column_the_rule_reads_as_text_is_not_listed() -> None:
    rows = (
        '<row r="1"><c r="A1" t="inlineStr"><is><t>02-03-2026</t></is></c><c r="B1"><v>-1</v></c>'
        '<c r="C1" t="str"><f>"SHOP"</f></c></row>'
    )
    r = rule({**DATED, "columns": {"date": 1, "amount": 2, "payee": 3}, "column_count": 3})
    out = outcomes(sheets.with_sheet_xml(rows), r)
    assert isinstance(out[0], Line)


@pytest.mark.parametrize("fmt", ["(#,##0.00);#,##0.00", "-#,##0.00;#,##0.00"], ids=["parens", "minus"])
def test_a_positive_amount_its_format_shows_as_negative_is_listed(fmt: str) -> None:
    """RT-5: v0.3 and the user saw a debit; the cell holds +500. Neither reading is taken: the row is listed. A
    negative value under these formats shows no sign and is read with its own."""
    data = xlsx(Sheet("S", [["02-03-2026", Fmt(500, fmt)], ["03-03-2026", Fmt(-20, fmt)]]))
    out = outcomes(data, rule(DATED))
    assert isinstance(out[0], Rejected)
    assert (out[0].column, out[0].why) == (2, "format_sign_differs")
    assert isinstance(out[1], Line)
    assert out[1].amount == D("-20.00")


def test_a_side_word_a_format_shows_is_read_as_the_side_it_names() -> None:
    """RT-5, owner 2026-12-13 "(b) for F1" (S0321 fix round 1): the user and v0.3 saw `500.00 Dr` and `20.00 Cr`; a
    Dr or Cr word names its side as written, whatever the stored sign, so +500 is money out and -20 money in."""
    fmt = '#,##0.00" Dr";#,##0.00" Cr"'
    data = xlsx(Sheet("S", [["02-03-2026", Fmt(500, fmt)], ["03-03-2026", Fmt(-20, fmt)]]))
    out = outcomes(data, rule(DATED))
    assert [o.amount for o in out if isinstance(o, Line)] == [D("-500.00"), D("20.00")]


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


# --- the property: every row in one bucket ----------------------------------------------------------------------------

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
    files = sheets.members(data)  # an extension the reader does not read (openpyxl warned about it)
    sheet = files["xl/worksheets/sheet1.xml"].decode()
    ext = '<extLst><ext uri="{CCE6A557-97BC-4b89-ADB6-D9C93CAAB3DF}"/></extLst></worksheet>'
    files["xl/worksheets/sheet1.xml"] = sheet.replace("</worksheet>", ext).encode()
    data = sheets.rezip(files)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        outcomes(data, rule(sheets.EDGE_RULE, column_count=4))
    assert caught == []
    assert capsys.readouterr() == ("", "")


def test_a_fault_inside_the_xml_parser_refuses_the_file_never_a_partial_read(monkeypatch: pytest.MonkeyPatch) -> None:
    real = defusedxml.ElementTree.iterparse

    def broken(source: object, **kwargs: object) -> Iterator[object]:
        events = real(source, **kwargs)  # type: ignore[arg-type]
        yield next(events)
        msg = "a parser fault"
        raise xml_parse_error(msg)

    monkeypatch.setattr(defusedxml.ElementTree, "iterparse", broken)
    message = refused(xlsx(Sheet("S", [["02-03-2026", "-1.00"], ["03-03-2026", "-2.00"]])))
    assert message == DAMAGED
    assert "parser fault" not in message


def test_a_fault_in_finzytracks_own_code_is_never_taken_for_the_files(monkeypatch: pytest.MonkeyPatch) -> None:
    """EP-13: only the libraries' calls are caught; a bug of the reader's own is an internal error, never a refusal."""

    def bug(*args: object, **kwargs: object) -> str:
        del args, kwargs
        msg = "a bug"
        raise TypeError(msg)

    monkeypatch.setattr(spreadsheet, "sheet_cell", bug)  # the cell builder both formats share (S0332)
    with pytest.raises(TypeError, match="a bug"):
        open_spreadsheet(io.BytesIO(xlsx(Sheet("S", [["x"]]))), MINIMAL)


# --- fix round 1: memory, the column origin, the parts --------------------------------------------------------------

NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
MiB = 1024 * 1024


def peak(read: Callable[[], object]) -> int:
    """The reader's peak of Python memory while `read` runs (tracemalloc), in bytes."""
    tracemalloc.start()
    with contextlib.suppress(UnreadableFile):
        read()
    _, top = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return top


def read_all(data: bytes, r: TabularRule = MINIMAL) -> Callable[[], object]:
    return lambda: _read_all(data, r)


def test_one_row_of_a_million_cells_is_refused_within_a_few_mebibytes() -> None:
    """V1: 55 KiB of XLSX (ratio 79, under the guard) holding one row of a million implicit-column cells cost openpyxl
    about 300 MiB before any check. The reader refuses the 16,385th column as it streams."""
    rnd = random.Random(1)  # noqa: S311 (test data)
    cells = "".join(f"<c><v>{rnd.randrange(10**6)}</v></c>" if i % 150 == 0 else "<c/>" for i in range(1_000_000))
    data = sheets.with_sheet_xml(f'<row r="1">{cells}</row>')
    assert refused(data) == NOT_VALID
    assert peak(read_all(data)) < 8 * MiB


def test_elements_beside_the_rows_are_let_go_as_they_end() -> None:
    """V1's variant: elements no reader reads, beside the sheet's data, were kept whole (83 MiB from 55 KiB)."""
    rnd = random.Random(2)  # noqa: S311 (test data)
    junk = "".join(f'<junk a="{rnd.randrange(10**6)}"><x/></junk>' for _ in range(200_000))
    sheet = f'<?xml version="1.0"?><worksheet {NS}><sheetData/><extra>{junk}</extra></worksheet>'
    data = sheets.with_members(xlsx(Sheet("S", [["x"]])), xl__worksheets__sheet1_xml=sheet.encode())
    assert peak(read_all(data)) < 8 * MiB


def test_a_row_of_long_shared_strings_is_refused_before_its_text_is_built() -> None:
    """RT-1: 16,384 cells, each one of two 32,767-character shared strings, took 3.8 GB to list one row."""
    rnd = random.Random(3)  # noqa: S311 (test data)
    long = ["".join(rnd.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(32767)) for _ in range(2)]
    cells = "".join(f'<c r="{get_column_letter(c)}1" t="s"><v>{c % 2}</v></c>' for c in range(1, 16385))
    data = sheets.with_shared_strings(
        sheets.with_sheet_xml(f'<row r="1">{cells}</row>'), "".join(f"<si><t>{s}</t></si>" for s in long)
    )
    assert refused(data) == ROW_TOO_LONG
    assert peak(read_all(data)) < 8 * MiB


def test_styles_past_excels_limit_are_refused_within_a_few_mebibytes() -> None:
    """RT-2: a styles part of a million cell formats (0.3 MB, ratio 61) took 760 MB and then read."""
    rnd = random.Random(4)  # noqa: S311 (test data)
    xfs = "".join(f'<xf numFmtId="{rnd.randrange(2)}"/>' for _ in range(200_000))
    styles = f'<?xml version="1.0"?><styleSheet {NS}><cellXfs>{xfs}</cellXfs></styleSheet>'
    data = sheets.with_members(xlsx(Sheet("S", [["x"]])), xl__styles_xml=styles.encode())
    assert refused(data) == "The file is not a valid spreadsheet: it has more than 64,000 cell or number formats."
    assert peak(read_all(data)) < 8 * MiB


@pytest.mark.parametrize("block", ["merges", "rowattrs"])
def test_blocks_openpyxl_kept_whole_cost_no_more_than_their_rows(block: str) -> None:
    """RT-2: `mergeCells` and each row's extra attributes were held for the whole pass."""
    rnd = random.Random(5)  # noqa: S311 (test data)
    n = 100_000
    if block == "merges":
        extra = "<mergeCells>" + "".join(f'<mergeCell ref="A{rnd.randrange(1, 10**6)}:B1"/>' for _ in range(n))
        sheet = f'<?xml version="1.0"?><worksheet {NS}><sheetData/>{extra}</mergeCells></worksheet>'
    else:
        rows = "".join(f'<row r="{i}" ht="{rnd.randrange(10, 99)}" customHeight="1"/>' for i in range(1, n))
        sheet = f'<?xml version="1.0"?><worksheet {NS}><sheetData>{rows}</sheetData></worksheet>'
    data = sheets.with_members(xlsx(Sheet("S", [["x"]])), xl__worksheets__sheet1_xml=sheet.encode())
    assert peak(read_all(data)) < 8 * MiB


def test_shared_strings_cost_about_their_characters() -> None:
    rnd = random.Random(6)  # noqa: S311 (test data)
    strings = "".join(f"<si><t>{rnd.randrange(10**4)}</t></si>" for _ in range(200_000))  # about 1 MB of characters
    data = sheets.with_shared_strings(xlsx(Sheet("S", [["x"]])), strings)
    assert peak(read_all(data)) < 12 * MiB  # openpyxl's list of Python strings: about 60 bytes each


def test_an_empty_cell_at_xfd_costs_no_row_of_sixteen_thousand_cells() -> None:
    """RT-3: an empty `<c>` at XFD on every row built and scanned 16,384 cells a row in each pass."""
    rows = "".join(f'<row r="{i}"><c r="A{i}"><v>1</v></c><c r="XFD{i}" s="0"/></row>' for i in range(1, 5001))
    data = sheets.with_sheet_xml(rows)
    out = outcomes(data, rule({"name": "W", "columns": {"date": 1, "amount": 2}, "column_count": 2}))
    assert len(out) == 5000
    assert peak(read_all(data)) < 8 * MiB


def test_an_empty_cell_at_xfd_is_never_made_into_a_row_of_cells(monkeypatch: pytest.MonkeyPatch) -> None:
    """RT-3: the reader hands on only the cells with something in them, so no pass builds or scans 16,384 cells."""
    widths: list[int] = []
    real = spreadsheet.extent

    def recording(rows: Iterator[tuple[int, list[object]]], stated: object) -> object:
        def seen() -> Iterator[tuple[int, list[object]]]:
            for number, cells in rows:
                widths.append(len(cells))
                yield number, cells

        return real(seen(), stated)  # type: ignore[arg-type]

    monkeypatch.setattr(spreadsheet, "extent", recording)
    rows = "".join(f'<row r="{i}"><c r="A{i}"><v>1</v></c><c r="XFD{i}" s="0"/></row>' for i in range(1, 101))
    outcomes(sheets.with_sheet_xml(rows), rule({"name": "W", "columns": {"date": 1, "amount": 2}, "column_count": 2}))
    assert widths == [1] * 100


def test_a_listed_rows_text_is_cut_short_as_csv_lines_are() -> None:
    """RT-1, RT-3: a listed row's text is kept up to 128 Ki characters, never built whole."""
    cells = "".join(  # 4,000 cells of 32 characters: 128,000 characters of text, 132,000 with the separators
        f'<c r="{get_column_letter(c)}1" t="inlineStr"><is><t>{"x" * 31}1</t></is></c>' for c in range(1, 4001)
    )
    out = outcomes(sheets.with_sheet_xml(f'<row r="1">{cells}</row>'), MINIMAL)
    assert isinstance(out[0], Rejected)
    assert out[0].raw_line is not None
    assert len(out[0].raw_line.text) == 128 * 1024 + len(" [cut short]")


ROW_TOO_LONG = "The file has a row holding more than 131,072 characters in all, which no statement row does."
ICICI = sheets.ICICI_CURRENT_RULE


def test_columns_count_from_the_stated_range_as_v03_counted_them() -> None:
    """V2: the stated range starts at A (formatted empty cells, as Excel keeps them) and the values at B. v0.3 counted
    from A, so its ICICI rule reads the date at 4; v0.4 counted from B and read withdrawals as the running balance."""
    titles: list[sheets.Cell] = [None, *(f"Col {c}" for c in range(2, 11))]
    pre: list[list[sheets.Cell]] = [[None, "Bank"], [None, "Statement of Account"], *([[]] * 14), titles]
    last: list[sheets.Cell] = [None, "Generated statement."]
    foot: list[list[sheets.Cell]] = [[None, "Closing balance"], *([[]] * 35), last]
    book = openpyxl.Workbook()
    ws = book.active
    assert ws is not None
    for r, row in enumerate(pre + sheets.ICICI_CURRENT_BODY + foot, 1):
        ws.cell(row=r, column=1).number_format = "@"  # a formatted empty cell: the stated range starts at A
        for c, v in enumerate(row, 1):
            if v not in (None, ""):
                ws.cell(row=r, column=c, value=v)  # type: ignore[arg-type]
    out = io.BytesIO()
    book.save(out)
    assert lines(out.getvalue(), rule(ICICI, column_count=10)) == [
        (18, date(2026, 3, 2), D("125000.00"), "NEFT-NORTHWIND", "C0001"),
        (19, date(2026, 3, 5), D("-18000.00"), "GST PAYMENT", ""),
        (20, date(2026, 3, 9), D("-40000.50"), "OFFICE RENT", ""),
    ]


@pytest.mark.parametrize(
    "rows",
    [
        '<row r="1"><c r="A1"><v>1</v></c></row><row r="5"><c r="A5"><v>2</v></c></row>',
        '<row r="1"><c r="A1"><v>1</v></c><c r="D1"><v>2</v></c></row>',
    ],
    ids=["below", "right"],
)
def test_a_value_outside_the_stated_range_is_refused(rows: str) -> None:
    """SheetJS dropped it silently (characterised), and reading it would move what a v0.3 rule counts."""
    assert refused(sheets.with_sheet_xml(rows, dimension="A1:B2")) == (
        "The file has values outside the range it states for its sheet. Open it in a spreadsheet program and save it "
        "again."
    )


@pytest.mark.parametrize("dimension", [None, "A1", "C3:A1", "junk"])
def test_a_sheet_with_no_usable_stated_range_is_counted_from_its_values(dimension: str | None) -> None:
    """No range, an unreadable one, or Apache POI's streaming `A1`: from the first value (B2 here)."""
    rows = (
        '<row r="2"><c r="B2" t="inlineStr"><is><t>02-03-2026</t></is></c><c r="C2"><v>-1</v></c></row>'
        '<row r="3"><c r="B3" t="inlineStr"><is><t>03-03-2026</t></is></c><c r="C3"><v>-2</v></c></row>'
    )
    out = lines(sheets.with_sheet_xml(rows, dimension=dimension), rule(DATED))
    assert [(row, amount) for row, _, amount, _, _ in out] == [(1, D("-1")), (2, D("-2"))]


def test_a_1904_workbook_reads_its_dates_on_the_1904_epoch() -> None:
    """V5: old Mac Excel saves serials from 1904; read on 1900 every date moves four years and a day."""
    book = openpyxl.Workbook()
    book.epoch = CALENDAR_MAC_1904
    ws = book.active
    assert ws is not None
    ws.append(["Date", "Amount"])
    ws.append([date(2026, 3, 2), -1.5])
    ws["A2"].number_format = "dd-mm-yyyy"
    out = io.BytesIO()
    book.save(out)
    assert b'date1904="1"' in sheets.members(out.getvalue())["xl/workbook.xml"]
    got = lines(out.getvalue(), rule(DATED, skip_lines_start=1))
    assert [(when, amount) for _, when, amount, _, _ in got] == [(date(2026, 3, 2), D("-1.5"))]


def test_a_chart_sheet_chosen_by_the_rule_is_refused() -> None:
    book = openpyxl.Workbook()
    ws = book.active
    assert ws is not None
    ws.title = "Data"
    ws.append(["a", 1])
    chart_sheet = book.create_chartsheet("Chart", 0)
    chart = BarChart()
    chart.add_data(Reference(ws, min_col=2, min_row=1, max_row=1))  # pyright: ignore[reportUnknownMemberType]
    chart_sheet.add_chart(chart)  # pyright: ignore[reportUnknownMemberType]
    out = io.BytesIO()
    book.save(out)
    assert refused(out.getvalue(), rule(DATED, sheet_index=0)) == "The rule's sheet holds a chart, not a table."
    assert lines(out.getvalue(), rule(DATED, sheet_index=1)) == []  # the sheet after it reads


@pytest.mark.parametrize("method", [zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA], ids=["bzip2", "lzma"])
def test_a_member_packed_with_bzip2_or_lzma_is_refused_before_it_is_read(method: int) -> None:
    """V9: zipfile unpacks an lzma member's whole chunk before cutting it to the stated size (20 MB from 4 KB here);
    Open XML packs with deflate only, so any other method is refused before a byte is unpacked."""
    padded = sheets.SHEET_XML.format(rows='<row r="1"><c r="A1"><v>1</v></c></row>' + " " * 20_000_000)
    data = sheets.with_members(xlsx(Sheet("S", [["x"]])), xl__worksheets__sheet1_xml=padded.encode())
    lying = sheets.lie_about_size(sheets.rezip_as(data, method), "xl/worksheets/sheet1.xml", 4000)
    packing = "The file is not a valid spreadsheet: a part is packed in a way spreadsheets never are."
    assert refused(lying) == packing
    assert refused(sheets.rezip_as(xlsx(Sheet("S", [["02-03-2026", "1"]])), method)) == packing
    assert peak(read_all(lying)) < 2 * MiB


def test_a_deflate_member_whose_stated_size_lies_is_refused_within_a_bound() -> None:
    padded = sheets.SHEET_XML.format(rows='<row r="1"><c r="A1"><v>1</v></c></row>' + " " * 20_000_000)
    data = sheets.with_members(xlsx(Sheet("S", [["x"]])), xl__worksheets__sheet1_xml=padded.encode())
    assert refused(data) == EXPANDS
    lying = sheets.lie_about_size(data, "xl/worksheets/sheet1.xml", 4000)
    assert refused(lying) == DAMAGED
    assert peak(read_all(lying)) < 2 * MiB


def test_part_names_are_found_regardless_of_case() -> None:
    """RT-6: Excel opens a file whose member is `Sheet1.xml` while its relationship says `sheet1.xml`; openpyxl skipped
    that sheet, so `sheet_index` 0 read the next one. Two members of one name in two cases are refused."""
    files = sheets.members(xlsx(Sheet("A", [["02-03-2026", "500"]]), Sheet("B", [["01-01-2020", "999"]])))
    files["xl/worksheets/Sheet1.xml"] = files.pop("xl/worksheets/sheet1.xml")
    got = lines(sheets.rezip(files), rule(DATED))
    assert [(when, amount) for _, when, amount, _, _ in got] == [(date(2026, 3, 2), D("500"))]
    files["xl/worksheets/sheet1.xml"] = files["xl/worksheets/Sheet1.xml"]
    assert refused(sheets.rezip(files), rule(DATED)) == DAMAGED


def test_a_strict_workbook_or_sheet_is_refused_with_what_to_do() -> None:
    """RT-7: a Strict sheet part read as zero rows; a Strict workbook was refused as having no sheet."""
    files = sheets.members(xlsx(Sheet("S", [["02-03-2026", "1"]])))
    strict = "http://purl.oclc.org/ooxml/spreadsheetml/main"
    main = b"http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    sheet_only = {**files, "xl/worksheets/sheet1.xml": files["xl/worksheets/sheet1.xml"].replace(main, strict.encode())}
    assert refused(sheets.rezip(sheet_only)) == STRICT
    book = {**files, "xl/workbook.xml": files["xl/workbook.xml"].replace(main, strict.encode())}
    assert refused(sheets.rezip(book)) == STRICT
    transitional = b"http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
    strict_type = b"http://purl.oclc.org/ooxml/officeDocument/relationships/officeDocument"
    package = {**files, "_rels/.rels": files["_rels/.rels"].replace(transitional, strict_type)}
    assert package["_rels/.rels"] != files["_rels/.rels"]
    assert refused(sheets.rezip(package)) == STRICT


def test_a_very_hidden_sheet_counts_for_sheet_index_as_in_v03() -> None:
    """RT-8, stated: v0.3's SheetJS counted every sheet the workbook lists, hidden or not."""
    book = openpyxl.Workbook()
    hidden = book.active
    assert hidden is not None
    hidden.title = "Hidden"
    hidden.append(["01-01-2020", 999])
    hidden.sheet_state = "veryHidden"
    book.create_sheet("Shown").append(["02-03-2026", 500])
    out = io.BytesIO()
    book.save(out)
    got = lines(out.getvalue(), rule(DATED))
    assert [amount for _, _, amount, _, _ in got] == [D("999")]


def test_a_cell_outside_a_row_is_refused() -> None:
    """RT-10: openpyxl dropped it silently."""
    sheet = f'<?xml version="1.0"?><worksheet {NS}><sheetData><c r="A1"><v>1</v></c></sheetData></worksheet>'
    data = sheets.with_members(xlsx(Sheet("S", [["x"]])), xl__worksheets__sheet1_xml=sheet.encode())
    assert refused(data) == "The file is not a valid spreadsheet: a cell lies outside any row."


@pytest.mark.parametrize("text", ["1_000", "\N{ARABIC-INDIC DIGIT FIVE}\N{ARABIC-INDIC DIGIT ZERO}", "5 Dr"])
def test_a_number_cell_excel_would_not_write_is_refused(text: str) -> None:
    """RT-9: Python's `int` read `1_000` as 1000 and Arabic-Indic digits as their value."""
    rows = f'<row r="1"><c r="A1" t="inlineStr"><is><t>02-03-2026</t></is></c><c r="B1"><v>{text}</v></c></row>'
    assert refused(sheets.with_sheet_xml(rows), rule(DATED)) == DAMAGED


def test_a_time_a_hair_before_midnight_stays_on_its_own_day() -> None:
    """RT-11: openpyxl rounded 46082.9999999954 to the next day."""
    rows = '<row r="1"><c r="A1" s="1"><v>46082.9999999954</v></c><c r="B1"><v>-1</v></c></row>'
    files = sheets.members(sheets.with_sheet_xml(rows))
    files["xl/styles.xml"] = (
        f'<styleSheet {NS}><cellXfs><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>'.encode()
    )
    got = lines(sheets.rezip(files), rule(DATED))
    assert [when for _, when, _, _, _ in got] == [date(2026, 3, 1)]


def test_an_iso_date_cell_is_the_day_it_writes() -> None:
    rows = (
        '<row r="1"><c r="A1" t="d"><v>2026-03-02T23:30:00+05:30</v></c><c r="B1"><v>-1</v></c></row>'
        '<row r="2"><c r="A2" t="d"><v>2026-03-03</v></c><c r="B2"><v>-2</v></c></row>'
    )
    got = lines(sheets.with_sheet_xml(rows), rule(DATED))
    assert [when for _, when, _, _, _ in got] == [date(2026, 3, 2), date(2026, 3, 3)]


def test_parts_nested_deeper_than_a_spreadsheets_are_refused() -> None:
    deep = "<x>" * 70 + "</x>" * 70
    sheet = f'<?xml version="1.0"?><worksheet {NS}><sheetData/>{deep}</worksheet>'
    data = sheets.with_members(xlsx(Sheet("S", [["x"]])), xl__worksheets__sheet1_xml=sheet.encode())
    assert refused(data) == "The file is not a valid spreadsheet: its parts nest deeper than a spreadsheet's do."
    shallow = "<x>" * 60 + "</x>" * 60
    sheet = f'<?xml version="1.0"?><worksheet {NS}><sheetData/>{shallow}</worksheet>'
    _read_all(sheets.with_members(xlsx(Sheet("S", [["x"]])), xl__worksheets__sheet1_xml=sheet.encode()), MINIMAL)


def test_a_sheet_whose_part_is_external_or_missing_is_refused() -> None:
    files = sheets.members(xlsx(Sheet("S", [["x"]])))
    rels = files["xl/_rels/workbook.xml.rels"].decode()
    external = rels.replace('Target="/xl/worksheets/sheet1.xml"', 'Target="file:///etc/hosts" TargetMode="External"')
    assert external != rels
    assert refused(sheets.rezip({**files, "xl/_rels/workbook.xml.rels": external.encode()})) == DAMAGED
    marked = rels.replace(
        'Target="/xl/worksheets/sheet1.xml"', 'Target="/xl/worksheets/sheet1.xml" TargetMode="External"'
    )
    assert refused(sheets.rezip({**files, "xl/_rels/workbook.xml.rels": marked.encode()})) == DAMAGED
    missing = {k: v for k, v in files.items() if k != "xl/worksheets/sheet1.xml"}
    assert refused(sheets.rezip(missing)) == DAMAGED


def test_number_formats_past_excels_limit_are_refused() -> None:
    fmts = "".join(f'<numFmt numFmtId="{164 + i}" formatCode="0.{i % 9}"/>' for i in range(64_001))
    styles = f'<?xml version="1.0"?><styleSheet {NS}><numFmts>{fmts}</numFmts></styleSheet>'
    data = sheets.with_members(xlsx(Sheet("S", [["x"]])), xl__styles_xml=styles.encode())
    assert refused(data) == "The file is not a valid spreadsheet: it has more than 64,000 cell or number formats."


def test_a_cell_format_is_found_among_the_cell_formats_never_the_style_formats() -> None:
    styles = (
        f'<styleSheet {NS}><numFmts><numFmt numFmtId="164" formatCode="0.000"/></numFmts>'
        '<cellStyleXfs><xf numFmtId="0"/></cellStyleXfs><cellXfs><xf numFmtId="164"/></cellXfs></styleSheet>'
    )
    rows = '<row r="1"><c r="A1" t="inlineStr"><is><t>02-03-2026</t></is></c><c r="B1" s="0"><v>-1.5</v></c></row>'
    files = sheets.members(sheets.with_sheet_xml(rows))
    files["xl/styles.xml"] = styles.encode()
    got = lines(sheets.rezip(files), rule(DATED))
    assert [str(amount) for _, _, amount, _, _ in got] == ["-1.500"]


def test_a_shared_string_is_its_text_without_its_phonetic_guide_and_with_its_escapes_read() -> None:
    strings = (
        '<si><r><t>SHOP</t></r><r><t xml:space="preserve"> A</t></r><rPh sb="0" eb="1"><t>READING</t></rPh></si>'
        "<si><t>LINE_x000D_BREAK_x005F_x0041_</t></si>"
    )
    rows = (
        '<row r="1"><c r="A1" t="inlineStr"><is><t>02-03-2026</t></is></c><c r="B1"><v>-1</v></c>'
        '<c r="C1" t="s"><v>0</v></c></row>'
        '<row r="2"><c r="A2" t="inlineStr"><is><t>03-03-2026</t></is></c><c r="B2"><v>-2</v></c>'
        '<c r="C2" t="s"><v>1</v></c></row>'
    )
    data = sheets.with_shared_strings(sheets.with_sheet_xml(rows), strings)
    r = rule({**DATED, "columns": {"date": 1, "amount": 2, "payee": 3}, "column_count": 3})
    out = outcomes(data, r)
    assert isinstance(out[0], Line)
    assert out[0].payee.text == "SHOP A"
    assert isinstance(out[1], Rejected)  # the escape is a line break: listed, as a CSV cell holding one
    assert out[1].why == "cell_has_line_break"


@pytest.mark.parametrize(
    "rows",
    ['<row r="1"><c r="XFE1"/></row>', '<row r="1"><c r="B1"/><c r="A1"><v>1</v></c></row>'],
    ids=["empty-past-xfd", "empty-out-of-order"],
)
def test_empty_cells_are_checked_as_any_cell_is(rows: str) -> None:
    assert refused(sheets.with_sheet_xml(rows)) in (NOT_VALID, OUT_OF_ORDER)


# --- fix round 2 ------------------------------------------------------------------------------------------------------

DATE_CELL = '<c r="A{n}" t="inlineStr"><is><t>02-03-2026</t></is></c>'


def dated(n: int, *cells: str) -> str:
    return f'<row r="{n}">{DATE_CELL.format(n=n)}{"".join(cells)}</row>'


def with_styles(data: bytes, formats: list[tuple[int, str]], xfs: list[int]) -> bytes:
    """`data` with a styles part: number formats `[(id, code)]` and cell formats `[numFmtId]` (format 0: General)."""
    codes = "".join(f'<numFmt numFmtId="{i}" formatCode={quoteattr(c)}/>' for i, c in formats)
    cells = "".join(f'<xf numFmtId="{i}"/>' for i in [0, *xfs])
    styles = f"<styleSheet {NS}><numFmts>{codes}</numFmts><cellXfs>{cells}</cellXfs></styleSheet>"
    return sheets.with_members(data, xl__styles_xml=styles.encode())


DC = {"name": "D", "columns": {"date": 1, "amount_debit": 2, "amount_credit": 3}, "column_count": 3}
DC["date_format"] = "%d-%m-%Y"


def test_a_number_format_longer_than_excel_allows_is_refused() -> None:
    """R2-1, RT N3: a 200,000-character format cost 0.38 s for every numeric cell that used it."""
    rows = dated(1, '<c r="B1" s="1"><v>5</v></c>')
    long = with_styles(sheets.with_sheet_xml(rows, calc=False), [(164, "0" * 256)], [164])
    assert (
        refused(long, rule(DATED))
        == "The file is not a valid spreadsheet: a number format is longer than 255 characters."
    )
    fits = with_styles(sheets.with_sheet_xml(rows, calc=False), [(164, "0." + "0" * 253)], [164])
    # the format is read; the amount it shows has 254 digits, more than an amount may have (S1503: `amount_too_long`)
    assert [o.why for o in outcomes(fits, rule(DATED)) if isinstance(o, Rejected)] == ["amount_too_long"]
    shorter = with_styles(sheets.with_sheet_xml(rows, calc=False), [(164, "0." + "0" * 60)], [164])
    assert len(lines(shorter, rule(DATED))) == 1


def test_each_cell_formats_facts_are_worked_out_once_never_per_cell(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    real = spreadsheet.number_format

    def counting(code: str) -> object:
        calls.append(code)
        return real(code)

    monkeypatch.setattr(spreadsheet, "number_format", counting)
    rows = "".join(dated(n, f'<c r="B{n}" s="1"><v>{n}</v></c>') for n in range(1, 201))
    data = with_styles(sheets.with_sheet_xml(rows, calc=False), [(164, "#,##0.00")], [164])
    assert len(lines(data, rule(DATED))) == 200
    assert len(calls) <= 4  # once per cell format and for General, when the styles are read; never per cell per pass


@pytest.mark.parametrize(
    "cell",
    [
        f'<c r="B{"0" * 5000}1"><v>5</v></c>',  # R2-2 (i): `int` refuses 4,300 digits
        '<c r="B1"><v>1E+1000000</v></c>',  # R2-2 (ii), RT N1: decimal.Overflow
        '<c r="B1"><v>-1E+1000000</v></c>',
        '<c r="B1"><v>9.999999999999999E+999999</v></c>',
        '<c r="B1"><v>1E+400</v></c>',  # R2-4: beyond a double, read as a 401-digit amount
        '<c r="B1"><v>1E-999999999</v></c>',  # R2-4: read as 0
        '<c r="B1"><v>1E-400</v></c>',
        f'<c r="B1"><v>{"9" * 400}</v></c>',  # a whole number beyond a double
    ],
    ids=["row-digits", "overflow", "overflow-negative", "emax", "1e400", "tiny", "1e-400", "400-digits"],
)
def test_a_cell_a_spreadsheet_cannot_hold_is_refused_never_an_internal_error(cell: str) -> None:
    assert refused(sheets.with_sheet_xml(dated(1, cell), calc=False), rule(DATED)) == DAMAGED


def test_a_serial_far_past_any_date_is_refused_at_once() -> None:
    """R2-2 (iii): `1E+999999` under a date format took 32 s for one cell before its refusal."""
    rows = '<row r="1"><c r="A1" s="1"><v>1E+300</v></c><c r="B1"><v>5</v></c></row>'
    data = with_styles(sheets.with_sheet_xml(rows, calc=False), [], [14])
    out = outcomes(data, rule(DATED))
    assert isinstance(out[0], Rejected)  # a serial that names no day is written as a number: the date column lists it
    assert out[0].why == "date_not_in_format"


def test_a_part_declaring_an_encoding_python_does_not_know_is_refused() -> None:
    """RT N2: the parser's LookupError escaped as an internal error."""
    xml = sheets.SHEET_XML.format(rows=dated(1, '<c r="B1"><v>5</v></c>')).replace(
        'encoding="UTF-8"', 'encoding="x-nope"'
    )
    data = sheets.with_members(xlsx(Sheet("S", [["x"]])), xl__worksheets__sheet1_xml=xml.encode())
    assert refused(data, rule(DATED)) == DAMAGED


@pytest.mark.parametrize("saved", ["<v/>", "<v></v>"], ids=["self-closed", "empty"])
def test_a_formula_with_an_empty_saved_value_is_listed_never_a_zero_line(saved: str) -> None:
    """R2-3, RT N5: openpyxl writes `<f>...</f><v/>`; beside a credit of 0 it read as a 0 line."""
    rows = dated(1, f'<c r="B1"><f>SUM(1,2)</f>{saved}</c>', '<c r="C1"><v>0</v></c>')
    out = outcomes(sheets.with_sheet_xml(rows, calc=False), rule(DC))
    assert isinstance(out[0], Rejected)
    assert (out[0].column, out[0].why) == (2, "formula_no_saved_value")


def test_a_text_formula_whose_saved_result_is_empty_is_an_empty_text() -> None:
    rows = dated(1, '<c r="B1"><v>-5</v></c>', '<c r="C1" t="str"><f>""</f><v/></c>')
    r = rule({**DATED, "columns": {"date": 1, "amount": 2, "payee": 3}, "column_count": 3})
    out = outcomes(sheets.with_sheet_xml(rows, calc=False), r)
    assert isinstance(out[0], Line)
    assert out[0].payee.text == ""


@pytest.mark.parametrize(
    "code",
    [
        "\\(#,##0.00\\);#,##0.00",  # Excel's stored form of literal parentheses
        '"("#,##0.00")";#,##0.00',
        "\\-#,##0.00;#,##0.00",
        "_(* \\(#,##0.00\\);_(* #,##0.00_)",
        '"Debit Card "#,##0.00',  # RT3-2: a side word among other words is no side: judged as a sign, listed
        '#,##0.00" Dr Card"',
    ],
)
def test_a_sign_a_format_shows_in_excels_stored_forms_is_listed(code: str) -> None:
    """RT N4: escaped and quoted parentheses and an escaped minus on +500 read as +500 (listed). RT3-2 (S0321 fix
    round 1): quoted text holding a debit word among other words is no side the word names; it is judged as a sign,
    so it is listed (loud, never a wrong amount), under `flip` too."""
    data = with_styles(
        sheets.with_sheet_xml(dated(1, '<c r="B1" s="1"><v>500</v></c>'), calc=False), [(164, code)], [164]
    )
    for sign in ("as_written", "flip"):
        out = outcomes(data, rule(DATED, sign=sign))
        assert isinstance(out[0], Rejected), (sign, out[0])
        assert out[0].why == "format_sign_differs"


@pytest.mark.parametrize(
    "code",
    [
        '#,##0.00 "Debit";#,##0.00 "Credit"',
        '#,##0.00" DR";#,##0.00" CR"',
        '[Blue]#,##0.00 "Dr";[Red]#,##0.00 "Cr"',
        '"Rs. "#,##0.00" Dr";"Rs. "#,##0.00" Cr"',  # a currency mark beside the word keeps it a side
        '"INR "#,##0.00" Dr";"INR "#,##0.00" Cr"',
    ],
)
def test_a_side_word_in_excels_stored_forms_names_its_side(code: str) -> None:
    """RT N4, owner 2026-12-13 "(b) for F1": the word Debit (Dr, DR) on +500 is money out under any rule `sign`."""
    data = with_styles(
        sheets.with_sheet_xml(dated(1, '<c r="B1" s="1"><v>500</v></c>'), calc=False), [(164, code)], [164]
    )
    for sign in ("as_written", "flip"):
        assert [o.amount for o in outcomes(data, rule(DATED, sign=sign)) if isinstance(o, Line)] == [D("-500.00")]


def test_a_scientific_formats_exponent_sign_is_no_sign() -> None:
    """RT N13: `0.00E-00` on a positive value was listed."""
    data = with_styles(
        sheets.with_sheet_xml(dated(1, '<c r="B1" s="1"><v>500</v></c>'), calc=False), [(164, "0.00E-00")], [164]
    )
    assert [amount for _, _, amount, _, _ in lines(data, rule(DATED))] == [D("500")]


@pytest.mark.parametrize("escape", ["_xD800_", "_xDFFF_", "_xDBFF__xDC00_"], ids=["high", "low", "pair"])
def test_an_escape_that_writes_no_character_is_refused(escape: str) -> None:
    """RT N7: a lone surrogate reached the payee and could not be encoded; Excel writes none (a pair of escapes is
    two lone halves, never a character, in its escapes)."""
    rows = dated(1, '<c r="B1"><v>-5</v></c>', '<c r="C1" t="s"><v>0</v></c>')
    data = sheets.with_shared_strings(sheets.with_sheet_xml(rows, calc=False), f"<si><t>Shop {escape} x</t></si>")
    r = rule({**DATED, "columns": {"date": 1, "amount": 2, "payee": 3}, "column_count": 3})
    assert refused(data, r) == "The file is not a valid spreadsheet: a cell holds a character that is no text."


def test_a_shared_string_longer_than_a_cell_allows_is_refused_even_unused() -> None:
    """R2-5: the shared strings' own 32,767 check had no test."""
    letters = random.Random(9)  # noqa: S311 (test data)
    long = "".join(letters.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(32768))
    data = sheets.with_shared_strings(
        sheets.with_sheet_xml(dated(1, '<c r="B1"><v>-5</v></c>'), calc=False), f"<si><t>{long}</t></si>"
    )
    assert refused(data, rule(DATED)) == NOT_VALID


@pytest.mark.parametrize(
    ("part", "content"),
    [
        ("strings", "<t>9</t><si><t>500</t></si>"),  # RT N8: a stray <t> joined the next string (9500)
        ("strings", "<si><t>5</t><x/></si>"),
        ("sheet", dated(1, '<c r="B1"><v>5<x/>00</v></c>')),  # RT N9: read as 5
        ("sheet", dated(1, '<c r="B1"><v xmlns="urn:x">500</v></c>')),
        ("sheet", dated(1, '<c r="B1"><v>5</v></c>') + '<row r="2" xmlns=""><c r="B2"><v>6</v></c></row>'),  # RT N10
        (
            "sheet",
            dated(1, '<c r="B1"><v>5</v></c>') + '<row xmlns="http://purl.oclc.org/ooxml/spreadsheetml/main" r="2"/>',
        ),
        ("sheet", dated(1, '<c xmlns="urn:x" r="B1"><v>5</v></c>')),
        ("sheet", dated(1, '<c r="B1"><v>5</v><junk/></c>')),
        ("sheet", dated(1, '<c r="B1" t="inlineStr"><is><t>5</t><x/></is></c>')),
        ("sheet", dated(1, '<c r="B1"><v>5</v><v>500</v></c>')),  # the last one won
        ("sheet", dated(1, '<c r="B1"><f>1</f><f>2</f><v>5</v></c>')),
    ],
    ids=[
        "stray-t",
        "si-junk",
        "v-child",
        "v-namespace",
        "row-no-namespace",
        "row-strict",
        "c-namespace",
        "c-junk",
        "is-junk",
        "two-values",
        "two-formulas",
    ],
)
def test_an_element_the_reader_does_not_expect_in_its_own_parts_is_refused(part: str, content: str) -> None:
    """RT N8-N10: the parts the reader owns are read strictly, never partly."""
    if part == "strings":
        data = sheets.with_shared_strings(
            sheets.with_sheet_xml(dated(1, '<c r="B1" t="s"><v>0</v></c>'), calc=False), content
        )
    else:
        data = sheets.with_sheet_xml(content, calc=False)
    assert refused(data, rule(DATED)) == DAMAGED


@pytest.mark.parametrize("number", [41, 42, 43, 44])
def test_the_accounting_built_in_formats_show_their_scale(number: int) -> None:
    """RT N11: 43 is Excel's Comma style; Excel never writes a built-in into numFmts."""
    data = with_styles(sheets.with_sheet_xml(dated(1, '<c r="B1" s="1"><v>1234.5</v></c>'), calc=False), [], [number])
    got = [str(amount) for _, _, amount, _, _ in lines(data, rule(DATED, default_currency="INR"))]
    # 41 and 42 show no decimals (`1,235`, as v0.3 read it); an INR amount keeps its paise (owner, 2026-12-13, S0320)
    assert got == ["1234.50"]
    got = [str(amount) for _, _, amount, _, _ in lines(data, rule(DATED))]
    # a rule without a currency: the stored value, never rounded (S0320 fix round 1, V2/F3)
    assert got == (["1234.50"] if number in (43, 44) else ["1234.5"])


def test_a_relationship_id_named_like_a_part_kind_is_only_an_id() -> None:
    """RT's note: ids and kinds shared one table, so a relationship named `styles` could stand for the styles part."""
    files = sheets.members(xlsx(Sheet("S", [["02-03-2026", Fmt(-1.5, "0.00")]])))
    for name in ("xl/workbook.xml", "xl/_rels/workbook.xml.rels"):
        files[name] = files[name].replace(b'"rId1"', b'"styles"')
    got = lines(sheets.rezip(files), rule(DATED))
    assert [str(amount) for _, _, amount, _, _ in got] == ["-1.50"]


def test_a_stale_formula_says_how_to_make_it_readable() -> None:
    """Verifier's note: an xlsxwriter-made statement lists every formula money cell until it is saved again."""
    rows = dated(1, '<c r="B1"><f>1+1</f><v>2</v></c>')
    out = outcomes(sheets.with_sheet_xml(rows), rule(DATED))
    assert isinstance(out[0], Rejected)
    assert "save it" in out[0].message


def _nines(digits: int) -> str:
    return "9" * digits


def _exponent(mantissa: str, sign: str, digits: str) -> str:
    return f"{mantissa}E{sign}{digits}"


HUGE_EXPONENTS = st.builds(
    _exponent,
    st.sampled_from(["1", "0", "1.5", "-9.99"]),
    st.sampled_from(["", "+", "-"]),
    st.integers(min_value=4, max_value=25).map(_nines),  # RT3-4: 4 to 25 digits
)
HOSTILE_VALUES = st.one_of(
    HUGE_EXPONENTS,
    st.sampled_from(
        [
            "5",
            "-5",
            "",
            "1E+1000000",
            "1E+400",
            "1E-999999999",
            "0x10",
            "1_000",
            "\N{ARABIC-INDIC DIGIT FIVE}",
            "NaN",
            "inf",
            "9" * 400,
            "46083",
            "60",
            "0",
            "-1",
            "2958466",
            "1E+300",
            "5 Dr",
            "&#53;",
            "T",
            "#N/A",
            "true",
            "2026-03-02T23:30:00+05:30",
            "2026-13-40",
            "_xD800_",
            "999999999999",
            "abc",
            "9E+308",
            "1.7976931348623157E+308",
            "4E-324",
        ]
    ),
)
HOSTILE_REFS = st.sampled_from(
    ["B1", "XFD1", "XFE1", "A1", "B" + "0" * 5000 + "1", "ZZZZ1", "b1", "$B$1", "1B", "", None]
)
HOSTILE_TYPES = st.sampled_from(["n", "s", "str", "b", "e", "d", "inlineStr", "zz", None])
HOSTILE_STYLES = st.sampled_from([None, "0", "1", "2", "99", "-1", "x", "9" * 20])
HOSTILE_FORMATS = st.sampled_from(
    ["0.00", "dd-mm-yyyy", "[h]", "0.00E-00", "\\(0\\)", "[<0]0", '"Dr"0', ";;;", "[", '"', "\\"]
)


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    st.lists(
        st.tuples(HOSTILE_REFS, HOSTILE_TYPES, HOSTILE_STYLES, HOSTILE_VALUES, st.booleans(), st.booleans()),
        min_size=1,
        max_size=4,
    ),
    HOSTILE_FORMATS,
    st.booleans(),
)
@example([("B1", "n", "2", "1E+9999999999999999999", False, False)], "0.00", False)  # RT3-1, the red team's crash
@example([("B1", None, None, "0E-9999999999999999999", True, False)], "dd-mm-yyyy", True)
def test_every_fault_a_hostile_cell_can_raise_is_a_named_refusal(
    cells: list[tuple[str | None, str | None, str | None, str, bool, bool]], code: str, stale: bool
) -> None:
    """EP-13 (R2-2, RT N1, N2): a file's fault is a refusal or a listed row, never an internal error."""
    xml_cells: list[str] = []
    for ref, kind, style, value, formula, inline in cells:
        attrs = "".join(f' {k}="{v}"' for k, v in (("r", ref), ("t", kind), ("s", style)) if v is not None)
        body = ("<f>1+1</f>" if formula else "") + (f"<is><t>{value}</t></is>" if inline else f"<v>{value}</v>")
        xml_cells.append(f"<c{attrs}>{body}</c>")
    data = with_styles(sheets.with_sheet_xml(dated(1, *xml_cells), calc=stale), [(164, code)], [164, 14])
    with contextlib.suppress(UnreadableFile):
        _read_all(data, rule(DATED))


@pytest.mark.parametrize("method", [zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED], ids=["deflate", "stored"])
def test_a_file_with_bytes_changed_anywhere_is_read_or_refused_never_an_internal_error(method: int) -> None:
    """EP-13 (R2-2, RT N1, N2): a byte fuzz over the archive and its parts. A stated member place before the file
    raised zipfile's `ValueError` (a negative seek) before fix round 2."""
    base = sheets.rezip(
        sheets.members(xlsx(Sheet("S", [["Date", "Amount"], ["02-03-2026", Fmt(-1.5, "0.00")]]))), method
    )
    flips = random.Random(1)  # noqa: S311 (test data)
    for _ in range(1500):
        data = bytearray(base)
        for _ in range(flips.randint(1, 4)):
            data[flips.randrange(len(data))] = flips.randrange(256)
        with contextlib.suppress(UnreadableFile):
            _read_all(bytes(data), rule(DATED))


# --- fix round 3 ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [
        "1E+9999999999999999999",
        "0E+9999999999999999999",
        "0E-9999999999999999999",
        "1.5E-99999999999999999999",
        "1E+1000",
    ],
)
@pytest.mark.parametrize("style", [None, "1"], ids=["general", "date"])
def test_an_exponent_past_any_double_is_refused_never_an_internal_error(value: str, style: str | None) -> None:
    """RT3-1: `Decimal()` raised InvalidOperation for an exponent past libmpdec's limit; the red team's fuzz found it in
    a LibreOffice file (`<c r="A4" s="2" t="n"><v>1E+9999999999999999999</v></c>`, s naming a date format)."""
    s = f' s="{style}"' if style else ""
    rows = f'<row r="4"><c r="A4"{s} t="n"><v>{value}</v></c><c r="B4"><v>5</v></c></row>'
    data = with_styles(sheets.with_sheet_xml(rows, calc=False), [], [14])
    assert refused(data, rule(DATED)) == DAMAGED


SHEET_OPEN = '<?xml version="1.0" encoding="UTF-8"?><worksheet ' + NS + ">"


def sheet_with(inner: str, after: str = "") -> bytes:
    xml = f"{SHEET_OPEN}<sheetData>{inner}</sheetData>{after}</worksheet>"
    return sheets.with_members(sheets.with_sheet_xml("", calc=False), xl__worksheets__sheet1_xml=xml.encode())


ROW1 = dated(1, '<c r="B1"><v>-5</v></c>')
ROW2 = dated(2, '<c r="B2"><v>-900</v></c>')


@pytest.mark.parametrize(
    ("data", "outcome"),
    [
        (lambda: sheet_with(ROW1, f'<extLst><ext uri="{{x}}">{ROW2}</ext></extLst>'), "only row 1"),
        (lambda: sheet_with(ROW1, f"<foo>{ROW2}</foo>"), "refused"),
        (lambda: sheet_with(ROW1, f"<sheetData>{ROW2}</sheetData>"), "refused"),
        (
            lambda: sheet_with(
                f'<row r="1">{DATE_CELL.format(n=1)}'
                '<extLst><ext uri="{x}"><c r="B1"><v>-900</v></c></ext></extLst></row>'
            ),
            "no amount",
        ),
        (
            lambda: sheet_with(
                f'<row r="1">{DATE_CELL.format(n=1)}<c r="B1"><v>-5</v>'
                '<extLst><ext uri="{x}"><c r="C1"><v>-900</v></c></ext></extLst></c></row>'
            ),
            "only row 1",
        ),
        (lambda: sheet_with(dated(1, '<c r="B1"><v>-5</v><is><t>-500</t></is></c>')), "refused"),
        (lambda: sheet_with(dated(1, '<c r="B1" t="inlineStr"><is><t>-5</t></is><v>-500</v></c>')), "refused"),
        (lambda: sheet_with(dated(1, '<c r="B1" t="inlineStr"><is><t>-5</t><t>00</t></is></c>')), "refused"),
    ],
    ids=[
        "row-in-extLst",
        "row-in-stray",
        "second-sheetData",
        "cell-in-row-extLst",
        "cell-in-cell-extLst",
        "v-and-is",
        "is-and-v",
        "is-two-t",
    ],
)
def test_the_reader_acts_only_on_elements_at_their_schema_positions(data: Callable[[], bytes], outcome: str) -> None:
    """V3-1, V3-4 (the verifier's probe_tree.py): an extLst's content is never read; a row elsewhere, a second
    sheetData, or a cell with a value and an inline string refuse the file."""
    if outcome == "refused":
        assert refused(data(), rule(DATED)) == DAMAGED
        return
    out = outcomes(data(), rule(DATED))
    got = [(o.row, o.amount) for o in out if isinstance(o, Line)]
    assert got == ([(1, D("-5"))] if outcome == "only row 1" else [])
    if outcome == "no amount":
        assert isinstance(out[0], Rejected)
        assert out[0].why == "amount_missing"


PAYEE = {**DATED, "columns": {"date": 1, "amount": 2, "payee": 3}, "column_count": 3}


@pytest.mark.parametrize(
    ("strings", "outcome"),
    [
        ('<extLst><ext uri="{x}"><si><t>WRONG PAYEE</t></si></ext></extLst><si><t>Shop</t></si>', "Shop"),
        ('<extLst><ext uri="{x}"><t>EVIL </t></ext></extLst><si><t>Shop</t></si>', "Shop"),
        ("<si><t>Sh</t><t>op</t></si>", "refused"),
        ('<si><t>Shop</t><rPh sb="0" eb="1"><r><t>x</t></r></rPh></si>', "refused"),
        ("<si><r><t>Sh</t></r><t>op</t></si>", "refused"),
        ("<si><r><rPr><b><x/></b></rPr><t>Shop</t></r></si>", "refused"),  # a run property holds nothing
        ('<si><t>Shop</t><extLst><ext uri="{x}"/></extLst></si>', "refused"),  # no extLst stands in a string
    ],
    ids=["si-in-extLst", "t-in-extLst", "two-t", "run-in-phonetic", "t-after-run", "rPr-grandchild", "si-extLst"],
)
def test_shared_strings_are_read_only_at_their_schema_positions(strings: str, outcome: str) -> None:
    base = sheets.with_sheet_xml(dated(1, '<c r="B1"><v>-5</v></c>', '<c r="C1" t="s"><v>0</v></c>'), calc=False)
    data = sheets.with_shared_strings(base, strings)
    if outcome == "refused":
        assert refused(data, rule(PAYEE)) == DAMAGED
        return
    assert [payee for _, _, _, payee, _ in lines(data, rule(PAYEE))] == [outcome]


@pytest.mark.parametrize(
    ("strings", "payee"),
    [
        (
            '<si><t>\N{CJK UNIFIED IDEOGRAPH-6771}</t><rPh sb="0" eb="1"><t>TOU</t></rPh><phoneticPr fontId="1"/></si>',
            "\N{CJK UNIFIED IDEOGRAPH-6771}",
        ),
        (
            '<si><r><rPr><b/><sz val="11"/><color theme="1"/><rFont val="Calibri"/><family val="2"/>'
            '<scheme val="minor"/></rPr><t>Sh</t></r><r><rPr><i/></rPr><t>op</t></r></si>',
            "Shop",
        ),
        ('<si><t>Shop</t></si><extLst><ext uri="{x}"><x:y xmlns:x="urn:x"/></ext></extLst>', "Shop"),
        ('<si><t xml:space="preserve"> Shop </t></si>', "Shop"),
    ],
    ids=["japanese-phonetic", "excel-run-properties", "sst-extLst", "space-preserved"],
)
def test_the_shapes_excel_writes_read(strings: str, payee: str) -> None:
    """V3-7: accept-tests, so a stricter tree that refuses a real producer's shape fails here."""
    base = sheets.with_sheet_xml(dated(1, '<c r="B1"><v>-5</v></c>', '<c r="C1" t="s"><v>0</v></c>'), calc=False)
    assert [p for _, _, _, p, _ in lines(sheets.with_shared_strings(base, strings), rule(PAYEE))] == [payee]


def test_a_cells_and_a_rows_extensions_are_read_past() -> None:
    rows = (
        f'<row r="1" xmlns:x14ac="http://schemas.microsoft.com/office/spreadsheetml/2009/9/ac" x14ac:dyDescent="0.25">'
        f'{DATE_CELL.format(n=1)}<c r="B1"><v>-5</v><extLst><ext uri="{{x}}"><x:y xmlns:x="urn:x"/></ext></extLst></c>'
        f'<extLst><ext uri="{{x}}"/></extLst></row>'
    )
    after = '<extLst><ext uri="{x}"><x:z xmlns:x="urn:x"/></ext></extLst>'
    assert [amount for _, _, amount, _, _ in lines(sheet_with(rows, after), rule(DATED))] == [D("-5")]


def zip64(files: dict[str, bytes], target: str, offset: int | None = None, sizes: int | None = None) -> bytes:
    """An archive whose `target` member states, in a zip64 extra field, a local-header offset or sizes of its own."""
    out = bytearray()
    directory = bytearray()
    for name, data in files.items():
        packer = zlib.compressobj(6, zlib.DEFLATED, -15)
        packed = packer.compress(data) + packer.flush()
        crc, encoded, here = zlib.crc32(data), name.encode(), len(out)
        out += struct.pack("<IHHHHHIIIHH", 0x04034B50, 20, 0, 8, 0, 0, crc, len(packed), len(data), len(encoded), 0)
        out += encoded + packed
        extra, unpacked_field, packed_field, offset_field = b"", len(data), len(packed), here
        if name == target:
            values: list[int] = []
            if sizes is not None:
                unpacked_field = packed_field = 0xFFFFFFFF
                values += [sizes, sizes]
            if offset is not None:
                offset_field = 0xFFFFFFFF
                values.append(offset)
            extra = struct.pack("<HH", 1, 8 * len(values)) + b"".join(struct.pack("<Q", v) for v in values)
        directory += struct.pack(
            "<IHHHHHHIIIHHHHHII",
            0x02014B50,
            45,
            45,
            0,
            8,
            0,
            0,
            crc,
            packed_field,
            unpacked_field,
            len(encoded),
            len(extra),
            0,
            0,
            0,
            0,
            offset_field,
        )
        directory += encoded + extra
    start = len(out)
    out += directory
    out += struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, len(files), len(files), len(directory), start, 0)
    return bytes(out)


@pytest.mark.parametrize("target", ["xl/worksheets/sheet1.xml", "xl/workbook.xml", "_rels/.rels"])
@pytest.mark.parametrize(
    ("offset", "sizes"),
    [(2**63, None), (2**64 - 1, None), (2**40, None), (None, 2**63)],
    ids=["2^63", "2^64-1", "2^40", "sizes"],
)
def test_a_zip64_field_stating_a_far_place_or_size_is_refused(
    target: str, offset: int | None, sizes: int | None
) -> None:
    """V3-2: an offset of 2^63 made BytesIO.seek raise OverflowError, an internal error."""
    files = sheets.members(xlsx(Sheet("S", [["02-03-2026", -5]])))
    assert len(lines(zip64(files, ""), rule(DATED))) == 1  # the builder's own archive reads
    assert refused(zip64(files, target, offset, sizes), rule(DATED)) in (DAMAGED, EXPANDS)


DEBIT_CREDIT = {**DC}


@pytest.mark.parametrize(
    ("debit", "credit", "outcome"),
    [
        ('#,##0.00" Dr"', '#,##0.00" Cr"', "lines"),
        ('#,##0.00 "Debit"', '#,##0.00 "Credit"', "lines"),
        ("(#,##0.00)", "#,##0.00", "lines"),
        ('#,##0.00" Cr"', '#,##0.00" Dr"', "both listed"),
        ('#,##0.00 "Credit"', "(#,##0.00)", "both listed"),
    ],
    ids=["dr-cr", "debit-credit", "parens-on-debits", "swapped", "swapped-words"],
)
def test_a_split_layouts_columns_may_show_their_own_side(debit: str, credit: str, outcome: str) -> None:
    """V3-6: a Debit column labelled Dr, Debit or in parentheses agrees with its side; only a contradiction lists."""
    rows = dated(1, '<c r="B1" s="1"><v>500</v></c>') + dated(2, '<c r="C2" s="2"><v>700</v></c>')
    data = with_styles(sheets.with_sheet_xml(rows, calc=False), [(164, debit), (165, credit)], [164, 165])
    out = outcomes(data, rule(DC))
    if outcome == "lines":
        assert [o.amount for o in out if isinstance(o, Line)] == [D("-500.00"), D("700.00")]
    else:
        assert [getattr(o, "why", None) for o in out] == ["format_sign_differs", "format_sign_differs"]


def test_a_credit_mark_on_a_negative_credit_reads_as_the_credit_it_shows() -> None:
    """V3-6, owner 2026-12-13 "(b) for F1" (S0321 fix round 1): in a credit column a credit mark agrees with the side,
    so it is no format fault; the format shows the stored -700 as `700.00 Cr` (no minus), and the word names the side
    as written, so it reads +700.00, as the bank's CSV export `700.00 Cr` does. A format showing a minus with the word
    (`-700.00 Cr`) shows two signs, which is listed, as the CSV text `-700.00 Cr` is (S0321 fix round 2, V2-2)."""
    rows = dated(1, '<c r="C1" s="1"><v>-700</v></c>')
    data = with_styles(sheets.with_sheet_xml(rows, calc=False), [(164, '#,##0.00" Cr";#,##0.00" Cr"')], [164])
    assert [o.amount for o in outcomes(data, rule(DC)) if isinstance(o, Line)] == [D("700.00")]
    data = with_styles(sheets.with_sheet_xml(rows, calc=False), [(164, '#,##0.00" Cr";-#,##0.00" Cr"')], [164])
    out = outcomes(data, rule(DC))
    assert isinstance(out[0], Rejected)
    assert out[0].why == "amount_two_signs"


def test_a_boolean_formula_with_no_saved_value_is_listed_and_elsewhere_read_past() -> None:
    """V3-5: `<c t="b"><f>TRUE()</f><v/></c>` refused the whole file even in a memo column."""
    money = outcomes(sheets.with_sheet_xml(dated(1, '<c r="B1" t="b"><f>TRUE()</f><v/></c>'), calc=False), rule(DATED))
    assert isinstance(money[0], Rejected)
    assert money[0].why == "formula_no_saved_value"
    memo = {**DATED, "columns": {"date": 1, "amount": 2, "memo": 3}, "column_count": 3}
    rows = dated(1, '<c r="B1"><v>-5</v></c>', '<c r="C1" t="b"><f>TRUE()</f><v/></c>')
    assert [amount for _, _, amount, _, _ in lines(sheets.with_sheet_xml(rows, calc=False), rule(memo))] == [D("-5")]


def test_a_text_formula_with_an_empty_result_in_a_money_column_is_an_empty_amount_never_a_formula_fault() -> None:
    """V3-7 (ii): in a money column, an empty text result is listed as a dated row with no amount."""
    out = outcomes(sheets.with_sheet_xml(dated(1, '<c r="B1" t="str"><f>""</f><v/></c>'), calc=False), rule(DATED))
    assert isinstance(out[0], Rejected)
    assert out[0].why == "amount_missing"


# --- fix round 4 ------------------------------------------------------------------------------------------------------

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
TWO_SHEETS = (Sheet("A", [["02-03-2026", -5]]), Sheet("B", [["02-03-2026", -900]]))


def test_the_workbooks_sheets_are_read_only_at_their_schema_path() -> None:
    """R4-1 (i), (ii): a `<sheet>` in the workbook's extLst took sheet_index 0, or was found by name though Excel does
    not list it."""
    files = sheets.members(xlsx(*TWO_SHEETS))
    workbook = files["xl/workbook.xml"].decode()
    before = workbook.replace(
        "<sheets>", '<extLst><ext uri="{x}"><sheet name="Z" sheetId="9" r:id="rId2" /></ext></extLst><sheets>'
    )
    assert [a for _, _, a, _, _ in lines(sheets.rezip({**files, "xl/workbook.xml": before.encode()}), rule(DATED))] == [
        D("-5")
    ]
    hidden = workbook.replace(
        "</sheets>", '</sheets><extLst><ext uri="{x}"><sheet name="Hidden" sheetId="9" r:id="rId2" /></ext></extLst>'
    )
    data = sheets.rezip({**files, "xl/workbook.xml": hidden.encode()})
    assert refused(data, rule(DATED, sheet_name="Hidden")) == 'The spreadsheet has no sheet named "Hidden".'
    nested = workbook.replace(
        "</sheets>", '</sheets><definedNames><sheet name="C" sheetId="9" r:id="rId2" /></definedNames>'
    )
    data = sheets.rezip({**files, "xl/workbook.xml": nested.encode()})
    assert refused(data, rule(DATED, sheet_name="C")) == 'The spreadsheet has no sheet named "C".'


def test_the_styles_cell_formats_are_read_only_at_their_schema_path() -> None:
    """R4-1 (iii): a cellXfs in the styles' extLst, before the real one, moved every cell format; one inside any other
    element is not the styles' either."""
    rows = dated(1, '<c r="B1" s="1"><v>500</v></c>')
    real = (
        f'<styleSheet xmlns="{MAIN}"><numFmts><numFmt numFmtId="164" formatCode="(#,##0.00)"/></numFmts>'
        '<cellXfs><xf numFmtId="0"/><xf numFmtId="164"/></cellXfs></styleSheet>'
    )
    hidden = real.replace(
        "<cellXfs>",
        '<extLst><ext uri="{x}"><cellXfs><xf numFmtId="0"/><xf numFmtId="2"/></cellXfs></ext></extLst><cellXfs>',
        1,
    )
    hidden_formats = real.replace(
        "<numFmts>",
        '<extLst><ext uri="{x}"><numFmts><numFmt numFmtId="164" formatCode="0.00"/></numFmts></ext></extLst><numFmts>',
        1,
    )
    wrapped = real.replace(
        "<cellXfs>",
        '<x:w xmlns:x="urn:x"><cellXfs><xf numFmtId="0"/><xf numFmtId="2"/></cellXfs></x:w><cellXfs>',
        1,
    )
    wrapped_formats = real.replace(
        "</numFmts>",
        '</numFmts><x:w xmlns:x="urn:x"><numFmts><numFmt numFmtId="164" formatCode="0.00"/></numFmts></x:w>',
        1,
    )
    for styles in (real, hidden, hidden_formats, wrapped, wrapped_formats):
        data = sheets.with_members(sheets.with_sheet_xml(rows, calc=False), xl__styles_xml=styles.encode())
        out = outcomes(data, rule(DATED))
        assert isinstance(out[0], Rejected)
        assert out[0].why == "format_sign_differs"


@pytest.mark.parametrize(
    "xml",
    [
        f'<worksheet><sheetData xmlns="{MAIN}">{{row}}</sheetData></worksheet>',
        f'<worksheet xmlns="{MAIN}"><sheetData xmlns="">'
        f'<row xmlns="{MAIN}" r="1">{{cells}}</row></sheetData></worksheet>',
        f'<worksheet xmlns="{MAIN}"><sheetData><row xmlns="" r="1">{{cells}}</row></sheetData></worksheet>',
    ],
    ids=["no-namespace-root", "no-namespace-sheetData", "no-namespace-row"],
)
def test_an_element_in_no_namespace_is_not_the_main_namespaces(xml: str) -> None:
    """R4-3: an element with no namespace took its bare name, so a root `<worksheet>` without the main namespace, or a
    `<sheetData xmlns="">`, read main-namespace rows Excel would not show."""
    cells = DATE_CELL.format(n=1) + '<c r="B1"><v>-5</v></c>'
    sheet = xml.format(row=f'<row r="1">{cells}</row>', cells=cells)
    data = sheets.with_members(sheets.with_sheet_xml("", calc=False), xl__worksheets__sheet1_xml=sheet.encode())
    assert refused(data, rule(DATED)) == DAMAGED


def test_a_sheetData_in_another_namespace_holds_no_rows_the_reader_reads() -> None:
    """R4-5: a foreign `x:sheetData` with foreign rows is no sheet data; nothing in it is read."""
    sheet = (
        f'<worksheet xmlns="{MAIN}"><x:sheetData xmlns:x="urn:x"><x:row r="1"><x:c r="B1"><x:v>-5</x:v></x:c>'
        f"</x:row></x:sheetData><sheetData>{dated(2, '<c r="B2"><v>-7</v></c>')}</sheetData></worksheet>"
    )
    data = sheets.with_members(sheets.with_sheet_xml("", calc=False), xl__worksheets__sheet1_xml=sheet.encode())
    assert [amount for _, _, amount, _, _ in lines(data, rule(DATED))] == [D("-7")]


def test_a_text_before_a_run_is_refused() -> None:
    """R4-5: CT_Rst holds a text or runs, never both, in either order."""
    base = sheets.with_sheet_xml(dated(1, '<c r="B1"><v>-5</v></c>', '<c r="C1" t="s"><v>0</v></c>'), calc=False)
    assert refused(sheets.with_shared_strings(base, "<si><t>Sh</t><r><t>op</t></r></si>"), rule(PAYEE)) == DAMAGED


def styled(rows: str, codes: list[str]) -> bytes:
    return with_styles(
        sheets.with_sheet_xml(rows, calc=False),
        [(164 + i, c) for i, c in enumerate(codes)],
        [164 + i for i in range(len(codes))],
    )


def num_cell(ref: str, style: int, value: str) -> str:
    return f'<c r="{ref}" s="{style}"><v>{value}</v></c>'


def text_cell(ref: str, text: str) -> str:
    return f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>'


ACCOUNTING = '_(* #,##0.00_);_(* (#,##0.00);_(* "-"??_);_(@_)'
DR_CR: dict[str, object] = {**DATED, "columns": {"date": 1, "amount": 2, "dr_cr": 3}, "column_count": 3}
DR_CR["dr_cr_values"] = {"debit": "Dr", "credit": "Cr"}


@pytest.mark.parametrize(
    ("codes", "rows", "expected"),
    [
        (
            ['#,##0.00" Dr"', '#,##0.00" Cr"'],
            dated(1, num_cell("B1", 1, "500"), text_cell("C1", "Dr"))
            + dated(2, num_cell("B2", 2, "700"), text_cell("C2", "Cr")),
            ["-500.00", "700.00"],
        ),
        (["(#,##0.00)"], dated(1, num_cell("B1", 1, "500"), text_cell("C1", "Dr")), ["-500.00"]),
        (['#,##0.00" Cr"'], dated(1, num_cell("B1", 1, "500"), text_cell("C1", "Dr")), ["format_sign_differs"]),
        (['#,##0.00" Dr"'], dated(1, num_cell("B1", 1, "700"), text_cell("C1", "Cr")), ["format_sign_differs"]),
        (['#,##0.00" Cr"'], dated(1, num_cell("B1", 1, "500"), text_cell("C1", " dr ")), ["format_sign_differs"]),
    ],
    ids=["agreeing-labels", "parens-on-debit", "cr-on-debit-row", "dr-on-credit-row", "indicator-trimmed-any-case"],
)
def test_a_dr_cr_layouts_amount_label_is_judged_against_its_rows_indicator(
    codes: list[str], rows: str, expected: list[str]
) -> None:
    """R4-2: in a `dr_cr` layout an amount labelled with the side its row's indicator states reads (a CSV `500.00 Dr`
    there reads too); only a label contradicting the indicator lists the row."""
    out = outcomes(styled(rows, codes), rule(DR_CR))
    assert [str(o.amount) if isinstance(o, Line) else getattr(o, "why", None) for o in out] == expected


@pytest.mark.parametrize(
    ("code", "rows", "expected"),
    [
        (
            '#,##0.00" Dr";#,##0.00" Cr"',
            dated(1, num_cell("B1", 1, "500")) + dated(2, num_cell("B2", 1, "-200")),
            ["-500.00", "200.00"],
        ),
        ('#,##0.00" Cr";#,##0.00" Dr"', dated(1, num_cell("B1", 1, "500")), ["500.00"]),
        (
            ACCOUNTING,
            dated(1, num_cell("B1", 1, "500")) + dated(2, num_cell("B2", 1, "-200")),
            ["-500.00", "200.00"],
        ),
        ("(#,##0.00);#,##0.00", dated(1, num_cell("B1", 1, "500")), ["format_sign_differs"]),
        (
            "+#,##0.00;-#,##0.00",
            dated(1, num_cell("B1", 1, "500")) + dated(2, num_cell("B2", 1, "-200")),
            ["-500.00", "200.00"],
        ),
    ],
    ids=[
        "card-labels-agree",
        "cr-word-names-money-in",
        "parentheses-are-the-numbers-sign",
        "parentheses-on-positive",
        "plus-and-minus",
    ],
)
def test_under_sign_flip_a_shown_side_is_judged_after_the_flip(code: str, rows: str, expected: list[str]) -> None:
    """R4-2: a card statement's charges are positive in the file and shown Dr; under `sign: flip` they are money out,
    as Dr says. A Dr or Cr word names its side as written, whatever the stored sign (owner, 2026-12-13: "(b) for F1"):
    a +500 shown `500.00 Cr` is money in. Parentheses or a minus are the number's own sign in the file, before any
    flip: a payment of -200 shown `(200.00)` agrees with its value, a +500 shown `(500.00)` does not."""
    out = outcomes(styled(rows, [code]), rule(DATED, sign="flip"))
    assert [str(o.amount) if isinstance(o, Line) else getattr(o, "why", None) for o in out] == expected


def test_under_sign_flip_a_plain_formats_own_minus_is_no_side() -> None:
    """R4-2: a one-section format writes a negative value's own minus; under `flip` that is no side to contradict."""
    rows = dated(1, num_cell("B1", 1, "500")) + dated(2, num_cell("B2", 1, "-200"))
    out = outcomes(styled(rows, ["#,##0.00"]), rule(DATED, sign="flip"))
    assert [str(o.amount) for o in out if isinstance(o, Line)] == ["-500.00", "200.00"]


@pytest.mark.parametrize(
    "columns",
    [{"date": 1, "amount_debit": 2, "amount_credit": 3, "balance": 4}, {"date": 1, "amount": 2, "balance": 4}],
    ids=["split", "single"],
)
def test_a_balance_labelled_dr_is_never_a_sign_fault(columns: dict[str, int]) -> None:
    """R4-2: an unsigned overdraft balance shown `75.00 Dr` is the balance's own label, not a transaction's side."""
    rows = dated(
        1, '<c r="B1"><v>-500</v></c>' if "amount" in columns else '<c r="B1"><v>500</v></c>', num_cell("D1", 1, "75")
    )
    out = outcomes(styled(rows, ['#,##0.00" Dr"']), rule({**DATED, "columns": columns, "column_count": 4}))
    assert isinstance(out[0], Line)
    assert out[0].amount == D("-500")


@pytest.mark.parametrize(
    ("code", "value", "expected"),
    [
        ('#,##0.00" Dr";#,##0.00" Cr"', "500", ["-500", "200"]),  # a word alone (Dr on a positive): any side
        ('#,##0.00" Cr";#,##0.00" Dr"', "500", ["-500", "200"]),
        (ACCOUNTING, "-75", ["-500", "200"]),  # its own sign shown
        ("(#,##0.00);#,##0.00", "75", ["format_sign_differs", "200"]),  # a sign it does not have
    ],
    ids=["dr-word", "cr-word", "own-sign", "parentheses-on-positive"],
)
def test_a_balance_is_judged_by_its_sign_never_by_a_side_word(code: str, value: str, expected: list[str]) -> None:
    """R4-2: a Balance column's Dr or Cr labels the balance, so no word there lists a row; parentheses on a positive
    balance still show a number it does not hold, under any rule `sign`."""
    rows = dated(1, '<c r="B1"><v>-500</v></c>', num_cell("C1", 1, value)) + dated(2, '<c r="B2"><v>200</v></c>')
    for sign in ("as_written", "flip"):
        r = rule({**DATED, "columns": {"date": 1, "amount": 2, "balance": 3}, "column_count": 3, "sign": sign})
        out = outcomes(styled(rows, [code]), r)
        got = [str(o.amount) if isinstance(o, Line) else getattr(o, "why", None) for o in out]
        flipped = [g if g == "format_sign_differs" else str(-D(g)) for g in expected]
        assert got == (expected if sign == "as_written" else flipped)


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ('#,##0.00" Dr";#,##0.00" Cr"', ["-500.00", "200.00"]),  # +500 Dr, -200 Cr: the words name the sides
        ('#,##0.00" Cr";#,##0.00" Dr"', ["500.00", "-200.00"]),
        (ACCOUNTING, ["500.00", "-200.00"]),
    ],
    ids=["dr-on-positive", "cr-on-positive", "accounting"],
)
def test_as_written_a_shown_side_is_judged_against_the_value(code: str, expected: list[str]) -> None:
    """R4-2, owner 2026-12-13 "(b) for F1": without `flip` too, a Dr or Cr word names its side as written: +500 shown
    `500.00 Dr` is money out and -200 shown `200.00 Cr` money in, as the user sees them (they were listed before)."""
    rows = dated(1, num_cell("B1", 1, "500")) + dated(2, num_cell("B2", 1, "-200"))
    out = outcomes(styled(rows, [code]), rule(DATED))
    assert [str(o.amount) if isinstance(o, Line) else getattr(o, "why", None) for o in out] == expected


def test_a_dr_cr_indicator_the_rule_does_not_name_is_listed_once_for_itself() -> None:
    """R4-2: an indicator outside `dr_cr_values` leaves the shown side unjudged; the CSV rules list the row."""
    out = outcomes(styled(dated(1, num_cell("B1", 1, "500"), text_cell("C1", "Xx")), ['#,##0.00" Dr"']), rule(DR_CR))
    assert isinstance(out[0], Rejected)
    assert out[0].why == "dr_cr_unknown"


@pytest.mark.parametrize(
    "workbook",
    [
        '<workbook xmlns:r="{r}"><sheets><sheet name="A" sheetId="1" r:id="rId1"/></sheets></workbook>',
        '<workbook xmlns="urn:x" xmlns:r="{r}"><sheets><sheet name="A" sheetId="1" r:id="rId1"/></sheets></workbook>',
    ],
    ids=["no-namespace", "foreign-namespace"],
)
def test_a_workbook_root_outside_the_main_namespace_is_refused(workbook: str) -> None:
    """R4-3, R4-5: the workbook's root is the main namespace's `workbook`, as the sheet's is."""
    files = sheets.members(xlsx(TWO_SHEETS[0]))
    doc_rels = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    data = sheets.rezip({**files, "xl/workbook.xml": workbook.format(r=doc_rels).encode()})
    assert refused(data, rule(DATED)) == DAMAGED


def test_a_sign_faults_reason_says_what_disagrees() -> None:
    """R4-4: the reason is true whether the value or only its column contradicts the shown side."""
    rows = dated(1, '<c r="C1" s="1"><v>-700</v></c>')
    out = outcomes(styled(rows, ["0.00;(0.00)"]), rule(DC))
    assert isinstance(out[0], Rejected)
    assert out[0].why == "format_sign_differs"
    assert out[0].message == (
        "The cell's format shows a debit or credit (such as Dr or parentheses) that disagrees with its column or with "
        "the amount's sign."
    )


@pytest.mark.parametrize("where", ["before", "after"])
def test_a_relationship_is_read_only_as_a_child_of_its_parts_root(where: str) -> None:
    """R4-1's rule for every part read: a `Relationship` inside another element is not the part's, so it never
    redirects a sheet's id."""
    files = sheets.members(xlsx(*TWO_SHEETS))
    rels = files["xl/_rels/workbook.xml.rels"].decode()
    stray = (
        '<x:w xmlns:x="urn:x"><Relationship Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
        'worksheet" Target="/xl/worksheets/sheet2.xml" Id="rId1" /></x:w>'
    )
    moved = (
        rels.replace("<Relationship ", stray + "<Relationship ", 1)
        if where == "before"
        else (rels.replace("</Relationships>", stray + "</Relationships>"))
    )
    data = sheets.rezip({**files, "xl/_rels/workbook.xml.rels": moved.encode()})
    assert [a for _, _, a, _, _ in lines(data, rule(DATED))] == [D("-5")]
    wrong_root = rels.replace("<Relationships ", "<Other ").replace("</Relationships>", "</Other>")
    assert refused(sheets.rezip({**files, "xl/_rels/workbook.xml.rels": wrong_root.encode()}), rule(DATED)) == DAMAGED


# --- fix round 5 ------------------------------------------------------------------------------------------------------

WRAP = '<x:w xmlns:x="urn:x">{}</x:w>'


def test_the_workbooks_settings_and_sheets_inside_another_element_are_not_read() -> None:
    """R5-3: `workbookPr`, `calcPr` and `sheets/sheet` are read only as the workbook's own children; a stray
    `date1904` would move every date by four years, a stray `fullCalcOnLoad` list every saved formula result."""
    book = openpyxl.Workbook()
    ws = book.active
    assert ws is not None
    ws.append([date(2026, 3, 2), -1.5])
    ws["A1"].number_format = "dd-mm-yyyy"
    out = io.BytesIO()
    book.save(out)
    files = sheets.members(out.getvalue())
    workbook = files["xl/workbook.xml"].decode()
    stray = workbook.replace("<sheets>", WRAP.format('<workbookPr date1904="1"/>') + "<sheets>", 1)
    got = lines(sheets.rezip({**files, "xl/workbook.xml": stray.encode()}), rule(DATED))
    assert [(when, amount) for _, when, amount, _, _ in got] == [(date(2026, 3, 2), D("-1.5"))]

    data = sheets.with_sheet_xml(dated(1, '<c r="B1"><f>1+1</f><v>2</v></c>'), calc=False)
    files = sheets.members(data)
    workbook = files["xl/workbook.xml"].decode()
    stray = workbook.replace(
        "</workbook>", WRAP.format('<calcPr fullCalcOnLoad="1"/>') + "</workbook>", 1
    )  # after the real
    assert [a for _, _, a, _, _ in lines(sheets.rezip({**files, "xl/workbook.xml": stray.encode()}), rule(DATED))] == [
        D("2")
    ]

    files = sheets.members(xlsx(*TWO_SHEETS))
    workbook = files["xl/workbook.xml"].decode()
    stray = workbook.replace(
        "<sheets>", WRAP.format('<sheets><sheet name="Z" sheetId="9" r:id="rId2" /></sheets>') + "<sheets>", 1
    )
    assert [a for _, _, a, _, _ in lines(sheets.rezip({**files, "xl/workbook.xml": stray.encode()}), rule(DATED))] == [
        D("-5")
    ]


@pytest.mark.parametrize(
    ("part", "find", "add"),
    [
        ("xl/workbook.xml", "<sheets>", '<sheets><sheet name="Z" sheetId="9" r:id="rId2" /></sheets><sheets>'),
        ("xl/workbook.xml", "<sheets>", '<workbookPr date1904="1"/><sheets>'),
        ("xl/workbook.xml", "</workbook>", '<calcPr fullCalcOnLoad="1"/></workbook>'),
        ("xl/styles.xml", "<cellXfs>", '<cellXfs><xf numFmtId="0"/><xf numFmtId="2"/></cellXfs><cellXfs>'),
        ("xl/styles.xml", "<numFmts>", '<numFmts><numFmt numFmtId="164" formatCode="0.00"/></numFmts><numFmts>'),
    ],
    ids=["two-sheets", "two-workbookPr", "two-calcPr", "two-cellXfs", "two-numFmts"],
)
def test_a_list_or_setting_the_schema_holds_once_given_twice_is_refused(part: str, find: str, add: str) -> None:
    """R5-2: two `sheets`, `cellXfs` or `numFmts` (or two `workbookPr` or `calcPr`) at the schema's place: which one is
    meant is not stated, so the file is refused, as a second `sheetData` is."""
    styles = (
        f'<styleSheet xmlns="{MAIN}"><numFmts><numFmt numFmtId="164" formatCode="(#,##0.00)"/></numFmts>'
        '<cellXfs><xf numFmtId="0"/><xf numFmtId="164"/></cellXfs></styleSheet>'
    )
    files = sheets.members(xlsx(*TWO_SHEETS))
    files["xl/styles.xml"] = styles.encode()
    assert [a for _, _, a, _, _ in lines(sheets.rezip(files), rule(DATED))] == [D("-5")]  # the control reads
    files[part] = files[part].decode().replace(find, add, 1).encode()
    assert refused(sheets.rezip(files), rule(DATED)) == DAMAGED


def test_excels_alternate_content_in_the_workbook_is_read_past() -> None:
    """R5-2's accept-test: Excel 2013 and later write an `mc:AlternateContent` holding `x15ac:absPath`."""
    files = sheets.members(xlsx(*TWO_SHEETS))
    abs_path = (
        '<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
        '<mc:Choice Requires="x15"><x15ac:absPath xmlns:x15ac="http://schemas.microsoft.com/office/spreadsheetml/'
        '2010/11/ac" url="C:\\x\\"/></mc:Choice></mc:AlternateContent><sheets>'
    )
    workbook = files["xl/workbook.xml"].decode().replace("<sheets>", abs_path, 1)
    assert [
        a for _, _, a, _, _ in lines(sheets.rezip({**files, "xl/workbook.xml": workbook.encode()}), rule(DATED))
    ] == [D("-5")]


# --- fix round 6 ------------------------------------------------------------------------------------------------------


def _two_dimensions(first: str, second: str) -> bytes:
    rows = '<row r="1"><c r="B1"><v>20260228</v></c><c r="C1"><v>20260301</v></c><c r="D1"><v>-5</v></c></row>'
    files = sheets.members(sheets.with_sheet_xml(rows, calc=False))
    sheet = (
        files["xl/worksheets/sheet1.xml"]
        .decode()
        .replace("<sheetData>", f'<dimension ref="{first}"/><dimension ref="{second}"/><sheetData>', 1)
    )
    return sheets.rezip({**files, "xl/worksheets/sheet1.xml": sheet.encode()})


def _rels_with_sheet_ids_twice(copy_first: bool) -> bytes:
    files = sheets.members(xlsx(*TWO_SHEETS))
    rels = files["xl/_rels/workbook.xml.rels"].decode()
    real = next(r for r in rels.split("<Relationship ")[1:] if 'Id="rId1"' in r)
    copy = real.replace("sheet1.xml", "sheet2.xml")
    rels = rels.replace(
        "<Relationship " + real,
        "<Relationship " + (copy + "<Relationship " + real if copy_first else real + "<Relationship " + copy),
        1,
    )
    return sheets.rezip({**files, "xl/_rels/workbook.xml.rels": rels.encode()})


def _formats_twice(first: str, second: str) -> bytes:
    row = dated(1, '<c r="B1" s="1"><v>500</v></c>')
    styles = (
        f'<styleSheet xmlns="{MAIN}"><numFmts><numFmt numFmtId="164" formatCode="{first}"/>'
        f'<numFmt numFmtId="164" formatCode="{second}"/></numFmts>'
        '<cellXfs><xf numFmtId="0"/><xf numFmtId="164"/></cellXfs></styleSheet>'
    )
    return sheets.with_members(sheets.with_sheet_xml(row, calc=False), xl__styles_xml=styles.encode())


@pytest.mark.parametrize(
    "data",
    [
        _two_dimensions("A1:D1", "B1:D1"),
        _two_dimensions("B1:D1", "A1:D1"),
        _rels_with_sheet_ids_twice(copy_first=True),
        _rels_with_sheet_ids_twice(copy_first=False),
        _formats_twice("0.00", "0.00&quot; Dr&quot;"),
        _formats_twice("0.000", "0.00"),
    ],
    ids=[
        "dimension-twice",
        "dimension-twice-swapped",
        "relationship-id-twice-copy-first",
        "relationship-id-twice-copy-second",
        "numFmtId-twice-sign",
        "numFmtId-twice-decimals",
    ],
)
def test_a_second_copy_that_would_change_what_is_read_is_refused(data: bytes) -> None:
    """R6-1: a second `dimension`, or a relationship id or a number format id given twice: which copy is meant is not
    stated, and each order read differently."""
    assert refused(data, rule(DATED)) == DAMAGED


def test_one_dimension_relationship_format_and_name_each_read() -> None:
    """R6-1's controls: one of each reads."""
    assert [a for _, _, a, _, _ in lines(xlsx(*TWO_SHEETS), rule({**DATED, "sheet_name": "A"}))] == [D("-5")]
    styles = (
        f'<styleSheet xmlns="{MAIN}"><numFmts><numFmt numFmtId="164" formatCode="0.00"/></numFmts>'
        '<cellXfs><xf numFmtId="0"/><xf numFmtId="164"/></cellXfs></styleSheet>'
    )
    data = sheets.with_members(
        sheets.with_sheet_xml(dated(1, '<c r="B1" s="1"><v>500</v></c>'), calc=False), xl__styles_xml=styles.encode()
    )
    assert [str(a) for _, _, a, _, _ in lines(data, rule(DATED))] == ["500.00"]


# --- fix round 7 ------------------------------------------------------------------------------------------------------

CASE_PAIRS = [("Straße", "STRASSE"), ("Konto \u03c2", "Konto \u03c3"), ("\ufb01le", "FILE"), ("A", "A"), ("Ä", "ä")]


@pytest.mark.parametrize(("first", "second"), CASE_PAIRS, ids=["sharp-s", "final-sigma", "ligature", "same", "umlaut"])
def test_sheets_named_alike_read_by_index(first: str, second: str) -> None:
    """R7-3: names that full case folding joins (xlsxwriter writes the first three) never refuse a file read by
    sheet_index, and neither do names that are equal: the rule chooses by number."""
    files = sheets.members(xlsx(*TWO_SHEETS))
    workbook = (
        files["xl/workbook.xml"].decode().replace('name="A"', f'name="{first}"').replace('name="B"', f'name="{second}"')
    )
    data = sheets.rezip({**files, "xl/workbook.xml": workbook.encode()})
    assert [a for _, _, a, _, _ in lines(data, rule(DATED))] == [D("-5")]
    assert [a for _, _, a, _, _ in lines(data, rule({**DATED, "sheet_index": 1}))] == [D("-900")]


@pytest.mark.parametrize(
    ("first", "second", "wanted", "expected"),
    [
        ("Straße", "STRASSE", "STRASSE", ["-900"]),
        ("Konto \u03c2", "Konto \u03c3", "Konto \u03c3", ["-900"]),
        ("\ufb01le", "FILE", "\ufb01le", ["-5"]),
        ("Konto", "KONTO", "Konto", ["-5"]),  # the exact match: a v0.3 rule naming one sheet reads
        ("Ä", "ä", "ä", ["-900"]),
        (
            "A",
            "A",
            "A",
            'The spreadsheet has more than one sheet named "A". Rename one of them, or choose the sheet '
            "by its number (sheet_index).",
        ),
        ("Konto", "KONTO", "konto", 'The spreadsheet has no sheet named "konto".'),
    ],
    ids=["sharp-s", "final-sigma", "ligature", "ascii-case", "umlaut", "same-name", "no-exact-match"],
)
def test_a_sheet_name_reads_its_exact_match_and_refuses_two(
    first: str, second: str, wanted: str, expected: list[str] | str
) -> None:
    """R7-3 (orchestrator): the rule's sheet_name selects the sheet of exactly that name, as v0.3 did; only two sheets
    of exactly that name leave it unstated which one is meant, so only that is refused."""
    files = sheets.members(xlsx(*TWO_SHEETS))
    workbook = (
        files["xl/workbook.xml"].decode().replace('name="A"', f'name="{first}"').replace('name="B"', f'name="{second}"')
    )
    data = sheets.rezip({**files, "xl/workbook.xml": workbook.encode()})
    r = rule({**DATED, "sheet_name": wanted})
    if isinstance(expected, str):
        assert refused(data, r) == expected
    else:
        assert [str(a) for _, _, a, _, _ in lines(data, r)] == expected


def _with_rels(part: str, extra: str, where: str = "end") -> bytes:
    files = sheets.members(xlsx(*TWO_SHEETS))
    rels = files[part].decode()
    rels = (
        rels.replace("</Relationships>", extra + "</Relationships>")
        if where == "end"
        else rels.replace("<Relationship ", extra + "<Relationship ", 1)
    )
    return sheets.rezip({**files, part: rels.encode()})


DOC_RELS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


@pytest.mark.parametrize("where", ["end", "start"])
@pytest.mark.parametrize(
    ("part", "extra"),
    [
        ("xl/_rels/workbook.xml.rels", f'<Relationship Type="{DOC_RELS}/styles" Target="styles.xml" Id="rId90" />'),
        (
            "xl/_rels/workbook.xml.rels",
            f'<Relationship Type="{DOC_RELS}/sharedStrings" Target="a.xml" Id="rId91" />'
            f'<Relationship Type="{DOC_RELS}/sharedStrings" Target="b.xml" Id="rId92" />',
        ),
        ("_rels/.rels", f'<Relationship Type="{DOC_RELS}/officeDocument" Target="xl/workbook.xml" Id="rId90" />'),
        ("_rels/.rels", '<Relationship Type="urn:x" Target="x.xml" Id="rId1" />'),
    ],
    ids=["second-styles", "two-shared-strings", "second-officeDocument", "repeated-id-in-package-rels"],
)
def test_a_relationship_the_package_allows_once_given_twice_is_refused(part: str, extra: str, where: str) -> None:
    """R7-1, R7-2: a second styles, shared strings or officeDocument relationship (ECMA-376 allows one), or an id given
    twice in the package's own relationships before or after the workbook's, refuses the file: which is meant is not
    stated, and each order read differently."""
    assert refused(_with_rels(part, extra, where), rule(DATED)) == DAMAGED


@pytest.mark.parametrize("where", ["end", "start"])
def test_an_external_office_document_relationship_is_not_a_second_workbook(where: str) -> None:
    """R8-1: an external `officeDocument` relationship points outside the package, so it is not the package's
    workbook and never makes the internal one ambiguous."""
    extra = (
        f'<Relationship Type="{DOC_RELS}/officeDocument" Target="https://example.invalid/book.xlsx" '
        'TargetMode="External" Id="rId90" />'
    )
    assert [a for _, _, a, _, _ in lines(_with_rels("_rels/.rels", extra, where), rule(DATED))] == [D("-5")]


# --- S0320: a number cell at the scale its format shows ---------------------------------------------------------------


def test_an_unrounded_amount_and_balance_read_as_the_sheet_shows_them() -> None:
    """Owner, 2026-12-12: "What the sheet shows (Recommended)" (S0320): a formula's interest stored as
    312.416666666667 under `0.00` is the 312.42 the bank prints, and its running balance the figure it shows, so the
    statement check sees the bank's own numbers; nothing is listed. The rule names its currency (fix round 1: without
    one, a money cell keeps its stored value)."""
    r = rule({**DATED, "columns": {"date": 1, "amount": 2, "balance": 3}, "column_count": 3}, default_currency="INR")
    data = xlsx(
        Sheet(
            "S",
            [
                ["02-03-2026", Fmt(312.416666666667, "0.00"), Fmt(10312.416666666667, "#,##0.00")],
                ["03-03-2026", Fmt(-0.125, "#,##0.00;(#,##0.00)"), Fmt(10312.291666666667, "#,##0.00")],
            ],
        )
    )
    out = outcomes(data, r)
    assert all(isinstance(o, Line) for o in out), out
    assert [(o.amount, o.balance) for o in out if isinstance(o, Line)] == [
        (D("312.42"), D("10312.42")),
        (D("-0.13"), D("10312.29")),
    ]
    assert [str(o.amount) for o in out if isinstance(o, Line)] == ["312.42", "-0.13"]  # the shown scale (INV-06)


# --- S0321: Dr means money out in both readers ------------------------------------------------------------------------


@pytest.mark.parametrize("sign", ["flip", "as_written"])
def test_a_number_shown_dr_and_the_same_text_read_alike_under_any_sign(sign: str) -> None:
    """Owner, 2026-12-13: "(b) for F1" (S0321 fix round 1; the inbox note's repro): a number 500 shown `500.00 Dr` and
    a text cell `500.00 Dr` in the same column both read -500.00, money out, whatever the rule's `sign`."""
    rows = dated(1, num_cell("B1", 1, "500")) + dated(2, text_cell("B2", "500.00 Dr"))
    out = outcomes(styled(rows, ['#,##0.00" Dr";#,##0.00" Cr"']), rule(DATED, sign=sign))
    assert [str(o.amount) if isinstance(o, Line) else getattr(o, "why", None) for o in out] == ["-500.00", "-500.00"]


CARD_CSV = '02-03-2026,500.00,SHOP\n03-03-2026,"1,000.00 Cr",PAYMENT\n04-03-2026,25.00 Cr,REFUND\n'


def test_a_cards_csv_and_xlsx_exports_read_alike_under_one_rule() -> None:
    """Red team F1, owner 2026-12-13 "(b) for F1": a card bank prints purchases plain and payments and refunds with
    `Cr`; its XLSX stores the credits negative under `#,##0.00;#,##0.00" Cr"`. One rule with `flip` reads both: the
    purchase money out, the payment and the refund money in, nothing listed."""
    card = {**DATED, "columns": {"date": 1, "amount": 2, "payee": 3}, "column_count": 3, "sign": "flip"}
    r = rule(card)
    read = read_rows(open_csv(lambda: [CARD_CSV.encode()], r), r)
    assert not isinstance(read, ColumnsNotConfirmed), read
    csv_out = list(read)
    code = '#,##0.00;#,##0.00" Cr"'
    data = xlsx(
        Sheet(
            "S",
            [
                ["02-03-2026", Fmt(500, code), "SHOP"],
                ["03-03-2026", Fmt(-1000, code), "PAYMENT"],
                ["04-03-2026", Fmt(-25, code), "REFUND"],
            ],
        )
    )
    sheet_out = outcomes(data, r)
    expected = [(D("-500.00"), D("500.00")), (D("1000.00"), D("-1000.00")), (D("25.00"), D("-25.00"))]
    for out in (csv_out, sheet_out):
        assert not [o for o in out if isinstance(o, Rejected)], out
        assert [(o.amount, o.statement_amount) for o in out if isinstance(o, Line)] == expected


def test_a_number_takes_its_side_from_the_rows_indicator() -> None:
    """Verifier V3 (probe P9): a formula's 312.416666666667 under `0.00` with the indicator `Dr` reads -312.42: the
    indicator names the side, money out (a rule with an indicator never flips: owner, 2026-12-13, Option B)."""
    rows = dated(1, num_cell("B1", 1, "312.416666666667"), text_cell("C1", "Dr"))
    rows += dated(2, num_cell("B2", 1, "40"), text_cell("C2", "Cr"))
    out = outcomes(styled(rows, ["0.00"]), rule(DR_CR, default_currency="INR"))
    assert [str(o.amount) if isinstance(o, Line) else getattr(o, "why", None) for o in out] == ["-312.42", "40.00"]


def test_a_number_shown_as_a_zero_with_a_word_is_a_zero_line_as_its_text_is() -> None:
    """Verifier V4: -0.004 under `#,##0.00" Dr";#,##0.00" Cr"` shows `0.00 Cr`; as the CSV text `0.00 Cr` it is a zero
    line, never listed (a zero has no side)."""
    rows = dated(1, num_cell("B1", 1, "-0.004")) + dated(2, text_cell("B2", "0.00 Cr"))
    out = outcomes(styled(rows, ['#,##0.00" Dr";#,##0.00" Cr"']), rule(DATED, default_currency="INR"))
    assert [str(o.amount) if isinstance(o, Line) else getattr(o, "why", None) for o in out] == ["0.00", "0.00"]


def test_a_whole_number_format_keeps_the_currencys_decimals_in_the_money_columns_only() -> None:
    """Owner, 2026-12-13: "Never fewer than the currency (Recommended)" (S0320 fix): 1,234.50 shown `1,235` under
    `#,##0` reads 1234.50 in an INR rule's amount and Balance columns, so no paise are lost; a number in the memo column
    reads as the sheet shows it."""
    r = rule(
        {**DATED, "columns": {"date": 1, "amount": 2, "balance": 3, "memo": 4}, "column_count": 4},
        default_currency="INR",
    )
    data = xlsx(
        Sheet(
            "S",
            [["02-03-2026", Fmt(1234.5, "#,##0"), Fmt(10234.5, "#,##0"), Fmt(101.5, "0")]],
        )
    )
    (line,) = [o for o in outcomes(data, r) if isinstance(o, Line)]
    assert (str(line.amount), str(line.balance), line.memo.text) == ("1234.50", "10234.50", "102")


@pytest.mark.parametrize("offset", [(0, 1), (3, 2)], ids=["from-column-B", "from-row-4-column-C"])
def test_the_money_columns_are_the_tables_own_when_it_starts_past_column_a(offset: tuple[int, int]) -> None:
    """@regression-guard (verifier V1, red team F6): a table that starts past column A finds its money columns by the
    table's own column numbers, so the amount and the Balance keep the currency's decimals and the memo number reads
    as the sheet shows it (a mutant reading the sheet's absolute column survived every test before)."""
    r = rule(
        {**DATED, "columns": {"date": 1, "amount": 2, "balance": 3, "memo": 4}, "column_count": 4},
        default_currency="INR",
    )
    row: list[sheets.Cell] = ["02-03-2026", Fmt(1234.5, "#,##0"), Fmt(10234.5, "#,##0"), Fmt(101.5, "0")]
    (line,) = [o for o in outcomes(xlsx(Sheet("S", [row], offset)), r) if isinstance(o, Line)]
    assert (str(line.amount), str(line.balance), line.memo.text) == ("1234.50", "10234.50", "102")


def test_a_side_word_is_read_in_the_tables_own_amount_column_and_never_in_its_balance() -> None:
    """S0321 fix round 1 (mutants `sheet-word-absolute-column`, `sheet-word-in-balance-too`): in a table that starts
    at column B, the amount shown `500.00 Dr` is money out; its Balance shown `75.00 Dr` keeps its stored value (a
    Balance's word labels it, never turns it), under either rule `sign`."""
    code = '#,##0.00" Dr";#,##0.00" Cr"'
    row: list[sheets.Cell] = ["02-03-2026", Fmt(500, code), Fmt(75, code)]
    base = {**DATED, "columns": {"date": 1, "amount": 2, "balance": 3}, "column_count": 3}
    for sign in ("as_written", "flip"):
        (line,) = [o for o in outcomes(xlsx(Sheet("S", [row], (0, 1))), rule(base, sign=sign)) if isinstance(o, Line)]
        assert (line.amount, line.balance) == (D("-500.00"), D("75.00"))


def test_a_rule_without_a_known_currency_reads_a_money_cell_as_shown_unless_that_hides_paise() -> None:
    """Verifier V2-1 (S0320 fix round 2; owner, 2026-12-12: "What the sheet shows"): with no currency to take the
    decimals from (none named, one with no minor unit, or a code ISO 4217 does not list, such as `inr`), a money cell
    reads at the scale its format shows when that is 2 decimals or more, so a formula's 312.416666666667 shown `312.42`
    reads 312.42 and its running balance adds up exactly; under a format showing fewer it keeps its stored value
    (1,234.5 shown `1,235` reads 1234.5), so no paise are lost (fix round 1, V2/F3). A memo number reads as the sheet
    shows it."""
    rows: list[list[sheets.Cell]] = [
        ["02-03-2026", Fmt(1234.5, "#,##0"), Fmt(10000, "#,##0.00"), Fmt(101.5, "0")],
        ["03-03-2026", Fmt(312.416666666667, "0.00"), Fmt(10312.4166666667, "#,##0.00"), ""],
    ]
    base = {**DATED, "columns": {"date": 1, "amount": 2, "balance": 3, "memo": 4}, "column_count": 4}
    for currency in (None, "XAU", "inr"):
        r = rule(base) if currency is None else rule(base, default_currency=currency)
        got = [
            (str(o.amount), str(o.balance), o.memo.text)
            for o in outcomes(xlsx(Sheet("S", rows)), r)
            if isinstance(o, Line)
        ]
        assert got == [("1234.5", "10000.00", "102"), ("312.42", "10312.42", "")]


# --- S0321 fix round 2: a minus and a side word together are two signs, in both readers (verifier V2-2, BL-0537) ----

TWO_SIGNS = [
    # (format, stored value, the text Excel shows)
    ('#,##0.00" Dr"', "-500", "-500.00 Dr"),  # one section: Excel writes its own minus before the word
    ('#,##0.00" Cr"', "-500", "-500.00 Cr"),
    ('#,##0.00" Cr";-#,##0.00" Dr"', "-500", "-500.00 Dr"),
    ('#,##0.00" Dr";-#,##0.00" Cr"', "-500", "-500.00 Cr"),
    ('+#,##0.00" Cr";#,##0.00" Dr"', "500", "+500.00 Cr"),
    ('(#,##0.00)" Dr";#,##0.00" Cr"', "500", "(500.00) Dr"),
]


@pytest.mark.parametrize(("code", "value", "shown"), TWO_SIGNS)
@pytest.mark.parametrize("sign", ["as_written", "flip"])
def test_a_number_shown_with_a_minus_and_a_side_word_is_listed_as_its_text_is(
    code: str, value: str, shown: str, sign: str
) -> None:
    """Verifier V2-2 (owner, 2026-12-13: "(b) for F1"; BL-0537): a cell Excel shows with two signs (`-500.00 Dr`) is
    listed `amount_two_signs`, as the CSV text it shows is; before, the sheet read the stored sign, and under `flip`
    a stored -500 shown `-500.00 Dr` read +500, money in, silently."""
    r = rule(DATED, sign=sign)
    sheet_out = outcomes(styled(dated(1, num_cell("B1", 1, value)), [code]), r)
    read = read_rows(open_csv(lambda: [f'02-03-2026,"{shown}"\n'.encode()], r), r)
    assert not isinstance(read, ColumnsNotConfirmed), read
    for out in (sheet_out, list(read)):
        assert not [o for o in out if isinstance(o, Line)], out
        assert [o.why for o in out if isinstance(o, Rejected)] == ["amount_two_signs"], out


@pytest.mark.parametrize(
    ("columns", "cell"),
    [
        ({"date": 1, "amount_debit": 2, "amount_credit": 3}, num_cell("B1", 1, "-500")),
        ({"date": 1, "amount_debit": 2, "amount_credit": 3}, num_cell("C1", 1, "-500")),
    ],
    ids=["debit", "credit"],
)
def test_two_signs_in_a_debit_or_credit_column_are_listed(columns: dict[str, int], cell: str) -> None:
    """Verifier V2-2: a debit or credit column's -500 shown `-500.00 Dr` has two signs, as in one amount column."""
    out = outcomes(styled(dated(1, cell), ['#,##0.00" Dr"']), rule({**DATED, "columns": columns, "column_count": 3}))
    assert [getattr(o, "why", None) for o in out] == ["amount_two_signs"]


@pytest.mark.parametrize(
    ("code", "value", "expected"),
    [
        ('#,##0.00" Dr"', "500", "-500.00"),  # one section on a positive value: the word alone
        ('#,##0.00" Dr"', "0", "0.00"),  # a zero shows no sign
        ('#,##0.00" Dr";#,##0.00" Cr"', "-500", "500.00"),  # the word alone on a negative value: no minus shown
        ("#,##0.00;-#,##0.00", "-500", "-500.00"),  # a minus and no word: one sign
    ],
    ids=["one-section-positive", "zero", "word-alone-negative", "minus-alone"],
)
def test_one_sign_shown_is_read_as_before(code: str, value: str, expected: str) -> None:
    """@regression-guard (verifier V2-2): a cell Excel shows with one sign, or none, reads as before."""
    out = outcomes(styled(dated(1, num_cell("B1", 1, value)), [code]), rule(DATED))
    assert [str(o.amount) if isinstance(o, Line) else getattr(o, "why", None) for o in out] == [expected]


def test_a_balance_shown_with_a_minus_and_a_side_word_keeps_its_stored_value() -> None:
    """@regression-guard (stated limit, A-import IR13 c): a Balance is judged by its sign only, never by a word (its Dr
    labels an overdraft), so a stored -75 shown `-75.00 Dr` keeps its stored value and the row reads."""
    columns = {"date": 1, "amount": 2, "balance": 3}
    rows = dated(1, '<c r="B1"><v>-5</v></c>', num_cell("C1", 1, "-75"))
    out = outcomes(styled(rows, ['#,##0.00" Dr"']), rule({**DATED, "columns": columns, "column_count": 3}))
    assert [(o.amount, o.balance) for o in out if isinstance(o, Line)] == [(D("-5"), D("-75"))]


# --- S0320/S0321 fix round 3: a format with conditions that shows Dr or Cr is listed (verifier V3-1) ------------------

CONDITIONED_WORDS = [
    # (format, stored value): the side Excel shows comes from the condition the value meets, which is never judged
    ('[>0]#,##0.00" Dr";[<0]#,##0.00" Cr"', "500"),  # shown `500.00 Dr`: read +500 before, money in
    ('[>0]#,##0.00" Dr";[<0]#,##0.00" Cr"', "-500"),  # shown `500.00 Cr`
    ('[>0]#,##0.00" Cr";[<0]#,##0.00" Dr"', "-500"),  # shown `500.00 Dr`: read +500 under flip before
    ('[<0]#,##0.00" Dr";#,##0.00" Cr"', "-500"),  # shown `500.00 Dr`
    ('[>=0]#,##0.00" Debit";#,##0.00" Credit"', "500"),  # a Debit or Credit word, as a Dr or Cr
    ('[>0]#,##0.00;[<0]#,##0.00" Cr"', "500"),  # a word in one section only
    ('[Red][<0]#,##0.00" Dr";#,##0.00" Cr"', "-500"),  # verifier V4-2: a colour before the condition, Excel's order
]
UNCHECKED = "format_side_unchecked"


@pytest.mark.parametrize(("code", "value"), CONDITIONED_WORDS)
@pytest.mark.parametrize("sign", ["as_written", "flip"])
def test_a_conditioned_format_showing_a_side_word_is_listed_in_one_amount_column(
    code: str, value: str, sign: str
) -> None:
    """Verifier V3-1 (owner, 2026-12-14: "As recommended for all 5 open questions", option 1 of
    `answered/20261213-conditional-format-side-word.md`): a number whose format has conditions and shows Dr or Cr
    is listed, never read, as written and under flip. Before, the word was ignored and the stored sign read: a stored
    +500 shown `500.00 Dr` read +500, money in, where the CSV text reads -500 (`probe_r3b.py` C1)."""
    out = outcomes(styled(dated(1, num_cell("B1", 1, value)), [code]), rule(DATED, sign=sign))
    assert not [o for o in out if isinstance(o, Line)], out
    assert [getattr(o, "why", None) for o in out] == [UNCHECKED]


@pytest.mark.parametrize(
    ("code", "cell"),
    [
        ('[>0]#,##0.00" Cr";[<0]#,##0.00" Dr"', num_cell("B1", 1, "500")),  # a debit shown `500.00 Cr`
        ('[>0]#,##0.00" Dr";[<0]#,##0.00" Cr"', num_cell("C1", 1, "500")),  # a credit shown `500.00 Dr`
        ('[>0]#,##0.00" Dr";[<0]#,##0.00" Cr"', num_cell("B1", 1, "500")),  # a debit shown `500.00 Dr`: agrees, still
    ],
    ids=["debit-shown-cr", "credit-shown-dr", "debit-shown-dr"],
)
def test_a_conditioned_format_showing_a_side_word_is_listed_in_a_debit_or_credit_column(code: str, cell: str) -> None:
    """Verifier V3-1 (`probe_r3b.py` C2; owner, 2026-12-14, option 1): in a split layout a debit cell shown
    `500.00 Cr` read -500, where the CSV lists it; the cell is listed, whatever side it shows, as the format's side
    cannot be checked."""
    out = outcomes(styled(dated(1, cell), [code]), rule(DC))
    assert [getattr(o, "why", None) for o in out] == [UNCHECKED]


@pytest.mark.parametrize("indicator", ["Dr", "Cr"])
def test_a_conditioned_format_showing_a_side_word_is_listed_in_an_indicator_layout(indicator: str) -> None:
    """Verifier V3-1 (`probe_r3b.py` C3; owner, 2026-12-14, option 1): a cell shown `500.00 Cr` beside the indicator
    Dr read -500, where the CSV lists it; the cell is listed beside either indicator."""
    rows = dated(1, num_cell("B1", 1, "500"), text_cell("C1", indicator))
    out = outcomes(styled(rows, ['[>0]#,##0.00" Cr";[<0]#,##0.00" Dr"']), rule(DR_CR))
    assert [getattr(o, "why", None) for o in out] == [UNCHECKED]


@pytest.mark.parametrize(
    ("code", "value", "expected"),
    [
        ("[>=100000]##\\,##\\,##0.00;##,##0.00", "500", "500.00"),  # the lakh format: conditions, no word
        ("[>=100000]##\\,##\\,##0.00;##,##0.00", "-500", "-500.00"),
        ('[Red]#,##0.00" Dr";#,##0.00" Cr"', "500", "-500.00"),  # a colour is no condition: the word reads
        ('[>0]#,##0.00" Rs";[<0]#,##0.00" Rs"', "500", "500.00"),  # a word that names no side
    ],
    ids=["lakh-positive", "lakh-negative", "colour", "no-side-word"],
)
def test_a_conditioned_format_without_a_side_word_reads_as_before(code: str, value: str, expected: str) -> None:
    """@regression-guard (verifier V3-1): only a side word in a format with conditions lists a cell."""
    out = outcomes(styled(dated(1, num_cell("B1", 1, value)), [code]), rule(DATED))
    assert [str(o.amount) if isinstance(o, Line) else getattr(o, "why", None) for o in out] == [expected]


@pytest.mark.parametrize("layout", ["single", "split", "indicator"])
def test_a_zero_under_a_conditioned_side_word_is_listed(layout: str) -> None:
    """Verifier V4-2 (the journal's agent choice, fix round 3: "a zero is listed too"): the word is the format's, not
    the value's, so a stored 0 shown `0.00 Cr` is listed in an amount, debit or credit column like any other value."""
    code = '[<0]#,##0.00" Dr";#,##0.00" Cr"'
    if layout == "single":
        rows, r = dated(1, num_cell("B1", 1, "0")), rule(DATED)
    elif layout == "split":
        rows, r = dated(1, num_cell("B1", 1, "0"), num_cell("C1", 1, "0")), rule(DC)
    else:
        rows, r = dated(1, num_cell("B1", 1, "0"), text_cell("C1", "Dr")), rule(DR_CR)
    out = outcomes(styled(rows, [code]), r)
    assert not [o for o in out if isinstance(o, Line)], out
    assert UNCHECKED in [getattr(o, "why", None) for o in out]


@pytest.mark.parametrize(
    ("columns", "amounts"),
    [
        ({"date": 1, "amount_debit": 2, "amount_credit": 3, "balance": 4}, ('<c r="B1"><v>5</v></c>', '<c r="C1"/>')),
        ({"date": 1, "amount": 2, "dr_cr": 3, "balance": 4}, ('<c r="B1"><v>5</v></c>', text_cell("C1", "Dr"))),
    ],
    ids=["split", "indicator"],
)
def test_a_conditioned_side_word_in_a_balance_reads_in_every_layout(
    columns: dict[str, int], amounts: tuple[str, str]
) -> None:
    """@regression-guard (verifier V4-2; A-import IR13 c, stated): in the split and indicator layouts too, a Balance
    under a format with conditions and a side word reads its stored value (an overdraft's Dr), never listed."""
    code = '[<0]#,##0.00" Dr";#,##0.00" Cr"'
    extra: dict[str, object] = {"dr_cr_values": {"debit": "Dr", "credit": "Cr"}} if "dr_cr" in columns else {}
    rows = dated(1, *amounts, num_cell("D1", 1, "-75"))
    out = outcomes(styled(rows, [code]), rule({**DATED, "columns": columns, "column_count": 4, **extra}))
    assert [(o.amount, o.balance) for o in out if isinstance(o, Line)] == [(D("-5"), D("-75.00"))]


def test_a_conditioned_side_word_outside_the_amount_columns_reads() -> None:
    """@regression-guard (A-import IR13 c, stated): a Balance is judged by its sign only, never by a word (an
    overdraft's Dr), and a memo is no amount, so a format with conditions and a side word there reads the stored
    value."""
    code = '[<0]#,##0.00" Dr";#,##0.00" Cr"'
    columns = {"date": 1, "amount": 2, "balance": 3, "memo": 4}
    rows = dated(1, '<c r="B1"><v>-5</v></c>', num_cell("C1", 1, "-75"), num_cell("D1", 1, "12"))
    out = outcomes(styled(rows, [code]), rule({**DATED, "columns": columns, "column_count": 4}))
    assert [(o.amount, o.balance, o.memo.text) for o in out if isinstance(o, Line)] == [(D("-5"), D("-75.00"), "12.00")]
