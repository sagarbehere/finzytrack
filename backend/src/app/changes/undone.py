"""The one "undone" rule, pure (S0261, S-W2 part W2a, BL-0450; `design/specs/shared-layer.md` §3.1, §3.3;
`design/specs/verticals/S-U2-changes-activity.md` B.2 item 7, the technical review's T2; INV-13, INV-22).

`undone_of` answers, for every change of a workspace's trail, whether it is **undone** (True), **not undone** (False)
or **cannot tell** (None), and which change makes it so (`by`). `changes.list` and `changes.get` answer it; W2c's
`changes.propose_undo` refuses by it (one rule, never two). Nothing here reads a file or the clock.

**The rule**, in three values (yes, no, cannot tell), over the changes ordered by their place in the trail (`seq`,
then the change id: the list's order, never the clock, which can step back). For a change X, each change U placed
after X whose record names X in `undoes` votes `saved(U) ∧ ¬undone(U)`, where `saved` is yes for `applied`, no for
`not_applied` and cannot tell for `unknown` and `pending` (a save cut off, or one under way). X is undone when any
vote is yes, not undone when every vote is no (or there is none), else cannot tell. So a redo (an undo of the undo)
makes X not undone again, a not-applied undo is ignored, and an undo whose outcome is not known leaves X "cannot tell"
unless another applied, not-undone undo names it.

**Records it cannot read the names of.** A record by a newer Finzytrack (S0256: only its time and place are read)
placed after X may name X, so it votes `cannot tell ∧ saved ∧ ¬undone`: cannot tell, unless it was not applied or is
itself undone. A record that names X from a place not after X's (or names itself) was not written by Finzytrack (an
undo names changes that existed when it was proposed, which hold earlier places), so its vote is cannot tell, never a
guess either way. A name of a change not in the trail is nothing to answer.

**Exact** (S0261's exactness property found the three-valued pass alone too cautious): one undo of a redo and of a
re-undo, cut off, leaves the change undone whether it saved or not, yet each vote alone is "cannot tell". So with up to
`MAX_OPEN_UNDOS` undos whose outcome is not known (an `unknown` or `pending` change whose record names a change of the
trail), each is judged saved and not saved, one pass per world, and an answer every world agrees on is given; any
other answer is the three-valued pass's. Above the bound the three-valued pass alone answers: never wrong, but it may
say "cannot tell" where every world agrees (a stated limit; such undos are rare, since settling at open, S0259, tells
most cut-off saves). A newer record's names are never enumerated: it stays "cannot tell" in every world.

**`by`**: the newest change whose vote is yes when X is undone (the undo to link to), the newest whose vote is cannot
tell when X cannot tell (the undo to open), else None. When only the worlds agree X is undone, it is the newest
applied change that votes yes in some world (one exists: in the world where no open undo saved, an applied one votes
yes).

Each undo is placed after what it undoes, so a pass judges the changes newest first, each once: linear in the trail and
the names its records hold.

Stated limits: an undo whose pending record was set aside as damaged is not in the trail, so what it undid reads "not
undone" (a disk fault or another program in the app folder, ADR-0062; S0240 round 4's V4-2 and the owner's "Stated
limit (Recommended)"; S-W2's undo is to refuse an inverse whose text is gone, and never to apply the unique-text
fallback without a preview, W2b-W2c); an undo whose record is being written reads absent for that moment (S0240
round 3), so its change reads "not undone" until the record is there (W2d's memory answers `CHANGE_NOT_SETTLED` for an
undo in flight, T9). The trim keeps the newest changes and never this session's (S0244), so it never removes an undo
while keeping what it undid.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from app.platform.trail import Newer
from app.workspaces.applies import Listed

__all__ = ["MAX_OPEN_UNDOS", "Undone", "undone_of"]

type Tri = bool | None
"""Three values: True yes, False no, None cannot tell."""
type _Verdict = tuple[Tri, int | None]

MAX_OPEN_UNDOS: Final = 8
"""The most undos whose outcome is not known that are judged world by world (2^8 passes over the trail); above it the
one three-valued pass answers, which may say "cannot tell" where every world agrees (the module's docstring)."""


@dataclass(frozen=True, slots=True)
class Undone:
    """Whether a change is undone (None: cannot tell), and the change that makes it so (the module's docstring)."""

    state: bool | None
    by: str | None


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


def _judge(order: Sequence[Listed], namers: Mapping[int, Sequence[int]], saved: Sequence[Tri]) -> list[_Verdict]:
    """Every change's state and `by` (an index), in three values, with `saved` the outcome of each change: one pass,
    newest first (each undo is placed after what it undoes)."""
    out: list[_Verdict] = [(False, None)] * len(order)
    newer_after: int | None = None  # the newest record by a newer build placed after the change judged, voting not no
    for i in range(len(order) - 1, -1, -1):
        votes = [(j, None if j <= i else _and(saved[j], _not(out[j][0]))) for j in namers.get(i, ())]
        if newer_after is not None:
            votes.append((newer_after, None))
        yes = [j for j, v in votes if v is True]
        maybe = [j for j, v in votes if v is None]
        out[i] = (True, max(yes)) if yes else (None, max(maybe)) if maybe else (False, None)
        newer = isinstance(order[i].summary, Newer)
        if newer_after is None and newer and _and(saved[i], _not(out[i][0])) is not False:
            newer_after = i
    return out


def undone_of(listed: Iterable[Listed]) -> dict[str, Undone]:
    """Every change's answer by the rule (the module's docstring), by change id."""
    order = sorted(listed, key=lambda c: (c.seq, c.change_id))
    at = {c.change_id: i for i, c in enumerate(order)}
    namers: dict[int, list[int]] = {}
    for j, c in enumerate(order):
        if not isinstance(c.summary, Newer):
            for name in dict.fromkeys(c.summary.undoes):
                if name in at:
                    namers.setdefault(at[name], []).append(j)
    saved = [_saved(c) for c in order]
    base = _judge(order, namers, saved)
    open_undos = [j for j, c in enumerate(order) if saved[j] is None and _names(c, at)]
    verdicts = base
    if 0 < len(open_undos) <= MAX_OPEN_UNDOS:
        verdicts = _over_worlds(order, namers, saved, open_undos, base)
    return {
        c.change_id: Undone(v, None if by is None else order[by].change_id)
        for c, (v, by) in zip(order, verdicts, strict=True)
    }


def _names(c: Listed, at: Mapping[str, int]) -> bool:
    return not isinstance(c.summary, Newer) and any(name in at for name in c.summary.undoes)


def _over_worlds(
    order: Sequence[Listed],
    namers: Mapping[int, Sequence[int]],
    saved: Sequence[Tri],
    open_undos: Sequence[int],
    base: Sequence[_Verdict],
) -> list[_Verdict]:
    """The answers every world agrees on: each undo whose outcome is not known saved or not (the module's docstring,
    "Exact"); `by` is the base pass's when it is sure, else the newest applied change any world gives (one exists: in
    the world where no open undo saved, an applied one votes yes)."""
    agreed: list[set[Tri]] = [set() for _ in order]
    bys: list[set[int]] = [set() for _ in order]
    for outcomes in itertools.product((True, False), repeat=len(open_undos)):
        world = list(saved)
        for j, s in zip(open_undos, outcomes, strict=True):
            world[j] = s
        for i, (v, by) in enumerate(_judge(order, namers, world)):
            agreed[i].add(v)
            if by is not None and v is not False:
                bys[i].add(by)
    out: list[_Verdict] = []
    for i, seen in enumerate(agreed):
        if len(seen) != 1 or None in seen:
            out.append(base[i])  # the worlds disagree (or a newer record's names are not read): the base's answer
        elif seen == {False}:
            out.append((False, None))
        else:
            out.append((True, base[i][1] if base[i][0] is True else max(j for j in bys[i] if saved[j] is True)))
    return out
