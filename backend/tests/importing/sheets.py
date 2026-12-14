"""Invented spreadsheet statements for the spreadsheet reader's tests (S0296; INV-23: every name, amount and date here
is made up). The staged-file guard keeps `.xls` and `.xlsx` files out of the repository (scripts/check_staged.py), so
each test builds its file here, as XLSX written with openpyxl (a test dependency; the reader reads the parts itself).
The old binary XLS is not read yet (BL-0512), so no test builds one.

A spreadsheet's date and time has no zone (a cell holds a wall time), so the fixtures' datetimes are naive (DTZ001).
A sheet is a list of rows; a row is a list of cells; a cell is a plain value (text, a whole number, a float, a date, a
date and time, true or false, or None for no cell) or `Fmt(value, number_format)`, a value shown through an Excel
number format, as a bank's export writes it. `offset` puts the first cell at another row and column than A1 (an export
whose table starts at B3).

The four rules are v0.3's shipped XLS seed rules (`backend/resources/seed_config/xls_rules/*.yaml`, legacy worktree
HEAD 0b2f855d) and its template (`backend/app/templates/rules/xls-template.yaml`), as YAML loads them; a test adds
`column_count` (the invented file's number of columns, S0282's "the rule states its columns") where it reads lines.
Their files follow each rule's layout: the skip counts' preamble and footer, the date column and its format, the debit
and credit columns."""

from __future__ import annotations

import io
import struct
import zipfile
from dataclasses import dataclass
from datetime import date, datetime
from typing import Final

import openpyxl

type Plain = str | int | float | date | datetime | bool | None


@dataclass(frozen=True, slots=True)
class Fmt:
    """A value shown through an Excel number format (`0.00`, `#,##0.00`, `dd-mm-yyyy`, `000000`, …)."""

    value: Plain
    number_format: str


type Cell = Plain | Fmt
type Rows = list[list[Cell]]


@dataclass(frozen=True, slots=True)
class Sheet:
    name: str
    rows: Rows
    offset: tuple[int, int] = (0, 0)  # rows and columns left empty before the first cell


def xlsx(*sheets: Sheet) -> bytes:
    """An XLSX workbook holding `sheets` in order."""
    book = openpyxl.Workbook()
    first = book.active
    assert first is not None
    book.remove(first)
    for sheet in sheets:
        ws = book.create_sheet(sheet.name)
        for r, row in enumerate(sheet.rows, 1 + sheet.offset[0]):
            for c, cell in enumerate(row, 1 + sheet.offset[1]):
                value, fmt = (cell.value, cell.number_format) if isinstance(cell, Fmt) else (cell, None)
                if value is None:
                    continue
                target = ws.cell(row=r, column=c, value=value)
                if fmt is not None:
                    target.number_format = fmt
                elif isinstance(value, datetime):
                    target.number_format = "yyyy-mm-dd hh:mm:ss"
                elif isinstance(value, date):
                    target.number_format = "yyyy-mm-dd"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


# --- v0.3's XLS seed rules (CAP-IMP-SEED-RULES), as YAML loads them ----------------------------------------------

AXIS_NRE_RULE: Final[dict[str, object]] = {
    "name": "Axis Bank NRE",
    "sheet_index": 0,
    "skip_lines_start": 17,
    "skip_lines_end": 28,
    "date_format": "%d-%m-%Y",
    "columns": {"date": 2, "memo": 3, "payee": 4, "amount_debit": 5, "amount_credit": 6},
    "default_account": "Assets:Liquid:Savings:AxisBank:NRE",
    "default_currency": "INR",
}

AXIS_NRO_RULE: Final[dict[str, object]] = {
    "name": "Axis Bank NRO",
    "sheet_name": "Statement",
    "skip_lines_start": 18,
    "skip_lines_end": 28,
    "date_format": "%d-%m-%Y",
    "columns": {"date": 2, "payee": 4, "memo": 3, "amount_debit": 5, "amount_credit": 6},
    "default_account": "Assets:Liquid:Savings:AxisBank:NRO",
    "default_currency": "INR",
}

ICICI_CURRENT_RULE: Final[dict[str, object]] = {
    "name": "ICICI Bank Current Account",
    "sheet_index": 0,
    "skip_lines_start": 17,
    "skip_lines_end": 37,
    "date_format": "%d/%b/%Y",
    "columns": {"date": 4, "memo": 6, "payee": 7, "amount_debit": 8, "amount_credit": 9},
    "default_account": "Assets:Liquid:Checking:ICICI",
    "default_currency": "INR",
}

ICICI_SAVINGS_RULE: Final[dict[str, object]] = {
    "name": "ICICI Bank Savings",
    "sheet_index": 0,
    "skip_lines_start": 13,
    "skip_lines_end": 28,
    "date_format": "%d/%m/%Y",
    "columns": {"date": 4, "payee": 6, "amount_debit": 7, "amount_credit": 8},
    "default_account": "Assets:Liquid:Savings:ICICI",
    "default_currency": "INR",
}

# v0.3's XLS rule template (`backend/app/templates/rules/xls-template.yaml`), as YAML loads it.
XLS_TEMPLATE_RULE: Final[dict[str, object]] = {
    "name": "My Bank Statement",
    "sheet_index": 0,
    "skip_lines_start": 0,
    "skip_lines_end": 0,
    "date_format": "%Y-%m-%d",
    "decimal_separator": ".",
    "columns": {"date": 1, "amount": 2, "payee": 3, "narration": 4},
    "default_account": "Assets:Bank:Checking",
    "default_currency": "USD",
    "negate_amounts": False,
}

XLS_SEED_RULES: Final[dict[str, dict[str, object]]] = {
    "axis-nre.yaml": AXIS_NRE_RULE,
    "axis-nro.yaml": AXIS_NRO_RULE,
    "icici-current.yaml": ICICI_CURRENT_RULE,
    "icici-savings.yaml": ICICI_SAVINGS_RULE,
    "xls-template.yaml": XLS_TEMPLATE_RULE,
}


def preamble(n: int, width: int) -> Rows:
    """`n` preamble rows: a title, a few labelled lines, blank rows, and the column titles last (`width` cells)."""
    rows: Rows = [["Statement of Account"], ["Customer", "A. N. Example"], ["Period", "01-03-2026 to 31-03-2026"]]
    while len(rows) < n - 1:
        rows.append([])
    titles: list[Cell] = ["Col " + str(c) for c in range(1, width + 1)]
    out: Rows = [*rows[: n - 1], titles]
    return out


def footer(n: int) -> Rows:
    """`n` footer rows: a closing note, blank rows, a legend."""
    rows: Rows = [["Closing balance as on 31-03-2026"]]
    while len(rows) < n - 1:
        rows.append([])
    legend: list[Cell] = ["This is a computer generated statement."]
    out: Rows = [*rows, legend]
    return out[:n]


# Axis NRE: text dates in the rule's format, numeric amounts shown with two decimals and digit groups, a cheque
# number shown with leading zeros (columns: serial, date, cheque, particulars, debit, credit, balance).
AMT: Final = "#,##0.00"
AXIS_NRE_BODY: Final[Rows] = [
    [1, "02-03-2026", Fmt(101, "000000"), "CHQ PAID HOUSE PAINTER", Fmt(12000, AMT), None, Fmt(88000, AMT)],
    [2, "03-03-2026", None, "INWARD REMITTANCE", None, Fmt(150000, AMT), Fmt(238000, AMT)],
    [3, "04-03-2026", None, "BANK CHARGES", Fmt(59, AMT), Fmt(0, AMT), Fmt(237941, AMT)],
    [4, "05-03-2026", None, "UPI/P2M/REF0002/TEA STALL", Fmt(42.5, AMT), None, Fmt(237898.5, AMT)],
]
AXIS_NRE: Final = Sheet("Sheet1", [*preamble(17, 7), *AXIS_NRE_BODY, *footer(28)])

# Axis NRO: the statement on a sheet named "Statement" after a cover sheet; typed date cells shown dd-mm-yyyy.
DMY: Final = "dd-mm-yyyy"
AXIS_NRO_BODY: Final[Rows] = [
    [1, Fmt(date(2026, 3, 2), DMY), None, "UPI/P2M/REF0001/CORNER BAKERY", Fmt(420, AMT), None, Fmt(9580, AMT)],
    [2, Fmt(date(2026, 3, 4), DMY), None, "NEFT/SALARY NORTHWIND", None, Fmt(85000, AMT), Fmt(94580, AMT)],
    [3, Fmt(date(2026, 3, 6), DMY), None, "IMPS/P2A/RENT", Fmt(25000, AMT), None, Fmt(69580, AMT)],
    [4, Fmt(date(2026, 3, 7), DMY), None, "INT.CREDIT", None, Fmt(312.4, AMT), Fmt(69892.4, AMT)],
]
AXIS_NRO_COVER: Final = Sheet("Cover", [["Axis Bank"], ["Account statement"]])
AXIS_NRO: Final = Sheet("Statement", [*preamble(18, 7), *AXIS_NRO_BODY, *footer(28)])

# ICICI current: text dates with month names, amounts written as text with digit groups (as some exports do).
ICICI_CURRENT_BODY: Final[Rows] = [
    [None, 1, "TXN0001", "02/Mar/2026", "02/Mar/2026", "C0001", "NEFT-NORTHWIND", "", "1,25,000.00", "1,25,000.00"],
    [None, 2, "TXN0002", "05/Mar/2026", "05/Mar/2026", "", "GST PAYMENT", "18,000.00", "", "1,07,000.00"],
    [None, 3, "TXN0003", "09/Mar/2026", "09/Mar/2026", "", "OFFICE RENT", "40,000.50", "", "66,999.50"],
]
ICICI_CURRENT: Final = Sheet("OpTransactionHistory", [*preamble(17, 10), *ICICI_CURRENT_BODY, *footer(37)])

# ICICI savings: typed date cells shown dd/mm/yyyy, plain numeric amounts (General format).
ICICI_SAVINGS_BODY: Final[Rows] = [
    [
        None,
        1,
        Fmt(date(2026, 3, 2), "dd/mm/yyyy"),
        Fmt(date(2026, 3, 2), "dd/mm/yyyy"),
        None,
        "ATM WDL",
        2000,
        0,
        48000,
    ],
    [
        None,
        2,
        Fmt(date(2026, 3, 3), "dd/mm/yyyy"),
        Fmt(date(2026, 3, 3), "dd/mm/yyyy"),
        None,
        "SALARY",
        0,
        91000.75,
        139000.75,
    ],
    [
        None,
        3,
        Fmt(date(2026, 3, 8), "dd/mm/yyyy"),
        Fmt(date(2026, 3, 8), "dd/mm/yyyy"),
        None,
        "ELECTRICITY",
        1234.56,
        0,
        137766.19,
    ],
]
ICICI_SAVINGS: Final = Sheet("Sheet1", [*preamble(13, 9), *ICICI_SAVINGS_BODY, *footer(28)])


# An edge sheet for the characterisation (one amount column; columns: date, payee, amount, memo): typed dates shown
# in other orders, number formats that round, scale or hide digits, a serial number in the date column, a blank row.
EDGE_RULE: Final[dict[str, object]] = {
    "name": "Edge",
    "sheet_index": 0,
    "skip_lines_start": 1,
    "skip_lines_end": 0,
    "date_format": "%d-%m-%Y",
    "columns": {"date": 1, "payee": 2, "amount": 3, "memo": 4},
}
EDGE_ROWS: Final[Rows] = [
    ["Date", "Payee", "Amount", "Memo"],
    [Fmt(date(2026, 3, 2), "dd-mm-yyyy"), "TYPED DMY", Fmt(-42.5, "#,##0.00"), "neg grouped"],
    [Fmt(date(2026, 3, 3), "m/d/yy"), "FORMAT 14", Fmt(1234.5, "#,##0.00"), "format 14 date"],
    [Fmt(date(2026, 3, 4), "dd-mmm-yyyy"), "MON NAME", Fmt(-1234.5, "#,##0.00;(#,##0.00)"), "parens format"],
    ["05-03-2026", "FLOAT NOISE", Fmt(0.1 + 0.2, "0.00"), "noise"],
    ["06-03-2026", "MORE DECIMALS", Fmt(1234.567, "0.00"), "more decimals than shown"],
    ["07-03-2026", "GENERAL", 1234.5, Fmt(101, "000000")],
    ["08-03-2026", "INT", 1000, True],
    ["09-03-2026", "BIG", Fmt(12345678.9, "#,##0.00"), 1234567890123],
    [46090, "SERIAL IN DATE", 5, "serial number"],
    [Fmt(datetime(2026, 3, 10, 10, 22), "dd-mm-yyyy hh:mm"), "DATETIME", Fmt(7, "0.00"), "with time"],  # noqa: DTZ001
    [],
    ["11-03-2026", "AFTER BLANK", "-10.00", "text amount"],
    ["12-03-2026", "LAKH", Fmt(125000, "##,##,##0.00"), "indian"],
    ["13-03-2026", "PCT", Fmt(0.05, "0%"), "percent"],
    ["14-03-2026", "SCI", Fmt(123456, "0.00E+00"), "scientific"],
    ["15-03-2026", "CURRENCY", Fmt(99.5, '"Rs" #,##0.00'), "currency text"],
    ["16-03-2026", "NEG RED", Fmt(-5, "#,##0.00;[Red]-#,##0.00"), "red"],
]
EDGE: Final = Sheet("E", EDGE_ROWS)
OFFSET: Final = Sheet("O", EDGE_ROWS[:4], offset=(2, 1))  # the table starts at B3


# --- hand-made archives (the hostile-file tests) --------------------------------------------------------------------

SHEET_XML: Final = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{rows}</sheetData>'
    "</worksheet>"
)


def members(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {name: z.read(name) for name in z.namelist()}


def rezip(files: dict[str, bytes], method: int = zipfile.ZIP_DEFLATED) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", method) as z:
        for name, content in files.items():
            z.writestr(name, content)
    return out.getvalue()


def with_members(data: bytes, **replace: bytes) -> bytes:
    """`data`'s archive with members replaced or added (the key `xl__worksheets__sheet1_xml` names the member
    `xl/worksheets/sheet1.xml`)."""
    files = members(data)
    for key, content in replace.items():
        files[key.replace("__", "/").replace("_xml", ".xml").replace("_bin", ".bin")] = content
    return rezip(files)


def with_sheet_xml(rows_xml: str, dimension: str | None = None, calc: bool = True) -> bytes:
    """A one-sheet workbook whose sheet's rows are the given XML (`<row …>…</row>` elements), stating `dimension` when
    given (a sheet with none is counted from its values); `calc=False` drops the workbook's `fullCalcOnLoad`, which
    openpyxl writes."""
    xml = SHEET_XML.format(rows=rows_xml)
    if dimension is not None:
        xml = xml.replace("<sheetData>", f'<dimension ref="{dimension}"/><sheetData>', 1)
    files = members(xlsx(Sheet("S", [["placeholder"]])))
    files["xl/worksheets/sheet1.xml"] = xml.encode()
    if not calc:
        files["xl/workbook.xml"] = files["xl/workbook.xml"].replace(b' fullCalcOnLoad="1"', b"")
    return rezip(files)


def with_shared_strings(data: bytes, strings: str) -> bytes:
    """`data` with a shared-strings part holding `strings` (`<si>` elements), its relationship and content type."""
    files = members(data)
    files["xl/sharedStrings.xml"] = (
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">' + strings + "</sst>"
    ).encode()
    rels = files["xl/_rels/workbook.xml.rels"].decode()
    files["xl/_rels/workbook.xml.rels"] = rels.replace(
        "</Relationships>",
        '<Relationship Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" '
        'Target="sharedStrings.xml" Id="rIdS" /></Relationships>',
    ).encode()
    return rezip(files)


def rezip_as(data: bytes, method: int) -> bytes:
    """`data`'s members packed again with another zip method (bzip2, lzma)."""
    return rezip(members(data), method)


def lie_about_size(data: bytes, member: str, size: int) -> bytes:
    """`data` with `member`'s uncompressed size stated as `size` in its local header and the central directory (a
    hostile archive: the guard reads the stated size)."""
    out = bytearray(data)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        info = z.getinfo(member)
        start = z.start_dir
    struct.pack_into("<I", out, info.header_offset + 22, size)  # local file header: uncompressed size
    at = start
    while bytes(out[at : at + 4]) == b"PK\x01\x02":
        name_len, extra_len, comment_len = struct.unpack_from("<HHH", out, at + 28)
        if out[at + 46 : at + 46 + name_len].decode() == member:
            struct.pack_into("<I", out, at + 24, size)  # central directory: uncompressed size
        at += 46 + name_len + extra_len + comment_len
    return bytes(out)
