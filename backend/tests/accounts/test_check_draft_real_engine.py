"""`reconcile.check_draft` against Beancount's own verdicts (S2009; Full weight: money; INV-02; A-accounts Finance
meaning 8, UX-D7, BL-2002).

The oracle: the checks the read prepared, each written as the read says the save writes it (`typed.written`), and a
check at the read's own ledger figure (what "Use it" copies), appended to a copy of the ledger that the real engine
then loads. Beancount's verdict on each (`accounts.get`'s `passes`, the mirror's `passed`) must be the one the design
states for the case (Finance meaning 8, written by hand beside each case), and every "Use it" check must pass: so the
ledger's figure is Beancount's balance at the end of that day and the written scale is the save's. One small synthetic
ledger (INV-23): a pending line, a sub-account under a parent, a number below the cent, a ledger that writes CHF whole
(RF2-5's `291.5`), units of a fund, and a day before and after a posting. The read computes no verdict of its
own (owner, 2027-01-02: "1: No verdict before Save").
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.domain.errors import DomainError
from tests.ops.operations_real_engine_support import LINEAGE
from tests.transactions.totals_oracle_support import call, running

pytestmark = [
    pytest.mark.needs_process_control,  # the real engine, through an EngineClient the container holds
    pytest.mark.op("reconcile.check_draft"),
    pytest.mark.cap("CAP-ACCT-ASSERTIONS"),
    pytest.mark.inv("INV-02"),
]

LEDGER = (
    """option "operating_currency" "EUR"

2026-01-01 open Assets:Bank EUR
2026-01-01 open Assets:Bank:Sub EUR
2026-01-01 open Assets:Swiss CHF
2026-01-01 open Assets:Broker
2026-01-01 open Equity:Opening
2026-01-01 open Expenses:Food

2026-11-01 * "Employer" "pay"
  Assets:Bank  6900.00 EUR
  Equity:Opening
2026-11-10 * "Bank" "interest"
  Assets:Bank:Sub  0.004 EUR
  Equity:Opening
2026-11-29 ! "City Gym" "fees"
  Assets:Bank  -45.00 EUR
  Expenses:Food
2026-12-03 * "Employer" "bonus"
  Assets:Bank  100.00 EUR
  Equity:Opening
2026-11-02 * "Broker" "buy"
  Assets:Broker  3 VTI {100.00 EUR}
  Equity:Opening
"""
    + "".join(f'2026-10-{d:02d} * "Swiss" "whole"\n  Assets:Swiss  1 CHF\n  Equity:Opening\n' for d in range(1, 11))
    + '2026-11-05 * "Swiss" "cents"\n  Assets:Swiss  281.58 CHF\n  Equity:Opening\n'
)

CASES: list[tuple[str, str, str, str]] = [  # (account, day_end, number typed, commodity); EXPECTED below
    ("Assets:Bank", "2026-11-30", "6855.004", "EUR"),  # the ledger itself, below the cent
    ("Assets:Bank", "2026-11-30", "6855", "EUR"),  # written 6855.00: 0.004 off, within 0.010
    ("Assets:Bank", "2026-11-30", "6855.01", "EUR"),  # 0.006 off
    ("Assets:Bank", "2026-11-30", "6855.015", "EUR"),  # tolerance 0.001: 0.011 off fails
    ("Assets:Bank", "2026-11-30", "6855.02", "EUR"),  # 0.016 off
    ("Assets:Bank", "2026-11-30", "6900", "EUR"),  # the pending line left out: 45 off
    ("Assets:Bank", "2026-11-28", "6900.00", "EUR"),  # before the pending line
    ("Assets:Bank", "2026-12-02", "6855.5", "EUR"),  # written 6855.50
    ("Assets:Bank", "2026-12-03", "6955.00", "EUR"),  # the bonus counted on its own day
    ("Assets:Bank:Sub", "2026-11-09", "0", "EUR"),  # the day before its first line
    ("Assets:Bank:Sub", "2026-11-10", "0.00", "EUR"),  # 0.004 off, within 0.010
    ("Assets:Swiss", "2026-11-30", "291.5", "CHF"),  # RF2-5: written 291.50, 0.08 off, fails
    ("Assets:Swiss", "2026-11-29", "291.58", "CHF"),
    ("Assets:Swiss", "2026-11-28", "292", "CHF"),  # written 292.00
    ("Assets:Broker", "2026-11-30", "3", "VTI"),
    ("Assets:Broker", "2026-11-29", "2.95", "VTI"),  # tolerance 0.01: 0.05 off fails
    ("Assets:Broker", "2026-11-28", "3.0", "VTI"),  # tolerance 0.1
]


def day_after(day: str) -> str:
    from datetime import date, timedelta

    return (date.fromisoformat(day) + timedelta(days=1)).isoformat()


def workspace(root: Path, text: str) -> Path:
    books = root / "Books"
    books.mkdir()
    (books / "main.beancount").write_text(text, encoding="utf-8")
    (books / ".finzytrack").mkdir()
    (books / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}'
    )
    return books


@pytest.fixture(scope="module")
def judged(tmp_path_factory: pytest.TempPathFactory) -> list[tuple[tuple[str, str, str, str], Any]]:
    root = tmp_path_factory.mktemp("draft")
    with running(workspace(root, LEDGER), root) as user:
        answers = [
            (
                case,
                call(
                    user,
                    "reconcile.check_draft",
                    {"account": case[0], "day_end": case[1], "amounts": [{"number": case[2], "commodity": case[3]}]},
                ).data,
            )
            for case in CASES
        ]
    return answers


def typed(answer: Any, commodity: str) -> Any:
    [f] = [f for f in answer.fields if f.commodity == commodity]
    return f


EXPECTED = [True, True, True, False, False, False, True, False, True, True, True, False, True, False, True, False, True]
"""Beancount's verdict on each case as Finance meaning 8 states it (the check as written, its tolerance)."""


def test_each_written_check_gets_the_verdict_the_design_states_and_use_it_passes(
    judged: list[tuple[tuple[str, str, str, str], Any]], tmp_path: Path
) -> None:
    lines: list[str] = []
    for (name, day, _, commodity), answer in judged:
        f = typed(answer, commodity)
        assert f.typed is not None
        lines.append(f"{day_after(day)} balance {name}  {f.typed.written} {commodity}\n")
        lines.append(f"{day_after(day)} balance {name}  {f.ledger} {commodity}\n")  # what Use it copies
    with running(workspace(tmp_path, LEDGER + "\n" + "".join(dict.fromkeys(lines))), tmp_path) as user:
        for ((name, day, number, commodity), answer), expected in zip(judged, EXPECTED, strict=True):
            f = typed(answer, commodity)
            checks = call(user, "accounts.get", {"account": name, "limit": 100}).data.checks.items
            verdicts = {(c.day_end, c.commodity, c.amount): c.passes for c in checks}
            assert verdicts[(day, commodity, f.typed.written)] is expected, (name, day, number, f.typed.written)
            assert verdicts[(day, commodity, f.ledger)] is True, (name, day, f.ledger)


def test_the_answers_pin_the_cases_figures(judged: list[tuple[tuple[str, str, str, str], Any]]) -> None:
    """The figures the cases' comments rely on."""
    got = [(typed(a, c[3]).ledger, typed(a, c[3]).typed.written) for c, a in judged]
    assert got[:4] == [("6855.004", "6855.004"), ("6855.004", "6855.00"), ("6855.004", "6855.01"),
                       ("6855.004", "6855.015")]  # fmt: skip
    assert got[11] == ("291.58", "291.50")
    assert got[16] == ("3", "3.0")
    assert typed(judged[0][1], "EUR").pending_count == 1


# ---- fix round 1, RTF-2: a commodity the account's own `open` does not allow (the finance red team's ledger3) ----

LEDGER3 = """option "operating_currency" "EUR"
2026-01-01 open Assets:P EUR
2026-01-01 open Assets:P:Sub USD
2026-01-01 open Assets:Solo EUR
2026-01-01 open Equity:O
2026-11-01 * "x"
  Assets:P:Sub  10 USD
  Equity:O
2026-11-01 * "x"
  Assets:Solo  10 EUR
  Equity:O
"""


def test_a_commodity_beancount_refuses_on_the_account_is_never_offered(tmp_path: Path) -> None:
    """Beancount refuses a balance of USD on Assets:P, whose `open` allows only EUR ("Invalid currency"), though a
    sub-account holds 10 USD: the read offers EUR only and refuses a typed USD or GBP at its field."""
    with running(workspace(tmp_path, LEDGER3), tmp_path) as user:
        answer = call(user, "reconcile.check_draft", {"account": "Assets:P", "day_end": "2026-11-30"}).data
        assert [(f.commodity, f.ledger) for f in answer.fields] == [("EUR", "0")]
        for account, code in (("Assets:P", "USD"), ("Assets:Solo", "GBP")):
            amounts = [{"number": "10", "commodity": code}]
            with pytest.raises(DomainError) as refused:
                call(user, "reconcile.check_draft", {"account": account, "day_end": "2026-11-30", "amounts": amounts})
            assert refused.value.code == "VALIDATION_FAILED"
            assert [(i.path, i.message) for i in refused.value.issues] == [
                ("/amounts/0/commodity", "This account's open line allows only EUR.")
            ]
        # the oracle: Beancount's own answer to the check the read no longer offers
        kept = call(
            user,
            "reconcile.propose_check",
            {"account": "Assets:P", "day_end": "2026-11-30", "amounts": [{"number": "10", "commodity": "USD"}]},
        ).data
        assert [e.message for e in kept.new_errors if e.type == "BalanceError"] == [
            "Invalid currency 'USD' for Balance directive: "
        ]
