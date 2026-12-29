"""The checker's stages 1-4 and 6's INV-09 part over a recipe's text or parsed value (B-core B.3; S2500, S2502, S2503).

1. **Parse and version**: JSON syntax (`JSON_SYNTAX` with line and column); `schemaVersion` 1 refused
   (`FORMAT_TOO_OLD`), 2 not read yet (`FORMAT_NOT_YET_READ`, interim until the upgrader, BC3a; BL-2500), 3 read, a
   newer one refused as a whole (`FormatNewer`, the operation's `FORMAT_NEWER`).
2. **Shape**: the version 3 models (`app.recipes.format.v3`): unknown keys (with M15's near-miss suggestion, an error
   in a version 3 document, F18), missing keys and wrong values, each at its JSON Pointer.
3. **References** (`app.recipes.core.references`), on the parsed value whatever stage 2 found, so a shape error in one
   widget never hides a reference error in another.
4. **Catalog** (`app.recipes.usecases.stage4`, S2502): the functions, generators, sources and link pages a recipe names,
   and their arguments, from the catalog (`app.recipes.catalog.registry`), also whatever stage 2 found.
6. **Safety**: its INV-09 part (`app.recipes.core.scan`, S2503, BC5): markup in any text (`MARKUP`), and `image://`
   anywhere or `url(` in a chart's options (`URL_IN_OPTION`); its SQL part (`app.recipes.usecases.stage6`, S2504,
   BC5b): each `sql` step's SQL prepared, never run, on the build's schema-only database under the QueryRunner's
   confinement, in a child process bounded in time and memory (`SQL_REFUSED`, `SQL_ERROR`; SQL that reads another
   step, or costs more to check than a check may use, is left to the run, `SQL_UNCHECKED`), and each `bql` step held
   to the BQL allowlist (`BQL_REFUSED`); both also whatever stage 2 found. Stage 5 runs only in the run.

The issues come errors first, then warnings, then notes, each level in the document's order; an issue's `line` and
`column` are given when the caller sent text. The answer's `document` is the version 3 document when stage 2 passed.
Nothing here reads a workspace, a mirror or a clock (F19: `dashboards.validate` opens no mirror; F1: stage 6 prepares
SQL on an in-memory database built from the build's own DDL). Each call is bounded:
the text (or the value written as compact JSON) is at most `MAX_RECIPE_BYTES` (`RecipeTooLarge`), a value nested
deeper than `MAX_DEPTH` stops at stage 1, before any stage walks it, and a document over one of the format's count
limits (`app.recipes.core.limits`) stops there too, before the shape check, with one issue per place over its limit
(S2500 fix round 3; the owner, 2026-12-26, "Count limits (Rec.)").

**No more issues kept than can be listed** (S2500 fix round 3, RT2-H2): stage 2 reads the document a part at a time (the
dashboard, each parameter, each shared step, each widget, each of its parameters and steps, and in a chart its options,
each series, each level of a series, each `dataZoom` and each `graphic`, `app.recipes.format.apart`, S2503 R2-1), so
pydantic's errors for one part are all that is held at once; each issue, as it is found, goes to `_Listing`, which
counts it and keeps only the first `MAX_ISSUES` in the list's order. Repeated issues are one: a union's branches failing
at one place (stage 2), a token repeated in one text (stage 3, by the recipe's own words, never their cut echo, V3-F3).
An issue's place is kept as the recipe's own parts (`Issue.at`), so the order and the line are found from the uncut key
(V3-F5).
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Annotated, Any, Final, cast

from pydantic import BaseModel, Field

from app.mirror.prepare_apart import SqlChildren
from app.mirror.schema_only import Passed, Prepared
from app.recipes.catalog.registry import catalog
from app.recipes.core.dashboard_links import Target, dashboard_links
from app.recipes.core.issues import SEVERITIES, Code, Issue, Parts, cut, issue
from app.recipes.core.limits import over_limits
from app.recipes.core.locate import Places, places
from app.recipes.core.plan import param_deps
from app.recipes.core.references import references
from app.recipes.core.scan import scan
from app.recipes.core.walk import texts
from app.recipes.format import v3
from app.recipes.format.options import COLOUR_PLACES
from app.recipes.format.theme import Theme, theme_advice
from app.recipes.usecases.shape import Reader, lower
from app.recipes.usecases.stage4 import stage4
from app.recipes.usecases.stage6 import READS_STEP, stage6

__all__ = [
    "MAX_DEPTH",
    "MAX_ISSUES",
    "MAX_ISSUE_BYTES",
    "MAX_RECIPE_BYTES",
    "Checked",
    "FormatNewer",
    "RecipeTooLarge",
    "check_text",
    "check_theme",
    "check_value",
    "issue_size",
    "named",
]

MAX_RECIPE_BYTES: Final = 512 * 1024
"""The largest recipe read: 0.3.0's largest shipped dashboard (the widget gallery) is 44.7 KB (S2500's journal)."""
MAX_DEPTH: Final = 64
"""The deepest nesting read: a dashboard's deepest key in 0.3.0's seeds is under 10 levels down."""
CURRENT: Final = 3
MAX_ISSUES: Final = 1000
"""The most issues an answer lists, the first in the list's order (errors first); `Checked.total` counts them all (the
owner's rule for long lists, "Cap now, page later", 2026-12-26; S2500 V1-F2)."""
_SURROGATE: Final = re.compile("[\ud800-\udfff]")


class RecipeTooLarge(Exception):
    """The recipe is over `MAX_RECIPE_BYTES` (the operation's `RECIPE_TOO_LARGE`)."""


class FormatNewer(Exception):
    """The recipe says a format newer than this Finzytrack reads (the operation's `FORMAT_NEWER`)."""

    def __init__(self, version: int) -> None:
        super().__init__(version)
        self.version = version


@dataclass(frozen=True, slots=True)
class Checked:
    """Stages 1-3's answer: the issues in order, and the version 3 document when it has the right shape."""

    issues: tuple[Issue, ...]
    document: dict[str, Any] | None
    total: int = 0
    """How many issues the recipe has; `issues` lists at most `MAX_ISSUES` of them."""
    counts: tuple[int, int, int] = (0, 0, 0)
    """How many of them are errors, warnings and notes (S2505: `dashboards.list`'s `issue_counts`)."""
    settled: bool = True
    """False when an issue depends on the machine's load (a SQL statement left unchecked for its time or memory, or a
    check stopped before it; S2505): such a check is never cached (`app.recipes.usecases.store`)."""
    param_deps: Mapping[str, tuple[str, ...] | None] | None = None
    """The dashboard's parameters each card reads, by the card's id (`app.recipes.core.plan`, S2513), None for a card
    nobody can say it of; None as a whole without a `document`."""
    gate: Mapping[Parts, Prepared] = field(default_factory=dict[Parts, Prepared])
    """What the SQL gate said of each `sql` step's statement, by the step's place (S2514): the run executes only a
    `Passed`, and a changed parameter of a stored dashboard checks nothing again."""

    @property
    def errors(self) -> tuple[Issue, ...] | None:
        """Every error of the recipe, or None when the issues list fewer than it has."""
        listed = tuple(one for one in self.issues if one.severity == "error")
        return listed if len(listed) == self.counts[0] else None


def check_text(text: str, children: SqlChildren | None = None, links: Mapping[str, Target] | None = None) -> Checked:
    """Checks a recipe's text (the editor's): issues carry their line and column in it. `children` are the user
    container's SQL-check children (stage 6; a place of its own when None); `links`, the workspace's dashboards, judge
    each link to a dashboard (`app.recipes.core.dashboard_links`, S2505; not judged when None)."""
    if len(text.encode("utf-8", "surrogatepass")) > MAX_RECIPE_BYTES:
        raise RecipeTooLarge
    value = _parse(text)
    return value if isinstance(value, Checked) else _check(value, text, children, links)


def check_theme(text: str) -> Checked:
    """Checks a colour theme's text (B-core B.9; S2513, BC18; the caller bounds its size) as a recipe's is: its JSON,
    its depth and its characters, its closed model (`app.recipes.format.theme`), INV-09's scan, then the advice on its
    colours. Its `document` is the theme when nothing in it is an error."""
    value = _parse(text)
    if isinstance(value, Checked):
        return value
    listing = _Listing(value)
    if _depth(value) > MAX_DEPTH:
        listing.add(issue(Code.BAD_VALUE, (), rule="a theme is nested at most 64 levels deep"))
    elif (bad := _surrogate_at(value)) is not None:
        listing.add(issue(Code.BAD_VALUE, bad, rule=SURROGATE_RULE))
    elif not isinstance(value, dict):
        listing.add(issue(Code.BAD_VALUE, (), rule="a theme is a JSON object"))
    else:
        theme = cast("dict[str, Any]", value)
        Reader(listing.add).read(Theme, theme, ())
        scan(theme, listing.add)
        theme_advice(theme, listing.add)
        return _done(listing, theme, text, theme if listing.counts[0] == 0 else None)
    return _done(listing, None, text, None)


def _parse(text: str) -> object:
    """Stage 1's JSON half: the text's value, or the finished `Checked` of a text that has none."""
    if (bad := _SURROGATE.search(text)) is not None:
        line, column = _line_column(text, bad.start())
        found = issue(Code.BAD_VALUE, (), rule=SURROGATE_RULE)
        return Checked((_placed(found, line=line, column=column),), None, 1, (1, 0, 0))
    try:
        # A recipe's JSON numbers are settings (grid, bounds, chart options), never money, which travels as Money text
        # (ADR-0038); the document comes back with them as the caller wrote them (S2500's journal).
        value = json.loads(text, parse_constant=_no_constant, parse_float=_finite, parse_int=_whole)
    except json.JSONDecodeError as e:
        found = issue(Code.JSON_SYNTAX, (), line=e.lineno, column=e.colno, reason=lower(e.msg))
        return Checked((_placed(found, line=e.lineno, column=e.colno),), None, 1, (1, 0, 0))
    except NotFinite:
        line, column = _line_column(text, _too_large_at(text))
        found = issue(Code.JSON_SYNTAX, (), line=line, column=column, reason=TOO_LARGE)
        return Checked((_placed(found, line=line, column=column),), None, 1, (1, 0, 0))
    except (RecursionError, ValueError):
        found = issue(Code.JSON_SYNTAX, (), line=1, column=1, reason="it is nested too deeply or holds NaN or Infinity")
        return Checked((_placed(found, line=1, column=1),), None, 1, (1, 0, 0))
    return value


def check_value(
    value: object, children: SqlChildren | None = None, links: Mapping[str, Target] | None = None
) -> Checked:
    """Checks a parsed recipe (an AI's object): issues carry their JSON Pointer, no line. A number the caller's JSON
    reader gave as a `Decimal` (the MCP server reads fractions so, RT-M1) is read as the text form reads it."""
    if _depth(value) > MAX_DEPTH:
        return Checked((issue(Code.BAD_VALUE, (), rule=DEPTH_RULE),), None, 1, (1, 0, 0))
    try:
        value = _plain(value)
        text = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    except NotFinite:
        return Checked((issue(Code.JSON_SYNTAX, (), line=1, column=1, reason=TOO_LARGE),), None, 1, (1, 0, 0))
    except (RecursionError, ValueError):
        found = issue(Code.JSON_SYNTAX, (), line=1, column=1, reason="it is nested too deeply or holds NaN or Infinity")
        return Checked((found,), None, 1, (1, 0, 0))
    if len(text.encode("utf-8", "surrogatepass")) > MAX_RECIPE_BYTES:
        raise RecipeTooLarge
    return _check(value, None, children, links)


def _plain(value: object) -> object:
    """`value` with every `Decimal` as the float the text form reads (its depth is bounded before)."""
    if isinstance(value, Decimal):
        return _finite(str(value))
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in cast("dict[str, object]", value).items()}
    if isinstance(value, list):
        return [_plain(v) for v in cast("list[object]", value)]
    return value


SURROGATE_RULE: Final = "it holds a character that is not valid Unicode (a lone surrogate)"
TOO_LARGE: Final = "it holds a number too large to read"
DEPTH_RULE: Final = "a dashboard is nested at most 64 levels deep"  # MAX_DEPTH (test_parse.py holds them equal)
MAX_WHOLE_DIGITS: Final = 4300
"""Python's own limit on reading a whole number's digits; a longer one is a number too large (S2500 RT-L3)."""
MAX_ISSUE_BYTES: Final = 256 * 1024
"""The most bytes of the answer's `issues` list, as the HTTP answer writes it (JSON, UTF-8, each text escaped: a control
character is six bytes; S2500 fix round 3, RT2-M1, V3-F4): with `MAX_ISSUES` and every echoed text cut (`issues.cut`),
the issues of any answer stay within 256 KiB over HTTP and about three times that over MCP (S2500 fix round 2, RT-H2;
B.3's "Bounded answers"). That is a fixed bound, not a multiple of the recipe's size: a small recipe of many issues may
be answered with about 40 times its own bytes over HTTP (S2500 red team run 3, RT3-L1)."""
_NUMBER_OR_TEXT: Final = re.compile(r'"(?:[^"\\]|\\.)*"|-?[0-9][0-9.eE+-]*')
"""A JSON text or number token: texts are passed over whole, so a number is never looked for inside one."""


class NotFinite(ValueError):
    """A JSON number too large for a float (`1e400`): refused, never read as infinity (S2500 V1-F6)."""


def _whole(text: str) -> int:
    if len(text.lstrip("-")) > MAX_WHOLE_DIGITS:
        raise NotFinite(text[:20])
    return int(text)


def _finite(text: str) -> float:
    number = float(text)  # not money: a recipe's settings (S2500's journal)
    if not math.isfinite(number):
        raise NotFinite(text)
    return number


def _no_constant(name: str) -> object:
    msg = f"{name} is not a JSON number"
    raise ValueError(msg)


def _line_column(text: str, at: int) -> tuple[int, int]:
    return text.count("\n", 0, at) + 1, at - (text.rfind("\n", 0, at) + 1) + 1


def _too_large_at(text: str) -> int:
    """Where the first number too large to read starts in `text` (which `json.loads` read up to it; RT2-L3)."""
    for token in _NUMBER_OR_TEXT.finditer(text):
        number = token.group()
        if number[0] == '"':
            continue
        try:
            if any(c in number for c in ".eE"):
                _finite(number)
            else:
                _whole(number)
        except ValueError:  # NotFinite among them
            return token.start()
    return 0


def _check(
    value: object, text: str | None, children: SqlChildren | None, links: Mapping[str, Target] | None = None
) -> Checked:
    """Stages 1-3 over a parsed value; `text`, when the caller sent text, places the listed issues in it. The depth is
    judged before anything walks the value (RT-H1), the count limits before the shape (fix round 3)."""
    listing = _Listing(value)
    if _depth(value) > MAX_DEPTH:
        listing.add(issue(Code.BAD_VALUE, (), rule=DEPTH_RULE))
        return _done(listing, None, text, None)
    bad = _surrogate_at(value)
    if bad is not None:  # no widget title: it may be the text at fault
        listing.add(issue(Code.BAD_VALUE, bad, rule=SURROGATE_RULE))
        return _done(listing, None, text, None)
    first = _version(value)
    if first is not None:
        listing.add(first)
        return _done(listing, value, text, None)
    doc = cast("dict[str, Any]", value)
    over = over_limits(doc)
    if over:
        for one in over:
            listing.add(one)
        return _done(listing, doc, text, None)
    shaped = _shape(doc, listing.add)
    cat = catalog()
    theme_tokens = frozenset(e.name for e in cat.section("theme_tokens"))
    references(doc, listing.add, theme_tokens=theme_tokens, colour_places=COLOUR_PLACES)
    stage4(doc, listing.add, cat)
    if links is not None:
        dashboard_links(doc, listing.add, links)
    scan(doc, listing.add)
    gate = stage6(doc, listing.add, children)
    if not shaped:
        return _done(listing, doc, text, None)
    asked = {at: judged.params if isinstance(judged, Passed) else None for at, judged in gate.items()}
    return replace(_done(listing, doc, text, doc, param_deps(doc, asked)), gate=gate)


class _Listing:
    """The issues found, counted, and the first `MAX_ISSUES` of them in the list's order (errors first, then warnings,
    then notes, each in the document's order, then as found) kept; the rest are counted, never kept (RT2-H2)."""

    def __init__(self, doc: object) -> None:
        self.order = _Order(doc)
        self.kept: list[tuple[tuple[int, tuple[int, ...], int], Issue]] = []
        self.total = 0
        self.counts = [0, 0, 0]
        self.settled = True

    def add(self, one: Issue) -> None:
        self.total += 1
        self.counts[SEVERITIES.index(one.severity)] += 1
        if one.code == Code.SQL_UNCHECKED and one.args.get("why") != READS_STEP:
            self.settled = False
        self.kept.append(((SEVERITIES.index(one.severity), self.order.of(one.at), self.total), one))
        if len(self.kept) >= 2 * MAX_ISSUES:
            self._trim()

    def _trim(self) -> None:
        self.kept.sort(key=lambda entry: entry[0])
        del self.kept[MAX_ISSUES:]

    def first(self) -> list[Issue]:
        self._trim()
        return [one for _, one in self.kept]


def _done(
    listing: _Listing,
    doc: object,
    text: str | None,
    document: dict[str, Any] | None,
    deps: Mapping[str, tuple[str, ...] | None] | None = None,
) -> Checked:
    """The answer: the first issues within `MAX_ISSUES` and `MAX_ISSUE_BYTES`, each with its widget and step named
    (cut), and, for text, its line and column, found in one pass for the listed ones only (RT-H1)."""
    listed = [named(one, doc) for one in listing.first()]
    if text is not None:
        where = places(text, (one.at for one in listed))
        listed = [_placed_in(one, where) for one in listed]
    size = 2  # the list's brackets
    for n, one in enumerate(listed):
        size += issue_size(one) + (1 if n else 0)
        if size > MAX_ISSUE_BYTES:
            listed = listed[:n]
            break
    errors, warnings, notes = listing.counts
    return Checked(tuple(listed), document, listing.total, (errors, warnings, notes), listing.settled, deps)


def issue_size(one: Issue) -> int:
    """The bytes `one` takes in the HTTP answer: its fields in the operation's order, written as JSON (UTF-8)."""
    wire = {
        "severity": one.severity,
        "code": one.code.value,
        "template": one.template,
        "args": dict(one.args),
        "path": one.path,
        "widget": one.widget,
        "step": one.step,
        "line": one.line,
        "column": one.column,
        "suggestion": one.suggestion,
    }
    return len(json.dumps(wire, ensure_ascii=False, separators=(",", ":")).encode())


class _Order:
    """An issue's rank in the document's order, read from the parsed value (an object's keys keep the text's order):
    each part of its place as its index among its siblings; a part the value does not hold sorts after them."""

    def __init__(self, doc: object) -> None:
        self.doc = doc
        self.indexes: dict[int, dict[str, int]] = {}

    def of(self, at: Parts) -> tuple[int, ...]:
        rank: list[int] = []
        node: object = self.doc
        for part in at:
            if isinstance(node, dict) and isinstance(part, str):
                obj = cast("dict[str, object]", node)
                index = self.indexes.get(id(obj))
                if index is None:  # built once per object: never once per issue (S2500 fix round 2)
                    index = self.indexes[id(obj)] = {k: i for i, k in enumerate(obj)}
                if part not in index:
                    rank.append(len(index))
                    break
                rank.append(index[part])
                node = obj[part]
            elif isinstance(node, list) and isinstance(part, int) and 0 <= part < len(cast("list[object]", node)):
                rank.append(part)
                node = cast("list[object]", node)[part]
            else:
                rank.append(1 << 30)
                break
        return tuple(rank)


def _version(value: object) -> Issue | None:
    """Stage 1's version rule: an issue that stops the check, None to go on, or `FormatNewer`."""
    if not isinstance(value, dict):
        return issue(Code.BAD_VALUE, (), rule="a dashboard is a JSON object")
    doc = cast("dict[str, object]", value)
    if "schemaVersion" not in doc:
        return issue(Code.MISSING_KEY, ("schemaVersion",), key="schemaVersion")
    version = doc["schemaVersion"]
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        return issue(Code.BAD_VALUE, ("schemaVersion",), rule="the format is a whole number: 3 for this version")
    if version == 1:
        return issue(Code.FORMAT_TOO_OLD, ("schemaVersion",))
    if version == 2:
        return issue(Code.FORMAT_NOT_YET_READ, ("schemaVersion",))  # BL-2500: the upgrader (BC3a) replaces this
    if version > CURRENT:
        raise FormatNewer(version)
    return None


def _surrogate_at(value: object) -> Parts | None:
    """The place of the first text (a key or a value) holding a lone surrogate, which no answer can carry: for a key,
    the object holding it, so the place itself never holds one (S2500 V1-F5); one live place for the walk (V3-F2)."""
    for place, text, _ in texts(value, keys=True):
        if _SURROGATE.search(text):
            return tuple(place)
    return None


def _depth(value: object) -> int:
    deepest = 0
    stack: list[tuple[object, int]] = [(value, 1)]
    while stack:
        node, depth = stack.pop()
        deepest = max(deepest, depth)
        if depth > MAX_DEPTH:
            break
        if isinstance(node, dict):
            stack.extend((child, depth + 1) for child in cast("dict[str, object]", node).values())
        elif isinstance(node, list):
            stack.extend((child, depth + 1) for child in cast("list[object]", node))
    return deepest


# -- stage 2 -----------------------------------------------------------------------------------------------------------


class _DashboardPart(v3.Dashboard, frozen=True):
    """The dashboard without its parameters', shared steps' and widgets' insides, each read on its own (`_shape`)."""

    params: list[Any] | None = None
    steps: list[Any] | None = None
    widgets: Annotated[list[Any], Field(min_length=1)]


class _WidgetPart(v3.Widget, frozen=True):
    """A widget without its parameters' and steps' insides."""

    params: list[Any] | None = None
    steps: list[Any] | None = None


class _OneStep(BaseModel, extra="forbid", strict=True, frozen=True):
    """One step of either list, read through the models' union."""

    step: v3.Step


def _shape(doc: dict[str, Any], add: Callable[[Issue], None]) -> bool:
    """Stage 2, a part at a time (the module's docstring): whether the document has the right shape."""
    reader = Reader(add)
    reader.read(_DashboardPart, doc, ())
    for i, item in _items(doc.get("params")):
        reader.read(v3.Param, item, ("params", i))
    for i, item in _items(doc.get("steps")):
        reader.read(_OneStep, item, ("steps", i), field="step")
    for i, widget in _items(doc.get("widgets")):
        reader.read(_WidgetPart, widget, ("widgets", i))
        if isinstance(widget, dict):
            inner = cast("dict[str, object]", widget)
            for j, item in _items(inner.get("params")):
                reader.read(v3.WidgetParam, item, ("widgets", i, "params", j))
            for j, item in _items(inner.get("steps")):
                reader.read(_OneStep, item, ("widgets", i, "steps", j), field="step")
    return reader.shaped


def _items(value: object) -> list[tuple[int, object]]:
    return list(enumerate(cast("list[object]", value))) if isinstance(value, list) else []


def _placed(found: Issue, *, line: int | None, column: int | None) -> Issue:
    return Issue(
        found.severity,
        found.code,
        found.args,
        found.at,
        widget=found.widget,
        step=found.step,
        line=line,
        column=column,
        suggestion=found.suggestion,
    )


def named(found: Issue, doc: object) -> Issue:
    """The issue with its widget's title and its step's id from its place, when stage 3 did not name them; every
    echoed text cut (`issues.cut`, RT-H2)."""
    widget, step = found.widget, found.step
    parts = list(found.at)
    if widget is None and len(parts) >= 2 and parts[0] == "widgets" and isinstance(parts[1], int):
        title = _get(doc, ["widgets", parts[1], "title"])
        widget = title if isinstance(title, str) else None
    steps_at = 2 if parts[:1] == ["steps"] else 4 if parts[2:3] == ["steps"] else None
    if step is None and steps_at is not None and len(parts) >= steps_at:
        sid = _get(doc, [*parts[:steps_at], "id"])
        step = sid if isinstance(sid, str) else None
    return Issue(
        found.severity,
        found.code,
        found.args,
        found.at,
        widget=None if widget is None else cut(widget),
        step=None if step is None else cut(step),
        line=found.line,
        column=found.column,
        suggestion=found.suggestion,
    )


def _placed_in(found: Issue, where: Places) -> Issue:
    """The issue with its line and column in the text (an unknown key's at the key); a syntax error keeps its own."""
    if found.line is not None:
        return found
    place = where.at(found.at, key=found.code == Code.UNKNOWN_KEY)
    return _placed(found, line=place[0] if place else None, column=place[1] if place else None)


def _get(doc: object, parts: Sequence[str | int]) -> object:
    node = doc
    for part in parts:
        if isinstance(node, dict) and isinstance(part, str):
            node = cast("dict[str, object]", node).get(part)
        elif isinstance(node, list) and isinstance(part, int) and 0 <= part < len(cast("list[object]", node)):
            node = cast("list[object]", node)[part]
        else:
            return None
    return node
