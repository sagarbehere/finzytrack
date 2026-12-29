"""`reconcile.status` on a mirror the real engine builds (S0328; A-accounts RC1, Finance meaning 7 and 10).

The synthetic suite (`test_reconcile_status.py`) writes rows as the build writes them; this file checks them against
the build, on one small synthetic ledger (INV-23): Finance meaning 10's worked example (a passing check, then a failing
one Beancount reports off by -157.00), a padded opening check (MR5-1: it counts), a brokerage whose units have no check
(MR3-4), a parent's check over its sub-accounts, and a pending line after the reconciled day. Every verdict is the
built mirror's `passed`, Beancount's own (T8).
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from app import main
from app.domain.errors import DomainError
from app.platform.errors import ErrorCode
from tests.ops.operations_real_engine_support import LINEAGE
from tests.transactions.totals_oracle_support import call, running

pytestmark = [
    pytest.mark.needs_process_control,  # the real engine, through an EngineClient the container holds
    pytest.mark.op("reconcile.status"),
    pytest.mark.cap("CAP-RECON-THROUGH"),
    pytest.mark.inv("INV-02"),
]

LEDGER = """option "operating_currency" "EUR"

2020-01-01 open Assets:Bank:Checking EUR
2020-01-01 open Assets:Bank:Savings EUR
2020-01-01 open Assets:Cash EUR
2020-01-01 open Assets:Broker
2020-01-01 open Equity:Opening
2020-01-01 open Income:Salary
2020-01-01 open Expenses:Food

2026-09-30 pad Assets:Cash Equity:Opening
2026-10-01 balance Assets:Cash 12.00 EUR

2026-10-01 * "Opening"
  Assets:Bank:Checking  5000.00 EUR
  Assets:Bank:Savings  100.00 EUR
  Equity:Opening

2026-10-05 * "Broker"
  Assets:Broker  40.00 USD
  Assets:Broker  10 VTI
  Equity:Opening  -40.00 USD
  Equity:Opening  -10 VTI

2026-11-01 balance Assets:Bank:Checking 5000.00 EUR
2026-11-01 balance Assets:Bank 5100.00 EUR
2026-11-01 balance Assets:Broker 40.00 USD

2026-11-03 * "Employer" "Salary"
  Assets:Bank:Checking  3200.00 EUR
  Income:Salary
2026-11-05 * "Landlord" "Rent"
  Assets:Bank:Checking  -1200.00 EUR
  Expenses:Food
2026-11-08 * "Corner Bakery"
  Assets:Bank:Checking  -38.00 EUR
  Expenses:Food
2026-11-14 * "Market Hall"
  Assets:Bank:Checking  -30.00 EUR
  Expenses:Food
2026-11-14 * "Market Hall"
  Assets:Bank:Checking  -30.00 EUR
  Expenses:Food
2026-11-27 * "Coffee"
  Assets:Bank:Checking  -22.00 EUR
  Expenses:Food
2026-11-29 ! "City Gym"
  Assets:Bank:Checking  -45.00 EUR
  Expenses:Food

2026-12-01 balance Assets:Bank:Checking 6992.00 EUR
"""


@pytest.fixture(scope="module")
def user(tmp_path_factory: pytest.TempPathFactory) -> Iterator[main.UserContainer]:
    root = tmp_path_factory.mktemp("reconcile")
    books = root / "Books"
    books.mkdir()
    (books / "main.beancount").write_text(LEDGER, encoding="utf-8")
    (books / ".finzytrack").mkdir()
    (books / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}'
    )
    with running(books, root) as container:
        yield container


def test_the_built_mirror_gives_every_mark(user: main.UserContainer) -> None:
    page = call(user, "reconcile.status", {"as_of": "2026-11-30"}).data
    marks = {a.account: a for a in page.items}
    assert list(marks) == ["Assets:Bank", "Assets:Bank:Checking", "Assets:Broker", "Assets:Cash"]

    (eur,) = marks["Assets:Bank:Checking"].commodities
    assert marks["Assets:Bank:Checking"].state == "fails"
    assert (eur.state, eur.reconciled_through, eur.older_failing) == ("fails", "2026-10-31", 0)
    assert eur.through_check is not None
    assert (eur.through_check.amount, eur.through_check.pad) == ("5000.00", None)
    assert eur.newest_failing is not None
    failing = eur.newest_failing
    assert (failing.day_end, failing.expected, failing.off_by) == ("2026-11-30", "6992.00", "-157.00")
    assert failing.target is not None
    assert (eur.transactions_since, eur.pending_after_through) == (7, 1)

    (bank,) = marks["Assets:Bank"].commodities
    # Beancount's subtree rule (owner, 2026-12-14): Checking's failing check fails its parent too
    assert (marks["Assets:Bank"].state, bank.reconciled_through, bank.transactions_since, bank.failing_below) == (
        "fails",
        "2026-10-31",
        7,
        1,
    )

    broker = marks["Assets:Broker"]
    assert broker.state == "not_reconciled"
    assert [(c.commodity, c.state) for c in broker.commodities] == [("USD", "reconciled"), ("VTI", "never_checked")]

    (cash,) = marks["Assets:Cash"].commodities
    assert (marks["Assets:Cash"].state, cash.reconciled_through) == ("reconciled", "2026-09-30")
    assert cash.through_check is not None
    assert cash.through_check.pad is not None
    assert (cash.through_check.pad.source, cash.through_check.pad.units) == ("Equity:Opening", "12.00")


def test_before_the_failing_check_the_account_reads_reconciled(user: main.UserContainer) -> None:
    page = call(user, "reconcile.status", {"account": "Assets:Bank", "subtree": True, "as_of": "2026-11-29"}).data
    assert [(a.account, a.state) for a in page.items] == [
        ("Assets:Bank", "reconciled"),
        ("Assets:Bank:Checking", "reconciled"),
    ]


# Fix round 1 (S0328): the red team's and the verifier's cases on the built mirror (RF-1, RF-2, RF-8, V-2).
EDGES = """option "operating_currency" "EUR"

2020-01-01 open Assets:Multi
2020-01-01 open Assets:Tol EUR
2020-01-01 open Assets:PadMulti
2020-01-01 open Assets:PadZero EUR
2020-01-01 open Assets:PadBank EUR
2020-01-01 open Assets:BrokerA
2020-01-01 open Assets:BrokerA:VTI VTI
2020-01-01 open Assets:BrokerB
2020-01-01 open Assets:BrokerB:VTI VTI
2020-01-01 open Assets:BrokerC
2020-01-01 open Assets:BrokerC:VTI VTI
2020-01-01 open Assets:BrokerC:VOO VOO
2020-01-01 open Equity:Opening
2020-01-01 open Expenses:Food

2026-10-01 * "multi"
  Assets:Multi  100.00 EUR
  Assets:Multi  50.00 USD
  Equity:Opening  -100.00 EUR
  Equity:Opening  -50.00 USD
2026-11-01 balance Assets:Multi 100.00 EUR
2026-11-01 balance Assets:Multi 60.00 USD

2026-10-01 * "tol"
  Assets:Tol  100.30 EUR
  Equity:Opening
2026-11-01 balance Assets:Tol 100.00 ~ 0.50 EUR
2026-11-02 balance Assets:Tol 100 EUR

2026-09-30 pad Assets:PadMulti Equity:Opening
2026-10-01 balance Assets:PadMulti 12.00 EUR
2026-10-01 balance Assets:PadMulti 5.00 USD

2026-09-01 * "pz"
  Assets:PadZero  7.00 EUR
  Equity:Opening
2026-09-30 pad Assets:PadZero Equity:Opening
2026-10-01 balance Assets:PadZero 7.00 EUR

2026-10-01 * "o"
  Assets:PadBank  100.00 EUR
  Equity:Opening
2026-10-02 balance Assets:PadBank 100.00 EUR
2026-10-15 pad Assets:PadBank Equity:Opening
2026-12-01 balance Assets:PadBank 130.00 EUR

2026-10-05 * "buy"
  Assets:BrokerA  40.00 USD
  Assets:BrokerA:VTI  10 VTI
  Assets:BrokerB  40.00 USD
  Assets:BrokerB:VTI  10 VTI
  Assets:BrokerC  40.00 USD
  Assets:BrokerC:VTI  10 VTI
  Assets:BrokerC:VOO  5 VOO
  Equity:Opening  -120.00 USD
  Equity:Opening  -20 VTI
  Equity:Opening  -10 VTI
  Equity:Opening  -5 VOO
2026-11-01 balance Assets:BrokerA 40.00 USD
2026-11-01 balance Assets:BrokerA:VTI 10 VTI
2026-11-01 balance Assets:BrokerB 40.00 USD
2026-11-01 balance Assets:BrokerB:VTI 12 VTI
2026-11-01 balance Assets:BrokerC 40.00 USD
2026-11-01 balance Assets:BrokerC:VOO 5 VOO

2020-01-01 open Assets:BrokerD
2020-01-01 open Assets:BrokerD:Joint
2020-01-01 open Assets:BrokerD:Joint:Alice VTI
2020-01-01 open Assets:BrokerD:Joint:Bob VTI
2020-01-01 open Assets:BrokerE
2020-01-01 open Assets:BrokerE:A VTI
2020-01-01 open Assets:BrokerE:Old VTI

2020-06-01 * "cash"
  Assets:BrokerD  40.00 USD
  Assets:BrokerE  40.00 USD
  Equity:Opening  -80.00 USD
2020-12-01 * "buy"
  Assets:BrokerD:Joint:Alice  6 VTI
  Assets:BrokerE:Old  5 VTI
  Equity:Opening  -11 VTI
2021-01-01 balance Assets:BrokerD:Joint:Alice 6 VTI
2021-01-01 balance Assets:BrokerE:Old 5 VTI
2022-02-01 * "trade"
  Assets:BrokerD:Joint:Alice  1 VTI
  Assets:BrokerE:Old  -5 VTI
  Equity:Opening  4 VTI
2024-05-01 * "buy"
  Assets:BrokerD:Joint:Alice  -1 VTI
  Assets:BrokerD:Joint:Bob  4 VTI
  Assets:BrokerE:A  10 VTI
  Equity:Opening  -13 VTI
2026-11-01 balance Assets:BrokerD 40.00 USD
2026-11-01 balance Assets:BrokerE 40.00 USD
2026-11-01 balance Assets:BrokerD:Joint 10 VTI
2026-11-01 balance Assets:BrokerE:A 10 VTI

2020-01-01 open Assets:BrokerH
2020-01-01 open Assets:BrokerH:A VTI
2020-01-01 open Assets:BrokerJ
2020-01-01 open Assets:BrokerJ:A VTI

2020-06-01 * "cash"
  Assets:BrokerH  40.00 USD
  Assets:BrokerJ  40.00 USD
  Equity:Opening  -80.00 USD
2020-12-01 * "buy"
  Assets:BrokerH:A  10 VTI
  Assets:BrokerJ:A  10 VTI
  Assets:BrokerJ:Typo  3 VTI
  Equity:Opening  -23 VTI
2020-02-01 balance Assets:BrokerH:Typo 0 VTI
2026-11-01 balance Assets:BrokerH 40.00 USD
2026-11-01 balance Assets:BrokerH:A 10 VTI
2026-11-01 balance Assets:BrokerJ 40.00 USD
2026-11-01 balance Assets:BrokerJ:A 10 VTI

2020-01-01 open Assets:BrokerK
2020-01-01 open Assets:BrokerK:A VTI
2020-06-01 * "cashK"
  Assets:BrokerK  40.00 USD
  Equity:Opening  -40.00 USD
2020-12-01 * "buyK"
  Assets:BrokerK:A  10 VTI
  Assets:BrokerK:Typo  5 VTI
  Equity:Opening  -15 VTI
2021-01-01 balance Assets:BrokerK:Typo 5 VTI
2022-02-01 * "sellK"
  Assets:BrokerK:Typo  -5 VTI
  Equity:Opening  5 VTI
2026-11-01 balance Assets:BrokerK 40.00 USD
2026-11-01 balance Assets:BrokerK:A 10 VTI

2020-01-01 open Assets:BrokerL
2020-01-01 open Assets:BrokerL:X VTI
2020-01-01 open Assets:BrokerL:Y VTI
2020-01-01 open Assets:BrokerM
2020-01-01 open Assets:BrokerM:X VTI
2020-01-01 open Assets:BrokerM:Old2 VTI
2020-01-01 open Assets:BrokerN
2020-01-01 open Assets:BrokerN:A VTI
2020-01-01 open Assets:BrokerN:Old VTI
2020-06-01 * "cashLMN"
  Assets:BrokerL  40.00 USD
  Assets:BrokerM  40.00 USD
  Assets:BrokerN  40.00 USD
  Equity:Opening  -120.00 USD
2020-05-01 * "buyM"
  Assets:BrokerM:X  10 VTI
  Assets:BrokerM:Old2  5 VTI
  Equity:Opening  -15 VTI
2020-12-01 * "buyN"
  Assets:BrokerN:A  10 VTI
  Assets:BrokerN:Old  5 VTI
  Equity:Opening  -15 VTI
2021-01-01 balance Assets:BrokerN:Old 5 VTI
2022-02-01 * "sellN"
  Assets:BrokerN:Old  -5 VTI
  Equity:Opening  5 VTI
2022-02-02 balance Assets:BrokerN:Old 0 VTI
2022-03-01 close Assets:BrokerN:Old
2026-05-01 * "buyL"
  Assets:BrokerL:X  10 VTI
  Assets:BrokerL:Y  5 VTI
  Equity:Opening  -15 VTI
2026-06-01 balance Assets:BrokerL:X 10 VTI
2026-11-01 balance Assets:BrokerL 40.00 USD
2026-11-01 balance Assets:BrokerM 40.00 USD
2026-11-01 balance Assets:BrokerN 40.00 USD
2026-12-01 balance Assets:BrokerL:Y 5 VTI
2026-12-01 balance Assets:BrokerM:X 10 VTI
2026-12-01 balance Assets:BrokerN:A 10 VTI
2026-12-05 * "L: Y buys"
  Assets:BrokerL:Y  3 VTI
  Equity:Opening  -3 VTI
2026-12-05 * "M: Old2 sells all"
  Assets:BrokerM:Old2  -5 VTI
  Equity:Opening  5 VTI
2026-12-06 ! "L: Y buys, pending"
  Assets:BrokerL:Y  2 VTI
  Equity:Opening  -2 VTI
2026-12-07 * "L: Y sells"
  Assets:BrokerL:Y  -4 VTI
  Equity:Opening  4 VTI

2020-01-01 open Assets:BrokerP
2020-01-01 open Assets:BrokerP:A VTI
2020-01-01 open Assets:BrokerP:Old VTI
2020-01-01 open Assets:BrokerQ
2020-01-01 open Assets:BrokerQ:A VTI
2020-01-01 open Assets:BrokerQ:Old
2020-01-01 open Assets:BrokerQ:Old:Sub VTI
2020-01-01 open Assets:BrokerR
2020-01-01 open Assets:BrokerR:A VTI
2020-01-01 open Assets:BrokerR:Old VTI
2020-01-01 open Assets:BrokerS
2020-01-01 open Assets:BrokerS:Old1 VTI
2020-01-01 open Assets:BrokerS:Old2 VTI
2020-01-01 open Assets:BrokerS:Z VTI
2020-06-01 * "cashPQRS"
  Assets:BrokerP  40.00 USD
  Assets:BrokerQ  40.00 USD
  Assets:BrokerR  40.00 USD
  Assets:BrokerS  40.00 USD
  Equity:Opening  -160.00 USD
2020-02-01 * "S: Old1 buys"
  Assets:BrokerS:Old1  5 VTI
  Equity:Opening  -5 VTI
2020-06-01 * "S: Old1 sells"
  Assets:BrokerS:Old1  -5 VTI
  Equity:Opening  5 VTI
2020-07-01 balance Assets:BrokerS:Old1 0 VTI
2020-12-01 * "PQR: buy"
  Assets:BrokerP:Old  5 VTI
  Assets:BrokerQ:Old:Sub  5 VTI
  Assets:BrokerR:Old  5 VTI
  Equity:Opening  -15 VTI
2021-01-01 balance Assets:BrokerP:Old 5 VTI
2021-01-01 balance Assets:BrokerQ:Old:Sub 5 VTI
2021-01-01 balance Assets:BrokerR:Old 5 VTI
2021-05-01 * "PQ: sell"
  Assets:BrokerP:Old  -5 VTI
  Assets:BrokerQ:Old:Sub  -5 VTI
  Equity:Opening  10 VTI
2021-06-01 * "PQR: A buys"
  Assets:BrokerP:A  10 VTI
  Assets:BrokerQ:A  10 VTI
  Assets:BrokerR:A  10 VTI
  Equity:Opening  -30 VTI
2021-06-01 balance Assets:BrokerP:Old 0 VTI
2022-01-01 balance Assets:BrokerQ:Old 0 VTI
2022-01-01 * "S: Z buys"
  Assets:BrokerS:Z  3 VTI
  Equity:Opening  -3 VTI
2022-02-01 * "R: Old sells"
  Assets:BrokerR:Old  -5 VTI
  Equity:Opening  5 VTI
2022-02-02 balance Assets:BrokerR:Old 0 VTI
2022-03-01 close Assets:BrokerR:Old
2022-06-01 * "S: Z sells"
  Assets:BrokerS:Z  -3 VTI
  Equity:Opening  3 VTI
2023-01-01 * "S: Old2 buys"
  Assets:BrokerS:Old2  5 VTI
  Equity:Opening  -5 VTI
2024-01-01 * "S: Old2 sells"
  Assets:BrokerS:Old2  -5 VTI
  Equity:Opening  5 VTI
2024-02-01 balance Assets:BrokerS:Old2 0 VTI
2025-01-01 balance Assets:BrokerP:Old 5 VTI
2025-03-01 * "R: A sells"
  Assets:BrokerR:A  -10 VTI
  Equity:Opening  10 VTI
2026-11-01 balance Assets:BrokerP 40.00 USD
2026-11-01 balance Assets:BrokerQ 40.00 USD
2026-11-01 balance Assets:BrokerR 40.00 USD
2026-11-01 balance Assets:BrokerS 40.00 USD
2026-12-01 balance Assets:BrokerP:A 10 VTI
2026-12-01 balance Assets:BrokerQ:A 10 VTI
2026-12-01 balance Assets:BrokerR:A 0 VTI

; S0334 fix round 4 (verifier r4): SameDay1/SameDay2 differ only in the order of two checks of one day on two accounts
; (Sub's failing check written before or after Old's zero check over it); DeepFail: a failing check on Old:Mid, which
; Old's zero check above it settles otherwise; Fallback: a zero check on an unopened name with no line, newer than Old's
2020-01-01 open Assets:SameDay1
2020-01-01 open Assets:SameDay1:A VTI
2020-01-01 open Assets:SameDay1:Old
2020-01-01 open Assets:SameDay1:Old:Sub VTI
2020-01-01 open Assets:SameDay2
2020-01-01 open Assets:SameDay2:A VTI
2020-01-01 open Assets:SameDay2:Old
2020-01-01 open Assets:SameDay2:Old:Sub VTI
2020-01-01 open Assets:DeepFail
2020-01-01 open Assets:DeepFail:A VTI
2020-01-01 open Assets:DeepFail:Old
2020-01-01 open Assets:DeepFail:Old:Mid
2020-01-01 open Assets:DeepFail:Old:Mid:Leaf VTI
2020-01-01 open Assets:Fallback
2020-01-01 open Assets:Fallback:Old VTI
2020-01-01 open Assets:Fallback:Z VTI
2020-06-01 * "cash, fix round 4"
  Assets:SameDay1  40.00 USD
  Assets:SameDay2  40.00 USD
  Assets:DeepFail  40.00 USD
  Assets:Fallback  40.00 USD
  Equity:Opening  -160.00 USD
2020-12-01 * "fix round 4: buy"
  Assets:SameDay1:Old:Sub  5 VTI
  Assets:SameDay2:Old:Sub  5 VTI
  Assets:DeepFail:Old:Mid:Leaf  5 VTI
  Assets:Fallback:Old  5 VTI
  Equity:Opening  -20 VTI
2021-01-01 balance Assets:SameDay1:Old:Sub 5 VTI
2021-01-01 balance Assets:SameDay2:Old:Sub 5 VTI
2021-01-01 balance Assets:DeepFail:Old:Mid:Leaf 5 VTI
2021-05-01 * "fix round 4: sell"
  Assets:SameDay1:Old:Sub  -5 VTI
  Assets:SameDay2:Old:Sub  -5 VTI
  Assets:DeepFail:Old:Mid:Leaf  -5 VTI
  Assets:Fallback:Old  -5 VTI
  Equity:Opening  20 VTI
2021-06-01 * "fix round 4: A buys"
  Assets:SameDay1:A  10 VTI
  Assets:SameDay2:A  10 VTI
  Assets:DeepFail:A  10 VTI
  Equity:Opening  -30 VTI
2021-06-01 balance Assets:Fallback:Old 0 VTI
2022-01-01 balance Assets:SameDay1:Old:Sub 5 VTI
2022-01-01 balance Assets:SameDay1:Old 0 VTI
2022-01-01 balance Assets:SameDay2:Old 0 VTI
2022-01-01 balance Assets:SameDay2:Old:Sub 5 VTI
2022-01-01 balance Assets:DeepFail:Old 0 VTI
2023-01-01 * "Fallback: Z buys"
  Assets:Fallback:Z  3 VTI
  Equity:Opening  -3 VTI
2023-06-01 * "Fallback: Z sells"
  Assets:Fallback:Z  -3 VTI
  Equity:Opening  3 VTI
2024-01-01 balance Assets:DeepFail:Old:Mid 5 VTI
2026-11-01 balance Assets:SameDay1 40.00 USD
2026-11-01 balance Assets:SameDay2 40.00 USD
2026-11-01 balance Assets:DeepFail 40.00 USD
2026-11-01 balance Assets:Fallback 40.00 USD
2026-12-01 balance Assets:SameDay1:A 10 VTI
2026-12-01 balance Assets:SameDay2:A 10 VTI
2026-12-01 balance Assets:DeepFail:A 10 VTI
2026-12-01 balance Assets:Fallback:Typo 0 VTI

2026-10-05 * "ghost spend"
  Assets:Ghost  -20.00 EUR
  Expenses:Food
2026-11-01 balance Assets:Ghost -20.00 EUR
"""


@pytest.fixture(scope="module")
def edges(tmp_path_factory: pytest.TempPathFactory) -> Iterator[main.UserContainer]:
    root = tmp_path_factory.mktemp("reconcile-edges")
    books = root / "Books"
    books.mkdir()
    (books / "main.beancount").write_text(EDGES, encoding="utf-8")
    (books / ".finzytrack").mkdir()
    (books / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}'
    )
    with running(books, root) as container:
        yield container


def edge_marks(user: main.UserContainer, as_of: str) -> dict[str, Any]:
    return {a.account: a for a in call(user, "reconcile.status", {"as_of": as_of, "limit": 100}).data.items}


def test_the_subtree_rule_on_the_built_mirror(edges: main.UserContainer) -> None:
    # RF-1 (owner, 2026-12-14: "For RC1, APply Beancount's own subtree rule"): cash on the parent and VTI on a child
    # with its own passing check: ✓; a failing child check: ✕; a holder with no check on itself or above it: ○
    marks = edge_marks(edges, "2026-11-30")
    a = {c.commodity: c for c in marks["Assets:BrokerA"].commodities}
    assert (marks["Assets:BrokerA"].state, a["VTI"].state, a["VTI"].unchecked_holders) == (
        "reconciled",
        "reconciled",
        0,
    )
    b = {c.commodity: c for c in marks["Assets:BrokerB"].commodities}
    assert (marks["Assets:BrokerB"].state, b["VTI"].state, b["VTI"].failing_below) == ("fails", "fails", 1)
    c = {m.commodity: m for m in marks["Assets:BrokerC"].commodities}
    assert marks["Assets:BrokerC"].state == "not_reconciled"
    assert [(k, m.state, m.unchecked_holders) for k, m in sorted(c.items())] == [
        ("USD", "reconciled", 0),
        ("VOO", "reconciled", 0),
        ("VTI", "never_checked", 1),
    ]


def test_two_commodities_on_one_day_and_an_explicit_tolerance(edges: main.UserContainer) -> None:
    # RF-8: EUR passes and USD fails on one day; `~ 0.50` passes 0.30 off, the integer check the next day fails
    marks = edge_marks(edges, "2026-11-30")
    multi = marks["Assets:Multi"]
    assert (multi.state, [(c.commodity, c.state) for c in multi.commodities]) == (
        "fails",
        [("EUR", "reconciled"), ("USD", "fails")],
    )
    (tol,) = marks["Assets:Tol"].commodities
    assert (tol.state, tol.reconciled_through) == ("fails", "2026-10-31")
    assert tol.newest_failing is not None
    assert (tol.newest_failing.day_end, tol.newest_failing.off_by) == ("2026-11-01", "0.30")
    (before,) = edge_marks(edges, "2026-10-31")["Assets:Tol"].commodities
    assert (before.state, before.reconciled_through) == ("reconciled", "2026-10-31")


def test_a_pad_filling_two_commodities_and_a_pad_that_filled_nothing(edges: main.UserContainer) -> None:
    # RF-8: one pad feeds both checks, each with its own amount; a pad whose check already agreed names no pad
    marks = edge_marks(edges, "2026-11-30")
    pads = {c.commodity: c.through_check.pad for c in marks["Assets:PadMulti"].commodities if c.through_check}
    assert {k: (p.date, p.units) for k, p in pads.items() if p is not None} == {
        "EUR": ("2026-09-30", "12.00"),
        "USD": ("2026-09-30", "5.00"),
    }
    (zero,) = marks["Assets:PadZero"].commodities
    assert zero.state == "reconciled"
    assert zero.through_check is not None
    assert zero.through_check.pad is None


def test_beancounts_padding_is_no_transaction_since(edges: main.UserContainer) -> None:
    # RF-2: the pad of 2026-10-15 makes a padding transaction after the check of 2026-10-02; read before the check it
    # feeds, nothing the user wrote follows the reconciled day
    (eur,) = edge_marks(edges, "2026-11-15")["Assets:PadBank"].commodities
    assert (eur.reconciled_through, eur.transactions_since, eur.pending_after_through) == ("2026-10-01", 0, 0)


@pytest.mark.error_code("ACCOUNT_UNKNOWN")
def test_a_check_on_an_account_no_open_names_is_neither_listed_nor_asked(edges: main.UserContainer) -> None:
    # V-2: Beancount keeps the check (and reports the account unknown); one answer for one name
    assert "Assets:Ghost" not in edge_marks(edges, "2026-11-30")
    with pytest.raises(DomainError) as refused:
        call(edges, "reconcile.status", {"account": "Assets:Ghost"})
    assert refused.value.code == ErrorCode.ACCOUNT_UNKNOWN


def test_a_commodity_covered_below_is_dated_by_its_oldest_part(edges: main.UserContainer) -> None:
    # S0334 (BL-0603; owner, 2026-12-14, option 3): on the built mirror, Alice is covered by her own 2021 check and by
    # Joint's newer one, so BrokerD is dated by Joint's; Old sold out in 2022 and its 2021 check is BrokerE's oldest
    # part, the sale the one transaction since. BrokerA (VTI checked on its sub-account) gets that check's date.
    marks = edge_marks(edges, "2026-11-30")
    d = {c.commodity: c for c in marks["Assets:BrokerD"].commodities}["VTI"]
    assert (d.state, d.reconciled_through, d.through_account, d.transactions_since) == (
        "reconciled",
        "2026-10-31",
        "Assets:BrokerD:Joint",
        0,
    )
    e = {c.commodity: c for c in marks["Assets:BrokerE"].commodities}["VTI"]
    assert (e.state, e.reconciled_through, e.through_account, e.transactions_since) == (
        "reconciled",
        "2020-12-31",
        "Assets:BrokerE:Old",
        1,
    )
    a = {c.commodity: c for c in marks["Assets:BrokerA"].commodities}
    assert (a["VTI"].reconciled_through, a["VTI"].through_account) == ("2026-10-31", "Assets:BrokerA:VTI")
    assert (a["USD"].reconciled_through, a["USD"].through_account) == ("2026-10-31", "Assets:BrokerA")
    alice = {c.commodity: c for c in marks["Assets:BrokerD:Joint:Alice"].commodities}["VTI"]
    assert (alice.reconciled_through, alice.through_account, alice.transactions_since) == (
        "2020-12-31",
        "Assets:BrokerD:Joint:Alice",
        2,
    )


def test_a_check_on_an_unopened_sub_account_dates_nothing_and_its_lines_still_count(edges: main.UserContainer) -> None:
    # S0334 verifier r1 V1-1 on the built mirror (must-not-pass: BrokerH's VTI through 2020-01-31 on BrokerH:Typo, a
    # name Beancount reports unknown and reconcile.status answers ACCOUNT_UNKNOWN for): A's check dates it. Beancount
    # keeps lines on an unopened account and sums them into the parent, so BrokerJ:Typo's 3 VTI, with no check over
    # them, leave BrokerJ's VTI never checked and undated.
    marks = edge_marks(edges, "2026-11-30")
    h = {c.commodity: c for c in marks["Assets:BrokerH"].commodities}["VTI"]
    assert (h.state, h.reconciled_through, h.through_account, h.transactions_since) == (
        "reconciled",
        "2026-10-31",
        "Assets:BrokerH:A",
        0,
    )
    j = {c.commodity: c for c in marks["Assets:BrokerJ"].commodities}["VTI"]
    assert (j.state, j.unchecked_holders, j.reconciled_through, j.through_account) == ("never_checked", 1, None, None)


def test_fix_round_2_on_the_built_mirror(edges: main.UserContainer) -> None:
    # S0334 fix round 2 (owner, 2026-12-14: "Apply the fixes."), each on Beancount's own verdicts:
    # RT-1: X's check of 2026-06-01 dates BrokerL; Y's three lines after its own check of 2026-12-01 (one pending) are
    #   what no check has confirmed (must-not-pass: 0, counting on X only);
    # RT-2: Old2 sold its unchecked 5 VTI after X's check: ○, no date (must-not-pass: ✓ through 2026-11-30);
    # RT-3: Old's zero check follows its sale and Old is closed: A's check dates BrokerN (must-not-pass: 2022-02-01);
    # V2-1: Typo, no `open`, checked at 5 then sold: its check counts as Old's would (must-not-pass: A's date).
    marks = edge_marks(edges, "2026-12-13")
    vti = {
        name: {c.commodity: c for c in marks[name].commodities}["VTI"]
        for name in ("Assets:BrokerK", "Assets:BrokerL", "Assets:BrokerM", "Assets:BrokerN")
    }
    l_ = vti["Assets:BrokerL"]
    assert (l_.state, l_.reconciled_through, l_.through_account) == ("reconciled", "2026-05-31", "Assets:BrokerL:X")
    assert (l_.transactions_since, l_.pending_after_through) == (3, 1)
    m = vti["Assets:BrokerM"]
    assert (m.state, m.unchecked_holders, m.reconciled_through, m.transactions_since) == (
        "never_checked",
        1,
        None,
        None,
    )
    n = vti["Assets:BrokerN"]
    assert (n.state, n.reconciled_through, n.through_account, n.transactions_since) == (
        "reconciled",
        "2026-11-30",
        "Assets:BrokerN:A",
        0,
    )
    k = vti["Assets:BrokerK"]
    assert (k.state, k.reconciled_through, k.through_account, k.transactions_since) == (
        "reconciled",
        "2020-12-31",
        "Assets:BrokerK:Typo",
        1,
    )


def test_fix_round_3_on_the_built_mirror(edges: main.UserContainer) -> None:
    # S0334 fix round 3 (verifier r3, finance red team 2; within the owner's RT-3 and RT-1 picks), on Beancount's own
    # verdicts:
    # RT2-1: P:Old's zero check of 2021-06-01 is followed by its failing 5 VTI check of 2025: Old stays a part, so
    #   BrokerP fails through 2021-05-31 on Old (must-not-pass: 2026-11-30 on A, later than the failing check);
    # RT2-2: Q:Old's zero check of 2022-01-01 covers Q:Old:Sub (its own 5 VTI check is of 2021) and follows its sale:
    #   A's check dates BrokerQ (must-not-pass: 2021-12-31 on Old, for good);
    # V3-1: R:Old (zero 2022-02-02, closed) and R:A (zero 2026-12-01) are both settled: the newest dates BrokerR
    #   (must-not-pass: 2022-02-01 on Old);
    # RT2-4: S:Old1 and S:Old2 settled, unchecked Z traded between them: ✓ through 2024-01-31 on Old2
    #   (must-not-pass: ○).
    marks = edge_marks(edges, "2026-12-13")
    vti = {
        name: {c.commodity: c for c in marks[name].commodities}["VTI"]
        for name in ("Assets:BrokerP", "Assets:BrokerQ", "Assets:BrokerR", "Assets:BrokerS")
    }
    p = vti["Assets:BrokerP"]
    assert (p.state, p.failing_below, p.reconciled_through, p.through_account, p.transactions_since) == (
        "fails",
        1,
        "2021-05-31",
        "Assets:BrokerP:Old",
        0,
    )
    q = vti["Assets:BrokerQ"]
    assert (q.state, q.reconciled_through, q.through_account, q.transactions_since) == (
        "reconciled",
        "2026-11-30",
        "Assets:BrokerQ:A",
        0,
    )
    r = vti["Assets:BrokerR"]
    assert (r.state, r.reconciled_through, r.through_account, r.transactions_since) == (
        "reconciled",
        "2026-11-30",
        "Assets:BrokerR:A",
        0,
    )
    s = vti["Assets:BrokerS"]
    assert (s.state, s.unchecked_holders, s.reconciled_through, s.through_account) == (
        "reconciled",
        0,
        "2024-01-31",
        "Assets:BrokerS:Old2",
    )
    assert marks["Assets:BrokerS"].state == "reconciled"


def test_fix_round_4_on_the_built_mirror(edges: main.UserContainer) -> None:
    # S0334 fix round 4 (verifier r4; owner, 2026-12-14: "Fix and land now"), on Beancount's own verdicts:
    # V4-1: Sub's failing check and Old's zero check over it share 2022-01-01; written in either order, the broker
    #   fails through 2021-12-31 on Old (must-not-pass: SameDay1 through 2026-11-30 on A, as at 99542bec);
    # V4-2: Old:Mid's own failing check of 2024 is newer than Old's zero check over it: Mid is a part, so DeepFail
    #   fails through 2021-12-31 on Old (must-not-pass: 2026-11-30 on A);
    # V4-3: the unopened Typo's zero check (no line) does not outrank Old's settled one: Z's 2023 trade follows Old's
    #   date with no check over Z, so ○, one unchecked, no date (must-not-pass: ✓ through 2026-11-30 on Typo).
    marks = edge_marks(edges, "2026-12-13")
    vti = {
        name: {c.commodity: c for c in marks[name].commodities}["VTI"]
        for name in ("Assets:SameDay1", "Assets:SameDay2", "Assets:DeepFail", "Assets:Fallback")
    }
    for name in ("Assets:SameDay1", "Assets:SameDay2", "Assets:DeepFail"):
        got = vti[name]
        assert (got.state, got.reconciled_through, got.through_account) == ("fails", "2021-12-31", f"{name}:Old"), name
    f = vti["Assets:Fallback"]
    assert (f.state, f.unchecked_holders, f.reconciled_through, f.through_account) == ("never_checked", 1, None, None)
