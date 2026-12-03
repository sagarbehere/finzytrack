"""Open a mirror file read-only and check that it is one (ADR-0015, ADR-0016; INV-05).

A read never writes the mirror and never creates a file. Before SQLite sees the file, its 100-byte header must be an
SQLite database in rollback-journal mode: the build writes that mode, and SQLite reading a WAL-mode file would
create `-wal` and `-shm` files beside it, even read-only. The connection is then opened with SQLite's `mode=ro` URI
(a missing file is an error, not a new empty database) and `query_only` is set before anything else runs. Last, the
mirror's own facts (`m_meta`) are read and checked, so no caller answers from a file that is not a finished mirror.

A file that cannot be opened, is not an SQLite database, still has a hot journal (its build was stopped) or has no
well-formed `m_meta` is an expected outcome (the OS may purge the cache, ADR-0015), so it comes back as
`MirrorUnavailable` (EP-13); the caller decides on a rebuild. So is SQLite running out of its heap while it opens
or reads (`out_of_memory`): its hard heap limit is process-wide (`query.QueryLimits`), so the queries running at the
same moment can use it up; that says nothing about the file, so the caller tries again later and never rebuilds.

**The pin** (`design/specs/mirror/publish.md` §7; S0087, BL-0113): a request resolves the workspace's `current.db`
once (`pin`: one `readlink`; a link at `mirror/` is not followed; on Windows one bounded read of the pointer file
`current.txt`, whose whole content is the generation's name, through a handle that shares deletion so the engine's
swap is never refused by it, and a junction at `mirror/` is a link too; S0130, BL-0206) and reads that generation's path
for its whole life (`Reader`, `QueryRunner` take it), so all its reads come from one generation, the one built under
that name: a name is never used twice (§3). A pinned file that is gone (the cleanup removed it, or the OS purged the
cache) is `cannot_open`: the route answers "try again" and the next request pins again. No `current.db`, or one that
does not name a generation of the folder, is `not_published`: the caller decides on a build.
"""

from __future__ import annotations

import os
import re
import sqlite3
import stat
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal, LiteralString

from app.mirror.model_map import tla_action

__all__ = [
    "GENERATION_NAME",
    "OUT_OF_MEMORY",
    "MirrorInfo",
    "MirrorUnavailable",
    "NotAMirrorError",
    "OpenMirror",
    "absolute",
    "generation_name",
    "generation_number",
    "mirror_dir",
    "open_mirror",
    "pin",
    "unavailable",
]

type UnavailableReason = Literal[
    "cannot_open",  # no file there, or the process may not read it
    "not_a_mirror",  # a file, but not an SQLite database in rollback mode, a stopped build, or no well-formed m_meta
    "out_of_memory",  # SQLite's process-wide heap was used up at that moment (by queries running at once): try again
    "not_published",  # no `current.db` naming a generation of the mirror folder (publish.md §7): a build is due
]

HEADER: Final = b"SQLite format 3\x00"
HEADER_BYTES: Final = 100
ROLLBACK: Final = 1  # header bytes 18 and 19, the file format's write and read versions: 1 rollback, 2 WAL

OUT_OF_MEMORY: Final = "SQLite's heap limit was reached (shared by every read of the process)"
TABLE_SQL: Final[LiteralString] = "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = ?"
MAX_META_ROWS: Final = 64  # the build writes nine keys (`rows.meta_rows`); a later build may add some, never this many
META_SQL: Final[LiteralString] = "SELECT key, value FROM m_meta LIMIT 65"  # MAX_META_ROWS + 1: one more says "too many"
META_KEYS: Final = (
    "surface_version",
    "ledger_version",
    "fingerprint",
    "export_version",
    "built_at",
    "build_complete",
    "engine_build",
    "as_of",
)  # publish.md §8; a file an older build left without the last two is not a mirror of this app: it is rebuilt
CURRENT: Final = "current.db"
POINTER: Final = "current.txt"
"""Windows' pointer file (S0130): its whole content is exactly one generation name, in ASCII."""
POINTER_LIMIT: Final = 64
FILE_ATTRIBUTE_REPARSE_POINT: Final = 0x400
GENERATION_NAME: Final = re.compile(r"gen-[1-9][0-9]{0,11}-[0-9a-f]{16}")  # publish.md §3: N has at most 12 digits
"""A generation's name: its file's name without `.db`. Unique to one generation, across sessions too (a number the
floor reset between sessions comes back with another hex part), so a page's cursor binds it (S0230,
`app.ops.paging`)."""
GENERATION: Final = re.compile(GENERATION_NAME.pattern + r"\.db")
SURFACE_VERSION: Final = re.compile(r"[0-9]{1,9}")  # ASCII digits only; `int()` would also take other scripts' digits
WORKSPACES: Final = "workspaces"
FOLDER: Final = "mirror"
"""The workspace's mirror folder is `<app cache>/workspaces/<key>/mirror/`: the engine's `ledger_engine.mirror.publish`
names it the same way (`WORKSPACES`, `FOLDER`); the sidecar never imports the engine (ADR-0054), so a real-engine test
holds the two equal (BL-0258, S0204: `tests/test_main.py`)."""
KEY: Final = re.compile(r"[A-Za-z0-9_-]{1,128}")
"""A key that names one folder and no other: no separator, no `.` or `..`, nothing a path could read otherwise (the
registry's keys are 16 lower-case hex digits; this is the mirror folder's own guard)."""


@dataclass(frozen=True, slots=True)
class MirrorUnavailable:
    """The mirror file could not be read. `detail` is SQLite's message or the missing fact, for the log."""

    reason: UnavailableReason
    detail: str


@dataclass(frozen=True, slots=True)
class MirrorInfo:
    """The mirror's `meta` (surface.toml `meta` note). `build_complete` is False in a build that left a table out
    (none does since S0086, BL-0120); a published generation is always complete (BL-0113)."""

    surface_version: int
    ledger_version: str
    fingerprint: str
    export_version: str
    built_at: str
    build_complete: bool
    engine_build: str
    as_of: str


@dataclass(frozen=True, slots=True)
class OpenMirror:
    """A read-only connection to a checked mirror file, and its `meta`. The caller closes `con`."""

    con: sqlite3.Connection
    info: MirrorInfo


class NotAMirrorError(Exception):
    """The file's contents are not a mirror's: raised by a check of the app's own reads, turned into
    `MirrorUnavailable("not_a_mirror")` at the edge of the read."""


def absolute(path: str) -> Path:
    """`path` as a `Path`; a relative path is a caller error (`ValueError`): a mirror lives in the app's cache dir."""
    p = Path(path)
    if not p.is_absolute():
        msg = f"a mirror path must be absolute, not {path!r}"
        raise ValueError(msg)
    return p


def file_uri(path: str) -> str:
    """The read-only URI of an absolute path. `as_uri` percent-encodes `?`, `#` and `%`, so a folder name can never
    add URI parameters such as `mode=rwc`."""
    return f"{absolute(path).as_uri()}?mode=ro"


def unavailable(error: sqlite3.Error) -> MirrorUnavailable | None:
    """The outcome for an SQLite error that says the file is not a readable mirror; None for any other error."""
    # The primary code (SQLITE_CANTOPEN covers its extended codes); an error Python raised itself has none.
    code = getattr(error, "sqlite_errorcode", -1) & 0xFF
    if code == sqlite3.SQLITE_CANTOPEN:
        return MirrorUnavailable("cannot_open", str(error))
    if code in (sqlite3.SQLITE_NOTADB, sqlite3.SQLITE_CORRUPT):
        return MirrorUnavailable("not_a_mirror", str(error))
    return None


def app_read_outcome(error: sqlite3.Error) -> MirrorUnavailable | None:
    """The outcome for an error of the app's own fixed SQL. On top of `unavailable`: SQLITE_ERROR means the file's
    tables are not the mirror's (a missing column), and SQLITE_READONLY, on a read, means SQLite found a hot journal
    it may not roll back (`mode=ro`): a build was stopped half-way."""
    if (outcome := unavailable(error)) is not None:
        return outcome
    code = getattr(error, "sqlite_errorcode", -1) & 0xFF
    if code in (sqlite3.SQLITE_ERROR, sqlite3.SQLITE_READONLY):
        return MirrorUnavailable("not_a_mirror", str(error))
    return None


def _check_header(path: Path) -> MirrorUnavailable | None:
    try:
        with path.open("rb") as f:
            header = f.read(HEADER_BYTES)
    except OSError as e:
        return MirrorUnavailable("cannot_open", e.strerror or type(e).__name__)
    if len(header) < HEADER_BYTES or not header.startswith(HEADER):
        return MirrorUnavailable("not_a_mirror", "the file is not an SQLite database")
    if header[18] != ROLLBACK or header[19] != ROLLBACK:
        return MirrorUnavailable("not_a_mirror", "the file is not in rollback-journal mode")
    return None


def mirror_dir(app_cache: Path | str, key: str) -> str:
    """The mirror folder of the workspace `key` under the app cache folder (absolute; a relative one, or a key that is
    not one plain folder name, is a caller error, `ValueError`)."""
    if not KEY.fullmatch(key):
        msg = f"{key!r} is not a workspace key"
        raise ValueError(msg)
    return str(absolute(str(app_cache)) / WORKSPACES / key / FOLDER)


@tla_action("R_Resolve", model="mirror-publish")
def pin(mirror_dir: str) -> str | MirrorUnavailable:
    """The path of the generation `current.db` names now, for one request to read all its life (the module's
    docstring). `mirror_dir` is the workspace's mirror folder (absolute; a relative one is a caller error,
    `ValueError`). A link at `mirror/` is not followed: no published mirror. `current.db` is read once.

    Limit: the sidecar only reads, so `mirror/` is looked at (`lstat`) and then `current.db` read by path; a link put
    at `mirror/` in between leads this one read elsewhere, where the open's header and `meta` checks still apply."""
    folder = absolute(mirror_dir)
    try:
        st = os.lstat(folder)
        if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT:
            return MirrorUnavailable("not_published", "a link stands at the mirror folder")
        target = _pointed(folder) if sys.platform == "win32" else os.readlink(folder / CURRENT)
    except OSError as e:
        return MirrorUnavailable("not_published", e.strerror or type(e).__name__)
    if not GENERATION.fullmatch(target):
        return MirrorUnavailable("not_published", "the mirror's current entry names no generation of the folder")
    return str(folder / target)


def _pointed(folder: Path) -> str:
    """Windows: the whole content of `current.txt` as ASCII, or "" when it is longer than any generation name or not
    ASCII (it then names no generation)."""
    if sys.platform != "win32":
        raise NotImplementedError  # the pointer is Windows' (publish.md §4 step 8)
    from app.platform.adapters import windows_files  # Windows only

    data = windows_files.read_shared(folder / POINTER, POINTER_LIMIT + 1)
    if len(data) > POINTER_LIMIT:
        return ""
    try:
        return data.decode("ascii")
    except UnicodeDecodeError:
        return ""


def generation_number(pinned: str) -> int | None:
    """The number N of a generation path `pin` gave (`gen-N-<hex>.db`, publish.md §3); None for any other name. S0117:
    the confirm reads the published generation's number to hold a plan to the generation it was made on."""
    name = Path(pinned).name
    if not GENERATION.fullmatch(name):
        return None
    return int(name.split("-")[1])


def generation_name(pinned: str) -> str | None:
    """The name `gen-N-<hex>` of a generation path `pin` gave (publish.md §3); None for any other name (S0230)."""
    name = Path(pinned).name
    return name.removesuffix(".db") if GENERATION.fullmatch(name) else None


@tla_action("R_Read1", "R_Read2", model="mirror-publish")
def open_mirror(path: str) -> OpenMirror | MirrorUnavailable:
    """A read-only connection to the mirror file at `path` (absolute), with its `meta` read and checked.

    Raises `ValueError` for a relative path (a caller error) and re-raises any SQLite error that is not about the
    file being unreadable or not a mirror (a disk error). SQLite out of its heap (Python's `MemoryError`) is
    `MirrorUnavailable("out_of_memory")`.
    """
    uri = file_uri(path)
    if (bad := _check_header(Path(path))) is not None:
        return bad
    try:
        con = sqlite3.connect(uri, uri=True, isolation_level=None)
    except MemoryError:
        return MirrorUnavailable("out_of_memory", OUT_OF_MEMORY)
    except sqlite3.Error as e:
        if (outcome := unavailable(e)) is not None:
            return outcome
        raise
    try:
        con.execute("PRAGMA query_only = 1")
        info = read_info(con)
    except BaseException as e:
        con.close()
        if isinstance(e, NotAMirrorError):
            return MirrorUnavailable("not_a_mirror", str(e))
        if isinstance(e, MemoryError):
            return MirrorUnavailable("out_of_memory", OUT_OF_MEMORY)
        if isinstance(e, sqlite3.Error) and (outcome := app_read_outcome(e)) is not None:
            return outcome
        raise
    return OpenMirror(con, info)


def require_table(con: sqlite3.Connection, table: str) -> None:
    """A file without the base table is not a mirror (asked of the schema, not read from an error's text)."""
    if con.execute(TABLE_SQL, (table,)).fetchone() is None:
        msg = f"the file has no table {table}"
        raise NotAMirrorError(msg)


def read_info(con: sqlite3.Connection) -> MirrorInfo:
    """The mirror's `meta`. Every key must be there once, as text with a non-empty value of its kind; other keys (a
    later build's) are allowed, up to `MAX_META_ROWS` rows in all."""
    require_table(con, "m_meta")
    found: dict[str, str] = {}
    rows = con.execute(META_SQL).fetchall()
    if len(rows) > MAX_META_ROWS:
        msg = f"meta has more than {MAX_META_ROWS} rows"
        raise NotAMirrorError(msg)
    for key, value in rows:
        if not isinstance(key, str) or not isinstance(value, str) or not value:
            msg = f"meta has a row that is not a key with a text value: {key!r}"
            raise NotAMirrorError(msg)
        if key in found:
            msg = f"meta has {key} twice"
            raise NotAMirrorError(msg)
        found[key] = value
    for key in META_KEYS:
        if key not in found:
            msg = f"meta has no {key}"
            raise NotAMirrorError(msg)
    if not SURFACE_VERSION.fullmatch(found["surface_version"]):
        msg = f"meta surface_version is not a number of at most 9 digits: {found['surface_version'][:20]!r}"
        raise NotAMirrorError(msg)
    if found["build_complete"] not in ("0", "1"):
        msg = f"meta build_complete is not 0 or 1: {found['build_complete'][:20]!r}"
        raise NotAMirrorError(msg)
    return MirrorInfo(
        surface_version=int(found["surface_version"]),
        ledger_version=found["ledger_version"],
        fingerprint=found["fingerprint"],
        export_version=found["export_version"],
        built_at=found["built_at"],
        build_complete=found["build_complete"] == "1",
        engine_build=found["engine_build"],
        as_of=found["as_of"],
    )
