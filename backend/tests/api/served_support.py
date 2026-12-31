"""An app served by the product's own server settings on a real socket, for what only a connection can show (S2517)."""

from __future__ import annotations

import contextlib
import json
import socket
import threading
from collections.abc import Generator
from typing import Any

import uvicorn
from fastapi import FastAPI

from app.main import server_config
from app.mcp.signing import CHALLENGE_HEADER, PROOF_HEADER, call_headers, check_proof, hello_headers, new_nonce
from tests.api.support import AGENT_KEY, AGENT_TOKEN, PORT, TOKEN, TOKEN_HEADER

DEADLINE = 30.0


@contextlib.contextmanager
def served(app: FastAPI) -> Generator[tuple[str, int]]:
    """The address `app` answers at, until the block ends."""
    with socket.socket() as listening:
        listening.bind(("127.0.0.1", 0))
        listening.listen()
        server = uvicorn.Server(server_config(app, listening))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listening]}, daemon=True)
        thread.start()
        try:
            yield listening.getsockname()
        finally:
            server.should_exit = True
            server.force_exit = True  # a request a failed test left behind is not waited for
            thread.join(DEADLINE)


def ask(path: str, payload: dict[str, Any]) -> bytes:
    """The bytes of one POST of the window's."""
    data = json.dumps(payload).encode()
    head = (
        f"POST {path} HTTP/1.1",
        f"Host: 127.0.0.1:{PORT}",
        f"{TOKEN_HEADER}: {TOKEN}",
        "Content-Type: application/json",
        f"Content-Length: {len(data)}",
    )
    return "\r\n".join((*head, "", "")).encode() + data


def answer(connection: socket.socket) -> dict[str, Any]:
    """The next answer on `connection`, as JSON; what came after it (a pipelined answer) is dropped."""
    got = b""
    while b"\r\n\r\n" not in got:
        got += _more(connection)
    head, _, rest = got.partition(b"\r\n\r\n")
    length = next(
        int(line.split(b":")[1]) for line in head.lower().split(b"\r\n") if line.startswith(b"content-length")
    )
    while len(rest) < length:
        rest += _more(connection)
    return json.loads(rest[:length])


def _more(connection: socket.socket) -> bytes:
    found = connection.recv(65536)
    assert found, "the server closed the connection"
    return found


def ask_as_agent(connection: socket.socket, tool: str, arguments: dict[str, Any]) -> None:
    """An AI app's `tools/call` sent on `connection` as the bridge sends it: the signed hello, then the call. Its answer
    is not read: this is for an AI app that leaves."""
    token, nonce = AGENT_TOKEN.encode(), new_nonce()
    connection.sendall(_post(b"", hello_headers(token, nonce)))
    got = b""
    while b"\r\n\r\n" not in got:
        got += _more(connection)
    lines = got.partition(b"\r\n\r\n")[0].decode().split("\r\n")[1:]
    said = {name.lower(): value.strip() for name, _, value in (line.partition(":") for line in lines)}
    challenge = check_proof(token, nonce, said.get(CHALLENGE_HEADER.lower()), said.get(PROOF_HEADER.lower()))
    assert challenge is not None
    params = {"name": tool, "arguments": arguments}
    call = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params}).encode()
    connection.sendall(_post(call, call_headers(token, nonce, challenge, call, AGENT_KEY)))


def _post(data: bytes, headers: dict[str, str]) -> bytes:
    said = {"Host": f"127.0.0.1:{PORT}", **headers, "Content-Length": str(len(data))}
    return "\r\n".join(("POST /mcp HTTP/1.1", *(f"{k}: {v}" for k, v in said.items()), "", "")).encode() + data
