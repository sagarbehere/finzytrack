"""The one session store under failed file calls, crashes, damage and reads racing a write (`app.platform.sessions`;
A-import B.3 "Session store", B.4 "Session store"; shared-layer §2.8; INV-22; S0307 fix round 1: the verifier's F1-F11
and the data-safety red team's RT-1-RT-14, each turned into a product test here).

Spec: once a call's line is in the edits it is answered as applied, whatever its answer file, its snapshot or its fold
then do; a change whose sync fails is either cut back (not applied) or in place and kept (applied), never removed
while a snapshot names it; a create is made whole or not at all; a source not committed leaves nothing and its retry
works; a read never calls a session damaged because a write changed it meanwhile; whatever a page refuses as damaged a
stage refuses too, where both read it; edits of draft targets no source holds are kept by every fold; the call that
ended a session answers its repeat after the folder is gone, and nothing else does.
"""

from __future__ import annotations

import contextlib
import errno
import json
import os
import sys
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import pytest

from app.importing.core.session import CHART
from app.importing.session_family import FAMILY
from app.platform import sessions
from app.platform.adapters import session_files
from app.platform.sessions import (
    EDITS,
    SESSION,
    Answered,
    Damaged,
    Family,
    NewSource,
    Reused,
    SessionStore,
    Stale,
    Unknown,
    Unreadable,
    View,
    draft_target,
)
from tests.platform.session_store_support import (
    AGENT,
    AGENT_OTHER_THREAD,
    OTHER,
    WINDOW,
    Clock,
    created,
    echo,
    root,
    uid,
)
from tests.platform.steps import Step

pytestmark = [pytest.mark.inv("INV-22")]


def counting(record: dict[str, Any], ops: Any) -> dict[str, Any]:
    """A fold that counts the edits applied to a draft: an edit applied twice, or lost, shows in `n`."""
    return {**record, "n": record.get("n", 0) + 1}


COUNTED = Family("import", "import-sessions", CHART, counting)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store(tmp_path: Path, clock: Clock) -> SessionStore:
    """Import's family with a counting fold. The drafts are padded (`source`), so the second edit's line folds."""
    return SessionStore(tmp_path / "local" / "k", COUNTED, clock.now)


def bump(store: SessionStore, session_id: str, draft: str = "d0", rid: str | None = None, owner: Any = WINDOW) -> Any:
    return store.stage(owner, session_id, rid or uid(), Step("edited", echo, edits=((draft_target(draft), "x" * 40),)))


def _keep(folder: Path, name: str) -> None:
    """`session_files.remove` as a crash before it, or a reader holding the file on Windows, leaves it: nothing."""


def count(store: SessionStore, session_id: str, source_id: str) -> int:
    return store.page(WINDOW, session_id, source_id, 0, 1)[0].get("n", 0)


def revision(store: SessionStore, session_id: str, viewer: Any = WINDOW) -> int:
    v = store.view(viewer, session_id)
    assert isinstance(v, View), v
    return v.revision


def snapshot_of(tmp_path: Path, session_id: str) -> dict[str, Any]:
    return json.loads((root(tmp_path) / session_id / SESSION).read_bytes())


# -- after the commit point (F1/RT-1, F2/RT-4, RT-3) -----------------------------------------------------------------


def test_a_fold_whose_snapshot_is_renamed_but_whose_folder_sync_fails_keeps_the_drafts_it_names(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F1/RT-1: once the fold's snapshot is renamed into place it names the new generation: nothing it names goes."""
    session_id, source_id = created(store, n=1)
    real_rename, real_sync = session_files._rename, session_files.sync_folder  # pyright: ignore[reportPrivateUsage]
    state = {"fail": False, "fired": False}

    def rename(part: Path, target: Path, *, replacing: bool) -> None:
        fold = target.name == SESSION and b'"folded_through":0,' not in part.read_bytes()
        real_rename(part, target, replacing=replacing)
        if fold and not state["fired"]:
            state["fired"] = state["fail"] = True

    def sync(path: Path) -> None:
        if state["fail"]:
            state["fail"] = False
            raise OSError(errno.EIO, "folder sync")
        real_sync(path)

    monkeypatch.setattr(session_files, "_rename", rename)
    monkeypatch.setattr(session_files, "sync_folder", sync)
    for _ in range(2):
        assert isinstance(bump(store, session_id), Answered)
    assert state["fired"]
    monkeypatch.undo()
    v = store.view(WINDOW, session_id)
    assert isinstance(v, View)
    gen = v.sources[0].segments[0].number
    present = {p.name for p in (root(tmp_path) / session_id).glob("drafts-*")}
    assert {f"drafts-{source_id}.{gen}.jsonl", f"drafts-{source_id}.{gen}.idx"} <= present
    assert count(store, session_id, source_id) == 2
    assert isinstance(bump(store, session_id), Answered)
    assert count(store, session_id, source_id) == 3


def test_an_answer_file_that_cannot_be_written_after_the_line_leaves_the_call_answered_and_its_retry_repeated(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F2/RT-4: the line is the commit point; the answer it carries answers a retry while the disk stays full, and a
    fold never drops the line whose answer file is missing."""
    session_id, source_id = created(store, n=1)
    real = session_files.write_new
    full = {"on": True}

    def no_space(folder: Path, name: str, chunks: Any, stop: Callable[[], bool] = lambda: False) -> None:
        if folder.name == "answers" and full["on"]:
            raise OSError(errno.ENOSPC, "full")
        real(folder, name, chunks, stop)

    assert isinstance(bump(store, session_id), Answered)
    monkeypatch.setattr(session_files, "write_new", no_space)
    rid = uid()
    first = bump(store, session_id, rid=rid)  # the second edit: past the drafts' size, so it would fold
    assert isinstance(first, Answered)
    assert first.answer == {"revision": 3, "state": "reviewing"}
    again = bump(store, session_id, rid=rid)  # the disk still full
    assert isinstance(again, Answered)
    assert (again.answer, again.repeated) == (first.answer, True)
    assert (revision(store, session_id), count(store, session_id, source_id)) == (3, 2)
    full["on"] = False
    later = bump(store, session_id, rid=rid)
    assert isinstance(later, Answered)
    assert (later.answer, later.repeated) == (first.answer, True)
    assert isinstance(bump(store, session_id), Answered)
    assert (revision(store, session_id), count(store, session_id, source_id)) == (4, 3)
    again = bump(store, session_id, rid=rid)
    assert isinstance(again, Answered)
    assert again.repeated
    assert count(store, session_id, source_id) == 3


def test_a_new_call_while_the_last_answer_cannot_be_written_fails_before_it_applies(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F2: only the last line may lack its answer file; a later call that cannot write it applies nothing, so the
    first call's retry is still answered from its line, never applied again."""
    session_id, source_id = created(store, n=3)
    real = session_files.write_new

    def no_space(folder: Path, name: str, chunks: Any, stop: Callable[[], bool] = lambda: False) -> None:
        if folder.name == "answers":
            raise OSError(errno.ENOSPC, "full")
        real(folder, name, chunks, stop)

    monkeypatch.setattr(session_files, "write_new", no_space)
    rid = uid()
    assert isinstance(bump(store, session_id, rid=rid), Answered)
    with pytest.raises(OSError, match="full"):
        bump(store, session_id)
    assert (revision(store, session_id), count(store, session_id, source_id)) == (2, 1)
    monkeypatch.setattr(session_files, "write_new", real)
    assert isinstance(bump(store, session_id), Answered)
    again = bump(store, session_id, rid=rid)
    assert isinstance(again, Answered)
    assert again.repeated
    assert (revision(store, session_id), count(store, session_id, source_id)) == (3, 2)


def test_an_append_whose_sync_fails_is_cut_back_so_the_call_was_not_applied(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RT-4: the append raised, so the line must not stay: a redo with the same request id applies it once."""
    session_id, source_id = created(store, n=1)
    real = session_files.full_sync
    armed = {"on": True}

    def sync(fd: int) -> None:
        if armed["on"]:
            armed["on"] = False
            raise OSError(errno.EIO, "sync")
        real(fd)

    monkeypatch.setattr(session_files, "full_sync", sync)
    rid = uid()
    with pytest.raises(OSError, match="sync"):
        bump(store, session_id, rid=rid)
    assert (revision(store, session_id), count(store, session_id, source_id)) == (1, 0)
    assert (root(tmp_path) / session_id / EDITS).read_bytes().count(b"\n") == 1
    out = bump(store, session_id, rid=rid)
    assert isinstance(out, Answered)
    assert not out.repeated
    assert (revision(store, session_id), count(store, session_id, source_id)) == (2, 1)


def test_a_create_whose_snapshot_cannot_be_written_fails_and_leaves_no_session(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RT-3: nothing of a create is committed until its folder is in place, so a failed snapshot fails the create."""
    real = session_files._write_part  # pyright: ignore[reportPrivateUsage]

    def no_space(folder: Path, name: str, chunks: Any, stop: Callable[[], bool]) -> Path:
        if name == SESSION and folder.name.startswith("."):
            raise OSError(errno.ENOSPC, "full")
        return real(folder, name, chunks, stop)

    monkeypatch.setattr(session_files, "_write_part", no_space)
    with pytest.raises(OSError, match="full"):
        created(store, owner=AGENT)
    monkeypatch.undo()
    assert store.views(WINDOW) == []
    assert store.views(AGENT) == []
    assert not [p for p in root(tmp_path).iterdir() if not p.name.startswith(".") or p.name.endswith(".part")]


# -- one rule for damage (F3/RT-12, F4/RT-13, F11, RT-9) -------------------------------------------------------------


def test_a_fold_that_meets_a_damaged_line_leaves_the_call_answered_and_the_page_refused(
    store: SessionStore, tmp_path: Path
) -> None:
    """F3/RT-12: a line before the snapshot's revision is read only by a page and a fold; the fold that meets it
    leaves the session as it is (the call already applied), the page refuses the session whole."""
    session_id, source_id = created(store, n=20)
    edits = root(tmp_path) / session_id / EDITS
    for d in ("d0", "d1", "d2"):
        assert isinstance(bump(store, session_id, d), Answered)
    lines = edits.read_bytes().splitlines(keepends=True)
    edits.write_bytes(lines[0] + b"x" * (len(lines[1]) - 1) + b"\n" + b"".join(lines[2:]))  # r=2 damaged in place
    for i in range(3):  # past the drafts' size: each of these tries a fold
        out = bump(store, session_id, f"d{i % 3}")
        assert isinstance(out, Answered)
        assert out.answer["revision"] == 5 + i
    with pytest.raises(Unreadable):
        store.page(WINDOW, session_id, source_id, 0, 1)


def test_a_duplicated_line_is_refused_by_a_read_a_page_and_a_stage(store: SessionStore, tmp_path: Path) -> None:
    """RT-12: revisions rise strictly; a page never applies a line twice."""
    session_id, source_id = created(store, n=3)
    assert isinstance(bump(store, session_id), Answered)
    edits = root(tmp_path) / session_id / EDITS
    edits.write_bytes(edits.read_bytes() + edits.read_bytes().splitlines(keepends=True)[-1])
    with pytest.raises(Unreadable):
        store.page(WINDOW, session_id, source_id, 0, 1)
    with pytest.raises(Unreadable):
        store.view(WINDOW, session_id)
    with pytest.raises(Unreadable):
        bump(store, session_id)
    assert store.views(WINDOW) == [Damaged(session_id)]


def test_a_duplicated_line_older_than_the_snapshot_is_never_applied_twice_by_a_page(
    store: SessionStore, tmp_path: Path
) -> None:
    """RT-12: a page reads every line past the last fold; one repeated before the snapshot's is refused, not counted
    twice (the read of the tail does not reach it)."""
    session_id, source_id = created(store, n=20)
    for _ in range(2):
        assert isinstance(bump(store, session_id), Answered)
    edits = root(tmp_path) / session_id / EDITS
    lines = edits.read_bytes().splitlines(keepends=True)
    edits.write_bytes(lines[0] + lines[1] + lines[1] + lines[2])  # r=1, r=2, r=2, r=3; the snapshot is at 3
    with pytest.raises(Unreadable):
        store.page(WINDOW, session_id, source_id, 0, 1)


def test_a_file_where_the_answers_folder_belongs_is_damage_when_the_edits_are_empty_after_a_fold(
    store: SessionStore, tmp_path: Path
) -> None:
    """F4: after a fold that keeps no line, no answer file is read; the answers' kind is still checked."""
    session_id, _ = created(store, n=1)
    for _ in range(2):
        assert isinstance(bump(store, session_id), Answered)
    folder = root(tmp_path) / session_id
    assert (folder / EDITS).read_bytes() == b""  # folded, nothing kept
    answers = folder / "answers"
    for p in answers.iterdir():
        p.unlink()
    answers.rmdir()
    answers.write_bytes(b"x")
    with pytest.raises(Unreadable):
        store.view(WINDOW, session_id)
    assert store.views(WINDOW) == [Damaged(session_id)]


@pytest.mark.parametrize("which", ["jsonl", "idx"])
def test_a_cut_drafts_or_index_file_refuses_the_session_to_every_call(
    store: SessionStore, tmp_path: Path, which: str
) -> None:
    """RT-12: the snapshot names each generation's sizes; a file of another size is damage, refused by all alike."""
    session_id, source_id = created(store, n=3)
    path = next((root(tmp_path) / session_id).glob(f"drafts-*.{which}"))
    path.write_bytes(path.read_bytes()[:-3])
    with pytest.raises(Unreadable):
        store.page(WINDOW, session_id, source_id, 0, 3)
    with pytest.raises(Unreadable):
        store.view(WINDOW, session_id)
    with pytest.raises(Unreadable):
        bump(store, session_id)
    assert bump(store, session_id, owner=AGENT) == Unknown()
    assert store.views(WINDOW) == [Damaged(session_id)]
    assert store.remove_damaged(WINDOW, session_id) is True


@pytest.mark.parametrize("kind", ["folder", "link"])
def test_something_other_than_a_file_at_the_edits_is_damage_the_window_may_remove(
    store: SessionStore, tmp_path: Path, kind: str
) -> None:
    """F4/RT-13: `NotRegular` anywhere in a session's read is `Unreadable`, never INTERNAL."""
    session_id, _ = created(store, owner=AGENT, n=1)
    edits = root(tmp_path) / session_id / EDITS
    edits.unlink()
    if kind == "folder":
        edits.mkdir()
    else:
        (tmp_path / "elsewhere").write_bytes(b"")
        edits.symlink_to(tmp_path / "elsewhere")
    with pytest.raises(Unreadable):
        store.view(WINDOW, session_id)
    assert store.view(AGENT, session_id) == Unknown()
    with pytest.raises(Unreadable):
        bump(store, session_id)
    assert bump(store, session_id, owner=AGENT) == Unknown()
    assert store.views(WINDOW) == [Damaged(session_id)]
    assert store.remove_damaged(WINDOW, session_id) is True
    assert not (root(tmp_path) / session_id).exists()


def test_a_file_where_the_answers_folder_belongs_is_damage(store: SessionStore, tmp_path: Path) -> None:
    """F4: the session's answers are a folder; anything else there is not as the store leaves it."""
    session_id, _ = created(store, n=1)
    answers = root(tmp_path) / session_id / "answers"
    for p in answers.iterdir():
        p.unlink()
    answers.rmdir()
    answers.write_bytes(b"x")
    assert store.views(WINDOW) == [Damaged(session_id)]
    with pytest.raises(Unreadable):
        bump(store, session_id)
    assert store.remove_damaged(WINDOW, session_id) is True


def test_a_link_at_the_session_folders_name_is_refused_and_its_target_left_alone(
    store: SessionStore, tmp_path: Path
) -> None:
    """F11: the session folder itself is never followed through a link."""
    session_id, _ = created(store, n=1)
    real = root(tmp_path) / session_id
    elsewhere = tmp_path / "elsewhere"
    real.rename(elsewhere)
    (root(tmp_path) / session_id).symlink_to(elsewhere, target_is_directory=True)
    before = (elsewhere / EDITS).read_bytes()
    with pytest.raises(Unreadable):
        store.view(WINDOW, session_id)
    with pytest.raises(Unreadable):
        bump(store, session_id)
    assert (elsewhere / EDITS).read_bytes() == before
    assert store.views(WINDOW) == [Damaged(session_id)]
    assert store.remove_damaged(WINDOW, session_id) is True
    assert not os.path.lexists(root(tmp_path) / session_id)
    assert (elsewhere / EDITS).read_bytes() == before


def test_a_damaged_last_answer_makes_the_session_damaged_to_reads_and_writes_alike(
    store: SessionStore, tmp_path: Path
) -> None:
    """RT-9: a write reads the last line's answer; so does every read, so a list never shows as fine what a write
    refuses, and the window's way out removes it."""
    session_id, _ = created(store, n=1)
    rid = uid()
    assert isinstance(bump(store, session_id, rid=rid), Answered)
    (root(tmp_path) / session_id / "answers" / f"{rid}.json").write_bytes(b"{")
    with pytest.raises(Unreadable):
        bump(store, session_id)
    with pytest.raises(Unreadable):
        store.view(WINDOW, session_id)
    assert store.views(WINDOW) == [Damaged(session_id)]
    assert store.remove_damaged(WINDOW, session_id) is True


# -- reads racing a write (RT-5, F6/RT-6) ----------------------------------------------------------------------------


def _between(
    monkeypatch: pytest.MonkeyPatch, name: str, matches: Callable[[Path], bool], meanwhile: Callable[[], None]
):
    """Patch `session_files.<name>` so that its first call on a path `matches` first runs `meanwhile` (another call,
    holding the session's turn, while this read is under way)."""
    real = getattr(session_files, name)
    state = {"armed": True}

    def patched(path: Path, *args: Any) -> Any:
        if state["armed"] and matches(path):
            state["armed"] = False
            meanwhile()
        return real(path, *args)

    monkeypatch.setattr(session_files, name, patched)
    return state


def test_a_list_that_meets_a_fold_and_a_call_meanwhile_reads_again_and_never_says_damaged(
    store: SessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RT-5: the read took the snapshot at revision 1; a fold (edits emptied) and one more call land before it reads
    the edits. It reads again instead of calling the session damaged."""
    session_id, _ = created(store, n=1)

    def meanwhile() -> None:
        for _ in range(3):  # r=2; r=3 folds (the edits emptied); r=4
            assert isinstance(bump(store, session_id), Answered)

    state = _between(monkeypatch, "opened", lambda p: p.name == EDITS, meanwhile)
    listed = store.views(WINDOW)
    assert not state["armed"]
    assert [(type(v).__name__, getattr(v, "revision", None)) for v in listed] == [("View", 4)]


def test_a_get_that_meets_a_fold_reads_again(store: SessionStore, monkeypatch: pytest.MonkeyPatch) -> None:
    session_id, _ = created(store, owner=AGENT, n=1)

    def meanwhile() -> None:
        for _ in range(3):
            assert isinstance(bump(store, session_id, owner=AGENT), Answered)

    _between(monkeypatch, "opened", lambda p: p.name == EDITS, meanwhile)
    assert revision(store, session_id, AGENT) == 4


def test_a_page_read_during_a_fold_reads_the_new_generation_with_every_edit(
    store: SessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F6/RT-6 (I6's drafts.list is a query, with no turn): a page whose generation a fold removed meanwhile reads
    again, never fails and never shows the drafts without their edits."""
    session_id, source_id = created(store, n=1)
    assert isinstance(bump(store, session_id), Answered)

    def meanwhile() -> None:
        for _ in range(3):
            assert isinstance(bump(store, session_id), Answered)

    _between(monkeypatch, "read_at", lambda p: p.name.endswith(".idx"), meanwhile)
    assert count(store, session_id, source_id) == 4


def test_a_page_read_that_meets_a_fold_whose_old_generation_stays_readable_never_shows_the_drafts_without_edits(
    store: SessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RT-6 (Windows: a reader holding the old generation keeps its removal from happening): the page's read succeeds
    on the old generation while the edits were rewritten; it reads again because the snapshot changed."""
    session_id, source_id = created(store, n=1)
    assert isinstance(bump(store, session_id), Answered)
    real_remove = session_files.remove

    def meanwhile() -> None:
        monkeypatch.setattr(session_files, "remove", _keep)  # the old generation stays
        for _ in range(2):
            assert isinstance(bump(store, session_id), Answered)
        monkeypatch.setattr(session_files, "remove", real_remove)

    _between(monkeypatch, "read_at", lambda p: p.name.endswith(".idx"), meanwhile)
    assert count(store, session_id, source_id) == 3


# -- a source not committed (F8/RT-11), the fold's leftovers (RT-14), its other targets (RT-7) -----------------------


def test_a_source_whose_line_is_not_appended_leaves_nothing_and_its_retry_with_the_same_ids_works(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F8/RT-11: the store's contract: a call that fails before its line leaves no file of its own, and a retry with
    the same request id and source id is applied once."""
    session_id, _ = created(store, n=1)
    real = session_files.append

    def no_space(path: Path, data: bytes) -> None:
        raise OSError(errno.ENOSPC, "full")

    sid, rid = uid(), uid()

    def step() -> sessions.Step:
        return Step("source_added", echo, source=NewSource(sid, {}, ({"draft_id": f"x{i}"} for i in range(3))))

    monkeypatch.setattr(session_files, "append", no_space)
    with pytest.raises(OSError, match="full"):
        store.stage(WINDOW, session_id, rid, step())
    monkeypatch.setattr(session_files, "append", real)
    assert not list((root(tmp_path) / session_id).glob(f"drafts-{sid}*"))
    out = store.stage(WINDOW, session_id, rid, step())
    assert isinstance(out, Answered)
    assert not out.repeated
    v = store.view(WINDOW, session_id)
    assert isinstance(v, View)
    assert [s.drafts for s in v.sources] == [1, 3]


def test_a_crashed_sources_files_are_removed_by_its_retry(store: SessionStore, tmp_path: Path) -> None:
    """RT-11: a crash between a source's files and its line leaves them; the retry with the same source id writes
    them anew."""
    session_id, _ = created(store, n=1)
    sid = uid()
    folder = root(tmp_path) / session_id
    (folder / f"drafts-{sid}.0.jsonl").write_bytes(b'{"draft_id":"stale"}\n')
    (folder / f"drafts-{sid}.0.idx").write_bytes(bytes(8))
    out = store.stage(
        WINDOW, session_id, uid(), Step("source_added", echo, source=NewSource(sid, {}, iter([{"draft_id": "y"}])))
    )
    assert isinstance(out, Answered)
    assert store.page(WINDOW, session_id, sid, 0, 5) == [{"draft_id": "y"}]


def test_a_generation_left_by_a_crash_after_a_folds_commit_is_removed_by_the_next_fold(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RT-14: the old generation's removal comes after the fold's commit; a crash there leaves it, and a later fold
    removes every drafts file its snapshot does not name."""
    session_id, source_id = created(store, n=1)
    real = session_files.remove
    monkeypatch.setattr(session_files, "remove", _keep)  # the crash: nothing removed
    for _ in range(2):
        assert isinstance(bump(store, session_id), Answered)
    monkeypatch.setattr(session_files, "remove", real)
    folder = root(tmp_path) / session_id
    assert len(list(folder.glob("drafts-*"))) == 4  # generations 0 and 1
    for _ in range(3):
        assert isinstance(bump(store, session_id), Answered)
    v = store.view(WINDOW, session_id)
    assert isinstance(v, View)
    gen = v.sources[0].segments[0].number
    assert sorted(p.name for p in folder.glob("drafts-*")) == [
        f"drafts-{source_id}.{gen}.idx",
        f"drafts-{source_id}.{gen}.jsonl",
    ]
    assert count(store, session_id, source_id) == 5


def test_every_fold_keeps_the_edits_of_draft_targets_no_source_holds(store: SessionStore, tmp_path: Path) -> None:
    """RT-7 (I6's hand lines): a draft target no source holds is not folded into any drafts file, so its edits stay
    in the edits, fold after fold."""
    session_id, source_id = created(store, n=1)
    hand = draft_target("hand-1")
    out = store.stage(WINDOW, session_id, uid(), Step("edited", echo, edits=((hand, {"set": {"payee": "Kept"}}),)))
    assert isinstance(out, Answered)
    folds: set[int] = set()
    for _ in range(6):
        assert isinstance(bump(store, session_id), Answered)
        v = store.view(WINDOW, session_id)
        assert isinstance(v, View)
        folds.add(v.folded_through)
    assert len(folds) >= 2  # two folds or more ran
    lines = [json.loads(t) for t in (root(tmp_path) / session_id / EDITS).read_bytes().splitlines()]
    assert [t for line in lines for t, _ in line.get("t", []) if t == hand] == [hand]
    assert count(store, session_id, source_id) == 6


# -- repeats: the ended session (F5, F13), the window's discard, the creating caller ---------------------------------


def test_the_call_that_ended_a_session_answers_its_repeat_and_no_other_call_does(
    store: SessionStore, tmp_path: Path
) -> None:
    session_id, _ = created(store, owner=AGENT, n=1)
    rid = uid()
    first = store.stage(AGENT, session_id, rid, Step("discarded", echo))
    assert isinstance(first, Answered)
    assert not (root(tmp_path) / session_id).exists()
    again = store.stage(AGENT, session_id, rid, Step("discarded", echo))
    assert isinstance(again, Answered)
    assert (again.answer, again.repeated) == (first.answer, True)
    assert store.stage(AGENT, session_id, uid(), Step("discarded", echo)) == Unknown()
    assert store.stage(AGENT_OTHER_THREAD, session_id, rid, Step("discarded", echo)) == Unknown()
    assert store.stage(WINDOW, session_id, rid, Step("discarded", echo)) == Unknown()
    assert store.views(WINDOW) == []


def test_only_the_last_ended_sessions_keep_their_ending_answer(
    store: SessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The kept answers are bounded (INV-10's spirit on disk): the oldest goes first."""
    monkeypatch.setattr(sessions, "ENDED_KEPT", 2)
    ended: list[tuple[str, str]] = []
    for _ in range(3):
        session_id, _ = created(store, owner=OTHER, n=1)
        rid = uid()
        assert isinstance(store.stage(OTHER, session_id, rid, Step("discarded", echo)), Answered)
        ended.append((session_id, rid))
    answers = [store.stage(OTHER, s, r, Step("discarded", echo)) for s, r in ended]
    assert [isinstance(a, Answered) for a in answers] == [False, True, True]


def test_an_ended_session_whose_removal_failed_is_removed_by_a_later_create(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RT-10: the discarded statement's drafts do not stay on disk unseen for good."""
    session_id, _ = created(store, n=1)
    rid = uid()
    real = session_files.retire_folder

    def fails(parent: Path, name: str) -> None:
        raise OSError(errno.EACCES, "held open")

    monkeypatch.setattr(session_files, "retire_folder", fails)
    assert isinstance(store.stage(WINDOW, session_id, rid, Step("discarded", echo)), Answered)
    monkeypatch.setattr(session_files, "retire_folder", real)
    assert (root(tmp_path) / session_id).exists()
    created(store, owner=OTHER, n=1)
    assert not (root(tmp_path) / session_id).exists()
    again = store.stage(WINDOW, session_id, rid, Step("discarded", echo))
    assert isinstance(again, Answered)
    assert again.repeated


def test_the_windows_discard_whose_removal_failed_is_finished_by_a_create_and_answers_only_the_window(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The ending answer names who ended the session (the window), not its owner (the AI)."""
    session_id, _ = created(store, owner=AGENT, n=1)
    rid = uid()
    real = session_files.retire_folder

    def fails(parent: Path, name: str) -> None:
        raise OSError(errno.EACCES, "held open")

    real_write = session_files.write_new

    def no_ending_record(folder: Path, name: str, chunks: Any, stop: Callable[[], bool] = lambda: False) -> None:
        if folder.name == ".ended":
            raise OSError(errno.ENOSPC, "full")
        real_write(folder, name, chunks, stop)

    monkeypatch.setattr(session_files, "retire_folder", fails)
    monkeypatch.setattr(session_files, "write_new", no_ending_record)  # the sweep writes the ending record
    assert isinstance(store.discard(WINDOW, session_id, rid, Step("discarded", echo)), Answered)
    assert bump(store, session_id, owner=AGENT) == Unknown()  # ended, though its folder is still here
    while_here = store.discard(WINDOW, session_id, rid, Step("discarded", echo))
    assert isinstance(while_here, Answered)  # read from the line, which names the window
    assert while_here.repeated
    assert store.discard(AGENT, session_id, rid, Step("discarded", echo)) == Unknown()
    monkeypatch.setattr(session_files, "write_new", real_write)
    monkeypatch.setattr(session_files, "retire_folder", real)
    created(store, owner=OTHER, n=1)
    assert not (root(tmp_path) / session_id).exists()
    again = store.discard(WINDOW, session_id, rid, Step("discarded", echo))
    assert isinstance(again, Answered)
    assert again.repeated
    assert store.discard(AGENT, session_id, rid, Step("discarded", echo)) == Unknown()


def test_a_create_repeat_is_matched_to_the_exact_caller_never_another_thread_of_its_client(
    store: SessionStore,
) -> None:
    """F10(c): one client's other conversation reusing a request id gets its own session, never the first's answer."""
    rid = uid()
    first = store.create(AGENT, uid(), rid, Step("source_added", echo, source=NewSource(uid(), {}, iter([]))))
    other = store.create(
        AGENT_OTHER_THREAD, uid(), rid, Step("source_added", echo, source=NewSource(uid(), {}, iter([])))
    )
    assert isinstance(first, Answered)
    assert isinstance(other, Answered)
    assert not other.repeated
    assert len(store.views(AGENT)) == 1
    assert len(store.views(WINDOW)) == 2


# -- the mutants that survived the hand-off (F7, F10) ----------------------------------------------------------------


def test_an_expected_revision_newer_than_the_sessions_is_stale_too(store: SessionStore) -> None:
    """F10(a): the check is "the revision the caller read", not "at least"."""
    session_id, _ = created(store, n=1)
    assert store.stage(WINDOW, session_id, uid(), Step("edited", echo), expected_revision=5) == Stale(1)


def test_the_unfolded_bytes_of_a_line_past_the_snapshot_count_toward_the_fold(
    store: SessionStore, tmp_path: Path
) -> None:
    """F10(b): a crash after a line and before its snapshot; the next call counts the line's bytes again, so the
    fold comes when it would have."""
    session_id, _ = created(store, n=1)
    folder = root(tmp_path) / session_id
    before = (folder / SESSION).read_bytes()
    assert isinstance(bump(store, session_id), Answered)  # its line and the create's: no fold yet
    (folder / SESSION).write_bytes(before)  # its snapshot never replaced
    assert isinstance(bump(store, session_id), Answered)  # past the drafts' size: the fold
    assert snapshot_of(tmp_path, session_id)["folded_through"] == 3


def test_a_refused_call_still_repairs_the_snapshot_a_crash_left_behind(store: SessionStore, tmp_path: Path) -> None:
    """F10(d): a write's load repairs what a crash left, even when the call is then refused."""
    session_id, _ = created(store, n=1)
    folder = root(tmp_path) / session_id
    before = (folder / SESSION).read_bytes()
    assert isinstance(bump(store, session_id), Answered)
    (folder / SESSION).write_bytes(before)
    assert store.stage(WINDOW, session_id, uid(), Step("edited", echo), expected_revision=1) == Stale(2)
    assert snapshot_of(tmp_path, session_id)["revision"] == 2


# -- fix round 3 (verifier r2 V2-1, V2-2; red team r2 RT2-1, RT2-2, RT2-3) --------------------------------------------


@pytest.mark.parametrize("owner", [WINDOW, AGENT], ids=["window", "agent"])
def test_a_read_that_meets_the_folds_rewrite_of_the_edits_reads_one_file_and_never_says_damaged(
    tmp_path: Path, clock: Clock, monkeypatch: pytest.MonkeyPatch, owner: Any
) -> None:
    """V2-1/RT2-1: the fold rewrites `edits.jsonl` after its commit (its snapshot), so a read's settle stamp does not
    change; a read of the edits' tail that straddles the rewrite must read one file (the old one or the new), never
    the new file at the old one's offsets. The list must not call the session damaged; its owner's get must not say
    unknown."""
    store = SessionStore(tmp_path / "local" / "k", FAMILY, clock.now)
    session_id, source_id = uid(), uid()
    drafts = ({"draft_id": f"d{i}", "payee": f"Payee {i}", "amount": "1.00"} for i in range(1800))  # ~100 KB
    out = store.create(owner, session_id, uid(), Step("source_added", echo, source=NewSource(source_id, {}, drafts)))
    assert isinstance(out, Answered)
    real_replace = session_files.replace
    held: list[tuple[Path, str, list[bytes]]] = []

    def hold_the_edits_rewrite(folder: Path, name: str, data: Iterable[bytes]) -> None:
        if name == EDITS:
            held.append((folder, name, list(data)))  # the writer is between the fold's commit and its edits rewrite
            return
        real_replace(folder, name, data)

    monkeypatch.setattr(session_files, "replace", hold_the_edits_rewrite)
    for i in range(400):
        step = Step("edited", echo, edits=((draft_target(f"d{i}"), {"set": {"payee": "P" * 300}}),))
        assert isinstance(store.stage(owner, session_id, uid(), step), Answered)
        if held:
            break
    assert held, "no fold"
    monkeypatch.setattr(session_files, "replace", real_replace)
    assert (root(tmp_path) / session_id / EDITS).stat().st_size > sessions.TAIL_BLOCK
    blocks = {"n": 0}

    def rewrite_between_two_blocks() -> None:
        blocks["n"] += 1
        if blocks["n"] == 2:  # the fold's rewrite lands while the tail is being read
            with contextlib.suppress(PermissionError):  # Windows: the open file refuses it, as the real fold allows
                real_replace(*held[0])

    real_read_at = session_files.read_at

    def read_at(path: Path, offset: int, most: int) -> bytes:  # the tail's block reads by path (before round 3)
        if path.name == EDITS:
            rewrite_between_two_blocks()
        return real_read_at(path, offset, most)

    monkeypatch.setattr(session_files, "read_at", read_at)
    real_block = getattr(session_files, "read_block", None)
    if real_block is not None:  # the tail's block reads through one descriptor (round 3)

        def read_block(f: Any, offset: int, most: int) -> bytes:
            rewrite_between_two_blocks()
            return real_block(f, offset, most)

        monkeypatch.setattr(session_files, "read_block", read_block)
    listed = store.views(WINDOW)
    mine = store.view(owner, session_id)
    monkeypatch.undo()
    assert blocks["n"] >= 2
    assert [type(x).__name__ for x in listed] == ["View"]
    assert isinstance(mine, View)


def test_an_ending_record_that_cannot_be_written_keeps_the_folder_so_the_repeat_answers(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """V2-2: the folder goes only once the ending answer is kept elsewhere; a retried discard answers its first answer
    from the folder, never `Unknown`."""
    session_id, _ = created(store, n=2)
    real = session_files.write_new

    def no_space(folder: Path, name: str, chunks: Any, stop: Callable[[], bool] = lambda: False) -> None:
        if folder.name == ".ended":
            raise OSError(errno.ENOSPC, "full")
        real(folder, name, chunks, stop)

    monkeypatch.setattr(session_files, "write_new", no_space)
    rid = uid()
    first = store.discard(WINDOW, session_id, rid, Step("discarded", echo))
    assert isinstance(first, Answered)
    assert (root(tmp_path) / session_id).exists()
    again = store.discard(WINDOW, session_id, rid, Step("discarded", echo))
    assert isinstance(again, Answered)
    assert (again.answer, again.repeated) == (first.answer, True)


def test_the_newest_ending_record_is_kept_whatever_the_files_times_say(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RT2-2: the oldest goes by the order the records were written, not by their files' times (a clock set back, or
    a file system's coarse times, would make the newest look oldest)."""
    monkeypatch.setattr(sessions, "ENDED_KEPT", 2)
    ended: list[tuple[str, str]] = []
    for _ in range(2):
        session_id, _ = created(store, owner=OTHER, n=1)
        rid = uid()
        assert isinstance(store.stage(OTHER, session_id, rid, Step("discarded", echo)), Answered)
        ended.append((session_id, rid))
    future = 4_000_000_000  # the records written while the clock ran ahead
    for record in (root(tmp_path) / ".ended").iterdir():
        os.utime(record, (future, future))
    session_id, _ = created(store, owner=OTHER, n=1)
    rid = uid()
    assert isinstance(store.stage(OTHER, session_id, rid, Step("discarded", echo)), Answered)
    ended.append((session_id, rid))
    answers = [store.stage(OTHER, s, r, Step("discarded", echo)) for s, r in ended]
    assert [isinstance(a, Answered) for a in answers] == [False, True, True]


def test_a_request_id_used_again_for_another_body_is_refused_and_changes_nothing(
    store: SessionStore, tmp_path: Path
) -> None:
    """RT2-3 (owner, 2026-12-13: "I agree with your recommended fix for RT2-3"): the first answer is the answer of the
    same request only; a request id sent again with another body is `Reused`, never told "applied"."""
    session_id, source_id = created(store, n=1)
    rid = uid()
    first = store.stage(WINDOW, session_id, rid, Step("edited", echo, edits=((draft_target("d0"), "x"),), body="b1"))
    assert isinstance(first, Answered)
    before = (root(tmp_path) / session_id / EDITS).read_bytes()
    other = Step("edited", echo, edits=((draft_target("d0"), "y"),), body="b2")
    assert store.stage(WINDOW, session_id, rid, other) == Reused()
    same = store.stage(WINDOW, session_id, rid, Step("edited", echo, edits=((draft_target("d0"), "x"),), body="b1"))
    assert isinstance(same, Answered)
    assert same.repeated
    assert (root(tmp_path) / session_id / EDITS).read_bytes() == before
    assert count(store, session_id, source_id) == 1


def test_a_reused_request_id_is_told_apart_from_the_last_lines_answer_too(
    store: SessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RT2-3: a repeat answered from the last line (its answer file not written) checks the body as well."""
    session_id, _ = created(store, n=1)
    real = session_files.write_new

    def no_space(folder: Path, name: str, chunks: Any, stop: Callable[[], bool] = lambda: False) -> None:
        if folder.name == "answers":
            raise OSError(errno.ENOSPC, "full")
        real(folder, name, chunks, stop)

    monkeypatch.setattr(session_files, "write_new", no_space)
    rid = uid()
    assert isinstance(store.stage(WINDOW, session_id, rid, Step("edited", echo, body="b1")), Answered)
    assert store.stage(WINDOW, session_id, rid, Step("edited", echo, body="b2")) == Reused()
    same = store.stage(WINDOW, session_id, rid, Step("edited", echo, body="b1"))  # from the line: its digest kept
    assert isinstance(same, Answered)
    assert same.repeated


def test_a_create_whose_request_id_was_used_for_another_body_is_refused(store: SessionStore) -> None:
    rid = uid()
    step = Step("source_added", echo, source=NewSource(uid(), {}, iter([])), body="b1")
    assert isinstance(store.create(AGENT, uid(), rid, step), Answered)
    other = Step("source_added", echo, source=NewSource(uid(), {}, iter([])), body="b2")
    assert store.create(AGENT, uid(), rid, other) == Reused()
    assert len(store.views(AGENT)) == 1


def test_the_ending_calls_repeat_with_another_body_is_refused(store: SessionStore) -> None:
    session_id, _ = created(store, owner=AGENT, n=1)
    rid = uid()
    assert isinstance(store.discard(WINDOW, session_id, rid, Step("discarded", echo, body="b1")), Answered)
    assert store.discard(WINDOW, session_id, rid, Step("discarded", echo, body="b2")) == Reused()


# -- verifier r3 (V3-1, V3-4) ------------------------------------------------------------------------------------------


def test_an_ended_session_whose_folder_stays_refuses_a_reused_request_id(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """V3-1 (kills R17): the ending call's repeat read from the folder (its removal failed: on Windows a reader holding
    the edits open is enough) checks the request's digest too."""
    session_id, _ = created(store, owner=AGENT, n=1)

    def cannot_retire(*_: Any) -> None:
        raise PermissionError(13, "in use")

    monkeypatch.setattr(session_files, "retire_folder", cannot_retire)
    rid = uid()
    assert isinstance(store.discard(AGENT, session_id, rid, Step("discarded", echo, body="b1")), Answered)
    assert (root(tmp_path) / session_id).exists()
    (root(tmp_path) / ".ended" / f"{session_id}.json").unlink()  # only the folder answers
    assert store.discard(AGENT, session_id, rid, Step("discarded", echo, body="b2")) == Reused()
    same = store.discard(AGENT, session_id, rid, Step("discarded", echo, body="b1"))
    assert isinstance(same, Answered)
    assert same.repeated


@pytest.mark.parametrize(
    "content",
    [b"{}", b'{"a":{},"h":5}'],
    ids=["no-answer", "digest-not-text"],
)
def test_a_last_answer_file_of_another_shape_is_damage_to_reads_and_writes_alike(
    store: SessionStore, tmp_path: Path, content: bytes
) -> None:
    """V3-4 (kills R16, R15): the last answer file holds an answer and its request's digest as text; anything else is
    damage, to the list and to a stage alike, never a healthy session or a `Reused`."""
    session_id, _ = created(store, n=1)
    rid = uid()
    assert isinstance(store.stage(WINDOW, session_id, rid, Step("edited", echo, body="b1")), Answered)
    (root(tmp_path) / session_id / "answers" / f"{rid}.json").write_bytes(content)
    assert store.views(WINDOW) == [Damaged(session_id)]
    with pytest.raises(Unreadable):
        store.stage(WINDOW, session_id, rid, Step("edited", echo, body="b2"))


# -- a folder at a file's name on Windows (S0316; the CI run on 2ab90947) ----------------------------------------------

SITES: dict[str, Callable[[Path], object]] = {
    "read": lambda p: session_files.read(p),
    "read_at": lambda p: session_files.read_at(p, 0, 1),
    "opened": lambda p: _opened(p),
    "lines": lambda p: list(session_files.lines(p)),
    "append": lambda p: session_files.append(p, b"{}\n"),
    "cut": lambda p: session_files.cut(p, 0),
}


def _opened(p: Path) -> None:
    with session_files.opened(p) as f:
        assert f is None or f.read(1) is not None


def _denying(monkeypatch: pytest.MonkeyPatch, denied: Callable[[str], bool]) -> None:
    """Every open of a session file by its full path for which `denied(path)` holds answers `EACCES`, as Windows does
    for a folder (and for a file its ACL denies). Opens relative to a folder (`dir_fd`: `shutil.rmtree`) are left
    alone. On Windows the whole-file read goes through `windows_files.read_shared`, denied the same way."""
    real_open = os.open

    def deny(path: str | os.PathLike[str], flags: int, *args: Any, **kwargs: Any) -> int:
        if "dir_fd" not in kwargs and os.path.isabs(path) and denied(os.fspath(path)):
            raise PermissionError(errno.EACCES, "Permission denied", os.fspath(path))
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", deny)
    if sys.platform == "win32":  # pragma: no cover (Windows runner)
        from app.platform.adapters import windows_files

        real_read = windows_files.read_shared

        def read_shared(path: Path, limit: int) -> bytes:
            if denied(os.fspath(path)):
                raise PermissionError(errno.EACCES, "Permission denied", os.fspath(path))
            return real_read(path, limit)

        monkeypatch.setattr(windows_files, "read_shared", read_shared)


def _a_folder(path: str) -> bool:
    """A folder at a session file's name (the session's own folder and its parent are opened to be synced)."""
    return Path(path).name in (SESSION, EDITS) and os.path.isdir(path) and not os.path.islink(path)


@pytest.mark.parametrize("shape", ["windows", "this-os"])
@pytest.mark.parametrize("site", sorted(SITES))
def test_a_folder_at_a_session_files_name_is_not_regular_at_every_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, site: str, shape: str
) -> None:
    """S0316: a folder where a session file belongs is `NotRegular` at every open of `session_files`, whether the OS
    answers the open with `EACCES` (Windows), `EISDIR` (a write open on POSIX) or opens it (a read open on POSIX)."""
    folder = tmp_path / "edits.jsonl"
    folder.mkdir()
    if shape == "windows":
        _denying(monkeypatch, _a_folder)
    with pytest.raises(session_files.NotRegular):
        SITES[site](folder)


@pytest.mark.parametrize("site", sorted(SITES))
def test_a_permission_error_on_a_regular_file_stays_a_permission_error_at_every_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, site: str
) -> None:
    """S0316 must-not-pass, @regression-guard: `EACCES` on a regular file (an ACL, a scanner holding it) is a real
    error, never told as a file of another kind (which would offer the user's session for removal as damaged)."""
    path = tmp_path / "edits.jsonl"
    path.write_bytes(b'{"r":1}\n')
    _denying(monkeypatch, lambda p: p == os.fspath(path))
    with pytest.raises(PermissionError) as raised:
        SITES[site](path)
    assert not isinstance(raised.value, session_files.NotRegular)
    assert path.read_bytes() == b'{"r":1}\n'


@pytest.mark.parametrize("name", [SESSION, EDITS])
def test_a_folder_at_the_snapshot_or_the_edits_on_windows_is_damage_the_window_may_remove(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """S0316 (CI on 2ab90947, F4/RT-13 on Windows): with the open answering `EACCES` for a folder, as Windows does,
    the session is `Unreadable` to the window, unknown to an agent, listed damaged, and the window removes it."""
    session_id, _ = created(store, owner=AGENT, n=1)
    path = root(tmp_path) / session_id / name
    path.unlink()
    path.mkdir()
    _denying(monkeypatch, _a_folder)
    with pytest.raises(Unreadable):
        store.view(WINDOW, session_id)
    assert store.view(AGENT, session_id) == Unknown()
    with pytest.raises(Unreadable):
        bump(store, session_id)
    assert store.views(WINDOW) == [Damaged(session_id)]
    assert store.remove_damaged(WINDOW, session_id) is True
    assert not (root(tmp_path) / session_id).exists()


@pytest.mark.parametrize("name", [SESSION, EDITS])
def test_a_denied_snapshot_or_edits_file_is_an_error_never_damage_offered_for_removal(
    store: SessionStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """S0316 must-not-pass, @regression-guard: a regular session file the OS denies is not damage: the read fails as
    an error and the window's discard of damage removes nothing."""
    session_id, _ = created(store, n=1)
    path = root(tmp_path) / session_id / name
    before = path.read_bytes()
    _denying(monkeypatch, lambda p: p == os.fspath(path))
    with pytest.raises(PermissionError):
        store.view(WINDOW, session_id)
    with pytest.raises(PermissionError):
        store.remove_damaged(WINDOW, session_id)
    monkeypatch.undo()
    assert path.read_bytes() == before
    assert isinstance(store.view(WINDOW, session_id), View)


@pytest.mark.parametrize("site", ["append", "cut"])  # no `kind` look before the open
def test_a_denied_open_whose_lstat_fails_too_stays_the_opens_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, site: str
) -> None:
    """S0316 must-not-pass, @regression-guard (mutant `lstat-fails-not-regular`): when the name cannot be looked at
    either, nothing says it is not a regular file, so the open's own error stands."""
    path = tmp_path / "edits.jsonl"
    path.write_bytes(b'{"r":1}\n')
    _denying(monkeypatch, lambda p: p == os.fspath(path))
    real_lstat = os.lstat

    def lstat(p: str | os.PathLike[str], *args: Any, **kwargs: Any) -> os.stat_result:
        if os.fspath(p) == os.fspath(path):
            raise PermissionError(errno.EACCES, "Permission denied", os.fspath(p))
        return real_lstat(p, *args, **kwargs)

    monkeypatch.setattr(session_files.os, "lstat", lstat)
    with pytest.raises(PermissionError) as raised:
        SITES[site](path)
    assert not isinstance(raised.value, session_files.NotRegular)


WRITE_SITES: dict[str, Callable[[Path], object]] = {site: SITES[site] for site in ("append", "cut")}


def _failing(monkeypatch: pytest.MonkeyPatch, path: Path, code: int) -> None:
    """Every open of `path` by its full path answers `code` (only the write sites: they open with no `kind` look)."""
    real_open = os.open

    def fail(p: str | os.PathLike[str], flags: int, *args: Any, **kwargs: Any) -> int:
        if "dir_fd" not in kwargs and os.fspath(p) == os.fspath(path):
            raise OSError(code, os.strerror(code), os.fspath(p))
        return real_open(p, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", fail)


@pytest.mark.parametrize("site", sorted(WRITE_SITES))
def test_a_link_at_the_name_answered_eacces_as_windows_does_is_not_regular(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, site: str
) -> None:
    """S0316 verifier V1 (kills `m_isdir`): Windows' `os.open` follows a link, and a link to a folder answers `EACCES`;
    `lstat` shows the link, which is not a regular file either."""
    (tmp_path / "target").mkdir()
    link = tmp_path / EDITS
    link.symlink_to(tmp_path / "target")
    _failing(monkeypatch, link, errno.EACCES)
    with pytest.raises(session_files.NotRegular):
        WRITE_SITES[site](link)


@pytest.mark.parametrize("site", sorted(WRITE_SITES))
def test_a_folder_answered_with_another_errno_is_not_regular(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, site: str
) -> None:
    """S0316 verifier V1 (kills `m_eacces_only`): any failed open on a name `lstat` shows is not a regular file is
    `NotRegular`, whatever its errno (the module's rule)."""
    folder = tmp_path / EDITS
    folder.mkdir()
    _failing(monkeypatch, folder, errno.EBUSY)
    with pytest.raises(session_files.NotRegular):
        WRITE_SITES[site](folder)
