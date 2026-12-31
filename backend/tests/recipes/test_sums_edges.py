"""The functions that sum, at the edges the verifier and the finance red team found (S2526, fix round 1; F1 to F5, V1 to
V4), each through a run. The figures are worked out by hand."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.recipes.catalog.registry import catalog
from app.recipes.usecases import run as run_module
from tests.recipes.contained_support import ran_as_agent
from tests.recipes.ledger_support import Book, board, card, rig, step, txn
from tests.recipes.run_support import Rig, codes, fn, many_cells, said, sql

pytestmark = [
    pytest.mark.op("dashboards.run"),
    pytest.mark.cap("CAP-TX-GROUPBY"),
    pytest.mark.cap("CAP-TX-APPENDTOTAL"),
    pytest.mark.cap("CAP-TX-RUNNINGSUM"),
    pytest.mark.cap("CAP-TX-PIVOT"),
]

USD = "USD"
MOVED = Book(
    txns=(
        txn("2025-01-05", ("Assets:A", "1000", USD), ("Equity:O", "-1000", USD)),
        txn("2025-02-05", ("Assets:B", "1000", USD), ("Assets:A", "-1000", USD)),
        txn("2025-01-20", ("Expenses:Food", "10.10", USD), ("Liabilities:Card", "-10.10", USD)),
        txn("2025-01-21", ("Expenses:Food", "500", "INR"), ("Liabilities:Card", "-500", "INR")),
        txn("2025-03-02", ("Expenses:Food", "7", USD), ("Liabilities:Card", "-7", USD)),
        txn("2026-01-09", ("Expenses:Food", "30", USD), ("Liabilities:Card", "-30", USD)),
    ),
    closed={},
)
"""1,000.00 that stands in A at the end of January and in B at the end of February, and food in two Januaries."""
PIVOT: dict[str, Any] = {"type": "pivot"}


@pytest.fixture
def moved(tmp_path: Path) -> Rig:
    return rig(tmp_path, MOVED, datetime(2026, 4, 1, 12, tzinfo=UTC))


@pytest.fixture
def plain(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def held(**more: Any) -> dict[str, Any]:
    spec = {"by": ["account"], "every": "month", "accounts": {"under": ["Assets"]}}
    return step("s", measure="balance", start="2025-01-01", **({"as_of": "2025-02-28"} | spec | more))


def spent(**more: Any) -> dict[str, Any]:
    spec: dict[str, Any] = {"by": ["account"], "every": "month", "start": "2025-01-01", "end": "2026-02-28"}
    return step("s", measure="flow", accounts={"kind": ["Expenses"]}, **(spec | more))


def pivot(r: Rig, source: dict[str, Any], row: str, column: str, value: str) -> dict[str, Any]:
    made = fn("p", "pivot", "s", rowField=row, columnField=column, valueField=value)
    (got,) = r.run(board(card("c", source, made, visualization=PIVOT)))["widgets"]
    assert got["status"] == "ok", got["issues"]
    return got["frame"]["pivot"]


# -- F2: no total across days ------------------------------------------------------------------------------------------


PERIODS = ("period", "period_from", "period_to", "period_month", "period_month_name")


@pytest.mark.parametrize("period", PERIODS)
def test_money_that_moved_is_not_shown_twice(moved: Rig, period: str) -> None:
    """Must not pass: A 1,000 and B 1,000 under "Total", 2,000 to a reader of money that was 1,000 on each day."""
    got = pivot(moved, held(), "account", period, "balance")
    assert [(one["key"], one["total"]) for one in got["rows"]] == [("Assets:A", None), ("Assets:B", None)]
    (total,) = got["totals"]
    assert ([one["value"] for one in total["cells"]], total["total"]) == (["1000", "1000"], None)
    assert (got["row_totals"], got["column_totals"]) == (False, True)


def test_with_months_as_lines_each_months_total_stands(moved: Rig) -> None:
    got = pivot(moved, held(), "period", "account", "balance")
    assert {one["key"]: one["total"] for one in got["rows"]} == {"2025-01": "1000", "2025-02": "1000"}
    assert (got["row_totals"], got["column_totals"], got["totals"]) == (True, False, [])


def test_two_periods_as_lines_and_columns_leave_no_total_of_days(moved: Rig) -> None:
    """Months by years: each line and each column goes over days."""
    got = pivot(moved, held(by=[]), "period_year", "period_month", "balance")
    assert (got["row_totals"], got["column_totals"], got["totals"]) == (False, False, [])
    for row, column in (("period", "period_month_name"), ("period_month_name", "period")):  # each cell a day of its own
        got = pivot(moved, held(by=[]), row, column, "balance")
        assert (got["row_totals"], got["column_totals"], got["totals"]) == (False, False, [])


def test_a_line_or_column_of_several_days_has_no_total(moved: Rig) -> None:
    """The year holds A's January and B's February. Must not pass: 2,000, or an error of the whole card."""
    lines = pivot(moved, held(), "period_year", "account", "balance")
    columns = pivot(moved, held(), "account", "period_year", "balance")
    for table in (lines, columns):
        assert (table["row_totals"], table["column_totals"], table["totals"]) == (False, False, [])


def test_what_does_not_add_up_has_no_total_by_period_either(moved: Rig) -> None:
    """How many closed accounts hold something is no sum, of one day or of more."""
    lines = pivot(moved, held(), "period", "account", "closed_accounts")
    columns = pivot(moved, held(), "account", "period", "closed_accounts")
    for table in (lines, columns):
        assert (table["row_totals"], table["column_totals"], table["totals"]) == (False, False, [])


def test_days_that_no_line_or_column_names_leave_no_total(moved: Rig) -> None:
    """A stands in January alone and B in February alone, and the table says no day."""
    source = held(by=["account", "account_kind"])
    for row, column in (("account", "account_kind"), ("account_kind", "account")):
        kinds = pivot(moved, source, row, column, "balance")
        assert (kinds["row_totals"], kinds["column_totals"], kinds["totals"]) == (False, False, [])


def test_two_currencies_each_of_one_day_leave_no_total_when_their_days_differ(tmp_path: Path) -> None:
    """The balances are of two days, each currency's of one: totals would come and go with the data."""
    book = Book(
        txns=(
            txn("2025-01-05", ("Assets:A", "1000", USD), ("Equity:O", "-1000", USD)),
            txn("2025-02-01", ("Assets:A", "-1000", USD), ("Equity:O", "1000", USD)),
            txn("2025-02-05", ("Assets:B", "90", "INR"), ("Equity:O", "-90", "INR")),
        ),
        closed={},
    )
    r = rig(tmp_path, book, datetime(2025, 3, 1, 12, tzinfo=UTC))
    got = pivot(r, held(by=["account", "account_kind"]), "account", "account_kind", "balance")
    assert [(one["key"], one["currency"]) for one in got["rows"]] == [("Assets:A", USD), ("Assets:B", "INR")]
    assert (got["row_totals"], got["column_totals"], got["totals"]) == (False, False, [])


def test_the_months_stay_months_through_a_function(moved: Rig) -> None:
    by = fn("g", "groupBy", "s", key=["account", "period"], sum=["balance"])
    made = fn("p", "pivot", "g", rowField="account", columnField="period", valueField="balance")
    (got,) = moved.run(board(card("c", held(), by, made, visualization=PIVOT)))["widgets"]
    table = got["frame"]["pivot"]
    assert (table["row_totals"], table["column_totals"]) == (False, True)


def test_balances_of_one_day_and_flows_keep_every_total(moved: Rig) -> None:
    one_day = pivot(moved, held(as_of="2025-01-31"), "account", "period", "balance")
    flows = pivot(moved, spent(), "account", "period", "flow")
    for table in (one_day, flows):
        assert (table["row_totals"], table["column_totals"]) == (True, True)
        assert None not in {one["total"] for one in (*table["rows"], *table["totals"])}


# -- F3: a column's days are its money's -------------------------------------------------------------------------------


def days(table: dict[str, Any]) -> list[tuple[Any, ...]]:
    return [(one["key"], one["first_day"], one["last_day"]) for one in table["columns"]]


def test_a_column_of_two_periods_has_no_days(moved: Rig) -> None:
    """Must not pass: January of two years as 2025-01-01 to 2026-01-31, whose link opens the year between too."""
    assert days(pivot(moved, spent(), "account", "period_month_name", "flow")) == [
        ("January", None, None),
        ("March", "2025-03-01", "2025-03-31"),
    ]
    assert days(pivot(moved, spent(), "period", "account", "flow")) == [("Expenses:Food", None, None)]


# -- F4, F5: a total is always marked as one ---------------------------------------------------------------------------


def totalled(*more: dict[str, Any], **shown: Any) -> dict[str, Any]:
    return card("c", spent(every="year"), fn("t", "appendTotal", "s", field="flow"), *more, **shown)


def test_a_total_stays_marked_when_its_amount_is_taken_out(moved: Rig) -> None:
    doc = board(
        totalled(fn("f", "pluck", "t", field="flow")),
        {**totalled(fn("w", "where", "t", field="isTotal", equals=True), fn("g", "pluck", "w", field="flow"),
                    fn("f", "firstValue", "g")), "id": "d"},
    )  # fmt: skip
    plucked, first = moved.run(doc)["widgets"]
    assert [one["name"] for one in plucked["frame"]["columns"]] == ["flow", "currency", "isTotal"]
    assert plucked["frame"]["rows"] == [
        ["17.10", "USD", False],
        ["500", "INR", False],
        ["30", "USD", False],
        ["47.10", "USD", True],
        ["500", "INR", True],
    ]
    assert first["frame"]["rows"] == [["47.10", "USD", True]]


def test_a_pivot_never_takes_totals_for_lines(moved: Rig) -> None:
    """Must not pass: a line "Total" among the accounts, in a column with no name."""
    made = fn("p", "pivot", "t", rowField="account", columnField="period", valueField="flow")
    (got,) = moved.run(board(totalled(made, visualization=PIVOT)))["widgets"]
    assert [(one["code"], one["path"]) for one in got["issues"]] == [
        ("NOT_ADDITIVE", "/widgets/0/steps/2/args/valueField")
    ]


def lines(got: dict[str, Any]) -> list[tuple[str, str]]:
    return [(one["currency"], one["amount"]) for one in got["help"]["lines_negated"]]


def test_a_cards_own_lines_are_not_its_totals(moved: Rig) -> None:
    asks = {"helpText": "{{lines.negated}}"}
    alone = fn("w", "where", "t", field="isTotal", equals=True)
    doc = board(totalled(**asks), {**totalled(alone, **asks), "id": "d"})
    all_rows, only_totals = moved.run(doc)["widgets"]
    assert sorted(lines(all_rows)) == [("INR", "-500"), ("USD", "-17.10"), ("USD", "-30")]
    assert sorted(lines(only_totals)) == [("INR", "-500"), ("USD", "-47.10")]  # what this card draws


# -- the order beside an amount ----------------------------------------------------------------------------------------


def test_what_is_kept_beside_an_amount_comes_after_what_was_there(moved: Rig) -> None:
    """A chart that reads columns by their place finds the currency where it was."""
    got = moved.card(held(), fn("f", "pluck", "s", field="balance"))
    assert [one["name"] for one in got["frame"]["columns"]] == ["balance", "currency", "period_to"]


# -- F1: what an author reads ------------------------------------------------------------------------------------------

REAL = "SELECT account, currency, CAST(amount AS REAL) AS amount, amount AS as_text FROM r_postings"


@pytest.mark.parametrize("name", ["amount", "as_text"])
def test_an_untyped_amount_is_sent_to_money_not_to_number(plain: Rig, name: str) -> None:
    got = plain.card(sql("q", REAL), fn("f", "appendTotal", "q", field=name))
    assert codes(got) == ["BAD_ARG"]
    words = said(got["issues"][0])
    assert f'"{name}"' in words
    assert '"money:<currency column>"' in words
    assert '"number" has no currency' in words
    assert "…" not in words


def test_no_word_of_it_is_cut_for_a_long_name(plain: Rig) -> None:
    name = "a" * 300
    got = plain.card(sql("q", f"SELECT 1 AS {name}"), fn("f", "runningSum", "q", fields=[name]))
    words = said(got["issues"][0])
    assert words.endswith("all rows are added.")


def test_a_real_typed_as_money_is_not_sent_to_number(plain: Rig) -> None:
    got = plain.card(sql("q", REAL, columns={"amount": "money:currency"}))
    assert codes(got) == ["SHAPE"]
    words = said(got["issues"][0])
    assert "decimal text" in words
    assert 'typed "number" it has no currency' in words
    assert "…" not in words
    whole = plain.card(sql("q", "SELECT 'USD' AS currency, 5 AS amount", columns={"amount": "money:currency"}))
    assert codes(whole) == ["SHAPE"]
    assert "REAL" not in said(whole["issues"][0])  # SQLite's 5 is a whole number: the words are true of both


def test_the_catalog_says_what_a_number_is() -> None:
    entry = catalog().entry("step_kinds", "sql")
    assert entry is not None
    assert '"number" has no currency' in entry.description
    assert "added over all rows" in entry.description


# -- V1: a pivot that does not fit is made once ------------------------------------------------------------------------


@pytest.mark.parametrize("agent", [False, True])
def test_what_does_not_fit_is_not_made_again_for_each_card(
    plain: Rig, monkeypatch: pytest.MonkeyPatch, agent: bool
) -> None:
    """Must not pass: the table, or the rows, written once for each of the cards that draw it, then thrown away."""
    tables: list[int] = []
    cells: list[int] = []
    table, written = run_module._pivot, run_module._written  # pyright: ignore[reportPrivateUsage]

    def counted(found: Any) -> Any:
        tables.append(1)
        return table(found)

    def wrote(cell: Any) -> Any:
        cells.append(1)
        return written(cell)

    monkeypatch.setattr(run_module, "_pivot", counted)
    monkeypatch.setattr(run_module, "_written", wrote)

    def cost(cards: int, room: int) -> tuple[int, int, set[str]]:
        limits = run_module.RunLimits(answer_bytes=room)
        monkeypatch.setattr("app.recipes.run_operation.RunLimits", lambda: limits)
        query, made = many_cells(2000)
        doc = board(*(card(f"c{i}", output="f", visualization=PIVOT) for i in range(cards)), steps=[query, made])
        tables.clear()
        cells.clear()
        got = ran_as_agent(plain, doc) if agent else plain.run(doc)
        return len(tables), len(cells), {one["status"] for one in got["widgets"]}

    for room, made in ((60_000, 0), (200_000, 1)):  # not even its rows fit; its rows do, and its table does not
        one, many = cost(2, room), cost(12, room)
        assert (one[0], many[0], many[2]) == (made, made, {"error"})
        assert many[1] < 1.5 * one[1]  # the other cards' ids leave it a little less room, so not quite the same
    whole = cost(12, 64 * 1024 * 1024)
    assert (whole[0], whole[2]) == (1, {"ok"})


def test_a_first_row_that_does_not_fit_is_written_once(plain: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    """The same of any other frame: its one row was written again for each card."""
    cells: list[int] = []
    written = run_module._written  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(run_module, "_written", lambda cell: cells.append(1) or written(cell))  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    limits = run_module.RunLimits(answer_bytes=200_000)
    monkeypatch.setattr("app.recipes.run_operation.RunLimits", lambda: limits)
    wide = sql("q", "SELECT hex(zeroblob(120000)) AS wide")
    got = plain.run(board(*(card(f"c{i}", output="q") for i in range(12)), steps=[wide]))
    assert ({one["status"] for one in got["widgets"]}, len(cells)) == ({"error"}, 1)


# -- V2, V3: an amount's currency column -------------------------------------------------------------------------------

ODD = "SELECT 'a' AS account, 'm' AS year_month, '10' AS amount, '2' AS b, 'USD' AS u"
SELF = {"amount": "money:amount"}
CHAINED = {"amount": "money:b", "b": "money:u"}


@pytest.mark.parametrize(
    ("columns", "function", "args", "place"),
    [
        (SELF, "groupBy", {"key": "account", "sum": ["amount"]}, "sum/0"),
        (SELF, "pivot", {}, "valueField"),
        (SELF, "appendTotal", {"field": "amount"}, "field"),
        (SELF, "runningSum", {"fields": ["amount"]}, "fields/0"),
        (CHAINED, "groupBy", {"key": "account", "sum": ["amount", "b"]}, "sum/0"),
        (CHAINED, "groupBy", {"key": "account", "sum": ["b", "amount"]}, "sum/1"),
    ],
)
def test_an_amount_is_never_the_currency_of_another(
    plain: Rig, columns: dict[str, str], function: str, args: dict[str, Any], place: str
) -> None:
    """Must not pass: two columns of one name in the answer."""
    got = plain.card(sql("q", ODD, columns=columns), fn("f", function, "q", **args))
    assert [(one["code"], one["path"]) for one in got["issues"]] == [("BAD_ARG", f"/widgets/0/steps/1/args/{place}")]


def test_a_number_is_no_currency_either(plain: Rig) -> None:
    query = sql("q", "SELECT 'a' AS k, NULL AS v, 3 AS n", columns={"v": "money:n", "n": "number"})
    assert codes(plain.card(query, fn("f", "groupBy", "q", key="k", sum=["v", "n"]))) == ["BAD_ARG"]


@pytest.mark.parametrize(
    ("function", "args", "place"),
    [
        ("groupBy", {"key": [], "sum": ["b"]}, "sum/0"),
        ("appendTotal", {"field": "b"}, "field"),
        ("runningSum", {"fields": ["b"]}, "fields/0"),
    ],
)
@pytest.mark.parametrize("drops", [("pluck", {"field": "amount"}), ("firstValue", {})], ids=lambda one: one[0])
def test_an_amount_that_lost_its_currency_is_a_located_mistake(
    plain: Rig, drops: tuple[str, dict[str, Any]], function: str, args: dict[str, Any], place: str
) -> None:
    """Must not pass: INTERNAL, or a sum over whatever currencies its rows were in."""
    query = "SELECT '1' AS amount, '2' AS b, 'USD' AS u UNION ALL SELECT '1', '3', 'EUR'"
    got = plain.card(
        sql("q", query, columns=CHAINED), fn("p", drops[0], "q", **drops[1]), fn("f", function, "p", **args)
    )
    assert [(one["code"], one["path"]) for one in got["issues"]] == [("BAD_ARG", f"/widgets/0/steps/2/args/{place}")]
    assert 'gives no column "u", which names what "b" is of' in said(got["issues"][0])
