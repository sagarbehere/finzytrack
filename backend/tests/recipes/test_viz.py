"""The visualizations' own keys (B-core B.1 "Visualizations", "Links", "Colours"; B.3 stages 2 and 4; S2502, BC2).

Spec: B.1: "`kpi`, `chart`, `table`, `tree-table`, `pivot`, `budget-progress`, each with v2's keys (inv 2.11-2.16), now
strict, plus `emptyText` on `chart`"; the keys added for B-boards' seeds (B-boards B.8 items 6, 14, 18 (b), 22): kpi
`links`, `noteField`, `noteTexts`; chart `readoutLinks`, `labelsWhereTheyFit`, `seriesClickLinks` values `link | null |
{links: [{label, link}]}`; pivot `tree`, `pin`, `columnFormat`, `rowTotalLink`, `columnTotalLink`, and `emptyText` (the
Year Summary seed's, B-boards B.3; item 22 names it a token site; S2502 V3). Links: "`{page, query}` … or `{select:
{param: value}}`"; "a link's `account` may be `{"$kind": <canonical kind>}`" (only a link's `account`, S2502 V1). Each
refusal sits beside what must pass (EP-29); the near-miss rule is BC1's (M15), now reaching a visualization's keys.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.recipes.usecases.check import check_text
from tests.recipes.support import errors, found, month, text_of

pytestmark = [pytest.mark.cap("CAP-DASH-SCHEMA"), pytest.mark.cap("CAP-VIZ-REGISTRY")]

LINK = {"page": "transactions", "query": {"accountContains": "{{row.account}}"}}


def with_viz(viz: dict[str, Any], *, params: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    doc = month()
    doc["widgets"][0]["visualization"] = viz
    if params is not None:
        doc["widgets"][0]["params"] = params
    return doc


EVERY_KEY: dict[str, dict[str, Any]] = {
    "kpi": {
        "type": "kpi",
        "icon": "↑",
        "iconColor": "{{theme.valence.good}}",
        "valueField": "rate",
        "format": "percent",
        "showTrend": True,
        "trendField": "trend",
        "multiCurrency": True,
        "amountField": "amount",
        "currencyField": "currency",
        "colorBySign": False,
        "secondaryField": "ytd",
        "secondaryLabel": "YTD",
        "emptyText": "Nothing in {{period.from}}",
        "clickLink": LINK,
        "links": [{"label": "Income", "link": LINK}, {"label": "Pick", "link": {"select": {"year": "{{row.year}}"}}}],
        "noteField": "note",
        "noteTexts": {"DIVISOR_ZERO": "No income in {{row.currency}}"},
    },
    "chart": {
        "type": "chart",
        "chartType": "bar",
        "options": {"series": [{"type": "bar"}]},
        "clickLink": LINK,
        "seriesClickLinks": {"Income": LINK, "Total": None, "Both": {"links": [{"label": "Show", "link": LINK}]}},
        "seriesLabelFormat": "currency",
        "yAxisLabelFormat": "compact",
        "xAxisLabelFormat": "monthShort",
        "emptyText": "No spending",
        "readoutLinks": [{"label": "Open {{row.period_month_name}}", "link": LINK}],
        "labelsWhereTheyFit": True,
    },
    "table": {
        "type": "table",
        "columns": [
            {"key": "account", "label": "Account", "format": "accountName2", "align": "left", "link": LINK},
            {"key": "amount", "label": "Amount", "format": "currency", "currencyField": "currency"},
        ],
        "emptyText": "No rows",
    },
    "tree-table": {
        "type": "tree-table",
        "pathField": "account",
        "separator": ":",
        "skipLevels": 1,
        "groupBy": "currency",
        "label": "Account",
        "labelField": "display",
        "link": LINK,
        "expandDepth": 1,
        "foldSingleChildren": True,
        "share": {"column": "balance", "label": "Share", "base": "parent", "hidden": False, "description": "Of all"},
        "dimField": "stale",
        "columns": [
            {
                "key": "balance",
                "label": "Balance",
                "format": "currency",
                "align": "right",
                "currencyField": "currency",
                "aggregate": "sum",
                "hidden": False,
                "description": "At the end of the day",
                "leafOnly": False,
            }
        ],
        "emptyText": "No accounts",
    },
    "pivot": {
        "type": "pivot",
        "rowHeader": "Account",
        "format": "currency",
        "showRowTotals": True,
        "showColumnTotals": True,
        "colorByValue": False,
        "warnAt": 0.85,
        "colors": {"under": "#00aa00", "approaching": "{{theme.valence.warn}}", "exact": "blue", "over": "red"},
        "valueLink": LINK,
        "tree": {"expandDepth": 1},
        "pin": ["rowHeader", "rowTotal"],
        "columnFormat": "monthShort",
        "rowTotalLink": {"page": "transactions", "query": {"account": {"$kind": "Expenses"}}},
        "columnTotalLink": LINK,
        "emptyText": "No expenses in {{params.year}}.",
    },
    "budget-progress": {
        "type": "budget-progress",
        "accountField": "account",
        "budgetField": "budget",
        "actualField": "actual",
        "remainingField": "remaining",
        "pctUsedField": "pctUsed",
        "currencyField": "currency",
        "directionField": "direction",
        "accountFormat": "accountName",
        "warnAt": 0.9,
        "colors": {"over": "{{theme.valence.bad}}"},
        "link": {"select": {"year": "{{row.year}}"}},
        "emptyText": "No budgets",
    },
}


@pytest.mark.parametrize("kind", list(EVERY_KEY))
def test_every_key_of_each_visualization_is_read_with_no_issue(kind: str) -> None:
    assert errors(with_viz(EVERY_KEY[kind])) == []


@pytest.mark.parametrize(
    ("viz", "expected"),
    [
        pytest.param({"type": "kpi", "emptyTxt": "x"}, ("UNKNOWN_KEY", "/emptyTxt", "emptyText"), id="kpi near-miss"),
        pytest.param(
            {"type": "chart", "chartType": "bar", "emptyTxt": "x"},
            ("UNKNOWN_KEY", "/emptyTxt", "emptyText"),
            id="chart near-miss",
        ),
        pytest.param(
            {"type": "table", "columns": [{"key": "a", "label": "A", "algn": "left"}]},
            ("UNKNOWN_KEY", "/columns/0/algn", "align"),
            id="table column near-miss",
        ),
        pytest.param(
            {"type": "tree-table", "pathField": "a", "columns": [], "share": {"column": "a", "bse": "total"}},
            ("UNKNOWN_KEY", "/share/bse", "base"),
            id="share near-miss",
        ),
        pytest.param(
            {"type": "kpi", "clickLink": {"page": "transactions", "qurey": {}}},
            ("UNKNOWN_KEY", "/clickLink/qurey", "query"),
            id="link near-miss",
        ),
        pytest.param(
            {"type": "kpi", "links": [{"label": "x", "lnk": LINK}]},
            ("UNKNOWN_KEY", "/links/0/lnk", "link"),
            id="menu entry near-miss",
        ),
        pytest.param(
            {"type": "pivot", "tree": {"expandDepht": 1}},
            ("UNKNOWN_KEY", "/tree/expandDepht", "expandDepth"),
            id="pivot tree near-miss",
        ),
        pytest.param(
            {"type": "chart", "chartType": "bar", "seriesClickLinks": {"A": {"links": [{"labl": "x", "link": LINK}]}}},
            ("UNKNOWN_KEY", "/seriesClickLinks/A/links/0/labl", "label"),
            id="series menu near-miss",
        ),
    ],
)
def test_an_unknown_key_in_a_visualization_is_an_error_at_its_place_with_its_near_miss(
    viz: dict[str, Any], expected: tuple[str, str, str]
) -> None:
    issues = [one for one in check_text(text_of(with_viz(viz))).issues if one.code.value == "UNKNOWN_KEY"]
    code, at, suggestion = expected
    assert [(one.code.value, one.path, one.suggestion, one.severity) for one in issues] == [
        (code, "/widgets/0/visualization" + at, suggestion, "error")
    ]


V = "/widgets/0/visualization"


@pytest.mark.parametrize(
    ("viz", "expected"),
    [
        pytest.param({"type": "chart"}, [("MISSING_KEY", f"{V}/chartType")], id="chart without chartType"),
        pytest.param({"type": "chart", "chartType": "donut"}, [("BAD_VALUE", f"{V}/chartType")], id="chartType"),
        pytest.param({"type": "kpi", "format": "money"}, [("BAD_VALUE", f"{V}/format")], id="format"),
        pytest.param({"type": "table"}, [("MISSING_KEY", f"{V}/columns")], id="table without columns"),
        pytest.param(
            {"type": "tree-table", "columns": []}, [("MISSING_KEY", f"{V}/pathField")], id="tree without path"
        ),
        pytest.param({"type": "kpi", "multiCurrency": "yes"}, [("BAD_VALUE", f"{V}/multiCurrency")], id="bool"),
        pytest.param({"type": "pivot", "pin": ["rowTotal", "left"]}, [("BAD_VALUE", f"{V}/pin/1")], id="pin"),
        pytest.param(
            {"type": "tree-table", "pathField": "a", "columns": [{"key": "a", "label": "A", "aggregate": "avg"}]},
            [("BAD_VALUE", f"{V}/columns/0/aggregate")],
            id="aggregate",
        ),
        pytest.param(
            {"type": "kpi", "clickLink": {"page": "transactions", "query": {}, "select": {"year": "1"}}},
            [("BAD_VALUE", f"{V}/clickLink")],
            id="a link that both goes and selects",
        ),
        pytest.param(
            {"type": "kpi", "clickLink": {"page": "transactions", "query": {"account": {"$kind": "Spending"}}}},
            [("BAD_VALUE", f"{V}/clickLink/query/account/$kind")],
            id="$kind names a canonical kind",
        ),
        pytest.param(
            {"type": "kpi", "clickLink": {"page": "transactions", "query": {"account": {"kind": "Expenses"}}}},
            [("BAD_VALUE", f"{V}/clickLink/query/account")],
            id="a query value is text or $kind",
        ),
        pytest.param(
            {"type": "kpi", "clickLink": {"page": "transactions", "query": {"year": 2026}}},
            [("BAD_VALUE", f"{V}/clickLink/query/year")],
            id="a query value is text",
        ),
        pytest.param(
            {"type": "chart", "chartType": "bar", "seriesClickLinks": {"A": 3}},
            [("BAD_VALUE", f"{V}/seriesClickLinks/A")],
            id="a series link is a link, null or a menu",
        ),
        pytest.param({"type": "kpi", "noteTexts": {"X": 1}}, [("BAD_VALUE", f"{V}/noteTexts/X")], id="note text"),
    ],
)
def test_a_wrong_value_in_a_visualization_is_an_error_at_its_place(
    viz: dict[str, Any], expected: list[tuple[str, str]]
) -> None:
    assert sorted(errors(with_viz(viz))) == sorted(expected)


def test_the_chart_options_are_the_allow_list() -> None:
    """B.6: `options` keys are an allow-list schema (S2503, BC5; `test_options.py` holds the list)."""
    doc = with_viz({"type": "chart", "chartType": "pie", "options": {"anything": {"deep": [1, "{{theme.nope}}"]}}})
    assert found(doc) == [
        ("UNKNOWN_KEY", "/widgets/0/visualization/options/anything"),
        ("UNKNOWN_NAME", "/widgets/0/visualization/options/anything/deep/1"),  # stage 3 judges every theme token
    ]
