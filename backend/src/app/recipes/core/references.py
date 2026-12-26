"""The checker's stage 3: references, the step graph, tokens and the grid (B-core B.1, B.3 stage 3; S2500).

It reads the parsed document as plain JSON values and skips whatever has the wrong shape (stage 2 reports that), so a
shape error in one widget never hides a reference error in another ("each stage stops only what depends on it").

- **Ids**: widget ids are unique in the dashboard; a step id is unique among the dashboard's shared steps and its
  widget's own steps together, so a reference is just an id (B.1); parameter names are unique where they are declared.
- **References**: an `sql` or `fn` step's `inputs` name steps in its scope (a widget step: its widget's steps and the
  shared steps; a shared step: the shared steps); `output` names a step in scope, and a widget with no steps of its own
  must name a shared step; `minParam`, `maxParam`, `showWhen.param` and `period` name parameters in scope (a widget's
  and the dashboard's); a widget parameter with `inherits: true` needs a dashboard parameter of its name.
- **The graph**: the steps' order in the file is for reading only (v0.3: "execution order is the topological sort");
  a cycle, a step reading itself included, is an error.
- **Tokens** (B.1 "Templates"): a widget's `title` may hold `{{params.x}}`, `{{params.x:format}}` and, under a period,
  `{{period.from}}` and `{{period.to}}`; its `helpText` also `{{lines.negated}}`; strings in a step's `args` and
  `ledger` spec may hold the params and period tokens and never `{{steps.x}}` (M12: frames travel in `inputs`); SQL and
  BQL hold no token at all (they take `:name`); the dashboard's title, a parameter's label and options' labels and the
  metadata hint hold none. The tokens of links, colours and `emptyText` live in a visualization's keys (BC2's stage 4).
- **The grid**: `area` is `row-start / col-start / row-end / col-end`, each a positive integer or `span n`, inside
  `layout.columns`; two widgets whose places overlap get a warning each; a widget with no `area` is not shown (a note).
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Final, cast

from app.recipes.core.issues import Code, Issue, issue, pointer

__all__ = ["AUTO", "MAX_CYCLE_NAMES", "MAX_PAIR_CHECKS", "Area", "parse_area", "references"]

STEP_KINDS: Final = frozenset({"sql", "bql", "ledger", "fn"})
TOKEN: Final = re.compile(r"\{\{([^{}]*)\}\}")
"""A token: `{{`, text without a brace, `}}`. No brace inside keeps the scan linear: each place that starts `{{` is
tried in constant steps (a lazy `.*?` tried every later place, quadratic on `{{{{…` with no `}}`; S2500 V1-F1)."""
_PARAM_TOKEN: Final = re.compile(r"^params\.([^:]+)(?::.+)?$")
_PERIOD_TOKENS: Final = frozenset({"period.from", "period.to"})

type Json = object
type Parts = tuple[str | int, ...]


AUTO: Final = (0, 0)
"""An axis given as two spans: the grid places it, so it is not checked against the columns or for overlaps."""


@dataclass(frozen=True, slots=True)
class Area:
    """A widget's place, in grid lines (start inclusive, end exclusive), or `AUTO` on an axis of two spans."""

    row: tuple[int, int]
    col: tuple[int, int]


MAX_LINE_DIGITS: Final = 9
"""A grid line or a span has at most 9 digits (below a billion): read by `int` only within that, never a long text
(Python refuses an `int` of over 4,300 digits; S2500 V1-F5)."""
_SPAN: Final = re.compile(r"^span ([0-9]+)$")
_LINE: Final = re.compile(r"^[0-9]+$")
GRAMMAR: Final = 'a place is "row-start / col-start / row-end / col-end", each a whole number or "span n"'


def parse_area(text: str) -> Area | str:
    """`area`'s grammar (the module's docstring): the place, or the rule it breaks, in our words."""
    parts = [p.strip() for p in text.split("/")]
    if len(parts) != 4:
        return GRAMMAR
    sides: list[tuple[str, int]] = []
    for part in parts:
        m = _SPAN.match(part)
        digits = m.group(1) if m else part if _LINE.match(part) else None
        if digits is None:
            return GRAMMAR
        if len(digits) > MAX_LINE_DIGITS:
            return f"a grid line or a span has at most {MAX_LINE_DIGITS} digits"
        if int(digits) == 0:
            return "grid lines and spans start at 1"
        sides.append(("span" if m else "line", int(digits)))
    row, col = _axis(sides[0], sides[2]), _axis(sides[1], sides[3])
    if isinstance(row, str):
        return row
    if isinstance(col, str):
        return col
    return Area(row, col)


def _axis(start: tuple[str, int], end: tuple[str, int]) -> tuple[int, int] | str:
    match start, end:
        case ("line", s), ("line", e):
            return (s, e) if e > s else "an end line must come after its start line"
        case ("line", s), ("span", n):
            return (s, s + n)
        case ("span", n), ("line", e):
            return (e - n, e) if e - n >= 1 else "a span before an end line cannot reach back past line 1"
        case _:
            return AUTO


@dataclass(slots=True)
class _Scope:
    """What a widget or the dashboard can name."""

    steps: frozenset[str]
    params: frozenset[str]
    has_period: bool


def _dicts(value: Json) -> Iterator[tuple[int, dict[str, Json]]]:
    if isinstance(value, list):
        for i, item in enumerate(cast("list[Json]", value)):
            found = _obj(item)
            if found is not None:
                yield i, found


def _str(value: Json) -> str | None:
    return value if isinstance(value, str) else None


def _obj(value: Json) -> dict[str, Json] | None:
    return cast("dict[str, Json]", value) if isinstance(value, dict) else None


def _strs(value: Json) -> list[tuple[int, str]]:
    if not isinstance(value, list):
        return []
    return [(i, v) for i, v in enumerate(cast("list[Json]", value)) if isinstance(v, str)]


class _Checker:
    def __init__(self, doc: Mapping[str, Json]) -> None:
        self.doc = doc
        self.out: list[Issue] = []

    def add(self, found: Issue, *, widget: str | None = None, step: str | None = None) -> None:
        self.out.append(
            Issue(
                found.severity,
                found.code,
                found.args,
                found.path,
                widget=widget,
                step=step,
                suggestion=found.suggestion,
            )
        )

    # -- parameters ----------------------------------------------------------------------------------------------------

    def param_names(self, params: Json, at: Parts, widget: str | None) -> frozenset[str]:
        seen: set[str] = set()
        for i, param in _dicts(params):
            name = _str(param.get("name"))
            if name is None:
                continue
            if name in seen:
                self.add(issue(Code.DUPLICATE_ID, pointer(*at, i, "name"), id=name), widget=widget)
            seen.add(name)
        return frozenset(seen)

    def check_params(
        self, params: Json, at: Parts, scope: _Scope, widget: str | None, dashboard_params: frozenset[str] | None
    ) -> None:
        for i, param in _dicts(params):
            for key in ("minParam", "maxParam"):
                name = _str(param.get(key))
                if name is not None and name not in scope.params:
                    self.add(issue(Code.UNKNOWN_REF, pointer(*at, i, key), name=name, what="parameter"), widget=widget)
            show = _obj(param.get("showWhen"))
            if show is not None:
                name = _str(show.get("param"))
                if name is not None and name not in scope.params:
                    path = pointer(*at, i, "showWhen", "param")
                    self.add(issue(Code.UNKNOWN_REF, path, name=name, what="parameter"), widget=widget)
            name = _str(param.get("name"))
            inherits = dashboard_params is not None and param.get("inherits") is True
            if inherits and name is not None and name not in (dashboard_params or ()):
                path = pointer(*at, i, "inherits")
                self.add(issue(Code.UNKNOWN_REF, path, name=name, what="dashboard parameter"), widget=widget)
            self.no_tokens(param.get("label"), (*at, i, "label"), widget)
            for j, option in _dicts(param.get("options")):
                self.no_tokens(option.get("label"), (*at, i, "options", j, "label"), widget)

    def check_period(self, period: Json, at: Parts, params: frozenset[str], widget: str | None) -> bool:
        named = _obj(period)
        if named is None:
            return False
        for key, value in named.items():
            name = _str(value)
            if name is not None and name not in params:
                self.add(issue(Code.UNKNOWN_REF, pointer(*at, key), name=name, what="parameter"), widget=widget)
        return True

    # -- steps ---------------------------------------------------------------------------------------------------------

    def step_ids(self, steps: Json, at: Parts, taken: frozenset[str], widget: str | None) -> list[tuple[int, str]]:
        seen: set[str] = set()
        ids: list[tuple[int, str]] = []
        for i, step in _dicts(steps):
            sid = _str(step.get("id"))
            if sid is None:
                continue
            if sid in seen or sid in taken:
                self.add(issue(Code.DUPLICATE_ID, pointer(*at, i, "id"), id=sid), widget=widget, step=sid)
            seen.add(sid)
            ids.append((i, sid))
        return ids

    def check_steps(self, steps: Json, at: Parts, scope: _Scope, widget: str | None) -> None:
        graph: dict[str, list[str]] = {}
        where: dict[str, int] = {}
        for i, step in _dicts(steps):
            sid = _str(step.get("id"))
            kind = step.get("kind")
            reads: list[str] = []
            for j, name in _strs(step.get("inputs")):
                if name not in scope.steps:
                    path = pointer(*at, i, "inputs", j)
                    self.add(issue(Code.UNKNOWN_REF, path, name=name, what="step"), widget=widget, step=sid)
                else:
                    reads.append(name)
            if sid is not None and sid not in graph:
                graph[sid] = reads
                where[sid] = i
            for key in ("sql", "bql"):
                text = _str(step.get(key))
                if kind == key and text is not None and "{{" in text:
                    rule = "SQL and BQL take :name for a parameter, never a {{…}} token"
                    self.add(issue(Code.BAD_VALUE, pointer(*at, i, key), rule=rule), widget=widget, step=sid)
            for key in ("args", "ledger"):
                for parts, text in _texts(step.get(key), (*at, i, key)):
                    self.tokens(text, parts, scope, widget, sid, allowed=frozenset(), args=True)
        ring = _cycle(graph)
        if ring is not None:
            first = min(ring, key=lambda s: where[s])
            shown = [*ring[:MAX_CYCLE_NAMES], ring[0]] if len(ring) <= MAX_CYCLE_NAMES else ring[:MAX_CYCLE_NAMES]
            names = " → ".join(shown) + ("" if len(ring) <= MAX_CYCLE_NAMES else f" → … ({len(ring)} steps)")
            self.add(issue(Code.CYCLE, pointer(*at, where[first], "inputs"), steps=names), widget=widget, step=first)

    # -- tokens --------------------------------------------------------------------------------------------------------

    def no_tokens(self, value: Json, at: Parts, widget: str | None) -> None:
        text = _str(value)
        if text is not None and TOKEN.search(text):
            rule = "this text is shown as written and holds no {{…}} token"
            self.add(issue(Code.BAD_VALUE, pointer(*at), rule=rule), widget=widget)

    def tokens(
        self,
        text: str,
        at: Parts,
        scope: _Scope,
        widget: str | None,
        step: str | None,
        *,
        allowed: frozenset[str],
        args: bool = False,
    ) -> None:
        for match in TOKEN.finditer(text):
            inner = match.group(1).strip()
            rule = _token_rule(inner, scope, allowed, args=args)
            if rule is None:
                continue
            if isinstance(rule, tuple):
                self.add(
                    issue(Code.UNKNOWN_REF, pointer(*at), name=rule[0], what="parameter"), widget=widget, step=step
                )
            else:
                self.add(issue(Code.BAD_VALUE, pointer(*at), rule=rule), widget=widget, step=step)

    # -- the grid ------------------------------------------------------------------------------------------------------

    def grid(self, widgets: Json) -> None:
        layout = _obj(self.doc.get("layout"))
        columns = layout.get("columns") if layout is not None else None
        placed: list[tuple[int, str | None, Area]] = []
        for i, widget in _dicts(widgets):
            title = _str(widget.get("title"))
            if "area" not in widget:
                self.add(issue(Code.NOT_SHOWN, pointer("widgets", i)), widget=title)
                continue
            text = _str(widget.get("area"))
            if text is None:
                continue  # stage 2's
            area = parse_area(text)
            if isinstance(area, str):
                self.add(issue(Code.BAD_VALUE, pointer("widgets", i, "area"), rule=area), widget=title)
                continue
            counted = isinstance(columns, int) and not isinstance(columns, bool)
            if counted and area.col != AUTO and area.col[1] > cast("int", columns) + 1:
                rule = f"the place must lie inside the grid's {columns} columns"
                self.add(issue(Code.BAD_VALUE, pointer("widgets", i, "area"), rule=rule), widget=title)
                continue
            placed.append((i, title, area))
        self.overlaps(placed)

    def overlaps(self, placed: Sequence[tuple[int, str | None, Area]]) -> None:
        """One warning per widget whose place overlaps another's, naming the first such widget it meets (so at most
        one issue per widget, never one per pair; S2500 V1-F2). The pairs compared are at most `MAX_PAIR_CHECKS`;
        past that one note, `OVERLAP_NOT_CHECKED`, counts the placed widgets not compared with every other one (the
        widget where the bound was met included; V2-L3)."""
        named: dict[int, str] = {}
        checks = 0
        for a, (i, title, area) in enumerate(placed):
            for j, other, area2 in placed[a + 1 :]:
                checks += 1
                if checks > MAX_PAIR_CHECKS:
                    left = len(placed) - a
                    self.add(issue(Code.OVERLAP_NOT_CHECKED, pointer("widgets", i), count=left), widget=title)
                    self.name_overlaps(named, placed)
                    return
                if _overlap(area, area2):
                    named.setdefault(i, other or "")
                    named.setdefault(j, title or "")
        self.name_overlaps(named, placed)

    def name_overlaps(self, named: Mapping[int, str], placed: Sequence[tuple[int, str | None, Area]]) -> None:
        for i, title, _ in placed:
            if i in named:
                self.add(issue(Code.AREA_OVERLAP, pointer("widgets", i, "area"), other=named[i]), widget=title)


MAX_PAIR_CHECKS: Final = 250_000
"""The most pairs of widgets compared for overlaps: every pair of 700 widgets, about a quarter second (S2500 V1-F2;
0.3.0's largest dashboard has under 50)."""
MAX_CYCLE_NAMES: Final = 10
"""A cycle's issue names at most its first 10 steps, then their count (S2500 V1-F3)."""


def _cycle(graph: Mapping[str, Sequence[str]]) -> list[str] | None:
    """One cycle of `graph`'s steps (an edge to a step outside it is a shared step, never in a cycle here), or None:
    a depth-first walk that stops at the first edge back onto its path, linear in the steps and edges."""
    state: dict[str, int] = {}  # 1 on the path, 2 done
    for start in graph:
        if state.get(start):
            continue
        path: list[str] = [start]
        on_path: dict[str, int] = {start: 0}
        stack: list[tuple[str, Iterator[str]]] = [(start, iter(graph[start]))]
        state[start] = 1
        while stack:
            node, edges = stack[-1]
            nxt = next(edges, None)
            if nxt is None:
                state[node] = 2
                del on_path[path.pop()]
                stack.pop()
            elif nxt in graph and state.get(nxt) == 1:
                return path[on_path[nxt] :]
            elif nxt in graph and not state.get(nxt):
                state[nxt] = 1
                on_path[nxt] = len(path)
                path.append(nxt)
                stack.append((nxt, iter(graph[nxt])))
    return None


def _overlap(a: Area, b: Area) -> bool:
    if AUTO in (a.row, a.col, b.row, b.col):
        return False
    return a.row[0] < b.row[1] and b.row[0] < a.row[1] and a.col[0] < b.col[1] and b.col[0] < a.col[1]


def _token_rule(inner: str, scope: _Scope, allowed: frozenset[str], *, args: bool) -> str | tuple[str] | None:
    """None when the token may stand here; a parameter's name it names but that is not in scope; else the rule."""
    if m := _PARAM_TOKEN.match(inner):
        name = m.group(1)
        return None if name in scope.params else (name,)
    if inner in _PERIOD_TOKENS:
        return None if scope.has_period else 'a "{{period.…}}" token needs a period ("period") here'
    if inner in allowed:
        return None
    root = inner.split(".", 1)[0]
    if args and root in ("steps", "dashboard"):
        return 'a step\'s frame is named in "inputs", never as a {{steps.…}} token'
    if root in ("row", "column", "value"):
        return "this token works only in a link"
    if root == "theme":
        return "a theme token works only in a colour setting"
    if root == "lines":
        return 'this token works only in "helpText"'
    return "this is not a token Finzytrack knows"


def _texts(value: Json, at: Parts) -> Iterator[tuple[Parts, str]]:
    """Every string inside `value`, with its place (iterative: the depth is bounded before this stage)."""
    stack: list[tuple[Parts, Json]] = [(at, value)]
    while stack:
        parts, node = stack.pop()
        if isinstance(node, str):
            yield parts, node
        elif isinstance(node, dict):
            stack.extend(((*parts, k), v) for k, v in reversed(list(cast("dict[str, Json]", node).items())))
        elif isinstance(node, list):
            stack.extend(((*parts, i), v) for i, v in reversed(list(enumerate(cast("list[Json]", node)))))


def references(doc: Mapping[str, Json]) -> list[Issue]:
    """Stage 3's issues for a parsed version 3 document (the module's docstring)."""
    check = _Checker(doc)
    dash_params = check.param_names(doc.get("params"), ("params",), None)
    dash_period = check.check_period(doc.get("period"), ("period",), dash_params, None)
    shared = check.step_ids(doc.get("steps"), ("steps",), frozenset(), None)
    shared_ids = frozenset(sid for _, sid in shared)
    dash_scope = _Scope(shared_ids, dash_params, dash_period)
    check.check_params(doc.get("params"), ("params",), dash_scope, None, None)
    check.check_steps(doc.get("steps"), ("steps",), dash_scope, None)
    check.no_tokens(doc.get("title"), ("title",), None)
    hint = _obj(doc.get("metadataHint"))
    if hint is not None:
        check.no_tokens(hint.get("text"), ("metadataHint", "text"), None)
    seen: set[str] = set()
    widgets = doc.get("widgets")
    for i, widget in _dicts(widgets):
        title = _str(widget.get("title"))
        wid = _str(widget.get("id"))
        if wid is not None:
            if wid in seen:
                check.add(issue(Code.DUPLICATE_ID, pointer("widgets", i, "id"), id=wid), widget=title)
            seen.add(wid)
        at: Parts = ("widgets", i)
        own_params = check.param_names(widget.get("params"), (*at, "params"), title)
        params = own_params | dash_params
        has_period = check.check_period(widget.get("period"), (*at, "period"), params, title) or dash_period
        own = check.step_ids(widget.get("steps"), (*at, "steps"), shared_ids, title)
        scope = _Scope(frozenset(sid for _, sid in own) | shared_ids, params, has_period)
        check.check_params(widget.get("params"), (*at, "params"), scope, title, dash_params)
        check.check_steps(widget.get("steps"), (*at, "steps"), scope, title)
        output = _str(widget.get("output"))
        has_steps = isinstance(widget.get("steps"), list) and bool(widget.get("steps"))
        if output is not None and output not in scope.steps:
            check.add(issue(Code.UNKNOWN_REF, pointer(*at, "output"), name=output, what="step"), widget=title)
        elif output is None and not has_steps and "output" not in widget:
            check.add(issue(Code.MISSING_KEY, pointer(*at, "output"), key="output"), widget=title)
        if (text := _str(widget.get("title"))) is not None:
            check.tokens(text, (*at, "title"), scope, title, None, allowed=frozenset())
        if (text := _str(widget.get("helpText"))) is not None:
            check.tokens(text, (*at, "helpText"), scope, title, None, allowed=frozenset({"lines.negated"}))
    check.grid(widgets)
    return check.out
