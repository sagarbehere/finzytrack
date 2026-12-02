"""The switch's shell (ADR-0063 decision 1 steps 2-6 and its amendments; engine-jobs §3, §4, §8.1 "Afterwards",
§9.1; INV-28, INV-29, INV-31, INV-32; S0188, BL-0102, BL-0154): one per user container (`platform/state_registry.py`),
behind `POST /api/workspaces/{key}/open`, `GET /api/switch`, `POST /api/switch/stay` and `POST /api/switch/cancel`.

`Switcher` runs the switch's table (`app.workspaces.switch`) under one lock, carries out its effects on the
open-workspace record (`app.workspaces.open_workspace.OpenWorkspace`) and the engine job scheduler, and runs each
switch on a thread of its own. The order, each step the table's:

1. **The request** (`request`, on an API worker thread): refused before anything while the app's registry is refused
   (the boot's app problem, its own code; S0183's verifier), for a key the registry does not know
   (`WORKSPACE_UNKNOWN`), while the boot or another switch is under way (`OPEN_UNDER_WAY`), and after the switch
   broke (`SWITCH_BROKEN`, fail-stop below), and while the app is quitting (`ENGINE_UNAVAILABLE {closing}`, S0189).
   The target and the open workspace (`previous`) are named by their registry rows. A Reopen is the open workspace's
   own key; Back is the previous workspace's key; Retry is the same key again (ADR-0063's amendments: each recovers
   first). **A blocked screen's action** (S0191): `confirm` names an offer of the latest recover-all the
   record holds for a journal that blocks the target, on the target's screen (`recovery_actions.resolve` by the
   target's key and its folder's lineage, read before the lock; under the lock, before `Requested`: no run can end in
   between); none: `CONFIRMATION_CHANGED`, nothing started. Else it is a Retry whose recover-all runs that action first
   (step 4), and its outcome (`acted`) is set with the undone notices once the run's outcome is in the record, carried
   to the end (or the broken screen) and logged (`recovery.action`); an end before the close says `NOT_DONE`.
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

**Fail-stop** (ARCHITECTURE.md §6.3; table rule 6; S0188 round 2, owner 2026-11-30: "Fail-stop (Recommended)", ADR-0063
amendment of that date): an unexpected exception in a switch's step marks the switch `Broken` at once, before the lock
is let go: inside a step under the lock (`_critical`: the table's effects, the close's check) the mark is set in that
same critical section, so a Stay, a Cancel or a request waiting on the lock meets "broken", never the stale phase; a
raise on the switch's thread outside the lock (the assessment, the wait for its recover-all, the judgement, the open) is
marked by the thread's catch-all, which takes the lock and marks. Only the live switch is marked (round 3 V3, owner
2026-11-30: "Mark only the live switch (Recommended)"): each mark names the switch whose step raised (its thread's
serial; the API's Stay and Cancel act for the current switch) and the table refuses it once that switch has ended or a
later one is current, so a raise after a Stay that came first, after a real end (its `switch.ended` log included), or on
a stayed switch's leftover thread while a new switch runs only logs, and "stayed" or "opened" stays true. The raise is
logged `switch.internal_error` either way. From then on the switch refuses Stay and Cancel (they answer the broken
state) and every new switch (`SWITCH_BROKEN`), and `GET /api/switch` shows the broken end: "Something went wrong inside
Finzytrack. The switch did not finish. Quit Finzytrack and open it again." (`msg:switch.broken`), with no claim about
either workspace. The switch repairs nothing and guesses no outcome: the record, the queue and the window stay where the
raise left them, and the gate answers from the record (a workspace the record still serves is served; one closing or
closed is refused `WORKSPACE_NOT_OPEN {switching: true}`). An open already under way when another thread sets the mark
(a Cancel whose step raised while the switch's thread is in `opener.open`) may still finish: the record accepts the
target and "last opened" is written after it (INV-29 holds: the record accepts before the registry's write), the screen
stays broken, and the window, still held, keeps the target's jobs out until the restart, which opens the target. The
undone notices are shown only from this switch's recover-all once it has finished and the record holds its outcome
(`_Switch.notices`, set after `finish_recovery`), never from an earlier run or one still in progress. **Limits:** until
the app restarts it does nothing more for workspaces: no switch, and a job that waits behind the switch's window (or of
a workspace the queue does not hold) waits until the quit, which answers it (`EngineJobs.close`); the restart runs the
normal boot (S0184), which undoes interrupted saves and opens the workspace opened last. An undo the switch's
recover-all did is not reported when the switch broke before that run's outcome reached the record and its notices were
read (the run then goes on unreported; the boot's recover-all after the restart finds the journal already undone). A
raise in the scheduler's own step after it queued the switch's recover-all is answered `Failed(ENGINE_UNAVAILABLE
closing)` by `EngineJobs._ask`: the switch takes its run as failed and ends "not opened" with Retry while the queued
recover-all may still run and undo a save no screen reports. The app quitting during a quiesce: the switch's thread
stops waiting and the switch stays under way (every request is refused then).
"""

from __future__ import annotations

import threading
import time
import traceback
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass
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
from app.platform.engine_jobs.recovery_actions import Acted, Offer, acted_of, never_ran, resolve
from app.platform.engine_jobs.scheduler import Done, EngineJobs, Failed, JobTicket, Outcome
from app.platform.engine_jobs.text import JobText, describe, switch_text
from app.platform.errors import EngineUnavailableDetails, ErrorCode, error
from app.platform.observability import EventSink
from app.platform.observability.events import ACTION_REFUSALS, RECOVERY_ACTION, SWITCH_ENDED, SWITCH_INTERNAL_ERROR
from app.workspaces.access import WorkspaceKey
from app.workspaces.format.assess import Openable, WorkspaceProbe, assess_workspace
from app.workspaces.format.manifest import Manifest
from app.workspaces.format.registry import Row
from app.workspaces.open_record import (
    CurrentClosed,
    Serving,
    Shut,
    Stay,
    SwitchStarted,
    SwitchStopped,
)
from app.workspaces.open_record import Refused as RecordRefused
from app.workspaces.open_workspace import OpenWorkspace
from app.workspaces.switch import (
    Assessing,
    BeginQuiesce,
    Broke,
    Broken,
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
    """One switch's own facts: its recover-all's run and job ticket, and `notices`, the undone notices of that run once
    it has finished and the record holds its outcome (fail-stop shows these, never an earlier run's); `offer`: the
    blocked screen's action the press confirmed (S0191), run first in that recover-all; `acted`: what it did, set with
    `notices`."""

    serial: int
    offer: Offer | None = None
    run: int | None = None
    ticket: JobTicket | Failed | None = None
    notices: tuple[str, ...] = ()
    acted: Acted | None = None


class _Stopped(Exception):
    """Raised out of `_critical` once the switch is marked broken."""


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

    def wait(self, timeout: float | None = None) -> Ending | Broken | None:
        """The latest switch's end, or `Broken`, once no switch is under way (None if `timeout` passed first); for
        tests."""
        with self._changed:
            self._changed.wait_for(lambda: isinstance(self._state.phase, Idle | Broken), timeout)
        phase = self._state.phase
        return phase.last if isinstance(phase, Idle) else phase if isinstance(phase, Broken) else None

    # -- the user's requests (API worker threads) -------------------------------------------------------------------

    def request(self, key: str, *, retry: bool = False, confirm: str | None = None) -> SwitchView:
        """Start a switch to the registered workspace `key` (the module's step 1); raises the refusal's error.
        `confirm`: the id of a blocked screen's offer (S0191): a Retry with that action first, refused
        `CONFIRMATION_CHANGED` unless the latest recover-all the record holds still offers it (`_offer`)."""
        if self._app_problem is not None:
            raise app_problem_error(self._app_problem)
        if not self._registry.registered(key):
            raise error(ErrorCode.WORKSPACE_UNKNOWN)
        if not isinstance(self._boot.state(), Ended):
            raise error(ErrorCode.OPEN_UNDER_WAY)
        if self._jobs.quitting():  # S0189: the app is quitting; a switch would close the open workspace for nothing
            raise error(ErrorCode.ENGINE_UNAVAILABLE, EngineUnavailableDetails(reason="closing"))
        lineage = None if confirm is None else self._lineage(key)
        with self._lock:
            if isinstance(self._state.phase, Broken):
                raise error(ErrorCode.SWITCH_BROKEN)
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
            offer = None if confirm is None else self._offer(record.recovered, confirm, target.key, lineage)
            self._step(
                Requested(target, previous, retry or offer is not None, None if offer is None else never_ran(offer))
            )
            serial = self._state.serials
            self._switch = _Switch(serial, offer)
        threading.Thread(target=self._drive, args=(serial,), name="switch", daemon=True).start()
        return self.view()

    def _lineage(self, key: str) -> str | None:
        """The lineage of the folder of the registered workspace `key` (S0191 round 1 V1), read before the switch's
        lock (a probe of a slow drive never holds it); a folder changed between this read and the press only narrows
        what `_offer` finds (the assessment reads it again)."""
        target = self._target(key)
        return None if target is None else target_lineage(safe_probe(self._probe, Path(target.folder), self._log))

    @staticmethod
    def _offer(recovered: Outcome | None, confirm: str, target: str, lineage: str | None) -> Offer:
        """The offer `confirm` names in the latest recover-all the record holds (S0191), among the journals that block
        the workspace `target` with `lineage` and on its screen (round 1 V1, INV-28: the action never retargets), in
        the same step as the request (the switch's lock, phase `Idle`: no run can end before the switch starts, and
        the boot has ended); else `CONFIRMATION_CHANGED`: what the user saw no longer holds, so nothing starts."""
        match recovered:
            case Done(value=Report() as report):
                offer = resolve(report, confirm, target=target, lineage=lineage)
            case _:
                offer = None
        if offer is None:
            raise error(ErrorCode.CONFIRMATION_CHANGED)
        return offer

    def stay(self) -> SwitchView:
        """Stay (§9.1 step 3): ends the switch before the close; refused by the table after it, and while broken
        (nothing happens)."""
        self._feed(StayPressed())
        return self.view()

    def cancel(self) -> SwitchView:
        """Cancel the switch's own job (§4, §9.1 step 3); nothing when it has none, or while broken."""
        self._feed(CancelPressed())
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
        self._jobs.exclusive_began()  # §3: from the close on, only the switch's own jobs start
        if closes_current:
            self._record.handle(CurrentClosed())
        run = self._record.begin_recovery()
        if isinstance(run, RecordRefused):  # pragma: no cover (the record is shut after the close)
            sw.ticket = Failed(error(ErrorCode.INTERNAL))
            return None
        sw.run = run
        actions = () if sw.offer is None else (sw.offer.action,)
        sw.ticket = self._jobs.submit(recover_all_spec(), recover_all_work(self._app_local_data, actions))
        return JobQueued(serial, sw.ticket.id) if isinstance(sw.ticket, JobTicket) else None

    def _ended_now(self) -> None:
        phase = self._state.phase
        if isinstance(phase, Idle) and phase.last is not None:
            closed = "no" if isinstance(phase.last.end, NeedsUser | Stayed) else "yes"
            self._log(SWITCH_ENDED, outcome=_outcome_name(phase.last.end), closed=closed)

    def _target(self, key: str) -> Target | None:
        row = next((r for r in self._registry.rows() if r.key == key), None)
        return None if row is None else Target(WorkspaceKey(row.key), row.folder, display_name(row))

    def _feed(self, event: Event, serial: int | None = None) -> bool:
        """One table step under the lock for switch `serial` (None: the current one, the API's Stay and Cancel); False
        when refused, or when it raised (the switch is then broken if it was still under way)."""
        try:
            with self._critical(serial):
                return self._step(event)
        except _Stopped:
            return False

    @contextmanager
    def _critical(self, serial: int | None = None) -> Generator[None]:
        """The switch's lock, held for switch `serial` (None: the current one); an exception inside marks that switch
        broken before the lock is let go if it is still under way (fail-stop, the module's docstring), then `_Stopped`
        is raised."""
        with self._lock:
            try:
                yield
            except Exception as exc:
                self._break(exc, self._state.serials if serial is None else serial)
                raise _Stopped from exc

    def _break(self, exc: Exception, serial: int) -> None:
        """Under the lock: mark switch `serial` broken if it is the live one (the table refuses a `Broke` after its
        end or of an earlier switch: V3), then log the raise; the mark comes before anything that can raise again.
        The notices are the current switch's (`request` sets `_switch` with the serial, under the lock)."""
        sw = self._switch
        broke = Broke(serial, sw.notices, sw.acted) if sw is not None else Broke(serial, ())
        self._state = transition(self._state, broke).state
        with self._changed:
            self._changed.notify_all()
        self._internal(exc)

    def _mine(self, serial: int, kind: type) -> bool:
        phase = self._state.phase
        return isinstance(phase, kind) and getattr(phase, "serial", None) == serial

    # -- the switch's thread ----------------------------------------------------------------------------------------

    def _drive(self, serial: int) -> None:
        try:
            self._run(serial)
        except _Stopped:  # marked broken in the critical section that raised
            pass
        except Exception as exc:  # noqa: BLE001 (the switch thread's catch-all, ARCHITECTURE.md §6.3)
            with self._lock:
                self._break(exc, serial)

    def _run(self, serial: int) -> None:
        phase = self._state.phase
        if not isinstance(phase, Assessing) or phase.serial != serial:
            return
        problem = self._assess(phase)
        self._feed(TargetReady(serial) if problem is None else TargetNeedsUser(serial, problem), serial)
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
        if target is None:  # broken meanwhile (a raise in a Cancel's step); else only this thread leaves Recovering
            return
        probe = safe_probe(self._probe, Path(target.folder), self._log)
        notices = undone_notices(outcome, self._registry.rows(), target.folder, target.key, target_lineage(probe))
        acted = None if sw.offer is None else acted_of(outcome, sw.offer)
        sw.notices, sw.acted = notices, acted  # the run has finished and the record holds it (never refused stale)
        if sw.offer is not None and acted is not None:
            self._log_action(sw.offer, acted)
        self._feed(self._judge(serial, target, outcome, probe, notices, acted), serial)
        if not self._mine(serial, Opening) or self._manifest is None:
            return
        manifest = self._manifest[1]
        end = self._opener.open(
            target.folder, manifest, outcome, on_queued=lambda job: self._feed(JobQueued(serial, job), serial)
        )
        self._feed(OpenEnded(serial, self._opened(end)), serial)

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
            with self._critical(serial):
                if not self._mine(serial, Quiescing) or self._jobs.closed():
                    return False
                state = self._jobs.status().queue
                if quiet(state):
                    return self._step(Quiet(serial)) and self._mine(serial, Recovering)
                if not state.closing:  # the queue is not quiescing the record's workspace: keep it open
                    self._step(StayPressed())
                    return False

    def _judge(
        self,
        serial: int,
        target: Target,
        outcome: Outcome,
        probe: WorkspaceProbe,
        notices: tuple[str, ...],
        acted: Acted | None,
    ) -> Event:
        """§9.1 step 6's judgement on the recovered files, the boot's (`boot_end`): go on to the open, or end here."""
        if isinstance(outcome, Failed) and outcome.error.code == ErrorCode.JOB_CANCELLED:
            return RecoveredEnded(serial, Cancelled(), notices, acted)
        judged = boot_end(outcome, target.folder, probe, key=target.key)
        workspace = judged.workspace
        if isinstance(workspace, Openable):
            self._manifest = (serial, workspace.manifest)
            return RecoveredReady(serial, notices, acted)
        return RecoveredEnded(serial, NotOpened(workspace, judged.engine), notices, acted)

    def _log_action(self, offer: Offer, acted: Acted) -> None:
        """ADR-0063: "The action is logged" (S0191): content-free; the files only as debug detail."""
        files = list(offer.files)
        fields: dict[str, object] = {"action": acted.kind, "outcome": acted.outcome, "files": len(files)}
        if acted.reason is not None:
            fields["reason"] = acted.reason if acted.reason in ACTION_REFUSALS else "other"
        fields["paths"] = ", ".join([*files, *([acted.removes] if acted.removes else [])])
        self._log(RECOVERY_ACTION, **fields)

    def _opened(self, end: WorkspaceOpened | OpenFailed | Blocked) -> Opened | Cancelled | NotOpened:
        match end:
            case WorkspaceOpened(key=key, recorded=recorded, drives=drives):
                if self._jobs.status().queue.open_workspace != key:  # Q1: a closed scheduler took no open
                    self._record.handle(SwitchStarted())
                    self._record.handle(CurrentClosed())
                    closing = EngineUnavailableDetails(reason="closing")
                    return NotOpened(OpenFailed(Failed(error(ErrorCode.ENGINE_UNAVAILABLE, closing))))
                return Opened(WorkspaceKey(key), recorded, drives)
            case OpenFailed(cause=Failed(error=err)) if err.code == ErrorCode.JOB_CANCELLED:
                return Cancelled()
            case OpenFailed() | Blocked():
                return NotOpened(end)

    def _internal(self, exc: Exception) -> None:
        self._log(
            SWITCH_INTERNAL_ERROR, exception_type=type(exc).__name__, exception="".join(traceback.format_exception(exc))
        )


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
