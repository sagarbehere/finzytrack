"""Who may call the sidecar: the caller gate (S0194, BL-0115; ADR-0040 amendment of 2026-11-30; ARCHITECTURE §4.2).

Owner, 2026-10-28: "For the security question, option 1.": every API request carries the shell token, and the server
refuses a `Host` other than `127.0.0.1:<port>` or `localhost:<port>`. A web page in the user's browser can send
requests to the loopback port (writes as CSRF) and, through DNS rebinding, read the answers; it has neither our token
nor our `Host`.

`CallerGate` is the outermost of our ASGI middlewares, so it runs before the edge (`app.api.errors.Edge`) makes a
request context, calls the container factory or reads the body. In order, for every HTTP request, whatever its route,
method or path:

1. exactly one `Host` header, byte for byte `127.0.0.1:<port>` or `localhost:<port>` for the port this sidecar bound;
2. exactly one `X-FT-Token` header, equal to the launch's token (compared in constant time);
3. the body: a declared `Content-Length` over `MAX_BODY_BYTES` is refused without reading; otherwise the body is read
   up to the limit (one that grows past it is refused) and handed to the app as it came.

A failed 1 or 2 answers `CALLER_NOT_ALLOWED` (one code, so the caller learns nothing it did not send), a failed 3
`REQUEST_TOO_LARGE`; neither is logged (a hostile page could fill the log; the shell sees its own refusals) and both
carry the request id `unassigned`, the edge's value for an answer given before the request had a container; both
close the connection, so the server never reads on into a refused body (SEC-F1). No route is exempt today, `/health`
included: every caller starts the sidecar and so holds the token from the start. There is no CORS: a preflight carries
no token and is refused like any other request. The one planned exception (owner, 2026-11-30, "Let's go with option
1"; ADR-0040 amendment): once the sidecar serves the app bundle (BL-0095 / BL-0324), `GET`/`HEAD` of the bundle's own
files, by an explicit allowlist from the build output, pass without the token, still behind the `Host` check.

The token is never logged, never in a URL and never in argv: `app.main` reads it from the environment and the
settings' `repr` hides it (INV-23).

**The agent token** (S0232; `design/specs/shared-layer.md` §4.2, the technical review's T6): outside AI agents reach
the sidecar through the MCP bridge, which holds a second token, made fresh by the sidecar at each start and handed
over only in the run file (`app.main`, `mcp.json`, mode 0600). The gate admits it **only on `POST /mcp`**
(`AGENT_PATH`), and admits only it there: the agent token on any other method or path, the shell token on
`POST /mcp`, or both tokens, are `CALLER_NOT_ALLOWED`, refused like every other caller (same text, nothing read).
A `POST /mcp` that carries an `Origin` header, whatever its value, is refused the same way (MCP's HTTP transport: a
server must validate `Origin`; our bridge sends none, and only a browser adds one, S0232 round 1). An
app built without an agent token admits no agent. The caller the gate admitted is put in the request's ASGI scope
(`CALLER_KEY`: `window` or `agent`), so the MCP route can check it again. The `Host` check is the same for both.
Whether agents are allowed at all is not the gate's business: an admitted agent whose access is off is told so by the
dispatcher (`AGENT_ACCESS_OFF`), as a tool error the agent can show its user.
"""

from __future__ import annotations

import hmac
import re
from collections.abc import Awaitable, Callable, MutableMapping
from dataclasses import dataclass, field
from typing import Any, Literal

from fastapi.responses import JSONResponse

from app.api.errors import UNASSIGNED, error_body, status_for
from app.platform.errors import ErrorCode, spec_for

type Scope = MutableMapping[str, Any]
type Message = MutableMapping[str, Any]
type Receive = Callable[[], Awaitable[Message]]
type Send = Callable[[Message], Awaitable[None]]
type AsgiApp = Callable[[Scope, Receive, Send], Awaitable[None]]

TOKEN_HEADER = "X-FT-Token"  # noqa: S105 (a header name, not a secret)
"""The request header that carries the shell token (`createApi` sends it on every request), or the agent token."""

CLIENT_HEADER = "X-FT-Client"
"""The MCP client's name as it claims it (the bridge sends `clientInfo.name`; never verified, T6)."""

AGENT_PATH = "/mcp"
"""The one path the agent token reaches, with `POST` only (S0232)."""

CALLER_KEY = "ft.caller"
"""The ASGI scope key where the gate leaves who it admitted: `window` or `agent`."""

MAX_BODY_BYTES = 1024 * 1024
"""The largest request body the edge reads (1 MiB). Today's largest body, Quit anyway's facts or a blocked screen's
`{"confirm": …}`, is under 200 bytes; a route that takes a file (M5's import) raises it for its own path."""

_TOKEN = re.compile(r"[A-Za-z0-9_-]{32,128}")
_HOST = b"host"
_TOKEN_KEY = b"x-ft-token"  # TOKEN_HEADER as ASGI spells a header name (a test holds them equal)
_LENGTH = b"content-length"
_ORIGIN = b"origin"


def valid_token(text: str) -> bool:
    """32 to 128 characters of `A-Z a-z 0-9 - _` (the shell's is 32 random bytes in base64url, 43 characters)."""
    return _TOKEN.fullmatch(text) is not None


type Admitted = Literal["window", "agent"]


@dataclass(frozen=True, slots=True)
class Callers:
    """The callers the gate admits: the `Host` values, the shell token and the agent token (empty: no agent). Its
    `repr` never shows a token."""

    hosts: frozenset[bytes]
    token: bytes = field(repr=False)
    agent_token: bytes = field(default=b"", repr=False)

    @classmethod
    def loopback(cls, port: int, token: str, agent_token: str | None = None) -> Callers:
        if not valid_token(token):
            msg = "the shell token must be 32 to 128 characters of A-Z, a-z, 0-9, - and _"
            raise ValueError(msg)
        if agent_token is not None and (not valid_token(agent_token) or agent_token == token):
            msg = "the agent token must be 32 to 128 characters of A-Z, a-z, 0-9, - and _, and not the shell token"
            raise ValueError(msg)
        hosts = frozenset({f"127.0.0.1:{port}".encode(), f"localhost:{port}".encode()})
        return cls(hosts, token.encode(), (agent_token or "").encode())

    @classmethod
    def nobody(cls) -> Callers:
        """Admits no request: for an app that is only exported, never served (`app.api.contract`)."""
        return cls(frozenset(), b"")

    def admits(self, headers: list[tuple[bytes, bytes]], method: str = "GET", path: str = "") -> Admitted | None:
        """Who this request is (the module's docstring), or None: refused."""
        hosts = [v for k, v in headers if k == _HOST]
        tokens = [v for k, v in headers if k == _TOKEN_KEY]
        if len(hosts) != 1 or hosts[0] not in self.hosts or len(tokens) != 1:
            return None
        if method == "POST" and path == AGENT_PATH:
            if any(k == _ORIGIN for k, _ in headers):  # an agent's client is no web page (S0232 round 1)
                return None
            expected, who = self.agent_token, "agent"
        else:
            expected, who = self.token, "window"
        if not expected or not hmac.compare_digest(tokens[0], expected):
            return None
        return who


def _declared_length(headers: list[tuple[bytes, bytes]]) -> int | None:
    """The one `Content-Length`, or None when there is none or it is not one decimal number (the server, h11, refuses
    those before us; the read below still holds the limit)."""
    values = [v for k, v in headers if k == _LENGTH]
    if len(values) != 1 or not values[0].isdigit():
        return None
    return int(values[0])


class _TooLarge(Exception):
    """The body grew past the limit while it was read."""


async def _read_body(receive: Receive, limit: int) -> list[Message]:
    """Every `http.request` message of the body, at most `limit` bytes in all, else `_TooLarge`."""
    messages: list[Message] = []
    size = 0
    while True:
        message = await receive()
        messages.append(message)
        if message["type"] != "http.request":
            return messages  # a disconnect: the app sees it as it came
        size += len(message.get("body", b""))
        if size > limit:
            raise _TooLarge
        if not message.get("more_body", False):
            return messages


async def _refuse(code: ErrorCode, send: Send) -> None:
    """The envelope's error for `code`, with no request context (nothing was asked of the container), and the
    connection closed after it (S0194 security round 1 SEC-F1): on a kept-alive connection the server (uvicorn, h11)
    would otherwise read and discard the rest of a refused request's body, however large, to reuse the connection."""
    spec = spec_for(code)
    if spec is None:  # ErrorCode and the registry are held equal by a test
        raise LookupError(code)
    response = JSONResponse(
        error_body(spec, UNASSIGNED, None, None),
        status_code=status_for(spec.error_class, str(spec.code)),
        headers={"connection": "close"},
    )
    await send({"type": "http.response.start", "status": response.status_code, "headers": response.raw_headers})
    await send({"type": "http.response.body", "body": response.body})


class CallerGate:
    """ASGI middleware: refuses every HTTP request but the window's before anything else runs (module docstring)."""

    def __init__(self, app: AsgiApp, callers: Callers, max_body_bytes: int = MAX_BODY_BYTES) -> None:
        self.app = app
        self.callers = callers
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":  # the server's own start and stop (off in `app.main.server_config`)
            await self.app(scope, receive, send)
            return
        if scope["type"] != "http":  # a websocket (uvicorn serves none, `ws="none"`): refused, never passed on
            await send({"type": "websocket.close", "code": 1008})
            return
        headers: list[tuple[bytes, bytes]] = list(scope.get("headers", ()))
        who = self.callers.admits(headers, str(scope.get("method", "")), str(scope.get("path", "")))
        if who is None:
            await _refuse(ErrorCode.CALLER_NOT_ALLOWED, send)
            return
        scope[CALLER_KEY] = who
        declared = _declared_length(headers)
        if declared is not None and declared > self.max_body_bytes:
            await _refuse(ErrorCode.REQUEST_TOO_LARGE, send)
            return
        try:
            body = await _read_body(receive, self.max_body_bytes)
        except _TooLarge:
            await _refuse(ErrorCode.REQUEST_TOO_LARGE, send)
            return

        async def replay() -> Message:
            if body:
                return body.pop(0)
            return await receive()  # after the body: a disconnect, as the server sends it

        await self.app(scope, replay, send)
