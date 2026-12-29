"""The Undo preview's transaction list (S0267, S-W2 part W2c; policy 8, owner, 2026-12-08: "Engine lists every plan's
entries (Cleanest)"; S-U2 Part A "The preview dialog": the transactions an undo removes under "Removed", those it puts
back under "Added").

The engine half is slice S0268 (BL-0401's engine half, protocol v6), merged into next; `app.ops.proposal.
proposal_from` answers each entry with the engine's `change` (BL-0474). This test pins the list the window needs
through the real engine: the undo of an added dinner lists it once, `removed`, under the key the add listed.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from app import main
from tests.changes.apply_real_engine_support import dinner, marked
from tests.ops.operations_real_engine_support import call, stopped

pytestmark = [pytest.mark.needs_process_control, pytest.mark.op("changes.propose_undo")]


@pytest.fixture
def copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[main.UserContainer]:
    container = marked(tmp_path, monkeypatch)
    try:
        yield container
    finally:
        stopped(container)


def test_the_undo_of_an_added_dinner_lists_it_as_removed(copy: main.UserContainer) -> None:
    key = copy.current_workspace().key
    assert key is not None
    plan = call(copy, "transactions.add", key, dinner(copy, key)).envelope.data
    args = {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash}
    change = call(copy, "changes.apply", key, args).envelope.data.change_id
    call(copy, "workspace.version", key, {})  # waits for the save's rebuild; else WORKSPACE_NOT_READY
    undo = call(copy, "changes.propose_undo", key, {"change_id": change}).envelope.data
    assert undo.entries is not None
    [entry] = undo.entries
    assert (entry.change, entry.narration, entry.payee) == ("removed", "Dinner", "Corner Bistro")
    assert plan.entries is not None
    assert entry.key_digest == plan.entries[0].key_digest
