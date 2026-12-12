"""The kernel's answer book for a stage that keeps no answers of its own (`app.workspaces.answers`; shared-layer §2.8,
B-J13; S0307 fix round 1, F9: owner, 2026-12-12, "Add request_id (Recommended)"; INV-10).

Spec: a repeated key answers the first call's result without running again, a repeat that comes while the first runs
waits for its result, a call that failed leaves no answer (its retry runs), and the book holds at most `MAX_ANSWERS`
answers, the oldest going first.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

import pytest

from app.workspaces import answers
from app.workspaces.answers import StageAnswers

pytestmark = pytest.mark.inv("INV-10")


def test_a_repeat_answers_the_first_result_and_never_runs_again() -> None:
    async def scenario() -> tuple[list[int], int]:
        book = StageAnswers()
        runs: list[int] = []

        async def work() -> int:
            runs.append(1)
            return len(runs)

        first = await book.once(("ws", "k"), work)
        again = await book.once(("ws", "k"), work)
        assert again == first
        return runs, await book.once(("ws", "other"), work)

    runs, other = asyncio.run(scenario())
    assert (runs, other) == ([1, 1], 2)


def test_a_repeat_that_comes_while_the_first_runs_waits_for_its_result() -> None:
    async def scenario() -> list[int]:
        book = StageAnswers()
        gate = asyncio.Event()
        runs: list[int] = []

        async def work() -> int:
            runs.append(1)
            await gate.wait()
            return 7

        a = asyncio.ensure_future(book.once(("ws", "k"), work))
        await asyncio.sleep(0)
        b = asyncio.ensure_future(book.once(("ws", "k"), work))
        await asyncio.sleep(0)
        gate.set()
        assert await asyncio.gather(a, b) == [7, 7]
        return runs

    assert asyncio.run(scenario()) == [1]


def test_a_failed_call_leaves_no_answer_so_its_retry_runs() -> None:
    async def scenario() -> int:
        book = StageAnswers()
        tries: list[int] = []

        async def work() -> int:
            tries.append(1)
            if len(tries) == 1:
                raise RuntimeError
            return 2

        with pytest.raises(RuntimeError):
            await book.once(("ws", "k"), work)
        return await book.once(("ws", "k"), work)

    assert asyncio.run(scenario()) == 2


def test_the_book_is_bounded_and_the_oldest_answer_goes_first(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(answers, "MAX_ANSWERS", 3)

    async def scenario() -> list[str]:
        book = StageAnswers()
        runs: list[str] = []

        def work(key: str) -> Callable[[], Awaitable[str]]:
            async def run() -> str:
                runs.append(key)
                return key

            return run

        for key in ("a", "b", "c", "d"):
            await book.once(("ws", key), work(key))
        assert len(book) == 3
        await book.once(("ws", "d"), work("d"))  # kept
        await book.once(("ws", "a"), work("a"))  # gone: runs again
        return runs

    assert asyncio.run(scenario()) == ["a", "b", "c", "d", "a"]
