"""The workspace registry's holder (ADR-0017, ADR-0019, ADR-0062, ADR-0063; INV-17, INV-28, INV-29; S0182, BL-0337):
one per user container (`platform/state_registry.py`), read by the open-workspace gate (`OpenWorkspace`, INV-28) and,
from slice 3 on, by the open (`resolve(key)`: a key's folder).

**Load** (`WorkspaceRegistry.load`, by the composition root after the instance lock): one bounded read of
`workspaces.json` in the app folder (`app_files.read_app_file`: never through a link, at most `MAX_REGISTRY_BYTES` + 1
bytes), judged by `format.registry.read_registry`. Nothing there is the empty registry (a first start); loading
never writes, whatever it finds (INV-29). What it found is held as one published value:
- a `Registry` (this app's format, or a newer one it may read: its keys resolve, INV-17);
- `RegistryNewer` (a newer one it may not read), `RegistryInvalid` (damaged, or not a regular file at the name),
  `RegistryUnreadable` (the system refused the read): no key resolves (`WORKSPACE_UNKNOWN`), and every change is
  refused with its reason, so the file is never replaced or repaired. Every state this holder refuses to change
  stops the boot in the app's own phase (`app.boot.core.assess_app`: `APP_CONFIG_INVALID`, `NEWER_APP_STATE`,
  `APP_CONFIG_UNREADABLE`; S0183), so no workspace opens on it.

**Changes** (`record_open`, `forget`), each under the holder's one lock (the app-level lock of ARCHITECTURE §2.5; the
only other writer, a second process, is refused by the instance lock, ADR-0062): the new registry is computed from the
held one, encoded (refused `full` if it would be larger than a read takes back), and written by
`app_files.replace_app_file` (a whole new file renamed over the old one, both synced). Only then is it published.
- `record_open(end, place)` records only an open job's `Opened` (the workspace then READY or WARMING, INV-29); every
  other answer of the open is `Refused("not_opened")` and touches nothing. A known folder (its `path_key`) keeps its
  key; a new one gets a fresh random key (`new_workspace_key`), drawn again while taken.
- `forget(key)` removes the row only: journals in `local/<key>/` stay (ADR-0063 decision 2), as do the mirror's cache
  folder (BL-0214) and the workspace's own folder (CAP-WS-REGISTRY: forget never deletes files).
- A newer registry (`Registry` not writable, or `RegistryNewer`): `Refused("newer")` (INV-17). A format-1 registry
  holding a field this app does not know: `Refused("unknown_fields")` (a rewrite would drop it). A row the schema
  refuses (a relative folder): `Refused("invalid_place")`. Damaged:
  `Refused("damaged")`; unreadable: `Refused("unreadable")`.
- A failed write before the rename: `WriteFailed(replaced=False)`, the old bytes and the held value unchanged. A failed
  folder sync after it: `WriteFailed(replaced=True)`, and the held value is the new one, as on disk now (whether it
  survives a power loss is not known).

`registered` and `resolve` read the published value without the lock and do no I/O (the gate runs on the event loop).
**Limits.** A hand edit of the file while the app runs is not supported: the next change replaces it with the app's
copy. **One holder per app folder per process:** two holders would share the temporary's name and each hold its own
copy, so only `app.main.build_user_container` makes one (S0182 round 1, red team RT-F2;
`tests/workspaces/test_registry.py::test_RT_F2_only_the_composition_root_makes_a_registry_holder` checks it). Windows
reads and writes it the same way (S0185, BL-0340); an app folder on a network share there refuses every change before
any effect (`WriteFailed(ENOTSUP)`, refuse first).
**A stored row that cannot be encoded again** (a lone-surrogate escape such as `"name": "\\udc80"`, which JSON reads
but UTF-8 cannot write) makes every change refused as `invalid_place`, though the place given is valid: the bytes
stay unchanged and the keys resolve; only the cause is wrong (S0182 round 2, R2-F1; IMP-0078).
Nothing is logged here (the file holds the user's paths, INV-23); the callers log their outcomes.
"""

from __future__ import annotations

import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final, Literal

from app.platform.adapters.app_files import NotAFileError, ReplaceFailedError, read_app_file, replace_app_file
from app.platform.adapters.app_folder import AppFolder
from app.platform.clock import Clock
from app.platform.engine_jobs.opening import Opened, OpenValue
from app.workspaces.access import WorkspaceKey
from app.workspaces.format.registry import (
    FORMAT,
    MAX_REGISTRY_BYTES,
    REGISTRY_FILE,
    Place,
    Registry,
    RegistryInvalid,
    RegistryNewer,
    Row,
    empty_registry,
    encode_registry,
    find,
    find_folder,
    forget,
    read_registry,
    recent,
    record_opened,
)

MAX_KEY_DRAWS: Final = 8
"""A new key is drawn again while it is taken; 64 random bits make a second draw already unlikely."""


def new_workspace_key() -> str:
    """A new registry key: 16 random lower-case hex digits (`format.registry.KEY_PATTERN`)."""
    return secrets.token_hex(8)


@dataclass(frozen=True, slots=True)
class RegistryUnreadable:
    """The system refused the read (a permission, an I/O error, the app folder gone): `errno`, when it gave one."""

    errno: int | None


type RegistryState = Registry | RegistryNewer | RegistryInvalid | RegistryUnreadable


@dataclass(frozen=True, slots=True)
class Changed:
    """The change is on disk, synced, and held: `key` the workspace it concerned."""

    key: WorkspaceKey


type RefusedReason = Literal[
    "not_opened",
    "newer",
    "unknown_fields",
    "damaged",
    "unreadable",
    "unknown_key",
    "full",
    "invalid_place",
    "key_taken",
]


@dataclass(frozen=True, slots=True)
class Refused:
    """Nothing was written or changed, for `reason`."""

    reason: RefusedReason


@dataclass(frozen=True, slots=True)
class WriteFailed:
    """The write failed: `replaced` False, the old file and the held registry are unchanged; True, the new file is in
    place and held, but its folder's sync failed, and `key` is the workspace the change concerned (a first open's new
    key included; S0182 round 1, verifier V-F1). `errno`: the system's answer, when it gave one."""

    errno: int | None
    replaced: bool
    key: WorkspaceKey | None = None


type Outcome = Changed | Refused | WriteFailed
type Replace = Callable[[AppFolder, str, bytes], None]


def read_state(app: AppFolder) -> RegistryState:
    """What `workspaces.json` holds now: read only, never written."""
    try:
        data = read_app_file(app, REGISTRY_FILE, MAX_REGISTRY_BYTES + 1)
    except NotAFileError:
        return RegistryInvalid(None, "not-a-file")
    except OSError as e:
        return RegistryUnreadable(e.errno)
    return empty_registry() if data is None else read_registry(data)


class WorkspaceRegistry:
    __slots__ = ("_app", "_clock", "_lock", "_new_key", "_replace", "_state")

    def __init__(
        self,
        app: AppFolder,
        state: RegistryState,
        *,
        clock: Clock,
        new_key: Callable[[], str] = new_workspace_key,
        replace: Replace = replace_app_file,
    ) -> None:
        self._app = app
        self._state = state
        self._clock = clock
        self._new_key = new_key
        self._replace = replace
        self._lock = threading.Lock()

    @classmethod
    def load(
        cls,
        app: AppFolder,
        *,
        clock: Clock,
        new_key: Callable[[], str] = new_workspace_key,
        replace: Replace = replace_app_file,
    ) -> WorkspaceRegistry:
        return cls(app, read_state(app), clock=clock, new_key=new_key, replace=replace)

    def state(self) -> RegistryState:
        return self._state

    def resolve(self, key: str) -> Row | None:
        state = self._state
        return find(state, key) if isinstance(state, Registry) else None

    def registered(self, key: str) -> bool:
        return self.resolve(key) is not None

    def rows(self) -> tuple[Row, ...]:
        """The known workspaces (none when the registry is not one this app may read)."""
        state = self._state
        return state.rows if isinstance(state, Registry) else ()

    def last_opened(self) -> Row | None:
        """The workspace opened last, if any: the boot's target when none is asked for (ADR-0019; S0184)."""
        state = self._state
        rows = recent(state) if isinstance(state, Registry) else ()
        return rows[0] if rows else None

    def key_for(self, folder_key: str) -> WorkspaceKey:
        """The key of the folder whose `path_key` is `folder_key`: its row's, or a new one no row holds, which
        `record_open` then gives that folder's row (S0184: the open runs with the key before it is recorded)."""
        with self._lock:
            state = self._state
            held = state if isinstance(state, Registry) else empty_registry()
            known = find_folder(held, folder_key)
            return known.key if known is not None else self._draw(held)

    def record_open(self, end: OpenValue, place: Place, new_key: WorkspaceKey | None = None) -> Outcome:
        """Record an open that reached READY or WARMING (`Opened`): its row, with "last opened" now (INV-29). A known
        folder (its `path_key`) keeps its key; a new one gets `new_key` (the key its open ran with, `key_for`), or a
        new key when none is given. A `new_key` another row holds is refused (`key_taken`), nothing written."""
        if not isinstance(end, Opened):
            return Refused("not_opened")
        with self._lock:
            held = self._writable()
            if isinstance(held, Refused):
                return held
            if new_key is None:
                new_key = self._draw(held)
            elif find_folder(held, place.folder_key) is None and find(held, new_key) is not None:
                return Refused("key_taken")
            registry, key = record_opened(held, place, self._clock.now(), new_key)
            return self._write(registry, key)

    def forget(self, key: str) -> Outcome:
        """Remove the row of `key`, only the row (ADR-0063 decision 2)."""
        with self._lock:
            held = self._writable()
            if isinstance(held, Refused):
                return held
            if find(held, key) is None:
                return Refused("unknown_key")
            return self._write(forget(held, key), WorkspaceKey(key))

    def _writable(self) -> Registry | Refused:
        match self._state:
            case Registry() as registry if registry.writable:
                return registry
            case Registry(format=fmt, min_reader=min_reader) if fmt == FORMAT and min_reader == FORMAT:
                return Refused("unknown_fields")  # a rewrite would drop them (S0182 round 1, RT-F1)
            case Registry() | RegistryNewer():
                return Refused("newer")  # INV-17
            case RegistryInvalid():
                return Refused("damaged")
            case RegistryUnreadable():
                return Refused("unreadable")

    def _draw(self, registry: Registry) -> WorkspaceKey:
        for _ in range(MAX_KEY_DRAWS):
            key = WorkspaceKey(self._new_key())
            if find(registry, key) is None:
                return key
        msg = "no free registry key was drawn"  # pragma: no cover (64 random bits)
        raise RuntimeError(msg)  # pragma: no cover

    def _write(self, registry: Registry, key: WorkspaceKey) -> Outcome:
        try:
            data = encode_registry(registry)
        except ValueError:  # a row the schema refuses (a relative folder, ...): never written (verifier V-F2)
            return Refused("invalid_place")
        if len(data) > MAX_REGISTRY_BYTES:
            return Refused("full")
        try:
            self._replace(self._app, REGISTRY_FILE, data)
        except ReplaceFailedError as e:
            if e.replaced:
                self._state = registry
                return WriteFailed(e.errno, replaced=True, key=key)
            return WriteFailed(e.errno, replaced=False)
        self._state = registry
        return Changed(key)
