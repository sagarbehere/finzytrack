"""An operation learns that its client left (S2517; `design/specs/shared-layer.md` §2.1 `stops_when_left`, §2.3).

Only a read that declares it is told; a write runs to its end whether or not anybody still waits for its answer, and
the watch beside a call never ends the call. Over a real server, since only a connection can close."""

from __future__ import annotations

import asyncio
import gc
import logging
import socket
import struct
import sys
import threading
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ConfigDict

from app.api import ops_routes
from app.api.ops_routes import watch_client
from app.ops.context import OpContext
from app.ops.fields import RequestId
from app.ops.op import query, stage
from app.ops.registry import Registry
from app.platform.errors import ErrorCode
from app.workspaces.access import Open, WorkspaceKey
from app.workspaces.containers import GenerationFloors, WorkspaceContainer
from tests.api.served_support import DEADLINE, answer, ask, ask_as_agent, served
from tests.api.support import FakeContainer, FixedAccess, client, create_app
from tests.mirror.apart_support import wait_until
from tests.ops.dispatcher_support import Everyone

K = WorkspaceKey("000000000000000a")
V1 = "1/sha256:" + "1" * 64
RID = "00000000-0000-4000-8000-000000000001"


class In(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    text: str = ""


class Staged(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    request_id: RequestId


class Out(BaseModel, frozen=True):
    n: int


class Work:
    """Two operations that work until they are let go: a read that declares `stops_when_left`, and a stage."""

    def __init__(self, tmp: Path) -> None:
        self.inside, self.go = threading.Semaphore(0), threading.Event()
        self.read_ended: list[str] = []
        self.written: list[int] = []
        self.container = FakeContainer(FixedAccess(Open(K)), agents=True)
        self.container.containers[K] = WorkspaceContainer(K, str(tmp), GenerationFloors(Everyone()))
        ops = (
            query(
                name="test.read",
                version=1,
                scope="config",
                summary="s",
                input=In,
                output=Out,
                errors=(),
                run=self._read,
                transport="post",
                stops_when_left=True,
            ),
            stage(
                name="test.write",
                version=1,
                scope="config",
                summary="s",
                input=Staged,
                output=Out,
                errors=(ErrorCode.REQUEST_ID_REUSED,),
                run=self._write,
            ),
        )
        self.app = create_app(lambda: self.container, routers=[], ops=Registry(ops))

    def _read(self, ctx: OpContext, inp: In) -> Out:
        self.inside.release()
        wait_until(lambda: self.go.is_set() or ctx.left(), DEADLINE)
        self.read_ended.append("left" if ctx.left() else "let go")
        return Out(n=len(inp.text))

    def _write(self, ctx: OpContext, inp: Staged) -> Out:
        self.inside.release()
        assert self.go.wait(DEADLINE)
        self.written.append(1)
        return Out(n=len(self.written))


READ, WRITE = (f"/api/w/{K}/ops/test.{name}" for name in ("read", "write"))


def test_a_read_that_declares_it_is_told_that_its_client_left(tmp_path: Path) -> None:
    work = Work(tmp_path)
    with served(work.app) as address:
        with socket.create_connection(address, timeout=DEADLINE) as client:
            client.sendall(ask(READ, {}))
            assert work.inside.acquire(timeout=DEADLINE)
        assert wait_until(lambda: work.read_ended == ["left"])


def test_a_client_that_left_before_the_run_began_is_told_too(tmp_path: Path) -> None:
    """The connection closes with the request's last byte, whichever the server sees first."""
    work = Work(tmp_path)
    with served(work.app) as address:
        for _ in range(5):
            with socket.create_connection(address, timeout=DEADLINE) as client:
                client.sendall(ask(READ, {}))
        with socket.create_connection(address, timeout=DEADLINE) as client:  # the server still answers
            work.go.set()
            client.sendall(ask(READ, {"text": "four"}))
            assert answer(client)["data"] == {"n": 4}
        assert "let go" in work.read_ended


def test_a_write_whose_client_left_is_completed_and_its_outcome_kept(tmp_path: Path) -> None:
    """Must not pass: a write stopped, or its outcome lost, because nobody waited for the answer."""
    work = Work(tmp_path)
    with served(work.app) as address:
        with socket.create_connection(address, timeout=DEADLINE) as client:
            client.sendall(ask(WRITE, {"request_id": RID}))
            assert work.inside.acquire(timeout=DEADLINE)
        # the server has seen the close once a later request on a new connection is answered
        with socket.create_connection(address, timeout=DEADLINE) as other:
            other.sendall(ask(READ, {}))
            assert work.inside.acquire(timeout=DEADLINE)
            assert work.written == []
            work.go.set()
            answer(other)
        assert wait_until(lambda: work.written == [1])
        with socket.create_connection(address, timeout=DEADLINE) as again:
            again.sendall(ask(WRITE, {"request_id": RID}))
            assert answer(again)["data"] == {"n": 1}  # the first outcome, nothing written twice
    assert work.written == [1]


def test_a_finished_request_never_marks_the_next_one_on_its_connection(tmp_path: Path) -> None:
    work = Work(tmp_path)
    work.go.set()
    with served(work.app) as address, socket.create_connection(address, timeout=DEADLINE) as client:
        for text in ("a", "bb", "ccc"):  # one after the other
            client.sendall(ask(READ, {"text": text}))
            assert answer(client)["data"] == {"n": len(text)}
        work.go.clear()
        client.sendall(ask(READ, {"text": "x" * 50_000}) + ask(READ, {}))  # pipelined; the body reaches the run whole
        assert work.inside.acquire(timeout=DEADLINE)
        work.go.set()
        assert answer(client)["data"] == {"n": 50_000}
        assert wait_until(lambda: len(work.read_ended) == 5)
    assert work.read_ended == ["let go"] * 5


def test_only_an_operation_that_declares_it_is_watched(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Must not pass: a write with a watch beside it."""
    watched: list[object] = []

    def watch(receive: Any) -> Any:
        watched.append(receive)
        return watch_client(receive)

    monkeypatch.setattr(ops_routes, "watch_client", watch)
    work = Work(tmp_path)
    work.go.set()
    window = client(work.app)
    assert window.request("POST", WRITE, json={"request_id": RID}).status_code == 200
    assert watched == []
    assert window.request("POST", READ, json={}).status_code == 200
    assert len(watched) == 1


def reset(connection: socket.socket) -> None:
    """Close with a reset, as a program that is ended does: what the server still sends or reads fails."""
    linger = struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0)
    connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
    connection.close()


def test_a_client_that_resets_its_connection_is_no_fault_in_the_log(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """While its read is at work, and once it is answered. BL-2525: on Windows asyncio may log a line here."""
    work = Work(tmp_path)
    with caplog.at_level(logging.INFO), served(work.app) as address:
        for n in range(1, 4):
            at_work = socket.create_connection(address, timeout=DEADLINE)
            at_work.sendall(ask(READ, {}))
            assert work.inside.acquire(timeout=DEADLINE)
            reset(at_work)
            assert wait_until(lambda n=n: work.read_ended == ["left"] * n)
        work.go.set()
        idle = socket.create_connection(address, timeout=DEADLINE)
        idle.sendall(ask(READ, {}))
        answer(idle)
        reset(idle)
        with socket.create_connection(address, timeout=DEADLINE) as last:  # the server still answers
            last.sendall(ask(READ, {}))
            answer(last)
    assert [(r.name, r.getMessage()) for r in caplog.records if r.levelno >= logging.WARNING] == []
    assert work.container.log.lines == []


async def _watched(receive: Any, *, turns: int = 5) -> bool:
    async with watch_client(receive) as left:
        for _ in range(turns):
            await asyncio.sleep(0)
        return left()


def test_a_watch_that_fails_says_nothing_of_the_client_and_is_not_logged(caplog: pytest.LogCaptureFixture) -> None:
    async def breaks() -> Any:
        raise RuntimeError

    async def never() -> Any:
        await asyncio.Event().wait()

    async def gone() -> Any:
        return {"type": "http.disconnect"}

    said = iter([{"type": "http.request", "body": b"", "more_body": False}])

    async def body_first() -> Any:  # a request with no body, not read before
        return next(said, None) or await never()

    with caplog.at_level(logging.DEBUG):
        assert [asyncio.run(_watched(one), debug=True) for one in (breaks, never, gone)] == [False, False, True]
        assert not asyncio.run(_watched(body_first))
        gc.collect()  # a task whose error nobody read says so when it is dropped
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []


def test_the_watch_hides_no_error_of_the_call_and_leaves_no_task() -> None:
    async def never() -> Any:
        await asyncio.Event().wait()

    async def breaks() -> None:
        async with watch_client(never):
            await asyncio.sleep(0)
            raise KeyError

    async def go() -> int:
        with pytest.raises(KeyError):
            await breaks()
        return len(asyncio.all_tasks())

    assert asyncio.run(go()) == 1  # this one


# -- an AI app (S2520, B-core BC6c): its call is shielded, and only a read that declares it is told --------------------


def test_S2520_a_read_that_declares_it_is_told_that_its_AI_app_left(tmp_path: Path) -> None:
    work = Work(tmp_path)
    with served(work.app) as address:
        with socket.create_connection(address, timeout=DEADLINE) as client:
            ask_as_agent(client, "test_read", {"workspace": K})
            assert work.inside.acquire(timeout=DEADLINE)
            assert work.read_ended == []
        assert wait_until(lambda: work.read_ended == ["left"])


def test_S2520_a_write_whose_AI_app_left_is_completed(tmp_path: Path) -> None:
    """Must not pass: a write stopped, or never run to its end, because its AI app went away."""
    work = Work(tmp_path)
    with served(work.app) as address:
        with socket.create_connection(address, timeout=DEADLINE) as client:
            ask_as_agent(client, "test_write", {"workspace": K, "request_id": RID})
            assert work.inside.acquire(timeout=DEADLINE)
        with socket.create_connection(address, timeout=DEADLINE) as other:  # a later one is told: the close is known
            ask_as_agent(other, "test_read", {"workspace": K})
            assert work.inside.acquire(timeout=DEADLINE)
        assert wait_until(lambda: work.read_ended == ["left"])
        assert work.written == []
        work.go.set()
        assert wait_until(lambda: work.written == [1])


def test_S2520_an_AI_app_that_waits_is_never_taken_for_one_that_left(tmp_path: Path) -> None:
    """Must not pass: a slow answer, with nothing said on the connection, read as a client that left."""
    work = Work(tmp_path)
    with served(work.app) as address, socket.create_connection(address, timeout=DEADLINE) as client:
        ask_as_agent(client, "test_read", {"workspace": K})
        assert work.inside.acquire(timeout=DEADLINE)
        assert not wait_until(lambda: bool(work.read_ended), 1.0)
        work.go.set()
        assert wait_until(lambda: work.read_ended == ["let go"])
