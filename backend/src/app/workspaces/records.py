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
(the apply records those the user saves anyway, ADR-0067) and the proposer as the applier.

**The room** (S1060; owner, 2026-12-29: "Measured worst + 4 KiB (Rec.)") is what the apply alone sets, at its widest,
derived from the code's own bounds (`APPLY_GROWTH_MOST`), plus a stated margin of 4 KiB (`APPLY_MARGIN`): the change id
(a uuid7, fixed width), the time (the same UTC clock; its microseconds, 7 bytes, which the stand-in may lack), the
journal tag (`<session>-<job>`: `SESSION_ID_MOST` and `JOB_NAME_CHARS`), the place (measured at its widest), the
acknowledgements (exactly the listed keys, or none) and the applier: the window, or the proposing AI caller itself
(`applies.may_apply`: the same kind, key and conversation), whose shown name, its key's of at most `NAME_MOST`
characters, may have changed since (at most 12 bytes a character as the record escapes it). 582 bytes in all, so the
room is 4,678 bytes and the 32 MiB bound stays the cap within it. A plan whose splices do not make hunks (a bug of
ours) keeps no list; its apply is refused as before.

**A change too large for one record** (S1060, BL-1137; ADR-0072 amendment of 2026-12-27, T6, D1: the 32 MiB record
stays the cap until hardening): after its list is dropped, a plan whose record still passes the same budget is
`too_large`, and the propose refuses it, nothing kept (`CHANGE_TOO_LARGE`; an undo's plan `UNDO_TOO_LARGE`, since an
undo cannot be made in parts), so a change is never shown for review only to be refused at Save. A plan that cannot be
measured is never called too large (a false reason); the apply's own refusal (`TRAIL_UNAVAILABLE`, before any byte)
stays for it and for any record that passes the bound at the apply. Stated limit: an undo's record is larger than its
change's by its `undoes` and its texts (about 40 bytes), so the undo of a change saved within that much of the budget
is refused.

**A short-cut** (S1060 round 1, verifier V2): before the exact measure, `_upper_bound` takes the record encoded
exactly but for its hunks, and adds each file's hunks at their widest: the changed splices' old texts, and once the new
text's lines they touch with `CONTEXT` lines on each side (found by searching for line ends near each splice, never
by reading the whole file), each escaped as the record escapes it, a mark per line and a header per splice. When that
bound is within the budget, the exact measure, which re-reads each whole file to make its hunks, is skipped (one
insert into a 20 MB file: 255 ms to under 1 ms; whole-line edits of 60,000 transactions: 459 ms to 128 ms). Only
whole-line splices have a bound: `diff.hunks` is exact for those, and writes a line two splices share once per
splice; for any other splice, or splices that do not hold together, the exact measure decides.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime
from typing import Final

from app.platform.agent_keys import NAME_MOST
from app.platform.callers import Caller
from app.platform.engine import PreviewSplice
from app.platform.engine_jobs.save import JOB_NAME_CHARS
from app.platform.observability.log import SESSION_ID_MOST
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
from app.workspaces.diff import CONTEXT, NO_NEWLINE, hunks

__all__ = [
    "APPLY_GROWTH_MOST",
    "APPLY_MARGIN",
    "APPLY_ROOM",
    "keeps_list",
    "measured",
    "pending_record",
    "stand_in",
    "too_large",
]

ESCAPE_MOST: Final = 12
"""The most bytes one character takes in a record (`trail.encode_pending`, ASCII only: one outside the BMP is two
`\\uXXXX`)."""
_TIME_MORE: Final = 7  # ".000000"
"""The time's microseconds, which `isoformat` leaves out of a time that has none (the stand-in's may not)."""
_TAG_MORE: Final = SESSION_ID_MOST + 1 + JOB_NAME_CHARS  # "<session>-<job>"
"""The journal tag (`<session>-<job>`), which the stand-in leaves empty."""
_NAME_MORE: Final = 2 + ESCAPE_MOST * NAME_MOST - 4  # the name's quotes, in place of `null`
"""The applier's shown name where the proposer had none (the same AI caller, its key renamed since)."""
APPLY_GROWTH_MOST: Final = _TIME_MORE + _TAG_MORE + _NAME_MORE
"""The most bytes the apply adds to the record the propose measured (the module's docstring): 582."""
APPLY_MARGIN: Final = 4096
"""The stated margin above it (owner, 2026-12-29: "Measured worst + 4 KiB (Rec.)")."""
APPLY_ROOM: Final = APPLY_GROWTH_MOST + APPLY_MARGIN
"""The bytes the propose leaves below `MAX_RECORD_BYTES` for the apply: 4,678."""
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
        return _fits(plan, lineage)
    except ValueError:
        return False


def too_large(plan: WritePlan, lineage: str) -> bool:
    """Whether the record the apply would write for `plan`, as it stands (its list kept or not), passes
    `MAX_RECORD_BYTES` less `APPLY_ROOM` (the module's docstring, S1060). False when it cannot be measured: a bug of
    ours, never a large change."""
    try:
        return not _fits(plan, lineage)
    except ValueError:
        return False


def _fits(plan: WritePlan, lineage: str) -> bool:
    budget = MAX_RECORD_BYTES - APPLY_ROOM
    bound = _upper_bound(plan, lineage, budget)
    if bound is not None and bound <= budget:
        return True
    return measured(plan, lineage) <= budget


def _upper_bound(plan: WritePlan, lineage: str, budget: int) -> int | None:
    """At least the bytes `measured` gives `plan` (the module's docstring), without making its hunks: the record
    encoded exactly but for its hunks (its files and splices included), plus each changed splice's hunk at its
    widest (`_hunk_most`; a hunk that merges two splices holds no more than the two). None, so the exact measure
    decides, when a splice is not whole lines (`diff.hunks` is exact for whole lines only, and a line two splices
    share is written once per splice) or the splices do not hold together (the exact measure then raises). Stops
    adding once past `budget`."""
    for f in plan.files:
        old_at = new_at = 0
        for s in f.splices:  # `diff.old_text`'s checks: the exact measure raises where these fail
            if not (new_at <= s.at <= s.at + len(s.new) <= len(f.text)) or f.text[s.at : s.at + len(s.new)] != s.new:
                return None
            if s.start != old_at + (s.at - new_at) or s.end != s.start + len(s.old):
                return None
            if not _whole_lines(f.text, s):
                return None
            old_at, new_at = s.end, s.at + len(s.new)
    bare = stand_in(replace(plan, files=()), lineage)
    record = replace(
        bare,
        files=tuple(RecordedFile(f.path, f.pre, f.post, f.splices) for f in plan.files),
        diff=tuple(RecordedDiff(f.path, ()) for f in plan.files),
    )
    total = len(encode_pending(record))
    for f in plan.files:
        total += _hunks_most(f.text, f.splices)
        if total > budget:
            return total
    return total


def _hunks_most(text: str, splices: tuple[PreviewSplice, ...]) -> int:
    """The most bytes the hunks of one file's whole-line splices take in the record: every changed splice's old
    lines; once, the new text's lines the changed splices touch with `CONTEXT` lines on each side (each splice's
    window, overlapping windows joined: a hunk's context and new lines lie in them, a merged hunk's lines between its
    changes too); a mark per line; per changed splice a header (four numbers of at most `digits` digits), quotes and
    a comma (a hunk holds one splice or more); and the lines with no line end at the text's end."""
    longer = max(len(text), len(text) + sum(len(s.old) - len(s.new) for s in splices))
    digits = len(str(longer + 1))  # a line number is never past the longer text's length
    per_hunk = len("@@ - + @@") + 2 * (2 * digits + 1) + _escaped("\n") + len('"",')
    total = 0
    joined: tuple[int, int] | None = None
    for s in splices:
        if s.old == s.new:
            continue  # `diff.hunks` writes nothing for it
        total += _escaped(s.old) + s.old.count("\n") + 1 + per_hunk
        left, right = _window(text, s)
        if joined is not None and left <= joined[1]:
            joined = (joined[0], max(joined[1], right))
            continue
        if joined is not None:
            total += _window_bytes(text, *joined)
        joined = (left, right)
    if joined is not None:
        total += _window_bytes(text, *joined)
        if joined[1] >= len(text):  # `diff._line`'s `\\n` and `\\ No newline at end of file`, per side
            no_end = _escaped("\n") + _escaped(NO_NEWLINE)
            total += sum(no_end for last in (text[-1:], _old_last(text, splices)) if last != "\n")
    return total


def _window(text: str, s: PreviewSplice) -> tuple[int, int]:
    """The new text's lines a whole-line splice touches, with `CONTEXT` lines on each side."""
    left = s.at
    for _ in range(CONTEXT):
        if left == 0:
            break
        left = text.rfind("\n", 0, left - 1) + 1
    right = s.at + len(s.new)
    for _ in range(CONTEXT):
        if right >= len(text):
            break
        right = _end_of_line(text, right)
    return left, right


def _window_bytes(text: str, left: int, right: int) -> int:
    """The window's text as the record escapes it, and a mark per line."""
    return _escaped(text[left:right]) + text.count("\n", left, right) + 1


def _whole_lines(text: str, s: PreviewSplice) -> bool:
    """Whether `s` starts a line and its old and new texts are whole lines (each empty or ending in `\\n`); with
    every splice before it so, its old text starts a line of the old text too."""
    starts_a_line = s.at == 0 or text[s.at - 1] == "\n"
    return starts_a_line and s.old[-1:] in ("", "\n") and s.new[-1:] in ("", "\n")


def _old_last(text: str, splices: tuple[PreviewSplice, ...]) -> str:
    """The old text's last character ("" for none), from the new text and the splices (`diff.old_text`'s text, not
    made): the old text of the splices that end the file, else the new text's own last character."""
    end = len(text)
    for s in reversed(splices):
        if s.at + len(s.new) < end:
            break
        if s.old:
            return s.old[-1]
        end = s.at
    return text[end - 1 : end]


def _end_of_line(text: str, at: int) -> int:
    """Where the line holding character `at` ends (after its `\\n`), or the text's end."""
    found = text.find("\n", at)
    return len(text) if found == -1 else found + 1


def _escaped(text: str) -> int:
    """The bytes `text` takes in a record (the trail's encoder escapes to ASCII), without its quotes."""
    return len(json.dumps(text, ensure_ascii=True)) - 2
