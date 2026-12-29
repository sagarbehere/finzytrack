"""Applying a kept plan with its record in the activity trail (`app.workspaces.applies`; S0238; shared-layer §2.4 item
4, §3.1, §3.2; ADR-0073 decision 3; INV-13, INV-01, INV-22; BL-0013, BL-0268), over the fake engine with a real
scheduler (`tests/workspaces/test_writes.py`'s rig) and an in-memory trail.

Written from the spec: the confirm's checks run as they are; a change id is allocated and claimed; in the save job,
after the plan is taken, the pending record is written **before** the save, and a failed pending write saves nothing
(`TRAIL_UNAVAILABLE`); the outcome is recorded at the job's end; the answer is `{change_id, status}`; a repeat apply
answers the same change's id and status, never a blind "succeeded" (T1); `changes.get`'s status follows the module's
rule. Each must-not-pass case shows that no `save` reached the engine (the save is the only op that writes a ledger
file) and what the trail holds.
"""

from __future__ import annotations

import dataclasses
import errno
import json
import os
import random
import threading
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Final, override

import pytest

import app.workspaces.applies as applies_module
from app.changes.operations import answer_of
from app.changes.undone import Undone, undone_of
from app.domain.accounts import AccountKind
from app.domain.errors import DomainError
from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.trail_files import TrailFiles
from app.platform.agent_keys import PER_HOUR_MOST, KeyEntry
from app.platform.callers import Caller
from app.platform.change_limit import ChangesPerHour, PlanRef, Reservation
from app.platform.engine import PreviewDelta, PreviewPosting, PreviewSplice
from app.platform.engine_jobs.preview import NotPrepared
from app.platform.engine_jobs.queue import JobSpec
from app.platform.engine_jobs.save import NotDone, Saved
from app.platform.engine_jobs.scheduler import Done, Failed, JobTicket, WorkResult
from app.platform.errors import (
    AgentChangeLimitDetails,
    ChangeNotSavedDetails,
    EngineStoppedDetails,
    ErrorCode,
    WritesPausedDetails,
    error,
)
from app.platform.plans import Binding, BrokenBalance, PlanId, PlanPolicy, PlanStore, PreviewHash
from app.platform.trail import (
    MAX_SEQ,
    AckedError,
    Newer,
    OldValues,
    OutcomeRecord,
    PendingRecord,
    RecordedDiff,
    RecordedFile,
    ReviewMarks,
    ScannedChange,
    TrailPolicy,
    TrailRead,
    TrailUnavailableError,
    Unreadable,
    encode_outcome,
    encode_pending,
)
from app.workspaces.applies import (
    Applied,
    ChangeMemory,
    ChangeStatus,
    FileChange,
    Listed,
    Summary,
    WorkspaceApplies,
    listed_of,
    no_mark,
    settled_of,
)
from app.workspaces.diff import hunks
from app.workspaces.open_record import OpenedLedger
from app.workspaces.writes import CopyMark, Guard, Kinds, Previewed, submit_preview
from tests.platform.fake_job_engine import BLOCK, Gated
from tests.platform.test_rebuild_job import loaded
from tests.platform.test_trail import pending
from tests.platform.trail_faults import trail_with, unreadable
from tests.workspaces.test_writes import (
    DEADLINE,
    KEY_A,
    MUTATOR,
    SAVED,
    T0,
    W1,
    Rig,
    mark,
    sha,
    threading_wait,
)

pytestmark = [pytest.mark.inv("INV-13"), pytest.mark.inv("INV-01")]

APP_KEY = "AbCdEfGh-_1"  # S1006: an AI app is known by its key's id (design S-K §10)


def key_entry(key_id: str, per_hour: int, may: str = "change") -> KeyEntry:
    """S1008: a key as the list holds it in force (`AgentKeys.in_force`)."""
    return KeyEntry(key_id, "Claude Desktop", may, per_hour, "2026-12-17T00:00:00+00:00", None, None, None, "0" * 64)  # pyright: ignore[reportArgumentType]


OTHER_KEY = "ZyXwVuTs012"
AGENT = Caller("agent", "Claude Desktop", "conv-1", APP_KEY)
WINDOW = Caller("window")
BINDING = Binding(op="transactions.add@1", proposer=AGENT, reason="lunch on Tuesday", summary="Add 1 transaction.")
SPLICE = PreviewSplice(28, 28, "", '2026-01-02 note Assets:Cash "s0117"\n', 28)
NET = [{"account": "Assets:Cash", "commodity": "USD", "delta": "-4.50"}]
ENTRY = {
    "change": "added",
    "key_digest": "d" * 64,
    "content_hash": "c" * 64,
    "date": "2026-01-02",
    "flag": "*",
    "payee": "Cafe",
    "narration": "Lunch",
    "tags": [],
    "links": [],
    "postings": [
        {"account": "Expenses:Food", "amount": "4.50", "commodity": "USD"},
        {"account": "Assets:Cash", "amount": "-4.50", "commodity": "USD"},
    ],
    "old": None,
}


class FakeTrail:
    """The trail's port in memory; each write sees how many saves the engine had run then (the order's proof)."""

    def __init__(self, rig: Rig) -> None:
        self.rig = rig
        self.pending: dict[str, PendingRecord] = {}
        self.outcomes: dict[str, OutcomeRecord] = {}
        self.saves_at: dict[str, int] = {}
        self.fail: set[str] = set()
        self.raise_: set[str] = set()
        self.hold = threading.Event()
        self.hold.set()
        self.unreadable: set[str] = set()
        self.trims: list[tuple[tuple[str, ...], bool]] = []  # S0244: each trim's ids, and whether the lock was held
        self.trim_fails = False
        self.unreadable_outcomes: set[str] = set()
        self.sizes: dict[str, int] = {}  # S0244: each change's record bytes, as the scan tells them
        self.marks: list[tuple[tuple[str, ...], bool]] = []  # S0254: each batch of marks, and whether the lock was held
        self.marks_fail = False
        self.counted: list[tuple[str, ...]] = []  # S0254 round 1: the changes reviewed already, counted under the lock

    def write_pending(self, workspace: str, record: PendingRecord) -> None:
        assert workspace == W1
        self.hold.wait(DEADLINE)
        if "pending" in self.raise_:
            raise RuntimeError  # a bug of ours in the writer
        if "pending" in self.fail:
            raise TrailUnavailableError("ENOSPC")
        self.saves_at["pending"] = self.rig.saves()
        self.pending[record.change_id] = record

    def write_outcome(self, workspace: str, record: OutcomeRecord) -> None:
        if "outcome" in self.fail:
            raise TrailUnavailableError("ENOSPC")
        self.saves_at["outcome"] = self.rig.saves()
        self.outcomes[record.change_id] = record

    def read(self, workspace: str, change_id: str) -> TrailRead:
        if change_id in self.unreadable:
            return TrailRead(Unreadable(), None)
        if change_id in self.unreadable_outcomes:
            return TrailRead(self.pending.get(change_id), Unreadable())
        return TrailRead(self.pending.get(change_id), self.outcomes.get(change_id))

    def scan[T](self, workspace: str, keep: Callable[[ScannedChange], T]) -> tuple[T, ...] | Unreadable:
        ids = sorted(set(self.pending) | set(self.outcomes))
        return tuple(keep(ScannedChange(c, *self._read(c), reviewed=False, size=self.sizes.get(c, 0))) for c in ids)

    def set_aside(self, workspace: str, change_ids: tuple[str, ...]) -> int:
        self.set_aside_asked = (*getattr(self, "set_aside_asked", ()), *change_ids)
        return len(change_ids)

    def set_aside_count(self, workspace: str) -> int | None:
        return 0

    def set_aside_holds(self, workspace: str, change_id: str) -> bool | None:
        return change_id in getattr(self, "set_aside_asked", ())

    def trim(self, workspace: str, change_ids: tuple[str, ...]) -> tuple[int, int]:
        applies: WorkspaceApplies | None = getattr(self.rig, "applies", None)
        self.trims.append((change_ids, applies is not None and applies.memory.records().locked()))
        if self.trim_fails:
            raise TrailUnavailableError("EIO")
        for c in change_ids:
            self.outcomes.pop(c, None)
            self.pending.pop(c, None)
        return len(change_ids), 0

    def mark_reviewed(self, workspace: str, change_ids: tuple[str, ...], reviewed: tuple[str, ...] = ()) -> ReviewMarks:
        applies: WorkspaceApplies | None = getattr(self.rig, "applies", None)
        self.marks.append((change_ids, applies is not None and applies.memory.records().locked()))
        self.counted.append(reviewed)
        if self.marks_fail:
            raise TrailUnavailableError("EACCES")
        return ReviewMarks((*reviewed, *change_ids), ())

    def _read(
        self, change_id: str
    ) -> tuple[PendingRecord | Newer | Unreadable | None, OutcomeRecord | Newer | Unreadable | None]:
        read = self.read(W1, change_id)
        return read.pending, read.outcome


def uuid_like(n: int) -> str:
    """The rig's `n`th id in a uuid7's shape (the trail's change ids must have it: S0240 round 1, RT-3)."""
    return f"0193a8f0-0000-7abc-8def-{n:012d}"


class UuidIds:
    def __init__(self) -> None:
        self.n = 0

    def new_id(self) -> str:
        self.n += 1
        return uuid_like(self.n)


class ApplyRig(Rig):
    def __init__(self, tmp: Path) -> None:
        super().__init__(tmp)
        self.services = dataclasses.replace(self.services, ids=UuidIds())
        self.trail = FakeTrail(self)
        self.memory = ChangeMemory()
        self.marked = mark(self.folder)
        # S1008 (K2): the AI app's key in force, and its changes per hour (a test lowers `per_hour`)
        self.keys: dict[str, KeyEntry] = {APP_KEY: key_entry(APP_KEY, PER_HOUR_MOST)}
        self.now = 1000.0
        self.limit = ChangesPerHour(self.keys.get, lambda: self.now)
        self.applies = WorkspaceApplies(
            self.services, self.trail, self.memory, tmp / "app", tmp / "cache", mark=self.mark_of, limit=self.limit
        )
        self.ledger = OpenedLedger(str(self.main), "lin1")

    def mark_of(self, _key: str) -> CopyMark | None:
        return self.marked

    def answer_v3(self, **kw: Any) -> dict[str, object]:
        fields: dict[str, Any] = {
            "files": [
                {
                    "path": str(self.main),
                    "pre": sha(self.before),
                    "post": sha(self.after),
                    "text": self.after,
                    "pre_size": len(self.before.encode()),
                    "splices": [{"start": 28, "end": 28, "old": "", "new": SPLICE.new, "at": 28}],
                }
            ],
            "net_effect": NET,
            "entries": [ENTRY],
            **kw,
        }
        return self.answer(**fields)

    def propose(
        self,
        answer: dict[str, object] | None = None,
        binding: Binding = BINDING,
        guard: Guard | None = None,
        kinds: Kinds | None = None,
    ) -> Previewed:
        self.engine.scripted["preview"].append(answer if answer is not None else self.answer_v3())
        ticket = submit_preview(
            self.services, self.target, self.generation, MUTATOR, {"edits": []}, binding, guard, kinds
        )
        assert isinstance(ticket, JobTicket)
        out = ticket.wait(DEADLINE)
        assert out is not None
        value = getattr(out, "value", None)
        assert isinstance(value, Previewed), out
        return value

    def apply(
        self,
        p: Previewed,
        *,
        acks: frozenset[str] = frozenset(),
        preview_hash: str | None = None,
        applier: Caller = WINDOW,
    ) -> Applied | DomainError:
        return self.applies.apply(W1, self.ledger, p.plan_id, preview_hash or p.preview_hash, acks, applier)


@pytest.fixture
def rig(tmp_path: Path) -> Iterator[ApplyRig]:
    r = ApplyRig(tmp_path)
    yield r
    r.jobs.close()


def known(applies: WorkspaceApplies, change_id: str, workspace: str = W1) -> ChangeStatus:
    """A change's status that must be known (`changes.get` answers it, not `CHANGE_NOT_FOUND`)."""
    s = applies.status(workspace, change_id)
    assert isinstance(s, ChangeStatus), s
    return s


def code(value: object) -> str:
    assert isinstance(value, DomainError), value
    return value.code


# -- an apply that saves ----------------------------------------------------------------------------------------------


def test_an_apply_records_the_change_before_its_save_and_its_outcome_after(rig: ApplyRig) -> None:
    p = rig.propose()
    rig.script_saved()
    out = rig.apply(p, applier=WINDOW)
    assert isinstance(out, Applied)
    assert out.status == "applied"
    assert rig.saves() == 1
    assert rig.trail.saves_at == {"pending": 0, "outcome": 1}  # pending before the save, outcome after it
    record = rig.trail.pending[out.change_id]
    plan_files = [(str(rig.main), sha(rig.before), sha(rig.after), (SPLICE,))]
    assert [(f.path, f.pre_sha, f.post_sha, f.splices) for f in record.files] == plan_files
    assert (record.proposer, record.applier, record.reason, record.summary) == (
        AGENT,
        WINDOW,
        "lunch on Tuesday",
        "Add 1 transaction.",
    )
    assert (record.op, record.mutator, record.workspace, record.lineage) == ("transactions.add@1", MUTATOR, W1, "lin1")
    assert record.accounts == ("Assets:Cash", "Expenses:Food")
    assert record.net_effect == (PreviewDelta("Assets:Cash", "USD", "-4.50"),)
    assert record.entries is not None
    assert record.entries[0].content_hash == "c" * 64
    assert record.entries[0].postings[0] == PreviewPosting("Expenses:Food", "4.50", "USD")
    assert (record.plan_id, record.preview_hash) == (p.plan_id, p.preview_hash)
    sent = [params for _, op, params in rig.engine.params if op == "save"]
    assert record.journal_tag == f"s1-{sent[0]['job']}"  # the save's own record name (BL-0410 settles by it)
    assert rig.trail.outcomes[out.change_id] == OutcomeRecord(out.change_id, record.at, "applied", None)
    assert known(rig.applies, out.change_id).status == "applied"


def test_the_record_keeps_what_the_plan_does_to_each_entry_and_its_values_before(rig: ApplyRig) -> None:
    """Protocol v6 (S0268) into format 2: a removed entry is recorded removed (an undo's record never says it added
    what it removed), a changed one changed with its values before. Must not pass: every entry recorded `added`."""
    removed = {**ENTRY, "change": "removed"}
    old = {"changed": ["narration"], "date": None, "flag": None, "payee": None, "narration": "Brunch"}
    changed = {
        **ENTRY,
        "key_digest": "e" * 64,
        "change": "changed",
        "old": {**old, "tags": None, "links": None, "postings": None},
    }
    p = rig.propose(rig.answer_v3(entries=[removed, changed]))
    rig.script_saved()
    out = rig.apply(p, applier=WINDOW)
    assert isinstance(out, Applied)
    record = rig.trail.pending[out.change_id]
    assert record.entries is not None
    assert [(e.change, e.narration) for e in record.entries] == [("removed", "Lunch"), ("changed", "Lunch")]
    assert record.entries[0].old is None
    assert record.entries[1].old == OldValues(("narration",), narration="Brunch")


def test_the_reconciled_balances_the_plan_breaks_are_recorded(rig: ApplyRig) -> None:
    """S0239 (shared-layer §3.1: "`breaks_reconciled`"; ADR-0073: "flagged in the trail"): the pending record holds
    the plan's list, and a plan made with no guard records None ("not checked"), never an empty list."""
    broken = BrokenBalance(KEY_A, "Assets:Cash", "2024-01-10", "USD", "-14.50", "-19.00", "-4.50")
    p = rig.propose(rig.answer_v3(new_errors=(KEY_A,)), guard=lambda _errors: (broken,))
    rig.script_saved()
    out = rig.apply(p, applier=WINDOW, acks=frozenset({KEY_A}))
    assert isinstance(out, Applied), out
    assert rig.trail.pending[out.change_id].breaks_reconciled == (broken,)
    q = rig.propose()
    rig.script_saved()
    unchecked = rig.apply(q, applier=WINDOW)
    assert isinstance(unchecked, Applied), unchecked
    assert rig.trail.pending[unchecked.change_id].breaks_reconciled is None


def test_the_acknowledged_keys_are_recorded(rig: ApplyRig) -> None:
    p = rig.propose(rig.answer_v3(new_errors=(KEY_A,)))
    rig.script_saved()
    out = rig.apply(p, acks=frozenset({KEY_A}))
    assert isinstance(out, Applied)
    assert rig.trail.pending[out.change_id].acknowledged == (KEY_A,)


@pytest.mark.parametrize(
    "applier", [WINDOW, dataclasses.replace(AGENT, client="Renamed since")], ids=["window", "proposer-renamed"]
)
def test_s1060_the_apply_s_record_differs_from_the_propose_s_measure_only_in_the_apply_s_own_fields(
    rig: ApplyRig, applier: Caller
) -> None:
    """S1060 (BL-1137; the brief's I2): the record the apply writes is the record the propose measured
    (`records.stand_in`) but for the fields the apply alone knows, and it is larger by no more than `APPLY_ROOM`.
    Must not pass: the apply writing a field the measure stood in otherwise (a new field of its own, or a plan field
    changed on the way), which the room was not derived for."""
    from app.workspaces import records

    p = rig.propose(rig.answer_v3(new_errors=(KEY_A,)))
    plan = rig.plans.find(W1, p.plan_id)
    assert plan is not None
    measured = records.stand_in(plan, rig.target.lineage)
    rig.script_saved()
    out = rig.apply(p, applier=applier, acks=frozenset({KEY_A}))
    assert isinstance(out, Applied), out
    written = rig.trail.pending[out.change_id]
    differ = {f.name for f in dataclasses.fields(written) if getattr(written, f.name) != getattr(measured, f.name)}
    assert differ <= {"change_id", "at", "applier", "journal_tag", "seq"}, differ
    assert {"change_id", "journal_tag", "seq"} <= differ  # the stand-ins are never the apply's own values
    assert len(encode_pending(written)) - len(encode_pending(measured)) <= records.APPLY_ROOM


def _widest_rig(rig: ApplyRig) -> None:
    """The rig's own fields of the apply at their widest: the longest session id the app takes."""
    from app.platform.observability.log import SESSION_ID_MOST

    rig.services = dataclasses.replace(rig.services, session="S" * SESSION_ID_MOST)
    rig.applies = dataclasses.replace(rig.applies, services=rig.services)
    rig.clock.at = rig.clock.at.replace(microsecond=0)  # the propose's time with no microseconds: the narrowest


def test_s1060_the_real_apply_s_widest_growth_is_the_derived_one_but_its_place(rig: ApplyRig) -> None:
    """S1060 round 1 (RT1-F1; owner, 2026-12-29: "Measured worst + 4 KiB (Rec.)"): the real apply at its widest (the
    longest session id, a time with microseconds, the proposing app applying with its key renamed to the widest
    name, every error acknowledged) grows the propose's record by `APPLY_GROWTH_MOST` less only its place's digits
    (the stand-in's place is the widest, `MAX_SEQ - 1`); the room is that plus 4 KiB."""
    from app.platform.agent_keys import NAME_MOST
    from app.platform.trail import MAX_SEQ
    from app.workspaces import records

    _widest_rig(rig)
    proposer = dataclasses.replace(AGENT, client=None)
    p = rig.propose(rig.answer_v3(new_errors=(KEY_A,)), binding=dataclasses.replace(BINDING, proposer=proposer))
    plan = rig.plans.find(W1, p.plan_id)
    assert plan is not None
    measured = records.stand_in(plan, rig.target.lineage)
    rig.clock.at = rig.clock.at.replace(microsecond=999999)
    rig.script_saved()
    out = rig.apply(p, applier=dataclasses.replace(proposer, client="😀" * NAME_MOST), acks=frozenset({KEY_A}))
    assert isinstance(out, Applied), out
    written = rig.trail.pending[out.change_id]
    grown = len(encode_pending(written)) - len(encode_pending(measured))
    assert grown == records.APPLY_GROWTH_MOST - (len(str(MAX_SEQ - 1)) - len(str(written.seq)))
    assert records.APPLY_ROOM - records.APPLY_GROWTH_MOST == 4096


def test_s1060_a_change_at_the_budget_is_kept_and_its_widest_apply_fits_the_records_bound(
    rig: ApplyRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S1060 round 1 (RT1-F1, the red team's band case): with the bound set so a change's record is exactly at the
    budget, the propose keeps it and its widest apply writes a record within the bound (the trail writer's rule,
    `write_pending`'s `EFBIG`, applied here); one byte less of bound and the propose refuses it. Must not pass: a room
    too narrow for the apply (the save refused after review) or one that refuses a change the bound holds."""
    from app.platform.agent_keys import NAME_MOST
    from app.platform.trail import TrailUnavailableError
    from app.workspaces import records

    _widest_rig(rig)
    proposer = dataclasses.replace(AGENT, client=None)
    binding = dataclasses.replace(BINDING, proposer=proposer)
    first = rig.propose(rig.answer_v3(entries=None, new_errors=(KEY_A,)), binding=binding)
    plan = rig.plans.find(W1, first.plan_id)
    assert plan is not None
    bound = records.measured(plan, rig.target.lineage) + records.APPLY_ROOM
    monkeypatch.setattr(records, "MAX_RECORD_BYTES", bound)
    real = rig.trail.write_pending

    def bounded(workspace: str, record: PendingRecord) -> None:
        if len(encode_pending(record)) > bound:
            raise TrailUnavailableError("EFBIG")
        real(workspace, record)

    monkeypatch.setattr(rig.trail, "write_pending", bounded)
    p = rig.propose(rig.answer_v3(entries=None, new_errors=(KEY_A,)), binding=binding)  # at the budget: kept
    rig.clock.at = rig.clock.at.replace(microsecond=999999)
    rig.script_saved()
    out = rig.apply(p, applier=dataclasses.replace(proposer, client="😀" * NAME_MOST), acks=frozenset({KEY_A}))
    assert isinstance(out, Applied), out
    assert out.status == "applied"
    assert len(encode_pending(rig.trail.pending[out.change_id])) <= bound
    monkeypatch.setattr(records, "MAX_RECORD_BYTES", bound - 1)
    rig.clock.at = rig.clock.at.replace(microsecond=0)
    rig.engine.scripted["preview"].append(rig.answer_v3(entries=None, new_errors=(KEY_A,)))
    ticket = submit_preview(rig.services, rig.target, rig.generation, MUTATOR, {"edits": []}, binding)
    assert isinstance(ticket, JobTicket)
    done = ticket.wait(DEADLINE)
    assert isinstance(done, Done), done
    assert isinstance(done.value, NotPrepared), done.value
    assert done.value.error.code == ErrorCode.CHANGE_TOO_LARGE


# -- the pending record guards the save -------------------------------------------------------------------------------


@pytest.mark.parametrize("how", ["fail", "raise"])
def test_a_pending_record_that_cannot_be_written_saves_nothing(rig: ApplyRig, how: str) -> None:
    p = rig.propose()
    rig.script_saved()
    (rig.trail.fail if how == "fail" else rig.trail.raise_).add("pending")
    out = rig.apply(p)
    assert code(out) == ErrorCode.TRAIL_UNAVAILABLE
    assert rig.saves() == 0
    assert rig.trail.pending == {}
    assert rig.trail.outcomes == {}
    change_id, _ = rig.plans.change_of(W1, p.plan_id) or ("", "")
    status = known(rig.applies, change_id)
    assert (status.status, status.code) == ("not_applied", ErrorCode.TRAIL_UNAVAILABLE)
    again = rig.apply(p)  # a repeat names the same change, never a second save (T1)
    assert again == Applied(change_id, "not_applied")
    assert rig.saves() == 0


def test_an_outcome_that_cannot_be_written_is_still_told_from_memory(rig: ApplyRig) -> None:
    p = rig.propose()
    rig.script_saved()
    rig.trail.fail.add("outcome")
    out = rig.apply(p)
    assert isinstance(out, Applied)
    assert out.status == "applied"
    assert rig.trail.outcomes == {}
    assert known(rig.applies, out.change_id).status == "applied"
    assert rig.apply(p) == out
    # after a restart (no memory) the pending record alone cannot tell: unknown, never a guess (INV-22)
    fresh = dataclasses.replace(rig.applies, memory=ChangeMemory())
    assert known(fresh, out.change_id).status == "unknown"


# -- what each save answer records ------------------------------------------------------------------------------------


def test_a_save_the_disk_refused_is_recorded_not_applied_with_its_code(rig: ApplyRig) -> None:
    p = rig.propose()
    rig.engine.scripted["save"].append({**SAVED, "outcome": "refused", "reason": "ledger_changed", "unchanged": True})
    out = rig.apply(p)
    assert code(out) == ErrorCode.LEDGER_EXTERNALLY_CHANGED  # the save's own answer, as the confirm's
    ((change_id, outcome),) = rig.trail.outcomes.items()
    assert (outcome.status, outcome.code) == ("not_applied", ErrorCode.LEDGER_EXTERNALLY_CHANGED)
    assert rig.apply(p) == Applied(change_id, "not_applied")  # BL-0268 L2-F4: never "check your ledger" for it
    assert rig.saves() == 1


def test_a_journal_left_open_is_unknown_with_no_outcome_record(rig: ApplyRig) -> None:
    """S0259 (BL-0423, S0244's F-C): an `unknown` ending writes no outcome record (a record is created once, so one
    saying `unknown` could never be settled at the next open); the session's memory tells `unknown`, and on disk the
    pending record alone reads `unknown` until the next open settles it."""
    p = rig.propose()
    rig.engine.scripted["save"].append({**SAVED, "outcome": "not_saved", "reason": "io_error", "open_journal": True})
    out = rig.apply(p)
    assert code(out) == ErrorCode.WRITES_PAUSED
    assert rig.trail.outcomes == {}
    ((cid, _),) = rig.trail.pending.items()
    assert known(rig.applies, cid).status == "unknown"
    assert rig.apply(p) == Applied(cid, "unknown")  # a repeat answers it too, never "not applied"


def test_an_outcome_the_save_could_not_tell_is_unknown_with_no_outcome_record(
    rig: ApplyRig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S0259 (F-C): `CHANGE_OUTCOME_UNKNOWN` (the engine died past its gate and no engine read the disk) writes no
    outcome record; after a restart the pending record alone reads `unknown`."""
    p = rig.propose()

    def cannot_tell(*_a: Any, **_k: Any) -> Any:
        def work(_ctx: Any) -> WorkResult:
            return WorkResult(NotDone(error(ErrorCode.CHANGE_OUTCOME_UNKNOWN)), ran_user_code=False)

        return work

    monkeypatch.setattr(applies_module, "save_work", cannot_tell)
    out = rig.apply(p)
    assert code(out) == ErrorCode.CHANGE_OUTCOME_UNKNOWN
    assert rig.trail.outcomes == {}
    ((cid, _),) = rig.trail.pending.items()
    assert known(rig.applies, cid).status == "unknown"
    restarted = WorkspaceApplies(
        rig.services, rig.trail, ChangeMemory(), tmp_path / "app", tmp_path / "cache", limit=rig.limit
    )
    assert known(restarted, cid).status == "unknown"


@pytest.mark.parametrize(
    ("value", "settled"),
    [
        pytest.param(Saved(published=False), ("applied", None), id="saved"),
        pytest.param(NotDone(error(ErrorCode.CHANGE_OUTCOME_UNKNOWN)), ("unknown", None), id="outcome unknown"),
        pytest.param(
            NotDone(error(ErrorCode.WRITES_PAUSED, WritesPausedDetails("unfinished_save", None))),
            ("unknown", None),
            id="this save's journal left open",
        ),
        pytest.param(
            NotDone(error(ErrorCode.WRITES_PAUSED, WritesPausedDetails("earlier_unfinished", None))),
            ("not_applied", ErrorCode.WRITES_PAUSED),
            id="an earlier save's journal refused it first",
        ),
        pytest.param(
            NotDone(
                error(ErrorCode.CHANGE_NOT_SAVED, ChangeNotSavedDetails("engine_stopped", None, None, None, True, None))
            ),
            ("not_applied", ErrorCode.CHANGE_NOT_SAVED),
            id="not saved",
        ),
        pytest.param(
            NotDone(error(ErrorCode.ENGINE_STOPPED, EngineStoppedDetails(reason="crashed"))),
            ("not_applied", ErrorCode.ENGINE_STOPPED),
            id="before the gate",
        ),
        pytest.param(NotDone(error(ErrorCode.INTERNAL)), ("not_applied", ErrorCode.INTERNAL), id="refused, a bug"),
        pytest.param(None, ("unknown", None), id="no value (a cancel of ours)"),
        pytest.param(object(), ("unknown", None), id="a value of another kind"),
    ],
)
def test_each_save_answer_records_what_it_says(value: object, settled: tuple[str, str | None]) -> None:
    assert settled_of(value) == settled


# -- a repeat, a race, a job that never started -----------------------------------------------------------------------


def test_a_repeat_apply_answers_the_same_change_and_never_saves_again(rig: ApplyRig) -> None:
    p = rig.propose()
    rig.script_saved()
    first = rig.apply(p)
    rig.script_saved()
    assert rig.apply(p) == first
    rig.plans.workspace_closed()  # a retry after a switch away and back
    rig.plans.workspace_opened(W1)
    assert rig.apply(p) == first
    assert rig.saves() == 1


def test_a_repeat_with_another_hash_is_already_confirmed_never_stale(rig: ApplyRig) -> None:
    """S1052 round 1 (M-1; was `PREVIEW_STALE` since S0238): the plan was claimed and saved by the first apply, so a
    request naming it with another hash is told it was already sent to be saved (`unknown`), never "nothing saved:
    preview again", which would invite a second save of the same change."""
    p = rig.propose()
    rig.script_saved()
    assert isinstance(rig.apply(p), Applied)
    assert code(rig.apply(p, preview_hash="0" * 64)) == ErrorCode.PLAN_ALREADY_CONFIRMED


def test_a_second_apply_while_the_first_is_queued_names_the_first(rig: ApplyRig) -> None:
    p = rig.propose()
    busy = JobSpec(kind="bql", workspace=W1, waited_for=True, confirmed=False, owner="user")
    blocker = rig.jobs.submit(busy, lambda ctx: WorkResult(ctx.call("block", {})))
    assert isinstance(blocker, JobTicket)
    threading_wait(lambda: "block" in [op for _, op in rig.engine.calls])
    answers: list[Applied | DomainError] = []
    first = threading.Thread(target=lambda: answers.append(rig.apply(p)))
    first.start()
    threading_wait(lambda: rig.plans.change_of(W1, p.plan_id) is not None)
    change_id, _ = rig.plans.change_of(W1, p.plan_id) or ("", "")
    assert rig.apply(p) == Applied(change_id, "queued")
    assert known(rig.applies, change_id).status == "queued"
    rig.script_saved()
    rig.engine.release()
    first.join(DEADLINE)
    assert answers == [Applied(change_id, "applied")]
    assert rig.saves() == 1


def test_a_change_whose_save_runs_is_pending(rig: ApplyRig) -> None:
    p = rig.propose()
    rig.trail.hold.clear()
    rig.script_saved()
    answers: list[Applied | DomainError] = []
    worker = threading.Thread(target=lambda: answers.append(rig.apply(p)))
    worker.start()
    threading_wait(lambda: rig.plans.change_of(W1, p.plan_id) is not None and rig.plans.find(W1, p.plan_id) is None)
    change_id, _ = rig.plans.change_of(W1, p.plan_id) or ("", "")
    assert known(rig.applies, change_id).status == "queued"  # taken, the record not yet written
    rig.trail.hold.set()
    worker.join(DEADLINE)
    assert answers == [Applied(change_id, "applied")]


def test_a_job_the_queue_refuses_leaves_the_plan_free_and_records_nothing(rig: ApplyRig) -> None:
    p = rig.propose()
    rig.jobs.workspace_closed()
    assert code(rig.apply(p)) == ErrorCode.WORKSPACE_NOT_OPEN
    assert rig.plans.change_of(W1, p.plan_id) is None
    assert rig.plans.find(W1, p.plan_id) is not None
    assert rig.trail.pending == {}
    rig.jobs.workspace_opened(W1)
    rig.script_saved()
    out = rig.apply(p)
    assert isinstance(out, Applied)
    assert out.status == "applied"


def test_a_plan_let_go_before_its_job_started_is_not_applied(rig: ApplyRig) -> None:
    p = rig.propose()
    busy = JobSpec(kind="bql", workspace=W1, waited_for=True, confirmed=False, owner="user")
    blocker = rig.jobs.submit(busy, lambda ctx: WorkResult(ctx.call("block", {})))
    assert isinstance(blocker, JobTicket)
    threading_wait(lambda: "block" in [op for _, op in rig.engine.calls])
    answers: list[Applied | DomainError] = []
    worker = threading.Thread(target=lambda: answers.append(rig.apply(p)))
    worker.start()
    threading_wait(lambda: rig.plans.change_of(W1, p.plan_id) is not None)
    change_id, _ = rig.plans.change_of(W1, p.plan_id) or ("", "")
    rig.plans.workspace_closed()  # the plan is dropped while its job waits
    rig.engine.release()
    worker.join(DEADLINE)
    assert [code(a) for a in answers] == [ErrorCode.PLAN_EXPIRED]
    status = known(rig.applies, change_id)
    assert (status.status, status.code) == ("not_applied", ErrorCode.PLAN_EXPIRED)
    assert rig.trail.pending == {}
    assert rig.saves() == 0


def test_a_generation_moved_since_the_preview_is_stale_in_the_job_and_records_nothing(rig: ApplyRig) -> None:
    p = rig.propose()
    rig.generation += 1
    out = rig.apply(p)
    assert code(out) == ErrorCode.PREVIEW_STALE
    assert rig.trail.pending == {}
    assert rig.saves() == 0
    (change_id, _) = rig.plans.change_of(W1, p.plan_id) or ("", "")
    assert rig.apply(p) == Applied(change_id, "not_applied")


# -- refused before any record (tamper, replay, stale, the guard) -----------------------------------------------------


def test_tamper_and_a_missing_acknowledgement_are_refused_before_any_record(rig: ApplyRig) -> None:
    p = rig.propose(rig.answer_v3(new_errors=(KEY_A,)))
    assert code(rig.apply(p, preview_hash="0" * 64)) == ErrorCode.PREVIEW_STALE
    assert code(rig.apply(p)) == ErrorCode.ACK_REQUIRED
    assert code(rig.apply(p, acks=frozenset({KEY_A, "b" * 64}))) == ErrorCode.ACK_REQUIRED
    assert rig.plans.change_of(W1, p.plan_id) is None
    assert (rig.trail.pending, rig.saves()) == ({}, 0)
    rig.script_saved()
    assert isinstance(rig.apply(p, acks=frozenset({KEY_A})), Applied)  # must pass


def test_a_plan_bound_to_another_reason_is_another_hash(rig: ApplyRig) -> None:
    """The reason is bound (ADR-0033): a hash made without it never applies the plan made with it."""
    p = rig.propose()
    rig.services.plans.workspace_closed()
    rig.services.plans.workspace_opened(W1)
    q = rig.propose(binding=dataclasses.replace(BINDING, reason="another reason"))
    assert q.preview_hash != p.preview_hash
    assert code(rig.apply(q, preview_hash=p.preview_hash)) == ErrorCode.PREVIEW_STALE


def test_an_unknown_plan_is_plan_unknown_and_records_nothing(rig: ApplyRig) -> None:
    fake = Previewed(PlanId("plan-x"), PreviewHash("0" * 64), (), (), 0)
    assert code(rig.apply(fake)) == ErrorCode.PLAN_UNKNOWN
    assert rig.trail.pending == {}


def test_a_real_workspace_is_refused_before_any_record(rig: ApplyRig) -> None:
    p = rig.propose()
    real = dataclasses.replace(rig.applies, mark=no_mark)
    out = real.apply(W1, rig.ledger, p.plan_id, p.preview_hash, frozenset(), WINDOW)
    assert code(out) == ErrorCode.UNPROMOTED_MUTATOR_ON_REAL_LEDGER
    assert (rig.trail.pending, rig.saves(), rig.plans.change_of(W1, p.plan_id)) == ({}, 0, None)


UNDO_BINDING = dataclasses.replace(BINDING, op="changes.propose_undo@1", summary="Undo 1 change.", undoes=("c-0",))


def undo_binding(change_id: str) -> Binding:
    return dataclasses.replace(UNDO_BINDING, undoes=(change_id,))


def applied_change(rig: ApplyRig) -> str:
    """A plain change C, applied: its id."""
    p = rig.propose()
    rig.script_saved()
    out = rig.apply(p)
    assert isinstance(out, Applied), out
    assert out.status == "applied"
    return out.change_id


def undone(rig: ApplyRig, applies: WorkspaceApplies | None = None) -> dict[str, Undone]:
    """W2a's one rule over the list the apply's trail answers (`changes.list`, `changes.get`, the propose)."""
    listed = (applies or rig.applies).listed(W1)
    assert not isinstance(listed, DomainError), listed
    return undone_of(listed)


def test_an_undo_plan_applied_is_recorded_with_undoes_before_its_save_and_reads_its_change_undone(
    rig: ApplyRig,
) -> None:
    """S0276 (BL-0453; S0267 round 1, V1's acceptance): an undo's plan applies through `changes.apply`; its pending
    record, written before the save, names the change it undoes (from the plan's binding), so W2a reads C undone by U,
    and U an undo (never undone: INV-13). Must not pass: the undo recorded with `undoes: []`; the old refusal
    `UNDO_APPLY_NOT_YET`."""
    c = applied_change(rig)
    p = rig.propose(binding=undo_binding(c))
    rig.script_saved()
    out = rig.apply(p)
    assert isinstance(out, Applied), out
    assert out.status == "applied"
    u = out.change_id
    record = rig.trail.pending[u]
    assert record.undoes == (c,)
    assert (record.op, record.summary) == ("changes.propose_undo@1", "Undo 1 change.")
    assert rig.trail.saves_at == {"pending": 1, "outcome": 2}  # U's record before its save (C's save was the first)
    assert rig.trail.outcomes[u].status == "applied"
    assert known(rig.applies, u).status == "applied"
    rule = undone(rig)
    assert rule[c] == Undone(True, u, "undone")
    assert rule[u] == Undone(False, None, "an_undo")
    assert rig.apply(p) == Applied(u, "applied")  # a repeat (a held plan re-sent) answers U's own status


@pytest.mark.parametrize(
    ("new_errors", "acks", "answer"),
    [((KEY_A,), frozenset[str](), ErrorCode.ACK_REQUIRED), ((), frozenset({KEY_A}), ErrorCode.ACK_UNEXPECTED)],
    ids=["a new error not acknowledged", "an acknowledgement where none is listed"],
)
def test_an_undo_plan_goes_through_the_confirms_checks_as_any_plan(
    rig: ApplyRig, new_errors: tuple[str, ...], acks: frozenset[str], answer: ErrorCode
) -> None:
    """S0276: with rule 8 gone, the acknowledgements are asked of an undo's plan as of any (ADR-0067); a refusal
    records nothing, and the plan acknowledged applies."""
    p = rig.propose(rig.answer_v3(new_errors=new_errors), binding=UNDO_BINDING)
    assert code(rig.apply(p, acks=acks)) == answer
    assert (rig.trail.pending, rig.saves(), rig.plans.change_of(W1, p.plan_id)) == ({}, 0, None)
    rig.script_saved()
    out = rig.apply(p, acks=frozenset(new_errors))
    assert isinstance(out, Applied), out
    assert rig.trail.pending[out.change_id].undoes == ("c-0",)


def test_an_undo_refused_before_its_record_leaves_its_change_undoable(rig: ApplyRig) -> None:
    """Neighbour, after an internal error: a bug of ours in the record's writer before U's save: `not_applied`, no
    record, nothing saved, and C still reads not undone (Undo offered again)."""
    c = applied_change(rig)
    p = rig.propose(binding=undo_binding(c))
    rig.trail.raise_.add("pending")
    out = rig.apply(p)
    assert code(out) == ErrorCode.TRAIL_UNAVAILABLE
    assert (len(rig.trail.pending), rig.saves()) == (1, 1)  # C's only
    assert undone(rig)[c] == Undone(False, None, None)


def test_an_undo_whose_save_could_not_tell_reads_its_change_cannot_tell_until_settled(
    rig: ApplyRig, tmp_path: Path
) -> None:
    """Policy 3 (a) (a crash, or a journal left open, mid-undo): U's pending record with no outcome reads C "cannot
    tell" (Undo refused `cannot_tell`, so `CHANGE_NOT_SETTLED`), in this session and after a restart; once the next open
    settles U from its journal entry (an outcome record, `app.workspaces.settling`), C is undone (`.closed`) or
    undoable again (`.resolved`). Must not pass: C read undone, or undoable, while U's outcome is not known."""
    c = applied_change(rig)
    p = rig.propose(binding=undo_binding(c))
    rig.engine.scripted["save"].append({**SAVED, "outcome": "not_saved", "reason": "io_error", "open_journal": True})
    assert code(rig.apply(p)) == ErrorCode.WRITES_PAUSED
    [u] = [i for i in rig.trail.pending if i != c]
    assert rig.trail.pending[u].undoes == (c,)
    assert u not in rig.trail.outcomes
    assert undone(rig)[c] == Undone(None, u, "cannot_tell")
    restarted = WorkspaceApplies(
        rig.services, rig.trail, ChangeMemory(), tmp_path / "app", tmp_path / "cache", limit=rig.limit
    )
    assert undone(rig, restarted)[c] == Undone(None, u, "cannot_tell")
    rig.trail.outcomes[u] = OutcomeRecord(u, AT, "applied", None)  # settled from `.closed`
    assert undone(rig, restarted)[c] == Undone(True, u, "undone")
    rig.trail.outcomes[u] = OutcomeRecord(u, AT, "not_applied", ErrorCode.CHANGE_NOT_SAVED)  # from `.resolved`
    assert undone(rig, restarted)[c] == Undone(False, None, None)


def test_two_undo_plans_of_one_change_the_second_is_refused_by_the_saves_check(rig: ApplyRig) -> None:
    """Policy 2 (a): two undo plans of C, both kept (the toast's and Activity's); the first applied moves the
    published generation (its rebuild), so the second is refused in its job before any record (`PREVIEW_STALE`), never
    a second undo; C stays undone by the first."""
    c = applied_change(rig)
    first = rig.propose(binding=undo_binding(c))
    second = rig.propose(binding=dataclasses.replace(undo_binding(c), reason="pressed again"))
    rig.script_saved()
    one = rig.apply(first)
    assert isinstance(one, Applied), one
    assert one.status == "applied"
    rig.generation += 1  # the first undo's rebuild published
    assert code(rig.apply(second)) == ErrorCode.PREVIEW_STALE
    assert (len(rig.trail.pending), rig.saves()) == (2, 2)  # C and the first undo only
    assert undone(rig)[c] == Undone(True, one.change_id, "undone")


def test_the_memory_names_a_save_of_the_workspace_queued_or_started_before_its_record() -> None:
    """T9 (policy 1 (a)): `ChangeMemory.unrecorded` names the oldest change of the workspace that is queued or started
    (its pending record not yet written, so the trail's scan cannot see it); none once it is `pending` (its record is
    there) or ended, and never another workspace's. Must not pass: a started change not named; a pending or ended one
    named."""
    m = ChangeMemory()
    assert m.unrecorded(W1) is None
    m.queued(W1, "a")
    m.queued("other", "x")
    assert m.unrecorded(W1) == "a"
    assert m.start(W1, "a")
    assert m.unrecorded(W1) == "a"
    m.queued(W1, "b")
    assert m.unrecorded(W1) == "a"
    m.recorded(W1, "a")
    assert m.unrecorded(W1) == "b"
    assert m.end_if_queued(W1, "b", ErrorCode.JOB_CANCELLED)
    assert m.unrecorded(W1) is None
    assert m.unrecorded("other") == "x"
    assert m.forget_if_queued("other", "x")
    assert m.unrecorded("other") is None
    m.end(W1, "a", "applied", None)
    assert m.unrecorded(W1) is None


def test_a_plain_plans_record_names_no_undo(rig: ApplyRig) -> None:
    """@regression-guard (it holds on the base). Must not pass: a plain change recorded with `undoes` (it would read
    as an undo, and its change as undone)."""
    c = applied_change(rig)
    assert rig.trail.pending[c].undoes == ()
    assert undone(rig)[c] == Undone(False, None, None)


def test_an_open_without_a_lineage_applies_nothing(rig: ApplyRig) -> None:
    p = rig.propose()
    out = rig.applies.apply(W1, OpenedLedger(str(rig.main), None), p.plan_id, p.preview_hash, frozenset(), WINDOW)
    assert code(out) == ErrorCode.INTERNAL
    assert rig.plans.change_of(W1, p.plan_id) is None


# -- the status rule (`changes.get`) ----------------------------------------------------------------------------------

CID = "c-1"
AT = datetime(2026, 12, 4, tzinfo=UTC)


def status_of(
    rig: ApplyRig, phase: str | None, *, rec: object = None, out: object = None, reviewed: bool | None = False
) -> tuple[str, str | None]:
    s = status_answer(rig, phase, rec=rec, out=out, reviewed=reviewed)
    return (s.code, None) if isinstance(s, DomainError) else (s.status, s.code)


def status_answer(
    rig: ApplyRig, phase: str | None, *, rec: object = None, out: object = None, reviewed: bool | None = False
) -> ChangeStatus | DomainError:
    memory = ChangeMemory()
    if phase is not None:
        memory.queued(W1, CID)
        if phase in ("started", "pending", "ended"):
            assert memory.start(W1, CID)
        if phase in ("pending", "ended"):
            memory.recorded(W1, CID)
        if phase == "ended":
            memory.end(W1, CID, "not_applied", "PREVIEW_STALE")

    class Fixed:
        def read(self, workspace: str, change_id: str) -> TrailRead:
            return TrailRead(rec, out, reviewed)  # pyright: ignore[reportArgumentType]

        def write_pending(self, workspace: str, record: PendingRecord) -> None: ...
        def write_outcome(self, workspace: str, record: OutcomeRecord) -> None: ...
        def scan[T](self, workspace: str, keep: Callable[[ScannedChange], T]) -> tuple[T, ...] | Unreadable:
            return (keep(ScannedChange(CID, rec, out, False)),)  # pyright: ignore[reportArgumentType]

        def set_aside(self, workspace: str, change_ids: tuple[str, ...]) -> int:  # pragma: no cover (not asked)
            return 0

        def set_aside_count(self, workspace: str) -> int | None:  # pragma: no cover (not asked)
            return 0

        def set_aside_holds(self, workspace: str, change_id: str) -> bool | None:
            return False

    return dataclasses.replace(rig.applies, trail=Fixed(), memory=memory).status(W1, CID)


REC = pending(change_id=CID)


@pytest.mark.parametrize(
    ("phase", "rec", "out", "expected"),
    [
        # S0238 round 1 (F2): "no record" proves "not saved" only for an id this session issued here
        pytest.param(None, None, None, ("CHANGE_NOT_FOUND", None), id="no record, not issued here: not found"),
        pytest.param("queued", None, None, ("queued", None), id="queued"),
        pytest.param("started", None, None, ("queued", None), id="started, no record yet"),
        pytest.param("pending", None, None, ("pending", None), id="recorded in memory, the read missed it"),
        pytest.param("started", REC, None, ("pending", None), id="a record written meanwhile"),
        pytest.param("pending", REC, None, ("pending", None), id="saving"),
        pytest.param(None, REC, None, ("unknown", None), id="a record with no outcome after a restart"),
        pytest.param(None, Unreadable(), None, ("unknown", None), id="a record that cannot be read"),
        pytest.param("queued", Unreadable(), None, ("pending", None), id="a record read while it is written"),
        pytest.param(None, None, Unreadable(), ("unknown", None), id="an outcome that cannot be read"),
        pytest.param("ended", None, None, ("not_applied", "PREVIEW_STALE"), id="ended in memory"),
        pytest.param("ended", REC, Unreadable(), ("not_applied", "PREVIEW_STALE"), id="memory over a torn outcome"),
        pytest.param(None, REC, OutcomeRecord(CID, AT, "applied", None), ("applied", None), id="the outcome's"),
        pytest.param(
            "ended", REC, OutcomeRecord(CID, AT, "unknown", None), ("unknown", None), id="the outcome over memory"
        ),
    ],
)
def test_the_status_follows_the_rule(
    rig: ApplyRig, phase: str | None, rec: object, out: object, expected: tuple[str, str | None]
) -> None:
    assert status_of(rig, phase, rec=rec, out=out) == expected


def test_an_unreadable_record_gives_no_contents(rig: ApplyRig) -> None:
    rig.trail.unreadable.add(CID)
    s = known(rig.applies, CID)
    assert (s.status, s.record) == ("unknown", None)


def test_the_memory_of_ended_changes_is_bounded() -> None:
    memory = ChangeMemory(max_ended=2)
    for n in range(3):
        memory.queued(W1, f"c{n}")
        assert memory.start(W1, f"c{n}")
        memory.end(W1, f"c{n}", "applied", None)
    assert memory.get(W1, "c0") is None
    assert memory.get(W1, "c2") == ("ended", "applied", None)
    memory.queued(W1, "q")
    assert memory.forget_if_queued(W1, "q")
    assert not memory.start(W1, "q")  # a job whose apply gave up never starts its change


# -- the real files ---------------------------------------------------------------------------------------------------


def test_an_apply_writes_both_records_in_the_app_folder(rig: ApplyRig, tmp_path: Path) -> None:
    app = tmp_path / "app-local-data"
    app.mkdir()
    applies = dataclasses.replace(rig.applies, trail=TrailFiles(AppFolder.of(app)))
    p = rig.propose()
    rig.script_saved()
    out = applies.apply(W1, rig.ledger, p.plan_id, p.preview_hash, frozenset(), WINDOW)
    assert isinstance(out, Applied)
    names = sorted(x.name for x in (app / "local" / W1 / "activity").iterdir())
    assert names == [f"{out.change_id}.outcome.json", f"{out.change_id}.pending.json"]
    fresh = dataclasses.replace(applies, memory=ChangeMemory())
    s = known(fresh, out.change_id)
    assert s.status == "applied"
    assert isinstance(s.record, PendingRecord)
    assert s.record.plan_id == p.plan_id


def test_a_change_is_queued_in_memory_before_another_apply_can_find_its_claim(
    rig: ApplyRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A second apply that finds the claim reads its status: it must be `queued`, never "no record: not applied"
    for a change about to be queued (the race between the claim and the memory)."""
    p = rig.propose()
    seen: list[object] = []
    real = rig.plans.claim

    def claim(workspace: str, plan_id: str, change_id: str) -> str | None:
        seen.append(known(rig.applies, change_id, workspace).status)
        return real(workspace, plan_id, change_id)

    monkeypatch.setattr(rig.plans, "claim", claim)
    rig.script_saved()
    assert isinstance(rig.apply(p), Applied)
    assert seen == ["queued"]


def losing_the_claim(rig: ApplyRig, monkeypatch: pytest.MonkeyPatch, p: Previewed) -> list[str]:
    """The next apply loses its claim of `p`'s plan: a first apply (`c-first`) queues and claims it in the moment
    between that apply's own `memory.queued` and its claim, after its repeat and checks found the plan free (S0291
    verifier F1: a claim made before the apply lets `_repeat` answer, and the lost-claim branch never runs). Answers
    the loser's own id once it reached its claim."""
    real_queued = rig.memory.queued
    reached: list[str] = []

    def queued(workspace: str, change_id: str) -> None:
        real_queued(workspace, change_id)
        if not reached:
            reached.append(change_id)
            real_queued(W1, "c-first")
            assert rig.plans.claim(W1, p.plan_id, "c-first") == "c-first"

    monkeypatch.setattr(rig.memory, "queued", queued)
    return reached


def test_an_apply_that_loses_the_claim_forgets_its_own_change(rig: ApplyRig, monkeypatch: pytest.MonkeyPatch) -> None:
    p = rig.propose()
    reached = losing_the_claim(rig, monkeypatch, p)
    assert rig.apply(p) == Applied("c-first", "queued")
    [loser] = reached  # the loser reached its own claim (the lost-claim branch ran)
    assert loser != "c-first"
    assert rig.memory.get(W1, loser) is None  # the loser's own id is not kept
    assert rig.memory.get(W1, "c-first") == ("queued", None, None)


# -- S0238 round 1 ------------------------------------------------------------------------------------------------


def applied_on_disk(rig: ApplyRig, tmp_path: Path) -> tuple[WorkspaceApplies, Path, str]:
    """A change applied with the real trail files, then asked after a restart (no memory, or past `MAX_ENDED`)."""
    app = tmp_path / "app-local-data"
    app.mkdir()
    applies = dataclasses.replace(rig.applies, trail=TrailFiles(AppFolder.of(app)))
    p = rig.propose()
    rig.script_saved()
    out = applies.apply(W1, rig.ledger, p.plan_id, p.preview_hash, frozenset(), WINDOW)
    assert isinstance(out, Applied)
    assert out.status == "applied"
    assert rig.saves() == 1  # the ledger was saved
    fresh = dataclasses.replace(applies, memory=ChangeMemory())
    assert known(fresh, out.change_id).status == "applied"
    return fresh, app, out.change_id


def test_rt1_a_saved_change_whose_folder_cannot_be_read_is_unknown(rig: ApplyRig, tmp_path: Path) -> None:
    """V1, F1, SF1 (High, a; INV-22): a folder that cannot be opened hides its records: `unknown`, never "not
    applied" for a change that was saved."""
    fresh, app, cid = applied_on_disk(rig, tmp_path)
    with unreadable(app / "local" / W1 / "activity"):
        s = known(fresh, cid)
    assert s.status == "unknown"


def test_rt1b_no_descriptor_left_is_unknown(rig: ApplyRig, tmp_path: Path) -> None:
    fresh, app, cid = applied_on_disk(rig, tmp_path)

    def emfile(_name: str) -> None:
        raise OSError(errno.EMFILE, "Too many open files")

    broken = dataclasses.replace(fresh, trail=trail_with(AppFolder.of(app), before_open=emfile))
    assert known(broken, cid).status == "unknown"


def test_rt1c_an_app_folder_replaced_is_unknown(rig: ApplyRig, tmp_path: Path) -> None:
    fresh, app, cid = applied_on_disk(rig, tmp_path)
    app.rename(tmp_path / "moved")
    app.mkdir()  # another folder at the path
    assert known(fresh, cid).status == "unknown"


def test_rt2_a_change_asked_from_another_workspace_is_not_found_never_not_applied(
    rig: ApplyRig, tmp_path: Path
) -> None:
    """F2 (Medium, a): "no record" proves "not saved" only for an id this session issued here."""
    fresh, _app, cid = applied_on_disk(rig, tmp_path)
    s = fresh.status("0123456789abcdef", cid)
    assert isinstance(s, DomainError)
    assert s.code == ErrorCode.CHANGE_NOT_FOUND


def test_after_a_restart_an_id_with_no_record_is_not_found(rig: ApplyRig, tmp_path: Path) -> None:
    """An earlier run's id whose records are gone (or a folder moved to another machine: an empty trail) is "not
    found"; the same id this session refused before its record stays `not_applied` with its code (must pass)."""
    fresh, app, _cid = applied_on_disk(rig, tmp_path)
    s = fresh.status(W1, "0193a8f0-1234-7abc-8def-0123456789ab")
    assert isinstance(s, DomainError)
    assert s.code == ErrorCode.CHANGE_NOT_FOUND
    p = rig.propose()
    rig.generation += 1  # refused in the job, before its pending record
    assert code(fresh.apply(W1, rig.ledger, p.plan_id, p.preview_hash, frozenset(), WINDOW)) == ErrorCode.PREVIEW_STALE
    (change_id, _) = rig.plans.change_of(W1, p.plan_id) or ("", "")
    assert (known(fresh, change_id).status, known(fresh, change_id).code) == ("not_applied", ErrorCode.PREVIEW_STALE)
    assert not (app / "local" / W1 / "activity" / f"{change_id}.pending.json").exists()


def test_a_save_that_raises_after_the_pending_record_is_unknown(rig: ApplyRig, monkeypatch: pytest.MonkeyPatch) -> None:
    """V2 (Medium, c): an exception after the pending write is `unknown`, never `not_applied` (the verifier's test)."""
    p = rig.propose()

    def raising(*_a: Any, **_k: Any) -> Any:
        def work(_ctx: Any) -> Any:
            msg = "the save broke after its gate"
            raise RuntimeError(msg)

        return work

    monkeypatch.setattr(applies_module, "save_work", raising)
    out = rig.apply(p)
    assert code(out) == ErrorCode.INTERNAL
    assert rig.trail.outcomes == {}  # S0259 (F-C): an `unknown` ending writes no outcome record
    ((cid, _),) = rig.trail.pending.items()
    assert known(rig.applies, cid).status == "unknown"


def test_an_apply_whose_plan_another_apply_took_meanwhile_answers_that_change(
    rig: ApplyRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """V4 (Low, c): another apply claims and takes the plan between this apply's first look and the confirm's checks;
    the checks then answer the plan used, and this apply answers the other's change, never a refusal."""
    p = rig.propose()
    real = applies_module.confirm_checks

    def meanwhile(*args: Any, **kw: Any) -> Any:
        rig.memory.queued(W1, "c-other")
        assert rig.plans.claim(W1, p.plan_id, "c-other") == "c-other"
        assert rig.memory.start(W1, "c-other")
        assert rig.plans.take(W1, p.plan_id, "c-other") is not None
        rig.memory.end(W1, "c-other", "applied", None)
        return real(*args, **kw)

    monkeypatch.setattr(applies_module, "confirm_checks", meanwhile)
    assert rig.apply(p) == Applied("c-other", "applied")
    assert rig.saves() == 0


# -- S0238 round 2 ------------------------------------------------------------------------------------------------


def test_a_repeat_after_the_memory_forgot_says_not_applied_not_not_found(rig: ApplyRig) -> None:
    """R2-2 (the verifier's test): the plan store still knows the change this session issued here; with no record in
    the trail its job wrote none, so nothing was saved."""
    rig.memory = ChangeMemory(max_ended=1)
    rig.applies = dataclasses.replace(rig.applies, memory=rig.memory)
    p = rig.propose()
    rig.generation += 1  # refused in the job (PREVIEW_STALE) after the take: nothing recorded, nothing saved
    assert code(rig.apply(p)) == ErrorCode.PREVIEW_STALE
    rig.memory.queued("ws-other", "x")  # another change ends: the memory (bound 1) forgets the first
    assert rig.memory.start("ws-other", "x")
    rig.memory.end("ws-other", "x", "applied", None)
    again = rig.apply(p)
    assert isinstance(again, Applied)
    assert again.status == "not_applied"
    assert rig.saves() == 0


# -- S0240 (BL-0409): the trail's changes for `changes.list`, each with the same status rule as `changes.get` -------


def listed_by(rig: ApplyRig, phase: str | None, *, rec: object = None, out: object = None) -> tuple[Listed, ...] | str:
    """A trail holding `rec` and `out` for one change, listed with this session's memory in `phase`: the rows, or the
    refusal's code. A listed row's status must be `changes.get`'s for the same records (one rule, never two)."""
    memory = ChangeMemory()
    if phase is not None:
        memory.queued(W1, CID)
        if phase in ("started", "pending", "ended"):
            assert memory.start(W1, CID)
        if phase in ("pending", "ended"):
            memory.recorded(W1, CID)
        if phase == "ended":
            memory.end(W1, CID, "not_applied", "PREVIEW_STALE")

    class Fixed:
        def read(self, workspace: str, change_id: str) -> TrailRead:
            return TrailRead(rec, out)  # pyright: ignore[reportArgumentType]

        def write_pending(self, workspace: str, record: PendingRecord) -> None: ...
        def write_outcome(self, workspace: str, record: OutcomeRecord) -> None: ...
        def scan[T](self, workspace: str, keep: Callable[[ScannedChange], T]) -> tuple[T, ...] | Unreadable:
            return (keep(ScannedChange(CID, rec, out, False)),)  # pyright: ignore[reportArgumentType]

        def set_aside(self, workspace: str, change_ids: tuple[str, ...]) -> int:  # pragma: no cover (not asked)
            return 0

        def set_aside_count(self, workspace: str) -> int | None:  # pragma: no cover (not asked)
            return 0

        def set_aside_holds(self, workspace: str, change_id: str) -> bool | None:  # pragma: no cover (not asked)
            return False

    applies = dataclasses.replace(rig.applies, trail=Fixed(), memory=memory)
    rows = applies.listed(W1)
    if isinstance(rows, DomainError):
        return rows.code
    for row in rows:
        got = applies.status(W1, CID)
        assert isinstance(got, ChangeStatus)
        assert (row.status, row.code) == (got.status, got.code)
    return rows


@pytest.mark.parametrize(
    ("phase", "rec", "out", "expected"),
    [
        pytest.param("pending", REC, None, "pending", id="saving"),
        pytest.param("started", REC, None, "pending", id="a record written meanwhile"),
        pytest.param(None, REC, None, "unknown", id="a record with no outcome after a restart"),
        pytest.param("ended", REC, None, "not_applied", id="ended in memory, its outcome not written"),
        pytest.param(None, REC, OutcomeRecord(CID, AT, "applied", None), "applied", id="the outcome's"),
        pytest.param("ended", REC, OutcomeRecord(CID, AT, "unknown", None), "unknown", id="the outcome over memory"),
    ],
)
def test_each_listed_change_has_get_status(
    rig: ApplyRig, phase: str | None, rec: object, out: object, expected: str
) -> None:
    rows = listed_by(rig, phase, rec=rec, out=out)
    assert not isinstance(rows, str), rows
    assert [r.status for r in rows] == [expected]


@pytest.mark.parametrize(
    ("phase", "rec", "out"),
    [
        pytest.param(None, Unreadable(), None, id="a pending record that cannot be read"),
        pytest.param("pending", Unreadable(), None, id="one recorded this session that cannot be read"),
        pytest.param(None, REC, Unreadable(), id="an outcome that cannot be read"),
        pytest.param("ended", REC, Unreadable(), id="a torn outcome under memory"),
        pytest.param(
            None, None, OutcomeRecord(CID, AT, "applied", None), id="an outcome whose pending record is missing"
        ),
        pytest.param(None, None, Unreadable(), id="an outcome alone that cannot be read"),
        pytest.param(
            None, Unreadable(), OutcomeRecord(CID, AT, "not_applied", "PREVIEW_STALE"), id="beside a readable outcome"
        ),
    ],
)
def test_a_record_that_cannot_be_read_refuses_the_list_never_lists_around_it(
    rig: ApplyRig, phase: str | None, rec: object, out: object
) -> None:
    """S0240 round 2 (owner, 2026-12-05: "Fail closed (Recommended)"): replaces round 1's "an unreadable record is its
    own row"; the list is refused. Round 3: `TRAIL_RECORDS_DAMAGED` (not retryable: waiting does not mend a record;
    the way out is the set-aside), told apart from a folder that cannot be read (`TRAIL_UNREADABLE`)."""
    assert listed_by(rig, phase, rec=rec, out=out) == ErrorCode.TRAIL_RECORDS_DAMAGED


@pytest.mark.parametrize("phase", ["queued", "started", "pending", "ended"])
def test_a_damaged_pending_record_refuses_the_list_whatever_its_jobs_phase(rig: ApplyRig, phase: str) -> None:
    """S0240 round 3 (V3-4; golden change of round 2's "a record its job is writing now is not listed yet"): the
    writes are atomic, so a record its job is writing is never seen torn; a record that cannot be read is damaged in
    every phase, a job that ended leaving it included."""
    assert listed_by(rig, phase, rec=Unreadable()) == ErrorCode.TRAIL_RECORDS_DAMAGED


def test_a_listed_change_keeps_what_activity_shows_and_finds_it_by() -> None:
    row = listed_of(ScannedChange(CID, REC, OutcomeRecord(CID, AT, "applied", None), True), None)
    assert isinstance(row, Listed)
    assert (row.change_id, row.status, row.seq, row.marker, row.summary.at) == (CID, "applied", REC.seq, True, REC.at)
    s = row.summary
    assert isinstance(s, Summary)
    assert (s.proposer, s.applier, s.reason, s.summary) == (REC.proposer, REC.applier, REC.reason, REC.summary)
    assert s.accounts == REC.accounts
    assert s.net_effect == REC.net_effect
    assert s.breaks == 1
    assert s.broken == ("Liabilities:Card",)  # the accounts of its broken balances (S0251)
    assert s.entries == 1
    assert s.names_entry is None  # no entry asked for: none of its digests is held (S0240 round 1, V3)
    assert s.files == (FileChange("/L/main.bean", "a" * 64, "b" * 64),)
    unchecked = listed_of(
        ScannedChange(CID, pending(change_id=CID, breaks_reconciled=None, entries=None), None, False), None
    )
    assert isinstance(unchecked, Listed)
    assert isinstance(unchecked.summary, Summary)
    assert (unchecked.summary.breaks, unchecked.summary.entries, unchecked.summary.names_entry) == (None, None, None)
    assert unchecked.summary.broken == ()


def test_a_trail_that_cannot_be_read_is_trail_unreadable(rig: ApplyRig) -> None:
    class Broken(FakeTrail):
        @override
        def scan[T](self, workspace: str, keep: Callable[[ScannedChange], T]) -> tuple[T, ...] | Unreadable:
            return Unreadable()

    assert code(dataclasses.replace(rig.applies, trail=Broken(rig)).listed(W1)) == ErrorCode.TRAIL_UNREADABLE


def test_a_folder_that_cannot_be_read_never_lists_as_empty(rig: ApplyRig, tmp_path: Path) -> None:
    """V1's rule for the list (S0238 round 1): the real trail files, the activity folder unreadable."""
    fresh, app, cid = applied_on_disk(rig, tmp_path)
    rows = fresh.listed(W1)
    assert isinstance(rows, tuple)
    assert [(r.change_id, r.status) for r in rows] == [(cid, "applied")]
    with unreadable(app / "local" / W1 / "activity"):
        assert code(fresh.listed(W1)) == ErrorCode.TRAIL_UNREADABLE


def test_an_empty_trail_lists_nothing(rig: ApplyRig) -> None:
    assert rig.applies.listed(W1) == ()


@pytest.mark.parametrize(
    ("entry", "names"),
    [("d" * 64, True), ("c" * 64, True), ("e" * 64, False)],
    ids=["by key digest", "by content hash", "an entry it does not name"],
)
def test_whether_a_change_names_the_entry_asked_for_is_told_while_it_is_read(entry: str, names: bool) -> None:
    row = listed_of(ScannedChange(CID, REC, None, False), None, entry)
    assert isinstance(row, Listed)
    assert isinstance(row.summary, Summary)
    assert row.summary.names_entry is names
    unlisted = listed_of(ScannedChange(CID, pending(change_id=CID, entries=None), None, False), None, entry)
    assert isinstance(unlisted, Listed)
    assert isinstance(unlisted.summary, Summary)
    assert unlisted.summary.names_entry is False  # a record that lists no entry names none


# -- S0240 round 1 (V2, the orchestrator's ruling): each change's place in the trail, given by its save job ---------


def test_each_apply_takes_the_next_place_in_the_trail(rig: ApplyRig) -> None:
    for expected in (1, 2):
        p = rig.propose()
        rig.script_saved()
        out = rig.apply(p)
        assert isinstance(out, Applied)
        assert rig.trail.pending[out.change_id].seq == expected


def test_after_a_restart_the_next_place_follows_the_trails_highest(rig: ApplyRig) -> None:
    rig.trail.pending[uuid_like(90)] = pending(change_id=uuid_like(90), seq=41)
    rig.trail.pending[uuid_like(91)] = pending(change_id=uuid_like(91), seq=7)
    p = rig.propose()
    rig.script_saved()
    out = rig.apply(p)
    assert isinstance(out, Applied)
    assert rig.trail.pending[out.change_id].seq == 42


def test_a_trail_that_cannot_be_read_to_number_the_change_saves_nothing(rig: ApplyRig) -> None:
    class Blind(FakeTrail):
        @override
        def scan[T](self, workspace: str, keep: Callable[[ScannedChange], T]) -> tuple[T, ...] | Unreadable:
            return Unreadable()

    applies = dataclasses.replace(rig.applies, trail=Blind(rig))
    p = rig.propose()
    rig.script_saved()
    out = applies.apply(W1, rig.ledger, p.plan_id, p.preview_hash, frozenset(), WINDOW)
    # S0240 round 3: a folder error is told apart from a damaged record (whose next step is the set-aside)
    assert code(out) == ErrorCode.TRAIL_UNAVAILABLE
    assert rig.saves() == 0


def test_the_place_is_given_in_the_save_job_one_at_a_time(rig: ApplyRig, tmp_path: Path) -> None:
    """With the real trail files: two applies, then a new session's memory: the third continues the trail's places."""
    app = tmp_path / "app-local-data"
    app.mkdir()
    applies = dataclasses.replace(rig.applies, trail=TrailFiles(AppFolder.of(app)))
    places: list[int] = []
    for n in range(3):
        if n == 2:
            applies = dataclasses.replace(applies, memory=ChangeMemory())
        p = rig.propose()
        rig.script_saved()
        out = applies.apply(W1, rig.ledger, p.plan_id, p.preview_hash, frozenset(), WINDOW)
        assert isinstance(out, Applied)
        rows = applies.listed(W1)
        assert isinstance(rows, tuple)
        places = sorted(r.seq for r in rows)
    assert places == [1, 2, 3]


def scanning(rig: ApplyRig, *changes: ScannedChange) -> FakeTrail:
    """A trail whose scan answers `changes` in this order (writes go to the fake's dicts)."""

    class Fixed(FakeTrail):
        @override
        def scan[T](self, workspace: str, keep: Callable[[ScannedChange], T]) -> tuple[T, ...] | Unreadable:
            return tuple(keep(c) for c in changes)

    return Fixed(rig)


GOOD = ScannedChange(uuid_like(91), pending(change_id=uuid_like(91), seq=5), None, False)
TORN = ScannedChange(uuid_like(90), Unreadable(), None, False)


@pytest.mark.parametrize("first", [True, False], ids=["first", "last"])
def test_a_pending_record_that_cannot_be_read_refuses_numbering_and_saves_nothing(rig: ApplyRig, first: bool) -> None:
    """@regression-guard (S0240 round 3, the verifier's V3-5: a mutant checking only one record's place lived; the
    base refuses in both orders). S0240 round 2 (owner, 2026-12-05: "Fail closed (Recommended)"; R1, R2, V2-2): a
    change is never numbered from part of its trail, which could give two changes one place: refused before its
    pending record, nothing saved, wherever the damaged record sits in the scan."""
    trail = scanning(rig, *((TORN, GOOD) if first else (GOOD, TORN)))
    applies = dataclasses.replace(rig.applies, trail=trail)
    p = rig.propose()
    rig.script_saved()
    assert code(applies.apply(W1, rig.ledger, p.plan_id, p.preview_hash, frozenset(), WINDOW)) == (
        ErrorCode.TRAIL_RECORD_UNREADABLE
    )
    assert rig.saves() == 0
    assert trail.pending == {}


@pytest.mark.parametrize(
    "out",
    [
        pytest.param(ScannedChange(uuid_like(90), None, Unreadable(), False), id="an outcome that cannot be read"),
        pytest.param(
            ScannedChange(uuid_like(90), None, OutcomeRecord(uuid_like(90), AT, "applied", None), False),
            id="an outcome with no pending record",
        ),
        pytest.param(
            ScannedChange(uuid_like(90), pending(change_id=uuid_like(90), seq=9), Unreadable(), False),
            id="beside its pending record",
        ),
    ],
)
def test_an_outcome_holds_no_place_so_a_damaged_one_does_not_stop_numbering(rig: ApplyRig, out: ScannedChange) -> None:
    """S0240 round 3 (owner, 2026-12-05: "Atomic + way out now", (b)): numbering refuses only on a pending record
    that cannot be read (or a folder); the list still refuses the damaged outcome."""
    trail = scanning(rig, GOOD, out)
    applies = dataclasses.replace(rig.applies, trail=trail)
    p = rig.propose()
    rig.script_saved()
    got = applies.apply(W1, rig.ledger, p.plan_id, p.preview_hash, frozenset(), WINDOW)
    assert isinstance(got, Applied), got
    assert got.status == "applied"
    seq_of_out = out.pending.seq if isinstance(out.pending, PendingRecord) else 0
    assert trail.pending[got.change_id].seq == max(5, seq_of_out) + 1
    assert code(applies.listed(W1)) == ErrorCode.TRAIL_RECORDS_DAMAGED


def test_r1_a_record_made_unreadable_on_disk_refuses_numbering_after_a_restart(rig: ApplyRig, tmp_path: Path) -> None:
    """The verifier's R1 with the real trail files: a record the app may not read, a new session: refused, never
    numbered from the rest (which would give its place again)."""
    fresh, app, cid = applied_on_disk(rig, tmp_path)
    with unreadable(app / "local" / W1 / "activity" / f"{cid}.pending.json"):
        p = rig.propose()
        rig.script_saved()
        out = fresh.apply(W1, rig.ledger, p.plan_id, p.preview_hash, frozenset(), WINDOW)
    # S0240 round 4 (V4-1): a record the app may not read is a passing error, not damage (golden change: it was
    # TRAIL_RECORD_UNREADABLE); the save is still refused and nothing saved
    assert code(out) == ErrorCode.TRAIL_UNAVAILABLE
    assert rig.saves() == 1  # only the first change's save


def test_a_place_at_the_codecs_bound_refuses_the_apply(rig: ApplyRig) -> None:
    """S0240 round 2 (RT2-1): the next place would be one the codec does not read: refused, nothing saved."""
    rig.trail.pending[uuid_like(90)] = pending(change_id=uuid_like(90), seq=MAX_SEQ - 1)
    p = rig.propose()
    rig.script_saved()
    assert code(rig.apply(p)) == ErrorCode.TRAIL_UNAVAILABLE
    assert rig.saves() == 0


# -- S0240 round 3 (owner, 2026-12-05: "Atomic + way out now") -------------------------------------------------------


@pytest.mark.parametrize("first", [True, False], ids=["first", "last"])
def test_v3_3_the_list_is_refused_when_a_readable_change_sits_beside_the_damaged_one(
    rig: ApplyRig, first: bool
) -> None:
    """The verifier's V3-3: every refusal test of the list held one change only."""
    applies = dataclasses.replace(rig.applies, trail=scanning(rig, *((TORN, GOOD) if first else (GOOD, TORN))))
    assert code(applies.listed(W1)) == ErrorCode.TRAIL_RECORDS_DAMAGED


def test_a_folder_that_cannot_be_read_is_told_apart_from_a_damaged_record(rig: ApplyRig) -> None:
    class Blind(FakeTrail):
        @override
        def scan[T](self, workspace: str, keep: Callable[[ScannedChange], T]) -> tuple[T, ...] | Unreadable:
            return Unreadable()

    blind = dataclasses.replace(rig.applies, trail=Blind(rig))
    assert code(blind.listed(W1)) == ErrorCode.TRAIL_UNREADABLE
    assert code(blind.set_aside(W1)) == ErrorCode.TRAIL_UNREADABLE


def test_the_set_aside_asks_only_for_the_damaged_changes(rig: ApplyRig) -> None:
    orphan = ScannedChange(uuid_like(92), None, OutcomeRecord(uuid_like(92), AT, "applied", None), False)
    torn_out = ScannedChange(uuid_like(93), pending(change_id=uuid_like(93), seq=2), Unreadable(), False)
    whole = ScannedChange(
        uuid_like(94), pending(change_id=uuid_like(94), seq=3), OutcomeRecord(uuid_like(94), AT, "applied", None), None
    )
    trail = scanning(rig, GOOD, TORN, orphan, torn_out, whole)
    assert dataclasses.replace(rig.applies, trail=trail).set_aside(W1) == 3
    assert trail.set_aside_asked == (uuid_like(90), uuid_like(92), uuid_like(93))


def test_a_trail_with_nothing_damaged_moves_nothing(rig: ApplyRig) -> None:
    trail = scanning(rig, GOOD)
    assert dataclasses.replace(rig.applies, trail=trail).set_aside(W1) == 0
    assert not hasattr(trail, "set_aside_asked")


def test_a_failed_move_is_trail_set_aside_failed(rig: ApplyRig) -> None:
    class Stuck(FakeTrail):
        @override
        def scan[T](self, workspace: str, keep: Callable[[ScannedChange], T]) -> tuple[T, ...] | Unreadable:
            return (keep(TORN),)

        @override
        def set_aside(self, workspace: str, change_ids: tuple[str, ...]) -> int:
            raise TrailUnavailableError("EACCES")

    assert code(dataclasses.replace(rig.applies, trail=Stuck(rig)).set_aside(W1)) == ErrorCode.TRAIL_SET_ASIDE_FAILED


@pytest.mark.parametrize("torn", ["pending", "outcome", "outcome alone"])
def test_after_the_set_aside_the_list_and_saving_work_again(rig: ApplyRig, tmp_path: Path, torn: str) -> None:
    """V3-1, DS2, F1 (the way out): a damaged record (left by another program or a disk fault: our own writes are
    atomic) refuses the list and, when it is a pending record, saving; the set-aside moves it (round 4: only the
    damaged records, a readable pending record stays and its change reads `unknown`, keeping its place), the list
    works again and says one change has records set aside, and the next apply saves."""
    fresh, app, cid = applied_on_disk(rig, tmp_path)
    act = app / "local" / W1 / "activity"
    bad = uuid_like(500)
    whole = encode_pending(pending(change_id=bad, seq=2))
    if torn == "pending":
        (act / f"{bad}.pending.json").write_bytes(whole[: len(whole) // 2])
    elif torn == "outcome":
        (act / f"{bad}.pending.json").write_bytes(whole)
        (act / f"{bad}.outcome.json").write_bytes(b'{"format":1,"kind":"outc')
    else:
        (act / f"{bad}.outcome.json").write_bytes(encode_outcome(OutcomeRecord(bad, AT, "applied", None)))
    assert code(fresh.listed(W1)) == ErrorCode.TRAIL_RECORDS_DAMAGED
    if torn == "pending":
        p = rig.propose()
        rig.script_saved()
        assert code(fresh.apply(W1, rig.ledger, p.plan_id, p.preview_hash, frozenset(), WINDOW)) == (
            ErrorCode.TRAIL_RECORD_UNREADABLE
        )
        fresh = dataclasses.replace(fresh, memory=ChangeMemory())
    assert fresh.set_aside_count(W1) == 0
    assert fresh.set_aside(W1) == 1
    assert fresh.set_aside(W1) == 0  # nothing left to move
    rows = fresh.listed(W1)
    assert isinstance(rows, tuple)
    stays = torn == "outcome"
    assert sorted((r.change_id, r.status) for r in rows) == sorted(
        [(cid, "applied"), *([(bad, "unknown")] if stays else [])]
    )
    assert fresh.set_aside_count(W1) == 1
    kept = {"pending": [".pending.json"], "outcome": [".outcome.json"], "outcome alone": [".outcome.json"]}
    assert sorted(os.listdir(act / "set-aside" / bad)) == [bad + suffix for suffix in kept[torn]]
    p = rig.propose()
    rig.script_saved()
    out = fresh.apply(W1, rig.ledger, p.plan_id, p.preview_hash, frozenset(), WINDOW)
    assert isinstance(out, Applied), out
    assert out.status == "applied"
    after = fresh.listed(W1)
    assert isinstance(after, tuple)
    assert sorted(r.seq for r in after) == ([1, 2, 3] if stays else [1, 2])  # DS F5: a kept change keeps its place


def test_f2_a_list_while_an_outcome_is_written_answers_the_memorys_status(rig: ApplyRig, tmp_path: Path) -> None:
    """The security red team's F2: the memory says `ended` before the outcome's bytes are on disk; the outcome now
    appears whole at once, so a list meanwhile reads no outcome and tells the memory's status."""
    app = tmp_path / "app-local-data"
    app.mkdir()
    seen: list[object] = []
    holder: dict[str, WorkspaceApplies] = {}
    writes = {"n": 0}

    def write(real: Callable[[int, Any], int], handle: int, data: Any) -> int:
        writes["n"] += 1
        if writes["n"] == 2:  # the outcome's bytes (the pending record's were the first write)
            n = real(handle, data[: len(data) // 2])
            rows = holder["a"].listed(W1)
            seen.append(rows.code if isinstance(rows, DomainError) else [r.status for r in rows])
            return n
        return real(handle, data)

    applies = dataclasses.replace(rig.applies, trail=trail_with(AppFolder.of(app), write=write))
    holder["a"] = applies
    p = rig.propose()
    rig.script_saved()
    out = applies.apply(W1, rig.ledger, p.plan_id, p.preview_hash, frozenset(), WINDOW)
    assert isinstance(out, Applied)
    assert out.status == "applied"
    assert seen == [["applied"]]


def test_ds4_two_callers_never_get_one_place() -> None:
    """The data-safety red team's DS4: `next_seq` takes one caller at a time, its trail read included."""
    m = ChangeMemory()
    entered = threading.Event()
    inside = {"now": 0, "most": 0}

    def highest() -> int:
        inside["now"] += 1
        inside["most"] = max(inside["most"], inside["now"])
        entered.set()
        threading.Event().wait(0.2)
        inside["now"] -= 1
        return 5

    got: list[int] = []
    first = threading.Thread(target=lambda: got.append(m.next_seq(W1, highest)))
    first.start()
    assert entered.wait(DEADLINE)
    second = threading.Thread(target=lambda: got.append(m.next_seq(W1, highest)))
    second.start()
    first.join(DEADLINE)
    second.join(DEADLINE)
    assert sorted(got) == [6, 7]
    assert inside["most"] == 1


def test_the_set_aside_waits_for_a_save_job_writing_its_record(rig: ApplyRig) -> None:
    """@regression-guard in round 4 (the base held the lock longer, over the scan too). The owner's (d): never beside
    the writer. The job holds the trail's lock while it numbers its change and
    writes its pending record; a set-aside asked meanwhile moves after it (round 4, SEC R4: its scan runs without the
    lock; the moves, read again, hold it)."""
    writing = threading.Event()
    beside: list[bool] = []
    alone = ScannedChange(uuid_like(95), None, OutcomeRecord(uuid_like(95), AT, "applied", None), False)

    class Watched(FakeTrail):
        @override
        def write_pending(self, workspace: str, record: PendingRecord) -> None:
            writing.set()
            super().write_pending(workspace, record)
            writing.clear()

        @override
        def scan[T](self, workspace: str, keep: Callable[[ScannedChange], T]) -> tuple[T, ...] | Unreadable:
            found = super().scan(workspace, keep)
            assert not isinstance(found, Unreadable)
            return (*found, keep(alone))  # an outcome alone: damaged, and no place, so numbering goes on

        @override
        def set_aside(self, workspace: str, change_ids: tuple[str, ...]) -> int:
            beside.append(writing.is_set())
            return super().set_aside(workspace, change_ids)

    trail = Watched(rig)
    trail.hold.clear()  # the pending write waits until released
    applies = dataclasses.replace(rig.applies, trail=trail)
    p = rig.propose()
    rig.script_saved()
    result: list[object] = []
    saver = threading.Thread(
        target=lambda: result.append(applies.apply(W1, rig.ledger, p.plan_id, p.preview_hash, frozenset(), WINDOW))
    )
    saver.start()
    assert writing.wait(DEADLINE)
    other = threading.Thread(target=lambda: applies.set_aside(W1), name="set-aside")
    other.start()
    other.join(0.3)
    trail.hold.set()
    saver.join(DEADLINE)
    other.join(DEADLINE)
    assert beside == [False]
    assert isinstance(result[0], Applied)


# -- S0240 round 4 (owner, 2026-12-05: "Move only damaged records (Recommended)") -----------------------------------


@pytest.mark.parametrize("where", ["pending", "outcome"])
def test_a_record_whose_read_failed_for_a_passing_reason_is_a_retry_never_damage(rig: ApplyRig, where: str) -> None:
    """V4-1: the list is `TRAIL_UNREADABLE` (retryable), never `TRAIL_RECORDS_DAMAGED`; numbering refuses with
    `TRAIL_UNAVAILABLE`, never `TRAIL_RECORD_UNREADABLE`; nothing is set aside."""
    passing = Unreadable(passing=True)
    rec, out = (passing, None) if where == "pending" else (REC, passing)
    assert listed_by(rig, None, rec=rec, out=out) == ErrorCode.TRAIL_UNREADABLE
    change = ScannedChange(uuid_like(90), rec, out, False)
    trail = scanning(rig, GOOD, change, ScannedChange(uuid_like(92), Unreadable(), None, False))
    applies = dataclasses.replace(rig.applies, trail=trail)
    assert code(applies.listed(W1)) == ErrorCode.TRAIL_UNREADABLE  # a retry may pass: told before the damage
    assert applies.set_aside(W1) == 1
    assert trail.set_aside_asked == (uuid_like(92),)
    if where == "pending":
        p = rig.propose()
        rig.script_saved()
        assert code(applies.apply(W1, rig.ledger, p.plan_id, p.preview_hash, frozenset(), WINDOW)) == (
            ErrorCode.TRAIL_UNAVAILABLE
        )
        assert rig.saves() == 0


@pytest.mark.parametrize("damage", ["pending", "outcome"])
def test_a_saved_change_with_a_record_set_aside_is_never_told_not_applied(
    rig: ApplyRig, tmp_path: Path, damage: str
) -> None:
    """DS F1, SEC R5 (High): a saved change, a record of it damaged and set aside, the memory forgets it: a repeat
    apply of its plan and `changes.get` answer `unknown`, never `not_applied` (it was saved) nor "not found"."""
    app = tmp_path / "app-local-data"
    app.mkdir()
    memory = ChangeMemory(max_ended=1)
    applies = dataclasses.replace(rig.applies, trail=TrailFiles(AppFolder.of(app)), memory=memory)
    p = rig.propose()
    rig.script_saved()
    out = applies.apply(W1, rig.ledger, p.plan_id, p.preview_hash, frozenset(), WINDOW)
    assert isinstance(out, Applied)
    assert out.status == "applied"
    act = app / "local" / W1 / "activity"
    record = act / f"{out.change_id}.{damage}.json"
    record.unlink()
    record.write_bytes(b"{")
    assert applies.set_aside(W1) == 1
    memory.queued("ws-other", "x")
    assert memory.start("ws-other", "x")
    memory.end("ws-other", "x", "applied", None)  # the memory (bound 1) forgets the saved change
    again = applies.apply(W1, rig.ledger, p.plan_id, p.preview_hash, frozenset(), WINDOW)
    assert again == Applied(out.change_id, "unknown")
    got = applies.status(W1, out.change_id)
    assert isinstance(got, ChangeStatus)
    assert got.status == "unknown"
    assert rig.saves() == 1


def test_an_id_with_nothing_set_aside_and_no_record_is_still_not_found(rig: ApplyRig) -> None:
    assert code(rig.applies.status(W1, uuid_like(77))) == ErrorCode.CHANGE_NOT_FOUND


# The merge of S0261 (next) with S0263 (lane): `answer_of` takes the change's undone state; these tests read only
# `reviewed`, so they pass "cannot tell".
NOT_TOLD = Undone(None, None, "cannot_tell")


def test_a_set_aside_that_cannot_be_told_makes_an_unrecorded_id_unknown_never_not_found(rig: ApplyRig) -> None:
    class Blind(FakeTrail):
        @override
        def set_aside_holds(self, workspace: str, change_id: str) -> bool | None:
            return None

    got = dataclasses.replace(rig.applies, trail=Blind(rig)).status(W1, uuid_like(77))
    assert isinstance(got, ChangeStatus)
    assert got.status == "unknown"
    # S0263 fix round 2 (verifier R2-F1): nothing of it was read, so its review mark cannot be told either
    assert (got.window, got.marker, answer_of(got, undone=NOT_TOLD).reviewed) == (None, None, None)


def test_v4_2_a_damaged_outcome_set_aside_leaves_no_certain_outside_row(rig: ApplyRig, tmp_path: Path) -> None:
    """V4-2, DS F2: A, B, C chained on one file, B's outcome damaged and set aside: B's pending record stays, B reads
    `unknown`, and the chain rule lets its post join, so no outside row is claimed for Finzytrack's own change."""
    from app.changes import activity

    app = tmp_path / "app-local-data"
    app.mkdir()
    trail = TrailFiles(AppFolder.of(app))
    applies = dataclasses.replace(rig.applies, trail=trail)
    for n in (1, 2, 3):
        f = RecordedFile("/L/main.bean", f"{n:064x}", f"{n + 1:064x}", ())
        trail.write_pending(W1, pending(change_id=uuid_like(100 + n), seq=n, files=(f,)))
        trail.write_outcome(W1, OutcomeRecord(uuid_like(100 + n), AT, "applied", None))
    (app / "local" / W1 / "activity" / f"{uuid_like(102)}.outcome.json").write_bytes(b"\x00garbage")
    assert applies.set_aside(W1) == 1
    rows = applies.listed(W1)
    assert isinstance(rows, tuple)
    assert {r.change_id: r.status for r in rows}[uuid_like(102)] == "unknown"
    assert [line for line in activity.timeline(rows) if line.outside is not None] == []


def test_the_outcome_is_written_under_the_trails_lock(rig: ApplyRig) -> None:
    """@regression-guard (S0240 round 4, V4-5: the mutant MH, `_settle` without the lock, lived; the base holds it):
    the save job holds the trail's lock while it writes each record."""
    held: list[tuple[str, bool]] = []

    class Watched(FakeTrail):
        @override
        def write_pending(self, workspace: str, record: PendingRecord) -> None:
            held.append(("pending", rig.memory.records().locked()))
            super().write_pending(workspace, record)

        @override
        def write_outcome(self, workspace: str, record: OutcomeRecord) -> None:
            held.append(("outcome", rig.memory.records().locked()))
            super().write_outcome(workspace, record)

    applies = dataclasses.replace(rig.applies, trail=Watched(rig))
    p = rig.propose()
    rig.script_saved()
    assert isinstance(applies.apply(W1, rig.ledger, p.plan_id, p.preview_hash, frozenset(), WINDOW), Applied)
    assert held == [("pending", True), ("outcome", True)]


def test_a_set_aside_with_nothing_damaged_never_takes_the_lock(rig: ApplyRig) -> None:
    """SEC R4: the scan runs without the trail's lock, so a set-aside that finds nothing never holds a save back."""
    done: list[object] = []
    with rig.memory.records():
        t = threading.Thread(target=lambda: done.append(rig.applies.set_aside(W1)))
        t.start()
        t.join(DEADLINE)
    assert done == [0]


# -- S0244 (BL-0410): the trail's bound, trimmed at the first save of a session in a workspace ----------------------


def earlier(rig: ApplyRig, *places: int) -> list[str]:
    """Changes an earlier session recorded (its record names carry session `s0`), each applied, at `places`."""
    ids: list[str] = []
    for n in places:
        c = uuid_like(500 + n)
        rig.trail.pending[c] = pending(change_id=c, seq=n, journal_tag=f"s0-job{n}")
        rig.trail.outcomes[c] = OutcomeRecord(c, AT, "applied", None)
        ids.append(c)
    return ids


def bounded(rig: ApplyRig, changes: int) -> WorkspaceApplies:
    rig.applies = dataclasses.replace(rig.applies, trail_policy=TrailPolicy(max_changes=changes))
    return rig.applies


def saved(rig: ApplyRig) -> Applied:
    p = rig.propose()
    rig.script_saved()
    out = rig.apply(p)
    assert isinstance(out, Applied), out
    assert out.status == "applied"
    return out


def test_the_first_save_of_a_session_trims_the_earlier_sessions_changes_past_the_bound(rig: ApplyRig) -> None:
    """The owner's "1000 changes, 256 MB (Recommended)" with the orchestrator's W1: the trim runs inside the first
    numbering read of the session, under the trail's lock, before the change's own record."""
    old = earlier(rig, 1, 2, 3)
    bounded(rig, 2)
    out = saved(rig)
    assert rig.trail.trims == [((old[0],), True)]
    assert set(rig.trail.pending) == {old[1], old[2], out.change_id}
    assert rig.trail.pending[out.change_id].seq == 4


def test_later_saves_of_the_session_do_not_trim_again(rig: ApplyRig) -> None:
    """W1: within one session the trail may pass the bound by that session's own changes (stated)."""
    earlier(rig, 1)
    bounded(rig, 1)
    saved(rig)
    saved(rig)
    saved(rig)
    assert len(rig.trail.trims) == 1
    assert len(rig.trail.pending) == 4


def test_a_trimmed_change_is_not_found_never_not_applied(rig: ApplyRig) -> None:
    old = earlier(rig, 1, 2)
    bounded(rig, 1)
    saved(rig)
    s = rig.applies.status(W1, old[0])
    assert isinstance(s, DomainError)
    assert s.code == ErrorCode.CHANGE_NOT_FOUND
    assert known(rig.applies, old[1]).status == "applied"


def test_a_change_of_this_session_is_never_trimmed_even_when_the_place_is_read_again(rig: ApplyRig) -> None:
    """F-A (S0238 round 2, R2-2): after the memory forgot the workspace's place and its ended changes (a new memory
    stands for both: `MAX_SEQS` workspaces, `MAX_ENDED` changes), numbering reads the trail again and trims; the
    session's own changes stay, so a repeat apply of a plan the store still remembers answers `applied`."""
    old = earlier(rig, 1)
    bounded(rig, 1)
    first = rig.propose()
    rig.script_saved()
    done = rig.apply(first)
    assert isinstance(done, Applied)
    saved(rig)
    rig.memory = ChangeMemory()
    rig.applies = dataclasses.replace(rig.applies, memory=rig.memory)
    saved(rig)
    assert len(rig.trail.trims) == 2
    assert old[0] not in rig.trail.pending
    assert done.change_id in rig.trail.pending
    again = rig.apply(first)
    assert again == Applied(done.change_id, "applied")
    assert rig.saves() == 3


def test_a_trail_with_a_damaged_outcome_is_not_trimmed_and_the_save_goes_on(rig: ApplyRig) -> None:
    old = earlier(rig, 1, 2, 3)
    bounded(rig, 1)
    rig.trail.unreadable_outcomes = {old[2]}
    out = saved(rig)
    assert rig.trail.trims == []
    assert {old[0], old[1], old[2], out.change_id} <= set(rig.trail.pending)


def test_a_trim_that_fails_never_stops_the_save(rig: ApplyRig) -> None:
    earlier(rig, 1, 2)
    bounded(rig, 1)
    rig.trail.trim_fails = True
    out = saved(rig)
    assert len(rig.trail.trims) == 1
    assert known(rig.applies, out.change_id).status == "applied"


def test_numbering_refused_trims_nothing(rig: ApplyRig) -> None:
    trail = scanning(rig, TORN, GOOD)
    applies = dataclasses.replace(rig.applies, trail=trail, trail_policy=TrailPolicy(max_changes=1))
    p = rig.propose()
    rig.script_saved()
    out = applies.apply(W1, rig.ledger, p.plan_id, p.preview_hash, frozenset(), WINDOW)
    assert code(out) == ErrorCode.TRAIL_RECORD_UNREADABLE
    assert trail.trims == []


def test_the_bound_is_the_owners_by_default(rig: ApplyRig) -> None:
    assert rig.applies.trail_policy == TrailPolicy(max_changes=1000, max_bytes=256_000_000)


def test_the_trim_on_disk_keeps_the_list_whole_and_in_order(rig: ApplyRig, tmp_path: Path) -> None:
    """The real files: an earlier session's changes past the bound are gone at the first save, the rest list in
    their order with no damaged state, and a trimmed id is not found."""
    app = tmp_path / "app-local-data"
    app.mkdir()
    files = TrailFiles(AppFolder.of(app))
    old: list[str] = []
    for n in (1, 2, 3):
        c = uuid_like(600 + n)
        files.write_pending(W1, pending(change_id=c, seq=n, journal_tag=f"s0-job{n}", workspace=W1))
        files.write_outcome(W1, OutcomeRecord(c, AT, "applied", None))
        old.append(c)
    folder = app / "local" / W1 / "activity"
    (folder / f"{old[0]}.pending.json.part").write_bytes(b"torn")
    rig.applies = dataclasses.replace(rig.applies, trail=files, trail_policy=TrailPolicy(max_changes=2))
    out = saved(rig)
    rows = rig.applies.listed(W1)
    assert isinstance(rows, tuple)
    assert sorted((r.seq, r.change_id) for r in rows) == [(2, old[1]), (3, old[2]), (4, out.change_id)]
    assert not (folder / f"{old[0]}.pending.json.part").exists()
    fresh = dataclasses.replace(rig.applies, memory=ChangeMemory())
    s = fresh.status(W1, old[0])
    assert isinstance(s, DomainError)
    assert s.code == ErrorCode.CHANGE_NOT_FOUND


def test_the_byte_bound_trims_at_the_first_save_too(rig: ApplyRig) -> None:
    """S0244 (the verifier's V1): the size bound reaches the save's trim, not only the pure choice."""
    old = earlier(rig, 1, 2, 3)
    for c in old:
        rig.trail.sizes[c] = 100
    rig.applies = dataclasses.replace(rig.applies, trail_policy=TrailPolicy(max_bytes=250))
    saved(rig)
    assert rig.trail.trims == [((old[0],), True)]


# -- S0253 (BL-0411): an AI caller's apply waits at most `MCP_WAIT`, then answers the change's status ------------------

WAIT = 0.2  # a short `MCP_WAIT` for the tests (the product's is 25 s)


def waiting(rig: ApplyRig, wait: float = WAIT) -> None:
    rig.applies = dataclasses.replace(rig.applies, agent_wait=wait)


def queue_blocked(rig: ApplyRig) -> None:
    """A job ahead of the save holds the queue until `rig.engine.release()`."""
    busy = JobSpec(kind="bql", workspace=W1, waited_for=True, confirmed=False, owner="user")
    blocker = rig.jobs.submit(busy, lambda ctx: WorkResult(ctx.call("block", {})))
    assert isinstance(blocker, JobTicket)
    threading_wait(lambda: "block" in [op for _, op in rig.engine.calls])


def early(rig: ApplyRig, p: Previewed, applier: Caller = AGENT) -> Applied | DomainError:
    """The apply on a thread, joined far past the wait (round 1, F3): an apply that waits for the save while the queue
    or the save is held fails here by assertion, never by hanging the run."""
    answers: list[Applied | DomainError] = []
    worker = threading.Thread(target=lambda: answers.append(rig.apply(p, applier=applier)), daemon=True)
    worker.start()
    worker.join(max(DEADLINE / 4, rig.applies.agent_wait * 5))
    assert not worker.is_alive(), "no early answer: the apply waited for the save"
    return answers[0]


def test_the_wait_is_the_specs_25_seconds_by_default(rig: ApplyRig) -> None:
    assert rig.applies.agent_wait == 25.0
    assert applies_module.MCP_WAIT_S == 25.0


def test_an_agents_apply_still_queued_after_the_wait_answers_queued_and_the_save_goes_on(rig: ApplyRig) -> None:
    waiting(rig)
    p = rig.propose()
    queue_blocked(rig)
    out = early(rig, p)
    assert isinstance(out, Applied), out
    assert out.status == "queued"
    assert rig.saves() == 0
    assert known(rig.applies, out.change_id).status == "queued"
    rig.script_saved()
    rig.engine.release()
    threading_wait(lambda: known(rig.applies, out.change_id).status == "applied")
    assert rig.saves() == 1
    assert rig.trail.outcomes[out.change_id].status == "applied"
    assert rig.apply(p, applier=AGENT) == Applied(out.change_id, "applied")  # the repeat reads it (T1)


def test_an_agents_apply_whose_save_runs_past_the_wait_answers_pending(rig: ApplyRig) -> None:
    waiting(rig, 2.0)  # the job reaches its save in far less; the save is held, so the answer is the early one
    p = rig.propose()
    rig.engine.scripted["save"].extend([BLOCK, Gated(SAVED)])
    rig.engine.scripted["rebuild"].append(loaded())
    out = early(rig, p)
    assert isinstance(out, Applied), out
    assert out.status == "pending"
    assert out.change_id in rig.trail.pending  # the record is written before the save (unchanged)
    rig.engine.release("save")
    threading_wait(lambda: known(rig.applies, out.change_id).status == "applied")
    assert rig.saves() == 1


def test_an_agents_apply_that_ends_inside_the_wait_answers_its_outcome(rig: ApplyRig) -> None:
    waiting(rig, DEADLINE)
    p = rig.propose()
    rig.script_saved()
    out = rig.apply(p, applier=AGENT)
    assert isinstance(out, Applied), out
    assert out.status == "applied"


def test_an_agents_apply_refused_inside_the_wait_answers_the_refusal(rig: ApplyRig) -> None:
    waiting(rig, DEADLINE)
    p = rig.propose()
    rig.generation = 4  # the published generation moved since the preview: refused in the job
    assert code(rig.apply(p, applier=AGENT)) == ErrorCode.PREVIEW_STALE


def test_the_window_waits_for_the_save_whatever_the_agents_wait(rig: ApplyRig) -> None:
    waiting(rig, 0.01)
    p = rig.propose()
    rig.engine.scripted["save"].extend([BLOCK, Gated(SAVED)])
    rig.engine.scripted["rebuild"].append(loaded())
    answers: list[Applied | DomainError] = []
    worker = threading.Thread(target=lambda: answers.append(rig.apply(p, applier=WINDOW)))
    worker.start()
    threading_wait(lambda: "save" in [op for _, op in rig.engine.calls])
    worker.join(WAIT * 3)
    assert worker.is_alive()  # no early answer for the window
    assert answers == []
    rig.engine.release("save")
    worker.join(DEADLINE)
    assert len(answers) == 1
    answer = answers[0]
    assert isinstance(answer, Applied)
    assert answer.status == "applied"


def test_the_assistant_waits_as_an_agent_does(rig: ApplyRig) -> None:
    waiting(rig)
    assistant = Caller("assistant")
    p = rig.propose(binding=dataclasses.replace(BINDING, proposer=assistant))  # S0286: its own plan (was an agent's)
    queue_blocked(rig)
    out = early(rig, p, assistant)
    assert isinstance(out, Applied), out
    assert out.status == "queued"
    rig.script_saved()
    rig.engine.release()
    threading_wait(lambda: known(rig.applies, out.change_id).status == "applied")


def test_a_job_that_never_starts_after_the_answer_is_not_applied_and_frees_the_plan(
    rig: ApplyRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Must-not-pass: the change told `queued` stays `queued` (or turns "not found") once its job is cancelled before
    it starts; it saved nothing, so it is `not_applied` with the cancel's code, and the plan may be applied again."""
    waiting(rig)
    p = rig.propose()
    queue_blocked(rig)
    tickets: list[JobTicket] = []
    real = rig.jobs.submit

    def submit(spec: JobSpec, work: Any) -> Any:
        t = real(spec, work)
        if isinstance(t, JobTicket) and spec.kind == "save":
            tickets.append(t)
        return t

    monkeypatch.setattr(rig.jobs, "submit", submit)
    out = early(rig, p)
    assert isinstance(out, Applied), out
    assert out.status == "queued"
    assert rig.jobs.cancel(tickets[0].id) == "cancelled"
    threading_wait(lambda: known(rig.applies, out.change_id).status != "queued")
    s = known(rig.applies, out.change_id)
    assert (s.status, s.code) == ("not_applied", ErrorCode.JOB_CANCELLED)
    assert rig.plans.change_of(W1, p.plan_id) is None  # the claim is let go
    assert rig.plans.find(W1, p.plan_id) is not None
    assert rig.trail.pending == {}
    rig.engine.release()
    rig.script_saved()
    again = rig.apply(p, applier=AGENT)
    assert isinstance(again, Applied)
    assert again.change_id != out.change_id
    threading_wait(lambda: known(rig.applies, again.change_id).status == "applied")
    assert rig.saves() == 1


def test_a_job_the_window_saw_never_start_is_not_applied_too(rig: ApplyRig, monkeypatch: pytest.MonkeyPatch) -> None:
    """A queued job cancelled before it starts, on the window's path too (S0253, Decisions; a repeat may have named
    it): the change ends `not_applied` with its code, and its plan is freed."""
    p = rig.propose()
    queue_blocked(rig)
    tickets: list[JobTicket] = []
    real = rig.jobs.submit

    def submit(spec: JobSpec, work: Any) -> Any:
        t = real(spec, work)
        if isinstance(t, JobTicket) and spec.kind == "save":
            tickets.append(t)
        return t

    monkeypatch.setattr(rig.jobs, "submit", submit)
    answers: list[Applied | DomainError] = []
    worker = threading.Thread(target=lambda: answers.append(rig.apply(p)))
    worker.start()
    threading_wait(lambda: bool(tickets))
    change_id, _ = rig.plans.change_of(W1, p.plan_id) or ("", "")
    assert rig.jobs.cancel(tickets[0].id) == "cancelled"
    worker.join(DEADLINE)
    assert [code(a) for a in answers] == [ErrorCode.JOB_CANCELLED]
    s = known(rig.applies, change_id)
    assert (s.status, s.code) == ("not_applied", ErrorCode.JOB_CANCELLED)
    assert rig.plans.change_of(W1, p.plan_id) is None
    rig.engine.release()


@pytest.mark.parametrize(
    ("origin", "link"),
    [
        (None, None),
        ("http://127.0.0.1:51234", f"http://127.0.0.1:51234/w/{W1}/activity/{uuid_like(1)}"),
    ],
)
def test_the_link_is_the_changes_address_under_the_ui_origin(
    rig: ApplyRig, origin: str | None, link: str | None
) -> None:
    rig.applies = dataclasses.replace(rig.applies, ui_origin=origin)
    assert applies_module.change_link(rig.applies.ui_origin, W1, uuid_like(1)) == link


def test_only_a_change_whose_job_never_started_is_ended_not_applied() -> None:
    """Must-not-pass (S0253, the self-mutation's survivor): a change whose work started, or whose pending record is
    written, may have saved; `end_if_queued` never ends it `not_applied` (its work records what happened)."""
    memory = ChangeMemory()
    memory.queued(W1, "c-started")
    assert memory.start(W1, "c-started")
    assert not memory.end_if_queued(W1, "c-started", ErrorCode.JOB_CANCELLED)
    assert memory.get(W1, "c-started") == ("started", None, None)
    memory.recorded(W1, "c-started")
    assert not memory.end_if_queued(W1, "c-started", ErrorCode.JOB_CANCELLED)
    assert memory.get(W1, "c-started") == ("pending", None, None)
    memory.end(W1, "c-started", "applied", None)
    assert not memory.end_if_queued(W1, "c-started", ErrorCode.JOB_CANCELLED)
    assert memory.get(W1, "c-started") == ("ended", "applied", None)
    assert not memory.end_if_queued(W1, "c-unknown", ErrorCode.JOB_CANCELLED)
    assert memory.get(W1, "c-unknown") is None
    memory.queued(W1, "c-queued")
    assert memory.end_if_queued(W1, "c-queued", ErrorCode.JOB_CANCELLED)
    assert memory.get(W1, "c-queued") == ("ended", "not_applied", ErrorCode.JOB_CANCELLED)
    assert not memory.start(W1, "c-queued")  # its job, were it to run after all, does nothing


# -- S0253 round 1: the red team's and the verifier's cases ------------------------------------------------------------


def save_tickets(rig: ApplyRig, monkeypatch: pytest.MonkeyPatch) -> list[JobTicket]:
    tickets: list[JobTicket] = []
    real = rig.jobs.submit

    def submit(spec: JobSpec, work: Any) -> Any:
        t = real(spec, work)
        if isinstance(t, JobTicket) and spec.kind == "save":
            tickets.append(t)
        return t

    monkeypatch.setattr(rig.jobs, "submit", submit)
    return tickets


def finishers() -> int:
    return sum(1 for t in threading.enumerate() if t.name == "apply-finish")


def settled(rig: ApplyRig, change_id: str) -> str:
    threading_wait(lambda: known(rig.applies, change_id).status not in ("queued", "pending"))
    return known(rig.applies, change_id).status


def test_refusals_at_submit_never_push_a_saved_change_out_of_memory(
    rig: ApplyRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RT-1/F2 (the red team's A6): a change refused at its submit was never named to anyone, so it is forgotten, not
    ended; `MAX_ENDED` + a few refusals then leave an applied change whose outcome record could not be written (only the
    memory knows "applied") still `applied`, never `unknown`."""
    p = rig.propose()
    rig.script_saved()
    rig.trail.fail.add("outcome")
    out = rig.apply(p)
    assert isinstance(out, Applied)
    assert out.status == "applied"
    rig.trail.fail.discard("outcome")
    real = rig.jobs.submit
    full = [False]

    def submit(spec: JobSpec, work: Any) -> Any:
        return Failed(error(ErrorCode.ENGINE_QUEUE_FULL)) if full[0] else real(spec, work)

    monkeypatch.setattr(rig.jobs, "submit", submit)
    for _ in range(applies_module.MAX_ENDED + 4):
        q = rig.propose()
        full[0] = True
        assert code(rig.apply(q)) == ErrorCode.ENGINE_QUEUE_FULL
        full[0] = False
        assert rig.plans.change_of(W1, q.plan_id) is None  # the claim is let go
        rig.plans.workspace_closed()  # keep the store under its plan bound
    assert known(rig.applies, out.change_id).status == "applied"


def test_a_close_after_the_early_answer_ends_the_change_not_applied_and_saves_nothing(rig: ApplyRig) -> None:
    """@regression-guard: passes on b65e5eba; RT-2 (the red team's A1, the verifier's close case) pins that the app
    quitting while the told change is queued ends it `not_applied` with nothing saved."""
    waiting(rig)
    p = rig.propose()
    queue_blocked(rig)
    out = early(rig, p)
    assert isinstance(out, Applied)
    assert out.status == "queued"
    rig.jobs.close()
    s = (settled(rig, out.change_id), known(rig.applies, out.change_id).code)
    assert s == ("not_applied", ErrorCode.ENGINE_UNAVAILABLE)
    assert rig.saves() == 0
    assert rig.trail.pending == {}
    assert rig.plans.change_of(W1, p.plan_id) is None
    threading_wait(lambda: finishers() == 0)


def test_a_switch_after_the_early_answer_keeps_the_confirmed_save(rig: ApplyRig) -> None:
    """@regression-guard: passes on b65e5eba; RT-2 (the red team's A2) pins that a switch's quiesce waits for a
    confirmed save, so the change told `queued` saves and reads `applied`."""
    waiting(rig)
    p = rig.propose()
    queue_blocked(rig)
    out = early(rig, p)
    assert isinstance(out, Applied)
    assert out.status == "queued"
    rig.script_saved()
    rig.jobs.workspace_closing()
    rig.engine.release()
    assert settled(rig, out.change_id) == "applied"
    assert rig.saves() == 1
    assert rig.trail.outcomes[out.change_id].status == "applied"


SEEDS: Final = 25


@pytest.mark.parametrize("seed", range(SEEDS))
def test_the_deadline_racing_the_saves_end_never_misstates_it(rig: ApplyRig, seed: int) -> None:
    """@regression-guard: passes on b65e5eba. RT-3 (the red team's A4b): the save is held and let go at a random moment
    around the deadline. The early answer is never more than happened, the change always ends `applied`, and a repeat
    reads it."""
    rnd = random.Random(seed)  # noqa: S311 (timing jitter for a race test, not a secret)
    waiting(rig, 0.01 + rnd.random() * 0.01)
    p = rig.propose()
    rig.engine.scripted["save"].extend([BLOCK, Gated(SAVED)])
    rig.engine.scripted["rebuild"].append(loaded())
    timer = threading.Timer(0.005 + rnd.random() * 0.02, lambda: rig.engine.release("save"))
    timer.start()
    out = early(rig, p)
    timer.join()
    assert isinstance(out, Applied), out
    assert out.status in ("queued", "pending", "applied")
    if out.status == "applied":
        assert rig.trail.outcomes[out.change_id].status == "applied"
    assert settled(rig, out.change_id) == "applied"
    assert rig.saves() == 1
    assert rig.apply(p, applier=AGENT) == Applied(out.change_id, "applied")


@pytest.mark.parametrize("seed", range(SEEDS))
def test_a_cancel_racing_the_jobs_start_never_misstates_it(
    rig: ApplyRig, monkeypatch: pytest.MonkeyPatch, seed: int
) -> None:
    """@regression-guard: passes on b65e5eba. RT-3 (the red team's A3): the queue is let go and the told change's job
    cancelled at random moments. Whatever wins: `not_applied` only with nothing saved, `applied` only with one save
    and its outcome record, `unknown` only with its pending record written, the plan free only when nothing saved,
    and a repeat apply never contradicts the status."""
    rnd = random.Random(seed)  # noqa: S311 (timing jitter for a race test, not a secret)
    waiting(rig, 0.05)
    tickets = save_tickets(rig, monkeypatch)
    p = rig.propose()
    queue_blocked(rig)
    out = early(rig, p)
    assert isinstance(out, Applied)
    assert out.status == "queued"
    rig.script_saved()
    go = threading.Barrier(2)

    def release() -> None:
        go.wait()
        threading.Event().wait(rnd.random() * 0.003)
        rig.engine.release()

    t = threading.Thread(target=release)
    t.start()
    go.wait()
    threading.Event().wait(rnd.random() * 0.003)
    rig.jobs.cancel(tickets[0].id)
    t.join()
    status = settled(rig, out.change_id)
    saved = rig.saves()
    if status == "not_applied":
        assert saved == 0
        assert rig.plans.change_of(W1, p.plan_id) is None or out.change_id in rig.trail.pending
    elif status == "applied":
        assert (saved, rig.trail.outcomes[out.change_id].status) == (1, "applied")
    else:
        # a cancel that reached the running save before its commit point: "cannot tell" (S0238's rule, seen by the
        # red team in about 3 of 200 runs; cautious, never a false "saved" or "not saved")
        assert status == "unknown"
        assert out.change_id in rig.trail.pending  # its record came first, so the trail names it
    repeat = rig.apply(p, applier=AGENT)
    if isinstance(repeat, Applied) and repeat.change_id == out.change_id:
        assert repeat.status == status
    elif isinstance(repeat, Applied):
        assert (status, saved) == ("not_applied", 0)  # a new change only when the first saved nothing
        settled(rig, repeat.change_id)


# -- S0254 (S-U2 U2-3): the review markers, made under the trail's lock --------------------------------------------


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_the_markers_are_made_under_the_trails_lock(rig: ApplyRig) -> None:
    trail = FakeTrail(rig)
    applies = dataclasses.replace(rig.applies, trail=trail)
    assert applies.mark_reviewed(W1, (uuid_like(1), uuid_like(2))) == ReviewMarks((uuid_like(1), uuid_like(2)), ())
    assert trail.marks == [((uuid_like(1), uuid_like(2)), True)]


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_the_marks_wait_for_a_save_job_holding_the_trails_lock(rig: ApplyRig) -> None:
    """A save job holds the lock while it numbers its change and writes its records (and trims at a session's first
    save); a mark asked meanwhile makes its markers after it, never beside it."""
    trail = FakeTrail(rig)
    applies = dataclasses.replace(rig.applies, trail=trail)
    done: list[object] = []
    with rig.memory.records():
        t = threading.Thread(target=lambda: done.append(applies.mark_reviewed(W1, (uuid_like(1),))))
        t.start()
        t.join(0.3)
        assert done == []
        assert trail.marks == []
    t.join(DEADLINE)
    assert done == [ReviewMarks((uuid_like(1),), ())]


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_the_changes_reviewed_already_are_counted_under_the_lock_too(rig: ApplyRig) -> None:
    """Round 1 (RT F2): a change reviewed by rule (the window's own save) is counted by the locked step, so one the
    trim removed since the scan is never counted "marked"."""
    trail = FakeTrail(rig)
    applies = dataclasses.replace(rig.applies, trail=trail)
    got = applies.mark_reviewed(W1, (), (uuid_like(3),))
    assert got == ReviewMarks((uuid_like(3),), ())
    assert (trail.marks, trail.counted) == ([((), True)], [(uuid_like(3),)])


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_the_lists_scan_never_takes_the_trails_lock(rig: ApplyRig) -> None:
    """Round 1 (verifier F3; T4): the selection of a mark is the list's scan, read without the lock, so a mark never
    holds a save back while it reads the whole trail."""
    done: list[object] = []
    with rig.memory.records():
        t = threading.Thread(target=lambda: done.append(rig.applies.listed(W1)))
        t.start()
        t.join(DEADLINE)
    assert done == [()]


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_nothing_to_make_never_takes_the_lock_or_touches_the_trail(rig: ApplyRig) -> None:
    trail = FakeTrail(rig)
    applies = dataclasses.replace(rig.applies, trail=trail)
    done: list[object] = []
    with rig.memory.records():
        t = threading.Thread(target=lambda: done.append(applies.mark_reviewed(W1, (), ())))
        t.start()
        t.join(DEADLINE)
    assert done == [ReviewMarks((), ())]
    assert trail.marks == []


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_a_trail_that_cannot_be_written_answers_every_change_not_marked(rig: ApplyRig) -> None:
    """Never an error that claims a save's outcome (`TRAIL_UNAVAILABLE` says "did not save it"), never "marked"."""
    trail = FakeTrail(rig)
    trail.marks_fail = True
    applies = dataclasses.replace(rig.applies, trail=trail)
    got = applies.mark_reviewed(W1, (uuid_like(1), uuid_like(2)), (uuid_like(3),))
    # fix round 2 (RT2-F2): the one reviewed by rule cannot be checked, so it is in neither count, never "marked"
    assert got == ReviewMarks((), (uuid_like(1), uuid_like(2)))
    assert not rig.memory.records().locked()  # released after the failure


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_a_mark_through_the_real_trail_is_read_back_by_the_list(rig: ApplyRig, tmp_path: Path) -> None:
    applies, _, change_id = applied_on_disk(rig, tmp_path)
    before = applies.listed(W1)
    assert not isinstance(before, DomainError)
    assert [c.marker for c in before] == [False]
    assert applies.mark_reviewed(W1, (change_id,)) == ReviewMarks((change_id,), ())
    after = applies.listed(W1)
    assert not isinstance(after, DomainError)
    assert [(c.change_id, c.marker) for c in after] == [(change_id, True)]


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_four_marks_at_once_leave_every_record_as_it_was_and_mark_every_change(rig: ApplyRig, tmp_path: Path) -> None:
    """Adopted from the round 1 red team (RT-4): four tabs marking the same changes at once take turns at the lock;
    every answer is "marked" (an earlier tab's file is success), and no record byte or inode changes."""
    app = tmp_path / "app-local-data"
    app.mkdir()
    files = TrailFiles(AppFolder.of(app))
    ids = tuple(uuid_like(n) for n in range(1, 41))
    for n, i in enumerate(ids, start=1):
        files.write_pending(W1, pending(change_id=i, seq=n, workspace=W1))
    applies = dataclasses.replace(rig.applies, trail=files)
    folder = app / "local" / W1 / "activity"
    before = {p.name: (p.read_bytes(), p.stat().st_ino) for p in folder.iterdir()}
    out: list[ReviewMarks] = []
    threads = [threading.Thread(target=lambda: out.append(applies.mark_reviewed(W1, ids))) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(DEADLINE)
    assert [(set(o.marked), o.not_marked) for o in out] == [(set(ids), ())] * 4
    after = {p.name: (p.read_bytes(), p.stat().st_ino) for p in folder.iterdir()}
    assert {n: after[n] for n in before} == before
    assert set(after) - set(before) == {f"{i}.reviewed" for i in ids}


# -- S0256 (S-U2 U2-1, T1): the record's format 2, and a record of a newer format in every reader -------------------


def test_an_apply_records_format_2_with_the_proposals_diff_the_errors_saved_anyway_and_the_kinds(rig: ApplyRig) -> None:
    """The pending record holds what the proposal showed (B.2 item 6): per file its hunks, each new error the user
    saved anyway with its texts, each account's kind from the mirror the propose read, the entries as added, and no
    undo. It is written as format 2."""
    seen: list[tuple[str, ...]] = []

    def kinds(names: tuple[str, ...]) -> tuple[tuple[str, AccountKind], ...]:
        seen.append(names)
        return (("Assets:Cash", "Assets"),)

    p = rig.propose(rig.answer_v3(new_errors=(KEY_A,)), kinds=kinds)
    rig.script_saved()
    out = rig.apply(p, applier=WINDOW, acks=frozenset({KEY_A}))
    assert isinstance(out, Applied), out
    record = rig.trail.pending[out.change_id]
    assert seen == [("Assets:Cash",)]  # the net effect's accounts (and the broken balances', none here)
    assert record.diff == (RecordedDiff(str(rig.main), tuple(hunks(rig.after, (SPLICE,)))),)
    assert record.diff is not None
    assert record.diff[0].hunks[0].startswith("@@ ")
    assert '+2026-01-02 note Assets:Cash "s0117"\n' in record.diff[0].hunks[0]
    assert record.acknowledged_errors == (AckedError(KEY_A, "ValidationError", "m", None, None),)
    assert record.account_kinds == (("Assets:Cash", "Assets"),)
    assert record.undoes == ()
    assert record.entries is not None
    assert [(e.change, e.old) for e in record.entries] == [("added", None)]
    assert json.loads(encode_pending(record))["format"] == 3  # S1006: format 3, which holds format 2's fields


def test_a_plan_made_without_kinds_records_none_known(rig: ApplyRig) -> None:
    """A plan made with no kinds' lookup (the confirm's tools, S0117) keeps an empty map: every line's kind null."""
    p = rig.propose()
    rig.script_saved()
    out = rig.apply(p)
    assert isinstance(out, Applied), out
    record = rig.trail.pending[out.change_id]
    assert (record.account_kinds, record.acknowledged_errors) == ((), ())


def test_a_kinds_lookup_that_refuses_keeps_no_plan(rig: ApplyRig) -> None:
    """Fail closed (INV-22): a mirror that cannot be read refuses the propose, never a plan that says "no kind"."""
    rig.engine.scripted["preview"].append(rig.answer_v3())
    refused = error(ErrorCode.INTERNAL)  # any refusal the lookup answers
    ticket = submit_preview(
        rig.services, rig.target, rig.generation, MUTATOR, {"edits": []}, BINDING, None, lambda _n: refused
    )
    assert isinstance(ticket, JobTicket)
    out = ticket.wait(DEADLINE)
    assert out is not None
    assert getattr(getattr(out, "value", None), "error", None) == refused


NEWER_ID = uuid_like(95)


def newer_change(seq: int = 70, outcome: object = None) -> ScannedChange:
    return ScannedChange(NEWER_ID, Newer(4, AT, seq), outcome, False)  # pyright: ignore[reportArgumentType]


def test_numbering_counts_the_place_a_newer_record_holds(rig: ApplyRig) -> None:
    """The brief's question (a downgrade after format 3): a newer record's `seq` is its envelope's, and numbering
    counts it, so no place is given twice. Must not pass: the next change numbered 6 (beside GOOD's 5)."""
    trail = scanning(rig, GOOD, newer_change(70))
    applies = dataclasses.replace(rig.applies, trail=trail)
    p = rig.propose()
    rig.script_saved()
    got = applies.apply(W1, rig.ledger, p.plan_id, p.preview_hash, frozenset(), WINDOW)
    assert isinstance(got, Applied), got
    assert trail.pending[got.change_id].seq == 71


def test_a_newer_record_is_listed_by_its_time_and_place_never_damaged(rig: ApplyRig) -> None:
    """Must not pass: `TRAIL_RECORDS_DAMAGED` (or a list around it) for a trail with a newer record."""
    applies = dataclasses.replace(rig.applies, trail=scanning(rig, GOOD, newer_change(70)))
    rows = applies.listed(W1)
    assert isinstance(rows, tuple), rows
    newer = next(r for r in rows if r.change_id == NEWER_ID)
    assert (newer.seq, newer.summary, newer.newer, newer.status) == (70, Newer(4, AT, 70), True, "unknown")
    good = next(r for r in rows if r.change_id == GOOD.change_id)
    assert (isinstance(good.summary, Summary), good.newer) == (True, False)


def test_a_readable_record_beside_a_newer_outcome_is_listed_whole_and_unknown() -> None:
    """A newer outcome's status is not read: the change is `unknown` ("cannot tell"), never a guessed status."""
    row = listed_of(ScannedChange(CID, REC, Newer(2, AT, None), False), None)
    assert isinstance(row, Listed)
    assert isinstance(row.summary, Summary)
    assert (row.status, row.newer) == ("unknown", True)


def test_get_of_a_newer_change_says_newer_with_no_record(rig: ApplyRig) -> None:
    class Later(FakeTrail):
        @override
        def read(self, workspace: str, change_id: str) -> TrailRead:
            if change_id == NEWER_ID:
                return TrailRead(Newer(4, AT, 70), OutcomeRecord(NEWER_ID, AT, "applied", None))
            return super().read(workspace, change_id)

    applies = dataclasses.replace(rig.applies, trail=Later(rig))
    got = known(applies, NEWER_ID)
    assert (got.status, got.record, got.newer) == ("applied", None, True)
    assert known(applies, NEWER_ID).newer is True
    p = rig.propose()
    rig.script_saved()
    mine = rig.apply(p)
    assert isinstance(mine, Applied)
    assert known(rig.applies, mine.change_id).newer is False


def test_a_trail_with_a_newer_change_is_still_trimmed_around_it(rig: ApplyRig) -> None:
    """The trim's damage rule: a newer change is read whole and never trimmed; the changes past the bound around it
    still go (must not pass: nothing trimmed, or the newer change trimmed)."""
    old = ScannedChange(uuid_like(80), pending(change_id=uuid_like(80), seq=1, journal_tag="s0-job1"), None, False)
    trail = scanning(rig, old, newer_change(2), GOOD)
    applies = dataclasses.replace(rig.applies, trail=trail, trail_policy=TrailPolicy(max_changes=1))
    p = rig.propose()
    rig.script_saved()
    got = applies.apply(W1, rig.ledger, p.plan_id, p.preview_hash, frozenset(), WINDOW)
    assert isinstance(got, Applied), got
    assert [ids for ids, _ in trail.trims] == [(uuid_like(80),)]


def test_the_kinds_are_asked_for_a_broken_balances_account_outside_the_net_effect_too(rig: ApplyRig) -> None:
    """S0256 round 1 (verifier F1): a balance asserted on a parent (`Liabilities`) breaks while the net effect names
    only its child: the kinds are asked for the parent too, and the record keeps its kind (the window's balance
    sentence reads it). Must not pass: the kinds asked for the net effect's accounts alone."""
    broken = BrokenBalance(KEY_A, "Liabilities", "2024-01-10", "USD", "-14.50", "-19.00", "-4.50")
    seen: list[tuple[str, ...]] = []

    def kinds(names: tuple[str, ...]) -> tuple[tuple[str, AccountKind], ...]:
        seen.append(names)
        return (("Assets:Cash", "Assets"), ("Liabilities", "Liabilities"))

    p = rig.propose(rig.answer_v3(new_errors=(KEY_A,)), guard=lambda _errors: (broken,), kinds=kinds)
    rig.script_saved()
    out = rig.apply(p, applier=WINDOW, acks=frozenset({KEY_A}))
    assert isinstance(out, Applied), out
    assert seen == [("Assets:Cash", "Liabilities")]
    record = rig.trail.pending[out.change_id]
    assert record.kind_of("Liabilities") == "Liabilities"
    assert record.breaks_reconciled == (broken,)


@pytest.mark.parametrize("reviewed", [True, False, None])
@pytest.mark.parametrize(
    ("phase", "rec", "out"),
    [
        pytest.param(None, REC, OutcomeRecord(CID, AT, "applied", None), id="the outcome's"),
        pytest.param("ended", None, None, id="ended in memory"),
        pytest.param("pending", REC, None, id="saving"),
        pytest.param(None, REC, None, id="a record with no outcome"),
        pytest.param("queued", None, None, id="queued"),
    ],
)
def test_the_status_carries_the_changes_review_marker_on_every_path(
    rig: ApplyRig, phase: str | None, rec: object, out: object, reviewed: bool | None
) -> None:
    """S0263 fix round 1 (verifier V2): `changes.get` answers `reviewed` from the marker the trail read tells; must not
    pass: a path that drops it (the change would read "not reviewed" after a mark, or reviewed with none)."""
    s = status_answer(rig, phase, rec=rec, out=out, reviewed=reviewed)
    assert isinstance(s, ChangeStatus)
    assert s.marker is reviewed


@pytest.mark.parametrize(
    ("phase", "rec", "out", "window"),
    [
        pytest.param(None, pending(change_id=CID, applier=WINDOW), None, True, id="the window's record"),
        pytest.param(
            None, pending(change_id=CID, applier=WINDOW), OutcomeRecord(CID, AT, "applied", None), True, id="saved"
        ),
        pytest.param("ended", pending(change_id=CID, applier=WINDOW), None, True, id="ended in memory"),
        pytest.param("pending", pending(change_id=CID, applier=WINDOW), None, True, id="saving"),
        pytest.param(None, pending(change_id=CID, applier=AGENT), None, False, id="an agent's record"),
        pytest.param(None, Newer(4, AT, 70), None, False, id="a newer record: the list's rule"),
        pytest.param(None, Unreadable(), OutcomeRecord(CID, AT, "applied", None), None, id="a damaged record"),
        pytest.param(None, Unreadable(passing=True), None, None, id="a record that failed to read"),
        pytest.param(None, None, OutcomeRecord(CID, AT, "applied", None), None, id="an outcome with no record"),
        pytest.param("queued", None, None, None, id="queued, no record yet"),
    ],
)
def test_whether_the_window_saved_it_is_told_only_by_a_record_read(
    rig: ApplyRig, phase: str | None, rec: object, out: object, window: bool | None
) -> None:
    """S0263 fix round 2 (verifier R2-F1 ii): a change the window saved is reviewed by rule (D1), so with no marker
    `changes.get` answers `reviewed` from its applier; when its pending record cannot be read (or is not there) the
    applier cannot be told, and the answer is "cannot tell" (null). Must not pass: a damaged window save answered
    "not reviewed"."""
    s = status_answer(rig, phase, rec=rec, out=out, reviewed=False)
    assert isinstance(s, ChangeStatus)
    assert s.window is window
    assert answer_of(s, undone=NOT_TOLD).reviewed is (None if window is None else window)
    marked = status_answer(rig, phase, rec=rec, out=out, reviewed=True)
    assert isinstance(marked, ChangeStatus)
    assert answer_of(marked, undone=NOT_TOLD).reviewed is True  # a marker that is there tells it, whoever saved it


# -- S0286 (BL-0476; S0269 verifier F3; INV-13): an AI caller applies only a plan it proposed --------------------------

NOT_PROPOSER: Final = "PLAN_NOT_PROPOSED_BY_CALLER"
"""The refusal's code (a text here, so these tests fail by assertion on a base without it)."""

WINDOWS = dataclasses.replace(BINDING, proposer=WINDOW)
ASSISTANT = Caller("assistant", None, "thread-1")


def nothing_happened(rig: ApplyRig, p: Previewed) -> None:
    """A refusal before anything: the plan held and unclaimed, no record, no save."""
    assert rig.plans.find(W1, p.plan_id) is not None
    assert rig.plans.change_of(W1, p.plan_id) is None
    assert (rig.trail.pending, rig.saves()) == ({}, 0)


def test_an_agents_apply_of_the_windows_plan_is_refused_and_the_plan_stays_held(rig: ApplyRig) -> None:
    """BL-0476's test: the window previews P; an agent that names P (its id and hash) is refused before any claim,
    record or save, and the window's own apply of P then saves it, recorded the window's on both sides. Must not
    pass: the agent's apply saved ("You, saved by Claude Desktop"), or claimed P so the window's ⌘↵ answers the
    agent's change."""
    p = rig.propose(binding=WINDOWS)
    rig.script_saved()
    assert code(rig.apply(p, applier=AGENT)) == NOT_PROPOSER
    nothing_happened(rig, p)
    out = rig.apply(p, applier=WINDOW)
    assert isinstance(out, Applied), out
    assert out.status == "applied"
    record = rig.trail.pending[out.change_id]
    assert (record.proposer, record.applier) == (WINDOW, WINDOW)
    assert rig.saves() == 1


@pytest.mark.parametrize(
    ("proposer", "applier"),
    [
        pytest.param(AGENT, Caller("agent", "Claude Desktop", "conv-1", OTHER_KEY), id="another key, same name"),
        pytest.param(AGENT, Caller("agent", "Claude Desktop", "conv-1"), id="no key, the same name"),
        pytest.param(AGENT, Caller("agent", "Claude Desktop", "conv-2", APP_KEY), id="same key, another thread"),
        pytest.param(AGENT, Caller("agent", "Claude Desktop", None, APP_KEY), id="the same key, no conversation"),
        pytest.param(Caller("agent", "Claude Desktop", "conv-1"), AGENT, id="a keyed app, a keyless one's plan"),
        pytest.param(Caller("agent", "A"), Caller("agent", "B"), id="keyless, another name"),
        pytest.param(Caller("agent", "A"), Caller("agent", "A"), id="keyless, the same name"),
        pytest.param(AGENT, ASSISTANT, id="the assistant, an agent's plan"),
        pytest.param(ASSISTANT, AGENT, id="an agent, the assistant's plan"),
        pytest.param(ASSISTANT, Caller("assistant", None, "thread-2"), id="the assistant, another thread's plan"),
        pytest.param(WINDOW, ASSISTANT, id="the assistant, the window's plan"),
        pytest.param(WINDOW, Caller("agent"), id="a nameless agent, the window's plan"),
        pytest.param(Caller("window", "Claude Desktop", "conv-1"), AGENT, id="never matched by its fields alone"),
    ],
)
def test_an_ai_caller_that_did_not_propose_the_plan_is_refused(
    rig: ApplyRig, proposer: Caller, applier: Caller
) -> None:
    """D1, by key id since S1006 (K1c, design S-K §10, T4): the caller's identity (kind, key, conversation) is
    compared, for every AI applier, never the name. Another key under the same name, and an app without a key, are
    refused; an agent without a key never applies, even its "own" plan (every dispatched agent has one: fail closed);
    the last fails a rule that ignores the kind."""
    p = rig.propose(binding=dataclasses.replace(BINDING, proposer=proposer))
    rig.script_saved()
    assert code(rig.apply(p, applier=applier)) == NOT_PROPOSER
    nothing_happened(rig, p)


def test_a_renamed_key_applies_the_plan_it_proposed_under_its_old_name(rig: ApplyRig) -> None:
    """S1006 (K1c, T4's rename test): the user renamed the key between the propose and the apply; the app is the same
    key, so the apply is its own. The record keeps both names as they were at each step. Must not pass: a rule that
    compares names refuses it."""
    renamed = Caller("agent", "Ledger helper", "conv-1", APP_KEY)
    p = rig.propose(binding=BINDING)
    rig.script_saved()
    out = rig.apply(p, applier=renamed)
    assert isinstance(out, Applied), out
    record = rig.trail.pending[out.change_id]
    assert (record.proposer, record.applier) == (AGENT, renamed)


def test_an_agents_apply_of_the_windows_undo_plan_is_refused(rig: ApplyRig) -> None:
    """D3: an undo's plan is a plan like any other; the window's Undo applied by an agent is refused, and the
    window's own apply of it undoes the change."""
    c = applied_change(rig)
    p = rig.propose(binding=dataclasses.replace(undo_binding(c), proposer=WINDOW))
    rig.script_saved()
    assert code(rig.apply(p, applier=AGENT)) == NOT_PROPOSER
    assert rig.plans.find(W1, p.plan_id) is not None
    assert rig.plans.change_of(W1, p.plan_id) is None
    assert rig.saves() == 1  # C's save only
    out = rig.apply(p, applier=WINDOW)
    assert isinstance(out, Applied), out
    assert rig.trail.pending[out.change_id].undoes == (c,)


def test_the_refusal_comes_before_the_repeat_answer_and_the_hash(rig: ApplyRig) -> None:
    """D4: once the window applied P, an agent that names P is refused, never told P's change and status (the
    repeat's answer, T1); with a wrong hash it is refused too, never `PREVIEW_STALE`; across a switch away and back
    (the used ids are kept) the same."""
    p = rig.propose(binding=WINDOWS)
    rig.script_saved()
    first = rig.apply(p, applier=WINDOW)
    assert isinstance(first, Applied), first
    assert code(rig.apply(p, applier=AGENT)) == NOT_PROPOSER
    assert code(rig.apply(p, applier=AGENT, preview_hash="0" * 64)) == NOT_PROPOSER
    rig.plans.workspace_closed()
    rig.plans.workspace_opened(W1)
    assert code(rig.apply(p, applier=AGENT)) == NOT_PROPOSER
    assert rig.apply(p, applier=WINDOW) == first  # the window's repeat still reads its change
    assert rig.saves() == 1


def test_an_agent_naming_the_windows_claimed_plan_is_refused_never_told_its_change(rig: ApplyRig) -> None:
    """D4: while the window's apply of P waits in the queue (P claimed), an agent that names P is refused, never
    answered the window's change `queued`."""
    p = rig.propose(binding=WINDOWS)
    queue_blocked(rig)
    answers: list[Applied | DomainError] = []
    first = threading.Thread(target=lambda: answers.append(rig.apply(p, applier=WINDOW)))
    first.start()
    threading_wait(lambda: rig.plans.change_of(W1, p.plan_id) is not None)
    assert code(rig.apply(p, applier=AGENT)) == NOT_PROPOSER
    assert code(rig.apply(p, applier=AGENT, preview_hash="0" * 64)) == NOT_PROPOSER
    rig.script_saved()
    rig.engine.release()
    first.join(DEADLINE)
    [out] = answers
    assert isinstance(out, Applied), out
    assert out.status == "applied"
    assert rig.saves() == 1


def test_an_ai_caller_applies_its_own_plan_and_the_window_applies_any(rig: ApplyRig) -> None:
    """@regression-guard (passes on the base by design: what the check must keep allowed). D1, D2, D3: an agent
    applies its own plan (and repeats it), its own undo plan; the window applies an agent's plan, recorded the
    agent's and saved by the window."""
    own = rig.propose()
    rig.script_saved()
    out = rig.apply(own, applier=AGENT)
    assert isinstance(out, Applied), out
    assert rig.apply(own, applier=AGENT) == out
    undo = rig.propose(binding=undo_binding(out.change_id))
    rig.script_saved()
    undone_out = rig.apply(undo, applier=AGENT)
    assert isinstance(undone_out, Applied), undone_out
    agents = rig.propose()
    rig.script_saved()
    by_window = rig.apply(agents, applier=WINDOW)
    assert isinstance(by_window, Applied), by_window
    record = rig.trail.pending[by_window.change_id]
    assert (record.proposer, record.applier) == (AGENT, WINDOW)
    assert rig.saves() == 3


def test_a_plan_the_store_no_longer_has_is_answered_by_the_checks_for_an_ai_caller(rig: ApplyRig) -> None:
    """@regression-guard (passes on the base by design). D4: no proposer to compare; the confirm's checks answer as
    before, and nothing is written."""
    assert code(rig.applies.apply(W1, rig.ledger, "p-unknown", "0" * 64, frozenset(), AGENT)) == (
        ErrorCode.PLAN_UNKNOWN
    )
    assert (rig.trail.pending, rig.saves()) == ({}, 0)


def test_an_ai_caller_naming_an_expired_plan_of_another_is_told_it_expired(rig: ApplyRig) -> None:
    """D4 (S0286 verifier F1): an expired plan is no longer held, so it has no proposer to compare, and the checks
    answer `PLAN_EXPIRED` as before, never the proposer refusal; nothing is written. Kills the mutant that drops
    `PlanStore.proposer_of`'s `_drop_expired`."""
    p = rig.propose(binding=WINDOWS)
    rig.clock.at = T0 + timedelta(minutes=15)  # past the plan's time to live
    assert code(rig.apply(p, applier=AGENT)) == ErrorCode.PLAN_EXPIRED
    assert (rig.trail.pending, rig.saves()) == ({}, 0)


# -- S0291 (BL-0431; S0253 round 2, V2-1): a change named by an answer and then refused at its submit ------------------


def refused_at_submit_after(
    rig: ApplyRig, monkeypatch: pytest.MonkeyPatch, inside: Callable[[], object]
) -> list[object]:
    """The next save's submit runs `inside` (an apply that reads the claim meanwhile), then the queue refuses that
    job; later submits go to the queue."""
    real = rig.jobs.submit
    seen: list[object] = []

    def submit(spec: JobSpec, work: Any) -> Any:
        if spec.kind != "save" or seen:
            return real(spec, work)
        seen.append(None)
        seen[0] = inside()
        return Failed(error(ErrorCode.ENGINE_QUEUE_FULL))

    monkeypatch.setattr(rig.jobs, "submit", submit)
    return seen


def test_s0291_a_repeat_told_queued_before_a_refusal_at_submit_then_reads_not_applied(
    rig: ApplyRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Must-not-pass: the repeat's caller was told `queued` with the change's id; the id then reads "not found" (the
    change forgotten), or `queued` for a job that will never run. It reads `not_applied` with the queue's code, nothing
    saved, and the plan may be applied again."""
    p = rig.propose()
    seen = refused_at_submit_after(rig, monkeypatch, lambda: rig.apply(p))
    assert code(rig.apply(p)) == ErrorCode.ENGINE_QUEUE_FULL
    [told] = seen
    assert isinstance(told, Applied)
    assert told.status == "queued"
    change_id = told.change_id
    s = known(rig.applies, change_id)
    assert (s.status, s.code) == ("not_applied", ErrorCode.ENGINE_QUEUE_FULL)
    assert rig.trail.pending == {}
    assert rig.saves() == 0
    assert rig.plans.change_of(W1, p.plan_id) is None  # the claim is let go: the plan may be applied again
    rig.script_saved()
    again = rig.apply(p)
    assert isinstance(again, Applied)
    assert again.status == "applied"
    assert again.change_id != change_id
    assert (known(rig.applies, change_id).status, rig.saves()) == ("not_applied", 1)


def test_s0291_an_apply_that_lost_the_claim_names_the_winner_so_its_refusal_is_not_applied(
    rig: ApplyRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The second way an answer names a queued change: a concurrent first apply that lost the claim (the branch itself,
    not `_repeat`: verifier F1) answers the winner's id (`queued`); the winner's refusal at submit then ends it
    `not_applied`, never forgets it."""
    p = rig.propose()
    reached = losing_the_claim(rig, monkeypatch, p)
    assert rig.apply(p) == Applied("c-first", "queued")
    [loser] = reached
    assert rig.memory.get(W1, loser) is None  # the loser's own change is forgotten
    assert rig.memory.refused_at_submit(W1, "c-first", ErrorCode.ENGINE_QUEUE_FULL)
    assert rig.memory.get(W1, "c-first") == ("ended", "not_applied", ErrorCode.ENGINE_QUEUE_FULL)


def test_s0291_changes_get_and_changes_list_never_name_a_queued_change(
    rig: ApplyRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D1's must-not-pass (verifier F2): only an answer names a change. `changes.get` (`status`) and `changes.list`
    (`listed`) read a queued change without naming it, so its refusal at submit still forgets it (RT-1: a caller that
    guesses ids takes no ended slot)."""
    rig.memory.queued(W1, "c-quiet")
    assert known(rig.applies, "c-quiet").status == "queued"

    def scan(workspace: str, keep: Callable[[ScannedChange], Any]) -> tuple[Any, ...]:
        # a scan that meets the queued id (its records gone between the listing and the read), so `listed` reads it
        return (keep(ScannedChange("c-quiet", None, None, False)),)

    monkeypatch.setattr(rig.trail, "scan", scan)
    assert not isinstance(rig.applies.listed(W1), DomainError)
    assert rig.memory.refused_at_submit(W1, "c-quiet", ErrorCode.ENGINE_QUEUE_FULL)
    assert rig.memory.get(W1, "c-quiet") is None
    assert code(rig.applies.status(W1, "c-quiet")) == ErrorCode.CHANGE_NOT_FOUND


def test_s0291_a_change_no_answer_named_is_still_forgotten_at_a_refusal_at_submit() -> None:
    """Must-not-pass of the other side (S0253 round 1, RT-1): a refusal at submit of a change no answer named takes no
    ended slot, so a flood of refusals never pushes a saved change out of memory; `changes.get`'s read names nothing.
    A change that started is never ended or forgotten by it (its work records what happened)."""
    memory = ChangeMemory()
    memory.queued(W1, "c-quiet")
    assert memory.get(W1, "c-quiet") == ("queued", None, None)  # a plain read (`changes.get`) names nothing
    assert memory.refused_at_submit(W1, "c-quiet", ErrorCode.ENGINE_QUEUE_FULL)
    assert memory.get(W1, "c-quiet") is None
    memory.queued(W1, "c-named")
    assert memory.get(W1, "c-named", name=True) == ("queued", None, None)
    assert memory.refused_at_submit(W1, "c-named", ErrorCode.WORKSPACE_NOT_OPEN)
    assert memory.get(W1, "c-named") == ("ended", "not_applied", ErrorCode.WORKSPACE_NOT_OPEN)
    memory.queued(W1, "c-started")
    assert memory.get(W1, "c-started", name=True) is not None
    assert memory.start(W1, "c-started")
    assert not memory.refused_at_submit(W1, "c-started", ErrorCode.ENGINE_QUEUE_FULL)
    assert memory.get(W1, "c-started") == ("started", None, None)
    assert not memory.refused_at_submit(W1, "c-unknown", ErrorCode.ENGINE_QUEUE_FULL)


def test_s0291_named_refusals_at_submit_never_push_a_change_whose_job_ran_out_of_memory() -> None:
    """Must-not-pass (RT-1's flood, by the named path): refusals at submit that an answer named keep their own
    `MAX_ENDED` slots, so any number of them leaves an applied change known only to memory `applied`; past the bound
    the oldest refused one is forgotten."""
    memory = ChangeMemory(max_ended=2)
    memory.queued(W1, "c-saved")
    assert memory.start(W1, "c-saved")
    memory.end(W1, "c-saved", "applied", None)
    for n in range(3):
        memory.queued(W1, f"c-refused-{n}")
        memory.get(W1, f"c-refused-{n}", name=True)
        assert memory.refused_at_submit(W1, f"c-refused-{n}", ErrorCode.ENGINE_QUEUE_FULL)
    assert memory.get(W1, "c-saved") == ("ended", "applied", None)
    assert memory.get(W1, "c-refused-0") is None
    assert memory.get(W1, "c-refused-2") == ("ended", "not_applied", ErrorCode.ENGINE_QUEUE_FULL)


# -- an AI app's changes per hour (S1008, BL-0518 K2; design S-K §6, T3) ----------------------------------------------


def limited(rig: ApplyRig, per_hour: int, may: str = "change") -> None:
    rig.keys[APP_KEY] = key_entry(APP_KEY, per_hour, may)


def applied(out: object) -> Applied:
    assert isinstance(out, Applied), out
    assert out.status == "applied", out
    return out


@pytest.mark.error_code("AGENT_CHANGE_LIMIT")
def test_s1008_an_app_at_its_limit_is_refused_before_the_claim_and_nothing_is_saved_or_recorded(rig: ApplyRig) -> None:
    """Must not pass: an AI app's apply past its changes per hour claims its plan, records a change or saves. The plan
    stays held (unclaimed): the window can still save it."""
    limited(rig, 1)
    rig.script_saved()
    applied(rig.apply(rig.propose(), applier=AGENT))
    p = rig.propose()
    refused = rig.apply(p, applier=AGENT)
    assert code(refused) == ErrorCode.AGENT_CHANGE_LIMIT
    assert isinstance(refused, DomainError)
    assert refused.details == AgentChangeLimitDetails(name="Claude Desktop", per_hour=1, minutes=60)
    assert rig.saves() == 1
    assert len(rig.trail.pending) == 1
    assert rig.services.plans.change_of(W1, p.plan_id) is None  # never claimed
    rig.script_saved()
    applied(rig.apply(p, applier=WINDOW))  # the plan stays the user's to save


def test_s1008_the_window_and_the_assistant_never_count(rig: ApplyRig) -> None:
    """Design §6: "The built-in AI Assistant has no key and no limit"; the window is the person."""
    limited(rig, 1)
    rig.script_saved()
    applied(rig.apply(rig.propose(), applier=AGENT))
    for _ in range(2):
        rig.script_saved()
        applied(rig.apply(rig.propose(), applier=WINDOW))
    assistant = Caller("assistant", None, "t1")
    for _ in range(2):
        rig.script_saved()
        applied(rig.apply(rig.propose(binding=dataclasses.replace(BINDING, proposer=assistant)), applier=assistant))
    assert rig.limit.held() == {APP_KEY: 1}


def test_s1008_a_repeat_apply_at_the_limit_answers_the_same_change(rig: ApplyRig) -> None:
    """T3's test: a repeat apply at the limit answers the same change id and status, so the app is never pushed to
    propose a saved change again."""
    limited(rig, 1)
    rig.script_saved()
    p = rig.propose()
    first = applied(rig.apply(p, applier=AGENT))
    again = applied(rig.apply(p, applier=AGENT))
    assert again.change_id == first.change_id
    assert rig.limit.held() == {APP_KEY: 1}


def test_s1008_an_apply_the_confirm_refuses_never_counts(rig: ApplyRig) -> None:
    limited(rig, 1)
    p = rig.propose()
    assert code(rig.apply(p, applier=AGENT, preview_hash="sha256:" + "0" * 64)) == ErrorCode.PREVIEW_STALE
    assert rig.limit.held() == {}
    rig.script_saved()
    applied(rig.apply(p, applier=AGENT))


def test_s1008_an_apply_that_loses_the_claim_gives_its_place_back(
    rig: ApplyRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T3: the reservation is released when the claim is lost (`plans.claim` answers another change, or none)."""
    limited(rig, 1)
    p = rig.propose()

    def lost(workspace: str, plan_id: str, change_id: str) -> str | None:
        return None  # another apply took the plan meanwhile

    monkeypatch.setattr(rig.services.plans, "claim", lost)
    assert isinstance(rig.apply(p, applier=AGENT), DomainError)
    assert rig.limit.held() == {}


def test_s1008_an_apply_whose_save_is_refused_still_counts(rig: ApplyRig) -> None:
    """Design §6: counted once it reaches its claim, "whatever its outcome"."""
    limited(rig, 1)
    rig.engine.scripted["save"].append({**SAVED, "outcome": "refused", "reason": "ledger_changed", "unchanged": True})
    assert code(rig.apply(rig.propose(), applier=AGENT)) == ErrorCode.LEDGER_EXTERNALLY_CHANGED
    assert code(rig.apply(rig.propose(), applier=AGENT)) == ErrorCode.AGENT_CHANGE_LIMIT


@pytest.mark.error_code("AGENT_READ_ONLY")
def test_s1008_a_key_set_to_read_only_after_the_dispatch_cannot_claim(rig: ApplyRig) -> None:
    """D6: the reservation reads the key's level in force; a key set to "Read only" between the dispatch and the
    claim is refused with nothing claimed (a save already claimed finishes: design §7)."""
    limited(rig, 60, "read")
    p = rig.propose()
    assert code(rig.apply(p, applier=AGENT)) == ErrorCode.AGENT_READ_ONLY
    assert rig.services.plans.change_of(W1, p.plan_id) is None
    assert rig.saves() == 0


@pytest.mark.error_code("AGENT_NO_KEY")
def test_s1008_a_key_revoked_after_the_dispatch_cannot_claim(rig: ApplyRig) -> None:
    del rig.keys[APP_KEY]
    p = rig.propose()
    assert code(rig.apply(p, applier=AGENT)) == ErrorCode.AGENT_NO_KEY
    assert rig.services.plans.change_of(W1, p.plan_id) is None
    assert rig.saves() == 0


def test_s1008_concurrent_applies_at_the_limit_claim_no_more_than_it(rig: ApplyRig) -> None:
    """Must not pass (design §6: "four calls at once cannot overshoot"): four applies of four plans at once by an app
    of 2 per hour; exactly 2 reach their claim (and save), 2 are refused."""
    limited(rig, 2)
    plans = [rig.propose() for _ in range(4)]
    for _ in range(2):
        rig.script_saved()
    barrier = threading.Barrier(4)
    answers: list[Applied | DomainError] = []
    lock = threading.Lock()

    def go(p: Previewed) -> None:
        barrier.wait(DEADLINE)
        out = rig.apply(p, applier=AGENT)
        with lock:
            answers.append(out)

    workers = [threading.Thread(target=go, args=(p,), daemon=True) for p in plans]
    for w in workers:
        w.start()
    for w in workers:
        w.join(DEADLINE)
    assert len(answers) == 4
    assert sorted(code(a) if isinstance(a, DomainError) else a.status for a in answers) == [
        ErrorCode.AGENT_CHANGE_LIMIT,
        ErrorCode.AGENT_CHANGE_LIMIT,
        "applied",
        "applied",
    ]
    assert rig.saves() == 2


class HeldAfterReserve(ChangesPerHour):
    """S1008 fix round 1 (red team F1): the first reservation's apply is held just after its reservation, before its
    claim, until the test lets it go (`go_on`); `second_in` tells that a second reservation was asked."""

    def __init__(self, rig: ApplyRig) -> None:
        super().__init__(rig.keys.get, lambda: rig.now)
        self.calls = 0
        self.first_in = threading.Event()
        self.second_in = threading.Event()
        self.go_on = threading.Event()

    @override
    def reserve(self, key_id: str, plan: PlanRef) -> Reservation | DomainError:
        self.calls += 1
        out = super().reserve(key_id, plan)
        if self.calls == 1:
            self.first_in.set()
            assert self.go_on.wait(DEADLINE)
        else:
            self.second_in.set()
        return out


def test_s1008_a_repeat_at_the_last_place_waits_for_the_first_applys_claim_and_answers_its_change(
    rig: ApplyRig,
) -> None:
    """Must not pass (red team F1; T3): with one place left, apply A of a plan reserves it and is held before its
    claim; apply B of the same plan (the app's retry) passes the confirm, is refused the place, and must answer A's
    change once A has claimed, never `AGENT_CHANGE_LIMIT` for a change A saves. A is let go once B's place has been
    refused, so on a no-wait mutant the outcome hangs on whether B's repeat beats A's claim (in practice it fails
    every run); the deterministic form, which lets A go only from inside B's wait, is
    `test_applies_limit_races.py::test_the_retry_waits_for_the_first_apply_and_answers_its_change` (V2-2)."""
    limited(rig, 1)
    rig.script_saved()
    p = rig.propose()
    held = HeldAfterReserve(rig)
    rig.applies = dataclasses.replace(rig.applies, limit=held)
    answers: dict[str, Applied | DomainError] = {}
    first = threading.Thread(target=lambda: answers.__setitem__("A", rig.apply(p, applier=AGENT)), daemon=True)
    first.start()
    assert held.first_in.wait(DEADLINE)
    second = threading.Thread(target=lambda: answers.__setitem__("B", rig.apply(p, applier=AGENT)), daemon=True)
    second.start()
    assert held.second_in.wait(DEADLINE)  # B was refused the last place (A holds it, unclaimed)
    held.go_on.set()
    first.join(DEADLINE)
    second.join(DEADLINE)
    assert not first.is_alive()
    assert not second.is_alive()
    a = applied(answers["A"])
    b = answers["B"]
    assert isinstance(b, Applied), b  # never AGENT_CHANGE_LIMIT for the change A saved
    assert b.change_id == a.change_id
    assert rig.saves() == 1
    assert held.held() == {APP_KEY: 1}


def test_s1008_a_repeat_racing_the_first_apply_at_the_limit_answers_its_change(
    rig: ApplyRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verifier round 1, V1 (T3): a repeat that got past step 1 and the confirm before the first apply claimed, and
    whose place is refused after the first has claimed and saved, answers the first's change (the second `_repeat`),
    never `AGENT_CHANGE_LIMIT`."""
    limited(rig, 1)
    rig.script_saved()
    p = rig.propose()
    real = WorkspaceApplies._reserve  # pyright: ignore[reportPrivateUsage]
    first: list[Applied | DomainError] = []
    started: list[bool] = []

    def reserve_after_the_first_claims(self: WorkspaceApplies, applier: Caller, plan: PlanRef) -> object:
        if not started:
            started.append(True)
            first.append(rig.apply(p, applier=AGENT))  # the first apply runs to its end now
        return real(self, applier, plan)

    monkeypatch.setattr(WorkspaceApplies, "_reserve", reserve_after_the_first_claims)
    repeat = rig.apply(p, applier=AGENT)
    (one,) = first
    assert isinstance(one, Applied), one
    assert isinstance(repeat, Applied), repeat
    assert repeat.change_id == one.change_id
    assert rig.saves() == 1
    assert rig.limit.held() == {APP_KEY: 1}


# -- a draft's plan given up (S1013; owner's policy A of 2026-12-18, "a proposed draft is final") ------------------


def restarted_applies(rig: ApplyRig, tmp_path: Path, **policy: Any) -> WorkspaceApplies:
    """The same trail with a new plan store (a restart), as a new run of the app reads it."""
    plans = PlanStore(rig.clock, PlanPolicy(**policy))
    return WorkspaceApplies(
        dataclasses.replace(rig.services, plans=plans),
        rig.trail,
        ChangeMemory(),
        tmp_path / "app",
        tmp_path / "cache",
        limit=rig.limit,
    )


def test_a_drafts_plan_no_apply_holds_is_let_go_and_free(rig: ApplyRig) -> None:
    p = rig.propose()
    assert rig.applies.release_plan(W1, p.plan_id) == "free"
    assert isinstance(rig.apply(p), DomainError)  # let go: never saved after
    assert rig.saves() == 0
    assert rig.applies.release_plan(W1, p.plan_id) == "free"  # let go in this run: still known never saved


def test_a_drafts_plan_let_go_unconfirmed_in_this_run_is_free_whatever_the_trail_holds(rig: ApplyRig) -> None:
    """Round 2 (V2-2): a plan a switch dropped was never saved; a record set aside long ago, of another change, does
    not matter (no inference from the trail)."""
    p = rig.propose()
    rig.plans.workspace_closed()
    assert rig.plans.fate(W1, p.plan_id) == "gone"
    rig.trail.set_aside_count = lambda _w: 1  # type: ignore[method-assign]
    assert rig.applies.release_plan(W1, p.plan_id) == "free"


def test_a_drafts_plan_whose_save_landed_is_applied_and_one_refused_is_free(rig: ApplyRig) -> None:
    p = rig.propose()
    rig.script_saved()
    assert isinstance(rig.apply(p), Applied)
    assert rig.applies.release_plan(W1, p.plan_id) == "applied"
    q = rig.propose()
    rig.engine.scripted["save"].append({**SAVED, "outcome": "refused", "reason": "ledger_changed", "unchanged": True})
    rig.apply(q)
    assert rig.applies.release_plan(W1, q.plan_id) == "free"


def test_a_drafts_plan_whose_save_runs_is_in_flight_and_one_that_cannot_tell_is_unknown(rig: ApplyRig) -> None:
    p = rig.propose()
    rig.engine.scripted["save"].append({**SAVED, "outcome": "not_saved", "reason": "io_error", "open_journal": True})
    rig.apply(p)
    assert rig.applies.release_plan(W1, p.plan_id) == "unknown"  # its save may have landed
    q = rig.propose()
    rig.trail.hold.clear()
    rig.script_saved()
    worker = threading.Thread(target=lambda: rig.apply(q))
    worker.start()
    threading_wait(lambda: rig.plans.change_of(W1, q.plan_id) is not None)
    assert rig.applies.release_plan(W1, q.plan_id) == "in_flight"
    rig.trail.hold.set()
    worker.join(DEADLINE)
    assert rig.applies.release_plan(W1, q.plan_id) == "applied"


def test_a_plan_this_run_does_not_know_is_unknown_never_free(rig: ApplyRig, tmp_path: Path) -> None:
    """Round 1 RT-1/RT-2 and round 2 V2-1/V2-4 (High, owner's policy A): after a restart, past the store's memory of
    used ids, or an id never seen, the plan's fate is not this run's to tell: `unknown`, never `free` (which let a
    saved draft's adds be planned again), whatever the trail holds or no longer holds. Must not pass: `free`."""
    p = rig.propose()
    rig.script_saved()
    assert isinstance(rig.apply(p), Applied)
    assert restarted_applies(rig, tmp_path).release_plan(W1, p.plan_id) == "unknown"
    rig.trail.pending.clear()  # the trim removed its record
    rig.trail.outcomes.clear()
    assert restarted_applies(rig, tmp_path).release_plan(W1, p.plan_id) == "unknown"
    assert restarted_applies(rig, tmp_path).release_plan(W1, "p-never") == "unknown"


def test_a_plan_the_store_forgot_after_later_applies_is_unknown(rig: ApplyRig) -> None:
    """RT-1: the store remembers at most `max_used` taken plans (here 1, standing for 256 later applies)."""
    rig.plans = PlanStore(rig.clock, PlanPolicy(max_used=1))
    rig.services = dataclasses.replace(rig.services, plans=rig.plans)
    rig.applies = dataclasses.replace(rig.applies, services=rig.services)
    p = rig.propose()
    rig.script_saved()
    assert isinstance(rig.apply(p), Applied)
    q = rig.propose()
    rig.script_saved()
    assert isinstance(rig.apply(q), Applied)
    assert rig.plans.fate(W1, p.plan_id) == "unknown"
    assert rig.applies.release_plan(W1, p.plan_id) == "unknown"


def test_r1_the_kept_plan_binds_the_proposes_review_reasons_and_its_summary_from_the_entries(rig: ApplyRig) -> None:
    """Round 1 (found while fixing V1): the kept plan's binding dropped `review_reasons`, so the hash did not bind
    them; and the summary is made from the entries the kept plan lists (V1)."""
    binding = dataclasses.replace(BINDING, review_reasons=(("drops_import_key", 1),))
    rig.engine.scripted["preview"].append(rig.answer_v3())
    ticket = submit_preview(
        rig.services,
        rig.target,
        rig.generation,
        MUTATOR,
        {"edits": []},
        binding,
        summary=lambda entries: f"listed {None if entries is None else len(entries)}",
    )
    assert isinstance(ticket, JobTicket)
    out = ticket.wait(DEADLINE)
    value = getattr(out, "value", None)
    assert isinstance(value, Previewed), out
    kept = rig.plans.find(W1, value.plan_id)
    assert kept is not None
    assert kept.binding.review_reasons == (("drops_import_key", 1),)
    assert kept.binding.summary == "listed 1"


def test_a_taken_plan_whose_save_is_pending_or_not_yet_recorded_is_in_flight(rig: ApplyRig) -> None:
    """Round 3 (V3-1): a job that took the plan, before and after its pending record, runs a save that may land:
    `in_flight`, never `free`. Must not pass: `queued` or `pending` mapped to `free`."""
    p = rig.propose()
    rig.memory.queued(W1, "c3")
    assert rig.plans.claim(W1, p.plan_id, "c3") == "c3"
    assert rig.memory.start(W1, "c3")
    assert rig.plans.take(W1, p.plan_id, "c3") is not None
    assert rig.applies.release_plan(W1, p.plan_id) == "in_flight"  # taken, no record yet
    rig.memory.recorded(W1, "c3")
    assert rig.applies.release_plan(W1, p.plan_id) == "in_flight"  # pending: its save runs


def test_a_claimed_plan_that_expires_before_its_job_takes_it_is_free_and_never_saved(rig: ApplyRig) -> None:
    """Round 3 (V3-2): a claim whose job has not started yet, then the plan's TTL: `release` lets it go, and the job's
    take fails, so nothing is saved from it."""
    p = rig.propose()
    rig.memory.queued(W1, "c1")
    assert rig.plans.claim(W1, p.plan_id, "c1") == "c1"
    assert rig.applies.release_plan(W1, p.plan_id) == "in_flight"
    rig.clock.at = T0 + timedelta(minutes=16)
    assert rig.applies.release_plan(W1, p.plan_id) == "free"
    assert rig.plans.take(W1, p.plan_id, "c1") is None
    assert rig.saves() == 0


def test_s1048_a_change_the_assistant_applied_is_not_the_windows() -> None:
    """S1048 (BL-1138; verifier F3, mutant M19; the verifier's proposed test): a change the built-in assistant applied
    is not the window's, so `changes.get` never calls it reviewed by rule (ADR-0076; S-U2 D1: only the person pressing
    Save reviews)."""
    from app.platform.callers import WINDOW, Caller
    from app.workspaces.applies import _window_of  # pyright: ignore[reportPrivateUsage]
    from tests.platform.test_trail import pending

    chat = Caller("assistant", None, "chat-1")
    assert _window_of(pending(proposer=chat, applier=chat)) is False
    assert _window_of(pending(proposer=chat, applier=WINDOW)) is True
