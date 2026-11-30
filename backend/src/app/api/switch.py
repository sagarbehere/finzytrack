"""The switch's routes (ADR-0063 decision 1; engine-jobs §9.1, §11; ARCHITECTURE.md §4.2, §9.6; S0188, BL-0102,
BL-0154).

- `POST /api/workspaces/{key}/open` starts a switch to the registered workspace `key` (`app.boot.switching.Switcher`):
  the same route is Retry (`{"retry": true}`: a block the last recover-all left does not stop the close, recover-all
  runs again first), Back (the previous workspace's key) and Reopen (the open workspace's own key). With
  `{"confirm": "<id>"}` (S0191) it is Retry with a blocked screen's action first (Keep the files as they are now,
  Delete the kept copy, Delete it): the id of an offer of a `RECOVERY_BLOCKED` answer, refused `CONFIRMATION_CHANGED`
  before anything unless the latest recover-all still offers it; the end's `acted` says what it did. Refused before
  anything for an unknown key (`WORKSPACE_UNKNOWN`), while the boot or another switch runs (`OPEN_UNDER_WAY`),
  after the switch broke (`SWITCH_BROKEN`), and while the app's registry is refused (the boot's own code). It answers
  at once with the switch's state; the switch runs on its own thread.
- `GET /api/switch` answers the switch's state without waiting.
- `POST /api/switch/stay` is Stay (before the current workspace has closed); `POST /api/switch/cancel` cancels the
  switch's own job (after the close). Each answers the state after it: a Stay after the close, or a Cancel with no job
  of the switch's own, changes nothing, and the state shows it (the phase is still under way).
- **Broken** (S0188 round 2, fail-stop): after an unexpected exception inside the switch, every answer is phase and
  outcome `BROKEN` with "Something went wrong inside Finzytrack. The switch did not finish. Quit Finzytrack and open
  it again." and no actions; Stay and Cancel change nothing, and a new switch is refused `SWITCH_BROKEN`, until the
  app restarts.

Every answer is the table's state in words (`SwitchData`): the phase, the target and the previous workspace (their keys,
names and folders as the registry holds them), the switching text while the current workspace closes, the switch's own
job's text and whether Cancel is offered, whether Stay is offered, and the latest end with its screen's actions (Stay
and Retry before the close; Retry and Back after it), what a blocked screen's action did (`acted`), the target's phase
and problem in the boot's own words (`app.api.boot.workspace_answer`), "Switch cancelled." for a cancelled switch, and
the undone notices. The screens are slice 10's, after the owner's mock-up (ADR-0071). Keys only: no route here takes a
path or a hash (Locate and "Open folder…" are later rows; a blocked screen's action is named by its offer's id, S0191).
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Body, Path, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, StringConstraints

from app.api.boot import BootNotice, BootWorkspace, workspace_answer
from app.api.envelope import Envelope, context_of, ok
from app.api.scope import declare
from app.boot.core import WorkspaceOpened
from app.boot.switching import SwitchView
from app.platform.engine import ActOutcome
from app.platform.engine_jobs.recovery_actions import Acted, acted_text
from app.platform.engine_jobs.recovery_text import action_text
from app.platform.engine_jobs.text import SWITCH_BROKEN, SWITCH_CANCELLED
from app.workspaces.format.registry import WorkspaceKey
from app.workspaces.switch import (
    Assessing,
    Broken,
    Cancelled,
    End,
    Idle,
    NeedsUser,
    NotOpened,
    Opened,
    Opening,
    Quiescing,
    Recovering,
    Stayed,
    Target,
    actions,
)

type SwitchPhase = Literal["IDLE", "ASSESSING", "CLOSING", "RECOVERING", "OPENING", "BROKEN"]
type SwitchOutcome = Literal["OPENED", "STAYED", "NEEDS_USER", "CANCELLED", "NOT_OPENED", "BROKEN"]
type SwitchAction = Literal["stay", "retry", "back"]


class SwitchWorkspace(BaseModel, frozen=True):
    """A registered workspace: its key, its name and its folder as the registry holds them."""

    key: str
    name: str
    path: str


class SwitchJob(BaseModel, frozen=True):
    """The switch's own job (its recover-all or its open): what it shows now (§5.4) and whether Cancel would act."""

    text: str
    cancel: bool


class ActedData(BaseModel, frozen=True):
    """What the blocked screen's action of the press did (S0191; IMP-0078: exact): `outcome` `DONE`, `REFUSED`
    (nothing written by it), `NOT_DONE` (it never ran), `UNKNOWN` (it may or may not have happened); `text` the outcome
    sentence, `cause` a refusal's cause (best effort), `removes` the path a delete was to remove."""

    kind: Literal["keep", "delete_kept", "delete_created"]
    outcome: Literal["DONE", "REFUSED", "NOT_DONE", "UNKNOWN"]
    text: str
    cause: str | None
    removes: str | None


class SwitchEnd(BaseModel, frozen=True):
    """How the latest switch ended: `workspace` the target's phase and problem (none for Stay), `message` the end's
    own words ("Switch cancelled."), `actions` the screen's (Back opens `previous`), `acted` what the blocked screen's
    action pressed for this switch did (none without one)."""

    outcome: SwitchOutcome
    message: str | None
    workspace: BootWorkspace | None
    actions: list[SwitchAction]
    acted: ActedData | None


class SwitchData(BaseModel, frozen=True):
    """The switch's state (the module's docstring). `text`: the switching text while the current workspace closes;
    `stay`: Stay is offered now; `end`: the latest switch's end, while none is under way; `notices`: the undone notices
    of the latest switch's recover-all."""

    phase: SwitchPhase
    target: SwitchWorkspace | None
    previous: SwitchWorkspace | None
    text: str | None
    job: SwitchJob | None
    stay: bool
    end: SwitchEnd | None
    notices: list[BootNotice]


class OpenRequest(BaseModel, frozen=True):
    """`retry`: the user's Retry; `confirm`: the id of a blocked screen's offer (`RecoveryOffer.confirm`), a Retry
    with that action first (the module's docstring). No path and no hash: the action is the server's own report's."""

    retry: bool = False
    confirm: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")] | None = None


def acted_data(acted: Acted | None) -> ActedData | None:
    """The press's action outcome in words (pure)."""
    if acted is None:
        return None
    cause = None
    if acted.outcome == "refused":
        cause = action_text(ActOutcome("refused", acted.reason, None, None, None))
    return ActedData(
        kind=acted.kind,
        outcome=_acted_outcome(acted),
        text=acted_text(acted),
        cause=cause,
        removes=acted.removes,
    )


def _acted_outcome(acted: Acted) -> Literal["DONE", "REFUSED", "NOT_DONE", "UNKNOWN"]:
    match acted.outcome:
        case "done":
            return "DONE"
        case "refused":
            return "REFUSED"
        case "not_done":
            return "NOT_DONE"
        case "unknown":
            return "UNKNOWN"


def _workspace(t: Target | None) -> SwitchWorkspace | None:
    return None if t is None else SwitchWorkspace(key=t.key, name=t.name, path=t.folder)


def _end(target: Target, end: End) -> tuple[SwitchOutcome, str | None, BootWorkspace | None]:
    match end:
        case Opened(key=key, mirror=mirror, recorded=recorded):
            return "OPENED", None, workspace_answer(target.folder, WorkspaceOpened(key, mirror, recorded), None)
        case Stayed():
            return "STAYED", None, None
        case NeedsUser(problem=problem):
            return "NEEDS_USER", None, workspace_answer(target.folder, problem, None, target.key)
        case Cancelled():
            return "CANCELLED", SWITCH_CANCELLED, None
        case NotOpened(problem=problem, engine=engine):
            return "NOT_OPENED", None, workspace_answer(target.folder, problem, engine, target.key)


def switch_data(view: SwitchView) -> SwitchData:
    """The answer for `view` (pure)."""
    phase = view.state.phase
    job = None if view.job is None else SwitchJob(text=view.job.text, cancel=view.job.cancel)
    match phase:
        case Idle(last=None):
            return SwitchData(
                phase="IDLE", target=None, previous=None, text=None, job=None, stay=False, end=None, notices=[]
            )
        case Idle(last=last) if last is not None:
            outcome, message, workspace = _end(last.target, last.end)
            end = SwitchEnd(
                outcome=outcome,
                message=message,
                workspace=workspace,
                actions=sorted(actions(last)),
                acted=acted_data(last.acted),
            )
            return SwitchData(
                phase="IDLE",
                target=_workspace(last.target),
                previous=_workspace(last.previous),
                text=None,
                job=None,
                stay=False,
                end=end,
                notices=[BootNotice(key="recovery.undone", text=t) for t in last.notices],
            )
        case Assessing() | Quiescing():
            name: SwitchPhase = "ASSESSING" if isinstance(phase, Assessing) else "CLOSING"
            return SwitchData(
                phase=name,
                target=_workspace(phase.target),
                previous=_workspace(phase.previous),
                text=view.closing_text,
                job=None,
                stay=True,
                end=None,
                notices=[],
            )
        case Recovering() | Opening():
            notices = phase.notices if isinstance(phase, Opening) else ()
            return SwitchData(
                phase="RECOVERING" if isinstance(phase, Recovering) else "OPENING",
                target=_workspace(phase.target),
                previous=_workspace(phase.previous),
                text=None,
                job=job,
                stay=False,
                end=None,
                notices=[BootNotice(key="recovery.undone", text=t) for t in notices],
            )
        case Broken(target=target, previous=previous, notices=notices, acted=acted):
            return SwitchData(
                phase="BROKEN",
                target=_workspace(target),
                previous=_workspace(previous),
                text=None,
                job=None,
                stay=False,
                end=SwitchEnd(
                    outcome="BROKEN", message=SWITCH_BROKEN, workspace=None, actions=[], acted=acted_data(acted)
                ),
                notices=[BootNotice(key="recovery.undone", text=t) for t in notices],
            )
        case _:  # pragma: no cover (the phases are closed)
            msg = f"not a switch phase: {phase!r}"
            raise TypeError(msg)


def switch_router() -> APIRouter:
    router = APIRouter()

    @router.post("/api/workspaces/{key}/open", openapi_extra=declare("app", "config"))
    async def open_workspace(
        request: Request,
        key: Annotated[WorkspaceKey, Path()],
        body: Annotated[OpenRequest | None, Body()] = None,
    ) -> Envelope[SwitchData]:
        switch = context_of(request).container.switch
        retry = body is not None and body.retry
        confirm = None if body is None else body.confirm
        view = await run_in_threadpool(lambda: switch.request(key, retry=retry, confirm=confirm))
        return ok(request, await run_in_threadpool(switch_data, view))

    @router.get("/api/switch", openapi_extra=declare("app"))
    async def switch_state(request: Request) -> Envelope[SwitchData]:
        switch = context_of(request).container.switch
        return ok(request, await run_in_threadpool(lambda: switch_data(switch.view())))

    @router.post("/api/switch/stay", openapi_extra=declare("app"))
    async def stay(request: Request) -> Envelope[SwitchData]:
        switch = context_of(request).container.switch
        return ok(request, await run_in_threadpool(lambda: switch_data(switch.stay())))

    @router.post("/api/switch/cancel", openapi_extra=declare("app"))
    async def cancel(request: Request) -> Envelope[SwitchData]:
        switch = context_of(request).container.switch
        return ok(request, await run_in_threadpool(lambda: switch_data(switch.cancel())))

    return router
