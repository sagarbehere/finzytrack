"""The open workspace's container and the user container's generation floors (ARCHITECTURE.md §2.2, §2.5; ADR-0063;
INV-10, INV-11, INV-31; L1-07, BL-0126; S0204).

**`WorkspaceContainer`**: what serves the open workspace's requests. It exists exactly while its workspace is open:
`WorkspaceSlot`, a listener of the open-workspace record (`app.workspaces.open_workspace.OpenWorkspace`), builds a new
one when the record tells an open (before the record publishes it, so the gate never serves a workspace without its
container) and lets it go when the record tells the close (after the record stopped serving it). Stay keeps the same
object. At most one exists (ADR-0063): an open told while one is held is a broken invariant and raises. Each open
builds a new object, so a request that holds the container it was admitted with knows whether the workspace's open
has ended since, even after A→B→A (`same_open`).

It holds nothing resident (INV-10, ADR-0011): its key, its mirror folder, the user container's floors, the ledger's root
and lineage the open loaded (`OpenedLedger`, S0205) and how a focus check runs (`Checks`). Every read pins the
generation `current.db` names once (`app.mirror.files.pin`, publish.md §7) and reads only that file through
`app.mirror.reader.Reader`, one read-only connection opened and closed by the read.

**The focus check** (`check_version`; S0205, BL-0215; ADR-0037; the owner's "F2: on focus and ⌘R (Recommended)",
2026-12-01): is the ledger on disk still the one the published generation describes? Only the engine can say (ADR-0054:
the sidecar never reads a ledger file). The check pins the published generation, reads its stamp, and queues a
waited-for `rebuild` from that stamp (`app.platform.engine_jobs.rebuild.check_spec`), with the session's floor: the
engine's fresh shortcut answers when nothing changed (publish.md §8: the stamp's ledger set observed again); else it
loads and publishes a new generation. A version is answered only from that answer, never from the pin. The workspace is
not moved to any other state meanwhile: reads go on from the generation they pin (ADR-0015), and a save meanwhile is
checked against the disk by the engine's own gate (publish.md §7). With no usable stamp (no published generation, or a
stamp that cannot be read or whose root is not the open's) nothing is queued (engine-jobs §2 "Limit (no usable
mirror)", S0118 round 1; BL-0272 lifts it). **Stated limits:** the check holds one worker thread while it waits (the
queue's `max_queued` bounds how many wait); a check whose requester has gone runs to its end (its rebuild only writes
the app's cache, and a cancel on every refocus could restart a long load again and again; S0205 D9).

**`GenerationFloors`** (publish.md §3; BL-0126): the highest generation number seen this session per workspace key,
published by an open or served by a pin, sent with every open as its `floor`, so a workspace's `ledger_version` never
goes back within a session, even when the OS purges the cache under a running app between two opens of it (ADR-0037:
a late answer cannot roll it back). Held by the user container, not the workspace container, since a switch releases
the latter. Bounded by the registry: a key no longer registered is dropped at the next change of another key.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Final, Protocol, cast

from app.domain.errors import DomainError
from app.mirror.files import MirrorUnavailable, generation_number, mirror_dir, pin
from app.mirror.reader import ErrorsRead, Reader
from app.platform.clock import Clock
from app.platform.engine_jobs.rebuild import Loaded, NotLoaded, RebuildTarget, check_spec, check_work
from app.platform.engine_jobs.scheduler import EngineJobs, Failed
from app.platform.errors import (
    ErrorCode,
    MirrorNotUpdatedDetails,
    MirrorNotUpdatedReason,
    WritesPausedDetails,
    error,
)
from app.workspaces.access import WorkspaceKey
from app.workspaces.open_record import OpenedLedger

MAX_FLOOR: Final = 999_999_999_999
"""The largest generation number (publish.md §3: `N` has at most 12 digits, the floor's bound too)."""


class Registered(Protocol):
    def registered(self, key: str) -> bool: ...


class GenerationFloors:
    """The highest generation number seen per workspace key this session (the module's docstring)."""

    __slots__ = ("_lock", "_registry", "_seen")

    def __init__(self, registry: Registered) -> None:
        self._registry = registry
        self._seen: dict[str, int] = {}
        self._lock = threading.Lock()

    def floor(self, key: str) -> int:
        """The floor to send with a job for `key`: 0 when nothing was seen."""
        with self._lock:
            return self._seen.get(key, 0)

    def seen(self, key: str, number: int) -> None:
        """A generation `number` of `key` was published or served. Every other key no longer registered is dropped,
        so at most the registry's rows and `key` are held (an open's key may not be registered yet)."""
        if not 0 < number <= MAX_FLOOR:
            return  # not a generation number (publish.md §3); nothing raises the floor past the bound
        with self._lock:
            for old in [k for k in self._seen if k != key and not self._registry.registered(k)]:
                del self._seen[old]
            if number > self._seen.get(key, 0):
                self._seen[key] = number


@dataclass(frozen=True, slots=True)
class Checks:
    """How the open workspace's focus check runs (S0205): the user container's queue and clock, and the app's
    machine-local folder (the engine looks for an `.open` journal under it)."""

    jobs: EngineJobs
    clock: Clock
    app_local_data: Path


@dataclass(frozen=True, slots=True)
class Checked:
    """The focus check's answer: the `ledger_version` of the generation the engine found fresh or published."""

    ledger_version: str


@dataclass(frozen=True, slots=True)
class NoUsableStamp:
    """The published generation's stamp cannot start a rebuild of this ledger: nothing was queued."""


class NoOpenedLedger(RuntimeError):
    """A focus check of a container built without the open's root, lineage or `Checks`: a wiring bug (`INTERNAL`)."""


type CheckAnswer = Checked | MirrorUnavailable | NoUsableStamp | DomainError

_REFUSALS: Final = frozenset({"number_failed", "beancount_failed", "cache_on_share", "cloud_unavailable"})


def stamp_root(fingerprint: str) -> str | None:
    """The ledger root a generation's stamp names (`ledger_set.encode`'s `root`), or None when it names none."""
    try:
        value: object = json.loads(fingerprint, parse_float=Decimal)
    except ValueError:
        return None
    if not isinstance(value, dict):
        return None
    root = cast("dict[str, object]", value).get("root")
    return root if isinstance(root, str) else None


@dataclass(frozen=True, slots=True, eq=False, weakref_slot=True)
class WorkspaceContainer:
    """The open workspace's services (the module's docstring). Compared by identity: each open builds a new one."""

    key: WorkspaceKey
    mirror_dir: str
    floors: GenerationFloors
    ledger: OpenedLedger | None = None
    checks: Checks | None = None

    def ledger_errors(self, limit: int) -> ErrorsRead | MirrorUnavailable:
        """The first `limit` load errors and the total, with the `meta` of the one generation they were read from.
        Pins once; the generation it served raises the floor. Blocking I/O: run it on a worker thread (EP-25)."""
        pinned = pin(self.mirror_dir)
        if isinstance(pinned, MirrorUnavailable):
            return pinned
        read = Reader(pinned).ledger_errors_with_info(limit)
        number = generation_number(pinned)
        if not isinstance(read, MirrorUnavailable) and number is not None:
            self.floors.seen(self.key, number)
        return read

    def check_version(self) -> CheckAnswer:
        """The focus check (the module's docstring). Blocking: it waits for the engine's job; run it on a worker thread
        (EP-25)."""
        ledger, checks = self.ledger, self.checks
        if ledger is None or ledger.lineage is None or checks is None:
            raise NoOpenedLedger(self.key)
        pinned = pin(self.mirror_dir)
        if isinstance(pinned, MirrorUnavailable):
            return pinned
        info = Reader(pinned).info()
        if isinstance(info, MirrorUnavailable):
            return info
        if stamp_root(info.fingerprint) != ledger.root:  # another ledger's, or none: S0118 round 1 (RT-F1)
            return NoUsableStamp()
        target = RebuildTarget(
            self.key, ledger.root, info.fingerprint, ledger.lineage, checks.app_local_data, self.floors.floor(self.key)
        )
        ticket = checks.jobs.submit(check_spec(self.key), check_work(target, checks.clock))
        if isinstance(ticket, Failed):
            return ticket.error
        out = ticket.wait()
        if isinstance(out, Failed):
            return out.error
        if out is None:  # pragma: no cover (no timeout: the ticket ends)
            return error(ErrorCode.INTERNAL)
        return self._checked(out.value)

    def _checked(self, value: object) -> Checked | DomainError:
        match value:
            case Loaded(publish="published" | "fresh", number=int() as number, ledger_version=str() as version):
                self.floors.seen(self.key, number)
                return Checked(version)
            case Loaded():  # inexact, replaced, incomplete: one generic cause (IMP-0078)
                return error(ErrorCode.MIRROR_NOT_UPDATED, MirrorNotUpdatedDetails("not_prepared", None, None))
            case NotLoaded(why="changing"):
                return error(ErrorCode.LEDGER_CHANGING)
            case NotLoaded(why="paused"):
                return error(ErrorCode.WRITES_PAUSED, WritesPausedDetails("unfinished_save", None))
            case NotLoaded(why=why, path=path, line=line) if why in _REFUSALS:
                reason = cast("MirrorNotUpdatedReason", why)
                return error(ErrorCode.MIRROR_NOT_UPDATED, MirrorNotUpdatedDetails(reason, path, line))
            case _:  # an engine refusal, an answer that does not hold together: never a version (logged by the job)
                return error(ErrorCode.INTERNAL)


class SecondWorkspaceContainer(RuntimeError):
    """An open was told while a workspace container is held: two open workspaces (ADR-0063, INV-31)."""


class WorkspaceSlot:
    """The user container's one workspace container, kept in step with the open-workspace record as its listener
    (`app.workspaces.open_workspace.Listener`; the module's docstring)."""

    __slots__ = ("_app_cache", "_checks", "_current", "_floors", "_lock")

    def __init__(self, app_cache: Path, floors: GenerationFloors, checks: Checks | None = None) -> None:
        """`checks`: how a focus check runs (S0205); None (tests of the slot alone): its containers refuse a check."""
        self._app_cache = app_cache
        self._floors = floors
        self._checks = checks
        self._current: WorkspaceContainer | None = None
        self._lock = threading.Lock()

    def workspace(self, key: str) -> WorkspaceContainer | None:
        """The open workspace's container when `key` names it; None otherwise. Reads one reference: no wait."""
        current = self._current
        return current if current is not None and current.key == key else None

    def workspace_opened(self, key: str, ledger: OpenedLedger, /) -> None:
        with self._lock:
            if self._current is not None:
                raise SecondWorkspaceContainer(key)
            folder = mirror_dir(self._app_cache, key)
            self._current = WorkspaceContainer(WorkspaceKey(key), folder, self._floors, ledger, self._checks)

    def workspace_closing(self) -> None:
        pass  # the record stops serving first; the container stays until the close (Stay keeps it)

    def workspace_stayed(self) -> None:
        pass

    def workspace_closed(self) -> None:
        with self._lock:
            self._current = None


def same_open(slot: Callable[[str], WorkspaceContainer | None], admitted: WorkspaceContainer) -> bool:
    """Whether the open a request was admitted in is still the open one: the slot holds that very object."""
    return slot(admitted.key) is admitted
