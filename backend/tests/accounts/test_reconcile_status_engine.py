"""`reconcile.status` on a mirror the real engine builds (S0328; A-accounts RC1, Finance meaning 7 and 10).

The synthetic suite (`test_reconcile_status.py`) writes rows as the build writes them; this file checks them against
the build, on one small synthetic ledger (INV-23): Finance meaning 10's worked example (a passing check, then a failing
one Beancount reports off by -157.00), a padded opening check (MR5-1: it counts), a brokerage whose units have no check
(MR3-4), a parent's check over its sub-accounts, and a pending line after the reconciled day. Every verdict is the
built mirror's `passed`, Beancount's own (T8).
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from app import main
from tests.ops.test_operations_real_engine import LINEAGE
from tests.transactions.test_totals_oracle import call, running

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
    assert (marks["Assets:Bank"].state, bank.reconciled_through, bank.transactions_since) == (
        "reconciled",
        "2026-10-31",
        7,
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
