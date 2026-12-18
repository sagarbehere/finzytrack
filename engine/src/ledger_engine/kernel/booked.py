"""The baseline generation's `postings` rows read back as booked transactions (moved unchanged from
`ledger/core/effect.py` and `mirror/store.py` in S1018, BL-1033): the preview's `net_effect` sums
(`sums_of_rows`) and its removed and changed entries (`booked_of_rows`; S0235, S0268). Pure. The mirror's store
runs the query (`mirror.store.SqliteStore.sums`, `booked`), the ledger's `effect` compares. BL-1034 makes this and
`found` one decoder.
"""

from __future__ import annotations

import datetime
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, cast

from ledger_engine.kernel import values

BOOKED_COLUMNS: Final = (
    "transaction_ordinal",
    "transaction_key_digest",
    "transaction_metadata_json",
    "transaction_content_hash",
    "transaction_date",
    "transaction_flag",
    "transaction_payee",
    "transaction_narration",
    "transaction_tags",
    "transaction_links",
    "account",
    "amount",
    "currency",
)
"""The `postings` columns `booked_of_rows` reads, in its order."""


type Sums = dict[tuple[str, str], Decimal]


@dataclass(frozen=True, slots=True)
class Leg:
    """One posting of an added transaction: its account, and its units' number (`values.number`) and commodity, None
    when it has none."""

    account: str
    amount: str | None
    commodity: str | None


@dataclass(frozen=True, slots=True)
class Booked:
    """A loaded transaction as the baseline generation holds it (its `postings` rows): the `filename` and `lineno` its
    metadata names, its content hash and its fields as the mirror shows them."""

    filename: object
    lineno: object
    content_hash: str
    date: datetime.date
    flag: str
    payee: str | None
    narration: str
    tags: tuple[str, ...]
    links: tuple[str, ...]
    postings: tuple[Leg, ...]


type Baseline = Mapping[str, Sequence[Booked]]
"""The baseline's booked transactions by the digest of their parsed key (the mirror's `transaction_key_digest`)."""


def add_to(into: Sums, account: str, currency: str, number: Decimal) -> None:
    """`into[(account, currency)] += number` in the exact context (raises one of `values.ROUNDING` rather than round,
    a cut of trailing zeros included: S1016)."""
    key = (account, currency)
    into[key] = values.EXACT.add(into.get(key, Decimal(0)), number)


def sums_of_rows(found: Iterable[tuple[object, object, object]]) -> Sums:
    """The baseline's sums from the mirror's `(account, currency, amount)` rows; a row without an amount counts
    nothing. A value that is not text raises `TypeError`, an amount that is not a number `decimal.InvalidOperation`."""
    out: Sums = {}
    for account, currency, amount in found:
        if amount is None:
            continue
        if not isinstance(account, str) or not isinstance(currency, str) or not isinstance(amount, str):
            msg = "a postings row that is not text"
            raise TypeError(msg)
        add_to(out, account, currency, values.EXACT.create_decimal(amount))  # exact: `amount` is text (checked above)
    return out


def _text_list(value: object) -> tuple[str, ...]:
    items: object = json.loads(value, parse_float=Decimal) if isinstance(value, str) else None
    if not isinstance(items, list):
        msg = "a tags or links value that is not a list"
        raise TypeError(msg)
    texts = tuple(cast("list[object]", items))
    if not all(isinstance(x, str) for x in texts):
        msg = "a tags or links value that is not a list of text"
        raise TypeError(msg)
    return cast("tuple[str, ...]", texts)


def _place(meta: object) -> dict[str, object]:
    found: object = json.loads(meta, parse_float=Decimal) if isinstance(meta, str) else None
    return cast("dict[str, object]", found) if isinstance(found, dict) else {}


def booked_of_rows(found: Iterable[Sequence[object]]) -> dict[str, tuple[Booked, ...]]:
    """The baseline's booked transactions from the mirror's `postings` rows, in posting order: `(transaction_ordinal,
    transaction_key_digest, transaction_metadata_json, transaction_content_hash, transaction_date, transaction_flag,
    transaction_payee, transaction_narration, transaction_tags, transaction_links, account, amount, currency)`. A
    value of another shape raises `TypeError` or `ValueError` (the read then gives none)."""
    by_ordinal: dict[object, list[Sequence[object]]] = {}
    for row in found:
        by_ordinal.setdefault(row[0], []).append(row)
    out: dict[str, list[Booked]] = {}
    for group in by_ordinal.values():
        _, key, meta, content_hash, day, flag, payee, narration, tags, links = group[0][:10]
        if not all(isinstance(v, str) for v in (key, content_hash, day, flag, narration)) or not (
            payee is None or isinstance(payee, str)
        ):
            msg = "a postings row that is not text"
            raise TypeError(msg)
        place = _place(meta)
        legs: list[Leg] = []
        for row in group:
            if tuple(row[1:10]) != (key, meta, content_hash, day, flag, payee, narration, tags, links):
                msg = "the postings rows of one transaction disagree"
                raise ValueError(msg)
            account, amount, currency = row[10:13]
            if not isinstance(account, str) or not all(v is None or isinstance(v, str) for v in (amount, currency)):
                msg = "a posting that is not text"
                raise TypeError(msg)
            legs.append(Leg(account, cast("str | None", amount), cast("str | None", currency)))
        out.setdefault(str(key), []).append(
            Booked(
                place.get("filename"),
                place.get("lineno"),
                str(content_hash),
                datetime.date.fromisoformat(str(day)),
                str(flag),
                payee,
                str(narration),
                _text_list(tags),
                _text_list(links),
                tuple(legs),
            )
        )
    return {k: tuple(v) for k, v in out.items()}
