"""Money in the main sidecar: exact sums of the ledger's decimal texts, and the plain notation the wire carries
(INV-06; ADR-0023; ADR-0038's amendment S7: "no exponent, no grouping"; shared-layer §5 "Money"; S0231).

- `plain(d)` writes a number in plain positional notation with the scale it has: `0.00000000`, never `0E-8`; `100`,
  never `1E+2`. It is the sidecar's one home of the `number-format` concept (the engine's is the mirror's
  `values.number`; `scripts/concept_counters.py`), so the wire and the mirror write numbers alike.
- `PLAIN_NOTATION` is the shape of that notation on the wire (S0238 round 2).
- `exact_sum(values)` adds decimal texts or `Decimal`s with no rounding: the context's precision is the largest
  `decimal` allows, and an inexact or rounded step raises (`decimal.Inexact`), so a total is exact or is not given. A
  sum that is zero is `0` with the scale of its terms, never `-0` (it starts from `Decimal(0)`, and `-0 + 0` is `0`).
  Built-in `sum` of `Decimal`s adds in the thread's context, Python's default of 28 digits, and rounds silently (S1503,
  the broad review's E-6: `-Decimal('1234567890123456789012345678.91')` is `-1234567890123456789012345679`);
  `scripts/check_money_dates.py` refuses it with a `Decimal` start.
- `percent_of(part, whole, places)` is a share as a percentage, rounded half to even once, from the exact quotient
  (S2537): a `Decimal` division rounds to its context first, so a share just above a tie would become the tie.
- `is_amount(text)` says whether a text is a number in that notation, as the mirror writes the ledger's.
- `negated(d)` turns a sign exactly (`copy_negate`, exact at any length; unary minus rounds to the context), a zero
  staying a zero without a sign.
- `MAX_AMOUNT_DIGITS` is the most digits an amount may have (64): what the engine's mirror sums exactly (its exact
  context) and what the operations accept (`app.ops.fields`) and the import's readers read (`app.domain.parse`,
  `amount_too_long`), so an imported amount is held to the bound a typed one is.
"""

from __future__ import annotations

import decimal
import re
from collections.abc import Iterable
from decimal import Decimal
from fractions import Fraction
from typing import Final

__all__ = [
    "MAX_AMOUNT",
    "MAX_AMOUNT_DIGITS",
    "PLAIN_NOTATION",
    "exact_context",
    "exact_sum",
    "is_amount",
    "negated",
    "percent_of",
    "plain",
]

MAX_AMOUNT_DIGITS: Final = 64
"""The most digits an amount may have (module docstring)."""

MAX_AMOUNT: Final = 2 * MAX_AMOUNT_DIGITS
"""The most characters of an amount's text, given or read: its digits with its sign and point, or a sum of many."""

PLAIN_NOTATION: Final = r"^-?[0-9]+(\.[0-9]+)?$"
"""The wire's plain notation of a number (`-?digits[.digits]`: no exponent, no grouping, no digit cap), the shape
`plain` writes; one definition for the operations' amount inputs (`app.ops.fields.AmountInput`) and the activity
trail's records (`app.platform.trail`, S0238 round 2, R2-3) and `is_amount`. It reads no number: the sums use
`Decimal`."""


def is_amount(text: str) -> bool:
    """Whether `text` is a number in the wire's plain notation, as the ledger's amounts are. Judged
    on the text: a number made of `1E+1000000000` would be written out as a billion digits (S2514 RT-H1)."""
    return len(text) <= MAX_AMOUNT and re.fullmatch(PLAIN_NOTATION, text) is not None


def exact_context() -> decimal.Context:
    """A context whose additions never round: what cannot be exact raises (a new one per use: a context is mutable,
    so none is kept at module level, INV-11)."""
    return decimal.Context(
        prec=decimal.MAX_PREC,
        Emax=decimal.MAX_EMAX,
        Emin=decimal.MIN_EMIN,
        traps=[decimal.InvalidOperation, decimal.Inexact, decimal.Rounded, decimal.Overflow, decimal.DivisionByZero],
    )


def exact_sum(values: Iterable[str | Decimal]) -> Decimal:
    """The exact sum of decimal texts (the mirror's amounts) or `Decimal`s. A text that is not a decimal number raises
    `decimal.InvalidOperation`; an infinity or a NaN raises `ValueError`."""
    exact = exact_context()
    total = Decimal(0)
    for text in values:
        value = exact.create_decimal(text)  # exact: a text or a Decimal, in a context that never rounds
        if not value.is_finite():
            msg = "an amount is not a finite number"
            raise ValueError(msg)
        total = exact.add(total, value)
    return total


def percent_of(part: str, whole: str, places: int) -> Decimal:
    """`part` as a percentage of `whole` (decimal texts, `whole` not zero) with `places` decimals, rounded half to even
    (ADR-0023) once: `round` of a `Fraction` is exact, and what it gives is written as it is. A zero has no sign."""
    return Decimal(f"{round(Fraction(part) / Fraction(whole) * 100, places):.{places}f}")


def negated(value: Decimal) -> Decimal:
    """`-value` exactly (`copy_negate`), except that a zero stays a zero without a sign."""
    return value.copy_negate() if value != 0 else value.copy_abs()


# @concept number-format
def plain(value: Decimal) -> str:
    """Plain positional notation with the scale the number has (`format(d, "f")`, as the engine's `values.number`)."""
    return format(value, "f")
