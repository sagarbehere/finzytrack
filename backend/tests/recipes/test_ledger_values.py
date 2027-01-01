"""`value`, `cost` and `unrealized_gain` in the `ledger` step (S2532, BC13; B-core Part A "Finance meaning", B.4, B.15a
T11, D6, D23; I-investments B.2a): accounts, days, series, notes and refusals. The figures of each holding are
`tests/domain/test_valuation.py`'s and Beancount's (`tests/investments/test_valuation_oracle.py`). Every figure here is
worked out by hand; today is 2026-12-14."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.mirror.reader import Reader
from app.recipes.usecases.run import Stopped, _TimeUp  # pyright: ignore[reportPrivateUsage]
from tests.recipes.holdings_support import CASH, Held, cost
from tests.recipes.ledger_support import NOW, board, card, rig, step, table, txn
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
    for asked in ([ALL[2], ALL[0]], ["cost"], ["unrealized_gain"], ["balance", *ALL]):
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
    for by in ([], ["account"]):
        got = r.card(step(measure=ALL, by=by, accounts=WORTH))
        assert table(got, "currency", *ALL, "priced") == [
            ("USD", None, "1000", None, None),
            ("EUR", "900", None, None, True),
        ]
    assert table(r.card(step(measure="value", accounts=WORTH)), "currency", "value") == [("EUR", "900")]


def test_an_emptied_account_has_no_row_and_empties_no_total(tmp_path: Path) -> None:
    """R2-F1 the other way round: EUR once held are no cost of 0 EUR beside 900 EUR of value. And red team R4-F1: the
    bank emptied for VXUS, priced in EUR alone, is no value of 0 USD in an added total."""
    emptied = (txn("2026-01-02", ("Assets:C", "50.00", "EUR")), txn("2026-01-03", ("Assets:C", "-50.00", "EUR")))
    r = rig(tmp_path, Held(txns=(*emptied, *SPENT), prices=("2026-02-01 VTI 90 EUR",)))
    whole = [("USD", None, "1000", None), ("EUR", "900", None, None)]
    rows = step(measure=ALL, by=["account"], accounts=WORTH)
    assert table(r.card(step(measure=ALL, accounts=WORTH)), "currency", *ALL) == whole
    assert {row[0] for row in table(r.card(rows), "account")} == {"Assets:B"}
    assert table(r.card(rows, fn("f", "groupBy", "main", key="currency", sum=ALL)), "currency", *ALL) == whole


def test_what_is_held_and_owed_to_the_cent_is_a_true_0(tmp_path: Path) -> None:
    more = (txn("2026-01-06", ("Assets:C", "300.00", "USD"), ("Liabilities:Card", "-300.00", "USD")),)
    r = rig(tmp_path, Held(txns=(*SPENT, *more), prices=("2026-02-01 VTI 90 EUR",)))
    got = r.card(step(measure=ALL, accounts=WORTH))
    assert table(got, "currency", *ALL) == [("USD", "0.00", "1000.00", None), ("EUR", "900", None, None)]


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


def test_three_names_are_all_of_them_and_say_no_more(tmp_path: Path) -> None:
    """Verifier V4-F5."""
    legs = [("Assets:A", "1", f"H{n}", cost("5 USD")) for n in range(3)]
    got = held(tmp_path, *legs, prices=tuple(f"2026-02-01 H{n} 9 EUR" for n in range(3))).card(step(measure="value"))
    [one] = got["issues"]
    assert one["args"]["names"] == "H0 (USD, valued in EUR), H1 (USD, valued in EUR), H2 (USD, valued in EUR)"


def test_long_names_are_cut_between_them(tmp_path: Path) -> None:
    """Red team R4-F6: an argument of a note is cut at 120 characters, and then within a pair."""
    names = ["VANGUARD-TOTAL-INTL-BND", "VANGUARD-TOTAL-INTL-STK", "VANGUARD-TOTAL-WORLD-ST"]
    legs = [("Assets:A", "1", name, cost("5 USD")) for name in names]
    got = held(tmp_path, *legs, prices=tuple(f"2026-02-01 {n} 9 EUR" for n in names)).card(step(measure="value"))
    [one] = got["issues"]
    assert one["args"]["count"] == 3
    assert one["args"]["names"] == ", ".join(f"{name} (USD, valued in EUR)" for name in names[:2]) + " ..."


@pytest.mark.parametrize(("long", "shown"), [(116, 3), (117, 2), (120, 2)])
def test_names_whose_dots_do_not_fit_are_cut_between_them_too(tmp_path: Path, long: int, shown: int) -> None:
    """Verifier V5-F2: three pairs of 116 characters have room for " ..." within 120, and of 117 they have not."""
    names = ["A" * 17, "B" * 17, "C" * (long - 3 * len(" (USD, valued in EUR)") - 2 * len(", ") - 34), "D"]
    legs = [("Assets:A", "1", name, cost("5 USD")) for name in names]
    got = held(tmp_path, *legs, prices=tuple(f"2026-02-01 {n} 9 EUR" for n in names)).card(step(measure="value"))
    [one] = got["issues"]
    pairs = [f"{name} (USD, valued in EUR)" for name in names]
    assert len(", ".join(pairs[:3])) == long
    assert one["args"]["names"] == ", ".join(pairs[:shown]) + " ..."


def test_worth_0_in_a_currency_it_was_not_paid_in_is_a_row_only_beside_a_gain_not_known(tmp_path: Path) -> None:
    """Verifier V5-F2: 6 VXUS paid in USD and priced at 0 EUR. Nothing was paid in EUR, so the empty cost is none."""
    r = held(tmp_path, ("Assets:B", "6", "VXUS", cost("100 USD")), prices=("2026-02-01 VXUS 0 EUR",))
    assert table(r.card(step(measure=["value", "cost"])), "currency", "value", "cost") == [("USD", None, "600")]
    both = [("USD", None, "600", None), ("EUR", "0", None, None)]
    assert table(r.card(step(measure=ALL)), "currency", *ALL) == both


def test_an_added_total_may_be_empty_where_the_steps_own_is_known(tmp_path: Path) -> None:
    """B.4's stated limit, round 5: 10 BONUS worth 0 have no row by account, and 1 BTC paid for SOL has one that a
    balance alone stands for."""
    (tmp_path / "coin").mkdir()
    legs = [("Assets:A", "10", "BONUS", cost("0 USD")), ("Assets:B", "6", "VXUS", cost("100 USD"))]
    r = held(tmp_path, *legs, prices=("2026-02-01 BONUS 0 USD", "2026-02-01 VXUS 90 EUR"))
    add = fn("f", "groupBy", "main", key="currency", sum=ALL)
    assert table(r.card(step(measure=ALL)), "currency", "value", "cost")[0] == ("USD", "0", "600")
    assert table(r.card(step(measure=ALL, by=["account"]), add), "currency", "value", "cost")[0] == ("USD", None, "600")
    legs = [("Assets:A", "1", "BTC", cost("50000 USD")), ("Assets:B", "100", "SOL", cost("0.002 BTC"))]
    r = held(tmp_path / "coin", *legs, prices=("2026-02-01 BTC 60000 USD", "2026-02-01 SOL 0.003 BTC"))
    spec: dict[str, Any] = {"measure": ["balance", *ALL]}
    own = {row[0]: row[1:] for row in table(r.card(step(**spec)), "currency", *ALL)}
    added = {row[0]: row[1:] for row in table(r.card(step(by=["account"], **spec), add), "currency", *ALL)}
    assert (own["BTC"], added["BTC"]) == (("0.300", "0.200", "0.100"), ("0.300", None, None))


def test_a_series_has_no_row_when_nothing_is_held_at_the_end_and_in_the_middle_too(tmp_path: Path) -> None:
    """Red team RT5-1: the newest row of a series is not today's figure."""
    txns = [
        txn("2026-02-02", ("Assets:B", "100", "VTI", cost("100 USD"))),
        txn("2026-04-02", ("Assets:B", "-100", "VTI", cost("100 USD"))),
        txn("2026-09-02", ("Assets:B", "50", "VTI", cost("120 USD"))),
        txn("2026-11-02", ("Assets:B", "-50", "VTI", cost("120 USD"))),
    ]
    r = rig(tmp_path, Held(txns=txns, prices=("2026-02-03 VTI 110 USD", "2026-10-01 VTI 131 USD")))
    got = r.card(step(measure="value", every="month", start="2026-01-01", as_of="2026-12-14"))
    found = table(got, "period", "value")
    assert [month for month, _ in found] == ["2026-02", "2026-03", "2026-09", "2026-10"]
    assert found[-1] == ("2026-10", "6550")
    assert r.card(step(measure="value"))["frame"]["rows"] == []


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


@pytest.mark.parametrize("measure", [["flow", one] for one in ALL] + [["unrealized_gain", "balance", "flow"]])
def test_what_moved_and_what_is_held_are_not_of_one_step(r: Rig, measure: list[str]) -> None:
    """The owner, 2027-01-01: "B". The run, `check_only` and `validate` refuse it at `measure`, and say what to do;
    also where the other keys come from parameters. Each alone runs, and a balance beside either."""
    for spec in ({}, {"from": "{{params.day}}", "every": "month"}):
        drawn = card("card", {"id": "main", "kind": "ledger", "ledger": {"measure": measure, **spec}})
        doc = {**board(drawn), "params": [{"name": "day", "type": "date", "default": "2026-01-01"}]}
        found = [r.run(doc, check_only=only)["widgets"][0] for only in (False, True)]
        assert [(one["status"], one["frame"]) for one in found] == [("error", None)] * 2
        issues = [one["issues"] for one in found]
        checked = r.post("dashboards.validate", {"document": doc}).json()["data"]["issues"]
        for got in (*issues, [one for one in checked if one["severity"] == "error"]):
            [one] = got
            assert (one["code"], one["path"]) == ("BAD_VALUE", "/widgets/0/steps/0/ledger/measure")
            held = next(name for name in ALL if name in measure)
            assert said(one) == (
                f'This value is not allowed here: "flow" is over time, "{held}" on a day: make two steps and two cards,'
                ' "Moved this year" and "What I hold".'
            )
    for fine in (["flow"], ["flow", "balance"], ["balance", measure[0] if measure[0] != "flow" else measure[1]]):
        assert r.card(step(measure=fine))["status"] == "ok"


def test_of_both_refusals_in_one_step_the_measures_is_said(r: Rig) -> None:
    """Verifier V5-F2: one thing at a time, and the first is the one that makes two cards of it."""
    got = r.card(step(measure=["flow", "value"], zeros="keep"))
    assert [(one["code"], one["path"]) for one in got["issues"]] == [("BAD_VALUE", "/widgets/0/steps/0/ledger/measure")]


@pytest.mark.parametrize("measure", [*ALL, ["balance", "cost"]])
@pytest.mark.parametrize("sent", [None, "keep"])
def test_zeros_are_not_kept_beside_what_holdings_are_worth(r: Rig, measure: Any, sent: str | None) -> None:
    """The owner, 2027-01-01: "A". At `zeros`, by the run, `check_only` and `validate`; from a parameter by the run."""
    written = "keep" if sent is None else "{{params.z}}"
    doc = {
        **board(card("card", step(measure=measure, zeros=written))),
        "params": [
            {
                "name": "z",
                "type": "select",
                "options": [{"value": v, "label": v} for v in ("keep", "omit")],
                "default": "keep",
            }
        ],
    }
    found = [r.run(doc, check_only=only)["widgets"][0] for only in (False, True)]
    assert [(one["status"], one["frame"]) for one in found] == [("error", None)] * 2
    issues = [one["issues"] for one in found]
    if sent is None:
        checked = r.post("dashboards.validate", {"document": doc}).json()["data"]["issues"]
        issues.append([one for one in checked if one["severity"] == "error"])
    held = measure if isinstance(measure, str) else "cost"
    for [one] in issues:
        assert (one["code"], one["path"]) == ("BAD_VALUE", "/widgets/0/steps/0/ledger/zeros")
        assert said(one) == (
            f'This value is not allowed here: leave it out beside "{held}": it makes totals wrong; a step of only'
            ' "balance" or "flow" can keep its zeros.'
        )
    for fine in ({"measure": measure, "zeros": "omit"}, {"measure": ["flow", "balance"], "zeros": "keep"}):
        assert r.card(step(accounts=WORTH, **fine))["status"] == "ok"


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
    got = r.card(step(measure="cost"))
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
