"""Yahoo's requests and reader (I-investments B.5, [T1], [T10]; the brief of S3008). Every answer is invented."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.platform.http import HttpAnswer
from app.prices.core import yahoo
from app.prices.core.answers import Quote, Refused, SourcePrice, Why
from app.prices.core.yahoo import History
from tests.prices.fake_http import NEW_YORK, at, chart, meta, ok, raw

pytestmark = pytest.mark.cap("CAP-PRICE-UPDATE")

FRIDAY = date(2026, 12, 11)
FIRST, TODAY = date(2026, 1, 1), date(2026, 12, 12)


def quote(answer: HttpAnswer, symbol: str = "VOO") -> Quote:
    read = yahoo.read_latest(symbol, TODAY, answer)
    assert isinstance(read, Quote), read
    return read


def past(answer: HttpAnswer, first: date = FIRST, today: date = TODAY) -> History:
    read = yahoo.read_history("VOO", first, today, answer)
    assert isinstance(read, History), read
    return read


def refused(why: Why) -> Refused:
    return Refused(why, "Yahoo Finance")


# -- what is asked for -------------------------------------------------------------------------------------------------


def test_the_latest_price_asks_for_the_symbol_and_nothing_else() -> None:
    assert yahoo.latest_request("^GSPC").url == (
        "https://query1.finance.yahoo.com/v8/finance/chart/%5EGSPC?range=1d&interval=1d"
    )


def test_history_asks_from_the_first_day_through_today_with_the_splits() -> None:
    """Never to an earlier end: a split after the end would restate the closes unseen (the brief's Decisions)."""
    asked = yahoo.history_request("VOO", date(1970, 1, 11), date(1970, 1, 21))
    assert asked.url == (
        "https://query1.finance.yahoo.com/v8/finance/chart/VOO?period1=777600&period2=1900800&interval=1d&events=split"
    )  # 9 and 22 days after 1970-01-01: a day wider on each side


# -- the number, [T10] -------------------------------------------------------------------------------------------------


@pytest.mark.inv("INV-06")
@pytest.mark.parametrize("written", ["412.3", "709.4299926757812", "412.30", "0.000012345678901234567", "1E+2", "7"])
def test_T10_a_price_keeps_the_digits_of_the_answer(written: str) -> None:
    body = raw('{"chart":{"result":[{"meta":' + _meta_with(written) + '}],"error":null}}')
    number = quote(body).price.number
    assert number.as_tuple() == Decimal(written).as_tuple()


def _meta_with(written: str) -> str:
    fields = [f'"{k}":{_json(v)}' for k, v in meta().items() if k != "regularMarketPrice"]
    return "{" + ",".join([*fields, f'"regularMarketPrice":{written}']) + "}"


def _json(value: object) -> str:
    return f'"{value}"' if isinstance(value, str) else str(value)


@pytest.mark.parametrize("hint", [2, 4, 0])
def test_the_hint_is_handed_on_and_never_applied(hint: int) -> None:
    read = quote(ok(chart(priceHint=hint, regularMarketPrice=709.4299926757812)))
    assert (read.price.number, read.decimals) == (Decimal("709.4299926757812"), hint)


@pytest.mark.parametrize("hint", [None, -1, 13, True, "2", 2.0])
def test_a_hint_that_is_no_count_of_decimals_is_not_known(hint: object) -> None:
    assert quote(ok(chart(priceHint=hint))).decimals is None


@pytest.mark.inv("INV-06")
@pytest.mark.parametrize(
    "figure",
    ["0", "-1.5", "0.0", "true", '"412.3"', "[412.3]", "1e40", "1" * 41, "0." + "1" * 41, "1e-41"],
    ids=["zero", "negative", "zero-scale", "bool", "text", "list", "1e40", "41-digits", "41-decimals", "1e-41"],
)
def test_a_figure_that_cannot_be_a_price_is_refused(figure: str) -> None:
    body = raw('{"chart":{"result":[{"meta":' + _meta_with(figure) + '}],"error":null}}')
    assert yahoo.read_latest("VOO", TODAY, body) == refused("changed")


@pytest.mark.parametrize("figure", ["1e39", "1" * 40, "0." + "0" * 39 + "1"], ids=["1e39", "40-digits", "40-decimals"])
def test_a_figure_at_the_digit_cap_is_read(figure: str) -> None:
    body = raw('{"chart":{"result":[{"meta":' + _meta_with(figure) + '}],"error":null}}')
    assert quote(body).price.number == Decimal(figure)


@pytest.mark.parametrize("figure", ["NaN", "Infinity", "-Infinity", "1e99999999999999999999"])
def test_a_number_json_or_decimal_does_not_have_is_an_answer_nobody_can_read(figure: str) -> None:
    body = raw('{"chart":{"result":[{"meta":' + _meta_with(figure) + '}],"error":null}}')
    assert yahoo.read_latest("VOO", TODAY, body) == refused("changed")


# -- the currency ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("currency", ["USD", "INR", "JPY", "KWD"])
def test_the_currency_is_the_one_stated(currency: str) -> None:
    assert quote(ok(chart(currency=currency))).price.currency == currency


@pytest.mark.inv("INV-06")
@pytest.mark.parametrize(("stated", "main"), [("GBp", "GBP"), ("GBX", "GBP"), ("ZAc", "ZAR"), ("ILA", "ILS")])
def test_hundredths_become_the_main_unit_exactly(stated: str, main: str) -> None:
    read = quote(ok(chart(currency=stated, regularMarketPrice=7212.5)))
    assert (read.price.number, read.price.currency) == (Decimal("72.125"), main)
    assert read.decimals == 4  # a hint of 2 decimals of a penny


def test_a_price_in_the_main_unit_is_not_divided() -> None:
    assert quote(ok(chart(currency="GBP", regularMarketPrice=72.5))).price.number == Decimal("72.5")


@pytest.mark.inv("INV-06")
def test_a_long_figure_in_pence_loses_no_digit() -> None:
    """Past Decimal's default 28 digits, where a division would round."""
    body = raw('{"chart":{"result":[{"meta":' + _meta_with("1." + "3" * 35).replace("USD", "GBp") + '}],"error":null}}')
    assert quote(body).price.number == Decimal("0.01" + "3" * 35)


@pytest.mark.parametrize("stated", [None, "", "usd", "GBPp", "KWF", "XAU", "XXX", "USDT", "US$", 840, ["USD"]])
def test_a_currency_not_stated_or_not_known_is_refused(stated: object) -> None:
    """Never the ledger's own currency in its place (v0.3), nor a guess at a code's main unit."""
    assert yahoo.read_latest("VOO", TODAY, ok(chart(currency=stated))) == refused("currency")
    assert yahoo.read_history(
        "VOO", FIRST, TODAY, ok(chart([(at("2026-12-11T09:30"), 412.3)], currency=stated))
    ) == refused("currency")


# -- the day -----------------------------------------------------------------------------------------------------------


@pytest.mark.inv("INV-07")
@pytest.mark.parametrize(
    ("wall", "zone", "day"),
    [
        ("2026-12-11T20:00", NEW_YORK, FRIDAY),  # 01:00 on the 12th in UTC
        ("2026-12-11T08:00", "Asia/Tokyo", FRIDAY),  # 23:00 on the 10th in UTC
        ("2026-12-11T15:30", "Asia/Kolkata", FRIDAY),
        ("2026-12-11T12:00", "UTC", FRIDAY),
        ("2026-12-11T23:59", NEW_YORK, FRIDAY),
        ("2026-12-11T00:00", NEW_YORK, FRIDAY),
    ],
    ids=["new-york-evening", "tokyo-morning", "kolkata", "utc", "last-minute", "first-minute"],
)
def test_the_day_is_the_exchanges(wall: str, zone: str, day: date) -> None:
    read = quote(ok(chart(exchangeTimezoneName=zone, regularMarketTime=at(wall, zone))))
    assert read.price.day == day


@pytest.mark.inv("INV-07")
def test_a_past_day_uses_the_offset_of_that_day_not_todays() -> None:
    """Asked in winter (`gmtoffset` 0), a London summer day that starts at 23:00 UTC is still its own day."""
    summer = at("2026-07-01T00:00", "Europe/London")
    read = past(ok(chart([(summer, 1.27)], exchangeTimezoneName="Europe/London", gmtoffset=0)))
    assert [close.day for close in read.closes] == [date(2026, 7, 1)]


@pytest.mark.parametrize(
    "zone", [None, "", "Mars/Olympus", "America", "../../etc/passwd", "/etc/localtime", "A" * 300, "UTC\x00", 5]
)
def test_a_zone_not_stated_or_not_known_is_refused(zone: object) -> None:
    assert yahoo.read_latest("VOO", TODAY, ok(chart(exchangeTimezoneName=zone))) == refused("day")


@pytest.mark.parametrize("instant", [None, -(10**10), "1765486800", 1765486800.5, True, 10**12, 10**30])
def test_an_instant_not_stated_or_out_of_range_is_refused(instant: object) -> None:
    assert yahoo.read_latest("VOO", TODAY, ok(chart(regularMarketTime=instant))) == refused("day")


def test_a_name_of_many_parts_is_no_zone() -> None:
    """`ZoneInfo` would recurse once per part (round 1, S-F1)."""
    for zone in ("a/" * 300 + "b", "a/b/c/d", "A" * 33):
        assert yahoo.read_latest("VOO", TODAY, ok(chart(exchangeTimezoneName=zone))) == refused("day")
    summer = at("2026-07-01T12:00", "America/Argentina/Buenos_Aires")
    named = chart(exchangeTimezoneName="America/Argentina/Buenos_Aires", regularMarketTime=summer)
    assert quote(ok(named)).price.day == date(2026, 7, 1)


@pytest.mark.parametrize(("day", "why"), [("2026-12-13", None), ("2026-12-14", "later"), ("9999-01-01", "day")])
def test_a_latest_price_may_be_one_day_ahead_of_the_user_and_no_more(day: str, why: Why | None) -> None:
    """Round 1, V-F5: an exchange ahead of the user is already in tomorrow."""
    read = yahoo.read_latest("VOO", TODAY, ok(chart(regularMarketTime=at(f"{day}T09:30"))))
    assert read == refused(why) if why else isinstance(read, Quote)


# -- whose answer it is, and its shape ---------------------------------------------------------------------------------


def test_the_symbols_letter_case_does_not_matter() -> None:
    assert yahoo.read_latest("voo", TODAY, ok(chart())) == Quote(SourcePrice(FRIDAY, Decimal("412.3"), "USD"), 2, 0)


@pytest.mark.parametrize("named", [None, "VTI", "VOO.L", "", 5])
def test_an_answer_about_another_symbol_is_refused(named: object) -> None:
    assert yahoo.read_latest("VOO", TODAY, ok(chart(symbol=named))) == refused("changed")


def test_a_symbol_yahoo_does_not_know() -> None:
    error = '{"chart":{"result":null,"error":{"code":"Not Found","description":"<b>No data</b>"}}}'
    assert yahoo.read_latest("VOO", TODAY, raw(error, 404)) == refused("unknown")
    assert yahoo.read_latest("VOO", TODAY, raw(error, 200)) == refused("unknown")


@pytest.mark.parametrize(
    ("status", "why"),
    [
        (401, "refused"), (403, "refused"), (429, "refused"), (999, "refused"), (302, "refused"),
        (500, "down"), (503, "down"), (408, "down"), (400, "changed"), (404, "changed"), (204, "changed"),
    ],
)  # fmt: skip
def test_a_status_is_read_before_the_body(status: int, why: Why) -> None:
    """A good body under another status gives no price."""
    body = ok(chart([(at("2026-12-11T09:30"), 412.3)])).body
    assert yahoo.read_latest("VOO", TODAY, HttpAnswer(status, body)) == refused(why)
    assert yahoo.read_history("VOO", FIRST, TODAY, HttpAnswer(status, body)) == refused(why)


@pytest.mark.parametrize(
    "body",
    [b"", b"<html>Will be right back</html>", b"[]", b"null", b"{}", b'{"chart":{"result":[]}}', b"\xff\xfe{",
     b'{"chart":{"result":[{}]}}', b'{"chart":{"result":{}}}', b"[" * 200_000, b"9" * 5000],
    ids=["empty", "html", "list", "null", "object", "no-result", "not-utf8", "no-meta", "result-object", "deep",
         "long-int"],
)  # fmt: skip
def test_an_answer_of_another_shape_is_refused(body: bytes) -> None:
    assert yahoo.read_latest("VOO", TODAY, HttpAnswer(200, body)) == refused("changed")
    assert yahoo.read_history("VOO", FIRST, TODAY, HttpAnswer(200, body)) == refused("changed")


def test_two_results_are_refused() -> None:
    answer = chart()
    inner = answer["chart"]
    assert isinstance(inner, dict)
    inner["result"] = [*inner["result"], *inner["result"]]
    assert yahoo.read_latest("VOO", TODAY, ok(answer)) == refused("changed")


def test_no_latest_price() -> None:
    assert yahoo.read_latest("VOO", TODAY, ok(chart(regularMarketPrice=None))) == refused("no_price")


# -- past prices -------------------------------------------------------------------------------------------------------


def test_closes_oldest_first_with_their_days() -> None:
    read = past(ok(chart([(at("2026-12-11T09:30"), 412.3), (at("2026-12-10T09:30"), 410.05)])))
    assert read == History(
        closes=(
            SourcePrice(date(2026, 12, 10), Decimal("410.05"), "USD"),
            SourcePrice(FRIDAY, Decimal("412.3"), "USD"),
        ),
        restated=(),
        splits=(),
        decimals=2,
        unread=0,
    )


def test_only_the_days_asked_for_both_ends_in() -> None:
    days = ["2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"]
    bars = [(at(f"{day}T09:30"), 400.0 + i) for i, day in enumerate(days)]
    read = past(ok(chart(bars)), date(2026, 12, 9), date(2026, 12, 10))
    assert [close.day.isoformat() for close in read.closes] == days[1:3]


def test_a_day_with_no_close_has_no_price() -> None:
    """Never the day before's."""
    read = past(ok(chart([(at("2026-12-10T09:30"), 410.05), (at("2026-12-11T09:30"), None)])))
    assert [close.day for close in read.closes] == [date(2026, 12, 10)]


@pytest.mark.parametrize("order", [(0, 1), (1, 0)], ids=["live-last", "live-first"])
def test_of_two_bars_of_one_day_the_later_counts(order: tuple[int, int]) -> None:
    bars = [(at("2026-12-11T09:30"), 411.0), (at("2026-12-11T14:05"), 412.3)]
    read = past(ok(chart([bars[i] for i in order])))
    assert [close.number for close in read.closes] == [Decimal("412.3")]


def test_no_price_in_the_days_asked_for() -> None:
    assert yahoo.read_history("VOO", FIRST, TODAY, ok(chart())) == refused("no_price")
    outside = ok(chart([(at("2025-12-11T09:30"), 400.0)]))
    assert yahoo.read_history("VOO", FIRST, TODAY, outside) == refused("no_price")


GOOD = (at("2026-12-10T09:30"), 410.05)
UNUSABLE = [
    (at("2026-12-11T09:30"), 0), (at("2026-12-11T09:30"), -1.5), (at("2026-12-11T09:30"), "412.3"), (None, 412.3),
    (10**12, 412.3), (at("2026-12-14T09:30"), 412.3),
]  # fmt: skip


@pytest.mark.parametrize("bar", UNUSABLE, ids=["zero", "negative", "text", "no-instant", "no-date", "after-tomorrow"])
def test_a_bar_that_cannot_be_read_is_left_out_and_counted(bar: tuple[object, object]) -> None:
    """Round 1, V-F2 and V-F5: one bad bar no longer costs the whole history; none that can be read still does."""
    read = past(ok(chart([GOOD, bar])))
    assert ([str(close.number) for close in read.closes], read.unread) == (["410.05"], 1)
    assert yahoo.read_history("VOO", FIRST, TODAY, ok(chart([bar]))) == refused("changed")


def test_a_bad_bar_beside_a_good_one_out_of_range_is_no_price() -> None:
    """The answer was read; it only has nothing for the days asked for."""
    bars = [(at("2025-12-11T09:30"), 400.0), (at("2026-12-11T09:30"), 0)]
    assert yahoo.read_history("VOO", FIRST, TODAY, ok(chart(bars))) == refused("no_price")


def test_every_bar_left_out_is_counted_and_a_day_with_no_close_is_not() -> None:
    """Round 2, V2-F2."""
    bars = [GOOD, (at("2026-12-08T09:30"), 0), (at("2026-12-09T09:30"), None), (at("2026-12-11T09:30"), 0)]
    assert past(ok(chart(bars))).unread == 2


@pytest.mark.inv("INV-07")
def test_the_floor_of_1900() -> None:
    """Round 2, V2-F2: the first instant of 1900 is read, the one before it is not."""
    floor = at("1900-01-01T00:00", "UTC")
    read = past(ok(chart([(floor, 1.5), GOOD], exchangeTimezoneName="UTC")), date(1899, 1, 1))
    assert (read.closes[0].day, read.unread) == (date(1900, 1, 1), 0)
    read = past(ok(chart([(floor - 1, 1.5), GOOD], exchangeTimezoneName="UTC")), date(1899, 1, 1))
    assert (len(read.closes), read.unread) == (1, 1)


def test_a_close_for_tomorrow_is_read_and_not_asked_for() -> None:
    read = past(ok(chart([GOOD, (at("2026-12-13T09:30"), 412.3)])))
    assert ([close.day.day for close in read.closes], read.unread) == ([10], 0)


@pytest.mark.parametrize("later", [False, True], ids=["alone", "with-a-later-bar"])
def test_two_closes_for_one_instant_are_refused_and_the_same_one_twice_is_not(later: bool) -> None:
    """Round 1, V-F4: nothing says which is right, whatever their order."""
    stamp = at("2026-12-11T09:30")
    more = [(at("2026-12-11T14:05"), 413.0)] if later else []
    for pair in ((411.0, 412.3), (412.3, 411.0)):
        bars = [(stamp, pair[0]), *more, (stamp, pair[1])]
        assert yahoo.read_history("VOO", FIRST, TODAY, ok(chart(bars))) == refused("changed")
    assert len(past(ok(chart([(stamp, 412.3), (stamp, 412.3)]))).closes) == 1


@pytest.mark.inv("INV-07")
def test_a_history_reaches_before_1970() -> None:
    """Round 1, V-F6."""
    first = date(1962, 1, 2)
    read = past(ok(chart([(at("1962-01-02T10:00"), 1.5), (at("1969-12-31T10:00"), 2.5), GOOD])), first)
    assert ([close.day for close in read.closes][:2], read.unread) == ([first, date(1969, 12, 31)], 0)


def test_lists_that_do_not_match_are_refused() -> None:
    """A close paired with another day's instant would be a wrong price."""
    answer = chart([(at("2026-12-10T09:30"), 410.05), (at("2026-12-11T09:30"), 412.3)])
    for closes in (b"[410.05]", b"[410.05, 412.3, 413.0]"):
        text = ok(answer).body.replace(b"[410.05, 412.3]", closes)
        assert text != ok(answer).body
        assert yahoo.read_history("VOO", FIRST, TODAY, HttpAnswer(200, text)) == refused("changed")


@pytest.mark.parametrize(("rows", "why"), [(20_000, None), (20_001, "too_large")])
def test_the_row_cap(rows: int, why: Why | None) -> None:
    read = yahoo.read_history(
        "VOO", FIRST, TODAY, ok(chart([(at("2026-12-11T09:30") + i, 412.3) for i in range(rows)]))
    )
    assert read == refused(why) if why else isinstance(read, History)


# -- splits ------------------------------------------------------------------------------------------------------------


def split(day: str, numerator: object = 4, denominator: object = 1) -> dict[str, object]:
    return {"date": at(f"{day}T09:30"), "numerator": numerator, "denominator": denominator, "splitRatio": "4:1"}


def test_closes_before_a_split_are_never_the_prices_of_their_days() -> None:
    """ADR-0030, "history unadjusted": a share at 400.00 before a 4-for-1 split reads 100.00 on that day."""
    bars = [(at(f"2026-06-{day:02}T09:30"), close) for day, close in ((9, 100.0), (10, 101.0), (11, 102.0))]
    read = past(ok(chart(bars, [split("2026-06-10")])))
    assert [(c.day.day, c.number) for c in read.closes] == [(10, Decimal("101.0")), (11, Decimal("102.0"))]
    assert [(c.day.day, c.number) for c in read.restated] == [(9, Decimal("100.0"))]
    assert read.splits == (yahoo.Split(date(2026, 6, 10), Decimal(4), Decimal(1)),)


def test_the_last_of_several_splits_decides() -> None:
    bars = [(at(f"2026-06-{day:02}T09:30"), 100.0) for day in (9, 10, 11, 12)]
    read = past(ok(chart(bars, [split("2026-06-12"), split("2026-06-10")])))
    assert ([c.day.day for c in read.restated], [c.day.day for c in read.closes]) == ([9, 10, 11], [12])
    assert [s.day.day for s in read.splits] == [10, 12]


@pytest.mark.parametrize("bad", [split("2026-06-10", 0), split("2026-06-10", 4, None), {"date": "June"}, {}])
def test_a_split_that_cannot_be_read_refuses_the_history(bad: dict[str, object]) -> None:
    answer = chart([(at("2026-06-09T09:30"), 100.0)], [{"date": 1} | bad])
    assert yahoo.read_history("VOO", FIRST, TODAY, ok(answer)) == refused("changed")


@pytest.mark.parametrize(
    "events",
    [[{"splits": {}}], "x", 5, {"splits": None}, {"splits": []}, {"split": {"1": {}}}, {"dividends": {}, "x": {}}],
    ids=["list", "text", "number", "null-splits", "splits-list", "other-name", "unknown-beside"],
)
def test_events_of_another_shape_are_never_read_as_no_splits(events: object) -> None:
    """Round 1, V-F3."""
    assert yahoo.read_history("VOO", FIRST, TODAY, ok(with_events(events))) == refused("changed")


@pytest.mark.parametrize("events", [None, {}, {"splits": {}}, {"dividends": {"1": {}}}, {"capitalGains": {"1": {}}}])
def test_an_answer_with_no_splits(events: object) -> None:
    read = past(ok(with_events(events)))
    assert (len(read.closes), read.restated, read.splits) == (1, (), ())


def with_events(events: object) -> dict[str, object]:
    answer = chart([GOOD])
    inner = answer["chart"]
    assert isinstance(inner, dict)
    inner["result"][0]["events"] = events
    return answer


def test_a_split_dated_tomorrow_is_read() -> None:
    """Round 2, V2-F2: the same day of slack as a price's."""
    read = past(ok(chart([GOOD], [split("2026-12-13")])))
    assert ([s.day for s in read.splits], len(read.closes), len(read.restated)) == ([date(2026, 12, 13)], 0, 1)


def test_a_split_dated_after_tomorrow_refuses_the_history() -> None:
    assert yahoo.read_history("VOO", FIRST, TODAY, ok(chart([GOOD], [split("2026-12-14")]))) == refused("changed")


def test_splits_count_towards_the_row_cap() -> None:
    """Round 1, S-F6."""
    start = at("2026-06-10T09:30")
    many = [{"date": start + i, "numerator": 4, "denominator": 1} for i in range(20_000)]
    assert yahoo.read_history("VOO", FIRST, TODAY, ok(chart([GOOD], many))) == refused("too_large")
    assert len(past(ok(chart([GOOD], many[1:]))).splits) == 19_999
