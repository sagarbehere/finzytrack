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
   judges it (`app.boot.core.boot_end`), publishes the end once and logs `boot.ended`;
6. the bind and the handshake: the API answers from then on, `GET /api/boot` with `RECOVERING` until step 5 ends.

The thread waits for the ticket without a time limit: the job ends, or `EngineJobs.close()` answers it
(`ENGINE_UNAVAILABLE {closing}`). It is a daemon, so it never holds the process's exit. A probe that raises is the
thread's one catch-all (ARCHITECTURE.md §6.3): logged `boot.internal_error`, and the target reported unavailable
(`unreadable`), never a boot that stays `RECOVERING`. **Limit:** a target on a drive that never answers holds the
probe's `stat`, so the boot stays `RECOVERING` (Quit still works).
"""

from __future__ import annotations

import threading
import traceback
from collections.abc import Callable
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
    Recovering,
    boot_end,
)
from app.platform.engine_jobs.recovery import Blocking
from app.platform.engine_jobs.scheduler import Done, Failed, Outcome
from app.platform.observability import EventSink
from app.platform.observability.events import BOOT_ENDED, BOOT_INTERNAL_ERROR, BOOT_REGISTRY_REFUSED
from app.workspaces.format.assess import ConfigInvalid, LedgerUnavailable, Look, Newer, Openable, WorkspaceProbe

type Probe = Callable[[Path], WorkspaceProbe]


class Answer(Protocol):
    """A job's ticket (`scheduler.JobTicket`): its outcome once the job has ended."""

    def wait(self, timeout: float | None = None) -> Outcome | None: ...


class BootStatus(Protocol):
    """What the API reads (`app.api.ApiContainer.boot`): the published state, without waiting."""

    def state(self) -> BootState: ...


class Boot:
    """The boot's published state (`state()`: one reference, replaced once) and the thread that ends it."""

    __slots__ = ("_app", "_ended", "_log", "_on_recovered", "_probe", "_started", "_state", "_target")

    def __init__(
        self,
        target: Path | None,
        *,
        probe: Probe,
        log: EventSink,
        on_recovered: Callable[[Outcome], object] | None = None,
        app: AppProblem | None = None,
    ) -> None:
        self._target = target
        self._app = app
        self._on_recovered = on_recovered
        self._probe = probe
        self._log = log
        self._state: BootState = Recovering()
        self._ended = threading.Event()
        self._started = threading.Lock()

    def state(self) -> BootState:
        return self._state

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
        outcome = recovery if isinstance(recovery, Done | Failed) else recovery.wait()
        if outcome is None:  # pragma: no cover (a wait without a time limit returns the outcome)
            return
        if self._on_recovered is not None:
            self._on_recovered(outcome)  # the open-workspace record's run (S0179), before the target is probed
        end = self._end(outcome)
        self._state = end
        self._ended.set()
        self._log(BOOT_ENDED, **_fields(end))

    def _end(self, outcome: Outcome) -> Ended:
        target = self._target
        if self._app is not None:  # no workspace opens on a refused registry: never probed
            return boot_end(outcome, None if target is None else str(target), None, self._app)
        if target is None:
            return boot_end(outcome, None, None)
        try:
            probe = self._probe(target)
        except Exception as exc:  # noqa: BLE001 (the boot thread's catch-all, ARCHITECTURE.md §6.3)
            self._log(
                BOOT_INTERNAL_ERROR,
                exception_type=type(exc).__name__,
                exception="".join(traceback.format_exception(exc)),
            )
            probe = WorkspaceProbe(Look("unreadable"))  # judged like a folder the system would not show
        return boot_end(outcome, str(target), probe)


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
        case Openable():
            out["phase"] = "READY"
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
