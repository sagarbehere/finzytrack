"""Import's session operations (`app.importing.operations`; A-import B.2 `import.sessions.*`, J-D1, ADR-0076;
shared-layer §2.8; S0307), over the HTTP edge and through MCP, with a real session store in the test's app folder.

Spec: list and get answer the caller's own sessions, and to the window also the agents' (read-only) and the damaged
ones; an agent never sees the window's; discard removes the caller's own session and its repeat answers alike; an id
the caller holds no session under (another's, one taken over, one never made) is `SESSION_UNKNOWN` (owner,
2026-12-12, F5: "Unknown (Recommended)"); a held session is `SESSION_HELD`; a damaged one is removed by the window's
discard, or `SESSION_UNREADABLE` when it cannot be; the window takes an agent's session over unless it has one or the
session is held; take-over is never offered to an agent.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.platform.sessions import Answered, Step
from tests.api.support import body
from tests.importing.session_support import AGENT, WINDOW, SessionRig, echo, uid
from tests.mcp.support import data_of, error_of
from tests.mcp.test_tools import tools

pytestmark = [
    pytest.mark.op("import.sessions.list"),
    pytest.mark.op("import.sessions.get"),
    pytest.mark.op("import.sessions.discard"),
    pytest.mark.op("import.sessions.take_over"),
]


@pytest.fixture
def rig(tmp_path: Path) -> SessionRig:
    return SessionRig(tmp_path)


def test_the_window_lists_its_own_and_the_agents_sessions_read_only(rig: SessionRig) -> None:
    mine = rig.session(WINDOW, n=3)
    theirs = rig.session(AGENT, n=2)
    data = rig.get("import.sessions.list")["data"]
    by_id = {s["session_id"]: s for s in data["sessions"]}
    assert set(by_id) == {mine, theirs}
    assert (by_id[mine]["read_only"], by_id[mine]["client"], by_id[mine]["drafts"]) == (False, None, 3)
    assert (by_id[theirs]["read_only"], by_id[theirs]["client"], by_id[theirs]["state"]) == (
        True,
        "tests-agent",
        "reviewing",
    )
    assert by_id[mine]["last_change"] == "2026-12-12T09:00:00+00:00"


def test_an_agent_sees_only_its_own(rig: SessionRig) -> None:
    rig.session(WINDOW)
    theirs = rig.session(AGENT)
    data = data_of(rig.agent().call("import_sessions_list", {"workspace": "000000000000000a"}))
    assert [s["session_id"] for s in data["sessions"]] == [theirs]


@pytest.mark.error_code("SESSION_UNKNOWN")
def test_get_of_a_session_the_caller_may_not_see_is_unknown(rig: SessionRig) -> None:
    mine = rig.session(WINDOW)
    r = rig.request("import.sessions.get", session_id=uid())
    assert (r.status_code, body(r)["error"]["code"]) == (404, "SESSION_UNKNOWN")
    err = error_of(rig.agent().call("import_sessions_get", {"workspace": "000000000000000a", "session_id": mine}))
    assert err["code"] == "SESSION_UNKNOWN"
    assert rig.get("import.sessions.get", session_id=mine)["data"]["session_id"] == mine


def test_discard_removes_the_callers_session_and_a_repeat_answers_alike(rig: SessionRig) -> None:
    mine = rig.session(WINDOW)
    rid = uid()
    assert rig.ok("import.sessions.discard", {"request_id": rid, "session_id": mine}) == {}
    assert not (rig.sessions_dir / mine).exists()
    assert rig.ok("import.sessions.discard", {"request_id": rid, "session_id": mine}) == {}


@pytest.mark.error_code("SESSION_UNKNOWN")
def test_an_agent_cannot_discard_the_windows_session_nor_tell_it_from_none(rig: SessionRig) -> None:
    """F5 (owner, 2026-12-12: "Unknown (Recommended)"): another caller's id answers as unknown, as one never made."""
    mine = rig.session(WINDOW)
    before = rig.files()
    agent = rig.agent()
    for session_id in (mine, uid()):
        out = agent.call(
            "import_sessions_discard", {"workspace": "000000000000000a", "request_id": uid(), "session_id": session_id}
        )
        assert error_of(out)["code"] == "SESSION_UNKNOWN"
    assert rig.files() == before
    r = rig.post("import.sessions.discard", {"request_id": uid(), "session_id": uid()})
    assert (r.status_code, body(r)["error"]["code"]) == (404, "SESSION_UNKNOWN")


@pytest.mark.error_code("SESSION_UNKNOWN")
def test_after_a_take_over_the_agents_discard_is_unknown_and_the_session_lives_on(rig: SessionRig) -> None:
    """F5 (shared-layer §2.8: the agent's next stage into it is unknown): never a false "discarded"."""
    theirs = rig.session(AGENT)
    rig.ok("import.sessions.take_over", {"request_id": uid(), "session_id": theirs})
    out = rig.agent().call(
        "import_sessions_discard", {"workspace": "000000000000000a", "request_id": uid(), "session_id": theirs}
    )
    assert error_of(out)["code"] == "SESSION_UNKNOWN"
    assert rig.get("import.sessions.get", session_id=theirs)["data"]["read_only"] is False


def test_the_agents_repeat_of_its_own_discard_answers_its_first_answer(rig: SessionRig) -> None:
    theirs = rig.session(AGENT)
    agent = rig.agent()
    args = {"workspace": "000000000000000a", "request_id": uid(), "session_id": theirs}
    assert data_of(agent.call("import_sessions_discard", args)) == {}
    assert data_of(agent.call("import_sessions_discard", args)) == {}
    assert error_of(agent.call("import_sessions_discard", {**args, "request_id": uid()}))["code"] == "SESSION_UNKNOWN"


@pytest.mark.error_code("SESSION_HELD")
def test_a_held_session_is_not_discarded(rig: SessionRig) -> None:
    mine = rig.session(WINDOW)
    for event in ("proposed", "outcome_unknown"):
        assert isinstance(rig.store.stage(WINDOW, mine, uid(), Step(event, echo, plan_id="p1")), Answered)
    r = rig.post("import.sessions.discard", {"request_id": uid(), "session_id": mine})
    err = body(r)["error"]
    assert (r.status_code, err["code"], err["data_safe"]) == (409, "SESSION_HELD", True)
    assert (rig.sessions_dir / mine).exists()


def test_the_window_takes_over_an_agents_session(rig: SessionRig) -> None:
    theirs = rig.session(AGENT)
    rid = uid()
    data = rig.ok("import.sessions.take_over", {"request_id": rid, "session_id": theirs})
    assert (data["session_id"], data["read_only"], data["client"], data["revision"]) == (theirs, False, None, 2)
    before = rig.files()
    assert rig.ok("import.sessions.take_over", {"request_id": rid, "session_id": theirs}) == data
    assert rig.files() == before
    err = error_of(rig.agent().call("import_sessions_get", {"workspace": "000000000000000a", "session_id": theirs}))
    assert err["code"] == "SESSION_UNKNOWN"


@pytest.mark.error_code("SESSION_TAKE_OVER_REFUSED")
def test_a_take_over_is_refused_when_the_window_has_one_or_the_session_is_held(rig: SessionRig) -> None:
    theirs = rig.session(AGENT)
    mine = rig.session(WINDOW)
    r = rig.post("import.sessions.take_over", {"request_id": uid(), "session_id": theirs})
    err = body(r)["error"]
    assert (r.status_code, err["code"], err["details"]) == (409, "SESSION_TAKE_OVER_REFUSED", {"why": "window_has_one"})
    rig.ok("import.sessions.discard", {"request_id": uid(), "session_id": mine})
    for event in ("proposed", "outcome_unknown"):
        rig.store.stage(AGENT, theirs, uid(), Step(event, echo, plan_id="p1"))
    r = rig.post("import.sessions.take_over", {"request_id": uid(), "session_id": theirs})
    assert body(r)["error"]["details"] == {"why": "held"}


def test_take_over_is_not_offered_to_an_agent(rig: SessionRig) -> None:
    agent = rig.agent()
    assert "import_sessions_take_over" not in tools(agent)
    theirs = rig.session(AGENT)
    out = agent.call(
        "import_sessions_take_over", {"workspace": "000000000000000a", "request_id": uid(), "session_id": theirs}
    )
    assert error_of(out)["code"] == "OPERATION_UNKNOWN"


@pytest.mark.error_code("SESSION_UNREADABLE")
def test_a_damaged_session_is_listed_to_the_window_refused_on_get_and_discarded_by_the_window(rig: SessionRig) -> None:
    theirs = rig.session(AGENT)
    (rig.sessions_dir / theirs / "session.json").write_bytes(b"{")
    data = rig.get("import.sessions.list")["data"]
    assert [(s["session_id"], s["damaged"]) for s in data["sessions"]] == [(theirs, True)]
    r = rig.request("import.sessions.get", session_id=theirs)
    assert (r.status_code, body(r)["error"]["code"]) == (503, "SESSION_UNREADABLE")
    assert data_of(rig.agent().call("import_sessions_list", {"workspace": "000000000000000a"})) == {"sessions": []}
    assert rig.ok("import.sessions.discard", {"request_id": uid(), "session_id": theirs}) == {}
    assert not (rig.sessions_dir / theirs).exists()


@pytest.mark.error_code("SESSION_UNREADABLE")
def test_a_session_with_something_not_a_file_inside_is_damaged_and_the_windows_discard_removes_it(
    rig: SessionRig,
) -> None:
    """F4/RT-13: never INTERNAL, and the way out works."""
    theirs = rig.session(AGENT)
    edits = rig.sessions_dir / theirs / "edits.jsonl"
    edits.unlink()
    edits.mkdir()
    data = rig.get("import.sessions.list")["data"]
    assert [(s["session_id"], s["damaged"]) for s in data["sessions"]] == [(theirs, True)]
    r = rig.request("import.sessions.get", session_id=theirs)
    assert (r.status_code, body(r)["error"]["code"]) == (503, "SESSION_UNREADABLE")
    err = error_of(rig.agent().call("import_sessions_get", {"workspace": "000000000000000a", "session_id": theirs}))
    assert err["code"] == "SESSION_UNKNOWN"
    assert rig.ok("import.sessions.discard", {"request_id": uid(), "session_id": theirs}) == {}
    assert not (rig.sessions_dir / theirs).exists()


@pytest.mark.error_code("SESSION_UNREADABLE")
def test_a_discard_the_store_cannot_read_or_remove_says_so_and_leaves_the_session(rig: SessionRig) -> None:
    """RT-9: never "discarded" while the session stays. A retry whose own answer file is damaged cannot be told."""
    mine = rig.session(WINDOW)
    rid = uid()
    step = Step("edited", echo)
    assert isinstance(rig.store.stage(WINDOW, mine, rid, step), Answered)
    assert isinstance(rig.store.stage(WINDOW, mine, uid(), step), Answered)
    (rig.sessions_dir / mine / "answers" / f"{rid}.json").write_bytes(b"{")  # not the last line's answer
    r = rig.post("import.sessions.discard", {"request_id": rid, "session_id": mine})
    assert (r.status_code, body(r)["error"]["code"]) == (503, "SESSION_UNREADABLE")
    assert (rig.sessions_dir / mine).exists()
    assert rig.ok("import.sessions.discard", {"request_id": uid(), "session_id": mine}) == {}
    assert not (rig.sessions_dir / mine).exists()


def test_a_damaged_last_answer_lists_the_session_as_damaged_and_the_window_removes_it(rig: SessionRig) -> None:
    """RT-9: one rule for damage: what a write refuses, the list shows as damaged."""
    mine = rig.session(WINDOW)
    rid = uid()
    assert isinstance(rig.store.stage(WINDOW, mine, rid, Step("edited", echo)), Answered)
    (rig.sessions_dir / mine / "answers" / f"{rid}.json").write_bytes(b"{")
    data = rig.get("import.sessions.list")["data"]
    assert [(s["session_id"], s["damaged"]) for s in data["sessions"]] == [(mine, True)]
    assert rig.ok("import.sessions.discard", {"request_id": uid(), "session_id": mine}) == {}
    assert not (rig.sessions_dir / mine).exists()


def test_a_request_id_of_another_form_is_refused_at_its_field(rig: SessionRig) -> None:
    mine = rig.session(WINDOW)
    for rid in ("not-a-uuid", uid().upper(), None):
        r = rig.post("import.sessions.discard", {"request_id": rid, "session_id": mine})
        assert (r.status_code, body(r)["error"]["code"]) == (422, "VALIDATION_FAILED")
    assert (rig.sessions_dir / mine).exists()


def test_the_stage_tools_say_they_are_idempotent_by_request_id(rig: SessionRig) -> None:
    tool = tools(rig.agent())["import_sessions_discard"]
    assert tool["annotations"]["idempotentHint"] is True
    assert "request_id" in tool["inputSchema"]["required"]


def test_a_queued_call_whose_open_ended_is_refused_at_its_turn_and_applies_nothing(
    rig: SessionRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RT-2: a switch away and back while a call runs and another waits behind it. The running call ends as it began
    (its outcome stands); the waiting one, of an open that has ended, is refused when its turn comes (the gate's
    "try again"), so no call of the old open runs beside the new open's calls."""
    import asyncio
    import threading

    from anyio import to_thread

    from app.domain.errors import DomainError
    from app.main import REGISTRY
    from app.ops.dispatcher import Dispatcher
    from app.ops.op import Caller
    from app.platform.sessions import SessionStore
    from app.workspaces.containers import WorkspaceContainer
    from tests.transactions.support import K

    theirs = rig.session(AGENT)
    old = rig.container.containers[K]
    started, release = threading.Event(), threading.Event()
    real = SessionStore.stage

    def stage(self: SessionStore, owner: Any, *args: Any, **kwargs: Any) -> Any:
        if owner == AGENT:
            started.set()
            release.wait(10)
        return real(self, owner, *args, **kwargs)

    monkeypatch.setattr(SessionStore, "stage", stage)
    dispatcher = Dispatcher(REGISTRY, rig.container, to_thread.run_sync, strict=True)

    async def scenario() -> tuple[Any, str]:
        agent = Caller("agent", "tests-agent")
        first = asyncio.ensure_future(
            dispatcher.call("import.sessions.discard", K, {"request_id": uid(), "session_id": theirs}, agent)
        )
        while not started.is_set():
            await asyncio.sleep(0.01)
        second = asyncio.ensure_future(
            dispatcher.call(
                "import.sessions.take_over", K, {"request_id": uid(), "session_id": theirs}, Caller("window")
            )
        )
        await asyncio.sleep(0.05)
        assert not second.done()
        rig.container.containers[K] = WorkspaceContainer(  # a switch away and back: a new open, the slot's one map
            old.key, old.mirror_dir, old.floors, old.ledger, old.checks, queues=old.queues
        )
        release.set()
        done = await first
        try:
            await second
        except DomainError as e:
            return done.envelope.data, e.code
        return done.envelope.data, "answered"

    data, code = asyncio.run(scenario())
    assert data.model_dump() == {}
    assert code == "MIRROR_UNAVAILABLE"
