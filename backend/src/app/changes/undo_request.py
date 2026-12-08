"""The engine request an undo sends, pure (S0267, S-W2 part W2c, BL-0452; `design/specs/shared-layer.md` §3.3 "As
built, the engine half"; the S0267 brief, "Engine request, how `later` is built"; INV-13, INV-22).

`data.undo`'s request is `{change, later}`, each a record `{change_id, files: [{path, pre_sha, post_sha, splices}]}` as
the trail keeps it (`ledger_engine.ledger.core.undo`'s docstring). The engine maps each span of the change through the
later records' splices and refuses `changed_outside` for any break of the hash chain from the change to the file now,
so a request built wrong (a later record left out, or out of order) reads as an outside edit (S0262 round 2, V2-1).
This builder therefore sends, per file of the change, exactly the chain the trail holds, minus pairs whose bytes
provably cancel:

1. **The chain of a file f**: the later changes, in the order given (the trail's: place, then change id; never the
   clock), that name f and are `applied`. A `not_applied` change is left out (it wrote nothing). A later change naming
   f whose outcome is not known (`pending`, `queued`, `unknown`) refuses the whole request: `Unsettled`, naming the
   first such change (policy 1, owner, 2026-12-08: "Refuse, try later (Cheapest, Recommended)").
2. **Adjacent pairs leave the chain**: a change X and an undo Y with `Y.undoes == (X,)`, next to each other in f's
   chain, whose hashes for f cancel (`Y.pre_sha == X.post_sha` and `Y.post_sha == X.pre_sha`), are removed from f's
   chain; this repeats until no such pair is left, so nested pairs (D, E, U(E), U(D)) go too. The file's bytes after Y
   are its bytes before X, so the chain still holds and every later splice stands where the text before X put it.
   A pair whose hashes do not cancel, or with anything between, is kept (the engine then plans or refuses; BL-0467).
   File by file (policy 5 (b)): X and Y stay in another file's chain where they are not adjacent.
3. **`later`**: the changes left in any file's chain, in the order given, each with only its files still in that
   file's chain (a record left with no file is dropped).

Nothing here reads a file, the trail or the clock.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.platform.trail import RecordedFile
from app.workspaces.applies import Status

__all__ = ["Record", "UndoRequest", "Unsettled", "undo_request"]


@dataclass(frozen=True, slots=True)
class Record:
    """A change as the request needs it: its id, its status, the changes it undoes and its files (only those that can
    matter: the undone change's own files)."""

    change_id: str
    status: Status
    undoes: tuple[str, ...]
    files: tuple[RecordedFile, ...]


@dataclass(frozen=True, slots=True)
class Unsettled:
    """A later change to one of the change's files whose outcome is not known (policy 1): the undo is refused."""

    change_id: str


def _record_value(r: Record) -> dict[str, object]:
    return {
        "change_id": r.change_id,
        "files": [
            {
                "path": f.path,
                "pre_sha": f.pre_sha,
                "post_sha": f.post_sha,
                "splices": [
                    {"start": s.start, "end": s.end, "old": s.old, "new": s.new, "at": s.at} for s in f.splices
                ],
            }
            for f in r.files
        ],
    }


@dataclass(frozen=True, slots=True)
class UndoRequest:
    """The change to undo and the later changes the engine maps it through (the module's docstring)."""

    change: Record
    later: tuple[Record, ...]

    def engine(self) -> dict[str, object]:
        """`data.undo`'s request, as the engine's producer reads it."""
        return {"change": _record_value(self.change), "later": [_record_value(r) for r in self.later]}


def _cancels(x: tuple[Record, RecordedFile], y: tuple[Record, RecordedFile]) -> bool:
    (xr, xf), (yr, yf) = x, y
    return yr.undoes == (xr.change_id,) and yf.pre_sha == xf.post_sha and yf.post_sha == xf.pre_sha


def _reduced(chain: list[tuple[Record, RecordedFile]]) -> list[tuple[Record, RecordedFile]]:
    """The chain with adjacent cancelling pairs removed until none is left (step 2)."""
    out = list(chain)
    found = True
    while found:
        found = False
        for i in range(len(out) - 1):
            if _cancels(out[i], out[i + 1]):
                del out[i : i + 2]
                found = True
                break
    return out


def undo_request(change: Record, later: Sequence[Record]) -> UndoRequest | Unsettled:
    """The request undoing `change` (the module's docstring); `later` is every change after it, in the trail's
    order, whatever its status or files."""
    paths = [f.path for f in change.files]
    chains: dict[str, list[tuple[Record, RecordedFile]]] = {p: [] for p in paths}
    for r in later:
        named = [f for f in r.files if f.path in chains]
        if not named or r.status == "not_applied":
            continue
        if r.status != "applied":
            return Unsettled(r.change_id)
        for f in named:
            chains[f.path].append((r, f))
    kept = {(r.change_id, f.path) for p in paths for r, f in _reduced(chains[p])}
    out: list[Record] = []
    for r in later:
        files = tuple(f for f in r.files if (r.change_id, f.path) in kept)
        if files:
            out.append(Record(r.change_id, r.status, r.undoes, files))
    return UndoRequest(change, tuple(out))
