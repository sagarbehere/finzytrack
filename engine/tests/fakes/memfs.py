"""An in-memory file system with a separate durable layer, for the write path's tests (`ledger_engine.fs.port`;
`design/specs/engine-jobs.md` §13 "File-system assumptions", §14 "Save, durable order"; S0060).

**State.** Inodes: files (bytes, mode, and the bytes their last sync made durable), directories (entries, the entries
their last sync made durable, and the entry operations made since), links (an absolute target). A directory belongs
to a volume whose names compare by NFD and, when the volume is case-insensitive, by `casefold`; the stored spelling
is kept.

**Durability, as §13 assumes and no more:** a file's data is durable after its sync; an entry operation (create, mkdir,
remove, swap, exclusive rename) is durable after its directory's sync, which makes every entry operation made in that
directory before it durable, never a file's data (S0101). `power_loss_states()` gives every state a power loss may
leave: each pending entry operation kept or dropped on its own (applied in order; one whose precondition no longer holds
does nothing), a swap or a rename kept or dropped whole, and each file whose data is not synced at its synced bytes
(empty if never synced: an entry kept before its data), its current bytes, or torn (`tears`): cut off (the first half of
its current bytes), its length kept with none of its blocks written (zeros), or its later blocks written before its
earlier ones (zeros, then the second half). A real volume can tear an unsynced file in any of these shapes (delayed
allocation, a drive that reorders writes; S0061 red team r3 F3), so nothing may count on a torn file being a prefix.

**Injection.** Every effect of the port's operations is numbered from 0 (`effects` lists their labels):
`create` is three effects (the entry, the write, the data sync), every other write one (`rmdir` included), and so is
a file's own sync (`sync_file`).
`inject(at, ...)` makes effect `at` raise (several faults may wait at once, each fires once: a save's and then its
rollback's, S0061): `Crash` (a `BaseException`, as a process death that no `except Exception` sees) or `OSError`
(`ENOSPC` by default), before the effect, or for a write after writing only its first `cut` bytes, or with
`after=True` after the effect took place (an operation that happened but answered an error). `on_effect(i, label)`
runs before each effect, for an outside program to act between two effects (`outside_*`: durable, as an editor that
syncs its save; they are not effects); `on_read(label)` before each `sha256` read (S0084).
**Limit (a failed sync):** an injected error at a sync leaves the data unsynced, and a later sync of the same file or
folder makes it durable, as on macOS. Linux reports a writeback error to `fsync` only once and a later `fsync` can then
succeed with the data lost (engine-jobs §6.2's Linux limit, §13's assumptions): the fake does not model that (S0165,
G1 L3-F2).
**Limit (name folding):** every case-insensitive folder folds names as APFS does (NFD, then case folding), so the fake
never holds two names that fold equal there and models neither ext4's exact names, NTFS's upper-casing nor a folder
that reports a wide rule but compares exactly; Windows mode uses the same keys (G1 L3-F1; BL-0322, M3).

**Resolution, as the macOS adapter does it:** links are followed, a dangling link counts as absent (its own name is the
first missing component), and `Resolved.identity` is `(dev, inode)`, `dev` that of the entry's drive. Files may have
several hard links (`outside_link`); `stat` gives the link count, and a locked file (`outside_lock`, `uchg`) refuses a
swap, a rename and a remove. `create(..., like=...)` copies `like`'s extended attributes (`outside_setxattr`). With
`stores_nfd` the volume keeps every name in NFD, as HFS+ does (S0061 probe). `outside_acl` adds an ACL entry
(`AclEntry`: whether it denies, its permissions and flags, in `chmod`'s words) to a file or a folder, with whether the
kernel applies it to us (`applies`: the fake's own knowledge, as the kernel's; the port never reports it, S0061 r7), and
`outside_acl_clear` removes them all (`chmod -N`). A deny entry that applies to us and is not `only_inherit` acts as on
APFS (probed, S0061 r6): on a folder, `add_file` refuses a create or a rename into it, `add_subdirectory` a `mkdir`,
`delete_child` every removal or rename away, `search` every lookup in it (`stat`, `read`, a path through it), `list` its
opening and listing; on an entry, `delete` its removal or rename away, `readattr` and `readsecurity` its `stat`, `read`
its bytes, `readextattr` the copy of its extended attributes, `writeextattr` the copy into it. A new file inherits a
folder's `file_inherit` entries, a new folder its `directory_inherit` ones (as APFS does: a `file_inherit`-only entry is
not passed to a subfolder). Allow entries are not weighed (a deny always denies: the fake fails closed where APFS would
let an earlier allow win). `outside_lock` locks a file or a folder (`uchg`); `outside_remove` is the user deleting an
entry, durably.

**Modification times** (S0074): a logical clock (`tick`): an inode's time is set when it is made, a file's when its
data is written, a folder's when the port makes, renames or removes an entry in it (an outside program's changes to
a folder's entries leave its time); a rename keeps a file's. `outside_mtime` sets any time (a clock set back). A
power-loss state keeps the times as they were.

**Drives** (S0089): a folder's drive is its `dev` (`outside_mount`); `volume_id` answers the UUID that drive reports
(`volume_of`: derived from `dev` unless `outside_volume_id` set another, or None), or `EIO` after
`outside_volume_error`; `mark` adds the drive's file system (`outside_fs_type`, `apfs` by default) and the folder's
creation time (distinct per folder; `outside_born` sets another; None on a dev in `no_crtime`). Asking is not an
effect. A dev in `birth_moves` is Linux's exFAT (S0265, BL-0303): the port's rename in a folder there (`rename`,
`rename_excl`, `swap`) moves the folder's creation time one second on, as the kernel's `exfat_rename` sets it to now,
and `mark` says so (`born_moves`), as the Linux adapter does.

**Volumes without the swap** (S0065, probed on exFAT, FAT and HFS+ disk images): `outside_no_swap` (or
`outside_mkdirs(..., no_swap=True, no_excl=...)`) puts a folder, and every folder made in it, on a volume without
RENAME_SWAP, with RENAME_EXCL (HFS+) or without (exFAT, FAT, network shares); `caps` reports which, and the missing
call answers `ENOTSUP` with nothing done. `rename` is a plain rename (one effect, labelled `move`) that replaces an
entry at its target; on a volume without RENAME_EXCL such a replace is two entry operations a power loss keeps or
drops on their own (the entry removed, the rename), so a file can be **missing** after a power loss there, never
torn; elsewhere it is one. `lost_power` marks a state a power loss left (and every state reached from it), so the
oracle can allow what only a power loss leaves (S0065 red team r1 F5).

**Windows mode** (`MemFS(windows=True)`; S0130, BL-0206; S0132, BL-0294): no link is made (`caps().links` False), a
file a reader holds without sharing deletion (`outside_hold`) cannot be removed or renamed, away or over, nor asked for
delete access (`allowed`), each refused with the adapter's `InUseError` (`EBUSY`), except a rename over it, refused
`ReplaceDenied` (`EACCES`, Windows' `ACCESS_DENIED`, also for a read-only file; S0148), and a file
with the read-only attribute is `outside_lock` (the adapter reports it `locked`, and Windows refuses its removal and a
rename over it); on a folder it refuses only the folder's own removal (probed, S0132's P7: renaming it and changing
what it holds work). `clear_readonly` is then an effect (labelled `clear_readonly`) that clears the mark on the entry (a
file's or a folder's), and does nothing on an absent name; a read-only file with several links refuses it
(`EMLINK`, nothing done; owner, 2026-11-19); in POSIX mode it is a no-op and no effect, as the macOS and
Linux adapters make no call (`uchg` stays). A power loss keeps the attribute as last set: an attribute cleared and then
lost only makes the next job clear it again. `rmdir(name, made=True)` (S0152, BL-0283) clears a read-only folder's
attribute just before removing it, as the adapter does for a folder the caller's own job made;
`outside_new_folders_read_only` gives every folder the port makes in a folder the attribute, as OneDrive does. The
rename with POSIX semantics (`rename_shared`) is offered on a drive unless its volume lacks the flag
(`no_posix_rename`) or is a network share (`remote`), as the adapter decides it. A
drive in `remote` is a network share; only the Windows mode's `remote()` says so (S0134), which the mirror's publish
refuses; in POSIX mode `remote()` answers None, as the macOS and Linux adapters do.

**A share whose server refuses a folder's sync** (S0136, BL-0219; probed on the CI share): a drive in `sync_refused`
answers a folder's `sync` with `SyncRefused` when it is a network share (`remote`, in Windows mode), else with a plain
`OSError(EINVAL)` (the code on a local volume, which the adapter never tolerates); either way the sync is one effect
(labelled `sync`) that makes nothing durable. On such a drive the server makes the folder's entries durable when it
does, which the fake models as never: a power loss may keep or drop each entry operation made there since the folder
was made (`power_loss_states`), and a file's own sync works as anywhere.
"""

# pyright: reportPrivateUsage=false
# (MemDir is a friend of MemFS: one fake, two classes)
from __future__ import annotations

import contextlib
import errno
import hashlib
import itertools
import unicodedata
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from typing import Self

import pytest

from ledger_engine.fs.port import (
    AclEntry,
    Caps,
    CloudUnavailable,
    EntryStat,
    FolderMark,
    FoldRule,
    InUseError,
    Kind,
    MalformedPathError,
    NotOffered,
    ReplaceDenied,
    Resolved,
    Right,
    SyncRefused,
    check_name,
    same_path,
    split_absolute,
)

ROOT = 1
BORN_BASE = 1_790_000_000 * 1_000_000_000  # folders' creation times start here (S0089)
MAX_STATES = 200_000
NEW_ENTRY_DEPTH = 2  # the adapter's `fs.windows.NEW_ENTRY_DEPTH` (S0151): levels 0 to 2 stand for every level


class Crash(BaseException):
    """The process died at an injected effect."""


def _key(name: str, ci: bool) -> str:
    n = unicodedata.normalize("NFD", name)
    return unicodedata.normalize("NFD", n.casefold()) if ci else n


@dataclass
class _File:
    data: bytes
    synced: bytes
    mode: int
    xattrs: dict[str, bytes] = field(default_factory=lambda: {})
    locked: bool = False
    deny: set[Right] = field(default_factory=lambda: set())
    acl: list[_Ace] = field(default_factory=lambda: [])
    ungranted: bool = False  # Windows mode: no allow entry grants us DELETE on it (`outside_grant_no_delete`)


@dataclass
class _Other:
    """A FIFO (any entry that is neither a file, a folder nor a link)."""


@dataclass
class _Link:
    target: str


@dataclass
class _Dir:
    ci: bool
    parent: int
    entries: dict[str, tuple[str, int]] = field(default_factory=lambda: {})  # key -> (stored name, inode)
    durable: dict[str, tuple[str, int]] = field(default_factory=lambda: {})
    pending: list[tuple[str, ...]] = field(default_factory=lambda: [])  # ("link"|"unlink"|"swap"|"rename", ...)
    mode: int = 0o755
    deny: set[Right] = field(default_factory=lambda: set())  # CHANGE_ENTRIES: read-only; DELETE: deny delete_child
    no_swap: bool = False  # a volume without RENAME_SWAP (exFAT, FAT, HFS+, network shares)
    no_excl: bool = False  # a volume without RENAME_EXCL (exFAT, FAT, network shares); its replace may be split
    excl_unknown: bool = False  # S0125 round 1: `no_excl`, but said only by the first exclusive rename (Linux)
    acl: list[_Ace] = field(default_factory=lambda: [])
    locked: bool = False  # `uchg`: no entry may be added, removed or renamed in it, and it may not be removed
    dev: int = 1  # its volume (S0087: `outside_mount` puts another volume at a folder)
    born: int = 0  # its creation time in ns (S0089): set by `MemFS._new` from its inode, unless given
    ungranted: bool = False  # Windows mode: no allow entry grants us DELETE on it (`outside_grant_no_delete`)
    new_ungranted: bool = False  # Windows mode: what is made in it gets no DELETE (`outside_grant_no_delete`)
    new_readonly: bool = False  # Windows mode: a folder made in it gets the read-only attribute (OneDrive; S0152)


_Node = _File | _Dir | _Link | _Other


@dataclass(frozen=True, slots=True)
class _Ace:
    """An ACL entry as the fake's kernel holds it: the entry and whether it applies to us."""

    entry: AclEntry
    applies: bool


def _denies(node: _Node, perm: str) -> bool:
    """A deny entry of `node` that applies to us and acts on it (not `only_inherit`) denies `perm`."""
    return _acl_denies(node.acl if isinstance(node, _File | _Dir) else [], perm)


def _acl_denies(acl: list[_Ace], perm: str) -> bool:
    return any(
        a.applies and a.entry.deny and "only_inherit" not in a.entry.flags and perm in a.entry.perms for a in acl
    )


def _no_search(d: _Dir) -> None:
    if _denies(d, "search"):
        raise PermissionError(errno.EACCES, "search denied")


def _inherited(acl: list[_Ace], flag: str, *, windows: bool = False) -> list[_Ace]:
    """The entries a new file (`file_inherit`) or folder (`directory_inherit`) made in a folder whose ACL is `acl`
    gets: a file's act on it and pass nothing on; a folder's keep their flags but `only_inherit` (probed on APFS, S0061
    r6). In Windows mode (S0151), as Windows passes them on: a folder also gets each `file_inherit` entry without
    `directory_inherit` as an `only_inherit` one, to pass to the files made in it; an entry with `limit_inherit` passes
    to the new entry and stops there."""
    out: list[_Ace] = []
    for a in acl:
        e = a.entry
        stop = windows and "limit_inherit" in e.flags
        if flag in e.flags:
            if flag == "file_inherit" or stop:
                kept = frozenset({"inherited"})
            else:
                kept = (e.flags - {"only_inherit"}) | {"inherited"}
            out.append(_Ace(AclEntry(e.deny, e.perms, kept), a.applies))
        elif windows and flag == "directory_inherit" and "file_inherit" in e.flags and not stop:
            out.append(_Ace(AclEntry(e.deny, e.perms, e.flags | {"only_inherit", "inherited"}), a.applies))
    return out


@dataclass(frozen=True, slots=True)
class _Fault:
    at: int
    crash: bool
    err: int
    cut: int | None
    after: bool
    in_use: bool = False
    denied: bool = False


def _is(entries: dict[str, tuple[str, int]], key: str, ino: str | None) -> bool:
    """`key` names an entry, and, when the operation recorded which object it acted on (`ino`), that object."""
    return key in entries and (ino is None or entries[key][1] == int(ino))


def _apply(entries: dict[str, tuple[str, int]], op: tuple[str, ...]) -> None:
    """One entry operation on `entries`; it does nothing when its precondition does not hold. An unlink, a swap, a
    rename and a move recorded with the inode(s) they acted on (S0136) act only on those objects: a power loss that
    dropped the entry an earlier operation made under the same name never lets a later one move another object (a
    file system acts on the entry it found, not on a name; on a network share nothing is ever synced in between)."""
    kind = op[0]
    o = list(op)  # a list: each kind's own length
    if kind == "link":
        _, key, stored, ino = o
        if key not in entries:
            entries[key] = (stored, int(ino))
    elif kind == "unlink":
        if _is(entries, o[1], o[2] if len(o) > 2 else None):
            entries.pop(o[1])
    elif kind == "swap":
        ka, kb = o[1], o[2]
        ia_, ib_ = (o[3], o[4]) if len(o) > 3 else (None, None)
        if _is(entries, ka, ia_) and _is(entries, kb, ib_):
            (sa, ia), (sb, ib) = entries[ka], entries[kb]
            entries[ka], entries[kb] = (sa, ib), (sb, ia)
    elif kind == "rename":
        ks, kd, stored = o[1], o[2], o[3]
        if _is(entries, ks, o[4] if len(o) > 4 else None) and kd not in entries:
            entries[kd] = (stored, entries.pop(ks)[1])
    elif kind == "move":  # a plain rename: it replaces an entry at its target
        ks, kd, stored = o[1], o[2], o[3]
        if _is(entries, ks, o[4] if len(o) > 4 else None):
            entries[kd] = (stored, entries.pop(ks)[1])


def tears(data: bytes) -> tuple[bytes, ...]:
    """The torn shapes an unsynced file may take after a power loss (the module's docstring)."""
    half = len(data) // 2
    return data[:half], bytes(len(data)), bytes(half) + data[half:]


POSIX_RENAME = "a rename over a file that readers hold while sharing deletion"


class MemFS:
    """The fake (`ledger_engine.fs.port.FileSystem`)."""

    def __init__(self, *, case_insensitive: bool = True, stores_nfd: bool = False, windows: bool = False) -> None:
        self.nodes: dict[int, _Node] = {ROOT: _Dir(ci=case_insensitive, parent=ROOT)}
        self._next = ROOT + 1
        self.effects: list[str] = []
        self._faults: dict[int, _Fault] = {}
        self.on_effect: Callable[[int, str], None] | None = None
        self.on_read: Callable[[str], None] | None = None  # S0084: before each `sha256` (the create's read-back)
        self.stores_nfd = stores_nfd  # HFS+: every name stored in NFD, whatever spelling it was given (S0061 probe)
        self.lost_power = False  # a state a power loss left (`power_loss_states`), or one reached from such a state
        self.largest_chunk = 0  # the largest chunk a streamed create was given (S0081: never a whole document)
        self.mtimes: dict[int, int] = {}  # inode -> modification time, from a logical clock (`tick`)
        self._clock = 0
        self.volume_ids: dict[int, str | None] = {}  # dev -> the drive's UUID (None: it reports none); S0089
        self.volume_errors: set[int] = set()  # devs whose UUID cannot be read (`volume_id` raises `EIO`)
        self.fs_types: dict[int, str] = {}  # dev -> its file-system type name (default `apfs`; S0089 round 1)
        self.no_crtime: set[int] = set()  # devs whose file system keeps no creation time (`mark`: None; round 2)
        self.birth_moves: set[int] = set()  # devs where a rename in a folder moves its creation time (S0265)
        # S0130 (BL-0206): Windows' semantics for the mirror's publish: no link is made (`caps().links` False,
        # `symlink` refused), and a file another program holds open (`outside_hold`) cannot be removed or renamed,
        # away or over (probed, S0126 and S0130's P1); its modification time can still be set
        self.windows = windows
        self.held: set[int] = set()
        self.no_posix_rename: set[int] = set()  # devs whose volume lacks `FILE_SUPPORTS_POSIX_UNLINK_RENAME` (S0132)
        self.remote: set[int] = set()  # devs that are network shares: `remote()` (S0132, S0134)
        # S0149 (BL-0283), Windows mode only: files (by inode) whose data is only in the cloud and that Windows cannot
        # download now: `read` and `sha256` raise the adapter's `CloudUnavailable`, as its `ReadFile` does offline
        self.cloud_offline: set[int] = set()
        self.sync_refused: set[int] = set()  # devs whose server refuses a folder's sync (S0136; the docstring)

    def stored(self, name: str) -> str:
        """The spelling the volume keeps for a name it is given."""
        return unicodedata.normalize("NFD", name) if self.stores_nfd else name

    # -- injection ---------------------------------------------------------------------------------------------
    def inject(
        self,
        at: int,
        *,
        crash: bool = True,
        err: int = errno.ENOSPC,
        cut: int | None = None,
        after: bool = False,
        in_use: bool = False,
        denied: bool = False,
    ) -> None:
        """A fault at effect `at`: a crash, or (`crash=False`) the error `err`; with `in_use`, the Windows adapter's
        `InUseError` (a sharing violation, `EBUSY`), with `denied` its `ReplaceDenied` (a plain rename over a file
        refused `ACCESS_DENIED`, `EACCES`; S0148), whatever `err` says. No effect raises the adapter's
        `CloudUnavailable`: it comes only from a read of a file's data (`outside_cloud_offline`; S0149 round 1, V2)."""
        self._faults[at] = _Fault(at=at, crash=crash, err=err, cut=cut, after=after, in_use=in_use, denied=denied)

    def _effect(self, label: str, do: Callable[[], None], write: Callable[[int], None] | None = None) -> None:
        """One numbered effect: `do` carries it out, unless an injected fault comes first (a write first writes its
        `cut` prefix) or after it (`after`)."""
        i = len(self.effects)
        if self.on_effect is not None:
            self.on_effect(i, label)
        self.effects.append(label)
        f = self._faults.pop(i, None)
        if f is None:
            do()
            return
        if f.after:
            with contextlib.suppress(OSError):  # the call answers the injected error (a share's refused sync, S0136)
                do()
        elif write is not None and f.cut is not None:
            write(f.cut)
        if f.crash:
            raise Crash(label)
        if f.in_use:
            raise InUseError(label)  # the effect it was injected at
        if f.denied:
            raise ReplaceDenied(label)
        raise OSError(f.err, f"injected at {label}")

    # -- tree ------------------------------------------------------------------------------------------------
    def _dir(self, ino: int) -> _Dir:
        node = self.nodes[ino]
        if not isinstance(node, _Dir):
            raise NotADirectoryError(errno.ENOTDIR, "not a directory")
        return node

    def _new(self, node: _Node) -> int:
        ino = self._next
        self._next += 1
        if isinstance(node, _Dir) and node.born == 0:
            node.born = BORN_BASE + ino * 1_000_000_007  # distinct per folder, with nanoseconds
        self.nodes[ino] = node
        self.tick(ino)
        return ino

    def tick(self, ino: int) -> None:
        """The inode was made or changed now: its modification time is the clock's next value (a file's on a write, a
        folder's when an entry is made, renamed or removed in it by the port; a rename keeps a file's)."""
        self._clock += 1
        self.mtimes[ino] = self._clock

    def _find(self, d: _Dir, name: str) -> tuple[str, int] | None:
        return d.entries.get(_key(name, d.ci))

    def _walk(self, path: str, depth: int = 0, *, search: bool = False) -> tuple[list[str], int, list[str], list[bool]]:
        """Resolve `path` as far as it exists, following links: the stored names of the existing part, its inode, the
        rest as written, and per component whether its directory is case-insensitive. With `search` (the port's
        calls), a folder whose ACL denies us `search` refuses the lookup (`EACCES`)."""
        todo = list(split_absolute(path))
        names: list[str] = []
        cis: list[bool] = []
        ino = parent = ROOT
        hops = 0
        while todo:
            node = self.nodes[ino]
            if not isinstance(node, _Dir):
                break
            if search:
                _no_search(node)
            hit = self._find(node, todo[0])
            if hit is None:
                break
            stored, child = hit
            target = self.nodes[child]
            if isinstance(target, _Link):
                hops += 1
                if hops + depth > 40:
                    raise OSError(errno.ELOOP, "too many links")
                if self._walk(self._absolute(target.target, names), depth + hops, search=search)[2]:
                    break  # a dangling link is absent, as `stat` (macOS) sees it: its own name is missing
                todo = list(split_absolute(self._absolute(target.target, names))) + todo[1:]
                names, cis, ino = [], [], ROOT
                continue
            names.append(stored)
            cis.append(node.ci)
            parent, ino = ino, child
            todo.pop(0)
        last = self.nodes[ino]
        rest_ci = last.ci if isinstance(last, _Dir) else self._dir(parent).ci
        return names, ino, todo, cis + [rest_ci] * len(todo)

    @staticmethod
    def _absolute(target: str, folder: list[str]) -> str:
        """A link's target as an absolute path: a relative one (one name, a link of ours) is in the link's folder."""
        return target if target.startswith("/") else "/" + "/".join([*folder, target])

    def nlink(self, ino: int) -> int:
        return sum(1 for d in self.nodes.values() if isinstance(d, _Dir) for _, i in d.entries.values() if i == ino)

    def path_of(self, ino: int) -> str:
        """The current path of a directory inode (its entries chain to the root)."""
        parts: list[str] = []
        while ino != ROOT:
            d = self._dir(ino)
            parent = self._dir(d.parent)
            hit = next(((s, i) for s, i in parent.entries.values() if i == ino), None)
            if hit is None:
                raise FileNotFoundError(errno.ENOENT, "directory removed")
            parts.append(hit[0])
            ino = d.parent
        return "/" + "/".join(reversed(parts))

    # -- the port ----------------------------------------------------------------------------------------------
    def resolve(self, path: str) -> Resolved:
        names, ino, rest, cis = self._walk(path, search=True)
        rules = tuple(FoldRule(nfd=True, casefold=ci) for ci in cis)
        last = self.nodes[ino]
        # a file is on its folder's drive, as `stat` answers (S0089: a ledger on a mounted drive)
        holder = last if isinstance(last, _Dir) else self._dir(self._walk("/" + "/".join(names[:-1]))[1])
        dev = holder.dev
        return Resolved(existing=tuple(names), rest=tuple(rest), rules=rules, identity=(dev, ino))

    def same_path(self, now: str, recorded: str) -> bool:
        """`FileSystem.same_path`: macOS's rule (after NFD), which the fake models."""
        return same_path(now, recorded)

    def open_dir(self, path: str) -> MemDir:
        _, ino, rest, _ = self._walk(path, search=True)
        if rest:
            raise FileNotFoundError(errno.ENOENT, "no such directory")
        if _denies(self._dir(ino), "list"):
            raise PermissionError(errno.EACCES, "list denied")  # `open(O_RDONLY)` of the folder (probed on APFS)
        return MemDir(self, ino)

    # -- outside programs (durable, not effects) -----------------------------------------------------------------
    def _parent_and_name(self, path: str) -> tuple[_Dir, str]:
        parts = split_absolute(path)
        _, ino, rest, _ = self._walk("/" + "/".join(parts[:-1]))
        if rest:
            raise FileNotFoundError(errno.ENOENT, "no parent")
        return self._dir(ino), parts[-1]

    def outside_mkdirs(
        self,
        path: str,
        *,
        case_insensitive: bool | None = None,
        no_swap: bool | None = None,
        no_excl: bool | None = None,
    ) -> None:
        """Make every missing folder of `path`, durably; each new one on its parent's volume, the last one with the
        given case rule and capabilities (`no_swap`: no RENAME_SWAP; `no_excl`: no RENAME_EXCL)."""
        parts = split_absolute(path)
        for i in range(1, len(parts) + 1):
            d, name = self._parent_and_name("/" + "/".join(parts[:i]))
            if self._find(d, name) is None:
                pino = next(k for k, v in self.nodes.items() if v is d)
                last = i == len(parts)
                ci = case_insensitive if last and case_insensitive is not None else d.ci
                ns = no_swap if last and no_swap is not None else d.no_swap
                nx = no_excl if last and no_excl is not None else d.no_excl
                ino = self._new(_Dir(ci=ci, parent=pino, no_swap=ns, no_excl=nx))
                d.entries[_key(name, d.ci)] = (self.stored(name), ino)
                d.durable = dict(d.entries)
                d.pending = []

    def outside_write(self, path: str, data: bytes, *, mode: int = 0o644, new_inode: bool = False) -> None:
        """An editor's durable save: in place (its data synced), or with `new_inode` as a save by rename (a new file
        under the name, the folder synced); a new entry is synced with its folder."""
        d, name = self._parent_and_name(path)
        hit = self._find(d, name)
        if hit is None or new_inode:
            ino = self._new(_File(data=data, synced=data, mode=mode))
            d.entries[_key(name, d.ci)] = (self.stored(name), ino)
            d.durable = dict(d.entries)
            d.pending = []
            return
        node = self.nodes[hit[1]]
        if not isinstance(node, _File):
            raise IsADirectoryError(errno.EISDIR, "not a file")
        node.data = node.synced = data
        self.tick(hit[1])

    def outside_mtime(self, path: str, mtime_ns: int) -> None:
        """`touch -t`, or a clock set back: the entry at `path` (not followed) gets this modification time."""
        d, name = self._parent_and_name(path)
        hit = self._find(d, name)
        if hit is None:
            raise FileNotFoundError(errno.ENOENT, "no entry")
        self.mtimes[hit[1]] = mtime_ns

    def _at(self, path: str) -> _Node:
        _, ino, rest, _ = self._walk(path)
        if rest:
            raise FileNotFoundError(errno.ENOENT, "no entry")
        return self.nodes[ino]

    def outside_write_unsynced(self, path: str, data: bytes) -> None:
        """An editor's in-place save it did not sync (§13: an outside save need not be durable; S0101, BL-0225 F1): the
        file at `path` holds `data` now, while its data on the disk stays what its last sync left, so a power loss may
        keep either, or tear it. Its entry is unchanged."""
        _, ino, rest, _ = self._walk(path)
        if rest:
            raise FileNotFoundError(errno.ENOENT, "no entry")
        node = self.nodes[ino]
        if not isinstance(node, _File):
            raise IsADirectoryError(errno.EISDIR, "not a file")
        node.data = data
        self.tick(ino)

    def outside_rename_unsynced(self, path: str, data: bytes, *, synced: bool = True) -> None:
        """Another program's save by rename that syncs no folder (S0101 round 1, red team F2): a new file holding
        `data` (its data synced, or with `synced` False left unsynced: empty after a power loss) is linked under a
        temp name and moved over `path`; both entry operations stay pending until a sync of the folder, so a power loss
        may keep the old file at `path`. Not an effect."""
        d, name = self._parent_and_name(path)
        k = _key(name, d.ci)
        if k not in d.entries:
            raise FileNotFoundError(errno.ENOENT, "no entry")
        ino = self._new(_File(data=data, synced=data if synced else b"", mode=0o644))
        tmp = f".{name}.outside-save"
        tk = _key(tmp, d.ci)
        d.entries[k] = (self.stored(name), ino)
        d.pending.append(("link", tk, self.stored(tmp), str(ino)))
        d.pending.append(("move", tk, k, self.stored(name), str(ino)))

    def outside_unsynced(self, path: str, synced: bytes = b"") -> None:
        """The file at `path` was last written in place by a program that did not sync it (many editors do not): its
        bytes are in the page cache, and a power loss may leave it at `synced` (empty: an entry kept before its data),
        at its bytes, or torn (S0061 red team r4 F2)."""
        node = self._at(path)
        assert isinstance(node, _File)
        node.synced = synced

    def outside_link(self, path: str, new: str) -> None:
        """A second hard link `new` to the file at `path`, durably."""
        _, ino, rest, _ = self._walk(path)
        if rest or not isinstance(self.nodes[ino], _File):
            raise FileNotFoundError(errno.ENOENT, "no file")
        d, name = self._parent_and_name(new)
        if self._find(d, name) is not None:
            raise FileExistsError(errno.EEXIST, "exists")
        d.entries[_key(name, d.ci)] = (name, ino)
        d.durable = dict(d.entries)
        d.pending = []

    def outside_excl_refused_at_use(self, path: str, *, swap: bool = False) -> None:
        """The folder at `path` is on a volume without the swap and without the exclusive rename that says so only
        when the exclusive rename is used (S0125 round 1, owner: "A2": Linux's `RENAME_NOREPLACE`): `caps` offers
        `excl` until the first `rename_excl`, which raises `NotOffered` with nothing done; after it, `caps` says no.
        Calling it again starts a fresh job's knowledge. With `swap`, a volume that has the swap (so the write mode
        is `SWAP` until the refusal): no probed volume is so, since every swap type accepts `RENAME_NOREPLACE`
        (S0156, BL-0277 (2): SWAP mode never falls back)."""
        node = self._at(path)
        assert isinstance(node, _Dir)
        node.no_swap = not swap
        node.no_excl = True
        node.excl_unknown = True

    def outside_no_swap(self, path: str, *, excl: bool = False) -> None:
        """The folder at `path` is now on a volume without RENAME_SWAP (as if the ledger were on another drive under
        the same path): with `excl`, one that has RENAME_EXCL (HFS+); without, one that has neither (exFAT, FAT, a
        network share), whose rename over an entry a power loss may split (the module's docstring)."""
        node = self._at(path)
        assert isinstance(node, _Dir)
        node.no_swap = True
        node.no_excl = not excl

    def outside_rename_case(self, path: str, spelling: str) -> None:
        """Rename an entry to another spelling of its name (a case-only rename on a case-insensitive volume),
        durably."""
        d, name = self._parent_and_name(path)
        key = _key(name, d.ci)
        assert _key(spelling, d.ci) == key
        d.entries[key] = (spelling, d.entries[key][1])
        d.durable = dict(d.entries)
        d.pending = []

    def outside_lock(self, path: str) -> None:
        """`chflags uchg`: the file cannot be swapped, renamed or removed; a folder cannot be removed, nor any entry
        added, renamed or removed in it (probed on APFS, S0061 r6)."""
        node = self._at(path)
        assert isinstance(node, _File | _Dir)
        node.locked = True

    def outside_cloud_offline(self, path: str) -> None:
        """Windows mode (S0149, BL-0283): the file at `path` is made cloud-only by its sync app (OneDrive's "free up
        space") and the app cannot download it now (offline, not running): `read` and `sha256` raise
        `CloudUnavailable` until a new object replaces it (our save's rename leaves a plain file, as on the runner)."""
        _, ino, rest, _ = self._walk(path)
        assert not rest
        assert isinstance(self.nodes[ino], _File)
        self.cloud_offline.add(ino)

    def outside_hold(self, path: str) -> None:
        """Windows (S0130): a reader holds the file open without sharing deletion (SQLite's own open, Python's
        `open`): until `outside_release`, removing it, renaming it away or over it, and asking for delete access to it
        (`allowed`) are refused as the adapter refuses them (S0148): a plain rename over it `ReplaceDenied` (`EACCES`,
        Windows' `ACCESS_DENIED`), `rename_shared` over it a plain `PermissionError`, the others `InUseError` (`EBUSY`,
        a sharing violation). In POSIX mode (no such hold exists on macOS or Linux; kept so the publish sweeps run in
        both forms) removing it or renaming it, away or over, is refused `PermissionError` (`EACCES`), as before S0148,
        and `allowed` does not see it. **Limit (the hold model):** the hold refuses only delete-type operations (S0130's
        model): a reader that shares reading only would also refuse a write open (the rollback's `_flush` on a share,
        which a real such holder makes `Unfinished`, truthfully), which the fake lets through (S0148 round 1, red team
        note)."""
        _, ino, rest, _ = self._walk(path)
        assert not rest
        assert isinstance(self.nodes[ino], _File)
        self.held.add(ino)

    def outside_release(self, path: str) -> None:
        _, ino, rest, _ = self._walk(path)
        assert not rest
        self.held.discard(ino)

    def outside_unlock(self, path: str) -> None:
        node = self._at(path)
        assert isinstance(node, _File | _Dir)
        node.locked = False

    def outside_setxattr(self, path: str, key: str, value: bytes) -> None:
        node = self._at(path)
        assert isinstance(node, _File)
        node.xattrs[key] = value

    def xattrs(self, path: str) -> dict[str, bytes]:
        node = self._at(path)
        assert isinstance(node, _File)
        return dict(node.xattrs)

    def outside_deny(self, path: str, right: Right) -> None:
        """An ACL or mode that denies `right` on the file or folder at `path` (on a folder, DELETE is delete_child)."""
        node = self._at(path)
        assert isinstance(node, _File | _Dir)
        node.deny.add(right)

    def outside_acl(self, path: str, entry: AclEntry, *, applies: bool = True) -> None:
        """`chmod +a` on the file or folder at `path` (the module's docstring); `applies`: the kernel applies it to us
        (False: an entry for another user or a group we are not in)."""
        node = self._at(path)
        assert isinstance(node, _File | _Dir)
        node.acl.append(_Ace(entry, applies))

    def outside_grant_no_delete(self, path: str, *, new: bool = True, own: bool = False) -> None:
        """Windows mode (S0151): the folder's allow entries grant what is made in it no DELETE (`new`; passed to the
        folders made in it), and with `own` the file or folder at `path` itself none: a missing allow, which no deny
        entry shows (the fake's deny entries alone never model it)."""
        node = self._at(path)
        assert isinstance(node, _File | _Dir)
        node.ungranted = own
        if isinstance(node, _Dir):
            node.new_ungranted = new

    def outside_new_folders_read_only(self, path: str) -> None:
        """Windows mode (S0152, BL-0283): every folder the port makes in the folder at `path`, and in a folder made
        there, gets the read-only attribute, as OneDrive gives it to every folder made in it once it syncs it (the
        owner's hand check, 2026-11-26: within 2 s). The fake marks it at once, the earliest OneDrive could."""
        assert self.windows
        node = self._at(path)
        assert isinstance(node, _Dir)
        node.new_readonly = True

    def read_only(self, path: str) -> bool:
        """The test's own look (not the port's, whose `stat` reports only a file `locked` in Windows mode): whether the
        file or folder at `path` has the read-only attribute (`uchg` in POSIX mode)."""
        node = self._at(path)
        assert isinstance(node, _File | _Dir)
        return node.locked

    def outside_acl_clear(self, path: str) -> None:
        """`chmod -N`: every ACL entry of the file or folder at `path` removed."""
        node = self._at(path)
        assert isinstance(node, _File | _Dir)
        node.acl.clear()

    def outside_remove(self, path: str) -> None:
        """The user deletes the file (or empty folder, or link) at `path` (Finder, the shell), durably."""
        d, name = self._parent_and_name(path)
        hit = self._find(d, name)
        if hit is None:
            raise FileNotFoundError(errno.ENOENT, "no entry")
        node = self.nodes[hit[1]]
        assert not isinstance(node, _Dir) or not node.entries
        del d.entries[_key(name, d.ci)]
        d.durable = dict(d.entries)
        d.pending = []

    def outside_mount(self, path: str, dev: int) -> None:
        """Another volume mounted at the folder `path` (S0087): it and every folder in it report `dev`, as `stat` of
        a mount point and of what is under it does (red team F1)."""
        _, ino, rest, _ = self._walk(path)
        assert not rest
        stack = [ino]
        while stack:
            d = self._dir(stack.pop())
            d.dev = dev
            stack.extend(i for _, i in d.entries.values() if isinstance(self.nodes[i], _Dir))

    def volume_of(self, dev: int) -> str | None:
        """The UUID the drive `dev` reports (S0089): set by `outside_volume_id`, else one derived from `dev`, so two
        volumes of the fake never share one."""
        return self.volume_ids.get(dev, f"00000000-0000-3000-8000-{dev:012x}")  # version 3, as FAT's

    def outside_volume_id(self, dev: int, uuid: str | None) -> None:
        """The drive `dev` now reports `uuid` (None: none at all): another drive mounted at the same path, with the
        same folders and files (a cloned stick), or a volume kind that has no UUID (S0089)."""
        self.volume_ids[dev] = uuid

    def outside_fs_type(self, dev: int, fs_type: str) -> None:
        """The drive `dev`'s file system is `fs_type` (`msdos`, `exfat`, ...; S0089 round 1)."""
        self.fs_types[dev] = fs_type

    def outside_born(self, path: str, born: int) -> None:
        """The folder `path` now reports the creation time `born` (ns): a FAT drive read in another time zone, or
        another drive's folder (S0089 round 1)."""
        node = self._at(path)
        assert isinstance(node, _Dir)
        node.born = born

    def outside_volume_error(self, dev: int) -> None:
        """Asking the drive `dev` for its UUID now fails (`EIO`; S0089)."""
        self.volume_errors.add(dev)

    def outside_fifo(self, path: str) -> None:
        d, name = self._parent_and_name(path)
        d.entries[_key(name, d.ci)] = (name, self._new(_Other()))
        d.durable = dict(d.entries)
        d.pending = []

    def outside_symlink(self, path: str, target: str) -> None:
        d, name = self._parent_and_name(path)
        if self._find(d, name) is not None:
            raise FileExistsError(errno.EEXIST, "exists")
        d.entries[_key(name, d.ci)] = (name, self._new(_Link(target=target)))
        d.durable = dict(d.entries)
        d.pending = []

    def outside_move(self, path: str, to: str) -> None:
        """Move an entry to another folder, durably (a folder moved away, so a link can take its place)."""
        d, name = self._parent_and_name(path)
        hit = self._find(d, name)
        if hit is None:
            raise FileNotFoundError(errno.ENOENT, "no entry")
        nd, nname = self._parent_and_name(to)
        if self._find(nd, nname) is not None:
            raise FileExistsError(errno.EEXIST, "exists")
        del d.entries[_key(name, d.ci)]
        nd.entries[_key(nname, nd.ci)] = (nname, hit[1])
        node = self.nodes[hit[1]]
        if isinstance(node, _Dir):
            node.parent = next(k for k, v in self.nodes.items() if v is nd)
        for x in (d, nd):
            x.durable = dict(x.entries)
            x.pending = []

    # -- observation ---------------------------------------------------------------------------------------------
    def snapshot(self) -> dict[str, tuple[object, ...]]:
        """Every path now: ("file", bytes, mode), ("dir",) or ("link", target), by stored names from the root."""
        out: dict[str, tuple[object, ...]] = {}

        def walk(ino: int, prefix: str) -> None:
            d = self._dir(ino)
            for stored, child in sorted(d.entries.values()):
                p = f"{prefix}/{stored}"
                node = self.nodes[child]
                if isinstance(node, _File):
                    out[p] = ("file", node.data, node.mode)
                elif isinstance(node, _Link):
                    out[p] = ("link", node.target)
                elif isinstance(node, _Other):
                    out[p] = ("other",)
                else:
                    out[p] = ("dir",)
                    walk(child, p)

        walk(ROOT, "")
        return out

    def names_in(self, path: str) -> list[str]:
        """The stored names in the folder at `path`, sorted."""
        _, ino, rest, _ = self._walk(path)
        assert not rest
        return sorted(s for s, _ in self._dir(ino).entries.values())

    def file(self, path: str) -> bytes | None:
        """A file's bytes now (following links), or None when absent."""
        _, ino, rest, _ = self._walk(path)
        if rest:
            return None
        node = self.nodes[ino]
        return node.data if isinstance(node, _File) else None

    def synced_file(self, path: str) -> bytes | None:
        """A file's bytes as its last data sync left them (following links), or None when absent: what a power loss
        keeps of it once its entry is durable (S0101)."""
        _, ino, rest, _ = self._walk(path)
        if rest:
            return None
        node = self.nodes[ino]
        return node.synced if isinstance(node, _File) else None

    def power_loss_states(self) -> Iterator[MemFS]:
        """Every state a power loss may leave now (see the module's docstring), each a fresh `MemFS` that is fully
        durable."""
        dirs = [(ino, d) for ino, d in self.nodes.items() if isinstance(d, _Dir)]
        choices = [list(itertools.product((False, True), repeat=len(d.pending))) for _, d in dirs]
        total = 1
        for c in choices:
            total *= len(c)
        if total > MAX_STATES:
            pytest.fail(f"{total} entry outcomes: too many for an exhaustive power loss")
        seen: set[tuple[object, ...]] = set()
        for pick in itertools.product(*choices):
            tables: dict[int, dict[str, tuple[str, int]]] = {}
            for (ino, d), keep in zip(dirs, pick, strict=True):
                t = dict(d.durable)
                for op, k in zip(d.pending, keep, strict=True):
                    if k:
                        _apply(t, op)
                tables[ino] = t
            reach: list[int] = []
            stack = [ROOT]
            while stack:
                ino = stack.pop()
                reach.append(ino)
                stack.extend(i for _, i in tables.get(ino, {}).values() if isinstance(self.nodes[i], _Dir))
            files = sorted({i for ino in reach for _, i in tables[ino].values() if isinstance(self.nodes[i], _File)})
            options: list[list[bytes]] = []
            for i in files:
                f = self.nodes[i]
                assert isinstance(f, _File)
                opts = [f.synced] if f.data == f.synced else [f.synced, f.data, *tears(f.data)]
                options.append(list(dict.fromkeys(opts)))
            for datas in itertools.product(*options):
                sig = (tuple(sorted((k, tuple(sorted(v.items()))) for k, v in tables.items())), tuple(datas))
                if sig in seen:
                    continue
                seen.add(sig)
                yield self._durable_copy(tables, dict(zip(files, datas, strict=True)), reach)

    def _durable_copy(
        self, tables: dict[int, dict[str, tuple[str, int]]], datas: dict[int, bytes], reach: list[int]
    ) -> MemFS:
        out = MemFS(stores_nfd=self.stores_nfd, windows=self.windows)  # a power loss ends every reader's hold
        out.lost_power = True
        out.nodes = {}
        out._next = self._next
        out.mtimes = dict(self.mtimes)
        out._clock = self._clock
        out.volume_ids = dict(self.volume_ids)
        out.volume_errors = set(self.volume_errors)
        out.fs_types = dict(self.fs_types)
        out.no_crtime = set(self.no_crtime)
        out.birth_moves = set(self.birth_moves)
        out.no_posix_rename = set(self.no_posix_rename)
        out.remote = set(self.remote)
        out.cloud_offline = set(self.cloud_offline)
        out.sync_refused = set(self.sync_refused)
        for ino in reach:
            d = self.nodes[ino]
            assert isinstance(d, _Dir)
            out.nodes[ino] = _Dir(
                ci=d.ci,
                parent=ROOT,
                entries=dict(tables[ino]),
                durable=dict(tables[ino]),
                mode=d.mode,
                deny=set(d.deny),
                no_swap=d.no_swap,
                no_excl=d.no_excl,
                excl_unknown=d.excl_unknown,
                acl=list(d.acl),
                locked=d.locked,
                dev=d.dev,
                born=d.born,
                ungranted=d.ungranted,
                new_ungranted=d.new_ungranted,
                new_readonly=d.new_readonly,
            )
        for ino in reach:
            for _, child in tables[ino].values():
                node = self.nodes[child]
                if isinstance(node, _Dir):
                    out_d = out.nodes[child]
                    assert isinstance(out_d, _Dir)
                    out_d.parent = ino
                elif isinstance(node, _File):
                    out.nodes[child] = _File(
                        data=datas[child],
                        synced=datas[child],
                        mode=node.mode,
                        xattrs=dict(node.xattrs),
                        locked=node.locked,
                        deny=set(node.deny),
                        acl=list(node.acl),
                        ungranted=node.ungranted,
                    )
                elif isinstance(node, _Link):
                    out.nodes[child] = _Link(target=node.target)
                else:
                    out.nodes[child] = _Other()
        return out


class MemDir:
    """A handle on one directory of a `MemFS` (`ledger_engine.fs.port.DirHandle`)."""

    def __init__(self, fs: MemFS, ino: int) -> None:
        self._fs = fs
        self._ino = ino
        self._closed = False
        self._last = fs.path_of(ino)  # what F_GETPATH answers once the folder is removed: its old path (APFS)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._closed = True

    @property
    def _d(self) -> _Dir:
        if self._closed:
            raise MalformedPathError("closed_handle")
        return self._fs._dir(self._ino)

    def _label(self, what: str, *names: str) -> str:
        try:
            where = self._fs.path_of(self._ino)
        except FileNotFoundError:
            where = "<removed>"
        return f"{what} {where}:" + ",".join(names)

    def device(self) -> int:
        return self._d.dev

    def remote(self) -> bool | None:
        """`DirHandle.remote` (S0134): in Windows mode whether this folder's drive is in `remote`; in POSIX mode None,
        not answered, as the macOS and Linux adapters (owner, 2026-11-19: "Windows only (Recommended)"). Asking is not
        an effect."""
        return self._d.dev in self._fs.remote if self._fs.windows else None

    def identity(self) -> tuple[int, int]:
        return (self._d.dev, self._ino)

    def volume_id(self) -> str | None:
        """The UUID of this folder's drive (`DirHandle.volume_id`; S0089): `MemFS.volume_of`; `EIO` when it cannot
        be read (`outside_volume_error`). Asking writes nothing and is not an effect."""
        dev = self._d.dev
        if dev in self._fs.volume_errors:
            raise OSError(errno.EIO, "injected: the volume UUID cannot be read")
        return self._fs.volume_of(dev)

    def mark(self) -> FolderMark:
        """`DirHandle.mark` (S0089 round 1): `volume_id`, the drive's `fs_types` entry (`apfs` by default) and the
        folder's `born`. Asking writes nothing and is not an effect."""
        d = self._d
        moves = d.dev in self._fs.birth_moves  # Linux's exFAT, as the adapter says it (S0265)
        return FolderMark(self.volume_id(), self._fs.fs_types.get(d.dev, "apfs"), self.born(), moves)

    def born(self) -> int | None:
        """`DirHandle.born`: the folder's `born`, None on a dev in `no_crtime`. Asking is not an effect."""
        d = self._d
        return None if d.dev in self._fs.no_crtime else d.born

    def path(self) -> str:
        """The folder's path now; for a folder removed meanwhile, its last path (probed on APFS, S0061 red team L5)."""
        with contextlib.suppress(FileNotFoundError):
            self._last = self._fs.path_of(self._ino)
        return self._last

    def _entry(self, name: str) -> tuple[str, int] | None:
        d = self._d
        _no_search(d)
        return self._fs._find(d, check_name(name))

    def read(self, name: str, limit: int | None = None) -> bytes | None:
        hit = self._entry(name)
        if hit is None:
            return None
        node = self._fs.nodes[hit[1]]
        if isinstance(node, _Link):
            raise OSError(errno.ELOOP, "a link")
        if isinstance(node, _Dir):
            raise IsADirectoryError(errno.EISDIR, "a directory")
        if isinstance(node, _Other):
            raise OSError(errno.EINVAL, "not a regular file")
        if _denies(node, "read"):
            raise PermissionError(errno.EACCES, "read denied")
        if self._fs.windows and hit[1] in self._fs.cloud_offline:
            raise CloudUnavailable(None, "ReadFile", "(Win32 362)")  # as the adapter's `_win_error` (S0149)
        return node.data if limit is None else node.data[:limit]

    def read_identified(self, name: str) -> tuple[bytes, tuple[int, int]] | None:
        """`read` of the whole file with its identity (the port's docstring)."""
        hit = self._entry(name)
        data = self.read(name)
        if data is None or hit is None:
            return None
        return data, (self._d.dev, hit[1])

    def sync_file(self, name: str) -> tuple[int, int]:
        """`durable_sync` of the regular file `name`'s data, refused as `read` refuses (one effect); the identity of
        the object it synced."""
        hit = self._entry(name)
        if hit is None:
            raise FileNotFoundError(errno.ENOENT, "no entry")
        node = self._fs.nodes[hit[1]]

        def do() -> None:
            if isinstance(node, _Link):
                raise OSError(errno.ELOOP, "a link")
            if isinstance(node, _Dir):
                raise IsADirectoryError(errno.EISDIR, "a directory")
            if isinstance(node, _Other):
                raise OSError(errno.EINVAL, "not a regular file")
            node.synced = node.data

        self._fs._effect(self._label("sync_file", name), do)
        return self._d.dev, hit[1]

    def stat(self, name: str) -> EntryStat | None:
        hit = self._entry(name)
        if hit is None:
            return None
        node = self._fs.nodes[hit[1]]
        if _denies(node, "readattr") or _denies(node, "readsecurity"):
            raise PermissionError(errno.EACCES, "stat denied")  # `lstat` answers EACCES (probed on APFS, S0061 r6)
        kind = {_File: Kind.FILE, _Dir: Kind.DIR, _Link: Kind.LINK, _Other: Kind.OTHER}[type(node)]
        mode = node.mode if isinstance(node, _File | _Dir) else 0o777
        # Windows reports only a read-only file `locked` (the adapter's `stat`); a folder's attribute is not that
        locked = (isinstance(node, _File) or (isinstance(node, _Dir) and not self._fs.windows)) and node.locked
        return EntryStat(
            kind=kind,
            dev=node.dev if isinstance(node, _Dir) else self._d.dev,
            ino=hit[1],
            nlink=self._fs.nlink(hit[1]),
            mode=mode,
            locked=locked,
            mtime_ns=self._fs.mtimes.get(hit[1], 0),
        )

    def _unlocked(self, key: str, *, over: bool = False) -> None:
        """The entry `key` may be renamed away or removed: not locked, and its deletion allowed. `over`: a plain
        rename over it, which Windows refuses `ACCESS_DENIED` for a held or read-only file (`ReplaceDenied`, S0148)."""
        hit = self._d.entries.get(key)
        if hit is not None:
            node = self._fs.nodes[hit[1]]
            if over and self._fs.windows and isinstance(node, _File) and (node.locked or hit[1] in self._fs.held):
                raise ReplaceDenied(key, "in use by another program" if hit[1] in self._fs.held else "read-only")
            if (isinstance(node, _File) or (isinstance(node, _Dir) and not self._fs.windows)) and node.locked:
                raise PermissionError(errno.EPERM, "locked")  # Windows renames a read-only folder (S0132's P7)
            if hit[1] in self._fs.held and self._fs.windows:
                raise InUseError(key)
            if hit[1] in self._fs.held:  # POSIX mode: no such hold exists there; the S0130 model's answer as before
                raise PermissionError(errno.EACCES, "in use by another program")
            if not self._may_delete(node):
                raise PermissionError(errno.EACCES, "delete denied")

    def _may_delete(self, node: _Node) -> bool:
        """The entry `node` of this folder may be removed or renamed away. POSIX mode: the folder allows removals
        (`_may_remove`) and the entry's own deletion is not denied. Windows mode (S0151): Windows grants it when the
        folder grants `FILE_DELETE_CHILD` **or** the entry grants `DELETE` (no deny of `delete` on it, a file's own
        denied DELETE, or no allow that grants it: `ungranted`)."""
        own: set[Right] = node.deny if isinstance(node, _File | _Dir) else set()
        if self._fs.windows:
            by_entry = (
                not (isinstance(node, _File | _Dir) and node.ungranted)
                and not (isinstance(node, _File) and Right.DELETE in own)  # a folder's DELETE is its delete_child
                and not _denies(node, "delete")
            )
            return by_entry or self._may_remove()
        return (
            self._may_remove()
            and Right.DELETE not in own
            and not _denies(node, "delete")
            and not (isinstance(node, _Dir) and node.locked and not self._fs.windows)
        )

    def _may_remove(self) -> bool:
        """Entries of this folder may be removed or renamed away (`_RMFILE_OK`)."""
        d = self._d
        return (
            Right.CHANGE_ENTRIES not in d.deny
            and Right.DELETE not in d.deny
            and not _denies(d, "delete_child")
            and not _denies(d, "search")  # probed on APFS: `_RMFILE_OK` answers no under `deny search`
            and not self._folder_locked()
        )

    def _by_entry(self) -> bool:
        """Windows mode on a local NTFS drive (the adapter's `_by_entry`; S0151 round 1): removals judged per entry
        (`Caps.delete_by_entry`). A drive in `remote`, or of another type (`fs_types`), keeps the folder's own side
        alone, as before S0151."""
        dev = self._d.dev
        return self._fs.windows and dev not in self._fs.remote and self._fs.fs_types.get(dev) == "ntfs"

    def _new_deletable(self) -> bool:
        """Windows mode (S0151; the adapter's `_new_entries_deletable`): every file and folder made here, and in
        folders made here down to depth 2, may be removed: at each level by the folder it is made in (this folder's
        `_may_remove`; below, what a made folder inherits: no deny of `delete_child`, as the adapter asks only
        `FILE_DELETE_CHILD` there; a made folder that denies `search` refuses the save's writes in it, so nothing
        is made there to remove; S0151 round 2, V2-1) **or** by its own DELETE (no deny of `delete` it would
        inherit, and not `new_ungranted`; S0151 round 1, red team RT-1). The folder must be searchable."""
        d = self._d
        if _denies(d, "search"):
            return False
        holder = self._may_remove()
        level = d.acl
        for _ in range(NEW_ENTRY_DEPTH + 1):
            made = _inherited(level, "directory_inherit", windows=True)
            for new in (_inherited(level, "file_inherit", windows=True), made):
                if not holder and (d.new_ungranted or _acl_denies(new, "delete")):
                    return False
            holder = not _acl_denies(made, "delete_child")
            level = made
        return True

    def _folder_locked(self) -> bool:
        """`uchg` on this folder: no entry added, removed or renamed in it. Windows' read-only attribute on a folder
        refuses only the folder's own removal (probed, S0132's P7), never what happens inside it."""
        return self._d.locked and not self._fs.windows

    def _writable(self) -> None:
        d = self._d
        _no_search(d)  # every operation by name looks the name up first
        if self._folder_locked():
            raise PermissionError(errno.EPERM, "folder locked")
        if Right.CHANGE_ENTRIES in d.deny:
            raise PermissionError(errno.EACCES, "folder not writable")

    def _may_add(self, perm: str = "add_file") -> None:
        if _denies(self._d, perm):
            raise PermissionError(errno.EACCES, f"{perm} denied")

    def _offers(self, swap: bool) -> None:
        """The volume offers the call (`swap`: RENAME_SWAP, else RENAME_EXCL); else `ENOTSUP`, nothing done, as exFAT
        and HFS+ answer (probed, S0065; FAT does worse, which the macOS adapter refuses before the call)."""
        d = self._d
        if d.no_swap if swap else d.no_excl:
            if not swap and d.excl_unknown:
                d.excl_unknown = False  # S0125 round 1: refused at its first use, then known (as Linux learns it)
            raise NotOffered("RENAME_SWAP" if swap else "RENAME_EXCL")

    def allowed(self, name: str, right: Right) -> bool:
        d = self._d
        if name == ".":
            if right is Right.REMOVE_ENTRIES:
                return self._new_deletable() if self._by_entry() else self._may_remove()
            if right is Right.SEARCH:
                return not _denies(d, "search")
            if right is Right.CHANGE_ENTRIES and (
                self._folder_locked() or any(_denies(d, p) for p in ("add_file", "add_subdirectory", "search"))
            ):
                return False  # write and search, as `access(W_OK | X_OK)` answers (probed on APFS, S0061 r6)
            return right not in d.deny
        if _denies(d, "search"):
            return False
        hit = self._entry(name)
        if hit is None:
            return False
        node = self._fs.nodes[hit[1]]
        if right is Right.DELETE and hit[1] in self._fs.held and self._fs.windows:
            raise InUseError(name)  # delete access asked: Windows' sharing violation (the adapter's `allowed`)
        if right is Right.DELETE:
            return self._may_delete(node)
        if right is Right.READ_XATTRS and _denies(node, "readextattr"):
            return False
        own: set[Right] = node.deny if isinstance(node, _File | _Dir) else set()
        return right not in own

    def caps(self) -> Caps:
        d = self._d
        return Caps(
            swap=not d.no_swap,
            excl=not d.no_excl or d.excl_unknown,
            links=not self._fs.windows,
            delete_by_entry=self._by_entry(),
        )

    def acl(self) -> tuple[AclEntry, ...]:
        return tuple(a.entry for a in self._d.acl)

    def sha256(self, name: str, limit: int) -> tuple[str, int] | None:
        """As `read`, hashed (`DirHandle.sha256`). `on_read(label)` runs first (S0084: the conformance replay's hook
        at the create's read-back; a read is not an effect)."""
        if self._fs.on_read is not None:
            self._fs.on_read(self._label("sha256", name))
        data = self.read(name, limit)
        if data is None:
            return None
        return hashlib.sha256(data).hexdigest(), len(data)

    def create(self, name: str, data: bytes | Iterable[bytes], mode: int, like: str | None = None) -> tuple[int, int]:
        d = self._d
        key = _key(check_name(name), d.ci)
        source: _File | None = None
        if like is not None:
            hit = self._entry(like)
            node = None if hit is None else self._fs.nodes[hit[1]]
            if not isinstance(node, _File):
                raise OSError(errno.EINVAL, "not a regular file")
            source = node
        self._writable()
        self._may_add()
        f = _File(data=b"", synced=b"", mode=mode & 0o7777)
        made: list[int] = []

        def link() -> None:
            if key in d.entries:
                raise FileExistsError(errno.EEXIST, "exists")
            f.acl = _inherited(d.acl, "file_inherit")  # what the folder holds when the entry is made (S0061 r7)
            f.ungranted = self._fs.windows and d.new_ungranted
            ino = self._fs._new(f)
            made.append(ino)
            stored = self._fs.stored(name)
            d.entries[key] = (stored, ino)
            d.pending.append(("link", key, stored, str(ino)))
            self._fs.tick(self._ino)

        chunks: list[bytes] = []

        def whole() -> bytes:
            if isinstance(data, bytes):
                return data
            if not chunks:  # the iterable is read once, when the write happens (a streamed copy)
                for piece in data:
                    self._fs.largest_chunk = max(self._fs.largest_chunk, len(piece))
                    chunks.append(piece)
                chunks.append(b"")
            return b"".join(chunks)

        def write() -> None:
            if made:
                self._fs.tick(made[0])
            f.data = whole()
            if source is not None:
                if Right.READ_XATTRS in source.deny or _denies(source, "readextattr"):
                    raise PermissionError(errno.EACCES, "extended attributes not readable")
                if _denies(f, "writeextattr"):
                    raise PermissionError(errno.EACCES, "extended attributes not writable")
                f.xattrs = dict(source.xattrs)

        def cut(n: int) -> None:
            f.data = whole()[:n]

        def fsync() -> None:
            f.synced = f.data

        self._fs._effect(self._label("create", name), link)
        self._fs._effect(self._label("write", name), write, cut)
        self._fs._effect(self._label("fsync", name), fsync)
        return (self._d.dev, made[0])  # as `fstat` on its own descriptor would (its folder's volume: S0134)

    def swap(self, a: str, b: str) -> None:
        d = self._d
        ka, kb = _key(check_name(a), d.ci), _key(check_name(b), d.ci)

        def do() -> None:
            self._offers(swap=True)
            self._writable()
            if ka not in d.entries or kb not in d.entries:
                raise FileNotFoundError(errno.ENOENT, "no entry")
            self._unlocked(ka)
            self._unlocked(kb)
            guard = (str(d.entries[ka][1]), str(d.entries[kb][1]))
            _apply(d.entries, ("swap", ka, kb))
            d.pending.append(("swap", ka, kb, *guard))
            self._fs.tick(self._ino)
            self._renamed()

        self._fs._effect(self._label("swap", a, b), do)

    def rename_excl(self, src: str, dst: str) -> None:
        d = self._d
        ks, kd = _key(check_name(src), d.ci), _key(check_name(dst), d.ci)

        def do() -> None:
            self._offers(swap=False)
            self._writable()
            if ks not in d.entries:
                raise FileNotFoundError(errno.ENOENT, "no entry")
            if kd in d.entries:
                raise FileExistsError(errno.EEXIST, "exists")
            self._may_add()
            self._unlocked(ks)
            stored = self._fs.stored(dst)
            src = str(d.entries[ks][1])
            _apply(d.entries, ("rename", ks, kd, stored))
            d.pending.append(("rename", ks, kd, stored, src))
            self._fs.tick(self._ino)
            self._renamed()

        self._fs._effect(self._label("rename", src, dst), do)

    def _renamed(self) -> None:
        """Linux's exFAT (`birth_moves`, S0265): a rename in this folder sets its creation time to now (one second
        on: the drive compares exFAT's to the second)."""
        if self._d.dev in self._fs.birth_moves:
            self._d.born += 1_000_000_000

    def rename_shared(self, src: str, dst: str) -> None:
        """`rename` (S0130): on Windows a drive in `no_posix_rename` or `remote` refuses it (`NotOffered`, nothing
        done), as the adapter decides it by the volume's flag and `remote()` (S0132, BL-0294); a file held without
        delete sharing (`outside_hold`) still refuses it, with a plain `PermissionError` (`EACCES`): the adapter's
        `rename_shared` answers its status through `_nt_error`, never `ReplaceDenied`, which only the plain rename
        raises (S0148 round 1, V3)."""
        if self._fs.windows and (self._d.dev in self._fs.no_posix_rename or self._d.dev in self._fs.remote):
            raise NotOffered(POSIX_RENAME)
        try:
            self.rename(src, dst)
        except ReplaceDenied as e:
            raise PermissionError(errno.EACCES, str(e)) from None

    def clear_readonly(self, name: str) -> None:
        """Windows mode: the entry's read-only mark cleared (`outside_lock` undone), one effect; an absent name: the
        effect, nothing done. POSIX mode: nothing, and no effect (S0132, BL-0294; the module's docstring)."""
        key = _key(check_name(name), self._d.ci)
        if not self._fs.windows:
            return

        def do() -> None:
            _no_search(self._d)
            hit = self._d.entries.get(key)
            if hit is None:
                return
            node = self._fs.nodes[hit[1]]
            if isinstance(node, _File) and node.locked and self._fs.nlink(hit[1]) > 1:
                # never through a link (owner, 2026-11-19: "Never clear a linked file (Recommended)")
                raise OSError(errno.EMLINK, "a file with several links: its read-only attribute is not ours")
            if isinstance(node, _File | _Dir):
                node.locked = False

        self._fs._effect(self._label("clear_readonly", name), do)

    def rename(self, src: str, dst: str) -> None:
        """A plain rename (`renameat`): it replaces an entry at `dst` (not a folder). On a volume without RENAME_EXCL
        a replace is two entry operations a power loss may keep or drop on their own (the entry at `dst` removed, the
        rename): exFAT and FAT have no journal; elsewhere it is one."""
        d = self._d
        ks, kd = _key(check_name(src), d.ci), _key(check_name(dst), d.ci)

        def do() -> None:
            self._writable()
            if ks not in d.entries:
                raise FileNotFoundError(errno.ENOENT, "no entry")
            old = d.entries.get(kd)
            if old is not None and isinstance(self._fs.nodes[old[1]], _Dir):
                raise IsADirectoryError(errno.EISDIR, "a directory")
            self._may_add()
            self._unlocked(ks)
            if old is not None and old[1] != d.entries[ks][1]:
                self._unlocked(kd, over=True)
            stored = self._fs.stored(dst)
            src = str(d.entries[ks][1])
            _apply(d.entries, ("move", ks, kd, stored))
            if old is not None and d.no_excl:
                d.pending += [("unlink", kd, str(old[1])), ("rename", ks, kd, stored, src)]
            else:
                d.pending.append(("move", ks, kd, stored, src))
            self._fs.tick(self._ino)
            self._renamed()

        self._fs._effect(self._label("move", src, dst), do)

    def remove(self, name: str) -> None:
        d = self._d
        key = _key(check_name(name), d.ci)

        def do() -> None:
            self._writable()
            hit = d.entries.get(key)
            if hit is None:
                raise FileNotFoundError(errno.ENOENT, "no entry")
            if isinstance(self._fs.nodes[hit[1]], _Dir):
                raise IsADirectoryError(errno.EISDIR, "a directory")
            self._unlocked(key)
            del d.entries[key]
            d.pending.append(("unlink", key, str(hit[1])))
            self._fs.tick(self._ino)

        self._fs._effect(self._label("remove", name), do)

    def mkdir(self, name: str, mode: int = 0o755) -> None:
        d = self._d
        key = _key(check_name(name), d.ci)

        def do() -> None:
            self._writable()
            if key in d.entries:
                raise FileExistsError(errno.EEXIST, "exists")
            self._may_add("add_subdirectory")
            ino = self._fs._new(
                _Dir(
                    ci=d.ci,
                    parent=self._ino,
                    mode=mode & 0o7777,
                    dev=d.dev,
                    no_swap=d.no_swap,
                    no_excl=d.no_excl,
                    excl_unknown=d.excl_unknown,
                    acl=_inherited(d.acl, "directory_inherit", windows=self._fs.windows),
                    ungranted=self._fs.windows and d.new_ungranted,
                    new_ungranted=d.new_ungranted,
                    locked=self._fs.windows and d.new_readonly,  # OneDrive marks it read-only (S0152)
                    new_readonly=d.new_readonly,
                )
            )
            stored = self._fs.stored(name)
            d.entries[key] = (stored, ino)
            d.pending.append(("link", key, stored, str(ino)))
            self._fs.tick(self._ino)

        self._fs._effect(self._label("mkdir", name), do)

    def rmdir(self, name: str, *, made: bool = False) -> None:
        """`made` (S0152): in Windows mode an empty read-only folder's attribute is cleared first, as the adapter clears
        it on the object it opened for deletion (which a folder that grants no deletion refuses first); a folder that
        holds an entry answers `ENOTEMPTY` with nothing cleared; one effect, labelled `rmdir` as without it. POSIX
        mode: ignored."""
        d = self._d
        key = _key(check_name(name), d.ci)

        def do() -> None:
            self._writable()
            hit = d.entries.get(key)
            if hit is None:
                raise FileNotFoundError(errno.ENOENT, "no entry")
            node = self._fs.nodes[hit[1]]
            if not isinstance(node, _Dir):
                raise NotADirectoryError(errno.ENOTDIR, "not a directory")
            if node.entries:
                raise OSError(errno.ENOTEMPTY, "directory not empty")
            if made and self._fs.windows and node.locked:
                if not self._may_delete(node):
                    raise PermissionError(errno.EACCES, "delete denied")  # the adapter's open for deletion
                node.locked = False
            if self._fs.windows and node.locked:
                raise PermissionError(errno.EACCES, "a read-only folder")  # Windows: CANNOT_DELETE (S0132's P7)
            if not self._may_delete(node):
                raise PermissionError(errno.EACCES, "delete denied")
            del d.entries[key]
            d.pending.append(("unlink", key))
            self._fs.tick(self._ino)

        self._fs._effect(self._label("rmdir", name), do)

    def symlink(self, target: str, name: str) -> None:
        """A link of ours (S0087): one entry operation, durable after `sync`; its target is one name of this folder."""
        d = self._d
        key = _key(check_name(name), d.ci)
        check_name(target)
        if self._fs.windows:
            raise OSError(errno.ENOTSUP, "no links are made on Windows (the mirror's pointer file)")

        def do() -> None:
            self._writable()
            if key in d.entries:
                raise FileExistsError(errno.EEXIST, "exists")
            self._may_add()
            ino = self._fs._new(_Link(target=target))
            stored = self._fs.stored(name)
            d.entries[key] = (stored, ino)
            d.pending.append(("link", key, stored, str(ino)))
            self._fs.tick(self._ino)

        self._fs._effect(self._label("symlink", name), do)

    def readlink(self, name: str) -> str | None:
        hit = self._entry(name)
        if hit is None:
            return None
        node = self._fs.nodes[hit[1]]
        if not isinstance(node, _Link):
            raise OSError(errno.EINVAL, "not a link")
        return node.target

    def touch(self, name: str) -> None:
        """The entry's own modification time set to now (one effect, `touch`); a power loss keeps the times as they
        were set (the module's docstring)."""
        key = _key(check_name(name), self._d.ci)

        def do() -> None:
            hit = self._d.entries.get(key)
            if hit is None:
                raise FileNotFoundError(errno.ENOENT, "no entry")
            self._fs.tick(hit[1])

        self._fs._effect(self._label("touch", name), do)

    def open_child(self, name: str) -> MemDir:
        hit = self._entry(name)
        if hit is None:
            raise FileNotFoundError(errno.ENOENT, "no entry")
        node = self._fs.nodes[hit[1]]
        if isinstance(node, _Link):
            raise OSError(errno.ELOOP, "a link")  # O_NOFOLLOW
        if not isinstance(node, _Dir):
            raise NotADirectoryError(errno.ENOTDIR, "not a directory")
        if _denies(node, "list"):
            raise PermissionError(errno.EACCES, "list denied")
        return MemDir(self._fs, hit[1])

    def write_in(self, name: str, data: bytes) -> None:
        """Test only (the fake store, S0087): write `data` over the regular file `name`'s bytes without a sync, as
        SQLite writes into the file it opened (one effect, `write`; a cut writes a prefix)."""
        hit = self._entry(name)
        if hit is None:
            raise FileNotFoundError(errno.ENOENT, "no entry")
        f = self._fs.nodes[hit[1]]
        if not isinstance(f, _File):
            raise OSError(errno.EINVAL, "not a regular file")

        def do() -> None:
            f.data = data
            self._fs.tick(hit[1])

        def cut(n: int) -> None:
            f.data = data[:n]

        self._fs._effect(self._label("write", name), do, cut)

    def rule(self) -> FoldRule:
        """`DirHandle.rule` (S0117 round 3): the folder's own `ci`, as `resolve` takes it for the names in it."""
        return FoldRule(nfd=True, casefold=self._d.ci)

    def names(self) -> list[str]:
        d = self._d
        if _denies(d, "list"):
            raise PermissionError(errno.EACCES, "list denied")
        return sorted(s for s, _ in d.entries.values())

    def sync(self) -> None:
        d = self._d

        def do() -> None:
            if d.dev in self._fs.sync_refused:  # nothing made durable (a share's server, S0136)
                if self.remote() is True:
                    raise SyncRefused
                raise OSError(errno.EINVAL, "the folder's sync refused (a local volume)")
            d.durable = dict(d.entries)
            d.pending = []

        self._fs._effect(self._label("sync"), do)
