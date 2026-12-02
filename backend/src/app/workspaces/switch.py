"""The switch's table (ADR-0063 decision 1 steps 2-6 and its amendments "Back always recovers first" and "Retry too";
engine-jobs §3, §4, §9.1; INV-28, INV-29, INV-31, INV-32; S0188, BL-0102, BL-0154). Pure.

`transition(state, event) -> Step(state, effects)` decides the order of one switch; its shell
(`app.workspaces.switching.Switcher`) runs it on the switch's own thread and the API's threads, carries out the
effects and feeds back what it observed. The open-workspace record (`app.workspaces.open_record`) keeps its own
guarantees under it (no open before a recover-all since the last close, none past a blocking journal, one open
workspace); this table keeps the switch's: what may happen in which step, and which screen a switch ends on.

The phases (one switch at a time; each has a `serial`, so an observation of an earlier switch is refused `stale`):
- `Idle(last)`: no switch under way; `last` is how the latest one ended (its screen), None before the first;
- `Assessing`: the target is assessed read-only (§9.1 step 1); Stay ends the switch, nothing has changed;
- `Quiescing`: A is quiesced (step 2; the record's `SwitchStarted`); Stay ends the switch and A stays open (step 3);
- `Recovering`: A has closed (step 4), the switch's window is open and its `recover_all` runs (step 5); no Stay any
  more; Cancel cancels its job (§4);
- `Opening`: the target is judged on the recovered files and opened (step 6); Cancel cancels the open job.
- `Broken`: the switch met an unexpected exception and did not finish (rule 6); it stays so until the app restarts.

A press of a blocked screen's action (S0191) is told on every end: an end before the close (the assessment, Stay) says
it was not done (`Requested.offered`, round 1 V2), an end after it says what the switch's recover-all reports.

The rules, each a must-not-pass test in `tests/workspaces/test_switch.py`:
1. **One switch at a time**: `Requested` only in `Idle`.
2. **A closes only on its own switch's quiet** (INV-31; S0187 verifier F1): `Quiet(serial)` is accepted only in
   `Quiescing` of that serial, and is the only way to `CloseAndRecover` a workspace that was open. The shell feeds it
   in the same step, under its lock, as its check that the queue is quiet, so Stay and the close never interleave.
3. **Stay only before the close** (§9.1 step 3): accepted in `Assessing` and `Quiescing`; after the close it is
   refused `closed` (the switch's own job is the user's to cancel instead).
4. **No open before the switch's recovery has ended** (INV-32): `Opening` follows only `RecoveredReady`; the window
   ends (`Finish`) only once the close has happened, on every end after it.
5. **Every end names its screen's actions** (`actions`): before the close, Retry, and Stay while a workspace is open
   (none is offered Back: the workspace it would go back to is the open one, which Stay keeps); after it, Retry, and
   Back to the previous workspace when there was one other than the target (a Reopen's Back is its Retry).
6. **Fail-stop** (`Broke(serial)`; S0188 round 2, owner 2026-11-30, ADR-0063 amendment of that date): when the shell
   meets an unexpected exception in a step of switch `serial` it ends that switch `Broken`, from any phase under way,
   under its lock in the step that raised; from then on every event is refused `broken` (Stay, Cancel, a new switch, a
   late observation) until the app restarts. The table claims no end for it: the switch did not finish
   (`app.boot.switching`). Only the live switch is marked (round 3 V3, owner 2026-11-30: "Mark only the live switch
   (Recommended)"): a `Broke` after the switch ended, or of an earlier switch, is refused `stale`, so an end that
   happened ("stayed", "opened") stays true.

A refused event changes nothing and has the one effect `Refused(reason)`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, Literal

from app.platform.engine import OpenDrive
from app.platform.engine_jobs.recovery_actions import Acted
from app.platform.errors import EngineUnavailableDetails
from app.workspaces.access import WorkspaceKey

type Action = Literal["stay", "retry", "back"]
type RefusalReason = Literal[
    "switching",  # a switch is already under way (rule 1)
    "stale",  # an observation of another switch, or of another step of this one, or a raise after the end (rule 6)
    "closed",  # Stay after the current workspace has closed (rule 3)
    "not_switching",  # Stay with no switch under way
    "nothing_to_cancel",  # Cancel while the switch has no job of its own queued or running
    "broken",  # the switch met an unexpected exception: nothing more until the app restarts (rule 6)
]


@dataclass(frozen=True, slots=True)
class Target:
    """A registered workspace: its key, its folder as the registry holds it, and its name for the user."""

    key: WorkspaceKey
    folder: str
    name: str


# -- how a switch ends ------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Opened:
    """The target is open and served (`key`: the key it opened with); `recorded`: "last opened" written; `drives`: the
    kinds of drive without the swap its ledger's folders are on, for the open's notice (S0212, BL-0166)."""

    key: WorkspaceKey
    recorded: bool
    drives: tuple[OpenDrive, ...] = ()


@dataclass(frozen=True, slots=True)
class Stayed:
    """Stay before the close: the current workspace (if any) stays open; nothing was recorded."""


@dataclass(frozen=True, slots=True)
class NeedsUser:
    """The target's read-only assessment needs the user (§9.1 step 1): `problem` is its assessment (not `Openable`)
    or the last recover-all's block (`app.boot.core.Blocked`); the current workspace is untouched."""

    problem: object


@dataclass(frozen=True, slots=True)
class Cancelled:
    """The switch's own job was cancelled after the close ("Switch cancelled.", §11)."""


@dataclass(frozen=True, slots=True)
class NotOpened:
    """After the close the target did not open: `problem` is its assessment on the recovered files, `Blocked`, or
    `OpenFailed`; `engine` the recover-all's engine problem (the screen's words follow it, as the boot's)."""

    problem: object
    engine: EngineUnavailableDetails | None = None


type End = Opened | Stayed | NeedsUser | Cancelled | NotOpened


@dataclass(frozen=True, slots=True)
class Ending:
    """A switch's end and what its screen shows: the target, the workspace open before it (None: none), the end and
    the undone notices of its recover-all; `acted`: what the blocked screen's action pressed for it did (S0191)."""

    target: Target
    previous: Target | None
    end: End
    notices: tuple[str, ...]
    acted: Acted | None = None


def actions(ending: Ending) -> frozenset[Action]:
    """The screen's actions (rule 5)."""
    match ending.end:
        case Opened() | Stayed():
            return frozenset()
        case NeedsUser():
            return frozenset({"stay", "retry"} if ending.previous is not None else {"retry"})
        case Cancelled() | NotOpened():
            prev = ending.previous
            back = prev is not None and prev.key != ending.target.key
            return frozenset({"retry", "back"} if back else {"retry"})


# -- phases -----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Idle:
    last: Ending | None


@dataclass(frozen=True, slots=True)
class Assessing:
    serial: int
    target: Target
    previous: Target | None
    retry: bool
    offered: Acted | None = None


@dataclass(frozen=True, slots=True)
class Quiescing:
    serial: int
    target: Target
    previous: Target | None
    offered: Acted | None = None


@dataclass(frozen=True, slots=True)
class Recovering:
    serial: int
    target: Target
    previous: Target | None
    job: int | None


@dataclass(frozen=True, slots=True)
class Opening:
    serial: int
    target: Target
    previous: Target | None
    job: int | None
    notices: tuple[str, ...]
    acted: Acted | None = None


@dataclass(frozen=True, slots=True)
class Broken:
    """The switch met an unexpected exception and did not finish (rule 6): `target` and `previous` of the switch under
    way then, `notices` the undone notices of its recover-all if that run had finished and the record held its
    outcome; `acted` the same run's action outcome, under the same condition (S0191)."""

    target: Target
    previous: Target | None
    notices: tuple[str, ...]
    acted: Acted | None = None


type Under = Assessing | Quiescing | Recovering | Opening
type Phase = Idle | Under | Broken


@dataclass(frozen=True, slots=True)
class SwitchState:
    """`serials`: the latest switch's serial (0: none yet)."""

    phase: Phase
    serials: int


def initial() -> SwitchState:
    return SwitchState(Idle(None), 0)


# -- events -----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Requested:
    """`POST /api/workspaces/{key}/open`: `previous` is the open workspace (None: none); `retry`: the user's Retry,
    so a block the last recover-all left does not stop the close (recover-all runs again first); `offered`: for a
    press of a blocked screen's action (S0191), what its end says of the action if the switch ends before the close
    (round 1 V2: `NOT_DONE`, the action runs only in the switch's recover-all)."""

    target: Target
    previous: Target | None
    retry: bool
    offered: Acted | None = None


@dataclass(frozen=True, slots=True)
class TargetReady:
    serial: int


@dataclass(frozen=True, slots=True)
class TargetNeedsUser:
    serial: int
    problem: object


@dataclass(frozen=True, slots=True)
class StayPressed:
    pass


@dataclass(frozen=True, slots=True)
class Quiet:
    """None of A's jobs is queued or running, seen by the switch `serial` in the step that feeds this (rule 2)."""

    serial: int


@dataclass(frozen=True, slots=True)
class JobQueued:
    serial: int
    job: int


@dataclass(frozen=True, slots=True)
class RecoveredReady:
    """The switch's recover-all has ended and the target may be opened (`notices`: the undone notices; `acted`: its
    action's outcome, S0191)."""

    serial: int
    notices: tuple[str, ...]
    acted: Acted | None = None


@dataclass(frozen=True, slots=True)
class RecoveredEnded:
    """The switch's recover-all has ended and the switch ends here: cancelled, or the target blocked or unavailable."""

    serial: int
    end: Cancelled | NotOpened
    notices: tuple[str, ...]
    acted: Acted | None = None


@dataclass(frozen=True, slots=True)
class OpenEnded:
    serial: int
    end: Opened | Cancelled | NotOpened


@dataclass(frozen=True, slots=True)
class CancelPressed:
    pass


@dataclass(frozen=True, slots=True)
class Broke:
    """The shell met an unexpected exception in a step of switch `serial` (rule 6); `notices`: those of the switch's
    finished recover-all, if any; `acted` its action's outcome, under the same condition (S0191)."""

    serial: int
    notices: tuple[str, ...]
    acted: Acted | None = None


type Event = (
    Requested
    | TargetReady
    | TargetNeedsUser
    | StayPressed
    | Quiet
    | JobQueued
    | RecoveredReady
    | RecoveredEnded
    | OpenEnded
    | CancelPressed
    | Broke
)

# -- effects ----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Assess:
    """The shell's thread assesses the target of switch `serial` (§9.1 step 1)."""

    serial: int


@dataclass(frozen=True, slots=True)
class BeginQuiesce:
    """The record's `SwitchStarted`: no key is served from now on; an open workspace is quiesced (S0187)."""


@dataclass(frozen=True, slots=True)
class CloseAndRecover:
    """The switch's window opens (§3), the current workspace closes (`closes_current`: the record's
    `CurrentClosed`), and the switch's recover-all is numbered by the record and queued (§9.1 steps 4-5)."""

    serial: int
    closes_current: bool


@dataclass(frozen=True, slots=True)
class TellStay:
    """The record's `Stay`: the current workspace serves again (§9.1 step 3)."""


@dataclass(frozen=True, slots=True)
class CancelJob:
    job: int


@dataclass(frozen=True, slots=True)
class Finish:
    """The switch's window ends; unless `opened`, the record's `SwitchStopped` (it ends on its screen)."""

    opened: bool


@dataclass(frozen=True, slots=True)
class Refused:
    reason: RefusalReason


type Effect = Assess | BeginQuiesce | CloseAndRecover | TellStay | CancelJob | Finish | Refused


@dataclass(frozen=True, slots=True)
class Step:
    state: SwitchState
    effects: tuple[Effect, ...] = ()


def _refuse(s: SwitchState, reason: RefusalReason) -> Step:
    return Step(s, (Refused(reason),))


def _ended(
    s: SwitchState, p: Under, end: End, notices: tuple[str, ...] = (), acted: Acted | None = None
) -> SwitchState:
    return replace(s, phase=Idle(Ending(p.target, p.previous, end, notices, acted)))


# -- rules ------------------------------------------------------------------------------------------------------------


def _requested(s: SwitchState, e: Requested) -> Step:
    if not isinstance(s.phase, Idle):
        return _refuse(s, "switching")
    serial = s.serials + 1
    return Step(SwitchState(Assessing(serial, e.target, e.previous, e.retry, e.offered), serial), (Assess(serial),))


def _ready(s: SwitchState, e: TargetReady) -> Step:
    match s.phase:
        case Assessing(serial=serial, target=target, previous=None) if serial == e.serial:
            return Step(
                replace(s, phase=Recovering(serial, target, None, None)),
                (BeginQuiesce(), CloseAndRecover(serial, closes_current=False)),
            )
        case Assessing(serial=serial, target=target, previous=previous, offered=offered) if serial == e.serial:
            return Step(replace(s, phase=Quiescing(serial, target, previous, offered)), (BeginQuiesce(),))
        case _:
            return _refuse(s, "stale")


def _needs_user(s: SwitchState, e: TargetNeedsUser) -> Step:
    match s.phase:
        case Assessing(serial=serial) as p if serial == e.serial:
            return Step(_ended(s, p, NeedsUser(e.problem), acted=p.offered))
        case _:
            return _refuse(s, "stale")


def _stay(s: SwitchState, e: StayPressed) -> Step:
    match s.phase:
        case Assessing() as p:
            return Step(_ended(s, p, Stayed(), acted=p.offered))
        case Quiescing() as p:
            return Step(_ended(s, p, Stayed(), acted=p.offered), (TellStay(),))
        case Recovering() | Opening():
            return _refuse(s, "closed")
        case Idle():
            return _refuse(s, "not_switching")
        case Broken():  # pragma: no cover (`transition` refuses every event while broken)
            return _refuse(s, "broken")


def _quiet(s: SwitchState, e: Quiet) -> Step:
    match s.phase:
        case Quiescing(serial=serial, target=target, previous=previous) if serial == e.serial:
            return Step(
                replace(s, phase=Recovering(serial, target, previous, None)),
                (CloseAndRecover(serial, closes_current=True),),
            )
        case _:
            return _refuse(s, "stale")


def _queued(s: SwitchState, e: JobQueued) -> Step:
    match s.phase:
        case Recovering(serial=serial) | Opening(serial=serial) as p if serial == e.serial:
            return Step(replace(s, phase=replace(p, job=e.job)))
        case _:
            return _refuse(s, "stale")


def _recovered_ready(s: SwitchState, e: RecoveredReady) -> Step:
    match s.phase:
        case Recovering(serial=serial, target=target, previous=previous) if serial == e.serial:
            return Step(replace(s, phase=Opening(serial, target, previous, None, e.notices, e.acted)))
        case _:
            return _refuse(s, "stale")


def _recovered_ended(s: SwitchState, e: RecoveredEnded) -> Step:
    match s.phase:
        case Recovering(serial=serial) as p if serial == e.serial:
            return Step(_ended(s, p, e.end, e.notices, e.acted), (Finish(opened=False),))
        case _:
            return _refuse(s, "stale")


def _open_ended(s: SwitchState, e: OpenEnded) -> Step:
    match s.phase:
        case Opening(serial=serial, notices=notices, acted=acted) as p if serial == e.serial:
            return Step(_ended(s, p, e.end, notices, acted), (Finish(opened=isinstance(e.end, Opened)),))
        case _:
            return _refuse(s, "stale")


def _cancel(s: SwitchState, e: CancelPressed) -> Step:
    match s.phase:
        case Recovering(job=int() as job) | Opening(job=int() as job):
            return Step(s, (CancelJob(job),))
        case _:
            return _refuse(s, "nothing_to_cancel")


def _broke(s: SwitchState, e: Broke) -> Step:
    match s.phase:
        case (
            Assessing(serial=serial)
            | Quiescing(serial=serial)
            | Recovering(serial=serial)
            | Opening(serial=serial) as p
        ) if serial == e.serial:
            return Step(replace(s, phase=Broken(p.target, p.previous, e.notices, e.acted)))
        case _:  # V3: ended, or another switch's: the shell only logs the raise
            return _refuse(s, "stale")


type Handler = Callable[[SwitchState, Any], Step]

HANDLERS: tuple[tuple[type, Handler], ...] = (
    (Requested, _requested),
    (TargetReady, _ready),
    (TargetNeedsUser, _needs_user),
    (StayPressed, _stay),
    (Quiet, _quiet),
    (JobQueued, _queued),
    (RecoveredReady, _recovered_ready),
    (RecoveredEnded, _recovered_ended),
    (OpenEnded, _open_ended),
    (CancelPressed, _cancel),
    (Broke, _broke),
)


def transition(state: SwitchState, event: Event) -> Step:
    if isinstance(state.phase, Broken):  # rule 6: nothing more until the app restarts
        return _refuse(state, "broken")
    for kind, handler in HANDLERS:
        if type(event) is kind:
            return handler(state, event)
    msg = f"{type(event).__name__} is not an event of the switch"
    raise TypeError(msg)
