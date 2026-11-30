"""The run's own temp folder (S0193, BL-0346; `tests/temp_guard.py`, the same file as the backend's, whose tests run
the guard itself: `backend/tests/test_temp_guard.py`). Here: the engine's suite runs in it and wires every hook."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

from tests import temp_guard


def test_this_run_has_its_own_temp_folder(tmp_path: Path) -> None:
    run = Path(tempfile.gettempdir())
    assert run.name.startswith(temp_guard.PREFIX)
    assert os.environ["TMPDIR"] == str(run)
    assert not tmp_path.resolve().is_relative_to(run.resolve())  # pytest keeps its own folders, with its retention


def test_the_conftest_wires_every_hook(request: pytest.FixtureRequest) -> None:
    hook = request.config.pluginmanager.hook
    for name in ("pytest_configure", "pytest_sessionfinish", "pytest_unconfigure"):
        impls = [impl.function for impl in getattr(hook, name).get_hookimpls()]
        assert getattr(temp_guard, name) in impls, name
