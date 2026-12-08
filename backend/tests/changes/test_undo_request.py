"""The engine request an undo sends, pure (`app.changes.undo_request`; S0267, S-W2 part W2c, BL-0452; shared-layer
§3.3 "As built, the engine half"; INV-13, INV-22).

Spec (the S0267 brief, "Engine request, how `later` is built"): `data.undo`'s request is `{change, later}`, each a
record `{change_id, files: [{path, pre_sha, post_sha, splices}]}` as the trail keeps it. `later` holds every applied
change after the change, in the trail's order, that names one of the change's files, each with only those files; a
`not_applied` change is left out (it wrote nothing); a later change whose outcome is not known refuses (policy 1).
"Adjacent": in one file's chain, a change X and an applied undo Y naming exactly X, next to each other, whose hashes
for that file cancel, are left out of that file's chain, repeatedly (nested pairs go too), file by file (policy 5).
A pair whose hashes do not cancel, or that is not next to each other, is kept.

The engine refuses `changed_outside` for any break of the hash chain, so a request built wrong (a record left out or
out of order) would read as an outside edit (S0262 round 2, V2-1): the model property test checks every request
chains by hash from the change to the file now, for every file, and that its chains are the minimal ones an
independent oracle (a stack, as brackets are matched) finds.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.changes.undo_request import Record, UndoRequest, Unsettled, undo_request
from app.platform.engine import PreviewSplice
from app.platform.trail import RecordedFile

pytestmark = [pytest.mark.inv("INV-13"), pytest.mark.inv("INV-22"), pytest.mark.op("changes.propose_undo")]

F = "/L/main.bean"
G = "/L/2024.bean"
H = "/L/other.bean"
SPLICE = (PreviewSplice(0, 0, "", "x\n", 0),)


def cid(n: int) -> str:
    return f"0193a8f0-0000-7abc-8def-{n:012d}"


def sha(n: int) -> str:
    return f"{n:064x}"


def file(path: str, pre: int, post: int) -> RecordedFile:
    return RecordedFile(path, sha(pre), sha(post), SPLICE)


def rec(n: int, *files: RecordedFile, status: str = "applied", undoes: Sequence[int] = ()) -> Record:
    return Record(cid(n), status, tuple(cid(u) for u in undoes), files)  # pyright: ignore[reportArgumentType]


def built(change: Record, later: Sequence[Record]) -> UndoRequest:
    out = undo_request(change, later)
    assert isinstance(out, UndoRequest), out
    return out


def ids(req: UndoRequest) -> list[str]:
    return [r.change_id for r in req.later]


# -- the cases ---------------------------------------------------------------------------------------------------------


def test_no_later_change_sends_the_change_alone_as_the_trail_keeps_it() -> None:
    c = rec(1, file(F, 0, 1))
    req = built(c, [])
    assert (req.change, req.later) == (c, ())
    assert req.engine() == {
        "change": {
            "change_id": cid(1),
            "files": [
                {
                    "path": F,
                    "pre_sha": sha(0),
                    "post_sha": sha(1),
                    "splices": [{"start": 0, "end": 0, "old": "", "new": "x\n", "at": 0}],
                }
            ],
        },
        "later": [],
    }


def test_later_changes_go_in_the_trails_order_as_given() -> None:
    """The caller passes them in the trail's order (place, then id); the builder never reorders by id or clock."""
    c = rec(9, file(F, 0, 1))
    later = [rec(3, file(F, 1, 2)), rec(1, file(F, 2, 3)), rec(2, file(F, 3, 4))]
    assert ids(built(c, later)) == [cid(3), cid(1), cid(2)]


def test_only_changes_naming_the_changes_files_go_with_only_those_files() -> None:
    c = rec(1, file(F, 0, 1), file(G, 10, 11))
    later = [rec(2, file(H, 20, 21)), rec(3, file(H, 21, 22), file(G, 11, 12)), rec(4, file(F, 1, 2))]
    req = built(c, later)
    assert ids(req) == [cid(3), cid(4)]
    assert [f.path for f in req.later[0].files] == [G]
    assert req.engine()["later"][0]["files"][0]["path"] == G  # pyright: ignore[reportIndexIssue]


def test_a_not_applied_change_is_left_out() -> None:
    c = rec(1, file(F, 0, 1))
    assert ids(built(c, [rec(2, file(F, 1, 9), status="not_applied"), rec(3, file(F, 1, 2))])) == [cid(3)]


@pytest.mark.parametrize("status", ["pending", "queued", "unknown"])
def test_a_later_change_to_its_files_whose_outcome_is_not_known_refuses(status: str) -> None:
    """Policy 1 (owner, 2026-12-08: "Refuse, try later (Cheapest, Recommended)")."""
    c = rec(1, file(F, 0, 1))
    later = [rec(2, file(F, 1, 2)), rec(3, file(F, 2, 3), status=status), rec(4, file(F, 2, 3), status=status)]
    assert undo_request(c, later) == Unsettled(cid(3))


def test_a_later_change_elsewhere_whose_outcome_is_not_known_does_not_refuse() -> None:
    c = rec(1, file(F, 0, 1))
    assert ids(built(c, [rec(2, file(H, 5, 6), status="unknown"), rec(3, file(F, 1, 2))])) == [cid(3)]


def test_an_adjacent_change_and_its_undo_are_left_out() -> None:
    """BL-0452's must-pass (S0261 V1): after D is undone as U(D), undoing C sends no later change."""
    c = rec(1, file(F, 0, 1))
    later = [rec(2, file(F, 1, 2)), rec(3, file(F, 2, 1), undoes=[2])]
    assert ids(built(c, later)) == []


def test_nested_pairs_are_left_out() -> None:
    """D, E, U(E), U(D): the window's newest-first loop."""
    c = rec(1, file(F, 0, 1))
    later = [
        rec(2, file(F, 1, 2)),
        rec(3, file(F, 2, 3)),
        rec(4, file(F, 3, 2), undoes=[3]),
        rec(5, file(F, 2, 1), undoes=[2]),
        rec(6, file(F, 1, 7)),
    ]
    assert ids(built(c, later)) == [cid(6)]


def test_a_pair_with_another_change_between_is_kept() -> None:
    """BL-0467's dead end: the engine then names both (policy 6 refuses it honestly)."""
    c = rec(1, file(F, 0, 1))
    later = [rec(2, file(F, 1, 2)), rec(3, file(F, 2, 3)), rec(4, file(F, 3, 4), undoes=[2])]
    assert ids(built(c, later)) == [cid(2), cid(3), cid(4)]


def test_a_pair_whose_hashes_do_not_cancel_is_kept() -> None:
    c = rec(1, file(F, 0, 1))
    later = [rec(2, file(F, 1, 2)), rec(3, file(F, 2, 5), undoes=[2])]
    assert ids(built(c, later)) == [cid(2), cid(3)]
    later = [rec(2, file(F, 1, 2)), rec(3, file(F, 9, 1), undoes=[2])]
    assert ids(built(c, later)) == [cid(2), cid(3)]


def test_a_pair_is_cancelled_only_by_an_undo_naming_exactly_that_change() -> None:
    c = rec(1, file(F, 0, 1))
    assert ids(built(c, [rec(2, file(F, 1, 2)), rec(3, file(F, 2, 1))])) == [cid(2), cid(3)]  # not an undo
    two = [rec(2, file(F, 1, 2)), rec(3, file(F, 2, 1), undoes=[2, 1])]
    assert ids(built(c, two)) == [cid(2), cid(3)]  # names several (never written by this build)
    other = [rec(2, file(F, 1, 2)), rec(3, file(F, 2, 1), undoes=[9])]
    assert ids(built(c, other)) == [cid(2), cid(3)]


def test_an_undo_before_its_change_is_never_a_pair() -> None:
    c = rec(1, file(F, 0, 1))
    later = [rec(3, file(F, 1, 2), undoes=[2]), rec(2, file(F, 2, 1))]
    assert ids(built(c, later)) == [cid(3), cid(2)]


def test_the_pair_is_left_out_file_by_file() -> None:
    """Policy 5 (b): D and U(D) are next to each other in F's chain but not in G's (E between): left out of F, kept
    in G, each record holding only the files still in that file's chain."""
    c = rec(1, file(F, 0, 1), file(G, 10, 11))
    later = [
        rec(2, file(F, 1, 2), file(G, 11, 12)),
        rec(3, file(G, 12, 13)),
        rec(4, file(F, 2, 1), file(G, 13, 14), undoes=[2]),
    ]
    req = built(c, later)
    assert ids(req) == [cid(2), cid(3), cid(4)]
    assert [[f.path for f in r.files] for r in req.later] == [[G], [G], [G]]


def test_a_record_left_with_no_file_is_dropped() -> None:
    c = rec(1, file(F, 0, 1), file(G, 10, 11))
    later = [rec(2, file(F, 1, 2)), rec(3, file(F, 2, 1), undoes=[2]), rec(4, file(G, 11, 12))]
    assert ids(built(c, later)) == [cid(4)]


# -- the model ---------------------------------------------------------------------------------------------------------

FILES = (F, G, H)


@dataclass
class World:
    """A history after the change `c`: each file's state now (a hash number), and every later record."""

    state: dict[str, int]
    c: Record
    later: list[Record] = field(default_factory=lambda: [])
    fresh: int = 100


@st.composite
def worlds(draw: st.DrawFn) -> World:
    c_files = draw(st.sampled_from([(F,), (G,), (F, G)]))
    state = {F: 1, G: 11, H: 21}
    c = Record(cid(1), "applied", (), tuple(file(p, state[p] - 1, state[p]) for p in c_files))
    w = World(state, c)
    for n in range(2, 2 + draw(st.integers(0, 9))):
        applied = [r for r in w.later if r.status == "applied" and not r.undoes]
        kind = draw(st.sampled_from(["change", "undo"] if applied else ["change"]))
        status = draw(st.sampled_from(["applied", "applied", "applied", "not_applied"]))
        if kind == "change":
            paths = draw(st.lists(st.sampled_from(FILES), min_size=1, max_size=3, unique=True))
            files: list[RecordedFile] = []
            for p in paths:
                w.fresh += 1
                files.append(file(p, w.state[p], w.fresh))
            undoes: tuple[str, ...] = ()
        else:
            x = draw(st.sampled_from(applied))
            files = []
            for xf in x.files:
                now = w.state[xf.path]
                w.fresh += 1
                back = int(xf.pre_sha, 16) if now == int(xf.post_sha, 16) else w.fresh  # adjacent: the bytes go back
                files.append(file(xf.path, now, back))
            undoes = (x.change_id,)
        r = Record(cid(n), status, undoes, tuple(files))  # pyright: ignore[reportArgumentType]
        if status == "applied":
            for f in r.files:
                w.state[f.path] = int(f.post_sha, 16)
        w.later.append(r)
    return w


def oracle_chain(w: World, path: str) -> list[str]:
    """The minimal chain of `path` by an independent method: a stack, popping a change when its undo comes next."""
    stack: list[tuple[Record, RecordedFile]] = []
    for r in w.later:
        f = next((f for f in r.files if f.path == path), None)
        if f is None or r.status != "applied":
            continue
        if stack:
            x, xf = stack[-1]
            if r.undoes == (x.change_id,) and f.pre_sha == xf.post_sha and f.post_sha == xf.pre_sha:
                stack.pop()
                continue
        stack.append((r, f))
    return [r.change_id for r, _ in stack]


@settings(max_examples=400, deadline=None)
@given(worlds())
def test_every_request_chains_by_hash_to_the_file_now_and_is_the_minimal_chain(w: World) -> None:
    req = built(w.c, w.later)
    order = [r.change_id for r in w.later]
    assert [order.index(i) for i in ids(req)] == sorted(order.index(i) for i in ids(req))  # the trail's order
    for r in req.later:
        source = next(s for s in w.later if s.change_id == r.change_id)
        assert source.status == "applied"
        assert {f.path for f in r.files} <= {f.path for f in w.c.files}
        assert all(f in source.files for f in r.files)  # each file as the trail keeps it
        assert r.files
    for cf in w.c.files:
        chain = [(r.change_id, f) for r in req.later for f in r.files if f.path == cf.path]
        at = cf.post_sha
        for _, f in chain:
            assert f.pre_sha == at  # the engine's chain rule: no break, so never `changed_outside` for our own build
            at = f.post_sha
        assert at == sha(w.state[cf.path])
        assert [i for i, _ in chain] == oracle_chain(w, cf.path)


@settings(max_examples=200, deadline=None)
@given(worlds(), st.data())
def test_a_later_change_not_settled_refuses_exactly_when_it_names_a_changed_file(w: World, data: st.DataObject) -> None:
    if not w.later:
        return
    i = data.draw(st.integers(0, len(w.later) - 1))
    status = data.draw(st.sampled_from(["pending", "queued", "unknown"]))
    later = list(w.later)
    r = later[i]
    later[i] = Record(r.change_id, status, r.undoes, r.files)  # pyright: ignore[reportArgumentType]
    names = {f.path for f in r.files} & {f.path for f in w.c.files}
    out = undo_request(w.c, later)
    if names:
        assert out == Unsettled(r.change_id)
    else:
        assert isinstance(out, UndoRequest)
