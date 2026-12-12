"""Import's session operations (`app.importing.operations`; A-import B.2 `import.sessions.*`, J-D1, ADR-0076;
shared-layer §2.8; S0307), over the HTTP edge and through MCP, with a real session store in the test's app folder.

Spec: list and get answer the caller's own sessions, and to the window also the agents' (read-only) and the damaged
ones; an agent never sees the window's; discard removes the caller's own session and answers alike for a repeat or
an id it does not hold; a held session is `SESSION_HELD`; the window takes an agent's session over unless it has one
or the session is held; take-over is never offered to an agent.
"""

from __future__ import annotations

from pathlib import Path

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


def test_an_agent_cannot_discard_the_windows_session(rig: SessionRig) -> None:
    mine = rig.session(WINDOW)
    before = rig.files()
    out = rig.agent().call(
        "import_sessions_discard", {"workspace": "000000000000000a", "request_id": uid(), "session_id": mine}
    )
    assert data_of(out) == {}
    assert rig.files() == before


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
