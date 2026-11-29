"""What "touches nothing" means in a test (S0176, BL-0100): every path under a folder (the folder itself included),
its kind, each file's bytes, and each entry's modification time and mode. Two equal states mean nothing was made,
removed, renamed, written or had its mode changed there; a read (an access time) is not counted."""

from __future__ import annotations

import os
import stat
from pathlib import Path

type Entry = tuple[str, int, int, bytes | str | None]
"""(kind, mtime in ns, mode bits, the file's bytes or the link's target)."""


def tree_state(root: Path) -> dict[str, Entry]:
    out: dict[str, Entry] = {}
    for path in (root, *sorted(root.rglob("*"))):
        st = path.lstat()
        name = path.relative_to(root).as_posix()
        if stat.S_ISLNK(st.st_mode):
            out[name] = ("link", st.st_mtime_ns, stat.S_IMODE(st.st_mode), os.readlink(path))
        elif stat.S_ISDIR(st.st_mode):
            out[name] = ("folder", st.st_mtime_ns, stat.S_IMODE(st.st_mode), None)
        else:
            out[name] = ("file", st.st_mtime_ns, stat.S_IMODE(st.st_mode), path.read_bytes())
    return out
