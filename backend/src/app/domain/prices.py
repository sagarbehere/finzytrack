"""The price of a commodity on a day, pure: the one home of the price lookup (I-investments B.2a "Price lookup" and
"Currency conversion's rate rule", Finance meaning 2; ADR-0025 as amended 2026-12-20, ADR-0077; S2527). Every value,
gain and conversion reads it; nothing else in the app chooses a price.

`PriceIndex(written, today)` holds the ledger's prices, given in Beancount's entry order. `price_on(base, quote, day)`
is the price of one `base` in `quote`:

- **the last one dated on or before the day**, whatever its age, never one between two days. A price dated after
  `today` is never used, also for a day after today: the index does not hold it;
- **of one day's prices, the last in entry order**, as Beancount;
- **both directions of a pair count**: a price written the other way gives its inverse (`price INR 0.0125 USD` makes a
  dollar 80 rupees). The newer of the two wins, the direct one on one day (the owner, 2026-12-20: "Newer wins"). A price
  of 0 has no inverse: the one before it counts, as in Beancount;
- **no chains**: VTI in USD and USD in INR give no VTI in INR;
- **a currency in itself** is 1, with no date, whatever is written;
- **a direct price is given as written**, 0 or below too; an inverse has 28 digits, half to even, as Beancount's;
- **no price is None**, never 0.

`newest_on(base, day, is_money)` is for a reader nobody tells the currency (S2532): the prices of the newest day, on or
before `day`, that the ledger states of `base`. In money, each is `price_on`'s, written either way (`price USD 1 USDT`).
In another holding only a line that prices `base` itself counts, at its own day: `price SOL 0.002 BTC` says what a SOL
is worth, and nobody holds BTC as 500 SOL, also when an older line once priced BTC in SOL. Two of them
are two currencies priced on one day: which one counts is not chosen here.

**Beancount's `get_price` gives the same but for three differences** (`design/specs/kernel/vectors.md` "Prices in both
directions"; `tests/domain/test_prices.py` holds each), all in a pair written in both directions, whose two lists it
merges into one by inverting the shorter:
1. on a day with both, it keeps the inverted list's price, and this the direct one;
2. a written price of the inverted list comes back inverted twice, 75.99999999999999999999999998 for 76; here 76;
3. a 0 in the inverted list is lost, so the price before it holds, also one of its own day; here the written 0 does,
   and that day has no inverse (the owner, 2026-12-31: "A", use the 0 as written).
"""

from __future__ import annotations

import decimal
from bisect import bisect_right
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final

__all__ = ["Price", "PriceIndex", "WrittenPrice"]

INVERSE_DIGITS: Final = 28
"""Beancount divides in Python's default context, which has this many."""


@dataclass(frozen=True, slots=True)
class WrittenPrice:
    """One `price` line, or one a plugin made: one `base` is worth `number` of `quote`."""

    day: date
    base: str
    number: Decimal
    quote: str


@dataclass(frozen=True, slots=True)
class Price:
    """What one of a commodity is worth, and the day of the price it comes from: None for a currency in itself."""

    number: Decimal
    price_date: date | None


@dataclass(frozen=True, slots=True)
class _Series:
    """The prices of one direction of a pair, one a day, by day."""

    days: list[date]
    numbers: list[Decimal]

    def on(self, day: date) -> tuple[date, Decimal] | None:
        """The last on or before `day`."""
        at = bisect_right(self.days, day)
        return (self.days[at - 1], self.numbers[at - 1]) if at else None


type _Pairs = dict[tuple[str, str], _Series]


class PriceIndex:
    """The prices of one generation of the ledger as of `today` (the module's docstring)."""

    __slots__ = ("_direct", "_invertible", "_others")

    def __init__(self, written: Iterable[WrittenPrice], today: date, look: Callable[[], None] | None = None) -> None:
        """`written` in Beancount's entry order; `today`, the caller's civil day. `look`, which may raise to end it, is
        called for each pair once they are read."""
        last: dict[tuple[str, str], dict[date, Decimal]] = {}
        for price in written:
            if price.day <= today:
                last.setdefault((price.base, price.quote), {})[price.day] = price.number
        self._direct: _Pairs = {}
        self._invertible: _Pairs = {}
        self._others: dict[str, dict[str, None]] | None = None
        for pair, by_day in last.items():
            if look is not None:
                look()
            days = sorted(by_day)
            series = _Series(days, [by_day[day] for day in days])
            self._direct[pair] = series
            if any(number.is_zero() for number in series.numbers):
                days = [day for day in days if not by_day[day].is_zero()]
                series = _Series(days, [by_day[day] for day in days])
            self._invertible[pair] = series

    def price_on(self, base: str, quote: str, day: date) -> Price | None:
        """What one `base` is worth in `quote` on `day`; None when no price says it."""
        if base == quote:
            return Price(Decimal(1), None)
        direct = _on(self._direct, (base, quote), day)
        inverse = _on(self._invertible, (quote, base), day)
        if inverse is not None and (direct is None or inverse[0] > direct[0]):
            return Price(_inverted(inverse[1]), inverse[0])
        return None if direct is None else Price(direct[1], direct[0])

    def newest_on(self, base: str, day: date, is_money: Callable[[str], bool]) -> tuple[tuple[str, Price], ...]:
        """The prices of `base` of the newest day on or before `day`, by currency (the module's docstring); none when
        the ledger states none."""
        newest: date | None = None
        found: list[tuple[str, Price]] = []
        for quote in self._paired().get(base, ()):
            if is_money(quote):
                price = self.price_on(base, quote, day)
            else:
                stated = _on(self._direct, (base, quote), day)
                price = None if stated is None else Price(stated[1], stated[0])
            if price is None or price.price_date is None or (newest is not None and price.price_date < newest):
                continue
            if newest is None or price.price_date > newest:
                newest, found = price.price_date, []
            found.append((quote, price))
        return tuple(sorted(found, key=lambda one: one[0]))

    def _paired(self) -> Mapping[str, Iterable[str]]:
        """For each commodity, those a price line has it in a pair with, on either side; made at the first use."""
        if self._others is None:
            self._others = {}
            for base, quote in self._direct:
                if base != quote:
                    self._others.setdefault(base, {})[quote] = None
                    self._others.setdefault(quote, {})[base] = None
        return self._others


def _on(pairs: _Pairs, pair: tuple[str, str], day: date) -> tuple[date, Decimal] | None:
    series = pairs.get(pair)
    return None if series is None else series.on(day)


def _inverted(number: Decimal) -> Decimal:
    """1 / `number`, whatever the thread's own context."""
    context = decimal.Context(
        prec=INVERSE_DIGITS, rounding=decimal.ROUND_HALF_EVEN, Emin=decimal.MIN_EMIN, Emax=decimal.MAX_EMAX
    )
    return context.divide(Decimal(1), number)
