"""The session store's file calls (`app.platform.sessions`; A-import B.2 "The session", B.3 "Session store"; S0307).

Three kinds of file, each with one rule, under `<app_local_data>/local/<key>/<family folder>/<session_id>/`:

- **written once** (`write_new`: a source's drafts and their index, an answer, an ended session's answer): the bytes
  go to `<name>.part`, made new (`O_EXCL`, no link followed, mode 0600), written, synced and renamed to `<name>`, then
  the folder synced; a stop asked for meanwhile removes the temporary and writes nothing (`Stopped`);
- **appended** (`append`: the edits): one `write` of whole lines at the end (`O_APPEND`), then synced, and its folder
  synced (a rewrite of the file whose folder was not synced would take the new lines with it, S1515 RT-3); a crash may
  leave the last line torn, which the store drops whole (`cut`: the file cut back to its last line break); a write or
  sync that fails cuts the file back to its length before, so a raised append added nothing;
- **replaced** (`replace`: the snapshot `session.json`, and a fold's new drafts and edits): as written once, but
  renamed over the old file, so the name holds the old bytes or the new, never a mix.

**In place, not synced** (`NotDurable`, S0307 fix round 1, F1/RT-1): when the rename (or the append, and its cut back
then failed too) has happened and only the sync after it fails, the call raises `NotDurable`: the new bytes are at
the name and every later read sees them, so its caller never removes what it just put in place; only a power loss
before the next sync (`sync` asks for one) could still undo it.

A session's folder is made under a temporary name and renamed into place (`publish_folder`), so a session appears
whole with its first call; one being removed is renamed out first (`retire_folder`), so a crash never shows half of
one. Names that start with `.` are never sessions.

**Who writes here:** only Finzytrack (ADR-0062: one instance per app folder), and inside it only the store, one call
per session at a time (its queue). So a link, a folder or a file of another kind at a session's name, or a file where
a folder belongs (`ENOTDIR`), is not repaired: it is refused as unreadable (`NotRegular`) at every open, whatever the
OS answers (`ELOOP`, `EISDIR`, or Windows' `EACCES` for a folder, told from a real `EACCES` by `lstat`, S0316); `kind`
tells a session's folder from a link at its name. No path and no file text goes into a log (INV-23).

**Stated limits:** the calls are path-based, not relative to held descriptors as the trail's are (S0238, S0246):
something replacing a session's parent folders while the app runs, or a session's own folder between its check and
its use, is outside this store's contract (refuse first, IMP-0075: nothing but Finzytrack writes in its app folder).
On Windows a whole-file read shares reading, writing and deleting (`windows_files.read_shared`), a read of part of a
file does not (a fold's removal of an old generation a page reads then fails, and a later fold removes it), and a
folder is synced as the app folder's files are (`app_folder.sync_folder`: `FlushFileBuffers` on the folder).
Something other than a file at a temporary `<name>.part` (made only by an outside writer, ADR-0062) makes every write
of `<name>` fail with the OS's error while the session still reads, so it is never listed damaged (S0316 verifier
V3). On Windows the whole-file read refuses every reparse point, so a regular session file carrying a reparse tag that
is no link (deduplication, a cloud placeholder) reads as damaged; the app folder is local app data, outside sync
tools (ADR-0062; S0316 verifier's question).
"""

from __future__ import annotations

import contextlib
import errno
import os
import secrets
import shutil
import stat
import sys
from collections.abc import Callable, Generator, Iterable, Iterator
from pathlib import Path
from typing import BinaryIO, Final

from app.platform.adapters.app_folder import full_sync, sync_folder

__all__ = [
    "PART",
    "NotDurable",
    "NotRegular",
    "Stopped",
    "append",
    "cut",
    "entries",
    "kind",
    "lines",
    "listed",
    "opened",
    "publish_folder",
    "read",
    "read_at",
    "read_block",
    "remove",
    "replace",
    "retire_folder",
    "size",
    "size_of",
    "sweep",
    "sync",
    "write_new",
]

PART: Final = ".part"
FILE_MODE: Final = 0o600
FOLDER_MODE: Final = 0o700


def _flags(*names: str) -> int:
    """The open flags of this OS among `names` (O_NOFOLLOW and O_NONBLOCK are POSIX's, O_BINARY Windows')."""
    out = 0
    for name in names:
        out |= getattr(os, name, 0)
    return out


class NotRegular(OSError):
    """A name in a session's folder holds something other than a regular file (a link, a folder, a FIFO)."""


class Stopped(Exception):
    """A write was stopped by its caller's stop check before its file was in place: nothing was written."""


class NotDurable(OSError):
    """The change is in place (renamed, or appended and not cut back) but the sync after it failed: every later read
    sees it, so it is made (the module's docstring)."""


NOT_REGULAR_ERRNOS: Final = ("ELOOP", "ENXIO", "ENOTDIR", "EISDIR")
"""What `open` answers for a link (`O_NOFOLLOW`), a socket or FIFO, a file where a folder belongs, and a folder opened
for writing (by name: an OS may lack one)."""


def _not_regular(path: Path, e: OSError) -> bool:
    """Whether the failed open of `path` met something other than a regular file: one of `NOT_REGULAR_ERRNOS`, or any
    other failure (Windows answers `EACCES` for a folder, S0316) on a name that `lstat` shows is not a regular file.
    A failure on a regular file (a real `EACCES`), or when the `lstat` fails too, is a real error and stays one."""
    if any(e.errno == getattr(errno, name, None) for name in NOT_REGULAR_ERRNOS):
        return True
    try:
        return not stat.S_ISREG(os.lstat(path).st_mode)
    except OSError:
        return False


def _open(path: Path, flags: int) -> int:
    """`os.open` of a session file; `NotRegular` when the name holds something other than a regular file."""
    try:
        return os.open(path, flags, FILE_MODE)
    except FileNotFoundError:
        raise
    except OSError as e:
        if _not_regular(path, e):
            raise NotRegular(path.name) from e
        raise


def _open_read(path: Path) -> int:
    fd = _open(path, os.O_RDONLY | _flags("O_NOFOLLOW", "O_NONBLOCK", "O_BINARY", "O_CLOEXEC"))
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise NotRegular(path.name)
    return fd


def kind(path: Path) -> str:
    """What is at `path`, not following a link: `none`, `folder`, `file` or `other` (a link, a FIFO); a file where a
    folder of the path belongs reads as `other`."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return "none"
    except NotADirectoryError:
        return "other"
    if stat.S_ISDIR(st.st_mode):
        return "folder"
    return "file" if stat.S_ISREG(st.st_mode) else "other"


def entries(folder: Path) -> list[str]:
    """Every name in `folder`, hidden ones too; empty when it is not there."""
    try:
        return os.listdir(folder)
    except FileNotFoundError:
        return []


def read(path: Path, most: int | None = None) -> bytes | None:
    """The file's bytes (at most `most`), or None when nothing is at its name. `NotRegular` for another kind."""
    if sys.platform == "win32":  # pragma: no cover (Windows runner): a read never blocks a writer's rename
        from app.platform.adapters import windows_files  # Windows only

        try:
            # the buffer is sized from the file (a file that grew since is read whole: twice its size and more)
            limit = most if most is not None else 2 * os.lstat(path).st_size + 65536
            return windows_files.read_shared(path, limit)
        except FileNotFoundError:
            return None
        except windows_files.NotRegularError as e:
            raise NotRegular(path.name) from e
        except OSError as e:  # a folder: `CreateFileW` refuses it with `EACCES` (S0316)
            if _not_regular(path, e):
                raise NotRegular(path.name) from e
            raise
    if kind(path) == "other":
        raise NotRegular(path.name)
    try:
        fd = _open_read(path)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as f:
        return f.read() if most is None else f.read(most)


def read_at(path: Path, offset: int, most: int) -> bytes:
    """At most `most` bytes of the file from `offset` (a page of drafts, a line found by its index)."""
    if kind(path) == "other":
        raise NotRegular(path.name)
    fd = _open_read(path)
    with os.fdopen(fd, "rb") as f:
        f.seek(offset)
        return f.read(most)


@contextlib.contextmanager
def opened(path: Path) -> Generator[BinaryIO | None]:
    """The file opened once for reading, or None when nothing is at its name: every read through it (`read_block`,
    `size_of`) reads one file, even when the name is replaced meanwhile (S0307 fix round 3, V2-1/RT2-1: a fold rewrites
    the edits while a read of their tail is under way). On Windows the open file keeps a replace of its name from
    happening; the fold's rewrite then fails, which it allows."""
    if kind(path) == "other":
        raise NotRegular(path.name)
    try:
        fd = _open_read(path)
    except FileNotFoundError:
        yield None
        return
    with os.fdopen(fd, "rb") as f:
        yield f


def size_of(f: BinaryIO) -> int:
    """The size of the file `opened` holds."""
    return os.fstat(f.fileno()).st_size


def read_block(f: BinaryIO, offset: int, most: int) -> bytes:
    """At most `most` bytes from `offset` of the file `opened` holds."""
    f.seek(offset)
    return f.read(most)


def lines(path: Path) -> Iterator[bytes]:
    """The file's lines, streamed (a fold reads a source's drafts this way: one line held at a time)."""
    if kind(path) == "other":
        raise NotRegular(path.name)
    fd = _open_read(path)
    with os.fdopen(fd, "rb") as f:
        yield from f


def size(path: Path) -> int:
    """The file's size; 0 when nothing is there."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return 0
    except NotADirectoryError as e:
        raise NotRegular(path.name) from e
    if not stat.S_ISREG(st.st_mode):
        raise NotRegular(path.name)
    return st.st_size


def _write_part(folder: Path, name: str, chunks: Iterable[bytes], stop: Callable[[], bool]) -> Path:
    part = folder / (name + PART)
    with contextlib.suppress(FileNotFoundError):
        os.unlink(part)  # a crash's leftover: removed, never opened (a link there is removed itself)
    fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _flags("O_NOFOLLOW", "O_BINARY", "O_CLOEXEC"), FILE_MODE)
    written = False
    try:
        _copy(fd, chunks, stop)
        full_sync(fd)
        written = True
    finally:
        os.close(fd)
        if not written:  # a failure or a stop: the temporary goes, nothing is at the name
            with contextlib.suppress(OSError):
                os.unlink(part)
    return part


def _copy(fd: int, chunks: Iterable[bytes], stop: Callable[[], bool]) -> None:
    with os.fdopen(fd, "wb", closefd=False) as f:
        for chunk in chunks:
            if stop():
                raise Stopped
            f.write(chunk)


def _never() -> bool:
    return False


def write_new(folder: Path, name: str, chunks: Iterable[bytes], stop: Callable[[], bool] = _never) -> None:
    """`name` written once (the module's docstring); `FileExistsError` when something is at the name already;
    `NotDurable` when it is in place but the folder's sync failed."""
    target = folder / name
    if os.path.lexists(target):
        raise FileExistsError(name)
    part = _write_part(folder, name, chunks, stop)
    _rename(part, target, replacing=False)
    _synced(folder)


def replace(folder: Path, name: str, chunks: Iterable[bytes]) -> None:
    """`name` replaced whole (the module's docstring): the old bytes or the new at every moment; `NotDurable` when the
    new bytes are in place but the folder's sync failed."""
    part = _write_part(folder, name, chunks, _never)
    _rename(part, folder / name, replacing=True)
    _synced(folder)


def _synced(folder: Path) -> None:
    """The folder synced after a rename in it: a failure now is `NotDurable` (the rename has happened)."""
    try:
        sync_folder(folder)
    except OSError as e:
        raise NotDurable(e.errno, "the change is in place, its folder's sync failed") from e


def _rename(part: Path, target: Path, *, replacing: bool) -> None:
    moved = False
    try:
        (os.replace if replacing else os.rename)(part, target)
        moved = True
    finally:
        if not moved:
            with contextlib.suppress(OSError):
                os.unlink(part)


def remove(folder: Path, name: str) -> None:
    """`name` removed from `folder` when it is there (a fold's old generation, a crashed fold's leftover); a failure
    is left for a later fold (no snapshot names the file)."""
    with contextlib.suppress(OSError):
        (folder / name).unlink(missing_ok=True)


def append(path: Path, data: bytes) -> None:
    """Whole lines `data` added at the end in one write, then the file and its folder synced. A failed write or sync
    cuts the file back to its length before and raises (nothing added); when the cut fails too, `NotDurable` (some or
    all of `data` is in place)."""
    fd = _open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | _flags("O_NOFOLLOW", "O_BINARY", "O_CLOEXEC"))
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise NotRegular(path.name)
        try:
            view = memoryview(data)
            while view:
                view = view[os.write(fd, view) :]
            full_sync(fd)
            sync_folder(path.parent)
        except OSError as e:
            try:
                os.ftruncate(fd, st.st_size)  # one writer per session: the length before is this call's start
                full_sync(fd)
            except OSError as cut_failed:
                if os.fstat(fd).st_size > st.st_size:
                    raise NotDurable(e.errno, "the lines are in place, their sync failed") from cut_failed
            raise
    finally:
        os.close(fd)


def sync(path: Path) -> None:
    """The file and its folder synced: what a read finds at the name now survives a power loss."""
    fd = _open(path, os.O_WRONLY | _flags("O_NOFOLLOW", "O_BINARY", "O_CLOEXEC"))
    try:
        full_sync(fd)
    finally:
        os.close(fd)
    sync_folder(path.parent)


def cut(path: Path, length: int) -> None:
    """The file cut back to `length` bytes (a torn last line dropped), then synced."""
    fd = _open(path, os.O_WRONLY | _flags("O_NOFOLLOW", "O_BINARY", "O_CLOEXEC"))
    try:
        os.ftruncate(fd, length)
        full_sync(fd)
    finally:
        os.close(fd)


def publish_folder(parent: Path, name: str, fill: Callable[[Path], None], prefix: str) -> None:
    """A new folder `name` in `parent`, filled by `fill` under a temporary name (`.<prefix>-<name>.part`, the prefix
    naming whose creates may sweep it, `sweep`) and then renamed into place."""
    parent.mkdir(mode=FOLDER_MODE, parents=True, exist_ok=True)
    part = parent / f".{prefix}-{name}{PART}"
    if os.path.lexists(part):
        shutil.rmtree(part)
    part.mkdir(mode=FOLDER_MODE)
    published = False
    try:
        fill(part)
        os.rename(part, parent / name)
        published = True
    finally:
        if not published:
            shutil.rmtree(part, ignore_errors=True)
    _synced(parent)


def retire_folder(parent: Path, name: str) -> None:
    """The session folder `name` renamed out of the listing, then removed (a crash leaves only a hidden name)."""
    gone = parent / ("." + name + ".gone")
    if os.path.lexists(gone):
        shutil.rmtree(gone)
    os.rename(parent / name, gone)
    sync_folder(parent)
    shutil.rmtree(gone, ignore_errors=True)


HOLD: Final = ".hold"


def hide_folder(parent: Path, name: str) -> Path:
    """The session folder `name` renamed out of the listing as `.<name>.<nonce>.hold`, synced; its new path, which only
    this holder knows, so a hold is put back or removed only by the one that made it (S1012 verifier r3, F-R3-1: a
    stale release never removes another's hold of the same folder). A create's sweep never removes a held folder: it
    puts it back under its name when that is free (a crash's leftover, or a release still looking, which then finds it
    back and keeps it; verifier r2, F-R2-3)."""
    held = parent / f".{name}.{secrets.token_hex(8)}{HOLD}"
    os.rename(parent / name, held)
    sync_folder(parent)
    return held


def unhide_folder(parent: Path, name: str, held: Path) -> None:
    """The hold `held` (`hide_folder`'s path) put back under `name` (never over another), synced."""
    target = parent / name
    if os.path.lexists(target):
        raise FileExistsError(name)
    os.rename(held, target)
    sync_folder(parent)


def remove_hidden(held: Path) -> bool:
    """The hold `held` (`hide_folder`'s path) removed: renamed to `<it>.gone` (which a sweep finishes), then removed;
    whether it went (False when a sweep put it back meanwhile: it stays)."""
    gone = held.with_name(held.name.removesuffix(HOLD) + ".gone")
    try:
        os.rename(held, gone)
    except OSError:
        return False
    shutil.rmtree(gone, ignore_errors=True)
    return True


def modified_at(path: Path) -> float:
    """When the file was last written, in seconds since the epoch (not money: a file's time)."""
    return os.stat(path, follow_symlinks=False).st_mtime


def sweep(parent: Path, prefix: str) -> None:
    """Hidden leftovers of a crash removed: folders being removed, and folders being made under `prefix`; a held
    folder (`hide_folder`) is put back under its name, never removed. A create
    sweeps only its own owner's prefix, since only that owner's creates (one at a time, its creation turn) make them:
    another owner's create may be filling its folder now."""
    try:
        names = os.listdir(parent)
    except FileNotFoundError:
        return
    for name in names:
        if name.endswith(".gone") or (name.startswith(f".{prefix}-") and name.endswith(PART)):
            shutil.rmtree(parent / name, ignore_errors=True)
        elif name.startswith(".") and name.endswith(HOLD):
            session = name[1 : -len(HOLD)].rsplit(".", 1)[0]  # `.<name>.<nonce>.hold`
            with contextlib.suppress(OSError):  # its name taken, or put back meanwhile: it stays held for now
                unhide_folder(parent, session, parent / name)


def listed(parent: Path) -> list[str]:
    """The names in `parent` that may be sessions (none hidden); empty when the folder is not there."""
    try:
        return sorted(n for n in os.listdir(parent) if not n.startswith("."))
    except FileNotFoundError:
        return []
