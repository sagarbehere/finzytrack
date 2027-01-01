"""`POST /mcp`: the route outside AI agents call (S0232; `design/specs/shared-layer.md` §2.2, §4.1).

The caller gate (`app.api.callers`) admits this route only with the agent token, and the agent token only here; the
route checks the gate's word again (`CALLER_KEY`), so a wiring change cannot hand it a window's request. It hands the
body to the app's one `McpServer` (`app.mcp.server`, framework-free) with the agent caller and a dispatcher over the
request's container whose offload is the edge's own (`run_in_threadpool`: anyio's worker pool, which a stop never
waits for, S0205 R2-1; never asyncio's default executor, the architecture read's overflow). Its answers are plain
JSON, signed (S0248 round 1, `app.mcp.signing`): the answer is streamed as a space every `HEARTBEAT` seconds while the
work runs (so the bridge can tell a working app from a silent peer without a limit on the work), then the answer's
bytes (none for a notification), a line break and `Callers.answer_signature` over the call's nonce and challenge
(which the gate left in the scope, `AGENT_EXCHANGE_KEY`). The signature is computed on a worker thread (an answer can
be about 13 MB); the loop only awaits. A client that leaves stops the stream; its call's run goes on to its end (the
server's bound counts work), and a read that declares `Op.stops_when_left` is told, so it ends its work itself (S2520,
B-core BC6c): what it is told is that the response is over (`_Answer`) while the answer was not there yet, however the
response ended, so nobody can get it; never that the client is slow. Never SSE.

The client's name is taken from `X-FT-Client` as claimed (T6): one header of 1 to 100 printable ASCII characters,
else none. It is never logged here, and since S1006 (K1c) it is only the key's "last seen as": the caller of an
admitted key is that key, `Caller("agent", client=<the key's name>, key=<its id>)`; a call with no admitted key is
`Caller("agent")`, which the dispatcher refuses (`AGENT_NO_KEY`).

**The AI app's key** (S0331, BL-0518 K1b; `design/specs/verticals/S-K-ai-app-keys.md` §3, §4.1): the gate leaves the
call's `X-FT-Agent-Key` in the scope only once the call's signature holds (`AGENT_KEY_SCOPE`); the route checks it
against the AI app keys (`AgentKeys.check`, in memory, on the loop) and hands the server the key's entry, or None (no
key, or one the list does not admit now: the server answers such a call as keyless). A call with a valid key is noted
as the key's use (`note_use`: the day and the claimed name, "last seen as"); when the file should be written for it
(once a day), `save_uses` runs on the worker pool as a task of its own the call never waits for, and whose failure
never reaches the call (a stop before a worker has started it cancels it, and that day's use is never written:
the file keeps the last day written, which can be several days back, until a call after the next start writes its
own day, S1001). The route is left out of the OpenAPI contract: the window never calls it, and
the MCP tools are described by `tools/list` (and `contracts/operations.json`).
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any, cast, override

from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from starlette.types import Receive, Scope, Send

from app.api.callers import AGENT_EXCHANGE_KEY, AGENT_KEY_SCOPE, AGENT_PATH, CALLER_KEY, CLIENT_HEADER, Callers
from app.api.envelope import context_of
from app.api.scope import declare
from app.mcp.server import McpServer
from app.mcp.signing import HEARTBEAT
from app.ops.dispatcher import Dispatcher
from app.ops.registry import Registry
from app.platform.callers import Caller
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


def mcp_router(ops: Registry, callers: Callers, *, strict: bool = False, fresh: bool = True) -> APIRouter:
    """The agents' route over one `McpServer` for this app (its tools built once, its in-flight count kept); `fresh`:
    an agent's ledger read checks the ledger on disk first (S0248); `callers` signs each answer (S0248 round 1)."""
    server = McpServer(ops, strict=strict, fresh=fresh)
    router = APIRouter()
    saving: set[asyncio.Future[bool]] = set()  # the uses' writes under way, held so none is collected mid-run

    @router.post(AGENT_PATH, openapi_extra=declare("app"), include_in_schema=False)
    async def mcp(request: Request) -> Response:
        exchange = request.scope.get(AGENT_EXCHANGE_KEY)
        if request.scope.get(CALLER_KEY) != "agent" or not isinstance(exchange, tuple):
            raise error(ErrorCode.CALLER_NOT_ALLOWED)
        nonce, challenge = cast("tuple[str, str]", exchange)
        ctx = context_of(request)
        client = claimed_client(request.headers.getlist(CLIENT_HEADER))
        keys = ctx.container.agent_keys
        text = request.scope.get(AGENT_KEY_SCOPE)
        key = keys.check(text) if isinstance(text, str) else None  # S0331: after the signature held (the gate)
        # S1006 (K1c): the app is its key, named by the key's name; its claim is only "last seen as" (note_use)
        caller = Caller("agent") if key is None else Caller("agent", client=key.name, key=key.id)
        if key is not None and keys.note_use(key.id, client):
            save = asyncio.ensure_future(run_in_threadpool(keys.save_uses))
            saving.add(save)
            save.add_done_callback(saving.discard)
            save.add_done_callback(_read_outcome)
        dispatcher = Dispatcher(ops, ctx.container, run_in_threadpool, strict=strict)
        body = await request.body()
        over = asyncio.Event()
        work = asyncio.ensure_future(
            server.handle(body, caller, dispatcher, ctx.container.app_version, key=key, left=over.is_set)
        )
        work.add_done_callback(_read_outcome)

        async def streamed() -> AsyncIterator[bytes]:
            while True:
                done, _ = await asyncio.wait({work}, timeout=HEARTBEAT)
                if done:
                    break
                yield b" "  # JSON whitespace: the app is alive and working
            answer = work.result() or b""
            signature: str = await run_in_threadpool(callers.answer_signature, nonce, challenge, answer)
            yield answer  # never copied on the loop (an answer can be about 13 MB)
            yield b"\n" + signature.encode()

        return _Answer(streamed(), over)

    return router


class _Answer(StreamingResponse):
    """The streamed answer, which says when it is over: sent whole, or stopped because the client left (also before its
    first byte, when the stream itself never starts)."""

    def __init__(self, content: AsyncIterator[bytes], over: asyncio.Event) -> None:
        super().__init__(content, media_type="application/octet-stream")
        self._over = over

    @override
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            self._over.set()


def _read_outcome(work: asyncio.Future[Any]) -> None:
    """A run nobody streams any more (its client left) is never reported unread."""
    if not work.cancelled():
        work.exception()
