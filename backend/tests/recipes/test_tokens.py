"""The one grammar of a recipe's `{{…}}` token (B-core B.1 "Templates"; S2503 V8: one home, `app.recipes.core.tokens`).

Spec: B.1: a token is `{{…}}`; a colour setting may be one whole `{{theme.…}}` token. The token's pattern is written
once; every reader (stage 3, the colour grammar, the options' texts, the catalog's arguments and their rule) takes it
from there, so the readers cannot drift apart.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from app.recipes.core.tokens import TOKEN, inner, theme_name

pytestmark = pytest.mark.cap("CAP-DASH-VALIDATION")

RECIPES = Path(__file__).resolve().parents[2] / "src" / "app" / "recipes"


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("{{theme.brand}}", "brand"),
        ("{{ theme.valence.good }}", "valence.good"),
        ("{{theme.a b}}", "a b"),
        ("{{theme.}}", None),
        ("{{ theme. }}", None),
        ("{{theme}}", None),
        ("{{params.x}}", None),
        ("{{theme.brand}}80", None),
        ("x{{theme.brand}}", None),
        ("{{theme.brand}}{{theme.baseline}}", None),
        ("{{theme.{x}}}", None),
    ],
)
def test_a_theme_name_is_read_from_one_whole_token(text: str, name: str | None) -> None:
    assert theme_name(text) == name


def test_a_token_is_braces_around_text_without_a_brace() -> None:
    assert [inner(m.group()) for m in TOKEN.finditer("{{ a }} {{b}} {{{c}}} {{d")] == ["a", "b", "c"]


def test_the_token_pattern_is_written_once() -> None:
    """No text of the recipes package but `core/tokens.py` spells the token's pattern (an escaped `{{`)."""
    spelled = [
        f"{path.relative_to(RECIPES)}:{node.lineno}"
        for path in sorted(RECIPES.rglob("*.py"))
        if path.name != "tokens.py" or path.parent.name != "core"
        for node in ast.walk(ast.parse(path.read_text("utf-8")))
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and "\\{\\{" in node.value
    ]
    assert spelled == []
