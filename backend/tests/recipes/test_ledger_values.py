"""`value`, `cost` and `unrealized_gain` in the `ledger` step (S2532, BC13; B-core Part A "Finance meaning", B.4, B.15a
T11, D6, D23; I-investments B.2a): accounts, days, series, notes and refusals. The figures of each holding are
`tests/domain/test_valuation.py`'s and Beancount's (`tests/investments/test_valuation_oracle.py`). Every figure here is
worked out by hand; today is 2026-12-14."""

from __future__ import annotations

import random
import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.measures.holdings import HeldOn
from app.mirror.reader import Reader
from app.recipes.usecases.run import Stopped, _TimeUp  # pyright: ignore[reportPrivateUsage]
from tests.recipes.holdings_support import CASH, Held, cost
from tests.recipes.ledger_support import NOW, Txn, board, card, rig, step, table, txn
from tests.recipes.run_support import GEN1, Rig, codes, fn, said

pytestmark = [
    pytest.mark.op("dashboards.run"),
    pytest.mark.cap("CAP-DASH-LEDGER-STEP"),
    pytest.mark.cap("CAP-FN-LEDGER-MEASURES"),
    pytest.mark.inv("INV-06"),
]

ALL = ["value", "cost", "unrealized_gain"]
VALUE = ("value", "priced", "valued_at_cost", "valued_at_cost_count", "price_date")
TXNS = (
    txn("2026-01-02", ("Assets:Bank", "1600.00", "USD"), ("Equity:Opening", "-1600.00", "USD")),
    txn("2026-01-03", ("Expenses:Food", "300.00", "USD"), ("Liabilities:Card", "-300.00", "USD")),
    txn("2026-01-05", ("Assets:Broker", "2", "VTI", cost("200.00 USD")), ("Assets:Bank", "-400.00", "USD")),
    # after today, 2026-12-14
    txn("2026-12-20", ("Assets:Broker", "1", "VTI", cost("210.00 USD")), ("Assets:Bank", "-210.00", "USD")),
)
PRICES = ("2026-01-10 VTI 220 USD", "2026-03-28 VTI 250.00 USD", "2026-12-16 VTI 999 USD", "2026-01-10 USD 84 INR")
WORTH = {"kind": ["Assets", "Liabilities"]}
BROKER = {"under": ["Assets:Broker"]}


@pytest.fixture
def r(tmp_path: Path) -> Rig:
    return rig(tmp_path, Held(txns=TXNS, prices=PRICES))


def held(tmp_path: Path, *legs: Any, prices: tuple[str, ...] = (), **more: Any) -> Rig:
    """A book of one entry on 2026-01-05."""
    return rig(tmp_path, Held(txns=[txn("2026-01-05", *legs)], prices=prices, **more))


def test_net_worth_of_the_specs_example(r: Rig) -> None:
    """Part A: bank 1,000.00 would be 1,200.00 here: 1,200.00 - 300.00 + 2 VTI at 250.00 = 1,400.00 USD. The bank's
    dollars stay dollars beside a price of USD in INR."""
    got = r.card(step(measure="value", accounts=WORTH))
    assert got["issues"] == []
    assert [c["name"] for c in got["frame"]["columns"]] == ["currency", *VALUE]
    assert table(got, "currency", *VALUE) == [("USD", "1400.00", True, False, "0", "2026-03-28")]


def test_every_measure_by_account_and_the_types_of_its_columns(r: Rig) -> None:
    got = r.card(step(measure=ALL, by=["account"], accounts=WORTH))
    assert table(got, "account", "currency", "value", "cost", "unrealized_gain", "price_date") == [
        ("Assets:Bank", "USD", "1200.00", "1200.00", "0", None),
        ("Assets:Broker", "USD", "500.00", "400.00", "100.00", "2026-03-28"),
        ("Liabilities:Card", "USD", "-300.00", "-300.00", "0", None),
    ]
    kinds = {c["name"]: (c["type"], c.get("currency_column")) for c in got["frame"]["columns"]}
    assert {name: kinds[name] for name in ALL} == dict.fromkeys(ALL, ("money", "currency"))
    assert [kinds[name][0] for name in VALUE[1:]] == ["bool", "bool", "number", "date"]


def test_the_measures_come_in_the_order_written_and_say_the_same_alone(r: Rig) -> None:
    """Two figures for one holding and day must not pass: each measure alone, in any order, beside a balance."""
    for asked in ([ALL[2], ALL[0]], ["cost"], ["unrealized_gain"], ["balance", *ALL], ["flow", "cost", "value"]):
        got = r.card(step(measure=asked, by=["account"], accounts=BROKER))
        usd = [row for row in table(got, "currency", *(m for m in asked if m in ALL)) if row[0] == "USD"]
        figure = {"value": "500.00", "cost": "400.00", "unrealized_gain": "100.00"}
        assert usd == [("USD", *(figure[m] for m in asked if m in ALL))], asked


def test_a_balance_beside_a_value_keeps_its_own_rows(r: Rig) -> None:
    """2 VTI are held, and no figure says that they are worth 0 VTI."""
    got = r.card(step(measure=["balance", "value"], accounts=BROKER))
    assert table(got, "currency", "balance", "value") == [("USD", "0", "500.00"), ("VTI", "2", None)]


def test_a_price_after_today_is_never_used_and_later_entries_count_as_a_balances_do(r: Rig) -> None:
    now = r.card(step(measure="value", accounts=BROKER))
    assert table(now, "value", "price_date") == [("500.00", "2026-03-28")]
    later = r.card(step(measure=ALL, accounts=BROKER, as_of="2026-12-31"))
    assert table(later, *ALL, "price_date") == [("750.00", "610.00", "140.00", "2026-03-28")]
    assert [(i["code"], i["args"]) for i in later["issues"]] == [("SCHEDULED_INCLUDED", {"count": 1})]
    without = r.card(step(measure="value", accounts=BROKER, as_of="2026-12-31", future="exclude"))
    assert (table(without, "value"), codes(without)) == ([("500.00",)], ["FUTURE_EXCLUDED"])


def test_a_series_is_of_each_periods_last_day(r: Rig) -> None:
    got = r.card(step(measure=ALL, accounts=BROKER, every="month", start="2026-01-01", as_of="2026-03-31"))
    assert table(got, "period_to", *ALL, "price_date") == [
        ("2026-01-31", "440", "400.00", "40.00", "2026-01-10"),
        ("2026-02-28", "440", "400.00", "40.00", "2026-01-10"),
        ("2026-03-31", "500.00", "400.00", "100.00", "2026-03-28"),
    ]


@pytest.mark.parametrize("measure", ALL)
def test_values_of_different_days_are_never_added(r: Rig, measure: str) -> None:
    add = fn("sum", "groupBy", "main", key="currency", sum=[measure])
    series = step(measure=measure, accounts=BROKER, every="month", start="2026-01-01", as_of="2026-03-31")
    got = r.card(series, add)
    assert (got["status"], codes(got)) == ("error", ["NOT_ADDITIVE"])
    day = r.card(step(measure=measure, by=["account"], accounts=BROKER), add)
    assert table(day, measure) == [({"value": "500.00", "cost": "400.00", "unrealized_gain": "100.00"}[measure],)]


def test_a_function_that_adds_gains_says_what_it_leaves_out(tmp_path: Path) -> None:
    """A partly known gain must not read as a whole one: the step gives none, and neither does a sum of its rows (S2526
    gave the known part until the owner's answer of 2027-01-01, "as recommended for both")."""
    legs = [("Assets:A", "2", "VTI", cost("200 USD")), ("Assets:B", "1", "VTI")]
    r = held(tmp_path, *legs, prices=PRICES)
    gains = step(measure="unrealized_gain", by=["account"])
    assert table(r.card(gains), "account", "unrealized_gain") == [("Assets:A", "100.00"), ("Assets:B", None)]
    assert table(r.card(step(measure="unrealized_gain")), "unrealized_gain") == [(None,)]
    got = r.card(gains, fn("sum", "groupBy", "main", key="currency", sum=["unrealized_gain"]))
    assert table(got, "unrealized_gain") == [(None,)]
    assert [said(one) for one in got["issues"]] == [
        "Empty amounts: 1. A total of costs or gains with one is empty too; any other leaves them out."
    ]


HIS = [
    ("Assets:A", "10", "VTI", cost("100 USD")),
    ("Assets:B", "0.5", "BTC"),
]
"""The owner's example: 10 VTI bought for 1,000 USD and 0.5 BTC with no recorded cost, worth 1,100 and 30,000 USD."""
ADDED = {"value": "31100.0", "cost": None, "unrealized_gain": None}


@pytest.mark.parametrize("measure", ALL)
def test_an_added_cost_or_gain_is_not_known_when_one_of_them_is_not(tmp_path: Path, measure: str) -> None:
    """The owner, 2027-01-01, "as recommended for both": 31,100, and no 1,000 and no 100, by every way of adding; and a
    column's new name changes nothing."""
    r = held(tmp_path, *HIS, prices=("2026-02-01 VTI 110 USD", "2026-02-01 BTC 60000 USD"))
    rows = step(measure=ALL, by=["account"])
    want, known = ADDED[measure], {"value": "1100", "cost": "1000", "unrealized_gain": "100"}[measure]
    notes = [] if want else ["UNKNOWN_LEFT_OUT"]
    assert table(r.card(step(measure=ALL)), measure) == [(want,)]
    group = r.card(rows, fn("f", "groupBy", "main", key="currency", sum=[measure]))
    assert (table(group, measure), codes(group)) == ([(want,)], notes)
    total = r.card(rows, fn("f", "appendTotal", "main", field=measure, labelField="account"))
    assert (table(total, "account", measure)[0], table(total, "account", measure)[-1]) == (
        ("Assets:A", known),
        ("Total", want),
    )
    name = f"cumulative{measure[:1].upper()}{measure[1:]}"
    running = r.card(rows, fn("f", "runningSum", "main", fields=[measure]))
    assert (table(running, name), codes(running)) == ([(known,), (want,)], notes)
    (tmp_path / "turned").mkdir()
    turned = [("Assets:B", *HIS[0][1:]), ("Assets:A", *HIS[1][1:])]
    other = held(tmp_path / "turned", *turned, prices=("2026-02-01 VTI 110 USD", "2026-02-01 BTC 60000 USD"))
    running = other.card(rows, fn("f", "runningSum", "main", fields=[measure]))
    assert table(running, name)[-1] == (want,), "once not known, never known again"


@pytest.mark.parametrize("measure", ALL)
def test_a_pivots_totals_of_costs_and_gains_are_not_known_either(tmp_path: Path, measure: str) -> None:
    r = held(tmp_path, *HIS, prices=("2026-02-01 VTI 110 USD", "2026-02-01 BTC 60000 USD"))
    made = fn("f", "pivot", "main", rowField="account", columnField="currency", valueField=measure)
    table_of = card("p", step(measure=ALL, by=["account"]), made, visualization={"type": "pivot"})
    [got] = r.run(board(table_of))["widgets"]
    found = got["frame"]["pivot"]
    assert [one["total"] for one in found["totals"]] == [ADDED[measure]]
    assert [one["cells"][0]["value"] for one in found["totals"]] == [ADDED[measure]]
    assert {one["key"]: one["total"] for one in found["rows"]}["Assets:A"] is not None


RANKED = [
    ("Assets:A", "0.5", "BTC"),
    ("Assets:B", "10", "VTI", cost("100 USD")),
    ("Assets:C", "1", "ETH", cost("5000 USD")),
    ("Assets:D", "3", "IWDA", cost("90 EUR")),
]
MARKET = ("2026-02-01 BTC 60000 USD", "2026-02-01 VTI 110 USD", "2026-02-01 ETH 4000 USD", "2026-02-01 IWDA 95 EUR")


@pytest.mark.parametrize(
    ("measure", "up"), [("cost", ["A", "B", "C"]), ("unrealized_gain", ["A", "C", "B"]), ("value", ["B", "C", "A"])]
)
def test_an_amount_not_known_sorts_in_its_own_currency(tmp_path: Path, measure: str, up: list[str]) -> None:
    """The merge with S2536: USD by itself, then EUR, whichever way; an empty cost first, or last with `desc`, and never
    among the EUR. What `limit` keeps of it is a row of a known cost."""
    r = held(tmp_path, *RANKED, prices=MARKET)
    rows = step(measure=ALL, by=["account"])
    sort = {order: fn("s", "sortBy", "main", field=measure, order=order) for order in ("asc", "desc")}
    shown = {order: [name[-1] for (name,) in table(r.card(rows, one), "account")] for order, one in sort.items()}
    assert shown == {"asc": [*up, "D"], "desc": [*reversed(up), "D"]}
    top = r.card(rows, sort["desc"], fn("l", "limit", "s", count=1))
    assert table(top, "account", "currency")[0] == (f"Assets:{up[-1]}", "USD")


def test_a_total_under_the_first_rows_is_still_of_all_and_not_known(tmp_path: Path) -> None:
    """The one row shown has a cost; the row that has none is cut, and the USD total says so all the same."""
    r = held(tmp_path, *RANKED, prices=MARKET)
    sort = fn("s", "sortBy", "main", field="cost", order="desc")
    for measure, usd in (("cost", None), ("value", "35100.0")):
        total = fn("t", "appendTotal", "s", field=measure, labelField="account", count=1)
        got = r.card(step(measure=ALL, by=["account"]), sort, total)
        assert table(got, "account", "currency", measure)[1:] == [
            ("Total", "USD", usd),
            ("Total", "EUR", {"cost": "270", "value": "285"}[measure]),
        ]
        assert codes(got) == (["UNKNOWN_LEFT_OUT"] if usd is None else [])


@pytest.mark.parametrize(("by", "order"), [("total_desc", "BCAD"), ("total_asc", "CBAD")])
def test_a_pivots_line_with_no_known_total_is_last_in_its_currency(tmp_path: Path, by: str, order: str) -> None:
    r = held(tmp_path, *RANKED, prices=MARKET)
    args = {"rowField": "account", "columnField": "account_kind", "valueField": "unrealized_gain", "sortRowsBy": by}
    drawn = card(
        "p",
        step(measure=ALL, by=["account", "account_kind"]),
        fn("f", "pivot", "main", **args),
        visualization={"type": "pivot"},
    )
    [got] = r.run(board(drawn))["widgets"]
    found = got["frame"]["pivot"]
    assert "".join(one["key"][-1] for one in found["rows"]) == order
    assert [(one["currency"], one["total"]) for one in found["totals"]] == [("USD", None), ("EUR", "15")]


def test_a_value_empty_in_one_row_leaves_the_others_added(tmp_path: Path) -> None:
    """All other sums still total what is known: 100 USD in one account, and in the other what was paid in USD alone."""
    legs = [("Assets:A", "2", "VXUS", cost("100 USD")), ("Assets:B", "100.00", "USD")]
    r = held(tmp_path, *legs, prices=("2026-02-01 VXUS 90 EUR",))
    got = r.card(step(measure=ALL, by=["account"]), fn("f", "groupBy", "main", key="currency", sum=ALL))
    assert sorted(table(got, "currency", *ALL)) == [("EUR", "180", None, None), ("USD", "100.00", "300.00", None)]


def test_costs_and_gains_all_known_add_up_as_any_amount(tmp_path: Path) -> None:
    """value - cost = gain in every row that shows all three."""
    legs = [("Assets:A", "10", "VTI", cost("100 USD")), ("Assets:B", "1", "BTC", cost("50000 USD"))]
    r = held(tmp_path, *legs, prices=("2026-02-01 VTI 110 USD", "2026-02-01 BTC 60000 USD"))
    got = r.card(step(measure=ALL, by=["account"]), fn("f", "groupBy", "main", key="currency", sum=ALL))
    assert (table(got, *ALL), codes(got)) == ([("61100", "51000", "10100")], [])


def test_an_empty_cost_is_never_taken_for_none(tmp_path: Path) -> None:
    """A stated limit, on the safe side: 2 VXUS paid in USD and priced in EUR have an empty cost in their EUR row, for
    none of it is in EUR, and the frame does not say which kind of empty that is. Cost alone has no such row."""
    legs = [("Assets:A", "2", "VXUS", cost("100 USD")), ("Assets:B", "1", "VTI", cost("80 EUR"))]
    r = held(tmp_path, *legs, prices=("2026-02-01 VXUS 90 EUR", "2026-02-01 VTI 95 EUR"))
    add = fn("f", "groupBy", "main", key="currency", sum=["cost"])
    whole = r.card(step(measure=ALL, by=["account"]), add)
    assert sorted(table(whole, "currency", "cost")) == [("EUR", None), ("USD", "200")]
    values = r.card(step(measure=ALL, by=["account"]), fn("f", "groupBy", "main", key="currency", sum=["value"]))
    assert (sorted(table(values, "currency", "value"), key=str), codes(values)) == (
        [("EUR", "275"), ("USD", None)],
        ["VALUED_ELSEWHERE", "UNKNOWN_LEFT_OUT"],
    )
    alone = r.card(step(measure="cost", by=["account"]), add)
    assert (sorted(table(alone, "currency", "cost")), codes(alone)) == ([("EUR", "80"), ("USD", "200")], [])


def test_a_pending_entry_counts_and_a_closed_accounts_holdings_too(tmp_path: Path) -> None:
    txns = [
        txn("2026-01-05", ("Assets:Broker:Old", "2", "VTI", cost("200 USD")), flag="!"),
        txn("2026-01-06", ("Assets:Broker:New", "1", "VTI", cost("200 USD"))),
    ]
    r = rig(tmp_path, Held(txns=txns, prices=PRICES, closed={"Assets:Broker:Old": "2026-02-01"}))
    assert table(r.card(step(measure="value")), "value") == [("750.00",)]
    got = r.card(step(measure="value", by=["account"], accounts={**BROKER, "include_closed": False}))
    assert table(got, "account", "value") == [("Assets:Broker:New", "250.00")]
    assert codes(got) == ["CLOSED_LEFT_OUT"]
    level = r.card(step(measure="cost", by=["account"], account_level=1, accounts={**BROKER, "include_closed": False}))
    assert (table(level, "account", "cost"), codes(level)) == ([("Assets:Broker", "600")], [])


def test_no_price_is_said_and_shown_in_its_own_commodity(tmp_path: Path) -> None:
    """Part A 1: never dropped, never 0, and in no currency's total."""
    legs = [("Assets:B", "3", f"GIFT{n}") for n in range(7)] + [("Assets:B", "10.00", "USD")]
    r = held(tmp_path, *legs)
    got = r.card(step(measure=ALL, as_of="2026-03-31"))
    rows = table(got, "currency", "value", "cost", "unrealized_gain", "priced")
    assert rows[0] == ("USD", "10.00", "10.00", "0", True)
    assert rows[1:] == [(f"GIFT{n}", "3", None, None, False) for n in range(7)]
    [one] = got["issues"]
    assert (one["code"], one["severity"]) == ("NO_PRICE", "warning")
    assert said(one) == (
        "No price on 2026-03-31 for 7 commodities: GIFT0, GIFT1, GIFT2, GIFT3, GIFT4 .... They are shown in their own"
        " commodity."
    )
    assert codes(r.card(step(measure="cost"))) == [], "a cost needs no price"
    assert codes(r.card(step(measure="unrealized_gain"))) == ["NO_PRICE"], "why the gains are empty"


def test_a_series_names_what_has_no_price_on_the_last_day_that_has_any(tmp_path: Path) -> None:
    legs = [("Assets:B", "3", "AAA"), ("Assets:B", "3", "BBB")]
    r = held(tmp_path, *legs, prices=("2026-02-10 AAA 5 USD", "2026-03-10 BBB 5 USD"))
    got = r.card(step(measure="value", every="month", start="2026-01-01", as_of="2026-03-31"))
    assert [(i["code"], i["args"]) for i in got["issues"]] == [
        ("NO_PRICE", {"count": 1, "date": "2026-02-28", "names": "BBB"})
    ]


def test_what_is_valued_at_cost_is_marked_and_counted(tmp_path: Path) -> None:
    """D6: a holding is a commodity in an account; two lots of it are one."""
    legs = [
        ("Assets:A", "8", "FUND", cost("12.50 USD")),
        ("Assets:A", "2", "FUND", cost("10.00 USD")),
        ("Assets:B", "1", "FUND", cost("10.00 USD")),
        ("Assets:B", "1", "VTI", cost("200.00 USD")),
    ]
    got = held(tmp_path, *legs, prices=PRICES).card(step(measure=ALL))
    assert table(got, *VALUE, "cost", "unrealized_gain") == [("380.00", False, True, "2", "2026-03-28", "330.00", None)]
    [one] = got["issues"]
    assert (one["severity"], said(one)) == (
        "note",
        "Including 2 holdings valued at cost on 2026-12-14: they have no price.",
    )


def test_a_series_says_when_it_was_last_valued_at_cost(tmp_path: Path) -> None:
    """Red team RT-F5: two had no price in January, one in February and none since."""
    legs = [("Assets:B", "3", "AAA", cost("5 USD")), ("Assets:B", "3", "BBB", cost("5 USD"))]
    r = held(tmp_path, *legs, prices=("2026-02-10 AAA 5 USD", "2026-03-10 BBB 5 USD"))
    for measure in ("value", "unrealized_gain"):
        got = r.card(step(measure=measure, every="month", start="2026-01-01", as_of="2026-04-30"))
        assert [(i["code"], i["args"]) for i in got["issues"]] == [
            ("VALUED_AT_COST", {"count": 1, "date": "2026-02-28"})
        ]


def test_sold_without_braces_and_no_price_is_what_is_left_in_itself(tmp_path: Path) -> None:
    """Red team RT-F1, with the money of the sale: 1 NOPR and 540 USD, not 1,040 USD."""
    legs = [
        ("Assets:B", "10", "NOPR", cost("50 USD")),
        ("Assets:B", "-9", "NOPR"),
        ("Assets:B", "540.00", "USD"),
    ]
    got = held(tmp_path, *legs).card(step(measure="value"))
    assert table(got, "currency", *VALUE) == [
        ("USD", "540.00", True, False, "0", None),
        ("NOPR", "1", False, False, "0", None),
    ]
    assert codes(got) == ["NO_PRICE"]


def test_paid_in_one_currency_and_valued_in_another_each_step_has_its_rows(tmp_path: Path) -> None:
    r = held(tmp_path, ("Assets:B", "10", "VTI", cost("100 USD")), prices=("2026-02-03 VTI 90 EUR",))
    assert table(r.card(step(measure="value", accounts=WORTH)), "currency", "value") == [("EUR", "900")]
    assert table(r.card(step(measure="cost")), "currency", "cost") == [("USD", "1000")]
    both = r.card(step(measure=ALL))
    assert table(both, "currency", *ALL, "priced", "valued_at_cost_count") == [
        ("USD", None, "1000", None, None, None),
        ("EUR", "900", None, None, True, "0"),
    ]


def test_a_gain_not_known_has_a_row_and_is_never_0(tmp_path: Path) -> None:
    """T11, also for a holding worth nothing."""
    r = held(tmp_path, ("Assets:B", "10", "VTI"), prices=("2026-02-03 VTI 0 USD",))
    assert table(r.card(step(measure="unrealized_gain")), "currency", "unrealized_gain") == [("USD", None)]
    assert table(r.card(step(measure="cost")), "currency", "cost") == [("USD", None)]


def test_negated_turns_the_amounts_and_nothing_else(r: Rig) -> None:
    got = r.card(step(measure=ALL, accounts=BROKER, sign="negated"))
    assert table(got, *ALL, "priced", "valued_at_cost_count") == [("-500.00", "-400.00", "-100.00", True, "0")]


def test_zeros_kept_show_each_currency_in_every_period(r: Rig) -> None:
    spec: dict[str, Any] = {"accounts": WORTH, "by": ["account"], "start": "2026-01-01", "as_of": "2026-01-05"}
    got = r.card(step(measure=ALL, every="day", zeros="keep", **spec))
    assert table(got, "period_to", "account", *ALL)[:6] == [
        ("2026-01-01", "Assets:Bank", "0", "0", "0"),
        ("2026-01-01", "Assets:Broker", "0", "0", "0"),
        ("2026-01-01", "Liabilities:Card", "0", "0", "0"),
        ("2026-01-02", "Assets:Bank", "1600.00", "1600.00", "0"),
        ("2026-01-02", "Assets:Broker", "0", "0", "0"),
        ("2026-01-02", "Liabilities:Card", "0", "0", "0"),
    ]
    assert len(got["frame"]["rows"]) == 15


def test_zeros_kept_add_no_currency_the_measure_says_nothing_in(tmp_path: Path) -> None:
    """Paid in USD and valued in EUR: no row says that a value in USD is missing, nor a cost in EUR."""
    r = held(tmp_path, ("Assets:B", "10", "VTI", cost("100 USD")), prices=("2026-02-03 VTI 90 EUR",))
    for measure, currency, amount in (("value", "EUR", "900"), ("cost", "USD", "1000")):
        got = r.card(step(measure=measure, zeros="keep"))
        assert table(got, "currency", measure) == [(currency, amount)]


def test_zeros_kept_value_each_day_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verifier V-F6; and a currency that comes on the last day has its row from the first."""
    asked: list[date] = []
    parts = HeldOn.parts

    def counted(self: HeldOn, day: date) -> Any:
        asked.append(day)
        return parts(self, day)

    monkeypatch.setattr(HeldOn, "parts", counted)
    prices = ("2026-02-03 VTI 90 EUR", "2026-03-03 VTI 110 USD")
    r = held(tmp_path, ("Assets:B", "10", "VTI"), prices=prices)
    got = r.card(step(measure="value", every="month", start="2026-02-01", as_of="2026-03-31", zeros="keep"))
    assert table(got, "period", "currency", "value") == [
        ("2026-02", "USD", None),
        ("2026-02", "EUR", "900"),
        ("2026-03", "USD", "1100"),
        ("2026-03", "EUR", None),
    ]
    assert asked == [date(2026, 2, 28), date(2026, 3, 31)]


def test_how_many_are_valued_at_cost_is_never_added(r: Rig) -> None:
    """A holding with lots paid in two currencies counts in two rows."""
    add = fn("sum", "groupBy", "main", key="account", sum=["valued_at_cost_count"])
    assert codes(r.card(step(measure="value", by=["account"]), add)) == ["NOT_ADDITIVE"]


SPENT = (
    txn("2026-01-02", ("Assets:B", "1000.00", "USD"), ("Equity:O", "-1000.00", "USD")),
    txn("2026-01-05", ("Assets:B", "10", "VTI", cost("100 USD")), ("Assets:B", "-1000.00", "USD")),
)
"""10 VTI bought with the account's own cash, all of it."""


def test_cash_spent_to_nothing_is_no_value_of_0(tmp_path: Path) -> None:
    """Red team R2-F1: 1,000 USD paid, 900 EUR worth, and 0.00 USD beside the cost would read as a total loss."""
    r = rig(tmp_path, Held(txns=SPENT, prices=("2026-02-01 VTI 90 EUR",)))
    for zeros in ("omit", "keep"):
        for by in ([], ["account"]):
            got = r.card(step(measure=ALL, by=by, accounts=WORTH, zeros=zeros))
            assert table(got, "currency", *ALL, "priced") == [
                ("USD", None, "1000", None, None),
                ("EUR", "900", None, None, True),
            ]
    assert table(r.card(step(measure="value", accounts=WORTH)), "currency", "value") == [("EUR", "900")]


def test_an_emptied_account_costs_nothing_in_its_currency_and_says_so_only_when_kept(tmp_path: Path) -> None:
    """R2-F1 the other way round: EUR once held are no cost of 0 EUR beside 900 EUR of value."""
    emptied = (
        txn("2026-01-02", ("Assets:C", "50.00", "EUR")),
        txn("2026-01-03", ("Assets:C", "-50.00", "EUR")),
        txn("2026-01-03", ("Assets:D", "5.00", "INR")),
        txn("2026-01-04", ("Assets:D", "-5.00", "INR")),
    )
    r = rig(tmp_path, Held(txns=(*emptied, *SPENT), prices=("2026-02-01 VTI 90 EUR",)))
    whole = [("USD", None, "1000", None), ("EUR", "900", None, None)]
    assert table(r.card(step(measure=ALL, accounts=WORTH)), "currency", *ALL) == whole
    kept = r.card(step(measure=ALL, accounts=WORTH, zeros="keep"))
    assert table(kept, "currency", *ALL) == [*whole, ("INR", "0", "0", "0")]
    alone = {"under": ["Assets:C"]}
    assert r.card(step(measure=ALL, by=["account"], accounts=alone))["frame"]["rows"] == []
    only = r.card(step(measure=ALL, by=["account"], accounts=alone, zeros="keep"))
    assert table(only, "account", "currency", *ALL) == [("Assets:C", "EUR", "0", "0", "0")]


def test_what_is_held_and_owed_to_the_cent_is_a_true_0(tmp_path: Path) -> None:
    more = (txn("2026-01-06", ("Assets:C", "300.00", "USD"), ("Liabilities:Card", "-300.00", "USD")),)
    r = rig(tmp_path, Held(txns=(*SPENT, *more), prices=("2026-02-01 VTI 90 EUR",)))
    got = r.card(step(measure=ALL, accounts=WORTH))
    assert table(got, "currency", *ALL) == [("USD", "0.00", "1000.00", None), ("EUR", "900", None, None)]


@pytest.mark.parametrize("paid", [None, "100 USD"])
def test_zeros_kept_are_no_figure_of_what_is_valued_in_another_currency_then(tmp_path: Path, paid: str | None) -> None:
    """Red team R2-F4: priced in USD, in EUR in February, and in USD again. In February it is 900 EUR and not 0 USD,
    whether its cost is known or not; in December, before it was bought, 0 is true."""
    leg = ("Assets:C", "10", "VTI") if paid is None else ("Assets:C", "10", "VTI", cost(paid))
    days = ("2026-01-05 VTI 100 USD", "2026-02-05 VTI 90 EUR", "2026-03-05 VTI 110 USD")
    r = held(tmp_path, leg, prices=days if paid is None else days[1:])
    got = r.card(step(measure="value", every="month", start="2025-12-01", as_of="2026-03-31", zeros="keep"))
    assert table(got, "period", "currency", "value") == [
        ("2025-12", "USD", "0"),
        ("2025-12", "EUR", "0"),
        ("2026-01", "USD", "1000"),
        ("2026-01", "EUR", None),
        ("2026-02", "USD", None),
        ("2026-02", "EUR", "900"),
        ("2026-03", "USD", "1100"),
        ("2026-03", "EUR", None),
    ]


MOVED = (
    txn("2026-01-02", ("Assets:Old", "5000.00", "USD"), ("Income:Salary", "-5000.00", "USD")),
    txn("2026-02-02", ("Assets:Broker", "10", "VTI", cost("400 USD")), ("Assets:Old", "-4000.00", "USD")),
    txn("2026-03-02", ("Assets:New", "1000.00", "USD"), ("Assets:Old", "-1000.00", "USD")),
)
"""The owner's example: the old bank is emptied; the new one holds 1,000.00 and the broker what cost 4,000."""


@pytest.mark.parametrize("beside", ["flow", "balance"])
def test_an_account_that_holds_nothing_costs_and_gains_0(tmp_path: Path, beside: str) -> None:
    """The owner, 2027-01-01, "All as recommended": the total is 5,000, by every way of adding, and the step's own."""
    r = rig(tmp_path, Held(txns=MOVED, prices=("2026-03-03 VTI 450 USD",)))
    more = {"start": "2026-02-15"} if beside == "flow" else {}
    for zeros in ("omit", "keep"):
        rows = step(measure=[beside, *ALL], by=["account"], accounts=WORTH, zeros=zeros, **more)
        if beside == "flow" or zeros == "keep":
            assert ("Assets:Old", "0", "0", "0") in table(r.card(rows), "account", *ALL)
        own = table(r.card(step(measure=[beside, *ALL], accounts=WORTH, zeros=zeros, **more)), "currency", *ALL)
        assert own[0] == ("USD", "5500.00", "5000.00", "500")
        group = r.card(rows, fn("f", "groupBy", "main", key="currency", sum=["cost", "unrealized_gain"]))
        assert table(group, "currency", "cost", "unrealized_gain")[0] == ("USD", "5000.00", "500")
        total = r.card(rows, fn("f", "appendTotal", "main", field="cost", labelField="account"))
        assert ("Total", "USD", "5000.00") in table(total, "account", "currency", "cost")


def test_what_holds_something_of_another_place_is_not_nothing(tmp_path: Path) -> None:
    """Round 2's R2-F1 and R2-F4 stay closed beside a flow: 1,000 USD paid out for units whose cost nobody recorded,
    worth 900 EUR, are no 0 USD; nor are 10 VTI worth 0 VTI."""
    out = ("Assets:B", "-1000.00", "USD")
    paid = txn("2026-01-02", ("Assets:B", "1000.00", "USD"))
    whole = step(measure=["flow", *ALL], by=["account"], accounts=WORTH, start="2026-01-05")
    for n, (leg, usd, eur) in enumerate(
        (
            (("Assets:B", "10", "VTI"), (None, None, None), ("900", None, None)),
            (("Assets:B", "10", "VTI", cost("100 USD")), (None, "1000", None), ("900", None, None)),
        )
    ):
        (tmp_path / str(n)).mkdir()
        txns = (paid, txn("2026-01-05", leg, out))
        r = rig(tmp_path / str(n), Held(txns=txns, prices=("2026-02-01 VTI 90 EUR",)))
        got = {row[0]: row[1:] for row in table(r.card(whole), "currency", *ALL)}
        assert got == {"USD": usd, "EUR": eur, "VTI": (None, None, None)}


def test_a_currency_an_account_is_out_of_is_0_beside_what_it_holds_in_another(tmp_path: Path) -> None:
    """Every cost is known: the broker holds what was bought for USD and has spent its EUR, the bank holds 80 EUR."""
    txns = (
        txn("2026-01-02", ("Assets:B", "50.00", "EUR"), ("Assets:B", "1", "VTI", cost("100 USD"))),
        txn("2026-02-02", ("Assets:B", "-50.00", "EUR"), ("Assets:C", "80.00", "EUR")),
    )
    r = rig(tmp_path, Held(txns=txns, prices=("2026-02-01 VTI 110 USD",)))
    rows = step(measure=["flow", "cost"], by=["account"], accounts=WORTH, start="2026-02-01")
    got = r.card(rows, fn("f", "groupBy", "main", key="currency", sum=["cost"]))
    assert (sorted(table(got, "currency", "cost")), codes(got)) == ([("EUR", "80.00"), ("USD", "100")], [])


@pytest.mark.parametrize(
    "odd",
    [
        [("Assets:B", "6", "VXUS", cost("100 USD"))],
        [("Assets:B", "6", "VOO", cost("100 USD")), ("Assets:B", "-1", "VOO")],
    ],
    ids=["paid in USD and valued in EUR", "some units with no recorded cost"],
)
def test_one_holding_out_of_its_place_keeps_every_0_back(tmp_path: Path, odd: list[Any]) -> None:
    """Beside VTI, paid and valued in USD: INR moved through the account are then no cost of 0 INR."""
    txns = (
        txn("2026-01-05", ("Assets:B", "10", "VTI", cost("100 USD")), *odd),
        txn("2026-02-02", ("Assets:B", "50.00", "INR")),
        txn("2026-02-03", ("Assets:B", "-70.00", "INR")),
        txn("2026-02-04", ("Assets:B", "20.00", "INR"), ("Assets:C", "20.00", "INR")),
    )
    prices = ("2026-01-09 VTI 120 USD", "2026-01-09 VOO 120 USD", "2026-01-09 VXUS 90 EUR")
    for n, (book, zero) in enumerate(((txns, None), ((txn("2026-01-05", txns[0].legs[0]), *txns[1:]), "0"))):
        (tmp_path / str(n)).mkdir()
        r = rig(tmp_path / str(n), Held(txns=book, prices=prices))
        got = r.card(step(measure=["flow", *ALL], by=["account"], accounts=WORTH, start="2026-02-03"))
        cells = {row[:2]: row[2:] for row in table(got, "account", "currency", *ALL)}
        assert cells["Assets:B", "INR"] == (zero, zero, zero)


def test_zeros_kept_say_no_0_of_a_commodity_held(tmp_path: Path) -> None:
    got = held(tmp_path, ("Assets:B", "10", "VTI", cost("100 USD")), prices=PRICES).card(
        step(measure=["balance", *ALL], zeros="keep")
    )
    assert table(got, "currency", "balance", *ALL) == [
        ("USD", "0", "2500.00", "1000", "1500.00"),
        ("VTI", "10", None, None, None),
    ]


def test_an_added_total_is_the_steps_own_or_empty_where_the_limit_says(tmp_path: Path) -> None:
    """Over random books (V3-F1): cost, gain and value, alone and beside a flow or a balance, zeros kept or not. An
    added total is the step's own; or it is empty where that is too, or where some holding then has an unknown cost,
    no price, or a value in another currency than it was paid in (B.4's stated limit)."""
    rng = random.Random(2532)  # noqa: S311 (a fixed seed)
    same = empty = 0
    for n in range(25):
        txns: list[Txn] = []
        for _ in range(rng.randrange(4, 12)):
            account = rng.choice(["Assets:A", "Assets:B", "Assets:B:X", "Liabilities:C"])
            day = f"2026-0{rng.randrange(1, 4)}-{rng.randrange(1, 28):02}"
            if rng.random() < 0.45:
                leg: Any = (account, rng.choice(["5.00", "-5.00"]), rng.choice(["USD", "EUR"]))
            else:
                paid = rng.choice([None, "2 USD", "3 USD", "3 USD", "4 EUR"])
                leg = (account, rng.choice(["1", "2", "-1"]), rng.choice(["VTI", "BTC"]))
                leg = leg if paid is None else (*leg, cost(paid))
            txns.append(txn(day, leg))
        pairs = [(c, q) for c in ("VTI", "BTC") for q in ("USD", "EUR") if rng.random() < 0.6]
        prices = tuple(f"2026-01-01 {c} {rng.randrange(1, 9)} {q}" for c, q in pairs)
        (tmp_path / str(n)).mkdir()
        r = rig(tmp_path / str(n), Held(txns=txns, prices=prices))
        asked: list[tuple[list[str], str]] = [
            (["flow", *ALL], "omit"), (["flow", "cost"], "omit"), (["balance", *ALL], "omit"), (ALL, "omit"),
            (["flow", *ALL], "keep"), (["cost"], "keep"),
        ]  # fmt: skip
        cards: list[dict[str, Any]] = []
        for at, (measures, zeros) in enumerate(asked):
            spec: dict[str, Any] = {"measure": measures, "zeros": zeros}
            spec |= {"start": "2026-02-15"} if "flow" in measures else {}
            shown = [m for m in measures if m in ALL]
            rows = step(by=["account"], **spec)
            add = fn("f", "groupBy", "main", key="currency", sum=shown)
            cards += [card(f"own{at}", step(**spec)), card(f"sum{at}", rows, add), card(f"rows{at}", rows)]
        cards.append(card("held", step(measure=ALL, by=["account"])))
        answers = r.run(board(*cards))["widgets"]
        odd = [row for row in table(answers[-1], "currency", *ALL) if row[3] is None]
        for at, (measures, _) in enumerate(asked):
            shown = [m for m in measures if m in ALL]
            own: dict[str, Any] = {row[0]: row[1:] for row in table(answers[3 * at], "currency", *shown)}
            for currency, *sums in table(answers[3 * at + 1], "currency", *shown):
                for m, whole, added in zip(shown, own.get(currency, ["0"] * len(shown)), sums, strict=True):
                    if whole is not None and added is None:
                        if currency not in ("VTI", "BTC"):  # what is held of them is worth and cost something else
                            assert odd, (n, measures, currency, m, whole)
                            assert m != "value", (n, measures, currency, whole)
                        empty += 1
                    else:
                        assert (whole is None) == (added is None), (n, measures, currency, m, whole, added)
                        assert Decimal(whole or 0) == Decimal(added or 0), (n, measures, currency, m)
                        same += 1
    assert same > 20 * empty


ELSEWHERE = [
    ("Assets:A", "10", "VTI", cost("100 USD")),
    ("Assets:A", "6", "VXUS", cost("100 USD")),
    ("Assets:B", "1", "VXUS", cost("100 USD")),
]
"""The owner's example: VTI worth 1,200 USD, and VXUS, bought for USD too, with a price in EUR alone."""


@pytest.mark.parametrize("measure", ["value", "unrealized_gain", ["cost", "value"], ALL])
def test_a_holding_valued_in_another_currency_than_paid_is_named(tmp_path: Path, measure: Any) -> None:
    """The owner, 2027-01-01, "All as recommended": the amounts stay, and a note says why they are not of one thing."""
    r = held(tmp_path, *ELSEWHERE, prices=("2026-02-01 VTI 120 USD", "2026-02-01 VXUS 90 EUR"))
    got = r.card(step(measure=measure))
    if measure == ALL:
        assert table(got, "currency", *ALL) == [("USD", "1200", "1700", None), ("EUR", "630", None, None)]
    [one] = got["issues"]
    assert (one["code"], one["severity"]) == ("VALUED_ELSEWHERE", "note")
    assert said(one) == (
        "2 holdings bought in one currency are valued in another on 2026-12-14, having no price in the first: VXUS"
        " (USD, valued in EUR)."
    )
    assert codes(r.card(step(measure="cost"))) == [], "a cost reads no price"


def test_only_what_has_no_price_in_the_currency_paid_is_named_and_three_of_many(tmp_path: Path) -> None:
    legs = [("Assets:A", "1", f"H{n}", cost("5 USD" if n % 2 else "5 INR")) for n in range(7)]
    legs += [("Assets:B", "1", "TWO", cost("5 USD")), ("Assets:B", "1", "TWO", cost("5 INR")), ("Assets:B", "1", "TWO")]
    legs += [("Assets:D", "1", "ZED", cost("5 USD")), ("Assets:D", "1", "ZED", cost("5 INR"))]
    legs += [("Assets:C", "1", "FREE"), ("Assets:C", "1", "NONE", cost("5 USD")), ("Assets:C", "9", "USD")]
    names = [*(f"H{n}" for n in range(7)), "TWO", "ZED", "FREE"]
    got = held(tmp_path, *legs, prices=tuple(f"2026-02-01 {name} 9 EUR" for name in names)).card(step(measure="value"))
    found = {one["code"]: one["args"] for one in got["issues"]}
    assert found["VALUED_ELSEWHERE"] == {
        "count": 8,
        "date": "2026-12-14",
        "names": "H0 (INR, valued in EUR), H1 (USD, valued in EUR), H2 (INR, valued in EUR) ...",
    }


def test_a_series_names_it_on_the_last_day_it_is_so(tmp_path: Path) -> None:
    """Paid in USD: at cost in January, in EUR in February and March, and in USD since April."""
    r = held(tmp_path, ("Assets:A", "1", "VTI", cost("5 USD")), prices=("2026-02-01 VTI 9 EUR", "2026-04-01 VTI 8 USD"))
    got = r.card(step(measure="value", every="month", start="2026-01-01", as_of="2026-04-30"))
    days = {one["code"]: one["args"]["date"] for one in got["issues"]}
    assert days == {"VALUED_AT_COST": "2026-01-31", "VALUED_ELSEWHERE": "2026-03-31"}


def test_by_an_accounts_metadata(tmp_path: Path) -> None:
    book = Held(
        txns=TXNS,
        prices=PRICES,
        opens={"Assets:Broker": {"institution": "Harbor"}, "Assets:Bank": {"institution": "Oak"}},
    )
    got = rig(tmp_path, book).card(step(measure="value", by=["meta.institution"], accounts={"kind": ["Assets"]}))
    assert table(got, "meta.institution", "value") == [("Harbor", "500.00"), ("Oak", "1200.00")]


@pytest.mark.parametrize("measure", ALL)
def test_a_day_no_calendar_has_is_refused_before_a_price_is_asked(r: Rig, measure: str) -> None:
    """The merge with S2535: the days are the catalog's own types' to check, written or from a parameter."""
    for more in ({"as_of": "2026-02-30"}, {"every": "month", "start": "2026-02-30"}):
        got = r.card(step(measure=measure, **more))
        assert got["status"] == "error"
        assert "the calendar has no such day" in said(got["issues"][0])


@pytest.mark.parametrize(
    ("more", "why"),
    [
        ({"by": ["payee"]}, '"cost" is what an account holds on a day'),
        ({"where": {"tag": "trip"}}, '"cost" is what an account holds on a day'),
        ({"end": "2026-03-31"}, '"cost" is of the day "as_of"'),
        ({"start": "2026-03-31"}, '"cost" is of the day "as_of"'),
    ],
)
def test_what_a_balance_refuses_a_value_does_and_in_its_own_name(r: Rig, more: dict[str, Any], why: str) -> None:
    got = r.card(step(measure="cost", **more))
    assert got["status"] == "error"
    assert why in said(got["issues"][0])


@pytest.mark.parametrize(
    ("operating", "currency", "amount"),
    [
        (("USD",), "USD", "1100"),
        (("INR", "EUR", "USD"), "EUR", "900"),
        (("USD", "EUR"), "USD", "1100"),
        ((), "EUR", "900"),
    ],
)
def test_two_currencies_of_one_day_go_by_the_default_one_else_the_last_line(
    tmp_path: Path, operating: tuple[str, ...], currency: str, amount: str
) -> None:
    """The owner, 2027-01-01: "as recommended for all 3", with the ledger's `operating_currency` in its order; on the
    day and in a series."""
    prices = ("2026-02-03 VTI 110 USD", "2026-02-03 VTI 90 EUR")
    r = held(tmp_path, ("Assets:B", "10", "VTI"), prices=prices, operating=operating)
    for series in ({}, {"every": "month", "start": "2026-02-01", "as_of": "2026-02-28"}):
        got = r.card(step(measure="value", **series))
        assert (table(got, "currency", "value"), codes(got)) == ([(currency, amount)], [])


def test_a_known_cost_reads_no_price(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verifier V-F1: a cost needs no price."""

    def never(*_: Any) -> Any:
        raise AssertionError

    marks = {**CASH, "GBP": True}
    r = held(tmp_path, ("Assets:B", "10", "VTI", cost("70 GBP")), prices=("2026-02-03 VTI 90 EUR",), marks=marks)
    monkeypatch.setattr(Reader, "prices", never)
    for zeros in ("omit", "keep"):
        got = r.card(step(measure="cost", zeros=zeros))
        assert (table(got, "currency", "cost"), codes(got)) == ([("GBP", "700")], [])
    both = r.card(step(measure=["balance", "cost"]))
    assert table(both, "currency", "balance", "cost") == [("GBP", "0", "700"), ("VTI", "10", None)]


def test_what_is_money_is_the_mirrors_mark(tmp_path: Path) -> None:
    """A fund declared cash and dollars held at cost stay what they are; AMD, held only at cost, is a holding."""
    legs = [
        ("Assets:B", "50", "LIQUID", cost("1000 INR")),
        ("Assets:B", "100.00", "USD", cost("83 INR")),
        ("Assets:B", "6", "AMD", cost("150 USD")),
    ]
    marks = {"USD": True, "INR": True, "LIQUID": True, "AMD": False}
    prices = ("2026-02-02 LIQUID 1001 INR", "2026-02-02 USD 84 INR", "2026-02-02 AMD 160 USD")
    got = held(tmp_path, *legs, prices=prices, marks=marks).card(step(measure=ALL))
    assert table(got, "currency", *ALL) == [("USD", "1060.00", "1000.00", "60"), ("LIQUID", "50", "50", "0")]


def test_one_run_reads_the_prices_once_and_a_ledger_without_holdings_never(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    read: list[date] = []
    prices = Reader.prices

    def counted(self: Reader, today: date, look: Any) -> Any:
        read.append(today)
        return prices(self, today, look)

    monkeypatch.setattr(Reader, "prices", counted)
    r = rig(tmp_path, Held(txns=TXNS, prices=PRICES))
    r.run(
        board(card("bank", step(measure="value", accounts={"under": ["Assets:Bank"]})), card("f", step(measure="flow")))
    )
    assert read == []
    r.run(board(card("a", step(measure="value")), card("b", step(measure="cost", every="month"))))
    assert read == [NOW.date()]


@pytest.mark.parametrize("ends", [_TimeUp, Stopped])
@pytest.mark.parametrize(
    "where", ["app.measures.holdings.LOOK_EVERY", "app.mirror.listing.LOOK_EVERY", "app.mirror.prices.LOOK_EVERY"]
)
def test_a_stop_is_seen_while_holdings_and_prices_are_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ends: type[Exception], where: str
) -> None:
    """Each loop on its own: with its step made small, past the looks there are without it only its own can be next."""
    legs = [("Assets:B", "1", "VTI", cost("10 USD"))] * 300
    prices = tuple(f"2026-01-{1 + n % 28:02} P{n} 1 USD" for n in range(300))
    r = held(tmp_path, *legs, prices=prices)
    doc = board(card("c", step(measure="value", as_of="2026-01-31")))
    looks: list[int] = []
    stop_at = [0]

    def tick(_: object) -> None:
        looks.append(1)
        if len(looks) == stop_at[0]:
            raise ends

    monkeypatch.setattr("app.recipes.usecases.run._Steps.tick", tick)
    r.run(doc)
    usual = len(looks)
    monkeypatch.setattr(where, 3)
    looks.clear()
    assert table(r.run(doc)["widgets"][0], "value") == [("3000",)]
    assert len(looks) > usual + 50
    stop_at[0] = len(looks) // 2
    looks.clear()
    if ends is Stopped:
        assert r.refused(doc)[1]["code"] == "MIRROR_UNAVAILABLE"
    else:
        assert [codes(one) for one in r.run(doc)["widgets"]] == [["RUN_DEADLINE"]]
    assert len(looks) == stop_at[0]


def test_prices_that_cannot_be_read_are_no_figure(tmp_path: Path) -> None:
    r = rig(tmp_path, Held(txns=TXNS, prices=PRICES))
    con = sqlite3.connect(r.mirror / GEN1)
    con.execute("UPDATE m_prices SET quote_number = 'many'")
    con.commit()
    con.close()
    assert r.refused(board(card("c", step(measure="value"))))[1]["code"] == "MIRROR_UNAVAILABLE"
