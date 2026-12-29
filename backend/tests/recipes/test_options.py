"""A chart's `options`: the allow-list (B-core B.6, B.1 "Visualizations"; S2503, BC5).

Spec: B.6: "`options` keys are an allow-list schema (axes, grid, legend, series, tooltip, title, color, dataZoom,
calendar, visualMap, radar, graphic without images); unknown keys are refused in format 3"; "URLs: refused only in
option fields the renderer could fetch (ECharts `graphic` images, `symbol`, rich-text `backgroundColor` and `image`,
and any `url(`)". B.1: "a series may set its own `type` for a combined chart (bar and line), but the first series may
not contradict `chartType`"; "`{{theme.…}}` (colour fields only)". B.1's count limits: options are counted as the rest
of a visualization. `v03_chart_options.json` is the `options` of every chart of v0.3's twelve shipped dashboards (26),
copied from v0.3's seeds as they are.
"""

from __future__ import annotations

import json
import types
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal, TypeAliasType, Union, cast, get_args, get_origin

import pytest
from pydantic import BaseModel

from app.recipes.format.options import COLOUR_PLACES, ChartOptions, Colour
from app.recipes.usecases.check import check_text
from tests.recipes.support import errors, found, month, text_of

pytestmark = [pytest.mark.cap("CAP-DASH-OPTIONS-SAFE"), pytest.mark.cap("CAP-DASH-SCHEMA")]

V03: list[dict[str, Any]] = json.loads((Path(__file__).parent / "v03_chart_options.json").read_text("utf-8"))
OPTIONS = "/widgets/0/visualization/options"


def chart(options: object, chart_type: str = "bar") -> dict[str, Any]:
    doc = month()
    doc["widgets"][0]["visualization"] = {"type": "chart", "chartType": chart_type, "options": options}
    return doc


def test_the_fixture_is_v03s_26_charts() -> None:
    assert len(V03) == 26
    assert len({(c["dashboard"], c["widget"]) for c in V03}) == 26


@pytest.mark.parametrize("seed", V03, ids=lambda c: f"{c['dashboard']}/{c['widget']}")
def test_every_option_of_v03s_seed_charts_is_read(seed: dict[str, Any]) -> None:
    assert errors(chart(seed["options"], seed["chartType"])) == []


def test_a_sankey_links_colour_may_be_its_source_target_or_gradient() -> None:
    """ECharts' own words for a sankey link's colour (the gallery's sankey uses `gradient`), beside B.1's colours."""
    for word in ("source", "target", "gradient"):
        assert errors(chart({"series": [{"type": "sankey", "lineStyle": {"color": word}}]}, "sankey")) == []
    bad = chart({"series": [{"type": "sankey", "lineStyle": {"color": "gradients"}}]}, "sankey")
    assert errors(bad) == [("BAD_VALUE", f"{OPTIONS}/series/0/lineStyle/color")]


@pytest.mark.parametrize("word", ["source", "target", "gradient"])
def test_the_sankey_words_are_a_sankey_series_links_only(word: str) -> None:
    """V3, V4: nowhere else, not in another colour field, not on another series' or an axis' line."""
    assert errors(chart({"series": [{"type": "bar", "itemStyle": {"color": word}}]})) == [
        ("BAD_VALUE", f"{OPTIONS}/series/0/itemStyle/color")
    ]
    assert errors(chart({"color": [word]})) == [("BAD_VALUE", f"{OPTIONS}/color/0")]
    assert errors(chart({"xAxis": {"axisLine": {"lineStyle": {"color": word}}}})) == [
        ("BAD_VALUE", f"{OPTIONS}/xAxis/axisLine/lineStyle/color")
    ]
    assert errors(chart({"series": [{"type": "line", "lineStyle": {"color": word}}]}, "line")) == [
        ("BAD_VALUE", f"{OPTIONS}/series/0/lineStyle")
    ]
    assert errors(chart({"series": [{"lineStyle": {"color": word}}]})) == [
        ("BAD_VALUE", f"{OPTIONS}/series/0/lineStyle")
    ]


def test_a_series_of_an_unknown_type_is_one_issue_whatever_its_line_holds() -> None:
    options: dict[str, Any] = {
        "series": [{"type": "pi", "lineStyle": {"color": "gradient"}, "axisLine": {"lineStyle": {"color": []}}}]
    }
    assert errors(chart(options)) == [("BAD_VALUE", f"{OPTIONS}/series/0/type")]


LEFT_OUT: list[tuple[dict[str, Any], str, str]] = [
    ({"toolbox": {}}, "", "toolbox"),
    ({"polar": {}}, "", "polar"),
    ({"angleAxis": {}}, "", "angleAxis"),
    ({"backgroundColor": "#fff"}, "", "backgroundColor"),
    ({"textStyle": {}}, "", "textStyle"),
    ({"tooltip": {"formatter": "{b}"}}, "/tooltip", "formatter"),
    ({"tooltip": {"extraCssText": "color: red"}}, "/tooltip", "extraCssText"),
    ({"tooltip": {"className": "x"}}, "/tooltip", "className"),
    ({"series": [{"type": "bar", "label": {"rich": {}}}]}, "/series/0/label", "rich"),
    ({"series": [{"type": "bar", "itemStyle": {"image": "x.png"}}]}, "/series/0/itemStyle", "image"),
    ({"series": [{"type": "bar", "decal": {}}]}, "/series/0", "decal"),
    ({"graphic": [{"type": "text", "style": {"image": "x.png"}}]}, "/graphic/0/style", "image"),
    ({"legend": {"icon": "circle"}}, "/legend", "icon"),
]
"""Keys left out of the allow-list on purpose (the module's docstring of `app.recipes.format.options`)."""


@pytest.mark.parametrize(("options", "place", "key"), LEFT_OUT)
def test_a_key_off_the_list_is_unknown_at_any_depth(options: object, place: str, key: str) -> None:
    assert errors(chart(options)) == [("UNKNOWN_KEY", f"{OPTIONS}{place}/{key}")]


def test_an_unknown_key_gets_its_near_miss() -> None:
    options: dict[str, Any] = {"series": [{"type": "bar", "itemStyl": {}}]}
    checked = check_text(text_of(chart(options)))
    (one,) = checked.issues
    assert (one.code.value, one.path, one.suggestion) == ("UNKNOWN_KEY", f"{OPTIONS}/series/0/itemStyl", "itemStyle")


def test_a_graphic_is_text_a_shape_or_a_line_never_an_image() -> None:
    for kind in ("text", "rect", "circle", "line"):
        assert errors(chart({"graphic": [{"type": kind, "left": 10, "style": {"text": "Hi", "fill": "#fff"}}]})) == []
    assert errors(chart({"graphic": [{"type": "image"}]})) == [("BAD_VALUE", f"{OPTIONS}/graphic/0/type")]


def test_options_are_an_object_and_series_a_list() -> None:
    assert errors(chart([])) == [("BAD_VALUE", OPTIONS)]
    assert errors(chart({"series": {"type": "bar"}})) == [("BAD_VALUE", f"{OPTIONS}/series")]


# -- the first series against chartType --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("chart_type", "series"),
    [("bar", "bar"), ("line", "line"), ("area", "line"), ("calendar", "heatmap"), ("pie", "pie"), ("radar", "radar")],
)
def test_the_first_series_agrees_with_the_chart_type(chart_type: str, series: str) -> None:
    assert errors(chart({"series": [{"type": series}]}, chart_type)) == []


@pytest.mark.parametrize(("chart_type", "series"), [("bar", "line"), ("area", "area"), ("calendar", "bar")])
def test_a_first_series_that_contradicts_the_chart_type_is_refused(chart_type: str, series: str) -> None:
    """One issue at the first series' `type`: stage 4's against the chart, or, for `area` (no ECharts series type),
    stage 2's, which stage 4 then leaves alone."""
    assert errors(chart({"series": [{"type": series}]}, chart_type)) == [("BAD_VALUE", f"{OPTIONS}/series/0/type")]


def test_later_series_and_a_series_without_type_are_not_judged() -> None:
    assert errors(chart({"series": [{"type": "bar"}, {"type": "line"}]}, "bar")) == []
    assert errors(chart({"series": [{"name": "Income"}, {"type": "line"}]}, "bar")) == []


def test_the_contradiction_names_what_the_first_series_should_be() -> None:
    (one,) = check_text(text_of(chart({"series": [{"type": "line"}]}, "bar"))).issues
    assert one.args["rule"] == 'the first series of a "bar" chart has the type "bar"'


# -- tokens and colours ------------------------------------------------------------------------------------------------


def test_a_colour_field_takes_a_theme_token_and_another_field_takes_none() -> None:
    good = {"series": [{"type": "bar", "itemStyle": {"color": "{{theme.brand}}"}}], "color": ["{{theme.brand}}"]}
    assert errors(chart(good)) == []
    bad = {"series": [{"type": "bar", "name": "{{theme.brand}}", "label": {"formatter": "{{params.year}}"}}]}
    assert errors(chart(bad)) == [
        ("BAD_VALUE", f"{OPTIONS}/series/0/name"),
        ("BAD_VALUE", f"{OPTIONS}/series/0/label/formatter"),
    ]


def test_echarts_own_placeholders_are_text() -> None:
    options = {"series": [{"type": "pie", "label": {"formatter": "{b}\n{d}%"}, "detail": {"formatter": "{value}%"}}]}
    assert errors(chart(options, "pie")) == []


def test_a_theme_token_outside_a_colour_field_is_one_issue() -> None:
    """V5: stage 2's, with its rule; stage 3 judges a theme name only at a colour place."""
    options = {"series": [{"type": "bar", "name": "{{theme.brnad}}", "stack": "{{theme.brand}}"}]}
    checked = check_text(text_of(chart(options)))
    assert [(i.code.value, i.path) for i in checked.issues] == [
        ("BAD_VALUE", f"{OPTIONS}/series/0/name"),
        ("BAD_VALUE", f"{OPTIONS}/series/0/stack"),
    ]


COLOUR_CHECK = get_args(Colour)[1]
"""What makes a text a `Colour`: its validator."""


def colour_places(ann: object, at: tuple[str, ...] = ()) -> Iterator[tuple[str, ...]]:
    """Each place under `ann` whose value the models type `Colour`, a list's items written `*`, a tuple's position its
    index."""
    if isinstance(ann, TypeAliasType):
        yield from colour_places(cast("object", ann.__value__), at)
    elif get_origin(ann) is list:
        yield from colour_places(get_args(ann)[0], (*at, "*"))
    elif get_origin(ann) is tuple:  # a fixed position: its index
        for i, member in enumerate(get_args(ann)):
            yield from colour_places(member, (*at, str(i)))
    elif get_origin(ann) in (Union, types.UnionType):
        for member in get_args(ann):
            yield from colour_places(member, at)
    elif get_origin(ann) is Annotated:
        head, *metadata = get_args(ann)
        yield from [at] if COLOUR_CHECK in metadata else colour_places(head, at)
    elif isinstance(ann, type) and issubclass(ann, BaseModel):
        for name, field in ann.model_fields.items():
            here = (*at, name)
            yield from [here] if COLOUR_CHECK in field.metadata else colour_places(field.annotation, here)


def test_the_colour_places_are_the_models_colour_fields() -> None:
    """The places stage 3 reads a theme name at are the models' colour fields (derived here, written out there;
    never read from a key's name)."""
    assert frozenset(colour_places(ChartOptions)) == COLOUR_PLACES
    shown = {"/".join(place) for place in COLOUR_PLACES}
    assert len(shown) == 37
    assert {
        "color/*",
        "series/*/itemStyle/color",
        "series/*/lineStyle/color",
        "series/*/axisLine/lineStyle/color",
        "series/*/axisLine/lineStyle/color/*/1",
        "visualMap/inRange/color/*",
        "graphic/*/style/fill",
        "graphic/*/style/stroke",
        "series/*/levels/*/itemStyle/borderColor",
    } <= shown
    assert not {"series/*/name", "series/*/symbol", "title/text", "legend/data/*"} & shown


def text_depths(ann: object, depth: int = 0) -> Iterator[int]:
    """How far below `options` each place that may hold a text stands. A model that holds itself, or a type this walk
    does not know, fails (`RecursionError`, the assertion)."""
    if isinstance(ann, TypeAliasType):
        yield from text_depths(cast("object", ann.__value__), depth)
    elif get_origin(ann) in (list, tuple):
        for member in get_args(ann):
            yield from text_depths(member, depth + 1)
    elif get_origin(ann) in (Union, types.UnionType):
        for member in get_args(ann):
            yield from text_depths(member, depth)
    elif get_origin(ann) is Annotated:
        yield from text_depths(get_args(ann)[0], depth)
    elif get_origin(ann) is Literal:
        yield depth
    elif isinstance(ann, type) and issubclass(ann, BaseModel):
        assert ann.model_config.get("extra") == "forbid", ann  # no key of the file's own choosing
        for field in ann.model_fields.values():
            yield from text_depths(field.annotation, depth + 1)
    elif ann is str:
        yield depth
    else:
        assert ann in (int, float, bool, type(None), Decimal), ann


def test_no_text_the_allow_list_takes_stands_shallower_than_six_parts() -> None:
    """S2509's question: `scan._in_options` starts at four parts (`widgets/<i>/visualization/options`), and no text the
    allow-list takes stands there or at five, so a deeper start would accept nothing more. A new key that takes a text
    directly (`"grid": "…"`) changes that and fails here."""
    depths = list(text_depths(ChartOptions))
    assert len(depths) > 100
    assert 4 + min(depths) == 6


def test_an_unknown_theme_colour_in_options_is_an_unknown_name() -> None:
    options = {"series": [{"type": "bar", "itemStyle": {"color": "{{theme.brnad}}"}}]}
    checked = check_text(text_of(chart(options)))
    assert [(i.code.value, i.path, i.suggestion) for i in checked.issues] == [
        ("UNKNOWN_NAME", f"{OPTIONS}/series/0/itemStyle/color", "brand")
    ]


@pytest.mark.parametrize(
    ("options", "at"),
    [
        ({"color": ["red", "{{theme.brnad}}"]}, "color/1"),
        ({"visualMap": {"inRange": {"color": ["{{theme.brnad}}"]}}}, "visualMap/inRange/color/0"),
        ({"series": [{"type": "gauge", "axisLine": {"lineStyle": {"color": [[1, "{{theme.brnad}}"]]}}}]},
         "series/0/axisLine/lineStyle/color/0/1"),
        ({"series": [{"type": "sankey", "lineStyle": {"color": "{{theme.brnad}}"}}]}, "series/0/lineStyle/color"),
        ({"graphic": [{"type": "rect", "style": {"stroke": "{{theme.brnad}}"}}]}, "graphic/0/style/stroke"),
    ],
)  # fmt: skip
def test_a_theme_colours_name_is_judged_at_every_colour_place(options: dict[str, Any], at: str) -> None:
    chart_type = options["series"][0]["type"] if "series" in options else "bar"
    checked = check_text(text_of(chart(options, chart_type)))
    assert [(i.code.value, i.path) for i in checked.issues] == [("UNKNOWN_NAME", f"{OPTIONS}/{at}")]


def test_a_colour_in_options_meets_the_grammar() -> None:
    options = {"series": [{"type": "bar", "itemStyle": {"color": "url(#a)"}}]}
    assert ("BAD_VALUE", f"{OPTIONS}/series/0/itemStyle/color") in errors(chart(options))


def test_a_gauges_colour_bands_are_colour_stops() -> None:
    stops = [[0.3, "{{theme.valence.bad}}"], [1, "#00ff00"]]
    options = {"series": [{"type": "gauge", "axisLine": {"lineStyle": {"color": stops, "width": 8}}}]}
    assert errors(chart(options, "gauge")) == []
    bad = {"series": [{"type": "gauge", "axisLine": {"lineStyle": {"color": [[0.3, "url(x)"]]}}}]}
    assert errors(chart(bad, "gauge")) != []


@pytest.mark.parametrize(
    ("band", "ats"),
    [
        (["red", 0.3], ["0/0", "0/1"]),
        (["red", "blue"], ["0/0"]),
        ([0.3, 0.5], ["0/1"]),
        (["{{theme.brand}}", 0.5], ["0/0", "0/1"]),
        ([True, "red"], ["0/0"]),
        (["0.3", "red"], ["0/0"]),
        ([0.3], ["0"]),
        ([0.3, "red", "blue"], ["0"]),
    ],
)
def test_R2_F1_a_gauge_band_is_up_to_then_colour(band: list[Any], ats: list[str]) -> None:
    """B-core B.1 "Colours" and the schema: a gauge's band is `[up to, colour]`, a number then a colour, each in its
    own slot (S2503 verifier round 2, R2-F1: each slot was typed number or colour). The colour setting itself is also
    named (a text colour is its other form), as every union's branches are at their own places."""
    options = {"series": [{"type": "gauge", "axisLine": {"lineStyle": {"color": [band]}}}]}
    place = f"{OPTIONS}/series/0/axisLine/lineStyle/color"
    assert errors(chart(options, "gauge")) == [("BAD_VALUE", place)] + [("BAD_VALUE", f"{place}/{at}") for at in ats]


def test_R2_F1_a_gauge_band_is_a_pair_in_the_schema() -> None:
    schema = ChartOptions.model_json_schema()
    gauge = schema["$defs"]["GaugeLineStyle"]["properties"]["color"]["anyOf"]
    (bands,) = [arm for arm in gauge if arm.get("type") == "array"]
    assert bands["items"]["prefixItems"][0] == {"$ref": "#/$defs/Number"}
    assert schema["$defs"]["Number"] == {"type": "number"}
    assert bands["items"]["prefixItems"][1]["type"] == "string"
    assert (bands["items"]["minItems"], bands["items"]["maxItems"]) == (2, 2)


def test_colour_bands_are_a_gauge_series_axis_lines_only() -> None:
    """V4: not on another series' axis line, an axis' line, a split line or a series' line."""
    stops = [[1, "red"]]
    assert errors(chart({"series": [{"type": "bar", "axisLine": {"lineStyle": {"color": stops}}}]})) == [
        ("BAD_VALUE", f"{OPTIONS}/series/0/axisLine")
    ]
    for place in ({"xAxis": {"axisLine": {"lineStyle": {"color": stops}}}},
                  {"radar": {"splitLine": {"lineStyle": {"color": stops}}}}):  # fmt: skip
        assert errors(chart(place)) != []
    assert errors(chart({"series": [{"type": "line", "lineStyle": {"color": stops}}]}, "line")) == [
        ("BAD_VALUE", f"{OPTIONS}/series/0/lineStyle/color")
    ]
    assert errors(chart({"series": [{"type": "gauge", "axisLine": {"lineStyle": {"color": "red"}}}]}, "gauge")) == []


# -- closed values -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("weight", ["normal", "bold", "bolder", "lighter", 600, 1, 1000])
def test_a_font_weight_is_a_word_or_a_number(weight: object) -> None:
    assert errors(chart({"title": {"textStyle": {"fontWeight": weight}}})) == []


@pytest.mark.parametrize(
    "weight", ["bold;mask-image:image-set('x' 1x)", "Bold", "600", "", 0, 1001, 600.5, "bold ", "var(--w)"]
)
def test_a_font_weight_is_nothing_else(weight: object) -> None:
    """V6: a font weight reaches CSS; free text there was a way to style outside the chart."""
    for options, at in (
        ({"title": {"textStyle": {"fontWeight": weight}}}, "title/textStyle/fontWeight"),
        ({"series": [{"type": "bar", "label": {"fontWeight": weight}}]}, "series/0/label/fontWeight"),
        ({"graphic": [{"type": "text", "style": {"fontWeight": weight}}]}, "graphic/0/style/fontWeight"),
    ):
        assert errors(chart(options)) == [("BAD_VALUE", f"{OPTIONS}/{at}")]


@pytest.mark.parametrize(
    "symbol",
    ["circle", "emptyCircle", "rect", "roundRect", "triangle", "diamond", "pin", "arrow", "none", "path://M0 0L1 1Z"],
)
def test_a_symbol_is_echarts_own_or_a_path(symbol: str) -> None:
    assert errors(chart({"series": [{"type": "line", "symbol": symbol}]}, "line")) == []


@pytest.mark.parametrize("symbol", ["image://x.png", "Circle", "star", "", "path://", "path://M0 0 url(x)", "emoji"])
def test_a_symbol_is_nothing_else(symbol: str) -> None:
    """RT L2: an allow-list of shapes, never a blocklist of `image://`."""
    assert ("BAD_VALUE", f"{OPTIONS}/series/0/symbol") in errors(
        chart({"series": [{"type": "line", "symbol": symbol}]}, "line")
    )


# -- counted -----------------------------------------------------------------------------------------------------------


def test_options_are_counted_as_the_rest_of_a_visualization() -> None:
    at_limit = chart({"series": [{"type": "bar"}] * 200})
    assert [c for c, _ in found(at_limit) if c == "TOO_MANY"] == []
    over = chart({"series": [{"type": "bar"}] * 201})
    assert found(over) == [("TOO_MANY", f"{OPTIONS}/series")]
