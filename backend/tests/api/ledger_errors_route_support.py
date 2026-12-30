"""Helpers other test modules use, moved out of `tests.api.test_ledger_errors_route` (S1063): a test module never
imports another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.workspaces.access import Access


class Everyone:
    def registered(self, key: str) -> bool:
        return True


@dataclass
class Gate:
    """The gate's answer, changeable while a request runs (a switch under way)."""

    outcome: Access
    asked: list[str] = field(default_factory=lambda: [])

    def access(self, key: str) -> Access:
        self.asked.append(key)
        return self.outcome
