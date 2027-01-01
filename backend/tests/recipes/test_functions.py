"""The functions that sum nothing (B-core B.1 `fn`, B.8; S2512's Brief items 6 and 15; S2513, BC6a part 2)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from app.recipes.core.frames import Column, Frame
from app.recipes.core.functions import apply
from app.recipes.core.issues import Issue

pytestmark = pytest.mark.cap("CAP-DASH-PARAMS")

COLUMNS = (
    Column("account", "account"),
    Column("amount", "money", "currency"),
    Column("currency", "text"),
    Column("code", "text"),
    Column("n", "number"),
    Column("mixed", None),
)
ROWS = (
    ("Expenses:Food", "10.00", "USD", "10", 2, 1),
    ("Expenses:Rent", "9.5", "USD", "9", Decimal("10.5"), "x"),
    ("Expenses:Air", None, "EUR", None, None, None),
)
FRAME = Frame("rows", COLUMNS, ROWS)
EMPTY = Frame("rows", COLUMNS, ())


def run(fn: str, frame: Frame = FRAME, *, among: list[object] | None = None, **args: Any) -> Frame:
    if among is not None:
        args["in"] = among  # a Python keyword
    issues: list[Issue] = []
    got = apply(fn, frame, args, ("steps", 0), issues.append)
    assert issues == []
    assert got is not None
    return got


def refused(fn: str, **args: Any) -> list[tuple[str, str]]:
    issues: list[Issue] = []
    assert apply(fn, FRAME, args, ("steps", 0), issues.append) is None
    return [(i.code.value, i.path) for i in issues]


def cells(frame: Frame, name: str) -> list[object]:
    at = [c.name for c in frame.columns].index(name)
    return [row[at] for row in frame.rows]


def test_a_text_column_sorts_as_text_and_money_as_numbers() -> None:
    assert cells(run("sortBy", field="code"), "code") == [None, "10", "9"]
    assert cells(run("sortBy", field="amount"), "amount") == [None, "9.5", "10.00"]
    assert cells(run("sortBy", field="amount", order="desc"), "amount") == ["10.00", "9.5", None]
    assert cells(run("sortBy", field="n"), "n") == [None, 2, Decimal("10.5")]


def test_equal_rows_keep_their_order_both_ways() -> None:
    assert cells(run("sortBy", field="currency", order="desc"), "account") == [
        "Expenses:Food",
        "Expenses:Rent",
        "Expenses:Air",
    ]


def test_a_column_of_no_stated_type_is_not_sorted_or_compared() -> None:
    assert refused("sortBy", field="mixed") == [("BAD_ARG", "/steps/0/args/field")]
    assert refused("where", field="mixed", equals=1) == [("BAD_ARG", "/steps/0/args/field")]
    assert run("sortBy", EMPTY, field="mixed").rows == ()  # nothing to compare


def test_where_compares_by_the_columns_type() -> None:
    assert cells(run("where", field="amount", equals=10), "amount") == ["10.00"]
    assert cells(run("where", field="amount", equals="9.50"), "amount") == ["9.5"]
    assert cells(run("where", field="n", equals=10.5), "account") == ["Expenses:Rent"]
    assert cells(run("where", field="currency", among=["EUR", "INR"]), "currency") == ["EUR"]
    assert cells(run("where", field="code", notEquals="10"), "code") == ["9", None]
    assert cells(run("where", field="n", notEquals=2, among=[2, 10.5]), "n") == [Decimal("10.5")]
    assert run("where", field="code").rows == ROWS


@pytest.mark.parametrize("text", ["1_000", "\u0661\u0660", " 10 ", "+10", "1e1", "1E+1", "10.", "", "NaN", "1" * 129])
def test_a_text_is_a_number_only_as_an_amount_is_written(text: str) -> None:
    """RT2-L1: `1_000` and other scripts' digits were read as numbers nobody wrote."""
    assert refused("where", field="amount", equals=text) == [("BAD_ARG", "/steps/0/args/equals")]
    assert cells(run("where", field="amount", equals="10"), "amount") == ["10.00"]
    assert cells(run("where", field="amount", equals="-0010.0"), "amount") == []


def test_where_applies_every_condition_given() -> None:
    """S2513 F9. Must not pass: v0.3's one of them (`in`, else `notEquals`, else `equals`)."""
    assert run("where", field="currency", equals="USD", among=["EUR"]).rows == ()
    assert run("where", field="currency", equals="USD", notEquals="USD").rows == ()
    assert run("where", field="currency", notEquals="USD", among=["USD"]).rows == ()


def test_a_date_column_is_compared_with_dates_only() -> None:
    """S2513 F6. Must not pass: `01/02/2026` read as "no such day", an empty card."""
    days = Frame("rows", (Column("d", "date"),), (("2026-01-02",), (None,)))
    assert run("where", days, field="d", equals="2026-01-02").rows == (("2026-01-02",),)
    for args in ({"equals": "01/02/2026"}, {"notEquals": "2026-02-30"}, {"in": ["2026-01-02", "2026-1-2"]}):
        issues: list[Issue] = []
        assert apply("where", days, {"field": "d", **args}, ("steps", 0), issues.append) is None
        assert [i.code.value for i in issues] == ["BAD_ARG"]


@pytest.mark.parametrize(
    ("args", "place"),
    [
        ({"field": "code", "equals": 10}, "equals"),
        ({"field": "amount", "equals": "ten"}, "equals"),
        ({"field": "amount", "equals": True}, "equals"),
        ({"field": "currency", "in": ["USD", 1]}, "in/1"),
        ({"field": "nope", "equals": 1}, "field"),
    ],
)
def test_an_argument_that_does_not_fit_the_column_is_refused(args: dict[str, Any], place: str) -> None:
    assert refused("where", **args) == [("BAD_ARG", f"/steps/0/args/{place}")]


def test_first_row_first_value_limit_and_pluck() -> None:
    assert run("firstRow") == Frame("row", COLUMNS, ROWS[:1])
    assert run("firstRow", EMPTY).rows == ()
    assert run("firstValue") == Frame("scalar", COLUMNS[:1], (("Expenses:Food",),))
    assert len(run("limit", count=2).rows) == 2
    assert run("limit", Frame("rows", COLUMNS[3:4], tuple((str(n),) for n in range(12)))).rows[-1] == ("9",)
    assert run("pluck", field="code") == Frame("rows", COLUMNS[3:4], (("10",), ("9",), (None,)))


def test_an_amount_keeps_its_currency_when_it_leaves_its_row() -> None:
    assert run("pluck", field="amount").columns == COLUMNS[1:3]
    money_first = Frame("rows", COLUMNS[1:], tuple(r[1:] for r in ROWS))
    assert run("firstValue", money_first) == Frame("scalar", COLUMNS[1:3], (("10.00", "USD"),))


def test_amounts_of_two_currencies_compare_by_their_number_alone() -> None:
    """S2535 (BR-28): what the catalog's words of `sortBy` and `where` say, by their own example."""
    rows = (("a", "100", "USD"), ("b", "9000", "JPY"), ("c", "100.00", "EUR"))
    frame = Frame("rows", (Column("account", "account"), Column("amount", "money", "currency"), COLUMNS[2]), rows)
    assert cells(run("sortBy", frame, field="amount", order="desc"), "account") == ["b", "a", "c"]
    assert cells(run("where", frame, field="amount", equals="100"), "account") == ["a", "c"]
