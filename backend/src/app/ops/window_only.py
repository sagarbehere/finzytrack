"""Window-only fields: what an AI caller never gets (S1531; BL-0498 part 3; `design/specs/shared-layer.md` §2.1,
B-J14). The mark is `app.platform.window_only.WindowOnly`, on a field of an operation's output or of an error's details.

**One place.** `app.ops.dispatcher.Dispatcher.call` passes every answer and every refusal it gives an AI caller
through `taken_out`, last, after any kept answer was looked up: an answer made for one caller and given to another is
judged for the one who gets it. An AI caller is `app.platform.callers.is_ai_caller`'s: every kind but the window's, so a
kind added later gets no marked field (INV-22).

**What the AI gets:** the field is not there: no key, and no such property in the tool's `outputSchema` (`offered`).
Never null or an empty list, which would say something of the file that is not so ("it has no title row").

**The rule** (the owner, 2027-01-01, "A"): an AI gets an answer only if every record in it is exactly the type declared
for its place. So the declaration, which the registry has checked, says alone what is marked, and the value is only
compared with it. A refusal's issues are judged so too, with details or without: each is exactly `Issue` (S1535).
The refusals the MCP server makes before it dispatches a call do not pass here (`McpServer._tool_call`, and its "busy"):
they have no details, and their one issue is a fixed text of ours.

**What may be declared** (`problems`, asked by the registry of every output and of every code's details when the app is
built; what is not listed here is refused, a mark inside or not):

- an output is a Pydantic model; details are a dataclass. Each field's type is made only of: text, a whole number, a
  number that is not money, a boolean, null, a `datetime`, an enum of texts or numbers (no `Flag`, whose members
  combine), a `Literal` of texts, numbers, booleans, null or such an enum's members, pydantic's `JsonValue`; a model (in
  details a dataclass); a `list`, a `tuple`, a `dict` with text keys, a union of these; a plain `type` alias of these;
- `Annotated` may add a `Field` and what is defined where pydantic defines its limits (`LIMITS`: `Field(ge=1)`,
  `Strict`), and nothing else: no text, list or dictionary that only looks like the mark, and nothing with one of
  pydantic's hooks to read, write or describe a value (`OWN_SCHEMA`: no validator, no serializer). A `Field` has no
  function that changes its schema or leaves it out. A function that only tests a value or words its title
  (`annotated_types.Predicate`, `field_title_generator`) passes: it changes nothing that is written, and is no mark;
- **the mark has one form:** `name: Annotated[T, WindowOnly]`, on the field itself. Not on a list's item or a union's
  branch, not through an alias, not by writing the schema's key by hand, not in a dataclass field's `metadata` or
  default, not as a parent of the class. A class that declares a field again which its parent marks marks it too, and
  every parent is a model (in details a dataclass), or `Generic`;
- in a union, where one branch leads to a marked field, no other is a `JsonValue` or a `dict`, or a list or a tuple of
  them: a dictionary in the model's place would pass for it;
- an output's model computes nothing while it is written (no computed field, no serializer), has no alias, no default
  and no excluded field, is no `RootModel`, and its config says at most `frozen` and that extra fields are refused or
  ignored.

So `Any`, a set, `Sequence`, `Mapping`, a generic alias, `NewType`, a type variable, a `TypedDict`, a `NamedTuple` or a
name that is not resolved is refused. An input is refused when its schema carries the mark, which means nothing there.

**How the value is cleaned** (`taken_out`): a copy without the marked attributes, made by following the declared type. A
value that is not exactly as declared raises `CannotClean`: a record of another class, a subclass too; a record with a
field missing; a container or a value of another kind; a value that is none of a `Literal`'s words or an enum's declared
members; anything but JSON's own values in a `JsonValue`. The limits of a field (`Field(ge=1)`, a length, a pattern) are
not compared. The exception says where and which two types, never the value; the AI gets `INTERNAL` and the log the
rest. The value given is never changed: a kept answer, or a run that several callers share, may be the window's too.

**What was judged is what is written** (the security red team's RT3-2; no answer rests on timing): every record, list,
dictionary and tuple of the copy is the walk's own, marks inside or not. Each of the value's is read whole into a
container nobody else holds (in a union once for each branch that is tried), and the reading that was judged is the one
that is kept. So whatever another thread does to the operation's value,
during the walk or after it, the encoder writes what was judged or the call ends as `INTERNAL`.

A model's field taken out cannot be read (`AttributeError`); in details, where a dataclass must stay printable, it holds
the mark itself (`is_out`).

**Stated limits.** The mark holds the field, not its text: an operation that copies the text into another field, a
message, an issue, a cursor or a log line has sent it there itself, and its own tests hold that it does not (so a list
is never sorted by a marked field: its cursor carries the sort keys). The same for a dictionary made from a marked model
and answered as a `JsonValue` or a `dict` of texts. An issue's `path` and `message` are such texts: no statement file's
text stands in one. And the schema's own words are sent: a docstring, a title, a description or an example of a field
that stays, if they quote or name the one that does not. So a mark misspelt inside a `Field` (a description that says
"window only", a key in `json_schema_extra` that is not quite the mark's) is words and marks nothing: pyright refuses a
keyword `Field` does not have, and the contract's diff shows such a key.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
from collections.abc import Callable, Iterable, Iterator
from enum import Enum, Flag
from functools import partial
from types import NoneType, UnionType
from typing import (
    Annotated,
    Any,
    Final,
    Generic,
    Literal,
    TypeAliasType,
    Union,
    cast,
    get_args,
    get_origin,
    get_type_hints,
    override,
)

from pydantic import BaseModel, JsonValue, RootModel
from pydantic.fields import FieldInfo

from app.platform.window_only import WINDOW_ONLY_KEY, WindowOnly, carries_mark

__all__ = ["CannotClean", "is_cleaned", "is_out", "lost_any", "marked", "offered", "problems", "taken_out"]

JSON_LEAVES: Final = frozenset({str, int, float, bool, NoneType})  # not money: a JSON value's kinds
LEAVES: Final = frozenset({str, int, float, bool, NoneType, dt.datetime})  # not money: the types of a field
"""The plain types a field may name."""
CLEANED: Final = "window-only"
"""The private attribute of a copy a marked field can stand in: the names taken out of it (none: of a model inside)."""


class CannotClean(RuntimeError):
    """A value that is not exactly as declared (the module's docstring): a bug of ours, `INTERNAL`. It names the place
    and the types, never the value."""

    def __init__(self, found: object, declared: str) -> None:
        super().__init__()
        self.place = ""
        self.found = type(found).__name__
        self.declared = declared

    def within(self, part: str) -> CannotClean:
        self.place = f"{part}.{self.place}" if self.place else part
        return self

    @override
    def __str__(self) -> str:
        return f"{self.place}: {self.found} for {self.declared}"


def marked(cls: type[Any]) -> frozenset[str]:
    """The names of the marked fields of a model or a dataclass."""
    if issubclass(cls, BaseModel):
        return frozenset(name for name, field in cls.model_fields.items() if carries_mark(field.metadata))
    hints = get_type_hints(cls, include_extras=True)
    return frozenset(f.name for f in dataclasses.fields(cls) if carries_mark(_metadata(hints[f.name])))


def _metadata(hint: object) -> tuple[object, ...]:
    return get_args(hint)[1:] if get_origin(hint) is Annotated else ()


def _hints(cls: type[Any]) -> dict[str, object]:
    """Each field's declared type."""
    if issubclass(cls, BaseModel):
        return {name: field.annotation for name, field in cls.model_fields.items()}
    hints = get_type_hints(cls, include_extras=True)
    return {f.name: hints[f.name] for f in dataclasses.fields(cls)}


def _structured(hint: object) -> bool:
    if not isinstance(hint, type):
        return False
    cls = cast("type[Any]", hint)
    return issubclass(cls, BaseModel) or dataclasses.is_dataclass(cls)


# -- the value ---------------------------------------------------------------------------------------------------------


def taken_out[T](value: T, declared: object) -> T:
    """A copy of `value`, declared as the type `declared`, without its marked fields (the module's docstring)."""
    return _Walk().of(declared)(value)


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
    """The names taken out of a copy a marked field can stand in; None for any other model."""
    return (model.__pydantic_private__ or {}).get(CLEANED)


type _Clean = Callable[[Any], Any]
"""A copy of a value of one declared type, cleaned; `CannotClean` when it is not of that type."""


@dataclasses.dataclass(slots=True)
class _Walk:
    """The cleaning of each declared type, made once per call."""

    classes: dict[type[Any], dict[str, _Clean]] = dataclasses.field(default_factory=dict[type[Any], dict[str, _Clean]])
    leading: set[type[Any]] = dataclasses.field(default_factory=set[type[Any]])
    """The models a marked field can stand in, at any depth: their copies say that they were cleaned."""
    aliases: dict[TypeAliasType, _Clean] = dataclasses.field(default_factory=dict[TypeAliasType, _Clean])

    def of(self, hint: object) -> _Clean:
        if hint is JsonValue:
            return _json
        leaves = _leaves(hint)
        if leaves is not None:
            return partial(_leaf, leaves, _name(hint))
        if isinstance(hint, TypeAliasType):
            return partial(self.alias, hint)
        origin, args = get_origin(hint), get_args(hint)
        if origin is Annotated:
            return self.of(args[0])
        if origin in (Union, UnionType):
            return partial(_branch, tuple(self.of(a) for a in args), _name(hint))
        if origin is list:
            return partial(_list, _leaves(args[0]), self.of(args[0]))
        if origin is dict:
            return partial(_dict, self.of(args[1]))
        if origin is tuple:
            several = args[1:] == (...,)
            return partial(_tuple, tuple(self.of(a) for a in args if a is not ...), several)
        return partial(self.record, cast("type[Any]", hint))

    def alias(self, hint: TypeAliasType, value: Any) -> Any:
        """Followed when a value is there: an alias may name itself."""
        clean = self.aliases.get(hint)
        if clean is None:
            clean = self.aliases[hint] = self.of(hint.__value__)
        return clean(value)

    def record(self, cls: type[Any], value: Any) -> Any:
        if type(value) is not cls:
            raise CannotClean(value, cls.__name__)
        fields = self.classes.get(cls)
        if fields is None:
            gone = marked(cls)
            if _leads(cls):
                self.leading.add(cls)
            fields = self.classes[cls] = {n: _gone if n in gone else self.of(h) for n, h in _hints(cls).items()}
        if issubclass(cls, BaseModel):
            held = dict(value.__dict__)
        else:
            held = {name: getattr(value, name, dataclasses.MISSING) for name in fields}
        new: dict[str, Any] = {}
        for name, clean in fields.items():
            one = held.get(name, dataclasses.MISSING)
            if one is dataclasses.MISSING:
                raise CannotClean(None, "a missing field").within(name)
            try:
                new[name] = clean(one)
            except CannotClean as e:
                raise e.within(name)  # noqa: B904 (the same exception, told where)
        return _model(cls, new, cls in self.leading) if issubclass(cls, BaseModel) else _details(cls, new)


def _gone(_value: Any) -> Any:
    return WindowOnly


def _model(cls: type[BaseModel], new: dict[str, Any], leads: bool) -> BaseModel:
    kept = {name: v for name, v in new.items() if not is_out(v)}
    shown = cls.__new__(cls)
    object.__setattr__(shown, "__dict__", kept)
    object.__setattr__(shown, "__pydantic_fields_set__", set(kept))
    object.__setattr__(shown, "__pydantic_extra__", None)
    private = {CLEANED: frozenset(new) - frozenset(kept)} if leads else None  # else it equals the one it is a copy of
    object.__setattr__(shown, "__pydantic_private__", private)
    return shown


def _details(cls: type[Any], new: dict[str, Any]) -> Any:
    shown: Any = object.__new__(cls)
    for name, v in new.items():
        object.__setattr__(shown, name, v)
    return shown


def _name(hint: object) -> str:
    """A declared type as the log is told it."""
    if get_origin(hint) is Literal:
        return "a Literal"
    if get_origin(hint) in (Union, UnionType):
        return " | ".join(_name(a) for a in get_args(hint))
    found = get_origin(hint) or hint
    return found.__name__ if isinstance(found, type) else str(found)


@dataclasses.dataclass(frozen=True, slots=True)
class _Leaves:
    """What a value that holds nothing may be: of one of these exact types, one of these words of a `Literal`, or one
    of these members of an enum."""

    types: frozenset[type[Any]] = frozenset()
    words: frozenset[tuple[type[Any], object]] = frozenset()
    members: tuple[Enum, ...] = ()

    def hold(self, value: Any) -> bool:
        cls = cast("type[Any]", type(value))
        return (
            cls in self.types
            or (cls in JSON_LEAVES and (cls, value) in self.words)
            or any(value is m for m in self.members)
        )


def _leaves(hint: object) -> _Leaves | None:
    """What a value of `hint` may be; None when it may hold something."""
    if isinstance(hint, TypeAliasType):
        return _leaves(hint.__value__)
    origin, args = get_origin(hint), get_args(hint)
    if origin is Annotated:
        return _leaves(args[0])
    if origin is Literal:
        words = frozenset((cast("type[Any]", type(a)), a) for a in args if not isinstance(a, Enum))
        return _Leaves(words=words, members=tuple(a for a in args if isinstance(a, Enum)))
    if origin in (Union, UnionType):
        each = [found for a in args if (found := _leaves(a)) is not None]
        if len(each) < len(args):
            return None
        return _Leaves(
            frozenset(t for one in each for t in one.types),
            frozenset(w for one in each for w in one.words),
            tuple(m for one in each for m in one.members),
        )
    if isinstance(hint, type) and hint in LEAVES:
        return _Leaves(frozenset({hint}))
    if isinstance(hint, type) and issubclass(hint, Enum):
        return _Leaves(members=tuple(hint))
    return None


def _leaf(leaves: _Leaves, declared: str, value: Any) -> Any:
    if not leaves.hold(value):
        raise CannotClean(value, declared)
    return value


def _json(value: Any) -> Any:
    cls = cast("type[Any]", type(value))
    if cls in JSON_LEAVES:
        return value
    if cls is list:
        return [_json(v) for v in list(cast("list[Any]", value))]
    if cls is dict:
        return {_key(k): _json(v) for k, v in dict(cast("dict[Any, Any]", value)).items()}
    raise CannotClean(value, "JsonValue")


def _key(key: Any) -> Any:
    if not isinstance(key, str):  # a `StrEnum`'s member is a text
        raise CannotClean(key, "a key of text")
    return key


def _list(leaves: _Leaves | None, clean: _Clean, value: Any) -> Any:
    if type(value) is not list:
        raise CannotClean(value, "list")
    held = list(cast("list[Any]", value))
    if leaves is not None and leaves.types.issuperset(map(type, held)):  # a query's row: no step of ours for each cell
        return held
    try:
        return [clean(v) for v in held]
    except CannotClean as e:
        raise e.within("each")  # noqa: B904


def _dict(clean: _Clean, value: Any) -> Any:
    if type(value) is not dict:
        raise CannotClean(value, "dict")
    held = dict(cast("dict[Any, Any]", value))
    for key in held:
        _key(key)
    try:
        return {k: clean(v) for k, v in held.items()}
    except CannotClean as e:
        raise e.within("each")  # noqa: B904


def _tuple(each: tuple[_Clean, ...], several: bool, value: Any) -> Any:
    if type(value) is not tuple:
        raise CannotClean(value, "tuple")
    held = cast("tuple[Any, ...]", value)
    cleans = each * len(held) if several else each
    if len(cleans) != len(held):
        raise CannotClean(held, f"a tuple of {len(cleans)}")
    try:
        return tuple(clean(v) for clean, v in zip(cleans, held, strict=True))
    except CannotClean as e:
        raise e.within("each")  # noqa: B904


def _branch(branches: tuple[_Clean, ...], declared: str, value: Any) -> Any:
    """A union's value, cleaned as the first branch it is a value of."""
    inside: list[CannotClean] = []
    for clean in branches:
        try:
            return clean(value)
        except CannotClean as e:
            inside.append(e)
    deeper = [e for e in inside if e.place]  # the branch whose own type fitted says more than "none of these"
    raise deeper[0] if deeper else CannotClean(value, declared)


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


# -- what may be declared ---------------------------------------------------------------------------------------------


def problems(root: type[Any]) -> list[str]:
    """What the window-only rule refuses in `root`, an output model or an error's details: everything the module's
    docstring does not list, as messages."""
    look = _Look(BaseModel if issubclass(root, BaseModel) else None)
    look.at_class(root)
    return look.found


@dataclasses.dataclass(slots=True)
class _Look:
    model: type[BaseModel] | None
    """What every structure is: a Pydantic model (an output's), or a dataclass (None: an error's details)."""
    found: list[str] = dataclasses.field(default_factory=list[str])
    seen: set[object] = dataclasses.field(default_factory=set[object])

    def refuse(self, at: str, what: str) -> None:
        self.found.append(f"{at}: {what}: not a form the window-only rule can answer for (app.ops.window_only)")

    def at_type(self, hint: object, at: str) -> None:
        origin, args = get_origin(hint), get_args(hint)
        if hint is JsonValue or hint is ... or (isinstance(hint, type) and hint in LEAVES):
            return
        if origin is Literal:
            for word in args:
                if isinstance(word, Enum):
                    self.at_type(type(word), at)
                elif type(word) not in JSON_LEAVES:
                    self.refuse(at, f"a Literal of {type(word).__name__}")
        elif isinstance(hint, TypeAliasType):
            if hint not in self.seen:
                self.seen.add(hint)
                self.at_type(hint.__value__, at)
        elif origin is Annotated:
            self.at_metadata(args[1:], at)
            self.at_type(args[0], at)
        elif origin in (list, tuple, dict, Union, UnionType):
            if origin is dict and args[0] is not str:
                self.refuse(at, f"a dictionary's key of type {args[0]!r}")
            if origin in (Union, UnionType) and any(
                _leads(a) and _any_dict(b) for a in args for b in args if a is not b
            ):
                self.refuse(at, "a dictionary beside a model with a marked field")
            for arg in args:
                self.at_type(arg, at)
        elif _structured(hint):
            self.at_class(cast("type[Any]", hint))
        elif not (isinstance(hint, type) and issubclass(hint, Enum) and {type(m.value) for m in hint} <= JSON_LEAVES):
            self.refuse(at, f"{hint!r}")
        elif issubclass(hint, (WindowOnly, Flag)):
            self.refuse(at, f"{hint!r}, an enum that is a mark or whose members combine")

    def at_metadata(self, metadata: Iterable[object], at: str) -> None:
        for m in metadata:
            if isinstance(m, FieldInfo):
                self.at_field_info(m, at)
            elif type(m).__module__ not in LIMITS or any(hasattr(m, hook) for hook in OWN_SCHEMA):
                self.refuse(at, f"{m!r} in its Annotated type")  # the mark too, which is not on the field itself here

    def at_field_info(self, field: FieldInfo, at: str) -> None:
        extra = field.json_schema_extra
        if callable(extra) or WINDOW_ONLY_KEY in repr(extra) or field.exclude_if is not None:
            self.refuse(at, "a schema written by hand")

    def at_class(self, cls: type[Any]) -> None:
        if cls in self.seen:
            return
        self.seen.add(cls)
        at = cls.__name__
        if cls is BaseModel or issubclass(cls, BaseModel) is not (self.model is not None):
            self.refuse(at, "any model, or a model in details, or a dataclass in an output")
            return
        if self.model is not None:
            self.at_model(cls)
        for parent in cls.__mro__[1:]:
            if parent in BaseModel.__mro__ or parent is Generic:
                continue
            if not _structured(parent):
                self.refuse(at, f"a parent, {parent.__name__}, that is no {'model' if self.model else 'dataclass'}")
            elif marked(parent) - marked(cls):
                self.refuse(at, "a field its parent marks is declared again without the mark")
        fields = dataclasses.fields(cls) if self.model is None else ()
        if any(f.metadata or WindowOnly in (f.default, f.default_factory) for f in fields):
            self.refuse(at, "a field with metadata of its own, or the mark as its default")
        for name, hint in _hints(cls).items():
            where = f"{at}.{name}"
            if self.model is None and carries_mark(_metadata(hint)):
                self.at_metadata([m for m in _metadata(hint) if not carries_mark((m,))], where)
                hint = get_args(hint)[0]
            self.at_type(hint, where)

    def at_model(self, model: type[BaseModel]) -> None:
        at = model.__name__
        model.model_rebuild(raise_errors=False)  # a name defined after the model: resolved now, or refused as a type
        made = model.__pydantic_decorators__
        for wrong, what in (
            (issubclass(model, RootModel), "a RootModel"),
            (made.computed_fields or made.field_serializers or made.model_serializers, "a value made on writing"),
            (model.model_config.get("extra") == "allow", "extra fields"),
            (set(model.model_config) - {"frozen", "extra"}, f"a model config of {sorted(model.model_config)}"),
            (any(hook in vars(c) for c in model.__mro__ if c not in BaseModel.__mro__ for hook in OWN_SCHEMA),
             "a schema of its own"),
        ):  # fmt: skip
            if wrong:
                self.refuse(at, what)
        for name, field in model.model_fields.items():
            where = f"{at}.{name}"
            self.at_field_info(field, where)
            self.at_metadata([m for m in field.metadata if not carries_mark((m,))], where)
            if not field.is_required() or field.exclude or field.serialization_alias:
                self.refuse(where, "a default, an alias or an excluded field")


LIMITS: Final = frozenset({"annotated_types", "pydantic.types", "pydantic._internal._fields"})
"""Where the additions that `Field(ge=1)` and `Strict` make to a field's `Annotated` type are defined."""
OWN_SCHEMA: Final = ("__get_pydantic_core_schema__", "__get_pydantic_json_schema__", "model_json_schema")
"""What a class, or an addition to an `Annotated` type, defines to be read, written or described in its own way."""


def _within(hint: object, seen: set[object], *, classes: bool) -> Iterator[object]:
    """Every type a value of this declared type may hold: through aliases and containers, and `classes`' fields."""
    if isinstance(hint, (type, TypeAliasType)):
        if hint in seen:
            return
        seen.add(hint)
    yield hint
    inner: Iterable[object] = () if get_origin(hint) is Literal else get_args(hint)
    if hint is JsonValue:
        inner = ()
    elif isinstance(hint, TypeAliasType):
        inner = (hint.__value__,)
    elif classes and _structured(hint):
        inner = _hints(cast("type[Any]", hint)).values()
    for one in inner:
        yield from _within(one, seen, classes=classes)


def _leads(hint: object) -> bool:
    """Whether a marked field can stand inside a value of this declared type."""
    return any(_structured(h) and marked(cast("type[Any]", h)) for h in _within(hint, set(), classes=True))


def _any_dict(hint: object) -> bool:
    """Whether a value of this declared type may be, or list, a dictionary."""
    return any(h is JsonValue or get_origin(h) is dict for h in _within(hint, set(), classes=False))
