"""The single add from a draft on a real ledger (S1073, A-transactions TS19b; the owner's Q1 of 2026-12-30, "Server
picks the writer (Rec.)": "Every save goes through the draft's normal save path; on the server, a draft holding
exactly one new transaction that fits uses the 'add' writer inside it. Same bytes (both writers share one builder),
and the save tracking covers it, so no double write.").

The composition root's container, the real engine, a demo workspace with **no test-copy mark** (the product's every
workspace before M3: a real ledger, where only promoted mutators save, ADR-0014). Spec: Δ6 (a draft of one new
transaction saves on the real ledger), B.2.2 (`transactions.add` stays; the draft's save plans it with `txn.add`),
B.2.3 "The lifetime rule" and TS18's settle (a proposed draft is final: a save known to have landed is `DRAFT_SAVED`,
never planned again), INV-13, INV-22. The ledger's bytes are read back after each save.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest

from app import main
from app.domain.errors import DomainError
from app.platform.errors import ErrorCode
from tests.changes.apply_real_engine_support import dinner
from tests.ops.operations_real_engine_support import call, ledger_bytes, started, stopped

pytestmark = [
    pytest.mark.needs_process_control,
    pytest.mark.op("transactions.propose_changes"),
    pytest.mark.op("changes.apply"),
    pytest.mark.inv("INV-13"),
    pytest.mark.inv("INV-22"),
    pytest.mark.cap("CAP-TXN-SAVE"),
]


def as_step(add: dict[str, Any]) -> dict[str, Any]:
    """`transactions.add`'s input as a draft's `add` step (a posting's `amount` is the step's `units`)."""
    postings = [
        {"account": p["account"], "units": p.get("amount"), "commodity": p.get("commodity")} for p in add["postings"]
    ]
    t = {"date": add["date"], "payee": add["payee"], "narration": add["narration"], "postings": postings}
    return {"label": "New transaction", "action": {"kind": "add", "transaction": t}}


def staged(user: main.UserContainer, key: str, *steps: dict[str, Any]) -> tuple[str, int]:
    out = call(user, "transactions.drafts.stage", key, {"request_id": str(uuid.uuid4()), "append": list(steps)})
    return out.envelope.data.draft_id, out.envelope.data.revision


def applied(user: main.UserContainer, key: str, plan: Any) -> str:
    args = {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash}
    out = call(user, "changes.apply", key, args).envelope.data
    call(user, "workspace.version", key, {})  # waits for the save's rebuild
    return out.status


def test_s1073_a_drafts_single_add_is_saved_on_a_real_ledger_with_transactions_adds_bytes(tmp_path: Path) -> None:
    """Before S1073 the draft's add was a `txn.batch` plan, refused on a ledger with no test-copy mark
    (`UNPROMOTED_MUTATOR_ON_REAL_LEDGER`). Now its bytes are the ones `transactions.add` writes for the same
    transaction on a second copy of the same demo."""
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    by_add = started(tmp_path / "a")
    try:
        key = by_add.current_workspace().key
        assert key is not None
        asked = dinner(by_add, key)
        plan = call(by_add, "transactions.add", key, asked).envelope.data
        assert applied(by_add, key, plan) == "applied"
        expected = ledger_bytes(tmp_path / "a" / "Demo")
    finally:
        stopped(by_add)
    by_draft = started(tmp_path / "b")
    try:
        key = by_draft.current_workspace().key
        assert key is not None
        before = ledger_bytes(tmp_path / "b" / "Demo")
        draft_id, revision = staged(by_draft, key, as_step(asked))
        args = {"draft_id": draft_id, "expected_revision": revision}
        plan = call(by_draft, "transactions.propose_changes", key, args).envelope.data
        assert plan.summary == "Add 1 transaction."
        assert ledger_bytes(tmp_path / "b" / "Demo") == before  # a propose writes nothing (INV-13)
        assert applied(by_draft, key, plan) == "applied"
        got = ledger_bytes(tmp_path / "b" / "Demo")
        assert {Path(p).relative_to(tmp_path / "b"): v for p, v in got.items()} == {
            Path(p).relative_to(tmp_path / "a"): v for p, v in expected.items()
        }
        assert got != before
        # must not pass: the app stopped before the window removed the saved step (the steps are still in the
        # draft); a second save of the same draft is refused by the plan's known fate, and nothing is written again
        now = call(by_draft, "transactions.drafts.get", key, {}).envelope.data.draft
        assert now is not None
        assert [s.id for s in now.steps.items] != []  # the saved step is still in the draft
        args = {"draft_id": draft_id, "expected_revision": now.revision}
        with pytest.raises(DomainError) as e:
            call(by_draft, "transactions.propose_changes", key, args)
        assert e.value.code == ErrorCode.DRAFT_SAVED
        assert ledger_bytes(tmp_path / "b" / "Demo") == got
    finally:
        stopped(by_draft)


def test_s1073_must_not_pass_a_single_add_txn_add_does_not_take_saved_on_a_real_ledger(tmp_path: Path) -> None:
    """A new transaction with metadata is `txn.batch`'s, which the real ledger still refuses (ADR-0014): the writer
    rule never loosens the promotion guard."""
    user = started(tmp_path)
    try:
        key = user.current_workspace().key
        assert key is not None
        step = as_step(dinner(user, key))
        step["action"]["transaction"]["meta"] = [{"key": "note", "type": "text", "value": "kept"}]
        draft_id, revision = staged(user, key, step)
        args = {"draft_id": draft_id, "expected_revision": revision}
        plan = call(user, "transactions.propose_changes", key, args).envelope.data
        before = ledger_bytes(tmp_path / "Demo")
        with pytest.raises(DomainError) as e:
            applied(user, key, plan)
        assert e.value.code == ErrorCode.UNPROMOTED_MUTATOR_ON_REAL_LEDGER
        assert ledger_bytes(tmp_path / "Demo") == before
    finally:
        stopped(user)
