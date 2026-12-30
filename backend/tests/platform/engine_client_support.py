"""Helpers other test modules use, moved out of `tests.platform.test_engine_client` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


ENGINE_VENV = REPO / "engine" / ".venv"
