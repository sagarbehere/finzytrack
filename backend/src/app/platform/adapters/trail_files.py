"""The activity trail's files (S0238; `design/specs/shared-layer.md` §3.2, T8; the adapter of `app.platform.trail`).

**Where:** `<app_local_data>/local/<key>/activity/`, beside the engine's `journal/` and `backups/` of the same key
(ADR-0017: machine-local). Each change has `<change_id>.pending.json` and, once its job ended,
`<change_id>.outcome.json`.

**The writer**, POSIX, every step through a descriptor of the app folder that is still the object the start made
durable (`AppFolder.open`, as `app_files`):
1. `local`, `<key>` and `activity` are each made if missing (`mkdir` relative to its parent's descriptor, mode 0700)
   and then opened `O_DIRECTORY | O_NOFOLLOW` relative to it: a link at any of the three names refuses (`ELOOP`,
   `ENOTDIR`), so nothing is written through one; a folder this call made is made durable by syncing its parent;
2. the record is created `O_CREAT | O_EXCL | O_NOFOLLOW | O_WRONLY`, mode 0600: any entry at the name (a record, a
   link, a FIFO) refuses, so a record is written once and never rewritten (a `change_id` collision cannot overwrite
   one); its bytes are written whole and synced (`full_sync`), the file closed, then the folder synced;
3. a failure after the create removes the partial file (best effort; one left behind reads as `Unreadable`, so
   `unknown`, never a status it does not hold). Every failure raises `TrailUnavailableError` with the errno's name.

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
never a shorter list). Names of other shapes are not changes (Finzytrack alone writes here, ADR-0062: a stated limit). A
record file's modification time orders a record that cannot be read.

**Names:** the key must pass `trail.valid_name` and the change id `trail.valid_change_id` (a uuid7's shape) before any
file call (else the write refuses and the read answers no record): no request's id names another path.

**Windows** (refuse first, IMP-0075): the writer refuses (`TrailUnavailableError("ENOTSUP")`) and the reader finds
nothing, so an apply there is `TRAIL_UNAVAILABLE` and saves nothing; BL-0407 builds it with ADR-0069's rules. No apply
is reachable there before S-W2's promotion.

**Stated limits:** a crash between the create and the end of the write leaves a torn record (`Unreadable`: the status
is `unknown`); nothing but Finzytrack writes in its app folder (ADR-0062), so a folder swapped for another real folder
between the `mkdir` and the `open` by another program is not looked for.
"""

from __future__ import annotations

import contextlib
import errno
import os
import stat
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Final

from app.platform.adapters.app_folder import AppFolder, full_sync
from app.platform.adapters.windows_pending import NotOnWindowsError
from app.platform.engine import AppFolderChangedError
from app.platform.trail import (
    MAX_RECORD_BYTES,
    OutcomeRecord,
    PendingRecord,
    ScannedChange,
    TrailRead,
    TrailUnavailableError,
    Unreadable,
    decode_outcome,
    decode_pending,
    encode_outcome,
    encode_pending,
    valid_change_id,
    valid_name,
)

__all__ = ["ACTIVITY", "LOCAL", "FileCalls", "TrailFiles", "marker_name", "outcome_name", "pending_name"]

LOCAL: Final = "local"
ACTIVITY: Final = "activity"
FILE_MODE: Final = 0o600
FOLDER_MODE: Final = 0o700
PENDING: Final = ".pending.json"
OUTCOME: Final = ".outcome.json"
MARKER: Final = ".reviewed"


def pending_name(change_id: str) -> str:
    return f"{change_id}{PENDING}"


def outcome_name(change_id: str) -> str:
    return f"{change_id}{OUTCOME}"


def marker_name(change_id: str) -> str:
    return f"{change_id}{MARKER}"


def _decoded(change_id: str, pending: bytes | Unreadable | None, outcome: bytes | Unreadable | None) -> TrailRead:
    return TrailRead(
        pending if pending is None or isinstance(pending, Unreadable) else decode_pending(pending, change_id),
        outcome if outcome is None or isinstance(outcome, Unreadable) else decode_outcome(outcome, change_id),
    )


def _folder_flags() -> int:
    if sys.platform == "win32":  # pragma: no cover (POSIX only: the callers refuse first on Windows, BL-0407)
        raise NotOnWindowsError
    return os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | os.O_NOFOLLOW | os.O_CLOEXEC


@dataclass(frozen=True, slots=True)
class FileCalls:
    """The system calls the writer makes, replaceable so a test can fail any of them (as `app_files.Calls`)."""

    mkdir: Callable[..., None] = os.mkdir
    open: Callable[..., int] = os.open
    write: Callable[[int, memoryview], int] = os.write
    sync: Callable[[int], None] = full_sync
    unlink: Callable[..., None] = os.unlink
    listdir: Callable[[int], list[str]] = os.listdir


def _errno_name(e: OSError) -> str:
    return errno.errorcode.get(e.errno or 0, "EIO")


@dataclass(frozen=True, slots=True)
class TrailFiles:
    """The trail's adapter over the app folder (the module's docstring). Holds nothing that changes (INV-10)."""

    app: AppFolder
    calls: FileCalls = field(default_factory=FileCalls)

    def write_pending(self, workspace: str, record: PendingRecord) -> None:
        self._create(workspace, record.change_id, pending_name(record.change_id), encode_pending(record))

    def write_outcome(self, workspace: str, record: OutcomeRecord) -> None:
        self._create(workspace, record.change_id, outcome_name(record.change_id), encode_outcome(record))

    def read(self, workspace: str, change_id: str) -> TrailRead:
        if sys.platform == "win32" or not (valid_name(workspace) and valid_change_id(change_id)):
            return TrailRead(None, None)
        try:
            folder = self._activity(workspace, make=False)
        except OSError:
            # S0238 round 1 (V1, F1, SF1; INV-22): a folder that is there but cannot be opened (a link at its name,
            # a file, a permission taken away, no descriptor left, an I/O error, the app folder replaced) hides
            # records it may hold: both are "cannot tell", never "no record"
            return TrailRead(Unreadable(), Unreadable())
        if folder is None:
            return TrailRead(None, None)  # a folder of the three is missing: this trail holds no record
        try:
            pending, _ = _read(folder, pending_name(change_id))
            outcome, _ = _read(folder, outcome_name(change_id))
        finally:
            os.close(folder)
        return _decoded(change_id, pending, outcome)

    def scan[T](self, workspace: str, keep: Callable[[ScannedChange], T]) -> tuple[T, ...] | Unreadable:
        """Every change of the trail, each handed to `keep` (the module's docstring)."""
        if sys.platform == "win32" or not valid_name(workspace):
            return ()  # BL-0407: no trail on Windows; a key outside the name rule names no folder
        try:
            folder = self._activity(workspace, make=False)
        except OSError:
            return Unreadable()  # a folder that is there but cannot be opened hides its changes (V1)
        if folder is None:
            return ()  # a folder of the three is missing: this trail holds no change
        try:
            try:
                names = frozenset(self.calls.listdir(folder))
            except OSError:
                return Unreadable()  # never a shorter list
            kept: list[T] = []
            for change_id in _changes(names):
                pending, at_p = (
                    _read(folder, pending_name(change_id)) if pending_name(change_id) in names else (None, None)
                )
                outcome, at_o = (
                    _read(folder, outcome_name(change_id)) if outcome_name(change_id) in names else (None, None)
                )
                reviewed = _marker(folder, marker_name(change_id)) if marker_name(change_id) in names else False
                read = _decoded(change_id, pending, outcome)
                kept.append(keep(ScannedChange(change_id, read.pending, read.outcome, reviewed, at_p or at_o)))
            return tuple(kept)
        finally:
            os.close(folder)

    # -- the writer ---------------------------------------------------------------------------------------------------

    def _create(self, workspace: str, change_id: str, name: str, data: bytes) -> None:
        if sys.platform == "win32":
            raise TrailUnavailableError("ENOTSUP")  # BL-0407
        if not (valid_name(workspace) and valid_change_id(change_id)):
            raise TrailUnavailableError("EINVAL")
        if len(data) > MAX_RECORD_BYTES:
            raise TrailUnavailableError("EFBIG")
        try:
            folder = self._activity(workspace, make=True)
        except OSError as e:
            raise TrailUnavailableError(_errno_name(e)) from None
        if folder is None:  # pragma: no cover (`make=True` answers a folder or raises)
            raise TrailUnavailableError("ENOENT")
        c = self.calls
        try:
            try:
                fd = c.open(
                    name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, FILE_MODE, dir_fd=folder
                )
            except OSError as e:
                raise TrailUnavailableError(_errno_name(e)) from None
            try:
                try:
                    view = memoryview(data)
                    while view:
                        view = view[c.write(fd, view) :]
                    c.sync(fd)
                finally:
                    os.close(fd)
                c.sync(folder)
            except OSError as e:
                with contextlib.suppress(OSError):
                    c.unlink(name, dir_fd=folder)
                raise TrailUnavailableError(_errno_name(e)) from None
        finally:
            with contextlib.suppress(OSError):
                os.close(folder)

    def _activity(self, workspace: str, *, make: bool) -> int | None:
        """A descriptor on `local/<key>/activity/`, every name opened without following a link; made when `make`
        (each folder made synced in its parent). None when a folder is missing and `make` is False. Raises `OSError`
        (`AppFolderChangedError` included) otherwise."""
        try:
            current = self.app.open()
        except AppFolderChangedError as e:  # raised before any folder of ours is looked for: a read reads Unreadable
            raise OSError(e.errno or errno.ESTALE, "the app folder changed") from None
        c = self.calls
        held: int | None = current  # the descriptor this call must close if it does not hand it back
        try:
            for name in (LOCAL, workspace, ACTIVITY):
                made = False
                if make:
                    try:
                        c.mkdir(name, FOLDER_MODE, dir_fd=current)
                        made = True
                    except FileExistsError:
                        pass
                try:
                    nxt = c.open(name, _folder_flags(), dir_fd=current)
                except FileNotFoundError:
                    if make:
                        raise
                    return None
                parent, current, held = current, nxt, nxt
                try:
                    if made:  # `O_DIRECTORY` opened only a folder; one this call made is synced in its parent
                        c.sync(parent)
                finally:
                    os.close(parent)
            held = None
            return current
        finally:
            if held is not None:
                with contextlib.suppress(OSError):
                    os.close(held)


def _changes(names: frozenset[str]) -> list[str]:
    """The change ids of the listed names: a valid id with a pending or an outcome record (a marker alone is none)."""
    ids: set[str] = set()
    for name in names:
        for suffix in (PENDING, OUTCOME):
            if name.endswith(suffix) and valid_change_id(name[: -len(suffix)]):
                ids.add(name[: -len(suffix)])
    return sorted(ids)


def _marker(folder: int, name: str) -> bool | None:
    """A listed review marker: a regular file is "reviewed"; anything else at the name, or an error, cannot be told."""
    try:
        st = os.stat(name, dir_fd=folder, follow_symlinks=False)
    except FileNotFoundError:
        return False  # gone since the listing
    except OSError:
        return None
    return True if stat.S_ISREG(st.st_mode) else None


def _modified(st: os.stat_result) -> datetime | None:
    """The file's modification time, or None when it is outside the calendar (S0240 round 1, DS V-4, RT-1: a time
    set before year 1 or after 9999 is that record's own state, never the whole list's failure)."""
    ns = st.st_mtime_ns
    try:
        return datetime.fromtimestamp(ns // 1_000_000_000, UTC).replace(microsecond=(ns // 1000) % 1_000_000)
    except (OverflowError, OSError, ValueError):
        return None


def _read(folder: int, name: str) -> tuple[bytes | Unreadable | None, datetime | None]:
    """The bytes at `name` (None: not there; `Unreadable`: the module's docstring) and the file's modification time
    when it could be read."""
    if sys.platform == "win32":  # pragma: no cover (POSIX only: `read` answers no record on Windows, BL-0407)
        raise NotOnWindowsError
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=folder)
    except FileNotFoundError:
        return None, None
    except OSError:
        return Unreadable(), None  # a link at the name (`ELOOP`), a folder we may not read: never followed
    try:
        st = os.fstat(fd)
        when = _modified(st)
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_RECORD_BYTES:
            return Unreadable(), when
        chunks: list[bytes] = []
        left = MAX_RECORD_BYTES + 1
        while left > 0:
            chunk = os.read(fd, left)
            if not chunk:
                break
            chunks.append(chunk)
            left -= len(chunk)
        data = b"".join(chunks)
        return (Unreadable() if len(data) > MAX_RECORD_BYTES else data), when
    except OSError:
        return Unreadable(), None
    finally:
        os.close(fd)
