"""A run whose client left (B-core B.7, BC6b; T16, F6; S2517): the window drops the request it no longer wants, and the
run ends. Over HTTP, with the processes the runs start; `tests/workspaces/test_run_places.py` has the places' rules."""

from __future__ import annotations

import logging
import socket
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from app.mirror.apart import SqlChildren
from app.mirror.run_apart import RunSql
from app.ops.context import OpContext
from app.recipes import run_operation
from app.recipes.usecases import stage6
from app.workspaces.run_places import RunPlaces
from tests.api.served_support import DEADLINE, answer, ask, served
from tests.api.support import create_app
from tests.mirror.apart_support import ONE_STEP, SOON, in_thread, record_children, wait_until
from tests.recipes.run_support import K, Rig, board, card, sql

pytestmark = [
    pytest.mark.cap("CAP-DASH-RUN"),
    pytest.mark.cap("CAP-DASH-PARTIAL-RUN"),
    pytest.mark.op("dashboards.run"),
]

PATH = f"/api/w/{K}/ops/dashboards.run"
QUICK = board(card("a", sql("x", "SELECT 1 AS n")), card("b", sql("y", "SELECT 2 AS n")))
SLOW = board(*(card(f"c{i}", sql(f"s{i}", ONE_STEP)) for i in range(8)))
"""Eight single steps of SQLite of about ten seconds each: a run of it that ends within `SOON` was ended."""


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def patient(rig: Rig) -> None:
    """The short wait made long, for a slow machine: what is asked is that the run waits, not for how long."""
    rig.ws.runs._wait_s = SOON  # pyright: ignore[reportPrivateUsage]


def statuses(answered: dict[str, Any]) -> list[str]:
    return [one["status"] for one in answered["data"]["widgets"]]


def test_a_run_whose_client_left_ends_its_statement_and_is_no_fault(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Must not pass: a run left working after its client left; nor one that ends another client's run, or that the log
    calls a failure."""
    started = record_children(monkeypatch)
    with caplog.at_level(logging.INFO), served(create_app(lambda: rig.container)) as address:
        clients = [socket.create_connection(address, timeout=DEADLINE) for _ in range(2)]
        for client in clients:
            client.sendall(ask(PATH, {"document": SLOW}))
        assert wait_until(lambda: len(started) == 4)  # each run's check, then its own
        clients[0].close()
        assert wait_until(lambda: sum(one.returncode is not None for one in started) == 3)
        assert [one["status"] for one in rig.run(QUICK)["widgets"]] == ["ok", "ok"]
        assert sum(one.returncode is None for one in started) == 1  # the other client's goes on
        clients[1].close()
        assert wait_until(lambda: all(one.returncode is not None for one in started))
        assert wait_until(lambda: not rig.ws.runs._held)  # pyright: ignore[reportPrivateUsage]
    assert rig.container.log.lines == []
    assert [one for one in caplog.records if one.levelno >= logging.WARNING] == []


@pytest.mark.parametrize("first", ["the old one closes", "the new one asks"])
def test_a_window_that_drops_a_run_and_asks_again_at_once_is_answered(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, first: str
) -> None:
    """Must not pass: `RUN_BUSY` for the run the person wants now, because the one they dropped has not ended yet. The
    other place is another window's."""
    patient(rig)
    started = record_children(monkeypatch)
    with served(create_app(lambda: rig.container)) as address:
        old, other, new = (socket.create_connection(address, timeout=DEADLINE) for _ in range(3))
        with old, other, new:
            for client in (old, other):
                client.sendall(ask(PATH, {"document": SLOW}))
            assert wait_until(lambda: len(started) == 4)
            if first == "the old one closes":
                old.close()
                new.sendall(ask(PATH, {"document": QUICK}))
            else:
                asked = threading.Event()
                real = RunPlaces.held

                def held(places: RunPlaces, *args: Any) -> Any:
                    asked.set()
                    return real(places, *args)

                monkeypatch.setattr(RunPlaces, "held", held)
                new.sendall(ask(PATH, {"document": QUICK}))
                assert asked.wait(SOON)  # it is there, and nothing says yet that the old one's client goes
                old.close()
            assert statuses(answer(new)) == ["ok", "ok"]


def test_a_run_whose_client_left_is_waited_for_however_long_it_takes_to_end(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Must not pass: its place taken before it ended, or the new run refused while that place is on its way back."""
    started = record_children(monkeypatch)
    rig.ws.runs._wait_s = 0.0  # pyright: ignore[reportPrivateUsage]
    ends = threading.Event()
    real = RunSql.__exit__

    def slowly(self: RunSql, *args: Any) -> None:
        assert ends.wait(SOON)
        real(self, *args)

    monkeypatch.setattr(RunSql, "__exit__", slowly)
    with served(create_app(lambda: rig.container)) as address:
        old, other = (socket.create_connection(address, timeout=DEADLINE) for _ in range(2))
        with old, other:
            for client in (old, other):
                client.sendall(ask(PATH, {"document": SLOW}))
            assert wait_until(lambda: len(started) == 4)
            assert rig.refused(QUICK)[1]["code"] == "RUN_BUSY"  # two work, and nobody told them to stop
            old.close()
            held = rig.ws.runs._held  # pyright: ignore[reportPrivateUsage]
            assert wait_until(lambda: any(told() for told in held))
            new, got = in_thread(lambda: rig.run(QUICK))
            new.join(0.5)
            assert got == []
            ends.set()
            new.join(SOON)
            assert [one["status"] for one in got[0]["widgets"]] == ["ok", "ok"]


def test_the_wait_and_the_run_share_one_time_from_the_runs_arrival(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    """Must not pass: a wait with no end, or a run given a fresh 60 seconds after it waited."""
    until: list[float] = []
    real_held, real_run = RunPlaces.held, run_operation.run

    def held(places: RunPlaces, stopped: Any, deadline: float) -> Any:
        until.append(deadline)
        return real_held(places, stopped, deadline)

    def run(*args: Any) -> Any:
        until.append(args[8])
        return real_run(*args)

    monkeypatch.setattr(RunPlaces, "held", held)
    monkeypatch.setattr(run_operation, "run", run)
    before = time.monotonic()
    rig.run(QUICK)
    waits, runs = until
    assert waits == runs
    assert before + 60 <= waits <= time.monotonic() + 60


def test_quick_changes_leave_the_last_one_answered_and_nothing_at_work(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Next pressed quickly: each press drops the request before it, wherever that one is."""
    patient(rig)
    started = record_children(monkeypatch)
    with served(create_app(lambda: rig.container)) as address:
        for _ in range(12):
            with socket.create_connection(address, timeout=DEADLINE) as client:
                client.sendall(ask(PATH, {"document": SLOW}))
                threading.Event().wait(0.05)
        with socket.create_connection(address, timeout=DEADLINE) as last:
            last.sendall(ask(PATH, {"document": QUICK}))
            assert statuses(answer(last)) == ["ok", "ok"]
        assert wait_until(lambda: all(one.returncode is not None for one in started))


def test_a_card_run_during_the_dashboards_leaves_the_other_cards_delivered(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Must not pass (joint read M1): a run of one card ends the dashboard's."""
    inside, go = threading.Semaphore(0), threading.Event()
    real = RunSql.query

    def waits(self: RunSql, *args: Any, **kwargs: Any) -> Any:
        inside.release()
        assert go.wait(SOON)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(RunSql, "query", waits)
    whole, got = in_thread(lambda: rig.run(QUICK))
    assert inside.acquire(timeout=SOON)
    part, some = in_thread(lambda: rig.run(QUICK, widgets=["a"]))
    assert inside.acquire(timeout=SOON)
    go.set()
    for one in (whole, part):
        one.join(SOON)
    assert [one["status"] for one in got[0]["widgets"]] == ["ok", "ok"]
    assert [one["id"] for one in some[0]["widgets"]] == ["a"]


@pytest.mark.parametrize("ends", ["the client leaves", "the workspace closes", "the app quits"])
@pytest.mark.parametrize("doc", [QUICK, "kept"], ids=["a document", "a file"])
def test_the_check_and_the_run_ask_one_stop(rig: Rig, monkeypatch: pytest.MonkeyPatch, doc: Any, ends: str) -> None:
    given: list[SqlChildren] = []
    left = threading.Event()
    real_check, real_run = stage6.prepare_apart, run_operation.run

    def check(statements: Any, children: SqlChildren) -> Any:
        given.append(children)
        return real_check(statements, children)

    def run(*args: Any) -> Any:
        given.extend(one for one in args if isinstance(one, SqlChildren))
        return real_run(*args)

    def gone(_: OpContext) -> bool:
        return left.is_set()

    monkeypatch.setattr(stage6, "prepare_apart", check)
    monkeypatch.setattr(run_operation, "run", run)
    monkeypatch.setattr(OpContext, "left", gone)
    rig.write({**QUICK, "id": "kept"})
    rig.run(doc)
    assert [one.stopped() for one in given] == [False, False]
    if ends == "the client leaves":
        left.set()
    elif ends == "the workspace closes":
        rig.container.containers.clear()
    else:
        rig.container.sql_children.close()
    assert [one.stopped() for one in given] == [True, True]


def test_a_check_cut_short_is_not_kept_for_the_next_run(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    """Must not pass: a stored dashboard's cards in error for ever because a client left during its check."""
    rig.write({**QUICK, "id": "kept"})

    def gone(_: OpContext) -> bool:
        return True

    with monkeypatch.context() as patched:
        patched.setattr(OpContext, "left", gone)
        assert rig.refused("kept")[1]["code"] == "MIRROR_UNAVAILABLE"
    assert [one["status"] for one in rig.run("kept")["widgets"]] == ["ok", "ok"]


def test_a_partial_run_of_a_document_not_saved_runs_what_a_saved_one_would(rig: Rig) -> None:
    doc = {**QUICK, "id": "draft", "steps": [sql("s", "SELECT 3 AS n")]}
    doc["widgets"] = [*doc["widgets"], card("c", {"id": "f", "kind": "fn", "fn": "firstRow", "inputs": ["s"]})]
    part = rig.run(doc, widgets=["c"])
    rig.write(doc)
    assert part == rig.run("draft", widgets=["c"])
    assert [one["frame"]["rows"] for one in part["widgets"]] == [[["3"]]]
