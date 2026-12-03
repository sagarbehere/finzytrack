"""What the user reads about a job (`app.platform.engine_jobs.text`; S0058; `design/specs/engine-jobs.md` §4, §5.2,
§5.4, §11; failure-modes E2, E3).

Pure: a job's text from the scheduler's published status and the time. The texts are the spec's, row by row:
§5.4 ("at once, the job's phase with Cancel where §4 allows it ...; when it is queued, 'Waiting for: <the running
job's phase>'. After a short display delay ... the text becomes 'Still working…' with the same actions"), §4 (for "a
writing job past its commit point": "nothing: the job finishes", 'Finishing your change…'), §5.2 and §11 (the quit
advice "in the waiting job's place, or as a notice"). The UI that shows them is BL-0092.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from app.platform.engine_jobs import copy_text
from app.platform.engine_jobs.copy import NotCopied
from app.platform.engine_jobs.queue import Job, QueuePolicy, QueueState, Running
from app.platform.engine_jobs.scheduler import JobsStatus, Shown
from app.platform.engine_jobs.text import (
    ADVICE,
    CANNOT_STOP_FROM_HERE,
    FINISHING,
    PHASES,
    STILL_WORKING,
    SWITCH_FINISHING,
    SWITCHING,
    QuitFacts,
    Words,
    cancelled_text,
    describe,
    envelope_words,
    not_loadable_cause,
    notice,
    quit_view,
    stopped_text,
    switch_text,
    unavailable_text,
    unavailable_words,
)
from app.platform.errors import (
    EngineStoppedDetails,
    EngineUnavailableDetails,
    JobCancelledDetails,
)
from tests.host_paths import host

POLICY = QueuePolicy()
NOW = 100.0
DELAY = 2.0

PREVIEW = Job(1, "preview", "ws-1", True, False, "user", True)
SAVE = Job(2, "save", "ws-1", True, True, "user", True)
REBUILD = Job(3, "rebuild", "ws-1", False, False, "app", True)
WAITING = Job(4, "bql", "ws-1", True, False, "user", True)


def status(
    *,
    running: Running | None = None,
    queued: tuple[Job, ...] = (),
    shown: dict[int, Shown] | None = None,
    slot: str = "busy",
    advice: bool = False,
) -> JobsStatus:
    state = QueueState(
        queued=queued,
        running=running,
        slot=slot,  # type: ignore[arg-type]
        engine_lock="unchecked",
        open_workspace="ws-1",
        advice=advice,
        engine=None if slot == "none" else 1,
        next_engine=2,
    )
    return JobsStatus(queue=state, policy=POLICY, shown=shown or {})


def test_the_phases_are_the_specs() -> None:
    assert dict(PHASES) == {
        "starting": "Starting the ledger engine…",
        "reading": "Reading your ledger…",
        "checking_change": "Checking your change…",
        "saving": "Saving…",
        "updating_views": "Updating your views…",
    }


@pytest.mark.parametrize("phase", sorted(dict(PHASES)))
def test_a_running_job_shows_its_phase_at_once_then_still_working(phase: str) -> None:
    s = status(running=Running(PREVIEW), shown={1: Shown(phase, NOW)})  # type: ignore[arg-type]
    at_once = describe(s, 1, NOW + DELAY / 2, DELAY)
    assert at_once is not None
    assert at_once.text == dict(PHASES)[phase]
    assert at_once.cancel
    later = describe(s, 1, NOW + DELAY, DELAY)
    assert later is not None
    assert later.text == STILL_WORKING
    assert later.cancel, "the same actions after the delay"


def test_a_phase_change_is_shown_at_once() -> None:
    """§5.4: "a phase change is shown, never judged": the delay counts from the last change."""
    s = status(running=Running(PREVIEW), shown={1: Shown("saving", NOW + 10)})
    shown = describe(s, 1, NOW + 10.5, DELAY)
    assert shown is not None
    assert shown.text == "Saving…"


def test_before_its_first_phase_a_job_on_its_engine_shows_working() -> None:
    s = status(running=Running(PREVIEW), shown={1: Shown(None, NOW)})
    shown = describe(s, 1, NOW, DELAY)
    assert shown is not None
    assert shown.text == "Working…"


def test_a_queued_job_shows_what_it_waits_for() -> None:
    s = status(running=Running(PREVIEW), queued=(WAITING,), shown={1: Shown("reading", NOW), 4: Shown(None, NOW)})
    shown = describe(s, 4, NOW, DELAY)
    assert shown is not None
    assert shown.text == "Waiting for: Reading your ledger…"
    assert shown.cancel
    later = describe(s, 4, NOW + DELAY, DELAY)
    assert later is not None
    assert later.text == STILL_WORKING


def test_a_queued_job_with_nothing_running_waits_for_the_engine() -> None:
    s = status(queued=(WAITING,), shown={4: Shown(None, NOW)}, slot="none")
    shown = describe(s, 4, NOW, DELAY)
    assert shown is not None
    assert shown.text == "Waiting for: Starting the ledger engine…"


def test_past_the_commit_point_the_job_is_finishing_with_no_cancel() -> None:
    """§4: "a writing job past its commit point: nothing: the job finishes ... 'Finishing your change…'"."""
    s = status(running=Running(SAVE, past_commit=True), shown={2: Shown("saving", NOW)})
    shown = describe(s, 2, NOW + 10 * DELAY, DELAY)
    assert shown is not None
    assert shown.text == FINISHING
    assert not shown.cancel


def test_a_background_job_has_no_cancel() -> None:
    s = status(running=Running(REBUILD), shown={3: Shown("updating_views", NOW)})
    shown = describe(s, 3, NOW, DELAY)
    assert shown is not None
    assert not shown.cancel


def test_the_advice_shows_in_the_waiting_jobs_place_or_else_as_a_notice() -> None:
    """§5.2: "in the waiting job's place, otherwise as a notice that stays until the process ends" (N3)."""
    with_job = status(queued=(WAITING,), shown={4: Shown(None, NOW)}, slot="ending", advice=True)
    shown = describe(with_job, 4, NOW, DELAY)
    assert shown is not None
    assert shown.text == ADVICE
    assert shown.cancel
    assert notice(with_job) is None
    alone = status(slot="ending", advice=True)
    assert notice(alone) == ADVICE
    assert notice(status(slot="ending")) is None


def test_a_job_the_queue_does_not_hold_has_no_text() -> None:
    assert describe(status(), 9, NOW, DELAY) is None


def test_the_answer_to_a_cancel_behind_work_that_cannot_be_stopped() -> None:
    """§4, §11: "Your request is cancelled. The earlier ledger work cannot be stopped from here; if it never
    finishes, quit and reopen Finzytrack."."""
    assert cancelled_text(JobCancelledDetails(cannot_stop_ahead=True)) == CANNOT_STOP_FROM_HERE
    assert CANNOT_STOP_FROM_HERE == (
        "Your request is cancelled. The earlier ledger work cannot be stopped from here; if it never finishes, "
        "quit and reopen Finzytrack."
    )
    assert cancelled_text(JobCancelledDetails(cannot_stop_ahead=False)) == "Cancelled."


def test_the_advice_and_still_working_are_the_specs() -> None:
    assert ADVICE == "Finzytrack cannot stop the earlier ledger work. Quit and reopen Finzytrack."
    assert STILL_WORKING == "Still working…"
    assert FINISHING == "Finishing your change…"


def test_a_waited_for_job_between_engines_carries_the_advice_so_no_notice_shows() -> None:
    """§5.2: "in the waiting job's place": a running job that waits for its next engine is waiting
    (S0058 verifier F4)."""
    between = status(
        running=Running(SAVE, wants_engine=True), shown={2: Shown("saving", NOW)}, slot="ending", advice=True
    )
    shown = describe(between, 2, NOW, DELAY)
    assert shown is not None
    assert shown.text == ADVICE
    assert notice(between) is None


def test_a_queued_job_whose_requester_left_carries_no_advice_so_the_notice_shows() -> None:
    """§5.2, N3: nobody waits on a job whose tab was closed, so the advice is a notice in the window."""
    gone = Job(4, "save", "ws-1", True, True, "user", False)
    s = status(queued=(gone,), shown={4: Shown(None, NOW)}, slot="ending", advice=True)
    assert notice(s) == ADVICE


def test_a_background_job_queued_carries_no_advice_so_the_notice_shows() -> None:
    s = status(queued=(REBUILD,), shown={3: Shown(None, NOW)}, slot="ending", advice=True)
    assert notice(s) == ADVICE


@pytest.mark.parametrize(
    ("reason", "message", "next_step", "retryable"),
    [
        (
            "stopped_often",
            "The ledger engine stopped several times. Saving is off until it works again.",
            "Try again in a moment. If it happens again, copy the diagnostics and report a problem.",
            True,
        ),
        (
            "cannot_start",
            "The ledger engine could not start. You can still look at your ledgers; saving changes is off.",
            "Try again in a moment. If it happens again, copy the diagnostics and report a problem.",
            True,
        ),
        ("incompatible", "This installation is damaged.", "Please reinstall Finzytrack.", False),
        ("closing", "Finzytrack is closing.", "No action is needed.", False),
        (
            "app_folder_missing",
            "Finzytrack's data folder was removed or replaced while Finzytrack was open.",
            "Quit Finzytrack and open it again.",
            False,
        ),
    ],
)
def test_the_engine_unavailable_answer_is_worded_by_its_reason(
    reason: str, message: str, next_step: str, retryable: bool
) -> None:
    """§11's "no engine" row (`msg:unavailable.*`): the bound reached, failure-modes E1; E6's text for an engine that
    cannot start (S0058 verifier F8). The words the window shows for each reason (BL-0092), in one place (G1 lens
    L2-F3, S0203): what happened, then what to do, and whether Try again can help. "Your ledger files are safe." is
    never in them: the UI adds it from `data_safe`, as for `ENGINE_STOPPED`, so it is never said twice."""
    words = unavailable_words(EngineUnavailableDetails(reason=reason))  # type: ignore[arg-type]
    assert words == Words(message, next_step, retryable)
    assert unavailable_text(EngineUnavailableDetails(reason=reason)) == f"{message} {next_step}"  # type: ignore[arg-type]
    assert "safe" not in words.message


def test_S0203_the_envelope_words_come_from_the_details_and_nowhere_else() -> None:
    """G1 lens L2-F3's read side (S0203): the edge asks `envelope_words` for the words of an error with details; the
    engine codes' reasons are worded here, every other error keeps its registry words (None)."""
    stopped = envelope_words(EngineStoppedDetails(reason="killed_by_system"))
    assert stopped is not None
    assert stopped.message == stopped_text(EngineStoppedDetails(reason="killed_by_system"))
    assert stopped.retryable is True
    crashed = envelope_words(EngineStoppedDetails(reason="crashed"))
    assert crashed is not None
    assert crashed.message == "The ledger engine stopped while working on this."
    unavailable = envelope_words(EngineUnavailableDetails(reason="closing"))
    assert unavailable == unavailable_words(EngineUnavailableDetails(reason="closing"))
    assert envelope_words(JobCancelledDetails(cannot_stop_ahead=False)) is None
    assert envelope_words(None) is None


@pytest.mark.parametrize("reason", ["crashed", "killed_by_system"])
def test_the_opens_cause_is_not_in_a_read_or_a_saves_engine_stopped(reason: str) -> None:
    """@regression-guard (S0210's must-not-pass: it holds on the base). S0210 (BL-0237): the Beancount sentence is the
    open's alone (`app.api.boot`); a read's, a preview's and a save's `ENGINE_STOPPED` reach the user through
    `envelope_words`, which keeps the reason's own words."""
    words = envelope_words(EngineStoppedDetails(reason=reason))  # type: ignore[arg-type]
    assert words is not None
    assert words.message == stopped_text(EngineStoppedDetails(reason=reason))  # type: ignore[arg-type]
    assert "Beancount" not in f"{words.message} {words.next_step}"
    often = envelope_words(EngineUnavailableDetails(reason="stopped_often"))
    assert often is not None
    assert "Beancount" not in f"{often.message} {often.next_step}"


def test_the_number_failed_words_never_name_a_total_price() -> None:
    """S0210 (BL-0238; checked against Beancount 3.2.0 and 3.2.3, engine `tests/ledger/test_load_failure.py`): a
    quantity of 0 with a total price (`0 TOK @@ 10 USD`) loads; a total cost for it (`0 TOK {{10 USD}}`) or a price left
    blank (`0 TOK @ USD`) raises, and so does a sum of decimal amounts that needs more than 28 digits (two 28-digit
    decimal amounts and a blank leg; whole amounts load). The words are a hint for a transaction that already failed;
    the open's and Copy's say the same."""
    middle = (
        "Check its numbers: an amount or a sum of amounts with more than 28 digits, or a quantity of 0 with a total "
        "cost or a price left blank."
    )
    opened = not_loadable_cause(host("/books/main.beancount"), 12)
    assert opened == (
        "Beancount cannot compute an amount of the transaction on line 12 of main.beancount, and bean-check fails "
        f"there too. {middle}"
    )
    source = host("/books/main.beancount")
    copied = copy_text.text(NotCopied("number_failed", host("/books/Copy"), (), path=source, detail="12"))
    assert middle in copied
    assert "total price" not in opened + copied


@pytest.mark.parametrize(
    ("reason", "text"),
    [
        ("crashed", "The ledger engine stopped while working on this."),
        (
            "killed_by_system",
            "The ledger engine was stopped by the system. This often happens when the computer is low on memory.",
        ),
    ],
)
def test_the_engine_stopped_answer_is_worded_by_its_reason(reason: str, text: str) -> None:
    """BL-0094 (§11 "stopped by the system", failure-modes E4): `killed_by_system` says the system stopped it, often
    for lack of memory; `crashed` is the registry's message. "Your ledger files are safe." is added by the UI from
    `data_safe` for both, as for every `ENGINE_STOPPED` (§11 "a read job's engine stopped")."""
    assert stopped_text(EngineStoppedDetails(reason=reason)) == text  # type: ignore[arg-type]


# -- the switching text (§9.1 step 3, §11's "switching" row; S0187) ---------------------------------------------------


def test_the_switching_texts_are_the_specs() -> None:
    """§11: "Just a moment… switching workspaces." / "Finishing your change before switching…" (BL-0154)."""
    assert SWITCHING == "Just a moment… switching workspaces."
    assert SWITCH_FINISHING == "Finishing your change before switching…"


def closing(**kwargs: object) -> JobsStatus:
    st = status(**kwargs)  # type: ignore[arg-type]
    return JobsStatus(queue=replace(st.queue, closing=True), policy=st.policy, shown=st.shown)


def test_no_switching_text_outside_a_switch() -> None:
    assert switch_text(status(running=Running(SAVE)), switching=False) is None


def test_while_a_confirmed_save_of_the_closing_workspace_runs_or_waits_the_text_is_finishing() -> None:
    """§9.1 step 3: "while A's saves finish, its 'finishing' form"."""
    assert switch_text(closing(running=Running(SAVE)), switching=True) == SWITCH_FINISHING
    assert switch_text(closing(running=Running(SAVE, past_commit=True)), switching=True) == SWITCH_FINISHING
    create = Job(5, "create", None, True, True, "user", True)
    assert switch_text(closing(running=Running(create), queued=(SAVE,)), switching=True) == SWITCH_FINISHING


def test_once_the_closing_workspace_is_quiet_or_closed_the_text_is_switching() -> None:
    create = Job(5, "create", None, True, True, "user", True)
    assert switch_text(closing(running=Running(create)), switching=True) == SWITCHING
    assert switch_text(closing(slot="none"), switching=True) == SWITCHING
    assert switch_text(status(slot="none"), switching=True) == SWITCHING  # after the close: the queue has no A


# -- the quit (§9.3 step 3, §11 "quitting during a save"; S0189) ------------------------------------------------------

SAVE_LINE = "The change being saved may be undone the next time Finzytrack starts."
# The owner's sentence (2026-11-30, S0190).
REOPEN_LINE = "Open Finzytrack again before you use your ledger files in another program."
RECOVERY_LINE = "Finzytrack will finish undoing interrupted saves the next time it starts."
RECOVER = Job(6, "recover_all", None, True, False, "switch", True)
CREATE = Job(7, "create", None, True, True, "user", True)


def quit_state(*, running: Running | None = None, queued: tuple[Job, ...] = (), quitting: bool = True) -> QueueState:
    return QueueState(
        queued=queued,
        running=running,
        slot="busy" if running is not None else "none",
        engine_lock="unchecked",
        open_workspace="ws-1",
        quitting=quitting,
    )


def saves(n: int) -> tuple[Job, ...]:
    return tuple(Job(10 + i, "save", "ws-1", True, True, "user", True) for i in range(n))


def test_before_any_quit_the_quit_is_idle_and_offers_nothing() -> None:
    view = quit_view(quit_state(running=Running(SAVE), quitting=False))
    assert view.phase == "IDLE"
    assert view.text is None
    assert view.confirm is None


def test_the_quit_is_done_only_with_nothing_queued_or_running() -> None:
    """§9.3 step 4: the stop comes once nothing that must finish is left (the shell's SIGTERM, failure-modes S7)."""
    assert quit_view(quit_state()).phase == "DONE"
    assert quit_view(quit_state()).confirm is None
    assert quit_view(quit_state()).text == "Finzytrack is closing."  # msg:unavailable.closing (S0195 round 1, V4)
    assert quit_view(quit_state(running=Running(SAVE))).phase == "FINISHING"
    assert quit_view(quit_state(queued=saves(1))).phase == "FINISHING"
    assert quit_view(quit_state(queued=(RECOVER,))).phase == "FINISHING"


@pytest.mark.parametrize("past", [False, True])
def test_while_a_save_runs_the_quit_says_finishing_and_asks_the_save_confirmation(past: bool) -> None:
    """§11: "Finishing your last change…"; Quit anyway asks "Quit now? The change being saved may be undone the next
    time Finzytrack starts. N more changes waiting to be saved will not be saved. Open Finzytrack again before you
    use your ledger files in another program." (N = 0: no N sentence; the last sentence is the owner's, 2026-11-30,
    S0190: it names the gap until the next start's recover-all, §9.3). Must-not-pass: the old "Your ledger stays
    safe."."""
    view = quit_view(quit_state(running=Running(SAVE, past_commit=past)))
    assert view.text == "Finishing your last change…"
    assert view.confirm == f"Quit now? {SAVE_LINE} {REOPEN_LINE}"
    assert "stays safe" not in (view.confirm or "")
    assert view.facts == QuitFacts(saving=True, waiting=0, recovering=False, making=0)


@pytest.mark.parametrize(("n", "line"), [(1, "1 more change"), (3, "3 more changes")])
def test_the_confirmation_counts_the_saves_waiting_behind_the_running_one(n: int, line: str) -> None:
    view = quit_view(quit_state(running=Running(SAVE), queued=saves(n)))
    assert view.confirm == f"Quit now? {SAVE_LINE} {line} waiting to be saved will not be saved. {REOPEN_LINE}"
    assert view.facts.waiting == n


def test_with_no_save_running_the_confirmation_says_nothing_is_being_saved_and_counts_without_more() -> None:
    """Must-not-pass: "the change being saved" while no save runs (queued saves behind the engine's start), and the
    reopen sentence while saves only wait: nothing can be left partly done (owner, 2026-11-30, S0190: "Only while a
    save runs (Recommended)")."""
    view = quit_view(quit_state(queued=saves(2)))
    assert SAVE_LINE not in (view.confirm or "")
    assert REOPEN_LINE not in (view.confirm or "")
    assert view.confirm == "Quit now? 2 changes waiting to be saved will not be saved."
    assert view.text == "Finishing your last change…"


@pytest.mark.parametrize("queued", [False, True], ids=["running", "queued"])
def test_while_a_recover_all_runs_or_waits_the_quit_asks_its_own_confirmation(queued: bool) -> None:
    """§9.3 step 3, §11: "During a switch's or the boot's `recover_all` it asks 'Quit now? Finzytrack will finish
    undoing interrupted saves the next time it starts. Open Finzytrack again before you use your ledger files in
    another program.'" (the last sentence: owner, 2026-11-30, S0190, "Add it there too (Recommended)": an
    interrupted save stays mixed on disk until the next start). Must-not-pass: a save sentence with no save."""
    state = quit_state(queued=(RECOVER,)) if queued else quit_state(running=Running(RECOVER, listed=True))
    view = quit_view(state)
    assert view.confirm == f"Quit now? {RECOVERY_LINE} {REOPEN_LINE}"
    assert view.text == "Checking for unfinished saves…"
    assert view.facts == QuitFacts(saving=False, waiting=0, recovering=True, making=0)


def test_a_recover_all_beside_a_waiting_create_says_both_facts_and_no_save_sentence() -> None:
    """A create queued behind a switch's recover-all (it waits for the switch's window): the recovery sentence, and
    no claim about saves; the create's own sentence waits for its route (BL-0345)."""
    view = quit_view(quit_state(running=Running(RECOVER), queued=(CREATE,)))
    assert view.confirm == f"Quit now? {RECOVERY_LINE} {REOPEN_LINE}"
    assert view.facts == QuitFacts(saving=False, waiting=0, recovering=True, making=1)
    assert view.text == "Finishing your last change…"


@pytest.mark.parametrize("queued", [False, True], ids=["running", "queued"])
def test_a_create_alone_never_asks_to_reopen_first(queued: bool) -> None:
    """§11: the reopen sentence only with a save running or a recover-all running or waiting (S0190). A create or
    copy alone is neither, and Quit anyway's cut of one never touches the open ledger's files (§8.2). Must-not-pass:
    the reopen sentence for a create (verifier S0190 F1, mutant `... or facts.making:`)."""
    state = quit_state(queued=(CREATE,)) if queued else quit_state(running=Running(CREATE))
    view = quit_view(state)
    assert view.facts.making == 1
    assert REOPEN_LINE not in (view.confirm or "")


def test_a_save_running_beside_a_waiting_recover_all_says_the_reopen_sentence_once_at_the_end() -> None:
    """A switch's recover-all queued behind a confirmed save: both facts, then the reopen sentence once (S0190)."""
    view = quit_view(quit_state(running=Running(SAVE), queued=(RECOVER,)))
    assert view.confirm == f"Quit now? {SAVE_LINE} {RECOVERY_LINE} {REOPEN_LINE}"
    assert (view.confirm or "").count(REOPEN_LINE) == 1


def test_a_background_save_past_its_commit_point_is_a_change_being_saved() -> None:
    bg = Job(8, "save", "ws-1", False, False, "app", True)
    view = quit_view(quit_state(running=Running(bg, past_commit=True)))
    assert view.confirm == f"Quit now? {SAVE_LINE} {REOPEN_LINE}"
