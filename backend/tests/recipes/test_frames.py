"""A query's rows as a typed frame (B-core B.1 `columns` and "Untyped frames", B.7 "Frames"; S2512's Brief items 3 to 6
and its note on yes/no columns; S2514's items 24 to 26 and 30).

The rule: a cell is checked against its column's type, never converted to it; a column the recipe does not type says
only what SQLite says of its cells."""

from __future__ import annotations

import tracemalloc
from decimal import Decimal
from typing import Any

import pytest

from app.recipes.core.frames import Column, Frame, column_type, typed
from app.recipes.core.issues import Issue

pytestmark = [pytest.mark.cap("CAP-DASH-RUN"), pytest.mark.inv("INV-06")]

AT = ("steps", 0)


def frame(names: list[str], rows: list[tuple[Any, ...]], **stated: str) -> tuple[Frame | None, list[Issue]]:
    issues: list[Issue] = []
    return typed(names, rows, stated, AT, issues.append), issues


def good(names: list[str], rows: list[tuple[Any, ...]], **stated: str) -> Frame:
    got, issues = frame(names, rows, **stated)
    assert got is not None, issues
    assert issues == []
    return got


def refused(names: list[str], rows: list[tuple[Any, ...]], **stated: str) -> tuple[str, str]:
    got, (one,) = frame(names, rows, **stated)
    assert got is None
    assert one.code.value == "SHAPE"
    return one.path, str(one.args["rule"])


@pytest.mark.parametrize(
    ("cells", "wanted", "out"),
    [
        ([1, 2.5, None], "number", [1, Decimal("2.5"), None]),
        (["2026-01-01"], "text", ["2026-01-01"]),  # never a date from a text's look
        (["12.50"], "text", ["12.50"]),  # nor money
        ([], None, []),
        ([None], None, [None]),
        ([1, "x", 0.1], None, [1, "x", Decimal("0.1")]),  # mixed: not stated
    ],
)
def test_an_untyped_column_says_only_what_sqlite_says_of_its_cells(
    cells: list[Any], wanted: str | None, out: list[Any]
) -> None:
    got = good(["amount"], [(c,) for c in cells])
    assert got.columns == (Column("amount", wanted, adds="unstated"),)  # pyright: ignore[reportArgumentType]
    assert [r[0] for r in got.rows] == out
    assert not any(isinstance(r[0], float) for r in got.rows)


def test_money_goes_out_as_written_with_its_currency_column() -> None:
    got = good(["amount", "currency"], [("-10.50", "INR"), (None, None)], amount="money:currency")
    assert got.columns == (Column("amount", "money", "currency"), Column("currency", "text", adds="unstated"))
    assert got.rows == (("-10.50", "INR"), (None, None))


PLAIN_ONLY = ["1e3", "1,000", "1_000", "+5", "\u0665", " 5", "", "abc", "5\n", "NaN", "-", "--5", ".5", "5.", "1.2.3"]


@pytest.mark.parametrize("cell", [10.5, 10, *PLAIN_ONLY, "1" * 129])
@pytest.mark.parametrize("kind", ["money", "units"])
def test_a_money_cell_is_decimal_text_or_refused(cell: Any, kind: str) -> None:
    path, rule = refused(["amount", "c"], [("1", "INR"), (cell, "INR")], amount=f"{kind}:c")
    assert path == "/steps/0/columns/amount"
    assert rule.startswith('"amount": row 2 ')


@pytest.mark.parametrize("currency", [None, "", 5])
def test_an_amount_without_its_currency_is_refused_never_the_default_one(currency: Any) -> None:
    path, rule = refused(["amount", "c"], [("1.00", currency)], amount="money:c")
    assert path == "/steps/0/columns/amount"
    assert "currency" in rule


@pytest.mark.parametrize(
    ("kind", "good_cells", "out", "bad"),
    [
        ("number", [1, 1.5], [1, Decimal("1.5")], ["1", float("inf")]),
        ("percent", [0.25], [Decimal("0.25")], ["25%"]),
        ("text", ["x", ""], ["x", ""], [1, 1.5]),
        ("account", ["Assets:Bank"], ["Assets:Bank"], [1]),
        ("date", ["2026-02-28"], ["2026-02-28"], ["2026-02-30", "2026-1-01", 20260101]),
        ("bool", [1, 0], [True, False], [2, "true", 1.0]),
    ],
)
def test_a_typed_cell_is_checked_never_converted(kind: str, good_cells: list[Any], out: list[Any], bad: Any) -> None:
    got = good(["x"], [(c,) for c in [*good_cells, None]], x=kind)
    assert [r[0] for r in got.rows] == [*out, None]
    assert [type(r[0]) for r in got.rows] == [*map(type, out), type(None)]
    for cell in bad:
        assert refused(["x"], [(cell,)], x=kind)[0] == "/steps/0/columns/x"


def test_an_exponent_is_never_written_out() -> None:
    """RT-H1: `1E+1000000000` is a text of 13 characters, and a billion digits in plain notation."""
    tracemalloc.start()
    try:
        refused(["amount", "c"], [("1E+100000000", "INR")], amount="money:c")
        assert tracemalloc.get_traced_memory()[1] < 1_000_000
    finally:
        tracemalloc.stop()
    assert good(["amount", "c"], [("-" + "9" * 127, "INR")], amount="money:c").rows


def test_an_infinity_and_a_blob_are_refused_in_any_column() -> None:
    assert refused(["x"], [(float("inf"),)])[0] == "/steps/0/sql"
    assert refused(["x"], [(b"x",)])[0] == "/steps/0/sql"
    assert refused(["x"], [(b"x",)], x="text")[0] == "/steps/0/columns/x"


def test_two_columns_of_one_name_and_a_type_for_no_column_are_refused() -> None:
    path, rule = refused(["x", "x"], [(1, 2)])
    assert path == "/steps/0/sql"
    assert '"x"' in rule
    assert refused(["x"], [], y="number")[0] == "/steps/0/columns/y"
    assert refused(["x"], [], x="money:currency")[0] == "/steps/0/columns/x"


def test_each_wrong_column_is_one_issue() -> None:
    got, issues = frame(["a", "b"], [("x", "x")] * 50, a="number", b="number")
    assert got is None
    assert [one.path for one in issues] == ["/steps/0/columns/a", "/steps/0/columns/b"]


@pytest.mark.parametrize("text", ["money", "money:", "units", "number:x", "Money:c", "text_list", "cash", ""])
def test_a_type_is_one_of_the_words(text: str) -> None:
    assert column_type(text) is None
    assert column_type("money:a:b") == ("money", "a:b", None)  # a column's name may hold a colon
    assert column_type("bool") == ("bool", None, None)
