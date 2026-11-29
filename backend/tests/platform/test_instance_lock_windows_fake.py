"""The app-instance lock's Windows call over a fake Win32 API, on every OS (S0176, BL-0100;
`app.platform.adapters.windows_files.take_lock_now`; the real call runs on the Windows runner through
`test_instance_lock.py`).

Written from the row: "on Windows the lock is `LockFileEx` with `LOCKFILE_FAIL_IMMEDIATELY` on a file in the app
folder". Tried once, never waiting; held by another handle is "None" (already running), anything else raises (the
start refuses); every handle the call opened is closed except the one that holds the lock, which its closer closes.
The fake records the sharing mode, the flags and the lock's range, and models a link at the name (S0176 verifier F1);
`_take_windows` (the folder's identity check, then the try) runs here with the platform read as `win32` and
`windows_files` replaced.
"""

from __future__ import annotations

import ctypes
import errno
import os
import struct
import sys
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from app.platform import adapters
from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.instance_lock import AlreadyRunning, InstanceLock, InstanceLockRefusal, take_instance_lock
from tests.platform.fake_win32 import windows_files

pytestmark = pytest.mark.cap("CAP-SHELL-OPEN")

LOCKFILE_EXCLUSIVE_LOCK, LOCKFILE_FAIL_IMMEDIATELY = 0x2, 0x1
OPEN_ALWAYS = 4
ERROR_LOCK_VIOLATION, ERROR_NOT_SUPPORTED = 33, 50
FILE_ATTRIBUTE_REPARSE_POINT, FILE_ATTRIBUTE_ARCHIVE = 0x400, 0x20
FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
GENERIC_READ, GENERIC_WRITE = 0x80000000, 0x40000000
FILE_SHARE_READ_WRITE = 0x3  # no FILE_SHARE_DELETE: the lock file cannot be removed or renamed while held
WHOLE_FILE = 0xFFFFFFFF
LOCK = Path("C:/app-local-data/locks/instance.lock")


class FakeLockFile:
    """One file whose lock call answers `lock_error` (0: taken). With `link`, a link (a reparse point) stands at the
    name: opened with `FILE_FLAG_OPEN_REPARSE_POINT` the handle is the link's, whose attributes say so; opened without
    it, Windows follows the link and the handle is its target's, an ordinary file."""

    def __init__(self, *, lock_error: int = 0, link: bool = False) -> None:
        self.lock_error = lock_error
        self.link = link
        self.error = 0
        self.opened: list[tuple[str, int, int, int, int]] = []
        self.locked: list[tuple[int, int, int, int]] = []
        self.closed: list[int] = []

    def CreateFileW(self, path: str, access: int, share: int, sa: Any, disposition: int, flags: int, t: Any) -> int:
        self.opened.append((path, access, share, disposition, flags))
        return 9

    def GetInfo(self, h: int, cls: int, buf: Any, size: int) -> int:
        [(_, _, _, _, flags)] = self.opened
        own = self.link and flags & FILE_FLAG_OPEN_REPARSE_POINT
        raw = struct.pack("<qqqqI", 0, 0, 0, 0, FILE_ATTRIBUTE_REPARSE_POINT if own else FILE_ATTRIBUTE_ARCHIVE)
        ctypes.memmove(buf, raw, len(raw))
        return 1

    def LockFileEx(self, h: int, flags: int, reserved: int, low: int, high: int, overlapped: Any) -> int:
        self.locked.append((flags, reserved, low, high))
        if self.lock_error:
            self.error = self.lock_error
            return 0
        return 1

    def CloseHandle(self, h: int) -> int:
        self.closed.append(h)
        return 1


@pytest.fixture
def fake_errors(monkeypatch: pytest.MonkeyPatch) -> list[FakeLockFile]:
    current: list[FakeLockFile] = []
    monkeypatch.setattr(ctypes, "get_last_error", lambda: current[-1].error if current else 0, raising=False)

    def format_error(code: int) -> str:
        return f"error {code}"

    monkeypatch.setattr(ctypes, "FormatError", format_error, raising=False)
    return current


def test_a_free_lock_is_taken_once_without_waiting_and_held_until_its_closer_runs(
    fake_errors: list[FakeLockFile],
) -> None:
    fake = FakeLockFile()
    fake_errors.append(fake)
    close = windows_files().take_lock_now(fake, LOCK)
    assert close is not None
    # exclusive, never waiting, over the whole file (the range the engine lock takes)
    assert fake.locked == [(LOCKFILE_EXCLUSIVE_LOCK | LOCKFILE_FAIL_IMMEDIATELY, 0, WHOLE_FILE, WHOLE_FILE)]
    # made if missing (the first start of a new app folder), sharing no deletion, never through a link at its name
    assert fake.opened == [
        (str(LOCK), GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ_WRITE, OPEN_ALWAYS, FILE_FLAG_OPEN_REPARSE_POINT)
    ]
    assert fake.closed == []
    close()
    assert fake.closed == [9]


def test_a_lock_held_by_another_handle_is_none_and_the_handle_is_closed(fake_errors: list[FakeLockFile]) -> None:
    fake = FakeLockFile(lock_error=ERROR_LOCK_VIOLATION)
    fake_errors.append(fake)
    assert windows_files().take_lock_now(fake, LOCK) is None
    assert fake.closed == [9]


def test_any_other_lock_failure_raises_never_none_and_the_handle_is_closed(fake_errors: list[FakeLockFile]) -> None:
    fake = FakeLockFile(lock_error=ERROR_NOT_SUPPORTED)
    fake_errors.append(fake)
    with pytest.raises(OSError, match="LockFileEx"):
        windows_files().take_lock_now(fake, LOCK)
    assert fake.closed == [9]


def test_a_link_at_the_locks_name_raises_and_is_not_locked(fake_errors: list[FakeLockFile]) -> None:
    fake = FakeLockFile(link=True)
    fake_errors.append(fake)
    with pytest.raises(OSError, match="link") as exc:
        windows_files().take_lock_now(fake, LOCK)
    assert exc.value.errno == errno.ELOOP
    assert fake.locked == []
    assert fake.closed == [9]


class FakeWindowsFiles:
    """`windows_files` as `instance_lock._take_windows` uses it: the app folder held with an identity, and the lock's
    try answering `held` (a closer, None, or an `OSError` to raise)."""

    def __init__(self, identity: tuple[int, int, int], held: Callable[[], None] | OSError | None) -> None:
        self._identity = identity
        self._held = held
        self.tried: list[Path] = []

    @contextmanager
    def open_folder(self, path: Path) -> Generator[tuple[object, int]]:
        yield object(), 7

    def identity(self, api: object, h: int) -> tuple[int, int, int]:
        return self._identity

    def take_lock_now(self, api: object, lock: Path) -> Callable[[], None] | None:
        self.tried.append(lock)
        if isinstance(self._held, OSError):
            raise self._held
        return self._held


START = (1, 2, 3)
"""The app folder's identity as the start recorded it (volume serial, file ID, file ID again)."""


def take_as_on_windows(
    monkeypatch: pytest.MonkeyPatch, folder: Path, fake: FakeWindowsFiles
) -> InstanceLock | AlreadyRunning | InstanceLockRefusal:
    """`take_instance_lock` with `sys.platform` read as `win32` and `windows_files` replaced by `fake`."""
    monkeypatch.setitem(sys.modules, "app.platform.adapters.windows_files", fake)
    monkeypatch.setattr(adapters, "windows_files", fake, raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    return take_instance_lock(AppFolder(folder, *START))


def test_on_windows_an_app_folder_replaced_since_the_start_is_refused_and_the_lock_is_not_tried(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeWindowsFiles((1, 2, 4), held=lambda: None)
    outcome = take_as_on_windows(monkeypatch, tmp_path, fake)
    monkeypatch.undo()
    assert isinstance(outcome, InstanceLockRefusal), outcome
    assert outcome.answer == os.strerror(errno.ESTALE)
    assert fake.tried == []
    assert sorted(tmp_path.iterdir()) == []  # not even the locks folder


def test_on_windows_the_lock_is_tried_in_the_locks_folder_of_the_same_app_folder(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    released: list[bool] = []
    fake = FakeWindowsFiles(START, held=lambda: released.append(True))
    outcome = take_as_on_windows(monkeypatch, tmp_path, fake)
    monkeypatch.undo()
    assert isinstance(outcome, InstanceLock), outcome
    assert fake.tried == [tmp_path / "locks" / "instance.lock"]
    assert (tmp_path / "locks").is_dir()
    outcome.release()
    assert released == [True]


def test_on_windows_a_lock_held_elsewhere_is_already_running_and_a_failed_try_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    held = take_as_on_windows(monkeypatch, tmp_path, FakeWindowsFiles(START, held=None))
    failed = take_as_on_windows(monkeypatch, tmp_path, FakeWindowsFiles(START, held=OSError(errno.EIO, "io")))
    monkeypatch.undo()
    assert isinstance(held, AlreadyRunning), held
    assert isinstance(failed, InstanceLockRefusal), failed
    assert failed.answer == os.strerror(errno.EIO)
