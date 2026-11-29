"""The switch's shell (ADR-0063 decision 1 steps 2-6 and its amendments; engine-jobs §3, §4, §8.1 "Afterwards",
§9.1; INV-28, INV-29, INV-31, INV-32; S0188, BL-0102, BL-0154): one per user container (`platform/state_registry.py`),
behind `POST /api/workspaces/{key}/open`, `GET /api/switch`, `POST /api/switch/stay` and `POST /api/switch/cancel`.

`Switcher` runs the switch's table (`app.workspaces.switch`) under one lock, carries out its effects on the
open-workspace record (`app.workspaces.open_workspace.OpenWorkspace`) and the engine job scheduler, and runs each
switch on a thread of its own. The order, each step the table's:

1. **The request** (`request`, on an API worker thread): refused before anything while the app's registry is refused
   (the boot's app problem, its own code; S0183's verifier), for a key the registry does not know
   (`WORKSPACE_UNKNOWN`), and while the boot or another switch is under way (`OPEN_UNDER_WAY`). The target and the
   open workspace (`previous`) are named by their registry rows. A Reopen is the open workspace's own key; Back is the
   previous workspace's key; Retry is the same key again (ADR-0063's amendments: each recovers first).
2. **The read-only assessment** (§9.1 step 1; the switch's thread): the cheap probe and `assess_workspace` of the
   target's folder, and while a workspace is open and the user has not asked to Retry, the latest recover-all's
   report (the record's `recovered`) by the target's key and lineage: a journal of the target that run left blocking
   is still there, since no save of a workspace that is not open writes one. A target that needs the user ends the
   switch here (`NeedsUser`): the current workspace stays open and untouched, nothing recorded (INV-29), with Stay and
   Retry. A Retry skips the report (the user asks to try again: recover-all runs again before any open).
3. **The quiesce** (§9.1 step 2): the record's `SwitchStarted` (S0187). The switch's thread waits for the queue's
   quiet (`EngineJobs.wait_quiet`), then, **under the switch's lock, checks again that the queue is quiet and feeds
   `Quiet(serial)`**: Stay and a new switch go through the same lock, so a quiet seen before a Stay, or by an earlier
   switch, closes nothing (S0187 verifier F1). Stay before that tells the record `Stay`; the scheduler queues again a
   background rebuild the quiesce dropped (S0187's limit).
4. **The close and recover-all** (§9.1 steps 4-5; `CloseAndRecover`, one step under the lock): the switch's window
   opens (`exclusive_began`, after the quiesce, never before it: a wait for quiet inside the window would wait for a
   kept save that cannot start there), the record's `CurrentClosed` (fed from the switch's thread, never the
   scheduler's: S0179 Q2), the record numbers the switch's recover-all (`begin_recovery`), and its job is queued
   (`recover_all_work`). Its outcome goes to the record (`finish_recovery`) before anything else.
5. **The judgement and the open** (§9.1 step 6): the boot's own (`app.boot.core.boot_end`, `undone_notices`,
   `app.boot.opening.BootOpener`; EP-23): the probe again on the recovered files, the block check by key and lineage,
   then the open job (`identify`, the app's folders, the vet, the engine's open), the record (`WorkspaceLoaded`), then
   "last opened" (INV-29: only after the record accepted). A recover-all or an open cancelled by the switch's Cancel
   ends "Switch cancelled." (§11); any other failure ends `NotOpened` with Retry and Back.
6. **The end** (`Finish`): the window ends on every path after the close, and the record's `SwitchStopped` unless the
   target opened. **After an accepted open the queue must hold the target** (S0179 verifier Q1): a scheduler that has
   closed (the app quitting) cannot take an open, so the record is closed again and the switch ends `NotOpened`.

**Cancel** (`cancel`) cancels the switch's own job only (`EngineJobs.cancel`, §4: queued behind other work, a running
open, a running recover-all before or after its listing); its outcome comes back through the job's ticket. A Cancel
of recover-all after its listing marks the journal in hand `cancelled` and the run goes on (§4, §8.1), so the switch
goes on to the open unless that journal is the target's.

`view` reads the published state without the lock (the API's `GET /api/switch`), with the job's text (`msg:waiting_for`,
`msg:still_working`, Cancel offered where the table's Cancel would act) and, while closing, the switching text.

**The thread's catch-all** (ARCHITECTURE.md §6.3; S0188 round 1): an exception in a switch's thread is logged
`switch.internal_error`, and the switch ends from where **the record** stands, never from the switch's own phase (an
effect can raise after the record moved on and before the switch's phase did). In order, each step logged and passed
over if it raises too:
1. a recover-all of this switch still in progress in the record ends with its job's own outcome (waited for outside
   the lock; the user's Cancel still reaches it), else failed (fail closed, INV-32): no run stays in progress;
2. the record is put back to a phase with no switch in it: `Closing` after this switch's own recover-all (the "close
   it again" of an open the switch could not keep) closes; `Closing` before it is Stay; `Shut` mid-switch gets
   `SwitchStopped`; then every listener is told the record's phase again (`OpenWorkspace.retell`: a listener that
   raised left the queue apart from the record);
3. the switch's window ends if `exclusive_began` was asked for (tracked per switch, so an end never misses it);
4. the end is read from the record: the target serving after this switch's recover-all is `Opened` ("last opened"
   recorded when the target's row changed since before the open); the workspace open before the switch serving is
   `Stayed`; anything else, with nothing open before too, is `NotOpened(INTERNAL)` with Retry (and Back when a
   workspace was open). The notices are always the record's latest recover-all outcome's (`undone_notices`) when
   this switch's run ended, so an undone save is never reported as unchanged.
The table ends the switch with that end (`Aborted`). **Limits:** a second raise inside the catch-all leaves that step
undone (logged); a `submit` that raises after it queued its job is a job the switch never learns of; the app quitting
during a quiesce: the switch's thread stops waiting and the switch stays under way (every request is refused then).
"""

from __future__ import annotations

import threading
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

from app.boot.core import (
    AppProblem,
    Blocked,
    Ended,
    OpenFailed,
    WorkspaceOpened,
    app_problem_error,
    boot_end,
    display_name,
    target_lineage,
    undone_notices,
)
from app.boot.sequence import BootStatus, Opener, Probe, safe_probe
from app.domain.errors import DomainError
from app.platform.engine_jobs.queue import quiet
from app.platform.engine_jobs.recovery import Report, blocking_for, recover_all_spec, recover_all_work
from app.platform.engine_jobs.scheduler import Done, EngineJobs, Failed, JobTicket, Outcome
from app.platform.engine_jobs.text import JobText, describe, switch_text
from app.platform.errors import EngineUnavailableDetails, ErrorCode, error
from app.platform.observability import EventSink
from app.platform.observability.events import SWITCH_ENDED, SWITCH_INTERNAL_ERROR
from app.workspaces.access import WorkspaceKey
from app.workspaces.format.assess import Openable, assess_workspace
from app.workspaces.format.manifest import Manifest
from app.workspaces.format.registry import Row
from app.workspaces.open_record import (
    Closing,
    CurrentClosed,
    RecoveryRunning,
    Serving,
    Shut,
    Stay,
    SwitchStarted,
    SwitchStopped,
)
from app.workspaces.open_record import Refused as RecordRefused
from app.workspaces.open_workspace import OpenWorkspace
from app.workspaces.switch import (
    Aborted,
    Assessing,
    BeginQuiesce,
    CancelJob,
    Cancelled,
    CancelPressed,
    CloseAndRecover,
    Effect,
    End,
    Ending,
    Event,
    Finish,
    Idle,
    JobQueued,
    NeedsUser,
    NotOpened,
    Opened,
    OpenEnded,
    Opening,
    Quiescing,
    Quiet,
    RecoveredEnded,
    RecoveredReady,
    Recovering,
    Refused,
    Requested,
    Stayed,
    StayPressed,
    SwitchState,
    Target,
    TargetNeedsUser,
    TargetReady,
    TellStay,
    initial,
    transition,
)


class Rows(Protocol):
    """The workspace registry as the switch reads it (`app.workspaces.registry.WorkspaceRegistry`)."""

    def rows(self) -> tuple[Row, ...]: ...

    def registered(self, key: str) -> bool: ...


@dataclass(frozen=True, slots=True)
class SwitchView:
    """What `GET /api/switch` words: the table's state, the switch's own job's text while it has one, the switching
    text while the current workspace closes."""

    state: SwitchState
    job: JobText | None
    closing_text: str | None


@dataclass(slots=True)
class _Switch:
    """One switch's own facts, which the catch-all reads with the record: `runs`, the record's run count at the
    request (a later run is this switch's); `window`, whether `exclusive_began` was asked for (the window must end);
    its recover-all's run and job ticket; `opened_before`, the target's "last opened" before the open (whether an open
    the catch-all finds was recorded)."""

    serial: int
    runs: int
    window: bool = False
    run: int | None = None
    ticket: JobTicket | Failed | None = None
    opened_before: datetime | None = None


class Switcher:
    """The switch's shell (the module's docstring)."""

    __slots__ = (
        "_app_local_data",
        "_app_problem",
        "_boot",
        "_changed",
        "_jobs",
        "_lock",
        "_log",
        "_manifest",
        "_monotonic",
        "_opener",
        "_probe",
        "_quiet_seen",
        "_record",
        "_registry",
        "_state",
        "_switch",
    )

    def __init__(
        self,
        *,
        jobs: EngineJobs,
        record: OpenWorkspace,
        registry: Rows,
        opener: Opener,
        boot: BootStatus,
        probe: Probe,
        app_local_data: Path,
        log: EventSink,
        app_problem: AppProblem | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        quiet_seen: Callable[[int], object] | None = None,
    ) -> None:
        self._jobs = jobs
        self._record = record
        self._registry = registry
        self._opener = opener
        self._boot = boot
        self._probe = probe
        self._app_local_data = app_local_data
        self._log = log
        self._app_problem = app_problem
        self._monotonic = monotonic
        self._quiet_seen = quiet_seen  # tests: a switch's thread pauses here after its wait for quiet (F1's shape)
        self._state = initial()
        self._lock = threading.Lock()
        self._changed = threading.Condition()
        self._switch: _Switch | None = None
        self._manifest: tuple[int, Manifest] | None = None

    # -- reads ------------------------------------------------------------------------------------------------------

    def state(self) -> SwitchState:
        return self._state

    def view(self) -> SwitchView:
        state = self._state
        status = self._jobs.status()
        job: JobText | None = None
        closing: str | None = None
        match state.phase:
            case Recovering(job=int() as job_id) | Opening(job=int() as job_id):
                job = describe(status, job_id, self._monotonic())
            case Quiescing():
                closing = switch_text(status, switching=True)
            case _:
                pass
        return SwitchView(state, job, closing)

    def wait(self, timeout: float | None = None) -> Ending | None:
        """The latest switch's end once no switch is under way (None if `timeout` passed first); for tests."""
        with self._changed:
            self._changed.wait_for(lambda: isinstance(self._state.phase, Idle), timeout)
        phase = self._state.phase
        return phase.last if isinstance(phase, Idle) else None

    # -- the user's requests (API worker threads) -------------------------------------------------------------------

    def request(self, key: str, *, retry: bool = False) -> SwitchView:
        """Start a switch to the registered workspace `key` (the module's step 1); raises the refusal's error."""
        if self._app_problem is not None:
            raise app_problem_error(self._app_problem)
        if not self._registry.registered(key):
            raise error(ErrorCode.WORKSPACE_UNKNOWN)
        if not isinstance(self._boot.state(), Ended):
            raise error(ErrorCode.OPEN_UNDER_WAY)
        with self._lock:
            if not isinstance(self._state.phase, Idle):
                raise error(ErrorCode.OPEN_UNDER_WAY)
            record = self._record.record()
            match record.phase:
                case Serving(key=open_key):
                    previous = self._target(open_key)
                    if previous is None:  # RT-F4: no product code forgets a row yet; never take it for "none open"
                        raise error(ErrorCode.INTERNAL)
                case Shut(switching=False):
                    previous = None
                case _:  # a close under way outside a switch (the boot's not-recorded path)
                    raise error(ErrorCode.OPEN_UNDER_WAY)
            target = self._target(key)
            if target is None:  # pragma: no cover (checked above; a forget in between)
                raise error(ErrorCode.WORKSPACE_UNKNOWN)
            self._step(Requested(target, previous, retry))
            serial = self._state.serials
            self._switch = _Switch(serial, record.runs)
        threading.Thread(target=self._drive, args=(serial,), name="switch", daemon=True).start()
        return self.view()

    def stay(self) -> SwitchView:
        """Stay (§9.1 step 3): ends the switch before the close; refused by the table after it (nothing happens)."""
        with self._lock:
            self._step(StayPressed())
        return self.view()

    def cancel(self) -> SwitchView:
        """Cancel the switch's own job (§4, §9.1 step 3); nothing when it has none."""
        with self._lock:
            self._step(CancelPressed())
        return self.view()

    # -- the table and its effects (under the lock) -----------------------------------------------------------------

    def _step(self, event: Event) -> bool:
        """One table step, its effects and the steps they call for; False when the table refused the event (stale, or
        not now: nothing changed)."""
        follow: list[Event] = [event]
        first = True
        accepted = True
        while follow:
            before = self._state
            step = transition(before, follow.pop(0))
            if first:
                accepted = not any(isinstance(e, Refused) for e in step.effects)
                first = False
            for effect in step.effects:  # carried out before the state is published (a reader of `view` sees a
                more = self._carry(effect)  # phase only once its record and queue steps are done)
                if more is not None:
                    follow.append(more)
            self._state = step.state
            if not isinstance(before.phase, Idle) and isinstance(step.state.phase, Idle):
                self._ended_now()
        with self._changed:
            self._changed.notify_all()
        return accepted

    def _carry(self, effect: Effect) -> Event | None:
        match effect:
            case BeginQuiesce():
                self._record.handle(SwitchStarted())
            case CloseAndRecover(serial=serial, closes_current=closes):
                return self._close_and_recover(serial, closes_current=closes)
            case TellStay():
                self._record.handle(Stay())
            case CancelJob(job=job):
                self._jobs.cancel(job)
            case Finish(opened=opened):
                self._jobs.exclusive_ended()
                if self._switch is not None:
                    self._switch.window = False
                if not opened:
                    self._record.handle(SwitchStopped())
            case _:  # Assess (the thread's), Refused
                pass
        return None

    def _close_and_recover(self, serial: int, *, closes_current: bool) -> Event | None:
        sw = self._switch
        if sw is None or sw.serial != serial:  # pragma: no cover (set by the request under the same lock)
            msg = "a close for a switch the shell does not hold"
            raise AssertionError(msg)
        sw.window = True  # before the call: a raise inside it still ends the window
        self._jobs.exclusive_began()  # §3: from the close on, only the switch's own jobs start
        if closes_current:
            self._record.handle(CurrentClosed())
        run = self._record.begin_recovery()
        if isinstance(run, RecordRefused):  # pragma: no cover (the record is shut after the close)
            sw.ticket = Failed(error(ErrorCode.INTERNAL))
            return None
        sw.run = run
        sw.ticket = self._jobs.submit(recover_all_spec(), recover_all_work(self._app_local_data))
        return JobQueued(serial, sw.ticket.id) if isinstance(sw.ticket, JobTicket) else None

    def _ended_now(self) -> None:
        phase = self._state.phase
        if isinstance(phase, Idle) and phase.last is not None:
            closed = "no" if isinstance(phase.last.end, NeedsUser | Stayed) else "yes"
            self._log(SWITCH_ENDED, outcome=_outcome_name(phase.last.end), closed=closed)

    def _target(self, key: str) -> Target | None:
        row = next((r for r in self._registry.rows() if r.key == key), None)
        return None if row is None else Target(WorkspaceKey(row.key), row.folder, display_name(row))

    def _feed(self, event: Event) -> bool:
        with self._lock:
            return self._step(event)

    def _mine(self, serial: int, kind: type) -> bool:
        phase = self._state.phase
        return isinstance(phase, kind) and getattr(phase, "serial", None) == serial

    # -- the switch's thread ----------------------------------------------------------------------------------------

    def _drive(self, serial: int) -> None:
        try:
            self._run(serial)
        except Exception as exc:  # noqa: BLE001 (the switch thread's catch-all, ARCHITECTURE.md §6.3)
            self._internal(exc)
            self._abort(serial)

    def _run(self, serial: int) -> None:
        phase = self._state.phase
        if not isinstance(phase, Assessing) or phase.serial != serial:
            return
        problem = self._assess(phase)
        self._feed(TargetReady(serial) if problem is None else TargetNeedsUser(serial, problem))
        if self._mine(serial, Quiescing) and not self._close_when_quiet(serial):
            return
        if not self._mine(serial, Recovering):
            return
        sw = self._switch
        if sw is None or sw.serial != serial or sw.ticket is None:  # pragma: no cover (set by the close's step)
            return
        ticket = sw.ticket
        outcome = ticket if isinstance(ticket, Failed) else ticket.wait()
        if outcome is None:  # pragma: no cover (a wait without a time limit returns the outcome)
            return
        if sw.run is not None:
            self._record.finish_recovery(sw.run, outcome)  # INV-32: the record holds it before any open
        target = self._state.phase.target if isinstance(self._state.phase, Recovering) else None
        if target is None:  # pragma: no cover (only this thread leaves Recovering)
            return
        self._feed(self._judge(serial, target, outcome))
        if not self._mine(serial, Opening) or self._manifest is None:
            return
        manifest = self._manifest[1]
        sw.opened_before = self._last_opened(target.key)
        end = self._opener.open(
            target.folder, manifest, outcome, on_queued=lambda job: self._feed(JobQueued(serial, job))
        )
        self._feed(OpenEnded(serial, self._opened(end)))

    def _assess(self, phase: Assessing) -> object | None:
        """§9.1 step 1, read-only: None when the target may be opened, else what needs the user."""
        target = phase.target
        probe = safe_probe(self._probe, Path(target.folder), self._log)
        assessed = assess_workspace(target.folder, probe)
        if not isinstance(assessed, Openable):
            return assessed
        last = self._record.record().recovered
        if phase.previous is None or phase.retry or last is None:
            return None  # nothing open to keep with Stay, or the user's Retry: recover-all runs first anyway
        source: Report | DomainError | None
        match last:
            case Done(value=Report() as report):
                source = report
            case Failed(error=err):
                source = err
            case Done():
                source = None
        blockers = blocking_for(source, workspace_key=target.key, lineage=target_lineage(probe), ledger_keys=())
        return Blocked(blockers[0]) if blockers else None

    def _close_when_quiet(self, serial: int) -> bool:
        """§9.1 steps 2-4: wait for the queue's quiet, then close in one step under the lock (rule 2 of the table);
        False when the switch ended meanwhile (Stay) or the app is quitting."""
        while True:
            self._jobs.wait_quiet()
            if self._quiet_seen is not None:
                self._quiet_seen(serial)
            with self._lock:
                if not self._mine(serial, Quiescing) or self._jobs.closed():
                    return False
                state = self._jobs.status().queue
                if quiet(state):
                    return self._step(Quiet(serial)) and self._mine(serial, Recovering)
                if not state.closing:  # the queue is not quiescing the record's workspace: keep it open
                    self._step(StayPressed())
                    return False

    def _judge(self, serial: int, target: Target, outcome: Outcome) -> Event:
        """§9.1 step 6's judgement on the recovered files, the boot's (`boot_end`): go on to the open, or end here."""
        probe = safe_probe(self._probe, Path(target.folder), self._log)
        notices = undone_notices(outcome, self._registry.rows(), target.folder, target.key, target_lineage(probe))
        if isinstance(outcome, Failed) and outcome.error.code == ErrorCode.JOB_CANCELLED:
            return RecoveredEnded(serial, Cancelled(), notices)
        judged = boot_end(outcome, target.folder, probe, key=target.key)
        workspace = judged.workspace
        if isinstance(workspace, Openable):
            self._manifest = (serial, workspace.manifest)
            return RecoveredReady(serial, notices)
        return RecoveredEnded(serial, NotOpened(workspace, judged.engine), notices)

    def _opened(self, end: WorkspaceOpened | OpenFailed | Blocked) -> Opened | Cancelled | NotOpened:
        match end:
            case WorkspaceOpened(key=key, mirror=mirror, recorded=recorded):
                if self._jobs.status().queue.open_workspace != key:  # Q1: a closed scheduler took no open
                    self._record.handle(SwitchStarted())
                    self._record.handle(CurrentClosed())
                    closing = EngineUnavailableDetails(reason="closing")
                    return NotOpened(OpenFailed(Failed(error(ErrorCode.ENGINE_UNAVAILABLE, closing))))
                return Opened(WorkspaceKey(key), mirror, recorded)
            case OpenFailed(cause=Failed(error=err)) if err.code == ErrorCode.JOB_CANCELLED:
                return Cancelled()
            case OpenFailed() | Blocked():
                return NotOpened(end)

    def _abort(self, serial: int) -> None:
        """The thread's catch-all: settle the record and the window, then end the switch as the record stands (the
        module's docstring, steps 1-4)."""
        sw = self._switch
        if sw is None or sw.serial != serial:  # pragma: no cover (set by the request before the thread starts)
            return
        outcome = self._own_outcome(sw)  # step 1's outcome, outside the lock (Cancel still reaches the job)
        with self._lock:
            phase = self._state.phase
            if isinstance(phase, Idle) or phase.serial != serial:
                return
            self._guarded(lambda: self._end_run(sw, outcome))
            self._guarded(lambda: self._unswitch(sw))
            self._guarded(self._record.retell)
            if sw.window:
                self._guarded(self._jobs.exclusive_ended)
                sw.window = False
            end: End = _internal()
            notices: tuple[str, ...] = ()
            try:
                end, notices = self._read_end(phase, sw)
            except Exception as exc:  # noqa: BLE001 (a raise inside the catch-all: logged, the end stays INTERNAL)
                self._internal(exc)
            self._step(Aborted(serial, end, notices))

    def _own_outcome(self, sw: _Switch) -> Outcome | None:
        """The outcome of this switch's recover-all while the record still holds its run in progress, else None."""
        match self._record.record().phase:
            case Shut(recovery=RecoveryRunning(run=run)) if run == sw.run:
                pass
            case _:
                return None
        if isinstance(sw.ticket, JobTicket):
            try:
                return sw.ticket.wait()
            except Exception as exc:  # noqa: BLE001 (the catch-all's; the run then ends failed)
                self._internal(exc)
                return None
        return sw.ticket

    def _end_run(self, sw: _Switch, outcome: Outcome | None) -> None:
        """Step 1: no recover-all of this switch stays in progress in the record."""
        record = self._record.record()
        match record.phase:
            case Shut(recovery=RecoveryRunning(run=run)) if record.runs > sw.runs:
                self._record.finish_recovery(run, outcome if outcome is not None else Failed(error(ErrorCode.INTERNAL)))
            case _:
                pass

    def _unswitch(self, sw: _Switch) -> None:
        """Step 2: the record back to a phase with no switch in it."""
        record = self._record.record()
        if isinstance(record.phase, Closing):
            self._record.handle(CurrentClosed() if record.runs > sw.runs else Stay())
        if isinstance(self._record.record().phase, Shut):
            self._record.handle(SwitchStopped())  # refused (nothing changes) when no switch is marked

    def _read_end(
        self, phase: Assessing | Quiescing | Recovering | Opening, sw: _Switch
    ) -> tuple[End, tuple[str, ...]]:
        """Step 4: the end as the record stands, and the notices of this switch's recover-all if it ended."""
        record = self._record.record()
        ran = record.runs > sw.runs
        notices: tuple[str, ...] = ()
        if ran and record.recovered is not None:
            target = phase.target
            probe = safe_probe(self._probe, Path(target.folder), self._log)
            rows = self._registry.rows()
            notices = undone_notices(record.recovered, rows, target.folder, target.key, target_lineage(probe))
        match record.phase:
            case Serving(key=key, mirror=mirror) if ran:  # only the switch's own open serves after its recover-all
                return Opened(key, mirror, recorded=self._last_opened(key) != sw.opened_before), notices
            case Serving():  # the workspace open before the switch
                return Stayed(), ()
            case _:
                return _internal(), notices

    def _guarded(self, step: Callable[[], object]) -> None:
        try:
            step()
        except Exception as exc:  # noqa: BLE001 (a raise inside the catch-all: logged, the next step still runs)
            self._internal(exc)

    def _internal(self, exc: Exception) -> None:
        self._log(
            SWITCH_INTERNAL_ERROR, exception_type=type(exc).__name__, exception="".join(traceback.format_exception(exc))
        )

    def _last_opened(self, key: str) -> datetime | None:
        return next((r.last_opened for r in self._registry.rows() if r.key == key), None)


def _internal() -> NotOpened:
    return NotOpened(OpenFailed(Failed(error(ErrorCode.INTERNAL))))


def _outcome_name(end: End) -> str:
    match end:
        case Opened():
            return "opened"
        case Stayed():
            return "stayed"
        case NeedsUser():
            return "needs_user"
        case Cancelled():
            return "cancelled"
        case NotOpened():
            return "not_opened"
