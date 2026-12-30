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


LISTED = """\
2020-01-01 commodity VOO
2020-01-01 open Assets:Harbor
  institution: "Harbor"
2020-01-01 open Assets:Harbor:Brokerage
2020-01-01 open Assets:Harbor:Cash USD
  cash-position: USD
2020-01-01 open Assets:Harbor:Settlement USD
2020-01-01 open Assets:Harbor:Everyday USD
  account-type: "checking"
2020-01-01 open Assets:Kaveri
  institution: "Kaveri"
  cash-position: "USD SPAXX"
2020-01-01 open Assets:Kaveri:Other
2020-01-01 open Assets:Kaveri:Second EUR
2020-01-01 open Assets:Kaveri:Saver USD
  account-type: "savings"
2020-01-01 open Assets:Bank USD
  institution: "Bank"
2024-01-02 * "Harbor"
  Assets:Harbor:Brokerage  1 VOO
  Assets:Harbor:Cash  10 USD
  Assets:Harbor:Settlement  5000 USD
  Assets:Harbor:Everyday  40 USD
  Equity:Opening  -1 VOO
  Equity:Opening  -5050 USD
2024-01-02 * "Kaveri"
  Assets:Kaveri  70 SPAXX
  Assets:Kaveri:Other  900 USD
  Assets:Kaveri:Second  3 EUR
  Assets:Kaveri:Saver  50 USD
  Assets:Bank  60 USD
  Equity:Opening  -70 SPAXX
  Equity:Opening  -1010 USD
  Equity:Opening  -3 EUR
2024-02-01 * "sold"
  Assets:Harbor:Brokerage  -1 VOO
  Equity:Opening
2024-03-01 close Assets:Harbor:Brokerage
"""


def test_all_money_not_counted_at_every_institution_listed_is_named(tmp_path: Path) -> None:
    """R3-1; owner, 2026-12-30: "All unmarked money at any institution shown there, except accounts you've marked as
    checking or savings (recommended)". Must-not-pass: Harbor's 5,000 USD and Kaveri's 900 USD missing with nothing
    said, both institutions being listed only through a marked cash account."""
    books = tmp_path / "source"
    books.mkdir()
    (books / "main.beancount").write_text(HEAD + LISTED, encoding="utf-8")
    with running(workspace(tmp_path, books, "main.beancount"), tmp_path) as user:
        answers: list[dict[str, Any]] = [
            call(user, "investments.holdings", {"as_of": "2024-12-31", "group_by": by}).model_dump(mode="json")["data"]
            for by in ("institution", "kind")
        ]
    assert [s["institution"]["name"] for s in answers[0]["sections"]] == ["Harbor", "Kaveri"]
    for data in answers:
        cash = [(c["institution"], c["commodity"], c["units"]) for s in data["sections"] for c in s["cash"]]
        assert cash == [("Harbor", "USD", "10"), ("Kaveri", "SPAXX", "70")]
        # not the accounts typed checking or savings, nor the money of an institution that is not listed
        assert [(c["account"], c["institution"], c["commodities"]) for c in data["cash_not_marked"]] == [
            ("Assets:Harbor:Settlement", "Harbor", ["USD"]),
            ("Assets:Kaveri:Other", "Kaveri", ["USD"]),
            ("Assets:Kaveri:Second", "Kaveri", ["EUR"]),
        ]
