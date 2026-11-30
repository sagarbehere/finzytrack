"""The engine job queue's decisions (`app.platform.engine_jobs.queue`; S0053; `design/specs/engine-jobs.md` §3, §4,
§5.1, §5.2, §12; ADR-0064 and its amendment of 2026-10-28).

Every expected value is written from the spec, not read from the code: the ordering rule (§3: the oldest queued
waited-for job, else the oldest background job; a running job is never interrupted), one engine at a time (§5.1: a new
one only after the previous one has ended, and only once the sidecar has waited out the engine lock; reused only
after parse-only work), the bound and the per-workspace caps (§3), the open-workspace gate (§3, INV-28, INV-31), the
exclusive window of a switch or boot (§3), Cancel, which ends only your own job (§4), the commit-point step (§4), a
client that goes away (§4), and the quit advice on the timer (§5.2, §5.1; model findings N3 and simplification B).

The model's queue properties (`formal/tla/engine-jobs/MAPPING.md` §1.4) are checked after every step of a Hypothesis
walk and of an exhaustive sweep over a finite abstract state space (§14 "the exhaustive (state x event) test").
"""

from __future__ import annotations

import dataclasses
import itertools
from collections.abc import Iterable, Sequence

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.platform.engine_jobs.queue import (
    EVENTS,
    READS,
    TABLE_VERSION,
    WRITING,
    AdviceTimer,
    AlreadyQueued,
    ArmAdviceTimer,
    Boot,
    Cancel,
    Cancelled,
    ClientGone,
    Dropped,
    Effect,
    EndEngine,
    EngineAvailability,
    EngineDied,
    EngineEnded,
    EngineLock,
    EngineLockFailed,
    EngineLockFree,
    EngineLost,
    EngineNeeded,
    EngineRefused,
    Event,
    ExclusiveBegan,
    ExclusiveEnded,
    Finished,
    Gate,
    HideAdvice,
    Job,
    JobDone,
    JobKind,
    JobSpec,
    JournalCancelled,
    NoEngine,
    Owner,
    Proceed,
    Queued,
    QueuePolicy,
    QueueState,
    QuitAnyway,
    QuitEnded,
    QuitFacts,
    QuitStarted,
    RecoveryListed,
    Refused,
    ResetEngine,
    RetireEngine,
    Running,
    ShowAdvice,
    Start,
    Step,
    Submit,
    TooLate,
    TryAgain,
    WaitEngineLock,
    WorkspaceClosed,
    WorkspaceClosing,
    WorkspaceOpened,
    WorkspaceStayed,
    cancel_offered,
    quiet,
    quit_done,
    quit_facts,
    quit_offered,
    transition,
)

POLICY = QueuePolicy(max_queued=4)
W1 = "ws-1"
W2 = "ws-2"


# -- builders ---------------------------------------------------------------------------------------------------------


def user(kind: JobKind, ws: str | None = W1) -> JobSpec:
    """A job the user waits for; a save, create or copy the user confirmed."""
    return JobSpec(kind=kind, workspace=ws, waited_for=True, confirmed=kind in WRITING, owner="user")


def background(kind: JobKind, ws: str | None = W1) -> JobSpec:
    """Work nobody waits for: the rebuild after a save, and a save the app started itself (prices)."""
    return JobSpec(kind=kind, workspace=ws, waited_for=False, confirmed=False, owner="app")


def switch_job(kind: JobKind, ws: str | None = None) -> JobSpec:
    """A switch's or the boot's own job: its `recover_all`, then the target's `open`."""
    return JobSpec(kind=kind, workspace=ws, waited_for=True, confirmed=False, owner="switch")


def ready(open_ws: str | None = W1) -> QueueState:
    """After the boot: the engine lock waited out, no engine yet, `open_ws` open."""
    return QueueState(engine_lock="free", open_workspace=open_ws)


def through(state: QueueState, event: Event) -> tuple[QueueState, list[Effect]]:
    """One event, with the engine lock free within the session (§5.1: "Within a session the lock is free whenever an
    engine starts"): a wait the dispatch asks for before a fresh engine (S0058) is answered at once, as the shell's
    would be, and the wait's two effects are left out. The boot's own wait is never answered here: the tests of the
    lock feed `EngineLockFree`, `EngineLockFailed` or nothing themselves."""
    step = transition(POLICY, state, event)
    state, effects = step.state, list(step.effects)
    if not isinstance(event, Boot) and WaitEngineLock() in effects:
        at = effects.index(WaitEngineLock())
        assert effects[at + 1] == ArmAdviceTimer(state.epoch), effects
        del effects[at : at + 2]
        state, more = through(state, EngineLockFree())
        effects += more
    return state, effects


def run(state: QueueState, *events: Event) -> tuple[QueueState, list[Effect]]:
    effects: list[Effect] = []
    for event in events:
        state, more = through(state, event)
        effects.extend(more)
    return state, effects


def submit(state: QueueState, *specs: JobSpec) -> tuple[QueueState, list[int]]:
    """Submit each spec; returns the ids the queue gave them."""
    ids: list[int] = []
    for spec in specs:
        state, effects = through(state, Submit(spec))
        queued = [e for e in effects if isinstance(e, Queued)]
        assert len(queued) == 1, effects
        ids.append(queued[0].job_id)
    return state, ids


def started(effects: Iterable[Effect]) -> list[int]:
    return [e.job.id for e in effects if isinstance(e, Start)]


def ends(effects: Iterable[Effect]) -> list[str]:
    return [e.reason for e in effects if isinstance(e, EndEngine)]


def busy_with(spec: JobSpec, state: QueueState | None = None) -> tuple[QueueState, int]:
    """`spec` submitted and started on a fresh engine."""
    state, (jid,) = submit(state or ready(), spec)
    assert state.running is not None
    assert state.running.job.id == jid
    return state, jid


def past_commit(state: QueueState, jid: int) -> QueueState:
    state, effects = run(state, Gate(jid))
    assert effects == [Proceed(jid)]
    return state


# -- boot and the engine lock (§5.1) ----------------------------------------------------------------------------------


def test_the_table_is_versioned_for_the_decision_log() -> None:
    assert TABLE_VERSION >= 1


def test_the_boot_waits_for_the_engine_lock_and_arms_the_advice_timer() -> None:
    step = transition(POLICY, QueueState(), Boot())
    assert step.effects == (WaitEngineLock(), ArmAdviceTimer(step.state.epoch))
    assert step.state.engine_lock == "waiting"


def test_the_boot_opens_the_exclusive_window_so_only_its_own_jobs_start() -> None:
    """§3: "During a switch, a Reopen and the boot, from the moment the current workspace has closed (at boot, from
    the start) ... only its own jobs start"; model `SwitchExclusive` holds from `Init` (`ses.app = "boot"`). A create
    submitted at boot waits for the boot's recover-all, whatever order the shell feeds events in."""
    state, _ = run(QueueState(), Boot())
    assert state.exclusive
    state, (create,) = submit(state, user("create", None))
    state, (recover,) = submit(state, switch_job("recover_all"))
    state, effects = run(state, EngineLockFree())
    assert started(effects) == [recover]
    state, effects = run(state, JobDone(recover, ran_user_code=False), ExclusiveEnded())
    assert started(effects) == [create]


def test_the_boots_own_job_waiting_for_the_engine_lock_is_the_users_to_cancel() -> None:
    """§5.1: "While the sidecar waits, jobs stay queued (the boot's own job can be cancelled, §9.2)"; model
    `SwitchJobBehind` (`~SlotFree`, which holds while an earlier session's engine holds the lock)."""
    state, _ = run(QueueState(), Boot())
    state, (recover,) = submit(state, switch_job("recover_all"))
    state, effects = run(state, Cancel(recover))
    assert effects == [Cancelled(recover)]
    assert state.queued == ()


def test_no_engine_starts_while_the_engine_lock_is_waited_for() -> None:
    state, (jid,) = submit(QueueState(open_workspace=W1), user("preview"))
    assert state.running is None
    state, effects = run(state, EngineLockFree())
    assert started(effects) == [jid]


def test_the_advice_shows_while_the_engine_lock_is_waited_for_with_or_without_a_job() -> None:
    for specs in ((), (user("preview"),)):
        state, _ = run(QueueState(open_workspace=W1), Boot())
        state, _ = submit(state, *specs)
        state, effects = run(state, AdviceTimer(state.epoch))
        assert effects == [ShowAdvice()]
        assert state.advice
        state, effects = run(state, EngineLockFree())
        assert HideAdvice() in effects
        assert not state.advice


def test_a_stale_advice_timer_shows_nothing() -> None:
    state, _ = run(QueueState(), Boot())
    old = state.epoch
    state, _ = run(state, EngineLockFree())
    state, effects = run(state, AdviceTimer(old))
    assert effects == []
    assert not state.advice


# -- dispatch (§3, §5.1) ----------------------------------------------------------------------------------------------


def test_a_job_starts_at_once_on_a_fresh_engine_when_nothing_runs() -> None:
    state, effects = run(ready(), Submit(user("preview")))
    assert [type(e) for e in effects] == [Queued, Start]
    start = effects[1]
    assert isinstance(start, Start)
    assert not start.reuse
    assert state.slot == "busy"


def test_a_running_job_is_never_interrupted_to_start_another() -> None:
    state, _ = busy_with(background("rebuild"))
    state, effects = run(state, Submit(user("preview")), Submit(user("save")))
    assert started(effects) == []
    assert state.running is not None
    assert state.running.job.kind == "rebuild"


def test_a_waited_for_job_goes_ahead_of_an_older_background_job() -> None:
    state, running = busy_with(user("bql"))
    state, (bg, fg1, fg2) = submit(state, background("rebuild"), user("preview"), user("save"))
    state, effects = run(state, JobDone(running, ran_user_code=False))
    assert started(effects) == [fg1]
    state, effects = run(state, JobDone(fg1, ran_user_code=False))
    assert started(effects) == [fg2]
    state, effects = run(state, JobDone(fg2, ran_user_code=False))
    assert started(effects) == [bg]


def test_background_jobs_run_oldest_first_when_nobody_waits() -> None:
    state, running = busy_with(user("bql"))
    state, (rb, bg_save) = submit(state, background("rebuild"), background("save", W1))
    state, effects = run(state, JobDone(running, ran_user_code=False))
    assert started(effects) == [rb]
    state, effects = run(state, JobDone(rb, ran_user_code=False))
    assert started(effects) == [bg_save]


def test_an_engine_that_ran_user_code_is_retired_and_the_next_job_waits_for_its_end() -> None:
    state, first = busy_with(user("preview"))
    state, (second,) = submit(state, user("bql"))
    state, effects = run(state, JobDone(first, ran_user_code=True))
    assert ends(effects) == ["retire"]
    assert started(effects) == []
    assert state.slot == "ending"
    state, effects = run(state, EngineEnded())
    assert [(e.job.id, e.reuse) for e in effects if isinstance(e, Start)] == [(second, False)]


def test_an_engine_that_ran_only_parse_only_work_serves_the_next_job() -> None:
    state, first = busy_with(switch_job("recover_all"), QueueState(engine_lock="free", exclusive=True))
    state, (second,) = submit(state, switch_job("open", W2))
    state, effects = run(state, JobDone(first, ran_user_code=False))
    assert ends(effects) == []
    assert [(e.job.id, e.reuse) for e in effects if isinstance(e, Start)] == [(second, True)]


def test_an_idle_engine_that_dies_is_drained_and_never_reused() -> None:
    """§5.3: a crash is noticed by the engine's exit, also between jobs; §5.2: its group is drained before the next
    engine; "Queued jobs stay queued and run on the next engine". The shell reports the death with the
    number the engine's `Start` carried (S0053 verifier F4, R2-F1)."""
    state, effects = run(ready(), Submit(user("preview")))
    (start,) = [e for e in effects if isinstance(e, Start)]
    state, _ = run(state, JobDone(start.job.id, ran_user_code=False))
    assert state.slot == "idle"
    state, effects = run(state, EngineDied(start.engine))
    assert ends(effects) == ["crashed"]
    assert state.slot == "ending"
    state, (second,) = submit(state, user("bql"))
    assert state.running is None, "a job started on an engine that died"
    state, effects = run(state, EngineEnded())
    starts = [e for e in effects if isinstance(e, Start)]
    assert [(e.job.id, e.reuse) for e in starts] == [(second, False)]
    assert starts[0].engine != start.engine, "a fresh engine took the dead engine's number"


def test_each_spawn_gets_a_new_number_and_a_reused_engine_keeps_its_own() -> None:
    """§5.3 (S0053 verifier R2-F1): the number names one engine for its whole life; the shell reports a death by it.
    A reuse keeps it; every spawn, also mid-job after a retire, gets one never used before."""
    state, effects = run(ready(), Submit(user("preview")))
    (first,) = [e for e in effects if isinstance(e, Start)]
    state, effects = run(state, JobDone(first.job.id, ran_user_code=False), Submit(user("bql")))
    (reused,) = [e for e in effects if isinstance(e, Start)]
    assert reused.reuse
    assert reused.engine == first.engine
    state, effects = run(state, JobDone(reused.job.id, ran_user_code=True), EngineEnded(), Submit(user("save")))
    (save,) = [e for e in effects if isinstance(e, Start)]
    state, effects = run(state, RetireEngine(save.job.id), EngineNeeded(save.job.id), EngineEnded())
    (again,) = [e for e in effects if isinstance(e, Start)]
    assert again.job.id == save.job.id
    assert not save.reuse
    assert not again.reuse
    numbers = [first.engine, save.engine, again.engine]
    assert len(set(numbers)) == 3, numbers
    assert state.engine == again.engine


def test_a_death_noticed_before_a_reuse_but_fed_after_it_ends_the_reused_engine() -> None:
    """§5.3, §5.2 (S0053 verifier R2-F1): the idle engine exits; before the shell feeds `EngineDied`, a Submit starts
    the next job on it (`reuse`). The report names that engine, which is still in the slot: its job is lost and the
    group drained, so the queue does not stall behind a job "running" on a dead engine. (Since S0066 an R4 or a save
    is kept instead, to count its failure or read its outcome in a fresh engine: the test below.) @regression-guard:
    changed in S0066 from a background R4 to a BQL query, which the base already lost this way."""
    state, effects = run(ready(), Submit(user("preview")))
    (first,) = [e for e in effects if isinstance(e, Start)]
    state, _ = run(state, JobDone(first.job.id, ran_user_code=False))
    state, effects = run(state, Submit(user("bql")))
    (reuse,) = [e for e in effects if isinstance(e, Start)]
    assert reuse.reuse
    state, (waiting,) = submit(state, user("preview"))
    state, effects = run(state, EngineDied(first.engine))
    assert EngineLost(reuse.job.id) in effects
    assert ends(effects) == ["crashed"]
    assert state.running is None
    state, effects = run(state, EngineEnded())
    assert [(e.job.id, e.reuse) for e in effects if isinstance(e, Start)] == [(waiting, False)]


def test_a_death_reported_for_an_earlier_engine_leaves_the_current_one_alone() -> None:
    """The `EngineDied` contract: `engine` is the number of the engine that died; a report naming an earlier engine
    (its end was ours and drained, §5.2) changes nothing, whether the current engine is busy or idle, also when the
    current engine was reused."""
    state, first = busy_with(user("preview"))
    earlier = state.engine
    assert earlier is not None
    state, _ = run(state, Cancel(first), EngineEnded())
    state, second = busy_with(user("bql"), state)
    assert state.engine != earlier
    state, effects = run(state, EngineDied(earlier))
    assert effects == []
    assert state.slot == "busy"
    state, _ = run(state, JobDone(second, ran_user_code=False))
    state, effects = run(state, EngineDied(earlier))
    assert effects == []
    assert state.slot == "idle"
    state, effects = run(state, Submit(user("preview")))
    assert [e.reuse for e in effects if isinstance(e, Start)] == [True]
    state, effects = run(state, EngineDied(earlier))
    assert effects == []
    assert state.slot == "busy"


def test_an_engine_that_died_is_drained_before_the_next_one_starts() -> None:
    state, first = busy_with(user("preview"))
    state, (second,) = submit(state, user("bql"))
    assert state.engine is not None
    state, effects = run(state, EngineDied(state.engine))
    assert EngineLost(first) in effects
    assert ends(effects) == ["crashed"]
    assert started(effects) == []
    state, effects = run(state, EngineEnded())
    assert started(effects) == [second]


def test_a_job_that_needs_a_fresh_engine_mid_job_gets_one_only_after_the_old_one_ended() -> None:
    """§5.1: a job whose engine ran user code asks a fresh one for its next part (a save reading its outcome from disk
    after a refusal past its gate, §6.6): `RetireEngine`, then `EngineNeeded`."""
    state, jid = busy_with(user("save"))
    state, effects = run(state, RetireEngine(jid))
    assert ends(effects) == ["retire"]
    state, effects = run(state, EngineNeeded(jid))
    assert started(effects) == []
    state, effects = run(state, EngineEnded())
    assert [(e.job.id, e.reuse) for e in effects if isinstance(e, Start)] == [(jid, False)]


def test_an_ask_for_a_fresh_engine_made_before_the_old_one_ended_is_kept() -> None:
    state, jid = busy_with(user("save"))
    state, effects = run(state, EngineNeeded(jid), RetireEngine(jid))
    assert started(effects) == []
    state, effects = run(state, EngineEnded())
    assert started(effects) == [jid]


def test_a_retire_signals_the_engine_once_and_never_after_it_ended() -> None:
    """§5.2: "After the reap no signal is sent to that group: its id may already belong to another program"; model
    a retire needs the job's engine busy. A second `RetireEngine`, while the first end drains or after
    it, signals nothing and does not hold the slot."""
    state, jid = busy_with(user("save"))
    state, effects = run(state, RetireEngine(jid))
    assert ends(effects) == ["retire"]
    state, effects = run(state, RetireEngine(jid))
    assert ends(effects) == [], "a second signal to a group already being ended"
    state, _ = run(state, EngineEnded())
    assert state.slot == "none"
    state, effects = run(state, RetireEngine(jid))
    assert ends(effects) == [], "a signal sent to a group after its reap"
    assert state.slot == "none"
    state, effects = run(state, EngineNeeded(jid))
    assert started(effects) == [jid]


def test_a_job_between_engines_gets_one_only_when_it_asks() -> None:
    """§5.1: the job decides when its next part needs an engine; the slot being free is not enough."""
    state, jid = busy_with(user("save"))
    state, _ = run(state, RetireEngine(jid))
    state, effects = run(state, EngineEnded())
    assert started(effects) == []
    state, effects = run(state, EngineNeeded(jid))
    assert started(effects) == [jid]


# -- the open-workspace gate, the bound, the caps (§3) ----------------------------------------------------------------


def test_a_job_for_a_workspace_that_is_not_open_is_never_queued() -> None:
    state, effects = run(ready(W1), Submit(user("save", W2)))
    assert effects == [Refused("WORKSPACE_NOT_OPEN")]
    assert state.queued == ()
    assert state.running is None
    state, effects = run(ready(None), Submit(user("preview", W1)))
    assert effects == [Refused("WORKSPACE_NOT_OPEN")]


def test_app_scoped_jobs_need_no_open_workspace() -> None:
    _, effects = run(ready(None), Submit(user("create", None)))
    assert [type(e) for e in effects] == [Queued, Start]


def test_a_request_beyond_max_queued_is_refused_and_not_queued() -> None:
    state, _ = busy_with(user("save"))
    state, _ = submit(state, *(user("preview") for _ in range(POLICY.max_queued)))
    before = state
    state, effects = run(state, Submit(user("bql")))
    assert effects == [Refused("ENGINE_QUEUE_FULL")]
    assert state == before


def test_at_most_one_queued_background_rebuild_and_one_queued_background_save_per_workspace() -> None:
    state, _ = busy_with(user("bql"))
    state, (rb, bg) = submit(state, background("rebuild"), background("save"))
    state, effects = run(state, Submit(background("rebuild")), Submit(background("save")))
    assert effects == [AlreadyQueued(rb), AlreadyQueued(bg)]
    assert len(state.queued) == 2
    state, _ = run(state, WorkspaceOpened(W2))
    state, _ = submit(state, background("rebuild", W2))  # another workspace's is its own


def test_a_user_save_is_never_capped_as_a_background_save() -> None:
    state, _ = busy_with(user("bql"))
    state, _ = submit(state, background("save"), user("save"), user("save"))
    assert len(state.queued) == 3


# -- the exclusive window of a switch, a Reopen and the boot (§3) -----------------------------------------------------


def test_during_a_switch_only_its_own_jobs_start_and_a_create_starts_after_it() -> None:
    state, _ = run(ready(None), ExclusiveBegan())
    state, (create,) = submit(state, user("create", None))
    assert state.running is None
    state, (recover,) = submit(state, switch_job("recover_all"))
    assert state.running is not None
    assert state.running.job.id == recover
    state, (open_,) = submit(state, switch_job("open", W2))
    state, effects = run(state, JobDone(recover, ran_user_code=False))
    assert started(effects) == [open_]
    state, effects = run(state, JobDone(open_, ran_user_code=True), EngineEnded())
    assert started(effects) == []
    state, effects = run(state, WorkspaceOpened(W2), ExclusiveEnded())
    assert started(effects) == [create]


def test_a_switch_job_never_starts_outside_its_window() -> None:
    _, effects = run(ready(W1), Submit(switch_job("recover_all")))
    assert started(effects) == []


def test_a_switch_job_with_nothing_ahead_of_it_is_not_the_users_to_cancel() -> None:
    """§9.1 step 3, §9.2 (model `CancelableQ`): the switch's own queued job is the user's to cancel only while it
    waits behind other work (a running job, a process not ended, the engine lock)."""
    state, (jid,) = submit(ready(W1), switch_job("recover_all"))
    state, effects = run(state, Cancel(jid))
    assert effects == []
    assert [j.id for j in state.queued] == [jid]


def test_a_closed_workspaces_queued_jobs_are_dropped_and_answered_at_the_close() -> None:
    """§3, INV-31: no job of a workspace that is not open starts; BL-0154 (step-back area review F8): `WorkspaceClosed`
    drops the closed workspace's queued jobs, each answered (S0187). Nothing of them ran."""
    state, running = busy_with(user("bql"))
    state, (queued,) = submit(state, user("preview"))
    state, effects = run(state, WorkspaceClosed())
    assert Dropped(queued) in effects
    assert state.queued == ()
    state, effects = run(state, JobDone(running, ran_user_code=False))
    assert started(effects) == []


def test_jobs_queued_before_a_close_never_start_after_a_reopen() -> None:
    """Inverts S0053's pinned `test_jobs_queued_before_a_close_start_after_a_reopen_until_the_quiesce_drops_them`
    (BL-0154, S0053 verifier F6): a read queued before the close is answered at the close and never starts after a
    Reopen of that workspace."""
    state, running = busy_with(user("bql"))
    state, (queued,) = submit(state, user("preview"))
    state, _ = run(state, WorkspaceClosed(), JobDone(running, ran_user_code=False))
    state, effects = run(state, WorkspaceOpened(W1))
    assert started(effects) == []
    assert queued not in {j.id for j in state.queued}


# -- the quiesce (§9.1 step 2; ADR-0063 decision 1 step 3; S0187) ------------------------------------------------------


def closing(state: QueueState) -> tuple[QueueState, list[Effect]]:
    """The record's `SwitchStarted` told to the queue: the open workspace starts closing."""
    return run(state, WorkspaceClosing())


@pytest.mark.parametrize(
    "spec",
    [user("preview"), user("bql"), user("save"), background("rebuild"), background("save"), user("open")],
    ids=["preview", "bql", "confirmed save", "background rebuild", "background save", "open"],
)
def test_while_closing_a_new_job_of_the_workspace_is_refused_as_switching(spec: JobSpec) -> None:
    """§9.1 step 2: "new requests naming A get `WORKSPACE_NOT_OPEN {switching}`" (INV-28), a confirmed save too: it
    wrote nothing, so the refusal is true."""
    state, _ = closing(ready(W1))
    state, effects = run(state, Submit(spec))
    assert effects == [Refused("WORKSPACE_NOT_OPEN", switching=True)]
    assert state.queued == ()


def test_while_closing_another_workspaces_job_is_refused_as_switching_too() -> None:
    state, _ = closing(ready(W1))
    _, effects = run(state, Submit(user("preview", W2)))
    assert effects == [Refused("WORKSPACE_NOT_OPEN", switching=True)]


@pytest.mark.parametrize("kind", ["create", "copy"])
def test_while_closing_app_scoped_work_is_admitted_and_runs(kind: JobKind) -> None:
    """§9.1 step 2: "An app-scoped `create` or `copy` is not A's job and runs on"."""
    state, _ = closing(ready(W1))
    state, (jid,) = submit(state, user(kind, None))
    assert state.running is not None
    assert state.running.job.id == jid


@pytest.mark.parametrize(
    "spec",
    [user("preview"), user("bql"), background("rebuild"), user("rebuild"), background("save")],
    ids=["preview", "bql", "background rebuild", "waited-for rebuild", "background save"],
)
def test_the_quiesce_drops_a_queued_job_that_loses_nothing_and_answers_it(spec: JobSpec) -> None:
    """§9.1 step 2: "Queued jobs of A that lose nothing are dropped: previews, rebuilds ..., BQL, background saves;
    their requests get `WORKSPACE_NOT_OPEN {switching}`"."""
    state, running = busy_with(user("save"))
    state, (queued,) = submit(state, spec)
    state, effects = closing(state)
    assert effects == [Dropped(queued)]
    assert state.queued == ()
    assert state.running is not None
    assert state.running.job.id == running


def test_the_quiesce_keeps_a_queued_confirmed_save_and_it_runs() -> None:
    """Must-not-pass `switch_drops_confirmed_save` (MAPPING.md, S0072): "Queued **confirmed** saves of A stay and
    run"; the reads queued beside it are dropped (the running save ahead finishes first)."""
    state, running = busy_with(user("save"))
    state, (preview, save, rebuild) = submit(state, user("preview"), user("save"), background("rebuild"))
    state, effects = closing(state)
    assert sorted(e.job_id for e in effects if isinstance(e, Dropped)) == [preview, rebuild]
    assert [j.id for j in state.queued] == [save]
    assert Dropped(save) not in effects
    state, effects = run(state, JobDone(running, ran_user_code=False))
    assert started(effects) == [save]


@pytest.mark.parametrize("kind", ["preview", "bql", "rebuild"])
def test_the_quiesce_ends_a_running_read_with_a_cancel_and_answers_it(kind: JobKind) -> None:
    """§9.1 step 2: "a read (preview, rebuild, BQL) [is] ended (a `cancel`, not a stop)"."""
    state, jid = busy_with(user(kind) if kind != "rebuild" else background("rebuild"))
    state, effects = closing(state)
    assert effects == [EndEngine("cancel"), ArmAdviceTimer(state.epoch), Dropped(jid)]
    assert state.running is None
    assert state.slot == "ending"


def test_the_quiesce_ends_a_running_background_save_only_before_its_commit_point() -> None:
    """§9.1 step 2: "a background save before its commit point ... [is] ended"; "a save past its commit point
    finishes"."""
    state, jid = busy_with(background("save"))
    _, effects = closing(state)
    assert EndEngine("cancel") in effects
    assert Dropped(jid) in effects
    state, jid = busy_with(background("save"))
    state, effects = closing(past_commit(state, jid))
    assert effects == []
    assert state.running is not None
    assert state.running.job.id == jid


def test_the_quiesce_never_ends_a_background_save_that_reads_its_outcome_after_a_death() -> None:
    """§6.6: a writing job whose engine died reads its outcome from disk; it may have written, so it is never ended
    here (the table cannot know whether its gate was reached)."""
    state, jid = busy_with(background("save"))
    state, _ = run(state, EngineDied(1), EngineNeeded(jid))
    assert state.running is not None
    assert state.running.outcome_owed
    state, effects = closing(state)
    assert not any(isinstance(e, Dropped | EndEngine) for e in effects)
    assert state.running is not None
    assert state.running.job.id == jid


@pytest.mark.parametrize("past", [False, True], ids=["before its commit point", "past its commit point"])
def test_the_quiesce_never_ends_a_running_confirmed_save(past: bool) -> None:
    """Must-not-pass `rv_quiesce_ends_confirmed` (MAPPING.md, S0072): "a save past its commit point finishes, and a
    confirmed save before it finishes too"; its gate is still answered."""
    state, jid = busy_with(user("save"))
    if past:
        state = past_commit(state, jid)
    state, effects = closing(state)
    assert effects == []
    assert state.running is not None
    assert state.running.job.id == jid
    if not past:
        state, effects = run(state, Gate(jid))
        assert effects == [Proceed(jid)]


@pytest.mark.parametrize("kind", ["create", "copy"])
def test_the_quiesce_leaves_a_running_and_a_queued_create_or_copy(kind: JobKind) -> None:
    state, jid = busy_with(user(kind, None))
    state, (queued,) = submit(state, user(kind, None))
    state, effects = closing(state)
    assert effects == []
    assert state.running is not None
    assert state.running.job.id == jid
    assert [j.id for j in state.queued] == [queued]


def test_the_closing_workspace_is_quiet_only_once_none_of_its_jobs_is_queued_or_running() -> None:
    """§9.1 step 4: "A closes when none of its jobs is queued or running"; an app-scoped job does not hold it."""
    state, save = busy_with(user("save"))
    state, (second,) = submit(state, user("save"))
    state, (create,) = submit(state, user("create", None))
    assert not quiet(state), "quiet before any quiesce"
    state, _ = closing(state)
    assert not quiet(state)
    state, effects = run(state, JobDone(save, ran_user_code=False))
    assert started(effects) == [second], "the waited-for save goes before the create (both eligible)"
    assert not quiet(state)
    state, effects = run(state, JobDone(second, ran_user_code=False))
    assert started(effects) == [create]
    assert quiet(state), "a running create is not the workspace's job"


def test_a_quiesce_with_nothing_of_the_workspace_is_quiet_at_once() -> None:
    state, _ = closing(ready(W1))
    assert state.closing
    assert quiet(state)


def test_a_quiesce_with_no_open_workspace_changes_nothing() -> None:
    state, effects = closing(ready(None))
    assert effects == []
    assert not state.closing


def test_stay_admits_the_workspaces_jobs_again_and_the_dropped_stay_gone() -> None:
    """§9.1 step 3: "**Stay** cancels the switch until A has closed; A stays open and its dropped jobs are gone"."""
    state, running = busy_with(user("save"))
    state, (preview,) = submit(state, user("preview"))
    state, _ = closing(state)
    state, effects = run(state, WorkspaceStayed())
    assert effects == []
    assert not state.closing
    assert state.queued == ()
    state, (again,) = submit(state, user("preview"))
    state, effects = run(state, JobDone(running, ran_user_code=False))
    assert started(effects) == [again]
    assert preview != again


def test_the_close_after_a_quiesce_clears_it() -> None:
    state, _ = closing(ready(W1))
    state, _ = run(state, WorkspaceClosed())
    assert not state.closing
    assert state.open_workspace is None
    state, effects = run(state, Submit(user("preview")))
    assert effects == [Refused("WORKSPACE_NOT_OPEN")]


def test_a_close_without_a_quiesce_answers_even_a_queued_confirmed_save_and_leaves_a_running_one() -> None:
    """S0187 decision: the switch closes only once quiet; a caller that closes at once (the boot's not-recorded path)
    leaves no job of the closed workspace queued: each is answered, nothing of it ran, so `WORKSPACE_NOT_OPEN` is
    true. A running confirmed save is never ended."""
    state, running = busy_with(user("save"))
    state, (save, preview) = submit(state, user("save"), user("preview"))
    state, effects = run(state, WorkspaceClosed())
    assert sorted(e.job_id for e in effects if isinstance(e, Dropped)) == [save, preview]
    assert not any(isinstance(e, EndEngine) for e in effects)
    assert state.running is not None
    assert state.running.job.id == running


def test_a_close_without_a_quiesce_ends_a_running_read() -> None:
    state, jid = busy_with(user("preview"))
    state, effects = run(state, WorkspaceClosed())
    assert EndEngine("cancel") in effects
    assert Dropped(jid) in effects
    assert state.running is None


# -- the quit (§9.3 steps 2-3; §4 "Quit anyway"; S0189) --------------------------------------------------------------

BIG = QueuePolicy(max_queued=16)


def big(state: QueueState, event: Event) -> tuple[QueueState, list[Effect]]:
    step = transition(BIG, state, event)
    return step.state, list(step.effects)


def quit_keeps(job: Job) -> bool:
    """§9.3 step 2, written from the spec: a confirmed save, a `create` or a `copy` is kept and finishes ("like a
    confirmed save"); step 3: a switch's or the boot's `recover_all` is ended only by Quit anyway."""
    return job.kind in ("create", "copy", "recover_all") or (job.kind == "save" and job.confirmed)


def quit_keeps_running(r: Running) -> bool:
    """A running job the quit leaves to finish: one it keeps queued, and any job past its commit point or reading its
    outcome from disk (§4: only Quit anyway ends a writing job past its commit point; §6.6)."""
    return quit_keeps(r.job) or r.past_commit or r.outcome_owed


def may_have_written(r: Running) -> bool:
    """A running job Quit anyway cuts may have written: past its commit point, a `create` or `copy` (it writes its
    files before its commit point, §8.2 step 3), a `recover_all` after its listing (§8.1: it undoes journal by
    journal). A save before its commit point wrote nothing, also one reading its outcome from disk (its engine died
    before `Proceed`: save.py answers it `ENGINE_STOPPED`, "not done"; S0189 round 1, RT-F2)."""
    if r.past_commit or r.job.kind in ("create", "copy"):
        return True
    return r.job.kind == "recover_all" and r.listed


QUIT_SPECS = [
    user("preview"),
    user("bql"),
    user("rebuild"),
    background("rebuild"),
    background("save"),
    user("save"),
    user("create", None),
    user("copy", None),
    switch_job("recover_all"),
    switch_job("open", W1),
]
QUIT_IDS = ["preview", "bql", "rebuild", "bg rebuild", "bg save", "save", "create", "copy", "recover_all", "open"]


def confirmations(state: QueueState) -> list[QuitAnyway]:
    """Quit anyway on the facts of `state` and on two confirmations that are no longer true (round 1, RT-F1)."""
    facts = quit_facts(state)
    stale = (dataclasses.replace(facts, waiting=facts.waiting + 1), dataclasses.replace(facts, saving=not facts.saving))
    return [QuitAnyway(facts), *(QuitAnyway(f) for f in stale)]


def quitting(state: QueueState) -> tuple[QueueState, list[Effect]]:
    return run(state, QuitStarted())


def anyway(state: QueueState) -> tuple[QueueState, list[Effect]]:
    """Quit anyway confirmed on the confirmation of `state` (the facts the screen read from it)."""
    return run(state, QuitAnyway(quit_facts(state)))


@pytest.mark.parametrize("spec", QUIT_SPECS, ids=QUIT_IDS)
def test_while_quitting_every_new_job_is_refused_closing(spec: JobSpec) -> None:
    """§9.3 step 2: the app is closing; a job asked for now never runs (`ENGINE_UNAVAILABLE {closing}`: "did not do
    this", true), so the work the quit waits for only shrinks: whatever the job names (a workspace, the app, a
    switch's or the boot's own job), during a window or not."""
    for exclusive in (False, True):
        state, _ = quitting(dataclasses.replace(ready(W1), exclusive=exclusive))
        after, effects = run(state, Submit(spec))
        assert effects == [Refused("ENGINE_UNAVAILABLE")]
        assert after == state


def test_the_quit_drops_every_queued_job_that_loses_nothing_and_keeps_the_ones_that_must_finish() -> None:
    """§9.3 step 2: "The same quiesce as §9.1 step 2, for the open workspace ..., with no target. Creates and copies
    are app-scoped and confirmed, so ... a queued or running `create` or `copy` is kept and finishes, like a confirmed
    save"; step 3: a `recover_all` is ended only by Quit anyway. An `open` loses nothing (the next start opens again).
    Each dropped job is answered as never run."""
    state, running = busy_with(user("save"), QueueState(engine_lock="free", open_workspace=W1))
    ids: dict[str, int] = {}
    for spec, name in zip(QUIT_SPECS, QUIT_IDS, strict=True):
        state, effects = big(state, Submit(spec))
        (queued,) = [e for e in effects if isinstance(e, Queued)]
        ids[name] = queued.job_id
    state, effects = big(state, QuitStarted())
    dropped = {name for name, jid in ids.items() if QuitEnded(jid, may_have_written=False) in effects}
    assert dropped == {"preview", "bql", "rebuild", "bg rebuild", "bg save", "open"}
    assert [j.id for j in state.queued] == [ids[n] for n in ("save", "create", "copy", "recover_all")]
    assert not any(isinstance(e, EndEngine) for e in effects), "the running confirmed save was ended"
    assert state.running is not None
    assert state.running.job.id == running
    assert state.quitting


@pytest.mark.parametrize(
    "spec",
    [user("preview"), user("bql"), background("rebuild"), background("save"), switch_job("open", W2)],
    ids=["preview", "bql", "bg rebuild", "bg save before its commit point", "open"],
)
def test_the_quit_ends_a_running_job_that_loses_nothing_with_a_cancel_and_answers_it(spec: JobSpec) -> None:
    """§9.3 step 2 (§9.1 step 2's rule): a running read, a background save before its commit point and an open are
    ended (`cancel`, not a stop); nothing of them wrote."""
    state, jid = busy_with(spec, QueueState(engine_lock="free", open_workspace=W1, exclusive=spec.owner == "switch"))
    state, effects = quitting(state)
    assert effects == [EndEngine("cancel"), ArmAdviceTimer(state.epoch), QuitEnded(jid, may_have_written=False)]
    assert state.running is None
    assert quit_done(state)


@pytest.mark.parametrize("kind", ["save", "create", "copy"])
@pytest.mark.parametrize("past", [False, True], ids=["before its commit point", "past its commit point"])
def test_the_quit_never_ends_a_running_confirmed_write(kind: JobKind, past: bool) -> None:
    """Must-not-pass: the quit drops a confirmed write. §9.3 step 2: kept "like a confirmed save", before or past its
    commit point; its gate is still answered."""
    state, jid = busy_with(user(kind, W1 if kind == "save" else None))
    if past:
        state = past_commit(state, jid)
    state, effects = quitting(state)
    assert effects == []
    assert state.running is not None
    assert state.running.job.id == jid
    assert not quit_done(state)
    if not past:
        _, effects = run(state, Gate(jid))
        assert effects == [Proceed(jid)]


def test_the_quit_never_ends_a_background_save_past_its_commit_point_or_reading_its_outcome() -> None:
    """§4: past the commit point only Quit anyway ends a writing job; §6.6: one reading its outcome may have
    written."""
    state, jid = busy_with(background("save"))
    state, effects = quitting(past_commit(state, jid))
    assert effects == []
    assert state.running is not None
    state, jid = busy_with(background("save"))
    state, _ = run(state, EngineDied(1), EngineNeeded(jid))
    state, effects = quitting(state)
    assert not any(isinstance(e, QuitEnded | EndEngine) for e in effects)
    assert state.running is not None
    assert state.running.job.id == jid


@pytest.mark.parametrize("listed", [False, True])
def test_the_quit_never_ends_a_running_recover_all(listed: bool) -> None:
    """§9.3 step 3: "A quit during a switch's or the boot's `recover_all` asks its own confirmation instead and ends it
    the same way" (Quit anyway); the quit alone keeps it."""
    state, jid = busy_with(switch_job("recover_all"), QueueState(engine_lock="free", exclusive=True))
    if listed:
        state, _ = run(state, RecoveryListed(jid))
    state, effects = quitting(state)
    assert effects == []
    assert state.running is not None
    assert not quit_done(state)


def test_a_kept_queued_save_still_starts_while_quitting_and_the_quit_is_done_once_it_ends() -> None:
    """§9.3 step 3: "While saves finish"; done only when none of the work that must finish is queued or running."""
    state, read = busy_with(user("preview"))
    state, (save,) = submit(state, user("save"))
    state, effects = quitting(state)
    assert QuitEnded(read, may_have_written=False) in effects
    assert not quit_done(state)
    state, effects = run(state, EngineEnded())
    assert started(effects) == [save]
    assert not quit_done(state)
    state, effects = run(state, Gate(save), JobDone(save, ran_user_code=True))
    assert Finished(save) in effects
    assert quit_done(state)


def test_a_kept_save_whose_engine_died_still_gets_a_fresh_engine_to_read_its_outcome_while_quitting() -> None:
    """§6.6: a writing job whose engine died reads its outcome in a fresh engine; the quit refuses new jobs, never a
    kept job's next engine (it would be answered as if nothing was written)."""
    state, jid = busy_with(user("save"))
    state = past_commit(state, jid)
    state, _ = quitting(state)
    state, effects = run(state, EngineDied(1), EngineNeeded(jid), EngineEnded())
    assert [(e.job.id, e.reuse) for e in effects if isinstance(e, Start)] == [(jid, False)]


def test_the_quit_is_done_only_while_quitting_with_nothing_queued_or_running() -> None:
    assert not quit_done(ready(W1)), "done before any quit"
    state, _ = quitting(ready(W1))
    assert quit_done(state)
    state, _ = busy_with(user("save"))
    state, _ = quitting(state)
    assert not quit_done(state)


def test_the_quit_again_and_quit_anyway_again_change_nothing() -> None:
    """@regression-guard (round 1 added a stale confirmation; it passes on the hand-off, which had nothing to cut)."""
    state, _ = busy_with(user("save"))
    state, _ = quitting(state)
    again, effects = quitting(state)
    assert effects == []
    assert again == state
    state, _ = anyway(state)
    for facts in (quit_facts(state), QuitFacts(saving=True, waiting=0, recovering=False, making=0)):
        again, effects = run(state, QuitAnyway(facts))
        assert effects == []
        assert again == state


def test_the_requesters_own_cancel_of_a_kept_save_still_works_while_quitting() -> None:
    """§4: a Cancel ends your own job before its commit point; the quit does not take that away."""
    state, jid = busy_with(user("save"))
    state, _ = quitting(state)
    state, effects = run(state, Cancel(jid))
    assert Cancelled(jid) in effects
    assert quit_done(state)


def test_quit_anyway_removes_every_queued_job_as_never_run() -> None:
    """@regression-guard (round 1 only begins the quit first: Quit anyway is offered only then). §9.3 step 3: "Quit
    anyway removes queued saves, creates and copies (nothing written)"; what comes after is refused."""
    state, _ = busy_with(switch_job("recover_all"), QueueState(engine_lock="free", exclusive=True))
    state, effects = big(state, Submit(user("create", None)))
    (create,) = [e.job_id for e in effects if isinstance(e, Queued)]
    state, effects = big(state, Submit(user("copy", None)))
    (copy,) = [e.job_id for e in effects if isinstance(e, Queued)]
    state, _ = quitting(state)
    state, effects = anyway(state)
    assert QuitEnded(create, may_have_written=False) in effects
    assert QuitEnded(copy, may_have_written=False) in effects
    assert state.queued == ()
    assert state.running is None
    assert state.quitting
    assert quit_done(state)
    _, effects = run(state, Submit(user("preview", None)))
    assert effects == [Refused("ENGINE_UNAVAILABLE")]


@pytest.mark.parametrize(
    ("spec", "past", "listed", "written"),
    [
        (user("save"), False, False, False),
        (user("save"), True, False, True),
        (user("create", None), False, False, True),
        (user("create", None), True, False, True),
        (user("copy", None), False, False, True),
        (switch_job("recover_all"), False, False, False),
        (switch_job("recover_all"), False, True, True),
    ],
    ids=[
        "save before its commit point",
        "save past its commit point",
        "create before its commit point",
        "create past its commit point",
        "copy",
        "recover_all before its listing",
        "recover_all after its listing",
    ],
)
def test_quit_anyway_ends_the_running_job_with_its_own_reason_and_says_whether_it_may_have_written(
    spec: JobSpec, past: bool, listed: bool, written: bool
) -> None:
    """§4: "Quit anyway (§9.3) is the one case where we end a writing job past its commit point"; §5.2: the reason
    `quit_anyway` is recorded before the signal. Its answer may say "nothing done" only when nothing of it can have
    written (INV-22: fail closed)."""
    base = QueueState(engine_lock="free", open_workspace=W1, exclusive=spec.owner == "switch")
    state, jid = busy_with(spec, base)
    if past:
        state = past_commit(state, jid)
    if listed:
        state, _ = run(state, RecoveryListed(jid))
    state, _ = quitting(state)
    state, effects = anyway(state)
    assert effects == [EndEngine("quit_anyway"), ArmAdviceTimer(state.epoch), QuitEnded(jid, may_have_written=written)]
    assert state.running is None
    assert state.slot == "ending"
    # its late answer changes nothing: the table no longer runs it
    after, late = run(state, JobDone(jid, ran_user_code=True))
    assert late == []
    assert after == state


@pytest.mark.parametrize(
    ("spec", "past", "written"),
    [(user("save"), True, True), (user("save"), False, False), (user("create", None), False, True)],
    ids=["save past its commit point", "save before its commit point", "create before its commit point"],
)
def test_quit_anyway_cuts_a_job_reading_its_outcome_without_an_engine_to_end_and_says_whether_it_may_have_written(
    spec: JobSpec, past: bool, written: bool
) -> None:
    """A writing job whose engine died waits for a fresh engine to read its outcome from disk (§6.6). Quit anyway cuts
    it with no engine to end. A save whose engine died before its commit point (`Proceed` never sent) wrote nothing:
    "did not do this", as save.py itself answers it (`ENGINE_STOPPED`), never "may have been done" (round 1, RT-F2);
    past it, or a create (it writes before its commit point), it may have written."""
    state, jid = busy_with(spec)
    if past:
        state = past_commit(state, jid)
    state, _ = run(state, EngineDied(1), EngineNeeded(jid))
    assert state.running is not None
    assert state.running.outcome_owed
    assert state.slot == "ending"
    state, _ = quitting(state)
    state, effects = anyway(state)
    assert effects == [QuitEnded(jid, may_have_written=written)]
    assert state.running is None


def test_quit_anyway_acts_only_on_the_facts_the_user_confirmed() -> None:
    """Must-not-pass (round 1, RT-F1): the confirmation was read while S2 waited ("1 more change waiting to be saved
    will not be saved."); S1 ended and S2 started before the press, so that sentence is no longer true (S2 may pass
    its commit point). Quit anyway on the old facts changes nothing (the screen shows the confirmation of now); on the
    facts of now it cuts."""
    state, s1 = busy_with(user("save"))
    state, (s2,) = submit(state, user("save"))
    state, _ = quitting(state)
    shown = quit_facts(state)
    assert shown == QuitFacts(saving=True, waiting=1, recovering=False, making=0)
    state, _ = run(state, Gate(s1), JobDone(s1, ran_user_code=False))
    assert state.running is not None
    assert state.running.job.id == s2
    state = past_commit(state, s2)
    after, effects = run(state, QuitAnyway(shown))
    assert effects == []
    assert after == state
    after, effects = anyway(state)
    assert QuitEnded(s2, may_have_written=True) in effects
    assert quit_done(after)


@pytest.mark.parametrize(
    "facts",
    [
        QuitFacts(saving=False, waiting=0, recovering=False, making=0),
        QuitFacts(saving=True, waiting=0, recovering=False, making=0),
        QuitFacts(saving=True, waiting=1, recovering=False, making=0),
    ],
    ids=["nothing", "the facts of now", "a waiting save"],
)
def test_quit_anyway_before_any_quit_changes_nothing_whatever_it_carries(facts: QuitFacts) -> None:
    """Must-not-pass (round 1, RT-F1, RT-F4): before the quit began no confirmation was offered, so none can have
    been confirmed: a running save is never cut, and the quit is not begun."""
    state, _ = busy_with(user("save"))
    assert not quit_offered(state)
    after, effects = run(state, QuitAnyway(facts))
    assert effects == []
    assert after == state


def test_quit_anyway_once_nothing_is_left_changes_nothing() -> None:
    """@regression-guard (round 1: the hand-off already did nothing here; now nothing is offered, so nothing acts)."""
    state, _ = quitting(ready(W1))
    assert quit_done(state)
    after, effects = run(state, QuitAnyway(quit_facts(state)))
    assert effects == []
    assert after == state


def test_our_cancel_and_the_quit_never_send_quit_anyway_only_quit_anyway_does() -> None:
    state, jid = busy_with(user("save"))
    state = past_commit(state, jid)
    for event in (Cancel(jid), QuitStarted(), WorkspaceClosing(), WorkspaceClosed()):
        _, effects = run(state, event)
        assert EndEngine("quit_anyway") not in effects
        assert not any(isinstance(e, EndEngine) for e in effects), f"{type(event).__name__} ended a save past its gate"


# -- Cancel (§4) ------------------------------------------------------------------------------------------------------


def test_cancel_of_a_queued_job_removes_it_and_nothing_ran() -> None:
    state, running = busy_with(user("bql"))
    state, (jid,) = submit(state, user("preview"))
    state, effects = run(state, Cancel(jid))
    assert effects == [Cancelled(jid)]
    assert all(j.id != jid for j in state.queued)
    assert state.running is not None
    assert state.running.job.id == running, "the running read is its own requester's to cancel"


def test_cancel_of_a_running_read_ends_its_engine_with_reason_cancel() -> None:
    state, jid = busy_with(user("preview"))
    state, effects = run(state, Cancel(jid))
    assert effects == [EndEngine("cancel"), ArmAdviceTimer(state.epoch), Cancelled(jid)]
    assert state.running is None
    assert state.slot == "ending"


def test_three_cancels_in_a_row_are_three_cancel_ends_never_a_crash() -> None:
    """§14 Cancel: the reason is recorded before the signal, so the supervision never counts these as stops."""
    state = ready()
    reasons: list[str] = []
    for _ in range(3):
        state, jid = busy_with(user("bql"), state)
        state, effects = run(state, Cancel(jid), EngineEnded())
        reasons += ends(effects)
    assert reasons == ["cancel", "cancel", "cancel"]


def test_a_save_cancelled_before_its_commit_point_ends_and_the_gate_after_it_is_ignored() -> None:
    """§4: the commit point is one table step. A Cancel processed before the `gate` wins: the engine is ended, the
    outcome is `cancelled`, and the gate the dying engine may still send changes nothing."""
    state, jid = busy_with(user("save"))
    state, effects = run(state, Cancel(jid))
    assert effects == [EndEngine("cancel"), ArmAdviceTimer(state.epoch), Cancelled(jid)]
    state, effects = run(state, Gate(jid))
    assert effects == []
    assert Proceed(jid) not in effects


def test_a_cancel_after_proceed_is_too_late_and_the_save_finishes() -> None:
    for kind in sorted(WRITING):
        state, jid = busy_with(user(kind, W1 if kind == "save" else None))
        state = past_commit(state, jid)
        state, effects = run(state, Cancel(jid))
        assert effects == [TooLate(jid)]
        assert state.running is not None
        assert state.running.past_commit
        assert state.slot == "busy"
        state, effects = run(state, JobDone(jid, ran_user_code=True))
        assert Finished(jid) in effects


def test_the_gate_is_answered_only_for_a_running_writing_job_before_its_commit_point() -> None:
    state, jid = busy_with(user("preview"))
    assert run(state, Gate(jid))[1] == []
    state, jid = busy_with(user("save"))
    state = past_commit(state, jid)
    assert run(state, Gate(jid))[1] == []
    assert run(state, Gate(jid + 100))[1] == []


def test_a_gate_from_an_engine_being_ended_changes_nothing() -> None:
    """§4: the commit point is decided only for the engine the job runs on; a `gate` from one we are ending must not
    put the job past its commit point, or the user's Cancel would turn into "too late" for work not committed."""
    state, jid = busy_with(user("save"))
    state, _ = run(state, RetireEngine(jid))
    state, effects = run(state, Gate(jid))
    assert effects == []
    assert state.running is not None
    assert not state.running.past_commit


def test_the_advice_stays_while_the_slot_is_still_held_when_the_lock_frees() -> None:
    """§5.2: the advice stays while a signalled process holds the slot, whatever else changes."""
    state = QueueState(slot="ending", engine_lock="waiting", advice=True, epoch=3)
    state, effects = run(state, EngineLockFree())
    assert state.advice
    assert HideAdvice() not in effects


def test_recover_all_between_engines_has_no_cancel() -> None:
    """Model `UserCancelRunning`: `RJ.k = "recover" => eng.st = "busy"`: recover-all waiting for a new engine holds
    none, so there is nothing to cancel (a stuck slot gets the advice on the timer, §5.2). §8.1's Cancel per
    journal ends the engine of the journal in hand (BL-0151)."""
    state, jid = busy_with(switch_job("recover_all"), QueueState(engine_lock="free", exclusive=True))
    state, _ = run(state, RetireEngine(jid), EngineNeeded(jid))
    assert state.slot == "ending"
    state, effects = run(state, Cancel(jid))
    assert effects == []
    assert state.running is not None
    assert state.running.job.id == jid
    state, effects = run(state, EngineEnded())
    assert started(effects) == [jid]


def test_a_save_between_engines_is_its_requesters_to_cancel_and_nothing_more_is_signalled() -> None:
    """§4: a running job before its commit point is its requester's to cancel, also while it waits for its next
    engine; model `UserCancelRunning` (`eng.st = "busy" \\/ ctl.pc \\in SpawnPcs`) and `CancelEng` (a job between two
    engines holds none, so no second signal)."""
    state, jid = busy_with(user("save"))
    state, _ = run(state, RetireEngine(jid), EngineNeeded(jid))
    assert state.slot == "ending"
    state, effects = run(state, Cancel(jid))
    assert effects == [Cancelled(jid)]
    assert state.running is None
    state, effects = run(state, EngineEnded())
    assert started(effects) == [], "the cancelled save got its next engine"


def test_a_background_job_has_no_cancel_of_its_own() -> None:
    state, jid = busy_with(background("rebuild"))
    state, effects = run(state, Cancel(jid))
    assert effects == []
    assert state.running is not None


# -- Cancel ends only your own job (§4; ADR-0068 D7) -----------------------------------------------------------------


def waiting_behind(spec: JobSpec, *, past: bool = False, gone: bool = False) -> tuple[QueueState, int, int]:
    """`spec` runs (past its commit point if `past`, its requester gone if `gone`); a user's preview waits."""
    state, running = busy_with(spec)
    if past:
        state = past_commit(state, running)
    if gone:
        state, _ = run(state, ClientGone(running))
    state, (waiting,) = submit(state, user("preview"))
    return state, running, waiting


@pytest.mark.parametrize(
    ("spec", "gone"),
    [
        (background("rebuild"), False),
        (background("save"), False),
        (user("open"), True),
    ],
    ids=["hung-bg-rebuild", "hung-bg-save-before-commit", "open-gone"],
)
def test_a_waiting_users_cancel_never_ends_the_job_running_ahead(spec: JobSpec, *, gone: bool) -> None:
    """ADR-0068 D7 (owner, 2026-11-01: "Keep B7 (Recommended)"): a Cancel only ever ends your own job. Work nobody
    waits for (the background rebuild after a save, a background save before its commit point, an open whose tab
    closed) is no longer ended by another user's Cancel: the waiting user's own request is cancelled, with the answer
    that the earlier work cannot be stopped from here."""
    state, running, waiting = waiting_behind(spec, gone=gone)
    state, effects = run(state, Cancel(waiting))
    assert effects == [Cancelled(waiting, cannot_stop_ahead=True)]
    assert state.running is not None
    assert state.running.job.id == running
    assert state.slot == "busy"
    assert waiting not in [j.id for j in state.queued]


@pytest.mark.parametrize("kind", sorted(READS))
def test_a_read_whose_requester_has_gone_still_ends(kind: JobKind) -> None:
    """ADR-0068 D7: "A read whose requester has gone still ends" (its client's going away ends it, §4)."""
    state, running = busy_with(user(kind))
    state, effects = run(state, ClientGone(running))
    assert EndEngine("cancel") in effects
    assert Cancelled(running) in effects
    assert state.running is None


@pytest.mark.parametrize(
    ("spec", "past", "gone"),
    [
        (background("save"), True, False),
        (user("save"), True, False),
        (user("save"), False, True),
        (user("save"), False, False),
        (user("create", None), False, False),
        (user("create", None), False, True),
        (user("copy", None), False, False),
        (user("copy", None), True, True),
    ],
    ids=[
        "bg-save-past-commit",
        "user-save-past-commit",
        "confirmed-save-tab-closed",
        "confirmed-save",
        "create",
        "create-gone",
        "copy",
        "copy-past-gone",
    ],
)
def test_a_waiting_users_cancel_cannot_end_confirmed_or_committed_work(
    spec: JobSpec, *, past: bool, gone: bool
) -> None:
    state, running, waiting = waiting_behind(spec, past=past, gone=gone)
    state, effects = run(state, Cancel(waiting))
    assert effects == [Cancelled(waiting, cannot_stop_ahead=True)]
    assert state.running is not None
    assert state.running.job.id == running
    assert state.slot == "busy"
    state, effects = run(state, AdviceTimer(state.epoch))
    assert effects == [], "no quit advice on a timer for work that may only be slow"


@pytest.mark.parametrize("kind", ["preview", "rebuild", "bql", "open"])
def test_a_read_whose_requester_is_present_is_that_requesters_to_cancel(kind: JobKind) -> None:
    state, running, waiting = waiting_behind(user(kind))
    state, effects = run(state, Cancel(waiting))
    assert effects == [Cancelled(waiting)]
    assert state.running is not None
    assert state.running.job.id == running


def test_recover_all_is_never_ended_by_another_jobs_cancel() -> None:
    state, recover = busy_with(switch_job("recover_all"), QueueState(engine_lock="free", exclusive=True))
    state, (open_,) = submit(state, switch_job("open", W2))
    state, effects = run(state, Cancel(open_))
    assert effects == [Cancelled(open_)]
    assert state.running is not None
    assert state.running.job.id == recover


def test_recover_all_whose_requester_is_gone_is_not_the_waiting_users_to_cancel() -> None:
    """§4, model `UserCancelQueued`: the waiting user is spared the "cannot be stopped" answer only when the running
    job is a read, an open or a recover-all *whose own requester is present* (`RJ.req = "present"`). Today no event
    takes a switch job's requester away (`ClientGone` ignores it); the rule is the model's, for every state."""
    gone = Job(5, "recover_all", None, True, False, "switch", False)
    state = QueueState(
        queued=(Job(6, "create", None, True, True, "user", True),),
        running=Running(gone),
        slot="busy",
        engine_lock="free",
        exclusive=True,
        next_id=7,
    )
    state, effects = run(state, Cancel(6))
    assert effects == [Cancelled(6, cannot_stop_ahead=True)]


def test_a_switch_job_waiting_for_a_signalled_process_to_end_is_the_users_to_cancel() -> None:
    """§9.1 step 3: the switch's own job is the user's to cancel "while ... still queued behind other work (a create
    or copy started earlier, or a process that has not ended)"; model `SwitchJobBehind` (`~SlotFree`)."""
    state, jid = busy_with(user("preview"))
    state, _ = run(state, Cancel(jid), WorkspaceClosed(), ExclusiveBegan())
    assert state.slot == "ending"
    assert state.running is None
    state, (recover,) = submit(state, switch_job("recover_all"))
    state, effects = run(state, Cancel(recover))
    assert effects == [Cancelled(recover)]
    assert state.queued == ()


def test_a_switch_job_queued_behind_other_work_is_the_users_to_cancel() -> None:
    """§9.1 step 3, §9.2 (fidelity review 2, M4)."""
    state, create = busy_with(user("create", None), ready(None))
    state, _ = run(state, ExclusiveBegan())
    state, (recover,) = submit(state, switch_job("recover_all"))
    state, effects = run(state, Cancel(recover))
    assert effects == [Cancelled(recover, cannot_stop_ahead=True)]
    assert state.running is not None
    assert state.running.job.id == create


def test_a_switchs_recover_all_behind_a_stuck_orphan_engine_waits_gets_the_advice_and_is_the_users_to_cancel() -> None:
    """@regression-guard (the table already does it; BL-0154 asked for the test). BL-0154 (S0188): an engine that died,
    or that we signalled, and whose group never drains (stuck in the kernel,
    an orphan of a quit or a crash) holds the slot; the switch's recover-all waits behind it, the advice shows on the
    timer (§5.2), and the user's Cancel removes it (the switch's cancelled screen)."""
    state, jid = busy_with(user("preview"))
    state, _ = run(state, JobDone(jid, ran_user_code=True), WorkspaceClosed(), ExclusiveBegan())
    assert state.slot == "ending"  # retired; its end is never reported
    state, (recover,) = submit(state, switch_job("recover_all"))
    assert state.running is None
    state, effects = run(state, AdviceTimer(state.epoch))
    assert ShowAdvice() in effects
    state, effects = run(state, Cancel(recover))
    assert effects == [Cancelled(recover)]


def test_a_second_recover_all_in_a_later_window_runs_on_the_idle_engine_of_the_first() -> None:
    """@regression-guard (the table already does it; BL-0154 asked for the test). BL-0154 (S0188): the boot's
    recover-all ran no user code, so its engine is idle; a switch's recover-all (a
    second one in the session: a switch, Retry or Back) starts only in its own window and reuses it."""
    state, (first,) = submit(ready(None), switch_job("recover_all"))
    assert state.running is None  # no window: a switch's job never starts outside one
    state, effects = run(state, ExclusiveBegan())
    assert started(effects) == [first]
    state, _ = run(state, JobDone(first, ran_user_code=False), ExclusiveEnded())
    assert state.slot == "idle"
    state, (second,) = submit(state, switch_job("recover_all"))
    assert state.running is None
    state, effects = run(state, ExclusiveBegan())
    starts = [e for e in effects if isinstance(e, Start)]
    assert [s.job.id for s in starts] == [second]
    assert starts[0].reuse


# -- a client that goes away (§4) -------------------------------------------------------------------------------------


@pytest.mark.parametrize("kind", sorted(READS))
def test_a_client_that_goes_away_cancels_its_read(kind: JobKind) -> None:
    state, jid = busy_with(user(kind))
    state, effects = run(state, ClientGone(jid))
    assert EndEngine("cancel") in effects
    assert Cancelled(jid) in effects
    state, _ = busy_with(user("bql"))
    state, (queued,) = submit(state, user(kind))
    state, effects = run(state, ClientGone(queued))
    assert effects == [Cancelled(queued)]
    assert state.queued == ()


def test_the_switchs_open_loses_its_requester_when_its_window_closes() -> None:
    """§4: another job's Cancel may end "a preview, rebuild, BQL or open build whose requester has gone (its request
    aborted or its window closed)"; model `UserCloseTab` (`RJ.own \\in {"user","app"} \\/ RJ.k = "open"`)."""
    state = QueueState(engine_lock="free", exclusive=True)
    state, open_ = busy_with(switch_job("open", W2), state)
    state, effects = run(state, ClientGone(open_))
    assert effects == []
    assert state.running is not None
    assert not state.running.job.requester_present


def test_a_switch_jobs_queued_job_has_no_tab_to_close() -> None:
    """Model `UserCloseTab`: a queued job loses its requester only when it is the user's or the app's
    (`q[i].own \\in {"user","app"}`); the switch's own queued job is ended by its Cancel or the switch (§9.1)."""
    state, _ = busy_with(user("create", None), ready(None))
    state, _ = run(state, ExclusiveBegan())
    state, (open_,) = submit(state, switch_job("open", W2))
    before = state
    state, effects = run(state, ClientGone(open_))
    assert effects == []
    assert state == before


@pytest.mark.parametrize("kind", ["save", "create", "copy"])
def test_a_client_that_goes_away_never_cancels_a_confirmed_job(kind: JobKind) -> None:
    ws = W1 if kind == "save" else None
    state, jid = busy_with(user(kind, ws))
    state, effects = run(state, ClientGone(jid))
    assert effects == []
    assert state.running is not None
    assert not state.running.job.requester_present
    state, _ = busy_with(user("bql"), ready())
    state, (queued,) = submit(state, user(kind, ws))
    state, effects = run(state, ClientGone(queued))
    assert effects == []
    assert [j.id for j in state.queued] == [queued]


# -- the advice on the timer (§5.2, N3) -------------------------------------------------------------------------------


def test_a_signalled_process_that_has_not_ended_gets_the_advice_with_or_without_a_waiting_job() -> None:
    for wait in (False, True):
        state, jid = busy_with(user("preview"))
        if wait:
            state, _ = submit(state, user("bql"))
        state, effects = run(state, Cancel(jid))
        timers = [e for e in effects if isinstance(e, ArmAdviceTimer)]
        assert timers == [ArmAdviceTimer(state.epoch)]
        state, effects = run(state, AdviceTimer(state.epoch))
        assert effects == [ShowAdvice()]
        state, effects = run(state, EngineEnded())
        assert effects[0] == HideAdvice()


def test_a_retire_whose_drain_never_finishes_gets_the_advice() -> None:
    state, jid = busy_with(user("preview"))
    state, _ = submit(state, user("bql"))
    state, _ = run(state, JobDone(jid, ran_user_code=True))
    state, effects = run(state, AdviceTimer(state.epoch))
    assert effects == [ShowAdvice()]


def test_an_old_timer_does_not_show_the_advice_for_a_later_process() -> None:
    state, jid = busy_with(user("preview"))
    state, _ = run(state, Cancel(jid))
    old = state.epoch
    state, _ = run(state, EngineEnded())
    state, jid = busy_with(user("bql"), state)
    state, _ = run(state, Cancel(jid))
    state, effects = run(state, AdviceTimer(old))
    assert effects == []


# -- the engine lock before every spawn (§5.1, §15; S0053 verifier round 2; S0058) ----------------------------------


def test_after_the_first_engine_a_fresh_one_waits_for_the_engine_lock_again() -> None:
    """§15: "A plugin child that left the engine's group (`setsid`) and inherited the engine lock holds it until it
    exits"; §5.1: "The sidecar waits for it before every fresh engine", not only at boot (S0053 verifier round 2)."""
    state, first = busy_with(user("preview"))
    assert state.engine_lock == "unchecked", "a fresh start used up the wait"
    state, _ = run(state, JobDone(first, ran_user_code=True), EngineEnded())
    step = transition(POLICY, state, Submit(user("bql")))
    assert [type(e) for e in step.effects] == [Queued, WaitEngineLock, ArmAdviceTimer]
    assert step.state.engine_lock == "waiting"
    assert step.state.running is None, "an engine started before the lock was waited for"
    step = transition(POLICY, step.state, EngineLockFree())
    assert [type(e) for e in step.effects] == [Start]


def test_a_reused_engine_needs_no_wait() -> None:
    state, first = busy_with(user("preview"))
    state, _ = run(state, JobDone(first, ran_user_code=False))
    step = transition(POLICY, state, Submit(user("bql")))
    assert [type(e) for e in step.effects] == [Queued, Start]
    (start,) = [e for e in step.effects if isinstance(e, Start)]
    assert start.reuse


def test_one_wait_at_a_time_and_jobs_wait_behind_it() -> None:
    state, first = busy_with(user("preview"))
    state, _ = run(state, Cancel(first), EngineEnded())
    step = transition(POLICY, state, Submit(user("bql")))
    step = transition(POLICY, step.state, Submit(user("preview")))
    assert [type(e) for e in step.effects] == [Queued], "a second wait while one is under way"
    step = transition(POLICY, step.state, EngineLockFree())
    assert [e.job.kind for e in step.effects if isinstance(e, Start)] == ["bql"]


def test_a_mid_job_fresh_engine_waits_for_the_lock_too() -> None:
    state, jid = busy_with(user("save"))
    state, _ = run(state, RetireEngine(jid), EngineNeeded(jid))
    step = transition(POLICY, state, EngineEnded())
    assert WaitEngineLock() in step.effects
    assert started(step.effects) == []
    step = transition(POLICY, step.state, EngineLockFree())
    assert started(step.effects) == [jid]


def test_the_advice_shows_while_a_wait_within_the_session_lasts() -> None:
    """§5.1, limit "inherited lock": "all ledger work waits, with the advice"; §11: "the slot is held by a signalled
    process that has not ended, or the
    sidecar waits for the engine lock" share one text; a wait that lasts past the display delay is either."""
    state, first = busy_with(user("preview"))
    state, _ = run(state, Cancel(first), EngineEnded())
    step = transition(POLICY, state, Submit(user("bql")))
    (timer,) = [e for e in step.effects if isinstance(e, ArmAdviceTimer)]
    step = transition(POLICY, step.state, AdviceTimer(timer.epoch))
    assert step.effects == (ShowAdvice(),)
    step = transition(POLICY, step.state, EngineLockFree())
    assert step.effects[0] == HideAdvice()
    assert started(step.effects) != []


def test_a_failed_wait_ends_the_jobs_that_need_an_engine_and_starts_none() -> None:
    """S0053 verifier round 2: "wait for the engine lock before every spawn, also after a failed wait at boot" (an
    `OSError`: a file where `locks/` belongs). An earlier session's engine may still run, so no engine starts; the
    waiting jobs end at once with the engine unavailable rather than waiting for ever."""
    state, _ = run(QueueState(open_workspace=W1), Boot())
    state, (recover,) = submit(state, switch_job("recover_all"))
    state, (create,) = submit(state, user("create", None))
    step = transition(POLICY, state, EngineLockFailed())
    assert step.effects == (NoEngine(recover, "lock_failed"),)
    assert [j.id for j in step.state.queued] == [create], "a job that could not start yet was ended"
    assert step.state.engine_lock == "unchecked"
    assert step.state.running is None


def test_after_a_failed_wait_the_next_job_that_needs_an_engine_waits_again() -> None:
    state, _ = run(QueueState(open_workspace=W1), Boot())
    state, _ = run(state, ExclusiveEnded(), EngineLockFailed())
    step = transition(POLICY, state, Submit(user("preview")))
    assert [type(e) for e in step.effects] == [Queued, WaitEngineLock, ArmAdviceTimer]
    assert step.state.running is None
    step = transition(POLICY, step.state, EngineLockFree())
    assert len(started(step.effects)) == 1


def test_a_failed_wait_ends_a_running_job_that_asked_for_an_engine() -> None:
    state, jid = busy_with(user("save"))
    state, _ = run(state, RetireEngine(jid), EngineNeeded(jid))
    step = transition(POLICY, state, EngineEnded())
    step = transition(POLICY, step.state, EngineLockFailed())
    assert NoEngine(jid, "lock_failed") in step.effects
    assert step.state.running is None


def test_a_lock_answer_with_no_wait_under_way_changes_nothing() -> None:
    state, jid = busy_with(user("preview"))
    for event in (EngineLockFailed(), EngineLockFree()):
        step = transition(POLICY, state, event)
        assert step.effects == ()
        assert step.state.running is not None
        assert step.state.running.job.id == jid


# -- the engine unavailable (§5.3; model `DispatchUnavail`, `SpawnStep`; S0058) -------------------------------------


def unavailable(state: QueueState) -> QueueState:
    state, effects = run(state, EngineAvailability(available=False))
    assert started(effects) == []
    assert state.unavailable
    return state


def test_while_the_engine_is_unavailable_a_queued_job_ends_without_an_engine() -> None:
    """§5.3: "three stops in 300 s make the engine `Unavailable` until the oldest leaves the window, or Try again";
    §11's "no engine" row (`ENGINE_UNAVAILABLE`); model `DispatchUnavail`: the job is taken from the queue and
    refused, waited-for jobs first, and no engine starts."""
    state = unavailable(ready())
    step = transition(POLICY, state, Submit(background("rebuild")))
    assert [type(e) for e in step.effects] == [Queued, NoEngine]
    step2 = transition(POLICY, step.state, Submit(user("preview")))
    (queued,) = [e for e in step2.effects if isinstance(e, Queued)]
    assert NoEngine(queued.job_id, "unavailable") in step2.effects
    assert started(step2.effects) == []
    assert step2.state.queued == ()
    assert step2.state.running is None


def test_the_refusals_go_waited_for_first() -> None:
    state, running = busy_with(user("bql"))
    state, (bg, fg) = submit(state, background("rebuild"), user("preview"))
    state = unavailable(state)
    step = transition(POLICY, state, JobDone(running, ran_user_code=True))
    assert [e.job_id for e in step.effects if isinstance(e, NoEngine)] == [fg, bg]


def test_refusals_do_not_wait_for_the_slot() -> None:
    """Model `DispatchUnavail` needs no `SlotFree`: nothing will start, so the jobs need not wait for a drain."""
    state, jid = busy_with(user("preview"))
    state, _ = run(state, Cancel(jid))
    assert state.slot == "ending"
    state = unavailable(state)
    step = transition(POLICY, state, Submit(user("bql")))
    assert len([e for e in step.effects if isinstance(e, NoEngine)]) == 1


def test_a_job_the_window_does_not_reach_is_kept() -> None:
    """Only eligible jobs are refused: a create during the boot's window waits for the window, as it would for an
    engine (§3)."""
    state = unavailable(QueueState(engine_lock="free", exclusive=True))
    step = transition(POLICY, state, Submit(user("create", None)))
    assert [type(e) for e in step.effects] == [Queued]
    step = transition(POLICY, step.state, ExclusiveEnded())
    assert [type(e) for e in step.effects] == [NoEngine]


def test_a_running_job_that_asks_for_a_fresh_engine_while_unavailable_ends_without_one() -> None:
    """Model `SpawnStep`'s unavailable branch: "the save (or its R4) could not get an engine: refused, nothing
    written" (recover-all's `not_tried` marks are BL-0151's)."""
    state, jid = busy_with(user("save"))
    state, _ = run(state, RetireEngine(jid), EngineNeeded(jid))
    state = unavailable(state)
    step = transition(POLICY, state, EngineEnded())
    assert NoEngine(jid, "unavailable") in step.effects
    assert started(step.effects) == []
    assert step.state.running is None


def test_a_running_job_is_never_ended_by_the_engine_becoming_unavailable() -> None:
    state, jid = busy_with(user("preview"))
    state = unavailable(state)
    assert state.running is not None
    assert state.running.job.id == jid
    assert state.slot == "busy"


def test_an_idle_engine_is_not_reused_while_unavailable() -> None:
    """Model `Dispatch` needs `~Unavail` for every start, a reuse included."""
    state, jid = busy_with(user("preview"))
    state, _ = run(state, JobDone(jid, ran_user_code=False))
    state = unavailable(state)
    step = transition(POLICY, state, Submit(user("bql")))
    assert started(step.effects) == []
    assert NoEngine(2, "unavailable") in step.effects


def test_once_available_again_queued_jobs_start() -> None:
    state = unavailable(QueueState(engine_lock="free", exclusive=True))
    state, (create,) = submit(state, user("create", None))
    state, effects = run(state, EngineAvailability(available=True))
    assert not state.unavailable
    assert started(effects) == []
    state, effects = run(state, ExclusiveEnded())
    assert started(effects) == [create]


def test_try_again_while_unavailable_asks_for_the_engine_reset_and_lifts_nothing_yet() -> None:
    """§5.3 "Try again"; model `UserTryAgain` (`Unavail`): the client's stops are forgotten first (`ResetEngine`);
    the shell feeds `EngineAvailability(True)` once the reset is done, so no job starts on a client that would still
    refuse it (S0058 verifier F2: the reset is the scheduler's effect, never the caller's)."""
    state = unavailable(ready())
    step = transition(POLICY, state, TryAgain())
    assert step.effects == (ResetEngine(),)
    assert step.state.unavailable
    step = transition(POLICY, step.state, TryAgain())
    assert step.effects == (), "a second reset while the first one is under way"


def test_try_again_while_available_does_nothing() -> None:
    state, _ = busy_with(user("preview"))
    step = transition(POLICY, state, TryAgain())
    assert step.effects == ()
    assert step.state == state


def test_the_end_of_the_reset_lets_the_waiting_jobs_start() -> None:
    state = unavailable(QueueState(engine_lock="free", exclusive=True))
    state, _ = run(state, TryAgain())
    assert state.resetting
    state, (create,) = submit(state, user("create", None))
    state, effects = run(state, EngineAvailability(available=True), ExclusiveEnded())
    assert not state.resetting
    assert started(effects) == [create]


# -- Cancel offered (§4, §5.4: "Cancel where §4 allows"; S0053 verifier round 2) -----------------------------------


def test_cancel_is_offered_exactly_where_it_would_do_something() -> None:
    state, jid = busy_with(user("preview"))
    assert cancel_offered(POLICY, state, jid)
    state, (bg,) = submit(state, background("rebuild"))
    assert not cancel_offered(POLICY, state, bg), "a background job has no requester to cancel it"
    assert not cancel_offered(POLICY, state, 999)


def test_no_cancel_is_offered_for_a_recover_all_between_engines() -> None:
    """S0053 verifier round 2: the table answers a recover-all's Cancel between engines with nothing (model
    `UserCancelRunning`: `RJ.k = "recover" => eng.st = "busy"`), so no Cancel is shown there."""
    state, jid = busy_with(switch_job("recover_all"), QueueState(engine_lock="free", exclusive=True))
    assert cancel_offered(POLICY, state, jid)
    state, _ = run(state, RetireEngine(jid), EngineNeeded(jid))
    assert not cancel_offered(POLICY, state, jid)


def test_no_cancel_is_offered_past_the_commit_point() -> None:
    state, jid = busy_with(user("save"))
    state = past_commit(state, jid)
    assert not cancel_offered(POLICY, state, jid), 'past the commit point a Cancel is only "too late"'


def test_a_waiting_users_cancel_behind_work_they_cannot_end_is_offered() -> None:
    state, _, waiting = waiting_behind(user("save"))
    assert cancel_offered(POLICY, state, waiting)


# -- the model's properties, after every step (MAPPING.md §1.4) ------------------------------------------------------

KINDS: tuple[JobKind, ...] = ("open", "rebuild", "preview", "save", "bql", "recover_all", "create", "copy")


def eligible(state: QueueState, job: Job) -> bool:
    """§3, written from the spec: during a switch's or the boot's window only its own jobs; otherwise jobs of the
    open workspace and app-scoped ones."""
    if state.exclusive:
        return job.owner == "switch"
    return job.owner != "switch" and (job.workspace is None or job.workspace == state.open_workspace)


def slot_at_dispatch(before: QueueState, event: Event) -> str:
    """The engine slot after the event's own work and before any dispatch, written from §5.1 and §5.2: an ended
    engine frees it; a job that ran user code retires its engine; parse-only work leaves it idle for the next job;
    our end, a retire or a death leaves it ending until the group is drained. A death is the engine's in the slot
    only when it names that engine's number (§5.3)."""
    r = before.running
    if isinstance(event, EngineDied) and before.slot in ("busy", "idle") and event.engine == before.engine:
        return "ending"
    if isinstance(event, EngineEnded) and before.slot == "ending":
        return "none"
    if isinstance(event, JobDone) and r is not None and r.job.id == event.job_id and before.slot == "busy":
        return "ending" if event.ran_user_code else "idle"
    return before.slot


def check_step(policy: QueuePolicy, before: QueueState, event: Event, step: Step) -> None:
    after, effects = step.state, step.effects
    starts = [e for e in effects if isinstance(e, Start)]
    cancelled = {e.job_id for e in effects if isinstance(e, Cancelled)}
    dropped_ids = {e.job_id for e in effects if isinstance(e, Dropped)}  # S0187: the quiesce's and the close's ends
    dropped_ids |= {e.job_id for e in effects if isinstance(e, QuitEnded)}  # S0189: the quit's and Quit anyway's
    no_engine = [e for e in effects if isinstance(e, NoEngine)]
    _check_recover_all(before, event, after, effects)
    _check_quiesce(before, event, after, effects)
    _check_quit(before, event, after, effects)
    # AtMostOneJobRunning, AtMostOneEngine (also across a restart: none before the engine lock was waited out)
    assert len(starts) <= 1
    if starts:
        s = starts[0]
        assert not after.unavailable, "an engine started while the engine was unavailable"
        if not s.reuse:
            # S0058: every fresh engine only after its own wait for the engine lock (§5.1, §15)
            lock_free = before.engine_lock == "free" or (
                isinstance(event, EngineLockFree) and before.engine_lock == "waiting"
            )
            assert lock_free, "a fresh engine without a wait for the engine lock"
            assert after.engine_lock == "unchecked"
        slot = slot_at_dispatch(before, event)
        assert slot in ("none", "idle"), f"an engine started while the slot was {slot}"
        assert s.reuse == (slot == "idle")
        # §5.3: a reused engine keeps its number; a fresh one takes a number never used before
        if s.reuse:
            assert s.engine == before.engine
        else:
            assert s.engine == before.next_engine
            assert after.next_engine == before.next_engine + 1
        assert after.engine == s.engine
        assert after.slot == "busy"
        assert after.running is not None
        assert after.running.job.id == s.job.id
        mid_job = before.running is not None and before.running.job.id == s.job.id
        if not mid_job:
            # WaitedForFirst: the oldest eligible waited-for job, else the oldest eligible job
            assert before.running is None or (
                before.running.job.id in cancelled | dropped_ids or isinstance(event, (JobDone, EngineDied))
            )
            gone = cancelled | dropped_ids | {e.job_id for e in no_engine}
            pool = [j for j in _queue_seen(before, effects) if j.id not in gone and eligible(after, j)]
            fg = [j for j in pool if j.waited_for]
            assert s.job.id == (fg[0] if fg else pool[0]).id
    if after.running is None:
        assert after.slot != "busy"
    # `engine` names the engine in the slot, and only while there is one; numbers are never given twice
    assert (after.engine is None) == (after.slot == "none")
    assert after.engine is None or after.engine < after.next_engine
    if not starts:
        assert after.next_engine == before.next_engine
        assert after.engine in (before.engine, None)
    assert len(after.queued) <= policy.max_queued
    # NoOwnEndAfterCommitPoint: our Cancel never ends a writing job past its commit point
    if any(e == EndEngine("cancel") for e in effects):
        assert before.running is not None
        assert not before.running.past_commit
        # A Cancel ends only your own job (ADR-0068 D7): another job's Cancel never ends the running one
        if isinstance(event, Cancel):
            assert event.job_id == before.running.job.id, "a Cancel ended a job running ahead of it"
    if any(isinstance(e, Proceed) for e in effects):
        assert before.running is not None
        assert before.running.job.kind in WRITING
        assert not before.running.past_commit
        assert after.running is not None
        assert after.running.past_commit
    # §4: the waiting user's own Cancel, when the job ahead is not ended: `msg:cannot_stop_from_here` unless the job
    # ahead is a read, an open or a recover-all its own requester still waits for (theirs to cancel), or none runs
    if isinstance(event, Cancel) and Cancelled(event.job_id) not in effects:
        mine = [e for e in effects if isinstance(e, Cancelled) and e.job_id == event.job_id]
        r = before.running
        if mine and (r is None or Cancelled(r.job.id) not in effects):
            theirs = (
                r is not None
                and r.job.kind in (*READS, "open", "recover_all")
                and r.job.waited_for
                and r.job.requester_present
            )
            assert mine[0].cannot_stop_ahead == (r is not None and not theirs)
    # NoAdviceOnTimerForSlowWork
    if any(isinstance(e, ShowAdvice) for e in effects) or after.advice:
        assert after.slot == "ending" or after.engine_lock == "waiting"
    # S0058: a job ends without an engine only while the engine is unavailable (model `DispatchUnavail`, `SpawnStep`)
    # or when the wait for the engine lock failed; it was eligible, or the running job that asked for an engine
    for e in no_engine:
        if e.why == "unavailable":
            assert after.unavailable
        else:
            assert isinstance(event, EngineLockFailed)
            assert before.engine_lock == "waiting"
        r = before.running
        mine = r is not None and r.job.id == e.job_id
        assert mine or any(j.id == e.job_id and eligible(after, j) for j in _queue_seen(before, effects))
        if mine:
            assert r is not None
            assert r.wants_engine or event == EngineNeeded(r.job.id), "a running job ended that asked for no engine"
    if after.unavailable and after.running is None:
        assert not any(eligible(after, j) for j in after.queued), "an eligible job kept while nothing can start"
    # S0058 round 1: the engine is reset only on Try again while unavailable, once at a time
    if any(isinstance(e, ResetEngine) for e in effects):
        assert isinstance(event, TryAgain)
        assert before.unavailable
        assert not before.resetting
        assert after.resetting
    assert not after.resetting or after.unavailable
    # one wait for the engine lock at a time, asked for at boot or when a fresh engine is needed
    waits = [e for e in effects if isinstance(e, WaitEngineLock)]
    assert len(waits) <= 1
    if waits and not isinstance(event, Boot):
        assert before.engine_lock != "waiting"
        assert after.engine_lock == "waiting"
    # a waited-for job that leaves the queue without starting is answered (EveryWaitedForJobEnds, safety half)
    left = {j.id for j in before.queued} - {j.id for j in after.queued} - {s.job.id for s in starts}
    assert left <= cancelled | {e.job_id for e in no_engine} | dropped_ids


def droppable_queued(job: Job) -> bool:
    """§9.1 step 2, written from the spec: a queued job "that loses nothing": a preview, a rebuild, a BQL, a save
    nobody confirmed (a background save); never a confirmed save."""
    return job.kind in READS or (job.kind == "save" and not job.confirmed)


def droppable_running(r: Running) -> bool:
    """§9.1 step 2: a running read, or a background save before its commit point (one reading its outcome after a
    death may have written: §6.6)."""
    if r.job.kind in READS:
        return True
    return r.job.kind == "save" and not r.job.confirmed and not r.past_commit and not r.outcome_owed


def of_closing(job: Job, ws: str | None) -> bool:
    return ws is not None and job.owner != "switch" and job.workspace == ws


def _check_quiesce(before: QueueState, event: Event, after: QueueState, effects: Sequence[Effect]) -> None:
    """The quiesce's rules (§9.1 step 2-4; S0187) after every step: what may be dropped or ended, by whom, and that
    the closing workspace admits nothing."""
    dropped = [e.job_id for e in effects if isinstance(e, Dropped)]
    r = before.running
    ws = before.open_workspace
    queued = {j.id: j for j in before.queued}
    for jid in dropped:
        assert isinstance(event, WorkspaceClosing | WorkspaceClosed), f"{type(event).__name__} dropped a job"
        assert jid not in {j.id for j in after.queued}
        if r is not None and r.job.id == jid:
            assert of_closing(r.job, ws)
            assert droppable_running(r), "a running confirmed save or a save past its commit point was dropped"
        else:
            job = queued[jid]
            assert of_closing(job, ws)
            if isinstance(event, WorkspaceClosing):
                assert droppable_queued(job), "the quiesce dropped a queued confirmed save"
    if isinstance(event, WorkspaceClosing | WorkspaceClosed) and EndEngine("cancel") in effects:
        assert r is not None
        assert droppable_running(r)
        assert r.job.id in dropped
    if r is not None and r.job.kind == "save" and r.job.confirmed and not isinstance(event, Cancel):
        # a running confirmed save is ended by us only through its own Cancel before its commit point (§4)
        assert EndEngine("cancel") not in effects, f"{type(event).__name__} ended a running confirmed save"
        assert r.job.id not in dropped
    if isinstance(event, WorkspaceClosing) and ws is not None:
        assert after.closing
        assert not any(of_closing(j, ws) and droppable_queued(j) for j in after.queued)
        assert after.running is None or not (of_closing(after.running.job, ws) and droppable_running(after.running))
    if isinstance(event, WorkspaceClosed):
        assert not after.closing
        assert not any(of_closing(j, ws) for j in after.queued), "a job of the closed workspace left queued"
    if isinstance(event, Submit) and before.closing and not before.quitting:  # quitting refuses first (S0189)
        spec = event.spec
        if spec.owner != "switch" and spec.workspace is not None:
            assert list(effects[:1]) == [Refused("WORKSPACE_NOT_OPEN", switching=True)]
    if after.closing:
        assert after.open_workspace is not None, "closing with no open workspace"


def _check_quit(before: QueueState, event: Event, after: QueueState, effects: Sequence[Effect]) -> None:
    """The quit's rules (§9.3 steps 2-3, §4 "Quit anyway"; S0189) after every step, written from the spec: once
    quitting, always quitting, and nothing is admitted; only the quit and Quit anyway remove a job as the quit's; the
    quit removes only what loses nothing; Quit anyway removes everything and says "may have written" for every job
    that may have; only Quit anyway sends the reason `quit_anyway`."""
    assert after.quitting or not before.quitting, "the quit was undone"
    ended = [e for e in effects if isinstance(e, QuitEnded)]
    r = before.running
    queued = {j.id: j for j in before.queued}
    if ended:
        assert isinstance(event, QuitStarted | QuitAnyway), f"{type(event).__name__} ended a job as the quit's"
    offered = before.quitting and (before.running is not None or bool(before.queued))
    if isinstance(event, QuitAnyway) and not (offered and event.confirmed == quit_facts(before)):
        # round 1, RT-F1: never on a confirmation that was not offered or is no longer true
        assert not ended, "Quit anyway acted on a confirmation that is not true now"
        assert EndEngine("quit_anyway") not in effects, "Quit anyway cut on a confirmation that is not true now"
        assert after.quitting == before.quitting, "Quit anyway began the quit with no confirmation offered"
        return
    if EndEngine("quit_anyway") in effects:
        assert isinstance(event, QuitAnyway), f"{type(event).__name__} sent quit_anyway"
    if isinstance(event, Submit) and before.quitting:
        assert list(effects[:1]) == [Refused("ENGINE_UNAVAILABLE")]
        assert not any(isinstance(e, Queued) for e in effects)
    for e in ended:
        if r is not None and r.job.id == e.job_id:
            if isinstance(event, QuitStarted):
                assert not quit_keeps_running(r), "the quit ended a job that must finish"
            assert e.may_have_written == (isinstance(event, QuitAnyway) and may_have_written(r))
        else:
            assert e.job_id in queued
            assert not e.may_have_written, "a queued job never ran"
            if isinstance(event, QuitStarted):
                assert not quit_keeps(queued[e.job_id]), "the quit dropped a queued job that must finish"
    if isinstance(event, QuitStarted):
        assert after.quitting
        assert all(quit_keeps(j) for j in after.queued if j.id in queued)
        if r is not None and quit_keeps_running(r):
            assert after.running == r or not any(e.job_id == r.job.id for e in ended)
    if isinstance(event, QuitAnyway):
        assert after.quitting
        assert after.queued == ()
        assert after.running is None
        assert {e.job_id for e in ended} == set(queued) | ({r.job.id} if r is not None else set[int]())
        assert (EndEngine("quit_anyway") in effects) == (r is not None and before.slot == "busy")
    if after.quitting and quit_done(after):
        assert after.running is None
        assert after.queued == ()


def _check_recover_all(before: QueueState, event: Event, after: QueueState, effects: Sequence[Effect]) -> None:
    """§4's `recover_all` row and §8.1 (S0062), written from the spec: a running recover-all is never lost to its
    engine's death and never ended without an engine while it may still report (its journals must each end recovered
    or blocking: INV-32); after its listing its own Cancel ends only its engine; before it the Cancel ends the job."""
    r = before.running
    rec = r is not None and r.job.kind == "recover_all"
    for e in effects:
        if isinstance(e, EngineLost | NoEngine) and r is not None and e.job_id == r.job.id:
            assert not rec, f"a running recover-all ended by {type(e).__name__}"
        if isinstance(e, JournalCancelled):
            assert r is not None
            assert rec
            assert r.listed
            assert event == Cancel(r.job.id)
            assert before.slot == "busy"
            assert EndEngine("cancel") in effects
            assert after.running is not None
            assert after.running.job.id == r.job.id, "Cancel per journal ended the job"
        if isinstance(e, EngineLost | NoEngine) and r is not None and e.job_id == r.job.id:
            # §6.6, §8.2 (S0080, BL-0174): a writing job that may have written answers from disk, never the table
            assert not r.outcome_owed, f"a writing job whose engine died ended by {type(e).__name__}"
            assert not r.past_commit, f"a writing job past its commit point ended by {type(e).__name__}"
        if isinstance(e, EngineRefused):
            assert r is not None
            # only a job that answers itself: a recover-all (§8.1), a writing job whose engine died or that is past
            # its commit point (§6.6, §8.2; BL-0174: the oracle of S0062 knew only the recover-all)
            assert rec or r.outcome_owed or (r.job.kind in WRITING and r.past_commit)
            assert e.job_id == r.job.id
            assert after.running is not None
            assert after.running.job.id == r.job.id
            assert not after.running.wants_engine
            assert after.unavailable or isinstance(event, EngineLockFailed)
    if rec and isinstance(event, Cancel) and r is not None and event.job_id == r.job.id:
        own = r.job.waited_for and r.job.requester_present and before.slot == "busy"
        if own and r.listed:
            assert JournalCancelled(r.job.id) in effects
            assert Cancelled(r.job.id) not in effects
        elif own:
            assert Cancelled(r.job.id) in effects, "a recover-all before its listing not cancelled"
            assert after.running is None
    if (
        rec
        and isinstance(event, EngineDied)
        and r is not None
        and before.slot == "busy"
        and event.engine == before.engine
    ):
        assert after.running is not None
        assert after.running.job.id == r.job.id, "a recover-all lost to its engine's death"
        assert after.slot == "ending"
    if after.running is not None and after.running.listed:
        assert after.running.job.kind == "recover_all"


def _queue_seen(before: QueueState, effects: Sequence[Effect]) -> list[Job]:
    """The queue the dispatch picked from: the queue before the event plus a job the event queued."""
    jobs = list(before.queued)
    for e in effects:
        if isinstance(e, Queued):
            jobs.append(e.job)
    return jobs


def spec_of(kind: JobKind, ws: str, fg: bool, owner: Owner) -> JobSpec:
    """A plausible job: app-scoped kinds have no workspace; a save or a rebuild is background (the app's) or waited
    for; a save the user waits for is confirmed."""
    background = not fg and kind in ("save", "rebuild")
    return JobSpec(
        kind=kind,
        workspace=None if kind in ("create", "copy", "recover_all") else ws,
        waited_for=not background,
        confirmed=kind in WRITING and fg and owner == "user",
        owner="switch" if kind == "recover_all" else ("app" if background and kind == "rebuild" else owner),
    )


OWNERS: tuple[Owner, ...] = ("user", "app")
SPECS = st.builds(spec_of, st.sampled_from(KINDS), st.sampled_from([W1, W2]), st.booleans(), st.sampled_from(OWNERS))


def events_for(state: QueueState) -> st.SearchStrategy[Event]:
    ids = sorted({j.id for j in state.queued} | ({state.running.job.id} if state.running else set[int]()) | {999})
    jid = st.sampled_from(ids)
    return st.one_of(
        SPECS.map(Submit),
        jid.map(Cancel),
        jid.map(ClientGone),
        jid.map(Gate),
        st.builds(JobDone, jid, st.booleans()),
        st.builds(EngineDied, st.integers(min_value=0, max_value=state.next_engine)),
        jid.map(EngineNeeded),
        jid.map(RecoveryListed),
        jid.map(RetireEngine),
        st.just(EngineEnded()),
        st.just(EngineLockFree()),
        st.just(EngineLockFailed()),
        st.booleans().map(EngineAvailability),
        st.just(TryAgain()),
        st.sampled_from([state.epoch, state.epoch - 1]).map(AdviceTimer),
        st.sampled_from([W1, W2]).map(WorkspaceOpened),
        st.just(WorkspaceClosed()),
        st.just(WorkspaceClosing()),
        st.just(WorkspaceStayed()),
        st.just(ExclusiveBegan()),
        st.just(ExclusiveEnded()),
        st.just(QuitStarted()),
        st.sampled_from(confirmations(state)),
    )


@settings(max_examples=400, deadline=None)
@given(st.data())
def test_the_models_queue_properties_hold_after_every_step_of_a_walk(data: st.DataObject) -> None:
    state, _ = run(QueueState(open_workspace=W1), Boot())
    for _ in range(40):
        event = data.draw(events_for(state))
        step = transition(POLICY, state, event)
        check_step(POLICY, state, event, step)
        state = step.state


def job_variants(jid: int) -> Iterable[Job]:
    """Every kind as the user's job (confirmed when it writes), a background rebuild and save, the switch's own jobs;
    each with its requester present or gone."""
    for present in (True, False):
        for kind in KINDS:
            ws = None if kind in ("create", "copy", "recover_all") else W1
            owner = "switch" if kind == "recover_all" else "user"
            yield Job(jid, kind, ws, True, kind in WRITING, owner, present)
        yield Job(jid, "save", W1, False, False, "app", present)
        yield Job(jid, "rebuild", W1, False, False, "app", present)  # the background rebuild after a save (S0070)
        yield Job(jid, "rebuild", W1, False, True, "user", present)  # none is confirmed: a probe of who may end it (§4)
        yield Job(jid, "open", W2, True, False, "switch", present)


def abstract_states() -> Iterable[QueueState]:
    """A finite abstract state space: every slot, lock and exclusive value; no running job, or one of every variant,
    before or past its commit point, holding its engine or waiting for a new one; no queued job, or one."""
    runnings: list[Running | None] = [None]
    for job in job_variants(5):
        for past, wants, listed in itertools.product((False, True), (False, True), (False, True)):
            if past and job.kind not in WRITING:
                continue
            if listed and job.kind != "recover_all":
                continue
            runnings.append(Running(job, past_commit=past, wants_engine=wants, listed=listed))
        if job.kind in WRITING:  # a writing job whose engine died, reading its outcome from disk (§6.6; S0189)
            runnings.append(Running(job, wants_engine=True, outcome_owed=True))
    queues: list[tuple[Job, ...]] = [()]
    queues += [(Job(6, "preview", W1, True, False, "user", True),), (Job(6, "rebuild", W1, False, False, "app", True),)]
    queues += [(Job(6, "recover_all", None, True, False, "switch", True),)]
    queues += [(Job(6, "save", W1, True, True, "user", True),)]  # a queued confirmed save (S0187: never dropped)
    locks: tuple[EngineLock, ...] = ("unchecked", "waiting", "free")
    for running, slot, lock, excl, closing, queued, advice, unavail, resetting in itertools.product(
        runnings,
        ("none", "idle", "busy", "ending"),
        locks,
        (False, True),
        (False, True),
        queues,
        (False, True),
        (False, True),
        (False, True),
    ):
        if resetting and not unavail:
            continue
        if running is None and slot == "busy":
            continue
        if advice and not (slot == "ending" or lock == "waiting"):
            continue
        yield QueueState(
            queued=queued,
            running=running,
            slot=slot,
            engine_lock=lock,
            open_workspace=W1,
            exclusive=excl,
            closing=closing,
            advice=advice,
            unavailable=unavail,
            resetting=resetting,
            epoch=3,
            next_id=7,
            engine=None if slot == "none" else 4,
            next_engine=5,
        )


def abstract_events(state: QueueState) -> Iterable[Event]:
    ids = (5, 6, 999)
    for jid in ids:
        yield from (Cancel(jid), ClientGone(jid), Gate(jid), JobDone(jid, True), JobDone(jid, False))
        yield from (EngineNeeded(jid), RetireEngine(jid), RecoveryListed(jid))
    yield from (
        EngineDied(3),
        EngineDied(4),
        EngineEnded(),
        EngineLockFree(),
        EngineLockFailed(),
        EngineAvailability(available=True),
        EngineAvailability(available=False),
        TryAgain(),
        AdviceTimer(3),
        AdviceTimer(2),
        Boot(),
    )
    yield from (WorkspaceOpened(W2), WorkspaceClosed(), WorkspaceClosing(), WorkspaceStayed())
    yield from (ExclusiveBegan(), ExclusiveEnded())
    yield QuitStarted()
    yield from confirmations(state)
    yield from (Submit(user("preview")), Submit(background("rebuild")), Submit(user("create", None)))
    yield Submit(switch_job("recover_all"))


def test_every_event_is_defined_in_every_abstract_state_and_the_properties_hold() -> None:
    """§14 "the exhaustive (state x event) test of `queue.transition`": the table answers every event in every
    state of the finite abstract space (no exception), and the model's queue properties hold after it."""
    pairs = 0
    for state in abstract_states():
        for event in abstract_events(state):
            check_step(POLICY, state, event, transition(POLICY, state, event))
            pairs += 1
    assert pairs > 10_000


def test_every_event_is_defined_in_every_quitting_state_and_the_properties_hold() -> None:
    """The same sweep with the quit begun (S0189), over the states with no advice and no reset under way (the quit
    reads neither): every event, the quit's own included, in every such state."""
    pairs = 0
    for state in abstract_states():
        if state.advice or state.resetting:
            continue
        quit_state = dataclasses.replace(state, quitting=True)
        for event in abstract_events(quit_state):
            check_step(POLICY, quit_state, event, transition(POLICY, quit_state, event))
            pairs += 1
    assert pairs > 10_000


def test_every_declared_event_is_exercised_by_the_sweep() -> None:
    seen = {type(e) for e in abstract_events(QueueState())}
    assert seen == set(EVENTS)


def test_the_policy_refuses_a_queue_that_holds_nothing() -> None:
    with pytest.raises(ValueError, match="max_queued"):
        QueuePolicy(max_queued=0)


def test_states_and_effects_are_immutable_values() -> None:
    state = QueueState()
    with pytest.raises(dataclasses.FrozenInstanceError):
        state.slot = "busy"  # type: ignore[misc]


# -- recover-all per journal (S0062; §4's `recover_all` row, §8.1) ---------------------------------------------------


def listed_recover_all() -> tuple[QueueState, int]:
    state, jid = busy_with(switch_job("recover_all"), QueueState(engine_lock="free", exclusive=True))
    state, effects = run(state, RecoveryListed(jid))
    assert effects == []
    assert state.running is not None
    assert state.running.listed
    return state, jid


def test_a_cancel_after_the_listing_ends_only_the_engine_and_the_job_goes_on() -> None:
    state, jid = listed_recover_all()
    state, effects = run(state, Cancel(jid))
    assert EndEngine("cancel") in effects
    assert JournalCancelled(jid) in effects
    assert Cancelled(jid) not in effects
    assert state.running is not None
    assert state.running.job.id == jid
    assert state.slot == "ending"
    # the job asks for a fresh engine for its next journal and gets one once the old one has ended
    state, effects = run(state, EngineNeeded(jid))
    assert started(effects) == []
    state, effects = run(state, EngineEnded())
    assert started(effects) == [jid]
    assert state.running is not None
    assert state.running.listed, "the listing is not done again after a Cancel per journal"


def test_a_cancel_before_the_listing_ends_the_job() -> None:
    """Model I14: before its listing, nothing is in hand and nothing is marked; the boot or switch ends on its
    cancelled screen and Retry runs recover-all again."""
    state, jid = busy_with(switch_job("recover_all"), QueueState(engine_lock="free", exclusive=True))
    state, effects = run(state, Cancel(jid))
    assert Cancelled(jid) in effects
    assert state.running is None


def test_the_cancel_per_journal_is_offered_and_answered_as_cancelled() -> None:
    state, jid = listed_recover_all()
    assert cancel_offered(POLICY, state, jid)


@pytest.mark.parametrize("listed", [False, True])
def test_an_engine_death_during_recover_all_ends_only_its_engine(listed: bool) -> None:
    """§8.1: "An engine crash during a journal makes that journal blocking (reason `failed`) ... recovery goes on with
    the next journal after the backoff"; model `EngineCrash`'s `rc_spawn` (before the listing: it lists again)."""
    state, jid = busy_with(switch_job("recover_all"), QueueState(engine_lock="free", exclusive=True))
    if listed:
        state, _ = run(state, RecoveryListed(jid))
    assert state.engine is not None
    state, effects = run(state, EngineDied(state.engine))
    assert not any(isinstance(e, EngineLost) for e in effects)
    assert EndEngine("crashed") in effects
    assert state.running is not None
    assert state.running.job.id == jid
    assert state.running.listed == listed


@pytest.mark.parametrize("why", ["unavailable", "lock_failed"])
def test_no_engine_for_recover_all_lets_its_work_report(why: str) -> None:
    """§8.1 "When the engine cannot run ... every journal not yet tried counts as blocking (`not_tried`)": the job is
    told (`EngineRefused`), not ended, so its report of what it did and did not try still comes."""
    state, jid = listed_recover_all()
    assert state.engine is not None
    state, _ = run(state, EngineDied(state.engine))
    state, _ = run(state, EngineEnded())
    if why == "unavailable":
        state, _ = run(state, EngineAvailability(available=False))
        state, effects = run(state, EngineNeeded(jid))
    else:
        step = transition(POLICY, state, EngineNeeded(jid))
        assert WaitEngineLock() in step.effects
        step = transition(POLICY, step.state, EngineLockFailed())
        state, effects = step.state, list(step.effects)
    assert EngineRefused(jid, why) in effects  # type: ignore[arg-type]
    assert not any(isinstance(e, NoEngine) for e in effects)
    assert state.running is not None
    state, effects = run(state, JobDone(jid, ran_user_code=False))
    assert Finished(jid) in effects
    assert state.running is None


def test_a_queued_recover_all_with_no_engine_still_ends_without_one() -> None:
    """Before it starts it has listed nothing: it ends `ENGINE_UNAVAILABLE` as any job (the sidecar's report then says
    nothing was listed, which blocks every open: S0062, fail closed)."""
    state = QueueState(engine_lock="free", exclusive=True, unavailable=True)
    state, effects = run(state, Submit(switch_job("recover_all")))
    assert any(isinstance(e, NoEngine) for e in effects)


def test_the_listing_mark_is_only_for_the_running_recover_all() -> None:
    state, jid = busy_with(user("preview"), ready(W1))
    after, effects = run(state, RecoveryListed(jid))
    assert after == state
    assert effects == []


# -- a save whose engine died (S0063; §5.3 "a save's outcome is resolved from disk (§6.6)") ----------------------------


@pytest.mark.parametrize("kind", ["save", "create", "copy"])
@pytest.mark.parametrize("past_commit", [False, True])
def test_a_writing_job_whose_engine_died_is_kept_to_read_its_outcome(kind: JobKind, past_commit: bool) -> None:
    """The model ends the job at the crash and tells `DiskOutcome`; the code needs a fresh engine to read the disk,
    so the job is kept (`outcome_owed`), its engine ends as a stop, and it gets the next engine first. A `create` or
    `copy` too since S0080 (§1: "After the commit point the job finishes or is resolved from disk"; before it, the
    read gives §8.2's delete advice)."""
    state, jid = busy_with(user(kind, W1 if kind == "save" else None), ready(W1))
    if past_commit:
        state, effects = run(state, Gate(jid))
        assert Proceed(jid) in effects
    state, _ = run(state, Submit(user("preview")))
    assert state.engine is not None
    state, effects = run(state, EngineDied(state.engine))
    assert not any(isinstance(e, EngineLost) for e in effects)
    assert EndEngine("crashed") in effects
    assert state.running is not None
    assert state.running.job.id == jid
    assert state.running.outcome_owed
    assert state.running.past_commit == past_commit
    state, _ = run(state, EngineNeeded(jid))
    state, effects = run(state, EngineEnded())
    assert started(effects) == [jid], "the outcome is read before any queued job runs"
    state, effects = run(state, JobDone(jid, ran_user_code=False))
    assert Finished(jid) in effects


def test_a_background_rebuild_whose_engine_died_is_lost_like_a_read() -> None:
    """§5.3 (S0070): nothing is owed for a background rebuild that could not run, so the queue keeps none whose
    engine died (it owes no outcome read from disk)."""
    state, jid = busy_with(background("rebuild"), ready(W1))
    state, (waiting,) = submit(state, user("preview"))
    assert state.engine is not None
    state, effects = run(state, EngineDied(state.engine))
    assert EngineLost(jid) in effects
    assert EndEngine("crashed") in effects
    assert state.running is None
    state, effects = run(state, EngineEnded())
    assert started(effects) == [waiting]


def test_the_background_rebuild_is_not_ended_by_another_jobs_cancel() -> None:
    """ADR-0068 D7: the background rebuild after a save is nobody's to cancel; a waiting user's Cancel removes only
    their own request, and the rebuild goes on."""
    state, jid = busy_with(background("rebuild"), ready(W1))
    state, (waiting,) = submit(state, user("preview"))
    state, effects = run(state, Cancel(waiting))
    assert effects == [Cancelled(waiting, cannot_stop_ahead=True)]
    assert ends(effects) == []
    assert state.running is not None
    assert state.running.job.id == jid


@pytest.mark.parametrize(("past_commit", "cancelled"), [(False, True), (True, False)])
def test_a_cancel_after_the_death_ends_the_save_only_before_its_commit_point(
    past_commit: bool, cancelled: bool
) -> None:
    """Before the commit point nothing was written, so the user's Cancel ends the job; past it, "too late" (§4)."""
    state, jid = busy_with(user("save"), ready(W1))
    if past_commit:
        state, _ = run(state, Gate(jid))
    assert state.engine is not None
    state, _ = run(state, EngineDied(state.engine))
    state, effects = run(state, Cancel(jid))
    assert (Cancelled(jid) in effects) == cancelled
    assert (TooLate(jid) in effects) == (not cancelled)


@pytest.mark.parametrize("why", ["unavailable", "lock_failed"])
def test_no_engine_for_a_saves_outcome_lets_its_work_answer(why: str) -> None:
    state, jid = busy_with(user("save"), ready(W1))
    state, _ = run(state, Gate(jid))
    assert state.engine is not None
    state, _ = run(state, EngineDied(state.engine))
    state, _ = run(state, EngineEnded())
    if why == "unavailable":
        state, _ = run(state, EngineAvailability(available=False))
        state, effects = run(state, EngineNeeded(jid))
    else:
        step = transition(POLICY, state, EngineNeeded(jid))
        assert WaitEngineLock() in step.effects
        step = transition(POLICY, step.state, EngineLockFailed())
        state, effects = step.state, list(step.effects)
    assert EngineRefused(jid, why) in effects  # type: ignore[arg-type]
    assert not any(isinstance(e, NoEngine) for e in effects)
    assert state.running is not None


def test_a_save_that_did_not_die_still_ends_without_an_engine_when_none_can_be_had() -> None:
    """A save asking an engine mid-job (its outcome read from disk after a refusal past its gate) while none can be had:
    nothing written (`NoEngine`); only a save whose engine died reports itself."""
    state, jid = busy_with(user("save"), ready(W1))
    state, _ = run(state, RetireEngine(jid))
    state, _ = run(state, EngineNeeded(jid))
    state, _ = run(state, EngineAvailability(available=False))
    state, effects = run(state, EngineEnded())
    assert NoEngine(jid, "unavailable") in effects


def test_the_oracle_lets_a_save_whose_engine_died_be_refused_an_engine_bl0174() -> None:
    """@regression-guard (BL-0174: the queue held on the base; the oracle in this file was what changed). Its
    counterexample, replayed as the walk replays it: the save whose engine died answers itself when the lock wait
    fails (`EngineRefused`), which the properties now allow."""
    state, _ = run(QueueState(open_workspace=W1), Boot())
    walk: tuple[Event, ...] = (
        EngineLockFree(),
        ExclusiveEnded(),
        Submit(spec_of("save", W1, False, "user")),
        EngineDied(1),
        EngineEnded(),
        EngineNeeded(1),
        EngineLockFailed(),
    )
    effects: tuple[Effect, ...] = ()
    for event in walk:
        step = transition(POLICY, state, event)
        check_step(POLICY, state, event, step)
        state, effects = step.state, step.effects
    assert EngineRefused(1, "lock_failed") in effects


@pytest.mark.parametrize("kind", ["save", "create", "copy"])
def test_a_writing_job_refused_past_its_gate_then_left_without_an_engine_answers_itself(kind: JobKind) -> None:
    """S0080 verifier r1 V3: a writing job whose engine refused past its gate (alive, so `outcome_owed` stays False)
    retires it and asks for another to read its outcome; when the engine has become unavailable meanwhile, the job's
    own work answers (`EngineRefused`: `CHANGE_OUTCOME_UNKNOWN`), never the table's `NoEngine` (`ENGINE_UNAVAILABLE`,
    which would read as "nothing happened")."""
    state, jid = busy_with(user(kind, W1 if kind == "save" else None), ready(W1))
    state, effects = run(state, Gate(jid))
    assert Proceed(jid) in effects
    state, effects = run(
        state, RetireEngine(jid), EngineNeeded(jid), EngineAvailability(available=False), EngineEnded()
    )
    assert not any(isinstance(e, NoEngine) and e.job_id == jid for e in effects)
    assert EngineRefused(jid, "unavailable") in effects
    assert state.running is not None
    assert state.running.job.id == jid
