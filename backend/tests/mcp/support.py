"""An outside agent's client for the tests (S0232): JSON-RPC over `POST /mcp` with the agent token, in process
(httpx's ASGI transport; no server, no socket, no real MCP client configured anywhere, INV-24).
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from typing import Any

import httpx
from fastapi import FastAPI

from app.api.callers import CLIENT_HEADER, TOKEN_HEADER
from tests.api.support import AGENT_TOKEN, PORT

MCP = "/mcp"


class Agent:
    """Posts JSON-RPC messages to `/mcp` as an agent: our Host, the agent token and a claimed client name."""

    def __init__(self, app: FastAPI, *, token: str = AGENT_TOKEN, client: str | None = "tests-agent") -> None:
        self.app = app
        self.token = token
        self.client = client
        self.next_id = 0

    def post(self, body: bytes, headers: Mapping[str, str] | None = None) -> httpx.Response:
        sent = {TOKEN_HEADER: self.token, "content-type": "application/json"}
        if self.client is not None:
            sent[CLIENT_HEADER] = self.client
        sent.update(headers or {})

        async def go() -> httpx.Response:
            transport = httpx.ASGITransport(app=self.app, raise_app_exceptions=True)
            async with httpx.AsyncClient(transport=transport, base_url=f"http://127.0.0.1:{PORT}") as c:
                return await c.post(MCP, content=body, headers=sent)

        return asyncio.run(go())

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
