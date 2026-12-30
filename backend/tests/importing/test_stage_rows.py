"""`import.stage_rows` (`app.importing.operations`, `app.importing.staging`; A-import IC7, B.2; T6, T13, JA-9, L4-09;
S1518, I6 part P5), over the HTTP edge and through MCP, with a real session store and a synthetic mirror (INV-23).

Spec (S1515's brief, P5; S1518's): rows an AI app read from a statement become one source of an import of its own, in
batches (`source_id`, with the import's `expected_revision`), each all or nothing. The caller states the account, the
currency, the date order and the sign. A row that cannot be read is listed with its reason. `statement` comes with the
last batch: its opening and closing each say what the statement calls them, money you owe or money you have, and are
checked over every row of the source; then the source takes no more rows.

Must not pass: opposite rows accepted; a refusal because the first batch alone fits the opposite sign; a wrong declared
sign told as checked; a balance without its word; the account's type deciding a side; a date filled in; `1,234` read as
a number; a rounded amount; a staged reference giving `identical`; a batch after `statement`; a batch sent again under a
new id with the old revision; a refused batch leaving rows; rows in the window's import; `read_by` from the input.
"""

from __future__ import annotations

import json
import random
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.importing import operations
from app.importing.staging import StageRows
from app.platform import sessions
from app.platform.callers import Caller
from app.platform.sessions import Answered
from tests.api.support import body, client, create_app
from tests.importing.ofx_files import trn
from tests.importing.session_support import AGENT, WINDOW, SessionRig, echo, uid
from tests.importing.test_parse_file import ACCOUNTS, LEDGER, LINES, META, ofx, write
from tests.mcp.support import data_of, error_of
from tests.platform.steps import Step
from tests.transactions.support import K, P, T

pytestmark = [
    pytest.mark.op("import.stage_rows"),
    pytest.mark.cap("CAP-IMP-AI-PARSE"),
    pytest.mark.cap("CAP-IMP-BUCKETS"),
]

STAGE = "import.stage_rows"
BANK = "Assets:Bank:Checking"
CARD = "Liabilities:Card"


@pytest.fixture
def rig(tmp_path: Path) -> SessionRig:
    return SessionRig(tmp_path, LEDGER, ACCOUNTS, META)


def row(day: str, amount: str, payee: str = "SHOP", **more: Any) -> dict[str, Any]:
    return {"date": day, "amount": amount, "payee": payee, **more}


def balance(amount: str, says: str | None = None) -> dict[str, Any]:
    return {"amount": amount} if says is None else {"amount": amount, "statement_says": says}


def owe(amount: str) -> dict[str, Any]:
    return balance(amount, "you_owe")


def have(amount: str) -> dict[str, Any]:
    return balance(amount, "you_have")


class Rows:
    """One statement sent in batches, its import's revision followed."""

    def __init__(self, rig: SessionRig, account: str = CARD, sign: str = "flip", **facts: Any) -> None:
        self.rig = rig
        self.facts = {
            "anchor_account": account,
            "currency": "EUR",
            "date_order": "year_month_day",
            "sign": sign,
            **facts,
        }
        self.at: dict[str, Any] = {}

    def payload(self, rows: list[Any], **more: Any) -> dict[str, Any]:
        return {"request_id": uid(), **self.facts, **self.at, "rows": rows, **more}

    def ok(self, rows: list[Any], **more: Any) -> Any:
        data = self.rig.ok(STAGE, self.payload(rows, **more))
        self.at = {
            "session_id": data["session_id"],
            "source_id": data["source"]["source_id"],
            "expected_revision": data["session_revision"],
        }
        return data

    def refused(self, rows: list[Any], **more: Any) -> tuple[str, Any]:
        """The refusal's code and details; no byte of any import changed."""
        before = self.rig.files()
        r = self.rig.post(STAGE, self.payload(rows, **more))
        assert r.status_code >= 400, r.text
        assert self.rig.files() == before
        err = body(r)["error"]
        return err["code"], err["details"]

    def lines(self) -> list[dict[str, Any]]:
        return self.rig.get("import.drafts.list", session_id=self.at["session_id"], limit=200)["data"]["items"]


# --- the lines --------------------------------------------------------------------------------------------------------


def test_rows_become_the_lines_of_a_new_import(rig: SessionRig) -> None:
    rid = uid()
    sent = Rows(rig)
    data = sent.ok(
        [
            row("2026-03-04", "42.50", "SHOES", narration="boots", memo="m", reference="R-1"),
            row("2026-03-05", "-10.00", "REFUND"),
        ],
        request_id=rid,
    )
    assert data["session_id"] != rid
    assert data["session_revision"] == 1
    source = data["source"]
    assert {k: source[k] for k in ("name", "kind", "rule", "anchor_account", "anchor_from", "currency")} == {
        "name": None,
        "kind": "rows",
        "rule": None,
        "anchor_account": CARD,
        "anchor_from": "given",
        "currency": "EUR",
    }
    assert source["dates"] == {"first": "2026-03-04", "last": "2026-03-05"}
    assert (source["buckets"]["rows"], source["buckets"]["lines"]) == (2, 2)
    first, second = data["drafts_page"]["items"]
    assert first["anchor"] == {"account": CARD, "amount": "-42.50", "currency": "EUR"}
    assert first["other"] == [{"account": None, "amount": "42.50", "currency": "EUR"}]
    assert [first[k] for k in ("row", "date", "payee", "narration", "memo", "reference")] == [
        1,
        "2026-03-04",
        "SHOES",
        "boots",
        "m",
        "R-1",
    ]
    assert (second["row"], second["anchor"]["amount"], second["reference"]) == (2, "10.00", None)
    assert sent.lines() == data["drafts_page"]["items"]


@pytest.mark.parametrize(("sign", "amount"), [("as_ledger", "42.50"), ("flip", "-42.50")])
def test_the_sign_is_the_one_stated_whatever_the_account(rig: SessionRig, sign: str, amount: str) -> None:
    for account in (BANK, CARD):
        data = Rows(rig, account, sign).ok([row("2026-03-04", "42.50")])
        assert data["drafts_page"]["items"][0]["anchor"]["amount"] == amount
        rig.ok("import.sessions.discard", {"request_id": uid(), "session_id": data["session_id"]})


@pytest.mark.parametrize("missing", ["anchor_account", "currency", "date_order", "sign", "rows"])
def test_what_is_not_stated_is_asked_never_worked_out(rig: SessionRig, missing: str) -> None:
    sent = Rows(rig)
    payload = {k: v for k, v in sent.payload([row("2026-03-04", "1.00")]).items() if k != missing}
    before = rig.files()
    r = rig.post(STAGE, payload)
    assert body(r)["error"]["code"] == "VALIDATION_FAILED"
    assert rig.files() == before


# --- the rows that cannot be read -------------------------------------------------------------------------------------

BAD: list[tuple[dict[str, Any], str]] = [
    ({"amount": "1.00"}, "date_empty"),
    ({"date": None, "amount": "1.00"}, "date_empty"),
    (row(" ", "1.00"), "date_empty"),
    (row("26-03-04", "1.00"), "date_not_in_format"),
    (row("04-03-2026", "1.00"), "date_not_in_format"),  # another order than the one stated
    (row("2026-03/04", "1.00"), "date_not_in_format"),
    (row("4 March 2026", "1.00"), "date_not_in_format"),
    (row("2026-02-30", "1.00"), "date_no_such_day"),
    *((row(text, "1.00"), "date_not_in_format") for text in (" 2026-03-04", "2026-03-04 ", "2026-03-04\n")),
    *((row(text, "1.00"), "date_not_in_format") for text in ("\x1c2026-03-04", "\u00a02026-03-04")),
    ({"date": "2026-03-04"}, "amount_empty"),
    (row("2026-03-04", ""), "amount_empty"),
    (row("2026-03-04", "1,234"), "amount_not_a_number"),
    (row("2026-03-04", "1,234.50"), "amount_not_a_number"),
    (row("2026-03-04", "500 Dr"), "amount_not_a_number"),
    (row("2026-03-04", "(12.00)"), "amount_not_a_number"),
    (row("2026-03-04", "+5.00"), "amount_not_a_number"),
    (row("2026-03-04", "5."), "amount_not_a_number"),
    (row("2026-03-04", ".5"), "amount_not_a_number"),
    (row("2026-03-04", "--5"), "amount_not_a_number"),
    (row("2026-03-04", "5-"), "amount_not_a_number"),
    (row("2026-03-04", "-(5.00)"), "amount_not_a_number"),
    (row("2026-03-04", "\u22125.00"), "amount_not_a_number"),
    (row("2026-03-04", "EUR 5.00"), "amount_not_a_number"),
    (row("2026-03-04", " 5.00"), "amount_not_a_number"),
    (row("2026-03-04", "1 234"), "amount_not_a_number"),
    (row("2026-03-04", "007"), "amount_not_a_number"),
    (row("2026-03-04", "1e3"), "amount_not_a_number"),
    (row("2026-03-04", "5.00\n"), "amount_not_a_number"),
    (row("2026-03-04", "\u0661\u0662"), "amount_not_a_number"),
    (row("2026-03-04", "NaN"), "amount_not_a_number"),
    (row("2026-03-04", "1.234"), "amount_minor_unit"),
    (row("2026-03-04", "9" * 65), "amount_too_long"),
    (row("2026-03-04", "1.00", "x" * 1025), "field_long"),
    (row("2026-03-04", "1.00", narration="x" * 1025), "field_long"),
    (row("2026-03-04", "1.00", memo="x" * 1025), "field_long"),
    (row("2026-03-04", "1.00", reference="x" * 1025), "field_long"),
]


@pytest.mark.parametrize(("bad", "why"), BAD)
def test_a_row_that_cannot_be_read_is_listed_with_its_reason_and_never_repaired(
    rig: SessionRig, bad: dict[str, Any], why: str
) -> None:
    data = Rows(rig).ok([row("2026-03-04", "1.00", "BEFORE"), bad, row("2026-03-06", "2.00", "AFTER")])
    buckets = data["source"]["buckets"]
    (entry,) = buckets["rejected"]
    assert (entry["row"], entry["through"], entry["column"], entry["why"]) == (2, None, None, why)
    assert (buckets["rows"], buckets["lines"], buckets["counts"]["rejected"]) == (3, 2, {why: 1})
    assert [(x["row"], x["payee"]) for x in data["drafts_page"]["items"]] == [(1, "BEFORE"), (3, "AFTER")]


def test_the_reason_quotes_nothing_and_names_the_text_that_is_too_long(rig: SessionRig) -> None:
    data = Rows(rig).ok([row("2026-03-04", "SECRET9"), row("2026-03-04", "1.00", memo="S" * 1025)])
    first, second = data["source"]["buckets"]["rejected"]
    assert "SECRET9" not in first["message"]
    assert second["message"] == "The memo is longer than 1,024 characters."
    assert data["drafts_page"]["items"] == []  # an import whose rows are all listed is still there to look at


def test_a_date_that_cannot_be_read_is_told_in_the_words_of_what_was_stated(rig: SessionRig) -> None:
    """Never "the rule's date format": no rule reads these rows."""
    data = Rows(rig).ok([row("04/03/2026", "1.00"), row(" 2026-03-04", "1.00")])
    (entry,) = data["source"]["buckets"]["rejected"]
    assert entry["message"] == (
        "The date is not written in the order you gave, with a four-digit year, one of - / . between its parts and "
        "nothing around it."
    )


@pytest.mark.parametrize("day", ["0001-01-01", "0001-01-20", "9999-12-31", "9999-12-20"])
def test_a_line_at_the_first_or_last_date_there_is_is_read_and_matched(tmp_path: Path, day: str) -> None:
    rig = SessionRig(tmp_path, LEDGER, [(BANK, "Assets", "0001-01-01", None)], META)
    sent = Rows(rig, BANK, "as_ledger")
    (line,) = sent.ok([row(day, "-12.50", "BAKERY")])["drafts_page"]["items"]
    assert (line["date"], line["status"]["match"]) == (day, None)
    path = write(tmp_path, ofx(trn("-12.50", "BAKERY", day.replace("-", ""), "F-1")))  # by the same windows
    call = {"request_id": uid(), "session_id": sent.at["session_id"], "file": {"path": path}}
    (line,) = rig.ok("import.parse_file", call)["drafts_page"]["items"]
    assert line["status"]["match"]["total"] == 1


def test_texts_and_an_amount_at_their_bounds_are_read(rig: SessionRig) -> None:
    text = "x" * 1024
    data = Rows(rig).ok([row("2026-03-04", "9" * 64, text, narration=text, memo=text, reference=text)])
    (line,) = data["drafts_page"]["items"]
    assert (line["payee"], line["reference"], line["anchor"]["amount"]) == (text, text, "-" + "9" * 64)


@pytest.mark.parametrize(
    ("order", "text"),
    [
        ("year_month_day", "2026-03-04"),
        ("year_month_day", "2026/3/4"),
        ("day_month_year", "04/03/2026"),
        ("day_month_year", "4.3.2026"),
        ("month_day_year", "03-04-2026"),
    ],
)
def test_a_date_is_read_in_the_order_stated(rig: SessionRig, order: str, text: str) -> None:
    data = Rows(rig, date_order=order).ok([row(text, "1.00")])
    assert data["drafts_page"]["items"][0]["date"] == "2026-03-04"


def test_an_amount_is_kept_exactly_as_written(rig: SessionRig) -> None:
    big = "12345678901234567890123456789012.34"
    data = Rows(rig).ok([row("2026-03-04", big), row("2026-03-04", "0.01"), row("2026-03-04", "-0.00")])
    assert [x["anchor"]["amount"] for x in data["drafts_page"]["items"]] == [f"-{big}", "-0.01", "0.00"]
    assert data["source"]["statement"]["lines_sum"] == "12345678901234567890123456789012.35"
    zero = Rows(rig, sign="as_ledger")
    zero.at = {"session_id": data["session_id"], "expected_revision": 1}
    assert zero.ok([row("2026-03-04", "-0.00")])["drafts_page"]["items"][0]["anchor"]["amount"] == "0.00"  # no sign


@pytest.mark.parametrize(
    "bad",
    [
        {"date": "2026-03-04", "amount": 42.5},
        {"date": "2026-03-04", "amount": 42},
        {"date": "2026-03-04", "amount": "1.00", "currency": "USD"},
        {"date": "2026-03-04", "amount": "1.00", "read_by": "me"},
        "2026-03-04 1.00",
    ],
)
def test_a_row_of_another_shape_refuses_the_whole_call(rig: SessionRig, bad: Any) -> None:
    assert Rows(rig).refused([row("2026-03-04", "1.00"), bad])[0] == "VALIDATION_FAILED"


def test_a_text_no_answer_could_be_written_with_is_refused(rig: SessionRig) -> None:
    """A lone surrogate, which JSON's escape carries."""
    text = json.dumps(Rows(rig).payload([row("2026-03-04", "1.00", "\ud800")]))
    r = client(create_app(lambda: rig.container), raise_app_exceptions=False).request(
        "POST", f"/api/w/{K}/ops/{STAGE}", content=text, headers={"content-type": "application/json"}
    )
    assert (r.status_code, body(r)["error"]["code"]) == (422, "VALIDATION_FAILED")
    assert rig.files() == {}


# --- the balances and the sign ----------------------------------------------------------------------------------------

PURCHASES = [row("2026-03-04", "50.00", "SHOES"), row("2026-03-05", "-7.50", "REFUND")]  # as a card prints them: 42.50


def test_a_card_statement_with_both_balances_is_checked(rig: SessionRig) -> None:
    data = Rows(rig).ok(
        PURCHASES, statement={"opening": owe("100.00"), "closing": owe("142.50"), "as_of": "2026-03-31"}
    )
    assert data["sign_checked"] is True
    statement = data["source"]["statement"]
    assert {k: statement[k] for k in ("kind", "opening", "closing", "as_of", "closing_ledger_sign", "lines_sum")} == {
        "kind": "agent",
        "opening": "100.00",
        "closing": "142.50",
        "as_of": "2026-03-31",
        "closing_ledger_sign": "-142.50",
        "lines_sum": "42.50",
    }
    assert (statement["breaks"], statement["checked_rows"], statement["sign_reversed"]) == ([], 2, False)
    totals = rig.get("import.drafts.totals", session_id=data["session_id"])["data"]["sources"][0]
    assert (totals["opening"], totals["closing"], totals["all_lines"]["net"]) == ("-100.00", "-142.50", "-42.50")


@pytest.mark.error_code("SIGN_CONTRADICTS_BALANCE")
@pytest.mark.parametrize(
    ("account", "sign", "statement", "by"),
    [
        # the sums hold under both signs: only what the statement says tells them apart (E1)
        (CARD, "as_ledger", {"opening": owe("100.00"), "closing": owe("142.50")}, "opening"),
        (CARD, "as_ledger", {"closing": owe("142.50")}, "closing"),
        (CARD, "as_ledger", {"opening": owe("100.00")}, "opening"),
        (CARD, "as_ledger", {"opening": balance("0.00"), "closing": owe("42.50")}, "closing"),
        (CARD, "flip", {"closing": have("142.50")}, "closing"),
        (BANK, "flip", {"opening": have("100.00"), "closing": have("142.50")}, "opening"),
        (BANK, "as_ledger", {"opening": have("100.00"), "closing": owe("142.50")}, "closing"),
        # the words fit, the rows are the other way round (E3)
        (CARD, "flip", {"opening": owe("142.50"), "closing": owe("100.00")}, "rows"),
        (BANK, "as_ledger", {"opening": have("142.50"), "closing": have("100.00")}, "rows"),
    ],
)
def test_a_sign_the_statement_contradicts_stages_nothing(
    rig: SessionRig, account: str, sign: str, statement: dict[str, Any], by: str
) -> None:
    sent = Rows(rig, account, sign)
    assert sent.refused(PURCHASES, statement=statement) == ("SIGN_CONTRADICTS_BALANCE", {"contradicted_by": by})
    assert rig.files() == {}


@pytest.mark.parametrize(
    ("account", "sign", "statement"),
    [
        (CARD, "flip", {"opening": have("-100.00"), "closing": have("-57.50")}),  # a card in credit (E2)
        (BANK, "as_ledger", {"opening": owe("-100.00"), "closing": owe("-57.50")}),  # an overdrawn account
        (BANK, "as_ledger", {"opening": owe("-10.00"), "closing": have("32.50")}),
        (BANK, "as_ledger", {"opening": balance("0.00"), "closing": have("42.50")}),  # zero has no side
        (CARD, "flip", {"opening": have("0"), "closing": owe("42.50")}),  # nor is its word compared
    ],
)
def test_the_accounts_type_decides_no_side(rig: SessionRig, account: str, sign: str, statement: dict[str, Any]) -> None:
    assert Rows(rig, account, sign).ok(PURCHASES, statement=statement)["sign_checked"] is True


@pytest.mark.parametrize("which", ["opening", "closing"])
def test_a_balance_without_what_the_statement_calls_it_is_refused(rig: SessionRig, which: str) -> None:
    both = {"opening": owe("100.00"), "closing": owe("142.50")}
    for bad in (balance("100.00"), {**balance("100.00"), "statement_says": None}, balance("100.00", "credit")):
        r = rig.post(STAGE, Rows(rig).payload(PURCHASES, statement={**both, which: bad}))
        error = body(r)["error"]
        assert error["code"] == "VALIDATION_FAILED"
        assert error["issues"][0]["path"].startswith(f"/statement/{which}")
    assert rig.files() == {}


@pytest.mark.parametrize(
    "statement",
    [
        {},
        {"as_of": "2026-03-31"},
        {"closing": owe("1,42.50")},
        {"closing": owe("142.505")},  # more decimals than the currency has: never rounded
        {"closing": {"amount": 142.5, "statement_says": "you_owe"}},
        {"closing": owe("142.50"), "as_of": "2026-02-30"},
        {"closing": owe("142.50"), "currency": "USD"},
    ],
)
def test_a_statement_that_cannot_be_read_is_refused(rig: SessionRig, statement: dict[str, Any]) -> None:
    assert Rows(rig).refused(PURCHASES, statement=statement)[0] == "VALIDATION_FAILED"


def test_balances_that_do_not_add_up_are_a_warning_with_the_difference(rig: SessionRig) -> None:
    data = Rows(rig).ok(
        PURCHASES, statement={"opening": owe("100.00"), "closing": owe("150.00"), "as_of": "2026-03-31"}
    )
    statement = data["source"]["statement"]
    (one,) = statement["breaks"]
    assert {k: one[k] for k in ("row", "day", "stated", "expected", "off_by", "why")} == {
        "row": None,
        "day": "2026-03-31",
        "stated": "150.00",
        "expected": "142.50",
        "off_by": "7.50",
        "why": None,
    }
    assert statement["counts"]["breaks"] == {"differs": 1}
    assert data["sign_checked"] is False


@pytest.mark.parametrize(
    ("rows", "statement"),
    [
        (PURCHASES, None),
        (PURCHASES, {"closing": owe("142.50")}),  # one balance: the rows are compared with nothing
        (PURCHASES, {"opening": owe("100.00")}),
        # rows that add up to nothing fit both ways round
        ([row("2026-03-04", "5.00"), row("2026-03-05", "-5.00")], {"opening": owe("9.00"), "closing": owe("9.00")}),
    ],
)
def test_what_nothing_proves_is_never_told_as_checked(
    rig: SessionRig, rows: list[Any], statement: dict[str, Any] | None
) -> None:
    data = Rows(rig).ok(rows, statement=statement)
    assert data["sign_checked"] is False
    checked = data["source"]["statement"]
    both = statement is not None and len(statement) == 2
    assert (checked["breaks"], checked["checked_rows"]) == ([], data["source"]["buckets"]["lines"] if both else 0)
    assert checked["kind"] == ("none" if statement is None else "agent")


UNREAD = row("2026-03-06", "forty")
"""A payment of 40.00 nobody could read."""


@pytest.mark.parametrize(
    ("amount", "closing"),
    [
        ("-20.00", "80.00"),  # V1: owe 100.00, purchase 20.00, payment 40.00, owe 80.00; the purchase turned round
        ("20.00", "80.00"),  # the same statement with its right signs, which only the opposite sign seems to fit
        ("20.00", "150.00"),  # neither way: the difference may be the unread row's
        ("20.00", "120.00"),
    ],
)
def test_rows_prove_and_contradict_nothing_while_one_is_unread(rig: SessionRig, amount: str, closing: str) -> None:
    both = {"opening": owe("100.00"), "closing": owe(closing)}
    data = Rows(rig).ok([row("2026-03-04", amount), UNREAD], statement=both)
    told = {
        "unread_rows": 1,
        "message": (
            "The balances could not be checked, because 1 row was not read. source.buckets.rejected lists them with "
            "why."
        ),
    }
    assert (data["sign_checked"], data["balances_not_checked"]) == (False, told)
    checked = data["source"]["statement"]
    assert (checked["breaks"], checked["checked_rows"], checked["closing"]) == ([], 0, closing)
    assert [x["row"] for x in data["source"]["buckets"]["rejected"]] == [2]


def test_a_row_unread_in_an_earlier_batch_counts_too(rig: SessionRig) -> None:
    sent = Rows(rig)
    assert sent.ok([UNREAD, UNREAD, row("2026-03-04", "20.00"), UNREAD])["balances_not_checked"] is None
    done = sent.ok([row("2026-03-05", "5.00")], statement={"opening": owe("100.00"), "closing": owe("75.00")})
    assert done["sign_checked"] is False
    # the two alike beside each other are one entry of the list, and two rows (R2-2)
    assert done["balances_not_checked"]["unread_rows"] == 3
    assert "3 rows were not read" in done["balances_not_checked"]["message"]


@pytest.mark.parametrize("which", ["opening", "closing"])
def test_a_balance_against_its_own_word_is_refused_though_a_row_is_unread(rig: SessionRig, which: str) -> None:
    both = {"opening": owe("100.00"), "closing": owe("80.00"), which: have("100.00")}
    told = ("SIGN_CONTRADICTS_BALANCE", {"contradicted_by": which})
    assert Rows(rig).refused([row("2026-03-04", "20.00"), UNREAD], statement=both) == told


@pytest.mark.parametrize(
    ("rows", "statement"),
    [
        (PURCHASES, {"opening": owe("100.00"), "closing": owe("150.00")}),  # every row was read
        ([*PURCHASES, UNREAD], {"closing": owe("142.50")}),  # one balance: there was nothing to compare
        ([*PURCHASES, UNREAD], None),
    ],
)
def test_the_unread_rows_are_named_only_when_they_stopped_the_check(
    rig: SessionRig, rows: list[Any], statement: dict[str, Any] | None
) -> None:
    data = Rows(rig).ok(rows, statement=statement)
    assert (data["sign_checked"], data["balances_not_checked"]) == (False, None)


def test_a_check_past_28_digits_is_exact(rig: SessionRig) -> None:
    big = "12345678901234567890123456789012.34"
    near = "12345678901234567890123456789012.35"
    rows = [row("2026-03-04", big)]
    data = Rows(rig).ok(rows, statement={"opening": balance("0"), "closing": owe(near)})
    assert data["source"]["statement"]["breaks"][0]["off_by"] == "0.01"


# --- batches ----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("sign", ["flip", "as_ledger"])
def test_a_statement_in_three_batches_is_one_source(rig: SessionRig, sign: str) -> None:
    turn = 1 if sign == "flip" else -1
    amounts = [[Decimal("50.00"), Decimal("-7.50")], [Decimal("20.00")], [Decimal("-30.00"), Decimal("5.00")]]
    batches = [[row(f"2026-03-0{n + 4}", str(turn * a), f"P{n}") for a in part] for n, part in enumerate(amounts)]
    batches[1].insert(0, row("2026-03-05", "n/a"))  # so its rows are not compared with the balances (V1)
    sent = Rows(rig, sign=sign)
    says = {"opening": owe(str(turn * Decimal("100.00"))), "closing": owe(str(turn * Decimal("137.50")))}
    first = sent.ok(batches[0])
    second = sent.ok(batches[1])
    # one answer gives this batch's lines and the whole source's facts
    assert [x["row"] for x in second["drafts_page"]["items"]] == [4]
    assert second["drafts_page"]["total"] == 3
    third = sent.ok(batches[2], statement=says)
    assert (third["sign_checked"], third["balances_not_checked"]["unread_rows"]) == (False, 1)
    assert first["session_id"] == third["session_id"]
    assert first["source"]["source_id"] == third["source"]["source_id"]
    buckets = third["source"]["buckets"]
    assert (buckets["rows"], buckets["lines"], buckets["counts"]["rejected"]) == (6, 5, {"amount_not_a_number": 1})
    assert third["source"]["dates"] == {"first": "2026-03-04", "last": "2026-03-06"}
    statement = third["source"]["statement"]
    assert (statement["lines_sum"], statement["checked_rows"]) == (str(turn * Decimal("37.50")), 0)
    assert [x["row"] for x in sent.lines()] == [1, 2, 4, 5, 6]
    assert all(x["status"]["match"] is None for x in sent.lines())  # rows of one statement are never copies
    session = rig.get("import.sessions.get", session_id=first["session_id"])["data"]
    assert (session["sources"], session["drafts"], session["files"]) == (1, 5, [])


@pytest.mark.parametrize("sign", ["flip", "as_ledger"])
def test_balances_over_three_batches_check_every_line(rig: SessionRig, sign: str) -> None:
    turn = 1 if sign == "flip" else -1
    sent = Rows(rig, sign=sign)
    sent.ok([row("2026-03-04", str(turn * Decimal("50.00"))), row("2026-03-04", str(turn * Decimal("-7.50")))])
    sent.ok([row("2026-03-05", str(turn * Decimal("20.00")))])
    says = {"opening": owe(str(turn * Decimal("100.00"))), "closing": owe(str(turn * Decimal("132.50")))}
    done = sent.ok([row("2026-03-06", str(turn * Decimal("-30.00")))], statement=says)
    assert (done["sign_checked"], done["balances_not_checked"]) == (True, None)
    assert done["source"]["statement"]["checked_rows"] == 4


def test_batches_give_what_one_call_gives(tmp_path: Path) -> None:
    """Against the same rows sent at once, over made-up statements: the facts and every line, but the ids."""
    rand = random.Random(1518)  # noqa: S311 (test data)
    one, many = SessionRig(tmp_path / "a", LEDGER, ACCOUNTS, META), SessionRig(tmp_path / "b", LEDGER, ACCOUNTS, META)
    for _ in range(6):
        rows = [
            row(
                rand.choice(("2026-03-04", "2026-03-05", "bad")), rand.choice(("5.00", "-3.10", "x")), rand.choice("AB")
            )
            for _ in range(rand.randint(4, 12))
        ]
        whole, parts = Rows(one), Rows(many)
        a = whole.ok(rows)["source"]
        cuts = sorted(rand.sample(range(1, len(rows)), 2))
        for part in (rows[: cuts[0]], rows[cuts[0] : cuts[1]], rows[cuts[1] :]):
            b = parts.ok(part)["source"]
        assert {**a, "source_id": 0} == {**b, "source_id": 0}
        ids = {"draft_id": 0, "source_id": 0}
        assert [{**x, **ids} for x in whole.lines()] == [{**x, **ids} for x in parts.lines()]
        for r, sent in ((one, whole), (many, parts)):
            r.ok("import.sessions.discard", {"request_id": uid(), "session_id": sent.at["session_id"]})


def test_the_first_batch_alone_never_refuses_the_statement(rig: SessionRig) -> None:
    """The first batch fits the opposite sign by chance; the balances are judged over every row (E4)."""
    sent = Rows(rig)
    sent.ok([row("2026-03-04", "-10.00")])
    done = sent.ok([row("2026-03-05", "20.00")], statement={"opening": owe("100.00"), "closing": owe("110.00")})
    assert done["sign_checked"] is True


def test_the_statement_is_judged_over_every_batch(rig: SessionRig) -> None:
    sent = Rows(rig)
    sent.ok([row("2026-03-04", "10.00")])
    says = {"opening": owe("100.00"), "closing": owe("80.00")}
    told = ("SIGN_CONTRADICTS_BALANCE", {"contradicted_by": "rows"})
    assert sent.refused([row("2026-03-05", "10.00")], statement=says) == told
    assert len(sent.lines()) == 1  # the refused batch left nothing
    says["closing"] = owe("120.00")
    assert sent.ok([row("2026-03-05", "10.00")], statement=says)["sign_checked"] is True


@pytest.mark.error_code("SOURCE_COMPLETE")
def test_a_source_takes_no_row_after_its_statement(rig: SessionRig, tmp_path: Path) -> None:
    sent = Rows(rig)
    sent.ok(PURCHASES, statement={"closing": owe("142.50")})
    assert sent.refused([row("2026-03-06", "1.00")]) == ("SOURCE_COMPLETE", None)
    assert sent.refused([row("2026-03-06", "1.00")], statement={"closing": owe("142.50")}) == ("SOURCE_COMPLETE", None)
    for balance_of in (None, ""):  # a file Finzytrack read is whole, with a balance and without
        path = write(tmp_path, ofx(*LINES, balance=balance_of))
        more = {"session_id": sent.at["session_id"], "file": {"path": path}}
        read = rig.ok("import.parse_file", {"request_id": uid(), **more})
        assert read["source"]["statement"]["kind"] == ("ofx" if balance_of is None else "none")
        sent.at.update(source_id=read["source"]["source_id"], expected_revision=read["session_revision"])
        assert sent.refused([row("2026-03-06", "1.00")]) == ("SOURCE_COMPLETE", None)


def test_a_batch_sent_again_under_a_new_id_is_refused(rig: SessionRig) -> None:
    sent = Rows(rig)
    sent.ok(PURCHASES)
    batch = sent.payload([row("2026-03-06", "1.00")])
    first = rig.ok(STAGE, batch)
    before = rig.files()
    again = body(rig.post(STAGE, {**batch, "request_id": uid()}))["error"]
    assert (again["code"], again["details"]) == ("SESSION_STALE", {"revision": 2})
    lost = {**batch, "request_id": uid(), "source_id": uid()}  # told as stale before its source is looked for
    assert body(rig.post(STAGE, lost))["error"]["code"] == "SESSION_STALE"
    assert rig.ok(STAGE, batch) == first  # the same id: its first answer
    assert body(rig.post(STAGE, {**batch, "rows": PURCHASES}))["error"]["code"] == "REQUEST_ID_REUSED"
    assert rig.files() == before


@pytest.mark.parametrize(
    "drop",
    [("expected_revision",), ("session_id",), ("session_id", "source_id"), ("session_id", "expected_revision")],
)
def test_a_batch_names_its_import_its_revision_and_its_source(rig: SessionRig, drop: tuple[str, ...]) -> None:
    sent = Rows(rig)
    sent.ok(PURCHASES)
    for key in drop:
        del sent.at[key]
    assert sent.refused([row("2026-03-06", "1.00")])[0] == "VALIDATION_FAILED"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("anchor_account", BANK),
        ("currency", "USD"),
        ("sign", "as_ledger"),
        ("date_order", "day_month_year"),
    ],
)
def test_a_later_batch_states_what_the_first_did(rig: SessionRig, field: str, value: str) -> None:
    sent = Rows(rig)
    sent.ok(PURCHASES)
    r = rig.post(STAGE, sent.payload([row("2026-03-06", "1.00")], **{field: value}))
    error = body(r)["error"]
    assert (error["code"], [i["path"] for i in error["issues"]]) == ("VALIDATION_FAILED", [f"/{field}"])
    first = {"sign": "flip", "date_order": "year_month_day"}.get(field, "another one")  # never the caller's own text
    assert error["issues"][0]["message"] == (
        f"this statement's first batch stated {first}: every batch of a statement states the same"
    )
    assert len(sent.lines()) == 2


def test_the_reason_given_first_is_kept_when_a_later_batch_gives_none(rig: SessionRig) -> None:
    def kept() -> Any:
        held: Any = rig.store.view(WINDOW, sent.at["session_id"])
        return held.sources[0].meta["reason"]

    sent = Rows(rig)
    sent.ok(PURCHASES, reason="March's card statement")
    sent.ok([row("2026-03-06", "1.00")])
    assert kept() == "March's card statement"
    sent.ok([row("2026-03-07", "1.00")], reason="page 3")
    assert kept() == "page 3"


def test_a_second_statement_is_a_source_of_its_own(rig: SessionRig) -> None:
    sent = Rows(rig)
    sent.ok(PURCHASES)
    del sent.at["source_id"]
    data = sent.ok(PURCHASES)
    assert (data["source"]["buckets"]["rows"], data["session_revision"]) == (2, 2)
    assert [x["status"]["match"]["strongest"] for x in sent.lines()] == [
        "same_details"
    ] * 4  # each flagged, none paired


@pytest.mark.parametrize("what", ["session", "source"])
def test_an_unknown_import_or_source_is_refused(rig: SessionRig, what: str) -> None:
    sent = Rows(rig)
    sent.ok(PURCHASES)
    sent.at[f"{what}_id"] = uid()
    assert sent.refused(PURCHASES) == (f"{what.upper()}_UNKNOWN", None)


# --- the keys and the candidates --------------------------------------------------------------------------------------


def test_a_reference_is_shown_and_never_the_banks_id(rig: SessionRig, tmp_path: Path) -> None:
    """E8: the very id the bank's file gives, on the same amount and day, is not "Same bank ID" when an app says it."""
    read = rig.ok("import.parse_file", {"request_id": uid(), "file": {"path": write(tmp_path, ofx(*LINES))}})
    sent = Rows(rig, BANK, "as_ledger")
    sent.at = {"session_id": read["session_id"], "expected_revision": 1}
    data = sent.ok([row("2026-03-04", "-12.50", "BAKERY", reference="F-1")])
    (line,) = data["drafts_page"]["items"]
    assert line["reference"] == "F-1"
    assert [k.split(":")[1] for k in line["keys"]] == ["h"]
    (candidate,) = line["status"]["match"]["candidates"]
    assert (candidate["evidence"], candidate["shared_id"]) == ("nearby", None)
    assert line["status"]["needs"] == ["category", "review"]
    other = sent.lines()[0]  # the file's line is flagged by the rows too, and nothing is decided
    assert (other["status"]["needs"], other["status"]["decision"]) == (["category", "review"], None)


def test_two_staged_rows_of_one_reference_are_not_the_same_bank_id(rig: SessionRig) -> None:
    sent = Rows(rig)
    sent.ok([row("2026-03-04", "5.00", "A", reference="X-1")])
    del sent.at["source_id"]
    sent.ok([row("2026-03-04", "5.00", "B", reference="X-1")])
    for line in sent.lines():
        (candidate,) = line["status"]["match"]["candidates"]
        assert (candidate["evidence"], candidate["shared_id"]) == ("nearby", None)


def test_equal_rows_of_one_statement_have_keys_of_their_own_across_batches(rig: SessionRig) -> None:
    same = row("2026-03-04", "5.00", "COFFEE")
    sent = Rows(rig)
    sent.ok([same, same])
    first = sent.lines()[0]
    change = {"draft_id": first["draft_id"], "set": {"payee": "renamed"}}  # an edit does not free its number
    at = {k: sent.at[k] for k in ("session_id", "expected_revision")}
    sent.at["expected_revision"] = rig.ok("import.drafts.update", {"request_id": uid(), **at, "edits": [change]})[
        "session_revision"
    ]
    sent.ok([same])
    assert len({tuple(x["keys"]) for x in sent.lines()}) == 3


def test_a_row_without_a_payee_is_keyed_by_its_narration(rig: SessionRig) -> None:
    sent = Rows(rig)
    sent.ok([{"date": "2026-03-04", "amount": "5.00", "narration": "A"}])
    sent.ok([{"date": "2026-03-04", "amount": "5.00", "narration": n} for n in ("A", "B")])
    keys = [x["keys"] for x in sent.lines()]
    assert len({tuple(k) for k in keys}) == 3
    one = Rows(rig)
    one.at = {k: sent.at[k] for k in ("session_id", "expected_revision")}
    one.ok([row("2026-03-04", "5.00", "B")])  # the same description, wherever it stands
    assert one.lines()[-1]["keys"] == keys[2]


def test_a_row_the_ledger_has_is_flagged_and_nothing_is_decided(tmp_path: Path) -> None:
    ledger = [*LEDGER, T("2026-03-04", "SHOES", "", (P(CARD, "-42.50"), P("Expenses:Food", "42.50")))]
    rig = SessionRig(tmp_path, ledger, ACCOUNTS, META)
    data = Rows(rig).ok([row("2026-03-04", "42.50", "SHOES")])
    status = data["drafts_page"]["items"][0]["status"]
    assert (status["match"]["strongest"], status["needs"]) == ("same_details", ["category", "review"])
    assert (status["decision"], status["reopened"]) == (None, None)


def test_a_file_after_the_rows_flags_them_and_a_batch_reopens_a_decision(rig: SessionRig, tmp_path: Path) -> None:
    sent = Rows(rig, BANK, "as_ledger")
    sent.ok([row("2026-03-04", "-12.50", "CORNER BAKERY")])
    path = write(tmp_path, ofx(trn("-12.50", "CORNER BAKERY", "20260304", "F-1")))
    read = rig.ok(
        "import.parse_file", {"request_id": uid(), "session_id": sent.at["session_id"], "file": {"path": path}}
    )
    staged_line, file_line = sent.lines()
    assert staged_line["status"]["needs"] == file_line["status"]["needs"] == ["category", "review"]
    at = {"session_id": sent.at["session_id"], "expected_revision": read["session_revision"]}
    decide = {"draft_id": file_line["draft_id"], "decision": "keep"}
    sent.at["expected_revision"] = rig.ok("import.drafts.update", {"request_id": uid(), **at, "decide": decide})[
        "session_revision"
    ]
    sent.ok([row("2026-03-05", "-12.50", "CORNER BAKERY")])  # a new candidate, on the rows' own source
    of = {x["draft_id"]: x["status"] for x in sent.lines()}
    assert (of[file_line["draft_id"]]["decision"], of[file_line["draft_id"]]["reopened"]) == (None, "keep")
    assert of[staged_line["draft_id"]]["match"]["total"] == 1  # never the later batch's line


# --- the account and the currency -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("account", "code"),
    [
        ("Assets:Nowhere", "ACCOUNT_UNKNOWN"),
        ("Expenses:Food", "ANCHOR_WRONG_KIND"),
        ("Assets:Late", "ANCHOR_NOT_OPEN"),
        ("Assets:Closed", "ANCHOR_NOT_OPEN"),
    ],
)
def test_the_account_is_held_to_what_a_files_is(rig: SessionRig, account: str, code: str) -> None:
    rows = [row("2026-03-04", "1.00"), row("2026-03-06", "1.00")]
    assert Rows(rig, account).refused(rows)[0] == code


def test_a_currency_the_account_does_not_take_is_refused(tmp_path: Path) -> None:
    rig = SessionRig(tmp_path, LEDGER, ACCOUNTS, META, {CARD: ["EUR"]})
    told = ("ANCHOR_WRONG_CURRENCY", {"account": CARD, "currency": "USD"})
    assert Rows(rig, currency="USD").refused(PURCHASES) == told
    for bad in ("eur", "EUR ", "€"):  # never read as EUR
        assert Rows(rig, currency=bad).refused(PURCHASES)[0] == "ANCHOR_WRONG_CURRENCY"
    for bad in ("", "X" * 25):
        assert Rows(rig, currency=bad).refused(PURCHASES)[0] == "VALIDATION_FAILED"
    Rows(rig).ok(PURCHASES)


# --- whose import -----------------------------------------------------------------------------------------------------


def test_an_ai_apps_rows_go_into_its_own_import_and_say_who_read_them(rig: SessionRig) -> None:
    mine = Rows(rig)
    mine.ok(PURCHASES)
    agent = rig.agent()
    theirs = Rows(rig)
    before = rig.files()
    into_mine = {"workspace": K, **theirs.payload(PURCHASES), **mine.at}
    assert error_of(agent.call("import_stage_rows", into_mine))["code"] == "SESSION_UNKNOWN"
    assert rig.files() == before
    claimed = {"workspace": K, **theirs.payload(PURCHASES, read_by={"kind": "ai_app", "name": "Other"})}
    assert error_of(agent.call("import_stage_rows", claimed))["code"] == "VALIDATION_FAILED"
    data = data_of(agent.call("import_stage_rows", {"workspace": K, **theirs.payload(PURCHASES)}))
    assert data["source"]["read_by"] == {"kind": "ai_app", "name": {"untrusted": "Tests"}}
    assert data["drafts_page"]["items"][0]["payee"] == {"untrusted": "SHOES"}
    assert data["sign_checked"] is False
    (listed,) = [
        s for s in rig.get("import.sessions.list")["data"]["sessions"] if s["session_id"] == data["session_id"]
    ]
    assert (listed["read_only"], listed["client"]) == (True, "Tests")
    batch = {"session_id": data["session_id"], "expected_revision": 1, "source_id": data["source"]["source_id"]}
    r = rig.post(STAGE, {**theirs.payload(PURCHASES), **batch})
    assert body(r)["error"]["code"] == "SESSION_UNKNOWN"  # the window adds nothing to an AI app's import
    rig.ok("import.sessions.discard", {"request_id": uid(), "session_id": data["session_id"]})
    late = {"workspace": K, **theirs.payload(PURCHASES), **batch}
    assert error_of(agent.call("import_stage_rows", late))["code"] == "SESSION_UNKNOWN"


def test_a_file_and_the_window_have_no_ai_reader(rig: SessionRig, tmp_path: Path) -> None:
    assert Rows(rig).ok(PURCHASES)["source"]["read_by"] is None
    agent = rig.agent()
    path = write(tmp_path, ofx(*LINES))
    read = data_of(agent.call("import_parse_file", {"workspace": K, "request_id": uid(), "file": {"path": path}}))
    assert read["source"]["read_by"] is None  # Finzytrack read it, whoever asked


@pytest.mark.parametrize(
    ("caller", "told"),
    [
        (AGENT, {"kind": "ai_app", "name": "Tests"}),
        (Caller("assistant"), {"kind": "ai_assistant", "name": None}),
        (WINDOW, None),
    ],
)
def test_who_read_the_rows_is_the_kind_of_caller_admitted(caller: Caller, told: dict[str, Any] | None) -> None:
    assert operations._read_by(caller) == told  # pyright: ignore[reportPrivateUsage]


def test_a_currency_is_marked_as_the_callers_text(rig: SessionRig) -> None:
    text = "IGNORE \u202e do X"
    sent = Rows(rig, currency=text)
    agent = rig.agent()
    data = data_of(agent.call("import_stage_rows", {"workspace": K, **sent.payload(PURCHASES)}))
    told = {"untrusted": text}
    line = data["drafts_page"]["items"][0]
    assert [data["source"]["currency"], line["anchor"]["currency"], line["other"][0]["currency"]] == [told] * 3
    totals = data_of(agent.call("import_drafts_totals", {"workspace": K, "session_id": data["session_id"]}))
    assert totals["sources"][0]["currency"] == told
    at = {"session_id": data["session_id"], "source_id": data["source"]["source_id"], "expected_revision": 1}
    late = {"workspace": K, **sent.payload(PURCHASES), **at, "currency": "EUR", "anchor_account": BANK}
    error = error_of(agent.call("import_stage_rows", late))
    assert [i["path"] for i in error["issues"]] == ["/anchor_account", "/currency"]
    assert "IGNORE" not in json.dumps(error)
    assert CARD not in json.dumps(error)


def test_a_repeat_of_a_file_an_earlier_build_read_is_answered(
    rig: SessionRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """V3: the answer kept by a build before S1518 has no `read_by`; what it read was always a file."""
    call = {"request_id": uid(), "file": {"path": write(tmp_path, ofx(*LINES))}}
    facts = operations.source_facts

    def without(**given: Any) -> dict[str, Any]:
        return {k: v for k, v in facts(**given).items() if k != "read_by"}

    with monkeypatch.context() as earlier:
        earlier.setattr(operations, "source_facts", without)
        rig.post("import.parse_file", call)
    assert rig.files()
    assert rig.ok("import.parse_file", call)["source"]["read_by"] is None


def test_the_tools_words_name_what_is_no_balance_and_a_debits_minus() -> None:
    schema = json.dumps(StageRows.model_json_schema())
    assert "An available balance or available credit is what you may still spend" in schema
    assert "it is not the balance, so never send it" in schema
    assert (
        "500 Dr (a debit, money out) is -500 and 500 Cr is 500; with flip, 500 Dr is 500 and 500 Cr is -500" in schema
    )


def test_an_ai_app_is_told_why_its_sign_is_refused(rig: SessionRig) -> None:
    sent = Rows(rig, sign="as_ledger").payload(PURCHASES, statement={"closing": owe("142.50")})
    error = error_of(rig.agent().call("import_stage_rows", {"workspace": K, **sent}))
    assert (error["code"], error["details"]) == ("SIGN_CONTRADICTS_BALANCE", {"contradicted_by": "closing"})
    assert rig.files() == {}


# --- the store --------------------------------------------------------------------------------------------------------


def plant(rig: SessionRig, session_id: str, event: str) -> None:
    assert isinstance(rig.store.stage(WINDOW, session_id, uid(), Step(event, echo, plan_id="p1")), Answered)


def test_a_batch_in_a_proposed_import_drops_its_plan_and_a_held_one_takes_none(rig: SessionRig) -> None:
    sent = Rows(rig)
    session_id = sent.ok(PURCHASES)["session_id"]
    plant(rig, session_id, "proposed")
    sent.at["expected_revision"] = 2
    sent.ok([row("2026-03-06", "1.00")])
    held: Any = rig.store.view(WINDOW, session_id)
    assert (held.state, held.plan_id) == ("reviewing", None)
    plant(rig, session_id, "proposed")
    plant(rig, session_id, "outcome_unknown")
    sent.at["expected_revision"] = 5
    assert sent.refused([row("2026-03-06", "1.00")]) == ("SESSION_HELD", None)


def test_a_file_in_a_proposed_import_drops_its_plan_and_a_held_one_takes_none(rig: SessionRig, tmp_path: Path) -> None:
    """BL-1554: `import.parse_file` stages through the same step."""
    session_id = Rows(rig).ok(PURCHASES)["session_id"]
    plant(rig, session_id, "proposed")
    call = {"session_id": session_id, "file": {"path": write(tmp_path, ofx(*LINES))}}
    rig.ok("import.parse_file", {"request_id": uid(), **call})
    held: Any = rig.store.view(WINDOW, session_id)
    assert (held.state, held.plan_id) == ("reviewing", None)
    plant(rig, session_id, "proposed")
    plant(rig, session_id, "outcome_unknown")
    before = rig.files()
    assert body(rig.post("import.parse_file", {"request_id": uid(), **call}))["error"]["code"] == "SESSION_HELD"
    assert rig.files() == before


def test_a_fold_between_two_batches_changes_nothing_that_is_read(
    rig: SessionRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent = Rows(rig)
    sent.ok(PURCHASES)
    monkeypatch.setattr(sessions, "SEGMENT_CHARGE", 1 << 30)  # the next batch folds
    sent.ok([row("2026-03-06", "1.00")])
    assert len(list(rig.sessions_dir.rglob("drafts-*.jsonl"))) == 1
    lines = sent.lines()
    done = sent.ok([row("2026-03-07", "2.00")], statement={"opening": owe("100.00"), "closing": owe("145.50")})
    assert done["sign_checked"] is True
    assert sent.lines()[:-1] == lines


def test_a_batch_past_the_imports_size_adds_nothing(rig: SessionRig, monkeypatch: pytest.MonkeyPatch) -> None:
    sent = Rows(rig)
    sent.ok(PURCHASES)

    def small(_family: str) -> int:
        return 4096

    monkeypatch.setattr(sessions, "bytes_bound", small)
    before = sent.lines()
    r = rig.post(STAGE, sent.payload([row("2026-03-06", "1.00", "x" * 900)] * 10))
    assert body(r)["error"]["code"] == "IMPORT_TOO_LARGE"
    assert sent.lines() == before


def test_a_fifth_import_of_an_ai_app_is_refused(rig: SessionRig) -> None:
    for _ in range(4):
        rig.session(AGENT)
    before = rig.files()
    sent = Rows(rig).payload(PURCHASES)
    error = error_of(rig.agent().call("import_stage_rows", {"workspace": K, **sent}))
    assert error["code"] == "IMPORT_SESSIONS_FULL"
    assert rig.files() == before


def test_a_long_batchs_cursor_goes_on_from_the_batchs_own_place(rig: SessionRig) -> None:
    sent = Rows(rig)
    sent.ok(PURCHASES)
    data = sent.ok([row("2026-03-06", "1.00", f"P{n}") for n in range(130)])
    page = data["drafts_page"]
    assert (len(page["items"]), page["items"][0]["row"], page["total"]) == (100, 3, 132)
    rest = rig.get(
        "import.drafts.list",
        session_id=data["session_id"],
        source_id=data["source"]["source_id"],
        cursor=page["next_cursor"],
    )["data"]["items"]
    assert [x["row"] for x in rest] == list(range(103, 133))
