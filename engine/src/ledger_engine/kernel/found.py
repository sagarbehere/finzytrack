"""The published generation's `postings` rows read back as the transactions a reference names (moved unchanged from
`ledger/core/targets.py` in S1018, BL-1033): `Ref`, `Found` and `found_of_rows`, which the TransactionId resolver
(`ledger.core.targets.resolve`) holds to the written entry. Pure. The mirror's store runs the query
(`mirror.store.SqliteStore.referenced`). BL-1034 makes this and `booked` one decoder.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, cast

from ledger_engine.kernel import values
from ledger_engine.ledger import beancount_port as port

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
"""The `postings` columns `found_of_rows` reads, in its order: the transaction's (one row per posting), then the
posting's own as booked, with its written place among the transaction's postings (S1010)."""


_HEAD_COLUMNS: Final = 6  # the shown transaction fields after the first five columns


_POSTING_COLUMNS: Final = 4


@dataclass(frozen=True, slots=True)
class Ref:
    """A reference to a ledger transaction as the mirror shows it: its TransactionId and content hash (a `Target` of
    A-transactions B.2.2; conventions: never one of them alone)."""

    id: str
    content_hash: str


@dataclass(frozen=True, slots=True)
class ShownPosting:
    """One booked posting as the mirror's row shows it (S1010): its written place among the transaction's postings
    (`source_posting_index`; None: no written posting stands at it, as a plugin's added leg), its account, its units'
    number (None: booking left none) and commodity."""

    index: int | None
    account: str
    amount: Decimal | None
    currency: str | None


@dataclass(frozen=True, slots=True)
class Shown:
    """A transaction's own fields as the mirror's rows show them (`mirror.core.rows.posting_rows`): the date's ISO
    text, the flag, the payee, the narration (`""` for none), the tags and links, and the metadata as
    `values.meta_json` writes it
    (read back from JSON; location keys included); with its booked postings, in the load's order, when read from rows
    (`found_of_rows`; empty for a written entry's `Shown.of`)."""

    date: str
    flag: str | None
    payee: str | None
    narration: str
    tags: frozenset[str]
    links: frozenset[str]
    meta: Mapping[str, object]
    postings: tuple[ShownPosting, ...] = ()

    @classmethod
    def of(cls, e: port.Transaction) -> Shown:
        """The written entry `e` shown as the rows show a loaded one (the mirror's own functions)."""
        meta = values.meta_json(e.meta)
        return cls(
            e.date.isoformat(),
            e.flag,
            e.payee,
            e.narration or "",
            frozenset(e.tags or ()),
            frozenset(e.links or ()),
            {} if meta is None else cast("dict[str, object]", json.loads(meta, parse_float=Decimal)),
        )

    def head(self) -> tuple[str, str | None, str | None, str]:
        """The fields a plugin's occurrence or rewrite differs in (the module's rules)."""
        return self.date, self.flag, self.payee, self.narration


@dataclass(frozen=True, slots=True)
class Found:
    """One loaded transaction a reference names, or one standing at the written place such a transaction names
    (`found_of_rows`): its place in the load (`ordinal`), the key digest of the written transaction at its place
    (None: none, or two), that place (`filename`, `lineno`; None: unreadable), and its own fields as shown (None:
    unreadable)."""

    ordinal: int
    key_digest: str | None
    place: tuple[str, int] | None
    shown: Shown | None


type Lookup = Callable[[Collection[Ref]], Mapping[Ref, tuple[Found, ...]] | None]
"""The published generation's transactions for each reference, with every other one at the written places they name
(`found_of_rows`; absent: none); None when its rows cannot be read."""


def _place(meta_json: object) -> tuple[str, int] | None:
    if not isinstance(meta_json, str):
        return None
    try:
        meta = json.loads(meta_json, parse_float=Decimal)
    except ValueError:
        return None
    if not isinstance(meta, dict):
        return None
    m = cast("dict[str, object]", meta)
    filename, lineno = m.get("filename"), m.get("lineno")
    if not isinstance(filename, str) or type(lineno) is not int:
        return None
    return filename, lineno


def _names(value: object) -> frozenset[str] | None:
    if not isinstance(value, str):
        return None
    try:
        items = json.loads(value, parse_float=Decimal)
    except ValueError:
        return None
    if not isinstance(items, list) or not all(isinstance(i, str) for i in cast("list[object]", items)):
        return None
    return frozenset(cast("list[str]", items))


def _shown(
    meta_json: object, date: object, flag: object, payee: object, narration: object, tags: object, links: object
) -> Shown | None:
    meta: object = {}
    if meta_json is not None:
        if not isinstance(meta_json, str):
            return None
        try:
            meta = json.loads(meta_json, parse_float=Decimal)
        except ValueError:
            return None
    t, ln = _names(tags), _names(links)
    if (
        not isinstance(meta, dict)
        or not isinstance(date, str)
        or not (flag is None or isinstance(flag, str))
        or not (payee is None or isinstance(payee, str))
        or not isinstance(narration, str)
        or t is None
        or ln is None
    ):
        return None
    return Shown(date, flag, payee, narration, t, ln, cast("dict[str, object]", meta))


def _posting(account: object, amount: object, currency: object, index: object) -> ShownPosting | None:
    """A row's posting columns (`COLUMNS`' last four); None when they cannot be read."""
    if not isinstance(account, str) or not (currency is None or isinstance(currency, str)):
        return None
    if not (index is None or type(index) is int):
        return None
    if amount is None:
        return ShownPosting(index, account, None, currency)
    if not isinstance(amount, str):
        return None
    try:
        number = Decimal(amount)  # exact: the mirror's decimal text
    except ArithmeticError:
        return None
    if not number.is_finite():
        return None
    return ShownPosting(index, account, number, currency)


def found_of_rows(rows: Iterable[tuple[object, ...]], wanted: Collection[Ref]) -> dict[Ref, tuple[Found, ...]]:
    """The `postings` rows (`COLUMNS`) of the wanted references, one `Found` per transaction (by ordinal, its first
    row's fields, with every row's posting: `Shown.postings`), in the load's order; and with them every other loaded
    transaction that stands at a written place one of them names (the same key digest, not None, and the same place:
    a plugin's occurrence or copy of the entry; V2-1), which the resolver holds to the entry's head too. A row of
    another shape is skipped (it names no wanted reference); a transaction one of whose rows cannot be read shows
    None."""
    want = set(wanted)
    per: dict[int, tuple[Ref, Found, list[ShownPosting | None]]] = {}
    for row in rows:
        tid, chash, ordinal, digest, meta_json, *fields = row
        if not isinstance(tid, str) or not isinstance(chash, str) or type(ordinal) is not int:
            continue
        whole = len(fields) == _HEAD_COLUMNS + _POSTING_COLUMNS
        leg = _posting(*fields[_HEAD_COLUMNS:]) if whole else None
        held = per.get(ordinal)
        if held is not None:
            held[2].append(leg)
            continue
        shown = _shown(meta_json, *fields[:_HEAD_COLUMNS]) if whole else None
        found = Found(ordinal, digest if isinstance(digest, str) else None, _place(meta_json), shown)
        per[ordinal] = (Ref(tid, chash), found, [leg])
    every: list[tuple[Ref, Found]] = []
    for ref, found, legs in per.values():
        complete = found.shown is not None and all(leg is not None for leg in legs)
        shown = (
            dataclasses.replace(found.shown, postings=tuple(cast("list[ShownPosting]", legs)))
            if complete and found.shown is not None
            else None
        )
        every.append((ref, dataclasses.replace(found, shown=shown)))
    by_ref: dict[Ref, dict[int, Found]] = {}
    named: dict[tuple[str | None, tuple[str, int] | None], set[Ref]] = {}  # never a None in a key
    for ref, found in every:
        if ref not in want:
            continue
        by_ref.setdefault(ref, {}).setdefault(found.ordinal, found)
        if found.key_digest is not None and found.place is not None:
            named.setdefault((found.key_digest, found.place), set()).add(ref)
    for _, found in every:  # a None digest or place is never a key of `named`
        for named_by in named.get((found.key_digest, found.place), ()):
            by_ref[named_by].setdefault(found.ordinal, found)
    return {ref: tuple(f for _, f in sorted(seen.items())) for ref, seen in by_ref.items()}
