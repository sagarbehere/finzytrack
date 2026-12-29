"""Who may call the sidecar: the caller gate (S0194, BL-0115; ADR-0040 amendment of 2026-11-30; ARCHITECTURE §4.2).

Owner, 2026-10-28: "For the security question, option 1.": every API request carries the shell token, and the server
refuses a `Host` other than `127.0.0.1:<port>` or `localhost:<port>`. A web page in the user's browser can send
requests to the loopback port (writes as CSRF) and, through DNS rebinding, read the answers; it has neither our token
nor our `Host`.

`CallerGate` wraps the edge, inside only `app.api.no_store.NoStore` (which adds a header to the answer and reads
nothing; S1038), so it runs before the edge (`app.api.errors.Edge`) makes a request context, calls the container
factory or reads the body. In order, for every HTTP request, whatever its route, method or path:

1. exactly one `Host` header, byte for byte `127.0.0.1:<port>` or `localhost:<port>` for the port this sidecar bound;
2. exactly one `X-FT-Token` header, equal to the launch's token (compared in constant time);
3. the body (for an agent's call, after its challenge, below): a declared `Content-Length` over `MAX_BODY_BYTES` is
   refused without reading; otherwise the body is read up to the limit (one that grows past it is refused) and
   handed to the app as it came.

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
over only in the run file (`app.main`, `mcp.json`, mode 0600). **Since S0248 round 1 the agent token is never sent**
(the owner, 2026-12-06: "Signed exchange now (Recommended)"; `app.mcp.signing`): on `POST /mcp` (`AGENT_PATH`) only,
the gate admits the signed exchange and nothing else: a request with `X-FT-Token` there (either token: no raw-token
fallback), an `Origin` header (only a browser adds one, S0232 round 1), or no agent token in this app is
`CALLER_NOT_ALLOWED`. The rest of its headers name the step:
- **hello** (`X-FT-Agent-Step: hello`, one nonce, one signature, an empty body): when the signature holds, the gate
  itself answers 200 at once with a fresh challenge and its proof (`Challenges.issue`, `proof_signature`); nothing
  reaches the app;
- **call** (`X-FT-Agent-Step: call`, the nonce, the challenge, the signature over the body): first, from the headers
  alone, the challenge is used up (`Callers.claim`, `Challenges.use`: issued for this nonce and not used before, so a
  call is never replayed); a call whose challenge is not live for its nonce is refused before any byte of its body is
  read (S0260, BL-0425: only a caller that signed a hello with the token can make the app read a body, INV-10). Then
  the body is read (within `MAX_BODY_BYTES`) and its signature checked in constant time (a wrong one has still used
  the challenge up: the bridge makes a fresh hello for every request); then the request goes on as the agent, with
  its nonce and challenge in the scope (`AGENT_EXCHANGE_KEY`), which the MCP route signs its answer with;
- **the AI app's key** (S0331, BL-0518 K1b; `design/specs/verticals/S-K-ai-app-keys.md` §3, §4.1): a call may also
  carry `X-FT-Agent-Key`, unsigned, one of the exchange's headers (at most once, ASCII, else the call is refused like
  any doubled exchange header); a hello never does (the key goes only after the app's proof). The gate leaves its
  text in the scope (`AGENT_KEY_SCOPE`) only once the call's signature holds, and never looks it up: the MCP route
  checks it against the AI app keys (`app.platform.agent_keys.AgentKeys.check`), so no key is looked up before the
  signature holds (the technical review's T13). A call with no key, or one the list does not admit, is still
  admitted: the bridge proved the launch token, so it is the user's own; the MCP server tells it it has no key.
Every failure is `CALLER_NOT_ALLOWED`, the same text. The agent token's signatures are good on `POST /mcp` only: any
other method or path takes the window's shell token as before. The caller the gate admitted is put in the request's
ASGI scope (`CALLER_KEY`: `window` or `agent`; for a proved hello too, which reaches no route), so the MCP route can
check it again, and the server keeps an admitted caller's kept-alive connection out of its cap on waiting connections
(`app.main.CappedH11`, S0299). The `Host` check is the same for both. Whether agents are allowed at all is not the
gate's business: an admitted agent whose access is off is told so by the dispatcher (`AGENT_ACCESS_OFF`), as a tool
error the agent can show its user.
"""

from __future__ import annotations

import hmac
import re
from collections.abc import Awaitable, Callable, MutableMapping
from dataclasses import dataclass, field
from typing import Any, Final, Literal

from fastapi.responses import JSONResponse

from app.api.errors import UNASSIGNED, error_body, status_for
from app.mcp.signing import (
    CHALLENGE_HEADER,
    KEY_HEADER,
    NONCE_HEADER,
    PROOF_HEADER,
    SIGNATURE_HEADER,
    STEP_HEADER,
    Challenges,
    answer_signature,
    call_signature,
    hello_signature,
    proof_signature,
    valid_nonce,
)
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

AGENT_EXCHANGE_KEY = "ft.agent_exchange"
"""The ASGI scope key where the gate leaves an admitted call's `(nonce, challenge)`, which its answer is signed with."""

AGENT_KEY_SCOPE = "ft.agent_key"
"""The ASGI scope key where the gate leaves an admitted call's `X-FT-Agent-Key` text, or None (S0331)."""

MAX_BODY_BYTES = 1024 * 1024
"""The largest request body the edge reads (1 MiB). Today's largest body, Quit anyway's facts or a blocked screen's
`{"confirm": …}`, is under 200 bytes. No route takes a file's bytes: a file is named by its path and read by the
sidecar (shared-layer §4.3, `app.platform.file_read`; A-import T6, S1500), and a bulk edit is one `scope` edit
(B-J11), so no operation needs more."""

_TOKEN = re.compile(r"[A-Za-z0-9_-]{32,128}")
_HOST = b"host"
_TOKEN_KEY = b"x-ft-token"  # TOKEN_HEADER as ASGI spells a header name (a test holds them equal)
_LENGTH = b"content-length"
_ORIGIN = b"origin"
_ENCODING = b"transfer-encoding"


def valid_token(text: str) -> bool:
    """32 to 128 characters of `A-Z a-z 0-9 - _` (the shell's is 32 random bytes in base64url, 43 characters)."""
    return _TOKEN.fullmatch(text) is not None


type Seen = Literal["window", "hello", "call"]


@dataclass(frozen=True, slots=True)
class Claim:
    """A call whose challenge the gate has used up for it (`Callers.claim`), its body not read yet."""

    nonce: str
    challenge: str
    signature: str = field(repr=False)
    key: str | None = field(default=None, repr=False)  # S0331: the AI app's key as sent, not looked up here


@dataclass(frozen=True, slots=True)
class Callers:
    """The callers the gate admits: the `Host` values, the shell token and the agent token (empty: no agent), and the
    agent exchange's challenges. Its `repr` never shows a token."""

    hosts: frozenset[bytes]
    token: bytes = field(repr=False)
    agent_token: bytes = field(default=b"", repr=False)
    challenges: Challenges = field(default_factory=Challenges, repr=False, compare=False)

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

    def admits(self, headers: list[tuple[bytes, bytes]], method: str = "GET", path: str = "") -> Seen | None:
        """Who this request is by its headers (the module's docstring): the window, or a signed agent exchange whose
        signature is checked with its body (`hello`, `call`); None: refused."""
        hosts = [v for k, v in headers if k == _HOST]
        if len(hosts) != 1 or hosts[0] not in self.hosts:
            return None
        tokens = [v for k, v in headers if k == _TOKEN_KEY]
        if method == "POST" and path == AGENT_PATH:
            if tokens or any(k == _ORIGIN for k, _ in headers) or not self.agent_token:
                return None  # no token on the agent route, ever (S0248 round 1); no web page (S0232 round 1)
            return _step(headers)
        if len(tokens) != 1 or not self.token or not hmac.compare_digest(tokens[0], self.token):
            return None
        return "window"

    def hello(self, headers: list[tuple[bytes, bytes]]) -> tuple[str, str] | None:
        """A signed hello's answer `(challenge, proof)`, or None: refused."""
        named = _exchange_headers(headers)
        if named is None or named.get(STEP_HEADER) != "hello" or frozenset(named) != _HELLO:
            return None
        nonce, signature = named[NONCE_HEADER], named[SIGNATURE_HEADER]
        if not valid_nonce(nonce) or not _same(signature, hello_signature(self.agent_token, nonce)):
            return None
        challenge = self.challenges.issue(nonce)
        return challenge, proof_signature(self.agent_token, nonce, challenge)

    def claim(self, headers: list[tuple[bytes, bytes]]) -> Claim | None:
        """A call's claim when its challenge was issued for its nonce and not used: used up now, from the headers
        alone, before any byte of its body is read (S0260, BL-0425); else None. Using it here, not after the body,
        makes the check and the use one step: two calls that name one challenge never both read a body."""
        named = _exchange_headers(headers)
        if named is None or named.get(STEP_HEADER) != "call" or frozenset(named) not in (_CALL, _KEYED_CALL):
            return None
        nonce, challenge = named[NONCE_HEADER], named[CHALLENGE_HEADER]
        if not self.challenges.use(challenge, nonce):  # only a well-formed challenge for a well-formed nonce is issued
            return None
        return Claim(nonce, challenge, named[SIGNATURE_HEADER], named.get(KEY_HEADER))

    def call(self, claim: Claim, body: bytes) -> bool:
        """Whether a claimed call's signature over its body holds."""
        return _same(claim.signature, call_signature(self.agent_token, claim.nonce, claim.challenge, body))

    def answer_signature(self, nonce: str, challenge: str, answer: bytes) -> str:
        """The signature of an admitted call's answer (`app.api.mcp_route`)."""
        return answer_signature(self.agent_token, nonce, challenge, answer)


_HELLO = frozenset({STEP_HEADER, NONCE_HEADER, SIGNATURE_HEADER})
_CALL = frozenset({STEP_HEADER, NONCE_HEADER, CHALLENGE_HEADER, SIGNATURE_HEADER})
_KEYED_CALL = frozenset({STEP_HEADER, NONCE_HEADER, CHALLENGE_HEADER, SIGNATURE_HEADER, KEY_HEADER})  # S0331
EXCHANGE_HEADERS: Final = (  # each header as ASGI spells it (lower case), and its name (a test holds them equal)
    (b"x-ft-agent-step", STEP_HEADER),
    (b"x-ft-agent-nonce", NONCE_HEADER),
    (b"x-ft-agent-challenge", CHALLENGE_HEADER),
    (b"x-ft-agent-signature", SIGNATURE_HEADER),
    (b"x-ft-agent-key", KEY_HEADER),  # S0331: at most once and ASCII, as every exchange header
)


def _step(headers: list[tuple[bytes, bytes]]) -> Literal["hello", "call"] | None:
    """The agent exchange's step its headers name, when they are its own and well formed (nothing read yet): a hello
    with no body (no `Content-Length` but 0, no `Transfer-Encoding`) and no key, or a call with its four headers and
    perhaps the AI app's key (S0331)."""
    named = _exchange_headers(headers)
    if named is None:
        return None
    step = named.get(STEP_HEADER)
    if step == "hello" and frozenset(named) == _HELLO and valid_nonce(named[NONCE_HEADER]):
        lengths = [v for k, v in headers if k == _LENGTH]
        if lengths not in ([], [b"0"]) or any(k == _ENCODING for k, _ in headers):
            return None
        return "hello"
    if step == "call" and frozenset(named) in (_CALL, _KEYED_CALL) and valid_nonce(named[NONCE_HEADER]):
        return "call" if valid_nonce(named[CHALLENGE_HEADER]) else None
    return None


def _exchange_headers(headers: list[tuple[bytes, bytes]]) -> dict[str, str] | None:
    """The exchange's headers by name, each at most once and ASCII; None when one is doubled or not ASCII."""
    named: dict[str, str] = {}
    for key, value in headers:
        name = next((n for k, n in EXCHANGE_HEADERS if k == key), None)
        if name is None:
            continue
        if name in named:
            return None
        try:
            named[name] = value.decode("ascii")
        except UnicodeDecodeError:
            return None
    return named


def _same(given: str, expected: str) -> bool:
    return hmac.compare_digest(given.encode(), expected.encode())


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
        seen = self.callers.admits(headers, str(scope.get("method", "")), str(scope.get("path", "")))
        if seen is None:
            await _refuse(ErrorCode.CALLER_NOT_ALLOWED, send)
            return
        if seen == "hello":  # no body (`_step`): answered here, nothing read, nothing reaches the app
            answered = self.callers.hello(headers)
            if answered is None:
                await _refuse(ErrorCode.CALLER_NOT_ALLOWED, send)
            else:
                scope[CALLER_KEY] = "agent"  # S0299: the server keeps this connection for its call (`CappedH11`)
                await _proved(answered, send)
            return
        claimed: Claim | None = None
        if seen == "call":  # its challenge, from the headers alone: no body is read for a caller without the token
            claimed = self.callers.claim(headers)
            if claimed is None:
                await _refuse(ErrorCode.CALLER_NOT_ALLOWED, send)
                return
        declared = _declared_length(headers)
        if declared is not None and declared > self.max_body_bytes:
            await _refuse(ErrorCode.REQUEST_TOO_LARGE, send)
            return
        try:
            body = await _read_body(receive, self.max_body_bytes)
        except _TooLarge:
            await _refuse(ErrorCode.REQUEST_TOO_LARGE, send)
            return
        if claimed is not None:
            bytes_in = b"".join(m.get("body", b"") for m in body if m["type"] == "http.request")
            if not self.callers.call(claimed, bytes_in):
                await _refuse(ErrorCode.CALLER_NOT_ALLOWED, send)
                return
            scope[CALLER_KEY] = "agent"
            scope[AGENT_EXCHANGE_KEY] = (claimed.nonce, claimed.challenge)
            scope[AGENT_KEY_SCOPE] = claimed.key  # S0331: only now that the signature holds (T13)
        else:
            scope[CALLER_KEY] = "window"

        async def replay() -> Message:
            if body:
                return body.pop(0)
            return await receive()  # after the body: a disconnect, as the server sends it

        await self.app(scope, replay, send)


async def _proved(answered: tuple[str, str], send: Send) -> None:
    """The hello's answer: the challenge and its proof, no body (the connection stays open for the call)."""
    challenge, proof = answered
    headers = [
        (CHALLENGE_HEADER.lower().encode(), challenge.encode()),
        (PROOF_HEADER.lower().encode(), proof.encode()),
        (b"content-length", b"0"),
    ]
    await send({"type": "http.response.start", "status": 200, "headers": headers})
    await send({"type": "http.response.body", "body": b""})
