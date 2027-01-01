"""Window-only fields: what an AI caller never gets (S1531; BL-0498 part 3; `design/specs/shared-layer.md` §2.1,
B-J14). The mark is `app.platform.window_only.WindowOnly`, on a field of an operation's output or of an error's details.

**One place.** `app.ops.dispatcher.Dispatcher.call` passes every answer and every refusal it gives an AI caller
through `taken_out`, last, after any kept answer was looked up: an answer made for one caller and given to another is
judged for the one who gets it. An AI caller is `app.platform.callers.is_ai_caller`'s: every kind but the window's, so a
kind added later gets no marked field (INV-22).

**What the AI gets:** the field is not there: no key, and no such property in the tool's `outputSchema` (`offered`).
Never null or an empty list, which would say something of the file that is not so ("it has no title row").

**How** (`taken_out`): a copy of the value without the marked attributes, made by walking the value itself: each model
and dataclass says by its own class which fields are marked, so a union's branch, a dictionary's value or a model in
a field of any type needs no guess. The value given is never changed (a kept answer, or a run that several callers
share, may be the window's too); one with no mark inside comes back as it is. Code that later reads a field taken out
gets an `AttributeError`, so a mistake ends as `INTERNAL` and never as the text.

**Where a mark may stand** (`problems`, asked by the registry for every operation's output and every error's details):
on a model's own field, reached through models, lists, tuples, dictionaries and unions; in details, on a dataclass's
own field, the same. A mark anywhere else (on a list's item, on a computed field, in a `TypedDict`, on an input)
is refused, since the walk would not see it.

**Stated limits.** The mark holds the field, not its text: an operation that copies the text into another field, a
message, a cursor or a log line has sent it there itself, and its own tests hold that it does not (so a list is never
sorted by a marked field: its cursor carries the sort keys). So does one that answers a plain dictionary made from a
marked model.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator
from types import NoneType, UnionType
from typing import Annotated, Any, Final, TypeAliasType, Union, cast, get_args, get_origin, get_type_hints, is_typeddict

from pydantic import BaseModel, RootModel

from app.platform.window_only import WINDOW_ONLY_KEY, carries_mark

__all__ = ["marked", "offered", "problems", "taken_out"]

PLAIN: Final = frozenset({str, int, float, bool, NoneType})
FOLLOWED: Final = frozenset({list, tuple, dict, Union, UnionType})
"""The kinds of annotation the walk goes through (a `set`'s or another's members it does not)."""


def marked(cls: type[Any]) -> frozenset[str]:
    """The names of the class's own marked fields: a model's or a dataclass's (inherited ones included)."""
    if issubclass(cls, BaseModel):
        return frozenset(name for name, field in cls.model_fields.items() if carries_mark(field.metadata))
    if dataclasses.is_dataclass(cls):
        hints = get_type_hints(cls, include_extras=True)
        return frozenset(f.name for f in dataclasses.fields(cls) if carries_mark(_metadata(hints[f.name])))
    return frozenset()


def _metadata(hint: object) -> tuple[object, ...]:
    return get_args(hint)[1:] if get_origin(hint) is Annotated else ()


# -- the value ---------------------------------------------------------------------------------------------------------


def taken_out[T](value: T) -> T:
    """`value` without its marked fields (the module's docstring); `value` itself when it holds none."""
    return _walk(value, {})


def _walk(value: Any, known: dict[type[Any], frozenset[str]]) -> Any:
    cls = cast("type[Any]", type(value))
    if cls in PLAIN:
        return value
    if isinstance(value, list):
        # a query's rows are mostly plain cells: no call for each of them
        cells = cast("list[Any]", value)
        items = [v if type(v) in PLAIN else _walk(v, known) for v in cells]
        return items if _differ(items, cells) else cells
    if isinstance(value, BaseModel):
        return _model(value, known)
    if isinstance(value, dict):
        pairs = cast("dict[Any, Any]", value)
        new = {k: _walk(v, known) for k, v in pairs.items()}
        return new if _differ(new.values(), pairs.values()) else pairs
    if isinstance(value, tuple):
        members = cast("tuple[Any, ...]", value)
        parts = [_walk(v, known) for v in members]
        return tuple(parts) if _differ(parts, members) else members
    if dataclasses.is_dataclass(cls):
        return _record(value, known)
    return value


def _differ(new: Any, old: Any) -> bool:
    return any(a is not b for a, b in zip(new, old, strict=True))


def _marks(cls: type[Any], known: dict[type[Any], frozenset[str]]) -> frozenset[str]:
    found = known.get(cls)
    if found is None:
        found = known[cls] = marked(cls)
    return found


def _model(model: BaseModel, known: dict[type[Any], frozenset[str]]) -> BaseModel:
    gone = _marks(type(model), known)
    # its fields alone: a `cached_property` made from a marked one is kept in `__dict__` beside them
    old = {k: v for k, v in model.__dict__.items() if k in type(model).model_fields}
    new = {k: _walk(v, known) for k, v in old.items() if k not in gone}
    extra = model.__pydantic_extra__
    kept = None if extra is None else {k: _walk(v, known) for k, v in extra.items()}
    same_extra = extra is None or kept is None or not _differ(kept.values(), extra.values())
    if len(new) == len(old) and not _differ(new.values(), old.values()) and same_extra:
        return model
    shown = model.model_copy()
    held = vars(shown)
    held.clear()
    held.update(new)
    object.__setattr__(shown, "__pydantic_extra__", kept)
    return shown


def _record(record: Any, known: dict[type[Any], frozenset[str]]) -> Any:
    cls = cast("type[Any]", type(record))
    gone = _marks(cls, known)
    names = [f.name for f in dataclasses.fields(record) if hasattr(record, f.name)]
    new = {name: _walk(getattr(record, name), known) for name in names if name not in gone}
    if len(new) == len(names) and all(new[name] is getattr(record, name) for name in names):
        return record
    shown: Any = object.__new__(cls)
    for name, v in new.items():
        object.__setattr__(shown, name, v)
    return shown


# -- the schema an AI is offered ---------------------------------------------------------------------------------------


def offered(schema: dict[str, Any]) -> dict[str, Any]:
    """An output's JSON Schema as an AI is told it: no marked property, and no definition only one of them used."""
    shown = cast("dict[str, Any]", _unmarked(schema))
    defs = shown.get("$defs")
    if defs is None or shown == schema:
        return schema
    used: set[str] = set()
    todo = [{k: v for k, v in shown.items() if k != "$defs"}]
    while todo:
        new = set(_refs(todo.pop())) - used
        used |= new
        todo.extend(defs[name] for name in new)
    return {**shown, "$defs": {name: d for name, d in defs.items() if name in used}}


def _unmarked(node: object) -> object:
    if isinstance(node, list):
        return [_unmarked(n) for n in cast("list[object]", node)]
    if not isinstance(node, dict):
        return node
    obj = cast("dict[str, Any]", node)
    props: object = obj.get("properties")
    gone: set[str] = set()
    if isinstance(props, dict):
        gone = {k for k, v in cast("dict[str, Any]", props).items() if isinstance(v, dict) and WINDOW_ONLY_KEY in v}
    out: dict[str, Any] = {}
    for key, value in obj.items():
        if key == "properties" and isinstance(value, dict):
            out[key] = {k: _unmarked(v) for k, v in cast("dict[str, Any]", value).items() if k not in gone}
        elif key == "required" and isinstance(value, list):
            out[key] = [name for name in cast("list[object]", value) if name not in gone]
        else:
            out[key] = _unmarked(value)
    return out


def _refs(node: object) -> Iterator[str]:
    if isinstance(node, list):
        for n in cast("list[object]", node):
            yield from _refs(n)
    elif isinstance(node, dict):
        for key, value in cast("dict[str, object]", node).items():
            if key == "$ref" and isinstance(value, str):
                yield value.rsplit("/", 1)[-1]
            else:
                yield from _refs(value)


# -- where a mark may stand --------------------------------------------------------------------------------------------


def problems(root: type[Any], *, marks_allowed: bool = True) -> list[str]:
    """Every mark reachable from `root` (an output model, an error's details, or with `marks_allowed` false an input)
    that the walk would miss, as messages."""
    out: list[str] = []
    _look(root, str(root.__name__), BaseModel if issubclass(root, BaseModel) else None, marks_allowed, set(), out)
    return out


def _look(
    hint: object, at: str, base: type[BaseModel] | None, follow: bool, seen: set[tuple[object, bool]], out: list[str]
) -> None:
    """`base`: the kind of class whose fields may be marked here (`BaseModel`; None: a dataclass); `follow`: whether
    the walk gets this far."""
    if isinstance(hint, TypeAliasType):
        _look(hint.__value__, at, base, follow, seen, out)
        return
    origin = get_origin(hint)
    if origin is Annotated:
        if carries_mark(_metadata(hint)):
            out.append(f"{at}: a window-only mark stands on a field of a model itself, not here")
        _look(get_args(hint)[0], at, base, follow, seen, out)
        return
    if origin is not None:
        for arg in get_args(hint):
            _look(arg, at, base, follow and origin in FOLLOWED, seen, out)
        if origin in FOLLOWED:
            return
    found: object = hint if origin is None else origin
    if not isinstance(found, type) or (found, follow) in seen:
        return
    cls = cast("type[Any]", found)
    seen.add((cls, follow))
    if issubclass(cls, BaseModel):
        _look_model(cls, at, base, follow, seen, out)
    elif dataclasses.is_dataclass(cls) or is_typeddict(cls) or hasattr(cls, "_fields"):
        own = base is None and dataclasses.is_dataclass(cls)
        for name, field in get_type_hints(cls, include_extras=True).items():
            inner: object = get_args(field)[0] if own and follow and carries_mark(_metadata(field)) else field
            _look(inner, f"{at}.{name}", base, follow and own, seen, out)


def _look_model(
    model: type[BaseModel],
    at: str,
    base: type[BaseModel] | None,
    follow: bool,
    seen: set[tuple[object, bool]],
    out: list[str],
) -> None:
    reached = follow and base is not None and not issubclass(model, RootModel)
    for name, field in model.model_fields.items():
        where = f"{model.__name__}.{name}"
        if carries_mark(field.metadata) and not reached:
            out.append(f"{where}: a window-only mark here is not taken out")
        _look(field.annotation, where, base, reached, seen, out)
    for name, computed in model.model_computed_fields.items():
        _look(computed.return_type, f"{model.__name__}.{name}", base, False, seen, out)
