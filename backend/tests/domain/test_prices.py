"""The price lookup (`app.domain.prices`; S2527, BC11; I-investments B.2a, Finance meaning 2; L3-12, T14).

The spec: the last price on or before the day; of one day the last in entry order; none dated after today; of a pair
written in both directions the newer, the direct one on one day (the owner, 2026-12-20); no chains; None where no price
says it. The oracle is Beancount's own `get_price`: on `corpora/vectors/prices/` (every pair of each ledger's codes on
every day a price changes, the day before and the day after) and on the `price` family of `vectors.json`. Where the
app's rule differs from Beancount's, the difference must be one of the three declared ones, worked out here from the
written lines alone; any other fails."""

from __future__ import annotations

import decimal
import json
import random
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.domain.prices import Price, PriceIndex, WrittenPrice

pytestmark = [
    pytest.mark.inv("INV-02"),
    pytest.mark.inv("INV-06"),
    pytest.mark.inv("INV-07"),
    pytest.mark.cap("CAP-DASH-SQL-HELPERS"),
]

VECTORS = Path(__file__).resolve().parents[3] / "corpora" / "vectors"
LEDGERS: dict[str, Any] = json.loads((VECTORS / "prices/prices.json").read_text(encoding="utf-8"))["ledgers"]
DOMAIN: dict[str, Any] = json.loads((VECTORS / "vectors.json").read_text(encoding="utf-8"), parse_float=Decimal)
FAMILY: list[dict[str, Any]] = DOMAIN["families"]["price"]

NEVER = date.max
"""A `today` after every price: Beancount's lookup has no today."""
TWICE = Decimal("1E-27")
"""The most an exact number and its double inverse differ by, as a part of it: each of the two divisions rounds at 28
digits, half a unit of the last one, at most 5E-28 of the number."""


def written(*lines: str) -> list[WrittenPrice]:
    """Prices as a ledger writes them, `2020-01-01 VTI 100 USD`, in entry order."""
    out: list[WrittenPrice] = []
    for line in lines:
        day, base, number, quote = line.split()
        out.append(WrittenPrice(date.fromisoformat(day), base, Decimal(number), quote))
    return out


def on(index: PriceIndex, base: str, quote: str, day: str) -> tuple[str, str | None] | None:
    found = index.price_on(base, quote, date.fromisoformat(day))
    if found is None:
        return None
    return format(found.number, "f"), None if found.price_date is None else found.price_date.isoformat()


# -- against Beancount -------------------------------------------------------------------------------------------------


def declared(rows: list[WrittenPrice], base: str, quote: str, day: date, got: Price | None, beans: Price | None) -> str:
    """Why `got` may differ from Beancount's answer: one of the three declared differences, each shown from the written
    lines; "" when it may not."""
    direct = [w for w in rows if (w.base, w.quote) == (base, quote)]
    inverse = [w for w in rows if (w.base, w.quote) == (quote, base)]
    if not direct or not inverse or beans is None or got is None:
        return ""
    if any(w.number == 0 and w.day <= day for w in (*direct, *inverse)):
        zero = [w for w in direct if w.day == got.price_date][-1:]
        if zero and zero[0].number == got.number == 0:
            return "a written 0"
        same_day = [w.number for w in inverse if w.day == beans.price_date]
        if same_day and same_day[-1] == 0 and direct[-1].number == got.number:
            return "a day whose last inverse is 0"
        return ""
    if got.price_date != beans.price_date:
        return ""
    of_day = [w.number for w in direct if w.day == got.price_date]
    if not of_day or got.number != of_day[-1]:
        return ""
    if any(w.day == got.price_date for w in inverse):
        return "both directions on one day"
    return "inverted twice" if abs(got.number - beans.number) <= TWICE * abs(got.number) else ""


def differences(rows: list[WrittenPrice], answers: list[list[Any]]) -> Counter[str]:
    index = PriceIndex(rows, NEVER)
    found: Counter[str] = Counter()
    for base, quote, day_text, price_date, number in answers:
        day = date.fromisoformat(day_text)
        got = index.price_on(base, quote, day)
        beans = None if number is None else Price(Decimal(number), price_date and date.fromisoformat(price_date))
        if got == beans:
            found["the same"] += 1
            continue
        why = declared(rows, base, quote, day, got, beans)
        assert why, (base, quote, day_text, got, beans)
        found[why] += 1
    return found


COUNTS = {
    "hand": {
        "the same": 679,
        "both directions on one day": 5,
        "inverted twice": 2,
        "a written 0": 4,
        "a day whose last inverse is 0": 2,
    },
    "many": {"the same": 378, "both directions on one day": 65, "inverted twice": 42},
    "plugin": {"the same": 28},
}
"""Every answer, counted by why it may differ: a corpus that shrinks, or a rule that moves, shows here."""


@pytest.mark.parametrize("ledger", LEDGERS)
def test_every_answer_is_beancounts_but_for_the_declared_differences(ledger: str) -> None:
    rows = [WrittenPrice(date.fromisoformat(d), b, Decimal(n), q) for d, b, n, q in LEDGERS[ledger]["prices"]]
    found = differences(rows, LEDGERS[ledger]["answers"])
    assert found == COUNTS[ledger]
    assert found.total() == len(LEDGERS[ledger]["answers"])


DECLARED_IN_THE_FAMILY = {
    ("price/both-directions", "USD", "INR", "2020-01-02"): "76",
    ("price/inverted-wins-anywhere", "USD", "INR", "2020-01-02"): "76",
    ("price/double-inversion", "USD", "INR", "2020-01-01"): "76",
    ("price/double-inversion", "INR", "USD", "2020-01-01"): "0.0133",
    ("price/fewer-counts-directives", "USD", "INR", "2020-01-01"): "77",
    ("price/equal-counts-forward-first", "USD", "INR", "2020-01-01"): "75",
    ("price/equal-counts-inverse-first", "USD", "INR", "2020-01-01"): "75",
    ("price/equal-counts-inverse-first", "INR", "USD", "2020-01-01"): "0.0125",
    ("price/equal-counts-entry-order-not-file-order", "USD", "INR", "2020-01-05"): "75",
}
"""The `price` family's queries where the app gives the price as written, and Beancount the inverted or twice inverted
one."""


def family_rows(vector: dict[str, Any]) -> list[WrittenPrice]:
    """The case's `price` lines in Beancount's entry order: by day, then line."""
    lines = [line.split() for line in vector["input"]["ledger"].splitlines()]
    rows = [WrittenPrice(date.fromisoformat(w[0]), w[2], Decimal(w[3]), w[4]) for w in lines if w[1:2] == ["price"]]
    return sorted(rows, key=lambda w: w.day)


def test_the_price_family_of_the_domain_vectors_is_answered() -> None:
    asked = 0
    differs: dict[tuple[str, str, str, str], str] = {}
    for vector in FAMILY:
        if "implicit_prices" in vector["input"]["ledger"]:
            continue  # the plugin's prices come from the engine: the corpus's `plugin`, and the real mirror's test
        index = PriceIndex(family_rows(vector), NEVER)
        for item in vector["items"]:
            q, out = item["input"], item["output"]
            asked += 1
            got = on(index, q["base"], q["quote"], NEVER.isoformat() if q["date"] == "latest" else q["date"])
            if got != (None if out["number"] is None else (out["number"], out["date"])):
                assert got is not None
                assert got[1] == out["date"]
                differs[vector["id"], q["base"], q["quote"], q["date"]] = got[0]
    assert differs == DECLARED_IN_THE_FAMILY
    assert asked == 24


# -- the choices, one by one -------------------------------------------------------------------------------------------


def test_the_last_price_on_or_before_the_day() -> None:
    index = PriceIndex(written("2020-01-10 VTI 100.00 USD", "2020-01-20 VTI 110.50 USD"), NEVER)
    days = ("2020-01-09", "2020-01-10", "2020-01-19", "2020-01-20", "2035-01-01")
    assert [on(index, "VTI", "USD", day) for day in days] == [
        None,
        ("100.00", "2020-01-10"),
        ("100.00", "2020-01-10"),  # never one between the two
        ("110.50", "2020-01-20"),
        ("110.50", "2020-01-20"),  # whatever its age: `price_date` says it
    ]


def test_a_price_dated_after_today_is_never_used() -> None:
    """T14, ADR-0025: also not for a day after today, nor as an inverse, nor in place of an older one."""
    rows = written("2026-12-01 VTI 100 USD", "2027-01-01 VTI 999 USD", "2026-12-01 USD 80 INR", "2027-01-02 INR 1 USD")
    index = PriceIndex(rows, date(2026, 12, 31))
    for day in ("2026-12-31", "2027-01-01", "2030-01-01", "9999-12-31"):
        assert on(index, "VTI", "USD", day) == ("100", "2026-12-01")
        assert on(index, "USD", "INR", day) == ("80", "2026-12-01")
        assert on(index, "INR", "USD", day) == ("0.0125", "2026-12-01")
    assert on(PriceIndex(rows, date(2027, 1, 1)), "VTI", "USD", "2027-01-01") == ("999", "2027-01-01")  # today's own
    assert on(PriceIndex(rows, date(2026, 11, 30)), "VTI", "USD", "2027-01-01") is None


def test_of_two_prices_of_one_day_the_last_in_entry_order() -> None:
    rows = written("2020-01-01 VTI 100 USD", "2020-01-01 VTI 101 USD")
    assert on(PriceIndex(rows, NEVER), "VTI", "USD", "2020-01-01") == ("101", "2020-01-01")
    assert on(PriceIndex(rows[::-1], NEVER), "VTI", "USD", "2020-01-01") == ("100", "2020-01-01")
    assert on(PriceIndex(rows, NEVER), "USD", "VTI", "2020-01-01") == ("0.009900990099009900990099009901", "2020-01-01")


def test_the_newer_of_the_two_directions_and_the_direct_one_on_one_day() -> None:
    """The owner, 2026-12-20: "Newer wins": an old typed rate never beats a fresh one written the other way."""
    rows = written(
        "2019-03-01 USD 70 INR", "2026-11-30 INR 0.0125 USD", "2026-12-05 USD 81 INR", "2026-12-05 INR 1 USD"
    )
    index = PriceIndex(rows, NEVER)
    assert on(index, "USD", "INR", "2026-11-29") == ("70", "2019-03-01")
    assert on(index, "USD", "INR", "2026-12-01") == ("80", "2026-11-30")
    assert on(index, "INR", "USD", "2026-12-01") == ("0.0125", "2026-11-30")
    assert on(index, "USD", "INR", "2026-12-05") == ("81", "2026-12-05")
    assert on(index, "INR", "USD", "2026-12-05") == ("1", "2026-12-05")


def test_no_chain_through_a_third_currency() -> None:
    index = PriceIndex(written("2020-01-01 VTI 100 USD", "2020-01-01 USD 75 INR"), NEVER)
    assert on(index, "VTI", "INR", "2020-01-01") is None
    assert on(index, "INR", "VTI", "2020-01-01") is None


def test_a_price_of_0_is_given_as_written_and_has_no_inverse() -> None:
    index = PriceIndex(written("2020-01-01 OPT 5 USD", "2020-01-02 OPT 0.00 USD", "2020-01-01 NIL 0 USD"), NEVER)
    assert on(index, "OPT", "USD", "2020-01-02") == ("0.00", "2020-01-02")
    assert on(index, "USD", "OPT", "2020-01-02") == ("0.2", "2020-01-01")  # as Beancount: the one before it
    assert on(index, "NIL", "USD", "2020-01-02") == ("0", "2020-01-01")
    assert on(index, "USD", "NIL", "2020-01-02") is None


def test_a_price_below_0_is_given_as_written() -> None:
    index = PriceIndex(written("2020-04-20 OIL -40 USD"), NEVER)
    assert on(index, "OIL", "USD", "2020-04-20") == ("-40", "2020-04-20")
    assert on(index, "USD", "OIL", "2020-04-20") == ("-0.025", "2020-04-20")


def test_a_currency_in_itself_is_1_with_no_date_whatever_is_written() -> None:
    index = PriceIndex(written("2020-01-01 USD 2 USD"), NEVER)
    assert on(index, "USD", "USD", "2020-01-02") == ("1", None)
    assert on(index, "NOSUCH", "NOSUCH", "1999-01-01") == ("1", None)


def test_codes_are_compared_exactly() -> None:
    index = PriceIndex(written("2020-01-01 VTI 100 USD"), NEVER)
    assert on(index, "vti", "USD", "2020-01-01") is None
    assert on(index, "VTI", "US", "2020-01-01") is None


def test_every_digit_is_kept_and_the_inverse_is_beancounts_28_in_any_context() -> None:
    many = "0.123456789012345678901234567890123456789"
    index = PriceIndex(written(f"2020-01-01 TOK {many} USD", "2020-01-01 USD 3 INR"), NEVER)
    with decimal.localcontext(prec=5, rounding=decimal.ROUND_UP):
        assert on(index, "TOK", "USD", "2020-01-01") == (many, "2020-01-01")
        assert on(index, "INR", "USD", "2020-01-01") == ("0.3333333333333333333333333333", "2020-01-01")


def by_hand(rows: list[WrittenPrice], today: date, base: str, quote: str, day: date) -> Price | None:
    """The rule as its sentence says it, read over every line: slow and plain."""
    best: tuple[tuple[date, bool], Decimal] | None = None
    zero_days = {w.day for w in rows if (w.base, w.quote) == (quote, base) and _last(rows, w).number == 0}
    for w in rows:
        if w.day > min(day, today):
            continue
        is_direct = (w.base, w.quote) == (base, quote)
        if not is_direct and ((w.base, w.quote) != (quote, base) or w.day in zero_days):
            continue
        if best is None or (w.day, is_direct) >= best[0]:
            best = (w.day, is_direct), w.number
    if best is None:
        return None
    (found, is_direct), number = best
    with decimal.localcontext(prec=28, rounding=decimal.ROUND_HALF_EVEN):
        return Price(number if is_direct else 1 / number, found)


def _last(rows: list[WrittenPrice], one: WrittenPrice) -> WrittenPrice:
    return [w for w in rows if (w.day, w.base, w.quote) == (one.day, one.base, one.quote)][-1]


@pytest.mark.parametrize("seed", range(25))
def test_drawn_ledgers_are_answered_as_the_rule_says(seed: int) -> None:
    draw = random.Random(seed)  # noqa: S311 (test data)
    start = date(2020, 1, 1)
    codes = ["A", "B", "C"]
    rows: list[WrittenPrice] = []
    for _ in range(draw.randrange(1, 40)):
        base, quote = draw.sample(codes, 2)
        number = draw.choice([Decimal(0), Decimal(-3), Decimal("0.07"), Decimal(draw.randrange(1, 500)) / 100])
        rows.append(WrittenPrice(start + timedelta(draw.randrange(12)), base, number, quote))
    today = start + timedelta(draw.randrange(14))
    index = PriceIndex(rows, today)
    for base in codes:
        for quote in codes:
            for n in range(-1, 14):
                day = start + timedelta(n)
                want = Price(Decimal(1), None) if base == quote else by_hand(rows, today, base, quote, day)
                assert index.price_on(base, quote, day) == want, (base, quote, day, today, rows)
