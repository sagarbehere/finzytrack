"""`changes.propose_undo` and its apply end to end: the composition root's container, the real engine's `data.undo`, a
demo copy marked as a test copy (S0267, S-W2 part W2c, BL-0452; S0276, W2d, BL-0453; shared-layer §3.3; ADR-0014 as
amended, ADR-0074; INV-13, INV-01).

Changes are applied through `transactions.add` and `changes.apply`, undos through `changes.propose_undo` and
`changes.apply` (S0276); the changes this build cannot make yet (an edit of an entry, a deletion: lane L-A) are
written by the test as Finzytrack would: the file's
new bytes and the change's records in the trail, with the real hashes and splices. Then `workspace.version` rebuilds
the mirror (the focus check), and the undo is proposed. The engine refuses `changed_outside` for any break of the
hash chain, so a plan here also proves W2c sent every later record, in order (S0262 round 2, V2-1).
"""

from __future__ import annotations

import hashlib
import json
import threading
import uuid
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
from app.platform.trail import MAX_RECORD_BYTES, OutcomeRecord, RecordedFile
from app.workspaces import containers
from tests.changes.apply_real_engine_support import dinner, marked
from tests.ops.operations_real_engine_support import LINEAGE, call, ledger_bytes, stopped
from tests.platform.trail_support import pending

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

    def undo(self, plan: Any) -> str:
        """`changes.apply` naming the undo's plan (S0276): saved; the undo's change id, once its rebuild is in."""
        args = {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash}
        applied = call(self.copy, "changes.apply", self.key, args).envelope.data
        assert applied.status == "applied"
        call(self.copy, "workspace.version", self.key, {})  # waits for the save's rebuild
        return applied.change_id

    def apply_refused(self, plan: Any) -> str:
        """`changes.apply` naming the undo's plan, refused: its code."""
        args = {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash}
        with pytest.raises(DomainError) as e:
            call(self.copy, "changes.apply", self.key, args)
        return e.value.code

    def get(self, change_id: str) -> Any:
        return call(self.copy, "changes.get", self.key, {"change_id": change_id}).envelope.data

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
    # S0276 (W2d): the undo saved; exactly the dinner's bytes go, the lunch stays, every other file is untouched
    u = ws.undo(plan)
    now = ledger_bytes(ws.folder)
    assert now[path] == with_dinner[: len(before[path])] + after[path][len(with_dinner) :]
    assert {p: b for p, b in now.items() if p != path} == {p: b for p, b in after.items() if p != path}
    assert second
    # recorded as an undo of the dinner: the dinner reads undone by it, and the undo itself is never undone (INV-13)
    got = ws.get(first)
    assert (got.status, got.undone, got.undone_by, got.undo_refused) == ("applied", True, u, "undone")
    mine = ws.get(u)
    assert (mine.status, mine.change.undoes, mine.undone, mine.undo_refused) == ("applied", [first], False, "an_undo")
    assert ws.refused(u) == (ErrorCode.CHANGE_IS_AN_UNDO, None)
    code, details = ws.refused(first)
    assert (code, details.undone_by) == (ErrorCode.CHANGE_ALREADY_UNDONE, u)
    assert ledger_bytes(ws.folder) == now


def test_bl0452_a_later_edit_of_its_entry_refuses_then_once_undone_the_d8_loop_completes(ws: Ws) -> None:
    """D edits C's entry: undoing C is "undo D first"; after D is undone (U(D)) next to it, undoing C is planned and
    its plan removes exactly C's text (BL-0452's must-pass; S0261 V1's D8 loop); saved, the file is back to its bytes
    before C (S0276, BL-0453)."""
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
    u = ws.undo(plan)
    assert ledger_bytes(ws.folder) == before
    assert ws.refused(u) == (ErrorCode.CHANGE_IS_AN_UNDO, None)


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


def test_s0297_d3_a_change_made_after_an_outside_edit_is_undone_back_to_the_edited_bytes(ws: Ws) -> None:
    """@regression-guard (held on the base; S0297 D3, BL-0490 F2): B saved, the file edited in another editor, then C
    saved: C's `pre_sha` is not B's `post_sha`, rightly. Undoing C must still give back exactly the edited bytes, so
    no check may refuse a change whose `pre_sha` breaks from the record before it (the records cannot tell this from a
    hand edit of the trail). Must not pass: refused, or bytes other than the edited ones."""
    _, path = ws.apply("Dinner")
    Path(path).write_bytes(Path(path).read_bytes() + b"; a note made in another editor\n")
    call(ws.copy, "workspace.version", ws.key, {})
    edited = ledger_bytes(ws.folder)
    c, at = ws.apply("Lunch")
    assert at == path
    records = [json.loads(p.read_bytes()) for p in sorted(ws.activity.glob("*.pending.json"))]
    [b_file] = [f for r in records if r["change_id"] != c for f in r["files"] if f["path"] == path]
    [c_file] = [f for r in records if r["change_id"] == c for f in r["files"]]
    assert c_file["pre_sha"] != b_file["post_sha"]  # the chain before C breaks, rightly
    ws.undo(ws.propose(c))
    assert ledger_bytes(ws.folder) == edited


@pytest.mark.error_code("TRAIL_RECORDS_DAMAGED")
def test_s0297_f1_a_lone_surrogate_in_a_record_is_damaged_end_to_end_and_writes_nothing(ws: Ws) -> None:
    """S0281 round 2 F1 (BL-0490) through the real request encoder and engine: the change's record edited so its
    splice's `old` holds a lone surrogate. Before S0297 the request could not be encoded (a generic fault); now the
    trail reads the record as damaged and the undo refuses, nothing written. Must not pass: any other code."""
    c, path = ws.apply("Dinner")
    record = ws.activity / f"{c}.pending.json"
    value = json.loads(record.read_bytes())
    splice = value["files"][0]["splices"][0]
    splice["old"], splice["end"] = "\ud800", splice["start"] + 1
    record.write_bytes(json.dumps(value).encode())
    before = ledger_bytes(ws.folder)
    assert ws.refused(c) == (ErrorCode.TRAIL_RECORDS_DAMAGED, None)
    assert ledger_bytes(ws.folder) == before
    assert path in before


def test_rt4_an_inverse_whose_text_is_already_gone_is_refused_never_planned(ws: Ws) -> None:
    """S0261 RT-4, BL-0452's must-not-pass: the dinner was removed by an undo whose record was set aside (the trail
    cannot see it); proposing to undo the dinner again is refused, never a second removal."""
    before = ledger_bytes(ws.folder)
    c, path = ws.apply("Dinner")
    added = Path(path).read_bytes().decode()[len(before[path].decode()) :]
    start = len(before[path].decode())
    u = ws.craft(path, PreviewSplice(start, start + len(added), added, "", start), undoes=(c,))
    (ws.activity / f"{u}.pending.json").write_bytes(b"damaged")
    assert (
        call(ws.copy, "changes.set_aside_damaged", ws.key, {"request_id": str(uuid.uuid4())}).envelope.data.moved == 1
    )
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


@pytest.mark.cap("CAP-DATA-UNDO")
def test_the_d8_loop_two_changes_undone_newest_first_are_back_to_the_bytes_before_them(ws: Ws) -> None:
    """S0276 (BL-0453; D8): C then D added; D undone, then C undone, each through `changes.propose_undo` and
    `changes.apply`: the ledger is byte for byte what it was before C; neither undo can be undone."""
    before = ledger_bytes(ws.folder)
    c, _ = ws.apply("Dinner")
    d, _ = ws.apply("Lunch")
    ud = ws.undo(ws.propose(d))
    uc = ws.undo(ws.propose(c))
    assert ledger_bytes(ws.folder) == before
    for u in (ud, uc):
        assert ws.refused(u) == (ErrorCode.CHANGE_IS_AN_UNDO, None)
    assert [ws.get(i).undone_by for i in (c, d)] == [uc, ud]


def test_policy2_two_undo_plans_of_one_change_the_second_is_refused_and_the_bytes_are_the_firsts(ws: Ws) -> None:
    """Policy 2 (a): two undo plans of C, both kept (the toast's and Activity's); the first applied; the second is
    refused by the save's own check (the generation moved, or the gate found the file changed), recorded `not_applied`
    or never recorded; the file holds the first undo's bytes exactly, and C is undone by the first. Never a double
    undo."""
    before = ledger_bytes(ws.folder)
    c, _ = ws.apply("Dinner")
    first, second = ws.propose(c), ws.propose(c)
    u = ws.undo(first)
    assert ledger_bytes(ws.folder) == before
    code = ws.apply_refused(second)
    assert code in (ErrorCode.PREVIEW_STALE, ErrorCode.LEDGER_EXTERNALLY_CHANGED, ErrorCode.WORKSPACE_NOT_READY)
    assert ledger_bytes(ws.folder) == before
    assert ws.get(c).undone_by == u
    rows = call(ws.copy, "changes.list", ws.key, {}).envelope.data.items
    statuses = sorted(r.change.status for r in rows if r.change and r.change.change_id not in (c, u))
    assert statuses in ([], ["not_applied"])


def _at_once(ws: Ws, *plans: Any) -> list[str]:
    """`changes.apply` of each plan, each from its own thread, released together: each one's status or refusal code."""
    results = [""] * len(plans)
    go = threading.Barrier(len(plans))

    def run(i: int) -> None:
        args = {"plan_id": plans[i].plan_id, "preview_hash": plans[i].preview_hash}
        go.wait()
        try:
            results[i] = str(call(ws.copy, "changes.apply", ws.key, args).envelope.data.status)
        except DomainError as e:
            results[i] = str(e.code)

    threads = [threading.Thread(target=run, args=(i,)) for i in range(len(plans))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def test_policy2_two_undo_plans_of_one_change_applied_at_once_save_once(ws: Ws) -> None:
    """Policy 2 (a) through the save gate (S0276 round 1, F1, the verifier's test): two undo plans of C applied at the
    same instant, from two threads, so the second's confirm checks pass before the first's save moves the generation.
    Exactly one is saved; the other is refused by the gate's fingerprint (`LEDGER_EXTERNALLY_CHANGED`), never written
    twice; the file holds the bytes before C exactly and C is undone. Three rounds, each a fresh C."""
    before = ledger_bytes(ws.folder)
    for _ in range(3):
        c, _ = ws.apply("Dinner")
        assert ledger_bytes(ws.folder) != before
        results = _at_once(ws, ws.propose(c), ws.propose(c))
        assert sorted(results) == sorted(["applied", ErrorCode.LEDGER_EXTERNALLY_CHANGED]), results
        assert ledger_bytes(ws.folder) == before
        call(ws.copy, "workspace.version", ws.key, {})  # waits for the save's rebuild
        assert ws.get(c).undone is True
        assert ws.refused(c)[0] == ErrorCode.CHANGE_ALREADY_UNDONE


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


@pytest.mark.error_code("UNDO_TOO_LARGE")
def test_s1060_an_undo_too_large_for_one_record_is_refused_at_its_propose_and_writes_nothing(
    ws: Ws, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S1060 round 1 (RT1-F3, V1): `changes.propose_undo` on the real engine, through a strict dispatcher, with the
    activity-list record's bound lowered below the undo's record: refused `UNDO_TOO_LARGE`, whose next step does not
    ask for parts; no plan kept, no ledger byte changed. With the bound back, the same undo is planned."""
    import dataclasses

    from app.platform.errors import spec_for
    from app.workspaces import records

    c, _ = ws.apply("Dinner")
    plan = ws.propose(c)
    kept = ws.copy.plans.find(ws.key, plan.plan_id)
    assert kept is not None
    bare = records.measured(dataclasses.replace(kept, binding=dataclasses.replace(kept.binding, entries=None)), LINEAGE)
    held = len(ws.copy.plans)
    before = ledger_bytes(ws.folder)
    monkeypatch.setattr(records, "MAX_RECORD_BYTES", records.APPLY_ROOM + bare - 200)  # 200: the time's and id's width
    code, details = ws.refused(c)
    assert (code, details) == (ErrorCode.UNDO_TOO_LARGE, None)
    spec = spec_for(code)
    assert spec is not None
    assert "parts" in spec.next_step
    assert "smaller changes" not in spec.next_step
    assert len(ws.copy.plans) == held
    assert ledger_bytes(ws.folder) == before
    monkeypatch.setattr(records, "MAX_RECORD_BYTES", MAX_RECORD_BYTES)
    assert ws.propose(c).undoing.change_id == c
