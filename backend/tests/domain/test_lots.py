"""The lots of a day, folded from booked postings (S3000; I-investments D1, B.3, [T5]; INV-02, INV-06).

`lots_of` adds the booked postings held at cost as Beancount's `Inventory.add_amount` does: one lot per commodity
and cost (number compared as a number, currency, date, label); a lot reaching zero is gone, and a later posting
starts it again in its own notation; an updated lot takes the cost as the newest posting wrote it; a zero posting on
no lot is ignored. The real-engine oracle (`tests/investments/test_lots_oracle.py`) checks the same against
Beancount's own inventory; these cases pin each rule on its own, with invented numbers (INV-23).
"""

from __future__ import annotations

import decimal
from datetime import date
from decimal import Decimal

import pytest

from app.domain.investments.lots import AtCost, Lot, lots_of

pytestmark = [pytest.mark.cap("CAP-INV-LOTS-WIDGET"), pytest.mark.inv("INV-06")]

D1 = date(2024, 2, 1)
D2 = date(2024, 2, 2)


def at(
    units: str,
    cost: str | None = "10.00",
    *,
    account: str = "Assets:Broker:VOO",
    commodity: str = "VOO",
    currency: str | None = "USD",
    acquired: date | None = D1,
    label: str | None = None,
) -> AtCost:
    return AtCost(account, commodity, units, cost, currency, acquired, label)


def shown(lots: tuple[Lot, ...]) -> list[tuple[object, ...]]:
    """Each lot with its numbers as text, so a scale is compared too (INV-06), not only the value."""
    return [
        (
            lot.account,
            lot.commodity,
            str(lot.units),
            None if lot.cost is None else str(lot.cost),
            lot.cost_currency,
            lot.acquired,
            lot.label,
            None if lot.total_cost is None else str(lot.total_cost),
        )
        for lot in lots
    ]


def test_no_postings_no_lots() -> None:
    assert lots_of([]) == ()


def test_two_buys_of_one_lot_merge_and_a_sale_reduces_it() -> None:
    lots = lots_of([at("10"), at("5"), at("-4")])
    assert shown(lots) == [("Assets:Broker:VOO", "VOO", "11", "10.00", "USD", D1, None, "110.00")]


def test_lots_are_told_apart_by_cost_date_label_currency_commodity_and_account() -> None:
    lots = lots_of(
        [
            at("1"),
            at("2", "11.00"),
            at("3", acquired=D2),
            at("4", label="first"),
            at("5", currency="EUR"),
            at("6", commodity="VTI"),
            at("7", account="Assets:Broker:Other"),
        ]
    )
    assert len(lots) == 7
    assert sorted(str(lot.units) for lot in lots) == ["1", "2", "3", "4", "5", "6", "7"]


def test_a_cost_is_compared_as_a_number_and_the_lot_takes_the_newest_notation() -> None:
    """Beancount's key compares the cost number by value (`20.00` and `20.0` are one lot), and an updated position
    carries the cost of the posting that updated it."""
    lots = lots_of([at("10", "20.00"), at("5", "20.0")])
    assert shown(lots) == [("Assets:Broker:VOO", "VOO", "15", "20.0", "USD", D1, None, "300.0")]


def test_a_lot_emptied_is_gone_and_starts_again_in_the_new_postings_notation() -> None:
    """A plain sum would give `5.0`; Beancount removes the emptied lot, so the next buy starts it at `5`."""
    lots = lots_of([at("10.0", "7.00"), at("-10.0", "7.00"), at("5", "7.0")])
    assert shown(lots) == [("Assets:Broker:VOO", "VOO", "5", "7.0", "USD", D1, None, "35.0")]


def test_a_lot_sold_to_zero_is_not_listed() -> None:
    assert lots_of([at("10"), at("-10")]) == ()


def test_a_zero_posting_on_no_lot_makes_none() -> None:
    assert lots_of([at("0")]) == ()
    assert lots_of([at("0.000"), at("2")])[0].units == Decimal(2)


def test_a_negative_lot_stays_beside_the_bought_one() -> None:
    """Booking NONE: a sale at a cost of its own is a lot of its own, negative."""
    lots = lots_of([at("10", "5.00"), at("-3", "6.00", acquired=D2)])
    assert shown(lots) == [
        ("Assets:Broker:VOO", "VOO", "10", "5.00", "USD", D1, None, "50.00"),
        ("Assets:Broker:VOO", "VOO", "-3", "6.00", "USD", D2, None, "-18.00"),
    ]


def test_the_units_keep_their_scale_and_the_total_is_exact() -> None:
    lots = lots_of([at("0.312", "405.125"), at("100.123456789012345678901234567890", "1.1")])
    assert [str(lot.units) for lot in lots] == ["100.123456789012345678901234567890", "0.312"]
    assert str(lots[1].total_cost) == "126.399000"
    assert str(lots[0].total_cost) == "110.1358024679135802467913580246790"  # 34 digits: never rounded to 28


def test_the_order_is_the_mirrors_lots_table_order() -> None:
    """Account, commodity, acquisition date (none first), cost, cost currency, label (none first)."""
    lots = lots_of(
        [
            at("1", account="B"),
            at("2", account="A", commodity="Z"),
            at("3", account="A", acquired=D2),
            at("4", account="A", cost="9.00"),
            at("5", account="A", label="x"),
            at("6", account="A", currency="EUR"),
            at("7", account="A", acquired=None),
        ]
    )
    assert [str(lot.units) for lot in lots] == ["7", "4", "6", "5", "3", "2", "1"]


def test_a_cost_with_no_number_has_no_total() -> None:
    lots = lots_of([at("3", None)])
    assert lots[0].cost is None
    assert lots[0].total_cost is None


@pytest.mark.parametrize("bad", ["NaN", "Infinity", "-Infinity", "sNaN"])
def test_a_number_that_is_not_finite_is_refused(bad: str) -> None:
    with pytest.raises(ValueError, match="finite"):
        lots_of([at(bad)])
    with pytest.raises(ValueError, match="finite"):
        lots_of([at("1", bad)])


def test_text_that_is_no_number_is_refused() -> None:
    with pytest.raises(decimal.InvalidOperation):
        lots_of([at("1,000")])


def test_a_sum_beyond_28_digits_is_never_rounded() -> None:
    """Python's default context keeps 28 digits; units of 34 digits added must stay exact."""
    lots = lots_of([at("1000.123456789012345678901234567891"), at("0.000000000000000000000000000001")])
    assert str(lots[0].units) == "1000.123456789012345678901234567892"
