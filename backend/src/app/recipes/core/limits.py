"""The format's count limits (B-core B.1 "Count limits"; the owner, 2026-12-26: "Count limits (Rec.)"; S2500 fix round
3).

A recipe holding more of something than its limit is refused before the shape check, with one `TOO_MANY` issue per
place over its limit, naming the count, the limit and what is counted; a list or object over its limit is not read
inside. Each limit is at least ten times the largest use in Finzytrack 0.3's shipped dashboards (the widget gallery: 17
widgets; budget envelopes: 9 shared steps; at most 4 steps in a widget, 5 parameters, 2 inputs of a step, 10 keys of an
object, 2 tokens in a text), so no real dashboard meets one. They bound the checker's work and its issues at the root:
with at most 200 widgets every pair of places is compared (19,900 pairs), and each part the shape check reads at once
(the dashboard, a widget, a step, a parameter) holds a bounded number of values.

**Counted** (the inventory, by what the checker does with each, S2500's journal): every list of the format's own keys
(widgets, shared steps, a widget's steps, the dashboard's and a widget's parameters, a parameter's literal options, a
step's inputs, actions), a step's `columns` map, and the keys of every closed object (one per model of
`app.recipes.format.v3`, each place a model stands). **Not counted:** the open parts, whose keys and values stages 1-3
read only once each and give no issue per entry: a visualization's own keys, a generator's arguments, an `fn` step's
`args` and a `ledger` spec (stage 4's, BC2, which counts what it multiplies). The tokens of one text are limited where
the text is read (`app.recipes.core.references`).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final, cast

from app.recipes.core.issues import Code, Issue, Parts, issue

__all__ = [
    "MAX_ACTIONS",
    "MAX_COLUMNS",
    "MAX_INPUTS",
    "MAX_KEYS",
    "MAX_OPTIONS",
    "MAX_PARAMS",
    "MAX_SHARED_STEPS",
    "MAX_STEPS",
    "MAX_TOKENS",
    "MAX_WIDGETS",
    "over_limits",
]

MAX_WIDGETS: Final = 200
MAX_SHARED_STEPS: Final = 200
MAX_STEPS: Final = 50
"""A widget's own steps."""
MAX_PARAMS: Final = 100
"""The dashboard's parameters, and a widget's."""
MAX_OPTIONS: Final = 200
"""A parameter's literal options."""
MAX_INPUTS: Final = 50
MAX_COLUMNS: Final = 100
"""A step's column types (`columns`)."""
MAX_ACTIONS: Final = 10
MAX_KEYS: Final = 100
"""The keys of an object of the format (the largest model has 14)."""
MAX_TOKENS: Final = 50
"""The `{{…}}` tokens in one text (`app.recipes.core.references`)."""


def over_limits(doc: Mapping[str, object]) -> list[Issue]:
    """One `TOO_MANY` issue per place of `doc` over its limit (the module's docstring); none when all are within."""
    return _Counter().dashboard(doc)


class _Counter:
    def __init__(self) -> None:
        self.out: list[Issue] = []

    def within(self, value: object, at: Parts, limit: int, what: str) -> bool:
        """Whether `value` (a list or an object) holds at most `limit` entries; one issue when it holds more."""
        count = len(cast("list[object] | dict[str, object]", value)) if isinstance(value, list | dict) else 0
        if count <= limit:
            return True
        self.out.append(issue(Code.TOO_MANY, at, count=count, limit=limit, what=what))
        return False

    def closed(self, value: object, at: Parts) -> dict[str, object] | None:
        """`value` when it is an object within `MAX_KEYS`, to read inside; else None."""
        if not isinstance(value, dict):
            return None
        obj = cast("dict[str, object]", value)
        return obj if self.within(obj, at, MAX_KEYS, "keys") else None

    def listed(self, value: object, at: Parts, limit: int, what: str) -> list[object]:
        """`value`'s entries when it is a list within `limit`, to read; else none."""
        if not isinstance(value, list):
            return []
        entries = cast("list[object]", value)
        return entries if self.within(entries, at, limit, what) else []

    def dashboard(self, doc: Mapping[str, object]) -> list[Issue]:
        top = self.closed(doc, ())
        if top is None:
            return self.out
        for key in ("layout", "origin", "metadataHint", "period"):
            self.closed(top.get(key), (key,))
        self.listed(top.get("actions"), ("actions",), MAX_ACTIONS, "actions")
        self.params(top.get("params"), ("params",))
        self.steps(top.get("steps"), ("steps",), MAX_SHARED_STEPS, "shared steps")
        for i, value in enumerate(self.listed(top.get("widgets"), ("widgets",), MAX_WIDGETS, "widgets")):
            widget = self.closed(value, ("widgets", i))
            if widget is not None:
                self.closed(widget.get("period"), ("widgets", i, "period"))
                self.params(widget.get("params"), ("widgets", i, "params"))
                self.steps(widget.get("steps"), ("widgets", i, "steps"), MAX_STEPS, "steps")
        return self.out

    def params(self, value: object, at: Parts) -> None:
        for i, item in enumerate(self.listed(value, at, MAX_PARAMS, "parameters")):
            param = self.closed(item, (*at, i))
            if param is None:
                continue
            self.closed(param.get("showWhen"), (*at, i, "showWhen"))
            for j, option in enumerate(self.listed(param.get("options"), (*at, i, "options"), MAX_OPTIONS, "options")):
                self.closed(option, (*at, i, "options", j))

    def steps(self, value: object, at: Parts, limit: int, what: str) -> None:
        for i, item in enumerate(self.listed(value, at, limit, what)):
            step = self.closed(item, (*at, i))
            if step is None:
                continue
            self.listed(step.get("inputs"), (*at, i, "inputs"), MAX_INPUTS, "inputs")
            if isinstance(step.get("columns"), dict):
                self.within(step.get("columns"), (*at, i, "columns"), MAX_COLUMNS, "column types")
