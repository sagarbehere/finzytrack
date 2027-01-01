"""Helpers other test modules use, moved out of `tests.changes.test_apply_operation` (S1063): a test module never
imports another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from app.domain.errors import DomainError
from app.platform.callers import Caller
from app.platform.trail import ReviewMarks
from app.workspaces.applies import Applied, ChangeStatus, Listed, PlanHeld, SaveGuard, UndoScan
from app.workspaces.containers import WorkspaceContainer
from app.workspaces.open_record import OpenedLedger
from tests.api.support import client, create_app
from tests.mcp.support import Agent
from tests.transactions.support import K, Rig

ROOT = "/books/main.beancount"


HASH = "a" * 64


CID = "0193a8f0-1234-7abc-8def-0123456789ab"


@dataclass
class FakeApplies:
    answer: Applied | DomainError = field(default_factory=lambda: Applied(CID, "applied"))
    state: ChangeStatus | DomainError = field(default_factory=lambda: ChangeStatus(CID, "not_applied", None, None))
    applied: list[tuple[str, OpenedLedger, str, str, frozenset[str], Caller]] = field(default_factory=lambda: [])
    asked: list[tuple[str, str]] = field(default_factory=lambda: [])
    ui_origin: str | None = None
    rows: tuple[Listed, ...] | DomainError = ()
    scanned: list[tuple[str, str | None]] = field(default_factory=lambda: [])
    guard: SaveGuard = field(default_factory=lambda: SaveGuard(test_copy=False, promoted=frozenset()))

    def apply(
        self,
        key: str,
        ledger: OpenedLedger,
        plan_id: str,
        preview_hash: str,
        acknowledged: frozenset[str],
        applier: Caller,
    ) -> Applied | DomainError:
        self.applied.append((key, ledger, plan_id, preview_hash, acknowledged, applier))
        return self.answer

    def release_plan(self, key: str, plan_id: str) -> PlanHeld:  # pragma: no cover (S1013's files)
        raise AssertionError

    def status(self, key: str, change_id: str) -> ChangeStatus | DomainError:
        self.asked.append((key, change_id))
        return self.state

    def save_guard(self, key: str) -> SaveGuard:
        """S1073: the guard's facts as the test sets them (`test_save_guard.py`)."""
        return self.guard

    def listed(self, key: str, entry: str | None = None) -> tuple[Listed, ...] | DomainError:
        """S0261: `changes.get` reads the trail's changes for the "undone" rule (the list's: `test_list_operation`)."""
        self.scanned.append((key, entry))
        return self.rows

    def undo_scan(self, key: str, change_id: str) -> UndoScan | DomainError:  # pragma: no cover (S0267's file)
        raise AssertionError

    def set_aside(self, key: str) -> int | DomainError:  # pragma: no cover (`test_set_aside_operation.py`)
        raise AssertionError

    def set_aside_count(self, key: str) -> int | None:  # pragma: no cover (`test_set_aside_operation.py`)
        raise AssertionError

    def mark_reviewed(  # pragma: no cover (S0254's file)
        self, key: str, change_ids: tuple[str, ...], reviewed: tuple[str, ...] = ()
    ) -> ReviewMarks:
        raise AssertionError


class ChangesRig(Rig):
    def __init__(self, tmp: Path) -> None:
        super().__init__(tmp, [])
        self.applies = FakeApplies()
        self.container.containers[K] = WorkspaceContainer(
            K, str(self.folder), self.floors, OpenedLedger(ROOT, "lineage-1"), applies=self.applies
        )

    def post(self, payload: Any) -> Any:
        app = create_app(lambda: self.container)
        return client(app, raise_app_exceptions=False).request("POST", f"/api/w/{K}/ops/changes.apply", json=payload)


@pytest.fixture
def rig(tmp_path: Path) -> ChangesRig:
    return ChangesRig(tmp_path)


def agent_apply(rig: ChangesRig, **args: Any) -> dict[str, Any]:
    rig.container.agents = True
    agent = Agent(create_app(lambda: rig.container, routers=()), client="Claude Desktop")
    return agent.call("changes_apply", {"workspace": K, **args})
