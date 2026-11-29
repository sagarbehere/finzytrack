"""The open-workspace record: one open workspace, and no open without a recover-all since the last close (S0179).

Spec: INV-31 ("an instance has at most one open workspace; only the open workspace accepts requests or runs jobs");
ADR-0063 decision 2 ("recovery runs only while no workspace is open (at start before the first open, and at a switch
after the current workspace has closed and before the target opens)"); INV-32 ("before any workspace opens (at
start, and at each switch after the current workspace has closed), every write journal of the instance is
recovered … a journal that cannot be recovered blocks the open of its own workspace, also when its folder is moved
or copied"); engine-jobs §8.1 ("The open of the target starts only after every journal has been recovered or marked
blocking"; "a run that never listed blocks every open"), §9.1 steps 2-6, §9.2; INV-28 and ADR-0063 decision 1 ("Every
`/api/w/{ws}/…` request whose `{ws}` is registered but not open, also while a switch is closing it, gets `409
WORKSPACE_NOT_OPEN {open_workspace, switching}` … never redirected"; unknown -> `WORKSPACE_UNKNOWN`; warming ->
`WORKSPACE_NOT_READY {phase}`); ARCHITECTURE §2.5 ("Open workspace (its registry key and a `switching` flag with the
target) | UserContainer | one").
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule, run_state_machine_as_test  # pyright: ignore[reportUnknownVariableType]

from app.platform.engine import JournalFile, UnlistedFolder
from app.platform.engine_jobs.recovery import Blocking, Journal, Report
from app.platform.engine_jobs.scheduler import Done, Failed, Outcome
from app.platform.errors import EngineUnavailableDetails, ErrorCode, JobCancelledDetails, error
from app.workspaces.access import NotOpen, NotReady, Open, Unknown, WorkspaceKey
from app.workspaces.open_record import (
    Closing,
    CurrentClosed,
    Event,
    MirrorPublished,
    NotRun,
    OpenRecord,
    RecoveryFinished,
    RecoveryRan,
    RecoveryRunning,
    RecoveryStarted,
    RefusalReason,
    Refused,
    Serving,
    Shut,
    Stay,
    SwitchStarted,
    SwitchStopped,
    ToldClosed,
    ToldClosing,
    ToldOpened,
    ToldStayed,
    WorkspaceLoaded,
    access,
    initial,
    transition,
)
from app.workspaces.open_workspace import NoRegistry, OpenWorkspace

pytestmark = pytest.mark.cap("CAP-WS-RECOVER-FIRST")

A = WorkspaceKey("personal")
B = WorkspaceKey("business")
LINEAGE_A = "0192f3a4-5b6c-7d8e-9f00-a1b2c3d4e5f6"
LINEAGE_B = "0192f3a4-5b6c-7d8e-9f00-000000000000"
CLEAN: Outcome = Done(Report(listed=True))


def loaded(key: str = A, *, lineage: str | None = LINEAGE_A, ready: bool = True) -> WorkspaceLoaded:
    return WorkspaceLoaded(WorkspaceKey(key), lineage, mirror_ready=ready)


def journal(*, key: str | None = "other", lineage: str | None = LINEAGE_B, readable: bool = True) -> Journal:
    files = (JournalFile("/elsewhere/main.beancount", "k1", created=False),)
    return Journal("/app/local/k/journal", "j1.open", readable, key, lineage, files)


def blocked_by(j: Journal) -> Outcome:
    return Done(Report(listed=True, blocking=(Blocking(j, "stopped"),)))


def run(record: OpenRecord, *events: Event) -> tuple[OpenRecord, list[object]]:
    effects: list[object] = []
    for e in events:
        step = transition(record, e)
        record = step.record
        effects.extend(step.effects)
    return record, effects


def recovered(outcome: Outcome = CLEAN, record: OpenRecord | None = None) -> OpenRecord:
    """The record after a recover-all that began now and ended with `outcome`."""
    record = record if record is not None else initial()
    record, effects = run(record, RecoveryStarted())
    started = [e for e in effects if not isinstance(e, Refused)]
    assert len(started) == 1
    record, _ = run(record, RecoveryFinished(record.runs, outcome))
    return record


def serving(key: str = A, *, ready: bool = True) -> OpenRecord:
    record, effects = run(recovered(), loaded(key, ready=ready))
    assert ToldOpened(WorkspaceKey(key)) in effects
    return record


def refused(record: OpenRecord, event: Event) -> RefusalReason | None:
    step = transition(record, event)
    reasons: list[RefusalReason] = [e.reason for e in step.effects if isinstance(e, Refused)]
    if reasons:
        assert step.record == record, "a refused event changes nothing"
        assert list(step.effects) == [Refused(reasons[0])], "a refused event announces nothing"
        return reasons[0]
    return None


# -- INV-32: no open without a recover-all since the last close -------------------------------------------------------


@pytest.mark.inv("INV-32")
def test_an_open_before_any_recover_all_is_refused() -> None:
    assert refused(initial(), loaded()) == "not_recovered"


@pytest.mark.inv("INV-32")
def test_an_open_while_the_recover_all_still_runs_is_refused() -> None:
    record, _ = run(initial(), RecoveryStarted())
    assert isinstance(record.phase, Shut)
    assert isinstance(record.phase.recovery, RecoveryRunning)
    assert refused(record, loaded()) == "recovery_running"


@pytest.mark.inv("INV-32")
def test_an_open_after_a_recover_all_that_ended_is_accepted_and_announced_once() -> None:
    record, effects = run(recovered(), loaded())
    assert record.phase == Serving(A, "READY")
    assert effects == [ToldOpened(A)]


@pytest.mark.inv("INV-32")
def test_after_a_close_the_recover_all_of_before_the_close_does_not_count() -> None:
    record, effects = run(serving(), SwitchStarted(), CurrentClosed())
    assert effects == [ToldClosing(A), ToldClosed()]
    assert record.phase == Shut(NotRun(), switching=True)
    assert refused(record, loaded(B, lineage=LINEAGE_B)) == "not_recovered"
    assert refused(record, loaded(A)) == "not_recovered"  # Reopen and Back recover first too (§9.1 step 6)


@pytest.mark.inv("INV-32")
def test_the_end_of_a_recover_all_begun_before_the_close_is_stale_and_opens_nothing() -> None:
    record, _ = run(initial(), RecoveryStarted())
    old_run = record.runs
    record, _ = run(record, RecoveryFinished(old_run, CLEAN), loaded(), SwitchStarted(), CurrentClosed())
    assert refused(record, RecoveryFinished(old_run, CLEAN)) == "stale_run"
    record, _ = run(record, RecoveryStarted())
    assert refused(record, RecoveryFinished(old_run, CLEAN)) == "stale_run"
    assert refused(record, loaded(B)) == "recovery_running"


@pytest.mark.inv("INV-32")
def test_a_recover_all_after_the_close_lets_the_target_open() -> None:
    record, _ = run(serving(), SwitchStarted(), CurrentClosed())
    record = recovered(CLEAN, record)
    record, effects = run(record, loaded(B, lineage=LINEAGE_B, ready=False))
    assert record.phase == Serving(B, "WARMING")
    assert effects == [ToldOpened(B)]


@pytest.mark.inv("INV-32")
@pytest.mark.parametrize(
    ("outcome", "why"),
    [
        (blocked_by(journal(key=A, lineage=None)), "its own registry key"),
        (blocked_by(journal(key="old-key", lineage=LINEAGE_A)), "its lineage (a moved or re-registered folder)"),
        (blocked_by(journal(key=None, lineage=None, readable=False)), "an unreadable record blocks every open"),
        (Done(Report(listed=False, why_not_listed="unavailable")), "a run that never listed"),
        (Done(Report(listed=True, unlisted=(UnlistedFolder("/app/local/k/journal", 13),))), "an unlisted folder"),
        (
            Failed(error(ErrorCode.JOB_CANCELLED, JobCancelledDetails(cannot_stop_ahead=False))),
            "a recover-all that ended with no report",
        ),
        (Failed(error(ErrorCode.ENGINE_UNAVAILABLE, EngineUnavailableDetails("cannot_start"))), "no engine"),
        (Done("not a report"), "a value that is not a report"),
    ],
)
def test_an_open_that_the_recover_all_blocks_is_refused(outcome: Outcome, why: str) -> None:
    assert refused(recovered(outcome), loaded()) == "blocked", why


@pytest.mark.inv("INV-32")
def test_a_journal_of_another_workspace_does_not_block_this_one() -> None:
    record, effects = run(recovered(blocked_by(journal())), loaded())
    assert record.phase == Serving(A, "READY")
    assert effects == [ToldOpened(A)]


# -- INV-31: one open workspace; recovery only while none is open ------------------------------------------------------


@pytest.mark.inv("INV-31")
def test_a_second_open_while_one_is_open_is_refused() -> None:
    assert refused(serving(A), loaded(B, lineage=LINEAGE_B)) == "workspace_open"
    assert refused(serving(A), loaded(A)) == "workspace_open"


@pytest.mark.inv("INV-31")
def test_an_open_while_the_current_one_is_closing_is_refused() -> None:
    record, _ = run(serving(A), SwitchStarted())
    assert refused(record, loaded(B, lineage=LINEAGE_B)) == "closing"


@pytest.mark.inv("INV-31")
def test_a_recover_all_while_a_workspace_is_open_or_closing_is_refused() -> None:
    assert refused(serving(), RecoveryStarted()) == "workspace_open"
    record, _ = run(serving(), SwitchStarted())
    assert refused(record, RecoveryStarted()) == "closing"


@pytest.mark.inv("INV-31")
def test_a_second_recover_all_while_one_runs_is_refused() -> None:
    record, _ = run(initial(), RecoveryStarted())
    assert refused(record, RecoveryStarted()) == "recovery_running"


def test_a_recover_all_after_one_ended_starts_a_new_run_which_the_open_then_needs() -> None:
    record = recovered(blocked_by(journal(key=A)))
    assert refused(record, loaded()) == "blocked"
    record = recovered(CLEAN, record)  # Retry: recover-all again, then the open (§9.2)
    assert isinstance(record.phase, Shut)
    assert isinstance(record.phase.recovery, RecoveryRan)
    record, effects = run(record, loaded())
    assert effects == [ToldOpened(A)]


# -- the switch's phases --------------------------------------------------------------------------------------------


def test_a_switch_from_an_open_workspace_announces_its_quiesce_and_stay_announces_its_end() -> None:
    """§9.1 steps 2-3 (S0187): the queue hears the quiesce (`ToldClosing`) and Stay (`ToldStayed`), each once; a switch
    with no workspace open announces nothing (nothing to quiesce)."""
    record, effects = run(serving(A, ready=False), SwitchStarted())
    assert effects == [ToldClosing(A)]
    record, effects = run(record, Stay())
    assert record.phase == Serving(A, "WARMING")
    assert effects == [ToldStayed(A)]
    _, effects = run(recovered(), SwitchStarted())
    assert effects == []


def test_a_publish_while_closing_is_kept_for_stay() -> None:
    record, _ = run(serving(A, ready=False), SwitchStarted(), MirrorPublished(A), Stay())
    assert record.phase == Serving(A, "READY")


def test_a_publish_of_the_open_warming_workspace_makes_it_ready_and_any_other_changes_nothing() -> None:
    record, _ = run(serving(A, ready=False), MirrorPublished(B))
    assert record.phase == Serving(A, "WARMING")
    record, effects = run(record, MirrorPublished(A))
    assert record.phase == Serving(A, "READY")
    assert effects == []
    shut, _ = run(serving(A), SwitchStarted(), CurrentClosed())
    assert run(shut, MirrorPublished(A))[0] == shut


def test_close_and_stay_are_refused_unless_closing() -> None:
    for record in (initial(), serving()):
        assert refused(record, CurrentClosed()) == "not_closing"
        assert refused(record, Stay()) == "not_closing"


def test_a_second_switch_while_closing_is_refused() -> None:
    record, _ = run(serving(), SwitchStarted())
    assert refused(record, SwitchStarted()) == "switching"
    assert refused(record, SwitchStopped()) == "closing"


def test_a_switch_that_ends_on_its_screen_clears_switching_and_keeps_the_recover_all() -> None:
    record, _ = run(serving(), SwitchStarted(), CurrentClosed())
    record = recovered(blocked_by(journal(key=B)), record)
    record, effects = run(record, SwitchStopped())
    assert isinstance(record.phase, Shut)
    assert record.phase.switching is False
    assert isinstance(record.phase.recovery, RecoveryRan)
    assert effects == []


def test_a_switch_with_no_open_workspace_sets_switching() -> None:
    record, _ = run(recovered(), SwitchStarted())
    assert isinstance(record.phase, Shut)
    assert record.phase.switching is True
    assert refused(record, SwitchStarted()) == "switching"


# -- the gate's answers (INV-28) --------------------------------------------------------------------------------------

REGISTERED = frozenset({A, B})


def ask(record: OpenRecord, key: str) -> object:
    return access(record.phase, key, registered=key in REGISTERED)


@pytest.mark.inv("INV-28")
def test_the_open_ready_workspace_is_served_and_only_it() -> None:
    record = serving(A)
    assert ask(record, A) == Open(A)
    assert ask(record, B) == NotOpen(A, switching=False)


@pytest.mark.inv("INV-28")
def test_the_open_warming_workspace_is_not_ready() -> None:
    assert ask(serving(A, ready=False), A) == NotReady("WARMING")


@pytest.mark.inv("INV-28")
def test_while_a_switch_closes_the_workspace_no_key_is_served() -> None:
    record, _ = run(serving(A), SwitchStarted())
    assert record.phase == Closing(A, "READY")
    assert ask(record, A) == NotOpen(None, switching=True)
    assert ask(record, B) == NotOpen(None, switching=True)


@pytest.mark.inv("INV-28")
def test_after_the_close_until_the_next_open_no_key_is_served() -> None:
    record, _ = run(serving(A), SwitchStarted(), CurrentClosed())
    assert ask(record, A) == NotOpen(None, switching=True)
    record = recovered(CLEAN, record)
    assert ask(record, B) == NotOpen(None, switching=True)
    record, _ = run(record, SwitchStopped())
    assert ask(record, A) == NotOpen(None, switching=False)


@pytest.mark.inv("INV-28")
def test_an_unregistered_key_is_unknown_even_the_open_one() -> None:
    record = serving(A)
    assert access(record.phase, A, registered=False) == Unknown()
    assert access(initial().phase, "nothing", registered=False) == Unknown()


# -- the exhaustive table ---------------------------------------------------------------------------------------------

PHASES: dict[str, OpenRecord] = {
    "shut, never recovered": initial(),
    "shut, recovering": run(initial(), RecoveryStarted())[0],
    "shut, recovered": recovered(),
    "serving": serving(),
    "closing": run(serving(), SwitchStarted())[0],
    "shut after a close": run(serving(), SwitchStarted(), CurrentClosed())[0],
}

EVENTS: dict[str, Event] = {
    "recovery started": RecoveryStarted(),
    "recovery finished (current run)": RecoveryFinished(-1, CLEAN),  # run filled in per phase below
    "loaded": loaded(),
    "published": MirrorPublished(A),
    "switch started": SwitchStarted(),
    "stay": Stay(),
    "closed": CurrentClosed(),
    "switch stopped": SwitchStopped(),
}

# (phase, event) -> the refusal, or None when accepted (or a no-op).
EXPECTED: dict[tuple[str, str], str | None] = {
    ("shut, never recovered", "recovery started"): None,
    ("shut, never recovered", "recovery finished (current run)"): "stale_run",
    ("shut, never recovered", "loaded"): "not_recovered",
    ("shut, never recovered", "published"): None,
    ("shut, never recovered", "switch started"): None,
    ("shut, never recovered", "stay"): "not_closing",
    ("shut, never recovered", "closed"): "not_closing",
    ("shut, never recovered", "switch stopped"): None,
    ("shut, recovering", "recovery started"): "recovery_running",
    ("shut, recovering", "recovery finished (current run)"): None,
    ("shut, recovering", "loaded"): "recovery_running",
    ("shut, recovering", "published"): None,
    ("shut, recovering", "switch started"): None,
    ("shut, recovering", "stay"): "not_closing",
    ("shut, recovering", "closed"): "not_closing",
    ("shut, recovering", "switch stopped"): None,
    ("shut, recovered", "recovery started"): None,
    ("shut, recovered", "recovery finished (current run)"): "stale_run",
    ("shut, recovered", "loaded"): None,
    ("shut, recovered", "published"): None,
    ("shut, recovered", "switch started"): None,
    ("shut, recovered", "stay"): "not_closing",
    ("shut, recovered", "closed"): "not_closing",
    ("shut, recovered", "switch stopped"): None,
    ("serving", "recovery started"): "workspace_open",
    ("serving", "recovery finished (current run)"): "stale_run",
    ("serving", "loaded"): "workspace_open",
    ("serving", "published"): None,
    ("serving", "switch started"): None,
    ("serving", "stay"): "not_closing",
    ("serving", "closed"): "not_closing",
    ("serving", "switch stopped"): "not_switching",
    ("closing", "recovery started"): "closing",
    ("closing", "recovery finished (current run)"): "stale_run",
    ("closing", "loaded"): "closing",
    ("closing", "published"): None,
    ("closing", "switch started"): "switching",
    ("closing", "stay"): None,
    ("closing", "closed"): None,
    ("closing", "switch stopped"): "closing",
    ("shut after a close", "recovery started"): None,
    ("shut after a close", "recovery finished (current run)"): "stale_run",
    ("shut after a close", "loaded"): "not_recovered",
    ("shut after a close", "published"): None,
    ("shut after a close", "switch started"): "switching",
    ("shut after a close", "stay"): "not_closing",
    ("shut after a close", "closed"): "not_closing",
    ("shut after a close", "switch stopped"): None,
}


SAME = "unchanged"
CLEAN_RAN = RecoveryRan(1, CLEAN)
# The phase each accepted pair leads to, by hand from the module's rules (SAME: the record is unchanged).
EXPECTED_PHASE: dict[tuple[str, str], object] = {
    ("shut, never recovered", "recovery started"): Shut(RecoveryRunning(1), switching=False),
    ("shut, never recovered", "published"): SAME,
    ("shut, never recovered", "switch started"): Shut(NotRun(), switching=True),
    ("shut, never recovered", "switch stopped"): SAME,
    ("shut, recovering", "recovery finished (current run)"): Shut(CLEAN_RAN, switching=False),
    ("shut, recovering", "published"): SAME,
    ("shut, recovering", "switch started"): Shut(RecoveryRunning(1), switching=True),
    ("shut, recovering", "switch stopped"): SAME,
    ("shut, recovered", "recovery started"): Shut(RecoveryRunning(2), switching=False),
    ("shut, recovered", "loaded"): Serving(A, "READY"),
    ("shut, recovered", "published"): SAME,
    ("shut, recovered", "switch started"): Shut(CLEAN_RAN, switching=True),
    ("shut, recovered", "switch stopped"): SAME,
    ("serving", "published"): SAME,
    ("serving", "switch started"): Closing(A, "READY"),
    ("closing", "published"): SAME,
    ("closing", "stay"): Serving(A, "READY"),
    ("closing", "closed"): Shut(NotRun(), switching=True),
    ("shut after a close", "recovery started"): Shut(RecoveryRunning(2), switching=True),
    ("shut after a close", "published"): SAME,
    ("shut after a close", "switch stopped"): Shut(NotRun(), switching=False),
}


@pytest.mark.inv("INV-31")
@pytest.mark.inv("INV-32")
@pytest.mark.parametrize(("phase", "event"), sorted(EXPECTED))
def test_every_event_is_defined_in_every_phase(phase: str, event: str) -> None:
    record = PHASES[phase]
    e = EVENTS[event]
    if isinstance(e, RecoveryFinished):
        e = RecoveryFinished(record.runs, CLEAN)  # the latest run's number, whether or not it is running
    assert refused(record, e) == EXPECTED[(phase, event)]
    if EXPECTED[(phase, event)] is None:
        after = transition(record, e).record.phase
        want = EXPECTED_PHASE[(phase, event)]
        assert after == (record.phase if want == SAME else want)


def test_the_phase_table_names_every_accepted_pair() -> None:
    assert set(EXPECTED_PHASE) == {k for k, v in EXPECTED.items() if v is None}


def test_the_table_covers_every_phase_and_event() -> None:
    assert set(EXPECTED) == {(p, e) for p in PHASES for e in EVENTS}


# -- the shell ------------------------------------------------------------------------------------------------------


@dataclass
class Listener:
    """The queue's or the plan store's side of the announcements."""

    calls: list[str] = field(default_factory=list[str])
    open_key: str | None = None

    def workspace_opened(self, key: str) -> None:
        self.calls.append(f"opened {key}")
        self.open_key = key

    def workspace_closed(self) -> None:
        self.calls.append("closed")
        self.open_key = None

    def workspace_closing(self) -> None:
        self.calls.append("closing")

    def workspace_stayed(self) -> None:
        self.calls.append("stayed")


class Keys:
    def __init__(self, keys: frozenset[str]) -> None:
        self.keys = keys

    def registered(self, key: str) -> bool:
        return key in self.keys


def test_with_no_registry_every_key_is_unknown() -> None:
    gate = OpenWorkspace(NoRegistry(), ())
    assert gate.access("personal") == Unknown()


@pytest.mark.inv("INV-31")
def test_the_shell_announces_an_open_and_a_close_to_every_listener_in_order() -> None:
    queue, plans = Listener(), Listener()
    gate = OpenWorkspace(Keys(REGISTERED), (queue, plans))
    started = gate.begin_recovery()
    assert isinstance(started, int)
    gate.finish_recovery(started, CLEAN)
    assert gate.handle(loaded(A)) == (ToldOpened(A),)
    assert gate.access(A) == Open(A)
    assert gate.handle(SwitchStarted()) == (ToldClosing(A),)
    assert gate.access(A) == NotOpen(None, switching=True)
    assert gate.handle(Stay()) == (ToldStayed(A),)
    gate.handle(SwitchStarted())
    assert gate.handle(CurrentClosed()) == (ToldClosed(),)
    assert (
        queue.calls
        == plans.calls
        == [
            "opened personal",
            "closing",
            "stayed",
            "closing",
            "closed",
        ]
    )


@pytest.mark.inv("INV-32")
def test_the_shell_refuses_an_open_before_its_recover_all_and_tells_nobody() -> None:
    queue = Listener()
    gate = OpenWorkspace(Keys(REGISTERED), (queue,))
    assert gate.handle(loaded(A)) == (Refused("not_recovered"),)
    started = gate.begin_recovery()
    assert isinstance(started, int)
    assert gate.handle(loaded(A)) == (Refused("recovery_running"),)
    assert queue.calls == []
    assert gate.access(A) == NotOpen(None, switching=False)


@pytest.mark.inv("INV-31")
def test_the_shell_refuses_a_recover_all_while_a_workspace_is_open() -> None:
    gate = OpenWorkspace(Keys(REGISTERED), ())
    started = gate.begin_recovery()
    assert isinstance(started, int)
    gate.finish_recovery(started, CLEAN)
    gate.handle(loaded(A))
    assert gate.begin_recovery() == Refused("workspace_open")


# -- a random walk of the shell (EP-17) -------------------------------------------------------------------------------

KEYS = (A, B, WorkspaceKey("third"))
OUTCOMES: tuple[Outcome, ...] = (
    CLEAN,
    blocked_by(journal(key=A, lineage=None)),
    blocked_by(journal(key="x", lineage=LINEAGE_B)),
    Done(Report(listed=False, why_not_listed="unavailable")),
)
LINEAGES = {A: LINEAGE_A, B: LINEAGE_B, KEYS[2]: None}
# Which keys each outcome lets open, by hand from §8.1 "Afterwards": a journal of A's key blocks A; one of B's lineage
# blocks B; a run that never listed blocks every open.
MAY_OPEN_AFTER: tuple[frozenset[str], ...] = (
    frozenset(KEYS),
    frozenset({B, KEYS[2]}),
    frozenset({A, KEYS[2]}),
    frozenset(),
)


class OpenRecordWalk(RuleBasedStateMachine):
    """At no step do two keys answer `Open`; whenever one does, a recover-all that began after the last close has
    ended and does not block it; the listeners' open workspace is the record's open or closing one."""

    def __init__(self) -> None:
        super().__init__()
        self.queue = Listener()
        self.gate = OpenWorkspace(Keys(frozenset(KEYS)), (self.queue,))
        self.started: int | None = None  # the run begun after the last close, if any
        self.ended: Outcome | None = None  # its outcome, once it has ended

    @rule()
    def begin(self) -> None:
        got = self.gate.begin_recovery()
        if isinstance(got, int):
            self.started, self.ended = got, None

    @rule(stale=st.booleans(), outcome=st.sampled_from(OUTCOMES))
    def finish(self, stale: bool, outcome: Outcome) -> None:
        number = self.gate.record().runs - (1 if stale else 0)
        effects = self.gate.finish_recovery(number, outcome)
        if not effects and number == self.started:
            self.ended = outcome

    @rule(key=st.sampled_from(KEYS), ready=st.booleans())
    def load(self, key: WorkspaceKey, ready: bool) -> None:
        self.gate.handle(WorkspaceLoaded(key, LINEAGES[key], mirror_ready=ready))

    @rule(key=st.sampled_from(KEYS))
    def publish(self, key: WorkspaceKey) -> None:
        self.gate.handle(MirrorPublished(key))

    @rule()
    def switch(self) -> None:
        self.gate.handle(SwitchStarted())

    @rule()
    def stay(self) -> None:
        self.gate.handle(Stay())

    @rule()
    def close(self) -> None:
        if self.gate.handle(CurrentClosed()) == (ToldClosed(),):
            self.started, self.ended = None, None

    @rule()
    def stop(self) -> None:
        self.gate.handle(SwitchStopped())

    @invariant()
    def at_most_one_key_is_served(self) -> None:
        served = [k for k in KEYS if isinstance(self.gate.access(k), Open | NotReady)]
        assert len(served) <= 1

    @precondition(lambda self: any(self.gate.access(k) == Open(k) for k in KEYS))
    @invariant()
    def a_served_key_was_recovered_for_since_the_last_close(self) -> None:
        (key,) = [k for k in KEYS if self.gate.access(k) == Open(k)]
        assert self.started is not None
        assert self.ended is not None
        assert key in MAY_OPEN_AFTER[OUTCOMES.index(self.ended)]

    @invariant()
    def the_listeners_follow_the_record(self) -> None:
        phase = self.gate.record().phase
        expected = phase.key if isinstance(phase, Serving | Closing) else None
        assert self.queue.open_key == expected


@pytest.mark.inv("INV-31")
@pytest.mark.inv("INV-32")
def test_a_random_walk_of_the_record_keeps_one_open_workspace_recovered_for() -> None:
    run_state_machine_as_test(
        OpenRecordWalk, settings=settings(max_examples=150, stateful_step_count=40, deadline=None)
    )
