"""The sidecar's few file operations on Windows (S0129, BL-0281; `design/specs/engine-jobs.md` §5.1, §6.1 step 8):
the app folder's identity, the sync of its parent at start, and the wait for the engine lock. The engine's Windows
adapter (`ledger_engine.fs.windows`, S0128) is the model; the sidecar never imports the engine (ADR-0054), so the few
calls it needs are bound here, with the same rules:

- **Identity** (`identity`): `FileIdInfo`'s 64-bit volume serial and 128-bit file ID on NTFS and ReFS, and, as `born`,
  the file ID again, never the creation time (tunnelling gives a folder made again at once its predecessor's creation
  time; S0128, verifier Q-C); on FAT32 and exFAT, which have no `FileIdInfo`, the 32-bit serial, the file index and the
  creation time; on any other file system no `born`. The same value the engine computes (`port.folder_id` over
  `WindowsDir`), so `--app-folder-id` is checked by the engine as the sidecar recorded it (tested on the runner).
- **A folder is held without delete sharing** (`open_folder`), so while the handle is open no program can remove,
  rename or replace it: its path names the object whose identity was read. Every handle is closed before return.
- **The sync** (`sync_folder`): `FlushFileBuffers` on the folder opened for adding a file (a read-only handle is
  refused the flush; probed in S0126), as the engine's `WindowsDir.sync`.
- **The mirror's pointer** (`read_shared`; S0130, BL-0206; `design/specs/mirror/publish.md` §7): a bounded read of
  `current.txt` opened sharing reading, writing and deleting, so a pin's read never refuses the engine's rename over it
  (Python's `open` shares no deletion: probed, S0126 and S0130's P4), and never through a link at its name.
- **The engine lock** (`wait_lock`): `LockFileEx(LOCKFILE_EXCLUSIVE_LOCK)` over the whole file, waiting, then released
  and closed at once, the range and sharing the engine takes (`ledger_engine.fs.windows.take_engine_lock`). The file is
  opened only if it exists: an engine that holds the lock opened or made the file and keeps it open without delete
  sharing, so a missing file means no engine holds it, and the sidecar makes nothing.
- **The app-instance lock** (`take_lock_now`; S0176, BL-0100): the same lock call with `LOCKFILE_FAIL_IMMEDIATELY`,
  tried once on a file made if it is missing, its handle kept for the process's life (`adapters.instance_lock`).
- **The app-level files' replace and read** (S0185, BL-0340; `adapters.app_files`, which holds the steps): calls
  relative to a handle on the app folder (`open_folder`, held without delete sharing), one name at a time, never
  through a link, as the engine's `WindowsDir` makes them: `NtCreateFile` with the folder's handle as the root and
  `FILE_OPEN_REPARSE_POINT` (`create_new`: `FILE_CREATE`, which refuses any entry at the name, a link included, sharing
  nothing; `remove_entry`: the entry itself removed, with POSIX semantics where the volume has them, else
  delete-on-close; `read_in`: a bounded read of a regular file, sharing everything), `write`, `flush`
  (`FlushFileBuffers`), `rename_open` (`NtSetInformationFile(FileRenameInformation)` with `ReplaceIfExists` and the
  folder's handle as the target's root, on the handle that wrote the file: the handle-relative form of
  `MoveFileExW(MOVEFILE_REPLACE_EXISTING)`, ADR-0069), `reopen_folder` (the held folder opened again relative to its
  own handle, `FILE_ADD_FILE` for its flush, as `WindowsDir.sync`) and `remote` (`FILE_REMOTE_DEVICE`, the engine's
  `remote()`). **Not shared with the engine** (ADR-0054: neither imports the other; a package bundled into both
  environments for these bindings would add a build and licence surface for no requirement): the same calls are
  bound here, with the same flags, and the Windows runner tests them (`tests/platform/test_app_files.py`).
  **Stated limit:** `FILE_RENAME_INFORMATION` is packed in its 64-bit layout only (the bundle is x86_64 or arm64; there
  is no 32-bit build).

Windows only: importing it elsewhere fails.
"""

from __future__ import annotations

import ctypes
import errno
import struct
import sys
from collections.abc import Callable, Generator
from contextlib import ExitStack, contextmanager
from ctypes import wintypes
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

from app.platform.engine import AppFolderChangedError

if TYPE_CHECKING:
    from app.platform.adapters.app_folder import AppFolder

if sys.platform != "win32":
    raise ImportError("the sidecar's Windows file operations")  # noqa: TRY003 (one raise site)

GENERIC_READ: Final = 0x80000000
GENERIC_WRITE: Final = 0x40000000
SYNCHRONIZE: Final = 0x00100000
FILE_LIST_DIRECTORY: Final = 0x0001
FILE_ADD_FILE: Final = 0x0002
FILE_TRAVERSE: Final = 0x0020
FILE_READ_ATTRIBUTES: Final = 0x0080
FILE_SHARE_READ: Final = 0x1
FILE_SHARE_READ_WRITE: Final = 0x3
FILE_SHARE_ALL: Final = 0x7
OPEN_EXISTING: Final = 3
FILE_FLAG_BACKUP_SEMANTICS: Final = 0x02000000
FILE_FLAG_OPEN_REPARSE_POINT: Final = 0x00200000
FILE_ATTRIBUTE_REPARSE_POINT: Final = 0x400
FILE_ATTRIBUTE_DIRECTORY: Final = 0x10
FILE_BASIC_INFO: Final = 0
FILE_ID_INFO: Final = 18
LOCKFILE_EXCLUSIVE_LOCK: Final = 0x2
LOCKFILE_FAIL_IMMEDIATELY: Final = 0x1
OPEN_ALWAYS: Final = 4
ERROR_LOCK_VIOLATION: Final = 33
WHOLE_FILE: Final = 0xFFFFFFFF
ERROR_FILE_NOT_FOUND: Final = 2
ERROR_PATH_NOT_FOUND: Final = 3
ERROR_NOT_SUPPORTED: Final = 50
ERROR_INVALID_PARAMETER: Final = 87
ERROR_NO_MORE_FILES: Final = 18
FILE_FULL_DIRECTORY_INFO: Final = (
    14  # GetFileInformationByHandleEx classes: a folder's entries, next and from the start
)
FILE_FULL_DIRECTORY_RESTART_INFO: Final = 15
LIST_BUFFER: Final = 64 * 1024
FOLDER_ACCESS: Final = FILE_LIST_DIRECTORY | FILE_TRAVERSE | FILE_READ_ATTRIBUTES
DELETE: Final = 0x00010000
FILE_ATTRIBUTE_NORMAL: Final = 0x80
FILE_OPEN: Final = 1  # NtCreateFile dispositions and options
FILE_CREATE: Final = 2
FILE_DIRECTORY_FILE: Final = 0x00000001
FILE_WRITE_THROUGH: Final = 0x00000002
FILE_SYNCHRONOUS_IO_NONALERT: Final = 0x00000020
FILE_NON_DIRECTORY_FILE: Final = 0x00000040
FILE_OPEN_REPARSE_POINT: Final = 0x00200000
NO_SHARING: Final = 0
NT_FILE_RENAME_INFORMATION: Final = 10  # NtSetInformationFile classes
NT_FILE_DISPOSITION_INFORMATION: Final = 13
NT_FILE_DISPOSITION_INFORMATION_EX: Final = 64
FILE_DISPOSITION_DELETE: Final = 0x1
FILE_DISPOSITION_POSIX_SEMANTICS: Final = 0x2
FILE_FS_DEVICE_INFORMATION: Final = 4  # NtQueryVolumeInformationFile
FILE_REMOTE_DEVICE: Final = 0x10
STATUS_ERRNO: Final = (
    (0xC0000034, errno.ENOENT),  # OBJECT_NAME_NOT_FOUND
    (0xC000003A, errno.ENOENT),  # OBJECT_PATH_NOT_FOUND
    (0xC0000035, errno.EEXIST),  # OBJECT_NAME_COLLISION
    (0xC0000103, errno.ENOTDIR),  # NOT_A_DIRECTORY
    (0xC00000BA, errno.EISDIR),  # FILE_IS_A_DIRECTORY
    (0xC0000022, errno.EACCES),  # ACCESS_DENIED
    (0xC0000043, errno.EBUSY),  # SHARING_VIOLATION
    (0xC0000121, errno.EACCES),  # CANNOT_DELETE (a read-only file)
    (0xC0000056, errno.EACCES),  # DELETE_PENDING
    (0xC00000BB, errno.ENOTSUP),  # NOT_SUPPORTED
    (0xC0000010, errno.ENOTSUP),  # INVALID_DEVICE_REQUEST
    (0xC000000D, errno.EINVAL),  # INVALID_PARAMETER
    (0xC0000033, errno.EINVAL),  # OBJECT_NAME_INVALID
)
"""An NTSTATUS and its `errno`, the engine's table (`ledger_engine.fs.windows.STATUS_ERRNO`); any other status is
`EIO`. Pairs, not a dict: no module-level mutable value (INV-11)."""
REFUSED_STATUS: Final = frozenset({0xC00000BB, 0xC0000010, 0xC000000D})
"""What a volume answers to the POSIX-semantics disposition it does not have (FAT32, exFAT): then delete-on-close."""
EPOCH_AS_FILETIME: Final = 116_444_736_000_000_000
"""1970-01-01 in 100 ns units since 1601-01-01 (a FILETIME)."""
FS_SERIAL64: Final = frozenset({"ntfs", "refs"})
FS_SERIAL32: Final = frozenset({"fat", "fat32", "exfat"})
INVALID_HANDLE: Final = ctypes.c_void_p(-1).value


class UNICODE_STRING(ctypes.Structure):
    _fields_ = (("Length", wintypes.USHORT), ("MaximumLength", wintypes.USHORT), ("Buffer", ctypes.c_void_p))


class OBJECT_ATTRIBUTES(ctypes.Structure):
    _fields_ = (
        ("Length", wintypes.ULONG),
        ("RootDirectory", wintypes.HANDLE),
        ("ObjectName", ctypes.c_void_p),  # a UNICODE_STRING's address
        ("Attributes", wintypes.ULONG),
        ("SecurityDescriptor", ctypes.c_void_p),
        ("SecurityQualityOfService", ctypes.c_void_p),
    )


class IO_STATUS_BLOCK(ctypes.Structure):
    _fields_ = (("Status", ctypes.c_void_p), ("Information", ctypes.c_void_p))


class OVERLAPPED(ctypes.Structure):
    _fields_ = (
        ("Internal", ctypes.c_void_p),
        ("InternalHigh", ctypes.c_void_p),
        ("Offset", wintypes.DWORD),
        ("OffsetHigh", wintypes.DWORD),
        ("hEvent", wintypes.HANDLE),
    )


def _sig(fn: Any, args: list[Any], res: Any) -> Any:
    fn.argtypes = args
    fn.restype = res
    return fn


class _Api:
    def __init__(self) -> None:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        h, d, b, p = wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, ctypes.c_void_p
        self.CreateFileW = _sig(k32.CreateFileW, [wintypes.LPCWSTR, d, d, p, d, d, h], h)
        self.CloseHandle = _sig(k32.CloseHandle, [h], b)
        self.FlushFileBuffers = _sig(k32.FlushFileBuffers, [h], b)
        self.ReadFile = _sig(k32.ReadFile, [h, p, d, ctypes.POINTER(d), p], b)
        self.GetInfo = _sig(k32.GetFileInformationByHandleEx, [h, ctypes.c_int, p, d], b)
        self.GetFileInformationByHandle = _sig(k32.GetFileInformationByHandle, [h, p], b)
        self.GetVolumeInformationByHandleW = _sig(
            k32.GetVolumeInformationByHandleW,
            [h, wintypes.LPWSTR, d, ctypes.POINTER(d), ctypes.POINTER(d), ctypes.POINTER(d), wintypes.LPWSTR, d],
            b,
        )
        self.LockFileEx = _sig(k32.LockFileEx, [h, d, d, d, d, ctypes.POINTER(OVERLAPPED)], b)
        self.UnlockFileEx = _sig(k32.UnlockFileEx, [h, d, d, d, ctypes.POINTER(OVERLAPPED)], b)
        self.WriteFile = _sig(k32.WriteFile, [h, p, d, ctypes.POINTER(d), p], b)
        nt = ctypes.WinDLL("ntdll")
        u = wintypes.ULONG
        self.NtCreateFile = _sig(
            nt.NtCreateFile,
            [
                ctypes.POINTER(h),
                u,
                ctypes.POINTER(OBJECT_ATTRIBUTES),
                ctypes.POINTER(IO_STATUS_BLOCK),
                p,
                u,
                u,
                u,
                u,
                p,
                u,
            ],
            ctypes.c_long,
        )
        self.NtSetInformationFile = _sig(
            nt.NtSetInformationFile, [h, ctypes.POINTER(IO_STATUS_BLOCK), p, u, ctypes.c_int], ctypes.c_long
        )
        self.NtQueryVolumeInformationFile = _sig(
            nt.NtQueryVolumeInformationFile, [h, ctypes.POINTER(IO_STATUS_BLOCK), p, u, ctypes.c_int], ctypes.c_long
        )


Api = _Api
"""The bound calls (public for the type of `open_folder`'s first item, which `app_files` passes on)."""


class NotRegularError(OSError):
    """Something other than a regular file is at the name: a folder or a link (`EINVAL`)."""


def _error(what: str, path: Path | None = None, code: int | None = None) -> OSError:
    """The last Win32 error as Python's `OSError` (its `errno` from Windows' own mapping, so a missing file is
    `FileNotFoundError`)."""
    c = ctypes.get_last_error() if code is None else code
    return OSError(None, f"{what}: {ctypes.FormatError(c).strip()}", None if path is None else str(path), c)


def _open(api: _Api, path: Path, access: int, share: int, flags: int, disposition: int = OPEN_EXISTING) -> int:
    h = api.CreateFileW(str(path), access, share, None, disposition, flags, None)
    if h is None or h == INVALID_HANDLE:
        raise _error("open", path)
    return int(h)


@contextmanager
def open_folder(path: Path) -> Generator[tuple[Api, int]]:
    """The folder at `path` (links followed, as the save follows them), held without delete sharing: while the
    handle is open it cannot be removed, renamed or replaced. `NotADirectoryError` if it is not a folder."""
    api = _Api()
    h = _open(
        api,
        path,
        FILE_LIST_DIRECTORY | FILE_TRAVERSE | FILE_READ_ATTRIBUTES | SYNCHRONIZE,
        FILE_SHARE_READ_WRITE,
        FILE_FLAG_BACKUP_SEMANTICS,
    )
    try:
        if not _attributes(api, h) & FILE_ATTRIBUTE_DIRECTORY:
            raise OSError(errno.ENOTDIR, "not a folder", str(path))
        yield api, h
    finally:
        api.CloseHandle(h)


@contextmanager
def held_app_folder(app: AppFolder) -> Generator[tuple[Api, int]]:
    """The app folder held without delete sharing (`open_folder`), only while it is still the object of the start
    (S0185; as `AppFolder.open` on POSIX): gone, not a folder, another object, or not ours to judge (fail closed,
    S0102): `AppFolderChangedError`, nothing done."""
    with ExitStack() as held:
        try:
            api, h = held.enter_context(open_folder(app.path))
            dev, ino, born = identity(api, h)
        except OSError as e:
            raise AppFolderChangedError(e.errno, "the app folder is missing or cannot be read", str(app.path)) from None
        _check_start(app, dev, ino, born)
        yield api, h


def hold(api: _Api, app: AppFolder) -> int:
    """`held_app_folder`'s handle for a caller that closes it itself (S0246: the trail's calls, `trail_files`): the
    app folder held without delete sharing (as `open_folder`), only while it is still the object of the start;
    otherwise `AppFolderChangedError`, nothing held."""
    try:
        h = _open(api, app.path, FOLDER_ACCESS | SYNCHRONIZE, FILE_SHARE_READ_WRITE, FILE_FLAG_BACKUP_SEMANTICS)
    except OSError as e:
        raise AppFolderChangedError(e.errno, "the app folder is missing or cannot be read", str(app.path)) from None
    try:
        _check_held(api, h, app)
    except AppFolderChangedError:
        api.CloseHandle(h)
        raise
    return h


def _check_held(api: _Api, h: int, app: AppFolder) -> None:
    """`AppFolderChangedError` unless `h` holds a folder whose identity is the start's."""
    try:
        folder = bool(_attributes(api, h) & FILE_ATTRIBUTE_DIRECTORY)
        dev, ino, born = identity(api, h)
    except OSError as e:
        raise AppFolderChangedError(e.errno, "the app folder is missing or cannot be read", str(app.path)) from None
    if not folder:
        raise AppFolderChangedError(errno.ENOTDIR, "the app folder is not a folder", str(app.path))
    _check_start(app, dev, ino, born)


def _check_start(app: AppFolder, dev: int, ino: int, born: int | None) -> None:
    """`AppFolderChangedError` unless `(dev, ino, born)` is the identity the start recorded."""
    if replace(app, dev=dev, ino=ino, born=born).identity != app.identity:
        raise AppFolderChangedError(errno.ESTALE, "the app folder was replaced", str(app.path))


def read_shared(path: Path, limit: int) -> bytes:
    """At most `limit` bytes of the regular file at `path`, read through a handle that shares reading, writing and
    deleting (another program may rename over it or remove it meanwhile) and that does not follow a link or a
    junction at its name. `FileNotFoundError` when nothing is there; `OSError` for a folder or a link."""
    api = _Api()
    h = _open(api, path, GENERIC_READ | SYNCHRONIZE, FILE_SHARE_ALL, FILE_FLAG_OPEN_REPARSE_POINT)
    try:
        return _read_regular(api, h, limit, str(path))
    finally:
        api.CloseHandle(h)


def _read_regular(api: _Api, h: int, limit: int, what: str) -> bytes:
    """At most `limit` bytes through `h`, only if it holds a regular file (`NotRegularError` for a folder or a link)."""
    if _attributes(api, h) & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT):
        raise NotRegularError(errno.EINVAL, "not a regular file", what)
    return read_at_most(api, h, limit)


def read_at_most(api: _Api, h: int, limit: int) -> bytes:
    """At most `limit` bytes read through `h` from its start (fewer at the end of the file)."""
    out = b""
    while len(out) < limit:
        buf = ctypes.create_string_buffer(limit - len(out))
        n = wintypes.DWORD()
        if not api.ReadFile(h, buf, limit - len(out), ctypes.byref(n), None):
            raise _error("read", None)
        if n.value == 0:
            break
        out += buf.raw[: n.value]
    return out


def _nt_error(status: int, *what: str) -> OSError:
    """An NTSTATUS as `OSError`, its `errno` from `STATUS_ERRNO` (so a missing name is `FileNotFoundError`)."""
    s = status & 0xFFFFFFFF
    code = next((e for status_, e in STATUS_ERRNO if status_ == s), errno.EIO)
    return OSError(code, " ".join(what) + f" (NTSTATUS {s:#010x})")


def _nt_open(api: _Api, root: int, name: str, access: int, disposition: int, options: int, share: int) -> int:
    """`NtCreateFile` of the one name `name` ("" is the folder `root` itself) relative to the folder handle `root`,
    as the engine's `_nt_open`. Raises `OSError` with the status's `errno`."""
    text = ctypes.create_unicode_buffer(name)
    us = UNICODE_STRING(len(name) * 2, len(name) * 2 + 2, ctypes.cast(text, ctypes.c_void_p))
    name_at = ctypes.addressof(us)  # `us` lives until the call returns
    oa = OBJECT_ATTRIBUTES(ctypes.sizeof(OBJECT_ATTRIBUTES), root, name_at, 0, None, None)
    io = IO_STATUS_BLOCK()
    h = wintypes.HANDLE()
    status = api.NtCreateFile(
        ctypes.byref(h),
        access | SYNCHRONIZE,
        ctypes.byref(oa),
        ctypes.byref(io),
        None,
        FILE_ATTRIBUTE_NORMAL,
        share,
        disposition,
        options | FILE_SYNCHRONOUS_IO_NONALERT,
        None,
        0,
    )
    if status != 0:
        raise _nt_error(status, "open", name or ".")
    return int(h.value or 0)


def _set_info(api: _Api, h: int, cls: int, data: bytes) -> int:
    """`NtSetInformationFile`; its status (0: done)."""
    buf = ctypes.create_string_buffer(data, len(data))
    io = IO_STATUS_BLOCK()
    return int(api.NtSetInformationFile(h, ctypes.byref(io), buf, len(data), cls))


def read_in(api: _Api, root: int, name: str, limit: int) -> bytes:
    """At most `limit` bytes of the regular file `name` in the folder `root` (relative to its handle), opened as the
    entry itself (`FILE_OPEN_REPARSE_POINT`: a link is never followed) and sharing reading, writing and deleting.
    `FileNotFoundError` when nothing is there; `NotRegularError` for a folder or a link."""
    h = _nt_open(api, root, name, GENERIC_READ, FILE_OPEN, FILE_OPEN_REPARSE_POINT, FILE_SHARE_ALL)
    try:
        return _read_regular(api, h, limit, name)
    finally:
        api.CloseHandle(h)


def create_new(api: _Api, name: str, *, dir_fd: int, share: int = NO_SHARING) -> int:
    """A new file `name` in the folder `dir_fd` (relative to its handle): `FILE_CREATE` with
    `FILE_OPEN_REPARSE_POINT`, so any entry at the name, a link included, refuses it (`FileExistsError`); opened for
    writing and for its rename (`DELETE`), sharing nothing (or `share`: the trail's records share reading, so a list
    reading the record just after its rename is not refused, S0246), written through. The handle; the caller closes
    it."""
    return _nt_open(
        api,
        dir_fd,
        name,
        GENERIC_WRITE | DELETE,
        FILE_CREATE,
        FILE_NON_DIRECTORY_FILE | FILE_OPEN_REPARSE_POINT | FILE_WRITE_THROUGH,
        share,
    )


def write(api: _Api, h: int, data: bytes) -> int:
    """One `WriteFile` of `data` through `h`; the number of bytes written (as `os.write`)."""
    done = wintypes.DWORD()
    src = (ctypes.c_char * len(data)).from_buffer_copy(data)
    if not api.WriteFile(h, src, len(data), ctypes.byref(done), None):
        raise _error("WriteFile")
    return done.value


def flush(api: _Api, h: int) -> None:
    """`FlushFileBuffers` on `h` (a file opened for writing, or a folder opened with `FILE_ADD_FILE`)."""
    if not api.FlushFileBuffers(h):
        raise _error("FlushFileBuffers")


def close(api: _Api, h: int) -> None:
    """`CloseHandle` (a failure raises: it means the handle was not open)."""
    if not api.CloseHandle(h):
        raise _error("CloseHandle")


def rename_open(api: _Api, h: int, name: str, *, dir_fd: int, replace: bool = True) -> None:
    """The entry `h` holds (opened with `DELETE`) renamed to `name` in the folder `dir_fd`: `FileRenameInformation`
    with the folder's handle as the target's root (the engine's `WindowsDir.rename`). With `replace`
    (`ReplaceIfExists`), an entry at `name` is replaced as itself (a link is never followed); a folder there, or a file
    another program holds without sharing deletion, refuses it with nothing done. Without it (S0246, the trail's
    create-once records and set-aside moves; the engine's exclusive rename, probed on NTFS, ReFS, FAT32 and exFAT,
    ADR-0069), any entry at `name` refuses it (`FileExistsError`), untouched."""
    raw = name.encode("utf-16-le")
    info = struct.pack("<I4xQI", 1 if replace else 0, dir_fd, len(raw)) + raw + b"\0\0"
    status = _set_info(api, h, NT_FILE_RENAME_INFORMATION, info)
    if status != 0:
        raise _nt_error(status, "rename", name)


def remove_entry(api: _Api, name: str, *, dir_fd: int) -> None:
    """The entry `name` in the folder `dir_fd` removed as itself (a link, never its target; one name of a file with
    several links): opened with `FILE_OPEN_REPARSE_POINT` and `FILE_NON_DIRECTORY_FILE` (a folder refuses,
    `IsADirectoryError`), then marked deleted with POSIX semantics, or delete-on-close where the volume has no POSIX
    semantics (FAT32, exFAT), as the engine's `WindowsDir._delete`. `FileNotFoundError` when nothing is there."""
    h = _nt_open(
        api, dir_fd, name, DELETE, FILE_OPEN, FILE_NON_DIRECTORY_FILE | FILE_OPEN_REPARSE_POINT, FILE_SHARE_ALL
    )
    try:
        posix = struct.pack("<I", FILE_DISPOSITION_DELETE | FILE_DISPOSITION_POSIX_SEMANTICS)
        status = _set_info(api, h, NT_FILE_DISPOSITION_INFORMATION_EX, posix)
        if status & 0xFFFFFFFF in REFUSED_STATUS:
            status = _set_info(api, h, NT_FILE_DISPOSITION_INFORMATION, struct.pack("<B", 1))
        if status != 0:
            raise _nt_error(status, "remove", name)
    finally:
        api.CloseHandle(h)


def open_in(api: _Api, root: int, name: str, access: int) -> int:
    """The entry `name` in the folder `root` opened as itself (`FILE_OPEN_REPARSE_POINT`: a link, a junction or any
    reparse point is opened, never followed; a folder opens too) with `access`, sharing reading, writing and deleting.
    `FileNotFoundError` when nothing is there. The caller closes it (S0246)."""
    return _nt_open(api, root, name, access, FILE_OPEN, FILE_OPEN_REPARSE_POINT, FILE_SHARE_ALL)


def open_dir(api: _Api, root: int, name: str) -> int:
    """The folder `name` in the folder `root`, held without delete sharing (`FILE_DIRECTORY_FILE |
    FILE_OPEN_REPARSE_POINT`: a file there refuses, `ENOTDIR`; a junction or a folder link is opened as itself, and
    its caller refuses it by its attributes). The caller closes it (S0246)."""
    return _nt_open(
        api, root, name, FOLDER_ACCESS, FILE_OPEN, FILE_DIRECTORY_FILE | FILE_OPEN_REPARSE_POINT, FILE_SHARE_READ_WRITE
    )


def make_dir(api: _Api, root: int, name: str) -> None:
    """A new folder `name` in the folder `root` (`FILE_CREATE`: any entry at the name refuses, `FileExistsError`; a
    link is never followed). Its handle is closed at once (S0246)."""
    h = _nt_open(
        api, root, name, FILE_LIST_DIRECTORY, FILE_CREATE, FILE_DIRECTORY_FILE | FILE_OPEN_REPARSE_POINT, FILE_SHARE_ALL
    )
    api.CloseHandle(h)


def list_names(api: _Api, h: int) -> list[str]:
    """The names in the folder `h` holds (not `.` and `..`), listed through its handle
    (`GetFileInformationByHandleEx` with the full-directory classes, from the start; S0246). Raises `OSError`."""
    names: list[str] = []
    cls = FILE_FULL_DIRECTORY_RESTART_INFO
    while True:
        buf = ctypes.create_string_buffer(LIST_BUFFER)
        if not api.GetInfo(h, cls, buf, LIST_BUFFER):
            code = ctypes.get_last_error()
            if code == ERROR_NO_MORE_FILES:
                return names
            raise _error("list", None, code)
        raw, at = buf.raw, 0
        while True:  # FILE_FULL_DIR_INFO: NextEntryOffset at 0, FileNameLength at 60, FileName at 68
            step, length = struct.unpack_from("<I", raw, at)[0], struct.unpack_from("<I", raw, at + 60)[0]
            name = raw[at + 68 : at + 68 + length].decode("utf-16-le", "surrogatepass")
            if name not in (".", ".."):
                names.append(name)
            if step == 0:
                break
            at += step
        cls = FILE_FULL_DIRECTORY_INFO


def attributes(api: _Api, h: int) -> int:
    """The file attributes of the entry `h` holds (`FILE_BASIC_INFO`'s; S0246)."""
    return _attributes(api, h)


def reopen_folder(api: _Api, root: int, access: int) -> int:
    """The folder `root` holds, opened again relative to its own handle (the same object) with `access`."""
    return _nt_open(api, root, "", access, FILE_OPEN, FILE_DIRECTORY_FILE, FILE_SHARE_ALL)


def remote(api: _Api, h: int) -> bool:
    """Whether the volume of the folder `h` holds is a network share (`FILE_REMOTE_DEVICE`; the engine's `remote()`)."""
    buf = ctypes.create_string_buffer(8)
    io = IO_STATUS_BLOCK()
    status = api.NtQueryVolumeInformationFile(h, ctypes.byref(io), buf, 8, FILE_FS_DEVICE_INFORMATION)
    if status != 0:
        raise _nt_error(status, "NtQueryVolumeInformationFile")
    return bool(struct.unpack_from("<I", buf.raw, 4)[0] & FILE_REMOTE_DEVICE)


def _attributes(api: _Api, h: int) -> int:
    return struct.unpack_from("<I", _info(api, h, FILE_BASIC_INFO, 40), 32)[0]


def _info(api: _Api, h: int, cls: int, size: int) -> bytes:
    buf = ctypes.create_string_buffer(size)
    if not api.GetInfo(h, cls, buf, size):
        raise _error("GetFileInformationByHandleEx")
    return buf.raw


def _fs_type(api: _Api, h: int) -> str:
    name = ctypes.create_unicode_buffer(261)
    serial, maxlen, flags = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
    if not api.GetVolumeInformationByHandleW(
        h, None, 0, ctypes.byref(serial), ctypes.byref(maxlen), ctypes.byref(flags), name, 261
    ):
        raise _error("GetVolumeInformationByHandleW")
    return name.value.lower()


def identity(api: _Api, h: int) -> tuple[int, int, int | None]:
    """`(dev, ino, born)` of the folder `h` holds (the module's docstring, "Identity")."""
    buf = ctypes.create_string_buffer(24)
    if api.GetInfo(h, FILE_ID_INFO, buf, 24):
        dev, ino = struct.unpack_from("<Q", buf.raw, 0)[0], int.from_bytes(buf.raw[8:24], "little")
    else:
        if ctypes.get_last_error() not in (ERROR_INVALID_PARAMETER, ERROR_NOT_SUPPORTED):
            raise _error("FileIdInfo")
        info = ctypes.create_string_buffer(52)
        if not api.GetFileInformationByHandle(h, info):
            raise _error("GetFileInformationByHandle")
        dev, _, _, _, high, low = struct.unpack_from("<IIIIII", info.raw, 28)
        ino = (high << 32) | low
    fs = _fs_type(api, h)
    if fs in FS_SERIAL64:
        return dev, ino, ino
    if fs in FS_SERIAL32:
        created = struct.unpack_from("<q", _info(api, h, FILE_BASIC_INFO, 40), 0)[0]
        return dev, ino, 0 if created == 0 else (created - EPOCH_AS_FILETIME) * 100
    return dev, ino, None


def identity_at(path: Path) -> tuple[int, int, int | None]:
    """The identity of the folder at `path` now (`OSError` if it is missing or not a folder)."""
    with open_folder(path) as (api, h):
        return identity(api, h)


def sync_folder(path: Path) -> None:
    """`FlushFileBuffers` on the folder at `path` (the module's docstring, "The sync")."""
    api = _Api()
    h = _open(api, path, FILE_ADD_FILE | SYNCHRONIZE, FILE_SHARE_ALL, FILE_FLAG_BACKUP_SEMANTICS)
    try:
        if not api.FlushFileBuffers(h):
            raise _error("FlushFileBuffers", path)
    finally:
        api.CloseHandle(h)


def wait_lock(api: _Api, lock: Path) -> None:
    """Take the engine lock at `lock`, waiting while another process holds it, and release it at once; nothing if
    the file (or its folder) is missing. The caller holds the app folder (`open_folder`), so `lock` is in it."""
    try:
        h = _open(api, lock, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ_WRITE, 0)
    except OSError as e:
        if e.winerror in (ERROR_FILE_NOT_FOUND, ERROR_PATH_NOT_FOUND):
            return
        raise
    try:
        if not api.LockFileEx(h, LOCKFILE_EXCLUSIVE_LOCK, 0, WHOLE_FILE, WHOLE_FILE, OVERLAPPED()):
            raise _error("LockFileEx", lock)
        api.UnlockFileEx(h, 0, WHOLE_FILE, WHOLE_FILE, OVERLAPPED())
    finally:
        api.CloseHandle(h)


def take_lock_now(api: _Api, lock: Path) -> Callable[[], None] | None:
    """The app-instance lock at `lock` (S0176, BL-0100), tried once: `LockFileEx(LOCKFILE_EXCLUSIVE_LOCK |
    LOCKFILE_FAIL_IMMEDIATELY)` over the whole file, made if it is missing, on a handle no child inherits and that
    shares no deletion. Held: the call that closes the handle (which lets go of the lock); held by another handle:
    None; a link (a reparse point) at the name, or any other failure: `OSError`. The caller holds the app folder
    (`open_folder`), so `lock` is in it."""
    h = _open(api, lock, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ_WRITE, FILE_FLAG_OPEN_REPARSE_POINT, OPEN_ALWAYS)
    taken = False
    try:
        taken = _lock_now(api, h, lock)
    finally:
        if not taken:  # held by another handle, or the try raised: only a held lock keeps its handle
            api.CloseHandle(h)
    if not taken:
        return None

    def close() -> None:
        api.CloseHandle(h)

    return close


def _lock_now(api: _Api, h: int, lock: Path) -> bool:
    """`take_lock_now`'s try on the open handle `h`: taken, or held by another handle (False); else `OSError`."""
    if _attributes(api, h) & FILE_ATTRIBUTE_REPARSE_POINT:
        raise OSError(errno.ELOOP, "a link stands at the lock's name", str(lock))
    if api.LockFileEx(h, LOCKFILE_EXCLUSIVE_LOCK | LOCKFILE_FAIL_IMMEDIATELY, 0, WHOLE_FILE, WHOLE_FILE, OVERLAPPED()):
        return True
    code = ctypes.get_last_error()
    if code == ERROR_LOCK_VIOLATION:
        return False
    raise _error("LockFileEx", lock, code)


__all__ = [
    "Api",
    "NotRegularError",
    "attributes",
    "close",
    "create_new",
    "flush",
    "held_app_folder",
    "hold",
    "identity",
    "identity_at",
    "list_names",
    "make_dir",
    "open_dir",
    "open_folder",
    "open_in",
    "read_at_most",
    "read_in",
    "remote",
    "remove_entry",
    "rename_open",
    "reopen_folder",
    "sync_folder",
    "take_lock_now",
    "wait_lock",
    "write",
]
