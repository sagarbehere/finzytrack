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
    replace_app_file,
    temp_name,
)
from app.platform.adapters.app_folder import AppFolder
from tests.windows_pending import REGISTRY_WRITE

pytestmark = [pytest.mark.cap("CAP-WS-REGISTRY")]
posix_only = pytest.mark.skipif(sys.platform == "win32", reason=REGISTRY_WRITE)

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


@posix_only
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
    if sys.platform != "win32":  # the test skips there; this line keeps the Windows type check
        os.mkfifo(app.path / NAME)
    with pytest.raises(NotAFileError):  # never waits for a writer
        read_app_file(app, NAME, 100)


# ---- replace -------------------------------------------------------------------------------------------------------


@posix_only
def test_replace_writes_a_private_file_and_leaves_no_temporary(app: AppFolder) -> None:
    replace_app_file(app, NAME, OLD)
    assert (app.path / NAME).read_bytes() == OLD
    assert (app.path / NAME).stat().st_mode & 0o777 == 0o600  # it holds the user's paths (INV-23)
    replace_app_file(app, NAME, NEW)
    assert (app.path / NAME).read_bytes() == NEW
    assert sorted(p.name for p in app.path.iterdir()) == [NAME]


@posix_only
def test_replace_never_writes_through_a_link_at_either_name(app: AppFolder, tmp_path: Path) -> None:
    outside = tmp_path / "outside.json"
    outside.write_bytes(OLD)
    (app.path / NAME).symlink_to(outside)  # the rename replaces the link itself
    (app.path / temp_name(NAME)).symlink_to(outside)  # a leftover temporary that is a link: removed, not followed
    replace_app_file(app, NAME, NEW)
    assert outside.read_bytes() == OLD
    assert not (app.path / NAME).is_symlink()
    assert (app.path / NAME).read_bytes() == NEW


@posix_only
def test_a_leftover_temporary_hard_linked_elsewhere_is_never_written(app: AppFolder, tmp_path: Path) -> None:
    outside = tmp_path / "outside.json"
    outside.write_bytes(OLD)
    os.link(outside, app.path / temp_name(NAME))
    replace_app_file(app, NAME, NEW)
    assert outside.read_bytes() == OLD
    assert (app.path / NAME).read_bytes() == NEW


@posix_only
def test_a_replaced_app_folder_gets_nothing(app: AppFolder, tmp_path: Path) -> None:
    app.path.rename(tmp_path / "moved")
    app.path.mkdir(mode=0o700)  # another folder at the start's path
    with pytest.raises(ReplaceFailedError) as caught:
        replace_app_file(app, NAME, NEW)
    assert not caught.value.replaced
    assert list(app.path.iterdir()) == []
    assert list((tmp_path / "moved").iterdir()) == []


@posix_only
def test_the_new_file_is_synced_before_the_rename_and_the_folder_after(app: AppFolder) -> None:
    log: list[str] = []
    calls, _ = crashing(10_000, log)
    replace_app_file(app, NAME, NEW, calls)
    assert "rename" in log
    at = log.index("rename")
    assert "sync" in log[:at]  # the new bytes reach the disk before their name does
    assert log[at + 1 :] == ["sync"]  # then the folder, so the rename itself survives a power loss
    assert log[at - 1] == "sync"  # nothing written to the temporary after its sync


@posix_only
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


@posix_only
@pytest.mark.parametrize(
    ("at", "nth"), [("unlink", 1), ("open", 1), ("write", 1), ("sync", 1), ("close", 1), ("rename", 1)]
)
def test_a_failure_before_the_new_file_is_in_place_leaves_the_old_bytes_and_no_temporary(
    app: AppFolder, at: str, nth: int
) -> None:
    (app.path / NAME).write_bytes(OLD)
    if at == "unlink":  # the leftover's removal only fails when a leftover is there
        (app.path / temp_name(NAME)).write_bytes(b"left")
    with pytest.raises(ReplaceFailedError) as caught:
        replace_app_file(app, NAME, NEW, failing(at, nth))
    assert not caught.value.replaced
    assert caught.value.errno == errno.EIO
    assert (app.path / NAME).read_bytes() == OLD
    if at != "unlink":  # a temporary the writer could not remove before it began is left, never written
        assert sorted(p.name for p in app.path.iterdir()) == [NAME]


@posix_only
def test_a_failed_folder_sync_after_the_rename_says_the_new_file_is_in_place(app: AppFolder) -> None:
    (app.path / NAME).write_bytes(OLD)
    with pytest.raises(ReplaceFailedError) as caught:
        replace_app_file(app, NAME, NEW, failing("sync", 2))  # the first sync is the file's, the second the folder's
    assert caught.value.replaced  # visible now; whether it survives a power loss is not known
    assert (app.path / NAME).read_bytes() == NEW


@posix_only
def test_a_folder_at_the_name_refuses_the_replace_and_keeps_it(app: AppFolder) -> None:
    (app.path / NAME).mkdir()
    with pytest.raises(ReplaceFailedError) as caught:
        replace_app_file(app, NAME, NEW)
    assert not caught.value.replaced
    assert (app.path / NAME).is_dir()
    assert sorted(p.name for p in app.path.iterdir()) == [NAME]


@posix_only
def test_a_link_planted_at_the_temporary_after_its_removal_is_never_written_through(
    app: AppFolder, tmp_path: Path
) -> None:
    """Belt and braces under the leftover's removal: the temporary is made new (`O_EXCL | O_NOFOLLOW`), so a name that
    appears between the removal and the open refuses the replace instead of being written through."""
    outside = tmp_path / "outside.json"
    outside.write_bytes(OLD)
    (app.path / NAME).write_bytes(OLD)

    def unlink_then_plant(name: str, *, dir_fd: int) -> None:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(name, dir_fd=dir_fd)
        if name == temp_name(NAME):
            os.symlink(outside, name, dir_fd=dir_fd)

    with pytest.raises(ReplaceFailedError) as caught:
        replace_app_file(app, NAME, NEW, replace(REAL, unlink=unlink_then_plant))
    assert not caught.value.replaced
    assert outside.read_bytes() == OLD
    assert (app.path / NAME).read_bytes() == OLD
