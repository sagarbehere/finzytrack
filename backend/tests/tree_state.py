"""What "touches nothing" means in a test (S0176, BL-0100): every path under a folder (the folder itself included),
its kind, each file's bytes, and each entry's modification time and mode. Two equal states mean nothing was made,
removed, renamed, written or had its mode changed there (for a file recorded `Locked`: its size, identity, mtime and
mode; the lock keeps every other writer out); a read (an access time) is not counted.

**A file a lock holds, on Windows** (S0186, BL-0343): Windows refuses every read of a file another handle holds with
`LockFileEx` (the app-instance lock covers the whole file, so no part is left to read). A caller names the files a
lock may hold (`held`, relative names as the keys); such a file, on Windows, whose read is refused with
`ERROR_LOCK_VIOLATION` and nothing else, is recorded as `"locked file"` with its size and identity (`Locked`) in
place of its bytes, beside its mtime and mode. Everything else fails the snapshot as before: a file not named, any
other refusal (a sharing violation, access denied), any other OS. On macOS and Linux `flock` does not stop a read, so
a named file keeps its bytes there. A file read as bytes in one snapshot and as `Locked` in another compares unequal.
The engine's tests stand a locked file by its size on any `PermissionError` (`tests/test_copy_ops.py`, S0146); this
is the same approach, narrowed to named files and the lock's own code (EP-23; no engine import, ADR-0054).
Stated limit: no Windows test refuses a named file for access denied (an ACL deny); the code re-raises it, since
`_lock_refuses_read` accepts only `ERROR_LOCK_VIOLATION` (winerror 5 is not)."""

from __future__ import annotations

import os
import stat
import sys
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Final

ERROR_LOCK_VIOLATION: Final = 33
"""Win32's code for a read of a range another handle locked; Python's own read maps it to a bare `EACCES`, so the
code is read again through `windows_files.read_shared`."""


@dataclass(frozen=True, slots=True)
class Locked:
    """A file whose bytes a lock kept from the snapshot: what can still be read of it."""

    size: int
    dev: int
    ino: int


type Entry = tuple[str, int, int, bytes | str | Locked | None]
"""(kind, mtime in ns, mode bits, the file's bytes, the link's target, or `Locked`)."""


def tree_state(root: Path, *, held: Collection[str] = ()) -> dict[str, Entry]:
    out: dict[str, Entry] = {}
    for path in (root, *sorted(root.rglob("*"))):
        st = path.lstat()
        name = path.relative_to(root).as_posix()
        if stat.S_ISLNK(st.st_mode):
            out[name] = ("link", st.st_mtime_ns, stat.S_IMODE(st.st_mode), os.readlink(path))
        elif stat.S_ISDIR(st.st_mode):
            out[name] = ("folder", st.st_mtime_ns, stat.S_IMODE(st.st_mode), None)
        else:
            try:
                out[name] = ("file", st.st_mtime_ns, stat.S_IMODE(st.st_mode), path.read_bytes())
            except PermissionError:
                if name not in held or not _lock_refuses_read(path, st.st_size):
                    raise
                out[name] = (
                    "locked file",
                    st.st_mtime_ns,
                    stat.S_IMODE(st.st_mode),
                    Locked(st.st_size, st.st_dev, st.st_ino),
                )
    return out


def _lock_refuses_read(path: Path, size: int) -> bool:
    """Whether a read of `path` is refused for a byte-range lock and nothing else (Windows only; elsewhere False)."""
    if sys.platform != "win32":
        return False
    from app.platform.adapters import windows_files  # Windows only

    try:
        windows_files.read_shared(path, size + 1)
    except OSError as e:
        return e.winerror == ERROR_LOCK_VIOLATION
    return False  # readable now: the earlier refusal was something else, so it stands
