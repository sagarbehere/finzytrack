"""What counts as an investment, and what each investment account holds at the end of a day (S3001; I-investments
§1 "What counts as an investment", "An institution's cash account", §2, B.2's `investments.holdings`; Finance meaning
1 and 12's balance; BL-3001; INV-15, INV-06, INV-02). Pure.

**Which Assets accounts are investment accounts** (structure and metadata, never a name, INV-15), each with one role:
- **security**: its own `open` names a security, or it has a posting in one itself on any date (a security is
  `app.domain.securities.is_security`, the one predicate: a commodity row marked no currency, or an unrowed code that
  is neither an operating currency nor ISO 4217 money). An account that only sits above a security account is not one
  itself: its sub-accounts are listed, each with its holdings;
- **deposit**: else, an account whose `account-type` is `cd` or `bond` (spaces trimmed, case folded, as
  `app.domain.account_keys` compares values);
- **cash** (an institution's cash account): else, an account holding only money that names no bank id
  (`account_number`, `ofx-bank-id`) and no `account-type` checking or savings, whose institution
  (`app.domain.institution`) is one some security account belongs to, and that can hold something: its `open` names
  its currencies or it has a posting (the `open` Finzytrack adds on a parent to hold only the `institution`, with no
  currency list, is none). A bank's own accounts stay on Accounts.
Only accounts opened on or before the day count (an account opened later holds nothing yet).

**Units at the end of a day** (Finance meaning 1; BL-3001): Beancount's inventory of the account, built by D1's atom,
`app.domain.investments.lots.lots_of`, from **every** posting of the account on or before the day, held at cost or
not: a lot per cost, and one position with no cost (a pad, a sale written without cost, a cash amount). A
commodity's units are the sum of its positions, exact (`app.domain.money.exact_context`), so they keep the scale
Beancount holds (`15.312`; a lot emptied and bought again restarts in its new notation). A commodity the account had a
posting in by that day but no position left is at `0` (sold out; the caller hides it unless asked). The same figure
is a deposit's balance and an institution's cash per currency (Finance meaning 12: what the account holds,
compounded interest included).
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final, Literal

from app.domain.institution import Institution, institution_of
from app.domain.investments.lots import AtCost, lots_of
from app.domain.money import exact_context
from app.domain.securities import is_security

__all__ = [
    "BANK_ID_KEYS",
    "BANK_TYPES",
    "DEPOSIT_TYPES",
    "AccountFacts",
    "Investment",
    "Role",
    "folded",
    "investment_accounts",
    "meta_value",
    "units_held",
]

type Role = Literal["security", "deposit", "cash"]

BANK_ID_KEYS: Final = ("account_number", "ofx-bank-id")
"""The `open` keys that name a bank account (ADR-0026; `app.mirror.listing.BANK_ID_KEYS`, the same two)."""
DEPOSIT_TYPES: Final = ("cd", "bond")
"""The `account-type` values of a deposit (I-investments §1; ADR-0026)."""
BANK_TYPES: Final = ("checking", "savings")
"""The `account-type` values of a bank's own account (I-investments §1)."""


@dataclass(frozen=True, slots=True)
class AccountFacts:
    """One declared Assets account: its `open` (date, currencies, None: any; metadata as written, in written order),
    and the commodities it has a posting in itself, on any date."""

    name: str
    opened: date
    currencies: tuple[str, ...] | None
    meta: tuple[tuple[str, str | None], ...]
    held: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Investment:
    """An investment account: its role and its institution (None: no `institution` fact on it or above it)."""

    role: Role
    institution: Institution | None


def meta_value(meta: Iterable[tuple[str, str | None]], spellings: Sequence[str]) -> str | None:
    """The first value written under any of `spellings`, in written order (None: none, or a key with no value)."""
    return next((v for k, v in meta if k in spellings and v is not None), None)


def folded(value: str | None) -> str | None:
    """A metadata value as `app.domain.account_keys` compares it: spaces around it trimmed, case folded."""
    return None if value is None else value.strip().casefold()


def investment_accounts(
    accounts: Iterable[AccountFacts],
    day: date,
    marks: Mapping[str, bool],
    operating: Collection[str],
    parent: Mapping[str, str | None],
) -> dict[str, Investment]:
    """The investment accounts among `accounts` at the end of `day`, by name (the module's rule): `marks` is the
    mirror's `is_currency` of the codes it has a row for, `operating` the ledger's operating currencies, `parent` each
    name's direct parent in the tree (`app.domain.institution`)."""
    every = list(accounts)
    facts = {a.name: v for a in every if (v := meta_value(a.meta, ("institution",))) is not None}
    out: dict[str, Investment] = {}
    maybe_cash: list[tuple[str, Institution]] = []
    for a in every:
        if a.opened > day:
            continue
        where = institution_of(a.name, facts, parent)
        codes = (*(a.currencies or ()), *a.held)
        kind = folded(meta_value(a.meta, ("account-type",)))
        if any(is_security(c, marks, operating) for c in codes):
            out[a.name] = Investment("security", where)
        elif kind in DEPOSIT_TYPES:
            out[a.name] = Investment("deposit", where)
        elif (
            where is not None
            and (a.currencies or a.held)
            and kind not in BANK_TYPES
            and meta_value(a.meta, BANK_ID_KEYS) is None
        ):
            maybe_cash.append((a.name, where))
    with_security = {i.institution.name for i in out.values() if i.role == "security" and i.institution is not None}
    for name, where in maybe_cash:
        if where.name in with_security:
            out[name] = Investment("cash", where)
    return dict(sorted(out.items()))


def units_held(postings: Iterable[AtCost]) -> dict[tuple[str, str], Decimal]:
    """Each account's units of each commodity at the end of the day the postings were cut at (the module's rule):
    `postings` are every posting of the accounts on or before it, in the load's order. A commodity with a posting but
    no position left is at `Decimal(0)`. Keys sorted by account, then commodity."""
    rows = list(postings)
    exact = exact_context()
    out: dict[tuple[str, str], Decimal] = {(p.account, p.commodity): Decimal(0) for p in rows}
    first: set[tuple[str, str]] = set()
    for lot in lots_of(rows):
        key = (lot.account, lot.commodity)
        if key in first:
            out[key] = exact.add(out[key], lot.units)
        else:
            out[key] = lot.units  # the first position as Beancount holds it, never `0 + units` (that keeps its scale)
            first.add(key)
    return dict(sorted(out.items()))
