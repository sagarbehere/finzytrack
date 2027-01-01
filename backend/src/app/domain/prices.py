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

`newest_on(base, day, is_money, default)` is for a reader nobody tells the currency (S2532): the price of the newest
day, on or before `day`, that the ledger states of `base`. In money, it is `price_on`'s, written either way
(`price USD 1 USDT`).
In another holding only a line that prices `base` itself counts, at its own day: `price SOL 0.002 BTC` says what a SOL
is worth, and nobody holds BTC as 500 SOL, also when an older line once priced BTC in SOL. **Of
several currencies priced on that day** (the owner, 2027-01-01: "as recommended for all 3") the first of `default`, the
ledger's default currencies in the order it lists them; when none of them is priced, the one whose line comes last in
entry order, an inverse at its own line's place.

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
from array import array
from bisect import bisect_right
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final

from app.domain.currency_order import currency_order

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


type _Stated = tuple[date, Decimal, int]
"""The day, the number and the place in entry order of the line a price comes from."""


@dataclass(frozen=True, slots=True)
class _Series:
    """The prices of one direction of a pair, one a day, by day."""

    days: list[date]
    numbers: list[Decimal]
    places: Sequence[int]
    """Each one's place in entry order; none when the index does not keep them."""

    def on(self, day: date) -> _Stated | None:
        """The last on or before `day`."""
        at = bisect_right(self.days, day)
        return (self.days[at - 1], self.numbers[at - 1], self.places[at - 1] if self.places else 0) if at else None


type _Pairs = dict[tuple[str, str], _Series]


class PriceIndex:
    """The prices of one generation of the ledger as of `today` (the module's docstring)."""

    __slots__ = ("_direct", "_in_order", "_invertible", "_others")

    def __init__(
        self,
        written: Iterable[WrittenPrice],
        today: date,
        look: Callable[[], None] | None = None,
        *,
        in_order: bool = False,
    ) -> None:
        """`written` in Beancount's entry order; `today`, the caller's civil day. `in_order` keeps each line's place,
        which `newest_on` needs and `price_on` does not (a third more memory). `look`, which may raise to end it, is
        called for each pair once they are read."""
        last: dict[tuple[str, str], dict[date, Decimal]] = {}
        places: dict[tuple[str, str], dict[date, int]] = {}
        for place, price in enumerate(written):
            if price.day <= today:
                last.setdefault((price.base, price.quote), {})[price.day] = price.number
                if in_order:
                    places.setdefault((price.base, price.quote), {})[price.day] = place
        self._in_order = in_order
        self._direct: _Pairs = {}
        self._invertible: _Pairs = {}
        self._others: dict[str, dict[str, None]] | None = None
        for pair, by_day in last.items():
            if look is not None:
                look()
            place_of = places.pop(pair, {})
            series = _series(by_day, place_of, sorted(by_day))
            self._direct[pair] = series
            if any(number.is_zero() for number in series.numbers):
                series = _series(by_day, place_of, [day for day in series.days if not by_day[day].is_zero()])
            self._invertible[pair] = series

    def price_on(self, base: str, quote: str, day: date) -> Price | None:
        """What one `base` is worth in `quote` on `day`; None when no price says it."""
        if base == quote:
            return Price(Decimal(1), None)
        stated = self._either_way(base, quote, day)
        return None if stated is None else Price(stated[1], stated[0])

    def _either_way(self, base: str, quote: str, day: date) -> _Stated | None:
        direct = _on(self._direct, (base, quote), day)
        inverse = _on(self._invertible, (quote, base), day)
        if inverse is not None and (direct is None or inverse[0] > direct[0]):
            return inverse[0], _inverted(inverse[1]), inverse[2]
        return direct

    def newest_on(
        self, base: str, day: date, is_money: Callable[[str], bool], default: Sequence[str]
    ) -> tuple[str, Price] | None:
        """The newest price of `base` on or before `day` and its currency (the module's docstring); None when the ledger
        states none."""
        if not self._in_order:
            msg = "this index does not keep the order of its lines"
            raise ValueError(msg)
        found: dict[str, _Stated] = {}
        for quote in self._paired().get(base, ()):
            stated = self._either_way(base, quote, day) if is_money(quote) else _on(self._direct, (base, quote), day)
            if stated is not None:
                found[quote] = stated
        if not found:
            return None
        newest = max(stated[0] for stated in found.values())
        of_day = {quote: stated for quote, stated in found.items() if stated[0] == newest}
        quote = min((code for code in of_day if code in default), key=currency_order(default), default=None)
        if quote is None:
            quote = max(of_day, key=lambda code: of_day[code][2])
        return quote, Price(of_day[quote][1], newest)

    def _paired(self) -> Mapping[str, Iterable[str]]:
        """For each commodity, those a price line has it in a pair with, on either side; made at the first use."""
        if self._others is None:
            self._others = {}
            for base, quote in self._direct:
                if base != quote:
                    self._others.setdefault(base, {})[quote] = None
                    self._others.setdefault(quote, {})[base] = None
        return self._others


def _series(by_day: Mapping[date, Decimal], place_of: Mapping[date, int], days: list[date]) -> _Series:
    places = array("q", [place_of[day] for day in days]) if place_of else ()
    return _Series(days, [by_day[day] for day in days], places)


def _on(pairs: _Pairs, pair: tuple[str, str], day: date) -> _Stated | None:
    series = pairs.get(pair)
    return None if series is None else series.on(day)


def _inverted(number: Decimal) -> Decimal:
    """1 / `number`, whatever the thread's own context."""
    context = decimal.Context(
        prec=INVERSE_DIGITS, rounding=decimal.ROUND_HALF_EVEN, Emin=decimal.MIN_EMIN, Emax=decimal.MAX_EMAX
    )
    return context.divide(Decimal(1), number)
