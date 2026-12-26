"""Where some values and keys of a JSON text start, by their JSON Pointers (B-core B.3: "the issue's place for a person
is the widget, step and line"; S2500).

`places(text, paths)` reads a text that `json.loads` has already accepted and answers, for each pointer asked for, the
line and column (1-based, in characters) where its value starts, and where its key starts (an unknown key's issue
points at the key). **Its work is bounded by the text and the pointers asked for** (S2500 fix round 2, RT-H1 / V2-F2):
one pass over the text, following only the paths the pointers name (a tree of their parts), so no pointer is built for
a value nobody asked about and a long key is read once, never once per value under it. A pointer that names nothing in
the text (a cut part, `issues.cut`) is answered by its nearest ancestor that does. It is iterative and never re-judges
the syntax: on a text that is not JSON its answer is undefined.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal

__all__ = ["Places", "parts_of", "places"]

_WS = frozenset(" \t\r\n")


def parts_of(path: str) -> list[str]:
    """A JSON Pointer's parts, unescaped (`~1` is `/`, `~0` is `~`); "" has none."""
    return [p.replace("~1", "/").replace("~0", "~") for p in path.split("/")[1:]] if path else []


@dataclass(slots=True)
class _Node:
    children: dict[str, _Node] = field(default_factory=dict[str, "_Node"])


@dataclass(slots=True)
class Places:
    """Each asked pointer's start, as `(line, column)`: of its value, and of its key when it is an object member."""

    values: dict[str, tuple[int, int]] = field(default_factory=dict[str, tuple[int, int]])
    keys: dict[str, tuple[int, int]] = field(default_factory=dict[str, tuple[int, int]])

    def at(self, path: str, *, key: bool = False) -> tuple[int, int] | None:
        """The place of `path`'s key (when asked and found) or value; else of its nearest ancestor found."""
        probe = path
        while True:
            found = (self.keys.get(probe) if key and probe == path else None) or self.values.get(probe)
            if found is not None or not probe:
                return found
            probe = probe[: probe.rfind("/")]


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

    def skip_string(self) -> int:
        """Moves past a string at the cursor (its opening quote); answers where it started."""
        start = self.i
        self.advance()
        while self.text[self.i] != '"':
            if self.text[self.i] == "\\":
                self.advance()
            self.advance()
        self.advance()
        return start

    def read_string(self) -> str:
        start = self.skip_string()
        decoded: str = json.loads(self.text[start : self.i], parse_float=Decimal)  # a key: a string, never a number
        return decoded

    def skip_scalar(self) -> None:
        if self.peek() == '"':
            self.skip_string()
            return
        while self.i < len(self.text) and self.text[self.i] not in _WS and self.text[self.i] not in ",]}":
            self.advance()


def _tree(paths: Iterable[str]) -> _Node:
    root = _Node()
    for path in paths:
        node = root
        for part in parts_of(path):
            node = node.children.setdefault(part, _Node())
    return root


type _Frame = tuple[str, _Node | None, str, list[int]]
"""An open object or list: its pointer, its node in the tree (None when no asked path runs through it), "o" or "a",
and the next index of a list."""


def places(text: str, paths: Iterable[str]) -> Places:
    """The starts of `paths` (values and keys) in `text` (the module's docstring)."""
    out = Places()
    cur = _Cursor(text)
    stack: list[_Frame] = []
    cur.skip_ws()
    _value(cur, "", _tree(paths), out, stack)
    while stack:
        path, node, kind, counter = stack[-1]
        cur.skip_ws()
        if cur.peek() == ",":
            cur.advance()
            cur.skip_ws()
        if cur.peek() in "]}":
            cur.advance()
            stack.pop()
            continue
        child: _Node | None = None
        child_path = ""
        if kind == "o":
            key_place = cur.here()
            if node is None:
                cur.skip_string()
            else:
                key = cur.read_string()
                child = node.children.get(key)
                if child is not None:
                    child_path = path + "/" + key.replace("~", "~0").replace("/", "~1")
                    out.keys[child_path] = key_place
            cur.skip_ws()
            cur.advance()  # the colon
            cur.skip_ws()
        else:
            if node is not None:
                child = node.children.get(str(counter[0]))
                child_path = f"{path}/{counter[0]}"
            counter[0] += 1
        _value(cur, child_path, child, out, stack)
    return out


def _value(cur: _Cursor, path: str, node: _Node | None, out: Places, stack: list[_Frame]) -> None:
    if node is not None:
        out.values[path] = cur.here()
    ch = cur.peek()
    if ch in "{[":
        cur.advance()
        followed = node if node is not None and node.children else None
        stack.append((path, followed, "o" if ch == "{" else "a", [0]))
    else:
        cur.skip_scalar()
