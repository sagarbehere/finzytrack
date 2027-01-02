"""`transactions.propose_changes`, `.propose_edit`, `.propose_delete` and `transactions.get` (S1013, A-transactions
TS6; `app.transactions.propose`).

Spec: B.2.2's rows for the four operations (the input `{base_version?, steps | draft_id, reason?}`; the answer a
`Proposal` with `targets` and `review_reasons`; the codes `TARGET_CHANGED {targets}`, `TARGET_AMBIGUOUS {targets}`,
`TARGET_NOT_EDITABLE {targets}`, `IDENTITY_KEY`, `ACCOUNT_UNKNOWN` (INV-15), `DRAFT_UNKNOWN`, `DRAFT_STALE`,
`DRAFT_HELD`), "Identity, location and change" (R2-T1: the `key_digest` a step was made on must be the entry now),
"Staged and kept drafts" ("an agent's draft is dropped at its propose's end"), B.2.3 "The lifetime rule" (a sent
step's lifetime is its plan's; `DRAFT_HELD` while its outcome is unknown), B.2.4's `txn.batch` row (one plan per
draft), TS6's notes (a cost correction keeps the lot's date; a deleted imported transaction is told), shared-layer
§2.4 item 3 (`review_reasons` bound by the preview hash). The engine's job is a fake here (as
`test_add_operation.py`'s): what the operation sends and how it answers; the real engine is
`test_propose_changes_real_engine.py`. The mirror is synthetic (`tests/transactions/support.py`). Each refusal sits
beside the call that must pass (EP-29).
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast, override

import pytest

from app.domain.errors import DomainError, Issue
from app.platform.callers import Caller
from app.platform.clock import FrozenClock
from app.platform.engine import PreviewEntry, PreviewOld, PreviewPosting, PreviewSplice
from app.platform.errors import ErrorCode, TargetsDetails, error
from app.platform.plans import PlanId, PlannedFile, PreviewHash
from app.platform.sessions import SessionStore
from app.transactions.drafts import FAMILY, FOLDER
from app.workspaces.applies import PlanHeld
from app.workspaces.containers import Checks, WorkspaceContainer
from app.workspaces.open_record import OpenedLedger
from app.workspaces.writes import Previewed
from tests.api.support import body, client, create_app
from tests.changes.apply_operation_support import FakeApplies
from tests.mcp.support import Agent, data_of, error_of
from tests.transactions.add_operation_support import MADE, FakePreviews
from tests.transactions.draft_support import uid
from tests.transactions.support import K, P, Rig, T, key_digest

pytestmark = [
    pytest.mark.op("transactions.propose_changes"),
    pytest.mark.inv("INV-13"),
    pytest.mark.inv("INV-15"),
    pytest.mark.inv("INV-21"),
]

ROOT = "/books/main.beancount"
WS = "000000000000000a"
T0 = MADE
ACCOUNTS = [
    (name, name.split(":")[0], "2024-01-01", None)
    for name in ("Assets:Cash", "Assets:Broker", "Expenses:Food", "Expenses:Uncategorized", "Liabilities:Card")
]


def written(index: int, cost: dict[str, Any] | None = None) -> tuple[Any, ...]:
    if cost is None:
        return (index, None, None, None, None, 0)
    return (index, None, None, "{}", json.dumps(cost), 0)


LOT = {"per": "10.00", "total": None, "currency": "USD", "date": "2024-01-05", "label": None}
LEDGER = [
    T(  # line 1: an uncategorised lunch
        "2024-01-05",
        "Shop",
        "lunch",
        (
            P("Expenses:Uncategorized", "10.50", "USD", written=written(0)),
            P("Assets:Cash", "-10.50", "USD", written=written(1)),
        ),
    ),
    T(  # line 2: a line an import brought in
        "2024-01-06",
        "Bank",
        "fee",
        (
            P("Expenses:Food", "2.00", "USD", written=written(0)),
            P("Assets:Cash", "-2.00", "USD", meta={"import-key": "stmt-1 7"}, written=written(1)),
        ),
    ),
    T(  # line 3: a lot at cost
        "2024-01-05",
        "Broker",
        "buy",
        (
            P("Assets:Broker", "5", "VTI", cost=("10.00", "USD"), written=written(0, LOT)),
            P("Assets:Cash", "-50.00", "USD", written=written(1)),
        ),
    ),
    T(
        "2024-01-07",
        "Twin",
        "x",
        (P("Expenses:Food", "1", "USD"), P("Assets:Cash", "-1", "USD")),
        id="dup",
        content="same",
    ),
    T(
        "2024-01-07",
        "Twin",
        "x",
        (P("Expenses:Food", "1", "USD"), P("Assets:Cash", "-1", "USD")),
        id="dup",
        content="same",
    ),
    T("2024-01-08", None, "pad", (P("Assets:Cash", "5", "USD"), P("Expenses:Food", "-5", "USD")), key=None),
]


def ref(line: int) -> dict[str, str]:
    """The reference and key digest of the `line`-th transaction as `transactions.list` answers them."""
    t = LEDGER[line - 1]
    digest = hashlib.sha256((t.content or f"{t.date}|{t.payee}|{t.narration}|{line}").encode()).hexdigest()
    return {"id": t.id or digest, "content_hash": digest, "key_digest": key_digest(t, line) or ""}


def base(line: int) -> dict[str, str]:
    r = ref(line)
    return {"id": r["id"], "content_hash": r["content_hash"], "base": r["key_digest"]}


def step(action: dict[str, Any], *lines: int, label: str = "") -> dict[str, Any]:
    return {"label": label, "scope": {"kind": "targets", "targets": [ref(n) for n in lines or (1,)]}, "action": action}


def changed_entry(line: int, narration: str, was: str) -> PreviewEntry:
    t = LEDGER[line - 1]
    return PreviewEntry(
        key_digest="n" * 64,
        content_hash="m" * 64,
        date=t.date,
        flag="*",
        payee=t.payee,
        narration=narration,
        tags=(),
        links=(),
        postings=(PreviewPosting("Expenses:Food", "10.50", "USD"),),
        change="changed",
        old=PreviewOld(changed=("narration",), narration=was),
    )


def kept(*entries: PreviewEntry) -> Previewed:
    old = '2024-01-05 * "Shop" "lunch"\n'
    return Previewed(
        plan_id=PlanId("plan-b"),
        preview_hash=PreviewHash("h" * 64),
        files=(PlannedFile(ROOT, "a" * 64, "b" * 64, '2024-01-05 * "Shop" "dinner"\n'),),
        new_errors=(),
        errors=0,
        large_files=(),
        splices=((PreviewSplice(0, len(old), old, '2024-01-05 * "Shop" "dinner"\n', 0),),),
        net_effect=(),
        entries=entries or (changed_entry(1, "dinner", "lunch"),),
        expires_at=T0,
    )


@dataclass
class DraftApplies(FakeApplies):
    held: PlanHeld = "free"
    released: list[str] = field(default_factory=lambda: [])

    @override
    def release_plan(self, key: str, plan_id: str) -> PlanHeld:
        self.released.append(plan_id)
        return self.held


class ProposeRig(Rig):
    def __init__(self, tmp: Path) -> None:
        super().__init__(tmp, LEDGER, accounts=ACCOUNTS)
        self.app_local = tmp / "app"
        self.previews = FakePreviews(answer=kept())
        self.applies = DraftApplies()
        checks = Checks(jobs=cast("Any", None), clock=FrozenClock(T0), app_local_data=self.app_local)
        self.container.containers[K] = WorkspaceContainer(
            K,
            str(self.folder),
            self.floors,
            OpenedLedger(ROOT, "lineage-1"),
            checks,
            previews=self.previews,
            applies=self.applies,
        )
        self.container.agents = True

    @property
    def store(self) -> SessionStore:
        return SessionStore(self.app_local / "local" / K, FAMILY, FrozenClock(T0).now)

    @property
    def drafts_dir(self) -> Path:
        return self.app_local / "local" / K / FOLDER

    def post(self, op: str, payload: Any) -> Any:
        app = create_app(lambda: self.container)
        return client(app, raise_app_exceptions=False).request("POST", f"/api/w/{K}/ops/{op}", json=payload)

    def ok(self, op: str, payload: Any) -> Any:
        r = self.post(op, payload)
        assert r.status_code == 200, r.text
        return body(r)["data"]

    def refused(self, op: str, payload: Any) -> tuple[str, Any]:
        r = self.post(op, payload)
        assert r.status_code >= 400, r.text
        e = body(r)["error"]
        return e["code"], e["details"]

    def agent(self) -> Agent:
        return Agent(create_app(lambda: self.container, routers=()))

    def sent(self) -> list[dict[str, Any]]:
        return [request for _k, _l, _g, _m, request in self.previews.orders]


@pytest.fixture
def rig(tmp_path: Path) -> ProposeRig:
    return ProposeRig(tmp_path)


CHANGES = "transactions.propose_changes"


# -- the request sent and the answer -----------------------------------------------------------------------------------


def test_inline_steps_are_one_txn_batch_request_on_the_generation_read(rig: ProposeRig) -> None:
    answer = rig.ok(
        CHANGES,
        {
            "steps": [
                step({"kind": "set", "field": "narration", "value": "dinner"}),
                step(
                    {
                        "kind": "replace_account",
                        "from_account": "Expenses:Uncategorized",
                        "to_account": "Expenses:Food",
                    }
                ),
            ],
            "reason": "the user asked",
        },
    )
    [(key, ledger, generation, mutator, request)] = rig.previews.orders
    assert (key, ledger, generation, mutator) == (K, OpenedLedger(ROOT, "lineage-1"), 1, "txn.batch")
    assert request == {
        "edits": [{"target": base(1), "narration": "dinner", "postings": [{"index": 0, "account": "Expenses:Food"}]}]
    }
    assert rig.previews.ai == [False]
    [binding] = rig.previews.bindings
    assert (binding.op, binding.reason, binding.summary) == (f"{CHANGES}@1", "the user asked", "Change 1 transaction.")
    assert binding.review_reasons == ()
    assert answer["summary"] == "Change 1 transaction."
    assert answer["review_reasons"] == []
    assert answer["entries"][0]["old"]["changed"] == ["narration"]
    [move] = answer["targets"]
    assert move["old"] == ref(1)
    assert move["new"] == {"id": None, "content_hash": "m" * 64, "key_digest": "n" * 64}  # a fallback id moved


def test_a_delete_of_an_imported_transaction_is_told_and_bound(rig: ProposeRig) -> None:
    removed = dataclasses.replace(changed_entry(2, "fee", "fee"), change="removed", old=None)
    rig.previews.answer = kept(changed_entry(1, "dinner", "lunch"), removed)
    answer = rig.ok(
        CHANGES,
        {"steps": [step({"kind": "set", "field": "narration", "value": "dinner"}), step({"kind": "delete"}, 2)]},
    )
    assert rig.sent() == [{"edits": [{"target": base(1), "narration": "dinner"}], "deletes": [base(2)]}]
    text = (
        "Change 1 transaction and delete 1 transaction. 1 deleted transaction came from an import: importing that "
        "statement again may bring it back."
    )
    assert answer["summary"] == text
    assert answer["review_reasons"] == [{"kind": "drops_import_key", "count": 1}]
    [binding] = rig.previews.bindings
    assert (binding.summary, binding.review_reasons) == (text, (("drops_import_key", 1),))
    assert [m["new"] for m in answer["targets"]][1] is None


def test_a_cost_correction_keeps_the_lots_date(rig: ProposeRig) -> None:
    """S1010's note on TS6: the engine writes a cost whole; the step gives only the new per-unit cost."""
    rig.ok(
        CHANGES,
        {"steps": [step({"kind": "posting", "source_index": 0, "set": {"cost": {"form": "{}", "per": "12.00"}}}, 3)]},
    )
    [request] = rig.sent()
    cost = request["edits"][0]["postings"][0]["cost"]
    assert cost == {"form": "{}", "per": "12.00", "currency": "USD", "date": "2024-01-05"}


def test_an_add_is_proposed_with_no_target(rig: ProposeRig) -> None:
    new = {
        "date": "2024-02-01",
        "narration": "rent",
        "postings": [{"account": "Expenses:Food", "units": "5", "commodity": "USD"}, {"account": "Assets:Cash"}],
    }
    added = dataclasses.replace(changed_entry(1, "rent", "rent"), change="added", old=None)
    rig.previews.answer = kept(added)
    answer = rig.ok(CHANGES, {"steps": [{"action": {"kind": "add", "transaction": new}}]})
    assert rig.sent()[0]["narration"] == "rent"  # S1073: txn.add's request (the single add's writer, below)
    assert answer["summary"] == "Add 1 transaction."


def test_the_summary_counts_the_transactions_the_plan_changes_not_those_asked(rig: ProposeRig) -> None:
    """S1013 round 1, V1: a step that leaves a target as it is does not count; when the plan lists no entries (an
    edit the list cannot show), the summary says "up to"."""
    steps = [step({"kind": "set", "field": "narration", "value": "dinner"}, 1, 3)]
    answer = rig.ok(CHANGES, {"steps": steps})  # the engine lists one changed entry
    assert answer["summary"] == "Change 1 transaction."
    assert rig.previews.bindings[-1].summary == "Change 1 transaction."  # the hash binds what is shown
    rig.previews.answer = dataclasses.replace(kept(), entries=None)
    answer = rig.ok(CHANGES, {"steps": steps})
    assert answer["summary"] == "Change up to 2 transactions."
    assert rig.previews.bindings[-1].summary == "Change up to 2 transactions."


# -- the targets -------------------------------------------------------------------------------------------------------


@pytest.mark.error_code("TARGET_CHANGED")
def test_a_target_read_at_another_key_digest_is_target_changed_naming_it(rig: ProposeRig) -> None:
    stale = {**ref(1), "key_digest": "f" * 64}
    payload = {"steps": [{"scope": {"kind": "targets", "targets": [ref(3), stale]}, "action": {"kind": "delete"}}]}
    code, details = rig.refused(CHANGES, payload)
    assert (code, details) == (
        "TARGET_CHANGED",
        {"targets": [{"id": ref(1)["id"], "content_hash": ref(1)["content_hash"]}]},
    )
    assert rig.previews.orders == []
    rig.ok(CHANGES, {"steps": [step({"kind": "delete"}, 3, 1)]})  # must pass: read as they are


def test_a_target_no_transaction_answers_is_target_changed(rig: ProposeRig) -> None:
    gone = {"id": "nope", "content_hash": "c" * 64, "key_digest": "k" * 64}
    code, details = rig.refused(
        CHANGES, {"steps": [{"scope": {"kind": "targets", "targets": [gone]}, "action": {"kind": "delete"}}]}
    )
    assert (code, details) == ("TARGET_CHANGED", {"targets": [{"id": "nope", "content_hash": "c" * 64}]})
    assert rig.previews.orders == []


@pytest.mark.error_code("TARGET_AMBIGUOUS")
def test_two_written_entries_answering_one_reference_are_ambiguous(rig: ProposeRig) -> None:
    code, details = rig.refused(CHANGES, {"steps": [step({"kind": "delete"}, 4)]})
    assert code == "TARGET_AMBIGUOUS"
    assert details == {"targets": [{"id": "dup", "content_hash": ref(4)["content_hash"]}]}
    assert rig.previews.orders == []


@pytest.mark.error_code("TARGET_NOT_EDITABLE")
def test_a_transaction_no_written_entry_stands_for_is_not_editable(rig: ProposeRig) -> None:
    pad = {**ref(6), "key_digest": "any"}
    code, _ = rig.refused(
        CHANGES, {"steps": [{"scope": {"kind": "targets", "targets": [pad]}, "action": {"kind": "delete"}}]}
    )
    assert code == "TARGET_NOT_EDITABLE"
    assert rig.previews.orders == []


@pytest.mark.parametrize(
    "action",
    [
        {"kind": "replace_account", "from_account": "Expenses:Uncategorized", "to_account": "Expenses:Nope"},
        {"kind": "posting", "source_index": 0, "set": {"account": "Expenses:Nope"}},
        {"kind": "posting_add", "posting": {"account": "Expenses:Nope", "units": "1", "commodity": "USD"}},
    ],
)
def test_an_undeclared_account_is_refused_and_nothing_planned(rig: ProposeRig, action: dict[str, Any]) -> None:
    """INV-15 (broad review E-1): every account the plan posts to is declared, or nothing is planned."""
    code, details = rig.refused(CHANGES, {"steps": [step(action)]})
    assert (code, details) == ("ACCOUNT_UNKNOWN", {"accounts": ["Expenses:Nope"]})
    assert rig.previews.orders == []


def test_an_add_naming_an_undeclared_account_is_refused(rig: ProposeRig) -> None:
    new = {
        "date": "2024-02-01",
        "narration": "x",
        "postings": [{"account": "Expenses:Nope"}, {"account": "Assets:Cash", "units": "1", "commodity": "USD"}],
    }
    code, details = rig.refused(CHANGES, {"steps": [{"action": {"kind": "add", "transaction": new}}]})
    assert (code, details) == ("ACCOUNT_UNKNOWN", {"accounts": ["Expenses:Nope"]})
    assert rig.previews.orders == []


@pytest.mark.error_code("IDENTITY_KEY")
def test_the_engines_refusal_reaches_the_caller(rig: ProposeRig) -> None:
    rig.previews.answer = error(ErrorCode.IDENTITY_KEY)
    code, _ = rig.refused(CHANGES, {"steps": [step({"kind": "meta", "op": "remove", "key": "import-key"})]})
    assert code == "IDENTITY_KEY"
    rig.previews.answer = error(ErrorCode.TARGET_CHANGED, TargetsDetails(()))
    assert rig.refused(CHANGES, {"steps": [step({"kind": "delete"})]}) == ("TARGET_CHANGED", {"targets": []})


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"steps": []},
        {
            "steps": [step({"kind": "delete"})],
            "draft_id": "0193a8f0-0000-7abc-8def-000000000001",
            "expected_revision": 1,
        },
        {"draft_id": "0193a8f0-0000-7abc-8def-000000000001"},
        {"steps": [step({"kind": "delete"})], "expected_revision": 1},
    ],
)
def test_steps_or_a_draft_at_its_revision_and_nothing_else(rig: ProposeRig, payload: dict[str, Any]) -> None:
    assert rig.refused(CHANGES, payload)[0] == "VALIDATION_FAILED"


# -- from a draft ------------------------------------------------------------------------------------------------------


def stage(rig: ProposeRig, *steps: dict[str, Any]) -> dict[str, Any]:
    return rig.ok("transactions.drafts.stage", {"request_id": uid(), "append": list(steps)})


def test_the_windows_draft_is_proposed_whole_and_records_its_plan(rig: ProposeRig) -> None:
    staged = stage(rig, step({"kind": "set", "field": "narration", "value": "dinner"}))
    draft_id = staged["draft_id"]
    answer = rig.ok(CHANGES, {"draft_id": draft_id, "expected_revision": 1})
    assert answer["plan_id"] == "plan-b"
    assert rig.sent() == [{"edits": [{"target": base(1), "narration": "dinner"}]}]
    view = rig.store.view(Caller("window"), draft_id)
    assert not isinstance(view, type(None))
    assert (getattr(view, "state", None), getattr(view, "plan_id", None)) == ("proposed", "plan-b")
    assert (
        rig.get("transactions.drafts.get")["data"]["draft"]["revision"] == 2
    )  # still there; its steps stay until TS18
    assert rig.applies.released == []  # nothing to give up the first time


def test_a_draft_proposed_at_an_older_revision_is_stale_and_nothing_planned(rig: ProposeRig) -> None:
    draft_id = stage(rig, step({"kind": "delete"}))["draft_id"]
    rig.ok("transactions.drafts.stage", {"request_id": uid(), "draft_id": draft_id, "append": [step({"kind": "keep"})]})
    code, details = rig.refused(CHANGES, {"draft_id": draft_id, "expected_revision": 1})
    assert (code, details) == ("DRAFT_STALE", {"revision": 2})
    assert rig.previews.orders == []


def test_another_callers_draft_is_unknown(rig: ProposeRig) -> None:
    draft_id = stage(rig, step({"kind": "delete"}))["draft_id"]
    agent = rig.agent()
    err = error_of(
        agent.call("transactions_propose_changes", {"workspace": WS, "draft_id": draft_id, "expected_revision": 1})
    )
    assert err["code"] == "DRAFT_UNKNOWN"
    assert rig.previews.orders == []


def test_an_ai_apps_draft_is_dropped_after_its_plan_and_kept_after_a_refusal(rig: ProposeRig) -> None:
    agent = rig.agent()
    staged = data_of(
        agent.call(
            "transactions_drafts_stage",
            {
                "workspace": WS,
                "request_id": uid(),
                "append": [step({"kind": "set", "field": "narration", "value": "x"})],
            },
        )
    )
    args = {"workspace": WS, "draft_id": staged["draft_id"], "expected_revision": 1}
    rig.previews.answer = error(ErrorCode.NOTHING_TO_CHANGE)
    assert error_of(agent.call("transactions_propose_changes", args))["code"] == "NOTHING_TO_CHANGE"
    assert data_of(agent.call("transactions_drafts_get", {"workspace": WS}))["draft"] is not None  # kept to fix
    rig.previews.answer = kept()
    assert data_of(agent.call("transactions_propose_changes", args))["plan_id"] == "plan-b"
    assert data_of(agent.call("transactions_drafts_get", {"workspace": WS}))["draft"] is None  # dropped
    assert rig.previews.ai == [True, True]


def proposed(rig: ProposeRig) -> str:
    draft_id = stage(rig, step({"kind": "delete"}))["draft_id"]
    rig.ok(CHANGES, {"draft_id": draft_id, "expected_revision": 1})
    return draft_id


@pytest.mark.error_code("DRAFT_HELD")
def test_a_proposed_draft_whose_save_runs_now_is_held_for_a_propose_and_a_discard(rig: ProposeRig) -> None:
    """Owner's policy A (2026-12-18): a discard is refused only while a save of the plan runs."""
    draft_id = proposed(rig)
    rig.applies.held = "in_flight"
    before = list(rig.previews.orders)
    assert rig.refused(CHANGES, {"draft_id": draft_id, "expected_revision": 2}) == (
        "DRAFT_HELD",
        {"draft_id": draft_id},
    )
    assert rig.previews.orders == before
    code, _ = rig.refused("transactions.drafts.discard", {"request_id": uid(), "draft_id": draft_id})
    assert code == "DRAFT_HELD"
    assert rig.applies.released == ["plan-b", "plan-b"]
    assert rig.get("transactions.drafts.get")["data"]["draft"] is not None


@pytest.mark.error_code("DRAFT_SAVED")
def test_a_proposed_draft_whose_save_landed_is_never_proposed_again_and_is_discarded(rig: ProposeRig) -> None:
    """Round 1 V3: once this run knows the save landed, a new propose is refused truthfully (its steps would be saved
    twice) and a discard goes ahead, saying so."""
    draft_id = proposed(rig)
    rig.applies.held = "applied"
    before = list(rig.previews.orders)
    assert rig.refused(CHANGES, {"draft_id": draft_id, "expected_revision": 2}) == (
        "DRAFT_SAVED",
        {"draft_id": draft_id},
    )
    assert rig.previews.orders == before
    assert rig.ok("transactions.drafts.discard", {"request_id": uid(), "draft_id": draft_id}) == {"last_save": "saved"}
    assert rig.get("transactions.drafts.get")["data"]["draft"] is None


@pytest.mark.error_code("DRAFT_UNSETTLED")
def test_a_proposed_draft_this_run_cannot_tell_about_is_never_proposed_again_and_is_discarded(rig: ProposeRig) -> None:
    """Round 2 (High V2-1, owner's policy A): a plan this run does not know (a restart, the store's memory, an outcome
    not known) is never taken as free. Must not pass: a plan made again."""
    draft_id = proposed(rig)
    rig.applies.held = "unknown"
    before = list(rig.previews.orders)
    code, details = rig.refused(CHANGES, {"draft_id": draft_id, "expected_revision": 2})
    assert (code, details) == ("DRAFT_UNSETTLED", {"draft_id": draft_id})
    assert rig.previews.orders == before
    assert rig.ok("transactions.drafts.discard", {"request_id": uid(), "draft_id": draft_id}) == {
        "last_save": "unknown"
    }


def test_a_proposed_draft_whose_plan_this_run_proves_unsaved_proposes_again_and_discards(rig: ProposeRig) -> None:
    draft_id = proposed(rig)
    rig.ok(CHANGES, {"draft_id": draft_id, "expected_revision": 2})  # the old plan given up first
    assert rig.applies.released == ["plan-b"]
    discarded = rig.ok("transactions.drafts.discard", {"request_id": uid(), "draft_id": draft_id})
    assert discarded == {"last_save": "not_saved"}
    assert rig.applies.released == ["plan-b", "plan-b"]
    assert rig.get("transactions.drafts.get")["data"]["draft"] is None


@pytest.mark.error_code("DRAFT_PROPOSED")
@pytest.mark.parametrize("change", ["append", "remove"])
def test_a_proposed_draft_takes_no_stage(rig: ProposeRig, change: str) -> None:
    """Round 2 (V2-3, owner's policy A): a proposed draft is final, so no step staged after its propose can be lost
    with a later discard. Must not pass: a stage accepted into it."""
    staged = stage(rig, step({"kind": "delete"}, 1))
    draft_id = staged["draft_id"]
    rig.ok(CHANGES, {"draft_id": draft_id, "expected_revision": 1})
    files = {p: p.read_bytes() for p in rig.drafts_dir.rglob("*") if p.is_file()}
    more: dict[str, Any] = (
        {"append": [step({"kind": "set", "field": "narration", "value": "dinner"}, 3)]}
        if change == "append"
        else {"remove": staged["added"]}
    )
    code, details = rig.refused(
        "transactions.drafts.stage", {"request_id": uid(), "draft_id": draft_id, "expected_revision": 2, **more}
    )
    assert (code, details) == ("DRAFT_PROPOSED", {"draft_id": draft_id})
    assert {p: p.read_bytes() for p in rig.drafts_dir.rglob("*") if p.is_file()} == files


# -- the settle (S1066, TS18; owner, 2026-12-30: "Settle from this run's proof (Rec.)") --------------------------------

SETTLE = "transactions.drafts.settle"


def files_of(rig: ProposeRig) -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in rig.drafts_dir.rglob("*") if p.is_file()}


@pytest.mark.op("transactions.drafts.settle")
def test_a_settle_of_a_draft_whose_plan_never_saved_opens_it_for_more_steps(rig: ProposeRig) -> None:
    """Esc out of the review, or a save proven not applied: the plan is let go (never applied after) and the draft
    takes stages again, its steps kept."""
    draft_id = proposed(rig)
    answer = rig.ok(SETTLE, {"request_id": uid(), "draft_id": draft_id})
    assert answer == {"last_save": "not_saved", "revision": 3}
    assert rig.applies.released == ["plan-b"]
    view = rig.store.view(Caller("window"), draft_id)
    assert (getattr(view, "state", None), getattr(view, "plan_id", "kept")) == ("open", None)
    more = rig.ok(
        "transactions.drafts.stage",
        {"request_id": uid(), "draft_id": draft_id, "expected_revision": 3, "append": [step({"kind": "keep"})]},
    )
    assert more["revision"] == 4
    assert rig.get("transactions.drafts.get")["data"]["draft"]["steps"]["total"] == 2


def test_a_settle_of_a_draft_whose_save_landed_ends_it_and_a_new_draft_may_start(rig: ProposeRig) -> None:
    """Saved: the steps the plan held leave (a proposed draft took no stage after its plan, so they are all of them)."""
    draft_id = proposed(rig)
    rig.applies.held = "applied"
    assert rig.ok(SETTLE, {"request_id": uid(), "draft_id": draft_id}) == {"last_save": "saved", "revision": None}
    assert rig.get("transactions.drafts.get")["data"]["draft"] is None
    assert stage(rig, step({"kind": "keep"}))["draft_id"] != draft_id  # a new draft, not DRAFTS_FULL


@pytest.mark.error_code("DRAFT_HELD")
def test_a_settle_while_the_save_runs_is_held_and_changes_nothing(rig: ProposeRig) -> None:
    """Must not pass: a draft opened, or its steps removed, while its save may still land."""
    draft_id = proposed(rig)
    rig.applies.held = "in_flight"
    files = files_of(rig)
    assert rig.refused(SETTLE, {"request_id": uid(), "draft_id": draft_id}) == ("DRAFT_HELD", {"draft_id": draft_id})
    assert files_of(rig) == files


@pytest.mark.error_code("DRAFT_UNSETTLED")
def test_a_settle_this_run_cannot_tell_about_keeps_the_draft_locked(rig: ProposeRig) -> None:
    """A restart between the preview and the save (policy A's accepted cost): must not pass: opened or ended."""
    draft_id = proposed(rig)
    rig.applies.held = "unknown"
    files = files_of(rig)
    code, details = rig.refused(SETTLE, {"request_id": uid(), "draft_id": draft_id})
    assert (code, details) == ("DRAFT_UNSETTLED", {"draft_id": draft_id})
    assert files_of(rig) == files
    code, _ = rig.refused(
        "transactions.drafts.stage",
        {"request_id": uid(), "draft_id": draft_id, "append": [step({"kind": "keep"})]},
    )
    assert code == "DRAFT_PROPOSED"


def test_a_settle_of_an_open_draft_changes_no_step_and_asks_no_plan(rig: ProposeRig) -> None:
    draft_id = stage(rig, step({"kind": "delete"}))["draft_id"]
    files = files_of(rig)
    assert rig.ok(SETTLE, {"request_id": uid(), "draft_id": draft_id}) == {"last_save": "none", "revision": 1}
    assert files_of(rig) == files  # round 1, V9: nothing written, the revision unchanged (no DRAFT_STALE elsewhere)
    assert rig.applies.released == []
    assert rig.get("transactions.drafts.get")["data"]["draft"]["steps"]["total"] == 1


@pytest.mark.parametrize("held", ["free", "applied"])
def test_a_repeated_settle_answers_as_its_first_call(rig: ProposeRig, held: PlanHeld) -> None:
    """A retried call (a lost answer) is told what the first did, and asks the plan store nothing more."""
    draft_id = proposed(rig)
    rig.applies.held = held
    rid = uid()
    first = rig.ok(SETTLE, {"request_id": rid, "draft_id": draft_id})
    rig.applies.held = "in_flight"  # what a fresh look would say now: never consulted for a repeat
    assert rig.ok(SETTLE, {"request_id": rid, "draft_id": draft_id}) == first
    assert rig.applies.released == ["plan-b"]


def test_a_retried_settle_never_lets_go_a_plan_proposed_after_it(rig: ProposeRig) -> None:
    """Must not pass: a lost settle's retry, after the draft was proposed again, asking about (and letting go) the new
    plan: the retry is told what the first call did."""
    draft_id = proposed(rig)
    rid = uid()
    first = rig.ok(SETTLE, {"request_id": rid, "draft_id": draft_id})
    assert first == {"last_save": "not_saved", "revision": 3}
    rig.ok(CHANGES, {"draft_id": draft_id, "expected_revision": 3})  # proposed again
    rig.applies.held = "in_flight"
    released = list(rig.applies.released)
    assert rig.ok(SETTLE, {"request_id": rid, "draft_id": draft_id}) == first
    assert rig.applies.released == released


@pytest.mark.error_code("DRAFT_UNKNOWN")
def test_a_settle_of_a_draft_never_made_is_unknown(rig: ProposeRig) -> None:
    code, _ = rig.refused(SETTLE, {"request_id": uid(), "draft_id": uid()})
    assert code == "DRAFT_UNKNOWN"


def test_the_settle_is_the_windows_only(rig: ProposeRig) -> None:
    """An AI app's draft is never proposed (its propose drops it), so the settle is not one of its tools."""
    assert "transactions_drafts_settle" not in {t["name"] for t in rig.agent().result("tools/list")["tools"]}


@pytest.mark.error_code("NOTHING_TO_CHANGE")
def test_an_empty_draft_is_nothing_to_change(rig: ProposeRig) -> None:
    staged = stage(rig, step({"kind": "delete"}))
    [sid] = staged["added"]
    rig.ok("transactions.drafts.stage", {"request_id": uid(), "draft_id": staged["draft_id"], "remove": [sid]})
    code, _ = rig.refused(CHANGES, {"draft_id": staged["draft_id"], "expected_revision": 2})
    assert code == "NOTHING_TO_CHANGE"


# -- the fine-grained proposes -----------------------------------------------------------------------------------------


@pytest.mark.op("transactions.propose_edit")
def test_propose_edit_is_one_transactions_actions_in_order(rig: ProposeRig) -> None:
    answer = rig.ok(
        "transactions.propose_edit",
        {
            "target": ref(1),
            "actions": [
                {"kind": "set", "field": "narration", "value": "din"},
                {"kind": "append", "field": "narration", "text": "ner"},
                {"kind": "tags", "add": ["work"]},
            ],
            "reason": "r",
        },
    )
    assert rig.sent() == [
        {"edits": [{"target": base(1), "narration": "dinner", "tags": {"add": ["work"], "remove": []}}]}
    ]
    assert rig.previews.bindings[0].op == "transactions.propose_edit@1"
    assert answer["summary"] == "Change 1 transaction."
    assert rig.refused("transactions.propose_edit", {"target": ref(1), "actions": [{"kind": "delete"}]})[0] == (
        "VALIDATION_FAILED"
    )  # a delete is propose_delete's


@pytest.mark.op("transactions.propose_delete")
def test_propose_delete_deletes_each_target(rig: ProposeRig) -> None:
    removed = dataclasses.replace(changed_entry(1, "lunch", "lunch"), change="removed", old=None)
    rig.previews.answer = kept(removed, removed)
    answer = rig.ok("transactions.propose_delete", {"targets": [ref(1), ref(3)]})
    assert rig.sent() == [{"deletes": [base(1), base(3)]}]
    assert answer["summary"] == "Delete 2 transactions."
    assert [m["new"] for m in answer["targets"]] == [None, None]
    assert rig.refused("transactions.propose_delete", {"targets": []})[0] == "VALIDATION_FAILED"


# -- transactions.get --------------------------------------------------------------------------------------------------


@pytest.mark.op("transactions.get")
def test_get_answers_the_block_with_its_metadata_and_documents(tmp_path: Path) -> None:
    txns = [
        T(
            "2024-01-05",
            "Shop",
            "lunch",
            (P("Expenses:Food", "1", "USD", written=written(0)), P("Assets:Cash", "-1", "USD", written=written(1))),
            meta={"memo": "hi", "paid": True, "fx": ["1.25", "USD"], "document": "r.pdf", "__tolerances__": {}},
        )
    ]
    r = Rig(tmp_path, txns)
    digest = hashlib.sha256(b"2024-01-05|Shop|lunch|1").hexdigest()
    got = r.get("transactions.get", id=digest, content_hash=digest)["data"]
    assert (got["id"], got["narration"], got["key_digest"]) == (digest, "lunch", key_digest(txns[0], 1))
    assert [p["source_index"] for p in got["postings"]] == [0, 1]
    assert got["metadata"] == [
        {"key": "memo", "value": "hi"},
        {"key": "paid", "value": "TRUE"},
        {"key": "fx", "value": "1.25 USD"},
    ]
    assert got["documents"] == [{"key": "document", "value": "r.pdf"}]
    gone = r.request("transactions.get", id="nope", content_hash=digest)
    assert body(gone)["error"]["code"] == "TARGET_CHANGED"


@pytest.mark.op("transactions.get")
def test_get_of_two_written_entries_is_ambiguous(rig: ProposeRig) -> None:
    r = rig.request("transactions.get", id="dup", content_hash=ref(4)["content_hash"])
    assert body(r)["error"]["code"] == "TARGET_AMBIGUOUS"


# -- agents and logs ---------------------------------------------------------------------------------------------------


def test_the_four_tools_are_offered_to_agents_and_an_edit_runs_through_mcp(rig: ProposeRig) -> None:
    from tests.mcp.tools_support import tools

    agent = rig.agent()
    names = set(tools(agent))
    assert {
        "transactions_get",
        "transactions_propose_changes",
        "transactions_propose_edit",
        "transactions_propose_delete",
    } <= names
    answer = data_of(
        agent.call(
            "transactions_propose_edit",
            {"workspace": WS, "target": ref(1), "actions": [{"kind": "set", "field": "narration", "value": "dinner"}]},
        )
    )
    assert answer["summary"] == "Change 1 transaction."
    assert answer["targets"][0]["old"]["id"] == {"untrusted": ref(1)["id"]}
    assert rig.previews.ai == [True]


def test_no_log_line_carries_a_steps_text_or_a_target(rig: ProposeRig, caplog: pytest.LogCaptureFixture) -> None:
    """INV-23: a step's text is the user's; a target's id is ledger text."""
    caplog.set_level(logging.DEBUG)
    marker = "Narration-5b1c-not-for-logs"
    rig.ok(CHANGES, {"steps": [step({"kind": "set", "field": "narration", "value": marker})]})
    rig.previews.answer = cast("Any", DomainError)  # a wiring bug: the answer is INTERNAL
    rig.post(CHANGES, {"steps": [step({"kind": "set", "field": "narration", "value": marker})]})
    assert marker not in caplog.text
    assert ref(1)["id"] not in caplog.text


# -- the single add's writer (S1073, A-transactions TS19b; the owner's Q1 of 2026-12-30) -------------------------------

ADDED_RENT = dataclasses.replace(changed_entry(1, "rent", "rent"), change="added", old=None)
RENT: dict[str, Any] = {
    "date": "2024-02-01",
    "payee": "Landlord",
    "narration": "rent",
    "tags": ["home"],
    "links": ["lease-1"],
    "postings": [{"account": "Expenses:Food", "units": "5.00", "commodity": "USD"}, {"account": "Assets:Cash"}],
}
"""A new transaction `txn.add` takes (`txn_add`'s request: flag `*` or `!`, no metadata, cost or price)."""


def add_step(**over: Any) -> dict[str, Any]:
    return {"label": "New transaction", "action": {"kind": "add", "transaction": {**RENT, **over}}}


@pytest.mark.cap("CAP-TXN-SAVE")
def test_s1073_a_single_add_that_fits_is_planned_with_txn_add_and_its_exact_request(rig: ProposeRig) -> None:
    """Q1 "Server picks the writer (Rec.)": a draft of exactly one new transaction that `txn.add` takes is planned with
    the promoted `txn.add`, its request as `transactions.add` sends it (every key; a posting's `units` as `amount`,
    a part left out as null), so the bytes are `transactions.add`'s. The binding stays this operation's."""
    rig.previews.answer = kept(ADDED_RENT)
    answer = rig.ok(CHANGES, {"steps": [add_step()], "reason": "the user asked"})
    [(_key, _ledger, _generation, mutator, request)] = rig.previews.orders
    assert mutator == "txn.add"
    assert request == {
        "date": "2024-02-01",
        "flag": "*",
        "payee": "Landlord",
        "narration": "rent",
        "tags": ["home"],
        "links": ["lease-1"],
        "postings": [
            {"account": "Expenses:Food", "amount": "5.00", "commodity": "USD"},
            {"account": "Assets:Cash", "amount": None, "commodity": None},
        ],
    }
    [binding] = rig.previews.bindings
    assert (binding.op, binding.reason, binding.summary) == (f"{CHANGES}@1", "the user asked", "Add 1 transaction.")
    assert answer["summary"] == "Add 1 transaction."
    assert answer["targets"] == []


@pytest.mark.cap("CAP-TXN-SAVE")
def test_s1073_no_payee_and_the_flag_are_sent_as_txn_add_takes_them(rig: ProposeRig) -> None:
    rig.previews.answer = kept(ADDED_RENT)
    new = {k: v for k, v in RENT.items() if k not in ("payee", "tags", "links")}
    rig.ok(CHANGES, {"steps": [{"action": {"kind": "add", "transaction": {**new, "flag": "!"}}}]})
    [(_k, _l, _g, mutator, request)] = rig.previews.orders
    assert mutator == "txn.add"
    assert (request["payee"], request["flag"], request["tags"], request["links"]) == (None, "!", [], [])


@pytest.mark.cap("CAP-TXN-SAVE")
def test_s1073_the_windows_draft_of_one_add_is_proposed_with_txn_adds_plan(rig: ProposeRig) -> None:
    """The kept draft's proposed state names the `txn.add` plan, so TS18's settle covers it (a second save of the
    same draft is refused by the plan's fate, never planned again)."""
    rig.previews.answer = kept(ADDED_RENT)
    draft_id = stage(rig, add_step())["draft_id"]
    answer = rig.ok(CHANGES, {"draft_id": draft_id, "expected_revision": 1})
    assert [m for _k, _l, _g, m, _r in rig.previews.orders] == ["txn.add"]
    view = rig.store.view(Caller("window"), draft_id)
    assert (getattr(view, "state", None), getattr(view, "plan_id", None)) == ("proposed", answer["plan_id"])


NOT_TXN_ADD: list[tuple[str, list[dict[str, Any]]]] = [
    ("metadata on the transaction", [add_step(meta=[{"key": "note", "type": "text", "value": "x"}])]),
    (
        "metadata on a posting",
        [
            add_step(
                postings=[
                    {"account": "Expenses:Food", "units": "5.00", "commodity": "USD"},
                    {"account": "Assets:Cash", "meta": [{"key": "note", "type": "text", "value": "x"}]},
                ]
            )
        ],
    ),
    (
        "a cost",
        [
            add_step(
                postings=[
                    {
                        "account": "Assets:Broker",
                        "units": "1",
                        "commodity": "VTI",
                        "cost": {"form": "{}", "per": "5.00", "currency": "USD"},
                    },
                    {"account": "Assets:Cash"},
                ]
            )
        ],
    ),
    (
        "a price",
        [
            add_step(
                postings=[
                    {
                        "account": "Expenses:Food",
                        "units": "5.00",
                        "commodity": "EUR",
                        "price": {"form": "@", "number": "1.10", "currency": "USD"},
                    },
                    {"account": "Assets:Cash"},
                ]
            )
        ],
    ),
    ("a flag txn.add does not take", [add_step(flag="#")]),
    ("one posting", [add_step(postings=[{"account": "Expenses:Food", "units": "5.00", "commodity": "USD"}])]),
    (
        "two postings left out",
        [add_step(postings=[{"account": "Expenses:Food"}, {"account": "Assets:Cash"}])],
    ),
    (
        "units without a commodity",
        [add_step(postings=[{"account": "Expenses:Food", "units": "5.00"}, {"account": "Assets:Cash"}])],
    ),
    (
        "a commodity without units",
        [add_step(postings=[{"account": "Expenses:Food", "commodity": "USD"}, {"account": "Assets:Cash"}])],
    ),
    ("two adds", [add_step(), add_step(narration="rent again")]),
    ("an add and an edit", [add_step(), step({"kind": "set", "field": "narration", "value": "dinner"})]),
    ("an add and a delete", [add_step(), step({"kind": "delete"}, 2)]),
]


@pytest.mark.cap("CAP-TXN-SAVE")
@pytest.mark.parametrize(("why", "steps"), NOT_TXN_ADD, ids=[w for w, _ in NOT_TXN_ADD])
def test_s1073_must_not_pass_a_draft_txn_add_does_not_take_planned_with_txn_add(
    rig: ProposeRig, why: str, steps: list[dict[str, Any]]
) -> None:
    """Each is planned with `txn.batch`, unchanged: the promotion guard still refuses it on a real ledger."""
    rig.previews.answer = kept(ADDED_RENT)
    rig.post(CHANGES, {"steps": steps})
    assert [m for _k, _l, _g, m, _r in rig.previews.orders] == ["txn.batch"], why


# -- the transaction an engine refusal names (S1074 fix rounds 2 and 3; the owner's "2", 2027-01-01: the save names the
# transaction, not the line). The engine refuses a request's text with no place; the propose finds the one
# transaction whose final state it refuses alone (a halving over the transactions, then that one alone), each asked
# with a preview that keeps no plan, and answers `TRANSACTION_NOT_READ` with the transaction as the mirror holds it.
# The real engine: `test_propose_changes_real_engine.py`; the halving's cost over a large draft: `_refused_target`
# below, over invented rows.

BAD_PRICE = {"kind": "posting", "source_index": 0, "set": {"price": {"form": "@", "number": "-2", "currency": "EUR"}}}
GOOD_PRICE = {"kind": "posting", "source_index": 0, "set": {"price": {"form": "@", "number": "2", "currency": "EUR"}}}
READ_BACK = "Beancount would not read this as the change asked for."


def _final_negative_price(edit: Any) -> bool:
    """Whether an edit leaves posting 0 with a negative price: its last price item, as the engine applies them."""
    last = None
    for item in edit.get("postings", ()):
        if item.get("index") == 0 and "price" in item:
            last = item["price"]
    return last is not None and str(last.get("number", "")).startswith("-")


def _engine_refuses(request: Any) -> Any:
    """The fake engine: it refuses a request that leaves any transaction with a negative price on posting 0."""
    if any(_final_negative_price(edit) for edit in request.get("edits", ())):
        return error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path="", message=READ_BACK),))
    return None


def _refusal(rig: ProposeRig, payload: Any) -> dict[str, Any]:
    r = rig.post(CHANGES, payload)
    assert r.status_code >= 400, r.text
    return body(r)["error"]


def _named(line: int) -> dict[str, Any]:
    t = LEDGER[line - 1]
    r = ref(line)
    return {
        "target": {"id": r["id"], "content_hash": r["content_hash"]},
        "date": t.date,
        "payee": t.payee,
        "narration": t.narration,
    }


@pytest.mark.inv("INV-22")
@pytest.mark.error_code("TRANSACTION_NOT_READ")
def test_an_engine_refusal_names_the_transaction_as_the_mirror_holds_it_and_the_draft_stays(rig: ProposeRig) -> None:
    rig.previews.answer = error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path="", message=READ_BACK),))
    rig.previews.refuses = _engine_refuses
    staged = stage(
        rig,
        step({"kind": "set", "field": "narration", "value": "dinner"}, 1),
        step({"kind": "set", "field": "narration", "value": "fee"}, 2),
        step({"kind": "set", "field": "narration", "value": "buy"}, 3),
        step(BAD_PRICE, 3),
    )
    draft_id = staged["draft_id"]
    e = _refusal(rig, {"draft_id": draft_id, "expected_revision": 1})
    assert (e["code"], e["details"]) == ("TRANSACTION_NOT_READ", _named(3))
    # nothing kept: the store holds no plan from the search, and the draft takes the next step (the queue not jammed)
    assert len(rig.previews.orders) == 1
    again = rig.ok(
        "transactions.drafts.stage",
        {"request_id": uid(), "draft_id": draft_id, "expected_revision": 1, "append": [step({"kind": "keep"}, 3)]},
    )
    assert again["revision"] == 2


@pytest.mark.inv("INV-22")
def test_must_not_pass_a_transaction_whose_refused_edit_was_fixed_is_named(rig: ProposeRig) -> None:
    """RT3-1: line 1's price was refused, then made positive by a later step; line 2's is refused. The search judges
    each transaction in its final state, so it names line 2, never line 1."""
    rig.previews.answer = error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path="", message=READ_BACK),))
    rig.previews.refuses = _engine_refuses
    e = _refusal(rig, {"steps": [step(BAD_PRICE, 1), step(BAD_PRICE, 2), step(GOOD_PRICE, 1)]})
    assert (e["code"], e["details"]) == ("TRANSACTION_NOT_READ", _named(2))


def test_a_step_on_two_transactions_names_the_one_its_final_state_refuses(rig: ProposeRig) -> None:
    rig.previews.answer = error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path="", message=READ_BACK),))
    rig.previews.refuses = _engine_refuses
    e = _refusal(rig, {"steps": [step(BAD_PRICE, 1, 2), step(GOOD_PRICE, 1)]})
    assert (e["code"], e["details"]) == ("TRANSACTION_NOT_READ", _named(2))


@pytest.mark.parametrize("code", [ErrorCode.ENGINE_STOPPED, ErrorCode.BUSY, ErrorCode.WORKSPACE_NOT_READY])
def test_must_not_pass_an_engine_error_during_the_search_names_a_transaction(rig: ProposeRig, code: ErrorCode) -> None:
    """RT3-2: any answer but a plan or the engine's refusal stops the search: the generic refusal, no place."""
    from app.platform.errors import EngineStoppedDetails, WorkspaceNotReadyDetails

    rig.previews.answer = error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path="", message=READ_BACK),))
    other = {
        ErrorCode.ENGINE_STOPPED: lambda: error(code, EngineStoppedDetails(reason="crashed")),
        ErrorCode.BUSY: lambda: error(code),
        ErrorCode.WORKSPACE_NOT_READY: lambda: error(code, WorkspaceNotReadyDetails(phase="WARMING")),
    }[code]
    calls: list[int] = []

    def engine(request: Any) -> Any:
        # the whole draft refused, then the error in place of the first half's answer, then the engine as it is: a
        # search that took the error for a plan would go on and name the second transaction
        calls.append(1)
        return other() if len(calls) == 2 else _engine_refuses(request)

    rig.previews.refuses = engine
    e = _refusal(rig, {"steps": [step(BAD_PRICE, 1), step(BAD_PRICE, 2)]})
    assert e["code"] == "VALIDATION_FAILED"
    assert e["issues"] == [{"path": "", "message": READ_BACK}]


def test_must_not_pass_a_refusal_two_transactions_make_together_names_one(rig: ProposeRig) -> None:
    """The engine refuses lines 1 and 2 together, neither alone: the halving ends on line 2, and its check alone
    plans, so nothing is named."""
    rig.previews.answer = error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path="", message=READ_BACK),))

    def together(request: Any) -> Any:
        named = {edit["target"]["id"] for edit in request.get("edits", ())}
        if {ref(1)["id"], ref(2)["id"]} <= named:
            return error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path="", message=READ_BACK),))
        return None

    rig.previews.refuses = together
    e = _refusal(rig, {"steps": [step(BAD_PRICE, 1), step(BAD_PRICE, 2)]})
    assert (e["code"], e["issues"]) == ("VALIDATION_FAILED", [{"path": "", "message": READ_BACK}])


def test_a_refusal_no_single_transaction_reproduces_keeps_no_place(rig: ProposeRig) -> None:
    rig.previews.answer = error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path="", message=READ_BACK),))
    rig.previews.refuses = lambda _request: None  # the engine plans every part alone
    e = _refusal(rig, {"steps": [step(BAD_PRICE, 1)]})
    assert (e["code"], e["issues"]) == ("VALIDATION_FAILED", [{"path": "", "message": READ_BACK}])


def test_a_refusal_with_a_place_is_answered_as_it_is_and_nothing_is_searched(rig: ProposeRig) -> None:
    bad = {"kind": "posting", "source_index": 9, "set": {"account": "Expenses:Food"}}
    e = _refusal(rig, {"steps": [step(bad, 1)]})
    assert e["issues"][0]["path"] == "/steps/0/action/source_index"
    assert rig.previews.checks == []


def test_an_ai_callers_search_takes_the_ai_slot_for_each_check(rig: ProposeRig) -> None:
    """V3-1: the search's previews are an AI caller's as its propose is: each takes the AI slot."""
    rig.previews.answer = error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path="", message=READ_BACK),))
    rig.previews.refuses = _engine_refuses
    agent = rig.agent()
    got = error_of(agent.call("transactions_propose_changes", {"workspace": WS, "steps": [step(BAD_PRICE, 2)]}))
    assert got["code"] == "TRANSACTION_NOT_READ"
    assert rig.previews.check_ai
    assert all(rig.previews.check_ai)
    # near miss: the window's search takes no AI slot
    rig.previews.check_ai.clear()
    _refusal(rig, {"steps": [step(BAD_PRICE, 2)]})
    assert rig.previews.check_ai
    assert not any(rig.previews.check_ai)


# -- S1079 (BL-1195): the engine states why for the common posting shapes, and the named transaction keeps its own
# reason's words (one issue at the request); the generic refusal keeps none (the registry's message says it).

NEGATIVE_WORDS = "A price cannot be negative."
RENAMED = {"kind": "set", "field": "narration", "value": "unreadable"}


def _stated_engine(whole: str | None = None) -> Any:
    """The fake engine: a transaction left with a negative price on posting 0 is refused with its stated words, one
    renamed "unreadable" with the generic read-back text; asked for more than one transaction, it answers `whole`'s
    words when given (the whole request's reason may be another transaction's), else the first edit's."""

    def one(edit: Any) -> str | None:
        if _final_negative_price(edit):
            return NEGATIVE_WORDS
        return READ_BACK if edit.get("narration") == "unreadable" else None

    def engine(request: Any) -> Any:
        said = [w for w in map(one, request.get("edits", ())) if w is not None]
        if not said:
            return None
        words = whole if whole is not None and len(request.get("edits", ())) > 1 else said[0]
        return error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path="", message=words),))

    return engine


@pytest.mark.inv("INV-22")
@pytest.mark.error_code("TRANSACTION_NOT_READ")
def test_must_not_pass_the_named_transaction_loses_the_engines_stated_reason(rig: ProposeRig) -> None:
    from app.platform.engine_jobs.preview import STATED_TEXTS

    assert NEGATIVE_WORDS in STATED_TEXTS
    rig.previews.answer = error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path="", message=NEGATIVE_WORDS),))
    rig.previews.refuses = _stated_engine()
    e = _refusal(rig, {"steps": [step({"kind": "set", "field": "narration", "value": "fine"}, 1), step(BAD_PRICE, 2)]})
    assert (e["code"], e["details"]) == ("TRANSACTION_NOT_READ", _named(2))
    assert e["issues"] == [{"path": "", "message": NEGATIVE_WORDS}]


def test_must_not_pass_the_named_transaction_takes_another_transactions_reason(rig: ProposeRig) -> None:
    """The whole request's refusal says a negative price (line 2's), but the search names line 1, first named, whose
    own refusal alone is the generic one: its words are the registry's message, never line 2's reason."""
    rig.previews.answer = error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path="", message=NEGATIVE_WORDS),))
    rig.previews.refuses = _stated_engine(whole=NEGATIVE_WORDS)
    e = _refusal(rig, {"steps": [step(RENAMED, 1), step(BAD_PRICE, 2)]})
    assert (e["code"], e["details"]) == ("TRANSACTION_NOT_READ", _named(1) | {"narration": "unreadable"})
    assert e["issues"] == []


def test_the_named_transaction_keeps_its_own_reason_when_the_whole_request_says_another(rig: ProposeRig) -> None:
    """The converse: the whole request's refusal is the generic text, line 1's own is a negative price."""
    rig.previews.answer = error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path="", message=READ_BACK),))
    rig.previews.refuses = _stated_engine(whole=READ_BACK)
    e = _refusal(rig, {"steps": [step(BAD_PRICE, 1), step(RENAMED, 2)]})
    assert (e["code"], e["details"]) == ("TRANSACTION_NOT_READ", _named(1))
    assert e["issues"] == [{"path": "", "message": NEGATIVE_WORDS}]


def test_a_generic_refusal_names_the_transaction_with_no_issue(rig: ProposeRig) -> None:
    """The near miss: the engine's generic read-back text is not a stated reason, so the registry's message speaks."""
    rig.previews.answer = error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path="", message=READ_BACK),))
    rig.previews.refuses = _engine_refuses
    e = _refusal(rig, {"steps": [step(BAD_PRICE, 2)]})
    assert (e["code"], e["issues"]) == ("TRANSACTION_NOT_READ", [])


@pytest.mark.parametrize(
    ("edits", "names"),
    [
        pytest.param([{"kind": "set", "field": "date", "value": "2024-03-09"}], {"date": "2024-03-09"}, id="re-dated"),
        pytest.param(
            [
                {"kind": "set", "field": "narration", "value": "renamed"},
                {"kind": "append", "field": "narration", "text": "!"},
            ],
            {"narration": "renamed!"},
            id="renamed",
        ),
        pytest.param([{"kind": "set", "field": "payee", "value": "Corner"}], {"payee": "Corner"}, id="payee swapped"),
        pytest.param([{"kind": "set", "field": "payee", "value": None}], {"payee": None}, id="payee removed"),
    ],
)
def test_must_not_pass_the_refused_transaction_named_by_its_values_before_the_draft(
    rig: ProposeRig, edits: list[dict[str, Any]], names: dict[str, Any]
) -> None:
    """RT4-1 (fix round 4): the grid draws the draft's values, so the words name the transaction as the steps leave
    it: the fold's edit over the mirror's row, never the mirror's row alone."""
    rig.previews.answer = error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path="", message=READ_BACK),))
    rig.previews.refuses = _engine_refuses
    e = _refusal(rig, {"steps": [*(step(a, 2) for a in edits), step(BAD_PRICE, 2)]})
    assert (e["code"], e["details"]) == ("TRANSACTION_NOT_READ", _named(2) | names)


def test_must_not_pass_the_refused_transaction_named_with_another_transactions_edit(rig: ProposeRig) -> None:
    """RT4-1's neighbour: the names are the refused transaction's own final state; another transaction's edit (its
    own step, or a step on both) never names it."""
    rig.previews.answer = error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path="", message=READ_BACK),))
    rig.previews.refuses = _engine_refuses
    e = _refusal(
        rig,
        {
            "steps": [
                step(BAD_PRICE, 2),
                step({"kind": "set", "field": "payee", "value": "Both"}, 2, 3),
                step({"kind": "set", "field": "narration", "value": "elsewhere"}, 3),
                step({"kind": "set", "field": "date", "value": "2024-01-31"}, 3),
            ]
        },
    )
    assert (e["code"], e["details"]) == ("TRANSACTION_NOT_READ", _named(2) | {"payee": "Both"})
