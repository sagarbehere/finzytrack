"""The app's list reads of the mirror: accounts, transactions by filter and sort, and the postings a total sums
(`design/specs/shared-layer.md` §5; S0231). The operations are `app.accounts.operations` and
`app.transactions.operations`; this module is their SQL, kept in `app.mirror` (ADR-0016: no other package opens SQLite).

**A transaction is selected** when one of its postings satisfies every **posting filter** together (`account` exact
or subtree, `account_contains`, `account_kind`, `currency`, `amount_min`, `amount_max`) and the transaction satisfies
every **transaction filter** (dates, flag, payee, narration, tags, links, documents, `text`, `meta_key`/`meta_value`):
shared-layer §5 "Every filter selects transactions", v0.3's `transaction_id IN (SELECT … FROM postings WHERE <all
posting filters>)`. A selected transaction keeps all its postings.

**A transaction is told apart** by the mirror's `transaction_ordinal` (its position in the load, the same on each of
its postings; S0234, BL-0388), never by its `transaction_id`: two transactions may share an id (BL-0059: a repeated
legacy `id` or import key), and grouping by the id would merge them and sum one the filter did not select. Neither the
content hash nor the metadata settles it: a `pad` with an `id:` padding two currencies makes two transactions with one
id and one metadata (S0231 F1), and a plugin can make two alike in id, content hash and metadata that differ in a leg
(S0231's stated limit, removed by the ordinal). A page's row is named by one of its postings' `posting_id` (the first
that matched, or, sorting by amount, the one with the largest amount): unique, and the same for the same filter and
sort in one generation.

**Unbalanced** (S0234, BL-0389): the `unbalanced` filter selects the transactions the mirror marks
(`transaction_unbalanced_json`, set from Beancount's own balance error), never a verdict of ours.

**Text** matches anywhere, ignoring the case of ASCII letters (SQLite's `LIKE`; stated limit: `É` and `é` differ),
with `%` and `_` taken literally (`LIKE … ESCAPE '\\'`, every value bound). `text` searches the payee, the narration,
the tags, the links, the account name of every posting, and every metadata value of the transaction and of its
postings (a posting's `memo` or `ofx_memo` among them) (A-transactions R2-D9, S1045), never Beancount's location keys
(`filename`, `lineno`), its internal `__…` keys or the identity keys (`IDENTITY_KEYS`, B-J31): a search for the
ledger's file name would otherwise match every transaction, and an import's fingerprint is no word a person searches
for. **A `text` that is a number** as the app writes numbers (ADR-0023 amendment: an optional sign, `-`, `+` or the
real minus sign U+2212, digits grouped by `,` or not, then `.` and digits or not) also finds every transaction with a
posting of that amount in either sign (`ABS(units) = |number|`, compared as SQLite REAL like the amount bounds below):
`84.3` finds `84.30` and `-84.30`, never `184.30`; `1,234.50` finds `1234.50`; `1.234,50` is only text. Spaces
around the number are ignored; a number with a leading zero (`007`, `012,345`) is not one the app writes, so it is only
text (`0.50` is a number). **A `text` starting with `#` or `^`** names a tag or a link as the ledger and the grid write
them (`#trip`, `^lease-2026`): the tags (or links) are searched for the rest, every other field for the text as typed
(S1045 fix round 1, V3, V4). A metadata
value is matched as the ledger writes it (`_WRITTEN`): an Amount as `10.50 USD`, a boolean as `TRUE` or `FALSE`;
`meta_key` matches the key whatever its value's type, and `meta_value`
equals the value so written.

**Sort keys** (§5; SQ5): `date` (the ISO text), `payee` (its first `PAYEE_KEY_CHARS` characters, ASCII case ignored;
no payee sorts as empty), `amount` (the largest absolute units amount among the postings that satisfy the posting
filters, all of them when there are none, compared as SQLite REAL whatever the commodity: 100 USD and 100 INR sort
together, a stated limit), each followed by the row's posting id. Every key is bounded, so every cursor a list
hands out stays within the decoder's cap (S0230 V3): the payee key is a prefix by definition, the amount key is one
posting's decimal text (`AMOUNT_KEY_CHARS` at most; a longer text is carried as no key, and the page after it is
found by its row in the same generation).

**Amounts are text** (INV-06): filters and sort keys cast them (`CAST(… AS REAL)`; stated limit: beyond about 15
significant digits a bound may compare inexactly); a total is summed by the caller in `Decimal` from the text rows
`posting_amounts` answers, never by SQL `SUM`.
"""

from __future__ import annotations

import bisect
import datetime as dt
import itertools
import json
import re
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Final, Literal, cast

from app.domain.accounts import KINDS
from app.domain.agreement import PendingPosting
from app.domain.balances import HeldAt, PostingAmount, Sums
from app.domain.investments.lots import AtCost
from app.domain.money import PLAIN_NOTATION, exact_context
from app.domain.text import UntrustedText
from app.mirror.files import NotAMirrorError, require_table

__all__ = [
    "AMOUNT_KEY_CHARS",
    "BANK_ID_KEYS",
    "FEW_DAYS",
    "IDENTITY_KEYS",
    "LOOK_EVERY",
    "NAME_KEY_CHARS",
    "PAYEE_KEY_CHARS",
    "AccountDetail",
    "AccountRow",
    "Assertion",
    "AssetsAccount",
    "BalancePage",
    "CheckRow",
    "Choices",
    "CloseFacts",
    "CommodityFacts",
    "Counts",
    "DatedAmount",
    "DirectiveList",
    "Docs",
    "DocumentRow",
    "Holding",
    "HoldingsFacts",
    "Listed",
    "Listing",
    "MarkPage",
    "MatchRow",
    "MeasuredAccounts",
    "MetaEntry",
    "NoteRow",
    "Off",
    "OpenFacts",
    "Padding",
    "PostingRow",
    "PriceRow",
    "Since",
    "Sort",
    "Step",
    "Subtree",
    "Through",
    "TransactionRow",
    "TxnFilter",
    "TxnPage",
    "Written",
    "WrittenCost",
    "account_detail",
    "account_kinds",
    "accounts_page",
    "balance_page",
    "balances_after",
    "choices",
    "commodities_page",
    "dated_amounts",
    "dated_counts",
    "held_over",
    "holdings_facts",
    "in_subtree",
    "last_prices",
    "listed",
    "lot_postings",
    "mark_page",
    "match_candidates",
    "measured_accounts",
    "open_meta",
    "passed_assertions",
    "posting_amounts",
    "searched_amount",
    "tolerance_multiplier",
    "transaction_count",
    "transactions_page",
    "unbalanced_count",
    "unit_postings",
]

PAYEE_KEY_CHARS: Final = 200
"""The payee sort compares this many characters (code points), so its cursor key is bounded."""
NAME_KEY_CHARS: Final = 200
"""The account list sorts by this many characters of the name, then the row, for the same reason."""
AMOUNT_KEY_CHARS: Final = 64
"""The longest amount text a cursor carries as its key; a longer one is found again by its row, in the same
generation."""

type Sort = Literal["date", "amount", "payee"]
type Docs = Literal["with", "without", "at_least", "at_most"]
type Key = int | str | None

ESCAPE: Final = "\\"
LOCATION_KEYS: Final = ("filename", "lineno")
IDENTITY_KEYS: Final = frozenset({"import-key", "external_id", "ofx_id"})
"""The metadata keys an import matches a statement's line by (INV-21 (a); A-transactions B-J31): machine fingerprints,
never searched by `text`; `meta_key` still names them. `app.transactions.fold.IMPORT_KEYS` is this set."""
_NUMBER: Final = re.compile(
    r"[-+\u2212]?(?:[1-9][0-9]{0,2}(?:,[0-9]{3})+|[1-9][0-9]?(?:,[0-9]{2})*,[0-9]{3}|0|[1-9][0-9]*)(?:\.[0-9]+)?"
)
"""A number as the app writes it (ADR-0023 amendment: `.` the decimal mark, `,` the group separator), with an optional
sign, the real minus sign among them: ungrouped, grouped by thousands (`1,234,567`), or in lakh groups (`12,34,567`:
pairs, then the last three), never with a leading zero (`0.50` is one, `007` is not: S1045 V4). `12,34` fits neither,
so it is only text."""


@dataclass(frozen=True, slots=True)
class TxnFilter:
    """The filters of shared-layer §5 (each None: not set). Text values are matched as the module's docstring says;
    `amount_min` and `amount_max` are non-negative decimal texts, bounds excluded; dates are ISO and included."""

    date_from: str | None = None
    date_to: str | None = None
    text: str | None = None
    payee_contains: str | None = None
    narration_contains: str | None = None
    tags_contain: str | None = None
    links_contain: str | None = None
    tag: str | None = None
    link: str | None = None
    flag: str | None = None
    account: str | None = None
    account_subtree: bool = False
    account_contains: str | None = None
    account_kind: str | None = None
    currency: str | None = None
    amount_min: str | None = None
    amount_max: str | None = None
    docs: Docs | None = None
    docs_count: int | None = None
    meta_key: str | None = None
    meta_value: str | None = None
    unbalanced: bool = False


@dataclass(frozen=True, slots=True)
class Step:
    """Where a page starts: after (`forward`) or before the row whose sort key is `key` and whose posting id is
    `row_id`."""

    key: Key
    row_id: int
    forward: bool


@dataclass(frozen=True, slots=True)
class PostingRow:
    account: UntrustedText
    account_kind: str | None
    amount: str | None
    commodity: str | None
    cost_amount: str | None
    cost_commodity: str | None
    cost_date: str | None
    cost_label: UntrustedText | None
    price_amount: str | None
    price_commodity: str | None
    metadata_json: UntrustedText | None
    written: Written | None = None
    """The posting as written (the mirror's as-written columns, S0318); None where no written posting stands."""
    posting_id: int = 0
    """The mirror's `posting_id`: the key of its running balances (S0319)."""


@dataclass(frozen=True, slots=True)
class Holding:
    """One commodity of an account's balance (with its sub-accounts), in units, as the mirror's decimal text."""

    commodity: str
    units: str


@dataclass(frozen=True, slots=True)
class WrittenCost:
    """A cost as written (`cost_written_numbers`): each part None when left out; numbers as decimal text."""

    per: str | None
    total: str | None
    currency: str | None
    date: str | None
    label: UntrustedText | None


@dataclass(frozen=True, slots=True)
class Written:
    """A posting as written (`design/specs/mirror/README.md` "As-written columns"): its place among the written
    postings from 0, its price form (`@`, `@@`) and number as written, its cost form (`{}`, `{{}}`) and parts, and
    whether its number was left out."""

    source_index: int
    price: Literal["@", "@@"] | None
    price_number: str | None
    cost: Literal["{}", "{{}}"] | None
    cost_parts: WrittenCost | None
    auto: bool


@dataclass(frozen=True, slots=True)
class Off:
    """One commodity an unbalanced transaction is off in, as the mirror holds it: Beancount's residual and tolerance as
    decimal text."""

    commodity: str
    residual: str
    tolerance: str


@dataclass(frozen=True, slots=True)
class TransactionRow:
    row_id: int
    key: Key
    id: UntrustedText
    content_hash: str
    date: str
    flag: str | None
    payee: UntrustedText | None
    narration: UntrustedText
    tags_json: UntrustedText
    links_json: UntrustedText
    document_count: int
    key_digest: str | None
    unbalanced: tuple[Off, ...] | None
    postings: tuple[PostingRow, ...]
    metadata_json: UntrustedText | None = None
    """The transaction's own metadata as the mirror holds it (`json-meta`): `referenced`'s (S1013) and a list page's
    (S1045: the transaction's memo, B-J18)."""


@dataclass(frozen=True, slots=True)
class TxnPage:
    """The page's transactions in the list's order, and whether rows come before its first and after its last."""

    rows: tuple[TransactionRow, ...]
    has_before: bool
    has_after: bool


@dataclass(frozen=True, slots=True)
class AccountRow:
    """A declared account (`open_date` set) or a parent no `open` names (`declared` False, no dates; S0243). `row` is
    unique across both tables: `2·rowid` for a declared account, `2·rowid + 1` for a parent."""

    row: int
    key: str
    name: UntrustedText
    account_kind: str | None
    declared: bool
    open_date: str | None
    close_date: str | None


def _run(con: sqlite3.Connection, sql: str, params: Sequence[object]) -> list[tuple[object, ...]]:
    """The one place this module runs SQL: text assembled only from this module's fixed fragments, every value bound
    as a parameter (a reviewed site of `tests/architecture/test_one_query_runner.py`)."""
    return [tuple(r) for r in con.execute(sql, params).fetchall()]


# -- the selection -----------------------------------------------------------------------------------------------------


def searched_amount(text: str) -> str | None:
    """The absolute amount `text` names when it is a number as the app writes it (`_NUMBER`), spaces around it ignored,
    as plain decimal text; None otherwise. Example: `-1,234.50 ` (or with the real minus sign) is `1234.50`."""
    number = text.strip()
    if _NUMBER.fullmatch(number) is None:
        return None
    return number.lstrip("-+\u2212").replace(",", "")


def _marked(text: str, mark: str) -> str:
    """The `LIKE` pattern for the tags (`mark` `#`) or the links (`^`) of `text`: a leading mark names a tag or a link
    as the ledger writes it, so the rest is searched (`#trip` finds the tag `trip`); otherwise the text as typed."""
    rest = text.strip()
    return _like(rest[len(mark) :]) if rest.startswith(mark) and len(rest) > len(mark) else _like(text)


def _like(text: str) -> str:
    """`text` as a `LIKE` pattern that matches it anywhere, `%`, `_` and the escape taken literally."""
    escaped = text.replace(ESCAPE, ESCAPE * 2).replace("%", ESCAPE + "%").replace("_", ESCAPE + "_")
    return f"%{escaped}%"


_NOT_LOCATION: Final = "j.key NOT IN ('filename', 'lineno') AND substr(j.key, 1, 2) <> '__'"
"""A metadata key the user wrote: not Beancount's location (`filename`, `lineno`) or one of its `__…` keys."""
_SEARCHED: Final = (
    "j.key NOT IN ('filename', 'lineno') AND substr(j.key, 1, 2) <> '__'"
    " AND j.key NOT IN ('external_id', 'import-key', 'ofx_id')"
)
"""A metadata key `text` searches: one the user wrote (`_NOT_LOCATION`) that is not an identity key (`IDENTITY_KEYS`,
B-J31; a literal, so the module holds no computed state, INV-11; the search tests pin each key)."""
_WRITTEN: Final = (
    "(CASE j.type WHEN 'array' THEN (SELECT group_concat(e.value, ' ') FROM json_each(j.value) e)"
    " WHEN 'true' THEN 'TRUE' WHEN 'false' THEN 'FALSE' ELSE CAST(j.value AS TEXT) END)"
)
"""A metadata value as the ledger writes it: an Amount (the mirror's `["10.50", "USD"]`) is `10.50 USD`, a boolean
`TRUE` or `FALSE`, a number, date or text its own text (S0231 fix round 1, V1, V2)."""
_IN_POSTING_META: Final = "p.transaction_ordinal IN (SELECT q.transaction_ordinal FROM m_postings q,"
"""The start of "a posting of the same transaction has metadata that…" (the module's docstring: the ordinal)."""


_SEPARATOR: Final = ":"
"""Beancount's separator between the parts of an account name, as the mirror reads read it: only in `_under` and in
`segment_of` (EP-23: the build's account grammar names the parts; these two only find a name's place among names the
build wrote)."""


def _under(column: str, account: str = "?") -> str:
    """The one test of "an account or below it" (`account_match: subtree`; EP-23): `column` is the account, or starts
    with it and then `:`. It takes the account three times: bound (`?`, the default), or another column's name
    (`_parents`). `substr` compares the characters as they are, so `%` and `_` are literal and no case is folded; a
    name that only starts alike (`Expenses:FoodX`) is not below it."""
    sep = len(_SEPARATOR)
    return f"({column} = {account} OR substr({column}, 1, length({account}) + {sep}) = {account} || '{_SEPARATOR}')"


def segment_of(name: str, parent: str | None) -> str:
    """The part of `name` after its `parent` (S0329: the tree's row shows it), `parent` being one `_parents` found,
    so `_under` holds: `name` starts with it and the separator. A root is its whole name."""
    if parent is None:
        return name
    return name[len(parent) + len(_SEPARATOR) :]


def _selection(f: TxnFilter, params: list[object]) -> str:
    """The `WHERE` of the postings that select their transaction (the module's docstring), its values appended to
    `params` in order. Every part is fixed text; no value is ever written into the SQL."""
    parts: list[str] = []

    def bind(sql: str, *values: object) -> None:
        parts.append(sql)
        params.extend(values)

    # transaction filters: the same on every posting of a transaction
    if f.date_from is not None:
        bind("p.transaction_date >= ?", f.date_from)
    if f.date_to is not None:
        bind("p.transaction_date <= ?", f.date_to)
    if f.flag is not None:
        bind("p.transaction_flag = ?", f.flag)
    if f.payee_contains is not None:
        bind("p.transaction_payee LIKE ? ESCAPE '\\'", _like(f.payee_contains))
    if f.narration_contains is not None:
        bind("p.transaction_narration LIKE ? ESCAPE '\\'", _like(f.narration_contains))
    if f.tags_contain is not None:
        bind(
            "EXISTS (SELECT 1 FROM json_each(p.transaction_tags) j WHERE j.value LIKE ? ESCAPE '\\')",
            _like(f.tags_contain),
        )
    if f.links_contain is not None:
        bind(
            "EXISTS (SELECT 1 FROM json_each(p.transaction_links) j WHERE j.value LIKE ? ESCAPE '\\')",
            _like(f.links_contain),
        )
    if f.tag is not None:
        bind("EXISTS (SELECT 1 FROM json_each(p.transaction_tags) j WHERE j.value = ?)", f.tag)
    if f.link is not None:
        bind("EXISTS (SELECT 1 FROM json_each(p.transaction_links) j WHERE j.value = ?)", f.link)
    if f.unbalanced:
        bind("p.transaction_unbalanced_json IS NOT NULL")
    if f.docs is not None:
        match f.docs:
            case "with":
                bind("p.document_count > 0")
            case "without":
                bind("p.document_count = 0")
            case "at_least":
                bind("p.document_count >= ?", f.docs_count)
            case "at_most":
                bind("p.document_count <= ?", f.docs_count)
    if f.text is not None:
        pattern = _like(f.text)
        amount = searched_amount(f.text)
        tag_pattern = _marked(f.text, "#")
        link_pattern = _marked(f.text, "^")
        # the amount clause is fixed text whether or not it is used; an unused one compares with NULL (never true)
        bind(
            "(p.transaction_payee LIKE ? ESCAPE '\\' OR p.transaction_narration LIKE ? ESCAPE '\\'"  # noqa: S608 (fixed fragments, every value bound)
            " OR EXISTS (SELECT 1 FROM json_each(p.transaction_tags) j WHERE j.value LIKE ? ESCAPE '\\')"
            " OR EXISTS (SELECT 1 FROM json_each(p.transaction_links) j WHERE j.value LIKE ? ESCAPE '\\')"
            " OR EXISTS (SELECT 1 FROM json_each(p.transaction_metadata_json) j"
            f" WHERE {_SEARCHED} AND {_WRITTEN} LIKE ? ESCAPE '\\')"
            f" OR {_IN_POSTING_META}"
            f" json_each(q.posting_metadata_json) j WHERE {_SEARCHED} AND {_WRITTEN} LIKE ? ESCAPE '\\')"
            " OR p.transaction_ordinal IN (SELECT q.transaction_ordinal FROM m_postings q"
            " WHERE q.account LIKE ? ESCAPE '\\'"
            " OR (q.amount IS NOT NULL AND ABS(CAST(q.amount AS REAL)) = CAST(? AS REAL))))",
            pattern,
            pattern,
            tag_pattern,
            link_pattern,
            pattern,
            pattern,
            pattern,
            amount,
        )
    if f.meta_key is not None:
        match_sql = "j.key = ?" + ("" if f.meta_value is None else f" AND {_WRITTEN} = ?")
        values: tuple[object, ...] = (f.meta_key,) if f.meta_value is None else (f.meta_key, f.meta_value)
        bind(
            f"(EXISTS (SELECT 1 FROM json_each(p.transaction_metadata_json) j WHERE {_NOT_LOCATION} AND {match_sql})"  # noqa: S608 (fixed fragments, every value bound)
            f" OR {_IN_POSTING_META}"
            f" json_each(q.posting_metadata_json) j WHERE {_NOT_LOCATION} AND {match_sql}))",
            *values,
            *values,
        )
    # posting filters: one posting satisfies all of them together
    if f.account is not None:
        if f.account_subtree:
            bind(_under("p.account"), f.account, f.account, f.account)
        else:
            bind("p.account = ?", f.account)
    if f.account_contains is not None:
        bind("p.account LIKE ? ESCAPE '\\'", _like(f.account_contains))
    if f.account_kind is not None:
        bind("p.account_kind = ?", f.account_kind)
    if f.currency is not None:
        bind("p.currency = ?", f.currency)
    if f.amount_min is not None:
        bind("ABS(CAST(p.amount AS REAL)) > CAST(? AS REAL)", f.amount_min)
    if f.amount_max is not None:
        bind("ABS(CAST(p.amount AS REAL)) < CAST(? AS REAL)", f.amount_max)
    return " AND ".join(parts) if parts else "1"


def _selected(f: TxnFilter, sort: Sort, params: list[object]) -> str:
    """A `WITH sel(ord, k, t, txn)` clause: each selected transaction's row (a posting id, the module's docstring), its
    sort key as SQL compares it, the key's text a cursor carries, and the transaction's ordinal, which tells it
    apart."""
    where = _selection(f, params)
    match sort:
        case "date":
            inner = "MIN(p.posting_id) AS ord, p.transaction_date AS k, p.transaction_date AS t"
            outer = "k, t"
        case "payee":
            payee = f"substr(COALESCE(p.transaction_payee, ''), 1, {PAYEE_KEY_CHARS})"
            inner = f"MIN(p.posting_id) AS ord, {payee} AS k, {payee} AS t"
            outer = "k, t"
        case "amount":
            # exactly one max() and bare columns: SQLite takes `p.posting_id` and `p.amount` from the row of that max
            inner = "p.posting_id AS ord, MAX(ABS(CAST(p.amount AS REAL))) AS k, p.amount AS t"
            outer = "COALESCE(k, 0.0) AS k, CASE WHEN k IS NULL THEN '0' ELSE t END AS t"
    return (
        f"WITH g AS (SELECT {inner}, p.transaction_ordinal AS txn FROM m_postings p WHERE {where}"  # noqa: S608 (fixed fragments, every value bound)
        " GROUP BY p.transaction_ordinal),"
        f" sel AS (SELECT ord, {outer}, txn FROM g)"
    )


def _key_sql(sort: Sort) -> tuple[str, str]:
    """How the list compares a row's key with a cursor's (`k` and `?`)."""
    match sort:
        case "date":
            return "k", "?"
        case "payee":
            return "k COLLATE NOCASE", "?"
        case "amount":
            return "k", "ABS(CAST(? AS REAL))"


def transaction_count(con: sqlite3.Connection, f: TxnFilter) -> int:
    """How many transactions the filter selects."""
    require_table(con, "m_postings")
    params: list[object] = []
    sql = _selected(f, "date", params) + " SELECT COUNT(*) FROM sel"  # noqa: S608 (fixed fragments, every value bound)
    ((count,),) = _run(con, sql, params)
    return _int(count)


def unbalanced_count(con: sqlite3.Connection, f: TxnFilter) -> int:
    """How many of the transactions the filter selects the mirror marks unbalanced."""
    return transaction_count(con, replace(f, unbalanced=True))


def transactions_page(
    con: sqlite3.Connection,
    f: TxnFilter,
    sort: Sort,
    descending: bool,
    step: Step | None,
    limit: int,
) -> TxnPage:
    """Up to `limit` selected transactions in the list's order (`sort`, then the row id, both `descending` or not),
    after `step` (or before it, when it is not `forward`), each with all its postings."""
    require_table(con, "m_postings")
    forward = step is None or step.forward
    ascending = descending != forward  # reading backwards reverses the order
    key_sql, cursor_sql = _key_sql(sort)
    order = "ASC" if ascending else "DESC"
    params: list[object] = []
    with_sql = _selected(f, sort, params)
    where = "1"
    if step is not None:
        found = _resolve(con, f, sort, step)
        if found is not None:
            where = f"({key_sql}, ord) {'>' if ascending else '<'} ({cursor_sql}, ?)"
            params.extend((found, step.row_id))
    rows = _run(
        con,
        f"{with_sql} SELECT ord, t FROM sel WHERE {where} ORDER BY {key_sql} {order}, ord {order} LIMIT ?",  # noqa: S608 (fixed fragments, every value bound)
        [*params, limit + 1],
    )
    more = len(rows) > limit
    rows = rows[:limit]
    keys = [(_int(ord_), _key(t, sort)) for ord_, t in rows]
    if not forward:
        keys.reverse()
    blocks = _blocks(con, keys)
    if step is None:
        return TxnPage(blocks, has_before=False, has_after=more)
    if forward:
        before = bool(blocks) and _beyond(con, f, sort, descending, blocks[0], ahead=False)
        return TxnPage(blocks, has_before=before, has_after=more)
    after = bool(blocks) and _beyond(con, f, sort, descending, blocks[-1], ahead=True)
    return TxnPage(blocks, has_before=more, has_after=after)


def _resolve(con: sqlite3.Connection, f: TxnFilter, sort: Sort, step: Step) -> Key:
    """The cursor's key as the list compares it: its own, or, when it carries none (an amount text too long to
    carry), the key of its row in this generation; None when neither is known (the page starts at the start)."""
    if step.key is not None or sort != "amount":
        return step.key
    params: list[object] = []
    sql = _selected(f, sort, params) + " SELECT t FROM sel WHERE ord = ?"  # noqa: S608 (fixed fragments, every value bound)
    found = _run(con, sql, [*params, step.row_id])
    return _text(found[0][0]) if found else None  # a bound value, never carried: its whole text


def _beyond(
    con: sqlite3.Connection, f: TxnFilter, sort: Sort, descending: bool, row: TransactionRow, *, ahead: bool
) -> bool:
    """Whether a selected transaction comes after (`ahead`) or before `row` in the list's order."""
    key_sql, cursor_sql = _key_sql(sort)
    after = ahead != descending
    params: list[object] = []
    sql = _selected(f, sort, params) + f" SELECT 1 FROM sel WHERE ({key_sql}, ord) {'>' if after else '<'} ("  # noqa: S608 (fixed fragments, every value bound)
    sql += f"{cursor_sql}, ?) LIMIT 1"
    key = row.key if row.key is not None else _resolve(con, f, sort, Step(None, row.row_id, forward=True))
    return bool(_run(con, sql, [*params, key, row.row_id]))


POSTING_COLUMNS: Final = (
    "posting_id, transaction_id, transaction_content_hash, transaction_date, transaction_flag,"
    " transaction_payee, transaction_narration, transaction_tags, transaction_links, document_count, account,"
    " account_kind, amount, currency, cost_amount, cost_currency, cost_date, cost_label, price_amount,"
    " price_currency, posting_metadata_json, transaction_ordinal, transaction_key_digest, transaction_unbalanced_json,"
    " source_posting_index, price_written, price_written_number, cost_written, cost_written_numbers, amount_auto"
)


def _blocks(con: sqlite3.Connection, keys: Sequence[tuple[int, Key]]) -> tuple[TransactionRow, ...]:
    """The transactions of `keys` (a posting id of each, its sort key), in that order, each with all its postings in
    written order: the postings with the named posting's transaction ordinal (two scans)."""
    if not keys:
        return ()
    marks = ", ".join("?" for _ in keys)
    named: dict[int, int] = {}
    sql = f"SELECT posting_id, transaction_ordinal FROM m_postings WHERE posting_id IN ({marks})"  # noqa: S608 (fixed fragments, every value bound)
    for posting_id, ordinal in _run(con, sql, [o for o, _ in keys]):
        named[_int(posting_id)] = _int(ordinal)
    ordinals = sorted(set(named.values()))
    found: dict[int, list[tuple[object, ...]]] = {}
    sql = (
        f"SELECT {POSTING_COLUMNS}, transaction_metadata_json FROM m_postings"  # noqa: S608 (fixed fragments, every value bound)
        f" WHERE transaction_ordinal IN ({', '.join('?' for _ in ordinals)})"
    )
    for row in _run(con, sql + " ORDER BY posting_id", ordinals):
        found.setdefault(_int(row[21]), []).append(row)
    return tuple(_with_meta(o, k, found[named[o]]) for o, k in keys if o in named and named[o] in found)


def _with_meta(row_id: int, key: Key, rows: list[tuple[object, ...]]) -> TransactionRow:
    """`_block` of rows that end with the transaction's metadata JSON, which the block then holds."""
    return replace(_block(row_id, key, [r[:-1] for r in rows]), metadata_json=_opt_untrusted(rows[0][-1]))


def _block(row_id: int, key: Key, rows: list[tuple[object, ...]]) -> TransactionRow:
    first = rows[0]
    _, tid, chash, date, flag, payee, narration, tags, links, docs = first[:10]
    key_digest, unbalanced = first[22:24]
    return TransactionRow(
        row_id=row_id,
        key=key,
        id=UntrustedText(_text(tid)),
        content_hash=_text(chash),
        date=_text(date),
        flag=_opt_text(flag),
        payee=_opt_untrusted(payee),
        narration=UntrustedText(_text(narration)),
        tags_json=UntrustedText(_text(tags)),
        links_json=UntrustedText(_text(links)),
        document_count=_int(docs),
        key_digest=_opt_text(key_digest),
        unbalanced=_mark(unbalanced),
        postings=tuple(
            PostingRow(
                account=UntrustedText(_text(r[10])),
                account_kind=_opt_text(r[11]),
                amount=_opt_text(r[12]),
                commodity=_opt_text(r[13]),
                cost_amount=_opt_text(r[14]),
                cost_commodity=_opt_text(r[15]),
                cost_date=_opt_text(r[16]),
                cost_label=_opt_untrusted(r[17]),
                price_amount=_opt_text(r[18]),
                price_commodity=_opt_text(r[19]),
                metadata_json=_opt_untrusted(r[20]),
                written=_written(r[24:30]),
                posting_id=_int(r[0]),
            )
            for r in rows
        ),
    )


def referenced(
    con: sqlite3.Connection, refs: Sequence[tuple[str, str]]
) -> dict[tuple[str, str], tuple[TransactionRow, ...]]:
    """The loaded transactions each reference `(id, content_hash)` names (S1013, A-transactions TS6: the targets of a
    change, BL-0059's reference), each with all its postings in written order and its own metadata, by transaction
    ordinal; a reference no transaction answers is absent. One answer may hold several transactions (a plugin's copies,
    or two written entries: the caller tells them apart by key digest and place). One scan of the postings (the
    index on `transaction_id` is BL-0122's)."""
    wanted = sorted(set(refs))
    if not wanted:
        return {}
    sql = (
        f"SELECT {POSTING_COLUMNS}, transaction_metadata_json FROM m_postings"  # noqa: S608 (fixed fragments, every value bound)
        " WHERE (transaction_id, transaction_content_hash) IN"
        " (SELECT json_extract(value, '$[0]'), json_extract(value, '$[1]') FROM json_each(?))"
        " ORDER BY transaction_ordinal, posting_id"
    )
    by_ordinal: dict[int, list[tuple[object, ...]]] = {}
    for row in _run(con, sql, [json.dumps(wanted)]):
        by_ordinal.setdefault(_int(row[21]), []).append(row)
    out: dict[tuple[str, str], list[TransactionRow]] = {}
    for ordinal, rows in by_ordinal.items():
        block = _with_meta(ordinal, None, rows)
        out.setdefault((block.id.text, block.content_hash), []).append(block)
    return {k: tuple(v) for k, v in out.items()}


def of_targets(
    con: sqlite3.Connection, f: TxnFilter, refs: Sequence[tuple[str, str]]
) -> tuple[tuple[TransactionRow, bool], ...]:
    """Each transaction a reference `(id, content_hash)` names, once, with whether the filter selects it, in the list's
    date order, newest first (S1067, A-transactions R2-D8: the window's draft rows the filters hide are counted by the
    server, never from the pages it loaded). Every transaction a reference names is answered (twins too, BL-0059); a
    reference that names none is absent. Two scans of the postings and the filter's own selection (`_selected`), so a
    transaction is selected here exactly when the list holds it."""
    require_table(con, "m_postings")
    wanted = sorted(set(refs))
    if not wanted:
        return ()
    named = (
        "SELECT transaction_ordinal FROM m_postings WHERE (transaction_id, transaction_content_hash) IN"
        " (SELECT json_extract(value, '$[0]'), json_extract(value, '$[1]') FROM json_each(?))"
    )
    keys = [
        (_int(o), _int(ord_), _text(date))
        for o, ord_, date in _run(
            con,
            "SELECT transaction_ordinal, MIN(posting_id), transaction_date FROM m_postings"  # noqa: S608 (fixed fragments, every value bound)
            f" WHERE transaction_ordinal IN ({named}) GROUP BY transaction_ordinal",
            [json.dumps(wanted)],
        )
    ]
    params: list[object] = []
    sql = _selected(f, "date", params) + f" SELECT txn FROM sel WHERE txn IN ({named})"  # noqa: S608 (fixed fragments, every value bound)
    chosen = {_int(t) for (t,) in _run(con, sql, [*params, json.dumps(wanted)])}
    keys.sort(key=lambda k: (k[2], k[1]), reverse=True)
    blocks = _blocks(con, [(ord_, date) for _, ord_, date in keys])
    selected = {ord_: o in chosen for o, ord_, _ in keys}
    return tuple((b, selected[b.row_id]) for b in blocks)


def posting_amounts(
    con: sqlite3.Connection, f: TxnFilter, account: str | None, subtree: bool
) -> tuple[PostingAmount, ...]:
    """Every posting of the selected transactions (`account` None), or only those in `account` (or below it, when
    `subtree`): what a total sums. A posting without units (Beancount leaves none only on an error) is left out."""
    require_table(con, "m_postings")
    params: list[object] = []
    sql = _selected(f, "date", params)
    sql += (
        " SELECT COALESCE(p.account_kind, p.account_type), p.currency, p.amount FROM m_postings p JOIN sel"
        " ON p.transaction_ordinal = sel.txn WHERE p.amount IS NOT NULL"
    )
    if account is not None:
        if subtree:
            sql += f" AND {_under('p.account')}"
            params.extend((account, account, account))
        else:
            sql += " AND p.account = ?"
            params.append(account)
    return tuple(
        PostingAmount(_text(root), _text(commodity), _text(amount))
        for root, commodity, amount in _run(con, sql, params)
    )


# -- accounts ----------------------------------------------------------------------------------------------------------


_NAMES: Final = (
    "(SELECT 2 * rowid AS row, name, account_kind, 1 AS declared, open_date, close_date FROM m_accounts"
    " UNION ALL SELECT 2 * rowid + 1, name, account_kind, 0, NULL, NULL FROM m_account_parents)"
)
"""Every name `accounts.list` answers: the declared accounts and the parents no `open` names (the mirror's build
derives them with the engine's account grammar, S0243), each with a row unique across both."""


BANK_ID_KEYS: Final = ("account_number", "ofx-bank-id")
"""The `open` metadata keys that name a bank account (ADR-0026: the released `account_number`, and `ofx-bank-id`, a
set of OFX account ids separated by spaces since its amendment of 2026-12-11): `accounts.list`'s `bank_ids` and what
its `text` searches besides the name (S0325, A-accounts T20)."""
_ID_SET_KEY: Final = "ofx-bank-id"


def accounts_page(
    con: sqlite3.Connection, step: Step | None, limit: int, text: str | None = None
) -> tuple[tuple[AccountRow, ...], bool, bool]:
    """Up to `limit` names of `_NAMES` (declared accounts and their undeclared parents) by name (its first
    `NAME_KEY_CHARS` characters, then the row), after or before `step`, only those `text` matches when it is given
    (`_TEXT_MATCH`; S0325); and whether such names come before the first and after the last."""
    require_table(con, "m_accounts")
    require_table(con, "m_account_parents")
    forward = step is None or step.forward
    op, order = (">", "ASC") if forward else ("<", "DESC")
    key = f"substr(n.name, 1, {NAME_KEY_CHARS})"
    sql = f"SELECT n.row, {key}, n.name, n.account_kind, n.declared, n.open_date, n.close_date FROM {_NAMES} n"  # noqa: S608 (fixed fragments, every value bound)
    where, params = _name_filter(text)
    if step is not None:
        where.append(f"({key}, n.row) {op} (?, ?)")
        params.extend((step.key, step.row_id))
    if where:
        sql += " WHERE " + " AND ".join(where)
    rows = _run(con, f"{sql} ORDER BY {key} {order}, n.row {order} LIMIT ?", [*params, limit + 1])
    more = len(rows) > limit
    found = [
        AccountRow(
            _int(r), _text(k), UntrustedText(_text(n)), _opt_text(kind), _int(d) == 1, _opt_text(o), _opt_text(c)
        )
        for r, k, n, kind, d, o, c in rows[:limit]
    ]
    if not forward:
        found.reverse()
    if step is None:
        return tuple(found), False, more
    edge = (found[0] if forward else found[-1]) if found else None
    other = edge is not None and _account_beyond(con, edge, text, ahead=not forward)
    return (tuple(found), other, more) if forward else (tuple(found), more, other)


def _name_filter(text: str | None) -> tuple[list[str], list[object]]:
    """`accounts.list`'s `text` (S0325): the name, or a bank id's value as the ledger writes it (`_WRITTEN`), contains
    the text (the module's docstring: ASCII case ignored, `%` and `_` literal)."""
    if text is None:
        return [], []
    pattern = _like(text)
    keys = ", ".join(f"'{k}'" for k in BANK_ID_KEYS)
    match = (
        "(n.name LIKE ? ESCAPE '\\' OR EXISTS (SELECT 1 FROM m_accounts a, json_each(a.metadata_json) j"  # noqa: S608 (fixed fragments, every value bound)
        f" WHERE n.declared = 1 AND a.name = n.name AND j.key IN ({keys}) AND {_WRITTEN} LIKE ? ESCAPE '\\'))"
    )
    return [match], [pattern, pattern]


def known_accounts(con: sqlite3.Connection, names: Sequence[str]) -> frozenset[str]:
    """Which of `names` the ledger declares (an `open`, the mirror's `m_accounts`; S0236, INV-15), each compared
    exactly as SQLite compares text with its BINARY collation: byte for byte, so no case folding and no Unicode
    normalizing (an NFD look-alike of a declared NFC name is not it). A parent `accounts.list` answers as not declared
    (`m_account_parents`, S0243) is not read here: it is no account a posting may use. `names` is at most a request's
    postings."""
    require_table(con, "m_accounts")
    wanted = sorted(set(names))
    if not wanted:
        return frozenset()
    marks = ", ".join("?" for _ in wanted)
    rows = _run(con, f"SELECT name FROM m_accounts WHERE name IN ({marks})", wanted)  # noqa: S608 (marks only)
    return frozenset(_text(n) for (n,) in rows)


def account_kinds(con: sqlite3.Connection, names: Sequence[str]) -> dict[str, str]:
    """The canonical kind (`account_kind`, ADR-0024: computed in the engine from the ledger's root options) of each of
    `names` the ledger has, declared or an undeclared parent (`_NAMES`, as `accounts.list`'s), compared exactly
    (SQLite's BINARY collation); a name it does not have, or one whose kind is null, is left out (S0256: the trail
    record's kinds). The names go in as one JSON array, so their number is not bound by SQLite's parameters."""
    require_table(con, "m_accounts")
    require_table(con, "m_account_parents")
    wanted = sorted(set(names))
    if not wanted:
        return {}
    sql = (
        f"SELECT n.name, n.account_kind FROM {_NAMES} n"  # noqa: S608 (fixed fragments, every value bound)
        " WHERE n.name IN (SELECT value FROM json_each(?)) AND n.account_kind IS NOT NULL"
    )
    rows = _run(con, sql, (json.dumps(wanted, ensure_ascii=False),))
    return {_text(n): _text(k) for n, k in rows}


_AMOUNT: Final = re.compile(PLAIN_NOTATION)
"""A running balance as the mirror writes it (`values.number`): the wire's one plain-notation shape."""
_NEXT_COMMODITY: Final = "SELECT MIN(commodity) FROM m_running_balances WHERE account = ? AND commodity > ?"
_SUMS_AT: Final = (
    "SELECT posting_id, units, cleared_units FROM m_running_balances WHERE account = ? AND commodity = ?"
    " AND posting_id <= ? ORDER BY posting_id DESC LIMIT 1"
)
"""An account's running sums in one commodity after a posting: one step of the table's index (`balance_after`,
`accounts.balances`)."""


def balances_after(
    con: sqlite3.Connection, account: str, subtree: bool, postings: Sequence[PostingRow]
) -> dict[int, tuple[Holding, ...]]:
    """S0319 (A-transactions TS32, B.2.2 `balance_after`): for each of `postings` in `account` (or below it, when
    `subtree`), by its `posting_id`, `account`'s balance with all its sub-accounts after that posting, from the
    mirror's running balances (README "Running balances"): the posting's own commodity first, always, then every other
    commodity the account holds then (not zero), by code. Every posting of the account counts, also those the list's
    other filters leave out (R2-D2). Each lookup is one step of the table's index, so a page costs its postings times
    the account's commodities, never the account's history."""
    require_table(con, "m_running_balances")
    names = [p.account.text for p in postings]
    inside = in_subtree(con, account, names) if subtree else frozenset(n for n in names if n == account)
    wanted = [p for p in postings if p.account.text in inside]
    if not wanted:
        return {}
    commodities: list[str] = []
    after = ""
    while True:  # each distinct commodity of the account by one index step (no scan of its rows)
        found = _run(con, _NEXT_COMMODITY, [account, after])[0][0]
        if found is None:
            break
        after = _text(found)
        commodities.append(after)
    out: dict[int, tuple[Holding, ...]] = {}
    for p in wanted:
        own = p.commodity
        held: list[Holding] = []
        for commodity in sorted(commodities, key=lambda c: (c != own, c)):
            sums = _sums_at(con, account, commodity, p.posting_id)
            if sums is None:
                continue
            zero = Decimal(sums.units) == 0  # exact: the mirror's plain decimal text, checked by `_sums_at`
            if commodity == own or not zero:
                held.append(Holding(commodity, sums.units))
        out[p.posting_id] = tuple(held)
    return out


def in_subtree(con: sqlite3.Connection, account: str, names: Sequence[str]) -> frozenset[str]:
    """Which of `names` are `account` or below it, by the subtree test the transaction filter uses (`_under`; S0250,
    BL-0414): `changes.list` asks it of its records' accounts, so a change is found under a parent by the same rule a
    transaction is, and its own names are then matched exactly. It reads no table: a name the ledger no longer has (a
    record's account renamed since, ADR-0049) is told all the same. The names go in as one JSON array, so their number
    is not bound by SQLite's parameters; each comes back as the text it went in as."""
    wanted = sorted(set(names))
    if not wanted:
        return frozenset()
    sql = f"SELECT n.value FROM json_each(?) n WHERE {_under('n.value')}"  # noqa: S608 (fixed fragments, every value bound)
    rows = _run(con, sql, (json.dumps(wanted, ensure_ascii=False), account, account, account))
    return frozenset(_text(n) for (n,) in rows)


@dataclass(frozen=True, slots=True)
class Assertion:
    """A balance assertion as written: its date (ISO), account, amount in the mirror's notation (`values.number`: the
    scale as written, so `10.0` is not `10.00`) and commodity."""

    date: str
    account: str
    amount: str
    commodity: str


def passed_assertions(con: sqlite3.Connection, candidates: Sequence[Assertion]) -> frozenset[Assertion]:
    """Which of `candidates` stand in this generation and passed in its load (`m_balance_assertions.passed`, Beancount's
    own verdict: S0239, the reconciled-balance guard, `app.ops.guard`), each compared exactly (no case folding, the
    amount's text as written). `candidates` is at most the new errors of one preview."""
    require_table(con, "m_balance_assertions")
    wanted = frozenset(candidates)
    accounts = sorted({a.account for a in wanted})
    if not accounts:
        return frozenset()
    marks = ", ".join("?" for _ in accounts)
    sql = (
        "SELECT date, account, amount_number, amount_currency FROM m_balance_assertions"  # noqa: S608 (marks only)
        f" WHERE passed = 1 AND account IN ({marks})"
    )
    found = {Assertion(_text(d), _text(a), _text(n), _text(c)) for d, a, n, c in _run(con, sql, accounts)}
    return wanted & found


# -- the tree's balances (accounts.balances, S0324) --------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BalancePage:
    """What `accounts.balances` computes a page from, read on one connection to one generation:
    - `rows`, `before`, `after`: the page of `accounts_page` (the same names, the same order);
    - `parent`: each name the ledger has (`accounts.list`'s names and every account holding running balances, one no
      `open` names included) mapped to its parent (None for a root), among those names (`_parents`);
    - `kinds`: the canonical kind of each of those names `accounts.list` has (ADR-0024); a name only the running
      balances hold is absent;
    - `closed`: the accounts with a `close`;
    - `held`: the commodities of every account the page needs (each row's account, each root, their direct
      sub-accounts holding running balances, each closed account below them and its direct sub-accounts);
    - `documents`: the `document` entries of each row's account and each root (its own, any date);
    - `precision`: `commodities.display_precision` of each commodity held by a row's account or a root (None: the
      mirror has no number for it, or no row);
    - `close_dates`: the date of each closed account's `close` (S0329, BL-0561);
    - `operating_currencies`: the ledger's `option "operating_currency"` as Beancount loaded it (S0329: the tree
      shows these first); none when the mirror has no such row."""

    rows: tuple[AccountRow, ...]
    before: bool
    after: bool
    parent: dict[str, str | None]
    kinds: dict[str, str]
    closed: frozenset[str]
    held: dict[str, tuple[HeldAt, ...]]
    documents: dict[str, int]
    precision: dict[str, int | None]
    close_dates: dict[str, str]
    operating_currencies: tuple[str, ...]


_CUTS: Final = (
    "SELECT MAX(CASE WHEN date <= ? THEN posting_id END), MIN(CASE WHEN date > ? THEN posting_id END),"
    " MAX(CASE WHEN date < ? THEN posting_id END), MIN(CASE WHEN date >= ? THEN posting_id END)"
    " FROM m_running_balances"
)
_NEXT_ACCOUNT: Final = "SELECT MIN(account) FROM m_running_balances WHERE account > ?"
_CLOSED: Final = "SELECT name, close_date FROM m_accounts WHERE close_date IS NOT NULL"


def balance_page(con: sqlite3.Connection, step: Step | None, limit: int, end: str, start: str | None) -> BalancePage:
    """S0324 (A-accounts AC1b): a page of `accounts_page` and every figure `accounts.balances` computes it from: each
    needed account's running sums (TS32's `m_running_balances`, README "Running balances") at the **end cut**, after
    the last posting dated on or before `end`, and, when `start` is given, at the **start cut**, after the last
    posting dated before `start`.

    The cuts rely on the load's order being Beancount's entry order, date first (`posting_id` grows with the date;
    Beancount's loader sorts the entries after every plugin): both are found in one scan of the table, which also
    checks that no posting dated after a cut comes before it, so a mirror out of that order is `NotAMirrorError`, never
    a figure cut at the wrong posting. Every other read of the table is one step of its index `(account, commodity,
    posting_id)`: the accounts holding running balances (`_NEXT_ACCOUNT`), and per needed account its commodities
    (`_NEXT_COMMODITY`) and two sums per commodity."""
    require_table(con, "m_running_balances")
    require_table(con, "m_documents")
    require_table(con, "m_commodities")
    rows, before, after = accounts_page(con, step, limit)
    first = end if start is None else start  # with no start cut, the scan's second pair is not read
    end_at, past_end, start_at, past_start = _run(con, _CUTS, (end, end, first, first))[0]
    end_cut = 0 if end_at is None else _int(end_at)
    start_cut = 0 if start_at is None else _int(start_at)
    if (past_end is not None and _int(past_end) <= end_cut) or (
        start is not None and past_start is not None and _int(past_start) <= start_cut
    ):
        msg = "the running balances are not in date order: no day cut can be read"
        raise NotAMirrorError(msg)
    holding = _holding_accounts(con)
    listed = [_text(n) for (n,) in _run(con, f"SELECT name FROM {_NAMES}", ())]  # noqa: S608 (fixed fragments)
    parent = _parents(con, sorted(set(listed) | holding))
    kinds = account_kinds(con, listed)
    close_dates = {_text(n): _text(d) for n, d in _run(con, _CLOSED, ())}
    closed = frozenset(close_dates)
    subjects = list(dict.fromkeys([r.name.text for r in rows] + [n for n, up in parent.items() if up is None]))
    needed = _needed(subjects, parent, closed, holding)
    held = {name: _held(con, name, end_cut, None if start is None else start_cut) for name in sorted(needed)}
    shown = sorted({h.commodity for name in subjects for h in held.get(name, ())})
    return BalancePage(
        rows,
        before,
        after,
        parent,
        kinds,
        closed,
        held,
        _document_counts(con, subjects),
        _precisions(con, shown),
        close_dates,
        _operating_currencies(con),
    )


_OPERATING: Final = "SELECT value_json FROM m_ledger_options WHERE key = 'operating_currency'"


def _operating_currencies(con: sqlite3.Connection) -> tuple[str, ...]:
    """The ledger's `option "operating_currency"` (a list option: the build writes its JSON list, `["EUR", "USD"]`).
    No row names none (the order of a figure's commodities is the display's, never a figure); two rows, or a value that
    is not a list of texts, is no mirror of the build's."""
    require_table(con, "m_ledger_options")
    rows = _run(con, _OPERATING, ())
    if not rows:
        return ()
    value: object = None
    if len(rows) == 1 and isinstance(rows[0][0], str):
        try:
            value = json.loads(rows[0][0], parse_float=Decimal)
        except ValueError:  # not JSON (TODO(BL-0590): JSON nested too deeply raises RecursionError)
            value = None
    if not isinstance(value, list) or not all(isinstance(c, str) for c in cast("list[object]", value)):
        msg = f"ledger_options' operating_currency is not a list of commodities ({len(rows)} rows)"
        raise NotAMirrorError(msg)
    return tuple(cast("list[str]", value))


@dataclass(frozen=True, slots=True)
class Choices:
    """What the ledger offers a dashboard's parameters and links (S2513, BC6a; B-boards B.8 items 15 and 19 (a)), all
    of one generation:

    - `operating`: the ledger's `option "operating_currency"`, in its order, an empty one left out;
    - `posted`: every commodity posted to an Income or Expenses account (by kind), by code, declared a currency or not;
    - `years`: the years of the first and the last transaction that has postings (an `open` or a price is none), None
      without one;
    - `accounts`: every declared account with its kind, by name; `commodities`: every one with its `is_currency` mark;
    - `roots`: each canonical kind's accounts that sit under no other (`_parents`), under the ledger's own names; a kind
      without one has none."""

    operating: tuple[str, ...]
    posted: tuple[str, ...]
    years: tuple[int, int] | None
    accounts: tuple[tuple[str, str | None], ...]
    commodities: tuple[tuple[str, bool], ...]
    roots: Mapping[str, tuple[str, ...]]


_POSTED: Final = (
    "SELECT DISTINCT currency FROM m_postings WHERE account_kind IN ('Income', 'Expenses') AND currency IS NOT NULL"
    " ORDER BY currency"
)
_YEARS: Final = "SELECT MIN(year), MAX(year) FROM m_postings"
_KINDS: Final = "SELECT name, account_kind FROM m_accounts ORDER BY name"
_CODES: Final = "SELECT code, is_currency FROM m_commodities ORDER BY code"


def choices(con: sqlite3.Connection) -> Choices:
    """The ledger's `Choices`, read whole: two passes over the postings and one over the accounts' names."""
    for table in ("m_postings", "m_accounts", "m_account_parents", "m_commodities"):
        require_table(con, table)
    ((first, last),) = _run(con, _YEARS, ())
    names = {_text(n): _opt_text(k) for n, k in _run(con, f"SELECT name, account_kind FROM {_NAMES}", ())}  # noqa: S608 (fixed fragments)
    tops = sorted(name for name, up in _parents(con, list(names)).items() if up is None)
    return Choices(
        operating=tuple(c for c in _operating_currencies(con) if c),  # `option "operating_currency" ""` states none
        posted=tuple(_text(c) for (c,) in _run(con, _POSTED, ())),
        years=None if first is None else (_int(first), _int(last)),
        accounts=tuple((_text(n), _opt_text(k)) for n, k in _run(con, _KINDS, ())),
        commodities=tuple((_text(c), _int(mark) == 1) for c, mark in _run(con, _CODES, ())),
        roots={kind: tuple(n for n in tops if names[n] == kind) for kind in KINDS},
    )


def _holding_accounts(con: sqlite3.Connection) -> frozenset[str]:
    """Every account holding running balances, each by one step of the index (no scan of the rows)."""
    found: set[str] = set()
    after = ""
    while (name := _run(con, _NEXT_ACCOUNT, (after,))[0][0]) is not None:
        after = _text(name)
        found.add(after)
    return frozenset(found)


def _parents(con: sqlite3.Connection, names: Sequence[str], of: Sequence[str] | None = None) -> dict[str, str | None]:
    """Each of `names` mapped to its parent: the longest other of `names` it sits under, by `_under`, the mirror reads'
    one reading of Beancount's separator (EP-23: the build's account grammar names the parts; this only finds a name's
    place among names the build wrote). Each strictly shorter start of a name (`cut`) is looked up among the names
    (SQLite's automatic index), so the cost grows with the names' length, never with their number squared (2,000 names:
    0.04 s, where comparing every pair takes 0.9 s); of a name's starts it sits under, the longest is the greatest (a
    start sorts before every longer text). NULL for a name under no other: a root. The parent is the direct one when
    `names` holds every name above each of its names, as `balance_page` passes it (the running balances hold every
    account above a posting's, `m_account_parents` every name above an `open`). With `of` (S0329: one page of
    `accounts.list`), only those names are answered, each still placed among all of `names`."""
    asked = names if of is None else of
    sql = (
        "WITH RECURSIVE s(name) AS MATERIALIZED (SELECT value FROM json_each(?)),"  # noqa: S608 (fixed fragments)
        " q(name) AS MATERIALIZED (SELECT value FROM json_each(?)),"
        " cut(name, k) AS (SELECT name, 1 FROM q WHERE 1 < length(name)"
        " UNION ALL SELECT name, k + 1 FROM cut WHERE k + 1 < length(name))"
        " SELECT q.name, (SELECT MAX(m.name) FROM cut c JOIN s m ON m.name = substr(c.name, 1, c.k)"
        f" WHERE c.name = q.name AND {_under('q.name', 'm.name')}) FROM q"
    )
    rows = _run(con, sql, (json.dumps(list(names), ensure_ascii=False), json.dumps(list(asked), ensure_ascii=False)))
    return {_text(n): _opt_text(up) for n, up in rows}


def _needed(
    subjects: Sequence[str], parent: dict[str, str | None], closed: frozenset[str], holding: frozenset[str]
) -> set[str]:
    """The accounts whose sums a page needs: each subject, each closed account below one, and the direct sub-accounts
    of both; only those holding running balances (any other holds nothing)."""
    wanted = set(subjects)
    owners = wanted | {name for name in closed if _below_one_of(name, wanted, parent)}
    return (owners | {name for name, up in parent.items() if up in owners}) & holding


def _below_one_of(name: str, accounts: set[str], parent: dict[str, str | None]) -> bool:
    up = parent.get(name)
    while up is not None:
        if up in accounts:
            return True
        up = parent.get(up)
    return False


def _held(con: sqlite3.Connection, account: str, end_cut: int, start_cut: int | None) -> tuple[HeldAt, ...]:
    out: list[HeldAt] = []
    after = ""
    while (found := _run(con, _NEXT_COMMODITY, (account, after))[0][0]) is not None:
        after = _text(found)
        end = _sums_at(con, account, after, end_cut)
        if end is not None:
            out.append(HeldAt(after, end, None if start_cut is None else _sums_at(con, account, after, start_cut)))
    return tuple(out)


def _sums_at(con: sqlite3.Connection, account: str, commodity: str, cut: int) -> Sums | None:
    got = _run(con, _SUMS_AT, (account, commodity, cut))
    if not got:
        return None
    posting_id, units, cleared = got[0]
    for text in (units, cleared):  # the mirror's notation: never NaN, an exponent or padding (S0319)
        if _AMOUNT.fullmatch(_text(text)) is None:
            raise _bad(text)
    return Sums(_int(posting_id), _text(units), _text(cleared))


def _document_counts(con: sqlite3.Connection, names: Sequence[str]) -> dict[str, int]:
    sql = "SELECT n.value, (SELECT COUNT(*) FROM m_documents d WHERE d.account = n.value) FROM json_each(?) n"
    return {_text(n): _int(c) for n, c in _run(con, sql, (json.dumps(list(names), ensure_ascii=False),))}


def _precisions(con: sqlite3.Connection, codes: Sequence[str]) -> dict[str, int | None]:
    sql = (
        "SELECT n.value, (SELECT MAX(c.display_precision) FROM m_commodities c WHERE c.code = n.value)"
        " FROM json_each(?) n"
    )
    out: dict[str, int | None] = {}
    for code, digits in _run(con, sql, (json.dumps(list(codes), ensure_ascii=False),)):
        if digits is not None and _int(digits) < 0:
            raise _bad(digits)
        out[_text(code)] = None if digits is None else _int(digits)
    return out


def _account_beyond(con: sqlite3.Connection, row: AccountRow, text: str | None, *, ahead: bool) -> bool:
    key = f"substr(n.name, 1, {NAME_KEY_CHARS})"
    where, params = _name_filter(text)
    where.append(f"({key}, n.row) {'>' if ahead else '<'} (?, ?)")
    sql = f"SELECT 1 FROM {_NAMES} n WHERE {' AND '.join(where)} LIMIT 1"  # noqa: S608 (fixed fragments, every value bound)
    return bool(_run(con, sql, [*params, row.key, row.row]))


# -- the tree's columns (accounts.list) and one account (accounts.get), S0325 ------------------------------------------


@dataclass(frozen=True, slots=True)
class MetaEntry:
    """One metadata key the user wrote and its value as the ledger writes it (`_WRITTEN`; None: the key has no
    value), in written order; Beancount's location keys and its `__…` keys are not the user's (`_NOT_LOCATION`)."""

    key: UntrustedText
    value: UntrustedText | None


@dataclass(frozen=True, slots=True)
class Listed:
    """What `accounts.list` answers beside a row (A-accounts T20): the `open`'s currencies (None: any; a parent has
    no `open`), the date of the latest posting in the account or below it (any date, scheduled ones too; None: none),
    and its bank ids as found (`BANK_ID_KEYS`, in written order; an `ofx-bank-id` set gives one entry per id)."""

    currencies: tuple[str, ...] | None
    last_line: str | None
    bank_ids: tuple[tuple[UntrustedText, UntrustedText], ...]
    parent: str | None
    segment: str


_LAST_DATE: Final = (
    "SELECT date FROM m_running_balances WHERE account = ? AND commodity = ? ORDER BY posting_id DESC LIMIT 1"
)
_OPEN_COLUMNS: Final = "SELECT currencies_json, metadata_json FROM m_accounts WHERE name = ?"


def listed(con: sqlite3.Connection, rows: Sequence[AccountRow]) -> dict[str, Listed]:
    """`Listed` for each of `rows` (a page of `accounts_page`), by name. The last line costs one index step per
    commodity the account holds (`_NEXT_COMMODITY`, `_LAST_DATE`); the `open`'s columns one lookup per declared
    account; the parent (S0329) is found among every name `accounts.list` answers (`_parents`: closed upwards, since
    `m_account_parents` holds every name above an `open`), whatever the page's filter."""
    require_table(con, "m_running_balances")
    every = [_text(n) for (n,) in _run(con, f"SELECT name FROM {_NAMES}", ())]  # noqa: S608 (fixed fragments)
    parents = _parents(con, every, [r.name.text for r in rows]) if rows else {}
    out: dict[str, Listed] = {}
    for row in rows:
        name = row.name.text
        currencies: tuple[str, ...] | None = None
        bank: tuple[tuple[UntrustedText, UntrustedText], ...] = ()
        found = _run(con, _OPEN_COLUMNS, (name,)) if row.declared else []
        if found:
            currencies = _currencies(found[0][0])
            bank = _bank_ids(_meta_entries(con, found[0][1]))
        up = parents.get(name)
        out[name] = Listed(currencies, _last_line(con, name), bank, up, segment_of(name, up))
    return out


def _last_line(con: sqlite3.Connection, account: str) -> str | None:
    last: str | None = None
    after = ""
    while (found := _run(con, _NEXT_COMMODITY, (account, after))[0][0]) is not None:
        after = _text(found)
        for (date,) in _run(con, _LAST_DATE, (account, after)):
            day = _text(date)
            last = day if last is None or day > last else last  # ISO dates compare as text
    return last


def _bank_ids(meta: Sequence[MetaEntry]) -> tuple[tuple[UntrustedText, UntrustedText], ...]:
    """Each bank id with its key, in written order; a key with no value names none."""
    out: list[tuple[UntrustedText, UntrustedText]] = []
    for e in meta:
        if e.key.text not in BANK_ID_KEYS or e.value is None:
            continue
        if e.key.text == _ID_SET_KEY:  # a set of ids, separated by spaces (ADR-0026, 2026-12-11)
            out.extend((e.key, UntrustedText(part)) for part in e.value.text.split())
        else:
            out.append((e.key, e.value))
    return tuple(out)


def _currencies(value: object) -> tuple[str, ...] | None:
    """The `open`'s currencies (`currencies_json`, a JSON array of codes; `[]`: any currency, None here)."""
    try:
        items: object = json.loads(_text(value), parse_float=Decimal)
    except ValueError as e:
        raise _bad(value) from e
    if not isinstance(items, list):
        raise _bad(items)
    codes = tuple(_text(c) for c in cast("list[object]", items))
    return codes or None


def _meta_entries(con: sqlite3.Connection, value: object) -> tuple[MetaEntry, ...]:
    """The `MetaEntry`s of a metadata JSON object as the mirror writes it (README "Metadata JSON"; NULL: none).
    Anything but a JSON object is no mirror's (malformed JSON makes SQLite raise, which the reader answers the same)."""
    if value is None:
        return ()
    text = _text(value)
    if _run(con, "SELECT json_type(?)", (text,))[0][0] != "object":
        raise _bad(value)
    sql = f"SELECT j.key, {_WRITTEN} FROM json_each(?) j WHERE {_NOT_LOCATION} ORDER BY j.id"  # noqa: S608 (fixed fragments, every value bound)
    return tuple(MetaEntry(UntrustedText(_text(k)), _opt_untrusted(v)) for k, v in _run(con, sql, (text,)))


@dataclass(frozen=True, slots=True)
class OpenFacts:
    """The account's kept `open` (the earliest): its date, currencies (None: any), booking method (None: the
    ledger's default), metadata as written and key digest (None: no file holds it)."""

    date: str
    currencies: tuple[str, ...] | None
    booking: str | None
    meta: tuple[MetaEntry, ...]
    key_digest: str | None


@dataclass(frozen=True, slots=True)
class CloseFacts:
    """The account's latest `close`: its date, its `reason` as written (INV-21; None: none) and its key digest."""

    date: str
    reason: UntrustedText | None
    key_digest: str | None


@dataclass(frozen=True, slots=True)
class Counts:
    """All-time postings (`lines`) and transactions (told apart by their ordinal, as `transactions.list` tells them)
    in the account or below it (`_under`), with the first and last date (None: none)."""

    lines: int
    transactions: int
    first: str | None
    last: str | None


@dataclass(frozen=True, slots=True)
class Padding:
    """The padding Beancount made for a check (`_PADDING`): the `pad`'s date and source, and the amount of the padding
    posting at the check's place (None: the mirror holds no single such posting; never guessed)."""

    date: str
    source: UntrustedText
    units: str | None


@dataclass(frozen=True, slots=True)
class CheckRow:
    """A `balance` on the account: its row, date (it checks the end of the day before), key digest, amount and
    commodity as written, Beancount's verdict and, when it fails, Beancount's difference (ledger minus check), the
    padding that fed it, and the tolerance written on it (`~`; None: none written, Beancount infers one; S0328)."""

    row: int
    date: str
    key_digest: str | None
    amount: str
    commodity: str
    passed: bool
    off_by: str | None
    padding: Padding | None
    tolerance: str | None


@dataclass(frozen=True, slots=True)
class NoteRow:
    row: int
    date: str
    key_digest: str | None
    comment: UntrustedText


@dataclass(frozen=True, slots=True)
class DocumentRow:
    """A `document` on the account: its path as Beancount has it (absolute) and where it came from (README "Document
    source": a `document` line, a documents folder, or None: a plugin's)."""

    row: int
    date: str
    key_digest: str | None
    path: UntrustedText
    source: Literal["ledger", "folder"] | None


@dataclass(frozen=True, slots=True)
class Listing[R]:
    """A page of one of the account's directive lists, newest first, and whether rows come before its first (newer)
    and after its last (older)."""

    rows: tuple[R, ...]
    before: bool
    after: bool


type DirectiveList = Literal["checks", "notes", "documents"]


@dataclass(frozen=True, slots=True)
class AccountDetail:
    """Everything `accounts.get` answers about one account, read on one connection to one generation (S0325):
    - `row`: the account as `accounts.list` lists it (declared or a parent);
    - `open`, `close`: its kept `open` and latest `close` (None: none);
    - `counts`: all-time, with its sub-accounts;
    - `checks`, `notes`, `documents`: a page of each, newest first;
    - `commodities`: every commodity its `open` names or the postings of it and its sub-accounts hold, and
      `is_currency` the mirror's mark for each of them the mirror has a row for, and `operating` the ledger's operating
      currencies (the recognised keys' scope, `app.domain.account_keys`; S2000, BL-0645);
    - `last_pad`: its newest `pad`'s date and source (MR17; None: none);
    - `multiplier`: the ledger's `tolerance_multiplier` (`ledger_profile`, plain decimal text; None: the option holds
      no number), what a check's tolerance is computed with (S0328, BL-0570)."""

    row: AccountRow
    open: OpenFacts | None
    close: CloseFacts | None
    counts: Counts
    checks: Listing[CheckRow]
    notes: Listing[NoteRow]
    documents: Listing[DocumentRow]
    commodities: tuple[str, ...]
    is_currency: dict[str, bool]
    operating: tuple[str, ...]
    last_pad: tuple[str, UntrustedText] | None
    multiplier: str | None


_ACCOUNT: Final = (
    "SELECT open_date, currencies_json, booking, metadata_json, open_key_digest, close_date, close_key_digest,"
    " close_metadata_json FROM m_accounts WHERE name = ?"
)


def _posted(con: sqlite3.Connection, account: str) -> tuple[str, ...]:
    """The commodities the account or an account under it has a posting in (conventions §1's "holds", BL-0645)."""
    sql = (
        f"SELECT DISTINCT currency FROM m_postings WHERE {_under('account')} AND currency IS NOT NULL ORDER BY currency"  # noqa: S608 (fixed fragments, every value bound)
    )
    return tuple(_text(x) for (x,) in _run(con, sql, (account, account, account)))


_CURRENCY_MARKS: Final = "SELECT code, is_currency FROM m_commodities WHERE code IN (SELECT value FROM json_each(?))"
_LAST_PAD: Final = (
    "SELECT date, source_account FROM m_pad_directives WHERE account = ? ORDER BY date DESC, id DESC LIMIT 1"
)
_CHECK_COLUMNS: Final = "amount_number, amount_currency, passed, diff_number, pad_date, pad_source_account, tolerance"
"""A check's columns after `id, date, key_digest`, as `_checks` reads them (`accounts.get`, `reconcile.status`)."""
_LIST_TABLES: Final[tuple[tuple[DirectiveList, str, str], ...]] = (
    ("checks", "m_balance_assertions", _CHECK_COLUMNS),
    ("notes", "m_notes", "comment"),
    ("documents", "m_documents", "filename, source"),
)
"""Each list's table and its columns after `id, date, key_digest`."""
_PADDING: Final = (
    "SELECT b.id, p.amount FROM m_balance_assertions b JOIN m_postings p ON p.transaction_flag = 'P'"
    " AND p.account = b.account AND p.currency = b.amount_currency AND p.transaction_date = b.pad_date"
    " AND json_extract(p.posting_metadata_json, '$.filename') = json_extract(b.metadata_json, '$.filename')"
    " AND json_extract(p.posting_metadata_json, '$.lineno') = json_extract(b.metadata_json, '$.lineno')"
    " WHERE b.id IN (SELECT value FROM json_each(?))"
)
"""The padding posting of each check: Beancount's pad plugin puts the check's location on the posting it makes in the
padded account (`beancount.ops.pad`), so the posting at the check's place, on its account and in its commodity,
flagged `P` and dated the `pad`'s day, is its padding (the build pairs a check with its `pad` the same way,
`rows.pad_pairing`). A check without a location is never paired (`=`, never `IS`)."""

type Raw = tuple[int, str, str | None, tuple[object, ...]]


def account_detail(
    con: sqlite3.Connection, name: str, steps: Mapping[DirectiveList, Step | None], limit: int
) -> AccountDetail | None:
    """`AccountDetail` of `name` (compared exactly, as `known_accounts`), each list's page after or before its step in
    `steps` (absent: its first page), `limit` rows a page; None when the ledger has no such name, declared or a
    parent. Its cost: one scan of the postings for the counts and one for the account's own commodities, one for the
    padding of a page's padded checks, and index-free lookups on the directive tables (a page reads its rows and one
    more)."""
    for table in ("m_accounts", "m_account_parents", "m_postings", "m_balance_assertions", "m_notes", "m_documents"):
        require_table(con, table)
    require_table(con, "m_pad_directives")
    require_table(con, "m_commodities")
    sql = (
        f"SELECT row, substr(name, 1, {NAME_KEY_CHARS}), name, account_kind, declared, open_date, close_date"  # noqa: S608 (fixed fragments, every value bound)
        f" FROM {_NAMES} WHERE name = ?"
    )
    found = _run(con, sql, (name,))
    if not found:
        return None
    r, k, n, kind, d, o, c = found[0]
    row = AccountRow(
        _int(r), _text(k), UntrustedText(_text(n)), _opt_text(kind), _int(d) == 1, _opt_text(o), _opt_text(c)
    )
    opened, closed = _open_close(con, name)
    pages = {
        which: _directive_page(con, table, columns, name, steps.get(which), limit)
        for which, table, columns in _LIST_TABLES
    }
    declared = () if opened is None or opened.currencies is None else opened.currencies
    codes = tuple(dict.fromkeys([*declared, *_posted(con, name)]))
    pad = _run(con, _LAST_PAD, (name,))
    return AccountDetail(
        row,
        opened,
        closed,
        _counts(con, name),
        _checks(con, pages["checks"]),
        _notes(pages["notes"]),
        _documents(pages["documents"]),
        codes,
        _is_currency(con, codes),
        _operating_currencies(con),
        None if not pad else (_text(pad[0][0]), UntrustedText(_text(pad[0][1]))),
        tolerance_multiplier(con),
    )


_PROFILE: Final = "SELECT tolerance_multiplier FROM m_ledger_profile"


def tolerance_multiplier(con: sqlite3.Connection) -> str | None:
    """The ledger's `option "tolerance_multiplier"` as the build typed it (`ledger_profile`, AC1a, S0322): plain decimal
    text, or None when the option holds no number (only a plugin can put one there). The build writes exactly one row:
    none, two, or a value that is not plain decimal text is no mirror of the build's, never a guessed 0.5 (S0328)."""
    require_table(con, "m_ledger_profile")
    rows = _run(con, _PROFILE, ())
    if len(rows) != 1:
        msg = f"ledger_profile holds {len(rows)} rows, not one"
        raise NotAMirrorError(msg)
    (value,) = rows[0]
    return None if value is None else _amount(value)


def _open_close(con: sqlite3.Connection, name: str) -> tuple[OpenFacts | None, CloseFacts | None]:
    found = _run(con, _ACCOUNT, (name,))
    if not found:
        return None, None
    open_date, currencies, booking, meta, open_digest, close_date, close_digest, close_meta = found[0]
    opened = OpenFacts(
        _text(open_date),
        _currencies(currencies),
        _opt_text(booking),
        _meta_entries(con, meta),
        _opt_text(open_digest),
    )
    if close_date is None:
        return opened, None
    reason = next((e.value for e in _meta_entries(con, close_meta) if e.key.text == "reason"), None)
    return opened, CloseFacts(_text(close_date), reason, _opt_text(close_digest))


def _counts(con: sqlite3.Connection, account: str) -> Counts:
    sql = (
        "SELECT COUNT(*), COUNT(DISTINCT p.transaction_ordinal), MIN(p.transaction_date), MAX(p.transaction_date)"  # noqa: S608 (fixed fragments, every value bound)
        f" FROM m_postings p WHERE {_under('p.account')}"
    )
    lines, transactions, first, last = _run(con, sql, (account, account, account))[0]
    return Counts(_int(lines), _int(transactions), _opt_text(first), _opt_text(last))


def _is_currency(con: sqlite3.Connection, codes: Sequence[str]) -> dict[str, bool]:
    out: dict[str, bool] = {}
    for code, mark in _run(con, _CURRENCY_MARKS, (json.dumps(list(codes), ensure_ascii=False),)):
        if _int(mark) not in (0, 1):
            raise _bad(mark)
        out[_text(code)] = mark == 1
    return out


def _directive_page(
    con: sqlite3.Connection, table: str, columns: str, account: str, step: Step | None, limit: int
) -> Listing[Raw]:
    """A page of `table`'s rows on `account`, newest first (`date`, then `id`, both descending), after (older) or
    before (newer) `step`: each row's id, date, key digest and `columns`."""
    forward = step is None or step.forward
    op, order = ("<", "DESC") if forward else (">", "ASC")
    sql = f"SELECT id, date, key_digest, {columns} FROM {table} WHERE account = ?"  # noqa: S608 (fixed fragments, every value bound)
    params: list[object] = [account]
    if step is not None:
        sql += f" AND (date, id) {op} (?, ?)"
        params.extend((step.key, step.row_id))
    got = _run(con, f"{sql} ORDER BY date {order}, id {order} LIMIT ?", [*params, limit + 1])
    more = len(got) > limit
    rows: list[Raw] = [(_int(i), _text(dt), _opt_text(kd), tuple(rest)) for i, dt, kd, *rest in got[:limit]]
    if not forward:
        rows.reverse()
    if step is None:
        return Listing(tuple(rows), False, more)
    edge = (rows[0] if forward else rows[-1]) if rows else None
    other = edge is not None and _directive_beyond(con, table, account, edge, newer=forward)
    return Listing(tuple(rows), other, more) if forward else Listing(tuple(rows), more, other)


def _directive_beyond(con: sqlite3.Connection, table: str, account: str, edge: Raw, *, newer: bool) -> bool:
    sql = f"SELECT 1 FROM {table} WHERE account = ? AND (date, id) {'>' if newer else '<'} (?, ?) LIMIT 1"  # noqa: S608 (fixed fragments, every value bound)
    return bool(_run(con, sql, (account, edge[1], edge[0])))


def _checks(con: sqlite3.Connection, page: Listing[Raw]) -> Listing[CheckRow]:
    padded = [i for i, _, _, rest in page.rows if rest[4] is not None]
    units: dict[int, list[str]] = {}
    if padded:
        for check, amount in _run(con, _PADDING, (json.dumps(padded),)):
            units.setdefault(_int(check), []).append(_amount(amount))
    out: list[CheckRow] = []
    for i, date, digest, (amount, commodity, passed, diff, pad_date, pad_source, tolerance) in page.rows:
        if _int(passed) not in (0, 1) or (passed == 1) != (diff is None):  # Beancount sets the difference iff it fails
            raise _bad(passed)
        padding = None
        if pad_date is not None:
            found = units.get(i, [])
            padding = Padding(_text(pad_date), UntrustedText(_text(pad_source)), found[0] if len(found) == 1 else None)
        out.append(
            CheckRow(
                i,
                date,
                digest,
                _amount(amount),
                _text(commodity),
                passed == 1,
                None if diff is None else _amount(diff),
                padding,
                None if tolerance is None else _amount(tolerance),
            )
        )
    return Listing(tuple(out), page.before, page.after)


def _notes(page: Listing[Raw]) -> Listing[NoteRow]:
    rows = tuple(NoteRow(i, date, digest, UntrustedText(_text(rest[0]))) for i, date, digest, rest in page.rows)
    return Listing(rows, page.before, page.after)


def _documents(page: Listing[Raw]) -> Listing[DocumentRow]:
    rows = tuple(
        DocumentRow(i, date, digest, UntrustedText(_text(rest[0])), _source(rest[1]))
        for i, date, digest, rest in page.rows
    )
    return Listing(rows, page.before, page.after)


def _source(value: object) -> Literal["ledger", "folder"] | None:
    match value:
        case None:
            return None
        case "ledger":
            return "ledger"
        case "folder":
            return "folder"
        case _:
            raise _bad(value)


def _amount(value: object) -> str:
    """An amount as the mirror writes it (`rows.number`): the wire's one plain notation, never NaN or an exponent."""
    if _AMOUNT.fullmatch(_text(value)) is None:
        raise _bad(value)
    return _text(value)


# -- the reconciled-through marks (reconcile.status, S0328) ------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Since:
    """What no check has confirmed since an account's date in a commodity (S0334 fix round 2, RT-1): the transactions
    with a posting in it on the account or below it, dated after the day `Subtree.through` confirms and on or after the
    newest passing check over the posting's own account (on it or above it up to the account), up to the end cut, and
    how many of them are pending (`!`, the transaction's flag, S0319)."""

    transactions: int
    pending: int


@dataclass(frozen=True, slots=True)
class Through:
    """The passing check that dates a commodity of an account (S0334) and the account it is on."""

    account: str
    check: CheckRow


@dataclass(frozen=True, slots=True)
class Subtree:
    """One commodity across an account's subtree (Beancount's subtree rule, owner 2026-12-14; S0328 fix round 1):
    - `failing`: how many accounts below it have a failing check in the commodity dated on or before the cut;
    - `unchecked`: how many accounts, it or below it, hold a non-zero amount of the commodity of their own at the end
      cut (their own postings, not their sub-accounts') with no check in it, dated on or before the cut, on themselves
      or on an account above them up to it, and (S0334 fix round 2, RT-2) how many accounts with a posting in it after
      the date `through` would give, holding none of it, have no such check either;
    - `through` (S0334, BL-0603; owner, 2026-12-14, option 3 of `inbox/answered/20261214-parent-reconciled-through-
      date.md`): the check that dates it, "as reconciled as its least recently checked part": over its parts, the
      oldest of the newest passing check on each or on an account above it up to it; of two of one date, the one on the
      account first in name order (so an account's own check dates it whenever it has one: it covers every part, so
      none is older). None when a part has no passing check on itself or above it up to it (it was never confirmed).
      The parts: the accounts, it or below it, that hold it (as `unchecked` counts, an account no `open` names
      included), that have a check in it dated on or before the cut, and (RT-2) that have a posting in it after the
      date the others give (such a posting's cover is never older than that date: a check over it is on a part, whose
      cover is not older, or covers a left-out account, whose zero cover follows it; so the date stays, or is None
      when the posting has no cover). Left out, unless no other part is left: an account below holding none of it
      whose cover (`_best`, S0334 fix round 3, RT2-2) says zero and follows every posting on it or below it, with no
      failing check of its own on or after that cover's day (RT2-1, V4-1: `_settled`) (RT-3: nothing left to confirm),
      and an account no `open` names with no posting in it (its check is listed nowhere, S0334 verifier r1 V1-1; with
      postings it counts, r2 V2-1). When nothing else is left, the one of those whose cover is newest is the part (fix
      round 3, V3-1, RT2-4: `_newest`), a settled one before an unopened one (fix round 4, V4-3)."""

    failing: int
    unchecked: int
    through: Through | None


@dataclass(frozen=True, slots=True)
class MarkPage:
    """What `reconcile.status` reads for one page, on one connection to one generation (S0328):
    - `accounts`: the page's accounts that the ledger names (declared, or a parent of a declared one: `_NAMES`), each
      holding a `balance` check dated on or before the cut, in order (the first `NAME_KEY_CHARS` characters of the
      name, then the load's row of its first such check), each with that key and row (its cursor);
    - `before`, `after`: whether such accounts come before the first and after the last;
    - `checks`: each account's own checks dated on or before the cut, newest first (date, then the load's order);
    - `subtree`: per account, each commodity it or an account below it holds or has a check in (`Subtree`);
    - `since`: per account and commodity with a date (`Subtree.through`), what no check has confirmed since (`Since`),
      Beancount's padding left out."""

    accounts: tuple[tuple[str, str, int], ...]
    before: bool
    after: bool
    checks: dict[str, tuple[CheckRow, ...]]
    subtree: dict[str, dict[str, Subtree]]
    since: dict[tuple[str, str], Since]


_DAYS: Final = (
    "SELECT transaction_date, MIN(posting_id), MAX(posting_id) FROM m_postings GROUP BY transaction_date"
    " ORDER BY transaction_date"
)
_AFTER_CHECK: Final = (
    "SELECT posting_id FROM m_running_balances WHERE account = ? AND commodity = ? AND posting_id > ?"
    " AND posting_id <= ?"
)
"""The postings in an account or below it, in one commodity, between two cuts: one range of the running balances'
index `(account, commodity, posting_id)`."""
_TXN_OF: Final = (
    "SELECT posting_id, transaction_ordinal, transaction_flag, transaction_key_digest FROM m_postings"
    " WHERE posting_id IN (SELECT value FROM json_each(?))"
)
_PADDING_FLAG: Final = "P"
"""Beancount's flag on the padding transaction it makes for a `pad` (`flags.FLAG_PADDING`); such a transaction stands at
the `pad`'s place, where no parsed transaction stands (`transaction_key_digest` NULL). A transaction the user writes
with the bare flag `P` (`2026-10-11 P "Shop"`; Beancount refuses `'P`) has a key of its own and is the user's (S0328
fix round 1, RF-2; verifier r2 V2-4)."""
_DECLARED: Final = "account IN (SELECT name FROM m_accounts UNION ALL SELECT name FROM m_account_parents)"
"""A check's account is a name of the ledger (`_NAMES`): a `balance` on an account no `open` names, which Beancount
keeps and reports, is listed nowhere, as `account=` answers that name `ACCOUNT_UNKNOWN` (S0328 fix round 1, V-2)."""
_BELOW_CHECKS: Final = (
    "SELECT account, amount_currency, MIN(passed), MAX(passed), "  # noqa: S608 (fixed fragments, every value bound)
    + _DECLARED
    + " FROM m_balance_assertions WHERE {under} AND account <> ?{cut} GROUP BY account, amount_currency"
)
"""Per account strictly below one and commodity, whether a check fails (`MIN(passed)` 0), whether one is there and
whether the account is a name of the ledger (`_DECLARED`: 1, or 0 for a `balance` on an account no `open` names)."""
_BELOW_NEWEST: Final = (
    "SELECT id, date, key_digest, {columns}, account FROM (SELECT *, ROW_NUMBER() OVER (PARTITION BY account,"
    " amount_currency ORDER BY date DESC, id DESC) AS n FROM m_balance_assertions WHERE {under} AND account <> ?"
    " AND passed = 1{cut}) WHERE n = 1"
)
"""Per account strictly below one and commodity, its newest passing check (date, then the load's order: as an account's
own checks are ordered in `mark_page`)."""
_BELOW_FAILING: Final = (
    "SELECT account, amount_currency, date, id FROM (SELECT account, amount_currency, date, id, ROW_NUMBER() OVER"
    " (PARTITION BY account, amount_currency ORDER BY date DESC, id DESC) AS n FROM m_balance_assertions WHERE {under}"
    " AND account <> ? AND passed = 0{cut}) WHERE n = 1"
)
"""Per account strictly below one and commodity, the date and row of its newest failing check (S0334 fix round 3,
RT2-1: a zero check a newer failing check follows settles nothing)."""


def mark_page(
    con: sqlite3.Connection,
    step: Step | None,
    limit: int,
    *,
    account: str | None,
    subtree: bool,
    cut: str | None,
    end: str | None,
) -> MarkPage | None:
    """`MarkPage` of the accounts holding a check dated on or before `cut` (None: every check), only `account` (and,
    with `subtree`, the accounts below it, `_under`) when it is given, `limit` accounts after or before `step`; the
    held commodities and what follows a check up to the end of `end` (None: every posting). None when `account` is
    given and the ledger has no such name, declared or a parent (`_NAMES`, compared exactly).

    The day cuts rely on the load's order being date first (`posting_id` grows with the date, as `balance_page`'s):
    one scan of the postings by date finds every cut and checks that order, so a mirror out of it is
    `NotAMirrorError`, never a count cut at the wrong posting. Its cost: that scan, a scan of the checks for the page,
    one query per account for its checks, three over the checks below it (which fail, the newest passing, the newest
    failing), index steps for what it holds, per commodity with a date one index range after that date per account of
    its subtree with a posting in it there (`_moved`), and one look-up of those postings' transactions."""
    for table in ("m_accounts", "m_account_parents", "m_postings", "m_running_balances", "m_balance_assertions"):
        require_table(con, table)
    if account is not None and not _run(con, f"SELECT 1 FROM {_NAMES} n WHERE n.name = ?", (account,)):  # noqa: S608 (fixed fragments, every value bound)
        return None
    where: list[str] = [_DECLARED]
    params: list[object] = []
    if cut is not None:
        where.append("date <= ?")
        params.append(cut)
    if account is not None:
        where.append(_under("account") if subtree else "account = ?")
        params.extend((account, account, account) if subtree else (account,))
    groups = (
        f"SELECT account, substr(account, 1, {NAME_KEY_CHARS}) AS k, MIN(id) AS r FROM m_balance_assertions"  # noqa: S608 (fixed fragments, every value bound)
        + " WHERE "
        + " AND ".join(where)
        + " GROUP BY account"
    )
    forward = step is None or step.forward
    op, order = (">", "ASC") if forward else ("<", "DESC")
    sql = f"SELECT account, k, r FROM ({groups})"  # noqa: S608 (fixed fragments, every value bound)
    asked = list(params)
    if step is not None:
        sql += f" WHERE (k, r) {op} (?, ?)"
        asked.extend((step.key, step.row_id))
    rows = _run(con, f"{sql} ORDER BY k {order}, r {order} LIMIT ?", [*asked, limit + 1])
    more = len(rows) > limit
    found = [(_text(a), _text(k), _int(r)) for a, k, r in rows[:limit]]
    if not forward:
        found.reverse()
    if step is None:
        before, after = False, more
    else:
        edge = (found[0] if forward else found[-1]) if found else None
        beyond = f"SELECT 1 FROM ({groups}) WHERE (k, r) {'<' if forward else '>'} (?, ?) LIMIT 1"  # noqa: S608 (fixed fragments, every value bound)
        other = edge is not None and bool(_run(con, beyond, [*params, edge[1], edge[2]]))
        before, after = (other, more) if forward else (more, other)
    dates, lasts = _day_cuts(con)
    end_cut = (lasts[-1] if lasts else 0) if end is None else _last_by(dates, lasts, end, inclusive=True)
    checks: dict[str, tuple[CheckRow, ...]] = {}
    below: dict[str, dict[str, Subtree]] = {}
    wanted: dict[tuple[str, str], list[int]] = {}
    holding = _holding_accounts(con) if found else frozenset[str]()
    for name, _, _ in found:
        sql = f"SELECT id, date, key_digest, {_CHECK_COLUMNS} FROM m_balance_assertions WHERE account = ?"  # noqa: S608 (fixed fragments, every value bound)
        bound: list[object] = [name]
        if cut is not None:
            sql += " AND date <= ?"
            bound.append(cut)
        raw = [
            (_int(i), _text(d), _opt_text(kd), tuple(rest))
            for i, d, kd, *rest in _run(con, f"{sql} ORDER BY date DESC, id DESC", bound)
        ]
        checks[name] = _checks(con, Listing(tuple(raw), before=False, after=False)).rows
        below[name], unconfirmed = _subtree(con, name, checks[name], holding, cut, (dates, lasts, end_cut))
        for commodity, ids in unconfirmed.items():
            wanted[(name, commodity)] = ids
    return MarkPage(tuple(found), before, after, checks, below, _since(con, wanted))


def _subtree(
    con: sqlite3.Connection,
    account: str,
    own: tuple[CheckRow, ...],
    holding: frozenset[str],
    cut: str | None,
    days: tuple[list[str], list[int], int],
) -> tuple[dict[str, Subtree], dict[str, list[int]]]:
    """`Subtree` of each commodity `account` or an account below it holds or has a check in, and for each one with a
    date the postings no check has confirmed since (`Since`'s, S0334 fix round 2, RT-1). An account's own amount is its
    running sum with its sub-accounts less its direct sub-accounts' (exact: a context that never rounds), since the
    running balances hold every account above a posting's (`_parents` then finds the direct one); an account above a
    holder or a checked account is found by walking those parents up to `account` (`_best`). `days` are the day cuts
    (`_day_cuts`) and the end cut."""
    dates, lasts, end_cut = days
    sql = _BELOW_CHECKS.format(under=_under("account"), cut="" if cut is None else " AND date <= ?")
    bound: list[object] = [account, account, account, account]
    if cut is not None:
        bound.append(cut)
    checked: dict[str, set[str]] = {}
    unknown: set[str] = set()  # accounts below with a check and no `open` (S0334 verifier r1 V1-1)
    failing: dict[str, int] = {}
    for name, commodity, low, high, declared in _run(con, sql, bound):
        if _int(low) not in (0, 1) or _int(high) not in (0, 1) or _int(declared) not in (0, 1):
            raise _bad(next(v for v in (low, high, declared) if _int(v) not in (0, 1)))
        checked.setdefault(_text(commodity), set()).add(_text(name))
        if _int(declared) == 0:
            unknown.add(_text(name))
        if _int(low) == 0:
            failing[_text(commodity)] = failing.get(_text(commodity), 0) + 1
    newest: dict[str, dict[str, CheckRow]] = {}
    for c in own:
        checked.setdefault(c.commodity, set()).add(account)
        if c.passed:
            newest.setdefault(c.commodity, {}).setdefault(account, c)  # `own` is newest first
    failed: dict[str, dict[str, tuple[str, int]]] = {}  # each account below: its newest failing check's date and row
    sql = _BELOW_FAILING.format(under=_under("account"), cut="" if cut is None else " AND date <= ?")
    for name, commodity, date, row in _run(con, sql, bound):
        failed.setdefault(_text(commodity), {})[_text(name)] = (_text(date), _int(row))
    sql = _BELOW_NEWEST.format(
        columns=_CHECK_COLUMNS, under=_under("account"), cut="" if cut is None else " AND date <= ?"
    )
    found = _run(con, sql, bound)
    raw = tuple((_int(i), _text(d), _opt_text(kd), tuple(rest)) for i, d, kd, *rest, _ in found)
    for (*_, name), c in zip(found, _checks(con, Listing(raw, before=False, after=False)).rows, strict=True):
        newest.setdefault(c.commodity, {})[_text(name)] = c
    inside = sorted(in_subtree(con, account, sorted(holding)))
    sums = {name: {h.commodity: h.end for h in _held(con, name, end_cut, None)} for name in inside}
    # a checked account below that never held anything has no running balance: placed among the others for the walk
    up = _parents(con, sorted({*inside, account, *(n for names in checked.values() for n in names)}))
    children: dict[str, list[str]] = {}
    for child, parent in up.items():
        if parent is not None and child in sums:
            children.setdefault(parent, []).append(child)
    exact = exact_context()
    holders: dict[str, list[str]] = {}
    for name in inside:
        for commodity, units in sums[name].items():
            mine = exact.create_decimal(units.units)  # exact: the mirror's plain decimal text, checked by `_sums_at`
            for child in children.get(name, []):
                if commodity in sums[child]:
                    theirs = exact.create_decimal(sums[child][commodity].units)  # exact: the mirror's text, as above
                    mine = exact.subtract(mine, theirs)
            if mine != 0:
                holders.setdefault(commodity, []).append(name)
    out: dict[str, Subtree] = {}
    unconfirmed: dict[str, list[int]] = {}
    for commodity in sorted(checked.keys() | holders.keys()):
        covering = checked.get(commodity, set())
        held = holders.get(commodity, [])
        mine = newest.get(commodity, {})
        unchecked = sum(not _checked_over(holder, account, covering, up) for holder in held)
        # the last posting in the commodity on each account or below it, up to the end cut
        lines = {name: sums[name][commodity].posting_id for name in inside if commodity in sums[name]}
        # accounts below with a check and nothing for it to confirm: a check on a name no `open` declares with no line
        # in the commodity (`empty`: S0334 verifier r1 V1-1, r2 V2-1), or settled at zero (RT-3, RT2-1, RT2-2, V4-1);
        # when nothing else is a part, the newest of their covers dates it (V3-1, RT2-4), the settled ones first (V4-3)
        fails = failed.get(commodity, {})
        empty = {name for name in covering - {account} - set(held) if name in unknown and name not in lines}
        settled = {
            name
            for name in covering - {account} - set(held) - empty
            if _settled(name, account, (mine, fails, up), lines.get(name), (dates, lasts))
        }
        # an unopened name with no line confirms nothing in the ledger: it dates the commodity only when no settled
        # account is left (S0334 verifier r4 V4-3)
        parts = (
            sorted((covering | set(held)) - settled - empty)
            or _newest(account, sorted(settled), mine, up)
            or _newest(account, sorted(empty), mine, up)
        )
        through = _cover(account, parts, mine, up)
        if through is not None:
            start = _last_by(dates, lasts, through.check.date, inclusive=False)
            moved = _moved(con, commodity, [n for n, last in lines.items() if last > start], start, end_cut)
            later = sorted(set(moved.values()) - set(parts))
            through = _cover(account, [*parts, *later], mine, up)
            if through is None:  # RT-2: a line after the date with no passing check over it
                unchecked += sum(not _checked_over(name, account, covering, up) for name in later)
            else:  # RT-1: what no check has confirmed, each line after its own account's covering check
                after = {name: _after(_best(name, account, mine, up), dates, lasts) for name in set(moved.values())}
                unconfirmed[commodity] = [posting for posting, name in moved.items() if posting > after[name]]
        out[commodity] = Subtree(failing.get(commodity, 0), unchecked, through)
    return out, unconfirmed


def _checked_over(name: str, account: str, covering: set[str], up: dict[str, str | None]) -> bool:
    """Whether a check in the commodity (passing or failing; `covering`) is on `name` or on an account above it up to
    `account` (S0328's subtree rule: an account with none is an unchecked holder)."""
    at: str | None = name
    while at is not None and at not in covering:
        at = None if at == account else up.get(at)
    return at is not None


def _settled(
    name: str,
    account: str,
    checks: tuple[dict[str, CheckRow], dict[str, tuple[str, int]], dict[str, str | None]],
    last: int | None,
    days: tuple[list[str], list[int]],
) -> bool:
    """RT-3 (S0334 fix rounds 2 to 4): an account below holding none of the commodity of its own is settled when its
    cover (`_best`: the newest passing check on it or above it up to `account`, RT2-2) says zero, no posting on it or
    below it comes on or after that check's day, and its own newest failing check, if any, is older (RT2-1): nothing
    there is left for a check to confirm, so it holds no date back (a closed, sold-out account needs no new check, nor
    do its sub-accounts once a zero check above them follows them). "Older": by date, then the load's order when the
    cover is its own check (as S0328 orders one account's checks); by date alone when the cover is on an account above
    it, so a failing check on the cover's own day keeps it a part (Beancount checks both at the start of the day; the
    order of two lines on two accounts means nothing: verifier r4 V4-1).

    A failing check on an account above it is not read (the proof, made exact on same-day ties in fix round 4, V4-4):
    one dated on or after this cover's day that no passing check of its own account follows on that day makes that
    account no settled one (its cover is on its own path, so not newer than this one's, and a settled account's
    failing check is before its cover), so it is a part, its cover not newer, and on a tie of dates on this cover's
    account or above it, first in name order: this account changes neither the date nor the account named. One that a
    passing check of its own account follows on its day is superseded there, and that check, of the same day on this
    account's path, covers this account at that date too (`_best` takes the nearer check of a tie, so this cover may
    be a check below it of that day).
    `checks`: each account's newest passing check, each account's newest failing check (date, row), the parents."""
    newest, fails, up = checks
    cover = _best(name, account, newest, up)
    if cover is None or exact_context().create_decimal(cover.check.amount) != 0:  # exact: the mirror's decimal text
        return False
    if last is not None and last > _last_by(*days, cover.check.date, inclusive=False):
        return False
    failing = fails.get(name)
    if failing is None:
        return True
    if cover.account == name:  # its own checks: on one day, the load's order (as S0328 orders them)
        return failing < (cover.check.date, cover.check.row)
    return failing[0] < cover.check.date  # a cover on another account: on its day, the order says nothing (V4-1)


def _newest(account: str, settled: list[str], newest: dict[str, CheckRow], up: dict[str, str | None]) -> list[str]:
    """The part that dates a commodity only settled accounts are left in (S0334 fix round 3, V3-1, RT2-4): the one whose
    cover is newest, the first in name order on a tie (each has had no posting since its cover, so the newest is the
    truest day); none when none has a cover (a failing-only check on a name no `open` declares). `_subtree` asks it
    first for the accounts settled at zero, then for the unopened names with no posting (fix round 4, V4-3)."""
    chosen: tuple[str, Through] | None = None
    for name in settled:
        best = _best(name, account, newest, up)
        if best is not None and (chosen is None or best.check.date > chosen[1].check.date):
            chosen = (name, best)
    return [] if chosen is None else [chosen[0]]


def _moved(con: sqlite3.Connection, commodity: str, names: list[str], start: int, end_cut: int) -> dict[int, str]:
    """Each posting in the commodity after the cut `start` up to `end_cut` on one of `names` (accounts of one subtree
    with every account above a posting's among them, as the running balances hold it), mapped to the account it is
    on: the deepest of `names` with a running balance at it (one index range per account, `_AFTER_CHECK`)."""
    out: dict[int, str] = {}
    for name in names:
        for (posting,) in _run(con, _AFTER_CHECK, (name, commodity, start, end_cut)):
            found = out.get(_int(posting))
            if found is None or len(name) > len(found):
                out[_int(posting)] = name
    return out


def _after(best: Through | None, dates: list[str], lasts: list[int]) -> int:
    """The last posting a covering check confirms (those dated before its day); a part with none has none confirmed."""
    return 0 if best is None else _last_by(dates, lasts, best.check.date, inclusive=False)


def _best(part: str, account: str, newest: dict[str, CheckRow], up: dict[str, str | None]) -> Through | None:
    """The newest of the passing checks (`newest`: each account's newest) on `part` or above it up to `account`; of two
    of one date, the nearer (met first on the way up). None when there is none."""
    best: Through | None = None
    at: str | None = part
    while at is not None:
        found = newest.get(at)
        if found is not None and (best is None or found.date > best.check.date):
            best = Through(at, found)
        at = None if at == account else up.get(at)
    return best


def _cover(account: str, parts: list[str], newest: dict[str, CheckRow], up: dict[str, str | None]) -> Through | None:
    """`Subtree.through`: for each part, its `_best`; the oldest of those, the account first in name order on a tie;
    None when a part has none."""
    oldest: Through | None = None
    for part in parts:
        best = _best(part, account, newest, up)
        if best is None:
            return None
        if oldest is None or (best.check.date, best.account) < (oldest.check.date, oldest.account):
            oldest = best
    return oldest


def _day_cuts(con: sqlite3.Connection) -> tuple[list[str], list[int]]:
    """Each posting date in order, with the last `posting_id` dated on it; a date whose first posting comes before an
    earlier date's last breaks the load's date order (`mark_page`)."""
    dates: list[str] = []
    lasts: list[int] = []
    for date, first, last in _run(con, _DAYS, ()):
        if lasts and _int(first) <= lasts[-1]:
            msg = "the postings are not in date order: no day cut can be read"
            raise NotAMirrorError(msg)
        dates.append(_text(date))
        lasts.append(_int(last))
    return dates, lasts


def _last_by(dates: list[str], lasts: list[int], date: str, *, inclusive: bool) -> int:
    """The last `posting_id` dated on or before `date` (`inclusive`), or before it; 0 when none is (ISO dates compare
    as text)."""
    at = bisect.bisect_right(dates, date) if inclusive else bisect.bisect_left(dates, date)
    return lasts[at - 1] if at else 0


def _since(con: sqlite3.Connection, wanted: dict[tuple[str, str], list[int]]) -> dict[tuple[str, str], Since]:
    every = sorted({i for ids in wanted.values() for i in ids})
    txn: dict[int, tuple[int, bool, bool]] = {}
    if every:
        for posting, ordinal, flag, key in _run(con, _TXN_OF, (json.dumps(every),)):
            txn[_int(posting)] = (_int(ordinal), flag == "!", flag == _PADDING_FLAG and key is None)
    out: dict[tuple[str, str], Since] = {}
    for key, ids in wanted.items():
        if any(i not in txn for i in ids):
            msg = "a running balance names a posting the postings table does not hold"
            raise NotAMirrorError(msg)
        written = [txn[i] for i in ids if not txn[i][2]]  # Beancount's padding is no transaction the user wrote
        out[key] = Since(len({t[0] for t in written}), len({t[0] for t in written if t[1]}))
    return out


# -- the lots of a day (I-investments D1, S3000) -----------------------------------------------------------------------

_LOT_POSTINGS: Final = (
    "SELECT account, currency, amount, cost_amount, cost_currency, cost_date, cost_label FROM m_postings"
    " WHERE cost_currency IS NOT NULL AND transaction_date <= ?"
    " AND (? IS NULL OR currency = ?) AND (? IS NULL OR account = ?) ORDER BY posting_id"
)
_ISO_DAY: Final = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def lot_postings(
    con: sqlite3.Connection, day: dt.date, commodity: str | None, account: str | None
) -> tuple[AtCost, ...]:
    """S3000 (I-investments D1, B.3, [T5]): the booked postings held at cost (a cost after booking: the engine writes
    the cost's currency exactly then, `rows.posting_rows`) whose transaction is dated on or before `day`, in the load's
    order (`posting_id`), which `app.domain.investments.lots.lots_of` folds into the lots of that day. `commodity` and
    `account` narrow them, each compared exactly (an account is never a subtree here). Each number is the mirror's
    plain notation and each date an ISO day, or the file is `NotAMirrorError`."""
    c, a = commodity, account
    out: list[AtCost] = []
    for acct, code, units, cost, currency, acquired, label in _run(con, _LOT_POSTINGS, (day.isoformat(), c, c, a, a)):
        out.append(
            AtCost(
                _text(acct),
                _text(code),
                _amount(units),
                None if cost is None else _amount(cost),
                _text(currency),
                None if acquired is None else _day(acquired),
                _opt_text(label),
            )
        )
    return tuple(out)


def _day(value: object) -> dt.date:
    text = _text(value)
    if _ISO_DAY.fullmatch(text) is None:
        raise _bad(text)
    try:
        return dt.date.fromisoformat(text)
    except ValueError as e:
        raise _bad(text) from e


# -- the kinds of a row's values ---------------------------------------------------------------------------------------


def _bad(value: object) -> NotAMirrorError:
    return NotAMirrorError(f"a list read found a value not of its column's kind ({type(value).__name__})")


def _text(value: object) -> str:
    if not isinstance(value, str):
        raise _bad(value)
    return value


def _opt_text(value: object) -> str | None:
    return None if value is None else _text(value)


def _opt_untrusted(value: object) -> UntrustedText | None:
    return None if value is None else UntrustedText(_text(value))


def _int(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise _bad(value)
    return value


def _mark(value: object) -> tuple[Off, ...] | None:
    """The mirror's unbalanced mark (`[{commodity, residual, tolerance}]`, the engine's `rows.unbalanced_marks`)."""
    if value is None:
        return None
    try:
        items: object = json.loads(_text(value), parse_float=Decimal)
    except ValueError as e:
        raise _bad(value) from e
    if not isinstance(items, list):
        raise _bad(items)
    out: list[Off] = []
    for item in cast("list[object]", items):
        if not isinstance(item, dict):
            raise _bad(item)
        fields = cast("dict[str, object]", item)
        out.append(Off(_text(fields.get("commodity")), _text(fields.get("residual")), _text(fields.get("tolerance"))))
    return tuple(out)


def _price_form(value: object) -> Literal["@", "@@"] | None:
    match value:
        case None:
            return None
        case "@":
            return "@"
        case "@@":
            return "@@"
        case _:
            raise _bad(value)


def _cost_form(value: object) -> Literal["{}", "{{}}"] | None:
    match value:
        case None:
            return None
        case "{}":
            return "{}"
        case "{{}}":
            return "{{}}"
        case _:
            raise _bad(value)


def _written(columns: Sequence[object]) -> Written | None:
    """The as-written columns of one posting (the engine's `rows.written_columns`): all NULL where no written posting
    stands; anything else not of their shapes is a mirror this reader cannot read."""
    index, price, price_number, cost, numbers, auto = columns
    if index is None:
        if any(c is not None for c in columns):
            raise _bad(columns)
        return None
    if _int(auto) not in (0, 1):
        raise _bad(auto)
    parts: WrittenCost | None = None
    if numbers is not None:
        try:
            item: object = json.loads(_text(numbers), parse_float=Decimal)
        except ValueError as e:
            raise _bad(numbers) from e
        if not isinstance(item, dict):
            raise _bad(item)
        fields = cast("dict[str, object]", item)
        parts = WrittenCost(
            _opt_text(fields.get("per")),
            _opt_text(fields.get("total")),
            _opt_text(fields.get("currency")),
            _opt_text(fields.get("date")),
            _opt_untrusted(fields.get("label")),
        )
    if (cost is None) != (parts is None):
        raise _bad(columns)
    return Written(_int(index), _price_form(price), _opt_text(price_number), _cost_form(cost), parts, auto == 1)


def _key(value: object, sort: Sort) -> Key:
    """A sort key's text as a cursor carries it: an amount text longer than `AMOUNT_KEY_CHARS` is carried as none (a
    date is 10 characters, a payee key at most `PAYEE_KEY_CHARS`)."""
    text = _text(value)
    return None if sort == "amount" and len(text) > AMOUNT_KEY_CHARS else text


# --- an import's anchor (A-import I4b; S1500) -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AnchorFacts:
    """A declared account as an import's anchor check reads it: its canonical kind, its `open` and `close` dates (ISO
    text; `close_date` None while open) and the currencies its `open` lists (empty: any; S1500 fix round 2, RF-4)."""

    name: str
    kind: str | None
    open_date: str | None
    close_date: str | None
    currencies: tuple[str, ...] = ()


_AMOUNT_TYPE: Final = "<class 'beancount.core.amount.Amount'>"
"""The type tag of an amount among a `custom` directive's values (README "Metadata JSON")."""
_STATED_CODES: Final = (
    "SELECT 1 FROM m_commodities WHERE code = ?1"
    " UNION ALL SELECT 1 FROM m_accounts a, json_each(a.currencies_json) c WHERE c.value = ?1"
    " UNION ALL SELECT 1 FROM m_ledger_options o, json_each(o.value_json) k"
    " WHERE o.key IN ('inferred_tolerance_default', 'display_precision') AND k.key = ?1 AND ?1 <> '*'"
    " UNION ALL SELECT 1 FROM m_custom_directives d, json_each(d.values_json) v"
    " WHERE CASE WHEN v.type = 'array' THEN"  # a plugin's value can be a bare text, which is no JSON of its own
    " json_extract(v.value, '$[1]') = ?2 AND json_extract(v.value, '$[0][1]') = ?1 END LIMIT 1"
)
"""Every place but the operating currencies where the mirror holds a code as a code (`knows_currency`)."""


def knows_currency(con: sqlite3.Connection, code: str) -> bool:
    """Whether the ledger states the code `code`, compared exactly (S1520): a commodity of the `commodities` table (one
    row per code declared, or used in a posting's units, cost or price, a price or a balance check); one an `open`
    lists, whichever account's; an operating currency; one a tolerance or a display precision option is for (`*`, for
    every code, names none); or one an amount of a `custom` directive is in. A code only an `open`, an option or a
    `custom` directive names has no commodity row (the build's rule, `surface.toml` `commodities.row`). A code in
    metadata does not count: the mirror keeps it as text, which nothing tells from any other text. A code Beancount read
    from a ledger file is always well formed; one a plugin made, or an option names (Beancount takes any text there), is
    what the ledger says, whatever its form."""
    for table in ("m_commodities", "m_accounts", "m_ledger_options", "m_custom_directives"):
        require_table(con, table)
    if code in _operating_currencies(con):
        return True
    try:
        code.encode()
    except UnicodeEncodeError:  # a lone surrogate (a rule file can hold one): no ledger has it, and SQLite takes none
        return False
    return bool(_run(con, _STATED_CODES, (code, _AMOUNT_TYPE)))


OFX_BANK_ID: Final = "ofx-bank-id"
"""The `open`'s key holding a set of OFX account ids, separated by single spaces (ADR-0026 amendment of 2026-12-11)."""


def anchor_facts(con: sqlite3.Connection, name: str) -> AnchorFacts | None:
    """The declared account `name` (compared exactly), or None when no `open` names it (a parent is no anchor)."""
    require_table(con, "m_accounts")
    rows = _run(
        con, "SELECT name, account_kind, open_date, close_date, currencies_json FROM m_accounts WHERE name = ?", (name,)
    )
    if not rows:
        return None
    n, kind, opened, closed, codes = rows[0]
    return AnchorFacts(_text(n), _opt_text(kind), _opt_text(opened), _opt_text(closed), _codes(codes))


def _codes(value: object) -> tuple[str, ...]:
    """An `open`'s currencies as the mirror keeps them (a JSON list of codes; none or empty: any)."""
    if not isinstance(value, str):
        return ()
    codes: object = json.loads(value, parse_float=Decimal)
    if not isinstance(codes, list):
        return ()
    return tuple(c for c in cast("list[object]", codes) if isinstance(c, str))


def accounts_holding_ofx_id(con: sqlite3.Connection, account_id: str) -> tuple[str, ...]:
    """The declared accounts whose `ofx-bank-id` set holds `account_id` as one of its elements (exactly; CAP-IMP-OFX-
    DETECT; ADR-0026: "an id is present when it is one of the elements"), in name order. A value that is not text is
    no set of ids."""
    require_table(con, "m_accounts")
    sql = (
        "SELECT name, json_extract(metadata_json, '$.\"ofx-bank-id\"') FROM m_accounts"
        " WHERE metadata_json IS NOT NULL AND json_valid(metadata_json)"
        " AND json_type(metadata_json, '$.\"ofx-bank-id\"') = 'text' ORDER BY name"
    )
    return tuple(_text(n) for n, ids in _run(con, sql, ()) if isinstance(ids, str) and account_id in ids.split(" "))


def last_posting_date(con: sqlite3.Connection, account: str) -> str | None:
    """The latest date of a posting on exactly `account`, by any writer (A-import D3, `ledger_ends`), or None. A scan
    of the postings (the mirror has no index on the account; one read per source): `accounts.list`'s `last_line`
    replaces it (JB-27, BL-1502)."""
    require_table(con, "m_postings")
    rows = _run(con, "SELECT MAX(transaction_date) FROM m_postings WHERE account = ?", (account,))
    return _opt_text(rows[0][0]) if rows else None


@dataclass(frozen=True, slots=True)
class MatchRow:
    """A posting the import matcher may match a statement line with (`match_candidates`): its transaction's id and
    content hash (the Draft's `target`), date, payee and narration, its amount as written, its own metadata and its
    transaction's (JSON text, or None), whether another leg, on another account, carries an `import-key`, and the
    accounts of its transaction's other legs (S1510 fix round 2, DR-4: a legacy `source_account` names one of them, or
    none)."""

    transaction_id: str
    content_hash: str
    date: str
    payee: UntrustedText | None
    narration: UntrustedText
    amount: str
    posting_meta: str | None
    transaction_meta: str | None
    other_leg_keyed: bool
    legs: frozenset[str] = frozenset()


_MATCH_SQL: Final = (
    "SELECT transaction_id, transaction_content_hash, transaction_date, transaction_payee, transaction_narration,"
    " amount, posting_metadata_json, transaction_metadata_json, transaction_ordinal"
    " FROM m_postings WHERE account = ? AND currency = ? AND transaction_date >= ? AND transaction_date <= ?"
    " AND transaction_flag IS NOT 'P' ORDER BY transaction_date, posting_id"
)
_LEGS_SQL: Final = (
    "SELECT transaction_ordinal, account, posting_metadata_json IS NOT NULL AND json_valid(posting_metadata_json)"
    " AND json_type(posting_metadata_json, '$.\"import-key\"') = 'text'"
    " FROM m_postings WHERE transaction_ordinal IN (SELECT value FROM json_each(?)) AND account <> ?"
)


def match_candidates(
    con: sqlite3.Connection, account: str, currency: str, windows: Sequence[tuple[str, str]]
) -> list[MatchRow]:
    """The postings on exactly `account` in `currency` dated within one of `windows` (ISO date pairs, in order, apart),
    by any writer (L4-05), in date order: the import matcher's ledger side (A-import B.2 "Matching"; S1510).
    Beancount's padding (flag `P`, which no file holds) is left out. The account's postings from the first window's
    start to the last's end are read once, streamed, and only those inside a window kept (S1510 fix round 2, SR-M: a
    file of two lines years apart never holds the years between); then one read of the kept transactions' other legs."""
    require_table(con, "m_postings")
    if not windows:
        return []
    starts = [w[0] for w in windows]
    kept: list[tuple[object, ...]] = []
    for row in con.execute(_MATCH_SQL, (account, currency, windows[0][0], windows[-1][1])):
        day = _text(row[2])
        k = bisect.bisect_right(starts, day) - 1
        if k >= 0 and day <= windows[k][1]:
            kept.append(tuple(row))
    legs: dict[object, set[str]] = {}
    keyed: set[object] = set()
    if kept:
        ordinals = json.dumps(sorted({int(str(r[8])) for r in kept}))
        for ordinal, other, has_key in con.execute(_LEGS_SQL, (ordinals, account)):
            legs.setdefault(ordinal, set()).add(_text(other))
            if has_key:
                keyed.add(ordinal)
    out: list[MatchRow] = []
    for tid, digest, day, payee, narration, amount, pmeta, tmeta, ordinal in kept:
        out.append(
            MatchRow(
                _text(tid),
                _text(digest),
                _text(day),
                _opt_untrusted(payee),
                UntrustedText(_opt_text(narration) or ""),
                _text(amount),
                _opt_text(pmeta),
                _opt_text(tmeta),
                ordinal in keyed,
                frozenset(legs.get(ordinal, ())),
            )
        )
    return out


@dataclass(frozen=True, slots=True)
class CheckFacts:
    """What `reconcile.propose_check` checks a new balance check against, read on one connection to one generation
    (S2000; A-accounts AC4):
    - `allowed`: every commodity an `open` of the account or of an account under it names;
    - `posted`: every commodity the account or an account under it has a posting in (conventions §1's "holds");
    - `is_currency`: the mirror's mark for each of those and of the checked commodities it has a row for;
    - `operating`: the ledger's operating currencies (the security rule, `app.domain.securities`);
    - `precision`: `commodities.display_precision` of each checked commodity (None: no number written in it), the
      first step of a check's scale (`app.domain.check_scale`);
    - `existing`: the checked commodities the account itself (not one under it) already has a `balance` of on the
      check's date (`m_balance_assertions`, passed or not), in the order asked (S2000 round 1, Q1: advice)."""

    allowed: tuple[str, ...]
    posted: tuple[str, ...]
    is_currency: dict[str, bool]
    operating: tuple[str, ...]
    precision: dict[str, int | None]
    existing: tuple[str, ...]
    children: bool
    """Whether a sub-account a pad of `account` on the day before `date` could reach lies under it (S2000 round 4,
    owner 2026-12-16: "No Pad on a parent (Recommended)"; round 5, owner 2026-12-17: "Count only open ones
    (Recommended)"): see `_pad_reaches_a_sub_account`."""


def _pad_reaches_a_sub_account(con: sqlite3.Connection, account: str, date: str) -> bool:
    """Whether a sub-account lies under `account` that a pad of it, dated the day before the check's `date`, can
    reach. Beancount's `ops.pad` walks the padded account's whole subtree and fills the next failing check of any
    account in it, so a sub-account counts:
    - when it has an `open` and is not closed before the check's date (a `close` sorts after a `balance` of its day,
      so a sub-account closed on the pad's day or earlier can have no valid check after the pad); one opened later
      counts too, since the pad stays active and reaches its later checks (the finance red team's PR3);
    - when it is closed by then but still has a check dated on or after the check's date (a ledger already in error,
      which the pad still fills);
    - when it has postings or checks but no `open` at all (verifier V5-1: Beancount still books the pad's fill there).
    A sub-account closed by the pad's day with no later check does not count (the finance red team's RF4-2: a bank's
    retired sub-account no longer blocks Pad on its parent)."""
    later = "SELECT 1 FROM m_balance_assertions b WHERE b.account = a.name AND b.date >= ?"
    sql = (
        f"SELECT 1 FROM m_accounts a WHERE a.name <> ? AND {_under('a.name')}"  # noqa: S608 (fixed fragments, every value bound)
        f" AND (a.close_date IS NULL OR a.close_date >= ? OR EXISTS ({later}))"
        f" UNION ALL SELECT 1 FROM m_postings p WHERE p.account <> ? AND {_under('p.account')}"
        " AND p.account NOT IN (SELECT name FROM m_accounts)"
        f" UNION ALL SELECT 1 FROM m_balance_assertions c WHERE c.account <> ? AND {_under('c.account')}"
        " AND c.account NOT IN (SELECT name FROM m_accounts) LIMIT 1"
    )
    return bool(_run(con, sql, (*(account,) * 4, date, date, *(account,) * 4, *(account,) * 4)))


def commodities_page(
    con: sqlite3.Connection, after: tuple[str, int] | None, limit: int
) -> tuple[tuple[tuple[str, int], ...], bool]:
    """Up to `limit` commodities of the mirror's `commodities` table (one row per code: declared, or used as a
    posting's units, cost or price currency, in a `price` directive or a `balance` check; `surface.toml`) by code, as
    SQLite's BINARY collation orders text (byte for byte: no case folding), then the row, after `after` (a code and
    its row); each `(code, row)`, and whether more follow (S1055, `commodities.list`). A code is Beancount's currency
    grammar's, at most 24 characters, so a cursor that carries it stays bounded."""
    require_table(con, "m_commodities")
    sql = "SELECT code, rowid FROM m_commodities"
    params: list[object] = []
    if after is not None:
        sql += " WHERE (code, rowid) > (?, ?)"
        params.extend(after)
    rows = _run(con, f"{sql} ORDER BY code, rowid LIMIT ?", [*params, limit + 1])
    return tuple((_text(c), _int(r)) for c, r in rows[:limit]), len(rows) > limit


def currency_marks(con: sqlite3.Connection, codes: Sequence[str]) -> dict[str, bool]:
    """The mirror's `is_currency` mark of each of `codes` it has a row for (ADR-0025; S2000 round 2: the commodities a
    pad fills, read on the generation the propose pinned)."""
    require_table(con, "m_commodities")
    return _is_currency(con, tuple(dict.fromkeys(codes)))


def check_facts(con: sqlite3.Connection, account: str, codes: Sequence[str], date: str) -> CheckFacts:
    """`CheckFacts` of a check of `codes` on `account` dated `date` (the module's subtree test, `_under`: the account
    itself and every name below it). Its cost: one scan of the opens, one of the postings, one of the account's
    checks on that date, and one of the opens, postings and checks for a sub-account a pad could reach
    (`_pad_reaches_a_sub_account`)."""
    for table in ("m_accounts", "m_postings", "m_commodities", "m_balance_assertions"):
        require_table(con, table)
    allowed: list[str] = []
    opens = f"SELECT name, currencies_json FROM m_accounts WHERE {_under('name')}"  # noqa: S608 (fixed fragments, every value bound)
    for _, value in _run(con, opens, (account, account, account)):
        allowed += _currencies(value) or ()
    children = _pad_reaches_a_sub_account(con, account, date)
    allowed_codes = tuple(dict.fromkeys(allowed))
    posted = _posted(con, account)
    marks = _is_currency(con, tuple(dict.fromkeys([*allowed_codes, *posted, *codes])))
    same_day = "SELECT amount_currency FROM m_balance_assertions WHERE account = ? AND date = ?"
    checked = {_text(c) for (c,) in _run(con, same_day, (account, date))}
    existing = tuple(c for c in dict.fromkeys(codes) if c in checked)
    operating = _operating_currencies(con)
    return CheckFacts(allowed_codes, posted, marks, operating, _precisions(con, codes), existing, children)


# -- Add balance check's read (reconcile.check_draft, S2009) -----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PreviousCheck:
    """The newest `balance` of the account itself in one commodity dated before a new check's date: its date, amount
    as written, Beancount's verdict and difference (ledger minus check; None when the mirror holds none), and the
    account its padding came from (None: not padded)."""

    date: str
    amount: str
    passed: bool
    off_by: str | None
    pad_source: UntrustedText | None


@dataclass(frozen=True, slots=True)
class DraftRows:
    """What `reconcile.check_draft` reads for a check of `account` at the end of a day, on one connection to one
    generation (S2009; A-accounts §2 "Add balance check…", MR3-4, MR3-6):
    - `declared`: the commodities the account's own `open` names (none: any, or no `open`);
    - `opens`: the date of the account's own `open` (None: no `open`);
    - `held`: each commodity the account or an account under it holds at the end of the day (TS32's running sums
      after the last posting dated on or before it: `accounts.balances`' `units`, pending counted; a zero kept), with
      that figure;
    - `previous`: per commodity, the account's newest check dated before the new check's date;
    - `pending`: every posting of a pending (`!`) transaction dated on or before the day on the account or under it."""

    declared: tuple[str, ...]
    opens: str | None
    held: tuple[tuple[str, str], ...]
    previous: dict[str, PreviousCheck]
    pending: tuple[PendingPosting, ...]


_END_CUT: Final = (
    "SELECT MAX(CASE WHEN date <= ? THEN posting_id END), MIN(CASE WHEN date > ? THEN posting_id END)"
    " FROM m_running_balances"
)
_PREVIOUS: Final = (
    "SELECT amount_currency, date, amount_number, passed, diff_number, pad_source_account FROM m_balance_assertions"
    " WHERE account = ? AND date < ? ORDER BY date, id"
)


def draft_rows(con: sqlite3.Connection, account: str, day_end: str, check_date: str) -> DraftRows:
    """`DraftRows` of a check of `account` stating the end of `day_end`, dated `check_date` (the module's subtree test,
    `_under`). The day's cut is found as `balance_page` finds its end cut, in one scan that also checks the date order
    it relies on (a mirror out of order is `NotAMirrorError`, never a figure cut at the wrong posting); then one step of
    the running sums' index per commodity, one scan of the account's checks and one of the postings."""
    for table in ("m_accounts", "m_postings", "m_running_balances", "m_balance_assertions"):
        require_table(con, table)
    ((end_at, past_end),) = _run(con, _END_CUT, (day_end, day_end))
    cut = 0 if end_at is None else _int(end_at)
    if past_end is not None and _int(past_end) <= cut:
        msg = "the running balances are not in date order: no day cut can be read"
        raise NotAMirrorError(msg)
    opens = _run(con, "SELECT currencies_json, open_date FROM m_accounts WHERE name = ?", (account,))
    declared = tuple(dict.fromkeys(c for (value, _) in opens for c in _currencies(value) or ()))
    opened = min((_text(d) for (_, d) in opens if d is not None), default=None)
    held = tuple((h.commodity, h.end.units) for h in _held(con, account, cut, None))
    previous: dict[str, PreviousCheck] = {}
    for code, date, number, passed, diff, source in _run(con, _PREVIOUS, (account, check_date)):  # oldest first
        previous[_text(code)] = PreviousCheck(
            _text(date),
            _amount(number),
            _int(passed) == 1,
            None if diff is None else _amount(diff),
            _opt_untrusted(source),
        )
    sql = (
        "SELECT transaction_ordinal, transaction_date, transaction_payee, transaction_narration, currency, amount"  # noqa: S608 (fixed fragments, every value bound)
        f" FROM m_postings WHERE transaction_flag = '!' AND transaction_date <= ? AND {_under('account')}"
        " AND amount IS NOT NULL AND currency IS NOT NULL ORDER BY posting_id"
    )
    pending = tuple(
        PendingPosting(_int(o), _text(d), _opt_text(p), _opt_text(n), _text(c), _amount(a))
        for o, d, p, n, c, a in _run(con, sql, (day_end, account, account, account))
    )
    return DraftRows(declared, opened, held, previous, pending)


# -- the dashboards' `ledger` step (S2522, BC12a): kept apart from the reads above --------------------------------


@dataclass(frozen=True, slots=True)
class MeasuredAccounts:
    """The ledger's accounts as the dashboards' measures read them, all of one generation:

    - `parent`: each name (declared, a parent no `open` names, or only posted to) with its parent, None for a root;
    - `kinds`: each one's canonical kind; a name the mirror gives none is absent;
    - `closed`: the accounts with a `close`, at any date (as `accounts.balances`' "closed now");
    - `first`: the date of each account's own first posting in each commodity.

    A mirror whose postings are out of date order has none (`_day_cuts`): no day of it could be cut."""

    parent: Mapping[str, str | None]
    kinds: Mapping[str, str]
    closed: frozenset[str]
    first: Mapping[tuple[str, str], str]


@dataclass(frozen=True, slots=True)
class DatedAmount:
    """One posting a flow sums: its account, its date, its commodity and its amount as the ledger's decimal text; the
    ordinal of its transaction, and of the facts asked for (`Facts`) the payee (None also for an empty one), the tags,
    and for each key what the posting or its transaction says."""

    account: str
    date: str
    commodity: str
    amount: str
    transaction: int = 0
    payee: str | None = None
    tags: tuple[str, ...] = ()
    meta: tuple[MetaValue | None, ...] = ()


@dataclass(frozen=True, slots=True)
class MetaValue:
    """A metadata value as the mirror holds it (README "Metadata JSON"): `text` (Beancount's text, number, date,
    account, tag or currency, which the mirror does not tell apart), `yes_no` (`TRUE` or `FALSE`) or `other` (an amount,
    `10.50 USD`, or what a plugin set); `text` None is a key written with no value."""

    kind: Literal["text", "yes_no", "other"]
    text: str | None


type Named = tuple[str, ...]
"""The spellings one key is read under, the first before the others."""


@dataclass(frozen=True, slots=True)
class Facts:
    """The facts `dated_amounts` reads beside each amount."""

    payee: bool = False
    tags: bool = False
    keys: tuple[Named, ...] = ()


_FIRSTS: Final = (
    "SELECT account, currency, MAX(account_kind), MIN(transaction_date) FROM m_postings WHERE amount IS NOT NULL"
    " GROUP BY account, currency ORDER BY account, currency"
)
_DATED: Final = (
    " FROM m_postings p WHERE p.amount IS NOT NULL AND p.transaction_date >= ? AND p.transaction_date <= ?"
    " AND p.account IN (SELECT value FROM json_each(?)) AND "
)
FEW_DAYS: Final = 12
"""The most days `held_over` reads by the index: a year of months; more cost more than the one pass."""
LOOK_EVERY: Final = 10_000
_HELD_ROWS: Final = (
    "SELECT account, commodity, posting_id, units, cleared_units FROM m_running_balances NOT INDEXED"
    " WHERE posting_id > ? AND posting_id <= ? AND account IN (SELECT value FROM json_each(?)) ORDER BY rowid"
)
"""The rows as the build wrote them, in the load's order (README "Running balances"), so nothing is sorted; `held_over`
checks that order as it reads."""


def measured_accounts(con: sqlite3.Connection) -> MeasuredAccounts:
    """The ledger's `MeasuredAccounts`. A posting without units (Beancount leaves none only on an error) is no
    posting here, as in `posting_amounts`."""
    for table in ("m_postings", "m_accounts", "m_account_parents", "m_running_balances"):
        require_table(con, table)
    kinds: dict[str, str | None] = {}
    first: dict[tuple[str, str], str] = {}
    for account, commodity, kind, date in _run(con, _FIRSTS, ()):
        kinds[_text(account)] = _opt_text(kind)
        first[_text(account), _text(commodity)] = _text(date)
    kinds |= {_text(n): _opt_text(k) for n, k in _run(con, f"SELECT name, account_kind FROM {_NAMES}", ())}  # noqa: S608 (fixed fragments)
    names = sorted(kinds.keys() | _holding_accounts(con))
    _day_cuts(con)
    return MeasuredAccounts(
        parent=_parents(con, names),
        kinds={name: kind for name, kind in kinds.items() if kind is not None},
        closed=frozenset(_text(n) for n, _ in _run(con, _CLOSED, ())),
        first=first,
    )


def dated_amounts(
    con: sqlite3.Connection,
    accounts: Sequence[str],
    start: str,
    end: str,
    only: TxnFilter | None = None,
    facts: Facts | None = None,
    look: Callable[[], None] | None = None,
) -> tuple[DatedAmount, ...]:
    """Every posting of exactly `accounts` dated from `start` to `end`, both included, whose transaction meets `only`
    (the Transactions page's filters, by the one `_selection`), in the load's order, with `facts`. `look`, which may
    raise to end it, is called every `LOOK_EVERY` rows once they are fetched."""
    require_table(con, "m_postings")
    params: list[object] = [start, end, json.dumps(list(accounts), ensure_ascii=False)]
    where = _selection(only or TxnFilter(), params)
    facts = facts or Facts()
    columns = "p.account, p.transaction_date, p.currency, p.amount, p.transaction_ordinal"
    columns += ", p.transaction_payee" if facts.payee else ", NULL"
    columns += ", p.transaction_tags" if facts.tags else ", NULL"
    sought = [f'"{one}"' for spellings in facts.keys for one in spellings]
    for column in ("p.posting_metadata_json", "p.transaction_metadata_json"):  # only the few that hold a key asked for
        held = " OR ".join(f"instr({column}, ?)" for _ in sought)
        columns += f", CASE WHEN {held} THEN {column} END" if sought else ", NULL"
    sql = f"SELECT {columns}{_DATED}{where} ORDER BY p.posting_id"
    out: list[DatedAmount] = []
    for n, row in enumerate(_run(con, sql, (*sought, *sought, *params)), start=1):
        if look is not None and n % LOOK_EVERY == 0:
            look()
        account, date, commodity, amount, transaction, payee, tags, posting, whole = row
        out.append(
            DatedAmount(
                _text(account),
                _text(date),
                _text(commodity),
                _amount(amount),
                _int(transaction),
                _opt_text(payee) or None,
                () if tags in (None, "[]") else tuple(_tags(tags)),
                _said((posting, whole), facts.keys),
            )
        )
    return tuple(out)


def _json(value: object) -> object:
    try:
        return json.loads(_text(value), parse_float=str)
    except ValueError as e:
        raise _bad(value) from e


def _tags(value: object) -> list[str]:
    found = _json(value)
    if not isinstance(found, list):
        raise _bad(value)
    return [_text(one) for one in cast("list[object]", found)]


def _said(places: Sequence[object], keys: Sequence[Named]) -> tuple[MetaValue | None, ...]:
    """What the first of `places` (metadata JSON, or None) that has each of `keys` says of it; None when none has."""
    if not keys or all(one is None for one in places):
        return (None,) * len(keys)
    held = [_meta_of(one) for one in places if one is not None]
    return tuple(next((v for one in held if (v := _value_of(one, spellings)) is not None), None) for spellings in keys)


def _meta_of(text: object) -> dict[str, object]:
    found = _json(text)
    if not isinstance(found, dict):
        raise _bad(text)
    return cast("dict[str, object]", found)


def _value_of(meta: Mapping[str, object], spellings: Named) -> MetaValue | None:
    """The value under the first spelling that has one; a key there with none is a `MetaValue` of no text."""
    there = [meta[one] for one in spellings if one in meta]
    if not there:
        return None
    match next((one for one in there if one is not None), None):
        case None:
            return MetaValue("text", None)
        case str() as text:
            return MetaValue("text", text)
        case bool() as said:
            return MetaValue("yes_no", "TRUE" if said else "FALSE")
        case [str() as number, str() as commodity]:  # an amount
            return MetaValue("other", f"{number} {commodity}")
        case other:
            return MetaValue("other", json.dumps(other, ensure_ascii=False))


def open_meta(con: sqlite3.Connection, keys: Sequence[Named]) -> tuple[Mapping[str, MetaValue], ...]:
    """For each of `keys`, what each account's own `open` says of it, by the account; one that has none is absent."""
    require_table(con, "m_accounts")
    out: list[dict[str, MetaValue]] = [{} for _ in keys]
    for name, meta in _run(con, "SELECT name, metadata_json FROM m_accounts WHERE metadata_json IS NOT NULL", ()):
        for found, one in zip(out, _said((meta,), keys), strict=True):
            if one is not None:
                found[_text(name)] = one
    return tuple(out)


def dated_counts(
    con: sqlite3.Connection, accounts: Sequence[str], start: str, end: str, only: TxnFilter | None = None
) -> tuple[int, int]:
    """How many postings `dated_amounts` gives, and of how many transactions."""
    require_table(con, "m_postings")
    params: list[object] = [start, end, json.dumps(list(accounts), ensure_ascii=False)]
    where = _selection(only or TxnFilter(), params)
    sql = f"SELECT COUNT(*), COUNT(DISTINCT p.transaction_ordinal){_DATED}{where}"
    ((postings, transactions),) = _run(con, sql, params)
    return _int(postings), _int(transactions)


def held_over(
    con: sqlite3.Connection,
    accounts: Sequence[str],
    days: Sequence[str],
    each: Callable[[Mapping[tuple[str, str], HeldAt]], bool],
    look: Callable[[], None],
) -> None:
    """Gives `each`, for each of `days` (in order, none twice), the running sums of `accounts` at its end, by account
    and commodity; one that did not change since the day before may be left out. It stops once `each` answers False.
    Up to `FEW_DAYS` days are read by the index, a few steps an account and day; more in one pass over the table, a
    row at a time: only the last sums of one day are held, and `look`, which may raise to end it, is called every
    `LOOK_EVERY` rows."""
    require_table(con, "m_running_balances")
    dates, lasts = _day_cuts(con)
    cuts = [_last_by(dates, lasts, day, inclusive=True) for day in days]
    for cut in cuts if len(cuts) <= FEW_DAYS else cuts[:1]:
        if not each({(name, one.commodity): one for name in accounts for one in _held(con, name, cut, None)}):
            return
    if len(cuts) <= FEW_DAYS:
        return
    changed: dict[tuple[str, str], tuple[object, ...]] = {}
    before, at = cuts[0], 1
    names = json.dumps(list(accounts), ensure_ascii=False)
    for n, (account, commodity, *sums) in enumerate(con.execute(_HELD_ROWS, (cuts[0], cuts[-1], names)), start=1):
        if n % LOOK_EVERY == 0:
            look()
        posting_id = _int(sums[0])
        if posting_id < before:
            msg = "the running balances are not in the load's order: no day of them can be cut"
            raise NotAMirrorError(msg)
        before = posting_id
        while posting_id > cuts[at]:
            if not each(_last_sums(changed)):
                return
            changed.clear()
            at += 1
        changed[account, commodity] = tuple(sums)
    for _ in cuts[at:]:
        if not each(_last_sums(changed)):
            return
        changed.clear()


def _last_sums(changed: Mapping[tuple[str, str], tuple[object, ...]]) -> dict[tuple[str, str], HeldAt]:
    out: dict[tuple[str, str], HeldAt] = {}
    for (account, commodity), (posting_id, units, cleared) in changed.items():
        for text in (units, cleared):  # as `_sums_at`
            if _AMOUNT.fullmatch(_text(text)) is None:
                raise _bad(text)
        sums = Sums(_int(posting_id), _text(units), _text(cleared))
        out[_text(account), _text(commodity)] = HeldAt(_text(commodity), sums, None)
    return out


# ---- a balance check's edit and delete (S2006, A-accounts AC4b) ---------------------------------------------------

_PAD_AT: Final = (
    " JOIN m_pad_directives d ON p.account = d.account"
    " AND json_extract(p.transaction_metadata_json, '$.filename') = json_extract(d.metadata_json, '$.filename')"
    " AND json_extract(p.transaction_metadata_json, '$.lineno') = json_extract(d.metadata_json, '$.lineno')"
)
"""Beancount's padding posting on the pad's own account, joined to its `pad` by place: the padding transaction carries
the pad's metadata (`beancount.ops.pad`; mirror README "Pad pairing"), its posting the check's. A pad or check without a
location is never paired (`=`, never `IS`)."""
_CHECK_AT: Final = (
    "json_extract(p.posting_metadata_json, '$.filename') = json_extract(b.metadata_json, '$.filename')"
    " AND json_extract(p.posting_metadata_json, '$.lineno') = json_extract(b.metadata_json, '$.lineno')"
)


@dataclass(frozen=True, slots=True)
class PadOf:
    """A `pad` as the generation holds it: its key digest (None: no file holds it), date, account and source."""

    key_digest: str | None
    date: str
    account: str
    source: str


@dataclass(frozen=True, slots=True)
class CheckTarget:
    """A balance check found by its reference (S2006): its date, amount as written (the mirror's plain notation) and
    commodity, the guard's tuple with its account ([T15]); and the pads Beancount paired with it by place (`pads`:
    the pad whose padding transaction stands at the check's place, so at most one in a ledger Beancount loads)."""

    date: str
    amount: str
    commodity: str
    pads: tuple[PadOf, ...]


type PaddingEntry = tuple[str, str, str, str, str, str, str]
"""One of Beancount's padding entries as the generation holds it: the pad's date, account and source, the amount and
commodity it adds to the pad's account, and the check's account and date (the engine's `pads.Fill`'s fields)."""


def check_targets(con: sqlite3.Connection, account: str, date: str, digest: str) -> tuple[CheckTarget, ...]:
    """The balance checks of `account` dated `date` whose key digest is `digest` (two: the same text written twice),
    each with the pads Beancount paired with it by place (`_PAD_AT`, `_CHECK_AT`)."""
    for table in ("m_balance_assertions", "m_postings", "m_pad_directives"):
        require_table(con, table)
    rows = _run(
        con,
        "SELECT rowid, amount_number, amount_currency FROM m_balance_assertions"
        " WHERE account = ? AND date = ? AND key_digest = ? ORDER BY rowid",
        (account, date, digest),
    )
    paired = (
        "SELECT d.key_digest, d.date, d.account, d.source_account FROM m_balance_assertions b"  # noqa: S608 (fixed fragments)
        f" JOIN m_postings p ON p.transaction_flag = 'P' AND p.currency = b.amount_currency AND {_CHECK_AT}"
        f"{_PAD_AT} WHERE b.rowid = ? ORDER BY d.rowid"
    )
    out: list[CheckTarget] = []
    for row_id, amount, commodity in rows:
        pads = tuple(
            PadOf(_opt_text(k), _text(d), _text(a), _text(s)) for k, d, a, s in _run(con, paired, (_int(row_id),))
        )
        out.append(CheckTarget(date, _text(amount), _text(commodity), pads))
    return tuple(out)


def padding_of(con: sqlite3.Connection, account: str) -> frozenset[PaddingEntry]:
    """Every padding entry of a pad on `account` or an account above it in this generation, Beancount's result before
    a change (S2006's M4: the engine reports the plan's padding of the same pads, `pads.plan_fills`' watched
    accounts); "above" is `_under` turned round: the account is the pad's account or below it."""
    for table in ("m_balance_assertions", "m_postings", "m_pad_directives"):
        require_table(con, table)
    sql = (
        "SELECT d.date, d.account, d.source_account, p.amount, p.currency, b.account, b.date"  # noqa: S608 (fixed fragments, values bound)
        f" FROM m_postings p{_PAD_AT}"
        f" JOIN m_balance_assertions b ON b.amount_currency = p.currency AND {_CHECK_AT}"
        f" WHERE p.transaction_flag = 'P' AND {_under('?', 'd.account')}"
    )
    rows = _run(con, sql, (account, account))
    return frozenset(
        (_text(a), _text(b), _text(c), _text(n), _text(cur), _text(ca), _text(cd)) for a, b, c, n, cur, ca, cd in rows
    )


def pad_count(con: sqlite3.Connection, account: str, date: str, source: str) -> int:
    """How many `pad` directives of `account` the generation holds with this date and source, used or not, a plugin's
    included: a padding entry names its pad by these three alone (S2006 fix round 2), so two cannot be told apart."""
    require_table(con, "m_pad_directives")
    [(count,)] = _run(
        con,
        "SELECT COUNT(*) FROM m_pad_directives WHERE account = ? AND date = ? AND source_account = ?",
        (account, date, source),
    )
    return _int(count)


# -- Investments' holdings (S3001; I-investments D2, B.2's `investments.holdings` and `investments.get`, B.3) ----------


@dataclass(frozen=True, slots=True)
class AssetsAccount:
    """One declared Assets account as `investments.holdings` reads it: its kept `open` (date, currencies, None: any;
    booking, None: the ledger's default; metadata as written), its `close` date (None: open), and every commodity it
    has a posting in itself, on any date (`held`, sorted)."""

    name: str
    open_date: dt.date
    close_date: dt.date | None
    currencies: tuple[str, ...] | None
    booking: str | None
    meta: tuple[MetaEntry, ...]
    held: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CommodityFacts:
    """One `m_commodities` row: the mirror's `is_currency` mark and the commodity's metadata as written (its `name`
    among them)."""

    code: str
    is_currency: bool
    meta: tuple[MetaEntry, ...]


@dataclass(frozen=True, slots=True)
class HoldingsFacts:
    """What decides which accounts are investments and how they group (one generation): every declared Assets
    account by name, every commodity row by code, the ledger's operating currencies, and each Assets name (every
    declared account and every parent `m_account_parents` holds) mapped to its direct parent (`_parents`; None: a
    root), so a name's place in the tree is the build's, never taken apart here (EP-23)."""

    accounts: tuple[AssetsAccount, ...]
    commodities: dict[str, CommodityFacts]
    operating: tuple[str, ...]
    parent: dict[str, str | None]


_ASSETS_OPENS: Final = (
    "SELECT name, open_date, close_date, currencies_json, booking, metadata_json FROM m_accounts"
    " WHERE account_kind = 'Assets' ORDER BY name"
)
_ASSETS_HELD: Final = (
    "SELECT DISTINCT account, currency FROM m_postings WHERE account_kind = 'Assets' ORDER BY account, currency"
)
_COMMODITY_FACTS: Final = "SELECT code, is_currency, metadata_json FROM m_commodities ORDER BY code"
_ASSETS_PARENTS: Final = "SELECT name FROM m_account_parents WHERE account_kind = 'Assets' ORDER BY name"


def holdings_facts(con: sqlite3.Connection) -> HoldingsFacts:
    """S3001: `HoldingsFacts`, in four scans (the Assets `open`s, the distinct account and commodity of their
    postings, the commodity rows, the Assets parents), the operating-currency option and `_parents`. A row not of
    its column's kind is `NotAMirrorError`."""
    for table in ("m_accounts", "m_postings", "m_commodities", "m_ledger_options", "m_account_parents"):
        require_table(con, table)
    held: dict[str, list[str]] = {}
    for account, code in _run(con, _ASSETS_HELD, ()):
        held.setdefault(_text(account), []).append(_text(code))
    accounts = tuple(
        AssetsAccount(
            name=_text(name),
            open_date=_day(opened),
            close_date=None if closed is None else _day(closed),
            currencies=_currencies(currencies),
            booking=_opt_text(booking),
            meta=_meta_entries(con, meta),
            held=tuple(held.get(_text(name), ())),
        )
        for name, opened, closed, currencies, booking, meta in _run(con, _ASSETS_OPENS, ())
    )
    commodities: dict[str, CommodityFacts] = {}
    for code, mark, meta in _run(con, _COMMODITY_FACTS, ()):
        if _int(mark) not in (0, 1):
            raise _bad(mark)
        commodities[_text(code)] = CommodityFacts(_text(code), mark == 1, _meta_entries(con, meta))
    names = sorted({*(a.name for a in accounts), *(_text(n) for (n,) in _run(con, _ASSETS_PARENTS, ()))})
    return HoldingsFacts(accounts, commodities, _operating_currencies(con), _parents(con, names))


_UNIT_POSTINGS: Final = (
    "SELECT account, currency, amount, cost_amount, cost_currency, cost_date, cost_label FROM m_postings"
    " WHERE transaction_date <= ? AND account IN (SELECT value FROM json_each(?))"
    " AND (? IS NULL OR currency = ?) ORDER BY posting_id"
)


def unit_postings(
    con: sqlite3.Connection, day: dt.date, accounts: Sequence[str], commodity: str | None = None
) -> tuple[AtCost, ...]:
    """S3001 (I-investments D2; BL-3001): **every** posting of `accounts` (each compared exactly, never a subtree)
    whose transaction is dated on or before `day`, held at cost or not, in the load's order (`posting_id`), as
    `AtCost` rows: a posting with no cost has neither cost nor cost currency, so
    `app.domain.investments.lots.lots_of` keeps it as Beancount's position with no cost (a pad, a sale written without
    cost, a cash amount). `commodity` narrows them. Numbers in the mirror's plain notation and dates ISO days, or the
    file is `NotAMirrorError`."""
    require_table(con, "m_postings")
    names = json.dumps(list(dict.fromkeys(accounts)), ensure_ascii=False)
    c = commodity
    out: list[AtCost] = []
    for acct, code, units, cost, currency, acquired, label in _run(con, _UNIT_POSTINGS, (day.isoformat(), names, c, c)):
        out.append(
            AtCost(
                _text(acct),
                _text(code),
                _amount(units),
                None if cost is None else _amount(cost),
                _opt_text(currency),
                None if acquired is None else _day(acquired),
                _opt_text(label),
            )
        )
    return tuple(out)


@dataclass(frozen=True, slots=True)
class PriceRow:
    """One `price` line: its date, the commodity priced, the number and its currency."""

    date: dt.date
    commodity: str
    number: str
    currency: str


_LAST_PRICES: Final = (
    "SELECT date, base_currency, quote_number, quote_currency FROM m_prices"
    " WHERE base_currency = ? AND date <= ? ORDER BY date DESC, id DESC LIMIT ?"
)


def last_prices(con: sqlite3.Connection, commodity: str, day: dt.date, limit: int) -> tuple[PriceRow, ...]:
    """S3001 (`investments.get`'s "last prices", E4): the newest `limit` price lines of `commodity` dated on or
    before `day`, newest first (a later line of one day first), as written; no lookup, no inverse (the price lookup is
    B.2a's atom, BC11)."""
    require_table(con, "m_prices")
    return tuple(
        PriceRow(_day(d), _text(code), _amount(number), _text(currency))
        for d, code, number, currency in _run(con, _LAST_PRICES, (commodity, day.isoformat(), limit))
    )


# -- How accounts are kept (S3003; I-investments D3, B.2's `investments.layouts`, B.3's "The loaded plugins") ----------


@dataclass(frozen=True, slots=True)
class PluginLine:
    """One of the ledger's `plugin` lines: the module it names and its configuration (None: none written)."""

    name: str
    config: str | None


@dataclass(frozen=True, slots=True)
class LayoutRows:
    """What `investments.layouts` reads, of one generation: the facts of `holdings_facts`, the exchanges among
    the accounts' commodities asked (`exchanges`), and the ledger's plugin lines (`plugin_lines`)."""

    facts: HoldingsFacts
    exchanges: tuple[tuple[str, str, str], ...]
    plugins: tuple[PluginLine, ...]


_EXCHANGES: Final = (
    "SELECT transaction_ordinal, account, currency, substr(amount, 1, 1) = '-' FROM m_postings"
    " WHERE currency IS NOT NULL AND account IN (SELECT value FROM json_each(?)) ORDER BY transaction_ordinal"
)


def exchanges(con: sqlite3.Connection, asked: Sequence[tuple[str, str]]) -> tuple[tuple[str, str, str], ...]:
    """S3003: each (account, commodity out, commodity in) that one transaction, on any date, took out of an account and
    put into it, among the (account, commodity) pairs `asked`, where that posting is the first the account ever has of
    the commodity put in, in the load's order (one it had before says nothing new). Only the shape: whether it was a
    merger, a switch or a trade the ledger does not say. A transaction of n commodities out and m in gives the n + m - 1
    pairs that join them all, not each of the n times m."""
    require_table(con, "m_postings")
    pairs = set(asked)
    rows = _run(con, _EXCHANGES, (json.dumps(sorted({account for account, _ in pairs}), ensure_ascii=False),))
    held: set[tuple[str, str]] = set()
    found: set[tuple[str, str, str]] = set()
    for _, postings in itertools.groupby(rows, key=lambda row: row[0]):
        taken: dict[str, set[str]] = {}
        put: dict[str, set[str]] = {}
        for _, account, code, negative in postings:
            pair = (_text(account), _text(code))
            if pair in pairs:
                (taken if negative == 1 else put).setdefault(pair[0], set()).add(pair[1])
        for account, into in put.items():
            new = {code for code in into if (account, code) not in held}
            if new and (out := taken.get(account)):
                first_out, first_in = min(out), min(new)
                found |= {(account, code, first_in) for code in out if code != first_in}
                found |= {(account, first_out, code) for code in new if code != first_out}
        held |= {(account, code) for side in (taken, put) for account, codes in side.items() for code in codes}
    return tuple(sorted(found))


_PLUGINS: Final = "SELECT value_json FROM m_ledger_options WHERE key = 'plugin'"


def plugin_lines(con: sqlite3.Connection) -> tuple[PluginLine, ...]:
    """S3003: the ledger's `plugin` lines in their order, as Beancount keeps them in its option `plugin` (the build
    writes `[["beancount.plugins.nounused", null]]`). They are the root file's, the only ones Beancount runs; one that
    could not be imported is here too, its failure a load error. Beancount always has the option, so no row, or a value
    of another form, is no mirror of the build's, never "no plugin"."""
    require_table(con, "m_ledger_options")
    rows = _run(con, _PLUGINS, ())
    try:
        ((text,),) = rows
        value: object = json.loads(_text(text), parse_float=Decimal)
    except ValueError:  # not one row, or not JSON (TODO(BL-0590): JSON nested too deeply raises RecursionError)
        value = None
    lines = [_plugin_line(line) for line in cast("list[object]", value)] if isinstance(value, list) else [None]
    if None in lines:
        msg = f"ledger_options' plugin is not a list of names and configurations ({len(rows)} rows)"
        raise NotAMirrorError(msg)
    return tuple(line for line in lines if line is not None)


def _plugin_line(value: object) -> PluginLine | None:
    match value:
        case [str(name), str() | None as config]:
            return PluginLine(name, config)
        case _:
            return None
