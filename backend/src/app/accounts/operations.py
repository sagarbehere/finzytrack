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

from typing import Any, Final, Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.accounts import balances
from app.domain.accounts import KINDS
from app.domain.money import plain
from app.mirror.files import MirrorUnavailable
from app.mirror.listing import AccountRow, BalancePage, Step
from app.ops.context import OpContext, unavailable
from app.ops.fields import CivilDate, CivilDateInput, Money, Untrusted
from app.ops.op import Op
from app.ops.paging import MAX_CURSOR_CHARS, Cursor, Page, PageInput, decode_cursor, encode_cursor, filters_digest
from app.platform.errors import ErrorCode, error

__all__ = [
    "BALANCES",
    "LIST",
    "OPERATIONS",
    "AccountBalance",
    "AccountBalances",
    "AccountItem",
    "BalancesInput",
    "ListAccounts",
]

NAME: Final = "accounts.list"


class ListAccounts(PageInput, frozen=True, extra="forbid"):
    """The page (`cursor`, `limit`); no filter yet."""


class AccountItem(BaseModel, frozen=True):
    """One account. `declared` false: a parent that no `open` names, with no dates; use it only in filters, never as a
    posting's account."""

    name: Untrusted
    account_kind: str | None
    declared: bool
    open_date: CivilDate | None
    close_date: CivilDate | None


def _cursor(row: AccountRow, *, digest: str, generation: str, forward: bool, op: str = NAME) -> str:
    text = encode_cursor(Cursor(op, digest, generation, "next" if forward else "prev", (row.key,), row.row))
    if len(text) > MAX_CURSOR_CHARS:  # the key is bounded (`app.mirror.listing`), so this is a bug of ours
        msg = f"a cursor of {len(text)} characters is over the cap"
        raise RuntimeError(msg)
    return text


def list_page(ctx: OpContext, inp: ListAccounts) -> Page[AccountItem]:
    pinned = ctx.read()
    digest = filters_digest({})
    step = None
    if inp.cursor is not None:
        cursor = decode_cursor(inp.cursor, op=NAME, filters=digest, generation=pinned.generation)
        match cursor.keys:
            case (str() as key,) if isinstance(cursor.row_id, int):
                step = Step(key, cursor.row_id, forward=cursor.direction == "next")
            case _:
                raise error(ErrorCode.CURSOR_MISMATCH)
    read = pinned.reader.list_accounts(step, inp.limit)
    if isinstance(read, MirrorUnavailable):
        raise unavailable(read)
    rows, before, after = read
    return Page[AccountItem](
        items=[
            AccountItem(
                name=r.name.text,
                account_kind=r.account_kind,
                declared=r.declared,
                open_date=r.open_date,
                close_date=r.close_date,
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


LIST = Op(
    name=NAME,
    version=1,
    kind="query",
    scope="ledger",
    summary=(
        "List the ledger's accounts by name, a page at a time, with their type and open and close dates; parents no"
        " open names are listed too, marked declared false, for filters only: never use one as a posting's account."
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


class InClosedAccounts(BaseModel, frozen=True):
    """What closed accounts below the account hold themselves: how many hold money, and the sums per commodity.
    Closed means closed now: an account with a `close` at any date, also one after `as_of`, so at a past `as_of` this
    may count money that was then in an open account."""

    accounts: int
    units: list[ClosedUnits]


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
    roots' figures (on every page) and the precision of each commodity the page shows."""

    items: list[AccountBalance]
    next_cursor: str | None
    prev_cursor: str | None
    total: int | None
    roots: list[AccountBalance]
    precision: list[CommodityPrecision]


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
    )


BALANCES = Op(
    name=BALANCES_NAME,
    version=1,
    kind="query",
    scope="ledger",
    summary=(
        "The accounts' balances, a page at a time in accounts_list's order: Assets, Liabilities and Equity"
        " at the end of as_of; Income and Expenses from period_from to as_of. Per commodity, in units (never"
        " converted): with all sub-accounts, its cleared and pending (!) parts and what a parent holds itself; also"
        " money in accounts closed now, the roots' totals and display precision."
    ),
    input=BalancesInput,
    output=AccountBalances,
    errors=(ErrorCode.CURSOR_STALE, ErrorCode.CURSOR_MISMATCH),
    run=balances_page,
    use_for=("accounts.balance",),
    not_for=("txn.totals",),
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (LIST, BALANCES)
