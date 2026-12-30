"""Helpers other test modules use, moved out of `tests.architecture.test_platform_selection` (S1063): a test module
never imports another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "ledger_engine"


# Every module of `fs/` except the port, the selection point, the package itself, the code the POSIX adapters share
# (`posix`, S0125: imported only by the adapters: `test_platform_selection.py`) and the pure path model of every OS
# (`pathmodel`, S0127) is an adapter (S0113 verifier V1: `fs/linux.py` or `fs/windows.py` is covered without editing
# this test).
NOT_ADAPTERS = frozenset({"__init__", "port", "this_os", "posix", "pathmodel"})


ADAPTERS = frozenset(f"ledger_engine.fs.{p.stem}" for p in (SRC / "fs").glob("*.py") if p.stem not in NOT_ADAPTERS)
