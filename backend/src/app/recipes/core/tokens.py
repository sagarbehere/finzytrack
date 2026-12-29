"""The one grammar of a recipe's `{{…}}` token (B-core B.1 "Templates"; S2500; one home since S2503 V8).

A token is `{{`, text holding no brace, `}}`. No brace inside keeps every use linear: each place that starts `{{` is
tried in constant steps, and a whole-text match reads the text once (a lazy `.*?` tried every later place, quadratic on
`{{{{…` with no `}}`, S2500 V1-F1; a lazy name before optional spaces backtracked quadratically on `{{theme.a` and many
spaces, S2503 V1). What a token means is read from its inner text with its outer spaces taken off (`{{ theme.brand }}`
is `theme.brand`), by the stage that judges it: stage 3 for parameters, periods and theme colours
(`app.recipes.core.references`), the colour grammar for a colour setting (`app.recipes.core.colours`), the options
allow-list for an option's text (`app.recipes.format.options`), the catalog's arguments for an argument's form
(`app.recipes.catalog.args`).
"""

from __future__ import annotations

import re
from typing import Final

__all__ = ["THEME", "TOKEN", "TOKEN_PATTERN", "inner", "param_name", "theme_name"]

TOKEN_PATTERN: Final = r"\{\{[^{}]*\}\}"  # noqa: S105 (a pattern, not a secret)
"""The token's pattern, as text: a JSON schema's `pattern` takes it (`app.recipes.catalog.args`)."""
TOKEN: Final = re.compile(TOKEN_PATTERN)
_PARAM: Final = re.compile(r"^params\.([^:]+)(?::.+)?$")
THEME: Final = "theme."
"""A theme colour token's prefix: `{{theme.<name>}}`."""


def inner(token: str) -> str:
    """What a token (a whole `TOKEN` match) says: its inner text without its outer spaces."""
    return token[2:-2].strip()


def param_name(said: str) -> str | None:
    """The parameter a token's inner text names (`params.<name>` or `params.<name>:<format>`), else None."""
    match = _PARAM.match(said)
    return None if match is None else match.group(1)


def theme_name(text: str) -> str | None:
    """The theme colour's name when `text` is one whole `{{theme.<name>}}` token with a name, else None."""
    if TOKEN.fullmatch(text) is None:
        return None
    said = inner(text)
    name = said.removeprefix(THEME)
    return name if name != said and name else None
