"""The activity trail's records and its port (S0238; `design/specs/shared-layer.md` §3.1, §3.2; ADR-0073 decision 3:
every applied change set is recorded; ADR-0017: machine-local; INV-13, INV-22).

**Two records per change**, each written once and never rewritten (the adapter,
`app.platform.adapters.trail_files`, refuses an existing name):

- **pending** (`PendingRecord`), written in the save job after the plan is taken and **before** the save: who
  proposed and who applied the change, why (the proposer's bound reason, untrusted, and Finzytrack's summary), what
  (the operation, the mutator, per file its path, SHA-256 before and after, its splices and its diff; the entries it
  adds, changes or removes and the accounts it touched, D3; the net effect with the accounts' kinds; the acknowledged
  errors; the reconciled balances it breaks, S0239, or null when its plan was made with no guard; the changes it
  undoes), from which outside files, the plan's id and hash, and the save's
  journal tag `<session>-<job>` (how settling at open finds the save's journal entry, S0259,
  `app.workspaces.settling`, and how the trim tells a change of this session, S0244).
  A failed pending write refuses the apply: nothing is saved without its record (§2.4 item 4);
- **outcome** (`OutcomeRecord`), written at the job's end, `applied` or `not_applied` (with the code that said so), or
  at the next open by settling (S0259) when the save's journal entry proves one. An `unknown` ending (the save could
  not tell: never guessed, INV-22) writes none since S0259, so it can be settled; the codec still reads an `unknown`
  outcome, which an earlier build may have written.

**The codec** is strict both ways: `encode_*` writes one JSON object (keys sorted, ASCII): a pending record in format 3
(`PENDING_FORMAT`, S1006), an outcome in format 1 (`OUTCOME_FORMAT`), the only formats this build writes (INV-17);
`decode_*` reads **by version** (S0256, S-U2 U2-1, T1): the `format` (an integer, at least 1) is read first, then
- a known format strictly: the record, or `Unreadable` for anything else (another kind, a missing or extra key, a
  value of another type, a change id outside `CHANGE_ID`), so a torn or foreign file is read as "cannot tell", never
  as a status. **Format 1** (pending) is read as before, with format 2's fields None (not kept) and its entries
  `added` (format 1 listed added entries only: S0235's "exact or absent"); its `undo_of`, when set, is `undoes` of
  that one change. **Format 2** adds `undoes` (the changes it undoes, S-W2's; empty today), each entry's `change` and
  `old` (a changed entry's earlier values, only those that changed: BL-0401's record half; `old` is there exactly for
  a changed entry), `diff` (per file, the hunks the proposal showed, `app.workspaces.diff.hunks` of the plan's files),
  `acknowledged_errors` (each new error saved anyway with its type, message, account and date) and `account_kinds`
  (each account of the net effect and of the broken balances with its canonical kind from the mirror the propose
  read, ADR-0024);
  **Format 3** (S1006, K1c; `design/specs/verticals/S-K-ai-app-keys.md` §10) is format 2 with a `key` in each caller
  (`proposer`, `applier`): the AI app's key id (`agent_keys.ID_PATTERN`), or null; only an `agent` may hold one, and
  `client` is then the key's name at the change. A format 1-2 caller reads with `key` None and the name the app
  claimed (design §11: "Undo recent changes" cannot find them). A format-2 build reads a format-3 record as `Newer`
  (its envelope is format 2's). Since S1035 a caller of every format is read, and format 3's written, by the one
  caller codec the session store shares (`app.platform.callers.caller_json`, `caller_of`; the bytes unchanged);
- a format above the newest this build reads: **`Newer`** when the record holds the envelope every format keeps
  (the file's own `kind`, its `change_id`, an `at` with an instant in UTC, and for a pending record a `seq` as format
  1's), whatever else it holds; else `Unreadable`. The envelope, the size bound (`MAX_RECORD_BYTES`) and the pair's
  order (the pending record first, the outcome after) are the contract every later format keeps. A newer record is
  never damaged (`damaged`), never moved (`set_aside_names`), never trimmed (`trimmed`), and it holds its place
  (`seq`) for numbering; the list shows it by its time.
The record's texts (paths, accounts, payees, the reason, a caller's claimed name, an error's message) are the
ledger's or the caller's: the operations mark them untrusted on the wire. Every text a known format reads (`_str`) is
text UTF-8 can write: a lone surrogate, which JSON's escape carries, makes the record `Unreadable` (S0297, BL-0490).
No record Finzytrack writes holds one (the HTTP edge and the MCP edge refuse one in any input, the engine's texts are
decoded file text, and the writer refuses a record it could not read back), and the undo's request could not send it
nor an answer encode it. Stated limit (S0239 round 1, V3):
`breaks_reconciled` became a required key of format 1 in S0239, and `seq` in S0240 round 1, so a pending record
written before them reads `Unreadable` (`unknown`); none exists outside tests (no workspace is a test copy before M3,
and nothing was promoted before S0281, long after both). The golden fixtures of each format are `corpora/trail/`
(EP-14).

**Names.** A workspace key names a folder: `NAME` (`[0-9a-z][0-9a-z-]{0,63}`, `valid_name`), so no key can name
another path (`..`, `/`, a dot file). A change id names a file and has the shape of the ids the app makes, a uuid7 in
lower-case hex (`CHANGE_ID`, `valid_change_id`; S0240 round 1, RT-3: a name planted in the folder never reaches an
agent as a change id, and the writer refuses any other id, so no record is written that the list would not find).
Both are asked on every write, read and scan.

**The bound** (S0244, BL-0410; owner, 2026-12-05: "1000 changes, 256 MB (Recommended)"; shared-layer §3.2): the trail
keeps its newest `TrailPolicy.max_changes` changes and at most `TrailPolicy.max_bytes` of records (both settings,
INV-10). `trimmed` chooses, from what the scan read (`trim_facts`), which changes go: the newest run of changes by
place (`seq`, never the clock) that fits both bounds is kept, the newest always, and every older change goes, oldest
first, except a change of this session (its save's record name `<session>-<job>` carries this session's id), which
is never deleted (S0238 round 2, R2-2: a repeat apply of a plan this session issued answers `not_applied` when its
change has no record, so a trimmed change of this session would be a false "not saved"). A trail that is not read
whole (a record that cannot be read, an outcome alone, a review marker that cannot be told) is never trimmed: a
damaged record until the set-aside moves it (S0240); a marker that cannot be told for good (the set-aside never moves
a marker alone; only another program or a disk fault makes one, ADR-0062: stated). The adapter deletes in the
order a power loss cannot undo (`TrailStore.trim`). **An AI's change waiting for a look** (S0317, data-safety red team
RT-1; ADR-0076 decision 4, S-U2 D2): the kept run reaches back past the bound to the oldest change an agent or the
assistant saved (or may have saved) that broke a reconciled balance and is not reviewed, unless the window's applied
undo undid it (S0310), so such a change stays in Activity and on the band until a person looks; the run stays whole
(every kept change keeps every later one beside it, for the undo's chain and the outside rows). Stated: meanwhile the
trail may pass its bound; an AI's change that broke nothing may be trimmed unreviewed, as any old change; and a
change whose window undo is followed by a newer Finzytrack's record is trimmed though the band, which cannot tell
whether it is undone, still flags it (S0317 verifier V2-F2, BL-0530; a downgrade only).

**The review mark** (S0254, S-U2 U2-3, D1): a third, empty file per change, `<change_id>.reviewed`, made only by
`changes.mark_reviewed` from the window (`TrailStore.mark_reviewed`), never rewritten; the scan tells it `reviewed`
(a regular file), and the list adds the changes the window applied (`app.changes.activity.reviewed_of`). It holds no
byte, so it is never synced as a file: a marker a crash loses before its folder's sync only shows its change "Not
reviewed" again, the safe direction.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Final, Literal, Protocol, cast

from app.domain.accounts import KINDS as ACCOUNT_KINDS
from app.domain.accounts import AccountKind
from app.domain.money import PLAIN_NOTATION
from app.platform.callers import BadCaller, Caller, caller_json, caller_of, is_ai_caller
from app.platform.engine import OLD_FIELDS as ENGINE_OLD_FIELDS
from app.platform.engine import PreviewDelta, PreviewEntry, PreviewPosting, PreviewSplice
from app.platform.plans import BrokenBalance, SourceFile

__all__ = [
    "CHANGE_ID",
    "CHANGE_ID_PATTERN",
    "MAX_RECORD_BYTES",
    "MAX_SEQ",
    "OLD_FIELDS",
    "OUTCOME_FORMAT",
    "PENDING_FORMAT",
    "AckedError",
    "EntryChange",
    "Newer",
    "OldValues",
    "OutcomeRecord",
    "PendingRecord",
    "RecordedDiff",
    "RecordedFile",
    "ReviewMarks",
    "ScannedChange",
    "Settled",
    "TrailEntry",
    "TrailPolicy",
    "TrailRead",
    "TrailStore",
    "TrailUnavailableError",
    "TrimFacts",
    "Unreadable",
    "accounts_of",
    "damaged",
    "decode_outcome",
    "decode_pending",
    "encode_outcome",
    "encode_pending",
    "is_damaged",
    "is_newer",
    "is_passing",
    "set_aside_names",
    "trim_facts",
    "trimmed",
    "valid_change_id",
    "valid_name",
]

PENDING_FORMAT: Final = 3
"""The newest pending record this build reads, and the only one it writes (S0256; S1006; INV-17)."""
OUTCOME_FORMAT: Final = 1
"""The newest outcome record this build reads, and the only one it writes."""
NAME: Final = re.compile(r"[0-9a-z][0-9a-z-]{0,63}")
CHANGE_ID_PATTERN: Final = r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
CHANGE_ID: Final = re.compile(CHANGE_ID_PATTERN)
MAX_SEQ: Final = 10**18
"""A change's place (`seq`) is below this: written as 18 fixed-width digits in the list's keys (S0240 round 2)."""
MAX_RECORD_BYTES: Final = 32 * 1024 * 1024
"""The largest record written or read (about 1 KB per entry, shared-layer §3.2: a 1000-entry import is about 1 MB). A
larger pending record refuses the apply (`TRAIL_UNAVAILABLE`, nothing saved): a stated limit."""

Settled = Literal["applied", "not_applied", "unknown"]
"""What an outcome record says of its change (a plain alias: `app.workspaces.applies.Status` is built on it)."""
SETTLED: Final[frozenset[str]] = frozenset({"applied", "not_applied", "unknown"})
"""`Settled`'s values (written out for the globals check; `tests/architecture/test_one_caller.py` holds them equal)."""

# S0238 round 1 (SF2), simplified in round 2 (R2-1, F5: a second Beancount grammar refused records Finzytrack writes
# from valid ledgers): the sidecar judges no Beancount syntax here. A flag and a commodity are read as text with no
# control or separator character and are `UntrustedText` on the wire (`app.changes.operations`); the fields that reach
# an agent bare keep our own shapes: SHA-256 digests in lower-case hex, a real calendar date, an amount in the wire's
# plain notation (`app.domain.money.PLAIN_NOTATION`, no digit cap: a sum may pass 64 digits)
HEX64: Final = re.compile(r"[0-9a-f]{64}")
DATE: Final = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
AMOUNT: Final = re.compile(PLAIN_NOTATION)


def valid_name(name: str) -> bool:
    """A workspace key that may name a trail folder (the module's docstring)."""
    return NAME.fullmatch(name) is not None


def valid_change_id(change_id: str) -> bool:
    """A change id that may name a trail file: a uuid7's shape (the module's docstring)."""
    return CHANGE_ID.fullmatch(change_id) is not None


class TrailUnavailableError(Exception):
    """The trail could not write a record (a folder or file call failed, a link in the way, a name taken, the app
    folder replaced, an app folder on a network share on Windows: `ENOTSUP`, S0246). `errno_name`: the system's word,
    for the log (never a path, INV-23)."""

    def __init__(self, errno_name: str) -> None:
        super().__init__(errno_name)
        self.errno_name = errno_name


@dataclass(frozen=True, slots=True)
class RecordedFile:
    """One file a change writes: its path as the ledger names it, the SHA-256 of its bytes before and after the change,
    and the splices made in it (code points of the decoded texts)."""

    path: str
    pre_sha: str
    post_sha: str
    splices: tuple[PreviewSplice, ...]


type EntryChange = Literal["added", "changed", "removed"]
OLD_FIELDS: Final[tuple[str, ...]] = ENGINE_OLD_FIELDS
"""The fields of an entry whose earlier values a changed entry keeps (format 2), in the order the record names them
(the protocol's, v6: one list, S0268)."""


@dataclass(frozen=True, slots=True)
class OldValues:
    """A changed entry's earlier values (format 2; BL-0401's record half): `fields` names the fields that changed, in
    `OLD_FIELDS`' order, never none; only those hold a value here (the others keep their defaults and are not written).
    So a payee that was none is `fields` with "payee" and `payee` None, never confused with a payee that did not
    change."""

    fields: tuple[str, ...]
    date: str | None = None
    flag: str | None = None
    payee: str | None = None
    narration: str | None = None
    tags: tuple[str, ...] = ()
    links: tuple[str, ...] = ()
    postings: tuple[PreviewPosting, ...] = ()


@dataclass(frozen=True, slots=True)
class TrailEntry:
    """An entry a change adds, changes or removes, as its record holds it: the entry's fields (as `PreviewEntry`), what
    the change did to it, and for a changed entry its earlier values (`old`; None for an added or a removed entry).
    A format-1 record lists only added entries (S0235: "exact or absent"), so each reads `added`."""

    key_digest: str
    content_hash: str | None
    date: str
    flag: str
    payee: str | None
    narration: str
    tags: tuple[str, ...]
    links: tuple[str, ...]
    postings: tuple[PreviewPosting, ...]
    change: EntryChange = "added"
    old: OldValues | None = None

    @classmethod
    def added(cls, e: PreviewEntry) -> TrailEntry:
        """An entry the plan adds (protocol v3's entries are the added ones)."""
        return cls(e.key_digest, e.content_hash, e.date, e.flag, e.payee, e.narration, e.tags, e.links, e.postings)

    @classmethod
    def of(cls, e: PreviewEntry) -> TrailEntry:
        """An entry as the preview listed it (protocol v6, S0268): what the plan does to it, and a changed entry's
        values before, carried as they are."""
        o = e.old
        old = (
            None
            if o is None
            else OldValues(
                o.changed, o.date, o.flag, o.payee, o.narration, o.tags or (), o.links or (), o.postings or ()
            )
        )
        return cls(
            e.key_digest,
            e.content_hash,
            e.date,
            e.flag,
            e.payee,
            e.narration,
            e.tags,
            e.links,
            e.postings,
            e.change,
            old,
        )


@dataclass(frozen=True, slots=True)
class RecordedDiff:
    """One file's change as the proposal showed it (format 2): its path and its unified-diff hunks
    (`app.workspaces.diff.hunks`), each one string."""

    path: str
    hunks: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AckedError:
    """A new ledger error the change was saved with (format 2; ADR-0067: the user saved anyway): its key (as in
    `acknowledged`), Beancount's type and message, and the account and date of the entry it names, when it has them."""

    key: str
    type: str
    message: str
    account: str | None
    date: str | None


@dataclass(frozen=True, slots=True)
class PendingRecord:
    """The record written before the save (the module's docstring; shared-layer §3.1). The last four fields are format
    2's (S0256): None when the record is format 1, which kept none of them; a record this build writes holds all
    four."""

    change_id: str
    at: datetime
    workspace: str
    lineage: str
    proposer: Caller
    applier: Caller
    reason: str | None
    summary: str
    op: str
    mutator: str
    files: tuple[RecordedFile, ...]
    entries: tuple[TrailEntry, ...] | None
    accounts: tuple[str, ...]
    net_effect: tuple[PreviewDelta, ...]
    acknowledged: tuple[str, ...]
    source_files: tuple[SourceFile, ...]
    plan_id: str
    preview_hash: str
    journal_tag: str
    seq: int
    """The change's place in the workspace's trail (S0240 round 1, the orchestrator's ruling on V2): one more than the
    highest the trail held when its save job numbered it (the jobs run one at a time), so the list orders changes as
    they were saved, never by the clock (which can step back). At least 1."""
    breaks_reconciled: tuple[BrokenBalance, ...] | None = None
    """The reconciled balances the change breaks (S0239; the plan's, `app.ops.guard`); None: its plan was unchecked."""
    undoes: tuple[str, ...] | None = None
    """The changes this change undoes (empty: none; S-W2 fills it). A format-1 record's `undo_of`, when set, reads as
    that one change; None: a format-1 record with none."""
    diff: tuple[RecordedDiff, ...] | None = None
    """Per file, the hunks the proposal showed."""
    acknowledged_errors: tuple[AckedError, ...] | None = None
    """The new errors the change was saved with, each with its texts."""
    account_kinds: tuple[tuple[str, AccountKind], ...] | None = None
    """The canonical kind (ADR-0024) of each account of the net effect and the broken balances, as the mirror the
    propose read gave it, by account name in code point order; an account the mirror gave no kind is not listed."""

    def kind_of(self, account: str) -> AccountKind | None:
        """The account's kind as the record holds it (None: not kept, or no kind known)."""
        for name, kind in self.account_kinds or ():
            if name == account:
                return kind
        return None


@dataclass(frozen=True, slots=True)
class Newer:
    """A record written by a newer Finzytrack (S0256; S-U2 T1): its `format` is above the newest this build reads, and
    it holds the envelope every format keeps (`kind`, `change_id`, `at`, and a pending record's `seq`). Only the
    envelope is read: it is never damaged, never set aside, never trimmed, and it holds its change's place (`seq`;
    None for an outcome)."""

    format: int
    at: datetime
    seq: int | None


@dataclass(frozen=True, slots=True)
class OutcomeRecord:
    """The record written at the job's end: what the save did (`code`: the registry code that said "not saved", None
    otherwise)."""

    change_id: str
    at: datetime
    status: Settled
    code: str | None


@dataclass(frozen=True, slots=True)
class Unreadable:
    """A record file that is there but cannot be read as a record. `passing` False: it is **damaged** (torn or foreign
    bytes, too large, not a regular file, a link); True: reading it failed for a reason that may pass (no descriptor
    left, a permission, an I/O error), so it is never called damaged nor set aside (S0240 round 4, V4-1)."""

    passing: bool = False


type Read[T] = T | Unreadable | None


@dataclass(frozen=True, slots=True)
class TrailRead:
    """What the trail holds for one change: each record, `Newer` (written by a newer Finzytrack), `Unreadable`, or
    None when there is none; and (S0263 fix round 1, verifier V2) its review marker as the scan tells it
    (`ScannedChange.reviewed`): True when a regular file is listed under its exact name, False when none is, None when
    the name holds something else or the folder cannot be opened or listed. It defaults to None (fix round 2,
    verifier R2-F1): a read that does not tell the marker never says "not reviewed"."""

    pending: PendingRecord | Newer | Unreadable | None
    outcome: OutcomeRecord | Newer | Unreadable | None
    reviewed: bool | None = None


@dataclass(frozen=True, slots=True)
class ScannedChange:
    """One change the trail's scan found (S0240, `changes.list`): a change id with at least one record file, each
    record as `TrailRead` holds it; `reviewed`, its review marker (`<change_id>.reviewed`, shared-layer §3.2): True
    when it is there as a file, False when it is not there, None when the name holds something else or cannot be
    told."""

    change_id: str
    pending: PendingRecord | Newer | Unreadable | None
    outcome: OutcomeRecord | Newer | Unreadable | None
    reviewed: bool | None
    size: int = 0
    """The bytes of the change's records read (S0244: the trim's byte bound); a record not read counts nothing."""


def is_damaged(r: object) -> bool:
    """A record read as damaged (`Unreadable` and not `passing`)."""
    return isinstance(r, Unreadable) and not r.passing


def is_passing(r: object) -> bool:
    """A record whose read failed for a reason that may pass."""
    return isinstance(r, Unreadable) and r.passing


def is_newer(c: ScannedChange | TrailRead) -> bool:
    """Whether a record of the change was written by a newer Finzytrack (S0256): such a change is never damaged by
    that record, never set aside for it and never trimmed."""
    return isinstance(c.pending, Newer) or isinstance(c.outcome, Newer)


def damaged(c: ScannedChange) -> bool:
    """Whether a change has a damaged record (S0240 round 3, the owner's "Atomic + way out now"; round 4, V4-1): its
    pending or its outcome record is damaged, or its outcome is there with no pending record (the writer makes the
    pending record first, so only damage leaves an outcome alone). A read that failed for a passing reason is not
    damage, and neither is a record of a newer format (`Newer`, S0256). The pair's order is part of every format's
    contract, so an outcome alone is damage whatever its format, and a newer outcome beside a damaged pending record
    moves with it (left alone it would refuse the list and stop the trim for good). The list is refused while one is
    in the trail, and `changes.set_aside_damaged` moves the damaged records (`set_aside_names`), checked again at the
    move (`TrailStore.set_aside`)."""
    return is_damaged(c.pending) or is_damaged(c.outcome) or (c.pending is None and c.outcome is not None)


def set_aside_names(c: ScannedChange) -> tuple[Literal["pending", "outcome", "marker"], ...]:
    """Which files of a change the set-aside moves (S0240 round 4; owner, 2026-12-05: "Move only damaged records
    (Recommended)"): a damaged pending record, with its outcome and review marker (both left without their pending
    record); a damaged outcome beside a readable pending record alone (the pending record stays: its change reads
    `unknown` and keeps its place); an outcome with no pending record, with its marker. Nothing when the change is not
    `damaged` or a record of it failed to read for a passing reason (never moved on a guess)."""
    if not damaged(c) or is_passing(c.pending) or is_passing(c.outcome):
        return ()
    if is_damaged(c.pending):
        return ("pending", "outcome", "marker")
    if c.pending is None:
        return ("outcome", "marker")
    return ("outcome",)


@dataclass(frozen=True, slots=True)
class ReviewMarks:
    """What a batch of review marks did (S0254, `changes.mark_reviewed`): the changes reviewed now (a marker made by the
    batch, or one there before, or a change already reviewed by rule), and those it could not mark (a name of another
    kind, a marker the system refused). A change that has left the trail is in neither."""

    marked: tuple[str, ...]
    not_marked: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class TrailPolicy:
    """The trail's bound (S0244; owner, 2026-12-05: "1000 changes, 256 MB (Recommended)"): settings with desktop
    defaults (INV-10). A bound that keeps no change is refused: the newest change is always kept."""

    max_changes: int = 1000
    max_bytes: int = 256_000_000

    def __post_init__(self) -> None:
        if self.max_changes < 1 or self.max_bytes < 0:
            msg = "the trail's bound must keep at least one change and no negative size"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class TrimFacts:
    """What the trim needs of one scanned change, so a scan holds no record (`trim_facts`): its place and its save's
    record name (None unless `whole`; a newer record's name is not read), its records' bytes, whether every file of it
    was read, and whether a record of it is newer (S0256: never deleted). S0317 (data-safety red team RT-1): `look`, an
    AI's change that broke a reconciled balance, may have been saved and is not reviewed (it waits for a person's look:
    S-U2 D2); `clears`, the changes this one undoes when it is an undo the window applied and saved (a person's undo
    clears the flag, S0310)."""

    change_id: str
    seq: int | None
    size: int
    whole: bool
    tag: str | None
    newer: bool = False
    look: bool = False
    clears: tuple[str, ...] = ()


def trim_facts(c: ScannedChange) -> TrimFacts:
    """`c` as the trim sees it: whole when its pending record reads (in a format this build knows, or as `Newer` with
    its place), its outcome reads or is not there, and its review marker can be told (anything else is never the
    trim's: the module's docstring)."""
    whole = (
        isinstance(c.pending, PendingRecord | Newer)
        and (c.outcome is None or isinstance(c.outcome, OutcomeRecord | Newer))
        and c.reviewed is not None
    )
    if whole and isinstance(c.pending, PendingRecord):
        p = c.pending
        saved = c.outcome is None or (isinstance(c.outcome, OutcomeRecord) and c.outcome.status != "not_applied")
        look = is_ai_caller(p.applier) and c.reviewed is False and bool(p.breaks_reconciled) and saved
        applied = isinstance(c.outcome, OutcomeRecord) and c.outcome.status == "applied"
        clears = (p.undoes or ()) if not is_ai_caller(p.applier) and applied else ()
        return TrimFacts(c.change_id, p.seq, c.size, True, p.journal_tag, is_newer(c), look, clears)
    if whole and isinstance(c.pending, Newer):
        return TrimFacts(c.change_id, c.pending.seq, c.size, True, None, True)
    return TrimFacts(c.change_id, None, c.size, False, None, is_newer(c))


def trimmed(facts: Sequence[TrimFacts], policy: TrailPolicy, session: str) -> tuple[str, ...] | None:
    """The changes the trim deletes, oldest first (the module's docstring); None when a change is not read whole
    (nothing is deleted then)."""
    if not all(f.whole and f.seq is not None for f in facts):
        return None
    newest_first = sorted(facts, key=lambda f: (f.seq or 0, f.change_id), reverse=True)
    cleared = {c for f in facts for c in f.clears}
    waiting = [i for i, f in enumerate(newest_first) if f.look and f.change_id not in cleared]
    keep_to = max(waiting, default=-1)  # S0317 (RT-1): the run reaches back to the oldest change waiting for a look
    kept, size = 0, 0
    for i, f in enumerate(newest_first):
        if i > keep_to and kept >= 1 and (kept >= policy.max_changes or size + f.size > policy.max_bytes):
            break
        kept += 1
        size += f.size
    ours = session + "-"
    gone = [f for f in newest_first[kept:] if not (f.newer or (f.tag or "").startswith(ours))]
    return tuple(f.change_id for f in reversed(gone))


class TrailStore(Protocol):
    """The trail's port (shared-layer §2.2: `platform/trail.py`); the adapter is `trail_files.TrailFiles`."""

    def write_pending(self, workspace: str, record: PendingRecord) -> None:
        """Create the pending record durably, or raise `TrailUnavailableError` (nothing of it left readable)."""
        ...

    def write_outcome(self, workspace: str, record: OutcomeRecord) -> None:
        """Create the outcome record durably, or raise `TrailUnavailableError`."""
        ...

    def read(self, workspace: str, change_id: str) -> TrailRead:
        """The change's records as they are on disk now (never raises for a record: `Unreadable`)."""
        ...

    def scan[T](self, workspace: str, keep: Callable[[ScannedChange], T]) -> tuple[T, ...] | Unreadable:
        """Every change of the workspace's trail, each handed to `keep` as it is read (so only what `keep` answers is
        held: one record's bytes at a time), in change id order; `()` when the trail has no folder; `Unreadable` when
        a folder that is there cannot be opened or listed (S0240: never a shorter list, S0238 round 1's V1)."""
        ...

    def set_aside(self, workspace: str, change_ids: tuple[str, ...]) -> int:
        """Read each named change again and move the files `set_aside_names` names out of the trail into its
        set-aside folder; a change that reads whole now, or whose read failed for a passing reason, is left. Answers
        how many changes it moved files of; raises `TrailUnavailableError` when a folder cannot be opened or a move
        fails (each file moved before that stays moved; nothing is deleted). S0240 rounds 3 and 4."""
        ...

    def set_aside_count(self, workspace: str) -> int | None:
        """How many changes have a record in the set-aside folder (0: none, or no folder); None when it cannot be
        told (S0240 round 4: changes, not folders)."""
        ...

    def set_aside_holds(self, workspace: str, change_id: str) -> bool | None:
        """Whether the set-aside folder holds a record of the change (None: cannot be told; S0240 round 4)."""
        ...

    def mark_reviewed(self, workspace: str, change_ids: tuple[str, ...], reviewed: tuple[str, ...] = ()) -> ReviewMarks:
        """Make each change of `change_ids` its review marker `<change_id>.reviewed`, empty, created once without
        following a link, and sync the folder once after the batch (S0254; S-U2 B.2 item 3, T4); `reviewed` names
        changes reviewed by rule (the window applied them: no marker needed), only counted. Only a change whose pending
        record is in the folder now is counted or gets a marker (one that left the trail is in neither answer). An
        existing entry is already reviewed only when it is a regular file listed under the marker's exact name; any
        other entry, or a create the system refuses, is not marked. A marker made when the folder's sync then fails is
        answered as read back. Called only under the trail's lock. Raises `TrailUnavailableError` when the folder cannot
        be opened for writing or listed (nothing made); no record is ever opened, moved or removed."""
        ...

    def trim(self, workspace: str, change_ids: tuple[str, ...]) -> tuple[int, int]:
        """Delete every record of the named changes and the leftover temporary files `<record>.part` (S0244): the
        outcomes and review markers first, the folder synced, then the pending records, the folder synced, so a stop
        or a power loss leaves a pending record alone (`unknown`), never an outcome alone (damaged). Called only under
        the trail's lock, so no record is being written. Answers how many changes and how many temporary files went;
        raises `TrailUnavailableError` when the folder cannot be opened or listed, or a record cannot be deleted or
        the folder synced before the pending records go (no pending record is deleted then)."""
        ...


def accounts_of(
    entries: Iterable[PreviewEntry | TrailEntry] | None, net_effect: tuple[PreviewDelta, ...]
) -> tuple[str, ...]:
    """The accounts a change touched (D3): every account of its entries' postings (a changed entry's postings before
    too, protocol v6: an account renamed away is touched) and of its net effect, each once, sorted by code point."""
    names = {d.account for d in net_effect}
    for e in entries or ():
        names.update(p.account for p in e.postings)
        if e.old is not None:
            names.update(p.account for p in e.old.postings or ())
    return tuple(sorted(names))


# -- the codec --------------------------------------------------------------------------------------------------------


def _encode(value: Mapping[str, object]) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def _posting(p: PreviewPosting) -> dict[str, object]:
    return {"account": p.account, "amount": p.amount, "commodity": p.commodity}


def _old(o: OldValues) -> dict[str, object]:
    every: dict[str, object] = {
        "date": o.date,
        "flag": o.flag,
        "payee": o.payee,
        "narration": o.narration,
        "tags": list(o.tags),
        "links": list(o.links),
        "postings": [_posting(p) for p in o.postings],
    }
    return {k: every[k] for k in o.fields}


def _entry(e: TrailEntry) -> dict[str, object]:
    return {
        "change": e.change,
        "old": None if e.old is None else _old(e.old),
        "key_digest": e.key_digest,
        "content_hash": e.content_hash,
        "date": e.date,
        "flag": e.flag,
        "payee": e.payee,
        "narration": e.narration,
        "tags": list(e.tags),
        "links": list(e.links),
        "postings": [_posting(p) for p in e.postings],
    }


def encode_pending(r: PendingRecord) -> bytes:
    """The record as format 3, the only format this build writes (INV-17; S1006). `ValueError` for a record that holds
    none of format 2's fields (one read from a format-1 record): a bug of ours, never written as format 1 or with
    nulls. A record read from format 2 is written as format 3 with each caller's `key` null (it had none)."""
    if r.undoes is None or r.diff is None or r.acknowledged_errors is None or r.account_kinds is None:
        msg = "a pending record is written in format 3 only, with every field of format 2 and 3"
        raise ValueError(msg)
    return _encode(
        {
            "format": PENDING_FORMAT,
            "kind": "pending",
            "change_id": r.change_id,
            "at": r.at.isoformat(),
            "workspace": r.workspace,
            "lineage": r.lineage,
            "proposer": caller_json(r.proposer),
            "applier": caller_json(r.applier),
            "reason": r.reason,
            "summary": r.summary,
            "op": r.op,
            "mutator": r.mutator,
            "target": "ledger",
            "files": [
                {
                    "path": f.path,
                    "pre_sha": f.pre_sha,
                    "post_sha": f.post_sha,
                    "splices": [
                        {"start": s.start, "end": s.end, "old": s.old, "new": s.new, "at": s.at} for s in f.splices
                    ],
                }
                for f in r.files
            ],
            "entries": None if r.entries is None else [_entry(e) for e in r.entries],
            "accounts": list(r.accounts),
            "net_effect": [{"account": d.account, "commodity": d.commodity, "delta": d.delta} for d in r.net_effect],
            "account_kinds": dict(r.account_kinds),
            "acknowledged": list(r.acknowledged),
            "acknowledged_errors": [
                {"key": e.key, "type": e.type, "message": e.message, "account": e.account, "date": e.date}
                for e in r.acknowledged_errors
            ],
            "source_files": [{"path": f.path, "sha256": f.sha256} for f in r.source_files],
            "plan_id": r.plan_id,
            "preview_hash": r.preview_hash,
            "journal_tag": r.journal_tag,
            "seq": r.seq,
            "undoes": list(r.undoes),
            "diff": [{"path": d.path, "hunks": list(d.hunks)} for d in r.diff],
            "breaks_reconciled": None
            if r.breaks_reconciled is None
            else [
                {
                    "key": b.key,
                    "account": b.account,
                    "date": b.date,
                    "commodity": b.commodity,
                    "expected": b.expected,
                    "actual": b.actual,
                    "off_by": b.off_by,
                }
                for b in r.breaks_reconciled
            ],
        }
    )


def encode_outcome(r: OutcomeRecord) -> bytes:
    return _encode(
        {
            "format": OUTCOME_FORMAT,
            "kind": "outcome",
            "change_id": r.change_id,
            "at": r.at.isoformat(),
            "status": r.status,
            "code": r.code,
        }
    )


class _Bad(Exception):
    """A value that is not the record's shape (caught by `decode_*`: `Unreadable`)."""


def _obj(v: object, keys: frozenset[str]) -> dict[str, object]:
    if not isinstance(v, dict) or frozenset(cast("dict[str, object]", v)) != keys:
        raise _Bad
    return cast("dict[str, object]", v)


def _str(v: object) -> str:
    """A text: one UTF-8 can write. JSON's escape can carry a lone surrogate (`"\\ud800"`), which no record Finzytrack
    writes holds (both input edges refuse one, the engine's texts are decoded file text), the undo's request could not
    send and no answer could encode: the record is damaged (S0297, BL-0490; S0281 round 2 F1)."""
    if not isinstance(v, str):
        raise _Bad
    if not v.isascii():
        try:
            v.encode("utf-8")
        except UnicodeEncodeError:
            raise _Bad from None
    return v


def _opt_str(v: object) -> str | None:
    return None if v is None else _str(v)


def _int(v: object) -> int:
    if not isinstance(v, int) or isinstance(v, bool):
        raise _Bad
    return v


def _list(v: object) -> list[object]:
    if not isinstance(v, list):
        raise _Bad
    return cast("list[object]", v)


def _strs(v: object) -> tuple[str, ...]:
    return tuple(_str(x) for x in _list(v))


def _at(v: object) -> datetime:
    try:
        at = datetime.fromisoformat(_str(v))
    except ValueError:
        raise _Bad from None
    if at.tzinfo is None:
        raise _Bad
    try:
        at.astimezone(dt.UTC)  # S0240 round 1 (DS V-4, RT-1): a time at the calendar's edge has no instant in UTC
    except (OverflowError, ValueError):
        raise _Bad from None
    return at


def _seq(v: object) -> int:
    n = _int(v)
    _check(1 <= n < MAX_SEQ)  # S0240 round 2 (RT2-1, RT2-2): fixed width in the list's keys, within the cursor's cap
    return n


def _id(v: object) -> str:
    s = _str(v)
    if not valid_change_id(s):
        raise _Bad
    return s


CALLER: Final = frozenset({"kind", "client", "conversation"})
"""A format 1-2 caller's members; format 3's is the caller codec's (`app.platform.callers.caller_of`), which adds
`key` (S1006, K1c): the AI app's key id (`agent_keys.ID_PATTERN`), null for any other."""
SPLICE: Final = frozenset({"start", "end", "old", "new", "at"})
FILE: Final = frozenset({"path", "pre_sha", "post_sha", "splices"})
POSTING: Final = frozenset({"account", "amount", "commodity"})
ENTRY: Final = frozenset(
    {"key_digest", "content_hash", "date", "flag", "payee", "narration", "tags", "links", "postings"}
)
ENTRY_2: Final = frozenset(
    {"key_digest", "content_hash", "date", "flag", "payee", "narration", "tags", "links", "postings", "change", "old"}
)
CHANGES: Final[frozenset[str]] = frozenset({"added", "changed", "removed"})
DELTA: Final = frozenset({"account", "commodity", "delta"})
SOURCE: Final = frozenset({"path", "sha256"})
BROKEN: Final = frozenset({"key", "account", "date", "commodity", "expected", "actual", "off_by"})
DIFF: Final = frozenset({"path", "hunks"})
ACKED: Final = frozenset({"key", "type", "message", "account", "date"})
PENDING_1: Final = frozenset(
    {
        "format",
        "kind",
        "change_id",
        "at",
        "workspace",
        "lineage",
        "proposer",
        "applier",
        "reason",
        "summary",
        "op",
        "mutator",
        "target",
        "files",
        "entries",
        "accounts",
        "net_effect",
        "acknowledged",
        "source_files",
        "plan_id",
        "preview_hash",
        "journal_tag",
        "seq",
        "undo_of",
        "breaks_reconciled",
    }
)
PENDING_2: Final = frozenset(
    {
        "format",
        "kind",
        "change_id",
        "at",
        "workspace",
        "lineage",
        "proposer",
        "applier",
        "reason",
        "summary",
        "op",
        "mutator",
        "target",
        "files",
        "entries",
        "accounts",
        "net_effect",
        "acknowledged",
        "source_files",
        "plan_id",
        "preview_hash",
        "journal_tag",
        "seq",
        "breaks_reconciled",
        "undoes",
        "diff",
        "acknowledged_errors",
        "account_kinds",
    }
)
OUTCOME: Final = frozenset({"format", "kind", "change_id", "at", "status", "code"})


def _caller_of(v: object, fmt: int) -> Caller:
    """A caller, read by the one caller codec (`caller_of`, S1035): format 3's as written; formats 1 and 2 hold no key
    (`key` None, the name as the app claimed it)."""
    try:
        return caller_of(v if fmt >= 3 else {**_obj(v, CALLER), "key": None})
    except BadCaller:
        raise _Bad from None


def _splice_of(v: object) -> PreviewSplice:
    o = _obj(v, SPLICE)
    return PreviewSplice(_int(o["start"]), _int(o["end"]), _str(o["old"]), _str(o["new"]), _int(o["at"]))


def _file_of(v: object) -> RecordedFile:
    o = _obj(v, FILE)
    return RecordedFile(
        _str(o["path"]), _str(o["pre_sha"]), _str(o["post_sha"]), tuple(_splice_of(s) for s in _list(o["splices"]))
    )


def _shaped(v: object, shape: re.Pattern[str]) -> str:
    s = _str(v)
    _check(shape.fullmatch(s) is not None)
    return s


def _opt_shaped(v: object, shape: re.Pattern[str]) -> str | None:
    return None if v is None else _shaped(v, shape)


def _plain_text(v: object) -> str:
    """A flag's or a commodity's text: not empty, no control, format or line-separating character (bounded by the
    record's size); its syntax is Beancount's, never checked here (round 2)."""
    s = _str(v)
    _check(s.isprintable() and s != "" and not s.isspace())
    return s


def _opt_plain_text(v: object) -> str | None:
    return None if v is None else _plain_text(v)


def _date(v: object) -> str:
    s = _shaped(v, DATE)
    try:
        dt.date.fromisoformat(s)
    except ValueError:
        raise _Bad from None  # a calendar date that does not exist (round 2, SR2-1)
    return s


def _opt_date(v: object) -> str | None:
    return None if v is None else _date(v)


def _posting_of(v: object) -> PreviewPosting:
    o = _obj(v, POSTING)
    return PreviewPosting(_str(o["account"]), _opt_shaped(o["amount"], AMOUNT), _opt_plain_text(o["commodity"]))


def _postings_of(v: object) -> tuple[PreviewPosting, ...]:
    return tuple(_posting_of(p) for p in _list(v))


def _old_of(v: object) -> OldValues:
    """A changed entry's earlier values (format 2): an object naming one or more of `OLD_FIELDS`, each of its field's
    shape."""
    if not isinstance(v, dict):
        raise _Bad
    o = cast("dict[str, object]", v)
    fields = tuple(f for f in OLD_FIELDS if f in o)
    _check(bool(fields) and len(fields) == len(o))
    return OldValues(
        fields=fields,
        date=_date(o["date"]) if "date" in o else None,
        flag=_plain_text(o["flag"]) if "flag" in o else None,
        payee=_opt_str(o["payee"]) if "payee" in o else None,
        narration=_str(o["narration"]) if "narration" in o else None,
        tags=_strs(o["tags"]) if "tags" in o else (),
        links=_strs(o["links"]) if "links" in o else (),
        postings=_postings_of(o["postings"]) if "postings" in o else (),
    )


def _entry_of(v: object, fmt: int) -> TrailEntry:
    """An entry as format `fmt` holds it: format 1's are added entries; format 2's say what the change did, and only a
    changed entry has (and must have) its earlier values."""
    o = _obj(v, ENTRY if fmt == 1 else ENTRY_2)
    change: EntryChange = "added"
    old: OldValues | None = None
    if fmt != 1:
        kind = _str(o["change"])
        _check(kind in CHANGES)
        change = cast("EntryChange", kind)
        old = None if o["old"] is None else _old_of(o["old"])
        _check((change == "changed") == (old is not None))
    return TrailEntry(
        key_digest=_shaped(o["key_digest"], HEX64),
        content_hash=_opt_shaped(o["content_hash"], HEX64),
        date=_date(o["date"]),
        flag=_plain_text(o["flag"]),
        payee=_opt_str(o["payee"]),
        narration=_str(o["narration"]),
        tags=_strs(o["tags"]),
        links=_strs(o["links"]),
        postings=_postings_of(o["postings"]),
        change=change,
        old=old,
    )


def _delta_of(v: object) -> PreviewDelta:
    o = _obj(v, DELTA)
    return PreviewDelta(_str(o["account"]), _plain_text(o["commodity"]), _shaped(o["delta"], AMOUNT))


def _broken_of(v: object) -> BrokenBalance:
    """A broken reconciled balance as the record holds it (S0239): the shapes of round 2, no Beancount grammar."""
    o = _obj(v, BROKEN)
    amounts = (_opt_shaped(o["expected"], AMOUNT), _opt_shaped(o["actual"], AMOUNT), _opt_shaped(o["off_by"], AMOUNT))
    _check(len({a is None for a in amounts}) == 1)  # all three, or none (withheld: S0239 round 1)
    return BrokenBalance(
        key=_shaped(o["key"], HEX64),
        account=_str(o["account"]),
        date=_date(o["date"]),
        commodity=_plain_text(o["commodity"]),
        expected=amounts[0],
        actual=amounts[1],
        off_by=amounts[2],
    )


def _source_of(v: object) -> SourceFile:
    o = _obj(v, SOURCE)
    return SourceFile(_str(o["path"]), _str(o["sha256"]))


def _diff_of(v: object) -> RecordedDiff:
    o = _obj(v, DIFF)
    return RecordedDiff(_str(o["path"]), _strs(o["hunks"]))


def _acked_of(v: object) -> AckedError:
    o = _obj(v, ACKED)
    return AckedError(
        key=_shaped(o["key"], HEX64),
        type=_str(o["type"]),
        message=_str(o["message"]),
        account=_opt_str(o["account"]),
        date=_opt_date(o["date"]),
    )


def _kinds_of(v: object) -> tuple[tuple[str, AccountKind], ...]:
    """The accounts' kinds (format 2): an object from account name to one of the five kinds (ADR-0024)."""
    if not isinstance(v, dict):
        raise _Bad
    out: list[tuple[str, AccountKind]] = []
    for name, kind in cast("dict[object, object]", v).items():
        _check(kind in ACCOUNT_KINDS)
        out.append((_str(name), cast("AccountKind", kind)))
    return tuple(sorted(out))


def _loaded(data: bytes) -> object:
    if len(data) > MAX_RECORD_BYTES:
        raise _Bad
    try:
        return json.loads(data.decode("utf-8"), parse_float=Decimal)  # no float: a fraction is never an offset
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise _Bad from None


def _check(ok: bool) -> None:
    if not ok:
        raise _Bad


def _format_of(v: object) -> tuple[dict[str, object], int]:
    """The record's object and its format: an integer of at least 1 (never a boolean or a fraction), read before
    anything else, so the record is then read by its version."""
    if not isinstance(v, dict) or "format" not in v:
        raise _Bad
    o = cast("dict[str, object]", v)
    fmt = _int(o["format"])
    _check(fmt >= 1)
    return o, fmt


def _newer(o: dict[str, object], kind: Literal["pending", "outcome"], change_id: str) -> Newer:
    """A record of a newer format (S0256): only the envelope every format keeps is read (its kind, its change id, its
    time, and a pending record's place); any key beyond it is the newer build's. A record without the envelope is
    damaged."""
    _check(o.get("kind") == kind and o.get("change_id") == change_id and valid_change_id(change_id))
    _check("at" in o and (kind == "outcome" or "seq" in o))
    return Newer(_int(o["format"]), _at(o["at"]), _seq(o["seq"]) if kind == "pending" else None)


def _pending_of(o: dict[str, object], change_id: str, fmt: int) -> PendingRecord:
    _check(o["kind"] == "pending" and o["target"] == "ledger")
    _check(o["change_id"] == change_id)
    entries, broken = o["entries"], o["breaks_reconciled"]
    if fmt == 1:  # format 1 kept none of format 2's fields; its `undo_of`, when set, is the one change it undoes
        undo_of = None if o["undo_of"] is None else _id(o["undo_of"])
        undoes, diff, acked, kinds = (None if undo_of is None else (undo_of,)), None, None, None
    else:
        undoes = tuple(_id(i) for i in _list(o["undoes"]))
        diff = tuple(_diff_of(d) for d in _list(o["diff"]))
        acked = tuple(_acked_of(e) for e in _list(o["acknowledged_errors"]))
        kinds = _kinds_of(o["account_kinds"])
    return PendingRecord(
        change_id=_id(o["change_id"]),
        at=_at(o["at"]),
        workspace=_str(o["workspace"]),
        lineage=_str(o["lineage"]),
        proposer=_caller_of(o["proposer"], fmt),
        applier=_caller_of(o["applier"], fmt),
        reason=_opt_str(o["reason"]),
        summary=_str(o["summary"]),
        op=_str(o["op"]),
        mutator=_str(o["mutator"]),
        files=tuple(_file_of(f) for f in _list(o["files"])),
        entries=None if entries is None else tuple(_entry_of(e, fmt) for e in _list(entries)),
        accounts=_strs(o["accounts"]),
        net_effect=tuple(_delta_of(d) for d in _list(o["net_effect"])),
        acknowledged=_strs(o["acknowledged"]),
        source_files=tuple(_source_of(f) for f in _list(o["source_files"])),
        plan_id=_str(o["plan_id"]),
        preview_hash=_str(o["preview_hash"]),
        journal_tag=_str(o["journal_tag"]),
        seq=_seq(o["seq"]),
        breaks_reconciled=None if broken is None else tuple(_broken_of(b) for b in _list(broken)),
        undoes=undoes,
        diff=diff,
        acknowledged_errors=acked,
        account_kinds=kinds,
    )


def _outcome_of(o: dict[str, object], change_id: str) -> OutcomeRecord:
    status = _str(o["status"])
    _check(o["kind"] == "outcome" and o["change_id"] == change_id and status in SETTLED)
    code = _opt_str(o["code"])
    _check((status == "not_applied") == (code is not None))  # a "not applied" names its code; the others none
    return OutcomeRecord(_id(o["change_id"]), _at(o["at"]), cast("Settled", status), code)


def decode_pending(data: bytes, change_id: str) -> PendingRecord | Newer | Unreadable:
    """The pending record of `change_id` in `data`, read by its format (S0256): format 1 or 2, `Newer` for a format
    above `PENDING_FORMAT` with its envelope, or `Unreadable` (the module's docstring)."""
    try:
        o, fmt = _format_of(_loaded(data))
        if fmt > PENDING_FORMAT:
            return _newer(o, "pending", change_id)
        return _pending_of(_obj(o, PENDING_1 if fmt == 1 else PENDING_2), change_id, fmt)  # format 3: 2's keys
    except _Bad:
        return Unreadable()


def decode_outcome(data: bytes, change_id: str) -> OutcomeRecord | Newer | Unreadable:
    """The outcome record of `change_id` in `data`, read by its format: format 1, `Newer` for a format above
    `OUTCOME_FORMAT` with its envelope (its status is not read), or `Unreadable` (the module's docstring)."""
    try:
        o, fmt = _format_of(_loaded(data))
        if fmt > OUTCOME_FORMAT:
            return _newer(o, "outcome", change_id)
        return _outcome_of(_obj(o, OUTCOME), change_id)
    except _Bad:
        return Unreadable()
