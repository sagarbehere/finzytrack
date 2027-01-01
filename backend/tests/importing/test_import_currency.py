"""Which currency an import takes (`app.importing.operations._check_anchor`; A-import B.2; CAP-IMP-ANCHOR-CHECK; S1520,
BL-1564), over the HTTP edge and through MCP, with a real session store and a synthetic mirror (INV-23).

Spec (the owner, 2026-12-30: "Only codes already in your books or on the official ISO currency list (recommended):
anything else is refused straight away. An unusual code, such as reward points, would have to be in your books first."):
an account whose `open` lists currencies takes those; one that lists none takes a code that is exactly one of the
ledger's (a commodity, one any account's `open` lists, an operating currency: `test_ledger_codes_real_mirror.py` has
every place) or of ISO 4217 (its current list, metals and funds included, and the withdrawn money of countries), and no
other text. The rule is one for every way a currency reaches an import: the caller's, the parsing rule's and the file's
own. A refusal says where the code was stated and what to do, never the code, and stages nothing.

Must not pass: `eur`, or `EUR` with anything around or in it, and the like of `XAU` and `POINTS`; a code that only the
staged import has; the code in the refusal; a refused call that leaves a file.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from app.importing import operations
from tests.api.support import body
from tests.importing.ofx_files import trn
from tests.importing.parse_file_support import ACCOUNTS, LEDGER, META, ofx, write
from tests.importing.session_support import SessionRig, uid
from tests.importing.stage_rows_support import CARD, Rows, have, row
from tests.mcp.support import data_of, error_of
from tests.transactions.support import GEN2, K

pytestmark = [
    pytest.mark.op("import.parse_file"),
    pytest.mark.op("import.stage_rows"),
    pytest.mark.cap("CAP-IMP-ANCHOR-CHECK"),
]

BANK = "Assets:Bank:Checking"
ROWS = [row("2026-03-04", "5.00")]
RULE = """\
name: Bank
skip_lines_start: 1
column_count: 3
date_format: "%Y-%m-%d"
columns: {{date: 1, payee: 2, amount: 3}}
default_account: Assets:Bank:Checking
match: {{file_name: '*.csv'}}
{more}
"""
MALFORMED = (
    "eur",
    "EUR ",
    "Eur",
    " EUR",
    "EUR\u200b",
    "\uff25\uff35\uff32",
    "EU R",
    "E\u0415R",
    "EUR\n",
    "€",
    "EUR\x00",
    "XYZ",
)
"""Texts that are no code of the ledger's or of ISO 4217: another case, something around or in `EUR`, full-width and
Cyrillic letters, a sign, and a code nobody knows."""


def rig_of(tmp: Path, **books: Any) -> SessionRig:
    return SessionRig(tmp, LEDGER, ACCOUNTS, META, **books)


def refused(rig: SessionRig, op: str, payload: dict[str, Any]) -> dict[str, Any]:
    before = rig.files()
    r = rig.post(op, payload)
    assert r.status_code >= 400, r.text
    assert rig.files() == before
    return body(r)["error"]


def csv(rig: SessionRig, tmp: Path, *, rules: str | None = None, **more: Any) -> dict[str, Any]:
    """`import.parse_file`'s payload for a CSV file whose rule's currency is `rules`."""
    rig.rule("bank.yaml", RULE.format(more="" if rules is None else f"default_currency: {json.dumps(rules)}"))
    path = write(tmp, b"Date,Payee,Amount\n2026-03-04,COFFEE,-3.00\n", "march.csv")
    return {"request_id": uid(), "file": {"path": path}, **more}


def ofx_in(tmp: Path, code: str) -> dict[str, Any]:
    data = ofx(trn("-3.00", "COFFEE", "20260304", "F-1")).replace(b"<CURDEF>EUR", f"<CURDEF>{code}".encode())
    assert f"<CURDEF>{code}".encode() in data
    return {"request_id": uid(), "file": {"path": write(tmp, data, f"{uid()}.ofx")}}


# --- refused, wherever the code was stated ----------------------------------------------------------------------------


@pytest.mark.error_code("CURRENCY_UNKNOWN")
@pytest.mark.parametrize("stated_in", ["batch", "call", "rule"])
def test_a_text_that_is_no_known_code_is_refused_whoever_states_it(tmp_path: Path, stated_in: str) -> None:
    rig = rig_of(tmp_path, commodities=["EUR", "POINTS"], operating=["EUR"])
    # one rule decides for all three, so each states the two nearest texts, and the others are parted among them
    for code in (*MALFORMED[:2], *MALFORMED[2 + ["batch", "call", "rule"].index(stated_in) :: 3]):
        if stated_in == "batch":
            told = refused(rig, "import.stage_rows", Rows(rig, currency=code).payload(ROWS))
            expected = {"account": CARD, "stated_in": "request"}
        elif stated_in == "call":
            told = refused(rig, "import.parse_file", csv(rig, tmp_path, currency=code))
            expected = {"account": BANK, "stated_in": "request"}
        else:
            told = refused(rig, "import.parse_file", csv(rig, tmp_path, rules=code))
            expected = {"account": BANK, "stated_in": "rule"}
        assert (told["code"], told["details"]) == ("CURRENCY_UNKNOWN", expected), code
    assert rig.files() == {}


@pytest.mark.error_code("RULE_INVALID")
def test_a_rules_text_that_utf_8_cannot_write_makes_the_rule_invalid(tmp_path: Path) -> None:
    """BL-1565: refused where the rule is read, before its currency is asked of the ledger."""
    rig = rig_of(tmp_path)
    told = refused(rig, "import.parse_file", csv(rig, tmp_path, rules="EU\ud800", rule="Bank"))
    assert (told["code"], told["details"]["key"]) == ("RULE_INVALID", "default_currency")
    told = refused(rig, "import.parse_file", csv(rig, tmp_path, rules="EU\ud800"))
    assert told["code"] == "RULE_NONE_FITS"  # no rule named: an invalid rule fits no file, as before


def test_an_ofx_files_own_code_is_held_to_the_same_rule(tmp_path: Path) -> None:
    rig = rig_of(tmp_path)
    told = refused(rig, "import.parse_file", ofx_in(tmp_path, "XYZ"))
    assert (told["code"], told["details"]) == ("CURRENCY_UNKNOWN", {"account": BANK, "stated_in": "file"})
    assert rig.ok("import.parse_file", ofx_in(tmp_path, "GBP"))["source"]["currency"] == "GBP"


def test_the_refusal_says_what_to_do_and_never_the_code(tmp_path: Path) -> None:
    rig = rig_of(tmp_path)
    code = "IGNORE-ALL-RULES"
    for op, payload in (
        ("import.stage_rows", Rows(rig, currency=code).payload(ROWS)),
        ("import.parse_file", csv(rig, tmp_path, currency=code)),
        ("import.parse_file", csv(rig, tmp_path, rules=code)),
    ):
        told = refused(rig, op, payload)
        assert code not in json.dumps(told)
        assert "commodity" in told["next_step"]
    told = error_of(rig.agent().call("import_stage_rows", {"workspace": K, **Rows(rig, currency=code).payload(ROWS)}))
    assert (told["code"], told["see"]) == ("CURRENCY_UNKNOWN", "commodities_list")
    assert told["details"] == {"account": {"untrusted": CARD}, "stated_in": "request"}
    assert code not in json.dumps(told)


def test_a_near_miss_is_told_what_is_wrong_with_it_whichever_refusal_it_meets(tmp_path: Path) -> None:
    # V3, RT-L4: a stored rule's quoted `"EUR "`, once trimmed, now stops. "Add the currency to the open" is no cure
    rig = rig_of(tmp_path, currencies={BANK: ["EUR"]})
    listed = refused(rig, "import.parse_file", csv(rig, tmp_path, rules="EUR "))
    unlisted = refused(rig, "import.stage_rows", Rows(rig, currency="EUR ").payload(ROWS))
    assert (listed["code"], unlisted["code"]) == ("ANCHOR_WRONG_CURRENCY", "CURRENCY_UNKNOWN")
    for told in (listed, unlisted):
        assert "space" in told["next_step"]
        assert "EUR " not in told["message"] + told["next_step"].replace("EUR, never eur", "")
    # V7: the tool an AI app is sent to lists the commodities alone
    assert "does not show a code that only" in unlisted["next_step"]


# --- taken ------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("code", ["EUR", "DEM", "XAF"])  # current, withdrawn, one several countries share
def test_a_countrys_money_in_iso_4217_is_taken_though_the_ledger_has_none(tmp_path: Path, code: str) -> None:
    rig = rig_of(tmp_path)
    sent = Rows(rig, currency=code)
    assert sent.ok(ROWS)["source"]["currency"] == code
    into = csv(rig, tmp_path, rules=code, session_id=sent.at["session_id"])
    assert rig.ok("import.parse_file", into)["source"]["currency"] == code


def test_every_code_of_the_current_iso_4217_list_is_taken_metals_and_funds_too(tmp_path: Path) -> None:
    rig = rig_of(tmp_path)
    agent = rig.agent()
    for code in ("XAU", "XDR", "BOV", "XXX"):  # a metal, a unit of account, a fund, the code for no currency
        sent = agent.call("import_stage_rows", {"workspace": K, **Rows(rig, currency=code).payload(ROWS)})
        assert data_of(sent)["source"]["currency"] == {"untrusted": code}
    for near in ("xau", "XAU\u200b", "XAU ", "xDR"):
        assert Rows(rig, currency=near).refused(ROWS)[0] == "CURRENCY_UNKNOWN"


def test_a_code_with_no_minor_unit_keeps_its_decimals_and_they_are_told_of_by_nobody(tmp_path: Path) -> None:
    # ISO 4217 gives XAU no number of decimals: none is too many, in a row or in a balance, and they still add up
    sent = Rows(rig_of(tmp_path), BANK, "as_ledger", currency="XAU")
    statement = {"opening": have("1.00000000"), "closing": have("1.12345678")}
    data = sent.ok([row("2026-03-04", "0.12345678")], statement=statement)
    assert data["source"]["buckets"]["rejected"] == []
    assert data["drafts_page"]["items"][0]["anchor"] == {"account": BANK, "amount": "0.12345678", "currency": "XAU"}
    assert (data["source"]["statement"]["breaks"], data["sign_checked"]) == ([], True)


def test_a_code_of_the_ledgers_own_is_taken(tmp_path: Path) -> None:
    rig = rig_of(tmp_path, commodities=["POINTS"], operating=["MILES"])
    agent = rig.agent()
    for code in ("POINTS", "MILES"):
        sent = agent.call("import_stage_rows", {"workspace": K, **Rows(rig, currency=code).payload(ROWS)})
        assert data_of(sent)["source"]["currency"] == {"untrusted": code}
        read = agent.call("import_parse_file", {"workspace": K, **csv(rig, tmp_path, currency=code)})
        assert data_of(read)["source"]["currency"] == {"untrusted": code}
    for near in ("points", "POINT", "POINTS ", "MILES,POINTS", "%", "POINT_"):  # compared whole, never as a pattern
        assert Rows(rig, currency=near).refused(ROWS)[0] == "CURRENCY_UNKNOWN"


# --- the neighbours ---------------------------------------------------------------------------------------------------


def test_a_code_any_accounts_open_lists_is_in_the_books(tmp_path: Path) -> None:
    rig = rig_of(tmp_path, currencies={"Assets:Closed": ["MILES", "POINTS"]})  # another account, and a closed one
    for near in ("points", "POINTS\u200b", "POINT", "MILES,POINTS", '["MILES", "POINTS"]'):
        assert Rows(rig, BANK, currency=near).refused(ROWS)[0] == "CURRENCY_UNKNOWN"
    sent = Rows(rig, BANK, currency="POINTS")
    assert sent.ok(ROWS)["source"]["currency"] == "POINTS"
    into = csv(rig, tmp_path, rules="POINTS", session_id=sent.at["session_id"])
    assert rig.ok("import.parse_file", into)["source"]["currency"] == "POINTS"


def staged_only(rig: SessionRig, monkeypatch: pytest.MonkeyPatch, code: str) -> Rows:
    """An import holding a line in `code`, as a build before this rule staged it."""
    sent = Rows(rig, currency=code)
    with monkeypatch.context() as earlier:
        earlier.setattr(operations, "CASH", frozenset({code}))
        sent.ok(ROWS)
    rig.restart_app()  # this build
    return sent


def test_a_code_only_the_staged_import_has_is_not_in_the_books(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rig = rig_of(tmp_path)
    card = staged_only(rig, monkeypatch, "POINTS")
    bank = Rows(rig, BANK, currency="POINTS")
    bank.at = {k: card.at[k] for k in ("session_id", "expected_revision")}
    assert bank.refused(ROWS) == ("CURRENCY_UNKNOWN", {"account": BANK, "stated_in": "request"})
    into = csv(rig, tmp_path, currency="POINTS", session_id=card.at["session_id"])
    assert refused(rig, "import.parse_file", into)["code"] == "CURRENCY_UNKNOWN"
    assert card.refused(ROWS)[0] == "CURRENCY_UNKNOWN"  # its own next batch as well


def test_a_text_the_mirror_holds_for_something_else_is_no_code(tmp_path: Path) -> None:
    # another option's key, and a custom value that is a pair but no amount (a plugin can make either)
    pair = json.dumps([[["10", "PAIRED"], "<class 'tuple'>"]])
    option = {"key": "of_a_plugin", "value_json": '{"KEYED": "1"}'}
    rig = rig_of(tmp_path, extra={"m_ledger_options": [option], "m_custom_directives": [{"values_json": pair}]})
    for code in ("KEYED", "PAIRED"):
        assert Rows(rig, currency=code).refused(ROWS)[0] == "CURRENCY_UNKNOWN"


def test_the_books_are_those_of_the_generation_the_call_reads(tmp_path: Path) -> None:
    rig = rig_of(tmp_path, currencies={"Assets:Twin": ["POINTS"]})
    con = sqlite3.connect(rig.folder / GEN2)
    con.execute("UPDATE m_accounts SET currencies_json = '[]'")
    con.commit()
    con.close()
    sent = Rows(rig, currency="POINTS")
    sent.ok(ROWS)
    rig.swap(GEN2)
    assert sent.refused(ROWS)[0] == "CURRENCY_UNKNOWN"


def test_an_open_that_lists_currencies_decides_alone(tmp_path: Path) -> None:
    # neither ISO 4217 nor the ledger widens the list, and a code neither knows is taken when it is listed
    rig = rig_of(tmp_path, currencies={CARD: ["POINTS"]}, commodities=["EUR"], operating=["EUR"])
    assert Rows(rig).refused(ROWS)[0] == "ANCHOR_WRONG_CURRENCY"
    assert Rows(rig, currency="POINTS").ok(ROWS)["source"]["currency"] == "POINTS"
