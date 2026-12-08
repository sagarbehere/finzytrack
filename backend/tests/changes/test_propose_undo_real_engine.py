"""`changes.propose_undo` end to end: the composition root's container, the real engine's `data.undo`, a demo copy
marked as a test copy (S0267, S-W2 part W2c, BL-0452; shared-layer §3.3; ADR-0014 as amended, ADR-0074; INV-13,
INV-01).

Changes are applied through `transactions.add` and `changes.apply`; the changes this build cannot make yet (an edit of
an entry, an undo with its `undoes`, a deletion: M4 and W2d) are written by the test as Finzytrack would: the file's
new bytes and the change's records in the trail, with the real hashes and splices. Then `workspace.version` rebuilds
the mirror (the focus check), and the undo is proposed. The engine refuses `changed_outside` for any break of the
hash chain, so a plan here also proves W2c sent every later record, in order (S0262 round 2, V2-1).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app import main
from app.domain.errors import DomainError
from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.trail_files import TrailFiles
from app.platform.engine import PreviewSplice
from app.platform.errors import ErrorCode
from app.platform.trail import OutcomeRecord, RecordedFile
from app.workspaces import containers
from tests.changes.test_apply_real_engine import dinner, marked
from tests.ops.test_operations_real_engine import call, ledger_bytes, stopped
from tests.platform.test_trail import pending

pytestmark = [
    pytest.mark.needs_process_control,
    pytest.mark.inv("INV-13"),
    pytest.mark.inv("INV-01"),
    pytest.mark.op("changes.propose_undo"),
]

AT = datetime(2026, 12, 8, 10, 0, tzinfo=UTC)


@pytest.fixture
def copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[main.UserContainer]:
    container = marked(tmp_path, monkeypatch)
    try:
        yield container
    finally:
        stopped(container)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Ws:
    """The open test copy: apply, craft and propose."""

    def __init__(self, copy: main.UserContainer, tmp: Path) -> None:
        key = copy.current_workspace().key
        assert key is not None
        self.copy, self.key, self.folder = copy, key, tmp / "Demo"
        self.activity = tmp / "local" / "local" / key / "activity"
        self.trail = TrailFiles(AppFolder.of(tmp / "local"))
        self.n = 0

    def apply(self, narration: str) -> tuple[str, str]:
        """Add a dinner through the product; its change id and the file it went to."""
        before = ledger_bytes(self.folder)
        plan = call(self.copy, "transactions.add", self.key, dinner(self.copy, self.key, narration=narration))
        data = plan.envelope.data
        args = {"plan_id": data.plan_id, "preview_hash": data.preview_hash}
        applied = call(self.copy, "changes.apply", self.key, args).envelope.data
        assert applied.status == "applied"
        after = ledger_bytes(self.folder)
        [path] = [p for p in after if after[p] != before.get(p)]
        call(self.copy, "workspace.version", self.key, {})  # waits for the save's rebuild
        return applied.change_id, path

    def craft(self, path: str, splice: PreviewSplice, *, undoes: tuple[str, ...] = ()) -> str:
        """Make one change to `path` as Finzytrack would: the new bytes, its pending and outcome records."""
        file = Path(path)
        old = file.read_bytes()
        text = old.decode()
        assert text[splice.start : splice.end] == splice.old
        new = (text[: splice.start] + splice.new + text[splice.end :]).encode()
        self.n += 1
        change_id = f"0193a8f0-0000-7abc-8def-{self.n:012d}"
        seq = 1 + max(json.loads(p.read_bytes())["seq"] for p in self.activity.glob("*.pending.json"))
        record = pending(
            change_id=change_id,
            seq=seq,
            workspace=self.key,
            at=AT,
            files=(RecordedFile(path, sha(old), sha(new), (splice,)),),
            undoes=undoes,
            summary="Undo 1 change." if undoes else "Edit 1 transaction.",
        )
        file.write_bytes(new)
        self.trail.write_pending(self.key, record)
        self.trail.write_outcome(self.key, OutcomeRecord(change_id, AT, "applied", None))
        call(self.copy, "workspace.version", self.key, {})  # the focus check sees the file and rebuilds
        return change_id

    def propose(self, change_id: str) -> Any:
        return call(self.copy, "changes.propose_undo", self.key, {"change_id": change_id}).envelope.data

    def refused(self, change_id: str) -> tuple[str, Any]:
        with pytest.raises(DomainError) as e:
            self.propose(change_id)
        return e.value.code, e.value.details

    def apply_refused(self, plan: Any) -> str:
        """`changes.apply` naming the undo's plan: refused until W2d records `undoes` (S0267 round 1, V1); its code."""
        args = {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash}
        with pytest.raises(DomainError) as e:
            call(self.copy, "changes.apply", self.key, args)
        return e.value.code

    def records(self) -> list[str]:
        return sorted(p.name for p in self.activity.iterdir())


@pytest.fixture
def ws(copy: main.UserContainer, tmp_path: Path) -> Ws:
    return Ws(copy, tmp_path)


@pytest.mark.cap("CAP-DATA-UNDO")
def test_undoing_a_dinner_with_a_later_lunch_after_it_removes_exactly_the_dinner(ws: Ws) -> None:
    before = ledger_bytes(ws.folder)
    first, path = ws.apply("Dinner")
    with_dinner = ledger_bytes(ws.folder)[path]
    second, path2 = ws.apply("Lunch")
    assert path2 == path
    after = ledger_bytes(ws.folder)
    plan = ws.propose(first)
    assert ledger_bytes(ws.folder) == after  # a propose writes nothing
    assert plan.undoing.change_id == first
    assert plan.summary == "Undo 1 change."
    deltas = {(d.account, d.commodity): d.delta for d in plan.net_effect}
    spend, pay = (p["account"] for p in dinner(ws.copy, ws.key)["postings"])
    assert deltas == {(spend, "USD"): "-45.00", (pay, "USD"): "45.00"}
    removed = [ln[1:] for h in plan.diff[0].hunks for ln in h.split("\n") if ln.startswith("-") and ln[1:]]
    added = with_dinner[len(before[path]) :].decode()
    assert any("Dinner" in ln for ln in removed)
    assert not any("Lunch" in ln for ln in removed)
    assert [ln for ln in added.splitlines() if ln.strip()] == [ln.rstrip("\r") for ln in removed if ln.strip()]
    # S0267 round 1, V1: applying it is refused until W2d records `undoes` (BL-0453 saves it again and checks that
    # exactly the dinner's bytes go)
    assert ws.apply_refused(plan) == ErrorCode.UNDO_APPLY_NOT_YET
    assert ledger_bytes(ws.folder) == after
    assert second  # the lunch stays


def test_bl0452_a_later_edit_of_its_entry_refuses_then_once_undone_the_d8_loop_completes(ws: Ws) -> None:
    """D edits C's entry: undoing C is "undo D first"; after D is undone (U(D)) next to it, undoing C is planned and
    its plan removes exactly C's text (BL-0452's must-pass; S0261 V1's D8 loop). Saving it back to the bytes before C
    is W2d's test (BL-0453): until then the apply is refused (S0267 round 1, V1)."""
    before = ledger_bytes(ws.folder)
    c, path = ws.apply("Dinner")
    text = Path(path).read_bytes().decode()
    at = text.index('"Dinner"', len(before[path].decode()))
    d = ws.craft(path, PreviewSplice(at, at + 8, '"Dinner"', '"Dinner out"', at))
    assert ws.refused(c) == (ErrorCode.CHANGE_TOUCHED_LATER, _later(d))
    ws.craft(path, PreviewSplice(at, at + 12, '"Dinner out"', '"Dinner"', at), undoes=(d,))
    now = ledger_bytes(ws.folder)
    assert now[path] != before[path]
    plan = ws.propose(c)
    removed = "".join(ln[1:] + "\n" for h in plan.diff[0].hunks for ln in h.split("\n") if ln.startswith("-"))
    added_back = "".join(ln[1:] + "\n" for h in plan.diff[0].hunks for ln in h.split("\n") if ln.startswith("+"))
    assert added_back == ""
    assert removed.strip() == now[path].decode()[len(before[path].decode()) :].strip()  # exactly C's text
    assert ws.apply_refused(plan) == ErrorCode.UNDO_APPLY_NOT_YET
    assert ledger_bytes(ws.folder) == now


def test_policy6_a_later_edit_undone_with_another_change_between_is_the_honest_refusal(ws: Ws) -> None:
    """BL-0467's dead end: C, D edits C's entry, E elsewhere in the file, U(D): the engine names D and U(D), neither
    of which can be undone."""
    before = ledger_bytes(ws.folder)
    c, path = ws.apply("Dinner")
    text = Path(path).read_bytes().decode()
    at = text.index('"Dinner"', len(before[path].decode()))
    d = ws.craft(path, PreviewSplice(at, at + 8, '"Dinner"', '"Dinner out"', at))
    ws.craft(path, PreviewSplice(0, 0, "", "; a note\n", 0))
    ud = ws.craft(path, PreviewSplice(at + 9, at + 21, '"Dinner out"', '"Dinner"', at + 9), undoes=(d,))
    code, details = ws.refused(c)
    assert code == ErrorCode.CHANGE_TOUCHED_LATER_UNDONE
    assert set(details.later) <= {d, ud}
    assert details.later


def test_a_file_edited_outside_finzytrack_since_refuses_and_writes_nothing(ws: Ws) -> None:
    c, path = ws.apply("Dinner")
    Path(path).write_bytes(Path(path).read_bytes() + b"; an edit in another editor\n")
    call(ws.copy, "workspace.version", ws.key, {})
    edited = ledger_bytes(ws.folder)
    code, details = ws.refused(c)
    assert code == ErrorCode.CHANGE_CHANGED_OUTSIDE
    assert details.path == path
    assert ledger_bytes(ws.folder) == edited


def test_rt4_an_inverse_whose_text_is_already_gone_is_refused_never_planned(ws: Ws) -> None:
    """S0261 RT-4, BL-0452's must-not-pass: the dinner was removed by an undo whose record was set aside (the trail
    cannot see it); proposing to undo the dinner again is refused, never a second removal."""
    before = ledger_bytes(ws.folder)
    c, path = ws.apply("Dinner")
    added = Path(path).read_bytes().decode()[len(before[path].decode()) :]
    start = len(before[path].decode())
    u = ws.craft(path, PreviewSplice(start, start + len(added), added, "", start), undoes=(c,))
    (ws.activity / f"{u}.pending.json").write_bytes(b"damaged")
    assert call(ws.copy, "changes.set_aside_damaged", ws.key, {}).envelope.data.moved == 1
    code, _ = ws.refused(c)
    assert code == ErrorCode.CHANGE_CHANGED_OUTSIDE
    assert ledger_bytes(ws.folder) == before


def test_a_tie_is_undo_order_unknown(ws: Ws) -> None:
    """ADR-0074: C deletes the file's last entry, then D adds at that very place; undoing C is refused, never placed
    on one side of D's text by a guess."""
    before = ledger_bytes(ws.folder)
    _, path = ws.apply("Dinner")
    start = len(before[path].decode())
    added = Path(path).read_bytes().decode()[start:]
    c = ws.craft(path, PreviewSplice(start, start + len(added), added, "", start))
    ws.craft(path, PreviewSplice(start, start, "", added.replace("Dinner", "Lunch"), start))
    code, details = ws.refused(c)
    assert code == ErrorCode.UNDO_ORDER_UNKNOWN
    assert details.path == path


def _later(*ids: str) -> Any:
    from app.platform.errors import ChangeTouchedLaterDetails

    return ChangeTouchedLaterDetails(ids)


@pytest.mark.error_code("UNDO_APPLY_NOT_YET")
def test_an_undo_plan_applied_before_w2d_is_refused_and_records_nothing(ws: Ws) -> None:
    """S0267 round 1, V1 (the verifier's repro): an undo applied through `changes.apply` would be recorded with no
    `undoes`, so W2a would never call C undone and the undo itself could be undone (a redo; INV-13, ADR-0073's
    amendment). Until W2d records `undoes` (BL-0453), the apply is refused before any record or write; C stays
    undoable, and nothing in the trail or the ledger moved."""
    c, _ = ws.apply("Dinner")
    with_dinner = ledger_bytes(ws.folder)
    records = ws.records()
    plan = ws.propose(c)
    assert ws.apply_refused(plan) == ErrorCode.UNDO_APPLY_NOT_YET
    assert ws.apply_refused(plan) == ErrorCode.UNDO_APPLY_NOT_YET  # a repeat too: nothing was claimed
    assert (ledger_bytes(ws.folder), ws.records()) == (with_dinner, records)
    rows = call(ws.copy, "changes.list", ws.key, {}).envelope.data.items
    assert [r.change.change_id for r in rows if r.change] == [c]
    assert ws.propose(c).undoing.change_id == c  # still undoable: never recorded undone by a plain change


def test_a_later_save_between_the_scan_and_the_preview_is_never_planned(
    ws: Ws, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S0267 round 1, V3 / RT-1 (the red team's test, the brief's promised one): a later Finzytrack save lands between
    the propose's trail scan and its preview, so the scan's records do not explain the file's bytes. The propose is
    refused (the chain breaks: an outside edit; or the generation moved), never a plan; the later save's bytes stay."""
    c, path = ws.apply("Dinner")
    original = containers.WorkspaceContainer.undo_scan
    saved: dict[str, Any] = {}

    def scan_then_save(self: Any, change_id: str) -> Any:
        out = original(self, change_id)
        if not saved:
            file = Path(path)
            old = file.read_bytes()
            text = old.decode()
            add = '\n2026-11-20 * "Race" "later"\n  Expenses:Food:Dining  2.00 USD\n  Assets:Bank:Checking\n'
            new = (text + add).encode()
            seq = 1 + max(json.loads(p.read_bytes())["seq"] for p in ws.activity.glob("*.pending.json"))
            later = "0193a8f0-0000-7abc-8def-999999999999"
            splice = PreviewSplice(len(text), len(text), "", add, len(text))
            record = pending(
                change_id=later,
                seq=seq,
                workspace=ws.key,
                at=AT,
                files=(RecordedFile(path, sha(old), sha(new), (splice,)),),
            )
            ws.trail.write_pending(ws.key, record)
            file.write_bytes(new)
            ws.trail.write_outcome(ws.key, OutcomeRecord(later, AT, "applied", None))
            saved["bytes"] = ledger_bytes(ws.folder)
        return out

    monkeypatch.setattr(containers.WorkspaceContainer, "undo_scan", scan_then_save)
    code, _ = ws.refused(c)
    assert code in (ErrorCode.CHANGE_CHANGED_OUTSIDE, ErrorCode.WORKSPACE_NOT_READY)
    assert ledger_bytes(ws.folder) == saved["bytes"]  # the bytes after the later save, untouched by the propose
