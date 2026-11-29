"""The open's read-only look at a workspace folder (ADR-0063 decision 1 step 2: "a cheap probe ... read the target
without writing it"; INV-29, INV-30; S0173). `app.workspaces.format.assess` judges what it saw.

It only looks: `stat` (links followed, as the open's load follows them) of the folder, of
`.finzytrack/workspace.json` and of the ledger root the manifest names, and one bounded read of the manifest (at most
`MAX_MANIFEST_BYTES + 1` bytes). It never creates, writes, renames or removes anything, and never makes a parent
folder (INV-30; "never an auto-created ledger", ADR-0019). The manifest is opened only when its `stat` said it is a
regular file, and is read only when the open file is still a regular file. **Limit:** a FIFO swapped in at that path
between the `stat` and the open (another program's act inside the workspace folder) makes the open wait for a writer,
so the boot stays `RECOVERING` (Quit still works).

"No such entry" and "a parent is not a folder" are `missing`; any other error the system answers is `unreadable`
with its error number. A folder on a drive that does not answer blocks the calling thread (the boot's own thread; the
boot then stays `RECOVERING`, a stated limit of S0173).
"""

from __future__ import annotations

import errno as errnos
import os
import stat
from pathlib import Path

from app.workspaces.format.assess import MAX_MANIFEST_BYTES, Look, WorkspaceProbe, read_bounded
from app.workspaces.format.manifest import MANIFEST_PATH, Inside, Manifest

MISSING = frozenset({errnos.ENOENT, errnos.ENOTDIR})


def look(path: Path) -> Look:
    try:
        st = path.stat()
    except OSError as e:
        return Look("missing") if e.errno in MISSING else Look("unreadable", e.errno)
    if stat.S_ISDIR(st.st_mode):
        return Look("folder")
    if stat.S_ISREG(st.st_mode):
        return Look("file")
    return Look("other")


def read_head(path: Path) -> tuple[Look, bytes | None]:
    """The manifest's first `MAX_MANIFEST_BYTES + 1` bytes, read-only; its look when it cannot be read."""
    try:
        with path.open("rb", buffering=0) as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                return Look("other"), None
            chunks: list[bytes] = []
            left = MAX_MANIFEST_BYTES + 1
            while left > 0:
                chunk = f.read(left)
                if not chunk:
                    break
                chunks.append(chunk)
                left -= len(chunk)
            return Look("file"), b"".join(chunks)
    except OSError as e:
        return (Look("missing") if e.errno in MISSING else Look("unreadable", e.errno)), None


def probe_workspace(folder: Path) -> WorkspaceProbe:
    """What is at `folder`, read-only (the module's docstring)."""
    at_folder = look(folder)
    if at_folder.seen != "folder":
        return WorkspaceProbe(at_folder)
    manifest_path = folder.joinpath(*MANIFEST_PATH.split("/"))
    at_manifest = look(manifest_path)
    if at_manifest.seen != "file":
        return WorkspaceProbe(at_folder, at_manifest, manifest_path=str(manifest_path))
    at_manifest, data = read_head(manifest_path)
    if data is None:
        return WorkspaceProbe(at_folder, at_manifest, manifest_path=str(manifest_path))
    read = read_bounded(data)
    if not isinstance(read, Manifest) or not isinstance(read.ledger, Inside):
        return WorkspaceProbe(at_folder, at_manifest, data, manifest_path=str(manifest_path))
    root = folder.joinpath(*str(read.ledger.root).split("/"))
    return WorkspaceProbe(at_folder, at_manifest, data, look(root), str(manifest_path), str(root))
