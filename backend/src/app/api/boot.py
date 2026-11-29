"""`GET /api/boot`: the boot's state (ADR-0019: "`GET /api/boot` answers before the app is ready"; ARCHITECTURE.md
§4.2; L10-09, L10-13; S0173).

It reads the boot's published state (`app.boot.sequence.Boot.state`, one reference) and words it on a worker thread
(EP-25): no I/O, no wait for the boot, no engine call, so it answers from the first request on, while the boot's
recover-all runs. Every problem is the
registry's entry for its code (message, data-safety statement, next step, retryable; ARCHITECTURE.md §6.1, EP-27),
the cause sentence of `app.boot.text` naming the folder or file, and the code's typed details; `app.boot.text` also
gives `LEDGER_UNAVAILABLE` its next step by reason, `RECOVERY_BLOCKED {not_listed}` its own outcome and the boot's
`ENGINE_UNAVAILABLE` all its words (S0173 round 1, F2, F3, F8): the same codes and
details the open's route raises (BL-0102, BL-0154), so the frontend presents both one way. The screens are ADR-0071's
mock-up first; the states and texts are listed in the S0173 journal. The app's own problem (S0183, BL-0341: a workspace
registry this app may not write) is `app.problem`, worded the same way (`app.boot.text.app_problem_cause`); no
workspace is assessed then.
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
    Recovering,
    app_phase,
)
from app.boot.text import (
    NO_RETRY_NEXT_STEP,
    NOT_CHECKED,
    app_problem_cause,
    blocked_cause,
    boot_engine_words,
    config_invalid_cause,
    not_checked_cause,
    unavailable_cause,
    unavailable_next_step,
)
from app.platform.engine_jobs.recovery import Blocking, NotRecovered
from app.platform.engine_jobs.recovery_text import not_recovered_screen
from app.platform.errors import (
    AppConfigInvalidDetails,
    AppConfigUnreadableDetails,
    EngineUnavailableDetails,
    ErrorCode,
    ErrorSpec,
    LedgerUnavailableDetails,
    NewerAppStateDetails,
    NewerWorkspaceDetails,
    RecoveryBlockedDetails,
    WsConfigInvalidDetails,
    spec_for,
)
from app.workspaces.format.assess import ConfigInvalid, LedgerUnavailable, Newer, Openable

type WorkspacePhase = Literal["READY", "LEDGER_UNAVAILABLE", "WS_CONFIG_INVALID", "NEWER_WORKSPACE", "RECOVERY_BLOCKED"]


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


class RecoveryBlockedProblem(_Problem, frozen=True):
    code: Literal["RECOVERY_BLOCKED"]
    details: RecoveryBlockedDetails


class EngineUnavailableProblem(_Problem, frozen=True):
    code: Literal["ENGINE_UNAVAILABLE"]
    details: EngineUnavailableDetails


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
    LedgerUnavailableProblem | WsConfigInvalidProblem | NewerWorkspaceProblem | RecoveryBlockedProblem,
    Field(discriminator="code"),
]


class AppBoot(BaseModel, frozen=True):
    """The app's phase (ADR-0019 `assess_app`), its version, and its own problem when the phase is one (S0183: a
    refused workspace registry; no workspace is assessed then)."""

    phase: AppPhase
    version: str
    problem: AppBootProblem | None


class BootWorkspace(BaseModel, frozen=True):
    """The workspace the boot was asked to open: its folder's name and path, its phase, and the problem when it cannot
    open (`READY`: none)."""

    name: str
    path: str
    phase: WorkspacePhase
    problem: WorkspaceProblem | None


class BootData(BaseModel, frozen=True):
    """The boot's answer. `engine` is the boot's own engine problem: what its recover-all met, kept until the boot runs
    again; null means the boot met none, not that an engine runs now. The live engine status is `GET /health`'s
    `engine` (BL-0094, S0177)."""

    app: AppBoot
    workspace: BootWorkspace | None
    engine: EngineUnavailableProblem | None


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


def _workspace(target: str, end: object, engine: EngineUnavailableDetails | None) -> BootWorkspace:
    name = PurePath(target).name or target
    problem: WorkspaceProblem | None
    match end:
        case Openable():
            phase: WorkspacePhase = "READY"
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
            else:  # nobody knows whether an unfinished change exists: never "could not be undone" (round 1, F2)
                details = RecoveryBlockedDetails("not_listed", cause.folder, None)
                parts["message"] = NOT_CHECKED
                parts |= _not_checked_follows(cause, engine)
            problem = RecoveryBlockedProblem.model_validate(parts | {"details": details})
        case _:  # pragma: no cover (the end's union is closed)
            msg = f"not a boot end: {end!r}"
            raise TypeError(msg)
    return BootWorkspace(name=name, path=target, phase=phase, problem=problem)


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


def _app_problem(problem: AppProblem) -> AppBootProblem:
    """The app's problem: the registry's words for its code, the cause naming the file, and its details (S0183)."""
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
        phase=app_phase(state), version=version, problem=_app_problem(problem) if problem is not None else None
    )
    match state:
        case Recovering():
            return BootData(app=app, workspace=None, engine=None)
        case Ended(target=target, workspace=end, engine=engine):
            workspace = _workspace(target, end, engine) if target is not None and end is not None else None
            return BootData(app=app, workspace=workspace, engine=_engine(engine) if engine is not None else None)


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
