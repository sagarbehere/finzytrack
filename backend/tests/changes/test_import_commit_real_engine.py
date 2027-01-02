"""`import.commit`'s plans through the sidecar's own preview and `changes.apply`, on the real engine (S1538; A-import
I7; INV-01, INV-13, INV-14). The operation that makes its request is I8's (`import.propose_commit`), so the request is
written here as the engine's schema states it.

It is not promoted (`app.workspaces.writes.PROMOTED`, PROCESS.md §10.5): on a real workspace the apply is refused; on a
test copy it is saved, undone whole, and saved again.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app import main
from app.domain.errors import DomainError
from app.platform.errors import ErrorCode
from app.platform.plans import Binding
from app.workspaces import writes
from app.workspaces.containers import PinnedRead
from app.workspaces.writes import Previewed
from tests.changes.apply_real_engine_support import dinner, marked
from tests.ops.operations_real_engine_support import TEST, call, ledger_bytes, started, stopped

pytestmark = [
    pytest.mark.needs_process_control,
    pytest.mark.inv("INV-01"),
    pytest.mark.inv("INV-13"),
    pytest.mark.inv("INV-14"),
    pytest.mark.cap("CAP-IMP-COMMIT"),
]
MUTATOR = "import.commit"
KEYS = ("v1:h:0123456789abcdef", "v1:ofx:F-1")


def key_of(user: main.UserContainer) -> str:
    key = user.current_workspace().key
    assert key is not None
    return key


def lines(user: main.UserContainer) -> dict[str, Any]:
    spend, pay = (p["account"] for p in dinner(user, key_of(user))["postings"])
    return {
        "drafts": [
            {
                "date": "2026-11-20",
                "txn_date": None,
                "flag": "*",
                "payee": "Corner Bistro",
                "narration": f"line {i}",
                "memo": None,
                "tags": [],
                "links": [],
                "anchor": {"account": pay, "amount": "-4.50", "currency": "USD", "keys": [key]},
                "others": [{"account": spend, "amount": "4.50", "currency": "USD"}],
            }
            for i, key in enumerate(KEYS)
        ]
    }


def preview(user: main.UserContainer, request: dict[str, Any]) -> Previewed | DomainError:
    call(user, "workspace.version", key_of(user), {})  # waits for the last save's rebuild
    ws = user.workspace(key_of(user))
    assert ws is not None
    pinned = ws.pinned()
    assert isinstance(pinned, PinnedRead), pinned
    number = pinned.number
    assert number is not None
    binding = Binding(op="import.propose_commit@1", proposer=TEST, reason="the November statement", summary="2 lines")
    return ws.preview(number, MUTATOR, request, binding=binding)


def planned(user: main.UserContainer, request: dict[str, Any]) -> Previewed:
    out = preview(user, request)
    assert isinstance(out, Previewed), out
    return out


def apply(user: main.UserContainer, plan_id: str, preview_hash: str) -> Any:
    args = {"plan_id": plan_id, "preview_hash": preview_hash}
    return call(user, "changes.apply", key_of(user), args).envelope.data


def test_on_a_real_ledger_an_import_is_refused_until_it_is_promoted(tmp_path: Path) -> None:
    assert MUTATOR not in writes.PROMOTED
    user = started(tmp_path)
    try:
        before = ledger_bytes(tmp_path / "Demo")
        plan = planned(user, lines(user))
        with pytest.raises(DomainError) as refused:
            apply(user, plan.plan_id, plan.preview_hash)
        assert refused.value.code == ErrorCode.UNPROMOTED_MUTATOR_ON_REAL_LEDGER
        assert ledger_bytes(tmp_path / "Demo") == before
    finally:
        stopped(user)


def test_on_a_test_copy_an_import_is_saved_once_undone_whole_and_saved_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = marked(tmp_path, monkeypatch)
    folder = tmp_path / "Demo"
    try:
        before = ledger_bytes(folder)
        request = lines(user)
        plan, twin = planned(user, request), planned(user, request)
        applied = apply(user, plan.plan_id, plan.preview_hash)
        assert applied.status == "applied"
        after = ledger_bytes(folder)
        added = b"".join(after.values()).count(b"import-key") - b"".join(before.values()).count(b"import-key")
        assert added == len(KEYS)
        with pytest.raises(DomainError):  # BL-0014: the same import confirmed from a second plan
            apply(user, twin.plan_id, twin.preview_hash)
        again = preview(user, request)
        assert isinstance(again, DomainError)  # its own code comes with I8
        assert again.code == ErrorCode.WRITE_REFUSED_CHECK_FAILED
        assert ledger_bytes(folder) == after

        undo = call(user, "changes.propose_undo", key_of(user), {"change_id": applied.change_id}).envelope.data
        assert apply(user, undo.plan_id, undo.preview_hash).status == "applied"
        assert ledger_bytes(folder) == before
        plan = planned(user, request)
        assert apply(user, plan.plan_id, plan.preview_hash).status == "applied"
        assert ledger_bytes(folder) == after
    finally:
        stopped(user)
