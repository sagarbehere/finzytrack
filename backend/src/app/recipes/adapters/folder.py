"""The dashboards folder port's adapter: the `.json` files of a workspace's `.finzytrack/dashboards/` (B-core B.10;
`app.recipes.usecases.store.Folder`; S2505, BC4).

**Which files** (refuse first): the entries directly in the folder whose name ends in `.json` (in any case), in
file-name order (case folded, then the name: lane/import's rule store's order). An entry that is not a regular file (a
link, even to a dashboard file: a dashboard of the workspace is a file of the workspace; a folder; a FIFO) is listed
as `not_a_file` and never followed or opened. A file is opened without following a link and without waiting
(`O_NOFOLLOW`, `O_NONBLOCK` where the system has them) and read only when its open handle is a regular file, so a link
or a FIFO put in its place after the listing is not read. A folder that is missing (a new workspace) or cannot be
listed holds no files.

**Bounds** (IMP-0146): at most `MAX_FILES` `.json` entries (`TooManyFiles` once one more is seen, before any file is
read); a file is read no further than `max_bytes` and one byte (`too_large`); a file the system refuses to open or read
is `unreadable`.

Stated limits (as lane/import's rule store): a dashboards folder that is itself a link is followed (it is the way to the
user's folder); a file changed during the read is read as it stood, once per call; on Windows, where `O_NOFOLLOW` does
not exist, a link put in a file's place between the listing and the open is followed.
"""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

from app.recipes.usecases.store import DASHBOARDS, MAX_FILES, FolderFile, TooManyFiles

__all__ = ["DashboardsFolder"]

_CHUNK = 1 << 16


class DashboardsFolder:
    """The folder of the workspace folder `workspace` (the module's docstring)."""

    def __init__(self, workspace: Path, max_bytes: int) -> None:
        self.folder = workspace.joinpath(*DASHBOARDS)
        self.max_bytes = max_bytes

    def files(self) -> tuple[FolderFile, ...]:
        entries: list[tuple[str, bool]] = []
        try:
            with os.scandir(self.folder) as found:
                for entry in found:
                    if not entry.name.lower().endswith(".json"):
                        continue
                    if len(entries) == MAX_FILES:
                        raise TooManyFiles
                    entries.append((entry.name, entry.is_file(follow_symlinks=False)))
        except OSError:
            return ()
        entries.sort(key=lambda e: (e[0].casefold(), e[0]))
        return tuple(self._read(name) if regular else FolderFile(name, None, "not_a_file") for name, regular in entries)

    def _read(self, name: str) -> FolderFile:
        try:
            fd = os.open(
                self.folder / name,
                os.O_RDONLY | os.O_BINARY if sys.platform == "win32" else os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
            )
        except OSError:
            # a link put in its place (ELOOP under O_NOFOLLOW) or a file the system will not open
            return FolderFile(name, None, "not_a_file" if (self.folder / name).is_symlink() else "unreadable")
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return FolderFile(name, None, "not_a_file")
            chunks: list[bytes] = []
            size = 0
            while size <= self.max_bytes:
                chunk = os.read(fd, min(_CHUNK, self.max_bytes + 1 - size))
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
            if size > self.max_bytes:
                return FolderFile(name, None, "too_large")
            return FolderFile(name, b"".join(chunks))
        except OSError:
            return FolderFile(name, None, "unreadable")
        finally:
            os.close(fd)
