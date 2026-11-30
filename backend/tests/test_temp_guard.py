"""The run's own temp folder (S0193, BL-0346; `tests/temp_guard.py`): every test runs in it, a run that leaves an entry
there fails and names it, and the folder is removed at the end whether the run passed or not, so nothing reaches the
temp folder the run was started in. The engine's suite uses the same file (`engine/tests/test_temp_guard.py`)."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

import pytest

from tests import temp_guard

BACKEND = Path(__file__).resolve().parents[1]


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


def inner_run(tmp_path: Path, body: str, *extra: str) -> tuple[subprocess.CompletedProcess[str], Path]:
    """pytest with only the guard as plugin, on one test file, started in a temp folder of its own (`outer`)."""
    outer = tmp_path / "outer"
    outer.mkdir()
    (tmp_path / "pytest.ini").write_text("[pytest]\n")
    (tmp_path / "test_inner.py").write_text(textwrap.dedent(body))
    env = {**os.environ, "TMPDIR": str(outer), "PYTHONPATH": str(BACKEND)}
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-p",
        "tests.temp_guard",
        "-p",
        "no:cacheprovider",
        "-c",
        str(tmp_path / "pytest.ini"),
        "--rootdir",
        str(tmp_path),
        str(tmp_path / "test_inner.py"),
        *extra,
    ]
    done = subprocess.run(cmd, cwd=tmp_path, env=env, capture_output=True, text=True, check=False)  # noqa: S603
    return done, outer


CLEAN = """
    import tempfile
    def test_clean(tmp_path):
        (tmp_path / "x").write_text("x")
        with tempfile.TemporaryDirectory() as folder, open(folder + "/y", "w"):
            pass
"""


def test_a_clean_run_passes_and_leaves_nothing(tmp_path: Path) -> None:
    done, outer = inner_run(tmp_path, CLEAN)
    assert done.returncode == 0, done.stdout + done.stderr
    assert os.listdir(outer) == []


@pytest.mark.parametrize("workers", [[], ["-n", "2"]], ids=["one process", "xdist workers"])
def test_must_not_pass_a_run_that_leaves_an_entry(tmp_path: Path, workers: list[str]) -> None:
    leaks = """
        import os, stat, tempfile
        def test_folder():
            os.mkdir(tempfile.mkdtemp(prefix="left-folder-") + "/sub")
        def test_file():
            tempfile.NamedTemporaryFile(prefix="left-file-", delete=False).close()
        def test_read_only():
            folder = tempfile.mkdtemp(prefix="left-read-only-")
            open(folder + "/x", "w").close()
            os.chmod(folder, stat.S_IRUSR | stat.S_IXUSR)
    """
    done, outer = inner_run(tmp_path, textwrap.dedent(leaks) + textwrap.dedent(CLEAN), *workers)
    assert done.returncode == 1, done.stdout + done.stderr
    assert "BL-0346: the tests left 3 entries in the run's temp folder" in done.stdout
    for prefix in ("left-file-", "left-folder-", "left-read-only-"):
        assert prefix in done.stdout
    assert os.listdir(outer) == []  # removed, the read-only folder too


def test_a_failing_run_stays_failed_and_its_folder_is_removed(tmp_path: Path) -> None:
    done, outer = inner_run(tmp_path, "import tempfile\ndef test_x():\n    tempfile.mkdtemp()\n    assert False\n")
    assert done.returncode == 1
    assert "BL-0346" in done.stdout
    assert os.listdir(outer) == []


def test_only_pytests_own_folders_are_not_a_tests_entry(tmp_path: Path) -> None:  # verifier F5
    for name in ("pytest-of-x", "pytest-ofx", "a-pytest-of-x", "left"):
        (tmp_path / name).mkdir()
    assert temp_guard.left_behind(tmp_path) == ["a-pytest-of-x", "left", "pytest-ofx"]


def test_the_removal_never_changes_a_file_outside_through_a_hard_link(tmp_path: Path) -> None:  # verifier F3
    outside = tmp_path / "outside"
    outside.mkdir()
    kept = outside / "data.txt"
    kept.write_text("keep")
    os.chmod(kept, 0o444)
    mode = os.stat(kept).st_mode
    run = tmp_path / "run"
    (run / "read-only").mkdir(parents=True)
    os.link(kept, run / "hard")
    os.link(kept, run / "read-only" / "hard")
    os.symlink(outside, run / "link")
    os.chmod(run / "read-only", 0o500)
    try:
        temp_guard.remove(run)
        if sys.platform != "win32":  # Windows: a read-only file with a second link stays (its attribute is shared)
            assert not run.exists()
        assert os.stat(kept).st_mode == mode
        assert os.listdir(outside) == ["data.txt"]
    finally:
        os.chmod(kept, 0o644)
