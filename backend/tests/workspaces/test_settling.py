"""Settling a change a crash left `unknown`, at open, after recovery (`app.workspaces.settling`; S0259, BL-0423;
shared-layer §3.2; owner, 2026-12-07: "Journal entry (Recommended)"; INV-22, INV-32, INV-13).

Written from the rule the owner chose: a change whose pending record has no outcome is asked of its save's own journal
entry (the engine's `save_outcome`, engine-jobs §6.6, by the record's `<session>-<job>`): finished (`.closed`) is
`applied`, undone (`.resolved`) is `not_applied`, never started (no entry, a `.part`) is `not_applied` only when no
later change exists (the engine keeps 16 entries of each kind, so an older one may be gone), anything else stays
`unknown`. The outcome is written once beside its pending record, under the trail's lock; settling never refuses the
open. Each must-not-pass case shows what was not written and which engine calls were made.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast, override

import pytest

from app.changes.undone import Undone, undone_of
from app.platform.clock import FrozenClock
from app.platform.engine import EngineFailure, EngineRefusal, OutcomeFacts, RecordSeen
from app.platform.engine_jobs.opening import Opened, submit_open
from app.platform.engine_jobs.save import save_outcome
from app.platform.engine_jobs.scheduler import Done, Failed, JobContext, JobTicket
from app.platform.errors import ErrorCode
from app.platform.trail import (
    Newer,
    OutcomeRecord,
    PendingRecord,
    RecordedFile,
    ScannedChange,
    TrailRead,
    TrailStore,
    TrailUnavailableError,
    Unreadable,
)
from app.workspaces.applies import ChangeMemory, Listed, listed_of, settled_of
from app.workspaces.records import pending_record
from app.workspaces.settling import SettleFacts, TrailSettler, journal_settles, settle_facts, unsettled
from tests.platform.trail_support import pending
from tests.workspaces.records_support import plan, undo_plan

pytestmark = [pytest.mark.inv("INV-22"), pytest.mark.inv("INV-13")]

KEY = "0123456789abcdef"
ALD = Path("/app")
CLOCK = FrozenClock(datetime(2026, 12, 7, 9, 0, tzinfo=UTC))
SEEN = ("none", "part", "open", "closed", "resolved", "kept", "unknown")


def cid(n: int) -> str:
    return f"0193a8f0-0000-7abc-8def-{n:012d}"


def rec(n: int, seq: int, tag: str | None = None, **over: object) -> PendingRecord:
    return pending(change_id=cid(n), seq=seq, journal_tag=tag or f"s{n}-j{n}", **over)


def facts(record: str, **kw: object) -> dict[str, object]:
    """`save_outcome`'s answer: with no record, a `.part` or `.resolved` the engine hashed the files again, and here
    found them at their bytes before unless `unchanged` says otherwise."""
    unchanged = True if record in ("none", "part", "resolved") else None
    return {"record": record, "unchanged": unchanged, "path": None, "errno": None, **kw}


class MemTrail:
    """The trail's port in memory, as the settler uses it; each outcome write tells whether the trail's lock was
    held."""

    def __init__(self, memory: ChangeMemory) -> None:
        self.memory = memory
        self.pending: dict[str, PendingRecord | Newer | Unreadable] = {}
        self.outcomes: dict[str, OutcomeRecord | Newer | Unreadable] = {}
        self.written: list[tuple[OutcomeRecord, bool]] = []
        self.set_aside = 0
        self.scan_unreadable = False
        self.fail_write = False
        self.on_read: Callable[[str], None] | None = None

    def scan[T](self, workspace: str, keep: Callable[[ScannedChange], T]) -> tuple[T, ...] | Unreadable:
        assert workspace == KEY
        if self.scan_unreadable:
            return Unreadable(passing=True)
        ids = sorted(set(self.pending) | set(self.outcomes))
        return tuple(keep(ScannedChange(c, self.pending.get(c), self.outcomes.get(c), False)) for c in ids)

    def read(self, workspace: str, change_id: str) -> TrailRead:
        if self.on_read is not None:
            self.on_read(change_id)
        return TrailRead(self.pending.get(change_id), self.outcomes.get(change_id))

    def write_outcome(self, workspace: str, record: OutcomeRecord) -> None:
        assert workspace == KEY
        if self.fail_write:
            raise TrailUnavailableError("ENOSPC")
        if record.change_id in self.outcomes:
            raise TrailUnavailableError("EEXIST")  # created once: an existing name refuses
        self.outcomes[record.change_id] = record
        self.written.append((record, self.memory.records().locked()))

    def set_aside_count(self, workspace: str) -> int | None:
        return self.set_aside


class Ctx:
    """The open job's context: each `save_outcome` answer in order, the calls made and the lines logged."""

    def __init__(self, *answers: object) -> None:
        self.answers = list(answers)
        self.calls: list[tuple[str, dict[str, object]]] = []
        self.logged: list[tuple[str, dict[str, object]]] = []

    def call(self, op: str, params: dict[str, object], **kw: object) -> object:
        assert kw == {"counted": False}  # round 1 (F1): a death while settling is no stop toward the bound
        self.calls.append((op, params))
        return self.answers.pop(0)

    def log(self, event: Any, /, **fields: object) -> None:
        self.logged.append((event.name, fields))


class Rig:
    def __init__(self) -> None:
        self.memory = ChangeMemory()
        self.trail = MemTrail(self.memory)
        self.settler = TrailSettler(cast("TrailStore", self.trail), self.memory, CLOCK, ALD)

    def run(self, *answers: object) -> Ctx:
        ctx = Ctx(*answers)
        self.settler(cast("JobContext", ctx), KEY)
        return ctx

    def outcome(self, n: int) -> tuple[str, str | None] | None:
        o = self.trail.outcomes.get(cid(n))
        return None if not isinstance(o, OutcomeRecord) else (o.status, o.code)


@pytest.fixture
def rig() -> Rig:
    return Rig()


# -- the rule: what the save's journal entry proves -------------------------------------------------------------------


@pytest.mark.parametrize("unchanged", [True, False, None])
@pytest.mark.parametrize(
    ("record", "followed", "settled"),
    [
        ("closed", False, ("applied", None)),
        ("closed", True, ("applied", None)),
        ("resolved", False, ("not_applied", ErrorCode.CHANGE_NOT_SAVED)),
        ("resolved", True, ("not_applied", ErrorCode.CHANGE_NOT_SAVED)),
        ("none", False, ("not_applied", ErrorCode.CHANGE_NOT_SAVED)),  # only with the files at their bytes before
        ("part", False, ("not_applied", ErrorCode.CHANGE_NOT_SAVED)),
        ("none", True, None),  # F-E: an older entry may be gone with 16 later saves; never "not saved" then
        ("part", True, None),
        ("open", False, None),
        ("open", True, None),
        ("kept", False, None),
        ("kept", True, None),
        ("unknown", False, None),
        ("unknown", True, None),
    ],
)
def test_the_journal_entry_settles_by_the_owners_rule(
    record: str, followed: bool, settled: tuple[str, str | None] | None, unchanged: bool | None
) -> None:
    """Round 1 (RT-2): a missing entry settles "not saved" only when the engine also found every file at its bytes
    before; an entry or a journal folder removed from outside, its save finished, leaves them at their bytes after."""
    if record in ("none", "part") and unchanged is not True:
        settled = None
    got = journal_settles(cast("RecordSeen", record), followed=followed, unchanged=unchanged)
    assert got == settled


@pytest.mark.parametrize("record", SEEN)
def test_the_rule_never_says_more_than_the_save_job_itself_reads_after_an_engine_death(record: str) -> None:
    """The settling reads what §6.6 reads; where it settles, it agrees with the save job's own decision
    (`save.save_outcome` with the gate reached, recorded by `settled_of`), and it never settles what that decision
    leaves `unknown`."""
    job = settled_of(save_outcome(OutcomeFacts(cast("RecordSeen", record), True, None, None), gated=True))
    mine = journal_settles(cast("RecordSeen", record), followed=False, unchanged=True)
    if mine is None:
        assert job == ("unknown", None)
    else:
        assert mine == job


# -- which changes are asked ------------------------------------------------------------------------------------------


def test_a_pending_record_alone_is_asked_of_its_saves_journal_entry_and_settled(rig: Rig) -> None:
    files = (
        RecordedFile("/L/main.bean", "a" * 64, "b" * 64, ()),
        RecordedFile("/L/2026.bean", "c" * 64, "d" * 64, ()),
    )
    rig.trail.pending[cid(1)] = rec(1, 1, tag="abc123-def456", files=files)
    ctx = rig.run(facts("closed"))
    ((op, params),) = ctx.calls
    assert op == "save_outcome"
    assert params == {
        "app_local_data": str(ALD),
        "workspace_key": KEY,
        "session": "abc123",
        "job": "def456",
        "targets": [{"path": "/L/main.bean", "pre": "a" * 64}, {"path": "/L/2026.bean", "pre": "c" * 64}],
    }
    assert rig.outcome(1) == ("applied", None)
    ((written, locked),) = rig.trail.written
    assert locked, "the outcome is written under the trail's lock"
    assert written.at == CLOCK.now()
    assert ("trail.settled", {"applied": 1, "not_applied": 0, "left": 0}) in ctx.logged


def test_an_undone_save_settles_not_applied_with_the_code_the_save_job_records(rig: Rig) -> None:
    rig.trail.pending[cid(1)] = rec(1, 1)
    rig.run(facts("resolved", unchanged=True))
    assert rig.outcome(1) == ("not_applied", ErrorCode.CHANGE_NOT_SAVED)


@pytest.mark.parametrize("record", ["open", "kept", "unknown"])
def test_a_save_recovery_kept_unfinished_or_that_cannot_be_read_stays_unknown(rig: Rig, record: str) -> None:
    rig.trail.pending[cid(1)] = rec(1, 1)
    ctx = rig.run(facts(record))
    assert rig.trail.written == []
    assert ("trail.settled", {"applied": 0, "not_applied": 0, "left": 1}) in ctx.logged


@pytest.mark.parametrize("record", ["none", "part"])
def test_a_save_that_never_started_is_not_applied_only_when_no_later_change_exists(rig: Rig, record: str) -> None:
    rig.trail.pending[cid(1)] = rec(1, 1)
    rig.run(facts(record))
    assert rig.outcome(1) == ("not_applied", ErrorCode.CHANGE_NOT_SAVED)


@pytest.mark.parametrize(("unchanged", "path"), [(False, "/L/main.bean"), (False, None)], ids=["moved", "not-read"])
def test_round1_RT2_a_missing_entry_with_a_file_not_at_its_bytes_before_stays_unknown(
    rig: Rig, unchanged: bool, path: str | None
) -> None:
    """RT-2 (the red team, round 1): the journal folder or the entry removed from outside after the save finished
    reads "no entry" with the files at their bytes after; that is never "not saved"."""
    rig.trail.pending[cid(1)] = rec(1, 1)
    rig.run(facts("none", unchanged=unchanged, path=path))
    assert rig.outcome(1) is None


@pytest.mark.parametrize(
    "later",
    [
        pytest.param(lambda: (rec(2, 2), OutcomeRecord(cid(2), CLOCK.now(), "applied", None)), id="applied"),
        pytest.param(lambda: (rec(2, 2), OutcomeRecord(cid(2), CLOCK.now(), "not_applied", "X")), id="not-applied"),
        pytest.param(lambda: (Newer(4, CLOCK.now(), 2), None), id="a-newer-build's"),
    ],
)
@pytest.mark.parametrize("record", ["none", "part"])
def test_with_a_later_change_a_missing_entry_proves_nothing_and_the_change_stays_unknown(
    rig: Rig, record: str, later: Callable[[], tuple[PendingRecord | Newer, OutcomeRecord | None]]
) -> None:
    """F-E: the engine keeps the newest 16 entries of each kind, so with any later change the entry may be gone (16
    later saves), and "no entry" no longer proves the save never started."""
    rig.trail.pending[cid(1)] = rec(1, 1)
    p, o = later()
    rig.trail.pending[cid(2)] = p
    if o is not None:
        rig.trail.outcomes[cid(2)] = o
    rig.run(facts(record))
    assert rig.outcome(1) is None


def test_a_later_change_does_not_stop_a_finished_or_undone_entry_from_settling(rig: Rig) -> None:
    """The entry is the save's own (`<session>-<job>` is unique), so a later change, a retry included (F-D), cannot
    make it say something false."""
    rig.trail.pending[cid(1)] = rec(1, 1)
    rig.trail.pending[cid(2)] = rec(2, 2)
    rig.trail.pending[cid(3)] = rec(3, 3)
    rig.trail.outcomes[cid(3)] = OutcomeRecord(cid(3), CLOCK.now(), "applied", None)
    rig.run(facts("resolved"), facts("closed"))
    assert rig.outcome(1) == ("not_applied", ErrorCode.CHANGE_NOT_SAVED)
    assert rig.outcome(2) == ("applied", None)


def test_a_place_below_the_change_is_not_later(rig: Rig) -> None:
    rig.trail.pending[cid(2)] = rec(2, 1)
    rig.trail.outcomes[cid(2)] = OutcomeRecord(cid(2), CLOCK.now(), "applied", None)
    rig.trail.pending[cid(1)] = rec(1, 2)
    rig.run(facts("none"))
    assert rig.outcome(1) == ("not_applied", ErrorCode.CHANGE_NOT_SAVED)


@pytest.mark.parametrize("count", [1, None])
def test_with_records_set_aside_a_missing_entry_proves_nothing(rig: Rig, count: int | None) -> None:
    """A set-aside change may be a later one (its place is not read), so "no entry" stays `unknown` then."""
    rig.trail.pending[cid(1)] = rec(1, 1)
    rig.trail.set_aside = cast("int", count)
    rig.run(facts("none"))
    assert rig.outcome(1) is None
    rig.run(facts("closed"))
    assert rig.outcome(1) == ("applied", None)


def test_several_changes_are_each_asked_in_their_order(rig: Rig) -> None:
    rig.trail.pending[cid(2)] = rec(2, 2)
    rig.trail.pending[cid(1)] = rec(1, 1)
    ctx = rig.run(facts("resolved"), facts("closed"))
    assert [p["job"] for _, p in ctx.calls] == ["j1", "j2"]
    assert rig.outcome(1) == ("not_applied", ErrorCode.CHANGE_NOT_SAVED)
    assert rig.outcome(2) == ("applied", None)


@pytest.mark.parametrize(
    ("record", "after"),
    [
        ("closed", Undone(True, cid(2), "undone")),
        ("resolved", Undone(False, None, None)),
        ("open", Undone(None, cid(2), "cannot_tell")),
    ],
)
def test_policy3_an_undo_cut_off_is_settled_by_its_journal_entry_and_so_is_its_change(
    rig: Rig, record: str, after: Undone
) -> None:
    """S0276, policy 3 (a): an undo U of C cut off after its pending record (written by the apply's own builder, so
    it names C) reads C "cannot tell" until the next open settles U from its save's journal entry: finished, C is
    undone; undone by recovery, C may be undone again; an entry that cannot tell leaves C "cannot tell". Must not pass:
    C read undone, or undoable, before U is settled."""
    rig.trail.pending[cid(1)] = rec(1, 1)
    rig.trail.outcomes[cid(1)] = OutcomeRecord(cid(1), CLOCK.now(), "applied", None)
    undo = undo_plan(plan(None), (cid(1),))
    rig.trail.pending[cid(2)] = pending_record(
        undo,
        change_id=cid(2),
        workspace=KEY,
        lineage="lin-1",
        applier=undo.binding.proposer,
        acknowledged=frozenset(),
        at=CLOCK.now(),
        journal_tag="s2-j2",
        seq=2,
    )

    def rule() -> Undone:
        rows = rig.trail.scan(KEY, lambda c: listed_of(c, rig.memory.get(KEY, c.change_id)))
        assert not isinstance(rows, Unreadable)
        return undone_of(r for r in rows if isinstance(r, Listed))[cid(1)]

    assert rule() == Undone(None, cid(2), "cannot_tell")
    rig.run(facts(record))
    assert rule() == after


# -- what is never asked or written -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "outcome",
    [
        OutcomeRecord(cid(1), CLOCK.now(), "applied", None),
        OutcomeRecord(cid(1), CLOCK.now(), "unknown", None),  # an earlier build's: created once, never rewritten
        Newer(2, CLOCK.now(), None),
    ],
    ids=["applied", "unknown", "newer"],
)
def test_a_change_with_an_outcome_record_is_never_asked_or_written(rig: Rig, outcome: object) -> None:
    rig.trail.pending[cid(1)] = rec(1, 1)
    rig.trail.outcomes[cid(1)] = cast("OutcomeRecord", outcome)
    ctx = rig.run()
    assert ctx.calls == []
    assert rig.trail.written == []


def test_a_newer_builds_pending_record_is_never_settled(rig: Rig) -> None:
    rig.trail.pending[cid(1)] = Newer(4, CLOCK.now(), 1)
    ctx = rig.run()
    assert ctx.calls == []
    assert rig.trail.written == []


type Planted = PendingRecord | Newer | Unreadable | None


@pytest.mark.parametrize(
    ("p", "o"),
    [
        pytest.param(Unreadable(), None, id="damaged-pending"),
        pytest.param(Unreadable(passing=True), None, id="passing-pending"),
        pytest.param(None, Unreadable(), id="outcome-alone"),
        pytest.param(None, OutcomeRecord(cid(9), CLOCK.now(), "applied", None), id="readable-outcome-alone"),
        pytest.param(rec(9, 9), Unreadable(), id="damaged-outcome"),
        pytest.param(rec(9, 9), Unreadable(passing=True), id="passing-outcome"),
    ],
)
def test_a_trail_not_read_whole_settles_nothing(rig: Rig, p: Planted, o: OutcomeRecord | Unreadable | None) -> None:
    rig.trail.pending[cid(1)] = rec(1, 1)
    if p is not None:
        rig.trail.pending[cid(9)] = p
    if o is not None:
        rig.trail.outcomes[cid(9)] = o
    ctx = rig.run(facts("closed"))
    assert ctx.calls == []
    assert rig.trail.written == []
    assert ("trail.not_settled", {"why": "not_whole"}) in ctx.logged


def test_a_trail_that_cannot_be_listed_settles_nothing(rig: Rig) -> None:
    rig.trail.pending[cid(1)] = rec(1, 1)
    rig.trail.scan_unreadable = True
    ctx = rig.run(facts("closed"))
    assert ctx.calls == []
    assert ("trail.not_settled", {"why": "unreadable"}) in ctx.logged


def test_with_nothing_unsettled_the_engine_is_not_asked_and_nothing_is_logged(rig: Rig) -> None:
    rig.trail.pending[cid(1)] = rec(1, 1)
    rig.trail.outcomes[cid(1)] = OutcomeRecord(cid(1), CLOCK.now(), "applied", None)
    ctx = rig.run()
    assert (ctx.calls, ctx.logged) == ([], [])
    ctx = Rig().run()  # an empty trail
    assert (ctx.calls, ctx.logged) == ([], [])


@pytest.mark.parametrize("phase", ["queued", "started", "pending"])
def test_a_change_of_this_session_in_flight_is_never_settled(rig: Rig, phase: str) -> None:
    rig.trail.pending[cid(1)] = rec(1, 1)
    rig.memory.queued(KEY, cid(1))
    if phase != "queued":
        assert rig.memory.start(KEY, cid(1))
    if phase == "pending":
        rig.memory.recorded(KEY, cid(1))
    ctx = rig.run(facts("closed"))
    assert ctx.calls == []


@pytest.mark.parametrize(("status", "asked"), [("unknown", True), ("applied", False), ("not_applied", False)])
def test_a_change_this_session_ended_is_settled_only_when_it_ended_unknown(rig: Rig, status: str, asked: bool) -> None:
    """An engine death mid-save in a session that went on: its change ended `unknown` (no outcome record, F-C) and a
    Reopen's open settles it; one the memory knows the outcome of keeps the memory's word."""
    rig.trail.pending[cid(1)] = rec(1, 1)
    rig.memory.queued(KEY, cid(1))
    rig.memory.end(KEY, cid(1), status, "X" if status == "not_applied" else None)  # pyright: ignore[reportArgumentType]
    ctx = rig.run(facts("closed"))
    assert bool(ctx.calls) is asked
    assert (rig.outcome(1) == ("applied", None)) is asked


@pytest.mark.parametrize(
    "tag", ["s1j1", "-j1", "s1-", "S1-j1", "s1-j1-x", "s1-j 1", "s" * 65 + "-j1", "s1-" + "j" * 65], ids=repr
)
def test_a_record_whose_journal_name_the_engine_would_not_take_is_never_asked(rig: Rig, tag: str) -> None:
    rig.trail.pending[cid(1)] = rec(1, 1, tag=tag)
    ctx = rig.run(facts("closed"))
    assert ctx.calls == []
    assert rig.trail.written == []


def test_a_record_with_no_file_is_never_asked(rig: Rig) -> None:
    rig.trail.pending[cid(1)] = rec(1, 1, files=())
    ctx = rig.run(facts("closed"))
    assert ctx.calls == []


def test_an_outcome_another_writer_made_meanwhile_is_never_written_over(rig: Rig) -> None:
    """The change is read again under the lock just before the write: an outcome there now is kept (created once)."""
    rig.trail.pending[cid(1)] = rec(1, 1)
    theirs = OutcomeRecord(cid(1), CLOCK.now(), "not_applied", "X")

    def meanwhile(change_id: str) -> None:
        rig.trail.outcomes[change_id] = theirs

    rig.trail.on_read = meanwhile
    rig.run(facts("closed"))
    assert rig.trail.outcomes[cid(1)] is theirs
    assert rig.trail.written == []


def test_a_pending_record_gone_meanwhile_gets_no_outcome_alone(rig: Rig) -> None:
    """An outcome with no pending record is damage (`trail.damaged`): never made."""
    rig.trail.pending[cid(1)] = rec(1, 1)

    def gone(change_id: str) -> None:
        rig.trail.pending.pop(change_id)

    rig.trail.on_read = gone
    rig.run(facts("closed"))
    assert rig.trail.written == []


# -- failures: nothing false, the open goes on ------------------------------------------------------------------------


def test_an_engine_refusal_leaves_that_change_unknown_and_the_next_is_asked(rig: Rig) -> None:
    rig.trail.pending[cid(1)] = rec(1, 1)
    rig.trail.pending[cid(2)] = rec(2, 2)
    ctx = rig.run(EngineRefusal("engine.internal", "no"), facts("closed"))
    assert rig.outcome(1) is None
    assert rig.outcome(2) == ("applied", None)
    assert ("trail.settled", {"applied": 1, "not_applied": 0, "left": 1}) in ctx.logged


@pytest.mark.parametrize("kind", ["crashed", "protocol_violation", "too_large", "cancelled", "closed"])
def test_an_engine_failure_stops_settling_and_leaves_the_rest_unknown(rig: Rig, kind: str) -> None:
    rig.trail.pending[cid(1)] = rec(1, 1)
    rig.trail.pending[cid(2)] = rec(2, 2)
    ctx = rig.run(EngineFailure(kind, "gone"))  # pyright: ignore[reportArgumentType]
    assert [op for op, _ in ctx.calls] == ["save_outcome"]
    assert rig.trail.written == []
    assert ("trail.not_settled", {"why": "engine"}) in ctx.logged
    # round 1 (F1): a failure (never a Cancel or a quit) stops settling in this workspace for the session
    stopped = kind not in ("cancelled", "closed")
    assert rig.memory.settles(KEY) is not stopped
    later = rig.run(facts("closed"))
    assert bool(later.calls) is not stopped


@pytest.mark.parametrize(
    "answer",
    [
        facts("saved"),
        {"record": "closed"},
        facts("closed", extra=1),
        facts("closed", unchanged="yes"),
    ],
    ids=["unknown-state", "missing-keys", "extra-key", "bad-type"],
)
def test_an_answer_that_breaks_the_protocol_leaves_the_change_unknown(rig: Rig, answer: dict[str, object]) -> None:
    rig.trail.pending[cid(1)] = rec(1, 1)
    rig.run(answer)
    assert rig.trail.written == []


def test_an_outcome_that_cannot_be_written_is_logged_and_the_open_goes_on(rig: Rig) -> None:
    rig.trail.pending[cid(1)] = rec(1, 1)
    rig.trail.fail_write = True
    ctx = rig.run(facts("closed"))
    assert ("trail.not_settled", {"why": "failed", "errno": "enospc"}) in ctx.logged
    assert ("trail.settled", {"applied": 0, "not_applied": 0, "left": 1}) in ctx.logged


def test_a_bug_in_settling_never_refuses_the_open(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    rig.trail.pending[cid(1)] = rec(1, 1)

    def broken(*_a: object, **_k: object) -> object:
        raise RuntimeError

    monkeypatch.setattr(rig.trail, "scan", broken)
    ctx = rig.run()
    assert ("trail.not_settled", {"why": "internal"}) in ctx.logged


def test_no_line_names_a_path_a_change_or_a_journal(rig: Rig) -> None:
    """INV-23: counts and reasons only."""
    rig.trail.pending[cid(1)] = rec(1, 1, tag="abc123-def456")
    rig.trail.fail_write = True
    ctx = rig.run(facts("closed"))
    text = repr(ctx.logged)
    for secret in (cid(1), "abc123", "def456", "/L/main.bean", KEY):
        assert secret not in text


# -- the pure parts ---------------------------------------------------------------------------------------------------


def test_the_facts_hold_no_record_and_only_a_lone_pending_records_files() -> None:
    alone = settle_facts(ScannedChange(cid(1), rec(1, 4, tag="a-b"), None, False))
    assert alone == SettleFacts(cid(1), 4, True, rec(1, 4).files, "a-b")
    done = settle_facts(ScannedChange(cid(1), rec(1, 4), OutcomeRecord(cid(1), CLOCK.now(), "applied", None), True))
    assert done == SettleFacts(cid(1), 4, True, None, None)
    newer = settle_facts(ScannedChange(cid(1), Newer(4, CLOCK.now(), 6), None, False))
    assert newer == SettleFacts(cid(1), 6, True, None, None)
    for bad in (
        ScannedChange(cid(1), Unreadable(), None, False),
        ScannedChange(cid(1), None, OutcomeRecord(cid(1), CLOCK.now(), "applied", None), False),
        ScannedChange(cid(1), rec(1, 4), Unreadable(passing=True), False),
    ):
        assert not settle_facts(bad).whole


def test_unsettled_names_each_candidate_and_whether_a_later_change_follows_it() -> None:
    a = SettleFacts(cid(1), 1, True, rec(1, 1).files, "s1-j1")
    b = SettleFacts(cid(2), 2, True, rec(2, 2).files, "s2-j2")
    got = unsettled((b, a), lambda _c: None, 0)
    assert got is not None
    assert [(u.change_id, u.followed) for u in got] == [(cid(1), True), (cid(2), False)]
    assert unsettled((a, SettleFacts(cid(3), None, False, None, None)), lambda _c: None, 0) is None


def test_settling_holds_the_lock_only_for_the_writes(rig: Rig) -> None:
    """The engine is asked without the trail's lock (a mark or a set-aside waits only for the writes)."""
    rig.trail.pending[cid(1)] = rec(1, 1)
    held: list[bool] = []
    lock: threading.Lock = rig.memory.records()

    class Asking(Ctx):
        @override
        def call(self, op: str, params: dict[str, object], **kw: object) -> object:
            held.append(lock.locked())
            return super().call(op, params, **kw)

    ctx = Asking(facts("closed"))
    rig.settler(cast("JobContext", ctx), KEY)
    assert held == [False]
    assert rig.outcome(1) == ("applied", None)


# -- round 1 (F1): an engine death while settling never keeps the workspace from opening ------------------------------


def test_round1_F1_an_engine_death_while_settling_never_keeps_the_workspace_from_opening(rig: Rig) -> None:
    """The verifier's F1: a death of the open's engine while settling ends that open (engine-jobs §5.3: a waited-for
    read whose engine died is `ENGINE_STOPPED`, Try again), and every Retry asked again, so a death that repeats there
    kept the workspace closed. Now the workspace's next open this session settles nothing and opens; the death is sent
    uncounted (no stop toward the client's bound); another workspace still settles."""
    from tests.platform.fake_job_engine import CRASH
    from tests.platform.open_job_support import TARGET, W2, loaded
    from tests.platform.open_job_support import Rig as OpenRig

    rig.trail.pending[cid(1)] = rec(1, 1)
    jobs = OpenRig({"save_outcome": [CRASH, CRASH], "open": [loaded(), loaded()]})
    target = replace(TARGET, workspace_key=KEY)
    try:
        first = submit_open(jobs.jobs, W2, target, clock=CLOCK, settle=rig.settler)
        assert isinstance(first, JobTicket)
        out = first.wait(20.0)
        assert isinstance(out, Failed), out
        assert out.error.code == ErrorCode.ENGINE_STOPPED  # Try again
        assert jobs.ops() == ["save_outcome"]
        assert jobs.engine.uncounted == ["save_outcome"]
        again = submit_open(jobs.jobs, W2, target, clock=CLOCK, settle=rig.settler)  # the Retry
        assert isinstance(again, JobTicket)
        out = again.wait(20.0)
        assert isinstance(out, Done), out
        assert isinstance(out.value, Opened)
        assert jobs.ops() == ["save_outcome", "open"]
        assert rig.outcome(1) is None  # left `unknown` until the next start
    finally:
        jobs.jobs.close()
    assert not rig.memory.settles(KEY)
    assert rig.memory.settles("another-workspace")


def test_round2_F1_on_the_folder_open_the_boots_and_the_switchs_path(rig: Rig) -> None:
    """The verifier's round 2 (V2-3): F1 through `submit_folder_open`, the product's one open path: the open whose
    settling met a death is `ENGINE_STOPPED`, its Try again opens unsettled, and the death is sent uncounted."""
    from app.platform.engine_jobs.opening import FolderOpen, submit_folder_open
    from tests.platform.fake_job_engine import CRASH
    from tests.platform.open_job_support import APP_IDS, FOLDER_TARGET, IDENTITY, loaded
    from tests.platform.open_job_support import Rig as OpenRig

    rig.trail.pending[cid(1)] = rec(1, 1)
    scripted: dict[str, list[object]] = {
        "identify": [IDENTITY, *APP_IDS, IDENTITY, *APP_IDS],
        "save_outcome": [CRASH],
        "open": [loaded()],
    }
    jobs = OpenRig(scripted)
    try:
        first = submit_folder_open(jobs.jobs, FOLDER_TARGET, lambda _k: KEY, clock=CLOCK, settle=rig.settler)
        assert isinstance(first, JobTicket)
        out = first.wait(20.0)
        assert isinstance(out, Failed), out
        assert out.error.code == ErrorCode.ENGINE_STOPPED
        assert jobs.engine.uncounted == ["save_outcome"]
        again = submit_folder_open(jobs.jobs, FOLDER_TARGET, lambda _k: KEY, clock=CLOCK, settle=rig.settler)
        assert isinstance(again, JobTicket)
        out = again.wait(20.0)
        assert isinstance(out, Done), out
        assert isinstance(out.value, FolderOpen)
        assert isinstance(out.value.value, Opened)
        assert jobs.ops().count("save_outcome") == 1
        assert rig.outcome(1) is None
    finally:
        jobs.jobs.close()


def test_round1_F1_the_workspaces_remembered_unsettled_are_bounded() -> None:
    memory = ChangeMemory()
    keys = [f"k{n:015d}" for n in range(70)]
    for k in keys:
        memory.stop_settling(k)
    assert [memory.settles(k) for k in keys] == [True] * 6 + [False] * 64  # the oldest forgotten: asked again


# -- the rule's premise: every save of a change has its trail record ---------------------------------------------------


SAVE_MODULE = "app.platform.engine_jobs.save"
SAVE_ENTRIES = frozenset({"save_work", "submit_save", "save_spec", "_Run", "SaveRequest"})
"""The save module's ways to run a save: its work, its submit, its job spec, its run, its request."""
CONFIRM_ENTRIES = frozenset({"submit_confirm", "_confirm_work"})


def save_reach(sources: dict[str, str]) -> dict[str, set[str]]:
    """Which modules can run a save job, by shape (round 2, V2-1): a name the save module offers for it, imported from
    it or reached as an attribute of it (`save_entry:<name>`); the engine's `save` op asked by name (`.call("save",
    ...)`, `engine_save`); a job spec of kind `save` (`JobSpec(kind="save")` or its first argument, `save_spec`
    excluded: `job_spec`); `writes`' confirm path used (`confirm:<name>`)."""
    import ast

    reach: dict[str, set[str]] = {}

    def add(what: str, mod: str) -> None:
        reach.setdefault(what, set()).add(mod)

    for mod, text in sources.items():
        aliases: set[str] = {"save"} if mod != SAVE_MODULE else set()
        specs: set[str] = {"JobSpec"}
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.ImportFrom) and node.module == SAVE_MODULE:
                for a in node.names:
                    if a.name in SAVE_ENTRIES:
                        add(f"save_entry:{a.name}", mod)
            elif isinstance(node, ast.ImportFrom) and node.module == "app.platform.engine_jobs":
                aliases |= {a.asname or a.name for a in node.names if a.name == "save"}
            elif isinstance(node, ast.ImportFrom) and node.module == "app.platform.engine_jobs.queue":
                specs |= {a.asname or a.name for a in node.names if a.name == "JobSpec"}
            elif isinstance(node, ast.Import):
                aliases |= {a.asname for a in node.names if a.name == SAVE_MODULE and a.asname is not None}
            elif isinstance(node, ast.Attribute) and node.attr in SAVE_ENTRIES:
                base = node.value
                dotted = ast.unparse(base)
                if dotted == SAVE_MODULE or (isinstance(base, ast.Name) and base.id in aliases):
                    add(f"save_entry:{node.attr}", mod)
            elif isinstance(node, ast.Name) and node.id in SAVE_ENTRIES and mod == SAVE_MODULE:
                add(f"save_entry:{node.id}", mod)
            elif isinstance(node, ast.Name) and node.id in CONFIRM_ENTRIES:
                add(f"confirm:{node.id}", mod)
            if isinstance(node, ast.Call):
                fn = node.func
                if isinstance(fn, ast.Attribute) and fn.attr == "call" and node.args:
                    first = node.args[0]
                    if isinstance(first, ast.Constant) and first.value == "save":
                        add("engine_save", mod)
                name = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else None
                kinds = [k.value for k in node.keywords if k.arg == "kind"]  # any call given `kind="save"`
                if name in specs:
                    kinds += node.args[:1]
                if any(isinstance(k, ast.Constant) and k.value == "save" for k in kinds):
                    add("job_spec", mod)
            if isinstance(node, ast.FunctionDef) and node.name in CONFIRM_ENTRIES:
                add(f"confirm:{node.name}", mod)
    return reach


def product_sources() -> dict[str, str]:
    src = Path(__file__).resolve().parents[2] / "src" / "app"
    return {
        ".".join(f.relative_to(src.parent).with_suffix("").parts): f.read_text(encoding="utf-8")
        for f in src.rglob("*.py")
    }


PRODUCT_SAVE_REACH: dict[str, set[str]] = {
    "save_entry:save_work": {"app.workspaces.applies", "app.workspaces.writes", SAVE_MODULE},
    "save_entry:save_spec": {"app.workspaces.applies", "app.workspaces.writes", SAVE_MODULE},
    "save_entry:SaveRequest": {"app.workspaces.writes", SAVE_MODULE},
    "save_entry:_Run": {SAVE_MODULE},
    "engine_save": {SAVE_MODULE},
    "job_spec": {SAVE_MODULE},
    "confirm:submit_confirm": {"app.workspaces.writes"},
    "confirm:_confirm_work": {"app.workspaces.writes"},
}


def test_every_save_job_the_product_queues_is_an_apply_with_its_trail_record() -> None:
    """ "No later change" is judged from the trail (the verifier's residual assumption, round 1), so a save the
    product runs outside `WorkspaceApplies` would be a later save the trail does not show. Pinned by source
    (`save_reach`, widened in round 2, V2-1): the save module's entries are reached only from `applies` (with its
    pending record) and `writes`, whose confirm path no other product module uses; the engine's `save` op and a job
    spec of kind `save` only inside the save module. A new save path adds its trail record and its line here."""
    assert save_reach(product_sources()) == PRODUCT_SAVE_REACH


ROGUE = "app.somewhere.rogue"


@pytest.mark.parametrize(
    ("text", "what"),
    [
        ("def f(ctx, p):\n    return ctx.call('save', p)\n", "engine_save"),
        ("from app.platform.engine_jobs.queue import JobSpec\nJobSpec(kind='save', workspace=None)\n", "job_spec"),
        ("from app.platform.engine_jobs.queue import JobSpec\nJobSpec('save', None)\n", "job_spec"),
        ("from app.platform.engine_jobs.queue import JobSpec as J\nJ('save', None)\n", "job_spec"),
        ("from app.platform.engine_jobs import queue\nqueue.JobSpec(kind='save')\n", "job_spec"),
        (
            "from functools import partial\nfrom app.platform.engine_jobs.save import _Run\npartial(_Run, 1)\n",
            "save_entry:_Run",
        ),
        ("from app.platform.engine_jobs import save\nsave._Run(1, 2)\n", "save_entry:_Run"),
        ("from app.platform.engine_jobs import save as s\ns.save_work(1)\n", "save_entry:save_work"),
        (
            "import app.platform.engine_jobs.save\napp.platform.engine_jobs.save.submit_save(1)\n",
            "save_entry:submit_save",
        ),
        ("import app.platform.engine_jobs.save as sv\nsv.save_spec('k')\n", "save_entry:save_spec"),
        ("from app.platform.engine_jobs.save import submit_save\n", "save_entry:submit_save"),
        ("from app.workspaces.writes import submit_confirm\nsubmit_confirm(1)\n", "confirm:submit_confirm"),
    ],
    ids=[
        "engine-call",
        "job-spec-kw",
        "job-spec-positional",
        "job-spec-alias",
        "job-spec-module",
        "partial-run",
        "module-attr",
        "module-alias",
        "dotted-import",
        "import-as",
        "import-only",
        "confirm",
    ],
)
def test_a_rogue_save_path_breaks_the_pin(text: str, what: str) -> None:
    """Round 2 (V2-1, must-not-pass): each shape a module could run a save by, outside the two paths, is seen."""
    reach = save_reach({**product_sources(), ROGUE: text})
    assert ROGUE in reach.get(what, set())
    assert reach != PRODUCT_SAVE_REACH
