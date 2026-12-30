"""Helpers other test modules use, moved out of `tests.platform.test_trail_windows_fake` (S1063): a test module never
imports another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import errno
import os
import stat
import sys
from pathlib import Path

import pytest

from tests.windows_pending import TRAIL_WINDOWS_MODEL

if sys.platform == "win32":  # POSIX calls only; the test modules that use it skip on Windows before importing it
    raise ImportError(TRAIL_WINDOWS_MODEL)

from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.trail_files import (
    FILE_ATTRIBUTE_DIRECTORY,
    FILE_ATTRIBUTE_REPARSE_POINT,
    WinCalls,
)

FILE_ATTRIBUTE_NORMAL = 0x80


class FakeWin:
    """A model of `WinCalls` over POSIX calls (`test_trail_windows_fake.py`'s docstring). `log` records each call with
    its name; `faults` raises the given error at the next call of that kind (and name, when one is given), once."""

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
