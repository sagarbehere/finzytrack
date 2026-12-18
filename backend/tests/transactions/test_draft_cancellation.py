"""R2-T23's per-call table for the calls TS8 builds (A-transactions B.2.2 "Per call: what cancels it, and what stays";
S1012): `drafts.stage` and `drafts.discard` are "never [cancelled] once received (each call is applied whole or not at
all)"; what stays is the kept draft on disk. The table's other rows are tested by the slices that build their calls
(list, scope marks, totals: TS7, TS11; `transactions.get` and `propose_changes`: TS6; `suggest_categories`: TS35;
`documents.read`: TS26; `changes.apply`: S-W1b's apply tests).

Spec: a stage or discard whose caller leaves while it runs, or while it waits behind another call on the same draft,
still runs to its end and is applied whole; its repeat answers it. A call queued behind another whose workspace open
ended meanwhile (a switch away and back) is refused at its turn with nothing applied.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from anyio import to_thread

from app.domain.errors import DomainError
from app.main import REGISTRY
from app.ops.dispatcher import Dispatcher
from app.ops.op import Caller
from app.platform.sessions import SessionStore
from app.workspaces.containers import WorkspaceContainer
from tests.transactions.draft_support import DraftRig, step, uid
from tests.transactions.support import K

pytestmark = [
    pytest.mark.op("transactions.drafts.stage"),
    pytest.mark.op("transactions.drafts.discard"),
    pytest.mark.inv("INV-22"),
]

WINDOW = Caller("window")
DEADLINE_STEPS = 1000  # 10 ms each: at most 10 s, so a call that never starts or ends fails the test, never hangs it


@pytest.fixture
def rig(tmp_path: Path) -> DraftRig:
    return DraftRig(tmp_path)


def _blocking(monkeypatch: pytest.MonkeyPatch, method: str) -> tuple[threading.Event, threading.Event]:
    """`SessionStore.<method>` made to wait for `release` once it has `started` (the first call only)."""
    started, release = threading.Event(), threading.Event()
    real: Callable[..., Any] = getattr(SessionStore, method)

    def blocked(self: SessionStore, *args: Any, **kwargs: Any) -> Any:
        if not started.is_set():
            started.set()
            assert release.wait(10)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(SessionStore, method, blocked)
    return started, release


async def _until(done: Callable[[], bool]) -> None:
    for _ in range(DEADLINE_STEPS):
        if done():
            return
        await asyncio.sleep(0.01)
    pytest.fail("not done within the deadline")


def test_a_stage_whose_caller_leaves_while_it_runs_is_applied_whole(
    rig: DraftRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft_id = rig.staged(append=[step("a")])["draft_id"]
    started, release = _blocking(monkeypatch, "stage")
    dispatcher = Dispatcher(REGISTRY, rig.container, to_thread.run_sync, strict=True)
    payload = {"request_id": uid(), "draft_id": draft_id, "append": [step("b")]}

    async def scenario() -> Any:
        call = asyncio.ensure_future(dispatcher.call("transactions.drafts.stage", K, payload, WINDOW))
        await _until(started.is_set)
        call.cancel()  # the caller leaves
        release.set()
        await _until(lambda: rig.store.view(WINDOW.as_plan(), draft_id).revision == 2)  # type: ignore[union-attr]
        return (await dispatcher.call("transactions.drafts.stage", K, payload, WINDOW)).envelope.data.model_dump(
            mode="json"
        )

    repeated = asyncio.run(scenario())
    assert repeated["revision"] == 2
    assert [s["label"] for s in rig.draft()["draft"]["steps"]["items"]] == ["a", "b"]


def test_a_stage_whose_caller_leaves_while_it_waits_its_turn_is_applied_whole(
    rig: DraftRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft_id = rig.staged(append=[step("a")])["draft_id"]
    started, release = _blocking(monkeypatch, "stage")
    dispatcher = Dispatcher(REGISTRY, rig.container, to_thread.run_sync, strict=True)

    async def scenario() -> None:
        first = asyncio.ensure_future(
            dispatcher.call(
                "transactions.drafts.stage",
                K,
                {"request_id": uid(), "draft_id": draft_id, "append": [step("b")]},
                WINDOW,
            )
        )
        await _until(started.is_set)
        second = asyncio.ensure_future(
            dispatcher.call(
                "transactions.drafts.stage",
                K,
                {"request_id": uid(), "draft_id": draft_id, "append": [step("c")]},
                WINDOW,
            )
        )
        await asyncio.sleep(0.05)
        assert not second.done()  # it waits for the first call's turn
        second.cancel()  # its caller leaves while it waits
        release.set()
        await first
        await _until(lambda: rig.store.view(WINDOW.as_plan(), draft_id).revision == 3)  # type: ignore[union-attr]

    asyncio.run(scenario())
    assert [s["label"] for s in rig.draft()["draft"]["steps"]["items"]] == ["a", "b", "c"]


def test_a_discard_whose_caller_leaves_is_applied_and_its_repeat_answers_it(
    rig: DraftRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft_id = rig.staged(append=[step("a")])["draft_id"]
    started, release = _blocking(monkeypatch, "stage")
    dispatcher = Dispatcher(REGISTRY, rig.container, to_thread.run_sync, strict=True)
    payload = {"request_id": uid(), "draft_id": draft_id}

    async def scenario() -> Any:
        call = asyncio.ensure_future(dispatcher.call("transactions.drafts.discard", K, payload, WINDOW))
        await _until(started.is_set)
        call.cancel()
        release.set()
        await _until(lambda: not (rig.sessions_dir / draft_id).exists())
        return (await dispatcher.call("transactions.drafts.discard", K, payload, WINDOW)).envelope.data.model_dump(
            mode="json"
        )

    assert asyncio.run(scenario()) == {"last_save": "none"}  # S1013 round 2: what its last save did
    assert rig.draft()["draft"] is None


def test_a_queued_stage_whose_open_ended_is_refused_at_its_turn_and_applies_nothing(
    rig: DraftRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft_id = rig.staged(append=[step("a")])["draft_id"]
    old = rig.container.containers[K]
    started, release = _blocking(monkeypatch, "stage")
    dispatcher = Dispatcher(REGISTRY, rig.container, to_thread.run_sync, strict=True)

    async def scenario() -> str:
        first = asyncio.ensure_future(
            dispatcher.call(
                "transactions.drafts.stage",
                K,
                {"request_id": uid(), "draft_id": draft_id, "append": [step("b")]},
                WINDOW,
            )
        )
        await _until(started.is_set)
        second = asyncio.ensure_future(
            dispatcher.call(
                "transactions.drafts.stage",
                K,
                {"request_id": uid(), "draft_id": draft_id, "append": [step("c")]},
                WINDOW,
            )
        )
        await asyncio.sleep(0.05)
        rig.container.containers[K] = WorkspaceContainer(  # a switch away and back: a new open, the slot's one map
            old.key, old.mirror_dir, old.floors, old.ledger, old.checks, queues=old.queues
        )
        release.set()
        await first
        try:
            await second
        except DomainError as e:
            return e.code
        return "answered"

    assert asyncio.run(scenario()) == "MIRROR_UNAVAILABLE"
    assert [s["label"] for s in rig.draft()["draft"]["steps"]["items"]] == ["a", "b"]


@pytest.mark.error_code("DRAFTS_FULL")
def test_two_creates_of_one_caller_take_turns_so_only_one_passes_the_bound(
    rig: DraftRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A create takes its owner's creation turn (`app.workspaces.queues`): must not pass, two creates of the window
    that run side by side, each counting none, and leave two drafts."""
    started, release = _blocking(monkeypatch, "create")
    dispatcher = Dispatcher(REGISTRY, rig.container, to_thread.run_sync, strict=True)

    async def scenario() -> str:
        first = asyncio.ensure_future(
            dispatcher.call("transactions.drafts.stage", K, {"request_id": uid(), "append": [step("a")]}, WINDOW)
        )
        await _until(started.is_set)
        second = asyncio.ensure_future(
            dispatcher.call("transactions.drafts.stage", K, {"request_id": uid(), "append": [step("b")]}, WINDOW)
        )
        await asyncio.sleep(0.2)  # a second create not held by the turn would have made its draft by now
        release.set()
        await first
        try:
            await second
        except DomainError as e:
            return e.code
        return "answered"

    assert asyncio.run(scenario()) == "DRAFTS_FULL"
    assert len([p for p in rig.sessions_dir.iterdir() if not p.name.startswith(".")]) == 1
