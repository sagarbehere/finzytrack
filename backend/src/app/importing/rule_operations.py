"""The workspace's parsing rules as operations (A-import B.2 "Rules", B.7 I11; CAP-IMP-RULES-TABULAR,
CAP-IMP-SEED-RULES; S1537): `import.rules.list`, `import.rules.get` and `import.rules.try`, for the window and AI apps.
All three read and write nothing. They share the RuleStore's reader (`app.importing.rules.store`), its lookup by name
(`rules.choice.named`) and the statement readers (`app.importing.statement_files`) with `import.parse_file`.

- **`list`**: every rule file, those that can be used first, each with the state of its account (T16: a rule whose
  account is closed or not in the ledger is read all the same); one that cannot be used has its reason. `template`
  lists the examples Finzytrack ships instead (`app.content.rule_templates`).
- **`get`**: one rule by its name, with its text. A file that holds no rule (not YAML, not one mapping, too large, not
  readable) has no name, so nothing of it is ever answered but its file name and the reason: it may be any file.
- **`try`**: what a rule makes of a CSV, XLS or XLSX file, without an import: the buckets (INV-14) and the lines, a page
  at a time. The rule is a saved one (`rule`) or a text that is not saved (`rule_text`, at most 64 KiB). The account is
  only told, never refused. The currency is the rule's, else its account's one `open` currency, else not stated, and
  the amounts' decimals are then not checked. A rule without `column_count` is `COLUMNS_NOT_CONFIRMED`, as in an import.

**Each page is a whole reading of the file** (two passes, as an import's) and answers the same buckets; nothing is kept
between pages. A cursor holds the sha256 of the file's bytes, a digest of the rule's bytes and the currency, and a
place among the lines. One made for another reading is `RULE_TRY_CHANGED`, whatever changed; there is no place to read
on from, since the two readings may not have a line in common.

**A try ends at the next row it reads** (`statement_files.outcomes`) once the workspace has closed, its client has left
(`OpContext.left`) or the window has started a newer one (`OpContext.replaced`, T7: its editor shows one result). The
last is told to a window that still waits: `RULE_TRY_REPLACED`. An AI app's tries never end each other.

**Window only** (T15): a rejected entry's `raw_line`, its first row's text. Every other reason and message quotes
nothing of the statement. A rule's text goes to an AI app marked untrusted (INV-09): it is the user's own setting.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
from collections.abc import Iterable
from decimal import Decimal
from typing import Annotated, Any, Final, Literal, Self, cast

from pydantic import BaseModel, Field, model_validator

from app.content.rule_templates import RULE_TEMPLATES
from app.domain.money import plain
from app.importing.core.buckets import Line
from app.importing.core.tabular import ColumnsNotConfirmed
from app.importing.edits import Text
from app.importing.operations import (
    AnchorPosting,
    BucketCounts,
    FileRef,
    NotTransactionRow,
    RejectedRow,
    Unlisted,
    opened_statement,
    workspace_rules,
)
from app.importing.reading import SourceRows, buckets_json
from app.importing.rules.choice import NamedInvalid, NamedUnknown, named
from app.importing.rules.model import RuleInvalid, RuleRead, TabularRule, for_statement, shown
from app.importing.rules.store import DUPLICATE, MAX_RULE_BYTES, RuleFile, Unusable, read_bytes
from app.importing.statement_files import RULE_EXTENSIONS, Stopped, file_kind, outcomes
from app.mirror.files import MirrorUnavailable
from app.mirror.listing import AnchorFacts
from app.ops.context import OpContext, unavailable
from app.ops.fields import CivilDate, Untrusted
from app.ops.op import Op
from app.ops.paging import Page, PageInput
from app.platform.errors import (
    ColumnsNotConfirmedDetails,
    ErrorCode,
    MirrorUnavailableDetails,
    RuleInvalidDetails,
    RuleUnknownDetails,
    error,
)
from app.platform.window_only import WindowOnly

__all__ = ["OPERATIONS"]

TRY: Final = "import.rules.try"
CURSOR_FORMAT: Final = 1
MAX_NAME: Final = 1024
RuleName = Annotated[Text, Field(min_length=1, max_length=MAX_NAME)]
Template = Annotated[
    bool,
    Field(
        description=(
            "True for the example rules Finzytrack ships instead of the workspace's own. They are read only: an "
            "import never uses one."
        )
    ),
]


class ListRules(BaseModel, frozen=True, extra="forbid"):
    template: Template = False


class GetRule(BaseModel, frozen=True, extra="forbid"):
    name: RuleName = Field(description="The rule's name, as import.rules.list gives it.")
    template: Template = False


class RuleAccount(BaseModel, frozen=True):
    """The account a rule names (its `default_account`), and what the ledger says of it."""

    name: Untrusted
    state: Literal["open", "closed", "unknown"] = Field(
        description=(
            "closed: the ledger closes it, on closed_on; unknown: the ledger has no such account. The rule reads files "
            "all the same; an import then needs another account, unless every line is from before the closing."
        )
    )
    closed_on: CivilDate | None


class RuleWarning(BaseModel, frozen=True):
    """Something in the rule that is not read, such as a misspelt key."""

    key: Untrusted
    message: Untrusted


class RuleProblem(BaseModel, frozen=True):
    """Why the rule cannot be used."""

    key: str | None = Field(description="The key at fault; null when the file holds no rule or cannot be read.")
    message: str


class RuleInfo(BaseModel, frozen=True):
    """A rule file for CSV, XLS and XLSX statements."""

    file: Untrusted | None = Field(description="Null for a rule given as a text, which is in no file.")
    name: Untrusted | None = Field(description="Null when the file gives no name.")
    problem: RuleProblem | None = Field(description="Null for a rule that can be used.")
    warnings: list[RuleWarning]
    account: RuleAccount | None = Field(description="Null when the rule names none, or cannot be used.")
    currency: Untrusted | None
    column_count: int | None = Field(
        description="Null while the rule does not say how many columns the bank's file has: it then reads no line."
    )


class RuleList(BaseModel, frozen=True):
    """The rules that can be used, then those that cannot; each by file name."""

    rules: list[RuleInfo]


class RuleText(BaseModel, frozen=True):
    rule: RuleInfo
    text: Untrusted = Field(description="The rule as it is written (YAML), its comments included.")


class TryRule(PageInput, frozen=True, extra="forbid"):
    file: FileRef
    rule: RuleName | None = Field(default=None, description="A rule of the workspace, by its name.")
    rule_text: Annotated[Text, Field(max_length=MAX_RULE_BYTES)] | None = Field(
        default=None,
        description="A rule's whole text (YAML) instead, to see what it does before it is saved. At most 64 KiB.",
    )

    @model_validator(mode="after")
    def _one_rule(self) -> Self:
        if (self.rule is None) == (self.rule_text is None):
            msg = "give exactly one of rule and rule_text"
            raise ValueError(msg)
        return self


class TriedRejectedRow(RejectedRow, frozen=True):
    """As `RejectedRow`."""

    raw_line: Annotated[Untrusted, WindowOnly] = Field(description="The text of the row `row`, cut when it is long.")


class TriedBuckets(BaseModel, frozen=True):
    """Every row of the file in one bucket (INV-14), counted and listed as an import's source has them: `rows` is
    `lines` and every row `counts` counts; each list has at most 1,000 entries, and `unlisted` the rows past them."""

    rows: int
    lines: int
    not_transactions: list[NotTransactionRow]
    rejected: list[TriedRejectedRow]
    counts: BucketCounts
    unlisted: Unlisted


class TriedLine(BaseModel, frozen=True):
    """A line as the rule reads it. It is in no import, so it has no id and nothing to decide."""

    row: int
    date: CivilDate
    payee: Untrusted
    narration: Untrusted
    memo: Untrusted | None
    anchor: AnchorPosting = Field(description="The account's side: plus is money into the account.")


class Tried(BaseModel, frozen=True):
    file: Untrusted = Field(description="The file's name.")
    kind: Literal["csv", "xlsx", "xls"]
    rule: RuleInfo
    currency: Untrusted | None = Field(
        description=(
            "The currency the amounts are read in: the rule's, else the only one its account is open in. Null when "
            "neither says: how many decimals an amount may have is then not checked. An import also checks that your "
            "ledger takes it."
        )
    )
    buckets: TriedBuckets
    lines: Page[TriedLine]


def _list(ctx: OpContext, inp: ListRules) -> RuleList:
    ctx.read()  # the answer's ledger_version, also when there is no rule
    infos = [_info(ctx, f) for f in _files(ctx, template=inp.template)]
    return RuleList(rules=sorted(infos, key=lambda one: one.problem is not None))  # stable: by file name in each


def _get(ctx: OpContext, inp: GetRule) -> RuleText:
    ctx.read()
    file = _named(_files(ctx, template=inp.template), inp.name)
    return RuleText(rule=_info(ctx, file), text=cast("str", file.text))  # a file with a name has its text


def _files(ctx: OpContext, *, template: bool) -> tuple[RuleFile, ...]:
    return tuple(read_bytes(t.encode(), f) for f, t in RULE_TEMPLATES) if template else workspace_rules(ctx)


def _named(files: Iterable[RuleFile], name: str) -> RuleFile:
    match named(tuple(files), name):
        case NamedUnknown():
            raise error(ErrorCode.RULE_UNKNOWN, RuleUnknownDetails(name))
        case NamedInvalid(key=key, why=why):
            raise error(ErrorCode.RULE_INVALID, RuleInvalidDetails(name, key, why))
        case file:
            return file


def _info(ctx: OpContext, file: RuleFile) -> RuleInfo:
    read = file.read
    rule = read.rule if isinstance(read, RuleRead) and not file.duplicate else None
    return RuleInfo(
        file=shown(file.file) or None,  # a text that is not saved has none
        name=file.name,
        problem=_problem(file),
        warnings=[RuleWarning(key=w.key, message=w.message) for w in read.warnings]
        if isinstance(read, RuleRead)
        else [],
        account=None if rule is None or rule.default_account is None else _account(ctx, rule.default_account),
        currency=None if rule is None else rule.default_currency,
        column_count=None if rule is None else rule.column_count,
    )


def _problem(file: RuleFile) -> RuleProblem | None:
    if file.duplicate:
        return RuleProblem(key="name", message=DUPLICATE)
    match file.read:
        case RuleRead():
            return None
        case RuleInvalid(key=key, why=why):
            return RuleProblem(key=key, message=why)
        case Unusable(message=message):
            return RuleProblem(key=None, message=message)


def _facts(ctx: OpContext, account: str) -> AnchorFacts | None:
    facts = ctx.read().reader.anchor_facts(account)
    if isinstance(facts, MirrorUnavailable):
        raise unavailable(facts)
    return facts


def _account(ctx: OpContext, name: str) -> RuleAccount:
    facts = _facts(ctx, name)
    if facts is None:
        return RuleAccount(name=name, state="unknown", closed_on=None)
    return RuleAccount(name=name, state="open" if facts.close_date is None else "closed", closed_on=facts.close_date)


def _try(ctx: OpContext, inp: TryRule) -> Tried:
    ctx.read()  # the answer's ledger_version, also when the rule names no account
    file = _rule_file(ctx, inp)
    rule = _usable(file)
    currency = rule.default_currency or _only_currency(ctx, rule.default_account)
    with opened_statement(inp.file.path, RULE_EXTENSIONS) as f:
        reading = [f.sha256, hashlib.sha256(json.dumps([file.sha256, currency]).encode()).hexdigest()]
        offset = 0 if inp.cursor is None else _place(inp.cursor, reading)
        kind = file_kind(inp.file.path, f.file)
        try:
            read = outcomes(f.file, kind, for_statement(rule, currency), lambda: _ended(ctx), raw_lines=True)
        except Stopped:
            # when the workspace closed, the gate's own refusal replaces this; nobody reads it when the client left
            if ctx.replaced() and not ctx.stopped():
                raise error(ErrorCode.RULE_TRY_REPLACED) from None
            raise error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails("busy")) from None
    if isinstance(read, ColumnsNotConfirmed):
        titles = tuple(t.text for t in read.titles)  # the file's text: a window-only field (T15, S1531)
        details = ColumnsNotConfirmedDetails(rule.name, read.proposal, read.title_row, titles)
        raise error(ErrorCode.COLUMNS_NOT_CONFIRMED, details)
    return Tried(
        file=shown(f.name),
        kind=cast('Literal["csv", "xlsx", "xls"]', kind),  # RULE_EXTENSIONS has no OFX
        rule=_info(ctx, file),
        currency=currency,
        buckets=TriedBuckets.model_validate(buckets_json(read)),
        lines=_page(read, rule.default_account, currency, offset, inp.limit, reading),
    )


def _ended(ctx: OpContext) -> bool:
    return ctx.stopped() or ctx.left() or ctx.replaced()


def _rule_file(ctx: OpContext, inp: TryRule) -> RuleFile:
    if inp.rule_text is None:
        return _named(workspace_rules(ctx), cast("str", inp.rule))
    return read_bytes(inp.rule_text.encode(), "")


def _usable(file: RuleFile) -> TabularRule:
    match file.read:
        case RuleRead(rule=rule):
            return rule
        case RuleInvalid(key=key, why=why):
            raise error(ErrorCode.RULE_INVALID, RuleInvalidDetails(file.name, key, why))
        case Unusable(message=message):  # only a text given: a file like this has no name to be asked for by
            raise error(ErrorCode.RULE_INVALID, RuleInvalidDetails(None, "rule_text", message))


def _only_currency(ctx: OpContext, account: str | None) -> str | None:
    facts = None if account is None else _facts(ctx, account)
    return facts.currencies[0] if facts is not None and len(facts.currencies) == 1 else None


def _page(
    read: SourceRows, account: str | None, currency: str | None, offset: int, limit: int, reading: list[str]
) -> Page[TriedLine]:
    end = offset + limit
    return Page[TriedLine](
        items=[_line(x, account, currency) for x in read.lines[offset:end]],
        next_cursor=_cursor(reading, end) if end < len(read.lines) else None,
        prev_cursor=None,
        total=len(read.lines),
    )


def _line(line: Line, account: str | None, currency: str | None) -> TriedLine:
    return TriedLine(
        row=line.row,
        date=line.date.isoformat(),
        payee=line.payee.text,
        narration=line.narration.text,
        memo=line.memo.text or None,  # as a draft's
        anchor=AnchorPosting(account=account, amount=plain(line.amount), currency=currency),
    )


def _cursor(reading: list[str], offset: int) -> str:
    raw = json.dumps([CURSOR_FORMAT, TRY, *reading, offset], separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode("ascii")).decode("ascii").rstrip("=")


def _place(text: str, reading: list[str]) -> int:
    """Where the page a cursor names starts: `RULE_TRY_CHANGED` for a cursor of another reading, `CURSOR_MISMATCH` for
    any text that is no cursor of a try."""
    try:
        raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
        value: Any = json.loads(raw.decode("ascii"), parse_float=Decimal)  # a float is no place: refused below
    except (binascii.Error, ValueError, RecursionError):
        raise error(ErrorCode.CURSOR_MISMATCH) from None
    match value:
        case [1, "import.rules.try", str(file), str(rule), int(offset)] if type(offset) is int and offset >= 0:
            if [file, rule] != reading:
                raise error(ErrorCode.RULE_TRY_CHANGED)
            return offset
        case _:
            raise error(ErrorCode.CURSOR_MISMATCH)


LIST_RULES: Final[Op[Any, Any]] = Op(
    kind="query",
    name="import.rules.list",
    version=1,
    scope="ledger",
    summary=(
        "List the parsing rules that tell Finzytrack how to read a bank's CSV, XLS or XLSX file: each one's account, "
        "currency and whether it can be used, and if not, why. Rules for emails are not listed: Finzytrack does not "
        "read them yet."
    ),
    input=ListRules,
    output=RuleList,
    errors=(),
    run=_list,
    use_for=("import.rules",),
)

GET_RULE: Final[Op[Any, Any]] = Op(
    kind="query",
    name="import.rules.get",
    version=1,
    scope="ledger",
    summary="Read one parsing rule by its name: its text as written, and what Finzytrack makes of it.",
    input=GetRule,
    output=RuleText,
    errors=(ErrorCode.RULE_UNKNOWN, ErrorCode.RULE_INVALID),
    run=_get,
    use_for=("import.rule",),
)

TRY_RULE: Final[Op[Any, Any]] = Op(
    kind="query",
    name=TRY,
    version=1,
    scope="ledger",
    summary=(
        "Read a CSV, XLS or XLSX statement with a parsing rule, saved or given as text, and see every line it makes "
        "and every row it cannot read, a page at a time. Nothing is imported or saved."
    ),
    input=TryRule,
    output=Tried,
    errors=(
        ErrorCode.FILE_UNREADABLE,
        ErrorCode.RULE_UNKNOWN,
        ErrorCode.RULE_INVALID,
        ErrorCode.COLUMNS_NOT_CONFIRMED,
        ErrorCode.RULE_TRY_REPLACED,
        ErrorCode.RULE_TRY_CHANGED,
        ErrorCode.CURSOR_MISMATCH,
    ),
    run=_try,
    transport="post",
    stops_when_left=True,
    newest_only=True,
    use_for=("import.try_rule",),
    not_for=("import.read_file",),
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (LIST_RULES, GET_RULE, TRY_RULE)
