"""One child process for a recipe's SQL (`app.mirror.apart`; S2514 fix round 2, the owner's choice of 2026-12-30: "In
a separate process that Finzytrack can end"): it is ended whatever SQLite is doing, at its time, when its workspace
closes and when the app quits, and it never outlives the sidecar. What each side says over the pipe is
`test_prepare_apart.py`'s and `test_run_apart.py`'s."""

# ruff: noqa: S608 (fixed texts, joined here)

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import get_args

import pytest

from app.mirror import apart
from app.mirror.apart import Apart, ChildFailure, SqlChildren, Work
from app.mirror.prepare_apart import PrepareBudget, prepare_apart
from app.mirror.query import UserSql
from app.mirror.run_apart import NoAnswer
from app.mirror.schema_only import Unchecked
from app.platform.observability.events import SQL_CHILD_FAILED
from tests.api.support import RecordingLog
from tests.mirror.apart_support import (
    ONE_STEP,
    SOON,
    boot,
    failures,
    gone,
    in_thread,
    record_children,
    run_one,
    wait_until,
)
from tests.mirror.support import make_mirror

pytestmark = [pytest.mark.inv("INV-09"), pytest.mark.inv("INV-10")]

BACKEND = Path(__file__).resolve().parents[2]
SLOW_PREPARE = (
    "WITH a0 AS NOT MATERIALIZED (SELECT 1 x)"
    + "".join(f", a{i} AS NOT MATERIALIZED (SELECT q.x FROM a{i - 1} q, a{i - 1} r)" for i in range(1, 20))
    + " SELECT x FROM a19"
)
"""A chain of CTEs SQLite inlines exponentially: within a 1 GiB heap, seconds of preparing (S1069: 13.5 s on a fast
Mac, then a `Mistake`). Four more links fill the heap instead, in under a second there."""
ENDS_AT_ONCE = 5.0
"""How long a child may take to end once its sidecar is killed: it ends in mid-statement, never after it."""
LARGE = PrepareBudget(statement_s=600, check_s=600, heap_bytes=1 << 30)


@pytest.fixture
def mirror(tmp_path: Path) -> Path:
    return make_mirror(tmp_path / "m.db")


def test_a_step_that_never_ends_is_ended_at_its_time(mirror: Path) -> None:
    """RT2-H1: the statement is one row and never reaches SQLite's own look at the clock."""
    started = time.monotonic()
    assert run_one(mirror, ONE_STEP, timeout_s=1.0) == NoAnswer("timeout")
    assert time.monotonic() - started < SOON


@pytest.mark.parametrize("how", ["the workspace closes", "the app quits"])
@pytest.mark.parametrize("what", ["running", "preparing"])
def test_a_child_is_ended_when_the_workspace_closes_or_the_app_quits(
    mirror: Path, monkeypatch: pytest.MonkeyPatch, how: str, what: str
) -> None:
    started = record_children(monkeypatch)
    log = RecordingLog()
    closed = threading.Event()
    children = SqlChildren(log=log)
    view = children.until(closed.is_set)

    def work() -> object:
        if what == "running":
            return run_one(mirror, ONE_STEP, view)
        return prepare_apart([(UserSql(SLOW_PREPARE), ())] * 3, view, LARGE)

    thread, got = in_thread(work)
    assert wait_until(lambda: len(started) == 1)
    thread.join(1)  # it is at work
    assert thread.is_alive()
    (closed.set if how == "the workspace closes" else children.close)()
    thread.join(SOON)
    assert got == [NoAnswer("stopped") if what == "running" else [Unchecked("not_checked")] * 3]
    assert [p.returncode is not None for p in started] == [True]  # and no other was started for the rest
    assert failures(log) == []  # we ended it: no failure of its own


def test_a_closed_workspace_stops_its_own_calls_alone() -> None:
    children = SqlChildren()
    assert children.until(lambda: True).stopped()
    assert not children.stopped()
    assert not children.until(lambda: False).stopped()


def test_nothing_starts_once_the_app_quits(mirror: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    children = SqlChildren()
    children.close()
    assert not children.take(60)  # at once
    started = record_children(monkeypatch)
    assert prepare_apart([(UserSql("SELECT 1"), ())], children) == [Unchecked("not_checked")]
    assert run_one(mirror, "SELECT 1", children) == NoAnswer("stopped")
    assert started == []


def test_a_check_waiting_for_a_place_stops_with_its_workspace() -> None:
    children = SqlChildren(limit=1)
    assert children.take(0)
    closed = threading.Event()
    thread, got = in_thread(lambda: children.until(closed.is_set).take(600))
    thread.join(0.2)
    assert thread.is_alive()
    closed.set()
    thread.join(SOON)
    assert got == [False]


def test_a_child_that_never_says_it_is_ready_is_ended(mirror: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    boot(monkeypatch, "import time; time.sleep(600)")
    started = time.monotonic()
    assert run_one(mirror, "SELECT 1", until=time.monotonic() + 1) == NoAnswer("timeout")
    assert time.monotonic() - started < SOON


def test_a_child_no_job_would_hold_is_not_used(mirror: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows may refuse the Job Object that ends the child with us (`windows_job.EngineJob.around`)."""

    def refuses(_: object) -> None:
        raise OSError

    monkeypatch.setattr(apart, "_job_of", refuses)
    started = record_children(monkeypatch)
    log = RecordingLog()
    assert run_one(mirror, "SELECT 1", SqlChildren(log=log)) == NoAnswer("failed")
    assert [p.returncode is not None for p in started] == [True]
    assert failures(log) == [("run", "start_failed")]


def test_a_childs_job_is_ended_with_it_and_then_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    """On Windows a development child is a launcher, whose own child is the interpreter: the job ends both."""
    calls: list[str] = []

    class Job:
        def terminate(self) -> None:
            calls.append("terminate")

        def close(self) -> None:
            calls.append("close")

    def job_of(_: object) -> Job:
        return Job()

    monkeypatch.setattr(apart, "_job_of", job_of)
    child = Apart.start("prepare", [str(1 << 24)], SqlChildren(), time.monotonic)
    assert child is not None
    child.limit(time.monotonic())
    assert wait_until(lambda: child.why == "timeout")
    assert wait_until(lambda: calls == ["terminate"])
    child.stop()
    assert calls == ["terminate", "terminate", "close"]


def test_the_logged_failures_are_the_events_values() -> None:
    work, outcome = SQL_CHILD_FAILED.fields
    assert (work.name, work.values) == ("work", frozenset(get_args(Work.__value__)))
    assert (outcome.name, outcome.values) == ("outcome", frozenset(get_args(ChildFailure.__value__)))


SIDECAR = """
import subprocess, sys, time
from pathlib import Path
from app.mirror import apart
from app.mirror.apart import SqlChildren
from app.mirror.prepare_apart import PrepareBudget, prepare_apart
from app.mirror.query import UserSql
from tests.mirror.apart_support import run_one
real = subprocess.Popen
def told(*args, **kwargs):
    proc = real(*args, **kwargs)
    print(proc.pid, flush=True)
    return proc
apart.subprocess.Popen = told
if sys.argv[1] == "running":
    run_one(Path(sys.argv[2]), sys.argv[3])
else:
    prepare_apart([(UserSql(sys.argv[3]), ())], None, PrepareBudget(600, 600, 1 << 30))
"""


@pytest.mark.needs_process_control
@pytest.mark.parametrize("what", ["running", "preparing"])
def test_no_child_outlives_a_sidecar_that_was_killed(mirror: Path, what: str) -> None:
    """The sidecar runs nothing of its own when it is killed: the child's input ends, and it ends in mid-statement."""
    sql = ONE_STEP if what == "running" else SLOW_PREPARE
    sidecar = subprocess.Popen(  # noqa: S603 (this interpreter and a fixed script)
        [sys.executable, "-c", SIDECAR, what, str(mirror), sql], stdout=subprocess.PIPE, cwd=BACKEND
    )
    try:
        assert sidecar.stdout is not None
        child = int(sidecar.stdout.readline())
        ended = gone(child)
        with pytest.raises(subprocess.TimeoutExpired):  # it is at work
            sidecar.wait(1.5)
        assert not ended()
        sidecar.kill()
        sidecar.wait()
        # S1069 verifier V1: well below SLOW_PREPARE's own 13.5 s (S1069, a fast Mac), so a child that finished its
        # statement before it ended is red, not only one that never ends
        outlived = not wait_until(ended, ENDS_AT_ONCE)
        if outlived and sys.platform != "win32":
            os.kill(child, signal.SIGKILL)  # ours: never left running when the test fails
        assert not outlived
    finally:
        sidecar.kill()
        sidecar.wait()
        if sidecar.stdout is not None:
            sidecar.stdout.close()
