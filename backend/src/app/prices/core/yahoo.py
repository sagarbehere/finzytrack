"""Yahoo Finance's chart answer: requests and readers (I-investments B.5, [T1], [T10]; S3008).

The address is unofficial. The answer's shape is v0.3's (`beanprice`'s Yahoo source) and public knowledge, **not
confirmed against the live service** (S3008's journal lists what to confirm).

What is taken, each only from where Yahoo states it:

- **the currency**, `meta.currency`: a code with a minor unit in ISO 4217, or one of `_HUNDREDTHS` (`GBp`: pence),
  whose figures become the main unit by moving the decimal point. None stated, or another code, is refused;
- **the day**: the civil date of the price's instant in the exchange's own zone, `meta.exchangeTimezoneName`: the
  trading day. `meta.gmtoffset` is not read: it is today's offset, wrong for a past day on the other side of a clock
  change;
- **the number**, exactly as written in the answer. Yahoo's closes may carry the noise of a binary fraction
  (`709.4299926757812`), and `meta.priceHint` says how many decimals are meant: both are returned, nothing is rounded;
- **the symbol**, `meta.symbol`, which must be the one asked for.

**Closes and splits.** Yahoo restates every close before a split as if the split had already happened (a share at
400.00 before a 4-for-1 split reads 100.00). `history_request` therefore always asks through today, with the splits,
since only a split inside the range is listed; closes before a listed split are returned as `restated`, never as the
prices of their days. `adjclose`, adjusted for dividends too, is not read.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Final, cast
from zoneinfo import ZoneInfo

from app.domain.dates import civil_date
from app.domain.minor_units import minor_unit
from app.domain.money import exact_context
from app.platform.http import HttpAnswer, HttpGet
from app.prices.core.answers import (
    MAX_ROWS,
    Quote,
    Refused,
    SourcePrice,
    Why,
    last_day,
    read_json,
    record,
    status_refusal,
)
from app.prices.core.sources import YAHOO

__all__ = ["History", "Split", "history_request", "latest_request", "read_history", "read_latest"]

_DAY: Final = 86_400
_HUNDREDTHS: Final = (("GBp", "GBP"), ("GBX", "GBP"), ("ZAc", "ZAR"), ("ILA", "ILS"))
"""Yahoo's codes for a hundredth of a currency: London's pence, Johannesburg's cents, Tel Aviv's agorot (v0.3)."""

_ZONE: Final = re.compile(r"[A-Za-z0-9_+-]{1,32}(/[A-Za-z0-9_+-]{1,32}){0,2}")
"""A zone's name, at most three parts (`America/Argentina/Buenos_Aires`): `ZoneInfo` recurses on a name of many."""

_MIN_INSTANT: Final = -2_208_988_800  # 1900-01-01
_MAX_INSTANT: Final = 253_000_000_000  # in the year 9987: a later one has no date everywhere on earth
_OTHER_EVENTS: Final = frozenset({"dividends", "capitalGains"})
_MAX_DIGITS: Final = 40
_MAX_DECIMALS: Final = 12


@dataclass(frozen=True, slots=True)
class Split:
    """On `day`, `denominator` old units became `numerator` new ones."""

    day: date
    numerator: Decimal
    denominator: Decimal


@dataclass(frozen=True, slots=True)
class History:
    """`closes`: the prices of their days, oldest first. `restated`: the closes before one of `splits`, as Yahoo
    restates them (the module's docstring). `decimals` and `unread` as `Quote`'s."""

    closes: tuple[SourcePrice, ...]
    restated: tuple[SourcePrice, ...]
    splits: tuple[Split, ...]
    decimals: int | None
    unread: int


@dataclass(frozen=True, slots=True)
class _Chart:
    result: dict[str, object]
    meta: dict[str, object]
    currency: str
    hundredths: bool
    zone: ZoneInfo
    decimals: int | None


def _path(symbol: str) -> tuple[str, ...]:
    return ("v8", "finance", "chart", symbol)


def latest_request(symbol: str) -> HttpGet:
    return HttpGet(YAHOO.host, _path(symbol), (("range", "1d"), ("interval", "1d")))


def history_request(symbol: str, first: date, today: date) -> HttpGet:
    """The daily closes from `first` through `today` (the module's docstring: never an earlier end). The two instants
    are a day wider than the days in UTC, so they hold them in every zone."""
    epoch = date(1970, 1, 1)
    start = ((first - epoch).days - 1) * _DAY
    end = ((today - epoch).days + 2) * _DAY
    fields = (("period1", str(start)), ("period2", str(end)), ("interval", "1d"), ("events", "split"))
    return HttpGet(YAHOO.host, _path(symbol), fields)


def _refused(why: Why) -> Refused:
    return Refused(why, YAHOO.label)


def _currency(stated: object) -> tuple[str, bool] | None:
    """The main currency of the stated code, and whether figures are hundredths of it."""
    if not isinstance(stated, str):
        return None
    for code, main in _HUNDREDTHS:
        if stated == code:
            return main, True
    return (stated, False) if minor_unit(stated) is not None else None


def _zone(stated: object) -> ZoneInfo | None:
    if not isinstance(stated, str) or not _ZONE.fullmatch(stated):
        return None
    try:
        return ZoneInfo(stated)
    except (KeyError, ValueError, OSError):  # no such zone, a name that is a folder of zones
        return None


def _number(value: object) -> Decimal | None:
    """A figure of the answer, exactly, or None: above zero, at most `_MAX_DIGITS` digits written out in full."""
    if isinstance(value, bool) or not isinstance(value, int | Decimal):
        return None
    number = Decimal(value)  # exact: an int or a Decimal
    if number <= 0 or number.adjusted() >= _MAX_DIGITS:
        return None
    exponent = number.as_tuple().exponent
    return number if isinstance(exponent, int) and -exponent <= _MAX_DIGITS else None


def _price(chart: _Chart, day: date, value: object) -> SourcePrice | None:
    number = _number(value)
    if number is None:
        return None
    if chart.hundredths:
        number = number.scaleb(-2, exact_context())  # the same digits, the point moved
    return SourcePrice(day, number, chart.currency)


def _day(chart: _Chart, instant: object) -> date | None:
    if isinstance(instant, bool) or not isinstance(instant, int) or not _MIN_INSTANT <= instant <= _MAX_INSTANT:
        return None
    epoch = datetime(1970, 1, 1, tzinfo=UTC)  # not `fromtimestamp`, which refuses 1969 on Windows
    return civil_date(epoch + timedelta(seconds=instant), chart.zone)


def _chart(symbol: str, answer: HttpAnswer) -> _Chart | Refused:
    if answer.status not in (200, 404):
        return _refused(status_refusal(answer.status) or "changed")
    chart = record(record(read_json(answer.body)).get("chart"))
    if record(chart.get("error")).get("code") == "Not Found":
        return _refused("unknown")
    results = chart.get("result")
    if answer.status != 200 or not isinstance(results, list):
        return _refused("changed")
    rows = cast("list[object]", results)
    result = record(rows[0]) if len(rows) == 1 else {}
    meta = record(result.get("meta"))
    named = meta.get("symbol")
    if not isinstance(named, str) or named.upper() != symbol.upper():
        return _refused("changed")
    currency = _currency(meta.get("currency"))
    if currency is None:
        return _refused("currency")
    zone = _zone(meta.get("exchangeTimezoneName"))
    if zone is None:
        return _refused("day")
    main, hundredths = currency
    return _Chart(result, meta, main, hundredths, zone, _decimals(meta.get("priceHint"), hundredths=hundredths))


def _decimals(hint: object, *, hundredths: bool) -> int | None:
    if isinstance(hint, bool) or not isinstance(hint, int) or not 0 <= hint <= _MAX_DECIMALS:
        return None
    return hint + 2 if hundredths else hint


def read_latest(symbol: str, today: date, answer: HttpAnswer) -> Quote | Refused:
    """`meta.regularMarketPrice` for the day of `meta.regularMarketTime`: the last trade of the exchange's regular
    hours, so during them the price so far (a later fetch of that day replaces it). Refused when dated past
    `last_day(today)`."""
    chart = _chart(symbol, answer)
    if isinstance(chart, Refused):
        return chart
    if chart.meta.get("regularMarketPrice") is None:
        return _refused("no_price")
    day = _day(chart, chart.meta.get("regularMarketTime"))
    if day is None:
        return _refused("day")
    if day > last_day(today):
        return _refused("later")
    price = _price(chart, day, chart.meta["regularMarketPrice"])
    return _refused("changed") if price is None else Quote(price, chart.decimals, 0)


def _split_events(chart: _Chart) -> list[object] | None:
    """The splits' rows; an answer with no events has none, one that holds them in a shape not known is None (read as
    "no splits", its restated closes would pass for the prices of their days)."""
    events = chart.result.get("events")
    if events is None:
        return []
    if not isinstance(events, dict):
        return None
    named = cast("dict[str, object]", events)
    if "splits" not in named:
        return [] if named.keys() <= _OTHER_EVENTS else None
    splits = named["splits"]
    return list(cast("dict[str, object]", splits).values()) if isinstance(splits, dict) else None


def _split(chart: _Chart, event: object, today: date) -> Split | None:
    row = record(event)
    day, numerator, denominator = (
        _day(chart, row.get("date")),
        _number(row.get("numerator")),
        _number(row.get("denominator")),
    )
    if day is None or day > last_day(today) or numerator is None or denominator is None:
        return None
    return Split(day, numerator, denominator)


def _bars(chart: _Chart) -> list[tuple[object, object]] | None:
    """Each bar's instant and close; an answer with no bars has none, one whose lists do not match is None."""
    stamps = chart.result.get("timestamp")
    if stamps is None:
        return []
    quotes = record(chart.result.get("indicators")).get("quote")
    series = record(cast("list[object]", quotes)[0]).get("close") if isinstance(quotes, list) and quotes else None
    if not isinstance(stamps, list) or not isinstance(series, list):
        return None
    instants, closes = cast("list[object]", stamps), cast("list[object]", series)
    return list(zip(instants, closes, strict=True)) if len(instants) == len(closes) else None


def read_history(symbol: str, first: date, today: date, answer: HttpAnswer) -> History | Refused:
    """The closes of the days from `first` through `today`. A day with no close (null) has no price; of two bars of one
    day, the one with the later instant counts (Yahoo adds a live bar beside today's). A bar with no day, a close that
    can be no price or a day past `last_day(today)` is left out and counted; when no bar can be read, the answer is
    refused. So is one with two closes for one instant (nothing says which is right), and one with a split that cannot
    be read (nothing says which closes are restated)."""
    chart = _chart(symbol, answer)
    if isinstance(chart, Refused):
        return chart
    events, bars = _split_events(chart), _bars(chart)
    if events is None or bars is None:
        return _refused("changed")
    if len(bars) + len(events) > MAX_ROWS:
        return _refused("too_large")
    splits = [_split(chart, event, today) for event in events]
    read = [split for split in splits if split is not None]
    closes = _closes(chart, bars, today)
    if closes is None or len(read) < len(splits):
        return _refused("changed")
    by_instant, unread = closes
    by_day = {price.day: price for _, price in sorted(by_instant.items(), key=lambda bar: bar[0])}
    prices = [by_day[day] for day in sorted(by_day) if first <= day <= today]
    if not prices:
        return _refused("changed" if unread and not by_day else "no_price")
    last_split = max((split.day for split in read), default=date.min)
    return History(
        closes=tuple(p for p in prices if p.day >= last_split),
        restated=tuple(p for p in prices if p.day < last_split),
        splits=tuple(sorted(read, key=lambda split: split.day)),
        decimals=chart.decimals,
        unread=unread,
    )


def _closes(chart: _Chart, bars: list[tuple[object, object]], today: date) -> tuple[dict[int, SourcePrice], int] | None:
    """Each instant's price, and how many bars were left out; None when one instant has two closes."""
    by_instant: dict[int, SourcePrice] = {}
    unread = 0
    for instant, close in bars:
        if close is None:
            continue
        day = _day(chart, instant)
        price = None if day is None or day > last_day(today) else _price(chart, day, close)
        if price is None:
            unread += 1
        elif by_instant.setdefault(cast("int", instant), price).number != price.number:
            return None
    return by_instant, unread
