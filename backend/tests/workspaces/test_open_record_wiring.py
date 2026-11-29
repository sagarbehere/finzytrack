"""The open-workspace record in the composition root and its shell's order of telling (S0179; verifier V1-V3).

Spec: S0179's brief (the composition root's gate is the record's shell; `app.main` numbers the boot's recover-all
before the scheduler starts and the boot hands it to the record); `app.workspaces.open_workspace`'s rule "an open is
told to the listeners before the record is published, so the queue admits the workspace's jobs by the time the gate
serves its requests"; ADR-0063 decision 1 step 3 (the switch tells the queue and the plan store); INV-32 ("a journal
that cannot be recovered blocks the open of … its own workspace", the owner's policy of 2026-11-29: the save's own
workspace and its moved or copied folder, matched by key, lineage and the ledger-set keys the open passes).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app import main
from app.platform.adapters.app_folder import AppFolder
from app.platform.engine import JournalFile
from app.platform.engine_jobs.recovery import Blocking, Journal, Report
from app.platform.engine_jobs.scheduler import Done
from app.workspaces.access import Access, Open, WorkspaceKey
from app.workspaces.open_record import (
    RecoveryFinished,
    RecoveryRan,
    RecoveryRunning,
    RecoveryStarted,
    Shut,
    ToldOpened,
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


@pytest.mark.inv("INV-31")
def test_the_listeners_are_told_of_an_open_before_the_gate_serves_it() -> None:
    queue = Peeking()
    gate = OpenWorkspace(Everyone(), (queue,))
    queue.gate = gate
    run = gate.begin_recovery()
    assert isinstance(run, int)
    gate.finish_recovery(run, CLEAN)
    assert gate.handle(WorkspaceLoaded(A, None, (), mirror_ready=True)) == (ToldOpened(A),)
    assert len(queue.seen) == 1
    assert queue.seen[0] != Open(A)  # not served yet while the queue is told
    assert gate.access(A) == Open(A)


@pytest.mark.xfail(
    strict=True,
    reason="BL-0154 slice 3: the record still passes the open's ledger-set keys to `blocking_for` (S0180 verifier F1)",
)
def test_a_workspace_sharing_a_file_with_a_blocking_journal_opens() -> None:
    """INV-32 as reworded on 2026-11-29 (S0180): "a file shared with another workspace (not supported) is not blocked
    there"; engine-jobs §8.1: an open "passes no `ledger_keys`". Another workspace's blocking journal names a file the
    target loads (`k1`): the open is told, not refused. Expected to fail until BL-0154's slice 3 drops the record's
    `ledger_keys` (or passes `()`); it then becomes INV-32's must-not-pass test for this clause."""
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
    assert transition(r, WorkspaceLoaded(A, "linA", ("k1",), mirror_ready=True)).effects == (ToldOpened(A),)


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
