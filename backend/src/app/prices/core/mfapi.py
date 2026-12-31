"""mfapi.in's NAVs of Indian mutual funds: requests and readers (I-investments B.5, [T10], [PAR-2.3]; S3008).

The shapes are v0.3's (`amfi_source.py`), **not confirmed against the live service** (S3008's journal).

- **The number** is the NAV's own text, its written decimals kept (`90.35460`). An NAV of 0 is a price: a written-off
  portfolio ends at 0.00000.
- **The day** is the row's own date, DD-MM-YYYY.
- **The currency is not in the answer.** AMFI publishes Indian schemes' NAVs in rupees, so `CURRENCY` is a fact of this
  source, stated once here.
- **The scheme**, `meta.scheme_code`, must be the one asked for. An unknown code is answered with 200, no name and no
  rows.

A row that cannot be read, or whose day is past `last_day(today)`, is left out and counted (`unread`); when none is
left, the service has changed. Two different
NAVs for one day refuse the answer: nothing says which is right. The whole history is one answer, asked for with no
dates, so mfapi.in never learns which day matters to the user.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final, cast

from app.domain.money import PLAIN_NOTATION
from app.domain.text import UntrustedText
from app.platform.http import HttpAnswer, HttpGet
from app.prices.core.answers import MAX_ROWS, Refused, SourcePrice, Why, last_day, read_json, record, status_refusal
from app.prices.core.sources import AMFI

__all__ = [
    "CURRENCY",
    "MAX_TEXT",
    "Navs",
    "Scheme",
    "history_request",
    "latest_request",
    "read_navs",
    "read_search",
    "search_request",
]

CURRENCY: Final = "INR"
MAX_TEXT: Final = 100
"""The most characters of a fund name typed in Find by fund name."""

_MAX_NAME: Final = 300
_NAV: Final = re.compile(PLAIN_NOTATION)
_MAX_NAV: Final = 25
"""The most characters of an NAV: 12 digits, the point, 12 decimals."""
_DATE: Final = re.compile(r"([0-9]{2})-([0-9]{2})-([0-9]{4})")
_CODE: Final = re.compile(r"[0-9]{1,10}")


@dataclass(frozen=True, slots=True)
class Scheme:
    code: str
    name: UntrustedText


@dataclass(frozen=True, slots=True)
class Navs:
    """A scheme's NAVs, one per day, oldest first (at least one); `unread` rows were left out."""

    prices: tuple[SourcePrice, ...]
    unread: int

    @property
    def latest(self) -> SourcePrice:
        return self.prices[-1]

    def on(self, day: date) -> SourcePrice | None:
        """The NAV of that very day, never of one near it."""
        return next((price for price in self.prices if price.day == day), None)


def latest_request(code: str) -> HttpGet:
    return HttpGet(AMFI.host, ("mf", code, "latest"))


def history_request(code: str) -> HttpGet:
    return HttpGet(AMFI.host, ("mf", code))


def search_request(text: str) -> HttpGet | Refused:
    """Sends the text typed, its outer spaces dropped; refused when empty, too long or holding a character that is no
    visible text (a line break, a control, half a surrogate pair)."""
    typed = text.strip()
    if not 1 <= len(typed) <= MAX_TEXT or any(unicodedata.category(c)[0] == "C" for c in typed):
        return Refused("text_form")
    return HttpGet(AMFI.host, ("mf", "search"), (("q", typed),))


def _refused(why: Why) -> Refused:
    return Refused(why, AMFI.label)


def _code(value: object) -> str | None:
    text = str(value) if isinstance(value, int) and not isinstance(value, bool) else value
    return text if isinstance(text, str) and _CODE.fullmatch(text) else None


def _scheme(row: object) -> Scheme | None:
    code, name = _code(record(row).get("schemeCode")), record(row).get("schemeName")
    if code is None or not isinstance(name, str) or not 1 <= len(name.strip()) <= _MAX_NAME:
        return None
    return Scheme(code, UntrustedText(name.strip()))


def read_search(answer: HttpAnswer) -> tuple[Scheme, ...] | Refused:
    """The schemes found, in the service's order, each code once."""
    why = status_refusal(answer.status)
    if why is not None:
        return _refused(why)
    body = read_json(answer.body)
    if not isinstance(body, list):
        return _refused("changed")
    rows = cast("list[object]", body)
    if len(rows) > MAX_ROWS:
        return _refused("too_large")
    found: dict[str, Scheme] = {}
    for scheme in map(_scheme, rows):
        if scheme is not None:
            found.setdefault(scheme.code, scheme)
    return _refused("changed") if rows and not found else tuple(found.values())


def _nav(row: object) -> SourcePrice | None:
    nav, written = record(row).get("nav"), record(row).get("date")
    if not isinstance(nav, str) or not isinstance(written, str):
        return None
    if len(nav) > _MAX_NAV or nav.startswith("-") or not _NAV.fullmatch(nav):
        return None
    parts = _DATE.fullmatch(written)
    if parts is None:
        return None
    try:
        day = date(int(parts[3]), int(parts[2]), int(parts[1]))
    except ValueError:  # 31-02-2026
        return None
    return SourcePrice(day, Decimal(str(nav)), CURRENCY)


def read_navs(code: str, today: date, answer: HttpAnswer) -> Navs | Refused:
    """The NAVs of `latest_request`'s or `history_request`'s answer."""
    why = status_refusal(answer.status)
    if why is not None:
        return _refused(why)
    body = record(read_json(answer.body))
    meta, data = record(body.get("meta")), body.get("data")
    if not isinstance(data, list):
        return _refused("changed")
    rows = cast("list[object]", data)
    if not rows and not meta.get("scheme_name"):
        return _refused("unknown")
    answered = _code(meta.get("scheme_code"))
    if answered is None or int(answered) != int(code):
        return _refused("changed")
    if len(rows) > MAX_ROWS:
        return _refused("too_large")
    by_day: dict[date, SourcePrice] = {}
    unread = 0
    for price in map(_nav, rows):
        if price is None or price.day > last_day(today):
            unread += 1
        elif by_day.setdefault(price.day, price).number != price.number:
            return _refused("changed")
    if not by_day:
        return _refused("changed" if rows else "no_price")
    return Navs(tuple(by_day[day] for day in sorted(by_day)), unread)
