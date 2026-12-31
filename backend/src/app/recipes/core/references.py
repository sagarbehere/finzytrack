"""The checker's stage 3: references, the step graph, tokens and the grid (B-core B.1, B.3 stage 3; S2500).

It reads the parsed document as plain JSON values and skips whatever has the wrong shape (stage 2 reports that), so a
shape error in one widget never hides a reference error in another ("each stage stops only what depends on it").

- **Ids**: widget ids are unique in the dashboard, step ids and parameter names where they are declared. A widget's own
  step wins inside that widget over a shared step of its id (B.1; `OWN_STEP_WINS`, a warning on the shared step).
- **References**: an `sql` or `fn` step's `inputs` name steps in its scope (a widget step: its widget's steps and the
  shared steps; a shared step: the shared steps); `output` names a step in scope, and a widget with no steps of its own
  must name a shared step; `minParam`, `maxParam`, `showWhen.param` and `period` name parameters in scope (a widget's
  and the dashboard's); a widget parameter with `inherits: true` needs a dashboard parameter of its name.
- **The graph**: the steps' order in the file is for reading only (v0.3: "execution order is the topological sort");
  a cycle, a step reading itself included, is an error.
- **Tokens** (B.1 "Templates"): a widget's `title` may hold `{{params.x}}`, `{{params.x:format}}` and, under a period,
  `{{period.from}}` and `{{period.to}}`; its `helpText` also `{{lines.negated}}`; strings in a step's `args` and
  `ledger` spec may hold the params and period tokens, a parameter's without a `:format` (formats are for showing; the
  run refuses one too, S2513), and never `{{steps.x}}` (M12: frames travel in `inputs`); SQL and BQL hold no token at
  all (they take `:name`); the dashboard's title, a parameter's label and options' labels and the metadata hint hold
  none.
- **A visualization's texts** (S2502, BC2; B.1 "Templates", B-boards B.8 item 22), by where they stand: a link's query
  and `select` values may also hold `{{row.x}}`, `{{column.key}}`, `{{column.from}}`, `{{column.to}}` and `{{value}}`;
  `noteTexts` and a read-out link's `label` also `{{row.x}}`; `emptyText` the params and period tokens only; a colour
  setting (`iconColor`, `colors`, and a colour place of a chart's options, as the allow-list states them) is one
  whole `{{theme.…}}` token or none, its grammar stage 2's (`app.recipes.core.colours`), and a theme colour it names
  is one the catalog knows (`UNKNOWN_NAME` with its near-miss); every other text of a visualization none (a field's
  name, a column's label, a kpi's or a series' menu label: B.1 names none for them, S2502 V6; an option's, stage 2's
  `OptionText`, its one issue).

- **`select` links** (S2502; S2500 V1-F9): each parameter a `{select: {param: value}}` link sets is one in scope.
- **The grid**: `area` is `row-start / col-start / row-end / col-end`, each a positive integer or `span n`, inside
  `layout.columns`; two widgets whose places overlap get a warning each; a widget with no `area` is not shown (a note).

**Bounded** (S2500 fix round 3, RT2-H1, V3-F1, V3-F2; the owner's "Count limits (Rec.)", 2026-12-26): the format's
count limits (`app.recipes.core.limits`) hold before this stage runs, so every pair of places is compared; a widget's
scope looks a name up in its own steps or parameters, then the dashboard's, never copying them; a text holds at most
`MAX_TOKENS` tokens (one more is one `TOO_MANY` issue, and its tokens are not judged one by one), its repeated issues
are one, and its place is built only when it has an issue; the texts of a step's `args` and `ledger` spec are walked
with one live place (`app.recipes.core.walk`). Issues go to the caller's `add` as they are found: nothing here keeps
them.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Container, Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from typing import Final, cast

from app.recipes.core.issues import Code, Each, Issue, Parts, issue, plainly
from app.recipes.core.limits import MAX_TOKENS
from app.recipes.core.links import LINK_KEYS, MENU_KEYS
from app.recipes.core.nearmiss import near_miss
from app.recipes.core.tokens import TOKEN, inner, param_name, theme_name
from app.recipes.core.walk import texts

__all__ = ["AUTO", "MAX_CYCLE_NAMES", "Area", "parse_area", "references"]

STEP_KINDS: Final = frozenset({"sql", "bql", "ledger", "fn"})
_PERIOD_TOKENS: Final = frozenset({"period.from", "period.to"})

type Json = object
type Add = Callable[[Issue], None]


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


@dataclass(frozen=True, slots=True)
class _Scope:
    """What a widget or the dashboard can name: its own steps and parameters, then the dashboard's (looked up, never
    copied into one set per widget: RT2-H1)."""

    own_steps: frozenset[str]
    own_params: frozenset[str]
    has_period: bool
    shared_steps: frozenset[str] = frozenset()
    dash_params: frozenset[str] = frozenset()

    def has_step(self, name: str) -> bool:
        return name in self.own_steps or name in self.shared_steps

    def has_param(self, name: str) -> bool:
        return name in self.own_params or name in self.dash_params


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


LINK_TOKENS: Final = frozenset({"row.", "column.key", "column.from", "column.to", "value"})
"""What a link's value may name besides the params and the period (a name ending in "." is a prefix)."""
ROW_TOKENS: Final = frozenset({"row."})
COLOUR_KEYS: Final = frozenset({"iconColor"})
"""A visualization's keys that hold one colour (and `colors`, a map of them)."""


class _Checker:
    def __init__(
        self,
        doc: Mapping[str, Json],
        add: Add,
        theme_tokens: frozenset[str] = frozenset(),
        colour_places: frozenset[tuple[str, ...]] = frozenset(),
        each: Each = plainly,
        broken: Container[Parts] = (),
    ) -> None:
        self.each = each
        self.broken = broken
        self.doc = doc
        self.sink = add
        self.theme_tokens = theme_tokens
        self.colour_places = colour_places

    def add(self, found: Issue, *, widget: str | None = None, step: str | None = None) -> None:
        self.sink(
            Issue(
                found.severity, found.code, found.args, found.at, widget=widget, step=step, suggestion=found.suggestion
            )
        )

    def item(self, at: Parts, work: Callable[[], None]) -> None:
        """An entry of a list: a part of the dashboard's own, or inside a widget's."""
        if len(at) == 2:
            self.each(at, work)
        else:
            work()

    def holders(self, entries: Json, at: Parts, key: str) -> dict[str, int]:
        """Which entry of a list has each id or name (`key`): of several, the first, but one of the dashboard's `broken`
        parts only when all are (S2524)."""
        out: dict[str, int] = {}

        def note(i: int, entry: Mapping[str, Json]) -> None:
            said = _str(entry.get(key))
            if said is not None and (
                said not in out or ((*at, out[said]) in self.broken and (*at, i) not in self.broken)
            ):
                out[said] = i

        for i, entry in _dicts(entries):
            self.item((*at, i), partial(note, i, entry))
        return out

    # -- parameters ----------------------------------------------------------------------------------------------------

    def param_names(self, params: Json, at: Parts, widget: str | None) -> frozenset[str]:
        held = self.holders(params, at, "name")
        for i, param in _dicts(params):
            name = _str(param.get("name"))
            if name is not None and held.get(name) != i:
                self.add(issue(Code.DUPLICATE_ID, (*at, i, "name"), id=name), widget=widget)
        return frozenset(held)

    def check_params(
        self, params: Json, at: Parts, scope: _Scope, widget: str | None, dashboard_params: frozenset[str] | None
    ) -> None:
        for i, param in _dicts(params):
            self.item((*at, i), partial(self.check_param, param, (*at, i), scope, widget, dashboard_params))

    def check_param(
        self,
        param: Mapping[str, Json],
        at: Parts,
        scope: _Scope,
        widget: str | None,
        dashboard_params: frozenset[str] | None,
    ) -> None:
        for key in ("minParam", "maxParam"):
            name = _str(param.get(key))
            if name is not None and not scope.has_param(name):
                self.add(issue(Code.UNKNOWN_REF, (*at, key), name=name, what="parameter"), widget=widget)
        show = _obj(param.get("showWhen"))
        if show is not None:
            name = _str(show.get("param"))
            if name is not None and not scope.has_param(name):
                path = (*at, "showWhen", "param")
                self.add(issue(Code.UNKNOWN_REF, path, name=name, what="parameter"), widget=widget)
        name = _str(param.get("name"))
        inherits = dashboard_params is not None and param.get("inherits") is True
        if inherits and name is not None and name not in (dashboard_params or ()):
            self.add(issue(Code.UNKNOWN_REF, (*at, "inherits"), name=name, what="dashboard parameter"), widget=widget)
        self.no_tokens(param.get("label"), (*at, "label"), widget)
        for j, option in _dicts(param.get("options")):
            self.no_tokens(option.get("label"), (*at, "options", j, "label"), widget)

    def check_period(self, period: Json, at: Parts, scope: _Scope, widget: str | None) -> bool:
        named = _obj(period)
        if named is None:
            return False
        for key, value in named.items():
            name = _str(value)
            if name is not None and not scope.has_param(name):
                self.add(issue(Code.UNKNOWN_REF, (*at, key), name=name, what="parameter"), widget=widget)
        return True

    # -- steps ---------------------------------------------------------------------------------------------------------

    def step_ids(self, steps: Json, at: Parts, widget: str | None) -> list[tuple[int, str]]:
        held = self.holders(steps, at, "id")
        ids: list[tuple[int, str]] = []
        for i, step in _dicts(steps):
            sid = _str(step.get("id"))
            if sid is None:
                continue
            if held.get(sid) != i:
                self.add(issue(Code.DUPLICATE_ID, (*at, i, "id"), id=sid), widget=widget, step=sid)
            ids.append((i, sid))
        return ids

    def check_steps(self, steps: Json, at: Parts, scope: _Scope, widget: str | None) -> None:
        held = self.holders(steps, at, "id")
        graph: dict[str, list[str]] = {}
        where: dict[str, int] = {}

        def check(i: int, step: Mapping[str, Json]) -> None:
            sid = _str(step.get("id"))
            reads = self.check_step(step, (*at, i), scope, widget)
            if sid is not None and held.get(sid) == i:
                graph[sid] = reads
                where[sid] = i

        for i, step in _dicts(steps):
            self.item((*at, i), partial(check, i, step))
        ring = _cycle(graph)
        if ring is not None:
            first = min(ring, key=lambda s: where[s])
            shown = [*ring[:MAX_CYCLE_NAMES], ring[0]] if len(ring) <= MAX_CYCLE_NAMES else ring[:MAX_CYCLE_NAMES]
            names = " → ".join(shown) + ("" if len(ring) <= MAX_CYCLE_NAMES else f" → … ({len(ring)} steps)")
            self.add(issue(Code.CYCLE, (*at, where[first], "inputs"), steps=names), widget=widget, step=first)

    def check_step(self, step: Mapping[str, Json], at: Parts, scope: _Scope, widget: str | None) -> list[str]:
        """One step's own references; the steps in scope that it reads."""
        sid = _str(step.get("id"))
        reads: list[str] = []
        for j, name in _strs(step.get("inputs")):
            if scope.has_step(name):
                reads.append(name)
            else:
                found = issue(Code.UNKNOWN_REF, (*at, "inputs", j), name=name, what="step")
                self.add(found, widget=widget, step=sid)
        for key in ("sql", "bql"):
            text = _str(step.get(key))
            if step.get("kind") == key and text is not None and "{{" in text:
                rule = "SQL and BQL take :name for a parameter, never a {{…}} token"
                self.add(issue(Code.BAD_VALUE, (*at, key), rule=rule), widget=widget, step=sid)
        for key in ("args", "ledger"):
            for sub, text, _ in texts(step.get(key)):
                self.tokens(text, _place((*at, key), sub), scope, widget, sid, allowed=frozenset(), args=True)
        return reads

    # -- tokens --------------------------------------------------------------------------------------------------------

    def no_tokens(self, value: Json, at: Parts, widget: str | None) -> None:
        text = _str(value)
        if text is not None and TOKEN.search(text):
            rule = "this text is shown as written and holds no {{…}} token"
            self.add(issue(Code.BAD_VALUE, at, rule=rule), widget=widget)

    def tokens(
        self,
        text: str,
        where: Callable[[], Parts],
        scope: _Scope,
        widget: str | None,
        step: str | None,
        *,
        allowed: frozenset[str],
        args: bool = False,
    ) -> None:
        """The issues of `text`'s tokens: each distinct one once, its place (`where`) built once, when the first is
        found (V3-F1); over `MAX_TOKENS`, one `TOO_MANY` issue and no token judged."""
        if "{{" not in text:
            return
        count = sum(1 for _ in TOKEN.finditer(text))
        if count > MAX_TOKENS:
            found = issue(Code.TOO_MANY, where(), count=count, limit=MAX_TOKENS, what="{{…}} tokens")
            self.add(found, widget=widget, step=step)
            return
        at: Parts | None = None
        seen: set[str | tuple[str]] = set()  # by the recipe's own name, never its cut echo (V3-F3)
        for match in TOKEN.finditer(text):
            rule = _token_rule(inner(match.group()), scope, allowed, args=args)
            if rule is None or rule in seen:
                continue
            seen.add(rule)
            at = where() if at is None else at
            if isinstance(rule, tuple):
                self.add(issue(Code.UNKNOWN_REF, at, name=rule[0], what="parameter"), widget=widget, step=step)
            else:
                self.add(issue(Code.BAD_VALUE, at, rule=rule), widget=widget, step=step)

    # -- a visualization -----------------------------------------------------------------------------------------------

    def viz(self, value: Json, at: Parts, scope: _Scope, widget: str | None) -> None:
        """A visualization's texts by where they stand, and its `select` links (the module's docstring)."""
        viz = _obj(value)
        if viz is None:
            return
        for key, item in viz.items():
            where: Parts = (*at, key)
            if key == "type":
                continue  # an enum
            if key == "options":
                self.options(item, where, widget)
            elif key in LINK_KEYS:
                self.link(item, where, scope, widget)
            elif key == "seriesClickLinks":
                for name, one in (_obj(item) or {}).items():
                    menu = _obj(one)
                    if menu is not None and "links" in menu:
                        self.menu(menu.get("links"), (*where, name, "links"), scope, widget, None)
                    else:
                        self.link(one, (*where, name), scope, widget)
            elif key in MENU_KEYS:
                self.menu(item, where, scope, widget, ROW_TOKENS if key == "readoutLinks" else None)
            elif key == "columns":
                for i, column in _dicts(item):
                    for ckey, cvalue in column.items():
                        if ckey == "link":
                            self.link(cvalue, (*where, i, ckey), scope, widget)
                        else:
                            self.plain(cvalue, (*where, i, ckey), widget)
            elif key in COLOUR_KEYS:
                self.colour(item, where, widget)
            elif key == "colors":
                for name, colour in (_obj(item) or {}).items():
                    self.colour(colour, (*where, name), widget)
            elif key == "emptyText" and (text := _str(item)) is not None:
                self.tokens(text, _place(where, ()), scope, widget, None, allowed=frozenset())
            elif key == "noteTexts":
                for name, note in (_obj(item) or {}).items():
                    if (text := _str(note)) is not None:
                        self.tokens(text, _place((*where, name), ()), scope, widget, None, allowed=ROW_TOKENS)
            else:
                self.plain(item, where, widget)

    def link(self, value: Json, at: Parts, scope: _Scope, widget: str | None) -> None:
        link = _obj(value)
        if link is None:
            return
        for key, item in link.items():
            values = _obj(item)
            if key in ("query", "select") and values is not None:
                for name, one in values.items():
                    if key == "select" and not scope.has_param(name):
                        path = (*at, key, name)
                        self.add(issue(Code.UNKNOWN_REF, path, name=name, what="parameter"), widget=widget)
                    if (text := _str(one)) is not None:
                        self.tokens(text, _place((*at, key, name), ()), scope, widget, None, allowed=LINK_TOKENS)
                    else:
                        self.plain(one, (*at, key, name), widget)
            else:
                self.plain(item, (*at, key), widget)

    def menu(self, value: Json, at: Parts, scope: _Scope, widget: str | None, label: frozenset[str] | None) -> None:
        """A menu's links, and its labels' tokens: `label` the tokens a label may hold beside the params and period
        ones, or None for a label shown as written (a kpi's or a series' menu, S2502 V6)."""
        for i, entry in _dicts(value):
            for key, item in entry.items():
                if key == "link":
                    self.link(item, (*at, i, key), scope, widget)
                elif key == "label" and label is not None and (text := _str(item)) is not None:
                    self.tokens(text, _place((*at, i, key), ()), scope, widget, None, allowed=label)
                else:
                    self.plain(item, (*at, i, key), widget)

    def plain(self, value: Json, at: Parts, widget: str | None) -> None:
        """Every text in `value` holds no token (a field's name, a label shown as written)."""
        for sub, text, _ in texts(value):
            if "{{" in text and TOKEN.search(text):
                rule = "this text is shown as written and holds no {{…}} token"
                self.add(issue(Code.BAD_VALUE, (*at, *sub), rule=rule), widget=widget)

    def colour(self, value: Json, at: Parts, widget: str | None) -> None:
        """A colour's theme token, by name: its grammar (one whole token, or a colour) is stage 2's (S2503)."""
        text = _str(value)
        name = None if text is None else theme_name(text)
        if name is not None and name not in self.theme_tokens:
            found = issue(
                Code.UNKNOWN_NAME, at, suggestion=near_miss(name, self.theme_tokens), name=name, what="theme colour"
            )
            self.add(found, widget=widget)

    def options(self, value: Json, at: Parts, widget: str | None) -> None:
        """A chart's options: each theme token by name at a colour place the allow-list states (`colour_places`, a
        list index written `*`, a pair's slot its index); a token anywhere else is stage 2's one issue (S2503 V5); the
        first series' type is stage 4's."""
        for sub, text, _ in texts(_obj(value)):
            if "{{" in text and _colour_place(sub, self.colour_places):
                self.colour(text, (*at, *sub), widget)

    # -- the grid ------------------------------------------------------------------------------------------------------

    def grid(self, widgets: Json) -> None:
        layout = _obj(self.doc.get("layout"))
        columns = layout.get("columns") if layout is not None else None
        placed: list[tuple[int, str | None, Area]] = []

        def place(i: int, widget: Mapping[str, Json]) -> None:
            title = _str(widget.get("title"))
            if "area" not in widget:
                self.add(issue(Code.NOT_SHOWN, ("widgets", i)), widget=title)
                return
            text = _str(widget.get("area"))
            if text is None:
                return  # stage 2's
            area = parse_area(text)
            if isinstance(area, str):
                self.add(issue(Code.BAD_VALUE, ("widgets", i, "area"), rule=area), widget=title)
                return
            counted = isinstance(columns, int) and not isinstance(columns, bool)
            if counted and area.col != AUTO and area.col[1] > cast("int", columns) + 1:
                rule = f"the place must lie inside the grid's {columns} columns"
                self.add(issue(Code.BAD_VALUE, ("widgets", i, "area"), rule=rule), widget=title)
                return
            placed.append((i, title, area))

        for i, widget in _dicts(widgets):
            self.each(("widgets", i), partial(place, i, widget))
        self.overlaps(placed)

    def overlaps(self, placed: Sequence[tuple[int, str | None, Area]]) -> None:
        """One warning per widget whose place overlaps another's, naming the first such widget it meets (so at most
        one issue per widget, never one per pair; S2500 V1-F2). Every pair is compared: within the count limits, at
        most 200 widgets, so 19,900 pairs (S2500 fix round 3)."""
        named: dict[int, str] = {}
        for a, (i, title, area) in enumerate(placed):
            for j, other, area2 in placed[a + 1 :]:
                if _overlap(area, area2):
                    named.setdefault(i, other or "")
                    named.setdefault(j, title or "")
        self.name_overlaps(named, placed)

    def name_overlaps(self, named: Mapping[int, str], placed: Sequence[tuple[int, str | None, Area]]) -> None:
        for i, title, _ in placed:
            if i in named:
                self.add(issue(Code.AREA_OVERLAP, ("widgets", i, "area"), other=named[i]), widget=title)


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
    if (name := param_name(inner)) is not None:
        if not scope.has_param(name):
            return (name,)
        return "a format (after the colon) works only in a text that is shown" if args and ":" in inner else None
    if inner in _PERIOD_TOKENS:
        return None if scope.has_period else 'a "{{period.…}}" token needs a period ("period") here'
    if any(inner.startswith(a) and len(inner) > len(a) if a.endswith(".") else inner == a for a in allowed):
        return None  # a name ending in "." is a prefix, needing a field after it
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


def _place(start: Parts, inner: Sequence[str | int]) -> Callable[[], Parts]:
    """The place of a text `inner` (the walk's live place) below `start`, built only when asked, which `tokens` does
    at most once, before the walk moves on (V3-F1, V3-F2)."""
    return lambda: (*start, *inner)


def _colour_place(sub: Sequence[str | int], places: frozenset[tuple[str, ...]]) -> bool:
    """Whether `sub` is one of `places`: each list index as `*`, or the last one as its own index (a pair's slot, the
    only fixed position the options hold: a gauge band's colour, S2503 R2-F1)."""
    stars = tuple("*" if isinstance(p, int) else p for p in sub)
    if stars in places:
        return True
    return bool(sub) and isinstance(sub[-1], int) and (*stars[:-1], str(sub[-1])) in places


def references(
    doc: Mapping[str, Json],
    add: Add,
    *,
    theme_tokens: frozenset[str],
    colour_places: frozenset[tuple[str, ...]],
    each: Each = plainly,
    broken: Container[Parts] = (),
) -> None:
    """Stage 3's issues for a parsed version 3 document within the count limits, each given to `add` (the module's
    docstring); `theme_tokens` are the catalog's theme colour names, `colour_places` the places of a chart's options
    that hold a colour, as the allow-list states them (`app.recipes.format.options.COLOUR_PLACES`)."""
    check = _Checker(doc, add, theme_tokens, colour_places, each, broken)
    dash_params = check.param_names(doc.get("params"), ("params",), None)
    dash_period = check.check_period(doc.get("period"), ("period",), _Scope(frozenset(), dash_params, False), None)
    shared = check.step_ids(doc.get("steps"), ("steps",), None)
    shared_ids = frozenset(sid for _, sid in shared)
    dash_scope = _Scope(shared_ids, dash_params, dash_period)
    check.check_params(doc.get("params"), ("params",), dash_scope, None, None)
    check.check_steps(doc.get("steps"), ("steps",), dash_scope, None)
    check.no_tokens(doc.get("title"), ("title",), None)
    hint = _obj(doc.get("metadataHint"))
    if hint is not None:
        check.no_tokens(hint.get("text"), ("metadataHint", "text"), None)
    clashes = {
        sid: i for sid, i in check.holders(doc.get("steps"), ("steps",), "id").items() if ("steps", i) not in broken
    }
    widgets = doc.get("widgets")
    held = check.holders(widgets, ("widgets",), "id")

    def check_widget(i: int, widget: Mapping[str, Json]) -> None:
        title = _str(widget.get("title"))
        wid = _str(widget.get("id"))
        if wid is not None and held.get(wid) != i:
            check.add(issue(Code.DUPLICATE_ID, ("widgets", i, "id"), id=wid), widget=title)
        at: Parts = ("widgets", i)
        own_params = check.param_names(widget.get("params"), (*at, "params"), title)
        params = _Scope(frozenset(), own_params, False, dash_params=dash_params)
        has_period = check.check_period(widget.get("period"), (*at, "period"), params, title) or dash_period
        own = check.step_ids(widget.get("steps"), (*at, "steps"), title)
        for _, sid in own:
            if (i_shared := clashes.pop(sid, None)) is not None:  # said once, of the shared step
                check.add(issue(Code.OWN_STEP_WINS, ("steps", i_shared, "id"), id=sid), step=sid)
        scope = _Scope(frozenset(sid for _, sid in own), own_params, has_period, shared_ids, dash_params)
        check.check_params(widget.get("params"), (*at, "params"), scope, title, dash_params)
        check.check_steps(widget.get("steps"), (*at, "steps"), scope, title)
        output = _str(widget.get("output"))
        has_steps = isinstance(widget.get("steps"), list) and bool(widget.get("steps"))
        if output is not None and not scope.has_step(output):
            check.add(issue(Code.UNKNOWN_REF, (*at, "output"), name=output, what="step"), widget=title)
        elif output is None and not has_steps and "output" not in widget:
            check.add(issue(Code.MISSING_KEY, (*at, "output"), key="output"), widget=title)
        for key, allowed in (("title", frozenset[str]()), ("helpText", frozenset({"lines.negated"}))):
            if (text := _str(widget.get(key))) is not None:
                check.tokens(text, _place((*at, key), ()), scope, title, None, allowed=allowed)
        check.viz(widget.get("visualization"), (*at, "visualization"), scope, title)

    for i, widget in _dicts(widgets):
        each(("widgets", i), partial(check_widget, i, widget))
    check.grid(widgets)
