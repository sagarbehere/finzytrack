"""The Windows bindings the activity trail added to `windows_files` (S0246, BL-0407), over a fake NT API on every OS:
the flags each call passes (as `test_app_files_windows_fake.py` holds the registry's), the directory listing's walk of
`FILE_FULL_DIR_INFO` entries, and the held app folder's identity check. The calls' real answers run on the Windows
runner (`test_trail_windows.py`, ADR-0060).
"""

from __future__ import annotations

import ctypes
import errno
import struct
import sys
from pathlib import Path
from typing import Any

import pytest

from app.platform.adapters.app_folder import AppFolder
from app.platform.engine import AppFolderChangedError
from tests.platform.app_files_windows_fake_support import (
    DELETE,
    FILE_CREATE,
    FILE_DIRECTORY_FILE,
    FILE_NON_DIRECTORY_FILE,
    FILE_OPEN,
    FILE_OPEN_REPARSE_POINT,
    FILE_SHARE_ALL,
    FOLDER,
    GENERIC_READ,
    RENAME_INFO,
    TEMP_HANDLE,
    FakeNt,
)
from tests.platform.fake_win32 import windows_files

pytestmark = pytest.mark.inv("INV-13")

FILE_SHARE_READ, FILE_SHARE_READ_WRITE = 0x1, 0x3
FILE_LIST_DIRECTORY, FILE_ADD_FILE = 0x1, 0x2
FULL_DIR, FULL_DIR_RESTART = 14, 15
ERROR_NO_MORE_FILES, ERROR_ACCESS_DENIED = 18, 5
NAME = "0193a8f0-0000-7abc-8def-000000000001.pending.json"


def test_the_records_temporary_is_made_new_sharing_reading_only() -> None:
    nt = FakeNt()
    assert windows_files().create_new(nt, NAME + ".part", dir_fd=FOLDER, share=FILE_SHARE_READ) == TEMP_HANDLE
    [(root, name, access, share, disposition, options)] = nt.created
    assert (root, name, disposition, share) == (FOLDER, NAME + ".part", FILE_CREATE, FILE_SHARE_READ)
    assert options & FILE_OPEN_REPARSE_POINT
    assert options & FILE_NON_DIRECTORY_FILE
    assert access & DELETE


def test_the_exclusive_rename_does_not_replace_and_names_the_target_folder() -> None:
    nt = FakeNt()
    windows_files().rename_open(nt, TEMP_HANDLE, NAME, dir_fd=FOLDER + 100, replace=False)
    [(h, cls, raw)] = nt.set
    assert (h, cls) == (TEMP_HANDLE, RENAME_INFO)
    flags, root, length = struct.unpack_from("<I", raw, 0)[0], struct.unpack_from("<Q", raw, 8)[0], raw[16]
    assert flags == 0  # ReplaceIfExists off: any entry at the name refuses
    assert root == FOLDER + 100
    assert raw[20 : 20 + length].decode("utf-16-le") == NAME


def test_a_trail_folder_is_opened_as_itself_held_without_delete_sharing() -> None:
    nt = FakeNt()
    assert windows_files().open_dir(nt, FOLDER, "activity") == TEMP_HANDLE
    [(root, name, access, share, disposition, options)] = nt.created
    assert (root, name, disposition) == (FOLDER, "activity", FILE_OPEN)
    assert share == FILE_SHARE_READ_WRITE  # no deletion: neither it nor a folder above it can be renamed meanwhile
    assert options & FILE_DIRECTORY_FILE
    assert options & FILE_OPEN_REPARSE_POINT  # a junction opened as itself, refused by its caller
    assert access & FILE_LIST_DIRECTORY


def test_a_trail_folder_is_made_new_never_through_a_link_and_its_handle_closed() -> None:
    nt = FakeNt()
    windows_files().make_dir(nt, FOLDER, "local")
    [(root, name, _, _, disposition, options)] = nt.created
    assert (root, name, disposition) == (FOLDER, "local", FILE_CREATE)
    assert options & FILE_DIRECTORY_FILE
    assert options & FILE_OPEN_REPARSE_POINT
    assert nt.closed == [TEMP_HANDLE]


def test_an_entry_is_opened_as_itself_sharing_everything_folders_included() -> None:
    nt = FakeNt()
    windows_files().open_in(nt, FOLDER, NAME, GENERIC_READ)
    windows_files().open_in(nt, FOLDER, NAME, DELETE)
    for (root, name, access, share, disposition, options), want in zip(nt.created, (GENERIC_READ, DELETE), strict=True):
        assert (root, name, disposition, share) == (FOLDER, NAME, FILE_OPEN, FILE_SHARE_ALL)
        assert access & want
        assert options & FILE_OPEN_REPARSE_POINT
        assert not options & FILE_NON_DIRECTORY_FILE  # a folder at a record's name opens, to be judged damaged
        assert not options & FILE_DIRECTORY_FILE


def entry(name: str, last: bool) -> bytes:
    """One FILE_FULL_DIR_INFO (NextEntryOffset, FileIndex, four times, two sizes, attributes, FileNameLength, EaSize,
    FileName), padded to 8 bytes unless it is the last."""
    raw = name.encode("utf-16-le")
    body = struct.pack("<II4q2qIII", 0, 0, 0, 0, 0, 0, 0, 0, 0x80, len(raw), 0) + raw
    size = len(body) if last else (len(body) + 7) // 8 * 8
    return struct.pack("<I", 0 if last else size) + body[4:].ljust(size - 4, b"\0")


class FakeList:
    """`GetFileInformationByHandleEx` over a folder of `pages` (one buffer each), then `ERROR_NO_MORE_FILES`."""

    def __init__(self, pages: list[list[str]], *, fail: int = 0) -> None:
        self.pages = pages
        self.fail = fail
        self.classes: list[int] = []
        self.error = 0

    def GetInfo(self, h: int, cls: int, buf: Any, size: int) -> int:
        self.classes.append(cls)
        if self.fail:
            self.error = self.fail
            return 0
        at = len(self.classes) - 1
        if at >= len(self.pages):
            self.error = ERROR_NO_MORE_FILES
            return 0
        page = self.pages[at]
        raw = b"".join(entry(n, i == len(page) - 1) for i, n in enumerate(page))
        assert len(raw) <= size
        ctypes.memmove(buf, raw, len(raw))
        return 1


@pytest.fixture
def last_error(monkeypatch: pytest.MonkeyPatch) -> list[FakeList]:
    current: list[FakeList] = []
    monkeypatch.setattr(ctypes, "get_last_error", lambda: current[-1].error if current else 0, raising=False)
    monkeypatch.setattr(ctypes, "FormatError", lambda code=0: f"error {code}", raising=False)
    return current


def test_the_listing_walks_every_entry_of_every_page_from_the_start(last_error: list[FakeList]) -> None:
    fake = FakeList([[".", "..", NAME, "a"], ["b", "é-ü"], ["c"]])
    last_error.append(fake)
    assert windows_files().list_names(fake, FOLDER) == [NAME, "a", "b", "é-ü", "c"]
    assert fake.classes == [FULL_DIR_RESTART, FULL_DIR, FULL_DIR, FULL_DIR]  # from the start, then onwards


def test_a_listing_that_fails_raises_never_a_shorter_list(last_error: list[FakeList]) -> None:
    fake = FakeList([[NAME]], fail=ERROR_ACCESS_DENIED)
    last_error.append(fake)
    with pytest.raises(OSError, match="list"):
        windows_files().list_names(fake, FOLDER)


class FakeHold:
    """The app folder's open, attributes and identity as `hold` reads them."""

    def __init__(self, *, now: tuple[int, int, int | None], folder: bool = True, open_fails: bool = False) -> None:
        self.now = now
        self.folder = folder
        self.open_fails = open_fails
        self.closed: list[int] = []
        self.shares: list[int] = []

    def open(self, api: object, path: Path, access: int, share: int, *_: Any) -> int:
        self.shares.append(share)
        if self.open_fails:
            raise FileNotFoundError(errno.ENOENT, "gone", str(path))
        return FOLDER

    def attributes(self, api: object, h: int) -> int:
        return 0x10 if self.folder else 0x80

    def identity(self, api: object, h: int) -> tuple[int, int, int | None]:
        return self.now

    def CloseHandle(self, h: int) -> int:
        self.closed.append(h)
        return 1


START = (1, 2, 3)


@pytest.mark.parametrize(
    ("hold", "want"),
    [
        (FakeHold(now=START), None),
        (FakeHold(now=(1, 2, 4)), errno.ESTALE),
        (FakeHold(now=(1, 9, 3)), errno.ESTALE),
        (FakeHold(now=(5, 2, 3)), errno.ESTALE),
        (FakeHold(now=START, folder=False), errno.ENOTDIR),
        (FakeHold(now=START, open_fails=True), errno.ENOENT),
    ],
)
def test_must_not_pass_the_held_handle_is_the_starts_folder_or_refused_and_closed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, hold: FakeHold, want: int | None
) -> None:
    wf = windows_files()
    monkeypatch.setattr(wf, "_open", hold.open)
    monkeypatch.setattr(wf, "_attributes", hold.attributes)
    monkeypatch.setattr(wf, "identity", hold.identity)
    app = AppFolder(tmp_path, *START)
    if want is None:
        assert wf.hold(hold, app) == FOLDER
        assert hold.closed == []  # the caller closes it
        assert hold.shares == [FILE_SHARE_READ_WRITE]  # no deletion: nobody removes, renames or replaces it meanwhile
        return
    with pytest.raises(AppFolderChangedError) as caught:
        wf.hold(hold, app)
    assert caught.value.errno == want
    assert hold.closed == ([] if hold.open_fails else [FOLDER])


def test_the_trails_calls_bind_the_exclusive_rename_and_the_read_sharing_temporary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`trail_files.real_win_calls` over the fake NT API: the record's temporary shares reading only and is renamed
    without `ReplaceIfExists`; the set-aside's move opens the entry itself with delete access."""
    from app.platform.adapters import trail_files

    wf = windows_files()
    nt = FakeNt()
    monkeypatch.setattr(wf, "Api", lambda: nt)
    monkeypatch.setattr(sys, "platform", "win32")
    try:
        calls = trail_files.real_win_calls()
    finally:
        monkeypatch.setattr(sys, "platform", "darwin")
    h = calls.create_new(FOLDER, NAME + ".part")
    calls.rename(h, NAME, FOLDER)
    calls.open_delete(FOLDER, NAME)
    calls.open_read(FOLDER, NAME)
    calls.reopen_for_flush(FOLDER)
    (_, _, _, share, disposition, _), (_, _, delete, *_), (_, _, read, *_), (root, _, add, *_) = nt.created
    assert root == FOLDER
    assert add & FILE_ADD_FILE  # a folder's flush needs a handle opened for adding a file (probed, S0126)
    assert (share, disposition) == (FILE_SHARE_READ, FILE_CREATE)
    assert struct.unpack_from("<I", nt.set[0][2], 0)[0] == 0  # never replaces
    assert delete & DELETE
    assert read & GENERIC_READ
