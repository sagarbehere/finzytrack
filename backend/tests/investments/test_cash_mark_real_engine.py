"""Investment cash by its mark, over a mirror the real engine builds (S3003 fix round 2, R2-1, R2-2, R2-4; I-investments
§1 "An institution's cash account"; owner, 2026-12-30; INV-02, INV-15).

The marks as a ledger writes them (a bare code, a text, a list, a boolean, no value), read through Beancount and the
mirror; each expected amount is Beancount's own sum of the account's postings, worked out by hand beside it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.investments.lots_oracle_support import workspace
from tests.transactions.totals_oracle_support import call, running

pytestmark = [
    pytest.mark.needs_process_control,  # the real engine, through an EngineClient the container holds
    pytest.mark.op("investments.holdings"),
    pytest.mark.cap("CAP-INV-HOLDINGS-VIEW"),
    pytest.mark.inv("INV-02"),
    pytest.mark.inv("INV-15"),
]

HEAD = """\
option "operating_currency" "USD"
2020-01-01 commodity USD
2020-01-01 commodity EUR
2020-01-01 open Equity:Opening
"""
# one broker each: 2 VOO, 110.50 - 10.25 = 100.25 USD, 7 EUR and 70 SPAXX in one account, marked as named
BROKER = """\
2020-01-01 open Assets:{name}
  institution: "{name}"{mark}
2024-01-02 * "in"
  Assets:{name}  2 VOO {{10.00 USD}}
  Assets:{name}  110.50 USD
  Assets:{name}  7 EUR
  Assets:{name}  70 SPAXX
  Equity:Opening  -130.50 USD
  Equity:Opening  -7 EUR
  Equity:Opening  -70 SPAXX
2024-01-03 * "out"
  Assets:{name}  -10.25 USD
  Equity:Opening
"""
USD, EUR, SPAXX = ("USD", "100.25"), ("EUR", "7"), ("SPAXX", "70")
CASES: dict[str, tuple[str | None, list[tuple[str, str]], list[str]]] = {
    "Unmarked": (None, [], ["EUR", "USD"]),
    "Bare": ("USD", [USD], ["EUR"]),
    "Text": ('"USD"', [USD], ["EUR"]),
    "Many": ('"USD SPAXX EUR"', [EUR, SPAXX, USD], []),
    "Fund": ("SPAXX", [SPAXX], ["EUR", "USD"]),
    "False": ("FALSE", [], ["EUR", "USD"]),
    "True": ("TRUE", [], ["EUR", "USD"]),
    "Word": ('"no"', [], ["EUR", "USD"]),
    "Empty": ("", [], ["EUR", "USD"]),
    "Amount": ("1 USD", [], ["EUR", "USD"]),
}


def test_the_marks_a_ledger_writes(tmp_path: Path) -> None:
    books = tmp_path / "source"
    books.mkdir()
    text = HEAD + "".join(
        BROKER.format(name=name, mark="" if mark is None else f"\n  cash-position: {mark}")
        for name, (mark, _, _) in CASES.items()
    )
    (books / "main.beancount").write_text(text, encoding="utf-8")
    with running(workspace(tmp_path, books, "main.beancount"), tmp_path) as user:
        data: dict[str, Any] = call(user, "investments.holdings", {"as_of": "2024-12-31"}).model_dump(mode="json")[
            "data"
        ]
    sections = {s["institution"]["name"]: s for s in data["sections"]}
    left = {c["institution"]: (c["account"], c["commodities"]) for c in data["cash_not_marked"]}
    for name, (_, cash, not_marked) in CASES.items():
        section = sections[name]
        assert [(c["commodity"], c["units"]) for c in section["cash"]] == cash, name
        funds = {"VOO", "SPAXX"} - {code for code, _ in cash}
        assert {h["commodity"] for h in section["holdings"]} == funds, name
        assert left.get(name) == ((f"Assets:{name}", not_marked) if not_marked else None), name
