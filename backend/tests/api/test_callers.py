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

from app.api import callers as callers_module
from app.api import create_app
from app.api.callers import MAX_BODY_BYTES, TOKEN_HEADER, Callers, valid_token
from app.api.envelope import Envelope, ok
from app.api.routes import declare
from app.main import REGISTRY
from app.mcp.signing import (
    CHALLENGE_HEADER,
    KEY_HEADER,
    NONCE_HEADER,
    PROOF_HEADER,
    SIGNATURE_HEADER,
    STEP_HEADER,
    Challenges,
    call_headers,
    check_proof,
    hello_headers,
    new_nonce,
    open_answer,
)
from tests.api.support import AGENT_KEY, Counted, FakeContainer, FakeKeys, FixedAccess, hand_routes_of

PORT = 47_123
TOKEN = "t0k3n-" + "A" * 40  # 46 characters of the allowed alphabet
OTHER = "t0k3n-" + "B" * 40
AGENT = "ag3nt-" + "C" * 40  # the agent token (S0232): admitted on `POST /mcp` only
HOST = f"127.0.0.1:{PORT}"
CONFIRM = json.dumps({"confirm": "0" * 64}).encode()
APP_KEY = AGENT_KEY  # S0331: the AI app key the fake container's keys admit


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
    return asyncio.run(exchanged(app, method, path, host=host, tokens=tokens, chunks=chunks, headers=headers))


async def exchanged(
    app: FastAPI,
    method: str,
    path: str,
    *,
    host: str | None = HOST,
    tokens: Sequence[str] = (TOKEN,),
    chunks: Sequence[bytes] = (b"",),
    headers: Sequence[tuple[bytes, bytes]] = (),
    body_after: asyncio.Event | None = None,
) -> Exchange:
    """`send` inside a running loop; `body_after`: the body arrives only once it is set (a client still sending)."""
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
        if body_after is not None:
            await body_after.wait()
        if pending:
            chunk = pending.pop(0)
            return {"type": "http.request", "body": chunk, "more_body": bool(pending)}
        await asyncio.sleep(3600)  # pragma: no cover (a disconnect never comes in these tests)
        return {"type": "http.disconnect"}  # pragma: no cover

    async def sink(message: MutableMapping[str, Any]) -> None:
        messages.append(dict(message))

    await app(scope, receive, sink)
    start = next(m for m in messages if m["type"] == "http.response.start")
    raw = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    try:
        parsed: dict[str, Any] = json.loads(raw) if raw else {}
    except ValueError:  # a signed agent answer (S0248 round 1): `raw` holds it
        parsed = {}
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
    routers = (echo_router(),)
    return create_app(
        factory,
        routers=routers,
        callers=Callers.loopback(PORT, TOKEN),
        ops=REGISTRY,
        hand_routes=hand_routes_of(routers),
    )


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


def hello(
    app: FastAPI, nonce: str | None = None, *, key: str = AGENT, extra: Sequence[tuple[bytes, bytes]] = ()
) -> tuple[Exchange, str]:
    """A signed hello (`app.mcp.signing`) with no token: its exchange and the nonce it sent."""
    nonce = nonce or new_nonce()
    named = [(k.lower().encode(), v.encode()) for k, v in hello_headers(key.encode(), nonce).items()]
    return send(app, "POST", "/mcp", tokens=(), headers=(*named, *extra)), nonce


def challenge_of(answer: Exchange, nonce: str) -> str | None:
    found = dict(answer.headers)
    challenge = found.get(CHALLENGE_HEADER.lower().encode(), b"").decode() or None
    proof = found.get(PROOF_HEADER.lower().encode(), b"").decode() or None
    return check_proof(AGENT.encode(), nonce, challenge, proof)


def call(
    app: FastAPI,
    nonce: str,
    challenge: str,
    body: bytes,
    *,
    key: str = AGENT,
    signed_body: bytes | None = None,
    extra: Sequence[tuple[bytes, bytes]] = (),
    path: str = "/mcp",
    method: str = "POST",
    tokens: Sequence[str] = (),
) -> Exchange:
    """A signed call (no token): the body sent, signed as `signed_body` (default: the body itself)."""
    named = call_headers(key.encode(), nonce, challenge, body if signed_body is None else signed_body)
    headers = [(k.lower().encode(), v.encode()) for k, v in named.items()]
    return send(app, method, path, tokens=tokens, chunks=(body,), headers=(*headers, *extra))


PING = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode()


@pytest.mark.error_code("CALLER_NOT_ALLOWED")
@pytest.mark.parametrize(("method", "path"), [*WINDOW_ROUTES, *ROUTES[-3:]])
def test_S0232_the_agent_token_is_refused_on_every_other_route(method: str, path: str) -> None:
    factory = Counting()
    app = product(factory)
    answer = send(app, method, path, tokens=(AGENT,), chunks=(CONFIRM,))
    assert answer.status == 403
    assert answer.body["error"]["code"] == "CALLER_NOT_ALLOWED"
    assert answer.received == 0
    # S0248 round 1: nor a signed call, whose signatures are good on `POST /mcp` only
    hi, nonce = hello(app)
    challenge = challenge_of(hi, nonce)
    assert challenge is not None
    signed = call(app, nonce, challenge, CONFIRM, path=path, method=method)
    assert signed.body["error"]["code"] == "CALLER_NOT_ALLOWED"
    assert factory.calls == 0


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", "/mcp"), ("PUT", "/mcp"), ("POST", "/mcp/"), ("POST", "/MCP"), ("POST", "/api/mcp"), ("POST", "/mcp/x")],
)
def test_S0232_the_agent_token_is_refused_beside_the_agent_route(method: str, path: str) -> None:
    factory = Counting()
    answer = send(product(factory), method, path, tokens=(AGENT,))
    assert answer.body["error"]["code"] == "CALLER_NOT_ALLOWED"
    nonce = new_nonce()
    named = [(k.lower().encode(), v.encode()) for k, v in hello_headers(AGENT.encode(), nonce).items()]
    beside = send(product(factory), method, path, tokens=(), headers=named)
    assert beside.body["error"]["code"] == "CALLER_NOT_ALLOWED"
    assert factory.calls == 0


@pytest.mark.cap("CAP-MCP-SERVER")
def test_S0248_the_signed_exchange_reaches_the_agent_route_and_its_answer_is_signed() -> None:
    factory = Counting()
    app = product(factory)
    hi, nonce = hello(app)
    assert hi.status == 200
    assert hi.raw == b""
    assert factory.calls == 0  # the hello is the gate's own
    assert hi.received == 0
    challenge = challenge_of(hi, nonce)
    assert challenge is not None
    answer = call(app, nonce, challenge, PING)
    assert answer.status == 200
    assert open_answer(AGENT.encode(), nonce, challenge, answer.raw) == b'{"jsonrpc":"2.0","id":1,"result":{}}'
    assert factory.calls == 1


@pytest.mark.error_code("CALLER_NOT_ALLOWED")
def test_S0248_the_raw_agent_token_no_longer_reaches_the_agent_route() -> None:
    """No raw-token fallback (the owner, 2026-12-06: "Signed exchange now (Recommended)")."""
    factory = Counting()
    answer = send(product(factory), "POST", "/mcp", tokens=(AGENT,), chunks=(PING,))
    assert answer.status == 403
    assert answer.received == 0
    assert factory.calls == 0


@pytest.mark.parametrize(
    "extra",
    [
        pytest.param({"key": OTHER}, id="signed with another key"),
        pytest.param({"extra": ((b"content-length", b"5"),)}, id="a hello with a body"),
        pytest.param({"extra": ((b"transfer-encoding", b"chunked"),)}, id="a hello with a chunked body"),
        pytest.param({"extra": ((b"x-ft-agent-challenge", new_nonce().encode()),)}, id="a hello with a challenge"),
        pytest.param({"extra": ((b"x-ft-agent-nonce", new_nonce().encode()),)}, id="two nonces"),
        pytest.param({"extra": ((b"x-ft-agent-key", APP_KEY.encode()),)}, id="a hello with a key (S0331)"),
        pytest.param({"extra": ((b"x-ft-token", AGENT.encode()),)}, id="with the token too"),
        pytest.param({"extra": ((b"origin", b"https://evil.example"),)}, id="with an Origin"),
        pytest.param({"nonce": "short"}, id="a malformed nonce"),
    ],
)
def test_S0248_a_hello_that_is_not_signed_as_ours_is_refused_and_issues_nothing(extra: dict[str, Any]) -> None:
    factory = Counting()
    callers = Callers.loopback(PORT, TOKEN, AGENT)
    app = create_app(factory, callers=callers, ops=REGISTRY)
    answer, _ = hello(app, extra.get("nonce"), key=extra.get("key", AGENT), extra=extra.get("extra", ()))
    assert answer.status == 403
    assert answer.body["error"]["code"] == "CALLER_NOT_ALLOWED"
    assert answer.received == 0
    assert len(callers.challenges) == 0
    assert factory.calls == 0


@pytest.mark.parametrize(
    "case",
    ["another key", "a challenge never issued", "another nonce", "a changed body", "with the token too", "an Origin"],
)
def test_S0248_a_call_that_is_not_signed_as_ours_is_refused_and_nothing_runs(case: str) -> None:
    factory = Counting()
    app = product(factory)
    hi, nonce = hello(app)
    challenge = challenge_of(hi, nonce)
    assert challenge is not None
    match case:
        case "another key":
            answer = call(app, nonce, challenge, PING, key=OTHER)
        case "a challenge never issued":
            answer = call(app, nonce, new_nonce(), PING)
        case "another nonce":
            answer = call(app, new_nonce(), challenge, PING)
        case "a changed body":
            answer = call(app, nonce, challenge, PING.replace(b"ping", b"tools/list"), signed_body=PING)
        case "with the token too":
            answer = call(app, nonce, challenge, PING, tokens=(AGENT,))
        case _:
            answer = call(app, nonce, challenge, PING, extra=((b"origin", b"null"),))
    assert answer.status == 403
    assert answer.body["error"]["code"] == "CALLER_NOT_ALLOWED"
    assert factory.calls == 0
    # S0260: a call that names its challenge with its own nonce uses it up at its headers, before the body, so a
    # wrong signature after the body has burned it; every other refusal leaves it for its own call
    used = case in {"another key", "a changed body"}
    assert call(app, nonce, challenge, PING).status == (403 if used else 200)


def test_S0248_a_call_is_never_replayed() -> None:
    factory = Counting()
    app = product(factory)
    hi, nonce = hello(app)
    challenge = challenge_of(hi, nonce)
    assert challenge is not None
    assert call(app, nonce, challenge, PING).status == 200
    again = call(app, nonce, challenge, PING)
    assert again.status == 403
    assert factory.calls == 1


# -- S0260 (BL-0425, the security red team's F1 of S0248's fresh round): a call's challenge is checked at its headers,
# so a caller without the token never makes the app read and hold a body (INV-10) -------------------------------------

FLOOD = b"x" * MAX_BODY_BYTES  # the largest body the gate would read


def signed_call_headers(nonce: str, challenge: str, body: bytes) -> list[tuple[bytes, bytes]]:
    return [(k.lower().encode(), v.encode()) for k, v in call_headers(AGENT.encode(), nonce, challenge, body).items()]


@pytest.mark.error_code("CALLER_NOT_ALLOWED")
@pytest.mark.parametrize("framing", ["declared", "chunked"])
@pytest.mark.parametrize("case", ["never issued", "issued for another nonce", "used before"])
def test_S0260_a_call_whose_challenge_is_not_live_for_its_nonce_is_refused_before_its_body(
    case: str, framing: str
) -> None:
    """The red team's body flood, one connection of it: a call's headers that name a challenge the app did not issue
    for this nonce, or used already, followed by a 1 MiB body. The gate answers at the headers and never asks for the
    body; a body the caller already sent is never read (`received == 0`)."""
    factory = Counting()
    app = product(factory)
    hi, nonce = hello(app)
    challenge = challenge_of(hi, nonce)
    assert challenge is not None
    match case:
        case "never issued":
            named, named_nonce = new_nonce(), nonce
        case "issued for another nonce":
            named, named_nonce = challenge, new_nonce()
        case _:
            assert call(app, nonce, challenge, PING).status == 200
            named, named_nonce = challenge, nonce
    length = (b"content-length", str(len(FLOOD)).encode())
    framed = length if framing == "declared" else (b"transfer-encoding", b"chunked")
    headers = (*signed_call_headers(named_nonce, named, FLOOD), framed)
    answer = send(app, "POST", "/mcp", tokens=(), chunks=(FLOOD[:65536], FLOOD[65536:]), headers=headers)
    assert answer.status == 403
    assert answer.body["error"]["code"] == "CALLER_NOT_ALLOWED"
    assert answer.received == 0
    assert answer.closes()
    if case == "issued for another nonce":  # left for its own call
        assert call(app, nonce, challenge, PING).status == 200
        assert factory.calls == 1
    else:
        assert factory.calls == (1 if case == "used before" else 0)


@pytest.mark.error_code("CALLER_NOT_ALLOWED")
def test_S0260_two_calls_that_name_one_challenge_admit_one_and_the_other_reads_nothing() -> None:
    """A challenge checked at the headers, then raced by a second use: the first call is still sending its body
    when a second names the same challenge. The challenge was used at the first call's headers, so the second is
    refused before its body, and the first goes on."""
    factory = Counting()
    app = product(factory)
    hi, nonce = hello(app)
    challenge = challenge_of(hi, nonce)
    assert challenge is not None
    headers = signed_call_headers(nonce, challenge, PING)

    async def race() -> tuple[Exchange, Exchange]:
        arrives = asyncio.Event()
        first = asyncio.create_task(
            exchanged(app, "POST", "/mcp", tokens=(), chunks=(PING,), headers=headers, body_after=arrives)
        )
        for _ in range(20):  # let the first call reach its body's read
            await asyncio.sleep(0)
        second = await exchanged(app, "POST", "/mcp", tokens=(), chunks=(PING,), headers=headers)
        arrives.set()
        return await first, second

    first, second = asyncio.run(race())
    assert first.status == 200
    assert second.status == 403
    assert second.body["error"]["code"] == "CALLER_NOT_ALLOWED"
    assert second.received == 0
    assert factory.calls == 1


def test_S0260_a_claim_is_only_a_calls() -> None:
    """`Callers.claim` asked about a hello's headers, or a call's with a header too many, claims nothing."""
    callers = Callers.loopback(PORT, TOKEN, AGENT)
    nonce = new_nonce()
    challenge = callers.challenges.issue(nonce)
    named = signed_call_headers(nonce, challenge, PING)
    hello_named = [(k.lower().encode(), v.encode()) for k, v in hello_headers(AGENT.encode(), nonce).items()]
    assert callers.claim(hello_named) is None
    assert callers.claim([(b"x-ft-agent-step", b"hello"), *named[1:]]) is None
    assert callers.claim([h for h in named if h[0] != b"x-ft-agent-challenge"]) is None
    assert len(callers.challenges) == 1  # neither used it
    claimed = callers.claim(named)
    assert claimed is not None
    assert (claimed.nonce, claimed.challenge) == (nonce, challenge)
    assert callers.call(claimed, PING)
    assert not callers.call(claimed, PING + b" ")


@pytest.mark.error_code("REQUEST_TOO_LARGE")
def test_S0260_a_live_challenge_with_a_body_over_the_limit_is_used_and_its_body_never_read() -> None:
    factory = Counting()
    app = product(factory)
    hi, nonce = hello(app)
    challenge = challenge_of(hi, nonce)
    assert challenge is not None
    over = (b"content-length", str(MAX_BODY_BYTES + 1).encode())
    answer = send(app, "POST", "/mcp", tokens=(), headers=(*signed_call_headers(nonce, challenge, PING), over))
    assert answer.body["error"]["code"] == "REQUEST_TOO_LARGE"
    assert answer.received == 0
    assert call(app, nonce, challenge, PING).status == 403  # used at the headers
    assert factory.calls == 0


def test_S0248_the_challenges_are_bounded_and_the_oldest_goes_first() -> None:
    made = iter(f"{i:043d}" for i in range(Challenges.MOST + 1))
    challenges = Challenges(lambda: next(made))
    nonce = new_nonce()
    first = challenges.issue(nonce)
    for _ in range(Challenges.MOST):
        challenges.issue(nonce)
    assert len(challenges) == Challenges.MOST
    assert challenges.use(first, nonce) is False
    assert challenges.use(f"{1:043d}", nonce) is True
    assert challenges.use(f"{1:043d}", nonce) is False


def test_S0248_the_gates_exchange_headers_are_the_signings() -> None:
    names = (STEP_HEADER, NONCE_HEADER, CHALLENGE_HEADER, SIGNATURE_HEADER, KEY_HEADER)  # S0331: the key is one
    exchange = callers_module.EXCHANGE_HEADERS
    assert exchange == tuple((n.lower().encode(), n) for n in names)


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
    app = product(factory)
    hi, nonce = hello(app)
    challenge = challenge_of(hi, nonce)
    assert challenge is not None
    answer = call(app, nonce, challenge, ping, extra=((b"origin", origin),))
    assert answer.body["error"]["code"] == "CALLER_NOT_ALLOWED"
    assert factory.calls == 0
    assert answer.received == 0


def test_S0232_the_windows_own_request_with_an_origin_is_served() -> None:
    """A browser puts `Origin` on the window's own POSTs: only the agents' route refuses it."""
    factory = Counting()
    answer = send(product(factory), "POST", "/api/switch/stay", headers=((b"origin", f"http://{HOST}".encode()),))
    assert answer.body.get("error", {}).get("code") != "CALLER_NOT_ALLOWED"
    assert factory.calls == 1


# -- S0331 (BL-0518 K1b; `design/specs/verticals/S-K-ai-app-keys.md` §3 "When it is checked", §4.1 step 3; the
# technical review's T11-T13): the AI app's key rides on the call, unsigned, one ASCII header of the exchange, and is
# taken only once the call's signature holds ------------------------------------------------------------------------


def keyed_call(app: FastAPI, nonce: str, challenge: str, *keys: bytes, signed_body: bytes | None = None) -> Exchange:
    return call(app, nonce, challenge, PING, signed_body=signed_body, extra=tuple((b"x-ft-agent-key", k) for k in keys))


@pytest.mark.cap("CAP-MCP-KEYS")
def test_S0331_a_signed_call_hands_its_key_to_the_route_which_checks_it_once() -> None:
    factory = Counting()
    app = product(factory)
    keys = factory.container.keys
    assert isinstance(keys, FakeKeys)
    hi, nonce = hello(app)
    challenge = challenge_of(hi, nonce)
    assert challenge is not None
    assert keyed_call(app, nonce, challenge, APP_KEY.encode()).status == 200
    assert keys.checked == [APP_KEY]
    assert keys.uses == [("testkey0001", None)]  # this raw call claims no client name


@pytest.mark.cap("CAP-MCP-KEYS")
@pytest.mark.error_code("CALLER_NOT_ALLOWED")
@pytest.mark.parametrize("case", ["another token", "a changed body"])
def test_S0331_a_key_on_a_call_whose_signature_does_not_hold_is_never_looked_up(case: str) -> None:
    """T13: the key is taken only after the signature holds: a refused call never reaches the keys."""
    factory = Counting()
    app = product(factory)
    keys = factory.container.keys
    assert isinstance(keys, FakeKeys)
    hi, nonce = hello(app)
    challenge = challenge_of(hi, nonce)
    assert challenge is not None
    if case == "another token":
        named = call_headers(OTHER.encode(), nonce, challenge, PING, APP_KEY)
        headers = [(k.lower().encode(), v.encode()) for k, v in named.items()]
        answer = send(app, "POST", "/mcp", tokens=(), chunks=(PING,), headers=headers)
    else:
        answer = keyed_call(app, nonce, challenge, APP_KEY.encode(), signed_body=PING + b" ")
    assert answer.status == 403
    assert answer.body["error"]["code"] == "CALLER_NOT_ALLOWED"
    assert factory.calls == 0
    assert keys.checked == []
    assert keys.uses == []


@pytest.mark.cap("CAP-MCP-KEYS")
@pytest.mark.error_code("CALLER_NOT_ALLOWED")
@pytest.mark.parametrize(
    "sent",
    [
        pytest.param((APP_KEY.encode(), APP_KEY.encode()), id="the key twice"),
        pytest.param((APP_KEY.encode(), b"ftk_other"), id="two keys"),
        pytest.param(("ftk_caf\u00e9".encode(),), id="not ASCII"),
    ],
)
def test_S0331_a_doubled_or_non_ascii_key_refuses_the_call_before_its_challenge_is_used(
    sent: tuple[bytes, ...],
) -> None:
    """T12: the key is one of the exchange's single ASCII headers; a call that breaks that is refused at its headers,
    its body never read and its challenge left for its own call (D1)."""
    factory = Counting()
    app = product(factory)
    keys = factory.container.keys
    assert isinstance(keys, FakeKeys)
    hi, nonce = hello(app)
    challenge = challenge_of(hi, nonce)
    assert challenge is not None
    answer = keyed_call(app, nonce, challenge, *sent)
    assert answer.status == 403
    assert answer.body["error"]["code"] == "CALLER_NOT_ALLOWED"
    assert answer.received == 0
    assert factory.calls == 0
    assert keys.checked == []
    assert keyed_call(app, nonce, challenge, APP_KEY.encode()).status == 200  # left for its own call


@pytest.mark.cap("CAP-MCP-KEYS")
def test_S0331_a_call_without_a_key_or_with_any_ascii_text_as_one_is_admitted_and_checked_by_the_route() -> None:
    """A key the list does not admit is not the gate's business: the call is the user's own bridge's (it proved the
    launch token), and the MCP server answers it as keyless (`tests/mcp/test_keys_gate.py`)."""
    factory = Counting()
    app = product(factory)
    keys = factory.container.keys
    assert isinstance(keys, FakeKeys)
    for sent in ((), (b"not a key",), (b"",)):
        hi, nonce = hello(app)
        challenge = challenge_of(hi, nonce)
        assert challenge is not None
        assert keyed_call(app, nonce, challenge, *sent).status == 200
    assert keys.checked == ["not a key", ""]
    assert keys.uses == []


@pytest.mark.cap("CAP-MCP-KEYS")
def test_S0331_a_claim_carries_the_key_and_never_shows_it() -> None:
    callers = Callers.loopback(PORT, TOKEN, AGENT)
    nonce = new_nonce()
    challenge = callers.challenges.issue(nonce)
    named = [
        (k.lower().encode(), v.encode())
        for k, v in call_headers(AGENT.encode(), nonce, challenge, PING, APP_KEY).items()
    ]
    claimed = callers.claim(named)
    assert claimed is not None
    assert claimed.key == APP_KEY
    assert APP_KEY not in repr(claimed)
    assert callers.call(claimed, PING)  # the key is outside the signature (T11: `ft-mcp-call-1` kept)
