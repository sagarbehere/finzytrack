"""Helpers other test modules use, moved out of `tests.recipes.test_store` (S1063): a test module never imports another
(`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import copy
import json
from typing import Any

from app.recipes.core.shipped import Pack, build
from tests.recipes.support import LEDGER_STEP, month


def dash(id_: str = "month-summary", title: str = "Month Summary", **more: Any) -> dict[str, Any]:
    """A version 3 dashboard with no SQL (so no check starts a child process)."""
    doc = month()
    doc["id"], doc["title"] = id_, title
    doc["widgets"][0]["steps"] = [copy.deepcopy(LEDGER_STEP)]
    doc.update(more)
    return doc


def raw(doc: object, indent: int | None = None) -> bytes:
    return json.dumps(doc, indent=indent, ensure_ascii=False).encode()


OLD = {"schemaVersion": 2, "id": "month-summary", "title": "Month Summary", "layout": {"columns": 12}}
"""The 0.3 seed of this fixture (format 2): version 1 of month-summary."""


SHIPPED = dash(version=2)


SHIPPED_TEXT = raw(SHIPPED, indent=2)


def pack() -> Pack:
    return build([("dashboard", "month-summary", raw(OLD))], [("dashboard", "month-summary", 2, SHIPPED_TEXT)])
