"""`POST /mcp`: the route outside AI agents call (S0232; `design/specs/shared-layer.md` §2.2, §4.1).

The caller gate (`app.api.callers`) admits this route only with the agent token, and the agent token only here; the
route checks the gate's word again (`CALLER_KEY`), so a wiring change cannot hand it a window's request. It hands the
body to the app's one `McpServer` (`app.mcp.server`, framework-free) with the agent caller and a dispatcher over the
request's container whose offload is the edge's own (`run_in_threadpool`: anyio's worker pool, which a stop never
waits for, S0205 R2-1; never asyncio's default executor, the architecture read's overflow). Its answers are plain
JSON, or 202 with no body for a notification; never SSE.

The client's name is taken from `X-FT-Client` as claimed (T6): one header of 1 to 100 printable ASCII characters,
else none. It is never logged here. The route is left out of the OpenAPI contract: the window never calls it, and
the MCP tools are described by `tools/list` (and `contracts/operations.json`).
"""

from __future__ import annotations

from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool

from app.api.callers import AGENT_PATH, CALLER_KEY, CLIENT_HEADER
from app.api.envelope import context_of
from app.api.scope import declare
from app.mcp.server import McpServer
from app.ops.dispatcher import Dispatcher
from app.ops.op import Caller
from app.ops.registry import Registry
from app.platform.errors import ErrorCode, error

__all__ = ["MAX_CLIENT", "claimed_client", "mcp_router"]

MAX_CLIENT = 100


def claimed_client(values: list[str]) -> str | None:
    """The one claimed client name, when it is 1 to `MAX_CLIENT` printable ASCII characters; else none."""
    if len(values) != 1:
        return None
    name = values[0]
    if not 0 < len(name) <= MAX_CLIENT or not all(" " <= c <= "~" for c in name):
        return None
    return name


def mcp_router(ops: Registry, *, strict: bool = False, fresh: bool = True) -> APIRouter:
    """The agents' route over one `McpServer` for this app (its tools built once, its in-flight count kept); `fresh`:
    an agent's ledger read checks the ledger on disk first (S0248)."""
    server = McpServer(ops, strict=strict, fresh=fresh)
    router = APIRouter()

    @router.post(AGENT_PATH, openapi_extra=declare("app"), include_in_schema=False)
    async def mcp(request: Request) -> Response:
        if request.scope.get(CALLER_KEY) != "agent":
            raise error(ErrorCode.CALLER_NOT_ALLOWED)
        ctx = context_of(request)
        caller = Caller("agent", client=claimed_client(request.headers.getlist(CLIENT_HEADER)))
        dispatcher = Dispatcher(ops, ctx.container, run_in_threadpool, strict=strict)
        answer = await server.handle(await request.body(), caller, dispatcher, ctx.container.app_version)
        if answer is None:
            return Response(status_code=202)
        return Response(answer, media_type="application/json")

    return router
