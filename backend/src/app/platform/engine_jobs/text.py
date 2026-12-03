"""What the user reads about engine jobs (S0058; `design/specs/engine-jobs.md` §4, §5.2, §5.4, §11; failure-modes
E2, E3).

Pure: a job's text and whether Cancel is offered, from the scheduler's published status (`EngineJobs.status()`) and
the time. At once a job shows its phase; queued, "Waiting for: <the running job's phase>"; after the display delay,
counted from the last change of what it shows, "Still working…" with the same actions (§5.4: the delay only changes
the text). Cancel is offered exactly where the table's Cancel would end the job or its wait (`queue.cancel_offered`).
Past its commit point a writing job is "Finishing your change…", with no Cancel (§4). While the slot is held by a
process we signalled, or the engine lock is waited for, the quit advice shows after its delay "in the waiting job's
place if there is one, otherwise as a notice" (§5.2, N3); the table decides when (`QueueState.advice`). The UI that
shows these is BL-0092.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

from app.platform.engine_jobs import recovery_text
from app.platform.engine_jobs.queue import QueueState, QuitFacts, cancel_offered, quiet, quit_done, quit_facts
from app.platform.engine_jobs.recovery_text import not_downloaded
from app.platform.engine_jobs.scheduler import DISPLAY_DELAY, JobsStatus, ShownPhase
from app.platform.engine_paths import last_name
from app.platform.errors import (
    EngineStoppedDetails,
    EngineUnavailableDetails,
    ErrorCode,
    JobCancelledDetails,
    MirrorNotUpdatedDetails,
    spec_for,
)

PHASES: Final[tuple[tuple[str, str], ...]] = (
    ("starting", "Starting the ledger engine…"),
    ("reading", "Reading your ledger…"),
    ("checking_change", "Checking your change…"),
    ("saving", "Saving…"),
    ("updating_views", "Updating your views…"),
)
"""§5.4's phases ("starting" is the shell's own, while it starts the job's engine)."""
WORKING: Final = "Working…"
"""A job on its engine before the engine reports its first phase (agent's text; §5.4 names no phase for it)."""
STILL_WORKING: Final = "Still working…"
FINISHING: Final = "Finishing your change…"
ADVICE: Final = "Finzytrack cannot stop the earlier ledger work. Quit and reopen Finzytrack."
CANNOT_STOP_FROM_HERE: Final = (
    "Your request is cancelled. The earlier ledger work cannot be stopped from here; if it never finishes, quit and "
    "reopen Finzytrack."
)
CANCELLED: Final = "Cancelled."
SWITCHING: Final = "Just a moment… switching workspaces."
SWITCH_FINISHING: Final = "Finishing your change before switching…"
SWITCH_CANCELLED: Final = "Switch cancelled."
"""§11's "switch cancelled while its own job was queued" row (S0188): after the close, with Retry and Back."""
SWITCH_BROKEN: Final = (
    "Something went wrong inside Finzytrack. The switch did not finish. Quit Finzytrack and open it again."
)
"""§11's "switch broken" row (S0188 round 2, fail-stop): the `SWITCH_BROKEN` code's message and next step."""
QUIT_FINISHING: Final = "Finishing your last change…"
"""§11's "quitting during a save" row (§9.3 step 3; S0189): while a save, create or copy is left to finish."""
QUIT_RECOVERING: Final = "Checking for unfinished saves…"
"""The quit while only a switch's or the boot's recover-all is left (S0189; S0179's proposed text for the boot's
recovering screen)."""
CLOSING: Final = "Finzytrack is closing."
"""`msg:unavailable.closing`: a job refused while the app quits, and the quit's `DONE` answer (S0195 round 1, V4)."""
QUIT_NOW: Final = "Quit now?"
QUIT_SAVE_CUT: Final = "The change being saved may be undone the next time Finzytrack starts."
QUIT_RECOVERY_CUT: Final = "Finzytrack will finish undoing interrupted saves the next time it starts."
# QUIT_REOPEN_FIRST is said last, once, with a save running or a recover-all running or waiting (owner, 2026-11-30,
# S0190; it replaced "Your ledger stays safe."): a save Quit anyway cuts past its commit point, and an interrupted
# save a cut or waiting recover-all has not undone yet, can leave the ledger files mixed on disk until the next
# start's recover-all (§9.3). Not said while saves only wait: Quit anyway removes them before they write anything.
QUIT_REOPEN_FIRST: Final = "Open Finzytrack again before you use your ledger files in another program."
"""§11's two Quit anyway confirmations (§9.3 step 3; S0189), sentence by sentence (`quit_confirm`)."""


def quit_changed_lead() -> str:
    """The lead of a Quit anyway asked again because the confirmation the user read no longer holds (S0195 round 1;
    owner, 2026-11-30: "I agree with your recommendations"): `CONFIRMATION_CHANGED`'s own message, one home (the
    error registry)."""
    spec = spec_for(ErrorCode.CONFIRMATION_CHANGED)
    if spec is None:  # pragma: no cover (the registry holds every code, by a test)
        raise LookupError(ErrorCode.CONFIRMATION_CHANGED)
    return spec.message


@dataclass(frozen=True, slots=True)
class JobText:
    text: str
    cancel: bool


def phase_text(phase: ShownPhase) -> str:
    """A phase's words (§5.4); before the first phase, `WORKING`."""
    return WORKING if phase is None else next(text for name, text in PHASES if name == phase)


def waiting_for(phase_words: str) -> str:
    """A queued job's text: the running job's phase (§5.4)."""
    return f"Waiting for: {phase_words}"


def describe(status: JobsStatus, job_id: int, now: float, delay: float = DISPLAY_DELAY) -> JobText | None:
    """The job's text and whether Cancel is offered; None for a job the queue no longer holds."""
    state = status.queue
    running = state.running
    queued = next((j for j in state.queued if j.id == job_id), None)
    mine = running is not None and running.job.id == job_id
    if not mine and queued is None:
        return None
    cancel = cancel_offered(status.policy, state, job_id)
    shown = status.shown.get(job_id)
    if mine and running is not None and running.past_commit:
        return JobText(FINISHING, cancel=False)
    waiting = queued is not None or (mine and state.slot != "busy")
    if waiting and state.advice:
        return JobText(ADVICE, cancel)
    if shown is not None and now - shown.since >= delay:
        return JobText(STILL_WORKING, cancel)
    if mine:
        return JobText(phase_text(shown.phase if shown is not None else None), cancel)
    if running is not None:
        ahead = status.shown.get(running.job.id)
        return JobText(waiting_for(phase_text(ahead.phase if ahead is not None else None)), cancel)
    return JobText(waiting_for(phase_text("starting")), cancel)


def notice(status: JobsStatus) -> str | None:
    """The advice as a notice in the window, when it shows and no waiting job carries it (§5.2, N3)."""
    state = status.queue
    if not state.advice:
        return None
    waiting = any(j.waited_for and j.requester_present for j in state.queued)
    if state.running is not None and state.slot != "busy" and state.running.job.waited_for:
        waiting = True
    return None if waiting else ADVICE


def switch_text(status: JobsStatus, *, switching: bool) -> str | None:
    """§9.1 step 3, §11's "switching" row (S0187): while a switch is under way (`switching`, the open-workspace
    record's), its "finishing" form while a job of the closing workspace is still queued or running (after the
    quiesce only a confirmed save stays), else the switching text; None outside a switch. The screen is BL-0154's."""
    if not switching:
        return None
    state = status.queue
    return SWITCH_FINISHING if state.closing and not quiet(state) else SWITCHING


type QuitPhase = Literal["IDLE", "FINISHING", "DONE"]


@dataclass(frozen=True, slots=True)
class QuitView:
    """The quit's state (§9.3; S0189): `IDLE` before any quit, `FINISHING` while work that must finish is queued or
    running (with its text and Quit anyway's confirmation), `DONE` once none is (the shell may stop the sidecar; its
    text is `CLOSING`, the words the quit's closing card shows)."""

    phase: QuitPhase
    text: str | None
    confirm: str | None
    facts: QuitFacts


def _waiting_sentence(waiting: int, *, saving: bool) -> str:
    changes = "change" if waiting == 1 else "changes"
    more = " more" if saving else ""
    return f"{waiting}{more} {changes} waiting to be saved will not be saved."


def quit_confirm(facts: QuitFacts) -> str:
    """Quit anyway's confirmation (§11 "quitting during a save"; S0189): each sentence only when its fact holds. A
    create's or copy's own sentence is not built: no route queues one yet (TODO(BL-0345))."""
    parts = [QUIT_NOW]
    if facts.saving:
        parts.append(QUIT_SAVE_CUT)
    if facts.waiting:
        parts.append(_waiting_sentence(facts.waiting, saving=facts.saving))
    if facts.recovering:
        parts.append(QUIT_RECOVERY_CUT)
    if facts.saving or facts.recovering:
        parts.append(QUIT_REOPEN_FIRST)
    return " ".join(parts)


def quit_view(state: QueueState) -> QuitView:
    """The quit's state from the queue's published state (pure; S0189). The facts can change between this read and the
    user's press (a waiting save starts, and may pass its commit point: "will not be saved" would then be false), so
    Quit anyway carries the facts its confirmation was built from (`facts`) and acts only if they are still the facts
    at its own table step (`queue._quit_anyway`; round 1, RT-F1): a confirmation is never acted on once untrue."""
    facts = quit_facts(state)
    if not state.quitting:
        return QuitView("IDLE", None, None, facts)
    if quit_done(state):
        return QuitView("DONE", CLOSING, None, facts)
    only_recovery = facts.recovering and not (facts.saving or facts.waiting or facts.making)
    return QuitView("FINISHING", QUIT_RECOVERING if only_recovery else QUIT_FINISHING, quit_confirm(facts), facts)


def cancelled_text(details: JobCancelledDetails) -> str:
    """§4, §11: the answer to a Cancel."""
    return CANNOT_STOP_FROM_HERE if details.cannot_stop_ahead else CANCELLED


@dataclass(frozen=True)
class Words:
    """What the window shows for an error: what happened, what to do next, and whether Try again can help."""

    message: str
    next_step: str
    retryable: bool


def _registry_words(code: ErrorCode) -> Words:
    spec = spec_for(code)
    if spec is None:  # pragma: no cover (the registry holds every code, by a test)
        raise LookupError(code)
    return Words(spec.message, spec.next_step, spec.retryable)


UNAVAILABLE: Final[tuple[tuple[str, str, str | None, bool], ...]] = (
    ("stopped_often", "The ledger engine stopped several times. Saving is off until it works again.", None, True),
    (
        "cannot_start",
        "The ledger engine could not start. You can still look at your ledgers; saving changes is off.",
        None,
        True,
    ),
    ("incompatible", "This installation is damaged.", "Please reinstall Finzytrack.", False),
    ("closing", CLOSING, "No action is needed.", False),
    (
        "app_folder_missing",
        "Finzytrack's data folder was removed or replaced while Finzytrack was open.",
        "Quit Finzytrack and open it again.",
        False,
    ),
)
"""§11's "no engine" row (`msg:unavailable.*`): the bound reached, failure-modes E1; E6's two texts (an engine that
cannot start; an incompatible one, a damaged install); the app closing; the app folder not the one of the start
(S0102, BL-0244). Each reason: what happened, its own next step (None: the registry's "Try again in a moment…"), and
whether Try again can help. "Your ledger files are safe." is not in them: the window adds it from `data_safe` (true for
the code), as for every `ENGINE_STOPPED`, so it is said once (S0203)."""


OPEN_REFUSED: Final = "Finzytrack cannot open this workspace."
LEDGER_NOT_CHANGED: Final = "Your ledger files are not changed."


def cache_on_share_cause(folder: str) -> str:
    """Why the open refused `cache_on_share` (S0134): `folder`, the first folder of the cache's path on the share."""
    return (
        f"Finzytrack's cache is in {folder}, which is on a network share. Finzytrack keeps its cache only on a local "
        "disk."
    )


def cache_on_share_text(folder: str) -> str:
    """§11, the open refused `cache_on_share` (S0134, BL-0298; owner, 2026-11-19: "Ok. Option 1 for Bl-0298."):
    `folder`, the first folder of the cache's path on the share, as the engine named it."""
    return f"{OPEN_REFUSED} {cache_on_share_cause(folder)} {LEDGER_NOT_CHANGED}"


def cloud_unavailable_cause(path: str) -> str:
    """Why the open refused `cloud_unavailable` (S0149): the file, by its name."""
    return not_downloaded(last_name(path))


def cloud_unavailable_text(path: str) -> str:
    """§11, the open refused `cloud_unavailable` (S0149, BL-0283): `path`, the ledger file Windows could not download,
    as the engine named it; the text names the file."""
    return f"{OPEN_REFUSED} {cloud_unavailable_cause(path)} {LEDGER_NOT_CHANGED}"


NOT_PREPARED: Final = "Finzytrack could not prepare this ledger for its screens."
"""§11, the build of a load could not be put in place (`inexact`, `replaced`, `incomplete`; S0205): one generic cause
(IMP-0078: the outcome is exact, its cause best effort); the log names which."""


def not_prepared_cause() -> str:
    """§11, the open refused `not_prepared` (S0205; owner, 2026-12-01: "W1: refuse the open (Recommended)")."""
    return NOT_PREPARED


def not_updated_words(details: MirrorNotUpdatedDetails) -> Words:
    """`MIRROR_NOT_UPDATED` worded by its reason (S0205, BL-0215; §11; verifier V2): the registry's message, then what
    happened in the open's words for the same reason; the reason's own next step, said once; and Try again only where
    trying again can help (a file the sync app may download, or a build that a race kept out of place), never where the
    same ledger or the same cache folder fails the same way. It claims nothing about the ledger, a save or the
    screens."""
    base = _registry_words(ErrorCode.MIRROR_NOT_UPDATED)
    path = details.path or ""
    match details.reason:
        case "number_failed" | "beancount_failed":
            cause, step, retry = not_loadable_cause(path, details.line), NOT_LOADABLE_STEP, False
        case "cache_on_share":
            cause, step, retry = cache_on_share_cause(path), CACHE_ON_SHARE_STEP, False
        case "cloud_unavailable":
            cause, step, retry = recovery_text.cloud_only_fact(last_name(path)), recovery_text.CLOUD_ONLY_STEP, True
        case "not_prepared":
            cause, step, retry = NOT_PREPARED, NOT_PREPARED_STEP, True
    return Words(f"{base.message} {cause}", step, retry)


NOT_LOADABLE_STEP: Final = "Fix the ledger until bean-check passes, then refresh."
CACHE_ON_SHARE_STEP: Final = "Open Finzytrack again with its cache on a local disk."
NOT_PREPARED_STEP: Final = "Try again. If it happens again, copy the diagnostics and report a problem."


def encrypted_cause(path: str) -> str:
    """§11, the open refused `encrypted` (ADR-0059; S0184): the encrypted file, by its name."""
    return f"{last_name(path)} is encrypted. This version of Finzytrack does not read encrypted ledger files."


NUMBER_FAILED_CHECK: Final = (
    "Check its numbers: an amount or a sum of amounts with more than 28 digits, or a quantity of 0 with a total "
    "cost or a price left blank."
)
"""A hint for a transaction the pinned Beancount's arithmetic already failed on (S0210, BL-0238; checked against 3.2.0,
and 3.2.3 in S0213): a filled-in amount from decimal amounts that needs more than 28 digits (one long decimal amount, or
two 28-digit decimal amounts summed), and a division by a quantity of 0 (a total cost, `0 TOK {{10 USD}}`, or a per-unit
price it must work out, `0 TOK @ USD`). Not every long amount fails: whole amounts of 28 or 29 digits with a blank leg
load (with a balance error at most), and a total price on a quantity of 0 (`0 TOK @@ 10 USD`) loads (verifier F3).
Shared by the open's and Copy's `number_failed` (`copy_text`)."""


def not_loadable_cause(path: str, line: int | None) -> str:
    """§11, Beancount's own load raised on the ledger (S0098; S0184): with the transaction's line when known."""
    name = last_name(path)
    if line is not None:
        return (
            f"Beancount cannot compute an amount of the transaction on line {line} of {name}, and bean-check fails "
            f"there too. {NUMBER_FAILED_CHECK}"
        )
    return (
        f"Beancount cannot load your ledger ({name}). bean-check fails on it too. A plugin of the ledger may have made "
        "an entry Beancount cannot check."
    )


def app_folder_cause(folder: str) -> str:
    """§11, the boot's open refused a folder that is, holds or is inside one of Finzytrack's own folders (S0173 F4,
    S0176 BL-0330; S0184 round 1, RT-F6): the folder by its full path."""
    return (
        f"The folder {folder} is, contains or is inside Finzytrack's own data or cache folder. Finzytrack keeps its "
        "own files apart from your workspaces."
    )


def not_recorded_cause(errno: int | None) -> str:
    """§11, an opened folder the registry could not add (S0184): it is not opened; the system's answer when known."""
    base = "Finzytrack could not add this workspace to its list of workspaces, so it did not open it."
    return base if errno is None else f"{base} The system answered: {recovery_text.system_answer(errno)}."


def unavailable_words(details: EngineUnavailableDetails) -> Words:
    """`ENGINE_UNAVAILABLE` worded by its reason (§11; the registry's message is the code's short form)."""
    base = _registry_words(ErrorCode.ENGINE_UNAVAILABLE)
    return next(
        Words(message, next_step or base.next_step, retryable)
        for reason, message, next_step, retryable in UNAVAILABLE
        if reason == details.reason
    )


def unavailable_text(details: EngineUnavailableDetails) -> str:
    """The reason's words as the window shows them, without the data-safe sentence it adds from `data_safe`."""
    words = unavailable_words(details)
    return f"{words.message} {words.next_step}"


OPEN_STOPPED_CAUSE: Final = (
    "Beancount itself may be unable to read something in the ledger, such as an amount it cannot compute or a plugin "
    "that stops the program. If bean-check also stops on the ledger, fix the ledger first."
)
"""§11 "the open's engine stopped" (`msg:open.engine_stopped`; S0210, BL-0236, BL-0237; owner, 2026-12-02: "Keep, better
message"): the open's own cause for `ENGINE_STOPPED {crashed}`, and after its message for `ENGINE_UNAVAILABLE
{stopped_often}` at the open (`app.api.boot`). The pinned Beancount's C parser (3.2.0 and 3.2.3: engine
`tests/ledger/test_load_failure.py`) ends the process on some written expressions (`(10/0) USD`), and a plugin may end
it (`sys.exit()`); bean-check stops the same way. A cause told best effort (IMP-0078): any other death of the open's
engine reads the same. Never on a read's, a preview's or a save's `ENGINE_STOPPED` (`envelope_words`), nor on
`killed_by_system`."""


KILLED_BY_SYSTEM: Final = (
    "The ledger engine was stopped by the system. This often happens when the computer is low on memory."
)
"""§11 "stopped by the system" (`msg:stopped.killed_by_system`; failure-modes E4, BL-0094): a read job's engine ended
by a SIGKILL we did not send. A cause, told best effort (a user's `kill -9` reads the same)."""


def stopped_text(details: EngineStoppedDetails) -> str:
    """`ENGINE_STOPPED` worded by its reason (§11): the registry's message for `crashed`, E4's for `killed_by_system`.
    "Your ledger files are safe." is added by the UI from `data_safe`, as for every `ENGINE_STOPPED` (BL-0092)."""
    if details.reason == "killed_by_system":
        return KILLED_BY_SYSTEM
    spec = spec_for(ErrorCode.ENGINE_STOPPED)
    if spec is None:  # pragma: no cover (the registry holds every code, by a test)
        raise LookupError(ErrorCode.ENGINE_STOPPED)
    return spec.message


def envelope_words(details: object) -> Words | None:
    """The words the API edge puts in an error's envelope (G1 lens L2-F3's read side, S0203: one path, so the window
    shows the server's composed words and never words a reason itself): an engine code by its reason; None keeps the
    registry's words."""
    match details:
        case EngineUnavailableDetails():
            return unavailable_words(details)
        case EngineStoppedDetails():
            base = _registry_words(ErrorCode.ENGINE_STOPPED)
            return Words(stopped_text(details), base.next_step, base.retryable)
        case MirrorNotUpdatedDetails():
            return not_updated_words(details)
        case _:
            return None
