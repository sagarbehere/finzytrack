"""No input of a stage or a propose takes a value of another JSON kind than it states (BL-1573, S1532): a boolean for a
number (`true` as the revision 1), a text for a number (`"2"`), a number or a text for `true` or `false` (`1` for a
constant `true`). Pydantic's default mode converts each, so a call states a revision it never read, or changes every
line by `1`.

The inventory is built by behaviour: every field of every input model of the registry's stages and proposes, and of
every model reached from it (through optional types, unions, lists, tuples, sets, mappings and type aliases), is given
each value of `PROBES`; the field takes it wrongly when it accepts it and what comes out is a number or a boolean of
another kind. `KNOWN` names the fields of other areas that still do, each with its reason; one that is strict now, or
gone, fails. Import has none.

Stated limits: a validator of the whole model is not run, so a field it alone protects would be reported; a text is
tried as each number's lowest allowed value only; what comes out as neither number nor boolean (a date read from a
number) is not judged.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated, Any, Final, Literal, TypeAliasType, cast, get_args, get_origin

from pydantic import BaseModel, BeforeValidator, Field, StrictBool, StrictInt, TypeAdapter, ValidationError

from app.main import REGISTRY

INDEX: Final = "BL-1575: which posting a call names; the review shows the change before it is saved"
FLAG: Final = "BL-1575: a plain yes or no, not a constant; 1 means yes to every JSON writer that sends it"
REVISION: Final = "BL-1575: a wrong revision is still refused (DRAFT_STALE)"
COUNT: Final = "BL-1575: a count compared with the lines found"
KNOWN: Final[dict[str, str]] = {
    "AtStep.count": COUNT,
    "MarkReviewed.flagged": FLAG,
    "MarkReviewed.reviewed": FLAG,
    "MetaEdit.source_index": INDEX,
    "PostingEdit.source_index": INDEX,
    "PostingRemove.source_index": INDEX,
    "ProposeChanges.expected_revision": REVISION,
    "ProposeCheckDelete.with_pad": FLAG,
    "StageDraft.expected_revision": REVISION,
    "StepInput.reached_off_screen": FLAG,
    "TransactionFilters.docs_count": COUNT,
    "TransactionFilters.unbalanced": "the text `true` only, as the query string of the lists writes it (S0253)",
}
"""The fields of other areas that take one still, by model and name."""


def _plain(t: Any) -> Any:
    """The type under its aliases and `Annotated`."""
    while True:
        if isinstance(t, TypeAliasType):
            t = t.__value__
        elif get_origin(t) is Annotated:
            t = get_args(t)[0]
        else:
            return t


def _is_model(t: Any) -> bool:
    return isinstance(t, type) and issubclass(t, BaseModel)


def _kind(v: object) -> str:
    if isinstance(v, bool):
        return "boolean"
    return "number" if isinstance(v, int | float) else "text" if isinstance(v, str) else "other"


def _lowest(schema: Any) -> Iterator[int]:
    """Each lowest number a JSON schema allows, wherever it stands."""
    if isinstance(schema, dict):
        for key, value in cast("dict[str, Any]", schema).items():
            if key in ("minimum", "exclusiveMinimum") and isinstance(value, int | float):
                yield int(value) + (key == "exclusiveMinimum")
            yield from _lowest(value)
    elif isinstance(schema, list):
        for value in cast("list[Any]", schema):
            yield from _lowest(value)


PROBES: Final[tuple[object, ...]] = (True, False, 0, 1, 0.0, 1.0, "0", "1", "true", "false")


def _wrongly_taken(annotation: Any) -> list[object]:
    """The values an input of this type takes as a number or a boolean they are not."""
    adapter: TypeAdapter[Any] = TypeAdapter(annotation)
    lowest = tuple(str(n) for n in _lowest(adapter.json_schema()))
    taken: list[object] = []
    for value in (*PROBES, *lowest):
        try:
            out = adapter.validate_python(value)
        except ValidationError:
            continue
        if _kind(out) in ("number", "boolean") and _kind(out) != _kind(value):
            taken.append(value)
    return taken


def _of_type(where: str, annotation: Any, seen: set[type]) -> Iterator[tuple[str, list[object]]]:
    plain = _plain(annotation)
    if _is_model(plain):
        yield from fields_of(plain, seen)
        return
    yield where, _wrongly_taken(annotation)
    if get_origin(plain) is not Literal:
        for part in get_args(plain):
            if part is not ... and part is not type(None):
                inner = _plain(part)
                # a union's own members are judged by the union; what one holds is judged by itself
                if _is_model(inner) or (get_origin(inner) is not None and get_origin(inner) is not Literal):
                    yield from _of_type(where, part, seen)
                elif get_origin(plain) in (list, tuple, set, frozenset, dict):
                    yield where, _wrongly_taken(part)


def fields_of(model: type[BaseModel], seen: set[type]) -> Iterator[tuple[str, list[object]]]:
    """Every field of `model` and of the models it reaches, with what it takes wrongly (the module's docstring)."""
    if model in seen:
        return
    seen.add(model)
    for name, field in model.model_fields.items():
        yield from _of_type(f"{model.__name__}.{name}", field.rebuild_annotation(), seen)


def wrong(model: type[BaseModel]) -> set[str]:
    return {where for where, taken in fields_of(model, set()) if taken}


INPUTS = [op for op in REGISTRY.ops if op.kind in ("stage", "propose")]


def test_no_stage_or_propose_takes_a_value_of_another_kind() -> None:
    assert {op.name: found for op in INPUTS if (found := wrong(op.input) - KNOWN.keys())} == {}


def test_every_known_exception_is_still_one_and_none_is_imports() -> None:
    found = {where: op.name for op in INPUTS for where in wrong(op.input)}
    assert found.keys() == KNOWN.keys()
    assert [name for name in found.values() if name.startswith("import.")] == []


def test_the_inventory_reaches_the_fields_it_is_for() -> None:
    """Counted in: every operation of the two kinds, and the nested fields the row names."""
    reached = {where for op in INPUTS for where, _ in fields_of(op.input, set())}
    assert len(INPUTS) == sum(op.kind in ("stage", "propose") for op in REGISTRY.ops) > 20
    assert {
        "AddBlank.expected_revision",
        "DraftEdit.remove",
        "DraftScope.all",
        "LinePostingEdit.index",
        "StageRows.expected_revision",
        "UpdateDrafts.expected_revision",
    } <= reached


type _Aliased = Annotated[int, Field(ge=1)]


class _Inner(BaseModel):
    x: int


class _Wrong(BaseModel):
    number: int
    bounded: int | None = Field(default=None, ge=5)
    real: float
    aliased: _Aliased
    listed: list[int]
    mapped: dict[str, int]
    either: int | list[str]
    constant: Literal[True] | None = None
    one: Literal[1]
    flag: bool
    inner: list[_Inner] | None = None


class _Right(BaseModel):
    number: StrictInt
    listed: list[StrictInt]
    constant: Annotated[Literal[True], BeforeValidator(lambda v: v if v is True else "no")] | None = None
    flag: StrictBool
    text: str
    words: Literal["1", "true"]


def test_each_shape_that_must_not_pass_is_found() -> None:
    names = {f"_Wrong.{n}" for n in _Wrong.model_fields if n != "inner"}
    assert wrong(_Wrong) == names | {"_Inner.x"}


def test_strict_types_pass() -> None:
    assert wrong(_Right) == set()
