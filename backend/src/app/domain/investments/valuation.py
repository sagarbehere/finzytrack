"""What a holding is worth, what it cost and its unrealized gain: the one home of the three (I-investments Finance
meaning 1-4, B.2a "Valuation" and "One value shape"; ADR-0025, ADR-0077; B-core BC13; S2532). Pure.

**A holding** is one commodity in one account, other than money. What is money the caller says (`is_money`: not
`app.domain.securities.is_security`): its value and its cost are its balance, in itself, and its gain is 0 (`money`),
whatever price or cost the ledger has for it, and at 0 it is
nothing held too; 100 USD in a bank stay 100 USD beside a `price USD 84 INR`.

**The units** are the sum of the account's postings (Finance meaning 1). At 0 nothing is held, so there is no figure,
also where Beancount keeps two positions that cancel out (10 bought at cost and 10 sold without one; two lots of
booking NONE).

**The value** is units x price on the day, exact, in the currency the holding was paid in (the owner, 2027-01-01:
"2. A"). The price is `PriceIndex`'s: the last on or before the day, written either way, as written at 0 too:
- each lot goes by its own cost's currency, as in Beancount, so a holding paid in two has a figure in each;
- a holding some of whose units have no recorded cost is one: all its units at one price (the owner, 2027-01-01: "as
  recommended for both"), in the currency its lots were paid in when that is one alone;
- with no price in it, or no currency paid in, the newest price the ledger states (`PriceIndex.newest_on`). Of several
  currencies priced on that day, the ledger's first default currency among them, else the one whose line comes last
  (the owner, 2027-01-01: "as recommended for all 3");
- with no price at all, the lots' cost, `valued_at_cost`; with no cost known either, the units in the commodity itself,
  neither `priced` nor at cost. Never 0, and never left out. So 10 bought at 50 USD and 9
  sold without `{}` are 1 unit, and the lots' 500 USD are not its value.

**The cost** is the lots' (Beancount's booking), in the currency paid in; units without one have an unknown cost, never
0, and so has a holding that has some beside its lots: what was paid is then not for the units held. A cost of 0 is a
cost. **The gain** is value - cost, known only for units with a price in the currency of their cost.

**Totals** (`totals`): per currency, the exact sums. An unknown cost makes the cost of its currency's total unknown, and
an unknown gain that of every total that holds a part of it, its value or its cost: so wherever a total says all three,
value - cost = gain. `priced` when every holding valued in it is; `valued_at_cost` when any is, and how many
(`valued_at_cost_count`); `price_date` the oldest of its prices'. Money changes none of these.

**Beside Beancount**: `cost()` and `value()` of bean-query give the same but for the differences above, each counted by
kind in `tests/investments/test_valuation_oracle.py`.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Context, Decimal

from app.domain.investments.lots import AtCost, OpenLots
from app.domain.money import exact_context, exact_sum
from app.domain.prices import PriceIndex

__all__ = ["Holdings", "Part", "Worth", "money", "nothing", "totals"]


@dataclass(frozen=True, slots=True)
class Part:
    """What is held of one commodity in one account and goes by one currency paid in, or all of it."""

    account: str
    commodity: str
    value: Decimal | None
    """None: not asked for, the cost being known (`Holdings`' `costs_alone`)."""
    currency: str
    cost: Decimal | None
    """None: not known."""
    paid_in: tuple[str, ...]
    """The currency of the cost; those of the lots when it is not known, none when nothing was recorded."""
    gain: Decimal | None
    """In `currency`; None: not known."""
    priced: bool
    valued_at_cost: bool = False
    price_date: date | None = None

    @property
    def unpriced(self) -> bool:
        """Whether it has neither a price nor a cost to be valued at."""
        return self.value is not None and not self.priced and not self.valued_at_cost

    @property
    def elsewhere(self) -> bool:
        """Whether it was paid in one currency and is valued in another, having no price in the first."""
        return self.priced and len(self.paid_in) == 1 and self.currency != self.paid_in[0]

    @property
    def in_its_place(self) -> bool:
        """Whether it says all of itself in the currencies it was paid in: so in any other it is a true 0."""
        return self.cost is not None and (self.value is None or self.currency in self.paid_in)


@dataclass(frozen=True, slots=True)
class Worth:
    """The total of some holdings in one currency (the module's docstring)."""

    value: Decimal | None
    """None: nothing is valued in this currency, only paid in it; the four facts of the value are then None too."""
    priced: bool | None
    valued_at_cost: bool | None
    valued_at_cost_count: int | None
    price_date: date | None
    cost: Decimal | None
    """None: not known, or (`no_cost`) nothing was paid in this currency."""
    gain: Decimal | None
    """None: not known."""
    no_cost: bool = False
    """Whether nothing here was paid in this currency, and nothing valued in it has an unknown cost."""


def nothing() -> Worth:
    """The total in a currency of no holdings at all, for a row that is shown all the same."""
    zero = Decimal(0)
    return Worth(
        zero, priced=None, valued_at_cost=None, valued_at_cost_count=None, price_date=None, cost=zero, gain=zero
    )


def money(account: str, currency: str, units: Decimal) -> tuple[Part, ...]:
    """`units` of money an account holds: worth themselves. 0 is nothing held, as of any commodity: an account emptied
    is no value of 0 in a currency in which nothing is valued."""
    if units == 0:
        return ()
    return (Part(account, currency, units, currency, units, (currency,), Decimal(0), priced=True),)


@dataclass(slots=True)
class _Paid:
    """What is held of a holding in lots paid in one currency, or without a cost."""

    lots: int = 0
    units: Decimal = field(default_factory=Decimal)
    cost: Decimal = field(default_factory=Decimal)
    unnumbered: int = 0
    """The lots whose cost has no number, and the units without a cost."""


class _Holding:
    """The lots of one commodity in one account (`OpenLots`, Beancount's), with the sums of their units and of their
    costs by the currency paid in. A lot is reduced at its own cost, so the sums of the postings are those of the lots,
    exactly, and a day's figures never walk the lots again."""

    __slots__ = ("_lots", "paid")

    def __init__(self) -> None:
        self._lots = OpenLots()
        self.paid: dict[str | None, _Paid] = {}

    def add(self, posting: AtCost, exact: Context) -> None:
        opened = self._lots.add(posting)
        one = self.paid.setdefault(posting.cost_currency, _Paid())
        one.lots += opened
        units = exact.create_decimal(posting.units)  # exact: a text, in a context that never rounds
        one.units = exact.add(one.units, units)
        if posting.cost is None:
            one.unnumbered += opened
        else:
            cost = exact.create_decimal(posting.cost)  # exact: as the units
            one.cost = exact.add(one.cost, exact.multiply(units, cost))
        if one.lots == 0:
            del self.paid[posting.cost_currency]


class Holdings:
    """The holdings some booked postings leave, a day at a time: `add` the postings up to a day, in the load's order,
    then ask for its `parts`. `prices`, asked at the first need of one, `is_money` and `default`, the default currencies
    in their order, are the ledger's. With `costs_alone` nobody reads the values: a holding whose cost is known then
    asks no price. One whose cost is not known does, for its value's currency is that of the total its cost is missing
    from."""

    __slots__ = ("_costs_alone", "_default", "_exact", "_held", "_is_money", "_prices")

    def __init__(
        self,
        prices: Callable[[], PriceIndex],
        is_money: Callable[[str], bool],
        default: Sequence[str],
        *,
        costs_alone: bool = False,
    ) -> None:
        self._prices = prices
        self._is_money = is_money
        self._default = default
        self._costs_alone = costs_alone
        self._exact = exact_context()
        self._held: dict[tuple[str, str], _Holding] = {}

    def add(self, posting: AtCost) -> None:
        """Adds one posting of a commodity that is no money."""
        self._held.setdefault((posting.account, posting.commodity), _Holding()).add(posting, self._exact)

    @property
    def names(self) -> Iterable[tuple[str, str]]:
        """Each account and commodity there was a posting of."""
        return self._held.keys()

    def parts(self, account: str, commodity: str, day: date) -> list[Part]:
        """What the account holds of the commodity and is worth on `day`; nothing when its units are 0."""
        held = self._held[account, commodity].paid
        units = exact_sum(one.units for one in held.values())
        if units == 0:
            return []
        paid = tuple(currency for currency in held if currency is not None)
        if self._costs_alone and not any(one.unnumbered for one in held.values()):
            return [
                Part(account, commodity, None, commodity, held[currency].cost, (currency,), None, priced=False)
                for currency in paid
            ]
        if len(paid) < len(held):
            alone = paid[0] if len(paid) == 1 else None
            return [self._part(account, commodity, day, units, None, paid, alone)]
        return [
            self._part(account, commodity, day, one.units, None if one.unnumbered else one.cost, (currency,), currency)
            for currency, one in held.items()
            if currency is not None
        ]

    def _part(
        self,
        account: str,
        commodity: str,
        day: date,
        units: Decimal,
        cost: Decimal | None,
        paid_in: tuple[str, ...],
        asked: str | None,
    ) -> Part:
        """`units` at one price: in `asked`, the currency paid in, when there is one in it, else the newest."""
        currency = asked
        price = None if asked is None else self._prices().price_on(commodity, asked, day)
        if price is None:
            newest = self._prices().newest_on(commodity, day, self._is_money, self._default)
            currency, price = (None, None) if newest is None else newest
        if price is not None and currency is not None:
            value = self._exact.multiply(units, price.number)
            gain = self._exact.subtract(value, cost) if cost is not None and currency == asked else None
            return Part(
                account, commodity, value, currency, cost, paid_in, gain, priced=True, price_date=price.price_date
            )
        if cost is not None and asked is not None:
            return Part(account, commodity, cost, asked, cost, paid_in, None, priced=False, valued_at_cost=True)
        return Part(account, commodity, units, commodity, cost, paid_in, None, priced=False)


@dataclass(slots=True)
class _Total:
    values: list[Decimal] = field(default_factory=list[Decimal])
    costs: list[Decimal] = field(default_factory=list[Decimal])
    gains: list[Decimal] = field(default_factory=list[Decimal])
    valued: bool = False
    cost_unknown: bool = False
    gain_unknown: bool = False
    priced: bool = True
    at_cost: set[tuple[str, str]] = field(default_factory=set[tuple[str, str]])
    days: list[date] = field(default_factory=list[date])


def totals(parts: Iterable[Part]) -> dict[str, Worth]:
    """The total of `parts` in each currency one of them is valued or was paid in."""
    by: dict[str, _Total] = {}
    for part in parts:
        holders = [by.setdefault(currency, _Total()) for currency in part.paid_in]
        if part.value is not None:
            valued = by.setdefault(part.currency, _Total())
            _add_value(valued, part, part.value)
            holders.append(valued)
        if part.cost is None:
            for one in holders:
                one.cost_unknown = True
        else:
            holders[0].costs.append(part.cost)
        if part.gain is None:
            for one in holders:
                one.gain_unknown = True
        else:
            holders[0].gains.append(part.gain)
    return {currency: _worth(one) for currency, one in by.items()}


def _add_value(one: _Total, part: Part, value: Decimal) -> None:
    one.valued = True
    one.values.append(value)
    one.priced = one.priced and part.priced
    if part.valued_at_cost:
        one.at_cost.add((part.account, part.commodity))
    if part.price_date is not None:
        one.days.append(part.price_date)


def _worth(one: _Total) -> Worth:
    return Worth(
        value=exact_sum(one.values) if one.valued else None,
        priced=one.priced if one.valued else None,
        valued_at_cost=bool(one.at_cost) if one.valued else None,
        valued_at_cost_count=len(one.at_cost) if one.valued else None,
        price_date=min(one.days, default=None),
        cost=exact_sum(one.costs) if one.costs and not one.cost_unknown else None,
        gain=None if one.gain_unknown else exact_sum(one.gains),
        no_cost=not one.costs and not one.cost_unknown,
    )
