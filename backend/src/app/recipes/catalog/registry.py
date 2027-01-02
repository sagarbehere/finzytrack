"""The dashboard catalog: one registry per catalog, self-describing, with a version (B-core B.8; S2502, BC2).

Sections (B.8's registries): step kinds (the `ledger` step's spec as its `args`), the `ledger` step's measures and
dimensions (S2522; those the Investments design defines come with their slices), functions (`fn`), visualizations
(option schema and input grain), chart types, formats, generators, `optionsFrom` sources, link pages with their query
keys, theme tokens. An entry is B.8's: `{name, since,
status, replaced_by?, removed_after?, summary, description, args, inputs, output, reads_ledger, example, docs}`. Dropped
items stay as entries, so the checker names what to use instead (owner Q3); `replaced_by` is that advice in words.

**One source** (B.8, L5 §1.10): the visualizations' and the functions', generators' and pages' `args` are the JSON
Schemas of the models stage 2 and stage 4 check with (`app.recipes.format.viz`, `app.recipes.catalog.args`); the
format's closed values (formats, chart types, pages, step kinds) are held equal to these entries by
`tests/recipes/test_catalog.py`. `contracts/dashboard-catalog.json` is this catalog written out (the docs page's source,
BC22; `backend/scripts/export_dashboard_catalog.py`, held by `scripts/check_generated.py`).

**The version** is a digest of the catalog's content (the SHA-256 of its canonical JSON, in hex): it
changes whenever an entry does, with no number to bump by hand, and is part of the memo key and the checker's cache key
(B.7, B.3; BC9, BC4). Nothing is kept: the catalog is built per call (INV-10, INV-11).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Final, Literal, get_args

from pydantic import BaseModel

from app.recipes.catalog.args import function_args, generator_args, page_query
from app.recipes.catalog.ledger import LedgerSpec
from app.recipes.format import viz

__all__ = ["SECTIONS", "Catalog", "Entry", "Input", "catalog"]

type Status = Literal["current", "deprecated", "dropped"]

SECTIONS: Final = (
    "step_kinds",
    "measures",
    "dimensions",
    "functions",
    "visualizations",
    "chart_types",
    "formats",
    "generators",
    "sources",
    "pages",
    "theme_tokens",
)
DAYS: Final = (
    "Balances of different days are never added; an amount from SQL is added over all rows, unless its step says it is"
    ' a balance and which column has its day ("day:<day column>").'
)
"""What each function that sums says of balances (S2526, S2530)."""
CURRENCIES: Final = (
    "Amounts compare by their number alone, whatever their currency: 100 EUR equals 100 USD. With several currencies,"
    " keep the rows of one first (`where` on the currency's column)."
)
"""What `where` says of currencies (S2535; kept by the owner, S2536)."""
FIRST: Final = (
    " After `sortBy` on amounts of several currencies, the first rows may all be of one currency, and the card does not"
    " say what it left out. To rank another currency, keep only its rows first (`where` on the currency's column)."
)
"""What each function that takes the first rows says of a sort of several currencies (S2536)."""
ADDED: Final = (
    "A total a function adds may be empty where the step's own is known, never the other way round: for the exact"
    " figure take the step's own (the step without the dimension)."
)
"""What each measure of holdings says of an added total (S2532)."""
DOCS: Final = "/reference/dashboard-catalog/#"
"""The docs page's address (`design/specs/user-docs.md`: "Dashboard catalog · `/reference/dashboard-catalog/`")."""


@dataclass(frozen=True, slots=True)
class Input:
    """One input a function or visualization reads: its frame's shape, and the columns it needs with their types."""

    shape: Literal["rows", "row", "scalar", "pivot", "any"]
    needs: Mapping[str, str] = field(default_factory=dict[str, str])


@dataclass(frozen=True, slots=True)
class Entry:
    """One catalog entry (the module's docstring)."""

    name: str
    summary: str
    description: str
    section: str = ""
    since: int = 3
    status: Status = "current"
    replaced_by: str | None = None
    removed_after: str | None = None
    model: type[BaseModel] | None = None
    """The model its arguments (or a visualization's keys, a page's query keys) are checked with."""
    inputs: tuple[Input, ...] = ()
    output: str | None = None
    reads_ledger: bool = False
    example: Any = None

    @property
    def args(self) -> dict[str, Any] | None:
        """Its arguments' JSON Schema, from its model (built when asked: checking a recipe needs only the model)."""
        return None if self.model is None else self.model.model_json_schema(by_alias=True)

    @property
    def docs(self) -> str:
        """The entry's anchor on the docs page."""
        return f"{DOCS}{self.section.replace('_', '-')}-{self.name.lower().replace('.', '-')}"

    def as_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "since": self.since,
            "status": self.status,
            "replaced_by": self.replaced_by,
            "removed_after": self.removed_after,
            "summary": self.summary,
            "description": self.description,
            "args": self.args,
            "inputs": [{"shape": i.shape, "needs": dict(i.needs)} for i in self.inputs],
            "output": self.output,
            "reads_ledger": self.reads_ledger,
            "example": self.example,
            "docs": self.docs,
        }


@dataclass(frozen=True, slots=True)
class Catalog:
    """The sections, each a tuple of entries in the catalog's order."""

    sections: Mapping[str, tuple[Entry, ...]]

    def section(self, name: str) -> tuple[Entry, ...]:
        return self.sections.get(name, ())

    def entry(self, section: str, name: str) -> Entry | None:
        return next((e for e in self.section(section) if e.name == name), None)

    def as_json(self) -> dict[str, Any]:
        return {
            "sections": [
                {"name": name, "entries": [e.as_json() for e in self.section(name)]}
                for name in SECTIONS
                if name in self.sections
            ]
        }

    @property
    def version(self) -> str:
        text = json.dumps(self.as_json(), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(text.encode()).hexdigest()


def _rows() -> Input:
    return Input("rows")


def _fn(
    name: str,
    summary: str,
    description: str,
    output: str,
    inputs: tuple[Input, ...] | None = None,
    example: dict[str, Any] | None = None,
) -> Entry:
    inputs = (_rows(),) if inputs is None else inputs
    return Entry(
        name,
        summary,
        description,
        model=function_args(name),
        inputs=inputs,
        output=output,
        example={"id": "s", "kind": "fn", "fn": name, "inputs": ["rows"] * len(inputs), **(example or {})},
    )


def _functions() -> tuple[Entry, ...]:
    # The columns v0.3 reads (frontend/src/composables/useRecipeTransforms.ts: `b.<column>` of the budgets, then
    # `a.<column>` of the actuals; S2502 V4): the actuals' figure is `actual`, as v0.3's seeds write it (`AS actual`).
    budgets = {"account": "text", "currency": "text", "budget": "money"}
    actuals = {"account": "text", "currency": "text", "actual": "money"}
    two = (Input("rows", budgets), Input("rows", actuals))
    by_period = (
        Input("rows", {"period": "text", "budget": "money"}),
        Input("rows", {"period": "text", "actual": "money"}),
    )
    by_account_period = (Input("rows", {**budgets, "period": "text"}), Input("rows", {**actuals, "period": "text"}))
    return (
        _fn("firstRow", "The first row.", "Gives the first row of its input as a one-row frame." + FIRST, "row"),
        _fn(
            "firstValue",
            "The first value of the first row.",
            "Gives one value: the first row's first column." + FIRST,
            "scalar",
        ),
        _fn(
            "sortBy",
            "Rows sorted by a column.",
            "Sorts the rows by `field`, ascending unless `order` is `desc`. Numbers and amounts sort as numbers. "
            "With amounts of several currencies, or units of several holdings, each currency is sorted by itself: the "
            "ledger's default currencies first, in their order, then the others A to Z, also with `desc`. An amount "
            'from SQL has a currency only when its step types it "money:<currency column>"; a "number" is sorted by '
            "its number alone.",
            "rows",
            example={"args": {"field": "amount", "order": "desc"}},
        ),
        _fn(
            "limit",
            "The first N rows.",
            "Keeps the first `count` rows (10 when not given)." + FIRST,
            "rows",
            example={"args": {"count": 5}},
        ),
        _fn(
            "pluck",
            "One column's values.",
            "Gives the values of column `field` as a list.",
            "rows",
            example={"args": {"field": "account"}},
        ),
        _fn(
            "where",
            "The rows that match.",
            "Keeps the rows that meet every condition given: `field` equals `equals`, differs from `notEquals`, is one "
            "of `in`. " + CURRENCIES,
            "rows",
            example={"args": {"field": "currency", "in": ["USD", "EUR"]}},
        ),
        _fn(
            "pivot",
            "Rows turned into a table of rows by columns.",
            "Makes a pivot frame: one row per `rowField` and currency, one column per `columnField`, cells from "
            "`valueField` (rows of one cell are added), with row, column and grand totals, each currency its own. What "
            "does not add up has no total: balances across days, percentages. `formatColumn` `monthYear` writes "
            "2026-01 as January 2026; the rows of one currency stand together, the "
            "ledger's default currencies first and then A to Z, and come largest total first unless `sortRowsBy` says "
            "otherwise (by label, rows of equal labels go in that order of currencies). " + DAYS,
            "pivot",
            example={"args": {"rowField": "account", "columnField": "period", "valueField": "flow"}},
        ),
        _fn(
            "joinBudgetActual",
            "Budget and actual per account.",
            "Joins budget rows (first input) with actual rows (second) per account and currency: budget, actual, "
            "remaining and the share used.",
            "rows: account, currency, budget, actual, remaining, pctUsed, pace, direction; with totalAccount: account, "
            "currency, budget, actual, remaining, pctUsed, kind, overAllocated, noTotalBudget, note, noLink",
            inputs=two,
        ),
        _fn(
            "joinByPeriod",
            "Budget and actual per period.",
            "Joins budget and actual rows per period, with each period's first and last day.",
            "rows: period, budget, actual, dateFrom, dateTo",
            inputs=by_period,
        ),
        _fn(
            "joinBudgetActualByPeriod",
            "Budget and actual per account and period.",
            "One row per budgeted account, currency and period: budget, actual, remaining and the share used.",
            "rows: account, currency, period, budget, actual, remaining, pctUsed",
            inputs=by_account_period,
        ),
        _fn(
            "budgetSummary",
            "All budgets in one row.",
            "One row: the total budget, actual, remaining and share used, each budget counted once.",
            "row: account, currency, budget, actual, remaining, pctUsed, pctUsedPct, value, name",
            inputs=two,
        ),
        _fn(
            "unbudgetedSpending",
            "Spending no budget covers.",
            "The actual rows of accounts no budget covers, largest first.",
            "rows: the actual rows (account, currency, actual) no budget covers",
            inputs=(Input("rows", {"account": "text", "currency": "text"}), Input("rows", actuals)),
        ),
        _fn(
            "appendTotal",
            "Rows with a total row.",
            "Adds a total row (`isTotal`) of `field` over all the rows for each currency, and for each value of "
            "`groupField` when given, with `label` in the column `labelField`; `count` then keeps the first rows, the "
            "totals still of all. After `sortBy` on amounts of several currencies, those rows may all be of one "
            "currency. " + DAYS,
            "rows: the input's columns, isTotal",
            example={"args": {"field": "amount", "labelField": "account"}},
        ),
        _fn(
            "groupBy",
            "Totals per group.",
            "One row per distinct `key` (a column or a list of them) and currency, each column of `sum` totalled "
            "exactly. The other columns are left out. " + DAYS,
            "rows: the keys, the sums' currency and day columns, the sums",
            example={"args": {"key": ["currency"], "sum": ["amount"]}},
        ),
        _fn(
            "runningSum",
            "Running totals.",
            "Adds a running total of each column of `fields` for each currency, in the order of `orderBy`, as "
            "`cumulative<Field>`. " + DAYS,
            "rows: the input's columns, cumulative<Field> for each field",
            example={"args": {"fields": ["amount"], "orderBy": "date"}},
        ),
        _fn(
            "ratio",
            "A flow as a percentage of another.",
            "Divides the `flow` of each row of the first input by the `flow` of the second input's row of the "
            "same currency and, in a series (`every`), the same period, and adds `rate`, a percentage (52.9 is "
            "52.9%) to `places` decimals, rounded half to even once. Each input is the `flow` of a `ledger` "
            "step, or that flow after `sortBy` or `groupBy`; nothing else is divided: no value, cost, gain or "
            "balance, nothing from SQL. To count only some postings or accounts, use the step's own `where` and"
            " `accounts`; the functions `where` and `limit` come after `ratio`, and a step with "
            "`include_closed` false is refused, for a rate needs every account. Both steps have the same "
            "`from`, `to`, `every` and `future`. The second input has one row for each currency (and period): "
            "no `by`, or its rows added up first with `groupBy` (not by `tag`: a posting counts under each of "
            "its tags), and no second measure. The first may have more, such as `by` account: each account as a"
            " share of the whole. Every row of the first input is kept; where the second has no row, its flow "
            "is zero. Where there is no `rate`, the text column `note` has a code: `DIVISOR_ZERO` (the second "
            "flow is zero) or `DIVISOR_NEGATIVE` (it is below zero; income is, unless its step says `sign` "
            '"negated"). A `ledger` step leaves a row of zero out: `zeros` "keep" on the first input keeps its '
            "line, such as 0.0% of an income that was all spent. Rates are never added. A card names `rate` in "
            "its `valueField`.",
            "rows: the first input's columns, rate, note",
            inputs=(_rows(), _rows()),
            example={"args": {"as": "percent", "places": 1}},
        ),
        _fn(
            "envelopeRollover",
            "Envelope budget per period with what carries over.",
            "Per period: budget, actual, what is available and what carried over; `reset` with `resetFrom` starts "
            "fresh from that date.",
            "rows: period, currency, budget, actual, available, carryover, overspent, dateFrom, dateTo",
            inputs=by_period,
        ),
        _fn(
            "envelopeBalances",
            "Each envelope's balance.",
            "One row per envelope: budget, actual, remaining and share used since it began (or since `resetFrom`).",
            "rows: account, currency, budget, actual, remaining, pctUsed, direction",
            inputs=by_account_period,
        ),
        _fn(
            "budgetTree",
            "A total budget split into its budgeted parts.",
            "Splits the budget of `totalAccount` into its budgeted children and what is left unbudgeted.",
            "rows: account, value",
            inputs=(Input("rows", {"account": "text", "budget": "money"}),),
            example={"args": {"totalAccount": "{{params.total}}"}},
        ),
        Entry(
            "budget_for_range",
            "Budgets over a date range (kept for 0.4).",
            "Resolves the budget entries over `from` to `to`, per account and currency, or per month with "
            "`groupBy: period`.",
            status="deprecated",
            replaced_by='Use a ledger step with the "budget" measure, or choose Update this dashboard.',
            removed_after="0.4.x",
            model=function_args("budget_for_range"),
            output="rows: account, currency, budget (and period with groupBy)",
            reads_ledger=True,
            example={"id": "b", "kind": "fn", "fn": "budget_for_range", "args": {"to": "{{period.to}}"}},
        ),
        Entry(
            "none",
            "Removed: a step that only passed its input on.",
            "Format 3 has no such step: whatever read it reads its input.",
            status="dropped",
            replaced_by="Remove this step and read its input instead.",
        ),
        Entry(
            "cash_instruments",
            "Removed: cash and deposit details.",
            "Finzytrack 0.3 computed cash and deposit details in this function.",
            status="dropped",
            replaced_by='Use a ledger step with the "balance" measure and the deposit details.',
            reads_ledger=True,
        ),
        Entry(
            "portfolio_returns",
            "Removed: returns of holdings.",
            "Finzytrack 0.3 computed returns of holdings in this function.",
            status="dropped",
            replaced_by='Use a ledger step with the "value", "cost" and "unrealized_gain" measures.',
            reads_ledger=True,
        ),
        Entry(
            "portfolio_series",
            "Removed: value of holdings over time.",
            "Finzytrack 0.3 computed the value of holdings over time in this function.",
            status="dropped",
            replaced_by='Use a ledger step with the "value" and "cost" measures and "every" for a series.',
            reads_ledger=True,
        ),
    )


def _visualizations() -> tuple[Entry, ...]:
    grains = {
        "kpi": (
            "One figure.",
            "A number, or rows with one money column and its currency (one line per currency).",
            Input("any"),
        ),
        "chart": (
            "A chart.",
            "An ECharts chart of `chartType`; a series per column or per row, as the options say.",
            _rows(),
        ),
        "table": ("A table of rows.", "Rows and the `columns` shown, each with its format and link.", _rows()),
        "tree-table": (
            "A tree of rows.",
            "Rows grouped into a tree by `pathField` (such as an account), with totals.",
            _rows(),
        ),
        "pivot": ("Rows by columns.", "A pivot frame drawn as a table, with its totals.", Input("pivot")),
        "budget-progress": ("One bar per budget.", "Budget rows drawn as bars of what is used.", _rows()),
    }
    out: list[Entry] = []
    for model in viz.VISUALIZATIONS:
        name = str(get_args(model.model_fields["type"].annotation)[0])
        summary, description, grain = grains[name]
        out.append(
            Entry(
                name,
                summary,
                description,
                model=model,
                inputs=(grain,),
                output="drawn",
                example={"type": name},
            )
        )
    return tuple(out)


def _named(names: tuple[tuple[str, str], ...]) -> tuple[Entry, ...]:
    return tuple(Entry(name, summary, summary) for name, summary in names)


def _step_kinds() -> tuple[Entry, ...]:
    return (
        Entry(
            "sql",
            "One SQL query over the ledger's views.",
            'One SELECT or WITH; parameters as ":name". `columns` may type its columns: "money:<currency column>" and'
            ' "units:<commodity column>" (decimal text, never a REAL), number, percent, text, date, bool (1 or 0),'
            ' account. An amount of a currency is always "money:<currency column>": a "number" has no currency, so a'
            " function that sums it gives one sum, added over all rows, whatever currencies they are in. An amount is"
            " added over all rows of its currency. If it is what is held on a day (a balance), name the column with"
            ' that day, written YYYY-MM-DD: ["money:<currency column>", "day:<day column>"]. Balances of different'
            " days are then never added. Use the day's own column in a pivot, for each day's total; by any other, such"
            " as a month's name, a pivot has totals only when all its rows are of one day.",
        ),
        Entry("bql", "One BQL query.", 'SELECT, BALANCES, JOURNAL or PRINT; parameters as ":name".'),
        Entry(
            "ledger",
            "Finzytrack's own figures.",
            "Balances, flows, values and budgets from the ledger, exact, each in the currency the ledger holds it in:"
            ' measures of the "measures" section by dimensions of the "dimensions" section.',
            model=LedgerSpec,
            output="rows: period columns with every, the dimensions of by (account with its label), currency, then the"
            " measures' columns",
            reads_ledger=True,
            example={
                "id": "main",
                "kind": "ledger",
                "ledger": {
                    "measure": "flow",
                    "by": ["account"],
                    "accounts": {"under": ["{{params.account}}"]},
                    "from": "{{period.from}}",
                    "to": "{{period.to}}",
                },
            },
        ),
        Entry("fn", "One catalog function over earlier steps.", 'A function of the "functions" section.'),
    )


def _measures() -> tuple[Entry, ...]:
    def measure(name: str, summary: str, description: str, output: str) -> Entry:
        return Entry(name, summary, description, output=output, reads_ledger=True)

    return (
        measure(
            "balance",
            "What accounts hold at the end of a day.",
            "The sum of every posting up to the end of `as_of`, pending ones and closed accounts included, of any kind"
            " of account; `closed_included` is the part closed accounts hold, `closed_accounts` how many of them hold"
            " something.",
            "money: balance, closed_included; number: closed_accounts",
        ),
        measure(
            "flow",
            "The sum of the postings of a period.",
            "Every posting from `from` to `to`, refunds and later ones included, as the ledger stores it: spending is"
            " positive, income usually negative (`sign` turns it).",
            "money: flow",
        ),
        measure(
            "value",
            "What holdings are worth on a day.",
            "Units at the last price on or before the end of `as_of`, never one dated after today, with that price's"
            " date (`price_date`, the oldest of the row's). A holding is valued in the currency it was paid in when the"
            " ledger has a price in it, else at its newest price; of several currencies on that day, the ledger's first"
            " default one, else the one whose line comes last. With no price at all it counts at cost"
            " (`valued_at_cost`, and how many of the row's holdings do, `valued_at_cost_count`), and with no known cost"
            " either it has a row in its own commodity; `priced` is false for both. Money is worth its balance, so the"
            " value of the accounts of kind Assets and Liabilities is net worth. Never in one step with `flow`,"
            " nor with `zeros` `keep`. A period in which nothing is held has no row, at the end and in the middle too."
            " For today's figure use a step without `every`, never the newest row of a series. An empty cell: nothing"
            " of the row is valued in that currency. " + ADDED,
            "money: value; yes/no: priced, valued_at_cost; number: valued_at_cost_count; date: price_date",
        ),
        measure(
            "cost",
            "What you paid for what you still hold.",
            "The cost of the lots still held, as the ledger books it, in the currency paid. Empty when a holding of the"
            " row has no recorded cost: not known, never 0. Some units with no recorded cost make that of the whole"
            " holding not known. Empty too in a currency nothing was paid in, beside a value in it. Any sum of"
            " rows with an empty one is empty. Money costs its balance; name the accounts to leave it out. Never in one"
            " step with `flow`, nor with `zeros` `keep`. A period in which nothing is held has no row. " + ADDED,
            "money: cost",
        ),
        measure(
            "unrealized_gain",
            "What holdings are worth less what you paid.",
            "`value` less `cost`, both in one currency. Empty when it is not known for every holding of the row: no"
            " recorded cost, no price, or a price in another currency than the one paid. Never 0 for that. Any sum of"
            " rows with an empty one is empty too. Never in one step with `flow`, nor with `zeros` `keep`. A period in"
            " which nothing is held has no row. " + ADDED,
            "money: unrealized_gain",
        ),
        measure("budget", "The budgeted amount over a period.", "Budgets spread by day, each pot once.", "money"),
        measure("budget_actual", "What was spent or earned against a budget.", "A budget's own postings.", "money"),
        measure("balance_check", "Balance checks.", "Each account's checks and whether they pass.", "rows"),
    )


def _dimensions() -> tuple[Entry, ...]:
    return _named(
        (
            (
                "account",
                "Each account with its own postings, or its ancestor at `account_level`. Three columns: `account`, the"
                " full name; `account_label`, what to call it on a card: the `display-name` of its `open`, else its"
                " name without the root (`Insurance:Health`), and `Car itself` for the own postings of an account with"
                " others below it; `label_parts`, that label as a list, cut where it may break over two lines. Both are"
                " empty for an account the ledger never opened: show `account`. Two accounts may have one label, so"
                " group, sort and link by `account`.",
            ),
            ("account_kind", "The kind of account (assets, income and so on), whatever name its root has."),
            ("currency", "The currency or commodity; always there."),
            ("period", "The periods `every` makes, with their dates."),
            (
                "payee",
                "The transaction's payee; a row with an empty cell for the postings with none. Of a flow. Name the"
                " accounts too (such as `kind` Expenses): over all of them each transaction comes to zero.",
            ),
            (
                "tag",
                "The transaction's tags. A posting with two tags counts whole under each, so these rows are never added"
                " up; one with none has a row with an empty cell. With the filter `tag` the other tags of the postings"
                " it takes have rows too: only #trip, a dinner tagged #trip and #food is under both. Of a flow.",
            ),
            ("goal", "How a budget is judged."),
            (
                "meta",
                "A metadata key's values, written `meta.<key>`, which is the column's name: what the posting says, else"
                " its transaction, else its account's `open` (of a balance, the account's `open` alone); a row with an"
                " empty cell where none does. A date, a number or an account when the vocabulary says so and every"
                " value is one; yes or no when all are; else text.",
            ),
        )
    )


def _chart_types() -> tuple[Entry, ...]:
    return _named(
        (
            ("bar", "Bars."),
            ("line", "Lines."),
            ("pie", "A pie."),
            ("area", "Filled lines."),
            ("scatter", "Points."),
            ("treemap", "Nested rectangles by size."),
            ("funnel", "A funnel."),
            ("gauge", "A gauge."),
            ("calendar", "A calendar of days."),
            ("sankey", "Flows between nodes."),
            ("radar", "A radar."),
            ("sunburst", "Nested rings."),
        )
    )


def _formats() -> tuple[Entry, ...]:
    return _named(
        (
            ("currency", "An amount in its currency."),
            ("percent", "A percentage."),
            ("number", "A plain number."),
            ("units", "Units of a holding."),
            ("compact", "A short number, such as 1.2k."),
            ("signedCurrency", "An amount with its sign always shown."),
            ("date", "A date."),
            ("dateShort", "A short date."),
            ("accountName", "An account's last part."),
            ("accountName2", "An account's last two parts."),
            ("monthShort", "A month's short name, such as Jan."),
        )
    )


def _gen(name: str, summary: str, gives: Literal["value", "options"], example: dict[str, Any] | None = None) -> Entry:
    return Entry(
        name,
        summary,
        summary,
        model=generator_args(name),
        output=gives,
        example={"$gen": name, **(example or {})},
    )


def _generators() -> tuple[Entry, ...]:
    return (
        _gen("currentYear", "This year.", "value"),
        _gen("currentMonth", "This month, 1 to 12.", "value"),
        _gen(
            "defaultCurrency",
            "The ledger's default currency, or its only one; with several and none stated, the card asks.",
            "value",
        ),
        _gen("today", "Today's date (or its year or month).", "value", {"format": "iso"}),
        _gen("startOfMonth", "The first day of this month, or of one `offset` months away.", "value", {"offset": -1}),
        _gen("endOfMonth", "The last day of this month, or of one `offset` months away.", "value", {"offset": -1}),
        _gen("startOfYear", "The first day of this year, or of one `offset` years away.", "value"),
        _gen("endOfYear", "The last day of this year, or of one `offset` years away.", "value"),
        _gen("yearRange", "A list of `count` years back from `startYear`.", "options", {"count": 5}),
        _gen("monthOptions", "The twelve months.", "options", {"format": "short"}),
        _gen("quarterOptions", "The four quarters.", "options"),
        _gen("accountTypeOptions", "The ledger's root accounts with their kinds.", "options"),
        _gen("datePresets", "Common periods, such as Last Month.", "options"),
        _gen("currencyOptions", "A list of the given currencies.", "options", {"currencies": ["USD", "EUR"]}),
    )


def _sources() -> tuple[Entry, ...]:
    return _named(
        (
            (
                "currencies",
                "The ledger's default currency and every commodity posted to income or expense accounts, operating"
                " currencies first.",
            ),
            ("holdings", "Commodities that are not currencies (what you hold)."),
            ("commodities", "Every commodity."),
            ("years", "The years from the first transaction to this year or the last one, newest first."),
            ("accounts", "Every account."),
            ("expenseAccounts", "The expense accounts."),
            ("incomeAccounts", "The income accounts."),
            ("budgetTotals", "Accounts with a budget that also have a budgeted account below them."),
        )
    )


def _pages() -> tuple[Entry, ...]:
    def page(name: str, summary: str, description: str, example: dict[str, Any]) -> Entry:
        return Entry(name, summary, description, model=page_query(name), example={"page": name, "query": example})

    return (
        page(
            "transactions",
            "The Transactions page with filters.",
            "Each query key is a name of the Transactions page's address; a value is text, or "
            '{"$kind": <kind>} for `account`.',
            {"accountContains": "{{row.account}}", "dateFrom": "{{period.from}}", "dateTo": "{{period.to}}"},
        ),
        page("accounts", "The Accounts page at an account.", "`focus` names the account to show.", {"focus": "x"}),
        page(
            "dashboard",
            "Another dashboard.",
            "`tab` names the dashboard; each other key is one of its parameters.",
            {"tab": "month-summary", "month": "{{row.period_month}}"},
        ),
    )


def _theme_tokens() -> tuple[Entry, ...]:
    tokens: list[tuple[str, str]] = [
        ("brand", "The theme's brand colour."),
        ("brand.muted", "The brand colour, muted."),
        ("baseline", "The neutral colour."),
    ]
    tokens += [(f"valence.{v}", f"The colour that means {v}.") for v in ("good", "warn", "bad", "complete")]
    tokens += [
        (f"series.{s}", f"The colour of a {s} series.") for s in ("actual", "budget", "expense", "income", "savings")
    ]
    tokens.append(("categorical", "The twelve colours for categories, in order."))
    tokens += [(f"categorical.{n}", f"Category colour {n + 1} of 12.") for n in range(12)]
    return _named(tuple(tokens))


def catalog() -> Catalog:
    """The catalog (the module's docstring), built per call."""
    built = {
        "step_kinds": _step_kinds(),
        "measures": _measures(),
        "dimensions": _dimensions(),
        "functions": _functions(),
        "visualizations": _visualizations(),
        "chart_types": _chart_types(),
        "formats": _formats(),
        "generators": _generators(),
        "sources": _sources(),
        "pages": _pages(),
        "theme_tokens": _theme_tokens(),
    }
    return Catalog({name: tuple(_in_section(e, name) for e in entries) for name, entries in built.items()})


def _in_section(entry: Entry, section: str) -> Entry:
    return Entry(
        entry.name,
        entry.summary,
        entry.description,
        section,
        entry.since,
        entry.status,
        entry.replaced_by,
        entry.removed_after,
        entry.model,
        entry.inputs,
        entry.output,
        entry.reads_ledger,
        entry.example,
    )
