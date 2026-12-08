"""What the save (`ledger.writer`) and the restore (`ledger.restore`) share: one handle per folder with the path guard,
the write mode per volume (the swap, or the best-effort mode: ADR-0068 D2), and the owner's refusal rules
(`design/specs/engine-jobs.md` §6.3, §6.4, §8.1; ADR-0013 amendments of 2026-10-29 and 2026-10-30; S0060, S0061).
Every write goes through these handles: the check of where a folder is and the write
that follows use one descriptor.
"""

from __future__ import annotations

import errno
import hashlib
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final, Literal

from ledger_engine.fs.pathmodel import host
from ledger_engine.fs.port import (
    AclEntry,
    DirHandle,
    EntryStat,
    FileSystem,
    FolderMark,
    Kind,
    NotOffered,
    Right,
    SyncRefused,
)
from ledger_engine.ledger.core.journal import FS_TYPE, MAX_KEPT, FolderEntry, kept_name


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def join(parent: str, name: str) -> str:
    """The path of `name` (or a plan's relative path, with `/`) in the folder `parent`, in this OS's form."""
    return host().child(parent, name)


class PathMovedError(Exception):
    """A folder is no longer at its recorded canonical path (§6.3 path guard)."""

    def __init__(self, canonical: str) -> None:
        super().__init__("path_moved")
        self.canonical = canonical


class LinkedPathError(PathMovedError):
    """A test copy's save met a link, or a file where a folder should be, on its way down from the copy's folder (S0117
    round 3; owner, 2026-11-14: "2", `design/inbox/answered/20261114-test-copy-no-links.md`): it follows no link, so
    nothing was opened through it. `link`: a link (`ELOOP`), else a file or other entry (`ENOTDIR`). A kind of
    `PathMovedError` (S0117 round 4; owner, 2026-11-14: "2", `20261114-confined-save-missing-catch.md`): the folder is
    not where the walk expects it, so every handler that stops on a moved folder (the save's two, the re-hash, and any
    later one) stops on this too, and the writer words it by `link`."""

    def __init__(self, canonical: str, *, link: bool) -> None:
        super().__init__(canonical)
        self.link = link


SERIAL_IDENTIFIED: Final = frozenset({"msdos", "vfat", "exfat", "fat32", "fat"})
"""File systems whose drive UUID is derived from a 32-bit format serial (macOS: a version 3 UUID, S0089 red team H1;
Linux, which names FAT `vfat`: a version 5 UUID of the serial, `ledger_engine.fs.linux`, S0125; Windows, which names
them `fat32`, `fat` and `exfat`: the same version 5 UUID, `ledger_engine.fs.windows`, S0128):
two sticks formatted with one serial share it, and these keep no creation time for their top level."""
UUID_UNSTABLE_ON: Final = frozenset({"msdos"})
"""File systems on which macOS gives a drive whose serial clashes with one already mounted a random version 4 UUID,
new at every mount (S0089 red team M1; probed: FAT does, exFAT keeps the serial's UUID, round 2 red team L1): such a
UUID names no drive."""


def drive_of(mark: FolderMark) -> str | None:
    """The UUID that names `mark`'s drive, or None when it has none Finzytrack can rely on: none reported, a version 4
    UUID on FAT (`UUID_UNSTABLE_ON`; exFAT keeps its serial's), or a file-system type name the record cannot hold
    (`journal.FS_TYPE`: the drive is then not one Finzytrack can identify; S0090, BL-0221's overflow, where it passed
    through to the record check and was told as if the UUID were missing). The one place this rule lives (S0089)."""
    if mark.volume is None or not FS_TYPE.fullmatch(mark.fs_type):
        return None
    if mark.fs_type in UUID_UNSTABLE_ON and uuid.UUID(mark.volume).version == 4:
        return None
    return mark.volume


FILE_ID_TYPES: Final = frozenset({"ntfs", "refs"})
"""File systems whose file ID is never given to another file (Windows' NTFS and ReFS: a file made again at once gets a
new 128-bit ID, probed in S0126 and S0128): an object found with the ID it had before a save is the object the save
started from, never one put there since (`restore._flush`, S0128 round 1). POSIX inode numbers can be reused, so no
macOS or Linux file system is meant here. A Windows network share reports `NTFS` too, with a file ID its server gives
(Samba or a NAS may reuse one), so the skip also needs the folder not to be remote (`remote()` not True; S0136,
BL-0219). **Limit** (S0135, BL-0285; owner, 2026-11-20: "State it as a limit (Recommended)"): otherwise the key is
the type's name only, and macOS's own NTFS driver (writable only by a setting Apple does not support) also reports
`ntfs` (engine-jobs §8.1 step 4, "Limit (the skip's key)")."""

WHOLE_SECONDS_ON: Final = frozenset({"exfat"})
"""File systems whose folder creation time is compared to the whole second (S0090, BL-0221; owner, 2026-11-09: "On
exFAT, folder creation times are compared to the second, not 10 ms. The right stick is always recognized; a twin stick
must now match to the second instead of 10 ms (still needs the same format serial, which in practice means a clone).
Small change."). exFAT keeps 10 ms, but a time set with `setattrlist` (Finder's copy of a folder) reads as whole
seconds until the drive is mounted again, then as the stored 10 ms value (probed: X.995 reads X.000, then X.990).
FAT (2 s), HFS+ (1 s) and APFS (1 ns) read the same either way and are compared exactly."""
SECOND_NS: Final = 1_000_000_000


def same_birth(fs_type: str, recorded: int, found: int) -> bool:
    """Whether a folder's creation time read now (`found`, ns) is the one the journal recorded: on `WHOLE_SECONDS_ON`
    the same second, each time reduced to the **floor** of its second (what exFAT answers while mounted is the floor
    of its stored value, never a rounding; `//` floors a time before 1970 too); elsewhere exactly. The one place this
    rule lives."""
    if fs_type in WHOLE_SECONDS_ON:
        return recorded // SECOND_NS == found // SECOND_NS
    return recorded == found


def known_birth(mark: FolderMark) -> int | None:
    """`mark`'s creation time when it tells this folder from one at the same path on another drive: never when the
    file system keeps none (`born` None), nor on FAT or exFAT when it is 0, which is what those drives answer for
    their top level (they keep no time for it; probed), and what a device that never sets creation times leaves. Two
    such drives formatted with one serial share their UUID (red team H1), so nothing would tell them apart (S0089
    rounds 1 and 2), else None. The one place this rule lives."""
    if mark.born is None or (mark.fs_type in SERIAL_IDENTIFIED and mark.born == 0):
        return None
    return mark.born


type FolderVerdict = Literal["same", "wrong_drive", "unknown_drive"]


def folder_verdict(recorded: FolderEntry, mark: FolderMark) -> FolderVerdict:
    """Whether the folder found at a recorded path is the one the save wrote in (owner, 2026-11-08: "Volume ID in
    journal (Recommended)", then "Drive ID + folder birth (Recommended)"): a drive Finzytrack cannot identify is
    `unknown_drive`; another drive UUID, another file-system type, or another creation time (for a folder that was there
    before the save; `same_birth`: exFAT's to the second) is `wrong_drive`. Where a rename moves the folder's creation
    time (`FolderMark.born_moves`: Linux's exFAT; S0265, BL-0303; owner, 2026-12-08: "Identify without the time there
    (Recommended)") the time is not compared, but a folder found without one Finzytrack can rely on (`known_birth`:
    a FAT or exFAT drive's top level, which the save refuses) is still `wrong_drive`. The one place this rule lives."""
    found = drive_of(mark)
    if found is None:
        return "unknown_drive"
    if found != recorded.volume or mark.fs_type != recorded.fs_type:
        return "wrong_drive"
    if recorded.born is None:
        return "same"
    if mark.born_moves:
        return "same" if known_birth(mark) is not None else "wrong_drive"
    if mark.born is None or not same_birth(mark.fs_type, recorded.born, mark.born):
        # at the volume's resolution, exFAT's to the second (`same_birth`; owner, 2026-11-09: "Drop the time-zone
        # tolerance"): a FAT folder read after the Mac's zone or summer time changed fails closed
        return "wrong_drive"
    return "same"


class WrongDriveError(Exception):
    """A folder the undo would write in is not the folder the journal names: another drive (or the same drive UUID
    with another file system or another folder creation time) is `wrong_drive`, a drive with no reliable UUID
    `unknown_drive` (S0089, BL-0188). Nothing was written through it."""

    def __init__(self, canonical: str, verdict: FolderVerdict) -> None:
        super().__init__(verdict)
        self.canonical = canonical
        self.verdict = verdict


@dataclass
class Handles:
    """One handle per folder, opened once and checked at every use (§6.3: the check and the write go through one
    descriptor). `at` raises `PathMovedError` when the folder's path now does not name the recorded canonical path,
    compared as the OS gives paths back (`FileSystem.same_path`).

    **The drive** (S0089, BL-0188; owner, 2026-11-08: "Volume ID in journal (Recommended)", then "Drive ID + folder
    birth (Recommended)"): with `folders` (the journal's `journal.folders`, by canonical path), a folder named there is
    checked when its handle is opened, after the path guard (so a link in its place is `path_moved`, S0089 red team L1):
    its `FolderMark`, asked through the same descriptor every later write uses (a descriptor never changes drive), must
    be the recorded folder's (`folder_verdict`), else `WrongDriveError` and the handle is not kept; a mark that cannot
    be read raises the `OSError`. Folders not named there (the app's journal and backups folders) are not checked."""

    fs: FileSystem
    open: dict[str, DirHandle] = field(default_factory=lambda: {})
    on: str | None = None  # the canonical path of the file being worked on, for the outcome
    entry: str | None = None  # the entry being checked or written when it is not that file (a name of ours, the
    # backup, a folder), for the outcome (S0061 verifier r6 F3)
    folders: Mapping[str, FolderEntry] = field(default_factory=lambda: {})
    confined: str | None = None
    """A test copy's folder, its handle already open and checked (S0117 round 3; owner, 2026-11-14: "2"): a folder
    below it is never opened by path, but from its parent's handle, one name at a time, never through a link
    (`DirHandle.open_child`; a link there raises `LinkedPathError`); the copy's folder itself is never opened again."""

    def _below(self, canonical: str) -> bool:
        root = self.confined
        return root is not None and host().is_under(canonical, root)

    def _open(self, canonical: str) -> DirHandle:
        if not self._below(canonical):
            return self.fs.open_dir(canonical)
        if canonical == self.confined:
            raise PathMovedError(canonical)  # its handle is opened once, checked by the caller, and kept
        parent, name = host().parent_and_name(canonical)
        try:
            return self.at(parent).open_child(name)
        except OSError as e:
            if e.errno in (errno.ELOOP, errno.ENOTDIR):  # O_NOFOLLOW: a link, or a file, stands at that name
                raise LinkedPathError(canonical, link=e.errno == errno.ELOOP) from None
            raise

    def at(self, canonical: str) -> DirHandle:
        h = self.open.get(canonical)
        if h is None:
            h = self._open(canonical)
            try:
                self._check_new(h, canonical)
            except BaseException:
                h.close()
                raise
            self.open[canonical] = h
            return h
        if not self.fs.same_path(h.path(), canonical):
            raise PathMovedError(canonical)
        return h

    def _check_new(self, h: DirHandle, canonical: str) -> None:
        """A handle just opened: the path guard first, then, for a recorded folder, `folder_verdict`."""
        if not self.fs.same_path(h.path(), canonical):
            raise PathMovedError(canonical)
        recorded = self.folders.get(canonical)
        if recorded is not None:
            verdict = folder_verdict(recorded, h.mark())
            if verdict != "same":
                raise WrongDriveError(canonical, verdict)

    def release(self, canonical: str) -> None:
        """Close the handle of `canonical` if one is open (a folder the caller is done with; the next `at` opens and
        checks it again). Keeps the descriptors of a walk over many folders bounded (S0074 verifier F3)."""
        h = self.open.pop(canonical, None)
        if h is not None:
            h.close()

    def close(self) -> None:
        for h in self.open.values():
            h.close()
        self.open.clear()


def hard_links(st: EntryStat) -> bool:
    """A ledger file with more than one hard link is never swapped: the save refuses it before anything is written
    (owner, 2026-10-29: "Refuse to save it (Recommended)"; ADR-0013 amendment of 2026-10-29), and a restore stops on
    it (the swap would give the name the pre bytes and leave the other link at post, unseen). Reads are not
    affected. The one place this rule lives."""
    return st.nlink > 1


class Mode(StrEnum):
    """How the save and the undo write in one folder, chosen from its volume before any effect (`write_mode`;
    ADR-0013, ADR-0068 D2)."""

    SWAP = "swap"  # RENAME_SWAP and RENAME_EXCL (APFS): the atomic swap, ADR-0013 as decided
    BEST_EFFORT = "best_effort"  # without them (exFAT, FAT, HFS+, network shares): a plain rename (spec §6.8)


def write_mode(h: DirHandle) -> Mode:
    """The write path for the folder `h` (spec §6.1 step 8, §6.8): `SWAP` only where the volume offers both the swap
    and the exclusive rename; otherwise the best-effort mode (owner, 2026-11-01, ADR-0068 D2). The one place this rule
    lives."""
    c = h.caps()
    return Mode.SWAP if c.swap and c.excl else Mode.BEST_EFFORT


class DriveKind(StrEnum):
    """What the open's notice tells about the folder a ledger is in (`drive_kind`; spec §11's notice rows; asked by the
    open, `ledger.opening.drives_of`, S0212)."""

    SWAP = "swap"  # the swap: no notice
    BEST_EFFORT = "best_effort"  # a drive without the swap (a USB stick, an old Mac disk; every Windows drive)
    NETWORK_SHARE = "network_share"  # a network share (Windows: `remote()` True; S0136, BL-0219)


def drive_kind(h: DirHandle) -> DriveKind:
    """The kind of drive the folder `h` is on, for the open's notice (spec §11; the open asks it of every folder of the
    ledger set, `ledger.opening.drives_of`, S0212):
    a network share when the volume answers so (`remote()` True: Windows only; macOS and Linux do not answer, and a
    share there refuses `no_drive_id`), else by `write_mode`. It tells, and changes nothing about how a save writes
    there (`write_mode` decides that). The one place this rule lives."""
    if h.remote() is True:
        return DriveKind.NETWORK_SHARE
    return DriveKind.SWAP if write_mode(h) is Mode.SWAP else DriveKind.BEST_EFFORT


def ledger_sync(h: DirHandle) -> None:
    """`h.sync()` for a folder of the ledger (a folder a save, an undo, Keep, a delete, a create or a copy writes ledger
    files in), never for the journal, backups or app folders, whose sync is always needed (INV-27, INV-30). A network
    share's refusal of the folder's sync (`SyncRefused`: Windows, a remote volume, `ERROR_INVALID_FUNCTION`) counts as
    done: on a share the server makes the folder's entries durable when it does (owner, 2026-11-20: "Best effort +
    open notice (Recommended)"; S0136, BL-0219; spec §6.8 and its "Limit (network share durability)"). Any other error
    raises. The only place `SyncRefused` is caught (`tests/architecture/test_share_sync.py`)."""
    try:
        h.sync()
    except SyncRefused:
        return


def move(h: DirHandle, mode: Mode, src: str, dst: str) -> None:
    """Rename `src` to `dst`, where `dst` should name nothing: `RENAME_EXCL` (`FileExistsError` when an entry stands
    at `dst`, `dst` untouched) on `SWAP`, and on `BEST_EFFORT` wherever the volume has it (HFS+; on Linux every volume
    that does not refuse it at its first use: owner, 2026-11-17, "A2"); only where the volume has none (said by `caps`,
    or by a refusal of the first use, `NotOffered`, nothing done), a check that `dst` is free, then a plain rename,
    which replaces an entry another program put at `dst` in the instant between the two (ADR-0068 D2's accepted loss,
    spec §6.8)."""
    if mode is Mode.SWAP or h.caps().excl:
        try:
            h.rename_excl(src, dst)
        except NotOffered:
            if mode is Mode.SWAP:
                raise
        else:
            return
    if h.stat(dst) is not None:
        raise FileExistsError(errno.EEXIST, "an entry stands at the name")
    h.rename(src, dst)


FOLDER_SELF: Final = frozenset({"delete", "writeattr", "writeextattr", "writesecurity", "chown"})
"""What a deny entry may deny on a folder the save writes in: only what protects the folder itself (its own
deletion, its attributes, its ACL, its owner), never anything about the entries in it (S0061 r6)."""
NOT_INHERITED: Final = frozenset({"inherited", "limit_inherit"})
"""The flags a deny entry may carry there: none that passes it on to new entries (`file_inherit`,
`directory_inherit`, `only_inherit`, or a flag the adapter cannot name)."""


DECIDED_BY_ENTRY: Final = frozenset({"delete_child"})
"""What a deny entry may deny anywhere, inherited or not, where removals are decided per entry (`Caps.delete_by_entry`:
Windows on local NTFS, S0151): a removal or rename away is then granted by the entry's own `DELETE` as well, which
`Right.REMOVE_ENTRIES` asks of every entry the save makes, level by level, and the save and the undo ask of the
existing entries they replace or remove (the rest: `Right.REMOVE_ENTRIES`'s docstring)."""
KNOWN_FLAGS: Final = frozenset({"file_inherit", "directory_inherit", "only_inherit", "limit_inherit", "inherited"})
"""The inheritance flags an adapter names; any other (`unknown`) fails closed."""


UNREADABLE_ACL: Final = "an ACL we may not read"


def blocking_entry(entries: tuple[AclEntry, ...], *, by_entry: bool = False) -> AclEntry | None:
    """The first ACL entry that refuses a folder the save or the undo writes in, or makes or removes a folder in
    (owner, 2026-10-30: "Allowlist (Recommended)", then "Any subject (Recommended)"; ADR-0013 amendments of that
    date): **any deny entry, whoever it names** (a user, a group, everyone, macOS's `owner` and `group` subjects,
    another user, a subject the system cannot resolve), unless new entries do not inherit it and it denies only what
    protects the folder itself (`FOLDER_SELF`: macOS puts `group:everyone deny delete` and `deny writeextattr` on the
    home folder, Desktop, Documents and Downloads). An inheritable one of any bit and an unknown bit or flag included;
    allow entries are not weighed (an allow before a deny still refuses: fails closed). Whom an entry names is never
    asked: S0061 r7 found the membership lookup answering "not a member" for subjects the kernel applies to us. The
    one place this rule lives.

    `by_entry` (`Caps.delete_by_entry`: Windows on local NTFS; S0151, owner, 2026-11-23: "1"): a denied
    `delete_child` counts for nothing, wherever the entry reaches (`DECIDED_BY_ENTRY`), and the entry's other bits are
    judged as above: an entry that denies only `delete_child`, with flags an adapter names, passes (OneDrive's
    `(D;CI;DT;;;WD)` on its root, inherited by every folder in it, probed on the owner's PC, 2026-11-23). An entry
    that reaches files (`file_inherit`) or new folders (`directory_inherit`) with any other bit still blocks, and so
    does a direct deny of adding entries."""
    for e in entries:
        if not e.deny:
            continue
        perms = e.perms - DECIDED_BY_ENTRY if by_entry else e.perms
        if by_entry and e.perms and not perms and e.flags <= KNOWN_FLAGS:
            continue  # a deny of `delete_child` alone
        if not e.flags <= NOT_INHERITED or not perms <= FOLDER_SELF:
            return e
    return None


def acl_denial(h: DirHandle) -> str | None:
    """`blocking_entry` of the folder `h`, told in `chmod`'s words without its subject (`deny
    delete_child,directory_inherit`), for the `permission` refusal's text (§11); None when nothing blocks it. An ACL
    the system will not let us read (`EACCES`: a `deny readsecurity` or `deny readattr` on the folder itself, probed
    on APFS) cannot be judged, so it blocks too (fails closed)."""
    try:
        entries = h.acl()
    except PermissionError:
        return UNREADABLE_ACL
    e = blocking_entry(entries, by_entry=h.caps().delete_by_entry)
    if e is None:
        return None
    return "deny " + ",".join([*sorted(e.perms), *sorted(e.flags - {"inherited"})])


@dataclass(frozen=True, slots=True)
class Blocked:
    """A folder the save or the undo may not write in (`folder_blocked`); `detail`: the ACL entry that blocks it, in
    `chmod`'s words, when an entry does (None: the system's own answer, a mode, a lock flag, an ACL the access check
    met first)."""

    detail: str | None


def folder_blocked(h: DirHandle) -> Blocked | None:
    """The folder rule for a folder the save writes in or makes a folder in, and for the journal and backups folders
    (S0061 r6, r7): entries may be added there and the entries the save makes may be removed (`access(2)`: write and
    search, `_RMFILE_OK`; on Windows, where a removal is decided per entry, the folder's `FILE_DELETE_CHILD` or the
    `DELETE` its new entries would get: `Right.REMOVE_ENTRIES`, S0151), and no ACL entry blocks it (`acl_denial`,
    whoever it names). None when it may be written. The one place this rule lives."""
    if not h.allowed(".", Right.CHANGE_ENTRIES) or not h.allowed(".", Right.REMOVE_ENTRIES):
        return Blocked(None)
    detail = acl_denial(h)
    return None if detail is None else Blocked(detail)


class Displaced(StrEnum):
    """What a swap or a temp's clean-up found at a name of ours (§6.4)."""

    OURS = "ours"  # a regular file with one link, byte-identical to bytes we hold (deleting it loses nothing)
    LINKED = "linked"  # the same, but with a second hard link (the owner's hard-link rule: the save stops)
    FOREIGN = "foreign"  # anything else: an outside save, moved to a kept name, never deleted
    GONE = "gone"  # nothing there any more


def displaced(h: DirHandle, name: str, ours: tuple[str | None, ...]) -> Displaced:
    """Classify the entry `name` by its bytes (owner, 2026-10-29, the kept-name design, step 2: "If it is ours, or
    byte-identical to something we already hold (the pre bytes, which the backup has; or the post bytes we wrote),
    treat it as ours (deleting it loses nothing)"). `ours`: the SHA-256 of the bytes we hold. Anything that is not a
    regular file (by its `stat`) is foreign. A regular file whose bytes cannot be read is neither ours nor foreign:
    the read's `OSError` is raised, so the caller fails with nothing moved and the next try reads it again (owner,
    2026-10-30: "Yes to both (Recommended)"; S0061 r5, red team F3, verifier F3: it was taken for an outside save, and
    one transient error made a kept copy of our own bytes that stopped every later try)."""
    st = h.stat(name)
    if st is None:
        return Displaced.GONE
    if st.kind is not Kind.FILE:
        return Displaced.FOREIGN
    data = h.read(name)  # an OSError here is raised, never taken for an outside save
    if data is None:
        return Displaced.GONE
    if sha256(data) not in ours:
        return Displaced.FOREIGN
    return Displaced.LINKED if hard_links(st) else Displaced.OURS


def keep(h: DirHandle, name: str, base: str, job: str, mode: Mode) -> str | None:
    """Move the entry `name` (an outside save we met) at once to the first free kept name of the file `base`
    (`journal.kept_name`, exclusive), then sync the folder: nothing of ours ever deletes it, and the journal stops
    while it exists. None when every kept name is taken: the entry stays where it is, and the journal stops anyway
    (those kept names exist). `mode`: the folder's write mode (`move`). Owner, 2026-10-29: "Yes" (ADR-0013
    amendment). Where the volume has no exclusive rename (exFAT and FAT on macOS, network shares, a volume that refused
    it at its first use) `move` checks that the kept name is free, then renames: else a second outside save kept in
    the same try would replace the first (S0071 red team F1); another program writing that kept name in the same
    instant is ADR-0068 D2's accepted loss."""
    for n in range(1, MAX_KEPT + 1):
        try:
            move(h, mode, name, kept_name(base, job, n))
        except FileExistsError:
            continue
        ledger_sync(h)
        return kept_name(base, job, n)
    return None
