"""A colour setting's grammar (B-core B.1 "Colours"; B.6: "CSS-bound strings pass only their strict grammars, never a
blocklist"; **[TR-T29]**; S2503, BC5).

A colour is one of, as B.1 writes them: `#rgb`, `#rrggbb` or `#rrggbbaa`; `rgb()` or `rgba()` of three numbers, all
plain or all percentages, and an optional alpha; `hsl()` or `hsla()` of a plain hue, two percentages and an optional
alpha; an alpha is a number or a percentage; arguments are separated by commas, with spaces around them allowed
(CSS Color 4's legacy comma form, S2503's reading of B.1's "numbers only", V7); a CSS named colour (CSS Color 4's
list, and `transparent`), in lower case as the list writes them; or one whole `{{theme.<name>}}` token
(`app.recipes.core.tokens`), whose name stage 3 checks against the catalog (`app.recipes.core.references`). Nothing
else: no unit (`deg`, `px`), no `var()`, no `url()`, no gradient, no space-separated form, no other letter case.
Nothing is guessed or converted: v0.3's own colour words (`amber`, B.2 M16) are refused here and mapped by the upgrader
(BC3a, T8). Every pattern is linear: no two adjacent parts can match the same character.

The format's colour settings (`iconColor`, a status colour) and every colour field of a chart's options are typed
`app.recipes.format.options.Colour`, which reads them by this grammar, so stage 2 refuses a value outside it at its
place. This module is the pure grammar (the slice's core takes no pydantic).
"""

from __future__ import annotations

import re
from typing import Final

from app.recipes.core.tokens import theme_name

__all__ = ["COLOUR_RULE", "NAMED", "colour_rule", "contrast"]

COLOUR_RULE: Final = (
    "a colour is #rgb, #rrggbb, #rrggbbaa, rgb() or rgba() of numbers or of percentages, hsl() or hsla() of a hue"
    " and two percentages, a CSS colour name in lower case, or one {{theme.…}} token"
)
_HEX: Final = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})")
_NUMBER: Final = r"-?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)"
_PLAIN: Final = "[ ]*" + _NUMBER + "[ ]*"
_PERCENT: Final = "[ ]*" + _NUMBER + "%[ ]*"
_ALPHA: Final = "(?:,[ ]*" + _NUMBER + "%?[ ]*)?"
_FUNCTION: Final = re.compile(
    rf"rgba?\((?:{_PLAIN},{_PLAIN},{_PLAIN}|{_PERCENT},{_PERCENT},{_PERCENT}){_ALPHA}\)"
    rf"|hsla?\({_PLAIN},{_PERCENT},{_PERCENT}{_ALPHA}\)"
)
NAMED: Final = frozenset(
    {
        "aliceblue", "antiquewhite", "aqua", "aquamarine", "azure", "beige", "bisque", "black", "blanchedalmond",
        "blue", "blueviolet", "brown", "burlywood", "cadetblue", "chartreuse", "chocolate", "coral", "cornflowerblue",
        "cornsilk", "crimson", "cyan", "darkblue", "darkcyan", "darkgoldenrod", "darkgray", "darkgreen", "darkgrey",
        "darkkhaki", "darkmagenta", "darkolivegreen", "darkorange", "darkorchid", "darkred", "darksalmon",
        "darkseagreen", "darkslateblue", "darkslategray", "darkslategrey", "darkturquoise", "darkviolet", "deeppink",
        "deepskyblue", "dimgray", "dimgrey", "dodgerblue", "firebrick", "floralwhite", "forestgreen", "fuchsia",
        "gainsboro", "ghostwhite", "gold", "goldenrod", "gray", "green", "greenyellow", "grey", "honeydew", "hotpink",
        "indianred", "indigo", "ivory", "khaki", "lavender", "lavenderblush", "lawngreen", "lemonchiffon", "lightblue",
        "lightcoral", "lightcyan", "lightgoldenrodyellow", "lightgray", "lightgreen", "lightgrey", "lightpink",
        "lightsalmon", "lightseagreen", "lightskyblue", "lightslategray", "lightslategrey", "lightsteelblue",
        "lightyellow", "lime", "limegreen", "linen", "magenta", "maroon", "mediumaquamarine", "mediumblue",
        "mediumorchid", "mediumpurple", "mediumseagreen", "mediumslateblue", "mediumspringgreen", "mediumturquoise",
        "mediumvioletred", "midnightblue", "mintcream", "mistyrose", "moccasin", "navajowhite", "navy", "oldlace",
        "olive", "olivedrab", "orange", "orangered", "orchid", "palegoldenrod", "palegreen", "paleturquoise",
        "palevioletred", "papayawhip", "peachpuff", "peru", "pink", "plum", "powderblue", "purple", "rebeccapurple",
        "red", "rosybrown", "royalblue", "saddlebrown", "salmon", "sandybrown", "seagreen", "seashell", "sienna",
        "silver", "skyblue", "slateblue", "slategray", "slategrey", "snow", "springgreen", "steelblue", "tan", "teal",
        "thistle", "tomato", "transparent", "turquoise", "violet", "wheat", "white", "whitesmoke", "yellow",
        "yellowgreen",
    }
)  # fmt: skip
"""CSS Color 4's named colours (148) and `transparent`."""


def colour_rule(text: str) -> str | None:
    """None when `text` is a colour by the grammar (the module's docstring), else the rule it breaks."""
    if text in NAMED or _HEX.fullmatch(text) or _FUNCTION.fullmatch(text) or theme_name(text) is not None:
        return None
    return COLOUR_RULE


_OPAQUE: Final = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})")


def contrast(one: str, other: str) -> float | None:
    """WCAG 2's contrast ratio of two colours, 1 to 21; None unless both are written `#rgb` or `#rrggbb` (a colour
    written another way is not judged: this only feeds a note, S2513)."""
    if _OPAQUE.fullmatch(one) is None or _OPAQUE.fullmatch(other) is None:
        return None
    low, high = sorted((_luminance(one), _luminance(other)))
    return (high + 0.05) / (low + 0.05)


def _luminance(colour: str) -> float:
    digits = colour[1:] if len(colour) == 7 else "".join(c * 2 for c in colour[1:])
    parts = [int(digits[i : i + 2], 16) for i in (0, 2, 4)]
    # sRGB's curve; its straight part ends at 0.04045 of 255, so at 10
    red, green, blue = (p / 255 / 12.92 if p <= 10 else ((p / 255 + 0.055) / 1.055) ** 2.4 for p in parts)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue
