"""The file-system port on Linux (`ledger_engine.fs.linux`, through `ledger_engine.fs.this_os`; S0125, BL-0266;
`design/specs/engine-jobs.md` §6.2, §6.3, §6.8, §15): the primitives the durable order relies on, on the runner's real
disk (temp folders only, INV-24), and, opt-in, on scratch volumes the manual CI run formats (`FT_TEST_VOLUMES`:
vfat, exFAT, ext2, btrfs, xfs and a case-folding ext4; `ci.yml`, the engine job).

The ownership rule (owner, 2026-11-16: "Rule unchanged (Recommended)"): the Linux port writes exactly what the macOS
port writes; only the primitives differ, and where one cannot be given the port refuses or takes macOS's stated mode.
"""

from __future__ import annotations

import contextlib
import dataclasses
import errno
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import uuid
from collections.abc import Callable, Generator
from pathlib import Path
from typing import Final

import pytest

from ledger_engine.fs.port import Caps, FileSystem, FoldRule, Kind, Right
from ledger_engine.fs.this_os import for_this_os, legacy_locks_for_this_os
from ledger_engine.ledger.writer import Change, Landed, NotSaved, Reason, Step, durable_commit, sha256
from tests.clock_tick import wait_past_a_tick
from tests.fs.real_volume import Died, DyingFS, commit, real_volume_run, settled_mkdir

LINUX_ONLY = "the Linux adapter's own tests (macOS: tests/fs/test_darwin.py)"

if sys.platform != "linux":
    raise pytest.skip.Exception(LINUX_ONLY, allow_module_level=True)

pytestmark = pytest.mark.inv("INV-01")

FOREIGN = b"; another program's file\n"
UUID_SHAPE = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
SWAP_TYPES = frozenset({"ext4", "ext3", "xfs", "btrfs", "tmpfs", "f2fs"})


@pytest.fixture
def fs() -> FileSystem:
    return for_this_os()


def _findmnt(path: Path, column: str) -> str:
    return subprocess.run(  # noqa: S603 (a system tool, no shell)
        ["findmnt", "-n", "-o", column, "-T", str(path)],  # noqa: S607
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _bounded(fn: Callable[[], object]) -> bool:
    """Run `fn` on a thread; True when it ended. A hang detector only (the call ends in microseconds)."""
    done = threading.Event()

    def run() -> None:
        with contextlib.suppress(OSError):
            fn()
        done.set()

    threading.Thread(target=run, daemon=True).start()
    return done.wait(10)


# -- the primitives, as on macOS ---------------------------------------------------------------------------------------


def test_swap_exchanges_two_files_in_one_operation(fs: FileSystem, tmp_path: Path) -> None:
    (tmp_path / "a").write_bytes(b"A")
    (tmp_path / "b").write_bytes(b"B")
    ino_a = (tmp_path / "a").stat().st_ino
    with fs.open_dir(str(tmp_path)) as d:
        d.swap("a", "b")
    assert ((tmp_path / "a").read_bytes(), (tmp_path / "b").read_bytes()) == (b"B", b"A")
    assert (tmp_path / "b").stat().st_ino == ino_a


def test_swap_needs_both_names_and_an_exclusive_rename_refuses_an_existing_name(fs: FileSystem, tmp_path: Path) -> None:
    (tmp_path / "a").write_bytes(b"A")
    (tmp_path / "b").write_bytes(b"B")
    with fs.open_dir(str(tmp_path)) as d:
        with pytest.raises(FileNotFoundError):
            d.swap("a", "missing")
        with pytest.raises(FileExistsError):
            d.rename_excl("a", "b")
        d.rename_excl("a", "c")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["b", "c"]
    assert ((tmp_path / "b").read_bytes(), (tmp_path / "c").read_bytes()) == (b"B", b"A")


def test_create_is_exclusive_keeps_the_mode_asked_for_whatever_the_umask_and_refuses_a_link(
    fs: FileSystem, tmp_path: Path
) -> None:
    (tmp_path / "target").write_bytes(b"t")
    (tmp_path / "link").symlink_to(tmp_path / "target")
    old = os.umask(0o077)
    try:
        with fs.open_dir(str(tmp_path)) as d:
            ident = d.create("f", b"data", 0o644)
            with pytest.raises(FileExistsError):
                d.create("f", b"other", 0o644)
            with pytest.raises(FileExistsError):
                d.create("link", b"other", 0o644)
    finally:
        os.umask(old)
    st = (tmp_path / "f").stat()
    assert (stat.S_IMODE(st.st_mode), (tmp_path / "f").read_bytes()) == (0o644, b"data")
    assert ident == (st.st_dev, st.st_ino)
    assert (tmp_path / "target").read_bytes() == b"t"


def test_a_streamed_create_writes_every_chunk_in_order(fs: FileSystem, tmp_path: Path) -> None:
    with fs.open_dir(str(tmp_path)) as d:
        d.create("f", iter([b"one ", b"", b"two"]), 0o600)
    assert (tmp_path / "f").read_bytes() == b"one two"


def test_read_refuses_a_link_a_directory_and_a_fifo_without_blocking_and_answers_none_for_no_entry(
    fs: FileSystem, tmp_path: Path
) -> None:
    (tmp_path / "f").write_bytes(b"0123456789")
    (tmp_path / "link").symlink_to(tmp_path / "f")
    (tmp_path / "dir").mkdir()
    os.mkfifo(tmp_path / "fifo")
    with fs.open_dir(str(tmp_path)) as d:
        assert d.read("missing") is None
        assert d.read("f", 4) == b"0123"
        assert d.sha256("f", 4) == (sha256(b"0123"), 4)
        for name in ("link", "dir"):
            with pytest.raises(OSError):  # noqa: PT011 (any refusal)
                d.read(name)
        assert _bounded(lambda: d.read("fifo"))
        st = d.stat("fifo")
        assert st is not None
        assert st.kind is Kind.OTHER
        with pytest.raises(OSError):  # noqa: PT011
            d.read("fifo")


def test_read_identified_and_sync_file_name_the_object_they_met(fs: FileSystem, tmp_path: Path) -> None:
    (tmp_path / "f").write_bytes(b"x")
    st = (tmp_path / "f").stat()
    with fs.open_dir(str(tmp_path)) as d:
        assert d.read_identified("f") == (b"x", (st.st_dev, st.st_ino))
        assert d.sync_file("f") == (st.st_dev, st.st_ino)
        with pytest.raises(FileNotFoundError):
            d.sync_file("missing")


def test_a_handles_path_follows_its_folder_when_it_moves(fs: FileSystem, tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    with fs.open_dir(str(tmp_path / "a")) as d:
        assert d.path() == str(tmp_path / "a")
        (tmp_path / "a").rename(tmp_path / "b")
        (tmp_path / "a").symlink_to(tmp_path / "b")
        assert d.path() == str(tmp_path / "b")


def test_a_removed_folders_path_is_its_last_path_as_on_macos(fs: FileSystem, tmp_path: Path) -> None:
    """macOS's `F_GETPATH` answers a removed folder's last path (probed, S0125); Linux's `/proc/self/fd` link adds
    " (deleted)", which the adapter drops only for a folder that has no link left (`st_nlink` 0), so a live folder
    whose own name ends so keeps it."""
    (tmp_path / "x").mkdir()
    (tmp_path / "y (deleted)").mkdir()
    with fs.open_dir(str(tmp_path / "x")) as d, fs.open_dir(str(tmp_path / "y (deleted)")) as e:
        (tmp_path / "x").rmdir()
        assert d.path() == str(tmp_path / "x")
        assert e.path() == str(tmp_path / "y (deleted)")
        with pytest.raises(FileNotFoundError):
            d.create("f", b"", 0o600)


def test_open_dir_through_a_link_reports_the_real_folder_and_resolve_gives_the_canonical_path(
    fs: FileSystem, tmp_path: Path
) -> None:
    (tmp_path / "real").mkdir()
    (tmp_path / "real" / "f").write_bytes(b"")
    (tmp_path / "link").symlink_to(tmp_path / "real")
    with fs.open_dir(str(tmp_path / "link")) as d:
        assert d.path() == str(tmp_path / "real")
    r = fs.resolve(str(tmp_path / "link" / "f"))
    assert "/" + "/".join(r.existing) == str(tmp_path / "real" / "f")
    assert r.rest == ()
    r2 = fs.resolve(str(tmp_path / "link" / "new" / "g"))
    assert (r2.rest, "/" + "/".join(r2.existing)) == (("new", "g"), str(tmp_path / "real"))


def test_names_are_case_sensitive_and_never_normalized_on_a_linux_disk(fs: FileSystem, tmp_path: Path) -> None:
    """§6.3: Linux folds no names except in a case-folding folder or on a folding mount; the runner's disk folds
    none, so `Main.bean` and `main.bean` are two files and NFC and NFD spellings are two names."""
    (tmp_path / "Main.bean").write_bytes(b"A")
    (tmp_path / "main.bean").write_bytes(b"B")
    nfc, nfd = "é.bean", "é.bean"
    (tmp_path / nfc).write_bytes(b"C")
    (tmp_path / nfd).write_bytes(b"D")
    with fs.open_dir(str(tmp_path)) as d:
        assert d.rule() == FoldRule(nfd=False, casefold=False)
    r = fs.resolve(str(tmp_path / "main.bean"))
    assert r.existing[-1] == "main.bean"
    assert set(r.rules) == {FoldRule(nfd=False, casefold=False)}
    assert fs.resolve(str(tmp_path / nfd)).existing[-1] == nfd


def test_a_hard_linked_file_has_one_identity_and_each_name_its_own_canonical_path(
    fs: FileSystem, tmp_path: Path
) -> None:
    """S0060 red team 1, on Linux: the canonical path is the name asked for, read from its folder's listing, however
    recently the other name was looked up (the `/proc/self/fd` link of a file would name either)."""
    (tmp_path / "Ledger").mkdir()
    (tmp_path / "Other").mkdir()
    (tmp_path / "Ledger" / "Main.beancount").write_bytes(b"x")
    os.link(tmp_path / "Ledger" / "Main.beancount", tmp_path / "Other" / "copy.beancount")
    for _ in range(10):
        os.stat(tmp_path / "Other" / "copy.beancount")
        main = fs.resolve(f"{tmp_path}/Ledger/Main.beancount")
        assert main.existing[-2:] == ("Ledger", "Main.beancount")
        os.stat(tmp_path / "Ledger" / "Main.beancount")
        other = fs.resolve(f"{tmp_path}/Other/copy.beancount")
        assert other.existing[-2:] == ("Other", "copy.beancount")
        assert main.identity is not None
        assert main.identity == other.identity


def test_a_dangling_link_resolves_as_absent_with_its_own_name_missing(fs: FileSystem, tmp_path: Path) -> None:
    (tmp_path / "new.beancount").symlink_to(tmp_path / "nowhere" / "x.beancount")
    r = fs.resolve(f"{tmp_path}/new.beancount")
    assert r.rest == ("new.beancount",)
    assert "/" + "/".join(r.existing) == str(tmp_path)


def test_a_folder_that_may_be_searched_but_not_read_still_resolves(fs: FileSystem, tmp_path: Path) -> None:
    """The resolve walk opens a folder read-only, and with `O_PATH` where it may only be searched (mode 0311)."""
    if os.geteuid() == 0:
        pytest.skip("root passes every mode check")
    (tmp_path / "s" / "inner").mkdir(parents=True)
    (tmp_path / "s").chmod(0o311)
    try:
        r = fs.resolve(f"{tmp_path}/s/inner")
    finally:
        (tmp_path / "s").chmod(0o755)
    assert ("/" + "/".join(r.existing), r.rest) == (str(tmp_path / "s" / "inner"), ())


def test_resolve_refuses_relative_paths_and_dots(fs: FileSystem, tmp_path: Path) -> None:
    for bad in ("rel/x", str(tmp_path) + "/../x", str(tmp_path) + "/./x"):
        with pytest.raises(ValueError, match="malformed"):
            fs.resolve(bad)


def test_rename_remove_mkdir_rmdir_symlink_touch_and_open_child(fs: FileSystem, tmp_path: Path) -> None:
    (tmp_path / "a").write_bytes(b"A")
    (tmp_path / "b").write_bytes(b"B")
    (tmp_path / "real").mkdir()
    with fs.open_dir(str(tmp_path)) as d:
        d.rename("a", "b")  # a plain rename replaces its target
        d.mkdir("m", 0o700)
        d.symlink("b", "ln")
        assert d.readlink("ln") == "b"
        assert d.readlink("missing") is None
        st = d.stat("ln")
        assert st is not None
        assert st.kind is Kind.LINK
        os.utime(tmp_path / "b", ns=(1, 1))
        d.touch("ln")
        assert (tmp_path / "b").stat().st_mtime_ns == 1, "touch never follows a link"
        with d.open_child("real") as c:
            assert c.path() == str(tmp_path / "real")
        with pytest.raises(OSError):  # noqa: PT011 (a link is never followed)
            d.open_child("ln")
        (tmp_path / "m" / "f").write_bytes(b"")
        with pytest.raises(OSError) as full:  # noqa: PT011 (the errno is checked)
            d.rmdir("m")
        assert full.value.errno == errno.ENOTEMPTY
        (tmp_path / "m" / "f").unlink()
        d.rmdir("m")
        d.remove("ln")
        assert d.names() == ["b", "real"]
    assert (tmp_path / "b").read_bytes() == b"A"


def test_stat_gives_the_entrys_own_modification_time_not_a_links_target(fs: FileSystem, tmp_path: Path) -> None:
    (tmp_path / "f").write_bytes(b"")
    os.utime(tmp_path / "f", ns=(5, 5))
    (tmp_path / "ln").symlink_to("f")
    os.utime(tmp_path / "ln", ns=(7, 7), follow_symlinks=False)
    with fs.open_dir(str(tmp_path)) as d:
        f, ln = d.stat("f"), d.stat("ln")
    assert f is not None
    assert ln is not None
    assert (f.mtime_ns, ln.mtime_ns, f.locked, ln.kind) == (5, 7, False, Kind.LINK)


# -- the durable sync (§6.2): `fsync` on files and folders -------------------------------------------------------------


def test_every_sync_is_an_fsync_of_the_descriptor_and_an_error_is_never_hidden(
    fs: FileSystem, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = os.fsync
    synced: list[int] = []

    def spy(fd: int) -> None:
        synced.append(os.fstat(fd).st_ino)
        real(fd)

    monkeypatch.setattr("ledger_engine.fs.linux.os.fsync", spy)
    with fs.open_dir(str(tmp_path)) as d:
        d.create("f", b"x", 0o600)
        d.sync()
        d.sync_file("f")
    ino_f, ino_dir = (tmp_path / "f").stat().st_ino, tmp_path.stat().st_ino
    assert synced == [ino_f, ino_dir, ino_f]

    def failing(fd: int) -> None:
        raise OSError(errno.EIO, "I/O error")

    monkeypatch.setattr("ledger_engine.fs.linux.os.fsync", failing)
    with fs.open_dir(str(tmp_path)) as d, pytest.raises(OSError) as e:  # noqa: PT011 (the errno is checked)
        d.sync()
    assert e.value.errno == errno.EIO


# -- the swap and the mode without it (§6.8) ---------------------------------------------------------------------------


def test_the_runners_disk_offers_the_swap_and_the_exclusive_rename(fs: FileSystem, tmp_path: Path) -> None:
    with fs.open_dir(str(tmp_path)) as d:
        kind = d.mark().fs_type
        caps = d.caps()
    assert kind in SWAP_TYPES, kind
    assert (caps.swap, caps.excl) == (True, True)


def test_a_save_on_a_volume_without_renameat2s_exchange_takes_the_best_effort_path(
    fs: FileSystem, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Acceptance (S0125 brief): a ledger folder whose volume the adapter does not know to offer `RENAME_EXCHANGE`
    (injected: the folder's caps, the app's journal folder keeping its own) is §6.8's case: the save lands by a plain
    rename, with the backup and the read-back, and never calls `renameat2` in that folder."""
    from ledger_engine.fs import linux

    main = tmp_path / "L" / "main.bean"
    main.parent.mkdir()
    main.write_bytes(b"pre\n")
    ledger_folder = str(main.parent)
    real_caps, real_rename2 = linux.LinuxDir.caps, linux._renameat2  # pyright: ignore[reportPrivateUsage]
    calls: list[str] = []

    def caps(self: linux.LinuxDir) -> Caps:
        return Caps(swap=False, excl=False) if self.path() == ledger_folder else real_caps(self)

    def rename2(dfd: int, a: str, b: str, flags: int) -> None:
        calls.append(os.readlink(f"/proc/self/fd/{dfd}"))
        real_rename2(dfd, a, b, flags)

    monkeypatch.setattr(linux.LinuxDir, "caps", caps)
    monkeypatch.setattr(linux, "_renameat2", rename2)
    with fs.open_dir(ledger_folder) as d:
        assert (d.caps().swap, d.caps().excl) == (False, False)
    out = durable_commit(fs, commit(tmp_path, Change(str(main), sha256(b"pre\n"), b"post\n")))
    assert isinstance(out, Landed), out
    assert main.read_bytes() == b"post\n"
    assert ledger_folder not in calls, calls
    backups = [p for p in (tmp_path / "local" / "backups").rglob("*") if p.is_file()]
    assert [p.read_bytes() for p in backups] == [b"pre\n"]


@pytest.mark.parametrize("refusal", [errno.EINVAL, errno.ENOSYS, errno.EOPNOTSUPP])
def test_a_swap_the_volume_refuses_after_all_is_not_saved_and_changes_nothing(
    fs: FileSystem, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, refusal: int
) -> None:
    """A volume of a swap type that still refuses `RENAME_EXCHANGE` (an old kernel, an odd mount): nothing is done by
    the call, so the save rolls back and says "not saved"; never a silent plain rename. Only the exchange is refused
    (verifier F2, round 1: refusing every call failed the journal's own exclusive rename first, and the swap was never
    reached), so the save reaches the swap, the record ends `.resolved` and the ledger is as before."""
    from ledger_engine.fs import linux

    real = linux._renameat2  # pyright: ignore[reportPrivateUsage]
    exchanges: list[str] = []

    def refusing(dfd: int, a: str, b: str, flags: int) -> None:
        if flags == linux.RENAME_EXCHANGE:
            exchanges.append(b)
            raise OSError(refusal, os.strerror(refusal))
        real(dfd, a, b, flags)

    monkeypatch.setattr(linux, "_renameat2", refusing)
    main = tmp_path / "L" / "main.bean"
    main.parent.mkdir()
    main.write_bytes(b"pre\n")
    out = durable_commit(fs, commit(tmp_path, Change(str(main), sha256(b"pre\n"), b"post\n")))
    assert exchanges == ["main.bean"], "the swap was reached"
    assert isinstance(out, NotSaved), out
    assert (out.step, out.reason, out.unchanged) == (Step.REPLACE, Reason.IO_ERROR, True)
    assert main.read_bytes() == b"pre\n"
    assert sorted(p.name for p in main.parent.iterdir()) == ["main.bean"]
    assert sorted(p.name for p in (tmp_path / "local" / "journal").iterdir()) == ["s1-j1.resolved"]


# -- drive identity (BL-0218, Linux) and the folder's mark -------------------------------------------------------------


def test_volume_id_is_the_file_systems_uuid_where_the_system_reports_one(fs: FileSystem, tmp_path: Path) -> None:
    """The runner's disk is a block device's file system with a UUID (`findmnt`'s `UUID`, from `blkid`)."""
    want = _findmnt(tmp_path, "UUID").lower()
    with fs.open_dir(str(tmp_path)) as d:
        got = d.volume_id()
    if not want:
        pytest.skip("this runner's temp folder has no file-system UUID")
    assert got == want
    assert re.fullmatch(UUID_SHAPE, want)


def test_mark_reads_the_file_system_type_and_the_folders_creation_time(fs: FileSystem, tmp_path: Path) -> None:
    (tmp_path / "x").mkdir()
    with fs.open_dir(str(tmp_path / "x")) as d:
        m = d.mark()
    assert m.fs_type == _findmnt(tmp_path, "FSTYPE")
    assert m.born is not None
    out = subprocess.run(  # noqa: S603 (coreutils' stat: the birth time in whole seconds)
        ["stat", "-c", "%W", str(tmp_path / "x")],  # noqa: S607
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert m.born // 1_000_000_000 == int(out)


def test_a_folder_made_again_at_the_same_path_is_another_folder_even_with_the_same_inode_number(
    fs: FileSystem, tmp_path: Path
) -> None:
    """BL-0262: ext4 gives a folder removed and made again at once the freed inode number (the Linux CI run of
    2026-11-13); its creation time tells the two apart once the kernel's clock has moved on (`port.FolderId`'s
    limit; S2508)."""
    seen: set[tuple[int, int | None]] = set()
    for _ in range(5):
        (tmp_path / "x").mkdir()
        with fs.open_dir(str(tmp_path / "x")) as d:
            seen.add((d.identity()[1], d.mark().born))
        (tmp_path / "x").rmdir()
        wait_past_a_tick()
    assert len(seen) == 5


def test_the_app_folders_identity_carries_its_creation_time_and_tells_a_folder_made_again_apart(tmp_path: Path) -> None:
    """BL-0262: `this_os.folder_identity` is `(st_dev, st_ino, birth time)` on Linux, the birth time `mark` reads (and
    coreutils' `stat %W` to the second); a folder removed and made again is another identity even where ext4 gives
    it the same inode number, once the kernel's clock has moved on (`port.FolderId`'s limit; S2508)."""
    from ledger_engine.fs.port import FolderId, same_identity
    from ledger_engine.fs.this_os import folder_identity

    seen: list[FolderId] = []
    for _ in range(3):
        (tmp_path / "app").mkdir()
        fd = os.open(tmp_path / "app", os.O_RDONLY | os.O_DIRECTORY)
        try:
            ident = folder_identity(fd)
        finally:
            os.close(fd)
        st = (tmp_path / "app").stat()
        assert ident[:2] == (st.st_dev, st.st_ino)
        assert len(ident) == 3
        with for_this_os().open_dir(str(tmp_path / "app")) as d:
            assert d.mark().born == ident[2]
        assert not any(same_identity(ident, before) for before in seen)
        seen.append(ident)
        (tmp_path / "app").rmdir()
        wait_past_a_tick()


def test_the_path_guard_compares_bytes_on_linux(fs: FileSystem) -> None:
    """§6.3: Linux gives a path back as stored, so a folder renamed to another spelling of its name (NFC to NFD, or
    case) has moved; macOS compares after NFD (`port.same_path`)."""
    assert fs.same_path("/a/\u00e9", "/a/\u00e9")
    assert not fs.same_path("/a/\u00e9", "/a/e\u0301")
    assert not fs.same_path("/a/Main", "/a/main")


# -- rights (§6.1 step 8 "folder rule"): POSIX modes, and ACLs as the system applies them ------------------------------


def test_a_read_only_folder_denies_changing_and_removing_entries(fs: FileSystem, tmp_path: Path) -> None:
    if os.geteuid() == 0:
        pytest.skip("root passes every mode check")
    folder = tmp_path / "L"
    folder.mkdir()
    (folder / "f").write_bytes(b"")
    (folder / "f").chmod(0o000)
    folder.chmod(0o555)
    try:
        with fs.open_dir(str(folder)) as d:
            assert d.allowed(".", Right.SEARCH)
            assert not d.allowed(".", Right.CHANGE_ENTRIES)
            assert not d.allowed(".", Right.REMOVE_ENTRIES)
            assert not d.allowed("f", Right.DELETE)
            assert not d.allowed("f", Right.READ_XATTRS)
            assert d.acl() == ()
    finally:
        folder.chmod(0o755)
    with fs.open_dir(str(folder)) as d:
        assert d.allowed(".", Right.CHANGE_ENTRIES)
        assert d.allowed(".", Right.REMOVE_ENTRIES)
        assert d.allowed("f", Right.DELETE)
        assert not d.allowed("f", Right.READ_XATTRS)


def _sudo() -> bool:
    if shutil.which("sudo") is None or shutil.which("chattr") is None:
        return False
    return subprocess.run(["sudo", "-n", "true"], capture_output=True, check=False).returncode == 0  # noqa: S607


@contextlib.contextmanager
def _chattr(path: Path, flag: str) -> Generator[None]:
    subprocess.run(["sudo", "-n", "chattr", f"+{flag}", str(path)], check=True)  # noqa: S603, S607
    try:
        yield
    finally:
        subprocess.run(["sudo", "-n", "chattr", f"-{flag}", str(path)], check=True)  # noqa: S603, S607


@pytest.mark.skipif(not _sudo(), reason="needs sudo and chattr (the CI runner has both)")
def test_an_immutable_or_append_only_file_is_locked_and_refuses_the_save_before_anything_is_written(
    fs: FileSystem, tmp_path: Path
) -> None:
    main = tmp_path / "L" / "main.bean"
    main.parent.mkdir()
    main.write_bytes(b"pre\n")
    for flag in ("i", "a"):
        with _chattr(main, flag):
            with fs.open_dir(str(main.parent)) as d:
                st = d.stat("main.bean")
                assert st is not None
                assert st.locked
                assert not d.allowed("main.bean", Right.DELETE)
            out = durable_commit(fs, commit(tmp_path, Change(str(main), sha256(b"pre\n"), b"post\n")))
            assert isinstance(out, NotSaved), out
            assert out.unchanged is True
        assert main.read_bytes() == b"pre\n"
        assert sorted(p.name for p in main.parent.iterdir()) == ["main.bean"]


@pytest.mark.skipif(not _sudo(), reason="needs sudo and chattr (the CI runner has both)")
def test_an_append_only_folder_denies_removing_entries(fs: FileSystem, tmp_path: Path) -> None:
    folder = tmp_path / "L"
    folder.mkdir()
    (folder / "f").write_bytes(b"")
    with _chattr(folder, "a"), fs.open_dir(str(folder)) as d:
        assert d.allowed(".", Right.SEARCH)
        assert not d.allowed(".", Right.REMOVE_ENTRIES)
        assert not d.allowed("f", Right.DELETE)


def test_a_replaced_file_keeps_its_user_extended_attributes_and_mode(fs: FileSystem, tmp_path: Path) -> None:
    main = tmp_path / "L" / "main.bean"
    main.parent.mkdir()
    main.write_bytes(b"pre\n")
    main.chmod(0o640)
    try:
        os.setxattr(main, "user.ft-test", b"tag")
    except OSError as e:
        if e.errno == errno.EOPNOTSUPP:
            pytest.skip("this folder's file system keeps no user extended attributes")
        raise
    out = durable_commit(fs, commit(tmp_path, Change(str(main), sha256(b"pre\n"), b"post\n")))
    assert isinstance(out, Landed), out
    assert main.read_bytes() == b"post\n"
    assert os.getxattr(main, "user.ft-test") == b"tag"
    assert stat.S_IMODE(main.stat().st_mode) == 0o640


# -- the legacy app's lock (INV-26): `flock`, as portalocker takes it on Linux -----------------------------------------


def test_the_legacy_lock_is_flock_and_sees_a_holder(tmp_path: Path) -> None:
    import fcntl

    from ledger_engine.fs.port import LegacyAbsent, LegacyHeld

    locks = legacy_locks_for_this_os()
    lock = tmp_path / ".write.lock"
    assert isinstance(locks.try_lock(str(lock)), LegacyAbsent)
    assert not lock.exists(), "never created"
    lock.write_bytes(b"")
    fd = os.open(lock, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert isinstance(locks.try_lock(str(lock)), LegacyHeld)
    finally:
        os.close(fd)
    held = locks.try_lock(str(lock))
    assert not isinstance(held, LegacyAbsent | LegacyHeld)
    held.release()


# -- real scratch volumes (opt-in: `FT_TEST_VOLUMES`, made by the manual CI run) ---------------------------------------


def _volumes() -> list[str]:
    return [v for v in os.environ.get("FT_TEST_VOLUMES", "").split(":") if v]


SERIAL_NAMESPACE = uuid.UUID("3b1c6a52-8f0e-5d6a-9b1e-6c4f0f25a125")  # `linux.SERIAL_NAMESPACE`, fixed for good
EXPECTED_SWAP = {"btrfs": True, "xfs": True, "ext4": True, "ext2": False, "vfat": False, "exfat": False}


@pytest.mark.skipif(not _volumes(), reason="no scratch volumes given (FT_TEST_VOLUMES)")
@pytest.mark.parametrize("volume", _volumes() or ["-"])
def test_a_save_its_crash_and_its_recovery_on_a_real_scratch_volume(
    fs: FileSystem, tmp_path: Path, volume: str
) -> None:
    """Each volume kind takes the mode its type states (§6.8): btrfs, xfs and ext4 the swap; ext2 (no journal), vfat
    and exFAT the best-effort mode, which is then run in full (the macOS disk-image run's checks, `real_volume.py`).
    Each reports a drive identity, or the save refuses `no_drive_id` (recorded in the journal per kind)."""
    with fs.open_dir(volume) as v:
        kind = v.mark().fs_type
        caps = v.caps()
        drive = v.volume_id()
    assert kind in EXPECTED_SWAP, kind
    assert caps.swap is EXPECTED_SWAP[kind], (kind, caps)
    blkid = _findmnt(Path(volume), "UUID")  # udev's and blkid's name for the drive
    if kind in ("vfat", "exfat"):  # a format serial, as a name-based UUID (`linux.uuid_of_name`)
        assert drive == str(uuid.uuid5(SERIAL_NAMESPACE, blkid.upper())), (kind, blkid, drive)
    else:
        assert drive == blkid.lower(), (kind, blkid, drive)
    ledger = Path(volume) / f"ft-{uuid.uuid4().hex}"
    ledger.mkdir()
    try:
        settled_mkdir(ledger / "inc")
        if caps.swap:
            _swap_volume_run(fs, tmp_path, ledger)
        else:
            real_volume_run(fs, tmp_path, ledger)
    finally:
        shutil.rmtree(ledger, ignore_errors=True)


BIRTH_MOVED_BY_A_RENAME: Final = frozenset({"exfat"})
"""Linux file systems whose folder creation time a rename inside the folder sets to now (S0265, BL-0303): the
kernel's `exfat_rename` writes `EXFAT_I(new_dir)->i_crtime = current_time(new_dir)` (fs/exfat/namei.c, every
release from 5.7, where exFAT was merged, to 7.0), and the inode is then written back with it."""


@pytest.mark.skipif(not _volumes(), reason="no scratch volumes given (FT_TEST_VOLUMES)")
def test_a_rename_in_a_folder_moves_its_creation_time_only_on_linux_exfat(fs: FileSystem, tmp_path: Path) -> None:
    """@characterization (S0265, BL-0303: the kernel's behaviour, held on the base): on each scratch volume, a folder's
    creation time (`DirHandle.born`, `statx`'s birth time) is read; then, once the kernel's clock is in a later second
    (waited for on a file's modification time, no sleep), a file in the folder is renamed and the time read again. On
    exFAT it is now a later second; on the other kinds it is unchanged. Recovery's folder check
    (`handles.folder_verdict`) compares exFAT's to the second, so a save's own rename made in a later second than the
    time it recorded reads `wrong_drive` on the same folder."""
    made: list[Path] = []
    born: dict[str, tuple[Path, int | None]] = {}
    try:
        for v in _volumes():
            folder = Path(v) / f"ft-birth-{uuid.uuid4().hex}"
            folder.mkdir()
            made.append(folder)
            (folder / "a.tmp").write_bytes(b"x\n")
            with fs.open_dir(str(folder)) as d:
                born[d.mark().fs_type] = (folder, d.born())
        _wait_for_the_kernels_clock_past(max((b or 0) for _, b in born.values()) // SECOND_NS, tmp_path / "clock")
        for folder, _ in born.values():
            (folder / "a.tmp").rename(folder / "a.bean")
        moved: dict[str, tuple[int | None, int | None]] = {}
        for kind, (folder, before) in born.items():
            with fs.open_dir(str(folder)) as d:
                after = d.born()
            if after != before:
                moved[kind] = (before, after)
        assert set(moved) == set(born) & BIRTH_MOVED_BY_A_RENAME, moved
        for before, after in moved.values():
            assert before is not None, moved
            assert after is not None, moved
            assert after // SECOND_NS > before // SECOND_NS, (before, after)
    finally:
        for folder in made:
            shutil.rmtree(folder, ignore_errors=True)


SECOND_NS: Final = 1_000_000_000


def _volumes_of(fs: FileSystem, kind: str) -> list[str]:
    out: list[str] = []
    for v in _volumes():
        with fs.open_dir(v) as d:
            if d.mark().fs_type == kind:
                out.append(v)
    if not out:
        pytest.skip(f"no {kind} scratch volume given (FT_TEST_VOLUMES)")
    return out


def _rename_then_wait_past_the_folders_time(fs: FileSystem, folder: Path, clock: Path) -> None:
    """A rename in `folder` (an earlier save there), then a wait until the kernel's clock is in a later second than
    the folder's creation time: the next rename there (the save's own) falls in a later second than the time a save
    started now records, which recovery compared to the second on exFAT before S0265."""
    (folder / "x.ft-test").write_bytes(b"x\n")
    (folder / "x.ft-test").rename(folder / "x.bean")
    with fs.open_dir(str(folder)) as d:
        born = d.born()
    _wait_for_the_kernels_clock_past((born or 0) // SECOND_NS, clock)


@pytest.mark.skipif(not _volumes(), reason="no scratch volumes given (FT_TEST_VOLUMES)")
@pytest.mark.parametrize("volume", _volumes() or ["-"])
def test_S0265_a_save_cut_after_its_rename_in_a_later_second_recovers_on_the_right_drive(
    fs: FileSystem, tmp_path: Path, volume: str
) -> None:
    """BL-0303 (S0265), forced: the save records its folder's creation time, then renames its file into the folder in
    a later second, and dies before its close. On exFAT that rename moved the folder's time (the kernel's
    `exfat_rename`), and recovery answered `wrong_drive` on the right drive, for good. Now every kind recovers: the
    file back at its pre bytes, the journal resolved (owner, 2026-12-08: "Identify without the time there
    (Recommended)")."""
    from ledger_engine.ledger.restore import Resolved, recover_journal

    with fs.open_dir(volume) as v:
        kind = v.mark().fs_type
    ledger = Path(volume) / f"ft-{uuid.uuid4().hex}"
    ledger.mkdir()
    try:
        main = ledger / "main.bean"
        main.write_bytes(b"pre\n")
        _rename_then_wait_past_the_folders_time(fs, ledger, tmp_path / "clock")
        c = commit(tmp_path, Change(str(main), sha256(b"pre\n"), b"post\n"))
        with pytest.raises(Died):
            durable_commit(DyingFS(fs, ".closed"), c)  # type: ignore[arg-type]
        assert main.read_bytes() == b"post\n"
        out = recover_journal(fs, c.journal_dir, "s1-j1")
        assert out == Resolved("s1-j1"), (kind, out)
        assert main.read_bytes() == b"pre\n"
    finally:
        shutil.rmtree(ledger, ignore_errors=True)


@pytest.mark.skipif(not _volumes(), reason="no scratch volumes given (FT_TEST_VOLUMES)")
def test_S0265_a_test_copy_on_exfat_saves_again_after_a_rename_in_a_later_second(
    fs: FileSystem, tmp_path: Path
) -> None:
    """The copy's folder is recorded when the copy is made; a rename in it in a later second (its first save) moved
    its time on exFAT, and every later save there refused `copy_folder_moved`. Now it lands."""
    from ledger_engine.ledger.core.journal import FolderEntry

    for volume in _volumes_of(fs, "exfat"):
        copy = Path(volume) / f"ft-copy-{uuid.uuid4().hex}"
        copy.mkdir()
        try:
            main = copy / "main.bean"
            main.write_bytes(b"pre\n")
            with fs.open_dir(str(copy)) as d:
                m = d.mark()
            assert m.volume is not None
            assert m.born is not None
            rec = FolderEntry(str(copy), m.volume, m.fs_type, m.born)
            _rename_then_wait_past_the_folders_time(fs, copy, tmp_path / "clock")
            c = commit(tmp_path, Change(str(main), sha256(b"pre\n"), b"post\n"))
            out = durable_commit(fs, dataclasses.replace(c, confine=rec))
            assert isinstance(out, Landed), out
            assert main.read_bytes() == b"post\n"
        finally:
            shutil.rmtree(copy, ignore_errors=True)


@pytest.mark.skipif(not _volumes(), reason="no scratch volumes given (FT_TEST_VOLUMES)")
def test_S0265_only_exfat_folders_say_a_rename_moves_their_time_and_its_top_level_reads_none(
    fs: FileSystem, tmp_path: Path
) -> None:
    """The adapter's side of the rule: `born_moves` exactly on exFAT (`port.birth_moved_by_a_rename`), never on the
    runner's own disk; an exFAT drive's top level reads 0 (Linux answers the mount's time there: `exfat_read_root`),
    as vfat's does, and a folder in it a real time."""
    with fs.open_dir(str(tmp_path)) as d:
        assert d.mark().born_moves is False
    for volume in _volumes():
        with fs.open_dir(volume) as v:
            top = v.mark()
        folder = Path(volume) / f"ft-mark-{uuid.uuid4().hex}"
        folder.mkdir()
        try:
            with fs.open_dir(str(folder)) as d:
                inner = d.mark()
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        assert top.born_moves is inner.born_moves is (top.fs_type == "exfat"), (top, inner)
        if top.fs_type in ("exfat", "vfat"):
            assert top.born == 0, top
        assert inner.born, inner


@pytest.mark.skipif(not _volumes(), reason="no scratch volumes given (FT_TEST_VOLUMES)")
def test_S0265_a_ledger_at_the_top_level_of_an_exfat_drive_is_not_saved(fs: FileSystem, tmp_path: Path) -> None:
    """Must not pass: the owner's refusal of 2026-11-09 (a FAT or exFAT drive's top level keeps no creation time, so
    twin sticks could not be told apart) holds on Linux, where the time is no longer compared below it."""
    for volume in _volumes_of(fs, "exfat"):
        main = Path(volume) / f"ft-{uuid.uuid4().hex}.bean"
        main.write_bytes(b"pre\n")
        try:
            out = durable_commit(fs, commit(tmp_path, Change(str(main), sha256(b"pre\n"), b"post\n")))
            assert isinstance(out, NotSaved), out
            assert (out.reason, out.unchanged) == (Reason.NO_FOLDER_ID, True)
            assert main.read_bytes() == b"pre\n"
        finally:
            main.unlink()


@pytest.mark.skipif(not _volumes(), reason="no scratch volumes given (FT_TEST_VOLUMES)")
def test_S0265_an_app_folder_on_exfat_refuses_the_save_before_anything_is_written(
    fs: FileSystem, tmp_path: Path
) -> None:
    """The app folder on Linux's exFAT (only with the developer's `--app-local-data`) is refused outright (owner,
    2026-12-08): `unsafe_app_folder`, naming the journal folder, nothing written."""
    ledger = tmp_path / "L"
    ledger.mkdir()
    main = ledger / "main.bean"
    main.write_bytes(b"pre\n")
    for volume in _volumes_of(fs, "exfat"):
        app = Path(volume) / f"ft-app-{uuid.uuid4().hex}"
        app.mkdir()
        try:
            c = commit(app, Change(str(main), sha256(b"pre\n"), b"post\n"))
            out = durable_commit(fs, c)
            assert isinstance(out, NotSaved), out
            assert (out.reason, out.step, out.open_journal) == (Reason.UNSAFE_APP_FOLDER, Step.BACKUP, False)
            assert main.read_bytes() == b"pre\n"
            assert os.listdir(c.journal_dir) == []
            assert os.listdir(c.backups_dir) == []
        finally:
            shutil.rmtree(app, ignore_errors=True)


def _wait_for_the_kernels_clock_past(second: int, probe: Path) -> None:
    """Touch `probe` (a file on the runner's own disk, nanosecond times) until the kernel stamps it in a second after
    `second`: a wait on a condition the kernel reports, not a sleep (EP-28); bounded, it fails if the clock never
    gets there."""
    probe.write_bytes(b"")
    for _ in range(20_000_000):
        os.utime(probe)
        if os.stat(probe).st_mtime_ns // SECOND_NS > second:
            return
    pytest.fail(f"the kernel's clock never passed the second {second}")


def _swap_volume_run(fs: FileSystem, tmp_path: Path, ledger: Path) -> None:
    """On a swap volume (verifier F5, round 1): a landed save; then a save that dies after its swap, before its close,
    undone by recovery from the backups; then the crash of a save that creates a file, whose created file recovery
    never removes (owner, 2026-10-30) until the user does."""
    from ledger_engine.ledger.core.recovery import Cause
    from ledger_engine.ledger.restore import Resolved, Stopped, recover_journal

    main = ledger / "main.bean"
    main.write_bytes(b"pre\n")
    out = durable_commit(fs, commit(tmp_path, Change(str(main), sha256(b"pre\n"), b"post\n")))
    assert isinstance(out, Landed), out
    assert main.read_bytes() == b"post\n"
    root2 = tmp_path / "second"
    root2.mkdir()
    created = ledger / "inc" / "new.bean"
    c2 = commit(root2, Change(str(created), None, b"new\n"), Change(str(main), sha256(b"post\n"), b"post2\n"))
    with pytest.raises(Died):
        durable_commit(DyingFS(fs, ".closed"), c2)  # type: ignore[arg-type]
    assert (main.read_bytes(), created.read_bytes()) == (b"post2\n", b"new\n")
    out2 = recover_journal(fs, c2.journal_dir, "s1-j1")
    assert out2 == Stopped(Cause.CREATED_PATH_TAKEN, str(created)), out2
    created.unlink()  # the user removes it, then Retry
    assert recover_journal(fs, c2.journal_dir, "s1-j1") == Resolved("s1-j1")
    assert main.read_bytes() == b"post\n", "put back from the backup"
    assert not created.exists()
    assert not [n for n in os.listdir(ledger) + os.listdir(ledger / "inc") if ".ft-" in n], "a name of ours left"


BEST_EFFORT_KINDS = frozenset({"vfat", "exfat", "ext2"})


def _best_effort_volumes(fs: FileSystem) -> list[str]:
    out: list[str] = []
    for v in _volumes():
        with fs.open_dir(v) as d:
            if d.mark().fs_type in BEST_EFFORT_KINDS:
                out.append(v)
    return out


def _put_at_the_name_after_its_staging(monkeypatch: pytest.MonkeyPatch, target: Path, data: bytes) -> None:
    """Another program makes `target` right after the save wrote its new bytes at their staging name (between the
    gate and the rename that puts them at the name)."""
    from ledger_engine.fs import linux

    real = linux.LinuxDir.create
    done: list[bool] = []

    def create(self: linux.LinuxDir, name: str, data_: object, mode: int, like: str | None = None) -> tuple[int, int]:
        made = real(self, name, data_, mode, like)  # type: ignore[arg-type]
        if not done and name.startswith(f".{target.name}.ft-") and name.endswith(".new"):
            done.append(True)
            target.write_bytes(data)
        return made

    monkeypatch.setattr(linux.LinuxDir, "create", create)


@pytest.mark.skipif(not _volumes(), reason="no scratch volumes given (FT_TEST_VOLUMES)")
def test_A2_a_file_another_program_makes_at_a_created_path_on_a_best_effort_volume_is_kept(
    fs: FileSystem, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Must not pass (red team F1, class (a); owner, 2026-11-17: "A2"): on vfat, exFAT and ext2 the created file was
    put at its name by a plain rename, which replaced a file another program had made there after the gate. Now the
    exclusive rename (`RENAME_NOREPLACE`) is tried on every volume: `changed`, the other program's file kept."""
    volumes = _best_effort_volumes(fs)
    assert volumes, "no best-effort scratch volume"
    for i, volume in enumerate(volumes):
        ledger = Path(volume) / f"ft-{uuid.uuid4().hex}"
        ledger.mkdir()
        try:
            created = ledger / "new.bean"
            _put_at_the_name_after_its_staging(monkeypatch, created, FOREIGN)
            root = tmp_path / str(i)
            root.mkdir()
            out = durable_commit(fs, commit(root, Change(str(created), None, b"ours\n")))
            assert isinstance(out, NotSaved), (volume, out)
            assert out.reason is Reason.CHANGED, (volume, out)
            assert created.read_bytes() == FOREIGN, volume
        finally:
            shutil.rmtree(ledger, ignore_errors=True)


def _refuse_noreplace_on(monkeypatch: pytest.MonkeyPatch, device: int) -> list[str]:
    """`renameat2(RENAME_NOREPLACE)` refused (`EINVAL`, as a file system without the flag answers) in every folder of
    the volume `device`; the names it was asked for are listed."""
    from ledger_engine.fs import linux

    real = linux._renameat2  # pyright: ignore[reportPrivateUsage]
    asked: list[str] = []

    def rename2(dfd: int, a: str, b: str, flags: int) -> None:
        if flags == linux.RENAME_NOREPLACE and os.fstat(dfd).st_dev == device:
            asked.append(b)
            raise OSError(errno.EINVAL, os.strerror(errno.EINVAL))
        real(dfd, a, b, flags)

    monkeypatch.setattr(linux, "_renameat2", rename2)
    return asked


@pytest.mark.skipif(not _volumes(), reason="no scratch volumes given (FT_TEST_VOLUMES)")
def test_A2_a_volume_that_refuses_the_exclusive_rename_at_first_use_saves_by_check_then_rename(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first `RENAME_NOREPLACE` is the probe (owner: "A2"): refused, nothing done, the volume's `caps` says so for
    the rest of the job, and a created file is put by §6.8's check, then a plain rename; a file another program made
    at the name before the check is kept (`changed`)."""
    volume = _best_effort_volumes(for_this_os())[0]
    asked = _refuse_noreplace_on(monkeypatch, os.stat(volume).st_dev)
    for i, outside in enumerate((None, FOREIGN)):
        fs = for_this_os()  # one job: one adapter
        ledger = Path(volume) / f"ft-{uuid.uuid4().hex}"
        ledger.mkdir()
        try:
            created = ledger / "new.bean"
            if outside is not None:
                _put_at_the_name_after_its_staging(monkeypatch, created, outside)
            with fs.open_dir(str(ledger)) as d:
                assert d.caps().excl, "not known before its first use"
            root = tmp_path / str(i)
            root.mkdir()
            out = durable_commit(fs, commit(root, Change(str(created), None, b"ours\n")))
            if outside is None:
                assert isinstance(out, Landed), out
                assert created.read_bytes() == b"ours\n"
            else:
                assert isinstance(out, NotSaved), out
                assert out.reason is Reason.CHANGED
                assert created.read_bytes() == outside
            assert asked, "the exclusive rename was tried first"
            with fs.open_dir(str(ledger)) as d:
                assert not d.caps().excl, "known after its first use, for the rest of the job"
            with for_this_os().open_dir(str(ledger)) as d:
                assert d.caps().excl, "never carried into another job"
        finally:
            shutil.rmtree(ledger, ignore_errors=True)


def test_C1_an_app_data_folder_whose_volume_refuses_the_exclusive_rename_is_a_named_refusal(
    fs: FileSystem, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Must not pass (verifier F3; owner: "C1"): the journal's `.part` to `.open` is the first exclusive rename in the
    app's data folder; refused there, the save is `unsafe_app_folder`, naming the folder, with the ledger unchanged."""
    _refuse_noreplace_on(monkeypatch, os.stat(tmp_path).st_dev)
    main = tmp_path / "L" / "main.bean"
    main.parent.mkdir()
    main.write_bytes(b"pre\n")
    out = durable_commit(fs, commit(tmp_path, Change(str(main), sha256(b"pre\n"), b"post\n")))
    assert isinstance(out, NotSaved), out
    assert (out.reason, out.unchanged, out.entry) == (
        Reason.UNSAFE_APP_FOLDER,
        True,
        str(tmp_path / "local" / "journal"),
    )
    assert main.read_bytes() == b"pre\n"


@pytest.mark.skipif(not os.environ.get("FT_TEST_CASEFOLD_DIR"), reason="no case-folding folder given")
def test_a_case_folding_ext4_folder_is_probed_not_assumed(fs: FileSystem) -> None:
    folder = os.environ["FT_TEST_CASEFOLD_DIR"]
    with fs.open_dir(folder) as d:
        assert d.rule().casefold
    r = fs.resolve(folder + "/Main.bean")
    assert r.rules[-1].casefold


def test_S0134_remote_is_not_answered_on_linux(fs: FileSystem, tmp_path: Path) -> None:
    """`DirHandle.remote()` answers None on Linux, never False for "local" (owner, 2026-11-19: "Windows only
    (Recommended)"; publish.md §11)."""
    with fs.open_dir(str(tmp_path)) as d:
        assert d.remote() is None
