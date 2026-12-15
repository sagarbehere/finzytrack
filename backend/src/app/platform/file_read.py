"""The one read-by-path port (shared-layer §4.3; A-import B.3 "Reading a file by path", T6; BL-0498 part 4; ADR-0040;
S1500): every operation that reads a file the caller names (Import's statements now, Transactions' attachments later)
reads it here.

**The policy** (refuse first, before the file is opened where that can be told), one word per refusal
(`FileUnreadable.why`, the wire's `FILE_UNREADABLE {why}`):
- `not_absolute`: the path is not absolute (a relative path would be read against the sidecar's own folder);
- `extension`: its name does not end in one of the operation's extensions (compared in any case), checked first;
- `missing`: nothing is there (a folder on the way missing, a dangling link, a name with a NUL);
- `link_out`: the name is a link whose final target is not in the same folder as the name (a chain of links is
  followed to its end; a link to a file in the very folder is read). The folders are compared by identity (device
  and inode), not by spelling, so a folder typed in another case on a file system that ignores case is the same
  folder (V-6). Links among the parent folders are followed (the user's own `Downloads` may be one): the rule is about
  the file, not the way to its folder;
- `not_a_file`: the target is not a regular file (a folder, a FIFO, a device): refused from its look, before it is
  opened (opening a FIFO, even without waiting, releases a writer blocked on it; V-5). One put in its place after the
  look is opened with `O_NONBLOCK`, so a FIFO never holds the read, and refused by its `fstat`;
- `unreadable`: the system refused to open or read it (a permission, an I/O error);
- `changed`: its size or modification time changed while it was read (an outside writer).

**What it gives:** the open file (`ReadFile.file`, at its start), its own name (never its path: what an answer may
show, INV-23), its size and the sha256 of its bytes, hashed in one streamed pass before the reader reads (O(f) time,
O(1) memory; no size cap, owner, T6-T8). Nothing is written beside the file, and the file is never echoed back raw:
the operation answers only what its reader parsed (§4.3).

Stated limits: the hash is of the bytes as they stood at its pass; a writer that changes them between that pass and the
reader's and restores the size and modification time is not seen (an outside writer, beside its own file). On Windows
`O_NOFOLLOW` and `O_NONBLOCK` do not exist: the final open is of the resolved path, and a reparse point that is no
link is followed as the system follows it. The path input is offered on the desktop and on loopback only (ADR-0040;
the sidecar serves nothing else today).
"""

from __future__ import annotations

import errno
import hashlib
import os
import stat
import sys
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import BinaryIO, Final, Literal

__all__ = ["CHUNK", "FileUnreadable", "FileWhy", "ReadFile", "read_by_path"]

type FileWhy = Literal["not_absolute", "missing", "not_a_file", "link_out", "extension", "unreadable", "changed"]

CHUNK: Final = 1 << 20
_MISSING: Final = frozenset({errno.ENOENT, errno.ENOTDIR, errno.ELOOP})


class FileUnreadable(Exception):
    """A path refused or a file that could not be read; `why` is one word (the module's docstring)."""

    def __init__(self, why: FileWhy) -> None:
        super().__init__(why)
        self.why: FileWhy = why


@dataclass(frozen=True, slots=True)
class ReadFile:
    file: BinaryIO
    name: str
    size: int
    sha256: str


def _target(path: str) -> str:
    """The file `path` names, its links followed only inside its folder (the module's docstring)."""
    try:
        st = os.lstat(path)
    except ValueError:  # a NUL in the name: no file can be there
        raise FileUnreadable("missing") from None
    except OSError as e:
        raise FileUnreadable("missing" if e.errno in _MISSING else "unreadable") from None
    if not stat.S_ISLNK(st.st_mode):
        return path
    try:
        target = os.path.realpath(path, strict=True)
        same = os.path.samestat(os.stat(os.path.dirname(path)), os.stat(os.path.dirname(target)))
    except OSError as e:
        raise FileUnreadable("missing" if e.errno in _MISSING else "unreadable") from None
    if not same:
        raise FileUnreadable("link_out")
    return target


def _look(target: str) -> os.stat_result:
    """What `target` (no final link: `_target`'s) is, before it is opened."""
    try:
        return os.stat(target)
    except ValueError:
        raise FileUnreadable("missing") from None
    except OSError as e:
        raise FileUnreadable("missing" if e.errno in _MISSING else "unreadable") from None


@contextmanager
def read_by_path(path: str, extensions: frozenset[str]) -> Generator[ReadFile]:
    """The file `path` names, open for reading at its start, while the `with` body runs; raises `FileUnreadable`
    (the module's docstring), `changed` at the end of the body when the file changed meanwhile."""
    if not os.path.isabs(path):
        raise FileUnreadable("not_absolute")
    name = os.path.basename(path)
    if os.path.splitext(name)[1].lower() not in extensions:
        raise FileUnreadable("extension")
    target = _target(path)
    if not stat.S_ISREG(_look(target).st_mode):
        raise FileUnreadable("not_a_file")  # before it is opened (V-5)
    try:
        # read only; no final link followed; a FIFO never holds the open (Windows has neither flag)
        fd = os.open(
            target,
            os.O_RDONLY | os.O_BINARY if sys.platform == "win32" else os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
        )
    except ValueError:
        raise FileUnreadable("missing") from None
    except OSError as e:
        if e.errno == errno.ELOOP:  # a link put in its place since the look: not followed
            raise FileUnreadable("link_out") from None
        raise FileUnreadable("missing" if e.errno in _MISSING else "unreadable") from None
    opened = False
    try:
        before = _regular(fd)
        raw = os.fdopen(fd, "rb", buffering=0)
        opened = True
    finally:
        if not opened:
            os.close(fd)
    with raw:
        digest = hashlib.sha256()
        try:
            while chunk := raw.read(CHUNK):
                digest.update(chunk)
            raw.seek(0)
        except OSError:
            raise FileUnreadable("unreadable") from None
        yield ReadFile(raw, name, before.st_size, digest.hexdigest())
        after = os.fstat(raw.fileno())
        if (after.st_size, after.st_mtime_ns) != (before.st_size, before.st_mtime_ns):
            raise FileUnreadable("changed")


def _regular(fd: int) -> os.stat_result:
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode):
        raise FileUnreadable("not_a_file")
    if hasattr(os, "set_blocking"):
        os.set_blocking(fd, True)  # O_NONBLOCK only kept a FIFO from holding the open
    return st
