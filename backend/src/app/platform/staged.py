"""Staged state's kernel rules: one owner, one bound per caller and family (`design/specs/shared-layer.md` §2.8;
BL-0498 parts 1 and 2; A-import B.2 "One store, two families", JB-3; S0307).

**A family** is one kind of staged state (`import`, `reconcile`, `transactions-draft`) kept by the one session store
(`app.platform.sessions`): its folder under `local/<key>/`, the count bound declared here, and its own statechart
table (`Chart`), given by the slice that owns the family (Import's: `app.importing.session_family`, its chart in
`app.importing.core.session`). Every bound is declared once, in `BOUNDS`: a slice never states its own.

**The owner** is the caller that made the session, the same `PlanCaller` (kind, name, conversation, key id) as a
plan's proposer (S0286), compared with `PlanCaller.same` (S1006: an AI app is its key, whatever its name). **The
count** is per family and per count key (`count_key`): the window counts as one, an AI caller per its kind and key id
(the conversation is not counted apart: an app's threads share its four; the assistant and an owner written before
keys have no key id, and share one count of their kind). A call that would pass the bound is refused with the
family's `…_FULL` code, never by evicting another's state.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from app.platform.plans import PlanCaller

__all__ = [
    "BOUNDS",
    "MAX_DRAFT_BYTES",
    "SHRINK_HEADROOM",
    "Chart",
    "FamilyBound",
    "Row",
    "bound_for",
    "bytes_bound",
    "count_key",
]


@dataclass(frozen=True, slots=True)
class FamilyBound:
    """How many open sessions of `family` one caller may hold: the window `window` (None: the family bounds it
    otherwise, as Reconcile's one per account and commodity, RC2a), each AI caller `per_ai_client`."""

    family: str
    window: int | None
    per_ai_client: int
    max_bytes: int | None = None
    """The most bytes one session may hold, its edit log and its sources' drafts (None: no byte bound): a call that
    would pass it is refused before anything is written, unless it only takes away (S1012; owner, 2026-12-18: "Fixed
    64 MB cap is fine, go ahead."; the drafts counted since S1510 fix round 2)."""


MAX_DRAFT_BYTES: Final = 64 * 1024 * 1024
"""The byte bound of a Transactions draft and of an import: fixed, not a setting. A Transactions draft (S1012; the
owner's words above): far above a window's draft (a 5,000-step draft is a few MB); larger changes are one "all
matching" step, not each transaction listed. An import (owner, 2026-12-27: "Same 64 MiB cap (Rec.)"; S1510 fix round
2, SR-H2): well over 100,000 statement lines; every parse matches the import's lines again, so its cost is bounded
by this cap."""

SHRINK_HEADROOM: Final = 1024 * 1024
"""How far past its byte bound a call that only takes away may take a session's log: one request (the local API's
1 MiB guard), so an undo at the bound works and a loop of such calls stops (S1012 verifier r2, F-R2-2)."""

BOUNDS: Final = (
    FamilyBound("import", window=1, per_ai_client=4, max_bytes=MAX_DRAFT_BYTES),  # §2.8; the cap: S1510 fix round 2
    FamilyBound("reconcile", window=None, per_ai_client=4),  # §2.8 "The reconcile family": counted apart
    FamilyBound("transactions-draft", window=1, per_ai_client=1, max_bytes=MAX_DRAFT_BYTES),  # §2.8 (S1012)
)
"""Every stage family's bound, declared once (shared-layer §2.8; B-J12)."""


def bound_for(family: str, owner: PlanCaller) -> int | None:
    """The most open sessions of `family` that `owner` may hold; None when no count bounds it."""
    for b in BOUNDS:
        if b.family == family:
            return b.window if owner.kind == "window" else b.per_ai_client
    msg = f"no bound is declared for the stage family {family!r}"
    raise LookupError(msg)


def bytes_bound(family: str) -> int | None:
    """The most bytes one session of `family` may hold (`FamilyBound.max_bytes`)."""
    for b in BOUNDS:
        if b.family == family:
            return b.max_bytes
    msg = f"no bound is declared for the stage family {family!r}"
    raise LookupError(msg)


def count_key(owner: PlanCaller) -> tuple[str, str | None]:
    """Whose count a session falls in: the window's, or an AI caller's kind and key id (S1006: an AI app is its key,
    whatever its name; the assistant and an owner written before keys have none, and share one count of their kind)."""
    return ("window", None) if owner.kind == "window" else (owner.kind, owner.key)


@dataclass(frozen=True, slots=True)
class Row:
    """One transition: in `state`, `event` leads to `to`."""

    state: str
    event: str
    to: str


@dataclass(frozen=True, slots=True)
class Chart:
    """A family's statechart (one table, a test per row): its first state, its rows, and the states that end a
    session (its folder is then removed) and those that refuse a discard (`held`)."""

    first: str
    rows: tuple[Row, ...]
    ends: frozenset[str]
    held: frozenset[str]

    def __post_init__(self) -> None:
        pairs = [(r.state, r.event) for r in self.rows]
        if len(pairs) != len(set(pairs)):
            msg = "a statechart has one row per state and event"
            raise ValueError(msg)

    def to(self, state: str, event: str) -> str | None:
        """Where `event` leads from `state`; None when the table has no such row (the call is refused)."""
        for r in self.rows:
            if r.state == state and r.event == event:
                return r.to
        return None

    def states(self) -> frozenset[str]:
        return frozenset({self.first, *(r.state for r in self.rows), *(r.to for r in self.rows)})
