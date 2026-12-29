"""The session store's append segments, its fold and its hand lines (`app.platform.sessions`; S1515 P1; A-import B.2
"The session"; A-email-import B.2 "Append segments", H1; shared-layer §2.8; BL-1543).

Spec: a batch appended to a source is one new segment, there whole or not at all, and applied once per `request_id`; a
source in segments reads, folds and takes edits as if written once; a segment no snapshot or line names is never shown;
a crash or a stop at any write leaves exactly the state before the call or after it; at the family's byte bound the
session is folded and the call judged again, so a full import can still be finished, and a refused call changes nothing
that can be read; the fold counts whole lines, holds no parsed log, keeps the hand lines, and costs a constant times
what the calls wrote; a session of an earlier format opens, and is written as this build's format before anything else.
"""

from __future__ import annotations

import errno
import json
import os
import random
import shutil
import threading
import tracemalloc
from collections.abc import Callable, Iterable, Iterator
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from app.importing.core.session import set_fields
from app.importing.session_family import FAMILY
from app.platform import sessions, staged
from app.platform.adapters import session_files
from app.platform.callers import Caller
from app.platform.sessions import (
    EDITS,
    SESSION,
    Answered,
    BadCall,
    NewSource,
    Reused,
    SessionStore,
    Stale,
    StoppedRead,
    StoppedWrite,
    TooLarge,
    Unknown,
    Unreadable,
    View,
    draft_target,
)
from tests.platform.steps import Step
from tests.platform.test_session_store import AGENT, OTHER, WINDOW, Clock, echo, root, uid

pytestmark = [pytest.mark.inv("INV-22"), pytest.mark.inv("INV-10")]

type State = tuple[int, list[tuple[Any, list[dict[str, Any]]]], list[dict[str, Any]]]


def open_store(base: Path) -> SessionStore:
    return SessionStore(base / "local" / "k", FAMILY, Clock().now)


@pytest.fixture
def store(tmp_path: Path) -> SessionStore:
    return open_store(tmp_path)


@pytest.fixture
def keep_segments(monkeypatch: pytest.MonkeyPatch) -> None:
    """No fold for the number of segments: the segments stay."""
    monkeypatch.setattr(sessions, "SEGMENT_CHARGE", 0)


def rows(start: int, n: int, pad: int = 0) -> list[dict[str, Any]]:
    return [{"draft_id": f"d{i}", "payee": f"Payee {i}", "memo": "m" * pad} for i in range(start, start + n)]


def batch(source_id: str, made: list[dict[str, Any]], *, append: bool = True, **meta: Any) -> sessions.Step:
    source = NewSource(source_id, {"batches": 1, **meta}, iter(made), append=append)
    return Step("source_added", echo, source=source)


def begun(store: SessionStore, made: list[dict[str, Any]], owner: Caller = WINDOW) -> tuple[str, str]:
    """A session with one source of these drafts: (session id, source id)."""
    session_id, source_id = uid(), uid()
    out = store.create(owner, session_id, uid(), batch(source_id, made, append=False))
    assert isinstance(out, Answered), out
    return session_id, source_id


def setting(draft: str, **fields: Any) -> sessions.Step:
    return Step("edited", echo, edits=((draft_target(draft), set_fields(fields)),))


def ok(out: Any) -> Answered:
    assert isinstance(out, Answered), out
    return out


def seen(store: SessionStore, session_id: str, viewer: Caller = WINDOW) -> View:
    v = store.view(viewer, session_id)
    assert isinstance(v, View), v
    return v


def never() -> bool:
    return False


def state(store: SessionStore, session_id: str) -> State:
    """Everything a caller can read of the session: its revision, each source's facts and drafts (the pages and the
    whole read agree), and its hand lines."""
    v = seen(store, session_id)
    sources: list[tuple[Any, list[dict[str, Any]]]] = []
    for s in v.sources:
        whole = store.drafts(WINDOW, session_id, [s.source_id], lambda d: d, never)
        assert store.page(WINDOW, session_id, s.source_id, 0, 10**6) == whole
        assert len(whole) == s.drafts
        sources.append((dict(s.meta), whole))
    return v.revision, sources, store.hand_lines(WINDOW, session_id, lambda d: d, never)


def bounded(monkeypatch: pytest.MonkeyPatch, size: int) -> None:
    """Import's byte bound set to `size` for the test."""
    bounds = tuple(replace(b, max_bytes=size) if b.family == "import" else b for b in staged.BOUNDS)
    monkeypatch.setattr(staged, "BOUNDS", bounds)


def held_bytes(tmp_path: Path, session_id: str, store: SessionStore) -> int:
    log = (root(tmp_path) / session_id / EDITS).stat().st_size
    return log + sum(s.size for s in seen(store, session_id).sources)


def files_of(folder: Path) -> dict[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


# -- the case the brief found: an import whose drafts pass half of its bound ------------------------------------------


def test_an_import_whose_drafts_pass_half_the_bound_takes_every_later_edit(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The review of a large import can be finished: at the bound the edits are folded and the call judged again. Must
    not pass: an edit refused though the drafts and the edit fit, or the bound passed."""
    bound = 100_000
    bounded(monkeypatch, bound)
    session_id, source_id = begun(store, rows(0, 100, pad=550))  # about 60% of the bound
    assert seen(store, session_id).sources[0].size > bound // 2
    for i in range(400):
        ok(store.stage(WINDOW, session_id, uid(), setting(f"d{i % 100}", payee=f"P{i:03}")))
        assert held_bytes(tmp_path, session_id, store) <= bound
    assert seen(store, session_id).revision == 401
    got = [d["payee"] for d in store.page(WINDOW, session_id, source_id, 0, 100)]
    assert got == [f"P{300 + i}" for i in range(100)]


def test_a_call_too_large_after_the_fold_is_refused_and_changes_nothing_that_is_read(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bounded(monkeypatch, 20_000)
    session_id, source_id = begun(store, rows(0, 20, pad=500))
    hand = Step("edited", echo, edits=((draft_target("hand"), set_fields({"payee": "Cash"})),))
    ok(store.stage(WINDOW, session_id, uid(), hand))
    for i in range(20):
        ok(store.stage(WINDOW, session_id, uid(), setting("d0", payee=f"P{i}")))
    before = state(store, session_id)
    for step in (setting("d1", payee="x" * 12_000), batch(source_id, rows(20, 30, pad=500))):
        assert store.stage(WINDOW, session_id, uid(), step) == TooLarge(20_000)
        assert state(store, session_id) == before
    names = {p.name for p in (root(tmp_path) / session_id).glob("drafts-*")}
    assert names == set(sessions._names(seen(store, session_id).sources[0]))  # pyright: ignore[reportPrivateUsage]
    ok(store.stage(WINDOW, session_id, uid(), setting("d1", payee="fits")))


def test_a_refusal_with_no_edits_to_fold_writes_nothing(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The bound is judged before the call's line, and with an empty log there is nothing to fold: every byte stays."""
    bounded(monkeypatch, 12_000)
    session_id, source_id = begun(store, rows(0, 10, pad=200))
    ok(store.stage(WINDOW, session_id, uid(), setting("d0", payee="x" * 3000)))  # folds: the log is empty
    folder = root(tmp_path) / session_id
    assert (folder / EDITS).read_bytes() == b""
    before = files_of(folder)
    assert store.stage(WINDOW, session_id, uid(), setting("d1", payee="y" * 12_000)) == TooLarge(12_000)
    assert store.stage(WINDOW, session_id, uid(), batch(source_id, rows(10, 60, pad=200))) == TooLarge(12_000)
    assert files_of(folder) == before


def test_a_log_a_crash_left_behind_its_fold_never_blocks_the_import(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A crash after a fold's commit leaves the folded lines in the log, with nothing counted as unfolded: at the bound
    the next call still folds them away, and applies none of them again."""
    session_id, _ = begun(store, rows(0, 10, pad=300))
    real = session_files.replace

    def no_rewrite(folder: Path, name: str, data: Iterable[bytes]) -> None:
        if name == EDITS:
            raise OSError(errno.EIO, "edits")
        real(folder, name, data)

    with monkeypatch.context() as m:
        m.setattr(session_files, "replace", no_rewrite)
        while seen(store, session_id).folded_through == 0:
            ok(store.stage(WINDOW, session_id, uid(), setting("d0", payee="y" * 100)))
    assert seen(store, session_id).unfolded == 0
    held = held_bytes(tmp_path, session_id, store)
    assert held > seen(store, session_id).sources[0].size + 2000
    bounded(monkeypatch, held)
    ok(store.stage(WINDOW, session_id, uid(), setting("d1", payee="Z")))
    assert held_bytes(tmp_path, session_id, store) < held
    assert [d["payee"] for d in state(store, session_id)[1][0][1][:2]] == ["y" * 100, "Z"]


def test_a_call_that_reaches_the_bound_to_the_byte_goes_in_and_one_byte_more_is_refused(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_id, source_id = begun(store, rows(0, 20, pad=500))
    folder = root(tmp_path) / session_id
    snapshot = files_of(folder)

    def nothing(*_args: Any) -> None:
        return None

    monkeypatch.setattr(SessionStore, "_maybe_fold", nothing)
    rid = uid()
    ok(store.stage(WINDOW, session_id, rid, batch(source_id, rows(20, 2))))
    full = held_bytes(tmp_path, session_id, store)
    (folder / "answers" / f"{rid}.json").unlink()
    for name, data in snapshot.items():
        (folder / name).write_bytes(data)
    monkeypatch.setattr(SessionStore, "_fold", nothing)  # a fold that frees nothing
    bounded(monkeypatch, full - 1)
    assert store.stage(WINDOW, session_id, rid, batch(source_id, rows(20, 2))) == TooLarge(full - 1)
    bounded(monkeypatch, full)
    monkeypatch.setattr(SessionStore, "_fold", _never_called)
    ok(store.stage(WINDOW, session_id, rid, batch(source_id, rows(20, 2))))
    assert held_bytes(tmp_path, session_id, store) == full


def _never_called(*_args: Any) -> None:
    pytest.fail("folded though the call fits")


def test_a_batch_past_the_bound_stops_being_written_there(store: SessionStore, monkeypatch: pytest.MonkeyPatch) -> None:
    bounded(monkeypatch, 20_000)
    session_id, source_id = begun(store, rows(0, 20, pad=500))
    made = [0]

    def endless() -> Iterator[dict[str, Any]]:
        for i in range(10_000):
            made[0] += 1
            yield {"draft_id": f"x{i}", "memo": "m" * 500}

    step = Step("source_added", echo, source=NewSource(source_id, {}, endless(), append=True))
    assert store.stage(WINDOW, session_id, uid(), step) == TooLarge(20_000)
    assert made[0] < 40  # the batch alone passes the bound there; before that a fold might make room


def test_folded_lines_a_crash_left_are_never_folded_twice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """With an edit that is not idempotent (a count): the lines at or below `folded_through` are in the drafts."""

    def count(record: dict[str, Any], _ops: Any) -> dict[str, Any]:
        return {**record, "n": record.get("n", 0) + 1}

    store = SessionStore(tmp_path / "local" / "k", replace(FAMILY, fold=count), Clock().now)
    session_id, source_id = begun(store, rows(0, 2, pad=300))

    def lost(*_args: Any) -> None:
        raise OSError(errno.EIO, "edits")

    folds: set[int] = set()
    monkeypatch.setattr(SessionStore, "_drop_folded", lost)
    for _ in range(40):
        ok(store.stage(WINDOW, session_id, uid(), setting("d0")))
        folds.add(seen(store, session_id).folded_through)
    assert len(folds) >= 3
    assert store.page(WINDOW, session_id, source_id, 0, 1)[0]["n"] == 40


def test_an_error_while_the_fold_is_weighed_never_fails_the_applied_call(
    store: SessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_id, _ = begun(store, rows(0, 3))
    real_append, real_size = session_files.append, session_files.size
    applied: list[bool] = []

    def append(path: Path, data: bytes) -> None:
        real_append(path, data)
        applied.append(True)

    def size(path: Path) -> int:
        if applied and path.name == EDITS:
            raise OSError(errno.EIO, "size")
        return real_size(path)

    monkeypatch.setattr(session_files, "append", append)
    monkeypatch.setattr(session_files, "size", size)
    ok(store.stage(WINDOW, session_id, uid(), setting("d0", payee="Applied")))
    assert applied == [True]


def test_a_family_with_no_drafts_is_refused_at_its_bound_never_folded(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Transactions draft keeps its whole state in its lines: a fold would drop their answers. So is an import of
    hand lines only."""
    session_id = uid()
    ok(store.create(WINDOW, session_id, uid(), setting("hand", payee="x" * 1000)))
    before = files_of(root(tmp_path) / session_id)
    bounded(monkeypatch, 1500)
    assert store.stage(WINDOW, session_id, uid(), setting("hand", payee="y" * 1000)) == TooLarge(1500)
    assert files_of(root(tmp_path) / session_id) == before


# -- a source in segments ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("seed", range(6))
def test_a_source_in_segments_reads_and_folds_as_if_written_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, seed: int
) -> None:
    """Property: whatever the batches, the edits between them and the folds, each page and the whole read equal those
    of the same drafts written once with the same edits. Seeds 0-2 keep the segments, 3-5 let the folds join them."""
    rnd = random.Random(seed)  # noqa: S311 (a test's shapes)
    monkeypatch.setattr(sessions, "SEGMENT_CHARGE", 0 if seed < 3 else 200)
    split, once = open_store(tmp_path / "split"), open_store(tmp_path / "once")
    made = rows(0, 60, pad=1200 if seed < 3 else 5)
    one, one_source = begun(once, made)
    at = rnd.randrange(1, 8)
    many, many_source = begun(split, made[:at])
    most = 1
    while at < len(made):
        n = rnd.randrange(0, 9)
        ok(split.stage(WINDOW, many, uid(), batch(many_source, made[at : at + n])))
        at += n
        for _ in range(rnd.randrange(3)):
            target = f"d{rnd.randrange(at if at < len(made) else len(made))}"
            for s, sid in ((split, many), (once, one)):
                ok(s.stage(WINDOW, sid, uid(), setting(target, payee=f"edited at {at}", n=at)))
        most = max(most, len(seen(split, many).sources[0].segments))
    assert most > (5 if seed < 3 else 1)
    if seed >= 3:
        assert seen(split, many).folded_through > 0
    for _ in range(40):
        start, count = rnd.randrange(65), rnd.randrange(1, 30)
        assert split.page(WINDOW, many, many_source, start, count) == once.page(WINDOW, one, one_source, start, count)
    assert state(split, many)[1][0][1] == state(once, one)[1][0][1]
    assert state(open_store(tmp_path / "split"), many) == state(split, many)


@pytest.mark.usefixtures("keep_segments")
def test_an_append_writes_one_segment_and_never_touches_the_ones_there(store: SessionStore, tmp_path: Path) -> None:
    session_id, source_id = begun(store, rows(0, 30, pad=100))
    folder = root(tmp_path) / session_id
    before = {k: v for k, v in files_of(folder).items() if k.startswith("drafts-")}
    ok(store.stage(WINDOW, session_id, uid(), batch(source_id, rows(30, 2), batches=2)))
    after = {k: v for k, v in files_of(folder).items() if k.startswith("drafts-")}
    assert {k: after[k] for k in before} == before
    assert set(after) - set(before) == {f"drafts-{source_id}.1.jsonl", f"drafts-{source_id}.1.idx"}
    source = seen(store, session_id).sources[0]
    assert (source.meta["batches"], source.drafts) == (2, 32)  # the batch's facts replace the source's


@pytest.mark.usefixtures("keep_segments")
def test_a_batch_is_applied_once_for_its_request_id(store: SessionStore) -> None:
    session_id, source_id = begun(store, rows(0, 30, pad=100))
    rid = uid()
    first = ok(store.stage(WINDOW, session_id, rid, batch(source_id, rows(30, 2))))
    held = state(store, session_id)
    again = ok(store.stage(WINDOW, session_id, rid, batch(source_id, rows(30, 2))))
    assert (again.repeated, again.answer) == (True, first.answer)
    other = Step("source_added", echo, source=NewSource(source_id, {}, iter(rows(32, 1)), append=True), body="other")
    assert store.stage(WINDOW, session_id, rid, other) == Reused()
    assert state(store, session_id) == held


def test_an_append_names_a_source_the_session_holds_and_a_new_source_one_it_does_not(store: SessionStore) -> None:
    session_id, source_id = begun(store, rows(0, 3))
    held = state(store, session_id)
    for step in (batch(uid(), rows(3, 1)), batch(source_id, rows(3, 1), append=False), batch("../x", rows(3, 1))):
        with pytest.raises(BadCall):
            store.stage(WINDOW, session_id, uid(), step)
    with pytest.raises(BadCall):
        store.stage(WINDOW, session_id, uid(), batch("../x", rows(3, 1), append=False))
    with pytest.raises(BadCall):
        store.create(AGENT, uid(), uid(), batch(uid(), rows(0, 1)))
    assert state(store, session_id) == held


@pytest.mark.usefixtures("keep_segments")
@pytest.mark.parametrize("which", ["jsonl", "idx"])
@pytest.mark.parametrize("number", [0, 1])
def test_a_segment_of_another_size_is_damage_to_every_read_and_call(
    store: SessionStore, tmp_path: Path, which: str, number: int
) -> None:
    session_id, source_id = begun(store, rows(0, 30, pad=100))
    ok(store.stage(WINDOW, session_id, uid(), batch(source_id, rows(30, 2))))
    path = root(tmp_path) / session_id / f"drafts-{source_id}.{number}.{which}"
    path.write_bytes(path.read_bytes()[:-1])
    with pytest.raises(Unreadable):
        store.view(WINDOW, session_id)
    with pytest.raises(Unreadable):
        store.hand_lines(WINDOW, session_id, lambda d: d, never)
    with pytest.raises(Unreadable):
        store.stage(WINDOW, session_id, uid(), batch(source_id, rows(32, 1)))


@pytest.mark.parametrize(
    "segments",
    [[], [[0, 3, 1], [0, 3, 1]], [[0, 3]], [[0, 3, -1]], [[True, 3, 1]], [["0", 3, 1]], [7], 7, None],
    ids=["none", "one twice", "two numbers", "negative", "true", "a text", "not a list", "a number", "null"],
)
def test_segments_of_another_shape_are_damage(store: SessionStore, tmp_path: Path, segments: Any) -> None:
    session_id, _ = begun(store, rows(0, 3))
    path = root(tmp_path) / session_id / SESSION
    value = json.loads(path.read_bytes())
    value["sources"][0]["segments"] = segments
    path.write_bytes(json.dumps(value).encode())
    with pytest.raises(Unreadable):
        store.view(WINDOW, session_id)


def test_a_segment_named_twice_is_damage_though_its_files_are_whole(store: SessionStore, tmp_path: Path) -> None:
    session_id, _ = begun(store, rows(0, 3))
    path = root(tmp_path) / session_id / SESSION
    value = json.loads(path.read_bytes())
    value["sources"][0]["segments"] *= 2
    path.write_bytes(json.dumps(value).encode())
    with pytest.raises(Unreadable):
        store.view(WINDOW, session_id)


def test_a_segment_of_another_count_of_drafts_is_refused_and_never_folded(store: SessionStore, tmp_path: Path) -> None:
    """The same bytes in number, one draft more: no size tells it, the whole read and the fold count them."""
    session_id, source_id = begun(store, rows(0, 3, pad=200))
    path = root(tmp_path) / session_id / f"drafts-{source_id}.0.jsonl"
    data = path.read_bytes()
    extra = b'{"draft_id":"ghost"}\n'
    first = data.splitlines(keepends=True)[0]
    shorter = first.replace(b"m" * len(extra), b"", 1)
    path.write_bytes(extra + shorter + data[len(first) :])
    assert path.stat().st_size == len(data)
    with pytest.raises(Unreadable):
        store.drafts(WINDOW, session_id, [source_id], lambda d: d, never)
    for i in range(6):
        ok(store.stage(WINDOW, session_id, uid(), setting("d1", payee=f"P{i}")))
    assert seen(store, session_id).folded_through == 0


def test_a_segment_nothing_names_is_never_shown_and_goes_with_the_next_batch_or_fold(
    store: SessionStore, tmp_path: Path
) -> None:
    session_id, source_id = begun(store, rows(0, 30, pad=100))
    folder = root(tmp_path) / session_id
    held = state(store, session_id)
    for number in (1, 7):  # what a crash before a batch's line leaves
        (folder / f"drafts-{source_id}.{number}.jsonl").write_bytes(b'{"draft_id":"ghost"}\n')
        (folder / f"drafts-{source_id}.{number}.idx").write_bytes(bytes(8))
    assert state(store, session_id) == held
    ok(store.stage(WINDOW, session_id, uid(), batch(source_id, rows(30, 2))))  # takes number 1, then folds
    assert [d["draft_id"] for d in state(store, session_id)[1][0][1]] == [f"d{i}" for i in range(32)]
    assert seen(store, session_id).folded_through == 2
    names = {p.name for p in folder.glob("drafts-*")}
    assert names == set(sessions._names(seen(store, session_id).sources[0]))  # pyright: ignore[reportPrivateUsage]


# -- hand lines ----------------------------------------------------------------------------------------------------


def test_hand_lines_are_read_in_the_order_added_and_kept_by_every_fold(store: SessionStore) -> None:
    session_id, source_id = begun(store, rows(0, 4, pad=200))
    edits = [("h2", {"payee": "Second id, first added"}), ("d1", {"payee": "X"}), ("h1", {"payee": "Then"})]
    for draft, fields in edits:
        ok(store.stage(WINDOW, session_id, uid(), setting(draft, **fields)))
    folds: set[int] = set()
    for i in range(25):
        ok(store.stage(WINDOW, session_id, uid(), setting("d0", payee=f"P{i}")))
        if i == 12:
            ok(store.stage(WINDOW, session_id, uid(), setting("h2", amount="5.00", draft_id="never")))
        folds.add(seen(store, session_id).folded_through)
    assert len(folds) >= 3
    assert store.hand_lines(WINDOW, session_id, lambda d: d, never) == [
        {"draft_id": "h2", "payee": "Second id, first added", "amount": "5.00"},
        {"draft_id": "h1", "payee": "Then"},
    ]
    assert [d["draft_id"] for d in store.page(WINDOW, session_id, source_id, 0, 9)] == ["d0", "d1", "d2", "d3"]


def test_hand_lines_are_their_readers_and_a_stop_ends_the_read(store: SessionStore) -> None:
    session_id, _ = begun(store, rows(0, 4, pad=200), owner=AGENT)
    ok(store.stage(AGENT, session_id, uid(), setting("h1", payee="Mine")))
    for viewer, ids in ((AGENT, ["h1"]), (WINDOW, ["h1"]), (OTHER, [])):
        assert store.hand_lines(viewer, session_id, lambda d: d["draft_id"], never) == ids
    assert store.hand_lines(WINDOW, "../x", lambda d: d, never) == []
    assert store.hand_lines(WINDOW, uid(), lambda d: d, never) == []
    with pytest.raises(StoppedRead):
        store.hand_lines(AGENT, session_id, lambda d: d, lambda: True)


# -- a crash at each write -----------------------------------------------------------------------------------------


class Crashes:
    """A copy of the folder before and after every call that changes it (a rename, a removal, a sync, a cut, each half
    of an append): what the disk holds when the app dies there."""

    def __init__(self, base: Path, out: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.base, self.out, self.copies = base, out, 0
        self._busy = False
        for name in ("rename", "replace", "unlink", "ftruncate"):
            self._wrap(monkeypatch, os, name)
        for name in ("full_sync", "sync_folder"):
            self._wrap(monkeypatch, session_files, name)
        real_write = os.write

        def half(fd: int, data: Any) -> int:
            self.copy()
            return real_write(fd, data[: (len(data) + 1) // 2])  # the caller's loop writes the rest

        monkeypatch.setattr(os, "write", half)

    def _wrap(self, monkeypatch: pytest.MonkeyPatch, module: Any, name: str) -> None:
        real = getattr(module, name)

        def wrapped(*args: Any, **more: Any) -> Any:
            self.copy()
            out = real(*args, **more)
            self.copy()
            return out

        monkeypatch.setattr(module, name, wrapped)

    def copy(self) -> None:
        if self._busy:
            return
        self._busy = True
        try:
            shutil.copytree(self.base, self.out / f"{self.copies:04}")
            self.copies += 1
        finally:
            self._busy = False


def _append_only(store: SessionStore) -> tuple[str, str]:
    return begun(store, rows(0, 30, pad=100))


def _append_then_fold(store: SessionStore) -> tuple[str, str]:
    """The next line passes the drafts' size (a hand line among the edits), so the call folds after it is applied."""
    session_id, source_id = begun(store, rows(0, 3, pad=230))
    ok(store.stage(WINDOW, session_id, uid(), setting("hand", payee="Cash")))
    ok(store.stage(WINDOW, session_id, uid(), setting("d1", payee="Edited")))
    assert seen(store, session_id).folded_through == 0
    return session_id, source_id


@pytest.mark.parametrize("shape", ["append", "append then fold", "fold at the bound then append", "edit then fold"])
def test_a_crash_at_any_write_leaves_the_state_before_or_after_and_the_retry_applies_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, shape: str
) -> None:
    """Each copy of the disk opens as exactly one of the two states, never back to the first once the second was
    reached; the same request then answers the first answer or applies once, and later calls work. Must not pass: a
    batch halved, lost after its line, or applied twice; a hand line or an edit lost by the fold."""
    base = tmp_path / "live"
    store = open_store(base)
    monkeypatch.setattr(sessions, "SEGMENT_CHARGE", 0 if shape == "append" else 1 << 16)
    session_id, source_id = (_append_only if shape == "append" else _append_then_fold)(store)
    if shape == "fold at the bound then append":
        monkeypatch.setattr(sessions, "SEGMENT_CHARGE", 0)
        bounded(monkeypatch, held_bytes(base, session_id, store) + 350)
    before, rid = state(store, session_id), uid()

    def step() -> sessions.Step:
        return setting("d0", payee="New") if shape == "edit then fold" else batch(source_id, rows(30, 3), batches=2)

    with monkeypatch.context() as m:
        crashes = Crashes(base, tmp_path / "copies", m)
        answer = ok(store.stage(WINDOW, session_id, rid, step())).answer
    after = state(store, session_id)
    folded = seen(store, session_id).folded_through
    assert folded == {"append": 0, "fold at the bound then append": before[0]}.get(shape, after[0])
    assert after != before
    assert crashes.copies > 20
    reached = False
    both: set[bool] = set()
    for i in range(crashes.copies):
        copy = tmp_path / "copies" / f"{i:04}"
        found = state(open_store(copy), session_id)
        assert found in (before, after), i
        reached = reached or found == after
        both.add(found == after)
        assert (found == after) == reached, i
        retried = ok(open_store(copy).stage(WINDOW, session_id, rid, step()))
        assert (retried.answer, retried.repeated) == (answer, reached)
        assert state(open_store(copy), session_id) == after
        for k in range(8):  # the next calls fold over whatever the crash left
            ok(open_store(copy).stage(WINDOW, session_id, uid(), setting("d2", payee=f"Later {k}")))
        revision, sources, hand = state(open_store(copy), session_id)
        assert (revision, hand) == (after[0] + 8, after[2])
        want = [{**d, "payee": "Later 7"} if d["draft_id"] == "d2" else d for d in after[1][0][1]]
        assert sources[0][1] == want
    assert both == {False, True}


def test_a_failed_write_at_any_step_leaves_the_state_before_or_after_and_the_retry_applies_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The disk refuses one call of the file layer, at each place in turn (an append with a fold at the bound, and the
    fold's own files): an answered call is applied, a raised or refused one is not, and its retry applies once."""
    outcomes: set[str] = set()
    for at in range(200):
        base = tmp_path / f"{at:03}"
        store = open_store(base)
        with monkeypatch.context() as m:
            session_id, source_id = _append_then_fold(store)
            m.setattr(sessions, "SEGMENT_CHARGE", 0)
            bounded(m, held_bytes(base, session_id, store) + 350)
            before, rid, calls = state(store, session_id), uid(), [0]
            with monkeypatch.context() as failing:
                for name in ("_rename", "full_sync", "sync_folder", "_write_part"):
                    _fail_at(failing, name, calls, at)
                try:
                    out: Any = store.stage(WINDOW, session_id, rid, batch(source_id, rows(30, 3), batches=2))
                except OSError as e:
                    out = e
            found = state(open_store(base), session_id)
            applied = isinstance(out, Answered)
            outcomes.add(type(out).__name__)
            assert (found[0] == before[0] + 1) == applied, at
            if not applied:
                assert found == before, at
            ok(store.stage(WINDOW, session_id, rid, batch(source_id, rows(30, 3), batches=2)))
            revision, sources, hand = state(store, session_id)
            assert (revision, hand, len(sources[0][1])) == (before[0] + 1, before[2], 6)
        if calls[0] <= at:
            break
    else:
        pytest.fail("more steps than tried")
    assert at > 15
    assert outcomes == {"Answered", "OSError", "NotDurable"}  # never "too large" for a disk that refused (V-1)


def _fail_at(monkeypatch: pytest.MonkeyPatch, name: str, calls: list[int], at: int) -> None:
    real = getattr(session_files, name)

    def failing(*args: Any, **more: Any) -> Any:
        calls[0] += 1
        if calls[0] == at + 1:
            raise OSError(errno.EIO, name)
        return real(*args, **more)

    monkeypatch.setattr(session_files, name, failing)


def test_a_stop_at_any_ask_applies_nothing_or_all(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The stop asked for at each place in turn, a fold at the bound included. Must not pass: a stop during the fold
    that leaves its files, the batch's, or a changed state."""
    for at in range(100):
        base = tmp_path / f"{at:03}"
        store = open_store(base)
        with monkeypatch.context() as m:
            session_id, source_id = _append_then_fold(store)
            m.setattr(sessions, "SEGMENT_CHARGE", 0)
            bounded(m, held_bytes(base, session_id, store) + 350)
            before, asked = state(store, session_id), [0]
            files = files_of(root(base) / session_id)

            def stop(asked: list[int] = asked, at: int = at) -> bool:
                asked[0] += 1
                return asked[0] > at

            out = store.stage(WINDOW, session_id, uid(), batch(source_id, rows(30, 3)), stop=stop)
            if isinstance(out, Answered):
                break
            assert out == StoppedWrite()
            assert state(store, session_id) == before
            assert files_of(root(base) / session_id) == files
    else:
        pytest.fail("never answered")
    assert at > 8  # the batch's 3 drafts and index, the log's lines, the fold's 3 drafts and index


@pytest.mark.usefixtures("keep_segments")
def test_a_batch_whose_line_is_torn_anywhere_was_never_applied(store: SessionStore, tmp_path: Path) -> None:
    session_id, source_id = begun(store, rows(0, 30, pad=100))
    folder = root(tmp_path) / session_id
    snapshot, whole = (folder / SESSION).read_bytes(), (folder / EDITS).stat().st_size
    before, rid = state(store, session_id), uid()
    ok(store.stage(WINDOW, session_id, rid, batch(source_id, rows(30, 2))))
    after, data = state(store, session_id), (folder / EDITS).read_bytes()
    (folder / "answers" / f"{rid}.json").unlink()
    (folder / SESSION).write_bytes(snapshot)
    assert state(store, session_id) == after  # the line alone names the segment
    for cut in range(whole, len(data)):
        (folder / EDITS).write_bytes(data[:cut])
        assert state(store, session_id) == before, cut
    ok(store.stage(WINDOW, session_id, rid, batch(source_id, rows(30, 2))))
    assert state(store, session_id) == after


# -- two callers ---------------------------------------------------------------------------------------------------


@pytest.mark.usefixtures("keep_segments")
def test_two_batches_at_one_revision_apply_one_and_another_callers_batch_is_unknown(store: SessionStore) -> None:
    session_id, source_id = begun(store, rows(0, 30, pad=100), owner=AGENT)
    first = store.stage(AGENT, session_id, uid(), batch(source_id, rows(30, 2)), expected_revision=1)
    ok(first)
    assert store.stage(AGENT, session_id, uid(), batch(source_id, rows(30, 2)), expected_revision=1) == Stale(2)
    held = state(store, session_id)
    assert store.stage(OTHER, session_id, uid(), batch(source_id, rows(32, 2))) == Unknown()
    assert store.stage(WINDOW, session_id, uid(), batch(source_id, rows(32, 2))) == Unknown()
    assert state(store, session_id) == held
    ok(store.discard(WINDOW, session_id, uid(), Step("discarded", echo)))
    assert store.stage(AGENT, session_id, uid(), batch(source_id, rows(32, 2)), expected_revision=2) == Unknown()


def test_a_reader_racing_batches_and_folds_sees_whole_batches_only(
    store: SessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sessions, "SEGMENT_CHARGE", 300)
    session_id, source_id = begun(store, rows(0, 5))
    failed: list[Exception] = []
    done = threading.Event()
    reads = [0]

    def read() -> None:
        try:
            while not done.is_set():
                ids = store.drafts(WINDOW, session_id, [source_id], lambda d: d["draft_id"], never)
                assert ids == [f"d{i}" for i in range(len(ids))]
                assert len(ids) % 5 == 0
                assert store.hand_lines(WINDOW, session_id, lambda d: d, never) == []
                reads[0] += 1
        except (AssertionError, Unreadable, OSError) as e:
            failed.append(e)

    reader = threading.Thread(target=read)
    reader.start()
    try:
        for k in range(1, 40):
            ok(store.stage(WINDOW, session_id, uid(), batch(source_id, rows(5 * k, 5))))
    finally:
        done.set()
        reader.join(timeout=60)
    assert not reader.is_alive()
    assert failed == []
    assert reads[0] > 0
    assert seen(store, session_id).folded_through > 0


# -- formats (shared-layer §2.8) -------------------------------------------------------------------------------------


def _as_format(written: int, folder: Path) -> None:
    """The session's files as S1515's build (3) or S1516's (4) wrote them: as this build's, under their number."""
    value = json.loads((folder / SESSION).read_bytes())
    value["format"] = written
    (folder / SESSION).write_bytes(json.dumps(value).encode())


def _as_format_2(folder: Path, *, line_only: bool = False) -> None:
    """The session's files as S1035's build wrote them: one drafts file a source, named by `gen`, with its counts beside
    it, and `u` (the edits' bytes) in a line. `line_only`: a crash left the snapshot behind its last line."""

    def old(s: dict[str, Any]) -> dict[str, Any]:
        [[number, drafts, size]] = s["segments"]
        return {"id": s["id"], "meta": s["meta"], "drafts": drafts, "size": size, "gen": number}

    path = folder / SESSION
    value = json.loads(path.read_bytes())
    value["format"], value["sources"] = 2, [old(s) for s in value["sources"]]
    lines = [json.loads(t) for t in (folder / EDITS).read_bytes().splitlines()]
    for line in lines:
        if "s" in line:
            line["s"] = old(line["s"])
        if "t" in line:
            line["u"] = 42
    if line_only:
        value["revision"] -= 1
        value["sources"].pop()
    path.write_bytes(json.dumps(value).encode())
    (folder / EDITS).write_bytes(b"".join(json.dumps(x).encode() + b"\n" for x in lines))


@pytest.mark.inv("INV-17")
@pytest.mark.inv("INV-21")
@pytest.mark.usefixtures("keep_segments")
@pytest.mark.parametrize("line_only", [False, True], ids=["whole", "its snapshot behind its last line"])
def test_a_format_2_session_opens_whole_and_takes_a_batch(store: SessionStore, tmp_path: Path, line_only: bool) -> None:
    session_id, source_id = begun(store, rows(0, 30, pad=100))
    ok(store.stage(WINDOW, session_id, uid(), setting("d1", payee="Edited")))
    ok(store.stage(WINDOW, session_id, uid(), setting("hand", payee="Cash")))
    second = uid()
    ok(store.stage(WINDOW, session_id, uid(), batch(second, rows(100, 2), append=False)))
    held = state(store, session_id)
    folder = root(tmp_path) / session_id
    _as_format_2(folder, line_only=line_only)
    assert state(store, session_id) == held
    ok(store.stage(WINDOW, session_id, uid(), batch(source_id, rows(30, 2))))
    value = json.loads((folder / SESSION).read_bytes())
    assert value["format"] == 5
    assert [len(s["segments"]) for s in value["sources"]] == [2, 1]
    ids = [[d["draft_id"] for d in s[1]] for s in state(store, session_id)[1]]
    assert ids == [[f"d{i}" for i in range(32)], ["d100", "d101"]]


@pytest.mark.inv("INV-17")
@pytest.mark.usefixtures("keep_segments")
@pytest.mark.parametrize(
    ("written", "as_written"), [(2, _as_format_2), (3, partial(_as_format, 3)), (4, partial(_as_format, 4))]
)
def test_an_earlier_formats_snapshot_is_replaced_before_a_call_writes_anything(
    store: SessionStore,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    written: int,
    as_written: Callable[[Path], None],
) -> None:
    """An older build that opens the folder after a crash finds either its own format as it left it or a later one (not
    there), never its own format with a line it would call damage. Must not pass: a batch's files or line beside an
    earlier snapshot; the call applied though the snapshot could not be replaced."""
    base = tmp_path / "live"
    store = open_store(base)
    session_id, source_id = begun(store, rows(0, 30, pad=100))
    folder = root(base) / session_id
    as_written(folder)
    old = files_of(folder)
    real = session_files.replace

    def refused(where: Path, name: str, data: Iterable[bytes]) -> None:
        raise OSError(errno.ENOSPC, "full")

    monkeypatch.setattr(session_files, "replace", refused)
    with pytest.raises(OSError, match="full"):
        store.stage(WINDOW, session_id, uid(), batch(source_id, rows(30, 2)))
    assert files_of(folder) == old
    monkeypatch.setattr(session_files, "replace", real)
    with monkeypatch.context() as m:
        crashes = Crashes(base, tmp_path / "copies", m)
        ok(store.stage(WINDOW, session_id, uid(), batch(source_id, rows(30, 2))))
    formats: list[int] = []
    for i in range(crashes.copies):
        found = files_of(root(tmp_path / "copies" / f"{i:04}") / session_id)
        formats.append(json.loads(found[SESSION])["format"])
        if formats[-1] == written:
            assert {k: v for k, v in found.items() if k != SESSION + ".part"} == old
    assert formats == sorted(formats)
    assert set(formats) == {written, 5}


# -- cost ----------------------------------------------------------------------------------------------------------


def no_sync(_what: Any) -> None:
    """A sync that does nothing."""


def _counted(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    """The bytes of drafts written, and no syncs (the cost here is what is written, not the disk's speed)."""
    written = {"bytes": 0}
    real = session_files.write_new

    def counted(folder: Path, name: str, chunks: Any, stop: Callable[[], bool] = never) -> None:
        def each() -> Iterator[bytes]:
            for chunk in chunks:
                written["bytes"] += len(chunk) if name.endswith(".jsonl") else 0
                yield chunk

        real(folder, name, each(), stop)

    monkeypatch.setattr(session_files, "write_new", counted)
    monkeypatch.setattr(session_files, "full_sync", no_sync)
    monkeypatch.setattr(session_files, "sync_folder", no_sync)
    return written


def test_a_source_sent_in_one_row_batches_costs_linear_writes_and_few_files(
    store: SessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The fold joins the segments when their charge and the lines outgrow the drafts: `n` one-row batches rewrite at
    most a constant per batch (the charge and the lines), whatever the source has grown to, and no call ever checks
    more segments than the drafts' size over the charge. Measured with a small charge, so that the source grows to
    many times it. Must not pass: a source rewritten every fixed number of batches (quadratic), or one file a batch."""
    charge = 1000
    monkeypatch.setattr(sessions, "SEGMENT_CHARGE", charge)
    written = _counted(monkeypatch)
    session_id, source_id = begun(store, rows(0, 1, pad=100))
    most, marks = 0, {}
    for i in range(1, 801):
        ok(store.stage(WINDOW, session_id, uid(), batch(source_id, rows(i, 1, pad=100))))
        source = seen(store, session_id).sources[0]
        most = max(most, len(source.segments))
        assert (len(source.segments) - 1) * charge <= source.size
        marks[i] = written["bytes"]
    assert marks[800] <= 800 * (charge + 600)
    assert marks[800] - marks[400] <= 1.5 * marks[400]  # linear: the second half costs about the first
    assert 10 < most < 200
    assert staged.MAX_DRAFT_BYTES // (1 << 16) == 1024  # the shipped charge's most segments at the bound


def test_hand_lines_never_make_every_call_fold(store: SessionStore, monkeypatch: pytest.MonkeyPatch) -> None:
    """The lines a fold keeps are weighed against, not for, the next one: a log of hand lines longer than the drafts is
    not rewritten at every call."""
    session_id, _ = begun(store, rows(0, 1))
    _counted(monkeypatch)
    folds: set[int] = set()
    for i in range(200):
        ok(store.stage(WINDOW, session_id, uid(), setting(f"h{i}", payee="Cash")))
        folds.add(seen(store, session_id).folded_through)
    assert len(folds) < 20
    assert len(store.hand_lines(WINDOW, session_id, lambda d: d, never)) == 200


def long_answer(_v: View) -> str:
    return "a" * 1000


def test_the_trigger_counts_a_lines_answer_too(store: SessionStore, tmp_path: Path) -> None:
    """A line of 5,000 bytes whose edit is 20 counts 5,000: the log never outgrows the drafts by its answers."""
    session_id, _ = begun(store, rows(0, 10, pad=300))
    size = seen(store, session_id).sources[0].size
    step = Step("edited", long_answer, edits=((draft_target("d0"), set_fields({"n": 1})),))
    for _ in range(12):
        ok(store.stage(WINDOW, session_id, uid(), step))
        assert (root(tmp_path) / session_id / EDITS).stat().st_size <= size
    assert seen(store, session_id).folded_through > 0


def test_a_fold_holds_the_log_as_bytes_never_parsed(store: SessionStore, monkeypatch: pytest.MonkeyPatch) -> None:
    """BL-1543: the fold's peak memory is about the log's own size (parsed whole it was about ten times it)."""
    _counted(monkeypatch)
    n = 60
    session_id, _ = begun(store, rows(0, n, pad=80_000))
    match = {"candidates": [{"date": "2026-01-01", "amount": "1.00", "n": k} for k in range(20)]}
    for i in range(n):  # a line of about 40 KB each
        ok(store.stage(WINDOW, session_id, uid(), setting(f"d{i}", **{f"m{k}": match for k in range(40)})))
    v = seen(store, session_id)
    assert v.folded_through == 0
    folder = store._root / session_id  # pyright: ignore[reportPrivateUsage]
    log = (folder / EDITS).stat().st_size
    assert log > 2_000_000
    tracemalloc.start()
    try:
        assert store._fold(folder, v, never, None) is not None  # pyright: ignore[reportPrivateUsage]
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 1.6 * log, (peak, log)
