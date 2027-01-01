"""Window-only fields: what an AI caller never gets (S1531; BL-0498 part 3; `design/specs/shared-layer.md` §2.1,
B-J14). The mark is `app.platform.window_only.WindowOnly`, on a field of an operation's output or of an error's details.

**One place.** `app.ops.dispatcher.Dispatcher.call` passes every answer and every refusal it gives an AI caller
through `taken_out`, last, after any kept answer was looked up: an answer made for one caller and given to another is
judged for the one who gets it. An AI caller is `app.platform.callers.is_ai_caller`'s: every kind but the window's, so a
kind added later gets no marked field (INV-22).

**What the AI gets:** the field is not there: no key, and no such property in the tool's `outputSchema` (`offered`).
Never null or an empty list, which would say something of the file that is not so ("it has no title row").

**What may be written** (`problems`, asked by the registry of every output and of every code's details when the app is
built; fix round 1: what is not listed here is refused, a mark inside or not):

- an output is a Pydantic model; details are a dataclass. Each field's type is made only of: text, a whole number, a
  number that is not money, a boolean, null, a `datetime`, an enum, a `Literal`, pydantic's `JsonValue`; a model (in
  details a dataclass); a `list`, a `tuple`, a `dict` with text keys, a union of these; a plain `type` alias of these;
- `Annotated` may add a `Field` or `Strict`, nothing else: no serializer, no schema of its own;
- **the mark has one form:** `name: Annotated[T, WindowOnly]`, on the field itself. Not on a list's item or a union's
  branch, not through an alias, not by writing the schema's key by hand. A class whose parent marks a field marks it
  too;
- an output's model computes nothing while it is written (no computed field, no serializer), has no extra fields, no
  aliases, no default and no excluded field, is no `RootModel`, and is complete (no name still unresolved).

So `Any`, a set, `Sequence`, `Mapping`, a generic alias, `NewType`, a type variable, a `TypedDict` or a `NamedTuple` is
refused: nobody can say here what stands behind it. An input is only searched for a mark, which means nothing there.

**How the value is cleaned** (`taken_out`): a copy without the marked attributes, made by walking the value. Each model
and dataclass says by its own class and its parents' which fields are marked. Four kinds of value raise `CannotClean`,
which names no text of it, and the AI gets `INTERNAL`: one the walk does not know (a set, a generator, a key that is no
text); a model with a field missing or with extra ones; a model that makes values while it is written (a subclass in
its parent's place); and one that is not built as its field declares, where that type leads to a marked field (a
dictionary in a model's place). The value given is never changed (a kept answer, or a run that several callers share,
may be the window's too); one with no mark inside comes back as it is. A model's field taken out cannot be read
(`AttributeError`); in details, where a dataclass must stay printable, it holds the mark itself (`is_out`).

**Stated limits.** The mark holds the field, not its text: an operation that copies the text into another field, a
message, a cursor or a log line has sent it there itself, and its own tests hold that it does not (so a list is never
sorted by a marked field: its cursor carries the sort keys). The same for a dictionary made from a marked model and
answered as a `JsonValue` or a `dict` of texts. And the schema's own words are sent: a docstring, a title, a description
or an example of a field that stays, if they quote or name the one that does not.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
from collections.abc import Iterable, Iterator
from decimal import Decimal
from enum import Enum
from types import NoneType, UnionType
from typing import (
    Annotated,
    Any,
    Final,
    Literal,
    TypeAliasType,
    Union,
    cast,
    get_args,
    get_origin,
    get_type_hints,
)

from pydantic import BaseModel, JsonValue, RootModel, Strict
from pydantic.fields import FieldInfo

from app.platform.window_only import WINDOW_ONLY_KEY, WindowOnly, carries_mark

__all__ = ["CannotClean", "is_cleaned", "is_out", "lost_any", "marked", "offered", "problems", "taken_out"]

PLAIN: Final = frozenset({str, int, bool, NoneType})
"""The commonest values of an answer, told by their exact type."""
WRITTEN: Final = (str, int, float, Decimal, dt.date, Enum)  # not money: a kind of value, no amount
"""Every other value that holds nothing (a `datetime` is a `date`)."""
LEAVES: Final = frozenset({str, int, float, bool, NoneType, dt.datetime})  # not money: types, no amount
CLEANED: Final = "window-only"
"""The private attribute of a model the walk copied: the names taken out of it (none: of a model inside it)."""


class CannotClean(RuntimeError):
    """A value the walk cannot answer for (the module's docstring): a bug of ours, `INTERNAL`. Never names the value."""

    def __init__(self, cls: type[Any], why: str) -> None:
        super().__init__(f"{cls.__name__}: {why}")


def marked(cls: type[Any]) -> frozenset[str]:
    """The names of a model's or a dataclass's marked fields: marked by the class itself or by any of its parents."""
    return frozenset(name for c in cls.__mro__ for name in _own_marks(c))


def _own_marks(cls: type[Any]) -> Iterator[str]:
    if issubclass(cls, BaseModel):
        yield from (name for name, field in cls.model_fields.items() if carries_mark(field.metadata))
    elif dataclasses.is_dataclass(cls):
        hints = get_type_hints(cls, include_extras=True)
        yield from (f.name for f in dataclasses.fields(cls) if carries_mark(_metadata(hints[f.name])))


def _metadata(hint: object) -> tuple[object, ...]:
    return get_args(hint)[1:] if get_origin(hint) is Annotated else ()


def _hints(cls: type[Any]) -> dict[str, object]:
    """Each field's declared type."""
    if issubclass(cls, BaseModel):
        return {name: field.annotation for name, field in cls.model_fields.items()}
    return cast("dict[str, object]", get_type_hints(cls, include_extras=True))


# -- the value ---------------------------------------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True, slots=True)
class _Shape:
    """What the walk asks of a class: its fields, the marked ones, and the types of those that lead to a marked one."""

    names: frozenset[str]
    marked: frozenset[str]
    leading: dict[str, object]


type _Known = dict[type[Any], _Shape]


def taken_out[T](value: T) -> T:
    """`value` without its marked fields (the module's docstring); `value` itself when it holds none."""
    return _walk(value, {})


def is_out(value: object) -> bool:
    """Whether a detail was taken out: the field holds the mark."""
    return value is WindowOnly


def lost_any(value: object) -> bool:
    """Whether a detail was taken out anywhere inside an error's details."""
    if is_out(value):
        return True
    if isinstance(value, (list, tuple)):
        return any(lost_any(v) for v in cast("Iterable[object]", value))
    if isinstance(value, dict):
        return any(lost_any(v) for v in cast("dict[object, object]", value).values())
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return any(lost_any(getattr(value, f.name)) for f in dataclasses.fields(value))
    return False


def is_cleaned(model: BaseModel) -> frozenset[str] | None:
    """The names taken out of a model the walk copied; None for a model as its operation made it."""
    return (model.__pydantic_private__ or {}).get(CLEANED)


def _walk(value: Any, known: _Known) -> Any:
    cls = cast("type[Any]", type(value))
    if cls in PLAIN:
        return value
    if isinstance(value, BaseModel):
        return _model(value, known)
    if cls is list:
        cells = cast("list[Any]", value)
        if PLAIN.issuperset(map(type, cells)):  # a query's row: no step of ours for each cell
            return cells
        items = [_walk(v, known) for v in cells]
        return items if _differ(items, cells) else cells
    if cls is dict:
        pairs = cast("dict[Any, Any]", value)
        if any(type(k) is not str for k in pairs):
            raise CannotClean(cls, "a key that is not text")
        new = {k: _walk(v, known) for k, v in pairs.items()}
        return new if _differ(new.values(), pairs.values()) else pairs
    if cls is tuple:
        members = cast("tuple[Any, ...]", value)
        parts = [_walk(v, known) for v in members]
        return tuple(parts) if _differ(parts, members) else members
    if isinstance(value, WRITTEN) or is_out(value):
        return value
    if dataclasses.is_dataclass(cls):
        return _record(value, known)
    raise CannotClean(cls, "a kind of value the window-only rule does not know")


def _differ(new: Iterable[Any], old: Iterable[Any]) -> bool:
    return any(a is not b for a, b in zip(new, old, strict=True))


def _makes_values(cls: type[BaseModel]) -> bool:
    """Whether the model makes a value while it is written, after the walk."""
    made = cls.__pydantic_decorators__
    return bool(made.computed_fields or made.field_serializers or made.model_serializers)


def _shape(cls: type[Any], known: _Known) -> _Shape:
    found = known.get(cls)
    if found is None:
        if issubclass(cls, BaseModel) and _makes_values(cls):  # a subclass in its parent's place: `problems` saw none
            raise CannotClean(cls, "it makes values while it is written")
        hints = _hints(cls)
        leading = {name: hint for name, hint in hints.items() if _leads(hint, set())}
        found = known[cls] = _Shape(frozenset(hints), marked(cls), leading)
    return found


def _model(model: BaseModel, known: _Known) -> BaseModel:
    cls = type(model)
    shape = _shape(cls, known)
    # its fields alone: a `cached_property` made from a marked one is kept in `__dict__` beside them
    old = {name: v for name, v in model.__dict__.items() if name in shape.names}
    if len(old) != len(shape.names) and is_cleaned(model) is None:
        raise CannotClean(cls, "a field is missing")
    if model.__pydantic_extra__:
        raise CannotClean(cls, "it has extra fields")
    new = _fields(cls, shape, old, known)
    if len(new) == len(old) and not _differ(new.values(), old.values()):
        return model
    shown = cls.__new__(cls)
    object.__setattr__(shown, "__dict__", new)
    object.__setattr__(shown, "__pydantic_fields_set__", set(new))
    object.__setattr__(shown, "__pydantic_extra__", None)
    object.__setattr__(shown, "__pydantic_private__", {CLEANED: shape.marked})
    return shown


def _record(record: Any, known: _Known) -> Any:
    cls = cast("type[Any]", type(record))
    shape = _shape(cls, known)
    old = {f.name: getattr(record, f.name) for f in dataclasses.fields(cls)}
    new = {**{name: cast("Any", WindowOnly) for name in shape.marked}, **_fields(cls, shape, old, known)}
    if all(new[name] is v for name, v in old.items()):
        return record
    shown: Any = object.__new__(cls)
    for name, v in new.items():
        object.__setattr__(shown, name, v)
    return shown


def _fields(cls: type[Any], shape: _Shape, old: dict[str, Any], known: _Known) -> dict[str, Any]:
    kept = {name: v for name, v in old.items() if name not in shape.marked}
    for name, v in kept.items():
        if name in shape.leading and not _fits(v, shape.leading[name]):
            raise CannotClean(cls, f"{name} holds what it does not declare")
    return {name: _walk(v, known) for name, v in kept.items()}


def _leads(hint: object, seen: set[object]) -> bool:
    """Whether a marked field can stand inside a value of this declared type (one `problems` let through)."""
    if hint is JsonValue or hint in seen:
        return False
    if isinstance(hint, TypeAliasType):
        seen.add(hint)
        return _leads(hint.__value__, seen)
    if get_origin(hint) is not None:
        return get_origin(hint) is not Literal and any(_leads(a, seen) for a in get_args(hint))
    if not isinstance(hint, type) or not _structured(hint):
        return False
    seen.add(hint)
    return bool(marked(hint)) or any(_leads(h, seen) for h in _hints(hint).values())


def _structured(cls: type[Any]) -> bool:
    return issubclass(cls, BaseModel) or dataclasses.is_dataclass(cls)


def _fits(value: Any, hint: object) -> bool:
    """Whether `value` is built as `hint` declares, as far as its models and containers go."""
    if hint is JsonValue:
        return True
    if isinstance(hint, TypeAliasType):
        return _fits(value, hint.__value__)
    origin, args = get_origin(hint), get_args(hint)
    if origin is Annotated:
        return _fits(value, args[0])
    if origin in (Union, UnionType):
        return any(_fits(value, a) for a in args)
    if origin is list:
        return type(value) is list and all(_fits(v, args[0]) for v in cast("list[Any]", value))
    if origin is dict:
        return type(value) is dict and all(_fits(v, args[1]) for v in cast("dict[str, Any]", value).values())
    if origin is tuple:
        if type(value) is not tuple:
            return False
        members = cast("tuple[Any, ...]", value)
        if args[1:] == (...,):
            return all(_fits(v, args[0]) for v in members)
        return len(members) == len(args) and all(_fits(v, a) for v, a in zip(members, args, strict=True))
    if isinstance(hint, type) and _structured(hint):
        return isinstance(value, hint)
    return isinstance(value, (*WRITTEN, NoneType))


# -- the schema an AI is offered ---------------------------------------------------------------------------------------


def offered(schema: dict[str, Any]) -> dict[str, Any]:
    """An output's JSON Schema as an AI is told it: no marked property, and no definition only one of them used."""
    shown = cast("dict[str, Any]", _unmarked(schema))
    defs = shown.get("$defs")
    if defs is None:
        return shown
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


# -- what may be written -----------------------------------------------------------------------------------------------


def problems(root: type[Any], *, is_input: bool = False) -> list[str]:
    """What the window-only rule refuses in `root` (an output model or an error's details: everything the module's
    docstring does not list; `is_input`: a mark), as messages."""
    look = _Look(issubclass(root, BaseModel), is_input)
    look.at_class(root, root.__name__)
    return look.found


@dataclasses.dataclass(slots=True)
class _Look:
    models: bool
    """Whether the structures are Pydantic models (an output's) or dataclasses (an error's details)."""
    is_input: bool
    found: list[str] = dataclasses.field(default_factory=list[str])
    seen: set[object] = dataclasses.field(default_factory=set[object])

    def refuse(self, at: str, what: str) -> None:
        if not self.is_input:
            self.found.append(f"{at}: {what}: not a form the window-only rule can answer for (app.ops.window_only)")

    def at_mark(self, at: str) -> None:
        self.found.append(f"{at}: a window-only mark stands on an output's or a detail's own field, not here")

    def at_type(self, hint: object, at: str) -> None:
        origin, args = get_origin(hint), get_args(hint)
        if hint is JsonValue or hint is ... or origin is Literal or (isinstance(hint, type) and hint in LEAVES):
            return
        if isinstance(hint, TypeAliasType):
            if hint not in self.seen:
                self.seen.add(hint)
                self.at_type(hint.__value__, at)
        elif origin is Annotated:
            self.at_metadata(args[1:], at)
            self.at_type(args[0], at)
        elif origin in (list, tuple, dict, Union, UnionType):
            if origin is dict and args[0] is not str:
                self.refuse(at, f"a dictionary's key of type {args[0]!r}")
            for arg in args:
                self.at_type(arg, at)
        elif isinstance(hint, type) and origin is None and _structured(hint):
            self.at_class(hint, at)
        elif not (isinstance(hint, type) and origin is None and issubclass(hint, Enum)):
            self.refuse(at, f"{hint!r}")
            for arg in args:  # a mark inside is told too, and in an input it is all that is looked for
                self.at_type(arg, at)

    def at_metadata(self, metadata: Iterable[object], at: str) -> None:
        for m in metadata:
            if carries_mark((m,)):
                self.at_mark(at)
            elif isinstance(m, FieldInfo):
                self.at_field_info(m, at)
            elif not isinstance(m, Strict):
                self.refuse(at, f"{type(m).__name__} in its Annotated type")

    def at_field_info(self, field: FieldInfo, at: str) -> None:
        extra = field.json_schema_extra
        if callable(extra) or (extra is not None and WINDOW_ONLY_KEY in extra):
            self.refuse(at, "a schema written by hand")

    def at_class(self, cls: type[Any], at: str) -> None:
        if cls in self.seen:
            return
        self.seen.add(cls)
        if cls is BaseModel:
            self.refuse(at, "a model of any kind")
            return
        if issubclass(cls, BaseModel) is not self.models:
            self.refuse(at, f"{cls.__name__}, a {'dataclass' if self.models else 'model'}")
            return
        if issubclass(cls, BaseModel):
            self.at_model(cls)
        if not self.is_input and marked(cls) != frozenset(_own_marks(cls)):
            self.refuse(cls.__name__, "a field its parent marks is declared again without the mark")
        for name, hint in _hints(cls).items():
            where = f"{cls.__name__}.{name}"
            own = not self.models and carries_mark(_metadata(hint))
            if own and self.is_input:
                self.at_mark(where)
            rest = tuple(m for m in _metadata(hint) if not carries_mark((m,))) if own else ()
            self.at_metadata(rest, where)
            self.at_type(get_args(hint)[0] if own else hint, where)

    def at_model(self, model: type[BaseModel]) -> None:
        at = model.__name__
        model.model_rebuild(raise_errors=False)
        if not model.__pydantic_complete__:
            self.refuse(at, "a name in it is not resolved")
        config = model.model_config
        for wrong, what in (
            (issubclass(model, RootModel), "a RootModel"),
            (_makes_values(model), "a computed field or a serializer"),
            (config.get("extra") == "allow", "extra fields"),
            (bool(set(config) - {"frozen", "extra"}), f"a model config of {sorted(config)}"),
            (any(name in vars(c) for c in model.__mro__ if c not in BaseModel.__mro__ for name in OWN_SCHEMA),
             "a schema of its own"),
        ):  # fmt: skip
            if wrong:
                self.refuse(at, what)
        for name, field in model.model_fields.items():
            where = f"{at}.{name}"
            self.at_field_info(field, where)
            if not field.is_required() or field.exclude or field.alias or field.serialization_alias:
                self.refuse(where, "a default, an alias or an excluded field")
            if self.is_input or not carries_mark(field.metadata):
                self.at_metadata(field.metadata, where)
            else:
                self.at_metadata([m for m in field.metadata if not carries_mark((m,))], where)


OWN_SCHEMA: Final = frozenset({"__get_pydantic_core_schema__", "__get_pydantic_json_schema__", "model_json_schema"})
"""What a model class could define to be written or described in a way of its own."""
