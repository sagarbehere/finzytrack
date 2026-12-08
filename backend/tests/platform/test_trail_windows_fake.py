"""The activity trail's Windows form over a model of its Windows calls, on macOS and Linux (S0246, BL-0407;
`app.platform.adapters.trail_files`, "On Windows"; shared-layer §3.2; INV-13, INV-22).

`FakeWin` stands in for `windows_files`' handle-relative calls (`WinCalls`) over the test's own folder: a handle is a
descriptor, a symbolic link stands for a junction or any reparse point (opened as itself, `FILE_OPEN_REPARSE_POINT`),
a create or an exclusive rename meets any entry with `FileExistsError`, a file made by `create_new` cannot be removed
while its handle is open (it shares no deletion), and a remove of a folder refuses (`FILE_NON_DIRECTORY_FILE`). It
checks this module's use of the calls as we read Windows; the calls themselves run on the Windows runner
(`test_trail_windows.py`, the manual CI run's `backend-windows` job, ADR-0060). Every folder is the test's own (INV-24).
"""

from __future__ import annotations

import dataclasses
import errno
import os
import stat
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.windows_pending import TRAIL_WINDOWS_MODEL

if sys.platform == "win32":
    raise pytest.skip.Exception(TRAIL_WINDOWS_MODEL, allow_module_level=True)

from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.trail_files import (
    FILE_ATTRIBUTE_DIRECTORY,
    FILE_ATTRIBUTE_REPARSE_POINT,
    TrailFiles,
    WinCalls,
    marker_name,
    outcome_name,
    pending_name,
)
from app.platform.engine import AppFolderChangedError
from app.platform.trail import (
    MAX_RECORD_BYTES,
    OutcomeRecord,
    ReviewMarks,
    ScannedChange,
    TrailRead,
    TrailUnavailableError,
    Unreadable,
    encode_outcome,
    encode_pending,
)
from tests.platform.test_trail import AT, CID, pending

pytestmark = pytest.mark.inv("INV-13")

KEY = "0123456789abcdef"
FILE_ATTRIBUTE_NORMAL = 0x80


def cid(n: int) -> str:
    return f"0193a8f0-0000-7abc-8def-{n:012d}"


class FakeWin:
    """A model of `WinCalls` over POSIX calls (the module's docstring). `log` records each call with its name;
    `faults` raises the given error at the next call of that kind (and name, when one is given), once."""

    def __init__(self, *, share: bool = False) -> None:
        self.share = share
        self.log: list[str] = []
        self.faults: list[tuple[str, str | None, OSError]] = []
        self.handles: set[int] = set()
        self.made: dict[int, tuple[int, str]] = {}  # a `create_new` handle: its folder handle and name
        self.where: dict[int, tuple[int, str]] = {}  # an entry's handle: its folder handle and name

    def fail(self, call: str, err: OSError, name: str | None = None) -> None:
        self.faults.append((call, name, err))

    def _step(self, call: str, name: str = "") -> None:
        self.log.append(f"{call} {name}".rstrip())
        for i, (c, n, err) in enumerate(self.faults):
            if c == call and (n is None or n == name):
                del self.faults[i]
                raise err

    def keep(self, fd: int) -> int:
        self.handles.add(fd)
        return fd

    def _itself(self, root: int, name: str, flags: int) -> int:
        st = os.stat(name, dir_fd=root, follow_symlinks=False)
        if stat.S_ISLNK(st.st_mode):  # a reparse point is opened as itself, never followed
            itself = getattr(os, "O_SYMLINK", 0) or (getattr(os, "O_PATH", 0) | os.O_NOFOLLOW)
            return self.keep(os.open(name, itself, dir_fd=root))
        return self.keep(os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=root))

    # -- the calls ------------------------------------------------------------------------------------------------

    def hold_app(self, app: AppFolder) -> int:
        self._step("hold_app")
        return self.keep(app.open())

    def remote(self, h: int) -> bool:
        self._step("remote")
        return self.share

    def make_dir(self, root: int, name: str) -> None:
        self._step("make_dir", name)
        os.mkdir(name, 0o700, dir_fd=root)

    def open_dir(self, root: int, name: str) -> int:
        self._step("open_dir", name)
        st = os.stat(name, dir_fd=root, follow_symlinks=False)
        if stat.S_ISLNK(st.st_mode):
            return self._itself(root, name, os.O_RDONLY)
        if not stat.S_ISDIR(st.st_mode):
            raise NotADirectoryError(errno.ENOTDIR, "not a folder", name)
        return self.keep(os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=root))

    def list_names(self, h: int) -> list[str]:
        self._step("list_names")
        return os.listdir(h)

    def _open_entry(self, call: str, root: int, name: str) -> int:
        self._step(call, name)
        h = self._itself(root, name, os.O_RDONLY)
        self.where[h] = (root, name)
        return h

    def open_read(self, root: int, name: str) -> int:
        return self._open_entry("open_read", root, name)

    def open_attributes(self, root: int, name: str) -> int:
        return self._open_entry("open_attributes", root, name)

    def open_delete(self, root: int, name: str) -> int:
        return self._open_entry("open_delete", root, name)

    def attributes(self, h: int) -> int:
        self._step("attributes", self.where.get(h, (0, ""))[1])
        mode = os.fstat(h).st_mode
        if stat.S_ISLNK(mode):
            return FILE_ATTRIBUTE_REPARSE_POINT
        return FILE_ATTRIBUTE_DIRECTORY if stat.S_ISDIR(mode) else FILE_ATTRIBUTE_NORMAL

    def read(self, h: int, most: int) -> bytes:
        self._step("read")
        out = b""
        while len(out) < most:
            chunk = os.read(h, most - len(out))
            if not chunk:
                break
            out += chunk
        return out

    def create_new(self, root: int, name: str) -> int:
        self._step("create_new", name)
        h = self.keep(os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=root))
        self.made[h] = (root, name)
        return h

    def write(self, h: int, data: bytes) -> int:
        self._step("write")
        return os.write(h, data[:7])  # a short write each time: the writer must loop

    def flush(self, h: int) -> None:
        self._step("flush")
        os.fsync(h)

    def rename(self, h: int, name: str, folder: int) -> None:
        source = self.made.get(h) or self.where[h]
        self._step("rename", f"{source[1]} -> {name}")
        try:
            os.stat(name, dir_fd=folder, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise FileExistsError(errno.EEXIST, "an entry is at the name", name)
        os.rename(source[1], name, src_dir_fd=source[0], dst_dir_fd=folder)
        if h in self.made:
            self.made[h] = (folder, name)
        else:
            self.where[h] = (folder, name)

    def remove(self, root: int, name: str) -> None:
        self._step("remove", name)
        if any(made == (root, name) for made in self.made.values()):  # STATUS_SHARING_VIOLATION, as the binding
            raise OSError(errno.EBUSY, "the file is open without delete sharing", name)
        st = os.stat(name, dir_fd=root, follow_symlinks=False)
        if stat.S_ISLNK(st.st_mode):  # a junction or a folder link is a folder entry: `FILE_NON_DIRECTORY_FILE` refuses
            try:
                to_folder = stat.S_ISDIR(os.stat(name, dir_fd=root).st_mode)
            except OSError:
                to_folder = False
            if to_folder:
                raise IsADirectoryError(errno.EISDIR, "a link to a folder", name)
        elif stat.S_ISDIR(st.st_mode):
            raise IsADirectoryError(errno.EISDIR, "a folder", name)
        os.unlink(name, dir_fd=root)

    def reopen_for_flush(self, h: int) -> int:
        self._step("reopen_for_flush")
        return self.keep(os.open(".", os.O_RDONLY | os.O_DIRECTORY, dir_fd=h))

    def close(self, h: int) -> None:
        """As `CloseHandle`: the handle is gone even when the call then reports a failure."""
        name = (self.made.get(h) or self.where.get(h) or (0, ""))[1]
        self.handles.discard(h)
        self.made.pop(h, None)
        self.where.pop(h, None)
        os.close(h)
        self._step("close", name)

    def calls(self) -> WinCalls:
        return WinCalls(
            hold_app=self.hold_app,
            remote=self.remote,
            make_dir=self.make_dir,
            open_dir=self.open_dir,
            list_names=self.list_names,
            open_read=self.open_read,
            open_attributes=self.open_attributes,
            open_delete=self.open_delete,
            attributes=self.attributes,
            read=self.read,
            create_new=self.create_new,
            write=self.write,
            flush=self.flush,
            rename=self.rename,
            remove=self.remove,
            reopen_for_flush=self.reopen_for_flush,
            close=self.close,
        )


@pytest.fixture
def app(tmp_path: Path) -> AppFolder:
    folder = tmp_path / "app-local-data"
    folder.mkdir(mode=0o700)
    return AppFolder.of(folder)


@pytest.fixture
def win() -> Iterator[FakeWin]:
    fake = FakeWin()
    yield fake
    assert fake.handles == set(), "every handle is closed after each call"


def trail(app: AppFolder, win: FakeWin) -> TrailFiles:
    return TrailFiles(app, windows=win.calls())


def activity(app: AppFolder) -> Path:
    return app.path / "local" / KEY / "activity"


def snapshot(folder: Path) -> dict[str, bytes | str]:
    out: dict[str, bytes | str] = {}
    for p in sorted(folder.rglob("*")):
        rel = str(p.relative_to(folder))
        out[rel] = "link:" + os.readlink(p) if p.is_symlink() else p.read_bytes() if p.is_file() else "dir"
    return out


def scanned(t: TrailFiles) -> dict[str, ScannedChange]:
    got = t.scan(KEY, lambda c: c)
    assert not isinstance(got, Unreadable)
    return {c.change_id: c for c in got}


# -- the writer -----------------------------------------------------------------------------------------------------


def test_a_record_is_made_at_a_temporary_name_flushed_and_renamed_exclusively_through_its_own_handle(
    app: AppFolder, win: FakeWin
) -> None:
    t = trail(app, win)
    t.write_pending(KEY, pending())
    t.write_outcome(KEY, OutcomeRecord(CID, AT, "applied", None))
    assert sorted(os.listdir(activity(app))) == [outcome_name(CID), pending_name(CID)]  # no `.part` left
    assert (activity(app) / pending_name(CID)).read_bytes() == encode_pending(pending())
    assert t.read(KEY, CID) == TrailRead(pending(), OutcomeRecord(CID, AT, "applied", None), False)
    log = win.log
    start = log.index(f"create_new {pending_name(CID)}.part")
    steps = log[start : log.index("reopen_for_flush", start) + 3]
    # written whole (in short writes), flushed, renamed through the same handle (no open by name in between), the
    # handle closed, then the folder flushed through a handle opened again for it
    assert steps[-6:] == [
        "flush",
        f"rename {pending_name(CID)}.part -> {pending_name(CID)}",
        f"close {pending_name(CID)}",
        "reopen_for_flush",
        "flush",
        "close",
    ]
    assert set(steps[1:-6]) == {"write"}
    assert len(steps[1:-6]) > 1


def test_each_folder_made_is_flushed_in_its_parent_and_the_share_is_asked_first(app: AppFolder, win: FakeWin) -> None:
    trail(app, win).write_pending(KEY, pending())
    log = win.log
    assert log[:2] == ["hold_app", "remote"]
    for name in ("local", KEY, "activity"):
        at = log.index(f"make_dir {name}")
        assert log[at + 1 : at + 4] == [f"open_dir {name}", "attributes", "reopen_for_flush"]


def test_a_record_is_written_once_and_an_existing_name_is_left_untouched(app: AppFolder, win: FakeWin) -> None:
    t = trail(app, win)
    t.write_pending(KEY, pending())
    before = snapshot(app.path)
    with pytest.raises(TrailUnavailableError) as raised:
        t.write_pending(KEY, pending(reason="another"))
    assert raised.value.errno_name == "EEXIST"
    assert snapshot(app.path) == before  # the temporary removed, the record as it was


@pytest.mark.parametrize("kind", ["folder", "link", "file"])
def test_any_entry_at_the_records_name_refuses_the_rename_and_stays(
    app: AppFolder, win: FakeWin, tmp_path: Path, kind: str
) -> None:
    activity(app).mkdir(parents=True)
    at = activity(app) / pending_name(CID)
    target = tmp_path / "target.json"
    target.write_bytes(b"outside")
    if kind == "folder":
        at.mkdir()
    elif kind == "link":
        at.symlink_to(target)
    else:
        at.write_bytes(b"theirs")
    before = snapshot(app.path)
    with pytest.raises(TrailUnavailableError) as raised:
        trail(app, win).write_pending(KEY, pending())
    assert raised.value.errno_name == "EEXIST"
    assert snapshot(app.path) == before
    assert target.read_bytes() == b"outside"


def test_a_failed_close_of_the_records_handle_after_its_rename_leaves_the_record(app: AppFolder, win: FakeWin) -> None:
    """The record is whole at its name and flushed; a close that reports a failure changes nothing on disk."""
    activity(app).mkdir(parents=True)
    win.fail("close", OSError(errno.EIO, "injected"), pending_name(CID))
    trail(app, win).write_pending(KEY, pending())
    assert f"close {pending_name(CID)}" in win.log
    assert os.listdir(activity(app)) == [pending_name(CID)]
    assert trail(app, win).read(KEY, CID).pending == pending()


@pytest.mark.parametrize("call", ["create_new", "write", "flush", "rename"])
def test_a_failure_before_the_rename_leaves_no_record_and_no_temporary(app: AppFolder, win: FakeWin, call: str) -> None:
    activity(app).mkdir(parents=True)
    win.fail(call, OSError(errno.EIO, "injected"))
    with pytest.raises(TrailUnavailableError) as raised:
        trail(app, win).write_pending(KEY, pending())
    assert raised.value.errno_name == "EIO"
    assert os.listdir(activity(app)) == []  # the temporary removed after its handle was closed (it shares no delete)


@pytest.mark.parametrize("call", ["reopen_for_flush", "flush"])
def test_a_failed_flush_of_the_folder_after_the_rename_removes_the_record(
    app: AppFolder, win: FakeWin, call: str
) -> None:
    """As the POSIX writer after its link: the record whose folder could not be made durable is removed (best
    effort) and the write fails, so the apply saves nothing."""
    activity(app).mkdir(parents=True)
    trail(app, win)  # nothing yet
    if call == "flush":
        win.fail("flush", OSError(errno.EIO, "the record's flush passes"))  # consumed by the record's own flush
        win.faults.clear()
        original = win.flush
        flushes: list[int] = []

        def second_flush_fails(h: int) -> None:
            flushes.append(h)
            if len(flushes) == 2:
                raise OSError(errno.EIO, "injected")
            original(h)

        win.flush = second_flush_fails
    else:
        win.fail(call, OSError(errno.EIO, "injected"))
    with pytest.raises(TrailUnavailableError):
        trail(app, win).write_pending(KEY, pending())
    assert os.listdir(activity(app)) == []


def test_a_leftover_temporary_refuses_the_write_untouched(app: AppFolder, win: FakeWin) -> None:
    activity(app).mkdir(parents=True)
    (activity(app) / f"{pending_name(CID)}.part").write_bytes(b"left")
    with pytest.raises(TrailUnavailableError) as raised:
        trail(app, win).write_pending(KEY, pending())
    assert raised.value.errno_name == "EEXIST"
    assert snapshot(activity(app)) == {f"{pending_name(CID)}.part": b"left"}


# -- folders: never through a reparse point -------------------------------------------------------------------------


def plant(app: AppFolder, at: str, elsewhere: Path, kind: str) -> None:
    names = {"local": ("local",), "key": ("local", KEY), "activity": ("local", KEY, "activity")}[at]
    app.path.joinpath(*names[:-1]).mkdir(parents=True, exist_ok=True)
    if kind == "link":
        app.path.joinpath(*names).symlink_to(elsewhere)
    else:
        app.path.joinpath(*names).write_bytes(b"x")


@pytest.mark.parametrize("at", ["local", "key", "activity"])
@pytest.mark.parametrize("kind", ["link", "file"])
def test_a_reparse_point_or_a_file_at_a_folders_name_is_never_written_or_read_through(
    app: AppFolder, win: FakeWin, tmp_path: Path, at: str, kind: str
) -> None:
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / KEY / "activity").mkdir(parents=True)
    (elsewhere / "activity").mkdir()
    for folder in (elsewhere, elsewhere / KEY / "activity", elsewhere / "activity"):
        (folder / pending_name(CID)).write_bytes(encode_pending(pending()))
    before = snapshot(elsewhere)
    plant(app, at, elsewhere, kind)
    t = trail(app, win)
    with pytest.raises(TrailUnavailableError) as raised:
        t.write_pending(KEY, pending())
    assert raised.value.errno_name == ("ELOOP" if kind == "link" else "ENOTDIR")
    assert snapshot(elsewhere) == before
    assert t.read(KEY, CID) == TrailRead(Unreadable(), Unreadable())
    assert t.scan(KEY, lambda c: c) == Unreadable()
    with pytest.raises(TrailUnavailableError):
        t.set_aside(KEY, (CID,))
    with pytest.raises(TrailUnavailableError):
        t.trim(KEY, (CID,))
    assert t.set_aside_count(KEY) is None
    assert snapshot(elsewhere) == before


def test_the_attributes_of_a_folder_failing_refuses_and_closes_it(app: AppFolder, win: FakeWin) -> None:
    activity(app).mkdir(parents=True)
    win.fail("attributes", OSError(errno.EIO, "injected"))
    assert trail(app, win).read(KEY, CID) == TrailRead(Unreadable(), Unreadable())


def test_a_missing_folder_is_no_record_and_a_read_makes_nothing(app: AppFolder, win: FakeWin) -> None:
    t = trail(app, win)
    assert t.read(KEY, CID) == TrailRead(None, None, False)
    assert t.scan(KEY, lambda c: c) == ()
    assert t.set_aside_count(KEY) == 0
    assert snapshot(app.path) == {}


def test_an_app_folder_replaced_reads_unreadable_and_refuses_writes(app: AppFolder, win: FakeWin) -> None:
    def changed(_: AppFolder) -> int:
        raise AppFolderChangedError(errno.ESTALE, "the app folder was replaced")

    t = TrailFiles(app, windows=dataclasses.replace(win.calls(), hold_app=changed))
    assert t.read(KEY, CID) == TrailRead(Unreadable(), Unreadable())
    with pytest.raises(TrailUnavailableError) as raised:
        t.write_pending(KEY, pending())
    assert raised.value.errno_name == "ESTALE"
    assert snapshot(app.path) == {}


# -- a network share: refused first ---------------------------------------------------------------------------------


def test_on_a_network_share_every_write_set_aside_and_trim_is_refused_before_any_effect(app: AppFolder) -> None:
    local = FakeWin()
    trail(app, local).write_pending(KEY, pending())  # a record from before, read below
    before = snapshot(app.path)
    share = FakeWin(share=True)
    t = trail(app, share)
    for act in (
        lambda: t.write_outcome(KEY, OutcomeRecord(CID, AT, "applied", None)),
        lambda: t.write_pending(KEY, pending(change_id=cid(2))),
        lambda: t.set_aside(KEY, (CID,)),
        lambda: t.trim(KEY, (CID,)),
    ):
        with pytest.raises(TrailUnavailableError) as raised:
            act()
        assert raised.value.errno_name == "ENOTSUP"
    assert snapshot(app.path) == before
    assert not [s for s in share.log if s.split(" ")[0] in {"make_dir", "create_new", "remove", "rename"}]
    assert t.read(KEY, CID).pending == pending()  # reads write nothing: not refused
    assert set(scanned(t)) == {CID}
    assert share.handles == set()


# -- the reader: damaged or passing ---------------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["folder", "link", "too large", "torn"])
def test_a_name_that_holds_no_record_of_ours_is_damaged(
    app: AppFolder, win: FakeWin, tmp_path: Path, kind: str
) -> None:
    activity(app).mkdir(parents=True)
    at = activity(app) / pending_name(CID)
    if kind == "folder":
        at.mkdir()
    elif kind == "link":
        target = tmp_path / "target.json"
        target.write_bytes(encode_pending(pending()))
        at.symlink_to(target)
    elif kind == "too large":
        with at.open("wb") as f:
            f.truncate(MAX_RECORD_BYTES + 1)
    else:
        at.write_bytes(encode_pending(pending())[:-3])
    assert trail(app, win).read(KEY, CID).pending == Unreadable()  # damaged, never `passing`


def test_a_whole_record_padded_past_the_bound_is_damaged(app: AppFolder, win: FakeWin) -> None:
    """The codec takes a record with trailing blanks, so the bound itself must refuse a file over it (the mutant
    `oversize-not-damaged` lived without this)."""
    activity(app).mkdir(parents=True)
    data = encode_pending(pending())
    (activity(app) / pending_name(CID)).write_bytes(data + b" " * (MAX_RECORD_BYTES + 1 - len(data)))
    assert trail(app, win).read(KEY, CID).pending == Unreadable()


def test_a_record_is_read_up_to_the_bound_and_one_byte_more(app: AppFolder, win: FakeWin) -> None:
    """So a file of exactly the bound is read whole and one byte over it is damaged, never cut to a record."""
    trail(app, win).write_pending(KEY, pending())
    asked: list[int] = []
    original = win.read

    def spy(h: int, most: int) -> bytes:
        asked.append(most)
        return original(h, most)

    win.read = spy
    assert trail(app, win).read(KEY, CID).pending == pending()
    assert asked == [MAX_RECORD_BYTES + 1]


@pytest.mark.parametrize("call", ["open_read", "attributes", "read"])
@pytest.mark.parametrize("err", [errno.EACCES, errno.EIO, errno.EBUSY, errno.EMFILE])
def test_an_error_opening_or_reading_a_record_may_pass(app: AppFolder, win: FakeWin, call: str, err: int) -> None:
    trail(app, win).write_pending(KEY, pending())
    win.fail(call, OSError(err, "injected"), None if call == "read" else pending_name(CID))
    assert trail(app, win).read(KEY, CID).pending == Unreadable(passing=True)


@pytest.mark.parametrize(
    ("kind", "want"),
    [("file", True), ("folder", None), ("link", None), ("open fails", None), ("attributes fail", None)],
)
def test_a_review_marker_is_a_file_or_cannot_be_told(
    app: AppFolder, win: FakeWin, tmp_path: Path, kind: str, want: bool | None
) -> None:
    trail(app, win).write_pending(KEY, pending())
    at = activity(app) / marker_name(CID)
    if kind == "folder":
        at.mkdir()
    elif kind == "link":
        (tmp_path / "t").write_bytes(b"")
        at.symlink_to(tmp_path / "t")
    else:
        at.write_bytes(b"")
    if kind == "open fails":
        win.fail("open_attributes", OSError(errno.EACCES, "injected"))
    if kind == "attributes fail":
        win.log.clear()
        original = win.attributes

        def fail_on_marker(h: int) -> int:
            if win.log and win.log[-1] == f"open_attributes {marker_name(CID)}":
                raise OSError(errno.EIO, "injected")
            return original(h)

        win.attributes = fail_on_marker
    assert scanned(trail(app, win))[CID].reviewed is want


def test_the_scan_lists_only_changes_of_our_shape_through_the_folders_handle(app: AppFolder, win: FakeWin) -> None:
    t = trail(app, win)
    t.write_pending(KEY, pending(change_id=cid(1), seq=1))
    t.write_pending(KEY, pending(change_id=cid(2), seq=2))
    t.write_outcome(KEY, OutcomeRecord(cid(2), AT, "applied", None))
    for foreign in ("notes.txt", "plan-1.pending.json", f"{pending_name(cid(3))}.part", marker_name(cid(4))):
        (activity(app) / foreign).write_bytes(b"x")
    got = scanned(t)
    assert set(got) == {cid(1), cid(2)}
    assert got[cid(2)].outcome == OutcomeRecord(cid(2), AT, "applied", None)
    assert got[cid(1)].size == len(encode_pending(pending(change_id=cid(1), seq=1)))
    assert "list_names" in win.log


def test_a_folder_that_cannot_be_listed_is_unreadable_never_a_shorter_list(app: AppFolder, win: FakeWin) -> None:
    trail(app, win).write_pending(KEY, pending())
    win.fail("list_names", OSError(errno.EIO, "injected"))
    assert trail(app, win).scan(KEY, lambda c: c) == Unreadable()


# -- the set-aside --------------------------------------------------------------------------------------------------


def test_the_set_aside_moves_only_damaged_records_never_overwriting(app: AppFolder, win: FakeWin) -> None:
    t = trail(app, win)
    t.write_pending(KEY, pending(change_id=cid(1), seq=1))  # whole: stays
    (activity(app) / pending_name(cid(2))).write_bytes(b"{torn")  # damaged pending, with its outcome and marker
    (activity(app) / outcome_name(cid(2))).write_bytes(encode_outcome(OutcomeRecord(cid(2), AT, "applied", None)))
    (activity(app) / marker_name(cid(2))).write_bytes(b"")
    (activity(app) / "set-aside" / cid(2)).mkdir(parents=True)  # a folder of an earlier failed move: never reused
    win.log.clear()
    assert t.set_aside(KEY, (cid(1), cid(2))) == 1
    moved = activity(app) / "set-aside" / f"{cid(2)}.2"
    assert sorted(os.listdir(moved)) == sorted([pending_name(cid(2)), outcome_name(cid(2)), marker_name(cid(2))])
    assert sorted(os.listdir(activity(app))) == [pending_name(cid(1)), "set-aside"]
    assert t.set_aside_count(KEY) == 1
    assert t.set_aside_holds(KEY, cid(2)) is True
    assert t.set_aside_holds(KEY, cid(1)) is False
    renames = [s for s in win.log if s.startswith("rename")]
    assert renames == [f"rename {n} -> {n}" for n in (pending_name(cid(2)), outcome_name(cid(2)), marker_name(cid(2)))]


def test_a_folder_at_a_records_name_is_set_aside_as_itself(app: AppFolder, win: FakeWin, tmp_path: Path) -> None:
    activity(app).mkdir(parents=True)
    (activity(app) / pending_name(CID)).mkdir()
    (activity(app) / pending_name(CID) / "inside").write_bytes(b"kept")
    assert trail(app, win).set_aside(KEY, (CID,)) == 1
    assert (activity(app) / "set-aside" / CID / pending_name(CID) / "inside").read_bytes() == b"kept"


def test_a_link_at_a_records_name_is_moved_as_itself_never_its_target(
    app: AppFolder, win: FakeWin, tmp_path: Path
) -> None:
    activity(app).mkdir(parents=True)
    target = tmp_path / "target.json"
    target.write_bytes(b"theirs")
    (activity(app) / pending_name(CID)).symlink_to(target)
    assert trail(app, win).set_aside(KEY, (CID,)) == 1
    assert (activity(app) / "set-aside" / CID / pending_name(CID)).is_symlink()
    assert target.read_bytes() == b"theirs"


def test_a_record_whose_read_may_pass_is_never_moved(app: AppFolder, win: FakeWin) -> None:
    trail(app, win).write_pending(KEY, pending())
    win.fail("open_read", OSError(errno.EACCES, "injected"), pending_name(CID))
    before = snapshot(app.path)
    assert trail(app, win).set_aside(KEY, (CID,)) == 0
    assert snapshot(app.path) == before


def test_a_reparse_point_at_set_aside_refuses_before_any_move(app: AppFolder, win: FakeWin, tmp_path: Path) -> None:
    activity(app).mkdir(parents=True)
    (activity(app) / pending_name(CID)).write_bytes(b"{torn")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (activity(app) / "set-aside").symlink_to(elsewhere)
    with pytest.raises(TrailUnavailableError) as raised:
        trail(app, win).set_aside(KEY, (CID,))
    assert raised.value.errno_name == "ELOOP"
    assert os.listdir(elsewhere) == []
    assert (activity(app) / pending_name(CID)).read_bytes() == b"{torn"


def test_a_failed_move_stops_and_raises(app: AppFolder, win: FakeWin) -> None:
    activity(app).mkdir(parents=True)
    (activity(app) / pending_name(CID)).write_bytes(b"{torn")
    win.fail("open_delete", OSError(errno.EACCES, "injected"))
    with pytest.raises(TrailUnavailableError) as raised:
        trail(app, win).set_aside(KEY, (CID,))
    assert raised.value.errno_name == "EACCES"
    assert (activity(app) / pending_name(CID)).read_bytes() == b"{torn"


# -- the trim -------------------------------------------------------------------------------------------------------


def test_the_trim_removes_outcomes_and_markers_flushes_then_pending_records_then_leftovers(
    app: AppFolder, win: FakeWin
) -> None:
    t = trail(app, win)
    for n in (1, 2, 3):
        t.write_pending(KEY, pending(change_id=cid(n), seq=n))
    t.write_outcome(KEY, OutcomeRecord(cid(1), AT, "applied", None))
    (activity(app) / marker_name(cid(1))).write_bytes(b"")
    (activity(app) / f"{outcome_name(cid(5))}.part").write_bytes(b"left")
    (activity(app) / f"{pending_name(cid(6))}.part").mkdir()  # not a file: left, no failure
    (activity(app) / "notes.txt").write_bytes(b"kept")
    win.log.clear()
    assert t.trim(KEY, (cid(1), cid(2))) == (2, 1)
    assert sorted(os.listdir(activity(app))) == sorted(
        [pending_name(cid(3)), f"{pending_name(cid(6))}.part", "notes.txt"]
    )
    acts = [s for s in win.log if s.split(" ")[0] in {"remove", "reopen_for_flush"}]
    assert acts == [
        f"remove {outcome_name(cid(1))}",
        f"remove {marker_name(cid(1))}",
        "reopen_for_flush",
        f"remove {pending_name(cid(1))}",
        f"remove {pending_name(cid(2))}",
        f"remove {outcome_name(cid(5))}.part",
        f"remove {pending_name(cid(6))}.part",
        "reopen_for_flush",
    ]


def test_a_failure_before_the_pending_records_go_removes_none_of_them(app: AppFolder, win: FakeWin) -> None:
    t = trail(app, win)
    for n in (1, 2):
        t.write_pending(KEY, pending(change_id=cid(n), seq=n))
        t.write_outcome(KEY, OutcomeRecord(cid(n), AT, "applied", None))
    win.fail("reopen_for_flush", OSError(errno.EIO, "injected"))
    with pytest.raises(TrailUnavailableError):
        t.trim(KEY, (cid(1), cid(2)))
    assert {pending_name(cid(1)), pending_name(cid(2))} <= set(os.listdir(activity(app)))


def test_a_name_gone_meanwhile_is_no_failure_of_the_trim(app: AppFolder, win: FakeWin) -> None:
    t = trail(app, win)
    t.write_pending(KEY, pending())
    t.write_outcome(KEY, OutcomeRecord(CID, AT, "applied", None))
    win.fail("remove", FileNotFoundError(errno.ENOENT, "gone"), outcome_name(CID))
    assert t.trim(KEY, (CID,)) == (1, 0)


def test_a_link_to_a_folder_at_a_trimmed_changes_marker_stops_the_trim_stated(
    app: AppFolder, win: FakeWin, tmp_path: Path
) -> None:
    """Stated limit (S0246 data-safety red team F2; S0244's "a folder at a marker's name" on POSIX): the removal opens
    the entry with `FILE_NON_DIRECTORY_FILE`, so a junction or a folder link at a record or marker name refuses it
    (`EISDIR`) and the trim fails, every session, until it is removed by hand. Only another program makes one
    (ADR-0062). What went before stays as the trim's order leaves it: a pending record alone (`unknown`), never an
    outcome alone, and the link's target is never touched."""
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "theirs").write_bytes(b"kept")
    t = trail(app, win)
    for n in (1, 2):
        t.write_pending(KEY, pending(change_id=cid(n), seq=n))
        t.write_outcome(KEY, OutcomeRecord(cid(n), AT, "applied", None))
    (activity(app) / marker_name(cid(2))).symlink_to(elsewhere, target_is_directory=True)
    with pytest.raises(TrailUnavailableError) as raised:
        t.trim(KEY, (cid(1), cid(2)))
    assert raised.value.errno_name == "EISDIR"
    left = set(os.listdir(activity(app)))
    assert {pending_name(cid(1)), pending_name(cid(2))} <= left  # no pending record went
    assert outcome_name(cid(1)) not in left  # a pending record alone (`unknown`), never an outcome alone
    assert os.listdir(elsewhere) == ["theirs"]


def test_the_trim_never_enters_set_aside(app: AppFolder, win: FakeWin) -> None:
    t = trail(app, win)
    t.write_pending(KEY, pending())
    aside = activity(app) / "set-aside" / cid(9)
    aside.mkdir(parents=True)
    (aside / pending_name(cid(9))).write_bytes(b"x")
    assert t.trim(KEY, (CID, cid(9))) == (1, 0)
    assert os.listdir(aside) == [pending_name(cid(9))]


# -- the review markers (S0254, S-U2 U2-3) ----------------------------------------------------------------------------


def saved(app: AppFolder, *ns: int) -> None:
    t = trail(app, FakeWin())
    for n in ns:
        t.write_pending(KEY, pending(change_id=cid(n), seq=n))


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_a_marker_is_made_new_closed_with_no_write_or_flush_of_its_own_and_the_folder_flushed_once(
    app: AppFolder, win: FakeWin
) -> None:
    saved(app, 1, 2)
    assert trail(app, win).mark_reviewed(KEY, (cid(1), cid(2))) == ReviewMarks((cid(1), cid(2)), ())
    for n in (1, 2):
        assert (activity(app) / marker_name(cid(n))).read_bytes() == b""
    calls = [s for s in win.log if s.split(" ")[0] in {"create_new", "write", "flush", "close", "reopen_for_flush"}]
    made = [f"create_new {marker_name(cid(n))}" for n in (1, 2)]
    assert [c for c in calls if c.startswith("create_new")] == made
    assert "write" not in calls
    assert calls.count("flush") == 1
    folder = calls.index("reopen_for_flush")  # the folder, once, after both
    assert calls[folder : folder + 3] == ["reopen_for_flush", "flush", "close"]
    assert folder > calls.index(made[-1])
    assert scanned(trail(app, win))[cid(1)].reviewed is True


@pytest.mark.cap("CAP-ACT-REVIEWED")
@pytest.mark.parametrize(("kind", "marked"), [("file", True), ("folder", False), ("link", False)])
def test_an_existing_entry_at_a_markers_name_is_success_only_when_it_is_a_file(
    app: AppFolder, win: FakeWin, tmp_path: Path, kind: str, marked: bool
) -> None:
    """A folder or a reparse point (a link stands for one) is "not marked", opened as itself, never written through."""
    saved(app, 1)
    at = activity(app) / marker_name(cid(1))
    target = tmp_path / "target"
    if kind == "file":
        at.write_bytes(b"x")
    elif kind == "folder":
        at.mkdir()
    else:
        at.symlink_to(target)
    before = snapshot(app.path)
    got = trail(app, win).mark_reviewed(KEY, (cid(1),))
    assert got == (ReviewMarks((cid(1),), ()) if marked else ReviewMarks((), (cid(1),)))
    assert snapshot(app.path) == before
    assert not target.exists()


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_a_failed_flush_of_the_folder_answers_the_markers_made_as_they_read_back(app: AppFolder, win: FakeWin) -> None:
    """Round 1 (RT F1): no takeback; the answer is what is on disk when it is given."""
    saved(app, 1)
    win.fail("flush", OSError(errno.EIO, "injected"))
    assert trail(app, win).mark_reviewed(KEY, (cid(1),)) == ReviewMarks((cid(1),), ())
    assert (activity(app) / marker_name(cid(1))).read_bytes() == b""
    assert not [line for line in win.log if line.startswith("remove")]


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_a_name_the_volume_folds_to_the_markers_is_not_marked_on_windows(app: AppFolder, win: FakeWin) -> None:
    """Round 1 (verifier F2): NTFS ignores case; only a file listed under the marker's exact name is "there"."""
    saved(app, 1)
    exact = marker_name(cid(1))
    (activity(app) / exact).write_bytes(b"")
    listing = win.list_names

    def folded(h: int) -> list[str]:
        return [cid(1) + ".REVIEWED" if n == exact else n for n in listing(h)]

    win.list_names = folded
    assert trail(app, win).mark_reviewed(KEY, (cid(1),)) == ReviewMarks((), (cid(1),))


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_on_a_network_share_marking_is_refused_before_any_effect(app: AppFolder) -> None:
    saved(app, 1)
    before = snapshot(app.path)
    share = FakeWin(share=True)
    with pytest.raises(TrailUnavailableError) as raised:
        trail(app, share).mark_reviewed(KEY, (cid(1),))
    assert raised.value.errno_name == "ENOTSUP"
    assert snapshot(app.path) == before
    assert share.handles == set()


# -- the product's choice of form ------------------------------------------------------------------------------------


def test_the_posix_form_is_taken_off_windows_when_no_calls_are_given(app: AppFolder) -> None:
    TrailFiles(app).write_pending(KEY, pending())
    assert os.listdir(activity(app)) == [pending_name(CID)]
    assert stat.S_IMODE((activity(app) / pending_name(CID)).stat().st_mode) == 0o600


def test_on_windows_the_windows_form_is_taken(app: AppFolder, monkeypatch: pytest.MonkeyPatch) -> None:
    """The product picks the Windows form by its OS (no apply there is refused `ENOTSUP` any more, BL-0407)."""
    from app.platform.adapters import trail_files

    fake = FakeWin()
    activity(app).mkdir(parents=True)
    root = os.open(app.path, os.O_RDONLY | os.O_DIRECTORY)

    def hold(_: AppFolder) -> int:  # the app folder's descriptor, as `windows_files.hold` would hold it
        fake.log.append("hold_app")
        return fake.keep(os.dup(root))

    calls = dataclasses.replace(fake.calls(), hold_app=hold)
    monkeypatch.setattr(trail_files, "real_win_calls", lambda: calls)
    monkeypatch.setattr(sys, "platform", "win32")
    try:
        assert TrailFiles(app).read(KEY, CID) == TrailRead(None, None, False)
    finally:
        monkeypatch.setattr(sys, "platform", "darwin")
        os.close(root)
    assert fake.log[0] == "hold_app"  # the Windows form's calls, not the POSIX descriptors
    assert fake.handles == set()
