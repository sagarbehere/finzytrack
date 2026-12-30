"""The canonical text of a JSON file, for the pristine rule (B-core B.10 "Pristine"; ADR-0019 as amended; the owner's
rule [OWN-PRISTINE], [OWN-THEMES]; S2505, BC4).

Two files are the same dashboard (or theme) when their canonical texts are equal. **The owner's rule**: the file is
parsed as JSON as written, before any upgrade, and only whitespace and the order of keys in an object are ignored.
- a number keeps its written text (`1.10` and `1.1` differ, so do `100`, `1e2` and `1E2`, and `0` and `-0`);
- a string is its text as parsed: escapes are decoded (`"\\u00e9"` and `"é"` are one text), nothing is normalised
  (a composed and a decomposed "é" differ); it is written back with every character past ASCII escaped, so each text
  has one spelling;
- a list keeps its order; a value keeps its type (`true` and `"true"` differ);
- an object's keys are sorted by their text (code points);
- a key written twice in one object, text that is not UTF-8 (a byte-order mark included), a value JSON does not
  have (`NaN`, `Infinity`), anything after the value, and nesting deeper than `MAX_DEPTH` make the file not
  canonical (`None`): such a file is edited, never pristine.

Pure: bytes in, text out. The caller bounds the size (the store reads at most the recipe cap).
"""

from __future__ import annotations

import json
from typing import Final, cast

__all__ = ["MAX_DEPTH", "canonical"]

MAX_DEPTH: Final = 64
"""The deepest nesting read (the checker's own bound): no shipped dashboard or theme is nearly as deep."""


class _NotCanonical(ValueError):
    """The file has no canonical text (the module's docstring)."""


class _Number:
    """A number as written."""

    __slots__ = ("text",)

    def __init__(self, text: str) -> None:
        self.text = text


def _pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    out: dict[str, object] = {}
    for key, value in pairs:
        if key in out:
            raise _NotCanonical(key)
        out[key] = value
    return out


def _constant(name: str) -> object:
    raise _NotCanonical(name)


def canonical(data: bytes) -> str | None:
    """The canonical text of `data` (the module's docstring), or None when it has none."""
    try:
        text = data.decode("utf-8")
        value = json.loads(
            text, object_pairs_hook=_pairs, parse_float=_Number, parse_int=_Number, parse_constant=_constant
        )
        out: list[str] = []
        _write(value, out)
    except (ValueError, RecursionError):  # JSONDecodeError and UnicodeDecodeError are ValueErrors
        return None
    return "".join(out)


def _write(value: object, out: list[str]) -> None:
    """Writes `value`'s canonical text into `out`, depth first, without recursion."""
    stack: list[tuple[object, int]] = [(value, 1)]
    while stack:
        node, depth = stack.pop()
        if depth > MAX_DEPTH:
            raise _NotCanonical("depth")
        if isinstance(node, _Text | _Number):
            out.append(node.text)
        elif isinstance(node, str):
            out.append(json.dumps(node))
        elif isinstance(node, dict):
            obj = cast("dict[str, object]", node)
            parts: list[tuple[object, int]] = [(_Text("{"), depth)]
            for n, key in enumerate(sorted(obj)):
                parts.append((_Text(("," if n else "") + json.dumps(key) + ":"), depth))
                parts.append((obj[key], depth + 1))
            parts.append((_Text("}"), depth))
            stack.extend(reversed(parts))
        elif isinstance(node, list):
            items = cast("list[object]", node)
            parts = [(_Text("["), depth)]
            for n, item in enumerate(items):
                if n:
                    parts.append((_Text(","), depth))
                parts.append((item, depth + 1))
            parts.append((_Text("]"), depth))
            stack.extend(reversed(parts))
        elif node is True:
            out.append("true")
        elif node is False:
            out.append("false")
        else:
            out.append("null")


class _Text:
    """A piece of the canonical text already written (a bracket, a comma, a key)."""

    __slots__ = ("text",)

    def __init__(self, text: str) -> None:
        self.text = text
