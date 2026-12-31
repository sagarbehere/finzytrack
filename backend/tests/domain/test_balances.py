"""`app.domain.balances` where the tests of its two operations do not reach (S2521's verifier, F1 and F2).

Spec: `design/specs/verticals/A-accounts.md` Finance meaning 2 (an Income or Expenses account's figure is the sum of the
period's postings) and 4 (`cleared` leaves the pending `!` transactions out; the pending part is the difference);
`per_commodity`'s order, by code."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.domain.balances import HeldAt, PostingAmount, Sums, figures_of, per_commodity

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
