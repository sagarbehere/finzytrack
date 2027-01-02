"""One run of a dashboard's cards on one generation of the mirror (B-core B.3 stage 5, B.5, B.7; S2514, BC6a part 3).

**What may run.** A `ledger` step's figures are the domain's (`app.recipes.usecases.figures`, `app.measures`; S2522);
what it says of them (`notes`) reaches every card that reads it, also through a function. `RunSql.query` is the one way
a recipe's SQL runs (`app.mirror.run_apart`: a process of its own that the run ends), and it takes a `Passed`: a
statement the gate prepared whole and allowed (`app.mirror.prepare_apart`; BL-2510, BL-2511). A statement with any
other answer, a step kind or function other slices own (`app.recipes.core.plan.NOT_BUILT`) and a step the checker has
an error on are errors of the cards that read them, known before anything runs; a card with one runs none of its steps.
The run refuses the dashboard as a whole (`RecipeInvalid`) only when it has no document or an error stands in its frame
(`app.recipes.usecases.check`): where no card can say it.

**One card never takes down another** (S2524; the owner, 2026-12-31: "one broke dashboard or widget should never take
down the rest"). Each card, step and parameter is worked out inside a boundary (`Contained`): an exception nobody
expected is logged and is `INTERNAL` on the cards that read that part. `EndsAll` alone ends the run: it was told to
stop, or the mirror cannot be read.

**One step at a time**, inputs first, each once, the cards that run no SQL first and then the others, each in the
document's order: a slow statement never keeps a card without one waiting. The generation, the ledger's facts and
`today` are the caller's, one for the run. A step that fails fails what reads it, and nothing else. **Nothing is worked
out from a part**: a function whose input was cut (`ROWS_CAPPED`) is an error; a cut frame is only shown. `empty` is a
step that ran to its end and gave no row. A `pivot` frame is never cut: a cell left out would read as one with nothing
in it, so without room for all of it the card is an error. Memory and room count it as its plain rows and as its table.

**Bounds** (`RunLimits`; IMP-0146). *The run's time* is read before each step and each card, and each query is given
what is left of it. Once it is up, the cards already done are answered and each other one says so (`RUN_DEADLINE`); the
run's stop (`Stopped`) ends all of it, whatever a query's process is doing. *What the cards share* (`_Share`: the
statements, the options of the parameters' lists, the bytes of the lists, values and help texts) is counted before
anything runs: past a limit the card that asks the most is set aside (`TOO_MANY`), the later of two alike, until the
rest fit; what the dashboard's own parameters ask alone is never a card's, and past a limit refuses the run. *The rows*:
those of a query; the memory of all the frames the run keeps, a function's rows too; and the bytes of the whole answer
(`_Answer`), a frame counted for each card that draws it. Of the last two one card's own steps, one shared step, or
one card, take at most half while others run too. Past either the rows are cut, and with room for none the step or card
is an error.

`check_only` (F19) runs the same steps on the same rows and leaves the frames out, so it says of each card what the run
says (V2-F3: one row of each query said wrong things of the others).
"""

from __future__ import annotations

import json
import sys
from bisect import bisect_right
from collections import Counter
from collections.abc import Callable, Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from functools import partial
from itertools import accumulate, islice
from typing import Any, Final, Literal, cast

from app.domain.currency_order import currency_order
from app.domain.money import exact_sum, negated, plain
from app.measures.holdings import Market
from app.measures.ledger import MeasuredColumn, MeasuredRows, NoReading
from app.mirror.apart import SqlChildren
from app.mirror.files import MirrorUnavailable
from app.mirror.listing import MeasuredAccounts
from app.mirror.query import SLOT, QueryRefused, QueryRows
from app.mirror.reader import Reader
from app.mirror.run_apart import NoAnswer, RunSql
from app.mirror.schema_only import Passed
from app.recipes.core import functions, plan
from app.recipes.core.drawn import can_draw, lines
from app.recipes.core.frames import Cell, Column, Frame, Pivot, PivotLine, typed
from app.recipes.core.issues import MAX_ECHO, Code, Issue, Parts, cut_middle, issue
from app.recipes.core.limits import MAX_WIDGETS
from app.recipes.core.params import MAX_SENT, Ledger, Option, Resolved, bind, period_of, resolve, written
from app.recipes.core.tokens import TOKEN, inner
from app.recipes.usecases.arguments import arguments
from app.recipes.usecases.check import MAX_ISSUES, PART_ISSUES, Checked, PartIssues, issue_size, named, of_the_control
from app.recipes.usecases.contained import Contained, EndsAll
from app.recipes.usecases.figures import figures
from app.recipes.usecases.stage6 import gate_issue

__all__ = [
    "Asked",
    "CardRun",
    "NoMirror",
    "Ran",
    "RecipeInvalid",
    "RunLimits",
    "Stopped",
    "WireCell",
    "column_out",
    "run",
]

type Obj = Mapping[str, Any]
type Given = Mapping[str, str | int | bool]
type WireCell = str | bool | list[str] | None
"""A cell as the answer has it: every number as its decimal text, exact at any size (INV-06)."""
type Failed = tuple[Issue, ...]


@dataclass(frozen=True, slots=True)
class RunLimits:
    """The bounds of one run (the module's docstring). Desktop defaults, as `QueryLimits`."""

    run_s: float = 60.0
    query_s: float = 30.0
    statements: int = 200
    rows: int = 10_000
    frames_bytes: int = 64 * 1024 * 1024
    """The memory of the rows of every frame the run keeps."""
    answer_bytes: int = 64 * 1024 * 1024
    """The JSON of the whole answer (`_Answer`)."""
    options: int = 200_000
    """The options of every list, as sent: more than every source together sends."""
    card_issues: int = PART_ISSUES
    """The issues listed for a card; all are counted."""


ISSUES_PART: Final = 8
"""One part in this many of `answer_bytes` is kept for the cards' issues, shared by the most cards there can be."""
FAILED: Final = "the process that ran it stopped before it had answered; try again"
MAX_LINES: Final = 50
"""The most lines of a card its help repeats negated: with more, none."""
LINES: Final = "lines.negated"
"""The token in a help text that asks for them."""
STATEMENTS: Final = "SQL statements to run at once"
OPTIONS: Final = "options in the parameters' lists"
TEXTS: Final = "bytes of options, parameters and help to answer"
NAMED: Final = 5
"""The most commodities a card's note names."""
PAIRED: Final = 3
"""The most of them with their two currencies, and no more than fit in an argument of a note (`MAX_ECHO`)."""
NO_ROOM: Final = "its rows do not fit in the memory one dashboard may use; show fewer cards or rows"


class RecipeInvalid(Exception):
    """The dashboard cannot run as a whole: `issues`, of `total`."""

    def __init__(self, issues: tuple[Issue, ...], total: int) -> None:
        super().__init__(total)
        self.issues = issues
        self.total = total


class _TimeUp(Exception):
    """The run's time is up: what was being worked out is not done."""


class Stopped(EndsAll):
    """It was told to stop: its client left, its workspace's open ended, or the app quits."""


class NoMirror(EndsAll):
    """The mirror could not be read: no card's fault, so no card says it."""

    def __init__(self, read: MirrorUnavailable) -> None:
        super().__init__(read.reason)
        self.read = read


@dataclass(frozen=True, slots=True)
class Asked:
    """What the caller asked for: `widgets`, the cards' ids (None: all), and the values given."""

    widgets: frozenset[str] | None = None
    params: Given = field(default_factory=dict[str, str | int | bool])
    widget_params: Mapping[str, Given] = field(default_factory=dict[str, Given])
    check_only: bool = False


@dataclass(frozen=True, slots=True)
class CardRun:
    place: int
    """Its index in the document's `widgets`."""
    id: str | None
    """None for a card that has none, an error."""
    status: Literal["ok", "empty", "error"]
    """`empty`: its step ran to its end and gave no row."""
    issues: tuple[Issue, ...]
    issues_total: int
    params: tuple[Resolved, ...]
    help: str | None
    """Its `helpText` with the run's values in it (`_help`)."""
    frame: Frame | None = None
    """What it draws, its rows in `rows`; None for an error, and with `check_only`."""
    rows: Sequence[Sequence[WireCell]] = ()
    pivot: Obj | None = None
    """A `pivot` frame's table, as the window gets it; `rows` holds the same as plain rows."""
    truncated: bool = False
    lines_negated: tuple[tuple[str, str], ...] | None = None
    """For a help text that asks for them, the amounts it draws with the sign turned, each with its currency."""


@dataclass(frozen=True, slots=True)
class Ran:
    params: tuple[Resolved, ...]
    cards: tuple[CardRun, ...]
    issues: tuple[Issue, ...]
    """The checker's errors and warnings that stand in no card, each part's first `PART_ISSUES`."""
    issues_total: int


@dataclass(frozen=True, slots=True)
class _Errors:
    """The checker's errors by where they stop the run (the module's docstring)."""

    cards: Mapping[int, Sequence[Issue]]
    steps: Mapping[int, Sequence[Issue]]
    params: Mapping[str, Issue]
    period: Sequence[Issue]
    """Why the dashboard's period has no dates: each name it gives that is no parameter."""


def _errors(checked: Checked, doc: Obj, links: Iterable[Issue]) -> _Errors:
    cards: dict[int, list[Issue]] = {}
    steps: dict[int, list[Issue]] = {}
    params: dict[str, Issue] = {}
    period: list[Issue] = []
    for (key, i), part in cast("Mapping[tuple[str, int], PartIssues]", checked.parts).items():
        found = [one for one in part.listed_errors if not of_the_control(one)]
        if not found:
            continue
        match key:
            case "widgets":
                cards[i] = found
            case "steps":
                steps[i] = found
            case "period":
                period = found
            case _:
                params.setdefault(doc["params"][i].get("name", ""), found[0])
    for one in links:
        if one.severity == "error":
            cards.setdefault(cast("int", one.at[1]), []).append(one)
    return _Errors(cards, steps, params, period)


@dataclass(slots=True)
class _Ready:
    """A card before any step runs: the steps it reads, why it cannot have a figure, its own values and its help."""

    reads: Sequence[Parts] = ()
    found: Sequence[Issue] = ()
    own: Mapping[str, Resolved] = field(default_factory=dict[str, Resolved])
    help: str | None = None


class _Share:
    """One limit the cards share (the module's docstring): what each asks of it, by a key, a key two cards ask for
    counted once; `base`, what the dashboard's own parts ask."""

    def __init__(self, limit: int, base: Mapping[Hashable, int] | None = None) -> None:
        self.limit = limit
        self.base: Mapping[Hashable, int] = {} if base is None else base
        self.total = sum(self.base.values())
        self.asks: dict[int, dict[Hashable, int]] = {}
        self.used: Counter[Hashable] = Counter()

    def add(self, card: int, asks: Mapping[Hashable, int]) -> list[tuple[int, int]]:
        """`card` asks too: the cards set aside for it, each with the count that was too many."""
        own = self.asks[card] = {key: n for key, n in asks.items() if key not in self.base}
        self.total += sum(n for key, n in own.items() if not self.used[key])
        self.used.update(own.keys())
        out: list[tuple[int, int]] = []
        while self.total > self.limit and self.asks:
            most = max(self.asks, key=lambda i: (sum(self.asks[i].values()), i))
            out.append((most, self.total))
            self.drop(most)
        return out

    def drop(self, card: int) -> None:
        own = self.asks.pop(card, {})
        self.used.subtract(own.keys())
        self.total -= sum(n for key, n in own.items() if not self.used[key])


def run(
    checked: Checked,
    links: Iterable[Issue],
    asked: Asked,
    ledger: Ledger,
    mirror: str,
    children: SqlChildren,
    today: date,
    limits: RunLimits,
    deadline: float,
    monotonic: Callable[[], float],
    contained: Contained,
) -> Ran:
    """The answer for the asked cards (the module's docstring); `links`, what is said of links to other dashboards;
    `mirror`, the file of the generation the run pinned; `children` starts the process of its SQL and says when the run
    is to stop; `deadline`, on `monotonic`'s clock, when the run's time is up; `contained`, where a fault of ours is
    told."""
    if checked.document is None or checked.frame_errors:
        raise RecipeInvalid(checked.issues, checked.total)
    doc: Obj = checked.document
    links = tuple(links)
    errors = _errors(checked, doc, links)
    cards = [i for i, card in enumerate(doc["widgets"]) if asked.widgets is None or card.get("id") in asked.widgets]
    shared = plan.shared_steps(doc)
    lists: dict[str, tuple[Option, ...]] = {}

    def param(name: str, at: Parts, work: Callable[[], Resolved]) -> Resolved:
        return contained.run("param", at, work, lambda: Resolved(name, None, problem=issue(Code.INTERNAL, at)))

    params = resolve(
        doc.get("params") or [], asked.params, today, ledger, lists=lists, wrong=errors.params, contain=param
    )
    queries = RunSql(mirror, today, children, monotonic)
    steps = _Steps(
        doc, shared, checked, queries, Reader(mirror), ledger.operating, today, limits, deadline, monotonic,
        children.stopped, params, contained,
    )  # fmt: skip
    elsewhere, elsewhere_total = _elsewhere(checked)
    cards_ready = _Cards(steps, errors, asked, ledger, lists, elsewhere)
    ready = cards_ready.all(cards)
    todo = sorted((i for i in cards if not ready[i].found), key=lambda i: _runs_sql(doc, ready[i].reads))
    if len(cards) > 1:
        steps.share //= 2
    with queries:
        for place in dict.fromkeys(place for i in todo for place in ready[i].reads):
            steps.step(place)
    warnings: dict[int, list[Issue]] = {}
    unlisted: dict[int, int] = {}
    for i in cards:
        part = checked.parts.get(("widgets", i))
        if part is not None:
            warnings[i] = [one for one in part.issues if one.severity == "warning" or of_the_control(one)]
            unlisted[i] = part.total - len(part.issues)
    for one in links:
        if one.severity == "warning":
            warnings.setdefault(cast("int", one.at[1]), []).append(one)
    room = limits.answer_bytes - limits.answer_bytes // ISSUES_PART - cards_ready.texts.total
    answer = _Answer(limits, room, room // 2 if len(cards) > 1 else room, asked.check_only, ledger.operating)
    out: list[CardRun] = []
    for i in cards:
        steps.look()
        room = answer.room
        work = partial(answer.card, steps, i, ready[i], warnings.get(i, []), unlisted.get(i, 0))
        out.append(contained.run("card", ("widgets", i), work, partial(answer.failed, steps, i, ready[i], room)))
    return Ran(tuple(params.values()), tuple(out), elsewhere, elsewhere_total)


def _runs_sql(doc: Obj, reads: Sequence[Parts]) -> bool:
    return any(plan.step_at(doc, place)["kind"] == "sql" for place in reads)


def _elsewhere(checked: Checked) -> tuple[tuple[Issue, ...], int]:
    """What the checker says of the dashboard's own parameters, period and shared steps, and of its frame: the first
    errors, then the first warnings; and how many there are."""
    parts = [part for at, part in checked.parts.items() if at[0] != "widgets"]
    framed = [one for one in checked.issues if one.severity == "warning" and one.at[:2] not in checked.parts]
    found = [one for part in parts for one in part.issues] + framed
    found.sort(key=lambda one: one.severity == "warning")
    return tuple(found[:MAX_ISSUES]), sum(part.total for part in parts) + len(framed)


class _Cards:
    """Makes each card ready (`_Ready`), within what the cards share (the module's docstring)."""

    def __init__(
        self,
        steps: _Steps,
        errors: _Errors,
        asked: Asked,
        ledger: Ledger,
        lists: dict[str, tuple[Option, ...]],
        elsewhere: Sequence[Issue],
    ) -> None:
        self.steps = steps
        self.errors = errors
        self.asked = asked
        self.ledger = ledger
        self.lists = lists
        self.ready: dict[int, _Ready] = {}
        self.sizes: dict[int, int] = {}
        """The bytes of each list of options, by its identity: `lists` and the values of the cards hold it."""
        limits, params = steps.limits, steps.params
        own = self._lists_of(params)
        self.statements = _Share(limits.statements)
        self.options = _Share(limits.options, _counts(own))
        texts: dict[Hashable, int] = {key: self._size(options) for key, options in own.items()}
        texts["dashboard"] = sum(map(_param_size, params.values())) + sum(map(issue_size, elsewhere))
        texts["dashboard"] += _bytes([*ledger.roots.values()])
        self.texts = _Share(limits.answer_bytes // 2, texts)  # the frames need the rest
        for share, what in ((self.options, OPTIONS), (self.texts, TEXTS)):
            if share.total > share.limit:
                raise RecipeInvalid((issue(Code.TOO_MANY, (), count=share.total, limit=share.limit, what=what),), 1)

    def all(self, cards: Sequence[int]) -> dict[int, _Ready]:
        for i in cards:
            at: Parts = ("widgets", i)
            work = partial(self._one, i)
            contained = self.steps.contained
            self.ready[i] = contained.run("card", at, work, lambda at=at: _Ready(found=[_internal(at)]))
            contained.run("card", at, partial(self._within, i), partial(self._set_aside, i, _internal(at)))
        return self.ready

    def _one(self, i: int) -> _Ready:
        steps, doc = self.steps, self.steps.doc
        card = doc["widgets"][i]
        at: Parts = ("widgets", i)
        found = list(self.errors.cards.get(i, ()))
        if at in steps.checked.broken:
            steps.look()
            return _Ready(found=found)
        own: Mapping[str, Resolved] = {}
        reads = plan.reads(doc, steps.shared, i)
        if not found:
            try:
                steps.tick()  # each card may read long lists of accounts (RT-L1)
            except _TimeUp:
                return _Ready(found=[steps.time_up(at)])
            given = self.asked.widget_params.get(card["id"], {})
            own = resolve(
                card.get("params") or [], given, steps.today, self.ledger, (*at, "params"), inherited=steps.params,
                lists=self.lists,
            )  # fmt: skip
            # a parameter of its own that has a value needs none of the dashboard's; a shared step that reads the
            # dashboard's is an error itself when it runs (through the period with a vaguer reason: BL-2534)
            has = {name for name, one in own.items() if one.problem is None}
            deps = (steps.checked.param_deps or {}).get(card["id"]) or ()
            asks = [steps.params[name] for name in deps if name not in has]
            found += [one.problem for one in (*own.values(), *asks) if one.problem is not None]
            if self.errors.period:
                asked = plan.period_names(doc, steps.shared, i, steps.checked.asked)
                found += [one for one in self.errors.period if doc["period"][one.at[1]] in asked][:1]
            for place in reads:
                found += _cannot_run(doc, steps.checked, self.errors, place)
            if not reads and not found:  # stage 3 has an error for it: never a card with nothing to say
                found.append(issue(Code.MISSING_KEY, (*at, "output"), key="output"))
        steps.own[i] = own
        return _Ready(reads, found, own, _help(card.get("helpText"), *steps.values(i)))

    def _within(self, i: int) -> None:
        """What the card `i` asks of the limits, and the cards that no longer fit."""
        card = self.ready[i]
        own = self._lists_of(card.own)
        texts: dict[Hashable, int] = {key: self._size(options) for key, options in own.items()}
        texts["card", i] = sum(map(_param_size, card.own.values())) + _bytes(
            [card.help, self.steps.doc["widgets"][i].get("id")]
        )
        doc = self.steps.doc
        runs = () if card.found else card.reads
        sql: dict[Hashable, int] = {place: 1 for place in runs if plan.step_at(doc, place)["kind"] == "sql"}
        shares = ((self.statements, sql, STATEMENTS), (self.options, _counts(own), OPTIONS), (self.texts, texts, TEXTS))
        for share, asks, what in shares:
            if i in self.ready and not isinstance(self.ready[i], _SetAside):
                for most, count in share.add(i, asks):
                    self._set_aside(
                        most, issue(Code.TOO_MANY, ("widgets", most), count=count, limit=share.limit, what=what)
                    )

    def _set_aside(self, i: int, why: Issue) -> None:
        for share in (self.statements, self.options, self.texts):
            share.drop(i)
        self.steps.own.pop(i, None)
        self.ready[i] = _SetAside(found=[why])
        for key in [key for key, options in self.lists.items() if self._unused(options)]:
            del self.lists[key]

    def _unused(self, options: Sequence[Option]) -> bool:
        return id(options) not in self.options.base and not self.options.used[id(options)]

    def _lists_of(self, values: Mapping[str, Resolved]) -> dict[int, Sequence[Option]]:
        return {id(one.options): one.options for one in values.values() if one.options is not None}

    def _size(self, options: Sequence[Option]) -> int:
        """The bytes of a list's options as sent, worked out once while something the run keeps holds the list."""
        key = id(options)
        if key not in self.sizes or not (key in self.options.base or self.options.used[key]):
            self.sizes[key] = sum(_bytes({"value": one.value, "label": one.label}) for one in options[:MAX_SENT])
        return self.sizes[key]


class _SetAside(_Ready):
    """A card that asked the most of a limit."""


def _counts(lists: Mapping[int, Sequence[Option]]) -> dict[Hashable, int]:
    return {key: min(len(options), MAX_SENT) for key, options in lists.items()}


def _internal(at: Parts) -> Issue:
    return issue(Code.INTERNAL, at)


def _cannot_run(doc: Obj, checked: Checked, errors: _Errors, place: Parts) -> list[Issue]:
    """Why the step at `place` cannot run, known before anything runs; none when it can."""
    found = list(errors.steps.get(cast("int", place[1]), ())) if place[0] == "steps" else []
    step = plan.step_at(doc, place)
    if not found and (later := plan.not_built(step)) is not None:  # a step with an error may be of any shape
        found.append(issue(Code.NOT_BUILT_YET, (*place, *later[0]), name=later[1]))
    if not found and step["kind"] == "sql" and not isinstance(judged := checked.gate.get(place), Passed):
        found.append(gate_issue(judged, place))
    return found


class _Steps:
    """The run's steps: the frame of each that ran, or why it has none."""

    def __init__(
        self,
        doc: Obj,
        shared: Mapping[str, Parts],
        checked: Checked,
        queries: RunSql,
        reader: Reader,
        operating: Sequence[str],
        today: date,
        limits: RunLimits,
        deadline: float,
        monotonic: Callable[[], float],
        stopped: Callable[[], bool],
        params: Mapping[str, Resolved],
        contained: Contained,
    ) -> None:
        self.contained = contained
        self.doc = doc
        self.shared = shared
        self.checked = checked
        self.queries = queries
        self.reader = reader
        self.operating = operating
        self.today = today
        self.limits = limits
        self.deadline = deadline
        self.monotonic = monotonic
        self.stopped = stopped
        self.params = params
        self.own: dict[int, Mapping[str, Resolved]] = {}
        self.done: dict[Parts, Frame | Failed] = {}
        self.cut: set[Parts] = set()
        """The steps whose frames hold a part of their rows."""
        self.notes: dict[Parts, list[Issue]] = {}
        """What a step says of the figures it gave, for every card that reads it."""
        self.accounts: MeasuredAccounts | None = None
        self.market = Market(reader, operating, today)
        self.room = limits.frames_bytes
        self.share = limits.frames_bytes
        """What one card's own steps, or one shared step, may take of it: all for a card that runs alone, else half."""
        self.card_room: dict[int, int] = {}
        """What is left of its share for each card whose own steps kept rows."""

    def look(self) -> None:
        """Whether the run was told to stop."""
        if self.stopped():
            raise Stopped

    def tick(self) -> None:
        self.look()
        if self.monotonic() >= self.deadline:
            raise _TimeUp

    def time_up(self, at: Parts) -> Issue:
        return issue(Code.RUN_DEADLINE, at, seconds=int(self.limits.run_s))

    def _left(self, place: Parts) -> int:
        """The memory the step at `place` may still take."""
        if place[0] == "steps":
            return min(self.room, self.share)
        return min(self.room, self.card_room.get(cast("int", place[1]), self.share))

    def _take(self, place: Parts, size: int) -> None:
        if place[0] != "steps":
            card = cast("int", place[1])
            self.card_room[card] = self.card_room.get(card, self.share) - size
        self.room -= size

    def values(self, card: int | None) -> tuple[Mapping[str, Resolved], tuple[str, str] | None]:
        """The values and the period a card's texts and steps read, or a shared step's (None): the dashboard's."""
        if card is None:
            return self.params, period_of(self.doc.get("period"), self.params)
        values = {**self.params, **self.own.get(card, {})}
        return values, period_of(self.doc["widgets"][card].get("period") or self.doc.get("period"), values)

    def step(self, place: Parts) -> None:
        """Runs the step at `place`, its inputs done: its frame, or why it has none, in `done`."""
        work = partial(self._step, place)
        self.done[place] = self.contained.run("step", place, work, lambda: (_internal(place),))

    def _step(self, place: Parts) -> Frame | Failed:
        inputs = plan.input_places(self.doc, self.shared, place)
        failed = {id(one): one for at in inputs if isinstance(found := self.done[at], tuple) for one in found}
        if failed:
            self.look()
            return tuple(failed.values())  # each once, however many ways lead to it
        try:
            self.tick()
            return self._made(place, inputs)
        except _TimeUp:
            return (self.time_up(place),)

    def _made(self, place: Parts, inputs: Sequence[Parts]) -> Frame | Failed:
        issues: list[Issue] = []
        step = plan.step_at(self.doc, place)
        match step["kind"]:
            case "sql":
                frame = self._sql(step, place, issues)
            case "ledger":
                frame = self._ledger(step, place, issues)
            case _:
                frame = self._fn(step, place, inputs, issues)
        return tuple(issues) if frame is None else frame

    def _sql(self, step: Obj, place: Parts, issues: list[Issue]) -> Frame | None:
        passed = self.checked.gate.get(place)
        if not isinstance(passed, Passed):  # `_cannot_run` stopped its cards: never reached, and never run
            issues.append(gate_issue(passed, place))
            return None
        at: Parts = (*place, "sql")
        values, period = self.values(cast("int", place[1]) if place[0] == "widgets" else None)
        card = self.doc["widgets"][place[1]] if place[0] == "widgets" else self.doc
        dated = bool(card.get("period") or self.doc.get("period"))
        bound = bind(passed.params, values, period, at, issues.append, dated=dated)
        if issues:
            return None
        room = self._left(place)
        if room <= 0:
            issues.append(issue(Code.SQL_REFUSED, at, what=NO_ROOM))
            return None
        left = self.deadline - self.monotonic()
        if left <= 0:
            raise _TimeUp
        got = self.queries.query(
            passed, bound, rows=self.limits.rows, room=room, timeout_s=self.limits.query_s, until=self.deadline
        )
        match got:
            case MirrorUnavailable():
                raise NoMirror(got)
            case NoAnswer(why="failed"):
                issues.append(issue(Code.SQL_REFUSED, at, what=FAILED))
                return None
            case NoAnswer() | QueryRefused(reason="timed_out"):
                self.tick()  # stopped: that is what the run says, also in its last seconds
                if left < self.limits.query_s:
                    raise _TimeUp
                issues.append(issue(Code.RUN_TIMEOUT, at, seconds=int(self.limits.query_s)))
                return None
            case QueryRefused(reason="invalid", message=message):
                issues.append(issue(Code.SQL_ERROR, at, reason=message.removesuffix(".")))
                return None
            case QueryRefused(message=message):
                issues.append(issue(Code.SQL_REFUSED, at, what=cut_middle(message.removesuffix("."))))
                return None
            case QueryRows():
                pass
        frame = typed(got.columns, got.rows, step.get("columns") or {}, place, issues.append)
        if frame is None:
            return None
        kept = self._kept(frame, place, cells=True, cut=got.truncated is not None)
        if kept is None:
            issues.append(issue(Code.SQL_REFUSED, at, what=NO_ROOM))
        return kept

    def _ledger(self, step: Obj, place: Parts, issues: list[Issue]) -> Frame | None:
        """The domain's figures for the step (`app.recipes.usecases.figures`), on the run's one generation."""
        values, period = self.values(cast("int", place[1]) if place[0] == "widgets" else None)
        got: MeasuredRows | None
        try:
            if self.accounts is None:
                found = self.reader.measured_accounts()
                if isinstance(found, MirrorUnavailable):
                    raise NoMirror(found)
                self.accounts = found
            got = figures(
                step, place, values, period, self.accounts, self.reader, self.operating, self.today,
                self.limits.rows, self.tick, issues.append, self.market,
            )  # fmt: skip
        except NoReading as bad:
            raise NoMirror(bad.read) from None
        if got is None:
            return None
        frame = Frame("rows", tuple(map(_measured, got.columns)), got.rows)
        kept = self._kept(frame, place, cells=True, cut=got.cut)
        if kept is None:
            issues.append(issue(Code.BAD_ARG, place, rule=NO_ROOM))
            return None
        notes: list[Issue] = []
        at = (*place, "ledger")
        if got.unpriced is not None:
            day, codes = got.unpriced
            names = ", ".join(codes[:NAMED]) + (" ..." if len(codes) > NAMED else "")
            notes.append(issue(Code.NO_PRICE, at, count=len(codes), date=day.isoformat(), names=names))
        if got.at_cost is not None:
            day, count = got.at_cost
            notes.append(issue(Code.VALUED_AT_COST, at, count=count, date=day.isoformat()))
        if got.elsewhere is not None:
            day, count, each = got.elsewhere
            said = [f"{code} ({paid}, valued in {valued})" for code, paid, valued in each[:PAIRED]]
            while len(said) > 1 and len(", ".join(said) + " ...") > MAX_ECHO:
                said.pop()
            names = ", ".join(said) + (" ..." if len(each) > len(said) else "")
            notes.append(issue(Code.VALUED_ELSEWHERE, at, count=count, date=day.isoformat(), names=names))
        counts = (
            (Code.SCHEDULED_INCLUDED, got.scheduled),
            (Code.FUTURE_EXCLUDED, got.excluded),
            (Code.CLOSED_LEFT_OUT, got.closed_left_out),
        )
        self.notes[place] = notes + [issue(code, at, count=count) for code, count in counts if count]
        return kept

    def _fn(self, step: Obj, place: Parts, inputs: Sequence[Parts], issues: list[Issue]) -> Frame | None:
        for n, source in enumerate(inputs):  # as many as the function reads (stage 4 counts them)
            if source in self.cut:
                name = step["inputs"][n]
                rule = f'"{name}" gives more rows than are read, and nothing is worked out from a part of them'
                issues.append(issue(Code.BAD_ARG, (*place, "inputs", n), rule=rule))
                return None
        values, period = self.values(cast("int", place[1]) if place[0] == "widgets" else None)
        args = arguments(step, place, values, period, issues.append)
        if args is None:
            return None
        read = [cast("Frame", self.done[source]) for source in inputs]
        for n, one in enumerate(read):
            if one.pivot is not None:
                rule = f'"{step["inputs"][n]}" gives a pivot, and a function reads rows'
                issues.append(issue(Code.BAD_ARG, (*place, "inputs", n), rule=rule))
                return None
        said: list[Issue] = []
        frame = functions.apply(step["fn"], read[0], args, place, said.append, self.operating, *read[1:])
        if frame is None:
            issues += said
            return None
        kept = self._kept(frame, place, cells=step["fn"] in functions.MAKES, cut=False)
        if kept is None:
            issues.append(issue(Code.BAD_ARG, place, rule=NO_ROOM))
            return None
        self.notes[place] = said  # what its sums left out
        return kept

    def _kept(self, frame: Frame, place: Parts, *, cells: bool, cut: bool) -> Frame | None:
        """`frame` counted against the run's memory (its `cells` too, unless another frame holds them), cut to what is
        left; None when it has rows and room for none, and for a pivot without room for all of it (its table holds its
        rows once more)."""
        kept = len(frame.rows)
        left = room = self._left(place)
        for n, row in enumerate(frame.rows):
            size = SLOT + sys.getsizeof(row) + (sum(map(_held, row)) if cells else 0)
            size += 0 if frame.pivot is None else SLOT + sys.getsizeof(row)
            if size > left:
                kept = n
                break
            left -= size
        if frame.pivot is not None and kept < len(frame.rows):
            return None
        self._take(place, room - left)
        if kept == 0 and (frame.rows or (cells and cut)):  # a query cut before its first row has rows too
            return None
        if cut or kept < len(frame.rows):
            self.cut.add(place)
        return replace(frame, rows=frame.rows[:kept])


@dataclass(slots=True)
class _Wire:
    """The rows of a frame that some card had room for (and at most one more), as the answer writes them, made once for
    the cards that draw it."""

    rows: list[list[WireCell]]
    ends: list[int]
    """The bytes of the JSON of the rows up to each one."""
    head: int
    """The bytes of its columns' JSON, and of a pivot's table."""
    pivot: Obj | None = None


@dataclass(slots=True)
class _Answer:
    """The cards' answers (S2514 RT-H2). `run` counts every other part first: the option lists, the parameters, the help
    texts, the ids and the dashboard's own issues; `room` is what the frames may take in all, their columns included;
    the cards' issues have a part of their own."""

    limits: RunLimits
    room: int
    most: int
    """What one card's frame may take of it."""
    check_only: bool
    operating: Sequence[str] = ()
    wires: dict[Parts, _Wire] = field(default_factory=dict[Parts, _Wire])
    too_large: set[Parts] = field(default_factory=set[Parts])
    """The frames a card found no room for: the room only shrinks, so no later card writes them again."""

    def card(
        self,
        steps: _Steps,
        i: int,
        ready: _Ready,
        warnings: Sequence[Issue],
        unlisted: int,
    ) -> CardRun:
        """The card `i`'s answer; `unlisted`, how many issues the checker found on it beyond those it kept."""
        card, reads, help_ = steps.doc["widgets"][i], ready.reads, ready.help
        issues = list(ready.found)
        frame: Frame | None = None
        if not issues:
            done = steps.done[reads[-1]]  # its output, whose inputs all come before it
            if isinstance(done, tuple):
                issues += done
            elif can_draw(card["visualization"], done, ("widgets", i, "visualization"), issues.append):
                frame = done
        rows: Sequence[Sequence[WireCell]] = ()
        cut = False
        if frame is not None:
            found = self._rows(reads[-1], frame)
            if found is None:
                issues.append(issue(Code.SHAPE, ("widgets", i, "output"), rule=NO_ROOM))
            else:
                rows = found
                cut = len(rows) < len(frame.rows) or reads[-1] in steps.cut
        failed = frame is None or bool(issues)
        if cut:
            issues.append(issue(Code.ROWS_CAPPED, ("widgets", i), rows=len(rows)))
        issues += [note for place in reads for note in steps.notes.get(place, ())]
        issues = list({(one.code, one.at, *one.args.values()): one for one in (*issues, *warnings)}.values())
        listed = [named(one, steps.doc) for one in issues[: self.limits.card_issues]]
        ends = list(accumulate(map(issue_size, listed)))
        listed = listed[: max(1, bisect_right(ends, self.limits.answer_bytes // ISSUES_PART // MAX_WIDGETS))]
        status: Literal["ok", "empty", "error"] = "ok"
        if failed:
            status = "error"
        elif not rows:
            status = "empty"
        shown = None if failed or self.check_only else frame
        turned = None if shown is None or not _asks_lines(help_) else self._negated(card["visualization"], shown, rows)
        total = len(issues) + unlisted
        own = tuple(ready.own.values())
        table = None if shown is None or shown.pivot is None else self.wires[reads[-1]].pivot
        return CardRun(i, card.get("id"), status, tuple(listed), total, own, help_, shown, rows, table, cut, turned)

    def failed(self, steps: _Steps, i: int, ready: _Ready, room: int) -> CardRun:
        """The card `i` whose answer our own code failed on; what it took of the room is given back."""
        self.room = room
        said = named(_internal(("widgets", i)), steps.doc)
        own = tuple(ready.own.values())
        return CardRun(i, steps.doc["widgets"][i].get("id"), "error", (said,), 1, own, ready.help)

    def _negated(
        self, viz: Obj, frame: Frame, rows: Sequence[Sequence[WireCell]]
    ) -> tuple[tuple[str, str], ...] | None:
        """The card's own lines with the sign turned (B-boards B.8 item 14), the ledger's operating currencies first,
        then by code; None when it draws no money, or more lines than its help or the answer has room for."""
        found = lines(viz, frame, rows)
        if found is None or len(found) > MAX_LINES:
            return None
        place = currency_order(self.operating)
        found.sort(key=lambda line: place(line[1]))
        turned = tuple((plain(negated(exact_sum((amount,)))), code) for amount, code in found)
        size = _bytes(turned)
        if size > self.room:
            return None
        self.room -= size
        return turned

    def _rows(self, place: Parts, frame: Frame) -> Sequence[Sequence[WireCell]] | None:
        """The frame's rows that fit, counted for this card; None when it has rows and room for none, and for a pivot
        without room for all of it."""
        if place in self.too_large:
            return None
        wire = self.wires.get(place) or _Wire([], [], _bytes([column_out(one) for one in frame.columns]))
        room = min(self.room, self.most) - wire.head
        end = wire.ends[-1] if wire.ends else 0
        # S2520 RT-2: written only until the room is used, since a number of a few bytes may be 300 as text. The room
        # only shrinks, so a later card never needs more of the frame than an earlier one did
        for row in islice(frame.rows, len(wire.rows), None):
            if end > room:
                break
            wire.rows.append([_written(cell) for cell in row])
            end += len(json.dumps(wire.rows[-1], ensure_ascii=False).encode()) + 1
            wire.ends.append(end)
        if frame.pivot is not None and wire.pivot is None and end <= room:  # its table only once its rows fit
            wire.pivot = _pivot(frame.pivot)
            size = _bytes(wire.pivot)
            wire.head += size
            room -= size
        fits = bisect_right(wire.ends, room)
        if room < 0 or (frame.rows and fits == 0) or (frame.pivot is not None and fits < len(frame.rows)):
            self.too_large.add(place)
            self.wires.pop(place, None)
            return None
        self.wires[place] = wire
        self.room -= wire.head + (wire.ends[fits - 1] if fits else 0)
        return wire.rows if fits == len(wire.rows) else wire.rows[:fits]


def _bytes(value: object) -> int:
    """The bytes of `value`'s JSON, at least as many as the answer writes."""
    return len(json.dumps(value, ensure_ascii=False, default=str).encode())


def column_out(one: Column) -> dict[str, Any]:
    """A column as the answer has it."""
    return {
        "name": one.name,
        "type": one.type,
        "currency_column": one.currency_column,
        "day_column": one.day_column,
        "additive": one.additive,
    }


def _pivot(found: Pivot) -> Obj:
    def line(one: PivotLine) -> dict[str, Any]:
        return {
            "key": _written(one.key),
            "currency": one.currency,
            "cells": [{"column": at, "value": _written(cell)} for at, cell in one.cells],
            "total": _written(one.total),
        }

    return {
        "columns": [
            {
                "key": _written(one.key),
                "label": _written(one.label),
                "first_day": one.first_day,
                "last_day": one.last_day,
            }
            for one in found.columns
        ],
        "rows": [line(one) for one in found.lines],
        "totals": [line(one) for one in found.totals],
        "row_totals": found.row_totals,
        "column_totals": found.column_totals,
    }


def _measured(one: MeasuredColumn) -> Column:
    return Column(
        one.name, one.type, one.currency_column, one.day_column, one.adds,
        period=one.period, whole=one.whole, flow=one.flow,
    )  # fmt: skip


def _param_size(one: Resolved) -> int:
    generated = {"gen": one.generated, "label": one.generated_label}
    return _bytes({"name": one.name, "value": one.value, "options": 0, "generated": generated, "rejected": False})


def _held(cell: Cell) -> int:
    """The memory of a cell, a list's texts included."""
    return sys.getsizeof(cell) + (sum(map(sys.getsizeof, cell)) if isinstance(cell, tuple) else 0)


def _written(cell: Cell) -> WireCell:
    if isinstance(cell, tuple):
        return list(cell)
    return cell if cell is None or isinstance(cell, bool | str) else written(cell)


def _asks_lines(help_: str | None) -> bool:
    return help_ is not None and any(inner(token) == LINES for token in TOKEN.findall(help_))


def _help(text: object, values: Mapping[str, Resolved], period: tuple[str, str] | None) -> str | None:
    """A card's `helpText` with each `{{params.…}}` and `{{period.…}}` filled (B-boards B.8 item 14). A token stays for
    the window when it has a format (the window's, ADR-0023), names `lines.negated`, or has no value here; and all of
    them stay when the values would make a token of their own."""
    if not isinstance(text, str):
        return None
    left: list[str] = []

    def fill(token: str) -> str:
        said = inner(token)
        if period is not None and said in ("period.from", "period.to"):
            return period[said == "period.to"]
        found = values.get(said.removeprefix("params.")) if said.startswith("params.") else None
        if found is None or found.value is None:
            left.append(token)
            return token
        return written(found.value)

    filled = TOKEN.sub(lambda m: fill(m.group()), text)
    return filled if TOKEN.findall(filled) == left else text
