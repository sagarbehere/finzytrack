"""A colour setting's grammar (B-core B.1 "Colours"; B.6; S2503, BC5).

Spec: B.1: "a colour field holds a theme token or a CSS colour by a strict grammar (`#rgb`, `#rrggbb`, `#rrggbbaa`,
`rgb()`/`rgba()`/`hsl()`/`hsla()` with numbers only, or a CSS named colour) … Nothing else reaches CSS." B.6:
"CSS-bound strings (`area`, `gap`, `rowHeight`, colours) pass only their strict grammars, never a blocklist."
"""

from __future__ import annotations

from typing import Any

import pytest

from app.recipes.core.colours import NAMED, colour_rule
from tests.recipes.support import errors, month

pytestmark = [pytest.mark.cap("CAP-DASH-OPTIONS-SAFE"), pytest.mark.cap("CAP-DASH-SCHEMA")]

GOOD = [
    "#abc",
    "#AABBCC",
    "#aabbcc80",
    "rgb(1,2,3)",
    "rgba(156,163,175,0.3)",
    "rgb( 10 , 20 , 30 )",
    "hsl(120, 50%, 50%)",
    "hsla(120,50%,50%,.5)",
    "rgb(10%,20%,30%)",
    "rgba(10%, 20%, 30%, 0.5)",
    "rgba(1,2,3,50%)",
    "hsl(-30,0%,100%)",
    "red",
    "rebeccapurple",
    "transparent",
    "{{theme.brand}}",
    "{{ theme.valence.good }}",
]
BAD = [
    "",
    "#ab",
    "#abcd",
    "#abcde",
    "#gggggg",
    "rgb(1,2)",
    "rgb(1,2,3,4,5)",
    "rgb(1 2 3)",
    "rgb(var(--x),2,3)",
    "rgb(1px,2,3)",
    "hsl(120deg,50%,50%)",
    "hsl(1,2,3)",
    "hsl(1%,2%,3%)",
    "hsl(1,2%,3)",
    "rgb(1%,2,3)",
    "rgb(1,2%,3)",
    "rgb(1,2,3%)",
    "rgba(1,2,3,)",
    "source",
    "target",
    "gradient",
    "RGB(1,2,3)",
    "url(#a)",
    "url(http://example.org/x.svg#a)",
    "Red",
    "amber",
    "currentcolor",
    "red;background:url(x)",
    " red",
    "{{theme.brand}}80",
    "{{theme.brand}}{{theme.baseline}}",
    "{{params.colour}}",
    "{{theme.}}",
    "{{ theme. }}",
    "{{theme}}",
    "linear-gradient(red, blue)",
]


@pytest.mark.parametrize("text", GOOD)
def test_a_colour_by_the_grammar_is_read(text: str) -> None:
    assert colour_rule(text) is None


@pytest.mark.parametrize("text", BAD)
def test_anything_else_is_not_a_colour(text: str) -> None:
    assert colour_rule(text) is not None


def test_the_named_colours_are_css_colour_4s_and_transparent() -> None:
    assert len(NAMED) == 149
    assert {"aqua", "cyan", "fuchsia", "magenta", "gray", "grey", "rebeccapurple", "transparent"} <= NAMED
    assert all(name == name.lower() and name.isalpha() for name in NAMED)


def kpi(colour: str) -> dict[str, Any]:
    doc = month()
    doc["widgets"][0]["visualization"]["iconColor"] = colour
    return doc


def bar(colours: dict[str, str]) -> dict[str, Any]:
    doc = month()
    doc["widgets"][0]["visualization"] = {"type": "budget-progress", "colors": colours}
    return doc


@pytest.mark.parametrize("text", GOOD)
def test_the_formats_colour_settings_take_a_colour(text: str) -> None:
    assert errors(kpi(text)) == []
    assert ("BAD_VALUE", "/widgets/0/visualization/colors/over") not in errors(bar({"over": text}))


@pytest.mark.parametrize("text", [t for t in BAD if t])
def test_the_formats_colour_settings_refuse_anything_else(text: str) -> None:
    assert ("BAD_VALUE", "/widgets/0/visualization/iconColor") in errors(kpi(text))
    assert ("BAD_VALUE", "/widgets/0/visualization/colors/over") in errors(bar({"over": text}))


def test_one_issue_for_a_wrong_colour() -> None:
    assert errors(kpi("{{params.colour}}")) == [("BAD_VALUE", "/widgets/0/visualization/iconColor")]
