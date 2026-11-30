"""The switch's table (`app.workspaces.switch`; S0188).

Spec: ADR-0063 decision 1 steps 2-6 ("The target is assessed before anything closes ... its screen is shown with
**Stay**, and the current workspace stays open and untouched"; "until the current workspace has closed, **Stay**
cancels the switch"; "If it fails after the current one has closed ... **Back to <previous workspace>**") and its
amendments ("Back always recovers first", "Retry too"); engine-jobs §9.1 steps 1-6 ("After A has closed, the switch's
own queued job is the user's to cancel ... the switch ends on its cancelled screen with **Retry** and **Back**"; "A
closes when none of its jobs is queued or running"); BL-0154's obligation (S0187 verifier F1): "wait quiet, then close"
is one step per switch, so a quiet seen by an earlier switch closes nothing; INV-31, INV-32.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test  # pyright: ignore[reportUnknownVariableType]

from app.platform.engine_jobs.recovery_actions import Acted
from app.workspaces.access import WorkspaceKey
from app.workspaces.switch import (
    Assess,
    Assessing,
    BeginQuiesce,
    Broke,
    Broken,
    CancelJob,
    Cancelled,
    CancelPressed,
    CloseAndRecover,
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
    RefusalReason,
    Refused,
    Requested,
    Stayed,
    StayPressed,
    SwitchState,
    Target,
    TargetNeedsUser,
    TargetReady,
    TellStay,
    actions,
    initial,
    transition,
)

pytestmark = [pytest.mark.cap("CAP-WS-SWITCH"), pytest.mark.inv("INV-31")]

A = Target(WorkspaceKey("aaaaaaaaaaaaaaaa"), "/w/a", "a")
B = Target(WorkspaceKey("bbbbbbbbbbbbbbbb"), "/w/b", "b")


def run(state: SwitchState, *events: Event) -> tuple[SwitchState, list[object]]:
    effects: list[object] = []
    for e in events:
        step = transition(state, e)
        state = step.state
        effects.extend(step.effects)
    return state, effects


def refused(state: SwitchState, event: Event) -> RefusalReason | None:
    step = transition(state, event)
    reasons: list[RefusalReason] = [e.reason for e in step.effects if isinstance(e, Refused)]
    if reasons:
        assert step.state == state, "a refused event changes nothing"
        assert list(step.effects) == [Refused(reasons[0])]
        return reasons[0]
    return None


def assessing(previous: Target | None = A, target: Target = B) -> SwitchState:
    return run(initial(), Requested(target, previous, retry=False))[0]


def quiescing() -> SwitchState:
    return run(assessing(), TargetReady(1))[0]


def recovering(job: int | None = 7) -> SwitchState:
    state, _ = run(quiescing(), Quiet(1))
    return run(state, JobQueued(1, job))[0] if job is not None else state


def opening(job: int | None = 8) -> SwitchState:
    state, _ = run(recovering(), RecoveredReady(1, ("undid",)))
    return run(state, JobQueued(1, job))[0] if job is not None else state


def last(state: SwitchState) -> Ending:
    assert isinstance(state.phase, Idle)
    assert state.phase.last is not None
    return state.phase.last


# -- the order --------------------------------------------------------------------------------------------------------


def test_a_request_assesses_the_target_first_and_nothing_else() -> None:
    state, effects = run(initial(), Requested(B, A, retry=False))
    assert state.phase == Assessing(1, B, A, retry=False)
    assert effects == [Assess(1)]


def test_a_ready_target_quiesces_the_open_workspace_and_nothing_closes_yet() -> None:
    state, effects = run(assessing(), TargetReady(1))
    assert state.phase == Quiescing(1, B, A)
    assert effects == [BeginQuiesce()]


def test_with_no_workspace_open_a_ready_target_goes_straight_to_recovery() -> None:
    state, effects = run(assessing(previous=None), TargetReady(1))
    assert state.phase == Recovering(1, B, None, None)
    assert effects == [BeginQuiesce(), CloseAndRecover(1, closes_current=False)]


def test_the_quiet_of_this_switch_closes_the_workspace_and_recovers() -> None:
    state, effects = run(quiescing(), Quiet(1))
    assert state.phase == Recovering(1, B, A, None)
    assert effects == [CloseAndRecover(1, closes_current=True)]


def test_the_open_follows_only_the_end_of_the_recovery_and_the_window_ends_with_the_switch() -> None:
    state, effects = run(opening(), OpenEnded(1, Opened(B.key, "READY", recorded=True)))
    assert effects == [Finish(opened=True)]
    assert last(state) == Ending(B, A, Opened(B.key, "READY", recorded=True), ("undid",))


@pytest.mark.inv("INV-32")
def test_no_open_before_the_recovery_has_ended() -> None:
    assert refused(recovering(), OpenEnded(1, Opened(B.key, "READY", recorded=True))) == "stale"
    assert refused(quiescing(), RecoveredReady(1, ())) == "stale"


def test_a_recovery_that_ends_the_switch_ends_its_window_and_stops_the_switch() -> None:
    state, effects = run(recovering(), RecoveredEnded(1, NotOpened("blocked"), ("undid",)))
    assert effects == [Finish(opened=False)]
    assert last(state).end == NotOpened("blocked")
    assert last(state).notices == ("undid",)


def test_a_failed_open_ends_the_window_and_stops_the_switch() -> None:
    _, effects = run(opening(), OpenEnded(1, NotOpened("failed")))
    assert effects == [Finish(opened=False)]


# -- must-not-pass ----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("make", [assessing, quiescing, recovering, opening])
def test_a_second_switch_while_one_runs_is_refused(make: Callable[[], SwitchState]) -> None:
    assert refused(make(), Requested(A, B, retry=False)) == "switching"


def test_a_quiet_seen_by_an_earlier_switch_closes_nothing() -> None:
    """S0187 verifier F1: switch 1 saw quiet, then Stay, then switch 2 began; switch 1's quiet arrives late."""
    state, _ = run(quiescing(), StayPressed(), Requested(B, A, retry=False), TargetReady(2))
    assert isinstance(state.phase, Quiescing)
    assert refused(state, Quiet(1)) == "stale"


def test_a_quiet_outside_the_quiesce_closes_nothing() -> None:
    for state in (initial(), assessing(), recovering(), opening()):
        assert refused(state, Quiet(1)) == "stale"


@pytest.mark.parametrize("make", [recovering, opening])
def test_stay_after_the_close_is_refused(make: Callable[[], SwitchState]) -> None:
    assert refused(make(), StayPressed()) == "closed"


def test_stay_while_assessing_ends_the_switch_with_nothing_changed() -> None:
    state, effects = run(assessing(), StayPressed())
    assert effects == []
    assert last(state).end == Stayed()


def test_stay_while_quiescing_tells_the_record_and_ends_the_switch() -> None:
    state, effects = run(quiescing(), StayPressed())
    assert effects == [TellStay()]
    assert last(state).end == Stayed()


def test_stay_with_no_switch_is_refused() -> None:
    assert refused(initial(), StayPressed()) == "not_switching"


def test_the_late_answer_of_an_assessment_after_stay_changes_nothing() -> None:
    state, _ = run(assessing(), StayPressed())
    assert refused(state, TargetReady(1)) == "stale"
    assert refused(state, TargetNeedsUser(1, "x")) == "stale"


def test_a_target_that_needs_the_user_ends_the_switch_before_anything_changes() -> None:
    state, effects = run(assessing(), TargetNeedsUser(1, "missing"))
    assert effects == []
    assert last(state) == Ending(B, A, NeedsUser("missing"), ())


NEVER_RAN = Acted("delete_kept", "not_done", None, "/w/b/a.bean.kept-s1")
"""What a press's action is told when its switch ends before the close (S0191 round 1 V2, RT-F2): it never ran."""


def _pressed() -> SwitchState:
    return run(initial(), Requested(B, A, retry=True, offered=NEVER_RAN))[0]


@pytest.mark.parametrize(
    "ending",
    [
        lambda: run(_pressed(), TargetNeedsUser(1, "missing"))[0],
        lambda: run(_pressed(), StayPressed())[0],
        lambda: run(_pressed(), TargetReady(1), StayPressed())[0],
    ],
    ids=["needs_user", "stay_assessing", "stay_quiescing"],
)
def test_S0191_a_press_whose_switch_ends_before_the_close_says_its_action_was_not_done(
    ending: Callable[[], SwitchState],
) -> None:
    """The action runs only in the switch's recover-all, after the close: an end before it is `NOT_DONE`, never no
    outcome at all (the user pressed and must be told)."""
    assert last(ending()).acted == NEVER_RAN


def test_S0191_a_press_whose_recovery_ran_carries_the_runs_outcome_not_the_never_ran_one() -> None:
    told = Acted("delete_kept", "done", None, "/w/b/a.bean.kept-s1")
    state, _ = run(_pressed(), TargetReady(1), Quiet(1), RecoveredEnded(1, Cancelled(), (), told))
    assert last(state).acted == told


def test_S0191_a_switch_without_a_press_tells_no_action() -> None:
    state, _ = run(assessing(), StayPressed())
    assert last(state).acted is None


def test_cancel_cancels_the_switchs_own_job_only() -> None:
    assert run(recovering(7), CancelPressed())[1] == [CancelJob(7)]
    assert run(opening(8), CancelPressed())[1] == [CancelJob(8)]
    for state in (initial(), assessing(), quiescing(), recovering(None), opening(None)):
        assert refused(state, CancelPressed()) == "nothing_to_cancel"


@pytest.mark.parametrize("make", [assessing, quiescing, recovering, opening])
def test_a_raise_marks_the_switch_broken_from_any_phase_with_no_end_and_no_effect(
    make: Callable[[], SwitchState],
) -> None:
    """Round 2, fail-stop (owner, 2026-11-30): the shell met an unexpected exception; the table ends the switch
    `Broken` with the notices the shell gives, claims no end (no `Idle(last)`), and asks for no effect (no `Finish`, no
    `TellStay`: nothing is repaired)."""
    state, effects = run(make(), Broke(1, ("undid",)))
    assert effects == []
    assert state.phase == Broken(B, A, ("undid",))


def test_a_raise_of_an_ended_or_earlier_switch_changes_nothing() -> None:
    """Round 3 V3 (owner, 2026-11-30: "Mark only the live switch (Recommended)"): only the switch still under way whose
    step raised is marked. A raise after its end (a Stay ended it first), or on the thread of an earlier switch while a
    later one runs or has ended, is refused `stale`: the shell only logs it, and "stayed" or "opened" stays true."""
    stayed, _ = run(assessing(), StayPressed())
    assert refused(stayed, Broke(1, ())) == "stale"
    assert refused(initial(), Broke(0, ())) == "stale"
    second = run(stayed, Requested(B, A, retry=False))[0]
    assert refused(second, Broke(1, ("undid",))) == "stale"  # the first switch's leftover thread
    opened, _ = run(
        second, TargetReady(2), Quiet(2), RecoveredReady(2, ()), OpenEnded(2, Opened(B.key, "READY", recorded=True))
    )
    assert isinstance(last(opened).end, Opened)
    for serial in (1, 2):
        assert refused(opened, Broke(serial, ())) == "stale"
    assert run(second, Broke(2, ()))[0].phase == Broken(B, A, ())  # the live switch is marked


@pytest.mark.parametrize(
    "event",
    [
        StayPressed(),
        CancelPressed(),
        Requested(A, B, retry=False),
        TargetReady(1),
        Quiet(1),
        JobQueued(1, 9),
        RecoveredReady(1, ()),
        OpenEnded(1, Opened(B.key, "READY", recorded=True)),
        Broke(1, ("other",)),
    ],
)
def test_a_broken_switch_refuses_every_event_until_the_app_restarts(event: Event) -> None:
    """Rule 6: Stay, Cancel, a new switch and every late observation are refused `broken`; nothing changes."""
    for make in (assessing, quiescing, recovering, opening):
        broken = run(make(), Broke(1, ()))[0]
        assert refused(broken, event) == "broken"


def test_a_job_of_another_switch_is_stale() -> None:
    assert refused(recovering(), JobQueued(2, 9)) == "stale"
    assert refused(recovering(), RecoveredReady(2, ())) == "stale"
    assert refused(opening(), OpenEnded(2, Cancelled())) == "stale"


# -- the screens' actions ---------------------------------------------------------------------------------------------


def test_before_the_close_the_screen_offers_stay_and_retry() -> None:
    assert actions(Ending(B, A, NeedsUser("x"), ())) == {"stay", "retry"}


def test_V2_with_nothing_open_a_target_that_needs_the_user_offers_no_stay() -> None:
    """Round 1 V2: Stay keeps the open workspace; with none open there is nothing to stay in. Back is not offered
    before the close either: the workspace it would go back to is the open one, which Stay keeps."""
    assert actions(Ending(B, None, NeedsUser("x"), ())) == {"retry"}


@pytest.mark.parametrize("end", [Cancelled(), NotOpened("x")])
def test_after_the_close_the_screen_offers_retry_and_back(end: Cancelled | NotOpened) -> None:
    assert actions(Ending(B, A, end, ())) == {"retry", "back"}


@pytest.mark.parametrize("end", [Cancelled(), NotOpened("x")])
def test_no_back_without_another_previous_workspace(end: Cancelled | NotOpened) -> None:
    assert actions(Ending(B, None, end, ())) == {"retry"}
    assert actions(Ending(A, A, end, ())) == {"retry"}  # a Reopen's Back is its Retry


def test_an_open_or_a_stay_offers_nothing() -> None:
    assert actions(Ending(B, A, Opened(B.key, "WARMING", recorded=True), ())) == frozenset()
    assert actions(Ending(B, A, Stayed(), ())) == frozenset()


# -- the exhaustive (phase x event) table -----------------------------------------------------------------------------

PHASES: dict[str, SwitchState] = {
    "idle": initial(),
    "assessing": assessing(),
    "assessing_alone": assessing(previous=None),
    "quiescing": quiescing(),
    "recovering": recovering(None),
    "recovering_job": recovering(7),
    "opening": opening(None),
    "opening_job": opening(8),
    "broken": run(opening(8), Broke(1, ()))[0],
}
EVENTS: dict[str, Event] = {
    "requested": Requested(A, B, retry=True),
    "ready": TargetReady(1),
    "needs_user": TargetNeedsUser(1, "x"),
    "stay": StayPressed(),
    "quiet": Quiet(1),
    "queued": JobQueued(1, 9),
    "recovered_ready": RecoveredReady(1, ()),
    "recovered_ended": RecoveredEnded(1, Cancelled(), ()),
    "open_ended": OpenEnded(1, Cancelled()),
    "cancel": CancelPressed(),
    "broke": Broke(1, ()),
}
ACCEPTED: dict[tuple[str, str], str] = {
    ("idle", "requested"): "Assessing",
    ("assessing", "ready"): "Quiescing",
    ("assessing_alone", "ready"): "Recovering",
    ("assessing", "needs_user"): "Idle",
    ("assessing_alone", "needs_user"): "Idle",
    ("assessing", "stay"): "Idle",
    ("assessing_alone", "stay"): "Idle",
    ("quiescing", "stay"): "Idle",
    ("quiescing", "quiet"): "Recovering",
    ("recovering", "queued"): "Recovering",
    ("recovering_job", "queued"): "Recovering",
    ("recovering", "recovered_ready"): "Opening",
    ("recovering_job", "recovered_ready"): "Opening",
    ("recovering", "recovered_ended"): "Idle",
    ("recovering_job", "recovered_ended"): "Idle",
    ("opening", "queued"): "Opening",
    ("opening_job", "queued"): "Opening",
    ("opening", "open_ended"): "Idle",
    ("opening_job", "open_ended"): "Idle",
    ("recovering_job", "cancel"): "Recovering",
    ("opening_job", "cancel"): "Opening",
    ("assessing", "broke"): "Broken",
    ("assessing_alone", "broke"): "Broken",
    ("quiescing", "broke"): "Broken",
    ("recovering", "broke"): "Broken",
    ("recovering_job", "broke"): "Broken",
    ("opening", "broke"): "Broken",
    ("opening_job", "broke"): "Broken",
}


@pytest.mark.parametrize("phase", list(PHASES))
@pytest.mark.parametrize("event", list(EVENTS))
def test_every_event_is_defined_in_every_phase(phase: str, event: str) -> None:
    state, e = PHASES[phase], EVENTS[event]
    reason = refused(state, e)
    want = ACCEPTED.get((phase, event))
    if want is None:
        assert reason is not None, f"{event} accepted in {phase}"
    else:
        assert reason is None, f"{event} refused in {phase}: {reason}"
        assert type(transition(state, e).state.phase).__name__ == want


def test_the_table_covers_every_event() -> None:
    from app.workspaces.switch import HANDLERS

    assert {type(e) for e in EVENTS.values()} == {kind for kind, _ in HANDLERS}


# -- a random walk ----------------------------------------------------------------------------------------------------


class SwitchWalk(RuleBasedStateMachine):
    """Properties after every step: a close only on its own switch's quiet (or with nothing open); an open only after
    its recovery; the window ends only after a close; Stay told to the record only from the quiesce; only the live
    switch whose step raised is marked broken; serials grow."""

    def __init__(self) -> None:
        super().__init__()
        self.state = initial()
        self.closed: set[int] = set()  # switches whose close has happened
        self.recovered: set[int] = set()

    def feed(self, event: Event) -> None:
        before = self.state
        step = transition(before, event)
        if isinstance(before.phase, Broken):  # rule 6: broken until the app restarts
            assert step.state == before
            assert list(step.effects) == [Refused("broken")]
        elif isinstance(step.state.phase, Broken):  # V3: only the live switch whose step raised is marked
            assert isinstance(event, Broke)
            assert not isinstance(before.phase, Idle)
            assert before.phase.serial == event.serial
        for effect in step.effects:
            match effect:
                case CloseAndRecover(serial=serial, closes_current=closes):
                    if closes:
                        assert isinstance(event, Quiet)
                        assert isinstance(before.phase, Quiescing)
                        assert before.phase.serial == event.serial == serial
                    else:
                        assert isinstance(before.phase, Assessing)
                        assert before.phase.previous is None
                    self.closed.add(serial)
                case Finish():
                    assert isinstance(before.phase, Recovering | Opening)
                    assert before.phase.serial in self.closed
                case TellStay():
                    assert isinstance(before.phase, Quiescing)
                case _:
                    pass
        if isinstance(step.state.phase, Opening):
            serial = step.state.phase.serial
            if not isinstance(before.phase, Opening):
                assert isinstance(event, RecoveredReady)
                self.recovered.add(serial)
            assert serial in self.recovered
        assert step.state.serials >= before.serials
        self.state = step.state

    @rule(to=st.sampled_from([A, B]), previous=st.sampled_from([A, B, None]), retry=st.booleans())
    def request(self, to: Target, previous: Target | None, retry: bool) -> None:
        self.feed(Requested(to, previous, retry))

    @rule(back=st.integers(0, 1))
    def ready(self, back: int) -> None:
        self.feed(TargetReady(self.state.serials - back))

    @rule(back=st.integers(0, 1))
    def needs_user(self, back: int) -> None:
        self.feed(TargetNeedsUser(self.state.serials - back, "x"))

    @rule()
    def stay(self) -> None:
        self.feed(StayPressed())

    @rule(back=st.integers(0, 1))
    def quiet(self, back: int) -> None:
        self.feed(Quiet(self.state.serials - back))

    @rule(back=st.integers(0, 1), job=st.integers(1, 3))
    def queued(self, back: int, job: int) -> None:
        self.feed(JobQueued(self.state.serials - back, job))

    @rule(back=st.integers(0, 1), go=st.booleans())
    def recovered_(self, back: int, go: bool) -> None:
        serial = self.state.serials - back
        self.feed(RecoveredReady(serial, ()) if go else RecoveredEnded(serial, NotOpened("x"), ()))

    @rule(back=st.integers(0, 1), ok=st.booleans())
    def open_ended(self, back: int, ok: bool) -> None:
        end = Opened(B.key, "READY", recorded=True) if ok else Cancelled()
        self.feed(OpenEnded(self.state.serials - back, end))

    @rule()
    def cancel(self) -> None:
        self.feed(CancelPressed())

    @rule(back=st.integers(0, 1))
    def broke(self, back: int) -> None:
        self.feed(Broke(self.state.serials - back, ()))

    @invariant()
    def one_switch_at_a_time(self) -> None:
        phase = self.state.phase
        if not isinstance(phase, Idle | Broken):
            assert phase.serial == self.state.serials


def test_a_random_walk_of_the_switch_keeps_its_order() -> None:
    run_state_machine_as_test(SwitchWalk, settings=settings(max_examples=300, stateful_step_count=40, deadline=None))
