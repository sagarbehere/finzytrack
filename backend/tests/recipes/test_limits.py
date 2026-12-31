"""The format's count limits (B-core B.1 "Count limits" and B.3; S2500 fix round 3).

Spec: the owner's pick, 2026-12-26, "Count limits (Rec.)": "Add stated count limits to the format (for example 200
widgets, 200 shared steps, 50 steps per widget, 100 params), at least 10x the largest real dashboard. A recipe over a
limit is refused before the shape check, with one issue naming the count." B.1's table names every limit; the numbers
below are the spec's, written out (never read from the code), and `test_b1_states_these_limits` holds the two equal.

Each limited place is tested on both sides of its line: at the limit nothing is refused for its count; one over, the
recipe gets one `TOO_MANY` issue at that place (its count, its limit, what is counted) and nothing else, even with a
shape error elsewhere (stage 2 never sees it).
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest

from app.recipes.usecases.check import check_text, check_value
from tests.recipes.support import month, text_of

pytestmark = pytest.mark.cap("CAP-DASH-VALIDATION")

SPEC = Path(__file__).resolve().parents[3] / "design/specs/verticals/B-dashboards-core.md"

KEYS = 100
TOKENS = 50
ENTRIES = 200


def full() -> dict[str, Any]:
    """`month()` with every closed object of the format present once, so each place has a container to grow."""
    doc = month()
    doc["origin"] = {"id": "month-summary", "version": 1}
    doc["metadataHint"] = {"scope": "account", "text": "Add metadata"}
    doc["actions"] = ["update-prices"]
    doc["params"][0]["showWhen"] = {"param": "month", "equals": 1}
    doc["params"][1]["options"] = [{"value": 1, "label": "January"}]
    doc["steps"] = [{"id": "base", "kind": "sql", "sql": "SELECT 1", "inputs": [], "columns": {"a": "number"}}]
    w = doc["widgets"][0]
    w["period"] = {"year": "year"}
    w["params"] = [
        {
            "name": "n",
            "type": "select",
            "options": [{"value": 1, "label": "One"}],
            "showWhen": {"param": "year", "equals": 1},
        }
    ]
    w["steps"][0]["inputs"] = ["base"]
    return doc


def _at(doc: Any, path: str) -> Any:
    node: Any = doc
    for part in path.split("/")[1:]:
        node = cast("list[Any]", node)[int(part)] if isinstance(node, list) else node[part]
    return node


def _set(doc: Any, path: str, value: Any) -> None:
    *parent, last = path.split("/")[1:]
    node = _at(doc, "/" + "/".join(parent)) if parent else doc
    if isinstance(node, list):
        node[int(last)] = value
    else:
        node[last] = value


def _items(path: str, n: int) -> Any:
    """`n` valid entries for the list or object at `path`."""
    shape = re.sub(r"/\d+", "/#", path)
    match shape:
        case "/widgets":
            return [
                {
                    "id": f"w{i}",
                    "title": "W",
                    "area": f"{i + 1} / 1 / {i + 2} / 2",
                    "visualization": {"type": "kpi"},
                    "output": "base",
                }
                for i in range(n)
            ]
        case "/steps":
            return [{"id": f"s{i}", "kind": "sql", "sql": "SELECT 1"} for i in range(n)]
        case "/widgets/#/steps":
            return [{"id": f"t{i}", "kind": "sql", "sql": "SELECT 1"} for i in range(n)]
        case "/params" | "/widgets/#/params":
            return [{"name": f"p{i}", "type": "number"} for i in range(n)]
        case "/params/#/options" | "/widgets/#/params/#/options":
            return [{"value": i, "label": "L"} for i in range(n)]
        case "/steps/#/inputs" | "/widgets/#/steps/#/inputs":
            return ["base"] * n
        case "/steps/#/columns" | "/widgets/#/steps/#/columns":
            return {f"c{i}": "number" for i in range(n)}
        case "/actions":
            return ["update-prices"] * n
        case _:
            raise AssertionError(shape)


LISTS = [
    ("/widgets", 200, "widgets"),
    ("/steps", 200, "shared steps"),
    ("/widgets/0/steps", 50, "steps"),
    ("/params", 100, "parameters"),
    ("/widgets/0/params", 100, "parameters"),
    ("/params/1/options", 200, "options"),
    ("/widgets/0/params/0/options", 200, "options"),
    ("/steps/0/inputs", 50, "inputs"),
    ("/widgets/0/steps/0/inputs", 50, "inputs"),
    ("/steps/0/columns", 100, "column types"),
    ("/widgets/0/steps/0/columns", 100, "column types"),
    ("/actions", 10, "actions"),
]
"""Every list (and the one open map, a step's `columns`) of the format's own keys whose length the checker's work or
its issues follow (S2500's journal, "Decisions, fix round 3", the inventory)."""

OBJECTS = [
    "",
    "/layout",
    "/origin",
    "/metadataHint",
    "/period",
    "/params/0",
    "/params/0/showWhen",
    "/params/1/options/0",
    "/steps/0",
    "/widgets/0",
    "/widgets/0/period",
    "/widgets/0/params/0",
    "/widgets/0/params/0/showWhen",
    "/widgets/0/params/0/options/0",
    "/widgets/0/steps/0",
]
"""Every closed object of the format (one per model of `app.recipes.format.v3`, each place a model stands)."""


def _grown(path: str, n: int) -> dict[str, Any]:
    doc = full()
    _set(doc, path, _items(path, n))
    return doc


def _keyed(path: str, n: int) -> dict[str, Any]:
    doc = full()
    node = _at(doc, path) if path else doc
    for i in range(n - len(node)):
        node[f"x{i}"] = 0
    assert len(node) == n
    return doc


def _too_many(doc: dict[str, Any]) -> list[tuple[str, str, dict[str, object]]]:
    return [(i.code.value, i.path, dict(i.args)) for i in check_value(doc).issues if i.code.value == "TOO_MANY"]


@pytest.mark.parametrize(("path", "limit", "what"), LISTS, ids=[p for p, _, _ in LISTS])
def test_a_list_at_its_limit_is_read_and_one_over_is_refused_with_one_issue(path: str, limit: int, what: str) -> None:
    assert _too_many(_grown(path, limit)) == []
    over = _grown(path, limit + 1)
    over["layout"]["columns"] = "twelve"  # a shape error elsewhere
    part = path.startswith(("/widgets/", "/steps/", "/params/"))
    for checked in (check_text(text_of(over)), check_value(over)):
        assert [
            (i.severity, i.code.value, i.path, dict(i.args)) for i in checked.issues if i.path.startswith(path)
        ] == [("error", "TOO_MANY", path, {"count": limit + 1, "limit": limit, "what": what})]
        assert checked.document is None
        # S2524: in one part of the dashboard it stops that part alone; in its frame no later stage runs
        assert ("/layout/columns" in [i.path for i in checked.issues]) == part
        assert part or checked.total == 1


@pytest.mark.parametrize("path", OBJECTS, ids=[p or "the dashboard" for p in OBJECTS])
def test_a_closed_object_of_at_most_100_keys_is_read_and_one_more_is_refused(path: str) -> None:
    at_limit = check_value(_keyed(path, KEYS)).issues
    assert {i.code.value for i in at_limit} == {"UNKNOWN_KEY"}  # each extra key an issue, none refused for its count
    over = check_value(_keyed(path, KEYS + 1))
    assert [(i.code.value, i.path, dict(i.args)) for i in over.issues] == [
        ("TOO_MANY", path, {"count": KEYS + 1, "limit": KEYS, "what": "keys"})
    ]


MENU_ENTRY: dict[str, Any] = {"label": "x", "link": {"select": {"year": "1"}}}
STAGE4: list[tuple[str, str, int, Callable[[int], object]]] = [
    ("/widgets/0/visualization", "keys", KEYS, lambda n: {"type": "kpi", **{f"k{i}": i for i in range(n - 1)}}),
    ("/widgets/0/visualization/noteTexts", "keys", KEYS, lambda n: {f"C{i}": "x" for i in range(n)}),
    ("/widgets/0/visualization/clickLink/query", "keys", KEYS, lambda n: {f"q{i}": "x" for i in range(n)}),
    ("/widgets/0/visualization/links", "entries", ENTRIES, lambda n: [MENU_ENTRY] * n),
    ("/params/0/default", "keys", KEYS, lambda n: {"$gen": "currentYear", **{f"a{i}": i for i in range(n - 1)}}),
    ("/widgets/0/steps/1/args", "keys", KEYS, lambda n: {f"a{i}": i for i in range(n)}),
    ("/widgets/0/steps/1/args/in", "entries", ENTRIES, lambda n: list(range(n))),
]
"""What stage 4 reads entry by entry (BL-2500, S2500 fix round 3: "when stage 4's schemas (BC2) read them entry by
entry, BC2 counts what that multiplies"): every object in a visualization, a generator's arguments and an `fn` step's
`args` holds at most 100 keys, every list in them at most 200 entries (S2502)."""


def _stage4(path: str, value: Any) -> dict[str, Any]:
    doc = full()
    w = doc["widgets"][0]
    w["steps"].append({"id": "f", "kind": "fn", "fn": "where", "inputs": ["main"], "args": {"field": "a", "in": []}})
    w["visualization"]["clickLink"] = {"page": "transactions", "query": {}}
    _set(doc, path, value)
    return doc


@pytest.mark.parametrize(("path", "what", "limit", "make"), STAGE4, ids=[p for p, *_ in STAGE4])
def test_what_stage_4_reads_entry_by_entry_is_counted(
    path: str, what: str, limit: int, make: Callable[[int], object]
) -> None:
    assert _too_many(_stage4(path, make(limit))) == []
    over = _stage4(path, make(limit + 1))
    assert [(i.code.value, i.path, dict(i.args)) for i in check_value(over).issues] == [
        ("TOO_MANY", path, {"count": limit + 1, "limit": limit, "what": what})
    ]


def test_a_ledger_steps_spec_is_counted_as_a_functions_arguments_are() -> None:
    """S2522 (BC12a): its lists hold at most 200 entries and its objects 100 keys."""
    doc = full()
    names = [f"Assets:A{i}" for i in range(201)]
    spec: dict[str, Any] = {"measure": "flow", "accounts": {"under": names}}
    doc["widgets"][0]["steps"].append({"id": "l", "kind": "ledger", "ledger": spec})
    at = f"/widgets/0/steps/{len(doc['widgets'][0]['steps']) - 1}/ledger"
    assert [(c, p) for c, p, _ in _too_many(doc)] == [("TOO_MANY", f"{at}/accounts/under")]
    doc["widgets"][0]["steps"][-1]["ledger"] = {f"a{i}": 0 for i in range(101)}
    assert [(c, p) for c, p, _ in _too_many(doc)] == [("TOO_MANY", at)]


def test_a_charts_options_are_counted_as_the_rest_of_a_visualization() -> None:
    """S2503 (BC5): the options are the allow-list, counted as every object and list of a visualization (B.1)."""
    doc = full()
    doc["widgets"][0]["visualization"] = {
        "type": "chart",
        "chartType": "bar",
        "options": {f"k{i}": [0] * 300 for i in range(300)},
    }
    assert [(c, p) for c, p, _ in _too_many(doc)] == [("TOO_MANY", "/widgets/0/visualization/options")]
    doc["widgets"][0]["visualization"]["options"] = {"series": [{"type": "bar"}] * 201, "color": ["red"] * 200}
    assert [(c, p) for c, p, _ in _too_many(doc)] == [("TOO_MANY", "/widgets/0/visualization/options/series")]


def test_the_generated_schema_states_every_count_limit() -> None:
    """BL-2500 (S2500 V4-F6): `contracts/recipe.v3.schema.json` states B.1's count limits, so an editor or an AI app
    reading it sees them: every list has `maxItems` and every open map `maxProperties` (a chart's options are closed
    since S2503)."""
    schema = json.loads((SPEC.parents[3] / "contracts/recipe.v3.schema.json").read_text(encoding="utf-8"))
    missing: list[str] = []
    seen: dict[str, int] = {}

    def walk(node: Any, at: str) -> None:
        if isinstance(node, dict):
            node = cast("dict[str, Any]", node)
            if node.get("type") == "array" and "maxItems" not in node:
                missing.append(at)
            open_map = node.get("type") == "object" and node.get("additionalProperties", True) is not False
            if open_map and "maxProperties" not in node:
                missing.append(at)
            for key in ("maxItems", "maxProperties"):
                if key in node:
                    seen[at] = node[key]
            for k, v in node.items():
                walk(v, f"{at}/{k}")
        elif isinstance(node, list):
            for i, v in enumerate(cast("list[Any]", node)):
                walk(v, f"{at}/{i}")

    walk(schema, "")
    assert missing == []
    assert seen["/properties/widgets"] == 200
    assert seen["/properties/steps/anyOf/0"] == 200
    assert seen["/properties/actions/anyOf/0"] == 10
    assert seen["/$defs/Widget/properties/steps/anyOf/0"] == 50
    assert seen["/$defs/Gen"] == 100


def test_the_limits_wait_for_the_version() -> None:
    doc = _grown("/widgets", 300)
    doc["schemaVersion"] = 2
    assert [i.code.value for i in check_value(doc).issues] == ["FORMAT_NOT_YET_READ"]


def test_each_place_over_its_limit_is_named_and_an_over_limit_list_is_not_read_inside() -> None:
    doc = _grown("/steps", 201)
    doc["params"] = _items("/params", 101)
    doc["widgets"][0]["steps"][0]["inputs"] = ["base"] * 51
    issues = check_text(text_of(doc)).issues
    assert [(i.code.value, i.path) for i in issues] == [
        ("TOO_MANY", "/params"),
        ("TOO_MANY", "/widgets/0/steps/0/inputs"),
        ("TOO_MANY", "/steps"),  # the file's order: `full()` adds the shared steps last
    ]
    assert all(i.line is not None for i in issues)
    inside = _grown("/steps", 201)
    inside["steps"][0]["inputs"] = ["base"] * 51  # inside a refused list: not counted again
    assert [i.path for i in check_value(inside).issues] == ["/steps"]


def test_an_issue_over_a_limit_is_placed_at_its_list_in_the_text() -> None:
    doc = _grown("/widgets/0/steps", 51)
    text = text_of(doc)
    (one,) = check_text(text).issues
    line = text.splitlines()[one.line - 1]  # type: ignore[operator]
    assert line[one.column - 1 :].startswith("[")  # type: ignore[operator]
    assert '"steps"' in line


@pytest.mark.parametrize("where", ["title", "helpText", "args"])
def test_a_text_holds_at_most_50_tokens_and_one_more_is_one_issue_with_its_count(where: str) -> None:
    doc = month()
    w = doc["widgets"][0]
    path = {"title": "/widgets/0/title", "helpText": "/widgets/0/helpText", "args": "/widgets/0/steps/1/args/field"}[
        where
    ]

    def put(text: str) -> None:
        if where == "args":
            w["steps"] = [
                w["steps"][0],
                {"id": "f", "kind": "fn", "fn": "pluck", "inputs": ["main"], "args": {"field": text}},
            ]
        else:
            w[where] = text

    put("{{params.year}} " * TOKENS)
    assert check_value(doc).issues == ()
    put("{{params.year}} " * TOKENS + "{{nope}}")
    assert [(i.code.value, i.path, dict(i.args)) for i in check_value(doc).issues] == [
        ("TOO_MANY", path, {"count": TOKENS + 1, "limit": TOKENS, "what": "{{…}} tokens"})
    ]  # its tokens are not judged one by one: "nope" gets no issue of its own


def test_b1_states_these_limits() -> None:
    """B.1's "Count limits" table names each limit the tests hold (the spec, not the code, is the source)."""
    text = SPEC.read_text(encoding="utf-8")
    start = text.index("**Count limits**")
    table = text[start : text.index("\n\n", text.index("|", start))]
    stated = {
        (m.group(1).strip(), int(m.group(2).replace(",", "")))
        for m in re.finditer(r"^\| ([^|]+) \| ([\d,]+) \|", table, re.M)
    }
    held = {
        ("Widgets in a dashboard", 200),
        ("Shared steps", 200),
        ("Steps in a widget", 50),
        ("Parameters of the dashboard or of a widget", 100),
        ("Options of a parameter", 200),
        ("Inputs of a step", 50),
        ("Column types of a step", 100),
        ("Actions", 10),
        ("Keys of an object of the format", KEYS),
        ("`{{…}}` tokens in one text", TOKENS),
        ("Keys of an object in a visualization, an `fn` step's `args` or a generator's arguments", KEYS),
        ("Entries of a list in a visualization, an `fn` step's `args` or a generator's arguments", ENTRIES),
    }
    assert stated == held


def test_the_fixture_has_no_issue() -> None:
    assert check_value(copy.deepcopy(full())).issues == ()
