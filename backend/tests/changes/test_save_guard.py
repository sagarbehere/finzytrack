"""`changes.save_guard` (S1073, A-transactions TS19b, BL-1164; the owner's Q3 of 2026-12-30, "Add a small read
(Rec.)": "One read answers {test copy?, promoted writers} from the save guard's own state, so the warning shows before
you edit, from stated facts").

Spec: R2-D11 (the bar's line needs whether the workspace is a test copy and which writers are promoted); ADR-0014
(the promotion guard: `app.workspaces.writes.PROMOTED` and the workspace's test-copy mark, read by
`promotion_refusal` at the apply). The oracle: the read's facts are exactly the ones the apply's guard reads for the
same workspace (its `mark`, `PROMOTED`), never a constant.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from app.workspaces.applies import SaveGuard, no_mark
from app.workspaces.writes import PROMOTED
from tests.api.support import create_app
from tests.changes.apply_operation_support import ChangesRig
from tests.mcp.support import Agent
from tests.mcp.tools_support import tools
from tests.workspaces.applies_support import ApplyRig
from tests.workspaces.writes_support import W1

pytestmark = [pytest.mark.op("changes.save_guard"), pytest.mark.cap("CAP-TXN-SAVE")]


def test_the_guard_reads_the_applys_own_mark_and_promoted_set(tmp_path: Path) -> None:
    rig = ApplyRig(tmp_path)
    try:
        assert rig.marked is not None  # the rig's workspace is a test copy
        assert rig.applies.save_guard(W1) == SaveGuard(test_copy=True, promoted=PROMOTED)
        real = dataclasses.replace(rig.applies, mark=no_mark)  # a real ledger: no mark (every workspace before M3)
        assert real.save_guard(W1) == SaveGuard(test_copy=False, promoted=PROMOTED)
    finally:
        rig.jobs.close()


def test_the_window_reads_the_facts_as_the_guard_holds_them(tmp_path: Path) -> None:
    rig = ChangesRig(tmp_path)
    rig.applies.guard = SaveGuard(test_copy=False, promoted=frozenset({"txn.add", "data.undo"}))
    assert rig.get("changes.save_guard")["data"] == {"test_copy": False, "promoted": ["data.undo", "txn.add"]}
    # must not pass: an answer that does not follow the guard (a constant)
    rig.applies.guard = SaveGuard(test_copy=True, promoted=frozenset({"txn.batch"}))
    assert rig.get("changes.save_guard")["data"] == {"test_copy": True, "promoted": ["txn.batch"]}


def test_the_read_is_the_windows_only(tmp_path: Path) -> None:
    rig = ChangesRig(tmp_path)
    rig.container.agents = True
    agent = Agent(create_app(lambda: rig.container, routers=()))
    assert "changes_save_guard" not in tools(agent)
