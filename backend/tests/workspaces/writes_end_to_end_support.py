"""Helpers other test modules use, moved out of `tests.workspaces.test_writes_end_to_end` (S1063): a test module never
imports another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from app.platform.adapters.engine_client import (
    bootstrap_argv,
    engine_env,
    venv_site,
)
from app.workspaces.writes import CopyMark

REPO = Path(__file__).resolve().parents[3]


ENGINE = REPO / "engine"


ENGINE_VENV = ENGINE / ".venv"


def python() -> Path:
    found = ENGINE_VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not found.exists():
        pytest.fail("engine/.venv is missing: run `uv sync --locked` in engine/ (the engine tests need it)")
    return found


def recorded_mark(folder: Path) -> CopyMark:
    """The test-copy mark as the copy job will record it when it makes the folder (BL-0267, M3): its real path and its
    identity, read by the engine's own file-system port (the journal's folder identity, S0089), in the engine's
    interpreter (the sidecar never imports the engine)."""
    path = os.path.realpath(folder)
    code = (
        "import json, sys; from ledger_engine.fs.this_os import for_this_os, pin_placeholder_mode; "
        # Windows: pinned as an engine's start does (ADR-0070); not an `assert`, which `-O` strips
        "pin_placeholder_mode() or sys.exit('the placeholder mode could not be pinned'); "
        "m = for_this_os().open_dir(sys.argv[-1]).mark(); "
        "print(json.dumps([m.volume, m.fs_type, m.born]))"
    )
    out = subprocess.run(  # noqa: S603 (fixed argv: the engine's interpreter under the sidecar's bootstrap)
        [*bootstrap_argv(python(), venv_site(ENGINE_VENV), code), path],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
        env=engine_env(os.environ),
    )
    volume, fs_type, born = json.loads(out.stdout)
    return CopyMark(path, volume, fs_type, born)
