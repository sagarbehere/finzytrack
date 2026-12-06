"""The sums of `transactions.totals`, pure (`design/specs/shared-layer.md` §5; S0231; Full weight: money).

- `by_root`: every posting of the selected transactions, summed per top-level account kind and commodity. Example:
  a card payment of 100.00 EUR split Groceries +70.00 and Household +30.00 gives Expenses +100.00 EUR and Liabilities
  -100.00 EUR. The roots add up to zero per commodity only when no posting carries a cost or a price: Beancount
  balances a transaction by weight, so buying `10 VTI {100 USD}` with cash gives Assets +10 VTI and Assets -1000 USD.
- `per_commodity`: the postings of one account (or subtree), summed per commodity: the drill-down headline (70.00 in
  the example, filtered on Groceries).

Each sum is exact (`app.domain.money.exact_sum`). The kind is the mirror's canonical one (ADR-0024; under custom root
names `Vermoegen` is `Assets`); a posting whose root the mirror could not map keeps its root as written. Order:
the five kinds in the balance sheet's order, then any other root by name; commodities by code.
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from typing import Final

from app.domain.accounts import KINDS
from app.domain.money import exact_sum
from app.mirror.listing import PostingAmount

__all__ = ["KIND_ORDER", "by_root", "per_commodity"]

KIND_ORDER: Final = KINDS
"""The order the totals list the mirror's canonical kinds in (a display order; the kind itself is the mirror's; one
home, `app.domain.accounts`, S0251)."""


def _rank(root: str) -> tuple[int, str]:
    return (KIND_ORDER.index(root), "") if root in KIND_ORDER else (len(KIND_ORDER), root)


def by_root(amounts: Iterable[PostingAmount]) -> list[tuple[str, str, Decimal]]:
    """(root, commodity, total) for every root and commodity the postings hold, in the module's order."""
    groups: dict[tuple[str, str], list[str]] = {}
    for a in amounts:
        groups.setdefault((a.root, a.commodity), []).append(a.amount)
    keys = sorted(groups, key=lambda k: (_rank(k[0]), k[1]))
    return [(root, commodity, exact_sum(groups[(root, commodity)])) for root, commodity in keys]


def per_commodity(amounts: Iterable[PostingAmount]) -> list[tuple[str, Decimal]]:
    """(commodity, total) for every commodity the postings hold, by code."""
    groups: dict[str, list[str]] = {}
    for a in amounts:
        groups.setdefault(a.commodity, []).append(a.amount)
    return [(commodity, exact_sum(groups[commodity])) for commodity in sorted(groups)]
