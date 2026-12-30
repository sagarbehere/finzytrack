"""Helpers other test modules use, moved out of `tests.workspaces.test_applies` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import dataclasses
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, override

import pytest

from app.domain.errors import DomainError
from app.platform.agent_keys import PER_HOUR_MOST, KeyEntry
from app.platform.callers import Caller
from app.platform.change_limit import ChangesPerHour
from app.platform.engine import PreviewSplice
from app.platform.engine_jobs.queue import JobSpec
from app.platform.engine_jobs.scheduler import JobTicket, WorkResult
from app.platform.plans import Binding
from app.platform.trail import (
    Newer,
    OutcomeRecord,
    PendingRecord,
    ReviewMarks,
    ScannedChange,
    TrailRead,
    TrailUnavailableError,
    Unreadable,
)
from app.workspaces.applies import (
    Applied,
    ChangeMemory,
    WorkspaceApplies,
)
from app.workspaces.open_record import OpenedLedger
from app.workspaces.writes import CopyMark, Guard, Kinds, Previewed, submit_preview
from tests.platform.trail_support import pending
from tests.workspaces.writes_support import DEADLINE, MUTATOR, W1, Rig, mark, sha, threading_wait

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


def scanning(rig: ApplyRig, *changes: ScannedChange) -> FakeTrail:
    """A trail whose scan answers `changes` in this order (writes go to the fake's dicts)."""

    class Fixed(FakeTrail):
        @override
        def scan[T](self, workspace: str, keep: Callable[[ScannedChange], T]) -> tuple[T, ...] | Unreadable:
            return tuple(keep(c) for c in changes)

    return Fixed(rig)


GOOD = ScannedChange(uuid_like(91), pending(change_id=uuid_like(91), seq=5), None, False)


TORN = ScannedChange(uuid_like(90), Unreadable(), None, False)


def queue_blocked(rig: ApplyRig) -> None:
    """A job ahead of the save holds the queue until `rig.engine.release()`."""
    busy = JobSpec(kind="bql", workspace=W1, waited_for=True, confirmed=False, owner="user")
    blocker = rig.jobs.submit(busy, lambda ctx: WorkResult(ctx.call("block", {})))
    assert isinstance(blocker, JobTicket)
    threading_wait(lambda: "block" in [op for _, op in rig.engine.calls])


def limited(rig: ApplyRig, per_hour: int, may: str = "change") -> None:
    rig.keys[APP_KEY] = key_entry(APP_KEY, per_hour, may)


def applied(out: object) -> Applied:
    assert isinstance(out, Applied), out
    assert out.status == "applied", out
    return out
