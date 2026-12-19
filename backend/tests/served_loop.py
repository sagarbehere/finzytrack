"""A test's call to the app, run on a loop that ends as the served app's loop does not (S1001).

`asyncio.run` cancels every task still pending when its coroutine returns. The served app's loop runs on after an
answer, so a task the app schedules and does not wait for (a key's use write, `app.api.mcp_route`; a run whose client
left) reaches its worker thread whenever the machine lets it. `run_as_served` gives a test the same: what the app left
running when the call returned runs on to its end on a daemon thread (`call-tail`), which then closes the loop.

Nothing done there is silent (S1001 round 1, F2): an exception a leftover task raised is recorded, and `drain` waits,
up to a bound, for every tail started so far and answers what went wrong: each such exception, and each tail still
running at the bound (its tasks are then cancelled and its loop closed, so it never outlives the report). The
backend's `tests/conftest.py` drains after every test and fails the test that left a problem, so a tail's write never
lands after its test has ended. A test that expects a leftover task to fail calls `drain` itself and asserts on it.

Stated limit: a leftover task blocked inside a worker thread (not on the loop) cannot be cancelled; its tail is
reported, and the daemon thread is left to the process's end.
"""

from __future__ import annotations

import asyncio
import contextlib
import threading
import time
from collections.abc import Coroutine
from dataclasses import dataclass, field
from typing import Any

TAIL_BOUND = 30.0  # seconds a test's leftover tasks may run after it: a hang bound, never a time budget
TAIL_NAME = "call-tail"


@dataclass
class _Tail:
    loop: asyncio.AbstractEventLoop
    thread: threading.Thread | None = None
    failures: list[str] = field(default_factory=list[str])


_tails: list[_Tail] = []
_tails_lock = threading.Lock()


def run_as_served[T](main: Coroutine[Any, Any, T]) -> T:
    """`main`'s result, run on a new loop that, unlike `asyncio.run`, never cancels what the app left running when
    `main` ended: such tasks run to their end on a daemon thread, which then closes the loop; with none left, the loop
    is closed here."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(main)
    finally:
        if asyncio.all_tasks(loop):
            tail = _Tail(loop)
            tail.thread = threading.Thread(target=_run_out, args=(tail,), name=TAIL_NAME, daemon=True)
            with _tails_lock:
                _tails.append(tail)
            tail.thread.start()
        else:
            _close(loop)


def drain(bound: float = TAIL_BOUND) -> list[str]:
    """Wait up to `bound` seconds in all for every tail started so far, forget them, and answer what went wrong:
    each exception a leftover task raised, and each tail still running at the bound (then cancelled)."""
    with _tails_lock:
        tails = list(_tails)
        _tails.clear()
    problems: list[str] = []
    deadline = time.monotonic() + bound
    for tail in tails:
        assert tail.thread is not None
        tail.thread.join(max(0.0, deadline - time.monotonic()))
        if tail.thread.is_alive():
            names = sorted(repr(t.get_coro()) for t in _pending(tail.loop))
            problems.append(f"a task the app left was still running after {bound:g} s, cancelled: {names}")
            _cancel_all(tail.loop)
            tail.thread.join(5.0)
        problems.extend(tail.failures)
    return problems


def _run_out(tail: _Tail) -> None:
    """Run the loop until no task is left (one may start another), recording each task's exception, then close it."""
    loop = tail.loop
    while left := asyncio.all_tasks(loop):
        loop.run_until_complete(asyncio.gather(*left, return_exceptions=True))
        for task in left:
            if not task.cancelled() and (error := task.exception()) is not None:
                tail.failures.append(f"a task the app left raised {error!r} ({task.get_coro()!r})")
    _close(loop)


def _pending(loop: asyncio.AbstractEventLoop) -> set[asyncio.Task[Any]]:
    try:
        return asyncio.all_tasks(loop)
    except RuntimeError:  # the set changed under us on the tail's thread: try once more
        return asyncio.all_tasks(loop)


def _cancel_all(loop: asyncio.AbstractEventLoop) -> None:
    def cancel() -> None:
        for task in asyncio.all_tasks(loop):
            task.cancel()

    with contextlib.suppress(RuntimeError):  # closed meanwhile: nothing left to cancel
        loop.call_soon_threadsafe(cancel)


def _close(loop: asyncio.AbstractEventLoop) -> None:
    try:
        loop.run_until_complete(loop.shutdown_asyncgens())
        loop.run_until_complete(loop.shutdown_default_executor())
    finally:
        loop.close()
