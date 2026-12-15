"""The app's machine-local folder at start (S0100, BL-0163 (a); `design/specs/engine-jobs.md` §6.1 step 8, §15;
ADR-0012 amendment of 2026-11-11).

Owner, 2026-11-10, in session: "Sidecar makes it once (Recommended)": "The sidecar creates the app folder at start and
syncs its parent once; if that fails, the app says so at start. The save and recovery then write and sync only inside
the app folder, never in or above its parent."

`prepare(path)` runs first in `app.main`, before the log (which lives in the folder): the folder itself is made if it
is missing (one `mkdir`, mode 0700: never its parents, which belong to the system), and its parent is synced at every
start, whether the folder was made now or by an earlier start that may have ended before its sync, so the folder's
entry is durable before any save writes its journal in it (a link at the path: the real folder's parent too, since the
save and recover-all follow it). The sync is the engine's `durable_sync` rule (engine-jobs §6.2): `F_FULLFSYNC` on
macOS, `fsync` where the volume refuses it, `fsync` elsewhere. Any failure is an `AppFolderRefusal` with its text
(`msg:start.app_folder`): the sidecar then exits before its handshake.

S0102 (BL-0244; owner, 2026-11-11: "BL-0244 slice in M1a (Recommended)"): `prepare` answers the folder's identity
`(st_dev, st_ino)` (links followed, as the save and recover-all follow them), an `AppFolder`; on Linux with the
folder's creation time too (`statx`'s birth time, S0125, BL-0262: ext4 gives a folder removed and made again at once
the freed inode number), as the engine asks it (`ledger_engine.fs.this_os.folder_identity`); on Windows the volume
serial and the file ID, with the file ID as `born` on NTFS and ReFS (S0129, `windows_files`), as the engine's Windows
adapter gives it (`port.folder_id`). Every process of ours that writes in the app folder later checks it against the
object it is about to write in (`AppFolder.open`: the sidecar's lock wait and the bytecode fill here, the engine with
`--app-folder-id`), so a folder removed while the app runs, or another folder put in its place, gets nothing of
ours: its entry was never made durable by our start.
"""

from __future__ import annotations

import ctypes
import errno
import os
import stat
import struct
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

from app.platform.adapters.windows_pending import NotOnWindowsError
from app.platform.engine import AppFolderChangedError
from app.platform.engine_paths import folder_of

FOLDER_MODE = 0o700


def directory_flags() -> int:
    """`os.open`'s flags for a folder read through its descriptor (`dir_fd`), never inherited by a child."""
    if sys.platform == "win32":
        raise NotOnWindowsError
    return os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | os.O_CLOEXEC


AT_EMPTY_PATH: Final = 0x1000
STATX_BTIME: Final = 0x800
STATX_BASIC: Final = 0x7FF


def _birth(fd: int) -> int | None:
    """Linux: the creation time in ns of the folder the descriptor `fd` holds, by `statx` (glibc 2.28), None where the
    file system keeps none; an error raises `OSError`."""
    try:
        statx = ctypes.CDLL(None, use_errno=True).statx
    except AttributeError:  # glibc before 2.28 (S0125 round 1, verifier F4): refused at start, never a crash
        raise OSError(errno.ENOTSUP, "glibc 2.28 or later is needed (statx)") from None
    buf = ctypes.create_string_buffer(256)  # `struct statx` (<linux/stat.h>)
    if statx(fd, b"", AT_EMPTY_PATH, STATX_BASIC | STATX_BTIME, buf) != 0:
        e = ctypes.get_errno()
        raise OSError(e, os.strerror(e))
    if not struct.unpack_from("<I", buf.raw, 0)[0] & STATX_BTIME:
        return None
    sec, nsec = struct.unpack_from("<qI", buf.raw, 80)
    return sec * 1_000_000_000 + nsec


def _identity_of_fd(fd: int) -> tuple[int, int, int | None]:
    st = os.fstat(fd)
    return st.st_dev, st.st_ino, _birth(fd) if sys.platform == "linux" else None


def _identity_at(path: Path) -> tuple[int, int, int | None]:
    """The identity of the folder at `path` now (links followed): on Linux through an `O_PATH` descriptor, which needs
    no right to read the folder, so one object answers every part; on Windows through a handle (the volume serial and
    the file ID, `windows_files.identity`; S0129); elsewhere `stat`."""
    if sys.platform == "win32":
        from app.platform.adapters import windows_files  # Windows only

        return windows_files.identity_at(path)
    if sys.platform == "linux":
        fd = os.open(path, os.O_PATH | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            return _identity_of_fd(fd)
        finally:
            os.close(fd)
    st = os.stat(path)
    return st.st_dev, st.st_ino, None


@dataclass(frozen=True, slots=True)
class AppFolder:
    """The app folder as the start made it durable: its path and its identity then. `born`: its creation time in ns
    on Linux (BL-0262), None on macOS (APFS reuses no inode number) and where the file system keeps none; on Windows
    (S0129) `dev` and `ino` are the volume serial and the file ID, and `born` the file ID again on NTFS and ReFS (never
    the creation time, which tunnelling repeats), the creation time on FAT32 and exFAT, as the engine computes it."""

    path: Path
    dev: int
    ino: int
    born: int | None = None

    @property
    def identity(self) -> tuple[int, int] | tuple[int, int, int]:
        return (self.dev, self.ino) if self.born is None else (self.dev, self.ino, self.born)

    @property
    def id_text(self) -> str:
        """`--app-folder-id`: `DEV:INO`, or `DEV:INO:BORN` with a creation time."""
        return ":".join(str(n) for n in self.identity)

    @classmethod
    def of(cls, path: Path) -> AppFolder:
        """The folder at `path` as it is now (links followed)."""
        return cls(path, *_identity_at(path))

    def open(self) -> int:
        """A descriptor on the folder, only while it is still the object of the start; the caller closes it and
        writes only through it (`dir_fd`). Gone, not a folder, another object, or a folder that cannot be opened to
        be judged (a permission taken away: fail closed, S0102 round 1, red team F6): `AppFolderChangedError`. POSIX
        only: on Windows the one writer of the sidecar's in the app folder, the bytecode fill, does not run (S0129),
        and the engine-lock wait holds the folder itself (`engine_lock`)."""
        if sys.platform == "win32":
            raise NotOnWindowsError
        try:
            fd = os.open(self.path, directory_flags())
        except OSError as e:
            raise AppFolderChangedError(
                e.errno, "the app folder is missing or cannot be read", str(self.path)
            ) from None
        try:
            now = AppFolder(self.path, *_identity_of_fd(fd))
        except OSError as e:
            os.close(fd)
            raise AppFolderChangedError(e.errno, "the app folder cannot be read", str(self.path)) from None
        if now.identity != self.identity:
            os.close(fd)
            raise AppFolderChangedError(errno.ESTALE, "the app folder was replaced", str(self.path))
        return fd

    def same_now(self) -> bool:
        """Whether the path names the object of the start now (a missing folder: no)."""
        try:
            return AppFolder(self.path, *_identity_at(self.path)).identity == self.identity
        except OSError:
            return False


type RefusalWhy = Literal["set_up", "not_ours", "not_private", "unchecked"]


@dataclass(frozen=True, slots=True)
class AppFolderRefusal:
    """The folder could not be made, made durable or kept private. `errno`: the system's answer, when it gave one.
    `why` (S0323 round 2, V2-1; owner, 2026-12-13: "Yes, option b"): "set_up", the folder could not be made or its
    parent synced (`msg:start.app_folder`); "not_ours", the folder, or an entry in it, belongs to another user account
    (`msg:start.app_folder_shared`); "not_private", the folder is the user's but group or others may write in it and
    Finzytrack could not stop that (`msg:start.app_folder_not_private`); "unchecked" (round 3), a folder in it could
    not be looked at, so who owns what is in it is not known (`msg:start.app_folder_unchecked`). `entry` (round 4,
    V4-2): where in the folder the walk met it, relative to the folder and as `shown_entry` writes it (the entry of
    another account; the folder that could not be made private; the folder that could not be looked inside); None
    for the app folder itself."""

    folder: str
    errno: int | None
    why: RefusalWhy = "set_up"
    entry: str | None = None

    @property
    def text(self) -> str:
        if self.why == "not_ours":
            return shared_text(self.folder, self.entry)
        answer = None if self.errno is None else os.strerror(self.errno)
        if self.why == "not_private":
            return not_private_text(self.folder, answer, self.entry)
        if self.why == "unchecked":
            return unchecked_text(self.folder, answer, self.entry)
        return refusal_text(self.folder, answer)


OPEN_TO_OTHERS: Final = 0o022
"""The mode bits by which the group or others may write: what the start takes away from the user's own folder."""


def others_may_change(owner: int, mode: int) -> bool:
    """POSIX: whether a folder or an app file with this owner and mode may be changed by another user account: it is
    not owned by the user running Finzytrack (`geteuid`), or its group or others may write it (S0323 round 1, red team
    RT-1). One rule, two remedies (round 2, V2-1): the app folder of the user's is made private at start (`prepare`),
    since a folder's write bits decide only what may be added from now on, and what another account added shows by
    its owner; a file whose bytes Finzytrack trusts (the AI app keys) is refused, never tightened, since its bytes may
    already have been changed in a way no check can see. Reading is not judged here: what may be read by others is
    each file's own rule (the run file's token, `app.mcp.bridge.kept_privately`, which applies this rule to folders).
    Windows: not checked (no mode bits; the app folder inherits the user profile's ACL), a stated limit. macOS: access
    control lists are not judged (S0323 round 3, V3-4): an entry that lets others add to a folder whose mode is
    private passes, a stated limit."""
    if sys.platform == "win32":
        return False
    return owner != os.geteuid() or bool(mode & OPEN_TO_OTHERS)


def shown_entry(name: str) -> str:
    """An entry's path relative to the app folder as a start text shows it (S0323 round 4, V4-2): a character that
    is not printable (a line break, a control character, a byte the file system's name did not decode) is written as
    its escape, so a name another account chose can never break the one line the shell reads (`app.main: refused:
    <text>`) or pass for words of the text."""
    return "".join(
        c if c.isprintable() else c.encode("unicode_escape", "backslashreplace").decode("ascii") for c in name
    )


def _where(folder: str, entry: str | None) -> str:
    return f"its data folder {folder}" if entry is None else f'"{entry}" in its data folder {folder}'


def shared_text(folder: str, entry: str | None = None) -> str:
    """`msg:start.app_folder_shared`: the app folder, or the entry `entry` in it, belongs to another user account.
    One advice for both (round 4, V4-2): what the user put there (Finzytrack once run as another user) is made theirs;
    what they did not is removed, never made theirs, since its bytes may be another account's."""
    return (
        f"Finzytrack cannot start: {_where(folder, entry)} belongs to another user account on this computer. If you "
        "put it there yourself, make your user account its owner; if not, remove it. Then open Finzytrack again."
    )


def not_private_text(folder: str, answer: str | None, entry: str | None = None) -> str:
    """`msg:start.app_folder_not_private`: other user accounts may write in the user's app folder, or the folder
    `entry` in it, and Finzytrack could not take that right away."""
    said = f" ({answer})" if answer else ""
    return (
        f"Finzytrack cannot start: other user accounts on this computer may change {_where(folder, entry)}, and "
        f"Finzytrack could not stop that{said}. Make sure only your user account may write in it, then open "
        "Finzytrack again."
    )


def unchecked_text(folder: str, answer: str | None, entry: str | None = None) -> str:
    """`msg:start.app_folder_unchecked`: the app folder, or the folder `entry` in it, could not be looked inside
    (S0323 round 3), so the start cannot tell whether another user account put something there. The advice fits
    each case (round 4, V4-4): a folder the user may not open, and a path too long for the system."""
    said = f" ({answer})" if answer else ""
    return (
        f"Finzytrack cannot start: it could not look inside {_where(folder, entry)}{said}, so it cannot check who "
        "owns what is in it. Make sure your user account may open that folder; if its path is too long, move or "
        "remove it. Then open Finzytrack again."
    )


def refusal_text(folder: str, answer: str | None) -> str:
    """`msg:start.app_folder`: what the user reads when the app cannot start (the shell shows it: BL-0095)."""
    said = f" ({answer})" if answer else ""
    parent = folder_of(folder.rstrip("/")) or "/"  # Windows: never empty
    return (
        f"Finzytrack cannot start: it could not set up its data folder {folder}{said}. Check that your user account "
        f"may write in {parent}, then open Finzytrack again."
    )


REFUSED_FULL_SYNC = (errno.ENOTSUP, errno.EINVAL, errno.ENOTTY)
"""What a volume answers when it cannot do `F_FULLFSYNC`: then `fsync`, as the engine's `durable_sync` does
(`ledger_engine.fs.darwin`; S0100 round 1, red team F4)."""


def full_sync(fd: int) -> None:
    """The engine's `durable_sync` rule on the descriptor `fd` (a file or a folder): also the app-level files' replace
    (`app_files`, S0182)."""
    if sys.platform == "darwin":
        import fcntl  # POSIX only

        try:
            fcntl.fcntl(fd, fcntl.F_FULLFSYNC)
        except OSError as e:
            if e.errno not in REFUSED_FULL_SYNC:
                raise
            os.fsync(fd)
    else:  # pragma: no cover (macOS is the only platform built today)
        os.fsync(fd)


def sync_folder(path: Path) -> None:
    """The folder at `path` synced, so a name made, renamed or removed in it survives a power loss (S0307: the
    session store's files use it as the app-level files do)."""
    _sync_folder(path)


def _sync_folder(path: Path) -> None:
    if sys.platform == "win32":  # S0129: `FlushFileBuffers` on the folder opened for adding a file
        from app.platform.adapters import windows_files  # Windows only

        windows_files.sync_folder(path)
        return
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | os.O_CLOEXEC)
    try:
        full_sync(fd)
    finally:
        os.close(fd)


def _make_private(path: Path, held: os.stat_result) -> AppFolderRefusal | None:
    """The user's folder at `path`, which group or others may write in, made private (S0323 round 2, V2-1; owner,
    2026-12-13: "Yes, option b"): group and others lose their write bits; every other bit is kept, so who may read
    or search the folder stays as it was. The change is read back: a system that took it silently (a drive whose
    modes are fixed) refuses the start."""
    folder = str(path)
    try:
        os.chmod(path, stat.S_IMODE(held.st_mode) & ~OPEN_TO_OTHERS)
        now = os.stat(path)
    except OSError as e:
        return AppFolderRefusal(folder, e.errno, "not_private")
    if others_may_change(now.st_uid, now.st_mode):
        return AppFolderRefusal(folder, None, "not_private")
    return None


GONE: Final = frozenset({errno.ENOENT, errno.ENOTDIR})
"""What the walk meets when an entry was removed or replaced after it was listed: only the user's own processes can
do that (every folder is private before it is listed), such as the shell's webview writing its cache (BL-0095) or
another instance of ours starting (the start runs before the instance lock). Gone, never a refusal (round 3, V3-2)."""


def _entries_ours(path: Path) -> AppFolderRefusal | None:
    """Every entry under the app folder `path` the user's own, at every start (S0323 round 3, V3-1; owner,
    2026-12-14: "As recommended for all 5 open questions"): links are looked at, never followed; an entry of another
    user account anywhere refuses the start (`not_ours`: it may have been put there while a folder was open, and the
    agents' switch, the workspace registry and the bytecode are read with no owner check); a folder of the user's
    that group or others may write in is made private (as `_make_private`, read back by `lstat`) before it is listed,
    so nothing can be added to a folder between its listing and the end of the walk except by the user; an entry
    that vanished or was replaced meanwhile is gone (`GONE`); any other failure to look refuses (`unchecked`, or
    `not_private` for a change of mode). The folders to look at are kept in a list, never by recursion, so no depth
    is too deep for the walk (the system's path limit refuses first, `unchecked`). Cost: one `lstat` per entry,
    about 5 ms per 1,000 entries (journal S0323 round 3). POSIX only; macOS ACLs are not judged, a stated limit.
    Limit (round 4, V4-1; BL-0551): a folder that the user's own process replaces by a link between its `lstat` and
    its `chmod` or listing is followed (the change of mode reaches the link's target, the listing judges the
    target's entries); only the user's processes can do that, every parent being private."""
    if sys.platform == "win32":  # never called there: no mode bits, no owner (`prepare`)
        return None
    folder = str(path)
    me = os.geteuid()

    def at(where: Path) -> str | None:  # V4-2: the text names where, relative to the app folder
        return None if where == path else shown_entry(str(where.relative_to(path)))

    todo = [path]
    while todo:
        here = todo.pop()
        try:
            names = os.listdir(here)
        except OSError as e:
            if here != path and e.errno in GONE:
                continue
            return AppFolderRefusal(folder, e.errno, "unchecked", at(here))
        for name in names:
            entry = here / name
            try:
                info = os.lstat(entry)
            except OSError as e:
                if e.errno in GONE:
                    continue
                return AppFolderRefusal(folder, e.errno, "unchecked", at(here))
            if info.st_uid != me:
                return AppFolderRefusal(folder, None, "not_ours", at(entry))
            if not stat.S_ISDIR(info.st_mode):
                continue
            if info.st_mode & OPEN_TO_OTHERS:
                try:
                    os.chmod(entry, stat.S_IMODE(info.st_mode) & ~OPEN_TO_OTHERS)
                    now = os.lstat(entry)
                except OSError as e:
                    if e.errno in GONE:
                        continue
                    return AppFolderRefusal(folder, e.errno, "not_private", at(entry))
                if (now.st_dev, now.st_ino) != (info.st_dev, info.st_ino):
                    continue  # replaced meanwhile, by the user (its folder is private): gone
                if now.st_mode & OPEN_TO_OTHERS:
                    return AppFolderRefusal(folder, None, "not_private", at(entry))
            todo.append(entry)
    return None


def prepare(path: Path) -> AppFolder | AppFolderRefusal:
    """Make `path` if it is missing (its parent must exist) and sync its parent; the folder with its identity when both
    hold (recorded before the sync, so the folder whose entry the sync made durable is the one identified). One made
    now is 0700 and the user's own (the user's umask can only take bits away). A folder already there (a link
    followed) that another user account owns is refused, never changed; one of the user's that group or others may
    write in is made private first (`_make_private`; S0323 round 2, V2-1: on Linux the desktop shell's webview may
    make this folder before the sidecar, 0775 under the usual umask 002; round 1 refused it). Then, at every start,
    every entry in it is looked at (`_entries_ours`; round 3, V3-1): another account must never plant a file
    Finzytrack trusts, such as a key fingerprint or the run file, and a refusal holds until the user removes the
    entry."""
    folder = str(path)
    try:
        try:
            os.mkdir(path, FOLDER_MODE)
        except FileExistsError:
            held = os.stat(path)
            if not stat.S_ISDIR(held.st_mode):
                return AppFolderRefusal(folder, errno.ENOTDIR)
            if sys.platform != "win32" and held.st_uid != os.geteuid():
                return AppFolderRefusal(folder, None, "not_ours")  # refused, never changed
            if others_may_change(held.st_uid, held.st_mode):
                refused = _make_private(path, held)
                if refused is not None:
                    return refused
        if sys.platform != "win32":  # Windows: no mode bits, no owner check (a stated limit, `others_may_change`)
            refused = _entries_ours(path)  # at every start, a folder made now included (round 3, V3-1)
            if refused is not None:
                return refused
        made = AppFolder.of(path)
        for parent in dict.fromkeys((path.parent, path.resolve(strict=True).parent)):  # a link: its folder's too
            _sync_folder(parent)
    except OSError as e:
        return AppFolderRefusal(folder, e.errno)
    return made
