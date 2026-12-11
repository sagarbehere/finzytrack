"""The one "undone" rule, pure (S0261, S-W2 part W2a, BL-0450; `design/specs/shared-layer.md` §3.1, §3.3;
`design/specs/verticals/S-U2-changes-activity.md` B.2 item 7, the technical review's T2; INV-13, INV-22).

**Scope** (owner, 2026-12-07, in session: "Undo once, no redo (Recommended)", offered as: "Cheapest and Cleanest. Each
change can be undone once, one change at a time; an undo itself can't be undone (to get it back, re-apply or ask the
agent again). 'Undo everything this agent did' becomes undoing them one by one, newest first. The 'undone' rule becomes
trivial and most edge cases disappear; saves about 1-2 days plus likely fix rounds. Recommended because the extras are
what's costly and they aren't needed for agent safety; redo and sets can return in a later version if you miss
them."). Every undo names exactly one change, and no undo is ever undone.

`undone_of` answers, for every change of a workspace's trail, whether it is **undone** (True), **not undone** (False)
or **cannot tell** (None), the undo that makes it so (`by`), and why Undo may not be offered for it (`refused`, None:
it may). `changes.list` and `changes.get` answer it; W2c's `changes.propose_undo` refuses by it (one rule, never two).
Nothing here reads a file or the clock.

**The rule**, over the changes in the trail's order (`seq`, then the change id; never the clock, which can step back).
A change X is undone when an `applied` undo placed after it names it; else cannot tell when an `unknown` or `pending`
undo names it (a save cut off, or one under way), or when a record by a newer Finzytrack lies after it (its `undoes`
is not read: it may be an undo of X, or of X's undo); else not undone. A `not_applied` undo is ignored. An applied undo
of X that a record may have undone (one names it, or a newer record follows it) also makes X "cannot tell".

**Records this build never writes** (none exists outside tests; Finzytrack is to refuse each, W2c): a record that names
several changes, names an undo, or names X from a place not after X's says "cannot tell" for each change it names,
unless it was not applied. A name of a change not in the trail is nothing to answer.

**`by`**: the applied undo (the newest, if several) when X is undone; the newest record that makes it "cannot tell"
otherwise (an undo whose outcome is not known, or a newer record, whose row says `newer`: its cause differs and it
lasts as long as X is kept); else None.

**`refused`**, the first that holds: `not_applied` (nothing to undo), `not_settled` (its own outcome is `unknown`,
`pending` or `queued`), `newer` (its record was written by a newer Finzytrack, which alone can read it), `an_undo` (an
undo cannot be undone), `undone`, `newer_after` (S0300, BL-0465; owner, 2026-12-08, S0267 policy 4: "Specific reason
now (Cleanest)": it cannot tell whether it is undone only because a record by a newer Finzytrack lies after it, so
only that build can tell), `cannot_tell` (whether it is undone, for any other cause: an undo of it whose outcome is
not known, or a record this build never writes); else None. With both causes it says `cannot_tell`: an undo of it cut
off in this build is a fact the newer build cannot settle either.

Stated limits (records set aside as damaged: a disk fault or another program in the app folder, ADR-0062; S0240 round
4's V4-2 and the owner's "Stated limit (Recommended)"): a set-aside undo is not seen, so what it undid reads "not
undone" though its effect is gone. S-W2's undo must refuse an inverse whose removed text is already gone or whose
inserted text is already there (W2b-W2c: BL-0451, BL-0452). An undo whose record is being written reads absent for that
moment (S0240 round 3), so its change reads "not undone" until the record is there (W2d's memory answers
`CHANGE_NOT_SETTLED` for an undo in flight, T9). The trim keeps the newest changes and never this session's (S0244),
so it never removes an undo while keeping what it undid.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from app.platform.trail import Newer
from app.workspaces.applies import Listed, Status

__all__ = ["Refused", "Undone", "refused_of", "undone_of"]

type Refused = Literal["not_applied", "not_settled", "newer", "an_undo", "undone", "newer_after", "cannot_tell"]


@dataclass(frozen=True, slots=True)
class Undone:
    """Whether a change is undone (None: cannot tell), the change that makes it so, and why Undo may not be offered
    (None: it may; the module's docstring)."""

    state: bool | None
    by: str | None
    refused: Refused | None
    after_newer: bool = False
    """S0300 (BL-0465): it cannot tell only because a newer Finzytrack's record lies after it (`newer_after`)."""


def refused_of(
    status: Status, *, newer: bool, an_undo: bool, state: bool | None, after_newer: bool = False
) -> Refused | None:
    """Why Undo may not be offered for a change with this status, record and state (the module's docstring);
    `after_newer`: a state of None has the newer record after it as its only cause."""
    if status == "not_applied":
        return "not_applied"
    if status != "applied":
        return "not_settled"
    if newer:
        return "newer"
    if an_undo:
        return "an_undo"
    if state is None:
        return "newer_after" if after_newer else "cannot_tell"
    return "undone" if state is True else None


def undone_of(listed: Iterable[Listed]) -> dict[str, Undone]:
    """Every change's answer by the rule (the module's docstring), by change id."""
    order = sorted(listed, key=lambda c: (c.seq, c.change_id))
    at = {c.change_id: i for i, c in enumerate(order)}
    named: dict[int, list[tuple[int, bool]]] = {}  # change -> (record naming it, regular?)
    for j, c in enumerate(order):
        if isinstance(c.summary, Newer) or c.status == "not_applied":
            continue
        names = [at[n] for n in dict.fromkeys(c.summary.undoes) if n in at]
        for i in names:
            target = order[i].summary
            regular = len(c.summary.undoes) == 1 and i < j and not (isinstance(target, Newer) or target.undoes)
            named.setdefault(i, []).append((j, regular))
    newest = max(
        (j for j, c in enumerate(order) if isinstance(c.summary, Newer) and c.status != "not_applied"), default=-1
    )
    out: dict[str, Undone] = {}
    for i, c in enumerate(order):
        # an applied undo is sure unless a record may undo it: one that names it, or a newer build's after it
        sure = [
            j
            for j, regular in named.get(i, ())
            if regular and order[j].status == "applied" and j > newest and j not in named
        ]
        maybe = [j for j, _ in named.get(i, ()) if j not in sure] + ([newest] if newest > i else [])
        state, by = (True, max(sure)) if sure else (None, max(maybe)) if maybe else (False, None)
        # S0300 (BL-0465): every record naming it would be sure but for a newer record after it
        after_newer = state is None and all(
            regular and order[j].status == "applied" and j not in named for j, regular in named.get(i, ())
        )
        s = c.summary
        unread = isinstance(s, Newer)
        an_undo = not isinstance(s, Newer) and bool(s.undoes)
        refused = refused_of(c.status, newer=unread, an_undo=an_undo, state=state, after_newer=after_newer)
        out[c.change_id] = Undone(state, None if by is None else order[by].change_id, refused, after_newer)
    return out
