"""`transactions.propose_changes` end to end (S1013, A-transactions TS6): the composition root's container, the real
engine and its `txn.batch` producer, a demo copy marked as a test copy (as `tests/changes/test_apply_real_engine.py`;
`txn.batch` is not promoted, TS23).

Spec: B.2.2 (one plan from the window's kept draft: an edit, a delete and an add; `targets` the old → new map), B.2.3
("Saving": the plan's steps are what the user made), TS6's note on costs (S1010: "a cost correction keeps the lot's
date"), INV-13 (only `changes.apply` writes). The ledger's bytes are read back after each save.
"""

from __future__ import annotations

import functools
import threading
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app import main
from app.domain.errors import DomainError
from app.platform.adapters.app_folder import AppFolder
from app.platform.errors import ErrorCode, TransactionDetails
from app.platform.plans import PlanPolicy, PlanStore
from tests.changes.apply_real_engine_support import marked
from tests.ops.operations_real_engine_support import DEADLINE, ENGINE_VENV, call, ledger_bytes, no_log, stopped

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


# -- S1013 round 1: a saved draft is never saved twice (RT-1, RT-2), the summary (V1), the targets' ids (V2) ---------

MARK = "Dup by round 1"


def restarted(tmp_path: Path) -> main.UserContainer:
    """The same app folders and workspace, a new run's container (its plan store is new)."""
    data, cache, books = tmp_path / "local", tmp_path / "cache", tmp_path / "Demo"
    folders = ["--app-local-data", str(data), "--app-cache", str(cache)]
    args = main.parse_args([*folders, "--workspace", str(books), "--engine-venv", str(ENGINE_VENV)])
    container = main.build_user_container(args, AppFolder.of(args.app_local_data), no_log, "9.9.9-test")
    container.boot.start(container.jobs.start(hold_window=True))
    end = time.monotonic() + DEADLINE
    tick = threading.Event()
    while container.current_workspace().key is None and time.monotonic() < end:
        tick.wait(0.05)
    assert container.current_workspace().key is not None
    return container


def add_step(user: main.UserContainer, key: str, narration: str = MARK) -> dict[str, Any]:
    names = [a.name for a in call(user, "accounts.list", key, {"limit": 1000}).envelope.data.items if a.declared]
    spend = next(n for n in names if n.startswith("Expenses:"))
    pay = next(n for n in names if n.startswith(("Assets:", "Liabilities:")))
    new = {
        "date": "2026-11-21",
        "payee": "Round Shop",
        "narration": narration,
        "postings": [{"account": spend, "units": "7.25", "commodity": "USD"}, {"account": pay}],
    }
    return {"action": {"kind": "add", "transaction": new}}


def copies(tmp_path: Path) -> int:
    return b"".join(ledger_bytes(tmp_path / "Demo").values()).decode().count(f'"{MARK}"')


def proposed_draft(user: main.UserContainer, key: str) -> tuple[str, Any]:
    staged = call(
        user, "transactions.drafts.stage", key, {"request_id": str(uuid.uuid4()), "append": [add_step(user, key)]}
    )
    d = staged.envelope.data
    plan = call(user, "transactions.propose_changes", key, {"draft_id": d.draft_id, "expected_revision": d.revision})
    return d.draft_id, plan.envelope.data


def again(user: main.UserContainer, key: str, draft_id: str) -> DomainError:
    revision = call(user, "transactions.drafts.get", key, {"draft_id": draft_id}).envelope.data.draft.revision
    with pytest.raises(DomainError) as refused:
        call(user, "transactions.propose_changes", key, {"draft_id": draft_id, "expected_revision": revision})
    return refused.value


@pytest.mark.error_code("DRAFT_UNSETTLED")
def test_r1_a_saved_drafts_adds_are_never_proposed_again_after_a_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S1013 round 1, RT-2 (High); round 2, the owner's policy A ("a proposed draft is final"): after a restart the
    plan is not this run's to tell, so the draft is `DRAFT_UNSETTLED` and only its discard ends it. Must not pass: a
    second plan of the same add."""
    user = marked(tmp_path, monkeypatch)
    try:
        key = user.current_workspace().key
        assert key is not None
        draft_id, plan = proposed_draft(user, key)
        saved(user, key, plan)
        assert again(user, key, draft_id).code == ErrorCode.DRAFT_SAVED  # the same run
    finally:
        stopped(user)
    user = restarted(tmp_path)
    try:
        key = user.current_workspace().key
        assert key is not None
        assert again(user, key, draft_id).code == ErrorCode.DRAFT_UNSETTLED
        assert copies(tmp_path) == 1
        args = {"request_id": str(uuid.uuid4()), "draft_id": draft_id}
        assert call(user, "transactions.drafts.discard", key, args).envelope.data.last_save == "unknown"
    finally:
        stopped(user)


def test_r1_a_saved_drafts_adds_are_never_proposed_again_once_the_store_forgot_the_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RT-1 (High): the plan store remembers `max_used` taken plans (here 1, standing for 256 later applies)."""
    monkeypatch.setattr(main, "PlanStore", functools.partial(PlanStore, policy=PlanPolicy(max_used=1)))
    user = marked(tmp_path, monkeypatch)
    try:
        key = user.current_workspace().key
        assert key is not None
        draft_id, plan = proposed_draft(user, key)
        saved(user, key, plan)
        other = call(user, "transactions.propose_changes", key, {"steps": [add_step(user, key, "Other round 1")]})
        saved(user, key, other.envelope.data)
        assert again(user, key, draft_id).code == ErrorCode.DRAFT_UNSETTLED  # the store forgot it: never free
        assert copies(tmp_path) == 1
    finally:
        stopped(user)


def test_r1_the_summary_counts_only_what_the_plan_changes(copy: main.UserContainer) -> None:
    """V1: a step that sets a narration to its own value changes nothing; the summary counts the engine's entries."""
    key = copy.current_workspace().key
    assert key is not None
    first, second = plain_blocks(copy, key)[:2]
    steps = [
        {
            "scope": {"kind": "targets", "targets": [ref(first)]},
            "action": {"kind": "set", "field": "narration", "value": first.narration},
        },
        {
            "scope": {"kind": "targets", "targets": [ref(second)]},
            "action": {"kind": "set", "field": "narration", "value": "Edited by V1"},
        },
    ]
    plan = call(copy, "transactions.propose_changes", key, {"steps": steps}).envelope.data
    assert plan.summary == "Change 1 transaction."


def test_r1_a_twins_id_is_never_told_wrong(copy: main.UserContainer) -> None:
    """V2: twins `h` and `h-1`; deleting `h` and tagging `h-1` leaves the survivor with id `h`. `targets` tells it
    absent or exactly as the list then answers it."""
    key = copy.current_workspace().key
    assert key is not None
    twin = add_step(copy, key, "Twin by round 1")
    saved(copy, key, call(copy, "transactions.propose_changes", key, {"steps": [twin, twin]}).envelope.data)
    twins = call(copy, "transactions.list", key, {"limit": 200, "text": "Twin by round 1"}).envelope.data.items
    a, b = sorted(twins, key=lambda t: len(t.id))
    assert b.id == f"{a.id}-1"
    steps = [
        {"scope": {"kind": "targets", "targets": [ref(a)]}, "action": {"kind": "delete"}},
        {"scope": {"kind": "targets", "targets": [ref(b)]}, "action": {"kind": "tags", "add": ["r1"]}},
    ]
    plan = call(copy, "transactions.propose_changes", key, {"steps": steps}).envelope.data
    assert plan.targets is not None
    told = {m.old.id: m.new for m in plan.targets}[b.id]
    assert told is not None
    saved(copy, key, plan)
    [left] = call(copy, "transactions.list", key, {"limit": 200, "text": "Twin by round 1"}).envelope.data.items
    assert told.id is None or told.id == left.id
    assert told.key_digest == left.key_digest


# -- the posting editor's former refusals at the save, on the real engine (S1074 fix rounds 2 and 3; the owner's "2",
# 2026-12-31 and 2027-01-01: edits are kept at once and the server judges them at the save). The engine refuses a
# negative price, zero units under `@@` and units left out under `@@` (its read-back), and the propose names the
# transaction it refuses (`TRANSACTION_NOT_READ`), never the other one the draft changes;
# the draft stays as it was and takes the next step. Beancount's booking errors (zero units with a cost, a negative
# cost of one unit) and a `{{}}` with no amount are planned, with Beancount's errors as advice ("Save anyway?",
# ADR-0067).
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
WORDS: dict[str, str] = {
    "a negative price": "A price cannot be negative.",
    "zero units under a total price": "A total price or cost cannot be spread over zero units.",
    "units left out under a total price": "A total price (@@) or a cost needs the units written.",
}
"""S1079 (BL-1195): the engine states why for each, and the refusal names the transaction with those words."""
PLANNED: dict[str, dict[str, Any]] = {
    "zero units with a cost (Beancount's error: advice)": {
        "set": {"units": "0", "cost": {"form": "{}", "per": "10", "currency": "EUR"}}
    },
    "a negative cost of one unit (Beancount's error: advice)": {
        "set": {"cost": {"form": "{}", "per": "-5", "currency": "EUR"}}
    },
    "a total cost with no amount": {"set": {"cost": {"form": "{{}}", "currency": "EUR"}}},
}


def posting_step(block: Any, part: dict[str, Any]) -> dict[str, Any]:
    return {
        "scope": {"kind": "targets", "targets": [ref(block)]},
        "action": {"kind": "posting", "source_index": 0, **part},
    }


@pytest.mark.inv("INV-22")
def test_the_editors_former_refusals_at_the_save_name_the_step_or_plan_with_advice(
    copy: main.UserContainer, tmp_path: Path
) -> None:
    key = copy.current_workspace().key
    assert key is not None
    first, second = plain_blocks(copy, key)[:2]
    fine = {
        "scope": {"kind": "targets", "targets": [ref(second)]},
        "action": {"kind": "set", "field": "narration", "value": "Fine"},
    }
    before = ledger_bytes(tmp_path / "Demo")
    for name, part in REFUSED.items():
        staged = call(
            copy,
            "transactions.drafts.stage",
            key,
            {"request_id": str(uuid.uuid4()), "append": [fine, posting_step(first, part)]},
        ).envelope.data
        bad = staged.added[1]
        with pytest.raises(DomainError) as e:
            call(
                copy,
                "transactions.propose_changes",
                key,
                {"draft_id": staged.draft_id, "expected_revision": staged.revision},
            )
        # the transaction the engine refuses, named with its date, payee and narration as the mirror holds them
        assert e.value.code == ErrorCode.TRANSACTION_NOT_READ, name
        details = e.value.details
        assert isinstance(details, TransactionDetails), name
        assert (details.target.id, details.target.content_hash) == (first.id, first.content_hash), name
        assert (details.date, details.payee, details.narration) == (str(first.date), first.payee, first.narration), name
        assert [(i.path, i.message) for i in e.value.issues] == [("", WORDS[name])], name  # S1079: why, in words
        # the draft stays and takes the next step: the user fixes the cell and saves again
        again = call(
            copy,
            "transactions.drafts.stage",
            key,
            {
                "request_id": str(uuid.uuid4()),
                "draft_id": staged.draft_id,
                "expected_revision": staged.revision,
                "remove": [bad],
            },
        ).envelope.data
        plan = call(
            copy,
            "transactions.propose_changes",
            key,
            {"draft_id": staged.draft_id, "expected_revision": again.revision},
        ).envelope.data
        assert plan.plan_id, name
        call(copy, "transactions.drafts.discard", key, {"request_id": str(uuid.uuid4()), "draft_id": staged.draft_id})
    for name, part in PLANNED.items():
        plan = call(copy, "transactions.propose_changes", key, {"steps": [posting_step(first, part)]}).envelope.data
        assert plan.new_errors, name  # Beancount's errors: the review asks "Save anyway?"
    assert ledger_bytes(tmp_path / "Demo") == before  # nothing written (INV-13)
