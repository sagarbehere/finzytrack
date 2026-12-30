"""The Transactions drafts operations (A-transactions B.2.2 the `transactions.drafts.*` rows, "Staged and kept drafts",
J-D2, R2-T13, R2-T22; shared-layer §2.8; TS8, S1012): `transactions.drafts.stage`, `.get` and `.discard`, over the one
session store (`app.platform.sessions`) with the draft family (`app.transactions.drafts`). Every draft is its
caller's: the window's is its kept draft (J-D2), an agent's the one it stages in parts (R2-T13).

- **`transactions.drafts.stage`** (stage): without `draft_id`, a new draft of the caller with the steps in `append`
  (its id 128 random bits from `secrets`, never guessable); with it, the steps in `remove` taken out of the caller's
  draft and those in `append` added, applied whole or not at all as one revision. It answers `{draft_id, revision,
  added}`: the ids of the steps it added, `<request_id>.<n>`. A `remove` names only steps this draft added (by the
  stage call that added them, found in O(1)); one already removed changes nothing. `expected_revision` older than the
  draft is `DRAFT_STALE {revision}`, nothing changed. A second draft of the caller is `DRAFTS_FULL {bound}` (the
  window one per workspace, each AI app one; nothing is evicted; an AI app's draft with no call for the plan store's
  TTL is released by its next create, `app.transactions.drafts`).
  A stage that would take the draft's log past its byte bound (64 MiB, fixed; owner, 2026-12-18: "Fixed 64 MB cap is
  fine, go ahead.") is `DRAFT_TOO_LARGE {bound}`, nothing written, unless it only removes steps. A stage after a last
  line of a newer build is `DRAFT_NEWER`, after one that does not read `DRAFT_UNREADABLE` (O(1)); damage in an earlier
  line is found by a read only, so such a stage is applied into a draft every read then refuses whole (a stated limit).
- **`transactions.drafts.get`** (query, paged): the caller's draft by id, or without one the caller's own draft in
  this workspace (`draft: null` when it has none), its steps in order, a page at a time (the draft's revision plays
  the generation: a stage between two pages makes the next cursor `CURSOR_STALE` with its restart). The window also
  gets `damaged`: the ids of the drafts in this workspace whose files do not read, so it can discard them (INV-22's
  way out); an agent never sees another caller's draft, damaged or not.
- **`transactions.drafts.discard`** (stage): the caller's draft ended and its files removed; a repeat answers `{}`
  again (the store keeps the ending call's answer). A draft the window proposed (S1013, TS6) is discarded unless a
  save of its plan runs now (`DRAFT_HELD`); its plan, held unclaimed, is let go; the answer's `last_save` says what
  that save did as this run knows it (`saved`, `not_saved`, `unknown`: its changes may already be in the ledger).
  A stage into a proposed draft is `DRAFT_PROPOSED`: a proposed draft is final (owner's policy A, 2026-12-18). The
  window's discard of a draft it cannot read removes it (a damaged draft's owner cannot be told).
- **`transactions.drafts.settle`** (stage, the window's only; S1066, TS18; owner, 2026-12-30: "Settle from this run's
  proof (Rec.)"): what became of the window's proposed draft, by the same proof (`_settle`): saved, the draft ends with
  the steps its plan held; never saved, it takes stages again and its plan is let go; a save running now `DRAFT_HELD`;
  one this run cannot tell about `DRAFT_UNSETTLED` (the steps stay locked); an open draft `none`, nothing written
  (S1066 round 1, V9).

**One owner** (shared-layer §2.8): a draft is read, staged into and discarded only by the caller that made it
(`Caller.same`: kind, key, conversation; never the name, S1006); any other caller's id is `DRAFT_UNKNOWN`, as one
never made, so its existence is not told. Unlike an import session, the window neither reads nor discards an AI's
draft (the design gives that exception to imports and reconciliations only). A draft whose files do not read is
`DRAFT_UNREADABLE {draft_id}` to the window and `DRAFT_UNKNOWN` to an AI caller (whose it is cannot be told); one whose
files read but whose steps do not is `DRAFT_UNREADABLE` to its owner; a draft written by a newer
Finzytrack is `DRAFT_NEWER {draft_id}`, never damaged.

**Each call is applied whole or not at all and runs to its end once received** (R2-T23): a stage takes its draft's
turn in the app's queue map (a create its owner's creation turn, so two creates of one caller cannot both pass its
bound), and a caller that leaves does not stop it (`app.workspaces.queues`); its repeat answers it.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from collections.abc import Callable, Iterator
from functools import partial
from typing import Any, Final, Literal, Self

from pydantic import BaseModel, Field, model_validator
from pydantic_core import PydanticSerializationError, to_json

from app.domain.errors import Issue
from app.ops.context import OpContext
from app.ops.fields import RequestId, SessionId, request_digest
from app.ops.op import Op
from app.ops.paging import Cursor, Direction, Page, PageInput, decode_cursor, encode_cursor, filters_digest
from app.platform.callers import Caller
from app.platform.errors import (
    DraftDetails,
    DraftsFullDetails,
    DraftStaleDetails,
    DraftTooLargeDetails,
    ErrorCode,
    error,
)
from app.platform.sessions import (
    Answered,
    Damaged,
    Edit,
    Full,
    NotNow,
    Reused,
    SessionStore,
    Stale,
    StoppedWrite,
    TooLarge,
    Unknown,
    Unreadable,
    View,
)
from app.platform.sessions import Step as Call
from app.platform.staged import count_key
from app.transactions.drafts import FAMILY, NAME, TARGET, DraftDamaged, DraftNewer, check_line, line_ops, page_of
from app.transactions.steps import MAX_INT, StepAnswer, StepId, StepInput, answered
from app.workspaces.applies import PlanHeld
from app.workspaces.queues import creation_key, session_key

__all__ = ["OPERATIONS", "new_draft_id", "proposed_save"]

STAGE_NAME: Final = "transactions.drafts.stage"
GET_NAME: Final = "transactions.drafts.get"
DISCARD_NAME: Final = "transactions.drafts.discard"
SETTLE_NAME: Final = "transactions.drafts.settle"


class StageDraft(BaseModel, frozen=True, extra="forbid"):
    """A stage call: a new draft (no `draft_id`) or a change of the caller's draft."""

    request_id: RequestId
    draft_id: SessionId | None = None
    expected_revision: int | None = Field(default=None, ge=1, le=MAX_INT)
    append: list[StepInput] = Field(default_factory=list[StepInput])
    remove: list[StepId] = Field(default_factory=list[StepId])

    @model_validator(mode="after")
    def _a_change(self) -> Self:
        if not (self.append or self.remove):
            msg = "append or remove at least one step"
            raise ValueError(msg)
        if self.draft_id is None and (self.remove or self.expected_revision is not None):
            msg = "remove and expected_revision name a draft: give its draft_id"
            raise ValueError(msg)
        if len(set(self.remove)) != len(self.remove):
            msg = "each step is removed once"
            raise ValueError(msg)
        return self


class Staged(BaseModel, frozen=True):
    """The draft after the call: its id, its revision, and the ids of the steps this call added, in order."""

    draft_id: str
    revision: int
    added: list[str]


class GetDraft(PageInput, frozen=True, extra="forbid"):
    """A draft by id, or the caller's own (none given)."""

    draft_id: SessionId | None = None


class DraftView(BaseModel, frozen=True):
    draft_id: str
    revision: int
    steps: Page[StepAnswer]


class DraftAnswer(BaseModel, frozen=True):
    """The draft (null: the caller has none here) and, to the window only, the ids of drafts that do not read."""

    draft: DraftView | None
    damaged: list[str]


class DiscardDraft(BaseModel, frozen=True, extra="forbid"):
    request_id: RequestId
    draft_id: SessionId


class DraftDiscarded(BaseModel, frozen=True):
    """The draft is gone; `last_save` says what its last save did, as this run knows it (`LastSave`)."""

    last_save: Literal["none", "saved", "not_saved", "unknown"]


def new_draft_id() -> str:
    """128 random bits from `secrets`, written as a lower-case UUID (the store's id form); not a version-4 UUID, whose
    six fixed bits would leave 122 (B.2.2: "128 random bits")."""
    return str(uuid.UUID(bytes=secrets.token_bytes(16)))


def _store(ctx: OpContext) -> SessionStore:
    store = ctx.ws.session_store(FAMILY)
    if store is None:  # pragma: no cover (a container made without the app's folder: a wiring bug)
        raise error(ErrorCode.INTERNAL)
    return store


def _answer(added: list[str], v: View) -> dict[str, Any]:
    return {"draft_id": v.session_id, "revision": v.revision, "added": added}


def _check_removes(store: SessionStore, ctx: OpContext, draft_id: str, remove: list[str]) -> None:
    """Each id in `remove` must name a step this draft added: its request id one this draft applied, whose answer lists
    the id (O(1) per id: the answer file). Else `VALIDATION_FAILED` at the id, nothing changed."""
    owner = ctx.caller
    answers: dict[str, Any] = {}
    issues: list[Issue] = []
    for i, sid in enumerate(remove):
        request = sid.rsplit(".", 1)[0]
        if request not in answers:
            answers[request] = store.answer_of(owner, draft_id, request)
        added = answers[request].get("added") if isinstance(answers[request], dict) else None
        if not (isinstance(added, list) and sid in added):
            issues.append(Issue(path=f"/remove/{i}", message="no step of this draft has this id"))
    if issues:
        raise error(ErrorCode.VALIDATION_FAILED, issues=tuple(issues))


def _check_last(draft_id: str, last: list[tuple[str, Any]]) -> None:
    """The draft's last line read before a stage appends after it (O(1)): a newer build's line is `DRAFT_NEWER`, one
    that does not read `DRAFT_UNREADABLE` (S1012 RT-4/F7, F8; damage in an earlier line is found by a read only)."""
    try:
        check_line(last)
    except DraftNewer:
        raise error(ErrorCode.DRAFT_NEWER, DraftDetails(draft_id)) from None
    except DraftDamaged:
        raise _unreadable(draft_id) from None


def _unreadable(draft_id: str) -> Exception:
    """A draft that does not read, told with its id. The store never raises its damage to an AI caller (it answers
    `Unknown`: whose a damaged folder is cannot be told), so an AI caller meets this only for its own draft whose steps
    do not read."""
    return error(ErrorCode.DRAFT_UNREADABLE, DraftDetails(draft_id))


def _stage(ctx: OpContext, inp: StageDraft) -> Staged:
    ctx.read()  # the answer's ledger_version
    store = _store(ctx)
    owner = ctx.caller
    body = request_digest(inp)
    if inp.draft_id is None:
        ops, added = line_ops(inp.request_id, inp.append, [])
        call = Call("staged", partial(_answer, [s.id for s in added]), edits=((TARGET, ops),), body=body)
        out = store.create(owner, new_draft_id(), inp.request_id, call)
    else:
        draft_id = inp.draft_id
        try:
            seen = store.last_edits(owner, draft_id)  # O(1): the tail the store reads anyway
            if isinstance(seen, Unknown):
                raise error(ErrorCode.DRAFT_UNKNOWN)
            if store.answer_of(owner, draft_id, inp.request_id) is None:  # a repeat is the store's to answer (RT-6)
                _check_last(draft_id, seen[1])
                _check_removes(store, ctx, draft_id, inp.remove)
        except Unreadable:
            raise _unreadable(draft_id) from None
        ops, added = line_ops(inp.request_id, inp.append, inp.remove)
        call = Call(
            "staged", partial(_answer, [s.id for s in added]), edits=((TARGET, ops),), body=body, grows=bool(added)
        )
        try:
            out = store.stage(owner, draft_id, inp.request_id, call, inp.expected_revision)
        except Unreadable:
            raise _unreadable(draft_id) from None
    match out:
        case Answered(answer=answer):
            return Staged.model_validate(answer)
        case Reused():
            raise error(ErrorCode.REQUEST_ID_REUSED)
        case Unknown():
            raise error(ErrorCode.DRAFT_UNKNOWN)
        case Stale(revision=revision):
            raise error(ErrorCode.DRAFT_STALE, DraftStaleDetails(revision))
        case Full(bound=bound):
            raise error(ErrorCode.DRAFTS_FULL, DraftsFullDetails(bound))
        case TooLarge(bound=bound):
            raise error(ErrorCode.DRAFT_TOO_LARGE, DraftTooLargeDetails(bound))
        case NotNow():  # S1013 round 2 (owner's policy A): a proposed draft takes no stage
            raise error(ErrorCode.DRAFT_PROPOSED, DraftDetails(inp.draft_id or ""))
        case StoppedWrite():  # pragma: no cover (nothing is streamed)
            raise error(ErrorCode.INTERNAL)


def _generation(draft_id: str, revision: int) -> str:
    """The draft's revision as a cursor's generation (`gen-<revision>-<16 hex of the id>`, `app.ops.paging`'s form)."""
    return f"gen-{revision}-{hashlib.sha256(draft_id.encode()).hexdigest()[:16]}"


def _cursor_at(draft_id: str, revision: int, at: int, direction: Direction) -> str:
    generation = _generation(draft_id, revision)
    filters = filters_digest({"draft_id": draft_id})
    return encode_cursor(Cursor(GET_NAME, filters, generation, direction, (at,), draft_id))


def _window(draft_id: str, revision: int, inp: GetDraft) -> tuple[int, int, Direction]:
    """Where the page starts and how many steps it holds before reading (`next` from `at`, `prev` up to `at`)."""
    if inp.cursor is None:
        return 0, inp.limit, "next"
    generation = _generation(draft_id, revision)
    filters = filters_digest({"draft_id": draft_id})
    cursor = decode_cursor(inp.cursor, op=GET_NAME, filters=filters, generation=generation)
    at = cursor.keys[0] if len(cursor.keys) == 1 else None
    if not isinstance(at, int) or at < 0:
        raise error(ErrorCode.CURSOR_MISMATCH)
    if cursor.direction == "prev":
        return max(0, at - inp.limit), at - max(0, at - inp.limit), "prev"
    return at, inp.limit, "next"


def _read_page(draft_id: str, inp: GetDraft, view: View, log: Callable[[], Iterator[Edit]]) -> DraftView:
    start, count, _ = _window(draft_id, view.revision, inp)
    try:
        steps, total = page_of(log, start, count)
    except DraftNewer:
        raise error(ErrorCode.DRAFT_NEWER, DraftDetails(draft_id)) from None
    except DraftDamaged:
        raise _unreadable(draft_id) from None
    if start > total:
        raise error(ErrorCode.CURSOR_MISMATCH)
    end = start + len(steps)
    page = Page[StepAnswer](
        items=[answered(s) for s in steps],
        next_cursor=_cursor_at(draft_id, view.revision, end, "next") if end < total else None,
        prev_cursor=_cursor_at(draft_id, view.revision, start, "prev") if start > 0 else None,
        total=total,
    )
    return DraftView(draft_id=draft_id, revision=view.revision, steps=page)


def _get(ctx: OpContext, inp: GetDraft) -> DraftAnswer:
    ctx.read()
    store = _store(ctx)
    owner = ctx.caller
    damaged: list[str] = []
    draft_id = inp.draft_id
    if draft_id is None:
        seen = store.views(owner)  # the caller's own, an AI caller's to the window, the damaged ones to the window
        damaged = [d.session_id for d in seen if isinstance(d, Damaged)]
        mine = [v for v in seen if isinstance(v, View) and v.owner.same(owner)]
        if not mine:
            return DraftAnswer(draft=None, damaged=damaged)
        draft_id = mine[0].session_id
    try:
        got = store.read_edits(owner, draft_id, partial(_read_page, draft_id, inp))
    except Unreadable:
        raise _unreadable(draft_id) from None
    if isinstance(got, Unknown):
        if inp.draft_id is None:  # discarded since the listing
            return DraftAnswer(draft=None, damaged=damaged)
        raise error(ErrorCode.DRAFT_UNKNOWN)
    answer = DraftAnswer(draft=got[1], damaged=damaged)
    try:
        to_json(answer)  # defence in depth (RT-1): an answer that cannot be written is the draft's damage, not INTERNAL
    except PydanticSerializationError:
        raise _unreadable(draft_id) from None
    return answer


LastSave = Literal["none", "saved", "not_saved", "unknown"]
"""What a discarded draft's last save did, as this run of the app knows it (S1013 round 2): `none` (the draft was
never proposed), `saved`, `not_saved`, `unknown` (an earlier run's save, or one whose outcome is not known: the draft's
changes may already be in the ledger; Activity tells)."""


def proposed_save(ctx: OpContext, store: SessionStore, owner: Caller, draft_id: str) -> PlanHeld | None:
    """What became of the plan of a draft the window proposed (S1013; owner's policy A of 2026-12-18, "a proposed
    draft is final"), asked of this run's plan store (`WorkspaceApplies.release_plan`, which also lets the plan go
    when no apply holds it, so a draft given up is never saved by its old plan after); None when the draft is not
    proposed (or not the caller's, or not there: the call's own answer tells it). Taken in the draft's turn."""
    v = store.view(owner, draft_id)
    if not isinstance(v, View) or v.state != "proposed" or v.plan_id is None or not v.owner.same(owner):
        return None
    return ctx.ws.release_plan(v.plan_id)


def _discarded(last_save: LastSave, _v: View) -> dict[str, Any]:
    return {"last_save": last_save}


LAST_SAVE: Final[tuple[tuple[str, LastSave], ...]] = (
    ("free", "not_saved"),
    ("applied", "saved"),
    ("unknown", "unknown"),
)


def _discard(ctx: OpContext, inp: DiscardDraft) -> DraftDiscarded:
    """A draft's discard (the module's docstring): refused only while a save of its proposed plan runs
    (`DRAFT_HELD`); otherwise it goes ahead, its answer saying what the last save did (`last_save`)."""
    ctx.read()
    store = _store(ctx)
    owner = ctx.caller
    try:
        save = proposed_save(ctx, store, owner, inp.draft_id)
        if save == "in_flight":
            raise error(ErrorCode.DRAFT_HELD, DraftDetails(inp.draft_id))
        last: LastSave = "none" if save is None else dict(LAST_SAVE)[save]
        call = Call("discarded", partial(_discarded, last), body=request_digest(inp))
        out = store.stage(owner, inp.draft_id, inp.request_id, call)  # the owner's only: never another's draft
    except Unreadable:
        # the window's way out (an AI caller gets Unknown, never this); refused, never "discarded", when it stays
        if store.remove_damaged(owner, inp.draft_id):
            return DraftDiscarded(last_save="unknown")  # a draft that does not read: whether it was saved is unknown
        raise error(ErrorCode.DRAFT_UNREADABLE, DraftDetails(inp.draft_id)) from None
    match out:
        case Answered(answer=answer):  # an answer an earlier build stored (`{}`) does not say: unknown (V3-5)
            return DraftDiscarded.model_validate({"last_save": "unknown", **answer})
        case Reused():
            raise error(ErrorCode.REQUEST_ID_REUSED)
        case Unknown():
            raise error(ErrorCode.DRAFT_UNKNOWN)
        case NotNow() | Stale() | Full() | StoppedWrite() | TooLarge():  # pragma: no cover (not a discard's outcome)
            raise error(ErrorCode.INTERNAL)


class SettleDraft(BaseModel, frozen=True, extra="forbid"):
    request_id: RequestId
    draft_id: SessionId


class DraftSettled(BaseModel, frozen=True):
    """What the settle found (`LastSave` but `unknown`, which it refuses): `none` (the draft was not proposed: nothing
    changed), `not_saved` (its plan never saved: the draft takes stages again), `saved` (its save landed: the draft
    and the steps it held are gone, `revision` null)."""

    last_save: Literal["none", "saved", "not_saved"]
    revision: int | None


def _settled(last_save: LastSave, v: View) -> dict[str, Any]:
    return {"last_save": last_save, "revision": None if last_save == "saved" else v.revision}


SETTLE_EVENTS: Final[tuple[tuple[str, tuple[str, LastSave]], ...]] = (
    ("free", ("reopened", "not_saved")),
    ("applied", ("discarded", "saved")),
)
"""What a settle does for each plan answer this run proves (`release_plan`); `in_flight` and `unknown` are refused."""


def _settle(ctx: OpContext, inp: SettleDraft) -> DraftSettled:
    """The window's settle of its draft (S1066, TS18; owner, 2026-12-30: "Settle from this run's proof (Rec.)"): what
    became of a proposed draft's plan, asked of this run's plan store only (`proposed_save`, policy A's one proof,
    which also lets an unclaimed plan go, so it is never applied after). Saved: the draft ends with the steps its plan
    held (a proposed draft took no stage after its plan, so that is all of them). Never saved: it takes stages again.
    A save running now is `DRAFT_HELD`, one this run cannot tell about `DRAFT_UNSETTLED`, both changing nothing. An
    open draft is answered `none` and nothing is written (round 1, V9: a page open never moves the revision). A
    repeat answers as its first call, asking the plan store nothing
    (a plan proposed since then is never let go by a retried call)."""
    ctx.read()
    store = _store(ctx)
    owner = ctx.caller
    try:
        repeat = store.answer_of(owner, inp.draft_id, inp.request_id) is not None
        save = None if repeat else proposed_save(ctx, store, owner, inp.draft_id)
        if save == "in_flight":
            raise error(ErrorCode.DRAFT_HELD, DraftDetails(inp.draft_id))
        if save == "unknown":
            raise error(ErrorCode.DRAFT_UNSETTLED, DraftDetails(inp.draft_id))
        if save is None and not repeat:  # not proposed: nothing to settle, nothing written (V9: "none" is unchanged)
            seen = store.view(owner, inp.draft_id)
            if isinstance(seen, View) and seen.owner.same(owner) and seen.state == "open":
                return DraftSettled(last_save="none", revision=seen.revision)
            # ended (a repeat of the call that ended it is the store's to answer) or never this caller's
        event, last = ("settled", "none") if save is None else dict(SETTLE_EVENTS)[save]
        call = Call(event, partial(_settled, last), plan_id=None, body=request_digest(inp))
        out = store.stage(owner, inp.draft_id, inp.request_id, call)
    except Unreadable:
        raise _unreadable(inp.draft_id) from None
    match out:
        case Answered(answer=answer):
            return DraftSettled.model_validate(answer)
        case Reused():
            raise error(ErrorCode.REQUEST_ID_REUSED)
        case Unknown():
            raise error(ErrorCode.DRAFT_UNKNOWN)
        case NotNow() | Stale() | Full() | StoppedWrite() | TooLarge():  # pragma: no cover (not a settle's outcome)
            raise error(ErrorCode.INTERNAL)


def _stage_queue(caller: Caller, inp: StageDraft) -> tuple[str, ...]:
    if inp.draft_id is None:  # a create adds to its owner's count
        kind, who = count_key(caller)
        return (creation_key(NAME, kind, who),)
    return (session_key(NAME, inp.draft_id),)


def _discard_queue(_caller: Caller, inp: DiscardDraft) -> tuple[str, ...]:
    return (session_key(NAME, inp.draft_id),)


STAGE: Final[Op[Any, Any]] = Op(
    kind="stage",
    name=STAGE_NAME,
    version=1,
    scope="ledger",
    summary=(
        "Add transaction changes to your draft in Finzytrack, or start one, in parts as large as you need. Each change "
        "is a step on chosen transactions (or all matching a filter); steps can be removed by id. The ledger is not "
        "changed: a draft is only kept on this computer until it is proposed or discarded."
    ),
    input=StageDraft,
    output=Staged,
    errors=(
        ErrorCode.DRAFT_UNKNOWN,
        ErrorCode.DRAFT_STALE,
        ErrorCode.DRAFT_PROPOSED,
        ErrorCode.DRAFTS_FULL,
        ErrorCode.DRAFT_TOO_LARGE,
        ErrorCode.DRAFT_UNREADABLE,
        ErrorCode.DRAFT_NEWER,
        ErrorCode.REQUEST_ID_REUSED,
    ),
    run=_stage,
    queues=_stage_queue,
    own_answers=True,
    use_for=("txn.draft_stage",),
)

GET: Final[Op[Any, Any]] = Op(
    kind="query",
    name=GET_NAME,
    version=1,
    scope="ledger",
    summary="Read your draft of transaction changes: its steps in order, a page at a time, and its revision.",
    input=GetDraft,
    output=DraftAnswer,
    errors=(
        ErrorCode.DRAFT_UNKNOWN,
        ErrorCode.DRAFT_UNREADABLE,
        ErrorCode.DRAFT_NEWER,
        ErrorCode.CURSOR_STALE,
        ErrorCode.CURSOR_MISMATCH,
    ),
    run=_get,
    use_for=("txn.draft_read",),
)

DISCARD: Final[Op[Any, Any]] = Op(
    kind="stage",
    name=DISCARD_NAME,
    version=1,
    scope="ledger",
    summary="Discard your draft of transaction changes and every step in it. The ledger is not changed.",
    input=DiscardDraft,
    output=DraftDiscarded,
    errors=(ErrorCode.DRAFT_UNKNOWN, ErrorCode.DRAFT_UNREADABLE, ErrorCode.DRAFT_HELD, ErrorCode.REQUEST_ID_REUSED),
    run=_discard,
    queues=_discard_queue,
    own_answers=True,
    use_for=("txn.draft_discard",),
    not_for=("change.undo",),
)


def _settle_queue(_caller: Caller, inp: SettleDraft) -> tuple[str, ...]:
    return (session_key(NAME, inp.draft_id),)


SETTLE: Final[Op[Any, Any]] = Op(
    kind="stage",
    name=SETTLE_NAME,
    version=1,
    scope="ledger",
    summary=(
        "Settle your proposed draft of transaction changes by what this run knows of its plan's save: saved, its "
        "steps leave; never saved, it takes changes again. The ledger is not changed."
    ),
    input=SettleDraft,
    output=DraftSettled,
    errors=(
        ErrorCode.DRAFT_UNKNOWN,
        ErrorCode.DRAFT_UNREADABLE,
        ErrorCode.DRAFT_HELD,
        ErrorCode.DRAFT_UNSETTLED,
        ErrorCode.REQUEST_ID_REUSED,
    ),
    run=_settle,
    agents=False,  # an AI app's draft is never proposed (its propose drops it)
    queues=_settle_queue,
    own_answers=True,
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (STAGE, GET, DISCARD, SETTLE)
"""The Transactions drafts operations (S1012)."""
