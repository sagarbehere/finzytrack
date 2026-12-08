"""The activity trail's files (S0238; `design/specs/shared-layer.md` §3.2, T8; the adapter of `app.platform.trail`).

**Where:** `<app_local_data>/local/<key>/activity/`, beside the engine's `journal/` and `backups/` of the same key
(ADR-0017: machine-local). Each change has `<change_id>.pending.json` and, once its job ended,
`<change_id>.outcome.json`.

**The writer**, POSIX, every step through a descriptor of the app folder that is still the object the start made
durable (`AppFolder.open`, as `app_files`):
1. `local`, `<key>` and `activity` are each made if missing (`mkdir` relative to its parent's descriptor, mode 0700)
   and then opened `O_DIRECTORY | O_NOFOLLOW` relative to it: a link at any of the three names refuses (`ELOOP`,
   `ENOTDIR`), so nothing is written through one; a folder this call made is made durable by syncing its parent;
2. the record must read back: its bytes are decoded again before any file call, and a record the reader would refuse
   (a flag or a commodity the engine's protocol took but the codec does not) is never written (S0240 round 3, F4);
3. **atomic** (S0240 round 3; owner, 2026-12-05: "Atomic + way out now"): the bytes go to a temporary name beside
   the record, `<record>.part` (not a change's name, so the scan never lists it), created `O_CREAT | O_EXCL |
   O_NOFOLLOW | O_WRONLY`, mode 0600, written whole and synced (`full_sync`), closed; then **linked** to the record's
   name (`linkat`, no link followed). A link refuses an existing name (a record, a link, a FIFO), so a record is
   written once and never rewritten (a `change_id` collision cannot overwrite one). The temporary name is removed and
   the folder synced. So a crash at any step leaves either no record or the whole record, never a torn one;
4. a failure removes the temporary file, and the record when this call linked it (best effort). Every failure raises
   `TrailUnavailableError` with the errno's name.

**The reader** opens the same three folders `O_DIRECTORY | O_NOFOLLOW` and each record `O_RDONLY | O_NOFOLLOW |
O_NONBLOCK`. Only a name that is not there means "no record": a missing folder, or a missing record file. Anything else
that keeps a record from being read is `Unreadable` (S0238 round 1, V1; INV-22): at a folder (a link, a file, a
permission taken away, no descriptor left, an I/O error, the app folder replaced) both records are; at a record (a
link, a FIFO, a folder, a file over `MAX_RECORD_BYTES`, an error) that record is.

**The scan** (S0240, `changes.list`): the activity folder opened as the reader does, its names listed once
(`FileCalls.listdir`), then each change's records read one at a time and handed to the caller's `keep`, so only what it
keeps is held. A change is a change id of the app's shape (a uuid7: `trail.valid_change_id`) with `.pending.json` or
`.outcome.json`; its marker `.reviewed` is told by `lstat` (a file: reviewed; another kind or an error: cannot tell). A
missing folder is an empty trail; a folder that is there but cannot be opened or listed is `Unreadable` (V1's rule:
never a shorter list). Names of other shapes are not changes (Finzytrack alone writes here, ADR-0062: a stated limit).

**Set aside** (S0240 round 3, `changes.set_aside_damaged`; round 4, the owner's "Move only damaged records
(Recommended)"): each named change is read again, and the files `trail.set_aside_names` names are moved by `renameat`
(which moves the name and never follows a link) into `activity/set-aside/<change_id>/` (a new folder made for it,
`<change_id>.<n>` when that name is taken), so nothing is overwritten and nothing deleted: a damaged pending record with
its outcome and marker, a damaged outcome alone (its readable pending record stays), an outcome with no pending record.
A change whose read failed for a passing reason is never moved. The pending record moves first: a stop part way leaves
an outcome alone, which is damaged and moved by the next call. Each folder is opened `O_NOFOLLOW` (a link at
`set-aside` refuses before any move) and synced after its moves. `set_aside_count` counts the changes with a record in
`set-aside` (a folder of ours holding a record), `set_aside_holds` tells one.

**The trim** (S0244, BL-0410; the owner's "1000 changes, 256 MB (Recommended)"; `trail.trimmed` chooses, the save
job calls it under the trail's lock at the first save of a session in a workspace, so no record is being written or
moved): the folder is listed once; for each named change whose pending record is listed, its outcome and review
marker are deleted, then the folder is synced (two removals in one folder are ordered on disk only by a sync between
them), then its pending record; so a stop or a power loss leaves a pending record alone (`unknown`), never an outcome
alone (damaged: the list would refuse). A failure before the pending records go deletes none of them. Then each
leftover temporary name `<change_id>.pending.json.part` or `<change_id>.outcome.json.part` (S0240 round 3: a crash
mid-write) is removed (one that is not a file is left, no failure), and the folder is synced. Nothing else in the
folder is touched, `set-aside/` never. The records are not read again before they go: the save job's scan read them
whole a moment before, under the same lock, and nothing but Finzytrack writes in its app folder (ADR-0062).

**The review markers** (S0254, S-U2 U2-3, T4; `changes.mark_reviewed`, called under the trail's lock): the folder is
opened as the writer opens it (no folder is made: no trail, no change to mark) and listed once. Only a change whose
pending record is listed then is answered at all (one the trim deleted since the caller's scan is in neither answer, and
gets no marker: a marker alone would never be removed; round 1, RT F2: the changes reviewed by rule, the window's own
saves, are counted by the same rule, never made; fix round 2, RT2-F1: a change the scan saw a marker of is sent to the
create like any other, so it is counted from the marker on disk, never from the scan's word). Each other named change
gets `<change_id>.reviewed`, created `O_CREAT | O_EXCL | O_NOFOLLOW | O_WRONLY`, mode 0600, empty and closed, with no
sync of its own (it holds no byte to tear); an existing entry refuses the create, a link included, never followed: a
regular file listed under the marker's exact name is already reviewed (success, untouched); anything else (a folder, a
link, a FIFO, or a name the volume folds to it, as `.REVIEWED` where case is ignored: round 1, verifier F2) is "not
marked", as is a create the system refuses (the batch goes on). The folder is synced once after the batch; when that
sync fails, each marker this call made is answered as it reads back (a regular file: marked), so the answer is what is
on disk when it is given (round 1, RT F1: no takeback, which could itself fail or not be durable); a marker a crash then
loses, as one lost before the sync, only shows its change "Not reviewed" again, the safe direction. No record is opened,
moved or removed. A folder that cannot be opened for writing or listed raises `TrailUnavailableError`, nothing made.

**Damaged or passing** (round 4, V4-1): a record is damaged when it is not a regular file, is a link (`ELOOP` and its
kin at the open), is over `MAX_RECORD_BYTES` or does not decode; any other error opening or reading it is a passing one
(`Unreadable(passing=True)`): the list is `TRAIL_UNREADABLE` (retryable), never "damaged", and it is never moved.

**Names:** the key must pass `trail.valid_name` and the change id `trail.valid_change_id` (a uuid7's shape) before any
file call (else the write refuses and the read answers no record): no request's id names another path.

**One set of rules, two forms of the calls** (S0246, BL-0407): the writer, the reader, the scan, the set-aside, the
trim and the review markers above are written once over a folder port (`_Folders`): `_PosixFolders` makes today's
descriptor calls through `FileCalls`, `_WindowsFolders` the handle-relative calls of `windows_files` through
`WinCalls`, so which names, in which order and what is damaged are the same on both.

**On Windows** (S0246; owner, 2026-12-05: "the trail on Windows is needed for parity"; ADR-0069's rules, as
`app_files`' Windows path, S0185):
- the app folder is held without delete sharing, its identity checked against the start's (`windows_files.hold`:
  another object, gone, or not ours to judge: nothing done); an app folder on a network share is refused before any
  effect for every write, set-aside and trim (`ENOTSUP`, `TRAIL_UNAVAILABLE`, as `app_files`; a share refuses a
  folder's flush, S0136); reads and the scan write nothing and are not refused;
- `local`, `<key>`, `activity` and `set-aside` are each made (`FILE_CREATE`, any entry at the name refuses) and opened
  relative to their parent's handle with `FILE_DIRECTORY_FILE | FILE_OPEN_REPARSE_POINT`, held without delete
  sharing (so neither it nor any folder above it can be renamed or removed while it is held, probed: ADR-0069); a
  file there refuses (`ENOTDIR`), a junction, a folder link or any other reparse point is refused by its attributes
  (`ELOOP`), never entered;
- **atomic create-once:** `<record>.part` made new (`FILE_CREATE` with `FILE_OPEN_REPARSE_POINT`, sharing reading
  only, written through), written whole, flushed (`FlushFileBuffers`), then **renamed to the record's name through the
  handle that wrote it, without `ReplaceIfExists`** (the engine's exclusive rename: an existing name, of any kind,
  refuses it untouched; probed on NTFS, ReFS, FAT32 and exFAT, ADR-0069), the handle closed and the folder flushed
  (opened again for adding a file). No lookup by name stands between the flushed bytes and the rename, and no hard
  link is needed, so the POSIX limit "a file system with hard links" does not apply there. A failure before the
  rename removes the temporary (after its handle is closed); a failed flush of the folder after it removes the record
  (best effort), as the POSIX writer does after its link;
- the reader opens each record as the entry itself (`FILE_OPEN_REPARSE_POINT`, sharing everything): a folder, a link,
  a junction or any reparse point at the name, or a file over `MAX_RECORD_BYTES`, is damaged; any other error opening
  or reading it is a passing one; a marker is "reviewed" when its entry is neither a folder nor a reparse point; a
  marker is made by `create_new` (`FILE_CREATE` with `FILE_OPEN_REPARSE_POINT`: any entry at the name refuses, a
  reparse point included) and its handle closed, with no write and no flush of its own; the folder flushed once after
  the batch (S0254);
- the scan lists the folder through its handle (`windows_files.list_names`); the set-aside moves each record by
  opening the entry itself with delete access and renaming it, without `ReplaceIfExists`, into its new folder (made
  `FILE_CREATE`), never following a link; the trim removes each entry as itself (`windows_files.remove_entry`: POSIX
  semantics where the volume has them, else delete-on-close; a folder at a temporary name refuses and is left).
**Stated limits on Windows:** FAT32 and exFAT keep no metadata log, so a power cut during a record's rename may keep
the temporary name or the record's or, as FAT itself may, both (engine-jobs §6.8 "Limit (Windows durability)"); on
FAT32, exFAT and ReFS (no `FILE_SUPPORTS_POSIX_UNLINK_RENAME`) a removal is delete-on-close, so a removed outcome that
another handle holds open (an antivirus scan, or Finzytrack's own list reading it, which takes no lock) keeps its name
until that handle closes, and a power cut in that moment after its pending record went leaves an outcome alone
(damaged: the list refuses and offers the set-aside); a junction or a folder link at a trimmed change's record or
marker name refuses its removal (`EISDIR`), so every trim fails until it is removed by hand, as a folder at a marker's
name does on POSIX (only another program makes one, ADR-0062; S0246 data-safety red team F2); exFAT may answer the
listing of an empty folder "not found" (it keeps no `.` and `..` entries), which the list tells as a folder it cannot
read (`TRAIL_UNREADABLE`) until a record is there (not run); that the folder's flush makes a rename durable is
relied on, not documented by Microsoft, and not power-cut tested (ADR-0069). The Windows calls themselves run only on
the Windows runner (`tests/platform/test_trail_windows.py`, the manual CI run's `backend-windows` job, ADR-0060);
`tests/platform/test_trail_windows_fake.py` runs this module's Windows form over a model of them on every OS.

**Stated limits:** a crash after the temporary file's create and before its removal leaves the temporary file (at
most one record's bytes per crash; the scan ignores it; the next session's first save removes it, S0244); the
set-aside folder is never trimmed, and a set-aside that fails after making a change's folder leaves that folder empty,
so after `MAX_SET_ASIDE_TRIES` such failures that change can no longer be set aside; a folder with no permissions put
at a record's name fails its open with `EACCES` and is told passing, never set aside (S0240 round 5, DS5 F1 and V5 F2;
owner, 2026-12-05: "Never trim, state both (Recommended)": both need a disk fault or another program in the app
folder); on POSIX the trail needs a file system with hard links (the app folder's own: APFS, ext4 and the like), else
every write refuses (`TRAIL_UNAVAILABLE`, refuse first); a lasting error that is not damage (a record whose permission
was taken away) is told as a passing one (retry, then report a problem), never set aside; nothing but Finzytrack
writes in its app folder (ADR-0062), so a folder swapped for another real folder between the `mkdir` and the `open` by
another program is not looked for.
"""

from __future__ import annotations

import contextlib
import errno
import functools
import os
import stat
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Final, Literal, Protocol

from app.platform.adapters.app_folder import AppFolder, full_sync
from app.platform.adapters.windows_pending import NotOnWindowsError
from app.platform.engine import AppFolderChangedError
from app.platform.trail import (
    MAX_RECORD_BYTES,
    OutcomeRecord,
    PendingRecord,
    ReviewMarks,
    ScannedChange,
    TrailRead,
    TrailUnavailableError,
    Unreadable,
    decode_outcome,
    decode_pending,
    encode_outcome,
    encode_pending,
    set_aside_names,
    valid_change_id,
    valid_name,
)

__all__ = [
    "ACTIVITY",
    "LOCAL",
    "PART",
    "SET_ASIDE",
    "FileCalls",
    "TrailFiles",
    "WinCalls",
    "marker_name",
    "outcome_name",
    "pending_name",
]

LOCAL: Final = "local"
ACTIVITY: Final = "activity"
FILE_MODE: Final = 0o600
FOLDER_MODE: Final = 0o700
PENDING: Final = ".pending.json"
OUTCOME: Final = ".outcome.json"
MARKER: Final = ".reviewed"
PART: Final = ".part"
"""The suffix of a record's temporary name while it is written (S0240 round 3): never a change's name."""
SET_ASIDE: Final = "set-aside"
"""The folder in `activity/` that holds the changes set aside as damaged (S0240 round 3): never a change's name."""
DAMAGE_AT_OPEN: Final = frozenset({errno.ELOOP, errno.EMLINK, errno.ENXIO, errno.EOPNOTSUPP})
"""The errors opening a record that mean the name holds no record of ours (S0240 round 4, V4-1; POSIX)."""
MAX_SET_ASIDE_TRIES: Final = 100
"""The most names tried for one change's set-aside folder (`<change_id>`, then `<change_id>.2` ...)."""
FILE_ATTRIBUTE_DIRECTORY: Final = 0x10
FILE_ATTRIBUTE_REPARSE_POINT: Final = 0x400
"""Windows' file attributes (`FILE_BASIC_INFO.FileAttributes`) the Windows form judges an entry by (S0246)."""


def pending_name(change_id: str) -> str:
    return f"{change_id}{PENDING}"


def outcome_name(change_id: str) -> str:
    return f"{change_id}{OUTCOME}"


def marker_name(change_id: str) -> str:
    return f"{change_id}{MARKER}"


def _listed_marker(fs: _Folders, folder: int, change_id: str) -> bool | None:
    """The change's review marker as the scan tells it (S0263 fix round 1, verifier V2): only an entry listed under the
    marker's exact name counts (S0254 round 1, F2: a name the volume folds to it is not one); a listing that fails
    cannot tell."""
    try:
        names = fs.listdir(folder)
    except OSError:
        return None
    name = marker_name(change_id)
    return fs.marker(folder, name) if name in names else False


def _decoded(change_id: str, pending: bytes | Unreadable | None, outcome: bytes | Unreadable | None) -> TrailRead:
    return TrailRead(
        pending if pending is None or isinstance(pending, Unreadable) else decode_pending(pending, change_id),
        outcome if outcome is None or isinstance(outcome, Unreadable) else decode_outcome(outcome, change_id),
    )


def _folder_flags() -> int:
    if sys.platform == "win32":  # pragma: no cover (POSIX only: Windows takes `_WindowsFolders`)
        raise NotOnWindowsError
    return os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | os.O_NOFOLLOW | os.O_CLOEXEC


@dataclass(frozen=True, slots=True)
class FileCalls:
    """The system calls the POSIX form makes, replaceable so a test can fail any of them (as `app_files.Calls`)."""

    mkdir: Callable[..., None] = os.mkdir
    open: Callable[..., int] = os.open
    write: Callable[[int, memoryview], int] = os.write
    sync: Callable[[int], None] = full_sync
    unlink: Callable[..., None] = os.unlink
    listdir: Callable[[int], list[str]] = os.listdir
    link: Callable[..., None] = os.link
    rename: Callable[..., None] = os.rename


@dataclass(frozen=True, slots=True)
class WinCalls:
    """The Windows calls the Windows form makes (S0246; `real_win_calls()`: `windows_files`' bindings), each relative to
    a handle, one name at a time; replaceable so a test can run the Windows form over a model of them on any OS and fail
    any of them. Every call raises `OSError` with an `errno` (`FileNotFoundError` when a name is not there,
    `FileExistsError` when a create or an exclusive rename meets any entry)."""

    hold_app: Callable[[AppFolder], int]
    """The app folder held without delete sharing, its identity checked (`AppFolderChangedError` otherwise)."""
    remote: Callable[[int], bool]
    """Whether the folder's volume is a network share."""
    make_dir: Callable[[int, str], None]
    """A new folder at the name (`FILE_CREATE`), its handle closed."""
    open_dir: Callable[[int, str], int]
    """The folder at the name, held without delete sharing, opened as itself (a file refuses: `ENOTDIR`)."""
    list_names: Callable[[int], list[str]]
    """The folder's names (not `.` and `..`)."""
    open_read: Callable[[int, str], int]
    """The entry at the name opened as itself for reading, sharing everything."""
    open_attributes: Callable[[int, str], int]
    """The entry at the name opened as itself for its attributes, sharing everything."""
    open_delete: Callable[[int, str], int]
    """The entry at the name opened as itself with delete access (for its rename), sharing everything."""
    attributes: Callable[[int], int]
    """The entry's file attributes."""
    read: Callable[[int, int], bytes]
    """At most that many bytes from the entry's start."""
    create_new: Callable[[int, str], int]
    """A new file at the name (`FILE_CREATE`, opened as itself), for writing and its rename, sharing reading only."""
    write: Callable[[int, bytes], int]
    flush: Callable[[int], None]
    """`FlushFileBuffers`."""
    rename: Callable[[int, str, int], None]
    """The entry the handle holds renamed to the name in the folder, without `ReplaceIfExists`."""
    remove: Callable[[int, str], None]
    """The entry at the name removed as itself; a folder refuses (`IsADirectoryError`)."""
    reopen_for_flush: Callable[[int], int]
    """The folder opened again relative to its own handle for adding a file (its flush needs it)."""
    close: Callable[[int], None]


def real_win_calls() -> WinCalls:
    """`windows_files`' bindings (Windows only)."""
    if sys.platform != "win32":  # pragma: no cover (Windows only; the statement lets pyright read the rest for it)
        raise NotOnWindowsError
    from app.platform.adapters import windows_files as w  # Windows only

    api = w.Api()
    p = functools.partial
    return WinCalls(
        hold_app=p(w.hold, api),
        remote=p(w.remote, api),
        make_dir=p(w.make_dir, api),
        open_dir=p(w.open_dir, api),
        list_names=p(w.list_names, api),
        open_read=lambda root, name: w.open_in(api, root, name, w.GENERIC_READ),
        open_attributes=lambda root, name: w.open_in(api, root, name, w.FILE_READ_ATTRIBUTES),
        open_delete=lambda root, name: w.open_in(api, root, name, w.DELETE),
        attributes=p(w.attributes, api),
        read=p(w.read_at_most, api),
        create_new=lambda root, name: w.create_new(api, name, dir_fd=root, share=w.FILE_SHARE_READ),
        write=p(w.write, api),
        flush=p(w.flush, api),
        rename=lambda h, name, folder: w.rename_open(api, h, name, dir_fd=folder, replace=False),
        remove=lambda root, name: w.remove_entry(api, name, dir_fd=root),
        reopen_for_flush=lambda h: w.reopen_folder(api, h, w.FILE_ADD_FILE),
        close=p(w.close, api),
    )


def _errno_name(e: OSError) -> str:
    return errno.errorcode.get(e.errno or 0, "EIO")


class _Folders(Protocol):
    """The trail's file operations, one form per OS (the module's docstring, "One set of rules"). A handle is an `int`
    (a POSIX descriptor or a Windows handle); every name is one entry of the folder it is relative to."""

    def app(self) -> int:
        """The app folder, still the object the start made durable (`AppFolderChangedError` otherwise)."""
        ...

    def writable(self, app: int) -> None:
        """Raise `OSError` when the trail may not be written there (Windows: a network share, refuse first)."""
        ...

    def mkdir(self, parent: int, name: str) -> None: ...
    def open_dir(self, parent: int, name: str) -> int: ...
    def listdir(self, folder: int) -> list[str]: ...
    def read(self, folder: int, name: str) -> bytes | Unreadable | None: ...
    def marker(self, folder: int, name: str) -> bool | None: ...
    def create(self, folder: int, name: str, data: bytes) -> None:
        """The record `name` created once and atomically with `data` (raises `OSError`, having cleaned up)."""
        ...

    def create_empty(self, folder: int, name: str) -> None:
        """An empty file made new at `name` (any entry there refuses: `FileExistsError`), never through a link, with
        no sync of its own (S0254: a review marker). Raises `OSError`."""
        ...

    def remove(self, folder: int, name: str) -> None: ...
    def move(self, source: int, name: str, target: int) -> None: ...
    def sync(self, folder: int) -> None: ...
    def close(self, h: int) -> None: ...


@dataclass(frozen=True, slots=True)
class _PosixFolders:
    """The POSIX form: descriptors, through `FileCalls` (S0238-S0244, unchanged call for call)."""

    folder: AppFolder
    calls: FileCalls

    def app(self) -> int:
        return self.folder.open()

    def writable(self, app: int) -> None:
        return None  # no refusal of its own on POSIX: a write that cannot be made fails at its call

    def mkdir(self, parent: int, name: str) -> None:
        self.calls.mkdir(name, FOLDER_MODE, dir_fd=parent)

    def open_dir(self, parent: int, name: str) -> int:
        return self.calls.open(name, _folder_flags(), dir_fd=parent)

    def listdir(self, folder: int) -> list[str]:
        return self.calls.listdir(folder)

    def read(self, folder: int, name: str) -> bytes | Unreadable | None:
        return _read(folder, name)

    def marker(self, folder: int, name: str) -> bool | None:
        return _marker(folder, name)

    def create(self, folder: int, name: str, data: bytes) -> None:
        if sys.platform == "win32":  # pragma: no cover (POSIX only: Windows takes `_WindowsFolders`)
            raise NotOnWindowsError
        c = self.calls
        part = name + PART
        fd = c.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, FILE_MODE, dir_fd=folder)
        linked = False
        try:
            try:
                view = memoryview(data)
                while view:
                    view = view[c.write(fd, view) :]
                c.sync(fd)
            finally:
                os.close(fd)
            # the whole record appears at its name at once; an existing name refuses (`EEXIST`), untouched
            c.link(part, name, src_dir_fd=folder, dst_dir_fd=folder, follow_symlinks=False)
            linked = True
            with contextlib.suppress(OSError):
                c.unlink(part, dir_fd=folder)
            c.sync(folder)
        except OSError:
            with contextlib.suppress(OSError):
                c.unlink(part, dir_fd=folder)
            if linked:
                with contextlib.suppress(OSError):
                    c.unlink(name, dir_fd=folder)
            raise

    def create_empty(self, folder: int, name: str) -> None:
        if sys.platform == "win32":  # pragma: no cover (POSIX only: Windows takes `_WindowsFolders`)
            raise NotOnWindowsError
        # `O_EXCL` refuses any entry at the name, a link included, and never follows one (`EEXIST`)
        fd = self.calls.open(
            name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, FILE_MODE, dir_fd=folder
        )
        with contextlib.suppress(OSError):
            os.close(fd)  # the file is made: a failed close changes nothing on disk

    def remove(self, folder: int, name: str) -> None:
        self.calls.unlink(name, dir_fd=folder)

    def move(self, source: int, name: str, target: int) -> None:
        # `renameat` moves the name and never follows a link; the target folder is new, so nothing there is replaced
        self.calls.rename(name, name, src_dir_fd=source, dst_dir_fd=target)

    def sync(self, folder: int) -> None:
        self.calls.sync(folder)

    def close(self, h: int) -> None:
        os.close(h)


@dataclass(frozen=True, slots=True)
class _WindowsFolders:
    """The Windows form: handles, through `WinCalls` (the module's docstring, "On Windows")."""

    folder: AppFolder
    calls: WinCalls

    def app(self) -> int:
        return self.calls.hold_app(self.folder)

    def writable(self, app: int) -> None:
        if self.calls.remote(app):  # refuse first (IMP-0075), as `app_files`: a share refuses a folder's flush
            raise OSError(errno.ENOTSUP, "the app folder is on a network share")

    def mkdir(self, parent: int, name: str) -> None:
        self.calls.make_dir(parent, name)

    def open_dir(self, parent: int, name: str) -> int:
        c = self.calls
        h = c.open_dir(parent, name)
        try:
            attributes = c.attributes(h)
        except OSError:
            _close(self, h)
            raise
        if attributes & FILE_ATTRIBUTE_REPARSE_POINT:  # a junction or a folder link: never entered
            _close(self, h)
            raise OSError(errno.ELOOP, "a link is at a folder's name")
        return h

    def listdir(self, folder: int) -> list[str]:
        return self.calls.list_names(folder)

    def read(self, folder: int, name: str) -> bytes | Unreadable | None:
        c = self.calls
        try:
            h = c.open_read(folder, name)
        except FileNotFoundError:
            return None
        except OSError:
            return Unreadable(passing=True)  # opened as the entry itself, a link never fails the open: may pass
        try:
            if c.attributes(h) & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT):
                return Unreadable()  # a folder, a link, a junction or any reparse point: no record of ours
            data = c.read(h, MAX_RECORD_BYTES + 1)
            return Unreadable() if len(data) > MAX_RECORD_BYTES else data
        except OSError:
            return Unreadable(passing=True)
        finally:
            _close(self, h)

    def marker(self, folder: int, name: str) -> bool | None:
        c = self.calls
        try:
            h = c.open_attributes(folder, name)
        except FileNotFoundError:
            return False  # gone since the listing
        except OSError:
            return None
        try:
            return None if c.attributes(h) & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT) else True
        except OSError:
            return None
        finally:
            _close(self, h)

    def create(self, folder: int, name: str, data: bytes) -> None:
        c = self.calls
        part = name + PART
        fh = c.create_new(folder, part)
        placed = False
        try:
            try:
                view = memoryview(data)
                while view:
                    view = view[c.write(fh, view.tobytes()) :]
                c.flush(fh)
                # through the handle that wrote it, so no lookup by name stands between the flushed bytes and the
                # rename; without `ReplaceIfExists`, so an existing name refuses (`EEXIST`), untouched
                c.rename(fh, name, folder)
                placed = True
            finally:  # before any removal: the handle shares no deletion
                _close(self, fh)
            self.sync(folder)
        except OSError:
            with contextlib.suppress(OSError):
                c.remove(folder, name if placed else part)
            raise

    def create_empty(self, folder: int, name: str) -> None:
        # `FILE_CREATE`, opened as itself: any entry at the name refuses (`FileExistsError`), a reparse point included
        _close(self, self.calls.create_new(folder, name))

    def remove(self, folder: int, name: str) -> None:
        self.calls.remove(folder, name)

    def move(self, source: int, name: str, target: int) -> None:
        c = self.calls
        h = c.open_delete(source, name)
        try:
            c.rename(h, name, target)  # the entry itself, never through a link; an existing name refuses
        finally:
            _close(self, h)

    def sync(self, folder: int) -> None:
        c = self.calls
        h = c.reopen_for_flush(folder)
        try:
            c.flush(h)
        finally:
            _close(self, h)

    def close(self, h: int) -> None:
        self.calls.close(h)


def _close(fs: _Folders, h: int) -> None:
    """Close a handle; a failed close changes nothing on disk."""
    with contextlib.suppress(OSError):
        fs.close(h)


@dataclass(frozen=True, slots=True)
class TrailFiles:
    """The trail's adapter over the app folder (the module's docstring). Holds nothing that changes (INV-10).
    `windows`: the Windows form over these calls on any OS (tests only; the product picks the form by its OS)."""

    app: AppFolder
    calls: FileCalls = field(default_factory=FileCalls)
    windows: WinCalls | None = None

    def _folders(self) -> _Folders:
        if self.windows is not None:
            return _WindowsFolders(self.app, self.windows)
        if sys.platform == "win32":
            return _WindowsFolders(self.app, real_win_calls())
        return _PosixFolders(self.app, self.calls)

    def write_pending(self, workspace: str, record: PendingRecord) -> None:
        data = encode_pending(record)
        if len(data) > MAX_RECORD_BYTES:
            raise TrailUnavailableError("EFBIG")
        if decode_pending(data, record.change_id) != record:  # F4: never write a record the reader refuses
            raise TrailUnavailableError("EINVAL")
        self._create(workspace, record.change_id, pending_name(record.change_id), data)

    def write_outcome(self, workspace: str, record: OutcomeRecord) -> None:
        data = encode_outcome(record)
        if decode_outcome(data, record.change_id) != record:
            raise TrailUnavailableError("EINVAL")
        self._create(workspace, record.change_id, outcome_name(record.change_id), data)

    def read(self, workspace: str, change_id: str) -> TrailRead:
        if not (valid_name(workspace) and valid_change_id(change_id)):
            return TrailRead(None, None, False)  # a name outside the rules names no file: no record, no marker
        fs = self._folders()
        try:
            folder = _activity(fs, workspace, make=False)
        except OSError:
            # S0238 round 1 (V1, F1, SF1; INV-22): a folder that is there but cannot be opened (a link at its name,
            # a file, a permission taken away, no descriptor left, an I/O error, the app folder replaced) hides
            # records it may hold: both are "cannot tell", never "no record"
            return TrailRead(Unreadable(), Unreadable(), None)  # its marker is hidden too (fix round 2, R2-F1)
        if folder is None:
            return TrailRead(None, None, False)  # a folder of the three is missing: no record and no marker
        try:
            pending = fs.read(folder, pending_name(change_id))
            outcome = fs.read(folder, outcome_name(change_id))
            reviewed = _listed_marker(fs, folder, change_id)
        finally:
            _close(fs, folder)
        read = _decoded(change_id, pending, outcome)
        return TrailRead(read.pending, read.outcome, reviewed)

    def scan[T](self, workspace: str, keep: Callable[[ScannedChange], T]) -> tuple[T, ...] | Unreadable:
        """Every change of the trail, each handed to `keep` (the module's docstring)."""
        if not valid_name(workspace):
            return ()  # a key outside the name rule names no folder
        fs = self._folders()
        try:
            folder = _activity(fs, workspace, make=False)
        except OSError:
            return Unreadable()  # a folder that is there but cannot be opened hides its changes (V1)
        if folder is None:
            return ()  # a folder of the three is missing: this trail holds no change
        try:
            try:
                names = frozenset(fs.listdir(folder))
            except OSError:
                return Unreadable()  # never a shorter list
            kept: list[T] = []
            for change_id in _changes(names):
                pending = fs.read(folder, pending_name(change_id)) if pending_name(change_id) in names else None
                outcome = fs.read(folder, outcome_name(change_id)) if outcome_name(change_id) in names else None
                reviewed = fs.marker(folder, marker_name(change_id)) if marker_name(change_id) in names else False
                read = _decoded(change_id, pending, outcome)
                size = sum(len(b) for b in (pending, outcome) if isinstance(b, bytes))
                kept.append(keep(ScannedChange(change_id, read.pending, read.outcome, reviewed, size)))
            return tuple(kept)
        finally:
            _close(fs, folder)

    def set_aside(self, workspace: str, change_ids: tuple[str, ...]) -> int:
        """Move the damaged records of each named change, read again here, out of the trail (the module's docstring)."""
        if not valid_name(workspace):
            return 0  # a key outside the name rule names no folder
        fs = self._folders()
        try:
            folder = _activity(fs, workspace, make=False, write=True)
        except OSError as e:
            raise TrailUnavailableError(_errno_name(e)) from None
        if folder is None:
            return 0
        aside: int | None = None
        moved = 0
        try:
            for change_id in change_ids:
                if not valid_change_id(change_id):
                    continue
                read = _decoded(
                    change_id, fs.read(folder, pending_name(change_id)), fs.read(folder, outcome_name(change_id))
                )
                which = set_aside_names(ScannedChange(change_id, read.pending, read.outcome, None))
                if not which:
                    continue  # it reads whole now, is gone, or failed for a passing reason: never moved
                if aside is None:
                    aside = _folder(fs, folder, SET_ASIDE)
                _move(fs, folder, aside, change_id, which)
                moved += 1
            if aside is not None:
                fs.sync(aside)
                fs.sync(folder)
        except OSError as e:
            raise TrailUnavailableError(_errno_name(e)) from None
        else:
            return moved
        finally:
            if aside is not None:
                _close(fs, aside)
            _close(fs, folder)

    def mark_reviewed(self, workspace: str, change_ids: tuple[str, ...], reviewed: tuple[str, ...] = ()) -> ReviewMarks:
        """Make the named changes' review markers (the module's docstring, "The review markers")."""
        if not valid_name(workspace):
            raise TrailUnavailableError("EINVAL")
        fs = self._folders()
        try:
            folder = _activity(fs, workspace, make=False, write=True)
        except OSError as e:
            raise TrailUnavailableError(_errno_name(e)) from None
        if folder is None:
            return ReviewMarks((), ())  # no trail: no change to mark
        try:
            try:
                names = frozenset(fs.listdir(folder))
            except OSError as e:
                raise TrailUnavailableError(_errno_name(e)) from None
            done: dict[str, bool] = {}
            made: list[str] = []
            for change_id, make in [*((c, False) for c in reviewed), *((c, True) for c in change_ids)]:
                if change_id in done or not valid_change_id(change_id) or pending_name(change_id) not in names:
                    continue  # asked twice, not a change's name, or the change left the trail since its scan
                if not make:
                    done[change_id] = True  # reviewed by rule (the window applied it) and still in the trail
                    continue
                name = marker_name(change_id)
                outcome = _mark(fs, folder, name, listed=name in names)
                done[change_id] = outcome != "not"
                if outcome == "made":
                    made.append(change_id)
            if made:
                try:
                    fs.sync(folder)
                except OSError:
                    # the answer is what is there now: a marker a power loss may still take back reads "Not
                    # reviewed" again on the next list, the safe direction (round 1, RT F1: no takeback)
                    for change_id in made:
                        done[change_id] = fs.marker(folder, marker_name(change_id)) is True
        finally:
            _close(fs, folder)
        return ReviewMarks(tuple(c for c, ok in done.items() if ok), tuple(c for c, ok in done.items() if not ok))

    def trim(self, workspace: str, change_ids: tuple[str, ...]) -> tuple[int, int]:
        """Delete the named changes' records and the leftover temporary files (the module's docstring, "The trim")."""
        if not valid_name(workspace):
            return 0, 0  # a key outside the name rule names no folder
        fs = self._folders()
        try:
            folder = _activity(fs, workspace, make=False, write=True)
        except OSError as e:
            raise TrailUnavailableError(_errno_name(e)) from None
        if folder is None:
            return 0, 0
        try:
            names = frozenset(fs.listdir(folder))
            ids = [i for i in dict.fromkeys(change_ids) if valid_change_id(i) and pending_name(i) in names]
            first = [n for i in ids for n in (outcome_name(i), marker_name(i)) if n in names]
            for name in first:
                _remove(fs, folder, name)
            if first:
                fs.sync(folder)  # F-B: the outcomes' removal is durable before any pending record goes
            for i in ids:
                _remove(fs, folder, pending_name(i))
            parts = 0
            for name in sorted(n for n in names if _leftover(n)):
                try:
                    fs.remove(folder, name)
                except OSError:
                    continue  # not a file (a folder), or gone: a temporary name is no record, so no failure
                parts += 1
            if ids or parts:
                fs.sync(folder)
        except OSError as e:
            raise TrailUnavailableError(_errno_name(e)) from None
        finally:
            _close(fs, folder)
        return len(ids), parts

    def set_aside_count(self, workspace: str) -> int | None:
        ids = self._aside_ids(workspace)
        return None if ids is None else len(ids)

    def set_aside_holds(self, workspace: str, change_id: str) -> bool | None:
        if not valid_change_id(change_id):
            return False
        ids = self._aside_ids(workspace)
        return None if ids is None else change_id in ids

    def _aside_ids(self, workspace: str) -> frozenset[str] | None:
        """The change ids with a record in the set-aside folder (None: a folder of it cannot be opened or listed)."""
        if not valid_name(workspace):
            return frozenset()
        fs = self._folders()
        try:
            folder = _activity(fs, workspace, make=False)
        except OSError:
            return None
        if folder is None:
            return frozenset()
        try:
            try:
                aside = fs.open_dir(folder, SET_ASIDE)
            except FileNotFoundError:
                return frozenset()
            except OSError:
                return None
            try:
                return _held(fs, aside)
            finally:
                _close(fs, aside)
        finally:
            _close(fs, folder)

    # -- the writer ---------------------------------------------------------------------------------------------------

    def _create(self, workspace: str, change_id: str, name: str, data: bytes) -> None:
        if not (valid_name(workspace) and valid_change_id(change_id)):
            raise TrailUnavailableError("EINVAL")
        if len(data) > MAX_RECORD_BYTES:
            raise TrailUnavailableError("EFBIG")
        fs = self._folders()
        try:
            folder = _activity(fs, workspace, make=True, write=True)
        except OSError as e:
            raise TrailUnavailableError(_errno_name(e)) from None
        if folder is None:  # pragma: no cover (`make=True` answers a folder or raises)
            raise TrailUnavailableError("ENOENT")
        try:
            fs.create(folder, name, data)
        except OSError as e:
            raise TrailUnavailableError(_errno_name(e)) from None
        finally:
            _close(fs, folder)


def _activity(fs: _Folders, workspace: str, *, make: bool, write: bool = False) -> int | None:
    """A handle on `local/<key>/activity/`, every name opened without following a link; made when `make` (each folder
    made synced in its parent). None when a folder is missing and `make` is False. `write`: refused first where the
    trail may not be written (`_Folders.writable`). Raises `OSError` (`AppFolderChangedError` included) otherwise."""
    try:
        current = fs.app()
    except AppFolderChangedError as e:  # raised before any folder of ours is looked for: a read reads Unreadable
        raise OSError(e.errno or errno.ESTALE, "the app folder changed") from None
    held: int | None = current  # the handle this call must close if it does not hand it back
    try:
        if write:
            fs.writable(current)
        for name in (LOCAL, workspace, ACTIVITY):
            made = False
            if make:
                try:
                    fs.mkdir(current, name)
                    made = True
                except FileExistsError:
                    pass
            try:
                nxt = fs.open_dir(current, name)
            except FileNotFoundError:
                if make:
                    raise
                return None
            parent, current, held = current, nxt, nxt
            try:
                if made:  # only a folder opened; one this call made is synced in its parent
                    fs.sync(parent)
            finally:
                _close(fs, parent)
        held = None
        return current
    finally:
        if held is not None:
            _close(fs, held)


def _folder(fs: _Folders, parent: int, name: str) -> int:
    """A handle on the folder `name` in `parent`, made (synced in its parent) if missing; a link or a file at the name
    raises `OSError`."""
    made = False
    try:
        fs.mkdir(parent, name)
        made = True
    except FileExistsError:
        pass
    h = fs.open_dir(parent, name)
    if made:
        try:
            fs.sync(parent)
        except OSError:
            _close(fs, h)
            raise
    return h


def _move(fs: _Folders, folder: int, aside: int, change_id: str, which: tuple[str, ...]) -> None:
    """Move the change's files `which` names into a new folder of its own in `aside` (the module's docstring)."""
    for n in range(1, MAX_SET_ASIDE_TRIES + 1):
        name = change_id if n == 1 else f"{change_id}.{n}"
        try:
            fs.mkdir(aside, name)
        except FileExistsError:
            continue
        break
    else:
        raise OSError(errno.EEXIST, "every set-aside name is taken")
    target = fs.open_dir(aside, name)
    try:
        names = {
            "pending": pending_name(change_id),
            "outcome": outcome_name(change_id),
            "marker": marker_name(change_id),
        }
        for record in (names[w] for w in which):
            try:
                fs.move(folder, record, target)
            except FileNotFoundError:
                continue
        fs.sync(target)
    finally:
        _close(fs, target)


def _changes(names: frozenset[str]) -> list[str]:
    """The change ids of the listed names: a valid id with a pending or an outcome record (a marker alone is none)."""
    ids: set[str] = set()
    for name in names:
        for suffix in (PENDING, OUTCOME):
            if name.endswith(suffix) and valid_change_id(name[: -len(suffix)]):
                ids.add(name[: -len(suffix)])
    return sorted(ids)


def _mark(fs: _Folders, folder: int, name: str, *, listed: bool) -> Literal["made", "there", "not"]:
    """One review marker (the module's docstring, "The review markers"): made new; a regular file already at the name,
    listed under its exact name (`listed`), is there (reviewed before); anything else at the name (another kind, or a
    name the volume folds to it, such as `.REVIEWED` on a volume that ignores case: round 1, verifier F2), or a create
    the system refused, is not marked."""
    try:
        fs.create_empty(folder, name)
    except FileExistsError:
        return "there" if listed and fs.marker(folder, name) is True else "not"
    except OSError:
        return "not"
    return "made"


def _remove(fs: _Folders, folder: int, name: str) -> None:
    """Delete one record file of a trimmed change; one gone meanwhile is no failure."""
    with contextlib.suppress(FileNotFoundError):
        fs.remove(folder, name)


def _leftover(name: str) -> bool:
    """A record's leftover temporary name `<change_id>.pending.json.part` or `<change_id>.outcome.json.part` (S0240
    round 3's atomic writer); no other name, a review marker's included."""
    if not name.endswith(PART):
        return False
    record = name[: -len(PART)]
    return any(record.endswith(sfx) and valid_change_id(record[: -len(sfx)]) for sfx in (PENDING, OUTCOME))


def _held(fs: _Folders, aside: int) -> frozenset[str] | None:
    """The change ids whose folder in `aside` (`<change_id>` or `<change_id>.<n>`, opened as itself) holds one of the
    change's record names; other names, and a folder holding no record (a move that failed), count for nothing."""
    try:
        names = fs.listdir(aside)
    except OSError:
        return None
    held: set[str] = set()
    for name in names:
        change_id, _, n = name.partition(".")
        if not valid_change_id(change_id) or (n and not n.isdecimal()):
            continue
        try:
            sub = fs.open_dir(aside, name)
        except OSError as e:
            if e.errno in (errno.ENOTDIR, errno.ELOOP):
                continue  # not a folder of ours
            return None
        try:
            inside = fs.listdir(sub)
        except OSError:
            return None
        finally:
            _close(fs, sub)
        if pending_name(change_id) in inside or outcome_name(change_id) in inside:
            held.add(change_id)
    return frozenset(held)


def _marker(folder: int, name: str) -> bool | None:
    """A listed review marker: a regular file is "reviewed"; anything else at the name, or an error, cannot be told."""
    try:
        st = os.stat(name, dir_fd=folder, follow_symlinks=False)
    except FileNotFoundError:
        return False  # gone since the listing
    except OSError:
        return None
    return True if stat.S_ISREG(st.st_mode) else None


def _read(folder: int, name: str) -> bytes | Unreadable | None:
    """The bytes at `name` (None: not there; `Unreadable`: damaged, or `passing` for an error that may pass; the
    module's docstring). POSIX."""
    if sys.platform == "win32":  # pragma: no cover (POSIX only: Windows takes `_WindowsFolders.read`)
        raise NotOnWindowsError
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=folder)
    except FileNotFoundError:
        return None
    except OSError as e:
        # a link at the name (`ELOOP`; `EMLINK` on the BSDs) or a socket (`ENXIO`, `EOPNOTSUPP`) is damage, never
        # followed; any other error (no descriptor, a permission, I/O) may pass (S0240 round 4, V4-1)
        return Unreadable(passing=e.errno not in DAMAGE_AT_OPEN)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_RECORD_BYTES:
            return Unreadable()
        chunks: list[bytes] = []
        left = MAX_RECORD_BYTES + 1
        while left > 0:
            chunk = os.read(fd, left)
            if not chunk:
                break
            chunks.append(chunk)
            left -= len(chunk)
        data = b"".join(chunks)
        return Unreadable() if len(data) > MAX_RECORD_BYTES else data
    except OSError:
        return Unreadable(passing=True)
    finally:
        os.close(fd)
