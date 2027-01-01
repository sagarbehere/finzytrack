"""What a holding is worth, its cost and its gain (`app.domain.investments.valuation`; S2532, BC13; I-investments
Finance meaning 1-4 and B.2a; the owner's decisions of 2027-01-01, "2. A" and "as recommended for all 3"). Each rule on
its own, worked out by hand; Beancount's own figures are in `tests/investments/test_valuation_oracle.py`."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from fractions import Fraction

import pytest

from app.domain.investments.lots import AtCost
from app.domain.investments.valuation import Holdings, Part, Worth, money, totals
from app.domain.prices import PriceIndex, WrittenPrice

pytestmark = [
    pytest.mark.cap("CAP-FN-LEDGER-MEASURES"),
    pytest.mark.inv("INV-02"),
    pytest.mark.inv("INV-06"),
    pytest.mark.inv("INV-07"),
]

TODAY = date(2026, 12, 14)
DAY = date(2026, 3, 31)
ACCOUNT = "Assets:Broker"


def is_money(code: str) -> bool:
    return code in ("USD", "EUR", "GBP", "INR")


def index(*lines: str) -> PriceIndex:
    """Prices as a ledger writes them, `2026-02-02 VTI 110 USD`, in entry order."""
    rows = [line.split() for line in lines]
    return PriceIndex(
        [WrittenPrice(date.fromisoformat(d), b, Decimal(n), q) for d, b, n, q in rows], TODAY, in_order=True
    )


def at(units: str, cost: str | None = None, code: str = "VTI", label: str | None = None) -> AtCost:
    """A posting as a ledger writes it: `at("10", "100 USD")`, or without a cost `at("10")`."""
    number, currency = (None, None) if cost is None else cost.split()
    return AtCost(ACCOUNT, code, units, number, currency, None if cost is None else date(2026, 1, 5), label)


def parts(
    prices: PriceIndex,
    *postings: AtCost,
    day: date = DAY,
    default: Sequence[str] = ("USD",),
    costs_alone: bool = False,
) -> list[Part]:
    held = Holdings(lambda: prices, is_money, default, costs_alone=costs_alone)
    for one in postings:
        held.add(one)
    return [part for account, code in held.names for part in held.parts(account, code, day)]


def worth(
    prices: PriceIndex, *postings: AtCost, day: date = DAY, default: Sequence[str] = ("USD",)
) -> dict[str, Worth]:
    return totals(parts(prices, *postings, day=day, default=default))


def three(one: Worth) -> tuple[str | None, str | None, str | None]:
    return tuple(None if n is None else format(n, "f") for n in (one.value, one.cost, one.gain))  # type: ignore[return-value]


# -- the currency a holding is valued in (the owner: "2. A") -----------------------------------------------------------


def test_the_currency_paid_in_wins_over_a_newer_price_in_another() -> None:
    """The owner's own example: 1,100 USD, never 900 EUR."""
    prices = index("2026-02-02 VTI 110 USD", "2026-02-03 VTI 90 EUR")
    got = worth(prices, at("10", "100 USD"))
    assert {code: three(one) for code, one in got.items()} == {"USD": ("1100", "1000", "100")}
    assert got["USD"].price_date == date(2026, 2, 2)


def test_with_prices_only_in_others_the_newest_and_no_gain() -> None:
    prices = index("2026-02-03 VTI 90 EUR", "2026-02-04 VTI 80 GBP", "2026-04-01 VTI 70 INR")
    got = worth(prices, at("10", "100 USD"))
    assert {code: three(one) for code, one in got.items()} == {"GBP": ("800", None, None), "USD": (None, "1000", None)}
    assert got["GBP"].no_cost, "nothing was paid in GBP: that is no cost not known"
    assert (got["USD"].priced, got["USD"].valued_at_cost_count, got["USD"].price_date) == (None, None, None)


def test_without_a_cost_the_newest_price_and_neither_cost_nor_gain() -> None:
    """M-NC: a holding bought with `@` alone is worth its price, and its gain is not its value."""
    prices = index("2026-02-02 BTC 60000 USD", "2026-02-03 BTC 55000 EUR")
    got = worth(prices, at("0.5", code="BTC"))
    assert {code: three(one) for code, one in got.items()} == {"EUR": ("27500.0", None, None)}
    assert (got["EUR"].priced, got["EUR"].no_cost) == (True, False)


def test_lots_paid_in_two_currencies_are_each_in_their_own() -> None:
    prices = index("2026-02-02 VTI 110 USD", "2026-02-03 VTI 95 EUR")
    got = worth(prices, at("10", "100 USD"), at("4", "90 EUR"))
    assert {code: three(one) for code, one in got.items()} == {
        "USD": ("1100", "1000", "100"),
        "EUR": ("380", "360", "20"),
    }


def test_a_lot_priced_only_in_the_other_lots_currency_makes_that_gain_unknown() -> None:
    """1,650 USD for 15 units, of which 10 cost 1,000 USD: neither 100 nor 650 is their gain."""
    got = worth(index("2026-02-02 VTI 110 USD"), at("10", "100 USD"), at("5", "90 EUR"))
    assert {code: three(one) for code, one in got.items()} == {
        "USD": ("1650", "1000", None),
        "EUR": (None, "450", None),
    }


def test_units_without_a_cost_beside_lots_go_by_the_lots_currency() -> None:
    """10 bought at 100 USD and 4 sold without `{}`: 6 units, one figure in USD, whatever a newer EUR price says."""
    prices = index("2026-02-02 VTI 110 USD", "2026-02-03 VTI 90 EUR")
    got = worth(prices, at("10", "100 USD"), at("-4"))
    assert {code: three(one) for code, one in got.items()} == {"USD": ("660", None, None)}
    assert not got["USD"].no_cost


@pytest.mark.parametrize("turned", [False, True])
def test_units_without_a_cost_beside_lots_of_two_currencies_make_one_figure(turned: bool) -> None:
    """The owner, 2027-01-01, "as recommended for both": all 13 units at one price, the newest, whatever their lots were
    paid in and in whatever order, and no cost known in any of the currencies."""
    prices = index("2026-02-02 VTI 110 USD", "2026-02-03 VTI 95 EUR", "2026-02-04 VTI 80 GBP")
    bought = [at("10", "100 USD"), at("4", "90 EUR")]
    found = parts(prices, *(reversed(bought) if turned else bought), at("-1"))
    assert [(part.value, part.currency, part.cost, part.gain) for part in found] == [(1040, "GBP", None, None)]
    got = totals(found)
    assert {code: (three(one), one.no_cost) for code, one in got.items()} == {
        "GBP": (("1040", None, None), False),
        "USD": ((None, None, None), False),
        "EUR": ((None, None, None), False),
    }


@pytest.mark.parametrize("turned", [False, True])
def test_a_lot_paid_in_a_coin_makes_no_order_of_purchases_count(turned: bool) -> None:
    """V2-F1, R2-F2, as the owner was asked it: 2 BTC bought with ETH, 10 at 50,000 USD, 9 sold without saying which,
    and ETH priced in BTC. 3 BTC, and never 500,000 USD."""
    bought = [at("2", "20 ETH", "BTC"), at("10", "50000 USD", "BTC")]
    postings = [*(reversed(bought) if turned else bought), at("-9", code="BTC")]
    [one] = parts(index("2026-03-10 ETH 0.05 BTC"), *postings)
    assert (one.value, one.currency, one.cost, one.unpriced, one.valued_at_cost) == (3, "BTC", None, True, False)
    [priced] = parts(index("2026-03-10 ETH 0.05 BTC", "2026-01-09 BTC 60000 USD"), *postings)
    assert (priced.value, priced.currency, priced.price_date) == (180000, "USD", date(2026, 1, 9))


def test_all_lots_paid_in_one_currency_with_a_price_still_choose_it() -> None:
    """\"2. A\" holds for such a holding too, a coin it was paid in included, and by an inverse."""
    newer = index("2026-02-02 BTC 110 USD", "2026-02-03 BTC 95 EUR", "2026-02-04 ETH 0.05 BTC")
    for bought, currency, value in ((at("2", "100 USD", "BTC"), "USD", 110), (at("2", "20 ETH", "BTC"), "ETH", 20)):
        [one] = parts(newer, bought, at("-1", code="BTC"))
        assert (one.value, one.currency, one.cost) == (value, currency, None)


def test_lots_that_all_have_a_cost_stay_apart_one_of_them_without_a_price() -> None:
    """A holding whose units all have a cost is unchanged: paid in ETH, 2 BTC go by ETH; paid in USD, by USD."""
    prices = index("2026-02-02 BTC 60000 USD", "2026-03-10 ETH 0.05 BTC")
    got = worth(prices, at("2", "20 ETH", "BTC"), at("10", "50000 USD", "BTC"))
    assert {code: three(one) for code, one in got.items()} == {
        "ETH": ("40", "40", "0"),
        "USD": ("600000", "500000", "100000"),
    }


def test_lots_sold_out_name_no_currency_paid_in() -> None:
    """Once the EUR lot is gone the holding is paid in USD alone, and so are its units without a cost."""
    prices = index("2026-02-02 VTI 110 USD", "2026-02-03 VTI 95 EUR")
    got = worth(prices, at("10", "100 USD"), at("4", "90 EUR"), at("-4", "90 EUR"), at("2"))
    assert {code: three(one) for code, one in got.items()} == {"USD": ("1320", None, None)}


TIED = ("2026-02-02 VTI 99 INR", "2026-02-03 VTI 110 USD", "2026-02-03 VTI 90 EUR")


@pytest.mark.parametrize(
    ("default", "lines", "currency"),
    [
        (("USD",), TIED, "USD"),
        (("EUR",), TIED, "EUR"),
        (("USD", "EUR"), TIED, "USD"),
        (("EUR", "USD"), TIED, "EUR"),
        (("INR", "GBP", "USD"), TIED, "USD"),
        ((), TIED, "EUR"),
        (("INR",), TIED, "EUR"),
        ((), (TIED[2], TIED[1]), "USD"),
        (("INR",), ("2026-02-03 VTI 110 USD", "2026-02-03 VTI 90 EUR", "2026-02-03 VTI 111 USD"), "USD"),
        ((), ("2026-02-03 VTI 90 EUR", "2026-02-03 USD 0.01 VTI"), "USD"),
        ((), ("2026-02-03 USD 0.01 VTI", "2026-02-03 VTI 90 EUR"), "EUR"),
        ((), ("2026-02-03 VTI 110 USD", "2026-02-03 VTI 90 EUR", "2026-02-03 USD 0.01 VTI"), "EUR"),
        ((), ("2026-02-03 VTI 90 EUR", "2026-02-03 VTI 2 BTC", "2026-02-03 ETH 3 VTI"), "BTC"),
    ],
    ids=[
        "the default currency",
        "whichever it is",
        "the first listed",
        "in the order listed, not by name or line",
        "the first listed that is priced that day",
        "no default: the last line",
        "a default priced on an older day only",
        "the last line, the other way round",
        "the last of one pair's lines",
        "an inverse at its own line's place",
        "and an inverse that comes first",
        "an inverse beside a direct line of its pair does not count, nor its place",
        "a line that prices another holding in it never counts",
    ],
)
def test_of_two_currencies_on_the_newest_day(default: tuple[str, ...], lines: tuple[str, ...], currency: str) -> None:
    """The owner, 2027-01-01: "as recommended for all 3": the ledger's first default currency that is priced on the day,
    else the line that comes last. The same for units with no recorded cost and for some paid in a third currency."""
    prices = index(*lines)
    for bought in (at("10"), at("10", "70 GBP")):
        [part] = parts(prices, bought, default=default)
        assert (part.currency, part.price_date, part.gain) == (currency, date(2026, 2, 3), None)


def test_the_currency_paid_in_decides_before_the_default_and_the_last_line() -> None:
    got = worth(index(*TIED, "2026-02-03 VTI 101 USD"), at("10", "70 EUR"))
    assert {code: three(one) for code, one in got.items()} == {"EUR": ("900", "700", "200")}


def test_an_index_without_the_order_of_its_lines_never_guesses_one() -> None:
    with pytest.raises(ValueError, match="order"):
        PriceIndex([], TODAY).newest_on("VTI", DAY, is_money, ())


def test_a_known_cost_asks_no_price() -> None:
    """V-F1. A cost that is not known asks: its value's currency is that of the total it is missing from."""

    def never() -> PriceIndex:
        raise AssertionError

    held = Holdings(never, is_money, ("USD",), costs_alone=True)
    held.add(at("10", "70 GBP"))
    held.add(at("1", "60 EUR"))
    found = held.parts(ACCOUNT, "VTI", DAY)
    assert not any(part.unpriced for part in found), "nobody asked"
    got = totals(found)
    assert {code: (one.cost, one.value) for code, one in got.items()} == {"GBP": (700, None), "EUR": (60, None)}
    for postings in ((at("10"),), (at("10", "70 GBP"), at("1")), (at("10", "70 USD"), at("-9"))):
        alone = totals(parts(index(*TIED), *postings, costs_alone=True))
        whole = worth(index(*TIED), *postings)
        assert {c: (w.cost, w.no_cost) for c, w in alone.items()} == {c: (w.cost, w.no_cost) for c, w in whole.items()}


# -- which price -------------------------------------------------------------------------------------------------------


def test_the_price_is_of_the_day_or_before_never_later_nor_after_today() -> None:
    prices = index("2026-02-02 VTI 110 USD", "2026-06-01 VTI 130 USD", "2026-12-15 VTI 500 USD")
    bought = at("10", "100 USD")
    for day, value in ((DAY, "1100"), (date(2026, 6, 1), "1300"), (date(2027, 3, 1), "1300")):
        assert three(worth(prices, bought, day=day)["USD"])[0] == value
    early = worth(prices, bought, day=date(2026, 1, 31))["USD"]
    assert (three(early), early.priced, early.valued_at_cost) == (("1000", "1000", None), False, True)


def test_before_its_first_price_in_the_currency_paid_in_a_holding_takes_its_newest_other() -> None:
    prices = index("2026-02-02 VTI 90 EUR", "2026-03-01 VTI 110 USD")
    assert set(worth(prices, at("10", "100 USD"), day=date(2026, 2, 28))) == {"EUR", "USD"}
    assert three(worth(prices, at("10", "100 USD"), day=date(2026, 3, 1))["USD"]) == ("1100", "1000", "100")


def test_of_two_prices_of_one_day_the_last_and_one_figure() -> None:
    """M-DP: v0.3 listed the holding twice."""
    found = parts(index("2026-02-02 VTI 240 USD", "2026-02-02 VTI 250 USD"), at("2", "200 USD"))
    assert [(part.value, part.cost, part.gain) for part in found] == [(500, 400, 100)]


def test_a_price_written_the_other_way_counts() -> None:
    assert three(worth(index("2026-02-02 USD 0.01 VTI"), at("10", "90 USD"))["USD"]) == ("1000", "900", "100")
    assert three(worth(index("2026-02-02 USD 0.01 VTI"), at("10"))["USD"])[0] == "1000"


def test_what_another_holding_is_worth_in_it_is_no_price_of_it() -> None:
    """`price SOL 0.002 BTC` makes nobody's BTC 500 SOL."""
    got = worth(index("2026-02-02 SOL 0.002 BTC"), at("1", code="BTC"))
    assert {code: (one.value, one.priced) for code, one in got.items()} == {"BTC": (1, False)}
    priced = worth(index("2026-02-01 BTC 60000 USD", "2026-02-02 SOL 0.002 BTC"), at("1", code="BTC"))
    assert {code: one.value for code, one in priced.items()} == {"USD": 60000}


def test_a_pair_of_two_holdings_counts_only_as_it_is_written() -> None:
    """Red team RT-F2: `price ETH 0.05 BTC` prices ETH, also when BTC was once priced in ETH. 2 BTC are 120,000 USD,
    never 40 ETH; and while the old line is the only one, it counts at its own day and number."""
    lines = ["2026-01-04 BTC 20 ETH", "2026-02-04 BTC 60000 USD", "2026-03-04 ETH 0.05 BTC"]
    got = worth(index(*lines), at("2", code="BTC"))
    assert {code: one.value for code, one in got.items()} == {"USD": 120000}
    [alone] = parts(index(lines[0], "2026-03-04 ETH 0.04 BTC"), at("2", code="BTC"))
    assert (alone.value, alone.currency, alone.price_date) == (40, "ETH", date(2026, 1, 4))


def test_a_price_of_a_commodity_in_itself_is_none() -> None:
    """Verifier V2-F4: `price VTI 2 VTI` makes nobody's 10 VTI 20 VTI."""
    line = "2026-02-03 VTI 2 VTI"
    assert parts(index(line), at("10"))[0].unpriced
    got = worth(index("2026-02-02 VTI 110 USD", line), at("10"), default=())
    assert {code: one.value for code, one in got.items()} == {"USD": 1100}


def test_a_price_of_0_is_used_as_written() -> None:
    got = worth(index("2026-02-02 VTI 500 USD", "2026-02-03 VTI 0 USD"), at("10", "100 USD"))["USD"]
    assert (got.value, got.priced, got.gain) == (0, True, -1000)


# -- no price, no cost -------------------------------------------------------------------------------------------------


def test_with_no_price_the_cost_marked_and_the_gain_unknown() -> None:
    """T11: never a gain of 0. D6: marked."""
    got = worth(index(), at("10", "100 USD"))["USD"]
    assert three(got) == ("1000", "1000", None)
    assert (got.priced, got.valued_at_cost, got.valued_at_cost_count, got.price_date) == (False, True, 1, None)


def test_with_neither_price_nor_cost_it_is_listed_in_itself() -> None:
    got = worth(index(), at("7", code="GIFT"))
    assert {code: three(one) for code, one in got.items()} == {"GIFT": ("7", None, None)}
    assert (got["GIFT"].priced, got["GIFT"].valued_at_cost, got["GIFT"].valued_at_cost_count) == (False, False, 0)


@pytest.mark.parametrize(("more", "left"), [("-9", "1"), ("5", "15"), ("-12", "-2")])
def test_lots_beside_units_without_a_cost_have_no_cost_to_be_valued_at(more: str, left: str) -> None:
    """Red team RT-F1: 10 bought at 50 USD and 9 sold without `{}` are 1 unit, never 500 USD with the sale's money in
    the bank. What that unit cost nobody recorded, so the holding is its units in itself, whatever their sign."""
    found = parts(index(), at("10", "50 USD"), at(more))
    assert [(part.value, part.currency, part.unpriced) for part in found] == [(Decimal(left), "VTI", True)]
    got = totals(found)
    assert {code: three(one) for code, one in got.items()} == {"VTI": (left, None, None), "USD": (None, None, None)}
    assert (got["VTI"].valued_at_cost, got["USD"].no_cost) == (False, False), "a part of the USD paid is not known"


def test_a_cost_of_0_is_a_cost() -> None:
    """Bonus units at `{0 INR}`: the whole value is gain, and in INR, the currency of their cost."""
    prices = index("2026-02-02 SHR 500 INR", "2026-02-03 SHR 6 USD")
    assert three(worth(prices, at("10", "0 INR", "SHR"))["INR"]) == ("5000", "0", "5000")


def test_a_cost_without_a_number_is_not_known_in_its_currency() -> None:
    lot = AtCost(ACCOUNT, "VTI", "10", None, "USD", date(2026, 1, 5), None)
    got = worth(index("2026-02-02 VTI 90 EUR"), lot, at("1", "100 USD", "VXUS"))
    assert (got["USD"].cost, got["USD"].no_cost, got["USD"].gain) == (None, False, None)


def test_a_lot_without_a_number_that_is_gone_leaves_the_others_cost_known() -> None:
    odd = [AtCost(ACCOUNT, "VTI", units, None, "USD", date(2026, 1, 5), None) for units in ("10", "-10")]
    got = worth(index("2026-02-02 VTI 110 USD"), odd[0], at("5", "100 USD"), odd[1])
    assert {code: three(one) for code, one in got.items()} == {"USD": ("550", "500", "50")}


# -- the units ---------------------------------------------------------------------------------------------------------


def test_after_a_sale_the_cost_is_of_what_is_left() -> None:
    """D23: 2 bought at 200.00 each, one sold."""
    got = worth(index("2026-02-02 VTI 250 USD"), at("2", "200.00 USD"), at("-1", "200.00 USD"))["USD"]
    assert three(got) == ("250", "200.00", "50.00")


def test_units_below_zero_are_worth_less_than_nothing() -> None:
    got = worth(index("2026-02-02 TSLA 180 USD"), at("-3", "200 USD", "TSLA"))["USD"]
    assert three(got) == ("-540", "-600", "60")


@pytest.mark.parametrize(
    "postings",
    [
        (at("10", "100 USD"), at("-10", "100 USD")),
        (at("10", "100 USD"), at("-10")),
        (at("10", "100 USD"), at("-10", "120 USD")),
        (at("10", "100 USD"), at("-6", "90 EUR"), at("-4")),
    ],
    ids=["sold", "sold without {}", "two lots that cancel out", "in three parts"],
)
def test_units_that_come_to_0_are_nothing(postings: tuple[AtCost, ...]) -> None:
    """No figure at all: an old sale without `{}` never makes a gain of today unknown."""
    assert parts(index("2026-02-02 VTI 110 USD"), *postings) == []


def test_each_day_has_its_own_lots() -> None:
    held = Holdings(lambda: index("2026-02-02 VTI 110 USD"), is_money, ())
    held.add(at("10", "100 USD"))
    assert [part.value for part in held.parts(ACCOUNT, "VTI", DAY)] == [1100]
    held.add(at("-4", "100 USD"))
    assert [(part.value, part.cost) for part in held.parts(ACCOUNT, "VTI", DAY)] == [(660, 600)]


def test_every_digit_is_kept() -> None:
    """Past the 28 digits Python's own context keeps."""
    units, price = f"{10**18}.000001", f"{3 * 10**12}.000007"
    got = worth(index(f"2026-02-02 VTI {price} USD"), at(units, "0.000001 USD"))["USD"]
    assert got.value is not None
    assert got.gain is not None
    value = Fraction(units) * Fraction(price)
    assert Fraction(got.value) == value
    assert Fraction(got.gain) == value - Fraction(units) * Fraction("0.000001")


# -- money and totals --------------------------------------------------------------------------------------------------


def test_money_is_worth_and_costs_itself() -> None:
    got = totals(money("Assets:Bank", "USD", Decimal("100.00")))
    assert {code: three(one) for code, one in got.items()} == {"USD": ("100.00", "100.00", "0")}
    assert (got["USD"].priced, got["USD"].valued_at_cost, got["USD"].price_date) == (True, False, None)


def test_no_money_is_nothing_held() -> None:
    """Red team R2-F1: an account emptied is no value of 0."""
    assert money("Assets:Bank", "USD", Decimal("0.00")) == ()


def test_a_total_says_the_least_of_what_is_in_it() -> None:
    """`priced` of all, `valued_at_cost` of any and how many, the oldest price's date; one gain not known is none."""
    prices = index("2026-02-02 VTI 110 USD", "2026-01-15 VXUS 60 USD")
    known = [
        *parts(prices, at("10", "100 USD"), at("5", "50 USD", "VXUS")),
        *money("Assets:Bank", "USD", Decimal("1200.00")),
    ]
    got = totals(known)["USD"]
    assert three(got) == ("2600.00", "2450.00", "150")
    assert (got.priced, got.valued_at_cost, got.valued_at_cost_count) == (True, False, 0)
    assert got.price_date == date(2026, 1, 15)
    more = totals([*known, *parts(prices, at("8", "12.50 USD", "FUND"), at("2", "1 USD", "FUND", "b"))])["USD"]
    assert three(more) == ("2702.00", "2552.00", None)
    assert (more.priced, more.valued_at_cost, more.valued_at_cost_count) == (False, True, 1), "one holding, two lots"
    alike = totals(parts(index(), at("1", "50 USD", "AAA"), at("1", "50 USD", "BBB")))["USD"]
    assert (alike.value, alike.valued_at_cost_count) == (100, 2), "two holdings of one cost"


def test_one_cost_not_known_is_a_total_not_known() -> None:
    prices = index("2026-02-02 VTI 110 USD", "2026-02-02 BTC 60000 USD")
    got = totals(parts(prices, at("10", "100 USD"), at("0.5", code="BTC")))["USD"]
    assert three(got) == ("31100.0", None, None)
    assert not got.no_cost


def test_the_gain_of_the_currency_paid_in_is_not_whole_without_what_is_valued_elsewhere() -> None:
    """VTI gained 100 USD; what the VXUS paid in USD gained, nobody knows."""
    prices = index("2026-02-02 VTI 110 USD", "2026-02-02 VXUS 60 EUR")
    got = totals(parts(prices, at("10", "100 USD"), at("5", "50 USD", "VXUS")))
    assert {code: three(one) for code, one in got.items()} == {
        "USD": ("1100", "1250", None),
        "EUR": ("300", None, None),
    }


def test_the_running_example() -> None:
    """I-investments, Finance meaning 1-4: 15.312 VOO, 6,313.14 and 5,976.36 USD, +336.78 USD."""
    got = worth(
        index("2026-02-02 VOO 412.30 USD"),
        at("10", "380.00 USD", "VOO"),
        at("15", "390.00 USD", "VOO", "b"),
        at("0.312", "405.00 USD", "VOO", "c"),
        at("-10", "380.00 USD", "VOO"),
    )["USD"]
    assert three(got) == ("6313.13760", "5976.36000", "336.77760")
