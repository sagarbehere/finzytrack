"""`pivot` (B-core B.4, B.7 "Frames", B.8, B.15 BC8; S2526's Brief and the owner's two answers of 2026-12-31). The
figures are worked out by hand."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from app.recipes.core.frames import Cell, Column, Frame, Pivot
from tests.recipes.sums_support import MONEY, held, made, money, names, refused, tried

pytestmark = [pytest.mark.cap("CAP-TX-PIVOT"), pytest.mark.inv("INV-06")]

BY: dict[str, Any] = {"rowField": "account", "columnField": "period"}
TWO = money(
    ("Food", "2026-02", "USD", "10.10"),
    ("Rent", "2026-01", "USD", "400"),
    ("Food", "2026-01", "EUR", "5"),
    ("Food", "2026-01", "USD", "0.20"),
    ("Food", "2026-02", "USD", "0.30"),
)


def table(frame: Frame, unknown: int = 0, **args: Any) -> Pivot:
    got = made("pivot", frame, unknown=unknown, **(BY | args))
    assert got.pivot is not None
    return got.pivot


def lines(found: Pivot) -> list[tuple[Cell, Cell, dict[Cell, Cell], Cell]]:
    keys = [one.key for one in found.columns]
    return [(one.key, one.currency, {keys[at]: cell for at, cell in one.cells}, one.total) for one in found.lines]


def totals(found: Pivot) -> list[tuple[Cell, dict[Cell, Cell], Cell]]:
    keys = [one.key for one in found.columns]
    assert all(one.key is None for one in found.totals)
    return [(one.currency, {keys[at]: cell for at, cell in one.cells}, one.total) for one in found.totals]


def test_a_line_for_each_currency_each_with_its_totals() -> None:
    """L5-13. Must not pass: the last of two rows of a cell, or 5 EUR in a line of dollars."""
    found = table(TWO)
    assert lines(found) == [
        ("Rent", "USD", {"2026-01": "400"}, "400"),
        ("Food", "USD", {"2026-01": "0.20", "2026-02": "10.40"}, "10.60"),
        ("Food", "EUR", {"2026-01": "5"}, "5"),
    ]
    assert totals(found) == [
        ("USD", {"2026-01": "400.20", "2026-02": "10.40"}, "410.60"),
        ("EUR", {"2026-01": "5"}, "5"),
    ]
    assert (found.row_totals, found.column_totals) == (True, True)


def test_the_same_as_plain_rows() -> None:
    """B.7 "For AI callers": the row's key, the column's, the amount with its currency; and which are totals."""
    got = made("pivot", TWO, **BY)
    assert got.shape == "pivot"
    assert names(got) == ["account", "period", "currency", "amount", "totalOf"]
    assert (got.columns[3].type, got.columns[3].currency_column, got.columns[3].additive) == (
        "money",
        "currency",
        False,
    )
    assert got.rows == (
        ("Rent", "2026-01", "USD", "400", None),
        ("Rent", None, "USD", "400", "row"),
        ("Food", "2026-01", "USD", "0.20", None),
        ("Food", "2026-02", "USD", "10.40", None),
        ("Food", None, "USD", "10.60", "row"),
        ("Food", "2026-01", "EUR", "5", None),
        ("Food", None, "EUR", "5", "row"),
        (None, "2026-01", "USD", "400.20", "column"),
        (None, "2026-02", "USD", "10.40", "column"),
        (None, None, "USD", "410.60", "all"),
        (None, "2026-01", "EUR", "5", "column"),
        (None, None, "EUR", "5", "all"),
    )


def test_the_plain_rows_of_a_balance_name_no_column_they_do_not_have() -> None:
    got = made("pivot", DAYS, **HELD)
    assert names(got) == ["account", "period", "currency", "balance", "totalOf"]
    assert (got.columns[3].currency_column, got.columns[3].day_column) == ("currency", None)


def test_a_running_total_keeps_its_currency_in_a_pivot() -> None:
    """It does not add up, and 400 USD and 5 EUR are still two lines. Must not pass: one, or two rows for one cell."""
    running = made("runningSum", TWO, fields=["amount"])
    first = made("limit", running, count=3)
    found = table(first, valueField="cumulativeAmount")
    assert lines(found) == [
        ("Food", "USD", {"2026-02": "10.10"}, None),
        ("Rent", "USD", {"2026-01": "410.10"}, None),
        ("Food", "EUR", {"2026-01": "5"}, None),
    ]
    assert names(made("pivot", first, **BY, valueField="cumulativeAmount"))[2] == "currency"


def test_a_field_that_is_the_currency_says_it_in_the_totals_too() -> None:
    columns = made("pivot", TWO, rowField="account", columnField="currency")
    assert names(columns) == ["account", "currency", "amount", "totalOf"]
    assert ("Food", "EUR", "5", "row") in columns.rows
    assert ("Food", "USD", "10.60", "row") in columns.rows
    assert [row for row in columns.rows if row[3] == "all"] == [
        (None, "USD", "410.60", "all"),
        (None, "EUR", "5", "all"),
    ]
    rows = made("pivot", TWO, rowField="currency", columnField="period")
    assert names(rows) == ["currency", "period", "amount", "totalOf"]
    assert ("EUR", "2026-01", "5", "column") in rows.rows
    assert ("EUR", None, "5", "all") in rows.rows


# -- balances ----------------------------------------------------------------------------------------------------------

DAYS = held(
    ("Bank", "2026-01", "USD", "1000"),
    ("Cash", "2026-01", "USD", "100"),
    ("Bank", "2026-02", "USD", "1100"),
    ("Bank", "2026-02", "EUR", "7"),
    ("Bank", "2026-03", "USD", "1200"),
)
HELD: dict[str, Any] = {**BY, "valueField": "balance"}


def test_balances_have_each_months_total_and_none_across_the_months() -> None:
    """The owner's own case: 1,000 + 1,100 + 1,200 = 3,300 is money nobody had."""
    found = table(DAYS, **HELD)
    assert lines(found) == [
        ("Bank", "USD", {"2026-01": "1000", "2026-02": "1100", "2026-03": "1200"}, None),
        ("Cash", "USD", {"2026-01": "100"}, None),  # one month only, and still no total beside the others' blanks
        ("Bank", "EUR", {"2026-02": "7"}, None),
    ]
    assert totals(found) == [
        ("USD", {"2026-01": "1100", "2026-02": "1100", "2026-03": "1200"}, None),
        ("EUR", {"2026-02": "7"}, None),
    ]
    assert (found.row_totals, found.column_totals) == (False, True)
    plain = made("pivot", DAYS, **HELD).rows
    assert {row[-1] for row in plain} == {None, "column"}  # no row for a total that is not there


def test_with_the_months_as_rows_the_totals_across_the_accounts_stand() -> None:
    found = table(DAYS, rowField="period", columnField="account", valueField="balance", sortRowsBy="label_asc")
    assert [(key, code, total) for key, code, _, total in lines(found)] == [
        ("2026-01", "USD", "1100"),
        ("2026-02", "USD", "1100"),
        ("2026-02", "EUR", "7"),
        ("2026-03", "USD", "1200"),
    ]
    assert (found.row_totals, found.column_totals, found.totals) == (True, False, ())


def test_balances_of_one_day_have_every_total() -> None:
    found = table(made("where", DAYS, field="period", equals="2026-01"), **HELD)
    assert totals(found) == [("USD", {"2026-01": "1100"}, "1100")]
    assert [one[3] for one in lines(found)] == ["1000", "100"]


def test_one_cell_of_two_days_is_an_error() -> None:
    """Must not pass: a cell of the year with January's and February's balance added, or the last of them."""
    frame = replace(DAYS, columns=(*DAYS.columns, Column("year", "text")), rows=tuple((*r, "2026") for r in DAYS.rows))
    args: dict[str, Any] = {"rowField": "account", "columnField": "year", "valueField": "balance"}
    got, said = tried("pivot", frame, **args)
    assert got is None
    why = '"balance" is what is held on one day, and these rows are of different days'
    assert said == [("NOT_ADDITIVE", "/args/valueField", {"why": why})]
    by_day = made("groupBy", frame, key=["year", "period"], sum=["balance"])  # the mark stays after a function
    assert refused("pivot", by_day, rowField="currency", columnField="year", valueField="balance")[0] == "NOT_ADDITIVE"


# -- what does not add up ----------------------------------------------------------------------------------------------

USED = (Column("account", "account"), Column("period", "text"), Column("used", "percent"))


@pytest.mark.parametrize(
    "column",
    [Column("used", "percent"), Column("used", "number", adds="never"), Column("used", "number", adds="totalled")],
    ids=lambda one: f"{one.type}-{one.adds}",
)
def test_what_does_not_add_up_has_its_cells_and_no_totals(column: Column) -> None:
    """Brief, item 7. Must not pass: 170% of a budget, or the last of two rows for one cell."""
    rows = (("Food", "2026-01", Decimal("0.8")), ("Food", "2026-02", Decimal("0.9")), ("Air", "2026-01", None))
    frame = Frame("rows", (*USED[:2], column), rows)
    found = table(frame, valueField="used")
    assert lines(found) == [  # in the order they came: there is no total to sort by
        ("Food", None, {"2026-01": Decimal("0.8"), "2026-02": Decimal("0.9")}, None),
        ("Air", None, {"2026-01": None}, None),
    ]
    assert (found.row_totals, found.column_totals, found.totals) == (False, False, ())
    twice = replace(frame, rows=(*rows, ("Food", "2026-01", Decimal("0.8"))))
    got, said = tried("pivot", twice, **BY, valueField="used")
    assert got is None
    assert said == [("NOT_ADDITIVE", "/args/valueField", {"why": '"used" does not add up, and one cell has 2 rows'})]


@pytest.mark.parametrize(
    "column", [Column("amount", "text"), Column("amount", None), Column("amount", "number", adds="unstated")]
)
def test_a_value_is_an_amount_by_its_type_alone(column: Column) -> None:
    frame = replace(TWO, columns=(*MONEY[:3], column))
    assert refused("pivot", frame, **BY) == ("BAD_ARG", "/valueField")


def test_an_amount_not_known_is_a_cell_with_no_figure_and_is_told() -> None:
    frame = money(
        ("A", "2026-01", "USD", "10"),
        ("A", "2026-02", "USD", None),
        ("B", "2026-02", "USD", None),
        ("C", "2026-01", "USD", None),
        ("C", "2026-01", "USD", "-2"),
    )
    found = table(frame, unknown=3)
    assert lines(found) == [
        ("A", "USD", {"2026-01": "10", "2026-02": None}, "10"),
        ("C", "USD", {"2026-01": "-2"}, "-2"),
        ("B", "USD", {"2026-02": None}, None),  # nothing known of it: no total, never 0, and last
    ]
    assert totals(found) == [("USD", {"2026-01": "8", "2026-02": None}, "8")]
    alone = held(("Bank", "2026-01", "USD", None), ("Cash", "2026-01", "USD", "1"), ("Bank", "2026-02", "USD", "2"))
    assert totals(table(alone, unknown=1, **HELD)) == [("USD", {"2026-01": "1", "2026-02": "2"}, None)]


def test_an_amount_left_out_of_a_cell_is_told_where_no_total_stands() -> None:
    """A row and a column of two days each, so no axis has totals; one cell still adds two amounts of one day."""
    frame = held(
        ("X", "2026-01", "USD", "1"),
        ("X", "2026-01", "USD", None),
        ("X", "2026-02", "EUR", "2"),
        ("Y", "2026-02", "USD", "3"),
        ("Y", "2026-01", "USD", "4"),
    )
    kinds = ("a", "a", "b", "a", "b")
    frame = replace(
        frame,
        columns=(*frame.columns, Column("kind", "text")),
        rows=tuple((*row, kind) for row, kind in zip(frame.rows, kinds, strict=True)),
    )
    found = table(frame, unknown=1, columnField="kind", valueField="balance")
    assert (found.row_totals, found.column_totals, found.totals) == (False, False, ())
    assert lines(found)[0] == ("X", "USD", {"a": "1"}, None)


def test_nothing_is_said_left_out_when_nothing_was_added() -> None:
    shares = Frame("rows", USED, (("Food", "2026-01", None), ("Air", "2026-02", Decimal(1))))
    assert table(shares, valueField="used").totals == ()


# -- order, labels, days -----------------------------------------------------------------------------------------------

ORDER = money(
    ("b", "2026-01", "USD", "5"),
    ("a", "2026-01", "EUR", "900"),
    ("c", "2026-01", "USD", "20"),
    ("a", "2026-01", "USD", "5.00"),
    ("d", "2026-01", "USD", None),
    ("B", "2026-01", "EUR", "-1"),
)


@pytest.mark.parametrize(
    ("by", "expected"),
    [
        (None, "c:USD b:USD a:USD d:USD a:EUR B:EUR"),
        ("total_desc", "c:USD b:USD a:USD d:USD a:EUR B:EUR"),
        ("total_asc", "b:USD a:USD c:USD d:USD B:EUR a:EUR"),
        ("label_asc", "B:EUR a:USD a:EUR b:USD c:USD d:USD"),
        ("label_desc", "d:USD c:USD b:USD a:USD a:EUR B:EUR"),
    ],
)
def test_totals_of_two_currencies_are_never_compared(by: str | None, expected: str) -> None:
    """900 EUR never stands above 20 USD because its number is larger."""
    found = table(ORDER, unknown=1, **({} if by is None else {"sortRowsBy": by}))
    assert " ".join(f"{one.key}:{one.currency}" for one in found.lines) == expected


@pytest.mark.parametrize("operating", [("USD",), ("EUR", "USD"), ("JPY",), ()])
@pytest.mark.parametrize("by", ["total_desc", "total_asc"])
def test_the_currencies_stand_in_one_order_in_a_pivot_and_a_sort(operating: tuple[str, ...], by: str) -> None:
    """S2536. Must not pass: the currencies as they first come, EUR before the default USD since its row is first."""
    frame = money(
        ("a", "2026-01", "JPY", "9000"), ("b", "2026-01", "EUR", "80"), ("c", "2026-01", "USD", "100"),
        ("d", "2026-01", "JPY", "1"), ("e", "2026-01", "EUR", "81"), ("f", "2026-01", "USD", "7"),
    )  # fmt: skip
    got = made("pivot", frame, operating, **BY, sortRowsBy=by).pivot
    assert got is not None
    sort = made("sortBy", frame, operating, field="amount", order=by.removeprefix("total_"))
    assert [(one.key, one.currency) for one in got.lines] == [(row[0], row[2]) for row in sort.rows]
    first = [*operating, *(code for code in ("EUR", "JPY", "USD") if code not in operating)]
    assert [one.currency for one in got.totals] == first


@pytest.mark.parametrize("by", ["total_desc", "total_asc", "label_asc", "label_desc"])
def test_a_line_with_no_currency_stands_last_of_its_equals(by: str) -> None:
    """S2536 V1-F1. Must not pass: it first, because its row came first or its code is the shortest; and its totals'
    line the same. By label it comes last among lines of one label."""
    nothing, dollars = ("a", "2026-01", None, None), ("a", "2026-01", "USD", "1")
    for rows in ((nothing, dollars), (nothing, ("a", "2026-01", "JPY", "2"), dollars)):
        got = table(money(*rows), unknown=1, sortRowsBy=by)
        codes = ["USD", "JPY", None] if len(rows) == 3 else ["USD", None]
        assert [one.currency for one in got.lines] == codes
        assert [one.currency for one in got.totals] == codes


def test_totals_are_compared_exactly() -> None:
    frame = money(
        ("a", "x", "USD", "1234567890123456789012345678901.1"), ("b", "x", "USD", "1234567890123456789012345678901.2")
    )
    assert [one.key for one in table(frame).lines] == ["b", "a"]
    assert [one.key for one in table(frame, sortRowsBy="total_asc").lines] == ["a", "b"]


def test_columns_stand_in_their_types_order() -> None:
    columns = (Column("account", "text"), Column("month", "number"), Column("n", "number"))
    frame = Frame("rows", columns, (("a", 10, 1), ("a", 9, 1), ("a", None, 1)))
    found = table(frame, columnField="month", valueField="n")
    assert [one.key for one in found.columns] == [None, 9, 10]


def test_a_month_is_written_out_only_when_it_is_one() -> None:
    """Brief, item 8. Must not pass: "13 2026", or two columns that became one because they are shown alike."""
    keys = ("2026-01", "January 2026", "2026-13", "2026-1", "\u0662\u0660\u0662\u0666-01", "2026-01\n", None, "")
    frame = money(*(("a", key, "USD", "1") for key in keys))
    found = table(frame, formatColumn="monthYear")
    assert {one.key: one.label for one in found.columns} == {**{key: key for key in keys}, "2026-01": "January 2026"}
    assert found.lines[0].total == "8"
    assert [one.label for one in table(frame).columns] == [one.key for one in found.columns]


def test_a_columns_days_are_its_steps_never_read_off_its_name() -> None:
    found = table(DAYS, **HELD)
    assert [(one.first_day, one.last_day) for one in found.columns] == [
        ("2026-01-01", "2026-01-31"),
        ("2026-02-01", "2026-02-28"),
        ("2026-03-01", "2026-03-31"),
    ]
    assert {(one.first_day, one.last_day) for one in table(TWO).columns} == {(None, None)}
    flows = replace(DAYS, columns=(*DAYS.columns[:5], replace(MONEY[3], name="flow")))
    year = replace(
        flows, columns=(*flows.columns, Column("year", "text")), rows=tuple((*r, "2026") for r in flows.rows)
    )
    (whole,) = table(year, columnField="year", valueField="flow").columns
    assert (whole.first_day, whole.last_day) == (None, None)  # of three periods: a link has no one of them to open
    texts = replace(
        DAYS, columns=tuple(replace(c, type="text") if c.name == "period_from" else c for c in DAYS.columns)
    )
    assert table(texts, **HELD).columns[0].first_day is None


# -- names and keys ----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("args", "place"),
    [
        ({}, "/columnField"),  # no `year_month` here
        ({"columnField": "nope"}, "/columnField"),
        ({"columnField": "account"}, ""),
        ({"columnField": "amount"}, "/columnField"),
        ({"rowField": "amount", "columnField": "period"}, "/rowField"),
        ({"rowField": "period", "columnField": "period"}, ""),
        ({"columnField": "period", "valueField": "nope"}, "/valueField"),
        ({"columnField": "period", "valueField": "currency"}, "/valueField"),
    ],
)
def test_an_argument_that_names_no_fitting_column(args: dict[str, Any], place: str) -> None:
    assert refused("pivot", TWO, **args) == ("BAD_ARG", place)


def test_v03s_names_are_taken_when_the_frame_has_them() -> None:
    frame = replace(TWO, columns=(MONEY[0], Column("year_month", "text"), *MONEY[2:]))
    assert made("pivot", frame).rows == tuple(made("pivot", TWO, **BY).rows)


def test_a_column_named_as_the_pivots_own_is_refused() -> None:
    frame = replace(TWO, columns=(Column("totalOf", "text"), *MONEY[1:]))
    assert refused("pivot", frame, rowField="totalOf", columnField="period") == ("BAD_ARG", "")


def test_keys_that_look_alike_stay_apart() -> None:
    columns = (Column("k", None), Column("c", None), Column("n", "number"))
    cells = (None, "", "None", "0", 0, False)
    frame = Frame("rows", columns, tuple((k, c, 1) for k in cells for c in cells))
    found = table(frame, rowField="k", columnField="c", valueField="n")
    assert (len(found.columns), len(found.lines)) == (6, 6)
    assert {cell for one in found.lines for _, cell in one.cells} == {1}
    assert found.totals[0].total == 36


def test_no_rows_make_an_empty_pivot() -> None:
    got = made("pivot", money(), **BY)
    assert (got.rows, got.pivot) == ((), Pivot((), (), (), True, True))
