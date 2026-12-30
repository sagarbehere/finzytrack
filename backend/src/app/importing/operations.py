"""Import's operations (A-import B.2; shared-layer §2.1; S0307, S1500): `import.parse_file`, `import.drafts.list`,
`import.stage_rows`, `import.drafts.update`, `import.drafts.totals`, `import.sessions.list`, `import.sessions.get`
and `import.sessions.discard`, over the one session store (`app.platform.sessions`) with Import's family
(`app.importing.core.session`). There is no take-over (owner, 2026-12-12: "One rule, no take-over (Recommended)").

- **`import.parse_file`** (stage; slice I4b, S1500: OFX and QFX; S1509: CSV, XLS and XLSX by rule): the statement
  named by its full path (T6), read through the one read-by-path port (`app.platform.file_read`; `FILE_UNREADABLE
  {why}`, its head checked by type, `app.importing.statement_files`) and its type's reader (a file a reader refuses is
  `FILE_UNREADABLE {why: unreadable, reason}`). **An OFX or QFX file's account** (the anchor): the one given
  (`anchor_account`), else the one whose `open` holds the statement's OFX account id among its `ofx-bank-id` ids
  (ADR-0026; CAP-IMP-OFX-DETECT), else `ANCHOR_NEEDED` (none, or two accounts holding the id). **A CSV, XLS or XLSX
  file** is read by a rule of the workspace's `.finzytrack/rules/` (`app.importing.rules.store`): the one named
  (`rule`; `RULE_UNKNOWN`, `RULE_INVALID`), else the one whose `match` fits (`app.importing.rules.choice`; none
  `RULE_NONE_FITS`, its `first_line` to the window only, several `RULE_SEVERAL_FIT`, a name two files give
  `RULE_INVALID`); a rule without `column_count` is `COLUMNS_NOT_CONFIRMED` (its titles to the window only). Its
  account is the one given, else the rule's `default_account` (`ANCHOR_NEEDED`); its currency the one given
  (`currency`), else the rule's, else the account's one `open` currency (`CURRENCY_NEEDED`), read with
  `for_statement`; its rows taken as read (`reading.SourceRows`), its statement check the Balance column's
  (`check_balance_column`, the rule's sign as its flip; `not_compared` while a row is unread, which
  `balances_not_checked` then says) or `none`; the stop check runs before each rule's header lines
  and every 1,024 rows (`MIRROR_UNAVAILABLE {busy}`). **The anchor check** (CAP-IMP-ANCHOR-CHECK): a declared
  account (`ACCOUNT_UNKNOWN`), Assets or Liabilities by its canonical kind (`ANCHOR_WRONG_KIND`; F8), open on every
  line's date, its `open` and `close` days included as Beancount allows (`ANCHOR_NOT_OPEN`). **The currency**, whoever
  states it (the call, the rule, an OFX file), is one of those the account's `open` lists (`ANCHOR_WRONG_CURRENCY`);
  when it lists none, exactly a code the ledger states (`app.mirror.listing.knows_currency`: its commodities, the codes
  any account's `open` lists, its operating currencies and the like) or one of ISO 4217's: its current list, metals,
  funds and units of account included (`app.domain.minor_units`), and the withdrawn money of countries
  (`app.domain.cash_codes`); else `CURRENCY_UNKNOWN`, which never quotes it (S1520; owner, 2026-12-30: "Only codes
  already in your books or on the official ISO currency list"). Codes are never trimmed or
  folded, and one that only a staged import has is not in the books. The mirror is read at one
  generation for the whole call. **The source** (`app.importing.reading`): its facts (the file's name, never its path,
  INV-23), where the account's lines end in the ledger (`ledger_ends`, D3), every row in a bucket (INV-14) and its
  statement check (`app.importing.core.statement.check_ofx`: the closing at the end of the day before DTASOF only when
  proven); each line a draft with its candidates (`app.importing.matching`, I5): the ledger's postings and the import's
  other files' lines of the account that may be the same bank line, with their evidence, whatever the order the files
  were added, the earlier lines whose candidates change given their new status in the same stage. An import holds at
  most 64 MiB (`IMPORT_TOO_LARGE`: the file is not added; owner, 2026-12-27). It goes into **a new import of the
  caller's own** (a fresh session id, never derived from the request id: S0307 RT-8), or into the caller's import named
  by `session_id` (J-D1: another caller's is `SESSION_UNKNOWN`); the window holds one import, an AI client four
  (`IMPORT_SESSIONS_FULL`). The answer: the session, its revision, the source and the first page of its drafts. **A
  repeat** of the request id answers the first answer before the file is read again (`SessionStore.earlier`), so a retry
  after a lost answer works even when the file is gone; the same id with another request is `REQUEST_ID_REUSED`. Then
  the session is checked before the file is read (V-8): another caller's or none `SESSION_UNKNOWN`, a caller at its
  bound `IMPORT_SESSIONS_FULL` (the store checks again when it writes). A stop (the workspace's open ended) while the
  drafts are written applies nothing and answers as a call of an ended open (`MIRROR_UNAVAILABLE {busy}`). Stated limit:
  a file of several statements (a bank's combined download; v0.3 read only the first) is refused with its reason (one
  statement per source, and one source per call in the store; BL-1504).
- **`import.stage_rows`** (stage; S1518, I6 part P5): the rows an AI app read from a statement
  (`app.importing.staging`), as a new source of kind `rows` or, with `source_id`, appended to the one an earlier batch
  made. A session named needs its `expected_revision` (`SESSION_STALE`), so a batch sent again under another id adds
  nothing. A later batch states the account, currency, sign and date order the first did (`VALIDATION_FAILED`). The
  account is held to `parse_file`'s anchor check. The source's facts go on over the batches; `statement`, with the last
  one, is checked over all its rows (`app.importing.core.statement.check_stated`; `SIGN_CONTRADICTS_BALANCE
  {contradicted_by}`), and the source then takes no more, as a file never does (`SOURCE_COMPLETE`). `sign_checked` says
  whether anything shows that the sign is right; while a row of the source is unread the balances are not compared with
  its rows, and `balances_not_checked` says so (fix round 1, V1). A line has the `h:` key only, whatever its
  `reference`. `read_by` is the AI caller the kernel admitted, and null for the window. Matching, bounds and repeats are
  `parse_file`'s.
- **`import.drafts.list`** (query): the drafts of the caller's own import, every source in order or one
  (`source_id`; one the import does not hold is `SOURCE_UNKNOWN`, V-7), each with its edits folded in, a page at a
  time, with the import's `session_revision`; its cursor is the import's own (`[session, filter, source, offset]`:
  drafts never move within a source, so a page needs no generation), and one of another import, filter or shape is
  `CURSOR_MISMATCH`. The window reads an AI's import only as one line (`import.sessions.list`; no
  live view, conventions §1), so another caller's import is `SESSION_UNKNOWN` here. **`needs`** (S1521, I6 part P4)
  lists only the lines under one filter (`app.importing.core.session.filters_of`), `total` how many there are. The
  cursor still names a place in the import, never one in the filtered list, so a line decided between two pages makes
  no other one skipped or listed twice; a line that comes under the filter behind the cursor is not in the pages that
  follow. Each filtered page reads the import once, at one state of it.
- **`import.drafts.update`** (stage; S1516, I6 part P2): categories, payees, narrations, flags, tags and links given to
  the lines of the caller's own import, by line (`edits`) or as one change for many (`scope`; `app.importing.edits`).
  All or nothing, one revision: at another `expected_revision` `SESSION_STALE {revision}`, a category the ledger does
  not declare `ACCOUNT_UNKNOWN` (whether it is open on the date is Beancount's to say, at the save), a line the import
  does not hold `IMPORT_LINE_UNKNOWN`, a category for a line with several `SEVERAL_CATEGORIES`, a line's own statement
  account as its category and a scope that reaches no line `VALIDATION_FAILED`. A `proposed` import goes
  back to reviewing and its plan is dropped (T3). It matches nothing anew. **`decide`** (S1517, I6 part P3) keeps one
  line, leaves it out or takes that back, one line per call, whoever calls; the summary tells an AI app to ask the user
  first, and the caller is kept with the decision (the owner, 2026-12-29: "yes one line at a time"). A decision holds
  for the candidates the line listed then (`app.importing.core.session`).
- **`import.drafts.totals`** (query; S1517): each file's money in, out and net, the import's counts and how many lines
  are under each filter of `import.drafts.list` (S1521; `app.importing.totals`), from the whole import read once,
  never from a page (B-J17). `session_revision` is read before the lines, so it is never later than what they say.
- **`import.sessions.list`** and **`import.sessions.get`** (queries): the caller's own sessions, oldest first, each
  with its state, revision, when it was made, the time of its last stage call (its age, D9), its source and draft
  counts and its files' names (`files`, never a path). The window also gets the AI callers' sessions, read-only, with
  the client that holds each: enough for one plain line and its Discard; and the damaged ones (`damaged`, INV-22's way
  out: only the window may discard one); an AI caller never sees the window's or another caller's.
  `get` of a session the caller may not see is `SESSION_UNKNOWN`; of a damaged one, `SESSION_UNREADABLE`.
- **`import.sessions.discard`** (stage): the caller's session removed with its files; **the window may discard any
  session of the workspace, an AI's included, even while the AI works** (owner, 2026-12-12: "a user can trash that
  session from the Finzytrack app and the AI's next action will fail"): the AI's next call on it, a call already
  queued behind the discard included, is `SESSION_UNKNOWN`. A repeat answers the same empty result and changes
  nothing, after the folder is gone too (the store keeps the ending call's answer). An AI caller's id of a session it
  does not hold (another caller's, one the window discarded, one never made) is `SESSION_UNKNOWN`, so it is never
  told "discarded" of a session that lives on (F5: "Unknown (Recommended)"). A session whose save has no known outcome
  is `SESSION_HELD`, to the window too. A damaged session is removed by the window's discard
  (INV-22's way out); one the store refuses but cannot remove (a repeat whose own answer file is damaged) is
  `SESSION_UNREADABLE`, never "discarded" (RT-9).

Every stage call carries `request_id` (§2.8): a repeat answers the first result, kept by the session store
(`own_answers`). Each answer names the ledger version of the generation the call pinned (the session's matches are of
the ledger, I5).
"""

from __future__ import annotations

import base64
import binascii
import json
import uuid
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from typing import Any, BinaryIO, Final, Literal, cast

from pydantic import BaseModel, Field

from app.domain.accounts import STATEMENT_KINDS
from app.domain.cash_codes import CASH
from app.domain.errors import Issue
from app.domain.match import WIDE_WINDOW_DAYS, WINDOW_DAYS, Listing, MatchKind, Thresholds, find
from app.domain.match import Stopped as MatchStopped
from app.domain.minor_units import ISO_4217_CODES, fits_minor_unit, minor_unit
from app.domain.money import exact_sum, plain
from app.importing.adapters.ofx import ClosingBalance, OfxStatement, read_ofx
from app.importing.core.buckets import Line, UnreadableFile
from app.importing.core.session import SOURCE_NAME, Filter, filters_of, fold_draft, shown_status
from app.importing.core.statement import (
    Statement,
    check_balance_column,
    check_ofx,
    check_stated,
    no_balance,
    not_compared,
    proves_sign,
)
from app.importing.core.tabular import ColumnsNotConfirmed
from app.importing.edits import Change, UpdateDrafts, change_of
from app.importing.matching import (
    Earlier,
    Target,
    candidates,
    earlier_line,
    line_items,
    line_keys,
    restatus,
    stated_keys,
    status_fields,
    windows,
)
from app.importing.reading import MAX_ENTRIES, AnchorFrom, SourceKind, SourceRows, draft_of, source_facts, source_rows
from app.importing.rules.choice import Chosen, NamedInvalid, NamedUnknown, NoneFits, SeveralFit, choose
from app.importing.rules.model import Sign, TabularRule, for_statement
from app.importing.rules.store import RuleFile, read_rules
from app.importing.session_family import FAMILY
from app.importing.staging import StageRows, read_rows
from app.importing.statement_files import (
    EXTENSIONS,
    FileKind,
    Headers,
    Stopped,
    file_kind,
    first_line,
    head_check,
    outcomes,
)
from app.importing.totals import Counted, amounts, counted, opening_of
from app.mirror import listing
from app.mirror.files import MirrorUnavailable
from app.mirror.reader import Reader
from app.ops.context import OpContext, unavailable
from app.ops.fields import MAX_REASON, CivilDate, Money, RequestId, SessionId, Untrusted, request_digest
from app.ops.op import NoInput, Op
from app.ops.paging import Page, PageInput
from app.platform.callers import Caller, caller_json, is_ai_app, is_ai_caller
from app.platform.errors import (
    AccountUnknownDetails,
    AnchorNotOpenDetails,
    AnchorWrongCurrencyDetails,
    AnchorWrongKindDetails,
    ColumnsNotConfirmedDetails,
    CurrencyNeededDetails,
    CurrencyUnknownDetails,
    ErrorCode,
    FileUnreadableDetails,
    ImportLinesDetails,
    ImportTooLargeDetails,
    MirrorUnavailableDetails,
    RuleInvalidDetails,
    RuleNoneFitsDetails,
    RuleSeveralFitDetails,
    RuleUnknownDetails,
    SessionStaleDetails,
    SignContradictsBalanceDetails,
    error,
)
from app.platform.file_read import FileUnreadable, read_by_path
from app.platform.sessions import (
    Answered,
    Damaged,
    Full,
    NewSource,
    NotNow,
    Outcome,
    Reused,
    SessionStore,
    Source,
    Stale,
    Step,
    StoppedRead,
    StoppedWrite,
    TooLarge,
    Unknown,
    Unreadable,
    View,
    draft_target,
)
from app.platform.staged import bytes_bound, count_key
from app.workspaces.queues import creation_key, session_key

__all__ = ["OPERATIONS"]


class SessionInfo(BaseModel, frozen=True):
    """One import session as a list shows it (no drafts)."""

    session_id: str
    state: str
    revision: int
    created: str
    last_change: str
    sources: int
    drafts: int
    files: list[Untrusted]
    client: Untrusted | None
    read_only: bool
    damaged: bool


class SessionList(BaseModel, frozen=True):
    sessions: list[SessionInfo]


class SessionRef(BaseModel, frozen=True, extra="forbid"):
    session_id: SessionId


class SessionCall(BaseModel, frozen=True, extra="forbid"):
    request_id: RequestId
    session_id: SessionId


class Discarded(BaseModel, frozen=True):
    """Nothing: the session is gone (or was never the caller's)."""


def _info(v: View | Damaged, viewer: Caller) -> SessionInfo:
    if isinstance(v, Damaged):
        return SessionInfo(
            session_id=v.session_id,
            state="damaged",
            revision=0,
            created="",
            last_change="",
            sources=0,
            drafts=0,
            files=[],
            client=None,
            read_only=False,
            damaged=True,
        )
    mine = v.owner.same(viewer)  # S1006: the key, never the name (design S-K §10)
    return SessionInfo(
        session_id=v.session_id,
        state=v.state,
        revision=v.revision,
        created=v.created,
        last_change=v.touched,
        sources=len(v.sources),
        drafts=sum(s.drafts for s in v.sources),
        files=[name for s in v.sources if isinstance(name := s.meta.get(SOURCE_NAME), str)],
        client=v.owner.client if is_ai_caller(v.owner) else None,
        read_only=not mine,
        damaged=False,
    )


def _store(ctx: OpContext) -> SessionStore:
    store = ctx.ws.session_store(FAMILY)
    if store is None:  # pragma: no cover (a container made without the app's folder: a wiring bug)
        raise error(ErrorCode.INTERNAL)
    return store


def _list(ctx: OpContext, _inp: NoInput) -> SessionList:
    ctx.read()  # the answer's ledger_version
    return SessionList(sessions=[_info(v, ctx.caller) for v in _store(ctx).views(ctx.caller)])


def _get(ctx: OpContext, inp: SessionRef) -> SessionInfo:
    ctx.read()
    try:
        v = _store(ctx).view(ctx.caller, inp.session_id)
    except Unreadable:
        raise error(ErrorCode.SESSION_UNREADABLE) from None
    if isinstance(v, Unknown):
        raise error(ErrorCode.SESSION_UNKNOWN)
    return _info(v, ctx.caller)


def _discarded(_v: View) -> dict[str, Any]:
    return {}


def _discard(ctx: OpContext, inp: SessionCall) -> Discarded:
    ctx.read()
    store = _store(ctx)
    owner = ctx.caller
    try:
        step = Step(event="discarded", answer=_discarded, body=request_digest(inp))
        out = store.discard(owner, inp.session_id, inp.request_id, step)
    except Unreadable:
        # the window's way out (an AI caller gets Unknown, never this); refused, never "discarded", when it stays
        if store.remove_damaged(owner, inp.session_id):
            return Discarded()
        raise error(ErrorCode.SESSION_UNREADABLE) from None
    match out:
        case Answered():
            return Discarded()
        case Reused():
            raise error(ErrorCode.REQUEST_ID_REUSED)
        case Unknown():
            raise error(ErrorCode.SESSION_UNKNOWN)
        case NotNow(held=True):
            raise error(ErrorCode.SESSION_HELD)
        case NotNow() | Stale() | Full() | StoppedWrite() | TooLarge():  # pragma: no cover (not a discard's outcome)
            raise error(ErrorCode.INTERNAL)


def _session_queue(_caller: Caller, inp: SessionCall) -> tuple[str, ...]:
    return (session_key(FAMILY.name, inp.session_id),)


# --- import.parse_file and import.drafts.list (S1500) -----------------------------------------------------------------

SEVERAL_STATEMENTS: Final = "This file holds {n} statements. Finzytrack reads a file of one statement for now."
FIRST_PAGE: Final = 100
_WINDOW: Final = "window_days"
"""The key of a source's narrow window in its meta: its rule's `match_window_days` (S1510 fix round 6, RT3-2)."""
CURSOR_FORMAT: Final = 1


class FileRef(BaseModel, frozen=True, extra="forbid"):
    path: str = Field(
        min_length=1,
        max_length=4096,
        description="The statement file's full path on this computer, such as /Users/me/Downloads/march.ofx.",
    )


class ParseFile(BaseModel, frozen=True, extra="forbid"):
    request_id: RequestId
    file: FileRef
    session_id: SessionId | None = Field(
        default=None, description="Your open import to add the file to; leave it out to start a new import."
    )
    anchor_account: str | None = Field(
        default=None,
        min_length=1,
        max_length=1024,
        description=(
            "The statement's account (an Assets or Liabilities account), when Finzytrack cannot find it by the "
            "file's account id or its parsing rule."
        ),
    )
    rule: str | None = Field(
        default=None,
        min_length=1,
        max_length=1024,
        description=(
            "The parsing rule that reads a CSV, XLS or XLSX file, by its name; leave it out to use the one rule that "
            "fits the file."
        ),
    )
    currency: str | None = Field(
        default=None,
        min_length=1,
        max_length=24,
        description=(
            "The statement's currency (such as EUR) for a CSV, XLS or XLSX file, when its parsing rule and its "
            "account do not tell it."
        ),
    )
    reason: str | None = Field(
        default=None, max_length=MAX_REASON, description="Why you read this file, kept with the import."
    )


class Dates(BaseModel, frozen=True):
    first: CivilDate
    last: CivilDate


class NotTransactionRow(BaseModel, frozen=True):
    """A run of consecutive rows that hold no transaction, of one `why`: rows `row` through `through` (null: the one
    row `row`; S1509 RT-2)."""

    row: int
    through: int | None
    why: Literal["header", "footer", "blank", "no_amount"]


class RejectedRow(BaseModel, frozen=True):
    """A run of consecutive rows that could not be read, each at the same column for the same reason: rows `row`
    through `through` (null: the one row `row`; S1509 RT-2)."""

    row: int
    through: int | None
    column: int | None = Field(description="The column at fault, or null for rows sent with `import.stage_rows`.")
    why: str
    message: str


class BucketCounts(BaseModel, frozen=True):
    """Every row of each bucket counted by its reason (`why`), listed or not."""

    not_transactions: dict[str, int]
    rejected: dict[str, int]


class Unlisted(BaseModel, frozen=True):
    """The rows of each bucket that no listed entry covers (0: every row is listed)."""

    not_transactions: int
    rejected: int


class Buckets(BaseModel, frozen=True):
    """Every row of the file in one bucket (INV-14): `rows` = `lines` + the rows `counts` counts in each bucket. A run
    of consecutive rows of one kind is one entry, covering `row` through `through` (or the one row `row` when `through`
    is null; S1509 RT-2); each bucket lists at most 1,000 entries (owner, 2026-12-26, BL-1528: "Cap now, page later"),
    so the rows its listed entries cover plus `unlisted` are the bucket's count. The rows past the cap are listed by
    I4c's paged list, which replaces the cap."""

    rows: int
    lines: int
    not_transactions: list[NotTransactionRow]
    rejected: list[RejectedRow]
    counts: BucketCounts
    unlisted: Unlisted


class StatementBreak(BaseModel, frozen=True):
    """Where the file's balance and its lines disagree (`app.importing.core.statement.Break`)."""

    row: int | None
    day: CivilDate | None
    stated: Money | None
    expected: Money | None
    off_by: Money | None
    why: str | None
    message: str | None


class NotCheckedRow(BaseModel, frozen=True):
    row: int
    why: Literal["opening", "after_last_balance"]


class StatementCounts(BaseModel, frozen=True):
    """Every break counted by its kind (`differs`: the balance and the lines disagree; else an unreadable balance
    cell's reason) and every row not checked by its reason, listed or not (BL-1528)."""

    breaks: dict[str, int]
    not_checked: dict[str, int]


class StatementUnlisted(BaseModel, frozen=True):
    """The breaks and the rows not checked past the first 1,000 of each, counted and not listed (owner, 2026-12-26,
    BL-1528: "Same cap (Rec.)"; I4c's paged list replaces the cap)."""

    breaks: int
    not_checked: int


class StatementCheck(BaseModel, frozen=True):
    """The statement check (A-import B.2; `app.importing.core.statement`): `kind` says what it checked against."""

    kind: Literal["balance_column", "ofx", "agent", "none"] = Field(
        description=(
            "Which balances it is about: the file's Balance column, an OFX file's closing balance, the balances an AI "
            "app stated (agent), or none. How many lines were compared with them is `checked_rows`."
        )
    )
    opening: Money | None
    closing: Money | None
    as_of: CivilDate | None
    closing_ledger_sign: Money | None
    lines_sum: Money
    checked_rows: int
    breaks: list[StatementBreak]
    not_checked: list[NotCheckedRow]
    counts: StatementCounts
    unlisted: StatementUnlisted
    sign_reversed: bool
    closed_day: bool | None
    lines_on_day: int | None
    lines_after: int | None
    stated_time: str | None
    zones_differ: bool | None


class ReadBy(BaseModel, frozen=True):
    """The AI that read a statement's lines itself: an outside AI app, by its name, or the AI Assistant."""

    kind: Literal["ai_app", "ai_assistant"]
    name: Untrusted | None


class SourceFacts(BaseModel, frozen=True):
    """One statement read into an import (`app.importing.reading`)."""

    source_id: str
    name: Untrusted | None = Field(description="The file's name; null for rows sent with `import.stage_rows`.")
    kind: Literal["ofx", "csv", "xlsx", "xls", "rows"]
    read_by: ReadBy | None = Field(
        description="The AI that read the lines itself; null when Finzytrack read them from a file.",
    )
    rule: Untrusted | None
    anchor_account: Untrusted
    anchor_from: Literal["detected", "given", "rule"]
    currency: Untrusted
    dates: Dates | None
    ledger_ends: CivilDate | None
    buckets: Buckets
    statement: StatementCheck


class AnchorPosting(BaseModel, frozen=True):
    account: Untrusted
    amount: Money
    currency: Untrusted


class OtherPosting(BaseModel, frozen=True):
    account: Untrusted | None
    amount: Money
    currency: Untrusted


class MatchTarget(BaseModel, frozen=True):
    """A ledger transaction as a draft names it (B-J25): its id and content hash."""

    id: Untrusted
    content_hash: str


class MatchEntry(BaseModel, frozen=True):
    """One candidate of a line (A-import B.2 "The Draft"; `app.domain.match.find`): a ledger transaction (`target`,
    `against: ledger`) or a line of another file of this import (`draft_id`, `against: session`), with its date,
    payee, amount and account, and the evidence it is found by."""

    against: Literal["ledger", "session"]
    target: MatchTarget | None
    draft_id: str | None
    date: CivilDate
    payee: Untrusted
    amount: Money
    account: Untrusted
    evidence: Literal["identical", "transfer", "same_details", "same_id", "nearby"] = Field(
        description=(
            "identical: the same bank-given id (one the bank does not repeat), amount and date; transfer: the other "
            "half of a transfer already in your ledger; same_details: the same date, amount and payee as written; "
            "same_id: the same id otherwise; nearby: the same amount within the window. A label only: every line "
            "with a candidate is decided by the user."
        )
    )
    shared_id: Literal["key", "legacy", "reference"] | None = Field(
        description="The kind of the id both share (an import key, a legacy id, a bank reference alone), or null."
    )
    id_source: Literal["bank", "content", "other"] | None = Field(
        description=(
            "Who made the id both share: bank (an id the bank gave), content (Finzytrack's key from the date, amount "
            "and payee), other; null when they share no id."
        )
    )
    id_repeated: bool = Field(description="True when the bank repeats the shared id (so it does not tell lines apart).")
    same_amount: bool
    days_apart: int
    payee_likeness: int


class DraftMatch(BaseModel, frozen=True):
    """The line's candidates (`app.domain.match.find`; I5; owner, 2026-12-27: "Show, don't pair (Rec.)"): every
    ledger posting and line of another file that may be the same bank line, with its evidence, the strongest first;
    the line needs review and nothing is decided for the user (owner, 2026-12-27: "1. A")."""

    strongest: Literal["identical", "transfer", "same_details", "same_id", "nearby"]
    total: int = Field(
        description="How many candidates the line has; `candidates` lists at most 5 of them. A decision is made on all."
    )
    total_exact: bool = Field(
        description=(
            "False when `total` is a lower bound (one id on hundreds of entries). A decision on such a line is asked "
            "again after the next file of its account, since nobody can tell whether its candidates are the same."
        )
    )
    kinds: list[MatchKind] | None = Field(
        description=(
            "The kinds of match among all the candidates, those not listed too: `same_bank_id` (evidence `identical`), "
            "`transfer_half` (`transfer`), `possible_duplicate` (any other). Null when they are not known, for a line "
            "read by an earlier version of Finzytrack: then it can have a kind that no listed candidate shows."
        ),
    )
    candidates: list[MatchEntry]


class DraftStatus(BaseModel, frozen=True):
    needs: list[Literal["category", "review"]] = Field(description="What is still open; nothing for a line left out.")
    match: DraftMatch | None
    decision: Literal["keep", "leave_out"] | None = Field(
        description=(
            "The decision on the line, made on all the candidates it has now (`match.total`), not only the 5 listed; "
            "null when there is none."
        )
    )
    reopened: Literal["keep", "leave_out"] | None = Field(
        description=(
            "What was decided before a candidate came, went or changed, listed or not. The line needs a decision "
            "again, even if the same candidates come back. Null otherwise."
        )
    )


class Draft(BaseModel, frozen=True):
    """One line of an import (A-import B.2 "The Draft"; `app.importing.reading.draft_of`)."""

    draft_id: str
    source_id: str
    row: int
    date: CivilDate
    payee: Untrusted
    narration: Untrusted
    memo: Untrusted | None
    reference: Untrusted | None
    anchor: AnchorPosting
    other: list[OtherPosting]
    tags: list[Untrusted]
    links: list[Untrusted]
    flag: str
    keys: list[Untrusted] = Field(description="The import key elements the line is saved with (I5, I7).")
    status: DraftStatus


class BalancesNotChecked(BaseModel, frozen=True):
    """Why the statement's balances were not compared with its rows (S1518 fix round 1, V1; for a file's Balance
    column, S1520)."""

    unread_rows: int = Field(description="How many rows of the statement could not be read, over all its batches.")
    message: str


class Parsed(BaseModel, frozen=True):
    session_id: str
    session_revision: int
    source: SourceFacts
    drafts_page: Page[Draft]
    balances_not_checked: BalancesNotChecked | None = Field(
        description=(
            "Set when rows that were read state balances (a file's Balance column, or the opening and closing you "
            "gave) and they could not be checked, because other rows were not read: tell the user. Null otherwise, "
            "so also when no row that was read states a balance, and for an OFX file, whose closing is only shown."
        )
    )


class RowsStaged(Parsed, frozen=True):
    """As `Parsed`: the source's facts over all its batches, and the first page of this batch's lines."""

    sign_checked: bool = Field(
        description=(
            "True only when both balances are given and the rows lead from one to the other with the sign you gave. "
            "False: nothing shows that the plus and minus are right, so tell the user to check them."
        )
    )


class DraftsPage(Page[Draft], frozen=True):
    """A page of an import's drafts and the import's revision, the one its decisions carry (B.2)."""

    session_revision: int


class ListDrafts(PageInput, frozen=True, extra="forbid"):
    session_id: SessionId
    source_id: SessionId | None = Field(default=None, description="One source's drafts; leave it out for every source.")
    needs: Filter | None = Field(
        default=None,
        description=(
            "Only the lines under one filter: `review` (flagged and not decided), `category` (no category yet), "
            "`same_bank_id`, `transfer_half` or `possible_duplicate` (the kinds of match in `status.match.kinds`, no"
            " verdict that it is the same line; a line is under each kind it has and stays there when it is decided;"
            " one whose kinds are not known is under those its listed candidates show, and `kinds_unknown` of "
            "`import.drafts.totals` counts such lines) or `left_out`. A line left out is under neither `review` nor "
            "`category`. `total` counts them. A row that could not be read is no line and is under no filter: "
            "`unread_rows` of `import.drafts.totals` counts them."
        ),
    )

    @property
    def filter(self) -> str:
        """The filter as a cursor names it: as before S1521 when `needs` is not given, since a stored answer of
        `import.parse_file` holds such a cursor."""
        return (self.source_id or "") if self.needs is None else f"{self.needs}:{self.source_id or ''}"


def _draft(draft: Mapping[str, Any]) -> Draft:
    return Draft.model_validate({**draft, "status": shown_status(draft)})


def _cursor(session_id: str, only: str, source_id: str, offset: int) -> str:
    raw = json.dumps([CURSOR_FORMAT, DRAFTS_LIST, session_id, only, source_id, offset], separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode("ascii")).decode("ascii").rstrip("=")


def _position(text: str, session_id: str, only: str) -> tuple[str, int]:
    """Where a cursor of this import and filter starts; `CURSOR_MISMATCH` for any other text."""
    try:
        raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
        value: Any = json.loads(raw.decode("ascii"), parse_float=Decimal)  # a float is no offset: refused below
    except (binascii.Error, ValueError):
        raise error(ErrorCode.CURSOR_MISMATCH) from None
    if not (
        isinstance(value, list)
        and len(value) == 6  # pyright: ignore[reportUnknownArgumentType]
        and value[:4] == [CURSOR_FORMAT, DRAFTS_LIST, session_id, only]
        and isinstance(value[4], str)
        and isinstance(value[5], int)
        and not isinstance(value[5], bool)
        and value[5] >= 0
    ):
        raise error(ErrorCode.CURSOR_MISMATCH)
    return value[4], value[5]


def _mirror[T](value: T | MirrorUnavailable) -> T:
    if isinstance(value, MirrorUnavailable):
        raise unavailable(value)
    return value


def _anchor(reader: Reader, statement: OfxStatement, given: str | None) -> tuple[str, AnchorFrom]:
    """The statement's account: the one given, else the one account holding its OFX id (`ANCHOR_NEEDED`)."""
    if given is not None:
        return given, "given"
    account_id = statement.account.account_id
    if account_id is None:
        raise error(ErrorCode.ANCHOR_NEEDED)
    holders = _mirror(reader.accounts_holding_ofx_id(account_id.text))
    if len(holders) != 1:
        raise error(ErrorCode.ANCHOR_NEEDED)
    return holders[0], "detected"


def _anchor_facts(reader: Reader, account: str) -> listing.AnchorFacts:
    """The account's facts: declared (`ACCOUNT_UNKNOWN`), Assets or Liabilities (`ANCHOR_WRONG_KIND`)."""
    facts = _mirror(reader.anchor_facts(account))
    if facts is None:
        raise error(ErrorCode.ACCOUNT_UNKNOWN, AccountUnknownDetails((account,)))
    if facts.kind not in STATEMENT_KINDS:
        raise error(ErrorCode.ANCHOR_WRONG_KIND, AnchorWrongKindDetails(account, facts.kind))
    return facts


def _check_anchor(
    reader: Reader, account: str, currency: str, lines: list[Line], *, stated_in: Literal["request", "rule", "file"]
) -> None:
    """CAP-IMP-ANCHOR-CHECK (the module's docstring), the one home of which currency an import takes; `stated_in`: where
    `currency` comes from (the account's own one currency is never refused)."""
    facts = _anchor_facts(reader, account)
    if facts.currencies:
        if currency not in facts.currencies:
            raise error(ErrorCode.ANCHOR_WRONG_CURRENCY, AnchorWrongCurrencyDetails(account, currency))
    elif currency not in CASH and currency not in ISO_4217_CODES and not _mirror(reader.knows_currency(currency)):
        raise error(ErrorCode.CURRENCY_UNKNOWN, CurrencyUnknownDetails(account, stated_in))
    if not lines:
        return
    first, last = min(x.date for x in lines), max(x.date for x in lines)
    opened = facts.open_date is None or date.fromisoformat(facts.open_date) <= first
    not_closed = facts.close_date is None or last <= date.fromisoformat(facts.close_date)
    if not (opened and not_closed):
        raise error(
            ErrorCode.ANCHOR_NOT_OPEN,
            AnchorNotOpenDetails(account, first.isoformat(), last.isoformat(), facts.open_date, facts.close_date),
        )


def _statement(statement: OfxStatement) -> Statement:
    closing = statement.closing
    if isinstance(closing, ClosingBalance):
        return check_ofx(
            statement.outcomes,
            closing=closing.statement_amount,
            closing_ledger=closing.amount,
            stated=closing.stated,
            stated_time=closing.stated_time,
            end=statement.end,
            zones_differ=statement.zones_differ,
        )
    return check_ofx(statement.outcomes, closing=closing, closing_ledger=None, stated=None, end=statement.end)


@dataclass(frozen=True, slots=True)
class _Read:
    """A statement read (`_read_file`; `_stage_rows`, whose rows have no file): what the source keeps and the drafts are
    made from."""

    name: str | None
    sha256: str | None
    kind: SourceKind
    rule: str | None
    anchor: str
    anchor_from: AnchorFrom
    currency: str
    rows: SourceRows
    statement: Statement
    read_by: Mapping[str, Any] | None = None
    payee_mapped: bool = True
    """Whether the reader maps a payee (a rule's `payee` column; OFX's NAME): the `h:` key's description (T19)."""
    thresholds: Thresholds = field(default_factory=Thresholds)


def _read_file(ctx: OpContext, reader: Reader, inp: ParseFile) -> _Read:
    """The statement file read by its type (`app.importing.statement_files`); `FILE_UNREADABLE` when it cannot be."""
    path = inp.file.path
    try:
        with read_by_path(path, EXTENSIONS, head=head_check(path)) as f:
            kind = file_kind(path, f.file)
            try:
                if kind == "ofx":
                    read = _read_ofx(reader, inp, read_ofx(f.file).statements)
                else:
                    folder = ctx.ws.folder()
                    rules = () if folder is None else read_rules(folder)
                    read = _read_tabular(ctx, reader, inp, _Open(f.file, kind, f.name), rules)
            except UnreadableFile as e:
                raise error(ErrorCode.FILE_UNREADABLE, FileUnreadableDetails("unreadable", e.message)) from None
            except OSError:
                raise FileUnreadable("unreadable") from None
            name, sha256 = f.name, f.sha256
    except FileUnreadable as e:
        raise error(ErrorCode.FILE_UNREADABLE, FileUnreadableDetails(e.why, None)) from None
    except UnreadableFile as e:  # refused from its head, before the hash pass (RS-1)
        raise error(ErrorCode.FILE_UNREADABLE, FileUnreadableDetails("unreadable", e.message)) from None
    return replace(read, name=name, sha256=sha256)


def _read_ofx(reader: Reader, inp: ParseFile, statements: Sequence[OfxStatement]) -> _Read:
    """An OFX or QFX file's one statement (`FILE_UNREADABLE` for several), its account and its check."""
    if len(statements) != 1:
        reason = SEVERAL_STATEMENTS.format(n=len(statements))
        raise error(ErrorCode.FILE_UNREADABLE, FileUnreadableDetails("unreadable", reason))
    statement = statements[0]
    anchor, anchor_from = _anchor(reader, statement, inp.anchor_account)
    lines = [o for o in statement.outcomes if isinstance(o, Line)]
    _check_anchor(reader, anchor, statement.currency, lines, stated_in="file")
    rows = source_rows(statement.outcomes)
    return _Read("", "", "ofx", None, anchor, anchor_from, statement.currency, rows, _statement(statement))


@dataclass(frozen=True, slots=True)
class _Open:
    """The open statement file of a tabular read: its bytes, its type and its own name."""

    file: BinaryIO
    kind: FileKind
    name: str


def _read_tabular(ctx: OpContext, reader: Reader, inp: ParseFile, at: _Open, rules: Sequence[RuleFile]) -> _Read:
    """A CSV, XLS or XLSX file read by its rule (the module's docstring); the file is open (`_read_file`)."""
    rule = _rule(ctx, inp, at, rules)
    anchor_from: AnchorFrom = "given" if inp.anchor_account is not None else "rule"
    anchor = inp.anchor_account if inp.anchor_account is not None else rule.default_account
    if anchor is None:
        raise error(ErrorCode.ANCHOR_NEEDED)
    facts = _anchor_facts(reader, anchor)
    currency = inp.currency or rule.default_currency
    if currency is None and len(facts.currencies) == 1:
        currency = facts.currencies[0]
    if currency is None:
        raise error(ErrorCode.CURRENCY_NEEDED, CurrencyNeededDetails(anchor))
    rule = for_statement(replace(rule, default_currency=None) if inp.currency is not None else rule, currency)
    try:
        read = outcomes(at.file, at.kind, rule, ctx.stopped)
    except Stopped:  # the workspace's open ended: nothing read into an import, as a stopped write answers
        raise error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails("busy")) from None
    if isinstance(read, ColumnsNotConfirmed):
        window = not is_ai_caller(ctx.caller)  # the titles quote the file: the window only (T15)
        titles = tuple(t.text for t in read.titles) if window else ()
        raise error(
            ErrorCode.COLUMNS_NOT_CONFIRMED,
            ColumnsNotConfirmedDetails(rule.name, read.proposal, read.title_row, titles),
        )
    _check_anchor(reader, anchor, currency, read.lines, stated_in="rule" if inp.currency is None else "request")
    if rule.columns.balance is None:
        statement = no_balance(read.kept)
    elif read.unread:
        statement = not_compared(read.kept)
    else:
        statement = check_balance_column(read.kept, flip=rule.sign is Sign.FLIP)
    return _Read(
        "",
        "",
        at.kind,
        rule.name,
        anchor,
        anchor_from,
        currency,
        read,
        statement,
        payee_mapped=rule.columns.payee is not None,
        thresholds=rule.thresholds,
    )


def _rule(ctx: OpContext, inp: ParseFile, at: _Open, rules: Sequence[RuleFile]) -> TabularRule:
    """The rule named, or the one that fits (`app.importing.rules.choice`); the refusals of B.2."""
    try:
        choice = choose(rules, name=at.name, header_lines=Headers(at.file, at.kind, ctx.stopped), wanted=inp.rule)
    except Stopped:  # the workspace's open ended while the rules were tried: nothing read into an import
        raise error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails("busy")) from None
    match choice:
        case Chosen(rule=rule):
            return rule
        case NoneFits():
            shown = first_line(at.file, at.kind) if not is_ai_caller(ctx.caller) else None  # the file's text (T15)
            raise error(ErrorCode.RULE_NONE_FITS, RuleNoneFitsDetails(shown))
        case SeveralFit(rules=names):
            raise error(ErrorCode.RULE_SEVERAL_FIT, RuleSeveralFitDetails(names))
        case NamedUnknown(rule=wanted):
            raise error(ErrorCode.RULE_UNKNOWN, RuleUnknownDetails(wanted))
        case NamedInvalid(rule=wanted, key=key, why=why):
            raise error(ErrorCode.RULE_INVALID, RuleInvalidDetails(wanted, key, why))


def _parse(ctx: OpContext, inp: ParseFile) -> Parsed:
    reader = ctx.read().reader  # one generation for the detection, the anchor check and `ledger_ends`
    store = _store(ctx)
    owner = ctx.caller
    body = request_digest(inp)
    first = store.earlier(owner, inp.session_id, inp.request_id, body)
    if first is not None:
        return _parsed(first)
    _room(store, owner, inp.session_id)
    read = _read_file(ctx, reader, inp)
    meta = {"path": inp.file.path, "sha256": read.sha256, "reason": inp.reason}
    return _parsed(_add(ctx, reader, store, _Place(inp.session_id, inp.request_id, body), read, meta))


@dataclass(frozen=True, slots=True)
class _Place:
    """Where a statement's lines go, and for which request: a new import (`session_id` None) or the caller's own, as a
    new source or after the lines of `source`, the import's source number `index`."""

    session_id: str | None
    request_id: str
    body: str
    expected_revision: int | None = None
    source: Source | None = None
    index: int = 0


def _add(
    ctx: OpContext, reader: Reader, store: SessionStore, to: _Place, read: _Read, meta: Mapping[str, Any]
) -> Outcome:
    """The lines read, matched and staged in one call (`import.parse_file`, `import.stage_rows`); a held plan is
    dropped, since its preview no longer matches (T3)."""
    owner = ctx.caller
    lines = read.rows.lines
    ledger_ends = _mirror(reader.last_posting_date(read.anchor))
    source_id = str(uuid.uuid4()) if to.source is None else to.source.source_id
    held = 0 if to.source is None else to.source.drafts
    facts = source_facts(
        source_id=source_id,
        name=read.name,
        kind=read.kind,
        rule=read.rule,
        anchor=read.anchor,
        anchor_from=read.anchor_from,
        currency=read.currency,
        rows=read.rows,
        ledger_ends=ledger_ends,
        statement=read.statement,
        read_by=read.read_by,
    )
    ids = [str(uuid.uuid4()) for _ in lines]  # made first: another line's match may name a line of this file
    keys, matches, status_of, edits = _matches(ctx, reader, store, owner, to, read, ids)
    first_page: list[dict[str, Any]] = []

    def drafts() -> Iterator[dict[str, Any]]:  # made as the store writes them: never all held (S1509 RT-2)
        for x, d, k, f in zip(lines, ids, keys, matches, strict=True):
            m = status_of(f)  # each line's `status.match` made as it is written, never all held
            draft = draft_of(
                x, source_id=source_id, anchor=read.anchor, currency=read.currency, keys=k, match=m, draft_id=d
            )
            if len(first_page) < FIRST_PAGE:
                first_page.append(draft)
            yield draft

    def answer(v: View) -> dict[str, Any]:
        more = len(lines) > FIRST_PAGE
        page = {
            "items": first_page,
            "next_cursor": _cursor(v.session_id, source_id, source_id, held + FIRST_PAGE) if more else None,
            "prev_cursor": None,
            "total": held + len(lines),
        }
        out = {
            "session_id": v.session_id,
            "session_revision": v.revision,
            "source": facts,
            "drafts_page": page,
            "balances_not_checked": _not_checked(read),
        }
        return out if read.kind != "rows" else {**out, "sign_checked": proves_sign(read.statement)}

    kept = {**meta, _WINDOW: read.thresholds.window_days, "facts": facts}
    if read.name is not None:
        kept[SOURCE_NAME] = read.name
    source = NewSource(source_id, kept, drafts(), append=to.source is not None)
    step = Step("source_added", answer, edits=edits, source=source, plan_id=None, body=to.body)
    try:
        if to.session_id is None:  # a new id, never derived from the request id (S0307 RT-8)
            return store.create(owner, str(uuid.uuid4()), to.request_id, step, stop=ctx.stopped)
        return store.stage(owner, to.session_id, to.request_id, step, to.expected_revision, ctx.stopped)
    except Unreadable:
        raise error(ErrorCode.SESSION_UNREADABLE) from None


def _matches(
    ctx: OpContext,
    reader: Reader,
    store: SessionStore,
    owner: Caller,
    to: _Place,
    read: _Read,
    ids: Sequence[str],
) -> tuple[
    list[tuple[str, ...]],
    list[Listing | None],
    Callable[[Listing | None], dict[str, Any] | None],
    tuple[tuple[str, Any], ...],
]:
    """Each line's keys, its candidates and how its `status.match` is made from them (A-import B.2 "Matching"; I5 part
    1, S1510), and the edits that give the
    import's earlier lines of this account their new `status` when it changed: every line of the anchor account and
    currency, the earlier files' and this one's, lists its candidates among the ledger's postings on the anchor account
    within 30 days of a line, read from the call's one generation, and among the other files' lines (owner,
    2026-12-27: "Show, don't pair (Rec.)"); no line's list depends on the order the files were added. Read before the
    store writes anything, so a fault or a stop stages nothing (`MIRROR_UNAVAILABLE {busy}` for a stop, as the
    reader's)."""
    lines = read.rows.lines
    if not lines:
        return [], [], lambda _f: None, ()
    if ctx.stopped():
        raise error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails("busy"))
    earlier, sources, earlier_windows = _earlier(ctx, store, owner, to.session_id, read.anchor, read.currency)
    near = windows([*(x.item.day for x in earlier), *(x.date for x in lines)])
    rows = _mirror(reader.match_candidates(read.anchor, read.currency, near))
    ledger = candidates(rows, read.anchor, read.currency)
    held = {e for _row, c in ledger for e in c.elements}
    held.update(e for x in earlier for e in x.item.elements)
    file = max(sources, default=-1) + 1 if to.source is None else to.index
    if read.kind == "rows":
        before = [x.item for x, source in zip(earlier, sources, strict=True) if source == file]
        keys = stated_keys(lines, read.currency, before)
    else:
        keys = line_keys(lines, read.currency, payee_mapped=read.payee_mapped, held=held)
    items = [*(x.item for x in earlier), *line_items(lines, keys, read.currency, ids)]
    added = [*sources, *([file] * len(lines))]  # each file its place in the session, a batch its source's
    try:
        found = find(
            items,
            [c for _row, c in ledger],
            files=added,
            windows=[*earlier_windows, *([read.thresholds.window_days] * len(lines))],  # each its own file's (RT3-2)
            stopped=ctx.stopped,
        )
    except MatchStopped:
        raise error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails("busy")) from None
    targets = [
        *(Target(x.draft_id, x.item.day, x.item.payee, x.amount) for x in earlier),
        *(
            Target(d, x.date, it.payee, plain(x.amount))
            for d, x, it in zip(ids, lines, items[len(earlier) :], strict=True)
        ),
    ]

    def status_of(found_: Listing | None) -> dict[str, Any] | None:
        return status_fields(found_, anchor=read.anchor, ledger=ledger, lines=targets)

    edits: list[tuple[str, Any]] = []
    for line, its in zip(earlier, found, strict=False):  # only the lines whose status changes are kept
        new = restatus(line, status_of(its))
        if new is not None:
            edits.append((draft_target(line.draft_id), {"set": {"status": new}}))
    return keys, found[len(earlier) :], status_of, tuple(edits)


def _earlier(
    ctx: OpContext, store: SessionStore, owner: Caller, session_id: str | None, anchor: str, currency: str
) -> tuple[list[Earlier], list[int], list[int]]:
    """The lines of the import's earlier sources on `anchor` in `currency`, each kept as `Earlier` (never the drafts),
    read in one pass of the session (`SessionStore.drafts`: the edit log read once, a stop asked at each draft; S1510
    fix round 2, SR-H1), the order of the source each came from, and its source's window (`_window_of`)."""
    if session_id is None:
        return [], [], []
    try:
        held = store.view(owner, session_id)
    except Unreadable:
        raise error(ErrorCode.SESSION_UNREADABLE) from None
    if isinstance(held, Unknown):  # pragma: no cover (`_room` refused it before the file was read)
        raise error(ErrorCode.SESSION_UNKNOWN)
    order: dict[str, int] = {}
    window: dict[str, int] = {}
    for k, src in enumerate(held.sources):
        facts: Any = src.meta.get("facts")
        if not isinstance(facts, dict):  # pragma: no cover (every source a parse adds states its facts)
            continue
        held_facts = cast("dict[str, Any]", facts)
        if held_facts.get("anchor_account") == anchor and held_facts.get("currency") == currency:
            order[src.source_id] = k
            window[src.source_id] = _window_of(src.meta)
    if not order:
        return [], [], []
    try:
        got = store.drafts(owner, session_id, order, lambda d: (d.get("source_id"), earlier_line(d)), ctx.stopped)
    except Unreadable:
        raise error(ErrorCode.SESSION_UNREADABLE) from None
    except StoppedRead:
        raise error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails("busy")) from None
    if len(got) != sum(s.drafts for s in held.sources if s.source_id in order):
        raise error(ErrorCode.SESSION_UNREADABLE)  # pragma: no cover (the store read another session since the view)
    return [x for _s, x in got], [order[str(s)] for s, _x in got], [window[str(s)] for s, _x in got]


def _window_of(meta: Mapping[str, Any]) -> int:
    """The narrow window a source was read with (its rule's `match_window_days`, held in its meta since S1510 fix round
    6, RT3-2); a source staged before has none and takes the rule key's default."""
    held = meta.get(_WINDOW)
    if isinstance(held, int) and not isinstance(held, bool) and 0 <= held <= WIDE_WINDOW_DAYS:
        return held
    return WINDOW_DAYS


def _room(store: SessionStore, owner: Caller, session_id: str | None) -> None:
    """The session is checked before the file is read (V-8): the caller's own (`SESSION_UNKNOWN`), or room for a new
    one (`IMPORT_SESSIONS_FULL`). The store checks again when it writes."""
    if session_id is None:
        if store.full(owner) is not None:
            raise error(ErrorCode.IMPORT_SESSIONS_FULL)
        return
    _own(store, owner, session_id)


def _own(store: SessionStore, owner: Caller, session_id: str) -> View:
    """The caller's own import (`SESSION_UNKNOWN`): the window sees an AI's as one line only (J-D1)."""
    try:
        held = store.view(owner, session_id)
    except Unreadable:
        raise error(ErrorCode.SESSION_UNREADABLE) from None
    if isinstance(held, Unknown) or not held.owner.same(owner):
        raise error(ErrorCode.SESSION_UNKNOWN)
    return held


def _parsed(out: Outcome) -> Parsed:
    return Parsed.model_validate(_paged(out))


def _paged(out: Outcome) -> dict[str, Any]:
    """A stage's answer that holds a page of drafts, each as `drafts.list` answers it. An answer kept by a build before
    S1518 has no `read_by`: it was always a file's, which no AI reads itself (fix round 1, V3). A file's kept before
    S1520 has no `balances_not_checked`."""
    answer = _answered(out)
    page = answer["drafts_page"]
    source = {"read_by": None, **answer["source"]}
    return {
        "balances_not_checked": None,
        **answer,
        "source": source,
        "drafts_page": {**page, "items": [_draft(d) for d in page["items"]]},
    }


def _answered(out: Outcome) -> Any:
    """A stage's answer, or its refusal: nothing was applied."""
    match out:
        case Answered():
            return out.answer
        case Reused():
            raise error(ErrorCode.REQUEST_ID_REUSED)
        case Unknown():
            raise error(ErrorCode.SESSION_UNKNOWN)
        case Full():
            raise error(ErrorCode.IMPORT_SESSIONS_FULL)
        case StoppedWrite():  # the workspace's open ended while the drafts were written: nothing applied
            raise error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails("busy"))
        case TooLarge():  # the import's 64 MiB (owner, 2026-12-27: "Same 64 MiB cap (Rec.)"): nothing was added
            raise error(ErrorCode.IMPORT_TOO_LARGE, ImportTooLargeDetails(out.bound))
        case Stale():
            raise error(ErrorCode.SESSION_STALE, SessionStaleDetails(out.revision))
        case NotNow(held=True):
            raise error(ErrorCode.SESSION_HELD)
        case NotNow():  # pragma: no cover (every open state but `held` takes these events)
            raise error(ErrorCode.INTERNAL)


def _parse_queue(caller: Caller, inp: ParseFile | StageRows) -> tuple[str, ...]:
    if inp.session_id is not None:
        return (session_key(FAMILY.name, inp.session_id),)
    kind, who = count_key(caller)  # BL-1007: the creation turn by key, as the count (S1006)
    return (creation_key(FAMILY.name, kind, who),)


# --- import.stage_rows (S1518, I6 part P5) ----------------------------------------------------------------------------


def _stage_rows(ctx: OpContext, inp: StageRows) -> RowsStaged:
    reader = ctx.read().reader
    store = _store(ctx)
    owner = ctx.caller
    body = request_digest(inp)
    first = store.earlier(owner, inp.session_id, inp.request_id, body)
    if first is not None:
        return RowsStaged.model_validate(_paged(first))
    to = _place(store, owner, inp, body)
    before = None if to.source is None else to.source.meta["facts"]
    rows = SourceRows(before)
    outcomes = read_rows(inp.rows, rows.rows + 1, order=inp.date_order, currency=inp.currency, flip=inp.sign == "flip")
    for outcome in outcomes:
        rows.add(outcome)
    _check_anchor(reader, inp.anchor_account, inp.currency, rows.lines, stated_in="request")
    read = _Read(
        name=None,
        sha256=None,
        kind="rows",
        rule=None,
        anchor=inp.anchor_account,
        anchor_from="given",
        currency=inp.currency,
        rows=rows,
        statement=_stated(inp, rows),
        read_by=_read_by(owner),
    )
    reason = inp.reason if inp.reason is not None or to.source is None else to.source.meta.get("reason")
    meta = {"stated": _stated_facts(inp), "reason": reason}
    return RowsStaged.model_validate(_paged(_add(ctx, reader, store, to, read, meta)))


def _stated_facts(inp: StageRows) -> dict[str, str]:
    """What the caller states of the whole statement, the same with each batch."""
    return {
        "anchor_account": inp.anchor_account,
        "currency": inp.currency,
        "date_order": inp.date_order,
        "sign": inp.sign,
    }


def _place(store: SessionStore, owner: Caller, inp: StageRows, body: str) -> _Place:
    """The import and the source the rows go into, checked before a row is read."""
    if inp.session_id is None:
        _room(store, owner, None)
        return _Place(None, inp.request_id, body)
    held = _own(store, owner, inp.session_id)
    if held.revision != inp.expected_revision:
        raise error(ErrorCode.SESSION_STALE, SessionStaleDetails(held.revision))
    to = _Place(inp.session_id, inp.request_id, body, inp.expected_revision)
    if inp.source_id is None:
        return to
    index = next((i for i, s in enumerate(held.sources) if s.source_id == inp.source_id), None)
    if index is None:
        raise error(ErrorCode.SOURCE_UNKNOWN)
    source = held.sources[index]
    facts = source.meta["facts"]
    if facts["kind"] != "rows" or facts["statement"]["kind"] != "none":  # E4: its balances came with its last batch
        raise error(ErrorCode.SOURCE_COMPLETE)
    first = source.meta["stated"]
    why = "this statement's first batch stated {}: every batch of a statement states the same"
    # the account and the currency are the caller's own texts: not quoted here, marked in the source's facts (INV-09)
    ours = {k: first[k] for k in ("date_order", "sign")}
    issues = tuple(
        Issue(f"/{k}", why.format(ours.get(k, "another one"))) for k, v in _stated_facts(inp).items() if first[k] != v
    )
    if issues:
        raise error(ErrorCode.VALIDATION_FAILED, issues=issues)
    return replace(to, source=source, index=index)


def _stated(inp: StageRows, rows: SourceRows) -> Statement:
    """The statement check over every batch's rows (`SIGN_CONTRADICTS_BALANCE`)."""
    before = Decimal(0) if rows.before is None else Decimal(rows.before["statement"]["lines_sum"])  # exact: `plain`'s
    stated = inp.statement
    if stated is None:
        return no_balance(rows.kept, before)
    unit = minor_unit(inp.currency)
    balances = {
        name: b.stated() for name, b in (("opening", stated.opening), ("closing", stated.closing)) if b is not None
    }
    issues = tuple(
        Issue(f"/statement/{name}/amount", "this has more decimals than its currency has")
        for name, b in balances.items()
        if not fits_minor_unit(b.amount, unit)
    )
    if issues:
        raise error(ErrorCode.VALIDATION_FAILED, issues=issues)
    checked = check_stated(
        exact_sum([before, *(x.statement_amount for x in rows.lines)]),
        rows.line_count,
        unread=rows.unread,
        opening=balances.get("opening"),
        closing=balances.get("closing"),
        as_of=None if stated.as_of is None else date.fromisoformat(stated.as_of),
        flip=inp.sign == "flip",
    )
    if not isinstance(checked, Statement):
        raise error(ErrorCode.SIGN_CONTRADICTS_BALANCE, SignContradictsBalanceDetails(checked))
    return checked


def _not_checked(read: _Read) -> dict[str, Any] | None:
    """`Parsed.balances_not_checked`: a Balance column's, or the two an AI app states (one alone is compared with
    nothing); an OFX file's closing is never compared with its lines."""
    n, s = read.rows.unread, read.statement
    if n == 0 or not (s.source == "balance_column" or (s.opening is not None and s.closing is not None)):
        return None
    rows = "1 row was" if n == 1 else f"{n} rows were"
    message = (
        f"The balances could not be checked, because {rows} not read. source.buckets.rejected lists them with why "
        f"(at most {MAX_ENTRIES:,} entries; source.buckets.counts.rejected counts every row)."
    )
    return {"unread_rows": n, "message": message}


def _read_by(caller: Caller) -> dict[str, Any] | None:
    """Who read the rows (E17): the caller the kernel admitted, never an input field; None for the window."""
    if not is_ai_caller(caller):
        return None
    return {"kind": "ai_app" if is_ai_app(caller) else "ai_assistant", "name": caller.client}


def _drafts(ctx: OpContext, inp: ListDrafts) -> DraftsPage:
    ctx.read()  # the answer's ledger_version
    store = _store(ctx)
    viewer = ctx.caller
    v = _own(store, viewer, inp.session_id)
    sources = [x for x in v.sources if inp.source_id is None or x.source_id == inp.source_id]
    if inp.source_id is not None and not sources:
        raise error(ErrorCode.SOURCE_UNKNOWN)  # V-7: a wrong id is not an empty source
    at, offset = (sources[0].source_id if sources else "", 0)
    if inp.cursor is not None:
        at, offset = _position(inp.cursor, v.session_id, inp.filter)
    index = next((i for i, x in enumerate(sources) if x.source_id == at), None)
    if index is None and inp.cursor is not None:
        raise error(ErrorCode.CURSOR_MISMATCH)
    if inp.needs is not None:
        return _filtered(ctx, v, sources, inp, inp.needs, (index or 0, offset))
    items: list[dict[str, Any]] = []
    next_cursor: str | None = None
    i = index or 0
    while i < len(sources) and len(items) < inp.limit:
        src = sources[i]
        want = inp.limit - len(items)
        try:
            got = store.page(viewer, v.session_id, src.source_id, offset, want)
        except Unreadable:
            raise error(ErrorCode.SESSION_UNREADABLE) from None
        items.extend(got)
        offset += len(got)
        if offset >= src.drafts:
            i, offset = i + 1, 0
        elif not got:  # pragma: no cover (the store answered short of the count it holds: read again)
            raise error(ErrorCode.SESSION_UNREADABLE)
    if i < len(sources):
        next_cursor = _cursor(v.session_id, inp.filter, sources[i].source_id, offset)
    return DraftsPage(
        items=[_draft(d) for d in items],
        next_cursor=next_cursor,
        prev_cursor=None,
        total=sum(x.drafts for x in sources),
        session_revision=v.revision,
    )


def _filtered(
    ctx: OpContext, v: View, sources: Sequence[Source], inp: ListDrafts, needs: Filter, start: tuple[int, int]
) -> DraftsPage:
    """A page of the lines under `needs`, from the place `start` (a source's index and a place in it) on. The sources
    are read once and whole, so the page, its `total` and whether another follows are of one state of the import. Each
    line under the filter is held as text until the page is cut, never as a dict (at most the import's 64 MiB)."""
    index = {s.source_id: i for i, s in enumerate(sources)}

    def keep(draft: dict[str, Any]) -> tuple[int, str | None]:
        return index[draft["source_id"]], json.dumps(draft) if needs in filters_of(draft) else None

    lines = _every(ctx, _store(ctx), v, keep, sources)
    if len(lines) < sum(s.drafts for s in sources):  # discarded since: gone, never an import with no such line
        raise error(ErrorCode.SESSION_UNKNOWN)
    places: Counter[int] = Counter()
    under: list[tuple[tuple[int, int], str]] = []
    total = 0
    for i, text in lines:
        place = (i, places[i])
        places[i] += 1
        if text is not None:
            total += 1
            if place >= start:
                under.append((place, text))
    page = under[: inp.limit]
    next_cursor: str | None = None
    if len(under) > len(page):
        (i, at), _ = page[-1]
        next_cursor = _cursor(v.session_id, inp.filter, sources[i].source_id, at + 1)
    return DraftsPage(
        items=[_draft(json.loads(text, parse_float=Decimal)) for _, text in page],
        next_cursor=next_cursor,
        prev_cursor=None,
        total=total,
        session_revision=v.revision,
    )


# --- import.drafts.update (S1516, S1517; I6 parts P2 and P3) ----------------------------------------------------------

LISTED_LINES: Final = 100
"""How many lines a refusal names (`ImportLinesDetails`)."""


class ChangedLine(BaseModel, frozen=True):
    draft_id: str
    needs: list[Literal["category", "review"]]


class DraftsUpdated(BaseModel, frozen=True):
    session_revision: int
    changed: int = Field(description="How many lines the call wrote, those that had the value already included.")
    lines: list[ChangedLine] | None = Field(
        description="What each line still needs after `edits` or `decide`, in the import's order; null for a `scope`."
    )


def _update(ctx: OpContext, inp: UpdateDrafts) -> DraftsUpdated:
    reader = ctx.read().reader
    store = _store(ctx)
    owner = ctx.caller
    body = request_digest(inp)
    first = store.earlier(owner, inp.session_id, inp.request_id, body)
    if first is not None:
        return DraftsUpdated.model_validate(_answered(first))
    held = _own(store, owner, inp.session_id)
    if held.revision != inp.expected_revision:  # first: the lines are judged as the caller read them
        raise error(ErrorCode.SESSION_STALE, SessionStaleDetails(held.revision))
    change = change_of(inp, caller_json(owner))
    undeclared = tuple(a for a in change.accounts() if _mirror(reader.anchor_facts(a)) is None)
    if undeclared:
        raise error(ErrorCode.ACCOUNT_UNKNOWN, AccountUnknownDetails(undeclared))
    needs = _judged(ctx, store, held, inp, change)
    if inp.scope is not None:
        _fits(inp.scope.ops(), len(needs))
    edits = tuple((draft_target(d), change.of(d)) for d in needs)
    lines = None if inp.scope is not None else [{"draft_id": d, "needs": n} for d, n in needs.items()]

    def answer(v: View) -> dict[str, Any]:
        return {"session_revision": v.revision, "changed": len(edits), "lines": lines}

    step = Step("edited", answer, edits=edits, plan_id=None, body=body)  # T3: a held plan no longer matches
    try:
        out = store.stage(owner, inp.session_id, inp.request_id, step, inp.expected_revision, ctx.stopped)
    except Unreadable:
        raise error(ErrorCode.SESSION_UNREADABLE) from None
    return DraftsUpdated.model_validate(_answered(out))


def _judged(ctx: OpContext, store: SessionStore, held: View, inp: UpdateDrafts, change: Change) -> dict[str, list[str]]:
    """The lines the change reaches, in the import's order, each with what it needs after it. The whole import is read
    once (BL-1553): every line named must be there (`IMPORT_LINE_UNKNOWN`), and a category goes to a line with exactly
    one posting besides the statement's own (`SEVERAL_CATEGORIES`), and is never the statement's own account, which
    would put both sides on it; a scope reaches a line at least (`VALIDATION_FAILED`, both)."""
    named = set(change.named())
    several: list[str] = []
    own: list[str] = []
    needs: dict[str, list[str]] = {}

    def judge(draft: dict[str, Any]) -> str:
        draft_id: str = draft["draft_id"]
        ops = change.of(draft_id)
        if ops is not None:
            if "account" in ops and len(draft["other"]) != 1:
                several.append(draft_id)
            if ops.get("account") == draft["anchor"]["account"]:
                own.append(draft_id)
            needs[draft_id] = shown_status(fold_draft(draft, ops))["needs"]
        return draft_id

    seen = _every(ctx, store, held, judge)
    missing = named.difference(seen)
    if missing:
        ids = tuple(d for d in change.named() if d in missing)
        raise error(ErrorCode.IMPORT_LINE_UNKNOWN, ImportLinesDetails(ids[:LISTED_LINES], len(ids)))
    if several:
        raise error(ErrorCode.SEVERAL_CATEGORIES, ImportLinesDetails(tuple(several[:LISTED_LINES]), len(several)))
    if own:  # V-2: both sides on one account
        at = {d: f"/edits/{i}" for i, d in enumerate(change.by_line)} if inp.scope is None else {}
        why = "this is the statement account of line {}, so it cannot be the line's category"
        issues = tuple(Issue(f"{at.get(d, '/scope')}/set/account", why.format(d)) for d in own[:LISTED_LINES])
        raise error(ErrorCode.VALIDATION_FAILED, issues=issues)
    if not needs:  # it would change nothing, yet raise the revision and drop a held plan
        raise error(ErrorCode.VALIDATION_FAILED, issues=(Issue("/scope", "this reaches no line of the import"),))
    return needs


def _fits(ops: Mapping[str, Any], lines: int) -> None:
    """A scope's edits alone past the import's bound are refused before they are written out: a long text times many
    lines would be held in memory first. Anything smaller is the store's to judge."""
    bound = bytes_bound(FAMILY.name)
    if bound is not None and len(json.dumps(ops)) * lines > bound:
        raise error(ErrorCode.IMPORT_TOO_LARGE, ImportTooLargeDetails(bound))


def _update_queue(_caller: Caller, inp: UpdateDrafts) -> tuple[str, ...]:
    return (session_key(FAMILY.name, inp.session_id),)


# --- import.drafts.totals (S1517, I6 part P3) -------------------------------------------------------------------------


class SourceAmounts(BaseModel, frozen=True):
    """Money of one source, in its currency and the ledger's sign."""

    money_in: Money
    money_out: Money = Field(description="Without a minus.")
    net: Money


class SourceTotals(BaseModel, frozen=True):
    source_id: str
    account: Untrusted
    currency: Untrusted
    unread_rows: int = Field(
        description=(
            "How many rows of the statement could not be read. They are no lines, so no count and no sum here holds "
            "them, and they must be settled before the import can be saved: 0 to review and 0 without a category do "
            "not mean that it is ready. `source.buckets.rejected` of `import.parse_file` and `import.stage_rows` "
            "lists them."
        )
    )
    all_lines: SourceAmounts = Field(
        description="Every line of the file, those left out included, as its statement adds up."
    )
    to_save: SourceAmounts = Field(description="The lines counted in `to_save` only.")
    opening: Money | None = Field(
        description=(
            "The statement's opening balance in the ledger's sign. Null when it has none, and for a file with a "
            "Balance column while a row of it is unread (`balances_not_checked` of `import.parse_file`)."
        )
    )
    opening_known: bool = Field(
        description=(
            "False when the statement has an opening balance and its sign is not known (a file read by an earlier "
            "version of Finzytrack); `opening` is then null."
        )
    )
    closing: Money | None = Field(
        description=(
            "The statement's closing balance in the ledger's sign. Null when it states none, and for a file with a "
            "Balance column while a row of it is unread. Whether the lines add up to it is the statement check's to "
            "say (`import.parse_file`)."
        )
    )


class LineCounts(BaseModel, frozen=True):
    """Every line of the import, each in one count. Lines only: a row that could not be read is no line and is in none
    of these counts (`unread_rows` of its file)."""

    to_decide: int = Field(description="Flagged and not decided, or flagged again since.")
    left_out: int
    to_save: int


class FilterCounts(BaseModel, frozen=True):
    """How many lines `import.drafts.list` lists for each value of `needs`. A line can be under several, so
    they can add up to more than the lines there are: one in several kinds of match is still one line to decide, counted
    once in `review`. Lines only: a row that could not be read is no line and is in none of these counts
    (`unread_rows` of its file)."""

    review: int
    category: int
    same_bank_id: int
    transfer_half: int
    possible_duplicate: int
    left_out: int


class DraftsTotals(BaseModel, frozen=True):
    session_revision: int
    counts: LineCounts
    needs: FilterCounts
    kinds_unknown: int = Field(
        description=(
            "How many lines have a match whose kinds were not kept (read by an earlier version of Finzytrack). Each is "
            "counted under the kinds of the candidates it lists only, so the counts by kind can be too low by them."
        )
    )
    kept: int = Field(description="How many of the lines to save were kept by a decision.")
    sources: list[SourceTotals] = Field(
        description="Each file apart: two files can hold the same lines, so they are never added up."
    )


def _totals(ctx: OpContext, inp: SessionRef) -> DraftsTotals:
    ctx.read()  # the answer's ledger_version
    store = _store(ctx)
    held = _own(store, ctx.caller, inp.session_id)
    lines = _every(ctx, store, held, counted)
    if len(lines) < sum(s.drafts for s in held.sources):  # discarded since: gone, never an import of no lines
        raise error(ErrorCode.SESSION_UNKNOWN)
    counts = Counter(x.count for x in lines)
    under: Counter[str] = Counter(name for x in lines for name in x.filters)
    of: dict[str, list[Counted]] = {s.source_id: [] for s in held.sources}
    for x in lines:
        of[x.source_id].append(x)
    sources: list[SourceTotals] = []
    for s in held.sources:
        facts, own = s.meta["facts"], of[s.source_id]
        money = amounts(own)
        opening = opening_of(facts["statement"], money["net"])
        sources.append(
            SourceTotals(
                source_id=s.source_id,
                account=facts["anchor_account"],
                currency=facts["currency"],
                unread_rows=sum(facts["buckets"]["counts"]["rejected"].values()),
                all_lines=SourceAmounts(**money),
                to_save=SourceAmounts(**amounts(x for x in own if x.count == "to_save")),
                opening=opening,
                opening_known=opening is not None or facts["statement"]["opening"] is None,
                closing=facts["statement"]["closing_ledger_sign"],
            )
        )
    return DraftsTotals(
        session_revision=held.revision,
        counts=LineCounts(to_decide=counts["to_decide"], left_out=counts["left_out"], to_save=counts["to_save"]),
        needs=FilterCounts(**{name: under[name] for name in FilterCounts.model_fields}),
        kinds_unknown=sum(not x.kinds_known for x in lines),
        kept=sum(x.kept for x in lines),
        sources=sources,
    )


def _every[T](
    ctx: OpContext,
    store: SessionStore,
    held: View,
    keep: Callable[[dict[str, Any]], T],
    sources: Sequence[Source] | None = None,
) -> list[T]:
    """Every line of the import, or of some of its `sources`, read once, as `keep` answers it."""
    ids = [s.source_id for s in (held.sources if sources is None else sources)]
    try:
        return store.drafts(held.owner, held.session_id, ids, keep, ctx.stopped)
    except Unreadable:
        raise error(ErrorCode.SESSION_UNREADABLE) from None
    except StoppedRead:
        raise error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails("busy")) from None


DRAFTS_LIST: Final = "import.drafts.list"

PARSE_FILE: Final[Op[Any, Any]] = Op(
    kind="stage",
    name="import.parse_file",
    version=1,
    scope="ledger",
    summary=(
        "Read a bank or card statement file (OFX, QFX, CSV, XLS or XLSX) by its full path into an import of your own "
        "in Finzytrack: its account, every row in a bucket, its closing balance and the first page of its lines (read "
        "the rest with import_drafts_list and its source_id). A CSV, XLS or XLSX file is read by the parsing rule that "
        "fits it, or the one you name. Your ledger is not changed. Give session_id to add the file to your open "
        "import."
    ),
    input=ParseFile,
    output=Parsed,
    errors=(
        ErrorCode.FILE_UNREADABLE,
        ErrorCode.ANCHOR_NEEDED,
        ErrorCode.ANCHOR_WRONG_KIND,
        ErrorCode.ANCHOR_NOT_OPEN,
        ErrorCode.ANCHOR_WRONG_CURRENCY,
        ErrorCode.ACCOUNT_UNKNOWN,
        ErrorCode.CURRENCY_NEEDED,
        ErrorCode.CURRENCY_UNKNOWN,
        ErrorCode.RULE_NONE_FITS,
        ErrorCode.RULE_SEVERAL_FIT,
        ErrorCode.RULE_UNKNOWN,
        ErrorCode.RULE_INVALID,
        ErrorCode.COLUMNS_NOT_CONFIRMED,
        ErrorCode.SESSION_UNKNOWN,
        ErrorCode.SESSION_HELD,
        ErrorCode.SESSION_UNREADABLE,
        ErrorCode.IMPORT_SESSIONS_FULL,
        ErrorCode.IMPORT_TOO_LARGE,
        ErrorCode.REQUEST_ID_REUSED,
    ),
    run=_parse,
    queues=_parse_queue,
    own_answers=True,
    use_for=("import.read_file",),
)

STAGE_ROWS: Final[Op[Any, Any]] = Op(
    kind="stage",
    name="import.stage_rows",
    version=1,
    scope="ledger",
    summary=(
        "Add the lines of a statement you read yourself to an import of your own in Finzytrack. State its account, "
        "currency, sign and date order; none is worked out for you. Send a long statement in batches (source_id), its "
        "balances with the last, each with what the statement calls it: money you owe or have. A line that cannot be "
        "read is listed with why. Your ledger is not changed."
    ),
    input=StageRows,
    output=RowsStaged,
    errors=(
        ErrorCode.SIGN_CONTRADICTS_BALANCE,
        ErrorCode.SOURCE_COMPLETE,
        ErrorCode.SOURCE_UNKNOWN,
        ErrorCode.ANCHOR_WRONG_KIND,
        ErrorCode.ANCHOR_NOT_OPEN,
        ErrorCode.ANCHOR_WRONG_CURRENCY,
        ErrorCode.CURRENCY_UNKNOWN,
        ErrorCode.ACCOUNT_UNKNOWN,
        ErrorCode.SESSION_UNKNOWN,
        ErrorCode.SESSION_STALE,
        ErrorCode.SESSION_HELD,
        ErrorCode.SESSION_UNREADABLE,
        ErrorCode.IMPORT_SESSIONS_FULL,
        ErrorCode.IMPORT_TOO_LARGE,
        ErrorCode.REQUEST_ID_REUSED,
    ),
    run=_stage_rows,
    queues=_parse_queue,
    own_answers=True,
    use_for=("import.rows",),
    not_for=("import.read_file",),
)

DRAFTS: Final[Op[Any, Any]] = Op(
    kind="query",
    name=DRAFTS_LIST,
    version=1,
    scope="ledger",
    summary=(
        "List the lines of one of your open imports in Finzytrack, a page at a time, each with its account posting "
        "and the category still to give. Give needs for only those to review, without a category, with one kind of "
        "match (same bank ID, a transfer's other half, possible duplicate) or left out. Rows that could not be read "
        "are no lines and are not listed: import_drafts_totals counts them."
    ),
    input=ListDrafts,
    output=DraftsPage,
    errors=(
        ErrorCode.SESSION_UNKNOWN,
        ErrorCode.SOURCE_UNKNOWN,
        ErrorCode.SESSION_UNREADABLE,
        ErrorCode.CURSOR_MISMATCH,
    ),
    run=_drafts,
    use_for=("import.lines",),
)

UPDATE: Final[Op[Any, Any]] = Op(
    kind="stage",
    name="import.drafts.update",
    version=1,
    scope="ledger",
    summary=(
        "Change the lines of your open import in Finzytrack: categories, texts, flags, tags and links (edits or "
        "scope), or keep or leave out one line (decide). Ask the user about each flagged line before you decide it, "
        "one line per call. All or nothing. A line's date, amount and statement account stay as read. Your ledger is "
        "not changed."
    ),
    input=UpdateDrafts,
    output=DraftsUpdated,
    errors=(
        ErrorCode.SESSION_UNKNOWN,
        ErrorCode.SESSION_STALE,
        ErrorCode.SESSION_HELD,
        ErrorCode.SESSION_UNREADABLE,
        ErrorCode.ACCOUNT_UNKNOWN,
        ErrorCode.IMPORT_LINE_UNKNOWN,
        ErrorCode.SEVERAL_CATEGORIES,
        ErrorCode.IMPORT_TOO_LARGE,
        ErrorCode.REQUEST_ID_REUSED,
    ),
    run=_update,
    queues=_update_queue,
    own_answers=True,
    use_for=("import.edit", "import.decide"),
    not_for=("txn.change",),
)

TOTALS: Final[Op[Any, Any]] = Op(
    kind="query",
    name="import.drafts.totals",
    version=1,
    scope="ledger",
    summary=(
        "Read what each file of one of your open imports adds up to (money in, money out, net, and its statement's "
        "balances) and how many lines are still to decide, left out and to save, and under each filter of "
        "import_drafts_list. Rows that could not be read are no lines: unread_rows counts them for each file, and "
        "they must be settled before the import can be saved."
    ),
    input=SessionRef,
    output=DraftsTotals,
    errors=(ErrorCode.SESSION_UNKNOWN, ErrorCode.SESSION_UNREADABLE),
    run=_totals,
    use_for=("import.totals",),
)

LIST: Final[Op[Any, Any]] = Op(
    kind="query",
    name="import.sessions.list",
    version=1,
    scope="ledger",
    summary=(
        "List your open imports in Finzytrack, oldest first, with their state, revision, last change and counts. "
        "An import stays until it is saved or discarded."
    ),
    input=NoInput,
    output=SessionList,
    errors=(ErrorCode.SESSION_UNREADABLE,),
    run=_list,
    use_for=("import.list",),
)

GET: Final[Op[Any, Any]] = Op(
    kind="query",
    name="import.sessions.get",
    version=1,
    scope="ledger",
    summary="Read one of your open imports: its state, revision, last change and counts.",
    input=SessionRef,
    output=SessionInfo,
    errors=(ErrorCode.SESSION_UNKNOWN, ErrorCode.SESSION_UNREADABLE),
    run=_get,
    use_for=("import.inspect",),
)

DISCARD: Final[Op[Any, Any]] = Op(
    kind="stage",
    name="import.sessions.discard",
    version=1,
    scope="ledger",
    summary=(
        "Discard one of your open imports and the work in it. Your ledger is not changed. Refused while its save has "
        "no known outcome."
    ),
    input=SessionCall,
    output=Discarded,
    errors=(
        ErrorCode.SESSION_UNKNOWN,
        ErrorCode.SESSION_HELD,
        ErrorCode.SESSION_UNREADABLE,
        ErrorCode.REQUEST_ID_REUSED,
    ),
    run=_discard,
    queues=_session_queue,
    own_answers=True,
    use_for=("import.discard",),
    not_for=("change.undo",),
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (PARSE_FILE, STAGE_ROWS, DRAFTS, UPDATE, TOTALS, LIST, GET, DISCARD)
