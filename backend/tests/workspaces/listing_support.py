"""Helpers other test modules use, moved out of `tests.workspaces.test_listing` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from app.platform.engine import JournalFile
from app.platform.engine_jobs.recovery import Blocking, Journal, Report
from app.platform.engine_jobs.scheduler import Done, Outcome
from app.workspaces.format.manifest import LineageId

LIN_A = LineageId("0192f3a4-5b6c-7d8e-9f00-a1b2c3d4e5f6")


LIN_B = LineageId("0192f3a4-5b6c-7d8e-9f00-000000000000")


def journal(*, key: str | None = "cccccccccccccccc", lineage: str | None = None, readable: bool = True) -> Journal:
    files = (JournalFile("/elsewhere/main.beancount", "k1", created=False),)
    return Journal("/app/local/k/journal", "j1.open", readable, key, lineage, files)


def blocked_by(j: Journal) -> Outcome:
    return Done(Report(listed=True, blocking=(Blocking(j, "stopped"),)))
