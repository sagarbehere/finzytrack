"""`POST /mcp`: the agents' route (S0232; `design/specs/shared-layer.md` §4.1, §4.2).

Spec: §4.1 (the route hands the body to `app.mcp`; plain JSON answers), §4.2 ("Bounded in flight (T7): at most 4 agent
calls run at once (a setting). More answer `BUSY` (retryable), with nothing started"; the client's name "as claimed",
T6), the architecture read's overflow ("MCP offload must use the edge's anyio pool, never asyncio's default executor":
a stop never waits for that pool, S0205 R2-1), §2.4 (an agent's apply is served since S0317, ADR-0076), INV-23
(nothing an agent sends, and no token, is logged). Each refusal sits beside the call that must pass (EP-29).
"""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from anyio import to_thread
from fastapi import FastAPI
from pydantic import BaseModel

from app.api.callers import CLIENT_HEADER, TOKEN_HEADER
from app.mcp.server import AGENT_CALLS, McpServer
from app.mcp.signing import (
    CHALLENGE_HEADER,
    PROOF_HEADER,
    call_headers,
    check_proof,
    hello_headers,
    new_nonce,
    open_answer,
)
from app.ops.dispatcher import Dispatcher
from app.ops.op import NoInput, Op, query
from app.ops.registry import Registry
from app.platform.callers import Caller
from app.platform.errors import ErrorCode, QueryRefusedDetails, error
from app.workspaces.access import Open, Unknown, WorkspaceKey
from tests.api.support import (
    AGENT_KEY,
    AGENT_KEY_ID,
    AGENT_TOKEN,
    PORT,
    TOKEN,
    FakeContainer,
    FakeKeys,
    FixedAccess,
    create_app,
)
from tests.mcp.support import Agent, SignedResponse, data_of, error_of, exchange


class Out(BaseModel, frozen=True):
    n: int


class Blocking:
    """App operations: `test.wait` holds its worker thread until released; `test.quick` answers at once."""

    def __init__(self) -> None:
        self.release = threading.Event()
        self.started = 0
        self.all_started = threading.Event()
        self.lock = threading.Lock()
        self.threads: list[str] = []
        self.callers: list[Any] = []
        self.heavy_started: list[str] = []
        self.heavy_running = threading.Event()
        self.heavy_release = threading.Event()
        self.heavy_fails: str | None = None

    def wait(self, ctx: Any, inp: NoInput) -> Out:
        with self.lock:
            self.started += 1
            self.threads.append(threading.current_thread().name)
            if self.started >= AGENT_CALLS:
                self.all_started.set()
        assert self.release.wait(30)
        return Out(n=1)

    def quick(self, ctx: Any, inp: NoInput) -> Out:
        self.callers.append(ctx.caller)
        return Out(n=2)

    def registry(self) -> Registry:
        def op(name: str, run: Callable[[Any, NoInput], Out]) -> Op[NoInput, Out]:
            return query(name=name, version=1, scope="app", summary="s", input=NoInput, output=Out, errors=(), run=run)

        one = Op(
            name="test.heavy",
            version=1,
            kind="query",
            scope="app",
            summary="s",
            input=NoInput,
            output=Out,
            errors=(ErrorCode.QUERY_REFUSED,),
            run=self.heavy,
            agents_at_once=1,
        )
        return Registry((op("test.wait", self.wait), op("test.quick", self.quick), one))

    def heavy(self, ctx: Any, inp: NoInput) -> Out:
        """S0311: an operation of which one agent call runs at once (`agents_at_once=1`); it holds its thread until
        `heavy_release`, and answers `QUERY_REFUSED` or raises while `heavy_fails` says so."""
        with self.lock:
            self.heavy_started.append(ctx.caller.kind)
            self.heavy_running.set()
        assert self.heavy_release.wait(30)
        if self.heavy_fails == "refused":
            raise error(ErrorCode.QUERY_REFUSED, QueryRefusedDetails("too_large", "Too large."))
        if self.heavy_fails == "bug":
            msg = "a bug of ours"
            raise RuntimeError(msg)
        return Out(n=3)


def call_body(tool: str, an_id: int) -> bytes:
    return json.dumps({"jsonrpc": "2.0", "id": an_id, "method": "tools/call", "params": {"name": tool}}).encode()


async def post(
    app: FastAPI, path: str, body: bytes, token: str, method: str = "POST"
) -> httpx.Response | SignedResponse:
    """The window's request with its token, or (the agent token to `/mcp`) the agent's signed exchange (S0248)."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url=f"http://127.0.0.1:{PORT}") as c:
        if path == "/mcp" and token == AGENT_TOKEN:
            return await exchange(c, token.encode(), body)
        return await c.request(method, path, content=body, headers={TOKEN_HEADER: token})


def result_of(r: httpx.Response | SignedResponse) -> dict[str, Any]:
    answer: dict[str, Any] = json.loads(r.content)
    return answer["result"]


def setup() -> tuple[Blocking, FakeContainer, FastAPI]:
    ops = Blocking()
    container = FakeContainer(FixedAccess(Unknown()), agents=True)
    return ops, container, create_app(lambda: container, routers=(), ops=ops.registry())


@pytest.mark.error_code("BUSY")
def test_a_fifth_agent_call_is_busy_with_nothing_started_and_the_window_is_still_served() -> None:
    ops, _, app = setup()

    async def go() -> None:
        held = [asyncio.create_task(post(app, "/mcp", call_body("test_wait", i), AGENT_TOKEN)) for i in range(4)]
        assert await to_thread.run_sync(ops.all_started.wait, 30)
        fifth = result_of(await post(app, "/mcp", call_body("test_wait", 9), AGENT_TOKEN))
        error = error_of(fifth)
        assert error["code"] == "BUSY"
        assert error["retryable"] is True
        assert ops.started == AGENT_CALLS  # nothing started for it
        window = await post(app, "/api/ops/test.quick", b"", TOKEN, "GET")
        assert window.status_code == 200, window.text  # the window keeps the rest of the pool
        listed = await post(
            app, "/mcp", json.dumps({"jsonrpc": "2.0", "id": 5, "method": "tools/list"}).encode(), AGENT_TOKEN
        )
        assert "tools" in result_of(listed)  # a listing is not a call: never busy
        ops.release.set()
        for r in await asyncio.gather(*held):
            assert data_of(result_of(r)) == {"n": 1}
        again = result_of(await post(app, "/mcp", call_body("test_quick", 10), AGENT_TOKEN))
        assert data_of(again) == {"n": 2}  # the slots are free again

    asyncio.run(go())


def test_the_bound_is_four() -> None:
    assert AGENT_CALLS == 4


def handled(ops: Blocking, server: McpServer, tool: str, an_id: int) -> asyncio.Task[bytes | None]:
    """`McpServer.handle` itself as a task, so a test can cancel it as the route's request does when its client leaves
    (S0311 verifier V1: cancelling an in-process httpx request never reached the handler)."""
    container = FakeContainer(FixedAccess(Unknown()), agents=True)
    dispatcher = Dispatcher(ops.registry(), container, to_thread.run_sync, strict=True)
    key = FakeKeys().check(AGENT_KEY)  # S0331: a call with a valid key
    caller = Caller("agent", "Tests", key=AGENT_KEY_ID)  # S1006: the key's caller, as the route makes it
    return asyncio.create_task(server.handle(call_body(tool, an_id), caller, dispatcher, "test", key=key))


async def busy_until_freed(ops: Blocking, server: McpServer, tool: str) -> dict[str, Any]:
    """The answer of `tool` once its slot is free (a hang bound, not a time budget)."""
    answer: dict[str, Any] = {}
    for _ in range(1000):  # the run's end frees its slot on the loop's next turns
        raw = await handled(ops, server, tool, 10)
        assert raw is not None
        answer = json.loads(raw)["result"]
        if not answer["isError"]:
            break
        await asyncio.sleep(0)
    return answer


def test_a_call_whose_client_left_keeps_its_slot_until_its_run_ends() -> None:
    """§4.2: the bound counts work, not connections (S0232 round 1, V-F3: a cancelled request freed its slot while its
    run went on). The handler itself is cancelled while the runs hold their threads (S0311 verifier V1). Must not
    pass: a slot freed by the cancellation."""
    ops = Blocking()
    server = McpServer(ops.registry(), strict=True, fresh=False)

    async def go() -> None:
        held = [handled(ops, server, "test_wait", i) for i in range(AGENT_CALLS)]
        assert await to_thread.run_sync(ops.all_started.wait, 30)
        held[0].cancel()  # the client left; its run is still blocked on its worker thread
        await asyncio.gather(held[0], return_exceptions=True)
        assert held[0].cancelled()
        assert server.in_flight == AGENT_CALLS
        raw = await handled(ops, server, "test_quick", 9)
        assert raw is not None
        assert error_of(json.loads(raw)["result"])["code"] == "BUSY"  # the left call still holds its slot
        assert ops.callers == []
        ops.release.set()
        await asyncio.gather(*held[1:])
        assert data_of(await busy_until_freed(ops, server, "test_quick")) == {"n": 2}

    asyncio.run(go())


def test_s0311_a_cancelled_handle_keeps_the_operations_slot_until_its_run_ends() -> None:
    """S0311 (BL-0395): the operation's own slot follows the same rule (verifier V1). Must not pass: the second
    `test_heavy` started, or answered other than BUSY, after the first call's handler was cancelled while its run
    still holds its thread."""
    ops = Blocking()
    server = McpServer(ops.registry(), strict=True, fresh=False)

    async def go() -> None:
        first = handled(ops, server, "test_heavy", 1)
        assert await to_thread.run_sync(ops.heavy_running.wait, 30)
        first.cancel()
        await asyncio.gather(first, return_exceptions=True)
        assert first.cancelled()
        assert server.running == {"test.heavy": 1}
        raw = await handled(ops, server, "test_heavy", 2)
        assert raw is not None
        assert error_of(json.loads(raw)["result"])["code"] == "BUSY"
        assert ops.heavy_started == ["agent"]
        ops.heavy_release.set()
        assert data_of(await busy_until_freed(ops, server, "test_heavy")) == {"n": 3}
        assert server.running == {}

    asyncio.run(go())


def test_the_run_is_on_the_edges_anyio_pool() -> None:
    ops, _, app = setup()
    ops.release.set()
    assert data_of(Agent(app).call("test_wait")) == {"n": 1}
    assert ops.threads[0].startswith("AnyIO worker thread")


@pytest.mark.parametrize(
    ("claimed", "client"),
    [
        ("Claude Desktop", "Claude Desktop"),
        ("x" * 100, "x" * 100),
        ("x" * 101, None),
        ("", None),
        ("tab\there", None),
        (None, None),
    ],
)
def test_the_clients_claimed_name_is_only_its_keys_last_seen_as_when_it_is_short_printable_text(
    claimed: str | None, client: str | None
) -> None:
    """S1006 (K1c; conventions §1 as amended): the caller is the key, named by the key's name, whatever the app
    claims; the claim, when it is short printable text, is noted as the key's "last seen as" only. Must not pass: the
    claimed name as the caller's."""
    ops, container, app = setup()
    data_of(Agent(app, client=claimed).call("test_quick"))
    (caller,) = ops.callers
    assert caller == Caller("agent", "Tests", None, AGENT_KEY_ID)
    assert container.keys.uses[-1] == (AGENT_KEY_ID, client)


def test_two_claimed_names_are_none() -> None:
    ops, container, app = setup()

    async def go() -> bytes | None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=f"http://127.0.0.1:{PORT}") as c:
            token = AGENT_TOKEN.encode()
            nonce = new_nonce()
            hi = await c.post("/mcp", content=b"", headers=hello_headers(token, nonce))
            challenge = check_proof(token, nonce, hi.headers.get(CHALLENGE_HEADER), hi.headers.get(PROOF_HEADER))
            assert challenge is not None
            body = call_body("test_quick", 1)
            named = call_headers(token, nonce, challenge, body, AGENT_KEY)
            headers = [*named.items(), (CLIENT_HEADER, "a"), (CLIENT_HEADER, "b")]
            r = await c.post("/mcp", content=body, headers=headers)
            return open_answer(token, nonce, challenge, r.content)

    opened = asyncio.run(go())
    assert opened is not None
    assert data_of(json.loads(opened)["result"]) == {"n": 2}
    assert ops.callers[0].client == "Tests"  # S1006: the key's name; the claim is no claim
    assert container.keys.uses[-1] == (AGENT_KEY_ID, None)


def test_an_agents_apply_runs_through_the_route_as_that_agent() -> None:
    """S0317 (S-U2 U2-11; ADR-0076): an agent's apply is served through `POST /mcp` like any tool, with the agent as
    the caller the operation sees (since S1006 its key, named by the key's name); before S0317 it was
    `AGENT_APPLY_NOT_YET`, nothing run."""
    k = WorkspaceKey("000000000000000c")

    class Limit(BaseModel, frozen=True):
        limit: int = 1

    ran: list[Any] = []

    def run(ctx: Any, inp: Limit) -> Out:
        ran.append(ctx.caller)
        ctx.answered("1/sha256:" + "1" * 64)
        return Out(n=inp.limit)

    op = Op(
        name="test.apply",
        version=1,
        kind="apply",
        scope="ledger",
        summary="s",
        input=Limit,
        output=Out,
        errors=(),
        run=run,
    )
    registry = object.__new__(Registry)  # the product's registry holds one apply, `changes.apply`: built around it
    object.__setattr__(registry, "ops", (op,))
    container = FakeContainer(FixedAccess(Open(k)), agents=True)
    container.containers[k] = SimpleNamespace(key=k)
    agent = Agent(create_app(lambda: container, routers=(), ops=registry), client="Claude Desktop")
    assert data_of(agent.call("test_apply", {"workspace": k, "limit": 3})) == {"n": 3}
    assert [(c.kind, c.client, c.key) for c in ran] == [("agent", "Tests", AGENT_KEY_ID)]  # S1006: the key's
    tool = next(t for t in agent.result("tools/list")["tools"] if t["name"] == "test_apply")
    assert tool["annotations"]["destructiveHint"] is True


def test_nothing_an_agent_sends_is_logged() -> None:
    _, container, app = setup()
    sent_sql = "SELECT 'a-sent-query-text'"
    agent = Agent(app, client="a-claimed-client-name")
    agent.result("initialize", {"protocolVersion": "2025-06-18", "clientInfo": {"name": "n", "version": "1"}})
    agent.call("test_quick", {"x": sent_sql})
    agent.call("no_such_tool", {"sql": sent_sql})
    agent.rpc("nope", {"sql": sent_sql})
    agent.post(b"{not json " + sent_sql.encode())
    text = repr(container.log.lines)
    for sent in (sent_sql, "a-sent-query-text", "a-claimed-client-name", AGENT_TOKEN, TOKEN):
        assert sent not in text


def test_the_route_refuses_a_request_the_gate_admitted_as_the_window(monkeypatch: pytest.MonkeyPatch) -> None:
    """Defence in depth: should a wiring change let a window's request reach `POST /mcp`, the route checks the gate's
    word itself and refuses it, nothing run."""
    from app.api.callers import Callers

    def as_window(self: Callers, headers: list[tuple[bytes, bytes]], method: str = "GET", path: str = "") -> str:
        return "window"

    monkeypatch.setattr(Callers, "admits", as_window)
    ops, _, app = setup()
    r = Agent(app, token=TOKEN).post(call_body("test_quick", 1))
    assert r.status_code == 403
    assert json.loads(r.content)["error"]["code"] == "CALLER_NOT_ALLOWED"
    assert ops.callers == []


def test_an_answer_is_encoded_while_the_servers_encoding_lock_is_held(monkeypatch: pytest.MonkeyPatch) -> None:
    """BL-0384 (S0232 round 1, V-F5): one answer encoded at a time. The guard on `/health` itself is the measurement
    (`measure_health.py --route-op mcp-sql`), not a test: a latency test needs a time budget (stated limit)."""
    from app.api import mcp_route
    from app.mcp import server as server_module
    from app.mcp.server import McpServer

    servers: list[McpServer] = []

    def keep(*a: Any, **kw: Any) -> McpServer:
        made = McpServer(*a, **kw)
        servers.append(made)
        return made

    held: list[bool] = []
    real = server_module.tool_result

    def encode(envelope: Any, wrapping: Any) -> bytes:
        held.append(servers[0].encoding.locked())
        return real(envelope, wrapping)

    monkeypatch.setattr(mcp_route, "McpServer", keep)
    monkeypatch.setattr(server_module, "tool_result", encode)
    _, _, app = setup()
    assert data_of(Agent(app).call("test_quick")) == {"n": 2}
    assert held == [True]


@pytest.mark.cap("CAP-MCP-SERVER")
def test_the_real_route_beats_through_a_real_server_so_the_bridge_waits_past_its_silence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """S0248 round 2 (the verifier's V2-2, its repro made a test): through uvicorn and h11 as the sidecar serves, the
    route's keep-alive spaces reach the bridge while a call works three times as long as the bridge's silence (both
    shortened here), so the bridge waits and gets the signed answer. Without the heartbeat it would give up."""
    import socket
    import time

    import uvicorn

    from app.api import create_app as product_create_app
    from app.api import mcp_route
    from app.api.callers import Callers
    from app.mcp import bridge

    monkeypatch.setattr(mcp_route, "HEARTBEAT", 0.3)
    monkeypatch.setattr(bridge, "SILENCE", 1.0)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    ops = Blocking()
    container = FakeContainer(FixedAccess(Unknown()), agents=True)
    app = product_create_app(
        lambda: container,
        routers=(),
        callers=Callers.loopback(port, TOKEN, AGENT_TOKEN),
        ops=ops.registry(),
        strict_ops=True,
        fresh_agents=False,
    )
    config = uvicorn.Config(app, http="h11", loop="asyncio", lifespan="off", log_config=None, access_log=False)
    server = uvicorn.Server(config)
    serving = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    serving.start()
    try:
        tick = threading.Event()  # never set: its wait is the pause between two looks
        for _ in range(600):  # a hang bound on the server's start, not a budget
            if server.started:
                break
            tick.wait(0.05)
        assert server.started
        releaser = threading.Timer(3.0, ops.release.set)  # 3 s of work: three times the bridge's silence
        releaser.start()
        began = time.monotonic()
        answer = bridge.post_signed(port, AGENT_TOKEN, call_body("test_wait", 1), key=AGENT_KEY)
        assert answer is not None, "the bridge gave up on a working app"
        assert data_of(json.loads(answer)["result"]) == {"n": 1}
        assert time.monotonic() - began >= 2.5
        releaser.join()
    finally:
        ops.release.set()
        server.should_exit = True
        serving.join(30)
        sock.close()


@pytest.mark.error_code("CALLER_NOT_ALLOWED")
def test_S0260_a_body_flood_without_the_token_is_answered_before_any_body_byte_through_a_real_server() -> None:
    """S0260 (BL-0425; S0248's fresh round, the security red team's F1 and its `bodyflood.py`, rebuilt): through
    uvicorn and h11 as the sidecar serves, a program without the token opens many connections, each sending a call's
    headers that name a challenge the app never issued and declare a 1 MiB body, and sends no body byte. Each is
    answered `403` at once and closed: the gate never waits for, reads or holds a body (INV-10). Before S0260 the gate
    read the body first, so none of them was answered while its body was missing."""
    import socket

    import uvicorn

    from app.api import create_app as product_create_app
    from app.api.callers import MAX_BODY_BYTES, Callers

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    ops = Blocking()
    container = FakeContainer(FixedAccess(Unknown()), agents=True)
    app = product_create_app(
        lambda: container,
        routers=(),
        callers=Callers.loopback(port, TOKEN, AGENT_TOKEN),
        ops=ops.registry(),
        strict_ops=True,
        fresh_agents=False,
    )
    config = uvicorn.Config(app, http="h11", loop="asyncio", lifespan="off", log_config=None, access_log=False)
    server = uvicorn.Server(config)
    serving = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    serving.start()
    flood: list[socket.socket] = []
    try:
        tick = threading.Event()  # never set: its wait is the pause between two looks
        for _ in range(600):  # a hang bound on the server's start, not a budget
            if server.started:
                break
            tick.wait(0.05)
        assert server.started
        for _ in range(64):
            headers = call_headers(b"not-the-agent-token-" + b"q" * 30, new_nonce(), new_nonce(), b"")
            head = ["POST /mcp HTTP/1.1", f"Host: 127.0.0.1:{port}", f"Content-Length: {MAX_BODY_BYTES}"]
            head += [f"{k}: {v}" for k, v in headers.items()]
            conn = socket.create_connection(("127.0.0.1", port), timeout=30)  # a hang bound, not a budget
            conn.sendall(("\r\n".join(head) + "\r\n\r\n").encode())
            flood.append(conn)
        for conn in flood:
            answer = b""
            while chunk := conn.recv(65536):  # to the server's close
                answer += chunk
            status, _, rest = answer.partition(b"\r\n")
            assert status == b"HTTP/1.1 403 Forbidden"
            assert b"connection: close" in rest.lower()
            assert b"CALLER_NOT_ALLOWED" in rest
        assert ops.started == 0
    finally:
        for conn in flood:
            conn.close()
        server.should_exit = True
        serving.join(30)
        sock.close()


# -- S0311 (BL-0395): an operation may bound its own agent calls (`query.sql`: one at a time) ------------------------


def held_heavy(app: FastAPI, ops: Blocking) -> asyncio.Task[httpx.Response | SignedResponse]:
    return asyncio.create_task(post(app, "/mcp", call_body("test_heavy", 1), AGENT_TOKEN))


@pytest.mark.error_code("BUSY")
def test_s0311_a_second_agent_call_of_a_one_at_a_time_operation_is_busy_and_the_rest_is_served() -> None:
    """Must not pass: the second `test_heavy` started while the first runs; another agent tool refused meanwhile (the
    four slots are not reduced); the window's call of the same operation counted; the slot kept after the run ends."""
    ops, _, app = setup()

    async def go() -> None:
        first = held_heavy(app, ops)
        assert await to_thread.run_sync(ops.heavy_running.wait, 30)
        second = error_of(result_of(await post(app, "/mcp", call_body("test_heavy", 2), AGENT_TOKEN)))
        assert (second["code"], second["retryable"]) == ("BUSY", True)
        assert ops.heavy_started == ["agent"]  # nothing started for it
        quick = result_of(await post(app, "/mcp", call_body("test_quick", 3), AGENT_TOKEN))
        assert data_of(quick) == {"n": 2}  # another tool runs: the agents' four slots are not reduced
        window = asyncio.create_task(post(app, "/api/ops/test.heavy", b"", TOKEN, "GET"))
        for _ in range(3000):  # the window's call is never counted: it starts beside the agent's (a hang bound)
            if len(ops.heavy_started) == 2:  # the agent's and the window's
                break
            await asyncio.sleep(0.01)
        assert ops.heavy_started == ["agent", "window"]
        ops.heavy_release.set()
        assert data_of(result_of(await first)) == {"n": 3}
        assert (await window).status_code == 200
        again = result_of(await post(app, "/mcp", call_body("test_heavy", 4), AGENT_TOKEN))
        assert data_of(again) == {"n": 3}  # the slot is free again

    asyncio.run(go())


@pytest.mark.parametrize("fails", ["refused", "bug"])
def test_s0311_the_operations_slot_is_freed_when_its_run_ends_however_it_ends(fails: str) -> None:
    """A run refused (`QUERY_REFUSED`) or a bug of ours (an internal error): the slot is freed when the run ends (a
    client that left: `test_s0311_a_cancelled_handle_keeps_the_operations_slot_until_its_run_ends`). Must not pass: a
    slot never freed (every later agent query `BUSY`)."""
    ops, _, app = setup()
    ops.heavy_fails = fails

    async def go() -> None:
        first = held_heavy(app, ops)
        assert await to_thread.run_sync(ops.heavy_running.wait, 30)
        ops.heavy_release.set()
        if fails == "refused":
            assert result_of(await first)["isError"] is True
        if fails == "bug":  # the tests' apps are strict: a bug of ours is raised, never answered
            (raised,) = await asyncio.gather(first, return_exceptions=True)
            assert isinstance(raised, RuntimeError)
        ops.heavy_fails = None
        answer: dict[str, Any] = {}
        for _ in range(1000):  # the run's end frees its slot on the loop's next turns (a hang bound, not a budget)
            answer = result_of(await post(app, "/mcp", call_body("test_heavy", 9), AGENT_TOKEN))
            if not answer["isError"]:
                break
            await asyncio.sleep(0)
        assert data_of(answer) == {"n": 3}

    asyncio.run(go())


def test_s2520_the_end_of_one_of_several_runs_frees_one_slot() -> None:
    """Must not pass: every slot of a bound above one freed with the first run that ends."""
    ops = Blocking()
    server = McpServer(ops.registry(), strict=True, fresh=False)

    async def go() -> None:
        held = [handled(ops, server, "test_wait", i) for i in range(AGENT_CALLS)]
        assert await to_thread.run_sync(ops.all_started.wait, 30)
        ended: asyncio.Future[bytes] = asyncio.get_running_loop().create_future()
        ended.set_result(b"")
        server._release("test.wait", ended)  # pyright: ignore[reportPrivateUsage]
        assert (server.in_flight, server.running) == (AGENT_CALLS - 1, {"test.wait": AGENT_CALLS - 1})
        server.in_flight, server.running["test.wait"] = AGENT_CALLS, AGENT_CALLS  # as it was
        ops.release.set()
        await asyncio.gather(*held)

    asyncio.run(go())


def test_s0311_query_sql_runs_one_agent_call_at_a_time() -> None:
    """BL-0395: one 54k self-join needs 64 to 128 MiB of SQLite's one 256 MiB heap (`QueryLimits`), so one agent
    query at a time leaves the window's reads at least half of it. Must not pass: `query.sql` unbounded or above one;
    every other operation bounded (only the server's four)."""
    from app.main import REGISTRY
    from app.query.operations import AGENT_QUERIES

    bounded = {op.name: op.agents_at_once for op in REGISTRY.ops if op.agents_at_once is not None}
    assert bounded == {"query.sql": AGENT_QUERIES, "dashboards.run": AGENT_QUERIES}  # S2520: one slot for both
    assert AGENT_QUERIES == 1
    assert McpServer(REGISTRY).limit == AGENT_CALLS
