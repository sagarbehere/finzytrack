"""The transactions slice's operations (`design/specs/shared-layer.md` §5; S0231).

- **`transactions.list`** (ledger, query): the transactions the filters select, a page at a time, **by transaction**
  (no transaction is split across pages), each with all its postings, sorted on the server over the whole filter by
  `date` (default, newest first), `amount` or `payee`, either way; `total` is how many the filters select. Paged both
  ways with `next_cursor` and `prev_cursor` (`app.ops.paging`); one generation per answer (`OpContext.read()`).
- **`transactions.totals`** (ledger, query; Full weight: money): exact sums for the **whole** filter, never a page:
  `by_root` (every posting of the selected transactions, per top-level account kind and commodity), `account` (only
  when an `account` filter is set: the postings in that account, or below it with `account_match: subtree`), and
  `transactions`, the same count as the list's `total`, and `unbalanced`, how many of them Beancount reports as not
  balancing (`app.transactions.totals`).
- **The block** carries the transaction's `key_digest` (the digest of the entry's key as parsed, protocol v3's; null
  where no parsed entry stands, such as a padding transaction) and `unbalanced`, the commodities it is off in, each
  with Beancount's residual and tolerance (null when it balances): the mirror's columns, never recomputed here
  (S0234; BL-0388, BL-0389).
- **`transactions.add`** (ledger, propose; S0236): plans adding one transaction and answers a `Proposal`, writing
  nothing (`app.transactions.add`).
- **`transactions.of_targets`** (ledger, query, POST, the window's only; S1067, A-transactions R2-D8): each
  transaction the references `(id, content_hash)` name, as the list gives it, with whether the filters select it, in
  the list's date order: the window counts its draft rows the filters hide, and shows only its draft's rows, from
  this answer, never from the pages it loaded. A reference that names nothing is left out; twins are both answered.

What each filter selects, the sort keys and the stated limits are `app.mirror.listing`'s docstring. Ledger text is
`UntrustedText` (INV-09); amounts are `Money` in plain notation (O1; ADR-0038 S7), never a float (INV-06); dates are
`CivilDate` (INV-07).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from decimal import Decimal
from typing import Annotated, Any, Final, Literal, Self

from pydantic import BaseModel, BeforeValidator, Field, model_validator

from app.domain import balances
from app.domain.money import plain
from app.mirror.files import MirrorUnavailable
from app.mirror.listing import Holding, Off, PostingRow, Step, TransactionRow, TxnFilter, Written
from app.ops.context import OpContext, unavailable
from app.ops.fields import AbsoluteAmount, CivilDate, CivilDateInput, Money, Untrusted
from app.ops.op import Op
from app.ops.paging import MAX_CURSOR_CHARS, Cursor, Page, PageInput, decode_cursor, encode_cursor, filters_digest
from app.platform.errors import ErrorCode, error
from app.transactions import totals
from app.transactions.add import ADD

__all__ = [
    "LIST",
    "OPERATIONS",
    "TOTALS",
    "BalanceAfter",
    "CommodityTotal",
    "CostWritten",
    "ListTransactions",
    "PostingItem",
    "PriceWritten",
    "RootTotal",
    "TransactionBlock",
    "TransactionFilters",
    "TransactionTotals",
    "Unbalanced",
]

TEXT_MAX: Final = 500
NAME_MAX: Final = 1000


def _query_true(value: object) -> object:
    """`true` only: the JSON `true`, or the query string's text `true` (S0253, BL-0397: pydantic's `Literal[True]` takes
    no text, and in lax mode takes `1` and `1.0` too, wider than the contract's `const: true`; round 1, F1)."""
    if value is True or value == "true":
        return True
    msg = "unbalanced takes true only"
    raise ValueError(msg)


OnlyTrue = Annotated[Literal[True], BeforeValidator(_query_true)]
"""A filter that is on or absent: the contract says `true` or null, so a generated client cannot send `false`
(S0253, BL-0397; S0234 verifier F4)."""


class TransactionFilters(BaseModel, frozen=True, extra="forbid"):
    """The filters of shared-layer §5; each selects whole transactions, and they combine with AND."""

    date_from: CivilDateInput | None = None
    date_to: CivilDateInput | None = None
    text: str | None = Field(
        default=None,
        min_length=1,
        max_length=TEXT_MAX,
        description="Search words, any case: the payee, narration, tags, links, any posting's account name and metadata"
        " values (never import identity keys). A number, such as 84.30 or 1,234.50, also finds postings of that"
        " amount in either sign.",
    )
    payee_contains: str | None = Field(default=None, min_length=1, max_length=TEXT_MAX)
    narration_contains: str | None = Field(default=None, min_length=1, max_length=TEXT_MAX)
    tags_contain: str | None = Field(default=None, min_length=1, max_length=TEXT_MAX)
    links_contain: str | None = Field(default=None, min_length=1, max_length=TEXT_MAX)
    tag: str | None = Field(default=None, min_length=1, max_length=TEXT_MAX)
    link: str | None = Field(default=None, min_length=1, max_length=TEXT_MAX)
    flag: str | None = Field(default=None, min_length=1, max_length=1)
    account: str | None = Field(default=None, min_length=1, max_length=NAME_MAX)
    account_match: Literal["exact", "subtree"] = "exact"
    account_contains: str | None = Field(default=None, min_length=1, max_length=TEXT_MAX)
    account_kind: str | None = Field(default=None, min_length=1, max_length=TEXT_MAX)
    currency: str | None = Field(default=None, min_length=1, max_length=TEXT_MAX)
    amount_min: AbsoluteAmount | None = None
    amount_max: AbsoluteAmount | None = None
    docs: Literal["with", "without", "at_least", "at_most"] | None = None
    docs_count: int | None = Field(default=None, ge=0, le=1_000_000)
    meta_key: str | None = Field(default=None, min_length=1, max_length=TEXT_MAX)
    meta_value: str | None = Field(default=None, min_length=1, max_length=TEXT_MAX)
    unbalanced: OnlyTrue | None = Field(
        default=None, description="true: only the transactions Beancount reports as not balancing (true only)."
    )

    @model_validator(mode="after")
    def _pairs(self) -> Self:
        if (self.docs in ("at_least", "at_most")) != (self.docs_count is not None):
            msg = "docs_count goes with docs at_least or at_most, and only with them"
            raise ValueError(msg)
        if self.meta_value is not None and self.meta_key is None:
            msg = "meta_value needs meta_key"
            raise ValueError(msg)
        return self

    def selection(self) -> TxnFilter:
        return TxnFilter(
            date_from=self.date_from,
            date_to=self.date_to,
            text=self.text,
            payee_contains=self.payee_contains,
            narration_contains=self.narration_contains,
            tags_contain=self.tags_contain,
            links_contain=self.links_contain,
            tag=self.tag,
            link=self.link,
            flag=self.flag,
            account=self.account,
            account_subtree=self.account_match == "subtree",
            account_contains=self.account_contains,
            account_kind=self.account_kind,
            currency=self.currency,
            amount_min=self.amount_min,
            amount_max=self.amount_max,
            docs=self.docs,
            docs_count=self.docs_count,
            meta_key=self.meta_key,
            meta_value=self.meta_value,
            unbalanced=self.unbalanced is True,
        )


class ListTransactions(TransactionFilters, PageInput, frozen=True, extra="forbid"):
    """The filters, the sort and the page (`cursor`, `limit`)."""

    sort: Literal["date", "amount", "payee"] = "date"
    direction: Literal["asc", "desc"] = "desc"


class PriceWritten(BaseModel, frozen=True):
    """A price as written: `form` `@` (per unit) or `@@` (for the whole amount), and `amount`, the number as written
    (the total for `@@`; null when left out). Example: `10 HOOL @@ 100.50 USD` is `{@@, 100.50}`, while the booked
    `price_amount` is `10.05`."""

    form: Literal["@", "@@"]
    amount: Money | None


class CostWritten(BaseModel, frozen=True):
    """A cost as written: `form` `{}` or `{{}}` (the lot's total cost), and its parts, each null when left out.
    Example: `{{1000 USD}}` is `{form: {{}}, per: null, total: 1000, commodity: USD}`."""

    form: Literal["{}", "{{}}"]
    per: Money | None
    total: Money | None
    commodity: str | None
    date: CivilDate | None
    label: Untrusted | None


class BalanceAfter(BaseModel, frozen=True):
    """One commodity of an account's balance after a posting, in units (S0319)."""

    commodity: str
    units: Money


class PostingItem(BaseModel, frozen=True):
    """One posting, as the ledger holds it after booking. `memo` is its `memo` metadata, else its `ofx_memo`. How it
    was written (S0318): `source_index`, its place among the transaction's written postings from 0 (the address an
    edit uses; several booked postings can share one, when booking split it); `price_written` and `cost_written`;
    `auto`, true when its amount was left out for Beancount to fill in. All four are null for a posting no written
    posting stands at (a padding transaction's, one a plugin added with no metadata or with the transaction's own); a
    posting a plugin made by copying a written posting's metadata answers that posting's facts."""

    account: Untrusted
    account_kind: str | None
    amount: Money | None
    commodity: str | None
    cost_amount: Money | None
    cost_commodity: str | None
    cost_date: CivilDate | None
    cost_label: Untrusted | None
    price_amount: Money | None
    price_commodity: str | None
    memo: Untrusted | None
    source_index: int | None
    price_written: PriceWritten | None
    cost_written: CostWritten | None
    auto: bool | None
    balance_after: list[BalanceAfter] | None
    """S0319: with one `account` filter and the date sort, on each posting in that account (or below it, with
    `account_match: subtree`), the account's balance with all its sub-accounts after this posting, in Beancount's
    order, counting every posting of the account (also those other filters hide): this posting's commodity first,
    then every other commodity the account holds then, by code. Units, never cost. Null otherwise. Example: after a
    bakery payment of -38.00 EUR from a checking account that held 8,200.00 EUR and 3 VTI: `[{EUR, 8162.00}, {VTI,
    3}]`."""


class Unbalanced(BaseModel, frozen=True):
    """One commodity a transaction is off in: Beancount's residual (the postings' sum: positive when the debits are
    larger) and the tolerance it allows. Example: `10.10 INR` against `-10.00 INR` is `{INR, 0.10, 0.005}`, "off by
    0.10 INR (tolerance 0.005)"."""

    commodity: str
    residual: Money
    tolerance: Money


class TransactionBlock(BaseModel, frozen=True):
    """One transaction and all its postings. `id` is the mirror's `transaction_id`: stable for an unchanged entry, but
    two transactions may share it (BL-0059) and an edit may change it. `key_digest` names the entry as written (the
    digest a proposal's entries carry); `unbalanced` is null when the transaction balances, else the commodities it is
    off in (an empty list when Beancount reports it and no commodity is beyond its tolerance here)."""

    id: Untrusted
    content_hash: str
    date: CivilDate
    flag: str | None
    payee: Untrusted | None
    narration: Untrusted
    tags: list[Untrusted]
    links: list[Untrusted]
    document_count: int
    key_digest: str | None
    unbalanced: list[Unbalanced] | None
    memo: Untrusted | None
    """S1045 (A-transactions B-J18): the transaction's own `memo` metadata, else its `ofx_memo` (INV-21 (a): an alias of
    `memo`); null when it has neither. A posting's own is `PostingItem.memo`."""
    postings: list[PostingItem]


class RootTotal(BaseModel, frozen=True):
    root: str
    commodity: str
    total: Money


class CommodityTotal(BaseModel, frozen=True):
    commodity: str
    total: Money


class TransactionTotals(BaseModel, frozen=True):
    """Exact sums for the whole filter (`app.transactions.totals`), how many transactions it selects, and how many of
    them Beancount reports as not balancing (`unbalanced`)."""

    by_root: list[RootTotal]
    account: list[CommodityTotal] | None
    transactions: int
    unbalanced: int


# -- transactions.list -------------------------------------------------------------------------------------------------

LIST_NAME: Final = "transactions.list"


def _memo(metadata_json: str | None) -> str | None:
    if metadata_json is None:
        return None
    meta: object = json.loads(metadata_json, parse_float=Decimal)
    if not isinstance(meta, dict):
        return None
    values: dict[str, Any] = meta  # pyright: ignore[reportUnknownVariableType]
    for key in ("memo", "ofx_memo"):
        value = values.get(key)
        if value is not None:
            return value if isinstance(value, str) else json.dumps(value, default=str)
    return None


def _texts(list_json: str) -> list[str]:
    value: object = json.loads(list_json, parse_float=Decimal)
    items: list[Any] = value if isinstance(value, list) else []  # pyright: ignore[reportUnknownVariableType]
    return [str(v) for v in items]


def _price_written(w: Written) -> PriceWritten | None:
    return None if w.price is None else PriceWritten(form=w.price, amount=w.price_number)


def _cost_written(w: Written) -> CostWritten | None:
    if w.cost is None or w.cost_parts is None:
        return None
    c = w.cost_parts
    return CostWritten(
        form=w.cost,
        per=c.per,
        total=c.total,
        commodity=c.currency,
        date=c.date,
        label=None if c.label is None else c.label.text,
    )


def _posting(p: PostingRow, balances: Mapping[int, tuple[Holding, ...]]) -> PostingItem:
    w = p.written
    held = balances.get(p.posting_id)
    return PostingItem(
        account=p.account.text,
        account_kind=p.account_kind,
        amount=p.amount,
        commodity=p.commodity,
        cost_amount=p.cost_amount,
        cost_commodity=p.cost_commodity,
        cost_date=p.cost_date,
        cost_label=None if p.cost_label is None else p.cost_label.text,
        price_amount=p.price_amount,
        price_commodity=p.price_commodity,
        memo=_memo(None if p.metadata_json is None else p.metadata_json.text),
        source_index=None if w is None else w.source_index,
        price_written=None if w is None else _price_written(w),
        cost_written=None if w is None else _cost_written(w),
        auto=None if w is None else w.auto,
        balance_after=None if held is None else [BalanceAfter(commodity=h.commodity, units=h.units) for h in held],
    )


def block(row: TransactionRow, balances: Mapping[int, tuple[Holding, ...]] | None = None) -> TransactionBlock:
    return TransactionBlock(
        id=row.id.text,
        content_hash=row.content_hash,
        date=row.date,
        flag=row.flag,
        payee=None if row.payee is None else row.payee.text,
        narration=row.narration.text,
        tags=_texts(row.tags_json.text),
        links=_texts(row.links_json.text),
        document_count=row.document_count,
        key_digest=row.key_digest,
        unbalanced=_unbalanced(row.unbalanced),
        memo=_memo(None if row.metadata_json is None else row.metadata_json.text),
        postings=[_posting(p, balances or {}) for p in row.postings],
    )


def _unbalanced(mark: tuple[Off, ...] | None) -> list[Unbalanced] | None:
    if mark is None:
        return None
    return [Unbalanced(commodity=o.commodity, residual=o.residual, tolerance=o.tolerance) for o in mark]


def _step(text: str, *, digest: str, generation: str) -> Step:
    cursor = decode_cursor(text, op=LIST_NAME, filters=digest, generation=generation)
    match cursor.keys:
        case (str() | None as key,) if isinstance(cursor.row_id, int):
            return Step(key, cursor.row_id, forward=cursor.direction == "next")
        case _:  # a cursor of ours carries one text key and the row id
            raise error(ErrorCode.CURSOR_MISMATCH)


def _cursor(row: TransactionRow, *, digest: str, generation: str, forward: bool) -> str:
    text = encode_cursor(Cursor(LIST_NAME, digest, generation, "next" if forward else "prev", (row.key,), row.row_id))
    if len(text) > MAX_CURSOR_CHARS:  # every key is bounded (`app.mirror.listing`), so this is a bug of ours
        msg = f"a cursor of {len(text)} characters is over the cap"
        raise RuntimeError(msg)
    return text


def list_page(ctx: OpContext, inp: ListTransactions) -> Page[TransactionBlock]:
    pinned = ctx.read()
    digest = filters_digest(inp.model_dump(mode="json", exclude={"cursor", "limit"}))
    step = None if inp.cursor is None else _step(inp.cursor, digest=digest, generation=pinned.generation)
    selection = inp.selection()
    one_account = (
        (selection.account, selection.account_subtree) if selection.account is not None and inp.sort == "date" else None
    )
    read = pinned.reader.list_transactions(
        selection, inp.sort, inp.direction == "desc", step, inp.limit, balances_of=one_account
    )
    if isinstance(read, MirrorUnavailable):
        raise unavailable(read)
    page, total, balances = read
    rows = page.rows
    return Page[TransactionBlock](
        items=[block(r, balances) for r in rows],
        next_cursor=_cursor(rows[-1], digest=digest, generation=pinned.generation, forward=True)
        if rows and page.has_after
        else None,
        prev_cursor=_cursor(rows[0], digest=digest, generation=pinned.generation, forward=False)
        if rows and page.has_before
        else None,
        total=total,
    )


LIST = Op(
    name=LIST_NAME,
    version=1,
    kind="query",
    scope="ledger",
    summary="List the transactions that match the filters, a page at a time, each with all its postings, sorted by"
    " date (newest first), amount or payee; total says how many match.",
    input=ListTransactions,
    output=Page[TransactionBlock],
    errors=(ErrorCode.CURSOR_STALE, ErrorCode.CURSOR_MISMATCH),
    run=list_page,
    use_for=("txn.find",),
    not_for=("txn.totals",),
)


# -- transactions.totals -----------------------------------------------------------------------------------------------


def totals_of(ctx: OpContext, inp: TransactionFilters) -> TransactionTotals:
    read = ctx.read().reader.posting_amounts(inp.selection(), inp.account, inp.account_match == "subtree")
    if isinstance(read, MirrorUnavailable):
        raise unavailable(read)
    every, in_account, count, unbalanced = read
    return TransactionTotals(
        by_root=[RootTotal(root=r, commodity=c, total=plain(t)) for r, c, t in totals.by_root(every)],
        account=None
        if in_account is None
        else [CommodityTotal(commodity=c, total=plain(t)) for c, t in balances.per_commodity(in_account)],
        transactions=count,
        unbalanced=unbalanced,
    )


TOTALS = Op(
    name="transactions.totals",
    version=1,
    kind="query",
    scope="ledger",
    summary="Exact totals of the transactions that match the filters (the whole filter, not a page): per top-level"
    " account type and commodity, and for the filtered account alone when an account filter is set.",
    input=TransactionFilters,
    output=TransactionTotals,
    errors=(),
    run=totals_of,
    use_for=("txn.totals",),
    not_for=("accounts.balance", "txn.find"),
)

# -- transactions.of_targets ------------------------------------------------------------------------------------------


class RowRef(BaseModel, frozen=True, extra="forbid"):
    """A transaction as the window's draft names it (BL-0059's reference): its id and content hash."""

    id: str = Field(min_length=1)
    content_hash: str = Field(min_length=1)


class OfTargetsInput(BaseModel, frozen=True, extra="forbid"):
    """The draft's rows and the page's filters."""

    targets: list[RowRef]
    filters: TransactionFilters = Field(default_factory=TransactionFilters)


class TargetItem(BaseModel, frozen=True):
    transaction: TransactionBlock
    selected: bool = Field(description="Whether the filters select this transaction (the list holds it).")


class OfTargets(BaseModel, frozen=True):
    items: list[TargetItem]


def of_targets(ctx: OpContext, inp: OfTargetsInput) -> OfTargets:
    read = ctx.read().reader.of_targets(inp.filters.selection(), [(t.id, t.content_hash) for t in inp.targets])
    if isinstance(read, MirrorUnavailable):
        raise unavailable(read)
    return OfTargets(items=[TargetItem(transaction=block(r), selected=s) for r, s in read])


OF_TARGETS = Op(
    name="transactions.of_targets",
    version=1,
    kind="query",
    scope="ledger",
    summary="The transactions the references name, each with whether the filters select it (the window's draft rows).",
    input=OfTargetsInput,
    output=OfTargets,
    errors=(),
    run=of_targets,
    agents=False,  # the window's kept draft only; an AI app reads transactions.list
    transport="post",
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (LIST, TOTALS, ADD, OF_TARGETS)
