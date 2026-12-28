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
from pathlib import Path
from typing import Any

import pytest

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


def test_an_unknown_theme_colour_in_options_is_an_unknown_name() -> None:
    options = {"series": [{"type": "bar", "itemStyle": {"color": "{{theme.brnad}}"}}]}
    checked = check_text(text_of(chart(options)))
    assert [(i.code.value, i.path, i.suggestion) for i in checked.issues] == [
        ("UNKNOWN_NAME", f"{OPTIONS}/series/0/itemStyle/color", "brand")
    ]


def test_a_colour_in_options_meets_the_grammar() -> None:
    options = {"series": [{"type": "bar", "itemStyle": {"color": "url(#a)"}}]}
    assert ("BAD_VALUE", f"{OPTIONS}/series/0/itemStyle/color") in errors(chart(options))


def test_a_gauges_colour_bands_are_colour_stops() -> None:
    stops = [[0.3, "{{theme.valence.bad}}"], [1, "#00ff00"]]
    options = {"series": [{"type": "gauge", "axisLine": {"lineStyle": {"color": stops, "width": 8}}}]}
    assert errors(chart(options, "gauge")) == []
    bad = {"series": [{"type": "gauge", "axisLine": {"lineStyle": {"color": [[0.3, "url(x)"]]}}}]}
    assert errors(chart(bad, "gauge")) != []


# -- counted -----------------------------------------------------------------------------------------------------------


def test_options_are_counted_as_the_rest_of_a_visualization() -> None:
    at_limit = chart({"series": [{"type": "bar"}] * 200})
    assert [c for c, _ in found(at_limit) if c == "TOO_MANY"] == []
    over = chart({"series": [{"type": "bar"}] * 201})
    assert found(over) == [("TOO_MANY", f"{OPTIONS}/series")]
