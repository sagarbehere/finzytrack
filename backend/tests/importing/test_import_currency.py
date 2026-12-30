"""Which currency an import takes (`app.importing.operations._check_anchor`; A-import B.2; CAP-IMP-ANCHOR-CHECK; S1520,
BL-1564), over the HTTP edge and through MCP, with a real session store and a synthetic mirror (INV-23).

Spec (the owner, 2026-12-30: "Only codes already in your books or on the official ISO currency list (recommended):
anything else is refused straight away. An unusual code, such as reward points, would have to be in your books first."):
an account whose `open` lists currencies takes those; one that lists none takes a code that is exactly one of the
ledger's (its commodities, its operating currencies) or a country's money in ISO 4217, and no other text. The rule is
one for every way a currency reaches an import: the caller's, the parsing rule's and the file's own. A refusal says
where the code was stated and what to do, never the code, and stages nothing.

Must not pass: `eur`, or `EUR` with anything around or in it; a code that only the staged import has; the code in the
refusal; a refused call that leaves a file.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.api.support import body
from tests.importing.ofx_files import trn
from tests.importing.parse_file_support import ACCOUNTS, LEDGER, META, ofx, write
from tests.importing.session_support import SessionRig, uid
from tests.importing.stage_rows_support import CARD, Rows, row
from tests.mcp.support import data_of, error_of
from tests.transactions.support import K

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


def test_a_rules_text_that_utf_8_cannot_write_is_no_code(tmp_path: Path) -> None:
    rig = rig_of(tmp_path)
    told = refused(rig, "import.parse_file", csv(rig, tmp_path, rules="EU\ud800"))
    assert (told["code"], told["details"]["stated_in"]) == ("CURRENCY_UNKNOWN", "rule")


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


# --- taken ------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("code", ["EUR", "DEM", "XAF"])  # current, withdrawn, one several countries share
def test_a_countrys_money_in_iso_4217_is_taken_though_the_ledger_has_none(tmp_path: Path, code: str) -> None:
    rig = rig_of(tmp_path)
    sent = Rows(rig, currency=code)
    assert sent.ok(ROWS)["source"]["currency"] == code
    into = csv(rig, tmp_path, rules=code, session_id=sent.at["session_id"])
    assert rig.ok("import.parse_file", into)["source"]["currency"] == code


@pytest.mark.parametrize("code", ["XAU", "XDR"])
def test_a_code_of_iso_4217_that_is_no_countrys_money_must_be_in_the_ledger(tmp_path: Path, code: str) -> None:
    # the list is the mirror's own of money (`app.domain.cash_codes`): metals, funds and units of account are not in it
    without, having = (tmp_path / name for name in ("without", "having"))
    without.mkdir()
    having.mkdir()
    assert Rows(rig_of(without), currency=code).refused(ROWS)[0] == "CURRENCY_UNKNOWN"
    assert Rows(rig_of(having, commodities=[code]), currency=code).ok(ROWS)["source"]["currency"] == code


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


def test_a_code_only_the_staged_import_has_is_not_in_the_books(tmp_path: Path) -> None:
    rig = rig_of(tmp_path, currencies={CARD: ["POINTS"]})
    card = Rows(rig)
    card.facts["currency"] = "POINTS"
    card.ok(ROWS)  # the card's own `open` lists it
    bank = Rows(rig, BANK, currency="POINTS")
    bank.at = {k: card.at[k] for k in ("session_id", "expected_revision")}
    assert bank.refused(ROWS) == ("CURRENCY_UNKNOWN", {"account": BANK, "stated_in": "request"})
    into = csv(rig, tmp_path, currency="POINTS", session_id=card.at["session_id"])
    assert refused(rig, "import.parse_file", into)["code"] == "CURRENCY_UNKNOWN"


def test_an_open_that_lists_currencies_decides_alone(tmp_path: Path) -> None:
    # neither ISO 4217 nor the ledger widens the list, and a code neither knows is taken when it is listed
    rig = rig_of(tmp_path, currencies={CARD: ["POINTS"]}, commodities=["EUR"], operating=["EUR"])
    assert Rows(rig).refused(ROWS)[0] == "ANCHOR_WRONG_CURRENCY"
    assert Rows(rig, currency="POINTS").ok(ROWS)["source"]["currency"] == "POINTS"


def test_a_later_batch_is_held_to_the_rule_as_well(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # an import staged by an earlier build can hold `eur`; its statement takes no more rows
    from app.importing import operations

    rig = rig_of(tmp_path)
    sent = Rows(rig, currency="eur")
    with monkeypatch.context() as m:
        m.setattr(operations, "CASH", frozenset({"eur"}))
        sent.ok(ROWS)
    assert sent.refused(ROWS)[0] == "CURRENCY_UNKNOWN"
