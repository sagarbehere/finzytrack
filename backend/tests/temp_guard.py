"""A temp folder of the run's own, and a run that leaves anything in it fails (S0193, BL-0346).

The test runs left about 7,000 folders a day in the user's temp folder (a test that made one with `mkdtemp` and
never removed it). This plugin, wired by `tests/conftest.py`, makes one folder per run inside the temp folder the run
was started with (`ft-pytest-...`), points `TMPDIR` (and `TEMP` and `TMP` on Windows) at it before any test runs,
so every test, every xdist worker and every process a test starts makes its temp entries there. pytest's own
`tmp_path` folders stay where they were (`PYTEST_DEBUG_TEMPROOT` is set to the temp folder the run was started with,
unless it is set already): pytest keeps the newest three runs' folders and removes older ones itself, and removing a
run's whole `tmp_path` tree at its end would add seconds to every run (about 55,000 entries in the backend's). At the
end of the session the run's folder is listed: an entry other than pytest's own fails the run and is named. Then the
folder is removed, so a leak never reaches the shared temp folder, whether the run passed or not.

Only the xdist controller (or a run without workers) makes, checks and removes the folder; workers inherit it. The
check counts only entries in the run's own folder, so other programs and other runs writing to the shared temp
folder at the same time never fail it.

Limits: a process started with an environment that drops `TMPDIR` writes to the shared temp folder, unseen here; a
run killed before its end (SIGKILL, a power loss) leaves its one folder behind; an entry a test leaves inside its
`tmp_path` is pytest's to remove (with the run's folder three runs later), never reported.

`backend/tests/temp_guard.py` and `engine/tests/temp_guard.py` are the same file (`scripts/tests/test_temp_guard.py`).
"""

from __future__ import annotations

import contextlib
import os
import shutil
import stat
import sys
import tempfile
from pathlib import Path

import pytest

PREFIX = "ft-pytest-"
PYTESTS_OWN = "pytest-of-"
PYTEST_ROOT = "PYTEST_DEBUG_TEMPROOT"  # where pytest puts `pytest-of-<user>` (pytest's documented variable)
VARIABLES = ("TMPDIR", "TEMP", "TMP") if sys.platform == "win32" else ("TMPDIR",)
_RUN = pytest.StashKey[Path]()
_BEFORE = pytest.StashKey[dict[str, str | None]]()


def left_behind(run: Path) -> list[str]:
    """The entries in the run's folder that are not pytest's own, sorted."""
    return sorted(name for name in os.listdir(run) if not name.startswith(PYTESTS_OWN))


def remove(folder: Path) -> None:
    """Remove `folder` and everything in it, also what a test left read-only (links are removed, never followed).

    Only folders are made writable: removing an entry needs write permission on its folder, never on the entry, and a
    file's mode is its inode's, which a hard link shares with a file outside (S0193 round 1, F3). On Windows a
    read-only file cannot be removed, so its attribute is cleared there, only on a file with one link."""
    with contextlib.suppress(OSError):
        os.chmod(folder, stat.S_IRWXU)
    for root, dirs, files in os.walk(folder):  # top-down: a folder is made writable before it is listed
        for name in dirs:
            path = os.path.join(root, name)
            if not os.path.islink(path):
                with contextlib.suppress(OSError):
                    os.chmod(path, stat.S_IRWXU)
        if sys.platform == "win32":
            for name in files:
                path = os.path.join(root, name)
                with contextlib.suppress(OSError):
                    if os.lstat(path).st_nlink == 1 and not os.path.islink(path):
                        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    shutil.rmtree(folder, ignore_errors=True)


def pytest_configure(config: pytest.Config) -> None:
    if hasattr(config, "workerinput"):  # an xdist worker: the controller's folder is already in its environment
        return
    outer = tempfile.gettempdir()
    run = Path(tempfile.mkdtemp(prefix=PREFIX))
    config.stash[_RUN] = run
    config.stash[_BEFORE] = {name: os.environ.get(name) for name in (*VARIABLES, PYTEST_ROOT)}
    os.environ.setdefault(PYTEST_ROOT, outer)  # pytest's own folders stay where they were, with its retention
    for name in VARIABLES:
        os.environ[name] = str(run)
    tempfile.tempdir = None  # `tempfile` caches the folder it found first


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session: pytest.Session) -> None:
    run = session.config.stash.get(_RUN, None)
    if run is None:
        return
    left = left_behind(run)
    if not left:
        return
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    shown = ", ".join(left[:20]) + (f" and {len(left) - 20} more" if len(left) > 20 else "")
    message = f"BL-0346: the tests left {len(left)} entries in the run's temp folder (removed now): {shown}"
    if reporter is not None:
        reporter.write_line(message, red=True, bold=True)
    else:
        sys.stderr.write(message + "\n")
    if session.exitstatus == pytest.ExitCode.OK:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_unconfigure(config: pytest.Config) -> None:
    run = config.stash.get(_RUN, None)
    if run is None:
        return
    for name, value in config.stash[_BEFORE].items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value
    tempfile.tempdir = None
    remove(run)
