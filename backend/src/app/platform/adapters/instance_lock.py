"""The app-instance lock (S0176, BL-0100; ADR-0062 decision 3; engine-jobs §9.2): one Finzytrack per app folder.

Owner, 2026-10-27: "no two instances of Finzytrack should be running at the same time". The process that serves the
API (the main sidecar, desktop and headless alike) takes `app_local_data/locks/instance.lock` exclusively and without
waiting, right after the start made the app folder and before anything else reads or writes there (the log, the
engine lock, recover-all, the registry), and holds it for its life. The OS lets go of it when the process ends, a
kill or a crash included, so a lock left by a dead process never blocks the next start. The file is never deleted
(deleting it would let a second process lock a new file while the first holds the old one).

`take_instance_lock` answers one of three outcomes:
- `InstanceLock`: held; `release()` at the end of the start (the process's end releases it anyway);
- `AlreadyRunning`: another process holds it (`ALREADY_RUNNING`, the text the sidecar exits with). Nothing is made
  or changed: the `locks/` folder and the file exist already, since the holder made them, and opening the file for
  the lock writes nothing;
- `InstanceLockRefusal`: anything else (the app folder replaced since the start, a link at the lock's name, a file
  system that cannot lock, an I/O error). Fail closed (INV-22's spirit): the start stops with its own text and the
  system's answer, never as "already running" and never by running without the lock.

POSIX: `flock(LOCK_EX | LOCK_NB)` on the file opened through a descriptor of the app folder that is still the object
of the start (`AppFolder.open`, S0102), never through a link at its name (`O_NOFOLLOW`), never inherited by a child
(`O_CLOEXEC`), so the engine of a killed sidecar does not keep it. A second open of the file is another holder even
in the same process (`flock` belongs to the open file, not to the process). Windows: `LockFileEx` with
`LOCKFILE_FAIL_IMMEDIATELY` over the whole file, on a handle that is not inherited, with the app folder held and its
identity checked (`windows_files.take_lock_now`, as the engine-lock wait does).

**Limits.** The lock covers one app folder: a second installation, a different `--app-root` or another OS account has
its own and is not seen (ADR-0062 decision 4: unsupported). A `locks/` folder replaced by a link inside the app folder
is followed, as the engine lock follows it (only a process writing inside the app's own folder can do that).
"""

from __future__ import annotations

import contextlib
import errno
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.engine_lock import LOCKS_FOLDER
from app.platform.engine import AppFolderChangedError

INSTANCE_LOCK_FILE: Final = "instance.lock"
ALREADY_RUNNING: Final = "Finzytrack is already running."
"""What a second process on the same app folder exits with (ADR-0062 decision 3; `msg:start.already_running`)."""


def instance_lock_path(app_local_data: Path) -> Path:
    return app_local_data / LOCKS_FOLDER / INSTANCE_LOCK_FILE


@dataclass(frozen=True, slots=True)
class AlreadyRunning:
    """Another process holds the lock."""

    @property
    def text(self) -> str:
        return ALREADY_RUNNING


@dataclass(frozen=True, slots=True)
class InstanceLockRefusal:
    """The lock could be neither taken nor found held. `answer`: the system's message, when it gave one."""

    answer: str | None

    @property
    def text(self) -> str:
        return refusal_text(self.answer)


def refusal_text(answer: str | None) -> str:
    """`msg:start.instance_lock`: the start stops (the shell shows it: BL-0095)."""
    said = f" ({answer})" if answer else ""
    return (
        f"Finzytrack cannot start: it could not check whether it is already running{said}. Open Finzytrack again; "
        "if this keeps happening, copy the diagnostics and report a problem."
    )


class InstanceLock:
    """The held lock: an open descriptor (POSIX) or handle (Windows) that holds it until `release` or the process's
    end."""

    __slots__ = ("_close",)

    def __init__(self, close: Callable[[], None]) -> None:
        self._close: Callable[[], None] | None = close

    def release(self) -> None:
        """Let go of the lock (closing the file); a second call does nothing."""
        close, self._close = self._close, None
        if close is not None:
            close()


type Outcome = InstanceLock | AlreadyRunning | InstanceLockRefusal


def take_instance_lock(folder: AppFolder) -> Outcome:
    """Take the app-instance lock in `folder` without waiting (see the module's docstring for the three outcomes)."""
    if sys.platform == "win32":
        return _take_windows(folder)
    import fcntl  # POSIX only

    try:
        dfd = folder.open()
    except AppFolderChangedError as e:
        return InstanceLockRefusal(_answer(e))
    try:
        with contextlib.suppress(FileExistsError):
            os.mkdir(LOCKS_FOLDER, 0o700, dir_fd=dfd)
        fd = os.open(
            f"{LOCKS_FOLDER}/{INSTANCE_LOCK_FILE}",
            os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW,
            0o600,
            dir_fd=dfd,
        )
    except OSError as e:
        return InstanceLockRefusal(_answer(e))
    finally:
        os.close(dfd)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:  # EWOULDBLOCK: another open file holds it
        os.close(fd)
        return AlreadyRunning()
    except OSError as e:
        os.close(fd)
        return InstanceLockRefusal(_answer(e))
    return InstanceLock(lambda: os.close(fd))


def _take_windows(folder: AppFolder) -> Outcome:
    """`take_instance_lock` on Windows: the app folder held and its identity checked, as the engine-lock wait does
    (`engine_lock._wait_windows`), then the lock tried once."""
    if sys.platform != "win32":  # called on Windows only; the statement lets pyright read the rest for Windows
        raise NotImplementedError
    from app.platform.adapters import windows_files  # Windows only

    try:
        with windows_files.open_folder(folder.path) as (api, h):
            now = AppFolder(folder.path, *windows_files.identity(api, h))
            if now.identity != folder.identity:
                return InstanceLockRefusal(os.strerror(errno.ESTALE))
            with contextlib.suppress(FileExistsError):
                os.mkdir(folder.path / LOCKS_FOLDER)
            held = windows_files.take_lock_now(api, instance_lock_path(folder.path))
    except OSError as e:
        return InstanceLockRefusal(_answer(e))
    if held is None:
        return AlreadyRunning()
    return InstanceLock(held)


def _answer(e: OSError) -> str | None:
    if e.errno is not None:
        return os.strerror(e.errno)
    return e.strerror or None
