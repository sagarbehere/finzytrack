"""`transactions.check_steps` (S1074, BL-1178; the owner's OQ-1 "C", 2026-12-31: the posting editor's refusals live
only on the server, which the editor asks on Enter; `app.transactions.propose`).

Spec: the module's docstring and A-transactions B.2.2's row: the steps go through the propose's own path (the targets,
the fold, the declared accounts, the engine's `txn.batch` preview) and **no plan is kept** (`check_plan`, never
`preview`: the window's store holds at most four plans); the answer is `{refused}`, the refusal of the steps' content
with Finzytrack's words, or null when the engine plans them (a fold that changes nothing too); anything that is not
about the steps' content (the row changed, the engine busy) is answered as that error, so the window keeps the edit
for the save. The engine is a fake here; `test_check_steps_real_engine.py` asks the real one. Each refusal sits beside
the call that must pass (EP-29).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.domain.errors import Issue
from app.platform.errors import ErrorCode, JobCancelledDetails, error
from tests.transactions.test_propose_changes import ProposeRig, base, ref, step

pytestmark = [pytest.mark.op("transactions.check_steps"), pytest.mark.inv("INV-13"), pytest.mark.inv("INV-22")]

CHECK = "transactions.check_steps"
PRICE = {"kind": "posting", "source_index": 0, "set": {"price": {"form": "@", "number": "2", "currency": "EUR"}}}


@pytest.fixture
def rig(tmp_path: Path) -> ProposeRig:
    return ProposeRig(tmp_path)


def test_steps_the_engine_plans_are_not_refused_and_no_plan_is_kept(rig: ProposeRig) -> None:
    answer = rig.ok(CHECK, {"steps": [step({"kind": "set", "field": "narration", "value": "dinner"}), step(PRICE)]})
    assert answer == {"refused": None}
    [(key, _ledger, generation, mutator, request)] = rig.previews.checks
    assert (key, generation, mutator) == ("000000000000000a", 1, "txn.batch")
    assert request == {
        "edits": [
            {
                "target": base(1),
                "narration": "dinner",
                "postings": [{"index": 0, "price": {"form": "@", "number": "2", "currency": "EUR"}}],
            }
        ]
    }
    assert rig.previews.orders == []  # the keeping preview is never asked: nothing reaches the plan store


def test_the_engines_refusal_is_answered_with_its_words(rig: ProposeRig) -> None:
    issue = Issue(path="", message="beancount would not read this as the change asked for.")
    rig.previews.checked = error(ErrorCode.VALIDATION_FAILED, issues=(issue,))
    answer = rig.ok(CHECK, {"steps": [step(PRICE)]})
    assert answer == {
        "refused": {"code": "VALIDATION_FAILED", "message": "Beancount would not read this as the change asked for."}
    }


def test_the_folds_refusal_is_answered_before_the_engine_is_asked(rig: ProposeRig) -> None:
    bad = {"kind": "posting", "source_index": 9, "set": {"account": "Expenses:Food"}}
    answer = rig.ok(CHECK, {"steps": [step(bad)]})
    assert answer == {
        "refused": {"code": "VALIDATION_FAILED", "message": "The transaction has no written posting at this place"}
    }
    assert rig.previews.checks == []
    # near miss: the same step at a place the transaction writes is checked by the engine
    assert rig.ok(CHECK, {"steps": [step(bad | {"source_index": 1})]}) == {"refused": None}


def test_an_undeclared_account_and_an_identity_key_are_refusals_with_the_registrys_words(rig: ProposeRig) -> None:
    unknown = {"kind": "posting", "source_index": 0, "set": {"account": "Expenses:Nowhere"}}
    answer = rig.ok(CHECK, {"steps": [step(unknown)]})
    assert answer["refused"]["code"] == "ACCOUNT_UNKNOWN"
    assert answer["refused"]["message"] == "Your ledger does not have this account. Nothing was changed."
    rig.previews.checked = error(ErrorCode.IDENTITY_KEY)
    assert rig.ok(CHECK, {"steps": [step(PRICE)]})["refused"]["code"] == "IDENTITY_KEY"


def test_steps_that_change_nothing_are_not_refused(rig: ProposeRig) -> None:
    keep = {"kind": "keep"}
    assert rig.ok(CHECK, {"steps": [step(keep)]}) == {"refused": None}
    assert rig.previews.checks == []


@pytest.mark.parametrize(
    "code",
    [ErrorCode.BUSY, ErrorCode.ENGINE_QUEUE_FULL, ErrorCode.JOB_CANCELLED, ErrorCode.LEDGER_CHANGING],
)
def test_what_is_not_about_the_steps_is_answered_as_the_error_itself(rig: ProposeRig, code: ErrorCode) -> None:
    rig.previews.checked = error(code) if code != ErrorCode.JOB_CANCELLED else _cancelled()
    assert rig.refused(CHECK, {"steps": [step(PRICE)]})[0] == code


def test_a_row_changed_elsewhere_is_not_checked_but_answered_as_changed(rig: ProposeRig) -> None:
    old: dict[str, Any] = ref(1) | {"key_digest": "0" * 64}
    stale = {"label": "", "scope": {"kind": "targets", "targets": [old]}, "action": PRICE}
    code, _details = rig.refused(CHECK, {"steps": [stale]})
    assert code == "TARGET_CHANGED"
    assert rig.previews.checks == []


def test_the_check_is_the_windows_only(rig: ProposeRig) -> None:
    tools = {t["name"] for t in rig.agent().result("tools/list")["tools"]}
    assert "transactions_check_steps" not in tools
    assert "transactions_propose_changes" in tools


def _cancelled() -> Any:
    return error(ErrorCode.JOB_CANCELLED, JobCancelledDetails(cannot_stop_ahead=False))
