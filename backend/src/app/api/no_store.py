"""Every answer of the sidecar is `Cache-Control: no-store` (S1038 fix round 1; the verifier's F2, the red team's I-1).

An answer tells the state of now (a switch, a key list, an operation's result, a refusal of it), and the AI apps' key is
told once (S-K §3); nothing of it belongs in a cache. Before the fix only an operation's answer that passed said so; a
refusal (a 422 from validation, a 404 or a 409 from a store, a 405 from routing, the caller gate's 403) did not, since
each is made by its own handler. This ASGI middleware is the one place: it wraps the whole app, outside the caller gate,
and only adds the header to the answer's start (it reads nothing of the request), replacing any other `Cache-Control`.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any, Final

type Scope = MutableMapping[str, Any]
type Message = MutableMapping[str, Any]
type Receive = Callable[[], Awaitable[Message]]
type Send = Callable[[Message], Awaitable[None]]
type AsgiApp = Callable[[Scope, Receive, Send], Awaitable[None]]

__all__ = ["NoStore"]

_HEADER: Final = b"cache-control"
_VALUE: Final = b"no-store"


class NoStore:
    """ASGI middleware: `Cache-Control: no-store` on every HTTP answer (the module's docstring)."""

    def __init__(self, app: AsgiApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def no_store(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers: list[tuple[bytes, bytes]] = [
                    (k, v) for k, v in message.get("headers", ()) if bytes(k).lower() != _HEADER
                ]
                headers.append((_HEADER, _VALUE))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, no_store)
