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
- **cash** (investment cash): else, an account the user marked so: its own `open` carries a `cash-position` (ADR-0026
  (3): the commodity the broker's statement lists as cash: the currency itself, `cash-position: USD`, or a sweep
  fund). Owner, 2026-12-30 (BL-3003): "Only if you mark it as cash for investments (recommended): everyday money
  never shows up among your holdings by mistake, but you'd have to mark real brokerage cash accounts once". Nothing
  else makes money investment cash (not its institution, a missing bank id or a missing `account-type`), and nothing
  else on the account unmakes it. The money accounts of an institution with a security account that are not marked,
  and whose `account-type` does not say checking or savings, are `cash_not_marked`: left out, and named to the user.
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
    "BANK_TYPES",
    "DEPOSIT_TYPES",
    "AccountFacts",
    "Investment",
    "Role",
    "cash_not_marked",
    "cash_position",
    "folded",
    "investment_accounts",
    "meta_value",
    "units_held",
]

type Role = Literal["security", "deposit", "cash"]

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


def cash_position(meta: Iterable[tuple[str, str | None]]) -> str | None:
    """The commodity an account's own `cash-position` names, spaces around it trimmed (None: not marked, or empty)."""
    return (meta_value(meta, ("cash-position",)) or "").strip() or None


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
    for a in every:
        if a.opened > day:
            continue
        where = institution_of(a.name, facts, parent)
        codes = (*(a.currencies or ()), *a.held)
        if any(is_security(c, marks, operating) for c in codes):
            out[a.name] = Investment("security", where)
        elif folded(meta_value(a.meta, ("account-type",))) in DEPOSIT_TYPES:
            out[a.name] = Investment("deposit", where)
        elif cash_position(a.meta) is not None:
            out[a.name] = Investment("cash", where)
    return dict(sorted(out.items()))


def cash_not_marked(
    accounts: Iterable[AccountFacts],
    day: date,
    found: Mapping[str, Investment],
    parent: Mapping[str, str | None],
) -> dict[str, Institution]:
    """The money accounts left out of `found` (`investment_accounts` of the same accounts and day) that may be an
    institution's cash, by name (the module's rule): the user marks them, or says by their type that they are not."""
    every = list(accounts)
    facts = {a.name: v for a in every if (v := meta_value(a.meta, ("institution",))) is not None}
    brokers = {i.institution.name for i in found.values() if i.role == "security" and i.institution is not None}
    out: dict[str, Institution] = {}
    for a in every:
        where = institution_of(a.name, facts, parent)
        if where is None or where.name not in brokers or a.name in found or a.opened > day:
            continue
        if (a.currencies or a.held) and folded(meta_value(a.meta, ("account-type",))) not in BANK_TYPES:
            out[a.name] = where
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
