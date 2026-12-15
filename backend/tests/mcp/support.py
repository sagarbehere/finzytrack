"""An outside agent's client for the tests (S0232): JSON-RPC over `POST /mcp`, in process (httpx's ASGI transport; no
server, no socket, no real MCP client configured anywhere, INV-24). Since S0248 round 1 it speaks the signed exchange
the bridge speaks (`app.mcp.signing`): a signed hello, then the call signed with both nonces; the answer it hands a test
is the one whose signature held (`SignedResponse.content`), or the refusal as it came.

Each call runs on a loop of its own that ends as the served app's loop does not (S1001): what the app leaves running
when the answer is complete (a key's use write, a run whose client left) runs on to its end, on a thread of its own,
and is never cancelled at the call's end as `asyncio.run` would (`run_as_served`).
"""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Coroutine, Mapping
from dataclasses import dataclass
from typing import Any

import httpx
from fastapi import FastAPI

from app.api.callers import CLIENT_HEADER
from app.mcp.signing import (
    CHALLENGE_HEADER,
    PROOF_HEADER,
    call_headers,
    check_proof,
    hello_headers,
    new_nonce,
    open_answer,
)
from tests.api.support import AGENT_KEY, AGENT_TOKEN, PORT

MCP = "/mcp"


def run_as_served[T](main: Coroutine[Any, Any, T]) -> T:
    """`main`'s result, run on a new loop that, unlike `asyncio.run`, never cancels what the app left running when
    `main` ended (S1001): the served app's loop runs on after an answer, so a task it schedules and does not wait for
    (the key's use write, `app.api.mcp_route`) reaches its worker thread whenever the machine lets it. Such tasks run to
    their end on a daemon thread, which then closes the loop; with none left, the loop is closed here."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(main)
    finally:
        if asyncio.all_tasks(loop):
            threading.Thread(target=_run_out, args=(loop,), name="agent-call-tail", daemon=True).start()
        else:
            _close(loop)


def _run_out(loop: asyncio.AbstractEventLoop) -> None:
    """Run the loop until no task is left (one may start another), then close it."""
    while left := asyncio.all_tasks(loop):
        loop.run_until_complete(asyncio.gather(*left, return_exceptions=True))
    _close(loop)


def _close(loop: asyncio.AbstractEventLoop) -> None:
    try:
        loop.run_until_complete(loop.shutdown_asyncgens())
        loop.run_until_complete(loop.shutdown_default_executor())
    finally:
        loop.close()


@dataclass(frozen=True)
class SignedResponse:
    """A call's outcome: `status_code` 200 and `content` the answer whose signature held, or the refusal's status and
    body as the gate or the route sent it (unsigned)."""

    status_code: int
    content: bytes

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", "replace")


class Agent:
    """Posts JSON-RPC messages to `/mcp` as an agent: our Host, the signed exchange with the agent token, a claimed
    client name and an AI app key (S0331: `AGENT_KEY`, which the fake container's keys admit; None sends none)."""

    def __init__(
        self,
        app: FastAPI,
        *,
        token: str = AGENT_TOKEN,
        client: str | None = "tests-agent",
        key: str | None = AGENT_KEY,
    ) -> None:
        self.app = app
        self.token = token
        self.client = client
        self.key = key
        self.next_id = 0

    def post(self, body: bytes, headers: Mapping[str, str] | None = None) -> SignedResponse:
        token = self.token.encode()

        async def go() -> SignedResponse:
            transport = httpx.ASGITransport(app=self.app, raise_app_exceptions=True)
            async with httpx.AsyncClient(transport=transport, base_url=f"http://127.0.0.1:{PORT}") as c:
                return await exchange(c, token, body, self.client, headers, self.key)

        return run_as_served(go())

    def rpc(self, method: str, params: Any = None) -> dict[str, Any]:
        """One request; the whole JSON-RPC answer (its `id` checked)."""
        self.next_id += 1
        message: dict[str, Any] = {"jsonrpc": "2.0", "id": self.next_id, "method": method}
        if params is not None:
            message["params"] = params
        r = self.post(json.dumps(message).encode())
        assert r.status_code == 200, r.text
        answer: dict[str, Any] = json.loads(r.content)
        assert answer["jsonrpc"] == "2.0"
        assert answer["id"] == self.next_id
        return answer

    def result(self, method: str, params: Any = None) -> dict[str, Any]:
        answer = self.rpc(method, params)
        assert "error" not in answer, answer
        return answer["result"]

    def call(self, tool: str, arguments: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """`tools/call`: the tool's result (a success or a tool error)."""
        params: dict[str, Any] = {"name": tool}
        if arguments is not None:
            params["arguments"] = dict(arguments)
        return self.result("tools/call", params)


async def exchange(
    c: httpx.AsyncClient,
    token: bytes,
    body: bytes,
    client: str | None = "tests-agent",
    headers: Mapping[str, str] | None = None,
    key: str | None = AGENT_KEY,
) -> SignedResponse:
    """One signed exchange on `c` (`app.mcp.signing`): the hello, then the call with the AI app's `key` (S0331); the
    answer opened, or the refusal."""
    nonce = new_nonce()
    hello = await c.post(MCP, content=b"", headers=hello_headers(token, nonce))
    challenge = check_proof(token, nonce, hello.headers.get(CHALLENGE_HEADER), hello.headers.get(PROOF_HEADER))
    if hello.status_code != 200 or challenge is None:
        return SignedResponse(hello.status_code, hello.content)
    sent = {**call_headers(token, nonce, challenge, body, key), "content-type": "application/json"}
    if client is not None:
        sent[CLIENT_HEADER] = client
    sent.update(headers or {})
    answer = await c.post(MCP, content=body, headers=sent)
    if answer.status_code != 200:
        return SignedResponse(answer.status_code, answer.content)
    opened = open_answer(token, nonce, challenge, answer.content)
    assert opened is not None, "the answer's signature does not hold"
    return SignedResponse(200, opened)


def data_of(result: Mapping[str, Any]) -> Any:
    """A successful tool result's data, after checking that its text block holds the same JSON."""
    assert result["isError"] is False, result
    (block,) = result["content"]
    assert block["type"] == "text"
    assert json.loads(block["text"]) == result["structuredContent"]
    return result["structuredContent"]


def error_of(result: Mapping[str, Any]) -> dict[str, Any]:
    """A tool error's `{code, message, next_step, retryable, details, issues}` from its text block."""
    assert result["isError"] is True, result
    (block,) = result["content"]
    assert block["type"] == "text"
    assert "structuredContent" not in result or result["structuredContent"] is None
    error: dict[str, Any] = json.loads(block["text"])
    return error
