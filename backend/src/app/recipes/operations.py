"""The dashboards slice's operations (B-core B.11; ADR-0073: an operation first, its MCP tool from the registry; S2500,
S2502).

`dashboards.catalog` (S2502, BC2) answers what a recipe can use: an index of the catalog's sections with each entry's
name and one line, a section's index, or one entry whole with its schema and example, so an AI app fetches only what it
needs (B.8). Scope `app`: it reads nothing of a workspace and answers with none open (F19). Its one cap: a section or
entry name is at most 64 characters (`MAX_NAME`), refused before anything is looked up. Every text it answers is ours.

`dashboards.validate` checks a recipe before it is saved: the checker's stages 1-4 and 6 (`app.recipes.usecases.check`).
Scope `config`: it reads no ledger and opens no mirror (F19), so its answer carries no `ledger_version`; stage 5, which
needs the ledger, runs only in `dashboards.run {check_only}` (BC6a). It takes the recipe as `text` (the editor's, so
issues carry line and column), as `document` (an AI's object) or as `id`, a dashboard of the workspace as
`dashboards.get` serves it (S2505, BC4). Each link to another dashboard is judged against the workspace's dashboards,
read for this call (`DASHBOARD_LINK_TARGET`, `DASHBOARD_LINK_PARAM`; the recipe checked counts as one of them, under its
own id).

`dashboards.list` and `dashboards.get` (S2505, BC4) read the store (`app.recipes.usecases.store`): the shipped pack
and the workspace's `.finzytrack/dashboards/` (`app.recipes.adapters.folder`), each file checked by the same checker
through the open workspace's bounded cache (`app.workspaces.recipe_cache`). Scope `config`, as `validate`.

**Untrusted text** (B.3, [RR-F14]; shared-layer §4.4): an issue carries its code's template and the template's values,
never a sentence composed with recipe text, and every text an AI gets from the recipe is marked: `args` as
`x-ft-untrusted-cells` (each value inside wrapped; a value of ours among them, such as a suggested key, is wrapped too;
its keys are the template's hole names, ours), `path`, `widget` and `step` as `UntrustedText`. `suggestion` is a key of
our own models. **The document is one untrusted text** (ADR-0038's B-core amendment: "to AI callers a recipe document
is one untrusted text"): the version 3 document written as JSON, so its keys reach an AI wrapped with its values (a
mark on an object wraps only its values; S2500 V1-F4).

`dashboard_themes.list` (S2513, BC18) reads the shipped colour themes and the workspace's
(`app.recipes.usecases.themes`), each checked; scope `config`. A theme, like a recipe, is one untrusted text.

**Bounded answers** (S2500 V1-F2, fix rounds 2 and 3): at most `MAX_ISSUES` issues and `MAX_ISSUE_BYTES` of them as
this answer writes them, the first in the list's order, and `issues_total`, the count of all of them (the owner's "Cap
now, page later", 2026-12-26); a part of a recipe over one of the format's count limits gets `TOO_MANY`
issues only (B-core B.1).
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from functools import partial
from typing import Annotated, Any, Final, Literal, Self, cast

from pydantic import BaseModel, Field, JsonValue, StrictInt, StrictStr, model_validator

from app.content.shipped_gen import manifest, pack
from app.mirror.apart import SqlChildren
from app.ops.context import OpContext
from app.ops.fields import Untrusted
from app.ops.op import Op
from app.platform.errors import ErrorCode, MirrorUnavailableDetails, error
from app.recipes.adapters.folder import DashboardsFolder, NoFolder
from app.recipes.catalog.registry import SECTIONS, Entry, catalog
from app.recipes.core.dashboard_links import Target, target_of
from app.recipes.core.issues import Code, Issue
from app.recipes.core.shipped import from_data
from app.recipes.format.v3 import ID_PATTERN
from app.recipes.usecases.check import (
    MAX_RECIPE_BYTES,
    Checked,
    FormatNewer,
    RecipeTooLarge,
    check_text,
    check_value,
)
from app.recipes.usecases.contained import Contained
from app.recipes.usecases.store import (
    MAX_ID,
    NotShipped,
    NotShown,
    Stopped,
    Store,
    TooManyFiles,
    Unknown,
    entry_failed,
    parsed,
)
from app.recipes.usecases.store import Entry as StoreEntry
from app.recipes.usecases.themes import (
    FALLBACK,
    MAX_THEME_BYTES,
    MAX_THEME_ISSUES,
    THEMES,
    ThemeEntry,
    fallback,
    list_themes,
    theme_failed,
)

__all__ = [
    "CATALOG",
    "GET",
    "LIST",
    "OPERATIONS",
    "THEMES_LIST",
    "VALIDATE",
    "CatalogInput",
    "CatalogOutput",
    "DashboardId",
    "GetInput",
    "GetOutput",
    "ListInput",
    "ListOutput",
    "RecipeIssue",
    "ThemeItem",
    "ThemesInput",
    "ThemesOutput",
    "ValidateInput",
    "ValidateOutput",
    "issue_out",
    "own_target",
    "store_of",
]

DashboardId = Annotated[str, Field(min_length=1, max_length=MAX_ID, pattern=ID_PATTERN)]


class ValidateInput(BaseModel, frozen=True, extra="forbid"):
    """The recipe to check: its `text` (JSON, as written in the editor), its `document` (a JSON object) or the `id` of a
    dashboard of the workspace; exactly one."""

    text: StrictStr | None = None
    document: dict[str, Any] | None = None  # any JSON: the MCP server reads a fraction as a Decimal (RT-M1)
    id: DashboardId | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        if [self.text is None, self.document is None, self.id is None].count(False) != 1:
            msg = "give exactly one of text, document and id"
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
    as JSON text, when it is one (`null` when its own frame is wrong, or it did not parse). A card, shared step or
    parameter of a wrong shape stands in it as `null`: `issues` says why, and the others are whole."""

    issues: list[RecipeIssue]
    issues_total: int
    """How many issues the recipe has: `issues` lists at most 1,000 of them and 256 KiB, errors first."""
    document: Untrusted | None
    """The version 3 document, written as JSON text."""


def issue_out(found: Issue) -> RecipeIssue:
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


CHECKS_S: Final = 30.0
"""The seconds all the SQL checks of the workspace's files may take in one `list`, `get` or `validate`. What is not
reached by then is `SQL_UNCHECKED` and not kept; a check that ended is kept, so the next call goes further. Stated limit
(BL-2547): statements that run out of time at every check are asked first again at every call, and when they take all of
it a file after them is never reached. The recipe `validate` is asked about has its own 10 seconds besides."""


def _checks(ctx: OpContext, stopped: Callable[[], bool]) -> SqlChildren:
    """The SQL-check children of one call, which end at `stopped` or after `CHECKS_S`."""
    until = time.monotonic() + CHECKS_S
    return ctx.app.sql_children.until(lambda: stopped() or time.monotonic() >= until)


def store_of(ctx: OpContext, children: SqlChildren | None = None) -> Store:
    """This call's view of the workspace's dashboards (`TOO_MANY_DASHBOARDS` past the folder's bound). `children`, for a
    call with a stop of its own; else its checks end with the workspace's open, or after `CHECKS_S`."""
    where = ctx.ws.folder()
    folder = NoFolder() if where is None else DashboardsFolder(where, MAX_RECIPE_BYTES)
    try:
        children = children or _checks(ctx, ctx.stopped)
        return Store(from_data(manifest(), pack()), folder, ctx.ws.recipe_cache, children, Contained(ctx.app.log))
    except TooManyFiles:
        raise error(ErrorCode.TOO_MANY_DASHBOARDS) from None


def own_target(value: object, contained: Contained) -> dict[str, Target]:
    """The recipe checked as a link target under its own id (it exists once saved)."""
    if not isinstance(value, dict):
        return {}
    doc = cast("dict[str, object]", value)
    fid = doc.get("id")
    if not isinstance(fid, str):
        return {}
    return {fid: contained.run("check", (), partial(target_of, doc), lambda: Target(None))}


def _parsed(text: str) -> object:
    """The recipe's text parsed for its own id and parameters, within the recipe cap (else the checker refuses it)."""
    if len(text.encode("utf-8", "surrogatepass")) > MAX_RECIPE_BYTES:
        raise RecipeTooLarge
    return parsed(text)


def validate(ctx: OpContext, inp: ValidateInput) -> ValidateOutput:
    """The checker over the recipe, with the workspace's dashboards as its links' targets; of the workspace only its
    dashboards are read, never its ledger or mirror (F19)."""
    store = store_of(ctx)
    contained = store.contained
    try:
        children = ctx.app.sql_children.until(ctx.stopped)  # at most DEFAULT_CHILDREN at once (RT2-L2)
        if inp.id is not None:
            try:
                text = store.served(inp.id).text
            except Unknown:
                raise error(ErrorCode.DASHBOARD_UNKNOWN) from None
            checked: Checked = check_text(text, children, store.targets(), contained)
        elif inp.text is not None:
            targets = store.targets(own_target(_parsed(inp.text), contained))
            checked = check_text(inp.text, children, targets, contained)
        else:
            targets = store.targets(own_target(inp.document, contained))
            checked = check_value(inp.document, children, targets, contained)
    except RecipeTooLarge:
        raise error(ErrorCode.RECIPE_TOO_LARGE) from None
    except FormatNewer:
        raise error(ErrorCode.FORMAT_NEWER) from None
    document = None if checked.served is None else json.dumps(checked.served, ensure_ascii=False)
    issues = [issue_out(one) for one in checked.issues]
    return ValidateOutput(issues=issues, issues_total=checked.total, document=document)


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
    errors=(
        ErrorCode.RECIPE_TOO_LARGE,
        ErrorCode.FORMAT_NEWER,
        ErrorCode.DASHBOARD_UNKNOWN,
        ErrorCode.TOO_MANY_DASHBOARDS,
    ),
    run=validate,
    transport="post",
    use_for=("dashboards.check",),
    not_for=("dashboards.figures",),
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

# -- dashboards.list and dashboards.get (S2505, BC4) -------------------------------------------------------------------


class IssueCounts(BaseModel, frozen=True):
    errors: int
    warnings: int
    notes: int


class OriginOut(BaseModel, frozen=True):
    """The shipped dashboard a file was made from (B.1 `origin`)."""

    id: str
    version: int


class ListInput(BaseModel, frozen=True, extra="forbid"):
    """Nothing: every dashboard of the workspace."""


class NotShownOut(BaseModel, frozen=True):
    """Why a file is not shown: its code, and its words as a template with values (as an issue's)."""

    code: Literal["DUPLICATE_ID", "ID_TOO_LONG", "NO_ID", "FILE_UNREADABLE"]
    template: str
    next_step: str
    args: Annotated[dict[str, StrictStr], Field(json_schema_extra={"x-ft-untrusted-cells": True})]


class ListItem(BaseModel, frozen=True):
    """One dashboard, or one file of the folder that is not shown (`source` null: `duplicate_of` or `unreadable` says
    why, or its `id` could not be read)."""

    id: str | None
    source: Literal["shipped", "edited", "yours"] | None
    """`shipped`: this build's own (a pristine file of its id is served as it); `edited`: a workspace file with a
    shipped id; `yours`: any other workspace file."""
    path: Untrusted | None
    """The workspace file's name in `.finzytrack/dashboards/`: the file read, or a shipped entry's pristine file."""
    title: Untrusted | None
    description: Untrusted | None
    origin: OriginOut | None
    version: int | None
    """A shipped entry's version; an edited copy's (its `origin`, else the shipped manifest's, else 0)."""
    newer_shipped: int | None
    """The shipped version, when it is newer than the edited copy's."""
    format: int | None
    status: Literal["ok", "warnings", "errors", "newer"]
    issue_counts: IssueCounts
    sha256: str | None
    """The workspace file's own sha256 when there is one (a pristine file's too), else the shipped text's."""
    shipped_sha256: str | None
    """A shipped entry's shipped text's sha256."""
    duplicate_of: Untrusted | None
    """The file that opens for this file's id: this one is not shown."""
    unreadable: Literal["too_large", "not_a_file", "unreadable", "not_utf8", "bad_name", "changed", "failed"] | None
    not_shown: NotShownOut | None


class ListOutput(BaseModel, frozen=True):
    dashboards: list[ListItem]


def _not_shown(why: NotShown | None) -> NotShownOut | None:
    if why is None:
        return None
    return NotShownOut(code=why.code, template=why.template, next_step=why.next_step, args=dict(why.args))


def _item(entry: StoreEntry) -> ListItem:
    errors, warnings, notes = entry.counts
    return ListItem(
        id=entry.id,
        source=entry.source,
        path=entry.path,
        title=entry.title,
        description=entry.description,
        origin=None if entry.origin is None else OriginOut(id=entry.origin[0], version=entry.origin[1]),
        version=entry.version,
        newer_shipped=entry.newer_shipped,
        format=entry.format,
        status=entry.status,
        issue_counts=IssueCounts(errors=errors, warnings=warnings, notes=notes),
        sha256=entry.sha256,
        shipped_sha256=entry.shipped_sha256,
        duplicate_of=entry.duplicate_of,
        unreadable=entry.unreadable,
        not_shown=_not_shown(entry.not_shown),
    )


def list_dashboards(ctx: OpContext, inp: ListInput) -> ListOutput:
    """The store's entries: every dashboard by id, then the files that are not shown. It ends when its client leaves."""

    def stopped() -> bool:
        return ctx.stopped() or ctx.left()

    store = store_of(ctx, _checks(ctx, stopped))

    def item(one: StoreEntry) -> ListItem:
        failed = partial(entry_failed, one.path, one.id)
        return store.contained.run("file", (), partial(_item, one), lambda: _item(failed()))

    try:
        entries = store.entries(stopped)
    except Stopped:  # the dispatcher asks the gate again, whose answer wins; nobody reads it when the client left
        raise error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails("busy")) from None
    return ListOutput(dashboards=[item(one) for one in entries])


LIST = Op(
    name="dashboards.list",
    version=1,
    kind="query",
    scope="config",
    summary=(
        "Every dashboard of the workspace: the shipped ones, edited copies of them and the workspace's own, each with"
        " its title, where it comes from, whether it has mistakes, and a newer shipped version when there is one."
        " Reads no ledger."
    ),
    input=ListInput,
    output=ListOutput,
    errors=(ErrorCode.TOO_MANY_DASHBOARDS,),
    run=list_dashboards,
    use_for=("dashboards.find",),
    stops_when_left=True,
)


class GetInput(BaseModel, frozen=True, extra="forbid"):
    """A dashboard's `id`; `source: shipped` for the shipped version of an edited one."""

    id: DashboardId
    source: Literal["shipped"] | None = None


class CardParams(BaseModel, frozen=True):
    """The dashboard's parameters one card (`widget`, its id) reads or inherits; `params` null when nobody can say (a
    step whose SQL did not pass the check): run that card again on every change."""

    widget: Untrusted
    params: list[Untrusted] | None


class GetOutput(BaseModel, frozen=True):
    """The dashboard as served: its entry's facts, its text, its issues and its version 3 document (when it has the
    right shape)."""

    dashboard: ListItem
    text: Untrusted
    """The file's text as written (for a shipped one, the shipped text)."""
    document: Untrusted | None
    """The version 3 document, written as JSON text, when its shape is right."""
    issues: list[RecipeIssue]
    issues_total: int
    param_deps: list[CardParams] | None
    """Which of the dashboard's parameters each card reads or inherits, so a change runs only those again; null
    without a `document`."""


def get_dashboard(ctx: OpContext, inp: GetInput) -> GetOutput:
    """The served version of one dashboard (`DASHBOARD_UNKNOWN`, `NOT_SHIPPED`)."""
    try:
        served = store_of(ctx).served(inp.id, shipped_only=inp.source == "shipped")
    except Unknown:
        raise error(ErrorCode.DASHBOARD_UNKNOWN) from None
    except NotShipped:
        raise error(ErrorCode.NOT_SHIPPED) from None
    checked = served.reading.checked
    served_document = None if checked is None else checked.served
    document = None if served_document is None else json.dumps(served_document, ensure_ascii=False)
    issues = [] if checked is None else [issue_out(one) for one in checked.issues]
    deps = None if checked is None else checked.param_deps
    return GetOutput(
        dashboard=_item(served.entry),
        text=served.text,
        document=document,
        issues=issues,
        issues_total=0 if checked is None else checked.total,
        param_deps=None
        if deps is None
        else [CardParams(widget=w, params=None if p is None else list(p)) for w, p in deps.items()],
    )


GET = Op(
    name="dashboards.get",
    version=1,
    kind="query",
    scope="config",
    summary=(
        "One dashboard's recipe as Finzytrack serves it, with its mistakes and the parameters each card reads;"
        " `source: shipped` gives the shipped version"
        " of a dashboard that was edited. Reads no ledger."
    ),
    input=GetInput,
    output=GetOutput,
    errors=(ErrorCode.DASHBOARD_UNKNOWN, ErrorCode.NOT_SHIPPED, ErrorCode.TOO_MANY_DASHBOARDS),
    run=get_dashboard,
    use_for=("dashboards.read",),
    not_for=("dashboards.figures",),
)

# -- dashboard_themes.list (S2513, BC18) -------------------------------------------------------------------------------


class ThemesInput(BaseModel, frozen=True, extra="forbid"):
    """Nothing: every colour theme of the workspace."""


class ThemeItem(BaseModel, frozen=True):
    """One colour theme, or one file of the themes folder that is not shown (`source` null: `not_shown` says why)."""

    id: str | None
    source: Literal["shipped", "edited", "yours"] | None
    """As a dashboard's: `shipped`, `edited` (a workspace file with a shipped id) or `yours`."""
    path: Untrusted | None
    """The workspace file's name in `.finzytrack/dashboard-themes/`."""
    name: Untrusted | None
    description: Untrusted | None
    version: int | None
    """A shipped theme's version."""
    status: Literal["ok", "errors"]
    issues: list[RecipeIssue]
    """At most 50, errors first; a note says a colour is hard to see and stops nothing."""
    issues_total: int
    document: Untrusted | None
    """The theme with its colours, written as JSON text; null when it has a mistake (draw with `fallback`)."""
    sha256: str | None
    duplicate_of: Untrusted | None
    unreadable: Literal["too_large", "not_a_file", "unreadable", "not_utf8", "bad_name", "changed", "failed"] | None
    not_shown: NotShownOut | None


class ThemesOutput(BaseModel, frozen=True):
    themes: list[ThemeItem]
    fallback: ThemeItem
    """The shipped Quiet Slate: what dashboards draw with when the theme in use is missing or has a mistake. Without a
    `document` when our own code failed on it: draw with the window's own colours."""


def _theme(entry: ThemeEntry) -> ThemeItem:
    checked = entry.checked
    document = None if checked is None else checked.document
    return ThemeItem(
        id=entry.id,
        source=entry.source,
        path=entry.path,
        name=entry.name,
        description=entry.description,
        version=entry.version,
        status="ok" if entry.source is not None and document is not None else "errors",
        issues=[] if checked is None else [issue_out(one) for one in checked.issues[:MAX_THEME_ISSUES]],
        issues_total=0 if checked is None else checked.total,
        document=None if document is None else json.dumps(document, ensure_ascii=False),
        sha256=entry.sha256,
        duplicate_of=entry.duplicate_of,
        unreadable=entry.unreadable,
        not_shown=_not_shown(entry.not_shown),
    )


def read_themes(ctx: OpContext, inp: ThemesInput) -> ThemesOutput:
    """The themes and the fallback (`TOO_MANY_THEMES` past the folder's bound)."""
    where = ctx.ws.folder()
    folder = NoFolder() if where is None else DashboardsFolder(where, MAX_THEME_BYTES, THEMES)
    shipped = from_data(manifest(), pack())
    contained = Contained(ctx.app.log)

    def item(one: ThemeEntry) -> ThemeItem:
        failed = partial(theme_failed, one.path, one.id)
        return contained.run("file", (), partial(_theme, one), lambda: _theme(failed()))

    try:
        entries = list_themes(shipped, folder, contained)
    except TooManyFiles:
        raise error(ErrorCode.TOO_MANY_THEMES) from None
    default = contained.run("file", (), lambda: _theme(fallback(shipped)), lambda: _theme(theme_failed(None, FALLBACK)))
    return ThemesOutput(themes=[item(one) for one in entries], fallback=default)


THEMES_LIST = Op(
    name="dashboard_themes.list",
    version=1,
    kind="query",
    scope="config",
    summary=(
        "Every colour theme the dashboards can use: the shipped ones, edited copies of them and the workspace's own,"
        " each with its colours or its mistakes. Reads no ledger."
    ),
    input=ThemesInput,
    output=ThemesOutput,
    errors=(ErrorCode.TOO_MANY_THEMES,),
    run=read_themes,
    use_for=("dashboards.themes",),
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (VALIDATE, CATALOG, LIST, GET, THEMES_LIST)
