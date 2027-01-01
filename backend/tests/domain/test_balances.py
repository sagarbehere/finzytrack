"""`app.domain.balances` where the tests of its two operations do not reach (S2521's verifier, F1 and F2).

Spec: `design/specs/verticals/A-accounts.md` Finance meaning 2 (an Income or Expenses account's figure is the sum of the
period's postings) and 4 (`cleared` leaves the pending `!` transactions out; the pending part is the difference);
`per_commodity`'s order, by code."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.domain.balances import HeldAt, PostingAmount, Sums, figures_of, own_figures, per_commodity

FOOD = "Expenses:Food"


@pytest.mark.inv("INV-06")
@pytest.mark.parametrize(
    ("before", "at_end", "figure"),
    [
        # Before the period 10.00, and 5.00 pending; in it 20.00: nothing of the period is pending.
        (("15.00", "10.00"), ("35.00", "30.00"), ("20.00", "20.00", "0.00")),
        # The same start; in the period 20.00 and 7.00 pending: the 5.00 from before is not the period's.
        (("15.00", "10.00"), ("42.00", "30.00"), ("27.00", "20.00", "7.00")),
    ],
)
def test_what_was_pending_before_the_period_is_not_in_its_figures(
    before: tuple[str, str], at_end: tuple[str, str], figure: tuple[str, str, str]
) -> None:
    held = {FOOD: [HeldAt("EUR", Sums(3, *at_end), Sums(2, *before))]}
    [f] = figures_of(FOOD, "Expenses", held, {FOOD: None}, frozenset()).commodities
    assert (f.units, f.cleared, f.pending) == tuple(map(Decimal, figure))


def test_the_sums_per_commodity_come_by_code() -> None:
    amounts = [PostingAmount("Assets", c, n) for c, n in (("USD", "1.00"), ("EUR", "2.00"), ("USD", "0.50"))]
    assert per_commodity(amounts) == [("EUR", Decimal("2.00")), ("USD", Decimal("1.50"))]


BANK = "Assets:Bank"
CHECKING = "Assets:Bank:Checking"


@pytest.mark.inv("INV-06")
def test_each_accounts_own_figure_under_the_basis_the_caller_names() -> None:
    """S2522: a dashboard's `balance` of an Income account is its balance, though `accounts.balances` shows its period.
    Bank holds 1,205.00 with Checking's 1,200.00, pending ones counted: 5.00 is its own."""
    parent = {BANK: None, CHECKING: BANK, "Income:Salary": None}
    held = {
        BANK: [HeldAt("USD", Sums(9, "1205.00", "1250.00"), None)],
        CHECKING: [HeldAt("USD", Sums(8, "1200.00", "1245.00"), None)],
        "Income:Salary": [HeldAt("USD", Sums(7, "-900.00", "-900.00"), Sums(3, "-300.00", "-300.00"))],
    }
    own = own_figures([BANK, CHECKING, "Income:Salary", "Assets:Empty"], "balance", held, parent)
    assert own == {
        BANK: {"USD": Decimal("5.00")},
        CHECKING: {"USD": Decimal("1200.00")},
        "Income:Salary": {"USD": Decimal("-900.00")},
        "Assets:Empty": {},
    }
    assert own_figures(["Income:Salary"], "period", held, parent) == {"Income:Salary": {"USD": Decimal("-600.00")}}
