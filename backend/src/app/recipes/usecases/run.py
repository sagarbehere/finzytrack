"""One run of a dashboard's cards on one generation of the mirror (B-core B.3 stage 5, B.5, B.7; S2514, BC6a part 3).

**What may run.** A `ledger` step's figures are the domain's (`app.recipes.usecases.figures`, `app.measures`; S2522);
what it says of them (`notes`) reaches every card that reads it, also through a function. `RunSql.query` is the one way
a recipe's SQL runs (`app.mirror.run_apart`: a process of its own that the run ends), and it takes a `Passed`: a
statement the gate prepared whole and allowed (`app.mirror.prepare_apart`; BL-2510, BL-2511). A statement with any
other answer, a step kind or function other slices own (`app.recipes.core.plan.NOT_BUILT`) and a step the checker has
an error on are errors of the cards that read them, known before anything runs; a card with one runs none of its steps.
The run refuses the dashboard as a whole (`RecipeInvalid`) when it has no document, when an error stands where no card
can say it, and when the check lists fewer errors than it counted, since the rest could be any card's.

**One step at a time**, inputs first, each once; the generation, the ledger's facts and `today` are the caller's, one
for the run. A step that fails fails what reads it, and nothing else. **Nothing is worked out from a part**: a function
whose input was cut (`ROWS_CAPPED`) is an error; a cut frame is only shown. `empty` is a step that ran to its end and
gave no row.

**Bounds** (`RunLimits`; IMP-0146): the statements and the options of the parameters' lists, counted before anything
runs; the run's time, read before each step and each card, with each query given what is left of it (`RunDeadline`: no
answer at all), and the run's stop (`Stopped`), both kept by ending the query's process whatever it is doing; the rows
of a query; the memory of all the frames the run keeps, a function's rows too, and the bytes of the whole answer
(`_Answer`), a frame counted for each card that draws it: past either the rows are cut, and with room for none the step
or card is an error.

`check_only` (F19) runs the same steps on the same rows and leaves the frames out, so it says of each card what the run
says (V2-F3: one row of each query said wrong things of the others).
"""

from __future__ import annotations

import json
import sys
from bisect import bisect_right
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from itertools import accumulate, islice
from typing import Any, Final, Literal, cast

from app.domain.money import exact_sum, negated, plain
from app.measures.ledger import MeasuredRows, NoReading
from app.mirror.apart import SqlChildren
from app.mirror.files import MirrorUnavailable
from app.mirror.listing import MeasuredAccounts
from app.mirror.query import SLOT, QueryRefused, QueryRows
from app.mirror.reader import Reader
from app.mirror.run_apart import NoAnswer, RunSql
from app.mirror.schema_only import Passed
from app.recipes.core import functions, plan
from app.recipes.core.drawn import can_draw, lines
from app.recipes.core.frames import Cell, Column, Frame, typed
from app.recipes.core.issues import Code, Issue, Parts, cut_middle, issue
from app.recipes.core.limits import MAX_WIDGETS
from app.recipes.core.params import MAX_SENT, Ledger, Option, Resolved, bind, period_of, resolve, written
from app.recipes.core.tokens import TOKEN, inner
from app.recipes.usecases.arguments import arguments
from app.recipes.usecases.check import Checked, issue_size, named
from app.recipes.usecases.figures import figures
from app.recipes.usecases.stage6 import gate_issue

__all__ = [
    "Asked",
    "CardRun",
    "NoMirror",
    "Ran",
    "RecipeInvalid",
    "RunDeadline",
    "RunLimits",
    "Stopped",
    "WireCell",
    "run",
]

type Obj = Mapping[str, Any]
type Given = Mapping[str, str | int | bool]
type WireCell = str | bool | None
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
    """The options of every list a source or a generator gives, as sent: more than every source together sends."""
    card_issues: int = 20
    """The issues listed for a card; all are counted."""


ISSUES_PART: Final = 8
"""One part in this many of `answer_bytes` is kept for the cards' issues, shared by the most cards there can be."""
FAILED: Final = "the process that ran it stopped before it had answered; try again"
MAX_LINES: Final = 50
"""The most lines of a card its help repeats negated: with more, none."""
LINES: Final = "lines.negated"
"""The token in a help text that asks for them."""
NO_ROOM: Final = "its rows do not fit in the memory one dashboard may use; show fewer cards or rows"


class RecipeInvalid(Exception):
    """The dashboard cannot run as a whole: `issues`, of `total`."""

    def __init__(self, issues: tuple[Issue, ...], total: int) -> None:
        super().__init__(total)
        self.issues = issues
        self.total = total


class RunDeadline(Exception):
    """The run's time is up: it has no answer."""


class Stopped(Exception):
    """It was told to stop: its client left, its workspace's open ended, or the app quits."""


class NoMirror(Exception):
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
    id: str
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
    truncated: bool = False
    lines_negated: tuple[tuple[str, str], ...] | None = None
    """For a help text that asks for them, the amounts it draws with the sign turned, each with its currency."""


@dataclass(frozen=True, slots=True)
class Ran:
    params: tuple[Resolved, ...]
    cards: tuple[CardRun, ...]
    issues: tuple[Issue, ...]
    """The checker's errors and warnings that stand in no card."""


@dataclass(frozen=True, slots=True)
class _Errors:
    """The checker's errors by where they stop the run (the module's docstring)."""

    cards: Mapping[int, list[Issue]]
    steps: Mapping[int, list[Issue]]
    params: Mapping[str, Issue]


def _errors(checked: Checked, doc: Obj) -> _Errors:
    found = checked.errors
    if found is None:
        raise RecipeInvalid(checked.issues, checked.total)
    cards: dict[int, list[Issue]] = {}
    steps: dict[int, list[Issue]] = {}
    params: dict[str, Issue] = {}
    for one in found:
        match one.at:
            case ("widgets", int() as i, *_):
                cards.setdefault(i, []).append(one)
            case ("steps", int() as i, *_):
                steps.setdefault(i, []).append(one)
            case ("params", int() as i, *_):
                params.setdefault(doc["params"][i]["name"], one)
            case _:
                raise RecipeInvalid(checked.issues, checked.total)
    return _Errors(cards, steps, params)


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
) -> Ran:
    """The answer for the asked cards (the module's docstring); `links`, the warnings of links to other dashboards;
    `mirror`, the file of the generation the run pinned; `children` starts the process of its SQL and says when the run
    is to stop; `deadline`, on `monotonic`'s clock, when the run's time is up."""
    if checked.document is None:
        raise RecipeInvalid(checked.issues, checked.total)
    doc: Obj = checked.document
    errors = _errors(checked, doc)
    cards = [i for i, card in enumerate(doc["widgets"]) if asked.widgets is None or card["id"] in asked.widgets]
    shared = plan.shared_steps(doc)
    reads = {i: plan.reads(doc, shared, i) for i in cards}
    places = dict.fromkeys(place for i in cards for place in reads[i])
    count = sum(plan.step_at(doc, place)["kind"] == "sql" for place in places)
    if count > limits.statements:
        what = "SQL statements to run at once"
        raise RecipeInvalid((issue(Code.TOO_MANY, (), count=count, limit=limits.statements, what=what),), 1)
    lists: dict[str, tuple[Option, ...]] = {}
    params = resolve(doc.get("params") or [], asked.params, today, ledger, lists=lists, wrong=errors.params)
    queries = RunSql(mirror, children, monotonic)
    steps = _Steps(
        doc, shared, checked, queries, Reader(mirror), ledger.operating, today, limits, deadline, monotonic,
        children.stopped, params,
    )  # fmt: skip
    before: dict[int, list[Issue]] = {}
    for i in cards:
        steps.tick()  # each card may read long lists of accounts (RT-L1)
        card = doc["widgets"][i]
        found = list(errors.cards.get(i, ()))
        if not found:
            given = asked.widget_params.get(card["id"], {})
            at: Parts = ("widgets", i, "params")
            own = resolve(card.get("params") or [], given, today, ledger, at, inherited=params, lists=lists)
            steps.own[i] = own
            _few_options(lists, limits.options)
            asks = [params[name] for name in (checked.param_deps or {}).get(card["id"]) or ()]
            found += [one.problem for one in (*own.values(), *asks) if one.problem is not None]
            for place in reads[i]:
                found += _cannot_run(doc, checked, errors, place)
            if not reads[i] and not found:  # stage 3 has an error for it: never a card with nothing to say
                found.append(issue(Code.MISSING_KEY, ("widgets", i, "output"), key="output"))
        before[i] = found
    with queries:
        for place in dict.fromkeys(place for i in cards if not before[i] for place in reads[i]):
            steps.step(place)
    warnings: dict[int | None, list[Issue]] = {}
    for one in (*(one for one in checked.issues if one.severity == "warning"), *links):
        at_card = one.at[1] if one.at[:1] == ("widgets",) and len(one.at) > 1 else None
        warnings.setdefault(cast("int | None", at_card), []).append(one)
    elsewhere = [one for one in checked.errors or () if one.at[:1] != ("widgets",)] + warnings.get(None, [])
    helps = {i: _help(doc["widgets"][i].get("helpText"), *steps.values(i)) for i in cards}
    values = [*params.values(), *(one for own in steps.own.values() for one in own.values())]
    fixed = _lists_size(lists) + sum(map(_param_size, values)) + sum(map(issue_size, elsewhere))
    fixed += _bytes([*helps.values(), *(doc["widgets"][i]["id"] for i in cards), *ledger.roots.values()])
    if fixed > limits.answer_bytes // 2:  # the frames need the rest
        what = "bytes of options, parameters and help to answer"
        raise RecipeInvalid((issue(Code.TOO_MANY, (), count=fixed, limit=limits.answer_bytes // 2, what=what),), 1)
    room = limits.answer_bytes - limits.answer_bytes // ISSUES_PART - fixed
    answer = _Answer(limits, room, asked.check_only, ledger.operating)
    out: list[CardRun] = []
    for i in cards:
        steps.tick()
        out.append(answer.card(steps, i, reads[i], before[i], warnings.get(i, []), helps[i]))
    return Ran(tuple(params.values()), tuple(out), tuple(elsewhere))


def _few_options(lists: Mapping[str, Sequence[Option]], limit: int) -> None:
    count = sum(min(len(options), MAX_SENT) for options in lists.values())
    if count > limit:
        found = issue(Code.TOO_MANY, (), count=count, limit=limit, what="options in the parameters' lists")
        raise RecipeInvalid((found,), 1)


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
    ) -> None:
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
        self.room = limits.frames_bytes

    def tick(self) -> None:
        if self.stopped():
            raise Stopped
        if self.monotonic() >= self.deadline:
            raise RunDeadline

    def values(self, card: int | None) -> tuple[Mapping[str, Resolved], tuple[str, str] | None]:
        """The values and the period a card's texts and steps read, or a shared step's (None): the dashboard's."""
        if card is None:
            return self.params, period_of(self.doc.get("period"), self.params)
        values = {**self.params, **self.own.get(card, {})}
        return values, period_of(self.doc["widgets"][card].get("period") or self.doc.get("period"), values)

    def step(self, place: Parts) -> None:
        self.tick()
        inputs = plan.input_places(self.doc, self.shared, place)
        failed = {id(one): one for at in inputs if isinstance(found := self.done[at], tuple) for one in found}
        if failed:
            self.done[place] = tuple(failed.values())  # each once, however many ways lead to it
            return
        issues: list[Issue] = []
        step = plan.step_at(self.doc, place)
        match step["kind"]:
            case "sql":
                frame = self._sql(step, place, issues)
            case "ledger":
                frame = self._ledger(step, place, issues)
            case _:
                frame = self._fn(step, place, inputs, issues)
        self.done[place] = tuple(issues) if frame is None else frame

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
        if self.room <= 0:
            issues.append(issue(Code.SQL_REFUSED, at, what=NO_ROOM))
            return None
        left = self.deadline - self.monotonic()
        if left <= 0:
            raise RunDeadline
        got = self.queries.query(
            passed, bound, rows=self.limits.rows, room=self.room, timeout_s=self.limits.query_s, until=self.deadline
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
                    raise RunDeadline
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
                self.limits.rows, self.tick, issues.append,
            )  # fmt: skip
        except NoReading as bad:
            raise NoMirror(bad.read) from None
        if got is None:
            return None
        frame = Frame("rows", tuple(Column(c.name, c.type, c.currency_column) for c in got.columns), got.rows)
        kept = self._kept(frame, place, cells=True, cut=got.cut)
        if kept is None:
            issues.append(issue(Code.BAD_ARG, place, rule=NO_ROOM))
            return None
        counts = (
            (Code.SCHEDULED_INCLUDED, got.scheduled),
            (Code.FUTURE_EXCLUDED, got.excluded),
            (Code.CLOSED_LEFT_OUT, got.closed_left_out),
        )
        self.notes[place] = [issue(code, (*place, "ledger"), count=count) for code, count in counts if count]
        return kept

    def _fn(self, step: Obj, place: Parts, inputs: Sequence[Parts], issues: list[Issue]) -> Frame | None:
        (source,) = inputs  # each function that runs reads one step (stage 4 counts them)
        if source in self.cut:
            rule = f'"{step["inputs"][0]}" gives more rows than are read, and nothing is worked out from a part of them'
            issues.append(issue(Code.BAD_ARG, (*place, "inputs", 0), rule=rule))
            return None
        values, period = self.values(cast("int", place[1]) if place[0] == "widgets" else None)
        args = arguments(step, place, values, period, issues.append)
        if args is None:
            return None
        frame = functions.apply(step["fn"], cast("Frame", self.done[source]), args, place, issues.append)
        if frame is None:
            return None
        kept = self._kept(frame, place, cells=False, cut=False)
        if kept is None:
            issues.append(issue(Code.BAD_ARG, place, rule=NO_ROOM))
        return kept

    def _kept(self, frame: Frame, place: Parts, *, cells: bool, cut: bool) -> Frame | None:
        """`frame` counted against the run's memory (its `cells` too, unless another frame holds them), cut to what is
        left; None when it has rows and room for none."""
        kept = len(frame.rows)
        for n, row in enumerate(frame.rows):
            self.room -= SLOT + sys.getsizeof(row) + (sum(map(sys.getsizeof, row)) if cells else 0)
            if self.room < 0:
                kept = n
                break
        if kept == 0 and (frame.rows or (cells and cut)):  # a query cut before its first row has rows too
            return None
        if cut or kept < len(frame.rows):
            self.cut.add(place)
        return Frame(frame.shape, frame.columns, frame.rows[:kept])


@dataclass(slots=True)
class _Wire:
    """The rows of a frame that some card had room for (and at most one more), as the answer writes them, made once for
    the cards that draw it."""

    rows: list[list[WireCell]]
    ends: list[int]
    """The bytes of the JSON of the rows up to each one."""
    head: int
    """The bytes of its columns' JSON."""


@dataclass(slots=True)
class _Answer:
    """The cards' answers (S2514 RT-H2). `run` counts every other part first: the option lists, the parameters, the help
    texts, the ids and the dashboard's own issues; `room` is what the frames may take in all, their columns included;
    the cards' issues have a part of their own."""

    limits: RunLimits
    room: int
    check_only: bool
    operating: Sequence[str] = ()
    wires: dict[Parts, _Wire] = field(default_factory=dict[Parts, _Wire])

    def card(
        self,
        steps: _Steps,
        i: int,
        reads: Sequence[Parts],
        before: Sequence[Issue],
        warnings: Sequence[Issue],
        help_: str | None,
    ) -> CardRun:
        card = steps.doc["widgets"][i]
        own = tuple(steps.own.get(i, {}).values())
        issues = list(before)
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
        return CardRun(card["id"], status, tuple(listed), len(issues), own, help_, shown, rows, cut, turned)

    def _negated(
        self, viz: Obj, frame: Frame, rows: Sequence[Sequence[WireCell]]
    ) -> tuple[tuple[str, str], ...] | None:
        """The card's own lines with the sign turned (B-boards B.8 item 14), the ledger's operating currencies first,
        then by code; None when it draws no money, or more lines than its help or the answer has room for."""
        found = lines(viz, frame, rows)
        if found is None or len(found) > MAX_LINES:
            return None
        rank = {code: n for n, code in reversed(list(enumerate(self.operating)))}
        found.sort(key=lambda line: (rank.get(line[1], len(rank)), line[1]))
        turned = tuple((plain(negated(exact_sum((amount,)))), code) for amount, code in found)
        size = _bytes(turned)
        if size > self.room:
            return None
        self.room -= size
        return turned

    def _rows(self, place: Parts, frame: Frame) -> Sequence[Sequence[WireCell]] | None:
        """The frame's rows that fit, counted for this card; None when it has rows and room for none."""
        wire = self.wires.get(place) or _Wire([], [], _head(frame.columns))
        room = self.room - wire.head
        end = wire.ends[-1] if wire.ends else 0
        # S2520 RT-2: written only until the room is used, since a number of a few bytes may be 300 as text. The room
        # only shrinks, so a later card never needs more of the frame than an earlier one did
        for row in islice(frame.rows, len(wire.rows), None):
            if end > room:
                break
            wire.rows.append([_written(cell) for cell in row])
            end += len(json.dumps(wire.rows[-1], ensure_ascii=False).encode()) + 1
            wire.ends.append(end)
        fits = bisect_right(wire.ends, room)
        if room < 0 or (frame.rows and fits == 0):
            return None
        self.wires[place] = wire
        self.room -= wire.head + (wire.ends[fits - 1] if fits else 0)
        return wire.rows if fits == len(wire.rows) else wire.rows[:fits]


def _bytes(value: object) -> int:
    """The bytes of `value`'s JSON, at least as many as the answer writes."""
    return len(json.dumps(value, ensure_ascii=False, default=str).encode())


def _head(columns: Sequence[Column]) -> int:
    return _bytes([{"name": c.name, "type": c.type, "currency_column": c.currency_column} for c in columns])


def _param_size(one: Resolved) -> int:
    generated = {"gen": one.generated, "label": one.generated_label}
    return _bytes({"name": one.name, "value": one.value, "options": 0, "generated": generated, "rejected": False})


def _lists_size(lists: Mapping[str, Sequence[Option]]) -> int:
    sent = (one for options in lists.values() for one in options[:MAX_SENT])
    return sum(_bytes({"value": one.value, "label": one.label}) for one in sent)


def _written(cell: Cell) -> WireCell:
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
