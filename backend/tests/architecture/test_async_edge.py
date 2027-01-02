"""EP-25: the async edge only awaits (L1-02; ADR-0011, ADR-0064; INV-20's "the event loop is never blocked"; S0103).

@regression-guard (S0103: `next` meets the rule; no route does blocking work yet; this pins it for the routes to come).

`loop_calls.walk` finds every call the event loop runs in the main sidecar: from every `async def` and the reviewed
sync callbacks of the loop thread (`ROOTS`), through every function of ours they call. A call it cannot resolve to
code of ours that it walks, to an awaited call or to a pure builtin is a **site**, and every site must be reviewed
here with its reason: why it does not block (in memory, or the reason it is accepted). Default-deny: a new call into
a reader, the QueryRunner, the engine job scheduler, a file or a lock from loop code fails until it is moved to a
worker thread (`await anyio.to_thread.run_sync(work, ...)`, ARCHITECTURE.md §2.5) or reviewed; a reviewed site the
walk no longer meets fails too, so the list stays the code's.

Ledger work never runs in this process (the `no-beancount` contract): it is an engine job, run by the scheduler on a
worker thread (ADR-0064). The latency half of INV-20 (`/health` under a busy sidecar) is BL-0114 and BL-0020.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.architecture.loop_calls import Walk, index, unindexed_async_defs, walk

pytestmark = pytest.mark.inv("INV-20")

ROOTS: dict[str, str] = {
    "app.mcp.server:McpServer._release": "a tool run's done callback (S0232): the loop runs it as the run ends",
    # S0299: uvicorn calls these protocol methods on the loop for every connection
    "app.main:CappedH11.connection_made": "asyncio calls it on the loop when a connection is accepted",
    "app.main:CappedH11.handle_events": "uvicorn calls it on the loop for every bytes received",
    "app.main:CappedH11.on_response_complete": "uvicorn calls it on the loop when a response is sent",
    "app.main:CappedH11.connection_lost": "asyncio calls it on the loop when a connection closes",
    "app.main:StopRequest.__call__": (
        "the stop signals' handler: Python runs it on the main thread, which runs the event loop while uvicorn serves"
    ),
}
"""Sync code the loop thread runs that is not an `async def`."""

MEMORY = "in memory"
REVIEWED: dict[tuple[str, str], str] = {
    ("app.api.envelope:context_of", "request.scope.get"): "a dict read of the ASGI scope",
    # S0194: the caller gate, before the edge: header comparisons and the body's messages, all in memory
    ("app.api.callers:CallerGate.__call__", "scope.get"): "a dict read of the ASGI scope",
    ("app.api.callers:CallerGate.__call__", "self.callers.admits"): (
        "`Callers.admits`: compares the request's headers with the admitted Host values and the token "
        "(`hmac.compare_digest`), in memory"
    ),
    ("app.api.callers:CallerGate.__call__.replay", "body.pop"): "hands on a body message already read (memory)",
    ("app.api.callers:_declared_length", "values[0].isdigit"): MEMORY,
    ("app.api.callers:_read_body", "messages.append"): MEMORY,
    # S1038 fix round 1: `NoStore` rewrites the answer's start message's headers, in memory
    ("app.api.no_store:NoStore.__call__.no_store", "message.get"): "a dict read of an ASGI message",
    ("app.api.no_store:NoStore.__call__.no_store", "bytes(k).lower"): MEMORY,
    ("app.api.no_store:NoStore.__call__.no_store", "headers.append"): MEMORY,
    ("app.api.callers:_read_body", "message.get"): "a dict read of an ASGI message",
    ("app.api.callers:_refuse", "JSONResponse"): "Starlette renders the body to bytes in memory",
    ("app.api.boot:boot_router.boot", "container.boot.state"): (
        "one attribute read of the boot's published state (`app.boot.sequence.Boot.state`, S0173); the words are built "
        "on a worker thread"
    ),
    ("app.api.envelope:context_of", "request.scope.get('state', {}).get"): "a dict read of the ASGI scope",
    ("app.api.errors:Edge.__call__", "self.container_factory"): (
        "the composition root's factory: `lambda: user` (app.main), returns the one container; a hosted build "
        "would look the caller's up in memory (ApiContainer)"
    ),
    ("app.api.errors:Edge.__call__", "container.ids.new_id"): "a uuid7 from memory (`Uuid7Ids`)",
    ("app.api.errors:Edge.__call__", "scope.setdefault"): "a dict write of the ASGI scope",
    ("app.api.errors:Edge.__call__", "contextlib.ExitStack"): MEMORY,
    ("app.api.errors:Edge.__call__", "binding.enter_context"): "enters `bound_context`: binds context variables",
    ("app.api.errors:_internal", "ctx.container.log"): (
        "one log line on an INTERNAL answer: `EventLog` formats it and appends it under the handler's lock to the "
        "local log file, then flushes it to the OS (never a sync); once per 10 MiB the handler rotates (renames up "
        "to 5 files, opens a new one) on whichever thread writes the line. Accepted on the loop as a small write of "
        "the log only (S0103 round 1 decision, verifier F3): the log is in the app's own local folder, and a thread "
        "for it could lose the line of a bug that ends the process"
    ),
    ("app.api.errors:_internal", "traceback.format_exception"): "formats an exception in memory",
    ("app.api.errors:_issue", "e.get"): "a dict read of pydantic's error",
    ("app.domain.errors:pointer", "part.replace"): MEMORY,
    ("app.domain.errors:pointer", "part.replace('~', '~0').replace"): MEMORY,
    ("app.api.errors:_response", "JSONResponse"): "Starlette renders the body to bytes in memory",
    ("app.api.errors:error_body", "dataclasses.asdict"): MEMORY,
    ("app.api.errors:error_body", "meta_of(ctx, request_id).model_dump"): MEMORY,
    ("app.api.errors:on_validation_error", "exc.errors"): "pydantic's list of errors, in memory",
    ("app.api.workspace:admit", "request.path_params.get"): "a dict read",
    # S0232: the agents' route and the MCP server; the message's parsing, the tool's lookup, the refusals' words and
    # the answer's JSON run on the worker pool (`McpServer._prepare`, the dispatcher's encoder); the loop only awaits
    ("app.api.mcp_route:mcp_router.mcp", "request.scope.get"): "a dict read of the ASGI scope (the gate's word)",
    ("app.api.mcp_route:mcp_router.mcp", "request.headers.getlist"): "the request's headers, in memory",
    # S0248 round 1: the signed exchange (`app.mcp.signing`). The gate checks a hello (an HMAC of a 43-character
    # nonce) and a call (an HMAC over the SHA-256 of a body under the gate's 1 MiB cap: about half a millisecond) on
    # the loop, before the app; the answer's signature (its SHA-256 can cover about 13 MB) runs on a worker thread
    ("app.api.callers:CallerGate.__call__", "b''.join"): "joins the body's messages, under the 1 MiB cap (memory)",
    ("app.api.callers:CallerGate.__call__", "m.get"): "a dict read of an ASGI message",
    ("app.api.callers:CallerGate.__call__", "self.callers.hello"): (
        "an HMAC of a 43-character nonce and one challenge issued under a lock held for a dict insert (microseconds)"
    ),
    ("app.api.callers:CallerGate.__call__", "self.callers.claim"): (
        "S0260: one challenge used up under a lock held for a dict read and delete, from the headers (memory)"
    ),
    ("app.api.callers:CallerGate.__call__", "self.callers.call"): (
        "an HMAC over the SHA-256 of the body (at most 1 MiB, the gate's cap: about half a millisecond)"
    ),
    ("app.api.callers:_proved", "CHALLENGE_HEADER.lower"): MEMORY,
    ("app.api.callers:_proved", "CHALLENGE_HEADER.lower().encode"): MEMORY,
    ("app.api.callers:_proved", "challenge.encode"): MEMORY,
    ("app.api.callers:_proved", "PROOF_HEADER.lower"): MEMORY,
    ("app.api.callers:_proved", "PROOF_HEADER.lower().encode"): MEMORY,
    ("app.api.callers:_proved", "proof.encode"): MEMORY,
    ("app.api.mcp_route:mcp_router.mcp", "cast"): "a typing no-op",
    # S0331 (BL-0518 K1b): the AI app's key, checked and its use noted in memory; the file write goes to a worker
    ("app.api.mcp_route:mcp_router.mcp", "keys.check"): (
        "`AgentKeys.check`: the key's pattern, one dict lookup and one SHA-256 of 70 characters compared with "
        "`hmac.compare_digest`, in memory, no I/O"
    ),
    ("app.api.mcp_route:mcp_router.mcp", "keys.note_use"): (
        "`AgentKeys.note_use`: the clock read and two small dicts replaced (at most 50 keys), in memory, no I/O, under "
        "a lock a worker's publish holds only to build those two dicts (S0331 round 1, V-2: microseconds)"
    ),
    ("app.api.mcp_route:mcp_router.mcp", "run_in_threadpool"): (
        "makes the coroutine that runs `save_uses` on the worker pool; scheduled as a task, never awaited here"
    ),
    ("app.api.mcp_route:mcp_router.mcp", "saving.add"): MEMORY,
    ("app.api.mcp_route:mcp_router.mcp", "save.add_done_callback"): MEMORY,
    ("app.api.mcp_route:mcp_router.mcp", "asyncio.ensure_future"): "schedules the call's coroutine as a task (no wait)",
    ("app.api.mcp_route:mcp_router.mcp", "server.handle"): (
        "makes the coroutine the task runs (`McpServer.handle`: its parsing and its run are on the worker pool)"
    ),
    ("app.api.mcp_route:mcp_router.mcp", "work.add_done_callback"): MEMORY,
    ("app.api.mcp_route:mcp_router.mcp", "asyncio.Event"): "S2520: made in memory, set when the response is over",
    ("app.api.mcp_route:_Answer.__init__", "super().__init__"): "keeps the stream and the media type (no wait)",
    ("app.api.mcp_route:_Answer.__call__", "self._over.set"): "S2520: a flag in memory (an `asyncio.Event`)",
    ("app.api.mcp_route:mcp_router.mcp.streamed", "work.result"): "a finished task's outcome, in memory",
    ("app.api.mcp_route:mcp_router.mcp.streamed", "signature.encode"): "64 hexadecimal characters to bytes",
    ("app.mcp.server:McpServer.handle", "partial"): MEMORY,
    ("app.mcp.server:McpServer.handle", "asyncio.ensure_future"): "schedules the run's coroutine as a task (no wait)",
    ("app.mcp.server:McpServer.handle", "work.add_done_callback"): MEMORY,
    ("app.mcp.server:McpServer.handle", "self.running.get"): "S0311: an operation's agent count, a dict in memory",
    ("app.mcp.server:McpServer._release", "work.cancelled"): "a finished task's state, in memory",
    ("app.mcp.server:McpServer._release", "work.exception"): "a finished task's outcome, in memory (never waits)",
    ("app.mcp.server:McpServer._run", "partial"): MEMORY,
    (
        "app.mcp.server:McpServer._run",
        "replace",
    ): "S1531: the dispatcher with the server's lock, taken on a worker",
    ("app.ops.dispatcher:Dispatcher.<default_factory>", "nullcontext[None]"): "no lock to hold (memory; S1531)",
    ("app.mcp.server:McpServer._run", "traceback.format_exc"): (
        "formats the exception in hand, in memory (as the API edge's `_internal` does), on a bug's path only"
    ),
    ("app.ops.dispatcher:Dispatcher.check_caller", "self.host.agents_allowed"): (
        "the agent switch in memory (`UserContainer.agent_switch.allowed`: one boolean read, S0248)"
    ),
    ("app.ops.dispatcher:Dispatcher.check_caller", "self.host.agent_key_may"): (
        "S1006 (BL-0552), S1008: `AgentKeys.in_force`, a dict lookup and a frozenset test in memory, no I/O, no lock"
    ),
    # S0232 (BL-0387): an op route's validation issues located at the field, on the refusal's path only
    ("app.api.ops_routes:_op_route.OpRoute.get_route_handler.at_the_field", "RequestValidationError"): MEMORY,
    ("app.api.ops_routes:_op_route.OpRoute.get_route_handler.at_the_field", "e.errors"): (
        "pydantic's list of errors, in memory"
    ),
    ("app.api.ops_routes:_at_the_field", "e.get"): "a dict read of pydantic's error",
    ("app.api.ops_routes:_at_the_field", "op.input.model_validate"): (
        "validates an empty object (a POST without a body) to name its required fields: microseconds, in memory"
    ),
    ("app.api.ops_routes:_at_the_field", "empty.errors"): "pydantic's list of errors, in memory",
    ("app.api.ops_routes:_at_the_field", "out.extend"): MEMORY,
    ("app.api.ops_routes:_at_the_field", "out.append"): MEMORY,
    # S0228: every operation's route hands the call to the dispatcher; the run and the answer's JSON run on a worker
    # thread (BL-0126), and what the loop does before it is in memory (S0204's and S0205's routes, now operations)
    ("app.api.ops_routes:_endpoint.endpoint", "params.get"): "a dict read of the handler's own keyword arguments",
    ("app.api.ops_routes:_endpoint.endpoint", "Response"): (
        "wraps the bytes the worker thread encoded (the answer's JSON is never built on the loop, BL-0126)"
    ),
    # S2517: the watch for a client that leaves, beside the call of an operation that declares `stops_when_left`
    ("app.api.ops_routes:_endpoint.endpoint", "partial"): "binds the call's arguments (memory)",
    ("app.api.ops_routes:watch_client", "asyncio.Event"): MEMORY,
    ("app.api.ops_routes:watch_client", "asyncio.create_task"): "schedules the watch, which only awaits `receive`",
    ("app.api.ops_routes:watch_client", "task.cancel"): MEMORY,
    ("app.api.ops_routes:watch_client.watch", "gone.set"): MEMORY,
    ("app.ops.dispatcher:Dispatcher._call", "self.registry.get"): "a scan of the registry's tuple (memory)",
    ("app.ops.dispatcher:Dispatcher.call", "self.host.ids.new_id"): "a uuid7 from memory (`Uuid7Ids`)",
    ("app.ops.dispatcher:Dispatcher._call", "partial"): "builds a callable for the worker thread (memory)",
    ("app.ops.dispatcher:Dispatcher.call", "partial"): "builds a callable for the worker thread (memory)",
    # S0307: a stage's queue keys, made from its input's ids (`app.importing.operations`: string formatting)
    ("app.ops.dispatcher:Dispatcher._call", "admitted.newest.note"): (
        "S1537: one write in a dict of the calls at work; on the loop so that the order is the calls' own"
    ),
    ("app.ops.dispatcher:Dispatcher._call", "caller.identity"): "a tuple of the caller's own fields (memory)",
    ("app.ops.dispatcher:Dispatcher._call", "op.queues"): "a stage's queue keys from its input's ids (memory)",
    # S0307: the session queues (`app.workspaces.queues`): a dict, a list and an asyncio lock, all in memory
    ("app.workspaces.queues:SessionQueues._turn", "self._entries.get"): "the queue map's bookkeeping in memory (S0307)",
    ("app.workspaces.queues:SessionQueues._turn", "counted.append"): "the queue map's bookkeeping in memory (S0307)",
    ("app.workspaces.queues:SessionQueues._turn", "acquired.append"): "the queue map's bookkeeping in memory (S0307)",
    (
        "app.workspaces.queues:SessionQueues._turn",
        "entry.lock.release",
    ): "an asyncio lock's release: wakes a waiter, no wait",
    (
        "app.workspaces.queues:SessionQueues.run",
        "asyncio.ensure_future",
    ): "schedules the call's task on this loop, no wait",
    ("app.workspaces.queues:SessionQueues.run", "self._running.add"): "the queue map's bookkeeping in memory (S0307)",
    ("app.workspaces.queues:SessionQueues.run", "task.add_done_callback"): "registers a callback in memory",
    ("app.workspaces.queues:_Entry.__init__", "asyncio.Lock"): "makes an asyncio lock in memory",
    # S0307 fix round 1 (RT-2): a queued stage's turn checks its open (two references compared) and asks the gate
    ("app.ops.dispatcher:Dispatcher._in_turn", "ctx.stopped"): "compares the open's container with the slot's (memory)",
    ("app.ops.dispatcher:Dispatcher._in_turn", "self.host.workspaces.access"): (
        "the workspace gate, as `_admitted` asks it: `WorkspaceAccess.access` must not do I/O or wait (memory)"
    ),
    # S0307 fix round 1 (F9): the kernel's answer book (`app.workspaces.answers`): an ordered dict and asyncio futures
    ("app.ops.dispatcher:Dispatcher._once", "inp.model_dump"): "the validated input's one field, request_id (memory)",
    ("app.ops.dispatcher:Dispatcher._once", "partial"): "builds a callable for the worker thread (memory)",
    ("app.ops.dispatcher:Dispatcher._once", "ctx.caller.identity"): "the caller's three fields (memory; S1035)",
    ("app.ops.dispatcher:Dispatcher._once", "inp.model_dump(include={'request_id'}).get"): "a dict's get (memory)",
    ("app.workspaces.answers:StageAnswers.once", "self._entries.get"): "the answer book's bookkeeping in memory",
    ("app.workspaces.answers:StageAnswers.once", "asyncio.ensure_future"): "schedules the call's task, no wait",
    ("app.workspaces.answers:StageAnswers.once", "work"): "makes the call's coroutine (its run is offloaded)",
    ("app.workspaces.answers:StageAnswers.once", "task.add_done_callback"): "registers a callback in memory",
    ("app.workspaces.answers:StageAnswers.once", "self._entries.popitem"): "the answer book's bound, in memory",
    ("app.ops.dispatcher:Dispatcher._admitted", "self.host.workspaces.access"): (
        "the workspace gate, before and again when there is no container (S0204 V1): `WorkspaceAccess.access` must "
        "not do I/O or wait (memory)"
    ),
    ("app.ops.dispatcher:Dispatcher._admitted", "self.host.workspace"): (
        "`ApiContainer.workspace`: one reference read of the open workspace's container (`WorkspaceSlot.workspace`, "
        "no lock, no I/O)"
    ),
    ("app.ops.dispatcher:_validated", "cast"): "a typing no-op",
    ("app.ops.dispatcher:_validated", "wrong.keys.isdisjoint"): (
        "S0333: the input's top-level keys against a few names (memory)"
    ),
    ("app.ops.dispatcher:_validated", "payload.model_dump"): "a model to a dict (memory; an input under the 1 MiB cap)",
    ("app.ops.dispatcher:_validated", "op.input.model_validate"): (
        "pydantic's validation of the input, in memory, as FastAPI's own on the loop; the body is under the caller "
        "gate's 1 MiB cap (S0194)"
    ),
    ("app.ops.dispatcher:_validated", "e.errors"): "pydantic's list of errors, in memory",
    ("app.workspaces.containers:CheckJoin.check", "cast"): "a typing no-op",
    ("app.api.workspace:admit", "ctx.container.workspaces.access"): (
        "the workspace gate: `WorkspaceAccess.access` must not do I/O or wait (its docstring; `OpenWorkspace` reads "
        "its published record without a lock, and `WorkspaceRegistry.registered` its published registry: memory)"
    ),
    ("app.domain.errors:DomainError.__init__", "super().__init__"): "Exception's constructor",
    ("app.main:ApiServer._end_requests_in_flight", "connection.transport.close"): (
        "asyncio's transport close schedules the close on the loop; it never waits"
    ),
    # S0299: the waiting cap, on the loop by design (uvicorn's protocol callbacks)
    ("app.main:CappedH11._track", "self.transport.is_closing"): "a transport's state (memory)",
    ("app.main:CappedH11._track", "cast"): "a typing no-op",
    ("app.main:CappedH11._track", "cycle.scope.get"): "a dict read of the ASGI scope (S0299 RT-1)",
    ("app.main:CappedH11._track", "self._waiting.enter"): (
        "`Waiting.enter`: a dict insert and, past the cap, the oldest's `transport.close()`, which schedules the close "
        "on the loop and never waits (memory)"
    ),
    ("app.main:CappedH11._track", "self._waiting.leave"): "`Waiting.leave`: a dict pop (memory)",
    ("app.main:CappedH11.connection_lost", "self._waiting.leave"): "`Waiting.leave`: a dict pop (memory)",
    ("app.main:CappedH11.connection_lost", "super().connection_lost"): "uvicorn's own callback, as it runs unwrapped",
    ("app.main:CappedH11.connection_made", "super().connection_made"): "uvicorn's own callback, as it runs unwrapped",
    ("app.main:CappedH11.handle_events", "super().handle_events"): (
        "uvicorn's own callback, as it runs unwrapped (h11 parses the bytes received, at most 16 KiB of head)"
    ),
    ("app.main:CappedH11.on_response_complete", "super().on_response_complete"): (
        "uvicorn's own callback, as it runs unwrapped"
    ),
    ("app.main:ApiServer.startup", "sock.listen"): (
        "sets the listen queue's length on a socket already listening, once at the start; the kernel answers at once"
    ),
    ("app.main:ApiServer.shutdown", "asyncio.ensure_future"): "schedules a task",
    ("app.main:ApiServer.shutdown", "super().shutdown"): "makes uvicorn's shutdown coroutine (awaited as a task)",
    ("app.main:ApiServer.shutdown", "ending.done"): "a task's state",
    ("app.main:ApiServer.shutdown", "self._stopping"): "`SqlChildren.close` (app.main): one flag set (memory)",
    # S0205 verifier V1: the focus checks' join, on the loop by design; the check itself runs on the worker pool
    ("app.workspaces.containers:CheckJoin.check", "pending.task.done"): "a future's state",
    ("app.workspaces.containers:CheckJoin.check", "asyncio.ensure_future"): "schedules a task",
    ("app.workspaces.containers:CheckJoin.check", "offload"): (
        "the API edge's `run_in_threadpool`: makes the coroutine that runs the check on the worker pool (awaited "
        "through the shielded task; S0205 round 2, R2-1)"
    ),
    ("app.workspaces.containers:CheckJoin.check", "partial"): "binds the check to its start mark (memory)",
    ("app.workspaces.containers:CheckJoin.check", "self._live.add"): "a set of at most two tasks (memory)",
    ("app.workspaces.containers:CheckJoin.check", "pending.task.add_done_callback"): "registers a callback",
    # S0205: `MIRROR_NOT_UPDATED`'s envelope words name the file the engine named, by its last name (string work)
    ("app.platform.engine_paths:last_name", "ntpath.basename"): "a path's last name, cut from the string (memory)",
    ("app.platform.engine_paths:last_name", "path.rpartition"): "a path's last name, cut from the string (memory)",
    ("app.platform.errors.registry:error", "_class_of(spec.error_class)"): (
        "builds the DomainError subclass `_class_of` returned (in memory)"
    ),
    ("app.platform.observability.log:bound_context", "structlog.contextvars.bound_contextvars"): (
        "binds context variables"
    ),
    # S3008: the `Http` adapter. `HttpxHttp.get` blocks its caller's worker thread and runs an event loop of its own
    # there for one request, so none of this runs on the edge's loop, where it refuses to
    # run (`tests/platform/test_http.py`).
    ("app.platform.adapters.http:HttpxHttp._outcome", "anyio.fail_after"): "a cancel scope with a deadline (memory)",
    ("app.platform.adapters.http:HttpxHttp._read", "response.headers.get"): "a header's value (memory)",
    (
        "app.platform.adapters.http:HttpxHttp._read",
        "response.headers.get('content-encoding', 'identity').strip",
    ): MEMORY,
    (
        "app.platform.adapters.http:HttpxHttp._read",
        "response.headers.get('content-encoding', 'identity').strip().lower",
    ): MEMORY,
    ("app.platform.adapters.http:HttpxHttp._read", "bytearray"): MEMORY,
    ("app.platform.adapters.http:HttpxHttp._read", "response.aiter_raw"): "makes the async iterator the loop awaits",
    ("app.platform.adapters.http:HttpxHttp._read", "body.extend"): "at most the answer's byte cap (memory)",
    ("app.platform.adapters.http:HttpxHttp._send", "httpx.Request"): "builds the request (memory)",
    # S1507: the `Llm` adapter. Its key read, client build, history parse and history write run on a worker thread
    # (`PydanticAiLlm._build`, `_turn_result`); what stays on the loop is in memory or is the async library itself.
    ("app.platform.adapters.llm:Guard._headers", "name.lower"): MEMORY,
    ("app.platform.adapters.llm:Guard._headers", "request.headers.multi_items"): "the request's headers (memory)",
    ("app.platform.adapters.llm:Guard._headers", "httpx2.Headers"): "builds a headers list (memory)",
    ("app.platform.adapters.llm:Guard._headers", "request.url.netloc.decode"): MEMORY,
    ("app.platform.adapters.llm:Guard.handle_async_request", "anyio.CancelScope"): "a cancel scope with a deadline",
    ("app.platform.adapters.llm:Guard.handle_async_request", "anyio.current_time"): "the event loop's clock (memory)",
    ("app.platform.adapters.llm:Guard.handle_async_request", "with silence"): (
        "enters and leaves the cancel scope whose deadline the upload's progress moves (memory)"
    ),
    ("app.platform.adapters.llm:Guard.handle_async_request", "response.headers.get"): "a header's value (memory)",
    (
        "app.platform.adapters.llm:Guard.handle_async_request",
        "response.headers.get('content-encoding', 'identity').strip",
    ): MEMORY,
    (
        "app.platform.adapters.llm:Guard.handle_async_request",
        "response.headers.get('content-encoding', 'identity').strip().lower",
    ): MEMORY,
    ("app.platform.adapters.llm:Guard.handle_async_request", "httpx2.Headers"): "builds a headers list (memory)",
    ("app.platform.adapters.llm:Guard.handle_async_request", "response.headers.multi_items"): (
        "the answer's headers (memory)"
    ),
    ("app.platform.adapters.llm:Guard.handle_async_request", "name.lower"): MEMORY,
    ("app.platform.adapters.llm:_Sending.__aiter__", "self._progress"): (
        "`Guard.handle_async_request.progress`: moves the cancel scope's deadline (memory)"
    ),
    ("app.platform.adapters.llm:Guard.handle_async_request", "httpx2.ReadTimeout"): "an exception object (memory)",
    ("app.platform.adapters.llm:_Watched.__aiter__", "self._inner.__aiter__"): (
        "the transport's async byte stream; its reads are awaited (`anext`)"
    ),
    ("app.platform.adapters.llm:_Watched.__aiter__", "anyio.fail_after"): "a cancel scope with a deadline",
    ("app.platform.adapters.llm:_Watched.__aiter__", "httpx2.ReadTimeout"): "an exception object (memory)",
    ("app.platform.adapters.llm:PydanticAiLlm.converse", "built.agent.run_stream_events"): (
        "builds the run's async context manager; the run starts at the first awaited event"
    ),
    ("app.platform.adapters.llm:PydanticAiLlm.converse", "UsageLimits"): "a dataclass of counts (memory)",
    ("app.platform.adapters.llm:PydanticAiLlm.converse", "stream.transform_stream"): (
        "an async generator over the run's events; each step is awaited"
    ),
    ("app.platform.adapters.llm:PydanticAiLlm.converse", "stream.encode_event"): (
        "one stream part to its JSON frame (memory; a part is one delta, a tool's input or its answer, bounded by "
        "the answer's bound and the tool's cut, T28)"
    ),
    ("app.platform.adapters.llm:PydanticAiLlm.read", "PromptedOutput"): "wraps the schema class (memory)",
    ("app.platform.adapters.llm:_Stream.handle_run_result", "super().handle_run_result"): (
        "the library's async generator of the run's last parts, iterated with `async for`"
    ),
    ("app.platform.adapters.llm:_Stream.on_error", "super().on_error"): (
        "the library's async generator of the error's parts, iterated with `async for`"
    ),
    ("app.platform.adapters.llm:_Stream.on_error", "ErrorChunk"): "a pydantic model of one text (memory)",
    ("app.platform.adapters.llm:_chain", "todo.pop"): MEMORY,
    ("app.platform.adapters.llm:_chain", "seen.add"): MEMORY,
    ("app.platform.adapters.llm:_chain", "todo.extend"): MEMORY,
    ("app.platform.adapters.llm:_content", "BinaryContent"): "wraps the part's bytes, no copy (memory)",
    ("app.platform.adapters.llm:_origin", "scheme.lower"): MEMORY,
    # S1508: the request headers and the key from the credentials, the origin by the wire host, the probe's steps
    ("app.platform.adapters.llm:Guard._headers", "lower.startswith"): MEMORY,
    ("app.platform.adapters.llm:Guard._headers", "value.reveal"): "a header's value, held in memory (`Secret`)",
    ("app.platform.adapters.llm:Guard._headers", "key.reveal"): "the key's value, held in memory (`Secret`)",
    ("app.platform.adapters.llm:Guard.handle_async_request", "url.raw_host.decode"): MEMORY,
    ("app.platform.adapters.llm:check_address", "url.raw_host.decode"): MEMORY,
    ("app.platform.adapters.llm:_origin", "host.strip"): MEMORY,
    ("app.platform.adapters.llm:PydanticAiLlm.probe", "time.monotonic"): "the clock (memory)",
    ("app.platform.adapters.llm:PydanticAiLlm.probe", "replace"): "a dataclass copy (memory)",
    ("app.platform.adapters.llm:_says_red", "_WORDS.findall"): "an answer of at most 200 characters (memory)",
    ("app.platform.adapters.llm:_says_red", "answer.lower"): "at most 200 characters (memory)",
    ("app.platform.ai_provider:_call.bounded", "anyio.fail_after"): "a cancel scope with a deadline",
    ("app.platform.llm:model_name_ok", "re.fullmatch"): "a name of at most 200 characters (memory)",
    ("app.platform.origin:_host", "host.lower"): MEMORY,
    ("app.platform.origin:_host", "ipaddress.IPv6Address"): "parses an address's text (memory)",
    ("app.platform.origin:_host", "_NAME.fullmatch"): "a host of at most 253 characters (memory)",
    ("app.platform.origin:loopback", "ipaddress.ip_address"): "parses an address's text (memory)",
    ("app.platform.origin:origin_of", "address[:len(parts.scheme) + 3].lower"): MEMORY,
    ("app.platform.origin:origin_of", "parts.path.startswith"): MEMORY,
    ("app.platform.origin:origin_of", "_PRINTABLE.fullmatch"): "an address of at most 2048 characters (memory)",
    ("app.platform.origin:origin_of", "raw.startswith"): MEMORY,
    ("app.platform.origin:origin_of", "raw.find"): MEMORY,
    ("app.platform.origin:origin_of", "_HOST_PORT.fullmatch"): "an address of at most 2048 characters (memory)",
    ("app.platform.origin:origin_of", "found.group"): MEMORY,
    ("app.platform.origin:origin_of", "urlsplit"): "parses an address's text (memory)",
    ("app.platform.adapters.llm:check_address", "httpx2.URL"): "parses a URL's text (memory)",
    ("app.platform.adapters.llm_lazy:LazyLlm._loaded", "cast"): "a type cast (no call at run time beyond identity)",
    ("app.platform.adapters.llm_lazy:LazyLlm._loaded", "module.PydanticAiLlm"): (
        "builds the adapter: stores its two arguments (memory); the module itself was imported on a worker thread"
    ),
    ("app.platform.llm:LlmFailed.__init__", "super().__init__"): "an exception object (memory)",
}


def problems(found: Walk, reviewed: dict[tuple[str, str], str]) -> list[str]:
    seen = {(s.fn, s.callee) for s in found.sites}
    out = [
        f"{s.fn} line {s.line}: {s.callee} runs on the event loop: move it to a worker thread or review it"
        for s in found.sites
        if (s.fn, s.callee) not in reviewed
    ]
    out.extend(f"stale review: {fn} {callee} is no longer met" for fn, callee in sorted(reviewed.keys() - seen))
    out.extend(f"{key}: an empty reason" for key, why in reviewed.items() if not why.strip())
    return sorted(set(out))


def test_every_call_the_event_loop_runs_is_awaited_ours_or_reviewed() -> None:
    found = walk(index(), tuple(ROOTS))
    assert problems(found, REVIEWED) == []


def test_the_walk_reaches_the_edge_and_every_route() -> None:
    """The walk is not vacuous: it reaches the middleware, the error handlers, the gate and the route handler."""
    found = walk(index(), tuple(ROOTS))
    keys = {f.key for f in found.reached}
    assert {
        "app.api.callers:CallerGate.__call__",
        "app.api.errors:Edge.__call__",
        "app.api.errors:on_domain_error",
        "app.api.errors:_internal",
        "app.api.workspace:admit",
        "app.api.health:health_router.health",
        "app.platform.errors.registry:error",
        "app.main:StopRequest._apply",
    } <= keys


def plant(tmp_path: Path, modules: dict[str, str]) -> Walk:
    root = tmp_path / "src"
    for name, text in modules.items():
        path = root.joinpath(*name.split(".")).with_suffix(".py")
        path.parent.mkdir(parents=True, exist_ok=True)
        for parent in path.relative_to(root).parents:
            if parent != Path():
                (root / parent / "__init__.py").touch()
        path.write_text(text)
    return walk(index(root, "app"))


def site_texts(found: Walk) -> set[str]:
    return {s.callee for s in found.sites}


@pytest.mark.parametrize(
    ("modules", "expected"),
    [
        ({"app.h": "async def h():\n    open('x')\n"}, "open"),
        ({"app.h": "async def h(reader):\n    return reader.read()\n"}, "reader.read"),
        ({"app.h": "async def h(f, jobs):\n    await f(jobs.submit(1))\n"}, "jobs.submit"),
        ({"app.h": "def helper(t):\n    t.wait()\n\nasync def h(t):\n    helper(t)\n"}, "t.wait"),
        ({"app.h": "def helper(t):\n    t.wait()\n    return t\n\nasync def h(t):\n    await helper(t)\n"}, "t.wait"),
        (
            {
                "app.h": "import time\n\nclass C:\n    def m(self):\n        time.sleep(1)\n\n"
                "    async def h(self):\n        self.m()\n"
            },
            "time.sleep",
        ),
        (
            {
                "app.lib": "def run(q, sql):\n    return q.run(sql)\n",
                "app.h": "from app.lib import run\n\nasync def h(q):\n    return run(q, 'x')\n",
            },
            "q.run",
        ),
        (
            {
                "app.lib.__init__": "from app.lib.inner import run\n",
                "app.lib.inner": "def run(p):\n    return p.read_text()\n",
                "app.h": "from app.lib import run\n\nasync def h(p):\n    return run(p)\n",
            },
            "p.read_text",
        ),
        ({"app.h": "async def h(lock):\n    with lock:\n        pass\n"}, "with lock"),
        ({"app.h": "async def h(x):\n    return (lambda: x)()\n"}, "lambda: x"),
        (
            {
                "app.h": "class Store:\n    def __init__(self, p):\n        self.f = open(p)\n\n"
                "async def h(p):\n    Store(p)\n"
            },
            "open",
        ),
        ({"app.h": "def outer():\n    async def inner(c):\n        c.execute('x')\n    return inner\n"}, "c.execute"),
        ({"app.h": "async def h(x):\n    print(x)\n"}, "print"),
        # S0103 round 1 (verifier F1): callables a pure builtin calls, construction, `with`, and every block.
        ({"app.h": "async def h(ps):\n    return list(map(open, ps))\n"}, "open"),
        ({"app.h": "import os\n\nasync def h(ps):\n    return sorted(ps, key=os.stat)\n"}, "os.stat"),
        (
            {"app.h": "import sqlite3\n\nasync def h(ps):\n    return list(map(lambda p: sqlite3.connect(p), ps))\n"},
            "sqlite3.connect",
        ),
        (
            {"app.h": "import os.path\n\nasync def h(ps):\n    return list(filter(os.path.exists, ps))\n"},
            "os.path.exists",
        ),
        ({"app.h": "async def h(f):\n    return list(iter(f.read, ''))\n"}, "f.read"),
        (
            {
                "app.h": "from time import sleep\n\nclass C:\n    def sleep(self):\n        return 1\n\n"
                "    async def h(self):\n        sleep(5)\n"
            },
            "sleep",
        ),
        (
            {
                "app.h": "from dataclasses import dataclass, field\nimport subprocess\n\n"
                "def load():\n    return subprocess.run(['ls'])\n\n"
                "@dataclass\nclass S:\n    x: object = field(default_factory=load)\n\nasync def h():\n    S()\n"
            },
            "subprocess.run",
        ),
        (
            {
                "app.h": "from dataclasses import dataclass, field\n\n"
                "@dataclass\nclass S:\n    x: object = field(default_factory=lambda: open('x'))\n\n"
                "async def h():\n    S()\n"
            },
            "open",
        ),
        (
            {
                "app.h": "import time\n\nclass Lk:\n    def __enter__(self):\n        time.sleep(1)\n\n"
                "    def __exit__(self, *a):\n        pass\n\nasync def h():\n    with Lk():\n        pass\n"
            },
            "time.sleep",
        ),
        (
            {
                "app.h": "class Lk:\n    def __enter__(self):\n        return self\n\n"
                "    def __exit__(self, *a):\n        self.f.flush()\n\nasync def h():\n    with Lk():\n        pass\n"
            },
            "self.f.flush",
        ),
        ({"app.h": "try:\n    import foo\nexcept ImportError:\n    async def h():\n        open('x')\n"}, "open"),
        (
            {
                "app.h": "def make():\n    for _ in range(1):\n"
                "        async def h():\n            open('x')\n    return h\n"
            },
            "open",
        ),
        (
            {
                "app.h": "def make(x):\n    match x:\n        case 1:\n"
                "            async def h():\n                open('x')\n"
            },
            "open",
        ),
        (
            {
                "app.h": "from pydantic import BaseModel, field_validator\nimport time\n\nclass M(BaseModel):\n"
                "    x: int\n\n    @field_validator('x')\n    @classmethod\n    def v(cls, x):\n"
                "        time.sleep(1)\n        return x\n\nasync def h():\n    M(x=1)\n"
            },
            "time.sleep",
        ),
        (
            {
                "app.h": "class S:\n    def __post_init__(self):\n        self.f = open('x')\n\n"
                "async def h():\n    S()\n"
            },
            "open",
        ),
        (
            {
                "app.h": "class S:\n    def __new__(cls):\n        open('x')\n        return object.__new__(cls)\n\n"
                "async def h():\n    S()\n"
            },
            "open",
        ),
        (
            {
                "app.base": "class Base:\n    def __init__(self):\n        open('x')\n",
                "app.h": "from app.base import Base\n\nclass S(Base):\n    pass\n\nasync def h():\n    S()\n",
            },
            "open",
        ),
        (  # a nested helper is found before a module-level function of the same name (mutant L02-no-nested-scope)
            {
                "app.h": "def work():\n    return 1\n\n"
                "async def h(p):\n    def work():\n        return p.read_text()\n\n    work()\n"
            },
            "p.read_text",
        ),
    ],
)
def test_planted_blocking_calls_are_sites(tmp_path: Path, modules: dict[str, str], expected: str) -> None:
    found = plant(tmp_path, modules)
    assert expected in site_texts(found)
    assert problems(found, {}) != []


@pytest.mark.parametrize(
    "source",
    [
        "import anyio\n\ndef work(p):\n    return p.read_text()\n\n"
        "async def h(p):\n    return await anyio.to_thread.run_sync(work, p)\n",
        "async def h(p, send):\n    def work():\n        return p.read_text()\n    await send(work)\n",
        "async def h(xs):\n    return sorted(len(x) for x in xs if isinstance(x, str))\n",
        "async def h(xs):\n    if not xs:\n        raise ValueError('none')\n    return ', '.join(xs)\n",
        "async def h(lock):\n    async with lock:\n        pass\n",
    ],
)
def test_awaited_work_threads_and_pure_calls_pass(tmp_path: Path, source: str) -> None:
    assert plant(tmp_path, {"app.h": source}).sites == []


def test_a_reviewed_site_the_walk_no_longer_meets_is_stale(tmp_path: Path) -> None:
    found = plant(tmp_path, {"app.h": "async def h():\n    return 1\n"})
    assert problems(found, {("app.h:h", "reader.read"): "gone"}) == [
        "stale review: app.h:h reader.read is no longer met"
    ]


def test_a_shadowed_builtin_is_not_pure(tmp_path: Path) -> None:
    found = plant(
        tmp_path, {"app.h": "from app.io import sorted\n\nasync def h(x):\n    return sorted(x)\n", "app.io": ""}
    )
    assert site_texts(found) == {"sorted"}


def test_every_async_def_of_the_tree_is_a_root() -> None:
    """S0103 round 1 (verifier F1): an `async def` in a block the index does not enter, or two with one name, would
    never be walked."""
    assert unindexed_async_defs(index()) == []


def test_an_async_def_the_index_cannot_tell_apart_is_reported(tmp_path: Path) -> None:
    root = tmp_path / "src" / "app"
    root.mkdir(parents=True)
    (root / "__init__.py").touch()
    (root / "h.py").write_text(
        "if X:\n    async def h():\n        pass\nelse:\n    async def h():\n        open('x')\n"
    )
    assert unindexed_async_defs(index(tmp_path / "src", "app")) == ["app.h: 2 async defs, 1 indexed"]
