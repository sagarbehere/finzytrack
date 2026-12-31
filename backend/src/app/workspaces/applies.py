"""Applying a kept plan, with its record in the activity trail (S0238; `design/specs/shared-layer.md` §2.4 item 4,
§3.1, §3.2; ADR-0073 decision 3; INV-13, INV-01, INV-22, INV-32; BL-0013, BL-0268).

`WorkspaceApplies.apply` is `changes.apply`'s use case. In order:

0. **The proposer rule** (S0286, BL-0476; S0269 verifier F3; INV-13; `may_apply`): an AI caller (an agent or the
   assistant) applies only a plan it proposed itself, the same caller by `Caller.same` (kind, key, conversation:
   an AI app is its key since S1006, K1c, whatever its name), else `PLAN_NOT_PROPOSED_BY_CALLER`; an AI app without a
   key never applies. The window applies any plan (ADR-0033: the person confirms an AI's proposal; S-U2's
   "Claude Desktop, saved by You"). It is asked of the plan store before anything else (`PlanStore.proposer_of`: a
   held plan, claimed or not, or one taken), so a refused caller is never told a repeat's change, a stale hash or
   anything of the plan, and nothing is claimed or recorded. A plan the store neither holds nor remembers has no
   proposer to compare: the confirm's checks answer it as before. An id is used once, so its proposer cannot change
   between this check and the claim. Before S1006 agents shared one token and named themselves (T6), so an agent that
   claimed another's name could apply its plan; the key (S0331's gate, the dispatcher's re-check) closes it: a name
   is no longer an identity.
1. **A repeat** of an apply this session claimed or took (`PlanStore.change_of`) answers that change's id and status
   (T1: never a blind "succeeded"), when it names the same preview hash (else `PLAN_ALREADY_CONFIRMED`, `unknown`:
   that apply may have saved it; S1052 round 1, M-1).
2. **The confirm's checks** as they are (`writes.confirm_checks`: the plan, its root, its hash, its files, the
   promotion guard with the workspace's test-copy mark, the acknowledgements); a refusal writes nothing and records
   nothing.
2b. **A plan the store does not know** (`PLAN_UNKNOWN`: a re-send after a restart, or after the store's memory of used
   ids forgot it; S1054, BL-1153; owner, 2026-12-29: "Look up; miss = can't tell (Rec.)"; `_looked_up`) is looked up in
   the workspace's trail by its id exactly (each pending record holds its plan's id and hash since S0238): the one
   readable record naming it, written for this workspace and the ledger open now (its `workspace` and `lineage`), with
   the same preview hash, for a caller the proposer rule admits (step 0, on the record's proposer), answers its change's
   id and status by the status rule below (`applied` only when the trail or this run's memory says so). Anything else
   stays `PLAN_UNKNOWN` (`unknown`; the owner, 2026-12-29, for another hash, another proposer and two records: "Can't
   tell for all (Rec.)"): no record (the trail keeps only its newest changes, so a miss proves nothing), a record of a
   newer format or one that cannot be read, a trail that cannot be read, two records naming the id (a state the writer
   never makes: one take per plan, ids unique), another workspace's or another ledger's record, another hash, a caller
   the rule refuses, or a record trimmed before its status is read. A record set aside as damaged between the scan and
   that read answers its change `unknown` (the status rule's: it may have saved). Read only: nothing claimed, counted or
   recorded. Only the confirm's checks' `PLAN_UNKNOWN` is looked up: after a lost claim (step 3) or in the save job, the
   plan was held in this run moments before, so `PLAN_UNKNOWN` there needs the store to forget `max_used` ids meanwhile;
   it stays `unknown`.
2a. **An AI app's change is counted** (S1008, BL-0518 K2; `design/specs/verticals/S-K-ai-app-keys.md` §6, T3): an
   agent's apply reserves one change against its key's changes per hour (`app.platform.change_limit.ChangesPerHour`,
   one lock, so concurrent applies cannot overshoot), reading the key in force now: a key revoked or blocked since
   the dispatch is `AGENT_NO_KEY`, one set to "Read only" `AGENT_READ_ONLY`, one at its limit `AGENT_CHANGE_LIMIT`
   (its name, limit and minutes as details); each refuses with nothing claimed or recorded, unless an apply of the
   same plan claimed it meanwhile (that change is the answer, as after a refused confirm); refused at the limit while
   another apply of the same plan holds a place it has not yet tried to claim with, it first waits for that claim
   (`ChangesPerHour.wait_for_plan`, on that apply's `Reservation.settle`, called once the claim is tried whatever
   happens; fix round 1, red team F1). Counted once claimed, whatever the save then answers; given back (`release`)
   when the claim is lost to another apply of the plan. A repeat (step 1) and a refused confirm (step 2) never count.
   The window and the built-in assistant have no key and no limit.
3. **A change id** (`Ids`, uuid7 in the product) is allocated and **claimed** for the plan (`PlanStore.claim`): a second
   apply of the same plan meanwhile gets the first's id. The change is `queued` in this session's memory
   (`ChangeMemory`).
4. **The save job** (one job at a time): it starts (`ChangeMemory.start`; a job that never starts, cancelled or refused
   by the queue, leaves the plan unclaimed and records nothing: a job the queue refused at its submit is forgotten
   unless an answer named it (below), one cancelled or refused once queued ends `not_applied` with that code in
   memory, since an early answer or a repeat may have named it; S0253), takes the plan by its claim (`PlanStore.take`),
   checks the published generation is the plan's, then **writes the pending record** (`TrailStore.write_pending`; a
   failure refuses the apply with `TRAIL_UNAVAILABLE` and saves nothing), runs the save unchanged
   (`save.save_work`, with the job name the record names), and writes the outcome record. Every refusal in the job
   ends the change `not_applied` in memory. **A refusal at submit after an answer named the change** (S0291, BL-0431;
   S0253 round 2, V2-1): a repeat apply, or a concurrent first apply that lost the claim, answers the change's id
   (`queued`) in the moment between the claim and the queue's refusal; that answer marks it named under the memory's
   lock (`ChangeMemory.get(name=True)`), and the refusal then ends it `not_applied` with the queue's code
   (`ChangeMemory.refused_at_submit`), in slots of its own so no refusal pushes out a change whose job ran; one no
   answer named is forgotten as before.
5. **The answer** waits for the job: `Applied(change_id, "applied")` once the save said saved; otherwise the save's own
   refusal (its registry text, as the confirm answered it), the trail holding `not_applied` or `unknown`. **An AI
   caller's apply** (an agent's or the assistant's; S0253, BL-0411, shared-layer §2.4 "MCP_WAIT") waits at most
   `agent_wait` (`MCP_WAIT_S`, 25 s); then it answers `Applied(change_id, status)` with the change's status of that
   moment by the status rule below (`queued` or `pending`, or the ended status when the job ended meanwhile), and the
   save goes on, never cancelled by the answer; a daemon thread (`_finish_later`) waits for the job's end so that one
   that never starts ends its change `not_applied` as above. The window waits for the save.

**The outcome recorded** (`settled_of`; the outcome is exact, IMP-0078): `Saved` is `applied`; a save that cannot tell
(`CHANGE_OUTCOME_UNKNOWN`), a journal left open (`WRITES_PAUSED {unfinished_save}`: recovery decides), an exception or a
value of another kind after the pending record are `unknown`; every other `NotDone` (each of them said "not saved" by
its own rule: engine-jobs §11) is `not_applied` with its code. An `unknown` ending is told by this session's memory
and **writes no outcome record** (S0259, BL-0423; S0244's F-C): the pending record alone reads `unknown`, and the next
open of the workspace settles it from the save's own journal entry (`app.workspaces.settling`).

**The status** (`WorkspaceApplies.status`, `changes.get`), memory read first, then the trail: the outcome record's; this
session's ended change's (an outcome record that could not be written); a pending record while the job is in this
session's memory: `pending`; a pending record otherwise (an earlier run that ended without its outcome, or a record that
cannot be read): `unknown` (INV-22; settled at the next open when the save's journal entry proves its outcome, S0259,
`app.workspaces.settling`); no record while queued: `queued`; no record and this session ended it with nothing saved
(refused before its pending record): `not_applied` with its code; no record and not issued here this session (another
workspace's id, an earlier run's whose records are gone or were never written, a folder moved to another machine):
`CHANGE_NOT_FOUND`, never "not applied" (S0238 round 1, F2: "no record" proves "not saved" only for an id this session
issued here). A record that is there but cannot be read (or a folder that cannot be opened) is `unknown`, never "no
record" (round 1, V1; `trail_files`). The trim keeps this rule: a trimmed change is "not found", never "not applied"
(below).

**The list** (`WorkspaceApplies.listed`, `changes.list`; S0240, BL-0409): every change the trail's scan finds, each
read with this session's memory and given its status by the same rule (`_status_of`, so `changes.list` and
`changes.get` never disagree), with what Activity shows and finds it by (`Summary`). **Fail closed** (S0240 round 2;
owner, 2026-12-05: "Fail closed (Recommended)"): a trail folder, or a record, that cannot be read for a reason that
may pass is `TRAIL_UNREADABLE` (retryable; round 4, V4-1); a change whose records are damaged (`trail.damaged`: a
damaged record, or an outcome with no pending record) is `TRAIL_RECORDS_DAMAGED`, never a list around it. The
trail's writes are atomic (round 3), so a record its job is writing is never seen torn. `changes.get` of a record
that cannot be read stays `unknown` (INV-22). The memory is read after the change's records here; that cannot move a
status backwards (a record read before its job ended reads `pending`, or the memory's status once it has ended; only
an outcome record on disk is preferred).

**Numbering** (`seq`, S0240 round 1; narrowed in round 3, the owner's "Atomic + way out now"): read from the trail
once per workspace per session in the save job: the highest place a pending record holds. A pending record that
cannot be read refuses the apply (`TRAIL_RECORD_UNREADABLE`: its place is unknown, so a place could be given twice),
a folder that cannot be read too (`TRAIL_UNAVAILABLE`); an outcome holds no place, so one that cannot be read, or one
alone, does not stop numbering (the list still refuses it). Stated limit: a damaged record found after the first
numbering of a session is not seen by the next apply (no place is given twice: the session's places continue).

**The bound** (S0244, BL-0410; owner, 2026-12-05: "1000 changes, 256 MB (Recommended)"): numbering's read of the
trail, at the first save of a session in a workspace, hands what it read to the trim (`_trim`, under the trail's lock,
before the change's own record): `trail.trimmed` chooses the changes past the bound (`WorkspaceApplies.trail_policy`),
never one of this session (its save's record name carries `WriteServices.session`), so the repeat apply's
`not_applied` (round 2, R2-2) is never said of a saved change; a trail not read whole is not trimmed. The trim is
housekeeping: one that cannot run is logged (`trail.not_trimmed`) and the save goes on. A numbering read that
refuses trims nothing. Stated: within one session the trail may pass the bound by that session's own changes.

**A record of a newer format** (S0256, S-U2 T1; `trail.Newer`): numbering counts the place its envelope holds, so
no place is given twice after a downgrade; the list answers a newer pending record as a change by its time and place
alone (`Listed.summary` is the `Newer`) and a newer outcome beside a readable pending record as that change, `unknown`
(its status is not read), both `newer`; `changes.get` says `newer`; the trim reads it whole and never deletes it, and
the set-aside never moves it (`trail.damaged`).

**The record written** (S0256): format 2, with the plan's hunks per file (`diff.hunks`), the new errors saved anyway
with their texts (`WritePlan.new_errors`), the accounts' kinds the propose read (`WritePlan.account_kinds`), the
entries as the plan lists them and, for an undo's plan, the change it undoes (`undoes`, from the plan's binding:
S0276, W2d); a hunk that cannot be made raises before the record, so the apply is
`TRAIL_UNAVAILABLE` and nothing is saved.

**The way out** (`WorkspaceApplies.set_aside`, `changes.set_aside_damaged`; S0240 round 3; round 4, the owner's
"Move only damaged records (Recommended)"): the damaged records only, read again at the move, are moved out of the
trail into its set-aside folder (`TrailStore.set_aside`, `trail.set_aside_names`; nothing deleted): a readable
pending record stays, so its change reads `unknown` and keeps its place. The list says how many changes have a record
set aside (`set_aside_count`), and `changes.get` of a change whose records are all set aside is `unknown`, never "not
found" (so a repeat apply never answers "not applied" for it). The moves hold the trail's lock
(`ChangeMemory.records`), which a save job holds while it numbers its change and writes its records. Stated: a
pending record damaged by something outside Finzytrack whose change had saved leaves the next applied change's
`pre_sha` unexplained, so a certain outside row may show there (beside DS1's limit, `app.changes.activity`).

**The review marks** (`WorkspaceApplies.mark_reviewed`, `changes.mark_reviewed`; S0254, S-U2 U2-3, T4): the changes
to mark are chosen from the list's scan, read without the trail's lock (`app.changes.operations`); only the batch of
creates holds it (`TrailStore.mark_reviewed`), as the set-aside's moves do, so a save job never numbers, records or
trims beside them, and a mark waits for a save's numbering (and its trim at a session's first save). A trail that
cannot be written answers every change "not marked": `TRAIL_UNAVAILABLE`'s text tells a save's outcome, false here.

**Stated limits:** the window waits for the save (a caller that leaves does not stop it: the outcome is recorded and
`changes.get` tells it). A job that fails after its work started but before it took its plan (a bug of ours, no
known path) leaves its change `queued` in memory for the session, as before S0253; an AI caller polling it reads
`queued` until the next start, then "not found". A repeat that found the claim and then read the memory just after a
refusal at submit forgot the change is answered `not_applied` (true: nothing was saved; S0238 round 2, R2-2's rule),
and the id then reads "not found" (S0291). More than `MAX_ENDED` refusals named this way forget the oldest of them
(they then read "not found"), never a change whose job ran. The memory holds the changes in flight and the last
`MAX_ENDED` ended ones (ids, a status and a code each): an ended change forgotten is answered from its records.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Final, Literal

from app.domain.accounts import AccountKind
from app.domain.errors import DomainError
from app.platform.callers import Caller, is_ai_app, is_ai_caller
from app.platform.change_limit import ChangesPerHour, PlanRef, Reservation
from app.platform.engine import PreviewDelta
from app.platform.engine_jobs.rebuild import rebuild_submitter
from app.platform.engine_jobs.save import NotDone, Saved, new_job_name, save_spec, save_work
from app.platform.engine_jobs.scheduler import Done, Failed, JobContext, JobTicket, WorkResult
from app.platform.errors import ErrorCode, error, outcome_of
from app.platform.observability.events import TRAIL_NOT_TRIMMED, TRAIL_NOT_WRITTEN, TRAIL_TRIMMED
from app.platform.plans import WritePlan
from app.platform.trail import (
    MAX_SEQ,
    Newer,
    OutcomeRecord,
    PendingRecord,
    RecordedFile,
    ReviewMarks,
    ScannedChange,
    Settled,
    TrailPolicy,
    TrailRead,
    TrailStore,
    TrailUnavailableError,
    TrimFacts,
    Unreadable,
    damaged,
    is_newer,
    is_passing,
    set_aside_names,
    trim_facts,
    trimmed,
)
from app.workspaces.open_record import OpenedLedger
from app.workspaces.records import pending_record
from app.workspaces.writes import (
    PROMOTED,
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
    "MCP_WAIT_S",
    "Applied",
    "ChangeMemory",
    "ChangeStatus",
    "FileChange",
    "Listed",
    "Phase",
    "SaveGuard",
    "Status",
    "Summary",
    "UndoScan",
    "WorkspaceApplies",
    "change_link",
    "listed_of",
    "may_apply",
    "no_mark",
    "settled_of",
    "summary_of",
]

MAX_ENDED: Final = 256
MAX_SEQS: Final = 64
MCP_WAIT_S: Final = 25.0
"""`MCP_WAIT` (shared-layer §2.4): how long an AI caller's apply waits for its save before it answers the change's
status of that moment (a protocol constraint, under common MCP clients' 60 s tool-call limit; not a work budget)."""


def change_link(ui_origin: str | None, key: str, change_id: str) -> str | None:
    """The change's stable address in the window (D9, ADR-0018): `<ui origin>/w/<workspace key>/activity/<change id>`;
    None when the sidecar was told no UI origin. Both parts are ours (a lower-case hex key, a uuid7)."""
    return None if ui_origin is None else f"{ui_origin}/w/{key}/activity/{change_id}"


Status = Literal["queued", "pending", Settled]
"""A change's status, the one literal of it (S1035, BL-1037): queued or pending in this session, else what its outcome
record says (`Settled`). A plain alias, so a Pydantic model that names it keeps the inline enum in the API's schema."""
type PlanHeld = Literal["free", "applied", "in_flight", "unknown"]
"""Whether a save of a draft's plan may still land (`WorkspaceApplies.release_plan`, S1013)."""
type Phase = Literal["queued", "started", "pending", "ended"]


@dataclass(frozen=True, slots=True)
class Applied:
    """`changes.apply`'s answer: the change's id and its status."""

    change_id: str
    status: Status


@dataclass(frozen=True, slots=True)
class ChangeStatus:
    """`changes.get`'s answer: the status, the code that said "not applied" (else None), the pending record when
    there is one that can be read, and whether a record of it was written by a newer Finzytrack (S0256: its record is
    then None when it is the pending one, and a newer outcome's status is not read)."""

    change_id: str
    status: Status
    code: str | None
    record: PendingRecord | None
    newer: bool = False
    marker: bool | None = None
    """S0263 fix round 1 (verifier V2): its review marker as the trail tells it (`TrailRead.reviewed`), so
    `changes.get` answers `reviewed` by the list's rule."""
    window: bool | None = None
    """S0263 fix round 2 (verifier R2-F1): whether the window applied it (reviewed by rule, D1), as its pending
    record tells: False for a record by a newer Finzytrack (the list's rule, `activity.reviewed_by_rule`); None when
    that record cannot be read or is not there. Both review facts default to None, "cannot tell", so a status built
    without them never answers "not reviewed"."""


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
    plan was not checked), how many entries it lists (added, changed and removed; None: it lists none), whether one of
    its entries has the key digest or content hash the list was asked for (`names_entry`; None when none was asked:
    S0240 round 1, V3, no entry's digests are held otherwise), and each file's hashes (the sha chain of the outside
    rows). No splice and no entry is kept. `kinds`: the accounts' kinds the record holds (S0256; None: a format-1 record
    keeps none)."""

    at: datetime
    proposer: Caller
    applier: Caller
    reason: str | None
    summary: str
    accounts: tuple[str, ...]
    net_effect: tuple[PreviewDelta, ...]
    breaks: int | None
    entries: int | None
    names_entry: bool | None
    files: tuple[FileChange, ...]
    broken: tuple[str, ...] = ()
    """The accounts of the reconciled balances it breaks, each once (S0251: the net effect's order puts them first)."""
    kinds: tuple[tuple[str, AccountKind], ...] | None = None
    undoes: tuple[str, ...] = ()
    """The changes this change undoes (S0261: the "undone" rule's input, `app.changes.undone`; a format-1 record's
    `undo_of` is that one change; none: empty)."""


@dataclass(frozen=True, slots=True)
class Listed:
    """One change of the trail as `changes.list` reads it, every record of it read: its status by the module's rule
    (and the code that said "not applied"), its place in the trail (`seq`), its review marker
    (`ScannedChange.reviewed`) and its summary (its time is `summary.at`); `Newer` in place of the summary when its
    pending record was written by a newer Finzytrack (S0256: only its time and place are read). `newer`: a record of it
    is newer (the pending one, or its outcome beside a pending record this build reads)."""

    change_id: str
    status: Status
    code: str | None
    seq: int
    marker: bool | None
    summary: Summary | Newer
    newer: bool = False


@dataclass(frozen=True, slots=True)
class UndoScan:
    """`changes.propose_undo`'s one read of the trail (S0267, BL-0464's rule: the status and the refusal from one
    read): every change as the list reads it (`listed`), and the recorded files with their splices (`files`, by change
    id) of the change asked for (all its files) and of every change after it in the trail's order that names one of
    `paths` (only those files). `paths` are the files the change's record named when it was first read, to choose what
    to keep; the operation checks the scan's record names the same (records are written once). `unrecorded`: a save of
    the workspace that was queued, or started with no pending record, when the read began (`ChangeMemory.unrecorded`;
    T9, S0276), else None."""

    listed: tuple[Listed, ...]
    files: dict[str, tuple[RecordedFile, ...]]
    paths: frozenset[str]
    unrecorded: str | None = None


def summary_of(r: PendingRecord, entry: str | None = None) -> Summary:
    """What the list shows of the record `r` and finds it by (`Summary`), and whether it names `entry`."""
    names = None if entry is None else any(entry in (e.key_digest, e.content_hash) for e in r.entries or ())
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
        names_entry=names,
        files=tuple(FileChange(f.path, f.pre_sha, f.post_sha) for f in r.files),
        broken=tuple(dict.fromkeys(b.account for b in r.breaks_reconciled or ())),
        kinds=r.account_kinds,
        undoes=r.undoes or (),
    )


def listed_of(
    c: ScannedChange, seen: tuple[Phase, Settled | None, str | None] | None, entry: str | None = None
) -> Listed | Unreadable | None:
    """The change `c` as the list shows it, with this session's memory of it (`seen`), and whether it names `entry`
    when one is asked for. `Unreadable(passing=True)` when a record of it failed to read for a passing reason, else
    `Unreadable()` when it is `damaged` (S0240 round 2, the owner's "Fail closed": the list is refused, never answered
    around it; round 3: whatever its job's phase, since the writes are atomic; round 4, V4-1: a passing error is told
    apart). A pending record of a newer format is listed by its time and place alone (S0256; `Listed`). None when
    neither record is there any more."""
    if is_passing(c.pending) or is_passing(c.outcome):
        return Unreadable(passing=True)
    if damaged(c):
        return Unreadable()
    if not isinstance(c.pending, PendingRecord | Newer):
        return None
    known = _status_of(c.change_id, seen, TrailRead(c.pending, c.outcome))
    if known is None or c.pending.seq is None:  # pragma: no cover (a pending record answers; a newer one has its seq)
        return Unreadable()
    summary = c.pending if isinstance(c.pending, Newer) else summary_of(c.pending, entry)
    return Listed(c.change_id, known.status, known.code, c.pending.seq, c.reviewed, summary, is_newer(c))


@dataclass(slots=True)
class _Flight:
    phase: Phase
    status: Settled | None = None
    code: str | None = None
    named: bool = False
    """An answer told this change's id while it was queued (S0291, BL-0431: `get(name=True)`, a repeat's or a
    concurrent apply's answer); a refusal at its submit then ends it `not_applied` instead of forgetting it."""


class ChangeMemory:
    """This session's changes in flight and the last `MAX_ENDED` ended ones, per workspace (the module's docstring).
    Kept across a switch, like the store's used ids (a retry may come after one). Every method takes one lock."""

    def __init__(self, max_ended: int = MAX_ENDED) -> None:
        self._lock = threading.Lock()
        self._flights: dict[tuple[str, str], _Flight] = {}
        self._ended: list[tuple[str, str]] = []
        self._refused: list[tuple[str, str]] = []
        self._max_ended = max_ended
        self._seqs: dict[str, int] = {}
        self._unsettled: dict[str, None] = {}
        self._numbering = threading.Lock()
        self._records = threading.Lock()

    def records(self) -> threading.Lock:
        """The trail's lock (S0240 round 3): a save job holds it while it numbers its change and writes a record, and
        the set-aside while it reads and moves, so the two never run side by side."""
        return self._records

    def next_seq(self, workspace: str, highest: Callable[[], int]) -> int:
        """The next change's place in the workspace's trail (S0240 round 1, V2): one more than the last this session
        gave, else than the highest the trail holds (`highest`, read once per workspace). One caller at a time (round
        3, DS4: two callers never get one place). May raise what `highest` raises. At most `MAX_SEQS` workspaces are
        remembered; one forgotten is read again."""
        with self._numbering:
            with self._lock:
                known = self._seqs.pop(workspace, None)
            n = (known if known is not None else highest()) + 1
            with self._lock:
                self._seqs[workspace] = n
                while len(self._seqs) > MAX_SEQS:
                    self._seqs.pop(next(iter(self._seqs)))
            return n

    def stop_settling(self, workspace: str) -> None:
        """Settling at open met an engine failure in this workspace (S0259 round 1, F1): the open job ended with it,
        so the workspace's next opens this session settle nothing and open (`settles`). At most `MAX_SEQS`
        workspaces are remembered; one forgotten is asked again."""
        with self._lock:
            self._unsettled.pop(workspace, None)
            self._unsettled[workspace] = None
            while len(self._unsettled) > MAX_SEQS:
                self._unsettled.pop(next(iter(self._unsettled)))

    def settles(self, workspace: str) -> bool:
        """Whether an open of the workspace may settle its trail this session (`stop_settling`)."""
        with self._lock:
            return workspace not in self._unsettled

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
            self._end(workspace, change_id, f, status, code)

    def _end(
        self, workspace: str, change_id: str, f: _Flight, status: Settled, code: str | None, *, refused: bool = False
    ) -> None:
        """Under the lock: the change ends with `status`; the oldest ended ones past `MAX_ENDED` are forgotten. A change
        refused at its submit (`refused`) is kept in its own `MAX_ENDED` slots (S0291), so refusals never push out a
        change whose job ran (S0253 round 1, RT-1)."""
        f.phase, f.status, f.code = "ended", status, code
        slots = self._refused if refused else self._ended
        slots.append((workspace, change_id))
        while len(slots) > self._max_ended:
            self._flights.pop(slots.pop(0), None)

    def end_if_queued(self, workspace: str, change_id: str, code: str) -> bool:
        """A queued job ended without starting (a cancel, a switch, the scheduler's close): the change ends
        `not_applied` with `code` (it saved nothing: no record, no work ran) and True is answered, whether or not its id
        was told; False when it has started (then its work records what happened) or is not known. A job refused at its
        submit is forgotten instead (`forget_if_queued`; S0253 round 1, RT-1)."""
        with self._lock:
            f = self._flights.get((workspace, change_id))
            if f is None or f.phase != "queued":
                return False
            self._end(workspace, change_id, f, "not_applied", code)
            return True

    def refused_at_submit(self, workspace: str, change_id: str, code: str) -> bool:
        """The queue refused the change's job at its submit (S0291, BL-0431): a change an answer named while it was
        queued (`_Flight.named`) ends `not_applied` with `code`, in the refused changes' own slots; one no answer named
        is forgotten (S0253 round 1, RT-1). True either way; False when the change has started (then its work records
        what happened) or is not known. Decided under the lock that `get(name=True)` takes, so an answer that told
        `queued` is always followed by this change's `not_applied`, never by "not found"."""
        with self._lock:
            f = self._flights.get((workspace, change_id))
            if f is None or f.phase != "queued":
                return False
            if f.named:
                self._end(workspace, change_id, f, "not_applied", code, refused=True)
            else:
                del self._flights[(workspace, change_id)]
            return True

    def forget_if_queued(self, workspace: str, change_id: str) -> bool:
        """The change's apply lost the plan's claim to another apply, so no answer named it: forget it and answer True;
        False when it has started (then its work records what happened) or is not known."""
        with self._lock:
            f = self._flights.get((workspace, change_id))
            if f is None or f.phase != "queued":
                return False
            del self._flights[(workspace, change_id)]
            return True

    def unrecorded(self, workspace: str) -> str | None:
        """The oldest change of the workspace queued, or started with no pending record yet (T9, S0276; policy 1
        (a)): a save the trail's scan cannot see, which may be an undo. None when there is none. A change reads
        `started` until its record is written (`recorded` comes after `write_pending`), so a scan begun after this
        read sees the record of every change in flight at this read that it did not name (it was `pending` or ended,
        its record there or never written). A save queued after this read is not named; a plan made beside it is
        refused by the save's own check (the published generation, the gate's fingerprint; policy 2 (a))."""
        with self._lock:
            return next(
                (c for (w, c), f in self._flights.items() if w == workspace and f.phase in ("queued", "started")),
                None,
            )

    def get(
        self, workspace: str, change_id: str, *, name: bool = False
    ) -> tuple[Phase, Settled | None, str | None] | None:
        """The change's phase, status and code; with `name`, the read is an answer that tells the id (S0291:
        `_Flight.named`), marked in the same hold of the lock."""
        with self._lock:
            f = self._flights.get((workspace, change_id))
            if f is not None and name:
                f.named = True
            return None if f is None else (f.phase, f.status, f.code)


def may_apply(proposer: Caller, applier: Caller) -> bool:
    """The proposer rule (the module's docstring, step 0): the window applies any plan; an AI caller only one it
    proposed itself: the same kind, key and conversation (`Caller.same`; S1006, never the name). An AI app without
    a key never applies (every dispatched one has a key: fail closed)."""
    if not is_ai_caller(applier):
        return True
    return applier.same(proposer) and (not is_ai_app(applier) or applier.key is not None)


@dataclass(frozen=True, slots=True)
class SaveGuard:
    """The promotion guard's facts for a workspace (S1073, BL-1164; the owner's Q3 of 2026-12-30): whether it carries
    the test-copy mark and which mutators are promoted for real ledgers, as `promotion_refusal` reads them at the
    apply (ADR-0014). A test copy saves any mutator inside its folder; a workspace without the mark saves only the
    promoted ones."""

    test_copy: bool
    promoted: frozenset[str]


def no_mark(_key: str) -> CopyMark | None:
    """The product's test-copy marks: none (no workspace carries one before CAP-WS-TEST-COPY, M3, BL-0267)."""
    return None


def settled_of(value: object) -> tuple[Settled, str | None]:
    """What a save's value records (the module's docstring): `applied`, `not_applied` with its code, or `unknown`.
    A refusal is `not_applied` only when the error registry says it saved nothing (`outcome_of`: `not_saved` or
    `stale`; S1052, BL-1041), or for `INTERNAL`, which the save job answers only for a refusal before the engine's
    gate (`app.platform.engine_jobs.save`: it wrote nothing; the apply's answer still says `unknown`, the code's
    outcome); every other code, one with no outcome included, is `unknown` (fail closed, INV-22)."""
    match value:
        case Saved():
            return "applied", None
        case NotDone(error=e) if outcome_of(e) in ("not_saved", "stale") or e.code == ErrorCode.INTERNAL:
            return "not_applied", e.code
        case _:
            return "unknown", None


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
    trail_policy: TrailPolicy = field(default_factory=TrailPolicy)
    """The trail's bound (S0244: a setting with the owner's defaults, 1000 changes and 256 MB)."""
    ui_origin: str | None = None
    """The window's origin the change links are made under (`--ui-origin`, checked by `app.main`; None: no link)."""
    agent_wait: float = MCP_WAIT_S
    """`MCP_WAIT` (S0253): how long an AI caller's apply waits for its save (the module's docstring)."""
    limit: ChangesPerHour = field(kw_only=True)
    """S1008 (K2): every AI app's changes per hour (`app.platform.change_limit`), one for the app (the module's
    docstring, step 2a)."""

    def save_guard(self, key: str) -> SaveGuard:
        """The facts the apply's promotion guard reads for `key` (S1073, `changes.save_guard`): its own `mark` and
        `PROMOTED`, never a copy of them."""
        return SaveGuard(test_copy=self.mark(key) is not None, promoted=PROMOTED)

    def apply(
        self,
        key: str,
        ledger: OpenedLedger,
        plan_id: str,
        preview_hash: str,
        acknowledged: frozenset[str],
        applier: Caller,
    ) -> Applied | DomainError:
        """Apply the kept plan and wait for its save (blocking: a worker thread, EP-25); the module's docstring."""
        if ledger.lineage is None:
            return error(ErrorCode.INTERNAL)  # an open without a lineage serves no write (a wiring bug, fail closed)
        target = WriteTarget(key, ledger.root, ledger.lineage, self.app_local_data, self.app_cache, self.mark(key))
        services = self.services
        proposer = services.plans.proposer_of(key, plan_id)
        if proposer is not None and not may_apply(proposer, applier):
            return error(ErrorCode.PLAN_NOT_PROPOSED_BY_CALLER)  # step 0: before the repeat, the checks, the claim
        repeat = self._repeat(key, plan_id, preview_hash)
        if repeat is not None:
            return repeat
        checked = confirm_checks(services, target, plan_id, preview_hash, acknowledged=acknowledged)
        if isinstance(checked, NotDone):
            again = self._repeat(key, plan_id, preview_hash)  # claimed or taken by an apply meanwhile
            if again is not None:
                return again
            return self._looked_up(key, target.lineage, plan_id, preview_hash, applier, checked.error)
        plan = checked
        reserved = self._reserve(applier, (key, plan_id))  # step 2a (S1008): an AI app's change counted first
        if isinstance(reserved, DomainError):
            if reserved.code == ErrorCode.AGENT_CHANGE_LIMIT and applier.key is not None:
                # fix round 1 (red team F1): another apply of this plan may hold the last place; its claim is the
                # answer, so wait until it has tried it (on its completion, a few in-memory steps away)
                self.limit.wait_for_plan(applier.key, (key, plan_id))
            again = self._repeat(key, plan_id, preview_hash)  # claimed or taken by an apply meanwhile
            return again if again is not None else reserved
        try:
            change_id = services.ids.new_id()
            # in memory before the claim: once another apply can find the claim, its status reads `queued`, never
            # "no record: not applied" for a change about to be queued
            self.memory.queued(key, change_id)
            owner = services.plans.claim(key, plan_id, change_id)
            if owner != change_id:
                self.memory.forget_if_queued(key, change_id)
                if reserved is not None:
                    self.limit.release(reserved)  # the claim was lost: this apply made no change
        finally:
            if reserved is not None:
                reserved.settle()  # the claim is tried: an apply of this plan waiting at the limit reads it now
        if owner != change_id:
            if owner is not None:
                return self._answer(key, owner)
            again = self._repeat(key, plan_id, preview_hash)
            return again if again is not None else error(plan_gone(services, target, plan_id))
        work = self._work(target, plan, change_id, applier, acknowledged)
        ticket = services.jobs.submit(save_spec(key), work)
        if isinstance(ticket, Failed):
            # refused at submit: forgotten unless an answer named it meanwhile, then ended `not_applied` (S0291,
            # BL-0431; round 1, RT-1/F2: an unnamed one takes no ended slot, so a flood never pushes real changes out)
            if self.memory.refused_at_submit(key, change_id, ticket.error.code):
                services.plans.unclaim(key, plan_id, change_id)
            return ticket.error
        out = ticket.wait(self.agent_wait if is_ai_caller(applier) else None)
        if out is None and is_ai_caller(applier):
            # `MCP_WAIT` passed (S0253): the save goes on; the answer is the change's status now, by the one rule
            self._finish_later(key, plan_id, change_id, ticket)
            return self._answer(key, change_id)
        match out:
            case Done(value=Saved()):
                return Applied(change_id, "applied")
            case Done(value=NotDone(error=refused)):
                return refused
            case Failed(error=refused):
                self._never_started(key, plan_id, change_id, refused.code)
                return refused
            case _:  # no outcome, or a value of another kind: a bug of ours (INV-22); the trail tells what happened
                return error(ErrorCode.INTERNAL)

    def release_plan(self, key: str, plan_id: str) -> PlanHeld:
        """A draft's plan given up before the draft is proposed again or discarded (S1013; owner's policy A of
        2026-12-18, "a proposed draft is final": only what this run of the app knows counts, never an inference from
        the store's bounded memory or the trail's retention; `PlanStore.release`): `free` when this run proves no save
        of it landed (let go now unclaimed, let go unconfirmed earlier in this run, or its save known not applied),
        `applied` when this run knows its save landed, `in_flight` while an apply holds it or its save runs, `unknown`
        otherwise (an earlier run's plan, one the store's memory forgot, or a save whose outcome is not known)."""
        match self.services.plans.release(key, plan_id):
            case "released" | "gone":
                return "free"
            case "claimed":
                return "in_flight"
            case "unknown":
                return "unknown"
            case "taken":
                pass
        known = self.services.plans.change_of(key, plan_id)
        if known is None:  # pragma: no cover (a taken plan's change is kept with it)
            return "unknown"
        status = self.status(key, known[0])
        if isinstance(status, DomainError):
            return "unknown"
        return {"applied": "applied", "not_applied": "free", "queued": "in_flight", "pending": "in_flight"}.get(  # pyright: ignore[reportReturnType]
            status.status, "unknown"
        )

    def status(self, key: str, change_id: str, *, name: bool = False) -> ChangeStatus | DomainError:
        """`changes.get`: the change's status by the module's rule (memory first, then the trail), or
        `CHANGE_NOT_FOUND` when this session did not issue the id here and this workspace's trail has no record of it
        (S0238 round 1, F2: "no record" proves "not saved" only for an id this session issued here). `name`: the
        status goes into an answer that tells the id (`_answer`; S0291, `ChangeMemory.get`)."""
        seen = self.memory.get(key, change_id, name=name)
        read = self.trail.read(key, change_id)
        known = _status_of(change_id, seen, read)
        if known is not None:
            return known
        if self.trail.set_aside_holds(key, change_id) is not False:
            # S0240 round 4 (DS F1, SEC R5): a record of it was set aside as damaged (or that cannot be told): it may
            # have saved, so never "not found", which a repeat apply would answer as "not applied"
            return ChangeStatus(change_id, "unknown", None, None)
        return error(ErrorCode.CHANGE_NOT_FOUND)

    def listed(self, key: str, entry: str | None = None) -> tuple[Listed, ...] | DomainError:
        """`changes.list`: every change of the workspace's trail with its status (the module's docstring) and, when
        `entry` is asked for, whether it names it, in the scan's order (the list orders them, `app.changes.activity`);
        `TRAIL_UNREADABLE` when the trail's folder or a record cannot be read for a reason that may pass,
        `TRAIL_RECORDS_DAMAGED` when a change has a damaged record (S0240 rounds 2-4: never a list around one).
        Blocking file reads: a worker thread."""
        memory = self.memory

        def keep(c: ScannedChange) -> Listed | Unreadable | None:
            return listed_of(c, memory.get(key, c.change_id), entry)

        scanned = self.trail.scan(key, keep)
        if isinstance(scanned, Unreadable) or any(is_passing(row) for row in scanned):
            return error(ErrorCode.TRAIL_UNREADABLE)  # never an empty or a shorter list; a retry may pass (round 4)
        if any(isinstance(row, Unreadable) for row in scanned):
            return error(ErrorCode.TRAIL_RECORDS_DAMAGED)  # the owner's "Fail closed" (S0240 round 2)
        return tuple(row for row in scanned if isinstance(row, Listed))

    def undo_scan(self, key: str, change_id: str) -> UndoScan | DomainError:
        """`changes.propose_undo`'s read (`UndoScan`): the list's scan, failing closed as the list does
        (`TRAIL_UNREADABLE`, `TRAIL_RECORDS_DAMAGED`), keeping beside each change the files an undo of `change_id`
        needs. The change's own record is read first for its files and place, so only the records after it that name
        its files are held (bounded by the trail's bound). This session's memory is asked first which save of the
        workspace has no record yet (T9, S0276: read before the scan, so a record written meanwhile is never missed
        by both). Blocking file reads: a worker thread."""
        memory = self.memory
        unrecorded = memory.unrecorded(key)
        first = self.trail.read(key, change_id).pending
        own = first if isinstance(first, PendingRecord) else None
        paths: frozenset[str] = frozenset() if own is None else frozenset(f.path for f in own.files)
        place = (0, "") if own is None else (own.seq, change_id)

        def keep(c: ScannedChange) -> tuple[Listed | Unreadable | None, tuple[RecordedFile, ...]]:
            row = listed_of(c, memory.get(key, c.change_id))
            p = c.pending
            if not isinstance(row, Listed) or not isinstance(p, PendingRecord):
                return row, ()
            if c.change_id == change_id:
                return row, p.files
            if (p.seq, c.change_id) <= place:
                return row, ()
            return row, tuple(f for f in p.files if f.path in paths)

        scanned = self.trail.scan(key, keep)
        if isinstance(scanned, Unreadable) or any(is_passing(row) for row, _ in scanned):
            return error(ErrorCode.TRAIL_UNREADABLE)
        if any(isinstance(row, Unreadable) for row, _ in scanned):
            return error(ErrorCode.TRAIL_RECORDS_DAMAGED)
        rows = tuple((row, files) for row, files in scanned if isinstance(row, Listed))
        kept = {row.change_id: files for row, files in rows if files}
        return UndoScan(tuple(row for row, _ in rows), kept, paths, unrecorded)

    def set_aside(self, key: str) -> int | DomainError:
        """`changes.set_aside_damaged`: move the damaged records out of the trail (the module's docstring) and answer
        how many changes had records moved; `TRAIL_UNREADABLE` when the trail's folder cannot be read,
        `TRAIL_SET_ASIDE_FAILED` when a move failed (those moved before stay moved). The scan runs without the trail's
        lock (S0240 round 4, SEC R4: a set-aside with nothing damaged never holds a save back); the lock is held while
        each found change is read again and moved. Blocking file calls: a worker thread."""
        found = self.trail.scan(key, lambda c: c.change_id if set_aside_names(c) else None)
        if isinstance(found, Unreadable):
            return error(ErrorCode.TRAIL_UNREADABLE)
        ids = tuple(i for i in found if i is not None)
        if not ids:
            return 0
        with self.memory.records():
            try:
                return self.trail.set_aside(key, ids)
            except TrailUnavailableError:
                return error(ErrorCode.TRAIL_SET_ASIDE_FAILED)

    def set_aside_count(self, key: str) -> int | None:
        """How many changes are set aside in the workspace's trail (None: cannot be told)."""
        return self.trail.set_aside_count(key)

    def mark_reviewed(self, key: str, change_ids: tuple[str, ...], reviewed: tuple[str, ...] = ()) -> ReviewMarks:
        """`changes.mark_reviewed`'s write (S0254; the module's docstring, "The review marks"): make the markers of
        `change_ids` (a marker already there is counted from the disk), and count `reviewed` (the window's own saves,
        reviewed by rule), under the trail's lock, so no save job numbers, records or trims beside them and a change
        the trim removed meanwhile is counted in neither answer (round 1, RT F2); an empty call takes no lock. A trail
        that cannot be written answers every change to make "not marked" and the reviewed ones in neither count: their
        presence cannot be checked, and they need no mark (fix round 2, RT2-F2). Blocking file calls: a worker
        thread."""
        if not change_ids and not reviewed:
            return ReviewMarks((), ())
        with self.memory.records():
            try:
                return self.trail.mark_reviewed(key, change_ids, reviewed)
            except TrailUnavailableError:
                return ReviewMarks((), change_ids)

    def _never_started(self, key: str, plan_id: str, change_id: str, code: str) -> None:
        """The change's queued job ended without starting (a cancel, a switch, the scheduler's close): it ends
        `not_applied` with `code`, since an early answer or a repeat may have named it, and its plan may be applied
        again."""
        if self.memory.end_if_queued(key, change_id, code):
            self.services.plans.unclaim(key, plan_id, change_id)

    def _finish_later(self, key: str, plan_id: str, change_id: str, ticket: JobTicket) -> None:
        """After an early answer (S0253): a daemon thread waits for the job's end, and a job that never started ends
        its change as the window's path does (`_never_started`), so an agent polling `changes.get` never reads `queued`
        for a change that will never run. A job that ran records its own end. The thread holds no lock while it waits,
        and nothing waits for it: a queued job always gets an outcome (a cancel, a switch or the scheduler's close
        answers it); a job the close leaves unanswered (past its commit point) keeps the thread until the process
        ends."""

        def finish() -> None:
            out = ticket.wait()
            if isinstance(out, Failed):
                self._never_started(key, plan_id, change_id, out.error.code)

        threading.Thread(target=finish, name="apply-finish", daemon=True).start()

    def _reserve(self, applier: Caller, plan: PlanRef) -> Reservation | DomainError | None:
        """Step 2a: an AI app's change reserved against its key's changes per hour (None: the window and the built-in
        assistant, which have no key and no limit). An AI app without a key never applies (`may_apply` refused it
        already; fail closed)."""
        if not is_ai_app(applier):
            return None
        if applier.key is None:
            return error(ErrorCode.AGENT_NO_KEY)
        return self.limit.reserve(applier.key, plan)

    def _repeat(self, key: str, plan_id: str, preview_hash: str) -> Applied | DomainError | None:
        known = self.services.plans.change_of(key, plan_id)
        if known is None:
            return None
        change_id, bound = known
        if bound != preview_hash:
            # S1052 round 1 (M-1): the plan was claimed by an apply with its own hash, which may have saved it; this
            # request saved nothing, but "stale" would invite a second save of the same change
            return error(ErrorCode.PLAN_ALREADY_CONFIRMED)
        return self._answer(key, change_id)

    def _looked_up(
        self, key: str, lineage: str, plan_id: str, preview_hash: str, applier: Caller, refused: DomainError
    ) -> Applied | DomainError:
        """A plan the store does not know (`PLAN_UNKNOWN`: an earlier run's, or one its memory forgot), looked up in
        the workspace's trail (S1054, BL-1153; the module's docstring, step 2b): the change of the one readable pending
        record naming the plan id, written for this workspace and the ledger open now (its `workspace` and `lineage`;
        round 1, RT-1, RT-2), with the same preview hash, for a caller the proposer rule admits, with its status by
        `status`'s rule; else `refused` as it is (a miss proves nothing: the trail keeps only its newest changes).
        Any other refusal is `refused`. Read only: nothing is claimed, counted or recorded. Blocking file reads."""
        if refused.code != ErrorCode.PLAN_UNKNOWN:
            return refused
        found = self.trail.scan(key, lambda c: _naming(c, plan_id))
        if isinstance(found, Unreadable):
            return refused
        hits = [r for r in found if r is not None]
        if len(hits) != 1:  # none, or two records of one plan: a state the writer never makes (never picked)
            return refused
        record = hits[0]
        if record.workspace != key or record.lineage != lineage:
            return refused  # another workspace's record (a copied folder) or another ledger's: not this ledger's change
        if record.preview_hash != preview_hash or not may_apply(record.proposer, applier):
            return refused  # never told of the change (as `_repeat` and step 0 keep it in this run)
        known = self.status(key, record.change_id, name=True)
        if isinstance(known, DomainError):
            return refused  # the record left meanwhile (a trim): not issued here, so "no record" proves nothing
        return Applied(record.change_id, known.status)

    def _answer(self, key: str, change_id: str) -> Applied | DomainError:
        """A repeat's answer for a change the plan store says this session issued here (S0238 round 2, R2-2): when
        the memory has forgotten it and the trail has no record of it, its job never wrote one, so nothing was
        saved: `not_applied`, never "not found". The answer names the change (S0291, BL-0431), so a refusal at its
        submit after a `queued` here ends it `not_applied`, never forgotten."""
        known = self.status(key, change_id, name=True)
        if isinstance(known, DomainError):
            return Applied(change_id, "not_applied") if known.code == ErrorCode.CHANGE_NOT_FOUND else known
        return Applied(change_id, known.status)

    def _work(
        self,
        target: WriteTarget,
        plan: WritePlan,
        change_id: str,
        applier: Caller,
        acknowledged: frozenset[str],
    ) -> Callable[[JobContext], WorkResult]:
        services, memory, trail, key = self.services, self.memory, self.trail, target.workspace
        policy = self.trail_policy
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
                with memory.records():
                    seq = _number(memory, trail, key, lambda facts: _trim(ctx, trail, key, facts, policy, services))
                    tag = f"{services.session}-{job}"
                    record = _pending(change_id, target, plan, applier, acknowledged, services, tag, seq)
                    trail.write_pending(key, record)
            except TrailRecordUnreadableError:
                ctx.log(TRAIL_NOT_WRITTEN, record="pending", errno="unreadable_record")
                return refused(ErrorCode.TRAIL_RECORD_UNREADABLE)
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


def _naming(c: ScannedChange, plan_id: str) -> PendingRecord | None:
    """The change's pending record when it is readable and names the plan (S1054: by its id exactly, never by time,
    description or content); a record of a newer format (`Newer`) or one that cannot be read names none."""
    return c.pending if isinstance(c.pending, PendingRecord) and c.pending.plan_id == plan_id else None


def _pending(
    change_id: str,
    target: WriteTarget,
    plan: WritePlan,
    applier: Caller,
    acknowledged: frozenset[str],
    services: WriteServices,
    journal_tag: str,
    seq: int,
) -> PendingRecord:
    return pending_record(
        plan,
        change_id=change_id,
        workspace=target.workspace,
        lineage=target.lineage,
        applier=applier,
        acknowledged=acknowledged,
        at=services.clock.now(),
        journal_tag=journal_tag,
        seq=seq,
    )


def _number(memory: ChangeMemory, trail: TrailStore, key: str, trim: Callable[[tuple[TrimFacts, ...]], None]) -> int:
    """The change's place in the trail (`ChangeMemory.next_seq` over `_highest_seq`, which hands what it read to
    `trim` when the trail is read: the first save of a session in the workspace, S0244); a place at `MAX_SEQ` or above
    (a trail holding one that high) would make a record none reads, so it refuses (`TrailUnavailableError`)."""
    seq = memory.next_seq(key, lambda: _highest_seq(trail, key, trim))
    if seq >= MAX_SEQ:
        raise TrailUnavailableError("ERANGE")
    return seq


class TrailRecordUnreadableError(Exception):
    """A record of the trail cannot be read while a change is numbered: the apply is refused (S0240 round 2)."""


def _highest_seq(trail: TrailStore, key: str, trim: Callable[[tuple[TrimFacts, ...]], None]) -> int:
    """The highest place a pending record of the workspace's trail holds (0: none). Every pending record must read: one
    that cannot raises `TrailRecordUnreadableError` (S0240 round 2, the owner's "Fail closed": a change is never
    numbered from part of its trail, which could give two changes one place), a folder that cannot be read
    `TrailUnavailableError`, as does a pending record whose read failed for a passing reason (round 4, V4-1). An
    outcome holds no place (round 3, the owner's "Atomic + way out now"): one that cannot
    be read, or one alone, is not looked at here."""

    def seq_of(c: ScannedChange) -> tuple[int | Unreadable, TrimFacts]:
        if isinstance(c.pending, Unreadable):
            return c.pending, trim_facts(c)
        if isinstance(c.pending, Newer):  # S0256: a newer record holds its place (its envelope's `seq`)
            return (c.pending.seq or 0), trim_facts(c)
        return (c.pending.seq if isinstance(c.pending, PendingRecord) else 0), trim_facts(c)

    read = trail.scan(key, seq_of)
    if isinstance(read, Unreadable):
        raise TrailUnavailableError("unreadable_folder")
    seqs = [n for n, _ in read]
    if any(is_passing(n) for n in seqs):
        raise TrailUnavailableError("unreadable_folder")  # round 4 (V4-1): a passing error is no damaged record
    if any(isinstance(n, Unreadable) for n in seqs):
        raise TrailRecordUnreadableError
    trim(tuple(f for _, f in read))  # S0244: only once numbering has read every pending record
    return max((n for n in seqs if isinstance(n, int)), default=0)


def _trim(
    ctx: JobContext,
    trail: TrailStore,
    key: str,
    facts: tuple[TrimFacts, ...],
    policy: TrailPolicy,
    services: WriteServices,
) -> None:
    """The trail's bound (S0244, BL-0410; the owner's "1000 changes, 256 MB (Recommended)"; the orchestrator's W1):
    at the first save of a session in a workspace, inside numbering's read and under the trail's lock, the changes
    past the bound go (`trail.trimmed`: never one of this session, never from a trail not read whole), with the
    leftover temporary record files. Housekeeping: a trim that cannot run is logged and the save goes on."""
    gone = trimmed(facts, policy, services.session)
    if gone is None:
        ctx.log(TRAIL_NOT_TRIMMED, why="not_whole")
        return
    try:
        changes, parts = trail.trim(key, gone)
    except TrailUnavailableError as e:
        ctx.log(TRAIL_NOT_TRIMMED, why="failed", errno=e.errno_name.lower())
        return
    if changes or parts:
        ctx.log(TRAIL_TRIMMED, changes=changes, parts=parts)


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
    """The outcome, in memory first (so `changes.get` tells it even when the record cannot be written), then on disk
    (atomic: a list meanwhile reads no outcome and the memory's, S0240 round 3, F2). An `unknown` ending writes no
    record (S0259, BL-0423, S0244's F-C): a record is created once, so an `unknown` one could never be settled; the
    pending record alone reads `unknown` until the next open settles it (`app.workspaces.settling`)."""
    memory.end(key, change_id, status, code)
    if status == "unknown":
        return
    try:
        with memory.records():
            trail.write_outcome(key, OutcomeRecord(change_id, services.clock.now(), status, code))
    except TrailUnavailableError as e:
        ctx.log(TRAIL_NOT_WRITTEN, record="outcome", errno=e.errno_name.lower())


def _window_of(pending: PendingRecord | Newer | Unreadable | None) -> bool | None:
    """Whether the window applied the change, as its pending record tells (`ChangeStatus.window`)."""
    if isinstance(pending, PendingRecord):
        return not is_ai_caller(pending.applier)
    return False if isinstance(pending, Newer) else None


def _status_of(
    change_id: str, seen: tuple[Phase, Settled | None, str | None] | None, read: TrailRead
) -> ChangeStatus | None:
    record = read.pending if isinstance(read.pending, PendingRecord) else None
    newer = is_newer(read)  # S0256: a newer outcome's status is not read, so it falls to "a record is there"
    marker = read.reviewed
    window = _window_of(read.pending)
    if isinstance(read.outcome, OutcomeRecord):
        return ChangeStatus(change_id, read.outcome.status, read.outcome.code, record, newer, marker, window)
    if seen is not None and seen[0] == "ended" and seen[1] is not None:
        return ChangeStatus(change_id, seen[1], seen[2], record, newer, marker, window)
    if seen is not None and seen[0] == "pending":
        return ChangeStatus(change_id, "pending", None, record, newer, marker, window)
    if read.pending is not None or read.outcome is not None:  # a record (or one that cannot be read) is there
        status = "pending" if seen is not None else "unknown"
        return ChangeStatus(change_id, status, None, record, newer, marker, window)
    if seen is not None:
        return ChangeStatus(change_id, "queued", None, None, marker=marker)
    return None  # neither issued here this session nor recorded: not found (never "not saved", S0238 round 1, F2)
