"""The warnings of a link to another dashboard (B-boards B.8 item 18 (c), joint read L7; B-core B.3's codes; S2505,
BC4; BL-2500's carried item).

A link to the `dashboard` page names the dashboard by its `tab` and gives each other query key to one of its
parameters. Two warnings, never errors (a user may delete the target later; a run never fails on it):
- `DASHBOARD_LINK_TARGET`: `tab` names no dashboard of the workspace;
- `DASHBOARD_LINK_PARAM`: a key is no parameter of that dashboard, or a value its list cannot hold.

**Only what is stated is judged** (IMP-0148): a `tab` or a value holding a token (`{{…}}`) is known only when the
dashboard runs and is passed over; a target whose parameters cannot be read (a version 2 file, a file of the wrong
shape) takes any key; a value is judged only against a `select` parameter that states its `options` as a list and has
no `optionsFrom` and no `allowAll`, compared as URL text (a number as its JSON text; a URL carries text only); any
other parameter takes any value here (its list is known only to the run). The workspace's dashboards are given by the
caller (`Target`), computed for each `validate` and `run`, never kept with the cached checks of list and get: a deleted
target must not leave a stale "no warning". Pure.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from functools import partial
from typing import Final, cast

from app.recipes.core.issues import Code, Each, Issue, Parts, issue, plainly
from app.recipes.core.links import links

__all__ = ["NO_PARAM", "NO_VALUE", "Target", "dashboard_links", "target_of"]

NO_PARAM: Final = "it has no parameter of that name"
NO_VALUE: Final = "that parameter's list has no such value"


@dataclass(frozen=True, slots=True)
class Target:
    """A dashboard a link may open: its parameters by name, each with the values it can hold (None: any value), or
    None when its parameters cannot be read."""

    params: Mapping[str, frozenset[str] | None] | None


def _text(value: object) -> str | None:
    """A literal value as URL text, or None for a value that is not one (a token, an object, a list, a boolean)."""
    if isinstance(value, bool) or not isinstance(value, str | int | float | Decimal):
        return None
    if isinstance(value, str):
        return None if "{{" in value else value
    # a fraction as the checker reads it, a float; a store's reading gives a Decimal
    return json.dumps(float(value) if isinstance(value, Decimal) else value)  # not money: a parameter's option


def _values(param: dict[str, object]) -> frozenset[str] | None:
    options = param.get("options")
    if (
        param.get("type") != "select"
        or "optionsFrom" in param
        or param.get("allowAll")
        or not isinstance(options, list)
    ):
        return None
    out: set[str] = set()
    for option in cast("list[object]", options):
        value = cast("dict[str, object]", option).get("value") if isinstance(option, dict) else None
        text = _text(value)
        if text is None:
            return None  # an option the run fills: its list is the run's
        out.add(text)
    return frozenset(out)


def target_of(doc: object) -> Target:
    """The parameters of a dashboard's parsed version 3 document `doc` as a link target; unknown for anything else."""
    if not isinstance(doc, dict) or cast("dict[str, object]", doc).get("schemaVersion") != 3:
        return Target(None)
    params = cast("dict[str, object]", doc).get("params", [])
    if not isinstance(params, list):
        return Target(None)
    out: dict[str, frozenset[str] | None] = {}
    for param in cast("list[object]", params):
        if not isinstance(param, dict):
            return Target(None)
        one = cast("dict[str, object]", param)
        name = one.get("name")
        if not isinstance(name, str):
            return Target(None)
        out[name] = _values(one)
    return Target(out)


def dashboard_links(
    doc: dict[str, object], add: Callable[[Issue], None], targets: Mapping[str, Target], each: Each = plainly
) -> None:
    """Each `dashboard` link of `doc`'s widgets judged against `targets` (the module's docstring), in the document's
    order."""
    widgets = doc.get("widgets")
    if not isinstance(widgets, list):
        return
    for i, widget in enumerate(cast("list[object]", widgets)):
        if isinstance(widget, dict):
            each(("widgets", i), partial(_widget, cast("dict[str, object]", widget), ("widgets", i), add, targets))


def _widget(widget: dict[str, object], at: Parts, add: Callable[[Issue], None], targets: Mapping[str, Target]) -> None:
    for where, link in links(widget.get("visualization"), (*at, "visualization")):
        query = link.get("query")
        if link.get("page") == "dashboard" and isinstance(query, dict):
            _one(cast("dict[str, object]", query), (*where, "query"), add, targets)


def _one(query: dict[str, object], at: Parts, add: Callable[[Issue], None], targets: Mapping[str, Target]) -> None:
    tab = query.get("tab")
    if not isinstance(tab, str) or "{{" in tab:
        return
    target = targets.get(tab)
    if target is None:
        add(issue(Code.DASHBOARD_LINK_TARGET, (*at, "tab"), tab=tab))
        return
    if target.params is None:
        return
    for key, value in query.items():
        if key == "tab":
            continue
        if key not in target.params:
            add(issue(Code.DASHBOARD_LINK_PARAM, (*at, key), key=key, tab=tab, why=NO_PARAM))
            continue
        values, text = target.params[key], _text(value)
        if values is not None and text is not None and text not in values:
            add(issue(Code.DASHBOARD_LINK_PARAM, (*at, key), key=key, tab=tab, why=NO_VALUE))
