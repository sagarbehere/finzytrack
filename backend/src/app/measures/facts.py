"""What a transaction, its postings and its accounts say, as the `ledger` step groups and filters by it (B-core B.4
`where`, `accounts.meta`, `meta.<key>`; S2533, BC12e).

**The nearest place that has the key says its value** (`nearest`): the posting, then its transaction (Beancount's
`any_meta`), then the `open` of the posting's own account; never one of an account above it. A key written with no
value there says nothing, and no farther place is asked. An account's own fact is its `open`'s alone.

**A value is what the mirror holds** (`MetaValue`): a text (also a number, a date, an account, a tag or a currency: the
mirror writes each as its text), a yes or no, or something else as the ledger writes it (`10.50 USD`). The type comes
from the vocabulary for a key it knows (`app.domain.account_keys.read_as`, with every spelling of it), never from how
a value looks. Nothing is converted to meet a filter: a text never equals a yes, and a day compares only with a value
that is a day. In a column (`shown`) two values that read the same are one.
Pure.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Final, Literal

from app.domain.account_keys import read_as
from app.domain.dates import is_date
from app.domain.money import is_amount
from app.mirror.listing import MetaValue, Named

__all__ = [
    "BOUNDS",
    "Bound",
    "Fact",
    "FactType",
    "MetaIs",
    "Shown",
    "Where",
    "fact_of",
    "meets",
    "named",
    "nearest",
    "shown",
    "type_of",
]

type Fact = tuple[str, str] | None
"""What a row is of: a kind of value and its text, or nothing for a posting that does not say."""
type FactType = Literal["date", "account", "bool", "number", "percent", "text"]
type Shown = str | bool | Decimal | None
"""A fact as its column shows it."""
type Bound = Literal["after", "on_or_after", "before", "on_or_before"]
BOUNDS: Final[tuple[Bound, ...]] = ("after", "on_or_after", "before", "on_or_before")


@dataclass(frozen=True, slots=True)
class MetaIs:
    """The key's value is one of `values`, or a day within every one of `days` (None is the step's `as_of`)."""

    key: str
    values: tuple[str | bool, ...] = ()
    days: tuple[tuple[Bound, date | None], ...] = ()


@dataclass(frozen=True, slots=True)
class Where:
    """Which postings a flow counts: those that meet every part given. The texts mean what the Transactions page's
    filters of the same names do (`app.mirror.listing.TxnFilter`)."""

    payee_contains: str | None = None
    narration_contains: str | None = None
    tag: str | None = None
    link: str | None = None
    meta: tuple[MetaIs, ...] = field(default=())


def named(key: str) -> Named:
    """The spellings `key` is read under, the one asked first."""
    return read_as(key)[0]


def nearest(found: MetaValue | None, account: str, opens: Mapping[str, MetaValue]) -> MetaValue | None:
    """The value for a posting of `account`: `found`, what the posting or its transaction says, else its `open`'s."""
    return opens.get(account) if found is None else found


def fact_of(value: MetaValue | None) -> Fact:
    return None if value is None or value.text is None else (value.kind, value.text)


def meets(asked: MetaIs, value: MetaValue | None, as_of: date) -> bool:
    said = fact_of(value)
    if said is None:
        return False
    kind, text = said
    if not asked.days:
        ours = text == "TRUE" if kind == "yes_no" else text
        return any(type(one) is type(ours) and one == ours for one in asked.values)
    return kind == "text" and is_date(text) and all(_within(how, text, day or as_of) for how, day in asked.days)


def _within(how: Bound, text: str, day: date) -> bool:
    limit = day.isoformat()  # both written YYYY-MM-DD, so the texts compare as the days do
    match how:
        case "after":
            return text > limit
        case "on_or_after":
            return text >= limit
        case "before":
            return text < limit
        case "on_or_before":
            return text <= limit


def type_of(key: str, facts: Iterable[Fact]) -> FactType | None:
    """The type of the column of `key`, whose rows are of `facts`: the vocabulary's for a day, an account, a number or a
    percentage when every value is one; all yes or no, `bool`; else text. A key the vocabulary does not know, of which
    nothing is said, has none: nobody stated it."""
    known = read_as(key)[1]
    kinds: set[str] = set()
    days = numbers = True
    for fact in facts:
        if fact is not None:
            kinds.add(fact[0])
            days = days and is_date(fact[1])
            numbers = numbers and is_amount(fact[1])
    if kinds == {"yes_no"}:
        return "bool"
    if kinds <= {"text"}:
        match known:
            case "date" if days:
                return "date"
            case "number" | "percent" if numbers:
                return known
            case "account":
                return "account"
            case None if not kinds:
                return None
            case _:
                pass
    return "text"


def shown(kind: FactType | None, fact: Fact) -> Shown:
    """`fact` as a cell of a column of `kind`: two that read the same there are one. A number is its value, without the
    zeros at its end (`9.0` is 9)."""
    if fact is None:
        return None
    text = fact[1]
    match kind:
        case "bool":
            return text == "TRUE"
        case "number" | "percent":
            number = Decimal(text.rstrip("0").rstrip(".") if "." in text else text)  # exact: plain digits, read as text
            return abs(number) if number == 0 else number
        case _:
            return text
