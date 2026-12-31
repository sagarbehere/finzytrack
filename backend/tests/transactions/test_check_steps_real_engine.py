"""`transactions.check_steps` end to end (S1074, BL-1178; the owner's OQ-1 "C"): the real engine on a demo copy marked
as a test copy, as `test_propose_changes_real_engine.py`.

Spec: the posting editor's own refusals moved to the server (BL-1178: "negative price, total cost with no amount, zero
units under a total or with a cost, negative cost of one unit"). The server is the authority on each: the engine
refuses a negative price, zero units under `@@` and units left out under `@@` (its read-back: Beancount would not read
the posting as asked); Beancount's booking errors (zero units with a cost, a negative cost of one unit) and a `{{}}`
with no amount are planned, with Beancount's errors as advice at the save (ADR-0067), so the check does not refuse
them. A check keeps no plan: after more checks than the window's store holds, the plan the user reviews still saves.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app import main
from tests.changes.apply_real_engine_support import marked
from tests.ops.operations_real_engine_support import call, ledger_bytes, stopped
from tests.transactions.test_propose_changes_real_engine import plain_blocks, ref, saved

pytestmark = [
    pytest.mark.needs_process_control,
    pytest.mark.op("transactions.check_steps"),
    pytest.mark.inv("INV-13"),
    pytest.mark.inv("INV-22"),
    pytest.mark.cap("CAP-TXN-INLINE-EDIT"),
]

REFUSED: dict[str, dict[str, Any]] = {
    "a negative price": {"set": {"price": {"form": "@", "number": "-2", "currency": "EUR"}}},
    "zero units under a total price": {
        "set": {"units": "0", "price": {"form": "@@", "number": "10", "currency": "EUR"}}
    },
    "units left out under a total price": {
        "set": {"price": {"form": "@@", "number": "10", "currency": "EUR"}},
        "clear": ["units"],
    },
}
PLANNED: dict[str, dict[str, Any]] = {
    "a price": {"set": {"price": {"form": "@", "number": "2", "currency": "EUR"}}},
    "zero units with a cost (Beancount's error: advice)": {
        "set": {"units": "0", "cost": {"form": "{}", "per": "10", "currency": "EUR"}}
    },
    "a negative cost of one unit (Beancount's error: advice)": {
        "set": {"cost": {"form": "{}", "per": "-5", "currency": "EUR"}}
    },
    "a total cost with no amount": {"set": {"cost": {"form": "{{}}", "currency": "EUR"}}},
}


@pytest.fixture
def copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[main.UserContainer]:
    container = marked(tmp_path, monkeypatch)
    try:
        yield container
    finally:
        stopped(container)


def posting_step(block: Any, part: dict[str, Any]) -> dict[str, Any]:
    return {
        "scope": {"kind": "targets", "targets": [ref(block)]},
        "action": {"kind": "posting", "source_index": 0, **part},
    }


def test_the_engine_refuses_and_plans_as_it_does_at_save_and_no_check_pushes_out_a_plan(
    copy: main.UserContainer, tmp_path: Path
) -> None:
    key = copy.current_workspace().key
    assert key is not None
    first, second = plain_blocks(copy, key)[:2]
    review = {"scope": {"kind": "targets", "targets": [ref(second)]}, "action": {"kind": "delete"}}
    plan = call(copy, "transactions.propose_changes", key, {"steps": [review]}).envelope.data
    before = ledger_bytes(tmp_path / "Demo")
    for name, part in REFUSED.items():
        answer = call(copy, "transactions.check_steps", key, {"steps": [posting_step(first, part)]}).envelope.data
        assert answer.refused is not None, name
        assert answer.refused.code == "VALIDATION_FAILED", name
        assert answer.refused.message.startswith("Beancount would not read this"), name
    for name, part in PLANNED.items():
        answer = call(copy, "transactions.check_steps", key, {"steps": [posting_step(first, part)]}).envelope.data
        assert answer.refused is None, name
    assert ledger_bytes(tmp_path / "Demo") == before  # a check writes nothing (INV-13)
    saved(copy, key, plan)  # seven checks, and the store (four window plans) still holds the plan under review
