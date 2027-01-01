"""`import.parse_file` against hostile CSV, XLS and XLSX files and rule files (S1509, BL-1500; the pattern of
`test_ofx_hostile.py`; shared-layer §4.3, A-import B.2 "Spreadsheets", B.3, T9, T15; INV-09, INV-14): each one is
refused with a reason that quotes nothing of the file and stages nothing, or read with every row in a bucket; a file
that states rows for nothing costs the import one entry, never one per row; no file text reaches an AI caller.

The readers' own hostile shapes are held at their level (`test_spreadsheet.py`, `test_old_xls.py`, `test_csv_rows.py`,
`test_tabular.py`); these tests hold that each reaches the operation as a refusal or a listed row."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest

from tests.api.support import body
from tests.importing import sheets
from tests.importing.session_support import SessionRig, uid
from tests.importing.sheets import Sheet, xlsx
from tests.mcp.support import data_of, error_of
from tests.transactions.support import K

pytestmark = [pytest.mark.op("import.parse_file"), pytest.mark.cap("CAP-IMP-CSV"), pytest.mark.cap("CAP-IMP-XLS")]

MARK = "ZQXMARK"
ACCOUNTS = [("Assets:Bank", "Assets", "2026-01-01", None)]
RULE = (
    "name: {name}\ncolumns: {{date: 1, amount: 2, payee: 3}}\ncolumn_count: 3\ndefault_account: Assets:Bank\n"
    "default_currency: EUR\nmatch: {{file_name: '{pattern}'}}\n"
)


@pytest.fixture
def rig(tmp_path: Path) -> SessionRig:
    r = SessionRig(tmp_path, [], ACCOUNTS)
    r.rule("csv.yaml", RULE.format(name="CSV", pattern="*.csv"))
    r.rule("sheet.yaml", RULE.format(name="Sheet", pattern="*.xls*"))
    return r


def write(tmp: Path, data: bytes, name: str) -> str:
    path = tmp / name
    path.write_bytes(data)
    return str(path)


def refused(rig: SessionRig, path: str) -> str:
    """The file is refused (`FILE_UNREADABLE {why: unreadable}`), its reason quoting nothing of it, nothing staged."""
    r = rig.post("import.parse_file", {"request_id": uid(), "file": {"path": path}})
    error = body(r)["error"]
    assert error["code"] == "FILE_UNREADABLE", error
    assert error["details"]["why"] == "unreadable"
    assert MARK not in r.text
    assert rig.files() == {}
    return error["details"]["reason"]


def parsed(rig: SessionRig, path: str) -> dict[str, Any]:
    return rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": path}})


# --- spreadsheets ---------------------------------------------------------------------------------------------------


def test_a_zip_bomb_is_refused(rig: SessionRig, tmp_path: Path) -> None:
    bomb = sheets.with_members(xlsx(Sheet("S", [[MARK]])), xl__media__bomb_bin=b"\0" * (8 * 1024 * 1024))
    assert "unpack" in refused(rig, write(tmp_path, bomb, "bomb.xlsx"))


def test_a_document_type_declaration_is_refused(rig: SessionRig, tmp_path: Path) -> None:
    """A DTD (an entity bomb or an external entity) never reaches a parser that would expand it (defusedxml)."""
    files = sheets.members(xlsx(Sheet("S", [[MARK]])))
    sheet = files["xl/worksheets/sheet1.xml"].decode()
    doctype = '<!DOCTYPE worksheet [<!ENTITY a "' + MARK + '"><!ENTITY b "&a;&a;&a;&a;">]>'
    files["xl/worksheets/sheet1.xml"] = sheet.replace("<worksheet", doctype + "<worksheet", 1).encode()
    refused(rig, write(tmp_path, sheets.rezip(files), "dtd.xlsx"))


def test_a_huge_stated_range_costs_one_entry_not_a_million(rig: SessionRig, tmp_path: Path) -> None:
    """A few bytes state 1,048,576 rows (A1:C1048576): the reader counts them as v0.3 did (S0296 V2), and the import
    lists their blank run as one entry (S1509), so its facts and its answer stay small."""
    rows = '<row r="1"><c r="A1" t="inlineStr"><is><t>2026-03-01</t></is></c><c r="B1"><v>1</v></c></row>'
    data = sheets.with_sheet_xml(rows, dimension="A1:C1048576")
    start = time.monotonic()
    r = rig.post("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, data, "range.xlsx")}})
    elapsed = time.monotonic() - start
    assert r.status_code == 200, r.text
    buckets = body(r)["data"]["source"]["buckets"]
    assert (buckets["rows"], buckets["lines"]) == (1_048_576, 1)
    assert buckets["not_transactions"] == [{"row": 2, "why": "blank", "through": 1_048_576}]
    assert len(r.content) < 10_000
    assert sum(len(v) for v in rig.files().values()) < 100_000
    assert elapsed < 60  # linear: a few seconds here; a quadratic cost would not end


def test_a_formula_with_no_saved_result_is_listed_never_read(rig: SessionRig, tmp_path: Path) -> None:
    rows = (
        '<row r="1"><c r="A1" t="inlineStr"><is><t>2026-03-01</t></is></c><c r="B1"><f>1+1</f></c>'
        '<c r="C1" t="inlineStr"><is><t>SHOP</t></is></c></row>'
    )
    data = sheets.with_sheet_xml(rows, calc=False)
    buckets = parsed(rig, write(tmp_path, data, "formula.xlsx"))["source"]["buckets"]
    assert (buckets["lines"], [(x["row"], x["column"]) for x in buckets["rejected"]]) == (0, [(1, 2)])


def test_a_cell_longer_than_a_spreadsheet_holds_is_refused(rig: SessionRig, tmp_path: Path) -> None:
    rows = f'<row r="1"><c r="A1" t="inlineStr"><is><t>{MARK * 4000}</t></is></c></row>'
    refused(rig, write(tmp_path, sheets.with_sheet_xml(rows), "long.xlsx"))


def test_a_text_file_under_a_spreadsheet_name_is_refused_from_its_head(rig: SessionRig, tmp_path: Path) -> None:
    assert "XLS or XLSX" in refused(rig, write(tmp_path, f"<html>{MARK}</html>".encode(), "statement.xls"))


def test_a_damaged_old_xls_is_refused(rig: SessionRig, tmp_path: Path) -> None:
    data = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + MARK.encode() * 100
    refused(rig, write(tmp_path, data, "broken.xls"))


# --- CSV ------------------------------------------------------------------------------------------------------------


def test_a_workbook_under_a_csv_name_is_refused_from_its_head(rig: SessionRig, tmp_path: Path) -> None:
    assert ".csv name" in refused(rig, write(tmp_path, xlsx(Sheet("S", [[MARK]])), "statement.csv"))


def test_bytes_that_are_not_text_in_the_rules_encoding_are_refused(rig: SessionRig, tmp_path: Path) -> None:
    refused(rig, write(tmp_path, b"2026-03-01,1.00," + MARK.encode() + b"\xff\xfe\n", "latin.csv"))


def test_a_quote_never_closed_is_refused(rig: SessionRig, tmp_path: Path) -> None:
    refused(rig, write(tmp_path, f'2026-03-01,1.00,"{MARK}\n2026-03-02,2.00,x\n'.encode(), "quote.csv"))


def test_a_file_of_empty_lines_costs_one_entry(rig: SessionRig, tmp_path: Path) -> None:
    data = b"2026-03-01,1.00,SHOP\n" + b"\n" * 200_000
    buckets = parsed(rig, write(tmp_path, data, "empty.csv"))["source"]["buckets"]
    assert buckets["rows"] == 200_002
    assert buckets["not_transactions"] == [{"row": 2, "why": "blank", "through": 200_002}]


def test_a_field_longer_than_1024_characters_lists_its_row_never_cut(rig: SessionRig, tmp_path: Path) -> None:
    data = f"2026-03-01,1.00,{'P' * 1024}\n2026-03-02,2.00,{'P' * 1025}\n".encode()
    buckets = parsed(rig, write(tmp_path, data, "long.csv"))["source"]["buckets"]
    assert buckets["lines"] == 1
    assert [(x["row"], x["column"], x["why"]) for x in buckets["rejected"]] == [(2, 3, "field_long")]


def test_a_formula_like_cell_is_plain_untrusted_text_to_an_agent(rig: SessionRig, tmp_path: Path) -> None:
    """A cell written as a spreadsheet formula (`=HYPERLINK(...)`) is a payee's text, marked untrusted (INV-09)."""
    data = b'2026-03-01,1.00,"=HYPERLINK(""http://example.invalid"",""x"")"\n'
    path = write(tmp_path, data, "formula.csv")
    out = data_of(rig.agent().call("import_parse_file", {"workspace": K, "request_id": uid(), "file": {"path": path}}))
    assert out["drafts_page"]["items"][0]["payee"] == {"untrusted": '=HYPERLINK("http://example.invalid","x")'}


def test_a_nul_in_a_cell_is_carried_as_text_never_a_fault(rig: SessionRig, tmp_path: Path) -> None:
    """The CSV reader takes a NUL as a character of its cell (S0282); what a save writes of it is I7's (BL-1525). The
    file is not named `nul.csv`: on Windows that names the NUL device, refused `not_local` (S1511)."""
    items = parsed(rig, write(tmp_path, b"2026-03-01,1.00,AB\x00C\n", "nul-in-a-cell.csv"))["drafts_page"]["items"]
    assert items[0]["payee"] == "AB\x00C"


def test_no_rule_fits_tells_an_agent_nothing_of_the_file(rig: SessionRig, tmp_path: Path) -> None:
    path = write(tmp_path, f"{MARK},1\n".encode(), "statement.txt.CSV.bak.csv")
    (rig.workspace / ".finzytrack" / "rules" / "csv.yaml").unlink()
    out = error_of(rig.agent().call("import_parse_file", {"workspace": K, "request_id": uid(), "file": {"path": path}}))
    assert out["code"] == "RULE_NONE_FITS"
    assert MARK not in str(out)


@pytest.mark.parametrize("kind", ["xlsx", "csv"])
def test_the_window_gets_the_first_line_of_any_file_type(rig: SessionRig, tmp_path: Path, kind: str) -> None:
    data = xlsx(Sheet("S", [["Statement 0042", "x"]])) if kind == "xlsx" else b"Statement 0042,x\n"
    for f in ("csv.yaml", "sheet.yaml"):
        (rig.workspace / ".finzytrack" / "rules" / f).unlink()
    r = rig.post("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, data, f"s.{kind}")}})
    assert body(r)["error"]["details"] == {"first_line": "Statement 0042,x"}


def test_a_long_first_line_is_cut_short(rig: SessionRig, tmp_path: Path) -> None:
    (rig.workspace / ".finzytrack" / "rules" / "csv.yaml").unlink()
    r = rig.post(
        "import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, b"x" * 5000 + b"\n", "s.csv")}}
    )
    first = body(r)["error"]["details"]["first_line"]
    assert first == "x" * 1024 + " [cut short]"


# --- hostile rule files ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        f"name: !!python/object/apply:os.system ['{MARK}']\n",
        pytest.param("a: " + "[" * 20000 + "\n", id="20000-nested-lists"),
        f"name: Evil\ncolumns: [{MARK}\n",
    ],
)
def test_a_hostile_rule_file_beside_a_good_one_changes_nothing(rig: SessionRig, tmp_path: Path, text: str) -> None:
    rig.rule("evil.yaml", text)
    data = parsed(rig, write(tmp_path, b"2026-03-01,1.00,SHOP\n", "march.csv"))
    assert data["source"]["rule"] == "CSV"


def test_a_hostile_rule_named_is_refused_quoting_nothing_of_it(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("evil.yaml", f"name: Evil\ncolumns: {{date: 1, amount: 2}}\nname: {MARK}\n")
    r = rig.post(
        "import.parse_file",
        {"request_id": uid(), "rule": "Evil", "file": {"path": write(tmp_path, b"2026-03-01,1.00,x\n", "m.csv")}},
    )
    assert body(r)["error"]["code"] == "RULE_UNKNOWN"  # a file that is no valid YAML gives no name
    assert MARK not in r.text


# --- the head check runs before the hash pass (RS-1) ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "data", "refused_"),
    [
        ("a.xls", b"<html>", True),
        ("a.xlsx", b"Date,Amount\n", True),
        ("a.XLSX", b"PK\x03\x04rest", False),
        ("a.xls", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1rest", False),
        ("a.csv", b"PK\x03\x04rest", True),
        ("a.csv", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1rest", True),
        ("a.csv", b"Date,Amount\n", False),
    ],
)
def test_the_head_check_refuses_a_file_not_of_its_type_from_its_first_bytes(
    name: str, data: bytes, refused_: bool
) -> None:
    import io

    from app.importing.core.buckets import UnreadableFile
    from app.importing.statement_files import head_check

    file = io.BytesIO(data)
    if refused_:
        with pytest.raises(UnreadableFile):
            head_check(name)(file)
    else:
        head_check(name)(file)
    assert file.tell() == 0  # the reader reads from the file's start


# --- S1509 fix round 1 (security red team RT-1, RT-2) ------------------------------------------------------------


@pytest.mark.parametrize("encoding", ["undefined", '"\\0"', '"\\ud800"'])
def test_a_rule_whose_encoding_python_refuses_beside_a_good_one_changes_nothing(
    rig: SessionRig, tmp_path: Path, encoding: str
) -> None:
    """RT-1: one 60-byte rule file of this shape made every tabular import answer INTERNAL."""
    rig.rule("poison.yaml", f"name: Poison\ncolumns: {{date: 1, amount: 2}}\nencoding: {encoding}\n")
    data = parsed(rig, write(tmp_path, b"2026-03-01,1.00,SHOP\n", "march.csv"))
    assert data["source"]["rule"] == "CSV"


def test_a_rules_account_that_utf_8_cannot_write_is_the_rules_fault(rig: SessionRig, tmp_path: Path) -> None:
    """BL-1565: it reached SQLite and answered INTERNAL."""
    rig.rule(
        "broken.yaml",
        'name: Broken\ncolumns: {date: 1, amount: 2}\ncolumn_count: 2\ndefault_account: "Assets:\\uD800"\n',
    )
    path = write(tmp_path, b"2026-03-01,1.00\n", "march.csv")
    r = rig.post("import.parse_file", {"request_id": uid(), "file": {"path": path}, "rule": "Broken"})
    told = body(r)["error"]
    assert (told["code"], told["details"]["rule"], told["details"]["key"]) == (
        "RULE_INVALID",
        "Broken",
        "default_account",
    )
    assert rig.files() == {}


@pytest.mark.parametrize(("line", "bucket"), [(b"x\n", "not_transactions"), (b"1\n", "rejected")])
def test_a_file_of_one_repeated_shape_costs_one_entry(
    rig: SessionRig, tmp_path: Path, line: bytes, bucket: str
) -> None:
    """RT-2: 200,000 rows of one shape (no amount; one cell where the rule says three) are one entry each, so the
    answer and the import stay small whatever the file's length; the rows are all counted."""
    r = rig.post("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, line * 200_000, "r.csv")}})
    buckets = body(r)["data"]["source"]["buckets"]
    assert buckets["rows"] == 200_001
    assert (buckets[bucket][0]["row"], buckets[bucket][0]["through"]) == (1, 200_000)
    assert buckets["not_transactions"][-1] == {"row": 200_001, "through": None, "why": "blank"}  # the empty last line
    assert len(buckets["not_transactions"]) + len(buckets["rejected"]) == 2
    assert len(r.content) < 10_000
    assert sum(len(v) for v in rig.files().values()) < 100_000
