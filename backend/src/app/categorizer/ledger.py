"""What the ledger tells the categorizer, read from one generation of the mirror (S1514).

One read for the whole call, on the caller's worker thread: O(postings), nothing kept (BL-1560 keeps the result per
workspace and ledger version).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app.categorizer.core.history import History, PastLeg, PastTransaction, UnclearTransaction, learn
from app.categorizer.core.suggest import AccountFacts
from app.mirror.files import MirrorUnavailable
from app.mirror.past import TwoSided, Unclear, WrittenLeg
from app.mirror.reader import Reader

__all__ = ["CategoryLedger", "read_ledger"]


@dataclass(frozen=True, slots=True)
class CategoryLedger:
    history: History
    accounts: Mapping[str, AccountFacts]


def read_ledger(reader: Reader) -> CategoryLedger | MirrorUnavailable:
    read = reader.past_categories()
    if isinstance(read, MirrorUnavailable):
        return read
    past, declared = read
    return CategoryLedger(
        learn(_past(t) for t in past),
        {a.name: AccountFacts(a.kind, a.opened, a.closed, a.currencies) for a in declared},
    )


def _past(t: TwoSided | Unclear) -> PastTransaction | UnclearTransaction:
    if isinstance(t, Unclear):
        return UnclearTransaction(t.payee, t.legs)
    return PastTransaction(t.on, t.payee, (_leg(t.legs[0]), _leg(t.legs[1])))


def _leg(leg: WrittenLeg) -> PastLeg:
    return PastLeg(leg.account, leg.kind, leg.amount, leg.currency)
