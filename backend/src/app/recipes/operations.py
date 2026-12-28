"""The dashboards slice's operations (B-core B.11; ADR-0073: an operation first, its MCP tool from the registry; S2500,
S2502).

`dashboards.catalog` (S2502, BC2) answers what a recipe can use: an index of the catalog's sections with each entry's
name and one line, a section's index, or one entry whole with its schema and example, so an AI app fetches only what it
needs (B.8). Scope `app`: it reads nothing of a workspace and answers with none open (F19). Its one cap: a section or
entry name is at most 64 characters (`MAX_NAME`), refused before anything is looked up. Every text it answers is ours.

`dashboards.validate` checks a recipe before it is saved: the checker's stages 1-4 now (`app.recipes.usecases.check`),
stages 6 and 7 as BC5 adds them. Scope `config`: it reads no ledger and opens no mirror (F19), so its answer
carries no `ledger_version`; stage 5, which needs the ledger, runs only in `dashboards.run {check_only}` (BC6a). It
takes the recipe as `text` (the editor's, so issues carry line and column) or as `document` (an AI's object); `{id}`, a
stored dashboard, comes with the store (BC4; BL-2500).

**Untrusted text** (B.3, [RR-F14]; shared-layer §4.4): an issue carries its code's template and the template's values,
never a sentence composed with recipe text, and every text an AI gets from the recipe is marked: `args` as
`x-ft-untrusted-cells` (each value inside wrapped; a value of ours among them, such as a suggested key, is wrapped too;
its keys are the template's hole names, ours), `path`, `widget` and `step` as `UntrustedText`. `suggestion` is a key of
our own models. **The document is one untrusted text** (ADR-0038's B-core amendment: "to AI callers a recipe document
is one untrusted text"): the version 3 document written as JSON, so its keys reach an AI wrapped with its values (a
mark on an object wraps only its values; S2500 V1-F4).

**Bounded answers** (S2500 V1-F2, fix rounds 2 and 3): at most `MAX_ISSUES` issues and `MAX_ISSUE_BYTES` of them as
this answer writes them, the first in the list's order, and `issues_total`, the count of all of them (the owner's "Cap
now, page later", 2026-12-26); a recipe over one of the format's count limits gets `TOO_MANY` issues only (B-core B.1).
"""

from __future__ import annotations

import json
from typing import Annotated, Any, Final, Literal, Self

from pydantic import BaseModel, Field, JsonValue, StrictInt, StrictStr, model_validator

from app.ops.context import OpContext
from app.ops.fields import Untrusted
from app.ops.op import Op
from app.platform.errors import ErrorCode, error
from app.recipes.catalog.registry import SECTIONS, Entry, catalog
from app.recipes.core.issues import Code, Issue
from app.recipes.usecases.check import Checked, FormatNewer, RecipeTooLarge, check_text, check_value

__all__ = [
    "CATALOG",
    "OPERATIONS",
    "VALIDATE",
    "CatalogInput",
    "CatalogOutput",
    "RecipeIssue",
    "ValidateInput",
    "ValidateOutput",
]


class ValidateInput(BaseModel, frozen=True, extra="forbid"):
    """The recipe to check: its `text` (JSON, as written in the editor) or its `document` (a JSON object); exactly
    one."""

    text: StrictStr | None = None
    document: dict[str, Any] | None = None  # any JSON: the MCP server reads a fraction as a Decimal (RT-M1)

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        if (self.text is None) == (self.document is None):
            msg = "give exactly one of text and document"
            raise ValueError(msg)
        return self


class RecipeIssue(BaseModel, frozen=True):
    """One located issue (`app.recipes.core.issues`): the window composes its sentence from `template` and `args`, and
    puts the place in front from `widget` and `step`; `path` is the JSON Pointer of the value (an AI's place, never
    shown); `line` and `column` are in the text sent, when text was sent."""

    severity: Literal["error", "warning", "note"]
    code: Code
    template: str
    args: Annotated[dict[str, StrictStr | StrictInt], Field(json_schema_extra={"x-ft-untrusted-cells": True})]
    path: Untrusted
    widget: Untrusted | None
    step: Untrusted | None
    line: int | None
    column: int | None
    suggestion: str | None


class ValidateOutput(BaseModel, frozen=True):
    """The issues, errors first, then warnings, then notes, each in the document's order; and the version 3 document,
    as JSON text, when its shape is right (`null` when it is not, or did not parse)."""

    issues: list[RecipeIssue]
    issues_total: int
    """How many issues the recipe has: `issues` lists at most 1,000 of them and 256 KiB, errors first."""
    document: Untrusted | None
    """The version 3 document, written as JSON text."""


def _issue(found: Issue) -> RecipeIssue:
    return RecipeIssue(
        severity=found.severity,
        code=found.code,
        template=found.template,
        args=dict(found.args),
        path=found.path,
        widget=found.widget,
        step=found.step,
        line=found.line,
        column=found.column,
        suggestion=found.suggestion,
    )


def validate(ctx: OpContext, inp: ValidateInput) -> ValidateOutput:
    """The checker; of `ctx` only the app's SQL-check children are read: nothing of the workspace is (F19)."""
    try:
        children = ctx.app.sql_children  # at most DEFAULT_CHILDREN SQL checks' children at once (RT2-L2)
        checked: Checked = (
            check_text(inp.text, children) if inp.text is not None else check_value(inp.document, children)
        )
    except RecipeTooLarge:
        raise error(ErrorCode.RECIPE_TOO_LARGE) from None
    except FormatNewer:
        raise error(ErrorCode.FORMAT_NEWER) from None
    document = None if checked.document is None else json.dumps(checked.document, ensure_ascii=False)
    return ValidateOutput(issues=[_issue(one) for one in checked.issues], issues_total=checked.total, document=document)


VALIDATE = Op(
    name="dashboards.validate",
    version=1,
    kind="query",
    scope="config",
    summary=(
        "Check a dashboard recipe (format 3) for mistakes before it is saved: each issue with its code, its words as a"
        " template with values, and its place (a JSON Pointer). Reads no ledger."
    ),
    input=ValidateInput,
    output=ValidateOutput,
    errors=(ErrorCode.RECIPE_TOO_LARGE, ErrorCode.FORMAT_NEWER),
    run=validate,
    transport="post",
    use_for=("dashboards.check",),
)

# -- dashboards.catalog ------------------------------------------------------------------------------------------------

MAX_NAME: Final = 64
"""The longest section or entry name taken: every name of the catalog is far shorter."""
Name = Annotated[str, Field(min_length=1, max_length=MAX_NAME)]


class CatalogInput(BaseModel, frozen=True, extra="forbid"):
    """Nothing for the index of every section; a `section` for its index; a `section` and a `name` for one entry."""

    section: Name | None = None
    name: Name | None = None

    @model_validator(mode="after")
    def _name_needs_section(self) -> Self:
        if self.name is not None and self.section is None:
            msg = "a name needs its section: one name may be in two sections (pivot is a function and a chart)"
            raise ValueError(msg)
        return self


class EntryIndex(BaseModel, frozen=True):
    name: str
    summary: str
    status: Literal["current", "deprecated", "dropped"]


class SectionIndex(BaseModel, frozen=True):
    name: str
    entries: list[EntryIndex]


class InputSpec(BaseModel, frozen=True):
    """A frame an entry reads: its shape and the columns it needs with their types."""

    shape: str
    needs: dict[str, str]


class CatalogEntry(BaseModel, frozen=True):
    """One entry whole (B-core B.8's fields): `args` is the JSON Schema of its arguments (of a visualization: its keys;
    of a page: its query keys); `replaced_by` says what to use instead of a dropped or deprecated one."""

    name: str
    section: str
    since: int
    status: Literal["current", "deprecated", "dropped"]
    replaced_by: str | None
    removed_after: str | None
    summary: str
    description: str
    args: dict[str, JsonValue] | None
    inputs: list[InputSpec]
    output: str | None
    reads_ledger: bool
    example: JsonValue
    docs: str


class CatalogOutput(BaseModel, frozen=True):
    """The catalog's `version` (it changes whenever an entry does), and either `sections` (the index) or `entry`."""

    version: str
    sections: list[SectionIndex] | None
    entry: CatalogEntry | None


def _whole(entry: Entry) -> CatalogEntry:
    return CatalogEntry.model_validate({**entry.as_json(), "section": entry.section})


def read_catalog(ctx: OpContext, inp: CatalogInput) -> CatalogOutput:
    """The index, a section's index, or one entry; `ctx` is not read: nothing of a workspace is (F19)."""
    cat = catalog()
    if inp.section is not None and inp.section not in SECTIONS:
        raise error(ErrorCode.CATALOG_SECTION_UNKNOWN)
    if inp.section is not None and inp.name is not None:
        entry = cat.entry(inp.section, inp.name)
        if entry is None:
            raise error(ErrorCode.CATALOG_ENTRY_UNKNOWN)
        return CatalogOutput(version=cat.version, sections=None, entry=_whole(entry))
    names = SECTIONS if inp.section is None else (inp.section,)
    sections = [
        SectionIndex(
            name=name,
            entries=[EntryIndex(name=e.name, summary=e.summary, status=e.status) for e in cat.section(name)],
        )
        for name in names
    ]
    return CatalogOutput(version=cat.version, sections=sections, entry=None)


CATALOG = Op(
    name="dashboards.catalog",
    version=1,
    kind="query",
    scope="app",
    summary=(
        "What a dashboard recipe can use: step kinds, functions, visualizations and their keys, chart types, formats,"
        " generators, option sources, link pages and theme colours. No input: the index; a section: its entries; a"
        " section and a name: one entry with its schema and an example."
    ),
    input=CatalogInput,
    output=CatalogOutput,
    errors=(ErrorCode.CATALOG_SECTION_UNKNOWN, ErrorCode.CATALOG_ENTRY_UNKNOWN),
    run=read_catalog,
    use_for=("dashboards.learn",),
    not_for=("query.views", "guide.recipes"),
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (VALIDATE, CATALOG)
