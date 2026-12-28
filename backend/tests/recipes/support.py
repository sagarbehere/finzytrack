"""Shared fixtures for the recipe checker's tests (S2500): B-core B.1's own example, Month Summary's "Total Income"
upgraded to format 3, and helpers that read issues as `(code, path)` pairs."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

import pytest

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


BACKEND = Path(__file__).resolve().parents[2]


def run_child(script: str, text: str, *args: str, timeout: float) -> str:
    """Runs `script` (`python -c`) in a child of this interpreter, in the backend's folder, with `text` on its stdin,
    and gives its stdout. The text goes as UTF-8 bytes and the child reads `sys.stdin.buffer.read().decode("utf-8")`:
    Python's text layer on a pipe encodes with the locale's code page, cp1252 on Windows, which cannot hold every
    character a recipe holds (S2506: Month Summary's icon, U+2191, killed the writer thread, so the child waited on
    its stdin until its limit). A child stopped at `timeout` raises `subprocess.TimeoutExpired`; a child that fails
    fails the test with its stderr, so the reason is in the report."""
    try:
        done = subprocess.run(  # noqa: S603 - this interpreter and a fixed script
            [sys.executable, "-c", script, *args],
            input=text.encode("utf-8"),
            capture_output=True,
            timeout=timeout,
            check=True,
            cwd=BACKEND,
        )
    except subprocess.CalledProcessError as failed:
        stderr = bytes(failed.stderr or b"").decode("utf-8", "replace")
        pytest.fail(f"the child ended with {failed.returncode}:\n{stderr[-4000:]}")
    return done.stdout.decode("utf-8")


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
