"""The app-level files' read and whole-file replace in the app folder (ARCHITECTURE.md §2.5: "App-level files
(`workspaces.json`, `settings.yaml`, `.app.json`) are written under one app-level lock with atomic replace"; S0182,
BL-0337). The first user is the workspace registry (`app.workspaces.registry`).

**The replace** (`replace_app_file`), POSIX, every step through a descriptor of the app folder that is still the
object the start made durable (`AppFolder.open`, S0102; a folder removed or replaced since gets nothing):
1. a leftover temporary `<name>.part` (a crash's) is removed, never opened, so a link or a second hard link at that
   name is never written through;
2. the temporary is made new (`O_CREAT | O_EXCL | O_NOFOLLOW`, mode 0600: the registry holds the user's paths,
   INV-23), the bytes written whole, the file synced (`app_folder.full_sync`: `F_FULLFSYNC` on macOS, `fsync` where
   the volume refuses it) and closed;
3. renamed over `<name>` (one `rename`: the name holds the old file or the new one at every moment, on a crash
   too; a link at `<name>` is replaced itself, never followed);
4. the folder synced, so the rename survives a power loss.
A failure before step 3 has taken place removes the temporary (best effort) and raises `ReplaceFailedError` with
`replaced=False`: the old bytes are untouched. A failure of step 4 raises it with `replaced=True`: the new file is in
place now, but whether it survives a power loss is not known. A folder at `<name>` refuses the rename (step 3).

The calls go through `Calls` so the crash sweep in `tests/platform/test_app_files.py` can stop the writer after any
of them. **Not reused:** the engine's file system port and its fake (`ledger_engine.fs`), since the sidecar never
imports the engine (ADR-0054).

**Who else writes here.** Nobody: one Finzytrack per app folder (ADR-0062: the instance lock refuses a second
process before it reads or writes here), and inside the process the caller holds its own lock around each read,
change and replace. A hand edit of the file while the app runs is not supported: the next change replaces it.

**The read** (`read_app_file`): at most `most` bytes of `<name>`, never through a link (`O_NOFOLLOW`), never waiting
on a FIFO (`O_NONBLOCK`), only a regular file (`NotAFileError` otherwise); None when nothing is there.

**On Windows** (S0185, BL-0340) the same steps and outcomes, every one through a handle on the app folder held
**without delete sharing** for the whole call (`windows_files.open_folder`: no program can remove, rename or replace
the folder meanwhile), whose identity is checked against the start's first (another object, gone, or not ours to
judge: nothing done, as `AppFolder.open`), with `windows_files`' handle-relative calls (`real_calls()`):
1. the leftover temporary removed as an entry (`remove_entry`: a link itself, never its target);
2. the temporary made new (`create_new`: `FILE_CREATE` with `FILE_OPEN_REPARSE_POINT`, so any entry at the name
   refuses; sharing nothing, so no other open can swap or remove it while it is ours), written whole and flushed
   (`FlushFileBuffers`) through its own handle;
3. renamed over `<name>` **through that same handle** (`rename_open`: `ReplaceIfExists`, the folder's handle as the
   target's root; ADR-0069: Windows has no exchange, one plain rename), then the handle closed: no lookup by name stands
   between the flushed bytes and the rename. A failed close after the rename changes nothing on disk and is ignored;
4. the folder flushed (opened again relative to its own handle with `FILE_ADD_FILE`, `windows_files.reopen_folder`).
A failure before step 3 closes the temporary's handle, then removes it (best effort). **Refused before any effect**
(refuse first, IMP-0075): an app folder on a network share (`windows_files.remote`; a share's server refuses a
folder's flush, S0136, so the replace could not end truthfully): `ReplaceFailedError(ENOTSUP, replaced=False)`.
FAT32, exFAT and ReFS take the same steps, as the engine writes its journals in the app folder there (ADR-0069;
engine-jobs §6.8 "Limit (Windows durability)": on FAT a power cut during the rename may keep neither entry). The new
file has the app folder's inherited ACL (no mode bits on Windows). The read goes through the same held, checked
handle (`windows_files.read_in`: relative, sharing everything, never through a link).

**Stated limits on Windows** (S0185 round 1; refuse first, IMP-0075: nothing but Finzytrack writes in its app folder):
- a folder link or junction at `<name>.part` makes every replace fail (`EISDIR`, `replaced=False`, no byte touched)
  until it is removed by hand; POSIX removes such a link;
- not run on the Windows runner: a junction at either name; a reparse point that is not a link (WOF, dedup, a cloud
  placeholder) at `<name>`, which the read takes as not a file, so the registry is damaged and every change refused;
  the share refusal through a mapped drive (the check is the engine's probed `remote()` call); an unreadable file
  (no mode bits to take away; the POSIX test skips there).
"""

from __future__ import annotations

import contextlib
import errno
import functools
import os
import stat
import sys
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from app.platform.adapters.app_folder import AppFolder, full_sync, others_may_change
from app.platform.adapters.windows_pending import NotOnWindowsError
from app.platform.engine import AppFolderChangedError

FILE_MODE: Final = 0o600
TEMP_SUFFIX: Final = ".part"


def temp_name(name: str) -> str:
    return name + TEMP_SUFFIX


class NotAFileError(OSError):
    """Something other than a regular file is at the name: a link, a folder, a FIFO, a device."""


class SharedFileError(OSError):
    """POSIX, a read with `private`: the file is not owned by the user running Finzytrack, or its group or others may
    write it (`app_folder.others_may_change`; S0323 round 1, red team RT-1)."""


class ReplaceFailedError(Exception):
    """The replace did not complete. `replaced`: whether the new file is at the name now (only a failed folder sync
    after the rename); `errno`: the system's answer, when it gave one."""

    def __init__(self, err: int | None, *, replaced: bool) -> None:
        super().__init__(err, replaced)
        self.errno = err
        self.replaced = replaced


@dataclass(frozen=True, slots=True)
class Calls:
    """The system calls the replace makes, so a test can stop the writer after any of them (`real_calls()`: the
    system's). On Windows (S0185) the same names are `windows_files`' handle-relative calls: `open` makes the
    temporary new (`create_new(name, dir_fd=folder)`), `rename` renames the open temporary (`rename_open(handle, name,
    dir_fd=folder)`), `unlink` removes an entry (`remove_entry(name, dir_fd=folder)`), `sync` is `FlushFileBuffers`."""

    open: Callable[..., int]
    write: Callable[[int, bytes], int]
    sync: Callable[[int], None]
    close: Callable[[int], None]
    rename: Callable[..., None]
    unlink: Callable[..., None]


def real_calls() -> Calls:
    if sys.platform == "win32":
        from app.platform.adapters import windows_files  # Windows only

        api = windows_files.Api()
        return Calls(
            functools.partial(windows_files.create_new, api),
            functools.partial(windows_files.write, api),
            functools.partial(windows_files.flush, api),
            functools.partial(windows_files.close, api),
            functools.partial(windows_files.rename_open, api),
            functools.partial(windows_files.remove_entry, api),
        )
    return Calls(os.open, os.write, full_sync, os.close, os.rename, os.unlink)


def read_app_file(app: AppFolder, name: str, most: int, *, private: bool = False) -> bytes | None:
    """At most `most` bytes of the app folder's file `name`, or None when nothing is there. `NotAFileError` for
    anything but a regular file; with `private` (a file whose bytes decide who is admitted: the AI app keys), POSIX,
    `SharedFileError` for one another user account may change, judged on the open descriptor; any other `OSError`
    (`AppFolderChangedError` included) is raised. Windows: `private` checks nothing (no mode bits), a stated limit."""
    if sys.platform == "win32":
        from app.platform.adapters import windows_files  # Windows only

        with windows_files.held_app_folder(app) as (api, h):
            try:
                return windows_files.read_in(api, h, name, most)
            except FileNotFoundError:
                return None
            except windows_files.NotRegularError as e:
                raise NotAFileError(e.errno, "not a regular file", name) from None
    dfd = app.open()
    try:
        try:
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=dfd)
        except FileNotFoundError:
            return None
        except OSError as e:
            if e.errno == errno.ELOOP:  # a link at the name
                raise NotAFileError(e.errno, "a link is at the name", name) from None
            raise
        try:
            held = os.fstat(fd)
            if not stat.S_ISREG(held.st_mode):
                raise NotAFileError(errno.EINVAL, "not a regular file", name)
            if private and others_may_change(held.st_uid, held.st_mode):
                raise SharedFileError(errno.EPERM, "another user account may change it", name)
            chunks: list[bytes] = []
            left = most
            while left > 0:
                chunk = os.read(fd, left)
                if not chunk:
                    break
                chunks.append(chunk)
                left -= len(chunk)
            return b"".join(chunks)
        finally:
            os.close(fd)
    finally:
        os.close(dfd)


def replace_app_file(app: AppFolder, name: str, data: bytes, calls: Calls | None = None) -> None:
    """Replace the app folder's file `name` with `data` (the module's steps 1-4); `ReplaceFailedError` otherwise."""
    calls = calls or real_calls()
    if sys.platform == "win32":
        _replace_windows(app, name, data, calls)
        return
    try:
        dfd = app.open()
    except AppFolderChangedError as e:
        raise ReplaceFailedError(e.errno, replaced=False) from None
    temp = temp_name(name)
    try:
        try:
            _write_temp(dfd, temp, data, calls)
            calls.rename(temp, name, src_dir_fd=dfd, dst_dir_fd=dfd)
        except OSError as e:
            with contextlib.suppress(OSError):
                calls.unlink(temp, dir_fd=dfd)
            raise ReplaceFailedError(e.errno, replaced=False) from None
        try:
            calls.sync(dfd)
        except OSError as e:
            raise ReplaceFailedError(e.errno, replaced=True) from None
    finally:
        with contextlib.suppress(OSError):  # the folder's descriptor: its close changes nothing on disk
            calls.close(dfd)


def _write_temp(dfd: int, temp: str, data: bytes, calls: Calls) -> None:
    if sys.platform == "win32":  # pragma: no cover (POSIX only; `replace_app_file` returns before on Windows)
        raise NotOnWindowsError
    with contextlib.suppress(FileNotFoundError):
        calls.unlink(temp, dir_fd=dfd)  # a crash's leftover: removed, never opened
    fd = calls.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, FILE_MODE, dir_fd=dfd)
    try:
        view = memoryview(data)
        while view:
            view = view[calls.write(fd, view.tobytes()) :]
        calls.sync(fd)
    finally:
        calls.close(fd)


def _replace_windows(app: AppFolder, name: str, data: bytes, calls: Calls) -> None:
    """`replace_app_file` on Windows (the module's docstring, "On Windows")."""
    if sys.platform != "win32":  # called on Windows only; the statement lets pyright read the rest for Windows
        raise NotImplementedError
    from app.platform.adapters import windows_files  # Windows only

    with contextlib.ExitStack() as held:
        try:
            api, dh = held.enter_context(windows_files.held_app_folder(app))
            on_share = windows_files.remote(api, dh)
        except OSError as e:
            raise ReplaceFailedError(e.errno, replaced=False) from None
        if on_share:
            raise ReplaceFailedError(errno.ENOTSUP, replaced=False)
        temp = temp_name(name)
        failed: OSError | None = None
        try:
            with contextlib.suppress(FileNotFoundError):
                calls.unlink(temp, dir_fd=dh)  # a crash's leftover: removed as an entry, never opened for its data
            fh = calls.open(temp, dir_fd=dh)
        except OSError as e:
            failed = e
        else:
            try:
                view = memoryview(data)
                while view:
                    view = view[calls.write(fh, view.tobytes()) :]
                calls.sync(fh)
                calls.rename(fh, name, dir_fd=dh)
            except OSError as e:
                failed = e
            finally:  # after the rename its close changes nothing on disk; before it, it comes before the removal
                with contextlib.suppress(OSError):
                    calls.close(fh)
        if failed is not None:
            with contextlib.suppress(OSError):
                calls.unlink(temp, dir_fd=dh)
            raise ReplaceFailedError(failed.errno, replaced=False)
        try:
            wh = windows_files.reopen_folder(api, dh, windows_files.FILE_ADD_FILE)
        except OSError as e:
            raise ReplaceFailedError(e.errno, replaced=True) from None
        try:
            calls.sync(wh)
        except OSError as e:
            raise ReplaceFailedError(e.errno, replaced=True) from None
        finally:
            with contextlib.suppress(OSError):
                calls.close(wh)


def remove_app_file(app: AppFolder, name: str) -> None:
    """Remove the app folder's file `name` as an entry (a link itself, never its target), through the folder the start
    made durable; nothing there is no error. Any other `OSError` (`AppFolderChangedError` included) is raised. Not
    synced: a removal lost to a power cut leaves a file its next writer replaces (S0232: the run file, `mcp.json`)."""
    if sys.platform == "win32":
        from app.platform.adapters import windows_files  # Windows only

        with windows_files.held_app_folder(app) as (api, h), contextlib.suppress(FileNotFoundError):
            windows_files.remove_entry(api, name, dir_fd=h)
        return
    dfd = app.open()
    try:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(name, dir_fd=dfd)
    finally:
        os.close(dfd)
