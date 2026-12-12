"""The canonical account kinds, in the balance sheet's order (ADR-0024).

An account's kind is the mirror's `account_kind` (computed from the ledger's root options in the engine, under custom
root names too); nothing here derives a kind from a name. This module holds only the five kinds' names and their one
display order, shared by the totals (`app.transactions.totals`, S0231) and the Activity list's net effect
(`app.changes.activity`, S0251). No kind carries a sign meaning (S0306, BL-0520; MR14, owner 2026-12-12: "never, ever
assume that all numbers of a particular account have a particular sign"): S0263's `Sense` is gone.
"""

from __future__ import annotations

from typing import Final, Literal

__all__ = ["KINDS", "AccountKind"]

type AccountKind = Literal["Assets", "Liabilities", "Equity", "Income", "Expenses"]
KINDS: Final[tuple[AccountKind, ...]] = ("Assets", "Liabilities", "Equity", "Income", "Expenses")
"""The five kinds in the balance sheet's order: the order the totals and a change's net effect list them in."""
