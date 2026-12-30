"""`workspaces.current` (S0228; `design/specs/shared-layer.md` §4.2: "`workspaces_current` gives the open workspace's
key"; ADR-0018: it names a workspace to address, never one served instead; ADR-0063: at most one open, a switch under
way has none). BL-0385 (S0230): during the boot's first open, `UserContainer.current_workspace` reads the boot's state
too (`app.boot.sequence.current_workspace`), so an open under way is never "nothing under way".

The open-workspace record's answer is pure (`app.workspaces.open_record.current`, the same phases as the gate's
`access`); the operation answers it over the API at `GET /api/ops/workspaces.current`, an app route (no gate).
"""

from __future__ import annotations

import threading
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app import main
from app.boot.core import AppConfigInvalid, OpenFailed, WorkspaceOpened
from app.boot.sequence import Boot, current_workspace
from app.platform.engine_jobs.recovery import Report
from app.platform.engine_jobs.scheduler import Done, Failed
from app.platform.errors import ErrorCode, error
from app.workspaces.access import Current, NotOpen, Open, Unknown, WorkspaceKey
from app.workspaces.open_record import (
    Closing,
    CurrentClosed,
    NotRun,
    Serving,
    Shut,
    SwitchStarted,
    SwitchStopped,
    WorkspaceLoaded,
    current,
)
from app.workspaces.open_workspace import OpenWorkspace
from app.workspaces.probe import probe_workspace
from tests.api.support import FakeContainer, FixedAccess, RecordingLog, body, client, create_app
from tests.boot.boot_open_support import make_workspace

K = WorkspaceKey("000000000000000a")


@pytest.mark.parametrize(
    ("phase", "expected"),
    [
        (Serving(K), Current(K, switching=False)),
        (Closing(K), Current(None, switching=True)),
        (Shut(NotRun(), switching=True), Current(None, switching=True)),
        (Shut(NotRun(), switching=False), Current(None, switching=False)),
    ],
)
def test_the_records_phase_answers_the_open_workspace(phase: object, expected: Current) -> None:
    assert current(phase) == expected  # pyright: ignore[reportArgumentType]


@pytest.mark.op("workspaces.current")
@pytest.mark.inv("INV-28")
@pytest.mark.parametrize(
    ("gate", "workspace", "switching"),
    [(Open(K), K, False), (NotOpen(None, switching=True), None, True), (Unknown(), None, False)],
)
def test_the_operation_answers_the_open_key_or_none(gate: object, workspace: str | None, switching: bool) -> None:
    container = FakeContainer(FixedAccess(gate))  # pyright: ignore[reportArgumentType]
    r = client(create_app(lambda: container)).get("/api/ops/workspaces.current")
    assert r.status_code == 200, r.text
    answer = body(r)
    assert answer["data"] == {"workspace": workspace, "switching": switching}
    assert answer["meta"]["workspace_id"] is None  # an app route: served in no workspace
    assert container.workspaces.asked == []  # it passes no gate


KB = WorkspaceKey("000000000000000b")


def recover(gate: OpenWorkspace) -> None:
    run = gate.begin_recovery()
    assert isinstance(run, int)
    gate.finish_recovery(run, Done(Report(listed=True)))


class Registered:
    def __init__(self) -> None:
        self.keys: set[str] = set()

    def registered(self, key: str) -> bool:
        return key in self.keys


def test_a_served_key_the_registry_does_not_hold_yet_is_not_named() -> None:
    """A first open (the boot's) is served by the record before the registry holds its row (`app.boot.opening` step
    3); the gate answers `WORKSPACE_UNKNOWN` for it meanwhile, so `current` names no key the gate would refuse (S0228:
    seen by the real-engine dispatcher test, which asked `ledger.errors` with the key at once), and says an open is
    under way (verifier V1)."""
    registry = Registered()
    gate = OpenWorkspace(registry, ())
    recover(gate)
    gate.handle(WorkspaceLoaded(K, None, "/L/main.beancount"))
    assert gate.current() == Current(None, switching=True)  # the open is still under way (S0228 verifier V1)
    assert gate.access(K) == Unknown()
    registry.keys.add(K)
    assert gate.current() == Current(K, switching=False)
    assert gate.access(K) == Open(K)


def test_V1_a_switch_to_a_new_folder_is_under_way_until_its_row_is_written() -> None:
    """S0228 verifier V1 (Medium, a): a switch from K to a new folder KB; between `WorkspaceLoaded(KB)` and the
    registry's row, `current` answered "nothing open, nothing under way", which is false: the switch has not ended
    (its open is undone when the row cannot be written)."""
    registry = Registered()
    registry.keys.add(K)
    gate = OpenWorkspace(registry, ())
    recover(gate)
    gate.handle(WorkspaceLoaded(K, None, "/L/main.beancount"))
    assert gate.current() == Current(K, switching=False)
    gate.handle(SwitchStarted())
    assert gate.current() == Current(None, switching=True)
    gate.handle(CurrentClosed())
    assert gate.current() == Current(None, switching=True)
    recover(gate)
    gate.handle(WorkspaceLoaded(KB, None, "/M/main.beancount"))
    assert gate.current() == Current(None, switching=True)
    registry.keys.add(KB)
    assert gate.current() == Current(KB, switching=False)


def test_not_recorded_undo_ends_with_nothing_under_way() -> None:
    """S0228 round 2 (the verifier's): an open whose registry row could not be written is undone
    (`app.boot.opening._not_recorded`: switch started, current closed, switch stopped); afterwards nothing is open and
    nothing is under way."""
    registry = Registered()
    gate = OpenWorkspace(registry, ())
    recover(gate)
    gate.handle(WorkspaceLoaded(K, None, "/L/main.beancount"))
    assert gate.current() == Current(None, switching=True)
    for event in (SwitchStarted(), CurrentClosed(), SwitchStopped()):
        gate.handle(event)
    assert gate.current() == Current(None, switching=False)


# -- BL-0385: the boot's first open is under way (S0230) ---------------------------------------------------------------


class HeldOpener:
    """The boot's open, held until the test lets it go: it then records the open (the record serves the key, the
    registry holds its row) or fails, as `app.boot.opening.BootOpener` does."""

    def __init__(self, record: OpenWorkspace, registry: Registered, *, succeed: bool) -> None:
        self.record = record
        self.registry = registry
        self.succeed = succeed
        self.entered = threading.Event()
        self.release = threading.Event()

    def open(self, folder: str, manifest: object, recovery: object, on_queued: object = None) -> object:
        self.entered.set()
        assert self.release.wait(10)
        if not self.succeed:
            return OpenFailed(Failed(error(ErrorCode.INTERNAL)))
        self.record.handle(WorkspaceLoaded(K, None, folder))
        self.registry.keys.add(K)
        return WorkspaceOpened(K, recorded=True)


def boot_rig(
    tmp_path: Path, *, succeed: bool = True, target: bool = True, app: bool = False, with_opener: bool = True
) -> Any:
    registry = Registered()
    record = OpenWorkspace(registry, (), app_problem=app)
    run = record.begin_recovery()
    assert isinstance(run, int)
    opener = HeldOpener(record, registry, succeed=succeed)
    boot = Boot(
        make_workspace(tmp_path) if target else None,
        probe=probe_workspace,
        log=RecordingLog(),
        on_recovered=partial(record.finish_recovery, run),
        app=AppConfigInvalid("/app/workspaces.json", "not-json", None) if app else None,
        opener=opener if with_opener else None,  # pyright: ignore[reportArgumentType]
    )
    return boot, record, opener


def test_BL0385_while_the_boots_open_runs_an_open_is_under_way(tmp_path: Path) -> None:
    """S0228 round 2, F1 (Medium, a): before its load ended, the boot's open answered "nothing open, nothing under
    way". Before the boot starts (its recover-all), while its open job runs, then the key once recorded."""
    boot, record, opener = boot_rig(tmp_path)
    assert current_workspace(boot, record) == Current(None, switching=True)  # its recover-all comes first
    boot.start(Done(Report(listed=True)))
    assert opener.entered.wait(10)
    assert record.current() == Current(None, switching=False)  # the record alone cannot tell (BL-0385)
    assert current_workspace(boot, record) == Current(None, switching=True)
    opener.release.set()
    assert boot.wait(10) is not None
    assert current_workspace(boot, record) == Current(K, switching=False)


def test_BL0385_a_boot_open_that_failed_ends_with_nothing_under_way(tmp_path: Path) -> None:
    boot, record, opener = boot_rig(tmp_path, succeed=False)
    boot.start(Done(Report(listed=True)))
    assert opener.entered.wait(10)
    assert current_workspace(boot, record) == Current(None, switching=True)
    opener.release.set()
    assert boot.wait(10) is not None
    assert current_workspace(boot, record) == Current(None, switching=False)


@pytest.mark.parametrize(
    ("target", "app", "with_opener"), [(False, False, True), (True, True, True), (True, False, False)]
)
def test_BL0385_a_boot_that_opens_nothing_has_nothing_under_way(
    tmp_path: Path, target: bool, app: bool, with_opener: bool
) -> None:
    """With no target, with the app's own problem (no workspace opens), or with no opener (S0230 verifier V2), the
    boot's recover-all opens nothing."""
    boot, record, _ = boot_rig(tmp_path, target=target, app=app, with_opener=with_opener)
    assert current_workspace(boot, record) == Current(None, switching=False)
    boot.start(Done(Report(listed=True)))
    assert boot.wait(10) is not None
    assert current_workspace(boot, record) == Current(None, switching=False)


def test_BL0385_the_boot_is_read_before_the_record() -> None:
    """The open can end between the two reads. Read the boot first: "ended" then means the record already holds the
    open's answer. Read the record first, and a boot that ended meanwhile would leave "nothing open, nothing under
    way" while the workspace is open (the must-not-pass order)."""

    class Record:
        def __init__(self) -> None:
            self.now = Current(None, switching=False)

        def current(self) -> Current:
            return self.now

    record = Record()

    class EndsWhenAsked:
        def open_under_way(self) -> bool:
            record.now = Current(K, switching=False)  # the open ended, recorded, as the boot was asked
            return False

    assert current_workspace(EndsWhenAsked(), record) == Current(K, switching=False)


def test_V1_the_user_container_asks_the_boot_during_its_open() -> None:
    """S0230 verifier V1 (Medium, c): the product's wiring, `UserContainer.current_workspace`, asks the boot; with it
    reverted to the record alone, this fails."""

    class OpeningBoot:
        def open_under_way(self) -> bool:
            return True

    class ShutRecord:
        def current(self) -> Current:
            return Current(None, switching=False)

    stub = SimpleNamespace(boot=OpeningBoot(), workspaces=ShutRecord())
    assert main.UserContainer.current_workspace(stub) == Current(None, switching=True)  # pyright: ignore[reportArgumentType]
