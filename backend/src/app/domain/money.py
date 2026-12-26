"""Money in the main sidecar: exact sums of the ledger's decimal texts, and the plain notation the wire carries
(INV-06; ADR-0023; ADR-0038's amendment S7: "no exponent, no grouping"; shared-layer §5 "Money"; S0231).

- `plain(d)` writes a number in plain positional notation with the scale it has: `0.00000000`, never `0E-8`; `100`,
  never `1E+2`. It is the sidecar's one home of the `number-format` concept (the engine's is the mirror's
  `values.number`; `scripts/concept_counters.py`), so the wire and the mirror write numbers alike.
- `PLAIN_NOTATION` is the shape of that notation on the wire (S0238 round 2).
- `exact_sum(texts)` adds decimal texts with no rounding: the context's precision is the largest `decimal` allows, and
  an inexact or rounded step raises (`decimal.Inexact`), so a total is exact or is not given. A sum that is zero is
  `0` with the scale of its terms, never `-0` (it starts from `Decimal(0)`, and `-0 + 0` is `0`).
"""

from __future__ import annotations

import decimal
from collections.abc import Iterable
from decimal import Decimal
from typing import Final

__all__ = ["PLAIN_NOTATION", "exact_context", "exact_sum", "plain"]

PLAIN_NOTATION: Final = r"^-?[0-9]+(\.[0-9]+)?$"
"""The wire's plain notation of a number (`-?digits[.digits]`: no exponent, no grouping, no digit cap), the shape
`plain` writes; one definition for the operations' amount inputs (`app.ops.fields.AmountInput`) and the activity
trail's records (`app.platform.trail`, S0238 round 2, R2-3). It reads no number: the sums use `Decimal`."""


def exact_context() -> decimal.Context:
    """A context whose additions never round: what cannot be exact raises (a new one per use: a context is mutable,
    so none is kept at module level, INV-11)."""
    return decimal.Context(
        prec=decimal.MAX_PREC,
        Emax=decimal.MAX_EMAX,
        Emin=decimal.MIN_EMIN,
        traps=[decimal.InvalidOperation, decimal.Inexact, decimal.Rounded, decimal.Overflow, decimal.DivisionByZero],
    )


def exact_sum(texts: Iterable[str]) -> Decimal:
    """The exact sum of decimal texts (the mirror's amounts). A text that is not a decimal number raises
    `decimal.InvalidOperation`; an infinity or a NaN raises `ValueError`."""
    exact = exact_context()
    total = Decimal(0)
    for text in texts:
        value = exact.create_decimal(text)  # exact: the mirror's text, in a context that never rounds
        if not value.is_finite():
            msg = "an amount is not a finite number"
            raise ValueError(msg)
        total = exact.add(total, value)
    return total


# @concept number-format
def plain(value: Decimal) -> str:
    """Plain positional notation with the scale the number has (`format(d, "f")`, as the engine's `values.number`)."""
    return format(value, "f")
