"""A dashboard colour theme, version 1, as models (B-core B.9; v0.3's `dashboard_theme_schemas.py`; S2513, BC18).

v0.3's keys, now closed and strict as the recipe's are: an unknown key, a missing one and a wrong value are located
issues. Each role has a colour for the light and the dark mode, by B.1's grammar (`app.recipes.core.colours`). A
theme's own colours (`brand`, `baseline`, `valence`, `categorical`) are colours, never a `{{theme.…}}` token, and a
named series or an account's pin is a colour or one token of those, never of another series: so no theme can name
itself in a circle. `version` is the theme's own number (a shipped one's, held by the manifest), not a format's.

`theme_advice` gives the notes: a category colour whose contrast with the card it is drawn on is under 3 to 1 (WCAG
1.4.11), in the window's own card colours.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Annotated, Final, Literal, cast

from pydantic import AfterValidator, BaseModel, Field

from app.recipes.core.colours import colour_rule, contrast
from app.recipes.core.issues import Code, Issue, issue
from app.recipes.core.tokens import theme_name
from app.recipes.format.v3 import ID_PATTERN

__all__ = ["CARD", "Theme", "theme_advice"]

CARD: Final = (("light", "#ffffff"), ("dark", "#171a24"))
"""The card's background in each mode: `--card` of `frontend/src/app/theme.css` (a test holds them equal)."""
MIN_CONTRAST: Final = 3.0
CATEGORIES: Final = 12
OWN_RULE: Final = "a theme's own colour is a colour, never a {{theme.…}} token"
BASE_RULE: Final = "a series or an account names one of brand, baseline, valence and categorical.0 to categorical.11"
_BASE: Final = ("brand", "brand.muted", "baseline", "valence.good", "valence.warn", "valence.bad", "valence.complete")


def _own(text: str) -> str:
    if theme_name(text) is not None:
        raise ValueError(OWN_RULE)
    return _any(text)


def _any(text: str) -> str:
    if (rule := colour_rule(text)) is not None:
        raise ValueError(rule)
    return text


def _named(text: str) -> str:
    name = theme_name(_any(text))
    if name is not None and name not in _BASE and name not in [f"categorical.{n}" for n in range(CATEGORIES)]:
        raise ValueError(BASE_RULE)
    return text


Own = Annotated[str, AfterValidator(_own)]
Named = Annotated[str, AfterValidator(_named)]
Text = Annotated[str, Field(min_length=1)]
Share = Annotated[float, Field(ge=0, le=1)]  # not money: an opacity, a share of a budget or of lightness


class _Part(BaseModel, extra="forbid", strict=True, frozen=True):
    """A closed part of a theme."""


class ModeColour(_Part, frozen=True):
    light: Own
    dark: Own


class Palette(_Part, frozen=True):
    light: Annotated[list[Own], Field(min_length=CATEGORIES, max_length=CATEGORIES)]
    dark: Annotated[list[Own], Field(min_length=CATEGORIES, max_length=CATEGORIES)]


class Valence(_Part, frozen=True):
    good: ModeColour
    warn: ModeColour
    bad: ModeColour
    complete: ModeColour


class Thresholds(_Part, frozen=True):
    warnAt: Share | None = None


class Stickiness(_Part, frozen=True):
    hierarchical: Literal["family-depth"] | None = None
    flat: Literal["hash"] | None = None
    depthLightenStep: Share | None = None


class Overflow(_Part, frozen=True):
    mode: Literal["lightness-cycle"] | None = None
    lightenStep: Share | None = None


class States(_Part, frozen=True):
    hoverLighten: Share | None = None
    muteOpacity: Share | None = None
    selectedLighten: Share | None = None


class Tints(_Part, frozen=True):
    heatmapAlpha: Share | None = None


class Theme(_Part, frozen=True):
    """A colour theme (the module's docstring)."""

    id: Annotated[str, Field(pattern=ID_PATTERN)]
    name: Text
    description: str | None = None
    version: Annotated[int, Field(ge=1)] | None = None
    readme: str | None = None
    brand: ModeColour
    baseline: ModeColour
    valence: Valence
    categorical: Palette
    series: dict[str, Named] | None = None
    accountPins: dict[str, Named] | None = None
    thresholds: Thresholds | None = None
    stickiness: Stickiness | None = None
    overflow: Overflow | None = None
    states: States | None = None
    tints: Tints | None = None


def theme_advice(theme: Mapping[str, object], add: Callable[[Issue], None]) -> None:
    """One `LOW_CONTRAST` note per category colour hard to see on a card."""
    palette = theme.get("categorical")
    for mode, card in CARD:
        colours = cast("dict[str, object]", palette).get(mode) if isinstance(palette, dict) else None
        for n, colour in enumerate(cast("list[object]", colours) if isinstance(colours, list) else []):
            ratio = contrast(colour, card) if isinstance(colour, str) else None
            if ratio is not None and ratio < MIN_CONTRAST:
                add(issue(Code.LOW_CONTRAST, ("categorical", mode, n), mode=mode, ratio=f"{ratio:.1f}"))
