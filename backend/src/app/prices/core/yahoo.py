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
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Final, cast
from zoneinfo import ZoneInfo

from app.domain.dates import civil_date
from app.domain.minor_units import minor_unit
from app.domain.money import exact_context
from app.platform.http import HttpAnswer, HttpGet
from app.prices.core.answers import MAX_ROWS, Quote, Refused, SourcePrice, Why, read_json, record, status_refusal
from app.prices.core.sources import YAHOO

__all__ = ["History", "Split", "history_request", "latest_request", "read_history", "read_latest"]

_DAY: Final = 86_400
_HUNDREDTHS: Final = (("GBp", "GBP"), ("GBX", "GBP"), ("ZAc", "ZAR"), ("ILA", "ILS"))
"""Yahoo's codes for a hundredth of a currency: London's pence, Johannesburg's cents, Tel Aviv's agorot (v0.3)."""

_ZONE: Final = re.compile(r"[A-Za-z][A-Za-z0-9_+-]*(/[A-Za-z0-9_+-]+)*")
_MAX_ZONE: Final = 64
_MAX_INSTANT: Final = 253_000_000_000  # in the year 9987: a later one has no date everywhere on earth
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
    restates them (the module's docstring). `decimals` as `Quote`'s."""

    closes: tuple[SourcePrice, ...]
    restated: tuple[SourcePrice, ...]
    splits: tuple[Split, ...]
    decimals: int | None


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
    if not isinstance(stated, str) or len(stated) > _MAX_ZONE or not _ZONE.fullmatch(stated):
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
    if isinstance(instant, bool) or not isinstance(instant, int) or not 0 <= instant <= _MAX_INSTANT:
        return None
    return civil_date(datetime.fromtimestamp(instant, UTC), chart.zone)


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


def read_latest(symbol: str, answer: HttpAnswer) -> Quote | Refused:
    """`meta.regularMarketPrice` for the day of `meta.regularMarketTime`: the last trade of the exchange's regular
    hours, so during them the price so far (a later fetch of that day replaces it)."""
    chart = _chart(symbol, answer)
    if isinstance(chart, Refused):
        return chart
    if chart.meta.get("regularMarketPrice") is None:
        return _refused("no_price")
    day = _day(chart, chart.meta.get("regularMarketTime"))
    if day is None:
        return _refused("day")
    price = _price(chart, day, chart.meta["regularMarketPrice"])
    return _refused("changed") if price is None else Quote(price, chart.decimals)


def _splits(chart: _Chart) -> tuple[Split, ...] | None:
    events = record(chart.result.get("events")).get("splits")
    if events is None:
        return ()
    if not isinstance(events, dict):
        return None
    out: list[Split] = []
    for event in cast("dict[str, object]", events).values():
        row = record(event)
        day, numerator, denominator = (
            _day(chart, row.get("date")),
            _number(row.get("numerator")),
            _number(row.get("denominator")),
        )
        if day is None or numerator is None or denominator is None:
            return None
        out.append(Split(day, numerator, denominator))
    return tuple(sorted(out, key=lambda split: split.day))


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
    day, the one with the later instant counts (Yahoo adds a live bar beside today's)."""
    chart = _chart(symbol, answer)
    if isinstance(chart, Refused):
        return chart
    splits, bars = _splits(chart), _bars(chart)
    if splits is None or bars is None:
        return _refused("changed")
    if len(bars) > MAX_ROWS or len(splits) > MAX_ROWS:
        return _refused("too_large")
    by_day: dict[date, tuple[int, SourcePrice]] = {}
    for instant, close in bars:
        day = _day(chart, instant)
        if day is None:
            return _refused("day")
        if close is None or not first <= day <= today:
            continue
        price = _price(chart, day, close)
        if price is None:
            return _refused("changed")
        at = cast("int", instant)
        if day not in by_day or at > by_day[day][0]:
            by_day[day] = (at, price)
    if not by_day:
        return _refused("no_price")
    prices = [by_day[day][1] for day in sorted(by_day)]
    last_split = splits[-1].day if splits else date.min
    return History(
        closes=tuple(p for p in prices if p.day >= last_split),
        restated=tuple(p for p in prices if p.day < last_split),
        splits=splits,
        decimals=chart.decimals,
    )
