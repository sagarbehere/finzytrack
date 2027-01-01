"""Recipe format 3, as models (B-core B.1; ADR-0029 as amended 2026-12-14; INV-08; S2500).

A format 3 document is a closed object (ADR-0038's B-core amendment): every model forbids unknown keys and is strict
(no `"1"` read as 1, no `1` as `true`), so the checker's stage 2 locates every unknown key, wrong type and wrong enum
(`app.recipes.usecases.check`). The keys are B.1's, each with its meaning there. `contracts/recipe.v3.schema.json` is
generated from `Dashboard` (EP-16; `backend/scripts/export_recipe_schema.py`).

A visualization's own keys are models too (`app.recipes.format.viz`, S2502). **Left to the catalog's stage 4**
(`app.recipes.usecases.stage4`): an `fn` step's function and `args`, a generator's name and arguments, `optionsFrom`'s
sources, a link's query keys per page, a `ledger` step's spec (`app.recipes.catalog.ledger`, S2522). **Left to their
own slices:** a column type's words (BC6a), and the colour grammar and INV-09's scan of option strings (stage 6, BC5).
Stage 3 checks what the keys here name (`app.recipes.core.references`).

**The count limits are stated in the schema** (B.1 "Count limits"; BL-2500): every list has its `maxItems` and every
open map its `maxProperties`, from `app.recipes.core.limits`, so an editor or an AI app reading the schema sees them;
the checker refuses an over-limit place before this shape check, with one `TOO_MANY` issue.

**Unions** pick their branch by the value's own shape (`Discriminator`), so a wrong value gets one issue at its place,
never one per branch: a step by its `kind`, a default or an options list by whether it is a generator object.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Final, Literal, Self, cast

from pydantic import BaseModel, Discriminator, Field, JsonValue, Tag, model_validator

from app.recipes.core.limits import (
    MAX_ACTIONS,
    MAX_COLUMNS,
    MAX_ENTRIES,
    MAX_INPUTS,
    MAX_KEYS,
    MAX_NAME,
    MAX_OPTIONS,
    MAX_PARAMS,
    MAX_SHARED_STEPS,
    MAX_STEPS,
    MAX_WIDGETS,
)
from app.recipes.format.viz import Visualization

__all__ = [
    "ID_PATTERN",
    "Dashboard",
    "Layout",
    "Param",
    "Step",
    "StepKind",
    "Widget",
    "WidgetParam",
]

ID_PATTERN: Final = r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$"
LENGTH_PATTERN: Final = r"^[0-9]+(\.[0-9]+)?(px|rem|em)$"

type Scalar = str | int | float | bool
Id = Annotated[str, Field(pattern=ID_PATTERN)]
Text = Annotated[str, Field(min_length=1)]


class Gen(BaseModel, extra="allow", strict=True, frozen=True, json_schema_extra={"maxProperties": MAX_KEYS}):
    """A generator, resolved on the backend at run time (`{"$gen": name, …args}`; B.1 "Generators"); its name and
    arguments are the generators catalog's (stage 4)."""

    gen: Text = Field(alias="$gen")


def _gen_or(other: str) -> Callable[[object], str]:
    """A discriminator: a generator object when the value has `$gen`, else `other`."""

    def pick(value: object) -> str:
        if isinstance(value, dict) and "$gen" in value:
            return "gen"
        if isinstance(value, Gen):
            return "gen"
        return other

    return pick


class Option(BaseModel, extra="forbid", strict=True, frozen=True):
    """One literal choice of a `select` parameter."""

    value: str | int | float
    label: str


class ShowWhen(BaseModel, extra="forbid", strict=True, frozen=True):
    """Show this parameter's control only while `param` equals `equals`."""

    param: Text
    equals: Scalar


Default = Annotated[
    Annotated[Gen, Tag("gen")] | Annotated[Scalar, Tag("value")],
    Discriminator(_gen_or("value")),
]
Options = Annotated[
    Annotated[Gen, Tag("gen")] | Annotated[list[Option], Field(max_length=MAX_OPTIONS), Tag("list")],
    Discriminator(_gen_or("list")),
]


class Param(BaseModel, extra="forbid", strict=True, frozen=True):
    """A dashboard parameter (B.1 "Parameter"): `name` is the SQL `:name`."""

    name: Annotated[str, Field(min_length=1, max_length=MAX_NAME)]
    label: str | None = None
    type: Literal["date", "select", "number", "boolean"]
    default: Default | None = None
    options: Options | None = None
    optionsFrom: Text | None = None
    min: int | float | None = None
    max: int | float | None = None
    minParam: Text | None = None
    maxParam: Text | None = None
    hidden: bool | None = None
    allowAll: bool | None = None
    showWhen: ShowWhen | None = None


class WidgetParam(Param, extra="forbid", strict=True, frozen=True):
    """A widget parameter: as a dashboard's, and `inherits` (B-boards B.8 item 21): with no value of its own it takes
    the dashboard parameter of its name."""

    inherits: bool | None = None


class Period(BaseModel, extra="forbid", strict=True, frozen=True):
    """The parameters that make the period: `{year, month?}` or `{from, to}` (B.1)."""

    year: Text | None = None
    month: Text | None = None
    from_: Text | None = Field(default=None, alias="from")
    to: Text | None = None

    @model_validator(mode="after")
    def _one_form(self) -> Self:
        by_year = self.year is not None
        by_range = self.from_ is not None or self.to is not None
        if by_year == by_range or (by_range and (self.from_ is None or self.to is None)) or (by_range and self.month):
            msg = 'a period is {"year", "month"?} or {"from", "to"}'
            raise ValueError(msg)
        return self


class Layout(BaseModel, extra="forbid", strict=True, frozen=True):
    """The dashboard's grid (B.1 "Layout")."""

    columns: Annotated[int, Field(ge=1)]
    gap: Annotated[str, Field(pattern=LENGTH_PATTERN)] | None = None
    rowHeight: Annotated[str, Field(pattern=LENGTH_PATTERN)] | None = None


def _type_form(value: object) -> str:
    return "a list" if isinstance(value, list) else "a text"


# By its form (a tag, as `Step`'s): a list with a wrong entry is said to have one, and never that it should be a text
ColumnType = Annotated[
    Annotated[Text, Tag("a text")] | Annotated[list[Text], Field(max_length=MAX_ENTRIES), Tag("a list")],
    Discriminator(_type_form),
]
Columns = Annotated[dict[str, ColumnType], Field(max_length=MAX_COLUMNS)]
"""Each column's type, or an amount's type and the column with its day (`["money:currency", "day:as_of"]`); which words
are types is stage 4's (`app.recipes.core.frames.column_type`)."""


class SqlStep(BaseModel, extra="forbid", strict=True, frozen=True):
    """One SELECT or WITH over the ledger's views; `inputs` the earlier steps it reads as `steps.<id>`."""

    id: Id
    kind: Literal["sql"]
    sql: Text
    inputs: Annotated[list[Text], Field(max_length=MAX_INPUTS)] | None = None
    columns: Columns | None = None


class BqlStep(BaseModel, extra="forbid", strict=True, frozen=True):
    """A BQL query (SELECT, BALANCES, JOURNAL, PRINT)."""

    id: Id
    kind: Literal["bql"]
    bql: Text
    columns: Columns | None = None


class LedgerStep(BaseModel, extra="forbid", strict=True, frozen=True):
    """Finzytrack's finance measures on the kernel (B.4); the spec's schema is the catalog's (stage 4: the `ledger` step
    kind's `args`)."""

    id: Id
    kind: Literal["ledger"]
    ledger: Annotated[dict[str, JsonValue], Field(max_length=MAX_KEYS)]


class FnStep(BaseModel, extra="forbid", strict=True, frozen=True):
    """One catalog function over earlier frames or parameters; its `args` are checked by the catalog (stage 4)."""

    id: Id
    kind: Literal["fn"]
    fn: Text
    inputs: Annotated[list[Text], Field(max_length=MAX_INPUTS)] | None = None
    args: Annotated[dict[str, JsonValue], Field(max_length=MAX_KEYS)] | None = None


def _kind(value: object) -> str | None:
    kind: object = (
        cast("dict[str, object]", value).get("kind") if isinstance(value, dict) else getattr(value, "kind", None)
    )
    return f"{kind} step" if kind in ("sql", "bql", "ledger", "fn") else None


StepKind = Literal["sql", "bql", "ledger", "fn"]
"""The step kinds (B.1 "Step kinds"): the catalog's `step_kinds`."""


# The tags differ from every key, so an error's place in the data is never read through a tag (`check._walk`).
Step = Annotated[
    Annotated[SqlStep, Tag("sql step")]
    | Annotated[BqlStep, Tag("bql step")]
    | Annotated[LedgerStep, Tag("ledger step")]
    | Annotated[FnStep, Tag("fn step")],
    Discriminator(
        _kind,
        custom_error_type="step_kind",
        custom_error_message='a step\'s "kind" is "sql", "bql", "ledger" or "fn"',
    ),
]


class Widget(BaseModel, extra="forbid", strict=True, frozen=True):
    """One card of the dashboard (B.1 "Widget")."""

    id: Id
    title: Text
    description: str | None = None
    helpText: str | None = None
    area: Text | None = None
    params: Annotated[list[WidgetParam], Field(max_length=MAX_PARAMS)] | None = None
    period: Period | None = None
    steps: Annotated[list[Step], Field(max_length=MAX_STEPS)] | None = None
    output: Text | None = None
    visualization: Visualization


class Origin(BaseModel, extra="forbid", strict=True, frozen=True):
    """The shipped dashboard this one was made from (written by Finzytrack)."""

    id: Id
    version: Annotated[int, Field(ge=0)]


class MetadataHint(BaseModel, extra="forbid", strict=True, frozen=True):
    """An offer shown above the dashboard when items of `scope` lack metadata it knows."""

    scope: Literal["commodity", "account", "income-account"]
    text: Text


class Dashboard(BaseModel, extra="forbid", strict=True, frozen=True):
    """A dashboard recipe, format 3 (B.1 "Dashboard")."""

    schemaVersion: Literal[3]
    id: Id
    version: Annotated[int, Field(ge=0)] | None = None
    title: Text
    description: str | None = None
    origin: Origin | None = None
    metadataHint: MetadataHint | None = None
    actions: Annotated[list[Literal["update-prices"]], Field(max_length=MAX_ACTIONS)] | None = None
    params: Annotated[list[Param], Field(max_length=MAX_PARAMS)] | None = None
    period: Period | None = None
    steps: Annotated[list[Step], Field(max_length=MAX_SHARED_STEPS)] | None = None
    layout: Layout
    widgets: Annotated[list[Widget], Field(min_length=1, max_length=MAX_WIDGETS)]
