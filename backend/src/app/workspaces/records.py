"""The pending record a plan's apply writes (S0256's format 2), built in one place for the apply and for the propose's
measure of it (S0268 round 1, F5).

**Whether the list of entries is kept** (owner, 2026-12-08, policy 3: "the save never fails because of the list"):
the propose measures the record the apply would write for its plan, with the list, and keeps the list only while
that record stays within `trail.MAX_RECORD_BYTES` less `APPLY_ROOM`; over it the plan keeps no list, so neither the
propose's answer, nor the plan's hash, nor the record has one (never a cut list). Bytes, not a number of entries: a
change's record holds its list beside its splices, its diff and the errors saved anyway, and an entry's bytes depend
on its postings and text (non-ASCII text is written `\\uXXXX`, 6 bytes a character). Example: 10,000 renamed
two-posting transactions fit (9.48 MiB, measured on the 54k demo ledger: 10,000 token splices with their diff and
list; S0268 round 2); 10,000 of 20 postings in Japanese do not, and are saved with no list ("This change does not
list its transactions. See the file diff.").

The measure is the real encoder over the record the apply would write, with every new error acknowledged (the apply
records those the user saves anyway, ADR-0067) and the proposer as the applier. What the apply alone sets is within
`APPLY_ROOM`: the change id and the time (fixed width), the journal tag and the place (short), and the applier's
claimed name and thread when someone else applies (the caller's own text). A stated limit: an applier whose claimed
name and thread together pass about 1 MiB can still make a record over the bound, whose apply is refused as before
(`TRAIL_UNAVAILABLE`, nothing saved). A plan whose splices do not make hunks (a bug of ours) keeps no list; its apply
is refused as before.
"""

from __future__ import annotations

from datetime import datetime
from typing import Final

from app.platform.callers import Caller
from app.platform.plans import WritePlan
from app.platform.trail import (
    MAX_RECORD_BYTES,
    MAX_SEQ,
    AckedError,
    PendingRecord,
    RecordedDiff,
    RecordedFile,
    TrailEntry,
    accounts_of,
    encode_pending,
)
from app.workspaces.diff import hunks

__all__ = ["APPLY_ROOM", "keeps_list", "measured", "pending_record"]

APPLY_ROOM: Final = 1024 * 1024
"""The bytes the apply may still add to the record measured at the propose (the module's docstring): 1 MiB."""
_SOME_CHANGE: Final = "00000000-0000-7000-8000-000000000000"
"""A change id's shape (a uuid7's 36 characters) for the measure."""


def pending_record(
    plan: WritePlan,
    *,
    change_id: str,
    workspace: str,
    lineage: str,
    applier: Caller,
    acknowledged: frozenset[str],
    at: datetime,
    journal_tag: str,
    seq: int,
) -> PendingRecord:
    """The record written before `plan`'s save (format 2): what the propose bound (an undo's `undoes` included, so the
    propose's measure and the apply's record agree), the plan's files with their splices and hunks, the new errors
    acknowledged with their texts, the accounts' kinds. `ValueError` when the splices do not
    make hunks (`diff.hunks`)."""
    b = plan.binding
    texts = {e.key: e for e in plan.new_errors}
    return PendingRecord(
        change_id=change_id,
        at=at,
        workspace=workspace,
        lineage=lineage,
        proposer=b.proposer,
        applier=applier,
        reason=b.reason,
        summary=b.summary,
        op=b.op,
        mutator=plan.mutator,
        files=tuple(RecordedFile(f.path, f.pre, f.post, f.splices) for f in plan.files),
        entries=None if b.entries is None else tuple(TrailEntry.of(e) for e in b.entries),
        accounts=accounts_of(b.entries, b.net_effect),
        net_effect=b.net_effect,
        acknowledged=tuple(sorted(acknowledged)),
        source_files=b.source_files,
        plan_id=plan.plan_id,
        preview_hash=plan.preview_hash,
        journal_tag=journal_tag,
        seq=seq,
        breaks_reconciled=b.breaks_reconciled,
        undoes=b.undoes,  # S0276 (W2d, BL-0453): the change an undo's plan undoes, as the propose bound it
        diff=tuple(RecordedDiff(f.path, tuple(hunks(f.text, f.splices))) for f in plan.files),
        acknowledged_errors=tuple(
            AckedError(k, texts[k].type, texts[k].message, texts[k].account, texts[k].date)
            for k in sorted(acknowledged)
            if k in texts
        ),
        account_kinds=plan.account_kinds,
    )


def measured(plan: WritePlan, lineage: str) -> int:
    """The bytes of the record the apply would write for `plan` (the module's docstring: every new error acknowledged,
    the proposer as the applier). `ValueError` as `pending_record`."""
    record = pending_record(
        plan,
        change_id=_SOME_CHANGE,
        workspace=plan.workspace,
        lineage=lineage,
        applier=plan.binding.proposer,
        acknowledged=frozenset(plan.new_error_keys),
        at=plan.made_at,
        journal_tag="",
        seq=MAX_SEQ - 1,
    )
    return len(encode_pending(record))


def keeps_list(plan: WritePlan, lineage: str) -> bool:
    """Whether `plan` may keep its list of entries (the module's docstring); True when it has none."""
    if plan.binding.entries is None:
        return True
    try:
        return measured(plan, lineage) <= MAX_RECORD_BYTES - APPLY_ROOM
    except ValueError:
        return False
