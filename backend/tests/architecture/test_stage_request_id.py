"""A repeated `request_id` over every registered stage operation (shared-layer §2.8, B-J13; BL-0498 part 1; S0307).

Spec: for each stage of the product's registry, a second call with the same `request_id` answers the first answer
and changes nothing, even when a fresh call would now answer otherwise (S0307 fix round 1, F7: each case changes the
state between the two calls so that a missing repeat lookup fails). A stage added without a case here fails, so each
new stage op brings its own. No stage is exempt (owner, 2026-12-12, F9: "Add request_id (Recommended)").
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from app.main import REGISTRY
from app.platform.sessions import Answered, Step, draft_target
from tests.api.support import body, client, create_app
from tests.changes.test_list_operation import CLAUDE, ListRig, cid, listed
from tests.importing.session_support import AGENT, WINDOW, SessionRig, echo, uid
from tests.transactions.support import K


@dataclass
class Case:
    post: Callable[[dict[str, Any]], Any]
    payload: dict[str, Any]
    between: Callable[[], None]
    """Changes the state after the first call so that a fresh call would answer otherwise."""
    effects: Callable[[], Any]
    """What a call changes (the files, the calls the fake was asked): the same before and after the repeat."""


def _post(container: Any, name: str) -> Callable[[dict[str, Any]], Any]:
    def post(payload: dict[str, Any]) -> Any:
        app = create_app(lambda: container)
        return client(app, raise_app_exceptions=False).request("POST", f"/api/w/{K}/ops/{name}", json=payload)

    return post


def _discard(tmp: Path) -> Case:
    rig = SessionRig(tmp)
    # a fresh discard of a session that is gone answers SESSION_UNKNOWN; the repeat answers the first `{}`
    session_id = rig.session(WINDOW)
    return Case(_post(rig.container, "import.sessions.discard"), {"session_id": session_id}, lambda: None, rig.files)


def _take_over(tmp: Path) -> Case:
    rig = SessionRig(tmp)
    session_id = rig.session(AGENT)

    def between() -> None:  # the window edits it: a fresh take-over would answer its revision now
        step = Step("edited", echo, edits=((draft_target("d0"), {"set": {"payee": "x"}}),))
        assert isinstance(rig.store.stage(WINDOW, session_id, uid(), step), Answered)

    return Case(_post(rig.container, "import.sessions.take_over"), {"session_id": session_id}, between, rig.files)


def _set_aside(tmp: Path) -> Case:
    rig = ListRig(tmp)
    rig.applies.set_aside_answer = 2

    def between() -> None:  # nothing is damaged now: a fresh call would move none
        rig.applies.set_aside_answer = 0

    return Case(
        _post(rig.container, "changes.set_aside_damaged"), {}, between, lambda: list(rig.applies.set_aside_asked)
    )


def _mark_reviewed(tmp: Path) -> Case:
    rig = ListRig(tmp)
    rig.applies.rows = tuple(listed(n, pre=n - 1, post=n, applier=CLAUDE) for n in (1, 2))  # an agent's: not reviewed
    rig.applies.refuse_marks = frozenset({cid(2)})

    def between() -> None:  # the mark could be written now: a fresh call would answer not_marked 0
        rig.applies.refuse_marks = frozenset()

    return Case(
        _post(rig.container, "changes.mark_reviewed"),
        {"change_ids": [cid(2)]},
        between,
        lambda: list(rig.applies.marks_asked),
    )


CASES: dict[str, Callable[[Path], Case]] = {
    "import.sessions.discard": _discard,
    "import.sessions.take_over": _take_over,
    "changes.set_aside_damaged": _set_aside,
    "changes.mark_reviewed": _mark_reviewed,
}
"""Each stage's case on a fresh rig: its payload but the `request_id`."""

STAGES = [op.name for op in REGISTRY.ops if op.kind == "stage"]
LISTED = ["changes.mark_reviewed", "changes.set_aside_damaged", "import.sessions.discard", "import.sessions.take_over"]


def test_every_stage_has_a_case() -> None:
    assert sorted(STAGES) == sorted(CASES)
    assert sorted(STAGES) == LISTED


@pytest.mark.parametrize(
    "name",
    ["changes.mark_reviewed", "changes.set_aside_damaged", "import.sessions.discard", "import.sessions.take_over"],
)
def test_a_repeated_request_id_answers_the_first_answer_and_changes_nothing(name: str, tmp_path: Path) -> None:
    case = CASES[name](tmp_path)
    payload = {"request_id": uid(), **case.payload}
    first = case.post(payload)
    assert first.status_code == 200, first.text
    case.between()
    after_first = case.effects()
    second = case.post(payload)
    assert second.status_code == 200, second.text
    assert body(second)["data"] == body(first)["data"]
    assert case.effects() == after_first
    fresh = case.post({**payload, "request_id": uid()})  # the case's own check: a fresh call answers otherwise
    assert fresh.status_code != 200 or body(fresh)["data"] != body(first)["data"]
