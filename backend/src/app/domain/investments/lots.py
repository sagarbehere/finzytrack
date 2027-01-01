"""The lots of a day: Beancount's inventory at the end of that day, held at cost (S3000; I-investments D1, B.3, B.2
`investments.get`; carried [T5]; ADR-0025, ADR-0031; INV-02, INV-06). Pure.

The mirror's `lots` table is Beancount's inventory up to the build day only, and loading the ledger per request is
what [T5] rules out. So the lots of any day are **folded from the booked postings at cost on or before it**
(`Reader.lot_postings`, the day cut), in the load's order, exactly as Beancount's `Inventory.add_amount` adds them
(Beancount 3.2.3, `core/inventory.py`), which is also how the engine's `lots` table and bean-query's `sum(position)`
are made:

- **a lot** is one commodity at one cost in one account, the cost compared by its number's value (`20.00` and `20.0`
  are one lot), its currency, its date and its label;
- a posting on a lot adds its units; **a lot that reaches zero is gone**, and a later posting on that cost starts it
  again in its own notation (bought `10.0`, sold, bought `5`: the lot holds `5`, never `5.0`);
- **an updated lot takes the cost as the newest posting wrote it** (`{20.00 USD}` then `{20.0 USD}`: `20.0`);
- a zero posting on no lot makes none;
- a lot may be negative (booking NONE: a sale at a cost of its own);
- the total cost is units x cost per unit, exact; none when the cost has no number. Beancount's own total
  (`convert.get_cost`) rounds to 28 significant digits, so past them (a cost written as a total over fractional
  units, `7 ETH {{1000.01 USD}}`) the two agree only to those digits; a consumer that matches a lot by its total
  (Correct cost's `{date, label?, total}`) uses this exact total, never a rounded display.

Stated limit: a running sum past 28 significant digits keeps a lot that Beancount's inventory, adding in 28 digits,
would drop; the engine's `lots` table does the same.

Nothing here books: the postings come in booked by Beancount (which lot a FIFO sale reduced, a STRICT sale's lot, a
refused AVERAGE sale's emptied transaction), so the fold is the same for every booking method. Every addition and
product runs in the context that never rounds (`app.domain.money.exact_context`). The order is the `lots` table's:
account, commodity, acquisition date (none first), cost, cost currency, label (none first).

Oracle: `backend/tests/investments/test_lots_oracle.py` (the mirror's `lots` today and bean-query at past days, on the
oracle corpora).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Context, Decimal

from app.domain.money import exact_context

__all__ = ["AtCost", "Lot", "OpenLots", "lots_of"]


@dataclass(frozen=True, slots=True)
class AtCost:
    """One booked posting held at cost, as the mirror holds it: its numbers as the ledger's decimal text."""

    account: str
    commodity: str
    units: str
    cost: str | None  # per unit; None when the cost has no number
    cost_currency: str | None
    acquired: date | None
    label: str | None


@dataclass(frozen=True, slots=True)
class Lot:
    """One lot at the end of the day: units and cost per unit with the scale Beancount holds, and their product."""

    account: str
    commodity: str
    units: Decimal
    cost: Decimal | None
    cost_currency: str | None
    acquired: date | None
    label: str | None
    total_cost: Decimal | None


type _Key = tuple[str, str, Decimal | None, str | None, date | None, str | None]


class OpenLots:
    """`lots_of`, a posting at a time: a reader of several days adds each day's postings and asks again (S2532)."""

    __slots__ = ("_exact", "_held")

    def __init__(self) -> None:
        self._exact = exact_context()
        self._held: dict[_Key, tuple[Decimal, Decimal | None]] = {}  # the lot's units and its cost as last written

    def add(self, p: AtCost) -> int:
        """Adds one posting, in the load's order: 1 when it opens a lot, -1 when it empties one, else 0."""
        exact, held = self._exact, self._held
        units = _number(exact, p.units)
        cost = None if p.cost is None else _number(exact, p.cost)
        key: _Key = (p.account, p.commodity, cost, p.cost_currency, p.acquired, p.label)
        lot = held.get(key)
        if lot is None:
            if units != 0:
                held[key] = (units, cost)
                return 1
            return 0
        total = exact.add(lot[0], units)
        if total == 0:
            del held[key]
            return -1
        held[key] = (total, cost)
        return 0

    def lots(self) -> tuple[Lot, ...]:
        """The lots the postings added so far leave."""
        lots = [
            Lot(account, commodity, units, cost, currency, acquired, label, _product(self._exact, units, cost))
            for (account, commodity, _, currency, acquired, label), (units, cost) in self._held.items()
        ]
        return tuple(sorted(lots, key=_order))


def lots_of(postings: Iterable[AtCost]) -> tuple[Lot, ...]:
    """The lots the booked postings at cost leave, added in the order given (the load's). A number that is not a
    decimal raises `decimal.InvalidOperation`; an infinity or a NaN raises `ValueError`."""
    open_lots = OpenLots()
    for posting in postings:
        open_lots.add(posting)
    return open_lots.lots()


def _number(exact: Context, text: str) -> Decimal:
    value = exact.create_decimal(text)  # exact: the mirror's text, in a context that never rounds
    if not value.is_finite():
        msg = "a lot's number is not a finite number"
        raise ValueError(msg)
    return value


def _product(exact: Context, units: Decimal, cost: Decimal | None) -> Decimal | None:
    return None if cost is None else exact.multiply(units, cost)


def _order(lot: Lot) -> tuple[str, str, str, bool, Decimal, str, str]:
    """The `lots` table's order; a cost with no number before every number."""
    return (
        lot.account,
        lot.commodity,
        "" if lot.acquired is None else lot.acquired.isoformat(),
        lot.cost is not None,
        Decimal(0) if lot.cost is None else lot.cost,
        lot.cost_currency or "",
        lot.label or "",
    )
