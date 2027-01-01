"""`changes.apply`, `changes.get`, `changes.list`, `changes.set_aside_damaged`, `changes.mark_reviewed` (S0238;
`design/specs/shared-layer.md` §2.4 item 4, §3.1, §3.2; ADR-0073 decision 3; INV-13; BL-0013).

- **`changes.apply {plan_id, preview_hash, acknowledged_error_keys}`** (the one `apply`, `x-ft-writes: ledger`): saves
  a plan a propose kept, naming it and the hash of what was shown, with the new errors' keys acknowledged (ADR-0067),
  through the open workspace's apply (`app.workspaces.applies.WorkspaceApplies`): the confirm's checks, a change id,
  the pending record in the activity trail before the save, the save, the outcome record. It answers `{change_id,
  status, link}`; a save that did not save answers its own refusal. A repeat answers the same change's id and status
  (T1). `link` is the change's address in the window, `<ui origin>/w/<workspace key>/activity/<change id>` (S0253,
  BL-0411; D9, ADR-0018), null when the sidecar was started without `--ui-origin`. An AI caller's apply waits at most
  `MCP_WAIT` (25 s) for its save, then answers the status of that moment (`queued` or `pending`) and the save goes on
  (`app.workspaces.applies`). Agents and the assistant apply since S0317 (S-U2 U2-11; ADR-0076: AI changes apply
  directly and are reviewed afterwards in Activity, "Not reviewed" with Undo): an AI caller applies only a plan it
  proposed itself (S0286, BL-0476: the same kind, claimed name and conversation), else `PLAN_NOT_PROPOSED_BY_CALLER`
  before anything; the window applies any plan. No review reason refuses an AI caller's apply (ADR-0076 decision 1).
  `txn.add` and `data.undo` are promoted since S0281 (W2e; ADR-0014 as amended), `balance.add` since S2001, so the
  window's apply saves them on a real ledger; a plan of any other mutator is `UNPROMOTED_MUTATOR_ON_REAL_LEDGER`
  there. An undo's plan (`changes.propose_undo`) is applied the same way and recorded with `undoes`, the change it
  undoes, from the plan's binding (S0276, W2d, BL-0453): W2a's rule then reads that change undone, and the undo is never
  undone (INV-13).
- **`changes.get {change_id}`** (a query, offered to agents): the change's status (`queued`, `pending`, `applied`,
  `not_applied`, `unknown`; the rule is `app.workspaces.applies`'), or `CHANGE_NOT_FOUND` for an id this session did
  not issue here that this workspace's trail has no record of (S0238 round 1), the registry code that said "not
  applied", and the
  change's record when it can be read: who proposed and applied it, why, the summary, the files with their hashes, the
  entries and accounts it touched (D3), the net effect, the acknowledged keys, the reconciled balances it breaks
  (S0239; null when its plan was not checked). Every text the record holds is
  `UntrustedText` (the ledger's, the caller's, or a file another program could have written), so agents get it
  wrapped. Since S0256 (the record's format 2, S-U2 B.2 item 2) it also answers `diff` (per file the hunks the
  proposal showed; an AI caller's cut by whole files at `AGENT_MAX_ENTRY_BYTES`, `diff_truncated`),
  `acknowledged_errors`, `undoes`, each entry's `old` and each net-effect line's and broken balance's `account_kind`
  (each null from a format-1 record, which kept none), and `newer` (a record of the change was written by a newer
  Finzytrack: a newer pending record answers no record). Since S0261 (S-W2 W2a, BL-0450; S-U2 B.2 item 2) it answers
  `undone` (true, false, or null: cannot tell), `undone_by` and `undo_refused` (why Undo may not be offered; null: it
  may; the owner's scope of 2026-12-07: each change undone once, an undo never undone) by the one rule
  (`app.changes.undone`), from one scan of the trail (the list's); when that scan fails (a record that cannot be read
  or is damaged, a folder that cannot be listed), or the change is not in it and its status is neither `queued` nor
  `not_applied` (its records set aside: round 1, RT-6), `undone` is null and the status is still answered (never
  refused for it: agents poll it). **S0300 (BL-0464):** the rule judges the change by the status the answer gives
  (the status read comes before the scan, so the scan may already see a save the answer still calls running): the
  scan's row of the change takes the answer's status, so "Saving…" never comes with Undo offered; and a status other
  than `applied` never comes with `undone: true` (fix round 1, F3: it says null, naming the undo the scan saw).
  **S0300 (BL-0463):** `reason` is the registry's words (`message`) for `code`, Finzytrack's own text; null when
  there is no code or this build does not know it (a newer Finzytrack's, or a record another program wrote): the
  code stays untrusted.

- **`changes.get`'s entries for agents** (S0240, SR3-1, BL-0409): an AI caller's answer holds at most
  `AGENT_MAX_ENTRIES` entries and at most `AGENT_MAX_ENTRY_BYTES` of them as JSON, from `entry_offset` (the window
  gets every entry from it), and says `entries_total`, `entries_next` (the offset to ask next; null at the end) and
  `entries_truncated` (`entries` or `bytes`). An entry larger than the byte cap by itself is not answered to an agent:
  `bytes`, and `entries_next` passes it (the Activity page shows it). The status and the rest of the record are always
  answered; they are bounded by the ledger's own texts (BL-0393's class).
- **`changes.list`** (S0240, BL-0409; shared-layer §3.2 "Finding changes", §6 Activity): the trail's changes newest
  first, a page at a time (`app.changes.activity`: the order, the filters, the derived outside rows, the keyset), each
  with its status by `changes.get`'s rule, its time, proposer → applier, why, the first `MAX_ROW_DELTAS` lines of its
  net effect in the server's order (S0251, BL-0428; S-U2 T7, D9: the accounts of a broken reconciled balance first, then
  by `account_kind`, then by name, `activity.ordered_effect`), each with its `account_kind` (null from a format-1
  record, which holds none: S0251, Decisions), and `net_effect_more`, the count of lines not answered, the guard flag
  (how many reconciled balances it breaks; null when its plan was not checked), its entries' count and `reviewed`; a
  trail folder that cannot be read is `TRAIL_UNREADABLE` (retryable), a damaged change record `TRAIL_RECORDS_DAMAGED`,
  never a list around it (S0240 round 2; owner, 2026-12-05: "Fail closed (Recommended)"); `set_aside` says how many
  changes are set aside (null: cannot be told). Cursors are bound to the filters and the pinned generation as every
  list's (`app.ops.paging`), and `total` counts the rows the filters select, `total_changes` the changes among them
  (outside-change rows not counted; S0310, BL-0445). Every ledger and caller text is
  `UntrustedText`. Filters: `account` (exactly, a parent is not its children; with `account_match: subtree` the account
  or below it, S0250, BL-0414: the mirror's subtree test, the transaction filter's, tells which of the records' accounts
  are in it, and a record is matched exactly against those; `MIRROR_UNAVAILABLE` when it cannot), `since`/`until` (aware
  times; the trail's time is an instant, so a civil date would need a zone: the window turns the user's day into
  instants), `client`, `reviewed`, `entry` (a `content_hash` or `key_digest`: every change that names it), `kind`
  (either party's) and `flagged` (S0251: true, breaks a reconciled balance; false, every other change whose record
  is read, a change recorded by a newer Finzytrack being in neither half; S0288, BL-0447: a change not saved breaks
  none, one that cannot be told may; S0301, BL-0505: an undone change breaks none, one that cannot tell whether it is
  undone may; S0310, BL-0525: only a person's undo, one the window applied, unflags it) and `key` (S1006, K1c: an AI
  app's key id, either party's, under any name; a change recorded before keys has none). The first page (no cursor) also
  answers `clients`, the claimed names in the whole trail, newest first, at most `MAX_CLIENTS`, and `clients_more`;
  never narrowed by the filters (S-U2 T10); null on a page read by cursor.
  Each row says `newer` (S0256): a change whose pending record a newer Finzytrack wrote is a row with its time,
  `newer: true` and neither change nor outside row; the net effect's kinds are a format-2 record's. Each change row
  says `undone`, `undone_by` and `undo_refused` (S0261, S-U2 B.2 item 1), judged over the whole trail whatever the
  filters.
- **`changes.set_aside_damaged`** (S0240 round 3; owner, 2026-12-05: "Atomic + way out now"; round 4: "Move only
  damaged records (Recommended)"; the first `stage`: machine-local state, no ledger byte, listed `destructiveHint`
  since it moves records out of the activity list): moves the damaged records (not a regular file, a link, too
  large, or bytes that do not decode), checked again at the move, out of the activity list into its set-aside
  folder, never deleting one: a damaged pending record with its outcome and marker, a damaged outcome alone (a
  readable pending record stays, its change `unknown`), an outcome with no pending record. It answers how many
  changes had records moved. Then the list and the numbering of the next change work again. Offered to agents: it
  moves only damaged records (and an outcome whose own pending record is damaged), and no agent can damage a record
  (the writer refuses one that does not read back). Its moves wait for a save job writing its records (the trail's
  lock).

- **`changes.mark_reviewed`** (S0254, S-U2 U2-3: B.2 item 3, D1, D2, T4; a `stage`, **never offered to an AI caller**,
  `agents=False`: an agent marking its own change reviewed would hide it from "Not reviewed", INV-13's "findable"):
  `{change_ids}` (1 to `MAX_MARKS`: ⌥R, the menu, the detail's button) or `{<the list's filters>, through,
  skip_flagged}` ("Mark all reviewed (N)": the changes the filters select at or before `through`'s place, so a change
  applied after the press is never marked unseen; `skip_flagged`, JSON `true` or `false`, true unless false is sent
  (round 1, RT F3: Mark all never marks a flagged change not yet reviewed by default; fix round 2: null when not sent,
  so the generated client's body for ids needs no field but `change_ids`), leaves those not yet reviewed that broke a
  reconciled balance, D2); never both. The changes are chosen from the list's own scan (`ChangeFilters`,
  `activity.mark_named`, `activity.mark_through`), read without the trail's lock and failing closed as the list does
  (`TRAIL_UNREADABLE`, `TRAIL_RECORDS_DAMAGED`); an id not in the trail is `CHANGE_NOT_FOUND`; nothing is marked then.
  Only the markers' creates hold the lock (`WorkspaceApplies.mark_reviewed`), where the changes reviewed already are
  counted too, so a change the trim removed meanwhile is in neither count (round 1, RT F2). It answers `marked` (the
  changes chosen that are reviewed now: marked by this call, or before it, the window's own applies included),
  `not_marked` (a review mark that cannot be written or read: a name of another kind, the system's refusal, a folder
  that cannot be written; never an error, since `TRAIL_UNAVAILABLE`'s text tells a save's outcome) and `left_flagged`
  (the flagged changes not yet reviewed that were left; a change not saved, S0288, or undone by a person, S0301 and
  S0310, is never flagged). One-way (Q3 (a)).
- **`changes.save_guard`** (S1073, A-transactions R2-D11, BL-1164; the owner's Q3 of 2026-12-30, "Add a small read
  (Rec.)"; a query, the window's only, `agents=False`: an AI app learns a refused writer from its apply's
  `UNPROMOTED_MUTATOR_ON_REAL_LEDGER`, which names it): `{test_copy, promoted}`, the facts the apply's promotion
  guard reads for this workspace (`WorkspaceApplies.save_guard`: its test-copy mark, `writes.PROMOTED`, sorted), so
  the Transactions bar can say before a save that edits to existing transactions cannot be saved here yet.

Both stages take a required `request_id` (S0307 fix round 1, F9; owner, 2026-12-12: "Add request_id (Recommended)"):
a repeat answers the first result from the kernel's answer book (`app.workspaces.answers`), never running again, and
the same id with another request is `REQUEST_ID_REUSED` (fix round 3, RT2-3);
the book is memory only, so a repeat after a restart runs again and finds nothing more to move or mark.

Every operation here names the `ledger_version` of the generation the call pinned at its start (`OpContext.read()`);
the apply's save is checked against the plan's own generation inside its job.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import Annotated, Any, Final, Literal, Self, cast, override

from pydantic import AfterValidator, AwareDatetime, BaseModel, Field, StrictBool, model_validator

from app.changes import activity
from app.changes.party import Party, party_of
from app.changes.undo import PROPOSE_UNDO
from app.changes.undone import Refused, Undone, refused_of, undone_of
from app.domain.errors import DomainError
from app.mirror.files import MirrorUnavailable
from app.ops.context import OpContext, unavailable
from app.ops.fields import CivilDate, Money, RequestId, Untrusted
from app.ops.op import NoInput, Op
from app.ops.paging import MAX_CURSOR_CHARS, Cursor, Page, PageInput, decode_cursor, encode_cursor, filters_digest
from app.ops.proposal import FileDiff
from app.platform.agent_keys import KEY_ID_PATTERN
from app.platform.callers import CallerKind, is_ai_caller
from app.platform.engine import PreviewPosting
from app.platform.errors import ErrorCode, error, spec_for
from app.platform.trail import CHANGE_ID_PATTERN, OLD_FIELDS, OldValues, PendingRecord, RecordedDiff, TrailEntry
from app.workspaces.applies import ChangeStatus, Listed, Status, Summary

__all__ = [
    "AGENT_MAX_ENTRIES",
    "AGENT_MAX_ENTRY_BYTES",
    "APPLY",
    "GET",
    "LIST",
    "MARK_REVIEWED",
    "MAX_CLIENTS",
    "MAX_ROW_DELTAS",
    "OPERATIONS",
    "SAVE_GUARD",
    "SET_ASIDE",
    "ActivityPage",
    "ActivityRow",
    "Applied",
    "ApplyInput",
    "ChangeAnswer",
    "ChangeFilters",
    "ChangeRecord",
    "ChangedFile",
    "GetChange",
    "ListChanges",
    "ListedChange",
    "ListedDelta",
    "MarkReviewed",
    "MarkedReviewed",
    "OutsideChange",
    "OutsideFile",
    "Party",
    "RecordedBreak",
    "RecordedDelta",
    "RecordedEntry",
    "RecordedError",
    "RecordedOld",
    "RecordedPosting",
    "SaveGuardAnswer",
    "SetAside",
]

MAX_KEYS: Final = 1000
MAX_MARKS: Final = 1000
"""The most changes one `changes.mark_reviewed` names (S-U2 B.2 item 3; the trail keeps 1000, `TrailPolicy`)."""
LIST_NAME: Final = "changes.list"
MAX_ROW_DELTAS: Final = 20
"""The most net-effect lines a list row holds, the first in the server's order (S0251); `net_effect_more` counts the
rest."""
MAX_CLIENTS: Final = 50
"""The most claimed names the list's first page answers (S-U2 T10); `clients_more` counts the rest."""
AGENT_MAX_ENTRIES: Final = 100
"""The most entries of a change an AI caller's `changes.get` answers (S0240, SR3-1; `query.sql`'s caps, S0232)."""
AGENT_MAX_ENTRY_BYTES: Final = 1024 * 1024
"""The most bytes of entries, as JSON, an AI caller's `changes.get` answers (S0240, SR3-1)."""
MAX_ENTRY_OFFSET: Final = 1_000_000
MAX_FILTER_TEXT: Final = 1024


class ApplyInput(BaseModel, frozen=True, extra="forbid"):
    """Which kept plan to save: its id, the preview hash the caller was shown, and the keys of the new errors it accepts
    (exactly the plan's, or none when it has none: `ACK_REQUIRED`, `ACK_UNEXPECTED`)."""

    plan_id: str = Field(min_length=1, max_length=128)
    preview_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    acknowledged_error_keys: list[str] = Field(default_factory=list[str], max_length=MAX_KEYS)


class Applied(BaseModel, frozen=True, extra="forbid"):
    """The apply's answer: the change's id (its address in the activity trail), its status, and its link in the window
    (`<ui origin>/w/<workspace key>/activity/<change id>`; null when Finzytrack was started without the window's
    origin)."""

    change_id: str
    status: Status
    link: str | None


class GetChange(BaseModel, frozen=True, extra="forbid"):
    """A change's id, as `changes.apply` answered it, and the first of its entries to answer (S0240: an agent reads a
    large change's entries a part at a time, from `entries_next`)."""

    change_id: str = Field(pattern=CHANGE_ID_PATTERN)
    entry_offset: int = Field(default=0, ge=0, le=MAX_ENTRY_OFFSET)


class RecordedPosting(BaseModel, frozen=True, extra="forbid"):
    """A posting of a recorded entry: its account and commodity as the record's text (untrusted: a record is a file
    another program could write, and the sidecar judges no commodity syntax, S0238 round 2), its amount as `Money`."""

    account: Untrusted
    amount: Money | None
    commodity: Untrusted | None


OldField = Literal["date", "flag", "payee", "narration", "tags", "links", "postings"]


class RecordedOld(BaseModel, frozen=True, extra="forbid"):
    """A changed entry's earlier values, as its record holds them (S0256, format 2; BL-0401): `changed` names the fields
    that changed (never none), and only those hold their earlier value; the others are null. So a payee that was none
    is `changed` with "payee" and `payee` null."""

    changed: list[OldField]
    date: CivilDate | None
    flag: Untrusted | None
    payee: Untrusted | None
    narration: Untrusted | None
    tags: list[Untrusted] | None
    links: list[Untrusted] | None
    postings: list[RecordedPosting] | None


class RecordedEntry(BaseModel, frozen=True, extra="forbid"):
    """An entry a change added, changed or removed, as its record holds it (the `Proposal`'s entry, its flag and
    commodities untrusted); `old`, a changed entry's earlier values (null for an added or a removed entry; a format-1
    record lists only added entries)."""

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
    old: RecordedOld | None


class RecordedDelta(BaseModel, frozen=True, extra="forbid"):
    """How much one balance moved, as the record holds it (its commodity untrusted), with its account's canonical kind
    (ADR-0024; S0256: null when the record keeps none, as a format-1 record, or the mirror gave none)."""

    account: Untrusted
    commodity: Untrusted
    delta: Money
    account_kind: activity.AccountKind | None


class RecordedBreak(BaseModel, frozen=True, extra="forbid"):
    """A reconciled balance the change breaks, as its record holds it (S0239; the `Proposal`'s `BrokenBalanceItem`, its
    account and commodity untrusted: a record is a file another program could write), with its account's canonical
    kind (S0256; null as `RecordedDelta`'s)."""

    key: str
    account: Untrusted
    date: CivilDate
    commodity: Untrusted
    expected: Money | None
    actual: Money | None
    off_by: Money | None
    account_kind: activity.AccountKind | None


class RecordedError(BaseModel, frozen=True, extra="forbid"):
    """A new ledger error, or a piece of Finzytrack's advice, the change was saved with (S0256; ADR-0067: "Saved with 1
    warning accepted"), as its record holds it: its key (as in `acknowledged_error_keys`), its type and message
    (Beancount's, or for advice Finzytrack's own type, `BalanceCheckExists` or `PadFillsMore`, S2000), and the account
    and date of the entry it names (null when that entry has none). Texts untrusted."""

    key: str
    type: Untrusted
    message: Untrusted
    account: Untrusted | None
    date: CivilDate | None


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
    entries_total: int | None
    entries_next: int | None
    entries_truncated: Literal["entries", "bytes"] | None
    accounts: list[Untrusted]
    net_effect: list[RecordedDelta]
    acknowledged_error_keys: list[Untrusted]
    breaks_reconciled: list[RecordedBreak] | None
    plan_id: Untrusted
    preview_hash: Untrusted
    diff: list[FileDiff] | None
    diff_truncated: bool
    acknowledged_errors: list[RecordedError] | None
    undoes: list[str] | None


class ChangeAnswer(BaseModel, frozen=True, extra="forbid"):
    """`changes.get`'s answer: the status, the code that said "not applied" (else null), the record (null when there
    is none, it cannot be read, or it was written by a newer Finzytrack), and `newer` (S0256: a record of the change
    was written by a newer Finzytrack, so this one reads only its time and place)."""

    change_id: str
    status: Status
    code: Untrusted | None
    reason: str | None
    """S0300 (BL-0463): why it was not saved in the registry's words (`code`'s `message`); null with no code or one
    this build does not know."""
    change: ChangeRecord | None
    newer: bool
    undone: bool | None
    """S0261: whether an applied undo, not itself undone, names the change (`app.changes.undone`); null: cannot tell
    (an undo of it may have saved, or the trail could not be read whole)."""
    undone_by: str | None
    """The undo that makes it undone, or the one whose outcome is not known when it cannot tell; else null."""
    undo_refused: Refused | None
    """Why Undo may not be offered for it (S0261; owner, 2026-12-07: "Undo once, no redo"): `not_applied`,
    `not_settled`, `newer`, `an_undo` (an undo cannot be undone), `undone`, `newer_after` (only a newer Finzytrack's
    later record keeps it from telling whether it is undone; S0300, BL-0465), `cannot_tell`; null: it may."""
    reviewed: bool | None
    """S0263 fix round 1 (verifier V2): whether a person reviewed the change, by the list's rule
    (`activity.reviewed_from`: the window saved it, or its review marker is there; null: the marker cannot be told, or
    there is none and its record cannot be read, so whether the window saved it cannot be told either; fix round 2),
    so a change's page needs no list read to tell it."""


def _posting(p: PreviewPosting) -> RecordedPosting:
    return RecordedPosting(account=p.account, amount=p.amount, commodity=p.commodity)


def _old(o: OldValues) -> RecordedOld:
    named = set(o.fields)
    return RecordedOld(
        changed=[cast("OldField", f) for f in o.fields if f in OLD_FIELDS],
        date=o.date if "date" in named else None,
        flag=o.flag if "flag" in named else None,
        payee=o.payee if "payee" in named else None,
        narration=o.narration if "narration" in named else None,
        tags=list(o.tags) if "tags" in named else None,
        links=list(o.links) if "links" in named else None,
        postings=[_posting(p) for p in o.postings] if "postings" in named else None,
    )


def _entry(e: TrailEntry) -> RecordedEntry:
    return RecordedEntry(
        change=e.change,
        key_digest=e.key_digest,
        content_hash=e.content_hash,
        date=e.date,
        flag=e.flag,
        payee=e.payee,
        narration=e.narration,
        tags=list(e.tags),
        links=list(e.links),
        postings=[_posting(p) for p in e.postings],
        old=None if e.old is None else _old(e.old),
    )


type Truncated = Literal["entries", "bytes"] | None


def entries_of(
    entries: tuple[TrailEntry, ...], offset: int, *, capped: bool
) -> tuple[list[RecordedEntry], int | None, Truncated]:
    """The entries from `offset`, the offset to read on from (None at the end) and why the part ended early: every one
    for the window; for an AI caller at most `AGENT_MAX_ENTRIES` and `AGENT_MAX_ENTRY_BYTES` of JSON, an entry over the
    byte cap by itself passed with nothing answered (the module's docstring)."""
    rest = entries[offset:]
    if not capped:
        return [_entry(e) for e in rest], None, None
    out: list[RecordedEntry] = []
    used = 0
    for i, e in enumerate(rest):
        if len(out) == AGENT_MAX_ENTRIES:
            return out, offset + i, "entries"
        entry = _entry(e)
        size = len(entry.model_dump_json().encode())
        if used + size > AGENT_MAX_ENTRY_BYTES:
            return out, offset + i + (0 if out else 1), "bytes"  # one entry alone over the cap is passed
        out.append(entry)
        used += size
    return out, None, None


def diff_of(diff: tuple[RecordedDiff, ...], *, capped: bool) -> tuple[list[FileDiff], bool]:
    """The record's diff, every file for the window; for an AI caller the files in order while their JSON stays within
    `AGENT_MAX_ENTRY_BYTES` (S0256; S0240's SR3-1 class: an agent's answer is bounded), and whether a file was left
    out."""
    out: list[FileDiff] = []
    used = 0
    for d in diff:
        one = FileDiff(path=d.path, hunks=list(d.hunks))
        if capped:
            used += len(one.model_dump_json().encode())
            if used > AGENT_MAX_ENTRY_BYTES:
                return out, True
        out.append(one)
    return out, False


def record_of(r: PendingRecord, entry_offset: int = 0, *, capped: bool = False) -> ChangeRecord:
    part = None if r.entries is None else entries_of(r.entries, entry_offset, capped=capped)
    diff = None if r.diff is None else diff_of(r.diff, capped=capped)
    return ChangeRecord(
        at=r.at,
        proposer=party_of(r.proposer),
        applier=party_of(r.applier),
        reason=r.reason,
        summary=r.summary,
        op=r.op,
        mutator=r.mutator,
        files=[ChangedFile(path=f.path, pre_sha=f.pre_sha, post_sha=f.post_sha) for f in r.files],
        entries=None if part is None else part[0],
        entries_total=None if r.entries is None else len(r.entries),
        entries_next=None if part is None else part[1],
        entries_truncated=None if part is None else part[2],
        accounts=list(r.accounts),
        # S0263 (S-U2 T7, D9): the server's order, as the list's rows (`activity.ordered_effect`)
        net_effect=[
            RecordedDelta(account=d.account, commodity=d.commodity, delta=d.delta, account_kind=d.kind)
            for d in activity.ordered_effect(
                (activity.EffectLine(d.account, d.commodity, d.delta, r.kind_of(d.account)) for d in r.net_effect),
                frozenset(b.account for b in r.breaks_reconciled or ()),
            )
        ],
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
                account_kind=r.kind_of(b.account),
            )
            for b in r.breaks_reconciled
        ],
        plan_id=r.plan_id,
        preview_hash=r.preview_hash,
        diff=None if diff is None else diff[0],
        diff_truncated=diff is not None and diff[1],
        acknowledged_errors=None
        if r.acknowledged_errors is None
        else [
            RecordedError(key=e.key, type=e.type, message=e.message, account=e.account, date=e.date)
            for e in r.acknowledged_errors
        ],
        undoes=None if r.undoes is None else list(r.undoes),
    )


def _reason(code: str | None) -> str | None:
    """The registry's words for a recorded code (S0300, BL-0463), or None (the module's docstring)."""
    spec = None if code is None else spec_for(code)
    return None if spec is None else spec.message


def answer_of(s: ChangeStatus, entry_offset: int = 0, *, capped: bool = False, undone: Undone) -> ChangeAnswer:
    return ChangeAnswer(
        change_id=s.change_id,
        status=s.status,
        code=s.code,
        reason=_reason(s.code),
        change=None if s.record is None else record_of(s.record, entry_offset, capped=capped),
        newer=s.newer,
        undone=undone.state,
        undone_by=undone.by,
        undo_refused=undone.refused,
        reviewed=activity.reviewed_from(s.window, s.marker),
    )


def _apply(ctx: OpContext, inp: ApplyInput) -> Applied:
    ctx.read()  # the answer's ledger_version: the generation published when the apply was asked
    out = ctx.ws.apply(inp.plan_id, inp.preview_hash, frozenset(inp.acknowledged_error_keys), ctx.caller)
    if isinstance(out, DomainError):
        raise out
    return Applied(change_id=out.change_id, status=out.status, link=ctx.ws.change_link(out.change_id))


def _get(ctx: OpContext, inp: GetChange) -> ChangeAnswer:
    ctx.read()
    known = ctx.ws.change(inp.change_id)
    if isinstance(known, DomainError):
        raise known
    listed = ctx.ws.changes()  # S0261: one scan of the trail for the "undone" rule
    undone = None
    if not isinstance(listed, DomainError):
        # S0300 (BL-0464): the change judged by the status this answer gives, never by a later read's
        judged = (replace(c, status=known.status) if c.change_id == inp.change_id else c for c in listed)
        undone = undone_of(judged).get(inp.change_id)
        if undone is not None and undone.state is True and known.status != "applied":
            # S0300 fix round 1 (verifier F3): a save the answer does not call saved is never told undone ("Saving…"
            # beside "Undone"); the scan's undo is named, as the one whose meaning this answer cannot tell
            undone = replace(undone, state=None)
    if undone is None:
        # not in the scan: no record of it yet or ever (queued, not applied: no undo can name it), else a record not
        # read, or its own set aside (round 1, RT-6), may be an undo of it (INV-22): cannot tell
        none_named = not isinstance(listed, DomainError) and known.status in ("queued", "not_applied")
        state = False if none_named else None
        an_undo = known.record is not None and bool(known.record.undoes)
        undone = Undone(state, None, refused_of(known.status, newer=known.newer, an_undo=an_undo, state=state))
    return answer_of(known, inp.entry_offset, capped=is_ai_caller(ctx.caller), undone=undone)


# -- changes.list (S0240) ----------------------------------------------------------------------------------------------


def _instant(t: datetime) -> datetime:
    """A time that is an instant in UTC (S0240 round 1, DS V-4: one at the calendar's edge, such as year 1 with an
    offset, has none, and comparing it would fail the whole list)."""
    try:
        t.astimezone(UTC)
    except (OverflowError, ValueError) as e:
        msg = "a time with no instant in UTC"
        raise ValueError(msg) from e
    return t


Instant = Annotated[AwareDatetime, AfterValidator(_instant)]


class ChangeFilters(BaseModel, frozen=True, extra="forbid"):
    """The Activity list's filters (the module's docstring), shared by `changes.list` and `changes.mark_reviewed`'s
    "Mark all", so a mark selects exactly what the list with the same filters shows."""

    account: str | None = Field(default=None, min_length=1, max_length=MAX_FILTER_TEXT)
    since: Instant | None = None
    until: Instant | None = None
    client: str | None = Field(default=None, min_length=1, max_length=MAX_FILTER_TEXT)
    reviewed: bool | None = None
    entry: str | None = Field(
        default=None,
        pattern=r"^[0-9a-f]{64}$",
        description="An entry's content_hash or key_digest: every change that names it.",
    )
    kind: CallerKind | None = Field(
        default=None,  # a plain alias: inline in the schema, as the query string needs
        description="Who took part, as either party (who proposed it or who applied it).",
    )
    flagged: bool | None = Field(
        default=None,
        description="true: it broke a reconciled balance when it was made and no person has looked yet. A change not "
        "saved, or undone by a person, is not flagged; one an agent undid stays flagged though its undo put the "
        "balance back.",
    )
    key: str | None = Field(
        default=None,
        pattern=KEY_ID_PATTERN,
        description="An AI app's key id (a party's key): every change it proposed or applied, under any name.",
    )

    def filtering(self) -> bool:
        """Whether any filter is set (`account_match`, a filter's mode, is each model's own: fix round 2)."""
        return any(
            v is not None
            for v in (
                self.account,
                self.since,
                self.until,
                self.client,
                self.reviewed,
                self.entry,
                self.kind,
                self.flagged,
                self.key,
            )
        )

    def subtree(self) -> bool:
        """Whether `account` matches the account and every account below it (each model's `account_match`)."""
        return False


class ListChanges(ChangeFilters, PageInput, frozen=True, extra="forbid"):
    """The filters (the module's docstring) and the page."""

    account_match: Literal["exact", "subtree"] = Field(
        default="exact", description="subtree: the account and every account below it; exact: that account only."
    )

    @override
    def subtree(self) -> bool:
        return self.account_match == "subtree"


class ListedDelta(RecordedDelta, frozen=True, extra="forbid"):
    """A line of a list row's net effect, with its account's canonical kind (ADR-0024; null: the change's record
    holds none, as a format-1 record; S0251, Decisions; read from a format-2 record since S0256)."""


class ListedChange(BaseModel, frozen=True, extra="forbid"):
    """A change as the Activity list shows it (the module's docstring): its status and the code that said "not
    applied", who proposed and applied it, why, the first lines of its net effect in the server's order and how many
    more, how many reconciled balances it breaks (null: its plan was not checked), how many entries it lists (added,
    changed and removed: an undo's removals count too; null: none listed), and whether a person reviewed it (null:
    its marker cannot be told). Every record of it was read (S0240 round 2: a trail
    with a record that cannot be read is `TRAIL_UNREADABLE`)."""

    change_id: str
    status: Status
    code: Untrusted | None
    proposer: Party
    applier: Party
    reason: Untrusted | None
    summary: Untrusted
    net_effect: list[ListedDelta]
    net_effect_more: int
    breaks_reconciled: int | None
    entries: int | None
    reviewed: bool | None
    undone: bool | None
    """S0261: whether an applied undo, not itself undone, names the change (`app.changes.undone`, over the whole
    trail whatever the filters); null: cannot tell."""
    undone_by: str | None
    """The undo that makes it undone, or the one whose outcome is not known when it cannot tell; else null."""
    undo_refused: Refused | None
    """Why Undo may not be offered for it (S0261; owner, 2026-12-07: "Undo once, no redo"): `not_applied`,
    `not_settled`, `newer`, `an_undo` (an undo cannot be undone), `undone`, `newer_after` (S0300, BL-0465),
    `cannot_tell`; null: it may."""


class OutsideFile(BaseModel, frozen=True, extra="forbid"):
    """A file changed outside Finzytrack, and the applied change that last left it as expected."""

    path: Untrusted
    last_change: str


class OutsideChange(BaseModel, frozen=True, extra="forbid"):
    """An "Outside change, no Undo" row (derived from the sha chain, never written): the files, and the change it was
    found at."""

    files: list[OutsideFile]
    next_change: str


class ActivityRow(BaseModel, frozen=True, extra="forbid"):
    """One row of the list: its id (a change id, or `outside-<change id>`), its time, and either the change or the
    outside row; or, with `newer` and neither, a change whose record was written by a newer Finzytrack (S0256, S-U2
    T1: "Recorded by a newer Finzytrack"; only its time is read). `newer` beside a change: its record reads, its
    outcome was written by a newer Finzytrack (its status is then `unknown`)."""

    id: str
    at: datetime
    change: ListedChange | None
    outside: OutsideChange | None
    newer: bool


class ActivityPage(Page[ActivityRow], frozen=True):
    """A page of the Activity list, and how many changes have a record set aside as damaged (S0240 rounds 3-4; null:
    cannot be told), so a record moved out of the list never vanishes silently (INV-22). The first page also names the
    claimed names in the whole trail, newest first (`clients`, at most `MAX_CLIENTS`), and how many more
    (`clients_more`), whatever the filters; both null on a page read by cursor (S0251; S-U2 T10)."""

    set_aside: int | None
    clients: list[Untrusted] | None
    clients_more: int | None
    total_changes: int
    """S0310 (BL-0445): how many of the rows the filters select are changes (`total` counts rows): a change recorded by
    a newer Finzytrack is one, an outside-change row is not ("Showing 100 of 2,413 changes", S-U2 Part A)."""


class SetAsideCall(BaseModel, frozen=True, extra="forbid"):
    """A set-aside call: its `request_id` only (S0307 fix round 1, F9: a repeat answers the first result)."""

    request_id: RequestId


class SetAside(BaseModel, frozen=True, extra="forbid"):
    """How many changes the call moved damaged records of out of the activity list (0: none was damaged)."""

    moved: int


def _kind(kinds: tuple[tuple[str, activity.AccountKind], ...] | None, account: str) -> activity.AccountKind | None:
    return next((k for name, k in kinds or () if name == account), None)


def _listed(c: Listed, s: Summary, undone: Undone) -> ListedChange:
    # the record's kinds (format 2, S0256); a format-1 record holds none, so its lines' kind is null (S0251)
    lines = (activity.EffectLine(d.account, d.commodity, d.delta, _kind(s.kinds, d.account)) for d in s.net_effect)
    ordered = activity.ordered_effect(lines, frozenset(s.broken))
    return ListedChange(
        change_id=c.change_id,
        status=c.status,
        code=c.code,
        proposer=party_of(s.proposer),
        applier=party_of(s.applier),
        reason=s.reason,
        summary=s.summary,
        net_effect=[
            ListedDelta(account=d.account, commodity=d.commodity, delta=d.delta, account_kind=d.kind)
            for d in ordered[:MAX_ROW_DELTAS]
        ],
        net_effect_more=max(0, len(ordered) - MAX_ROW_DELTAS),
        breaks_reconciled=s.breaks,
        entries=s.entries,
        reviewed=activity.reviewed_of(c),
        undone=undone.state,
        undone_by=undone.by,
        undo_refused=undone.refused,
    )


def _row(line: activity.Line) -> ActivityRow:
    out, c, undone = line.outside, line.change, line.undone
    listed = None
    if c is not None and isinstance(c.summary, Summary):
        if undone is None:  # pragma: no cover (`timeline` gives every change's line its answer: a bug of ours)
            msg = "a change's line without its undone answer"
            raise RuntimeError(msg)
        listed = _listed(c, c.summary, undone)
    return ActivityRow(
        id=line.id,
        at=line.at,
        change=listed,
        newer=c is not None and c.newer,
        outside=None
        if out is None
        else OutsideChange(
            files=[OutsideFile(path=f.path, last_change=f.last_change) for f in out.files], next_change=out.next_change
        ),
    )


def _cursor(line: activity.Line, *, digest: str, generation: str, forward: bool) -> str:
    text = encode_cursor(Cursor(LIST_NAME, digest, generation, "next" if forward else "prev", line.key, line.id))
    if len(text) > MAX_CURSOR_CHARS:  # every key is bounded (`app.changes.activity`), so this is a bug of ours
        msg = f"a cursor of {len(text)} characters is over the cap"
        raise RuntimeError(msg)
    return text


def _at(cursor: Cursor) -> tuple[activity.Key, bool]:
    match cursor.keys:
        case (str() as order, str() as change_id, int() as slot) if (
            slot == activity.CHANGE and cursor.row_id == change_id
        ) or (slot == activity.OUTSIDE and cursor.row_id == activity.outside_id(change_id)):
            return (order, change_id, slot), cursor.direction == "next"
        case _:
            raise error(ErrorCode.CURSOR_MISMATCH)


def _accounts(ctx: OpContext, inp: ChangeFilters, listed: tuple[Listed, ...]) -> frozenset[str] | None:
    """The names a change's record must hold one of (`activity.Filters.accounts`): the account asked; for a subtree,
    those of the records' accounts the mirror's subtree test answers (S0250, BL-0414: one test of "below an account",
    the transaction filter's; no name is tested here). A subtree the mirror cannot answer is `MIRROR_UNAVAILABLE`,
    never a short list (INV-22)."""
    if inp.account is None:
        return None
    if not inp.subtree():
        return frozenset((inp.account,))
    names = ctx.read().reader.in_subtree(
        inp.account, [a for c in listed if isinstance(c.summary, Summary) for a in c.summary.accounts]
    )
    if isinstance(names, MirrorUnavailable):
        raise unavailable(names)
    return names


def _filters(ctx: OpContext, inp: ChangeFilters, listed: tuple[Listed, ...]) -> activity.Filters:
    return activity.Filters(
        accounts=_accounts(ctx, inp, listed),
        since=inp.since,
        until=inp.until,
        client=inp.client,
        reviewed=inp.reviewed,
        entry=inp.entry,
        kind=inp.kind,
        flagged=inp.flagged,
        key=inp.key,
    )


def _list(ctx: OpContext, inp: ListChanges) -> ActivityPage:
    pinned = ctx.read()
    digest = filters_digest(inp.model_dump(mode="json", exclude={"cursor", "limit"}))
    at = None
    if inp.cursor is not None:
        at = _at(decode_cursor(inp.cursor, op=LIST_NAME, filters=digest, generation=pinned.generation))
    listed = ctx.ws.changes(inp.entry)
    if isinstance(listed, DomainError):
        raise listed
    filters = _filters(ctx, inp, listed)
    clients = None if at is not None else activity.clients_of(listed, MAX_CLIENTS)
    lines = activity.select(activity.timeline(listed), filters)  # S0261: undone over the whole trail (`timeline`)
    rows, before, after = activity.page(lines, at, inp.limit)
    g = pinned.generation
    return ActivityPage(
        items=[_row(line) for line in rows],
        next_cursor=_cursor(rows[-1], digest=digest, generation=g, forward=True) if rows and after else None,
        prev_cursor=_cursor(rows[0], digest=digest, generation=g, forward=False) if rows and before else None,
        total=len(lines),
        set_aside=ctx.ws.set_aside_count(),
        clients=None if clients is None else clients[0],
        clients_more=None if clients is None else clients[1],
        total_changes=sum(1 for line in lines if line.outside is None),
    )


# -- changes.mark_reviewed (S0254) ------------------------------------------------------------------------------------

ChangeId = Annotated[str, Field(pattern=CHANGE_ID_PATTERN)]


class MarkReviewed(ChangeFilters, frozen=True, extra="forbid"):
    """Which changes to mark reviewed (the module's docstring): `change_ids` alone, or `through` with the list's
    filters and `skip_flagged`; and the call's `request_id` (S0307 fix round 1, F9: a repeat answers the first
    result)."""

    request_id: RequestId
    change_ids: list[ChangeId] | None = Field(default=None, min_length=1, max_length=MAX_MARKS)
    through: ChangeId | None = None
    account_match: Literal["exact", "subtree"] | None = Field(
        default=None, description="With through and account: exact (null) or subtree, as the list's."
    )
    skip_flagged: StrictBool | None = Field(
        default=None,
        description="With through: leave the changes that broke a reconciled balance (null: true). JSON true or false.",
    )

    @override
    def subtree(self) -> bool:
        return self.account_match == "subtree"

    def skips_flagged(self) -> bool:
        """Mark all leaves the flagged changes unless false is sent (round 1, RT F3)."""
        return self.skip_flagged is not False

    @model_validator(mode="after")
    def _one_shape(self) -> Self:
        if (self.change_ids is None) == (self.through is None):
            msg = "give change_ids, or through with the list's filters"
            raise ValueError(msg)
        # fix round 2 (V2-F1): every field but the shape's own may be null, so a generated client's body for ids
        # needs none of them; one sent non-null beside ids is refused
        if self.change_ids is not None and (
            self.filtering() or self.account_match is not None or self.skip_flagged is not None
        ):
            msg = "the filters, account_match and skip_flagged go with through, never with change_ids"
            raise ValueError(msg)
        return self


class MarkedReviewed(BaseModel, frozen=True, extra="forbid"):
    """How many of the changes chosen are reviewed now (marked by this call, or before it), how many could not be
    marked (their review mark cannot be written or read), and how many that broke a reconciled balance were left
    (`skip_flagged`)."""

    marked: int
    not_marked: int
    left_flagged: int


def _mark(ctx: OpContext, inp: MarkReviewed) -> MarkedReviewed:
    ctx.read()  # the answer's ledger_version
    listed = ctx.ws.changes(inp.entry)  # the list's scan, without the trail's lock (T4); fails closed as the list
    if isinstance(listed, DomainError):
        raise listed
    if inp.change_ids is not None:
        chosen = activity.mark_named(listed, inp.change_ids)
    else:
        through = inp.through
        if through is None:  # pragma: no cover (the model's rule: one of the two)
            raise error(ErrorCode.INTERNAL)
        chosen = activity.mark_through(listed, through, _filters(ctx, inp, listed), skip_flagged=inp.skips_flagged())
    if chosen is None:
        raise error(ErrorCode.CHANGE_NOT_FOUND)
    marks = ctx.ws.mark_reviewed(chosen.create, chosen.reviewed)  # counted under the lock (round 1, RT F2)
    return MarkedReviewed(marked=len(marks.marked), not_marked=len(marks.not_marked), left_flagged=chosen.left_flagged)


def _set_aside(ctx: OpContext, _inp: SetAsideCall) -> SetAside:
    ctx.read()
    moved = ctx.ws.set_aside_damaged()
    if isinstance(moved, DomainError):
        raise moved
    return SetAside(moved=moved)


APPLY: Final[Op[Any, Any]] = Op(
    name="changes.apply",
    version=1,
    kind="apply",
    scope="ledger",
    summary=(
        "Apply a plan a propose tool made, naming its plan_id and preview_hash, and the keys of its new ledger errors "
        "to save anyway. Each change is recorded with its reason in Finzytrack's Activity. Answers the "
        "change's id, its status and its link in the window; queued or pending: the save still runs, so "
        "call changes_get until it settles. A refusal's outcome: not_saved (this call saved nothing; retry with "
        "the same plan_id; if that answers not_applied, propose again), stale (propose it again) or "
        "unknown (it may be saved: never apply it again)."
    ),
    input=ApplyInput,
    output=Applied,
    errors=(
        ErrorCode.PLAN_EXPIRED,
        ErrorCode.PLAN_UNKNOWN,
        # S1052 round 1 (M-1): a claimed plan re-sent with another hash, or one this session saw confirmed
        # (`writes.plan_gone`), never `PREVIEW_STALE` ("nothing saved")
        ErrorCode.PLAN_ALREADY_CONFIRMED,
        ErrorCode.PLAN_NOT_PROPOSED_BY_CALLER,
        ErrorCode.PREVIEW_STALE,
        ErrorCode.ACK_REQUIRED,
        ErrorCode.ACK_UNEXPECTED,
        ErrorCode.UNPROMOTED_MUTATOR_ON_REAL_LEDGER,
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
        ErrorCode.TRAIL_RECORD_UNREADABLE,
        ErrorCode.CHANGE_NOT_FOUND,
        # S1008 (K2): an AI app's change counted before the claim (`app.workspaces.applies` step 2a)
        ErrorCode.AGENT_CHANGE_LIMIT,
        ErrorCode.AGENT_READ_ONLY,
        ErrorCode.AGENT_NO_KEY,
    ),
    run=_apply,
    use_for=("change.save",),
)

GET: Final[Op[Any, Any]] = Op(
    name="changes.get",
    version=1,
    kind="query",
    scope="trail",
    summary=(
        "What became of a change changes_apply answered: its status (queued, pending, applied, not_applied, unknown) "
        "and its record: who proposed and applied it, why, and what it changed."
    ),
    input=GetChange,
    output=ChangeAnswer,
    errors=(ErrorCode.CHANGE_NOT_FOUND,),
    run=_get,
    use_for=("change.status",),
    not_for=("change.history",),
)

LIST: Final[Op[Any, Any]] = Op(
    name=LIST_NAME,
    version=1,
    kind="query",
    scope="trail",
    summary=(
        "List the changes applied to the ledger, newest first, a page at a time: each with its status, who proposed "
        "and applied it, why and its net effect, and rows for files changed outside Finzytrack. Filter by account, "
        "time, client, kind, flagged, reviewed or entry (each field says how). total counts rows, total_changes the "
        "changes among them. The first page also lists the client names in the whole trail (clients)."
    ),
    input=ListChanges,
    output=ActivityPage,
    errors=(
        ErrorCode.TRAIL_UNREADABLE,
        ErrorCode.TRAIL_RECORDS_DAMAGED,
        ErrorCode.CURSOR_STALE,
        ErrorCode.CURSOR_MISMATCH,
    ),
    run=_list,
    use_for=("change.history",),
    not_for=("change.status",),
)

SET_ASIDE: Final[Op[Any, Any]] = Op(
    name="changes.set_aside_damaged",
    version=1,
    kind="stage",
    scope="ledger",
    summary=(
        "Move the damaged change records out of Finzytrack's activity list into its set-aside folder (nothing is "
        "deleted), so the list and saving work again. Use it when changes_list answers TRAIL_RECORDS_DAMAGED or "
        "changes_apply TRAIL_RECORD_UNREADABLE. Answers how many changes had records moved."
    ),
    input=SetAsideCall,
    output=SetAside,
    errors=(ErrorCode.TRAIL_UNREADABLE, ErrorCode.TRAIL_SET_ASIDE_FAILED, ErrorCode.REQUEST_ID_REUSED),
    run=_set_aside,
    declared_writes="trail",  # S1057 (BL-1043): it changes the change log only
    use_for=("change.records_damaged",),
)

MARK_REVIEWED: Final[Op[Any, Any]] = Op(
    name="changes.mark_reviewed",
    version=1,
    kind="stage",
    scope="ledger",
    summary=(
        "Mark changes in Finzytrack's activity list as reviewed: the changes named, or those the list's filters "
        "select at or before a change (through), leaving those that broke a reconciled balance when asked. The "
        "window only: no AI caller may mark a change reviewed."
    ),
    input=MarkReviewed,
    output=MarkedReviewed,
    errors=(
        ErrorCode.CHANGE_NOT_FOUND,
        ErrorCode.TRAIL_UNREADABLE,
        ErrorCode.TRAIL_RECORDS_DAMAGED,
        ErrorCode.REQUEST_ID_REUSED,
    ),
    run=_mark,
    declared_writes="trail",  # S1057 (BL-1043): it changes the change log only
    agents=False,
)


class SaveGuardAnswer(BaseModel, frozen=True, extra="forbid"):
    """The promotion guard's facts for this workspace (S1073; `WorkspaceApplies.save_guard`)."""

    test_copy: bool = Field(
        description=(
            "Whether the workspace carries the test-copy mark: then a writer not promoted saves too, but only inside "
            "the copy's folder."
        )
    )
    promoted: list[str] = Field(description="The writers promoted for real ledgers (mutator ids), sorted.")


def _save_guard(ctx: OpContext, _inp: NoInput) -> SaveGuardAnswer:
    ctx.read()
    g = ctx.ws.save_guard()
    return SaveGuardAnswer(test_copy=g.test_copy, promoted=sorted(g.promoted))


SAVE_GUARD: Final[Op[Any, Any]] = Op(
    name="changes.save_guard",
    version=1,
    kind="query",
    scope="ledger",
    summary="Whether this workspace is a test copy and which writers may save a real ledger (the window's only).",
    input=NoInput,
    output=SaveGuardAnswer,
    errors=(),
    run=_save_guard,
    agents=False,  # an AI app's apply names a refused writer (UNPROMOTED_MUTATOR_ON_REAL_LEDGER)
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (APPLY, GET, LIST, SET_ASIDE, MARK_REVIEWED, PROPOSE_UNDO, SAVE_GUARD)
