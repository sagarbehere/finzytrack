"""A recipe's located issues and the closed registry of their codes (B-core B.3; F14; S2500).

**An issue** names its place and says what is wrong: `severity` (error: the widget, or the dashboard, does not run and
a save is refused; warning: it runs and saves; note: the editor only, or, from a run, what the card's figures count),
`code` (a key of the registry), `args` (the values of its template's named holes), `at` (its place: the keys and list
indexes from the document's root as the recipe has them, never cut, so the order and the line are found from it),
`path` (`at` as a JSON Pointer, each part cut; the AI's place, never shown on screen, [UX-D24]), and, where known,
`widget` (the widget's title), `step` (the step's id), `line` and `column` (in the text the caller sent) and
`suggestion` (a key of our own models, for a near-miss).

**Words and untrusted text** (B.3, [RR-F14]): an issue never carries a composed sentence. Each code's words are a
template with named holes, and `args` holds the values; the window composes the sentence and an AI gets the template and
the values, so a widget title or a key from the recipe never sits inside our sentence on its way to an AI (the encoder
wraps every text of `args` as untrusted, `app.recipes.operations`). The place ("Chart "Spending": ") is the window's
prefix from `widget` and `step`, never part of a template.

The registry is closed: a code is added with the slice that first gives it, its template's holes equal to the `args`
every producer passes (`tests/recipes/test_codes.py`). `spec_for` looks a code up in constant time and builds no table
per call (S2500 fix round 3, RT2-H2: it ran once per issue).
"""

from __future__ import annotations

import re
import string
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, Literal

__all__ = [
    "SEVERITIES",
    "Code",
    "CodeSpec",
    "Each",
    "Issue",
    "Parts",
    "Severity",
    "Words",
    "cut",
    "cut_middle",
    "holes",
    "issue",
    "plainly",
    "pointer",
    "spec_for",
    "specs",
]

type Severity = Literal["error", "warning", "note"]
type ArgValue = str | int
type Parts = tuple[str | int, ...]
"""A place in a document: its keys and list indexes from the root."""
type Each = Callable[[Parts, Callable[[], None]], None]
"""How a stage of the checker works on one part of a dashboard (a widget, a shared step, a parameter; the part's place,
and the work): the checker's own keeps a fault to its part (`app.recipes.usecases.check`, S2524)."""


def plainly(_at: Parts, work: Callable[[], None]) -> None:
    """The work done, and nothing kept to its part: a stage by itself."""
    work()


SEVERITIES: Final = ("error", "warning", "note")
"""The levels, most severe first: the issue list's order."""


class Code(StrEnum):
    """The issue codes this slice gives (B.3's list; later stages add theirs)."""

    JSON_SYNTAX = "JSON_SYNTAX"
    FORMAT_TOO_OLD = "FORMAT_TOO_OLD"
    FORMAT_NOT_YET_READ = "FORMAT_NOT_YET_READ"
    UNKNOWN_KEY = "UNKNOWN_KEY"
    MISSING_KEY = "MISSING_KEY"
    BAD_VALUE = "BAD_VALUE"
    DUPLICATE_ID = "DUPLICATE_ID"
    UNKNOWN_REF = "UNKNOWN_REF"
    CYCLE = "CYCLE"
    AREA_OVERLAP = "AREA_OVERLAP"
    NOT_SHOWN = "NOT_SHOWN"
    TOO_MANY = "TOO_MANY"
    UNKNOWN_NAME = "UNKNOWN_NAME"
    DROPPED = "DROPPED"
    DEPRECATED = "DEPRECATED"
    MARKUP = "MARKUP"
    URL_IN_OPTION = "URL_IN_OPTION"
    SQL_REFUSED = "SQL_REFUSED"
    SQL_ERROR = "SQL_ERROR"
    SQL_UNCHECKED = "SQL_UNCHECKED"
    BQL_REFUSED = "BQL_REFUSED"
    DASHBOARD_LINK_TARGET = "DASHBOARD_LINK_TARGET"
    DASHBOARD_LINK_PARAM = "DASHBOARD_LINK_PARAM"
    PARAM_UNSET = "PARAM_UNSET"
    BAD_ARG = "BAD_ARG"
    NOT_BUILT_YET = "NOT_BUILT_YET"
    LOW_CONTRAST = "LOW_CONTRAST"
    SHAPE = "SHAPE"
    RUN_TIMEOUT = "RUN_TIMEOUT"
    ROWS_CAPPED = "ROWS_CAPPED"
    LEDGER_ERRORS = "LEDGER_ERRORS"
    STALE = "STALE"
    SCHEDULED_INCLUDED = "SCHEDULED_INCLUDED"
    FUTURE_EXCLUDED = "FUTURE_EXCLUDED"
    CLOSED_LEFT_OUT = "CLOSED_LEFT_OUT"
    NO_PRICE = "NO_PRICE"
    VALUED_AT_COST = "VALUED_AT_COST"
    VALUED_ELSEWHERE = "VALUED_ELSEWHERE"
    RUN_DEADLINE = "RUN_DEADLINE"
    INTERNAL = "INTERNAL"
    NOT_THERE = "NOT_THERE"
    OWN_STEP_WINS = "OWN_STEP_WINS"
    NOT_ADDITIVE = "NOT_ADDITIVE"
    UNKNOWN_LEFT_OUT = "UNKNOWN_LEFT_OUT"


@dataclass(frozen=True, slots=True)
class CodeSpec:
    """A code's words: its severity, its template (named holes, `{name}`) and what to do next."""

    code: Code
    severity: Severity
    template: str
    next_step: str


def specs() -> tuple[CodeSpec, ...]:
    """The registry, in the codes' order."""
    return tuple(spec_for(code) for code in Code)


def spec_for(code: Code) -> CodeSpec:
    """`code`'s words (INV-11: no module-level table; a `match` is the lookup)."""
    match code:
        case Code.JSON_SYNTAX:
            return CodeSpec(
                code,
                "error",
                "The file is not valid JSON: line {line}, column {column}: {reason}.",
                "Correct the text at that place.",
            )
        case Code.FORMAT_TOO_OLD:
            return CodeSpec(
                code,
                "error",
                "This dashboard was written for Finzytrack 0.1.",
                "Open it once in Finzytrack 0.2 or 0.3 to update it, or ask AI Assistant to rewrite it.",
            )
        case Code.FORMAT_NOT_YET_READ:
            # BL-2500: interim, until the version 2 upgrader (B-core BC3a) reads such a file; its words are B-core's
            # BC4 row's (S1007). Nothing is released before BC3a.
            return CodeSpec(
                code,
                "error",
                "This file was written for Finzytrack 0.2 or 0.3; it opens once this version can read it.",
                "Wait for the version that reads it, or rewrite it in the current format.",
            )
        case Code.UNKNOWN_KEY:
            return CodeSpec(code, "error", '"{key}" is not a setting here.', "Remove it, or use the suggested name.")
        case Code.MISSING_KEY:
            return CodeSpec(code, "error", '"{key}" is missing.', "Add it.")
        case Code.BAD_VALUE:
            return CodeSpec(code, "error", "This value is not allowed here: {rule}.", "Change the value.")
        case Code.DUPLICATE_ID:
            return CodeSpec(code, "error", '"{id}" is used more than once.', "Give each one its own name.")
        case Code.UNKNOWN_REF:
            return CodeSpec(code, "error", '"{name}" names no {what} here.', "Use the name of one that exists here.")
        case Code.CYCLE:
            return CodeSpec(
                code,
                "error",
                "These steps read each other in a circle: {steps}.",
                "Make one of them read from another step.",
            )
        case Code.AREA_OVERLAP:
            return CodeSpec(
                code, "warning", 'This widget\'s place on the grid overlaps "{other}".', "Move one of them."
            )
        case Code.NOT_SHOWN:
            return CodeSpec(
                code,
                "note",
                'This widget has no place on the grid ("area"), so it is not shown.',
                'Give it an "area" to show it.',
            )
        case Code.TOO_MANY:
            # S2500 fix round 3: B.1's count limits (the owner, 2026-12-26, "Count limits (Rec.)")
            return CodeSpec(
                code,
                "error",
                "Too many {what} here: {count}. At most {limit} are allowed in this place.",
                "Remove some. If you need them all, split this part into two, such as two widgets or two dashboards.",
            )
        case Code.UNKNOWN_NAME:
            # S2502 (BC2, stage 4): a function, generator, source or theme colour the catalog does not have
            return CodeSpec(
                code,
                "error",
                '"{name}" is not a {what} Finzytrack knows.',
                "Use a name from the catalog (dashboards_catalog), or the suggested one.",
            )
        case Code.DROPPED:
            # S2502 (B.3 stage 4; owner Q3): `instead` is the catalog entry's `replaced_by`, our words
            return CodeSpec(
                code, "error", '"{name}" is no longer in Finzytrack. {instead}', "Change the step as the words say."
            )
        case Code.DEPRECATED:
            # S2502 (B.3 stage 4; ADR-0048): still runs; Part A 1's words
            return CodeSpec(
                code,
                "warning",
                '"{name}" still works in Finzytrack 0.4 and will be removed in a later version. {instead}',
                "Change the step as the words say before a later version removes it.",
            )
        case Code.MARKUP:
            # S2503 (BC5, stage 6; INV-09, B.6): `found` is the recipe's text from where the markup starts
            return CodeSpec(
                code,
                "error",
                'This text holds markup: "{found}". A dashboard holds plain text only.',
                'Write it as plain text, without "<" before a letter, "&…;" or "javascript:".',
            )
        case Code.URL_IN_OPTION:
            # S2503 (BC5, stage 6; B.6): `image://` anywhere, `url(` in a chart's options
            return CodeSpec(
                code,
                "error",
                'This text holds "{found}", which could make the app fetch something from outside.',
                "Remove it. A dashboard draws only its own data.",
            )
        case Code.SQL_REFUSED:
            # S2504 (BC5b, stage 6; B.5): `what` is the confinement's first refusal, with the recipe's names in it
            return CodeSpec(
                code,
                "error",
                "This SQL cannot run in a dashboard: {what}.",
                'Write one SELECT (or WITH) that reads the ledger\'s tables and the steps in "inputs".',
            )
        case Code.SQL_ERROR:
            # S2504 (BC5b, stage 6): `reason` is SQLite's own message, with the recipe's names in it
            return CodeSpec(code, "error", "This SQL has a mistake: {reason}.", "Correct the SQL at that place.")
        case Code.SQL_UNCHECKED:
            # S2504 (BC5b; BL-2507, option (a); fix round 1, F4 and RT-L1): `why` is ours; the run checks it
            return CodeSpec(
                code,
                "note",
                "This SQL was not checked: {why}. It is checked when the dashboard runs, and may be refused then.",
                "Run the dashboard, or its preview, to check it.",
            )
        case Code.BQL_REFUSED:
            # S2504 (BC5b, stage 6; B.5, ADR-0016)
            return CodeSpec(
                code,
                "error",
                "A BQL query here starts with SELECT, BALANCES, JOURNAL or PRINT.",
                "Rewrite it as one of these, or as an sql step.",
            )
        case Code.DASHBOARD_LINK_TARGET:
            # S2505 (BC4; B-boards B.8 item 18 (c), joint read L7): from the workspace's dashboards, never cached
            return CodeSpec(
                code,
                "warning",
                'This link opens the dashboard "{tab}", which this workspace does not have.',
                "Use the id of a dashboard of this workspace, or remove the link.",
            )
        case Code.DASHBOARD_LINK_PARAM:
            # S2505 (BC4): `why` is ours (`app.recipes.core.dashboard_links`)
            return CodeSpec(
                code,
                "warning",
                'This link gives "{key}" to the dashboard "{tab}", but {why}.',
                "Use one of that dashboard's parameters, with a value it offers, or remove the key.",
            )
        case Code.PARAM_UNSET:
            # S2513 (BC6a, a run's; Part A 1's words, [UX-D3]): `label` is the parameter's own
            return CodeSpec(
                code, "error", 'Choose a value for "{label}" to see this chart.', "Choose one, or give it a default."
            )
        case Code.BAD_ARG:
            # S2513 (BC6a, a run's): `rule` is ours, with the recipe's names in it
            return CodeSpec(code, "error", "This cannot be used here: {rule}.", "Change the step or the value.")
        case Code.NOT_BUILT_YET:
            # S2513, interim (S2512's Brief, item 1): each owning slice takes its names out of `core.plan.NOT_BUILT`
            return CodeSpec(
                code,
                "error",
                '"{name}" does not work yet in this version of Finzytrack.',
                "Wait for the version that has it, or do without it.",
            )
        case Code.LOW_CONTRAST:
            # S2513 (BC18; B.9 "Advice", WCAG 1.4.11): `mode` and `ratio` are ours
            return CodeSpec(
                code,
                "note",
                "This colour is hard to see on a card in {mode} mode: its contrast is {ratio} to 1.",
                "Choose a colour with a contrast of at least 3 to 1.",
            )
        case Code.SHAPE:
            # S2514 (BC6a, stage 5; B.1 "Untyped frames"): `rule` is ours, with the recipe's names in it, never a cell
            return CodeSpec(
                code,
                "error",
                "The query's answer does not fit here: {rule}.",
                'Change the query, the step\'s "columns", or what the card draws.',
            )
        case Code.RUN_TIMEOUT:
            # S2514 (Part A 1, [UX-D3]): one query's own limit; the whole run's is RUN_DEADLINE
            return CodeSpec(
                code,
                "error",
                "This query took longer than {seconds} seconds and was stopped.",
                "Ask for a shorter period, or make the query simpler.",
            )
        case Code.RUN_DEADLINE:
            # S2524 (Part A 1): the whole run's limit, on each card that was not done
            return CodeSpec(
                code,
                "error",
                "This dashboard took longer than {seconds} seconds in all, so this card was not finished.",
                "Ask for a shorter period, or show fewer charts.",
            )
        case Code.INTERNAL:
            # S2524: a bug of ours in this one part (`app.recipes.usecases.contained`), its details in the log
            return CodeSpec(
                code,
                "error",
                "Something went wrong inside Finzytrack here.",
                "Try again. If it happens again, report it.",
            )
        case Code.NOT_THERE:
            # S2524 (B.7): a run was asked for a card, or given a value, that is not the dashboard's; `what` is ours
            return CodeSpec(
                code,
                "warning",
                '"{name}" is not a {what} now, so it was left out.',
                "Read the dashboard again to see its cards and parameters.",
            )
        case Code.OWN_STEP_WINS:
            # S2524 (B.1): on the shared step, once, however many cards have such a step
            return CodeSpec(
                code,
                "warning",
                'A card has a step "{id}" of its own too. Inside that card, "{id}" is the card\'s own step.',
                "Give one of them another id.",
            )
        case Code.NOT_ADDITIVE:
            # S2526 (BC8; B.4 "Columns are typed", B.7): `why` is ours, with the recipe's names in it
            return CodeSpec(
                code,
                "error",
                "These amounts cannot be added up: {why}.",
                "Ask the step it reads for one day, or for the total itself, and add nothing here.",
            )
        case Code.UNKNOWN_LEFT_OUT:
            # S2526 (BC8; the owner, 2026-12-31: "Total what is known, say so"): `count`, the amounts, never zero
            return CodeSpec(
                code,
                "note",
                "Empty amounts: {count}. A total of costs or gains with one is empty too; any other leaves them out.",
                "An empty amount is not known, such as the gain of a holding with no recorded cost, or there is none in"
                " that currency.",
            )
        case Code.ROWS_CAPPED:
            # S2514 (Part A 1, [UX-D3])
            return CodeSpec(code, "warning", "Showing the first {rows} rows of more.", "Narrow the filters to see all.")
        case Code.LEDGER_ERRORS:
            # S2520 (BC6c, BL-2521; Part A 1): for an AI app, which has no notice band
            return CodeSpec(
                code,
                "warning",
                "The ledger has errors ({count}), so figures may be missing or wrong.",
                "Read the errors (ledger_errors) and tell the user.",
            )
        case Code.STALE:
            # S2520 (BC6c, BL-2521; Part A 1): said only when the published ledger is no longer the one that was read
            return CodeSpec(
                code,
                "warning",
                "The ledger changed while this ran: these figures are from before the change.",
                "Run it again.",
            )
        case Code.SCHEDULED_INCLUDED:
            # S2522 (BC12a; Part A 1, ADR-0025 as amended 2026-12-17): `count`, the postings
            return CodeSpec(
                code,
                "note",
                "Including {count} scheduled lines dated after today.",
                'Choose today, or write "future": "exclude", to leave them out.',
            )
        case Code.FUTURE_EXCLUDED:
            # S2522 (BC12a; Part A 1): `count`, the transactions; only of a step that says `future: "exclude"`
            return CodeSpec(
                code,
                "note",
                "{count} entries dated after today are not counted.",
                'Take "future" out of the step to count them.',
            )
        case Code.CLOSED_LEFT_OUT:
            # S2522 (BC12a; conventions §3, "Count it and say so"): only of a step that says `include_closed: false`
            return CodeSpec(
                code,
                "note",
                "These rows leave out {count} closed accounts that hold money.",
                'Take "include_closed" out of the step to list them.',
            )
        case Code.NO_PRICE:
            # S2532 (BC13; Part A 1, [UX-D5]): `count`, the commodities; `names`, the first of them
            return CodeSpec(
                code,
                "warning",
                "No price on {date} for {count} commodities: {names}. They are shown in their own commodity.",
                "Add a price of each to the ledger to see what they are worth.",
            )
        case Code.VALUED_AT_COST:
            # S2532 (BC13; Part A "value", [UX-D6]): `count`, the holdings, each a commodity in an account
            return CodeSpec(
                code,
                "note",
                "Including {count} holdings valued at cost on {date}: they have no price.",
                "Add a price of each to the ledger to see what they are worth.",
            )
        case Code.VALUED_ELSEWHERE:
            # S2532 (BC13; the owner, 2027-01-01: "All as recommended"): `count`, the holdings, each a commodity in an
            # account; `names`, the first commodities with the currency paid and the one of the value
            return CodeSpec(
                code,
                "note",
                "{count} holdings bought in one currency are valued in another on {date}, having no price in the first:"
                " {names}.",
                "Add a price of each in the currency paid, or do not compare the value with the cost beside it.",
            )


@dataclass(frozen=True, slots=True)
class Issue:
    """One located issue (the module's docstring)."""

    severity: Severity
    code: Code
    args: Mapping[str, ArgValue]
    at: Parts
    widget: str | None = None
    step: str | None = None
    line: int | None = None
    column: int | None = None
    suggestion: str | None = None

    @property
    def template(self) -> str:
        return spec_for(self.code).template

    @property
    def path(self) -> str:
        """`at` as a JSON Pointer, each part cut (`pointer`)."""
        return pointer(*self.at)


def holes(template: str) -> frozenset[str]:
    """The named holes of a template (`{name}`)."""
    return frozenset(name for _, name, _, _ in string.Formatter().parse(template) if name)


def issue(code: Code, at: Parts, *, suggestion: str | None = None, **args: ArgValue) -> Issue:
    """An issue of `code` at `at`, with its registry severity; `args` must fill exactly the template's holes."""
    spec = spec_for(code)
    if holes(spec.template) != frozenset(args):
        msg = f"{code}: args {sorted(args)} do not fill the holes {sorted(holes(spec.template))}"
        raise ValueError(msg)
    return Issue(
        spec.severity,
        code,
        {k: _value(v) for k, v in args.items()},
        at,
        suggestion=suggestion,
    )


def _value(value: ArgValue) -> ArgValue:
    if isinstance(value, Words):
        return str(value)
    return cut(value) if isinstance(value, str) else value


_ESCAPE: Final = re.compile(r"[~/]")


MAX_ECHO: Final = 120
"""The most characters of the recipe's own text an issue repeats in one value (a title, a key, a step id, a name):
longer ones are cut, with an ellipsis, so an answer's size never multiplies a long text by its issues (S2500 fix
round 2, RT-H2 / V2-F3)."""
MAX_PART: Final = 64
"""The most characters of one part of an issue's place: a longer key is cut, with an ellipsis (RT-H2). Such a place is
no exact pointer; the window and the AI still see which object holds it."""


class Words(str):
    """A text of ours with nothing of the recipe's in it, which an issue never cuts."""

    __slots__ = ()


def cut(text: str, limit: int = MAX_ECHO) -> str:
    """`text`, or its first `limit - 1` characters and an ellipsis."""
    return text if len(text) <= limit else text[: limit - 1] + "…"


def cut_middle(text: str, limit: int = MAX_ECHO) -> str:
    """`text`, or its start and its end with an ellipsis between, `limit` characters in all: for words whose end says
    why (a refusal's "…, which is not in its inputs"; S2504 I3)."""
    if len(text) <= limit:
        return text
    head = (limit - 1) // 2
    return text[:head] + "…" + text[len(text) - (limit - 1 - head) :]


def pointer(*parts: str | int) -> str:
    """The JSON Pointer (RFC 6901) of `parts`, each part cut to `MAX_PART`: "" for the whole document."""
    return "".join(
        "/" + _ESCAPE.sub(lambda m: "~0" if m.group() == "~" else "~1", cut(str(p), MAX_PART)) for p in parts
    )
