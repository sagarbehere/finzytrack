"""Helpers other test modules use, moved out of `tests.changes.test_apply_real_engine` (S1063): a test module never
imports another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import functools
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from app import main
from app.workspaces.applies import WorkspaceApplies
from tests.ops.operations_real_engine_support import call, started
from tests.workspaces.writes_end_to_end_support import recorded_mark


def marked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, root_bytes: Callable[[bytes], bytes] | None = None
) -> main.UserContainer:
    """`started` on a demo copy (its root file's bytes changed by `root_bytes`) that carries the test-copy mark."""
    books = tmp_path / "Demo"
    marks: dict[str, Any] = {}

    def mark(_key: str) -> Any:
        if "mark" not in marks:
            marks["mark"] = recorded_mark(books)
        return marks["mark"]

    monkeypatch.setattr(main, "WorkspaceApplies", functools.partial(WorkspaceApplies, mark=mark))
    return started(tmp_path, root_bytes)


def dinner(user: main.UserContainer, key: str, **over: Any) -> dict[str, Any]:
    names = [a.name for a in call(user, "accounts.list", key, {"limit": 1000}).envelope.data.items if a.declared]
    spend = next(n for n in names if n.startswith("Expenses:"))
    pay = next(n for n in names if n.startswith(("Assets:", "Liabilities:")))
    return {
        "date": "2026-11-20",
        "payee": "Corner Bistro",
        "narration": "Dinner",
        "postings": [{"account": spend, "amount": "45.00", "commodity": "USD"}, {"account": pay}],
        "reason": "the user asked to add last night's dinner",
        **over,
    }
