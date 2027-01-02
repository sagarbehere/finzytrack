"""`ratio` in a run (S2537, BB0b): the recipe of B-boards B.3 on the March example of its Finance meaning, to the window
and to an AI app; one broken card beside good ones; and the demo household, each rate held to the two figures beside it
by multiplication. The example's sums are bean-query's over the same entries (`MARCH`; the journal has the queries)."""

from __future__ import annotations

import sys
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
ARGS: dict[str, Any] = {"on": ["currency"], "as": "percent", "places": 1}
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
    cut = sql("cut", "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n WHERE x < 10001)"
              " SELECT 'USD' AS currency, '1' AS flow FROM n", columns={"flow": "money:currency"})  # fmt: skip
    doc = board(
        card("good", INCOME, SAVINGS, ratio()),
        card("left-out", INCOME, some, SAVINGS, ratio("savings", "some")),
        card("cut-first", INCOME, cut, ratio("cut", "income")),
        card("cut-second", SAVINGS, cut, ratio("savings", "cut")),
        card("gone", INCOME, SAVINGS, ratio(on=["month"])),
        card("again", INCOME, SAVINGS, ratio()),
    )
    good, left_out, cut_first, cut_second, gone, again = books.run(doc)["widgets"]
    assert rows(good) == rows(again) == RATES
    places = [(codes(one), one["issues"][0]["path"], one["frame"]) for one in (left_out, cut_first, cut_second, gone)]
    assert places == [
        (["BAD_ARG"], "/widgets/1/steps/3/inputs/1", None),
        (["BAD_ARG"], "/widgets/2/steps/2/inputs/0", None),
        (["BAD_ARG"], "/widgets/3/steps/2/inputs/1", None),
        (["BAD_ARG"], "/widgets/4/steps/2/args/on/0", None),
    ]
    assert '"cut" gives more rows than are read' in said(cut_second["issues"][0])


def test_closed_accounts_left_out_are_not_no_income(tmp_path: Path) -> None:
    """Must not pass: "no income" of an account whose income its step did not show."""
    books = rig(tmp_path, Book(MARCH.txns, closed={"Income:Gains": "2026-03-20"}), datetime(2026, 4, 1, tzinfo=UTC))
    by = {"measure": "flow", "by": ["account"], "sign": "negated", **DATES}
    every = step("savings", **by, accounts={"kind": ["Income"]})
    open_ones = step("income", **by, accounts={"kind": ["Income"], "include_closed": False})
    got = books.card(every, open_ones, ratio(on=["account", "currency"]))
    assert (got["status"], got["issues"][0]["path"]) == ("error", "/widgets/0/steps/2/inputs/1")
    same = books.card(every, {**open_ones, "ledger": every["ledger"]}, ratio(on=["account", "currency"]))
    assert {row[2] for row in rows(same)} == {"100.0", None}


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
        ({"on": []}, "/args/on"),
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
    folder = tmp_path / "Books"
    for name, text in demo.files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8")
    (folder / ".finzytrack").mkdir(exist_ok=True)
    (folder / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}'
    )
    cards: list[dict[str, Any]] = []
    for year in range(2015, 2028):
        dates = {"from": f"{year}-01-01", "to": f"{year}-12-31"}
        income, savings = ({**one, "ledger": {**one["ledger"], **dates}} for one in (INCOME, SAVINGS))
        cards += [card(f"i{year}", income), card(f"s{year}", savings), card(f"r{year}", income, savings, ratio())]
    with running(folder, tmp_path) as user:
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
