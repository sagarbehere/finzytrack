"""mfapi.in's requests and reader (I-investments B.5, [T10], [PAR-2.3]; the brief of S3008). Every answer is invented,
in the shape v0.3 read (`amfi_source.py`)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.domain.text import UntrustedText
from app.platform.http import HttpAnswer, HttpGet
from app.prices.core import mfapi
from app.prices.core.answers import Refused, SourcePrice, Why
from app.prices.core.mfapi import Navs, Scheme
from tests.prices.fake_http import navs, ok, raw

pytestmark = pytest.mark.cap("CAP-INV-AMFI-FINDER")

CODE = 120503
TODAY = date(2026, 12, 12)


def read(answer: HttpAnswer, code: str = "120503") -> Navs:
    found = mfapi.read_navs(code, TODAY, answer)
    assert isinstance(found, Navs), found
    return found


def refused(why: Why) -> Refused:
    return Refused(why, "mfapi.in")


# -- what is asked for -------------------------------------------------------------------------------------------------


def test_the_addresses_carry_the_code_and_no_date() -> None:
    assert mfapi.latest_request("120503").url == "https://api.mfapi.in/mf/120503/latest"
    assert mfapi.history_request("120503").url == "https://api.mfapi.in/mf/120503"


def test_a_search_carries_the_text_typed_and_nothing_else() -> None:
    asked = mfapi.search_request("  parag & flexi/é#?q=1 ")
    assert isinstance(asked, HttpGet)
    assert asked.url == "https://api.mfapi.in/mf/search?q=parag%20%26%20flexi%2F%C3%A9%23%3Fq%3D1"


@pytest.mark.parametrize("text", ["a", "x" * 100, f"  {'x' * 100}  "], ids=["one", "100", "100-and-spaces"])
def test_a_text_within_the_cap_is_asked(text: str) -> None:
    assert isinstance(mfapi.search_request(text), HttpGet)


@pytest.mark.parametrize(
    "text",
    ["", "   ", "x" * 101, "a\nb", "a\x00b", "a\u202eb", "a\ud800b"],
    ids=["empty", "spaces", "101", "line-break", "nul", "bidi", "surrogate"],
)
def test_a_text_that_is_no_fund_name_is_refused_unsent(text: str) -> None:
    assert mfapi.search_request(text) == Refused("text_form")


# -- NAVs --------------------------------------------------------------------------------------------------------------


@pytest.mark.inv("INV-06")
@pytest.mark.parametrize("written", ["90.35460", "2835.6120", "0.00000", "7", "10.0", "1" * 25])
def test_T10_an_nav_keeps_its_text(written: str) -> None:
    latest = read(navs(CODE, ("19-10-2026", written))).latest
    assert (str(latest.number), latest.currency) == (written, "INR")


def test_the_date_is_day_month_year() -> None:
    assert read(navs(CODE, ("03-04-2026", "9.5"))).latest.day == date(2026, 4, 3)


def test_the_latest_is_the_newest_day_wherever_it_stands() -> None:
    found = read(navs(CODE, ("16-10-2026", "89.1"), ("19-10-2026", "90.3"), ("17-10-2026", "89.9")))
    assert found.latest == SourcePrice(date(2026, 10, 19), Decimal("90.3"), "INR")
    assert [price.day.day for price in found.prices] == [16, 17, 19]


def test_the_nav_of_a_day_is_that_very_days() -> None:
    found = read(navs(CODE, ("16-10-2026", "89.1"), ("19-10-2026", "90.3")))
    assert found.on(date(2026, 10, 16)) == SourcePrice(date(2026, 10, 16), Decimal("89.1"), "INR")
    assert found.on(date(2026, 10, 17)) is None  # a Saturday: never Friday's


BAD_ROWS: list[tuple[str, object]] = [
    ("2026-10-19", "90.3"), ("19/10/2026", "90.3"), ("31-02-2026", "90.3"), ("1-1-2026", "90.3"), ("", "90.3"),
    ("19-10-2026", "N.A."), ("19-10-2026", "-1.5"), ("19-10-2026", "1,000.5"), ("19-10-2026", "1e3"),
    ("19-10-2026", ""), ("19-10-2026", " 90.3"), ("19-10-2026", "90.3\n"), ("19-10-2026", "٩٠"),
    ("19-10-2026", 90.3), ("19-10-2026", None), ("19-10-2026", "1" * 26), ("19-10-2026", "-0.0"), ("19-10-2026", "1."),
    ("19-10-2026\n", "90.3"),
]  # fmt: skip


@pytest.mark.parametrize("row", BAD_ROWS, ids=[str(i) for i in range(len(BAD_ROWS))])
def test_a_row_that_cannot_be_read_is_left_out_and_counted(row: tuple[str, object]) -> None:
    found = read(navs(CODE, row, ("16-10-2026", "89.1")))
    assert ([price.day.day for price in found.prices], found.unread) == ([16], 1)
    assert mfapi.read_navs("120503", TODAY, navs(CODE, row)) == refused("changed")  # none can be read


@pytest.mark.parametrize("day", ["14-12-2026", "31-12-9999"])
def test_a_row_dated_after_tomorrow_never_hides_the_latest(day: str) -> None:
    """Round 1, V-F5 and S-F2; one day of slack, as Yahoo's."""
    found = read(navs(CODE, (day, "1.5"), ("11-12-2026", "90.3")))
    assert (str(found.latest.number), found.unread) == ("90.3", 1)
    assert mfapi.read_navs("120503", TODAY, navs(CODE, (day, "1.5"))) == refused("changed")
    assert read(navs(CODE, ("13-12-2026", "1.5"))).unread == 0


def test_two_navs_for_one_day_are_refused_and_the_same_one_twice_is_not() -> None:
    assert mfapi.read_navs("120503", TODAY, navs(CODE, ("19-10-2026", "90.3"), ("19-10-2026", "90.4"))) == refused(
        "changed"
    )
    assert len(read(navs(CODE, ("19-10-2026", "90.3"), ("19-10-2026", "90.3"))).prices) == 1


def test_an_unknown_scheme_is_told_from_one_with_no_nav() -> None:
    unknown = ok({"meta": {}, "data": [], "status": "SUCCESS"})
    assert mfapi.read_navs("120503", TODAY, unknown) == refused("unknown")
    assert mfapi.read_navs("120503", TODAY, navs(CODE)) == refused("no_price")


@pytest.mark.parametrize("answered", [120504, None, "12050", True, "abc"])
def test_an_answer_about_another_scheme_is_refused(answered: object) -> None:
    body = {"meta": {"scheme_code": answered, "scheme_name": "x"}, "data": [{"date": "19-10-2026", "nav": "90.3"}]}
    assert mfapi.read_navs("120503", TODAY, ok(body)) == refused("changed")


@pytest.mark.parametrize(
    ("status", "why"),
    [
        (404, "changed"),
        (400, "changed"),
        (301, "refused"),
        (403, "refused"),
        (429, "refused"),
        (502, "down"),
        (206, "changed"),
    ],
)
def test_a_status_is_read_before_the_body(status: int, why: Why) -> None:
    body = navs(CODE, ("19-10-2026", "90.3")).body
    assert mfapi.read_navs("120503", TODAY, HttpAnswer(status, body)) == refused(why)
    found = ok([{"schemeCode": CODE, "schemeName": "Lotus"}]).body
    assert mfapi.read_search(HttpAnswer(status, found)) == refused(why)


@pytest.mark.parametrize("text", ["", "<html>", "[]", "{}", '{"meta":{"scheme_name":"x"},"rows":[]}'])
def test_an_answer_of_another_shape_is_refused(text: str) -> None:
    assert mfapi.read_navs("120503", TODAY, raw(text)) == refused("changed")


@pytest.mark.parametrize(("rows", "why"), [(20_000, None), (20_001, "too_large")])
def test_the_row_cap(rows: int, why: Why | None) -> None:
    answer = mfapi.read_navs("120503", TODAY, navs(CODE, *[("19-10-2026", "90.3")] * rows))
    assert answer == refused(why) if why else isinstance(answer, Navs)
    found = mfapi.read_search(ok([{"schemeCode": CODE, "schemeName": "Lotus"}] * rows))
    assert found == refused(why) if why else isinstance(found, tuple)


# -- schemes found -----------------------------------------------------------------------------------------------------


def test_schemes_in_the_services_order_each_once() -> None:
    rows = [{"schemeCode": 9, "schemeName": " Lotus B "}, {"schemeCode": "7", "schemeName": "Lotus A"}]
    found = mfapi.read_search(ok([*rows, rows[0], {"schemeCode": None, "schemeName": "x"}]))
    assert found == (Scheme("9", UntrustedText("Lotus B")), Scheme("7", UntrustedText("Lotus A")))


@pytest.mark.inv("INV-09")
def test_a_scheme_name_is_untrusted_text() -> None:
    found = mfapi.read_search(ok([{"schemeCode": 9, "schemeName": "<img src=x onerror=alert(1)>"}]))
    assert isinstance(found, tuple)
    assert isinstance(found[0].name, UntrustedText)
    assert "onerror" not in repr(found)


def test_no_scheme_found_is_no_failure() -> None:
    assert mfapi.read_search(ok([])) == ()


BAD_SCHEMES: list[dict[str, object]] = [
    {"schemeCode": True, "schemeName": "x"}, {"schemeCode": "9/../x", "schemeName": "x"},
    {"schemeCode": 10**10, "schemeName": "x"}, {"schemeCode": -9, "schemeName": "x"},
    {"schemeCode": 9, "schemeName": " "}, {"schemeCode": 9, "schemeName": 5},
    {"schemeCode": 9, "schemeName": "x" * 301}, {"code": 9, "title": "x"},
]  # fmt: skip


@pytest.mark.parametrize("row", BAD_SCHEMES, ids=[str(i) for i in range(len(BAD_SCHEMES))])
def test_a_scheme_that_cannot_be_read_is_never_shown(row: dict[str, object]) -> None:
    assert mfapi.read_search(ok([row])) == refused("changed")  # not "nothing found"
    good = {"schemeCode": 7, "schemeName": "Lotus A"}
    assert mfapi.read_search(ok([row, good])) == (Scheme("7", UntrustedText("Lotus A")),)


def test_an_answer_that_is_not_utf8_is_refused_whole() -> None:
    """Never a name with its bad bytes quietly dropped."""
    body = ok([{"schemeCode": 9, "schemeName": "Lotus"}]).body.replace(b"Lotus", b"Lo\xfftus")
    assert mfapi.read_search(HttpAnswer(200, body)) == refused("changed")


@pytest.mark.parametrize("text", ["", "<html>", "{}", '{"results":[]}', "null"])
def test_a_search_answer_of_another_shape_is_refused(text: str) -> None:
    assert mfapi.read_search(raw(text)) == refused("changed")
