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

**Damaged or passing** (round 4, V4-1): a record is damaged when it is not a regular file, is a link (`ELOOP` and its
kin at the open), is over `MAX_RECORD_BYTES` or does not decode; any other error opening or reading it is a passing one
(`Unreadable(passing=True)`): the list is `TRAIL_UNREADABLE` (retryable), never "damaged", and it is never moved.

**Names:** the key must pass `trail.valid_name` and the change id `trail.valid_change_id` (a uuid7's shape) before any
file call (else the write refuses and the read answers no record): no request's id names another path.

**Windows** (refuse first, IMP-0075): the writer refuses (`TrailUnavailableError("ENOTSUP")`) and the reader finds
nothing, so an apply there is `TRAIL_UNAVAILABLE` and saves nothing; BL-0407 builds it with ADR-0069's rules. No apply
is reachable there before S-W2's promotion.

**Stated limits:** a crash after the temporary file's create and before its removal leaves the temporary file (at
most one record's bytes per crash; the scan ignores it; the next session's first save removes it, S0244); the
set-aside folder is never trimmed, and a set-aside that fails after making a change's folder leaves that folder empty,
so after `MAX_SET_ASIDE_TRIES` such failures that change can no longer be set aside; a folder with no permissions put
at a record's name fails its open with `EACCES` and is told passing, never set aside (S0240 round 5, DS5 F1 and V5 F2;
owner, 2026-12-05: "Never trim, state both (Recommended)": both need a disk fault or another program in the app
folder); the trail needs a
file system with hard links (the app folder's own: APFS, ext4 and the like), else every write refuses
(`TRAIL_UNAVAILABLE`, refuse first); a lasting error that is not damage (a record whose permission was taken away)
is told as a passing one (retry, then report a problem), never set aside; nothing but Finzytrack writes in its app
folder (ADR-0062), so a folder swapped for another real folder between the `mkdir` and the `open` by another program
is not looked for.
"""

from __future__ import annotations

import contextlib
import errno
import os
import stat
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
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
"""The errors opening a record that mean the name holds no record of ours (S0240 round 4, V4-1)."""
MAX_SET_ASIDE_TRIES: Final = 100
"""The most names tried for one change's set-aside folder (`<change_id>`, then `<change_id>.2` ...)."""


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
    link: Callable[..., None] = os.link
    rename: Callable[..., None] = os.rename


def _errno_name(e: OSError) -> str:
    return errno.errorcode.get(e.errno or 0, "EIO")


@dataclass(frozen=True, slots=True)
class TrailFiles:
    """The trail's adapter over the app folder (the module's docstring). Holds nothing that changes (INV-10)."""

    app: AppFolder
    calls: FileCalls = field(default_factory=FileCalls)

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
            pending = _read(folder, pending_name(change_id))
            outcome = _read(folder, outcome_name(change_id))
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
                pending = _read(folder, pending_name(change_id)) if pending_name(change_id) in names else None
                outcome = _read(folder, outcome_name(change_id)) if outcome_name(change_id) in names else None
                reviewed = _marker(folder, marker_name(change_id)) if marker_name(change_id) in names else False
                read = _decoded(change_id, pending, outcome)
                size = sum(len(b) for b in (pending, outcome) if isinstance(b, bytes))
                kept.append(keep(ScannedChange(change_id, read.pending, read.outcome, reviewed, size)))
            return tuple(kept)
        finally:
            os.close(folder)

    def set_aside(self, workspace: str, change_ids: tuple[str, ...]) -> int:
        """Move the damaged records of each named change, read again here, out of the trail (the module's docstring)."""
        if sys.platform == "win32" or not valid_name(workspace):
            return 0  # BL-0407: no trail on Windows; a key outside the name rule names no folder
        try:
            folder = self._activity(workspace, make=False)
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
                    change_id, _read(folder, pending_name(change_id)), _read(folder, outcome_name(change_id))
                )
                which = set_aside_names(ScannedChange(change_id, read.pending, read.outcome, None))
                if not which:
                    continue  # it reads whole now, is gone, or failed for a passing reason: never moved
                if aside is None:
                    aside = self._folder(folder, SET_ASIDE)
                self._move(folder, aside, change_id, which)
                moved += 1
            if aside is not None:
                self.calls.sync(aside)
                self.calls.sync(folder)
        except OSError as e:
            raise TrailUnavailableError(_errno_name(e)) from None
        else:
            return moved
        finally:
            if aside is not None:
                with contextlib.suppress(OSError):
                    os.close(aside)
            with contextlib.suppress(OSError):
                os.close(folder)

    def trim(self, workspace: str, change_ids: tuple[str, ...]) -> tuple[int, int]:
        """Delete the named changes' records and the leftover temporary files (the module's docstring, "The trim")."""
        if sys.platform == "win32" or not valid_name(workspace):
            return 0, 0  # BL-0407: no trail on Windows; a key outside the name rule names no folder
        try:
            folder = self._activity(workspace, make=False)
        except OSError as e:
            raise TrailUnavailableError(_errno_name(e)) from None
        if folder is None:
            return 0, 0
        c = self.calls
        try:
            names = frozenset(c.listdir(folder))
            ids = [i for i in dict.fromkeys(change_ids) if valid_change_id(i) and pending_name(i) in names]
            first = [n for i in ids for n in (outcome_name(i), marker_name(i)) if n in names]
            for name in first:
                _remove(c, folder, name)
            if first:
                c.sync(folder)  # F-B: the outcomes' removal is durable before any pending record goes
            for i in ids:
                _remove(c, folder, pending_name(i))
            parts = 0
            for name in sorted(n for n in names if _leftover(n)):
                try:
                    c.unlink(name, dir_fd=folder)
                except OSError:
                    continue  # not a file (a folder), or gone: a temporary name is no record, so no failure
                parts += 1
            if ids or parts:
                c.sync(folder)
        except OSError as e:
            raise TrailUnavailableError(_errno_name(e)) from None
        finally:
            with contextlib.suppress(OSError):
                os.close(folder)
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
        if sys.platform == "win32" or not valid_name(workspace):
            return frozenset()
        try:
            folder = self._activity(workspace, make=False)
        except OSError:
            return None
        if folder is None:
            return frozenset()
        try:
            try:
                aside = self.calls.open(SET_ASIDE, _folder_flags(), dir_fd=folder)
            except FileNotFoundError:
                return frozenset()
            except OSError:
                return None
            try:
                return _held(self.calls, aside)
            finally:
                os.close(aside)
        finally:
            os.close(folder)

    def _folder(self, parent: int, name: str) -> int:
        """A descriptor on the folder `name` in `parent`, made (mode 0700, synced in its parent) if missing; opened
        `O_NOFOLLOW`, so a link or a file at the name raises `OSError`."""
        c = self.calls
        made = False
        try:
            c.mkdir(name, FOLDER_MODE, dir_fd=parent)
            made = True
        except FileExistsError:
            pass
        fd = c.open(name, _folder_flags(), dir_fd=parent)
        if made:
            try:
                c.sync(parent)
            except OSError:
                os.close(fd)
                raise
        return fd

    def _move(self, folder: int, aside: int, change_id: str, which: tuple[str, ...]) -> None:
        """Move the change's files `which` names into a new folder of its own in `aside` (the module's docstring)."""
        c = self.calls
        for n in range(1, MAX_SET_ASIDE_TRIES + 1):
            name = change_id if n == 1 else f"{change_id}.{n}"
            try:
                c.mkdir(name, FOLDER_MODE, dir_fd=aside)
            except FileExistsError:
                continue
            break
        else:
            raise OSError(errno.EEXIST, "every set-aside name is taken")
        target = c.open(name, _folder_flags(), dir_fd=aside)
        try:
            names = {
                "pending": pending_name(change_id),
                "outcome": outcome_name(change_id),
                "marker": marker_name(change_id),
            }
            for record in (names[w] for w in which):
                try:
                    c.rename(record, record, src_dir_fd=folder, dst_dir_fd=target)
                except FileNotFoundError:
                    continue
            c.sync(target)
        finally:
            os.close(target)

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
        part = name + PART
        try:
            try:
                fd = c.open(
                    part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, FILE_MODE, dir_fd=folder
                )
            except OSError as e:
                raise TrailUnavailableError(_errno_name(e)) from None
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
            except OSError as e:
                with contextlib.suppress(OSError):
                    c.unlink(part, dir_fd=folder)
                if linked:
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


def _remove(calls: FileCalls, folder: int, name: str) -> None:
    """Delete one record file of a trimmed change; one gone meanwhile is no failure."""
    with contextlib.suppress(FileNotFoundError):
        calls.unlink(name, dir_fd=folder)


def _leftover(name: str) -> bool:
    """A record's leftover temporary name `<change_id>.pending.json.part` or `<change_id>.outcome.json.part` (S0240
    round 3's atomic writer); no other name, a review marker's included."""
    if not name.endswith(PART):
        return False
    record = name[: -len(PART)]
    return any(record.endswith(sfx) and valid_change_id(record[: -len(sfx)]) for sfx in (PENDING, OUTCOME))


def _held(calls: FileCalls, aside: int) -> frozenset[str] | None:
    """The change ids whose folder in `aside` (`<change_id>` or `<change_id>.<n>`, opened `O_NOFOLLOW`) holds one of the
    change's record names; other names, and a folder holding no record (a move that failed), count for nothing."""
    try:
        names = calls.listdir(aside)
    except OSError:
        return None
    held: set[str] = set()
    for name in names:
        change_id, _, n = name.partition(".")
        if not valid_change_id(change_id) or (n and not n.isdecimal()):
            continue
        try:
            sub = calls.open(name, _folder_flags(), dir_fd=aside)
        except OSError as e:
            if e.errno in (errno.ENOTDIR, errno.ELOOP):
                continue  # not a folder of ours
            return None
        try:
            inside = calls.listdir(sub)
        except OSError:
            return None
        finally:
            os.close(sub)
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
    module's docstring)."""
    if sys.platform == "win32":  # pragma: no cover (POSIX only: `read` answers no record on Windows, BL-0407)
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
