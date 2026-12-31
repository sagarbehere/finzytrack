"""The `ledger` step's `balance` and `flow` through `dashboards.run` (S2522, BC12a's first part).

Spec: `design/specs/verticals/B-dashboards-core.md` Part A "Finance meaning", B.4 and B.15a (T10, T13, D21, D22),
`B-dashboards-boards.md` B.8 items 4, 5, 7, 14, 16; ADR-0025 as amended 2026-12-17; conventions §3. Every expected
figure is worked out by hand from `ledger_support.BOOK`; today is 2026-12-14. Beancount's own figures are
`test_ledger_oracle`'s."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.recipes.ledger_support import BOOK, Book, board, card, rig, step, table, txn
from tests.recipes.run_support import Rig, codes, fn, said, sql

pytestmark = [
    pytest.mark.op("dashboards.run"),
    pytest.mark.cap("CAP-DASH-LEDGER-STEP"),
    pytest.mark.cap("CAP-FN-LEDGER-MEASURES"),
]

BANK = {"under": ["Assets:Bank"]}
MARCH = {"start": "2026-03-01", "end": "2026-03-31"}
YEAR = {"start": "2026-01-01", "end": "2026-12-31"}


@pytest.fixture
def r(tmp_path: Path) -> Rig:
    return rig(tmp_path)


def flow(r: Rig, *columns: str, **spec: Any) -> list[tuple[Any, ...]]:
    return table(r.card(step(measure="flow", **spec)), *columns)


# -- balance -----------------------------------------------------------------------------------------------------------


def test_a_balance_holds_the_account_and_all_below_it_closed_ones_too(r: Rig) -> None:
    """D21: 1,200.00 in Checking and 50.00 in the closed Old: Bank holds 1,250.00, 50.00 of it in 1 closed account."""
    got = r.card(step(measure="balance", accounts=BANK, as_of="2026-03-31"))
    assert table(got, "currency", "balance", "closed_included", "closed_accounts") == [("USD", "1250.00", "50.00", "1")]
    assert codes(got) == []


def test_self_only_counts_the_named_account_alone(tmp_path: Path) -> None:
    interest = txn("2026-03-30", ("Assets:Bank", "5.00", "USD"), ("Income:Interest", "-5.00", "USD"))
    r = rig(tmp_path, Book(txns=(*BOOK, interest)))
    spec = {"measure": "balance", "as_of": "2026-03-31"}
    alone = r.card(step(**spec, accounts={**BANK, "self_only": True}))
    assert table(alone, "balance", "closed_included") == [("5.00", "0")]
    assert table(r.card(step(**spec, accounts=BANK)), "balance") == [("1255.00",)]


def test_a_balance_by_account_gives_each_one_its_own_postings(r: Rig) -> None:
    """Each posting once: the rows add up to the subtree's 1,250.00 (B-boards B.8 item 5)."""
    got = r.card(step(measure="balance", by=["account"], accounts=BANK, as_of="2026-03-31"))
    assert table(got, "account", "currency", "balance", "closed_included") == [
        ("Assets:Bank:Checking", "USD", "1200.00", "0"),
        ("Assets:Bank:Old", "USD", "50.00", "50.00"),
    ]


def test_a_closed_accounts_row_is_left_out_only_when_asked_and_said(r: Rig) -> None:
    spec = {"measure": "balance", "as_of": "2026-03-31"}
    hidden = {**BANK, "include_closed": False}
    got = r.card(step(**spec, by=["account"], accounts=hidden))
    assert table(got, "account", "balance") == [("Assets:Bank:Checking", "1200.00")]
    assert [(i["code"], i["severity"], said(i)) for i in got["issues"]] == [
        ("CLOSED_LEFT_OUT", "note", "These rows leave out 1 closed accounts that hold money.")
    ]
    whole = r.card(step(**spec, accounts=hidden))  # no row of its own to leave out: the total counts it
    assert (table(whole, "balance"), codes(whole)) == ([("1250.00",)], [])
    rolled = r.card(step(**spec, by=["account"], account_level=1, accounts=hidden))  # it counts in its parent
    assert (table(rolled, "account", "balance"), codes(rolled)) == ([("Assets:Bank", "1250.00")], [])


def test_a_closed_account_that_holds_nothing_is_not_counted(tmp_path: Path) -> None:
    emptied = txn("2026-01-31", ("Assets:Bank:Old", "-50.00", "USD"), ("Assets:Bank:Checking", "50.00", "USD"))
    r = rig(tmp_path, Book(txns=(*BOOK, emptied)))
    spec = {"measure": "balance", "as_of": "2026-03-31"}
    got = r.card(step(**spec, accounts=BANK))
    assert table(got, "balance", "closed_included", "closed_accounts") == [("1250.00", "0", "0")]
    hidden = r.card(step(**spec, by=["account"], accounts={**BANK, "include_closed": False}))
    assert (table(hidden, "account"), codes(hidden)) == ([("Assets:Bank:Checking",)], [])


def test_a_closed_parent_keeps_its_row_while_an_open_account_counts_in_it(tmp_path: Path) -> None:
    r = rig(tmp_path, Book(opened=["Assets:Bank"], closed={"Assets:Bank": "2026-02-01"}))
    spec = {"measure": "balance", "as_of": "2026-03-31", "by": ["account"], "account_level": 1}
    got = r.card(step(**spec, accounts={**BANK, "include_closed": False}))
    assert (table(got, "account", "balance"), codes(got)) == ([("Assets:Bank", "1250.00")], [])


def test_a_closed_accounts_flow_is_left_out_only_when_asked_and_said(tmp_path: Path) -> None:
    r = rig(tmp_path, Book(closed={"Expenses:Food": "2026-04-30", "Expenses:Food:Dining": "2026-04-30"}))
    spec = {"by": ["account"], **MARCH}
    assert len(flow(r, "account", accounts={"kind": ["Expenses"]}, **spec)) == 3
    got = r.card(step(measure="flow", accounts={"kind": ["Expenses"], "include_closed": False}, **spec))
    assert table(got, "account", "flow") == [("Expenses:Groceries", "420.00")]
    assert [(i["code"], i["args"]) for i in got["issues"]] == [("CLOSED_LEFT_OUT", {"count": 2})]


def test_a_pending_transaction_counts(r: Rig) -> None:
    """The `!` gym payment of 45.00 (T10): 1,250.00 - 45.00, and it is November's spending."""
    got = r.card(step(measure="balance", accounts=BANK, as_of="2026-11-30"))
    assert table(got, "balance") == [("1205.00",)]
    assert flow(r, "flow", accounts={"kind": ["Expenses"]}, start="2026-11-01", end="2026-11-30") == [("45.00",)]


def test_a_balance_of_an_income_account_is_its_sum_to_the_day(r: Rig) -> None:
    """The measure decides, never the account's kind: 5,000.00 came in in March and stands in December."""
    got = r.card(step(measure="balance", accounts={"kind": ["Income"]}, as_of="2026-12-01"))
    assert table(got, "balance") == [("-5000.00",)]


def test_a_flow_of_an_assets_account_is_the_periods_movement(r: Rig) -> None:
    assert flow(r, "flow", accounts=BANK, **MARCH) == [("-420.00",)]


# -- flow --------------------------------------------------------------------------------------------------------------


def test_a_refund_lowers_the_flow(r: Rig) -> None:
    """D22: 450.00 spent and 30.00 back is 420.00."""
    assert flow(r, "currency", "flow", accounts={"under": ["Expenses:Groceries"]}, **MARCH) == [("USD", "420.00")]


def test_the_sign_is_as_stored_unless_the_step_negates_it(r: Rig) -> None:
    income = {"accounts": {"kind": ["Income"]}, **MARCH}
    assert flow(r, "flow", **income) == [("-5000.00",)]
    assert flow(r, "flow", **income, sign="as_stored") == [("-5000.00",)]
    assert flow(r, "flow", **income, sign="negated") == [("5000.00",)]


def test_negating_turns_every_amount_of_the_step(r: Rig) -> None:
    got = r.card(step(measure="balance", accounts=BANK, as_of="2026-03-31", sign="negated"))
    assert table(got, "balance", "closed_included", "closed_accounts") == [("-1250.00", "-50.00", "1")]


def test_each_currency_has_its_own_row_and_nothing_is_converted(r: Rig) -> None:
    """The ledger's main currency first, then A to Z: USD before INR (B-boards [UX4-D6])."""
    food = {"under": ["Expenses:Food"]}
    assert flow(r, "currency", "flow", accounts=food, **YEAR) == [("USD", "20.00"), ("INR", "700.00")]


def test_a_flow_by_account_counts_each_posting_once(r: Rig) -> None:
    got = flow(r, "account", "currency", "flow", by=["account"], accounts={"under": ["Expenses:Food"]}, **YEAR)
    assert got == [
        ("Expenses:Food", "USD", "8.00"),
        ("Expenses:Food:Dining", "USD", "12.00"),
        ("Expenses:Food:Dining", "INR", "700.00"),
    ]


def test_account_level_rolls_each_posting_up_and_a_shallower_account_stays(r: Rig) -> None:
    """Level 1 is a root's child, as the tree's `level` has it."""
    spec = {"by": ["account"], "accounts": {"kind": ["Assets", "Expenses"]}, **MARCH}
    assert flow(r, "account", "flow", **spec, account_level=1) == [
        ("Assets:Bank", "-420.00"),
        ("Assets:Cash", "5000.00"),
        ("Expenses:Food", "20.00"),
        ("Expenses:Groceries", "420.00"),
    ]
    assert ("Expenses:Food", "8.00") in flow(r, "account", "flow", **spec, account_level=2)


def test_the_accounts_filters_hold_together(r: Rig) -> None:
    both = {"kind": ["Expenses"], "under": ["Assets:Bank", "Expenses"], "not_under": ["Expenses:Food"]}
    assert flow(r, "account", by=["account"], accounts=both, **MARCH) == [("Expenses:Groceries",)]


def test_a_name_that_only_starts_alike_is_not_under_it(tmp_path: Path) -> None:
    alike = txn("2026-03-02", ("Expenses:FoodX", "3.00", "USD"), ("Liabilities:Card", "-3.00", "USD"))
    r = rig(tmp_path, Book(txns=(*BOOK, alike)))
    assert flow(r, "flow", accounts={"under": ["Expenses:Food"]}, **MARCH) == [("20.00",)]


def test_by_kind_uses_the_ledgers_kinds_under_custom_roots(tmp_path: Path) -> None:
    book = Book(
        txns=(txn("2026-03-01", ("Ausgaben:Essen", "7.30", "EUR"), ("Vermoegen:Giro", "-7.30", "EUR")),),
        closed={},
        kinds={"Ausgaben": "Expenses", "Vermoegen": "Assets"},
    )
    r = rig(tmp_path, book)
    assert flow(r, "account_kind", "flow", by=["account_kind"], **MARCH) == [("Assets", "-7.30"), ("Expenses", "7.30")]
    assert flow(r, "flow", accounts={"kind": ["Expenses"]}, **MARCH) == [("7.30",)]


def test_an_account_no_open_names_still_counts_in_its_kind(tmp_path: Path) -> None:
    r = rig(tmp_path, Book(unopened=["Expenses:Gym"]))
    assert flow(r, "flow", accounts={"kind": ["Expenses"]}, start="2026-11-01", end="2026-11-30") == [("45.00",)]


def test_the_first_and_the_last_day_count(r: Rig) -> None:
    groceries = {"accounts": {"under": ["Expenses:Groceries"]}}
    assert flow(r, "flow", **groceries, start="2026-03-05", end="2026-03-20") == [("420.00",)]
    assert flow(r, "flow", **groceries, start="2026-03-05", end="2026-03-19") == [("450.00",)]
    assert flow(r, "flow", **groceries, start="2026-03-06", end="2026-03-20") == [("-30.00",)]
    on = {"measure": "balance", "accounts": {"under": ["Assets:Bank:Checking"]}}
    assert table(r.card(step(**on, as_of="2026-03-05")), "balance") == [("1170.00",)]
    assert table(r.card(step(**on, as_of="2026-03-04")), "balance") == [("1620.00",)]


def test_an_account_first_posted_on_the_day_counts_that_day(r: Rig) -> None:
    cash = {"measure": "balance", "accounts": {"under": ["Assets:Cash"]}}
    assert table(r.card(step(**cash, as_of="2026-03-25")), "balance") == [("5000.00",)]
    assert r.card(step(**cash, as_of="2026-03-24"))["status"] == "empty"


def test_the_sums_are_exact(tmp_path: Path) -> None:
    big = "12345678901234567890123456789.01"
    legs = [("Expenses:Food", n, "USD") for n in ("0.10", "0.20", big)]
    r = rig(tmp_path, Book(txns=(txn("2026-03-01", *legs),), closed={}))
    want = [("12345678901234567890123456789.31",)]
    assert flow(r, "flow", **MARCH) == want
    assert table(r.card(step(measure="balance")), "balance") == want


# -- the dates and `future` (T13) --------------------------------------------------------------------------------------


def test_with_no_dates_the_step_says_today(r: Rig) -> None:
    """A balance at today counts nothing dated later and notes nothing; a flow runs from the start to today."""
    got = r.card(step(measure="balance", accounts=BANK))
    assert (table(got, "balance"), codes(got)) == ([("1205.00",)], [])
    assert flow(r, "flow", accounts={"under": ["Expenses:Groceries"]}) == [("420.00",)]


def test_a_balance_after_today_counts_the_scheduled_lines_and_says_how_many(r: Rig) -> None:
    """1,205.00 - 900.00 - 10.00; the rent of January is past the day asked for."""
    got = r.card(step(measure="balance", accounts=BANK, as_of="2026-12-31"))
    assert table(got, "balance") == [("295.00",)]
    assert [(i["code"], i["severity"], said(i)) for i in got["issues"]] == [
        ("SCHEDULED_INCLUDED", "note", "Including 2 scheduled lines dated after today.")
    ]
    assert got["issues_total"] == 1


def test_a_balance_after_today_with_nothing_scheduled_in_its_accounts_notes_nothing(r: Rig) -> None:
    got = r.card(step(measure="balance", accounts={"under": ["Assets:Cash"]}, as_of="2026-12-31"))
    assert (table(got, "balance"), codes(got)) == ([("5000.00",)], [])


def test_exclude_leaves_the_later_entries_out_of_a_balance_and_says_so(r: Rig) -> None:
    got = r.card(step(measure="balance", accounts=BANK, as_of="2026-12-31", future="exclude"))
    assert table(got, "balance") == [("1205.00",)]
    assert [said(i) for i in got["issues"]] == ["2 entries dated after today are not counted."]
    assert codes(got) == ["FUTURE_EXCLUDED"]
    at_today = r.card(step(measure="balance", accounts=BANK, future="exclude"))
    assert codes(at_today) == []


def test_a_flow_counts_its_whole_period_and_notes_nothing(r: Rig) -> None:
    december = {"measure": "flow", "accounts": {"kind": ["Expenses"]}, "start": "2026-12-01", "end": "2026-12-31"}
    got = r.card(step(**december))
    assert (table(got, "flow"), codes(got)) == ([("910.00",)], [])
    so_far = r.card(step(**december, future="exclude"))
    assert (so_far["status"], so_far["frame"]["rows"], codes(so_far)) == ("empty", [], ["FUTURE_EXCLUDED"])
    assert so_far["issues"][0]["args"] == {"count": 2}


def test_a_flow_that_ends_at_a_later_as_of_notes_nothing(r: Rig) -> None:
    got = r.card(step(measure="flow", accounts={"kind": ["Expenses"]}, start="2026-12-01", as_of="2026-12-31"))
    assert (table(got, "flow"), codes(got)) == ([("910.00",)], [])


def test_exclude_counts_only_what_the_range_and_the_accounts_would_have_counted(r: Rig) -> None:
    rent = {"measure": "flow", "accounts": {"under": ["Expenses:Rent"]}, "future": "exclude"}
    got = r.card(step(**rent, start="2026-12-21", end="2027-12-31"))
    assert got["issues"][0]["args"] == {"count": 1}


def test_an_entry_dated_today_is_not_after_today(tmp_path: Path) -> None:
    today = txn("2026-12-14", ("Assets:Cash", "1.00", "USD"), ("Income:Salary", "-1.00", "USD"))
    r = rig(tmp_path, Book(txns=(*BOOK, today)))
    cash = {"measure": "balance", "accounts": {"under": ["Assets:Cash"]}}
    for more in ({}, {"future": "exclude"}, {"as_of": "2026-12-31"}):
        got = r.card(step(**cash, **more))
        assert (table(got, "balance"), codes(got)) == ([("5001.00",)], []), more


def test_a_scheduled_line_is_a_posting_and_an_entry_a_transaction(tmp_path: Path) -> None:
    split = txn(
        "2026-12-16",
        ("Assets:Bank:Checking", "-70.00", "USD"),
        ("Assets:Bank:Savings", "70.00", "USD"),
    )
    r = rig(tmp_path, Book(txns=(*BOOK, split)))
    later = {"measure": "balance", "accounts": BANK, "as_of": "2026-12-17"}
    assert r.card(step(**later))["issues"][0]["args"] == {"count": 2}
    assert r.card(step(**later, future="exclude"))["issues"][0]["args"] == {"count": 1}


# -- series ------------------------------------------------------------------------------------------------------------

PERIOD = ("period", "period_from", "period_to", "period_year", "period_month", "period_month_name")


def test_every_month_with_zeros_kept_gives_every_month(r: Rig) -> None:
    got = r.card(step(measure="flow", accounts={"kind": ["Income"]}, every="month", zeros="keep", **YEAR))
    rows = table(got, *PERIOD, "currency", "flow")
    assert len(rows) == 12
    assert rows[1] == ("2026-02", "2026-02-01", "2026-02-28", "2026", "2", "February", "USD", "0")
    assert rows[2] == ("2026-03", "2026-03-01", "2026-03-31", "2026", "3", "March", "USD", "-5000.00")
    types = {c["name"]: (c["type"], c["currency_column"]) for c in got["frame"]["columns"]}
    assert types["flow"] == ("money", "currency")
    assert [types[name][0] for name in PERIOD] == ["text", "date", "date", "number", "number", "text"]


def test_zeros_are_left_out_unless_kept(r: Rig) -> None:
    income = {"accounts": {"kind": ["Income"]}, "every": "month", **YEAR}
    assert flow(r, "period", **income) == [("2026-03",)]
    assert flow(r, "period", **income, zeros="omit") == [("2026-03",)]


def test_each_currency_keeps_every_period_once_it_is_posted_in_the_range(r: Rig) -> None:
    food = {"accounts": {"under": ["Expenses:Food"]}, "every": "month", "zeros": "keep"}
    got = flow(r, "period", "currency", "flow", **food, start="2026-03-01", end="2026-04-30")
    assert got == [
        ("2026-03", "USD", "20.00"),
        ("2026-03", "INR", "0"),
        ("2026-04", "USD", "0"),
        ("2026-04", "INR", "700.00"),
    ]
    assert flow(r, "currency", **food, **MARCH) == [("USD",)]  # no INR in March: no row that says 0 INR


def test_zeros_kept_without_a_series_shows_what_nets_to_zero(tmp_path: Path) -> None:
    back = txn("2026-03-30", ("Expenses:Groceries", "-420.00", "USD"), ("Assets:Bank:Checking", "420.00", "USD"))
    r = rig(tmp_path, Book(txns=(*BOOK, back)))
    spec = {"by": ["account"], "accounts": {"under": ["Expenses:Groceries", "Expenses:Gym"]}, **MARCH}
    assert flow(r, "account", "flow", **spec, zeros="keep") == [("Expenses:Groceries", "0.00")]
    assert flow(r, "account", **spec) == []


def test_a_parent_nobody_posted_to_gets_no_zero_row(r: Rig) -> None:
    got = r.card(step(measure="balance", by=["account"], accounts=BANK, as_of="2026-03-31", zeros="keep"))
    assert table(got, "account") == [("Assets:Bank:Checking",), ("Assets:Bank:Old",)]


def test_a_periods_dates_are_the_days_it_counts(r: Rig) -> None:
    """A week cut by the range has only the range's days, and each posting is in its own."""
    got = flow(
        r, "period", "period_from", "period_to", "flow",
        accounts={"under": ["Expenses:Groceries"]}, every="week", start="2026-03-04", end="2026-03-19",
    )  # fmt: skip
    assert got == [("2026-W10", "2026-03-04", "2026-03-08", "450.00")]
    march = flow(r, "period", "flow", accounts={"kind": ["Expenses"]}, every="day", **MARCH)
    assert march == [("2026-03-05", "450.00"), ("2026-03-20", "-30.00"), ("2026-03-28", "20.00")]


def test_a_balance_series_ends_at_its_day(r: Rig) -> None:
    """Each month at its own last day, the last at the day asked for ("its last point is that day")."""
    spec = {"measure": "balance", "accounts": BANK, "every": "month"}
    got = r.card(step(**spec, start="2026-02-01", as_of="2026-04-15"))
    assert table(got, "period", "period_to", "balance") == [
        ("2026-02", "2026-02-28", "1670.00"),
        ("2026-03", "2026-03-31", "1250.00"),
        ("2026-04", "2026-04-15", "1250.00"),
    ]
    whole = table(r.card(step(**spec)), "period", "balance")
    assert (whole[0], whole[-1], len(whole)) == (("2026-01", "1670.00"), ("2026-12", "1205.00"), 12)


def test_a_balance_series_with_zeros_kept_starts_before_the_first_posting(r: Rig) -> None:
    spec = {"measure": "balance", "accounts": {"under": ["Assets:Cash"]}, "every": "month", "zeros": "keep"}
    got = r.card(step(**spec, start="2026-02-01", as_of="2026-03-31"))
    assert table(got, "period", "balance") == [("2026-02", "0"), ("2026-03", "5000.00")]


def test_a_series_of_both_measures_agrees_with_itself(r: Rig) -> None:
    """Each month's balance is the month before's and the month's flow."""
    dates = {"start": "2026-01-01", "end": "2026-04-30", "as_of": "2026-04-30"}
    got = r.card(step(measure=["flow", "balance"], accounts=BANK, every="month", zeros="keep", **dates))
    assert table(got, "period", "flow", "balance") == [
        ("2026-01", "1670.00", "1670.00"),
        ("2026-02", "0", "1670.00"),
        ("2026-03", "-420.00", "1250.00"),
        ("2026-04", "0", "1250.00"),
    ]


# -- what a step may not say -------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("spec", "code", "path"),
    [
        ({}, "MISSING_KEY", "/measure"),
        ({"measure": "flows"}, "UNKNOWN_NAME", "/measure"),
        ({"measure": []}, "BAD_VALUE", "/measure"),
        ({"measure": ["flow", "flow"]}, "BAD_VALUE", "/measure"),
        ({"measure": "flow", "by": ["acount"]}, "UNKNOWN_NAME", "/by/0"),
        ({"measure": "flow", "by": ["period"]}, "BAD_VALUE", ""),
        ({"measure": "flow", "account_level": 1}, "BAD_VALUE", ""),
        ({"measure": "flow", "by": ["account"], "account_level": 0}, "BAD_VALUE", "/account_level"),
        ({"measure": "flow", "acounts": {}}, "UNKNOWN_KEY", "/acounts"),
        ({"measure": "flow", "accounts": {"kind": ["Income:Salary"]}}, "BAD_VALUE", "/accounts/kind/0"),
        ({"measure": "flow", "accounts": {"self_only": True}}, "BAD_VALUE", "/accounts"),
        ({"measure": "flow", "every": "fortnight"}, "BAD_VALUE", "/every"),
        ({"measure": "flow", "sign": "minus"}, "BAD_VALUE", "/sign"),
        ({"measure": "flow", "from": "March"}, "BAD_VALUE", "/from"),
        ({"measure": "balance", "to": "2026-03-31"}, "BAD_VALUE", ""),
        ({"measure": "balance", "from": "2026-03-01"}, "BAD_VALUE", ""),
        (
            {"measure": ["flow", "balance"], "every": "month", "to": "2026-03-31", "as_of": "2026-04-30"},
            "BAD_VALUE",
            "",
        ),
        ({"measure": ["flow", "balance"], "every": "month", "to": "2026-03-31"}, "BAD_VALUE", ""),
    ],
)
def test_a_spec_that_says_something_else_is_located(r: Rig, spec: dict[str, Any], code: str, path: str) -> None:
    got = r.card({"id": "main", "kind": "ledger", "ledger": spec})
    assert (got["status"], got["frame"]) == ("error", None)
    assert [(i["code"], i["path"]) for i in got["issues"]] == [(code, f"/widgets/0/steps/0/ledger{path}")]
    checked = r.post(
        "dashboards.validate", {"document": board(card("card", {"id": "main", "kind": "ledger", "ledger": spec}))}
    )
    assert [i["code"] for i in checked.json()["data"]["issues"] if i["severity"] == "error"] == [code]


@pytest.mark.parametrize(
    ("more", "name"),
    [
        ({"measure": "value"}, "value"),
        ({"measure": ["flow", "budget"]}, "budget"),
        ({"by": ["payee"]}, "payee"),
        ({"by": ["account", "tag"]}, "tag"),
        ({"by": ["meta.city"]}, "meta.city"),
        ({"where": {"tag": "trip"}}, "where"),
        ({"convert": "USD"}, "convert"),
        ({"by": ["account"], "tree": {"order": "name"}}, "tree"),
        ({"accounts": {"meta": {"institution": "HDFC"}}}, "meta"),
    ],
)
def test_what_later_slices_build_is_refused_by_name_never_ignored(r: Rig, more: dict[str, Any], name: str) -> None:
    got = r.card(step(**{"measure": "flow", **more}))
    assert (got["status"], got["frame"], codes(got)) == ("error", None, ["NOT_BUILT_YET"])
    assert got["issues"][0]["args"] == {"name": name}


@pytest.mark.parametrize("key", ["under", "not_under"])
def test_an_account_the_ledger_does_not_have_is_an_error_never_a_figure(r: Rig, key: str) -> None:
    got = r.card(step(measure="balance", accounts={key: ["Assets:Bank", "Assets:Bnak"]}))
    assert (got["status"], got["frame"]) == ("error", None)
    [one] = got["issues"]
    assert (one["code"], one["path"]) == ("UNKNOWN_REF", f"/widgets/0/steps/0/ledger/accounts/{key}/1")
    assert said(one) == '"Assets:Bnak" names no account of the ledger here.'


def test_an_account_opened_and_never_posted_to_is_no_mistake(tmp_path: Path) -> None:
    r = rig(tmp_path, Book(opened=["Assets:New"]))
    got = r.card(step(measure="balance", accounts={"under": ["Assets:New"]}))
    assert (got["status"], codes(got)) == ("empty", [])


@pytest.mark.parametrize(
    "spec",
    [
        {"measure": "flow", "start": "2026-03-31", "end": "2026-03-01"},
        {"measure": "flow", "start": "2026-02-30", "end": "2026-03-01"},
        {"measure": "flow", "start": "2020-01-01", "end": "2026-03-01", "every": "day"},
    ],
    ids=["turned round", "no such day", "too many periods"],
)
def test_dates_that_make_no_range_are_errors(r: Rig, spec: dict[str, Any]) -> None:
    got = r.card(step(**spec))
    assert (got["status"], got["frame"], codes(got)) == ("error", None, ["BAD_ARG"])


# -- in a dashboard ----------------------------------------------------------------------------------------------------


def test_tokens_take_the_runs_values_and_are_read_again(r: Rig) -> None:
    signs = [{"value": v, "label": v} for v in ("negated", "minus")]
    params = [
        {"name": "year", "type": "number", "default": 2026},
        {"name": "sign", "type": "select", "default": "negated", "options": signs},
    ]  # fmt: skip
    one = step(
        measure="flow",
        accounts={"kind": ["Income"]},
        start="{{period.from}}",
        end="{{period.to}}",
        sign="{{params.sign}}",
    )
    doc = board(card("c", one), params=params, period={"year": "year"})
    [got] = r.run(doc)["widgets"]
    assert table(got, "flow") == [("5000.00",)]
    [none] = r.run(doc, params={"year": 2025})["widgets"]
    assert none["status"] == "empty"
    [bad] = r.run(doc, params={"sign": "minus"})["widgets"]
    assert (bad["status"], codes(bad)) == ("error", ["BAD_VALUE"])


def test_a_function_reads_the_step_and_its_notes_reach_the_card(r: Rig) -> None:
    main = step("main", measure="balance", by=["account"], accounts=BANK, as_of="2026-12-31")
    got = r.card(main, fn("shown", "where", "main", field="account", equals="Assets:Bank:Old"))
    assert table(got, "account", "balance") == [("Assets:Bank:Old", "50.00")]
    assert codes(got) == ["SCHEDULED_INCLUDED"]


def test_check_only_says_the_notes_and_gives_no_figure(r: Rig) -> None:
    got = r.card(step(measure="balance", accounts=BANK, as_of="2026-12-31"), check_only=True)
    assert (got["status"], got["frame"], codes(got)) == ("ok", None, ["SCHEDULED_INCLUDED"])


HELP = "Transactions shows it as {{lines.negated}}."
KPI: dict[str, Any] = {"type": "kpi", "multiCurrency": True}


def kpi(r: Rig, one: dict[str, Any], help_: str = HELP, **viz: Any) -> dict[str, Any]:
    doc = board(card("k", one, helpText=help_, visualization={**KPI, **viz}))
    [got] = r.run(doc)["widgets"]
    assert got["status"] in ("ok", "empty"), got["issues"]
    return got


def lines(got: dict[str, Any]) -> Any:
    found = got["help"]["lines_negated"]
    return None if found is None else [(one["amount"], one["currency"]) for one in found]


def test_a_cards_help_has_its_own_lines_negated(r: Rig) -> None:
    spec = {"measure": "flow", "accounts": {"kind": ["Expenses"]}, "sign": "negated", **YEAR}
    got = kpi(r, step(**spec))
    assert table(got, "currency", "flow") == [("USD", "-1395.00"), ("INR", "-700.00")]
    assert lines(got) == [("1395.00", "USD"), ("700.00", "INR")]
    assert got["help"]["template"] == HELP  # the slot is the window's to fill
    first = kpi(r, step(**spec), multiCurrency=False)  # it draws one line
    assert lines(first) == [("1395.00", "USD")]


def test_the_negated_lines_come_in_the_order_of_currencies(r: Rig) -> None:
    query = "SELECT 'INR' AS c, '3.00' AS n UNION ALL SELECT 'EUR', '2.00' UNION ALL SELECT 'USD', '-1.00'"
    got = kpi(r, sql("q", query, columns={"n": "money:c"}))
    assert lines(got) == [("1.00", "USD"), ("-2.00", "EUR"), ("-3.00", "INR")]


def test_only_help_that_asks_gets_the_lines_and_only_of_money(r: Rig) -> None:
    flow_ = step(measure="flow", accounts={"kind": ["Expenses"]}, **YEAR)
    assert lines(kpi(r, flow_, "No slot.")) is None
    query = "SELECT 'USD' AS currency, '0.00' AS amount, 12 AS n"
    money = sql("q", query, columns={"amount": "money:currency"})
    assert lines(kpi(r, money)) == [("0.00", "USD")]  # never -0.00
    assert lines(kpi(r, money, valueField="n")) is None
    assert lines(kpi(r, sql("q", "SELECT 12 AS n"))) is None
    none = step(measure="flow", accounts={"kind": ["Expenses"]}, start="2024-01-01", end="2024-12-31")
    assert lines(kpi(r, none)) == []


def test_lines_that_do_not_fit_are_not_given_never_a_part_of_them(r: Rig) -> None:
    def rows(count: int) -> dict[str, Any]:
        text = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 51)"
        text += " SELECT 'C' || i AS currency, '1.00' AS amount FROM n WHERE i <= COUNT"
        text = text.replace("COUNT", str(count))
        return sql("q", text, columns={"amount": "money:currency"})

    assert len(lines(kpi(r, rows(50)))) == 50
    assert lines(kpi(r, rows(51))) is None


def test_the_rows_are_cut_at_the_runs_cap_and_nothing_is_worked_out_from_a_part(tmp_path: Path) -> None:
    names = [f"Expenses:A{n:03}" for n in range(101)]
    many = [txn("2026-01-01", *((name, "1.00", "USD") for name in names))]
    r = rig(tmp_path, Book(txns=many, closed={}))
    spec = {"measure": "flow", "by": ["account"], "every": "day", "zeros": "keep"}
    one = step(**spec, start="2026-01-01", end="2026-04-10")  # 101 accounts on 100 days: 10,100 rows
    got = r.card(one)
    assert (len(got["frame"]["rows"]), got["frame"]["truncated"], codes(got)) == (10_000, True, ["ROWS_CAPPED"])
    after = r.card(one, fn("first", "firstRow", "main"))
    assert (after["status"], codes(after)) == ("error", ["BAD_ARG"])
