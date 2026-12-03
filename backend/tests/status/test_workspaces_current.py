"""`workspaces.current` (S0228; `design/specs/shared-layer.md` §4.2: "`workspaces_current` gives the open workspace's
key"; ADR-0018: it names a workspace to address, never one served instead; ADR-0063: at most one open, a switch under
way has none).

The open-workspace record's answer is pure (`app.workspaces.open_record.current`, the same phases as the gate's
`access`); the operation answers it over the API at `GET /api/ops/workspaces.current`, an app route (no gate).
"""

from __future__ import annotations

import pytest

from app.platform.engine_jobs.recovery import Report
from app.platform.engine_jobs.scheduler import Done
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
from tests.api.support import FakeContainer, FixedAccess, body, client, create_app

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
