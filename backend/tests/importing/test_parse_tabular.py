"""`import.parse_file` for CSV, XLS and XLSX by rule (`app.importing.operations`; A-import B.2, B.7 I4b part 2; Flow 1
steps 2 and 2b, IC1, T15; CAP-IMP-CSV, CAP-IMP-XLS, CAP-IMP-RULES-TABULAR, CAP-RECON-IMPORT-CHECK; S1509, BL-1500),
over the HTTP edge and through MCP, with a real session store, real rule files in the workspace's
`.finzytrack/rules/` and a synthetic mirror (INV-23: every name, amount, id and date is invented).

Spec, from the design: a CSV, XLS or XLSX statement is read by the rule the caller names, or by the one rule whose
`match` fits the file (none: `RULE_NONE_FITS`, the file's first line to the window only; several: `RULE_SEVERAL_FIT`
with their names); a rule that states no column count reads no line and answers its proposal
(`COLUMNS_NOT_CONFIRMED`, the titles to the window only); the account is the one given or the rule's
(`ANCHOR_NEEDED` with neither); the currency the one given, the rule's, or the account's one `open` currency
(`CURRENCY_NEEDED` otherwise); every row in a bucket, the Balance column's statement check (`none` without one), the
lines as drafts; a refused file stages nothing; a stop while the rows are read applies nothing."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path
from typing import Any, BinaryIO

import pytest

from app.importing import statement_files
from app.importing.rules.model import TabularRule
from app.importing.statement_files import FileKind
from app.platform.callers import Caller
from tests.api.support import body
from tests.importing import old_xls_files
from tests.importing.session_support import SessionRig, uid
from tests.importing.sheets import Fmt, Sheet, xlsx
from tests.mcp.support import data_of, error_of
from tests.transactions.support import K, P, T

pytestmark = [
    pytest.mark.op("import.parse_file"),
    pytest.mark.cap("CAP-IMP-CSV"),
    pytest.mark.cap("CAP-IMP-XLS"),
    pytest.mark.cap("CAP-IMP-RULES-TABULAR"),
    pytest.mark.cap("CAP-RECON-IMPORT-CHECK"),
]

ACCOUNTS = [
    ("Assets:Bank:Checking", "Assets", "2026-01-01", None),
    ("Assets:Bank:Dollars", "Assets", "2026-01-01", None),
    ("Assets:Bank:Multi", "Assets", "2026-01-01", None),
    ("Assets:Bank:Yen", "Assets", "2026-01-01", None),
    ("Expenses:Food", "Expenses", "2026-01-01", None),
    ("Equity:Opening", "Equity", "2026-01-01", None),
]
CURRENCIES = {"Assets:Bank:Dollars": ["USD"], "Assets:Bank:Multi": ["USD", "EUR"], "Assets:Bank:Yen": ["JPY"]}
LEDGER = [T("2026-03-01", "Opening", "", (P("Assets:Bank:Checking", "1000.00"), P("Equity:Opening", "-1000.00")))]

TITLE = "Date,Description,Debit,Credit,Balance"
CSV = (
    "Statement of account 0042\n"
    f"{TITLE}\n"
    "04/03/2026,CORNER BAKERY,12.50,,987.50\n"
    "05/03/2026,PAYROLL,,2400.00,3387.50\n"
    "06/03/2026,COFFEE,3.00,,3384.50\n"
)
RULE = """\
name: {name}
skip_lines_start: 2
date_format: "%d/%m/%Y"
columns: {{date: 1, payee: 2, amount_debit: 3, amount_credit: 4, balance: 5}}
{more}
"""
CSV_RULE = RULE.format(
    name="Test Bank CSV",
    more=(
        "column_count: 5\ndefault_account: Assets:Bank:Checking\ndefault_currency: EUR\n"
        "match: {file_name: 'bank_*.csv'}"
    ),
)


@pytest.fixture
def rig(tmp_path: Path) -> SessionRig:
    return SessionRig(tmp_path, LEDGER, ACCOUNTS, currencies=CURRENCIES)


def write(tmp: Path, data: bytes | str, name: str = "bank_march.csv") -> str:
    path = tmp / name
    path.write_bytes(data.encode() if isinstance(data, str) else data)
    return str(path)


def parse(rig: SessionRig, path: str, **more: Any) -> Any:
    return rig.post("import.parse_file", {"request_id": uid(), "file": {"path": path}, **more})


def code(response: Any) -> tuple[str, Any]:
    error = body(response)["error"]
    return error["code"], error["details"]


def agent_parse(rig: SessionRig, path: str, **more: Any) -> dict[str, Any]:
    return rig.agent().call("import_parse_file", {"workspace": K, "request_id": uid(), "file": {"path": path}, **more})


def sheet_rows() -> list[list[Any]]:
    money = "#,##0.00"
    return [
        ["Statement of account 0042"],
        TITLE.split(","),
        [date(2026, 3, 4), "CORNER BAKERY", Fmt(12.5, money), None, Fmt(987.5, money)],
        [date(2026, 3, 5), "PAYROLL", None, Fmt(2400, money), Fmt(3387.5, money)],
        [date(2026, 3, 6), "COFFEE", Fmt(3, money), None, Fmt(3384.5, money)],
    ]


# --- a file read by the rule that fits it -----------------------------------------------------------------------------


def test_a_csv_file_is_read_by_the_rule_that_fits_its_name(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", CSV_RULE)
    rig.rule("other.yaml", RULE.format(name="Other", more="column_count: 5\nmatch: {file_name: 'other_*.csv'}"))
    data = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, CSV)}})
    source = data["source"]
    assert str(tmp_path) not in str(data)  # the path never comes back (INV-23)
    assert (source["name"], source["kind"], source["rule"]) == ("bank_march.csv", "csv", "Test Bank CSV")
    assert (source["anchor_account"], source["anchor_from"], source["currency"]) == (
        "Assets:Bank:Checking",
        "rule",
        "EUR",
    )
    assert source["dates"] == {"first": "2026-03-04", "last": "2026-03-06"}
    assert source["ledger_ends"] == "2026-03-01"
    # two header lines and the empty line after the last line break (v0.3 counted it): every row in a bucket
    assert source["buckets"] == {
        "rows": 6,
        "lines": 3,
        "not_transactions": [
            {"row": 1, "through": 2, "why": "header"},  # a run of one kind is one entry (S1509 RT-2)
            {"row": 6, "through": None, "why": "blank"},
        ],
        "rejected": [],
        "counts": {"not_transactions": {"blank": 1, "header": 2}, "rejected": {}},
        "unlisted": {"not_transactions": 0, "rejected": 0},
    }
    statement = source["statement"]
    assert (statement["kind"], statement["opening"], statement["closing"], statement["as_of"]) == (
        "balance_column",
        "1000.00",
        "3384.50",
        "2026-03-06",
    )
    assert (statement["lines_sum"], statement["breaks"], statement["sign_reversed"]) == ("2384.50", [], False)
    assert statement["not_checked"] == [{"row": 3, "why": "opening"}]
    assert (statement["counts"], statement["unlisted"]) == (
        {"breaks": {}, "not_checked": {"opening": 1}},
        {"breaks": 0, "not_checked": 0},
    )
    page = data["drafts_page"]
    assert [(d["row"], d["date"], d["payee"], d["anchor"]["amount"]) for d in page["items"]] == [
        (3, "2026-03-04", "CORNER BAKERY", "-12.50"),
        (4, "2026-03-05", "PAYROLL", "2400.00"),
        (5, "2026-03-06", "COFFEE", "-3.00"),
    ]
    assert page["items"][0]["other"] == [{"account": None, "amount": "12.50", "currency": "EUR"}]


def test_a_misread_balance_breaks_at_its_row(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", CSV_RULE)
    data = rig.ok(
        "import.parse_file",
        {"request_id": uid(), "file": {"path": write(tmp_path, CSV.replace("3387.50", "3388.50"))}},
    )
    breaks = data["source"]["statement"]["breaks"]
    assert [(b["row"], b["stated"], b["expected"], b["off_by"]) for b in breaks] == [
        (4, "3388.50", "3387.50", "1.00"),
        (5, "3384.50", "3385.50", "-1.00"),
    ]


@pytest.mark.parametrize(
    ("kind", "build"),
    [
        ("xlsx", lambda: xlsx(Sheet("Statement", sheet_rows()))),
        ("xls", lambda: old_xls_files.xls(old_xls_files.Sheet("Statement", sheet_rows()))),
    ],
)
def test_a_spreadsheet_is_read_by_its_rule_alike(rig: SessionRig, tmp_path: Path, kind: str, build: Any) -> None:
    rig.rule(
        "sheet.yaml",
        RULE.format(
            name=f"Test Bank {kind}",
            more=f"column_count: 5\ndefault_account: Assets:Bank:Checking\ndefault_currency: EUR\n"
            f"match: {{file_name: 'bank_*.{kind}'}}",
        ),
    )
    data = rig.ok(
        "import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, build(), f"bank_m.{kind}")}}
    )
    source = data["source"]
    assert (source["kind"], source["rule"]) == (kind, f"Test Bank {kind}")
    assert [(d["date"], d["payee"], d["anchor"]["amount"]) for d in data["drafts_page"]["items"]] == [
        ("2026-03-04", "CORNER BAKERY", "-12.50"),
        ("2026-03-05", "PAYROLL", "2400.00"),
        ("2026-03-06", "COFFEE", "-3.00"),
    ]
    assert (source["statement"]["opening"], source["statement"]["closing"]) == ("1000.00", "3384.50")


def test_an_xlsx_under_an_xls_name_is_read_by_its_bytes(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule(
        "bank.yaml",
        RULE.format(name="R", more="column_count: 5\ndefault_account: Assets:Bank:Checking\ndefault_currency: EUR"),
    )
    data = rig.ok(
        "import.parse_file",
        {"request_id": uid(), "rule": "R", "file": {"path": write(tmp_path, xlsx(Sheet("S", sheet_rows())), "m.xls")}},
    )
    assert data["source"]["kind"] == "xlsx"


def test_a_rule_fits_by_a_header_text(rig: SessionRig, tmp_path: Path) -> None:
    common = "column_count: 5\ndefault_account: Assets:Bank:Checking\ndefault_currency: EUR\n"
    rig.rule("a.yaml", RULE.format(name="Ours", more=common + "match: {file_name: '*.csv', header: 'account 0042'}"))
    rig.rule("b.yaml", RULE.format(name="Theirs", more=common + "match: {file_name: '*.csv', header: 'account 9999'}"))
    data = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, CSV, "any.csv")}})
    assert data["source"]["rule"] == "Ours"


def test_the_rule_named_is_used_whatever_its_match(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", CSV_RULE)
    data = rig.ok(
        "import.parse_file",
        {"request_id": uid(), "rule": "Test Bank CSV", "file": {"path": write(tmp_path, CSV, "download.csv")}},
    )
    assert data["source"]["rule"] == "Test Bank CSV"


def test_an_agent_reads_a_csv_into_its_own_import(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", CSV_RULE)
    data = data_of(agent_parse(rig, write(tmp_path, CSV)))
    assert str(tmp_path) not in str(data)
    assert data["source"]["rule"] == {"untrusted": "Test Bank CSV"}  # rule text is untrusted text (INV-09)
    assert [d["payee"] for d in data["drafts_page"]["items"]] == [
        {"untrusted": "CORNER BAKERY"},
        {"untrusted": "PAYROLL"},
        {"untrusted": "COFFEE"},
    ]


# --- the refusals of the choice (Flow 1 step 2) -----------------------------------------------------------------------


@pytest.mark.error_code("RULE_NONE_FITS")
def test_no_rule_fits_and_the_window_alone_gets_the_first_line(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", CSV_RULE)
    path = write(tmp_path, CSV, "download.csv")
    assert code(parse(rig, path)) == ("RULE_NONE_FITS", {"first_line": "Statement of account 0042"})
    out = error_of(agent_parse(rig, path))
    assert (out["code"], out["details"]) == ("RULE_NONE_FITS", {})  # file text: window only (T15)
    assert "0042" not in str(out)
    assert rig.files() == {}


def assistant_parse(rig: SessionRig, path: str, **more: Any) -> dict[str, Any]:
    """The details of the refusal the built-in assistant's `import.parse_file` gets."""
    import asyncio

    from anyio import to_thread

    from app.domain.errors import DomainError
    from app.main import REGISTRY
    from app.ops.dispatcher import Dispatcher
    from app.ops.window_only import is_out

    dispatcher = Dispatcher(REGISTRY, rig.container, to_thread.run_sync, strict=True)
    payload = {"request_id": uid(), "file": {"path": path}, **more}
    with pytest.raises(DomainError) as caught:
        asyncio.run(dispatcher.call("import.parse_file", K, payload, Caller("assistant", None, "chat-1")))
    details: Any = caught.value.details
    given = {name: getattr(details, name) for name in details.__dataclass_fields__}
    given = {name: v for name, v in given.items() if not is_out(v)}
    return {"code": caught.value.code, **given}


def test_s1513_the_assistant_gets_no_text_of_a_refused_file(rig: SessionRig, tmp_path: Path) -> None:
    """T15 through S1048's `is_ai_caller` (BL-1138): the built-in assistant is an AI caller, so neither refusal that
    quotes the file to the window (its first line, its titles) quotes it to the assistant. Must not pass: a rule
    that asks `is_ai_app`, which is false for the assistant. The two fields are marked window-only (S1531)."""
    rig.rule("bank.yaml", CSV_RULE)
    rig.rule("new.yaml", RULE.format(name="New", more="default_account: Assets:Bank:Checking\ndefault_currency: EUR"))
    path = write(tmp_path, CSV, "download.csv")
    assert assistant_parse(rig, path) == {"code": "RULE_NONE_FITS"}
    titles = assistant_parse(rig, path, rule="New")
    assert titles == {"code": "COLUMNS_NOT_CONFIRMED", "rule": "New", "proposal": 5, "title_row": 2}  # no `titles`
    assert rig.files() == {}


def test_no_rule_at_all_is_none_fits(rig: SessionRig, tmp_path: Path) -> None:
    assert code(parse(rig, write(tmp_path, CSV)))[0] == "RULE_NONE_FITS"


@pytest.mark.error_code("RULE_SEVERAL_FIT")
def test_several_rules_fit_and_none_is_picked(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("a.yaml", CSV_RULE)
    rig.rule("b.yaml", CSV_RULE.replace("Test Bank CSV", "Another Bank"))
    assert code(parse(rig, write(tmp_path, CSV))) == ("RULE_SEVERAL_FIT", {"rules": ["Another Bank", "Test Bank CSV"]})
    assert rig.files() == {}


@pytest.mark.error_code("RULE_UNKNOWN")
def test_a_rule_name_no_file_gives_is_unknown(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", CSV_RULE)
    assert code(parse(rig, write(tmp_path, CSV), rule="Nope")) == ("RULE_UNKNOWN", {"rule": "Nope"})


@pytest.mark.error_code("RULE_INVALID")
def test_an_invalid_rule_named_is_refused_with_its_key(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", "name: Broken\ncolumns: {amount: 2}\n")
    out = code(parse(rig, write(tmp_path, CSV), rule="Broken"))
    assert out == ("RULE_INVALID", {"rule": "Broken", "key": "columns.date", "why": "The rule needs the date column."})


@pytest.mark.error_code("COLUMNS_NOT_CONFIRMED")
def test_a_rule_without_a_column_count_answers_its_proposal(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule(
        "bank.yaml",
        RULE.format(name="New", more="default_account: Assets:Bank:Checking\ndefault_currency: EUR"),
    )
    path = write(tmp_path, CSV)
    assert code(parse(rig, path, rule="New")) == (
        "COLUMNS_NOT_CONFIRMED",
        {"rule": "New", "proposal": 5, "title_row": 2, "titles": TITLE.split(",")},
    )
    out = error_of(agent_parse(rig, path, rule="New"))
    assert out["details"] == {"rule": {"untrusted": "New"}, "proposal": 5, "title_row": 2}  # T15: no `titles`
    assert rig.files() == {}


# --- the account and the currency -------------------------------------------------------------------------------------


def test_the_account_given_wins_over_the_rules(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", CSV_RULE)
    data = rig.ok(
        "import.parse_file",
        {"request_id": uid(), "anchor_account": "Assets:Bank:Multi", "file": {"path": write(tmp_path, CSV)}},
    )
    assert (data["source"]["anchor_account"], data["source"]["anchor_from"]) == ("Assets:Bank:Multi", "given")


@pytest.mark.error_code("ANCHOR_NEEDED")
def test_no_account_given_or_in_the_rule_is_anchor_needed(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", CSV_RULE.replace("default_account: Assets:Bank:Checking\n", ""))
    assert code(parse(rig, write(tmp_path, CSV)))[0] == "ANCHOR_NEEDED"


def test_the_currency_given_replaces_the_rules(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", CSV_RULE)
    data = rig.ok("import.parse_file", {"request_id": uid(), "currency": "USD", "file": {"path": write(tmp_path, CSV)}})
    assert data["source"]["currency"] == "USD"
    assert {d["anchor"]["currency"] for d in data["drafts_page"]["items"]} == {"USD"}


def test_the_accounts_one_currency_is_used_when_the_rule_states_none(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", CSV_RULE.replace("default_currency: EUR\n", ""))
    data = rig.ok(
        "import.parse_file",
        {"request_id": uid(), "anchor_account": "Assets:Bank:Dollars", "file": {"path": write(tmp_path, CSV)}},
    )
    assert data["source"]["currency"] == "USD"


@pytest.mark.error_code("CURRENCY_NEEDED")
@pytest.mark.parametrize("account", ["Assets:Bank:Checking", "Assets:Bank:Multi"])  # its open lists none; two
def test_no_currency_to_tell_is_currency_needed(rig: SessionRig, tmp_path: Path, account: str) -> None:
    rig.rule("bank.yaml", CSV_RULE.replace("default_currency: EUR\n", ""))
    out = code(parse(rig, write(tmp_path, CSV), anchor_account=account))
    assert out == ("CURRENCY_NEEDED", {"account": account})


def test_a_currency_the_account_does_not_take_is_refused(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", CSV_RULE)
    out = code(parse(rig, write(tmp_path, CSV), anchor_account="Assets:Bank:Dollars"))
    assert out == ("ANCHOR_WRONG_CURRENCY", {"account": "Assets:Bank:Dollars", "currency": "EUR"})


def test_a_file_without_a_balance_column_has_no_statement_check(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule(
        "bank.yaml",
        CSV_RULE.replace("amount_credit: 4, balance: 5", "amount_credit: 4"),
    )
    statement = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, CSV)}})["source"][
        "statement"
    ]
    assert (statement["kind"], statement["closing"], statement["lines_sum"]) == ("none", None, "2384.50")


# --- unread rows and the Balance column (S1520, BL-1563): no sum, no verdict ------------------------------------------

BALANCED = (
    "name: Card\nskip_lines_start: 1\nskip_lines_end: 0\ncolumn_count: 4\n"
    "columns: {date: 1, payee: 2, amount: 3, balance: 4}\ndefault_account: Assets:Bank:Checking\n"
    "default_currency: EUR\nmatch: {file_name: 'bank_*.csv'}\n"
)


def parsed_rows(rig: SessionRig, tmp: Path, *rows: str, rule: str = BALANCED, into: str | None = None) -> Any:
    """The answer for a file of `rows` (date, payee, amount, balance; March 2026), in the import `into`."""
    rig.rule("bank.yaml", rule)
    path = write(tmp, "Date,Payee,Amount,Balance\n" + "".join(f"{r}\n" for r in rows), f"bank_{uid()}.csv")
    more = {} if into is None else {"session_id": into}
    return rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": path}, **more})


UNREAD_FILES = {
    "a purchase after an unread payment, right signs": (
        *("2026-03-02,SHOP,30.00,100.00", "2026-03-03,PAID,4O.OO,60.00", "2026-03-04,GROCER,20.00,80.00"),
    ),
    "the same, reversed signs": (
        *("2026-03-02,SHOP,-30.00,100.00", "2026-03-03,PAID,4O.OO,60.00", "2026-03-04,GROCER,-20.00,80.00"),
    ),
    # the reviewers' files (fix round 1): V1, V1 with the end only reversed signs give, RT-M1 both ways, V2, RT-L1
    "one day, money swept out": (
        *("2026-03-31,SALARY,500.00,500.00", "2026-03-31,SWEEP,-3OO.00,200.00", "2026-03-31,RENT,-200.00,0.00"),
    ),
    "one day, two equal steps": (
        *("2026-03-02,A,-20.00,80.00", "2026-03-02,B,-1O.OO,70.00", "2026-03-02,C,-10.00,60.00"),
    ),
    "days oldest first, each newest first, right signs": (
        *("2026-03-02,A,20.00,140.00", "2026-03-02,B,20.00,120.00", "2026-03-03,C,-15.00,125.00"),
        *("2026-03-04,D,4O.OO,120.00", "2026-03-05,E,7.00,127.00"),
    ),
    "days oldest first, each newest first, reversed signs": (
        *("2026-03-02,A,-20.00,140.00", "2026-03-02,B,-20.00,120.00", "2026-03-03,C,15.00,125.00"),
        *("2026-03-04,D,4O.OO,120.00", "2026-03-05,E,-7.00,127.00"),
    ),
    "newest first with one date read, both balances printed": (
        *("2026-03-03,CLOSING,,70.00", "2026-03-03,A,-1O.OO,70.00", "2026-03-02,B,-20.00,80.00"),
        "2026-03-02,OPENING,,100.00",
    ),
    "only a line of nothing agrees": (
        *("2026-03-02,A,5.00,100.00", "2026-03-03,WAIVED,0.00,100.00", "2026-03-04,B,-10.00,90.00"),
        *("2026-03-05,C,x9,85.00", "2026-03-06,D,1.00,86.00"),
    ),
    "some balance cells are empty": ("2026-03-02,A,5.00,", "2026-03-03,B,1.O,", "2026-03-04,C,1.00,107.00"),
    "only a printed balance": ("2026-03-01,OPENING,,100.00", "2026-03-02,A,5.00,", "2026-03-03,B,1.O,"),
}


def test_a_file_with_an_unread_row_has_no_verdict_and_says_so(rig: SessionRig, tmp_path: Path) -> None:
    told = {
        "unread_rows": 1,
        "message": (
            "The balances could not be checked, because 1 row was not read. "
            "source.buckets.rejected lists them with why "
            "(at most 1,000 entries; source.buckets.counts.rejected counts every row)."
        ),
    }
    nothing: tuple[Any, ...] = (None, None, None, None, 0, [], [], False)
    into = None
    for name, rows in UNREAD_FILES.items():
        data = parsed_rows(rig, tmp_path, *rows, into=into)
        into = data["session_id"]
        s = data["source"]["statement"]
        keys = ("opening", "closing", "as_of", "closing_ledger_sign", "checked_rows", "breaks", "not_checked")
        assert (*(s[k] for k in keys), s["sign_reversed"]) == nothing, name
        assert (s["kind"], data["balances_not_checked"]) == ("balance_column", told), name
    read = "2026-03-02,SHOP,30.00,100.00"
    two = parsed_rows(rig, tmp_path, "2026-03-01,X,1.O,70.00", read, "2026-03-03,X,1.O,99.00", into=into)
    assert two["balances_not_checked"]["unread_rows"] == 2
    assert "2 rows were not read" in two["balances_not_checked"]["message"]
    assert two["source"]["statement"]["lines_sum"] == "30.00"
    totals = rig.get("import.drafts.totals", session_id=into)["data"]["sources"]
    assert {(x["opening"], x["closing"]) for x in totals} == {(None, None)}  # neither is given there either


def test_an_ai_app_is_told_that_a_files_balances_were_not_checked(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", BALANCED)
    rows = "\n".join(["Date,Payee,Amount,Balance", *UNREAD_FILES["one day, money swept out"], ""])
    assert data_of(agent_parse(rig, write(tmp_path, rows)))["balances_not_checked"]["unread_rows"] == 1


READ = ("2026-03-02,A,-5.00,95.00", "2026-03-03,B,-5.00,90.00", "2026-03-04,C,20.00,110.00")


def test_rows_the_reader_sets_aside_cost_the_check_nothing(rig: SessionRig, tmp_path: Path) -> None:
    # no digit at all, or as wide as the rule says with no date and no digit in the amount; and the rule's own footer
    first, second, third = READ
    data = parsed_rows(
        rig,
        tmp_path,
        *(first, ",ref 123456,,", ",,,", second, ",UPI 98/76,,", "Continued", third, "* no signature needed"),
        "Total 20.00 on page 1 of 1",
        rule=BALANCED.replace("skip_lines_end: 0", "skip_lines_end: 2"),  # the empty record after the last break too
    )
    s = data["source"]["statement"]
    assert data["balances_not_checked"] is None
    assert (s["opening"], s["closing"], s["checked_rows"], s["breaks"]) == ("100.00", "110.00", 2, [])


@pytest.mark.parametrize(
    "row",
    [
        "Pending,SHOP,-3.00,",  # money, and a date nobody can read
        ",SHOP,-3.00,",  # a bank that prints a day's date once
        "Total,,20.00,110.00",  # shaped as the row above
        "Page 1 of 2",  # as narrow as a line that lost its separators
        "2026-03-05,FEE WAIVED,,",  # a date and no amount
        ",,EUR 1 = USD 1.08,",  # a digit in the amount cell
    ],
)
def test_a_listed_row_that_may_be_a_transaction_leaves_the_balances_unchecked(
    rig: SessionRig, tmp_path: Path, row: str
) -> None:
    data = parsed_rows(rig, tmp_path, *READ, row)
    assert data["balances_not_checked"]["unread_rows"] == 1
    assert (data["source"]["statement"]["checked_rows"], data["source"]["statement"]["closing"]) == (0, None)


def test_a_file_with_no_balance_to_check_says_nothing_of_one(rig: SessionRig, tmp_path: Path) -> None:
    unread = "2026-03-03,X,1.O,90.00"  # the only balance of the first file
    data = parsed_rows(rig, tmp_path, "2026-03-02,A,-5.00,", unread)
    assert (data["source"]["statement"]["kind"], data["balances_not_checked"]) == ("none", None)
    no_column = BALANCED.replace(", balance: 4", "")
    data = parsed_rows(rig, tmp_path, "2026-03-02,A,-5.00,95.00", unread, rule=no_column, into=data["session_id"])
    assert (data["source"]["statement"]["kind"], data["balances_not_checked"]) == ("none", None)


# --- refused, stopped, repeated -------------------------------------------------------------------------------------


def test_a_file_its_rule_cannot_read_stages_nothing(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", CSV_RULE)
    out = code(parse(rig, write(tmp_path, CSV.encode("utf-16"))))  # not text in the rule's encoding (utf-8)
    assert out[0] == "FILE_UNREADABLE"
    assert out[1]["why"] == "unreadable"
    assert rig.files() == {}


def test_a_reader_fault_stages_nothing_tabular(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.importing import operations

    def boom(*_a: object, **_k: object) -> object:
        raise RuntimeError

    rig.rule("bank.yaml", CSV_RULE)
    monkeypatch.setattr(operations, "outcomes", boom)
    assert parse(rig, write(tmp_path, CSV)).status_code == 500
    assert rig.files() == {}


def test_a_stop_while_the_rows_are_read_applies_nothing(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = statement_files.read_rows

    def stopping(*args: Any) -> Any:
        rows = real(*args)
        assert not isinstance(rows, statement_files.ColumnsNotConfirmed)

        def later() -> Iterator[Any]:
            for n, row in enumerate(rows):
                if n == 1:
                    rig.container.containers.pop(K)  # the workspace's open ends mid-read
                yield row

        return later()

    rig.rule("bank.yaml", CSV_RULE)
    monkeypatch.setattr(statement_files, "STOP_EVERY", 1)
    monkeypatch.setattr(statement_files, "read_rows", stopping)
    out = parse(rig, write(tmp_path, CSV))
    assert code(out)[0] in {"MIRROR_UNAVAILABLE", "WORKSPACE_NOT_OPEN"}
    assert [p for p in rig.files() if not p.startswith(".")] == []


def test_a_repeat_answers_the_first_answer_after_the_rule_is_gone(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", CSV_RULE)
    payload = {"request_id": uid(), "file": {"path": write(tmp_path, CSV)}}
    first = rig.ok("import.parse_file", payload)
    (rig.workspace / ".finzytrack" / "rules" / "bank.yaml").unlink()
    assert rig.ok("import.parse_file", payload) == first


def test_a_second_file_joins_the_import(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", CSV_RULE)
    first = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, CSV)}})
    second = rig.ok(
        "import.parse_file",
        {
            "request_id": uid(),
            "session_id": first["session_id"],
            "file": {"path": write(tmp_path, CSV, "bank_april.csv")},
        },
    )
    assert (second["session_id"], second["session_revision"]) == (first["session_id"], 2)
    listed = rig.get("import.drafts.list", **{"session_id": first["session_id"]})["data"]
    assert listed["total"] == 6


def test_a_flipped_rules_balance_column_is_checked_in_the_files_sign(rig: SessionRig, tmp_path: Path) -> None:
    """A card file that prints purchases plain (`sign: flip`): the check runs in the file's own sign (D2), and the
    closing in the ledger's sign is the other way round."""
    rig.rule(
        "card.yaml",
        "name: Card\ndate_format: '%d/%m/%Y'\ncolumns: {date: 1, payee: 2, amount: 3, balance: 4}\ncolumn_count: 4\n"
        "default_account: Assets:Bank:Checking\ndefault_currency: EUR\nsign: flip\nmatch: {file_name: 'card*.csv'}\n",
    )
    card = "04/03/2026,SHOP,10.00,110.00\n05/03/2026,CAFE,5.00,115.00\n"
    source = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, card, "card.csv")}})[
        "source"
    ]
    statement = source["statement"]
    assert (statement["closing"], statement["closing_ledger_sign"], statement["breaks"]) == ("115.00", "-115.00", [])
    assert source["buckets"]["lines"] == 2


# --- S1509 fix round 1 ----------------------------------------------------------------------------------------------


def test_v2_blank_runs_mid_body_keep_inv14_on_the_wire(rig: SessionRig, tmp_path: Path) -> None:
    """Verifier F1: two separate runs of blank rows are two entries; every row is counted once on the wire."""
    rig.rule("bank.yaml", CSV_RULE)
    csv = CSV.replace("05/03/2026", "\n\n\n05/03/2026").replace("06/03/2026", "\n06/03/2026")
    b = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, csv)}})["source"]["buckets"]
    assert b["not_transactions"] == [
        {"row": 1, "through": 2, "why": "header"},
        {"row": 4, "through": 6, "why": "blank"},
        {"row": 8, "through": None, "why": "blank"},
        {"row": 10, "through": None, "why": "blank"},
    ]
    covered = sum((e["through"] or e["row"]) - e["row"] + 1 for e in [*b["not_transactions"], *b["rejected"]])
    assert b["rows"] == b["lines"] + covered == 10


@pytest.mark.parametrize(
    ("more", "account"),
    [({"currency": "JPY"}, "Assets:Bank:Checking"), ({}, "Assets:Bank:Yen")],
)
def test_v7_the_currency_read_is_the_one_the_minor_unit_check_reads(
    rig: SessionRig, tmp_path: Path, more: dict[str, Any], account: str
) -> None:
    """Verifier F2: the given currency, or the account's one `open` currency, is the one the minor-unit check reads
    (`for_statement`; S1503): JPY has no decimals, so `12.50` is no amount of yen and is listed, never a draft."""
    rig.rule("bank.yaml", CSV_RULE.replace("default_currency: EUR\n", ""))
    data = rig.ok(
        "import.parse_file",
        {"request_id": uid(), "anchor_account": account, "file": {"path": write(tmp_path, CSV)}, **more},
    )
    assert data["source"]["currency"] == "JPY"
    assert data["source"]["buckets"]["lines"] == 2  # 2400.00 and 3.00 hold no yen fraction
    assert [(r["row"], r["through"], r["why"]) for r in data["source"]["buckets"]["rejected"]] == [
        (3, None, "amount_minor_unit")
    ]


def test_a_stop_while_the_rows_are_read_answers_busy(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verifier F5: the reader's own stop check (every `STOP_EVERY` rows) answers `MIRROR_UNAVAILABLE {busy}` and
    stages nothing, the workspace still open."""
    from app.importing import operations

    real = operations.outcomes
    monkeypatch.setattr(statement_files, "STOP_EVERY", 1)

    def stopping(file: BinaryIO, kind: FileKind, rule: TabularRule, _stopped: Callable[[], bool]) -> Any:
        return real(file, kind, rule, lambda: True)

    monkeypatch.setattr(operations, "outcomes", stopping)
    rig.rule("bank.yaml", CSV_RULE)
    assert code(parse(rig, write(tmp_path, CSV))) == ("MIRROR_UNAVAILABLE", {"reason": "busy"})
    assert rig.files() == {}


def test_a_stop_while_the_rules_are_tried_answers_busy(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RT-3: the choice checks the stop before each rule's header lines."""
    from app.importing import operations

    real = operations.Headers

    def stopping(file: BinaryIO, kind: FileKind, _stopped: Callable[[], bool]) -> Any:
        return real(file, kind, lambda: True)

    monkeypatch.setattr(operations, "Headers", stopping)
    rig.rule("bank.yaml", CSV_RULE.replace("match: {file_name: 'bank_*.csv'}", "match: {header: 'account 0042'}"))
    assert code(parse(rig, write(tmp_path, CSV))) == ("MIRROR_UNAVAILABLE", {"reason": "busy"})


@pytest.mark.error_code("RULE_INVALID")
def test_two_rule_files_with_one_name_that_fit_are_named_with_what_to_do(rig: SessionRig, tmp_path: Path) -> None:
    """Verifier F9: a sync program's conflict copy (two files, one name, both fitting) is never "no rule fits"."""
    rig.rule("bank.yaml", CSV_RULE)
    rig.rule("bank (conflicted copy).yaml", CSV_RULE)
    error = body(parse(rig, write(tmp_path, CSV)))["error"]
    assert (error["code"], error["details"]["rule"], error["details"]["key"]) == (
        "RULE_INVALID",
        "Test Bank CSV",
        "name",
    )
    assert "Remove one" in error["details"]["why"]
    out = error_of(agent_parse(rig, write(tmp_path, CSV)))
    assert (out["code"], out["details"]["key"]) == ("RULE_INVALID", {"untrusted": "name"})


def test_a_header_text_is_looked_for_in_the_rules_own_header_lines_only(rig: SessionRig, tmp_path: Path) -> None:
    """RT-3: the header lines are read once and shared, each rule seeing only its first `skip_lines_start`."""
    common = "default_account: Assets:Bank:Checking\ndefault_currency: EUR\ncolumn_count: 5\n"
    rig.rule(
        "one.yaml",
        RULE.format(name="One", more=common + "match: {header: Description}").replace(
            "skip_lines_start: 2", "skip_lines_start: 1"
        ),
    )
    assert code(parse(rig, write(tmp_path, CSV)))[0] == "RULE_NONE_FITS"  # the title row is its second line
    rig.rule("two.yaml", RULE.format(name="Two", more=common + "match: {header: Description}"))
    data = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, CSV)}})
    assert data["source"]["rule"] == "Two"


def test_a_header_text_past_the_first_1024_characters_of_a_line_is_not_read(rig: SessionRig, tmp_path: Path) -> None:
    common = "default_account: Assets:Bank:Checking\ndefault_currency: EUR\ncolumn_count: 5\n"
    rig.rule("one.yaml", RULE.format(name="One", more=common + "match: {header: needle}"))
    far = CSV.replace("Statement of account 0042", "x" * 1024 + "needle")
    assert code(parse(rig, write(tmp_path, far)))[0] == "RULE_NONE_FITS"
    near = CSV.replace("Statement of account 0042", "x" * 1018 + "needle")
    assert (
        rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, near)}})["source"]["rule"]
        == "One"
    )


def test_a_stated_opening_balance_row_reaches_the_statement_check(rig: SessionRig, tmp_path: Path) -> None:
    """A balance-only row before the first line is the stated opening (S0282), kept as the rows are taken (S1509
    `SourceRows.kept`), so the first line is checked against it rather than the opening worked out from it."""
    rig.rule("bank.yaml", CSV_RULE)
    csv = CSV.replace(f"{TITLE}\n", f"{TITLE}\n03/03/2026,OPENING BALANCE,,,1000.00\n")
    statement = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, csv)}})["source"][
        "statement"
    ]
    assert (statement["opening"], statement["not_checked"], statement["breaks"]) == ("1000.00", [], [])


# --- S1509 fix round 2 --------------------------------------------------------------------------------------------


def statement_of(n: int, footer: str) -> str:
    rows = [f"{(i % 28) + 1:02}/03/2026,SHOP {i},1.00,,{1000 - i}.00" for i in range(n)]
    return "Statement of account 0042\n" + TITLE + "\n" + "\n".join(rows) + "\n" + footer


@pytest.mark.parametrize("n", [10, 62, 63, 100])
@pytest.mark.parametrize(
    "footer",
    [
        pytest.param('"Closing balance 1,234', id="unclosed-quote"),
        pytest.param("Closing " + "z" * 140_000, id="line-past-the-limit"),
    ],
)
def test_a_footer_the_rule_reads_leniently_never_hides_its_header(
    rig: SessionRig, tmp_path: Path, n: int, footer: str
) -> None:
    """Verifier round 2, F-1: the header lines are the file's first 64 and never the row after them, which the shared
    read takes strictly: a footer the rule cuts and reads leniently (an unclosed quote, a line past the limit) right
    after them never makes the rule "not fit"."""
    common = "column_count: 5\ndefault_account: Assets:Bank:Checking\ndefault_currency: EUR\n"
    rig.rule("ours.yaml", RULE.format(name="Ours", more=common + "skip_lines_end: 1\nmatch: {header: 'account 0042'}"))
    data = rig.ok(
        "import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, statement_of(n, footer))}}
    )
    assert data["source"]["rule"] == "Ours"


def test_adjacent_rejected_rows_of_one_reason_at_two_columns_are_two_entries(rig: SessionRig, tmp_path: Path) -> None:
    """Verifier round 2, F-3: a rejected run is of one column, reason and message, never of the reason alone."""
    rig.rule("bank.yaml", CSV_RULE)
    csv = CSV.replace("05/03/2026,PAYROLL,,2400.00", "05/03/2026,PAYROLL,,2400.0x").replace(
        "04/03/2026,CORNER BAKERY,12.50", "04/03/2026,CORNER BAKERY,12.5x"
    )
    rejected = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, csv)}})["source"][
        "buckets"
    ]["rejected"]
    assert [(r["row"], r["through"], r["column"]) for r in rejected] == [(3, None, 3), (4, None, 4)]
    assert rejected[0]["why"] == rejected[1]["why"]


@pytest.mark.parametrize("who", ["window", "agent"])
def test_a_bucket_lists_at_most_1000_entries_and_counts_every_row(rig: SessionRig, tmp_path: Path, who: str) -> None:
    """The owner, 2026-12-26 (BL-1528): "Cap now, page later (Rec.)": rows that alternate kinds make no run, so each
    bucket lists its first 1,000 entries and counts the rest by reason; INV-14's count stays exact."""
    rig.rule("bank.yaml", CSV_RULE)
    data = "".join("x\n" if i % 2 == 0 else "1\n" for i in range(20_000)).encode()
    path = write(tmp_path, data)
    if who == "window":
        b = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": path}})["source"]["buckets"]
    else:
        b = data_of(agent_parse(rig, path))["source"]["buckets"]
    assert (len(b["not_transactions"]), len(b["rejected"])) == (1_000, 1_000)
    # rows 3-20000 alternate `x` (no amount) and `1` (one cell): 9,999 each; the header's two rows are one entry
    assert b["unlisted"] == {"not_transactions": 9_001, "rejected": 8_999}
    assert b["counts"] == {
        "not_transactions": {"blank": 1, "header": 2, "no_amount": 9_999},
        "rejected": {"row_width": 9_999},
    }
    counted = sum(b["counts"]["not_transactions"].values()) + sum(b["counts"]["rejected"].values())
    assert b["rows"] == b["lines"] + counted == 20_001
    listed = sum((e["through"] or e["row"]) - e["row"] + 1 for e in b["not_transactions"])
    assert listed + b["unlisted"]["not_transactions"] == sum(b["counts"]["not_transactions"].values())
    # the import keeps no more than it lists: capped about 608 KB, uncapped 6.1 MB (T-1)
    assert sum(len(v) for v in rig.files().values()) < 1_000_000


def test_a_sheets_header_line_is_written_with_the_rules_own_separator(rig: SessionRig, tmp_path: Path) -> None:
    """Verifier round 2, F-4: a sheet's header row is matched as the window shows it, its cells joined by the rule's
    separator, so a header text written with that separator fits and one with another does not."""
    rows: list[list[Any]] = [["Account", "0042"], TITLE.split(","), [date(2026, 3, 4), "X", 1.0, None, 9.0]]
    common = "column_count: 5\ndefault_account: Assets:Bank:Checking\ndefault_currency: EUR\n"
    rig.rule("semi.yaml", RULE.format(name="Semi", more=common + "separator: ';'\nmatch: {header: 'account;0042'}"))
    rig.rule("comma.yaml", RULE.format(name="Comma", more=common + "match: {header: 'account;0042'}"))
    data = rig.ok(
        "import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, xlsx(Sheet("S", rows)), "m.xlsx")}}
    )
    assert data["source"]["rule"] == "Semi"


# --- S1509 fix round 3 (verifier round 3, F-1; the owner, 2026-12-26: "Same cap (Rec.)") ------------------------


BALANCE_ONLY_RULE = (
    "name: Bal\ncolumns: {date: 1, amount: 2, payee: 3, balance: 4}\ncolumn_count: 4\n"
    "default_account: Assets:Bank:Checking\ndefault_currency: EUR\nmatch: {file_name: 'bal*.csv'}\n"
)


@pytest.mark.parametrize("who", ["window", "agent"])
def test_the_statement_lists_at_most_1000_breaks_and_counts_every_one(
    rig: SessionRig, tmp_path: Path, who: str
) -> None:
    """Balance-only rows whose balances never chain give a break each: the first 1,000 listed, all counted."""
    rig.rule("bal.yaml", BALANCE_ONLY_RULE)
    data = b"".join(b"2026-03-01,,P,%d\n" % (i % 2) for i in range(3_000))
    path = write(tmp_path, data, "bal.csv")
    if who == "window":
        statement = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": path}})["source"]["statement"]
    else:
        statement = data_of(agent_parse(rig, path))["source"]["statement"]
    assert len(statement["breaks"]) == 1_000
    assert statement["counts"]["breaks"] == {"differs": 2_999}
    assert statement["unlisted"]["breaks"] == 1_999
    assert sum(len(v) for v in rig.files().values()) < 2_000_000


def test_the_statement_lists_at_most_1000_rows_not_checked(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bal.yaml", BALANCE_ONLY_RULE)
    data = b"2026-03-01,1,P,1\n" + b"2026-03-01,1,P,\n" * 3_000
    statement = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, data, "bal.csv")}})[
        "source"
    ]["statement"]
    assert len(statement["not_checked"]) == 1_000
    assert statement["counts"]["not_checked"] == {"after_last_balance": 3_000, "opening": 1}
    assert statement["unlisted"]["not_checked"] == 2_001


# --- S1509 verifier round 4 -----------------------------------------------------------------------------------------


def test_a_break_at_an_unreadable_balance_cell_counts_under_its_reason(rig: SessionRig, tmp_path: Path) -> None:
    """V4-1: a break at an unreadable balance cell (`1e5`: scientific notation is no amount) counts under its own
    reason, never as `differs`; the break where the balance and the lines disagree counts as `differs`."""
    rig.rule("bal.yaml", BALANCE_ONLY_RULE)
    data = b"2026-03-01,1,P,1\n" + b"2026-03-02,1,P,1e5\n" * 1_200 + b"2026-03-03,1,P,5\n"
    statement = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, data, "bal.csv")}})[
        "source"
    ]["statement"]
    counts = statement["counts"]["breaks"]
    assert counts.get("differs") == 1
    assert sum(v for k, v in counts.items() if k != "differs") == 1_200
    assert len(statement["breaks"]) == 1_000
    assert statement["unlisted"]["breaks"] == 201


def test_an_agent_gets_at_most_1000_rows_not_checked(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bal.yaml", BALANCE_ONLY_RULE)
    data = b"2026-03-01,1,P,1\n" + b"2026-03-01,1,P,\n" * 3_000
    statement = data_of(agent_parse(rig, write(tmp_path, data, "bal.csv")))["source"]["statement"]
    assert len(statement["not_checked"]) == 1_000
    assert statement["counts"]["not_checked"] == {"after_last_balance": 3_000, "opening": 1}
    assert statement["unlisted"]["not_checked"] == 2_001
