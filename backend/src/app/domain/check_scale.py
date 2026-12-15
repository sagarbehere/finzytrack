"""The scale a balance check is written with: never looser than its commodity's (A-accounts Finance meaning 8,
[L3-05, L3-09]; S2000).

A check's tolerance comes from the scale it is written with (`app.domain.tolerance`: `6992.5` tolerates 0.1 where
`6992.50` tolerates 0.01), so every check Finzytrack writes (Add balance check, Reconcile, an AI's) carries **at least
the commodity's scale**: the ledger's own display scale for it (`commodities.display_precision`, Beancount's
`dcontext`), else ISO 4217's minor unit (`app.domain.minor_units`), else 2. Trailing zeros are added and nothing is
ever rounded: a closing read as `6992.5` is written `6992.50`; a user who typed `6992.505` keeps it; `25` units at
scale 0 stay `25` (no point added, so no tolerance invented). The numbers are plain decimal text (`app.ops.fields`'
amount input); the padding is text, so the value never changes.
"""

from __future__ import annotations

from typing import Final

from app.domain.minor_units import minor_unit

__all__ = ["DEFAULT_SCALE", "at_scale", "check_scale"]

DEFAULT_SCALE: Final = 2
"""The scale of a commodity the ledger wrote no number in and ISO 4217 gives no minor unit."""


def check_scale(code: str, display_precision: int | None) -> int:
    """The least number of decimals a check of `code` is written with (the module's rule); `display_precision` is the
    mirror's for `code`, None when the ledger wrote no number in it."""
    if display_precision is not None:
        return display_precision
    unit = minor_unit(code)
    return DEFAULT_SCALE if unit is None else unit


def at_scale(number: str, digits: int) -> str:
    """`number` (plain decimal text) with trailing zeros added until it has at least `digits` decimals; never fewer
    decimals than written, never rounded."""
    whole, _, fraction = number.partition(".")
    if len(fraction) >= digits:  # scale 0 and no point included: nothing to add
        return number
    return f"{whole}.{fraction.ljust(digits, '0')}"
