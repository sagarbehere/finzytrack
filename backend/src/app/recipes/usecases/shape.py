"""Reading a part of a recipe with a model, each error an issue at its place (B-core B.3 stages 2 and 4; S2500, S2502).

`Reader.read(model, value, at)` validates `value` (found at `at`) with a closed, strict model and turns each of
pydantic's errors into one issue: an unknown key (`UNKNOWN_KEY`, with M15's near-miss among the keys of the model that
holds it), a missing one (`MISSING_KEY`) or a wrong value (`BAD_VALUE`, in our words). Stage 2 reads the format's own
parts with it (`app.recipes.usecases.check`), stage 4 an `fn` step's `args`, a generator and a link's query keys
(`app.recipes.usecases.stage4`). A union's branches failing at one place are one issue.

**The place of an error** is found by walking pydantic's `loc` with the model and the data together (S2502; it replaces
S2500's table of places): a part the data holds is followed; a union's branch tag (a discriminated union's `Tag`, which
differs from every key of the format) is consumed by the union it belongs to, even when the data has a key of that name
(S2500 V2-L2); any other part the data does not hold (a plain union's member label) is passed over. The model that holds
an unknown key is the one the walk reaches, so a near-miss is suggested among the right keys at any depth (a table's
column, a link inside a menu, a function's argument).
"""

from __future__ import annotations

import types
from collections.abc import Callable, Sequence
from typing import Annotated, Any, Final, Union, cast, get_args, get_origin

from pydantic import BaseModel, Discriminator, Tag, ValidationError
from pydantic_core import ErrorDetails

from app.recipes.core.issues import Code, Issue, Parts, issue
from app.recipes.core.nearmiss import near_miss
from app.recipes.core.tokens import TOKEN_PATTERN

__all__ = ["Reader", "lower"]

type Part = str | int


def lower(text: str) -> str:
    return text[:1].lower() + text[1:]


class Reader:
    """Reads parts of one document, each error an issue to `add`; `shaped` turns False at the first error."""

    def __init__(self, add: Callable[[Issue], None]) -> None:
        self.add = add
        self.shaped = True

    def read(self, model: type[BaseModel], value: object, at: Parts, *, field: str | None = None) -> None:
        """`value` (at `at`) read by `model`, or, with `field`, read as `model`'s one field of that name (a wrapper of
        a union type), each error's place walked from that field's type."""
        start: object = model if field is None else _child(model, field)
        try:
            model.model_validate(value if field is None else {field: value})
        except ValidationError as e:
            self.shaped = False
            last: tuple[Code, Parts] | None = None
            for error in e.errors(include_url=False, include_input=False):
                loc = error["loc"] if field is None else error["loc"][1:]
                one = _issue(error, loc, start, value, at)
                if (one.code, one.at) != last:
                    self.add(one)
                last = (one.code, one.at)


def _issue(error: ErrorDetails, loc: Sequence[Part], start: object, value: object, at: Parts) -> Issue:
    kind = error["type"]
    if kind == "extra_forbidden":
        parts, holder = _locate(start, value, loc, keep_last=True)
        key = str(parts[-1])
        suggestion = near_miss(key, _keys(holder)) if holder is not None else None
        return issue(Code.UNKNOWN_KEY, (*at, *parts), key=key, suggestion=suggestion)
    if kind == "missing":
        parts, _ = _locate(start, value, loc, keep_last=True)
        return issue(Code.MISSING_KEY, (*at, *parts), key=str(parts[-1]))
    parts, _ = _locate(start, value, loc, keep_last=False)
    if kind in ("step_kind", "viz_type"):  # a union picked by a key's value: the key is missing, or its value wrong
        key = "kind" if kind == "step_kind" else "type"
        node = _get(value, parts)
        if isinstance(node, dict) and key not in node:
            return issue(Code.MISSING_KEY, (*at, *parts, key), key=key)
        return issue(Code.BAD_VALUE, (*at, *parts, key), rule=error["msg"])
    return issue(Code.BAD_VALUE, (*at, *parts), rule=_rule(error, parts))


def _keys(model: type[BaseModel]) -> list[str]:
    return [field.alias or name for name, field in model.model_fields.items()]


# -- walking an error's place ------------------------------------------------------------------------------------------


def _locate(start: object, value: object, loc: Sequence[Part], *, keep_last: bool) -> tuple[list[Part], Any]:
    """The data's own parts for `loc` (the module's docstring), and the model holding the last part (or None)."""
    parts: list[Part] = []
    ann: object = start
    node: object = value
    holder: object = None
    for n, part in enumerate(loc):
        last = n == len(loc) - 1
        tagged = _tag(ann, part)
        if tagged is not None:
            ann = tagged
            continue
        ann = _resolve(ann, cast("object", node))
        if last:
            holder = ann
        if isinstance(node, dict) and isinstance(part, str) and part in cast("dict[str, object]", node):
            parts.append(part)
            node = cast("dict[str, object]", node)[part]
            ann = _child(ann, part)
        elif isinstance(node, list) and isinstance(part, int) and 0 <= part < len(cast("list[object]", node)):
            parts.append(part)
            node = cast("list[object]", node)[part]
            ann = _item(ann)
        elif last and keep_last:
            parts.append(part)
    if not loc:
        holder = _resolve(ann, cast("object", node))
    model = holder if isinstance(holder, type) and issubclass(holder, BaseModel) else None
    return parts, model


def _is_union(ann: object) -> bool:
    return get_origin(ann) in (Union, types.UnionType)


def _split(ann: object) -> tuple[object, Discriminator | None]:
    """An `Annotated` type's base and its discriminator, if any."""
    if get_origin(ann) is Annotated:
        base, *meta = get_args(ann)
        return base, next((m for m in meta if isinstance(m, Discriminator)), None)
    return ann, None


def _members(union: object) -> dict[str, object]:
    out: dict[str, object] = {}
    for member in get_args(union):
        if get_origin(member) is Annotated:
            for meta in get_args(member)[1:]:
                if isinstance(meta, Tag):
                    out[meta.tag] = member
    return out


def _tag(ann: object, part: Part) -> object | None:
    """The member of a discriminated union `ann` (perhaps optional) whose tag is `part`, or None."""
    if not isinstance(part, str):
        return None
    base, disc = _split(_optional(ann))
    if disc is None or not _is_union(base):
        return None
    return _members(base).get(part)


def _optional(ann: object) -> object:
    if _is_union(ann):
        args = [a for a in get_args(ann) if a is not types.NoneType]
        if len(args) == 1:
            return args[0]
    return ann


def _resolve(ann: object, node: object) -> object:
    """`ann` with its wrappers taken off for `node`: `Annotated`, an optional, a discriminated union (by its
    discriminator), a plain union (by the node's own type)."""
    for _ in range(MAX_WRAPS):
        base, disc = _split(_optional(ann))
        if disc is not None and _is_union(base):
            pick = disc.discriminator
            tag = pick(node) if callable(pick) else None
            ann = _members(base).get(tag) if isinstance(tag, str) else None
            continue
        if _is_union(base):
            ann = _by_node(get_args(base), node)
            continue
        if base is not ann:
            ann = base
            continue
        return ann
    return None


MAX_WRAPS: Final = 16
"""More wrappers than any type of the format has: the unwrapping always ends."""


def _by_node(args: Sequence[object], node: object) -> object:
    for arm in args:
        origin = get_origin(_split(arm)[0]) or _split(arm)[0]
        if isinstance(node, list) and origin is list:
            return arm
        if isinstance(node, dict) and (origin is dict or (isinstance(origin, type) and issubclass(origin, BaseModel))):
            return arm
    return None


def _child(ann: object, key: str) -> object:
    if isinstance(ann, type) and issubclass(ann, BaseModel):
        for name, field in ann.model_fields.items():
            if (field.alias or name) == key:
                # pydantic moves a top-level Annotated's discriminator into the field's metadata
                disc = [m for m in field.metadata if isinstance(m, Discriminator)]
                return Annotated[field.annotation, disc[0]] if disc else field.annotation
        return None
    if get_origin(ann) is dict:
        return get_args(ann)[1]
    return None


def _item(ann: object) -> object:
    return get_args(ann)[0] if get_origin(ann) is list else None


def _get(value: object, parts: Sequence[Part]) -> object:
    node = value
    for part in parts:
        if isinstance(node, dict) and isinstance(part, str):
            node = cast("dict[str, object]", node).get(part)
        elif isinstance(node, list) and isinstance(part, int) and 0 <= part < len(cast("list[object]", node)):
            node = cast("list[object]", node)[part]
        else:
            return None
    return node


# -- our words ---------------------------------------------------------------------------------------------------------


def _plain_rule(kind: str) -> str | None:
    """Our words for a wrong type (pydantic's name the rule in its own terms)."""
    match kind:
        case "string_type":
            return "it should be text"
        case "int_type" | "int_from_float":
            return "it should be a whole number"
        case "float_type":
            return "it should be a number"
        case "bool_type":
            return "it should be true or false"
        case "list_type":
            return "it should be a list"
        case "dict_type" | "model_type" | "model_attributes_type":
            return "it should be an object"
        case _:
            return None


def _rule(error: ErrorDetails, parts: Sequence[Part]) -> str:
    kind = error["type"]
    ctx = error.get("ctx") or {}
    last = parts[-1] if parts else ""
    if kind == "string_pattern_mismatch":
        if last in ("gap", "rowHeight"):
            return "a length is a number with px, rem or em, such as 1.5rem"
        if ctx.get("pattern") == f"^{TOKEN_PATTERN}$":
            return "it should be a value of its type, or one {{…}} token and nothing else"
        if str(ctx.get("pattern", "")).startswith("^[0-9]{4}"):
            return "a date is written YYYY-MM-DD"
        return "an id uses only a-z, 0-9 and -, and starts and ends with a letter or a digit"
    if kind == "too_short":
        return "it needs at least one"
    if kind == "string_too_short":
        return "it cannot be empty"
    if kind in ("greater_than_equal",):
        return f"it should be at least {ctx.get('ge')}"
    if kind == "literal_error":
        return "it should be " + str(ctx.get("expected", "one of the allowed values"))
    if kind == "value_error":
        return str(error["msg"]).removeprefix("Value error, ")
    return _plain_rule(kind) or lower(str(error["msg"]))
