"""INV-09: the XSS corpus at every text place of a recipe (B-core B.6, B.15 BC5's "the XSS corpus"; S2503).

The population is built by behaviour, not by a list of keys: a dashboard holding every visualization with every key
(`test_viz.EVERY_KEY`), a chart whose options hold every key v0.3's seeds set (`v03_chart_options.json`, all 26
charts as widgets), shared and widget steps of every kind (a `ledger` spec and an `fn` step's arguments holding the
words `steps`, `sql` and `bql` at depth, S2503 V2), and parameters with literal options and a generator, is walked, and
each text place (each string value, each object key) gets each payload in turn. Every place must answer with the
payload's issue at that place. The code left out is named by the spec, not by the scan's own test: B.6's "SQL and BQL
take `:name`", the text of a step whose `kind` is `sql` or `bql`, under that kind's own key, read from the fixture's
step lists (`code_places`); counted. The counts are asserted, so a place the walk stops finding fails the test.

The three walks check each place through the whole checker but for one part: stage 6 prepares a recipe's SQL in a child
process it starts per check (`prepare_apart`), which was most of each check's time and says nothing about markup, so
`no_sql_child` answers for it (S2509). `test_every_markup_payload_is_refused_in_a_title_and_an_option` keeps the child.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, cast

import pytest

from app.mirror.apart import SqlChildren
from app.mirror.prepare_apart import Statement
from app.mirror.schema_only import Passed, Prepared
from app.recipes.core.walk import texts
from app.recipes.usecases.check import check_value
from tests.recipes.support import month
from tests.recipes.viz_support import EVERY_KEY

pytestmark = [pytest.mark.inv("INV-09"), pytest.mark.cap("CAP-DASH-OPTIONS-SAFE")]

MARKUP = [
    "<img src=x onerror=alert(1)>",
    "<script>alert(1)</script>",
    "</div><svg/onload=alert(1)>",
    "<!--",
    "&lt;script&gt;",
    "&#60;script&#62;",
    "&#x3c;script&#x3e;",
    "javascript:alert(1)",
    "JAVASCRIPT:alert(1)",
]
URL_ANYWHERE = ["image://http://example.org/x.png", "Image://x"]
URL_IN_OPTIONS = ["url(http://example.org/x.svg#a)", "URL(x)"]
KEY_PAYLOADS = ["<img src=x>", "&#60;", "image://x"]


DEEP = {"steps": [{"sql": "x", "bql": "y"}], "sql": "z", "inner": {"steps": {"0": {"sql": "w"}}}}
"""Open-map text holding a step's words at depth: text like any other (S2503 V2); and a step whose `sql` key is not its
`kind`'s (the shared step `odd`), text too (S2503 R2-F3)."""


def every_place() -> dict[str, Any]:
    doc = month()
    doc["steps"] = [
        {"id": "shared", "kind": "sql", "sql": "SELECT 1 AS n"},
        {"id": "beans", "kind": "bql", "bql": "SELECT account"},
        {"id": "deep", "kind": "ledger", "ledger": {"measure": "flow", **copy.deepcopy(DEEP)}},
        {"id": "odd", "kind": "ledger", "ledger": {"measure": "flow"}, "sql": "SELECT 2"},
    ]
    doc["params"].append(
        {"name": "day", "label": "Day", "type": "date", "default": {"$gen": "civil_date", **copy.deepcopy(DEEP)}}
    )
    widget = doc["widgets"][0]
    widgets: list[dict[str, Any]] = []
    for n, viz in enumerate(EVERY_KEY.values()):
        one = copy.deepcopy(widget)
        one["id"] = f"w{n}"
        one["visualization"] = copy.deepcopy(viz)
        one["helpText"] = "Help"
        one["description"] = "Note"
        one["params"] = [{"name": "n", "label": "N", "type": "number", "default": 5}]
        one["steps"].append(
            {"id": "top", "kind": "fn", "fn": "limit", "inputs": ["main"], "args": {"n": 5, **copy.deepcopy(DEEP)}}
        )
        widgets.append(one)
    seeds = json.loads((Path(__file__).parent / "v03_chart_options.json").read_text("utf-8"))
    for n, seed in enumerate(cast("list[dict[str, Any]]", seeds)):
        one = copy.deepcopy(widget)
        one["id"] = f"c{n}"
        one["visualization"] = {"type": "chart", "chartType": seed["chartType"], "options": seed["options"]}
        widgets.append(one)
    doc["widgets"] = widgets
    return doc


def code_places(doc: dict[str, Any]) -> frozenset[tuple[str | int, ...]]:
    """The places of the code the spec leaves out: each step of the dashboard's and each widget's step list whose
    `kind` is `sql` or `bql`, at its own key of that name."""
    lists: list[tuple[tuple[str | int, ...], Any]] = [(("steps",), doc.get("steps", []))]
    lists += [(("widgets", i, "steps"), w.get("steps", [])) for i, w in enumerate(doc["widgets"])]
    return frozenset(
        (*at, j, step["kind"]) for at, steps in lists for j, step in enumerate(steps) if step["kind"] in ("sql", "bql")
    )


CODE: frozenset[tuple[str | int, ...]] = code_places(every_place())


def _code(place: tuple[str | int, ...]) -> bool:
    return place in CODE


def _in_options(place: tuple[str | int, ...]) -> bool:
    return len(place) >= 4 and place[0] == "widgets" and place[2] == "visualization" and place[3] == "options"


def places() -> Iterator[tuple[tuple[str | int, ...], bool]]:
    """Each text place: a value's place, or a key's (its object's place and the key). `schemaVersion` is left out: a
    document without it is not read at all (stage 1)."""
    for place, text, is_key in texts(every_place(), keys=True):
        if is_key and not place and text == "schemaVersion":
            continue
        yield ((*place, text) if is_key else tuple(place)), is_key


def focus(base: dict[str, Any], place: tuple[str | int, ...]) -> tuple[dict[str, Any], tuple[str | int, ...]]:
    """A copy of `base` holding only the widget `place` is in (the first one for a place outside the widgets), and
    `place` in it: each check reads one widget, so the whole population is checked in seconds."""
    doc = copy.deepcopy(base)
    if len(place) >= 2 and place[0] == "widgets" and isinstance(place[1], int):
        doc["widgets"] = [doc["widgets"][place[1]]]
        return doc, ("widgets", 0, *place[2:])
    doc["widgets"] = doc["widgets"][:1]
    return doc, place


def _set(doc: Any, place: tuple[str | int, ...], value: str) -> None:
    node = doc
    for part in place[:-1]:
        node = node[part]
    node[place[-1]] = value


def _rename(doc: Any, place: tuple[str | int, ...], key: str, new: str) -> None:
    node = doc
    for part in place:
        node = node[part]
    obj = cast("dict[str, Any]", node)
    items = [(new if k == key else k, v) for k, v in obj.items()]
    obj.clear()
    obj.update(items)


def has(doc: dict[str, Any], code: str, at: tuple[str | int, ...]) -> bool:
    return any(one.code.value == code and one.at == at for one in check_value(doc).issues)


@pytest.fixture
def no_sql_child(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every SQL statement answered as one that prepares, with no child process started (the module's docstring)."""

    def answers(statements: Sequence[Statement], children: SqlChildren | None = None) -> list[Prepared]:
        del children
        return [Passed(sql, ()) for sql, _ in statements]

    monkeypatch.setattr("app.recipes.usecases.stage6.prepare_apart", answers)


def test_the_population() -> None:
    """The counts of what the walk finds (a change of the fixtures changes them, on purpose)."""
    values = [p for p, is_key in places() if not is_key]
    keys = [p for p, is_key in places() if is_key]
    widgets = len(every_place()["widgets"])
    assert widgets == 32  # the six visualizations and v0.3's 26 seed charts
    assert len([p for p in values if _code(p)]) == widgets + 2  # each widget's sql step, the shared sql and bql steps
    assert len([p for p in values if not _code(p)]) == 780  # the step `odd` adds its id, kind, measure and sql
    assert len([p for p in values if _in_options(p)]) == 321
    assert len(keys) == 1516  # every key but the document's `schemaVersion`


@pytest.mark.usefixtures("no_sql_child")
def test_every_text_value_with_markup_is_refused_at_its_place() -> None:
    base = every_place()
    missed: list[tuple[tuple[str | int, ...], str]] = []
    tried = 0
    for place, is_key in places():
        if is_key or _code(place):
            continue
        for payload in [MARKUP[n % len(MARKUP)] for n in (len(place), len(place) + 3)] + URL_ANYWHERE[:1]:
            doc, at = focus(base, place)
            _set(doc, at, payload)
            tried += 1
            code = "URL_IN_OPTION" if payload in URL_ANYWHERE else "MARKUP"
            if not has(doc, code, at):
                missed.append((place, payload))
    assert tried == 3 * 780
    assert missed == []


def test_every_markup_payload_is_refused_in_a_title_and_an_option() -> None:
    title: tuple[str | int, ...] = ("widgets", 0, "title")
    option: tuple[str | int, ...] = ("widgets", 6, "visualization", "options", "series", 0, "name")
    base = every_place()
    for payload in MARKUP:
        for place in (title, option):
            doc, at = focus(base, place)
            _set(doc, at, payload)
            assert has(doc, "MARKUP", at), (place, payload)
    for payload in URL_ANYWHERE:
        doc, at = focus(base, title)
        _set(doc, at, payload)
        assert has(doc, "URL_IN_OPTION", at)


@pytest.mark.usefixtures("no_sql_child")
def test_url_is_refused_at_every_option_place_and_passes_outside() -> None:
    base = every_place()
    missed: list[tuple[str | int, ...]] = []
    for place, is_key in places():
        if is_key or _code(place):
            continue
        doc, at = focus(base, place)
        _set(doc, at, URL_IN_OPTIONS[len(place) % 2])
        if has(doc, "URL_IN_OPTION", at) != _in_options(place):
            missed.append(place)
    assert missed == []


@pytest.mark.usefixtures("no_sql_child")
def test_every_key_with_markup_is_refused_at_its_place() -> None:
    base = every_place()
    missed: list[tuple[str | int, ...]] = []
    for place, is_key in places():
        if not is_key:
            continue
        payload = KEY_PAYLOADS[len(place) % len(KEY_PAYLOADS)]
        doc, at = focus(base, place)
        *holder, key = at
        _rename(doc, tuple(holder), cast("str", key), payload)
        code = "URL_IN_OPTION" if payload.startswith("image") else "MARKUP"
        if not has(doc, code, (*holder, payload)):
            missed.append(place)
    assert missed == []
