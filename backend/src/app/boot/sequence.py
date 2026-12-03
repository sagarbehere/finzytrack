"""The boot's state holder (ADR-0019; engine-jobs §9.2; L10-04, L10-09; S0173): one per user container
(`platform/state_registry.py`), read by `GET /api/boot` without waiting.

**The one boot sequence** (L10-04) is the composition root's (`app.main.main`), in this order:
1. the app folder made and its parent synced (S0100); a failure exits before the handshake (`msg:start.app_folder`).
   Then the app-instance lock (S0176, BL-0100, ADR-0062), before anything else reads or writes the app folder: held by
   another process, the start exits 2 with "Finzytrack is already running." and writes nothing;
2. the log, in the app folder;
3. the services that depend on no setup decision: the engine client, the job scheduler, the plan store, this
   holder, the API container. No workspace service is built: a workspace's container is built by its open (BL-0102),
   after its assessment, never before and never swapped in (ADR-0019's rejected "services built before the wizard and
   hot-reloaded");
4. the scheduler's start: the engine-lock wait and the boot's `recover_all` (§5.1, §8.1), on their own threads;
5. `Boot.start` with that job's ticket. When the workspace registry the wiring loaded is one this app may not write
   (`app.boot.core.assess_app`, S0183, BL-0341), it logs `boot.registry_refused` (the reason only, no path, INV-23)
   at once; then a thread of its own waits for its outcome, hands it to the open-workspace
   record (`on_recovered`: the run `app.workspaces.open_workspace.OpenWorkspace.begin_recovery` numbered before the
   scheduler started, so the record accepts an open only after it; S0179, INV-32), then probes the workspace the boot
   was asked to open (read-only, `app.workspaces.probe`; never on a refused registry: no workspace opens then),
   judges it (`app.boot.core.boot_end`, with the target's registry key when the registry knows the folder), and when
   it is `Openable` publishes `Opening` and opens it (`app.boot.opening.BootOpener`, S0184: the open job, the record,
   "last opened"); then it publishes the end once, with the undone notices (`app.boot.core.undone_notices`: on every
   end, an app problem and no target included, round 1 V1), logs
   `boot.ended`, and ends the boot's window (`window_ended`: the scheduler's `exclusive_ended`, §3: only the boot's
   own jobs start until the boot ends), on every path, a raise included; since S0188 the window ends before the end
   is published, so a switch asked for once the boot shows its end opens a window the boot can no longer close;
6. the bind and the handshake: the API answers from then on, `GET /api/boot` with `RECOVERING` until step 5 ends.

The boot's target (S0184; ADR-0019, §9.2) is the composition root's: `--workspace` when given, else the registry's
last opened workspace, else none (`NO_WORKSPACE`).

The thread waits for the ticket without a time limit: the job ends, or `EngineJobs.close()` answers it
(`ENGINE_UNAVAILABLE {closing}`). It is a daemon, so it never holds the process's exit. A probe that raises is the
thread's one catch-all (ARCHITECTURE.md §6.3): logged `boot.internal_error`, and the target reported unavailable
(`unreadable`), never a boot that stays `RECOVERING`. **Limit:** a target on a drive that never answers holds the
probe's `stat`, so the boot stays `RECOVERING` (Quit still works).

**The open workspace during the boot** (`current_workspace`; S0230, BL-0385): the open-workspace record cannot tell the
boot's own open under way (it is shut with no switch until the open job's load ends), so `workspaces.current` also
asks the boot (`Boot.open_under_way`): while it will open a target (its recover-all with a target, an openable
registry and an opener) or opens one (`Opening`), "none open" is "an open under way", never "nothing under way".
"""

from __future__ import annotations

import threading
import traceback
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Protocol

from app.boot.core import (
    AppConfigInvalid,
    AppConfigUnreadable,
    AppProblem,
    Blocked,
    BootState,
    Ended,
    NewerAppState,
    NotRecorded,
    OpenFailed,
    Opening,
    Recovering,
    WorkspaceOpened,
    boot_end,
    target_lineage,
    undone_notices,
)
from app.platform.engine_jobs.opening import (
    CacheOnShare,
    CloudOnly,
    EncryptedFile,
    HoldsAppFolder,
    NotLoadable,
    NotOpened,
    NotPrepared,
)
from app.platform.engine_jobs.recovery import Blocking
from app.platform.engine_jobs.scheduler import Done, Failed, Outcome
from app.platform.errors import ErrorCode, error
from app.platform.observability import EventSink
from app.platform.observability.events import BOOT_ENDED, BOOT_INTERNAL_ERROR, BOOT_REGISTRY_REFUSED
from app.workspaces.access import Current
from app.workspaces.format.assess import ConfigInvalid, LedgerUnavailable, Look, Newer, Openable, WorkspaceProbe
from app.workspaces.format.manifest import Manifest
from app.workspaces.format.registry import Row

type Probe = Callable[[Path], WorkspaceProbe]


class Answer(Protocol):
    """A job's ticket (`scheduler.JobTicket`): its outcome once the job has ended."""

    def wait(self, timeout: float | None = None) -> Outcome | None: ...


class BootStatus(Protocol):
    """What the API reads (`app.api.ApiContainer.boot`): the published state, without waiting."""

    def state(self) -> BootState: ...


class Opener(Protocol):
    """The boot's open of an `Openable` target (`app.boot.opening.BootOpener`)."""

    def open(
        self, folder: str, manifest: Manifest, recovery: Outcome, on_queued: Callable[[int], object] | None = None
    ) -> WorkspaceOpened | OpenFailed | Blocked: ...


class Boot:
    """The boot's published state (`state()`: one reference, replaced at each step) and the thread that ends it."""

    __slots__ = (
        "_app",
        "_ended",
        "_key",
        "_log",
        "_on_recovered",
        "_opener",
        "_probe",
        "_rows",
        "_started",
        "_state",
        "_target",
        "_window_ended",
    )

    def __init__(
        self,
        target: Path | None,
        *,
        probe: Probe,
        log: EventSink,
        on_recovered: Callable[[Outcome], object] | None = None,
        app: AppProblem | None = None,
        key: str | None = None,
        rows: tuple[Row, ...] = (),
        opener: Opener | None = None,
        window_ended: Callable[[], object] | None = None,
    ) -> None:
        self._target = target
        self._app = app
        self._key = key
        self._rows = rows
        self._opener = opener
        self._window_ended = window_ended
        self._on_recovered = on_recovered
        self._probe = probe
        self._log = log
        self._state: BootState = Recovering()
        self._ended = threading.Event()
        self._started = threading.Lock()

    def state(self) -> BootState:
        return self._state

    def open_under_way(self) -> bool:
        """Whether the boot opens, or will open, its target now (the module's docstring): one read of its state."""
        match self._state:
            case Opening():
                return True
            case Recovering():
                return self._target is not None and self._app is None and self._opener is not None
            case _:
                return False

    def start(self, recovery: Answer | Outcome) -> None:
        """Run the rest of the boot once the boot's `recover_all` has ended (or its outcome, given at once)."""
        if not self._started.acquire(blocking=False):
            msg = "the boot runs once"
            raise RuntimeError(msg)
        if self._app is not None:
            self._log(BOOT_REGISTRY_REFUSED, **_app_fields(self._app))
        threading.Thread(target=self._run, args=(recovery,), name="boot", daemon=True).start()

    def wait(self, timeout: float | None = None) -> Ended | None:
        """The end, once published (None if `timeout` passed first); for tests and the shell's own waits."""
        self._ended.wait(timeout)
        state = self._state
        return state if isinstance(state, Ended) else None

    def _run(self, recovery: Answer | Outcome) -> None:
        end: Ended | None = None
        try:
            outcome = recovery if isinstance(recovery, Done | Failed) else recovery.wait()
            if outcome is None:  # pragma: no cover (a wait without a time limit returns the outcome)
                return
            if self._on_recovered is not None:
                self._on_recovered(outcome)  # the open-workspace record's run (S0179), before the target is probed
            end = self._end(outcome)
        finally:
            if self._window_ended is not None:
                self._window_ended()  # §3: the boot's window ends with the boot, on every path (S0184)
        # Published after the window has ended (S0188): a switch asked for once the boot shows `Ended` opens its own
        # window, and the boot's end can no longer close it under the switch's own jobs
        self._state = end
        self._ended.set()
        self._log(BOOT_ENDED, **_fields(end))

    def _end(self, outcome: Outcome) -> Ended:
        target = self._target
        if self._app is not None:  # no workspace opens on a refused registry: never probed
            folder = None if target is None else str(target)
            notices = undone_notices(outcome, self._rows, folder, self._key, None)  # round 1, V1: on every end
            return replace(boot_end(outcome, folder, None, self._app), notices=notices)
        if target is None:
            return replace(boot_end(outcome, None, None), notices=undone_notices(outcome, self._rows, None, None, None))
        probe = safe_probe(self._probe, target, self._log)
        folder = str(target)
        notices = undone_notices(outcome, self._rows, folder, self._key, target_lineage(probe))
        end = replace(boot_end(outcome, folder, probe, key=self._key), notices=notices)
        if not isinstance(end.workspace, Openable) or self._opener is None:
            return end
        self._state = Opening(folder, notices)
        try:
            opened = self._opener.open(folder, end.workspace.manifest, outcome)
        except Exception as exc:  # noqa: BLE001 (the boot thread's catch-all, ARCHITECTURE.md §6.3)
            self._log(
                BOOT_INTERNAL_ERROR,
                exception_type=type(exc).__name__,
                exception="".join(traceback.format_exception(exc)),
            )
            opened = OpenFailed(Failed(error(ErrorCode.INTERNAL)))
        return replace(end, workspace=opened)


class OpensAtBoot(Protocol):
    def open_under_way(self) -> bool: ...


class OpenRecord(Protocol):
    def current(self) -> Current: ...


def current_workspace(boot: OpensAtBoot, record: OpenRecord) -> Current:
    """The open workspace for `workspaces.current` (BL-0385; the module's docstring). The boot is read **before** the
    record: the boot's open records its answer before the boot leaves `Opening`, so a boot read as not opening means
    the record already holds what the open did. Read the other way round, an open that ended between the two reads
    would leave "nothing open, nothing under way" while a workspace is open."""
    under_way = boot.open_under_way()
    now = record.current()
    if now.key is None and not now.switching and under_way:
        return Current(None, switching=True)
    return now


def safe_probe(probe: Probe, target: Path, log: EventSink) -> WorkspaceProbe:
    """The read-only probe of `target`; one that raises is logged `boot.internal_error` and judged like a folder the
    system would not show (`unreadable`), never a raise (the boot's and the switch's thread catch-all, ARCHITECTURE.md
    §6.3)."""
    try:
        return probe(target)
    except Exception as exc:  # noqa: BLE001 (the thread's catch-all, ARCHITECTURE.md §6.3)
        log(BOOT_INTERNAL_ERROR, exception_type=type(exc).__name__, exception="".join(traceback.format_exception(exc)))
        return WorkspaceProbe(Look("unreadable"))


def _app_fields(problem: AppProblem) -> dict[str, object]:
    """The app's refused phase and its reason: never the path (INV-23)."""
    match problem:
        case AppConfigInvalid(reason=reason):
            return {"phase": "APP_CONFIG_INVALID", "reason": reason}
        case NewerAppState():
            return {"phase": "NEWER_APP_STATE", "reason": "newer"}
        case AppConfigUnreadable():
            return {"phase": "APP_CONFIG_UNREADABLE", "reason": "unreadable"}


def _fields(end: Ended) -> dict[str, object]:
    out: dict[str, object] = {}
    if end.app is not None:
        out |= _app_fields(end.app)
        if end.engine is not None:
            out["engine"] = end.engine.reason
        return out
    match end.workspace:
        case None:
            out["phase"] = "NO_WORKSPACE"
        case Openable():  # pragma: no cover (an Openable target is opened; kept for a boot without an opener)
            out["phase"] = "READY"
        case WorkspaceOpened():
            out["phase"] = "READY"
        case OpenFailed(cause=cause):
            out |= {"phase": "NOT_OPENED", "reason": _open_reason(cause)}
        case LedgerUnavailable(reason=reason):
            out |= {"phase": "LEDGER_UNAVAILABLE", "reason": reason}
        case ConfigInvalid(reason=reason):
            out |= {"phase": "WS_CONFIG_INVALID", "reason": reason}
        case Newer():
            out["phase"] = "NEWER_WORKSPACE"
        case Blocked(cause=cause):
            out |= {
                "phase": "RECOVERY_BLOCKED",
                "reason": cause.reason if isinstance(cause, Blocking) else "not_listed",
            }
    if end.engine is not None:
        out["engine"] = end.engine.reason
    return out


def _open_reason(cause: object) -> str:
    """The open's failure as a closed reason for the log (never a path, INV-23)."""
    match cause:
        case NotOpened(error=err) | Failed(error=err):
            return str(err.code).lower()
        case EncryptedFile():
            return "encrypted"
        case NotLoadable(why=why):
            return why
        case NotPrepared():
            return "not_prepared"
        case CacheOnShare():
            return "cache_on_share"
        case CloudOnly():
            return "cloud_unavailable"
        case HoldsAppFolder():
            return "app_folder"
        case NotRecorded():
            return "not_recorded"
        case _:  # pragma: no cover (the failure's union is closed)
            return "internal"
