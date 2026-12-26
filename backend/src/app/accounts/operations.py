"""The accounts slice's operations (`design/specs/shared-layer.md` §5; S0231).

- **`accounts.list`** (ledger, query): every declared account (one with an `open` directive), `declared: true`, and
  every parent of one that no `open` names (every root, since Beancount refuses `open Expenses`, and e.g.
  `Expenses:Food` when only its children are opened), `declared: false` (S0243, BL-0421; owner, 2026-12-05: "Parents
  in the list (Recommended)"), in one name order, a page at a time (`limit` up to 1000: a picker reads every page),
  each with its canonical kind (`account_kind`, ADR-0024: `Assets`, `Liabilities`, `Equity`, `Income` or `Expenses`,
  also under custom root names). A declared account has the date of its `open` and of its `close` (null while open);
  an account opened twice keeps its earliest `open` (the mirror's `accounts` table). A parent has neither date: it is
  never open or closed. A parent is for filters (`account_match: subtree`), never a posting's account:
  `transactions.add` refuses it (INV-15). The parents come from the mirror (the engine's account grammar, EP-23). The
  name is ledger text (INV-09). `total` is not counted.

The order is the name's first `NAME_KEY_CHARS` characters, then the row (`app.mirror.listing`), so the cursor stays
bounded however long a name is.

- **`accounts.balances`** (ledger, query; Full weight: money; S0324, A-accounts AC1b): the same names in the same
  order and pages, each with its figure per commodity (`app.accounts.balances`): Assets, Liabilities and Equity (and
  an account of no known kind) the balance at the end of `as_of`; Income and Expenses the total from `period_from`
  (from the first posting without one) to `as_of`, both days included; with the cleared and pending parts, the
  account's own part when it has sub-accounts, the money in closed accounts below it (closed now: a `close` at any
  date, also after `as_of`), and its `document` entries.
  Every page also carries the roots' figures and the display precision of each commodity it shows: the ledger's
  (`commodities.display_precision`, AC1a), else 2. Exact decimal text in plain notation, never a float.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from decimal import Decimal
from typing import Any, Final, Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.accounts import balances
from app.domain import account_keys
from app.domain.accounts import KINDS, RECONCILED_KINDS
from app.domain.money import plain
from app.domain.text import UntrustedText
from app.domain.tolerance import balance_tolerance
from app.mirror.files import MirrorUnavailable
from app.mirror.listing import AccountRow, BalancePage, CheckRow, DirectiveList, Listing, MetaEntry, Step
from app.ops.context import OpContext, unavailable
from app.ops.fields import CivilDate, CivilDateInput, Money, Untrusted
from app.ops.op import Op
from app.ops.paging import (
    DEFAULT_LIMIT,
    MAX_CURSOR_CHARS,
    MAX_LIMIT,
    Cursor,
    Page,
    PageInput,
    decode_cursor,
    encode_cursor,
    filters_digest,
)
from app.platform.errors import AccountUnknownDetails, ErrorCode, error

__all__ = [
    "BALANCES",
    "GET",
    "LIST",
    "OPERATIONS",
    "AccountBalance",
    "AccountBalances",
    "AccountDetails",
    "AccountItem",
    "BalancesInput",
    "GetAccount",
    "ListAccounts",
]

NAME: Final = "accounts.list"


TEXT_MAX: Final = 500
NAME_MAX: Final = 1000


class ListAccounts(PageInput, frozen=True, extra="forbid"):
    """The page (`cursor`, `limit`) and the search."""

    text: str | None = Field(
        default=None,
        min_length=1,
        max_length=TEXT_MAX,
        description=(
            "Only accounts whose name or bank id (account_number, an ofx-bank-id) contains this text, ASCII case"
            " ignored."
        ),
    )


class BankId(BaseModel, frozen=True):
    """A bank id on the account's `open`, its key as found (`account_number`, `ofx-bank-id`); an `ofx-bank-id` that
    holds several ids, separated by spaces, gives one item per id."""

    key: Untrusted
    value: Untrusted


class AccountItem(BaseModel, frozen=True):
    """One account. `declared` false: a parent that no `open` names, with no dates, currencies or bank ids; use it only
    in filters, never as a posting's account. `currencies`: the commodities its `open` allows (null: any).
    `last_line`: the date of the latest posting in it or below it (scheduled ones too; null: none). `parent` and
    `segment`: where it sits in the tree (S0329)."""

    name: Untrusted
    account_kind: str | None
    reconciled_kind: bool = Field(
        description="Of a kind a bank or card statement reconciles (Assets, Liabilities): the Accounts page shows "
        "its reconciliation marker (S0337). Which of them has a marker is its checks' and bank ids'."
    )
    declared: bool
    open_date: CivilDate | None
    close_date: CivilDate | None
    currencies: list[str] | None
    last_line: CivilDate | None
    bank_ids: list[BankId]
    parent: Untrusted | None = Field(
        description="The account directly above it (null: a root), one of the names this list answers (S0329)."
    )
    segment: Untrusted = Field(description="The part of the name after its parent (a root: its whole name).")


def _cursor(row: AccountRow, *, digest: str, generation: str, forward: bool, op: str = NAME) -> str:
    text = encode_cursor(Cursor(op, digest, generation, "next" if forward else "prev", (row.key,), row.row))
    if len(text) > MAX_CURSOR_CHARS:  # the key is bounded (`app.mirror.listing`), so this is a bug of ours
        msg = f"a cursor of {len(text)} characters is over the cap"
        raise RuntimeError(msg)
    return text


def list_page(ctx: OpContext, inp: ListAccounts) -> Page[AccountItem]:
    pinned = ctx.read()
    digest = filters_digest({} if inp.text is None else {"text": inp.text})
    step = None
    if inp.cursor is not None:
        cursor = decode_cursor(inp.cursor, op=NAME, filters=digest, generation=pinned.generation)
        match cursor.keys:
            case (str() as key,) if isinstance(cursor.row_id, int):
                step = Step(key, cursor.row_id, forward=cursor.direction == "next")
            case _:
                raise error(ErrorCode.CURSOR_MISMATCH)
    read = pinned.reader.list_accounts(step, inp.limit, inp.text)
    if isinstance(read, MirrorUnavailable):
        raise unavailable(read)
    rows, before, after, extras = read
    return Page[AccountItem](
        items=[
            AccountItem(
                name=r.name.text,
                account_kind=r.account_kind,
                reconciled_kind=r.account_kind in RECONCILED_KINDS,
                declared=r.declared,
                open_date=r.open_date,
                close_date=r.close_date,
                currencies=_codes(extras[r.name.text].currencies),
                last_line=extras[r.name.text].last_line,
                bank_ids=[_bank_id(b) for b in extras[r.name.text].bank_ids],
                parent=extras[r.name.text].parent,
                segment=extras[r.name.text].segment,
            )
            for r in rows
        ],
        next_cursor=_cursor(rows[-1], digest=digest, generation=pinned.generation, forward=True)
        if rows and after
        else None,
        prev_cursor=_cursor(rows[0], digest=digest, generation=pinned.generation, forward=False)
        if rows and before
        else None,
        total=None,
    )


def _codes(codes: tuple[str, ...] | None) -> list[str] | None:
    return None if codes is None else list(codes)


def _bank_id(entry: tuple[UntrustedText, UntrustedText]) -> BankId:
    return BankId(key=entry[0].text, value=entry[1].text)


LIST = Op(
    name=NAME,
    version=1,
    kind="query",
    scope="ledger",
    summary=(
        "List the ledger's accounts by name, a page at a time, with their type, open and close dates, allowed"
        " currencies, the date of their latest line, their bank ids, and the parent each sits under; text finds an"
        " account by its name or a bank id. Parents no open names are listed too, marked declared false, for filters"
        " only: never use one as a posting's account."
    ),
    input=ListAccounts,
    output=Page[AccountItem],
    errors=(ErrorCode.CURSOR_STALE, ErrorCode.CURSOR_MISMATCH),
    run=list_page,
    use_for=("accounts.names",),
    not_for=("accounts.balance",),
)


# -- accounts.balances -------------------------------------------------------------------------------------------------

BALANCES_NAME: Final = "accounts.balances"
FALLBACK_DIGITS: Final = 2
"""The display precision of a commodity the ledger wrote no number in (A-accounts Finance meaning 8's last step; its
ISO 4217 step is BL-0560)."""


class BalancesInput(PageInput, frozen=True, extra="forbid"):
    """The period: balances at the end of `as_of`; Income and Expenses totalled from `period_from` (included; from the
    first posting when left out) to `as_of` (included). The window sends today's date for "All" and "Year to date"."""

    as_of: CivilDateInput = Field(description="Balances at the end of this day (YYYY-MM-DD).")
    period_from: CivilDateInput | None = Field(
        default=None,
        description="Income and expenses are totalled from this day (YYYY-MM-DD, included); none: from the start.",
    )

    @model_validator(mode="after")
    def _period(self) -> Self:
        if self.period_from is not None and self.period_from > self.as_of:  # ISO dates compare as text
            msg = "period_from must be on or before as_of"
            raise ValueError(msg)
        return self


class CommodityBalance(BaseModel, frozen=True):
    """One commodity of an account's figure, with all its sub-accounts: `units` counts pending (`!`) transactions,
    `cleared_units` leaves them out, `pending_units` is their difference; `own_units` is what the account holds
    itself, null when it has no sub-account holding postings."""

    commodity: str
    units: Money
    cleared_units: Money
    pending_units: Money
    own_units: Money | None


class ClosedUnits(BaseModel, frozen=True):
    commodity: str
    units: Money


class ClosedAccount(BaseModel, frozen=True):
    """One closed account below, with the date of its `close` and what it holds itself, in each commodity it holds a
    non-zero amount in (S0329, BL-0561): one term of `InClosedAccounts.units`."""

    account: Untrusted
    close_date: CivilDate
    units: list[ClosedUnits]


class InClosedAccounts(BaseModel, frozen=True):
    """What closed accounts below the account hold themselves: how many hold money, the sums per commodity, and each
    of those accounts by name (`items`, by name). Closed means closed now: an account with a `close` at any date, also
    one after `as_of` (its `close_date` then says so), so at a past `as_of` this may count money that was then in an
    open account."""

    accounts: int
    units: list[ClosedUnits]
    items: list[ClosedAccount]


class AccountBalance(BaseModel, frozen=True):
    """One account's figure. `basis` `balance`: at the end of `as_of`; `period`: the total over the period."""

    name: Untrusted
    account_kind: str | None
    basis: Literal["balance", "period"]
    commodities: list[CommodityBalance]
    in_closed: InClosedAccounts | None
    document_count: int


class CommodityPrecision(BaseModel, frozen=True):
    """How many decimals to show a commodity with: the ledger's display precision, else 2."""

    commodity: str
    digits: int


class AccountBalances(BaseModel, frozen=True):
    """A page of `accounts.list`'s accounts with their figures (`items`, the cursors; `total` is not counted), the
    roots' figures (on every page), the precision of each commodity the page shows and the ledger's operating
    currencies."""

    items: list[AccountBalance]
    next_cursor: str | None
    prev_cursor: str | None
    total: int | None
    roots: list[AccountBalance]
    precision: list[CommodityPrecision]
    operating_currencies: list[str] = Field(
        description="The ledger's operating currencies (option operating_currency), in its order (S0329)."
    )


def _balance(name: str, kind: str | None, read: BalancePage) -> AccountBalance:
    f = balances.figures_of(name, kind, read.held, read.parent, read.closed)
    return AccountBalance(
        name=name,
        account_kind=kind,
        basis=f.basis,
        commodities=[
            CommodityBalance(
                commodity=c.commodity,
                units=plain(c.units),
                cleared_units=plain(c.cleared),
                pending_units=plain(c.pending),
                own_units=None if c.own is None else plain(c.own),
            )
            for c in f.commodities
        ],
        in_closed=None
        if f.in_closed is None
        else InClosedAccounts(
            accounts=f.in_closed.accounts,
            units=[ClosedUnits(commodity=c, units=plain(u)) for c, u in f.in_closed.units],
            items=[
                ClosedAccount(
                    account=i.account,
                    close_date=read.close_dates[i.account],
                    units=[ClosedUnits(commodity=c, units=plain(u)) for c, u in i.units],
                )
                for i in f.in_closed.items
            ],
        ),
        document_count=read.documents.get(name, 0),
    )


def _root_rank(kind: str | None, name: str) -> tuple[int, str]:
    return (KINDS.index(kind), "") if kind in KINDS else (len(KINDS), name)


def balances_page(ctx: OpContext, inp: BalancesInput) -> AccountBalances:
    pinned = ctx.read()
    digest = filters_digest({"as_of": inp.as_of, "period_from": inp.period_from})
    step = None
    if inp.cursor is not None:
        cursor = decode_cursor(inp.cursor, op=BALANCES_NAME, filters=digest, generation=pinned.generation)
        match cursor.keys:
            case (str() as key,) if isinstance(cursor.row_id, int):
                step = Step(key, cursor.row_id, forward=cursor.direction == "next")
            case _:
                raise error(ErrorCode.CURSOR_MISMATCH)
    read = pinned.reader.balance_page(step, inp.limit, inp.as_of, inp.period_from)
    if isinstance(read, MirrorUnavailable):
        raise unavailable(read)
    rows = read.rows
    roots = sorted(
        (name for name, up in read.parent.items() if up is None), key=lambda n: _root_rank(read.kinds.get(n), n)
    )
    return AccountBalances(
        items=[_balance(r.name.text, r.account_kind, read) for r in rows],
        next_cursor=_cursor(rows[-1], digest=digest, generation=pinned.generation, forward=True, op=BALANCES_NAME)
        if rows and read.after
        else None,
        prev_cursor=_cursor(rows[0], digest=digest, generation=pinned.generation, forward=False, op=BALANCES_NAME)
        if rows and read.before
        else None,
        total=None,
        roots=[_balance(n, read.kinds.get(n), read) for n in roots],
        precision=[
            CommodityPrecision(commodity=c, digits=FALLBACK_DIGITS if d is None else d)
            for c, d in sorted(read.precision.items())
        ],
        operating_currencies=list(read.operating_currencies),
    )


BALANCES = Op(
    name=BALANCES_NAME,
    version=1,
    kind="query",
    scope="ledger",
    summary=(
        "The accounts' balances, paged in accounts_list's order: Assets, Liabilities and Equity at the end of as_of;"
        " Income and Expenses from period_from to as_of. Per commodity, in units (never converted): with all"
        " sub-accounts, cleared and pending (!) parts and a parent's own; also money in accounts closed now with"
        " close dates, the roots' totals, precision and operating currencies."
    ),
    input=BalancesInput,
    output=AccountBalances,
    errors=(ErrorCode.CURSOR_STALE, ErrorCode.CURSOR_MISMATCH),
    run=balances_page,
    use_for=("accounts.balance",),
    not_for=("txn.totals",),
)

# -- accounts.get ------------------------------------------------------------------------------------------------------

GET_NAME: Final = "accounts.get"


class GetAccount(BaseModel, frozen=True, extra="forbid"):
    """One account by its full name (exactly as the ledger writes it), and where each of its three lists starts: each
    list is paged on its own, newest first; a list's cursor comes from that list's page."""

    account: str = Field(min_length=1, max_length=NAME_MAX, description="The account's full name.")
    checks_cursor: str | None = Field(default=None, max_length=MAX_CURSOR_CHARS)
    notes_cursor: str | None = Field(default=None, max_length=MAX_CURSOR_CHARS)
    documents_cursor: str | None = Field(default=None, max_length=MAX_CURSOR_CHARS)
    limit: int = Field(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT, description="The size of each list's page.")


class MetaItem(BaseModel, frozen=True):
    """A metadata key and its value as the ledger writes it (an amount `10.50 USD`, a boolean `TRUE`, a date or a
    number as its text; null: the key has no value)."""

    key: Untrusted
    value: Untrusted | None


class OpenLine(BaseModel, frozen=True):
    """The account's `open` (its earliest): `currencies` null allows any; `booking` null: the ledger's default;
    `key_digest` null: no file holds it (a plugin's), so nothing can edit it."""

    date: CivilDate
    currencies: list[str] | None
    booking: str | None
    meta: list[MetaItem]
    key_digest: str | None


class CloseLine(BaseModel, frozen=True):
    """The account's latest `close`, with its `reason` as written (null: none)."""

    date: CivilDate
    reason: Untrusted | None
    key_digest: str | None


class AccountCounts(BaseModel, frozen=True):
    """All time, in the account and its sub-accounts: postings (`lines`), transactions, and the first and last date."""

    lines: int
    transactions: int
    first: CivilDate | None
    last: CivilDate | None


class DirectiveRef(BaseModel, frozen=True):
    """A reference to a directive that is not a transaction (conventions §4): what an edit or delete targets."""

    kind: Literal["balance", "note", "document"]
    account: Untrusted
    date: CivilDate
    key_digest: str


class PadFill(BaseModel, frozen=True):
    """The padding Beancount made for a check: the `pad`'s date and source account, and the amount it padded into
    this account (null when it cannot be told)."""

    date: CivilDate
    source: Untrusted
    units: Money | None


class BalanceCheck(BaseModel, frozen=True):
    """A balance check (`balance`): `day_end` is the day whose end it checks (its date is the day after), `amount` as
    written, `passes` Beancount's verdict, `off_by` Beancount's difference when it fails (the ledger's balance minus
    the check's amount: -157.00 means the ledger has 157.00 less), `pad` the padding that fed it, `tolerance` how far
    the ledger may be off and still pass. `target` null: no file holds it (a plugin's), so nothing can edit it."""

    target: DirectiveRef | None
    day_end: CivilDate
    commodity: str
    amount: Money
    passes: bool
    off_by: Money | None
    pad: PadFill | None
    tolerance: Money | None = Field(
        description=(
            "How far the ledger may be off and still pass, as Beancount computes it: the check's own ~ tolerance,"
            " else 2 x the ledger's tolerance_multiplier x one unit of the amount's last written decimal (6992.00"
            " EUR: 0.010), else 0 for an amount written with no decimals; null when the multiplier is no number"
            " (S0328)."
        )
    )


class AccountNote(BaseModel, frozen=True):
    target: DirectiveRef | None
    date: CivilDate
    comment: Untrusted


class AccountDocument(BaseModel, frozen=True):
    """A document of the account: `path` as Beancount has it; `source` `ledger` (a `document` line), `folder` (found
    in the ledger's documents folder: remove the file there to detach it) or null (made by a plugin)."""

    target: DirectiveRef | None
    date: CivilDate
    path: Untrusted
    source: Literal["ledger", "folder"] | None


class RecognisedKey(BaseModel, frozen=True):
    """One of the account's own metadata keys that Finzytrack recognises (`key` in kebab case), the spelling the ledger
    wrote, and whether it applies to this account (false: kept, but not used for an account like this one)."""

    key: str
    spelling_found: Untrusted
    applies: bool


class LastPad(BaseModel, frozen=True):
    """The account's newest `pad`: its date and the account it padded from."""

    date: CivilDate
    source: Untrusted


class AccountDetails(BaseModel, frozen=True):
    """One account: its kind, `declared` (false: a parent no `open` names, with no `open`), its `open` and latest
    `close`, all-time counts with its sub-accounts, a page of its balance checks, notes and documents (newest first),
    its recognised metadata keys, and its newest `pad`."""

    name: Untrusted
    account_kind: str | None
    declared: bool
    open: OpenLine | None
    close: CloseLine | None
    counts: AccountCounts
    checks: Page[BalanceCheck]
    notes: Page[AccountNote]
    documents: Page[AccountDocument]
    recognised: list[RecognisedKey]
    last_pad: LastPad | None


def _list_step(which: DirectiveList, text: str | None, *, account: str, generation: str) -> Step | None:
    if text is None:
        return None
    cursor = decode_cursor(text, op=GET_NAME, filters=_list_digest(account, which), generation=generation)
    match cursor.keys:
        case (str() as key,) if isinstance(cursor.row_id, int):
            return Step(key, cursor.row_id, forward=cursor.direction == "next")
        case _:
            raise error(ErrorCode.CURSOR_MISMATCH)


def _list_digest(account: str, which: DirectiveList) -> str:
    return filters_digest({"account": account, "list": which})


def _page[R, T](
    listing: Listing[R], item: Callable[[R], T], row: Callable[[R], tuple[str, int]], digest: str, generation: str
) -> Page[T]:
    def cursor(r: R, *, forward: bool) -> str:
        key, row_id = row(r)
        return encode_cursor(Cursor(GET_NAME, digest, generation, "next" if forward else "prev", (key,), row_id))

    rows = listing.rows
    return Page[T](
        items=[item(r) for r in rows],
        next_cursor=cursor(rows[-1], forward=True) if rows and listing.after else None,
        prev_cursor=cursor(rows[0], forward=False) if rows and listing.before else None,
        total=None,
    )


def _ref(
    kind: Literal["balance", "note", "document"], account: str, date: str, digest: str | None
) -> DirectiveRef | None:
    return None if digest is None else DirectiveRef(kind=kind, account=account, date=date, key_digest=digest)


def _day_before(date: str) -> str:
    return (dt.date.fromisoformat(date) - dt.timedelta(days=1)).isoformat()


def check_tolerance(check: CheckRow, multiplier: str | None) -> str | None:
    """The check's tolerance as Beancount computes it (`app.domain.tolerance`; S0328, BL-0570), from the amount as
    written, its own `~` tolerance and the ledger's multiplier, in plain notation; None when it cannot be told."""
    amount = Decimal(check.amount)  # exact: the mirror's plain decimal text, as written (`_amount`)
    written = None if check.tolerance is None else Decimal(check.tolerance)  # exact: the mirror's plain decimal text
    factor = None if multiplier is None else Decimal(multiplier)  # exact: the mirror's plain decimal text
    tolerance = balance_tolerance(amount, factor, written)
    return None if tolerance is None else plain(tolerance)


def _meta(entries: tuple[MetaEntry, ...]) -> list[MetaItem]:
    return [MetaItem(key=e.key.text, value=None if e.value is None else e.value.text) for e in entries]


def get_account(ctx: OpContext, inp: GetAccount) -> AccountDetails:
    pinned = ctx.read()
    generation = pinned.generation
    name = inp.account
    steps: dict[DirectiveList, Step | None] = {
        "checks": _list_step("checks", inp.checks_cursor, account=name, generation=generation),
        "notes": _list_step("notes", inp.notes_cursor, account=name, generation=generation),
        "documents": _list_step("documents", inp.documents_cursor, account=name, generation=generation),
    }
    read = pinned.reader.account_detail(name, steps, inp.limit)
    if isinstance(read, MirrorUnavailable):
        raise unavailable(read)
    if read is None:
        raise error(ErrorCode.ACCOUNT_UNKNOWN, AccountUnknownDetails((name,)))
    opened, closed = read.open, read.close
    meta = () if opened is None else opened.meta
    return AccountDetails(
        name=read.row.name.text,
        account_kind=read.row.account_kind,
        declared=read.row.declared,
        open=None
        if opened is None
        else OpenLine(
            date=opened.date,
            currencies=_codes(opened.currencies),
            booking=opened.booking,
            meta=_meta(opened.meta),
            key_digest=opened.key_digest,
        ),
        close=None
        if closed is None
        else CloseLine(
            date=closed.date, reason=None if closed.reason is None else closed.reason.text, key_digest=closed.key_digest
        ),
        counts=AccountCounts(
            lines=read.counts.lines,
            transactions=read.counts.transactions,
            first=read.counts.first,
            last=read.counts.last,
        ),
        checks=_page(
            read.checks,
            lambda c: BalanceCheck(
                target=_ref("balance", name, c.date, c.key_digest),
                day_end=_day_before(c.date),
                commodity=c.commodity,
                amount=c.amount,
                passes=c.passed,
                off_by=c.off_by,
                pad=None
                if c.padding is None
                else PadFill(date=c.padding.date, source=c.padding.source.text, units=c.padding.units),
                tolerance=check_tolerance(c, read.multiplier),
            ),
            lambda c: (c.date, c.row),
            _list_digest(name, "checks"),
            generation,
        ),
        notes=_page(
            read.notes,
            lambda n: AccountNote(target=_ref("note", name, n.date, n.key_digest), date=n.date, comment=n.comment.text),
            lambda n: (n.date, n.row),
            _list_digest(name, "notes"),
            generation,
        ),
        documents=_page(
            read.documents,
            lambda d: AccountDocument(
                target=_ref("document", name, d.date, d.key_digest), date=d.date, path=d.path.text, source=d.source
            ),
            lambda d: (d.date, d.row),
            _list_digest(name, "documents"),
            generation,
        ),
        recognised=[
            RecognisedKey(key=r.key, spelling_found=r.spelling_found, applies=r.applies)
            for r in account_keys.recognised(
                read.row.account_kind,
                [(e.key.text, "" if e.value is None else e.value.text) for e in meta],
                read.commodities,
                read.is_currency,
                read.operating,
            )
        ],
        last_pad=None if read.last_pad is None else LastPad(date=read.last_pad[0], source=read.last_pad[1].text),
    )


GET = Op(
    name=GET_NAME,
    version=1,
    kind="query",
    scope="ledger",
    summary=(
        "One account in detail: its open (currencies, booking, metadata as written) and close, all-time counts of"
        " lines and transactions with its sub-accounts, its balance checks (Beancount's verdict and, when one fails,"
        " the ledger's balance minus the check), notes and documents (newest first, each list paged with its own"
        " cursor), its investment keys and its newest pad."
    ),
    input=GetAccount,
    output=AccountDetails,
    errors=(ErrorCode.ACCOUNT_UNKNOWN, ErrorCode.CURSOR_STALE, ErrorCode.CURSOR_MISMATCH),
    run=get_account,
    use_for=("accounts.detail",),
    not_for=("accounts.balance",),
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (LIST, BALANCES, GET)
