"""A repeated `request_id` over every registered stage operation (shared-layer §2.8, B-J13; BL-0498 part 1; S0307).

Spec: for each stage of the product's registry (but the two trail stages the registry exempts by name, which hold no
staged state), a second call with the same `request_id` answers the first answer and changes no file. A stage added
without a case here fails, so each new stage op brings its own.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from app.main import REGISTRY
from app.ops.registry import REQUEST_ID_EXEMPT
from tests.api.support import body
from tests.importing.session_support import AGENT, WINDOW, SessionRig, uid

type Case = Callable[[SessionRig], dict[str, Any]]


def _discard(rig: SessionRig) -> dict[str, Any]:
    return {"session_id": rig.session(WINDOW)}


def _take_over(rig: SessionRig) -> dict[str, Any]:
    return {"session_id": rig.session(AGENT)}


CASES: dict[str, Case] = {
    "import.sessions.discard": _discard,
    "import.sessions.take_over": _take_over,
}
"""Each stage's payload but its `request_id`, made on a fresh workspace (the session it needs made first)."""

STAGES = [op.name for op in REGISTRY.ops if op.kind == "stage" and op.name not in dict(REQUEST_ID_EXEMPT)]


def test_every_stage_has_a_case() -> None:
    assert sorted(STAGES) == sorted(CASES)
    assert sorted(STAGES) == sorted(LISTED)


LISTED = ["import.sessions.discard", "import.sessions.take_over"]


@pytest.mark.parametrize("name", ["import.sessions.discard", "import.sessions.take_over"])
def test_a_repeated_request_id_answers_the_first_answer_and_changes_nothing(name: str, tmp_path: Path) -> None:
    rig = SessionRig(tmp_path)
    payload = {"request_id": uid(), **CASES[name](rig)}
    first = rig.post(name, payload)
    assert first.status_code == 200, first.text
    after_first = rig.files()
    second = rig.post(name, payload)
    assert second.status_code == 200, second.text
    assert body(second)["data"] == body(first)["data"]
    assert rig.files() == after_first
