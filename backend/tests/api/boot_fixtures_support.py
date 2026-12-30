"""Helpers other test modules use, moved out of `tests.api.test_boot_fixtures` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from typing import Any

CONFIRM_ID = "<confirm id>"


def masked(value: Any) -> Any:
    """`value` with every offer's `confirm` id replaced by `CONFIRM_ID` (`test_boot_fixtures.py`'s docstring)."""
    if isinstance(value, dict):
        return {k: CONFIRM_ID if k == "confirm" else masked(v) for k, v in value.items()}  # pyright: ignore[reportUnknownVariableType]
    if isinstance(value, list):
        return [masked(v) for v in value]  # pyright: ignore[reportUnknownVariableType]
    return value
