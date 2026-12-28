"""The open-workspace record: which workspace is open, whether a switch is closing it, and whether an open may be
recorded (ADR-0063 decisions 1 and 2; engine-jobs §8.1, §9.1, §9.2; INV-28, INV-31, INV-32; S0179). Pure.

`transition(record, event) -> Step(record, effects)` is the server's table for the user container's one
open-workspace record (ARCHITECTURE §2.5, §7 "Workspace open / switch"). Its shell is
`app.workspaces.open_workspace.OpenWorkspace`. The phases:

- `Shut(recovery, switching)`: no workspace is open. `recovery` is the recover-all of this shut period: `NotRun`,
  `RecoveryRunning(run)` or `RecoveryRan(run, outcome)`. A close always starts a new period with `NotRun`, so the
  recover-all of before the close never counts (§9.1 steps 4-6: Back, Retry and Reopen recover first).
- `Serving(key)`: the open workspace, served. An open whose mirror could not be published is refused before it reaches
  the record (S0205; owner, 2026-12-01: "W1: refuse the open (Recommended)"; ADR-0015 amendment), so there is no
  `WARMING` phase: a stale published generation refuses saves in the engine's own gate (publish.md §7).
- `Closing(key)`: a switch is closing it (§9.1 steps 2-4): no request is served; Stay returns to `Serving`.

The rules, each a must-not-pass test in `tests/workspaces/test_open_record.py`:

1. **No open without a recover-all since the last close** (INV-32; §8.1 "The open of the target starts only after
   every journal has been recovered or marked blocking"): `WorkspaceLoaded` is accepted only in `Shut(RecoveryRan)`.
2. **No open that the recover-all blocks** (§8.1 "Afterwards"): `recovery.blocking_for` on that run's outcome, with
   the workspace's key and lineage and no ledger-set keys, must be empty. INV-32 (reworded 2026-11-29, S0180) blocks
   no workspace through a file it shares, so an open names none (S0184 dropped `WorkspaceLoaded.ledger_keys`). A run
   that never listed, failed or left no report blocks every open (fail closed, INV-22). The boot checks it too before
   it submits the open (`app.boot.core.boot_end`), and the engine's open refuses a workspace with an `.open` journal
   of its key or lineage; this is the record's own refusal, so no open is ever recorded past it.
3. **One open workspace** (INV-31): no open while one is open or closing.
4. **Recovery only while none is open** (ADR-0063 decision 2; INV-31): `RecoveryStarted` only in `Shut`, and one run
   at a time. `RecoveryFinished` counts only for the run in progress (a stale run's end is refused).

A refused event changes nothing and has the one effect `Refused(reason)`. An accepted open has `ToldOpened(key)` (the
shell tells its listeners the opened ledger's root and lineage with it, `OpenedLedger`, S0205), an
accepted close `ToldClosed()`, a switch from an open workspace `ToldClosing(key)` (the queue's quiesce, §9.1 step 2;
S0187) and Stay `ToldStayed(key)`: the shell tells the queue and the plan store (§3 "Admission", ADR-0063 decision 1
step 3). The gate's answer for a key is `access(phase, key, registered)` (ADR-0018, ADR-0063 decision 1): only the
open workspace is served; while a switch is under way no key is (`NotOpen {None, switching: true}`), and the
answer never names another workspace to serve instead.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, Literal

from app.domain.errors import DomainError
from app.platform.engine_jobs.recovery import Report, blocking_for
from app.platform.engine_jobs.scheduler import Done, Failed, Outcome
from app.workspaces.access import Access, Current, NotOpen, Open, Unknown, WorkspaceKey

type RefusalReason = Literal[
    "not_recovered",  # no recover-all ran in this shut period (INV-32)
    "recovery_running",  # the recover-all of this period has not ended (INV-32), or a second one asked for
    "blocked",  # the recover-all's outcome blocks this workspace's open (§8.1 "Afterwards")
    "workspace_open",  # a workspace is open (INV-31)
    "closing",  # a switch is closing the open workspace (INV-31)
    "switching",  # a switch is already under way
    "not_closing",  # Stay or the close, with no workspace closing
    "not_switching",  # the end of a switch, with none under way
    "stale_run",  # the end of a recover-all that is not this period's run in progress
    "app_problem",  # the app's registry is one this app may not write (`assess_app`; the shell's refusal, S0184)
]

# -- phases -----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class NotRun:
    """No recover-all has begun since the last close (or since start)."""


@dataclass(frozen=True, slots=True)
class RecoveryRunning:
    run: int


@dataclass(frozen=True, slots=True)
class RecoveryRan:
    run: int
    outcome: Outcome


type Recovery = NotRun | RecoveryRunning | RecoveryRan


@dataclass(frozen=True, slots=True)
class Shut:
    recovery: Recovery
    switching: bool


@dataclass(frozen=True, slots=True)
class Serving:
    key: WorkspaceKey


@dataclass(frozen=True, slots=True)
class Closing:
    key: WorkspaceKey


type Phase = Shut | Serving | Closing


@dataclass(frozen=True, slots=True)
class OpenRecord:
    """`runs`: the number of the latest recover-all begun (0: none yet); each run gets the next number. `recovered`:
    the outcome of the latest recover-all that ended (None: none yet), kept while a workspace is open, so a switch's
    read-only assessment knows which journals that run left blocking (S0188; §9.1 step 1)."""

    phase: Phase
    runs: int
    recovered: Outcome | None


def initial() -> OpenRecord:
    """The record at start: no workspace open, no recover-all yet."""
    return OpenRecord(Shut(NotRun(), switching=False), 0, None)


# -- events -----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RecoveryStarted:
    """A recover-all job is about to be submitted (the boot's, a switch's, a Retry's, a Back's, a Reopen's)."""


@dataclass(frozen=True, slots=True)
class RecoveryFinished:
    run: int
    outcome: Outcome


@dataclass(frozen=True, slots=True)
class WorkspaceLoaded:
    """The open job has ended for `key` with its mirror published or found fresh: `lineage` the manifest's, `root` the
    ledger's root the open loaded (S0205: the workspace container's focus check rebuilds that root)."""

    key: WorkspaceKey
    lineage: str | None
    root: str
    folder: str | None = None
    """The workspace folder the open loaded, its canonical path (S1509: its `.finzytrack/rules/` are read by Import);
    None in tests of the record alone."""


@dataclass(frozen=True, slots=True)
class OpenedLedger:
    """What the record's listeners are told with an accepted open (S0205): the ledger's root and lineage the open
    loaded, so the workspace container's focus check queues its rebuild for exactly that ledger, and the workspace
    folder (S1509), whose `.finzytrack/` holds the workspace's rules."""

    root: str
    lineage: str | None
    folder: str | None = None


@dataclass(frozen=True, slots=True)
class SwitchStarted:
    """The target has been assessed and needs nothing from the user: the quiesce begins (§9.1 step 2)."""


@dataclass(frozen=True, slots=True)
class Stay:
    """The user's Stay while the current workspace is closing (§9.1 step 3)."""


@dataclass(frozen=True, slots=True)
class CurrentClosed:
    """None of the closing workspace's jobs is queued or running: it closes (§9.1 step 4)."""


@dataclass(frozen=True, slots=True)
class SwitchStopped:
    """The switch ended on its cancelled, failed or blocked screen (§9.1 step 6, §9.2)."""


type Event = RecoveryStarted | RecoveryFinished | WorkspaceLoaded | SwitchStarted | Stay | CurrentClosed | SwitchStopped

# -- effects ----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RecoveryAccepted:
    run: int


@dataclass(frozen=True, slots=True)
class ToldOpened:
    key: WorkspaceKey


@dataclass(frozen=True, slots=True)
class ToldClosed:
    pass


@dataclass(frozen=True, slots=True)
class ToldClosing:
    """The quiesce of `key` begins (§9.1 step 2; S0187): the queue refuses its new jobs and drops what loses nothing."""

    key: WorkspaceKey


@dataclass(frozen=True, slots=True)
class ToldStayed:
    """Stay before `key` closed (§9.1 step 3; S0187): the queue admits its jobs again."""

    key: WorkspaceKey


@dataclass(frozen=True, slots=True)
class Refused:
    reason: RefusalReason


type Effect = RecoveryAccepted | ToldOpened | ToldClosed | ToldClosing | ToldStayed | Refused


@dataclass(frozen=True, slots=True)
class Step:
    record: OpenRecord
    effects: tuple[Effect, ...] = ()


def _refuse(r: OpenRecord, reason: RefusalReason) -> Step:
    return Step(r, (Refused(reason),))


# -- rules ------------------------------------------------------------------------------------------------------------


def _busy(phase: Serving | Closing) -> RefusalReason:
    return "workspace_open" if isinstance(phase, Serving) else "closing"


def _recovery_started(r: OpenRecord, e: RecoveryStarted) -> Step:
    match r.phase:
        case Shut(recovery=RecoveryRunning()):
            return _refuse(r, "recovery_running")
        case Shut() as shut:
            run = r.runs + 1
            return Step(
                replace(r, phase=replace(shut, recovery=RecoveryRunning(run)), runs=run), (RecoveryAccepted(run),)
            )
        case Serving() | Closing() as busy:
            return _refuse(r, _busy(busy))


def _recovery_finished(r: OpenRecord, e: RecoveryFinished) -> Step:
    match r.phase:
        case Shut(recovery=RecoveryRunning(run=run)) as shut if run == e.run:
            return Step(replace(r, phase=replace(shut, recovery=RecoveryRan(run, e.outcome)), recovered=e.outcome))
        case _:
            return _refuse(r, "stale_run")


def report_source(outcome: Outcome) -> Report | DomainError | None:
    """What `blocking_for` judges for a recover-all's outcome: its report, its error, or None for a value that is not
    a report (every open blocked: fail closed). The switcher's list reads an outcome the same way (S0196)."""
    match outcome:
        case Done(value=Report() as report):
            return report
        case Failed(error=err):
            return err
        case Done():
            return None


def _blocks(outcome: Outcome, e: WorkspaceLoaded) -> bool:
    source = report_source(outcome)
    # INV-32 (reworded 2026-11-29, S0180): the save's own workspace (key, lineage) is blocked, not one through a file
    # it shares, so an open names no ledger-set keys (engine-jobs §8.1 "Afterwards")
    return bool(blocking_for(source, workspace_key=e.key, lineage=e.lineage, ledger_keys=()))


def _loaded(r: OpenRecord, e: WorkspaceLoaded) -> Step:
    match r.phase:
        case Serving() | Closing() as busy:
            return _refuse(r, _busy(busy))
        case Shut(recovery=recovery):
            pass
    match recovery:
        case NotRun():
            return _refuse(r, "not_recovered")
        case RecoveryRunning():
            return _refuse(r, "recovery_running")
        case RecoveryRan(outcome=outcome):
            if _blocks(outcome, e):
                return _refuse(r, "blocked")
            return Step(replace(r, phase=Serving(e.key)), (ToldOpened(e.key),))


def _switch_started(r: OpenRecord, e: SwitchStarted) -> Step:
    match r.phase:
        case Serving(key=key):
            return Step(replace(r, phase=Closing(key)), (ToldClosing(key),))
        case Shut(switching=False) as shut:
            return Step(replace(r, phase=replace(shut, switching=True)))  # a switch with no workspace open
        case Shut() | Closing():
            return _refuse(r, "switching")


def _stay(r: OpenRecord, e: Stay) -> Step:
    match r.phase:
        case Closing(key=key):
            return Step(replace(r, phase=Serving(key)), (ToldStayed(key),))
        case _:
            return _refuse(r, "not_closing")


def _closed(r: OpenRecord, e: CurrentClosed) -> Step:
    match r.phase:
        case Closing():
            return Step(replace(r, phase=Shut(NotRun(), switching=True)), (ToldClosed(),))
        case _:
            return _refuse(r, "not_closing")


def _switch_stopped(r: OpenRecord, e: SwitchStopped) -> Step:
    match r.phase:
        case Shut() as shut:
            return Step(replace(r, phase=replace(shut, switching=False)))
        case Serving():
            return _refuse(r, "not_switching")
        case Closing():
            return _refuse(r, "closing")  # only Stay ends a switch before the close


type Handler = Callable[[OpenRecord, Any], Step]

HANDLERS: tuple[tuple[type, Handler], ...] = (
    (RecoveryStarted, _recovery_started),
    (RecoveryFinished, _recovery_finished),
    (WorkspaceLoaded, _loaded),
    (SwitchStarted, _switch_started),
    (Stay, _stay),
    (CurrentClosed, _closed),
    (SwitchStopped, _switch_stopped),
)


def transition(record: OpenRecord, event: Event) -> Step:
    for kind, handler in HANDLERS:
        if type(event) is kind:
            return handler(record, event)
    msg = f"{type(event).__name__} is not an event of the open-workspace record"
    raise TypeError(msg)


def access(phase: Phase, key: str, *, registered: bool) -> Access:
    """The gate's answer for `key` (ADR-0018, ADR-0063 decision 1; INV-28)."""
    if not registered:
        return Unknown()
    match phase:
        case Serving(key=open_key) if open_key == key:
            return Open(open_key)
        case Serving(key=open_key):
            return NotOpen(open_key, switching=False)
        case Closing():
            return NotOpen(None, switching=True)
        case Shut(switching=switching):
            return NotOpen(None, switching=switching)


def current(phase: Phase) -> Current:
    """The open workspace and whether a switch is under way, as the gate would answer any registered key (S0228:
    `workspaces.current`; the same phases as `access`)."""
    match phase:
        case Serving(key=open_key):
            return Current(open_key, switching=False)
        case Closing():
            return Current(None, switching=True)
        case Shut(switching=switching):
            return Current(None, switching=switching)
