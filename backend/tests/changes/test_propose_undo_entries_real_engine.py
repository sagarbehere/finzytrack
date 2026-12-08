"""The Undo preview's transaction list (S0267, S-W2 part W2c; policy 8, owner, 2026-12-08: "Engine lists every plan's
entries (Cleanest)"; S-U2 Part A "The preview dialog": the transactions an undo removes under "Removed", those it puts
back under "Added").

The engine half is slice S0268 (lane/engine, BL-0401's engine half): until it merges, protocol v5 answers no entry
list for a plan that removes, so `changes.propose_undo` answers `entries: null` for an undo of an addition. This test
pins the list the window needs and waits for S0268 as a strict xfail (BL-0474): once S0268 merges and W2c maps the
engine's list, it passes, the strict xfail turns the run red, and the merge removes the mark. It carries no INV tag on
purpose: an enforcement file may not switch a test off (`scripts/check_invariants.py`).
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from app import main
from tests.changes.test_apply_real_engine import dinner, marked
from tests.ops.test_operations_real_engine import call, stopped

pytestmark = [pytest.mark.needs_process_control, pytest.mark.op("changes.propose_undo")]


@pytest.fixture
def copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[main.UserContainer]:
    container = marked(tmp_path, monkeypatch)
    try:
        yield container
    finally:
        stopped(container)


@pytest.mark.xfail(strict=True, reason="BL-0474: waits for S0268, the engine's entries of a plan that removes")
def test_the_undo_of_an_added_dinner_lists_it_as_removed(copy: main.UserContainer) -> None:
    key = copy.current_workspace().key
    assert key is not None
    plan = call(copy, "transactions.add", key, dinner(copy, key)).envelope.data
    args = {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash}
    change = call(copy, "changes.apply", key, args).envelope.data.change_id
    undo = call(copy, "changes.propose_undo", key, {"change_id": change}).envelope.data
    assert undo.entries is not None
    [entry] = undo.entries
    assert (entry.change, entry.narration, entry.payee) == ("removed", "Dinner", "Corner Bistro")
    assert plan.entries is not None
    assert entry.key_digest == plan.entries[0].key_digest
