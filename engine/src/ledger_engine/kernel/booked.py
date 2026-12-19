"""The mirror's `postings` rows read back: the one decoder (S1019, BL-1034; broad review R-20, A-4). Pure.

A generation's `postings` table holds one row per booked posting, each with its transaction's columns. Three reads
take rows from it, and each takes its SQL text from here (the mirror's store runs them, `mirror.store.SqliteStore`):
the balances per account and commodity (`sums_sql`, `sums_of_rows`: the preview's `net_effect`, S0235), the booked
transactions of some key digests (`by_digests_sql`, `by_digest`: the preview's removed and changed entries, S0268) and
those of some references with every other at the places they name (`by_references_sql`, `referenced`: the TransactionId
resolver, S0330). The last two decode the same columns (`COLUMNS`) into one class, `BookedTxn`, with one validation
(`decode`); the preview (`ledger.core.effect`) and the resolver (`ledger.core.targets`) project from it.
`tests/architecture/test_kernel_homes.py` holds that only this module names a column only `postings` has.

**One validation, failing closed** (INV-22). Every value must be one the mirror's row builder can write
(`mirror.core.rows.posting_rows` over any load, a plugin's output included, into the table's nullable columns), else
the whole read fails (`Unreadable`, a `ValueError`; the store answers None), never one transaction of it and never a
row skipped. What a consumer needs beyond that is its own rule (the preview lists no entries for a NULL flag or a
date-time; the resolver refuses such a transaction as a plugin's):
- the ordinal an `int`; the TransactionId and the content hash text; the key digest text or NULL (a padding
  transaction, one no written entry stands at);
- the metadata NULL (an entry without any) or the text of a JSON object; its place is Beancount's own
  (`place.Place.of`: a text `filename` and an integer `lineno`), else none (a user's `lineno:` line, a plugin's);
- the date exactly as `date.isoformat()` or `datetime.isoformat()` writes it (a plugin may give a `datetime`,
  written `2024-01-05T00:00:00`), kept as text; the flag text or NULL (a plugin's transaction may have none); the
  payee text or NULL; the narration text; the tags and the links the text of a JSON list of text;
- each posting's account text, its amount NULL (booking left none) or the text of a finite decimal, its currency
  text or NULL, its `source_posting_index` NULL (no written posting stands at it) or an `int`;
- every row of one ordinal the same in every transaction column.

Before S1019 two decoders read these rows (S1018 moved them here unchanged): the preview's raised on some shapes and
took others as they came (any ordinal, metadata that was not a JSON object, an amount that was not a number, any
`filename` and `lineno` as the place); the resolver's skipped a row whose id, hash or ordinal it could not read and
marked a transaction "unreadable" for that reference only (rows of one transaction that disagreed: the first row's
taken). Where they disagreed on a value the mirror cannot write, the stricter rule holds; a value it can write (a NULL
flag, a date-time) decodes and each consumer keeps its former answer (`tests/kernel/test_booked_decoder.py` names each
case and the decoder that accepted it). Stated limit: a plugin's `NaN` amount (written `NaN`) fails the whole read
(a flag or payee a plugin makes a number is stored as text by the column's TEXT affinity, and decodes as that text).
"""

from __future__ import annotations

import datetime
import json
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Final, cast

from ledger_engine.kernel import values
from ledger_engine.kernel.place import Place

COLUMNS: Final = (
    "transaction_id",
    "transaction_content_hash",
    "transaction_ordinal",
    "transaction_key_digest",
    "transaction_metadata_json",
    "transaction_date",
    "transaction_flag",
    "transaction_payee",
    "transaction_narration",
    "transaction_tags",
    "transaction_links",
    "account",
    "amount",
    "currency",
    "source_posting_index",
)
"""The `postings` columns `decode` reads, in its order: the transaction's (one row per posting), then the posting's
own as booked, with its written place among the transaction's postings (S1010)."""

_TRANSACTION: Final = 11  # the transaction's columns, the first of `COLUMNS`


def sums_sql(table: str) -> str:
    """The `(account, currency, amount)` of every row (`sums_of_rows`)."""
    return f"SELECT account, currency, amount FROM {table}"  # noqa: S608 (the table's name from the schema)


def by_digests_sql(table: str) -> str:
    """`COLUMNS` of the rows whose key digest is one of a JSON array's (the one parameter), in posting order."""
    return (
        f"SELECT {', '.join(COLUMNS)} FROM {table} WHERE transaction_key_digest IN "  # noqa: S608
        "(SELECT value FROM json_each(?)) ORDER BY posting_id"
    )


def by_references_sql(table: str) -> str:
    """`COLUMNS` of the rows whose content hash is one of a JSON array's (the one parameter), and of the rows that
    share a key digest with those (V2-1: a plugin's occurrences of the entry), in one statement (one snapshot of the
    file), in posting order."""
    return (
        "WITH wanted AS (SELECT value FROM json_each(?)) "  # noqa: S608
        f"SELECT {', '.join(COLUMNS)} FROM {table} WHERE transaction_content_hash IN wanted "
        f"OR transaction_key_digest IN (SELECT transaction_key_digest FROM {table} "
        "WHERE transaction_content_hash IN wanted) ORDER BY posting_id"
    )


type Sums = dict[tuple[str, str], Decimal]


def add_to(into: Sums, account: str, currency: str, number: Decimal) -> None:
    """`into[(account, currency)] += number` in the exact context (raises one of `values.ROUNDING` rather than round,
    a cut of trailing zeros included: S1016)."""
    key = (account, currency)
    into[key] = values.EXACT.add(into.get(key, Decimal(0)), number)


def sums_of_rows(found: Iterable[tuple[object, object, object]]) -> Sums:
    """The baseline's sums from the mirror's `(account, currency, amount)` rows (`sums_sql`); a row without an amount
    counts nothing. A value that is not text raises `TypeError`, an amount that is not a number
    `decimal.InvalidOperation`."""
    out: Sums = {}
    for account, currency, amount in found:
        if amount is None:
            continue
        if not isinstance(account, str) or not isinstance(currency, str) or not isinstance(amount, str):
            msg = "a postings row that is not text"
            raise TypeError(msg)
        add_to(out, account, currency, values.EXACT.create_decimal(amount))  # exact: `amount` is text (checked above)
    return out


class Unreadable(ValueError):
    """A `postings` row of another shape than the mirror writes (the module's rules): the read gives none."""


@dataclass(frozen=True, slots=True)
class Ref:
    """A reference to a ledger transaction as the mirror shows it: its TransactionId and content hash (a `Target` of
    A-transactions B.2.2; conventions: never one of them alone)."""

    id: str
    content_hash: str


@dataclass(frozen=True, slots=True)
class BookedPosting:
    """One booked posting as its row shows it: its written place among the transaction's postings (`index`; None: no
    written posting stands at it, as a plugin's added leg), its account, its units' number (None: booking left none)
    and commodity."""

    index: int | None
    account: str
    amount: Decimal | None
    currency: str | None


@dataclass(frozen=True, slots=True)
class BookedTxn:
    """One loaded transaction as a generation's `postings` rows show it: its place in the load (`ordinal`), its
    TransactionId and content hash, the key digest of the written transaction at its place (None: none, or two),
    Beancount's own place from its metadata (None: none), its metadata (read back from JSON, location keys included;
    `{}` for none), its own fields (the date as the row's ISO text) and its booked postings in the load's order."""

    ordinal: int
    id: str
    content_hash: str
    key_digest: str | None
    place: Place | None
    meta: Mapping[str, object]
    date: str
    flag: str | None
    payee: str | None
    narration: str
    tags: tuple[str, ...]
    links: tuple[str, ...]
    postings: tuple[BookedPosting, ...]

    @property
    def ref(self) -> Ref:
        return Ref(self.id, self.content_hash)

    def head(self) -> tuple[str, str | None, str | None, str]:
        """The fields a plugin's occurrence or rewrite differs in (`ledger.core.targets`' rules)."""
        return self.date, self.flag, self.payee, self.narration


type Baseline = Mapping[str, Sequence[BookedTxn]]
"""The baseline's booked transactions by the digest of their parsed key (`by_digest`)."""

type Lookup = Callable[[Collection[Ref]], Mapping[Ref, tuple[BookedTxn, ...]] | None]
"""The published generation's transactions for each reference, with every other one at the written places they name
(`referenced`; absent: none); None when its rows cannot be read."""


def _bad(what: str) -> Unreadable:
    return Unreadable(f"a postings row with {what}")


def _text(value: object, what: str) -> str:
    if not isinstance(value, str):
        raise _bad(what)
    return value


def _optional_text(value: object, what: str) -> str | None:
    return None if value is None else _text(value, what)


def _integer(value: object, what: str) -> int:
    if type(value) is not int:
        raise _bad(what)
    return value


def _json(value: object, what: str) -> object:
    try:
        return json.loads(_text(value, what), parse_float=Decimal)
    except ValueError as e:  # not JSON (a `JSONDecodeError`)
        raise _bad(what) from e


def _meta(value: object) -> dict[str, object]:
    if value is None:
        return {}
    found = _json(value, "metadata that is not a JSON object")
    if not isinstance(found, dict):
        what = "metadata that is not a JSON object"
        raise _bad(what)
    return cast("dict[str, object]", found)


def _date(value: object) -> str:
    text = _text(value, "a date that is not text")
    for kind in (datetime.date, datetime.datetime):  # the row builder's `txn.date.isoformat()`, either type
        try:
            if kind.fromisoformat(text).isoformat() == text:
                return text
        except ValueError:
            continue
    what = "a date that is not one the mirror writes"
    raise _bad(what)


def _names(value: object, what: str) -> tuple[str, ...]:
    items = _json(value, what)
    if not isinstance(items, list) or not all(isinstance(x, str) for x in cast("list[object]", items)):
        raise _bad(what)
    return tuple(cast("list[str]", items))


def _amount(value: object) -> Decimal | None:
    if value is None:
        return None
    try:
        number = Decimal(_text(value, "an amount that is not text"))  # exact: the mirror's decimal text
    except InvalidOperation as e:
        what = "an amount that is not a number"
        raise _bad(what) from e
    if not number.is_finite():
        what = "an amount that is not a finite number"
        raise _bad(what)
    return number


def _posting(columns: Sequence[object]) -> BookedPosting:
    account, amount, currency, index = columns
    return BookedPosting(
        None if index is None else _integer(index, "a posting index that is not an integer"),
        _text(account, "an account that is not text"),
        _amount(amount),
        _optional_text(currency, "a currency that is not text"),
    )


def _transaction(columns: Sequence[object], postings: tuple[BookedPosting, ...]) -> BookedTxn:
    tid, chash, ordinal, digest, meta_json, day, flag, payee, narration, tags, links = columns
    meta = _meta(meta_json)
    return BookedTxn(
        _integer(ordinal, "an ordinal that is not an integer"),
        _text(tid, "an id that is not text"),
        _text(chash, "a content hash that is not text"),
        _optional_text(digest, "a key digest that is not text"),
        Place.of(meta),
        meta,
        _date(day),
        _optional_text(flag, "a flag that is not text"),
        _optional_text(payee, "a payee that is not text"),
        _text(narration, "a narration that is not text"),
        _names(tags, "tags that are not a list of text"),
        _names(links, "links that are not a list of text"),
        postings,
    )


def decode(rows: Iterable[Sequence[object]]) -> tuple[BookedTxn, ...]:
    """The rows (`COLUMNS`, in posting order) as booked transactions, one per ordinal, in the order of their first
    rows (the load's). Raises `Unreadable` for a value of another shape (the module's rules)."""
    groups: dict[object, tuple[tuple[object, ...], list[BookedPosting]]] = {}
    for row in rows:
        if len(row) != len(COLUMNS):
            what = f"{len(row)} columns, not {len(COLUMNS)}"
            raise _bad(what)
        head = tuple(row[:_TRANSACTION])
        ordinal = _integer(head[2], "an ordinal that is not an integer")
        held = groups.setdefault(ordinal, (head, []))
        if held[0] != head:
            what = "the transaction columns of one transaction's rows that disagree"
            raise _bad(what)
        held[1].append(_posting(row[_TRANSACTION:]))
    return tuple(_transaction(head, tuple(legs)) for head, legs in groups.values())


def by_digest(txns: Iterable[BookedTxn]) -> dict[str, tuple[BookedTxn, ...]]:
    """The transactions by their key digest (`Baseline`), in their order; one without a digest is in none."""
    out: dict[str, list[BookedTxn]] = {}
    for t in txns:
        if t.key_digest is not None:
            out.setdefault(t.key_digest, []).append(t)
    return {k: tuple(v) for k, v in out.items()}


def referenced(txns: Iterable[BookedTxn], wanted: Collection[Ref]) -> dict[Ref, tuple[BookedTxn, ...]]:
    """For each wanted reference that some transaction has, those transactions and every other that stands at a
    written place one of them names (the same key digest, not None, and the same place, not None: a plugin's
    occurrence or copy of the entry; V2-1), which the resolver holds to the entry's head too; each in the load's
    order (by ordinal)."""
    want = set(wanted)
    every = list(txns)
    by_ref: dict[Ref, dict[int, BookedTxn]] = {}
    named: dict[tuple[str, Place], set[Ref]] = {}
    for t in every:
        if t.ref not in want:
            continue
        by_ref.setdefault(t.ref, {}).setdefault(t.ordinal, t)
        if t.key_digest is not None and t.place is not None:
            named.setdefault((t.key_digest, t.place), set()).add(t.ref)
    for t in every:
        if t.key_digest is None or t.place is None:
            continue
        for named_by in named.get((t.key_digest, t.place), ()):
            by_ref[named_by].setdefault(t.ordinal, t)
    return {ref: tuple(t for _, t in sorted(seen.items())) for ref, seen in by_ref.items()}
