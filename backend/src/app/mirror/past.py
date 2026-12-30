"""The categorizer's read of the mirror (S1514; ADR-0016: no other package opens SQLite): the past transactions that
name one other side plainly, those that do not, and the declared accounts.

Only a transaction with a payee is read (a pad's has none). It is `TwoSided` with exactly two postings, each written by
the user (it has a `source_posting_index`), each with an amount and an account kind, neither with a cost or a price. Any
other is `Unclear`: a split, a cost, a price, an amount or a kind missing, a posting at no written place. The last may
be a plugin's own, or the user's when a plugin dropped its place: the mirror cannot tell them apart, so both are given.

The postings of one transaction are told by the mirror's `transaction_ordinal`, never the id (S0234). One pass over the
postings in the load's order, one row at a time.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from itertools import groupby
from typing import Final, LiteralString, cast

from app.domain.accounts import KINDS, AccountKind
from app.domain.money import exact_sum
from app.domain.text import UntrustedText
from app.mirror.files import NotAMirrorError, require_table

__all__ = ["DeclaredAccount", "TwoSided", "Unclear", "WrittenLeg", "declared_accounts", "past_transactions"]

POSTINGS_SQL: Final[LiteralString] = (
    "SELECT transaction_ordinal, transaction_date, transaction_payee, account, account_kind, amount, currency,"
    " source_posting_index IS NOT NULL AND account_kind IS NOT NULL AND amount IS NOT NULL AND currency IS NOT NULL"
    " AND cost_amount IS NULL AND cost_written IS NULL AND price_amount IS NULL AND price_written IS NULL"
    " FROM m_postings WHERE transaction_payee IS NOT NULL ORDER BY posting_id"
)
ACCOUNTS_SQL: Final[LiteralString] = (
    "SELECT name, account_kind, open_date, close_date, currencies_json FROM m_accounts"
    " WHERE account_kind IS NOT NULL ORDER BY name"
)


@dataclass(frozen=True, slots=True)
class WrittenLeg:
    account: str
    kind: AccountKind
    amount: Decimal
    currency: str


@dataclass(frozen=True, slots=True)
class TwoSided:
    on: date
    payee: UntrustedText
    legs: tuple[WrittenLeg, WrittenLeg]


@dataclass(frozen=True, slots=True)
class Unclear:
    """A transaction with a payee that is not `TwoSided`: the kind and the amount (None: the mirror has none) of each
    posting whose account has a kind."""

    payee: UntrustedText
    legs: tuple[tuple[AccountKind, Decimal | None], ...]


@dataclass(frozen=True, slots=True)
class DeclaredAccount:
    """An account with an `open` and a kind; `currencies` is None when it allows any."""

    name: str
    kind: AccountKind
    opened: date
    closed: date | None
    currencies: frozenset[str] | None


def past_transactions(con: sqlite3.Connection) -> tuple[TwoSided | Unclear, ...]:
    require_table(con, "m_postings")
    out: list[TwoSided | Unclear] = []
    for _, group in groupby(con.execute(POSTINGS_SQL), key=lambda row: row[0]):
        rows = [tuple(row) for row in group]
        if len(rows) == 2 and all(row[7] == 1 for row in rows):
            first, second = rows
            legs = (_leg(first), _leg(second))
            out.append(TwoSided(_date(first[1]), UntrustedText(_text(first[2])), legs))
        else:
            moved: list[tuple[AccountKind, Decimal | None]] = [
                (_kind(r[4]), None if r[5] is None else _number(r[5])) for r in rows if r[4] is not None
            ]
            out.append(Unclear(UntrustedText(_text(rows[0][2])), tuple(moved)))
    return tuple(out)


def declared_accounts(con: sqlite3.Connection) -> tuple[DeclaredAccount, ...]:
    require_table(con, "m_accounts")
    return tuple(
        DeclaredAccount(
            _text(name), _kind(kind), _date(opened), None if closed is None else _date(closed), _currencies(codes)
        )
        for name, kind, opened, closed, codes in con.execute(ACCOUNTS_SQL)
    )


def _leg(row: tuple[object, ...]) -> WrittenLeg:
    return WrittenLeg(_text(row[3]), _kind(row[4]), _number(row[5]), _text(row[6]))


def _bad(value: object) -> NotAMirrorError:
    return NotAMirrorError(f"the categorizer's read found a value not of its column's kind ({type(value).__name__})")


def _text(value: object) -> str:
    if not isinstance(value, str):
        raise _bad(value)
    return value


def _kind(value: object) -> AccountKind:
    for kind in KINDS:
        if value == kind:
            return kind
    raise _bad(value)


def _date(value: object) -> date:
    try:
        return date.fromisoformat(_text(value))
    except ValueError as e:
        raise _bad(value) from e


def _number(value: object) -> Decimal:
    try:
        return exact_sum((_text(value),))
    except (InvalidOperation, ValueError) as e:  # no number, or NaN or an infinity
        raise _bad(value) from e


def _currencies(value: object) -> frozenset[str] | None:
    try:
        items: object = json.loads(_text(value), parse_float=Decimal)
    except ValueError as e:
        raise _bad(value) from e
    if not isinstance(items, list):
        raise _bad(items)
    return frozenset(_text(code) for code in cast("list[object]", items)) or None
