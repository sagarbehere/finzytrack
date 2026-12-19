"""`tests.served_loop` (S1001 round 1, F2): a call's leftover tasks run to their end, and nothing they do is silent."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Coroutine
from typing import Any

from tests import served_loop
from tests.served_loop import TAIL_NAME, drain, run_as_served

held: set[asyncio.Future[None]] = set()


def tails_alive() -> list[threading.Thread]:
    return [t for t in threading.enumerate() if t.name == TAIL_NAME]


class LeftoverFailedError(RuntimeError):
    pass


async def leaves(make: Coroutine[Any, Any, None]) -> str:
    """Leave `make` running, as the route leaves a key's use write: held, never awaited."""
    task = asyncio.ensure_future(make)
    held.add(task)
    task.add_done_callback(held.discard)
    return "answer"


def test_a_task_left_running_when_the_call_returns_runs_to_its_end() -> None:
    started = threading.Event()
    done = threading.Event()

    async def later() -> None:
        while not started.is_set():  # still waiting when the call has returned
            await asyncio.sleep(0.01)
        done.set()

    assert run_as_served(leaves(later())) == "answer"
    assert not done.is_set()
    started.set()
    assert drain() == []
    assert done.is_set()
    assert tails_alive() == []


def test_a_call_that_leaves_nothing_starts_no_tail_and_closes_its_loop() -> None:
    loops: list[asyncio.AbstractEventLoop] = []

    async def main() -> str:
        loops.append(asyncio.get_running_loop())
        return "answer"

    assert run_as_served(main()) == "answer"
    assert loops[0].is_closed()
    assert served_loop._tails == []  # pyright: ignore[reportPrivateUsage]  # nothing for drain to wait on
    assert drain() == []


def test_an_exception_a_leftover_task_raised_is_reported() -> None:
    async def boom() -> None:
        await asyncio.sleep(0.01)
        raise LeftoverFailedError

    run_as_served(leaves(boom()))
    problems = drain()
    assert len(problems) == 1
    assert "raised LeftoverFailedError()" in problems[0]
    assert drain() == []  # reported once, then forgotten


def test_a_leftover_task_that_never_ends_is_reported_at_the_bound_and_cancelled() -> None:
    async def forever() -> None:
        await asyncio.Event().wait()

    run_as_served(leaves(forever()))
    problems = drain(bound=0.2)
    assert len(problems) == 1
    assert "still running after 0.2 s, cancelled" in problems[0]
    assert "forever" in problems[0]
    assert tails_alive() == []  # the cancel ended it and closed its loop
