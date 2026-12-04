"""Applying a kept plan, with its record in the activity trail (S0238; `design/specs/shared-layer.md` §2.4 item 4,
§3.1, §3.2; ADR-0073 decision 3; INV-13, INV-01, INV-22, INV-32; BL-0013, BL-0268).

`WorkspaceApplies.apply` is `changes.apply`'s use case. In order:

1. **A repeat** of an apply this session claimed or took (`PlanStore.change_of`) answers that change's id and status
   (T1: never a blind "succeeded"), when it names the same preview hash (else `PREVIEW_STALE`).
2. **The confirm's checks** as they are (`writes.confirm_checks`: the plan, its root, its hash, its files, the
   promotion guard with the workspace's test-copy mark, the acknowledgements); a refusal writes nothing and records
   nothing.
3. **A change id** (`Ids`, uuid7 in the product) is allocated and **claimed** for the plan (`PlanStore.claim`): a second
   apply of the same plan meanwhile gets the first's id. The change is `queued` in this session's memory
   (`ChangeMemory`).
4. **The save job** (one job at a time): it starts (`ChangeMemory.start`; a job that never starts, cancelled or refused
   by the queue, leaves the plan unclaimed and nothing recorded), takes the plan by its claim (`PlanStore.take`),
   checks the published generation is the plan's, then **writes the pending record** (`TrailStore.write_pending`; a
   failure refuses the apply with `TRAIL_UNAVAILABLE` and saves nothing), runs the save unchanged
   (`save.save_work`, with the job name the record names), and writes the outcome record. Every refusal in the job
   ends the change `not_applied` in memory.
5. **The answer** waits for the job: `Applied(change_id, "applied")` once the save said saved; otherwise the save's own
   refusal (its registry text, as the confirm answered it), the trail holding `not_applied` or `unknown`.

**The outcome recorded** (`settled_of`; the outcome is exact, IMP-0078): `Saved` is `applied`; a save that cannot tell
(`CHANGE_OUTCOME_UNKNOWN`), a journal left open (`WRITES_PAUSED {unfinished_save}`: recovery decides), an exception or a
value of another kind after the pending record are `unknown`; every other `NotDone` (each of them said "not saved" by
its own rule: engine-jobs §11) is `not_applied` with its code.

**The status** (`WorkspaceApplies.status`, `changes.get`), memory read first, then the trail: the outcome record's; this
session's ended change's (an outcome record that could not be written); a pending record while the job is in this
session's memory: `pending`; a pending record otherwise (an earlier run that ended without its outcome, or a record
that cannot be read): `unknown` (INV-22; BL-0410 settles it from the save's journal); no record while queued: `queued`;
no record and this session ended it with nothing saved (refused before its pending record): `not_applied` with its
code; no record and not issued here this session (another workspace's id, an earlier run's whose records are gone or
were never written, a folder moved to another machine): `CHANGE_NOT_FOUND`, never "not applied" (S0238 round 1, F2:
"no record" proves "not saved" only for an id this session issued here). A record that is there but cannot be read
(or a folder that cannot be opened) is `unknown`, never "no record" (round 1, V1; `trail_files`). BL-0410's trim must
keep this rule: a trimmed change is "not found", never "not applied".

**The list** (`WorkspaceApplies.listed`, `changes.list`; S0240, BL-0409): every change the trail's scan finds, each
read with this session's memory and given its status by the same rule (`_status_of`, so `changes.list` and
`changes.get` never disagree), with what Activity shows and finds it by (`Summary`). The memory is read after the
change's records here (the scan reads them first); that cannot move a status backwards: a record read before its job
ended reads `pending` (the job is in memory) or, once the job has ended, the memory's status; only an outcome record
on disk is preferred to it. Every change keeps its own state when its records cannot be read (`record`: `unreadable`
for a pending record that cannot be read, `missing` for an outcome with no pending record); a trail whose folder cannot
be read is `TRAIL_UNREADABLE`, never an empty list. A change whose files were both gone by the time they were read is
no longer in the trail and is not listed.

**Stated limits:** the window waits for the save (a caller that leaves does not stop it: the outcome is recorded and
`changes.get` tells it). The memory holds the changes in flight and the last `MAX_ENDED` ended ones (ids, a status and
a code each): an ended change forgotten is answered from its records.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Final, Literal

from app.domain.errors import DomainError
from app.platform.engine import PreviewDelta
from app.platform.engine_jobs.rebuild import rebuild_submitter
from app.platform.engine_jobs.save import NotDone, Saved, new_job_name, save_spec, save_work
from app.platform.engine_jobs.scheduler import Done, Failed, JobContext, WorkResult
from app.platform.errors import ErrorCode, WritesPausedDetails, error
from app.platform.observability.events import TRAIL_NOT_WRITTEN
from app.platform.plans import PlanCaller, WritePlan
from app.platform.trail import (
    OutcomeRecord,
    PendingRecord,
    RecordedFile,
    ScannedChange,
    Settled,
    TrailRead,
    TrailStore,
    TrailUnavailableError,
    Unreadable,
    accounts_of,
)
from app.workspaces.open_record import OpenedLedger
from app.workspaces.writes import (
    CopyMark,
    WriteServices,
    WriteTarget,
    confinement,
    confirm_checks,
    plan_gone,
    save_request,
)

__all__ = [
    "MAX_ENDED",
    "Applied",
    "ChangeMemory",
    "ChangeStatus",
    "FileChange",
    "Listed",
    "RecordState",
    "Status",
    "Summary",
    "WorkspaceApplies",
    "listed_of",
    "no_mark",
    "settled_of",
]

MAX_ENDED: Final = 256

type Status = Literal["queued", "pending", "applied", "not_applied", "unknown"]
type Phase = Literal["queued", "started", "pending", "ended"]


@dataclass(frozen=True, slots=True)
class Applied:
    """`changes.apply`'s answer: the change's id and its status."""

    change_id: str
    status: Status


@dataclass(frozen=True, slots=True)
class ChangeStatus:
    """`changes.get`'s answer: the status, the code that said "not applied" (else None), and the pending record when
    there is one that can be read."""

    change_id: str
    status: Status
    code: str | None
    record: PendingRecord | None


type RecordState = Literal["readable", "unreadable", "missing"]


@dataclass(frozen=True, slots=True)
class FileChange:
    """A file a change wrote: its path as the record names it, the SHA-256 of its bytes before and after."""

    path: str
    pre_sha: str
    post_sha: str


@dataclass(frozen=True, slots=True)
class Summary:
    """What the Activity list shows of a readable pending record and finds it by (shared-layer §6, D3): its time, who
    proposed and applied it, why, the accounts and the net effect, how many reconciled balances it breaks (None: its
    plan was not checked), how many entries it added (None: its operation lists none), each entry's key digest and
    content hash, and each file's hashes (the sha chain of the outside rows). No splice and no entry is kept."""

    at: datetime
    proposer: PlanCaller
    applier: PlanCaller
    reason: str | None
    summary: str
    accounts: tuple[str, ...]
    net_effect: tuple[PreviewDelta, ...]
    breaks: int | None
    entries: int | None
    digests: frozenset[str]
    files: tuple[FileChange, ...]


@dataclass(frozen=True, slots=True)
class Listed:
    """One change of the trail as `changes.list` reads it: its status by the module's rule (and the code that said
    "not applied"), the state of its record, its time (the pending record's, else the outcome's; None when neither can
    be read), the time it is ordered by (that, else its record file's), its review marker (`ScannedChange.reviewed`),
    and its summary when the pending record reads."""

    change_id: str
    status: Status
    code: str | None
    record: RecordState
    at: datetime | None
    order: datetime | None
    marker: bool | None
    summary: Summary | None


def _summary(r: PendingRecord) -> Summary:
    digests: set[str] = set()
    for e in r.entries or ():
        digests.add(e.key_digest)
        if e.content_hash is not None:
            digests.add(e.content_hash)
    return Summary(
        at=r.at,
        proposer=r.proposer,
        applier=r.applier,
        reason=r.reason,
        summary=r.summary,
        accounts=r.accounts,
        net_effect=r.net_effect,
        breaks=None if r.breaks_reconciled is None else len(r.breaks_reconciled),
        entries=None if r.entries is None else len(r.entries),
        digests=frozenset(digests),
        files=tuple(FileChange(f.path, f.pre_sha, f.post_sha) for f in r.files),
    )


def listed_of(c: ScannedChange, seen: tuple[Phase, Settled | None, str | None] | None) -> Listed | None:
    """The change `c` as the list shows it, with this session's memory of it (`seen`); None when neither of its
    records was there any more (no longer in the trail)."""
    known = _status_of(c.change_id, seen, TrailRead(c.pending, c.outcome))
    if known is None or (c.pending is None and c.outcome is None):
        return None
    pending = c.pending if isinstance(c.pending, PendingRecord) else None
    outcome = c.outcome if isinstance(c.outcome, OutcomeRecord) else None
    record: RecordState = "readable" if pending is not None else "missing" if c.pending is None else "unreadable"
    at = pending.at if pending is not None else outcome.at if outcome is not None else None
    return Listed(
        c.change_id,
        known.status,
        known.code,
        record,
        at,
        at if at is not None else c.modified,
        c.reviewed,
        None if pending is None else _summary(pending),
    )


@dataclass(slots=True)
class _Flight:
    phase: Phase
    status: Settled | None = None
    code: str | None = None


class ChangeMemory:
    """This session's changes in flight and the last `MAX_ENDED` ended ones, per workspace (the module's docstring).
    Kept across a switch, like the store's used ids (a retry may come after one). Every method takes one lock."""

    def __init__(self, max_ended: int = MAX_ENDED) -> None:
        self._lock = threading.Lock()
        self._flights: dict[tuple[str, str], _Flight] = {}
        self._ended: list[tuple[str, str]] = []
        self._max_ended = max_ended

    def queued(self, workspace: str, change_id: str) -> None:
        with self._lock:
            self._flights[(workspace, change_id)] = _Flight("queued")

    def start(self, workspace: str, change_id: str) -> bool:
        """The job starts its change: True when it was queued (and is now started), False when it ended first."""
        with self._lock:
            f = self._flights.get((workspace, change_id))
            if f is None or f.phase != "queued":
                return False
            f.phase = "started"
            return True

    def recorded(self, workspace: str, change_id: str) -> None:
        """The pending record is written: the save runs."""
        with self._lock:
            f = self._flights.get((workspace, change_id))
            if f is not None and f.phase == "started":
                f.phase = "pending"

    def end(self, workspace: str, change_id: str, status: Settled, code: str | None) -> None:
        with self._lock:
            f = self._flights.get((workspace, change_id))
            if f is None or f.phase == "ended":
                return
            f.phase, f.status, f.code = "ended", status, code
            self._ended.append((workspace, change_id))
            while len(self._ended) > self._max_ended:
                self._flights.pop(self._ended.pop(0), None)

    def forget_if_queued(self, workspace: str, change_id: str) -> bool:
        """The job never started (cancelled, or the queue refused it): forget the change and answer True; False when
        it has started (then its work records what happened)."""
        with self._lock:
            f = self._flights.get((workspace, change_id))
            if f is None or f.phase != "queued":
                return False
            del self._flights[(workspace, change_id)]
            return True

    def get(self, workspace: str, change_id: str) -> tuple[Phase, Settled | None, str | None] | None:
        with self._lock:
            f = self._flights.get((workspace, change_id))
            return None if f is None else (f.phase, f.status, f.code)


def no_mark(_key: str) -> CopyMark | None:
    """The product's test-copy marks: none (no workspace carries one before CAP-WS-TEST-COPY, M3, BL-0267)."""
    return None


UNKNOWN_CODES: Final = frozenset({ErrorCode.CHANGE_OUTCOME_UNKNOWN})


def settled_of(value: object) -> tuple[Settled, str | None]:
    """What a save's value records (the module's docstring): `applied`, `not_applied` with its code, or `unknown`."""
    match value:
        case Saved():
            return "applied", None
        case NotDone(error=e) if e.code in UNKNOWN_CODES:
            return "unknown", None
        case NotDone(error=e) if e.code == ErrorCode.WRITES_PAUSED and _unfinished(e):
            return "unknown", None
        case NotDone(error=e):
            return "not_applied", e.code
        case _:
            return "unknown", None


def _unfinished(e: DomainError) -> bool:
    return not (isinstance(e.details, WritesPausedDetails) and e.details.reason == "earlier_unfinished")


@dataclass(frozen=True, slots=True)
class WorkspaceApplies:
    """How `changes.apply` and `changes.get` reach the open workspace (the module's docstring): the user container's
    write services, the trail, this session's change memory, the app's folders, and the test-copy mark of a key
    (`no_mark` in the product)."""

    services: WriteServices
    trail: TrailStore
    memory: ChangeMemory
    app_local_data: Path
    app_cache: Path
    mark: Callable[[str], CopyMark | None] = no_mark

    def apply(
        self,
        key: str,
        ledger: OpenedLedger,
        plan_id: str,
        preview_hash: str,
        acknowledged: frozenset[str],
        applier: PlanCaller,
    ) -> Applied | DomainError:
        """Apply the kept plan and wait for its save (blocking: a worker thread, EP-25); the module's docstring."""
        if ledger.lineage is None:
            return error(ErrorCode.INTERNAL)  # an open without a lineage serves no write (a wiring bug, fail closed)
        target = WriteTarget(key, ledger.root, ledger.lineage, self.app_local_data, self.app_cache, self.mark(key))
        services = self.services
        repeat = self._repeat(key, plan_id, preview_hash)
        if repeat is not None:
            return repeat
        checked = confirm_checks(services, target, plan_id, preview_hash, acknowledged=acknowledged)
        if isinstance(checked, NotDone):
            again = self._repeat(key, plan_id, preview_hash)  # claimed or taken by an apply meanwhile
            return again if again is not None else checked.error
        plan = checked
        change_id = services.ids.new_id()
        # in memory before the claim: once another apply can find the claim, its status reads `queued`, never
        # "no record: not applied" for a change about to be queued
        self.memory.queued(key, change_id)
        owner = services.plans.claim(key, plan_id, change_id)
        if owner != change_id:
            self.memory.forget_if_queued(key, change_id)
            if owner is not None:
                return self._answer(key, owner)
            again = self._repeat(key, plan_id, preview_hash)
            return again if again is not None else error(plan_gone(services, target, plan_id))
        work = self._work(target, plan, change_id, applier, acknowledged)
        ticket = services.jobs.submit(save_spec(key), work)
        if isinstance(ticket, Failed):
            self._never_started(key, plan_id, change_id)
            return ticket.error
        out = ticket.wait()
        match out:
            case Done(value=Saved()):
                return Applied(change_id, "applied")
            case Done(value=NotDone(error=refused)):
                return refused
            case Failed(error=refused):
                self._never_started(key, plan_id, change_id)
                return refused
            case _:  # no outcome, or a value of another kind: a bug of ours (INV-22); the trail tells what happened
                return error(ErrorCode.INTERNAL)

    def status(self, key: str, change_id: str) -> ChangeStatus | DomainError:
        """`changes.get`: the change's status by the module's rule (memory first, then the trail), or
        `CHANGE_NOT_FOUND` when this session did not issue the id here and this workspace's trail has no record of it
        (S0238 round 1, F2: "no record" proves "not saved" only for an id this session issued here)."""
        seen = self.memory.get(key, change_id)
        read = self.trail.read(key, change_id)
        known = _status_of(change_id, seen, read)
        return error(ErrorCode.CHANGE_NOT_FOUND) if known is None else known

    def listed(self, key: str) -> tuple[Listed, ...] | DomainError:
        """`changes.list`: every change of the workspace's trail with its status (the module's docstring), in change
        id order, or `TRAIL_UNREADABLE` when the trail's folder cannot be read. Blocking file reads: a worker thread."""
        memory = self.memory

        def keep(c: ScannedChange) -> Listed | None:
            return listed_of(c, memory.get(key, c.change_id))

        scanned = self.trail.scan(key, keep)
        if isinstance(scanned, Unreadable):
            return error(ErrorCode.TRAIL_UNREADABLE)
        return tuple(row for row in scanned if row is not None)

    def _never_started(self, key: str, plan_id: str, change_id: str) -> None:
        if self.memory.forget_if_queued(key, change_id):
            self.services.plans.unclaim(key, plan_id, change_id)

    def _repeat(self, key: str, plan_id: str, preview_hash: str) -> Applied | DomainError | None:
        known = self.services.plans.change_of(key, plan_id)
        if known is None:
            return None
        change_id, bound = known
        if bound != preview_hash:
            return error(ErrorCode.PREVIEW_STALE)
        return self._answer(key, change_id)

    def _answer(self, key: str, change_id: str) -> Applied | DomainError:
        """A repeat's answer for a change the plan store says this session issued here (S0238 round 2, R2-2): when
        the memory has forgotten it and the trail has no record of it, its job never wrote one, so nothing was
        saved: `not_applied`, never "not found"."""
        known = self.status(key, change_id)
        if isinstance(known, DomainError):
            return Applied(change_id, "not_applied") if known.code == ErrorCode.CHANGE_NOT_FOUND else known
        return Applied(change_id, known.status)

    def _work(
        self,
        target: WriteTarget,
        plan: WritePlan,
        change_id: str,
        applier: PlanCaller,
        acknowledged: frozenset[str],
    ) -> Callable[[JobContext], WorkResult]:
        services, memory, trail, key = self.services, self.memory, self.trail, target.workspace
        job = new_job_name()
        confine = confinement(plan, target)
        save = save_work(
            save_request(services, target, plan, confine),
            queue_rebuild=rebuild_submitter(services.jobs, key, services.clock),
            job=job,
        )

        def refused(code: ErrorCode) -> WorkResult:
            memory.end(key, change_id, "not_applied", code)
            return WorkResult(NotDone(error(code)), ran_user_code=False)

        def work(ctx: JobContext) -> WorkResult:
            if not memory.start(key, change_id):
                return WorkResult(NotDone(error(ErrorCode.JOB_CANCELLED)), ran_user_code=False)
            if services.plans.take(key, plan.plan_id, change_id) is not plan:  # expired, let go or dropped
                return refused(plan_gone(services, target, plan.plan_id))
            if services.published_generation(target) != plan.generation:
                return refused(ErrorCode.PREVIEW_STALE)
            try:
                record = _pending(change_id, target, plan, applier, acknowledged, services, f"{services.session}-{job}")
                trail.write_pending(key, record)
            except TrailUnavailableError as e:
                ctx.log(TRAIL_NOT_WRITTEN, record="pending", errno=e.errno_name.lower())
                return refused(ErrorCode.TRAIL_UNAVAILABLE)
            except Exception:  # noqa: BLE001 (a bug of ours before the save: nothing was saved; fail closed, INV-22)
                ctx.log(TRAIL_NOT_WRITTEN, record="pending", errno="internal")
                return refused(ErrorCode.TRAIL_UNAVAILABLE)
            memory.recorded(key, change_id)
            try:
                result = save(ctx)
            except BaseException:
                _settle(ctx, trail, memory, key, change_id, "unknown", None, services)
                raise
            status, code = settled_of(result.value)
            _settle(ctx, trail, memory, key, change_id, status, code, services)
            return result

        return work


def _pending(
    change_id: str,
    target: WriteTarget,
    plan: WritePlan,
    applier: PlanCaller,
    acknowledged: frozenset[str],
    services: WriteServices,
    journal_tag: str,
) -> PendingRecord:
    b = plan.binding
    return PendingRecord(
        change_id=change_id,
        at=services.clock.now(),
        workspace=target.workspace,
        lineage=target.lineage,
        proposer=b.proposer,
        applier=applier,
        reason=b.reason,
        summary=b.summary,
        op=b.op,
        mutator=plan.mutator,
        files=tuple(RecordedFile(f.path, f.pre, f.post, f.splices) for f in plan.files),
        entries=b.entries,
        accounts=accounts_of(b.entries, b.net_effect),
        net_effect=b.net_effect,
        acknowledged=tuple(sorted(acknowledged)),
        source_files=b.source_files,
        plan_id=plan.plan_id,
        preview_hash=plan.preview_hash,
        journal_tag=journal_tag,
        breaks_reconciled=b.breaks_reconciled,
    )


def _settle(
    ctx: JobContext,
    trail: TrailStore,
    memory: ChangeMemory,
    key: str,
    change_id: str,
    status: Settled,
    code: str | None,
    services: WriteServices,
) -> None:
    """The outcome, in memory first (so `changes.get` tells it even when the record cannot be written), then on disk."""
    memory.end(key, change_id, status, code)
    try:
        trail.write_outcome(key, OutcomeRecord(change_id, services.clock.now(), status, code))
    except TrailUnavailableError as e:
        ctx.log(TRAIL_NOT_WRITTEN, record="outcome", errno=e.errno_name.lower())


def _status_of(
    change_id: str, seen: tuple[Phase, Settled | None, str | None] | None, read: TrailRead
) -> ChangeStatus | None:
    record = read.pending if isinstance(read.pending, PendingRecord) else None
    if isinstance(read.outcome, OutcomeRecord):
        return ChangeStatus(change_id, read.outcome.status, read.outcome.code, record)
    if seen is not None and seen[0] == "ended" and seen[1] is not None:
        return ChangeStatus(change_id, seen[1], seen[2], record)
    if seen is not None and seen[0] == "pending":
        return ChangeStatus(change_id, "pending", None, record)
    if read.pending is not None or read.outcome is not None:  # a record (or one that cannot be read) is there
        return ChangeStatus(change_id, "pending" if seen is not None else "unknown", None, record)
    if seen is not None:
        return ChangeStatus(change_id, "queued", None, None)
    return None  # neither issued here this session nor recorded: not found (never "not saved", S0238 round 1, F2)
