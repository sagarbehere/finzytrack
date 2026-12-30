"""Helpers other test modules use, moved out of `tests.platform.test_app_files_windows_fake` (S1063): a test module
never imports another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import ctypes
import struct
from typing import Any

from tests.platform.fake_win32 import windows_files

FOLDER, TEMP_HANDLE, FLUSH_HANDLE = 7, 9, 8


DELETE, GENERIC_READ, GENERIC_WRITE, SYNCHRONIZE = 0x00010000, 0x80000000, 0x40000000, 0x00100000


FILE_OPEN, FILE_CREATE = 1, 2


FILE_DIRECTORY_FILE, FILE_WRITE_THROUGH, FILE_NON_DIRECTORY_FILE = 0x1, 0x2, 0x40


FILE_OPEN_REPARSE_POINT, FILE_SYNCHRONOUS_IO_NONALERT = 0x00200000, 0x20


FILE_SHARE_ALL = 0x7


RENAME_INFO, DISPOSITION, DISPOSITION_EX = 10, 13, 64


STATUS_INVALID_PARAMETER = 0xC000000D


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
