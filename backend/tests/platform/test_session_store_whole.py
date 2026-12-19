"""The session store's parts for a family with no sources (`app.platform.sessions`: `edits`, `answer_of` and a family's
`idle`; A-transactions B.2.2 "Staged and kept drafts", TS8; S1012), over the Transactions draft family.

Spec: the owner reads its session's whole edit log in revision order, the lines past the snapshot included and a torn
last line never; another caller (another app, the same app's other conversation, the window) is told nothing, as for
an ended or a missing session; a damaged session is `Unreadable` to the window and unknown to an AI caller; a read
during a write is never a mix. `answer_of` answers the first answer of a request id the owner's session applied, from
its answer file or from its last line when a crash lost the file. A family with an `idle` time lets a create of an
AI caller release that caller's count's sessions untouched for that long (never the window's, never another count's,
never by a clock set back); a family without one never deletes by age (Import's D9).
"""

from __future__ import annotations

import os
import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from app.importing.session_family import FAMILY as IMPORT
from app.platform.adapters import session_files as files
from app.platform.plans import PlanCaller
from app.platform.sessions import (
    ANSWERS,
    EDITS,
    SESSION,
    Answered,
    Full,
    NewSource,
    SessionStore,
    Step,
    Unknown,
    Unreadable,
    View,
)
from app.transactions.drafts import FAMILY, TARGET

pytestmark = [pytest.mark.inv("INV-22"), pytest.mark.inv("INV-10")]

WINDOW = PlanCaller("window")
KEY_A = "AbCdEfGh-_1"
KEY_B = "ZyXwVuTs012"
AGENT = PlanCaller("agent", "Claude Desktop", "conv-1", KEY_A)
AGENT_OTHER_THREAD = PlanCaller("agent", "Claude Desktop", "conv-2", KEY_A)
RENAMED = PlanCaller("agent", "Ledger helper", "conv-1", KEY_A)
OTHER = PlanCaller("agent", "Claude Desktop", "conv-1", KEY_B)
T0 = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)


def uid() -> str:
    return str(uuid.uuid4())


class Clock:
    def __init__(self) -> None:
        self.at = T0

    def now(self) -> datetime:
        return self.at


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store(tmp_path: Path, clock: Clock) -> SessionStore:
    return SessionStore(tmp_path / "local" / "k", FAMILY, clock.now)


def answer(v: View) -> dict[str, Any]:
    return {"revision": v.revision}


def staged(n: int) -> Step:
    return Step("staged", answer, edits=((TARGET, {"n": n}),), body=f"b{n}")


def make(store: SessionStore, owner: PlanCaller, n: int = 1) -> str:
    sid = uid()
    assert isinstance(store.create(owner, sid, uid(), staged(n)), Answered)
    return sid


def test_the_owner_reads_every_edit_in_order(store: SessionStore) -> None:
    sid = make(store, AGENT)
    for n in (2, 3):
        assert isinstance(store.stage(AGENT, sid, uid(), staged(n)), Answered)
    got = store.edits(AGENT, sid)
    assert not isinstance(got, Unknown)
    view, edits = got
    assert view.revision == 3
    assert edits == [(1, TARGET, {"n": 1}), (2, TARGET, {"n": 2}), (3, TARGET, {"n": 3})]
    assert store.edits(RENAMED, sid) == got  # S1006: the key, never the name


@pytest.mark.parametrize("viewer", [AGENT_OTHER_THREAD, OTHER, WINDOW])
def test_another_caller_is_told_nothing(store: SessionStore, viewer: PlanCaller) -> None:
    """Must not pass: the window reading an AI's draft log (a draft is read by its owner only), another conversation of
    the same app, another app under the same name."""
    sid = make(store, AGENT)
    assert isinstance(store.edits(viewer, sid), Unknown)
    assert isinstance(store.edits(AGENT, uid()), Unknown)
    assert isinstance(store.edits(AGENT, "not-an-id"), Unknown)


def test_the_window_reads_its_own(store: SessionStore) -> None:
    sid = make(store, WINDOW)
    assert not isinstance(store.edits(WINDOW, sid), Unknown)
    assert isinstance(store.edits(AGENT, sid), Unknown)


def test_lines_past_the_snapshot_are_read_and_a_torn_last_line_never(store: SessionStore, tmp_path: Path) -> None:
    sid = make(store, AGENT)
    folder = tmp_path / "local" / "k" / FAMILY.folder / sid
    snapshot = (folder / SESSION).read_bytes()
    assert isinstance(store.stage(AGENT, sid, uid(), staged(2)), Answered)
    (folder / SESSION).write_bytes(snapshot)  # a crash after the line, before the snapshot
    with (folder / EDITS).open("ab") as f:
        f.write(b'{"r":3,"q":"')  # a torn line: never applied
    got = store.edits(AGENT, sid)
    assert not isinstance(got, Unknown)
    assert (got[0].revision, [e[0] for e in got[1]]) == (2, [1, 2])


def test_an_ended_session_is_unknown(store: SessionStore) -> None:
    sid = make(store, AGENT)
    assert isinstance(store.stage(AGENT, sid, uid(), Step("discarded", answer, body="d")), Answered)
    assert isinstance(store.edits(AGENT, sid), Unknown)


def test_a_damaged_session_is_unreadable_to_the_window_and_unknown_to_an_agent(
    store: SessionStore, tmp_path: Path
) -> None:
    mine, theirs = make(store, WINDOW), make(store, AGENT)
    root = tmp_path / "local" / "k" / FAMILY.folder
    for sid in (mine, theirs):
        with (root / sid / EDITS).open("r+b") as f:
            f.write(b"X")  # the first line no longer reads
    with pytest.raises(Unreadable):
        store.edits(WINDOW, mine)
    assert isinstance(store.edits(AGENT, theirs), Unknown)


def test_a_read_during_a_write_is_read_again_not_mixed(store: SessionStore, monkeypatch: pytest.MonkeyPatch) -> None:
    """The settled read (S0307 RT-5): a write landing between the read's snapshot and its lines makes it read again."""
    from app.platform import sessions

    sid = make(store, AGENT)
    calls: list[int] = []
    original = sessions._streamed  # pyright: ignore[reportPrivateUsage]

    def streamed_with_a_write(path: Path, revision: int | None) -> Any:
        calls.append(1)
        if len(calls) == 1:
            assert isinstance(store.stage(AGENT, sid, uid(), staged(2)), Answered)
        return original(path, revision)

    monkeypatch.setattr(sessions, "_streamed", streamed_with_a_write)
    got = store.edits(AGENT, sid)
    assert not isinstance(got, Unknown)
    assert (got[0].revision, [e[0] for e in got[1]], len(calls)) == (2, [1, 2], 2)


def test_a_line_missing_from_the_log_is_damage_not_a_shorter_draft(store: SessionStore, tmp_path: Path) -> None:
    """Nothing is folded away in a family with no sources: a lost line would be a lost call (INV-22). Must not pass: a
    log missing its middle line read as the two calls left."""
    mine = make(store, WINDOW)
    for n in (2, 3):
        assert isinstance(store.stage(WINDOW, mine, uid(), staged(n)), Answered)
    path = tmp_path / "local" / "k" / FAMILY.folder / mine / EDITS
    first, _second, third = path.read_bytes().splitlines(keepends=True)
    path.write_bytes(first + third)
    with pytest.raises(Unreadable):
        store.edits(WINDOW, mine)


def test_answer_of_answers_the_first_answer_from_its_file_or_the_last_line(store: SessionStore, tmp_path: Path) -> None:
    sid, rid = uid(), uid()
    assert isinstance(store.create(AGENT, sid, rid, staged(1)), Answered)
    rid2 = uid()
    assert isinstance(store.stage(AGENT, sid, rid2, staged(2)), Answered)
    assert store.answer_of(AGENT, sid, rid) == {"revision": 1}
    (tmp_path / "local" / "k" / FAMILY.folder / sid / ANSWERS / f"{rid2}.json").unlink()  # a crash lost the file
    assert store.answer_of(AGENT, sid, rid2) == {"revision": 2}
    assert store.answer_of(AGENT, sid, uid()) is None
    assert store.answer_of(AGENT_OTHER_THREAD, sid, rid) is None
    assert store.answer_of(AGENT, uid(), rid) is None


# -- the idle release ----------------------------------------------------------------------------------------------


def _gone(tmp_path: Path, sid: str) -> bool:
    return not (tmp_path / "local" / "k" / FAMILY.folder / sid).exists()


def test_an_ai_apps_idle_session_is_released_by_its_next_create(
    store: SessionStore, clock: Clock, tmp_path: Path
) -> None:
    """B.2.2 "Release": an agent's draft goes after the plan store's TTL when no propose comes, so a conversation that
    left one never blocks the app's other conversations. Must not pass: released before its idle time."""
    old = make(store, AGENT)
    idle = FAMILY.idle
    assert idle is not None
    clock.at = T0 + idle - timedelta(seconds=1)
    assert isinstance(store.create(AGENT_OTHER_THREAD, uid(), uid(), staged(1)), Full)
    assert not _gone(tmp_path, old)
    clock.at = T0 + idle
    new = uid()
    assert isinstance(store.create(AGENT_OTHER_THREAD, new, uid(), staged(1)), Answered)
    assert _gone(tmp_path, old)
    assert isinstance(store.stage(AGENT, old, uid(), staged(2)), Unknown)  # the released owner is told unknown


def test_a_stage_keeps_a_session_from_being_idle(store: SessionStore, clock: Clock) -> None:
    sid = make(store, AGENT)
    clock.at = T0 + timedelta(minutes=10)
    assert isinstance(store.stage(AGENT, sid, uid(), staged(2)), Answered)
    clock.at = T0 + timedelta(minutes=20)  # 20 minutes after the create, 10 after the last stage
    assert isinstance(store.create(AGENT_OTHER_THREAD, uid(), uid(), staged(1)), Full)


def test_the_windows_draft_is_never_released_by_age(store: SessionStore, clock: Clock, tmp_path: Path) -> None:
    """J-D2: the window's kept draft ends only when it is saved or discarded."""
    sid = make(store, WINDOW)
    clock.at = T0 + timedelta(days=400)
    assert isinstance(store.create(WINDOW, uid(), uid(), staged(1)), Full)
    assert not _gone(tmp_path, sid)


def test_any_create_releases_every_ai_callers_idle_session_and_never_the_windows(
    store: SessionStore, clock: Clock, tmp_path: Path
) -> None:
    """S1012 RT-5/F6: a draft of a key the user deleted (no create of that key comes again) goes at any create, the
    window's included; the window's own draft never goes by age. Must not pass: only the creating count's released."""
    theirs, windows = make(store, OTHER), make(store, WINDOW)
    clock.at = T0 + timedelta(days=1)
    assert isinstance(store.create(AGENT, uid(), uid(), staged(1)), Answered)
    assert _gone(tmp_path, theirs)
    assert not _gone(tmp_path, windows)
    other = make(store, OTHER)
    clock.at = T0 + timedelta(days=2)
    assert isinstance(store.create(WINDOW, uid(), uid(), staged(1)), Full)  # the window's create releases it too
    assert _gone(tmp_path, other)
    assert not _gone(tmp_path, windows)


def test_a_session_that_moved_since_the_scan_is_put_back_and_counts(
    store: SessionStore, clock: Clock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S1012 RT-2/F1: a late call of the idle session lands between the create's scan and its release. Must not pass:
    the call answered "staged" and then its draft removed."""
    old = make(store, AGENT)
    idle = FAMILY.idle
    assert idle is not None
    clock.at = T0 + idle
    real = files.hide_folder
    late: list[object] = []

    def hide_after_a_late_call(parent: Path, name: str) -> Path:
        if name == old and not late:
            late.append(store.stage(AGENT, old, uid(), staged(2)))  # the late call, in its own turn
        return real(parent, name)

    monkeypatch.setattr(files, "hide_folder", hide_after_a_late_call)
    assert isinstance(store.create(AGENT_OTHER_THREAD, uid(), uid(), staged(1)), Full)  # it still counts
    assert isinstance(late[0], Answered)
    assert not _gone(tmp_path, old)
    got = store.edits(AGENT, old)
    assert not isinstance(got, Unknown)
    assert got[0].revision == 2


def test_a_session_whose_line_is_being_written_is_put_back(
    store: SessionStore, clock: Clock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = make(store, AGENT)
    idle = FAMILY.idle
    assert idle is not None
    clock.at = T0 + idle
    real = files.hide_folder

    def hide_while_an_append_is_under_way(parent: Path, name: str) -> Path:
        gone = real(parent, name)
        with (gone / EDITS).open("ab") as f:
            f.write(b'{"r":2,')  # an append under way: a torn line, not yet whole
        stamp = clock.at.timestamp()
        os.utime(gone / EDITS, (stamp, stamp))  # written just now, by the store's clock
        return gone

    monkeypatch.setattr(files, "hide_folder", hide_while_an_append_is_under_way)
    assert isinstance(store.create(AGENT_OTHER_THREAD, uid(), uid(), staged(1)), Full)
    assert not _gone(tmp_path, old)


def test_a_clock_set_back_releases_nothing(store: SessionStore, clock: Clock, tmp_path: Path) -> None:
    sid = make(store, AGENT)
    clock.at = T0 - timedelta(days=1)
    assert isinstance(store.create(AGENT_OTHER_THREAD, uid(), uid(), staged(1)), Full)
    assert not _gone(tmp_path, sid)


def test_a_repeated_create_is_answered_before_any_release(store: SessionStore, clock: Clock, tmp_path: Path) -> None:
    sid, rid = uid(), uid()
    assert isinstance(store.create(AGENT, sid, rid, staged(1)), Answered)
    clock.at = T0 + timedelta(days=1)
    again = store.create(AGENT, uid(), rid, staged(1))
    assert isinstance(again, Answered)
    assert again.repeated
    assert not _gone(tmp_path, sid)


def test_a_family_without_an_idle_time_never_deletes_by_age(tmp_path: Path, clock: Clock) -> None:
    """Import's D9: a session ends only by its statechart."""
    imports = SessionStore(tmp_path / "local" / "k", IMPORT, clock.now)
    assert IMPORT.idle is None
    made: list[str] = []
    for _ in range(4):
        sid = uid()
        step = Step("source_added", answer, source=NewSource(uid(), {}, iter(())), body="s")
        assert isinstance(imports.create(AGENT, sid, uid(), step), Answered)
        made.append(sid)
    clock.at = T0 + timedelta(days=400)
    step = Step("source_added", answer, source=NewSource(uid(), {}, iter(())), body="s")
    assert isinstance(imports.create(AGENT_OTHER_THREAD, uid(), uid(), step), Full)
    assert all((tmp_path / "local" / "k" / IMPORT.folder / sid).exists() for sid in made)


def test_a_log_missing_its_last_lines_is_damage_not_a_shorter_draft(store: SessionStore, tmp_path: Path) -> None:
    """S1012 fix round 1 (the stream's end check): the snapshot names revision 3 but the log ends at 2. Must not pass:
    the two lines read as the whole draft."""
    mine = make(store, WINDOW)
    for n in (2, 3):
        assert isinstance(store.stage(WINDOW, mine, uid(), staged(n)), Answered)
    path = tmp_path / "local" / "k" / FAMILY.folder / mine / EDITS
    first, second, _third = path.read_bytes().splitlines(keepends=True)
    path.write_bytes(first + second)
    with pytest.raises(Unreadable):
        store.edits(WINDOW, mine)


# -- fix round 2 (verifier r2) ---------------------------------------------------------------------------------------


def _draft_call(rid: str, labels: list[str], remove: list[str] | None = None) -> Step:
    from app.transactions.drafts import line_ops
    from app.transactions.steps import StepInput

    target = {"id": "t", "content_hash": "h", "key_digest": "k"}
    inputs = [
        StepInput.model_validate(
            {"label": x, "scope": {"kind": "targets", "targets": [target]}, "action": {"kind": "delete"}}
        )
        for x in labels
    ]
    ops, added = line_ops(rid, inputs, remove or [])
    return Step("staged", answer, edits=((TARGET, ops),), body=rid, grows=bool(added))


def _nothing(*_a: object) -> None:
    return None


def test_f_r2_1_a_read_overlapping_a_stage_reads_the_healthy_draft(
    store: SessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verifier r2 F-R2-1 (adopted repro): a stage reaches its commit point (its line) while a read streams, before its
    answer file and snapshot; the line past the read's revision is a later call's. Must not pass: Unreadable for a
    draft that reads whole (the window would be told to discard it)."""
    from app.transactions.drafts import page_of

    sid = uid()
    r = uid()
    assert isinstance(store.create(WINDOW, sid, r, _draft_call(r, ["a", "b"])), Answered)
    hooked: list[object] = []

    def page_with_a_stage_landing(log: Any) -> Any:
        if not hooked:
            with monkeypatch.context() as m:  # the stager between its line and its answer file and snapshot
                m.setattr(SessionStore, "_write_answer", _nothing)
                m.setattr(SessionStore, "_snapshot", _nothing)
                r2 = uid()
                hooked.append(store.stage(WINDOW, sid, r2, _draft_call(r2, ["c"])))
        return page_of(log, 0, 10)

    got = store.read_edits(WINDOW, sid, lambda _v, log: page_with_a_stage_landing(log))
    assert isinstance(hooked[0], Answered)
    assert not isinstance(got, Unknown)
    assert [s.label for s in got[1][0]] == ["a", "b"]  # the draft as of the read's revision
    again = store.read_edits(WINDOW, sid, lambda _v, log: page_of(log, 0, 10))
    assert not isinstance(again, Unknown)
    assert [s.label for s in again[1][0]] == ["a", "b", "c"]


def test_f_r2_1_reads_racing_real_stages_are_never_told_unreadable(store: SessionStore) -> None:
    """The same race with real threads (the verifier's: 98 of 3,376 reads were told Unreadable before the fix)."""
    from app.transactions.drafts import page_of

    sid = uid()
    r = uid()
    assert isinstance(store.create(WINDOW, sid, r, _draft_call(r, ["a"])), Answered)
    done = threading.Event()
    errors: list[str] = []

    def stager() -> None:
        try:
            for n in range(120):
                r2 = uid()
                out = store.stage(WINDOW, sid, r2, _draft_call(r2, [f"s{n}"]))
                if not isinstance(out, Answered):
                    errors.append(repr(out))
        finally:
            done.set()

    t = threading.Thread(target=stager)
    t.start()
    unreadable = reads = 0
    try:
        while not done.is_set():
            reads += 1
            try:
                store.read_edits(WINDOW, sid, lambda _v, log: page_of(log, 0, 5))
            except Unreadable:
                unreadable += 1
    finally:
        t.join(timeout=120)
    assert not t.is_alive()
    assert not errors
    assert (unreadable, reads > 0) == (0, True)


def test_f_r2_3_a_concurrent_creates_sweep_puts_a_held_draft_back_and_never_removes_it(
    store: SessionStore, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verifier r2 F-R2-3 (adopted repro): while a release holds X, a late stage of X has landed and another caller's
    create sweeps. Must not pass: X, its late step answered "staged", removed."""
    from app.platform import sessions

    x = uid()
    r = uid()
    assert isinstance(store.create(AGENT, x, r, _draft_call(r, ["a"])), Answered)
    idle = FAMILY.idle
    assert idle is not None
    clock.at = T0 + idle
    real_hide, real_tail = files.hide_folder, sessions._tail  # pyright: ignore[reportPrivateUsage]
    late: list[object] = []
    swept: list[object] = []

    def hide_after_a_late_call(parent: Path, name: str) -> Path:
        if name == x and not late:
            r2 = uid()
            late.append(store.stage(AGENT, x, r2, _draft_call(r2, ["late"])))
        return real_hide(parent, name)

    def tail_after_another_create(path: Path, revision: int) -> Any:
        if ".hold" in str(path) and not swept:
            r3 = uid()
            swept.append(store.create(WINDOW, uid(), r3, _draft_call(r3, ["w"])))
        return real_tail(path, revision)

    monkeypatch.setattr(files, "hide_folder", hide_after_a_late_call)
    monkeypatch.setattr(sessions, "_tail", tail_after_another_create)
    r4 = uid()
    store.create(AGENT_OTHER_THREAD, uid(), r4, _draft_call(r4, ["b"]))
    monkeypatch.undo()
    assert isinstance(late[0], Answered)
    assert isinstance(swept[0], Answered)
    got = store.edits(AGENT, x)
    assert not isinstance(got, Unknown)
    assert got[0].revision == 2  # X with its late step


def test_f_r2_3_a_held_folder_a_crash_left_is_put_back_by_the_next_create(
    store: SessionStore, clock: Clock, tmp_path: Path
) -> None:
    x = make(store, WINDOW)
    files.hide_folder(tmp_path / "local" / "k" / FAMILY.folder, x)  # a release that crashed while holding it
    assert isinstance(store.edits(WINDOW, x), Unknown)
    assert isinstance(store.create(AGENT, uid(), uid(), staged(1)), Answered)  # its sweep puts it back
    assert not isinstance(store.edits(WINDOW, x), Unknown)


def test_f_r2_4_an_idle_ai_draft_with_an_old_torn_line_is_released(
    store: SessionStore, clock: Clock, tmp_path: Path
) -> None:
    """Verifier r2 F-R2-4: a torn last line a crash left long ago is no line being written. Must not pass: the draft
    put back at every create, never released."""
    x = make(store, OTHER)
    edits = tmp_path / "local" / "k" / FAMILY.folder / x / EDITS
    with edits.open("ab") as f:
        f.write(b'{"r":2,')
    old = T0.timestamp()
    os.utime(edits, (old, old))
    idle = FAMILY.idle
    assert idle is not None
    clock.at = T0 + 30 * idle
    assert isinstance(store.create(AGENT, uid(), uid(), staged(1)), Answered)
    assert _gone(tmp_path, x)


def test_f_r3_1_a_stale_release_never_removes_another_releases_hold(
    store: SessionStore, clock: Clock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verifier r3 F-R3-1 (the ABA repro, adopted): release A holds X and finds it unmoved; before A removes it, a
    create's sweep puts X back, X's owner stages (answered "staged"), and release B holds X again. Must not pass: A's
    removal taking B's hold with the late step in it."""
    root = tmp_path / "local" / "k" / FAMILY.folder
    x = uid()
    rid = uid()
    assert isinstance(store.create(AGENT, x, rid, _draft_call(rid, ["a"])), Answered)
    idle = FAMILY.idle
    assert idle is not None
    clock.at = T0 + idle
    real_remove = files.remove_hidden
    late: list[object] = []

    def remove(held: Path) -> bool:
        if x in held.name and not late:
            files.sweep(root, "window-0000")  # another create's sweep: A's hold put back as X
            r2 = uid()
            late.append(store.stage(AGENT, x, r2, _draft_call(r2, ["late"])))  # the owner's late call
            files.hide_folder(root, x)  # release B holds X (its look-again is not run here)
        return real_remove(held)

    monkeypatch.setattr(files, "remove_hidden", remove)
    r3 = uid()
    store.create(AGENT_OTHER_THREAD, uid(), r3, _draft_call(r3, ["b"]))  # release A
    monkeypatch.undo()
    assert isinstance(late[0], Answered)
    files.sweep(root, "window-0000")  # B's hold, as any sweep finds it, is put back
    got = store.edits(AGENT, x)
    assert not isinstance(got, Unknown)
    assert got[0].revision == 2  # X with its late step
