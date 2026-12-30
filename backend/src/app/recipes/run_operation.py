"""`dashboards.run` (B-core B.7, B.11; B-boards B.8 items 14, 15, 19 (a), 21, 23; S2514, BC6a part 3): the figures of a
dashboard's cards, or exactly why a card has none.

Scope `ledger`, the window's alone (`agents=False`) until BC6c, which owns AI apps' limits and marks. It takes a
dashboard's `id` or a `document` not saved yet, all its cards or the `widgets` named, and values for its parameters and
for a card's own; `check_only` runs the same and answers issues and no frames (F19). The dashboard is checked by the one
checker (a stored one through the workspace's cache, so a changed parameter checks nothing again), then run on the one
generation the call pinned (`app.recipes.usecases.run`, which states what may run and every bound). At most two runs at
once in a workspace (`RUN_BUSY`, refused before anything starts; `app.workspaces.run_places`), and the run's time counts
from its arrival, a wait for a place that is coming back and the check included.

**What ends a run early** (S2517, BC6b) is one stop, which the check and the run both ask (`Place.stopped`): a newer run
of the same `view` covers this one, its client has left (`OpContext.left`), or its workspace's open ended; the quit is
added by `SqlChildren`. **A superseded run answers `RUN_CANCELLED`**, whatever it had found by then: what a run that was
cut short says of its cards would be false.

**The answer.** `option_lists` holds each list once and a parameter names its own by its place, since many parameters
may offer one long list (S2513). A frame's cells are texts, yes/no or null: every number is decimal text, exact at any
size (INV-06). A card's texts, cells, accounts and options come from the recipe and the ledger: data, never markup
(INV-09). Nothing is written, and no text, value or figure is logged (INV-23)."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Annotated, Any, Final, Literal, Self

from pydantic import BaseModel, Field, StrictBool, StrictInt, StrictStr, model_validator

from app.domain.accounts import KINDS, AccountKind
from app.domain.errors import DomainError
from app.mirror.apart import SqlChildren
from app.mirror.files import MirrorUnavailable
from app.ops.context import OpContext, ReadUnavailable, unavailable
from app.ops.fields import CivilDate, Untrusted
from app.ops.op import Op
from app.platform.errors import ErrorCode, MirrorUnavailableDetails, RecipeInvalidDetails, RecipeProblem, error
from app.recipes.core.dashboard_links import dashboard_links
from app.recipes.core.frames import ColumnType
from app.recipes.core.issues import Issue
from app.recipes.core.limits import MAX_NAME, MAX_PARAMS, MAX_WIDGETS
from app.recipes.core.params import INT64, MAX_SENT, MAX_TEXT, Option, Resolved, written
from app.recipes.operations import DashboardId, RecipeIssue, issue_out, own_target, store_of
from app.recipes.usecases.check import Checked, FormatNewer, RecipeTooLarge, check_value
from app.recipes.usecases.run import (
    Asked,
    CardRun,
    NoMirror,
    Ran,
    RecipeInvalid,
    RunDeadline,
    RunLimits,
    Stopped,
    run,
)
from app.recipes.usecases.store import Unknown
from app.workspaces.run_places import NoPlace, NotStarted, Place, Shows, Superseded

__all__ = ["OPERATIONS", "RUN", "RunInput", "RunOutput", "RunView"]

Name = Annotated[str, Field(min_length=1, max_length=MAX_NAME)]
WidgetId = Annotated[str, Field(min_length=1, max_length=MAX_TEXT)]
Text = Annotated[StrictStr, Field(max_length=MAX_TEXT)]
Whole = Annotated[StrictInt, Field(ge=INT64[0], le=INT64[1])]
Given = Text | StrictBool | Whole
"""A value for a parameter: a text (the address's form of any type, a fraction among them), a whole number, a yes/no."""
Values = Annotated[dict[Name, Given], Field(max_length=MAX_PARAMS)]


MAX_VIEW: Final = 64


class RunView(BaseModel, frozen=True, extra="forbid"):
    """Where the answer is shown: `id`, made by the caller, is one place on one screen, which shows one dashboard; `run`
    counts its runs up. A run ends the earlier runs of its view whose cards it covers: without `widgets` it covers every
    one of them, and with `widgets` those whose cards are among its own. The ended ones answer `RUN_CANCELLED`."""

    id: Annotated[StrictStr, Field(min_length=1, max_length=MAX_VIEW)]
    run: Annotated[StrictInt, Field(ge=0, le=INT64[1])]


class RunInput(BaseModel, frozen=True, extra="forbid"):
    """The dashboard, as its `id` or as a `document` (a JSON object, saved or not), exactly one; the cards to run
    (`widgets`, their ids; all without it); values for its parameters (`params`) and for a card's own
    (`widget_params`, by the card's id); `check_only` for the issues alone; `view`, where the answer is shown (without
    it the run ends no other, and no other ends it)."""

    id: DashboardId | None = None
    document: dict[str, Any] | None = None
    widgets: Annotated[list[WidgetId], Field(min_length=1, max_length=MAX_WIDGETS)] | None = None
    params: Values = Field(default_factory=dict)
    widget_params: Annotated[dict[WidgetId, Values], Field(max_length=MAX_WIDGETS)] = Field(default_factory=dict)
    check_only: bool = False
    view: RunView | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        if (self.id is None) == (self.document is None):
            msg = "give exactly one of id and document"
            raise ValueError(msg)
        return self


Value = StrictStr | StrictInt | StrictBool | None


class OptionOut(BaseModel, frozen=True):
    value: Annotated[StrictStr | StrictInt, Field(json_schema_extra={"x-ft-untrusted-cells": True})]
    label: Untrusted


class OptionList(BaseModel, frozen=True):
    options: list[OptionOut]
    cut: bool
    """The list is longer: a value it lacks is still judged by the whole of it."""


class Generated(BaseModel, frozen=True):
    """Where a value came from when nobody gave it: the generator, and what it means in words."""

    gen: str
    label: str


class RunParam(BaseModel, frozen=True):
    """A parameter's value in this run: null when it has none (the cards that read it say so); a number with a fraction
    is decimal text."""

    name: Untrusted
    value: Annotated[Value, Field(json_schema_extra={"x-ft-untrusted-cells": True})]
    options: int | None
    """Its list's place in `option_lists`; null when it offers none."""
    generated: Generated | None
    rejected: bool
    """The value given does not fit, so this one stands in for it."""


class FrameColumn(BaseModel, frozen=True):
    name: Untrusted
    type: ColumnType | None
    """Null when neither the recipe nor SQLite says what it holds."""
    currency_column: Untrusted | None
    """The column that names an amount's currency (or commodity) in its row."""


class FrameOut(BaseModel, frozen=True):
    """What a card draws: `row` has at most one row, `scalar` its value in the first column of one row."""

    shape: Literal["rows", "row", "scalar"]
    columns: list[FrameColumn]
    rows: Annotated[list[list[StrictStr | StrictBool | None]], Field(json_schema_extra={"x-ft-untrusted-cells": True})]
    truncated: bool
    """Only the first rows are here (`ROWS_CAPPED`)."""


class HelpOut(BaseModel, frozen=True):
    template: Untrusted
    """The card's `helpText` with its values filled; a `{{…}}` still in it is the window's to write. Plain text: values
    can make `<img onerror=…>` or `javascript:` of it, so it is only ever shown as text, never as markup or a link."""


class CardOut(BaseModel, frozen=True):
    """One card: `ok` has rows, `empty` ran to its end and gave none, `error` has at least one error in `issues`."""

    id: Untrusted
    status: Literal["ok", "empty", "error"]
    frame: FrameOut | None
    """Null for an error, and with `check_only`."""
    issues: list[RecipeIssue]
    """At most 20 and 40 KiB, errors first; `issues_total` counts them all."""
    issues_total: int
    params: list[RunParam]
    help: HelpOut | None


class KindRoots(BaseModel, frozen=True):
    """A canonical kind's top accounts, by the ledger's own names; none when the ledger has none."""

    kind: AccountKind
    accounts: list[Untrusted]


class RunOutput(BaseModel, frozen=True):
    today: CivilDate
    """The civil date the run's default dates come from."""
    kinds: list[KindRoots]
    """Every canonical kind, in their order."""
    option_lists: list[OptionList]
    params: list[RunParam]
    widgets: list[CardOut]
    issues: list[RecipeIssue]
    """The dashboard's own errors and warnings: a parameter's, a shared step's."""


def run_dashboard(ctx: OpContext, inp: RunInput) -> RunOutput:
    """One run in its place (the module's docstring)."""
    limits = RunLimits()
    deadline = time.monotonic() + limits.run_s
    try:
        with ctx.ws.runs.held(lambda: ctx.stopped() or ctx.left(), deadline, _shows(inp)) as place:
            return _unless_superseded(ctx, inp, limits, deadline, place)
    except NoPlace:
        raise error(ErrorCode.RUN_BUSY) from None
    except Superseded:
        raise error(ErrorCode.RUN_CANCELLED) from None
    except NotStarted:
        if time.monotonic() >= deadline:
            raise error(ErrorCode.RUN_DEADLINE) from None
        raise error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails("busy")) from None
    except RecipeInvalid as found:
        problems = tuple(_problem(one) for one in found.issues)
        raise error(ErrorCode.RECIPE_INVALID, RecipeInvalidDetails(problems, found.total)) from None
    except RunDeadline:
        raise error(ErrorCode.RUN_DEADLINE) from None
    except NoMirror as found:
        raise unavailable(found.read) from None
    except Stopped:  # the dispatcher asks the gate again, whose answer wins; a client that left hears nothing
        raise error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails("busy")) from None


def _unless_superseded(ctx: OpContext, inp: RunInput, limits: RunLimits, deadline: float, place: Place) -> RunOutput:
    """The run's answer or refusal; `Superseded` instead of either once a newer run took its place, since what a run
    that was cut short says of the dashboard may not be so."""
    try:
        answer = _run(ctx, inp, limits, deadline, place)
    except (DomainError, ReadUnavailable, RecipeInvalid, RunDeadline, NoMirror, Stopped):
        if place.superseded:
            raise Superseded from None
        raise
    if place.superseded:
        raise Superseded
    return answer


def _shows(inp: RunInput) -> Shows | None:
    if inp.view is None:
        return None
    cards = None if inp.widgets is None else frozenset(inp.widgets)
    return Shows(inp.view.id, inp.id, inp.view.run, cards, figures=not inp.check_only)


def _run(ctx: OpContext, inp: RunInput, limits: RunLimits, deadline: float, place: Place) -> RunOutput:
    children = ctx.app.sql_children.until(place.stopped)
    checked, links = _checked(ctx, inp, children)
    asked = Asked(
        None if inp.widgets is None else frozenset(inp.widgets), inp.params, inp.widget_params, inp.check_only
    )
    if checked.document is None:
        raise RecipeInvalid(checked.issues, checked.total)
    _known(checked.document, asked)
    read = ctx.read()
    ledger = read.reader.choices()
    if isinstance(ledger, MirrorUnavailable):
        raise unavailable(ledger)
    today = ctx.ws.civil_today()
    ran = run(checked, links, asked, ledger, read.runner.path, children, today, limits, deadline, time.monotonic)
    kinds = [KindRoots(kind=kind, accounts=list(ledger.roots[kind])) for kind in KINDS]
    return _output(ran, today.isoformat(), kinds)


def _checked(ctx: OpContext, inp: RunInput, children: SqlChildren) -> tuple[Checked, list[Issue]]:
    """The dashboard's check, and the warnings of its links to other dashboards (never kept with the check)."""
    store = store_of(ctx, children)
    targets = store.targets()
    try:
        if inp.id is not None:
            kept = store.served(inp.id).reading.checked
            if kept is None:
                raise error(ErrorCode.FORMAT_NEWER)
            checked = kept
        else:
            checked = check_value(inp.document, children)
            targets |= own_target(inp.document)
    except Unknown:
        raise error(ErrorCode.DASHBOARD_UNKNOWN) from None
    except RecipeTooLarge:
        raise error(ErrorCode.RECIPE_TOO_LARGE) from None
    except FormatNewer:
        raise error(ErrorCode.FORMAT_NEWER) from None
    links: list[Issue] = []
    if checked.document is not None:
        dashboard_links(checked.document, links.append, targets)
    return checked, links


def _names(holder: dict[str, Any]) -> set[str]:
    params: list[dict[str, Any]] = holder.get("params") or []
    return {param["name"] for param in params}


def _known(doc: dict[str, Any], asked: Asked) -> None:
    """Every card and parameter the caller names is the dashboard's (`WIDGET_UNKNOWN`, `PARAM_UNKNOWN`)."""
    own: dict[str, set[str]] = {card["id"]: _names(card) for card in doc["widgets"]}
    if not (asked.widgets or frozenset()) | asked.widget_params.keys() <= own.keys():
        raise error(ErrorCode.WIDGET_UNKNOWN)
    if not asked.params.keys() <= _names(doc):
        raise error(ErrorCode.PARAM_UNKNOWN)
    if any(not given.keys() <= own[card] for card, given in asked.widget_params.items()):
        raise error(ErrorCode.PARAM_UNKNOWN)


# -- the answer --------------------------------------------------------------------------------------------------------


class _Lists:
    """The answer's option lists, each once: two parameters of one list hold the same one (`resolve`)."""

    def __init__(self) -> None:
        self.out: list[OptionList] = []
        self._places: dict[int, int] = {}

    def place(self, param: Resolved) -> int | None:
        options = param.options
        if options is None:
            return None
        if id(options) not in self._places:
            self._places[id(options)] = len(self.out)
            self.out.append(OptionList(options=[_option(one) for one in options[:MAX_SENT]], cut=param.cut))
        return self._places[id(options)]


def _option(one: Option) -> OptionOut:
    value = written(one.value) if isinstance(one.value, Decimal | bool) else one.value
    return OptionOut(value=value, label=one.label)


def _param(one: Resolved, lists: _Lists) -> RunParam:
    return RunParam(
        name=one.name,
        value=written(one.value) if isinstance(one.value, Decimal) else one.value,
        options=lists.place(one),
        generated=None
        if one.generated is None or one.generated_label is None
        else Generated(gen=one.generated, label=one.generated_label),
        rejected=one.rejected,
    )


def _frame(card: CardRun) -> FrameOut | None:
    if card.frame is None:
        return None
    columns = [FrameColumn(name=c.name, type=c.type, currency_column=c.currency_column) for c in card.frame.columns]
    # the cells are not validated again, as `query.sql`'s are not (BL-0384): the run wrote each of these kinds
    rows: Any = card.rows
    return FrameOut.model_construct(shape=card.frame.shape, columns=columns, rows=rows, truncated=card.truncated)


def _card(card: CardRun, lists: _Lists) -> CardOut:
    return CardOut(
        id=card.id,
        status=card.status,
        frame=_frame(card),
        issues=[issue_out(one) for one in card.issues],
        issues_total=card.issues_total,
        params=[_param(one, lists) for one in card.params],
        help=None if card.help is None else HelpOut(template=card.help),
    )


def _output(ran: Ran, today: str, kinds: list[KindRoots]) -> RunOutput:
    lists = _Lists()
    params = [_param(one, lists) for one in ran.params]
    cards = [_card(one, lists) for one in ran.cards]
    issues = [issue_out(one) for one in ran.issues]
    return RunOutput(today=today, kinds=kinds, option_lists=lists.out, params=params, widgets=cards, issues=issues)


def _problem(one: Issue) -> RecipeProblem:
    return RecipeProblem(
        one.severity,
        one.code.value,
        one.template,
        dict(one.args),
        one.path,
        one.widget,
        one.step,
        one.line,
        one.column,
        one.suggestion,
    )


RUN: Final = Op(
    name="dashboards.run",
    version=1,
    kind="query",
    scope="ledger",
    summary=(
        "Run a dashboard's cards on the ledger as it is now: each card's rows, or why it has none. `check_only` gives"
        " the mistakes alone."
    ),
    input=RunInput,
    output=RunOutput,
    errors=(
        ErrorCode.DASHBOARD_UNKNOWN,
        ErrorCode.TOO_MANY_DASHBOARDS,
        ErrorCode.RECIPE_TOO_LARGE,
        ErrorCode.FORMAT_NEWER,
        ErrorCode.RECIPE_INVALID,
        ErrorCode.WIDGET_UNKNOWN,
        ErrorCode.PARAM_UNKNOWN,
        ErrorCode.RUN_DEADLINE,
        ErrorCode.RUN_BUSY,
        ErrorCode.RUN_CANCELLED,
    ),
    run=run_dashboard,
    agents=False,
    transport="post",
    stops_when_left=True,
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (RUN,)
