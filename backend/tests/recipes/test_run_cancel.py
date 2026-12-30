"""A run that a newer one supersedes, and one whose client left (B-core B.7, BC6b; B-boards B.8 item 23; T16, F6;
S2517): over HTTP, with the processes the runs start. The rule itself is `tests/workspaces/test_run_places.py`'s."""

from __future__ import annotations

import json
import socket
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from app.mirror.apart import SqlChildren
from app.mirror.run_apart import RunSql
from app.ops.context import OpContext
from app.recipes import run_operation
from app.recipes.run_operation import RunInput
from app.recipes.usecases import stage6
from app.recipes.usecases.run import RunLimits
from app.workspaces.run_places import Place, Shows
from tests.api.served_support import DEADLINE, ask, served
from tests.api.support import create_app
from tests.mirror.apart_support import ONE_STEP, SOON, in_thread, record_children, wait_until
from tests.recipes.run_support import K, Rig, board, card, sql

pytestmark = [
    pytest.mark.cap("CAP-DASH-RUN"),
    pytest.mark.cap("CAP-DASH-PARTIAL-RUN"),
    pytest.mark.op("dashboards.run"),
]

QUICK = board(card("a", sql("x", "SELECT 1 AS n")), card("b", sql("y", "SELECT 2 AS n")))
SLOW = board(*(card(f"c{i}", sql(f"s{i}", ONE_STEP)) for i in range(8)))
"""Eight single steps of SQLite of about ten seconds each: a run of it that ends within `SOON` was ended."""


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def view(run: int, name: str = "v") -> dict[str, Any]:
    return {"id": name, "run": run}


def at_work(started: list[subprocess.Popen[bytes]], n: int = 2) -> None:
    """The run's own process has started (after the check's) and is busy with its statement."""
    assert wait_until(lambda: len(started) >= n)
    assert started[n - 1].poll() is None


@pytest.mark.error_code("RUN_CANCELLED")
def test_a_newer_run_ends_the_statement_of_the_one_it_covers(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    started = record_children(monkeypatch)
    old, got = in_thread(lambda: rig.refused(SLOW, view=view(1)))
    at_work(started)
    new = rig.run(QUICK, view=view(2))
    assert [one["frame"]["rows"] for one in new["widgets"]] == [[["1"]], [["2"]]]  # its own figures, all of them
    old.join(SOON)
    ((status, error),) = got
    assert (status, error["code"], error["retryable"], "data" in error) == (409, "RUN_CANCELLED", False, False)
    assert [one.returncode is not None for one in started] == [True] * len(started)


def test_a_card_run_during_the_dashboards_leaves_the_other_cards_delivered(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Must not pass (joint read M1): a run of one card cancels the dashboard's."""
    inside, go = held_queries(monkeypatch)
    whole, got = in_thread(lambda: rig.run(QUICK, view=view(1)))
    assert inside.acquire(timeout=SOON)
    part, some = in_thread(lambda: rig.run(QUICK, widgets=["a"], view=view(2)))
    assert inside.acquire(timeout=SOON)
    go.set()
    for one in (whole, part):
        one.join(SOON)
    assert [one["status"] for one in got[0]["widgets"]] == ["ok", "ok"]
    assert [one["id"] for one in some[0]["widgets"]] == ["a"]


def held_queries(monkeypatch: pytest.MonkeyPatch) -> tuple[threading.Semaphore, threading.Event]:
    """Every statement of a run waits until it is let go; whoever asks is told as it arrives."""
    inside, go = threading.Semaphore(0), threading.Event()
    real = RunSql.query

    def waits(self: RunSql, *args: Any, **kwargs: Any) -> Any:
        inside.release()
        assert go.wait(SOON)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(RunSql, "query", waits)
    return inside, go


def test_the_newest_waits_for_a_run_that_still_stops_and_another_is_busy(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Must not pass: a third run beside two that work, or the newest one refused for the run it replaced."""
    inside, go = held_queries(monkeypatch)
    first, got1 = in_thread(lambda: rig.refused(QUICK, view=view(1)))
    other, got2 = in_thread(lambda: rig.run(QUICK, view=view(1, "w")))
    assert all(inside.acquire(timeout=SOON) for _ in range(2))
    second, got3 = in_thread(lambda: rig.refused(QUICK, view=view(2)))
    assert wait_until(lambda: len(rig.ws.runs.waiting) == 1)
    assert rig.refused(QUICK, view=view(1, "x"))[1]["code"] == "RUN_BUSY"
    assert rig.refused(QUICK)[1]["code"] == "RUN_BUSY"
    third, got4 = in_thread(lambda: rig.run(QUICK, view=view(3)))
    second.join(SOON)
    assert got3[0][1]["code"] == "RUN_CANCELLED"  # it never started
    assert not inside.acquire(blocking=False)
    go.set()
    for one in (first, other, third):
        one.join(SOON)
    assert got1[0][1]["code"] == "RUN_CANCELLED"
    assert [[one["status"] for one in got[0]["widgets"]] for got in (got2, got4)] == [["ok", "ok"]] * 2


@pytest.mark.parametrize("how", ["closes", "quits"])
def test_a_run_that_waits_ends_with_the_workspace_and_the_app(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    started = record_children(monkeypatch)
    slow_to_end = threading.Event()  # the older run is told to stop, and has not yet
    real = RunSql.__exit__

    def held(self: RunSql, *args: Any) -> None:
        assert slow_to_end.wait(SOON)
        real(self, *args)

    monkeypatch.setattr(RunSql, "__exit__", held)
    olds = [in_thread(lambda name=name: rig.refused(SLOW, view=view(1, name))) for name in "vw"]
    assert wait_until(lambda: len(started) == 4)
    waits, got = in_thread(lambda: rig.refused(QUICK, view=view(2)))
    assert wait_until(lambda: len(rig.ws.runs.waiting) == 1)
    if how == "closes":
        rig.container.containers.clear()
        waits.join(SOON)  # it does not wait for the older one
        assert got
    else:
        rig.container.sql_children.close()
    slow_to_end.set()
    for thread in (waits, *(thread for thread, _ in olds)):
        thread.join(SOON)
    assert got[0][1]["code"] == "MIRROR_UNAVAILABLE"
    assert all(one.returncode is not None for one in started)


def test_a_run_whose_time_passes_while_it_waits_says_so(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    inside, go = held_queries(monkeypatch)
    olds = [
        in_thread(lambda name=name: rig.post("dashboards.run", {"document": QUICK, "view": view(1, name)}))
        for name in "vw"
    ]
    assert all(inside.acquire(timeout=SOON) for _ in olds)
    monkeypatch.setattr(run_operation, "RunLimits", lambda: RunLimits(run_s=0.0))
    assert rig.refused(QUICK, view=view(2))[1]["code"] == "RUN_DEADLINE"
    go.set()
    for thread, _ in olds:
        thread.join(SOON)


def test_what_a_run_shows_is_what_its_caller_said() -> None:
    def shown(**given: Any) -> Shows | None:
        return run_operation._shows(RunInput(**given))  # pyright: ignore[reportPrivateUsage]

    at = {"view": {"id": "v", "run": 3}}
    assert shown(id="board") is None
    assert shown(id="board", **at) == Shows("v", "board", 3, None, figures=True)
    assert shown(document=QUICK, widgets=["a", "a"], **at) == Shows("v", None, 3, frozenset({"a"}), figures=True)
    assert shown(document=QUICK, check_only=True, **at) == Shows("v", None, 3, None, figures=False)


def superseded_in(monkeypatch: pytest.MonkeyPatch, rig: Rig, where: str, before: bool) -> None:
    """The run at `run_operation`'s function `where` is superseded, before it or after it."""
    real: Callable[..., Any] = getattr(run_operation, where)

    def then(*args: Any, **kwargs: Any) -> Any:
        def mark() -> None:
            (place,) = rig.ws.runs._held  # pyright: ignore[reportPrivateUsage]
            place.superseded = True

        if before:
            mark()
        out = real(*args, **kwargs)
        mark()
        return out

    monkeypatch.setattr(run_operation, where, then)


@pytest.mark.parametrize("before", [True, False])
@pytest.mark.parametrize("where", ["_checked", "run", "_output"])
@pytest.mark.parametrize("kind", ["document", "stored", "wrong", "unknown", "check_only"])
def test_a_superseded_run_says_so_wherever_it_was(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, kind: str, where: str, before: bool
) -> None:
    """Must not pass: `empty`, a card's error, `RECIPE_INVALID` from a check cut short, or figures of a run nobody
    wants."""
    rig.write({**QUICK, "id": "kept"})
    doc: Any = {"stored": "kept", "unknown": "nope", "wrong": {**QUICK, "period": {"year": "nope"}}}.get(kind, QUICK)
    superseded_in(monkeypatch, rig, where, before)
    status, error = rig.refused(doc, view=view(1), check_only=kind == "check_only")
    reached = where == "_checked" and (before or kind != "unknown")
    if kind == "unknown" and not reached:
        assert (status, error["code"]) == (404, "DASHBOARD_UNKNOWN")  # it ended before anything superseded it
    elif kind == "wrong" and where != "_checked" and not (where == "run" and before):
        assert (status, error["code"]) == (422, "RECIPE_INVALID")
    else:
        assert (status, error["code"]) == (409, "RUN_CANCELLED")


@pytest.mark.parametrize("ends", ["a newer run", "the client leaves", "the workspace closes", "the app quits"])
@pytest.mark.parametrize("doc", [QUICK, "kept"], ids=["a document", "a file"])
def test_the_check_and_the_run_ask_one_stop(rig: Rig, monkeypatch: pytest.MonkeyPatch, doc: Any, ends: str) -> None:
    given: list[SqlChildren] = []
    places: list[Place] = []
    left = threading.Event()
    real_check, real_run, real_all = stage6.prepare_apart, run_operation.run, run_operation._run  # pyright: ignore[reportPrivateUsage]

    def check(statements: Any, children: SqlChildren) -> Any:
        given.append(children)
        return real_check(statements, children)

    def run(*args: Any) -> Any:
        given.extend(one for one in args if isinstance(one, SqlChildren))
        return real_run(*args)

    def whole(*args: Any) -> Any:
        places.extend(one for one in args if isinstance(one, Place))
        return real_all(*args)

    monkeypatch.setattr(stage6, "prepare_apart", check)
    monkeypatch.setattr(run_operation, "run", run)
    monkeypatch.setattr(run_operation, "_run", whole)

    def gone(_: OpContext) -> bool:
        return left.is_set()

    monkeypatch.setattr(OpContext, "left", gone)
    rig.write({**QUICK, "id": "kept"})
    rig.run(doc, view=view(1))
    assert [one.stopped() for one in given] == [False, False]
    if ends == "a newer run":
        places[0].superseded = True
    elif ends == "the client leaves":
        left.set()
    elif ends == "the workspace closes":
        rig.container.containers.clear()
    else:
        rig.container.sql_children.close()
    assert [one.stopped() for one in given] == [True, True]


def test_a_check_cut_short_is_not_kept_for_the_next_run(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    """Must not pass: a stored dashboard's cards in error for ever because one run of it was superseded."""
    rig.write({**QUICK, "id": "kept"})
    with monkeypatch.context() as patched:
        superseded_in(patched, rig, "_checked", before=True)
        assert rig.refused("kept", view=view(1))[1]["code"] == "RUN_CANCELLED"
    assert [one["status"] for one in rig.run("kept", view=view(2))["widgets"]] == ["ok", "ok"]


def test_a_partial_run_of_a_document_not_saved_runs_what_a_saved_one_would(rig: Rig) -> None:
    doc = {**QUICK, "id": "draft", "steps": [sql("s", "SELECT 3 AS n")]}
    doc["widgets"] = [*doc["widgets"], card("c", {"id": "f", "kind": "fn", "fn": "firstRow", "inputs": ["s"]})]
    part = rig.run(doc, widgets=["c"], view=view(1))
    rig.write(doc)
    assert part == rig.run("draft", widgets=["c"], view=view(1))
    assert [one["frame"]["rows"] for one in part["widgets"]] == [[["3"]]]


@pytest.mark.parametrize(
    "given",
    [{}, {"id": "v"}, {"run": 1}, {"id": "", "run": 1}, {"id": "v" * 65, "run": 1}, {"id": "v", "run": -1}]
    + [{"id": "v", "run": n} for n in (2**63, 1.5, "1", True)]
    + [{"id": "v", "run": 1, "more": 1}],
)
def test_a_view_is_bounded_and_whole(rig: Rig, given: dict[str, Any]) -> None:
    assert rig.refused(QUICK, view=given)[1]["code"] == "VALIDATION_FAILED"


def test_a_run_whose_client_left_ends_its_statement_and_gives_its_place(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Must not pass: a run left working after its client left. A real server: the page closes its connection."""
    started = record_children(monkeypatch)
    path = f"/api/w/{K}/ops/dashboards.run"
    with served(create_app(lambda: rig.container)) as address:
        clients = [socket.create_connection(address, timeout=DEADLINE) for _ in range(2)]
        for n, client in enumerate(clients):
            client.sendall(ask(path, {"document": SLOW, "view": view(1, f"v{n}")}))
        assert wait_until(lambda: len(started) == 4)  # each run's check, then its own
        clients[0].close()
        assert wait_until(lambda: sum(one.returncode is not None for one in started) == 3)  # not the other's
        fresh = rig.run(QUICK)  # the page opened again: it says nothing of the old view, and has a place
        assert [one["status"] for one in fresh["widgets"]] == ["ok", "ok"]
        assert sum(one.returncode is None for one in started) == 1
        clients[1].close()
        assert wait_until(lambda: all(one.returncode is not None for one in started))


def test_a_superseded_run_is_no_failure_and_logs_no_text(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    started = record_children(monkeypatch)
    old, _ = in_thread(lambda: rig.refused(SLOW, view=view(1, "viewname")))
    at_work(started)
    rig.run(QUICK, view=view(2, "viewname"))
    old.join(SOON)
    lines = json.dumps([[str(event), {k: str(v) for k, v in more.items()}] for event, more in rig.container.log.lines])
    assert "viewname" not in lines
    assert "sql_child_failed" not in lines
