"""The server's cap on waiting connections (S0299, BL-0449; ADR-0040; INV-10): `app.main.server_config` serves the
API with `CappedH11`, which keeps the connections whose request head has not fully arrived (a fresh connection, and a
kept-alive one after its response) in the order their waiting began, and closes the oldest when one more would pass
`ServePolicy.max_waiting`. A byte received never makes a connection younger; a connection whose head has arrived is
never counted or closed by the cap. The accept batch (`ServePolicy.accept_batch`) is uvicorn's `backlog`.

These run an in-process server through `server_config` with a small cap, on a loopback port of its own, on every OS.
The real sidecar's tests (all OSes, and under a 256-descriptor limit on POSIX) are in `tests/test_main.py`
(`test_BL_0449_...`).

How a test knows the server has seen its connections: the server accepts in order and runs `connection_made` in
that order, and closes an evicted connection before the request of a later connection can be answered; so once a
probe's answer is read, every earlier connection has been made and every eviction it caused has been sent.
"""

from __future__ import annotations

import http.client
import select
import socket
import sys
import threading
import time
from collections.abc import Awaitable, Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi import FastAPI

from app import main
from app.api.callers import CALLER_KEY
from app.main import ServePolicy

DEADLINE = 30.0
"""A hang guard only: every wait below ends as soon as its condition holds."""

CAP = 4


@dataclass
class Served:
    port: int
    server: main.ApiServer
    started: threading.Event
    release: threading.Event


def _routes(app: FastAPI, started: threading.Event, release: threading.Event) -> None:
    @app.get("/ok")
    def ok() -> dict[str, int]:
        return {"ok": 1}

    @app.get("/hold")
    def hold() -> dict[str, int]:
        started.set()
        release.wait(DEADLINE)
        return {"held": 1}


def _app(started: threading.Event, release: threading.Event) -> FastAPI:
    app = FastAPI()
    _routes(app, started, release)
    return app


def wait_until(condition: Callable[[], bool]) -> None:
    end = time.monotonic() + DEADLINE
    tick = threading.Event()
    while not condition():
        assert time.monotonic() < end, "not within the hang guard"
        tick.wait(0.01)


def start(
    app: FastAPI, policy: ServePolicy, keep_alive: int | None = None
) -> tuple[main.ApiServer, threading.Thread, socket.socket, int]:
    sock = main.bind(0)
    port = main.bound_address(sock)[1]
    config = main.server_config(app, sock, policy)
    if keep_alive is not None:
        config.timeout_keep_alive = keep_alive
    server = main.ApiServer(config)
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    wait_until(lambda: server.started)
    return server, thread, sock, port


@contextmanager
def served() -> Generator[Served]:
    started, release = threading.Event(), threading.Event()
    # uvicorn's own keep-alive close (5 s) stays out of these tests' way
    server, thread, sock, port = start(_app(started, release), ServePolicy(max_waiting=CAP), keep_alive=600)
    try:
        yield Served(port, server, started, release)
    finally:
        release.set()
        server.should_exit = True
        server.force_exit = True
        thread.join(DEADLINE)
        sock.close()
        assert not thread.is_alive()


def part(port: int) -> bytes:
    """The first lines of a request head, without the blank line that ends it."""
    return f"GET /ok HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n".encode()


@contextmanager
def connections() -> Generator[list[socket.socket]]:
    held: list[socket.socket] = []
    try:
        yield held
    finally:
        for s in held:
            s.close()


def waiting(port: int, held: list[socket.socket], *, send: bool = True) -> socket.socket:
    s = socket.create_connection(("127.0.0.1", port), timeout=DEADLINE)
    held.append(s)
    if send:
        s.sendall(part(port))
    return s


def probe(port: int, path: str = "/ok") -> int:
    """One whole request on a new connection, closed after its answer; its status."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=DEADLINE)
    try:
        conn.request("GET", path, headers={"Connection": "close"})
        response = conn.getresponse()
        response.read()
        return response.status
    finally:
        conn.close()


def _ended(s: socket.socket) -> bool:
    try:
        return s.recv(1) == b""
    except (ConnectionResetError, ConnectionAbortedError):
        return True


def closed_now(socks: list[socket.socket]) -> set[socket.socket]:
    """The ones the server has closed (an end of stream or a reset is waiting to be read)."""
    readable, _, _ = select.select(socks, [], [], 0.1)
    return {s for s in readable if _ended(s)}


def wait_closed(s: socket.socket) -> None:
    s.settimeout(DEADLINE)
    assert _ended(s), "the server sent bytes instead of closing"


def test_a_byte_received_does_not_make_a_waiting_connection_younger() -> None:
    with served() as srv, connections() as held:
        a = waiting(srv.port, held)
        b = waiting(srv.port, held)
        c = waiting(srv.port, held)
        assert probe(srv.port) == 200  # A, B, C waiting; the probe was the fourth and left on its head
        a.sendall(b"X-More: 1\r\n")  # A sends more of its head, still unfinished
        assert probe(srv.port) == 200
        d = waiting(srv.port, held)
        e = waiting(srv.port, held)  # the fifth waiting: the oldest goes, A whatever it sent
        assert probe(srv.port) == 200  # and the probe pushes out B
        wait_closed(a)
        wait_closed(b)
        assert closed_now([c, d, e]) == set()


def test_a_silent_connection_is_waiting_from_its_accept() -> None:
    with served() as srv, connections() as held:
        silent = waiting(srv.port, held, send=False)
        others = [waiting(srv.port, held) for _ in range(CAP)]
        assert probe(srv.port) == 200
        wait_closed(silent)
        assert len(closed_now(others)) == 1  # the probe pushed out the oldest of the others


def test_a_connection_whose_head_arrived_is_never_closed_by_the_cap() -> None:
    with served() as srv, connections() as held:
        busy = socket.create_connection(("127.0.0.1", srv.port), timeout=DEADLINE)
        held.append(busy)
        busy.sendall(part(srv.port).replace(b"/ok", b"/hold") + b"\r\n")
        assert srv.started.wait(DEADLINE)  # its head arrived: its request runs
        for _ in range(3 * CAP):
            waiting(srv.port, held)
        assert probe(srv.port) == 200
        assert closed_now([busy]) == set()
        srv.release.set()
        busy.settimeout(DEADLINE)
        answer = busy.recv(4096)
        assert answer.startswith(b"HTTP/1.1 200 "), answer


def test_a_kept_alive_connection_waits_again_from_its_response_at_the_back() -> None:
    with served() as srv, connections() as held:
        first = waiting(srv.port, held)
        kept = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=DEADLINE)
        try:
            kept.request("GET", "/ok")
            response = kept.getresponse()
            response.read()
            assert response.status == 200  # kept alive: waiting again, behind `first`
            more = [waiting(srv.port, held) for _ in range(2)]  # first, kept, more: four waiting, none closed
            kept.request("GET", "/ok")  # a second request on the kept connection is served
            again = kept.getresponse()
            again.read()
            assert again.status == 200  # waiting again, now behind `more`: first, more, kept
            sock = kept.sock
            assert sock is not None
            assert probe(srv.port) == 200  # the probe is the fifth while it waits: `first` goes
            wait_closed(first)
            assert closed_now([*more, sock]) == set()
            newer = waiting(srv.port, held)
            assert probe(srv.port) == 200  # more[0] goes
            wait_closed(more[0])
            assert closed_now([more[1], sock, newer]) == set()
            waiting(srv.port, held)
            assert probe(srv.port) == 200  # more[1] goes
            wait_closed(more[1])
            assert closed_now([sock]) == set()
            waiting(srv.port, held)
            assert probe(srv.port) == 200  # and then `kept`, the oldest by its last response
            wait_closed(sock)
        finally:
            kept.close()


def test_a_connection_answered_before_its_body_arrived_waits_from_its_response() -> None:
    """A request whose body is still coming when its answer is sent (the route never read it) leaves the connection
    open with nothing in progress: it waits from its response, so it is counted and the oldest goes first."""
    with served() as srv, connections() as held:
        stalled = socket.create_connection(("127.0.0.1", srv.port), timeout=DEADLINE)
        held.append(stalled)
        stalled.sendall(part(srv.port) + b"Content-Length: 100\r\n\r\n" + b"x" * 10)
        answer = b""
        while not answer.endswith(b'{"ok":1}'):  # the whole answer, however the bytes arrive
            more = stalled.recv(4096)
            assert more, answer
            answer += more
        assert answer.startswith(b"HTTP/1.1 200 "), answer
        others = [waiting(srv.port, held) for _ in range(CAP - 1)]
        assert probe(srv.port) == 200  # the fifth while it waits: `stalled`, the oldest, goes
        wait_closed(stalled)
        assert closed_now(others) == set()


def test_a_closed_connection_stops_counting() -> None:
    """A connection its client closed leaves the count. The closed ones are made before they close (the barrier
    probe below), as the server must have counted them for the test to mean anything: under load a client can
    connect, close and connect again before the server's loop runs, and then the server accepts the closed ones and
    the next together and counts them all before it reads any end of stream (S0303, BL-0516). Once made, a
    connection's end is read no later than a connect made after it is accepted, and its close runs before that newer
    connection is made (asyncio makes an accepted connection two loop passes later)."""
    with served() as srv, connections() as held:
        first = waiting(srv.port, held)
        gone = [waiting(srv.port, held) for _ in range(CAP - 2)]
        assert probe(srv.port) == 200  # the fourth: first and gone are made and waiting, nothing to close
        for s in gone:
            s.close()  # the client leaves: the server sees the end and drops it
        held[:] = [first]
        assert probe(srv.port) == 200
        rest = [waiting(srv.port, held) for _ in range(CAP - 2)]
        assert probe(srv.port) == 200  # first, rest and the probe: four; with gone still counted, first would go
        assert closed_now([first, *rest]) == set()


def test_pipelined_requests_are_answered_while_strangers_come() -> None:
    """Several requests in one write (pipelining): the second head is buffered while the first runs, so the
    connection is never waiting between them; it waits again only after the last answer, at the back."""
    with served() as srv, connections() as held:
        c = socket.create_connection(("127.0.0.1", srv.port), timeout=DEADLINE)
        held.append(c)
        host = f"Host: 127.0.0.1:{srv.port}\r\n"
        c.sendall(
            f"GET /hold HTTP/1.1\r\n{host}\r\nGET /ok HTTP/1.1\r\n{host}\r\nGET /ok HTTP/1.1\r\n{host}\r\n".encode()
        )
        assert srv.started.wait(DEADLINE)
        for _ in range(3 * CAP):
            waiting(srv.port, held)
        assert probe(srv.port) == 200
        srv.release.set()
        data = b""
        c.settimeout(DEADLINE)
        while data.count(b"HTTP/1.1 200") < 3:
            more = c.recv(65536)
            assert more, data
            data += more
        for _ in range(CAP - 2):  # it waits again, at the back: CAP - 2 newer ones and a probe do not close it
            waiting(srv.port, held)
        assert probe(srv.port) == 200
        assert closed_now([c]) == set()


class _Admit:
    """A stand-in for the caller gate: a request with `X-Admit: 1` is admitted (`CALLER_KEY` in its scope, as
    `app.api.callers.CallerGate` writes it); any other passes unadmitted."""

    def __init__(self, app: Callable[..., Awaitable[None]]) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: object, send: object) -> None:
        if scope["type"] == "http" and (b"x-admit", b"1") in scope.get("headers", []):
            scope[CALLER_KEY] = "window"
        await self.app(scope, receive, send)


def test_a_kept_alive_connection_of_an_admitted_caller_is_never_counted() -> None:
    """RT-1: after a response to a caller the gate admitted, the connection is that caller's (the bridge's hello
    and call share one); strangers past the cap never close it (uvicorn's keep-alive close still ends it when idle),
    while an unadmitted caller's kept-alive connection is counted."""
    started, release = threading.Event(), threading.Event()
    app = FastAPI()
    app.add_middleware(_Admit)
    _routes(app, started, release)
    server, thread, sock, port = start(app, ServePolicy(max_waiting=CAP), keep_alive=600)
    try:
        with connections() as held:
            admitted = http.client.HTTPConnection("127.0.0.1", port, timeout=DEADLINE)
            plain = http.client.HTTPConnection("127.0.0.1", port, timeout=DEADLINE)
            try:
                for conn, headers in ((admitted, {"X-Admit": "1"}), (plain, {})):
                    conn.request("GET", "/ok", headers=headers)
                    answer = conn.getresponse()
                    answer.read()
                    assert answer.status == 200
                for _ in range(3 * CAP):
                    waiting(port, held)
                assert probe(port) == 200
                assert admitted.sock is not None
                assert plain.sock is not None
                assert closed_now([admitted.sock]) == set()
                wait_closed(plain.sock)
                admitted.request("GET", "/ok", headers={"X-Admit": "1"})
                again = admitted.getresponse()
                again.read()
                assert again.status == 200
            finally:
                admitted.close()
                plain.close()
    finally:
        release.set()
        server.should_exit = True
        server.force_exit = True
        thread.join(DEADLINE)
        sock.close()


def test_an_admitted_idle_connection_is_closed_by_the_servers_keep_alive() -> None:
    """R2-2 (INV-10 for the exemption above): an admitted kept-alive connection is bounded by uvicorn's keep-alive
    close, as `server_config` sets it (no override here): left idle, the server closes it."""
    started, release = threading.Event(), threading.Event()
    app = FastAPI()
    app.add_middleware(_Admit)
    _routes(app, started, release)
    server, thread, sock, port = start(app, ServePolicy(max_waiting=CAP))
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=DEADLINE)
        try:
            conn.request("GET", "/ok", headers={"X-Admit": "1"})
            answer = conn.getresponse()
            answer.read()
            assert answer.status == 200
            assert conn.sock is not None
            wait_closed(conn.sock)  # within the hang guard; a server that never closes it fails here
        finally:
            conn.close()
    finally:
        release.set()
        server.should_exit = True
        server.force_exit = True
        thread.join(DEADLINE)
        sock.close()


def test_connects_queue_in_the_kernel_while_the_loop_is_busy() -> None:
    """S0299 fix round 2: the accept batch is small, but the listen queue is not (`ApiServer.startup` sets
    `LISTEN_QUEUE` again): 40 connects made while the event loop is busy wait in the kernel's queue and are all
    served once it is free (macOS resets a connect past a full queue, so a queue of 16 lost all but 17)."""
    entered, release = threading.Event(), threading.Event()
    app = FastAPI()

    @app.get("/busy")
    async def busy() -> dict[str, int]:
        entered.set()
        release.wait(DEADLINE)  # blocks the event loop itself, on purpose
        return {"busy": 1}

    @app.get("/ok")
    def ok() -> dict[str, int]:
        return {"ok": 1}

    # the default cap (64): 40 heads all arriving at once must not meet the cap, only the queue is under test
    server, thread, sock, port = start(app, ServePolicy(), keep_alive=600)
    try:
        with connections() as held:
            hold = waiting(port, held, send=False)
            hold.sendall(f"GET /busy HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
            assert entered.wait(DEADLINE)
            queued: list[socket.socket] = []
            try:
                for _ in range(40):
                    s = socket.create_connection(("127.0.0.1", port), timeout=DEADLINE)
                    queued.append(s)
                    s.sendall(f"GET /ok HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n".encode())
                release.set()
                for s in queued:
                    answer = b""
                    while chunk := s.recv(4096):
                        answer += chunk
                    assert answer.startswith(b"HTTP/1.1 200 "), answer
            finally:
                for s in queued:
                    s.close()
    finally:
        release.set()
        server.should_exit = True
        server.force_exit = True
        thread.join(DEADLINE)
        sock.close()


def test_the_newest_connection_is_served_however_many_wait() -> None:
    with served() as srv, connections() as held:
        old = [waiting(srv.port, held, send=i % 2 == 0) for i in range(5 * CAP)]
        assert probe(srv.port) == 200
        assert len(closed_now(old)) == 5 * CAP - CAP + 1  # all but the newest CAP - 1 (the probe was one of CAP)


def test_a_stop_with_waiting_connections_held_ends() -> None:
    started, release = threading.Event(), threading.Event()
    server, thread, sock, port = start(_app(started, release), ServePolicy(max_waiting=CAP))
    with connections() as held:
        for _ in range(CAP - 1):
            waiting(port, held)
        assert probe(port) == 200
        server.should_exit = True  # one stop: uvicorn's graceful shutdown, no force
        thread.join(DEADLINE)
        assert not thread.is_alive(), "the stop waited on a connection with no request"
    sock.close()


def test_the_policy_reaches_uvicorn() -> None:
    sock = main.bind(0)
    try:
        app = FastAPI()
        config = main.server_config(app, sock, ServePolicy(max_waiting=9, accept_batch=7))
        assert config.http is main.CappedH11
        default = main.server_config(app, sock)
        if sys.platform == "win32":  # the Proactor accepts one at a time: the listen queue stays uvicorn's
            assert config.backlog == default.backlog == main.LISTEN_QUEUE
        else:
            assert config.backlog == 7
            assert default.backlog == ServePolicy().accept_batch
    finally:
        sock.close()


@pytest.mark.parametrize("bad", [{"max_waiting": 0}, {"accept_batch": 0}])
def test_a_policy_with_no_room_is_refused(bad: dict[str, int]) -> None:
    with pytest.raises(ValueError, match="at least 1"):
        ServePolicy(**bad)
