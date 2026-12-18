"""`transactions.propose_changes` end to end (S1013, A-transactions TS6): the composition root's container, the real
engine and its `txn.batch` producer, a demo copy marked as a test copy (as `tests/changes/test_apply_real_engine.py`;
`txn.batch` is not promoted, TS23).

Spec: B.2.2 (one plan from the window's kept draft: an edit, a delete and an add; `targets` the old → new map), B.2.3
("Saving": the plan's steps are what the user made), TS6's note on costs (S1010: "a cost correction keeps the lot's
date"), INV-13 (only `changes.apply` writes). The ledger's bytes are read back after each save.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app import main
from tests.changes.test_apply_real_engine import marked
from tests.ops.test_operations_real_engine import call, ledger_bytes, stopped

pytestmark = [
    pytest.mark.needs_process_control,
    pytest.mark.op("transactions.propose_changes"),
    pytest.mark.inv("INV-13"),
    pytest.mark.cap("CAP-TXN-SAVE"),
]


@pytest.fixture
def copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[main.UserContainer]:
    container = marked(tmp_path, monkeypatch)
    try:
        yield container
    finally:
        stopped(container)


def plain_blocks(user: main.UserContainer, key: str) -> list[Any]:
    """The demo's transactions with two written postings, each with its number and no cost or price."""
    page = call(user, "transactions.list", key, {"limit": 200}).envelope.data
    return [
        b
        for b in page.items
        if b.key_digest is not None
        and len(b.postings) == 2
        and all(
            p.source_index is not None and not p.auto and p.cost_written is None and p.price_written is None
            for p in b.postings
        )
    ]


def ref(block: Any) -> dict[str, str]:
    return {"id": block.id, "content_hash": block.content_hash, "key_digest": block.key_digest}


def saved(user: main.UserContainer, key: str, plan: Any) -> None:
    acks = [e.key for e in plan.new_errors]  # Beancount's errors, accounting advice only (ADR-0067)
    args = {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash, "acknowledged_error_keys": acks}
    applied = call(user, "changes.apply", key, args)
    assert applied.envelope.data.status == "applied"
    call(user, "workspace.version", key, {})  # waits for the save's rebuild


def test_a_drafts_edit_delete_and_add_are_one_plan_saved_as_asked(copy: main.UserContainer, tmp_path: Path) -> None:
    key = copy.current_workspace().key
    assert key is not None
    first, second = plain_blocks(copy, key)[:2]
    spend = first.postings[0].account
    pay = first.postings[1].account
    steps = [
        {
            "scope": {"kind": "targets", "targets": [ref(first)]},
            "action": {"kind": "set", "field": "narration", "value": "Edited by S1013"},
        },
        {"scope": {"kind": "targets", "targets": [ref(second)]}, "action": {"kind": "delete"}},
        {
            "action": {
                "kind": "add",
                "transaction": {
                    "date": "2026-11-21",
                    "payee": "Batch Shop",
                    "narration": "Added by S1013",
                    "postings": [{"account": spend, "units": "7.25", "commodity": "USD"}, {"account": pay}],
                },
            }
        },
    ]
    staged = call(copy, "transactions.drafts.stage", key, {"request_id": str(uuid.uuid4()), "append": steps})
    draft = staged.envelope.data
    before = ledger_bytes(tmp_path / "Demo")
    plan = call(
        copy, "transactions.propose_changes", key, {"draft_id": draft.draft_id, "expected_revision": draft.revision}
    ).envelope.data
    assert ledger_bytes(tmp_path / "Demo") == before  # a propose writes nothing (INV-13)
    assert plan.summary == "Change 1 transaction, delete 1 transaction and add 1 transaction."
    assert plan.entries is not None
    assert sorted(e.change for e in plan.entries) == ["added", "changed", "removed"]
    assert plan.targets is not None
    moved = {m.old.key_digest: m.new for m in plan.targets}
    assert moved[second.key_digest] is None
    edited = moved[first.key_digest]
    assert edited is not None
    assert edited.key_digest == next(e.key_digest for e in plan.entries if e.change == "changed")
    saved(copy, key, plan)
    text = b"".join(ledger_bytes(tmp_path / "Demo").values()).decode()
    assert '"Edited by S1013"' in text
    assert '"Added by S1013"' in text
    after = call(copy, "transactions.list", key, {"limit": 200}).envelope.data.items
    digests = {b.key_digest for b in after}
    assert edited.key_digest in digests
    assert second.key_digest not in digests


def test_a_cost_correction_keeps_the_lots_date_in_the_saved_text(copy: main.UserContainer, tmp_path: Path) -> None:
    """S1010's note on TS6: a lot bought with a dated cost, corrected to another per-unit cost alone."""
    key = copy.current_workspace().key
    assert key is not None
    names = [a.name for a in call(copy, "accounts.list", key, {"limit": 1000}).envelope.data.items if a.declared]
    held = next(n for n in names if n.startswith("Assets:"))
    pay = next(n for n in names if n.startswith(("Assets:", "Liabilities:")) and n != held)
    buy = {
        "date": "2026-11-22",
        "narration": "Lot by S1013",
        "postings": [
            {
                "account": held,
                "units": "3",
                "commodity": "LOTX",
                "cost": {"form": "{}", "per": "10.00", "currency": "USD", "date": "2026-11-01"},
            },
            {"account": pay, "units": "-30.00", "commodity": "USD"},
        ],
    }
    plan = call(copy, "transactions.propose_changes", key, {"steps": [{"action": {"kind": "add", "transaction": buy}}]})
    saved(copy, key, plan.envelope.data)
    page = call(copy, "transactions.list", key, {"limit": 200, "text": "Lot by S1013"}).envelope.data
    [lot] = page.items
    assert lot.postings[0].cost_written.date == "2026-11-01"
    fix = {
        "scope": {"kind": "targets", "targets": [ref(lot)]},
        "action": {"kind": "posting", "source_index": 0, "set": {"cost": {"form": "{}", "per": "12.00"}}},
    }
    plan = call(copy, "transactions.propose_changes", key, {"steps": [fix]}).envelope.data
    saved(copy, key, plan)
    text = b"".join(ledger_bytes(tmp_path / "Demo").values()).decode()
    assert "3 LOTX {12.00 USD, 2026-11-01}" in text
    assert "{10.00 USD" not in text
