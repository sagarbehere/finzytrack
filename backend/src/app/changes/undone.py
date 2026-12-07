"""The one "undone" rule, pure (S0261, S-W2 part W2a, BL-0450; `design/specs/shared-layer.md` §3.1, §3.3;
`design/specs/verticals/S-U2-changes-activity.md` B.2 item 7, the technical review's T2; INV-13, INV-22).

`undone_of` answers, for every change of a workspace's trail, whether it is **undone** (True), **not undone** (False)
or **cannot tell** (None), which change makes it so (`by`), and whether its **one undo is spent** (`spent`).
`changes.list` and `changes.get` answer it; W2c's `changes.propose_undo` refuses by it (one rule, never two). Nothing
here reads a file or the clock.

**The rule**, in three values (yes, no, cannot tell), over the changes ordered by their place in the trail (`seq`,
then the change id: the list's order, never the clock, which can step back). For a change X, each change U placed
after X whose record names X in `undoes` votes `saved(U) ∧ ¬undone(U)`, where `saved` is yes for `applied`, no for
`not_applied` and cannot tell for `unknown` and `pending` (a save cut off, or one under way). X is undone when any
vote is yes, not undone when every vote is no (or there is none), else cannot tell. So a redo (an undo of the undo)
makes X not undone again, a not-applied undo is ignored, and an undo whose outcome is not known leaves X "cannot tell"
unless another applied, not-undone undo names it.

**One undo per change** (owner, 2026-12-07, in session: "Limit redo by policy", offered as: "Also forbid the chain:
once a change has been undone and redone, its original can't be undone again; you undo the redo instead. The rule
stays exact. Removes one way to undo, and costs a design amendment plus one more refusal text."). Without it the
record chain can say "not undone" for a change whose effect is gone (S0261's data-safety red team, RT-1 to RT-3: add,
undo, redo, then undo the add again; an Undo trusting the rule would remove a transaction twice or insert a duplicate).
`spent` is True when a record names X and may have saved (`applied`, `unknown`, `pending`; a not-applied undo spends
nothing), whatever happened to that undo since; None when no record names it so but a record by a newer Finzytrack
after X may have saved (its `undoes` is not read); else False. W2c refuses to undo a spent change ("undo the redo
instead") and one whose `spent` cannot be told. So every change has at most one undo that may have saved, the chains
are linear (a change, its undo, the redo, the undo of the redo …), each change's state is a formula that reads each
outcome once, and the three-valued pass is exact: it says "cannot tell" only when an unknown outcome would change the
answer (the property tests check it against a model of every world and of the ledger's entries).

**Records it cannot read the names of.** A record by a newer Finzytrack (S0256: only its time and place are read)
placed after X may name X, so it votes `cannot tell ∧ saved ∧ ¬undone`: cannot tell, unless it was not applied or is
itself undone. Its "cannot tell" has another cause than a cut-off undo (`by` names the newer record, whose list row
says `newer`), and it lasts as long as X is kept. A record that names X from a place not after X's (or names itself)
was not written by Finzytrack (an undo names changes that existed when it was proposed, which hold earlier places), so
its vote is cannot tell, never a guess either way; it still spends X. A name of a change not in the trail is nothing
to answer.

**`by`**: the newest change whose vote is yes when X is undone (the undo to link to), the newest whose vote is cannot
tell when X cannot tell (the undo, or the newer record, to open), else None.

Each undo is placed after what it undoes, so one pass judges the changes newest first, each once: linear in the trail
and the names its records hold.

Stated limits (records set aside as damaged: a disk fault or another program in the app folder, ADR-0062; S0240 round
4's V4-2 and the owner's "Stated limit (Recommended)"), in both directions: a set-aside undo is not seen, so what it
undid reads "not undone" and not spent though its effect is gone; a set-aside redo is not seen, so the change it
redid reads "undone" though its effect is back, and the undo it undid reads "not undone" though its effect is gone.
S-W2's undo must refuse an inverse whose removed text is already gone or whose inserted text is already there
(W2b-W2c: BL-0451, BL-0452). An undo whose record is being written reads absent for that moment (S0240 round 3), so
its change reads "not undone" until the record is there (W2d's memory answers `CHANGE_NOT_SETTLED` for an undo in
flight, T9). The trim keeps the newest changes and never this session's (S0244), so it never removes an undo while
keeping what it undid.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from app.platform.trail import Newer
from app.workspaces.applies import Listed

__all__ = ["Undone", "undone_of"]

type Tri = bool | None
"""Three values: True yes, False no, None cannot tell."""


@dataclass(frozen=True, slots=True)
class Undone:
    """Whether a change is undone (None: cannot tell), the change that makes it so, and whether its one undo is spent
    (None: cannot tell; the module's docstring)."""

    state: bool | None
    by: str | None
    spent: bool | None


def _and(a: Tri, b: Tri) -> Tri:
    if a is False or b is False:
        return False
    return True if a is True and b is True else None


def _not(a: Tri) -> Tri:
    return None if a is None else not a


def _saved(c: Listed) -> Tri:
    match c.status:
        case "applied":
            return True
        case "not_applied":
            return False
        case _:  # unknown, pending (and queued, which has no record)
            return None


def undone_of(listed: Iterable[Listed]) -> dict[str, Undone]:
    """Every change's answer by the rule (the module's docstring), by change id: one pass, newest first (each undo is
    placed after what it undoes)."""
    order = sorted(listed, key=lambda c: (c.seq, c.change_id))
    at = {c.change_id: i for i, c in enumerate(order)}
    namers: dict[int, list[int]] = {}
    for j, c in enumerate(order):
        if not isinstance(c.summary, Newer):
            for name in dict.fromkeys(c.summary.undoes):
                if name in at:
                    namers.setdefault(at[name], []).append(j)
    saved = [_saved(c) for c in order]
    states: list[Tri] = [False] * len(order)
    out: dict[str, Undone] = {}
    newer_votes: int | None = None  # the newest newer-build record after the change judged whose vote is not no
    newer_spends = False  # a newer-build record after the change judged that may have saved
    for i in range(len(order) - 1, -1, -1):
        named = namers.get(i, ())
        votes = [(j, None if j <= i else _and(saved[j], _not(states[j]))) for j in named]
        if newer_votes is not None:
            votes.append((newer_votes, None))
        yes = [j for j, v in votes if v is True]
        maybe = [j for j, v in votes if v is None]
        states[i], by = (True, max(yes)) if yes else (None, max(maybe)) if maybe else (False, None)
        spent = True if any(saved[j] is not False for j in named) else None if newer_spends else False
        out[order[i].change_id] = Undone(states[i], None if by is None else order[by].change_id, spent)
        if isinstance(order[i].summary, Newer) and saved[i] is not False:
            newer_spends = True
            if newer_votes is None and _not(states[i]) is not False:
                newer_votes = i
    return out
