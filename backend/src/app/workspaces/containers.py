"""The open workspace's container and the user container's generation floors (ARCHITECTURE.md §2.2, §2.5; ADR-0063;
INV-10, INV-11, INV-31; L1-07, BL-0126; S0204).

**`WorkspaceContainer`**: what serves the open workspace's requests. It exists exactly while its workspace is open:
`WorkspaceSlot`, a listener of the open-workspace record (`app.workspaces.open_workspace.OpenWorkspace`), builds a new
one when the record tells an open (before the record publishes it, so the gate never serves a workspace without its
container) and lets it go when the record tells the close (after the record stopped serving it). Stay keeps the same
object. At most one exists (ADR-0063): an open told while one is held is a broken invariant and raises. Each open
builds a new object, so a request that holds the container it was admitted with knows whether the workspace's open
has ended since, even after A→B→A (`same_open`).

It holds nothing resident (INV-10, ADR-0011): its key, its mirror folder and the user container's floors. Every read
pins the generation `current.db` names once (`app.mirror.files.pin`, publish.md §7) and reads only that file through
`app.mirror.reader.Reader`, one read-only connection opened and closed by the read.

**`GenerationFloors`** (publish.md §3; BL-0126): the highest generation number seen this session per workspace key,
published by an open or served by a pin, sent with every open as its `floor`, so a workspace's `ledger_version` never
goes back within a session, even when the OS purges the cache under a running app between two opens of it (ADR-0037:
a late answer cannot roll it back). Held by the user container, not the workspace container, since a switch releases
the latter. Bounded by the registry: a key no longer registered is dropped at the next change of another key.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Protocol

from app.mirror.files import MirrorUnavailable, generation_number, mirror_dir, pin
from app.mirror.reader import ErrorsRead, Reader
from app.workspaces.access import WorkspaceKey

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


@dataclass(frozen=True, slots=True, eq=False, weakref_slot=True)
class WorkspaceContainer:
    """The open workspace's services (the module's docstring). Compared by identity: each open builds a new one."""

    key: WorkspaceKey
    mirror_dir: str
    floors: GenerationFloors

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


class SecondWorkspaceContainer(RuntimeError):
    """An open was told while a workspace container is held: two open workspaces (ADR-0063, INV-31)."""


class WorkspaceSlot:
    """The user container's one workspace container, kept in step with the open-workspace record as its listener
    (`app.workspaces.open_workspace.Listener`; the module's docstring)."""

    __slots__ = ("_app_cache", "_current", "_floors", "_lock")

    def __init__(self, app_cache: Path, floors: GenerationFloors) -> None:
        self._app_cache = app_cache
        self._floors = floors
        self._current: WorkspaceContainer | None = None
        self._lock = threading.Lock()

    def workspace(self, key: str) -> WorkspaceContainer | None:
        """The open workspace's container when `key` names it; None otherwise. Reads one reference: no wait."""
        current = self._current
        return current if current is not None and current.key == key else None

    def workspace_opened(self, key: str, /) -> None:
        with self._lock:
            if self._current is not None:
                raise SecondWorkspaceContainer(key)
            self._current = WorkspaceContainer(WorkspaceKey(key), mirror_dir(self._app_cache, key), self._floors)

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
