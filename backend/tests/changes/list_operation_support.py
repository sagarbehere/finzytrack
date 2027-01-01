"""Helpers other test modules use, moved out of `tests.changes.test_list_operation` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.domain.errors import DomainError
from app.platform.callers import Caller
from app.platform.engine import PreviewDelta
from app.platform.trail import ReviewMarks
from app.workspaces.applies import Applied, ChangeStatus, FileChange, Listed, PlanHeld, SaveGuard, Summary, UndoScan
from app.workspaces.containers import WorkspaceContainer
from app.workspaces.open_record import OpenedLedger
from tests.api.support import create_app
from tests.mcp.support import Agent
from tests.transactions.support import K, Rig

ROOT = "/books/main.beancount"


T0 = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)


WINDOW = Caller("window")


CLAUDE = Caller("agent", "Claude Desktop", "conv-1", "AbCdEfGh-_1")


def cid(n: int) -> str:
    return f"0193a8f0-0000-7abc-8def-{n:012d}"


def sha(n: int) -> str:
    return f"{n:064x}"


def listed(
    n: int,
    *,
    pre: int,
    post: int,
    status: str = "applied",
    applier: Caller = WINDOW,
    deltas: int = 1,
    breaks: int | None = 0,
    accounts: tuple[str, ...] = ("Assets:Cash", "Expenses:Food"),
) -> Listed:
    at = T0 + timedelta(minutes=n)
    summary = Summary(
        at=at,
        proposer=CLAUDE,
        applier=applier,
        reason="import my November statement",
        summary="Add 1 transaction.",
        accounts=accounts,
        net_effect=tuple(PreviewDelta(f"Expenses:A{i:03d}", "USD", "1.00") for i in range(deltas)),
        breaks=breaks,
        entries=1,
        names_entry=None,
        files=(FileChange("/L/main.bean", sha(pre), sha(post)),),
    )
    return Listed(cid(n), status, None, n, False, summary)  # pyright: ignore[reportArgumentType]


@dataclass
class FakeApplies:
    rows: tuple[Listed, ...] | DomainError = ()
    asked: list[str] = field(default_factory=lambda: [])
    entries: list[str | None] = field(default_factory=lambda: [])
    set_aside_answer: int | DomainError = 0
    set_aside_asked: list[str] = field(default_factory=lambda: [])
    count: int | None = 0
    ui_origin: str | None = None
    marks_asked: list[tuple[str, ...]] = field(default_factory=lambda: [])
    reviewed_asked: list[tuple[str, ...]] = field(default_factory=lambda: [])
    refuse_marks: frozenset[str] = frozenset()

    def apply(  # pragma: no cover (not asked here)
        self,
        key: str,
        ledger: OpenedLedger,
        plan_id: str,
        preview_hash: str,
        acknowledged: frozenset[str],
        applier: Caller,
    ) -> Applied | DomainError:
        raise AssertionError

    def release_plan(self, key: str, plan_id: str) -> PlanHeld:  # pragma: no cover (S1013's files)
        raise AssertionError

    def status(self, key: str, change_id: str) -> ChangeStatus | DomainError:  # pragma: no cover
        raise AssertionError

    def save_guard(self, key: str) -> SaveGuard:  # pragma: no cover (`test_save_guard.py`)
        raise AssertionError

    def listed(self, key: str, entry: str | None = None) -> tuple[Listed, ...] | DomainError:
        self.asked.append(key)
        self.entries.append(entry)
        return self.rows

    def undo_scan(self, key: str, change_id: str) -> UndoScan | DomainError:  # pragma: no cover (S0267's file)
        raise AssertionError

    def set_aside(self, key: str) -> int | DomainError:
        self.set_aside_asked.append(key)
        return self.set_aside_answer

    def set_aside_count(self, key: str) -> int | None:
        return self.count

    def mark_reviewed(self, key: str, change_ids: tuple[str, ...], reviewed: tuple[str, ...] = ()) -> ReviewMarks:
        """S0254: every change asked is marked, except those in `refuse_marks` (told not marked); the reviewed ones are
        counted."""
        self.marks_asked.append(change_ids)
        self.reviewed_asked.append(reviewed)
        refused = tuple(c for c in change_ids if c in self.refuse_marks)
        return ReviewMarks((*reviewed, *(c for c in change_ids if c not in refused)), refused)


class ListRig(Rig):
    def __init__(self, tmp: Path) -> None:
        super().__init__(tmp, [])
        self.applies = FakeApplies()
        self.container.containers[K] = WorkspaceContainer(
            K, str(self.folder), self.floors, OpenedLedger(ROOT, "lineage-1"), applies=self.applies
        )
        self.container.agents = True


def agent_of(rig: ListRig) -> Agent:
    return Agent(create_app(lambda: rig.container, routers=()))


@pytest.fixture
def rig(tmp_path: Path) -> ListRig:
    return ListRig(tmp_path)
