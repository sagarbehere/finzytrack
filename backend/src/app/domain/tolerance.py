"""The tolerance of a `balance` check, as Beancount computes it: the main sidecar's one port of Beancount's
`beancount.ops.balance.get_balance_tolerance` (A-accounts T7, Finance meaning 8; S0328, RC1).

ADR-0024's amendment of 2026-12-14 (owner: "As recommended for all 5 open questions.", answering
`design/inbox/answered/20261214-tolerance-port-in-sidecar.md`, option 1) allows this second pinned port beside the
frontend's: it must reproduce every vector of the Beancount-generated `balance` family (`corpora/vectors/`,
`backend/tests/domain/test_tolerance.py`) and Beancount's own function on a generated grid
(`scripts/oracle/tests/test_tolerance_port.py`), so a Beancount upgrade that changes the rule fails the build. It is
the main sidecar's home of the `tolerance` concept (`scripts/concept_counters.py`); INV-02's rule is unchanged.

The rule, with its example: a check written `6992.00 EUR` tolerates `2 x 0.5 x 0.01 = 0.010` at the default
multiplier 0.5, so a ledger at 6,992.008 agrees and one at 6,992.02 does not; `6992.5` tolerates 0.1; `6992` (no
decimals) tolerates 0; `6992.00 ~ 0.1` tolerates 0.1. Beancount keeps a negative multiplier as written (every check
with decimals then fails), and so does this port.

The amount must be the number **as written** (its scale is the rule's input): the mirror's plain notation keeps it
(`rows.number`, `10.50` is not `10.5`). Pure: stdlib only, so the oracle test can load it by its path, and no state.
"""

from __future__ import annotations

import decimal
from decimal import Decimal

__all__ = ["balance_tolerance"]


# @concept tolerance
def balance_tolerance(amount: Decimal, multiplier: Decimal | None, explicit: Decimal | None) -> Decimal | None:
    """The tolerance Beancount allows a `balance` check of `amount` (as written): the `explicit` one (`~`) when
    written, else `multiplier x 2 x 10^exponent` for an amount written with decimals, else 0. None when it cannot be
    told: decimals were written, no `~`, and the ledger's multiplier is unknown (`ledger_profile.tolerance_multiplier`
    NULL: a plugin set something that is no number); never a guessed 0.5.

    Beancount's arithmetic in its order and in Python's default context (28 digits), so the result is the same number
    with the same scale (`0.010`, not `0.01`)."""
    if explicit is not None:
        return explicit
    if not amount.is_finite():
        msg = "a balance check's amount is a finite number"
        raise ValueError(msg)
    exponent = amount.as_tuple().exponent
    if not isinstance(exponent, int) or exponent >= 0:
        return Decimal(0)
    if multiplier is None:
        return None
    context = decimal.Context()  # Beancount runs in the default context; a fresh one each call (INV-11)
    twice = context.multiply(multiplier, Decimal(2))
    return context.multiply(Decimal(1).scaleb(exponent, context), twice)
