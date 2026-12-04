"""The app-level files' read and whole-file replace (`app.platform.adapters.app_files`; ARCHITECTURE.md §2.5: "App-level
files are written under one app-level lock with atomic replace"; S0182, BL-0337).

Written from the requirement, not the code: the registry is one small file in the app folder; a crash or a power loss
during a change must leave the old file or the new one, never a torn one, and a failure before the new file is in
place must leave the old bytes. Every write goes through the app folder's descriptor, only while it is still the folder
the start made durable (`AppFolder.open`, S0102), and never through a link at the file's or the temporary's name.

No fake file system exists for the sidecar's app folder (the engine's, with crash injection, is the engine's own and the
sidecar never imports the engine, ADR-0054), so the crash sweep wraps the writer's calls on a real temp folder and kills
the writer after each one: what is on disk then is what a process death at that point leaves. A power loss also
drops what was not synced; the order of the syncs is checked instead (the new file synced before the rename, the
folder after).
Every folder is the test's own (INV-24).

S0185 (BL-0340): the same tests run on Windows, where the replace goes through a handle on the app folder held without
delete sharing (`windows_files`) and the calls are the Windows ones (`real_calls()`); a test whose meaning differs
there says how. The Windows-only tests at the end use the runner's scratch volumes (`FT_TEST_VOLUMES`) and its
administrative share (`\\\\localhost\\C$`).
"""

from __future__ import annotations

import contextlib
import errno
import os
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from app.platform.adapters.app_files import (
    Calls,
    NotAFileError,
    ReplaceFailedError,
    read_app_file,
    real_calls,
    remove_app_file,
    replace_app_file,
    temp_name,
)
from app.platform.adapters.app_folder import AppFolder
from app.platform.engine import AppFolderChangedError
from tests.windows_pending import NO_FIFO, WINDOWS_ONLY

pytestmark = [pytest.mark.cap("CAP-WS-REGISTRY")]
windows_only = pytest.mark.skipif(sys.platform != "win32", reason=WINDOWS_ONLY)

NO_CLOSE_BEFORE_RENAME = (
    "on Windows the temporary is renamed through the handle that wrote it, so its close comes after the rename: "
    "test_on_windows_a_failed_close_after_the_rename_changes_nothing"
)
NAME = "workspaces.json"
REAL = real_calls()
OLD = b'{"old": true}\n'
NEW = b'{"new": true, "padding": "' + b"x" * 5000 + b'"}\n'


@pytest.fixture
def app(tmp_path: Path) -> AppFolder:
    folder = tmp_path / "app-local-data"
    folder.mkdir(mode=0o700)
    return AppFolder.of(folder)


class Crash(BaseException):
    """The writer's death: a BaseException, so no `except Exception` cleanup of the writer runs."""


def crashing(after: int, log: list[str]) -> tuple[Calls, Callable[[], int]]:
    """Calls that do the real work, logging each, and raise `Crash` once `after` of them have run."""
    count = 0

    def wrap(name: str, fn: Callable[..., object]) -> Callable[..., object]:
        def call(*args: object, **kwargs: object) -> object:
            nonlocal count
            if name != "close" and count >= after:  # a dead process's descriptors close anyway
                raise Crash
            if name != "close":  # counted whether it succeeds or raises (a missing leftover's removal raises)
                count += 1
                log.append(name)
            return fn(*args, **kwargs)

        return call

    calls = Calls(
        open=wrap("open", REAL.open),  # type: ignore[arg-type]
        write=wrap("write", REAL.write),  # type: ignore[arg-type]
        sync=wrap("sync", REAL.sync),  # type: ignore[arg-type]
        close=wrap("close", REAL.close),  # type: ignore[arg-type]
        rename=wrap("rename", REAL.rename),  # type: ignore[arg-type]
        unlink=wrap("unlink", REAL.unlink),  # type: ignore[arg-type]
    )
    return calls, lambda: count


def failing(at: str, nth: int = 1) -> Calls:
    """Calls whose `nth` call of kind `at` fails with EIO, as a full disk or a failing drive would."""
    seen = 0

    def fail(fn: Callable[..., object]) -> Callable[..., object]:
        def call(*args: object, **kwargs: object) -> object:
            nonlocal seen
            seen += 1
            if seen == nth:
                raise OSError(errno.EIO, "injected")
            return fn(*args, **kwargs)

        return call

    return replace(REAL, **{at: fail(getattr(REAL, at))})


# ---- read ----------------------------------------------------------------------------------------------------------


def test_a_missing_file_reads_as_none(app: AppFolder) -> None:
    assert read_app_file(app, NAME, 100) is None
    assert list(app.path.iterdir()) == []  # the read made nothing


def test_the_read_is_bounded(app: AppFolder) -> None:
    (app.path / NAME).write_bytes(b"0123456789")
    assert read_app_file(app, NAME, 4) == b"0123"
    assert read_app_file(app, NAME, 100) == b"0123456789"


def test_a_link_a_folder_or_a_fifo_at_the_name_is_not_a_file(app: AppFolder, tmp_path: Path) -> None:
    outside = tmp_path / "outside.json"
    outside.write_bytes(OLD)
    (app.path / NAME).symlink_to(outside)
    with pytest.raises(NotAFileError):
        read_app_file(app, NAME, 100)
    (app.path / NAME).unlink()
    (app.path / NAME).mkdir()
    with pytest.raises(NotAFileError):
        read_app_file(app, NAME, 100)
    (app.path / NAME).rmdir()
    if sys.platform == "win32":
        pytest.skip(NO_FIFO)
    os.mkfifo(app.path / NAME)
    with pytest.raises(NotAFileError):  # never waits for a writer
        read_app_file(app, NAME, 100)


# ---- replace -------------------------------------------------------------------------------------------------------


def test_replace_writes_a_private_file_and_leaves_no_temporary(app: AppFolder) -> None:
    replace_app_file(app, NAME, OLD)
    assert (app.path / NAME).read_bytes() == OLD
    if sys.platform != "win32":  # Windows: NO_MODE_BITS; the file has the app folder's inherited ACL
        assert (app.path / NAME).stat().st_mode & 0o777 == 0o600  # it holds the user's paths (INV-23)
    replace_app_file(app, NAME, NEW)
    assert (app.path / NAME).read_bytes() == NEW
    assert sorted(p.name for p in app.path.iterdir()) == [NAME]


def test_replace_never_writes_through_a_link_at_either_name(app: AppFolder, tmp_path: Path) -> None:
    outside = tmp_path / "outside.json"
    outside.write_bytes(OLD)
    (app.path / NAME).symlink_to(outside)  # the rename replaces the link itself
    (app.path / temp_name(NAME)).symlink_to(outside)  # a leftover temporary that is a link: removed, not followed
    replace_app_file(app, NAME, NEW)
    assert outside.read_bytes() == OLD
    assert not (app.path / NAME).is_symlink()
    assert (app.path / NAME).read_bytes() == NEW


def test_a_leftover_temporary_hard_linked_elsewhere_is_never_written(app: AppFolder, tmp_path: Path) -> None:
    outside = tmp_path / "outside.json"
    outside.write_bytes(OLD)
    os.link(outside, app.path / temp_name(NAME))
    replace_app_file(app, NAME, NEW)
    assert outside.read_bytes() == OLD
    assert (app.path / NAME).read_bytes() == NEW


def test_a_replaced_app_folder_gets_nothing(app: AppFolder, tmp_path: Path) -> None:
    app.path.rename(tmp_path / "moved")
    app.path.mkdir(mode=0o700)  # another folder at the start's path
    with pytest.raises(ReplaceFailedError) as caught:
        replace_app_file(app, NAME, NEW)
    assert not caught.value.replaced
    assert list(app.path.iterdir()) == []
    assert list((tmp_path / "moved").iterdir()) == []


def test_the_new_file_is_synced_before_the_rename_and_the_folder_after(app: AppFolder) -> None:
    log: list[str] = []
    calls, _ = crashing(10_000, log)
    replace_app_file(app, NAME, NEW, calls)
    assert "rename" in log
    at = log.index("rename")
    assert "sync" in log[:at]  # the new bytes reach the disk before their name does
    assert log[at + 1 :] == ["sync"]  # then the folder, so the rename itself survives a power loss
    assert log[at - 1] == "sync"  # nothing written to the temporary after its sync


@pytest.mark.parametrize("before", [None, OLD])
def test_a_crash_after_any_call_leaves_the_old_file_or_the_new_never_a_torn_one(
    app: AppFolder, before: bytes | None
) -> None:
    log: list[str] = []
    calls, _ = crashing(10_000, log)
    if before is not None:
        (app.path / NAME).write_bytes(before)
    replace_app_file(app, NAME, NEW, calls)
    total = len(log)
    assert total >= 6  # unlink, open, write, sync, rename, sync at least
    for after in range(total + 1):
        if before is None:
            (app.path / NAME).unlink(missing_ok=True)
        else:
            (app.path / NAME).write_bytes(before)
        crash_log: list[str] = []
        crash, _ = crashing(after, crash_log)
        with contextlib.suppress(Crash):
            replace_app_file(app, NAME, NEW, crash)
        now = read_app_file(app, NAME, 1 << 20)
        assert now in (before, NEW), f"crash after {after} calls ({crash_log}): {now!r}"
        if "rename" in crash_log:
            assert now == NEW
        else:
            assert now == before
        replace_app_file(app, NAME, NEW)  # the next write succeeds over whatever the crash left
        assert read_app_file(app, NAME, 1 << 20) == NEW
        assert sorted(p.name for p in app.path.iterdir()) == [NAME]


@pytest.mark.parametrize(
    ("at", "nth"), [("unlink", 1), ("open", 1), ("write", 1), ("sync", 1), ("close", 1), ("rename", 1)]
)
def test_a_failure_before_the_new_file_is_in_place_leaves_the_old_bytes_and_no_temporary(
    app: AppFolder, at: str, nth: int
) -> None:
    (app.path / NAME).write_bytes(OLD)
    if at == "unlink":  # the leftover's removal only fails when a leftover is there
        (app.path / temp_name(NAME)).write_bytes(b"left")
    if at == "close" and sys.platform == "win32":
        pytest.skip(NO_CLOSE_BEFORE_RENAME)
    with pytest.raises(ReplaceFailedError) as caught:
        replace_app_file(app, NAME, NEW, failing(at, nth))
    assert not caught.value.replaced
    assert caught.value.errno == errno.EIO
    assert (app.path / NAME).read_bytes() == OLD
    if at != "unlink":  # a temporary the writer could not remove before it began is left, never written
        assert sorted(p.name for p in app.path.iterdir()) == [NAME]


def test_a_failed_folder_sync_after_the_rename_says_the_new_file_is_in_place(app: AppFolder) -> None:
    (app.path / NAME).write_bytes(OLD)
    with pytest.raises(ReplaceFailedError) as caught:
        replace_app_file(app, NAME, NEW, failing("sync", 2))  # the first sync is the file's, the second the folder's
    assert caught.value.replaced  # visible now; whether it survives a power loss is not known
    assert (app.path / NAME).read_bytes() == NEW


def test_a_folder_at_the_name_refuses_the_replace_and_keeps_it(app: AppFolder) -> None:
    (app.path / NAME).mkdir()
    with pytest.raises(ReplaceFailedError) as caught:
        replace_app_file(app, NAME, NEW)
    assert not caught.value.replaced
    assert (app.path / NAME).is_dir()
    assert sorted(p.name for p in app.path.iterdir()) == [NAME]


def test_a_link_planted_at_the_temporary_after_its_removal_is_never_written_through(
    app: AppFolder, tmp_path: Path
) -> None:
    """Belt and braces under the leftover's removal: the temporary is made new (`O_EXCL | O_NOFOLLOW`; on Windows
    `FILE_CREATE` with `FILE_OPEN_REPARSE_POINT`), so a name that appears between the removal and the open refuses the
    replace instead of being written through."""
    outside = tmp_path / "outside.json"
    outside.write_bytes(OLD)
    (app.path / NAME).write_bytes(OLD)

    def unlink_then_plant(name: str, *, dir_fd: int) -> None:
        with contextlib.suppress(FileNotFoundError):
            REAL.unlink(name, dir_fd=dir_fd)
        if name == temp_name(NAME) and not (app.path / name).is_symlink():
            (app.path / name).symlink_to(outside)

    with pytest.raises(ReplaceFailedError) as caught:
        replace_app_file(app, NAME, NEW, replace(REAL, unlink=unlink_then_plant))
    assert not caught.value.replaced
    assert outside.read_bytes() == OLD
    assert (app.path / NAME).read_bytes() == OLD


# ---- Windows (S0185, BL-0340) ----------------------------------------------------------------------------------------


@windows_only
def test_on_windows_nobody_can_rename_or_remove_the_temporary_while_it_is_written(
    app: AppFolder, tmp_path: Path
) -> None:
    """The temporary is made sharing nothing and renamed through the handle that wrote and flushed it: between its
    flush and its rename no other open can swap it for a link or another file (a close and a reopen by name would
    leave that window)."""
    outside = tmp_path / "outside.json"
    outside.write_bytes(OLD)
    (app.path / NAME).write_bytes(OLD)
    tried: list[str] = []

    def sync_then_try(h: int) -> None:
        REAL.sync(h)
        if not tried:  # the temporary's flush, before its rename
            temp = app.path / temp_name(NAME)
            with pytest.raises(PermissionError):
                outside.replace(temp)
            tried.append("replace")
            with pytest.raises(PermissionError):
                temp.unlink()
            tried.append("unlink")

    replace_app_file(app, NAME, NEW, replace(REAL, sync=sync_then_try))
    assert tried == ["replace", "unlink"]
    assert (app.path / NAME).read_bytes() == NEW
    assert outside.read_bytes() == OLD
    assert sorted(p.name for p in app.path.iterdir()) == [NAME]


@windows_only
def test_on_windows_a_failed_close_after_the_rename_changes_nothing(app: AppFolder) -> None:
    """The temporary's handle is closed after the rename (it renamed it); its flush succeeded before, so a failed
    close changes nothing on disk and the replace completes."""
    (app.path / NAME).write_bytes(OLD)
    closes: list[int] = []

    def close_then_fail(h: int) -> None:
        REAL.close(h)  # the handle is gone either way: a failed close does not leave it open
        closes.append(h)
        if len(closes) == 1:
            raise OSError(errno.EIO, "injected")

    replace_app_file(app, NAME, NEW, replace(REAL, close=close_then_fail))
    assert len(closes) == 2  # the temporary's, then the folder's reopened handle
    assert (app.path / NAME).read_bytes() == NEW
    assert sorted(p.name for p in app.path.iterdir()) == [NAME]


@windows_only
def test_on_windows_the_app_folder_cannot_be_moved_while_the_replace_holds_it(app: AppFolder, tmp_path: Path) -> None:
    """The app folder is held without delete sharing for the whole replace, so the folder written in stays the one
    whose identity was checked: a move of the folder during the replace is refused."""
    (app.path / NAME).write_bytes(OLD)
    tried: list[bool] = []

    def write_then_move(h: int, data: bytes) -> int:
        if not tried:
            with pytest.raises(PermissionError):
                app.path.rename(tmp_path / "moved")
            tried.append(True)
        return REAL.write(h, data)

    replace_app_file(app, NAME, NEW, replace(REAL, write=write_then_move))
    assert tried == [True]
    assert (app.path / NAME).read_bytes() == NEW


def _volumes() -> list[Path]:
    """The scratch drives `ci.yml` formats on the runner (FAT32, exFAT, ReFS)."""
    return [Path(v) for v in os.environ.get("FT_TEST_VOLUMES", "").split(";") if v]


@windows_only
@pytest.mark.parametrize("kind", ["fat32", "exfat", "refs"])
def test_on_windows_the_replace_works_on_each_volume_kind_the_engine_writes(kind: str) -> None:
    """FAT32, exFAT and ReFS: the engine writes its journals in an app folder there with the same plain rename and
    folder flush (ADR-0069), so the registry's replace is supported there too (with the engine's stated limit)."""
    if sys.platform != "win32":  # the mark skips it; this statement lets pyright read the rest for Windows only
        raise pytest.skip.Exception(WINDOWS_ONLY)
    import ctypes
    import uuid

    def fs_of(drive: Path) -> str:
        name = ctypes.create_unicode_buffer(261)
        if not ctypes.windll.kernel32.GetVolumeInformationW(str(drive), None, 0, None, None, None, name, 261):
            return ""
        return name.value.lower()

    drives = [v for v in _volumes() if fs_of(v) == kind]
    if not drives:
        pytest.skip(f"no {kind} scratch drive (FT_TEST_VOLUMES)")
    folder = drives[0] / f"ft-app-{uuid.uuid4().hex}"
    folder.mkdir()
    app = AppFolder.of(folder)
    (folder / temp_name(NAME)).write_bytes(b"left")  # a crash's leftover
    replace_app_file(app, NAME, OLD)
    replace_app_file(app, NAME, NEW)
    assert read_app_file(app, NAME, 1 << 20) == NEW
    assert sorted(p.name for p in folder.iterdir()) == [NAME]
    with pytest.raises(ReplaceFailedError) as caught:
        replace_app_file(app, NAME, OLD, failing("rename"))
    assert not caught.value.replaced
    assert read_app_file(app, NAME, 1 << 20) == NEW


@windows_only
def test_on_windows_an_app_folder_on_a_network_share_is_refused_before_any_effect(tmp_path: Path) -> None:
    """Refuse first (IMP-0075): a share's server refuses a folder's flush (S0136), so the replace could not end
    truthfully there; it is refused before anything is made, the generic failure (`ENOTSUP`, nothing replaced)."""
    local = tmp_path / "app-local-data"
    local.mkdir()
    (local / NAME).write_bytes(OLD)
    unc = Path(f"\\\\localhost\\{str(local)[0]}$" + str(local)[2:])
    try:
        app = AppFolder.of(unc)
    except OSError as e:
        pytest.skip(f"the runner's administrative share is not reachable: {e}")
    with pytest.raises(ReplaceFailedError) as caught:
        replace_app_file(app, NAME, NEW)
    assert caught.value.errno == errno.ENOTSUP
    assert not caught.value.replaced
    assert sorted(p.name for p in local.iterdir()) == [NAME]
    assert (local / NAME).read_bytes() == OLD


# -- remove_app_file (S0232: the MCP run file; round 1, V-F6) ----------------------------------------------------------


def test_remove_takes_the_file_away_and_nothing_there_is_no_error(app: AppFolder) -> None:
    (app.path / "mcp.json").write_bytes(b"{}")
    remove_app_file(app, "mcp.json")
    assert not (app.path / "mcp.json").exists()
    remove_app_file(app, "mcp.json")  # nothing there: no error


@pytest.mark.skipif(
    sys.platform == "win32", reason="a symbolic link needs a privilege there (tests/windows_pending.py)"
)
def test_remove_takes_a_link_away_never_its_target(app: AppFolder, tmp_path: Path) -> None:
    target = tmp_path / "elsewhere.json"
    target.write_bytes(b"kept")
    (app.path / "mcp.json").symlink_to(target)
    remove_app_file(app, "mcp.json")
    assert not (app.path / "mcp.json").is_symlink()
    assert target.read_bytes() == b"kept"


def test_remove_refuses_a_folder_at_the_name(app: AppFolder) -> None:
    (app.path / "mcp.json").mkdir()
    with pytest.raises(OSError):  # noqa: PT011 (the system's own errno: EISDIR, EPERM or EACCES)
        remove_app_file(app, "mcp.json")
    assert (app.path / "mcp.json").is_dir()


def test_remove_in_an_app_folder_replaced_since_the_start_touches_nothing(app: AppFolder) -> None:
    (app.path / "mcp.json").write_bytes(b"{}")
    moved = app.path.with_name("moved")
    app.path.rename(moved)
    app.path.mkdir()
    (app.path / "mcp.json").write_bytes(b"other")
    with pytest.raises(AppFolderChangedError):
        remove_app_file(app, "mcp.json")
    assert (app.path / "mcp.json").read_bytes() == b"other"
    assert (moved / "mcp.json").exists()
