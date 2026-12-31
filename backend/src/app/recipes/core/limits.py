"""The format's count limits (B-core B.1 "Count limits"; the owner, 2026-12-26: "Count limits (Rec.)"; S2500 fix round
3).

A recipe holding more of something than its limit is refused before the shape check, with one `TOO_MANY` issue per
place over its limit, naming the count, the limit and what is counted; a list or object over its limit is not read
inside. A card, a shared step or a parameter over one is refused alone (S2524; `app.recipes.usecases.check`). Each limit
is at least ten times the largest use in Finzytrack 0.3's shipped dashboards (the widget gallery: 17 widgets; budget
envelopes: 9 shared steps; at most 4 steps in a widget, 5 parameters, 2 inputs of a step, 10 keys of an object, 2 tokens
in a text), so no real dashboard meets one. They bound the checker's work and its issues at the root:
with at most 200 widgets every pair of places is compared (19,900 pairs), and each part the shape check reads at once
(the dashboard, a widget, a step, a parameter) holds a bounded number of values.

**Counted** (the inventory, by what the checker does with each, S2500's journal): every list of the format's own keys
(widgets, shared steps, a widget's steps, the dashboard's and a widget's parameters, a parameter's literal options, a
step's inputs, actions), a step's `columns` map, and the keys of every closed object (one per model of
`app.recipes.format.v3`, each place a model stands). **What stage 4 reads entry by entry** (S2502, BC2; BL-2500): in a
visualization, a generator object (its name and arguments), an `fn` step's `args` and a `ledger` step's spec (S2522,
BC12a), every object holds at most `MAX_KEYS` keys and every list at most `MAX_ENTRIES` entries, whatever its key (a
table's columns, a menu of links, a map of series links or note texts, a link's query, a function's list of fields), a
chart's `options` included (the allow-list, S2503, BC5). The tokens of one text are limited where the text is read
(`app.recipes.core.references`).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from functools import partial
from typing import Final, cast

from app.recipes.core.issues import Code, Each, Issue, Parts, issue, plainly

__all__ = [
    "MAX_ACTIONS",
    "MAX_COLUMNS",
    "MAX_ENTRIES",
    "MAX_INPUTS",
    "MAX_KEYS",
    "MAX_NAME",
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
MAX_NAME: Final = 64
"""The characters of a parameter's name (`app.recipes.format.v3`; the longest in 0.3's shipped dashboards has 12):
`dashboards.get`'s `param_deps` repeats it for each card that reads the parameter (S2513 F2)."""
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
MAX_ENTRIES: Final = 200
"""The entries of a list stage 4 reads (S2502): the largest in 0.3's shipped dashboards is 11 (a table's columns)."""


def over_limits(doc: Mapping[str, object], each: Each = plainly) -> list[Issue]:
    """One `TOO_MANY` issue per place of `doc` over its limit (the module's docstring); none when all are within."""
    return _Counter(each).dashboard(doc)


class _Counter:
    def __init__(self, each: Each) -> None:
        self.each = each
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
            self.each(("widgets", i), partial(self.widget, value, ("widgets", i)))
        return self.out

    def widget(self, value: object, at: Parts) -> None:
        widget = self.closed(value, at)
        if widget is not None:
            self.closed(widget.get("period"), (*at, "period"))
            self.params(widget.get("params"), (*at, "params"))
            self.steps(widget.get("steps"), (*at, "steps"), MAX_STEPS, "steps")
            self.open_part(widget.get("visualization"), (*at, "visualization"))

    def item(self, at: Parts, work: Callable[[], None]) -> None:
        """An entry of a list: a part of the dashboard's own, or inside a widget's."""
        if len(at) == 2:
            self.each(at, work)
        else:
            work()

    def params(self, value: object, at: Parts) -> None:
        for i, item in enumerate(self.listed(value, at, MAX_PARAMS, "parameters")):
            self.item((*at, i), partial(self.param, item, (*at, i)))

    def param(self, value: object, at: Parts) -> None:
        param = self.closed(value, at)
        if param is None:
            return
        self.closed(param.get("showWhen"), (*at, "showWhen"))
        for key in ("default", "options"):
            if isinstance(param.get(key), dict):  # a generator object: its name and arguments (stage 4)
                self.open_part(param.get(key), (*at, key))
        for j, option in enumerate(self.listed(param.get("options"), (*at, "options"), MAX_OPTIONS, "options")):
            self.closed(option, (*at, "options", j))

    def steps(self, value: object, at: Parts, limit: int, what: str) -> None:
        for i, item in enumerate(self.listed(value, at, limit, what)):
            self.item((*at, i), partial(self.step, item, (*at, i)))

    def step(self, value: object, at: Parts) -> None:
        step = self.closed(value, at)
        if step is None:
            return
        self.listed(step.get("inputs"), (*at, "inputs"), MAX_INPUTS, "inputs")
        if isinstance(step.get("columns"), dict):
            self.within(step.get("columns"), (*at, "columns"), MAX_COLUMNS, "column types")
        for kind, key in (("fn", "args"), ("ledger", "ledger")):
            if step.get("kind") == kind:
                self.open_part(step.get(key), (*at, key))

    def open_part(self, value: object, at: Parts) -> None:
        """Every object in `value` within `MAX_KEYS` and every list within `MAX_ENTRIES`; an object or a list over its
        limit is not read inside. Iterative: the depth is bounded before (`app.recipes.usecases.check.MAX_DEPTH`)."""
        stack: list[tuple[object, Parts]] = [(value, at)]
        while stack:
            node, where = stack.pop()
            if isinstance(node, dict):
                obj = cast("dict[str, object]", node)
                if self.within(obj, where, MAX_KEYS, "keys"):
                    stack.extend((v, (*where, k)) for k, v in obj.items() if _container(v))
            elif isinstance(node, list) and self.within(cast("list[object]", node), where, MAX_ENTRIES, "entries"):
                entries = enumerate(cast("list[object]", node))
                stack.extend((v, (*where, j)) for j, v in entries if _container(v))


def _container(value: object) -> bool:
    return isinstance(value, dict | list)
