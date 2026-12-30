"""Helpers other test modules use, moved out of `tests.recipes.test_viz` (S1063): a test module never imports another
(`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from typing import Any

LINK = {"page": "transactions", "query": {"accountContains": "{{row.account}}"}}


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
