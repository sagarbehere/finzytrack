"""The HTTP route of every operation, generated from the registry (`design/specs/shared-layer.md` §2.3; S0228).

One route per registered operation (`app.ops.registry.Registry`), and no other way into an operation over HTTP:

- a workspace operation (`ledger`, `config`) is on `workspace_router()` at `/api/w/{ws}/ops/<name>`: a `GatedRoute`, so
  the gate runs before the body is read or any dependency (S0046 F1, F4); an app operation is at `/api/ops/<name>`;
- a `query` is `GET`, its flat input in the query string. An unknown parameter is refused (`VALIDATION_FAILED`) only
  for an operation whose input has fields (inputs forbid extra fields): one with no input takes no query model, so
  an unknown parameter there is ignored, as every hand-written route ignores one (S0228 verifier V3). `ledger.errors`
  refuses one since S0228, where its hand-written route ignored it: an intended change;
- a query declared `transport="post"`, a `propose` and a `stage` are `POST` with the input as the JSON body and
  `x-ft-writes: none`; `changes.apply` (S-W1) will be the one `x-ft-writes: ledger`;
- the declared answer is the envelope of the operation's output, and the error envelope for every other status;
- the handler hands the call to the `Dispatcher` (`app.ops.dispatcher`), which runs it on a worker thread and returns
  the envelope's bytes encoded there (BL-0126), so FastAPI encodes nothing on the event loop.

The edge reads only the registry (`.importlinter`: `app.api` imports no slice). The caller is always the window here
(`Caller("window")`) and the encoder the dispatcher's default (`http_json`); the MCP adapter (S-M) calls the dispatcher
in process with its own caller and encoder.

`strict` is set only by the tests' apps (`tests.api.support.create_app`). The product, the acceptance launcher and the
dev launcher (`scripts/dev_launch.py`) run a production dispatcher on purpose: an undeclared code is `INTERNAL` and
logged there, as the owner's app would answer it (S0230, the architecture read's question 3).
"""

from __future__ import annotations

import inspect
from collections.abc import Callable, Coroutine
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Query, Request, Response
from fastapi.concurrency import run_in_threadpool

from app.api.envelope import Envelope, context_of
from app.api.scope import declare
from app.api.workspace import open_workspace, workspace_router
from app.ops.dispatcher import Dispatcher
from app.ops.op import Caller, Op
from app.ops.registry import Registry
from app.workspaces.access import WorkspaceKey

__all__ = ["WINDOW", "op_path", "ops_routers"]

WINDOW = Caller("window")


def op_path(op: Op[Any, Any]) -> str:
    """The operation's full path: `/api/w/{ws}/ops/<name>` or `/api/ops/<name>`."""
    return f"/api/ops/{op.name}" if op.scope == "app" else f"/api/w/{{ws}}/ops/{op.name}"


def ops_routers(registry: Registry, *, strict: bool = False) -> tuple[APIRouter, ...]:
    """The app operations' router and the workspace operations' router. `strict` (tests): an undeclared error code
    raises in the dispatcher instead of answering `INTERNAL` (shared-layer §2.1)."""
    app_router = APIRouter(prefix="/api")
    ws_router = workspace_router()
    for op in registry.ops:
        router = app_router if op.scope == "app" else ws_router
        router.add_api_route(
            f"/ops/{op.name}",
            _endpoint(registry, op, strict=strict),
            methods=[op.method],
            name=op.name,
            operation_id=op.mcp_name,
            summary=op.summary,
            response_model=Envelope[op.output],
            openapi_extra=declare(op.scope, op.writes),
        )
    return (app_router, ws_router)


type Endpoint = Callable[..., Coroutine[Any, Any, Response]]


def _endpoint(registry: Registry, op: Op[Any, Any], *, strict: bool) -> Endpoint:
    async def endpoint(request: Request, **params: Any) -> Response:
        ctx = context_of(request)
        dispatcher = Dispatcher(registry, ctx.container, run_in_threadpool, strict=strict)
        payload = params.get("inp")
        answered = await dispatcher.call(
            op.name,
            params.get("ws"),
            payload if payload is not None else {},
            WINDOW,
            request_id=ctx.request_id,
        )
        return Response(answered.body, media_type="application/json")

    parameters = [inspect.Parameter("request", inspect.Parameter.KEYWORD_ONLY, annotation=Request)]
    if op.scope != "app":
        parameters.append(
            inspect.Parameter(
                "ws", inspect.Parameter.KEYWORD_ONLY, annotation=Annotated[WorkspaceKey, Depends(open_workspace)]
            )
        )
    if op.input.model_fields:
        where = Query() if op.method == "GET" else Body()
        parameters.append(
            inspect.Parameter("inp", inspect.Parameter.KEYWORD_ONLY, annotation=Annotated[op.input, where])
        )
    endpoint.__signature__ = inspect.Signature(parameters, return_annotation=Response)
    endpoint.__name__ = op.mcp_name
    return endpoint
