"""The functions that sum nothing (B-core B.1 `fn`, B.8; S2512's Brief items 6 and 15; S2513, BC6a part 2)."""

from __future__ import annotations

from decimal import Decimal
from itertools import permutations
from typing import Any

import pytest

from app.recipes.core.frames import Cell, Column, ColumnType, Frame
from app.recipes.core.functions import apply
from app.recipes.core.issues import Issue
from tests.recipes.sums_support import made, tried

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
    got = apply(fn, frame, args, ("steps", 0), issues.append, ("USD",))
    assert issues == []
    assert got is not None
    return got


def refused(fn: str, **args: Any) -> list[tuple[str, str]]:
    issues: list[Issue] = []
    assert apply(fn, FRAME, args, ("steps", 0), issues.append, ("USD",)) is None
    return [(i.code.value, i.path) for i in issues]


def cells(frame: Frame, name: str) -> list[object]:
    at = [c.name for c in frame.columns].index(name)
    return [row[at] for row in frame.rows]


def test_a_text_column_sorts_as_text_and_money_as_numbers() -> None:
    assert cells(run("sortBy", field="code"), "code") == [None, "10", "9"]
    assert cells(run("sortBy", field="amount"), "amount") == ["9.5", "10.00", None]  # the last is of EUR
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
        assert apply("where", days, {"field": "d", **args}, ("steps", 0), issues.append, ("USD",)) is None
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
    assert run("firstRow") == Frame("row", COLUMNS, ROWS[:1], part=True)
    assert run("firstRow", EMPTY).rows == ()
    assert run("firstValue") == Frame("scalar", COLUMNS[:1], (("Expenses:Food",),), part=True)
    assert len(run("limit", count=2).rows) == 2
    assert run("limit", Frame("rows", COLUMNS[3:4], tuple((str(n),) for n in range(12)))).rows[-1] == ("9",)
    assert run("pluck", field="code") == Frame("rows", COLUMNS[3:4], (("10",), ("9",), (None,)))


def test_an_amount_keeps_its_currency_when_it_leaves_its_row() -> None:
    assert run("pluck", field="amount").columns == COLUMNS[1:3]
    money_first = Frame("rows", COLUMNS[1:], tuple(r[1:] for r in ROWS))
    assert run("firstValue", money_first) == Frame("scalar", COLUMNS[1:3], (("10.00", "USD"),), part=True)


# -- amounts of several currencies (S2536; the owner, 2027-01-01) -----------------------------------------------------

AMOUNTS = (Column("account", "account"), Column("amount", "money", "currency"), COLUMNS[2], Column("used", "percent"))


def ranked(*rows: tuple[Cell, ...], kind: ColumnType = "money") -> Frame:
    """Rows of (account, amount, currency, used)."""
    columns = (AMOUNTS[0], Column("amount", kind, "currency"), *AMOUNTS[2:])
    return Frame("rows", columns, tuple((*row, None)[:4] for row in rows))


def order(frame: Frame, *operating: str, field: str = "amount", **args: Any) -> str:
    return " ".join(str(cell) for cell in cells(made("sortBy", frame, operating, field=field, **args), "account"))


THREE = ranked(
    ("e", "80", "EUR"), ("j", "9000", "JPY"), ("u", "100", "USD"), ("v", "7.5", "USD"), ("k", "20000", "JPY")
)


def test_amounts_of_several_currencies_sort_each_currency_by_itself() -> None:
    """Must not pass: 9,000 JPY before 100 USD in a ledger whose default currency is USD, or two currencies mixed."""
    assert order(THREE, "USD", order="desc") == "u v e k j"
    assert order(THREE, "USD") == "v u e j k"  # the currencies do not turn round
    assert order(THREE, "JPY", "USD", order="desc") == "k j u v e"  # the defaults in their listed order
    assert order(THREE, order="desc") == "e k j u v"  # a ledger that states none: A to Z
    holdings = ranked(("a", "5", "HOOL"), ("b", "10", "VTI"), ("c", "6", "HOOL"), kind="units")
    assert order(holdings, "USD", order="desc") == "c a b"


def test_what_reads_sorted_rows_takes_from_the_first_currency() -> None:
    """The stated catch: a "top 2" card may show one currency only."""
    top = made("sortBy", THREE, field="amount", order="desc")
    assert cells(made("limit", top, count=2), "currency") == ["USD", "USD"]
    assert cells(made("firstRow", top), "account") == ["u"]
    assert made("firstValue", made("pluck", top, field="amount")).rows == (("100", "USD"),)


def test_empty_amounts_zeros_ties_and_totals_in_a_sort_of_currencies() -> None:
    frame = ranked(
        ("none", None, None), ("e", "1", "EUR"), ("u?", None, "USD"), ("tie", "0.00", "USD"), ("zero", "0", "USD"),
        ("minus", "-3", "USD"), ("e?", None, "EUR"),
    )  # fmt: skip
    assert order(frame, "USD") == "none u? minus tie zero e? e"  # an empty cell first, as in any other column
    assert order(frame, "USD", order="desc") == "tie zero minus u? e e? none"
    totalled = made("appendTotal", ranked(("u", "1", "USD"), ("e", "9", "EUR"), ("w", "2", "USD")), field="amount")
    assert order(totalled, "USD", order="desc") == "Total w u e Total"  # a total is a row of its currency


@pytest.mark.parametrize("way", ["asc", "desc"])
def test_rows_of_one_currency_and_columns_of_no_currency_sort_as_one_list(way: str) -> None:
    """Must not pass: a single-currency card whose order changed (a row with no currency has no amount), or percentages
    in groups of their rows' currencies."""
    some = (
        ("a", "2", "USD", 3),
        ("b", None, None, 1),
        ("c", None, "USD", None),
        ("d", "10", "USD", 2),
        ("e", "2.0", "USD", 2),
    )
    for rows in permutations(some):
        frame = ranked(*rows)
        for field, at in (("amount", 1), ("used", 3)):
            plain = sorted(
                rows, key=lambda row, at=at: (row[at] is not None, Decimal(row[at] or 0)), reverse=way == "desc"
            )
            assert order(frame, "EUR", field=field, order=way) == " ".join(str(row[0]) for row in plain)
    mixed = ranked(("e", "1", "EUR", 90), ("u", "2", "USD", 50), ("f", "3", "EUR", 10))
    assert order(mixed, "USD", field="used", order="desc") == "e u f"
    assert order(mixed, "USD", field="currency") == "e f u"  # a text, A to Z


def test_a_number_that_names_no_currency_sorts_by_its_number() -> None:
    """Nothing is read off a column's name or its neighbours: the step did not say `amount` is money."""
    frame = Frame(
        "rows", (*AMOUNTS[:1], Column("amount", "number"), COLUMNS[2]), (("u", 100, "USD"), ("j", 9000, "JPY"))
    )
    assert order(frame, "USD", order="desc") == "j u"


def test_an_amount_whose_currencys_column_is_gone_is_refused() -> None:
    frame = Frame("rows", AMOUNTS[:2], (("u", "100"), ("j", "9000")))
    got, said = tried("sortBy", frame, field="amount")
    assert got is None
    assert [(code, path) for code, path, _ in said] == [("BAD_ARG", "/args/field")]


def test_where_compares_amounts_by_their_number_alone() -> None:
    """S2535 (BR-28), kept by the owner (S2536): what the catalog's words of `where` say."""
    frame = ranked(("a", "100", "USD"), ("b", "9000", "JPY"), ("c", "100.00", "EUR"))
    assert cells(run("where", frame, field="amount", equals="100"), "account") == ["a", "c"]
