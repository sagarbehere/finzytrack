"""The table of price sources, the symbols they take and the refusals' words (I-investments B.5, §3, §6; ADR-0026)."""

from __future__ import annotations

from datetime import date
from typing import get_args

import pytest

from app.platform.http import HttpGet
from app.prices.core import mfapi, yahoo
from app.prices.core.answers import Refused, Why, find_words, words
from app.prices.core.sources import AMFI, SOURCES, YAHOO, Route, route

pytestmark = pytest.mark.cap("CAP-PRICE-UPDATE")


@pytest.mark.parametrize(
    "symbol", ["VOO", "voo", "BRK-B", "^GSPC", "INR=X", "RELIANCE.NS", "M&M.NS", "500325.BO", "x" * 32]
)
def test_an_exchange_symbol_goes_to_yahoo_as_written(symbol: str) -> None:
    assert route(symbol) == route(f" {symbol} ") == Route(YAHOO, symbol)


@pytest.mark.parametrize("symbol", ["amfi:122639", "AMFI:122639", "AMFI: 122639 "])
def test_a_scheme_code_goes_to_mfapi(symbol: str) -> None:
    assert route(symbol) == Route(AMFI, "122639")


@pytest.mark.parametrize(
    "symbol",
    ["", " ", ".", "..", "../v7/quote", "VOO/..", "VOO?x=1", "VOO#x", "VOO%2F", "VO O", "VOO\n1", "VOÖ", "x" * 33,
     "Assets:US:Fidelity", "me@example.test", "https://example.test", "USD:yahoo/VOO", "amfi:", "amfi:12a", "amfi:-1",
     "amfi:" + "1" * 11, "amfi:١٢"],
)  # fmt: skip
def test_text_that_is_no_symbol_is_refused_unsent(symbol: str) -> None:
    assert route(symbol) == Refused("symbol_form")


def test_a_symbol_adds_no_segment_and_no_field_to_the_address() -> None:
    assert yahoo.latest_request("M&M=X").url.split("/chart/")[1] == "M%26M%3DX?range=1d&interval=1d"


def test_every_request_goes_to_its_sources_host() -> None:
    first, today = date(2026, 1, 1), date(2026, 12, 12)
    assert {yahoo.latest_request("VOO").host, yahoo.history_request("VOO", first, today).host} == {YAHOO.host}
    search = mfapi.search_request("lotus")
    assert isinstance(search, HttpGet)
    assert {search.host, mfapi.latest_request("1").host, mfapi.history_request("1").host} == {AMFI.host}
    assert (YAHOO.host, AMFI.host) == ("query1.finance.yahoo.com", "api.mfapi.in")


def test_the_table_describes_every_source() -> None:
    assert [(source.id, source.version) for source in SOURCES] == [("yahoo", 1), ("amfi", 1)]
    assert all(source.sends and source.description and source.symbol for source in SOURCES)


@pytest.mark.parametrize("why", get_args(Why.__value__))
def test_a_refusal_says_what_happened_that_nothing_changed_and_what_to_do(why: Why) -> None:
    label = None if why in ("symbol_form", "text_form") else "mfapi.in"
    for text in (words(Refused(why, label)), find_words(Refused(why, label))):
        what, step = text.split(" Nothing was changed. ")
        assert what.endswith(".")
        assert step.endswith(".") or step.endswith("…")
        assert label is None or label in what
        assert len(text) <= 200


def test_find_by_fund_names_words_are_the_designs() -> None:
    """[V7UX-7]."""
    assert find_words(Refused("unreachable", "mfapi.in")) == (
        "Could not reach mfapi.in. Nothing was changed. Type the AMFI scheme code from your statement."
    )
    assert words(Refused("unreachable", "Yahoo Finance")) == (
        "Could not reach Yahoo Finance. Nothing was changed. Try again later."
    )
