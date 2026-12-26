"""Where each value and each key of a JSON text starts, by its JSON Pointer (B-core B.3: "the issue's place for a person
is the widget, step and line"; S2500).

`places(text)` reads a text that `json.loads` has already accepted and answers, for every value, the line and column
(1-based, in characters) where it starts, and for every object key, where the key starts (an unknown key's issue points
at the key, `key=True`). It is iterative, so a deep document cannot exhaust Python's stack, and it never re-judges the
syntax: on a text that is not JSON its answer is undefined. The pointers' order of first appearance is the document's
order, which sorts issues "by their place in the file".
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal

from app.recipes.core.issues import pointer

__all__ = ["Places", "places"]

_WS = frozenset(" \t\r\n")


@dataclass(slots=True)
class Places:
    """Each pointer's start, as `(line, column)`: of its value, and of its key when it is an object member."""

    values: dict[str, tuple[int, int]] = field(default_factory=dict[str, tuple[int, int]])
    keys: dict[str, tuple[int, int]] = field(default_factory=dict[str, tuple[int, int]])
    ranks: dict[str, int] = field(default_factory=dict[str, int])

    def at(self, path: str, *, key: bool = False) -> tuple[int, int] | None:
        """The place of `path`'s key (when asked and it has one) or value; else of its nearest ancestor present."""
        probe = path
        while True:
            found = (self.keys.get(probe) if key and probe == path else None) or self.values.get(probe)
            if found is not None or not probe:
                return found
            probe = probe[: probe.rfind("/")]

    def order(self, path: str) -> int:
        """The rank of `path` (or its nearest ancestor) in the document's order."""
        probe = path
        while probe and probe not in self.ranks:
            probe = probe[: probe.rfind("/")]
        return self.ranks.get(probe, 0)


class _Cursor:
    def __init__(self, text: str) -> None:
        self.text = text
        self.i = 0
        self.line = 1
        self.col = 1

    def skip_ws(self) -> None:
        while self.i < len(self.text) and self.text[self.i] in _WS:
            self.advance()

    def advance(self) -> None:
        if self.text[self.i] == "\n":
            self.line += 1
            self.col = 1
        else:
            self.col += 1
        self.i += 1

    def here(self) -> tuple[int, int]:
        return (self.line, self.col)

    def peek(self) -> str:
        return self.text[self.i]

    def read_string(self) -> str:
        """Reads a string at the cursor (its opening quote) and answers its decoded value."""
        start = self.i
        self.advance()
        while self.text[self.i] != '"':
            if self.text[self.i] == "\\":
                self.advance()
            self.advance()
        self.advance()
        decoded: str = json.loads(self.text[start : self.i], parse_float=Decimal)  # a key: a string, never a number
        return decoded

    def skip_scalar(self) -> None:
        if self.peek() == '"':
            self.read_string()
            return
        while self.i < len(self.text) and self.text[self.i] not in _WS and self.text[self.i] not in ",]}":
            self.advance()


def places(text: str) -> Places:
    """Every value's and key's start in `text` (the module's docstring)."""
    out = Places()
    cur = _Cursor(text)
    # each frame: (path parts, kind "o"/"a", next index for an array)
    stack: list[tuple[list[str | int], str, list[int]]] = []
    cur.skip_ws()
    _value(cur, [], out, stack)
    while stack:
        parts, kind, counter = stack[-1]
        cur.skip_ws()
        ch = cur.peek()
        if ch == ",":
            cur.advance()
            cur.skip_ws()
        if cur.peek() in "]}":
            cur.advance()
            stack.pop()
            continue
        if kind == "o":
            key_place = cur.here()
            key = cur.read_string()
            child = [*parts, key]
            out.keys[pointer(*child)] = key_place
            cur.skip_ws()
            cur.advance()  # the colon
            cur.skip_ws()
        else:
            child = [*parts, counter[0]]
            counter[0] += 1
        _value(cur, child, out, stack)
    return out


def _value(
    cur: _Cursor, parts: list[str | int], out: Places, stack: list[tuple[list[str | int], str, list[int]]]
) -> None:
    path = pointer(*parts)
    out.values[path] = cur.here()
    out.ranks.setdefault(path, len(out.ranks))
    ch = cur.peek()
    if ch in "{[":
        cur.advance()
        stack.append((parts, "o" if ch == "{" else "a", [0]))
    else:
        cur.skip_scalar()
