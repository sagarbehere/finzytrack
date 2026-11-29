"""The open-workspace record in the composition root and its shell's order of telling (S0179; verifier V1-V3).

Spec: S0179's brief (the composition root's gate is the record's shell; `app.main` numbers the boot's recover-all
before the scheduler starts and the boot hands it to the record); `app.workspaces.open_workspace`'s rule "an open is
told to the listeners before the record is published, so the queue admits the workspace's jobs by the time the gate
serves its requests"; ADR-0063 decision 1 step 3 (the switch tells the queue and the plan store); INV-32 ("a journal
that cannot be recovered blocks the open of … its own workspace", the owner's policy of 2026-11-29: the save's own
workspace and its moved or copied folder, matched by key and lineage; an open passes no ledger-set keys, S0180, S0184);
S0183's verifier: no open while `assess_app` reports an app problem.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app import main
from app.platform.adapters.app_folder import AppFolder
from app.platform.engine import JournalFile
from app.platform.engine_jobs.recovery import Blocking, Journal, Report
from app.platform.engine_jobs.scheduler import Done
from app.workspaces.access import Access, NotOpen, Open, WorkspaceKey
from app.workspaces.open_record import (
    CurrentClosed,
    RecoveryFinished,
    RecoveryRan,
    RecoveryRunning,
    RecoveryStarted,
    Refused,
    Shut,
    Stay,
    SwitchStarted,
    ToldClosing,
    ToldOpened,
    ToldStayed,
    WorkspaceLoaded,
    initial,
    transition,
)
from app.workspaces.open_workspace import OpenWorkspace
from tests.api.support import RecordingLog

pytestmark = pytest.mark.cap("CAP-WS-RECOVER-FIRST")

A = WorkspaceKey("personal")
CLEAN = Done(Report(listed=True))


class Everyone:
    def registered(self, key: str) -> bool:
        return True


class Peeking:
    """A listener that asks the gate what it answers while it is being told."""

    def __init__(self) -> None:
        self.gate: OpenWorkspace | None = None
        self.seen: list[Access] = []

    def workspace_opened(self, key: str, /) -> None:
        assert self.gate is not None
        self.seen.append(self.gate.access(key))

    def workspace_closed(self) -> None:
        assert self.gate is not None
        self.seen.append(self.gate.access(A))

    def workspace_closing(self) -> None:
        assert self.gate is not None
        self.seen.append(self.gate.access(A))

    def workspace_stayed(self) -> None:
        assert self.gate is not None
        self.seen.append(self.gate.access(A))


@pytest.mark.inv("INV-31")
def test_the_listeners_are_told_of_an_open_before_the_gate_serves_it() -> None:
    queue = Peeking()
    gate = OpenWorkspace(Everyone(), (queue,))
    queue.gate = gate
    run = gate.begin_recovery()
    assert isinstance(run, int)
    gate.finish_recovery(run, CLEAN)
    assert gate.handle(WorkspaceLoaded(A, None, mirror_ready=True)) == (ToldOpened(A),)
    assert len(queue.seen) == 1
    assert queue.seen[0] != Open(A)  # not served yet while the queue is told
    assert gate.access(A) == Open(A)


@pytest.mark.inv("INV-32")
def test_a_workspace_sharing_a_file_with_a_blocking_journal_opens() -> None:
    """INV-32 as reworded on 2026-11-29 (S0180): "a file shared with another workspace (not supported) is not blocked
    there"; engine-jobs §8.1: an open "passes no `ledger_keys`". Another workspace's blocking journal names a file the
    target loads (`k1`): the open is told, not refused. S0184 dropped the record's `ledger_keys` (S0180 verifier F1;
    the must-not-pass test for this clause: a record that matched by the journal's files would refuse it)."""
    j = Journal(
        "/app/local/other/journal",
        "j1.open",
        True,
        "other",
        None,
        (JournalFile("/books/Shared/prices.beancount", "k1", created=False),),
    )
    r = transition(initial(), RecoveryStarted()).record
    r = transition(r, RecoveryFinished(r.runs, Done(Report(listed=True, blocking=(Blocking(j, "stopped"),))))).record
    assert transition(r, WorkspaceLoaded(A, "linA", mirror_ready=True)).effects == (ToldOpened(A),)


@pytest.mark.inv("INV-32")
@pytest.mark.parametrize(("key", "lineage"), [(A, None), (WorkspaceKey("old"), "linA")])
def test_the_saves_own_workspace_by_key_or_lineage_is_still_blocked(key: WorkspaceKey, lineage: str | None) -> None:
    """The positive side of the same rule: the journal's own key, or its lineage (the folder moved or copied)."""
    j = Journal("/app/local/k/journal", "j1.open", True, key, lineage, ())
    r = transition(initial(), RecoveryStarted()).record
    r = transition(r, RecoveryFinished(r.runs, Done(Report(listed=True, blocking=(Blocking(j, "stopped"),))))).record
    assert transition(r, WorkspaceLoaded(A, "linA", mirror_ready=True)).effects == (Refused("blocked"),)


@pytest.mark.inv("INV-28")
def test_the_queue_hears_the_quiesce_after_the_gate_stops_serving_and_stay_before_it_serves_again() -> None:
    """S0187, the shell's order of telling: the quiesce is published before it is told (like a close: the gate stops
    serving A first, so no request is served while the queue already refuses it); Stay is told before it is published
    (like an open: the queue admits A's jobs again by the time the gate serves A)."""
    queue = Peeking()
    gate = OpenWorkspace(Everyone(), (queue,))
    queue.gate = gate
    run = gate.begin_recovery()
    assert isinstance(run, int)
    gate.finish_recovery(run, CLEAN)
    gate.handle(WorkspaceLoaded(A, None, mirror_ready=True))
    queue.seen.clear()
    assert gate.handle(SwitchStarted()) == (ToldClosing(A),)
    assert queue.seen == [NotOpen(None, switching=True)]
    assert gate.handle(Stay()) == (ToldStayed(A),)
    assert queue.seen == [NotOpen(None, switching=True), NotOpen(None, switching=True)]
    assert gate.access(A) == Open(A)


@pytest.mark.inv("INV-29")
@pytest.mark.inv("INV-12")
def test_with_an_app_problem_the_shell_refuses_every_open_and_tells_nobody() -> None:
    """S0183's verifier (BL-0154): no open is recorded while `assess_app` reports an app problem, even after a clean
    recover-all; the queue and the plan store hear nothing."""
    queue = Peeking()
    gate = OpenWorkspace(Everyone(), (queue,), app_problem=True)
    queue.gate = gate
    run = gate.begin_recovery()
    assert isinstance(run, int)
    gate.finish_recovery(run, CLEAN)
    assert gate.handle(WorkspaceLoaded(A, None, mirror_ready=True)) == (Refused("app_problem"),)
    assert queue.seen == []
    assert gate.access(A) != Open(A)


def _wired(tmp_path: Path) -> main.Wiring:
    data, cache = tmp_path / "data", tmp_path / "cache"
    data.mkdir()
    cache.mkdir()
    args = main.parse_args(["--app-local-data", str(data), "--app-cache", str(cache)])
    return main.wire(args, AppFolder.of(data), RecordingLog(), "9.9.9")


@pytest.mark.inv("INV-32")
@pytest.mark.inv("INV-28")
def test_the_composition_root_numbers_the_boots_recover_all_and_the_boot_hands_it_over(tmp_path: Path) -> None:
    wiring = _wired(tmp_path)
    try:
        assert wiring.api.workspaces is wiring.workspaces  # the record's shell is the API's gate
        phase = wiring.workspaces.record().phase
        assert isinstance(phase, Shut)
        assert isinstance(phase.recovery, RecoveryRunning)  # numbered before the scheduler starts
        run = phase.recovery.run
        wiring.boot.start(CLEAN)
        assert wiring.boot.wait(5) is not None
        assert wiring.workspaces.record().phase == Shut(RecoveryRan(run, CLEAN), switching=False)
    finally:
        wiring.engine.close()


@pytest.mark.inv("INV-31")
def test_the_composition_root_tells_the_queue_and_the_plan_store(tmp_path: Path) -> None:
    wiring = _wired(tmp_path)
    try:
        assert wiring.workspaces._listeners == (wiring.jobs, wiring.plans)  # pyright: ignore[reportPrivateUsage]
    finally:
        wiring.engine.close()


class Refusing:
    """A guard that refuses every announcement (the scheduler's `check_announcer` on its own thread)."""

    def __call__(self) -> None:
        msg = "the scheduler's own thread"
        raise RuntimeError(msg)


@pytest.mark.inv("INV-31")
@pytest.mark.parametrize("event", ["switch", "open", "stay", "close"])
def test_an_event_on_a_refused_thread_changes_nothing_and_tells_nobody(event: str) -> None:
    """S0187 verifier F2 (S0188): the thread is checked before the record publishes anything, so a wrong thread
    leaves the record and every listener as they were (before, `Closing` was published and the queue never told)."""
    told = Peeking()
    ready = OpenWorkspace(Everyone(), (told,))
    told.gate = ready
    run = ready.begin_recovery()
    assert isinstance(run, int)
    ready.finish_recovery(run, CLEAN)
    if event != "open":
        ready.handle(WorkspaceLoaded(A, None, mirror_ready=True))
    if event in ("stay", "close"):
        ready.handle(SwitchStarted())
    record = ready.record()
    seen = list(told.seen)
    guarded = OpenWorkspace(Everyone(), (told,), guard=Refusing())
    guarded._record = record  # pyright: ignore[reportPrivateUsage]
    told.gate = guarded
    events = {
        "switch": SwitchStarted(),
        "open": WorkspaceLoaded(A, None, mirror_ready=True),
        "stay": Stay(),
        "close": CurrentClosed(),
    }
    with pytest.raises(RuntimeError):
        guarded.handle(events[event])
    assert guarded.record() == record
    assert told.seen == seen


def test_the_composition_root_guards_the_record_with_the_schedulers_thread_check(tmp_path: Path) -> None:
    wiring = _wired(tmp_path)
    try:
        assert wiring.workspaces._guard == wiring.jobs.check_announcer  # pyright: ignore[reportPrivateUsage]
        assert wiring.api.switch is wiring.switch
    finally:
        wiring.engine.close()


class Calls:
    """A listener that keeps the names of its calls."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def workspace_opened(self, key: str, /) -> None:
        self.calls.append(f"opened {key}")

    def workspace_closing(self) -> None:
        self.calls.append("closing")

    def workspace_stayed(self) -> None:
        self.calls.append("stayed")

    def workspace_closed(self) -> None:
        self.calls.append("closed")


@pytest.mark.inv("INV-31")
def test_retell_tells_every_listener_the_published_phase_again_and_changes_nothing() -> None:
    """S0188 round 1 (RT-F1, RT-F2): the switch's catch-all puts the listeners back with the record after one of them
    raised; each phase is told as its own announcement, and the record is unchanged."""
    first, second = Calls(), Calls()
    record = OpenWorkspace(Everyone(), (first, second))
    record.retell()  # Shut
    run = record.begin_recovery()
    assert isinstance(run, int)
    record.finish_recovery(run, CLEAN)
    record.handle(WorkspaceLoaded(A, None, mirror_ready=True))
    before = record.record()
    record.retell()  # Serving
    assert record.record() == before
    record.handle(SwitchStarted())
    record.retell()  # Closing
    want = ["closed", f"opened {A}", f"opened {A}", "closing", "closing"]
    assert first.calls == want
    assert second.calls == want


def test_retell_on_a_refused_thread_tells_nobody() -> None:
    told = Calls()
    record = OpenWorkspace(Everyone(), (told,), guard=Refusing())
    with pytest.raises(RuntimeError):
        record.retell()
    assert told.calls == []
