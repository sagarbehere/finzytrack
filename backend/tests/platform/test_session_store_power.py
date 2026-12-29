"""The session store after a power loss, and a log that lost lines (`app.platform.sessions`; S1515 fix round 1: the
data-safety red team's RT-1 to RT-5, the verifier's V-1 to V-3; shared-layer §2.8).

Spec: whatever was answered is there after a power loss, a repeat's answer included: the log is synced before an
answer, an answer file, a snapshot or an ending record is based on what it holds. A log that is missing, emptied or
short of lines since the last fold is damage to every read and call, and no byte changes. At the byte bound a fold that
fails says what failed, and `TooLarge` is said only after a fold that worked. A fold holds the log once at most, for
hand lines too, and joins batches that hold no draft.
"""

from __future__ import annotations

import contextlib
import errno
import json
import os
import tracemalloc
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from app.importing.core.session import set_fields
from app.platform import sessions
from app.platform.adapters import session_files
from app.platform.sessions import (
    EDITS,
    SESSION,
    Answered,
    SessionStore,
    Stale,
    TooLarge,
    Unknown,
    Unreadable,
    draft_target,
)
from tests.platform.power_loss import LOSSES, Disk, Node, lay
from tests.platform.steps import TEST_BODY, Step
from tests.platform.test_session_segments import (
    State,
    _append_only,  # pyright: ignore[reportPrivateUsage]
    _append_then_fold,  # pyright: ignore[reportPrivateUsage]
    _as_format,  # pyright: ignore[reportPrivateUsage]
    _as_format_2,  # pyright: ignore[reportPrivateUsage]
    _counted,  # pyright: ignore[reportPrivateUsage]
    batch,
    begun,
    bounded,
    files_of,
    held_bytes,
    never,
    ok,
    open_store,
    rows,
    seen,
    setting,
    state,
)
from tests.platform.test_session_store import AGENT, WINDOW, echo, root, uid

pytestmark = [pytest.mark.inv("INV-22"), pytest.mark.inv("INV-10")]


@pytest.fixture
def store(tmp_path: Path) -> SessionStore:
    return open_store(tmp_path)


def _nothing(*_args: Any) -> None:
    """No fold after a call."""


def _refuses(*_args: Any) -> bool:
    return False


# -- a power loss (RT-1, RT-3) ---------------------------------------------------------------------------------------


class Case:
    """One call on a session whose earlier calls are synced: how to make it, and the states before and after it."""

    def __init__(self, shape: str, base: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.shape, self.base, self.rid = shape, base, uid()
        self.before: State | None = None
        monkeypatch.setattr(sessions, "SEGMENT_CHARGE", 0 if shape in ("append", "bound") else 1 << 16)
        store = open_store(base)
        root(base).mkdir(parents=True)
        if shape == "create":
            self.session_id, self.source_id = uid(), uid()
            return
        made = _append_only if shape in ("append", "edit") else _append_then_fold
        self.session_id, self.source_id = made(store)
        self.before = state(store, self.session_id)
        if shape == "bound":
            bounded(monkeypatch, held_bytes(base, self.session_id, store) + 350)

    def call(self, base: Path, rid: str | None = None) -> Any:
        store = open_store(base)
        if self.shape == "create":
            step = batch(self.source_id, rows(0, 3), append=False)
            return store.create(WINDOW, self.session_id, rid or self.rid, step)
        edit = self.shape in ("edit", "fold")
        step = setting("d0", payee="New") if edit else batch(self.source_id, rows(30, 3), batches=2)
        return store.stage(WINDOW, self.session_id, rid or self.rid, step)

    def found(self, base: Path) -> State | None:
        store = open_store(base)
        if isinstance(store.view(WINDOW, self.session_id), Unknown):
            return None
        return state(store, self.session_id)


SHAPES = ["create", "append", "edit", "fold", "bound"]


@pytest.mark.parametrize("shape", SHAPES)
def test_a_power_loss_at_any_moment_leaves_the_state_before_or_after_and_never_loses_an_answered_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, shape: str
) -> None:
    case = Case(shape, tmp_path / "live", monkeypatch)
    disk = Disk(case.base)
    with disk.recording(monkeypatch):
        answer = ok(case.call(case.base)).answer
    after = case.found(case.base)
    assert after != case.before
    assert len(disk.states) > 15
    for i, held in enumerate(disk.states):
        for k, (names, content) in enumerate(LOSSES):
            left = lay(held, tmp_path / f"{i}-{k}", names=names, content=content)
            found = case.found(left)
            assert found in (case.before, after), (i, k)
            assert found == after or i < len(disk.states) - 1, k
            again = ok(case.call(left))
            assert (again.answer, again.repeated) == (answer, found == after), (i, k)
            assert case.found(left) == after, (i, k)


@pytest.mark.parametrize("shape", SHAPES)
@pytest.mark.parametrize("next_call", ["the repeat", "earlier", "another call, refused", "another call"])
def test_what_a_new_process_answers_after_a_crash_survives_a_power_loss(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, shape: str, next_call: str
) -> None:
    """RT-1: the app dies at any moment of a call, so its line may be in the file and not synced; a new process answers
    from it, and the power goes. Must not pass: a repeat answered "done" for a call that is then gone; an answer file
    or a snapshot kept without the line it was written from (the repeat would answer "done" for ever); a create's
    repeat answered by `earlier` while its folder's name is not synced (fix round 2, RT2-1)."""
    case = Case(shape, tmp_path / "live", monkeypatch)
    disk = Disk(case.base)
    with disk.recording(monkeypatch):
        ok(case.call(case.base))
    after = case.found(case.base)
    for i, held in enumerate(disk.states):
        base = lay(held, tmp_path / f"{i}", names=True, content=True)
        applied = case.found(base) == after
        reopened = Disk(base, held)
        store, sid = open_store(base), case.session_id
        with reopened.recording(monkeypatch):
            if next_call == "the repeat":
                out = ok(case.call(base))
                assert out.repeated == applied, i
            elif next_call == "earlier":  # as `import.parse_file` does, before it reads its file
                first = store.earlier(WINDOW, None if shape == "create" else sid, case.rid, TEST_BODY)
                assert isinstance(first, Answered) == applied, i
            elif next_call == "another call, refused":
                out = store.stage(WINDOW, sid, uid(), setting("d2", payee="Z"), expected_revision=99)
                assert isinstance(out, (Stale, Unknown)), i
            else:
                out = store.stage(WINDOW, sid, uid(), setting("d2", payee="Later"))
                assert isinstance(out, (Answered, Unknown)), i
        wanted = case.found(base)
        for k, (names, content) in enumerate(LOSSES):
            left = lay(reopened.states[-1], tmp_path / f"{i}-{k}", names=names, content=content)
            if next_call != "another call, refused":
                assert case.found(left) == wanted, (i, k)
            ok(case.call(left))
            found = case.found(left)
            assert found is not None
            assert after is not None
            assert len(found[1][0][1]) == len(after[1][0][1]), (i, k)  # the batch is there once
            assert found[1][0][1][0] == after[1][0][1][0], (i, k)  # and the edit of d0


@pytest.mark.parametrize("shape", ["append", "fold", "bound"])
def test_a_sync_that_fails_never_costs_an_answered_call_at_a_power_loss(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, shape: str
) -> None:
    """RT-3: each sync in turn fails, then the next call runs and the power goes. Must not pass: a line answered in a
    rewritten log whose new name was never synced."""
    failed = 0
    for at in range(1, 100):
        with monkeypatch.context() as m:
            case = Case(shape, tmp_path / f"{at}", m)
            disk = Disk(case.base)
            store, sid = open_store(case.base), case.session_id
            answered = [False, False]
            with disk.recording(m, fail_sync=at):
                try:
                    answered[0] = isinstance(case.call(case.base), Answered)
                except OSError:
                    failed += 1
                ends = [disk.state()]
                if answered[0]:
                    bounded(m, 1 << 30)
                    with contextlib.suppress(OSError):
                        answered[1] = isinstance(store.stage(WINDOW, sid, uid(), setting("d1", payee="B")), Answered)
                    ends.append(disk.state())
            wanted = case.found(case.base)
            assert wanted is not None
            for j, end in enumerate(ends):
                for k, (names, content) in enumerate(LOSSES):
                    left = lay(end, tmp_path / f"{at}-{j}-{k}", names=names, content=content)
                    found = case.found(left)
                    assert found is not None
                    if j == len(ends) - 1 and any(answered):
                        assert found == wanted, (at, k)
                    bounded(m, 1 << 30)
                    out = ok(case.call(left))
                    if answered[0]:
                        assert out.repeated, (at, k)  # its answer is still known, though a fold dropped its line
                    again = case.found(left)
                    assert again is not None
                    assert len(again[1][0][1]) == (33 if shape == "append" else 6 if shape == "bound" else 3), (at, k)
            if disk.syncs < at:
                break
    else:
        pytest.fail("more syncs than tried")
    assert failed > 1


@pytest.mark.parametrize("next_call", ["folds", "appends"])
@pytest.mark.parametrize("how", ["killed", "its sync failed"])
def test_a_line_is_followed_or_folded_only_when_its_answer_file_survives_a_power_loss(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, how: str, next_call: str
) -> None:
    """A call's answer file is in place and its name not synced (the app died there, or the disk refused that sync);
    the next call folds or adds its line, and the power goes at any moment of it. Must not pass: the answer gone and
    its line folded away, or no longer the last one, so the repeat adds the batch twice (fix round 2, RT2-3)."""
    case = Case("append", tmp_path / "live", monkeypatch)
    disk = Disk(case.base)
    folder = (*root(case.base).relative_to(case.base).parts, case.session_id, "answers")
    name = f"{case.rid}.json"

    def answers(node: Node) -> Node:
        for part in folder:
            node = node.names[part]
        return node

    with disk.recording(monkeypatch), monkeypatch.context() as m:
        synced = session_files.sync_folder

        def refused(path: Path) -> None:
            if how != "killed" and (path / name).exists():
                raise OSError(errno.EIO, "sync")
            synced(path)

        m.setattr(session_files, "sync_folder", refused)
        ok(case.call(case.base))
    unsynced = [s for s in disk.states if name in answers(s).names and name not in answers(s).synced_names]
    held = unsynced[0 if how == "killed" else -1]
    base = lay(held, tmp_path / "second", names=True, content=True)
    second, store = Disk(base, held), open_store(base)
    if next_call == "folds":
        bounded(monkeypatch, held_bytes(base, case.session_id, store) + 100)
    with second.recording(monkeypatch):
        ok(store.stage(WINDOW, case.session_id, uid(), setting("d1", payee="B")))
    assert (seen(store, case.session_id).folded_through > 0) == (next_call == "folds")
    bounded(monkeypatch, 1 << 30)
    for i, state_ in enumerate(second.states):
        for k, (names, content) in enumerate(LOSSES):
            left = lay(state_, tmp_path / f"{i}-{k}", names=names, content=content)
            assert ok(case.call(left)).repeated, (i, k)
            found = case.found(left)
            assert found is not None
            assert len(found[1][0][1]) == 33, (i, k)


def test_a_create_whose_sync_failed_survives_a_power_loss_once_the_next_call_is_answered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each sync of a create fails in turn. Must not pass: a session left by a create that was told as failed, or one
    still at risk after the next call (until that call it is: a stated limit, shared-layer §2.8, RT2-2)."""
    answered = 0
    for at in range(1, 100):
        case = Case("create", tmp_path / f"{at}", monkeypatch)
        disk, store = Disk(case.base), open_store(case.base)
        with disk.recording(monkeypatch, fail_sync=at):
            try:
                ok(case.call(case.base))
            except (OSError, IndexError):  # IndexError: BL-1552
                assert case.found(case.base) is None, at
                continue
            if disk.syncs < at:
                break  # every sync of a create was tried
            ok(store.stage(WINDOW, case.session_id, uid(), setting("d1", payee="B")))
        answered += 1
        for k, (names, content) in enumerate(LOSSES):
            left = lay(disk.states[-1], tmp_path / f"{at}-{k}", names=names, content=content)
            assert case.found(left) == case.found(case.base), (at, k)
            assert ok(case.call(left)).repeated, (at, k)
    else:
        pytest.fail("more syncs than tried")
    assert answered > 1


@pytest.mark.parametrize("refused", ["sessions", "answers"])
def test_nothing_is_answered_while_the_disk_refuses_to_sync_what_it_rests_on(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, refused: str
) -> None:
    """Must not pass: a create's repeat told as done by `earlier`, or the next line written, on a name not synced."""
    session_id, rid = uid(), uid()
    ok(store.create(WINDOW, session_id, rid, batch(uid(), rows(0, 3), append=False)))
    folder = root(tmp_path) if refused == "sessions" else root(tmp_path) / session_id / "answers"
    before = state(store, session_id)
    call: Callable[[], Any] = partial(store.stage, WINDOW, session_id, uid(), setting("d1", payee="B"))
    if refused == "sessions":
        call = partial(store.earlier, WINDOW, None, rid, TEST_BODY)
    synced = session_files.sync_folder

    def fails(path: Path) -> None:
        if path == folder:
            raise OSError(errno.EIO, "disk")
        synced(path)

    with monkeypatch.context() as m:
        m.setattr(session_files, "sync_folder", fails)
        with pytest.raises(OSError, match="disk"):
            call()
    assert state(store, session_id) == before
    assert isinstance(store.earlier(WINDOW, None, rid, TEST_BODY), Answered)


def test_a_repeat_from_a_log_whose_new_name_was_never_synced_survives_a_power_loss(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The app dies just after a fold's rewrite of the log, then again in the next call, its line written: the repeat
    syncs the log's name as well as its bytes."""
    case = Case("fold", tmp_path / "live", monkeypatch)
    disk = Disk(case.base)
    log = (*root(case.base).relative_to(case.base).parts, case.session_id)
    with disk.recording(monkeypatch):
        ok(case.call(case.base))

    def at(node: Node) -> Node:
        for part in log:
            node = node.names[part]
        return node

    renamed = next(s for s in disk.states if at(s).names[EDITS] is not at(s).synced_names[EDITS])
    base = lay(renamed, tmp_path / "second", names=True, content=True)
    second = Disk(base, renamed)
    rid = uid()
    with second.recording(monkeypatch):
        ok(open_store(base).stage(WINDOW, case.session_id, rid, setting("d1", payee="B")))
    size = len(at(second.states[0]).names[EDITS].now)
    held = next(s for s in second.states if at(s).names[EDITS].now[size:].endswith(b"\n"))
    assert at(held).names[EDITS] is not at(held).synced_names[EDITS]
    again = lay(held, tmp_path / "third", names=True, content=True)
    third = Disk(again, held)
    with third.recording(monkeypatch):
        assert ok(open_store(again).stage(WINDOW, case.session_id, rid, setting("d1", payee="B"))).repeated
    left = lay(third.states[-1], tmp_path / "left", names=False, content=False)
    assert case.found(left) == case.found(again)


@pytest.mark.parametrize("torn", [False, True], ids=["whole", "torn"])
def test_a_line_neither_synced_nor_cut_back_is_not_answered_until_it_is_synced(
    store: SessionStore,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    torn: bool,
) -> None:
    """The disk refuses the line's sync (or the end of its write) and the cut back. Must not pass: the call answered,
    or its answer file written; the segment its line names removed, or a torn line counted as applied."""
    session_id, source_id = _append_only(store)
    folder, rid = root(tmp_path) / session_id, uid()
    real_write = os.write

    def fails(*_a: Any) -> None:
        raise OSError(errno.EIO, "disk")

    def half(fd: int, data: Any) -> int:
        if len(data) < 50:
            fails()
        return real_write(fd, data[: len(data) // 2])

    with monkeypatch.context() as m:
        real = session_files.full_sync

        def no_log_sync(fd: int) -> None:
            if os.fstat(fd).st_size == (folder / EDITS).stat().st_size:
                fails()
            real(fd)

        m.setattr(session_files, "full_sync", no_log_sync)
        m.setattr(os, "ftruncate", fails)
        if torn:
            m.setattr(os, "write", half)
        with pytest.raises(OSError, match="could not be synced"):
            store.stage(WINDOW, session_id, rid, batch(source_id, rows(30, 2)))
        assert not (folder / "answers" / f"{rid}.json").exists()
        if not torn:
            with pytest.raises(OSError, match="disk"):  # the repeat too, while the disk refuses
                store.stage(WINDOW, session_id, rid, batch(source_id, rows(30, 2)))
    assert seen(store, session_id).revision == (1 if torn else 2)
    again = ok(store.stage(WINDOW, session_id, rid, batch(source_id, rows(30, 2))))
    assert again.repeated == (not torn)
    assert len(state(store, session_id)[1][0][1]) == 32


@pytest.mark.parametrize("finisher", ["the repeat", "a create"])
def test_an_ending_found_after_a_crash_is_synced_before_it_is_told_or_recorded(
    store: SessionStore,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    finisher: str,
) -> None:
    session_id, _ = _append_only(store)
    rid = uid()
    base = tmp_path / "local"

    def fails(*_a: Any) -> None:
        raise OSError(errno.EIO, "disk")

    disk = Disk(base)
    monkeypatch.setattr(session_files, "retire_folder", fails)
    with disk.recording(monkeypatch):
        ok(store.discard(WINDOW, session_id, rid, Step("discarded", echo)))
    folder = root(tmp_path).relative_to(base).parts

    def log_of(node: Node) -> bytes:
        for part in (*folder, session_id, EDITS):
            node = node.names[part]
        return node.now

    held = next(s for s in disk.states if log_of(s).count(b"\n") == 2)  # the line written, not synced; nothing after it
    other = tmp_path / "other"
    lay(held, other / "local", names=True, content=True)
    reopened = Disk(other / "local", held)
    if finisher == "the repeat":
        monkeypatch.setattr(SessionStore, "_keep_ending", _refuses)
    if finisher == "the repeat":
        with monkeypatch.context() as m:
            m.setattr(session_files, "full_sync", fails)
            with pytest.raises(OSError, match="disk"):  # not told while the disk refuses the sync
                open_store(other).discard(WINDOW, session_id, rid, Step("discarded", echo))
    with reopened.recording(monkeypatch):
        if finisher == "the repeat":
            assert ok(open_store(other).discard(WINDOW, session_id, rid, Step("discarded", echo))).repeated
        else:
            begun(open_store(other), rows(0, 1))
            assert (root(other) / sessions.ENDED / f"{session_id}.json").exists()
    left = tmp_path / "left"
    lay(reopened.states[-1], left / "local", names=False, content=False)
    assert open_store(left).view(WINDOW, session_id) == Unknown()


# -- a log that lost lines (RT-2) --------------------------------------------------------------------------------------

LOST: dict[str, Callable[[list[bytes]], list[bytes]]] = {
    "emptied": lambda _lines: [],
    "the first line": lambda lines: lines[1:],
    "a middle line": lambda lines: [*lines[:-3], *lines[-2:]],
    "the last line": lambda lines: lines[:-1],
    "all but the last": lambda lines: lines[-1:],
}


@pytest.mark.parametrize("lost", [*LOST, "missing"])
@pytest.mark.parametrize("fold", ["never folded", "folded before", "an earlier format", "format 3", "format 4"])
def test_a_log_that_lost_lines_is_damage_to_every_read_and_call(
    store: SessionStore,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fold: str,
    lost: str,
) -> None:
    """The lines are those since the last fold. Must not pass: the session read with fewer edits, or a call that goes on
    from there; a byte changed."""
    owner = AGENT if lost == "a middle line" else WINDOW
    session_id, source_id = begun(store, rows(0, 20, pad=300), owner)
    folder = root(tmp_path) / session_id
    ok(store.stage(owner, session_id, uid(), setting("hand", payee="Cash")))
    if fold == "folded before":
        store._fold(folder, seen(store, session_id), never, None)  # pyright: ignore[reportPrivateUsage]
        assert seen(store, session_id).folded_through == 2
        assert (folder / EDITS).stat().st_size > 0
    monkeypatch.setattr(SessionStore, "_maybe_fold", _nothing)
    for k in range(4):
        ok(store.stage(owner, session_id, uid(), setting(f"d{k}", payee=f"E{k}")))
    if fold == "an earlier format":
        _as_format_2(folder)
    if fold in ("format 3", "format 4"):
        _as_format(int(fold[-1]), folder)
    assert state(store, session_id)[1][0][1][3]["payee"] == "E3"
    if lost == "missing":
        (folder / EDITS).unlink()
    else:
        lines = (folder / EDITS).read_bytes().splitlines(keepends=True)
        kept = lines[:-4] if fold == "folded before" and lost != "emptied" else []
        (folder / EDITS).write_bytes(b"".join([*kept, *LOST[lost](lines[len(kept) :])]))
    held = files_of(folder)
    calls: list[Callable[[], Any]] = [
        lambda: store.view(WINDOW, session_id),
        lambda: store.page(WINDOW, session_id, source_id, 0, 5),
        lambda: store.drafts(WINDOW, session_id, [source_id], lambda d: d, never),
        lambda: store.hand_lines(WINDOW, session_id, lambda d: d, never),
        lambda: store.stage(WINDOW, session_id, uid(), setting("d9", payee="Z")),
        lambda: store.discard(WINDOW, session_id, uid(), Step("discarded", echo)),
    ]
    for call in calls:
        with pytest.raises(Unreadable):
            call()
    assert store.stage(AGENT, session_id, uid(), setting("d9", payee="Z")) == Unknown()
    assert store.view(AGENT, session_id) == Unknown()
    assert files_of(folder) == held
    assert store.remove_damaged(WINDOW, session_id)


def test_a_lost_line_of_the_size_of_a_kept_one_is_damage(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The lines since the fold then seem to start at a whole line: the one the fold kept."""
    session_id, _ = begun(store, rows(0, 20, pad=300))
    folder = root(tmp_path) / session_id
    ok(store.stage(WINDOW, session_id, uid(), setting("hand", payee="x" * 900)))
    store._fold(folder, seen(store, session_id), never, None)  # pyright: ignore[reportPrivateUsage]
    kept = (folder / EDITS).stat().st_size
    monkeypatch.setattr(SessionStore, "_maybe_fold", _nothing)
    ok(store.stage(WINDOW, session_id, uid(), setting("d0", payee="")))
    size = (folder / EDITS).stat().st_size - kept
    ok(store.stage(WINDOW, session_id, uid(), setting("d1", payee="y" * (kept - size))))
    lines = (folder / EDITS).read_bytes().splitlines(keepends=True)
    assert len(lines[2]) == len(lines[0])
    ok(store.stage(WINDOW, session_id, uid(), setting("d2", payee="Z")))
    lines = (folder / EDITS).read_bytes().splitlines(keepends=True)
    (folder / EDITS).write_bytes(b"".join([lines[0], lines[1], lines[3]]))
    with pytest.raises(Unreadable):
        store.view(WINDOW, session_id)


def test_an_earlier_formats_line_in_anothers_place_is_damage(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_id, _ = begun(store, rows(0, 20, pad=300))
    monkeypatch.setattr(SessionStore, "_maybe_fold", _nothing)
    for k in range(5):
        ok(store.stage(WINDOW, session_id, uid(), setting(f"d{k}", payee=f"E{k}")))
    folder = root(tmp_path) / session_id
    _as_format_2(folder)
    lines = (folder / EDITS).read_bytes().splitlines(keepends=True)
    lines[1] = lines[2]
    (folder / EDITS).write_bytes(b"".join(lines))
    with pytest.raises(Unreadable):
        store.view(WINDOW, session_id)


@pytest.mark.parametrize("lost", ["emptied", "the last line", "a middle line"])
def test_a_session_with_no_sources_refuses_a_shortened_log_and_its_reads_find_a_gap(
    store: SessionStore, tmp_path: Path, lost: str
) -> None:
    session_id = uid()
    ok(store.create(WINDOW, session_id, uid(), setting("h0", payee="A")))
    for k in range(1, 5):
        ok(store.stage(WINDOW, session_id, uid(), setting(f"h{k}", payee="A")))
    path = root(tmp_path) / session_id / EDITS
    path.write_bytes(b"".join(LOST[lost](path.read_bytes().splitlines(keepends=True))))
    with pytest.raises(Unreadable):
        store.hand_lines(WINDOW, session_id, lambda d: d, never)
    if lost == "a middle line":
        ok(store.stage(WINDOW, session_id, uid(), setting("h9", payee="A")))  # stated: the next read refuses
        with pytest.raises(Unreadable):
            store.hand_lines(WINDOW, session_id, lambda d: d, never)
    else:
        with pytest.raises(Unreadable):
            store.stage(WINDOW, session_id, uid(), setting("h9", payee="A"))


def test_an_emptied_log_right_after_a_fold_is_the_folds_own(store: SessionStore, tmp_path: Path) -> None:
    """A fold that kept no line leaves the log empty: no line is missing."""
    session_id, _ = begun(store, rows(0, 5, pad=300))
    folder = root(tmp_path) / session_id
    store._fold(folder, seen(store, session_id), never, None)  # pyright: ignore[reportPrivateUsage]
    assert (folder / EDITS).read_bytes() == b""
    ok(store.stage(WINDOW, session_id, uid(), setting("d1", payee="Z")))
    assert seen(store, session_id).revision == 2


# -- at the byte bound (V-1, RT-4, RT-5) -------------------------------------------------------------------------------


def _at_the_bound(store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, owner: Any = WINDOW) -> str:
    session_id, _ = begun(store, rows(0, 20, pad=500), owner)
    for i in range(20):
        ok(store.stage(owner, session_id, uid(), setting("d0", payee=f"P{i}")))
    assert seen(store, session_id).folded_through == 0
    bounded(monkeypatch, held_bytes(tmp_path, session_id, store) + 100)
    return session_id


@pytest.mark.parametrize("what", ["the drafts", "the snapshot", "the snapshot's sync", "the log"])
def test_a_fold_that_fails_at_the_bound_says_so_and_never_too_large(
    store: SessionStore,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    what: str,
) -> None:
    """V-1. Must not pass: a full disk told as "reached its size limit"; the call applied; a retry refused once the
    disk works."""
    session_id = _at_the_bound(store, tmp_path, monkeypatch)
    before, rid = state(store, session_id), uid()
    with monkeypatch.context() as m:
        real, real_sync = session_files._write_part, session_files.sync_folder  # pyright: ignore[reportPrivateUsage]
        prefix = {"the drafts": "drafts-", "the snapshot": SESSION, "the log": EDITS}.get(what, "none")
        renamed: list[str] = []

        def write(folder: Path, name: str, *args: Any) -> Path:
            renamed.append(name)
            if name.startswith(prefix):
                raise OSError(errno.ENOSPC, "full")
            return real(folder, name, *args)

        def sync(folder: Path) -> None:
            if what == "the snapshot's sync" and renamed[-1:] == [SESSION]:
                raise OSError(errno.EIO, "full")
            real_sync(folder)

        m.setattr(session_files, "_write_part", write)
        m.setattr(session_files, "sync_folder", sync)
        with pytest.raises(OSError, match=r"full|sync failed"):
            store.stage(WINDOW, session_id, rid, setting("d1", payee="Z"))
        assert state(store, session_id) == before
    assert not ok(store.stage(WINDOW, session_id, rid, setting("d1", payee="Z"))).repeated
    assert state(store, session_id)[1][0][1][1]["payee"] == "Z"
    names = {p.name for p in (root(tmp_path) / session_id).glob("drafts-*")}
    if what in ("the drafts", "the snapshot"):
        assert names == set(sessions._names(seen(store, session_id).sources[0]))  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize("owner", [WINDOW, AGENT], ids=["window", "agent"])
def test_damage_the_fold_meets_at_the_bound_is_told_as_damage(
    store: SessionStore,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    owner: Any,
) -> None:
    session_id = _at_the_bound(store, tmp_path, monkeypatch, owner)
    path = root(tmp_path) / session_id / EDITS
    lines = path.read_bytes().splitlines(keepends=True)
    lines[3] = b"x" * (len(lines[3]) - 1) + b"\n"  # the same size: only what reads the line sees it
    path.write_bytes(b"".join(lines))
    held = files_of(path.parent)
    if owner is WINDOW:
        with pytest.raises(Unreadable):
            store.stage(owner, session_id, uid(), setting("d1", payee="Z"))
    else:
        assert store.stage(owner, session_id, uid(), setting("d1", payee="Z")) == Unknown()
    assert files_of(path.parent) == held


def test_a_batch_that_fits_once_the_fold_shortened_the_drafts_goes_in(
    store: SessionStore,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RT-4: the edits not yet folded emptied most memos, so the drafts shrink in the fold."""
    session_id, source_id = begun(store, rows(0, 20, pad=1000))
    with monkeypatch.context() as m:
        m.setattr(SessionStore, "_maybe_fold", _nothing)
        for k in range(15):
            ok(store.stage(WINDOW, session_id, uid(), setting(f"d{k}", memo="")))
    bound = held_bytes(tmp_path, session_id, store) + 100
    bounded(monkeypatch, bound)
    ok(store.stage(WINDOW, session_id, uid(), batch(source_id, rows(20, 8, pad=900))))
    assert held_bytes(tmp_path, session_id, store) <= bound
    assert len(state(store, session_id)[1][0][1]) == 28


def test_a_call_refused_again_at_the_bound_does_not_fold_again(
    store: SessionStore,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RT-5: with hand lines the log is never empty; a fold that has nothing to free is not run at every refusal."""
    session_id, _ = begun(store, rows(0, 20, pad=300))
    ok(store.stage(WINDOW, session_id, uid(), setting("hand", memo="h" * 500)))
    bound = held_bytes(tmp_path, session_id, store) + 10
    bounded(monkeypatch, bound)
    assert store.stage(WINDOW, session_id, uid(), setting("d1", payee="z" * 9000)) == TooLarge(bound)
    assert seen(store, session_id).folded_through == 2
    held = files_of(root(tmp_path) / session_id)
    assert store.stage(WINDOW, session_id, uid(), setting("d1", payee="z" * 9000)) == TooLarge(bound)
    assert files_of(root(tmp_path) / session_id) == held


# -- cost (V-2, V-3) ---------------------------------------------------------------------------------------------------


def test_a_fold_over_hand_lines_holds_the_log_once_as_bytes(
    store: SessionStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """V-2: the hand lines a fold keeps are written as they are read. It held them three times."""
    _counted(monkeypatch)
    session_id, _ = begun(store, rows(0, 60, pad=80_000))
    match = {"candidates": [{"date": "2026-01-01", "amount": "1.00", "n": k} for k in range(20)]}
    for i in range(60):  # a line of about 40 KB each
        ok(store.stage(WINDOW, session_id, uid(), setting(f"h{i}", **{f"m{k}": match for k in range(40)})))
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
    assert len(store.hand_lines(WINDOW, session_id, lambda _d: 1, never)) == 60


def test_batches_with_no_draft_are_joined_too(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """V-3: an empty batch costs a line and two files, so a source of nothing else is folded as any other."""
    _counted(monkeypatch)
    session_id, source_id = begun(store, [])
    ok(store.stage(WINDOW, session_id, uid(), setting("hand", payee="Cash")))
    for i in range(100):
        ok(store.stage(WINDOW, session_id, uid(), batch(source_id, [], batches=i)))
        assert len(seen(store, session_id).sources[0].segments) <= 2
    folder = root(tmp_path) / session_id
    assert len(list(folder.glob("drafts-*"))) <= 4
    assert (folder / EDITS).stat().st_size < 2000
    assert json.loads((folder / SESSION).read_bytes())["revision"] == 102
    assert state(store, session_id)[2] == [{"draft_id": "hand", "payee": "Cash"}]


def test_an_edit_target_no_source_holds_survives_a_fold_of_an_empty_source(store: SessionStore) -> None:
    session_id, _ = begun(store, [])
    step = Step("edited", echo, edits=((draft_target("h1"), set_fields({"payee": "A"})), ("l:x@y", {"k": 1})))
    ok(store.stage(WINDOW, session_id, uid(), step))
    assert seen(store, session_id).folded_through == 2
    ok(store.stage(WINDOW, session_id, uid(), setting("h1", memo="B")))
    assert state(store, session_id)[2] == [{"draft_id": "h1", "payee": "A", "memo": "B"}]
