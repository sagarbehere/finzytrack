"""A test id over `MAX_ID` characters fails the run at collection (S1511; `tests/node_id_guard.py`): on Windows pytest
could not set `PYTEST_CURRENT_TEST` for it (32,767 characters at most), so the test errored on the Windows runner
only. The engine's suite uses the same file (`engine/tests/test_node_id_guard.py`)."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from tests import node_id_guard

BACKEND = Path(__file__).resolve().parents[1]


def inner_run(tmp_path: Path, length: int, *extra: str) -> subprocess.CompletedProcess[str]:
    """pytest with only the guard as plugin, on one test file whose one parametrized id is `length` characters."""
    head = "test_inner.py::test_t["
    value = "v" * (length - len(head) - 1)
    (tmp_path / "pytest.ini").write_text("[pytest]\n")
    (tmp_path / "test_inner.py").write_text(
        textwrap.dedent(f"""
            import pytest

            @pytest.mark.parametrize("v", [{value!r}, "short"])
            def test_t(v):
                pass
            """)
    )
    env = {**os.environ, "PYTHONPATH": str(BACKEND)}
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-p",
        "tests.node_id_guard",
        "-p",
        "no:cacheprovider",
        "-c",
        str(tmp_path / "pytest.ini"),
        "--rootdir",
        str(tmp_path),
        str(tmp_path / "test_inner.py"),
        *extra,
    ]
    return subprocess.run(cmd, cwd=tmp_path, env=env, capture_output=True, text=True, check=False, timeout=120)  # noqa: S603


@pytest.mark.parametrize("workers", [(), ("-n", "2")], ids=["one-process", "xdist"])
def test_an_id_one_character_over_the_limit_fails_the_run_before_any_test(
    tmp_path: Path, workers: tuple[str, ...]
) -> None:
    done = inner_run(tmp_path, node_id_guard.MAX_ID + 1, *workers)
    out = done.stdout + done.stderr
    assert done.returncode == pytest.ExitCode.USAGE_ERROR, out
    assert f"({node_id_guard.MAX_ID + 1:,} characters)" in out
    assert "INTERNALERROR" not in out
    assert " passed" not in out


@pytest.mark.parametrize("workers", [(), ("-n", "2")], ids=["one-process", "xdist"])
def test_an_id_at_the_limit_runs(tmp_path: Path, workers: tuple[str, ...]) -> None:
    done = inner_run(tmp_path, node_id_guard.MAX_ID, *workers)
    assert done.returncode == pytest.ExitCode.OK, done.stdout + done.stderr
    assert "2 passed" in done.stdout


def test_the_limit_leaves_room_under_windows_cap() -> None:
    assert node_id_guard.MAX_ID + len(" (teardown)") < 32_767


def test_the_conftest_wires_the_guard(request: pytest.FixtureRequest) -> None:
    assert request.config.stash.get(node_id_guard.CHECKED, False)
    hook = request.config.pluginmanager.hook
    if request.config.pluginmanager.has_plugin("xdist"):
        impls = [impl.function for impl in hook.pytest_xdist_node_collection_finished.get_hookimpls()]
        assert node_id_guard.pytest_xdist_node_collection_finished in impls
