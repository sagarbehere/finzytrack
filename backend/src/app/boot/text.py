"""The words of a boot problem beyond the registry's (S0173; PROCESS.md §3: the outcome exact, the cause best effort).
Pure.

The registry gives each code its outcome message, data-safety statement and next step. The boot adds:
- a cause sentence naming the folder or file at fault, and for `LEDGER_UNAVAILABLE` a next step that fits its reason
  (round 1, F8: the registry's message is the outcome only);
- for `RECOVERY_BLOCKED` when recover-all never listed (`not_listed`), its own outcome: nobody knows then whether an
  unfinished change exists, so "could not be undone" would be false (round 1, F2);
- for the boot's `ENGINE_UNAVAILABLE`, words that claim nothing the boot cannot know: at boot recover-all never ran,
  so no workspace opens and nothing says the ledger files are safe (round 1, F3; the coordinator's proposal for
  `cannot_start`, pending the owner's review of the boot screens).
- for the app's own phases (S0183, BL-0341: a refused workspace registry), a cause sentence naming the file; for a
  damaged or newer file it says the file is not changed (INV-17; true: the holder never writes a refused registry).
`RECOVERY_BLOCKED`'s cause is `recovery_text`'s screen text, so each situation has one wording. Short sentences, for
readers whose first language is not English; a folder by its full path, a ledger file by its name and its folder.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from app.boot.core import AppConfigInvalid, AppConfigUnreadable, AppProblem, Blocked, NewerAppState
from app.platform.engine_jobs.recovery import Blocking, NotRecovered
from app.platform.engine_jobs.recovery_text import blocked_screen, not_recovered_screen, system_answer
from app.platform.engine_paths import folder_of, last_name
from app.platform.errors import EngineUnavailableDetails
from app.workspaces.format.assess import ConfigInvalid, LedgerUnavailable, UnavailableReason

NOT_CHECKED: Final = "Finzytrack cannot open this workspace yet: it could not check for unfinished saves."
"""`RECOVERY_BLOCKED`'s outcome when recover-all never listed (`not_listed`)."""

NO_RETRY_NEXT_STEP: Final = "Copy the diagnostics and report a problem."
"""The next step of a not-listed `RECOVERY_BLOCKED` that Retry cannot help and no engine problem words (round 2)."""

UNKNOWN_WORKSPACE: Final = "an unknown workspace"
"""The journal's workspace when its record cannot be read (round 1, F5): never the target's name."""

NEEDS_ENGINE: Final = (
    "Finzytrack checks for unfinished saves before it opens a workspace, and it needs the ledger engine for that. "
    "No workspace opens until the engine works."
)


def unavailable_cause(problem: LedgerUnavailable) -> str:
    path = problem.path
    match problem.reason:
        case "folder_missing":
            return f"The folder {path} is not there. It may have been moved or deleted, or its drive is not connected."
        case "not_a_folder":
            return f"{path} is not a folder."
        case "not_a_workspace":
            return f"The folder {path} is not a Finzytrack workspace."
        case "ledger_missing":
            return f"The ledger file {last_name(path)} is not in the folder {folder_of(path)}."
        case "ledger_not_a_file":
            return f"{path} should be the ledger file, but it is not a file."
        case "ledger_elsewhere":
            return f"The ledger of {path} is in another folder, and Finzytrack does not know where."
        case "unreadable":
            answer = f": {system_answer(problem.errno)}" if problem.errno is not None else ""
            return f"Finzytrack could not read {path}{answer}."


def unavailable_next_step(reason: UnavailableReason) -> str:
    match reason:
        case "folder_missing":
            return (
                "Check that the folder is there and its drive is connected, then press Retry. If you moved it, "
                "choose its new place."
            )
        case "not_a_folder" | "not_a_workspace":
            return "Choose the folder of your workspace."
        case "ledger_missing" | "ledger_not_a_file":
            return "Put the ledger file back, or wait until your sync app has finished, then press Retry."
        case "ledger_elsewhere":
            return "Open the workspace from the workspace list."
        case "unreadable":
            return "Check that Finzytrack may read this folder, then press Retry."


def config_invalid_cause(problem: ConfigInvalid) -> str:
    return f"Finzytrack cannot read the file {problem.path}."


def not_checked_cause(cause: NotRecovered) -> str:
    """The cause of a not-listed `RECOVERY_BLOCKED` beside an engine problem that Retry cannot help (round 2, R2-F1):
    the screen's text without its "Press Retry", or its own text when it offers none (the app folder gone)."""
    screen = not_recovered_screen(cause)
    if "retry" not in screen.actions:
        return screen.message
    return "Finzytrack could not check for unfinished saves, so no workspace opens yet."


def blocked_cause(problem: Blocked, workspace: str) -> str:
    """`workspace`: the display name of the journal's workspace. A readable journal matched to the target is the
    target's own (its lineage), so the caller passes the target folder's name until the registry gives display names
    (BL-0102); an unreadable record names no workspace, so it is told generically."""
    cause = problem.cause
    if not isinstance(cause, Blocking):
        return not_recovered_screen(cause).message
    return blocked_screen(cause, workspace if cause.journal.readable else UNKNOWN_WORKSPACE).message


NOT_CHANGED: Final = "Finzytrack does not change it."
"""Said of a refused registry that is damaged or newer: the holder refuses every change to it (S0182; INV-17)."""


def app_problem_cause(problem: AppProblem) -> str:
    """The cause of an app problem, by its kind (best effort, IMP-0078): the file's full path, so the user can find it
    to put it back or move it."""
    match problem:
        case AppConfigInvalid(path=path, reason="unknown_fields"):
            return f"The file {path} has entries that this version of Finzytrack does not know. {NOT_CHANGED}"
        case AppConfigInvalid(path=path):
            return f"Finzytrack cannot read the file {path} as a list of workspaces. {NOT_CHANGED}"
        case NewerAppState(path=path):
            return f"The file {path} was saved in a newer format. {NOT_CHANGED}"
        case AppConfigUnreadable(path=path, errno=number):
            answer = f": {system_answer(number)}" if number is not None else ""
            return f"Finzytrack could not read the file {path}{answer}."


@dataclass(frozen=True, slots=True)
class EngineWords:
    message: str
    cause: str
    next_step: str
    retryable: bool


def boot_engine_words(details: EngineUnavailableDetails) -> EngineWords:
    """The boot's `ENGINE_UNAVAILABLE`, by reason. `data_safe` is false for every one: at boot nothing was checked."""
    match details.reason:
        case "cannot_start":
            return EngineWords(
                "The ledger engine could not start.",
                NEEDS_ENGINE,
                "Press Retry. If it keeps failing, reinstall Finzytrack.",
                retryable=True,
            )
        case "stopped_often":
            return EngineWords(
                "The ledger engine stopped several times.",
                NEEDS_ENGINE,
                "Press Retry. If it keeps failing, copy the diagnostics and report a problem.",
                retryable=True,
            )
        case "incompatible":
            return EngineWords("This installation is damaged.", NEEDS_ENGINE, "Reinstall Finzytrack.", retryable=False)
        case "app_folder_missing":
            return EngineWords(
                "Finzytrack's data folder was removed or replaced while Finzytrack was open.",
                "No workspace opens until Finzytrack starts again.",
                "Quit Finzytrack and open it again.",
                retryable=False,
            )
        case "closing":  # never a boot problem (`app.boot.core.engine_problem`); worded for completeness
            return EngineWords(
                "Finzytrack is closing.", "No workspace opens.", "Open Finzytrack again.", retryable=False
            )


def not_opened_next_step(reason: str) -> str:
    """`WORKSPACE_NOT_OPENED`'s next step by reason (S0184): the boot offers no Retry yet (BL-0333), so each ends with
    opening Finzytrack again."""
    match reason:
        case "encrypted":
            return "Open Finzytrack again once the ledger no longer includes an encrypted file."
        case "number_failed" | "beancount_failed":
            return "Fix the ledger until bean-check passes, then open Finzytrack again."
        case "cache_on_share":
            return "Open Finzytrack again with its cache on a local disk."
        case "cloud_unavailable":
            return "Check that you are online and that the sync app is running, then open Finzytrack again."
        case "app_folder":
            return (
                "Move the workspace to a folder of its own, outside Finzytrack's folders. Then open Finzytrack again."
            )
        case "not_prepared":  # S0205 (W1): one generic next step (IMP-0078)
            return "Open Finzytrack again. If it happens again, copy the diagnostics and report a problem."
        case _:  # not_recorded: its own next step by the registry's answer (`not_recorded_next_step`)
            return NO_RETRY_NEXT_STEP


def not_recorded_next_step(reason: str) -> str:
    """`not_recorded`'s next step by the registry's answer (round 1, RT-F5; IMP-0078: the cause generic where it is not
    known): only a write that failed points at permission and space; a refusal (`full`, `invalid_place`,
    `key_taken`, ...) is not about either."""
    if reason == "write_failed":
        return (
            "Check that Finzytrack may write workspaces.json and that the disk has space. Then open Finzytrack again."
        )
    return NO_RETRY_NEXT_STEP
