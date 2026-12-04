"""`changes.apply` and `changes.get`, the operations (`app.changes.operations`; S0238; shared-layer §2.4 item 4, §3.1;
INV-13; BL-0013), over the HTTP edge with a fake of the open workspace's apply (the use case is
`tests/workspaces/test_applies.py`; the real engine is `test_apply_real_engine.py`).

Spec: `changes.apply {plan_id, preview_hash, acknowledged_error_keys}` is the one `apply`, `POST` with `x-ft-writes:
ledger`, and answers `{change_id, status}` or the refusal; `changes.get {change_id}` answers the status, the code that
said "not applied", and the record with every text marked untrusted; a change id outside the trail's name rule is the
caller's input refused, before any file is read.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.changes.operations import ChangeAnswer
from app.domain.errors import DomainError
from app.platform.errors import ErrorCode, error
from app.platform.plans import PlanCaller
from app.workspaces.applies import Applied, ChangeStatus
from app.workspaces.containers import WorkspaceContainer
from app.workspaces.open_record import OpenedLedger
from tests.api.support import body, client, create_app
from tests.platform.test_trail import pending
from tests.transactions.support import K, Rig, refusal

pytestmark = [pytest.mark.op("changes.apply"), pytest.mark.op("changes.get"), pytest.mark.inv("INV-13")]

ROOT = "/books/main.beancount"
HASH = "a" * 64
CID = "0193a8f0-1234-7abc-8def-0123456789ab"


@dataclass
class FakeApplies:
    answer: Applied | DomainError = field(default_factory=lambda: Applied(CID, "applied"))
    state: ChangeStatus | DomainError = field(default_factory=lambda: ChangeStatus(CID, "not_applied", None, None))
    applied: list[tuple[str, OpenedLedger, str, str, frozenset[str], PlanCaller]] = field(default_factory=lambda: [])
    asked: list[tuple[str, str]] = field(default_factory=lambda: [])

    def apply(
        self,
        key: str,
        ledger: OpenedLedger,
        plan_id: str,
        preview_hash: str,
        acknowledged: frozenset[str],
        applier: PlanCaller,
    ) -> Applied | DomainError:
        self.applied.append((key, ledger, plan_id, preview_hash, acknowledged, applier))
        return self.answer

    def status(self, key: str, change_id: str) -> ChangeStatus | DomainError:
        self.asked.append((key, change_id))
        return self.state


class ChangesRig(Rig):
    def __init__(self, tmp: Path) -> None:
        super().__init__(tmp, [])
        self.applies = FakeApplies()
        self.container.containers[K] = WorkspaceContainer(
            K, str(self.folder), self.floors, OpenedLedger(ROOT, "lineage-1"), applies=self.applies
        )

    def post(self, payload: Any) -> Any:
        app = create_app(lambda: self.container)
        return client(app, raise_app_exceptions=False).request("POST", f"/api/w/{K}/ops/changes.apply", json=payload)


@pytest.fixture
def rig(tmp_path: Path) -> ChangesRig:
    return ChangesRig(tmp_path)


def test_an_apply_names_the_plan_its_hash_and_its_acknowledgements_and_answers_the_change(rig: ChangesRig) -> None:
    r = rig.post({"plan_id": "plan-1", "preview_hash": HASH, "acknowledged_error_keys": ["k2", "k1"]})
    assert r.status_code == 200, r.text
    answer = body(r)
    assert answer["data"] == {"change_id": CID, "status": "applied"}
    assert answer["meta"]["ledger_version"].startswith("1/")
    assert rig.applies.applied == [
        (K, OpenedLedger(ROOT, "lineage-1"), "plan-1", HASH, frozenset({"k1", "k2"}), PlanCaller("window"))
    ]


def test_no_acknowledgement_is_an_empty_set(rig: ChangesRig) -> None:
    assert rig.post({"plan_id": "plan-1", "preview_hash": HASH}).status_code == 200
    assert rig.applies.applied[0][4] == frozenset()


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param({"preview_hash": HASH}, id="no plan"),
        pytest.param({"plan_id": "", "preview_hash": HASH}, id="an empty plan id"),
        pytest.param({"plan_id": "p" * 129, "preview_hash": HASH}, id="a plan id too long"),
        pytest.param({"plan_id": "p"}, id="no hash"),
        pytest.param({"plan_id": "p", "preview_hash": "A" * 64}, id="a hash in upper case"),
        pytest.param({"plan_id": "p", "preview_hash": "a" * 63}, id="a short hash"),
        pytest.param({"plan_id": "p", "preview_hash": HASH, "reason": "x"}, id="a field it does not take"),
        pytest.param({"plan_id": "p", "preview_hash": HASH, "acknowledged_error_keys": "k1"}, id="keys not a list"),
        pytest.param(
            {"plan_id": "p", "preview_hash": HASH, "acknowledged_error_keys": ["k"] * 1001}, id="too many keys"
        ),
    ],
)
def test_an_input_that_names_no_plan_is_refused_and_nothing_is_applied(rig: ChangesRig, payload: Any) -> None:
    status, code, _ = refusal(rig.post(payload))
    assert (status, code) == (422, "VALIDATION_FAILED")
    assert rig.applies.applied == []


@pytest.mark.parametrize(
    "refused",
    [
        error(ErrorCode.PREVIEW_STALE),
        error(ErrorCode.TRAIL_UNAVAILABLE),
        error(ErrorCode.LEDGER_EXTERNALLY_CHANGED),
        error(ErrorCode.CHANGE_OUTCOME_UNKNOWN),
        error(ErrorCode.PLAN_UNKNOWN),
    ],
    ids=lambda e: e.code,
)
def test_a_refusal_is_answered_as_the_error_it_is(rig: ChangesRig, refused: DomainError) -> None:
    rig.applies.answer = refused
    _, code, _ = refusal(rig.post({"plan_id": "plan-1", "preview_hash": HASH}))
    assert code == refused.code


def test_the_apply_is_served_as_the_one_ledger_write(rig: ChangesRig) -> None:
    doc: dict[str, Any] = json.loads((Path(__file__).resolve().parents[3] / "contracts" / "openapi.json").read_text())
    writes: dict[tuple[str, str], Any] = {
        (path, method): op["x-ft-writes"]
        for path, item in doc["paths"].items()
        for method, op in item.items()
        if isinstance(op, dict) and "x-ft-writes" in op
    }
    assert [k for k, w in writes.items() if w == "ledger"] == [("/api/w/{ws}/ops/changes.apply", "post")]


# -- changes.get -------------------------------------------------------------------------------------------------------


def test_get_answers_the_status_and_the_record_with_every_text_marked(rig: ChangesRig) -> None:
    rig.applies.state = ChangeStatus(CID, "applied", None, pending())
    answer = rig.get("changes.get", change_id=CID)
    data = answer["data"]
    assert rig.applies.asked == [(K, CID)]
    assert (data["change_id"], data["status"], data["code"]) == (CID, "applied", None)
    change = data["change"]
    assert change["proposer"] == {"kind": "agent", "client": "Claude Desktop", "conversation": "conv-1"}
    assert change["applier"] == {"kind": "window", "client": None, "conversation": None}
    assert change["reason"] == "import my November statement"
    assert change["accounts"] == ["Expenses:Food", "Liabilities:Card"]
    assert change["files"] == [{"path": "/L/main.bean", "pre_sha": "a" * 64, "post_sha": "b" * 64}]
    assert change["entries"][0]["postings"][1] == {
        "account": "Liabilities:Card",
        "amount": "-45.00",
        "commodity": "USD",
    }
    assert change["net_effect"][0] == {"account": "Expenses:Food", "commodity": "USD", "delta": "45.00"}
    assert change["acknowledged_error_keys"] == ["e" * 64]
    assert change["breaks_reconciled"] == [  # S0239: the plan's, as the record holds it
        {
            "key": "e" * 64,
            "account": "Liabilities:Card",
            "date": "2026-12-05",
            "commodity": "USD",
            "expected": "-100.00",
            "actual": "-145.00",
            "off_by": "-45.00",
        }
    ]
    assert datetime.fromisoformat(change["at"]) == datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
    assert answer["meta"]["ledger_version"].startswith("1/")


def test_get_of_a_change_whose_plan_was_not_checked_says_null_not_none(rig: ChangesRig) -> None:
    """S0239: a record written from a plan made with no guard holds null, which `changes.get` keeps apart from []."""
    rig.applies.state = ChangeStatus(CID, "applied", None, pending(breaks_reconciled=None))
    assert rig.get("changes.get", change_id=CID)["data"]["change"]["breaks_reconciled"] is None


def test_get_marks_a_breaks_account_and_commodity_untrusted() -> None:
    props = ChangeAnswer.model_json_schema()["$defs"]["RecordedBreak"]["properties"]
    assert "UntrustedText" in json.dumps(props["account"])
    assert "UntrustedText" in json.dumps(props["commodity"])
    for name in ("expected", "actual", "off_by"):
        assert props[name]["x-ft-type"] == "Money", name


def test_get_of_a_change_with_no_record_answers_no_contents(rig: ChangesRig) -> None:
    rig.applies.state = ChangeStatus(CID, "not_applied", "PREVIEW_STALE", None)
    data = rig.get("changes.get", change_id=CID)["data"]
    assert data == {"change_id": CID, "status": "not_applied", "code": "PREVIEW_STALE", "change": None}


@pytest.mark.parametrize("bad", ["..", "../activity/x", "A1", "a" * 65, "", "x.pending", "-x", "a b"])
def test_get_of_a_change_id_outside_the_name_rule_is_refused_before_any_read(rig: ChangesRig, bad: str) -> None:
    status, code, _ = refusal(rig.request("changes.get", change_id=bad))
    assert (status, code) == (422, "VALIDATION_FAILED")
    assert rig.applies.asked == []


@pytest.mark.error_code("TRAIL_UNAVAILABLE")
def test_an_apply_whose_record_cannot_be_written_says_nothing_was_saved(rig: ChangesRig) -> None:
    rig.applies.answer = error(ErrorCode.TRAIL_UNAVAILABLE)
    r = rig.post({"plan_id": "plan-1", "preview_hash": HASH})
    err = body(r)["error"]
    assert (r.status_code, err["code"], err["data_safe"], err["retryable"]) == (503, "TRAIL_UNAVAILABLE", True, False)
    assert err["message"] == "Finzytrack could not record this change in its activity list, so it did not save it."


@pytest.mark.error_code("CHANGE_NOT_FOUND")
def test_get_of_a_change_this_workspace_has_no_record_of_is_not_found(rig: ChangesRig) -> None:
    """S0238 round 1 (F2): never "not applied" for an id this session did not issue here."""
    rig.applies.state = error(ErrorCode.CHANGE_NOT_FOUND)
    r = rig.request("changes.get", change_id=CID)
    err = body(r)["error"]
    assert (r.status_code, err["code"], err["retryable"]) == (404, "CHANGE_NOT_FOUND", False)
    assert err["message"] == "This workspace has no record of that change."
