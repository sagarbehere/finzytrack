"""`changes.set_aside_damaged`, the operation (`app.changes.operations`; S0240 round 3; owner, 2026-12-05: "Atomic +
way out now"; shared-layer §3.2; INV-22, INV-13), over the HTTP edge and through MCP with a fake of the open
workspace's trail (the use case is `tests/workspaces/test_applies.py`, the files `tests/platform/test_trail_files.py`).

Spec: a `stage` (machine-local state, no ledger byte): it moves every damaged change out of the activity list and
answers how many; it is offered to agents, not read-only and not destructive (nothing is deleted); a folder that cannot
be read is `TRAIL_UNREADABLE`, a failed move `TRAIL_SET_ASIDE_FAILED`.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest

from app.platform.errors import ErrorCode, error
from tests.api.support import body, client, create_app
from tests.changes.list_operation_support import ListRig, agent_of
from tests.mcp.support import data_of, error_of
from tests.mcp.tools_support import tools
from tests.transactions.support import K

pytestmark = [pytest.mark.op("changes.set_aside_damaged"), pytest.mark.inv("INV-22")]

NAME = "changes.set_aside_damaged"


@pytest.fixture
def rig(tmp_path: Path) -> ListRig:
    return ListRig(tmp_path)


def post(rig: ListRig, payload: Any) -> Any:
    """The call, with a fresh `request_id` unless the payload names one (S0307 fix round 1, F9)."""
    app = create_app(lambda: rig.container)
    body = {"request_id": str(uuid.uuid4()), **payload}
    return client(app, raise_app_exceptions=False).request("POST", f"/api/w/{K}/ops/{NAME}", json=body)


def test_the_window_sets_the_damaged_changes_aside_and_is_told_how_many(rig: ListRig) -> None:
    rig.applies.set_aside_answer = 2
    r = post(rig, {})
    assert r.status_code == 200, r.text
    assert body(r)["data"] == {"moved": 2}
    assert rig.applies.set_aside_asked == [K]


def test_an_agents_argument_beside_the_workspace_is_refused_before_the_trail_is_touched(rig: ListRig) -> None:
    """The tool takes no input but the workspace and its request id: an agent cannot name a change or a path."""
    agent = agent_of(rig)
    args = {"workspace": K, "request_id": str(uuid.uuid4()), "change_id": "0193a8f0-0000-7abc-8def-000000000001"}
    assert error_of(agent.call("changes_set_aside_damaged", args))["code"] == "VALIDATION_FAILED"
    assert rig.applies.set_aside_asked == []


@pytest.mark.error_code("TRAIL_SET_ASIDE_FAILED")
def test_a_failed_move_says_so_and_that_nothing_was_deleted(rig: ListRig) -> None:
    rig.applies.set_aside_answer = error(ErrorCode.TRAIL_SET_ASIDE_FAILED)
    r = post(rig, {})
    err = body(r)["error"]
    assert (r.status_code, err["code"], err["data_safe"], err["retryable"]) == (
        503,
        "TRAIL_SET_ASIDE_FAILED",
        True,
        True,
    )
    assert err["message"] == "Finzytrack could not set aside every damaged change record."


def test_a_folder_that_cannot_be_read_is_trail_unreadable(rig: ListRig) -> None:
    rig.applies.set_aside_answer = error(ErrorCode.TRAIL_UNREADABLE)
    r = post(rig, {})
    assert (r.status_code, body(r)["error"]["code"]) == (503, "TRAIL_UNREADABLE")


def test_an_agent_may_set_aside_and_the_tool_says_it_moves_records_out_of_the_list(rig: ListRig) -> None:
    """Offered to agents (it moves only damaged records, and an outcome whose own pending record is damaged; no agent
    can damage one): not read-only, idempotent, and since round 4 (SEC R7) `destructiveHint`, since it moves records
    out of the activity list, so a client asks its user first."""
    agent = agent_of(rig)
    tool = tools(agent)["changes_set_aside_damaged"]
    assert tool["annotations"] == {
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": True,
        "openWorldHint": False,
    }
    rig.applies.set_aside_answer = 1
    assert data_of(agent.call("changes_set_aside_damaged", {"workspace": K, "request_id": str(uuid.uuid4())})) == {
        "moved": 1
    }
    rig.applies.set_aside_answer = error(ErrorCode.TRAIL_SET_ASIDE_FAILED)
    args = {"workspace": K, "request_id": str(uuid.uuid4())}
    assert error_of(agent.call("changes_set_aside_damaged", args))["code"] == "TRAIL_SET_ASIDE_FAILED"


def test_the_kernels_answer_book_keeps_each_callers_answers_apart(rig: ListRig) -> None:
    """V2-3: a request id is a caller's own: another caller sending the same id gets its own call run and its own
    answer, never the first caller's (shared-layer §2.8: "already applied by that caller")."""
    rid = str(uuid.uuid4())
    rig.applies.set_aside_answer = 2
    assert body(post(rig, {"request_id": rid}))["data"] == {"moved": 2}
    rig.applies.set_aside_answer = 0
    agent = agent_of(rig)
    assert data_of(agent.call("changes_set_aside_damaged", {"workspace": K, "request_id": rid})) == {"moved": 0}
    assert rig.applies.set_aside_asked == [K, K]
    assert body(post(rig, {"request_id": rid}))["data"] == {"moved": 2}  # the window's repeat: its first answer
    assert rig.applies.set_aside_asked == [K, K]
