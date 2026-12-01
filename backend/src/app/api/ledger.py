"""`GET /api/w/{ws}/ledger/errors`: the open workspace's load errors, read from its mirror (S0204, BL-0126;
ARCHITECTURE.md §4.2, §9.1; CAP-NOTIFY-SERVER's server half; ADR-0015, ADR-0018, ADR-0037, ADR-0063).

The workspace gate admits the request first (`app.api.workspace`: only the open, ready workspace, by the key in the
path). The route then takes the open workspace's container (`ApiContainer.workspace`; when there is none it asks the
gate again: a switch that closed the workspace since the admission is the gate's refusal, and only a key the gate
still serves without a container is a wiring bug, `INTERNAL`; nothing is read either way) and, on one worker thread
(EP-25), reads and encodes the answer:

1. the read (`WorkspaceContainer.ledger_errors`): the generation `current.db` names, pinned once; the first `limit`
   errors in the load's order and how many there are, with that generation's `meta`, through one read-only connection;
2. **the open is asked again**: when the gate no longer serves the workspace (a switch started or closed it), the
   answer is the gate's refusal, never the data; when it serves it but through another container (A→B→A: a new open
   since), the answer is `MIRROR_UNAVAILABLE {busy}` (try again). ADR-0063 decision 1 step 3: reads end at a switch;
   this one runs to its end on its thread and only its answer is replaced;
3. a read that got nothing (`MirrorUnavailable`) is `MIRROR_UNAVAILABLE`: `busy` for SQLite out of its shared heap or
   a pinned file gone, `gone` for no published mirror or a file that is not one (logged with its reason only); no
   rebuild is queued (ADR-0015; BL-0272's limit, BL-0215's focus check);
4. the envelope, with `meta.ledger_version` of the generation the rows came from, encoded to JSON bytes on that
   thread (BL-0126: FastAPI would encode a returned model on the event loop).

`limit` is 1 to `MAX_LIMIT` (default `DEFAULT_LIMIT`), else `VALIDATION_FAILED` before anything is read. The answer
leaves out each error's `entry_json` (the notice does not show it, and it can be large). `message` and `source_file`
are ledger text: `x-ft-type: UntrustedText` in the contract (INV-09; the frontend's brand, BL-0107). Stated limit: a
message is sent whole, as Beancount wrote it; the size of an answer is bounded by `limit` rows, not by bytes. Stated
limit (S0204 verifier V2-1; owner, 2026-12-01: "State it as a limit (Recommended)"): a close and a full reopen of the
same workspace that both complete between the route's container look (none) and its second ask of the gate (open)
answer `INTERNAL` instead of a retryable answer; it needs the event loop held for seconds, and nothing is read.
"""

from __future__ import annotations

from typing import Annotated, Final

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from app.api.container import ApiContainer
from app.api.envelope import Envelope, Meta, context_of, ft_type
from app.api.scope import declare
from app.api.workspace import open_workspace, served, workspace_router
from app.mirror.files import MirrorUnavailable
from app.mirror.reader import ErrorsRead
from app.platform.errors import ErrorCode, MirrorUnavailableDetails, MirrorUnavailableReason, error
from app.platform.observability import bound_context
from app.platform.observability.events import MIRROR_READ_UNAVAILABLE
from app.workspaces.access import WorkspaceKey
from app.workspaces.containers import WorkspaceContainer, same_open

MAX_LIMIT: Final = 1000
"""The most errors one answer carries: the notice shows a few, and `total` says how many there are (a page size, not
a cache; INV-10)."""
DEFAULT_LIMIT: Final = 100


class LedgerErrorItem(BaseModel, frozen=True):
    """One error of the load: a parser, booking, validation or plugin error. `source_file` and `line_number` are null
    when Beancount gives none."""

    id: int
    source_file: Annotated[str | None, ft_type("UntrustedText")]
    line_number: int | None
    message: Annotated[str, ft_type("UntrustedText")]
    error_type: str


class LedgerErrorsData(BaseModel, frozen=True):
    """The first errors in the load's order, and how many there are in all."""

    total: int
    errors: list[LedgerErrorItem]


class NoWorkspaceContainer(RuntimeError):
    """The gate admitted a workspace that has no container: a wiring bug, answered `INTERNAL` (fail closed)."""


def unavailable_reason(unavailable: MirrorUnavailable) -> MirrorUnavailableReason:
    """A read that got nothing, as the answer's reason: `busy` may work at once, `gone` will not until a rebuild."""
    match unavailable.reason:
        case "out_of_memory" | "cannot_open":
            return "busy"
        case "not_published" | "not_a_mirror":
            return "gone"


def errors_data(read: ErrorsRead) -> LedgerErrorsData:
    """The answer's data for a read (pure)."""
    return LedgerErrorsData(
        total=read.errors.total,
        errors=[
            LedgerErrorItem(
                id=e.id,
                source_file=None if e.source_file is None else e.source_file.text,
                line_number=e.line_number,
                message=e.message.text,
                error_type=e.error_type,
            )
            for e in read.errors.errors
        ],
    )


def answer(container: ApiContainer, admitted: WorkspaceContainer, request_id: str, limit: int) -> bytes:
    """Steps 1-4 of the module's docstring, on a worker thread; raises the refusal."""
    read = admitted.ledger_errors(limit)
    served(container.workspaces.access(admitted.key), admitted.key)  # step 2: still served, else the gate's refusal
    if not same_open(container.workspace, admitted):
        raise error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails("busy"))
    if isinstance(read, MirrorUnavailable):
        with bound_context(ws=admitted.key):
            container.log(MIRROR_READ_UNAVAILABLE, reason=read.reason)  # never `detail`: SQLite's text (INV-23)
        raise error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails(unavailable_reason(read)))
    meta = Meta(
        request_id=request_id,
        workspace_id=admitted.key,
        ledger_version=read.info.ledger_version,
        config_version=None,
    )
    return Envelope(data=errors_data(read), meta=meta).model_dump_json().encode()


def ledger_router() -> APIRouter:
    router = workspace_router()

    @router.get(
        "/ledger/errors",
        openapi_extra=declare("ledger"),
        response_model=Envelope[LedgerErrorsData],
    )
    async def ledger_errors(
        request: Request,
        ws: Annotated[WorkspaceKey, Depends(open_workspace)],
        limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    ) -> Response:
        ctx = context_of(request)
        admitted = ctx.container.workspace(ws)
        if admitted is None:
            # S0204 V1: a switch's close can land between the gate and here; the gate's own refusal then, and
            # INTERNAL only while the gate still serves this key without a container (a wiring bug)
            served(ctx.container.workspaces.access(ws), ws)
            raise NoWorkspaceContainer
        body = await run_in_threadpool(answer, ctx.container, admitted, ctx.request_id, limit)
        return Response(body, media_type="application/json")

    return router
