"""`GET /api/boot`: the boot's state (ADR-0019: "`GET /api/boot` answers before the app is ready"; ARCHITECTURE.md
§4.2; L10-09, L10-13; S0173).

It reads the boot's published state (`app.boot.sequence.Boot.state`, one reference) and words it on a worker thread
(EP-25): no I/O, no wait for the boot, no engine call, so it answers from the first request on, while the boot's
recover-all runs. Every problem is the
registry's entry for its code (message, data-safety statement, next step, retryable; ARCHITECTURE.md §6.1, EP-27),
the cause sentence of `app.boot.text` naming the folder or file, and the code's typed details; `app.boot.text` also
gives `LEDGER_UNAVAILABLE` its next step by reason, `RECOVERY_BLOCKED {not_listed}` its own outcome and the boot's
`ENGINE_UNAVAILABLE` all its words (S0173 round 1, F2, F3, F8): the same codes and
details the open's route raises (BL-0102, BL-0154), so the frontend presents both one way. A blocking journal's
`RECOVERY_BLOCKED` also carries its screen's `actions`, what the try saw (`files`) and the `offers` the user may confirm
(S0191, `app.platform.engine_jobs.recovery_actions`), pressed through the switch's route. The screens are ADR-0071's
mock-up first; the states and texts are listed in the S0173 journal. The app's own problem (S0183, BL-0341: a workspace
registry this app may not write) is `app.problem`, worded the same way (`app.boot.text.app_problem_cause`); no
workspace is assessed then.

**The open** (S0184, BL-0154): while the target opens, the workspace's phase is `OPENING` (the app `APP_READY`); it
ends `READY` (open; no `WARMING` since S0205), or `NOT_OPENED` with the open's problem: the registry's
words for the open's own code (`LEDGER_CHANGING`, `WRITES_PAUSED`, `INTERNAL`, the job's `ENGINE_STOPPED`,
`ENGINE_UNAVAILABLE` or `JOB_CANCELLED`), or `WORKSPACE_NOT_OPENED {reason, path, line, errno}` with its cause by
reason (`app.platform.engine_jobs.text`) and its next step (`app.boot.text.not_opened_next_step`; for `not_recorded`
`not_recorded_next_step`, by the registry's answer: round 1, RT-F5). No cause says the
ledger files are unchanged: recover-all may have undone a save before the open. `notices` carries the undone notices
(`msg:recovery.undone`), in every state after recover-all.
"""

from __future__ import annotations

from pathlib import PurePath
from typing import Annotated, Literal

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.api.envelope import Envelope, context_of, ok
from app.api.scope import declare
from app.boot.core import (
    AppConfigInvalid,
    AppConfigUnreadable,
    AppPhase,
    AppProblem,
    Blocked,
    BootState,
    Ended,
    NewerAppState,
    NotRecorded,
    OpenFailed,
    OpenFailure,
    Opening,
    Recovering,
    WorkspaceOpened,
    app_phase,
)
from app.boot.text import (
    NO_RETRY_NEXT_STEP,
    NOT_CHECKED,
    UNKNOWN_WORKSPACE,
    app_problem_cause,
    blocked_cause,
    boot_engine_words,
    config_invalid_cause,
    not_checked_cause,
    not_opened_next_step,
    not_recorded_next_step,
    unavailable_cause,
    unavailable_next_step,
)
from app.platform.engine_jobs import save_text
from app.platform.engine_jobs import text as job_text
from app.platform.engine_jobs.opening import (
    CacheOnShare,
    CloudOnly,
    EncryptedFile,
    HoldsAppFolder,
    NotLoadable,
    NotOpened,
    NotPrepared,
)
from app.platform.engine_jobs.recovery import KEEP_NOT_DONE, Blocking, NotRecovered
from app.platform.engine_jobs.recovery_actions import offer_text, offers
from app.platform.engine_jobs.recovery_text import KEEP_NOT_DONE_NEXT_STEP, blocked_screen, not_recovered_screen
from app.platform.engine_jobs.save_text import DriveNoticeKey, drive_notices
from app.platform.engine_jobs.scheduler import Failed
from app.platform.errors import (
    AppConfigInvalidDetails,
    AppConfigUnreadableDetails,
    EngineStoppedDetails,
    EngineUnavailableDetails,
    ErrorCode,
    ErrorSpec,
    JobCancelledDetails,
    LedgerUnavailableDetails,
    NewerAppStateDetails,
    NewerWorkspaceDetails,
    RecoveryBlockedDetails,
    WorkspaceNotOpenedDetails,
    WritesPausedDetails,
    WsConfigInvalidDetails,
    spec_for,
)
from app.workspaces.format.assess import ConfigInvalid, LedgerUnavailable, Newer, Openable

type WorkspacePhase = Literal[
    "OPENING",
    "READY",
    "NOT_OPENED",
    "LEDGER_UNAVAILABLE",
    "WS_CONFIG_INVALID",
    "NEWER_WORKSPACE",
    "RECOVERY_BLOCKED",
]


class _Problem(BaseModel, frozen=True):
    message: str
    data_safe: bool
    next_step: str
    retryable: bool
    cause: str | None


class LedgerUnavailableProblem(_Problem, frozen=True):
    code: Literal["LEDGER_UNAVAILABLE"]
    details: LedgerUnavailableDetails


class WsConfigInvalidProblem(_Problem, frozen=True):
    code: Literal["WS_CONFIG_INVALID"]
    details: WsConfigInvalidDetails


class NewerWorkspaceProblem(_Problem, frozen=True):
    code: Literal["NEWER_WORKSPACE"]
    details: NewerWorkspaceDetails


type ScreenAction = Literal["retry", "stay_or_back", "keep", "show_both", "delete_kept", "show_it", "delete_created"]


class RecoveryOffer(BaseModel, frozen=True):
    """An action of the blocked screen the user may confirm (S0191): `text` its confirmation, `removes` the full path a
    delete removes (null for Keep), `confirm` the id `POST /api/workspaces/{key}/open` takes to run it."""

    kind: Literal["keep", "delete_kept", "delete_created"]
    text: str
    removes: str | None
    confirm: str


class SeenEntry(BaseModel, frozen=True):
    """What stands at a path now: its kind (`file`, `dir`, `link`, `other`) and size; null when nothing does."""

    kind: str
    size: int | None


class KeptCopy(BaseModel, frozen=True):
    path: str
    now: SeenEntry


class BlockedFile(BaseModel, frozen=True):
    """A file the blocking journal names, as its try saw it (Show both, Show it): `created` the save was creating it,
    `reachable` its folder was looked into, `now` what stands there, `kept` the kept copies beside it."""

    path: str
    created: bool
    reachable: bool
    now: SeenEntry | None
    kept: list[KeptCopy]


class RecoveryBlockedProblem(_Problem, frozen=True):
    """`actions` the screen's (named, not worded: `app.platform.engine_jobs.recovery_text`), `offers` the actions
    the user may confirm, `files` what the try saw; all empty when no journal is known (a run that never listed, a
    folder that could not be listed: Retry only)."""

    code: Literal["RECOVERY_BLOCKED"]
    details: RecoveryBlockedDetails
    actions: list[ScreenAction]
    offers: list[RecoveryOffer]
    files: list[BlockedFile]


class EngineUnavailableProblem(_Problem, frozen=True):
    code: Literal["ENGINE_UNAVAILABLE"]
    details: EngineUnavailableDetails


class LedgerChangingProblem(_Problem, frozen=True):
    code: Literal["LEDGER_CHANGING"]
    details: None


class WritesPausedProblem(_Problem, frozen=True):
    code: Literal["WRITES_PAUSED"]
    details: WritesPausedDetails


class InternalProblem(_Problem, frozen=True):
    code: Literal["INTERNAL"]
    details: None


class EngineStoppedProblem(_Problem, frozen=True):
    code: Literal["ENGINE_STOPPED"]
    details: EngineStoppedDetails


class JobCancelledProblem(_Problem, frozen=True):
    code: Literal["JOB_CANCELLED"]
    details: JobCancelledDetails


class WorkspaceNotOpenedProblem(_Problem, frozen=True):
    code: Literal["WORKSPACE_NOT_OPENED"]
    details: WorkspaceNotOpenedDetails


class AppConfigInvalidProblem(_Problem, frozen=True):
    code: Literal["APP_CONFIG_INVALID"]
    details: AppConfigInvalidDetails


class NewerAppStateProblem(_Problem, frozen=True):
    code: Literal["NEWER_APP_STATE"]
    details: NewerAppStateDetails


class AppConfigUnreadableProblem(_Problem, frozen=True):
    code: Literal["APP_CONFIG_UNREADABLE"]
    details: AppConfigUnreadableDetails


type AppBootProblem = Annotated[
    AppConfigInvalidProblem | NewerAppStateProblem | AppConfigUnreadableProblem, Field(discriminator="code")
]


type WorkspaceProblem = Annotated[
    LedgerUnavailableProblem
    | WsConfigInvalidProblem
    | NewerWorkspaceProblem
    | RecoveryBlockedProblem
    | LedgerChangingProblem
    | WritesPausedProblem
    | InternalProblem
    | EngineStoppedProblem
    | EngineUnavailableProblem
    | JobCancelledProblem
    | WorkspaceNotOpenedProblem,
    Field(discriminator="code"),
]


class AppBoot(BaseModel, frozen=True):
    """The app's phase (ADR-0019 `assess_app`), its version, and its own problem when the phase is one (S0183: a
    refused workspace registry; no workspace is assessed then)."""

    phase: AppPhase
    version: str
    problem: AppBootProblem | None


class DriveNotice(BaseModel, frozen=True):
    """A notice the open of a workspace asks the band to show (S0212, BL-0166): `key` §11's key without `msg:`, `text`
    its words (`app.platform.engine_jobs.save_text.drive_notices`)."""

    key: DriveNoticeKey
    text: str


class BootWorkspace(BaseModel, frozen=True):
    """The workspace the boot was asked to open: its folder's name and path, its registry `key` (null while the registry
    does not know the folder, and while it opens; S0195: the screens name it in a press, `POST
    /api/workspaces/{key}/open`, as Retry or a blocked screen's action), its phase, and the problem when it cannot open
    (`READY`: none). `drive_notices` (S0212): when `READY`, one per notice the drives of its ledger's folders call for
    (saves there are best effort, engine-jobs §6.8, §11), in order; otherwise none."""

    name: str
    path: str
    key: str | None
    phase: WorkspacePhase
    problem: WorkspaceProblem | None
    drive_notices: list[DriveNotice]


class BootNotice(BaseModel, frozen=True):
    """A notice for the notice band (S0184): `key` the text's key in §11, `text` its words."""

    key: Literal["recovery.undone"]
    text: str


class BootData(BaseModel, frozen=True):
    """The boot's answer. `engine` is the boot's own engine problem: what its recover-all met, kept until the boot runs
    again; null means the boot met none, not that an engine runs now. The live engine status is `GET /health`'s
    `engine` (BL-0094, S0177). `notices`: one per workspace whose interrupted save the boot's recover-all undid."""

    app: AppBoot
    workspace: BootWorkspace | None
    engine: EngineUnavailableProblem | None
    notices: list[BootNotice]


def _spec(code: ErrorCode) -> ErrorSpec:
    spec = spec_for(code)
    if spec is None:  # pragma: no cover (ErrorCode and the registry are held equal by a test)
        raise LookupError(code)
    return spec


def _parts(code: ErrorCode, cause: str | None) -> dict[str, object]:
    spec = _spec(code)
    return {
        "code": str(code),
        "message": spec.message,
        "data_safe": spec.data_safe,
        "next_step": spec.next_step,
        "retryable": spec.retryable,
        "cause": cause,
    }


def workspace_answer(
    target: str, end: object, engine: EngineUnavailableDetails | None, key: str | None = None
) -> BootWorkspace:
    """The workspace part of an answer (the boot's, and a switch's end, S0188): its phase and its problem in the
    registry's words. `key`: the target's registry key, to which a blocked screen's offers are bound (S0191 round 1
    V1); None (a folder the registry does not know) offers none, since no press could name it. An opened target's key is
    the open's own (`WorkspaceOpened.key`, a registry key; S0195), and its drive notices are its open's
    (`WorkspaceOpened.drives`, S0212)."""
    name = PurePath(target).name or target
    named = end.key if isinstance(end, WorkspaceOpened) else key
    problem: WorkspaceProblem | None
    match end:
        case "OPENING":
            phase: WorkspacePhase = "OPENING"
            problem = None
        case WorkspaceOpened():
            phase = "READY"
            problem = None
        case OpenFailed(cause=cause):
            phase = "NOT_OPENED"
            problem = _open_problem(cause)
        case Openable():  # pragma: no cover (an openable target is opened; a boot without an opener only)
            phase = "READY"
            problem = None
        case LedgerUnavailable(reason=reason, path=path, errno=number):
            phase = "LEDGER_UNAVAILABLE"
            problem = LedgerUnavailableProblem.model_validate(
                _parts(ErrorCode.LEDGER_UNAVAILABLE, unavailable_cause(end))
                | {
                    "next_step": unavailable_next_step(reason),
                    "details": LedgerUnavailableDetails(reason, path, number),
                }
            )
        case ConfigInvalid(reason=reason, path=path, field=field):
            phase = "WS_CONFIG_INVALID"
            problem = WsConfigInvalidProblem.model_validate(
                _parts(ErrorCode.WS_CONFIG_INVALID, config_invalid_cause(end))
                | {"details": WsConfigInvalidDetails(reason, path, field)}
            )
        case Newer(format=fmt, min_reader=min_reader):
            phase = "NEWER_WORKSPACE"
            problem = NewerWorkspaceProblem.model_validate(
                _parts(ErrorCode.NEWER_WORKSPACE, None) | {"details": NewerWorkspaceDetails(fmt, min_reader)}
            )
        case Blocked(cause=cause):
            phase = "RECOVERY_BLOCKED"
            parts = _parts(ErrorCode.RECOVERY_BLOCKED, blocked_cause(end, name))
            if isinstance(cause, Blocking):
                details = RecoveryBlockedDetails(cause.reason, cause.path, cause.journal.workspace_key)
                parts |= _blocked_screen(cause, name if cause.journal.readable else UNKNOWN_WORKSPACE, key)
                if cause.cause == KEEP_NOT_DONE:  # round 1 V3: never "press Retry" as the way on after a Keep
                    parts["next_step"] = KEEP_NOT_DONE_NEXT_STEP
            else:  # nobody knows whether an unfinished change exists: never "could not be undone" (round 1, F2)
                details = RecoveryBlockedDetails("not_listed", cause.folder, None)
                parts["message"] = NOT_CHECKED
                parts |= _not_checked_follows(cause, engine)
                parts |= {"actions": list(not_recovered_screen(cause).actions), "offers": [], "files": []}
            problem = RecoveryBlockedProblem.model_validate(parts | {"details": details})
        case _:  # pragma: no cover (the end's union is closed)
            msg = f"not a boot end: {end!r}"
            raise TypeError(msg)
    told = drive_notices(end.drives, windows=save_text.on_windows()) if isinstance(end, WorkspaceOpened) else []
    notices = [DriveNotice(key=k, text=t) for k, t in told]
    return BootWorkspace(name=name, path=target, key=named, phase=phase, problem=problem, drive_notices=notices)


def _blocked_screen(b: Blocking, workspace: str, key: str | None) -> dict[str, object]:
    """S0191: the blocked screen's actions, its offers with their confirmations and ids (bound to the target's `key`;
    none without one), and what the try saw."""
    offered = [
        RecoveryOffer(kind=o.kind, text=offer_text(o, b, workspace), removes=o.removes, confirm=o.confirm)
        for o in (offers(b, key) if key is not None else ())
    ]
    files = [
        BlockedFile(
            path=i.path,
            created=i.created,
            reachable=i.reachable,
            now=None if i.now is None else SeenEntry(kind=i.now.kind, size=i.now.size),
            kept=[KeptCopy(path=k.path, now=SeenEntry(kind=k.seen.kind, size=k.seen.size)) for k in i.kept],
        )
        for i in b.inspection or ()
    ]
    return {"actions": list(blocked_screen(b, workspace).actions), "offers": offered, "files": files}


def _open_problem(cause: OpenFailure) -> WorkspaceProblem:
    """The open's failure in the registry's words for its code (the module's docstring)."""
    match cause:
        case NotOpened(error=err) | Failed(error=err):
            return _coded_problem(ErrorCode(err.code), err.details)
        case EncryptedFile(path=path):
            return _not_opened("encrypted", job_text.encrypted_cause(path), path)
        case NotLoadable(why=why, path=path, line=line):
            return _not_opened(why, job_text.not_loadable_cause(path, line), path, line)
        case NotPrepared():  # S0205 (W1): one generic cause; the log names which (IMP-0078)
            return _not_opened("not_prepared", job_text.not_prepared_cause(), None)
        case CacheOnShare(folder=folder):
            return _not_opened("cache_on_share", job_text.cache_on_share_cause(folder), folder)
        case CloudOnly(path=path):
            return _not_opened("cloud_unavailable", job_text.cloud_unavailable_cause(path), path)
        case HoldsAppFolder(folder=folder):
            return _not_opened("app_folder", job_text.app_folder_cause(folder), folder)
        case NotRecorded(reason=reason, errno=number):
            said = job_text.not_recorded_cause(number)
            return _not_opened("not_recorded", said, None, None, number, not_recorded_next_step(reason))


def _coded_problem(code: ErrorCode, details: object) -> WorkspaceProblem:
    """An open or job error with the registry's words; the engine's own texts as the cause where they say more."""
    match code, details:
        case ErrorCode.LEDGER_CHANGING, _:
            return LedgerChangingProblem.model_validate(_parts(code, None) | {"details": None})
        case ErrorCode.WRITES_PAUSED, WritesPausedDetails():
            return WritesPausedProblem.model_validate(_parts(code, None) | {"details": details})
        case ErrorCode.ENGINE_STOPPED, EngineStoppedDetails():
            # S0210 (BL-0236, BL-0237): an open's engine that died while it read the ledger may have died on the
            # ledger itself (Beancount's C parser, a plugin's exit): the open's own cause; E4's for a SIGKILL.
            cause = (
                job_text.stopped_text(details) if details.reason == "killed_by_system" else job_text.OPEN_STOPPED_CAUSE
            )
            return EngineStoppedProblem.model_validate(_parts(code, cause) | {"details": details})
        case ErrorCode.ENGINE_UNAVAILABLE, EngineUnavailableDetails():
            # The reason's words, as the API edge's envelope has them (S0203 round 1, V1): the cause says what
            # happened, the next step and Retry are the reason's own; the data-safe sentence is the window's, from
            # `data_safe`, never in the text. S0210: after three quick deaths the next open is refused
            # `stopped_often` before any engine starts; it keeps the open's cause after its message.
            words = job_text.unavailable_words(details)
            said = words.message
            if details.reason == "stopped_often":
                said = f"{said} {job_text.OPEN_STOPPED_CAUSE}"
            parts = _parts(code, said) | {"next_step": words.next_step, "retryable": words.retryable}
            return EngineUnavailableProblem.model_validate(parts | {"details": details})
        case ErrorCode.JOB_CANCELLED, JobCancelledDetails():
            return JobCancelledProblem.model_validate(_parts(code, None) | {"details": details})
        case _:  # INTERNAL, and any code the open does not give: never a word it did not mean
            return InternalProblem.model_validate(_parts(ErrorCode.INTERNAL, None) | {"details": None})


def _not_opened(
    reason: str,
    cause: str,
    path: str | None,
    line: int | None = None,
    number: int | None = None,
    next_step: str | None = None,
) -> WorkspaceNotOpenedProblem:
    step = not_opened_next_step(reason) if next_step is None else next_step
    parts = _parts(ErrorCode.WORKSPACE_NOT_OPENED, cause) | {"next_step": step}
    details = WorkspaceNotOpenedDetails(reason, path, line, number)  # pyright: ignore[reportArgumentType]
    return WorkspaceNotOpenedProblem.model_validate(parts | {"details": details})


def _not_checked_follows(cause: NotRecovered, engine: EngineUnavailableDetails | None) -> dict[str, object]:
    """S0173 round 2 (R2-F1; owner, 2026-11-29: "Follow the engine (Recommended)"): when the saves could not be checked
    because of the engine, the problem takes the engine problem's Retry flag and next step, so one answer never offers
    Retry beside "Reinstall Finzytrack" or "Quit and open it again". A run that never listed for another reason the
    screen cannot retry (the platform refusal) offers no Retry either."""
    if engine is not None:
        words = boot_engine_words(engine)
        out: dict[str, object] = {"retryable": words.retryable, "next_step": words.next_step}
        if not words.retryable:
            out["cause"] = not_checked_cause(cause)
        return out
    if "retry" not in not_recovered_screen(cause).actions:
        return {"retryable": False, "next_step": NO_RETRY_NEXT_STEP}
    return {}


def app_problem_answer(problem: AppProblem) -> AppBootProblem:
    """The app's problem: the registry's words for its code, the cause naming the file, and its details (S0183; also
    the switcher list's answer while the registry is refused, S0196)."""
    match problem:
        case AppConfigInvalid(path=path, reason=reason, field=field):
            return AppConfigInvalidProblem.model_validate(
                _parts(ErrorCode.APP_CONFIG_INVALID, app_problem_cause(problem))
                | {"details": AppConfigInvalidDetails(reason, path, field)}
            )
        case NewerAppState(path=path, format=fmt, min_reader=min_reader):
            return NewerAppStateProblem.model_validate(
                _parts(ErrorCode.NEWER_APP_STATE, app_problem_cause(problem))
                | {"details": NewerAppStateDetails(fmt, min_reader, path)}
            )
        case AppConfigUnreadable(path=path, errno=number):
            return AppConfigUnreadableProblem.model_validate(
                _parts(ErrorCode.APP_CONFIG_UNREADABLE, app_problem_cause(problem))
                | {"details": AppConfigUnreadableDetails(path, number)}
            )


def boot_data(state: BootState, version: str) -> BootData:
    """The answer for `state` (pure)."""
    problem = state.app if isinstance(state, Ended) else None
    app = AppBoot(
        phase=app_phase(state), version=version, problem=app_problem_answer(problem) if problem is not None else None
    )
    match state:
        case Recovering():
            return BootData(app=app, workspace=None, engine=None, notices=[])
        case Opening(target=target, notices=notices):
            return BootData(
                app=app, workspace=workspace_answer(target, "OPENING", None), engine=None, notices=_notices(notices)
            )
        case Ended(target=target, workspace=end, engine=engine, notices=notices, key=key):
            workspace = workspace_answer(target, end, engine, key) if target is not None and end is not None else None
            return BootData(
                app=app,
                workspace=workspace,
                engine=_engine(engine) if engine is not None else None,
                notices=_notices(notices),
            )


def _notices(texts: tuple[str, ...]) -> list[BootNotice]:
    return [BootNotice(key="recovery.undone", text=t) for t in texts]


def _engine(details: EngineUnavailableDetails) -> EngineUnavailableProblem:
    """The boot's engine problem, in the boot's own words (`app.boot.text.boot_engine_words`, round 1 F3): the
    running session's texts would claim what the boot cannot know."""
    words = boot_engine_words(details)
    return EngineUnavailableProblem(
        code="ENGINE_UNAVAILABLE",
        message=words.message,
        data_safe=False,  # recover-all never ran: nothing was checked
        next_step=words.next_step,
        retryable=words.retryable,
        cause=words.cause,
        details=details,
    )


def boot_router() -> APIRouter:
    router = APIRouter()

    @router.get("/api/boot", openapi_extra=declare("app"))
    async def boot(request: Request) -> Envelope[BootData]:
        container = context_of(request).container
        # the words are built on a worker thread (EP-25: the loop only awaits); the state is one reference, read here
        data = await run_in_threadpool(boot_data, container.boot.state(), container.app_version)
        return ok(request, data)

    return router
