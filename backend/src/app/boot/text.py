"""The cause sentence of a boot problem (S0173; PROCESS.md §3: the outcome exact, the cause best effort). Pure.

The registry gives each code its message, data-safety statement and next step; this adds one short sentence naming
the folder or file at fault, for readers whose first language is not English. A folder is named by its full path, a
ledger file by its name and its folder. `RECOVERY_BLOCKED` takes `recovery_text`'s screen text and `ENGINE_UNAVAILABLE`
`text.unavailable_text` (engine-jobs §11), so each situation has one wording.
"""

from __future__ import annotations

from app.boot.core import Blocked
from app.platform.engine_jobs.recovery import Blocking
from app.platform.engine_jobs.recovery_text import blocked_screen, not_recovered_screen, system_answer
from app.platform.engine_paths import folder_of, last_name
from app.workspaces.format.assess import ConfigInvalid, LedgerUnavailable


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
            return f"{path} is not a file."
        case "ledger_elsewhere":
            return f"The ledger of {path} is in another folder, and Finzytrack does not know where."
        case "unreadable":
            answer = f": {system_answer(problem.errno)}" if problem.errno is not None else ""
            return f"Finzytrack could not read {path}{answer}."


def config_invalid_cause(problem: ConfigInvalid) -> str:
    return f"Finzytrack cannot read the file {problem.path}."


def blocked_cause(problem: Blocked, workspace: str) -> str:
    """`workspace`: the display name of the journal's workspace. A journal matched to the target is the target's own
    (its lineage), so the caller passes the target folder's name until the registry gives display names (BL-0102)."""
    cause = problem.cause
    return (
        blocked_screen(cause, workspace).message if isinstance(cause, Blocking) else not_recovered_screen(cause).message
    )
