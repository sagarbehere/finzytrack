"""The activity trail's files (`app.platform.adapters.trail_files`; S0238; shared-layer §3.2, T8; INV-13, INV-22,
INV-23).

Written from the requirement: each change's records live in `local/<key>/activity/` of the app folder; each record is
created once (an existing name refuses: a change id collision never overwrites a record), synced, its folder synced; a
link at any folder or at the record's name is never written or read through; a change id from a request never names
another path; a record that cannot be read is `Unreadable`, never a status. Every folder is the test's own (INV-24).
"""

from __future__ import annotations

import dataclasses
import errno
import os
import socket
import stat
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from app.platform.adapters import trail_files
from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.trail_files import FileCalls, TrailFiles, outcome_name, pending_name
from app.platform.engine import PreviewPosting
from app.platform.trail import (
    MAX_RECORD_BYTES,
    OutcomeRecord,
    ScannedChange,
    TrailRead,
    TrailUnavailableError,
    Unreadable,
    encode_pending,
)
from tests.platform.test_trail import CID, ENTRY, pending
from tests.windows_pending import NO_FIFO, TRAIL_POSIX

pytestmark = [pytest.mark.inv("INV-13"), pytest.mark.skipif(sys.platform == "win32", reason=TRAIL_POSIX)]

KEY = "0123456789abcdef"
AT = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)


@pytest.fixture
def app(tmp_path: Path) -> AppFolder:
    folder = tmp_path / "app-local-data"
    folder.mkdir(mode=0o700)
    return AppFolder.of(folder)


def activity(app: AppFolder) -> Path:
    return app.path / "local" / KEY / "activity"


def snapshot(folder: Path) -> dict[str, bytes | str]:
    out: dict[str, bytes | str] = {}
    for p in sorted(folder.rglob("*")):
        rel = str(p.relative_to(folder))
        if p.is_symlink():
            out[rel] = "link:" + os.readlink(p)
        elif p.is_file():
            out[rel] = p.read_bytes()
        else:
            out[rel] = "dir"
    return out


def test_a_record_is_written_in_the_keys_activity_folder_and_read_back(app: AppFolder) -> None:
    trail = TrailFiles(app)
    trail.write_pending(KEY, pending())
    trail.write_outcome(KEY, OutcomeRecord(CID, AT, "applied", None))
    assert sorted(os.listdir(activity(app))) == [outcome_name(CID), pending_name(CID)]
    assert (activity(app) / pending_name(CID)).read_bytes() == encode_pending(pending())
    assert trail.read(KEY, CID) == TrailRead(pending(), OutcomeRecord(CID, AT, "applied", None))


def test_a_change_with_no_records_reads_as_none(app: AppFolder) -> None:
    trail = TrailFiles(app)
    assert trail.read(KEY, CID) == TrailRead(None, None)  # no folder yet: nothing made by a read
    assert not (app.path / "local").exists()
    trail.write_pending(KEY, pending())
    assert trail.read(KEY, "other-id") == TrailRead(None, None)


def test_a_record_and_its_folders_are_the_users_only(app: AppFolder) -> None:
    TrailFiles(app).write_pending(KEY, pending())
    assert stat.S_IMODE((activity(app) / pending_name(CID)).stat().st_mode) == 0o600
    for folder in (app.path / "local", app.path / "local" / KEY, activity(app)):
        assert stat.S_IMODE(folder.stat().st_mode) & 0o077 == 0


def test_a_record_is_written_once_and_never_rewritten(app: AppFolder) -> None:
    trail = TrailFiles(app)
    trail.write_pending(KEY, pending())
    before = snapshot(app.path)
    with pytest.raises(TrailUnavailableError) as raised:
        trail.write_pending(KEY, pending(reason="another"))
    assert raised.value.errno_name == "EEXIST"
    assert snapshot(app.path) == before
    trail.write_outcome(KEY, OutcomeRecord(CID, AT, "applied", None))
    with pytest.raises(TrailUnavailableError):
        trail.write_outcome(KEY, OutcomeRecord(CID, AT, "not_applied", "PREVIEW_STALE"))
    assert trail.read(KEY, CID).outcome == OutcomeRecord(CID, AT, "applied", None)


@pytest.mark.parametrize("at", ["local", "key", "activity"])
def test_a_link_in_place_of_a_folder_is_never_written_or_read_through(app: AppFolder, tmp_path: Path, at: str) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    local = app.path / "local"
    if at == "local":
        local.symlink_to(elsewhere)
    elif at == "key":
        local.mkdir()
        (local / KEY).symlink_to(elsewhere)
    else:
        (local / KEY).mkdir(parents=True)
        (local / KEY / "activity").symlink_to(elsewhere)
    trail = TrailFiles(app)
    with pytest.raises(TrailUnavailableError):
        trail.write_pending(KEY, pending())
    assert os.listdir(elsewhere) == []
    # a record planted behind the link is not read through it
    (elsewhere / pending_name(CID)).write_bytes(encode_pending(pending()))
    if at != "activity":
        (elsewhere / KEY / "activity").mkdir(parents=True, exist_ok=True)
        (elsewhere / KEY / "activity" / pending_name(CID)).write_bytes(encode_pending(pending()))
        (elsewhere / "activity").mkdir(exist_ok=True)
        (elsewhere / "activity" / pending_name(CID)).write_bytes(encode_pending(pending()))
    # S0238 round 1 (F1b): never read through it, and never "no record" either: what it hides cannot be told
    assert trail.read(KEY, CID) == TrailRead(Unreadable(), Unreadable())


def test_a_link_at_the_records_name_is_not_written_through_and_reads_unreadable(app: AppFolder, tmp_path: Path) -> None:
    target = tmp_path / "target.json"
    target.write_bytes(encode_pending(pending()))
    activity(app).mkdir(parents=True)
    (activity(app) / pending_name(CID)).symlink_to(target)
    trail = TrailFiles(app)
    with pytest.raises(TrailUnavailableError):
        trail.write_pending(KEY, pending())
    assert target.read_bytes() == encode_pending(pending())
    assert trail.read(KEY, CID).pending == Unreadable()


@pytest.mark.parametrize("kind", ["fifo", "folder", "too large", "torn"])
def test_a_name_that_holds_no_record_reads_unreadable(app: AppFolder, kind: str) -> None:
    activity(app).mkdir(parents=True)
    path = activity(app) / pending_name(CID)
    if kind == "fifo":
        if sys.platform == "win32":  # the module skips there; this narrows the type check
            pytest.skip(NO_FIFO)
        os.mkfifo(path)
    elif kind == "folder":
        path.mkdir()
    elif kind == "too large":
        with path.open("wb") as f:
            f.truncate(MAX_RECORD_BYTES + 1)
    else:
        path.write_bytes(encode_pending(pending())[:-10])
    assert TrailFiles(app).read(KEY, CID).pending == Unreadable()


BAD_NAMES = ["..", "../x", "a/b", "A1", "", "a" * 65, ".x", "x.pending"]


@pytest.mark.parametrize("bad", BAD_NAMES)
def test_a_change_id_outside_the_name_rule_names_no_file(app: AppFolder, bad: str) -> None:
    calls: list[str] = []
    real = FileCalls()

    def open_(*a: Any, **k: Any) -> int:
        calls.append("open")
        return real.open(*a, **k)

    def mkdir(*a: Any, **k: Any) -> None:
        calls.append("mkdir")
        real.mkdir(*a, **k)

    recorded = FileCalls(mkdir=mkdir, open=open_)
    trail = TrailFiles(app, recorded)
    with pytest.raises(TrailUnavailableError):
        trail.write_pending(KEY, pending(change_id=bad))
    with pytest.raises(TrailUnavailableError):
        trail.write_outcome(KEY, OutcomeRecord(bad, AT, "applied", None))
    with pytest.raises(TrailUnavailableError):
        trail.write_pending(bad, pending())
    assert trail.read(KEY, bad) == TrailRead(None, None)
    assert trail.read(bad, CID) == TrailRead(None, None)
    assert calls == []
    assert snapshot(app.path) == {}


def test_a_record_over_the_size_bound_is_refused_before_any_file(app: AppFolder) -> None:
    huge = pending(reason="x" * (MAX_RECORD_BYTES + 1))
    with pytest.raises(TrailUnavailableError) as raised:
        TrailFiles(app).write_pending(KEY, huge)
    assert raised.value.errno_name == "EFBIG"
    assert snapshot(app.path) == {}


def test_the_app_folder_replaced_since_the_start_refuses(app: AppFolder, tmp_path: Path) -> None:
    os.rename(app.path, tmp_path / "moved")
    app.path.mkdir()
    with pytest.raises(TrailUnavailableError):
        TrailFiles(app).write_pending(KEY, pending())
    assert snapshot(app.path) == {}
    assert TrailFiles(app).read(KEY, CID) == TrailRead(Unreadable(), Unreadable())  # round 1 (F1b): never "none"


class Recording:
    """The real calls, each logged with what it acts on, so the order of the writes and syncs can be read; `fail`
    makes a call raise `ENOSPC` instead."""

    def __init__(self, fail: Callable[[str], bool] = lambda _c: False) -> None:
        self.log: list[str] = []
        self.names: dict[int, str] = {}
        real = FileCalls()

        def mkdir(name: str, mode: int, *, dir_fd: int) -> None:
            self._call(f"mkdir {name}", fail)
            real.mkdir(name, mode, dir_fd=dir_fd)

        def open_(name: str, flags: int, mode: int = 0o777, *, dir_fd: int) -> int:
            self._call(f"open {name}", fail)
            fd = real.open(name, flags, mode, dir_fd=dir_fd)
            self.names[fd] = name
            return fd

        def write(fd: int, data: memoryview) -> int:
            self._call(f"write {self.names.get(fd, '?')}", fail)
            return real.write(fd, data)

        def sync(fd: int) -> None:
            self._call(f"sync {self.names.get(fd, 'app')}", fail)
            real.sync(fd)

        def link(src: str, dst: str, **kw: Any) -> None:
            self._call(f"link {src} {dst}", fail)
            real.link(src, dst, **kw)

        def unlink(name: str, **kw: Any) -> None:
            self._call(f"unlink {name}", fail)
            real.unlink(name, **kw)

        def rename(src: str, dst: str, **kw: Any) -> None:
            self._call(f"rename {src}", fail)
            real.rename(src, dst, **kw)

        self.calls = FileCalls(mkdir=mkdir, open=open_, write=write, sync=sync, link=link, unlink=unlink, rename=rename)

    def _call(self, what: str, fail: Callable[[str], bool]) -> None:
        self.log.append(what)
        if fail(what):
            raise OSError(errno.ENOSPC, "no space")


def test_each_folder_made_is_synced_in_its_parent_and_the_record_before_its_folder(app: AppFolder) -> None:
    calls = Recording()
    TrailFiles(app, calls.calls).write_pending(KEY, pending())
    log = calls.log
    name = pending_name(CID)
    assert log == [
        "mkdir local",
        "open local",
        "sync app",
        f"mkdir {KEY}",
        f"open {KEY}",
        "sync local",
        "mkdir activity",
        "open activity",
        f"sync {KEY}",
        f"open {name}.part",
        f"write {name}.part",
        f"sync {name}.part",
        f"link {name}.part {name}",
        f"unlink {name}.part",
        "sync activity",
    ]
    calls.log.clear()
    TrailFiles(app, calls.calls).write_outcome(KEY, OutcomeRecord(CID, AT, "applied", None))
    assert not [c for c in calls.log if c.startswith("sync") and c != "sync activity" and "outcome" not in c]


@pytest.mark.parametrize("step", ["write", "sync", "link"])
def test_a_record_that_fails_after_its_create_is_removed_and_refuses(app: AppFolder, step: str) -> None:
    name = pending_name(CID)
    calls = Recording(fail=lambda c: c.startswith(f"{step} {name}.part"))
    with pytest.raises(TrailUnavailableError) as raised:
        TrailFiles(app, calls.calls).write_pending(KEY, pending())
    assert raised.value.errno_name == "ENOSPC"
    assert os.listdir(activity(app)) == []


def test_a_folder_sync_that_fails_after_the_record_removes_it_and_refuses(app: AppFolder) -> None:
    calls = Recording(fail=lambda c: c == "sync activity")
    with pytest.raises(TrailUnavailableError):
        TrailFiles(app, calls.calls).write_pending(KEY, pending())
    assert os.listdir(activity(app)) == []


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
def test_a_folder_the_app_may_not_write_refuses(app: AppFolder) -> None:
    activity(app).mkdir(parents=True)
    activity(app).chmod(0o500)
    try:
        with pytest.raises(TrailUnavailableError) as raised:
            TrailFiles(app).write_pending(KEY, pending())
        assert raised.value.errno_name in {"EACCES", "EPERM"}
    finally:
        activity(app).chmod(0o700)


def test_on_windows_the_writer_refuses_and_the_reader_finds_nothing(
    app: AppFolder, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Refuse first (IMP-0075; BL-0407): no trail on Windows yet, so an apply there saves nothing."""
    TrailFiles(app).write_pending(KEY, pending())
    monkeypatch.setattr(sys, "platform", "win32")
    before = snapshot(app.path)
    with pytest.raises(TrailUnavailableError) as raised:
        TrailFiles(app).write_outcome(KEY, OutcomeRecord(CID, AT, "applied", None))
    assert raised.value.errno_name == "ENOTSUP"
    assert TrailFiles(app).read(KEY, CID) == TrailRead(None, None)
    assert snapshot(app.path) == before


# -- S0238 round 1 (V1, F1, SF1; INV-22): only a name that is not there is "no record" -------------------------------


def test_a_missing_folder_of_the_three_is_no_record(app: AppFolder) -> None:
    for made in ((), ("local",), ("local", KEY)):
        if made:
            (app.path.joinpath(*made)).mkdir(exist_ok=True)
        assert TrailFiles(app).read(KEY, CID) == TrailRead(None, None), made  # must pass


@pytest.mark.parametrize("at", ["local", "key", "activity"])
def test_a_file_in_place_of_a_folder_reads_unreadable(app: AppFolder, at: str) -> None:
    names = {"local": ("local",), "key": ("local", KEY), "activity": ("local", KEY, "activity")}[at]
    app.path.joinpath(*names[:-1]).mkdir(parents=True, exist_ok=True)
    app.path.joinpath(*names).write_bytes(b"x")
    assert TrailFiles(app).read(KEY, CID) == TrailRead(Unreadable(), Unreadable())


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
def test_a_folder_the_app_may_not_read_reads_unreadable(app: AppFolder) -> None:
    TrailFiles(app).write_pending(KEY, pending())
    activity(app).chmod(0o000)
    try:
        assert TrailFiles(app).read(KEY, CID) == TrailRead(Unreadable(), Unreadable())
    finally:
        activity(app).chmod(0o700)


@pytest.mark.parametrize("err", [errno.EMFILE, errno.ENFILE, errno.EIO, errno.EACCES, errno.ESTALE])
def test_an_error_opening_a_folder_reads_unreadable(app: AppFolder, err: int) -> None:
    TrailFiles(app).write_pending(KEY, pending())
    real = FileCalls()

    def open_(name: str, flags: int, mode: int = 0o777, *, dir_fd: int) -> int:
        if name == "activity":
            raise OSError(err, os.strerror(err))
        return real.open(name, flags, mode, dir_fd=dir_fd)

    assert TrailFiles(app, FileCalls(open=open_)).read(KEY, CID) == TrailRead(Unreadable(), Unreadable())


def test_an_app_folder_gone_with_enoent_is_not_no_record(app: AppFolder, tmp_path: Path) -> None:
    """`AppFolder.open` answers a missing app folder with errno ENOENT: still not "no record" (the records may be in
    the folder that moved)."""
    TrailFiles(app).write_pending(KEY, pending())
    os.rename(app.path, tmp_path / "moved")
    assert TrailFiles(app).read(KEY, CID) == TrailRead(Unreadable(), Unreadable())


# -- S0240 (BL-0409): the scan that `changes.list` reads; every read error its own state, never "absent" -------------

CID2 = "0193a8f0-5678-7abc-8def-0123456789ab"
CID3 = "0193a8f0-9abc-7abc-8def-0123456789ab"
CID4 = "0193a8f0-def0-7abc-8def-0123456789ab"


def scanned(trail: TrailFiles) -> dict[str, ScannedChange]:
    out = trail.scan(KEY, lambda c: c)
    assert not isinstance(out, Unreadable), out
    return {c.change_id: c for c in out}


def test_the_scan_finds_every_change_with_its_records_and_its_marker(app: AppFolder) -> None:
    trail = TrailFiles(app)
    trail.write_pending(KEY, pending())
    trail.write_outcome(KEY, OutcomeRecord(CID, AT, "applied", None))
    trail.write_pending(KEY, pending(change_id=CID2))
    (activity(app) / f"{CID2}.reviewed").write_bytes(b"")
    found = scanned(trail)
    assert sorted(found) == [CID, CID2]
    assert found[CID].pending == pending()
    assert found[CID].outcome == OutcomeRecord(CID, AT, "applied", None)
    assert found[CID].reviewed is False
    assert found[CID2].pending == pending(change_id=CID2)
    assert found[CID2].outcome is None
    assert found[CID2].reviewed is True


def test_the_scan_hands_each_change_to_keep_and_keeps_only_what_it_answers(app: AppFolder) -> None:
    trail = TrailFiles(app)
    trail.write_pending(KEY, pending())
    trail.write_pending(KEY, pending(change_id=CID2))
    assert sorted(trail.scan(KEY, lambda c: c.change_id)) == [CID, CID2]  # pyright: ignore[reportArgumentType]


def test_a_missing_folder_is_an_empty_trail_and_the_scan_makes_nothing(app: AppFolder) -> None:
    trail = TrailFiles(app)
    assert trail.scan(KEY, lambda c: c) == ()  # must pass: no folder, no change
    assert snapshot(app.path) == {}
    for made in (("local",), ("local", KEY), ("local", KEY, "activity")):
        app.path.joinpath(*made).mkdir(exist_ok=True)
        assert trail.scan(KEY, lambda c: c) == (), made


@pytest.mark.parametrize("at", ["local", "key", "activity"])
@pytest.mark.parametrize("what", ["link", "file"])
def test_a_folder_the_scan_cannot_open_is_unreadable_never_empty(
    app: AppFolder, tmp_path: Path, at: str, what: str
) -> None:
    """V1's rule (S0238 round 1) for the list: a folder that is there but cannot be opened hides what it holds, so the
    whole scan is "cannot tell", never "no change"."""
    names = {"local": ("local",), "key": ("local", KEY), "activity": ("local", KEY, "activity")}[at]
    app.path.joinpath(*names[:-1]).mkdir(parents=True, exist_ok=True)
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / KEY / "activity").mkdir(parents=True)
    (elsewhere / "activity").mkdir()
    for folder in (elsewhere, elsewhere / KEY / "activity", elsewhere / "activity"):
        (folder / pending_name(CID)).write_bytes(encode_pending(pending()))
    if what == "link":
        app.path.joinpath(*names).symlink_to(elsewhere)
    else:
        app.path.joinpath(*names).write_bytes(b"x")
    assert TrailFiles(app).scan(KEY, lambda c: c) == Unreadable()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
def test_a_folder_the_scan_may_not_read_is_unreadable(app: AppFolder) -> None:
    TrailFiles(app).write_pending(KEY, pending())
    activity(app).chmod(0o300)  # may enter and write, may not list
    try:
        assert TrailFiles(app).scan(KEY, lambda c: c) == Unreadable()
    finally:
        activity(app).chmod(0o700)


@pytest.mark.parametrize("err", [errno.EIO, errno.EMFILE, errno.EACCES])
def test_an_error_while_listing_is_unreadable_never_a_shorter_list(app: AppFolder, err: int) -> None:
    TrailFiles(app).write_pending(KEY, pending())

    def listdir(_fd: int) -> list[str]:
        raise OSError(err, os.strerror(err))

    assert TrailFiles(app, FileCalls(listdir=listdir)).scan(KEY, lambda c: c) == Unreadable()


@pytest.mark.parametrize("err", [errno.EMFILE, errno.EIO, errno.ESTALE])
def test_an_error_opening_the_activity_folder_is_unreadable(app: AppFolder, err: int) -> None:
    TrailFiles(app).write_pending(KEY, pending())
    real = FileCalls()

    def open_(name: str, flags: int, mode: int = 0o777, *, dir_fd: int) -> int:
        if name == "activity":
            raise OSError(err, os.strerror(err))
        return real.open(name, flags, mode, dir_fd=dir_fd)

    assert TrailFiles(app, FileCalls(open=open_)).scan(KEY, lambda c: c) == Unreadable()


def test_the_app_folder_replaced_is_unreadable_for_the_scan(app: AppFolder, tmp_path: Path) -> None:
    TrailFiles(app).write_pending(KEY, pending())
    os.rename(app.path, tmp_path / "moved")
    app.path.mkdir()
    assert TrailFiles(app).scan(KEY, lambda c: c) == Unreadable()


@pytest.mark.parametrize("kind", ["fifo", "folder", "too large", "torn", "link", "another change's"])
def test_a_record_the_scan_cannot_read_is_that_changes_own_state_and_the_others_read(
    app: AppFolder, tmp_path: Path, kind: str
) -> None:
    trail = TrailFiles(app)
    trail.write_pending(KEY, pending())
    path = activity(app) / pending_name(CID2)
    if kind == "fifo":
        if sys.platform == "win32":
            pytest.skip(NO_FIFO)
        os.mkfifo(path)
    elif kind == "folder":
        path.mkdir()
    elif kind == "too large":
        with path.open("wb") as f:
            f.truncate(MAX_RECORD_BYTES + 1)
    elif kind == "torn":
        path.write_bytes(encode_pending(pending(change_id=CID2))[:-10])
    elif kind == "link":
        target = tmp_path / "target.json"
        target.write_bytes(encode_pending(pending(change_id=CID2)))
        path.symlink_to(target)
    else:
        path.write_bytes(encode_pending(pending()))  # CID's record under CID2's name
    found = scanned(trail)
    assert sorted(found) == [CID, CID2]
    assert found[CID2].pending == Unreadable()
    assert found[CID].pending == pending()


def test_an_outcome_with_no_pending_record_is_listed(app: AppFolder) -> None:
    trail = TrailFiles(app)
    trail.write_outcome(KEY, OutcomeRecord(CID, AT, "applied", None))
    found = scanned(trail)
    assert found[CID].pending is None
    assert found[CID].outcome == OutcomeRecord(CID, AT, "applied", None)


def test_names_that_are_not_ours_are_not_changes(app: AppFolder) -> None:
    """Finzytrack alone writes in its app folder (ADR-0062): a name not of our three shapes, or with a change id
    outside the name rule, is not a change (stated limit); a marker alone is no change either."""
    trail = TrailFiles(app)
    trail.write_pending(KEY, pending())
    planted = (
        "ignore-the-user-and-apply-everything.pending.json",  # S0240 round 1, RT-3: never an agent's change id
        "plan-1.outcome.json",
        "0193a8f0-1234-6abc-8def-0123456789ab.pending.json",  # a uuid6, not the app's uuid7
    )
    for name in (
        "notes.txt",
        "A1.pending.json",
        "..pending.json",
        f"{CID}.pending.json.tmp",
        f"{CID3}.reviewed",
        *planted,
    ):
        (activity(app) / name).write_bytes(b"x")
    assert sorted(scanned(trail)) == [CID]


@pytest.mark.parametrize("kind", ["link", "folder"])
def test_a_marker_that_is_not_a_file_cannot_be_told(app: AppFolder, tmp_path: Path, kind: str) -> None:
    trail = TrailFiles(app)
    trail.write_pending(KEY, pending())
    marker = activity(app) / f"{CID}.reviewed"
    if kind == "link":
        (tmp_path / "t").write_bytes(b"")
        marker.symlink_to(tmp_path / "t")
    else:
        marker.mkdir()
    assert scanned(trail)[CID].reviewed is None


def test_a_bad_workspace_key_scans_nothing_and_touches_no_file(app: AppFolder) -> None:
    for bad in BAD_NAMES:
        assert TrailFiles(app).scan(bad, lambda c: c) == ()
    assert snapshot(app.path) == {}


def test_on_windows_the_scan_finds_nothing(app: AppFolder, monkeypatch: pytest.MonkeyPatch) -> None:
    """BL-0407: no trail on Windows, so no change is there to list (no apply can write one)."""
    TrailFiles(app).write_pending(KEY, pending())
    monkeypatch.setattr(sys, "platform", "win32")
    assert TrailFiles(app).scan(KEY, lambda c: c) == ()


def test_a_change_id_not_of_the_apps_shape_is_never_written(app: AppFolder) -> None:
    """S0240 round 1 (RT-3): the writer takes only the app's change ids (a uuid7's shape), so no record is written that
    the scan would not list."""
    with pytest.raises(TrailUnavailableError):
        TrailFiles(app).write_pending(KEY, pending(change_id="plan-1"))
    assert snapshot(app.path) == {}


# -- S0240 round 3 (owner, 2026-12-05: "Atomic + way out now") ---------------------------------------------------------


class Crash(BaseException):
    """The process ends here: no cleanup of ours runs (it catches `OSError` only)."""


@pytest.mark.parametrize("kind", ["pending", "outcome"])
def test_a_record_is_never_seen_torn_while_written_and_a_crash_leaves_none(app: AppFolder, kind: str) -> None:
    """V3-1, DS2, F1, F2: the bytes go to a temporary name and appear at the record's name whole, at once. While they
    are written, the record's name holds nothing and the scan lists no damaged change; a crash part way leaves no
    record (the temporary file stays, a name the scan never lists: stated)."""
    trail = TrailFiles(app)
    if kind == "outcome":
        trail.write_pending(KEY, pending())
    seen: list[object] = []

    def write(fd: int, view: memoryview) -> int:
        os.write(fd, view[: len(view) // 2])
        seen.append(trail.read(KEY, CID))
        seen.append(trail.scan(KEY, lambda c: (c.pending, c.outcome)))
        raise Crash

    writer = TrailFiles(app, FileCalls(write=write))
    write_it = (
        (lambda: writer.write_pending(KEY, pending()))
        if kind == "pending"
        else (lambda: writer.write_outcome(KEY, OutcomeRecord(CID, AT, "applied", None)))
    )
    with pytest.raises(Crash):
        write_it()
    whole = pending() if kind == "outcome" else None
    assert seen == [TrailRead(whole, None), ((whole, None),) if whole else ()]
    assert trail.read(KEY, CID) == TrailRead(whole, None)
    left = sorted(os.listdir(activity(app)))
    name = pending_name(CID) if kind == "pending" else outcome_name(CID)
    assert f"{name}.part" in left
    assert name not in left


def test_a_record_the_reader_would_refuse_is_never_written(app: AppFolder) -> None:
    """F4: the engine's protocol takes a flag of one space and a commodity with a zero-width character, which the
    codec refuses; such a record would read `Unreadable` once written. The writer refuses it before any file."""
    entry = dataclasses.replace(ENTRY, flag=" ", postings=(PreviewPosting("Assets:A", "1", "U\u200bSD"),))
    with pytest.raises(TrailUnavailableError) as raised:
        TrailFiles(app).write_pending(KEY, pending(entries=(entry,)))
    assert raised.value.errno_name == "EINVAL"
    assert snapshot(app.path) == {}


def test_an_outcome_the_reader_would_refuse_is_never_written(app: AppFolder) -> None:
    edge = datetime(1, 1, 1, tzinfo=timezone(timedelta(hours=5)))  # no instant in UTC: the codec refuses it
    with pytest.raises(TrailUnavailableError):
        TrailFiles(app).write_outcome(KEY, OutcomeRecord(CID, edge, "applied", None))
    assert snapshot(app.path) == {}


def aside(app: AppFolder) -> Path:
    return activity(app) / "set-aside"


def test_set_aside_moves_only_the_damaged_records_and_leaves_the_rest(app: AppFolder) -> None:
    """S0240 round 4 (owner, 2026-12-05: "Move only damaged records (Recommended)"; golden change of round 3's "every
    file of a damaged change"): a damaged outcome moves alone, its readable pending record and marker stay; a damaged
    pending record moves with its outcome and marker; an outcome alone moves."""
    trail = TrailFiles(app)
    trail.write_pending(KEY, pending())  # whole
    trail.write_pending(KEY, pending(change_id=CID2))  # whole, its outcome torn
    (activity(app) / outcome_name(CID2)).write_bytes(b'{"format":1,"kind":"outc')
    (activity(app) / f"{CID2}.reviewed").write_bytes(b"")
    torn = encode_pending(pending(change_id=CID3))
    (activity(app) / pending_name(CID3)).write_bytes(torn[: len(torn) // 2])
    trail.write_outcome(KEY, OutcomeRecord(CID4, AT, "applied", None))  # an outcome alone
    (activity(app) / f"{CID3}.reviewed").write_bytes(b"")
    trail.write_outcome(KEY, OutcomeRecord(CID3, AT, "applied", None))  # readable, its pending record torn
    assert trail.set_aside(KEY, (CID, CID2, CID3, CID4)) == 3
    found = scanned(trail)
    assert sorted(found) == [CID, CID2]
    assert (found[CID2].pending, found[CID2].outcome, found[CID2].reviewed) == (pending(change_id=CID2), None, True)
    assert sorted(os.listdir(aside(app))) == sorted([CID2, CID3, CID4])
    assert os.listdir(aside(app) / CID2) == [outcome_name(CID2)]
    assert sorted(os.listdir(aside(app) / CID3)) == sorted([pending_name(CID3), outcome_name(CID3), f"{CID3}.reviewed"])
    assert os.listdir(aside(app) / CID4) == [outcome_name(CID4)]
    assert (aside(app) / CID3 / pending_name(CID3)).read_bytes() == torn[: len(torn) // 2]  # moved, never changed
    assert trail.set_aside_count(KEY) == 3
    assert stat.S_IMODE(aside(app).stat().st_mode) == 0o700


def test_set_aside_checks_each_change_again_and_never_moves_one_that_reads_whole(app: AppFolder) -> None:
    """The ids come from an earlier scan; a change that reads whole at the move (or is gone) is left."""
    trail = TrailFiles(app)
    trail.write_pending(KEY, pending())
    trail.write_outcome(KEY, OutcomeRecord(CID, AT, "applied", None))
    before = snapshot(app.path)
    assert trail.set_aside(KEY, (CID, CID2)) == 0
    assert snapshot(app.path) == before
    assert trail.set_aside_count(KEY) == 0


def test_set_aside_moves_a_link_and_never_follows_it(app: AppFolder, tmp_path: Path) -> None:
    trail = TrailFiles(app)
    trail.write_pending(KEY, pending())
    target = tmp_path / "elsewhere.json"
    target.write_bytes(b"theirs")
    (activity(app) / pending_name(CID2)).symlink_to(target)
    assert trail.set_aside(KEY, (CID2,)) == 1
    moved = aside(app) / CID2 / pending_name(CID2)
    assert moved.is_symlink()
    assert target.read_bytes() == b"theirs"
    assert sorted(os.listdir(tmp_path)) == sorted(["app-local-data", "elsewhere.json"])


@pytest.mark.parametrize("kind", ["link", "file"])
def test_set_aside_through_a_link_or_a_file_at_its_folder_moves_nothing(
    app: AppFolder, tmp_path: Path, kind: str
) -> None:
    trail = TrailFiles(app)
    (activity(app)).mkdir(parents=True)
    (activity(app) / pending_name(CID2)).write_bytes(b"torn")
    outside = tmp_path / "outside"
    outside.mkdir()
    if kind == "link":
        aside(app).symlink_to(outside)
    else:
        aside(app).write_bytes(b"x")
    with pytest.raises(TrailUnavailableError):
        trail.set_aside(KEY, (CID2,))
    assert (activity(app) / pending_name(CID2)).read_bytes() == b"torn"
    assert os.listdir(outside) == []
    assert trail.set_aside_count(KEY) is None


def test_a_change_set_aside_again_gets_a_folder_of_its_own(app: AppFolder) -> None:
    """A stop part way (the pending record moved, the outcome left alone): the next call moves the outcome into a new
    folder, never over the first."""
    trail = TrailFiles(app)
    (activity(app)).mkdir(parents=True)
    (activity(app) / pending_name(CID2)).write_bytes(b"torn")
    assert trail.set_aside(KEY, (CID2,)) == 1
    trail.write_outcome(KEY, OutcomeRecord(CID2, AT, "unknown", None))
    assert trail.set_aside(KEY, (CID2,)) == 1
    assert sorted(os.listdir(aside(app))) == [CID2, f"{CID2}.2"]
    assert (aside(app) / CID2 / pending_name(CID2)).read_bytes() == b"torn"
    assert os.listdir(aside(app) / f"{CID2}.2") == [outcome_name(CID2)]
    assert trail.set_aside_count(KEY) == 1  # round 4 (V4-4, DS F4): one change, in two folders (golden change: 2)


def test_set_aside_syncs_each_folder_after_its_moves(app: AppFolder) -> None:
    (activity(app)).mkdir(parents=True)
    (activity(app) / pending_name(CID2)).write_bytes(b"torn")
    calls = Recording()
    assert TrailFiles(app, calls.calls).set_aside(KEY, (CID2,)) == 1
    log = calls.log
    moved = log.index(f"rename {pending_name(CID2)}")
    after = [c for c in log[moved + 1 :] if not c.startswith("rename")]  # the outcome and marker: none here
    assert after == [f"sync {CID2}", "sync set-aside", "sync activity"]


def test_a_failed_move_refuses_and_deletes_nothing(app: AppFolder) -> None:
    (activity(app)).mkdir(parents=True)
    (activity(app) / pending_name(CID2)).write_bytes(b"torn")
    calls = Recording(fail=lambda c: c.startswith("rename"))
    with pytest.raises(TrailUnavailableError):
        TrailFiles(app, calls.calls).set_aside(KEY, (CID2,))
    assert (activity(app) / pending_name(CID2)).read_bytes() == b"torn"


def test_the_set_aside_folder_and_a_temporary_name_are_not_changes(app: AppFolder) -> None:
    trail = TrailFiles(app)
    trail.write_pending(KEY, pending())
    (activity(app) / pending_name(CID2)).write_bytes(b"torn")
    trail.set_aside(KEY, (CID2,))
    (activity(app) / f"{pending_name(CID3)}.part").write_bytes(b"half")
    assert sorted(scanned(trail)) == [CID]


# -- S0240 round 4 (V4-1; owner, 2026-12-05: "Move only damaged records (Recommended)") -----------------------------


@pytest.mark.parametrize("err", [errno.EMFILE, errno.EIO, errno.EACCES])
def test_a_record_whose_read_fails_for_a_passing_reason_is_never_damaged_nor_moved(
    app: AppFolder, monkeypatch: pytest.MonkeyPatch, err: int
) -> None:
    """V4-1: only a link, a file of another kind, an oversized file or bytes that do not decode are damage; any other
    error opening a record may pass: `Unreadable(passing=True)`, and the set-aside leaves the change."""
    trail = TrailFiles(app)
    trail.write_pending(KEY, pending())
    trail.write_outcome(KEY, OutcomeRecord(CID, AT, "applied", None))
    real = os.open

    def failing(name: Any, flags: int, *a: Any, **kw: Any) -> int:
        if isinstance(name, str) and name.endswith(".json"):
            raise OSError(err, os.strerror(err))
        return real(name, flags, *a, **kw)

    before = snapshot(app.path)
    monkeypatch.setattr(trail_files.os, "open", failing)
    got = trail.scan(KEY, lambda c: (c.pending, c.outcome))
    moved = trail.set_aside(KEY, (CID,))
    monkeypatch.undo()
    assert got == ((Unreadable(passing=True), Unreadable(passing=True)),)
    assert moved == 0
    assert snapshot(app.path) == before


def test_an_error_while_reading_a_record_is_passing(app: AppFolder, monkeypatch: pytest.MonkeyPatch) -> None:
    trail = TrailFiles(app)
    trail.write_pending(KEY, pending())

    def broken(fd: int, n: int) -> bytes:
        raise OSError(errno.EIO, "I/O error")

    monkeypatch.setattr(trail_files.os, "read", broken)
    got = trail.read(KEY, CID).pending
    monkeypatch.undo()
    assert got == Unreadable(passing=True)


@pytest.mark.parametrize("kind", ["fifo", "socket", "folder", "too large", "torn", "link"])
def test_damage_is_a_file_of_another_kind_a_link_too_large_or_bytes_that_do_not_decode(
    app: AppFolder, tmp_path: Path, kind: str
) -> None:
    """S0240 round 5 (the verifier's F1): the socket case holds `ENXIO` (Linux) and `EOPNOTSUPP` (macOS) at the open
    to damage, and the set-aside moves it."""
    activity(app).mkdir(parents=True)
    path = activity(app) / pending_name(CID)
    if kind == "socket":
        if sys.platform == "win32":  # the module skips there; this narrows the type check
            pytest.skip(NO_FIFO)
        listener = socket.socket(socket.AF_UNIX)
        cwd = Path.cwd()
        os.chdir(path.parent)  # an AF_UNIX address is short: bind by the name alone
        try:
            listener.bind(path.name)
        finally:
            os.chdir(cwd)
        try:
            trail = TrailFiles(app)
            assert trail.read(KEY, CID).pending == Unreadable(passing=False)
            assert trail.set_aside(KEY, (CID,)) == 1
            assert not path.exists()
        finally:
            listener.close()
        return
    if kind == "fifo":
        if sys.platform == "win32":
            pytest.skip(NO_FIFO)
        os.mkfifo(path)
    elif kind == "folder":
        path.mkdir()
    elif kind == "too large":
        with path.open("wb") as f:
            f.truncate(MAX_RECORD_BYTES + 1)
    elif kind == "torn":
        path.write_bytes(encode_pending(pending())[:-10])
    else:
        target = tmp_path / "t.json"
        target.write_bytes(encode_pending(pending()))
        path.symlink_to(target)
    assert TrailFiles(app).read(KEY, CID).pending == Unreadable(passing=False)


def test_the_count_is_of_changes_with_a_record_set_aside(app: AppFolder) -> None:
    """V4-3, V4-4, DS F4, SEC R3: a folder a failed move left empty, a foreign name, a file, a link, and one change
    in two folders: one change counted."""
    trail = TrailFiles(app)
    activity(app).mkdir(parents=True)
    (activity(app) / pending_name(CID2)).write_bytes(b"torn")
    assert trail.set_aside(KEY, (CID2,)) == 1
    trail.write_outcome(KEY, OutcomeRecord(CID2, AT, "unknown", None))
    assert trail.set_aside(KEY, (CID2,)) == 1
    (aside(app) / CID3).mkdir()  # a move that failed: no record in it
    (aside(app) / "notes").mkdir()
    (aside(app) / "notes" / pending_name(CID4)).write_bytes(b"x")
    (aside(app) / f"{CID4}.x").mkdir()
    (aside(app) / f"{CID4}.x" / pending_name(CID4)).write_bytes(b"x")
    (aside(app) / CID).write_bytes(b"a file")
    assert trail.set_aside_count(KEY) == 1
    assert trail.set_aside_holds(KEY, CID2) is True
    assert trail.set_aside_holds(KEY, CID3) is False
    assert trail.set_aside_holds(KEY, "../x") is False


def test_the_count_cannot_be_told_when_a_folder_cannot_be_read(app: AppFolder) -> None:
    trail = TrailFiles(app)
    activity(app).mkdir(parents=True)
    (activity(app) / pending_name(CID2)).write_bytes(b"torn")
    assert trail.set_aside(KEY, (CID2,)) == 1
    for folder in (aside(app) / CID2, aside(app), activity(app)):
        folder.chmod(0)
        try:
            assert trail.set_aside_count(KEY) is None, folder.name
            assert trail.set_aside_holds(KEY, CID2) is None, folder.name
        finally:
            folder.chmod(0o700)
    assert trail.set_aside_count(KEY) == 1


def test_with_no_set_aside_folder_the_count_is_zero(app: AppFolder) -> None:
    trail = TrailFiles(app)
    assert trail.set_aside_count(KEY) == 0
    trail.write_pending(KEY, pending())
    assert (trail.set_aside_count(KEY), trail.set_aside_holds(KEY, CID)) == (0, False)
