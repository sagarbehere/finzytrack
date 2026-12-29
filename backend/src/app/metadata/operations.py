"""The metadata slice's operation (S0327; A-accounts AC1d, B.2's `metadata.vocabulary` row; G1-G5, MR15, MR3-21).

- **`metadata.vocabulary`** (ledger, query; a read of one aspect, conventions §4): what Finzytrack knows about the
  metadata an account may carry, for New and Edit, Investments' forms and an AI. Each field is one of
  `app.domain.account_keys.KEYS` (the registry `accounts.get`'s `recognised` reads too): its spellings (the kebab-case
  one first, ADR-0026; Edit writes a value under the spelling found, T18), label, one-line hint, kind, a list field's
  known values with their labels, the condition it needs, the accounts it belongs to (G5) and an account field's
  allowed kinds (G4). `booking` lists each of Beancount's booking methods with its line, AVERAGE unavailable
  (`app.domain.booking`, G3, ADR-0031); `default_booking` is the ledger's `option "booking_method"` as Beancount
  loaded it, read from the pinned generation (one row; the answer carries its `ledger_version`), and may be a method
  the list marks unavailable (Beancount loads `option "booking_method" "AVERAGE"`; every sale under it fails; S0327
  verifier V3, the window's half is UI2a's). Recognition, never
  validation: the checks a write runs on values are AC3's.
"""

from __future__ import annotations

from typing import Any, Final

from pydantic import BaseModel

from app.domain import account_keys, booking
from app.domain.account_keys import AccountKey, FieldKind
from app.domain.accounts import AccountKind
from app.mirror.files import MirrorUnavailable
from app.ops.context import OpContext, unavailable
from app.ops.op import NoInput, Op

__all__ = [
    "OPERATIONS",
    "VOCABULARY",
    "AppliesTo",
    "BookingItem",
    "FieldItem",
    "FieldRequires",
    "FieldValue",
    "Vocabulary",
]


class FieldValue(BaseModel, frozen=True):
    """A known value of a list field, as Finzytrack writes it, and its label."""

    value: str
    label: str


class FieldRequires(BaseModel, frozen=True):
    """The other key the field needs, and the values of it under which the field applies: compare the account's value
    with spaces trimmed and the case folded (`Savings` and ` savings ` name `savings`)."""

    key: str
    values: list[str]


class AppliesTo(BaseModel, frozen=True):
    """The accounts a field belongs to: one of `kinds` (the canonical kind, ADR-0024), and, when `cash_only`, only an
    account that holds or allows no security: every commodity its `open` names and every commodity it or an account
    under it has a posting in is money (an `open` that names none counts until a security is posted). A commodity is
    money when the ledger marks it a currency; one with no record yet is money when it is an operating currency or a
    code that was ever a country's money in ISO 4217 (EUR, or BEF), and a security otherwise (a fund's code, or gold:
    XAU)."""

    kinds: list[AccountKind]
    cash_only: bool


class FieldItem(BaseModel, frozen=True):
    """One account key Finzytrack knows. `spellings`: every spelling it reads, the kebab-case one first (write a new
    value under the spelling the account already has). `kind`: `list` (one of `values`), `text`, `date` (a Beancount
    date), `percent` (written as typed, `4.50%`), `account` (an existing account of `account_kinds`), `commodity`.
    `values` is null for a field that is not a list, `requires` for one that needs no other key, `account_kinds` for
    one that is not an account."""

    key: str
    spellings: list[str]
    label: str
    hint: str
    kind: FieldKind
    values: list[FieldValue] | None
    requires: FieldRequires | None
    applies_to: AppliesTo
    account_kinds: list[AccountKind] | None


class BookingItem(BaseModel, frozen=True):
    """One of Beancount's booking methods: its name as written on an `open`, its label, one plain line, and whether it
    can be used (`why_not` says why not; null when it can)."""

    method: str
    label: str
    line: str
    available: bool
    why_not: str | None


class Vocabulary(BaseModel, frozen=True):
    """The account keys Finzytrack knows, in one order, and the booking methods in Beancount's order with the ledger's
    own default."""

    fields: list[FieldItem]
    booking: list[BookingItem]
    default_booking: str


def field_item(k: AccountKey) -> FieldItem:
    """One registry record as the answer's field (pure)."""
    kinds, cash_only = account_keys.scope_kinds(k.scope)
    return FieldItem(
        key=k.key,
        spellings=list(k.spellings),
        label=k.label,
        hint=k.hint,
        kind=k.kind,
        values=[FieldValue(value=v.value, label=v.label) for v in k.values] if k.kind == "list" else None,
        requires=None if k.requires is None else FieldRequires(key=k.requires.key, values=list(k.requires.values)),
        applies_to=AppliesTo(kinds=list(kinds), cash_only=cash_only),
        account_kinds=list(k.account_kinds) if k.kind == "account" else None,
    )


def booking_item(m: booking.BookingMethod) -> BookingItem:
    return BookingItem(method=m.method, label=m.method, line=m.line, available=m.why_not is None, why_not=m.why_not)


def vocabulary(ctx: OpContext, inp: NoInput) -> Vocabulary:
    default = ctx.read().reader.booking_method()
    if isinstance(default, MirrorUnavailable):
        raise unavailable(default)
    return Vocabulary(
        fields=[field_item(k) for k in account_keys.KEYS],
        booking=[booking_item(m) for m in booking.METHODS],
        default_booking=default,
    )


VOCABULARY = Op(
    name="metadata.vocabulary",
    version=1,
    kind="query",
    scope="ledger",
    summary=(
        "The metadata keys an account may carry (spellings, labels, kinds, known values, when each applies) and the"
        " booking methods, with the ledger's default."
    ),
    input=NoInput,
    output=Vocabulary,
    errors=(),
    run=vocabulary,
    use_for=("metadata.keys",),
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (VOCABULARY,)
