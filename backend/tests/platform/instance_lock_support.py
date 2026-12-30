"""Helpers other test modules use, moved out of `tests.platform.test_instance_lock` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from app.platform.adapters.instance_lock import (
    instance_lock_path,
)

HOLDER = Path(__file__).with_name("instance_holder.py")


DEADLINE = 15.0


HELD = frozenset({instance_lock_path(Path()).as_posix()})
"""The instance lock, which a snapshot on Windows cannot read while it is held (`tests.tree_state`, S0186)."""


class Holder:
    """A child process that holds the lock (`instance_holder.py`) until it is ended."""

    def __init__(self, folder: Path) -> None:
        self.proc = subprocess.Popen(  # noqa: S603 (this interpreter running a fixed test helper)
            [sys.executable, str(HOLDER), str(folder)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        assert self.proc.stdout is not None
        self.said = self.proc.stdout.readline().strip()
        pid = int(self.proc.stdout.readline())  # the process that took the lock: it waits on its stdin now
        self._end_holder = None if pid == self.proc.pid else end_on_windows(pid)

    def kill(self) -> None:
        """End the holder at once, as a crash would (no cleanup of its own runs), and wait until the process that took
        the lock is gone. On Windows that is the venv launcher's child (S0247), ended first and waited for by its own
        handle: killing only the launcher leaves the child to the launcher's kill-on-close job, which ends it after
        the launcher's handle is already signalled, so a take in between found the lock held (S0293: 3 of 3 CI runs
        with 4 workers)."""
        end, self._end_holder = self._end_holder, None
        if end is not None:
            end()
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait(DEADLINE)


def end_on_windows(pid: int) -> Callable[[], None]:
    """The call that ends the process `pid` (`TerminateProcess`) and waits until it is gone, through a handle opened
    now, while it is alive, so the pid cannot pass to another program first (`tests.platform.windows_procs`)."""
    if sys.platform != "win32":  # a child other than the one started is the Windows launcher's only
        raise AssertionError(pid)
    from tests.platform.windows_procs import Watched  # Windows only

    watched = Watched(pid)

    def end() -> None:
        try:
            watched.end()
            assert watched.gone(DEADLINE), f"the holder {pid} outlived TerminateProcess"
        finally:
            watched.close()

    return end
