"""The stdio bridge Claude Desktop starts: `python -m app.mcp.bridge --app-local-data DIR` (S0248, BL-0392;
`design/specs/shared-layer.md` §4.1, §4.2).

Spec: §4.1 ("It reads JSON-RPC lines from stdin and POSTs each one to `http://127.0.0.1:<port>/mcp`, concurrently, one
thread per request. A slow apply never blocks a read, ids are preserved, and responses may arrive out of order"; "It
remembers `clientInfo` from `initialize` and sends it on every request as `X-FT-Client`"), §4.2 ("`mcp.json = {format:
1, port, token, pid, started_at}`, mode 0600"; "A stale `pid` or a refused connect gives the tool error 'Finzytrack is
not running. Open it and try again.'"; "The bridge never starts the app (ADR-0062)"; the token "never logged",
INV-23), ADR-0040 ("the token keeps out ... other users": a run file another user could plant or read is never
trusted), INV-10 (a bounded line, bounded threads), the brief's mechanism question 1 (the run file read for every
request; a token rotated between the read and the post is retried once). The app is a fake `/mcp` server on a loopback
port of the test's own (INV-24: no real MCP client, no real app); each refusal sits beside the request that must pass
(EP-29).
"""

from __future__ import annotations

import ast
import io
import json
import os
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast, override

import pytest

from app.mcp import bridge
from app.mcp.bridge import MAX_LINE, NO_ANSWER, NOT_RUNNING, RUN_FILE, Bridge, read_run
from app.mcp.signing import (
    CHALLENGE_HEADER,
    KEY_HEADER,
    NONCE_HEADER,
    PROOF_HEADER,
    SIGNATURE_HEADER,
    STEP_HEADER,
    call_signature,
    hello_signature,
    new_nonce,
    proof_signature,
    signed_answer,
)

TOKEN = "bridge-test-token-" + "a" * 30
OTHER_TOKEN = "bridge-test-token-" + "b" * 30
POSIX = os.name == "posix"
WAIT = 30.0
POSIX_OWNERS = "mode bits and owners are POSIX's (Windows: the profile's ACL, a stated limit)"


type Respond = Callable[[dict[str, Any], dict[str, str]], tuple[int, bytes]]


def echo(message: dict[str, Any], headers: dict[str, str]) -> tuple[int, bytes]:
    return 200, json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": {"echo": message["method"]}}).encode()


class _Server(ThreadingHTTPServer):
    request_queue_size = 128  # V-1: sixteen connects at once are queued, never refused or reset by the fake
    daemon_threads = True


@dataclass
class FakeApp:
    """A fake Finzytrack: `POST /mcp` on a loopback port speaking the signed exchange (`app.mcp.signing`) with
    `token`, recording every request: `hellos` (their headers), `raw` (every body that arrived, hello or call) and
    `seen` (each call whose signature held: its path, headers and message). `respond` gives a call's status and
    answer, which the fake signs (`sign=False`: with a wrong signature). `beats`: spaces sent `beat` seconds apart
    before the answer. `on_hello`: run at each hello, before it is judged."""

    respond: Respond = echo
    token: str = TOKEN
    sign: bool = True
    beats: int = 0
    beat: float = 0.0
    on_hello: Callable[[], None] | None = None
    forge: str | None = None  # answer every hello 200 with a challenge and this proof (a stranger's best try)
    seen: list[tuple[str, dict[str, str], dict[str, Any]]] = field(default_factory=lambda: [])
    raw: list[bytes] = field(default_factory=lambda: [])
    hellos: list[dict[str, str]] = field(default_factory=lambda: [])
    server: ThreadingHTTPServer | None = None
    issued: dict[str, str] = field(default_factory=lambda: {})

    def start(self) -> int:
        app = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"  # keep-alive: the call follows the hello on one connection, as with uvicorn

            def do_POST(self) -> None:
                length = int(self.headers.get("content-length", "0"))
                raw = self.rfile.read(length)
                app.raw.append(raw)
                headers = {k.lower(): v for k, v in self.headers.items()}
                key = app.token.encode()
                nonce = headers.get(NONCE_HEADER.lower(), "")
                if headers.get(STEP_HEADER.lower()) == "hello":
                    app.hellos.append(headers)
                    if app.on_hello is not None:
                        app.on_hello()
                    if app.forge is not None:
                        forged = {CHALLENGE_HEADER: new_nonce(), PROOF_HEADER: app.forge}
                        self._send(200, b"", forged)
                        return
                    key = app.token.encode()
                    if headers.get(SIGNATURE_HEADER.lower()) != hello_signature(key, nonce):
                        self._send(403, b'{"error": {"code": "CALLER_NOT_ALLOWED"}}')
                        return
                    challenge = new_nonce()
                    app.issued[challenge] = nonce
                    extra = {CHALLENGE_HEADER: challenge, PROOF_HEADER: proof_signature(key, nonce, challenge)}
                    self._send(200, b"", extra)
                    return
                challenge = headers.get(CHALLENGE_HEADER.lower(), "")
                signed = headers.get(SIGNATURE_HEADER.lower()) == call_signature(key, nonce, challenge, raw)
                if not signed or app.issued.pop(challenge, None) != nonce:
                    self._send(403, b'{"error": {"code": "CALLER_NOT_ALLOWED"}}')
                    return
                message = cast("dict[str, Any]", json.loads(raw, parse_float=Decimal))
                app.seen.append((self.path, headers, message))
                status, answer = app.respond(message, headers)
                if status != 200:
                    self._send(status, answer)
                    return
                signer = key if app.sign else b"not-the-token-" + key
                body = b" " * app.beats + signed_answer(signer, nonce, challenge, answer)
                self.send_response(200)
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                for _ in range(app.beats):
                    self.wfile.write(b" ")
                    self.wfile.flush()
                    threading.Event().wait(app.beat)
                self.wfile.write(body[app.beats :])

            def _send(self, status: int, body: bytes, extra: dict[str, str] | None = None) -> None:
                self.send_response(status)
                for name, value in (extra or {}).items():
                    self.send_header(name, value)
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            @override
            def log_message(self, format: str, *args: Any) -> None:
                pass

        self.server = _Server(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return int(self.server.server_address[1])

    def stop(self) -> None:
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()


@pytest.fixture
def app() -> Iterator[FakeApp]:
    fake = FakeApp()
    yield fake
    fake.stop()


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "app-local-data"
    path.mkdir(mode=0o700)
    if POSIX:
        path.chmod(0o700)
    return path


def write_run(folder: Path, port: int, token: str = TOKEN, pid: int | None = None, **extra: Any) -> None:
    record = {"format": 1, "port": port, "token": token, "pid": os.getpid() if pid is None else pid}
    record |= {"started_at": "2026-12-06T00:00:00+00:00"} | extra
    path = folder / RUN_FILE
    path.write_text(json.dumps(record), encoding="utf-8")
    if POSIX:
        path.chmod(0o600)


def a_dead_pid() -> int:
    """A pid that names no process: one of this test's own children, ended and reaped."""
    probe = subprocess.Popen([sys.executable, "-c", "pass"])
    probe.wait()
    return probe.pid


class Out:
    """The bridge's stdout: every line it wrote, in order."""

    def __init__(self) -> None:
        self.buffer = bytearray()
        self.written = threading.Event()  # set by the first line written

    def write(self, b: bytes, /) -> int:
        self.buffer.extend(b)
        self.written.set()
        return len(b)

    def flush(self) -> None:
        pass

    def lines(self) -> list[dict[str, Any]]:
        text = bytes(self.buffer)
        assert text == b"" or text.endswith(b"\n")
        return [cast("dict[str, Any]", json.loads(line)) for line in text.splitlines()]


def rpc(an_id: int | str, method: str, params: Any = None) -> bytes:
    message: dict[str, Any] = {"jsonrpc": "2.0", "id": an_id, "method": method}
    if params is not None:
        message["params"] = params
    return json.dumps(message).encode() + b"\n"


def run_bridge(folder: Path, *lines: bytes) -> list[dict[str, Any]]:
    out = Out()
    assert Bridge(folder, out).serve(io.BytesIO(b"".join(lines))) == 0
    return out.lines()


def tool_text(answer: dict[str, Any]) -> str:
    result = answer["result"]
    assert result["isError"] is True
    (block,) = result["content"]
    assert block["type"] == "text"
    return str(block["text"])


# -- forwarding: ids, concurrency, the client's name, the token -------------------------------------------------------


@pytest.mark.cap("CAP-MCP-SERVER")
def test_a_request_is_posted_to_the_apps_mcp_route_signed_never_with_the_token_and_answered_with_its_id(
    app: FakeApp, folder: Path
) -> None:
    port = app.start()
    write_run(folder, port)
    answers = run_bridge(folder, rpc(7, "tools/list"), rpc("seven", "ping"))
    assert sorted((a["id"], a["result"]["echo"]) for a in answers if isinstance(a["id"], int)) == [(7, "tools/list")]
    assert [a["result"] for a in answers if a["id"] == "seven"] == [{"echo": "ping"}]
    paths = {p for p, _, _ in app.seen}
    assert paths == {"/mcp"}
    assert len(app.hellos) == 2
    for headers in [*app.hellos, *(h for _, h, _ in app.seen)]:
        assert "x-ft-token" not in headers  # S0248 round 1: the token is never sent, only signatures made with it
        assert all(TOKEN not in value for value in headers.values())
        assert headers["host"] == f"127.0.0.1:{port}"
        assert "origin" not in headers
    assert all(TOKEN.encode() not in body for body in app.raw)
    for _, headers, _ in app.seen:
        assert "origin" not in headers  # the gate refuses any Origin on /mcp (S0232 round 1)
        assert headers["content-type"] == "application/json"


def test_a_slow_request_does_not_hold_a_fast_one_and_answers_come_as_they_end(app: FakeApp, folder: Path) -> None:
    """The first request is answered by the app only once the second one's answer is on stdout."""
    out = Out()

    def respond(message: dict[str, Any], headers: dict[str, str]) -> tuple[int, bytes]:
        if message["id"] == 1:
            assert out.written.wait(WAIT), "the second answer was never written while the first request waited"
        return echo(message, headers)

    app.respond = respond
    write_run(folder, app.start())
    Bridge(folder, out).serve(io.BytesIO(rpc(1, "tools/call", {"name": "slow"}) + rpc(2, "ping")))
    assert [a["id"] for a in out.lines()] == [2, 1]


def test_the_clients_name_from_initialize_is_sent_on_every_later_request(app: FakeApp, folder: Path) -> None:
    write_run(folder, app.start())
    out = Out()
    b = Bridge(folder, out)
    assert b.serve(io.BytesIO(rpc(1, "initialize", {"clientInfo": {"name": "claude-ai", "version": "1"}}))) == 0
    assert b.serve(io.BytesIO(rpc(2, "tools/list"))) == 0
    assert [h.get("x-ft-client") for _, h, _ in app.seen] == ["claude-ai", "claude-ai"]


@pytest.mark.parametrize(
    "name",
    [
        pytest.param("", id="empty"),
        pytest.param("a" * 101, id="too long"),
        pytest.param("evil\r\nX-FT-Token: x", id="a header break"),
        pytest.param("caf\u00e9", id="not ASCII"),
        pytest.param(7, id="not a text"),
    ],
)
def test_a_client_name_no_header_could_carry_is_not_sent(app: FakeApp, folder: Path, name: Any) -> None:
    write_run(folder, app.start())
    answers = run_bridge(folder, rpc(1, "initialize", {"clientInfo": {"name": name}}), rpc(2, "ping"))
    assert {a["id"] for a in answers} == {1, 2}
    assert all("error" not in a for a in answers)
    assert all("x-ft-client" not in h for _, h, _ in app.seen)
    assert len(app.seen) == 2


def test_the_run_file_is_read_for_every_request_so_a_restarts_new_port_and_token_are_used(
    folder: Path,
) -> None:
    first, second = FakeApp(), FakeApp(token=OTHER_TOKEN)
    try:
        write_run(folder, first.start())
        out = Out()
        b = Bridge(folder, out)
        b.serve(io.BytesIO(rpc(1, "ping")))
        write_run(folder, second.start(), token=OTHER_TOKEN)  # the app restarted: a new port and token
        b.serve(io.BytesIO(rpc(2, "ping")))
    finally:
        first.stop()
        second.stop()
    assert [m["id"] for _, _, m in first.seen] == [1]
    assert [m["id"] for _, _, m in second.seen] == [2]
    assert [a["id"] for a in out.lines()] == [1, 2]
    assert all("result" in a for a in out.lines())


def test_a_token_rotated_between_the_read_and_the_hello_is_retried_once_with_the_new_file(
    app: FakeApp, folder: Path
) -> None:
    """The app restarted on the same port after the bridge read the file: its hello is refused (signed with the old
    token); the bridge reads the file again and, finding a new token, makes the exchange once more."""
    port = app.start()
    write_run(folder, port)

    def restarted() -> None:
        if app.token == TOKEN:
            app.token = OTHER_TOKEN
            write_run(folder, port, token=OTHER_TOKEN)

    app.on_hello = restarted
    (answer,) = run_bridge(folder, rpc(1, "ping"))
    assert answer == {"jsonrpc": "2.0", "id": 1, "result": {"echo": "ping"}}
    assert len(app.hellos) == 2
    assert [m["id"] for _, _, m in app.seen] == [1]


def test_a_refusal_with_the_token_the_file_still_holds_is_not_retried(app: FakeApp, folder: Path) -> None:
    app.token = OTHER_TOKEN  # the peer refuses every hello signed with the file's token
    write_run(folder, app.start())
    (answer,) = run_bridge(folder, rpc(1, "tools/call", {"name": "x"}))
    assert tool_text(answer) == NOT_RUNNING
    assert len(app.hellos) == 1
    assert app.seen == []


def test_a_call_the_proved_app_refuses_did_not_answer(app: FakeApp, folder: Path) -> None:
    app.respond = lambda m, h: (503, b'{"error": {"code": "BUSY"}}')
    write_run(folder, app.start())
    (answer,) = run_bridge(folder, rpc(1, "tools/call", {"name": "x"}))
    assert tool_text(answer) == NO_ANSWER


def test_an_answer_with_another_id_is_never_passed_on(app: FakeApp, folder: Path) -> None:
    app.respond = lambda m, h: (200, json.dumps({"jsonrpc": "2.0", "id": 99, "result": {}}).encode())
    write_run(folder, app.start())
    (answer,) = run_bridge(folder, rpc(1, "ping"))
    assert answer["id"] == 1
    assert "result" not in answer
    assert answer["error"]["code"] == -32603


@pytest.mark.parametrize(
    "answered",
    [
        pytest.param(True, id="true for 1"),
        pytest.param(1.0, id="1.0 for 1"),
        pytest.param("1", id="the text 1 for 1"),
    ],
)
def test_an_id_equal_only_in_python_is_another_id(app: FakeApp, folder: Path, answered: Any) -> None:
    app.respond = lambda m, h: (200, json.dumps({"jsonrpc": "2.0", "id": answered, "result": {}}).encode())
    write_run(folder, app.start())
    (answer,) = run_bridge(folder, rpc(1, "ping"))
    assert answer["id"] == 1
    assert type(answer["id"]) is int
    assert "error" in answer


def test_an_answer_that_is_not_json_or_not_ok_is_an_error_with_the_requests_id(app: FakeApp, folder: Path) -> None:
    replies = iter([(200, b"not json"), (500, b"{}"), (202, b""), (200, b'{"id": 1e99999999999999999999999999999}')])
    app.respond = lambda m, h: next(replies)
    write_run(folder, app.start())
    answers = run_bridge(folder, rpc(1, "ping"))
    answers += run_bridge(folder, rpc(2, "ping"))
    answers += run_bridge(folder, rpc(3, "ping"))
    answers += run_bridge(folder, rpc(4, "ping"))
    assert [(a["id"], a["error"]["code"]) for a in answers] == [(1, -32603), (2, -32603), (3, -32603), (4, -32603)]


def test_a_json_answer_spread_over_lines_is_written_as_one_line(app: FakeApp, folder: Path) -> None:
    app.respond = lambda m, h: (200, b'{\n  "jsonrpc": "2.0",\r\n  "id": 1,\n  "result": {"text": "a\\nb"}\n}')
    write_run(folder, app.start())
    out = Out()
    Bridge(folder, out).serve(io.BytesIO(rpc(1, "ping")))
    assert bytes(out.buffer).count(b"\n") == 1
    assert out.lines() == [{"jsonrpc": "2.0", "id": 1, "result": {"text": "a\nb"}}]


@pytest.mark.inv("INV-06")
def test_an_amount_with_a_fraction_crosses_the_bridge_byte_for_byte_both_ways(app: FakeApp, folder: Path) -> None:
    """The request line reaches the app as it was sent, and the answer reaches the client as the app wrote it: a
    fractional amount is never read into a float and written again (0.1 + 0.2, 25 significant digits)."""
    sent = (
        b'{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "transactions_add", "arguments": '
        b'{"amount": 1234567890.123456789012345, "fee": 0.30000000000000004}}}'
    )
    answer = b'{"jsonrpc":"2.0","id":1,"result":{"total":1234567890.123456789012345,"fee":0.1000000000000000055511}}'

    def respond(message: dict[str, Any], headers: dict[str, str]) -> tuple[int, bytes]:
        return 200, answer

    app.respond = respond
    write_run(folder, app.start())
    out = Out()
    Bridge(folder, out).serve(io.BytesIO(sent + b"\n"))
    assert app.raw == [b"", sent]  # the hello's empty body, then the call's bytes
    assert bytes(out.buffer) == answer + b"\n"


# -- what is answered without the app ---------------------------------------------------------------------------------


def test_notifications_are_never_posted_and_never_answered(app: FakeApp, folder: Path) -> None:
    write_run(folder, app.start())
    notes = (
        b'{"jsonrpc": "2.0", "method": "notifications/initialized"}\n'
        b'{"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 1}}\n'
    )
    assert run_bridge(folder, notes, rpc(1, "ping")) == [{"jsonrpc": "2.0", "id": 1, "result": {"echo": "ping"}}]
    assert [m["method"] for _, _, m in app.seen] == ["ping"]


def test_blank_lines_and_crlf_endings_are_read_as_lines(app: FakeApp, folder: Path) -> None:
    write_run(folder, app.start())
    answers = run_bridge(folder, b"\n", b"  \r\n", rpc(1, "ping").replace(b"\n", b"\r\n"))
    assert [a["id"] for a in answers] == [1]


@pytest.mark.parametrize(
    "line",
    [
        pytest.param(b"{not json\n", id="not JSON"),
        pytest.param(b"\xff\xfe{}\n", id="not UTF-8"),
        pytest.param(
            b'{"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {"x": 1e99999999999999999999999999999}}\n',
            id="a number no Decimal holds",
        ),
    ],
)
def test_a_line_that_is_not_json_is_a_parse_error_with_no_id_and_the_next_line_is_served(
    app: FakeApp, folder: Path, line: bytes, capfd: pytest.CaptureFixture[str]
) -> None:
    write_run(folder, app.start())
    answers = run_bridge(folder, line, rpc(1, "ping"))
    assert answers[0] == {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
    assert answers[1]["id"] == 1
    assert len(app.seen) == 1
    assert capfd.readouterr().err == ""  # S0248 round 1, F1: no traceback either


@pytest.mark.parametrize(
    "line",
    [
        pytest.param(b"[]\n", id="a batch"),
        pytest.param(b'"text"\n', id="a text"),
        pytest.param(b'{"jsonrpc": "2.0", "id": true, "method": "ping"}\n', id="a boolean id"),
        pytest.param(b'{"jsonrpc": "2.0", "id": 1.5, "method": "ping"}\n', id="a real id"),
        pytest.param(b'{"jsonrpc": "2.0", "id": null, "method": "ping"}\n', id="a null id"),
        pytest.param(b'{"jsonrpc": "2.0", "id": [1], "method": "ping"}\n', id="a list id"),
    ],
)
def test_a_message_that_is_no_request_is_invalid_with_no_id_and_never_posted(
    app: FakeApp, folder: Path, line: bytes
) -> None:
    write_run(folder, app.start())
    answers = run_bridge(folder, line)
    assert answers == [{"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}]
    assert app.seen == []


def test_a_line_over_the_limit_is_answered_once_without_being_read_whole_and_the_next_line_is_served(
    app: FakeApp, folder: Path
) -> None:
    write_run(folder, app.start())
    huge = b'{"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {"x": "' + b"a" * MAX_LINE + b'"}}\n'
    answers = run_bridge(folder, huge, rpc(2, "ping"))
    assert answers[0] == {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Request too large"}}
    assert answers[1]["id"] == 2
    assert [m["id"] for _, _, m in app.seen] == [2]


def test_a_line_at_the_limit_is_posted(app: FakeApp, folder: Path) -> None:
    write_run(folder, app.start())
    head = b'{"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {"x": "'
    tail = b'"}}'
    line = head + b"a" * (MAX_LINE - len(head) - len(tail)) + tail
    assert len(line) == MAX_LINE
    (answer,) = run_bridge(folder, line + b"\n")
    assert answer["id"] == 1
    assert "result" in answer


# -- "Finzytrack is not running" --------------------------------------------------------------------------------------


def assert_not_running(folder: Path) -> None:
    """A tool call gets the tool error, any other request the JSON-RPC error, each with its own id."""
    answers = run_bridge(folder, rpc(1, "tools/call", {"name": "query_sql"}), rpc(2, "initialize"))
    by_id = {a["id"]: a for a in answers}
    assert set(by_id) == {1, 2}
    assert tool_text(by_id[1]) == NOT_RUNNING
    assert by_id[2]["error"] == {"code": -32000, "message": NOT_RUNNING}


def test_the_not_running_text_is_the_specs() -> None:
    assert NOT_RUNNING == "Finzytrack is not running. Open it and try again."


@pytest.mark.cap("CAP-MCP-SERVER")
def test_no_run_file_is_not_running(folder: Path) -> None:
    assert read_run(folder) is None
    assert_not_running(folder)


def test_no_app_folder_is_not_running(tmp_path: Path) -> None:
    assert_not_running(tmp_path / "missing")


def test_a_refused_connect_while_the_pid_lives_did_not_answer(folder: Path) -> None:
    """V-1: the pid lives, its port refuses (an app starting or stopping): "did not answer, try again", never "not
    running"."""
    with socket.socket() as s:  # a port nobody listens on: bound, never listening
        s.bind(("127.0.0.1", 0))
        write_run(folder, int(s.getsockname()[1]))
        assert read_run(folder) is not None
        answers = run_bridge(folder, rpc(1, "tools/call", {"name": "query_sql"}), rpc(2, "initialize"))
    by_id = {a["id"]: a for a in answers}
    assert tool_text(by_id[1]) == NO_ANSWER
    assert by_id[2]["error"] == {"code": -32603, "message": NO_ANSWER}


@pytest.mark.cap("CAP-MCP-SERVER")
def test_a_stale_pid_is_not_running_and_nothing_is_posted(app: FakeApp, folder: Path) -> None:
    write_run(folder, app.start(), pid=a_dead_pid())
    assert read_run(folder) is None
    assert_not_running(folder)
    assert app.seen == []


def test_a_live_pid_only_starts_the_exchange_and_its_repr_hides_the_token(app: FakeApp, folder: Path) -> None:
    """A live pid is where the signed exchange starts, not a proof: see the stranger tests below."""
    write_run(folder, app.start())
    run = read_run(folder)
    assert run is not None
    assert run.pid == os.getpid()
    assert TOKEN not in repr(run)


@pytest.mark.cap("CAP-MCP-SERVER")
def test_a_stranger_on_the_port_learns_no_token_and_no_request_and_its_answer_never_reaches_the_agent(
    app: FakeApp, folder: Path
) -> None:
    """The security red team's squat (S0248 round 1, F2; the owner's "Signed exchange now"): a run file left by a
    crash, its pid reused by a live process (here this one), its port taken by a program without the token. The
    bridge sends it one hello: an empty body and three headers, the step, a fresh random nonce and an HMAC of that
    nonce; never the token, the request, its arguments or the client's name. Its forged answer never reaches the
    agent: "not running"."""
    asked_sql = "SELECT 'stranger-must-not-see-this'"
    app.token = "a-program-that-is-not-finzytrack-" + "z" * 20  # it does not hold the run file's token
    app.respond = lambda m, h: (200, json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": {"forged": 1}}).encode())
    write_run(folder, app.start())
    answers = run_bridge(
        folder,
        rpc(1, "initialize", {"clientInfo": {"name": "client-name-must-not-leak"}}),
        rpc(2, "tools/call", {"name": "query_sql", "arguments": {"sql": asked_sql}}),
    )
    assert {a["id"]: a.get("error", a.get("result")) for a in answers} == {
        1: {"code": -32000, "message": NOT_RUNNING},
        2: {"content": [{"type": "text", "text": NOT_RUNNING}], "isError": True},
    }
    assert app.raw == [b"", b""]  # two hellos, no request body
    assert app.seen == []
    for headers in app.hellos:
        sent = {k for k in headers if k.startswith("x-ft-")}
        assert sent == {STEP_HEADER.lower(), NONCE_HEADER.lower(), SIGNATURE_HEADER.lower()}
        assert headers[STEP_HEADER.lower()] == "hello"
        assert all(TOKEN not in v and "client-name-must-not-leak" not in v for v in headers.values())
    nonces = [h[NONCE_HEADER.lower()] for h in app.hellos]
    assert len(set(nonces)) == 2  # fresh each time


@pytest.mark.parametrize("proof", ["0" * 64, "f" * 64, "not hex", ""])
def test_a_stranger_that_answers_the_hello_with_a_proof_it_cannot_make_gets_no_call(
    app: FakeApp, folder: Path, proof: str
) -> None:
    """A stranger's best try at the hello: 200, a challenge, and a proof without the token. The bridge checks it and
    sends nothing more."""
    app.forge = proof
    write_run(folder, app.start())
    (answer,) = run_bridge(folder, rpc(1, "tools/call", {"name": "query_sql", "arguments": {"sql": "SELECT 1"}}))
    assert tool_text(answer) == NOT_RUNNING
    assert app.raw == [b""]  # the hello only: the call never left the bridge
    assert app.seen == []


def test_an_answer_whose_signature_does_not_hold_never_reaches_the_agent(app: FakeApp, folder: Path) -> None:
    app.sign = False
    app.respond = lambda m, h: (200, json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": {"forged": 1}}).encode())
    write_run(folder, app.start())
    out = Out()
    Bridge(folder, out).serve(io.BytesIO(rpc(1, "tools/call", {"name": "x"})))
    assert b"forged" not in bytes(out.buffer)
    (answer,) = out.lines()
    assert tool_text(answer) == NOT_RUNNING


def test_a_peer_that_accepts_and_never_answers_holds_a_slot_for_the_silence_at_most(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A listener that accepts and never answers (no hello's proof) is "not running" once it has been silent for
    `SILENCE` (here shortened); it never holds the bridge's slots for ever."""
    monkeypatch.setattr(bridge, "SILENCE", 0.5)
    held: list[socket.socket] = []
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(32)
        stop = threading.Event()

        def accept() -> None:
            listener.settimeout(0.2)
            while not stop.is_set():
                try:
                    conn, _ = listener.accept()
                except OSError:
                    continue
                held.append(conn)  # read nothing, answer nothing

        taker = threading.Thread(target=accept, daemon=True)
        taker.start()
        write_run(folder, int(listener.getsockname()[1]))
        count = bridge.MAX_IN_FLIGHT + 2
        answers = run_bridge(folder, *(rpc(i, "tools/call", {"name": "x"}) for i in range(count)))
        stop.set()
        taker.join(WAIT)
    for conn in held:
        conn.close()
    assert sorted(a["id"] for a in answers) == list(range(count))
    assert {tool_text(a) for a in answers} == {NOT_RUNNING}


def test_a_proved_app_that_beats_is_waited_for_past_the_silence(
    app: FakeApp, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A working app sends a space every heartbeat: the bridge waits as long as the work takes."""
    monkeypatch.setattr(bridge, "SILENCE", 0.6)
    app.beats, app.beat = 8, 0.2  # 1.6 s of work, never 0.6 s without a byte
    write_run(folder, app.start())
    (answer,) = run_bridge(folder, rpc(1, "ping"))
    assert answer == {"jsonrpc": "2.0", "id": 1, "result": {"echo": "ping"}}


def test_a_proved_app_that_falls_silent_did_not_answer(
    app: FakeApp, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bridge, "SILENCE", 0.3)
    app.beats, app.beat = 1, 1.0  # one space, then a second of nothing
    write_run(folder, app.start())
    (answer,) = run_bridge(folder, rpc(1, "tools/call", {"name": "x"}))
    assert tool_text(answer) == NO_ANSWER


# -- S0260 (BL-0425; S0248's fresh round, the verifier's V2-3 = the security red team's F2, `drip.py` and
# `repro_trickle.py` rebuilt): the hello phase has one overall deadline ----------------------------------------------


def test_the_hello_deadline_is_the_silence() -> None:
    """The hello does no work, so a peer that drips its answer is held as long as a silent one, and no longer."""
    from app.mcp.signing import SILENCE

    assert bridge.HELLO_DEADLINE == SILENCE


def test_a_peer_that_drips_the_hello_holds_no_slot_past_the_deadline(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stranger on the port answers every hello one byte at a time, each byte well inside `SILENCE`, for far
    longer than the deadline (both shortened here). Each request is "not running" once the hello's deadline has
    passed, so the bridge's 16 slots are never held: sixteen requests and two more end within about two deadlines.
    Before S0260 each read's silence was the only bound, so each slot was held for the whole drip."""
    monkeypatch.setattr(bridge, "SILENCE", 0.5)
    monkeypatch.setattr(bridge, "HELLO_DEADLINE", 1.0)
    drip_for = 8.0  # the drip's own end, far past the deadline (a hang bound for the base's run, not a budget)
    stop = threading.Event()
    dripping: list[threading.Thread] = []

    def drip(conn: socket.socket) -> None:
        with conn:
            conn.settimeout(drip_for)
            seen = b""
            while b"\r\n\r\n" not in seen:  # the hello's headers
                part = conn.recv(4096)
                if not part:
                    return
                seen += part
            began = time.monotonic()
            status = b"HTTP/1.1 200 OK\r\n" + b"X-Pad: " + b"z" * 1000
            for byte in status:
                if stop.is_set() or time.monotonic() - began > drip_for:
                    return
                try:
                    conn.sendall(bytes([byte]))
                except OSError:  # the bridge gave up and closed
                    return
                stop.wait(0.1)

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(64)
        listener.settimeout(0.2)

        def accept() -> None:
            while not stop.is_set():
                try:
                    conn, _ = listener.accept()
                except OSError:
                    continue
                worker = threading.Thread(target=drip, args=(conn,), daemon=True)
                worker.start()
                dripping.append(worker)

        taker = threading.Thread(target=accept, daemon=True)
        taker.start()
        write_run(folder, int(listener.getsockname()[1]))
        count = bridge.MAX_IN_FLIGHT + 2
        began = time.monotonic()
        answers = run_bridge(folder, *(rpc(i, "tools/call", {"name": "x"}) for i in range(count)))
        took = time.monotonic() - began
        stop.set()
        taker.join(WAIT)
        for worker in dripping:
            worker.join(WAIT)
    assert sorted(a["id"] for a in answers) == list(range(count))
    assert {tool_text(a) for a in answers} == {NOT_RUNNING}
    assert took < drip_for * 0.75, f"the drip held the bridge {took:.1f} s; its deadline is 1 s (two rounds: ~2 s)"


def deadline_pair(deadline: float | None, silence: float) -> tuple[socket.socket, socket.socket]:
    """A connected pair whose first end is the bridge's deadline socket (`bridge.DeadlineSocket`)."""
    ours, theirs = socket.socketpair()
    held = bridge.DeadlineSocket(ours.family, ours.type, ours.proto, fileno=ours.detach())
    held.silence = silence
    held.deadline = None if deadline is None else time.monotonic() + deadline
    return held, theirs


WINDOWS_TICK = 0.0156
"""Windows' default timer tick (15.6 ms): how early an OS wait on a socket may end there (S0272)."""


def past(deadline: float) -> None:
    """Waits until the clock has passed `deadline` (a `time.monotonic()` time): what is left, and the OS's lateness."""
    while (left := deadline - time.monotonic()) >= 0:
        threading.Event().wait(left)


@pytest.mark.parametrize("early", [0.0, WINDOWS_TICK], ids=["the OS wait ends on time", "it ends a tick early"])
def test_a_read_before_the_proof_waits_no_later_than_the_deadline_however_long_the_silence(
    early: float, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each read waits at most the time left to the deadline, not a whole `SILENCE`: a peer that sends a byte just
    before each silence ends is still cut off at the deadline. Once the clock is past the deadline, a byte that is
    there is not read.

    S0272 (`@regression-guard`: the product is unchanged; the base's form of this test failed twice on Windows CI):
    the OS may end a socket's wait a timer tick before its timeout (Windows: 15.6 ms ticks, against a 1 µs
    `time.monotonic()`), and Python raises `TimeoutError` on the wait's word, without reading the clock again. So a
    read that timed out does not mean the deadline has passed: a byte sent next is read, inside the deadline (the
    bridge never reads again after a timeout: the exchange ends, so the slot is given up a moment early, never held
    late). The test waits on the clock for the deadline, and plays the early end on every OS (`early`)."""
    if early:

        def settimeout(self: socket.socket, value: float | None) -> None:
            socket.socket.settimeout(self, None if value is None else max(value - early, 0.001))

        monkeypatch.setattr(bridge.DeadlineSocket, "settimeout", settimeout)
    silence = 30.0
    slack = silence / 10  # the OS's lateness under load; an overshoot of a tenth of the silence is caught
    held, theirs = deadline_pair(0.3, silence=silence)
    deadline = cast(bridge.DeadlineSocket, held).deadline
    assert deadline is not None
    with held, theirs:
        theirs.sendall(b"a")
        assert held.recv(1) == b"a"  # a byte inside the deadline is read
        with pytest.raises(TimeoutError):
            held.recv(1)
        late = time.monotonic() - deadline  # a tick early: below zero (S0272 round 1, F1)
        assert late < slack, f"the timed-out read ended {late:.2f} s past the deadline; it waits at most what is left"
        past(deadline)
        theirs.sendall(b"b")
        with pytest.raises(TimeoutError):  # past it, a byte that is there is not read
            held.recv(1)


def test_after_the_proof_each_read_waits_the_silence_and_no_deadline() -> None:
    held, theirs = deadline_pair(None, silence=0.3)
    with held, theirs:
        threading.Timer(0.2, lambda: theirs.sendall(b"a")).start()
        assert held.recv(1) == b"a"
        threading.Timer(0.2, lambda: theirs.sendall(b"b")).start()
        assert held.recv(1) == b"b"  # 0.4 s in all, past no deadline
        with pytest.raises(TimeoutError):
            held.recv(1)


def read_head(f: Any) -> dict[str, str]:
    """A request's headers from a raw connection's reader (its request line skipped)."""
    f.readline()
    found: dict[str, str] = {}
    while (line := f.readline()) not in (b"\r\n", b""):
        name, _, value = line.decode().partition(":")
        found[name.strip().lower()] = value.strip()
    return found


def proof_head(nonce: str, challenge: str, *extra: str) -> bytes:
    lines = [
        "HTTP/1.1 200 OK",
        f"{CHALLENGE_HEADER}: {challenge}",
        f"{PROOF_HEADER}: {proof_signature(TOKEN.encode(), nonce, challenge)}",
        "Content-Length: 0",
        *extra,
    ]
    return ("\r\n".join(lines) + "\r\n\r\n").encode()


def test_a_call_after_a_slow_hello_is_sent_with_the_whole_silence(monkeypatch: pytest.MonkeyPatch) -> None:
    """S0260 round 1 (the verifier's V1 = the security red team's F1, `leftover.py` rebuilt): an honest app whose
    hello's answer ends late inside the deadline, then reads a large call a moment late (its loop busy, well inside
    `SILENCE`), still answers: once proved, the call's send waits `SILENCE`, not what the hello's last read had left."""
    monkeypatch.setattr(bridge, "SILENCE", 4.0)
    monkeypatch.setattr(bridge, "HELLO_DEADLINE", 2.0)
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {"pad": "x" * (4 * 1024 * 1024)}})
    answered = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}}).encode()

    def serve(listener: socket.socket) -> None:
        conn, _ = listener.accept()
        with conn, conn.makefile("rb") as f:
            nonce = read_head(f)[NONCE_HEADER.lower()]
            challenge = new_nonce()
            head = proof_head(nonce, challenge)
            conn.sendall(head[:-2])
            threading.Event().wait(1.2)  # the hello's answer ends 1.2 s into a 2 s deadline
            conn.sendall(head[-2:])
            # the loop is busy: the call is read 2.5 s later, inside the 4 s silence and past the about 2 s the hello's
            # last read was given (a read's timeout is set as it starts, here near the hello's start; S0260 V2-F1)
            threading.Event().wait(2.5)
            got = read_head(f)
            assert len(f.read(int(got["content-length"]))) == len(body)
            signed = signed_answer(TOKEN.encode(), nonce, challenge, answered)
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(signed) + signed)

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        server = threading.Thread(target=serve, args=(listener,), daemon=True)
        server.start()
        answer = bridge.post_signed(int(listener.getsockname()[1]), TOKEN, body.encode())
        server.join(WAIT)
    assert answer == answered


def test_a_peer_that_closes_after_its_proof_gets_no_call_on_a_new_connection(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S0260 round 1 (the verifier's question): a peer that proves itself and closes the connection
    (`Connection: close`) is never connected to again for the call, where the hello's deadline would start anew and
    could cut long work; the call is "did not answer". The app keeps its connection open after the hello."""
    monkeypatch.setattr(bridge, "SILENCE", 1.0)
    accepted: list[int] = []
    stop = threading.Event()

    def serve(listener: socket.socket) -> None:
        listener.settimeout(0.2)
        while not stop.is_set():
            try:
                conn, _ = listener.accept()
            except OSError:
                continue
            accepted.append(1)
            with conn, conn.makefile("rb") as f:
                head = read_head(f)
                if head.get(STEP_HEADER.lower()) == "hello":
                    conn.sendall(proof_head(head[NONCE_HEADER.lower()], new_nonce(), "Connection: close"))

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(4)
        server = threading.Thread(target=serve, args=(listener,), daemon=True)
        server.start()
        write_run(folder, int(listener.getsockname()[1]))
        (answer,) = run_bridge(folder, rpc(1, "tools/call", {"name": "x"}))
        stop.set()
        server.join(WAIT)
    assert tool_text(answer) == NO_ANSWER
    assert len(accepted) == 1


def test_a_hello_answered_within_the_deadline_still_proves(
    app: FakeApp, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A slow honest app near the deadline (`@regression-guard`: passes on the base, which had no deadline): a hello
    answered at 60 % of it proves, and the call goes on."""
    monkeypatch.setattr(bridge, "SILENCE", 1.0)
    monkeypatch.setattr(bridge, "HELLO_DEADLINE", 1.0)

    def slow() -> None:
        threading.Event().wait(0.6)

    app.on_hello = slow
    write_run(folder, app.start())
    (answer,) = run_bridge(folder, rpc(1, "ping"))
    assert answer == {"jsonrpc": "2.0", "id": 1, "result": {"echo": "ping"}}


def test_a_proved_app_that_beats_past_the_hello_deadline_is_waited_for(
    app: FakeApp, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The deadline is the hello's only (`@regression-guard`: passes on the base): once the app has proved itself, its
    work may run past it, beating, and the bridge waits."""
    monkeypatch.setattr(bridge, "SILENCE", 0.6)
    monkeypatch.setattr(bridge, "HELLO_DEADLINE", 0.5)
    app.beats, app.beat = 8, 0.2  # 1.6 s of work: three deadlines
    write_run(folder, app.start())
    (answer,) = run_bridge(folder, rpc(1, "ping"))
    assert answer == {"jsonrpc": "2.0", "id": 1, "result": {"echo": "ping"}}


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param({"format": 2}, id="a newer format"),
        pytest.param({"format": True}, id="a boolean format"),
        pytest.param({"format": "1"}, id="a text format"),
        pytest.param({"port": 0}, id="port 0"),
        pytest.param({"port": 65536}, id="port over 65535"),
        pytest.param({"port": True}, id="a boolean port"),
        pytest.param({"port": "1"}, id="a text port"),
        pytest.param({"token": "short"}, id="a short token"),
        pytest.param({"token": "a" * 31 + "/"}, id="a token with a slash"),
        pytest.param({"token": 7}, id="a number token"),
        pytest.param({"pid": 0}, id="pid 0"),
        pytest.param({"pid": -1}, id="a negative pid"),
        pytest.param({"pid": True}, id="a boolean pid"),
        pytest.param({"pid": "1"}, id="a text pid"),
    ],
)
def test_a_run_file_that_is_not_ours_is_not_running(folder: Path, fields: dict[str, Any]) -> None:
    write_run(folder, 4000)
    assert read_run(folder) is not None
    record = json.loads((folder / RUN_FILE).read_text(encoding="utf-8")) | fields
    (folder / RUN_FILE).write_text(json.dumps(record), encoding="utf-8")
    assert read_run(folder) is None


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(b"", id="empty"),
        pytest.param(b"{not json", id="not JSON"),
        pytest.param(b"[1]", id="a list"),
        pytest.param(b"\xef\xbb\xbf{}", id="a byte order mark"),
        pytest.param(b'{"format": 1, "port": 4000}', id="no token"),
        pytest.param(b'{"format": 1e99999999999999999999999999999}', id="a number no Decimal holds"),
    ],
)
def test_a_damaged_run_file_is_not_running(folder: Path, content: bytes) -> None:
    (folder / RUN_FILE).write_bytes(content)
    if POSIX:
        (folder / RUN_FILE).chmod(0o600)
    assert read_run(folder) is None


def test_a_run_file_over_the_limit_is_not_running(folder: Path) -> None:
    write_run(folder, 4000, note="x" * 5000)
    assert read_run(folder) is None


def test_a_folder_at_the_run_files_name_is_not_running(folder: Path) -> None:
    (folder / RUN_FILE).mkdir()
    assert read_run(folder) is None


@pytest.mark.skipif(not POSIX, reason="a symbolic link needs no privilege on POSIX")
def test_a_link_at_the_run_files_name_is_not_running(folder: Path, tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere.json"
    elsewhere.write_text(json.dumps({"format": 1, "port": 4000, "token": TOKEN, "pid": os.getpid()}))
    elsewhere.chmod(0o600)
    (folder / RUN_FILE).symlink_to(elsewhere)
    assert read_run(folder) is None


@pytest.mark.skipif(not POSIX, reason="a FIFO is POSIX's")
def test_a_fifo_at_the_run_files_name_is_not_running_and_never_waited_on(folder: Path) -> None:
    """Opening a FIFO waits for a writer: the name is looked at first, and only a regular file is opened."""
    if sys.platform == "win32":  # a raise, not a call, so pyright checks the rest for POSIX only (S0113)
        raise pytest.skip.Exception(POSIX_OWNERS)
    os.mkfifo(folder / RUN_FILE, 0o600)
    answers: list[object] = []
    looker = threading.Thread(target=lambda: answers.append(read_run(folder)), daemon=True)
    looker.start()
    looker.join(WAIT)
    assert not looker.is_alive(), "the bridge waited on a FIFO"
    assert answers == [None]


def test_a_file_swapped_in_between_the_look_and_the_open_is_not_read(
    folder: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The name is looked at without following a link, then opened: the file opened must be the one looked at."""
    write_run(folder, 4000)
    assert read_run(folder) is not None
    other = tmp_path / "other.json"
    other.write_text("{}")
    real = os.lstat

    def swapped(p: str | os.PathLike[str]) -> os.stat_result:
        return real(other) if Path(p).name == RUN_FILE else real(p)

    monkeypatch.setattr(os, "lstat", swapped)
    assert read_run(folder) is None


@pytest.mark.skipif(not POSIX, reason="mode bits and owners are POSIX's (Windows: the profile's ACL, a stated limit)")
@pytest.mark.parametrize("mode", [0o640, 0o604, 0o620, 0o602, 0o644, 0o610])
def test_a_run_file_others_could_read_or_write_is_not_trusted(folder: Path, mode: int) -> None:
    write_run(folder, 4000)
    (folder / RUN_FILE).chmod(mode)
    assert read_run(folder) is None


@pytest.mark.skipif(not POSIX, reason="mode bits and owners are POSIX's")
@pytest.mark.parametrize("mode", [0o720, 0o702, 0o777, 0o1777])
def test_a_run_file_in_a_folder_others_could_write_is_not_trusted(folder: Path, mode: int) -> None:
    write_run(folder, 4000)
    folder.chmod(mode)
    try:
        assert read_run(folder) is None
    finally:
        folder.chmod(0o700)


@pytest.mark.skipif(not POSIX, reason="mode bits and owners are POSIX's")
@pytest.mark.parametrize("mode", [0o700, 0o750, 0o755])
def test_a_folder_others_may_only_read_or_enter_is_trusted(folder: Path, mode: int) -> None:
    write_run(folder, 4000)
    folder.chmod(mode)
    try:
        assert read_run(folder) is not None
    finally:
        folder.chmod(0o700)


@pytest.mark.skipif(not POSIX, reason="owners are POSIX's")
def test_a_run_file_or_folder_another_user_owns_is_not_trusted(folder: Path) -> None:
    """Another local user's run file names their app and their token: the bridge would post the user's requests (SQL,
    ledger questions) to a program that user controls. Simulated by asking as another uid."""
    if sys.platform == "win32":  # a raise, not a call, so pyright checks the rest for POSIX only (S0113)
        raise pytest.skip.Exception(POSIX_OWNERS)
    write_run(folder, 4000)
    assert read_run(folder, uid=os.getuid()) is not None
    assert read_run(folder, uid=os.getuid() + 1) is None


@pytest.mark.parametrize(
    ("mode", "owner", "folder", "kept"),
    [
        pytest.param(0o600, 501, False, True, id="a file of mine, mine only"),
        pytest.param(0o600, 502, False, False, id="a file another user owns"),
        pytest.param(0o640, 501, False, False, id="a file group may read"),
        pytest.param(0o700, 501, True, True, id="a folder of mine"),
        pytest.param(0o755, 501, True, True, id="a folder others may read and enter"),
        pytest.param(0o700, 502, True, False, id="a folder another user owns"),
        pytest.param(0o770, 501, True, False, id="a folder group may write"),
    ],
)
def test_kept_privately_asks_the_owner_and_the_bits_of_a_file_and_of_its_folder(
    mode: int, owner: int, folder: bool, kept: bool
) -> None:
    """The owner check alone (a test cannot make a file of another user without root): the file's and the folder's."""
    assert bridge.kept_privately(mode, owner, 501, folder=folder) is kept


@pytest.mark.skipif(not POSIX, reason="signals are POSIX's")
def test_the_pid_check_never_signals_a_process_group() -> None:
    """`kill(0, 0)` and `kill(-n, 0)` would probe a whole group; pids under 1 are never alive."""
    assert bridge.pid_alive(0) is False
    assert bridge.pid_alive(-1) is False
    assert bridge.pid_alive(os.getpid()) is True


def test_the_pid_check_answers_a_finished_process_as_not_alive() -> None:
    assert bridge.pid_alive(a_dead_pid()) is False
    assert bridge.pid_alive(os.getpid()) is True


@pytest.mark.needs_process_control
@pytest.mark.skipif(sys.platform != "win32", reason="the Windows check")
def test_the_windows_pid_check_never_ends_the_process_it_asks_about() -> None:
    """On Windows `os.kill(pid, 0)` is TerminateProcess: the check must open the process, never signal it."""
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert bridge.pid_alive(child.pid) is True
        assert child.poll() is None
    finally:
        child.kill()
        child.wait()


# -- the end, and silence ---------------------------------------------------------------------------------------------


def test_end_of_input_waits_for_the_requests_in_flight(app: FakeApp, folder: Path) -> None:
    released = threading.Event()

    def respond(message: dict[str, Any], headers: dict[str, str]) -> tuple[int, bytes]:
        released.wait(0.5)  # still in flight when stdin ends
        return echo(message, headers)

    app.respond = respond
    write_run(folder, app.start())
    answers = run_bridge(folder, rpc(1, "ping"), rpc(2, "ping"), rpc(3, "ping"))
    assert sorted(a["id"] for a in answers) == [1, 2, 3]


def test_the_requests_in_flight_are_bounded(app: FakeApp, folder: Path) -> None:
    """A flood of lines waits on stdin, never a thread per line (INV-10)."""
    most = 0
    now = 0
    lock = threading.Lock()
    gate = threading.Event()

    def respond(message: dict[str, Any], headers: dict[str, str]) -> tuple[int, bytes]:
        nonlocal most, now
        with lock:
            now += 1
            most = max(most, now)
        gate.wait(0.05)
        with lock:
            now -= 1
        return echo(message, headers)

    app.respond = respond
    write_run(folder, app.start())
    count = bridge.MAX_IN_FLIGHT * 3
    answers = run_bridge(folder, *(rpc(i, "ping") for i in range(count)))
    assert sorted(a["id"] for a in answers) == list(range(count))
    assert most <= bridge.MAX_IN_FLIGHT


def test_the_bridge_writes_nothing_to_stderr_of_what_it_carries(
    app: FakeApp, folder: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    asked_sql = "SELECT 'bridge-secret-sql'"
    write_run(folder, app.start())
    run_bridge(
        folder,
        rpc(1, "initialize", {"clientInfo": {"name": "bridge-secret-client"}}),
        rpc(2, "tools/call", {"name": "query_sql", "arguments": {"sql": asked_sql}}),
        b"{broken\n",
    )
    (folder / RUN_FILE).unlink()
    run_bridge(folder, rpc(3, "tools/call", {"name": "query_sql", "arguments": {"sql": asked_sql}}))
    captured = capfd.readouterr()
    assert captured.err == ""


def test_the_bridge_never_starts_a_process() -> None:
    """ADR-0062: the bridge never starts the app; it imports nothing that could (it reads the run file and posts)."""
    source = Path(bridge.__file__).read_text(encoding="utf-8")
    imported: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            imported.add(node.module.split(".")[0])
    assert imported.isdisjoint({"subprocess", "multiprocessing", "pty", "webbrowser"})
    assert [n.module for n in ast.walk(ast.parse(source)) if isinstance(n, ast.ImportFrom) and n.module
            and n.module.startswith("app")] == ["app.mcp.signing"]  # fmt: skip
    signing = Path(bridge.__file__).with_name("signing.py").read_text(encoding="utf-8")
    assert "subprocess" not in signing
    assert "os.system" not in source
    assert "os.spawn" not in source
    assert "os.exec" not in source
    assert "startfile" not in source
    assert imported <= {"__future__", "app", "argparse", "contextlib", "ctypes", "decimal", "http", "json", "os", "re",
                        "stat", "sys", "threading", "typing", "collections", "dataclasses", "pathlib",
                        "socket", "time"}  # fmt: skip


def test_the_module_runs_as_the_command_and_refuses_a_missing_argument(tmp_path: Path) -> None:
    done = subprocess.run([sys.executable, "-I", "-m", "app.mcp.bridge"], input=b"", capture_output=True, check=False)
    assert done.returncode == 2
    assert b"--app-local-data" in done.stderr
    done = subprocess.run(  # noqa: S603 (this interpreter, the module under test, a temp folder)
        [sys.executable, "-I", "-m", "app.mcp.bridge", "--app-local-data", str(tmp_path)],
        input=rpc(1, "ping"),
        capture_output=True,
        check=False,
    )
    assert done.returncode == 0
    assert json.loads(done.stdout) == {"jsonrpc": "2.0", "id": 1, "error": {"code": -32000, "message": NOT_RUNNING}}
    assert done.stdout.endswith(b"\n")
    assert not done.stdout.endswith(b"\r\n")  # Windows too: the binary stream, never a text one
    assert done.stderr == b""


# -- the Claude Desktop config ----------------------------------------------------------------------------------------


@pytest.mark.cap("CAP-MCP-AGENT-SWITCH")
def test_the_desktop_config_names_this_interpreter_and_app_folder_as_json() -> None:
    text = bridge.desktop_config("/opt/ft/bin/python3", "/opt/ft/app data")
    assert json.loads(text) == {
        "mcpServers": {
            "finzytrack": {
                "command": "/opt/ft/bin/python3",
                "args": ["-I", "-m", "app.mcp.bridge", "--app-local-data", "/opt/ft/app data"],
            }
        }
    }


def test_the_desktop_config_escapes_a_windows_path() -> None:
    text = bridge.desktop_config("C:\\FT\\python.exe", "C:\\FT\\Data")
    assert "C:\\\\FT\\\\python.exe" in text
    assert json.loads(text)["mcpServers"]["finzytrack"]["args"][-1] == "C:\\FT\\Data"


# -- S0331 (BL-0518 K1b): the AI app's key (`design/specs/verticals/S-K-ai-app-keys.md` §4.1: "Only to a proved app,
# the call adds `X-FT-Agent-Key: <key>`, unsigned"; §4.2: `--key-file`, "the key stays on the server in a 0600 file";
# S0323's red team RT-9: the environment variable dropped once read; the key file judged as the run file is) ---------

KEY = "ftk_" + "Q" * 11 + "_" + "w" * 43
KEY_LOWER = KEY_HEADER.lower()


def keyed_bridge(folder: Path, key: str | bridge.KeyProblem | None, *lines: bytes) -> list[dict[str, Any]]:
    out = Out()
    assert Bridge(folder, out, key).serve(io.BytesIO(b"".join(lines))) == 0
    return out.lines()


@pytest.mark.cap("CAP-MCP-KEYS")
def test_the_key_rides_on_each_call_never_on_a_hello(app: FakeApp, folder: Path) -> None:
    write_run(folder, app.start())
    answers = keyed_bridge(folder, KEY, rpc(1, "initialize", {"clientInfo": {"name": "c"}}), rpc(2, "tools/list"))
    assert len(answers) == 2
    assert [h.get(KEY_LOWER) for _, h, _ in app.seen] == [KEY, KEY]
    assert len(app.hellos) == 2
    assert all(KEY_LOWER not in h and all(KEY not in v for v in h.values()) for h in app.hellos)
    assert all(KEY.encode() not in body for body in app.raw)


@pytest.mark.cap("CAP-MCP-KEYS")
def test_a_bridge_without_a_key_sends_none(app: FakeApp, folder: Path) -> None:
    write_run(folder, app.start())
    keyed_bridge(folder, None, rpc(1, "ping"))
    ((_, headers, _),) = app.seen
    assert KEY_LOWER not in headers


@pytest.mark.cap("CAP-MCP-KEYS")
@pytest.mark.parametrize("proof", ["0" * 64, None])
def test_a_stranger_on_the_port_never_sees_the_key(app: FakeApp, folder: Path, proof: str | None) -> None:
    """A peer without the launch token (a forged proof, or a refused hello) gets the hello only: no key."""
    if proof is None:
        app.token = "a-program-that-is-not-finzytrack-" + "z" * 20
    else:
        app.forge = proof
    write_run(folder, app.start())
    (answer,) = keyed_bridge(folder, KEY, rpc(1, "tools/call", {"name": "query_sql"}))
    assert tool_text(answer) == NOT_RUNNING
    assert app.seen == []
    assert all(KEY_LOWER not in h and all(KEY not in v for v in h.values()) for h in app.hellos)
    assert all(KEY.encode() not in body for body in app.raw)


@pytest.mark.cap("CAP-MCP-KEYS")
def test_the_exchange_made_again_after_a_restart_carries_the_key(app: FakeApp, folder: Path) -> None:
    port = app.start()
    write_run(folder, port, token=OTHER_TOKEN)

    def restarted() -> None:
        write_run(folder, port)

    app.on_hello = restarted
    (answer,) = keyed_bridge(folder, KEY, rpc(1, "ping"))
    assert answer["result"] == {"echo": "ping"}
    assert [h.get(KEY_LOWER) for _, h, _ in app.seen] == [KEY]


@pytest.mark.cap("CAP-MCP-KEYS")
@pytest.mark.inv("INV-23")
def test_the_key_is_taken_from_the_environment_and_removed_from_it() -> None:
    environ = {bridge.KEY_ENV: f"  {KEY}\n", "OTHER": "kept"}
    assert bridge.take_key(environ, None) == KEY
    assert environ == {"OTHER": "kept"}
    assert bridge.take_key(environ, None) is None


@pytest.mark.cap("CAP-MCP-KEYS")
@pytest.mark.parametrize("value", ["", "   ", "ftk key with spaces", "ftk_café", "k" * 129, "a\nb", "ftk;rm"])
def test_a_value_no_key_has_is_not_sent(value: str) -> None:
    assert bridge.take_key({bridge.KEY_ENV: value}, None) is None


@pytest.mark.cap("CAP-MCP-KEYS")
def test_any_value_of_the_keys_alphabet_is_sent_for_the_app_to_judge() -> None:
    assert bridge.take_key({bridge.KEY_ENV: "k" * 128}, None) == "k" * 128
    assert bridge.take_key({bridge.KEY_ENV: "ftk_typo"}, None) == "ftk_typo"


@pytest.mark.cap("CAP-MCP-KEYS")
@pytest.mark.inv("INV-23")
def test_main_removes_the_key_from_its_own_environment(
    folder: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """RT-9: once read, `FINZYTRACK_KEY` is gone from the bridge's environment, so no process it might start inherits
    it."""
    monkeypatch.setenv(bridge.KEY_ENV, KEY)
    taken: list[object] = []
    real = bridge.Bridge.serve

    def serve(self: Bridge, inp: Any) -> int:
        taken.append(self.key)
        taken.append(os.environ.get(bridge.KEY_ENV))
        return real(self, io.BytesIO(b""))

    monkeypatch.setattr(bridge.Bridge, "serve", serve)
    assert bridge.main(["--app-local-data", str(folder)]) == 0
    assert taken == [KEY, None]
    assert bridge.KEY_ENV not in os.environ


def key_file(tmp_path: Path, content: bytes = KEY.encode() + b"\n", mode: int = 0o600) -> Path:
    path = tmp_path / "key"
    path.write_bytes(content)
    if POSIX:
        path.chmod(mode)
    return path


@pytest.mark.cap("CAP-MCP-KEYS")
def test_a_key_file_of_this_user_only_is_read_and_wins_over_the_environment(tmp_path: Path) -> None:
    path = key_file(tmp_path)
    environ = {bridge.KEY_ENV: "ftk_from_env"}
    assert bridge.take_key(environ, path) == KEY
    assert environ == {}  # removed even though the file was used


@pytest.mark.cap("CAP-MCP-KEYS")
@pytest.mark.skipif(not POSIX, reason=POSIX_OWNERS)
@pytest.mark.parametrize("mode", [0o640, 0o604, 0o620, 0o602, 0o644, 0o660, 0o606, 0o610, 0o601])
def test_a_key_file_others_may_read_or_change_is_never_used(tmp_path: Path, mode: int) -> None:
    path = key_file(tmp_path, mode=mode)
    assert bridge.take_key({}, path) == bridge.KeyProblem(bridge.KEY_FILE_SHARED)


@pytest.mark.cap("CAP-MCP-KEYS")
@pytest.mark.skipif(not POSIX, reason=POSIX_OWNERS)
@pytest.mark.parametrize("mode", [0o600, 0o400, 0o700])
def test_a_key_file_only_this_user_may_read_is_used(tmp_path: Path, mode: int) -> None:
    assert bridge.take_key({}, key_file(tmp_path, mode=mode)) == KEY


@pytest.mark.cap("CAP-MCP-KEYS")
@pytest.mark.skipif(not POSIX, reason=POSIX_OWNERS)
def test_a_key_file_another_user_owns_is_never_used(tmp_path: Path) -> None:
    if sys.platform == "win32":  # a raise, not a call, so pyright checks the rest for POSIX only (S0113)
        raise pytest.skip.Exception(POSIX_OWNERS)
    path = key_file(tmp_path)
    assert bridge.read_key_file(path, uid=os.getuid()) == KEY
    assert bridge.read_key_file(path, uid=os.getuid() + 1) == bridge.KeyProblem(bridge.KEY_FILE_SHARED)


@pytest.mark.cap("CAP-MCP-KEYS")
@pytest.mark.skipif(not POSIX, reason=POSIX_OWNERS)
def test_a_link_to_a_private_key_file_is_followed_and_its_target_judged(tmp_path: Path) -> None:
    target = key_file(tmp_path)
    link = tmp_path / "linked-key"
    link.symlink_to(target)
    assert bridge.take_key({}, link) == KEY
    target.chmod(0o644)
    assert bridge.take_key({}, link) == bridge.KeyProblem(bridge.KEY_FILE_SHARED)


@pytest.mark.cap("CAP-MCP-KEYS")
def test_a_key_file_that_is_missing_a_folder_or_too_large_is_unreadable(tmp_path: Path) -> None:
    unreadable = bridge.KeyProblem(bridge.KEY_FILE_UNREADABLE)
    assert bridge.take_key({}, tmp_path / "missing") == unreadable
    (tmp_path / "a-folder").mkdir(mode=0o700)
    assert bridge.take_key({}, tmp_path / "a-folder") == unreadable
    big = key_file(tmp_path, KEY.encode() + b" " * bridge.MAX_KEY_FILE)
    assert bridge.take_key({}, big) == unreadable
    at_limit = key_file(tmp_path, KEY.encode() + b" " * (bridge.MAX_KEY_FILE - len(KEY)))
    assert bridge.take_key({}, at_limit) == KEY


@pytest.mark.cap("CAP-MCP-KEYS")
@pytest.mark.skipif(not POSIX, reason="a FIFO is POSIX's")
def test_a_fifo_given_as_the_key_file_is_never_waited_on(tmp_path: Path) -> None:
    if sys.platform == "win32":  # a raise, not a call, so pyright checks the rest for POSIX only (S0113)
        raise pytest.skip.Exception(POSIX_OWNERS)
    fifo = tmp_path / "key"
    os.mkfifo(fifo, 0o600)
    answers: list[object] = []
    looker = threading.Thread(target=lambda: answers.append(bridge.take_key({}, fifo)), daemon=True)
    looker.start()
    looker.join(WAIT)
    assert not looker.is_alive(), "the bridge waited on a FIFO"
    assert answers == [bridge.KeyProblem(bridge.KEY_FILE_UNREADABLE)]


@pytest.mark.cap("CAP-MCP-KEYS")
@pytest.mark.skipif(not POSIX, reason="a FIFO and a device are POSIX's")
@pytest.mark.parametrize("kind", ["fifo", "device"])
def test_a_fifo_or_a_device_at_the_key_files_name_is_never_opened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    """S0331 round 2 (R2-3): the look refuses anything but a regular file before any open (the module's docstring: "a
    FIFO or a device is never opened"); opening a FIFO's read end releases a waiting writer, a device's open can act."""
    if sys.platform == "win32":  # a raise, not a call, so pyright checks the rest for POSIX only (S0113)
        raise pytest.skip.Exception(POSIX_OWNERS)
    if kind == "fifo":
        path = tmp_path / "key"
        os.mkfifo(path, 0o600)
    else:
        path = Path("/dev/null")  # a character device on every POSIX system; only looked at here
    opened: list[object] = []

    def never(p: object, *args: Any, **kwargs: Any) -> int:
        opened.append(p)
        raise OSError("opened")

    monkeypatch.setattr(os, "open", never)
    assert bridge.read_key_file(path) == bridge.KeyProblem(bridge.KEY_FILE_UNREADABLE)
    assert opened == [], "the key file's name was opened though it is not a regular file"


@pytest.mark.cap("CAP-MCP-KEYS")
def test_a_key_file_holding_no_keys_form_sends_no_key(tmp_path: Path) -> None:
    assert bridge.take_key({}, key_file(tmp_path, b"\xff\xfe not text")) is None
    assert bridge.take_key({}, key_file(tmp_path, b"")) is None


@pytest.mark.cap("CAP-MCP-KEYS")
@pytest.mark.parametrize("text", [bridge.KEY_FILE_SHARED, bridge.KEY_FILE_UNREADABLE])
def test_a_key_file_not_used_answers_every_request_itself_and_posts_nothing(
    app: FakeApp, folder: Path, text: str
) -> None:
    write_run(folder, app.start())
    answers = keyed_bridge(folder, bridge.KeyProblem(text), rpc(1, "initialize"), rpc(2, "tools/call", {"name": "x"}))
    assert {a["id"]: a.get("error", a.get("result")) for a in answers} == {
        1: {"code": -32000, "message": text},
        2: {"content": [{"type": "text", "text": text}], "isError": True},
    }
    assert app.raw == []
    assert app.hellos == []


@pytest.mark.cap("CAP-MCP-KEYS")
@pytest.mark.inv("INV-23")
def test_the_key_file_option_runs_as_the_command_and_writes_nothing_to_stderr(tmp_path: Path, folder: Path) -> None:
    path = key_file(tmp_path, mode=0o644)
    done = subprocess.run(  # noqa: S603 (this interpreter, the module under test, temp files)
        [sys.executable, "-I", "-m", "app.mcp.bridge", "--app-local-data", str(folder), "--key-file", str(path)],
        input=rpc(1, "ping"),
        capture_output=True,
        check=False,
        env={**os.environ, bridge.KEY_ENV: KEY},
    )
    assert done.returncode == 0
    expected = bridge.KEY_FILE_SHARED if POSIX else NOT_RUNNING
    assert json.loads(done.stdout) == {"jsonrpc": "2.0", "id": 1, "error": {"code": -32000, "message": expected}}
    assert done.stderr == b""


def test_the_key_file_texts_are_plain() -> None:
    assert bridge.KEY_FILE_SHARED == (
        "Finzytrack did not use the key file: another user account may read or change it. "
        "Make the file yours and readable only by you, then start this AI app again."
    )
    assert bridge.KEY_FILE_UNREADABLE == (
        "Finzytrack could not read the key file given with --key-file. Check that it is a file of yours, "
        "then start this AI app again."
    )


@pytest.mark.cap("CAP-MCP-KEYS")
def test_a_key_file_swapped_in_between_the_look_and_the_open_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The name is looked at (`os.stat`), then opened: the file opened must be the one looked at."""
    path = key_file(tmp_path)
    assert bridge.read_key_file(path) == KEY
    other = tmp_path / "other"
    other.write_text("x")
    real = os.stat

    def swapped(p: str | os.PathLike[str], *args: Any, **kwargs: Any) -> os.stat_result:
        return real(other) if Path(p) == path else real(p, *args, **kwargs)

    monkeypatch.setattr(os, "stat", swapped)
    assert bridge.read_key_file(path) == bridge.KeyProblem(bridge.KEY_FILE_UNREADABLE)


@pytest.mark.cap("CAP-MCP-KEYS")
def test_a_fifo_swapped_in_between_the_look_and_the_open_never_holds_the_bridge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S0331 round 1 (V-4, RT-3; brief D8): the key file is opened without waiting, so a FIFO put at the name after the
    look (a regular file then) is opened at once, seen for what it is on the descriptor and never read."""
    if sys.platform == "win32":  # a raise, not a call, so pyright checks the rest for POSIX only (S0113)
        raise pytest.skip.Exception(POSIX_OWNERS)
    path = key_file(tmp_path)
    real = os.stat

    def stat_then_swap(p: str | os.PathLike[str], *args: Any, **kwargs: Any) -> os.stat_result:
        looked = real(p, *args, **kwargs)
        if Path(p) == path:
            path.unlink()
            os.mkfifo(path, 0o600)  # the swap, between the look and the open
        return looked

    monkeypatch.setattr(os, "stat", stat_then_swap)
    answers: list[object] = []
    opener = threading.Thread(target=lambda: answers.append(bridge.read_key_file(path)), daemon=True)
    opener.start()
    opener.join(5.0)  # an open that does not wait returns at once
    if opener.is_alive():  # release the held open (a writer pairs with it) so the thread ends, then fail
        os.close(os.open(path, os.O_WRONLY))
        opener.join(WAIT)
        pytest.fail("the bridge waited on a FIFO swapped in after the look")
    assert answers == [bridge.KeyProblem(bridge.KEY_FILE_UNREADABLE)]
