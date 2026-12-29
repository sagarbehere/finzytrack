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

The measure is the real encoder over the record the apply would write (`stand_in`), with every new error acknowledged
(the apply records those the user saves anyway, ADR-0067) and the proposer as the applier. What the apply alone sets is
within `APPLY_ROOM` (S1060, derived from the code's bounds; `tests/workspaces/test_records.py`): the change id (a
uuid7, fixed width), the time (the same clock; at most 7 bytes more, its microseconds), the journal tag (a session id
of at most 64 characters, `-`, a 32-hex job), the place (measured at its widest), the acknowledgements (exactly the
listed keys, or none) and the applier: the window, or the proposing AI caller itself (`applies.may_apply`: the same
kind, key and conversation), whose shown name, its key's of at most 40 characters, may have changed since. Together
under 1 KiB, so 1 MiB is a wide margin. A plan whose splices do not make hunks (a bug of ours) keeps no list; its apply
is refused as before.

**A change too large for one record** (S1060, BL-1137; ADR-0072 amendment of 2026-12-27, T6, D1: the 32 MiB record
stays the cap until hardening): after its list is dropped, a plan whose record still passes the same budget is
`too_large`, and the propose refuses it (`CHANGE_TOO_LARGE`, nothing kept), so a change is never shown for review only
to be refused at Save. A plan that cannot be measured is never called too large (a false reason); the apply's own
refusal (`TRAIL_UNAVAILABLE`, before any byte) stays for it and for any record that passes the bound at the apply.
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

__all__ = ["APPLY_ROOM", "keeps_list", "measured", "pending_record", "stand_in", "too_large"]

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


def stand_in(plan: WritePlan, lineage: str) -> PendingRecord:
    """The record the apply would write for `plan`, the apply's own fields stood in (the module's docstring: every new
    error acknowledged, the proposer as the applier, the place at its widest). `ValueError` as `pending_record`."""
    return pending_record(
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


def measured(plan: WritePlan, lineage: str) -> int:
    """The bytes the trail's encoder gives `stand_in`'s record, never an estimate. `ValueError` as `pending_record`."""
    return len(encode_pending(stand_in(plan, lineage)))


def keeps_list(plan: WritePlan, lineage: str) -> bool:
    """Whether `plan` may keep its list of entries (the module's docstring); True when it has none."""
    if plan.binding.entries is None:
        return True
    try:
        return measured(plan, lineage) <= MAX_RECORD_BYTES - APPLY_ROOM
    except ValueError:
        return False


def too_large(plan: WritePlan, lineage: str) -> bool:
    """Whether the record the apply would write for `plan`, as it stands (its list kept or not), passes
    `MAX_RECORD_BYTES` less `APPLY_ROOM` (the module's docstring, S1060). False when it cannot be measured: a bug of
    ours, never a large change."""
    try:
        return measured(plan, lineage) > MAX_RECORD_BYTES - APPLY_ROOM
    except ValueError:
        return False
