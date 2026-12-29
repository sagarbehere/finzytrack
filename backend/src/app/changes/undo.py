"""`changes.propose_undo`, the undo's plan (S0267, S-W2 part W2c, BL-0452; `design/specs/shared-layer.md` §3.3;
`design/specs/verticals/S-U2-changes-activity.md` B.2 item 7; ADR-0073, ADR-0074, ADR-0014; INV-13, INV-22).

It plans undoing one change Finzytrack saved and answers an `UndoProposal`; it writes nothing (INV-13): the plan is
kept in the bounded `PlanStore`, and only `changes.apply` naming it may save it, which records the change it undoes
(`undoes`, from the plan's binding; S0276, W2d, BL-0453), so W2a's rule reads that change undone and the undo is never
undone. `data.undo` is promoted since S0281 (W2e, ADR-0014): its plans are confirmed on real ledgers. One change at a
time, and an undo is never undone (owner, 2026-12-07: "Undo once, no redo (Recommended)"). In order, on the
generation the call pinned:

1. **One read of the trail** (`WorkspaceContainer.undo_scan`; BL-0464's rule: the status and the refusal come from
   the same read): every change with its status by the list's rule, and the recorded files with their splices of the
   change and of the later changes naming its files. It fails closed as the list does: `TRAIL_UNREADABLE` (a read that
   may pass), `TRAIL_RECORDS_DAMAGED` (a damaged record refuses until it is set aside; policy 2 (a)).
2. **Refusals before planning**, each before the engine is called:
   - the change not in the scan: its status by `changes.get`'s rule (`WorkspaceContainer.change`): no record of it
     (never there, another workspace's, trimmed: policy 3 (a)) is `CHANGE_NOT_FOUND`; one this session ended before
     its record is `CHANGE_NOT_APPLIED`; queued, pending or unknown (its records set aside) is `CHANGE_NOT_SETTLED`;
   - W2a's `undo_refused` for it (`app.changes.undone`): `not_applied` → `CHANGE_NOT_APPLIED`; `not_settled` and
     `cannot_tell` (an undo of it cut off) → `CHANGE_NOT_SETTLED {change_id}`; `newer` → `CHANGE_RECORDED_BY_NEWER`;
     `newer_after` (a record by a newer Finzytrack after it; policy 4's own reason, S0300, BL-0465) →
     `CHANGE_FOLLOWED_BY_NEWER`; `an_undo` → `CHANGE_IS_AN_UNDO`; `undone` → `CHANGE_ALREADY_UNDONE {undone_by}`;
   - **T9** (S0276; owner, 2026-12-09, policy 1 (a): "Refuse any undo for the few seconds another save is
     starting."): a save of the workspace queued, or started with no pending record, when the scan began
     (`UndoScan.unrecorded`): `CHANGE_NOT_SETTLED {change_id}` naming that save. The trail's scan cannot see it, and it
     may be an undo of this change; after W2a's refusals, which the records already prove whatever that save is (a
     second undo of an undone change is refused by the save's own check, policy 2 (a));
   - a later change naming one of its files whose outcome is not known (policy 1 (a), owner, 2026-12-08: "Refuse,
     try later (Cheapest, Recommended)"): `CHANGE_NOT_SETTLED {change_id}` naming that change
     (`app.changes.undo_request`).
3. **The plan**: the engine's preview of `data.undo` with the request `app.changes.undo_request` builds (the later
   changes in the trail's order, adjacent cancelling pairs left out file by file), on the pinned generation; an
   agent's or the assistant's propose takes the one AI preview slot first, else `BUSY` (as `transactions.add`). The
   engine's refusals are the preview job's (`app.platform.engine_jobs.preview.refusal_of`): `CHANGE_TOUCHED_LATER
   {later}`, `CHANGE_CHANGED_OUTSIDE {path}`, `UNDO_ORDER_UNKNOWN {path}`, `bad_request` → `INTERNAL`. A `later`
   naming a change the request did not send is an engine answer that does not hold together: `INTERNAL` (round 1),
   checked first. **Policy 6 (a)** (owner, 2026-12-08: "Honest refusal now (Cheapest, Recommended)"): when a change
   the engine names (so one the request sent, an applied change of the scan) cannot itself be undone (its
   `undo_refused` is set), the answer is `CHANGE_TOUCHED_LATER_UNDONE {later}` ("… and was undone since. Undo this
   change by hand."), so "undo it first" never names a change that cannot be undone (BL-0467's dead end). "Undo it
   first." stays singular when it names several changes: a registry text is one fixed string per code (the owner's
   text, S-U2 Part A).
4. **The answer**: the `Proposal` fields (`app.ops.proposal.proposal_from`; the summary is Finzytrack's own words,
   "Undo 1 change.", no record text) and `undoing`, the change it undoes: its id, when it was saved, who proposed and
   applied it, and its summary (a record's text: untrusted). The plan's `Binding` holds `undoes` and those facts, so
   the preview hash binds them: a hash computed for another change's facts is `PREVIEW_STALE` at the apply.
   `entries` is the engine's list with each entry's `change` (protocol v6, S0268; BL-0474): the transaction the undo
   takes out is `removed` (as the ledger booked it), the one it puts back `added`; the undo of an edit is one of
   each, never `changed` (owner, 2026-12-08: "Removed + Added rows (Cheapest, Recommended)"). Null when the engine
   lists none (an entry that is not a transaction, BL-0475; a list the change's record could not hold).

**Stated limits.** The scan reads the whole trail once per propose (about 1.3 s at 103 MB of records, S0240's
measure), without the trail's lock, as the list. A later save between the scan and the preview moves the published
generation (`WORKSPACE_NOT_READY`, try again) or breaks the chain (`CHANGE_CHANGED_OUTSIDE`); never a plan on bytes the
records do not explain. A path is compared as each record names it: a later record naming the same file in another
spelling breaks the chain (refused as an outside edit; safe). A change whose records were set aside answers
`CHANGE_NOT_SETTLED`, which no wait settles (undo it by hand). Partial-line splices make a wrong diff until BL-0401's
backend half (policy 7 (b)); no writer makes one before M4.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Final

from pydantic import BaseModel, Field

from app.changes.party import Party, party_of
from app.changes.undo_request import Record, Unsettled, undo_request
from app.changes.undone import Refused, Undone, undone_of
from app.domain.errors import DomainError
from app.ops.context import OpContext
from app.ops.fields import MAX_REASON, Untrusted
from app.ops.guard import account_kinds, breaks_reconciled
from app.ops.op import Op
from app.ops.proposal import Proposal, proposal_from
from app.platform.callers import is_ai_caller
from app.platform.errors import (
    ChangeAlreadyUndoneDetails,
    ChangeNotSettledDetails,
    ChangeTouchedLaterDetails,
    ErrorCode,
    error,
)
from app.platform.plans import Binding, UndoneFacts
from app.platform.trail import CHANGE_ID_PATTERN, Newer

__all__ = ["MUTATOR", "NAME", "PROPOSE_UNDO", "SUMMARY", "ProposeUndo", "UndoProposal", "Undoing"]

NAME: Final = "changes.propose_undo"
VERSION: Final = 1
MUTATOR: Final = "data.undo"
SUMMARY: Final = "Undo 1 change."
"""The undo's summary, in Finzytrack's own words: no record text (a record is a file another program could write)."""


class ProposeUndo(BaseModel, frozen=True, extra="forbid"):
    """The change to undo, by the id `changes.apply` answered, and why (the caller's words, untrusted: bound into the
    plan's hash and kept in the activity trail, never sent to the engine)."""

    change_id: str = Field(pattern=CHANGE_ID_PATTERN)
    reason: str | None = Field(default=None, max_length=MAX_REASON)


class Undoing(BaseModel, frozen=True, extra="forbid"):
    """The change the plan undoes: its id, when it was saved, who proposed and applied it, and its summary as its
    record holds it (untrusted)."""

    change_id: str
    at: datetime
    proposer: Party
    applier: Party
    summary: Untrusted


class UndoProposal(Proposal, frozen=True, extra="forbid"):
    """A kept undo plan (`app.ops.proposal.Proposal`) and the change it undoes."""

    undoing: Undoing


def _refusal(change_id: str, undone: Undone) -> DomainError | None:
    """W2a's `undo_refused` as its code (the module's docstring, step 2)."""
    why: Refused | None = undone.refused
    match why:
        case None:
            return None
        case "not_applied":
            return error(ErrorCode.CHANGE_NOT_APPLIED)
        case "not_settled" | "cannot_tell":
            return error(ErrorCode.CHANGE_NOT_SETTLED, ChangeNotSettledDetails(change_id))
        case "newer":
            return error(ErrorCode.CHANGE_RECORDED_BY_NEWER)
        case "newer_after":
            return error(ErrorCode.CHANGE_FOLLOWED_BY_NEWER)
        case "an_undo":
            return error(ErrorCode.CHANGE_IS_AN_UNDO)
        case "undone":
            if undone.by is None:  # pragma: no cover (the rule: an undone change names its undo)
                return error(ErrorCode.INTERNAL)
            return error(ErrorCode.CHANGE_ALREADY_UNDONE, ChangeAlreadyUndoneDetails(undone.by))


def _not_in_scan(ctx: OpContext, change_id: str) -> DomainError:
    """A change the scan does not list: its status by `changes.get`'s rule (the module's docstring, step 2)."""
    known = ctx.ws.change(change_id)
    if isinstance(known, DomainError):
        return known  # CHANGE_NOT_FOUND: no record (a trimmed change included, policy 3)
    if known.status == "not_applied":
        return error(ErrorCode.CHANGE_NOT_APPLIED)
    return error(ErrorCode.CHANGE_NOT_SETTLED, ChangeNotSettledDetails(change_id))


def _dead_end(e: DomainError, undone: dict[str, Undone], sent: frozenset[str]) -> DomainError:
    """Policy 6 (a): `CHANGE_TOUCHED_LATER` naming a change that cannot be undone is the honest refusal. The engine
    names only changes the request sent (`sent`); any other id is an answer that does not hold together, `INTERNAL`
    (S0267 round 1, the verifier's question (a); INV-22)."""
    details = e.details
    if e.code != ErrorCode.CHANGE_TOUCHED_LATER or not isinstance(details, ChangeTouchedLaterDetails):
        return e
    if not sent.issuperset(details.later):
        return error(ErrorCode.INTERNAL)
    if all(i in undone and undone[i].refused is None for i in details.later):
        return e
    return error(ErrorCode.CHANGE_TOUCHED_LATER_UNDONE, ChangeTouchedLaterDetails(details.later))


def _propose_undo(ctx: OpContext, inp: ProposeUndo) -> UndoProposal:
    pinned = ctx.read()
    generation = pinned.number
    if generation is None:  # `pinned` names only a generation (`WorkspaceContainer.pinned`)
        raise error(ErrorCode.INTERNAL)
    scan = ctx.ws.undo_scan(inp.change_id)
    if isinstance(scan, DomainError):
        raise scan
    order = sorted(scan.listed, key=lambda c: (c.seq, c.change_id))  # the trail's order, never the clock
    at = next((i for i, c in enumerate(order) if c.change_id == inp.change_id), None)
    if at is None:
        raise _not_in_scan(ctx, inp.change_id)
    undone = undone_of(order)
    refused = _refusal(inp.change_id, undone[inp.change_id])
    if refused is not None:
        raise refused
    if scan.unrecorded is not None:  # T9 (S0276): a save the scan cannot see may be an undo of it
        raise error(ErrorCode.CHANGE_NOT_SETTLED, ChangeNotSettledDetails(scan.unrecorded))
    target = order[at]
    summary = target.summary
    files = scan.files.get(inp.change_id, ())
    if isinstance(summary, Newer) or not files or frozenset(f.path for f in files) != scan.paths:
        # W2a refuses a newer record; a record that named other files at the first read cannot be (records are
        # written once): a read that may pass (fail closed, INV-22)
        raise error(ErrorCode.TRAIL_UNREADABLE)
    later: list[Record] = []
    for c in order[at + 1 :]:
        if isinstance(c.summary, Newer):
            if c.status != "not_applied":  # pragma: no cover (W2a answers `cannot_tell` for the change first)
                raise error(ErrorCode.CHANGE_NOT_SETTLED, ChangeNotSettledDetails(c.change_id))
            continue
        later.append(Record(c.change_id, c.status, c.summary.undoes, scan.files.get(c.change_id, ())))
    request = undo_request(Record(target.change_id, target.status, summary.undoes, files), later)
    if isinstance(request, Unsettled):
        raise error(ErrorCode.CHANGE_NOT_SETTLED, ChangeNotSettledDetails(request.change_id))
    facts = UndoneFacts(target.change_id, summary.at, summary.proposer, summary.applier, summary.summary)
    binding = Binding(
        op=f"{NAME}@{VERSION}",
        proposer=ctx.caller,
        reason=inp.reason,
        summary=SUMMARY,
        undoes=(target.change_id,),
        undoing=facts,
    )
    reader = pinned.reader
    kept = ctx.ws.preview(
        generation,
        MUTATOR,
        request.engine(),
        ai=is_ai_caller(ctx.caller),
        binding=binding,
        guard=lambda errors: breaks_reconciled(errors, reader.passed_assertions),  # the pinned generation's (S0239)
        kinds=lambda names: account_kinds(names, reader.account_kinds),  # the same generation's (S0256)
    )
    if isinstance(kept, DomainError):
        raise _dead_end(kept, undone, frozenset(r.change_id for r in request.later))
    if any(e.change == "changed" for e in kept.entries or ()):  # an undo lists removed and added rows only (S0268)
        msg = "an undo's plan lists a changed entry"
        raise ValueError(msg)  # a bug of ours: INTERNAL (S1013: the check moved here from proposal_from)
    proposal = proposal_from(kept, SUMMARY)
    undoing = Undoing(
        change_id=facts.change_id,
        at=facts.at,
        proposer=party_of(facts.proposer),
        applier=party_of(facts.applier),
        summary=facts.summary,
    )
    return UndoProposal(**dict(proposal), undoing=undoing)


PROPOSE_UNDO: Final[Op[Any, Any]] = Op(
    name=NAME,
    version=VERSION,
    kind="propose",
    scope="ledger",
    summary=(
        "Propose undoing one change Finzytrack saved. Nothing is written: the answer is a plan with its diff and net "
        "effect. changes_apply applies it by naming plan_id and preview_hash."
    ),
    input=ProposeUndo,
    output=UndoProposal,
    errors=(
        ErrorCode.CHANGE_NOT_FOUND,
        ErrorCode.CHANGE_NOT_APPLIED,
        ErrorCode.CHANGE_NOT_SETTLED,
        ErrorCode.CHANGE_RECORDED_BY_NEWER,
        ErrorCode.CHANGE_FOLLOWED_BY_NEWER,
        ErrorCode.CHANGE_IS_AN_UNDO,
        ErrorCode.CHANGE_ALREADY_UNDONE,
        ErrorCode.CHANGE_TOUCHED_LATER,
        ErrorCode.CHANGE_TOUCHED_LATER_UNDONE,
        ErrorCode.CHANGE_CHANGED_OUTSIDE,
        ErrorCode.UNDO_ORDER_UNKNOWN,
        ErrorCode.TRAIL_UNREADABLE,
        ErrorCode.TRAIL_RECORDS_DAMAGED,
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
    ),
    run=_propose_undo,
    use_for=("change.undo",),
)
