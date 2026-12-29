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
column, a link inside a menu, a function's argument). Each type's step is found once per reader and a walk resumes
where the last error's walk left the same parts (`_Walk`, S2503 R2-1: an error-dense part holds hundreds of thousands
of errors). A field marked `apart` (`app.recipes.format.apart`) is passed over by its model's read and read on its own
afterwards, each entry by its model.
"""

from __future__ import annotations

import types
from collections.abc import Callable, Iterator, Sequence
from typing import Annotated, Any, Final, Union, cast, get_args, get_origin

from pydantic import BaseModel, Discriminator, Tag, ValidationError
from pydantic_core import ErrorDetails

from app.recipes.core.issues import Code, Issue, Parts, issue
from app.recipes.core.nearmiss import near_miss
from app.recipes.core.tokens import TOKEN_PATTERN
from app.recipes.format.apart import APART, Apart, Held

__all__ = ["Reader", "lower"]

type Part = str | int


def lower(text: str) -> str:
    return text[:1].lower() + text[1:]


class Reader:
    """Reads parts of one document, each error an issue to `add`; `shaped` turns False at the first error."""

    def __init__(self, add: Callable[[Issue], None]) -> None:
        self.add = add
        self.shaped = True
        self.walk = _Walk()

    def read(self, model: type[BaseModel], value: object, at: Parts, *, field: str | None = None) -> None:
        """`value` (at `at`) read by `model`, or, with `field`, read as `model`'s one field of that name (a wrapper of
        a union type), each error's place walked from that field's type."""
        start: object = model if field is None else self.walk.child(model, field)
        held: Held = []
        try:
            model.model_validate(value if field is None else {field: value}, context={APART: held})
        except ValidationError as e:
            self.shaped = False
            last: tuple[Code, Parts] | None = None
            for error in e.errors(include_url=False, include_input=False):
                loc = error["loc"] if field is None else error["loc"][1:]
                last, one = _issue(self.walk, error, loc, start, value, at, last)
                if one is not None:
                    self.add(one)
        for place, part in _places(value, held):
            if part.entries:
                for i, entry in enumerate(cast("list[object]", part.value)):
                    self.read(part.model, entry, (*at, *place, i))
            else:
                self.read(part.model, part.value, (*at, *place))


def _places(value: object, held: Held) -> list[tuple[Parts, Apart]]:
    """Where in `value` each part read apart stands (`app.recipes.format.apart`), in the document's order: one walk
    that carries one live place (as `app.recipes.core.walk` does, S2500 V3-F2), never into a part read apart (its own
    read finds what it holds), and that ends once every part is found."""
    wanted = {id(part.value): part for part in held}
    found: list[tuple[Parts, Apart]] = []
    first = _children(value)
    if not wanted or first is None:
        return found
    place: list[Part] = []
    stack = [first]
    while stack and wanted:
        nxt = next(stack[-1], None)
        if nxt is None:
            stack.pop()
            if stack:  # the container just left had its part on the place
                place.pop()
            continue
        key, child = nxt
        part = wanted.pop(id(child), None)
        if part is not None:
            found.append(((*place, key), part))
            continue
        inner = _children(child)
        if inner is not None:
            place.append(key)
            stack.append(inner)
    return found


def _children(node: object) -> Iterator[tuple[Part, object]] | None:
    if isinstance(node, dict):
        return iter(cast("dict[str, object]", node).items())
    if isinstance(node, list):
        return enumerate(cast("list[object]", node))
    return None


type Found = tuple[tuple[Code, Parts], Issue | None]


def _issue(
    walk: _Walk,
    error: ErrorDetails,
    loc: Sequence[Part],
    start: object,
    value: object,
    at: Parts,
    last: tuple[Code, Parts] | None,
) -> Found:
    """One of pydantic's errors: its code and place, and its issue, or None when they repeat `last` (a union's
    branches failing at one place are one issue; a repeat is never built, S2503 R2-1)."""
    kind = error["type"]
    if kind == "extra_forbidden":
        parts, holder = walk.locate(start, value, loc, keep_last=True)
        if (seen := (Code.UNKNOWN_KEY, (*at, *parts))) == last:
            return seen, None
        key = str(parts[-1])
        suggestion = near_miss(key, _keys(holder)) if holder is not None else None
        return seen, issue(Code.UNKNOWN_KEY, seen[1], key=key, suggestion=suggestion)
    if kind == "missing" and loc and isinstance(loc[-1], int):  # a pair's slot (a gauge band's colour): no key
        parts, _ = walk.locate(start, value, loc, keep_last=False)
        seen = (Code.BAD_VALUE, (*at, *parts))
        return seen, None if seen == last else issue(Code.BAD_VALUE, seen[1], rule=f"it needs {loc[-1] + 1} entries")
    if kind == "missing":
        parts, _ = walk.locate(start, value, loc, keep_last=True)
        if (seen := (Code.MISSING_KEY, (*at, *parts))) == last:
            return seen, None
        return seen, issue(Code.MISSING_KEY, seen[1], key=str(parts[-1]))
    parts, _ = walk.locate(start, value, loc, keep_last=False)
    if kind in ("step_kind", "viz_type"):  # a union picked by a key's value: the key is missing, or its value wrong
        key = "kind" if kind == "step_kind" else "type"
        node = _get(value, parts)
        if isinstance(node, dict) and key not in node:
            seen = (Code.MISSING_KEY, (*at, *parts, key))
            return seen, None if seen == last else issue(Code.MISSING_KEY, seen[1], key=key)
        seen = (Code.BAD_VALUE, (*at, *parts, key))
        return seen, None if seen == last else issue(Code.BAD_VALUE, seen[1], rule=error["msg"])
    seen = (Code.BAD_VALUE, (*at, *parts))
    return seen, None if seen == last else issue(Code.BAD_VALUE, seen[1], rule=_rule(error, parts, value))


def _keys(model: type[BaseModel]) -> list[str]:
    return [field.alias or name for name, field in model.model_fields.items()]


# -- walking an error's place ------------------------------------------------------------------------------------------


class _Walk:
    """`locate` (the module's docstring), its steps over the types found once per reader (S2503 R2-1: an error-dense
    recipe has hundreds of thousands of errors, and a type's step depends only on the type, the part, and for a union
    the node's kind or tag). Each step is kept by its type's identity with the type itself, so no identity is reused
    while it is a key, and a step builds no new type object twice (`child` of a discriminated field)."""

    def __init__(self) -> None:
        self.steps: dict[tuple[object, ...], tuple[object, object]] = {}
        self.last: tuple[object, object, tuple[Part, ...], list[tuple[object, object, int]], list[Part]] | None = None

    def _once(self, key: tuple[object, ...], ann: object, find: Callable[[], object]) -> object:
        kept = self.steps.get(key)
        if kept is not None and kept[0] is ann:
            return kept[1]
        found = find()
        self.steps[key] = (ann, found)
        return found

    def locate(self, start: object, value: object, loc: Sequence[Part], *, keep_last: bool) -> tuple[list[Part], Any]:
        """The data's own parts for `loc` (the module's docstring), and the model holding the last part (or None).
        The walk before each part depends only on the parts before it, so a walk resumes where the last walk of the
        same read left the same parts (pydantic lists a part's errors together)."""
        parts: list[Part] = []
        ann: object = start
        node: object = value
        holder: object = None
        begin = 0
        before: list[tuple[object, object, int]] = []
        if self.last is not None and self.last[0] is start and self.last[1] is value:
            _, _, seen, was, had = self.last
            reach = min(len(seen), len(loc)) - 1
            while begin < reach and seen[begin] == loc[begin]:
                begin += 1
            before = was[:begin]
            if begin:
                ann, node, size = was[begin]
                parts = had[:size]
        for n in range(begin, len(loc)):
            part = loc[n]
            before.append((ann, cast("object", node), len(parts)))
            last = n == len(loc) - 1
            tagged = self.tag(ann, part)
            if tagged is not None:
                ann = tagged
                continue
            ann = self.resolve(ann, cast("object", node))
            if last:
                holder = ann
            if isinstance(node, dict) and isinstance(part, str) and part in cast("dict[str, object]", node):
                parts.append(part)
                node = cast("dict[str, object]", node)[part]
                ann = self.child(ann, part)
            elif isinstance(node, list) and isinstance(part, int) and 0 <= part < len(cast("list[object]", node)):
                parts.append(part)
                node = cast("list[object]", node)[part]
                ann = self.item(ann)
            elif last and keep_last:
                parts.append(part)
        self.last = (start, value, tuple(loc), before, list(parts))
        if not loc:
            holder = self.resolve(ann, cast("object", node))
        model = holder if isinstance(holder, type) and issubclass(holder, BaseModel) else None
        return parts, model

    def tag(self, ann: object, part: Part) -> object | None:
        """The member of `ann` (a discriminated union) whose tag is `part`. The tags are kept per type, never per part,
        so a part the type does not have adds nothing (S2503 verify round 3, F1: a recipe of distinct unknown keys
        added one entry per key)."""
        if not isinstance(part, str):
            return None
        tags = cast("dict[str, object]", self._once(("tags", id(ann)), ann, lambda: _tags(ann)))
        return tags.get(part)

    def child(self, ann: object, key: str) -> object:
        """The type of `key` under `ann` (a model's field, or a map's values), kept per type as `tag`'s are."""
        fields, other = cast(
            "tuple[dict[str, object], object]", self._once(("fields", id(ann)), ann, lambda: _fields(ann))
        )
        return fields.get(key, other)

    def item(self, ann: object) -> object:
        return self._once(("item", id(ann)), ann, lambda: _item(ann))

    def resolve(self, ann: object, node: object) -> object:
        """`ann` with its wrappers taken off for `node`: `Annotated`, an optional, a discriminated union (by its
        discriminator), a plain union (by the node's own type); each wrapper's form is found once, and only a
        discriminator's pick and the node's kind are read anew."""
        for _ in range(MAX_WRAPS):
            form = cast("tuple[str, Any, Any]", self._once(("form", id(ann)), ann, lambda a=ann: _form(a)))
            match form:
                case ("tagged", members, pick):
                    tag = pick(node) if callable(pick) else None
                    ann = members.get(tag) if isinstance(tag, str) else None
                case ("union", arms, _):
                    kind = "list" if isinstance(node, list) else "dict" if isinstance(node, dict) else "other"
                    ann = self._once(("arm", id(arms), kind), arms, lambda a=arms: _by_node(a, cast("object", node)))
                case ("base", base, _):
                    ann = base
                case _:
                    return ann
        return None


def _form(ann: object) -> tuple[str, object, object]:
    """One wrapper of `ann` (`_Walk.resolve`): a discriminated union, a plain union, a wrapper of a base, or none."""
    base, disc = _split(_optional(ann))
    if disc is not None and _is_union(base):
        return ("tagged", _members(base), disc.discriminator)
    if _is_union(base):
        return ("union", get_args(base), None)
    if base is not ann:
        return ("base", base, None)
    return ("done", None, None)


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


def _tags(ann: object) -> dict[str, object]:
    """The members of a discriminated union `ann` (perhaps optional) by their tags; none for another type."""
    base, disc = _split(_optional(ann))
    if disc is None or not _is_union(base):
        return {}
    return _members(base)


def _optional(ann: object) -> object:
    if _is_union(ann):
        args = [a for a in get_args(ann) if a is not types.NoneType]
        if len(args) == 1:
            return args[0]
    return ann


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


def _fields(ann: object) -> tuple[dict[str, object], object]:
    """The type of each key under `ann`, and the type of any other key: a model's fields and None, or no fields and a
    map's value type, or neither."""
    if isinstance(ann, type) and issubclass(ann, BaseModel):
        fields: dict[str, object] = {}
        for name, field in ann.model_fields.items():
            # pydantic moves a top-level Annotated's discriminator into the field's metadata
            disc = [m for m in field.metadata if isinstance(m, Discriminator)]
            fields[field.alias or name] = Annotated[field.annotation, disc[0]] if disc else field.annotation
        return fields, None
    if get_origin(ann) is dict:
        return {}, get_args(ann)[1]
    return {}, None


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
        case "list_type" | "tuple_type":  # a tuple is a JSON list of fixed places (a gauge band; S2503 verify 3, F2)
            return "it should be a list"
        case "dict_type" | "model_type" | "model_attributes_type":
            return "it should be an object"
        case _:
            return None


def _rule(error: ErrorDetails, parts: Sequence[Part], value: object) -> str:
    """Our words for a wrong value at `parts` of `value` (pydantic's error carries no input, `include_input=False`, so
    the one rule that needs it reads it there)."""
    kind = error["type"]
    if kind == "float_type" and isinstance(node := _get(value, parts), int) and not isinstance(node, bool):
        # a whole number a float cannot hold (over about 1.8e308; S2503 verify round 3, F3): a number, too large
        return "the number is too large"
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
    if kind == "too_long" and "max_length" in ctx:
        return f"it holds at most {ctx['max_length']} entries"
    if kind == "string_too_short":
        return "it cannot be empty"
    if kind == "string_too_long":
        return f"it holds at most {ctx.get('max_length')} characters"
    if kind in ("greater_than_equal",):
        return f"it should be at least {ctx.get('ge')}"
    if kind == "literal_error":
        return "it should be " + str(ctx.get("expected", "one of the allowed values"))
    if kind == "value_error":
        return str(error["msg"]).removeprefix("Value error, ")
    return _plain_rule(kind) or lower(str(error["msg"]))
