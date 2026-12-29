"""The app-instance lock (`app.platform.adapters.instance_lock`; S0176, BL-0100; ADR-0062 decision 3).

Written from the ADR and the row: the process that serves the API "takes an exclusive non-blocking app-instance lock
in `app_local_data_dir` ... and holds it for its life; the OS releases it when the process ends, a crash included. A
second process on the same app root exits at once with 'Finzytrack is already running.'" and "touches nothing".
Here the lock itself: another holder (this process or a real child) makes it "already running" and changes nothing
in the app folder; a holder that is killed does not block the next take; any other failure refuses with its own text,
never as "already running" and never as held (fail closed). Every folder is the test's own (INV-24).
"""

from __future__ import annotations

import errno
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.instance_lock import (
    ALREADY_RUNNING,
    AlreadyRunning,
    InstanceLock,
    InstanceLockRefusal,
    instance_lock_path,
    take_instance_lock,
)
from tests.clock_tick import wait_past_a_tick
from tests.tree_state import tree_state
from tests.windows_pending import POSIX_SUPERVISION

pytestmark = [
    pytest.mark.cap("CAP-SHELL-OPEN"),
    pytest.mark.needs_process_control,  # BL-0309: children the tests end themselves
]

HOLDER = Path(__file__).with_name("instance_holder.py")
DEADLINE = 15.0
HELD = frozenset({instance_lock_path(Path()).as_posix()})
"""The instance lock, which a snapshot on Windows cannot read while it is held (`tests.tree_state`, S0186)."""


@pytest.fixture
def app(tmp_path: Path) -> AppFolder:
    folder = tmp_path / "app-local-data"
    folder.mkdir(mode=0o700)
    return AppFolder.of(folder)


def held(outcome: InstanceLock | AlreadyRunning | InstanceLockRefusal) -> InstanceLock:
    assert isinstance(outcome, InstanceLock), outcome
    return outcome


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


@pytest.fixture
def holders() -> Iterator[list[Holder]]:
    made: list[Holder] = []
    yield made
    for h in made:
        h.kill()


def test_the_lock_is_one_file_in_the_app_folders_locks_folder(tmp_path: Path) -> None:
    assert instance_lock_path(tmp_path) == tmp_path / "locks" / "instance.lock"


def test_the_first_take_holds_the_lock_and_makes_its_folder_and_file(app: AppFolder) -> None:
    lock = held(take_instance_lock(app))
    try:
        assert instance_lock_path(app.path).is_file()
    finally:
        lock.release()


def test_a_second_take_while_held_is_already_running_and_changes_nothing(app: AppFolder) -> None:
    """The same process taking it twice is a second instance too (a second open of the file is another holder)."""
    lock = held(take_instance_lock(app))
    try:
        before = tree_state(app.path, held=HELD)
        assert isinstance(take_instance_lock(app), AlreadyRunning)
        assert tree_state(app.path, held=HELD) == before
    finally:
        lock.release()


def test_a_lock_held_by_another_process_is_already_running_and_changes_nothing(
    app: AppFolder, holders: list[Holder]
) -> None:
    holder = Holder(app.path)
    holders.append(holder)
    assert holder.said == "held"
    before = tree_state(app.path, held=HELD)
    assert isinstance(take_instance_lock(app), AlreadyRunning)
    assert tree_state(app.path, held=HELD) == before
    second = Holder(app.path)  # and a third process is refused the same way
    holders.append(second)
    assert second.said == "AlreadyRunning"
    assert tree_state(app.path, held=HELD) == before


def test_a_lock_whose_holder_was_killed_does_not_block_the_next_take(app: AppFolder, holders: list[Holder]) -> None:
    """ADR-0062: "the OS releases it when the process ends, a crash included"; the file stays, the lock goes."""
    holder = Holder(app.path)
    holders.append(holder)
    assert holder.said == "held"
    holder.kill()  # SIGKILL on POSIX, TerminateProcess on Windows: no cleanup of its own runs
    assert instance_lock_path(app.path).is_file()
    held(take_instance_lock(app)).release()


def test_a_released_lock_can_be_taken_again(app: AppFolder) -> None:
    held(take_instance_lock(app)).release()
    held(take_instance_lock(app)).release()


def test_a_child_started_while_the_lock_is_held_does_not_keep_it(app: AppFolder, holders: list[Holder]) -> None:
    """The holder's descriptor is never inherited (the engine and every other child of the sidecar): a child that
    inherits every inheritable descriptor outlives the holder's release, and the lock is free all the same."""
    lock = held(take_instance_lock(app))
    child = subprocess.Popen(  # this interpreter, sleeping until its stdin closes
        [sys.executable, "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE, close_fds=False
    )
    try:
        lock.release()
        holder = Holder(app.path)
        holders.append(holder)
        assert holder.said == "held"
    finally:
        child.kill()
        child.wait(DEADLINE)


def test_an_app_folder_replaced_since_the_start_is_refused_and_nothing_is_made_in_the_new_one(
    app: AppFolder,
) -> None:
    shutil.rmtree(app.path)
    wait_past_a_tick()
    app.path.mkdir(mode=0o700)
    outcome = take_instance_lock(app)
    assert isinstance(outcome, InstanceLockRefusal), outcome
    assert sorted(app.path.iterdir()) == []


def test_a_link_at_the_locks_name_is_refused_and_its_target_is_not_made(app: AppFolder, tmp_path: Path) -> None:
    if sys.platform == "win32":
        pytest.skip(POSIX_SUPERVISION)
    (app.path / "locks").mkdir()
    target = tmp_path / "elsewhere"
    instance_lock_path(app.path).symlink_to(target)
    before = tree_state(app.path)
    outcome = take_instance_lock(app)
    assert isinstance(outcome, InstanceLockRefusal), outcome
    assert not target.exists()
    assert tree_state(app.path) == before


@pytest.mark.parametrize("err", [errno.ENOLCK, errno.EOPNOTSUPP, errno.EIO, errno.EBADF])
def test_a_lock_call_that_fails_otherwise_refuses_with_its_answer_never_as_running_or_held(
    app: AppFolder, monkeypatch: pytest.MonkeyPatch, err: int
) -> None:
    """Fail closed: only "taken" lets the start go on, and only "held by another" is said as "already running"."""
    if sys.platform == "win32":
        pytest.skip(POSIX_SUPERVISION)
    import fcntl  # POSIX only

    def refuse(fd: int, op: int) -> None:
        raise OSError(err, os.strerror(err))

    monkeypatch.setattr(fcntl, "flock", refuse)
    outcome = take_instance_lock(app)
    assert isinstance(outcome, InstanceLockRefusal), outcome
    assert os.strerror(err) in outcome.text
    assert ALREADY_RUNNING not in outcome.text


def test_the_texts() -> None:
    assert ALREADY_RUNNING == "Finzytrack is already running."
    text = InstanceLockRefusal("Permission denied").text
    assert text.startswith("Finzytrack cannot start: it could not check whether it is already running")
    assert "(Permission denied)" in text
    assert "(" not in InstanceLockRefusal(None).text
