"""The record a plan's apply writes, measured at the propose (S0268 round 1, F5; `app.workspaces.records`): the
preview's list of entries is kept only while the change's record, written with it, stays within
`trail.MAX_RECORD_BYTES` less the room the apply may still add (owner, 2026-12-08, policy 3: "the save never fails
because of the list"); over it there is no list, never a cut one."""

from __future__ import annotations

import dataclasses
import json
import re
from datetime import UTC, datetime
from typing import Final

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


# -- S1060 (BL-1137; ADR-0072 amendment of 2026-12-27, T6, D1): a change too large for one record, refused at propose


def listless(over: int) -> WritePlan:
    """A plan with no list whose measured record is `BUDGET + over` bytes: its reason padded with ASCII to the byte
    (one byte each as the record writes it)."""
    bare = plan(None)
    base = records.measured(bare, "lin-1")
    pad = BUDGET + over - base
    p = dataclasses.replace(
        bare, binding=dataclasses.replace(bare.binding, reason="a" * (pad + 2))
    )  # null (4 bytes) -> "a…" (2 + n)
    assert records.measured(p, "lin-1") == BUDGET + over
    return p


def test_a_record_without_its_list_is_too_large_one_byte_over_the_budget_and_never_at_it() -> None:
    """The threshold is the list's own (`MAX_RECORD_BYTES` less `APPLY_ROOM`), on the record's actual bytes. Must not
    pass: a record at the budget refused; one a byte over kept."""
    assert not records.too_large(listless(0), "lin-1")
    assert records.too_large(listless(1), "lin-1")


def test_too_large_reads_the_bound_when_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    """The bound is read at each measure (a test lowers it), as the list's rule reads it."""
    p = plan(None)
    size = records.measured(p, "lin-1")
    monkeypatch.setattr(records, "MAX_RECORD_BYTES", size + records.APPLY_ROOM)
    assert not records.too_large(p, "lin-1")
    monkeypatch.setattr(records, "MAX_RECORD_BYTES", size + records.APPLY_ROOM - 1)
    assert records.too_large(p, "lin-1")


def test_a_plan_that_cannot_be_measured_is_never_called_too_large() -> None:
    """A plan whose splices make no hunks is a bug of ours, not a large change: "too large" would be a false reason
    (the brief's I3); its apply refuses as before."""
    p = plan(None)
    broken = dataclasses.replace(
        p, files=(dataclasses.replace(p.files[0], splices=(PreviewSplice(0, 0, "", "zz", 0),)),)
    )
    assert not records.too_large(broken, "lin-1")


def test_the_measure_is_the_stand_in_record_s_encoded_bytes() -> None:
    """The measure is the bytes the trail's own encoder gives the record the apply builds, with the apply's own
    fields stood in (never an estimate from counts)."""
    p = plan((entry("lunch"),), (PreviewError("e" * 64, "BalanceError", "m", PATH, 1, None, None, None),))
    stand_in = records.stand_in(p, "lin-1")
    assert records.measured(p, "lin-1") == len(encode_pending(stand_in))
    assert (stand_in.change_id, stand_in.journal_tag, stand_in.seq, stand_in.at) == (
        "00000000-0000-7000-8000-000000000000",
        "",
        MAX_SEQ - 1,
        p.made_at,
    )
    assert stand_in.applier == p.binding.proposer
    assert stand_in.acknowledged == tuple(sorted(p.new_error_keys))


APPLY_FIELDS: Final = frozenset(
    {"change_id", "workspace", "lineage", "applier", "acknowledged", "at", "journal_tag", "seq"}
)
"""The fields the apply gives the record and the propose cannot know (the brief's I2): `pending_record`'s keyword
parameters. `workspace` and `lineage` are the plan's own at both (the same open workspace)."""


def test_the_apply_gives_the_record_only_the_fields_the_room_was_derived_for() -> None:
    """Inventory (the brief's I2): a field the apply starts to set must be bounded here before it is added."""
    import inspect

    params = inspect.signature(records.pending_record).parameters
    assert {n for n, q in params.items() if q.kind is inspect.Parameter.KEYWORD_ONLY} == APPLY_FIELDS


def _widest_session() -> int:
    from app.platform.observability.log import SESSION_ID

    m = re.fullmatch(r".*\{\d+,(\d+)\}", SESSION_ID.pattern)
    assert m is not None, SESSION_ID.pattern
    return int(m.group(1))


@pytest.mark.parametrize("who", ["window", "the-proposing-app-renamed"])
def test_the_apply_s_own_additions_stay_within_the_room(who: str) -> None:
    """`APPLY_ROOM` holds the widest the apply's own fields can be, derived from the code's bounds: a uuid7's 36
    characters for the change id; the clock's microseconds (7 bytes) for the time; `<session>-<job>` for the journal
    tag (a session id at most `SESSION_ID`'s width, a job 32 hex: `new_job_name`); the place at its widest; every
    listed error acknowledged (never more); and the applier: the window, or the proposing AI app itself (the
    proposer rule, `may_apply`: the same kind, key and conversation), whose shown name (its key's, at most
    `NAME_MOST` characters) may have changed since, each character at most 12 bytes as the record escapes it (one
    outside the BMP: two `\\uXXXX`). Must not pass: any of these bounds grown past the room."""
    from app.platform.agent_keys import NAME_MOST
    from app.platform.engine_jobs.save import new_job_name, new_session_id

    proposer = Caller("agent", None, "thread-1", "k" * 11)
    p = dataclasses.replace(plan(None), binding=dataclasses.replace(plan(None).binding, proposer=proposer))
    p = dataclasses.replace(p, made_at=datetime(2026, 12, 9, 10, 0, tzinfo=UTC))  # no microseconds: the narrowest
    applier = Caller("window") if who == "window" else Caller("agent", "😀" * NAME_MOST, "thread-1", "k" * 11)
    tag = "s" * _widest_session() + "-" + new_job_name()
    assert len(new_session_id()) <= _widest_session()
    written = records.pending_record(
        p,
        change_id=CID,
        workspace=p.workspace,
        lineage="lin-1",
        applier=applier,
        acknowledged=frozenset(p.new_error_keys),
        at=datetime(2026, 12, 9, 10, 0, 0, 999999, tzinfo=UTC),
        journal_tag=tag,
        seq=MAX_SEQ - 1,
    )
    grown = len(encode_pending(written)) - records.measured(p, "lin-1")
    assert 0 < grown <= records.APPLY_ROOM
