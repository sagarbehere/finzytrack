"""Helpers other test modules use, moved out of `tests.ops.test_dispatcher` (S1063): a test module never imports another
(`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations


class Everyone:
    def registered(self, key: str) -> bool:
        return True
