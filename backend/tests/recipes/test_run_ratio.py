"""`ratio` in a run (S2537, BB0b): the recipe of B-boards B.3 on the March example of its Finance meaning, to the window
and to an AI app; one broken card beside good ones; and the demo household, each rate held to the two figures beside it
by multiplication. The example's sums are bean-query's over the same entries (`MARCH`; the journal has the queries)."""

from __future__ import annotations

import sqlite3
import sys
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from app.content.demo import Size, anchor_from_iso, default_fragments, generate
from app.mirror.query import SLOT
from app.recipes.usecases.run import RunLimits
from tests.ops.operations_real_engine_support import LINEAGE
from tests.recipes.contained_support import ran_as_agent
from tests.recipes.ledger_support import Book, board, card, rig, step, table, txn
from tests.recipes.run_support import Rig, codes, fn, said, sql
from tests.transactions.totals_oracle_support import call, running

pytestmark = [pytest.mark.op("dashboards.run"), pytest.mark.cap("CAP-TX-RATIO"), pytest.mark.inv("INV-06")]

BANK = "Assets:Bank"
WORKSPACE = f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}'
MARCH = Book(
    txns=(
        txn("2026-03-01", ("Income:Salary", "-5000.00", "USD"), (BANK, "5000.00", "USD")),
        txn("2026-03-02", ("Income:Gains", "-300.00", "USD"), (BANK, "300.00", "USD")),
        txn("2026-03-03", ("Income:Interest", "-12.50", "USD"), (BANK, "12.50", "USD")),
        txn("2026-03-04", ("Expenses:Rent", "2000.00", "USD"), (BANK, "-2000.00", "USD")),
        txn("2026-03-05", ("Expenses:Food", "540.00", "USD"), (BANK, "-540.00", "USD")),
        txn("2026-03-06", ("Expenses:Electronics", "-40.00", "USD"), (BANK, "40.00", "USD")),
        txn("2026-03-07", ("Income:Rent", "-25000.00", "INR"), (BANK, "25000.00", "INR")),
        txn("2026-03-08", ("Expenses:Repairs", "4000.00", "INR"), (BANK, "-4000.00", "INR")),
        txn("2026-03-09", ("Expenses:Travel", "900", "JPY"), (BANK, "-900", "JPY")),  # a currency only spent in
        txn("2026-03-10", ("Income:Salary", "50.00", "CHF"), (BANK, "-50.00", "CHF")),  # an income taken back
        txn("2026-03-11", ("Income:Gift", "-80.00", "EUR"), ("Expenses:Travel", "80.00", "EUR")),  # all of it spent
    )
)
DATES = {"start": "2026-03-01", "end": "2026-03-31"}
INCOME = step("income", measure="flow", accounts={"kind": ["Income"]}, sign="negated", **DATES)
SAVINGS = step(
    "savings", measure="flow", accounts={"kind": ["Income", "Expenses"]}, sign="negated", zeros="keep", **DATES
)
ARGS: dict[str, Any] = {"as": "percent", "places": 1}
KPI = {"type": "kpi", "multiCurrency": True, "valueField": "rate", "noteField": "note"}
RATES = [
    ("USD", "2812.50", "52.9", None),
    ("CHF", "-50.00", None, "DIVISOR_NEGATIVE"),
    ("EUR", "0.00", "0.0", None),
    ("INR", "21000.00", "84.0", None),
    ("JPY", "-900", None, "DIVISOR_ZERO"),
]


def ratio(*inputs: str, **more: Any) -> dict[str, Any]:
    return fn("rate", "ratio", *(inputs or ("savings", "income")), **{**ARGS, **more})


def opened(tmp_path: Path, files: dict[str, str]) -> Path:
    """A workspace of `files` for the real engine."""
    folder = tmp_path / "Books"
    for name, text in {**files, ".finzytrack/workspace.json": WORKSPACE}.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8")
    return folder


@pytest.fixture
def books(tmp_path: Path) -> Rig:
    return rig(tmp_path, MARCH, datetime(2026, 4, 1, 12, tzinfo=UTC))


def rows(got: dict[str, Any]) -> list[tuple[Any, ...]]:
    return table(got, "currency", "flow", "rate", "note")


def test_the_savings_rate_of_the_specs_example(books: Rig) -> None:
    (got,) = books.run(board(card("rate", INCOME, SAVINGS, ratio(), visualization=KPI)))["widgets"]
    assert (got["status"], got["issues"], rows(got)) == ("ok", [], RATES)
    column = got["frame"]["columns"][-2]
    assert (column["name"], column["type"], column["additive"], column["currency_column"]) == (
        "rate",
        "percent",
        False,
        None,
    )


def test_the_recipe_of_b3_by_its_period(books: Rig) -> None:
    """The card as B-boards B.3 has it, with the year of its parameter."""
    dates = {"from": "{{period.from}}", "to": "{{period.to}}"}
    income = {"measure": "flow", "accounts": {"kind": ["Income"]}, "sign": "negated", **dates}
    savings = {**income, "accounts": {"kind": ["Income", "Expenses"]}, "zeros": "keep"}
    written: dict[str, Any] = {
        "id": "savings-rate",
        "title": "Savings rate",
        "area": "1 / 10 / 2 / 13",
        "helpText": "Savings as a share of income, in each currency. Gains from sales count as income.",
        "steps": [
            {"id": "income", "kind": "ledger", "ledger": income},
            {"id": "savings", "kind": "ledger", "ledger": savings},
            {"id": "rate", "kind": "fn", "fn": "ratio", "inputs": ["savings", "income"], "args": ARGS},
        ],
        "visualization": {
            "type": "kpi",
            "icon": "%",
            "multiCurrency": True,
            "valueField": "rate",
            "noteField": "note",
            "noteTexts": {
                "DIVISOR_ZERO": "No income in {{row.currency}} in {{params.year}}, so no rate.",
                "DIVISOR_NEGATIVE": "Income in {{row.currency}} is below zero in {{params.year}}, so no rate.",
            },
        },
    }
    params = [{"name": "year", "label": "Year", "type": "number", "default": 2026}]
    (got,) = books.run(board(written, params=params, period={"year": "year"}))["widgets"]
    assert (got["status"], got["issues"], rows(got)) == ("ok", [], RATES)
    (none,) = books.run(board(written, params=params, period={"year": "year"}), params={"year": 2025})["widgets"]
    assert (none["status"], none["issues"]) == ("empty", [])


def test_an_ai_app_gets_the_same(books: Rig) -> None:
    (got,) = ran_as_agent(books, board(card("rate", INCOME, SAVINGS, ratio(), visualization=KPI)))["widgets"]
    assert (got["status"], got["issues"], rows(got)) == ("ok", [], RATES)


def test_without_kept_zeros_a_currency_all_spent_has_no_line(books: Rig) -> None:
    """Why the recipe keeps the zeros of its savings (B-boards B.3): a step leaves a row of zero out."""
    bare = {**SAVINGS, "ledger": {key: one for key, one in SAVINGS["ledger"].items() if key != "zeros"}}
    assert [row[0] for row in rows(books.card(INCOME, bare, ratio()))] == ["USD", "CHF", "INR", "JPY"]


def test_the_places_may_be_a_parameter(books: Rig) -> None:
    params = [{"name": "n", "type": "number", "default": 2}]
    doc = board(card("rate", INCOME, SAVINGS, ratio(places="{{params.n}}")), params=params)
    (got,) = books.run(doc)["widgets"]
    assert [row[2] for row in rows(got)] == ["52.94", None, "0.00", "84.00", None]


def test_a_mistake_stays_on_its_card(books: Rig) -> None:
    some = fn("some", "where", "income", field="currency", equals="USD")
    typed = sql("typed", "SELECT 'USD' AS currency, '1' AS flow", columns={"flow": "money:currency"})
    doc = board(
        card("good", INCOME, SAVINGS, ratio()),
        card("left-out", INCOME, some, SAVINGS, ratio("savings", "some")),
        card("first-left-out", INCOME, some, ratio("some", "income")),
        card("sql", INCOME, typed, ratio("income", "typed")),
        card(
            "by",
            INCOME,
            {**INCOME, "id": "by", "ledger": {**INCOME["ledger"], "by": ["account"]}},
            ratio("income", "by"),
        ),
        card("again", INCOME, SAVINGS, ratio()),
    )
    good, *bad, again = books.run(doc)["widgets"]
    assert rows(good) == rows(again) == RATES
    assert [(codes(one), one["issues"][0]["path"], one["frame"]) for one in bad] == [
        (["BAD_ARG"], "/widgets/1/steps/3/inputs/1", None),
        (["BAD_ARG"], "/widgets/2/steps/2/inputs/0", None),
        (["BAD_ARG"], "/widgets/3/steps/2/inputs/1", None),
        (["BAD_ARG"], "/widgets/4/steps/2/inputs/1", None),
    ]


def test_a_cut_step_is_refused_on_both_sides(books: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.recipes.run_operation.RunLimits", lambda: RunLimits(rows=4))  # savings has five
    for n, inputs in enumerate((("savings", "income"), ("income", "savings"))):
        got = books.card(INCOME, SAVINGS, ratio(*inputs))
        assert (codes(got), got["issues"][0]["path"]) == (["BAD_ARG"], f"/widgets/0/steps/2/inputs/{n}")
        assert '"savings" gives more rows than are read' in said(got["issues"][0])


@pytest.mark.parametrize("measure", ["balance", "value", "cost", "unrealized_gain"])
def test_what_is_held_is_not_divided(books: Rig, measure: str) -> None:
    """Must not pass: `DIVISOR_ZERO` for a cost that is not known."""
    held = step("held", measure=measure)
    for n, inputs in enumerate((("held", "income"), ("income", "held"))):
        got = books.card(INCOME, held, ratio(*inputs))
        assert (codes(got), got["issues"][0]["path"]) == (["BAD_ARG"], f"/widgets/0/steps/2/inputs/{n}")


@pytest.mark.parametrize(
    ("other", "words"),
    [({"from": "2025-03-01", "to": "2025-03-31"}, "other days"), ({"to": "2026-03-30"}, "other days"),
     ({"from": None}, "other days"), ({"future": "exclude"}, '"future"'), ({"every": "month"}, '"every"')],
)  # fmt: skip
def test_steps_asked_for_otherwise_are_refused(books: Rig, other: dict[str, Any], words: str) -> None:
    spec = {key: one for key, one in {**INCOME["ledger"], **other}.items() if one is not None}
    got = books.card({**INCOME, "ledger": spec}, SAVINGS, ratio())
    assert (codes(got)[0], got["issues"][0]["path"]) == ("BAD_ARG", "/widgets/0/steps/2/inputs/1")
    assert words in said(got["issues"][0])


def test_what_is_written_and_what_is_meant_are_the_same_days(books: Rig) -> None:
    """`to` left out is today, and `future` left out is `include`: by what the step asks, not how it is written."""
    now = {key: one for key, one in INCOME["ledger"].items() if key != "to"}
    until = {**SAVINGS["ledger"], "to": "2026-04-01", "future": "include"}
    got = books.card({**INCOME, "ledger": now}, {**SAVINGS, "ledger": until}, ratio())
    assert rows(got) == RATES


def test_a_series_has_the_rate_of_each_period(books: Rig) -> None:
    income, savings = ({**one, "ledger": {**one["ledger"], "every": "week"}} for one in (INCOME, SAVINGS))
    got = books.card(income, savings, ratio())
    found = [row for row in table(got, "period", "currency", "flow", "rate", "note") if row[1] == "INR"]
    # the 7th of March is a Saturday, the 8th a Sunday: both of week 10
    assert found[1] == ("2026-W10", "INR", "21000.00", "84.0", None)
    assert {row[3:] for row in (found[0], *found[2:])} == {(None, "DIVISOR_ZERO")}
    months = {**savings, "ledger": {**savings["ledger"], "every": "month"}}
    mixed = books.card(income, months, ratio())  # must not pass: no income in 2026-03
    assert '"every"' in said(mixed["issues"][0])


def test_a_quarter_with_no_first_day_has_its_income(tmp_path: Path) -> None:
    """Spent from the 5th of January and earned from the 10th of February: both are the first quarter."""
    txns = (
        txn("2026-01-05", ("Expenses:Food", "100.00", "USD"), (BANK, "-100.00", "USD")),
        txn("2026-02-10", ("Income:Salary", "-1000.00", "USD"), (BANK, "1000.00", "USD")),
    )
    income, savings = (
        {**one, "ledger": {**{k: v for k, v in one["ledger"].items() if k != "from"}, "every": "quarter"}}
        for one in (INCOME, SAVINGS)
    )
    books = rig(tmp_path, Book(txns, closed={}), datetime(2026, 4, 1, 12, tzinfo=UTC))
    got = books.card(income, savings, ratio())
    assert table(got, "period", "period_from", "rate", "note") == [("2026-Q1", "2026-01-05", "90.0", None)]


def test_each_category_as_a_share_of_the_income(books: Rig) -> None:
    spent = step("spent", measure="flow", by=["account"], accounts={"kind": ["Expenses"]}, **DATES)
    got = books.card(INCOME, spent, ratio("spent", "income"))
    assert [row for row in table(got, "account", "currency", "rate", "note") if row[1] in ("USD", "INR")] == [
        ("Expenses:Electronics", "USD", "-0.8", None),
        ("Expenses:Food", "USD", "10.2", None),
        ("Expenses:Rent", "USD", "37.6", None),
        ("Expenses:Repairs", "INR", "16.0", None),
    ]


def test_a_step_that_leaves_closed_accounts_out_is_refused(tmp_path: Path) -> None:
    """Whether any is closed or not. Must not pass: an income of which a closed account's part is not shown."""
    for n, closed in enumerate(({"Income:Gains": "2026-03-20"}, {})):
        (tmp_path / str(n)).mkdir()
        books = rig(tmp_path / str(n), Book(MARCH.txns, closed=closed), datetime(2026, 4, 1, tzinfo=UTC))
        accounts = {**INCOME["ledger"]["accounts"], "include_closed": False}
        bad = {**INCOME, "ledger": {**INCOME["ledger"], "accounts": accounts}}
        for place, inputs in enumerate((("income", "savings"), ("savings", "income"))):
            got = books.card(bad, SAVINGS, ratio(*inputs))
            assert got["issues"][0]["path"] == f"/widgets/0/steps/2/inputs/{place}"
            assert '"include_closed"' in said(got["issues"][0])


def test_a_posting_without_an_amount_is_in_no_flow(tmp_path: Path) -> None:
    """A flow's cell is a sum of the amounts there are, or zero, never empty: the mirror's read skips a posting with
    none. Must not pass: an empty cell."""

    def build(path: Path) -> None:
        MARCH.build(path)
        with closing(sqlite3.connect(path)) as con, con:
            con.execute("UPDATE m_postings SET amount = NULL WHERE account = 'Income:Salary' AND currency = 'USD'")

    books = Rig(tmp_path, datetime(2026, 4, 1, 12, tzinfo=UTC), build=build)
    assert table(books.card(INCOME), "currency", "flow")[0] == ("USD", "312.50")
    for more in ({}, {"every": "week"}, {"by": ["account", "payee", "tag", "meta.city"]}):
        got = books.card(step("s", measure="flow", zeros="keep", **DATES, **more))
        assert got["frame"]["rows"]
        assert all(isinstance(row[-1], str) for row in got["frame"]["rows"])


BLANKS = """option "operating_currency" "USD"
2020-01-01 open Assets:Bank
2020-01-01 open Income:A
2020-01-01 open Income:B
2026-03-02 * "filled in"
  Income:A  -10 USD
  Assets:Bank
2026-03-03 * "a currency and no number: filled in"
  Income:A  USD
  Assets:Bank  7 USD
2026-03-04 * "a blank with nothing left for it: no posting"
  Income:A  -3 USD
  Assets:Bank  3 USD
  Income:B
2026-03-05 * "two blanks: an error, and no entry"
  Income:A
  Income:B
  Assets:Bank  5 USD
"""


@pytest.mark.needs_process_control
def test_beancount_leaves_no_posting_without_an_amount(tmp_path: Path) -> None:
    """Why the read above skips nothing that a written ledger has: booking fills a blank in, or drops the posting, or
    the whole entry with an error. Bean-query's sum of Income:A is -20 USD, and it has none of Income:B."""
    income = step("income", measure="flow", by=["account"], accounts={"kind": ["Income"]}, zeros="keep", **DATES)
    with running(opened(tmp_path, {"main.beancount": BLANKS}), tmp_path) as user:
        every = "SELECT account, amount FROM r_postings WHERE amount IS NULL"
        cards = [card("flow", income), card("none", sql("s", every))]
        shown, none = call(user, "dashboards.run", {"document": board(*cards)}).data.widgets
        assert call(user, "ledger.errors", {}).data.total == 1
    assert [tuple(row) for row in shown.frame.rows] == [("Income:A", "A", ["A"], "USD", "-20")]
    assert (none.status, none.frame.rows) == ("empty", [])


def test_neither_input_is_a_pivot(books: Rig) -> None:
    by = step("by", measure="flow", by=["account"], every="month", accounts={"kind": ["Income"]}, **DATES)
    made = fn("p", "pivot", "by", rowField="account", columnField="period", valueField="flow")
    for n, inputs in enumerate((("p", "income"), ("income", "p"))):
        got = books.card(INCOME, by, made, ratio(*inputs))
        assert (codes(got), got["issues"][0]["path"]) == (["BAD_ARG"], f"/widgets/0/steps/3/inputs/{n}")
        assert '"p" gives a pivot' in said(got["issues"][0])


@pytest.mark.parametrize(
    ("args", "place"),
    [
        ({"on": ["currency"]}, "/args/on"),
        ({"as": "share"}, "/args/as"),
        ({"places": -1}, "/args/places"),
        ({"places": 7}, "/args/places"),
        ({"places": 1.5}, "/args/places"),
        ({"divisor": "flow"}, "/args/divisor"),
        ({"places": None}, "/args/places"),
    ],
)
def test_what_the_checker_refuses(books: Rig, args: dict[str, Any], place: str) -> None:
    got = books.card(INCOME, SAVINGS, ratio(**args))
    assert got["status"] == "error"
    assert {one["path"].split("/steps/2")[1] for one in got["issues"]} == {place}
    assert "BAD_ARG" not in codes(got)  # the checker says it, before anything runs


def test_it_reads_two_steps(books: Rig) -> None:
    got = books.card(INCOME, {**ratio("income")})
    assert (got["status"], got["issues"][0]["path"]) == ("error", "/widgets/0/steps/1/inputs")


def test_its_rows_take_the_runs_memory(books: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    """The two steps fit and the rates do not: an error of the card, never a part of the rows."""
    doc = board(card("rate", INCOME, SAVINGS, ratio()))
    seen: set[str] = set()
    for size in range(200, 9000, 200):
        monkeypatch.setattr("app.recipes.run_operation.RunLimits", lambda size=size: RunLimits(frames_bytes=size))
        (got,) = books.run(doc)["widgets"]
        seen.add(got["status"])
        cut = "ROWS_CAPPED" in codes(got)
        assert got["status"] == "error" or rows(got) == RATES[: len(rows(got))]
        assert got["status"] == "error" or cut == (len(rows(got)) < len(RATES))
    assert seen == {"ok", "error"}


def test_every_cell_of_its_rows_is_counted(books: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    """To the byte: the rows of the three steps fit, and with one byte less they do not."""
    income = [("CHF", "-50.00"), ("EUR", "80.00"), ("INR", "25000.00"), ("USD", "5312.50")]
    rated = [(*row[:2], None if row[2] is None else Decimal(row[2]), row[3]) for row in RATES]
    frames: list[tuple[Any, ...]] = [*income, *(row[:2] for row in RATES), *rated]
    need = sum(SLOT + sys.getsizeof(row) + sum(map(sys.getsizeof, row)) for row in frames)
    for size, whole in ((need, True), (need - 1, False)):
        monkeypatch.setattr("app.recipes.run_operation.RunLimits", lambda size=size: RunLimits(frames_bytes=size))
        got = books.card(INCOME, SAVINGS, ratio())
        assert (got["status"] == "ok" and rows(got) == RATES) is whole


@pytest.mark.needs_process_control
def test_every_year_of_the_demo_household_is_savings_over_income(tmp_path: Path) -> None:
    """Each rate times the income beside it is the savings, to half a unit of the last place: no second division."""
    demo = generate(anchor_from_iso("2026-06-15"), Size.DEMO, default_fragments())
    cards: list[dict[str, Any]] = []
    for year in range(2015, 2028):
        dates = {"from": f"{year}-01-01", "to": f"{year}-12-31"}
        income, savings = ({**one, "ledger": {**one["ledger"], **dates}} for one in (INCOME, SAVINGS))
        cards += [card(f"i{year}", income), card(f"s{year}", savings), card(f"r{year}", income, savings, ratio())]
    with running(opened(tmp_path, dict(demo.files)), tmp_path) as user:
        widgets = call(user, "dashboards.run", {"document": board(*cards)}).data.widgets
    found = 0
    for income, savings, rate in zip(*(widgets[n::3] for n in range(3)), strict=True):
        earned = {row[0]: Decimal(row[1]) for row in income.frame.rows}
        assert [row[:2] for row in rate.frame.rows] == [row[:2] for row in savings.frame.rows]
        for code, saved, percent, note in rate.frame.rows:
            whole = earned.get(code, Decimal(0))
            if whole <= 0:
                assert (percent, note) == (None, "DIVISOR_NEGATIVE" if whole < 0 else "DIVISOR_ZERO")
                continue
            off = abs(Fraction(percent) * Fraction(whole) - 100 * Fraction(saved))
            assert (note, off * 20 <= Fraction(whole)) == (None, True)
            found += 1
    assert found > 3
