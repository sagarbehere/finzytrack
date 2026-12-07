"""The real activity trail of this OS with one fault in it, for the tests of what the app does when the trail fails
(S0247; `app.platform.adapters.trail_files`). The trail has a POSIX form (`FileCalls`) and a Windows form (`WinCalls`,
S0246); a test that hooked only `FileCalls` ran the unhooked Windows form on the Windows runner and saw no fault.
These helpers hook the form this OS runs, so the same test checks the same rule on both.

- `unreadable(path)`: a folder or a file that cannot be opened while the block runs. On macOS and Linux its permission
  bits are taken away; on Windows (where `chmod` sets only the read-only attribute) it is held open sharing nothing,
  as another program holding it does: every open of it for reading is refused (a sharing violation, `EBUSY`).
- `trail_with(app, before_open=..., write=..., folder_sync=...)`: `before_open(name)` runs before the trail opens a
  folder by `name` (it raises to fail that open); `write(real, handle, data)` writes a record's bytes in place of the
  real write; `folder_sync()` runs before each sync of a folder (it raises to fail that sync: on POSIX the `fsync` of a
  folder's descriptor, on Windows the folder opened again for its flush; S0258, the Windows runner's red job of
  S0254's test, which hooked only `FileCalls.sync`).
"""

from __future__ import annotations

import dataclasses
import os
import stat
import sys
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.trail_files import FileCalls, TrailFiles

GENERIC_READ = 0x80000000
OPEN_EXISTING = 3
FILE_FLAG_BACKUP_SEMANTICS = 0x02000000  # needed to open a folder; also opens a file
SHARE_NOTHING = 0

type Write = Callable[[Callable[[int, Any], int], int, Any], int]


@contextmanager
def unreadable(path: Path) -> Generator[None]:
    """`path` cannot be opened for reading while the block runs (the module's docstring); restored after it."""
    if sys.platform == "win32":
        import _winapi  # Windows only

        h = _winapi.CreateFile(str(path), GENERIC_READ, SHARE_NOTHING, 0, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, 0)
        try:
            yield
        finally:
            _winapi.CloseHandle(h)
        return
    mode = stat.S_IMODE(path.stat().st_mode)
    path.chmod(0)
    try:
        yield
    finally:
        path.chmod(mode)


def trail_with(
    app: AppFolder,
    *,
    before_open: Callable[[str], None] | None = None,
    write: Write | None = None,
    folder_sync: Callable[[], None] | None = None,
) -> TrailFiles:
    """This OS's trail over `app` with the hooks (the module's docstring). On POSIX `before_open` sees every open by
    name (folders and records alike); on Windows it sees the folder opens."""

    def seen(name: str) -> None:
        if before_open is not None:
            before_open(name)

    if sys.platform == "win32":
        from app.platform.adapters.trail_files import real_win_calls  # Windows only

        real = real_win_calls()

        def open_dir(root: int, name: str) -> int:
            seen(name)
            return real.open_dir(root, name)

        hooked = dataclasses.replace(real, open_dir=open_dir)
        if write is not None:
            hook = write

            def write_win(handle: int, data: bytes) -> int:
                return hook(real.write, handle, data)

            hooked = dataclasses.replace(hooked, write=write_win)
        if folder_sync is not None:
            before_sync = folder_sync

            def reopen_for_flush(h: int) -> int:  # the Windows form's folder sync opens the folder again first
                before_sync()
                return real.reopen_for_flush(h)

            hooked = dataclasses.replace(hooked, reopen_for_flush=reopen_for_flush)
        return TrailFiles(app, windows=hooked)

    plain = FileCalls()

    def open_(name: str, flags: int, mode: int = 0o777, *, dir_fd: int) -> int:
        seen(name)
        return plain.open(name, flags, mode, dir_fd=dir_fd)

    calls = dataclasses.replace(plain, open=open_)
    if write is not None:
        hook = write

        def write_posix(fd: int, view: memoryview) -> int:
            return hook(os.write, fd, view)

        calls = dataclasses.replace(calls, write=write_posix)
    if folder_sync is not None:
        before_sync = folder_sync

        def sync(fd: int) -> None:
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                before_sync()
            plain.sync(fd)

        calls = dataclasses.replace(calls, sync=sync)
    return TrailFiles(app, calls)
