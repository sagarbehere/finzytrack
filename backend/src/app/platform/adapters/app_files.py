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

**A subfolder** (S1506: the secrets, `secrets/<key>.env`): each call takes `folder`, one name, and then works inside
that folder of the app folder exactly as above, the folder opened through the app folder's descriptor (or handle) as
itself, never through a link (`O_DIRECTORY | O_NOFOLLOW`; on Windows `open_dir` and its reparse attribute): a link, a
junction or a file at the folder's name is `NotAFileError` for a read and a removal, and fails a replace before any
effect (`replaced=False`). A replace makes a missing folder (mode 0700; Windows: `make_dir`, the inherited ACL) and
syncs the app folder before it writes in it; a read or a removal finds nothing there (None, False).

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
from typing import Final, cast

from app.platform.adapters.app_folder import AppFolder, full_sync, others_may_change
from app.platform.adapters.windows_pending import NotOnWindowsError

FILE_MODE: Final = 0o600
FOLDER_MODE: Final = 0o700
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


def read_app_file(
    app: AppFolder, name: str, most: int, *, private: bool = False, folder: str | None = None
) -> bytes | None:
    """At most `most` bytes of the app folder's file `name` (in its subfolder `folder`, the module's docstring), or
    None when nothing is there. `NotAFileError` for anything but a regular file (or a folder of ours); with `private`
    (a file whose bytes decide who is admitted or are secret: the AI app keys, the secrets), POSIX, `SharedFileError`
    for one another user account may change, judged on the open descriptor; any other `OSError`
    (`AppFolderChangedError` included) is raised. Windows: `private` checks nothing (no mode bits), a stated limit."""
    if sys.platform == "win32":
        from app.platform.adapters import windows_files  # Windows only

        with windows_files.held_app_folder(app) as (api, h):
            root = h if folder is None else _win_subfolder(api, h, folder, make=False)
            if root is None:
                return None
            try:
                return windows_files.read_in(api, root, name, most)
            except FileNotFoundError:
                return None
            except windows_files.NotRegularError as e:
                raise NotAFileError(e.errno, "not a regular file", name) from None
            finally:
                if root != h:
                    windows_files.close(api, root)
    dfd = _opened(app.open(), folder, make=False)
    if dfd is None:
        return None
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


def replace_app_file(
    app: AppFolder, name: str, data: bytes, calls: Calls | None = None, *, folder: str | None = None
) -> None:
    """Replace the app folder's file `name` (in its subfolder `folder`, made if missing) with `data` (the module's
    steps 1-4); `ReplaceFailedError` otherwise."""
    calls = calls or real_calls()
    if sys.platform == "win32":
        _replace_windows(app, name, data, calls, folder)
        return
    try:
        dfd = _opened(app.open(), folder, make=True)
    except OSError as e:  # `AppFolderChangedError`, or the subfolder (a link, a file, a refused mkdir)
        raise ReplaceFailedError(e.errno, replaced=False) from None
    if dfd is None:  # pragma: no cover (`make` makes it or raises)
        raise ReplaceFailedError(errno.ENOENT, replaced=False)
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


def _replace_windows(app: AppFolder, name: str, data: bytes, calls: Calls, folder: str | None = None) -> None:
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
        if folder is not None:
            try:
                sub = _win_subfolder(api, dh, folder, make=True)
            except OSError as e:
                raise ReplaceFailedError(e.errno, replaced=False) from None
            if sub is None:  # pragma: no cover (`make` makes it or raises)
                raise ReplaceFailedError(errno.ENOENT, replaced=False)
            held.callback(windows_files.close, api, sub)
            dh = sub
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


def remove_app_file(app: AppFolder, name: str, *, folder: str | None = None, sync: bool = False) -> bool:
    """Remove the app folder's file `name` (in its subfolder `folder`) as an entry (a link itself, never its target),
    through the folder the start made durable; True when this call removed it, False when nothing was there. Any other
    `OSError` (`AppFolderChangedError` and `NotAFileError` for a subfolder that is not ours included) is raised. Not
    synced unless `sync` (S1506 round 1, F-5: then the folder is synced after the removal, whether or not anything was
    there and whether or not the removal failed, so an earlier removal is made durable too; the failure is raised after
    the sync, round 2): a removal lost to a power cut leaves a file its
    next writer replaces (S0232: the run file, `mcp.json`)."""
    if sys.platform == "win32":
        from app.platform.adapters import windows_files  # Windows only

        with windows_files.held_app_folder(app) as (api, h):
            root = h if folder is None else _win_subfolder(api, h, folder, make=False)
            if root is None:
                return False
            failed: OSError | None = None
            try:
                try:
                    windows_files.remove_entry(api, name, dir_fd=root)
                    removed = True
                except FileNotFoundError:
                    removed = False
                except OSError as e:  # round 2 (R2-1): the sync still runs, then this is raised
                    failed, removed = e, False
                if sync:
                    flush = windows_files.reopen_folder(api, root, windows_files.FILE_ADD_FILE)
                    try:
                        windows_files.flush(api, flush)
                    finally:
                        windows_files.close(api, flush)
            finally:
                if root != h:
                    windows_files.close(api, root)
            if failed is not None:
                raise failed
            return removed
    dfd = _opened(app.open(), folder, make=False)
    if dfd is None:
        return False
    failed: OSError | None = None
    try:
        try:
            os.unlink(name, dir_fd=dfd)
            removed = True
        except FileNotFoundError:
            removed = False
        except OSError as e:  # round 2 (R2-1): the sync still runs, then this is raised
            failed, removed = e, False
        if sync:
            full_sync(dfd)
    finally:
        os.close(dfd)
    if failed is not None:
        raise failed
    return removed


def _folder_flags() -> int:
    if sys.platform == "win32":  # pragma: no cover (POSIX only)
        raise NotOnWindowsError
    return os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


def _opened(dfd: int, folder: str | None, *, make: bool) -> int | None:
    """POSIX: `dfd` itself when `folder` is None; else its subfolder `folder` opened as itself (the module's docstring,
    "A subfolder"), `dfd` closed either way: None when it is missing and not `make`. Raises `OSError`."""
    if folder is None:
        return dfd
    try:
        try:
            return _open_folder(dfd, folder)
        except FileNotFoundError:
            if not make:
                return None
        with contextlib.suppress(FileExistsError):  # made meanwhile: opened below as any other
            os.mkdir(folder, FOLDER_MODE, dir_fd=dfd)
        full_sync(dfd)  # the new folder's entry is durable before anything is written in it
        return _open_folder(dfd, folder)
    finally:
        os.close(dfd)


def _open_folder(dfd: int, folder: str) -> int:
    try:
        return os.open(folder, _folder_flags(), dir_fd=dfd)
    except OSError as e:
        if e.errno in (errno.ELOOP, errno.ENOTDIR):  # a link, or something other than a folder, at the name
            raise NotAFileError(e.errno, "not a folder of ours", folder) from None
        raise


def _win_subfolder(api: object, h: int, folder: str, *, make: bool) -> int | None:
    """Windows: the subfolder `folder` of the held app folder `h`, held as itself (`open_dir`), or None when missing and
    not `make`; a link, a junction or any reparse point at the name, or a file, is `NotAFileError`. Raises `OSError`."""
    if sys.platform != "win32":  # pragma: no cover (Windows only; the statement lets pyright read the rest for it)
        raise NotOnWindowsError
    from app.platform.adapters import windows_files  # Windows only

    w = cast("windows_files.Api", api)
    try:
        sub = windows_files.open_dir(w, h, folder)
    except FileNotFoundError:
        if not make:
            return None
        with contextlib.suppress(FileExistsError):
            windows_files.make_dir(w, h, folder)
        flush = windows_files.reopen_folder(w, h, windows_files.FILE_ADD_FILE)
        try:
            windows_files.flush(w, flush)
        finally:
            windows_files.close(w, flush)
        sub = windows_files.open_dir(w, h, folder)
    except NotADirectoryError as e:
        raise NotAFileError(e.errno, "not a folder of ours", folder) from None
    except OSError as e:
        if e.errno == errno.ENOTDIR:
            raise NotAFileError(e.errno, "not a folder of ours", folder) from None
        raise
    if windows_files.attributes(w, sub) & windows_files.FILE_ATTRIBUTE_REPARSE_POINT:
        windows_files.close(w, sub)
        raise NotAFileError(errno.ELOOP, "a link is at the folder's name", folder)
    return sub
