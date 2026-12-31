"""What `dashboards.run` answers (B-core B.3 stage 5, B.5, B.7; S2512's Brief, Part 3; S2514), over HTTP on a synthetic
mirror. The runner, the gate's child process and the store are the product's."""

# ruff: noqa: S608 (the statements are fixed texts, joined here)

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, override

import pytest

from app.mirror.run_apart import RunSql
from app.mirror.schema_only import Passed
from app.recipes.core.plan import NOT_BUILT
from tests.mirror.apart_support import MANY_VALUES, TOO_MANY_VALUES
from tests.recipes.run_support import CHART, Rig, board, card, codes, fn, said, sql

pytestmark = [
    pytest.mark.cap("CAP-DASH-RUN"),
    pytest.mark.cap("CAP-ENGINE-SQLITE"),
    pytest.mark.op("dashboards.run"),
]

FOOD = "SELECT currency, amount FROM r_postings WHERE account = 'Expenses:Food' ORDER BY currency"


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


# -- frames ------------------------------------------------------------------------------------------------------------


def test_a_card_gives_its_frame(rig: Rig) -> None:
    got = rig.card(sql("main", FOOD, columns={"amount": "money:currency"}))
    assert (got["status"], got["issues"]) == ("ok", [])
    assert got["frame"] == {
        "shape": "rows",
        "columns": [
            {"name": "currency", "type": "text", "currency_column": None, "day_column": None, "additive": False},
            {"name": "amount", "type": "money", "currency_column": "currency", "day_column": None, "additive": True},
        ],
        "pivot": None,
        "rows": [["INR", "10.50"], ["USD", "4.25"]],
        "truncated": False,
    }


@pytest.mark.inv("INV-06")
def test_money_summed_as_real_is_a_located_error_never_a_figure(rig: Rig) -> None:
    text = "SELECT currency, SUM(CAST(amount AS REAL)) AS amount FROM r_postings GROUP BY currency"
    got = rig.card(sql("main", text, columns={"amount": "money:currency"}))
    assert (got["status"], got["frame"], codes(got)) == ("error", None, ["SHAPE"])
    assert got["issues"][0]["path"] == "/widgets/0/steps/0/columns/amount"
    untyped = rig.card(sql("main", text))  # a number, never money (B.1 "Untyped frames")
    assert untyped["frame"]["columns"][1]["type"] == "number"
    assert untyped["frame"]["rows"][0] == ["INR", "-1889.5"]


def test_empty_is_a_step_that_ran_and_gave_no_row(rig: Rig) -> None:
    got = rig.card(sql("main", FOOD + " LIMIT 0"))
    assert (got["status"], got["issues"], got["frame"]["rows"]) == ("empty", [], [])


def test_steps_run_after_their_inputs_and_a_yes_no_column_compares(rig: Rig) -> None:
    text = "SELECT account, amount LIKE '-%' AS income FROM r_postings WHERE year = 2026 ORDER BY posting_id"
    steps = (fn("top", "limit", "kept", count=1), fn("kept", "where", "all", field="income", equals=True))
    made = card("card", *steps, sql("all", text, columns={"income": "bool"}), output="top")
    (got,) = rig.run(board(made))["widgets"]
    assert (got["status"], got["frame"]["rows"]) == ("ok", [["Income:Salary", True]])


# -- the gate ----------------------------------------------------------------------------------------------------------


@pytest.mark.inv("INV-09")
@pytest.mark.parametrize(
    "text",
    [
        "EXPLAIN SELECT 1",
        "\ufeffSELECT 1",
        ";SELECT 1",
        "SELECT 1; SELECT 2",
        "PRAGMA table_list",
        "ATTACH 'x' AS y",
        "SELECT account FROM postings WHERE year = 1 UNION ALL SELECT count(*) FROM dbstat",
        "SELECT nope FROM postings",
        "SELECT ?",
    ],
)
def test_the_run_refuses_what_the_checker_refuses_in_the_same_words(rig: Rig, text: str) -> None:
    doc = board(card("bad", sql("a", text)), card("good", sql("b", "SELECT 1 AS x")))
    bad, good = rig.run(doc)["widgets"]
    r = rig.post("dashboards.validate", {"document": doc})
    checked = [one for one in r.json()["data"]["issues"] if one["severity"] == "error"]
    assert (bad["status"], bad["frame"], bad["issues"]) == ("error", None, checked)
    assert (good["status"], good["frame"]["rows"]) == ("ok", [["1"]])


CHAIN = "WITH a0 AS (SELECT 1 x)" + "".join(f", a{i} AS (SELECT a.x FROM a{i - 1} a, a{i - 1} b)" for i in range(1, 30))
OVER_STEP = "WITH c0(x) AS (SELECT (SELECT x FROM steps.s))" + "".join(
    f", c{i}(x) AS (SELECT (SELECT x FROM c{i - 1}) + (SELECT x FROM c{i - 1}))" for i in range(1, 30)
)


@pytest.mark.inv("INV-09")
def test_only_a_passed_statement_runs_and_none_in_this_process(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    """BL-2511 and the brief's spy: every text SQLite is given here, and every statement a run asks its process for."""
    prepared: list[str] = []
    real = sqlite3.connect

    class Spy(sqlite3.Connection):
        @override
        def execute(self, text: str, parameters: Any = (), /) -> sqlite3.Cursor:
            prepared.append(text)
            return super().execute(text, parameters)

    def connect(database: Any, *args: Any, **kwargs: Any) -> sqlite3.Connection:
        return real(database, *args, factory=Spy, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", connect)
    ran: list[str] = []
    query = RunSql.query

    def spy(self: RunSql, passed: Passed, *args: Any, **kwargs: Any) -> Any:
        ran.append(passed.sql)
        return query(self, passed, *args, **kwargs)

    monkeypatch.setattr(RunSql, "query", spy)
    hostile = [
        "SELECT 'refused' FROM dbstat",
        "SELECT 'mistake' FROM nowhere",
        f"{CHAIN} SELECT 'costly' FROM a29",
        "EXPLAIN SELECT 'explain'",
    ]
    cards = [card(f"c{i}", sql(f"q{i}", text)) for i, text in enumerate(hostile)]
    over = card("over", sql("s", "SELECT 1 AS x"), sql("o", f"{OVER_STEP} SELECT x FROM c29", inputs=["s"]))
    good = "SELECT 'good' AS x"
    got = rig.run(board(*cards, over, card("good", sql("g", good))))["widgets"]
    assert [one["status"] for one in got] == ["error"] * 5 + ["ok"]
    assert ran == [good]  # not even the step the refused one reads: no card needs it
    assert prepared  # the app's own reads
    ours = ("'good'", "'refused'", "'mistake'", "'costly'", "'explain'", "c29")
    assert not [text for text in prepared for one in ours if one in text]


def test_the_check_and_the_run_say_the_same_of_printfs_values(rig: Rig) -> None:
    doc = board(*(card(f"c{i}", sql(f"s{i}", text)) for i, text in enumerate(MANY_VALUES)))
    ran = rig.run(doc)["widgets"]
    r = rig.post("dashboards.validate", {"document": doc})
    checked = [one for one in r.json()["data"]["issues"] if one["severity"] == "error"]
    assert [one["issues"] for one in ran] == [[one] for one in checked]
    assert {said(one) for one in checked} == {f"This SQL has a mistake: {TOO_MANY_VALUES}."}


def test_sql_over_a_step_and_a_costly_statement_say_why(rig: Rig) -> None:
    over = rig.card(sql("s", "SELECT 1 AS x"), sql("o", f"{OVER_STEP} SELECT x FROM c29", inputs=["s"]))
    assert codes(over) == ["SQL_REFUSED"]
    assert "reads another step" in said(over["issues"][0])
    assert over["issues"][0]["path"] == "/widgets/0/steps/1/sql"
    costly = rig.card(sql("main", f"{CHAIN} SELECT x FROM a29"))
    assert codes(costly) == ["SQL_REFUSED"]
    assert "more time or memory" in said(costly["issues"][0])


def test_a_run_asks_for_a_passed_statement_only() -> None:
    """By type (pyright reads the annotation) and by place: the slice runs SQL by `RunSql.query` alone."""
    from app.recipes.usecases import run

    assert RunSql.query.__annotations__["passed"] in (Passed, "Passed")
    texts = {p.name: p.read_text("utf-8") for p in Path(run.__file__).parents[1].rglob("*.py")}
    assert not [name for name, text in texts.items() if "run_user_sql" in text]
    assert [name for name, text in texts.items() if "RunSql(" in text] == ["run.py"]


# -- what waits for other slices ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", [name for section, name in NOT_BUILT if section == "functions"])
def test_a_function_not_built_is_an_error_never_empty(rig: Rig, name: str) -> None:
    from app.recipes.catalog.registry import catalog

    entry = catalog().entry("functions", name)
    assert entry is not None
    example = dict(entry.example)
    inputs = [f"q{i}" for i in range(len(entry.inputs))]
    step = {**example, "id": "f", **({"inputs": inputs} if inputs else {})}
    params = [{"name": "y", "type": "number", "default": 2026}, {"name": "total", "type": "select", "default": "x"}]
    more = {"params": params, "period": {"year": "y"}}
    one = card("c", *(sql(i, "SELECT 1 AS x") for i in inputs), step)
    (got,) = rig.run(board(one, **more))["widgets"]
    assert (got["status"], got["frame"]) == ("error", None)
    assert "NOT_BUILT_YET" in codes(got)


def test_a_step_kind_not_built_is_an_error_never_empty(rig: Rig) -> None:
    got = rig.card({"id": "b", "kind": "bql", "bql": "SELECT 1"})
    assert (got["status"], got["frame"], codes(got)) == ("error", None, ["NOT_BUILT_YET"])


# -- cut frames --------------------------------------------------------------------------------------------------------

MANY = "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n WHERE x < 10001) SELECT x FROM n"


def test_a_cut_frame_is_shown_and_says_so_and_nothing_is_worked_out_from_it(rig: Rig) -> None:
    doc = board(
        card("shown", output="many"),
        card("first", fn("f", "firstRow", "many")),
        steps=[sql("many", MANY)],
    )
    shown, first = rig.run(doc)["widgets"]
    assert (shown["status"], codes(shown), len(shown["frame"]["rows"])) == ("ok", ["ROWS_CAPPED"], 10_000)
    assert (shown["frame"]["truncated"], shown["issues"][0]["severity"]) == (True, "warning")
    assert (first["status"], first["frame"], codes(first)) == ("error", None, ["BAD_ARG"])


def test_ten_thousand_rows_are_not_cut(rig: Rig) -> None:
    got = rig.card(sql("many", MANY.replace("10001", "10000")), fn("f", "firstRow", "many"))
    assert (got["status"], got["frame"]["rows"], got["frame"]["shape"]) == ("ok", [["1"]], "row")


# -- one card never stops another --------------------------------------------------------------------------------------


def test_a_broken_shared_step_stops_the_cards_that_read_it(rig: Rig) -> None:
    doc = board(
        card("a", output="bad"),
        card("b", fn("f", "firstRow", "bad")),
        card("c", output="fine"),
        card("d", sql("x", "SELECT json('{') AS x")),  # it fails only when it runs
        steps=[sql("bad", "SELECT 'x' AS n", columns={"n": "number"}), sql("fine", "SELECT 1 AS x")],
    )
    a, b, c, d = rig.run(doc)["widgets"]
    assert [one["status"] for one in (a, b, c, d)] == ["error", "error", "ok", "error"]
    assert codes(a) == codes(b) == ["SHAPE"]
    assert a["issues"][0]["path"] == "/steps/0/columns/n"
    assert codes(d) == ["SQL_ERROR"]


def test_a_mistake_in_a_card_or_a_parameter_stops_what_reads_it(rig: Rig) -> None:
    doc = board(
        {**card("wrong", sql("w", "SELECT 1 AS x")), "area": "nowhere"},
        card("reads", sql("r", "SELECT :p AS x")),
        card("other", sql("o", "SELECT 1 AS x")),
        params=[{"name": "p", "type": "select", "optionsFrom": "nothing"}],
    )
    got = rig.run(doc)
    assert [one["status"] for one in got["widgets"]] == ["error", "error", "ok"]
    assert codes(got["widgets"][1]) == ["UNKNOWN_NAME"]
    assert [one["code"] for one in got["issues"]] == ["UNKNOWN_NAME"]


# -- parameters --------------------------------------------------------------------------------------------------------

YEAR = {"name": "year", "label": "Year", "type": "select", "default": {"$gen": "currentYear"}, "optionsFrom": "years"}


def test_the_values_of_a_run(rig: Rig) -> None:
    doc = board(card("c", sql("m", "SELECT :year AS y, typeof(:year) AS t")), params=[YEAR])
    got = rig.run(doc)
    (year,) = got["params"]
    assert (year["value"], year["generated"]) == (2026, {"gen": "currentYear", "label": "Current year"})
    assert [o["value"] for o in got["option_lists"][year["options"]]["options"]] == [2026, 2025]
    assert got["widgets"][0]["frame"]["rows"] == [["2026", "integer"]]
    chosen = rig.run(doc, params={"year": "2025"})
    assert chosen["widgets"][0]["frame"]["rows"] == [["2025", "integer"]]
    assert (chosen["params"][0]["generated"], chosen["params"][0]["rejected"]) == (None, False)
    outside = rig.run(doc, params={"year": 1999})
    assert (outside["params"][0]["value"], outside["params"][0]["rejected"]) == (2026, True)
    assert got["today"] == "2026-12-29"
    assert {one["kind"]: one["accounts"] for one in got["kinds"]} == {
        "Assets": [],
        "Liabilities": [],
        "Equity": [],
        "Income": ["Income"],
        "Expenses": ["Expenses"],
    }


def test_a_parameter_with_no_value_asks_on_the_cards_that_read_it(rig: Rig) -> None:
    param = {"name": "account", "label": "Account", "type": "select", "optionsFrom": "accounts"}
    doc = board(
        card("asks", sql("a", "SELECT :account AS x")),
        card("title", sql("t", "SELECT 1 AS x"), title="{{params.account}}"),
        card("other", sql("o", "SELECT 1 AS x")),
        params=[param],
    )
    got = rig.run(doc)["widgets"]
    assert [one["status"] for one in got] == ["error", "error", "ok"]
    assert said(got[0]["issues"][0]) == 'Choose a value for "Account" to see this chart.'


def test_a_cards_own_value_is_its_own(rig: Rig) -> None:
    own = {"name": "year", "type": "number", "inherits": True}
    cards = [card(w, sql(f"s{w}", "SELECT :year AS y"), params=[own]) for w in ("a", "b")]
    got = rig.run(board(*cards, params=[YEAR]), widget_params={"b": {"year": 2024}})["widgets"]
    assert [one["frame"]["rows"] for one in got] == [[["2026"]], [["2024"]]]
    assert got[1]["params"][0]["value"] == 2024


def test_a_fraction_is_never_bound_and_an_argument_is_read_after_substitution(rig: Rig) -> None:
    params = [{"name": "n", "type": "number", "default": 1.5}, {"name": "o", "type": "select", "default": "up"}]
    doc = board(
        card("bound", sql("b", "SELECT :n AS x")),
        card("arg", sql("a", "SELECT 1 AS x"), fn("s", "sortBy", "a", field="x", order="{{params.o}}")),
        params=params,
    )
    bound, arg = rig.run(doc)["widgets"]
    assert codes(bound) == ["BAD_ARG"]
    assert (codes(arg), arg["issues"][0]["path"]) == (["BAD_VALUE"], "/widgets/1/steps/1/args/order")


def test_today_is_the_civil_date_of_one_reading(tmp_path: Path) -> None:
    """The suite runs in Los Angeles' time (`tests/conftest.py`): 21:30 on 31 March there."""
    rig = Rig(tmp_path, now=datetime(2026, 4, 1, 4, 30, tzinfo=UTC))
    assert rig.run(board(card("c", sql("a", "SELECT 1 AS x"))))["today"] == "2026-03-31"


def test_a_cards_own_period_and_one_that_makes_no_dates(rig: Rig) -> None:
    params = [{"name": n, "type": "number", "default": v} for n, v in (("y", 2026), ("m", 2), ("z", 2024))]
    text = "SELECT :period_from AS a, :period_to AS b"
    doc = board(
        card("dash", sql("s", text), helpText="{{period.to}}"),
        card("own", sql("s", text), period={"year": "z", "month": "m"}, helpText="{{period.to}}"),
        params=params,
        period={"year": "y", "month": "m"},
    )
    dash, own = rig.run(doc)["widgets"]
    assert (dash["frame"]["rows"], dash["help"]["template"]) == ([["2026-02-01", "2026-02-28"]], "2026-02-28")
    assert (own["frame"]["rows"], own["help"]["template"]) == ([["2024-02-01", "2024-02-29"]], "2024-02-29")
    for one in rig.run(doc, params={"m": 13})["widgets"]:
        assert codes(one) == ["BAD_ARG"]
        assert "make no dates" in said(one["issues"][0])
    none = board(card("c", sql("s", text)))
    assert set(codes(rig.run(none)["widgets"][0])) == {"UNKNOWN_REF"}  # no period is stated at all


# -- help --------------------------------------------------------------------------------------------------------------


def test_help_is_filled_but_for_what_the_window_writes(rig: Rig) -> None:
    text = "In {{params.year}} from {{period.from}}: {{lines.negated}}, {{params.year:monthShort}}"
    doc = board(card("c", sql("a", "SELECT 1 AS x"), helpText=text), params=[YEAR], period={"year": "year"})
    got = rig.run(doc)["widgets"][0]["help"]
    assert got == {
        "template": "In 2026 from 2026-01-01: {{lines.negated}}, {{params.year:monthShort}}",
        "lines_negated": None,
    }


def test_a_value_never_makes_a_token_in_help(rig: Rig) -> None:
    params = [{"name": n, "type": "select", "default": "x"} for n in ("a", "b")]
    text = "{{params.a}}{{params.b}}"
    doc = board(card("c", sql("s", "SELECT 1 AS x"), helpText=text), params=params)
    got = rig.run(doc, params={"a": "{", "b": "{lines.negated}}"})["widgets"][0]["help"]
    assert got == {"template": text, "lines_negated": None}


# -- stage 5: what a card draws ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("viz", "path"),
    [
        ({"type": "table", "columns": [{"key": "nope", "label": "N"}]}, "/columns/0/key"),
        (
            {"type": "table", "columns": [{"key": "n", "label": "N", "currencyField": "nope"}]},
            "/columns/0/currencyField",
        ),
        ({"type": "kpi", "valueField": "nope"}, "/valueField"),
        ({"type": "kpi"}, ""),  # two number columns and none named
        ({"type": "tree-table", "pathField": "nope", "columns": []}, "/pathField"),
        ({"type": "pivot"}, ""),
        ({"type": "budget-progress", "budgetField": "nope"}, "/budgetField"),
    ],
)
def test_a_card_that_cannot_draw_its_frame_says_which_setting(rig: Rig, viz: dict[str, Any], path: str) -> None:
    steps = [sql("a", "SELECT 1 AS n, 2 AS m")]
    (got,) = rig.run(board(card("c", *steps, visualization=viz)))["widgets"]
    assert (got["status"], got["frame"], codes(got)) == ("error", None, ["SHAPE"])
    assert got["issues"][0]["path"] == "/widgets/0/visualization" + path


@pytest.mark.parametrize(
    ("text", "viz"),
    [
        ("SELECT 1 AS n", {"type": "kpi"}),
        ("SELECT 'a' AS t, '5' AS n, 'INR' AS c, 3 AS k", {"type": "kpi"}),  # the one money column
        ("SELECT 'a' AS n", {"type": "kpi", "valueField": "n"}),
        ("SELECT NULL AS n", {"type": "kpi"}),  # nothing says what it holds
        ("SELECT 1 AS n, 2 AS m", {"type": "kpi", "valueField": "m"}),
        ("SELECT 1 AS n, 2 AS m", CHART),
    ],
)
def test_a_card_that_can_draw_its_frame_does(rig: Rig, text: str, viz: dict[str, Any]) -> None:
    columns = {"columns": {"n": "money:c"}} if "'INR'" in text else {}
    (got,) = rig.run(board(card("c", sql("a", text, **columns), visualization=viz)))["widgets"]
    assert (got["status"], got["issues"]) == ("ok", [])


def test_a_figure_with_two_amounts_is_the_authors_to_choose(rig: Rig) -> None:
    step = sql("a", "SELECT '1' AS n, '2' AS m, 'INR' AS c", columns={"n": "money:c", "m": "money:c"})
    (got,) = rig.run(board(card("c", step, visualization={"type": "kpi"})))["widgets"]
    assert (got["status"], codes(got)) == ("error", ["SHAPE"])


def test_a_column_of_no_type_unlocks_no_choice(rig: Rig) -> None:
    """F2: the window would have to guess between two numbers."""
    for text in ("SELECT 1 AS n, 2 AS m, NULL AS note", "SELECT 1 AS n, 2 AS m, NULL AS note WHERE 1"):
        (got,) = rig.run(board(card("c", sql("a", text), visualization={"type": "kpi"})))["widgets"]
        assert (got["status"], codes(got)) == ("error", ["SHAPE"])


def test_a_shared_step_the_checker_has_an_error_on_never_runs(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    def never(self: RunSql, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError

    monkeypatch.setattr(RunSql, "query", never)
    shared = [sql("s", "SELECT 1 AS x", columns={"x": "cash"})]
    (got,) = rig.run(board(card("c", output="s"), steps=shared))["widgets"]
    assert (got["status"], codes(got)) == ("error", ["BAD_VALUE"])


def test_a_type_of_no_word_is_the_checkers(rig: Rig) -> None:
    doc = board(card("c", sql("a", "SELECT 1 AS x", columns={"x": "cash"})))
    issues = rig.post("dashboards.validate", {"document": doc}).json()["data"]["issues"]
    assert [(one["code"], one["path"]) for one in issues if one["severity"] == "error"] == [
        ("BAD_VALUE", "/widgets/0/steps/0/columns/x")
    ]
