"""A chart's `options`: the allow-list of the ECharts keys Finzytrack draws (B-core B.6, B.1 "Visualizations"; S2503,
BC5).

A chart's `options` is a closed, strict model, every object in it too: a key outside the list is `UNKNOWN_KEY` with
its near-miss, wherever it stands, so nothing reaches ECharts that this file does not name (B.6: "`options` keys are
an allow-list schema"; v0.3 passed the object on as written, `RecipeChart.vue`). **What the list holds** is stated,
never inferred: the top-level keys B.6 names (`xAxis` and `yAxis` for its "axes": none of the twelve chart types
draws a polar, single or parallel axis), and inside them the keys v0.3's twelve shipped dashboards use (their 26
charts, 170 key paths, written out in `backend/tests/recipes/test_options.py`) with their siblings of the same kind
(a position's four sides, a text style's size and weight). A key a user needs and the list lacks is added on request
(refuse first, PROCESS.md §3.1).

**What is left out on purpose**, each a way ECharts could fetch or style outside the chart (B.6): every `image` key
(rich text, pattern fills, `graphic` images), rich text (`rich`), `extraCssText` and `className`, a tooltip's
`formatter` (an HTML tooltip; the renderer formats values itself, B.6), `toolbox` (its save-as-image), `backgroundColor`
objects. A `graphic` element is a text, a rectangle, a circle or a line, never an image.

**Values:** a colour field is a `Colour` (B.1's grammar or one `{{theme.…}}` token, `app.recipes.core.colours`; the
format's own colour settings are typed with it too, `app.recipes.format.viz`), and
the schema says which fields are colours; every other text is `OptionText`, which holds no `{{…}}` token (B.1 names
no token place in options but the colours; ECharts' own `{b}`, `{d}%` and `{value}` are text). Every text also meets
INV-09's scan (stage 6, `app.recipes.core.scan`). The first series' `type` against `chartType` is stage 4's
(`series_type`, `app.recipes.usecases.stage4`), a theme token's name stage 3's (`app.recipes.core.references`). Lists
hold at most `MAX_ENTRIES` entries (B.1's count limits).
"""

from __future__ import annotations

import re
from typing import Annotated, Final, Literal, get_args

from pydantic import AfterValidator, BaseModel, Field, Strict, ValidationInfo, WithJsonSchema, field_validator

from app.recipes.core.colours import colour_rule
from app.recipes.core.limits import MAX_ENTRIES
from app.recipes.core.tokens import TOKEN
from app.recipes.format.apart import apart

__all__ = [
    "COLOUR_PLACES",
    "ChartOptions",
    "Colour",
    "OptionText",
    "SeriesType",
    "series_type",
]

OPTION_TEXT_RULE: Final = "a chart setting holds no {{…}} token (a colour may be one {{theme.…}} token)"


def _colour(text: str) -> str:
    if (rule := colour_rule(text)) is not None:
        raise ValueError(rule)
    return text


Colour = Annotated[str, AfterValidator(_colour)]
"""A colour setting: B.1's grammar or one `{{theme.…}}` token (`app.recipes.core.colours`)."""


def _no_token(text: str) -> str:
    if TOKEN.search(text):
        raise ValueError(OPTION_TEXT_RULE)
    return text


OptionText = Annotated[str, AfterValidator(_no_token)]
"""A text ECharts reads (a position such as `3%` or `center`, a name, a formatter template): no `{{…}}` token."""
type Number = float  # not money: a chart's settings
"""A JSON number, whole or not (strict: an int is a number, a bool or a text is not); not money: a chart's settings
(sizes, angles, opacity)."""
type Size = Number | OptionText
"""A number, or a text ECharts reads as one (`50%`, `auto`, `center`)."""
type Sizes = Size | Annotated[list[Size], Field(max_length=MAX_ENTRIES)]
type Texts = Annotated[list[OptionText], Field(max_length=MAX_ENTRIES)]
type Colours = Annotated[list[Colour], Field(max_length=MAX_ENTRIES)]
ColourStop = Annotated[tuple[Annotated[Number, Strict()], Annotated[Colour, Strict()]], Strict(False)]
"""A gauge's band: `[up to, colour]`, a number then a colour, each in its own slot (S2503 R2-F1; the schema's
`prefixItems`). The pair is read from a JSON list (`Strict(False)` on the pair only; each slot stays strict)."""
FontWeight = Literal["normal", "bold", "bolder", "lighter"] | Annotated[int, Field(ge=1, le=1000)]
"""A font weight: CSS's four words or a number from 1 to 1000, nothing else (S2503 V6: a free text reached CSS)."""
SYMBOLS: Final = ("circle", "emptyCircle", "rect", "roundRect", "triangle", "diamond", "pin", "arrow", "none")
"""ECharts' built-in symbols (and `emptyCircle`, its line series' default)."""
_PATH: Final = re.compile(r"path://[MmZzLlHhVvCcSsQqTtAa0-9eE.,+\- ]+")
"""An SVG path's data, by its letters and numbers: one character class, so the match is linear."""


def _symbol(text: str) -> str:
    if text not in SYMBOLS and _PATH.fullmatch(text) is None:
        raise ValueError("a symbol is one of " + ", ".join(SYMBOLS) + ", or path:// and an SVG path")
    return text


Symbol = Annotated[
    str,
    AfterValidator(_symbol),
    WithJsonSchema({"anyOf": [{"enum": list(SYMBOLS)}, {"type": "string", "pattern": f"^{_PATH.pattern}$"}]}),
]
"""A series' symbol: an allow-list of ECharts' own shapes and `path://` drawings (S2503 RT L2; `image://` is never
one)."""


class _Closed(BaseModel, extra="forbid", strict=True, frozen=True):
    pass


class _Place(_Closed, frozen=True):
    left: Size | None = None
    right: Size | None = None
    top: Size | None = None
    bottom: Size | None = None


class TextStyle(_Closed, frozen=True):
    color: Colour | None = None
    fontSize: Number | None = None
    fontWeight: FontWeight | None = None


class _Stroke(_Closed, frozen=True):
    """A line's settings but its colour."""

    width: Number | None = None
    type: OptionText | None = None
    opacity: Number | None = None
    curveness: Number | None = None


class LineStyle(_Stroke, frozen=True):
    color: Colour | None = None


SankeyColour = Literal["source", "target", "gradient"]
SANKEY_RULE: Final = 'the colours "source", "target" and "gradient" are a sankey series\' only'


class SeriesLineStyle(_Stroke, frozen=True):
    """A series' line, or a sankey series' links, which also take ECharts' `source`, `target` or `gradient` (only a
    series whose `type` is `sankey`: `Series`)."""

    color: Colour | SankeyColour | None = None


class GaugeLineStyle(_Stroke, frozen=True):
    """A gauge's axis line: a colour, or its bands (only a series whose `type` is `gauge`: `Series`)."""

    color: Colour | Annotated[list[ColourStop], Field(max_length=MAX_ENTRIES)] | None = None


GAUGE_RULE: Final = "colour bands are a gauge series' only"


class ItemStyle(_Closed, frozen=True):
    color: Colour | None = None
    borderColor: Colour | None = None
    borderWidth: Number | None = None
    borderRadius: Number | Annotated[list[Number], Field(max_length=4)] | None = None
    gapWidth: Number | None = None
    opacity: Number | None = None


class AreaStyle(_Closed, frozen=True):
    color: Colour | None = None
    opacity: Number | None = None


class Label(TextStyle, frozen=True):
    show: bool | None = None
    position: OptionText | Annotated[list[Size], Field(max_length=2)] | None = None
    formatter: OptionText | None = None
    rotate: Number | OptionText | None = None
    distance: Number | None = None
    padding: Number | Annotated[list[Number], Field(max_length=4)] | None = None
    silent: bool | None = None
    minAngle: Number | None = None
    minShowLabelAngle: Number | None = None
    overflow: OptionText | None = None
    width: Number | None = None
    interval: int | OptionText | None = None


class Line(_Closed, frozen=True):
    show: bool | None = None
    length: Size | None = None
    lineStyle: LineStyle | None = None


class GaugeLine(_Closed, frozen=True):
    show: bool | None = None
    length: Size | None = None
    lineStyle: GaugeLineStyle | None = None


class Shown(_Closed, frozen=True):
    show: bool | None = None


class LabelLine(_Closed, frozen=True):
    show: bool | None = None
    length: Number | None = None
    length2: Number | None = None


class Emphasis(_Closed, frozen=True):
    focus: OptionText | None = None
    label: Label | None = None
    itemStyle: ItemStyle | None = None


class Encode(_Closed, frozen=True):
    """Which frame columns a series reads."""

    x: OptionText | Texts | None = None
    y: OptionText | Texts | None = None
    itemName: OptionText | None = None
    value: OptionText | Texts | None = None


class Level(_Closed, frozen=True):
    """A ring of a sunburst or a depth of a treemap."""

    r: Size | None = None
    r0: Size | None = None
    itemStyle: ItemStyle | None = None
    label: Label | None = None
    upperLabel: Shown | None = None


class Pointer(_Closed, frozen=True):
    show: bool | None = None
    length: Size | None = None
    width: Number | None = None


class Detail(TextStyle, frozen=True):
    formatter: OptionText | None = None
    offsetCenter: Annotated[list[Size], Field(max_length=2)] | None = None
    valueAnimation: bool | None = None
    show: bool | None = None


SeriesType = Literal[
    "bar", "line", "pie", "scatter", "treemap", "funnel", "gauge", "heatmap", "sankey", "radar", "sunburst"
]


class Series(_Place, frozen=True):
    """One series; the keys of every series type Finzytrack draws (ECharts reads those its type has)."""

    type: SeriesType | None = None
    name: OptionText | None = None
    encode: Encode | None = None
    stack: OptionText | None = None
    smooth: bool | Number | None = None
    showSymbol: bool | None = None
    symbol: Symbol | None = None
    symbolSize: Number | Annotated[list[Number], Field(max_length=2)] | None = None
    barGap: Size | None = None
    barWidth: Size | None = None
    barMaxWidth: Size | None = None
    itemStyle: ItemStyle | None = None
    lineStyle: SeriesLineStyle | None = None
    areaStyle: AreaStyle | None = None
    label: Label | None = None
    labelLine: LabelLine | None = None
    upperLabel: Shown | None = None
    emphasis: Emphasis | None = None
    radius: Sizes | None = None
    center: Annotated[list[Size], Field(max_length=2)] | None = None
    roseType: bool | OptionText | None = None
    levels: Annotated[list[Level], Field(max_length=MAX_ENTRIES), apart(Level, entries=True)] | None = None
    breadcrumb: Shown | None = None
    roam: bool | OptionText | None = None
    sort: OptionText | None = None
    gap: Number | None = None
    min: Number | None = None
    max: Number | None = None
    startAngle: Number | None = None
    endAngle: Number | None = None
    pointer: Pointer | None = None
    detail: Detail | None = None
    title: Shown | None = None
    axisLabel: Label | None = None
    axisLine: GaugeLine | None = None
    axisTick: Shown | None = None
    splitLine: Line | None = None
    coordinateSystem: OptionText | None = None
    nodeAlign: OptionText | None = None

    # A series' `type` is read first (its fields' order), so these see it; when the `type` is wrong it is its own one
    # issue and these say nothing.
    @field_validator("lineStyle")
    @classmethod
    def _sankey_words(cls, value: SeriesLineStyle | None, info: ValidationInfo) -> SeriesLineStyle | None:
        if value is not None and value.color in get_args(SankeyColour) and info.data.get("type", "sankey") != "sankey":
            raise ValueError(SANKEY_RULE)
        return value

    @field_validator("axisLine")
    @classmethod
    def _gauge_bands(cls, value: GaugeLine | None, info: ValidationInfo) -> GaugeLine | None:
        bands = value is not None and value.lineStyle is not None and isinstance(value.lineStyle.color, list)
        if bands and info.data.get("type", "gauge") != "gauge":
            raise ValueError(GAUGE_RULE)
        return value


class Axis(_Closed, frozen=True):
    type: Literal["category", "value", "time", "log"] | None = None
    show: bool | None = None
    name: OptionText | None = None
    scale: bool | None = None
    min: Number | OptionText | None = None
    max: Number | OptionText | None = None
    inverse: bool | None = None
    boundaryGap: bool | Annotated[list[Size], Field(max_length=2)] | None = None
    axisLabel: Label | None = None
    axisLine: Line | None = None
    axisTick: Shown | None = None
    splitLine: Line | None = None


class Grid(_Place, frozen=True):
    containLabel: bool | None = None


class Legend(_Place, frozen=True):
    show: bool | None = None
    data: Texts | None = None
    itemGap: Number | None = None
    orient: Literal["horizontal", "vertical"] | None = None
    textStyle: TextStyle | None = None


class Tooltip(_Closed, frozen=True):
    show: bool | None = None
    trigger: Literal["item", "axis", "none"] | None = None
    triggerOn: Literal["mousemove", "click", "mousemove|click", "none"] | None = None


class Title(_Place, frozen=True):
    show: bool | None = None
    text: OptionText | None = None
    subtext: OptionText | None = None
    textStyle: TextStyle | None = None
    subtextStyle: TextStyle | None = None


class DataZoom(_Place, frozen=True):
    type: Literal["inside", "slider"] | None = None
    height: Size | None = None
    start: Number | None = None
    end: Number | None = None
    moveOnMouseMove: bool | OptionText | None = None
    moveOnMouseWheel: bool | OptionText | None = None
    zoomOnMouseWheel: bool | OptionText | None = None


class CalendarLabel(TextStyle, frozen=True):
    show: bool | None = None
    firstDay: int | None = None


class Calendar(_Place, frozen=True):
    range: int | OptionText | Annotated[list[OptionText], Field(max_length=2)] | None = None
    cellSize: Sizes | None = None
    orient: Literal["horizontal", "vertical"] | None = None
    dayLabel: CalendarLabel | None = None
    monthLabel: CalendarLabel | None = None
    yearLabel: CalendarLabel | None = None
    itemStyle: ItemStyle | None = None


class InRange(_Closed, frozen=True):
    color: Colours | None = None


class VisualMap(_Place, frozen=True):
    type: Literal["continuous", "piecewise"] | None = None
    show: bool | None = None
    min: Number | None = None
    max: Number | None = None
    calculable: bool | None = None
    orient: Literal["horizontal", "vertical"] | None = None
    inRange: InRange | None = None


class RadarName(TextStyle, frozen=True):
    show: bool | None = None


class Radar(_Closed, frozen=True):
    shape: Literal["polygon", "circle"] | None = None
    splitNumber: int | None = None
    center: Annotated[list[Size], Field(max_length=2)] | None = None
    radius: Sizes | None = None
    axisName: RadarName | None = None
    axisLine: Line | None = None
    splitLine: Line | None = None
    splitArea: Shown | None = None


class GraphicStyle(_Closed, frozen=True):
    text: OptionText | None = None
    fill: Colour | None = None
    stroke: Colour | None = None
    lineWidth: Number | None = None
    fontSize: Number | None = None
    fontWeight: FontWeight | None = None


class GraphicShape(_Closed, frozen=True):
    x: Number | None = None
    y: Number | None = None
    width: Number | None = None
    height: Number | None = None
    r: Number | None = None
    cx: Number | None = None
    cy: Number | None = None
    x1: Number | None = None
    y1: Number | None = None
    x2: Number | None = None
    y2: Number | None = None


class Graphic(_Place, frozen=True):
    """A drawn element: text, a rectangle, a circle or a line, never an image (B.6)."""

    type: Literal["text", "rect", "circle", "line"]
    z: int | None = None
    silent: bool | None = None
    style: GraphicStyle | None = None
    shape: GraphicShape | None = None


class ChartOptions(_Closed, frozen=True):
    """The ECharts options a chart may set (the module's docstring)."""

    xAxis: Axis | None = None
    yAxis: Axis | None = None
    grid: Grid | None = None
    legend: Legend | None = None
    series: Annotated[list[Series], Field(max_length=MAX_ENTRIES), apart(Series, entries=True)] | None = None
    tooltip: Tooltip | None = None
    title: Title | None = None
    color: Colours | None = None
    dataZoom: Annotated[list[DataZoom], Field(max_length=MAX_ENTRIES), apart(DataZoom, entries=True)] | None = None
    calendar: Calendar | None = None
    visualMap: VisualMap | None = None
    radar: Radar | None = None
    graphic: Annotated[list[Graphic], Field(max_length=MAX_ENTRIES), apart(Graphic, entries=True)] | None = None


def series_type(chart_type: str) -> str:
    """The `type` a chart's first series has (B.1: "the first series may not contradict `chartType`"): an area chart
    draws `line` series and a calendar a `heatmap` (as v0.3's seeds write them), every other chart type its own name."""
    match chart_type:
        case "area":
            return "line"
        case "calendar":
            return "heatmap"
        case _:
            return chart_type


COLOUR_PLACES: Final = frozenset(
    {
        ("calendar", "dayLabel", "color"),
        ("calendar", "itemStyle", "borderColor"),
        ("calendar", "itemStyle", "color"),
        ("calendar", "monthLabel", "color"),
        ("calendar", "yearLabel", "color"),
        ("color", "*"),
        ("graphic", "*", "style", "fill"),
        ("graphic", "*", "style", "stroke"),
        ("legend", "textStyle", "color"),
        ("radar", "axisLine", "lineStyle", "color"),
        ("radar", "axisName", "color"),
        ("radar", "splitLine", "lineStyle", "color"),
        ("series", "*", "areaStyle", "color"),
        ("series", "*", "axisLabel", "color"),
        ("series", "*", "axisLine", "lineStyle", "color"),
        ("series", "*", "axisLine", "lineStyle", "color", "*", "1"),
        ("series", "*", "detail", "color"),
        ("series", "*", "emphasis", "itemStyle", "borderColor"),
        ("series", "*", "emphasis", "itemStyle", "color"),
        ("series", "*", "emphasis", "label", "color"),
        ("series", "*", "itemStyle", "borderColor"),
        ("series", "*", "itemStyle", "color"),
        ("series", "*", "label", "color"),
        ("series", "*", "levels", "*", "itemStyle", "borderColor"),
        ("series", "*", "levels", "*", "itemStyle", "color"),
        ("series", "*", "levels", "*", "label", "color"),
        ("series", "*", "lineStyle", "color"),
        ("series", "*", "splitLine", "lineStyle", "color"),
        ("title", "subtextStyle", "color"),
        ("title", "textStyle", "color"),
        ("visualMap", "inRange", "color", "*"),
        ("xAxis", "axisLabel", "color"),
        ("xAxis", "axisLine", "lineStyle", "color"),
        ("xAxis", "splitLine", "lineStyle", "color"),
        ("yAxis", "axisLabel", "color"),
        ("yAxis", "axisLine", "lineStyle", "color"),
        ("yAxis", "splitLine", "lineStyle", "color"),
    }
)
"""The places of a chart's options that hold a colour, as the models above state them (a list's items written `*`, a
pair's slot its index: a gauge band's colour is `1`; `test_options.py` derives them from the models and holds the two
equal): stage 3 judges a theme colour's name only there (`app.recipes.core.references`; S2503 V5, R2-F1)."""
