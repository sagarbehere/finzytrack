"""The `ledger` step by a transaction's facts and metadata (S2533, BC12e): the dimensions `payee`, `tag` and
`meta.<key>`, the filters `where` and `accounts.meta`.

Spec: `design/specs/verticals/B-dashboards-core.md` B.4; BL-2527 with its must-not-pass tests. Every figure is worked
out by hand from `TRIP` or `DEPOSITS`; today is 2026-12-14. Beancount's own figures are `test_ledger_oracle`'s."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from app.domain.account_keys import KEYS, read_as
from tests.recipes.ledger_support import Book, Txn, board, card, rig, step, table, txn
from tests.recipes.run_support import GEN1, Rig, codes, fn

pytestmark = [pytest.mark.op("dashboards.run"), pytest.mark.cap("CAP-DASH-LEDGER-STEP")]

SPENT: dict[str, Any] = {"accounts": {"kind": ["Expenses"]}}
CARD = "Liabilities:Card"


def paid(day: str, account: str, amount: str, own: dict[str, Any] | None = None, **more: Any) -> Txn:
    return txn(day, (account, amount, "USD", own or {}), (CARD, f"-{amount}", "USD"), **more)


TRIP: tuple[Txn, ...] = (
    paid("2026-03-05", "Expenses:Food", "100.00", payee="Corner Cafe", narration="Dinner", tags=("trip", "food")),
    paid("2026-03-06", "Expenses:Hotel", "250.00", payee="Hotel Sol", narration="Two nights", tags=("trip",)),
    paid("2026-03-20", "Expenses:Food", "40.00", payee="CORNER CAFE", narration="Lunch", tags=("food",)),
    paid("2026-04-02", "Expenses:Food", "7.50", narration="Bread, from the corner cafe"),
    paid("2026-04-03", "Expenses:Food", "2.50", payee="", narration="Milk", links=("inv-1",)),
    paid("2026-11-10", "Expenses:Food", "30.00", payee="Hotel Sol", flag="!", tags=("trip",), links=("inv-1", "x")),
    paid("2026-12-20", "Expenses:Food", "9.00", payee="Corner Cafe", tags=("trip",)),  # after today
)


@pytest.fixture
def r(tmp_path: Path) -> Rig:
    return rig(tmp_path, Book(txns=TRIP, closed={}))


def flow(r: Rig, *columns: str, **spec: Any) -> list[tuple[Any, ...]]:
    return table(r.card(step(measure="flow", **{"end": "2026-12-14", **spec})), *columns)


# -- payee and tag -----------------------------------------------------------------------------------------------------


def test_each_payee_has_its_flow_as_written_and_no_payee_a_row_of_its_own(r: Rig) -> None:
    """Two spellings are two payees; none, and an empty one, are the row with an empty cell, which comes last."""
    assert flow(r, "payee", "currency", "flow", by=["payee"], **SPENT) == [
        ("CORNER CAFE", "USD", "40.00"),
        ("Corner Cafe", "USD", "100.00"),
        ("Hotel Sol", "USD", "280.00"),
        (None, "USD", "10.00"),
    ]


def test_a_posting_counts_whole_under_each_of_its_tags(r: Rig) -> None:
    """The owner's dinner: 100.00 under #trip and under #food (2026-12-31: "For 2, I want A"). A pending one counts."""
    assert flow(r, "tag", "flow", by=["tag"], **SPENT) == [("food", "140.00"), ("trip", "380.00"), (None, "10.00")]


def test_rows_by_tag_say_that_they_do_not_add_up(r: Rig) -> None:
    def adds(by: list[str]) -> dict[str, bool]:
        got = r.card(step(measure="flow", by=by, end="2026-12-14", **SPENT))
        return {one["name"]: one["additive"] for one in got["frame"]["columns"] if one["type"] == "money"}

    assert adds(["tag"]) == {"flow": False}
    assert adds(["payee", "tag"]) == {"flow": False}
    assert adds(["payee", "meta.trip"]) == {"flow": True}


@pytest.mark.parametrize("more", [{}, {"where": {"tag": "trip"}}], ids=["all", "one_tag"])
@pytest.mark.parametrize(
    "made",
    [
        fn("f", "groupBy", "main", key="period", sum=["flow"]),
        fn("f", "appendTotal", "main", field="flow", labelField="tag"),
        fn("f", "runningSum", "main", fields=["flow"]),
        fn("f", "pivot", "main", rowField="currency", columnField="period", valueField="flow"),
    ],
    ids=lambda made: made["fn"],
)
def test_no_function_adds_rows_by_tag(r: Rig, made: dict[str, Any], more: dict[str, Any]) -> None:
    spec: dict[str, Any] = {"by": ["tag"], "every": "month", "start": "2026-03-01", "end": "2026-04-30"}
    got = r.card(step(measure="flow", **spec, **more, **SPENT), made)
    assert (got["status"], codes(got)) == ("error", ["NOT_ADDITIVE"])


@pytest.mark.parametrize(
    ("more", "want"),
    [
        ({}, {"trip": ["350.00"], "food": ["140.00"], None: ["10.00"]}),
        ({"where": {"tag": "trip"}}, {"trip": ["350.00"], "food": ["100.00"]}),
    ],
    ids=["all", "one_tag"],
)
def test_a_pivot_by_tag_shows_each_cell_and_no_total(r: Rig, more: dict[str, Any], want: dict[Any, Any]) -> None:
    main = step(measure="flow", by=["tag"], every="month", start="2026-03-01", end="2026-04-30", **more, **SPENT)
    made = fn("f", "pivot", "main", rowField="tag", columnField="period", valueField="flow", sortRowsBy="label_asc")
    (got,) = r.run(board(card("card", main, made, visualization={"type": "pivot"})))["widgets"]
    assert got["status"] == "ok", got["issues"]
    pivot = got["frame"]["pivot"]
    cells = {one["key"]: [cell["value"] for cell in one["cells"]] for one in pivot["rows"]}
    assert cells == want
    assert (pivot["row_totals"], pivot["column_totals"], pivot["totals"]) == (False, False, [])


def test_two_dimensions_make_a_row_for_each_pair(r: Rig) -> None:
    got = flow(r, "account", "payee", "tag", "flow", by=["tag", "payee", "account"], end="2026-03-10", **SPENT)
    assert got == [
        ("Expenses:Food", "Corner Cafe", "food", "100.00"),
        ("Expenses:Food", "Corner Cafe", "trip", "100.00"),
        ("Expenses:Hotel", "Hotel Sol", "trip", "250.00"),
    ]


def test_the_columns_stand_in_one_order_whatever_the_step_writes(r: Rig) -> None:
    by = ["meta.zone", "tag", "meta.city", "payee", "account"]
    got = r.card(step(measure="flow", by=by, **SPENT))
    names = [one["name"] for one in got["frame"]["columns"]]
    said = ["payee", "tag", "meta.zone", "meta.city"]
    assert names == ["account", "account_label", "label_parts", *said, "currency", "flow"]


def test_rows_sorted_in_parts_come_in_one_order(r: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    spec: dict[str, Any] = {"by": ["account", "payee", "tag"], "every": "month", "start": "2026-01-01", "zeros": "keep"}
    whole = flow(r, "period", "account", "payee", "tag", "flow", **spec)
    monkeypatch.setattr("app.measures.ledger.SORTED_AT_ONCE", 2)
    assert flow(r, "period", "account", "payee", "tag", "flow", **spec) == whole
    assert len(whole) > 100


def test_zeros_kept_give_each_payee_a_row_in_every_period(r: Rig) -> None:
    spec = {"by": ["payee"], "every": "month", "start": "2026-03-01", "end": "2026-04-30", "zeros": "keep"}
    got = flow(r, "period", "payee", "flow", accounts={"under": ["Expenses:Hotel"]}, **spec)
    assert got == [("2026-03", "Hotel Sol", "250.00"), ("2026-04", "Hotel Sol", "0")]


# -- where -------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("where", "total"),
    [
        ({"payee_contains": "corner"}, "140.00"),  # any case, and not the narration's "corner cafe"
        ({"payee_contains": "%"}, None),  # a character, never a wildcard
        ({"narration_contains": "CORNER"}, "7.50"),
        ({"tag": "trip"}, "380.00"),
        ({"tag": "tri"}, None),  # a whole tag
        ({"tag": "Trip"}, None),
        ({"link": "inv-1"}, "32.50"),
        ({"link": "inv"}, None),
        ({"payee_contains": "hotel", "link": "inv-1"}, "30.00"),
        ({"payee_contains": "corner", "link": "inv-1"}, None),  # one filter met and not the other
        ({"payee_contains": "cafe", "narration_contains": "dinner", "tag": "trip"}, "100.00"),
        ({}, "430.00"),
    ],
)
def test_a_flow_counts_the_postings_that_meet_every_filter(r: Rig, where: dict[str, Any], total: str | None) -> None:
    got = r.card(step(measure="flow", where=where, end="2026-12-14", **SPENT))
    assert got["status"] == ("empty" if total is None else "ok"), got["issues"]
    assert table(got, "flow") == ([] if total is None else [(total,)])


def test_a_filter_is_of_the_transaction_and_the_account_filter_still_holds(r: Rig) -> None:
    assert flow(r, "account", "flow", by=["account"], where={"payee_contains": "Hotel"}) == [
        ("Expenses:Food", "30.00"),
        ("Expenses:Hotel", "250.00"),
        (CARD, "-280.00"),
    ]


def test_the_entries_left_out_are_those_the_filter_takes(r: Rig) -> None:
    """One transaction is after today, tagged #trip, without metadata."""

    def notes(**where: Any) -> list[Any]:
        got = r.card(step(measure="flow", future="exclude", end="2026-12-31", where=where, **SPENT))
        return [(one["code"], one["args"]["count"]) for one in got["issues"]]

    assert notes(tag="trip") == [("FUTURE_EXCLUDED", 1)]
    assert notes(tag="food") == []
    assert notes(meta={"city": "Goa"}) == []


def test_a_closed_account_left_out_is_counted_by_the_postings_the_filter_takes(tmp_path: Path) -> None:
    """Its 5.00 from one payee and -5.00 from another are two rows, so the count says it although they come to zero."""
    txns = (
        txn("2026-03-01", ("Expenses:Old", "5.00", "USD"), (CARD, "-5.00", "USD"), payee="A"),
        txn("2026-03-02", ("Expenses:Old", "-5.00", "USD"), (CARD, "5.00", "USD"), payee="B"),
    )
    r = rig(tmp_path, Book(txns=txns, closed={"Expenses:Old": "2026-04-01"}))
    accounts = {"kind": ["Expenses"], "include_closed": False}

    def left(**more: Any) -> list[str]:
        return codes(r.card(step(measure="flow", accounts=accounts, **more)))

    assert left(by=["account"]) == []
    assert left(by=["account", "payee"]) == ["CLOSED_LEFT_OUT"]
    assert left(by=["account"], where={"payee_contains": "A"}) == ["CLOSED_LEFT_OUT"]
    assert left(by=["account"], where={"payee_contains": "C"}) == []


# -- by tag, and only one tag ------------------------------------------------------------------------------------------

HOTEL_AND_DINNER = Book(
    txns=(
        paid("2026-03-05", "Expenses:Hotel", "300.00", payee="Hotel Sol", tags=("trip",), links=("inv-1",)),
        paid(
            "2026-04-06",
            "Expenses:Food",
            "100.00",
            {"city": "Goa"},
            payee="Corner Cafe",
            narration="Dinner",
            tags=("trip", "food"),
            links=("inv-1",),
        ),
        paid("2026-04-07", "Expenses:Food", "40.00", {"city": "Goa"}, payee="Corner Cafe", tags=("food", "work")),
        paid("2026-04-08", "Expenses:Food", "7.50", payee="Corner Cafe", links=("inv-1",)),
        paid("2026-12-20", "Expenses:Food", "9.00", tags=("trip", "food")),  # after today
    ),
    closed={},
)
ONLY_TRIP: dict[str, Any] = {"by": ["tag"], "where": {"tag": "trip"}, **SPENT}


def test_by_tag_only_one_tag_shows_every_tag_of_the_postings_taken(tmp_path: Path) -> None:
    """The owner, 2027-01-01: "1. B". Must not pass: no row for #food; the 40.00 that is not #trip in any row; a row
    for the 7.50 with no tag; a column that says it adds up."""
    got = rig(tmp_path, HOTEL_AND_DINNER).card(step(measure="flow", end="2026-12-14", **ONLY_TRIP))
    assert (got["status"], codes(got)) == ("ok", [])
    assert got["frame"]["rows"] == [["food", "USD", "100.00"], ["trip", "USD", "400.00"]]
    assert [one["additive"] for one in got["frame"]["columns"] if one["type"] == "money"] == [False]


@pytest.mark.parametrize(
    ("where", "rows"),
    [
        ({"tag": "food"}, [("food", "140.00"), ("trip", "100.00"), ("work", "40.00")]),
        ({"tag": "trip", "payee_contains": "corner"}, [("food", "100.00"), ("trip", "100.00")]),
        ({"tag": "trip", "narration_contains": "dinner"}, [("food", "100.00"), ("trip", "100.00")]),
        ({"tag": "trip", "meta": {"city": "Goa"}}, [("food", "100.00"), ("trip", "100.00")]),
        ({"tag": "trip", "payee_contains": "hotel"}, [("trip", "300.00")]),
        ({"tag": "work", "link": "inv-1"}, []),  # one filter met and not the other
        ({"tag": "nobody"}, []),
        ({"link": "inv-1"}, [("food", "100.00"), ("trip", "400.00"), (None, "7.50")]),
    ],
)
def test_rows_by_tag_are_of_the_postings_that_meet_every_filter(
    tmp_path: Path, where: dict[str, Any], rows: list[Any]
) -> None:
    got = rig(tmp_path, HOTEL_AND_DINNER).card(step(measure="flow", by=["tag"], where=where, end="2026-12-14", **SPENT))
    assert (got["status"], codes(got)) == ("ok" if rows else "empty", [])
    assert table(got, "tag", "flow") == rows


def test_by_tag_only_one_tag_in_periods_and_with_another_dimension(tmp_path: Path) -> None:
    r = rig(tmp_path, HOTEL_AND_DINNER)
    months = {**ONLY_TRIP, "every": "month", "start": "2026-03-01", "end": "2026-04-30"}
    sums = [("2026-03", "trip", "300.00"), ("2026-04", "food", "100.00"), ("2026-04", "trip", "100.00")]
    assert flow(r, "period", "tag", "flow", **months) == sums
    kept = flow(r, "period", "tag", "flow", **months, zeros="keep")  # a zero for #food, and no row for #work
    assert kept == [("2026-03", "food", "0"), *sums]
    assert flow(r, "account", "tag", "flow", **{**ONLY_TRIP, "by": ["account", "tag"]}) == [
        ("Expenses:Food", "food", "100.00"),
        ("Expenses:Food", "trip", "100.00"),
        ("Expenses:Hotel", "trip", "300.00"),
    ]


def test_an_entry_left_out_with_two_tags_is_counted_once(tmp_path: Path) -> None:
    got = rig(tmp_path, HOTEL_AND_DINNER).card(step(measure="flow", future="exclude", end="2026-12-31", **ONLY_TRIP))
    assert [(one["code"], one["args"]["count"]) for one in got["issues"]] == [("FUTURE_EXCLUDED", 1)]


@pytest.mark.parametrize("tag", ["trip", "work"])
def test_the_tag_may_be_a_parameter(tmp_path: Path, tag: str) -> None:
    r = rig(tmp_path, HOTEL_AND_DINNER)
    main = step(measure="flow", by=["tag"], where={"tag": "{{params.x}}"}, end="2026-12-14", **SPENT)
    options = [{"value": one, "label": one.title()} for one in ("trip", "work")]
    doc = board(card("card", main), params=[{"name": "x", "type": "select", "options": options, "default": tag}])
    checked = r.post("dashboards.validate", {"document": doc}).json()["data"]["issues"]
    assert [one for one in checked if one["severity"] == "error"] == []
    [got] = r.run(doc)["widgets"]
    want = {"trip": [("food", "100.00"), ("trip", "400.00")], "work": [("food", "40.00"), ("work", "40.00")]}
    assert table(got, "tag", "flow") == want[tag]


# -- metadata ----------------------------------------------------------------------------------------------------------

LEVELS = Book(
    txns=(
        txn("2026-03-01", ("Expenses:A", "1", "USD", {"city": "Goa"}), (CARD, "-1", "USD"), meta={"city": "Pune"}),
        txn("2026-03-02", ("Expenses:A", "2", "USD"), (CARD, "-2", "USD"), meta={"city": "Pune"}),
        txn("2026-03-03", ("Expenses:A", "4", "USD"), (CARD, "-4", "USD")),
        txn("2026-03-04", ("Expenses:A:Sub", "8", "USD"), (CARD, "-8", "USD")),
        txn("2026-03-05", ("Expenses:A", "16", "USD", {"city": None}), (CARD, "-16", "USD"), meta={"city": "Pune"}),
    ),
    closed={},
    opens={"Expenses:A": {"city": "Agra"}},
)


def test_a_key_is_the_postings_then_the_transactions_then_the_accounts(tmp_path: Path) -> None:
    """The nearest place that has it; an account above says nothing, and a key with no value ends the search."""
    r = rig(tmp_path, LEVELS)
    got = flow(r, "meta.city", "flow", by=["meta.city"], **SPENT)
    assert got == [("Agra", "4"), ("Goa", "1"), ("Pune", "2"), (None, "24")]

    def where(value: Any) -> list[Any]:
        return flow(r, "flow", where={"meta": {"city": value}}, **SPENT)

    assert [where("Goa"), where("Pune"), where("Agra"), where(["Goa", "Agra"]), where("goa")] == [
        [("1",)], [("2",)], [("4",)], [("5",)], [],
    ]  # fmt: skip


def test_every_key_asked_must_be_met(tmp_path: Path) -> None:
    both = txn("2026-03-01", ("Expenses:A", "1", "USD", {"city": "Goa", "who": "me"}), (CARD, "-1", "USD"))
    one = txn("2026-03-02", ("Expenses:A", "2", "USD", {"city": "Goa"}), (CARD, "-2", "USD"))
    r = rig(tmp_path, Book(txns=(both, one), closed={}))
    assert flow(r, "flow", where={"meta": {"city": "Goa", "who": "me"}}, **SPENT) == [("1",)]


def test_two_keys_and_a_filter_by_a_third_stay_apart(tmp_path: Path) -> None:
    """In the order written, the filter's own key given nowhere."""
    meta = {"zone": "Z", "city": "C", "area": "A"}
    r = rig(tmp_path, Book(txns=(txn("2026-03-01", ("Expenses:A", "1", "USD"), (CARD, "-1", "USD"), meta=meta),)))
    got = r.card(step(measure="flow", by=["meta.zone", "meta.city"], where={"meta": {"area": "A"}}, **SPENT))
    assert [one["name"] for one in got["frame"]["columns"]] == ["meta.zone", "meta.city", "currency", "flow"]
    assert got["frame"]["rows"] == [["Z", "C", "USD", "1"]]


def test_a_value_is_of_the_kind_the_ledger_has(tmp_path: Path) -> None:
    """A yes is no text "TRUE"; a column of yes and no alone is `bool`, any other is text as the ledger writes it."""
    values: list[Any] = [True, "TRUE", False, ["10.50", "USD"], "5.00"]
    txns = [
        txn(f"2026-03-0{n}", (f"Expenses:A{n}", str(n), "USD", {"kind": one}), (CARD, f"-{n}", "USD"))
        for n, one in enumerate(values, start=1)
    ]
    r = rig(tmp_path, Book(txns=txns, closed={}))

    def where(value: Any) -> list[Any]:
        return flow(r, "flow", where={"meta": {"kind": value}}, **SPENT)

    assert [where(True), where("TRUE"), where(False)] == [[("1",)], [("2",)], [("3",)]]
    assert [where("10.50 USD"), where("5.00"), where("5"), where([True, "5.00"])] == [[("4",)], [("5",)], [], [("6",)]]

    def kind(**more: Any) -> tuple[Any, list[Any]]:
        got = r.card(step(measure="flow", by=["meta.kind"], **more))
        return next(c["type"] for c in got["frame"]["columns"] if c["name"] == "meta.kind"), table(got, "meta.kind")

    assert kind(accounts={"under": ["Expenses:A1", "Expenses:A3"]}) == ("bool", [(False,), (True,)])
    assert kind(accounts={"under": ["Expenses:A2", "Expenses:A5"]}) == ("text", [("5.00",), ("TRUE",)])
    assert kind(**SPENT) == ("text", [("10.50 USD",), ("5.00",), ("FALSE",), ("TRUE",)])


DEPOSITS = Book(
    txns=tuple(
        txn("2026-01-10", (f"Assets:CD:{name}", amount, "USD"), ("Equity:Opening", f"-{amount}", "USD"))
        for name, amount in (("One", "100"), ("Two", "200"), ("Old", "400"), ("Odd", "800"), ("None", "1600"))
    ),
    closed={},
    opens={
        "Assets:CD": {"maturity-date": "2030-01-01"},
        "Assets:CD:One": {"maturity-date": "2026-12-14"},
        "Assets:CD:Two": {"maturity-date": "2027-06-30", "account-type": "cd"},
        "Assets:CD:Old": {"maturity_date": "2028-01-31", "account-type": "cd"},
        "Assets:CD:Odd": {"maturity-date": "soon"},
    },
)


@pytest.mark.parametrize(
    ("days", "held"),
    [
        ({"after": "as_of"}, "600"),
        ({"on_or_after": "as_of"}, "700"),
        ({"before": "as_of"}, None),
        ({"on_or_before": "as_of"}, "100"),
        ({"after": "2027-06-30"}, "400"),
        ({"on_or_after": "2027-01-01", "before": "2028-01-31"}, "200"),
        ("2027-06-30", "200"),
        (["2027-06-30", "2026-12-14"], "300"),
    ],
)
def test_deposits_by_the_day_they_mature(tmp_path: Path, days: Any, held: str | None) -> None:
    """Each account's own `open`, under either spelling of the key (ADR-0026); "soon" is no day and meets none."""
    r = rig(tmp_path, DEPOSITS)
    accounts = {"kind": ["Assets"], "meta": {"maturity-date": days}}
    want = [] if held is None else [(held,)]
    assert table(r.card(step(measure="balance", accounts=accounts)), "balance") == want
    assert flow(r, "flow", accounts=accounts) == want


def test_as_of_is_the_steps_own_day(tmp_path: Path) -> None:
    r = rig(tmp_path, DEPOSITS)
    accounts = {"kind": ["Assets"], "meta": {"maturity-date": {"after": "as_of"}}}
    assert table(r.card(step(measure="balance", accounts=accounts, as_of="2027-06-30")), "balance") == [("400",)]
    assert flow(r, "flow", accounts=accounts, as_of="2026-12-13") == [("700",)]
    by_parameter = {"kind": ["Assets"], "meta": {"maturity-date": {"after": "{{params.day}}"}}}
    params = [{"name": "day", "type": "date", "default": "2027-12-31"}]
    main = card("card", step(measure="balance", accounts=by_parameter))
    (got,) = r.run(board(main, params=params))["widgets"]
    assert table(got, "balance") == [("400",)]


def test_a_flow_by_its_transactions_days_uses_the_steps_own_as_of(tmp_path: Path) -> None:
    """`as_of` is 2026-06-30, neither today nor the flow's last day."""
    pays = [
        txn(f"2026-0{n}-01", ("Expenses:A", str(n), "USD"), (CARD, f"-{n}", "USD"), meta={"starting-holdings": day})
        for n, day in enumerate(("2026-06-29", "2026-06-30", "2026-07-01"), start=1)
    ]
    r = rig(tmp_path, Book(txns=pays, closed={}))
    where = {"meta": {"starting-holdings": {"on_or_before": "as_of"}}}
    assert flow(r, "flow", where=where, as_of="2026-06-30", end="2026-12-31", **SPENT) == [("3",)]


def test_a_balance_goes_by_what_its_accounts_open_says(tmp_path: Path) -> None:
    r = rig(tmp_path, DEPOSITS)
    kinds = {"accounts": {"kind": ["Assets"]}}
    got = r.card(step(measure="balance", by=["meta.account-type"], **kinds))
    assert table(got, "meta.account-type", "balance") == [("cd", "600"), (None, "2500")]
    dated = r.card(step(measure="balance", by=["meta.maturity-date"], accounts={"under": ["Assets:CD:Two"]}))
    assert table(dated, "meta.maturity-date", "balance") == [("2027-06-30", "200")]
    types = {c["name"]: c["type"] for c in dated["frame"]["columns"]}
    assert types["meta.maturity-date"] == "date"
    mixed = r.card(step(measure="balance", by=["meta.maturity-date"], **kinds))
    assert {c["name"]: c["type"] for c in mixed["frame"]["columns"]}["meta.maturity-date"] == "text"  # "soon"


def test_the_filters_of_accounts_hold_together(tmp_path: Path) -> None:
    accounts = {"under": ["Assets:CD:Two", "Assets:CD:None"], "meta": {"account-type": "cd"}}
    got = rig(tmp_path, DEPOSITS).card(step(measure="balance", by=["account"], accounts=accounts))
    assert table(got, "account", "balance") == [("Assets:CD:Two", "200")]


def test_an_account_meets_every_key_asked(tmp_path: Path) -> None:
    """Old matures after today too and is a cd, by its other spelling; One is no cd, and None has neither key."""
    r = rig(tmp_path, DEPOSITS)
    meta = {"account-type": "cd", "maturity-date": {"on_or_after": "2026-12-14", "before": "2028-01-01"}}
    got = r.card(step(measure="balance", by=["account"], accounts={"kind": ["Assets"], "meta": meta}))
    assert table(got, "account", "balance") == [("Assets:CD:Two", "200")]


def test_zeros_kept_give_a_balance_a_row_for_each_value_ever_posted_under(tmp_path: Path) -> None:
    empty = txn("2026-02-01", ("Assets:CD:Two", "-200", "USD"), ("Equity:Opening", "200", "USD"))
    r = rig(tmp_path, Book(txns=(*DEPOSITS.txns, empty), closed={}, opens=DEPOSITS.opens))
    accounts = {"under": ["Assets:CD:Two", "Assets:CD:One"]}
    spec: dict[str, Any] = {"measure": "balance", "by": ["meta.account-type"], "accounts": accounts}
    assert table(r.card(step(**spec)), "meta.account-type", "balance") == [(None, "100")]
    assert table(r.card(step(**spec, zeros="keep")), "meta.account-type", "balance") == [("cd", "0"), (None, "100")]
    alone = {**spec, "accounts": {"under": ["Assets:CD:Two"]}, "zeros": "keep"}
    assert table(r.card(step(**alone)), "meta.account-type", "balance") == [("cd", "0")]  # and no row of nothing


def test_a_key_that_names_an_account_is_of_accounts_unless_a_value_is_no_text(tmp_path: Path) -> None:
    pays = [
        txn(f"2026-03-0{n}", ("Expenses:A", "1", "USD"), (CARD, "-1", "USD"), meta={"deposit": one})
        for n, one in enumerate(("Assets:CD:One", True), start=1)
    ]
    r = rig(tmp_path, Book(txns=pays, closed={}))

    def kind(end: str) -> Any:
        got = r.card(step(measure="flow", by=["meta.deposit"], end=end, **SPENT))
        return got["frame"]["columns"][0]["type"], [row[0] for row in got["frame"]["rows"]]

    assert kind("2026-03-01") == ("account", ["Assets:CD:One"])
    assert kind("2026-03-02") == ("text", ["Assets:CD:One", "TRUE"])


def test_a_key_only_a_commodity_has_is_a_key_like_any_other() -> None:
    """`price` on a transaction is the user's own word, never a commodity's `fetch-symbol`."""
    assert read_as("price") == (("price",), None)
    assert read_as("issue_date") == (("issue_date",), None)
    assert read_as("maturity_date") == (("maturity_date", "maturity-date"), "date")
    assert read_as("dividend-of") == (("dividend-of", "dividend_of"), "commodity")


def test_a_known_date_key_is_one_that_is_written_on_an_open_or_a_transaction() -> None:
    assert {one.key for one in KEYS if one.kind == "date"} == {"maturity-date", "starting-holdings"}


def test_a_column_of_numbers_goes_by_their_value_and_never_adds_up(tmp_path: Path) -> None:
    """The red team's: 10.0 is above 9.0, 9 and 9.0 are one rate; one value that is no number makes the column text."""
    rates = {"A": "5.25", "B": "10.0", "C": "9", "D": "9.0", "E": None, "F": "4.50%"}
    held = {f"Assets:CD:{name}": {"interest-rate": rate} for name, rate in rates.items() if rate is not None}
    book = Book(
        txns=tuple(
            txn("2026-01-10", (f"Assets:CD:{name}", str(100 * 2**n), "USD"), (CARD, f"-{100 * 2**n}", "USD"))
            for n, name in enumerate(rates)
        ),
        closed={},
        opens=held,
    )
    r = rig(tmp_path, book)
    numbers: dict[str, Any] = {"under": ["Assets:CD"], "not_under": ["Assets:CD:F"]}
    main = step(measure="balance", by=["meta.interest-rate"], accounts=numbers)
    got = r.card(main)
    assert table(got, "meta.interest-rate", "balance") == [
        ("5.25", "100"),
        ("9", "1200"),
        ("10", "200"),
        (None, "1600"),
    ]
    (rate, *_) = got["frame"]["columns"]
    assert (rate["type"], rate["additive"]) == ("percent", False)
    top = r.card(
        main, fn("s", "sortBy", "main", field="meta.interest-rate", order="desc"), fn("f", "limit", "s", count=1)
    )
    assert table(top, "meta.interest-rate") == [("10",)]
    assert codes(r.card(main, fn("f", "groupBy", "main", key="currency", sum=["meta.interest-rate"]))) == [
        "NOT_ADDITIVE"
    ]
    mixed = r.card(step(measure="balance", by=["meta.interest-rate"], accounts={"under": ["Assets:CD"]}))
    assert mixed["frame"]["columns"][0]["type"] == "text"
    assert [row[0] for row in mixed["frame"]["rows"]] == ["10.0", "4.50%", "5.25", "9", "9.0", None]


def test_a_rate_of_zero_has_no_sign_and_one_row(tmp_path: Path) -> None:
    pays = [
        txn("2026-03-01", ("Expenses:A", "1", "USD"), (CARD, "-1", "USD"), meta={"interest-rate": rate})
        for rate in ("-0.00", "0", "100", "-0.50")
    ]
    r = rig(tmp_path, Book(txns=pays, closed={}))
    got = flow(r, "meta.interest-rate", "flow", by=["meta.interest-rate"], **SPENT)
    assert got == [("-0.5", "1"), ("0", "2"), ("100", "1")]


def test_an_account_with_no_row_does_not_settle_the_type(tmp_path: Path) -> None:
    """One closed and left out, one posted to only after the day, each with a rate that is no number."""
    txns = (
        txn("2026-01-10", ("Assets:A", "1", "USD"), ("Assets:Old", "2", "USD"), ("Equity:O", "-3", "USD")),
        txn("2026-12-20", ("Assets:Later", "4", "USD"), ("Equity:O", "-4", "USD")),
    )
    opens = {
        "Assets:A": {"interest-rate": "9.0"},
        "Assets:Old": {"interest-rate": "x"},
        "Assets:Later": {"interest-rate": "y"},
    }
    r = rig(tmp_path, Book(txns=txns, closed={"Assets:Old": "2026-02-01"}, opens=opens))
    by = ["account", "meta.interest-rate"]
    accounts = {"kind": ["Assets"], "include_closed": False}
    for measure in ("balance", "flow"):
        got = r.card(step(measure=measure, by=by, accounts=accounts))
        assert table(got, "account", "meta.interest-rate", measure) == [("Assets:A", "9", "1")]
        types = {one["name"]: one["type"] for one in got["frame"]["columns"]}
        assert (types["meta.interest-rate"], codes(got)) == ("percent", ["CLOSED_LEFT_OUT"])


def test_rows_that_read_the_same_are_one_row_of_both(tmp_path: Path) -> None:
    """A yes and the text "TRUE", an amount and its text; also when the two cancel out, and for a closed account."""
    values: list[Any] = [True, "TRUE", ["1.50", "USD"], "1.50 USD"]
    pays = [
        txn("2026-03-01", ("Expenses:A", str(n), "USD", {"kind": one}), (CARD, str(-n), "USD"))
        for n, one in zip((1, 2, 4, -4), values, strict=True)
    ]
    r = rig(tmp_path, Book(txns=pays, closed={"Expenses:A": "2026-04-01"}))
    assert flow(r, "meta.kind", "flow", by=["meta.kind"], **SPENT) == [("TRUE", "3")]
    hidden = {"under": ["Expenses:A"], "include_closed": False}
    only = {"meta": {"kind": ["1.50 USD"]}}
    assert codes(r.card(step(measure="flow", by=["account", "meta.kind"], accounts=hidden, where=only))) == []


def test_a_closed_account_is_judged_by_the_row_its_rates_make(tmp_path: Path) -> None:
    """9 and 9.0 are one row, and it comes to zero: nothing was left out. Must not pass: a note of one account that
    holds money."""
    pays = [
        txn("2026-03-01", ("Expenses:A", units, "USD", {"interest-rate": rate}), (CARD, other, "USD"))
        for units, other, rate in (("4", "-4", "9"), ("-4", "4", "9.0"))
    ]
    r = rig(tmp_path, Book(txns=pays, closed={"Expenses:A": "2026-04-01"}))
    hidden = {"under": ["Expenses:A"], "include_closed": False}
    got = r.card(step(measure="flow", by=["account", "meta.interest-rate"], accounts=hidden))
    assert (got["status"], codes(got)) == ("empty", [])


def test_a_filter_of_a_key_nobody_has_is_an_empty_frame(tmp_path: Path) -> None:
    """The card says "nothing", not an error, until a posting has the key; a column of both kinds stays an error."""
    pays = [
        txn(f"2026-03-0{n}", ("Expenses:A", "1", "USD"), (CARD, "-1", "USD"), meta=meta)
        for n, meta in enumerate(({}, {"settled": True}, {"settled": "x"}), start=1)
    ]
    r = rig(tmp_path, Book(txns=pays, closed={}))

    def where(end: str, **asked: Any) -> dict[str, Any]:
        main = step(measure="flow", by=["meta.settled"], end=end, **SPENT)
        return r.card(main, fn("f", "where", "main", field="meta.settled", **asked))

    none = where("2026-03-01", equals=True)
    assert (none["status"], codes(none), none["frame"]["columns"][0]["type"]) == ("empty", [], None)
    assert len(where("2026-03-01", notEquals=True)["frame"]["rows"]) == 1
    assert where("2026-03-01", **{"in": ["a", 5]})["status"] == "empty"
    assert table(where("2026-03-02", equals=True), "flow") == [("1",)]
    assert codes(where("2026-03-03", equals=True)) == ["BAD_ARG"]


def test_of_two_spellings_the_one_asked_for_is_read_first(tmp_path: Path) -> None:
    both = {"maturity-date": "2027-01-01", "maturity_date": "2028-01-01"}
    r = rig(tmp_path, Book(txns=DEPOSITS.txns, closed={}, opens={"Assets:CD:One": both}))
    one = {"under": ["Assets:CD:One"]}
    got = r.card(step(measure="balance", by=["meta.maturity_date", "meta.maturity-date"], accounts=one))
    assert table(got, "meta.maturity_date", "meta.maturity-date") == [("2028-01-01", "2027-01-01")]


def test_a_key_is_as_long_as_the_limit_says_and_told_so_past_it(r: Rig) -> None:
    assert codes(r.card(step(measure="flow", by=["meta.a" + "b" * 199], **SPENT))) == []
    [one] = r.card(step(measure="flow", by=["meta.a" + "b" * 200], **SPENT))["issues"]
    assert one["args"]["rule"] == "a metadata key has at most 200 characters here"


@pytest.mark.parametrize("own", [False, True])
@pytest.mark.parametrize(
    ("spec", "kind", "path"),
    [
        ({"where": {"payee_contains": "{{params.x}}"}}, "number", "/where/payee_contains"),
        ({"where": {"tag": "{{ params.x }}"}}, "boolean", "/where/tag"),
        ({"where": {"meta": {"city": "{{params.x}}"}}}, "number", "/where/meta/city"),
        ({"accounts": {"meta": {"city": ["a", "{{params.x}}"]}}}, "number", "/accounts/meta/city/1"),
    ],
)
def test_the_checker_says_that_a_number_parameter_is_no_text(
    r: Rig, spec: dict[str, Any], kind: str, path: str, own: bool
) -> None:
    """B.1: a whole-value token keeps its parameter's type. A card's own parameter hides the dashboard's."""
    param: dict[str, Any] = {"name": "x", "type": kind, "default": 5 if kind == "number" else True}
    other = {"name": "x", "type": "select", "options": [{"value": "a", "label": "A"}], "default": "a"}

    def said(mine: dict[str, Any], shared: dict[str, Any]) -> list[Any]:
        doc = board(card("card", step(**{"measure": "flow", **spec}), params=[mine]), params=[shared])
        checked = r.post("dashboards.validate", {"document": doc}).json()["data"]["issues"]
        [ran] = r.run(doc)["widgets"]
        errors = [
            [(one["code"], one["path"]) for one in found if one["severity"] == "error"]
            for found in (checked, ran["issues"])
        ]
        assert errors[0] == errors[1]
        return errors[0]

    if own:
        assert said(param, other) == [("BAD_VALUE", f"/widgets/0/steps/0/ledger{path}")]
    else:
        assert said(other, param) == []
        doc = board(card("card", step(**{"measure": "flow", **spec})), params=[param])
        checked = r.post("dashboards.validate", {"document": doc}).json()["data"]["issues"]
        [one] = [one for one in checked if one["severity"] == "error"]
        assert one["path"] == f"/widgets/0/steps/0/ledger{path}"


def test_a_yes_or_no_parameter_and_text_around_a_number_may_stand_in_a_filter(tmp_path: Path) -> None:
    pays = [txn("2026-03-01", ("Expenses:A", "1", "USD", {"ok-flag": True}), (CARD, "-1", "USD"), payee="Shop 5")]
    r = rig(tmp_path, Book(txns=pays, closed={}))
    params = [{"name": "yes", "type": "boolean", "default": True}, {"name": "n", "type": "number", "default": 5}]
    where = {"payee_contains": "shop {{params.n}}", "meta": {"ok-flag": "{{params.yes}}"}}
    [got] = r.run(board(card("card", step(measure="flow", where=where, **SPENT)), params=params))["widgets"]
    assert table(got, "flow") == [("1",)]


# -- the reads ---------------------------------------------------------------------------------------------------------


def test_a_filter_by_metadata_counts_the_entries_left_out_that_meet_it(tmp_path: Path) -> None:
    """After today: two postings of one entry that meet it, one of another that does not."""
    goa, pune = {"city": "Goa"}, {"city": "Pune"}
    txns = (
        txn("2026-12-20", ("Expenses:A", "1", "USD", goa), ("Expenses:B", "2", "USD", goa), (CARD, "-3", "USD")),
        txn("2026-12-21", ("Expenses:A", "4", "USD", pune), (CARD, "-4", "USD", goa)),
        txn("2027-02-01", ("Expenses:A", "8", "USD", goa), (CARD, "-8", "USD")),  # past the step's end
    )
    r = rig(tmp_path, Book(txns=txns, closed={}))
    got = r.card(step(measure="flow", future="exclude", end="2026-12-31", where={"meta": goa}, **SPENT))
    assert [(one["code"], one["args"]["count"]) for one in got["issues"]] == [("FUTURE_EXCLUDED", 1)]
    assert flow(r, "flow", end="2026-12-31", where={"meta": goa}, **SPENT) == [("3",)]


@pytest.mark.parametrize(
    ("column", "held"),
    [
        *(("transaction_tags", held) for held in ("7", "[7]", '"trip"', '["trip"')),
        *(
            (name, held)
            for name in ("transaction_metadata_json", "posting_metadata_json")
            for held in ('"city"', '{"city"')
        ),
    ],
)
def test_facts_the_build_never_writes_are_no_mirror(tmp_path: Path, column: str, held: str) -> None:
    """Never read as "no tag" or "no city": the card would show a figure in the wrong row."""
    r = rig(tmp_path, Book(txns=TRIP, closed={}))
    con = sqlite3.connect(r.mirror / GEN1)
    con.execute(f"UPDATE m_postings SET {column} = ?", (held,))  # noqa: S608 (ours)
    con.commit()
    con.close()
    status, error = r.refused(board(card("card", step(measure="flow", by=["tag", "meta.city"], **SPENT))))
    assert (status, error["code"]) == (503, "MIRROR_UNAVAILABLE")


# -- what is refused ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("spec", "path"),
    [
        ({"measure": "balance", "by": ["payee"]}, ""),
        ({"measure": "balance", "by": ["tag"]}, ""),
        ({"measure": "balance", "where": {"payee_contains": "a"}}, ""),
        ({"measure": ["flow", "balance"], "where": {}}, ""),
        ({"measure": ["flow", "balance"], "by": ["meta.city"]}, ""),
        ({"by": ["meta"]}, "/by"),
        ({"by": ["account", "meta"]}, "/by"),
        ({"measure": "balance", "by": ["meta"]}, "/by"),
        ({"by": ["meta.c"]}, "/by"),
        ({"accounts": {"meta": {}}}, "/accounts/meta"),
        ({"where": {"meta": {"": "a"}}}, "/where/meta/"),
        ({"where": {"payee_contains": "a\0z"}}, "/where/payee_contains"),
        ({"where": {"narration_contains": "\0"}}, "/where/narration_contains"),
        ({"by": ["meta.City"]}, "/by"),
        ({"by": ['meta.city"b']}, "/by"),
        ({"by": ["meta.city[0]"]}, "/by"),
        ({"where": {"meta": {"city b": "a"}}}, "/where/meta/city b"),
        ({"by": ["meta.filename"]}, "/by"),
        ({"by": ["meta.__tolerances__"]}, "/by"),
        ({"by": [f"meta.key{n}" for n in range(21)]}, "/by"),
        ({"where": {"payee": "a"}}, "/where/payee"),
        ({"where": {"payee_contains": ""}}, "/where/payee_contains"),
        ({"where": {"payee_contains": "a" * 501}}, "/where/payee_contains"),
        ({"where": {"tag": "#trip"}}, "/where/tag"),
        ({"where": {"link": "^inv"}}, "/where/link"),
        ({"where": {"meta": {"lineno": "7"}}}, "/where/meta/lineno"),
        ({"where": {"meta": {f"key{n}": "a" for n in range(21)}}}, "/where/meta"),
        ({"where": {"meta": {"city": 5}}}, "/where/meta/city"),
        ({"where": {"meta": {"city": None}}}, "/where/meta/city"),
        ({"where": {"meta": {"city": []}}}, "/where/meta/city"),
        ({"where": {"meta": {"city": {"after": "2026-01-01"}}}}, "/where/meta"),  # not known as a date
        ({"where": {"meta": {"maturity-date": {}}}}, "/where/meta/maturity-date"),
        ({"where": {"meta": {"maturity-date": {"since": "2026-01-01"}}}}, "/where/meta/maturity-date/since"),
        ({"where": {"meta": {"maturity-date": {"after": "2026-1-1"}}}}, "/where/meta/maturity-date/after"),
        ({"accounts": {"meta": {"maturity-date": "soon"}}}, "/accounts/meta"),
        ({"accounts": {"meta": {"maturity-date": ["2026-01-01", True]}}}, "/accounts/meta"),
        ({"accounts": {"meta": {"maturity-date": "as_of"}}}, "/accounts/meta"),
    ],
)  # fmt: skip
def test_what_cannot_be_answered_is_one_located_mistake(r: Rig, spec: dict[str, Any], path: str) -> None:
    main = step(**{"measure": "flow", **spec})
    got = r.card(main)
    assert (got["status"], got["frame"]) == ("error", None)
    checked = r.post("dashboards.validate", {"document": board(card("card", main))}).json()["data"]["issues"]
    for issues in (got["issues"], checked):
        [one] = [one for one in issues if one["severity"] == "error"]
        assert one["path"] == f"/widgets/0/steps/0/ledger{path}", one
        assert not str(one["args"].get("rule", "")).endswith("…"), one


@pytest.mark.parametrize("name", ["meta.<img src=x>", "meta.{{params.key}}"])
def test_a_column_is_never_named_by_markup_or_a_parameter(r: Rig, name: str) -> None:
    """Each is also what it is anywhere in a recipe: markup, or a parameter nobody has."""
    params = [{"name": "key", "type": "string", "default": "city"}]
    (got,) = r.run(board(card("card", step(measure="flow", by=[name])), params=params))["widgets"]
    assert (got["status"], got["frame"]) == ("error", None)
    assert ("BAD_VALUE", "/widgets/0/steps/0/ledger/by") in [(one["code"], one["path"]) for one in got["issues"]]


def test_a_day_no_calendar_has_is_an_error_at_its_place(r: Rig) -> None:
    got = r.card(step(measure="flow", where={"meta": {"maturity-date": {"after": "2026-02-30"}}}))
    [one] = got["issues"]
    assert (one["code"], one["path"]) == ("BAD_VALUE", "/widgets/0/steps/0/ledger/where/meta/maturity-date/after")


def test_a_key_or_a_tag_nobody_uses_is_no_mistake(r: Rig) -> None:
    got = r.card(step(measure="flow", by=["meta.nobody"], end="2026-12-14", **SPENT))
    assert (table(got, "meta.nobody", "flow"), codes(got)) == ([(None, "430.00")], [])
    none = r.card(step(measure="flow", where={"tag": "nobody"}))
    assert (none["status"], codes(none)) == ("empty", [])
