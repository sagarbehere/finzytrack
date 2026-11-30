"""`GET /api/workspaces`: the switcher's list (S0196, BL-0342; ARCHITECTURE.md §4.2 `/api/workspaces/…` "list";
ADR-0018, ADR-0063).

Every registered workspace, the last opened first, with its key, name (the user's, else the folder's last name:
`app.boot.core.display_name`, the boot's), folder, `pinned` flag and status: `OPEN_NOW`, `AVAILABLE`,
`UNAVAILABLE` or `BLOCKED` (`app.workspaces.listing.status_of` judges it; `status_text` its words,
`app.workspaces.text.status_text`). While the app's registry is refused (S0183) the list is empty and `problem` is
the app's problem in the boot's own words (`app.api.boot.app_problem_answer`). Read-only: it writes nothing
(INV-29), takes no parameter, and answers on a worker thread (the folder looks are I/O; EP-25). An unexpected
exception is the edge's `INTERNAL`: no partial list.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from app.api.boot import AppBootProblem, app_problem_answer
from app.api.envelope import Envelope, context_of, ok
from app.api.scope import declare
from app.boot.core import display_name
from app.boot.listing import Listing
from app.workspaces.text import Status, status_text

type WorkspaceStatus = Literal["OPEN_NOW", "AVAILABLE", "UNAVAILABLE", "BLOCKED"]


class WorkspaceEntry(BaseModel, frozen=True):
    """A registered workspace in the switcher: `key` what `POST /api/workspaces/{key}/open` takes, `name` and `path`
    to show, `pinned` the user's pin, `status` and its words `status_text`."""

    key: str
    name: str
    path: str
    pinned: bool
    status: WorkspaceStatus
    status_text: str


class WorkspacesData(BaseModel, frozen=True):
    """The list, the last opened first; `problem` the app's own problem (then the list is empty)."""

    workspaces: list[WorkspaceEntry]
    problem: AppBootProblem | None


def workspaces_data(listed: Listing) -> WorkspacesData:
    """The answer for `listed` (pure)."""
    if not isinstance(listed, tuple):
        return WorkspacesData(workspaces=[], problem=app_problem_answer(listed))
    return WorkspacesData(
        workspaces=[
            WorkspaceEntry(
                key=x.row.key,
                name=display_name(x.row),  # the boot's one naming rule (EP-23; round 1, V5)
                path=x.row.folder,
                pinned=x.row.pinned,
                status=_status(x.status),
                status_text=status_text(x.status),
            )
            for x in listed
        ],
        problem=None,
    )


def _status(status: Status) -> WorkspaceStatus:
    match status:
        case "open_now":
            return "OPEN_NOW"
        case "available":
            return "AVAILABLE"
        case "unavailable":
            return "UNAVAILABLE"
        case "blocked":
            return "BLOCKED"


def workspaces_router() -> APIRouter:
    router = APIRouter()

    @router.get("/api/workspaces", openapi_extra=declare("app"))
    async def workspaces(request: Request) -> Envelope[WorkspacesData]:
        lister = context_of(request).container.listing
        return ok(request, await run_in_threadpool(lambda: workspaces_data(lister.listing())))

    return router
