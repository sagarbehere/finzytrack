"""The engine job queue's decisions: a pure table (S0053; `design/specs/engine-jobs.md` §3, §4, §5.1, §5.2, §12;
ADR-0064 decisions 1-5 and its amendment of 2026-10-28).

`transition(policy, state, event) -> Step(state, effects)` decides, with no clock, random value, environment or
global (times arrive as events; §12): which job runs next, when an engine may start, who may end a running job, the
commit-point step, and when the quit advice shows. The scheduler shell (BL-0150) runs it on one thread in the user
container (INV-11), feeds every observation in as an event and carries out the effects; until then nothing in the
product calls it. Each rule names its spec line.

- **One engine, one job** (§5.1; ADR-0064 decision 1). `running` holds at most one job; `slot` is the engine:
  `none`, `idle` (alive, ran only parse-only work, may serve the next job), `busy` (the running job's engine) or
  `ending` (we signalled it, or it died, and its group is not drained yet). A job starts only from `none` or `idle`.
  Each spawn gets its own number, carried in `Start` and named by `EngineDied`; a reused engine keeps its number, so
  a death report is never taken for an earlier engine's, and one about an earlier engine changes nothing (§5.3).
- **The engine lock before every fresh engine** (§5.1, §15; simplification B; S0053 verifier round 2, S0058): a
  fresh engine starts only once the sidecar has waited out the engine lock since the last fresh start
  (`engine_lock == "free"`; a fresh start makes it `unchecked` again). The boot waits at once (an engine of an
  earlier session must have ended before this session's first ledger work); later the dispatch asks for a wait when a
  fresh engine is needed, so a plugin's child that left the group holding the lock delays the next engine, with the
  advice, instead of an engine waiting at the lock unseen. A failed wait starts nothing: the jobs that need an engine
  end without one (`NoEngine`), and the next one waits again. A reuse needs no wait.
- **The engine unavailable** (§5.3): the shell feeds `EngineAvailability`
  (the client's bound reached, or an incompatible engine; Try again or the restart window lifts it). Meanwhile no
  job starts; every eligible queued job, waited-for first, and a running job that asks for a fresh engine end without
  one (`NoEngine`), without waiting for the slot.
- **The ordering rule** (§3): when the engine is free, the oldest eligible queued waited-for job starts, else the
  oldest eligible background job. A running job is never interrupted to start another. Eligible: during a switch's,
  a Reopen's or the boot's window (`exclusive`; the boot's opens with `Boot`, "from the start") only its own jobs
  (`owner == "switch"`); otherwise jobs of the open workspace and app-scoped ones (§3; INV-31).
- **Admission** (§3): a job of a workspace that is not open is refused `WORKSPACE_NOT_OPEN` (INV-28); beyond
  `max_queued` queued jobs `ENGINE_QUEUE_FULL` (INV-10); a second queued background `rebuild` or background save of one
  workspace is not queued (`AlreadyQueued`; every job is idempotent at its start, §2: the queued rebuild loads the
  disk when it runs, S0070; the scheduler refuses a second background save with its own `ENGINE_QUEUE_FULL`, never
  the queued job's ticket: ADR-0068 D8. Nothing in the product submits a background save until BL-0177 (M8), which
  builds D8's join; S0168).
- **Cancel** (§4): the job's own requester cancels it, queued (removed; nothing ran) or running (its engine ended with
  reason `cancel`, recorded before the signal, so it is never a stop; §5.2), except past its commit point ("too late").
  **A Cancel only ever ends your own job** (ADR-0068 D7, owner 2026-11-01: "Keep B7 (Recommended)"): a waiting user's
  Cancel removes their queued job and never ends the job running ahead of it; their answer says the earlier work
  cannot be stopped from here (`cannot_stop_ahead`), unless the running job is a read, an open or a recover-all its
  own requester still waits for (theirs to cancel; background work has no such requester).
- **A client that goes away** (§4) cancels its preview, rebuild or BQL; a save, create, copy or open only loses its
  requester ("closing is not a cancel", ADR-0063 decision 1 step 3).
- **The commit point** (§4, §6.1 step 7, §8.2 step 6): the engine sends `gate` and waits; in one step the table
  marks the job past its commit point and answers `Proceed`. A Cancel processed before that step has already ended
  the engine, so its `gate` changes nothing; one after it is "too late".
- **Retire** (§5.1): after a job that ran user code its engine is ended (`retire`); a job may also retire its engine
  and ask for a fresh one mid-job (`RetireEngine`, `EngineNeeded`: a writing job whose engine died reads its outcome,
  §6.6, §8.2).
- **The advice on the timer** (§5.2, §5.4; model finding N3; simplification B): the shell arms a timer with the
  current `epoch` whenever the slot becomes `ending` and at boot; when it fires and the slot is still held by a
  process we signalled (or the engine lock is still waited for), `ShowAdvice` ("Finzytrack cannot stop the earlier
  ledger work. Quit and reopen Finzytrack."), whether or not a job waits. Never for a running job the user merely
  cannot end: that answer comes only to a Cancel.

- **Recover-all goes on per journal** (§4's `recover_all` row, §8.1; S0062): the job reports its listing
  (`RecoveryListed`); after it, its own Cancel ends only its engine (`JournalCancelled`: the journal in hand counts
  `cancelled`, and the job asks for a fresh engine for the next one), before it the Cancel ends the job as for any job
  (nothing is marked). An engine's death during recover-all ends only that engine: the job is not lost, it asks for a
  fresh engine (the journal in hand counts `failed`; before the listing it lists again), after the client's backoff.
  When no engine can be had for it (the engine unavailable, the lock's wait failed), the job is not ended without its
  report: `EngineRefused` tells its work, which marks every journal not yet tried `not_tried` and returns.

- **A save whose engine died is not lost** (§5.3 "a save's outcome is resolved from disk (§6.6)"; S0063): its
  engine ends as `crashed` (a stop) and the job asks for a fresh engine that reads the outcome from disk; when none
  can be had, `EngineRefused` tells its work, which answers without one (the sidecar never reads ledger or journal
  files). The engine's reading of the disk is replayed against the durability model's states in
  `engine/tests/ledger/test_save_conformance.py` (S0064, S0072).

- **The quiesce** (§9.1 steps 2-4, ADR-0063 decision 1 step 3; S0187): `WorkspaceClosing` (the open-workspace record's
  `SwitchStarted`) marks the open workspace A `closing`. From then on every job naming a workspace is refused
  `WORKSPACE_NOT_OPEN` with `switching` (app-scoped work and the switch's own jobs are admitted as before). A's queued
  jobs that lose nothing (`loses_nothing`: a read, or a save nobody confirmed) are dropped, and its running read or
  unconfirmed save before its commit point is ended (reason `cancel`), each answered `Dropped`; a **confirmed** save,
  queued or running, before or past its commit point, stays and finishes. `quiet(state)` says when none of A's jobs is
  queued or running (A may close). `WorkspaceStayed` (Stay) lifts the quiesce; the dropped jobs stay gone.
  `WorkspaceClosed` drops every job of the closed workspace still queued (a caller that closes without quiescing: none
  of them ran) and ends its running read as the quiesce does; a running confirmed save is never ended there either.

- **The quit** (§9.3 steps 2-3, §4 "Quit anyway"; S0189): `QuitStarted` (the app's `POST /api/app/quiesce`) marks the
  queue `quitting`, for good. From then on every new job is refused (`Refused("ENGINE_UNAVAILABLE")`, answered
  `ENGINE_UNAVAILABLE {closing}`), whatever it names, so the work the quit waits for only shrinks. Every queued job that
  loses nothing (`quit_keeps` is False: a read, a save nobody confirmed, an `open`) is dropped, and a running one is
  ended before its commit point (`cancel`), each answered `QuitEnded(may_have_written=False)`; a confirmed save, a
  `create`, a `copy` and a `recover_all` are kept, queued or running, and so is any job past its commit point or
  reading its outcome from disk. `quit_done(state)`: quitting, with no job queued or running (the shell may stop the
  sidecar). `QuitAnyway` removes every queued job (`QuitEnded`, never ran) and the running one, whose engine it ends
  with the reason `quit_anyway` (§5.2: past the commit point only this reason ends it), with `may_have_written` from
  `may_have_written`; it acts only while offered (`quit_offered`) and only on the facts the user confirmed
  (`QuitAnyway.confirmed` equal to `quit_facts` in the same step; round 1, RT-F1), else it changes nothing. Kept jobs
  still start and still get a fresh engine to read their outcome.

Not here yet (BL-0109's later pieces): the screens (BL-0154).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, Final, Literal

TABLE_VERSION: Final = 12  # 2 (S0058): the lock before every fresh engine, the engine unavailable; 3: Try again;
# 4 (S0062): recover-all goes on per journal (Cancel after its listing, a death, no engine); 5 (S0063): a save whose
# engine died reads its outcome from disk in a fresh engine; 6 (S0066) and 7 (S0068): the removed re-check job after a
# save (its history: those journals); 8 (S0070, ADR-0068 D1): that job kind is gone, and the background `rebuild` after
# a save takes its place in every rule; 9 (S0073, ADR-0068 D7): a Cancel ends only its own job; 10 (S0080): a
# `create` or `copy` whose engine died is kept to read its outcome from disk, like a save, and every writing job
# answers itself when no engine can be had for that read (V3); 11 (S0187): the quiesce (`WorkspaceClosing`,
# `WorkspaceStayed`, `Dropped`) and `WorkspaceClosed` dropping the closed workspace's queued jobs; 12 (S0189): the
# quit (`QuitStarted`, `QuitAnyway`, `QuitEnded`, the refusal `ENGINE_UNAVAILABLE` while quitting)
"""Raised whenever a decision changes, so a decision log line (§12; BL-0154) names the table that made it."""

type JobKind = Literal["open", "rebuild", "preview", "save", "bql", "recover_all", "create", "copy"]
type Owner = Literal["user", "app", "switch"]
type Slot = Literal["none", "idle", "busy", "ending"]
type EngineLock = Literal["unchecked", "waiting", "free"]
type EndReason = Literal["cancel", "retire", "crashed", "quit_anyway"]
type RefusalCode = Literal["WORKSPACE_NOT_OPEN", "ENGINE_QUEUE_FULL", "ENGINE_UNAVAILABLE"]
type NoEngineWhy = Literal["unavailable", "lock_failed", "app_folder"]

WRITING: frozenset[JobKind] = frozenset({"save", "create", "copy"})
"""Jobs that write and have a commit point (§1, §4)."""
READS: frozenset[JobKind] = frozenset({"preview", "rebuild", "bql"})
"""Jobs a client that goes away cancels (§4)."""


@dataclass(frozen=True, slots=True)
class QueuePolicy:
    """`max_queued`: how many jobs may wait (§3, a setting, generous by default; INV-10)."""

    max_queued: int = 64

    def __post_init__(self) -> None:
        if self.max_queued < 1:
            msg = f"max_queued must be at least 1, not {self.max_queued!r}"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class JobSpec:
    """A job as its requester asks for it. `workspace` is the open workspace's key, or None for app-scoped work
    (`create`, `copy`, `recover_all`); `waited_for` is False for background work (the rebuild after a save, a save
    the app started); `confirmed` is True for a save, create or copy the user confirmed; `owner` is `switch` for a
    switch's or the boot's own jobs."""

    kind: JobKind
    workspace: str | None
    waited_for: bool
    confirmed: bool
    owner: Owner


@dataclass(frozen=True, slots=True)
class Job:
    """A queued or running job. `requester_present` turns False when its client goes away (§4)."""

    id: int
    kind: JobKind
    workspace: str | None
    waited_for: bool
    confirmed: bool
    owner: Owner
    requester_present: bool


@dataclass(frozen=True, slots=True)
class Running:
    """The running job: past its commit point or not, waiting for a fresh engine mid-job or not, for a recover-all
    whether it has listed the journals (§8.1), and for a writing job (save, create, copy) whether its engine died, so
    that its outcome is read from disk next, in a fresh engine (§6.6, S0063; §1, §8.2, S0080)."""

    job: Job
    past_commit: bool = False
    wants_engine: bool = False
    listed: bool = False
    outcome_owed: bool = False


@dataclass(frozen=True, slots=True)
class QueueState:
    """`engine`: the spawn number of the engine in the slot (None when the slot is `none`); `next_engine`: the number
    the next fresh engine gets. Every spawn gets a new number and a reused engine keeps its own, so an `EngineDied`
    names one engine and never an earlier one (§5.3). `engine_lock`: `waiting` while the sidecar waits for it, `free`
    once waited out, `unchecked` after a fresh start or a failed wait (the next fresh engine waits again).
    `unavailable`: the engine cannot be started (§5.3); `resetting`: Try again's reset of the client is under way.
    `closing`: the open workspace is being quiesced by a switch (§9.1 step 2). `quitting`: the app is quitting (§9.3;
    S0189): never lifted."""

    queued: tuple[Job, ...] = ()
    running: Running | None = None
    slot: Slot = "none"
    engine_lock: EngineLock = "waiting"
    open_workspace: str | None = None
    exclusive: bool = False
    advice: bool = False
    epoch: int = 0
    next_id: int = 1
    engine: int | None = None
    next_engine: int = 1
    unavailable: bool = False
    resetting: bool = False
    closing: bool = False
    quitting: bool = False


# -- Events -----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Boot:
    """The sidecar starts: it must wait for the engine lock before its first engine (§5.1)."""


@dataclass(frozen=True, slots=True)
class EngineLockFree:
    """The sidecar took the engine lock and released it: no engine of an earlier session holds it (§5.1)."""


@dataclass(frozen=True, slots=True)
class EngineLockFailed:
    """The sidecar's wait for the engine lock failed (an `OSError`): an earlier session's engine may still run, so no
    engine starts on it (S0053 verifier F2 and round 2). `app_folder`: the app folder is missing or another folder
    since the start (S0102, BL-0244): the jobs end with that reason (`why="app_folder"`), whose next step is to quit
    and reopen."""

    app_folder: bool = False


@dataclass(frozen=True, slots=True)
class EngineAvailability:
    """Whether the engine can be started (§5.3): False once the restart bound is reached or the engine is
    incompatible; True when the restart window lets a stop go, or after Try again."""

    available: bool


@dataclass(frozen=True, slots=True)
class TryAgain:
    """The user pressed Try again on the engine unavailable (§5.3, §11)."""


@dataclass(frozen=True, slots=True)
class Submit:
    spec: JobSpec


@dataclass(frozen=True, slots=True)
class Cancel:
    """The job's own requester pressed Cancel (queued or running)."""

    job_id: int


@dataclass(frozen=True, slots=True)
class ClientGone:
    """The job's requester went away: a tab closed, a request aborted (§4)."""

    job_id: int


@dataclass(frozen=True, slots=True)
class Gate:
    """The engine reached a writing job's commit point and waits for `Proceed` (§4)."""

    job_id: int


@dataclass(frozen=True, slots=True)
class JobDone:
    """The job's final reply; `ran_user_code`: its engine loaded the ledger with plugins (§1)."""

    job_id: int
    ran_user_code: bool


@dataclass(frozen=True, slots=True)
class EngineDied:
    """The engine ended without our signal (§5.3: noticed by its exit), busy or idle. `engine` is the number its
    `Start` carried; a report naming another number is about an earlier engine, already ended and drained (§5.2),
    and changes nothing. A report about the engine in the slot is never mistaken for an earlier one's, even when a
    job was started on it (reused) after it died and before the report was fed (S0053 verifier R2-F1)."""

    engine: int


@dataclass(frozen=True, slots=True)
class EngineEnded:
    """The ending engine's group was signalled and its leader reaped (§5.2)."""


@dataclass(frozen=True, slots=True)
class EngineNeeded:
    """The running job needs a fresh engine for its next part (§5.1, §6.1, §6.7, §8.1)."""

    job_id: int


@dataclass(frozen=True, slots=True)
class RecoveryListed:
    """The running recover-all has listed the journals (§8.1): from now on its Cancel ends only its engine."""

    job_id: int


@dataclass(frozen=True, slots=True)
class RetireEngine:
    """The running job's engine ran user code and must end before the job's next part (§5.1)."""

    job_id: int


@dataclass(frozen=True, slots=True)
class AdviceTimer:
    """The display delay armed at `epoch` has passed (§5.4)."""

    epoch: int


@dataclass(frozen=True, slots=True)
class WorkspaceOpened:
    key: str


@dataclass(frozen=True, slots=True)
class WorkspaceClosed:
    """The open workspace has closed (the record's `CurrentClosed`, §9.1 step 4)."""


@dataclass(frozen=True, slots=True)
class WorkspaceClosing:
    """A switch quiesces the open workspace (the record's `SwitchStarted`, §9.1 step 2)."""


@dataclass(frozen=True, slots=True)
class WorkspaceStayed:
    """The user's Stay before the closing workspace closed (§9.1 step 3): it stays open."""


@dataclass(frozen=True, slots=True)
class QuitStarted:
    """The app is quitting (§9.3 step 2; the app's `POST /api/app/quiesce`, S0189)."""


@dataclass(frozen=True, slots=True)
class QuitFacts:
    """What the quit's confirmation is made of (S0189): `saving` a save runs; `waiting` how many saves wait (after the
    quit began only confirmed ones are left); `recovering` a recover-all runs or waits; `making` how many creates and
    copies run or wait. `quit_facts` reads them from the state; the texts are built from them (`text.quit_confirm`)."""

    saving: bool
    waiting: int
    recovering: bool
    making: int


@dataclass(frozen=True, slots=True)
class QuitAnyway:
    """The user confirmed Quit anyway (§9.3 step 3, §4; S0189) on a confirmation built from `confirmed` (round 1,
    RT-F1): the step acts only when Quit anyway is offered and the facts are still these (`_quit_anyway`)."""

    confirmed: QuitFacts


@dataclass(frozen=True, slots=True)
class ExclusiveBegan:
    """A switch, Reopen or boot is past its close: only its own jobs start (§3)."""


@dataclass(frozen=True, slots=True)
class ExclusiveEnded:
    """The switch or boot has ended, or shows its failed or blocked screen (§3, model finding F4)."""


type Event = (
    Boot
    | EngineLockFree
    | EngineLockFailed
    | EngineAvailability
    | TryAgain
    | Submit
    | Cancel
    | ClientGone
    | Gate
    | JobDone
    | EngineDied
    | EngineEnded
    | EngineNeeded
    | RecoveryListed
    | RetireEngine
    | AdviceTimer
    | WorkspaceOpened
    | WorkspaceClosed
    | WorkspaceClosing
    | WorkspaceStayed
    | QuitStarted
    | QuitAnyway
    | ExclusiveBegan
    | ExclusiveEnded
)

EVENTS: tuple[type, ...] = (
    Boot,
    EngineLockFree,
    EngineLockFailed,
    EngineAvailability,
    TryAgain,
    Submit,
    Cancel,
    ClientGone,
    Gate,
    JobDone,
    EngineDied,
    EngineEnded,
    EngineNeeded,
    RecoveryListed,
    RetireEngine,
    AdviceTimer,
    WorkspaceOpened,
    WorkspaceClosed,
    WorkspaceClosing,
    WorkspaceStayed,
    QuitStarted,
    QuitAnyway,
    ExclusiveBegan,
    ExclusiveEnded,
)

# -- Effects ----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WaitEngineLock:
    """Take the engine lock, waiting, and release it at once; then feed `EngineLockFree` (§5.1)."""


@dataclass(frozen=True, slots=True)
class ResetEngine:
    """Forget the client's stops and an incompatible verdict, then feed `EngineAvailability(True)` (Try again)."""


@dataclass(frozen=True, slots=True)
class ArmAdviceTimer:
    """Feed `AdviceTimer(epoch)` after the display delay (§5.4)."""

    epoch: int


@dataclass(frozen=True, slots=True)
class ShowAdvice:
    """`msg:advice` (§5.2, §11; `design/generated/engine-job-texts.md`)."""


@dataclass(frozen=True, slots=True)
class HideAdvice:
    pass


@dataclass(frozen=True, slots=True)
class Queued:
    job: Job

    @property
    def job_id(self) -> int:
        return self.job.id


@dataclass(frozen=True, slots=True)
class Refused:
    """`switching`: a `WORKSPACE_NOT_OPEN` while the open workspace is being quiesced (§9.1 step 2)."""

    code: RefusalCode
    switching: bool = False


@dataclass(frozen=True, slots=True)
class AlreadyQueued:
    job_id: int


@dataclass(frozen=True, slots=True)
class Start:
    """Run `job` on the idle engine (`reuse`, keeping its number) or on a fresh one, spawned as number `engine`; the
    shell names the engine by that number in `EngineDied` (§5.3)."""

    job: Job
    reuse: bool
    engine: int


@dataclass(frozen=True, slots=True)
class Proceed:
    """Let the engine past the commit point (§4)."""

    job_id: int


@dataclass(frozen=True, slots=True)
class EndEngine:
    """Signal the engine's group with this reason, recorded before the signal (§5.2), and drain it; feed
    `EngineEnded` once its leader is reaped."""

    reason: EndReason


@dataclass(frozen=True, slots=True)
class Cancelled:
    """The job ended by a Cancel, before its commit point; `cannot_stop_ahead`: the earlier ledger work could not be
    stopped from here ("Your request is cancelled. The earlier ledger work cannot be stopped from here; if it never
    finishes, quit and reopen Finzytrack.", §4, §11)."""

    job_id: int
    cannot_stop_ahead: bool = False


@dataclass(frozen=True, slots=True)
class TooLate:
    """A Cancel after the commit point: the job finishes ("Finishing your change…", §4)."""

    job_id: int


@dataclass(frozen=True, slots=True)
class EngineLost:
    """The running job's engine died; the job's own code says what that means (§5.3, §6.6)."""

    job_id: int


@dataclass(frozen=True, slots=True)
class Finished:
    job_id: int


@dataclass(frozen=True, slots=True)
class Dropped:
    """A job of the closing or closed workspace dropped, or ended before it could write (§9.1 step 2): nothing of it
    wrote; its request gets `WORKSPACE_NOT_OPEN {switching}`."""

    job_id: int


@dataclass(frozen=True, slots=True)
class QuitEnded:
    """A job the quit dropped or ended, or Quit anyway removed or cut (§9.3; S0189). `may_have_written`: it ran far
    enough to have written (`may_have_written`), so its answer is `CHANGE_OUTCOME_UNKNOWN`; else nothing of it wrote and
    it is answered `ENGINE_UNAVAILABLE {closing}`."""

    job_id: int
    may_have_written: bool


@dataclass(frozen=True, slots=True)
class NoEngine:
    """The job ends without an engine (§5.3, §11 `ENGINE_UNAVAILABLE`): the engine is unavailable, or the wait for the
    engine lock failed. Nothing of it ran (a running job between engines keeps what its earlier parts did)."""

    job_id: int
    why: NoEngineWhy


@dataclass(frozen=True, slots=True)
class JournalCancelled:
    """A recover-all's Cancel after its listing (§4, §8.1): its engine is ended, the job goes on; the journal in hand
    counts `cancelled` (its work learns it from its call)."""

    job_id: int


@dataclass(frozen=True, slots=True)
class EngineRefused:
    """The running recover-all asked for an engine and none can be had (§8.1 "When the engine cannot run"): the job
    is not ended; its work marks every journal not yet tried `not_tried` and returns its report."""

    job_id: int
    why: NoEngineWhy


type Effect = (
    WaitEngineLock
    | ResetEngine
    | ArmAdviceTimer
    | ShowAdvice
    | HideAdvice
    | Queued
    | Refused
    | AlreadyQueued
    | Start
    | Proceed
    | EndEngine
    | Cancelled
    | TooLate
    | EngineLost
    | Finished
    | Dropped
    | QuitEnded
    | NoEngine
    | JournalCancelled
    | EngineRefused
)


@dataclass(frozen=True, slots=True)
class Step:
    state: QueueState
    effects: tuple[Effect, ...] = ()


# -- Rules ------------------------------------------------------------------------------------------------------------


def eligible(state: QueueState, job: Job) -> bool:
    """§3: during a switch's, a Reopen's or the boot's window only its own jobs start (INV-31); otherwise the open
    workspace's jobs and app-scoped ones."""
    if state.exclusive:
        return job.owner == "switch"
    return job.owner != "switch" and (job.workspace is None or job.workspace == state.open_workspace)


def _reports_itself(running: Running) -> bool:
    """A running job that ends with its own answer when no engine can be had for its next part (`EngineRefused`):
    a recover-all (its report, §8.1), a writing job whose engine died (`outcome_owed`, its outcome read from disk,
    §6.6, §8.2), and a writing job past its commit point, whose engine answered a refusal and was retired so that its
    outcome is read from disk (S0080 verifier r1 V3: its work answers `CHANGE_OUTCOME_UNKNOWN` when no engine comes,
    never the table's `ENGINE_UNAVAILABLE`: it may have written)."""
    return running.job.kind == "recover_all" or running.outcome_owed or running.past_commit


def _ending(state: QueueState, reason: EndReason) -> tuple[QueueState, tuple[Effect, ...]]:
    """The engine is signalled (or found dead) and drained: the slot is held until `EngineEnded` (§5.1, §5.2)."""
    epoch = state.epoch + 1
    return replace(state, slot="ending", epoch=epoch), (EndEngine(reason), ArmAdviceTimer(epoch))


def _end_running(state: QueueState) -> tuple[QueueState, tuple[Effect, ...]]:
    """Our `cancel` end of the running job: its engine is signalled if it holds one; a job between engines holds
    none."""
    state = replace(state, running=None)
    if state.slot == "busy":
        return _ending(state, "cancel")
    return state, ()


def _dispatch(state: QueueState) -> tuple[QueueState, tuple[Effect, ...]]:
    """After every event: the running job's ask for a fresh engine (`_spawn_step`); with no running job, the next
    queued job, or, while the engine is unavailable, the queued jobs end without one (`_dispatch_unavailable`).
    A running job is never interrupted (§3)."""
    effects: tuple[Effect, ...] = ()
    if state.running is not None:
        state, effects = _spawn_step(state)
    if state.running is not None:
        return state, effects
    state, more = _dispatch_unavailable(state) if state.unavailable else _dispatch_queued(state)
    return state, (*effects, *more)


def _pick(state: QueueState) -> Job | None:
    """§3: the oldest eligible waited-for job, else the oldest eligible background job."""
    pool = [j for j in state.queued if eligible(state, j)]
    waited = [j for j in pool if j.waited_for]
    return waited[0] if waited else (pool[0] if pool else None)


def _dispatch_queued(state: QueueState) -> tuple[QueueState, tuple[Effect, ...]]:
    """§3, §5.1: with the engine free (none, or idle after parse-only work), the oldest eligible waited-for job
    starts, else the oldest eligible background job; a fresh engine waits for the engine lock first."""
    if state.slot not in ("none", "idle"):
        return state, ()
    job = _pick(state)
    if job is None:
        return state, ()
    state, effects = _engine_for(state, job)
    if not any(isinstance(e, Start) for e in effects):
        return state, effects
    return replace(state, queued=tuple(j for j in state.queued if j.id != job.id), running=Running(job)), effects


def _dispatch_unavailable(state: QueueState) -> tuple[QueueState, tuple[Effect, ...]]:
    """§5.3, §11 (no wait for a free slot: nothing will start, so nothing waits for a drain): while the
    engine is unavailable, every eligible queued job ends without one, in the order it would have started."""
    effects: list[Effect] = []
    while (job := _pick(state)) is not None:
        state = replace(state, queued=tuple(j for j in state.queued if j.id != job.id))
        effects.append(NoEngine(job.id, "unavailable"))
    return state, tuple(effects)


def _spawn_step(state: QueueState) -> tuple[QueueState, tuple[Effect, ...]]:
    """§5.1: the running job that asked for a fresh engine gets one once the slot is free (after the lock's wait);
    while the engine is unavailable it ends without one ("the save
    could not get an engine: refused, nothing written")."""
    running = state.running
    if running is None or not running.wants_engine or state.slot not in ("none", "idle"):
        return state, ()
    if state.unavailable and _reports_itself(running):
        return replace(state, running=replace(running, wants_engine=False)), (
            EngineRefused(running.job.id, "unavailable"),
        )
    if state.unavailable:
        return replace(state, running=None), (NoEngine(running.job.id, "unavailable"),)
    state, effects = _engine_for(state, running.job)
    if any(isinstance(e, Start) for e in effects):
        state = replace(state, running=replace(running, wants_engine=False))
    return state, effects


def _engine_for(state: QueueState, job: Job) -> tuple[QueueState, tuple[Effect, ...]]:
    """§5.1: called with the slot `none` or `idle`. An idle engine serves the job at once; a fresh one starts only
    once the engine lock was waited out since the last fresh start, else a wait is asked for (one at a time)."""
    if state.engine is not None:
        return replace(state, slot="busy"), (Start(job, reuse=True, engine=state.engine),)
    if state.engine_lock == "free":
        number = state.next_engine
        state = replace(state, slot="busy", engine=number, next_engine=number + 1, engine_lock="unchecked")
        return state, (Start(job, reuse=False, engine=number),)
    if state.engine_lock == "waiting":
        return state, ()
    return _wait_lock(state)


def _wait_lock(state: QueueState) -> tuple[QueueState, tuple[Effect, ...]]:
    """§5.1: wait for the engine lock; the advice shows after the display delay while the wait lasts."""
    epoch = state.epoch + 1
    return replace(state, engine_lock="waiting", epoch=epoch), (WaitEngineLock(), ArmAdviceTimer(epoch))


def _engine_needed(p: QueuePolicy, s: QueueState, e: EngineNeeded) -> Step:
    """§5.1: a job's next part gets a fresh engine only once the one before it has ended: the ask is kept, and the
    dispatch starts the engine when the slot is free (an ask made while the old engine still runs is not lost)."""
    r = s.running
    if r is None or r.job.id != e.job_id:
        return Step(s)
    return Step(replace(s, running=replace(r, wants_engine=True)))


def _retire_engine(p: QueuePolicy, s: QueueState, e: RetireEngine) -> Step:
    """§5.1: an engine that ran user code ends before the job's next part (reason `retire`, not a stop). The one job
    that still asks is a save reading its outcome from disk after a refusal past its gate."""
    r = s.running
    if r is None or r.job.id != e.job_id or s.slot != "busy":
        return Step(s)
    state, effects = _ending(s, "retire")
    return Step(state, effects)


def _recovery_listed(p: QueuePolicy, s: QueueState, e: RecoveryListed) -> Step:
    """§8.1: the running recover-all has listed the journals."""
    r = s.running
    if r is None or r.job.id != e.job_id or r.job.kind != "recover_all":
        return Step(s)
    return Step(replace(s, running=replace(r, listed=True)))


def _boot(p: QueuePolicy, s: QueueState, e: Boot) -> Step:
    """§5.1: at start, before its first engine, the sidecar waits for the engine lock; the advice shows after the
    display delay while it waits. §3: the boot's window is open "from the start": only its own jobs start until the
    shell feeds `ExclusiveEnded` when the boot ends (BL-0154)."""
    state, effects = _wait_lock(replace(s, exclusive=True))
    return Step(state, effects)


def _clear_advice(state: QueueState) -> tuple[QueueState, tuple[Effect, ...]]:
    """The advice goes once nothing holds the slot or the lock."""
    if state.slot == "ending" or state.engine_lock == "waiting":
        return state, ()
    state = replace(state, epoch=state.epoch + 1)
    if not state.advice:
        return state, ()
    return replace(state, advice=False), (HideAdvice(),)


def _engine_lock_free(p: QueuePolicy, s: QueueState, e: EngineLockFree) -> Step:
    """The wait ended: a fresh engine may start (the dispatch after this step starts it). An answer with no wait under
    way changes nothing."""
    if s.engine_lock != "waiting":
        return Step(s)
    state, effects = _clear_advice(replace(s, engine_lock="free"))
    return Step(state, effects)


def _engine_lock_failed(p: QueuePolicy, s: QueueState, e: EngineLockFailed) -> Step:
    """S0053 verifier F2 and round 2: a failed wait starts no engine (an earlier session's engine may still run). The
    jobs that need one now end without one: the eligible queued jobs and a running job that asked for an engine;
    a job that could not start yet stays queued, and the next need waits again."""
    if s.engine_lock != "waiting":
        return Step(s)
    state = replace(s, engine_lock="unchecked")
    effects: list[Effect] = []
    why: NoEngineWhy = "app_folder" if e.app_folder else "lock_failed"
    r = state.running
    if r is not None and r.wants_engine and state.slot != "busy" and _reports_itself(r):
        state = replace(state, running=replace(r, wants_engine=False))  # its report (§8.1) or its answer (§6.6) comes
        effects.append(EngineRefused(r.job.id, why))
    elif r is not None and r.wants_engine and state.slot != "busy":  # a job still on its engine keeps it and its ask
        state = replace(state, running=None)
        effects.append(NoEngine(r.job.id, why))
    if state.running is None:
        while (job := _pick(state)) is not None:
            state = replace(state, queued=tuple(j for j in state.queued if j.id != job.id))
            effects.append(NoEngine(job.id, why))
    state, cleared = _clear_advice(state)
    return Step(state, (*effects, *cleared))


def _engine_availability(p: QueuePolicy, s: QueueState, e: EngineAvailability) -> Step:
    """§5.3: the engine's bound reached or lifted (a reset under way is done once it is lifted); the dispatch after
    this step ends or starts the waiting jobs."""
    return Step(replace(s, unavailable=not e.available, resetting=s.resetting and not e.available))


def _try_again(p: QueuePolicy, s: QueueState, e: TryAgain) -> Step:
    """§5.3: reset the client's bound, one reset at a time; the engine is available
    only once the reset is done (the shell feeds `EngineAvailability(True)` then), so no job meets a client that
    still refuses (S0058 verifier F2: the reset is an effect of this step, not the caller's own call)."""
    if not s.unavailable or s.resetting:
        return Step(s)
    return Step(replace(s, resetting=True), (ResetEngine(),))


def _submit(p: QueuePolicy, s: QueueState, e: Submit) -> Step:
    """§3: refused for a workspace that is not open, or while the open one is being quiesced (INV-28, §9.1 step 2);
    one queued background rebuild and one queued background save per workspace; refused beyond `max_queued`
    (INV-10)."""
    spec = e.spec
    if s.quitting:  # §9.3 (S0189): the app is closing; nothing new runs, so the work left only shrinks
        return Step(s, (Refused("ENGINE_UNAVAILABLE"),))
    if spec.owner != "switch" and spec.workspace is not None and (s.closing or spec.workspace != s.open_workspace):
        return Step(s, (Refused("WORKSPACE_NOT_OPEN", switching=s.closing),))
    if not spec.waited_for and spec.kind in ("rebuild", "save"):
        for job in s.queued:
            if job.kind == spec.kind and job.workspace == spec.workspace and not job.waited_for:
                return Step(s, (AlreadyQueued(job.id),))
    if len(s.queued) >= p.max_queued:
        return Step(s, (Refused("ENGINE_QUEUE_FULL"),))
    job = Job(s.next_id, spec.kind, spec.workspace, spec.waited_for, spec.confirmed, spec.owner, True)
    return Step(replace(s, queued=(*s.queued, job), next_id=s.next_id + 1), (Queued(job),))


def _behind_other_work(s: QueueState) -> bool:
    """A switch's or the boot's own queued job waits behind other work: a running job, a process not ended, or the
    engine lock (§9.1 step 3, §9.2)."""
    return s.running is not None or s.slot not in ("none", "idle") or s.engine_lock == "waiting"


def _cancel_queued(s: QueueState, job: Job) -> Step:
    """§4: the waiting user's Cancel removes their queued job and never ends the job running ahead (ADR-0068 D7)."""
    if not (job.waited_for and job.requester_present):
        return Step(s)
    if job.owner == "switch" and not _behind_other_work(s):
        return Step(s)
    state = replace(s, queued=tuple(j for j in s.queued if j.id != job.id))
    r = state.running
    own_to_cancel = (
        r is not None
        and r.job.kind in (*READS, "open", "recover_all")
        and r.job.waited_for  # background work has no requester who could cancel it
        and r.job.requester_present
    )
    return Step(state, (Cancelled(job.id, cannot_stop_ahead=r is not None and not own_to_cancel),))


def _cancel_running(s: QueueState, r: Running) -> Step:
    """§4: the requester's Cancel ends its running job before the commit point (reason `cancel`, not a stop);
    after it the Cancel is "too late" and the job finishes. A background job has no requester to cancel it."""
    if not (r.job.waited_for and r.job.requester_present):
        return Step(s)
    if r.past_commit:
        return Step(s, (TooLate(r.job.id),))
    if r.job.kind == "recover_all" and s.slot != "busy":
        return Step(s)  # between engines it holds none, nothing to cancel; a stuck slot gets the advice (§5.2)
    if r.job.kind == "recover_all" and r.listed:
        state, ended = _ending(s, "cancel")  # §8.1: the journal in hand counts `cancelled`; the job goes on
        return Step(state, (*ended, JournalCancelled(r.job.id)))
    state, ended = _end_running(s)
    return Step(state, (*ended, Cancelled(r.job.id)))


def _cancel(p: QueuePolicy, s: QueueState, e: Cancel) -> Step:
    r = s.running
    if r is not None and r.job.id == e.job_id:
        return _cancel_running(s, r)
    for job in s.queued:
        if job.id == e.job_id:
            return _cancel_queued(s, job)
    return Step(s)


def _client_gone(p: QueuePolicy, s: QueueState, e: ClientGone) -> Step:
    """§4: a client that goes away cancels its queued or running preview, rebuild or BQL; any other job only loses
    its requester (closing is not a cancel). A switch's own jobs have no tab, except its open."""
    for job in s.queued:
        if job.id == e.job_id and job.requester_present and job.owner != "switch":
            if job.kind in READS:
                return Step(replace(s, queued=tuple(j for j in s.queued if j.id != job.id)), (Cancelled(job.id),))
            gone = replace(job, requester_present=False)
            return Step(replace(s, queued=tuple(gone if j.id == job.id else j for j in s.queued)))
    r = s.running
    if r is None or r.job.id != e.job_id or not r.job.requester_present:
        return Step(s)
    if r.job.owner == "switch" and r.job.kind != "open":
        return Step(s)
    if r.job.kind in READS and s.slot == "busy":
        state, ended = _end_running(s)
        return Step(state, (*ended, Cancelled(r.job.id)))
    return Step(replace(s, running=replace(r, job=replace(r.job, requester_present=False))))


def _gate(p: QueuePolicy, s: QueueState, e: Gate) -> Step:
    """§4: the commit point, in one table step. A `gate` from an engine we already ended (a Cancel came first), from
    a job past its commit point, or from a job that does not write changes nothing."""
    r = s.running
    if r is None or r.job.id != e.job_id or r.job.kind not in WRITING or r.past_commit or s.slot != "busy":
        return Step(s)
    return Step(replace(s, running=replace(r, past_commit=True)), (Proceed(r.job.id),))


def _job_done(p: QueuePolicy, s: QueueState, e: JobDone) -> Step:
    """The final reply. §5.1: an engine that ran user code is retired; one that ran only parse-only work may serve
    the next job."""
    r = s.running
    if r is None or r.job.id != e.job_id:
        return Step(s)
    state = replace(s, running=None)
    if state.slot != "busy":
        return Step(state, (Finished(r.job.id),))
    if e.ran_user_code:
        state, ended = _ending(state, "retire")
        return Step(state, (Finished(r.job.id), *ended))
    return Step(replace(state, slot="idle"), (Finished(r.job.id),))


def _engine_died(p: QueuePolicy, s: QueueState, e: EngineDied) -> Step:
    """§5.3: a crash is noticed by the engine's exit. Its job is lost (not run again by itself); its group is
    drained before the next engine (§5.2). Only a report naming the engine in the slot counts."""
    r = s.running
    if s.slot not in ("busy", "idle") or e.engine != s.engine:
        return Step(s)
    if s.slot == "busy" and r is not None and r.job.kind == "recover_all":
        state, ended = _ending(s, "crashed")  # §8.1: the journal in hand counts `failed`; the job goes on
        return Step(state, ended)
    if s.slot == "busy" and r is not None and r.job.kind in WRITING:
        # §6.6, §1: a writing job's outcome is read from disk in a fresh engine (the job asks for it): a save's
        # (S0063), a create's or copy's (S0080; before its commit point the read gives §8.2's delete advice). A Cancel
        # before the commit point still ends the job (no `.open` journal or `.finzytrack` was written), one past it
        # is "too late". A background rebuild whose engine died is lost like a read (S0070: nothing is owed)
        state, ended = _ending(replace(s, running=replace(r, outcome_owed=True)), "crashed")
        return Step(state, ended)
    if s.slot == "busy" and r is not None:
        state, ended = _ending(replace(s, running=None), "crashed")
        return Step(state, (EngineLost(r.job.id), *ended))
    state, ended = _ending(s, "crashed")
    return Step(state, ended)


def _engine_ended(p: QueuePolicy, s: QueueState, e: EngineEnded) -> Step:
    if s.slot != "ending":
        return Step(s)
    state, effects = _clear_advice(replace(s, slot="none", engine=None))
    return Step(state, effects)


def _advice_timer(p: QueuePolicy, s: QueueState, e: AdviceTimer) -> Step:
    """§5.2, §5.1: after the display delay, the advice while the slot is held by a process we signalled (or that
    died) and that has not ended, or while the engine lock is still waited for; whether or not a job waits (N3).
    A timer armed for an earlier process (another epoch) shows nothing."""
    held = s.slot == "ending" or s.engine_lock == "waiting"
    if e.epoch != s.epoch or s.advice or not held:
        return Step(s)
    return Step(replace(s, advice=True), (ShowAdvice(),))


def _opened(p: QueuePolicy, s: QueueState, e: WorkspaceOpened) -> Step:
    return Step(replace(s, open_workspace=e.key, closing=False))


def loses_nothing(job: Job) -> bool:
    """§9.1 step 2: a queued job the quiesce drops: a preview, a rebuild (the next open builds the mirror from the
    disk), a BQL, a save nobody confirmed (a background save: prices fetch again later). Never a confirmed save."""
    return job.kind in READS or (job.kind == "save" and not job.confirmed)


def _ends_at_quiesce(r: Running) -> bool:
    """§9.1 step 2: a running read, or an unconfirmed save before its commit point, is ended; a save that reads its
    outcome after its engine died may have written (§6.6) and finishes, like a confirmed save."""
    return loses_nothing(r.job) and not r.past_commit and not r.outcome_owed


def _of(job: Job, workspace: str | None) -> bool:
    """The workspace's own job (the switch's own jobs are the switch's, never dropped or waited for here)."""
    return workspace is not None and job.owner != "switch" and job.workspace == workspace


def quiet(state: QueueState) -> bool:
    """§9.1 step 4: the closing workspace may close: none of its jobs is queued or running."""
    ws = state.open_workspace
    if not state.closing or ws is None:
        return False
    running = state.running is not None and _of(state.running.job, ws)
    return not running and not any(_of(j, ws) for j in state.queued)


def _drop(state: QueueState, workspace: str | None, *, all_queued: bool) -> tuple[QueueState, tuple[Effect, ...]]:
    """End the workspace's running job that loses nothing, and drop its queued jobs that lose nothing (all of them,
    with `all_queued`, at the close), each answered `Dropped`."""
    effects: list[Effect] = []
    r = state.running
    if r is not None and _of(r.job, workspace) and _ends_at_quiesce(r):
        state, ended = _end_running(state)
        effects += [*ended, Dropped(r.job.id)]
    gone = [j for j in state.queued if _of(j, workspace) and (all_queued or loses_nothing(j))]
    if gone:
        state = replace(state, queued=tuple(j for j in state.queued if j not in gone))
        effects += [Dropped(j.id) for j in gone]
    return state, tuple(effects)


def _closing(p: QueuePolicy, s: QueueState, e: WorkspaceClosing) -> Step:
    """§9.1 step 2: the quiesce of the open workspace (none open: nothing to quiesce). Told again, it drops again
    (one rule, whatever was admitted in between)."""
    if s.open_workspace is None:
        return Step(s)
    state, effects = _drop(replace(s, closing=True), s.open_workspace, all_queued=False)
    return Step(state, effects)


def _stayed(p: QueuePolicy, s: QueueState, e: WorkspaceStayed) -> Step:
    """§9.1 step 3: Stay; the dropped jobs stay gone."""
    return Step(replace(s, closing=False))


def _closed(p: QueuePolicy, s: QueueState, e: WorkspaceClosed) -> Step:
    """§9.1 step 4, BL-0154 (step-back area review F8): no job of the closed workspace stays queued; none of them
    ran. Its running job is ended only when it loses nothing."""
    state, effects = _drop(replace(s, open_workspace=None, closing=False), s.open_workspace, all_queued=True)
    return Step(state, effects)


def quit_keeps(job: Job) -> bool:
    """§9.3 step 2: a job the quit keeps and lets finish: a confirmed save, a `create` or a `copy` ("like a confirmed
    save"); step 3: a `recover_all`, which only Quit anyway ends. Everything else loses nothing (a read, a save nobody
    confirmed, an `open`: the next start opens again)."""
    return job.kind in ("create", "copy", "recover_all") or (job.kind == "save" and job.confirmed)


def _quit_keeps_running(r: Running) -> bool:
    """A running job the quit leaves to finish: a kept kind, or any job past its commit point or reading its outcome
    from disk (§4, §6.6; the switch's `_ends_at_quiesce` rule)."""
    return quit_keeps(r.job) or r.past_commit or r.outcome_owed


def may_have_written(r: Running) -> bool:
    """Whether a running job Quit anyway cuts may have written (INV-22: fail closed): past its commit point, any
    `create` or `copy` (it writes its files before its commit point, §8.2 step 3), a `recover_all` after its listing
    (it undoes journal by journal, §8.1). A save before its commit point wrote nothing, also while it waits to read
    its outcome from disk (its engine died before `Proceed`, §4, §6.6: save.py's own answer there is "not done",
    `ENGINE_STOPPED`; round 1, RT-F2). Only writing jobs read an outcome from disk, so `outcome_owed` adds nothing."""
    if r.past_commit or r.job.kind in ("create", "copy"):
        return True
    return r.job.kind == "recover_all" and r.listed


def quit_done(state: QueueState) -> bool:
    """§9.3: the quit has nothing left to finish: quitting, with no job queued or running. Stable once true: nothing is
    admitted while quitting."""
    return state.quitting and state.running is None and not state.queued


def quit_offered(state: QueueState) -> bool:
    """Quit anyway is offered (with its confirmation): the quit has begun and work is left to finish."""
    return state.quitting and not quit_done(state)


def quit_facts(state: QueueState) -> QuitFacts:
    """The facts the quit's confirmation is built from (pure)."""
    jobs = [*state.queued, *([state.running.job] if state.running is not None else [])]
    return QuitFacts(
        saving=state.running is not None and state.running.job.kind == "save",
        waiting=sum(1 for j in state.queued if j.kind == "save"),
        recovering=any(j.kind == "recover_all" for j in jobs),
        making=sum(1 for j in jobs if j.kind in ("create", "copy")),
    )


def _quit(p: QueuePolicy, s: QueueState, e: QuitStarted) -> Step:
    """§9.3 step 2: the quiesce with no target. Told again, it drops again (nothing new was admitted in between)."""
    state = replace(s, quitting=True)
    effects: list[Effect] = []
    r = state.running
    if r is not None and not _quit_keeps_running(r):
        state, ended = _end_running(state)
        effects += [*ended, QuitEnded(r.job.id, may_have_written=False)]
    gone = [j for j in state.queued if not quit_keeps(j)]
    if gone:
        state = replace(state, queued=tuple(j for j in state.queued if j not in gone))
        effects += [QuitEnded(j.id, may_have_written=False) for j in gone]
    return Step(state, tuple(effects))


def _quit_anyway(p: QueuePolicy, s: QueueState, e: QuitAnyway) -> Step:
    """§9.3 step 3, §4: every queued job removed (it never ran); the running job removed and its engine, if it holds
    one, ended with `quit_anyway`, the one reason that ends a job past its commit point.

    Only on what the user confirmed (round 1, RT-F1): the facts can change between the screen's read and the press (a
    waiting save starts and passes its commit point, so "will not be saved" would be false). So the step acts only
    when Quit anyway is offered and the facts now equal `e.confirmed`, in this one step (no gap between the check and
    the cut); otherwise it changes nothing and the caller shows the confirmation of now (also before any quit, or once
    nothing is left: nothing was offered)."""
    if not quit_offered(s) or quit_facts(s) != e.confirmed:
        return Step(s)
    state = replace(s, queued=())
    effects: list[Effect] = []
    r = state.running
    if r is not None:
        state = replace(state, running=None)
        if state.slot == "busy":
            state, ended = _ending(state, "quit_anyway")
            effects += ended
        effects.append(QuitEnded(r.job.id, may_have_written=may_have_written(r)))
    effects += [QuitEnded(j.id, may_have_written=False) for j in s.queued]
    return Step(state, tuple(effects))


def _exclusive(p: QueuePolicy, s: QueueState, e: ExclusiveBegan) -> Step:
    return Step(replace(s, exclusive=True))


def _shared(p: QueuePolicy, s: QueueState, e: ExclusiveEnded) -> Step:
    return Step(replace(s, exclusive=False))


type Handler = Callable[[QueuePolicy, QueueState, Any], Step]

# One handler per event; every event is defined in every state (the exhaustive test sweeps an abstract space).
HANDLERS: tuple[tuple[type, Handler], ...] = (
    (Boot, _boot),
    (EngineLockFree, _engine_lock_free),
    (EngineLockFailed, _engine_lock_failed),
    (EngineAvailability, _engine_availability),
    (TryAgain, _try_again),
    (Submit, _submit),
    (Cancel, _cancel),
    (ClientGone, _client_gone),
    (Gate, _gate),
    (JobDone, _job_done),
    (EngineDied, _engine_died),
    (EngineEnded, _engine_ended),
    (EngineNeeded, _engine_needed),
    (RecoveryListed, _recovery_listed),
    (RetireEngine, _retire_engine),
    (AdviceTimer, _advice_timer),
    (WorkspaceOpened, _opened),
    (WorkspaceClosed, _closed),
    (WorkspaceClosing, _closing),
    (WorkspaceStayed, _stayed),
    (QuitStarted, _quit),
    (QuitAnyway, _quit_anyway),
    (ExclusiveBegan, _exclusive),
    (ExclusiveEnded, _shared),
)


def cancel_offered(policy: QueuePolicy, state: QueueState, job_id: int) -> bool:
    """§4, §5.4 ("Cancel where §4 allows it"): whether the job's own Cancel would end it or its own wait, read from
    the table itself, so the UI never shows a Cancel the table answers with nothing (a background job, a switch job
    with nothing ahead, a recover-all between engines: S0053 verifier round 2) or with "too late"."""
    step = transition(policy, state, Cancel(job_id))
    return any(isinstance(e, Cancelled | JournalCancelled) and e.job_id == job_id for e in step.effects)


def transition(policy: QueuePolicy, state: QueueState, event: Event) -> Step:
    """The next state and the effects for the shell to carry out, in order: the event's own step, then the
    dispatch it may allow."""
    for kind, handler in HANDLERS:
        if type(event) is kind:
            step = handler(policy, state, event)
            after, started = _dispatch(step.state)
            return Step(after, (*step.effects, *started))
    msg = f"{type(event).__name__} is not an event of the engine job queue"
    raise TypeError(msg)
