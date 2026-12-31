"""The Transactions proposes and the one-transaction read (A-transactions B.2.2 the rows `transactions.get`,
`.propose_changes`, `.propose_edit`, `.propose_delete`; TS6, S1013; ADR-0073 decisions 1 and 2: each an operation and,
from the same declaration, an MCP tool).

- **`transactions.propose_changes`** (propose): steps (`app.transactions.steps`), sent inline or staged in the
  caller's draft (`{draft_id, expected_revision}`), planned as **one** `txn.batch` plan and answered as a `Proposal`
  (`BatchProposal`); nothing is written (INV-13), only `changes.apply` naming the plan saves it. In order, on the one
  generation the call pins (`OpContext.read()`):
  1. **The draft** (when named), in the draft's turn of the app's queue map (so a stage of it waits; R2-T23: a caller
     that leaves does not stop it): read whole with the draft family's fold (`drafts.steps_of`: a damaged or newer
     draft is refused whole, `DRAFT_UNREADABLE`, `DRAFT_NEWER`), at `expected_revision` (else `DRAFT_STALE
     {revision}`); another caller's draft is `DRAFT_UNKNOWN`. **A proposed draft is final** (owner's policy A,
     2026-12-18): it is proposed again only when this run of the app proves its earlier plan was never saved (let
     go unconfirmed, or its save known not applied; the plan, held unclaimed, is let go now); a save running now is
     `DRAFT_HELD`, one known to have landed `DRAFT_SAVED`, anything else (an earlier run's plan, one the store's
     memory forgot, an outcome not known) `DRAFT_UNSETTLED` (`draft_operations.proposed_save`): never an inference
     from the store's bounded memory or the trail's retention.
  2. **The targets**, each `{id, content_hash}` with the `key_digest` the step was made on (R2-T1), found in the
     pinned generation (`listing.referenced`): none is `TARGET_CHANGED {targets}`; two written entries (two key
     digests or places) `TARGET_AMBIGUOUS {targets}`; a transaction no written entry stands for (a pad's) is
     `TARGET_NOT_EDITABLE {targets}`; a key digest that is not the step's `TARGET_CHANGED {targets}`. Nothing is
     planned then. The engine checks every target again on the same generation and is the authority (S0330's
     resolver, the plugin rule, the text); its refusals carry no target (`TargetsDetails` empty: a stated limit).
  3. **The fold** (`app.transactions.fold`): the steps in order into the engine's request, or its refusals.
  4. **The accounts** (INV-15): every account the request posts to is declared (`app.ops.declared`, the one check every
     propose calls), else `ACCOUNT_UNKNOWN {accounts}`.
  5. **The plan**: the engine's `txn.batch` preview of the request on that generation (an AI caller's takes the AI
     preview slot first, else `BUSY`; a publish in between is `WORKSPACE_NOT_READY`), with the reconciled-balance
     guard (S0239) and the summary and review reasons bound into its hash.
  6. **The draft after the plan**: the window's draft is `proposed` with the plan's id (B.2.3 "The lifetime rule"; the
     record names the revision read, so a stage between makes it `DRAFT_STALE` and the plan is never told: it
     expires unused); an AI app's draft is dropped (B.2.2 "Release": "an agent's draft is dropped at its propose's
     end"); a refused propose leaves either as it was, so the AI app can fix its draft.
  7. **The answer**: the `Proposal` (entries with a changed entry's `old`, the diff, the new errors, the broken
     reconciled balances, `review_reasons`), its `targets` (`app.transactions.moves`: the old → new map, exact or
     null), and the summary in Finzytrack's own words: "Change 2 transactions, delete 1 transaction and add 1
     transaction." plus, when a deleted transaction came from an import, "1 deleted transaction came from an import:
     importing that statement again may bring it back." (with the review reason `drops_import_key {count}`; S1011
     RT-2).
- **`transactions.propose_edit`** (propose; J-D9, for agents): one transaction's changes, the actions a step takes
  but a delete, a keep or an add, applied in order: a one-step `propose_changes`.
- **`transactions.propose_delete`** (propose; J-D9): the targets deleted: a one-step `propose_changes`.
- **`transactions.check_steps`** (query, POST, the window's only; S1074, BL-1178, the owner's OQ-1 "C"): the steps
  sent inline (the posting editor's: the hand steps on its row the window draws, then the new one) through steps 2 to
  5, **keeping no plan** (`WorkspaceContainer.check_plan`: the window's plan store holds at most four, and a kept check
  would push out the plan the user reviews). The answer is `{refused}`: the server's refusal of the steps' content
  (`CHECK_REFUSALS`: the fold's and the engine's `VALIDATION_FAILED`, with the issue's words; `IDENTITY_KEY`,
  `ACCOUNT_UNKNOWN`, `WRITE_REFUSED_UNINTENDED_CHANGE`, with the registry's), or null when the engine plans them (a
  fold that changes nothing too). Beancount's errors in the plan are not refusals (ADR-0067: the save's review lists
  them). Anything else (the row changed or gone, the engine busy or stopped, the workspace not ready) is answered as
  the error itself: the steps were not checked, and the window keeps the edit for the save to check. Its cost is a
  preview's (a stated limit: on a large ledger the editor says "Checking…" that long).
- **`transactions.get`** (query): one transaction as `transactions.list` answers a block (its postings with their
  as-written parts, R2-T2), with its own metadata and its `document*` keys, each as the mirror holds it (text; a
  number, a date or an amount as its text: the mirror keeps no type, ADR-0026's typed values and a document's present
  or missing state come with TS24, BL-1018); `TARGET_CHANGED {targets}` when no transaction answers the reference,
  `TARGET_AMBIGUOUS {targets}` when two written entries do.

**Stated limits.** A step on "all matching" transactions is refused until TS7 (`app.transactions.fold`). The
engine's target refusals name no target. A draft proposed before a restart (or whose plan the store's memory forgot)
is `DRAFT_UNSETTLED`: the user checks Activity and discards it and makes the changes again (the owner's accepted
cost of policy A; TS18's settle may refine it). The `review_reasons` are bound into the
plan's hash but not yet written in the change's trail record (BL-1016); the summary that says the same is.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Sequence
from decimal import Decimal
from typing import Annotated, Any, Final, Self, cast

from pydantic import BaseModel, Field, model_validator

from app.domain.errors import DomainError
from app.mirror.files import MirrorUnavailable
from app.mirror.listing import TransactionRow
from app.ops.context import OpContext, unavailable
from app.ops.declared import require_declared
from app.ops.fields import MAX_REASON, SessionId, Untrusted
from app.ops.guard import account_kinds, breaks_reconciled
from app.ops.op import Op
from app.ops.proposal import DropsImportKey, Proposal, ReviewReason, proposal_from
from app.platform.callers import Caller, is_ai_caller
from app.platform.engine import PreviewEntry
from app.platform.errors import DraftDetails, DraftStaleDetails, ErrorCode, TargetRef, TargetsDetails, error, spec_for
from app.platform.plans import Binding
from app.platform.sessions import Answered, SessionStore, Stale, Unknown, Unreadable, View
from app.platform.sessions import Step as Call
from app.transactions.draft_operations import proposed_save
from app.transactions.drafts import FAMILY, NAME, DraftDamaged, DraftNewer, steps_of
from app.transactions.fold import Folded, TargetKey, fold
from app.transactions.moves import TargetMove, moves
from app.transactions.operations import TransactionBlock, block
from app.transactions.steps import (
    MAX_INT,
    AppendText,
    HeldTarget,
    LinksEdit,
    MetaEdit,
    PostingAdd,
    PostingEdit,
    PostingRemove,
    ReplaceAccount,
    SetField,
    StepInput,
    TagsEdit,
)
from app.workspaces.queues import session_key

__all__ = ["OPERATIONS", "BatchProposal", "TransactionDetail", "describe"]

MUTATOR: Final = "txn.batch"
CHANGES: Final = "transactions.propose_changes"
EDIT: Final = "transactions.propose_edit"
DELETE: Final = "transactions.propose_delete"
GET: Final = "transactions.get"
CHECK: Final = "transactions.check_steps"
LOCATION: Final = frozenset({"filename", "lineno"})
"""Beancount's location keys, never the transaction's metadata to a reader (with every `__`-key Beancount adds)."""

# -- inputs and answers ------------------------------------------------------------------------------------------------


class ProposeChanges(BaseModel, frozen=True, extra="forbid"):
    """Steps sent inline, or the caller's staged draft at the revision it read (B.2.2)."""

    steps: list[StepInput] | None = Field(default=None, min_length=1)
    draft_id: SessionId | None = None
    expected_revision: int | None = Field(default=None, ge=1, le=MAX_INT)
    reason: str | None = Field(default=None, max_length=MAX_REASON)
    """Why, in the caller's words (an agent: the user's request); untrusted, never sent to the engine (S0238)."""

    @model_validator(mode="after")
    def _one_source(self) -> Self:
        if (self.steps is None) == (self.draft_id is None):
            msg = "send steps, or name a draft_id, not both"
            raise ValueError(msg)
        if (self.draft_id is None) != (self.expected_revision is None):
            msg = "a draft_id is proposed at its expected_revision"
            raise ValueError(msg)
        return self


EditAction = Annotated[
    SetField | AppendText | TagsEdit | LinksEdit | PostingEdit | PostingAdd | PostingRemove | ReplaceAccount | MetaEdit,
    Field(discriminator="kind"),
]
"""The actions of a step that change a transaction (the step model's own, `app.transactions.steps`; no copy)."""


class ProposeEdit(BaseModel, frozen=True, extra="forbid"):
    """One transaction, as the caller read it, and its changes in order."""

    target: HeldTarget
    actions: list[EditAction] = Field(min_length=1)
    reason: str | None = Field(default=None, max_length=MAX_REASON)


class ProposeDelete(BaseModel, frozen=True, extra="forbid"):
    """The transactions to delete, each as the caller read it."""

    targets: list[HeldTarget] = Field(min_length=1)
    reason: str | None = Field(default=None, max_length=MAX_REASON)


class BatchProposal(Proposal, frozen=True, extra="forbid"):
    """A `txn.batch` plan's answer: the `Proposal` and `targets`, where each transaction it names goes (null when the
    plan does not tell it exactly: `app.transactions.moves`)."""

    targets: list[TargetMove] | None


class CheckSteps(BaseModel, frozen=True, extra="forbid"):
    """The steps to check, in order (the posting editor's: its row's hand steps, then the new one)."""

    steps: list[StepInput] = Field(min_length=1)


class StepsRefusal(BaseModel, frozen=True):
    code: str = Field(description="The refusal's code (`VALIDATION_FAILED`, `IDENTITY_KEY`, ...).")
    message: str = Field(description="Finzytrack's words for it: the issue's, or the registry's.")


class StepsChecked(BaseModel, frozen=True):
    refused: StepsRefusal | None = Field(description="The server's refusal of the steps; null when it would plan them.")


class GetTransaction(BaseModel, frozen=True, extra="forbid"):
    id: str = Field(min_length=1)
    content_hash: str = Field(min_length=1)


class MetaItem(BaseModel, frozen=True, extra="forbid"):
    """A metadata key and its value as the mirror holds it, as text (`TRUE`/`FALSE`, `10.50 USD` for an amount)."""

    key: Untrusted
    value: Untrusted


class TransactionDetail(TransactionBlock, frozen=True):
    """One transaction as `transactions.list` answers it, with its metadata and its `document*` keys."""

    metadata: list[MetaItem]
    documents: list[MetaItem]


# -- the targets -------------------------------------------------------------------------------------------------------


def _place(row: TransactionRow) -> tuple[object, object]:
    meta = _meta(row)
    return meta.get("filename"), meta.get("lineno")


def _meta(row: TransactionRow) -> dict[str, Any]:
    if row.metadata_json is None:
        return {}
    value: object = json.loads(row.metadata_json.text, parse_float=Decimal)
    return value if isinstance(value, dict) else {}  # pyright: ignore[reportUnknownVariableType]


def _read(ctx: OpContext, refs: Sequence[TargetKey]) -> dict[TargetKey, tuple[TransactionRow, ...]]:
    got = ctx.read().reader.referenced(refs)
    if isinstance(got, MirrorUnavailable):
        raise unavailable(got)
    return got


def _one(rows: tuple[TransactionRow, ...]) -> TransactionRow | None:
    """The transaction a reference names, or None when two written entries answer it (a plugin's copies of one entry
    share its key digest and place, and are one)."""
    entries = {(r.key_digest, _place(r)) for r in rows}
    return rows[0] if len(entries) == 1 else None


def _refs(keys: Sequence[TargetKey]) -> TargetsDetails:
    return TargetsDetails(tuple(TargetRef(i, h) for i, h in keys))


def _found(ctx: OpContext, named: Sequence[tuple[TargetKey, str]]) -> dict[TargetKey, TransactionRow]:
    """Each named target's transaction in the pinned generation (the module's docstring, step 2), or the refusal."""
    got = _read(ctx, [k for k, _ in named])
    gone: list[TargetKey] = []
    twice: list[TargetKey] = []
    not_editable: list[TargetKey] = []
    out: dict[TargetKey, TransactionRow] = {}
    for key, base in named:
        rows = got.get(key, ())
        row = _one(rows) if rows else None
        if not rows:
            gone.append(key)
        elif row is None:
            twice.append(key)
        elif row.key_digest is None:
            not_editable.append(key)
        elif row.key_digest != base:
            gone.append(key)
        else:
            out[key] = row
    if twice:
        raise error(ErrorCode.TARGET_AMBIGUOUS, _refs(twice))
    if not_editable:
        raise error(ErrorCode.TARGET_NOT_EDITABLE, _refs(not_editable))
    if gone:
        raise error(ErrorCode.TARGET_CHANGED, _refs(gone))
    return out


def _named(steps: Sequence[tuple[str, StepInput]]) -> list[tuple[TargetKey, str]]:
    """Every target the steps name by hand, once, with the key digest it was first named at (the fold refuses two)."""
    seen: dict[TargetKey, str] = {}
    for _at, step in steps:
        scope = step.scope
        if scope is not None and scope.kind == "targets":
            for t in scope.targets:
                seen.setdefault((t.id, t.content_hash), t.key_digest)
    return list(seen.items())


# -- the plan ----------------------------------------------------------------------------------------------------------


def _count(n: int, noun: str = "transaction") -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def describe(folded: Folded, entries: Sequence[PreviewEntry] | None) -> str:
    """The summary (shared-layer §2.1: Finzytrack's own words, never ledger text), made from the entries the kept plan
    lists (S1013 round 1, V1): the transactions it changes are its `changed` entries, never the targets asked (a step
    may leave one as it is); when the plan lists none (an edit of only a cost, a price or metadata, S0268 policy 4), the
    targets the request edits, said as "up to". A delete always removes its target and an add always adds one."""
    parts: list[str] = []
    if entries is not None:
        changed = sum(1 for e in entries if e.change == "changed")
        if changed:
            parts.append(f"change {_count(changed)}")
    elif folded.edited:
        parts.append(f"change up to {_count(len(folded.edited))}")
    if folded.deleted:
        parts.append(f"delete {_count(len(folded.deleted))}")
    if folded.added:
        parts.append(f"add {_count(folded.added)}")
    if not parts:
        parts.append("change no transaction")  # the engine refuses a plan that changes nothing: never shown
    head = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
    text = head[0].upper() + head[1:] + "."
    n = folded.import_keys_deleted
    if n:
        which = "1 deleted transaction came" if n == 1 else f"{n} deleted transactions came"
        it = "it" if n == 1 else "them"
        text += f" {which} from an import: importing that statement again may bring {it} back."
    return text


def _folded(
    ctx: OpContext, steps: Sequence[tuple[str, StepInput]]
) -> tuple[Any, int, dict[TargetKey, TransactionRow], Folded]:
    """Steps 2 to 4 of the module's docstring: the pinned generation, its number, the targets' rows and the fold."""
    pinned = ctx.read()
    generation = pinned.number
    if generation is None:  # `pinned` names only a generation (`WorkspaceContainer.pinned`)
        raise error(ErrorCode.INTERNAL)
    rows = _found(ctx, _named(steps))
    folded = fold(steps, rows)
    require_declared(pinned.reader, folded.accounts)
    return pinned, generation, rows, folded


def _plan(ctx: OpContext, op: str, steps: Sequence[tuple[str, StepInput]], reason: str | None) -> BatchProposal:
    """Steps 2 to 5 and 7 of the module's docstring."""
    pinned, generation, rows, folded = _folded(ctx, steps)
    reasons: list[ReviewReason] = []
    if folded.import_keys_deleted:
        reasons.append(DropsImportKey(kind="drops_import_key", count=folded.import_keys_deleted))
    binding = Binding(
        op=f"{op}@1",
        proposer=ctx.caller,
        reason=reason,
        review_reasons=tuple((r.kind, r.count) for r in reasons),
    )
    reader = pinned.reader
    kept = ctx.ws.preview(
        generation,
        MUTATOR,
        folded.request,
        ai=is_ai_caller(ctx.caller),
        binding=binding,
        guard=lambda errors: breaks_reconciled(errors, reader.passed_assertions),  # the pinned generation's (S0239)
        kinds=lambda names: account_kinds(names, reader.account_kinds),  # the same generation's (S0256)
        summary=lambda entries: describe(folded, entries),  # from the kept plan's entries (round 1, V1)
    )
    if isinstance(kept, DomainError):
        raise kept
    answer = proposal_from(kept, describe(folded, kept.entries), reasons)
    return BatchProposal(**dict(answer), targets=moves(folded, rows, kept.entries))


# -- the operations ----------------------------------------------------------------------------------------------------


def _store(ctx: OpContext) -> SessionStore:
    store = ctx.ws.session_store(FAMILY)
    if store is None:  # pragma: no cover (a container made without the app's folder: a wiring bug)
        raise error(ErrorCode.INTERNAL)
    return store


def _draft_steps(view: View, log: Any) -> tuple[View, list[tuple[str, StepInput]]]:
    return view, [(f"/draft/{s.id}", s) for s in steps_of(log())]


def _from_draft(ctx: OpContext, inp: ProposeChanges, draft_id: str) -> BatchProposal:
    store = _store(ctx)
    owner = ctx.caller
    try:
        got = store.read_edits(owner, draft_id, _draft_steps)
    except Unreadable:
        raise error(ErrorCode.DRAFT_UNREADABLE, DraftDetails(draft_id)) from None
    except DraftNewer:
        raise error(ErrorCode.DRAFT_NEWER, DraftDetails(draft_id)) from None
    except DraftDamaged:
        raise error(ErrorCode.DRAFT_UNREADABLE, DraftDetails(draft_id)) from None
    if isinstance(got, Unknown):
        raise error(ErrorCode.DRAFT_UNKNOWN)
    view, steps = got[1]
    if view.revision != inp.expected_revision:
        raise error(ErrorCode.DRAFT_STALE, DraftStaleDetails(view.revision))
    match proposed_save(ctx, store, owner, draft_id):  # a proposed draft is final (owner's policy A, 2026-12-18)
        case "in_flight":
            raise error(ErrorCode.DRAFT_HELD, DraftDetails(draft_id))
        case "applied":
            raise error(ErrorCode.DRAFT_SAVED, DraftDetails(draft_id))
        case "unknown":
            raise error(ErrorCode.DRAFT_UNSETTLED, DraftDetails(draft_id))
        case "free" | None:
            pass
    if not steps:
        raise error(ErrorCode.NOTHING_TO_CHANGE)
    answer = _plan(ctx, CHANGES, steps, inp.reason)
    if not is_ai_caller(owner):
        call = Call("proposed", _revision, plan_id=answer.plan_id, body=f"propose:{answer.plan_id}")
    else:
        call = Call("discarded", _revision, body=f"propose:{answer.plan_id}")
    out = store.stage(owner, draft_id, str(uuid.uuid4()), call, view.revision)
    match out:
        case Answered():
            return answer
        case Stale(revision=revision):
            raise error(ErrorCode.DRAFT_STALE, DraftStaleDetails(revision))
        case Unknown():
            raise error(ErrorCode.DRAFT_UNKNOWN)
        case _:  # pragma: no cover (the draft's turn is held: no other outcome of an open draft's event)
            raise error(ErrorCode.INTERNAL)


def _revision(v: View) -> dict[str, Any]:
    return {"revision": v.revision}


def _propose_changes(ctx: OpContext, inp: ProposeChanges) -> BatchProposal:
    if inp.draft_id is not None:
        return _from_draft(ctx, inp, inp.draft_id)
    steps = inp.steps or []
    return _plan(ctx, CHANGES, [(f"/steps/{i}", s) for i, s in enumerate(steps)], inp.reason)


def _propose_edit(ctx: OpContext, inp: ProposeEdit) -> BatchProposal:
    scope = {"kind": "targets", "targets": [inp.target.model_dump()]}
    steps = [
        (f"/actions/{i}", StepInput.model_validate({"scope": scope, "action": a.model_dump(exclude_unset=True)}))
        for i, a in enumerate(inp.actions)
    ]
    return _plan(ctx, EDIT, steps, inp.reason)


def _propose_delete(ctx: OpContext, inp: ProposeDelete) -> BatchProposal:
    scope = {"kind": "targets", "targets": [t.model_dump() for t in inp.targets]}
    step = StepInput.model_validate({"scope": scope, "action": {"kind": "delete"}})
    return _plan(ctx, DELETE, [("", step)], inp.reason)


CHECK_REFUSALS: Final = frozenset(
    {
        ErrorCode.VALIDATION_FAILED,
        ErrorCode.IDENTITY_KEY,
        ErrorCode.ACCOUNT_UNKNOWN,
        ErrorCode.WRITE_REFUSED_UNINTENDED_CHANGE,
    }
)
"""The codes that refuse the steps' content (the module's docstring, `transactions.check_steps`)."""


def _words(e: DomainError) -> str:
    if e.code == ErrorCode.VALIDATION_FAILED and e.issues:
        text = e.issues[0].message
    else:
        spec = spec_for(e.code)
        text = spec.message if spec is not None else e.code
    return text[:1].upper() + text[1:]


def _check(ctx: OpContext, inp: CheckSteps) -> StepsChecked:
    steps = [(f"/steps/{i}", s) for i, s in enumerate(inp.steps)]
    try:
        _pinned, generation, _rows, folded = _folded(ctx, steps)
        refused = ctx.ws.check_plan(generation, MUTATOR, folded.request)
    except DomainError as e:
        refused = e
    if refused is None or refused.code == ErrorCode.NOTHING_TO_CHANGE:
        return StepsChecked(refused=None)
    if refused.code in CHECK_REFUSALS:
        return StepsChecked(refused=StepsRefusal(code=refused.code, message=_words(refused)))
    raise refused


def _text(value: object) -> str:
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, list):
        parts = cast("list[object]", value)
        if len(parts) == 2:  # an amount: `["1.25", "USD"]`
            return f"{parts[0]} {parts[1]}"
    return value if isinstance(value, str) else json.dumps(value, default=str)


def _get(ctx: OpContext, inp: GetTransaction) -> TransactionDetail:
    key = (inp.id, inp.content_hash)
    rows = _read(ctx, [key]).get(key, ())
    if not rows:
        raise error(ErrorCode.TARGET_CHANGED, _refs([key]))
    row = _one(rows)
    if row is None:
        raise error(ErrorCode.TARGET_AMBIGUOUS, _refs([key]))
    items = [(k, v) for k, v in _meta(row).items() if k not in LOCATION and not k.startswith("__")]
    return TransactionDetail(
        **dict(block(row)),
        metadata=[MetaItem(key=k, value=_text(v)) for k, v in items if not k.startswith("document")],
        documents=[MetaItem(key=k, value=_text(v)) for k, v in items if k.startswith("document")],
    )


def _draft_queue(_caller: Caller, inp: ProposeChanges) -> tuple[str, ...]:
    return () if inp.draft_id is None else (session_key(NAME, inp.draft_id),)


PROPOSE_ERRORS: Final = (
    ErrorCode.TARGET_CHANGED,
    ErrorCode.TARGET_AMBIGUOUS,
    ErrorCode.TARGET_NOT_EDITABLE,
    ErrorCode.IDENTITY_KEY,
    ErrorCode.NOTHING_TO_CHANGE,
    ErrorCode.ACCOUNT_UNKNOWN,
    ErrorCode.WORKSPACE_NOT_READY,
    ErrorCode.WRITES_PAUSED,
    ErrorCode.LEDGER_CHANGING,
    ErrorCode.WRITE_REFUSED_UNINTENDED_CHANGE,
    ErrorCode.WRITE_REFUSED_CHECK_FAILED,
    ErrorCode.ENCRYPTED_FILE_NOT_EDITABLE,
    ErrorCode.LEDGER_FILE_TOO_LARGE,
    ErrorCode.CHANGE_TOO_LARGE,
    ErrorCode.ENGINE_QUEUE_FULL,
    ErrorCode.ENGINE_STOPPED,
    ErrorCode.ENGINE_UNAVAILABLE,
    ErrorCode.JOB_CANCELLED,
    ErrorCode.BUSY,
)
"""What a `txn.batch` propose may answer besides `VALIDATION_FAILED` (as `transactions.add`'s, and the targets')."""

DRAFT_ERRORS: Final = (
    ErrorCode.TARGET_CHANGED,
    ErrorCode.TARGET_AMBIGUOUS,
    ErrorCode.TARGET_NOT_EDITABLE,
    ErrorCode.IDENTITY_KEY,
    ErrorCode.NOTHING_TO_CHANGE,
    ErrorCode.ACCOUNT_UNKNOWN,
    ErrorCode.WORKSPACE_NOT_READY,
    ErrorCode.WRITES_PAUSED,
    ErrorCode.LEDGER_CHANGING,
    ErrorCode.WRITE_REFUSED_UNINTENDED_CHANGE,
    ErrorCode.WRITE_REFUSED_CHECK_FAILED,
    ErrorCode.ENCRYPTED_FILE_NOT_EDITABLE,
    ErrorCode.LEDGER_FILE_TOO_LARGE,
    ErrorCode.CHANGE_TOO_LARGE,
    ErrorCode.ENGINE_QUEUE_FULL,
    ErrorCode.ENGINE_STOPPED,
    ErrorCode.ENGINE_UNAVAILABLE,
    ErrorCode.JOB_CANCELLED,
    ErrorCode.BUSY,
    ErrorCode.DRAFT_UNKNOWN,
    ErrorCode.DRAFT_STALE,
    ErrorCode.DRAFT_UNREADABLE,
    ErrorCode.DRAFT_NEWER,
    ErrorCode.DRAFT_HELD,
    ErrorCode.DRAFT_SAVED,
    ErrorCode.DRAFT_UNSETTLED,
)
"""`PROPOSE_ERRORS` and the draft's (written out: a module's constant is a literal, INV-11's scan)."""

PROPOSE_CHANGES: Final[Op[Any, Any]] = Op(
    name=CHANGES,
    version=1,
    kind="propose",
    scope="ledger",
    summary=(
        "Propose changes to many transactions as one change: edits, deletes and new transactions, sent as steps or "
        "named by your staged draft. Nothing is written: the answer is a plan with its diff, net effect and any new "
        "ledger errors. changes_apply applies it by naming plan_id and preview_hash."
    ),
    input=ProposeChanges,
    output=BatchProposal,
    errors=DRAFT_ERRORS,
    run=_propose_changes,
    queues=_draft_queue,
    use_for=("txn.change_many",),
)

PROPOSE_EDIT: Final[Op[Any, Any]] = Op(
    name=EDIT,
    version=1,
    kind="propose",
    scope="ledger",
    summary=(
        "Propose changing one existing transaction: its date, flag, payee, narration, tags, links, metadata or "
        "postings, as you read it with transactions_list or transactions_get. Nothing is written: the answer is a "
        "plan with its diff; changes_apply applies it by naming plan_id and preview_hash."
    ),
    input=ProposeEdit,
    output=BatchProposal,
    errors=PROPOSE_ERRORS,
    run=_propose_edit,
    use_for=("txn.change",),
    not_for=("txn.add",),
)

PROPOSE_DELETE: Final[Op[Any, Any]] = Op(
    name=DELETE,
    version=1,
    kind="propose",
    scope="ledger",
    summary=(
        "Propose deleting existing transactions, each as you read it. Nothing is written: the answer is a plan with "
        "its diff; changes_apply applies it by naming plan_id and preview_hash, and the change can be undone."
    ),
    input=ProposeDelete,
    output=BatchProposal,
    errors=PROPOSE_ERRORS,
    run=_propose_delete,
    use_for=("txn.delete",),
    not_for=("change.undo",),
)

GET_ONE: Final[Op[Any, Any]] = Op(
    name=GET,
    version=1,
    kind="query",
    scope="ledger",
    summary=(
        "Read one transaction by its id and content_hash (from transactions_list): its postings as written, its "
        "metadata and its documents, and its key_digest, which a change of it names."
    ),
    input=GetTransaction,
    output=TransactionDetail,
    errors=(ErrorCode.TARGET_CHANGED, ErrorCode.TARGET_AMBIGUOUS),
    run=_get,
    use_for=("txn.read",),
)

CHECK_STEPS: Final[Op[Any, Any]] = Op(
    name=CHECK,
    version=1,
    kind="query",
    scope="ledger",
    summary=(
        "Check steps as a propose would plan them, keeping no plan: the server's refusal of their content, or none "
        "(the window's posting editor, on Enter)."
    ),
    input=CheckSteps,
    output=StepsChecked,
    errors=(
        ErrorCode.TARGET_CHANGED,
        ErrorCode.TARGET_AMBIGUOUS,
        ErrorCode.TARGET_NOT_EDITABLE,
        ErrorCode.WORKSPACE_NOT_READY,
        ErrorCode.WRITES_PAUSED,
        ErrorCode.LEDGER_CHANGING,
        ErrorCode.WRITE_REFUSED_CHECK_FAILED,
        ErrorCode.ENCRYPTED_FILE_NOT_EDITABLE,
        ErrorCode.LEDGER_FILE_TOO_LARGE,
        ErrorCode.CHANGE_TOO_LARGE,
        ErrorCode.ENGINE_QUEUE_FULL,
        ErrorCode.ENGINE_STOPPED,
        ErrorCode.ENGINE_UNAVAILABLE,
        ErrorCode.JOB_CANCELLED,
        ErrorCode.BUSY,
    ),
    run=_check,
    agents=False,  # the window's posting editor only; an AI app proposes and reads the proposal
    transport="post",
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (GET_ONE, PROPOSE_CHANGES, PROPOSE_EDIT, PROPOSE_DELETE, CHECK_STEPS)
"""The Transactions proposes, the one-transaction read (S1013) and the window's step check (S1074)."""
