"""The registry's replace on Windows over fakes, on every OS (S0185, BL-0340; `app.platform.adapters.app_files`,
`app.platform.adapters.windows_files`; the real calls run on the Windows runner, `test_app_files.py`).

Written from the brief's bytes and mechanism: every step through a handle on the app folder held without delete
sharing for the whole replace, only while it is the start's folder; a network share refused before any effect; the
temporary made new (`FILE_CREATE`, never through a link: `FILE_OPEN_REPARSE_POINT`), sharing nothing, renamed over the
name through its own handle (`ReplaceIfExists`, the folder's handle as the root), then the folder flushed; a failure
before the rename closes the temporary's handle before removing it, and leaves the old bytes.

Two levels: `app_files`' steps with `windows_files` replaced by `FakeWindowsFiles` and a recording `Calls`
(`sys.platform` read as `win32` for the call), and `windows_files`' own calls over a fake NT API (`FakeNt`), which
records the flags each call passes.
"""

from __future__ import annotations

import ctypes
import errno
import struct
import sys
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, override

import pytest

from app.platform import adapters
from app.platform.adapters.app_files import (
    Calls,
    NotAFileError,
    ReplaceFailedError,
    read_app_file,
    remove_app_file,
    replace_app_file,
)
from app.platform.adapters.app_folder import AppFolder
from app.platform.engine import AppFolderChangedError
from tests.platform.fake_win32 import windows_files

pytestmark = pytest.mark.cap("CAP-WS-REGISTRY")

NAME = "workspaces.json"
TEMP = NAME + ".part"
FOLDER, TEMP_HANDLE, FLUSH_HANDLE = 7, 9, 8
START = (1, 2, 3)
FILE_ADD_FILE = 0x0002


class FakeWindowsFiles:
    """`windows_files` as `app_files` uses it: the app folder held (or refused with `refuse`), on a share or not,
    and its reopen for the flush. `events` records every effect in order, and whether the folder was held then."""

    FILE_ADD_FILE = FILE_ADD_FILE

    class NotRegularError(OSError):
        pass

    def __init__(self, *, refuse: OSError | None = None, on_share: bool = False, reopen_fails: bool = False) -> None:
        self.refuse = refuse
        self.on_share = on_share
        self.reopen_fails = reopen_fails
        self.held = False
        self.events: list[tuple[str, bool]] = []

    @contextmanager
    def held_app_folder(self, app: AppFolder) -> Generator[tuple[object, int]]:
        if self.refuse is not None:
            raise self.refuse
        self.held = True
        try:
            yield object(), FOLDER
        finally:
            self.held = False

    def remote(self, api: object, h: int) -> bool:
        assert h == FOLDER
        return self.on_share

    def reopen_folder(self, api: object, h: int, access: int) -> int:
        self.events.append((f"reopen({h}, {access})", self.held))
        if self.reopen_fails:
            raise OSError(errno.EIO, "injected")
        return FLUSH_HANDLE

    def read_in(self, api: object, h: int, name: str, limit: int) -> bytes:
        self.events.append((f"read_in({h}, {name})", self.held))
        raise self.NotRegularError(errno.EINVAL, "not a regular file")

    def calls(self, fail: str | None = None) -> Calls:
        """Recording calls; `fail` names one (with its first argument, e.g. `sync(8)`) that raises `EIO`."""

        def record(label: str, result: object = None) -> None:
            self.events.append((label, self.held))
            if label == fail:
                raise OSError(errno.EIO, "injected")
            return None

        def open_(name: str, *, dir_fd: int) -> int:
            record(f"open({name}, {dir_fd})")
            return TEMP_HANDLE

        def write(h: int, data: bytes) -> int:
            record(f"write({h})")
            return len(data)

        def sync(h: int) -> None:
            record(f"sync({h})")

        def close(h: int) -> None:
            record(f"close({h})")

        def rename(h: int, name: str, *, dir_fd: int) -> None:
            record(f"rename({h}, {name}, {dir_fd})")

        def unlink(name: str, *, dir_fd: int) -> None:
            record(f"unlink({name}, {dir_fd})")

        return Calls(open_, write, sync, close, rename, unlink)


def as_on_windows(monkeypatch: pytest.MonkeyPatch, fake: FakeWindowsFiles, run: Callable[[], object]) -> object:
    """`run()` with `sys.platform` read as `win32` and `windows_files` replaced by `fake`."""
    monkeypatch.setitem(sys.modules, "app.platform.adapters.windows_files", fake)
    monkeypatch.setattr(adapters, "windows_files", fake, raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    try:
        return run()
    finally:
        monkeypatch.undo()


@pytest.fixture
def app(tmp_path: Path) -> AppFolder:
    return AppFolder(tmp_path, *START)


def labels(fake: FakeWindowsFiles) -> list[str]:
    return [label for label, _ in fake.events]


def test_the_steps_run_in_order_all_inside_the_held_folder(monkeypatch: pytest.MonkeyPatch, app: AppFolder) -> None:
    fake = FakeWindowsFiles()
    as_on_windows(monkeypatch, fake, lambda: replace_app_file(app, NAME, b"new", fake.calls()))
    assert labels(fake) == [
        f"unlink({TEMP}, {FOLDER})",  # a crash's leftover, as an entry
        f"open({TEMP}, {FOLDER})",  # made new
        f"write({TEMP_HANDLE})",
        f"sync({TEMP_HANDLE})",  # flushed before its rename
        f"rename({TEMP_HANDLE}, {NAME}, {FOLDER})",  # through the handle that wrote it
        f"close({TEMP_HANDLE})",
        f"reopen({FOLDER}, {FILE_ADD_FILE})",
        f"sync({FLUSH_HANDLE})",  # the folder flushed after the rename
        f"close({FLUSH_HANDLE})",
    ]
    assert all(held for _, held in fake.events), "a step ran outside the held app folder"


@pytest.mark.parametrize(
    "refuse",
    [
        AppFolderChangedError(errno.ESTALE, "the app folder was replaced"),
        AppFolderChangedError(errno.ENOENT, "the app folder is missing or cannot be read"),
    ],
)
def test_must_not_pass_another_or_a_missing_app_folder_gets_no_effect(
    monkeypatch: pytest.MonkeyPatch, app: AppFolder, refuse: OSError
) -> None:
    fake = FakeWindowsFiles(refuse=refuse)
    with pytest.raises(ReplaceFailedError) as caught:
        as_on_windows(monkeypatch, fake, lambda: replace_app_file(app, NAME, b"new", fake.calls()))
    assert caught.value.errno == refuse.errno
    assert not caught.value.replaced
    assert fake.events == []


def test_must_not_pass_an_app_folder_on_a_network_share_is_refused_before_any_effect(
    monkeypatch: pytest.MonkeyPatch, app: AppFolder
) -> None:
    local = FakeWindowsFiles()  # the control: the same replace on a local volume goes ahead
    as_on_windows(monkeypatch, local, lambda: replace_app_file(app, NAME, b"new", local.calls()))
    assert local.events
    fake = FakeWindowsFiles(on_share=True)
    with pytest.raises(ReplaceFailedError) as caught:
        as_on_windows(monkeypatch, fake, lambda: replace_app_file(app, NAME, b"new", fake.calls()))
    assert caught.value.errno == errno.ENOTSUP
    assert not caught.value.replaced
    assert fake.events == []


@pytest.mark.parametrize("fail", [f"write({TEMP_HANDLE})", f"sync({TEMP_HANDLE})", f"rename({TEMP_HANDLE}, {NAME}, 7)"])
def test_a_failure_before_the_rename_closes_the_temporary_then_removes_it(
    monkeypatch: pytest.MonkeyPatch, app: AppFolder, fail: str
) -> None:
    """The temporary shares nothing, so its removal by name must come after its handle's close."""
    fake = FakeWindowsFiles()
    with pytest.raises(ReplaceFailedError) as caught:
        as_on_windows(monkeypatch, fake, lambda: replace_app_file(app, NAME, b"new", fake.calls(fail)))
    assert not caught.value.replaced
    assert caught.value.errno == errno.EIO
    got = labels(fake)
    assert got[-2:] == [f"close({TEMP_HANDLE})", f"unlink({TEMP}, {FOLDER})"]
    assert got.index(fail) < len(got) - 2
    assert not any(label.startswith("reopen") for label in got)


def test_a_failed_create_removes_what_may_be_there_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch, app: AppFolder
) -> None:
    fake = FakeWindowsFiles()
    with pytest.raises(ReplaceFailedError) as caught:
        as_on_windows(monkeypatch, fake, lambda: replace_app_file(app, NAME, b"new", fake.calls(f"open({TEMP}, 7)")))
    assert not caught.value.replaced
    assert labels(fake) == [f"unlink({TEMP}, {FOLDER})", f"open({TEMP}, {FOLDER})", f"unlink({TEMP}, {FOLDER})"]


@pytest.mark.parametrize("where", ["reopen", "sync"])
def test_a_failed_folder_flush_after_the_rename_says_the_new_file_is_in_place(
    monkeypatch: pytest.MonkeyPatch, app: AppFolder, where: str
) -> None:
    fake = FakeWindowsFiles(reopen_fails=where == "reopen")
    calls = fake.calls(f"sync({FLUSH_HANDLE})" if where == "sync" else None)
    with pytest.raises(ReplaceFailedError) as caught:
        as_on_windows(monkeypatch, fake, lambda: replace_app_file(app, NAME, b"new", calls))
    assert caught.value.replaced
    assert f"rename({TEMP_HANDLE}, {NAME}, {FOLDER})" in labels(fake)


def test_V1_a_failed_folder_flush_still_closes_the_reopened_handle(
    monkeypatch: pytest.MonkeyPatch, app: AppFolder
) -> None:
    """Verifier V1 (S0185 round 1): every handle opened is closed, the folder's flush handle when its flush fails."""
    fake = FakeWindowsFiles()
    calls = fake.calls(f"sync({FLUSH_HANDLE})")
    with pytest.raises(ReplaceFailedError) as caught:
        as_on_windows(monkeypatch, fake, lambda: replace_app_file(app, NAME, b"new", calls))
    assert caught.value.replaced
    assert labels(fake)[-1] == f"close({FLUSH_HANDLE})"


def test_a_failed_close_after_the_rename_is_not_a_failure(monkeypatch: pytest.MonkeyPatch, app: AppFolder) -> None:
    fake = FakeWindowsFiles()
    as_on_windows(monkeypatch, fake, lambda: replace_app_file(app, NAME, b"new", fake.calls(f"close({TEMP_HANDLE})")))
    assert labels(fake)[-2:] == [f"sync({FLUSH_HANDLE})", f"close({FLUSH_HANDLE})"]


def test_the_read_goes_through_the_held_folder_and_a_non_file_is_not_a_file(
    monkeypatch: pytest.MonkeyPatch, app: AppFolder
) -> None:
    fake = FakeWindowsFiles()
    with pytest.raises(NotAFileError):
        as_on_windows(monkeypatch, fake, lambda: read_app_file(app, NAME, 100))
    assert fake.events == [(f"read_in({FOLDER}, {NAME})", True)]


def test_the_read_of_another_app_folder_is_refused(monkeypatch: pytest.MonkeyPatch, app: AppFolder) -> None:
    fake = FakeWindowsFiles(refuse=AppFolderChangedError(errno.ESTALE, "the app folder was replaced"))
    with pytest.raises(AppFolderChangedError):
        as_on_windows(monkeypatch, fake, lambda: read_app_file(app, NAME, 100))
    assert fake.events == []


# ---- windows_files' own calls over a fake NT API ---------------------------------------------------------------------

DELETE, GENERIC_READ, GENERIC_WRITE, SYNCHRONIZE = 0x00010000, 0x80000000, 0x40000000, 0x00100000
FILE_OPEN, FILE_CREATE = 1, 2
FILE_DIRECTORY_FILE, FILE_WRITE_THROUGH, FILE_NON_DIRECTORY_FILE = 0x1, 0x2, 0x40
FILE_OPEN_REPARSE_POINT, FILE_SYNCHRONOUS_IO_NONALERT = 0x00200000, 0x20
FILE_SHARE_ALL = 0x7
RENAME_INFO, DISPOSITION, DISPOSITION_EX = 10, 13, 64
STATUS_INVALID_PARAMETER = 0xC000000D
STATUS_OBJECT_NAME_COLLISION = 0xC0000035


class FakeNt:
    """The NT calls `windows_files` binds for the replace: each `NtCreateFile` recorded as (root, name, access,
    share, disposition, options), each `NtSetInformationFile` as (handle, class, bytes). `create_status` answers every
    create; `posix_delete` False answers the POSIX disposition as FAT32 does (`INVALID_PARAMETER`)."""

    def __init__(self, *, create_status: int = 0, posix_delete: bool = True, remote: bool = False) -> None:
        self.create_status = create_status
        self.posix_delete = posix_delete
        self.is_remote = remote
        self.created: list[tuple[int, str, int, int, int, int]] = []
        self.set: list[tuple[int, int, bytes]] = []
        self.closed: list[int] = []

    def NtCreateFile(self, ph: Any, access: int, poa: Any, *rest: Any) -> int:
        oa = poa._obj  # the structure behind `byref`
        us = windows_files().UNICODE_STRING.from_address(oa.ObjectName)
        name = ctypes.wstring_at(us.Buffer, us.Length // 2) if us.Length else ""
        _, _, _, share, disposition, options, _, _ = rest
        self.created.append((oa.RootDirectory, name, access, share, disposition, options))
        if self.create_status:
            return self.create_status
        ph._obj.value = TEMP_HANDLE
        return 0

    def NtSetInformationFile(self, h: int, io: Any, buf: Any, length: int, cls: int) -> int:
        raw = buf.raw[:length]
        self.set.append((h, cls, raw))
        if cls == DISPOSITION_EX and not self.posix_delete:
            return STATUS_INVALID_PARAMETER
        return 0

    def NtQueryVolumeInformationFile(self, h: int, io: Any, buf: Any, length: int, cls: int) -> int:
        ctypes.memmove(buf, struct.pack("<II", 7, 0x10 if self.is_remote else 0), 8)
        return 0

    def CloseHandle(self, h: int) -> int:
        self.closed.append(h)
        return 1


def test_the_temporary_is_made_new_never_through_a_link_sharing_nothing() -> None:
    nt = FakeNt()
    assert windows_files().create_new(nt, TEMP, dir_fd=FOLDER) == TEMP_HANDLE
    [(root, name, access, share, disposition, options)] = nt.created
    assert (root, name) == (FOLDER, TEMP)  # one name, relative to the held folder
    assert disposition == FILE_CREATE  # any entry at the name refuses: a link included
    assert options & FILE_OPEN_REPARSE_POINT
    assert options & FILE_NON_DIRECTORY_FILE
    assert options & FILE_WRITE_THROUGH
    assert share == 0  # no other open may swap or remove it while it is ours
    assert access & DELETE  # renamed through this handle
    assert access & GENERIC_WRITE


def test_an_existing_entry_at_the_temporarys_name_refuses_the_create() -> None:
    nt = FakeNt(create_status=STATUS_OBJECT_NAME_COLLISION)
    with pytest.raises(FileExistsError):
        windows_files().create_new(nt, TEMP, dir_fd=FOLDER)


def test_the_rename_replaces_the_name_with_the_folders_handle_as_its_root() -> None:
    nt = FakeNt()
    windows_files().rename_open(nt, TEMP_HANDLE, NAME, dir_fd=FOLDER)
    [(h, cls, raw)] = nt.set
    assert (h, cls) == (TEMP_HANDLE, RENAME_INFO)
    # Read back through an independent layout of FILE_RENAME_INFORMATION (ntifs.h, natural alignment on x64 and
    # ARM64; red team RT-F3, S0185), never the code's own pack format. 64-bit only: there is no 32-bit build.
    assert ctypes.sizeof(ctypes.c_void_p) == 8
    assert (_RenameInfo.Flags.offset, _RenameInfo.RootDirectory.offset) == (0, 8)
    assert (_RenameInfo.FileNameLength.offset, _RenameInfo.FileName.offset) == (16, 20)
    assert len(raw) >= ctypes.sizeof(_RenameInfo)  # the kernel's minimum Length (24)
    info = _RenameInfo.from_buffer_copy(raw[: ctypes.sizeof(_RenameInfo)])
    assert info.Flags == 1  # ReplaceIfExists (the BOOLEAN in the union's low byte)
    assert info.RootDirectory == FOLDER
    assert info.FileNameLength == len(NAME) * 2
    assert raw[20 : 20 + info.FileNameLength].decode("utf-16-le") == NAME


class _RenameInfo(ctypes.Structure):
    """FILE_RENAME_INFORMATION: union { BOOLEAN ReplaceIfExists; ULONG Flags; }, HANDLE RootDirectory, ULONG
    FileNameLength, WCHAR FileName[1]."""

    _fields_ = (
        ("Flags", ctypes.c_uint32),
        ("RootDirectory", ctypes.c_void_p),
        ("FileNameLength", ctypes.c_uint32),
        ("FileName", ctypes.c_uint16 * 1),
    )


@pytest.mark.parametrize("posix", [True, False])
def test_an_entry_is_removed_as_itself_with_posix_semantics_or_delete_on_close(posix: bool) -> None:
    nt = FakeNt(posix_delete=posix)
    windows_files().remove_entry(nt, TEMP, dir_fd=FOLDER)
    [(root, name, access, _, disposition, options)] = nt.created
    assert (root, name, disposition) == (FOLDER, TEMP, FILE_OPEN)
    assert options & FILE_OPEN_REPARSE_POINT  # a link removed as itself, never its target
    assert options & FILE_NON_DIRECTORY_FILE
    assert access & DELETE
    classes = [cls for _, cls, _ in nt.set]
    assert classes == ([DISPOSITION_EX] if posix else [DISPOSITION_EX, DISPOSITION])
    assert nt.closed == [TEMP_HANDLE]


def test_the_folder_is_reopened_relative_to_its_own_handle() -> None:
    nt = FakeNt()
    windows_files().reopen_folder(nt, FOLDER, FILE_ADD_FILE)
    [(root, name, access, _, disposition, options)] = nt.created
    assert (root, name, disposition) == (FOLDER, "", FILE_OPEN)
    assert access & FILE_ADD_FILE
    assert options & FILE_DIRECTORY_FILE


@pytest.mark.parametrize("remote", [True, False])
def test_remote_reads_the_volumes_remote_flag(remote: bool) -> None:
    assert windows_files().remote(FakeNt(remote=remote), FOLDER) is remote


def test_the_read_opens_the_entry_itself_sharing_everything() -> None:
    nt = FakeNt(create_status=0xC0000034)  # OBJECT_NAME_NOT_FOUND
    with pytest.raises(FileNotFoundError):
        windows_files().read_in(nt, FOLDER, NAME, 100)
    [(root, name, access, share, disposition, options)] = nt.created
    assert (root, name, disposition, share) == (FOLDER, NAME, FILE_OPEN, FILE_SHARE_ALL)
    assert options & FILE_OPEN_REPARSE_POINT
    assert access & GENERIC_READ


class _Folder:
    """`open_folder` and `identity` as `held_app_folder` uses them."""

    def __init__(self, identity: tuple[int, int, int | None]) -> None:
        self.identity_now = identity
        self.held = False

    @contextmanager
    def open_folder(self, path: Path) -> Generator[tuple[object, int]]:
        self.held = True
        try:
            yield object(), FOLDER
        finally:
            self.held = False

    def identity(self, api: object, h: int) -> tuple[int, int, int | None]:
        return self.identity_now


@pytest.mark.parametrize(
    ("now", "same"), [((1, 2, 3), True), ((1, 2, 4), False), ((1, 9, 3), False), ((5, 2, 3), False)]
)
def test_must_not_pass_the_held_folder_is_the_starts_or_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, now: tuple[int, int, int], same: bool
) -> None:
    wf = windows_files()
    folder = _Folder(now)
    monkeypatch.setattr(wf, "open_folder", folder.open_folder)
    monkeypatch.setattr(wf, "identity", folder.identity)
    app = AppFolder(tmp_path, *START)
    if same:
        with wf.held_app_folder(app) as (_, h):
            assert h == FOLDER
            assert folder.held
        return
    with pytest.raises(AppFolderChangedError) as caught, wf.held_app_folder(app):
        pytest.fail("a replaced app folder was handed out")
    assert caught.value.errno == errno.ESTALE
    assert not folder.held


# -- S1506: a subfolder of the app folder (the secrets, `secrets/<key>.env`) -------------------------------------------

SUB = 11
REPARSE = 0x400


class FakeSubfolderWindowsFiles(FakeWindowsFiles):
    """`FakeWindowsFiles` with the subfolder's calls: `open_dir` of `secrets` (missing until `make_dir`, or a reparse
    point with `link`), its attributes, flush, close and an entry's removal, each recorded."""

    FILE_ATTRIBUTE_REPARSE_POINT = REPARSE

    def __init__(self, *, exists: bool = True, link: bool = False, **kw: Any) -> None:
        super().__init__(**kw)
        self.exists = exists
        self.link = link

    def open_dir(self, api: object, h: int, name: str) -> int:
        self.events.append((f"open_dir({h}, {name})", self.held))
        if not self.exists:
            raise FileNotFoundError(errno.ENOENT, "missing")
        return SUB

    def make_dir(self, api: object, h: int, name: str) -> None:
        self.events.append((f"make_dir({h}, {name})", self.held))
        self.exists = True

    def attributes(self, api: object, h: int) -> int:
        return REPARSE if self.link else 0x10

    def flush(self, api: object, h: int) -> None:
        self.events.append((f"flush({h})", self.held))

    def close(self, api: object, h: int) -> None:
        self.events.append((f"close({h})", self.held))

    def remove_entry(self, api: object, name: str, *, dir_fd: int) -> None:
        self.events.append((f"remove({name}, {dir_fd})", self.held))


@pytest.mark.cap("CAP-WS-SECRETS")
def test_S1506_a_replace_in_a_new_subfolder_makes_it_then_writes_only_inside_it(
    monkeypatch: pytest.MonkeyPatch, app: AppFolder
) -> None:
    fake = FakeSubfolderWindowsFiles(exists=False)
    as_on_windows(monkeypatch, fake, lambda: replace_app_file(app, "k.env", b"x", fake.calls(), folder="secrets"))
    assert labels(fake) == [
        f"open_dir({FOLDER}, secrets)",
        f"make_dir({FOLDER}, secrets)",
        f"reopen({FOLDER}, {FILE_ADD_FILE})",
        f"flush({FLUSH_HANDLE})",
        f"close({FLUSH_HANDLE})",
        f"open_dir({FOLDER}, secrets)",
        f"unlink(k.env.part, {SUB})",
        f"open(k.env.part, {SUB})",
        f"write({TEMP_HANDLE})",
        f"sync({TEMP_HANDLE})",
        f"rename({TEMP_HANDLE}, k.env, {SUB})",
        f"close({TEMP_HANDLE})",
        f"reopen({SUB}, {FILE_ADD_FILE})",
        f"sync({FLUSH_HANDLE})",
        f"close({FLUSH_HANDLE})",
        f"close({SUB})",
    ]
    assert all(held for _, held in fake.events)


@pytest.mark.cap("CAP-WS-SECRETS")
def test_S1506_must_not_pass_a_link_at_the_subfolder_gets_no_effect(
    monkeypatch: pytest.MonkeyPatch, app: AppFolder
) -> None:
    fake = FakeSubfolderWindowsFiles(link=True)
    with pytest.raises(ReplaceFailedError) as e:
        as_on_windows(monkeypatch, fake, lambda: replace_app_file(app, "k.env", b"x", fake.calls(), folder="secrets"))
    assert e.value.replaced is False
    with pytest.raises(NotAFileError):
        as_on_windows(monkeypatch, fake, lambda: read_app_file(app, "k.env", 100, folder="secrets"))
    with pytest.raises(NotAFileError):
        as_on_windows(monkeypatch, fake, lambda: remove_app_file(app, "k.env", folder="secrets"))
    assert [label for label in labels(fake) if not label.startswith(("open_dir", "close"))] == []


@pytest.mark.cap("CAP-WS-SECRETS")
def test_S1506_a_missing_subfolder_reads_nothing_and_removes_nothing(
    monkeypatch: pytest.MonkeyPatch, app: AppFolder
) -> None:
    fake = FakeSubfolderWindowsFiles(exists=False)
    assert as_on_windows(monkeypatch, fake, lambda: read_app_file(app, "k.env", 100, folder="secrets")) is None
    assert as_on_windows(monkeypatch, fake, lambda: remove_app_file(app, "k.env", folder="secrets")) is False
    assert labels(fake) == [f"open_dir({FOLDER}, secrets)", f"open_dir({FOLDER}, secrets)"]


@pytest.mark.cap("CAP-WS-SECRETS")
def test_S1506_a_removal_in_the_subfolder_removes_the_entry_there(
    monkeypatch: pytest.MonkeyPatch, app: AppFolder
) -> None:
    fake = FakeSubfolderWindowsFiles()
    assert as_on_windows(monkeypatch, fake, lambda: remove_app_file(app, "k.env", folder="secrets")) is True
    assert labels(fake) == [f"open_dir({FOLDER}, secrets)", f"remove(k.env, {SUB})", f"close({SUB})"]


@pytest.mark.cap("CAP-WS-SECRETS")
def test_S1506_round_1_a_synced_removal_flushes_the_subfolder_after_it(
    monkeypatch: pytest.MonkeyPatch, app: AppFolder
) -> None:
    """F-5: Forget's removal is made durable on Windows too (the subfolder flushed after the entry is gone)."""
    fake = FakeSubfolderWindowsFiles()
    assert as_on_windows(monkeypatch, fake, lambda: remove_app_file(app, "k.env", folder="secrets", sync=True)) is True
    assert labels(fake) == [
        f"open_dir({FOLDER}, secrets)",
        f"remove(k.env, {SUB})",
        f"reopen({SUB}, {FILE_ADD_FILE})",
        f"flush({FLUSH_HANDLE})",
        f"close({FLUSH_HANDLE})",
        f"close({SUB})",
    ]


class FakeEmptySubfolderWindowsFiles(FakeSubfolderWindowsFiles):
    """A subfolder with nothing at the name: the removal finds nothing."""

    @override
    def remove_entry(self, api: object, name: str, *, dir_fd: int) -> None:
        self.events.append((f"remove({name}, {dir_fd})", self.held))
        raise FileNotFoundError(errno.ENOENT, "nothing there")


@pytest.mark.cap("CAP-WS-SECRETS")
def test_S1506_round_2_a_synced_removal_of_nothing_still_flushes(
    monkeypatch: pytest.MonkeyPatch, app: AppFolder
) -> None:
    """R2-3: the flush comes after the removal, also when nothing was there."""
    fake = FakeEmptySubfolderWindowsFiles()
    assert as_on_windows(monkeypatch, fake, lambda: remove_app_file(app, "k.env", folder="secrets", sync=True)) is False
    assert labels(fake) == [
        f"open_dir({FOLDER}, secrets)",
        f"remove(k.env, {SUB})",
        f"reopen({SUB}, {FILE_ADD_FILE})",
        f"flush({FLUSH_HANDLE})",
        f"close({FLUSH_HANDLE})",
        f"close({SUB})",
    ]


class FakeFailingSubfolderWindowsFiles(FakeSubfolderWindowsFiles):
    """A subfolder whose entry cannot be removed (a folder at the name, a refusal)."""

    @override
    def remove_entry(self, api: object, name: str, *, dir_fd: int) -> None:
        self.events.append((f"remove({name}, {dir_fd})", self.held))
        raise PermissionError(errno.EACCES, "a folder at the name")


@pytest.mark.cap("CAP-WS-SECRETS")
def test_S1506_round_3_a_failed_synced_removal_flushes_then_raises(
    monkeypatch: pytest.MonkeyPatch, app: AppFolder
) -> None:
    """V3-1 (the verifier's repro, adopted): a failed removal on Windows still flushes the folder, then raises."""
    fake = FakeFailingSubfolderWindowsFiles()
    with pytest.raises(PermissionError):
        as_on_windows(monkeypatch, fake, lambda: remove_app_file(app, "k.env", folder="secrets", sync=True))
    assert labels(fake) == [
        f"open_dir({FOLDER}, secrets)",
        f"remove(k.env, {SUB})",
        f"reopen({SUB}, {FILE_ADD_FILE})",
        f"flush({FLUSH_HANDLE})",
        f"close({FLUSH_HANDLE})",
        f"close({SUB})",
    ]
