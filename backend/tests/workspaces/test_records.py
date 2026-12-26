"""The record a plan's apply writes, measured at the propose (S0268 round 1, F5; `app.workspaces.records`): the
preview's list of entries is kept only while the change's record, written with it, stays within
`trail.MAX_RECORD_BYTES` less the room the apply may still add (owner, 2026-12-08, policy 3: "the save never fails
because of the list"); over it there is no list, never a cut one."""

from __future__ import annotations

import dataclasses
import json
from datetime import UTC, datetime

import pytest

from app.platform.callers import Caller
from app.platform.engine import PreviewDelta, PreviewEntry, PreviewError, PreviewOld, PreviewPosting, PreviewSplice
from app.platform.plans import Binding, PlanId, PlannedFile, WritePlan, new_plan
from app.platform.trail import MAX_RECORD_BYTES, MAX_SEQ, PendingRecord, encode_pending
from app.workspaces import records

pytestmark = [pytest.mark.inv("INV-22"), pytest.mark.inv("INV-32")]

T0 = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)
CID = "0193a8f0-1234-7abc-8def-0123456789ab"
PATH = "/L/main.bean"
TEXT = '2026-12-03 * "Shop" "lunch"\n  Expenses:Food  1 USD\n  Assets:Cash\n'
BUDGET = MAX_RECORD_BYTES - records.APPLY_ROOM


def legs(n: int, word: str) -> tuple[PreviewPosting, ...]:
    return tuple(PreviewPosting(f"Expenses:{word}:{i:02d}", f"-{100 + i}.37", "JPY") for i in range(n))


def entry(narration: str, n: int = 2, word: str = "Food", k: int = 0) -> PreviewEntry:
    return PreviewEntry(
        f"{k:064x}",
        "c" * 64,
        "2026-12-03",
        "*",
        "Shop",
        narration,
        (),
        (),
        legs(n, word),
        "changed",
        PreviewOld(("postings",), postings=legs(n, word + "Old")),
    )


def plan(entries: tuple[PreviewEntry, ...] | None, errors: tuple[PreviewError, ...] = ()) -> WritePlan:
    return new_plan(
        plan_id=PlanId("p1"),
        workspace="ws-1",
        root=PATH,
        mutator="txn.add",
        generation=3,
        fingerprint="f",
        files=(PlannedFile(PATH, "a" * 64, "b" * 64, TEXT, (PreviewSplice(0, 0, "", TEXT, 0),)),),
        new_error_keys=tuple(e.key for e in errors),
        made_at=T0,
        binding=Binding(
            op="transactions.add@1",
            proposer=Caller("agent", "Claude", "c1"),
            summary="Rename an account.",
            net_effect=(PreviewDelta("Expenses:Food", "JPY", "1"),),
            entries=entries,
            breaks_reconciled=(),
        ),
        new_errors=errors,
    )


def at_the_bound(over: int) -> WritePlan:
    """A plan whose measured record is `BUDGET + over` bytes: one entry of 16 postings, its narration non-ASCII text
    (6 bytes each as the record writes it, `\\uXXXX`) padded with ASCII to the byte."""
    base = records.measured(plan((entry("", 16),)), "lin-1")
    room = BUDGET + over - base
    cjk, ascii_ = divmod(room, 6)
    p = plan((entry("文" * cjk + "a" * ascii_, 16),))
    assert records.measured(p, "lin-1") == BUDGET + over
    return p


def test_a_list_is_kept_while_its_record_fits_and_never_one_byte_over() -> None:
    assert records.keeps_list(at_the_bound(0), "lin-1")
    assert not records.keeps_list(at_the_bound(1), "lin-1")


def test_a_kept_list_never_makes_the_apply_s_record_pass_its_bound() -> None:
    """What the owner's rule needs: at the bound, the record the apply writes (another applier with a long claimed
    name and thread, every error acknowledged, a real change id, time, journal tag and place) still fits."""
    p = at_the_bound(0)
    applier = Caller("window", "x" * 4000, "y" * 4000)
    written = records.pending_record(
        p,
        change_id=CID,
        workspace=p.workspace,
        lineage="lin-1",
        applier=applier,
        acknowledged=frozenset(p.new_error_keys),
        at=datetime(2026, 12, 9, 10, 0, 0, 123456, tzinfo=UTC),
        journal_tag="s0123456789abcdef-job-0123456789abcdef",
        seq=MAX_SEQ - 1,
    )
    assert len(encode_pending(written)) <= MAX_RECORD_BYTES


def test_the_measure_counts_every_error_the_apply_may_record() -> None:
    """Must not pass: a list that fits only if the new errors' texts are left out (the apply records them when the
    user saves anyway, ADR-0067) is not kept."""
    errors = tuple(
        PreviewError(f"{k:064x}", "BalanceError", "m" * 100_000, PATH, 1, None, None, None) for k in range(40)
    )
    fits = at_the_bound(0)
    p = plan(fits.binding.entries, errors)
    assert not records.keeps_list(p, "lin-1")
    assert records.measured(p, "lin-1") > records.measured(dataclasses.replace(p, new_errors=()), "lin-1")


def test_a_plan_with_no_list_keeps_none() -> None:
    assert records.keeps_list(plan(None), "lin-1")


def test_ten_thousand_entries_are_kept_or_not_by_their_bytes_never_by_their_number() -> None:
    """The verifier's measurement (round 1, F5): 10,000 two-posting entries fit; 10,000 of 20 postings in non-ASCII
    text pass the bound (the count cap of the hand-off kept them, and the save would have failed)."""
    small = tuple(entry("lunch", 2, k=k) for k in range(10_000))
    assert records.keeps_list(plan(small), "lin-1")
    large = tuple(entry("昼食 お弁当", 20, word="食費", k=k) for k in range(10_000))
    assert not records.keeps_list(plan(large), "lin-1")


def test_a_plan_whose_splices_make_no_hunks_keeps_no_list() -> None:
    """A bug of ours (`diff.hunks` raises): no list is kept, never one measured without its diff; the apply refuses
    such a plan as before."""
    p = plan((entry("lunch"),))
    bad = (PreviewSplice(0, 0, "", "zz", 0),)
    broken = dataclasses.replace(p, files=(dataclasses.replace(p.files[0], splices=bad),))
    with pytest.raises(ValueError, match="not where it says"):
        records.measured(broken, "lin-1")
    assert not records.keeps_list(broken, "lin-1")
    assert records.keeps_list(p, "lin-1")


# -- S0276 (S-W2 part W2d, BL-0453): an undo's record names the change it undoes ---------------------------------------

UNDONE = "0193a8f0-1234-7abc-8def-0123456789aa"


def undo_plan(p: WritePlan, undoes: tuple[str, ...] = (UNDONE,)) -> WritePlan:
    """`p` as an undo's plan: its binding names `undoes` (as `changes.propose_undo` binds it)."""
    binding = dataclasses.replace(p.binding, op="changes.propose_undo@1", summary="Undo 1 change.", undoes=undoes)
    return dataclasses.replace(p, mutator="data.undo", binding=binding)


def written(p: WritePlan) -> PendingRecord:
    return records.pending_record(
        p,
        change_id=CID,
        workspace=p.workspace,
        lineage="lin-1",
        applier=p.binding.proposer,
        acknowledged=frozenset(p.new_error_keys),
        at=T0,
        journal_tag="",
        seq=1,
    )


def test_an_undos_record_names_exactly_the_change_its_plans_binding_undoes() -> None:
    """BL-0453 (S0268 round 2, L2): the apply records `undoes` from the plan's binding, which the preview hash binds.
    Must not pass: an undo recorded with `undoes: []` (W2a would read it as a plain change, and it could be undone);
    a plain change recorded with `undoes`."""
    plain = plan((entry("lunch"),))
    assert written(undo_plan(plain)).undoes == (UNDONE,)
    assert written(undo_plan(plain, ("x", "y"))).undoes == ("x", "y")  # whatever the binding names, never more
    assert written(plain).undoes == ()
    assert json.loads(encode_pending(written(undo_plan(plain))))["undoes"] == [UNDONE]


def test_the_measure_counts_the_undoes_the_apply_writes() -> None:
    """The propose's measure and the apply's record are one record (S0268 round 1, F5): an undo's measure counts its
    `undoes`. Must not pass: the measure written without `undoes` while the apply writes it."""
    plain = plan((entry("lunch"),))
    undo = undo_plan(plain)
    assert records.measured(undo, "lin-1") > records.measured(dataclasses.replace(undo, binding=plain.binding), "lin-1")
    measured_record = records.pending_record(
        undo,
        change_id="00000000-0000-7000-8000-000000000000",
        workspace=undo.workspace,
        lineage="lin-1",
        applier=undo.binding.proposer,
        acknowledged=frozenset(undo.new_error_keys),
        at=undo.made_at,
        journal_tag="",
        seq=MAX_SEQ - 1,
    )
    assert records.measured(undo, "lin-1") == len(encode_pending(measured_record))
    assert measured_record.undoes == (UNDONE,)
