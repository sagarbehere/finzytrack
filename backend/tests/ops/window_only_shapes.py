"""Ways to write a window-only mark, or to hide one (S1531 fix round 1): the security red team's and the verifier's
shapes, each as a field's type with a value that holds `QUOTED`. `FIELDS` stand in a model's field and in a details
dataclass's alike; `MODELS` are whole output models, with what only a model can do.

Each must be refused by `app.ops.window_only.problems`, or its text taken out (`tests/ops/test_window_only.py`)."""

from __future__ import annotations

import dataclasses
from collections import deque
from collections.abc import Iterable, Mapping, Sequence
from enum import Enum, Flag, IntFlag
from types import MappingProxyType
from typing import (
    Annotated,
    Any,
    ClassVar,
    Final,
    Literal,
    NamedTuple,
    NewType,
    TypedDict,
    TypeVar,
    cast,
    override,
)

import typing_extensions as te
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    Json,
    JsonValue,
    PlainSerializer,
    PrivateAttr,
    RootModel,
    SerializeAsAny,
    WithJsonSchema,
    computed_field,
    field_serializer,
    model_serializer,
)
from pydantic.json_schema import SkipJsonSchema

from app.ops.envelope import ft_type
from app.ops.fields import Untrusted
from app.platform.window_only import WINDOW_ONLY_KEY, WindowOnly

QUOTED: Final = "STATEMENT 0042 J DOE"


class Row(BaseModel, frozen=True):
    row: int
    raw_line: Annotated[Untrusted | None, WindowOnly]


@dataclasses.dataclass(frozen=True)
class Record:
    row: int
    raw: Annotated[str, WindowOnly]


class Bare(BaseModel):
    a: int


class Holder(BaseModel):
    rows: list[Row]


class Unmarks(Row, frozen=True):
    raw_line: str | None


@dataclasses.dataclass(frozen=True)
class UnmarksRecord(Record):
    raw: str


ROW: Final = Row(row=1, raw_line=QUOTED)
RECORD: Final = Record(1, QUOTED)

type Generic1[T] = Annotated[T, WindowOnly]
type GenericList[T] = list[Annotated[T, WindowOnly]]
type GenericFixed[T] = tuple[T, Row]
type GenericSet[T] = dict[T, set[Row]]
type PlainAlias = Annotated[str, WindowOnly]
type Rows = list[Row]
Older = te.TypeAliasType("Older", Annotated[str, WindowOnly])  # noqa: UP040 (the older library's own class)
Renamed = NewType("Renamed", str)
RenamedRow = NewType("RenamedRow", Row)
RenamedMark = NewType("RenamedMark", Annotated[str, WindowOnly])  # pyright: ignore[reportGeneralTypeIssues]
type Free = list[JsonValue]
type Tree = list[Tree] | Row | None
type RecordTree = tuple[RecordTree, ...] | Record | None


class OfRow(Enum):
    A = ROW


class Bits(Flag):
    R = 1
    W = 2


class IntBits(IntFlag):
    R = 1
    W = 2


class MarkedEnum(WindowOnly, Enum):
    A = QUOTED


Bound = TypeVar("Bound", bound=Row)


class Named(NamedTuple):
    r: Row


class Typed(TypedDict):
    r: Row


class TypedLater(te.TypedDict):
    raw: Annotated[str, WindowOnly]


def same(v: Any) -> Any:
    return v


FIELDS: Final[dict[str, tuple[Any, Any]]] = {
    "a generic alias": (Generic1[str], QUOTED),
    "a generic alias or null": (cast("Any", Generic1[str]) | None, QUOTED),
    "a generic alias of a list": (GenericList[str], [QUOTED]),
    "a generic alias with a row": (GenericFixed[int], (1, ROW)),
    "a generic alias with a set": (GenericSet[str], {"a": {ROW}}),
    "a plain alias": (PlainAlias, QUOTED),
    "typing_extensions' alias": (Older, QUOTED),
    "a NewType of a marked row": (RenamedRow, ROW),
    "a NewType": (Renamed, QUOTED),
    "a set of NewType": (set[RenamedRow], {ROW}),
    "a set of a type variable": (set[cast("Any", Bound)], {ROW}),
    "on a list's item": (list[Annotated[str, WindowOnly]], [QUOTED]),
    "on a union's branch": (cast("Any", Annotated[str, WindowOnly]) | None, QUOTED),
    "under a second Annotated": (Annotated[Annotated[str, WindowOnly] | None, Field(description="x")], QUOTED),
    "a set": (set[Row], {ROW}),
    "a frozenset": (frozenset[Row], frozenset({ROW})),
    "a bare set": (set, {ROW}),
    "a bare list": (list, [ROW]),
    "a dictionary's key": (dict[Row, int], {ROW: 1}),
    "a dictionary's key, a record": (dict[Record, int], {RECORD: 1}),
    "a Sequence": (Sequence[Row], (ROW,)),
    "a Mapping": (Mapping[str, Row], MappingProxyType({"a": ROW})),
    "an Iterable": (Iterable[Any], [ROW]),
    "Any, a set": (Any, {ROW}),
    "Any, a deque": (Any, deque([ROW])),
    "Any, a row": (Any, ROW),
    "Any, a record": (Any, RECORD),
    "object": (object, {ROW}),
    "any model": (BaseModel, ROW),
    "a class itself": (type[Row] | int, 1),
    "a NamedTuple": (Named, Named(ROW)),
    "a TypedDict": (Typed, {"r": ROW}),
    "typing_extensions' TypedDict": (TypedLater, {"raw": QUOTED}),
    "Json": (Json[Annotated[str, WindowOnly]], f'"{QUOTED}"'),
    "Final": (Final[Annotated[str, WindowOnly]], QUOTED),
    "SerializeAsAny": (SerializeAsAny[Bare], ROW),
    "a schema of its own, after": (
        Annotated[str, WindowOnly, WithJsonSchema({"type": "string", "description": "the raw line"})],
        QUOTED,
    ),
    "a schema of its own, before": (Annotated[str, WithJsonSchema({"type": "string"}), WindowOnly], QUOTED),
    "no schema": (Annotated[SkipJsonSchema[str], WindowOnly], QUOTED),
    "a serializer after": (Annotated[str, WindowOnly, PlainSerializer(same, return_type=str)], QUOTED),
    "a serializer before": (Annotated[str, PlainSerializer(same, return_type=str), WindowOnly], QUOTED),
    "a validator": (Annotated[str, AfterValidator(same), WindowOnly], QUOTED),
    "another brand after": (Annotated[str, WindowOnly, ft_type("UntrustedText")], QUOTED),
    "the key by hand": (Annotated[str, Field(json_schema_extra={WINDOW_ONLY_KEY: True})], QUOTED),
    "the key by hand, on an item": (list[Annotated[str, Field(json_schema_extra={WINDOW_ONLY_KEY: True})]], [QUOTED]),
    "a class that unmarks": (Unmarks, Unmarks(row=1, raw_line=QUOTED)),
    "a record that unmarks": (UnmarksRecord, UnmarksRecord(1, QUOTED)),
    "a NewType of a mark": (RenamedMark, QUOTED),
    "a marked row or JSON": (Row | JsonValue, {"raw_line": QUOTED}),
    "a model of marked rows or JSON": (Holder | JsonValue, {"rows": [{"raw_line": QUOTED}]}),
    "a marked row or a dictionary": (Row | dict[str, str], {"raw_line": QUOTED}),
    "marked rows or lists of JSON": (list[Row] | list[JsonValue], [{"raw_line": QUOTED}]),
    "a marked row or an alias of JSON": (Row | Free | None, {"raw_line": QUOTED}),
    "a marked record or JSON": (Record | JsonValue, {"raw": QUOTED}),
    "a marked record or a dictionary": (Record | dict[str, str], {"raw": QUOTED}),
    "an enum of a row": (OfRow, OfRow.A),
    "a tree of rows": (Tree, [[ROW], None]),
    "a tree of records": (RecordTree, ((RECORD,), None)),
    "the key as a text": (Annotated[str, WINDOW_ONLY_KEY], QUOTED),
    "the mark's name as a text": (Annotated[str, "WindowOnly"], QUOTED),
    "the mark in a list": (Annotated[str, [WindowOnly]], QUOTED),
    "the key in a dictionary": (Annotated[str, {WINDOW_ONLY_KEY: True}], QUOTED),
    "the mark or null": (Annotated[str, WindowOnly | None], QUOTED),
    "the key as a text, on an item": (list[Annotated[str, WINDOW_ONLY_KEY]], [QUOTED]),
    "an enum that is a mark": (MarkedEnum, MarkedEnum.A),
    "a flag": (Bits, Bits.R | Bits.W),
    "a whole-number flag": (IntBits, IntBits.R | IntBits.W),
    "a Literal of bytes": (Literal[b"a"], b"a"),
    "a Literal of a flag": (Literal[Bits.R], Bits.R),
    "a Literal of an enum of a row": (Literal[OfRow.A], OfRow.A),
    "a Literal of an enum that is a mark": (Literal[MarkedEnum.A], MarkedEnum.A),
    "a field left out by a function": (Annotated[str, Field(exclude_if=bool)], QUOTED),
    "the one form, limited": (Annotated[str, Field(max_length=99, pattern="S"), WindowOnly], QUOTED),
    "the one form": (Annotated[str, WindowOnly], QUOTED),
    "the one form, a list": (Annotated[list[str], WindowOnly], [QUOTED]),
    "a row": (Row, ROW),
    "a record": (Record, RECORD),
    "rows": (list[Row], [ROW]),
    "records": (tuple[Record, ...], (RECORD,)),
    "rows by an alias": (Rows, [ROW]),
    "a union of rows": (Row | Bare | None, ROW),
    "a union of records": (Record | None, RECORD),
    "deep rows": (dict[str, list[tuple[Row, ...]]], {"a": [(ROW, ROW)]}),
    "deep records": (dict[str, list[tuple[Record, int]]], {"a": [(RECORD, 1)]}),
}

ALLOWED_IN_MODELS: Final = frozenset(
    {"the one form", "the one form, a list", "another brand after", "a row", "rows", "rows by an alias",
     "a union of rows", "deep rows", "Final", "the one form, limited", "a tree of rows"}
)  # fmt: skip
ALLOWED_IN_DETAILS: Final = frozenset(
    {"the one form", "the one form, a list", "another brand after", "a record", "records", "a union of records",
     "deep records", "the one form, limited", "a tree of records"}
)  # fmt: skip


class ByExtra(BaseModel):
    model_config = ConfigDict(extra="allow")
    __pydantic_extra__: dict[str, Annotated[str, WindowOnly]]  # pyright: ignore[reportIncompatibleVariableOverride]


class ByExtraSet(BaseModel):
    model_config = ConfigDict(extra="allow")
    __pydantic_extra__: dict[str, frozenset[Row]]  # pyright: ignore[reportIncompatibleVariableOverride]


class Aliased(BaseModel):
    raw: Annotated[str, WindowOnly] = Field(serialization_alias="lineText")


class ByAlias(BaseModel):
    model_config = ConfigDict(serialize_by_alias=True)
    raw: Annotated[str, WindowOnly] = Field(serialization_alias="lineText")


class Defaulted(BaseModel):
    raw: Annotated[str, WindowOnly] = Field(default=QUOTED, examples=[QUOTED])


class Excluded(BaseModel):
    raw: Annotated[str, WindowOnly] = Field(exclude=True)


class ReadByAlias(BaseModel):
    raw: Annotated[str, WindowOnly] = Field(alias="lineText")


def mark_by_hand(schema: dict[str, Any]) -> None:
    schema[WINDOW_ONLY_KEY] = True


class ByFunction(BaseModel):
    raw: str = Field(json_schema_extra=mark_by_hand)


class Mixin:
    raw: Annotated[str, WindowOnly]


class MixedIn(Mixin, BaseModel):
    a: int


class MixedInAgain(Mixin, BaseModel):
    raw: str


class IsAMark(BaseModel, WindowOnly):
    raw: str


class ParentDefault(BaseModel):
    r: Row = ROW


class Examples(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{"raw": QUOTED}]})
    raw: Annotated[str, WindowOnly]


class Box[T](BaseModel):
    v: T


class BoxedMark(BaseModel):
    g: Box[Annotated[str, WindowOnly]]


class BareBox(BaseModel):
    g: Box  # pyright: ignore[reportMissingTypeArgument]


class Root(RootModel[list[Row]]):
    pass


class InRoot(BaseModel):
    x: Root


class Tolerant(BaseModel):
    raw: Annotated[str, WindowOnly]

    @computed_field
    @property
    def up(self) -> str:
        return getattr(self, "raw", "-")


class FromPrivate(BaseModel):
    raw: Annotated[str, WindowOnly]
    _kept: str = PrivateAttr(default="")

    @override
    def model_post_init(self, _context: Any) -> None:
        self._kept = self.raw

    @computed_field
    @property
    def up(self) -> str:
        return self._kept


class ComputesRow(BaseModel):
    @computed_field
    @property
    def r(self) -> Any:
        return ROW


class ComputesMark(BaseModel):
    @computed_field
    @property
    def r(self) -> Annotated[str, WindowOnly]:
        return QUOTED


class WritesItself(BaseModel):
    raw: Annotated[str, WindowOnly]

    @model_serializer(mode="plain")
    def write(self) -> dict[str, Any]:
        return {"raw": self.__dict__.get("raw", "-")}


class WritesField(BaseModel):
    n: int

    @field_serializer("n")
    def write(self, _v: int) -> Any:
        return ROW


class DescribesItself(BaseModel):
    raw: Annotated[str, WindowOnly]

    @classmethod
    @override
    def __get_pydantic_json_schema__(cls, core_schema: Any, handler: Any) -> dict[str, Any]:
        return {"type": "object", "properties": {"raw": {"type": "string"}}}


class Unresolved(BaseModel):
    x: set[NeverDefined]  # noqa: F821  # pyright: ignore[reportUndefinedVariable]


class Tagged(BaseModel):
    k: Literal["a"]
    raw: Annotated[str, WindowOnly]


class Other(BaseModel):
    k: Literal["b"]
    n: int


class TaggedUnion(BaseModel):
    x: Annotated[Tagged | Other, Field(discriminator="k")]


class KeepsClassVar(BaseModel):
    raw: Annotated[str, WindowOnly]
    note: ClassVar[str] = "not a field"


MODELS: Final[dict[type[BaseModel], BaseModel]] = {
    ByExtra: ByExtra.model_validate({"raw": QUOTED}),
    ByExtraSet: ByExtraSet.model_validate({"raw": frozenset({ROW})}),
    Aliased: Aliased.model_construct(raw=QUOTED),
    ByAlias: ByAlias.model_construct(raw=QUOTED),
    Defaulted: Defaulted(),
    Excluded: Excluded(raw=QUOTED),
    ReadByAlias: ReadByAlias.model_construct(raw=QUOTED),
    ByFunction: ByFunction(raw=QUOTED),
    MixedIn: MixedIn.model_construct(a=1, raw=QUOTED),
    MixedInAgain: MixedInAgain(raw=QUOTED),
    IsAMark: IsAMark(raw=QUOTED),
    ParentDefault: ParentDefault(),
    Examples: Examples(raw=QUOTED),
    BoxedMark: BoxedMark.model_construct(g=Box[Annotated[str, WindowOnly]](v=QUOTED)),
    BareBox: BareBox.model_construct(g=Box[Any](v={ROW})),
    InRoot: InRoot(x=Root([ROW])),
    Tolerant: Tolerant(raw=QUOTED),
    FromPrivate: FromPrivate(raw=QUOTED),
    ComputesRow: ComputesRow(),
    ComputesMark: ComputesMark(),
    WritesItself: WritesItself(raw=QUOTED),
    WritesField: WritesField(n=1),
    DescribesItself: DescribesItself(raw=QUOTED),
    Unresolved: Unresolved.model_construct(x={ROW}),
    Box[Row]: Box[Row](v=ROW),
    TaggedUnion: TaggedUnion(x=Tagged(k="a", raw=QUOTED)),
    KeepsClassVar: KeepsClassVar(raw=QUOTED),
}
ALLOWED_MODELS: Final = frozenset({Box[Row], BoxedMark, TaggedUnion, KeepsClassVar})
