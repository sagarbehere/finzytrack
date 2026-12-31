"""The run's plan (B-core B.7 "Plan", B.11 `param_deps`; S2512's Brief items 1 and 2; S2513, BC6a part 2).

Spec: "steps as a DAG over `inputs`; each widget's parameter dependencies, transitive through shared steps"; the
parameters a SQL text reads are the names SQLite asks for (`Passed.params`), never a reading of the text; a card with
a statement the gate did not pass has no known list (`null`).
"""

from __future__ import annotations

from typing import Any

import pytest

from app.measures.ledger import MEASURES
from app.recipes.catalog.ledger import LATER, Accounts, LedgerSpec
from app.recipes.catalog.registry import catalog
from app.recipes.core.functions import RUNS, apply
from app.recipes.core.params import SOURCES
from app.recipes.core.plan import NOT_BUILT, order
from app.recipes.usecases.check import check_text
from tests.recipes.support import month, text_of

pytestmark = pytest.mark.cap("CAP-DASH-PARAMS")

SHARED = "SELECT currency, account FROM postings WHERE currency = :currency"


def sql(sid: str, text: str, **more: Any) -> dict[str, Any]:
    return {"id": sid, "kind": "sql", "sql": text, **more}


def fn(sid: str, name: str, *inputs: str, **args: Any) -> dict[str, Any]:
    return {"id": sid, "kind": "fn", "fn": name, "inputs": list(inputs), **({"args": args} if args else {})}


def board(*steps: dict[str, Any], shared: list[dict[str, Any]] | None = None, **widget: Any) -> dict[str, Any]:
    """Month Summary with one plain card (no token, no period) of `steps`; the dashboard has year, month, currency."""
    doc = month()
    del doc["period"]
    doc["params"].append({"name": "currency", "type": "select", "optionsFrom": "currencies"})
    if shared is not None:
        doc["steps"] = shared
    table = {"type": "table", "columns": [{"key": "x", "label": "X"}]}
    doc["widgets"] = [
        {
            "id": "card",
            "title": "Card",
            "visualization": table,
            **widget,
        }
    ]
    if steps:
        doc["widgets"][0]["steps"] = list(steps)
    return doc


def deps(doc: dict[str, Any]) -> tuple[str, ...] | None:
    checked = check_text(text_of(doc))
    assert checked.param_deps is not None, checked.issues
    return checked.param_deps["card"]


def test_the_names_sqlite_asks_for_and_no_others() -> None:
    text = "SELECT ':month' AS x /* :currency */ FROM postings WHERE year = :year"
    assert deps(board(sql("main", text))) == ("year",)


def test_through_inputs_and_shared_steps() -> None:
    doc = board(fn("top", "limit", "base", count=3), shared=[sql("base", SHARED)])
    assert deps(doc) == ("currency",)
    assert deps(board(shared=[sql("base", SHARED)], output="base")) == ("currency",)


def test_a_token_in_an_argument_and_in_the_cards_own_texts() -> None:
    base = sql("base", "SELECT account FROM postings")
    assert deps(board(base, fn("w", "where", "base", field="account", equals="{{params.month}}"))) == ("month",)
    assert deps(board(base, title="{{params.year}}", helpText="{{ params.month:monthShort }}")) == ("month", "year")


def test_the_parameters_the_period_names() -> None:
    doc = board(sql("main", "SELECT 1 AS x WHERE '2026' > :period_from"))
    doc["period"] = {"year": "year", "month": "month"}
    assert deps(doc) == ("month", "year")
    doc = board(sql("main", "SELECT 1 AS x"), title="From {{period.from}}")
    doc["period"] = {"year": "year"}
    assert deps(doc) == ("year",)


def test_a_cards_own_period_is_its_own_and_a_shared_step_keeps_the_dashboards() -> None:
    dated = sql("base", "SELECT 1 AS x WHERE '2026' > :period_from")
    doc = board(dated, period={"year": "month"})
    doc["period"] = {"year": "year"}
    assert deps(doc) == ("month",)
    doc = board(shared=[dated], output="base", period={"year": "month"})
    doc["period"] = {"year": "year"}
    assert deps(doc) == ("year",)


def test_a_parameters_name_is_at_most_64_characters() -> None:
    """S2513 F2: `param_deps` repeats the names for each card. Must not pass: a 422 KB recipe answered in 40.9 MB."""

    def named(name: str) -> dict[str, Any]:
        base = sql("base", "SELECT account FROM postings")
        doc = board(shared=[base, fn("f", "where", "base", field="account", equals="{{params." + name + "}}")])
        doc["params"] = [{"name": name, "type": "number"}]
        doc["widgets"] = [{**doc["widgets"][0], "id": f"w{n}", "output": "f"} for n in range(200)]
        return doc

    checked = check_text(text_of(named("n" * 64)))
    assert checked.param_deps is not None
    assert set(checked.param_deps.values()) == {("n" * 64,)}
    checked = check_text(text_of(named("n" * 65)))
    assert [(i.code.value, i.path, i.args["rule"]) for i in checked.issues if i.severity == "error"] == [
        ("BAD_VALUE", "/params/0/name", "it holds at most 64 characters")
    ]
    assert checked.param_deps is not None  # S2524: the cards are there, and the long name is not repeated for each
    assert set(checked.param_deps.values()) == {()}


def test_a_card_with_sql_the_gate_did_not_pass_has_no_known_list() -> None:
    assert deps(board(sql("main", "PRAGMA x"))) is None
    over = sql("over", "SELECT * FROM steps.main WHERE :year", inputs=["main"])
    assert deps(board(sql("main", "SELECT 1 AS x"), over)) is None  # SQL over a step is never prepared here (BC16)
    assert deps(board(fn("top", "limit", "base"), shared=[sql("base", "PRAGMA x")])) is None
    assert deps(board({"id": "main", "kind": "bql", "bql": "SELECT account"})) is None


def test_a_step_the_output_does_not_read_is_not_counted() -> None:
    doc = board(sql("spare", SHARED), sql("main", "SELECT 1 AS x WHERE :year"))
    assert deps(doc) == ("year",)


def test_the_cards_own_parameter_hides_the_dashboards_unless_it_inherits() -> None:
    own = {"name": "currency", "type": "select", "optionsFrom": "currencies"}
    assert deps(board(sql("main", SHARED), params=[own])) == ()
    assert deps(board(sql("main", SHARED), params=[{**own, "inherits": True}])) == ("currency",)
    # a shared step runs once for the dashboard, with the dashboard's value whatever the card says
    assert deps(board(shared=[sql("base", SHARED)], output="base", params=[own])) == ("currency",)


def test_a_recipe_of_the_wrong_shape_has_no_lists() -> None:
    doc = month()
    doc["nope"] = 1
    assert check_text(text_of(doc)).param_deps is None


def test_the_order_puts_every_input_first_and_each_step_once() -> None:
    shared = [fn("b", "limit", "a"), sql("a", "SELECT 1 AS x")]
    doc = board(fn("two", "limit", "one"), fn("one", "limit", "b"), shared=shared, output="two")
    doc["widgets"].append({**doc["widgets"][0], "id": "second", "steps": [], "output": "b"})
    a, b = ("steps", 1), ("steps", 0)
    assert order(doc) == [a, b, ("widgets", 0, "steps", 1), ("widgets", 0, "steps", 0)]
    assert order(doc, frozenset({"second"})) == [a, b]


def test_a_circle_ends() -> None:
    doc = board(fn("one", "limit", "two"), fn("two", "limit", "one"))
    assert deps(doc) == ()


def test_not_built_is_the_catalog_minus_what_runs() -> None:
    """One list, from which each owning slice takes its name out (S2512 item 1)."""
    cat = catalog()
    names = {
        (section, entry.name)
        for section in ("step_kinds", "measures", "dimensions", "functions", "sources")
        for entry in cat.section(section)
        if entry.status != "dropped"
    }
    names |= {("ledger_keys", key) for key, one in LedgerSpec.model_fields.items() if one.description == LATER}
    assert not [key for key, one in Accounts.model_fields.items() if one.description == LATER]
    runs = {("step_kinds", name) for name in ("sql", "ledger", "fn")}
    runs |= {("measures", name) for name in MEASURES}
    runs |= {("dimensions", name) for name in ("account", "account_kind", "currency", "period", "payee", "tag", "meta")}
    runs |= {("functions", name) for name in RUNS} | {("sources", name) for name in SOURCES}
    assert set(NOT_BUILT) == names - runs
    assert callable(apply)
