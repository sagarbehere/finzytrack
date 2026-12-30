"""The HTTP route of every operation, generated from the registry (`design/specs/shared-layer.md` §2.3; S0228).

One route per registered operation (`app.ops.registry.Registry`), and no other way into an operation over HTTP:

- a workspace operation (`ledger`, `config`) is on `workspace_router()` at `/api/w/{ws}/ops/<name>`: a `GatedRoute`, so
  the gate runs before the body is read or any dependency (S0046 F1, F4); an app operation is at `/api/ops/<name>`;
- a `query` is `GET`, its flat input in the query string. An unknown parameter is refused (`VALIDATION_FAILED`) only
  for an operation whose input has fields (inputs forbid extra fields): one with no input takes no query model, so
  an unknown parameter there is ignored, as every hand-written route ignores one (S0228 verifier V3). `ledger.errors`
  refuses one since S0228, where its hand-written route ignored it: an intended change;
- a query declared `transport="post"`, a `propose` and a `stage` are `POST` with the input as the JSON body and
  `x-ft-writes: none`, a window-only stage that declares a config write `x-ft-writes: config` (S1038), a stage that
  changes only the change log `x-ft-writes: trail` (S1057); `changes.apply` is the one `x-ft-writes: ledger`
  (`Op.writes`); `x-ft-scope` is the operation's scope (`app`, `config`, `ledger` or `trail`);
- every answer, a refusal included, is `Cache-Control: no-store` (S1038: an operation answers the state of now, and
  the AI apps' key is told once; before S1038 only the key route said so): `app.api.no_store`, around the whole app;
- each route's class carries its operation (`RegistryRoute.op`) and its endpoint is the one made for that operation
  (`endpoint_op`), which the route-scope check asks, with the path and the method, to tell a registry operation from a
  hand route (`app.api.routes`, S1038; fix round 1: a class's word alone is not trusted);
- the declared answer is the envelope of the operation's output, and the error envelope for every other status;
- the handler hands the call to the `Dispatcher` (`app.ops.dispatcher`), which runs it on a worker thread and returns
  the envelope's bytes encoded there (BL-0126), so FastAPI encodes nothing on the event loop.

**A client that leaves** (S2517, B-core BC6b): the call of an operation that declares `stops_when_left` (a query; the
registry refuses it on any other) has a watch beside it (`watch_client`), which reads the server's `http.disconnect`:
the connection has closed. It only answers a question the run may ask (`OpContext.left`). It never ends a call, and no
other operation has one, so a write runs to its end whoever still waits.

**One validation text** (S0232, BL-0387): an op route's `VALIDATION_FAILED` issues point at the input's field
(`/limit`, `/sql`), as the dispatcher's own validation does for the MCP tools, never at FastAPI's place of the value
(`/query/limit`, `/body/sql`): the route's handler takes the place off each issue (`OpRoute`), and a POST without a
body is validated as an empty object, so it names each required field as an agent's call without arguments does. The
messages are pydantic's on both paths. Stated limit: a GET's values arrive as query-string text, so where a text and
a JSON number are told apart (a strict field) the message can differ from an agent's for the same value.

The edge reads only the registry (`.importlinter`: `app.api` imports no slice). The caller is always the window here
(`Caller("window")`) and the encoder the dispatcher's default (`http_json`); the MCP adapter (S-M) calls the dispatcher
in process with its own caller and encoder.

`strict` is set only by the tests' apps (`tests.api.support.create_app`). The product, the acceptance launcher and the
dev launcher (`scripts/dev_launch.py`) run a production dispatcher on purpose: an undeclared code is `INTERNAL` and
logged there, as the owner's app would answer it (S0230, the architecture read's question 3).
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
from collections.abc import AsyncGenerator, Awaitable, Callable, Coroutine, MutableMapping, Sequence
from functools import partial
from typing import Annotated, Any, cast, override

from fastapi import APIRouter, Body, Depends, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import ValidationError

from app.api.envelope import Envelope, context_of
from app.api.scope import declare
from app.api.workspace import GatedRoute, open_workspace, workspace_router
from app.ops.dispatcher import Dispatcher
from app.ops.op import Op
from app.ops.registry import Registry
from app.platform.callers import WINDOW
from app.workspaces.access import WorkspaceKey

__all__ = ["RegistryRoute", "endpoint_op", "op_path", "ops_routers", "watch_client"]


class RegistryRoute(APIRoute):
    """The route of a registered operation (`op`): what `_op_route` makes for each, so the route-scope check knows it
    (S1038)."""

    op: Op[Any, Any] | None = None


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
            route_class_override=_op_route(op, GatedRoute if op.scope != "app" else APIRoute),
            summary=op.summary,
            response_model=Envelope[op.output],
            openapi_extra=declare(op.scope, op.writes),
        )
    return (app_router, ws_router)


type Endpoint = Callable[..., Coroutine[Any, Any, Response]]


def endpoint_op(endpoint: Callable[..., Any]) -> Op[Any, Any] | None:
    """The operation whose dispatcher endpoint `endpoint` is, else None: the route-scope check asks it, so a route class
    that names an operation over another handler is not the operation's (S1038 fix round 1, the red team's L-1).

    An endpoint `_endpoint` made runs `_endpoint`'s own inner code object (by identity, so a hand-written handler with
    the same text is not one), and its closure holds the operation it was made for. Read from the function itself, so
    no module keeps a record of what was made (INV-11)."""
    code: object = getattr(endpoint, "__code__", None)
    if not any(code is const for const in _endpoint.__code__.co_consts):
        return None
    cells: tuple[Any, ...] = getattr(endpoint, "__closure__", None) or ()
    names: tuple[str, ...] = getattr(code, "co_freevars", ())
    held: object = dict(zip(names, (cell.cell_contents for cell in cells), strict=True)).get("op")
    return cast("Op[Any, Any]", held) if isinstance(held, Op) else None


def _endpoint(registry: Registry, op: Op[Any, Any], *, strict: bool) -> Endpoint:
    async def endpoint(request: Request, **params: Any) -> Response:
        ctx = context_of(request)
        dispatcher = Dispatcher(registry, ctx.container, run_in_threadpool, strict=strict)
        payload = params.get("inp")
        call = partial(
            dispatcher.call,
            op.name,
            params.get("ws"),
            payload if payload is not None else {},
            WINDOW,
            request_id=ctx.request_id,
        )
        if op.stops_when_left:
            async with watch_client(request.receive) as left:
                answered = await call(left=left)
        else:
            answered = await call()
        return Response(answered.body, media_type="application/json")  # no-store: `app.api.no_store`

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


@contextlib.asynccontextmanager
async def watch_client(
    receive: Callable[[], Awaitable[MutableMapping[str, Any]]],
) -> AsyncGenerator[Callable[[], bool]]:
    """Whether the request's client has gone, for the length of the block (the module's docstring). The body was read
    before the endpoint began, so what `receive` still has to say is that the connection closed. A `receive` that fails
    says nothing of the client: not gone, and nothing raised or logged."""
    gone = asyncio.Event()

    async def watch() -> None:
        while (await receive())["type"] != "http.disconnect":
            pass
        gone.set()

    task = asyncio.create_task(watch())
    try:
        yield gone.is_set
    finally:
        task.cancel()  # one that failed already is not asked, and says nothing (asyncio logs none that was cancelled)
        await asyncio.wait((task,))


type Handler = Callable[[Request], Coroutine[Any, Any, Response]]


def _op_route(op: Op[Any, Any], base: type[APIRoute]) -> type[APIRoute]:
    """The route class of `op`: `base` (`GatedRoute` for a workspace operation: the gate still runs first) whose
    validation issues point at the field (the module's docstring, BL-0387), a `RegistryRoute` naming `op` (S1038)."""

    class OpRoute(RegistryRoute, base):  # a route class chosen per scope (RegistryRoute first: base may be APIRoute)
        @override
        def get_route_handler(self) -> Handler:
            handler = super().get_route_handler()

            async def at_the_field(request: Request) -> Response:
                try:
                    return await handler(request)
                except RequestValidationError as e:
                    raise RequestValidationError(_at_the_field(op, e.errors())) from None

            return at_the_field

    OpRoute.op = op
    return OpRoute


def _at_the_field(op: Op[Any, Any], errors: Sequence[Any]) -> list[Any]:
    out: list[Any] = []
    for e in errors:
        loc: tuple[Any, ...] = tuple(e.get("loc", ()))
        if loc == ("body",) and e.get("type") == "missing":  # no body at all: as an empty object
            try:
                op.input.model_validate({})
            except ValidationError as empty:
                out.extend(empty.errors(include_url=False, include_input=False))
            continue
        if loc[:1] in (("query",), ("body",)):
            loc = loc[1:]
        out.append({**e, "loc": loc})
    return out
