"""The Transactions proposes and the one-transaction read (A-transactions B.2.2 the rows `transactions.get`,
`.propose_changes`, `.propose_edit`, `.propose_delete`; TS6, S1013; ADR-0073 decisions 1 and 2: each an operation and,
from the same declaration, an MCP tool).

- **`transactions.propose_changes`** (propose): steps (`app.transactions.steps`), sent inline or staged in the
  caller's draft (`{draft_id, expected_revision}`), planned as **one** plan (`txn.batch`'s, or `txn.add`'s for a
  single new transaction, step 5) and answered as a `Proposal` (`BatchProposal`); nothing is written (INV-13), only
  `changes.apply` naming the plan saves it. In order, on the one generation the call pins (`OpContext.read()`):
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
  5. **The plan**: the engine's preview of the request on that generation, by `txn.batch`, or by the promoted
     `txn.add` when the request is exactly one new transaction `txn.add` takes (S1073, the owner's Q1 of 2026-12-30;
     `app.transactions.single_add`: the same builder, so the same bytes; the draft's proposed state and the settle
     cover its plan by id as any other). An AI caller's takes the AI preview slot first, else `BUSY`; a publish in
     between is `WORKSPACE_NOT_READY`; the reconciled-balance guard (S0239) runs, and the summary and review reasons
     are bound into its hash.
     **The transaction the engine refuses is named** (S1074 fix rounds 2 and 3; the owner's "2", 2026-12-31 and
     2027-01-01: the refusals live on the server, and the save names the transaction, not the line): the engine tells
     its refusal of a request's text (`VALIDATION_FAILED` with no place) for the whole request, so the propose looks
     for the one transaction whose final state, every step on it folded, the engine refuses alone (`_refused_target`):
     a halving over the targets in the order first named, each half's final states asked with
     `WorkspaceContainer.check_plan` (a preview that keeps no plan; an AI caller's takes the AI slot as its preview
     does, each check in turn), then that transaction alone. Found, the answer is `TRANSACTION_NOT_READ
     {transaction}` (its reference, date, payee and narration, as the mirror holds them), with the reason the engine
     states for that transaction alone as one issue (S1079, BL-1195: a negative price, units left out under a total
     price or a cost, zero units under a total; none for the generic read-back, whose words are the registry's
     message); a refusal no single
     transaction reproduces, or any answer but a plan or `VALIDATION_FAILED` during the search (an engine error, a busy
     slot), keeps the generic refusal with no place. Cost: about log2(targets) + 2 previews, on a refused propose
     only.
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
from app.platform.engine_jobs.preview import STATED_TEXTS
from app.platform.errors import (
    DraftDetails,
    DraftStaleDetails,
    ErrorCode,
    TargetRef,
    TargetsDetails,
    TransactionDetails,
    error,
)
from app.platform.plans import Binding
from app.platform.sessions import Answered, SessionStore, Stale, Unknown, Unreadable, View
from app.platform.sessions import Step as Call
from app.transactions.draft_operations import proposed_save
from app.transactions.drafts import FAMILY, NAME, DraftDamaged, DraftNewer, steps_of
from app.transactions.fold import Folded, TargetKey, fold
from app.transactions.moves import TargetMove, moves
from app.transactions.operations import TransactionBlock, block
from app.transactions.single_add import as_add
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
    TargetsScope,
)
from app.workspaces.queues import session_key

__all__ = ["OPERATIONS", "BatchProposal", "TransactionDetail", "describe"]

MUTATOR: Final = "txn.batch"
ADD_MUTATOR: Final = "txn.add"
"""S1073 (`app.transactions.single_add`): the writer of a request that is exactly one new transaction it takes."""
CHANGES: Final = "transactions.propose_changes"
EDIT: Final = "transactions.propose_edit"
DELETE: Final = "transactions.propose_delete"
GET: Final = "transactions.get"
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


class _NoPlace(Exception):
    """The search met an answer that is neither a plan nor the engine's refusal of the text: it names nothing."""


def _refused_alone(
    ctx: OpContext, generation: int, steps: Sequence[tuple[str, StepInput]], rows: dict[TargetKey, TransactionRow]
) -> DomainError | None:
    """The engine's refusal of the text of these steps' transactions in their final state (`VALIDATION_FAILED`), or
    None when it plans them. A fold that changes nothing is not the refusal sought; any other answer stops the search
    (`_NoPlace`)."""
    try:
        request = fold(steps, rows).request
    except DomainError as e:
        if e.code == ErrorCode.NOTHING_TO_CHANGE:
            return None
        raise _NoPlace from None
    refused = ctx.ws.check_plan(generation, MUTATOR, request, ai=is_ai_caller(ctx.caller))
    if refused is None:
        return None
    if refused.code == ErrorCode.VALIDATION_FAILED:
        return refused
    raise _NoPlace


def _keys_of(step: StepInput) -> list[TargetKey]:
    scope = step.scope
    if scope is None or scope.kind != "targets":
        return []
    return [(t.id, t.content_hash) for t in scope.targets]


def _on(steps: Sequence[tuple[str, StepInput]], keys: set[TargetKey]) -> list[tuple[str, StepInput]]:
    """Every step on `keys`, each narrowed to them: those transactions in their final state, nothing else."""
    out: list[tuple[str, StepInput]] = []
    for at, step in steps:
        scope = step.scope
        if scope is None or scope.kind != "targets":
            continue
        named = [t for t in scope.targets if (t.id, t.content_hash) in keys]
        if named:
            out.append((at, step.model_copy(update={"scope": TargetsScope(kind="targets", targets=named)})))
    return out


def _refused_target(
    ctx: OpContext, generation: int, steps: Sequence[tuple[str, StepInput]], rows: dict[TargetKey, TransactionRow]
) -> tuple[TargetKey, DomainError] | None:
    """The one transaction whose final state the engine refuses alone (the module's docstring, step 5), with the
    engine's refusal of it alone, or None."""
    order = list(dict.fromkeys(k for _at, step in steps for k in _keys_of(step)))
    try:
        if not order or _refused_alone(ctx, generation, _on(steps, set(order)), rows) is None:
            return None
        low, high = 1, len(order)  # the shortest prefix of the transactions the engine refuses
        while low < high:
            mid = (low + high) // 2
            if _refused_alone(ctx, generation, _on(steps, set(order[:mid])), rows) is not None:
                high = mid
            else:
                low = mid + 1
        found = order[low - 1]
        # alone too: a refusal that needs two transactions together names neither
        alone = _refused_alone(ctx, generation, _on(steps, {found}), rows)
    except _NoPlace:
        return None
    return None if alone is None else (found, alone)


def _placed(
    ctx: OpContext,
    generation: int,
    steps: Sequence[tuple[str, StepInput]],
    rows: dict[TargetKey, TransactionRow],
    refused: DomainError,
) -> DomainError:
    """The plan's refusal, as `TRANSACTION_NOT_READ` naming the transaction (by its reference, and its date, payee and
    narration as the steps leave them) when the engine refused the text with no place and one transaction alone
    reproduces it; else as it is. The named transaction keeps the reason the engine states for it alone (S1079,
    BL-1195: its issue in `STATED_TEXTS`' words), never the whole request's, which may be another transaction's."""
    if refused.code != ErrorCode.VALIDATION_FAILED or any(i.path for i in refused.issues):
        return refused
    found = _refused_target(ctx, generation, steps, rows)
    if found is None:
        return refused
    key, alone = found
    date, payee, narration = _final_names(steps, rows, key)
    return error(
        ErrorCode.TRANSACTION_NOT_READ,
        TransactionDetails(target=TargetRef(*key), date=date, payee=payee, narration=narration),
        tuple(i for i in alone.issues if not i.path and i.message in STATED_TEXTS),
    )


def _final_names(
    steps: Sequence[tuple[str, StepInput]], rows: dict[TargetKey, TransactionRow], key: TargetKey
) -> tuple[str, str | None, str]:
    """The transaction's date, payee and narration as the steps leave them (S1074 fix round 4, RT4-1: as the grid
    draws it, so the words point at the row the user sees): the fold's edit of it over the mirror's row."""
    row = rows[key]
    names: dict[str, Any] = {
        "date": row.date,
        "payee": None if row.payee is None else row.payee.text,
        "narration": row.narration.text,
    }
    try:
        edits = fold(_on(steps, {key}), rows).request.get("edits", ())
    except DomainError:
        edits = ()
    for edit in edits:
        names |= {k: edit[k] for k in ("date", "payee", "narration") if k in edit}
    return str(names["date"]), names["payee"], str(names["narration"])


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
    single = as_add(folded.request)  # S1073: one new transaction txn.add takes is planned with it (`single_add`)
    kept = ctx.ws.preview(
        generation,
        MUTATOR if single is None else ADD_MUTATOR,
        folded.request if single is None else single,
        ai=is_ai_caller(ctx.caller),
        binding=binding,
        guard=lambda errors: breaks_reconciled(errors, reader.passed_assertions),  # the pinned generation's (S0239)
        kinds=lambda names: account_kinds(names, reader.account_kinds),  # the same generation's (S0256)
        summary=lambda entries: describe(folded, entries),  # from the kept plan's entries (round 1, V1)
    )
    if isinstance(kept, DomainError):
        raise _placed(ctx, generation, steps, rows, kept)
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
    ErrorCode.TRANSACTION_NOT_READ,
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
    ErrorCode.TRANSACTION_NOT_READ,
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

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (GET_ONE, PROPOSE_CHANGES, PROPOSE_EDIT, PROPOSE_DELETE)
"""The Transactions proposes and the one-transaction read (S1013)."""
