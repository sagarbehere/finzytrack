"""The one order of currencies (B-boards [UX4-D6]): the ledger's default currencies (`option "operating_currency"`) in
their listed order, then every other code A to Z; holdings' codes the same way (S2536).

The `ledger` step's rows, a dashboard's sorts of amounts, pivots, a card's lines and the list of currencies go by it.
Pure.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

__all__ = ["currency_order"]


def currency_order(operating: Iterable[str]) -> Callable[[str], tuple[int, str]]:
    """The key that sorts codes, for a ledger of these default currencies; one listed twice has its first place."""
    rank = {code: n for n, code in enumerate(dict.fromkeys(operating))}
    return lambda code: (rank.get(code, len(rank)), code)
