"""The functions that sum, in a run (S2526, BC8; B-core B.4, B.7, B.8): over the `ledger` step's own frames, what the
window and an AI app get of a pivot, what a card says of a sum it cannot make, and the bounds. `sums_support.SPENDING`'s
figures are worked out by hand: Bank holds 479.90, -250.85 and -0.35 at the ends of the three months, Old 50.00."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tests.recipes.contained_support import ran_as_agent
from tests.recipes.ledger_support import Book, board, card, rig, step, txn
from tests.recipes.run_support import Rig, codes, fn, many_cells, said, sql
from tests.recipes.sums_support import SPENDING

pytestmark = [
    pytest.mark.op("dashboards.run"),
    pytest.mark.cap("CAP-TX-GROUPBY"),
    pytest.mark.cap("CAP-TX-APPENDTOTAL"),
    pytest.mark.cap("CAP-TX-RUNNINGSUM"),
    pytest.mark.cap("CAP-TX-PIVOT"),
]

HELD = step("held", measure="balance", by=["account"], every="month", accounts={"under": ["Assets"]},
            start="2026-01-01", as_of="2026-03-31")  # fmt: skip
SPENT = step("spent", measure="flow", by=["account"], every="month", accounts={"kind": ["Expenses"]},
             start="2026-01-01", end="2026-03-31")  # fmt: skip
BY = {"rowField": "account", "columnField": "period"}
PIVOT = {"visualization": {"type": "pivot"}}


@pytest.fixture
def books(tmp_path: Path) -> Rig:
    return rig(tmp_path, SPENDING, datetime(2026, 4, 1, 12, tzinfo=UTC))


def pivot(source: dict[str, Any], value: str, **more: Any) -> dict[str, Any]:
    return card("p", source, fn("f", "pivot", source["id"], **BY, valueField=value), **PIVOT, **more)


def table(got: dict[str, Any]) -> list[list[Any]]:
    assert got["frame"] is not None, got["issues"]
    return got["frame"]["rows"]


# -- a pivot, to the window and to an AI app ---------------------------------------------------------------------------


def test_the_window_gets_a_table_with_every_total(books: Rig) -> None:
    (got,) = books.run(board(pivot(SPENT, "flow")))["widgets"]
    frame = got["frame"]
    assert (got["status"], got["issues"], frame["shape"], frame["rows"]) == ("ok", [], "pivot", [])
    assert [(c["name"], c["type"], c["currency_column"]) for c in frame["columns"]] == [
        ("account", "account", None),
        ("period", "text", None),
        ("currency", "text", None),
        ("flow", "money", "currency"),
        ("totalOf", "text", None),
    ]

    def line(key: str | None, total: str, *cells: tuple[int, str]) -> dict[str, Any]:
        found = [{"column": at, "value": value} for at, value in cells]
        return {"key": key, "currency": "USD", "cells": found, "total": total}

    assert frame["pivot"] == {
        "columns": [
            {"key": "2026-01", "label": "2026-01", "first_day": "2026-01-01", "last_day": "2026-01-31"},
            {"key": "2026-02", "label": "2026-02", "first_day": "2026-02-01", "last_day": "2026-02-28"},
            {"key": "2026-03", "label": "2026-03", "first_day": "2026-03-01", "last_day": "2026-03-31"},
        ],
        "rows": [
            line("Expenses:Rent", "800.00", (0, "400.00"), (1, "400.00")),
            line("Expenses:Food", "200.35", (0, "120.10"), (1, "80.20"), (2, "0.05")),
            line("Expenses:Air", "0.00", (1, "250.55"), (2, "-250.55")),
        ],
        "totals": [line(None, "1000.35", (0, "520.10"), (1, "730.75"), (2, "-250.50"))],
        "row_totals": True,
        "column_totals": True,
    }


def test_an_ai_app_gets_the_same_as_rows(books: Rig) -> None:
    doc = board(pivot(SPENT, "flow"))
    (got,) = ran_as_agent(books, doc)["widgets"]
    frame = got["frame"]
    assert (got["status"], got["issues"], frame["shape"], frame["pivot"]) == ("ok", [], "pivot", None)
    assert [c["additive"] for c in frame["columns"]] == [False] * 5
    (window,) = books.run(doc)["widgets"]
    whole = window["frame"]["pivot"]
    keys = [one["key"] for one in whole["columns"]]
    expected: list[list[Any]] = []
    for one in whole["rows"]:
        expected += [[one["key"], keys[c["column"]], "USD", c["value"], None] for c in one["cells"]]
        expected.append([one["key"], None, "USD", one["total"], "row"])
    (total,) = whole["totals"]
    expected += [[None, keys[c["column"]], "USD", c["value"], "column"] for c in total["cells"]]
    expected.append([None, None, "USD", total["total"], "all"])
    assert frame["rows"] == expected


def test_a_pivot_of_balances_has_the_months_totals_alone(books: Rig) -> None:
    """The owner: each month's total across accounts, and the total across months blank."""
    (got,) = books.run(board(pivot(HELD, "balance")))["widgets"]
    whole = got["frame"]["pivot"]
    assert (got["status"], got["issues"]) == ("ok", [])
    assert (whole["row_totals"], whole["column_totals"]) == (False, True)
    (total,) = whole["totals"]
    assert [one["value"] for one in total["cells"]] == ["529.90", "-200.85", "49.65"]
    assert [total["total"], *(one["total"] for one in whole["rows"])] == [None, None, None]


def test_an_empty_pivot_is_empty(books: Rig) -> None:
    none = {**SPENT, "ledger": {**SPENT["ledger"], "accounts": {"under": ["Expenses:Food"]}, "to": "2026-01-05"}}
    (got,) = books.run(board(pivot(none, "flow")))["widgets"]
    assert (got["status"], got["frame"]["pivot"]["rows"], got["issues"]) == ("empty", [], [])


def test_only_a_pivot_draws_a_pivot_and_no_function_reads_one(books: Rig) -> None:
    made = fn("f", "pivot", "spent", **BY, valueField="flow")
    doc = board(
        card("chart", SPENT, made),
        card("rows", SPENT, **PIVOT),
        card("again", SPENT, made, fn("g", "sortBy", "f", field="account")),
        card("fine", SPENT),
    )
    chart, rows, again, fine = books.run(doc)["widgets"]
    assert [(one["code"], one["path"]) for one in chart["issues"]] == [("SHAPE", "/widgets/0/visualization")]
    assert [(one["code"], one["path"]) for one in rows["issues"]] == [("SHAPE", "/widgets/1/visualization")]
    assert [(one["code"], one["path"]) for one in again["issues"]] == [("BAD_ARG", "/widgets/2/steps/2/inputs/0")]
    assert '"f" gives a pivot, and a function reads rows' in said(again["issues"][0])
    assert [one["status"] for one in (chart, rows, again, fine)] == ["error", "error", "error", "ok"]


def test_a_check_says_the_same_and_sends_no_table(books: Rig) -> None:
    (got,) = books.run(board(pivot(SPENT, "flow")), check_only=True)["widgets"]
    assert (got["status"], got["frame"]) == ("ok", None)


def test_a_pivots_help_repeats_no_line_of_it(books: Rig) -> None:
    """Its rows hold totals of others: a sentence of them would say each figure twice."""
    (got,) = books.run(board(pivot(SPENT, "flow", helpText="{{lines.negated}}")))["widgets"]
    assert got["help"] == {"template": "{{lines.negated}}", "lines_negated": None}


# -- what a card says --------------------------------------------------------------------------------------------------


def test_balances_of_different_days_stop_their_card_alone(books: Rig) -> None:
    doc = board(
        card("total", fn("f", "appendTotal", "held", field="balance")),
        card("running", fn("f", "runningSum", "held", fields=["balance"])),
        card(
            "groups",
            fn("g", "sortBy", "held", field="balance"),
            fn("f", "groupBy", "g", key="account", sum=["balance"]),
        ),
        card("months", fn("f", "groupBy", "held", key="period", sum=["balance", "closed_included"])),
        card("count", fn("f", "groupBy", "held", key="period", sum=["closed_accounts"])),
        card("year", fn("f", "groupBy", "held", key="period", sum=["period_year"])),
        card("month", fn("f", "groupBy", "held", key="period", sum=["period_month"])),
        card("closed", fn("f", "groupBy", "held", key="account", sum=["closed_included"])),
        steps=[HELD],
    )
    *wrong, months, count, year, month, closed = books.run(doc)["widgets"]
    for one in wrong:
        assert (one["status"], one["frame"], codes(one)) == ("error", None, ["NOT_ADDITIVE"])
        why = '"balance" is what is held on one day, and these rows are of different days'
        assert said(one["issues"][0]) == f"These amounts cannot be added up: {why}."
    assert table(months) == [
        ["2026-01", "USD", "2026-01-31", "529.90", "50.00"],
        ["2026-02", "USD", "2026-02-28", "-200.85", "50.00"],
        ["2026-03", "USD", "2026-03-31", "49.65", "50.00"],
    ]
    assert months["frame"]["columns"][3] == {
        "name": "balance", "type": "money", "currency_column": "currency", "day_column": "period_to", "additive": True,
    }  # fmt: skip
    assert [codes(one) for one in (count, year, month, closed)] == [["NOT_ADDITIVE"]] * 4


def test_balances_of_the_one_day_of_a_step_add_up(books: Rig) -> None:
    held = step("held", measure="balance", by=["account"], accounts={"under": ["Assets"]}, as_of="2026-01-31")
    got = books.card(held, fn("f", "appendTotal", "held", field="balance"))
    assert [row[:5] for row in table(got)][-1] == ["Total", None, None, "USD", "529.90"]


def test_what_a_sum_leaves_out_is_told_on_the_cards_that_read_it(tmp_path: Path) -> None:
    text = "SELECT account, CASE WHEN amount < 0 THEN NULL ELSE amount END AS amount, currency FROM r_postings"
    query = sql("q", text.replace("amount < 0", "account LIKE 'Income%'"), columns={"amount": "money:currency"})
    shared = [query, fn("groups", "groupBy", "q", key="account", sum=["amount"])]
    doc = board(
        card("shown", output="groups"),
        card("chain", fn("t", "appendTotal", "groups", field="amount")),
        card("other", output="q"),
        steps=shared,
    )
    r = Rig(tmp_path)
    for answer in (r.run(doc), ran_as_agent(r, doc)):
        shown, chain, other = answer["widgets"]
        assert ["Income:Salary", "INR", None] in table(shown)
        (note,) = shown["issues"]
        assert (shown["status"], note["severity"], note["code"], note["args"]) == (
            "ok", "note", "UNKNOWN_LEFT_OUT", {"count": 2},
        )  # fmt: skip
        assert [(one["code"], one["args"]["count"]) for one in chain["issues"]] == [
            ("UNKNOWN_LEFT_OUT", 2),  # two postings
            ("UNKNOWN_LEFT_OUT", 1),  # and the group they made
        ]
        assert table(chain)[-2:] == [["Total", "INR", "10.50", True], ["Total", "USD", "4.25", True]]
        assert other["issues"] == []


def test_a_querys_amounts_are_added_once_its_step_types_them(tmp_path: Path) -> None:
    r = Rig(tmp_path)
    query = (
        "SELECT account, amount, currency, CAST(amount AS REAL) AS n FROM r_postings WHERE account_kind = 'Expenses'"
    )
    typed = sql("q", query, columns={"amount": "money:currency"})
    total = fn("t", "appendTotal", "q", field="amount")
    assert codes(r.card(sql("q", query), total)) == ["BAD_ARG"]
    assert codes(r.card(typed, fn("t", "appendTotal", "q", field="n"))) == ["BAD_ARG"]
    got = r.card(typed, total)
    assert [row[:3] for row in table(got)][-2:] == [["Total", "10.50", "INR"], ["Total", "4.25", "USD"]]


def test_a_part_of_the_rows_is_never_added(tmp_path: Path) -> None:
    many = "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n WHERE x < 10001) SELECT x, 'a' AS a FROM n"
    r = Rig(tmp_path)
    for name, args in (
        ("groupBy", {"key": "a", "sum": ["x"]}),
        ("appendTotal", {"field": "x", "labelField": "a"}),
        ("runningSum", {"fields": ["x"]}),
        ("pivot", {"rowField": "a", "columnField": "a", "valueField": "x"}),
    ):
        got = r.card(sql("q", many, columns={"x": "number"}), fn("f", name, "q", **args))
        assert (got["status"], codes(got)) == ("error", ["BAD_ARG"])
        assert "nothing is worked out from a part" in said(got["issues"][0])


def test_an_argument_may_be_a_parameter(books: Rig) -> None:
    params = [
        {"name": "by", "type": "select", "options": [{"value": "period", "label": "x"}], "default": "period"},
        {"name": "top", "type": "number", "default": 1},
        {
            "name": "way",
            "type": "select",
            "options": [{"value": v, "label": v} for v in ("label_desc", "largest")],
            "default": "label_desc",
        },
    ]
    doc = board(
        card(
            "t",
            SPENT,
            fn("f", "appendTotal", "spent", field="flow", groupField="{{params.by}}", count="{{params.top}}"),
        ),
        pivot(SPENT, "flow"),
        params=params,
    )
    doc["widgets"][1]["steps"][1]["args"]["sortRowsBy"] = "{{params.way}}"
    total, turned = books.run(doc)["widgets"]
    assert len(table(total)) == 1 + 3
    assert turned["frame"]["pivot"]["rows"][0]["key"] == "Expenses:Rent"
    assert codes(books.run(doc, params={"way": "largest"})["widgets"][1]) == ["BAD_VALUE"]


def test_an_ai_app_gets_a_pivots_first_thousand_rows_and_is_told(tmp_path: Path) -> None:
    (got,) = ran_as_agent(Rig(tmp_path), board(card("p", *many_cells(2000), **PIVOT)))["widgets"]
    assert (len(got["frame"]["rows"]), got["frame"]["truncated"], codes(got)) == (1000, True, ["ROWS_CAPPED"])


def test_the_first_day_of_the_calendar_is_a_day(tmp_path: Path) -> None:
    query = "SELECT 'a' AS a, 'p' AS p, 1 AS v, '0001-01-01' AS period_from, '9999-12-31' AS period_to"
    columns = {"v": "number", "period_from": "date", "period_to": "date"}
    made = fn("f", "pivot", "q", rowField="a", columnField="p", valueField="v")
    (got,) = Rig(tmp_path).run(board(card("p", sql("q", query, columns=columns), made, **PIVOT)))["widgets"]
    (column,) = got["frame"]["pivot"]["columns"]
    assert (column["first_day"], column["last_day"]) == ("0001-01-01", "9999-12-31")


def test_a_sort_and_a_pivot_start_with_the_ledgers_default_currency(tmp_path: Path) -> None:
    """S2536, the owner's example, over a real run. Must not pass: 9,000 JPY as the largest account of a USD ledger."""
    legs = (
        ("Assets:A", "80", "EUR"),
        ("Assets:J", "9000", "JPY"),
        ("Assets:U", "100", "USD"),
        ("Assets:V", "90", "USD"),
    )
    txns = [txn("2026-01-02", leg, ("Equity:O", f"-{leg[1]}", leg[2])) for leg in legs]
    held = step("held", measure="balance", by=["account"], accounts={"under": ["Assets"]}, as_of="2026-03-31")
    top = fn("top", "sortBy", "held", field="balance", order="desc")
    doc = board(
        card("all", held, top),
        card("one", held, top, fn("g", "limit", "top", count=2)),
        card(
            "p",
            held,
            fn("f", "pivot", "held", rowField="account", columnField="currency", valueField="balance"),
            **PIVOT,
        ),
    )
    for operating, expected in ((("USD",), "U V A J"), (("JPY", "EUR"), "J A U V"), ((), "A J U V")):
        home = tmp_path / ("-".join(operating) or "none")
        home.mkdir()
        every, one, turned = rig(home, Book(txns=txns, closed={}, operating=operating)).run(doc)["widgets"]
        assert [row[0].removeprefix("Assets:") for row in table(every)] == expected.split()
        assert table(one) == table(every)[:2]
        assert turned["issues"] == []
        lines = [line["key"].removeprefix("Assets:") for line in turned["frame"]["pivot"]["rows"]]
        assert lines == expected.split()
