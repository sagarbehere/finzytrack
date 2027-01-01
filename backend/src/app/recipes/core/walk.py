"""A walk over a parsed recipe's texts that carries its place without copying it per value (S2500 fix round 3, V3-F2).

`texts(value)` answers every string value inside `value` in the document's order, each with its place as a **live**
list of parts (keys and list indexes) from `value`: the one list the walk grows and shrinks as it goes down and up, so
a value costs no copy of its place, whatever its depth. A caller that keeps a place copies it (`tuple(place)`), and
does so only for a text it has something to say about. With `keys=True` it also answers each object key, with the
place of the object holding it. The walk is iterative, one iterator per open container: the depth is bounded before
any stage walks a value (`app.recipes.usecases.check`).
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import cast

__all__ = ["texts"]

type Part = str | int


def _children(node: object) -> Iterator[tuple[Part, object]] | None:
    if isinstance(node, dict):
        return iter(cast("dict[str, object]", node).items())
    if isinstance(node, list):
        return enumerate(cast("list[object]", node))
    return None


def texts(value: object, *, keys: bool = False, start: Sequence[Part] = ()) -> Iterator[tuple[list[Part], str, bool]]:
    """Each string in `value` as `(place, text, is_key)`, in the document's order (the module's docstring); `start`, the
    place of `value` itself."""
    place: list[Part] = list(start)
    if isinstance(value, str):
        yield place, value, False
        return
    first = _children(value)
    if first is None:
        return
    stack = [first]
    while stack:
        nxt = next(stack[-1], None)
        if nxt is None:
            stack.pop()
            if stack:  # the container just left had its part on the place
                place.pop()
            continue
        part, child = nxt
        if keys and isinstance(part, str):
            yield place, part, True
        if isinstance(child, str):
            place.append(part)
            yield place, child, False
            place.pop()
            continue
        inner = _children(child)
        if inner is not None:
            place.append(part)
            stack.append(inner)
