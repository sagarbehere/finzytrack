"""The session queues (`app.workspaces.queues`; A-import B.2 "Concurrency", T7, JB-3; INV-10; S0307).

Spec: calls on one session run one at a time in arrival order; a waiting call holds no worker thread; calls on other
sessions run side by side; a call whose caller leaves still runs to its end; an entry is evicted when its session has
no queued call; keys are taken in sorted order, so two calls naming the same two keys never wait on each other. One
map serves every open of every workspace (S0307 fix round 1, RT-2: one writer per session across a switch away and
back): a call of a new open waits for the old open's call on the same session, and a queued call of an open that has
ended is refused when its turn comes, applying nothing.
"""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path

import pytest

from app.workspaces.queues import SessionQueues, creation_key, session_key

pytestmark = pytest.mark.inv("INV-10")


def test_calls_on_one_session_run_one_at_a_time_in_arrival_order() -> None:
    async def scenario() -> list[str]:
        q = SessionQueues()
        log: list[str] = []
        gate = asyncio.Event()

        async def work(name: str) -> str:
            log.append(f"start {name}")
            if name == "a":
                await gate.wait()
            log.append(f"end {name}")
            return name

        first = asyncio.ensure_future(q.run(["s"], lambda: work("a")))
        await asyncio.sleep(0)
        rest = [asyncio.ensure_future(q.run(["s"], lambda n=n: work(n))) for n in ("b", "c")]
        await asyncio.sleep(0.01)
        assert log == ["start a"]  # b and c wait their turn
        assert q.keys() == frozenset({"s"})
        gate.set()
        assert await asyncio.gather(first, *rest) == ["a", "b", "c"]
        assert q.keys() == frozenset()  # evicted: no call queued
        return log

    log = asyncio.run(scenario())
    assert log == ["start a", "end a", "start b", "end b", "start c", "end c"]


def test_a_waiting_call_holds_no_thread() -> None:
    """A burst of 50 calls on one session waits on the event loop: only the running one is on a thread."""

    async def scenario() -> int:
        q = SessionQueues()
        release = threading.Event()
        peak = {"threads": 0, "now": 0}
        lock = threading.Lock()

        def blocking() -> None:
            with lock:
                peak["now"] += 1
                peak["threads"] = max(peak["threads"], peak["now"])
            release.wait(5)
            with lock:
                peak["now"] -= 1

        calls = [asyncio.ensure_future(q.run(["s"], lambda: asyncio.to_thread(blocking))) for _ in range(50)]
        await asyncio.sleep(0.05)
        release.set()
        await asyncio.gather(*calls)
        return peak["threads"]

    assert asyncio.run(scenario()) == 1


def test_calls_on_other_sessions_run_side_by_side() -> None:
    async def scenario() -> None:
        q = SessionQueues()
        both = asyncio.Barrier(2)

        async def work() -> None:
            await asyncio.wait_for(both.wait(), 2)

        await asyncio.gather(q.run(["s1"], work), q.run(["s2"], work))

    asyncio.run(scenario())


def test_a_call_whose_caller_leaves_runs_to_its_end_and_frees_its_entry() -> None:
    async def scenario() -> list[str]:
        q = SessionQueues()
        log: list[str] = []
        gate = asyncio.Event()

        async def first() -> None:
            await gate.wait()
            log.append("first applied")

        async def second() -> None:
            log.append("queued call applied")

        a = asyncio.ensure_future(q.run(["s"], first))
        await asyncio.sleep(0)
        b = asyncio.ensure_future(q.run(["s"], second))
        await asyncio.sleep(0)
        b.cancel()  # its caller leaves while it waits
        a.cancel()  # and this one while it runs
        gate.set()
        for _ in range(20):
            await asyncio.sleep(0)
        assert q.keys() == frozenset()
        return log

    assert asyncio.run(scenario()) == ["first applied", "queued call applied"]


def test_two_calls_naming_the_same_keys_in_another_order_do_not_wait_on_each_other() -> None:
    """F10(e): both keys are held by a third call first, so each of the two waits on its first key; unsorted, one would
    hold `b` and wait for `a` while the other holds `a` and waits for `b`."""

    async def scenario() -> None:
        q = SessionQueues()
        gate = asyncio.Event()

        async def hold() -> None:
            await gate.wait()

        async def work() -> None:
            await asyncio.sleep(0)

        holder = asyncio.ensure_future(q.run(["a", "b"], hold))
        await asyncio.sleep(0)
        x = asyncio.ensure_future(q.run(["b", "a"], work))
        y = asyncio.ensure_future(q.run(["a", "b"], work))
        for _ in range(5):
            await asyncio.sleep(0)
        gate.set()
        await asyncio.wait_for(asyncio.gather(holder, x, y), 2)

    asyncio.run(scenario())


def test_a_failed_call_frees_its_turn() -> None:
    async def scenario() -> str:
        q = SessionQueues()

        async def boom() -> str:
            raise RuntimeError

        async def fine() -> str:
            return "ok"

        with pytest.raises(RuntimeError):
            await q.run(["s"], boom)
        out = await q.run(["s"], fine)
        assert q.keys() == frozenset()
        return out

    assert asyncio.run(scenario()) == "ok"


def test_keys_of_one_family_and_session_or_owner() -> None:
    sid = "0193a8f0-0000-7abc-8def-000000000001"
    assert session_key("import", sid) != session_key("reconcile", sid)
    assert creation_key("import", "window", None) != creation_key("import", "agent", "window")
    assert creation_key("import", "agent", "A") != creation_key("import", "agent", "B")


def test_every_open_of_a_workspace_shares_one_map_so_a_new_opens_call_waits_for_the_old_ones(tmp_path: Path) -> None:
    """RT-2: the map lives above the open's container (the slot's, as long as the app), its keys carrying the
    workspace's key: a switch away and back never lets two calls write one session."""
    from app.workspaces.containers import GenerationFloors, WorkspaceSlot
    from app.workspaces.open_record import OpenedLedger

    class Everyone:
        def registered(self, key: str) -> bool:
            return True

    slot = WorkspaceSlot(tmp_path / "cache", GenerationFloors(Everyone()))
    ledger = OpenedLedger("/L/main.beancount", "lin-a")
    slot.workspace_opened("000000000000000a", ledger)
    old = slot.workspace("000000000000000a")
    slot.workspace_closed()
    slot.workspace_opened("000000000000000a", ledger)
    new = slot.workspace("000000000000000a")
    slot.workspace_closed()
    slot.workspace_opened("000000000000000b", ledger)
    other = slot.workspace("000000000000000b")
    assert old is not None
    assert new is not None
    assert other is not None
    assert old is not new

    async def scenario() -> list[str]:
        log: list[str] = []
        gate = asyncio.Event()

        async def first() -> None:
            log.append("old open's call starts")
            await gate.wait()
            log.append("old open's call ends")

        async def second() -> None:
            log.append("new open's call")

        async def elsewhere() -> None:
            log.append("another workspace's call")

        a = asyncio.ensure_future(old.in_turn(["s"], first))
        await asyncio.sleep(0)
        b = asyncio.ensure_future(new.in_turn(["s"], second))
        await asyncio.wait_for(other.in_turn(["s"], elsewhere), 2)  # the same session name in another workspace
        for _ in range(5):
            await asyncio.sleep(0)
        gate.set()
        await asyncio.gather(a, b)
        return log

    assert asyncio.run(scenario()) == [
        "old open's call starts",
        "another workspace's call",
        "old open's call ends",
        "new open's call",
    ]
