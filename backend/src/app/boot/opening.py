"""The boot's open of its target (ADR-0019, ADR-0063 decisions 1 and 2; engine-jobs §3, §8.1 "Afterwards", §9.2;
INV-28, INV-29, INV-30, INV-31, INV-32; S0184, BL-0154).

`BootOpener.open` runs once the boot has judged its target `Openable` (`app.boot.core.boot_end`: after recover-all,
the open-workspace record holding its outcome, the block check by key and lineage, the read-only assessment), on the
boot's own thread, inside the boot's window (§3: only the boot's own jobs start until the boot ends). In order:

1. **The open job** (`opening.submit_folder_open`): `identify` the folder in the engine, the registry key for its
   `path_key` (`WorkspaceRegistry.key_for`: the folder's row's, or a new key), then the open's tries with that key.
   The open writes only the workspace's mirror folder in the app's cache, never a byte of the workspace folder
   (INV-30; the engine's own must-not-pass test, `engine/tests/ledger/test_open.py`). Any answer but `Opened`, and a
   job that failed, end the boot `OpenFailed` with nothing recorded (INV-29).
2. **The record** (`WorkspaceLoaded` with the key, the lineage and whether the mirror is ready): the open-workspace
   record accepts it only after this period's recover-all and only when its outcome does not block that key or
   lineage (no ledger-set keys, INV-32). Refused as `blocked` (a journal of the key `identify` found that the boot's
   check, made before the key was known, could not match), the boot ends `RECOVERY_BLOCKED`; refused otherwise, it
   ends `OpenFailed` with the job's answer. Nothing is recorded either way (INV-29).
3. **"Last opened"** (`WorkspaceRegistry.record_open` with the open's `Opened`, the folder's canonical path and
   `path_key`, the lineage and the key the open ran with), only after the record accepted the open (INV-29: the
   registry changes only for an open that reached READY or WARMING). Its outcome:
   - `Changed`, or `WriteFailed(replaced=True)` (the new file is in place and held; its folder's sync failed):
     `WorkspaceOpened(recorded=True)`;
   - refused or failed before the rename, the key already registered (a folder opened before): the workspace stays
     open, `WorkspaceOpened(recorded=False)`, "last opened" not updated, logged;
   - the same for a new folder: the gate would answer `WORKSPACE_UNKNOWN` for an open workspace, so the record
     closes it again at once (`SwitchStarted`, `CurrentClosed`, `SwitchStopped`: the queue and the plan store are
     told) and the boot ends `OpenFailed(NotRecorded)`. Refuse first (IMP-0075): no retry, no fallback. On Windows
     every registry write fails until BL-0340, so a folder new to the registry never opens there yet.

**Limit (quit during the open):** a scheduler closed between the open job's end and the record's tell answers
`workspace_opened` with nothing (S0179 verifier Q1); the record then says open while the queue does not, which only
happens while the app is quitting (every job is refused then anyway).

The ledger root is the manifest's, below the folder's canonical path (`opening.FolderTarget`); an external ledger is
assessed `ledger_elsewhere` before this (BL-0102), so the root is always inside the folder. Nothing here reads a
file: the engine does (ADR-0054).
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from app.boot.core import Blocked, NotRecorded, OpenFailed, WorkspaceOpened
from app.domain.errors import DomainError
from app.platform.clock import Clock
from app.platform.engine_jobs.opening import FolderOpen, FolderTarget, Opened, submit_folder_open
from app.platform.engine_jobs.recovery import Blocking, NotRecovered, Report, blocking_for
from app.platform.engine_jobs.scheduler import Done, EngineJobs, Failed, Outcome
from app.platform.errors import ErrorCode, error
from app.platform.observability import EventSink
from app.platform.observability.events import BOOT_NOT_RECORDED
from app.workspaces.access import WorkspaceKey
from app.workspaces.format.manifest import Inside, LineageId, Manifest
from app.workspaces.format.registry import Place
from app.workspaces.open_record import CurrentClosed, Effect, Refused, SwitchStarted, SwitchStopped, WorkspaceLoaded
from app.workspaces.registry import Changed, WorkspaceRegistry, WriteFailed
from app.workspaces.registry import Refused as RegistryRefused


class Record(Protocol):
    """The open-workspace record's shell (`app.workspaces.open_workspace.OpenWorkspace`)."""

    def handle(self, event: WorkspaceLoaded | SwitchStarted | CurrentClosed | SwitchStopped) -> tuple[Effect, ...]: ...


type OpenEnd = WorkspaceOpened | OpenFailed | Blocked


def boot_target(asked: Path | None, registry: WorkspaceRegistry) -> tuple[Path | None, WorkspaceKey | None]:
    """The folder the boot opens and its registry key when the registry knows it (ADR-0019: "a failed last workspace
    shows Welcome with a banner"; engine-jobs §9.2: "the open of the last workspace (or the one asked for)"): the
    folder asked for (`--workspace`; its key when a row holds that folder spelled the same way: another spelling is
    matched by the open's `identify`), else the workspace opened last, else none."""
    if asked is not None:
        row = next((r for r in registry.rows() if r.folder == str(asked)), None)
        return asked, None if row is None else row.key
    last = registry.last_opened()
    return (None, None) if last is None else (Path(last.folder), last.key)


class BootOpener:
    """The boot's open (the module's docstring). Built by the composition root; used once, by the boot's thread."""

    __slots__ = ("_app_local_data", "_clock", "_jobs", "_log", "_record", "_registry")

    def __init__(
        self,
        *,
        jobs: EngineJobs,
        registry: WorkspaceRegistry,
        record: Record,
        clock: Clock,
        app_local_data: Path,
        log: EventSink,
    ) -> None:
        self._jobs = jobs
        self._registry = registry
        self._record = record
        self._clock = clock
        self._app_local_data = app_local_data
        self._log = log

    def open(self, folder: str, manifest: Manifest, recovery: Outcome) -> OpenEnd:
        """Open `folder`, whose manifest the boot read, after the recover-all `recovery` (the module's steps)."""
        if not isinstance(manifest.ledger, Inside):  # pragma: no cover (assessed `ledger_elsewhere` before, BL-0102)
            msg = "the boot opens only a workspace whose ledger is inside its folder"
            raise TypeError(msg)
        target = FolderTarget(folder, str(manifest.ledger.root), manifest.lineage_id, self._app_local_data)
        ticket = submit_folder_open(self._jobs, target, self._registry.key_for, clock=self._clock)
        outcome = ticket if isinstance(ticket, Failed) else ticket.wait()
        if not isinstance(outcome, Done):
            return OpenFailed(outcome if isinstance(outcome, Failed) else Failed(_internal()))
        end = outcome.value
        if not isinstance(end, FolderOpen):  # pragma: no cover (the job's own value)
            return OpenFailed(Failed(_internal()))
        if not isinstance(end.value, Opened) or end.identity is None or end.key is None:
            return OpenFailed(end.value) if not isinstance(end.value, Opened) else OpenFailed(Failed(_internal()))
        return self._record_open(end, end.value, manifest.lineage_id, recovery)

    def _record_open(self, end: FolderOpen, opened: Opened, lineage: LineageId, recovery: Outcome) -> OpenEnd:
        assert end.identity is not None  # noqa: S101 (checked by the caller)
        assert end.key is not None  # noqa: S101
        key = WorkspaceKey(end.key)
        for effect in self._record.handle(WorkspaceLoaded(key, lineage, mirror_ready=opened.mirror_ready)):
            if isinstance(effect, Refused):
                if effect.reason == "blocked":
                    return Blocked(_first_blocker(recovery, key, lineage))
                return OpenFailed(Failed(_internal()))
        mirror = "READY" if opened.mirror_ready else "WARMING"
        place = Place(end.identity.canonical, end.identity.key, lineage, None)
        match self._registry.record_open(opened, place, key):
            case Changed(key=recorded):
                return WorkspaceOpened(recorded, mirror, recorded=True)
            case WriteFailed(replaced=True, errno=number):
                self._log(BOOT_NOT_RECORDED, reason="sync_failed", workspace="opened", **_errno(number))
                return WorkspaceOpened(key, mirror, recorded=True)
            case WriteFailed(errno=number):
                return self._not_recorded(key, mirror, "write_failed", number)
            case RegistryRefused(reason=reason):
                return self._not_recorded(key, mirror, reason, None)

    def _not_recorded(self, key: WorkspaceKey, mirror: str, reason: str, number: int | None) -> OpenEnd:
        known = self._registry.registered(key)
        self._log(BOOT_NOT_RECORDED, reason=reason, workspace="opened" if known else "closed", **_errno(number))
        if known:  # served by its old row; only "last opened" is stale
            return WorkspaceOpened(key, "READY" if mirror == "READY" else "WARMING", recorded=False)
        for event in (SwitchStarted(), CurrentClosed(), SwitchStopped()):  # INV-28: never serve an unknown key
            self._record.handle(event)
        return OpenFailed(NotRecorded(reason, number))


def _errno(number: int | None) -> dict[str, object]:
    return {} if number is None else {"errno": number}


def _internal() -> DomainError:
    return error(ErrorCode.INTERNAL)


def _first_blocker(recovery: Outcome, key: str, lineage: str) -> Blocking | NotRecovered:
    match recovery:
        case Done(value=Report() as report):
            source: Report | DomainError | None = report
        case Failed(error=err):
            source = err
        case Done():
            source = None
    blockers = blocking_for(source, workspace_key=key, lineage=lineage, ledger_keys=())
    return blockers[0]
