"""An outside agent's client for the tests (S0232): JSON-RPC over `POST /mcp`, in process (httpx's ASGI transport; no
server, no socket, no real MCP client configured anywhere, INV-24). Since S0248 round 1 it speaks the signed exchange
the bridge speaks (`app.mcp.signing`): a signed hello, then the call signed with both nonces; the answer it hands a test
is the one whose signature held (`SignedResponse.content`), or the refusal as it came.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import httpx
from anyio.from_thread import BlockingPortal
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
    client name and an AI app key (S0331: `AGENT_KEY`, which the fake container's keys admit; None sends none).

    Each call runs in an event loop of its own, which ends when the answer is read and cancels what the route left
    running; `loop`, a portal on an event loop that outlives the call as the app's does, runs the calls there instead,
    so work the route did not wait for (a key's use written, S0331) is not cancelled with the call (S1501)."""

    def __init__(
        self,
        app: FastAPI,
        *,
        token: str = AGENT_TOKEN,
        client: str | None = "tests-agent",
        key: str | None = AGENT_KEY,
        loop: BlockingPortal | None = None,
    ) -> None:
        self.app = app
        self.loop = loop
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

        return asyncio.run(go()) if self.loop is None else self.loop.call(go)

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
