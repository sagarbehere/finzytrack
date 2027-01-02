"""`dashboards.run` (B-core B.7, B.11; B-boards B.8 items 14, 15, 19 (a), 21, 23; S2514, BC6a part 3): the figures of a
dashboard's cards, or exactly why a card has none.

Scope `ledger`. It takes a
dashboard's `id` or a `document` not saved yet, all its cards or the `widgets` named, and values for its parameters and
for a card's own; `check_only` runs the same and answers issues and no frames (F19). The dashboard is checked by the one
checker (a stored one through the workspace's cache, so a changed parameter checks nothing again), then run on the one
generation the call pinned (`app.recipes.usecases.run`, which states what may run and every bound). At most two runs at
once in a workspace (`RUN_BUSY`, refused before anything starts; `app.workspaces.run_places`), and the run's time counts
from its arrival, the wait for a place and the check included. The check and the run both stop when the client leaves
(S2517, BC6b: a window that wants another run drops this one), the workspace's open ends or the app quits.

**One card never takes down another** (S2524): a card of a wrong shape, over a limit, not done in time or met by a bug
of ours is answered with `error` and its reason; the others answer as they would without it. The run is refused as a
whole for the dashboard's own frame alone (`RECIPE_INVALID`), or when it was told to stop or has no mirror to read.

**For an AI app** (S2520, BC6c; T5, T6): the same run, its answer shortened (`app.recipes.agent_answer`) and every text
of the recipe and the ledger marked by its field; one at a time together with `query.sql` (`Op.agent_heap_group`). It
has no notice band and no envelope, so the dashboard's issues begin with what a figure cannot say (BL-2521):
`LEDGER_ERRORS`, the count of the ledger's load errors, and `STALE` when the published ledger is, after the run, no
longer the one that was read: that fact alone, so a mirror that cannot be read then says nothing of it.

**The answer.** `option_lists` holds each list once and a parameter names its own by its place, since many parameters
may offer one long list (S2513). A frame's cells are texts, yes/no or null: every number is decimal text, exact at any
size (INV-06). A card's texts, cells, accounts and options come from the recipe and the ledger: data, never markup
(INV-09). Nothing is written, and no text, value or figure is logged (INV-23)."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import replace
from decimal import Decimal
from functools import partial
from typing import Annotated, Any, Final, Literal, Self

from pydantic import BaseModel, Field, StrictBool, StrictInt, StrictStr, model_validator

from app.domain.accounts import KINDS, AccountKind
from app.mirror.apart import SqlChildren
from app.mirror.files import MirrorUnavailable
from app.ops.context import OpContext, unavailable
from app.ops.fields import CivilDate, Money, Untrusted
from app.ops.op import Op
from app.platform.callers import is_ai_caller
from app.platform.errors import ErrorCode, MirrorUnavailableDetails, RecipeInvalidDetails, RecipeProblem, error
from app.recipes.agent_answer import AgentLimits, AnswerTooLarge, shortened
from app.recipes.core.dashboard_links import dashboard_links
from app.recipes.core.frames import ColumnType
from app.recipes.core.issues import Code, Issue, Parts, issue
from app.recipes.core.limits import MAX_NAME, MAX_PARAMS, MAX_WIDGETS
from app.recipes.core.params import INT64, MAX_SENT, MAX_TEXT, Option, Resolved, written
from app.recipes.operations import DashboardId, RecipeIssue, issue_out, own_target, store_of
from app.recipes.usecases.check import Checked, FormatNewer, RecipeTooLarge, check_value, named
from app.recipes.usecases.contained import Contained
from app.recipes.usecases.run import (
    Asked,
    CardRun,
    NoMirror,
    Ran,
    RecipeInvalid,
    RunLimits,
    Stopped,
    column_out,
    run,
)
from app.recipes.usecases.store import Unknown
from app.workspaces.containers import PinnedRead
from app.workspaces.run_places import NoPlace

__all__ = ["OPERATIONS", "RUN", "RunInput", "RunOutput"]

Name = Annotated[str, Field(min_length=1, max_length=MAX_NAME)]
WidgetId = Annotated[str, Field(min_length=1, max_length=MAX_TEXT)]
Text = Annotated[StrictStr, Field(max_length=MAX_TEXT)]
Whole = Annotated[StrictInt, Field(ge=INT64[0], le=INT64[1])]
Given = Text | StrictBool | Whole
"""A value for a parameter: a text (the address's form of any type, a fraction among them), a whole number, a yes/no."""
Values = Annotated[dict[Name, Given], Field(max_length=MAX_PARAMS)]


class RunInput(BaseModel, frozen=True, extra="forbid"):
    """The dashboard, as its `id` or as a `document` (a JSON object, saved or not), exactly one; the cards to run
    (`widgets`, their ids; all without it); values for its parameters (`params`) and for a card's own
    (`widget_params`, by the card's id); `check_only` for the issues alone."""

    id: DashboardId | None = None
    document: dict[str, Any] | None = None
    widgets: Annotated[list[WidgetId], Field(min_length=1, max_length=MAX_WIDGETS)] | None = None
    params: Values = Field(default_factory=dict)
    widget_params: Annotated[dict[WidgetId, Values], Field(max_length=MAX_WIDGETS)] = Field(default_factory=dict)
    check_only: bool = False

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
    day_column: Untrusted | None
    """For an amount held on one day (a balance), the column with that day: never add those of two days."""
    additive: bool
    """Whether its amounts may be added, those of one currency and one day; false also when nobody says, and when some
    rows are totals of others. An empty cell among costs or gains (`cost`, `unrealized_gain`) makes their sum not known:
    never give the sum of the others for it."""


Cell = Annotated[StrictStr | StrictBool | None, Field(json_schema_extra={"x-ft-untrusted-cells": True})]


class PivotColumn(BaseModel, frozen=True):
    key: Cell
    label: Cell
    """The key as it is shown."""
    first_day: CivilDate | None
    last_day: CivilDate | None
    """The days its rows are of; null when the step does not say."""


class PivotCell(BaseModel, frozen=True):
    column: int
    """Its column's place in `columns`."""
    value: Cell
    """Null when the amount is not known; a cell with nothing in it is not listed."""


class PivotLine(BaseModel, frozen=True):
    """A row of the table in one currency; in `totals`, the columns' totals of one currency, `key` null."""

    key: Cell
    currency: Untrusted | None
    cells: list[PivotCell]
    total: Cell
    """The row's total; in `totals`, the grand total. Null when it is not known or there is none (below)."""


class PivotOut(BaseModel, frozen=True):
    """A pivot as the window draws it: every total is here, for each currency its own, so nothing is added there."""

    columns: list[PivotColumn]
    rows: list[PivotLine]
    totals: list[PivotLine]
    row_totals: bool
    column_totals: bool
    """False when they would add what does not add up, such as balances of different days: then there are none."""


class FrameOut(BaseModel, frozen=True):
    """What a card draws: `row` has at most one row, `scalar` its value in the first column of one row. A `pivot`'s
    table is in `pivot`, its `rows` empty; for an AI app `pivot` is null and `rows` has a row for each cell and each
    total, `totalOf` saying which: null for a cell, `row`, `column` or `all` for a total."""

    shape: Literal["rows", "row", "scalar", "pivot"]
    columns: list[FrameColumn]
    pivot: PivotOut | None
    rows: Annotated[
        list[list[StrictStr | StrictBool | list[StrictStr] | None]],
        Field(json_schema_extra={"x-ft-untrusted-cells": True}),
    ]
    """A cell of a `text_list` column is a list of texts: where a label may break over two lines."""
    truncated: bool
    """Only the first rows are here (`ROWS_CAPPED`)."""


class HelpLine(BaseModel, frozen=True):
    """One line of a card, its sign turned."""

    amount: Money
    currency: Untrusted


class HelpOut(BaseModel, frozen=True):
    template: Untrusted
    """The card's `helpText` with its values filled; a `{{…}}` still in it is the window's to write. Plain text: values
    can make `<img onerror=…>` or `javascript:` of it, so it is only ever shown as text, never as markup or a link."""
    lines_negated: list[HelpLine] | None
    """What the window writes for `{{lines.negated}}`: the card's own amounts as the ledger has them when the card shows
    them negated, and the other way round. Null when the text does not ask, or the card draws no money or too many
    lines; with `check_only` too."""


class CardOut(BaseModel, frozen=True):
    """One card: `ok` has rows (an AI app may get none of them: `truncated`), `empty` ran to its end and gave none,
    `error` has at least one error in `issues` (for an AI app at least in `issues_total`). The cards asked for stand in
    the document's order."""

    id: Untrusted | None
    """Null for a card without an id: an error."""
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
    """The dashboard's own errors and warnings: a parameter's, a shared step's, what was asked for and is not there; for
    an AI app first the ledger's (`LEDGER_ERRORS`, `STALE`)."""
    issues_total: int
    """How many there are; an AI app's list may be shorter."""


def run_dashboard(ctx: OpContext, inp: RunInput) -> RunOutput:
    """One run in its place (the module's docstring)."""
    limits = RunLimits()
    deadline = time.monotonic() + limits.run_s

    def stopped() -> bool:
        return ctx.stopped() or ctx.left()

    try:
        with ctx.ws.runs.held(stopped, deadline):
            return _run(ctx, inp, limits, deadline, ctx.app.sql_children.until(stopped))
    except NoPlace:
        raise error(ErrorCode.RUN_BUSY) from None
    except RecipeInvalid as found:
        problems = tuple(_problem(one) for one in found.issues)
        raise error(ErrorCode.RECIPE_INVALID, RecipeInvalidDetails(problems, found.total)) from None
    except AnswerTooLarge:
        raise error(ErrorCode.ANSWER_TOO_LARGE) from None
    except NoMirror as found:
        raise unavailable(found.read) from None
    except Stopped:  # the dispatcher asks the gate again, whose answer wins; nobody reads it when the client left
        raise error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails("busy")) from None


def _run(ctx: OpContext, inp: RunInput, limits: RunLimits, deadline: float, children: SqlChildren) -> RunOutput:
    contained = Contained(ctx.app.log)
    checked, links = _checked(ctx, inp, children, contained)
    asked = Asked(
        None if inp.widgets is None else frozenset(inp.widgets), inp.params, inp.widget_params, inp.check_only
    )
    if checked.document is None:
        raise RecipeInvalid(checked.issues, checked.total)
    absent = _not_there(checked, checked.document, asked)
    read = ctx.read()
    ledger = read.reader.choices()
    if isinstance(ledger, MirrorUnavailable):
        raise unavailable(ledger)
    today = ctx.ws.civil_today()
    clock = time.monotonic
    ran = run(checked, links, asked, ledger, read.runner.path, children, today, limits, deadline, clock, contained)
    kinds = [KindRoots(kind=kind, accounts=list(ledger.roots[kind])) for kind in KINDS]
    if not is_ai_caller(ctx.caller):
        return _output(ran, today.isoformat(), kinds, (), absent, checked.document, contained, plain=False)
    ledger_says = _of_the_ledger(ctx, read)
    whole = _output(ran, today.isoformat(), kinds, ledger_says, absent, checked.document, contained, plain=True)
    return shortened(whole, checked.document, [card.place for card in ran.cards], AgentLimits(), contained)


def _of_the_ledger(ctx: OpContext, read: PinnedRead) -> list[Issue]:
    """What the figures cannot say of the ledger they are of (BL-2521; the module's docstring)."""
    errors = read.reader.ledger_errors(1)
    if isinstance(errors, MirrorUnavailable):
        raise unavailable(errors)
    found = [issue(Code.LEDGER_ERRORS, (), count=errors.total)] if errors.total else []
    now = ctx.ws.pinned()
    if not isinstance(now, MirrorUnavailable) and now.info.ledger_version != read.info.ledger_version:
        found.append(issue(Code.STALE, ()))
    return found


def _checked(ctx: OpContext, inp: RunInput, children: SqlChildren, contained: Contained) -> tuple[Checked, list[Issue]]:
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
            checked = check_value(inp.document, children, contained=contained)
            targets = store.targets(own_target(inp.document, contained))
    except Unknown:
        raise error(ErrorCode.DASHBOARD_UNKNOWN) from None
    except RecipeTooLarge:
        raise error(ErrorCode.RECIPE_TOO_LARGE) from None
    except FormatNewer:
        raise error(ErrorCode.FORMAT_NEWER) from None
    links: list[Issue] = []

    def each(at: Parts, work: Callable[[], None]) -> None:
        contained.run("check", at, work, lambda: links.append(issue(Code.INTERNAL, at)))

    if checked.document is not None:
        dashboard_links(checked.document, links.append, targets, each)
    return checked, links


def _names(holder: dict[str, Any]) -> set[str]:
    params: list[dict[str, Any]] = holder.get("params") or []
    return {param["name"] for param in params if "name" in param}


A_CARD: Final = "card of this dashboard"
MAX_TOLD: Final = 20
"""The most names of what is not there an answer lists; `issues_total` counts them all."""


def _not_there(checked: Checked, doc: dict[str, Any], asked: Asked) -> list[Issue]:
    """What the caller names and the dashboard does not have (S2524): the page keeps a card's choices in its address,
    so an edit of one card must not refuse the others. It is told and passed over; only a run of which no asked card is
    there is refused (`WIDGET_UNKNOWN`). A broken card's parameters are not known, so nothing is said of them."""
    own: dict[str, set[str] | None] = {}
    at: dict[str, Parts] = {}
    for i, card in enumerate(doc["widgets"]):
        if "id" in card:
            at.setdefault(card["id"], ("widgets", i))
            own.setdefault(card["id"], None if ("widgets", i) in checked.broken else _names(card))
    cards = sorted(asked.widgets or ())
    if cards and not own.keys() & set(cards):
        raise error(ErrorCode.WIDGET_UNKNOWN)
    there = _names(doc)
    found: list[tuple[str, str, Parts]] = [(name, A_CARD, ()) for name in cards if name not in own]
    found += [(name, "parameter of this dashboard", ()) for name in asked.params if name not in there]
    for card, given in asked.widget_params.items():
        if card not in own:
            found.append((card, A_CARD, ()))
        elif (names := own[card]) is not None:
            found += [(name, "parameter of this card", at[card]) for name in given if name not in names]
    return [
        named(issue(Code.NOT_THERE, place, name=name, what=what), doc) for name, what, place in dict.fromkeys(found)
    ]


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
    columns = [FrameColumn(**column_out(one)) for one in card.frame.columns]
    pivot = None if card.pivot is None else PivotOut.model_validate(card.pivot)
    # the cells are not validated again, as `query.sql`'s are not (BL-0384): the run wrote each of these kinds
    rows: Any = card.rows if pivot is None else []
    return FrameOut.model_construct(
        shape=card.frame.shape, columns=columns, pivot=pivot, rows=rows, truncated=card.truncated
    )


def _card(card: CardRun, lists: _Lists) -> CardOut:
    return CardOut(
        id=card.id,
        status=card.status,
        frame=_frame(card),
        issues=[issue_out(one) for one in card.issues],
        issues_total=card.issues_total,
        params=[_param(one, lists) for one in card.params],
        help=None if card.help is None else _help(card.help, card.lines_negated),
    )


def _help(template: str, lines: Sequence[tuple[str, str]] | None) -> HelpOut:
    turned = None if lines is None else [HelpLine(amount=amount, currency=code) for amount, code in lines]
    return HelpOut(template=template, lines_negated=turned)


def _failed(card: CardRun, doc: dict[str, Any]) -> CardOut:
    """A card our own code failed on once it had run: nothing of it is sent."""
    said = issue_out(named(issue(Code.INTERNAL, ("widgets", card.place)), doc))
    return CardOut(id=card.id, status="error", frame=None, issues=[said], issues_total=1, params=[], help=None)


def _output(
    ran: Ran,
    today: str,
    kinds: list[KindRoots],
    ledger: Sequence[Issue],
    absent: Sequence[Issue],
    doc: dict[str, Any],
    contained: Contained,
    *,
    plain: bool,
) -> RunOutput:
    """The answer; `plain`, with a pivot as plain rows (an AI app's)."""
    lists = _Lists()
    params = [_param(one, lists) for one in ran.params]
    cards = [
        contained.run(
            "answer",
            ("widgets", one.place),
            partial(_card, replace(one, pivot=None) if plain else one, lists),
            partial(_failed, one, doc),
        )
        for one in ran.cards
    ]
    issues = [issue_out(one) for one in (*ledger, *ran.issues, *absent[:MAX_TOLD])]
    return RunOutput(
        today=today,
        kinds=kinds,
        option_lists=lists.out,
        params=params,
        widgets=cards,
        issues=issues,
        issues_total=len(ledger) + ran.issues_total + len(absent),
    )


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
        " the mistakes alone. An AI app gets at most 1000 rows in all (`truncated`): name fewer `widgets` for more of"
        " each."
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
        ErrorCode.ANSWER_TOO_LARGE,
        ErrorCode.RUN_BUSY,
    ),
    run=run_dashboard,
    transport="post",
    agents_at_once=1,
    agent_heap_group="sql",
    use_for=("dashboards.figures",),
    not_for=("query.custom", "accounts.balance"),
    stops_when_left=True,
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (RUN,)
