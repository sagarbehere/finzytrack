"""Tier 2, "last time this merchant went to …": the ledger's own past transactions (ADR-0027; A-import B.2; S1514).

It acts on what the ledger states, never on a likeness:

- **The merchant is the payee as written**, letter case and runs of white space aside (`payee_key`). Digits, store
  numbers and bank words stay: `SHOP 0142` and `SHOP 0187` are two payees. No payee: nothing is learned or answered.
- **A category is learned only where the transaction says it plainly:** two postings (the read's half of the rule,
  `app.mirror.past`), in one commodity, of opposite signs, one of them on an Assets or Liabilities account of the
  user's. The other posting is then the only other side there is.
- **Any other transaction with the payee teaches no account, and is counted as unclear:** a split, a cost or a price,
  two commodities, a missing amount. Its payee did not go to one account every time, so `History.unclear` says so and
  nothing is filled. It counts for the direction its postings on Assets and Liabilities accounts state (both, when one
  has no amount), whichever of those accounts it was.
- **Money in and money out are apart** (L4-08): a refund is not answered from purchases.
- **A transaction between two of the user's own accounts** teaches only lines on the same account, since each half has
  its own other side; any other teaches the payee's lines on whichever account paid.

The learned map holds one count and one date per payee, direction and account: at most two entries a transaction. The
unclear set holds at most two entries a payee.
It holds postings on the uncategorised account too, which the lookup leaves out, so the map depends on the ledger only.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.domain.accounts import RECONCILED_KINDS, AccountKind
from app.domain.text import UntrustedText

__all__ = ["History", "PastLeg", "PastTransaction", "Times", "UnclearTransaction", "learn", "payee_key"]


@dataclass(frozen=True, slots=True)
class PastLeg:
    account: str
    kind: AccountKind
    amount: Decimal
    currency: str


@dataclass(frozen=True, slots=True)
class PastTransaction:
    """A transaction of the ledger with exactly two postings, both written by the user, without cost or price."""

    on: date
    payee: UntrustedText | None
    legs: tuple[PastLeg, PastLeg]


@dataclass(frozen=True, slots=True)
class UnclearTransaction:
    """Any other transaction: each posting's account kind and amount (None: not known)."""

    payee: UntrustedText | None
    legs: tuple[tuple[AccountKind, Decimal | None], ...]


@dataclass(frozen=True, slots=True)
class Times:
    """How many past transactions went to an account, and the latest one's date."""

    count: int
    last: date


type _Key = tuple[str, bool, str | None]
"""The payee's key, whether money came in, and the user's account when only its own lines are taught (else None)."""


def payee_key(payee: UntrustedText | None) -> str | None:
    """The payee with its letter case and runs of white space ignored; None when there is none."""
    return None if payee is None else " ".join(payee.text.split()).casefold() or None


@dataclass(frozen=True, slots=True)
class History:
    _learned: Mapping[_Key, Mapping[str, Times]]
    _unclear: frozenset[tuple[str, bool]]
    """The payee's key and whether money came in."""

    def unclear(self, payee: UntrustedText | None, amount: Decimal) -> bool:
        """Whether a past transaction with this payee, in this direction, names no one other side."""
        key = payee_key(payee)
        return key is not None and (key, amount > 0) in self._unclear

    def of(self, payee: UntrustedText | None, account: str, amount: Decimal) -> dict[str, Times]:
        """Where past transactions with this payee, in this direction, went from the user's `account`."""
        key = payee_key(payee)
        if key is None or amount == 0:
            return {}
        found: dict[str, Times] = {}
        for own in (None, account):
            for other, times in self._learned.get((key, amount > 0, own), {}).items():
                found[other] = _more(found.get(other), times)
        return found


def learn(past: Iterable[PastTransaction | UnclearTransaction]) -> History:
    learned: dict[_Key, dict[str, Times]] = {}
    unclear: set[tuple[str, bool]] = set()
    for one in past:
        key = payee_key(one.payee)
        if key is None:
            continue
        if isinstance(one, UnclearTransaction):
            unclear.update((key, way) for way in _directions(one.legs))
            continue
        a, b = one.legs
        opposite = (a.amount < 0 < b.amount) or (b.amount < 0 < a.amount)
        if not opposite or a.currency != b.currency or a.account == b.account:
            unclear.update((key, way) for way in _directions((leg.kind, leg.amount) for leg in one.legs))
            continue
        for own, other in ((a, b), (b, a)):
            if own.kind not in RECONCILED_KINDS:
                continue
            only_own = own.account if other.kind in RECONCILED_KINDS else None
            went = learned.setdefault((key, own.amount > 0, only_own), {})
            went[other.account] = _more(went.get(other.account), Times(1, one.on))
    return History(learned, frozenset(unclear))


def _directions(legs: Iterable[tuple[AccountKind, Decimal | None]]) -> set[bool]:
    """Whether money came into (True) and went out of (False) the user's own accounts; both, when it is not known."""
    ways: set[bool] = set()
    for kind, amount in legs:
        if kind in RECONCILED_KINDS and amount != 0:
            ways |= {True, False} if amount is None else {amount > 0}
    return ways


def _more(had: Times | None, more: Times) -> Times:
    return more if had is None else Times(had.count + more.count, max(had.last, more.last))
