"""The look-ups over the port (I-investments B.2 `prices.suggest_symbols`, B.5, [T1], [PAR-2.3], [V7UX-6])."""

from __future__ import annotations

import inspect
import subprocess
import sys
import threading
import time
from datetime import date
from decimal import Decimal
from typing import override

import pytest

from app.main import REGISTRY
from app.platform.http import HttpAnswer, HttpFailed, HttpGet, HttpWhy
from app.prices import lookups
from app.prices.core.answers import Quote, Refused, SourcePrice, Why
from app.prices.core.yahoo import History, history_request, latest_request
from tests.prices.fake_http import FakeHttp, at, chart, navs, ok, raw

SEARCH = "https://api.mfapi.in/mf/search?q=lotus"
MF = "https://api.mfapi.in/mf"
DAY = date(2026, 11, 30)
TODAY = date(2026, 12, 12)


def schemes(count: int) -> HttpAnswer:
    return ok([{"schemeCode": 1000 + i, "schemeName": f"Lotus {i}"} for i in range(count)])


# -- one symbol --------------------------------------------------------------------------------------------------------


@pytest.mark.cap("CAP-PRICE-UPDATE")
def test_T1_a_symbol_yahoo_refuses_fails_alone() -> None:
    http = FakeHttp(
        {
            latest_request("XYZ").url: raw("Too Many Requests", 429),
            latest_request("VOO").url: ok(chart()),
            f"{MF}/120503/latest": navs(120503, ("11-12-2026", "90.35460")),
        }
    )
    assert [lookups.latest(http, symbol, TODAY) for symbol in ("XYZ", "VOO", "amfi:120503", "no symbol")] == [
        Refused("refused", "Yahoo Finance"),
        Quote(SourcePrice(date(2026, 12, 11), Decimal("412.3"), "USD"), 2, 0),
        Quote(SourcePrice(date(2026, 12, 11), Decimal("90.35460"), "INR"), None, 0),
        Refused("symbol_form"),
    ]
    assert len(http.asked) == 3  # the text that is no symbol was never sent


@pytest.mark.cap("CAP-PRICE-UPDATE")
@pytest.mark.parametrize(
    ("failure", "why"),
    [("unreachable", "unreachable"), ("timed_out", "timed_out"), ("too_large", "too_large"), ("bad_answer", "changed")],
)
def test_a_request_with_no_whole_answer_says_why(failure: HttpWhy, why: Why) -> None:
    http = FakeHttp({latest_request("VOO").url: failure, f"{MF}/7/latest": failure})
    assert lookups.latest(http, "VOO", TODAY) == Refused(why, "Yahoo Finance")
    assert lookups.latest(http, "amfi:7", TODAY) == Refused(why, "mfapi.in")


@pytest.mark.cap("CAP-PRICE-UPDATE")
def test_history_from_either_source() -> None:
    first, today = date(2026, 12, 10), date(2026, 12, 12)
    http = FakeHttp(
        {
            history_request("VOO", first, today).url: ok(chart([(at("2026-12-11T09:30"), 412.3)])),
            f"{MF}/7": navs(
                7, ("09-12-2026", "1.1"), ("10-12-2026", "1.2"), ("12-12-2026", "1.3"), ("13-12-2026", "2")
            ),
        }
    )
    shares, fund = lookups.history(http, "VOO", first, today), lookups.history(http, "amfi:7", first, today)
    assert isinstance(shares, History)
    assert isinstance(fund, History)
    assert [str(price.number) for price in shares.closes] == ["412.3"]
    assert [str(price.number) for price in fund.closes] == ["1.2", "1.3"]
    assert lookups.history(http, "amfi:7", date(2027, 1, 1), date(2027, 1, 2)) == Refused("no_price", "mfapi.in")
    assert lookups.history(http, "a b", first, today) == Refused("symbol_form")


# -- Find by fund name -------------------------------------------------------------------------------------------------


@pytest.mark.cap("CAP-INV-AMFI-FINDER")
def test_each_scheme_with_its_latest_nav_and_its_date() -> None:
    http = FakeHttp(
        {
            SEARCH: schemes(2),
            f"{MF}/1000/latest": navs(1000, ("11-12-2026", "2835.6120")),
            f"{MF}/1001/latest": navs(1001, ("30-11-2023", "11.00")),
        }
    )
    found = lookups.suggest_schemes(http, " lotus ", TODAY)
    assert isinstance(found, lookups.Suggestions)
    assert found.matched == 2
    assert [(s.code, s.name.text, s.nav, s.nav_on, s.refused) for s in found.schemes] == [
        ("1000", "Lotus 0", SourcePrice(date(2026, 12, 11), Decimal("2835.6120"), "INR"), None, None),
        ("1001", "Lotus 1", SourcePrice(date(2023, 11, 30), Decimal("11.00"), "INR"), None, None),
    ]


@pytest.mark.cap("CAP-INV-AMFI-FINDER")
def test_the_nav_on_the_last_price_date_and_the_date_never_sent() -> None:
    """[V7UX-6]; the brief's "What leaves the machine"."""
    http = FakeHttp(
        {
            SEARCH: schemes(2),
            f"{MF}/1000": navs(1000, ("11-12-2026", "2840.1"), ("30-11-2026", "2835.6120")),
            f"{MF}/1001": navs(1001, ("11-12-2026", "11.2"), ("27-11-2026", "11.0")),
        }
    )
    found = lookups.suggest_schemes(http, "lotus", TODAY, DAY)
    assert isinstance(found, lookups.Suggestions)
    assert [s.nav_on for s in found.schemes] == [SourcePrice(DAY, Decimal("2835.6120"), "INR"), None]
    assert [s.nav.day.day for s in found.schemes if s.nav] == [11, 11]
    assert sorted(http.asked) == [f"{MF}/1000", f"{MF}/1001", SEARCH]


@pytest.mark.cap("CAP-INV-AMFI-FINDER")
def test_at_most_twenty_schemes_are_looked_up_and_the_count_says_how_many_matched() -> None:
    answers: dict[str, HttpAnswer | HttpWhy] = {SEARCH: schemes(21)}
    answers |= {f"{MF}/{1000 + i}/latest": navs(1000 + i, ("11-12-2026", "1.5")) for i in range(21)}
    http = FakeHttp(answers)
    found = lookups.suggest_schemes(http, "lotus", TODAY)
    assert isinstance(found, lookups.Suggestions)
    assert (len(found.schemes), found.matched, len(http.asked)) == (20, 21, 21)
    assert [s.code for s in found.schemes] == [str(1000 + i) for i in range(20)]


@pytest.mark.cap("CAP-INV-AMFI-FINDER")
def test_one_scheme_that_fails_leaves_the_others() -> None:
    http = FakeHttp(
        {
            SEARCH: schemes(2),
            f"{MF}/1000/latest": raw("<html>"),
            f"{MF}/1001/latest": navs(1001, ("11-12-2026", "1.5")),
        }
    )
    found = lookups.suggest_schemes(http, "lotus", TODAY)
    assert isinstance(found, lookups.Suggestions)
    assert [(s.nav is None, s.refused) for s in found.schemes] == [
        (True, Refused("changed", "mfapi.in")),
        (False, None),
    ]


NO_ANSWER: list[HttpAnswer | HttpWhy] = ["unreachable", "timed_out", raw("", 503), raw("", 429), raw("", 301)]


@pytest.mark.cap("CAP-INV-AMFI-FINDER")
@pytest.mark.parametrize("failure", NO_ANSWER, ids=["unreachable", "timed-out", "503", "429", "301"])
def test_T1_schemes_that_fail_leave_the_others(failure: HttpAnswer | HttpWhy) -> None:
    """Round 1, V-F1: a few schemes' failures, wherever they stand, are theirs alone."""
    for bad in ({0}, {0, 1, 2}, {4, 9, 14, 19}):
        answers: dict[str, HttpAnswer | HttpWhy] = {
            f"{MF}/{1000 + i}/latest": failure if i in bad else navs(1000 + i, ("11-12-2026", "1.5")) for i in range(20)
        }
        found = lookups.suggest_schemes(FakeHttp({SEARCH: schemes(20), **answers}), "lotus", TODAY)
        assert isinstance(found, lookups.Suggestions)
        assert {i for i, scheme in enumerate(found.schemes) if scheme.refused} == bad


@pytest.mark.cap("CAP-INV-AMFI-FINDER")
def test_failures_beside_a_slow_good_answer_stop_nothing() -> None:
    """Fix round 2, V2-F1: 0, 1, 2, 4, 5 and 6 fail at once while 3, a good one, is still under way (six, so the three
    free threads meet failures alone before any good answer, whichever runs first; V3-F1)."""
    bad = {0, 1, 2, 4, 5, 6}
    answers: dict[str, HttpAnswer | HttpWhy] = {
        f"{MF}/{1000 + i}/latest": raw("", 503) if i in bad else navs(1000 + i, ("11-12-2026", "1.5"))
        for i in range(20)
    }
    last_asked = threading.Event()

    class SlowThird(FakeHttp):
        @override
        def get(self, request: HttpGet) -> HttpAnswer:
            if request.url == f"{MF}/1019/latest":
                last_asked.set()
            if request.url == f"{MF}/1003/latest":
                last_asked.wait(5)  # answers once the last scheme was asked; the five seconds pass only in a failure
            return super().get(request)

    found = lookups.suggest_schemes(SlowThird({SEARCH: schemes(20), **answers}), "lotus", TODAY)
    assert isinstance(found, lookups.Suggestions)
    assert {i for i, scheme in enumerate(found.schemes) if scheme.refused} == bad
    assert all(scheme.nav for i, scheme in enumerate(found.schemes) if i not in bad)


@pytest.mark.cap("CAP-INV-AMFI-FINDER")
def test_twenty_failures_are_all_asked_and_each_says_its_own_cause() -> None:
    whys: list[Why] = ["unreachable", "timed_out", "down", "refused", "refused"]
    answers: dict[str, HttpAnswer | HttpWhy] = {f"{MF}/{1000 + i}/latest": NO_ANSWER[i % 5] for i in range(20)}
    http = FakeHttp({SEARCH: schemes(20), **answers})
    found = lookups.suggest_schemes(http, "lotus", TODAY)
    assert isinstance(found, lookups.Suggestions)
    assert [scheme.refused for scheme in found.schemes] == [Refused(whys[i % 5], "mfapi.in") for i in range(20)]
    assert len(http.asked) == 21


class HangingHttp:
    """A search that takes `search` seconds, then a service that answers no scheme: requests under way together use up
    their waits together, on this fake's own clock. No real second passes."""

    def __init__(self, search: float) -> None:
        self.now = 100.0
        self.waits: list[float] = []
        self._search = search
        self._together = threading.Barrier(lookups.AT_ONCE, action=self._pass)

    def monotonic(self) -> float:
        return self.now

    def _pass(self) -> None:
        self.now += self.waits[-1]

    def get(self, request: HttpGet) -> HttpAnswer:
        self.waits.append(request.wait)
        if request.url == SEARCH:
            self.now += self._search
            return schemes(20)
        self._together.wait(30)
        raise HttpFailed("timed_out")


@pytest.mark.cap("CAP-INV-AMFI-FINDER")
@pytest.mark.parametrize(
    ("search", "waits"),
    [
        (0.0, [15.0] * 9),
        (5.0, [15.0] * 5 + [10.0] * 4),
        (20.0, [15.0] + [10.0] * 4),
        (26.0, [15.0] + [4.0] * 4),
        (30.0, [15.0]),
    ],
)
def test_the_whole_search_ends_at_its_one_deadline(search: float, waits: list[float]) -> None:
    """Owner, 2026-12-31: "Drop the guess and use one time limit". Each request waits 15 s or what is left of 30."""
    http = HangingHttp(search)
    found = lookups.suggest_schemes(http, "lotus", TODAY, monotonic=http.monotonic)
    assert isinstance(found, lookups.Suggestions)
    assert (http.waits, http.now) == (waits, 130.0)
    assert [scheme.refused for scheme in found.schemes] == [Refused("timed_out", "mfapi.in")] * 20
    assert not [thread for thread in threading.enumerate() if thread.name.startswith("find-scheme")]


@pytest.mark.cap("CAP-INV-AMFI-FINDER")
def test_an_answer_that_came_by_the_deadline_is_kept() -> None:
    """V3-F2: the names at 29 s, the one scheme's NAV at 30 s exactly."""
    now = 100.0

    class LateHttp(FakeHttp):
        @override
        def get(self, request: HttpGet) -> HttpAnswer:
            nonlocal now
            now += 29.0 if request.url == SEARCH else 1.0
            return super().get(request)

    http = LateHttp({SEARCH: schemes(1), f"{MF}/1000/latest": navs(1000, ("11-12-2026", "1.5"))})
    found = lookups.suggest_schemes(http, "lotus", TODAY, monotonic=lambda: now)
    assert isinstance(found, lookups.Suggestions)
    [scheme] = found.schemes
    assert now == 130.0
    assert scheme.nav
    assert scheme.refused is None


def test_the_deadline_is_kept_by_a_clock_that_never_jumps() -> None:
    """V3-F2: wall time can be set back or forward during a search."""
    assert inspect.signature(lookups.suggest_schemes).parameters["monotonic"].default is time.monotonic


@pytest.mark.cap("CAP-PRICE-UPDATE")
def test_the_count_of_rows_left_out_is_carried() -> None:
    """Round 1, V-F8."""
    first = date(2026, 12, 1)
    bars = [(at("2026-12-10T09:30"), 410.0), (at("2026-12-11T09:30"), 0)]
    bad_and_good = navs(7, ("11-12-2026", "N.A."), ("31-12-9999", "5"), ("10-12-2026", "1.2"))
    http = FakeHttp(
        {
            history_request("VOO", first, TODAY).url: ok(chart(bars)),
            f"{MF}/7": bad_and_good,
            f"{MF}/7/latest": bad_and_good,
        }
    )
    shares, fund = lookups.history(http, "VOO", first, TODAY), lookups.history(http, "amfi:7", first, TODAY)
    now = lookups.latest(http, "amfi:7", TODAY)
    assert isinstance(shares, History)
    assert isinstance(fund, History)
    assert isinstance(now, Quote)
    assert (shares.unread, fund.unread, now.unread) == (1, 2, 2)


@pytest.mark.cap("CAP-PRICE-UPDATE")
@pytest.mark.inv("INV-07")
def test_every_look_up_hands_the_users_day_to_the_reader() -> None:
    """Round 2, V2-F2: tomorrow is read and the day after is not, by each look-up."""
    tomorrow, after = ("13-12-2026", "1.3"), ("14-12-2026", "1.4")
    http = FakeHttp(
        {
            latest_request("VOO").url: ok(chart(regularMarketTime=at("2026-12-13T09:30"))),
            latest_request("VTI").url: ok(chart(symbol="VTI", regularMarketTime=at("2026-12-14T09:30"))),
            SEARCH: schemes(1),
            f"{MF}/1000/latest": navs(1000, tomorrow, after),
        }
    )
    share, fund = lookups.latest(http, "VOO", TODAY), lookups.latest(http, "amfi:1000", TODAY)
    assert isinstance(share, Quote)
    assert isinstance(fund, Quote)
    assert (share.price.day, share.unread) == (date(2026, 12, 13), 0)
    assert lookups.latest(http, "VTI", TODAY) == Refused("later", "Yahoo Finance")
    assert (str(fund.price.number), fund.unread) == ("1.3", 1)
    found = lookups.suggest_schemes(http, "lotus", TODAY)
    assert isinstance(found, lookups.Suggestions)
    assert [str(scheme.nav.number) for scheme in found.schemes if scheme.nav] == ["1.3"]


@pytest.mark.cap("CAP-INV-AMFI-FINDER")
def test_answers_that_cannot_be_read_do_not_stop_the_search() -> None:
    """Round 2, V2-F2: a service that answers is not down, whatever it answers."""
    answers: dict[str, HttpAnswer | HttpWhy] = {f"{MF}/{1000 + i}/latest": raw("<html>") for i in range(20)}
    http = FakeHttp({SEARCH: schemes(20), **answers})
    found = lookups.suggest_schemes(http, "lotus", TODAY)
    assert isinstance(found, lookups.Suggestions)
    assert {scheme.refused for scheme in found.schemes} == {Refused("changed", "mfapi.in")}
    assert len(http.asked) == 21


@pytest.mark.cap("CAP-INV-AMFI-FINDER")
def test_a_search_that_fails_or_finds_nothing() -> None:
    assert lookups.suggest_schemes(FakeHttp({SEARCH: "unreachable"}), "lotus", TODAY) == Refused(
        "unreachable", "mfapi.in"
    )
    assert lookups.suggest_schemes(FakeHttp({SEARCH: raw("{}")}), "lotus", TODAY) == Refused("changed", "mfapi.in")
    assert lookups.suggest_schemes(FakeHttp({SEARCH: ok([])}), "lotus", TODAY) == lookups.Suggestions((), 0)
    unsent = FakeHttp({})
    assert lookups.suggest_schemes(unsent, "\n", TODAY) == Refused("text_form")
    assert unsent.asked == []


# -- not offered, and what the sidecar never imports -------------------------------------------------------------------


def test_no_operation_reaches_a_price_source_before_the_consent() -> None:
    """[T12]: Find sends the typed text "under the consent", which I-investments P6 builds; P6 replaces this test with
    its `CONSENT_NEEDED` ones when it adds `prices.*`."""
    assert [op.name for op in REGISTRY.ops if op.name.startswith("prices.")] == []


def test_T1_the_price_clients_import_neither_beanprice_nor_beancount() -> None:
    code = (
        "import sys, app.prices.lookups, app.platform.adapters.http\n"
        "print([m for m in sys.modules if m.split('.')[0] in ('beanprice', 'beancount', 'requests')])"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, timeout=120)  # noqa: S603 (this interpreter, a constant)
    assert done.stdout.strip() == "[]"
