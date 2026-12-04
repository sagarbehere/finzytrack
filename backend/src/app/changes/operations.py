"""`changes.apply` and `changes.get` (S0238; `design/specs/shared-layer.md` §2.4 item 4, §3.1, §3.2; ADR-0073 decision
3; INV-13; BL-0013).

- **`changes.apply {plan_id, preview_hash, acknowledged_error_keys}`** (the one `apply`, `x-ft-writes: ledger`): saves
  a plan a propose kept, naming it and the hash of what was shown, with the new errors' keys acknowledged (ADR-0067),
  through the open workspace's apply (`app.workspaces.applies.WorkspaceApplies`): the confirm's checks, a change id,
  the pending record in the activity trail before the save, the save, the outcome record. It answers `{change_id,
  status}`; a save that did not save answers its own refusal. A repeat answers the same change's id and status (T1).
  An agent or the assistant is refused `AGENT_APPLY_NOT_YET` by the dispatcher before it runs (T2: until S-W2 and
  S-U2), and no workspace is a test copy before M3, so every product apply is `UNPROMOTED_MUTATOR_ON_REAL_LEDGER`
  until S-W2's promotion (ADR-0014 as amended).
- **`changes.get {change_id}`** (a query, offered to agents): the change's status (`queued`, `pending`, `applied`,
  `not_applied`, `unknown`; the rule is `app.workspaces.applies`'), or `CHANGE_NOT_FOUND` for an id this session did
  not issue here that this workspace's trail has no record of (S0238 round 1), the registry code that said "not
  applied", and the
  change's record when it can be read: who proposed and applied it, why, the summary, the files with their hashes, the
  entries and accounts it touched (D3), the net effect, the acknowledged keys, the reconciled balances it breaks
  (S0239; null when its plan was not checked). Every text the record holds is
  `UntrustedText` (the ledger's, the caller's, or a file another program could have written), so agents get it
  wrapped.

Both name the `ledger_version` of the generation the call pinned at its start (`OpContext.read()`); the apply's save is
checked against the plan's own generation inside its job.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Final, Literal

from pydantic import BaseModel, Field

from app.domain.errors import DomainError
from app.ops.context import OpContext
from app.ops.fields import CivilDate, Money, Untrusted
from app.ops.op import Op
from app.platform.errors import ErrorCode
from app.platform.plans import PlanCaller
from app.platform.trail import CHANGE_ID_PATTERN, PendingRecord
from app.workspaces.applies import ChangeStatus

__all__ = [
    "APPLY",
    "GET",
    "OPERATIONS",
    "Applied",
    "ApplyInput",
    "ChangeAnswer",
    "ChangeRecord",
    "ChangedFile",
    "GetChange",
    "Party",
    "RecordedBreak",
    "RecordedDelta",
    "RecordedEntry",
    "RecordedPosting",
]

MAX_KEYS: Final = 1000
STATUS = Literal["queued", "pending", "applied", "not_applied", "unknown"]


class ApplyInput(BaseModel, frozen=True, extra="forbid"):
    """Which kept plan to save: its id, the preview hash the caller was shown, and the keys of the new errors it accepts
    (exactly the plan's, or none when it has none: `ACK_REQUIRED`, `ACK_UNEXPECTED`)."""

    plan_id: str = Field(min_length=1, max_length=128)
    preview_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    acknowledged_error_keys: list[str] = Field(default_factory=list[str], max_length=MAX_KEYS)


class Applied(BaseModel, frozen=True, extra="forbid"):
    """The apply's answer: the change's id (its address in the activity trail) and its status."""

    change_id: str
    status: STATUS


class GetChange(BaseModel, frozen=True, extra="forbid"):
    """A change's id, as `changes.apply` answered it."""

    change_id: str = Field(pattern=CHANGE_ID_PATTERN)


class Party(BaseModel, frozen=True, extra="forbid"):
    """Who proposed or applied a change: the window, an outside agent or the assistant, with its name as it claimed it
    and its conversation, if any."""

    kind: Literal["window", "agent", "assistant"]
    client: Untrusted | None
    conversation: Untrusted | None


class RecordedPosting(BaseModel, frozen=True, extra="forbid"):
    """A posting of a recorded entry: its account and commodity as the record's text (untrusted: a record is a file
    another program could write, and the sidecar judges no commodity syntax, S0238 round 2), its amount as `Money`."""

    account: Untrusted
    amount: Money | None
    commodity: Untrusted | None


class RecordedEntry(BaseModel, frozen=True, extra="forbid"):
    """An entry a change added, as its record holds it (the `Proposal`'s entry, its flag and commodities untrusted)."""

    change: Literal["added", "changed", "removed"]
    key_digest: str
    content_hash: str | None
    date: CivilDate
    flag: Untrusted
    payee: Untrusted | None
    narration: Untrusted
    tags: list[Untrusted]
    links: list[Untrusted]
    postings: list[RecordedPosting]


class RecordedDelta(BaseModel, frozen=True, extra="forbid"):
    """How much one balance moved, as the record holds it (its commodity untrusted)."""

    account: Untrusted
    commodity: Untrusted
    delta: Money


class RecordedBreak(BaseModel, frozen=True, extra="forbid"):
    """A reconciled balance the change breaks, as its record holds it (S0239; the `Proposal`'s `BrokenBalanceItem`, its
    account and commodity untrusted: a record is a file another program could write)."""

    key: str
    account: Untrusted
    date: CivilDate
    commodity: Untrusted
    expected: Money | None
    actual: Money | None
    off_by: Money | None


class ChangedFile(BaseModel, frozen=True, extra="forbid"):
    """A file the change writes, with the SHA-256 of its bytes before and after."""

    path: Untrusted
    pre_sha: Untrusted
    post_sha: Untrusted


class ChangeRecord(BaseModel, frozen=True, extra="forbid"):
    """A change's record in the activity trail (shared-layer §3.1), as it was written before its save."""

    at: datetime
    proposer: Party
    applier: Party
    reason: Untrusted | None
    summary: Untrusted
    op: Untrusted
    mutator: Untrusted
    files: list[ChangedFile]
    entries: list[RecordedEntry] | None
    accounts: list[Untrusted]
    net_effect: list[RecordedDelta]
    acknowledged_error_keys: list[Untrusted]
    breaks_reconciled: list[RecordedBreak] | None
    plan_id: Untrusted
    preview_hash: Untrusted


class ChangeAnswer(BaseModel, frozen=True, extra="forbid"):
    """`changes.get`'s answer: the status, the code that said "not applied" (else null), and the record (null when there
    is none, or it cannot be read)."""

    change_id: str
    status: STATUS
    code: Untrusted | None
    change: ChangeRecord | None


def _party(c: PlanCaller) -> Party:
    return Party(kind=c.kind, client=c.client, conversation=c.conversation)


def record_of(r: PendingRecord) -> ChangeRecord:
    return ChangeRecord(
        at=r.at,
        proposer=_party(r.proposer),
        applier=_party(r.applier),
        reason=r.reason,
        summary=r.summary,
        op=r.op,
        mutator=r.mutator,
        files=[ChangedFile(path=f.path, pre_sha=f.pre_sha, post_sha=f.post_sha) for f in r.files],
        entries=None
        if r.entries is None
        else [
            RecordedEntry(
                change="added",
                key_digest=e.key_digest,
                content_hash=e.content_hash,
                date=e.date,
                flag=e.flag,
                payee=e.payee,
                narration=e.narration,
                tags=list(e.tags),
                links=list(e.links),
                postings=[
                    RecordedPosting(account=p.account, amount=p.amount, commodity=p.commodity) for p in e.postings
                ],
            )
            for e in r.entries
        ],
        accounts=list(r.accounts),
        net_effect=[RecordedDelta(account=d.account, commodity=d.commodity, delta=d.delta) for d in r.net_effect],
        acknowledged_error_keys=list(r.acknowledged),
        breaks_reconciled=None
        if r.breaks_reconciled is None
        else [
            RecordedBreak(
                key=b.key,
                account=b.account,
                date=b.date,
                commodity=b.commodity,
                expected=b.expected,
                actual=b.actual,
                off_by=b.off_by,
            )
            for b in r.breaks_reconciled
        ],
        plan_id=r.plan_id,
        preview_hash=r.preview_hash,
    )


def answer_of(s: ChangeStatus) -> ChangeAnswer:
    return ChangeAnswer(
        change_id=s.change_id,
        status=s.status,
        code=s.code,
        change=None if s.record is None else record_of(s.record),
    )


def _apply(ctx: OpContext, inp: ApplyInput) -> Applied:
    ctx.read()  # the answer's ledger_version: the generation published when the apply was asked
    out = ctx.ws.apply(inp.plan_id, inp.preview_hash, frozenset(inp.acknowledged_error_keys), ctx.caller.as_plan())
    if isinstance(out, DomainError):
        raise out
    return Applied(change_id=out.change_id, status=out.status)


def _get(ctx: OpContext, inp: GetChange) -> ChangeAnswer:
    ctx.read()
    known = ctx.ws.change(inp.change_id)
    if isinstance(known, DomainError):
        raise known
    return answer_of(known)


APPLY: Final[Op[Any, Any]] = Op(
    name="changes.apply",
    version=1,
    kind="apply",
    scope="ledger",
    summary=(
        "Apply a plan a propose tool made, naming its plan_id and preview_hash, and the keys of its new ledger errors "
        "to save anyway. Every applied change is recorded with its reason in Finzytrack's activity list."
    ),
    input=ApplyInput,
    output=Applied,
    errors=(
        ErrorCode.PLAN_EXPIRED,
        ErrorCode.PLAN_UNKNOWN,
        ErrorCode.PREVIEW_STALE,
        ErrorCode.ACK_REQUIRED,
        ErrorCode.ACK_UNEXPECTED,
        ErrorCode.UNPROMOTED_MUTATOR_ON_REAL_LEDGER,
        ErrorCode.AGENT_APPLY_NOT_YET,
        ErrorCode.ENCRYPTED_FILE_NOT_EDITABLE,
        ErrorCode.WRITE_REFUSED_CHECK_FAILED,
        ErrorCode.LEDGER_EXTERNALLY_CHANGED,
        ErrorCode.WRITES_PAUSED,
        ErrorCode.WORKSPACE_NOT_READY,
        ErrorCode.CHANGE_NOT_SAVED,
        ErrorCode.CHANGE_OUTCOME_UNKNOWN,
        ErrorCode.ENGINE_QUEUE_FULL,
        ErrorCode.ENGINE_STOPPED,
        ErrorCode.ENGINE_UNAVAILABLE,
        ErrorCode.JOB_CANCELLED,
        ErrorCode.TRAIL_UNAVAILABLE,
        ErrorCode.CHANGE_NOT_FOUND,
    ),
    run=_apply,
)

GET: Final[Op[Any, Any]] = Op(
    name="changes.get",
    version=1,
    kind="query",
    scope="ledger",
    summary=(
        "What became of a change changes_apply answered: its status (queued, pending, applied, not_applied, unknown) "
        "and its record: who proposed and applied it, why, and what it changed."
    ),
    input=GetChange,
    output=ChangeAnswer,
    errors=(ErrorCode.CHANGE_NOT_FOUND,),
    run=_get,
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (APPLY, GET)
