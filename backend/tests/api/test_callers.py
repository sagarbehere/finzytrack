"""Who may call the sidecar (S0194, BL-0115; ADR-0040 amendment of 2026-11-30; ARCHITECTURE §4.2, §6.1).

Owner, 2026-10-28 (`design/inbox/answered/20261028-local-api-callers.md`): "For the security question, option 1.":
every API request carries the shell token, and the server refuses a `Host` other than `127.0.0.1:<port>` or
`localhost:<port>`. A refused request changes nothing and reads nothing: the gate (`app.api.callers.CallerGate`) runs
before the edge, so a refusal is proved by two facts per request: the container factory (every route's only way to
the app's state: the switch, the quit, the boot, the registry, the engine) is never called, and the request's body is
never received.

**The population** is every route the product app serves, read from its route table by behaviour
(`iter_route_contexts`, the walk FastAPI's own OpenAPI generator and the route-scope check use), each with every
method it serves, plus an unknown path and an `OPTIONS` preflight; its counts are recorded in
`design/journal/S0194-api-callers.md` (hand-off) and held by `test_the_population_is_the_route_table`.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import MutableMapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import pytest
from fastapi import APIRouter, FastAPI, Request
from fastapi.routing import APIRoute, iter_route_contexts

from app.api import create_app
from app.api.callers import MAX_BODY_BYTES, TOKEN_HEADER, Callers, valid_token
from app.api.envelope import Envelope, ok
from app.api.routes import declare
from app.main import REGISTRY
from tests.api.support import Counted, FakeContainer, FixedAccess

PORT = 47_123
TOKEN = "t0k3n-" + "A" * 40  # 46 characters of the allowed alphabet
OTHER = "t0k3n-" + "B" * 40
AGENT = "ag3nt-" + "C" * 40  # the agent token (S0232): admitted on `POST /mcp` only
HOST = f"127.0.0.1:{PORT}"
CONFIRM = json.dumps({"confirm": "0" * 64}).encode()


@dataclass
class Counting:
    """The container factory: counts its calls; serves a fake container that answers every product route."""

    calls: int = 0
    container: FakeContainer = field(default_factory=lambda: FakeContainer(FixedAccess(_unknown())))

    def __call__(self) -> FakeContainer:
        self.calls += 1
        return self.container


def _unknown() -> Any:
    from app.workspaces.access import Unknown

    return Unknown()


@dataclass
class Exchange:
    status: int
    body: dict[str, Any]
    raw: bytes
    received: int  # how many times the app called `receive`
    headers: list[tuple[bytes, bytes]]  # the response's own headers, as the gate or the app sent them

    def closes(self) -> bool:
        """The answer tells the server to close the connection after it (SEC-F1)."""
        return (b"connection", b"close") in self.headers


def _headers(host: str | None, tokens: Sequence[str], extra: Sequence[tuple[bytes, bytes]] = ()) -> list[Any]:
    out: list[tuple[bytes, bytes]] = []
    if host is not None:
        out.append((b"host", host.encode()))
    out.extend((TOKEN_HEADER.lower().encode(), t.encode()) for t in tokens)
    out.extend(extra)
    return out


def send(
    app: FastAPI,
    method: str,
    path: str,
    *,
    host: str | None = HOST,
    tokens: Sequence[str] = (TOKEN,),
    chunks: Sequence[bytes] = (b"",),
    headers: Sequence[tuple[bytes, bytes]] = (),
) -> Exchange:
    """One raw ASGI request: exactly the headers given (no client adds a `Host` or a length on its own)."""
    scope: dict[str, Any] = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": _headers(host, tokens, headers),
        "server": ("127.0.0.1", PORT),
        "client": ("127.0.0.1", 50_000),
    }
    pending = list(chunks)
    received = 0
    messages: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        nonlocal received
        received += 1
        if pending:
            chunk = pending.pop(0)
            return {"type": "http.request", "body": chunk, "more_body": bool(pending)}
        await asyncio.sleep(3600)  # pragma: no cover (a disconnect never comes in these tests)
        return {"type": "http.disconnect"}  # pragma: no cover

    async def sink(message: MutableMapping[str, Any]) -> None:
        messages.append(dict(message))

    asyncio.run(app(scope, receive, sink))
    start = next(m for m in messages if m["type"] == "http.response.start")
    raw = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    parsed: dict[str, Any] = json.loads(raw) if raw else {}
    return Exchange(start["status"], parsed, raw, received, [tuple(h) for h in start.get("headers", ())])


def product(factory: Counting) -> FastAPI:
    return create_app(factory, callers=Callers.loopback(PORT, TOKEN, AGENT), ops=REGISTRY)


def concrete(path: str) -> str:
    """A route's path template with each parameter filled (`{key}` -> `demo`)."""
    return re.sub(r"\{[^}]+\}", "demo", path)


def population(app: FastAPI) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for ctx in iter_route_contexts(app.routes):
        assert isinstance(ctx.original_route, APIRoute)
        out.extend((method, concrete(ctx.path or "")) for method in sorted(ctx.methods or ()))
    return [*out, ("GET", "/no/such/route"), ("OPTIONS", "/api/boot"), ("DELETE", "/api/app/quiesce")]


ROUTES = population(product(Counting()))

REFUSED_CALLERS: dict[str, dict[str, Any]] = {
    "no token": {"tokens": ()},
    "a wrong token": {"tokens": (OTHER,)},
    "a token of another length": {"tokens": (TOKEN + "x",)},
    "an empty token": {"tokens": ("",)},
    "the right token twice": {"tokens": (TOKEN, TOKEN)},
    "a wrong token then the right one": {"tokens": (OTHER, TOKEN)},
    "a foreign Host with the right token": {"host": f"evil.example:{PORT}"},
    "a rebinding Host (a name for 127.0.0.1) with the right token": {"host": f"rebind.example:{PORT}"},
    "no Host": {"host": None},
    "our address on another port": {"host": f"127.0.0.1:{PORT + 1}"},
    "our address without a port": {"host": "127.0.0.1"},
    "localhost on another port": {"host": f"localhost:{PORT + 1}"},
    "upper-case LOCALHOST": {"host": f"LOCALHOST:{PORT}"},
    "IPv6 loopback": {"host": f"[::1]:{PORT}"},
    "a trailing dot": {"host": f"localhost.:{PORT}"},
    "the any address": {"host": f"0.0.0.0:{PORT}"},
    "our Host with a space": {"host": f" {HOST}"},
    "our Host and a foreign one": {"headers": ((b"host", b"evil.example"),)},
    "our Host twice": {"headers": ((b"host", HOST.encode()),)},
}


def test_the_population_is_the_route_table() -> None:
    """Built by behaviour from the app the sidecar serves, never by name: the named routes are among them, so the
    walk is not vacuous. Counts in: every (method, path) the product serves plus three that it does not."""
    served = len(ROUTES) - 3
    assert served >= 9
    for named in (
        ("GET", "/health"),
        ("GET", "/api/boot"),
        ("GET", "/api/switch"),
        ("POST", "/api/workspaces/demo/open"),
        ("POST", "/api/switch/stay"),
        ("POST", "/api/switch/cancel"),
        ("GET", "/api/app/quiesce"),
        ("POST", "/api/app/quiesce"),
        ("POST", "/api/app/quiesce/anyway"),
    ):
        assert named in ROUTES


@pytest.mark.error_code("CALLER_NOT_ALLOWED")
@pytest.mark.parametrize("caller", sorted(REFUSED_CALLERS))
@pytest.mark.parametrize(("method", "path"), ROUTES)
def test_a_caller_without_our_host_and_token_is_refused_and_nothing_is_read_or_run(
    method: str, path: str, caller: str
) -> None:
    factory = Counting()
    answer = send(product(factory), method, path, chunks=(CONFIRM,), **REFUSED_CALLERS[caller])
    assert answer.status == 403
    assert answer.body["error"]["code"] == "CALLER_NOT_ALLOWED"
    assert factory.calls == 0, "the container was reached: a route could read or act"
    assert answer.received == 0, "the body was read"
    assert TOKEN.encode() not in answer.raw
    assert answer.closes(), "a refused caller's connection stays open: the server would drain its body (SEC-F1)"


AGENT_ROUTE = ("POST", "/mcp")
WINDOW_ROUTES = [r for r in ROUTES[:-3] if r != AGENT_ROUTE]


@pytest.mark.parametrize(("method", "path"), WINDOW_ROUTES)
@pytest.mark.parametrize("host", [HOST, f"localhost:{PORT}"])
def test_the_window_with_our_host_and_token_reaches_every_route(method: str, path: str, host: str) -> None:
    """The must-pass side: the gate lets the shell's own requests through on both names of the address."""
    factory = Counting()
    answer = send(product(factory), method, path, host=host, chunks=(CONFIRM,))
    assert answer.body.get("error", {}).get("code") not in ("CALLER_NOT_ALLOWED", "REQUEST_TOO_LARGE")
    assert factory.calls == 1
    assert not answer.closes()  # the window's own connection is kept alive


def test_S0191_N1_a_confirm_press_from_a_foreign_host_or_without_the_token_starts_no_switch() -> None:
    callers: list[dict[str, Any]] = [{"host": "evil.example"}, {"tokens": ()}]
    for caller in callers:
        factory = Counting()
        answer = send(product(factory), "POST", "/api/workspaces/demo/open", chunks=(CONFIRM,), **caller)
        assert answer.body["error"]["code"] == "CALLER_NOT_ALLOWED"
        assert factory.calls == 0  # the switch is reached only through the container


def test_the_refusal_says_nothing_ran_and_names_no_check() -> None:
    by_host = send(product(Counting()), "GET", "/health", host="evil.example").body
    by_token = send(product(Counting()), "GET", "/health", tokens=()).body
    assert by_host == by_token  # one answer, whichever check failed
    error = by_host["error"]
    assert error["class"] == "forbidden"
    assert error["data_safe"] is True
    assert error["details"] is None
    assert error["correlation_id"] == "unassigned"
    assert by_host["meta"]["request_id"] == "unassigned"


def echo_router() -> APIRouter:
    router = APIRouter(prefix="/api/test")

    @router.post("/echo", openapi_extra=declare("app"))
    async def echo(request: Request) -> Envelope[Counted]:
        return ok(request, Counted(n=len(await request.body())))

    return router


def echo_app(factory: Counting) -> FastAPI:
    return create_app(factory, routers=(echo_router(),), callers=Callers.loopback(PORT, TOKEN), ops=REGISTRY)


@pytest.mark.error_code("REQUEST_TOO_LARGE")
def test_a_declared_length_over_the_limit_is_refused_without_reading_the_body() -> None:
    factory = Counting()
    length = (b"content-length", str(MAX_BODY_BYTES + 1).encode())
    answer = send(echo_app(factory), "POST", "/api/test/echo", headers=(length,), chunks=(b"x" * 10,))
    assert answer.status == 422
    assert answer.body["error"]["code"] == "REQUEST_TOO_LARGE"
    assert answer.received == 0
    assert factory.calls == 0
    assert answer.closes()  # SEC-F1: the rest of the body is never drained


def test_a_streamed_body_that_grows_past_the_limit_is_refused_before_the_route() -> None:
    factory = Counting()
    half = b"x" * (MAX_BODY_BYTES // 2)
    answer = send(echo_app(factory), "POST", "/api/test/echo", chunks=(half, half, b"x"))
    assert answer.body["error"]["code"] == "REQUEST_TOO_LARGE"
    assert factory.calls == 0
    assert answer.closes()  # SEC-F1: the rest of the body is never drained


def test_a_body_at_the_limit_reaches_the_route_whole() -> None:
    factory = Counting()
    half = b"x" * (MAX_BODY_BYTES // 2)
    answer = send(echo_app(factory), "POST", "/api/test/echo", chunks=(half, half))
    assert answer.status == 200
    assert answer.body["data"]["n"] == MAX_BODY_BYTES


def test_an_unknown_callers_large_body_is_never_read() -> None:
    """S0191 N2: tens of MB were read before a refusal; now a caller without the token is refused first."""
    length = (b"content-length", str(50 * MAX_BODY_BYTES).encode())
    answer = send(echo_app(Counting()), "POST", "/api/test/echo", tokens=(), headers=(length,), chunks=(b"x",))
    assert answer.body["error"]["code"] == "CALLER_NOT_ALLOWED"
    assert answer.received == 0


def test_the_header_key_is_the_token_header_in_asgi_spelling() -> None:
    from app.api import callers

    assert TOKEN_HEADER.lower().encode() == callers._TOKEN_KEY  # pyright: ignore[reportPrivateUsage]


def test_the_body_limit_is_one_mebibyte() -> None:
    assert MAX_BODY_BYTES == 1024 * 1024


def test_the_token_is_never_shown_by_the_settings() -> None:
    callers = Callers.loopback(PORT, TOKEN)
    assert TOKEN not in repr(callers)
    assert TOKEN not in str(callers)


def test_settings_with_an_empty_token_refuse_an_empty_token() -> None:
    app = create_app(Counting(), callers=Callers(frozenset({HOST.encode()}), b""), ops=REGISTRY)
    assert send(app, "GET", "/health", tokens=("",)).status == 403


def test_a_websocket_is_closed_and_never_reaches_the_app() -> None:
    factory = Counting()
    sent: list[MutableMapping[str, Any]] = []

    async def receive() -> MutableMapping[str, Any]:
        return {"type": "websocket.connect"}

    async def sink(message: MutableMapping[str, Any]) -> None:
        sent.append(message)

    scope = {"type": "websocket", "path": "/health", "headers": _headers(HOST, (TOKEN,)), "query_string": b""}
    asyncio.run(product(factory)(scope, receive, sink))
    assert sent == [{"type": "websocket.close", "code": 1008}]
    assert factory.calls == 0


def test_an_app_that_allows_nobody_refuses_even_an_empty_token() -> None:
    app = create_app(Counting(), callers=Callers.nobody(), ops=REGISTRY)
    assert send(app, "GET", "/health", tokens=("",), host=HOST).status == 403


@pytest.mark.parametrize(
    ("text", "valid"),
    [
        ("A" * 32, True),
        ("a-b_c" + "9" * 27, True),
        ("A" * 128, True),
        ("A" * 31, False),
        ("A" * 129, False),
        ("", False),
        ("A" * 31 + "=", False),
        ("A" * 31 + " ", False),
        ("A" * 31 + "\n", False),
        ("A" * 31 + "é", False),
    ],
)
def test_a_token_is_32_to_128_url_safe_characters(text: str, valid: bool) -> None:
    assert valid_token(text) is valid


def test_loopback_refuses_a_malformed_token() -> None:
    with pytest.raises(ValueError, match="token"):
        Callers.loopback(PORT, "short")


# -- the agent token (S0232; shared-layer §4.2, T6: "The caller gate admits it only on `POST /mcp`. Any other path with
# it is `CALLER_NOT_ALLOWED`") -----------------------------------------------------------------------------------------


def test_S0232_the_agent_route_is_in_the_population() -> None:
    assert AGENT_ROUTE in ROUTES
    assert len(WINDOW_ROUTES) == len(ROUTES) - 4


@pytest.mark.error_code("CALLER_NOT_ALLOWED")
@pytest.mark.parametrize(("method", "path"), [*WINDOW_ROUTES, *ROUTES[-3:]])
def test_S0232_the_agent_token_is_refused_on_every_other_route(method: str, path: str) -> None:
    factory = Counting()
    answer = send(product(factory), method, path, tokens=(AGENT,), chunks=(CONFIRM,))
    assert answer.status == 403
    assert answer.body["error"]["code"] == "CALLER_NOT_ALLOWED"
    assert factory.calls == 0
    assert answer.received == 0


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", "/mcp"), ("PUT", "/mcp"), ("POST", "/mcp/"), ("POST", "/MCP"), ("POST", "/api/mcp"), ("POST", "/mcp/x")],
)
def test_S0232_the_agent_token_is_refused_beside_the_agent_route(method: str, path: str) -> None:
    factory = Counting()
    answer = send(product(factory), method, path, tokens=(AGENT,))
    assert answer.body["error"]["code"] == "CALLER_NOT_ALLOWED"
    assert factory.calls == 0


def test_S0232_the_agent_token_on_the_agent_route_reaches_it() -> None:
    factory = Counting()
    ping = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode()
    answer = send(product(factory), "POST", "/mcp", tokens=(AGENT,), chunks=(ping,))
    assert answer.status == 200
    assert answer.body == {"jsonrpc": "2.0", "id": 1, "result": {}}
    assert factory.calls == 1


@pytest.mark.parametrize(
    "caller",
    [
        {"tokens": (TOKEN,)},  # the window's token is not an agent's
        {"tokens": ()},
        {"tokens": (AGENT, AGENT)},
        {"tokens": (TOKEN, AGENT)},
        {"tokens": (AGENT, TOKEN)},
        {"tokens": (AGENT + "x",)},
        {"tokens": (AGENT,), "host": f"evil.example:{PORT}"},
        {"tokens": (AGENT,), "host": None},
        {"tokens": (AGENT,), "headers": ((b"host", HOST.encode()),)},
    ],
)
def test_S0232_only_the_agent_token_with_our_host_reaches_the_agent_route(caller: dict[str, Any]) -> None:
    factory = Counting()
    answer = send(product(factory), "POST", "/mcp", **caller)
    assert answer.body["error"]["code"] == "CALLER_NOT_ALLOWED"
    assert factory.calls == 0
    assert answer.received == 0


def test_S0232_an_app_without_an_agent_token_admits_no_agent() -> None:
    factory = Counting()
    app = create_app(factory, callers=Callers.loopback(PORT, TOKEN), ops=REGISTRY)
    for tokens in ((TOKEN,), (AGENT,), ("",)):
        assert send(app, "POST", "/mcp", tokens=tokens).body["error"]["code"] == "CALLER_NOT_ALLOWED"
    assert factory.calls == 0


@pytest.mark.parametrize("agent", ["short", TOKEN, "bad token with spaces " + "x" * 20])
def test_S0232_an_agent_token_that_is_malformed_or_the_windows_is_refused(agent: str) -> None:
    with pytest.raises(ValueError, match="agent token"):
        Callers.loopback(PORT, TOKEN, agent)


def test_S0232_the_agent_token_is_never_shown_by_the_settings() -> None:
    callers = Callers.loopback(PORT, TOKEN, AGENT)
    assert AGENT not in repr(callers)
    assert TOKEN not in repr(callers)


@pytest.mark.parametrize("origin", [b"https://evil.example", b"null", b"", f"http://{HOST}".encode()])
def test_S0232_an_agent_request_that_carries_an_origin_is_refused(origin: bytes) -> None:
    """MCP's HTTP transport: a server must check `Origin`; our bridge sends none, a web page always does (round 1)."""
    factory = Counting()
    ping = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode()
    answer = send(product(factory), "POST", "/mcp", tokens=(AGENT,), chunks=(ping,), headers=((b"origin", origin),))
    assert answer.body["error"]["code"] == "CALLER_NOT_ALLOWED"
    assert factory.calls == 0
    assert answer.received == 0


def test_S0232_the_windows_own_request_with_an_origin_is_served() -> None:
    """A browser puts `Origin` on the window's own POSTs: only the agents' route refuses it."""
    factory = Counting()
    answer = send(product(factory), "POST", "/api/switch/stay", headers=((b"origin", f"http://{HOST}".encode()),))
    assert answer.body.get("error", {}).get("code") != "CALLER_NOT_ALLOWED"
    assert factory.calls == 1
