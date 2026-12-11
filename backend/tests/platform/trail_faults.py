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
- `trail_logged(app, before=...)`: this OS's trail with each call that makes, lists, writes, removes or syncs an entry
  logged as one step, in the same words on both forms (S0283, BL-0491), so a test of the order of those calls or of a
  failure at one of them runs on every OS: `make <name>` (a folder made), `open <name>` (a folder opened by its name;
  on Windows also a record or marker opened to read it, which the POSIX form reads outside its calls), `list
  <folder>`, `create <name>`, `write <name>`, `link <name>`, `rename <name>`, `remove <name>`, `sync <name>` (a
  folder's or a file's sync; `app` is the app folder). Not logged: holding the app folder, the share check, reading
  bytes or attributes, and closing. `before(step)` runs before the call and may raise to fail it (the step is logged
  first). `windows=` runs the Windows form over the given calls on any OS (a model of them, as
  `test_trail_windows_fake.py`'s); on Windows the real calls are the default.
- `folder_link(at, target)`: a link to a folder that the trail must never enter: a symbolic link on macOS and Linux,
  a junction on Windows (symbolic links need a privilege there; junctions do not, S0246).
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
from app.platform.adapters.trail_files import FileCalls, TrailFiles, WinCalls, real_win_calls

GENERIC_READ = 0x80000000
OPEN_EXISTING = 3
FILE_FLAG_BACKUP_SEMANTICS = 0x02000000  # needed to open a folder; also opens a file
SHARE_NOTHING = 0

type Step = Callable[[str], None]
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


def folder_link(at: Path, target: Path) -> None:
    """A link at `at` to the folder `target` (the module's docstring)."""
    if sys.platform == "win32":
        import _winapi  # Windows only

        _winapi.CreateJunction(str(target), str(at))
        return
    at.symlink_to(target)


def trail_logged(
    app: AppFolder, *, before: Step | None = None, windows: WinCalls | None = None
) -> tuple[TrailFiles, list[str]]:
    """This OS's trail over `app` and the log of its calls (the module's docstring)."""
    log: list[str] = []
    names: dict[int, str] = {}  # a handle or descriptor: the name it was opened by

    def step(what: str) -> None:
        log.append(what)
        if before is not None:
            before(what)

    if windows is not None:
        return TrailFiles(app, windows=_logged_win(windows, step, names)), log
    if sys.platform == "win32":
        return TrailFiles(app, windows=_logged_win(real_win_calls(), step, names)), log
    return TrailFiles(app, _logged_posix(step, names)), log


def _logged_posix(step: Step, names: dict[int, str]) -> FileCalls:
    real = FileCalls()

    def mkdir(name: str, mode: int, *, dir_fd: int) -> None:
        step(f"make {name}")
        real.mkdir(name, mode, dir_fd=dir_fd)

    def open_(name: str, flags: int, mode: int = 0o777, *, dir_fd: int) -> int:
        step(f"create {name}" if flags & os.O_CREAT else f"open {name}")
        fd = real.open(name, flags, mode, dir_fd=dir_fd)
        names[fd] = name
        return fd

    def write(fd: int, data: memoryview) -> int:
        step(f"write {names.get(fd, '?')}")
        return real.write(fd, data)

    def sync(fd: int) -> None:
        step(f"sync {names.get(fd, 'app')}")
        real.sync(fd)

    def listdir(fd: int) -> list[str]:
        step(f"list {names.get(fd, 'app')}")
        return real.listdir(fd)

    def link(src: str, dst: str, **kw: Any) -> None:
        step(f"link {dst}")
        real.link(src, dst, **kw)

    def unlink(name: str, **kw: Any) -> None:
        step(f"remove {name}")
        real.unlink(name, **kw)

    def rename(src: str, dst: str, **kw: Any) -> None:
        step(f"rename {src}")
        real.rename(src, dst, **kw)

    return FileCalls(
        mkdir=mkdir, open=open_, write=write, sync=sync, unlink=unlink, listdir=listdir, link=link, rename=rename
    )


def _logged_win(real: WinCalls, step: Step, names: dict[int, str]) -> WinCalls:
    flushing: set[int] = set()  # a folder's handle opened again for its flush (the Windows form's folder sync)

    def hold_app(folder: AppFolder) -> int:
        h = real.hold_app(folder)
        names[h] = "app"
        return h

    def make_dir(root: int, name: str) -> None:
        step(f"make {name}")
        real.make_dir(root, name)

    def opened(call: Callable[[int, str], int]) -> Callable[[int, str], int]:
        def open_(root: int, name: str) -> int:
            step(f"open {name}")
            h = call(root, name)
            names[h] = name
            return h

        return open_

    def list_names(h: int) -> list[str]:
        step(f"list {names.get(h, '?')}")
        return real.list_names(h)

    def create_new(root: int, name: str) -> int:
        step(f"create {name}")
        h = real.create_new(root, name)
        names[h] = name
        return h

    def write(h: int, data: bytes) -> int:
        step(f"write {names.get(h, '?')}")
        return real.write(h, data)

    def flush(h: int) -> None:
        if h not in flushing:  # a file's flush; a folder's is logged at its reopening, before any effect
            step(f"sync {names.get(h, '?')}")
        real.flush(h)

    def rename(h: int, name: str, folder: int) -> None:
        step(f"rename {names.get(h, '?')}")
        real.rename(h, name, folder)

    def remove(root: int, name: str) -> None:
        step(f"remove {name}")
        real.remove(root, name)

    def reopen_for_flush(h: int) -> int:
        step(f"sync {names.get(h, '?')}")
        again = real.reopen_for_flush(h)
        flushing.add(again)
        return again

    def close(h: int) -> None:
        flushing.discard(h)
        names.pop(h, None)
        real.close(h)

    return dataclasses.replace(
        real,
        hold_app=hold_app,
        make_dir=make_dir,
        open_dir=opened(real.open_dir),
        list_names=list_names,
        open_read=opened(real.open_read),
        open_attributes=opened(real.open_attributes),
        open_delete=opened(real.open_delete),
        create_new=create_new,
        write=write,
        flush=flush,
        rename=rename,
        remove=remove,
        reopen_for_flush=reopen_for_flush,
        close=close,
    )
