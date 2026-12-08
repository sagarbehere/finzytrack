"""The canonical account kinds, in the balance sheet's order (ADR-0024).

An account's kind is the mirror's `account_kind` (computed from the ledger's root options in the engine, under custom
root names too); nothing here derives a kind from a name. This module holds only the five kinds' names and their one
display order, shared by the totals (`app.transactions.totals`, S0231) and the Activity list's net effect
(`app.changes.activity`, S0251); and (S0263, S-U2 D3) each kind's `Sense`, which plain words a change of its balance
takes on a change's page ("has … more", "says you owe … more", "the balance is … higher"), so the window draws them
without naming a kind (ADR-0024; the frontend's `[EP-23]` lint).
"""

from __future__ import annotations

from typing import Final, Literal

__all__ = ["KINDS", "SENSES", "AccountKind", "Sense", "sense_of"]

type AccountKind = Literal["Assets", "Liabilities", "Equity", "Income", "Expenses"]
KINDS: Final[tuple[AccountKind, ...]] = ("Assets", "Liabilities", "Equity", "Income", "Expenses")
"""The five kinds in the balance sheet's order: the order the totals and a change's net effect list them in."""

type Sense = Literal["held", "owed", "flow"]
SENSES: Final[tuple[Sense, ...]] = ("held", "owed", "flow")
"""`held`: what the account has (Assets); `owed`: what the person owes (Liabilities); `flow`: the neutral "the balance
is … higher/lower", for Income, Expenses and Equity."""

_SENSE_BY_PLACE: Final[tuple[Sense, ...]] = ("held", "owed", "flow", "flow", "flow")
"""Each kind's sense, by its place in `KINDS` (no second list of the kinds' names). Equity takes `flow`'s neutral words
(S0263 fix round 1, finance red team F1: Equity is credit-normal, so `held`'s "has … more" read backwards; owner,
2026-12-07: "Neutral words (Cheapest, Recommended)")."""


def sense_of(kind: AccountKind | None) -> Sense | None:
    """The sense of `kind`'s balance; None when the kind is not known."""
    return None if kind is None else _SENSE_BY_PLACE[KINDS.index(kind)]
