"""The catalog: one registry per catalog, self-describing, with a version (B-core B.8; S2502, BC2).

Spec: B.8: "One registry per catalog in the backend: step kinds, `fn` functions, measures, dimensions, visualizations
(option schema and input grain), chart types, formats, generators, `optionsFrom` sources, link pages and their query
keys, theme tokens. An entry: `{name, since (format version), status: current | deprecated | dropped, replaced_by?,
removed_after?, summary (one line), description (plain text), args (JSON Schema, no extra properties), inputs ([{shape,
needs: {column: type}}]), output (shape and columns, or a rule from the args), reads_ledger, example, docs (anchor)}`.
Dropped items stay as entries, so the checker can name their replacement (owner Q3). The catalog has a version." The
measures and dimensions are the `ledger` step's, built with it (BC12a). The names below are v0.3's, read from its code
(inv 2.11-2.22; the legacy transforms catalog, `generators.ts`, `recipe.schema.json`), written out here, never read
from our code.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, get_args

import pytest

from app.recipes.catalog import version_gen
from app.recipes.catalog.registry import SECTIONS, Catalog, Entry, catalog
from app.recipes.format import v3, viz

pytestmark = [pytest.mark.cap("CAP-DASH-SCHEMA"), pytest.mark.cap("CAP-VIZ-REGISTRY")]

ROOT = Path(__file__).resolve().parents[3]

TRANSFORMS = {
    "firstRow",
    "firstValue",
    "sortBy",
    "limit",
    "pluck",
    "where",
    "pivot",
    "joinBudgetActual",
    "joinByPeriod",
    "joinBudgetActualByPeriod",
    "budgetSummary",
    "unbudgetedSpending",
    "appendTotal",
    "groupBy",
    "runningSum",
    "envelopeRollover",
    "envelopeBalances",
    "budgetTree",
}
"""v0.3's 19 transforms but `none` (M9: removed by the upgrader; dropped here)."""
OURS = {"ratio"}
"""The functions v0.3 did not have (B-core B.8 "Entries added for B-boards")."""
GENERATORS = {
    "currentYear",
    "currentMonth",
    "defaultCurrency",
    "yearRange",
    "monthOptions",
    "quarterOptions",
    "accountTypeOptions",
    "datePresets",
    "currencyOptions",
    "today",
    "startOfMonth",
    "endOfMonth",
    "startOfYear",
    "endOfYear",
}
SOURCES = {
    "currencies",
    "holdings",
    "commodities",
    "years",
    "accounts",
    "expenseAccounts",
    "incomeAccounts",
    "budgetTotals",
}
CHARTS = {
    "bar",
    "line",
    "pie",
    "area",
    "scatter",
    "treemap",
    "funnel",
    "gauge",
    "calendar",
    "sankey",
    "radar",
    "sunburst",
}
FORMATS = {
    "currency",
    "percent",
    "number",
    "units",
    "compact",
    "signedCurrency",
    "date",
    "dateShort",
    "accountName",
    "accountName2",
    "monthShort",
}
VIZ = {"kpi", "chart", "table", "tree-table", "pivot", "budget-progress"}


def names(cat: Catalog, section: str, status: str | None = None) -> set[str]:
    return {e.name for e in cat.section(section) if status is None or e.status == status}


def test_the_catalog_says_which_keys_of_a_ledger_spec_a_run_refuses() -> None:
    """S2522 V8: an AI app that reads the schema is told before it writes one."""
    entry = catalog().entry("step_kinds", "ledger")
    assert entry is not None
    assert entry.args is not None
    spec, accounts = entry.args["properties"], entry.args["$defs"]["Accounts"]["properties"]
    told = {key for part in (spec, accounts) for key, one in part.items() if "a run refuses it" in str(one)}
    assert told == {"convert", "tree"}


def test_the_sections_are_b8s() -> None:
    assert SECTIONS == (
        "step_kinds",
        "measures",
        "dimensions",
        "functions",
        "visualizations",
        "chart_types",
        "formats",
        "generators",
        "sources",
        "pages",
        "theme_tokens",
    )


def test_the_functions_are_v03s_transforms_with_none_and_the_compute_functions_kept_as_entries() -> None:
    cat = catalog()
    assert names(cat, "functions", "current") == TRANSFORMS | OURS
    assert names(cat, "functions", "deprecated") == {"budget_for_range"}
    assert names(cat, "functions", "dropped") == {"none", "cash_instruments", "portfolio_returns", "portfolio_series"}
    budget = cat.entry("functions", "budget_for_range")
    assert budget is not None
    assert budget.reads_ledger
    assert budget.replaced_by is not None
    assert "budget" in budget.replaced_by
    assert budget.removed_after == "0.4.x"  # B.2 M22: "removed after 0.4.x, ADR-0048"
    for name in TRANSFORMS | OURS:
        one = cat.entry("functions", name)
        assert one is not None
        assert not one.reads_ledger, name


@pytest.mark.parametrize(
    ("section", "expected"),
    [
        ("step_kinds", {"sql", "bql", "ledger", "fn"}),
        ("visualizations", VIZ),
        ("chart_types", CHARTS),
        ("formats", FORMATS),
        ("generators", GENERATORS),
        ("sources", SOURCES),
        ("pages", {"transactions", "accounts", "dashboard"}),
    ],
)
def test_each_section_holds_exactly_its_names(section: str, expected: set[str]) -> None:
    assert names(catalog(), section) == expected


def test_the_theme_tokens_are_b9s() -> None:
    tokens = names(catalog(), "theme_tokens")
    expected = {"brand", "brand.muted", "baseline", "categorical"}
    expected |= {f"valence.{v}" for v in ("good", "warn", "bad", "complete")}
    expected |= {f"series.{s}" for s in ("actual", "budget", "expense", "income", "savings")}
    expected |= {f"categorical.{n}" for n in range(12)}
    assert tokens == expected


def test_the_formats_enums_and_the_catalogs_names_are_one_list() -> None:
    """The format's closed values (`Literal`s, for the generated schema) and the catalog's entries never differ."""
    cat = catalog()
    assert set(get_args(viz.Format)) == names(cat, "formats")
    assert set(get_args(viz.ChartType)) == names(cat, "chart_types")
    assert set(get_args(viz.Page)) == names(cat, "pages")
    assert {get_args(m.model_fields["type"].annotation)[0] for m in viz.VISUALIZATIONS} == names(cat, "visualizations")
    assert set(get_args(v3.StepKind)) == names(cat, "step_kinds")


def test_every_entry_has_b8s_fields_and_a_docs_anchor_of_its_own() -> None:
    cat = catalog()
    anchors: set[str] = set()
    for section in SECTIONS:
        for one in cat.section(section):
            assert isinstance(one, Entry)
            assert one.since == 3
            assert one.status in ("current", "deprecated", "dropped")
            assert (one.replaced_by is not None) == (one.status != "current"), one.name
            assert one.summary
            assert "\n" not in one.summary
            assert one.description
            assert one.docs.startswith("/reference/dashboard-catalog/#")
            anchors.add(one.docs)
            if one.args is not None and (section, one.name) != ("pages", "dashboard"):
                # B.8's "no extra properties"; a dashboard link's other keys are its target's parameters (B.1)
                assert one.args.get("additionalProperties") is False, one.name
    assert len(anchors) == sum(len(cat.section(s)) for s in SECTIONS)


def test_a_functions_entry_says_its_inputs_and_output() -> None:
    cat = catalog()
    group = cat.entry("functions", "groupBy")
    assert group is not None
    assert len(group.inputs) == 1
    assert group.output
    assert group.args is not None
    assert set(group.args["properties"]) == {"key", "sum"}
    join = cat.entry("functions", "joinBudgetActual")
    assert join is not None
    assert len(join.inputs) == 2


BUDGETS = {"account": "text", "currency": "text", "budget": "money"}
ACTUALS = {"account": "text", "currency": "text", "actual": "money"}
PERIOD_BUDGETS = {"period": "text", "budget": "money"}
PERIOD_ACTUALS = {"period": "text", "actual": "money"}
V03_BUDGET_FUNCTIONS: dict[str, tuple[list[dict[str, str]], str]] = {
    # name: (the columns each input is read by, the output), written out from v0.3's
    # frontend/src/composables/useRecipeTransforms.ts (S2502 V4): each `b.<column>` of the budgets and `a.<column>` of
    # the actuals it reads, and each row it builds.
    "joinBudgetActual": (
        [BUDGETS, ACTUALS],
        "rows: account, currency, budget, actual, remaining, pctUsed, pace, direction; with totalAccount: account, "
        "currency, budget, actual, remaining, pctUsed, kind, overAllocated, noTotalBudget, note, noLink",
    ),
    "joinByPeriod": ([PERIOD_BUDGETS, PERIOD_ACTUALS], "rows: period, budget, actual, dateFrom, dateTo"),
    "joinBudgetActualByPeriod": (
        [{**BUDGETS, "period": "text"}, {**ACTUALS, "period": "text"}],
        "rows: account, currency, period, budget, actual, remaining, pctUsed",
    ),
    "budgetSummary": (
        [BUDGETS, ACTUALS],
        "row: account, currency, budget, actual, remaining, pctUsed, pctUsedPct, value, name",
    ),
    "unbudgetedSpending": (
        [{"account": "text", "currency": "text"}, ACTUALS],
        "rows: the actual rows (account, currency, actual) no budget covers",
    ),
    "envelopeRollover": (
        [PERIOD_BUDGETS, PERIOD_ACTUALS],
        "rows: period, currency, budget, actual, available, carryover, overspent, dateFrom, dateTo",
    ),
    "envelopeBalances": (
        [{**BUDGETS, "period": "text"}, {**ACTUALS, "period": "text"}],
        "rows: account, currency, budget, actual, remaining, pctUsed, direction",
    ),
    "budgetTree": ([{"account": "text", "budget": "money"}], "rows: account, value"),
}


@pytest.mark.parametrize("name", list(V03_BUDGET_FUNCTIONS))
def test_the_budget_functions_read_and_give_v03s_columns(name: str) -> None:
    """S2502 V4: the actuals are read by their `actual` column (v0.3's `a.actual`, its seeds' `AS actual`), never
    `amount`; each input's columns and the output are v0.3's."""
    entry = catalog().entry("functions", name)
    assert entry is not None
    needs, output = V03_BUDGET_FUNCTIONS[name]
    assert [dict(i.needs) for i in entry.inputs] == needs
    assert entry.output == output


def test_a_visualizations_entry_carries_its_option_schema_and_grain() -> None:
    kpi = catalog().entry("visualizations", "kpi")
    assert kpi is not None
    assert kpi.args is not None
    assert {"valueField", "links", "noteTexts", "clickLink"} <= set(kpi.args["properties"])
    assert kpi.inputs


def test_the_transactions_page_takes_the_transactions_urls_names_and_dashboard_needs_tab() -> None:
    cat = catalog()
    page = cat.entry("pages", "transactions")
    assert page is not None
    assert page.args is not None
    assert {"accountContains", "dateFrom", "dateTo", "account", "accountType", "currency"} <= set(
        page.args["properties"]
    )
    board = cat.entry("pages", "dashboard")
    assert board is not None
    assert board.args is not None
    assert board.args["required"] == ["tab"]


def test_the_version_follows_the_content() -> None:
    a = catalog()
    assert len(a.version) == 64
    assert a.version == catalog().version
    changed = Catalog({**a.sections, "formats": a.sections["formats"][1:]})
    assert changed.version != a.version


def test_the_generated_catalog_is_the_catalog() -> None:
    """`contracts/dashboard-catalog.json` (the docs page's source, BC22) is the registry written out
    (`scripts/check_generated.py` regenerates and compares it on every push)."""
    written: dict[str, Any] = json.loads((ROOT / "contracts/dashboard-catalog.json").read_text(encoding="utf-8"))
    cat = catalog()
    assert written["sha256"] == version_gen.sha256 == cat.version
    assert {s["name"] for s in written["sections"]} == set(SECTIONS)


def test_the_functions_that_compare_amounts_say_what_they_do_with_currencies() -> None:
    """S2535 (BR-28), S2536. Must not pass: `sortBy` said to mix currencies, or a function that takes the first rows
    without the word that they may be of one currency."""
    entries = {e.name: e.description for e in catalog().section("functions")}
    assert {name for name, words in entries.items() if "whatever their currency" in words} == {"where"}
    assert "each currency is sorted by itself" in entries["sortBy"]
    assert "default currencies first and then A to Z" in entries["pivot"]
    first = {name for name, words in entries.items() if "may all be of one currency" in words}
    assert first == {"firstRow", "firstValue", "limit", "appendTotal"}
