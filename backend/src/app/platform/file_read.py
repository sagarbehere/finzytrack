"""The one read-by-path port (shared-layer §4.3; A-import B.3 "Reading a file by path", T6; BL-0498 part 4; ADR-0040;
S1500): every operation that reads a file the caller names (Import's statements now, Transactions' attachments later)
reads it here.

**The policy** (refuse first, before the file is opened where that can be told), one word per refusal
(`FileUnreadable.why`, the wire's `FILE_UNREADABLE {why}`):
- `not_local` (Windows only, from the path's text before any system call; S1500 security red team RS-2): a network
  or device path (one that starts with two separators, `\\\\` or `//`: a share, `\\\\?\\`, `\\\\.\\`; merely
  looking at a share sends the user's credentials to its host), an alternate data stream (a `:` after the drive's
  own) or a reserved device name (`CON`, `NUL`, `COM1`, ... with any extension). A mapped drive letter is a drive;
- `not_absolute`: the path is not absolute (a relative path would be read against the sidecar's own folder);
- `extension`: its name does not end in one of the operation's extensions (compared in any case), checked first, and
  checked again on a link's final target before it is opened (RS-4; a hard link is not told apart from its file);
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

**The operation's head check** (`head`; S1500 security red team RS-1; owner, 2026-12-16: "Sniff + state the cost
(Recommended)"): the operation's own check of the file's first bytes (the OFX reader's `check_head`), run on the open
file before the hash pass, so a file that is not of its type is refused at once, whatever its size, with the
operation's own refusal; the reader then reads from the file's start.

**What it gives:** the open file (`ReadFile.file`, at its start), its own name (never its path: what an answer may
show, INV-23), its size and the sha256 of its bytes, hashed in one streamed pass before the reader reads (O(f) time,
O(1) memory in the port; no size cap, owner, T6-T8, IC16). What the reader then holds is the reader's own cost (the
OFX reader holds the file whole, about 30 to 40 times its size: its docstring, "Bounds"). Nothing is written beside the
file, and the file is never echoed back raw: the operation answers only what its reader parsed (§4.3).

Stated limits: on Windows a folder on the way that is a link to a share is followed like any parent folder link (it is
the user's own way to a folder, as a mapped drive is): the first look at the name goes through it before any link text
is checked (verifier V4-3); a hard link is not told apart from its file (the extension rule and `link_out` see links
by name); the hash pass is not cancelled by a stop (it runs only after the head check passed); the hash is of the
bytes as they stood at its pass; a writer that changes them between that pass and the reader's and restores the size
and modification time is not seen (an outside writer, beside its own file). On Windows `O_NOFOLLOW` and `O_NONBLOCK`
do not exist: the final open is of the resolved path, and a reparse point that is no link is followed as the system
follows it; with no `O_NONBLOCK`, nothing is reset after the open (Windows's `set_blocking` refuses a file, S1501).
The path input is offered on the desktop and on loopback only (ADR-0040; the sidecar serves nothing else today).
"""

from __future__ import annotations

import errno
import hashlib
import os
import stat
import sys
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import BinaryIO, Final, Literal

__all__ = ["CHUNK", "FileUnreadable", "FileWhy", "ReadFile", "read_by_path"]

type FileWhy = Literal[
    "not_local", "not_absolute", "missing", "not_a_file", "link_out", "extension", "unreadable", "changed"
]

CHUNK: Final = 1 << 20
_MISSING: Final = frozenset({errno.ENOENT, errno.ENOTDIR, errno.ELOOP})
_LINKS: Final = 63
"""The most links in a chain that Windows follows (its reparse-point limit)."""
# Windows's reserved device names: a file name whose stem (before its first dot, trailing spaces dropped) is one of
# these names the device, whatever its extension and folder (the superscript digits count as digits there).
_DEVICES: Final = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        "CONIN$",
        "CONOUT$",
        "COM0",
        "COM1",
        "COM2",
        "COM3",
        "COM4",
        "COM5",
        "COM6",
        "COM7",
        "COM8",
        "COM9",
        "COM¹",
        "COM²",
        "COM³",
        "LPT0",
        "LPT1",
        "LPT2",
        "LPT3",
        "LPT4",
        "LPT5",
        "LPT6",
        "LPT7",
        "LPT8",
        "LPT9",
        "LPT¹",
        "LPT²",
        "LPT³",
    }
)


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


def _windows() -> bool:
    return sys.platform == "win32"


def _not_local(path: str) -> bool:
    """Whether a Windows path is a network or device path, an alternate data stream or a reserved device name (the
    module's docstring, `not_local`): from its text alone."""
    if path[:2].replace("/", "\\") == "\\\\" or path.startswith("\\??\\"):  # and the NT object prefix
        return True
    drive = 2 if len(path) >= 2 and path[1] == ":" else 0
    if ":" in path[drive:]:
        return True
    name = path.replace("/", "\\").rsplit("\\", 1)[-1]
    return name.split(".", 1)[0].rstrip(" ").upper() in _DEVICES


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
    if _windows():
        _local_links(path)  # before the resolve, which opens the target (verifier Q-1)
    try:
        target = os.path.realpath(path, strict=True)
        same = os.path.samestat(os.stat(os.path.dirname(path)), os.stat(os.path.dirname(target)))
    except OSError as e:
        raise FileUnreadable("missing" if e.errno in _MISSING else "unreadable") from None
    if not same:
        raise FileUnreadable("link_out")
    return target


def _local_links(path: str) -> None:
    """Windows: the text of each link of the name's own chain, put to `not_local` before anything resolves it, so a
    link of that chain to a share is refused without contacting its host (verifier Q-1). A drive path written with the
    long-path prefix (as the system may store a link's text) is a drive path. Stops at the first name that is no link;
    a chain of 63 links or more (about what Windows follows, its count taking parent folders too) is refused
    `link_out`, never handed on (verifier V4-2, V5-1); a cycle of links is refused so too (on POSIX the resolve answers
    `missing`; BL-1507). A folder
    on the way that is a link to a share is not seen here (the module's stated limits)."""
    current = path
    for _ in range(_LINKS):
        try:
            if not stat.S_ISLNK(os.lstat(current).st_mode):
                return
            text = os.readlink(current)
        except (OSError, ValueError):
            return  # the resolve that follows says why
        if text[:4] in ("\\\\?\\", "\\??\\") and text[5:6] == ":":
            text = text[4:]
        if _not_local(text):
            raise FileUnreadable("not_local")
        current = os.path.join(os.path.dirname(current), text)
    raise FileUnreadable("link_out")  # 63 links or more (or a cycle): about as many as the system follows


def _look(target: str) -> os.stat_result:
    """What `target` (no final link: `_target`'s) is, before it is opened."""
    try:
        return os.stat(target)
    except ValueError:
        raise FileUnreadable("missing") from None
    except OSError as e:
        raise FileUnreadable("missing" if e.errno in _MISSING else "unreadable") from None


@contextmanager
def read_by_path(
    path: str, extensions: frozenset[str], *, head: Callable[[BinaryIO], None] | None = None
) -> Generator[ReadFile]:
    """The file `path` names, open for reading at its start, while the `with` body runs; raises `FileUnreadable`
    (the module's docstring), `changed` at the end of the body when the file changed meanwhile. `head`, the
    operation's check of the file's first bytes, runs before the hash pass; what it raises goes to the caller."""
    if _windows() and _not_local(path):
        raise FileUnreadable("not_local")  # before any system call (RS-2)
    if not os.path.isabs(path):
        raise FileUnreadable("not_absolute")
    name = os.path.basename(path)
    if not _of_type(name, extensions):
        raise FileUnreadable("extension")
    target = _target(path)
    if target != path and not _of_type(os.path.basename(target), extensions):
        raise FileUnreadable("extension")  # a link's final target, before it is opened (RS-4)
    if not stat.S_ISREG(_look(target).st_mode):
        raise FileUnreadable("not_a_file")  # before it is opened (V-5)
    flags, nonblocking = _open_flags()
    try:
        fd = os.open(target, flags)
    except ValueError:
        raise FileUnreadable("missing") from None
    except OSError as e:
        if e.errno == errno.ELOOP:  # a link put in its place since the look: not followed
            raise FileUnreadable("link_out") from None
        raise FileUnreadable("missing" if e.errno in _MISSING else "unreadable") from None
    opened = False
    try:
        before = _regular(fd, nonblocking)
        raw = os.fdopen(fd, "rb", buffering=0)
        opened = True
    finally:
        if not opened:
            os.close(fd)
    with raw:
        if head is not None:
            try:
                head(raw)  # a file not of the operation's type is refused here, at once (RS-1)
                raw.seek(0)
            except OSError:
                raise FileUnreadable("unreadable") from None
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


def _of_type(name: str, extensions: frozenset[str]) -> bool:
    return os.path.splitext(name)[1].lower() in extensions


def _open_flags() -> tuple[int, bool]:
    """The final open's flags, and whether they hold `O_NONBLOCK`. POSIX: read only, no final link followed, and a
    FIFO never holds the open. Windows has neither of those flags (`O_BINARY`: no newline translation), and its
    `set_blocking` serves pipes only, refusing a file (S1501): so nothing is to be reset there."""
    if sys.platform == "win32" or _windows():  # the platform test, for the type checker; the seam, for tests
        return os.O_RDONLY | getattr(os, "O_BINARY", 0), False
    return os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, True


def _regular(fd: int, nonblocking: bool) -> os.stat_result:
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode):
        raise FileUnreadable("not_a_file")
    if nonblocking:
        # O_NONBLOCK only kept a FIFO from holding the open; reset, as a file system may honour it on a file and a
        # read would then return short
        os.set_blocking(fd, True)
    return st
