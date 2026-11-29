"""The tests' "changes nothing" snapshot (`tests.tree_state`; S0176, S0186, BL-0343).

Written from the row: Windows refuses a read of a file while `LockFileEx` holds it, so a caller may name the files a
byte-range lock may hold (`held=`); such a file, on Windows, when its read is refused for that lock and nothing else,
stands by its size, identity, mtime and mode, recorded as such, never skipped. Must not pass: a file unreadable for
another reason, or locked but not named, still fails the snapshot; a named file that can be read keeps its bytes.
Every folder is the test's own (INV-24).
"""

from __future__ import annotations

import os
import sys
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import pytest

from tests.tree_state import Locked, tree_state
from tests.windows_pending import NO_MODE_BITS, WINDOWS_ONLY


def test_a_held_file_that_can_be_read_keeps_its_bytes(tmp_path: Path) -> None:
    (tmp_path / "locks").mkdir()
    (tmp_path / "locks" / "instance.lock").write_bytes(b"pid 1\n")
    (tmp_path / "other").write_bytes(b"x")
    state = tree_state(tmp_path, held={"locks/instance.lock"})
    assert state["locks/instance.lock"][0] == "file"
    assert state["locks/instance.lock"][3] == b"pid 1\n"
    assert state == tree_state(tmp_path)  # naming a readable file changes nothing in the snapshot


def test_must_not_pass_a_held_file_unreadable_for_another_reason_still_fails(tmp_path: Path) -> None:
    if sys.platform == "win32":  # a raise, which pyright follows (`os.geteuid` is POSIX only)
        raise pytest.skip.Exception(NO_MODE_BITS)
    if os.geteuid() == 0:  # pragma: no cover (root reads a mode-000 file)
        pytest.skip("root reads a file whatever its mode")
    target = tmp_path / "instance.lock"
    target.write_bytes(b"")
    target.chmod(0)
    try:
        with pytest.raises(PermissionError):
            tree_state(tmp_path, held={"instance.lock"})
    finally:
        target.chmod(0o600)


# ---- Windows: the byte-range lock itself -----------------------------------------------------------------------------


@contextmanager
def _windows_handle(path: Path, *, share: int) -> Generator[int]:
    """A handle on `path` opened for reading and writing with the share mode `share` (Windows only)."""
    if sys.platform != "win32":
        raise NotImplementedError
    from app.platform.adapters import windows_files

    api = windows_files.Api()
    h = api.CreateFileW(
        str(path),
        windows_files.GENERIC_READ | windows_files.GENERIC_WRITE,
        share,
        None,
        windows_files.OPEN_EXISTING,
        0,
        None,
    )
    assert h is not None
    assert h != windows_files.INVALID_HANDLE
    try:
        yield int(h)
    finally:
        api.CloseHandle(h)


@contextmanager
def _locked(path: Path) -> Generator[int]:
    """`path` held by `LockFileEx` over the whole file, as `windows_files.take_lock_now` holds the instance lock; the
    handle (its holder may still write through it)."""
    if sys.platform != "win32":
        raise NotImplementedError
    from app.platform.adapters import windows_files

    api = windows_files.Api()
    with _windows_handle(path, share=windows_files.FILE_SHARE_READ_WRITE) as h:
        flags = windows_files.LOCKFILE_EXCLUSIVE_LOCK | windows_files.LOCKFILE_FAIL_IMMEDIATELY
        whole = windows_files.WHOLE_FILE
        assert api.LockFileEx(h, flags, 0, whole, whole, windows_files.OVERLAPPED())
        yield h


@pytest.mark.skipif(sys.platform != "win32", reason=WINDOWS_ONLY)
def test_a_locked_held_file_is_recorded_as_locked_with_its_size_and_identity(tmp_path: Path) -> None:
    target = tmp_path / "instance.lock"
    target.write_bytes(b"abc")
    st = target.lstat()
    with _locked(target):
        with pytest.raises(PermissionError):
            target.read_bytes()  # the premise: Windows refuses the plain read
        kind, mtime, _mode, body = tree_state(tmp_path, held={"instance.lock"})["instance.lock"]
    assert kind == "locked file"
    assert mtime == st.st_mtime_ns
    assert body == Locked(size=3, dev=st.st_dev, ino=st.st_ino)


@pytest.mark.skipif(sys.platform != "win32", reason=WINDOWS_ONLY)
def test_a_change_to_a_locked_held_file_is_seen(tmp_path: Path) -> None:
    if sys.platform != "win32":
        raise NotImplementedError
    from app.platform.adapters import windows_files

    target = tmp_path / "instance.lock"
    target.write_bytes(b"")
    with _locked(target) as h:
        before = tree_state(tmp_path, held={"instance.lock"})
        os.utime(target, ns=(0, 0))  # its mtime alone
        assert tree_state(tmp_path, held={"instance.lock"}) != before
        before = tree_state(tmp_path, held={"instance.lock"})
        windows_files.write(windows_files.Api(), h, b"grown")  # its size, through the holder's own handle
        os.utime(target, ns=(0, 0))  # the same mtime, so only the size tells
        after = tree_state(tmp_path, held={"instance.lock"})
    assert after != before
    assert after["instance.lock"][3] == Locked(size=5, dev=target.lstat().st_dev, ino=target.lstat().st_ino)


@pytest.mark.skipif(sys.platform != "win32", reason=WINDOWS_ONLY)
def test_must_not_pass_a_locked_file_not_named_held_still_fails(tmp_path: Path) -> None:
    target = tmp_path / "instance.lock"
    target.write_bytes(b"")
    with _locked(target), pytest.raises(PermissionError):
        tree_state(tmp_path, held={"another.lock"})


@pytest.mark.skipif(sys.platform != "win32", reason=WINDOWS_ONLY)
def test_must_not_pass_a_held_file_another_program_opened_unshared_still_fails(tmp_path: Path) -> None:
    """A sharing violation (`ERROR_SHARING_VIOLATION`, Python's `PermissionError` too) is not the lock."""
    target = tmp_path / "instance.lock"
    target.write_bytes(b"")
    with _windows_handle(target, share=0), pytest.raises(PermissionError) as exc:
        tree_state(tmp_path, held={"instance.lock"})
    assert getattr(exc.value, "winerror", None) != 33  # never the lock's code
