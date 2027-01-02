"""The scale a balance check is written with: never looser than its commodity's (A-accounts Finance meaning 8,
[L3-05, L3-09]; S2000).

A check's tolerance comes from the scale it is written with (`app.domain.tolerance`: `6992.5` tolerates 0.1 where
`6992.50` tolerates 0.01), so every check Finzytrack writes (Add balance check, Reconcile, an AI's) carries **at least
the commodity's scale**. Owner, 2026-12-16: "ISO for currencies (Recommended)" (red team RF-2, RF-3, S2000 round 2):
**money** (a code that is no security by conventions §1's rule, `app.domain.securities`) is written at its ISO 4217
minor unit (`app.domain.minor_units`: CHF 2, JPY 0, KWD 3), whatever the ledger's habit; **a security, or money ISO
gives no minor unit** (an operating currency of the ledger's own, a withdrawn currency), at the ledger's own display
scale for it (`commodities.display_precision`, Beancount's `dcontext`: its most common precision), else 2. The
ledger's most common precision is a habit, not the currency's: a ledger that writes CHF as whole numbers would make
`291.5` tolerate 0.1 (a check 0.08 off passes), and price lines at 4 decimals would make GBP's `996.30` tolerate
0.0001 (a check Beancount passes as typed fails). Trailing zeros are added and nothing is ever rounded: a closing
read as `6992.5` is written `6992.50`; a user who typed `6992.505` keeps it; `25` units at scale 0 stay `25` (no
point added, so no tolerance invented). The numbers are plain decimal text (`app.ops.fields`' amount input); the
padding is text, so the value never changes.
"""

from __future__ import annotations

from typing import Final

from app.domain.minor_units import minor_unit
from app.domain.money import MAX_AMOUNT_DIGITS

__all__ = ["DEFAULT_SCALE", "at_scale", "check_scale", "past_the_cap"]

DEFAULT_SCALE: Final = 2
"""The scale of a commodity the ledger wrote no number in and ISO 4217 gives no minor unit."""


def check_scale(code: str, display_precision: int | None, *, money: bool) -> int:
    """The least number of decimals a check of `code` is written with (the module's rule); `display_precision` is the
    mirror's for `code`, None when the ledger wrote no number in it; `money`: `code` is no security."""
    unit = minor_unit(code) if money else None
    if unit is not None:
        return unit
    return DEFAULT_SCALE if display_precision is None else display_precision


def at_scale(number: str, digits: int) -> str:
    """`number` (plain decimal text) with trailing zeros added until it has at least `digits` decimals; never fewer
    decimals than written, never rounded."""
    whole, _, fraction = number.partition(".")
    if len(fraction) >= digits:  # scale 0 and no point included: nothing to add
        return number
    return f"{whole}.{fraction.ljust(digits, '0')}"


def past_the_cap(written: str) -> bool:
    """Whether a check's number as written (`at_scale`) has more digits than the engine takes (`MAX_AMOUNT_DIGITS`):
    the one cap `reconcile.propose_check` and `reconcile.check_draft` refuse at the amount (S2009 fix round 1, F4)."""
    return sum(c.isdigit() for c in written) > MAX_AMOUNT_DIGITS
