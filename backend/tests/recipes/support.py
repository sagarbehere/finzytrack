"""Shared fixtures for the recipe checker's tests (S2500): B-core B.1's own example, Month Summary's "Total Income"
upgraded to format 3, and helpers that read issues as `(code, path)` pairs."""

from __future__ import annotations

import copy
import json
from typing import Any, cast

from app.recipes.usecases.check import Checked, check_text, check_value

MONTH: dict[str, Any] = {
    "schemaVersion": 3,
    "id": "month-summary",
    "title": "Month Summary",
    "params": [
        {
            "name": "year",
            "label": "Year",
            "type": "select",
            "default": {"$gen": "currentYear"},
            "optionsFrom": "years",
        },
        {
            "name": "month",
            "label": "Month",
            "type": "select",
            "default": {"$gen": "currentMonth"},
            "options": {"$gen": "monthOptions"},
        },
    ],
    "period": {"year": "year", "month": "month"},
    "layout": {"columns": 12, "gap": "1.5rem", "rowHeight": "140px"},
    "widgets": [
        {
            "id": "monthly-income",
            "title": "Total Income",
            "area": "1 / 1 / 2 / 5",
            "visualization": {
                "type": "kpi",
                "icon": "↑",
                "iconColor": "{{theme.series.income}}",
                "multiCurrency": True,
                "amountField": "amount",
                "currencyField": "currency",
                "clickLink": {
                    "page": "transactions",
                    "query": {"accountContains": "Income", "dateFrom": "{{period.from}}", "dateTo": "{{period.to}}"},
                },
            },
            "steps": [
                {
                    "id": "main",
                    "kind": "sql",
                    "columns": {"amount": "money:currency"},
                    "sql": "SELECT currency, SUM(CAST(amount AS REAL)) * -1 AS amount FROM postings p"
                    " WHERE account_type = 'Income' AND year = :year GROUP BY currency",
                }
            ],
        }
    ],
}
"""B-core B.1's example, as written there."""

LEDGER_STEP: dict[str, Any] = {
    "id": "main",
    "kind": "ledger",
    "ledger": {
        "measure": "flow",
        "sign": "negated",
        "accounts": {"kind": ["Income"]},
        "from": "{{period.from}}",
        "to": "{{period.to}}",
    },
}
"""B-core B.1's second example: the same widget as B-boards may rewrite it."""


def month() -> dict[str, Any]:
    """A fresh copy of `MONTH` to change."""
    return copy.deepcopy(MONTH)


def text_of(doc: object) -> str:
    return json.dumps(doc, indent=2, ensure_ascii=False)


def found(doc: object) -> list[tuple[str, str]]:
    """The issues of `doc` (checked as text) as `(code, path)`, in their order."""
    return [(one.code.value, one.path) for one in check_text(text_of(doc)).issues]


def errors(doc: object) -> list[tuple[str, str]]:
    return [(one.code.value, one.path) for one in check_text(text_of(doc)).issues if one.severity == "error"]


def both(doc: object) -> tuple[Checked, Checked]:
    """`doc` checked as text and as a value."""
    return check_text(text_of(doc)), check_value(doc)


DROP = object()
"""Removes the key (`changed`)."""


def changed(at: str, key: str, value: object) -> dict[str, Any]:
    """`month()` with `key` of the object at `at` (a JSON Pointer) set to `value`, or removed for `DROP`."""
    doc = month()
    node: Any = doc
    for part in at.split("/")[1:]:
        node = cast("list[Any]", node)[int(part)] if isinstance(node, list) else cast("dict[str, Any]", node)[part]
    if value is DROP:
        del node[key]
    else:
        node[key] = value
    return doc
