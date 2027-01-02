"""The arguments of each catalog function, generator and link page, as closed models (B-core B.8; S2502, BC2).

Each is strict and closed, so stage 4 (`app.recipes.usecases.stage4`) locates an unknown argument with its near-miss,
a missing one and a wrong value, as stage 2 does for the format's own keys; the catalog's entries carry their JSON
Schemas. The functions' arguments are v0.3's (its transforms' `config` and `budget_for_range`'s `parameters_schema`,
legacy `composables/useRecipeTransforms.ts` and `compute/functions/budget_for_range.py`); the generators' are v0.3's
(`recipes/functions/generators.ts`); `envelopeRollover`'s and `envelopeBalances`' `reset` is a boolean (B.2 M3).

**Tokens** (B.1 "Templates": `{{params.x}}` and `{{period.…}}` substitute in `args`; "a whole-value token keeps the
parameter's type"): a number or a yes/no argument may instead be one `{{…}}` token and nothing else (`Tok`), resolved
at run time; text around a token makes text, so a number written `"{{params.n}} rows"` is refused here. An argument
whose value is text of a set form (a date, one of a few words) may be text holding tokens (`Built`, such as v0.3's
`"{{params.year}}-01-01"`): what it becomes is known only after substitution, so its form is checked there, by the run
reading the substituted arguments with the same model (`app.recipes.usecases.arguments`, BL-2506); with no token its
form is checked here. Stage 3 checks what each token names. A generator's arguments take no token (S2513): a parameter
never reads another one.

**Money** (S2500's journal, carried to BC2): no argument of a function or generator here is money; an argument that held
money would be typed as Money text, never a JSON number.
"""

from __future__ import annotations

from typing import Annotated, Final, Literal

from pydantic import AfterValidator, BaseModel, Field, JsonValue

from app.domain.dates import is_date
from app.recipes.core.limits import MAX_ENTRIES, MAX_OPTIONS
from app.recipes.core.tokens import TOKEN, TOKEN_PATTERN

__all__ = ["function_args", "generator_args", "page_query"]

Tok = Annotated[str, Field(pattern=f"^{TOKEN_PATTERN}$")]
"""One `{{…}}` token, the whole value."""
Text = Annotated[str, Field(min_length=1)]
MAX_PLACES: Final = 6
"""The most decimals of a percentage."""
Fields = Annotated[list[Text], Field(max_length=MAX_ENTRIES)]
Built = Annotated[str, Field(pattern=TOKEN_PATTERN)]
"""Text holding at least one `{{…}}` token: a text argument built by substitution, its form checked after it."""


def _day(text: str) -> str:
    if not is_date(text):
        msg = "the calendar has no such day"
        raise ValueError(msg)
    return text


Date = Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"), AfterValidator(_day)] | Built
Scalar = str | int | float | bool  # not money: a recipe's value as written (its JSON numbers are floats, S2500)


class _Args(BaseModel, extra="forbid", strict=True, frozen=True):
    """A closed set of arguments."""


class NoArgs(_Args, frozen=True):
    """No argument."""


class SortByArgs(_Args, frozen=True):
    field: Text
    order: Literal["asc", "desc"] | Built | None = None


class LimitArgs(_Args, frozen=True):
    count: Annotated[int, Field(ge=1)] | Tok | None = None


class PluckArgs(_Args, frozen=True):
    field: Text


class WhereArgs(_Args, frozen=True):
    field: Text
    equals: Scalar | None = None
    notEquals: Scalar | None = None
    in_: Annotated[list[Scalar], Field(max_length=MAX_ENTRIES)] | None = Field(default=None, alias="in")


class PivotArgs(_Args, frozen=True):
    rowField: Text | None = None
    columnField: Text | None = None
    valueField: Text | None = None
    formatColumn: Literal["monthYear"] | Built | None = None
    sortRowsBy: Literal["total_desc", "total_asc", "label_asc", "label_desc"] | Built | None = None


class JoinBudgetActualArgs(_Args, frozen=True):
    totalAccount: Text | None = None
    periodStart: Date | None = None
    periodEnd: Date | None = None


class AppendTotalArgs(_Args, frozen=True):
    field: Text | None = None
    labelField: Text | None = None
    label: str | None = None
    count: Annotated[int, Field(ge=1)] | Tok | None = None
    groupField: Text | None = None


class GroupByArgs(_Args, frozen=True):
    key: Text | Fields
    sum: Fields


class RunningSumArgs(_Args, frozen=True):
    fields: Fields
    orderBy: Text | None = None


class RatioArgs(_Args, frozen=True):
    on: Annotated[list[Text], Field(min_length=1, max_length=MAX_ENTRIES)]
    as_: Literal["percent"] = Field(alias="as")
    places: Annotated[int, Field(ge=0, le=MAX_PLACES)] | Tok


class EnvelopeArgs(_Args, frozen=True):
    reset: bool | Tok | None = None
    resetFrom: Date | None = None


class BudgetTreeArgs(_Args, frozen=True):
    totalAccount: Text


class BudgetForRangeArgs(_Args, frozen=True):
    from_: Date | None = Field(default=None, alias="from")
    to: Date
    currency: Text | None = None
    account: Text | None = None
    groupBy: Literal["period"] | Built | None = None
    includeRoots: bool | Tok | None = None


def function_args(name: str) -> type[_Args] | None:
    """The arguments `name` takes (None for a function with no schema: a dropped one)."""
    match name:
        case "sortBy":
            return SortByArgs
        case "limit":
            return LimitArgs
        case "pluck":
            return PluckArgs
        case "where":
            return WhereArgs
        case "pivot":
            return PivotArgs
        case "joinBudgetActual":
            return JoinBudgetActualArgs
        case "appendTotal":
            return AppendTotalArgs
        case "groupBy":
            return GroupByArgs
        case "runningSum":
            return RunningSumArgs
        case "ratio":
            return RatioArgs
        case "envelopeRollover" | "envelopeBalances":
            return EnvelopeArgs
        case "budgetTree":
            return BudgetTreeArgs
        case "budget_for_range":
            return BudgetForRangeArgs
        case (
            "firstRow"
            | "firstValue"
            | "joinByPeriod"
            | "joinBudgetActualByPeriod"
            | "budgetSummary"
            | "unbudgetedSpending"
        ):
            return NoArgs
        case _:
            return None


class _Gen(_Args, frozen=True):
    gen: Text = Field(alias="$gen")


class NoGenArgs(_Gen, frozen=True):
    """A generator with no argument."""


class TodayArgs(_Gen, frozen=True):
    format: Literal["iso", "year", "month"] | None = None


class OffsetArgs(_Gen, frozen=True):
    offset: int | None = None


class YearRangeArgs(_Gen, frozen=True):
    count: Annotated[int, Field(ge=1, le=MAX_OPTIONS)] | None = None
    startYear: int | None = None


class MonthOptionsArgs(_Gen, frozen=True):
    format: Literal["long", "short"] | None = None


def _no_token(text: str) -> str:
    if TOKEN.search(text):
        msg = "a generator's argument takes no {{…}} token"
        raise ValueError(msg)
    return text


class CurrencyOptionsArgs(_Gen, frozen=True):
    currencies: Annotated[list[Annotated[Text, AfterValidator(_no_token)]], Field(max_length=MAX_ENTRIES)]


def generator_args(name: str) -> type[_Gen] | None:
    """A generator object's model (its `$gen` and arguments), or None for an unknown name."""
    match name:
        case (
            "currentYear" | "currentMonth" | "defaultCurrency" | "quarterOptions" | "accountTypeOptions" | "datePresets"
        ):
            return NoGenArgs
        case "today":
            return TodayArgs
        case "startOfMonth" | "endOfMonth" | "startOfYear" | "endOfYear":
            return OffsetArgs
        case "yearRange":
            return YearRangeArgs
        case "monthOptions":
            return MonthOptionsArgs
        case "currencyOptions":
            return CurrencyOptionsArgs
        case _:
            return None


class TransactionsQuery(_Args, frozen=True):
    """The Transactions URL's names (the one home of the contract is the frontend's `domain/transactionFilters.ts`;
    `frontend/tests/unit/domain/catalogLinks.test.ts` holds the two equal). A value is the visualization's to judge
    (`app.recipes.format.viz.PageLink`): text, or `{"$kind": …}` for `account`; here only the keys are."""

    period: JsonValue = None
    dateFrom: JsonValue = None
    dateTo: JsonValue = None
    year: JsonValue = None
    quarter: JsonValue = None
    search: JsonValue = None
    account: JsonValue = None
    accountMatch: JsonValue = None
    accountContains: JsonValue = None
    payeeContains: JsonValue = None
    narrationContains: JsonValue = None
    tagsContain: JsonValue = None
    linksContain: JsonValue = None
    tag: JsonValue = None
    link: JsonValue = None
    flag: JsonValue = None
    accountType: JsonValue = None
    currency: JsonValue = None
    amountGreaterThan: JsonValue = None
    amountLessThan: JsonValue = None
    docs: JsonValue = None
    docsCount: JsonValue = None
    meta: JsonValue = None
    unbalanced: JsonValue = None
    sort: JsonValue = None
    dir: JsonValue = None
    from_: JsonValue = Field(default=None, alias="from")


class AccountsQuery(_Args, frozen=True):
    """The Accounts page's link: the account to show (A-accounts 10.10, `/w/:ws/accounts?focus=<account>`)."""

    focus: JsonValue = None


class DashboardQuery(_Args, extra="allow", frozen=True):
    """Another dashboard's tab and its parameters by name (B-boards B.8 item 18 (a)); whether `tab` names a dashboard
    and each other key one of its parameters is checked with the workspace's dashboards (B-boards item 18 (c), BC4)."""

    tab: JsonValue


def page_query(page: str) -> type[_Args] | None:
    """A link page's query keys as a model."""
    match page:
        case "transactions":
            return TransactionsQuery
        case "accounts":
            return AccountsQuery
        case "dashboard":
            return DashboardQuery
        case _:
            return None
