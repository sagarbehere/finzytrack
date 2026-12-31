"""One look-up at a price source: build the request, send it, read the answer (I-investments B.5, B.2; S3008).

Each look-up stands alone: a symbol its source refuses is that symbol's `Refused` and says nothing of the next one's
([T1]). They block their caller's thread. **None asks for consent**: P6's operations must hold it before they call one.

`suggest_schemes` is what `prices.suggest_symbols` will answer with (Find by fund name, [PAR-2.3], [V7UX-6]). It sends
the text typed, then the code of each scheme it shows; the day `on` is used here only. It looks up at most
`MAX_SCHEMES` schemes, `AT_ONCE` at a time, and says how many matched. One scheme's failure is that scheme's. Only when
the first `FAILED_FIRST` requests or more all failed and none was answered is mfapi.in taken to be down: the schemes
not asked yet are then not asked, and carry the first failure. Stated limit: so do good schemes that happen to stand
after that many bad ones.

`today` is the user's own day, from the caller's `Clock`: a price dated past the day after it is the source's mistake
(`core.answers.last_day`).
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from typing import Final

from app.domain.text import UntrustedText
from app.platform.http import Http, HttpAnswer, HttpFailed, HttpGet, HttpWhy
from app.prices.core import mfapi, yahoo
from app.prices.core.answers import Quote, Refused, SourcePrice, Why
from app.prices.core.sources import AMFI, YAHOO, Source, route

__all__ = [
    "AT_ONCE",
    "FAILED_FIRST",
    "MAX_SCHEMES",
    "Suggestion",
    "Suggestions",
    "history",
    "latest",
    "suggest_schemes",
]

MAX_SCHEMES: Final = 20
AT_ONCE: Final = 4
FAILED_FIRST: Final = 4
_NO_ANSWER: Final = frozenset({"unreachable", "timed_out", "down", "refused"})
"""The refusals that say nothing of the scheme asked for, so may be the service's."""


@dataclass(frozen=True, slots=True)
class Suggestion:
    """A scheme found: its latest NAV, its NAV on the day asked for (None: no NAV that day, or no day asked), or why
    its NAVs are not known. The name is the service's text."""

    code: str
    name: UntrustedText
    nav: SourcePrice | None
    nav_on: SourcePrice | None
    refused: Refused | None


@dataclass(frozen=True, slots=True)
class Suggestions:
    """The first schemes found, in the service's order, of `matched` in all."""

    schemes: tuple[Suggestion, ...]
    matched: int


def _why(why: HttpWhy) -> Why:
    return "changed" if why == "bad_answer" else why


def _ask(http: Http, source: Source, request: HttpGet) -> HttpAnswer | Refused:
    try:
        return http.get(request)
    except HttpFailed as failed:
        return Refused(_why(failed.why), source.label)


def latest(http: Http, fetch_symbol: str, today: date) -> Quote | Refused:
    """The latest price of a holding's `fetch-symbol`."""
    to = route(fetch_symbol)
    if isinstance(to, Refused):
        return to
    if to.source == AMFI:
        navs = _navs(http, to.symbol, mfapi.latest_request(to.symbol), today)
        return navs if isinstance(navs, Refused) else Quote(navs.latest, None, navs.unread)
    answer = _ask(http, YAHOO, yahoo.latest_request(to.symbol))
    return answer if isinstance(answer, Refused) else yahoo.read_latest(to.symbol, today, answer)


def history(http: Http, fetch_symbol: str, first: date, today: date) -> yahoo.History | Refused:
    """The prices of the days from `first` through `today`; an NAV is never restated and lists no split."""
    to = route(fetch_symbol)
    if isinstance(to, Refused):
        return to
    if to.source == AMFI:
        navs = _navs(http, to.symbol, mfapi.history_request(to.symbol), today)
        if isinstance(navs, Refused):
            return navs
        kept = tuple(price for price in navs.prices if first <= price.day <= today)
        return yahoo.History(kept, (), (), None, navs.unread) if kept else Refused("no_price", AMFI.label)
    answer = _ask(http, YAHOO, yahoo.history_request(to.symbol, first, today))
    return answer if isinstance(answer, Refused) else yahoo.read_history(to.symbol, first, today, answer)


def _navs(http: Http, code: str, request: HttpGet, today: date) -> mfapi.Navs | Refused:
    answer = _ask(http, AMFI, request)
    return answer if isinstance(answer, Refused) else mfapi.read_navs(code, today, answer)


def suggest_schemes(http: Http, text: str, today: date, on: date | None = None) -> Suggestions | Refused:
    """The Indian mutual funds whose name matches the text typed (the module's docstring)."""
    request = mfapi.search_request(text)
    if isinstance(request, Refused):
        return request
    answer = _ask(http, AMFI, request)
    found = answer if isinstance(answer, Refused) else mfapi.read_search(answer)
    if isinstance(found, Refused):
        return found
    failed: list[Refused] = []
    answered = threading.Event()

    def look_up(scheme: mfapi.Scheme) -> Suggestion:
        ask = mfapi.latest_request if on is None else mfapi.history_request
        down = len(failed) >= FAILED_FIRST and not answered.is_set()
        navs = failed[0] if down else _navs(http, scheme.code, ask(scheme.code), today)
        if isinstance(navs, Refused) and navs.why in _NO_ANSWER:
            failed.append(navs)
        else:
            answered.set()
        if isinstance(navs, Refused):
            return Suggestion(scheme.code, scheme.name, None, None, navs)
        return Suggestion(scheme.code, scheme.name, navs.latest, None if on is None else navs.on(on), None)

    with ThreadPoolExecutor(AT_ONCE, thread_name_prefix="find-scheme") as pool:
        return Suggestions(tuple(pool.map(look_up, found[:MAX_SCHEMES])), len(found))
