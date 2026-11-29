"""The app-instance lock's Windows call over a fake Win32 API, on every OS (S0176, BL-0100;
`app.platform.adapters.windows_files.take_lock_now`; the real call runs on the Windows runner through
`test_instance_lock.py`).

Written from the row: "on Windows the lock is `LockFileEx` with `LOCKFILE_FAIL_IMMEDIATELY` on a file in the app
folder". Tried once, never waiting; held by another handle is "None" (already running), anything else raises (the
start refuses); every handle the call opened is closed except the one that holds the lock, which its closer closes.
"""

from __future__ import annotations

import ctypes
import errno
import struct
from pathlib import Path
from typing import Any

import pytest

from tests.platform.fake_win32 import windows_files

pytestmark = pytest.mark.cap("CAP-SHELL-OPEN")

LOCKFILE_EXCLUSIVE_LOCK, LOCKFILE_FAIL_IMMEDIATELY = 0x2, 0x1
OPEN_ALWAYS = 4
ERROR_LOCK_VIOLATION, ERROR_NOT_SUPPORTED = 33, 50
FILE_ATTRIBUTE_REPARSE_POINT = 0x400
LOCK = Path("C:/app-local-data/locks/instance.lock")


class FakeLockFile:
    """One file whose lock call answers `lock_error` (0: taken)."""

    def __init__(self, *, lock_error: int = 0, attributes: int = 0x20) -> None:
        self.lock_error = lock_error
        self.attributes = attributes
        self.error = 0
        self.opened: list[tuple[str, int, int]] = []
        self.locked: list[int] = []
        self.closed: list[int] = []

    def CreateFileW(self, path: str, access: int, share: int, sa: Any, disposition: int, flags: int, t: Any) -> int:
        self.opened.append((path, disposition, flags))
        return 9

    def GetInfo(self, h: int, cls: int, buf: Any, size: int) -> int:
        raw = struct.pack("<qqqqI", 0, 0, 0, 0, self.attributes)
        ctypes.memmove(buf, raw, len(raw))
        return 1

    def LockFileEx(self, h: int, flags: int, reserved: int, low: int, high: int, overlapped: Any) -> int:
        self.locked.append(flags)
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
    assert fake.locked == [LOCKFILE_EXCLUSIVE_LOCK | LOCKFILE_FAIL_IMMEDIATELY]
    [(_, disposition, _)] = fake.opened
    assert disposition == OPEN_ALWAYS  # made if missing: the first start of a new app folder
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
    fake = FakeLockFile(attributes=FILE_ATTRIBUTE_REPARSE_POINT)
    fake_errors.append(fake)
    with pytest.raises(OSError, match="link") as exc:
        windows_files().take_lock_now(fake, LOCK)
    assert exc.value.errno == errno.ELOOP
    assert fake.locked == []
    assert fake.closed == [9]
