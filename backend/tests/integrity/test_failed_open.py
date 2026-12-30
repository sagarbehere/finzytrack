"""P1 integrity test I6, a failed workspace open (review:27 §1(d), Appendix B: green in M2; S0204, moved here from
`test_workspace_open.py`, which keeps L1-04's fixme, so this file holds none).

Spec: INV-29 (record only after `READY`/`WARMING`; a missing ledger is never created), INV-30 (opening never writes
the folder), INV-31 (one open workspace's container), ADR-0019 (a missing ledger is `LEDGER_UNAVAILABLE`, never
auto-created), review:23 §3.3 step 3.4 and §3.9 (a failed open is never persisted; opening builds a new container and
nothing is swapped in place).

I6 runs on the real path since S0204 (L1-07): the switch (`app.boot.switching.Switcher`) of the switch flow's rig, which
wires the record, the registry, the queue over the fake engine, the boot's opener and the open workspace's container
as the composition root does (`tests/workspaces/test_switch_flow.py`). The interface the fixme planned
(`UserContainer(app_root).registry.add(folder)`, `.open_workspace(key) -> NotReady(phase)`, a `settings.yaml`) does not
exist: a folder joins the registry only through an open, and the switch's answer for a target that needs the user is
`NeedsUser` with the problem's assessment.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from app.workspaces.format.assess import ConfigInvalid, LedgerUnavailable
from app.workspaces.switch import NeedsUser, actions
from tests.tree_state import tree_state
from tests.workspaces.switch_flow_support import KA, KB, Rig, make_rig, opened_a


@pytest.fixture
def rig(tmp_path: Path) -> Iterator[Rig]:
    r = make_rig(tmp_path)
    yield r
    if hasattr(r, "jobs"):
        r.jobs.close()


def _ledger_missing(rig: Rig) -> None:
    (rig.b / "main.beancount").unlink()


def _manifest_damaged(rig: Rig) -> None:
    (rig.b / ".finzytrack" / "workspace.json").write_text("{not json")


@pytest.mark.closes("I6")
@pytest.mark.inv("INV-29")
@pytest.mark.inv("INV-30")
@pytest.mark.inv("INV-31")
@pytest.mark.parametrize(
    ("spoil", "problem"),
    [(_ledger_missing, LedgerUnavailable), (_manifest_damaged, ConfigInvalid)],
    ids=["ledger missing", "manifest damaged"],
)
def test_a_failed_open_records_nothing_and_swaps_nothing(rig: Rig, spoil: Callable[[Rig], None], problem: type) -> None:
    opened_a(rig)
    container_a = rig.slot.workspace(KA)
    assert container_a is not None
    spoil(rig)
    registry_before = rig.registry_bytes()
    folder_before = tree_state(rig.b)

    end = rig.switch(KB)

    assert isinstance(end.end, NeedsUser)  # never opened: A stays open, with Stay
    assert isinstance(end.end.problem, problem)  # LEDGER_UNAVAILABLE, WS_CONFIG_INVALID
    assert actions(end) == {"stay", "retry"}
    assert rig.registry_bytes() == registry_before  # "last opened" still names A (INV-29)
    assert tree_state(rig.b) == folder_before  # nothing written in B (INV-30)
    assert rig.slot.workspace(KA) is container_a  # A's container was not replaced in place
    assert rig.slot.workspace(KB) is None  # and no container of B was built (INV-31)
