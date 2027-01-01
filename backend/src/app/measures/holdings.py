"""The holdings of a `ledger` step, a day at a time, for `app.measures.ledger` (B-core B.4; S2532, BC13).

What a holding is worth, cost and gained is `app.domain.investments.valuation`'s (ADR-0077, EP-32): here only which
postings it is asked with and for which days. A commodity is money or may be a security by the one predicate
(`app.domain.securities.is_security`), with the mirror's marks.

`Market` holds what every step of a run shares, each read once and at the first need: the marks, and the ledger's prices
as of the run's today."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import date
from typing import Final

from app.domain.investments.valuation import Holdings, Part
from app.domain.prices import PriceIndex
from app.domain.securities import is_security
from app.mirror.files import MirrorUnavailable
from app.mirror.listing import DatedUnits
from app.mirror.reader import Reader

__all__ = ["HeldOn", "Market", "NoReading"]

LOOK_EVERY: Final = 1_000
"""The most postings or holdings worked on between two looks at the stop."""


class NoReading(Exception):
    """The mirror could not be read."""

    def __init__(self, read: MirrorUnavailable) -> None:
        super().__init__(read.reason)
        self.read = read


def _read[T](found: T | MirrorUnavailable) -> T:
    if isinstance(found, MirrorUnavailable):
        raise NoReading(found)
    return found


class Market:
    """What is money and what things cost, for one generation and one today (the module's docstring)."""

    __slots__ = ("_marks", "_operating", "_prices", "_reader", "_today")

    def __init__(self, reader: Reader, operating: Sequence[str], today: date) -> None:
        self._reader = reader
        self._operating = tuple(operating)
        self._today = today
        self._marks: Mapping[str, bool] | None = None
        self._prices: PriceIndex | None = None

    def is_money(self, code: str) -> bool:
        if self._marks is None:
            self._marks = _read(self._reader.currency_marks(None))
        return not is_security(code, self._marks, self._operating)

    def held(
        self,
        accounts: Sequence[str],
        codes: Sequence[str],
        last: date,
        look: Callable[[], None],
        *,
        costs_alone: bool = False,
    ) -> HeldOn:
        """What `accounts` hold of `codes`, which are no money, on each day up to `last`; `costs_alone`, when neither a
        value nor a gain is read."""
        if not codes:
            return HeldOn((), None, look)

        def prices() -> PriceIndex:
            if self._prices is None:
                self._prices = _read(self._reader.prices(self._today, look))
            return self._prices

        postings = _read(self._reader.dated_units(accounts, codes, last.isoformat(), look))
        return HeldOn(postings, Holdings(prices, self.is_money, self._operating, costs_alone=costs_alone), look)


class HeldOn:
    """Some accounts' holdings, for days asked in order."""

    def __init__(self, postings: Sequence[DatedUnits], holdings: Holdings | None, look: Callable[[], None]) -> None:
        self._postings = postings
        self._at = 0
        self._holdings = holdings
        self._look = look
        self._worked = 0

    def parts(self, day: date) -> dict[str, list[Part]]:
        """What each account that holds something is worth at the end of `day`, no day before the last one asked."""
        if self._holdings is None:
            return {}
        last = day.isoformat()
        while self._at < len(self._postings) and self._postings[self._at].date <= last:
            self._holdings.add(self._postings[self._at].posting)
            self._at += 1
            self._tick()
        out: dict[str, list[Part]] = {}
        for account, commodity in self._holdings.names:
            self._tick()
            if found := self._holdings.parts(account, commodity, day):
                out.setdefault(account, []).extend(found)
        return out

    def _tick(self) -> None:
        self._worked += 1
        if self._worked % LOOK_EVERY == 0:
            self._look()
