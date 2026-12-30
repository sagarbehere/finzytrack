"""Helpers other test modules use, moved out of `tests.platform.test_engine_queue` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import dataclasses

from hypothesis import strategies as st

from app.platform.engine_jobs.queue import (
    WRITING,
    AdviceTimer,
    ArmAdviceTimer,
    Boot,
    Cancel,
    ClientGone,
    Effect,
    EngineAvailability,
    EngineDied,
    EngineEnded,
    EngineLockFailed,
    EngineLockFree,
    EngineNeeded,
    Event,
    ExclusiveBegan,
    ExclusiveEnded,
    Gate,
    JobDone,
    JobKind,
    JobSpec,
    Owner,
    Queued,
    QueuePolicy,
    QueueState,
    QuitAnyway,
    QuitStarted,
    RecoveryListed,
    RetireEngine,
    Submit,
    TryAgain,
    WaitEngineLock,
    WorkspaceClosed,
    WorkspaceClosing,
    WorkspaceOpened,
    WorkspaceStayed,
    quit_facts,
    transition,
)

POLICY = QueuePolicy(max_queued=4)


W1 = "ws-1"


W2 = "ws-2"


def user(kind: JobKind, ws: str | None = W1) -> JobSpec:
    """A job the user waits for; a save, create or copy the user confirmed."""
    return JobSpec(kind=kind, workspace=ws, waited_for=True, confirmed=kind in WRITING, owner="user")


def background(kind: JobKind, ws: str | None = W1) -> JobSpec:
    """Work nobody waits for: the rebuild after a save, and a save the app started itself (prices)."""
    return JobSpec(kind=kind, workspace=ws, waited_for=False, confirmed=False, owner="app")


def switch_job(kind: JobKind, ws: str | None = None) -> JobSpec:
    """A switch's or the boot's own job: its `recover_all`, then the target's `open`."""
    return JobSpec(kind=kind, workspace=ws, waited_for=True, confirmed=False, owner="switch")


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


def confirmations(state: QueueState) -> list[QuitAnyway]:
    """Quit anyway on the facts of `state` and on two confirmations that are no longer true (round 1, RT-F1)."""
    facts = quit_facts(state)
    stale = (dataclasses.replace(facts, waiting=facts.waiting + 1), dataclasses.replace(facts, saving=not facts.saving))
    return [QuitAnyway(facts), *(QuitAnyway(f) for f in stale)]


KINDS: tuple[JobKind, ...] = ("open", "rebuild", "preview", "save", "bql", "recover_all", "create", "copy")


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
