"""`import.rules.list`, `import.rules.get` and `import.rules.try` (`app.importing.rule_operations`; A-import B.2, B.4,
B.7 I11; T7, T15, T16; CAP-IMP-RULES-TABULAR, CAP-IMP-SEED-RULES; S1537), over the HTTP edge and through MCP, with real
rule files and a synthetic mirror (INV-23: every name, amount and date is invented).

Spec, from the design: every rule file is listed, the ones that cannot be used with their reason, which quotes nothing
of the file; a rule whose account is closed or unknown is read and says so; a try answers the buckets, every rejected
row (its text to the window only) and every line, a page at a time; a page of a changed file or rule is refused, never
joined; a try ends at its next row when its client left or the same caller started a newer one. Where it ended is
counted in rows, never timed."""

from __future__ import annotations

import asyncio
import base64
import json
import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from app.content.rule_templates import RULE_TEMPLATES
from app.domain.errors import DomainError
from app.importing import statement_files
from app.importing.rules.model import RuleRead
from app.importing.rules.store import MAX_RULE_BYTES, read_bytes
from app.main import REGISTRY
from app.ops.dispatcher import Dispatcher
from app.platform.callers import WINDOW
from tests.api.support import body
from tests.importing.session_support import SessionRig, uid
from tests.importing.sheets import Sheet, xlsx
from tests.mcp.support import data_of, error_of
from tests.transactions.support import GEN1, GEN2, K

pytestmark = [
    pytest.mark.op("import.rules.list"),
    pytest.mark.op("import.rules.get"),
    pytest.mark.op("import.rules.try"),
    pytest.mark.cap("CAP-IMP-RULES-TABULAR"),
    pytest.mark.cap("CAP-IMP-SEED-RULES"),
]

ACCOUNTS = [
    ("Assets:Bank", "Assets", "2026-01-01", None),
    ("Assets:Old", "Assets", "2020-01-01", "2026-02-01"),
    ("Assets:Yen", "Assets", "2026-01-01", None),
]
RULE = """\
# our bank
name: {name}
skip_lines_start: 1
date_format: "%d/%m/%Y"
columns: {{date: 1, payee: 2, amount: 3}}
column_count: 3
{more}
"""
BANK = RULE.format(name="Bank", more="default_account: Assets:Bank\ndefault_currency: EUR")
CANARY = "CANARY-7"
TITLE = "Date,Payee,Amount\n"
CSV = TITLE + "04/03/2026,BAKERY,-12.50\n05/03/2026,PAY,2400.00\n" + f"06/03/2026,{CANARY},12.3.4\n07/03/2026,TEA,-3.00"


@pytest.fixture
def rig(tmp_path: Path) -> SessionRig:
    return SessionRig(tmp_path, [], ACCOUNTS, currencies={"Assets:Yen": ["JPY"]})


def write(tmp: Path, data: str | bytes = CSV, name: str = "march.csv") -> dict[str, str]:
    path = tmp / name
    path.write_bytes(data.encode() if isinstance(data, str) else data)
    return {"path": str(path)}


def rules(rig: SessionRig, **params: Any) -> list[dict[str, Any]]:
    return rig.get("import.rules.list", **params)["data"]["rules"]


def refused(rig: SessionRig, **payload: Any) -> tuple[str, Any]:
    e = body(rig.post("import.rules.try", payload))["error"]
    return e["code"], e["details"]


def rows(page: dict[str, Any]) -> list[int]:
    return [line["row"] for line in page["items"]]


# --- list and get -----------------------------------------------------------------------------------------------------


def test_the_rules_are_listed_the_unusable_ones_last_with_their_reason(rig: SessionRig) -> None:
    rig.rule("a-broken.yaml", f"name: [\n{CANARY}: {{")
    rig.rule("b-no-date.yaml", "name: No date\ncolumns: {amount: 2}\n")
    rig.rule("c.yaml", RULE.format(name="Typo", more="seperator: ';'"))
    rig.rule("d.yaml", BANK)
    listed = rules(rig)
    assert [(r["file"], r["name"], r["problem"] and r["problem"]["key"]) for r in listed] == [
        ("c.yaml", "Typo", None),
        ("d.yaml", "Bank", None),
        ("a-broken.yaml", None, None),
        ("b-no-date.yaml", "No date", "columns.date"),
    ]
    assert listed[2]["problem"]["message"].startswith("This rule file is not valid YAML")
    assert CANARY not in str(listed)
    assert [w["key"] for w in listed[0]["warnings"]] == ["seperator"]
    assert listed[0]["account"] is None
    assert (listed[1]["currency"], listed[1]["column_count"]) == ("EUR", 3)
    assert listed[1]["account"] == {"name": "Assets:Bank", "state": "open", "closed_on": None}


def test_a_workspace_without_rules_lists_none(rig: SessionRig) -> None:
    assert rules(rig) == []


def test_a_rule_of_a_closed_or_unknown_account_is_read_and_says_so(rig: SessionRig, tmp_path: Path) -> None:
    """T16. Must not pass: such a rule unreadable, or a try of it refused."""
    rig.rule("old.yaml", RULE.format(name="Old", more="default_account: Assets:Old\ndefault_currency: EUR"))
    rig.rule("gone.yaml", RULE.format(name="Gone", more="default_account: Assets:Gone\ndefault_currency: EUR"))
    states = {r["name"]: (r["problem"], r["account"]["state"], r["account"]["closed_on"]) for r in rules(rig)}
    assert states == {"Old": (None, "closed", "2026-02-01"), "Gone": (None, "unknown", None)}
    for name in states:
        tried = rig.ok("import.rules.try", {"file": write(tmp_path), "rule": name})
        assert tried["rule"]["account"]["state"] == states[name][1]
        assert tried["buckets"]["lines"] == 3


def test_a_rule_is_read_with_its_text_as_written(rig: SessionRig) -> None:
    rig.rule("bank.yaml", BANK)
    got = rig.get("import.rules.get", name="Bank")["data"]
    assert (got["text"], got["rule"]["file"]) == (BANK, "bank.yaml")
    agent = data_of(rig.agent().call("import_rules_get", {"workspace": K, "name": "Bank"}))
    assert agent["text"] == {"untrusted": BANK}
    (rig.workspace / ".finzytrack/rules/bank.yaml").write_bytes(BANK.encode("utf-16"))
    assert rig.get("import.rules.get", name="Bank")["data"]["text"] == BANK
    missing = body(rig.request("import.rules.get", name="Other"))["error"]
    assert (missing["code"], missing["details"]) == ("RULE_UNKNOWN", {"rule": "Other"})


def test_two_files_with_one_name_are_both_listed_and_neither_is_used(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", BANK)
    rig.rule("bank (copy).yaml", BANK)
    assert [(r["name"], r["problem"]["key"]) for r in rules(rig)] == [("Bank", "name")] * 2
    assert body(rig.request("import.rules.get", name="Bank"))["error"]["code"] == "RULE_INVALID"
    assert refused(rig, file=write(tmp_path), rule="Bank")[0] == "RULE_INVALID"


def test_email_rules_are_not_said_to_be_none(rig: SessionRig) -> None:
    """`kind` comes with EM2: until then it is refused, never answered with an empty list."""
    assert body(rig.request("import.rules.list", kind="email"))["error"]["code"] == "VALIDATION_FAILED"


def test_a_name_no_answer_can_hold_is_listed_without_it(rig: SessionRig) -> None:
    rig.rule("half.yaml", 'name: "\\ud800"\ncolumns: {date: 1, amount: 2}\n')
    (one,) = rules(rig)
    assert (one["name"], one["problem"]["key"]) == (None, "name")


def test_the_shipped_examples_are_listed_apart_and_can_be_read(rig: SessionRig) -> None:
    rig.rule("bank.yaml", BANK)
    listed = rules(rig, template=True)
    assert len(listed) == 8
    assert all(r["problem"] is None and not r["warnings"] and r["column_count"] is None for r in listed)
    got = rig.get("import.rules.get", name="BofA Checking", template=True)["data"]
    assert got["text"] == dict(RULE_TEMPLATES)["csv-bofa-checking.yaml"]
    assert body(rig.request("import.rules.get", name="BofA Checking"))["error"]["code"] == "RULE_UNKNOWN"


def test_every_shipped_example_is_a_valid_rule_with_no_long_number() -> None:
    """Nothing that could be an account number (INV-23)."""
    for file, text in RULE_TEMPLATES:
        assert isinstance(read_bytes(text.encode(), file).read, RuleRead), file
        assert not any(len(word) > 2 for word in "".join(c if c.isdigit() else " " for c in text).split()), file


# --- try --------------------------------------------------------------------------------------------------------------


def test_a_try_answers_every_row_in_a_bucket_and_the_lines(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", BANK)
    tried = rig.ok("import.rules.try", {"file": write(tmp_path), "rule": "Bank"})
    assert (tried["file"], tried["kind"], tried["rule"]["name"], tried["currency"]) == (
        "march.csv",
        "csv",
        "Bank",
        "EUR",
    )
    assert str(tmp_path) not in str(tried)
    b = tried["buckets"]
    assert (b["rows"], b["lines"], b["counts"]) == (
        5,
        3,
        {"not_transactions": {"header": 1}, "rejected": {"amount_separators": 1}},
    )
    assert b["rejected"] == [
        {**b["rejected"][0], "row": 4, "through": None, "column": 3, "raw_line": f"06/03/2026,{CANARY},12.3.4"}
    ]
    assert tried["lines"]["total"] == 3
    assert tried["lines"]["items"][0] == {
        "row": 2,
        "date": "2026-03-04",
        "payee": "BAKERY",
        "narration": "",
        "memo": None,
        "anchor": {"account": "Assets:Bank", "amount": "-12.50", "currency": "EUR"},
    }
    assert rig.files() == {}  # no import


def test_a_try_reads_a_file_as_an_import_does(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", BANK)
    file = write(tmp_path, xlsx(Sheet("S", [["Date", "Payee", "Amount"], ["04/03/2026", "TEA", "-3.00"]])), "m.xlsx")
    tried = rig.ok("import.rules.try", {"file": file, "rule": "Bank"})
    parsed = rig.ok("import.parse_file", {"request_id": uid(), "file": file, "rule": "Bank"})
    assert tried["kind"] == "xlsx"
    assert tried["buckets"] == parsed["source"]["buckets"]  # nothing rejected: no `raw_line` on either
    assert [x["anchor"] for x in tried["lines"]["items"]] == [x["anchor"] for x in parsed["drafts_page"]["items"]]


def test_an_import_never_keeps_or_answers_a_rows_text(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", BANK)
    parsed = rig.ok("import.parse_file", {"request_id": uid(), "file": write(tmp_path), "rule": "Bank"})
    assert parsed["source"]["buckets"]["counts"]["rejected"] == {"amount_separators": 1}
    assert CANARY not in str(parsed)
    assert not any(CANARY.encode() in data for data in rig.files().values())


def test_an_ai_app_gets_no_rows_text(rig: SessionRig, tmp_path: Path) -> None:
    """T15. Must not pass: the unread row's text in any field of the answer or of a refusal, or an empty `raw_line`."""
    rig.rule("bank.yaml", BANK)
    agent = rig.agent()
    out = agent.call("import_rules_try", {"workspace": K, "file": write(tmp_path), "rule": "Bank"})
    (row,) = data_of(out)["buckets"]["rejected"]
    assert (row["row"], "raw_line" in row) == (4, False)
    assert CANARY not in json.dumps(out)
    unconfirmed = BANK.replace("column_count: 3\n", "")
    file = write(tmp_path, CSV.replace("Payee", CANARY))
    out = agent.call("import_rules_try", {"workspace": K, "file": file, "rule_text": unconfirmed})
    assert error_of(out)["details"] == {"rule": {"untrusted": "Bank"}, "proposal": 3, "title_row": 1}
    assert CANARY not in json.dumps(out)
    assert CANARY in str(refused(rig, file=file, rule_text=unconfirmed))  # the window sees the titles


def test_a_run_of_rejected_rows_shows_its_first_rows_text_cut_short(rig: SessionRig, tmp_path: Path) -> None:
    bad = f"06/03/2026,{'x' * 2000},1.2.3\n07/03/2026,second,1.2.3\n"
    b = rig.ok("import.rules.try", {"file": write(tmp_path, TITLE + bad), "rule_text": BANK})["buckets"]
    (run,) = b["rejected"]
    assert (run["row"], run["through"]) == (2, 3)
    assert run["raw_line"].startswith("06/03/2026,xxx")
    assert run["raw_line"].endswith(" [cut short]")
    assert len(run["raw_line"]) == 1024 + len(" [cut short]")


def test_a_rule_not_saved_is_tried_and_a_broken_one_names_its_fault(rig: SessionRig, tmp_path: Path) -> None:
    file = write(tmp_path)
    assert rig.ok("import.rules.try", {"file": file, "rule_text": BANK})["rule"]["name"] == "Bank"
    assert refused(rig, file=file, rule_text=BANK.replace("date: 1, ", ""))[1]["key"] == "columns.date"
    code, details = refused(rig, file=file, rule_text="a: [\n")
    assert (code, details["rule"], details["key"]) == ("RULE_INVALID", None, "rule_text")
    nameless = refused(rig, file=file, rule_text="columns: {}")
    assert (nameless[1]["rule"], nameless[1]["key"]) == (None, "name")


def test_exactly_one_rule_is_given_and_a_text_has_a_bound(rig: SessionRig, tmp_path: Path) -> None:
    file = write(tmp_path)
    assert refused(rig, file=file)[0] == "VALIDATION_FAILED"
    assert refused(rig, file=file, rule="Bank", rule_text=BANK)[0] == "VALIDATION_FAILED"
    assert refused(rig, file=file, rule_text="#" * (MAX_RULE_BYTES + 1))[0] == "VALIDATION_FAILED"
    code, details = refused(rig, file=file, rule_text=BANK + "#" + "é" * (MAX_RULE_BYTES // 2))  # over it in bytes
    assert (code, details["key"]) == ("RULE_INVALID", "rule_text")


def test_a_rule_given_as_a_text_is_in_no_file(rig: SessionRig, tmp_path: Path) -> None:
    assert rig.ok("import.rules.try", {"file": write(tmp_path), "rule_text": BANK})["rule"]["file"] is None


HUGE = "0x" + "f" * 5000  # more digits than Python writes


@pytest.mark.parametrize(
    ("rule", "key"),
    [
        (f"columns: {{date: 1, amount: 2}}\ncolumn_count: {HUGE}", "column_count"),
        (f"columns: {{date: 1, amount: 2}}\nskip_lines_start: {HUGE}", "skip_lines_start"),
        (f"columns: {{date: 1, amount: 2}}\nsheet_index: {HUGE}", "sheet_index"),
        (f"columns: {{date: 1, amount: {HUGE}}}", "columns.amount"),
        (f"columns:\n  date: 1\n  amount: 2\n  ? {HUGE}\n  : 3", None),  # a key that is not read: a warning
        ("columns: {date: 1, amount: 2}\ncolumn_count: 1000001", "column_count"),
        ("columns: {date: 1, amount: 2}\ncolumn_count: 1000000", None),
    ],
    ids=["cells", "header", "sheet", "column", "unread-key", "one-over", "the-most"],
)
def test_a_huge_number_spoils_its_own_rule_only(rig: SessionRig, tmp_path: Path, rule: str, key: str | None) -> None:
    """V-4. Must not pass: every rule hidden, or an import refused, for one file's number."""
    rig.rule("bank.yaml", BANK)
    rig.rule("huge.yaml", f"name: Huge\n{rule}\n")
    listed = {r["name"]: r["problem"] for r in rules(rig)}
    assert listed["Bank"] is None
    assert (listed["Huge"] and listed["Huge"]["key"]) == key
    rig.ok("import.parse_file", {"request_id": uid(), "file": write(tmp_path), "rule": "Bank"})
    if key is not None:
        assert refused(rig, file=write(tmp_path), rule_text=f"name: Huge\n{rule}\n")[1]["key"] == key


def test_an_ofx_file_has_no_rule_to_try(rig: SessionRig, tmp_path: Path) -> None:
    assert refused(rig, file=write(tmp_path, "x", "m.ofx"), rule_text=BANK) == (
        "FILE_UNREADABLE",
        {"why": "extension", "reason": None},
    )


def test_the_currency_is_the_rules_else_its_accounts_only_one_else_not_stated(rig: SessionRig, tmp_path: Path) -> None:
    file = write(tmp_path)
    yen = rig.ok(
        "import.rules.try", {"file": file, "rule_text": RULE.format(name="Y", more="default_account: Assets:Yen")}
    )
    assert (yen["currency"], yen["buckets"]["lines"]) == ("JPY", 2)  # yen has no decimals: 12.50 is listed
    none = rig.ok("import.rules.try", {"file": file, "rule_text": RULE.format(name="N", more="")})
    assert (none["currency"], none["buckets"]["lines"]) == (None, 3)
    assert none["lines"]["items"][0]["anchor"] == {"account": None, "amount": "-12.50", "currency": None}


def test_every_answer_an_ai_app_gets_is_as_its_tool_declares(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", BANK)
    rig.rule("old.yaml", RULE.format(name="Old", more="default_account: Assets:Old\nwhat: 1"))
    rig.rule("broken.yaml", "[")
    agent = rig.agent()
    schemas = {t["name"]: t["outputSchema"] for t in agent.result("tools/list")["tools"]}
    for tool, arguments in (
        ("import_rules_list", {}),
        ("import_rules_get", {"name": "Old"}),
        ("import_rules_try", {"file": write(tmp_path), "rule": "Bank"}),
    ):
        jsonschema.validate(data_of(agent.call(tool, {"workspace": K, **arguments})), schemas[tool])
    assert "raw_line" not in json.dumps(schemas["import_rules_try"])


# --- pages ------------------------------------------------------------------------------------------------------------


def many(n: int) -> str:
    return TITLE + "".join(f"04/03/2026,P{i},-1.00\n" for i in range(n))


def test_the_pages_are_every_line_once_with_the_same_buckets(rig: SessionRig, tmp_path: Path) -> None:
    rig.rule("bank.yaml", BANK)
    asked = {"file": write(tmp_path, many(7)), "rule": "Bank", "limit": 3}
    seen: list[int] = []
    cursor, pages = None, 0
    while True:
        tried = rig.ok("import.rules.try", {**asked, "cursor": cursor})
        assert (tried["buckets"]["lines"], tried["lines"]["total"]) == (7, 7)
        seen += rows(tried["lines"])
        pages += 1
        cursor = tried["lines"]["next_cursor"]
        if cursor is None:
            break
    assert (seen, pages) == (list(range(2, 9)), 3)


@pytest.mark.error_code("RULE_TRY_CHANGED")
@pytest.mark.parametrize("change", ["the file", "the rule", "the currency"])
def test_a_page_of_a_changed_file_or_rule_is_refused(rig: SessionRig, tmp_path: Path, change: str) -> None:
    """Must not pass: the second page read from another file, rule or currency than the first. The file keeps its
    size."""
    rig.rule("bank.yaml", RULE.format(name="Bank", more="default_account: Assets:Yen"))
    whole = many(5).replace("-1.00", "-1")
    asked = {"file": write(tmp_path, whole), "rule": "Bank", "limit": 2}
    cursor = rig.ok("import.rules.try", asked)["lines"]["next_cursor"]
    if change == "the file":
        write(tmp_path, whole.replace("P4", "Q4"))
    elif change == "the rule":
        rig.rule("bank.yaml", RULE.format(name="Bank", more="default_account: Assets:Yen\nsign: flip"))
    else:
        for name in (GEN1, GEN2):  # the ledger: the account is open in euros now
            with closing(sqlite3.connect(rig.folder / name)) as con:
                con.execute("UPDATE m_accounts SET currencies_json = '[\"EUR\"]' WHERE name = 'Assets:Yen'")
                con.commit()
    assert refused(rig, **asked, cursor=cursor) == ("RULE_TRY_CHANGED", None)
    assert rig.ok("import.rules.try", asked)["buckets"]["lines"] == 5  # from the first page again


def test_a_text_that_is_no_cursor_of_a_try_is_refused(rig: SessionRig, tmp_path: Path) -> None:
    asked = {"file": write(tmp_path), "rule_text": BANK}
    no_place = base64.urlsafe_b64encode(json.dumps([1, "import.rules.try", "a", "b", True]).encode()).decode()
    for bad in ("x", "é", "W10", no_place.rstrip("=")):
        assert refused(rig, **asked, cursor=bad)[0] == "CURSOR_MISMATCH", bad


# --- a try that ends early --------------------------------------------------------------------------------------------


class Rows:
    """Counts the rows each try of a file of this many lines takes from its source, and acts at one of them."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, at: int, act: Callable[[], None]) -> None:
        self.taken = [0]
        real = statement_files._open  # pyright: ignore[reportPrivateUsage]
        outer = [True]

        def opened(*args: Any) -> Any:
            open_rows = real(*args)
            if not outer[0]:
                return open_rows  # the newer try's own rows

            def counted(start: int, end: int) -> Iterator[Any]:
                for row in open_rows(start, end):
                    self.taken[0] += 1
                    if self.taken[0] == at:
                        outer[0] = False
                        act()
                        outer[0] = True
                    yield row

            return counted

        monkeypatch.setattr(statement_files, "_open", opened)


LINES = 50
# the first pass over the file, and the second
PLACES = (10, LINES + 20)


def call(rig: SessionRig, payload: dict[str, Any], left: Callable[[], bool] = lambda: False) -> Any:
    async def offload(run: Callable[[], Any]) -> Any:
        return run()

    dispatcher = Dispatcher(REGISTRY, rig.container, offload, strict=True)
    return asyncio.run(dispatcher.call("import.rules.try", K, payload, WINDOW, left=left))


@pytest.mark.error_code("RULE_TRY_REPLACED")
@pytest.mark.parametrize("at", PLACES)
def test_a_newer_try_of_the_same_caller_ends_the_older_at_its_next_row(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, at: int
) -> None:
    """T7. Must not pass: the older one read to its end, or answered as if the file were at fault."""
    big, small = write(tmp_path, many(LINES)), write(tmp_path, CSV, "small.csv")
    newer: list[Any] = []
    counted = Rows(
        monkeypatch, at, lambda: newer.append(rig.ok("import.rules.try", {"file": small, "rule_text": BANK}))
    )
    assert refused(rig, file=big, rule_text=BANK) == ("RULE_TRY_REPLACED", None)
    assert counted.taken == [at]
    assert newer[0]["buckets"]["lines"] == 3


def test_an_older_try_whose_thread_starts_last_is_the_one_refused(rig: SessionRig, tmp_path: Path) -> None:
    """Must not pass: the order of the threads taken for the order of the calls."""
    newer_ended = threading.Event()
    threads = iter((newer_ended.wait, lambda: None))

    async def offload(run: Callable[[], Any]) -> Any:
        first = next(threads, lambda: None)

        def late() -> Any:
            first()
            return run()

        return await asyncio.to_thread(late)

    dispatcher = Dispatcher(REGISTRY, rig.container, offload, strict=True)

    async def both() -> tuple[Any, Any]:
        asked = [{"file": write(tmp_path, CSV, name), "rule_text": BANK} for name in ("older.csv", "newer.csv")]
        older = asyncio.ensure_future(dispatcher.call("import.rules.try", K, asked[0], WINDOW))
        await asyncio.sleep(0)  # taken in; its thread waits
        try:
            newer = await dispatcher.call("import.rules.try", K, asked[1], WINDOW)
        finally:
            newer_ended.set()
        return (await asyncio.gather(older, return_exceptions=True))[0], newer

    older, newer = asyncio.run(both())
    assert isinstance(older, DomainError)
    assert older.code == "RULE_TRY_REPLACED"
    assert newer.envelope.data.file == "newer.csv"


def test_an_ai_apps_two_tries_both_answer(rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """V-2, V-3. Must not pass: one of an app's calls ended for another, which may be another chat's."""
    big, small = write(tmp_path, many(LINES)), write(tmp_path, CSV, "small.csv")
    second: list[Any] = []

    def ask(file: dict[str, str]) -> Any:
        return data_of(rig.agent().call("import_rules_try", {"workspace": K, "file": file, "rule_text": BANK}))

    Rows(monkeypatch, 10, lambda: second.append(ask(small)))
    assert ask(big)["buckets"]["lines"] == LINES
    assert second[0]["buckets"]["lines"] == 3


def test_a_newer_try_that_is_refused_still_ends_the_older(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What the editor shows has changed, whether or not it can be read."""
    newer: list[Any] = []
    gone = {"path": str(tmp_path / "gone.csv")}
    Rows(monkeypatch, 10, lambda: newer.append(refused(rig, file=gone, rule_text=BANK)[0]))
    assert refused(rig, file=write(tmp_path, many(LINES)), rule_text=BANK)[0] == "RULE_TRY_REPLACED"
    assert newer == ["FILE_UNREADABLE"]


def test_an_ai_apps_try_ends_none_of_the_windows(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    big, small = write(tmp_path, many(LINES)), write(tmp_path, CSV, "small.csv")
    other: list[Any] = []

    def act() -> None:
        other.append(data_of(rig.agent().call("import_rules_try", {"workspace": K, "file": small, "rule_text": BANK})))

    Rows(monkeypatch, 10, act)
    assert rig.ok("import.rules.try", {"file": big, "rule_text": BANK})["buckets"]["lines"] == LINES
    assert other[0]["buckets"]["lines"] == 3


@pytest.mark.parametrize("at", PLACES)
def test_a_try_whose_client_left_ends_at_its_next_row(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, at: int
) -> None:
    gone: list[bool] = []
    counted = Rows(monkeypatch, at, lambda: gone.append(True))
    with pytest.raises(DomainError) as e:
        call(rig, {"file": write(tmp_path, many(LINES)), "rule_text": BANK}, left=lambda: bool(gone))
    assert e.value.code == "MIRROR_UNAVAILABLE"  # nobody reads it
    assert counted.taken == [at]


def test_a_try_of_a_workspace_that_closed_ends_at_its_next_row(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    counted = Rows(monkeypatch, 10, lambda: rig.container.containers.pop(K) and None)
    assert refused(rig, file=write(tmp_path, many(LINES)), rule_text=BANK)[0] in (
        "MIRROR_UNAVAILABLE",
        "WORKSPACE_NOT_OPEN",
    )
    assert counted.taken == [10]


def test_a_rule_still_without_its_column_count_ends_early_too(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The proposal reads the whole file once."""
    gone: list[bool] = []
    counted = Rows(monkeypatch, 10, lambda: gone.append(True))
    text = BANK.replace("column_count: 3\n", "")
    with pytest.raises(DomainError):
        call(rig, {"file": write(tmp_path, many(LINES)), "rule_text": text}, left=lambda: bool(gone))
    assert counted.taken == [10]
