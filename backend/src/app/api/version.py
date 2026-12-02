"""`GET /api/w/{ws}/version`: the focus check (S0205, BL-0215; ADR-0037, ADR-0015, ADR-0054; ARCHITECTURE.md §4.2,
§9.1 step 5; engine-jobs §2, §7, §11). The owner's pick of 2026-12-01: "F2: on focus and ⌘R (Recommended)".

The frontend asks it when the window gains focus and on ⌘R or Refresh (BL-0323, S0206: `app/focusCheck.ts`): has the
ledger changed on disk since the published generation was built (an edit in Fava or an editor)? The workspace gate
admits the request first (`app.api.workspace`), then, on one worker thread (EP-25):

1. the open workspace's container checks (`WorkspaceContainer.check_version`): it pins the published generation and
   queues a waited-for `rebuild` from its stamp, which the engine answers `fresh` (nothing changed: nothing is loaded)
   or by loading and publishing a newer generation. The answer's `ledger_version` is the engine's, never the pin's.
   Requests join (`CheckJoin`, S0205 verifier V1): one asked while another's job has not started gets that one's
   answer and holds no worker thread while it waits, so a burst of checks never takes the pool every route shares;
2. **the open is asked again**, as the read route does (`app.api.ledger`): when the gate no longer serves the workspace
   (a switch started or closed it; the quiesce ended or dropped the check's job) the answer is the gate's refusal;
   when it serves it through another container (A→B→A), or serves this very open again after a Stay while the job
   was ended `WORKSPACE_NOT_OPEN` by the quiesce (V4), the answer is `MIRROR_UNAVAILABLE {busy}` (try again);
3. the answer: `{ledger_version}` with the same `meta.ledger_version`; or the job's error: `LEDGER_CHANGING` after 3
   tries, `WRITES_PAUSED {unfinished_save}`, `MIRROR_NOT_UPDATED {reason, path, line}` when the ledger changed and the
   app's copy could not be updated (its cause and next step by reason, `text.not_updated_words`), the queue's own
   (`ENGINE_QUEUE_FULL`, `ENGINE_STOPPED`, `ENGINE_UNAVAILABLE`, `JOB_CANCELLED`, `WORKSPACE_NOT_OPEN`), `INTERNAL`
   for an answer that does not hold together; `MIRROR_UNAVAILABLE {gone}` when there is no published generation or
   its stamp names no root (nothing queued), or when the check's job finds the stamp's root another file than the
   open's by the engine's identity (`rebuild.check_work`, `other_ledger`: nothing rebuilt; S0205 Q1); logged
   `no_usable_stamp` (BL-0272); `{busy}` when the pinned file could not be read just now.

Nothing of the workspace changes state: reads go on from the generation they pin while the rebuild runs (ADR-0015;
no `WARMING`, ADR-0015 amendment of 2026-12-01), and every error answer carries no `ledger_version`. The answer is
encoded on the worker thread, as the read route's is.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from app.api.container import ApiContainer
from app.api.envelope import Envelope, Meta, context_of, ft_type
from app.api.ledger import NoWorkspaceContainer, unavailable_reason
from app.api.scope import declare
from app.api.workspace import open_workspace, served, workspace_router
from app.domain.errors import DomainError
from app.mirror.files import MirrorUnavailable
from app.platform.errors import ErrorCode, MirrorUnavailableDetails, error
from app.platform.observability import bound_context
from app.platform.observability.events import MIRROR_READ_UNAVAILABLE
from app.workspaces.access import WorkspaceKey
from app.workspaces.containers import CheckAnswer, Checked, NoUsableStamp, WorkspaceContainer, same_open


class VersionData(BaseModel, frozen=True):
    """The ledger's version now: the generation the engine found fresh against the disk, or just published."""

    ledger_version: Annotated[str, ft_type("LedgerVersion")]


def answer(container: ApiContainer, admitted: WorkspaceContainer, request_id: str, checked: CheckAnswer) -> bytes:
    """Steps 2-3 of the module's docstring for the check's answer `checked`, on a worker thread; raises the refusal."""
    served(container.workspaces.access(admitted.key), admitted.key)  # step 2: still served, else the gate's refusal
    if not same_open(container.workspace, admitted):
        raise error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails("busy"))
    match checked:
        case Checked(ledger_version=version):
            pass
        case NoUsableStamp():
            with bound_context(ws=admitted.key):
                container.log(MIRROR_READ_UNAVAILABLE, reason="no_usable_stamp")
            raise error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails("gone"))
        case MirrorUnavailable():
            with bound_context(ws=admitted.key):
                container.log(MIRROR_READ_UNAVAILABLE, reason=checked.reason)  # never `detail` (INV-23)
            raise error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails(unavailable_reason(checked)))
        case DomainError(code=ErrorCode.WORKSPACE_NOT_OPEN):
            # S0205 verifier V4: a switch's quiesce ended the check's job, and a Stay serves this very open again: the
            # gate's word for the job is no longer true; nothing was answered, so "try again" is (as S0204 V1)
            raise error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails("busy"))
        case DomainError():
            raise checked
    meta = Meta(request_id=request_id, workspace_id=admitted.key, ledger_version=version, config_version=None)
    return Envelope(data=VersionData(ledger_version=version), meta=meta).model_dump_json().encode()


def version_router() -> APIRouter:
    router = workspace_router()

    @router.get("/version", openapi_extra=declare("ledger"), response_model=Envelope[VersionData])
    async def version(request: Request, ws: Annotated[WorkspaceKey, Depends(open_workspace)]) -> Response:
        ctx = context_of(request)
        admitted = ctx.container.workspace(ws)
        if admitted is None:  # as the read route (S0204 V1): a close since the gate is the gate's refusal
            served(ctx.container.workspaces.access(ws), ws)
            raise NoWorkspaceContainer
        # step 1, joined (S0205 V1), on this pool: a stop never waits for it (R2-1)
        checked = await admitted.joined.check(admitted.check_version, run_in_threadpool)
        body = await run_in_threadpool(answer, ctx.container, admitted, ctx.request_id, checked)
        return Response(body, media_type="application/json")

    return router
