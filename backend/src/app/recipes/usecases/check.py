"""The checker's stages 1-3 over a recipe's text or parsed value (B-core B.3; S2500).

1. **Parse and version**: JSON syntax (`JSON_SYNTAX` with line and column); `schemaVersion` 1 refused
   (`FORMAT_TOO_OLD`), 2 not read yet (`FORMAT_NOT_YET_READ`, interim until the upgrader, BC3a; BL-2500), 3 read, a
   newer one refused as a whole (`FormatNewer`, the operation's `FORMAT_NEWER`).
2. **Shape**: the version 3 models (`app.recipes.format.v3`): unknown keys (with M15's near-miss suggestion, an error
   in a version 3 document, F18), missing keys and wrong values, each at its JSON Pointer.
3. **References** (`app.recipes.core.references`), on the parsed value whatever stage 2 found, so a shape error in one
   widget never hides a reference error in another.

The issues come errors first, then warnings, then notes, each level in the document's order; an issue's `line` and
`column` are given when the caller sent text. The answer's `document` is the version 3 document when stage 2 passed.
Nothing here reads a workspace, a mirror or a clock (F19: `dashboards.validate` opens no mirror). Each call is bounded:
the text (or the value written as compact JSON) is at most `MAX_RECIPE_BYTES` (`RecipeTooLarge`), and a value nested
deeper than `MAX_DEPTH` stops at stage 1, before any stage walks it.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final, cast

from pydantic import BaseModel, ValidationError
from pydantic_core import ErrorDetails

from app.recipes.core.issues import SEVERITIES, Code, Issue, cut, issue, pointer
from app.recipes.core.locate import Places, parts_of, places
from app.recipes.core.nearmiss import near_miss
from app.recipes.core.references import references
from app.recipes.format import v3

__all__ = [
    "MAX_DEPTH",
    "MAX_ISSUES",
    "MAX_RECIPE_BYTES",
    "Checked",
    "FormatNewer",
    "RecipeTooLarge",
    "check_text",
    "check_value",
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


def check_text(text: str) -> Checked:
    """Checks a recipe's text (the editor's): issues carry their line and column in it."""
    if len(text.encode("utf-8", "surrogatepass")) > MAX_RECIPE_BYTES:
        raise RecipeTooLarge
    if (bad := _SURROGATE.search(text)) is not None:
        line = text.count("\n", 0, bad.start()) + 1
        column = bad.start() - (text.rfind("\n", 0, bad.start()) + 1) + 1
        found = issue(Code.BAD_VALUE, "", rule=SURROGATE_RULE)
        return Checked((_placed(found, line=line, column=column),), None, 1)
    try:
        # A recipe's JSON numbers are settings (grid, bounds, chart options), never money, which travels as Money text
        # (ADR-0038); the document comes back with them as the caller wrote them (S2500's journal).
        value = json.loads(text, parse_constant=_no_constant, parse_float=_finite, parse_int=_whole)
    except json.JSONDecodeError as e:
        found = issue(Code.JSON_SYNTAX, "", line=e.lineno, column=e.colno, reason=_lower(e.msg))
        return Checked((_placed(found, line=e.lineno, column=e.colno),), None, 1)
    except NotFinite:
        found = issue(Code.JSON_SYNTAX, "", line=1, column=1, reason=TOO_LARGE)
        return Checked((_placed(found, line=1, column=1),), None, 1)
    except (RecursionError, ValueError):
        found = issue(Code.JSON_SYNTAX, "", line=1, column=1, reason="it is nested too deeply or holds NaN or Infinity")
        return Checked((_placed(found, line=1, column=1),), None, 1)
    return _check(value, text)


def check_value(value: object) -> Checked:
    """Checks a parsed recipe (an AI's object): issues carry their JSON Pointer, no line. A number the caller's JSON
    reader gave as a `Decimal` (the MCP server reads fractions so, RT-M1) is read as the text form reads it."""
    if _depth(value) > MAX_DEPTH:
        return Checked((issue(Code.BAD_VALUE, "", rule=DEPTH_RULE),), None, 1)
    try:
        value = _plain(value)
        text = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    except NotFinite:
        return Checked((issue(Code.JSON_SYNTAX, "", line=1, column=1, reason=TOO_LARGE),), None, 1)
    except (RecursionError, ValueError):
        found = issue(Code.JSON_SYNTAX, "", line=1, column=1, reason="it is nested too deeply or holds NaN or Infinity")
        return Checked((found,), None, 1)
    if len(text.encode("utf-8", "surrogatepass")) > MAX_RECIPE_BYTES:
        raise RecipeTooLarge
    return _check(value, None)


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
"""The most bytes of issues an answer lists, counted as their texts' lengths: with `MAX_ISSUES` and every echoed text
cut (`issues.cut`), an answer stays within a small multiple of the recipe's size (S2500 fix round 2, RT-H2)."""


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


def _lower(text: str) -> str:
    return text[:1].lower() + text[1:]


def _check(value: object, text: str | None) -> Checked:
    """Stages 1-3 over a parsed value; `text`, when the caller sent text, places the listed issues in it. The depth is
    judged before anything walks the value (RT-H1)."""
    if _depth(value) > MAX_DEPTH:
        return _done([issue(Code.BAD_VALUE, "", rule=DEPTH_RULE)], None, text, None)
    bad = _surrogate_at(value)
    if bad is not None:  # no widget title: it may be the text at fault
        return _done([issue(Code.BAD_VALUE, pointer(*bad), rule=SURROGATE_RULE)], None, text, None)
    first = _version(value)
    if first is not None:
        return _done([first], value, text, None)
    doc = cast("dict[str, Any]", value)
    shape = _shape(doc)
    # one issue per place from stage 2 (a value no branch of a union takes fails each branch); repeated identical
    # issues of stage 3 (a token written a thousand times in one title) collapse to one (RT-H2)
    unique: dict[tuple[Code, str], Issue] = {}
    for one in shape:
        unique.setdefault((one.code, one.path), one)
    seen: set[tuple[Code, str, tuple[tuple[str, str | int], ...]]] = set()
    found = list(unique.values())
    for one in references(doc):
        key = (one.code, one.path, tuple(sorted(one.args.items())))
        if key not in seen:
            seen.add(key)
            found.append(one)
    order = _Order(doc)
    found.sort(key=lambda one: (SEVERITIES.index(one.severity), order.of(one.path)))
    return _done(found, doc, text, None if shape else doc)


def _done(found: list[Issue], doc: object, text: str | None, document: dict[str, Any] | None) -> Checked:
    """The answer: the first issues within `MAX_ISSUES` and `MAX_ISSUE_BYTES`, each with its widget and step named
    (cut), and, for text, its line and column, found in one pass for the listed ones only (RT-H1)."""
    listed: list[Issue] = []
    size = 0
    for one in found:
        named = _named(one, doc)
        size += _size(named)
        if len(listed) == MAX_ISSUES or (listed and size > MAX_ISSUE_BYTES):
            break
        listed.append(named)
    if text is not None:
        where = places(text, (one.path for one in listed))
        listed = [_placed_in(one, where) for one in listed]
    return Checked(tuple(listed), document, len(found))


def _size(one: Issue) -> int:
    texts = [one.path, one.widget or "", one.step or "", one.template, *map(str, one.args.values())]
    return 64 + sum(len(t) for t in texts)


class _Order:
    """An issue's rank in the document's order, read from the parsed value (an object's keys keep the text's order):
    each part of its place as its index among its siblings; a part the value does not hold sorts after them."""

    def __init__(self, doc: object) -> None:
        self.doc = doc
        self.indexes: dict[int, dict[str, int]] = {}

    def of(self, path: str) -> tuple[int, ...]:
        rank: list[int] = []
        node: object = self.doc
        for part in parts_of(path):
            if isinstance(node, dict):
                obj = cast("dict[str, object]", node)
                index = self.indexes.get(id(obj))
                if index is None:  # built once per object: never once per issue (S2500 fix round 2)
                    index = self.indexes[id(obj)] = {k: i for i, k in enumerate(obj)}
                if part not in index:
                    rank.append(len(index))
                    break
                rank.append(index[part])
                node = obj[part]
            elif isinstance(node, list) and _is_index(part) and int(part) < len(cast("list[object]", node)):
                rank.append(int(part))
                node = cast("list[object]", node)[int(part)]
            else:
                rank.append(1 << 30)
                break
        return tuple(rank)


def _version(value: object) -> Issue | None:
    """Stage 1's version rule: an issue that stops the check, None to go on, or `FormatNewer`."""
    if not isinstance(value, dict):
        return issue(Code.BAD_VALUE, "", rule="a dashboard is a JSON object")
    doc = cast("dict[str, object]", value)
    if "schemaVersion" not in doc:
        return issue(Code.MISSING_KEY, "/schemaVersion", key="schemaVersion")
    version = doc["schemaVersion"]
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        return issue(Code.BAD_VALUE, "/schemaVersion", rule="the format is a whole number: 3 for this version")
    if version == 1:
        return issue(Code.FORMAT_TOO_OLD, "/schemaVersion")
    if version == 2:
        return issue(Code.FORMAT_NOT_YET_READ, "/schemaVersion")  # BL-2500: the upgrader (BC3a) replaces this
    if version > CURRENT:
        raise FormatNewer(version)
    return None


def _surrogate_at(value: object) -> list[str | int] | None:
    """The place of the first text (a key or a value) holding a lone surrogate, which no answer can carry: for a key,
    the object holding it, so the place itself never holds one (S2500 V1-F5)."""
    stack: list[tuple[list[str | int], object]] = [([], value)]
    while stack:
        parts, node = stack.pop()
        if isinstance(node, str) and _SURROGATE.search(node):
            return parts
        if isinstance(node, dict):
            items = cast("dict[str, object]", node).items()
            if any(_SURROGATE.search(key) for key, _ in items):
                return parts
            stack.extend(([*parts, key], child) for key, child in items)
        elif isinstance(node, list):
            stack.extend(([*parts, i], child) for i, child in enumerate(cast("list[object]", node)))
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


def _model_of(shape: tuple[str, ...]) -> type[BaseModel] | None:
    """The model whose keys may stand at a parent's place (indexes as "#"); a generator object and a visualization
    take any key here (stage 4's), so they have none."""
    match shape:
        case ():
            return v3.Dashboard
        case ("layout",):
            return v3.Layout
        case ("origin",):
            return v3.Origin
        case ("metadataHint",):
            return v3.MetadataHint
        case ("period",) | ("widgets", "#", "period"):
            return v3.Period
        case ("params", "#"):
            return v3.Param
        case ("widgets", "#", "params", "#"):
            return v3.WidgetParam
        case ("params", "#", "showWhen") | ("widgets", "#", "params", "#", "showWhen"):
            return v3.ShowWhen
        case ("params", "#", "options", "#") | ("widgets", "#", "params", "#", "options", "#"):
            return v3.Option
        case ("widgets", "#"):
            return v3.Widget
        case _:
            return None


def _step_model(kind: object) -> type[BaseModel] | None:
    match kind:
        case "sql":
            return v3.SqlStep
        case "bql":
            return v3.BqlStep
        case "ledger":
            return v3.LedgerStep
        case "fn":
            return v3.FnStep
        case _:
            return None


def _shape(doc: dict[str, Any]) -> list[Issue]:
    try:
        v3.Dashboard.model_validate(doc)
    except ValidationError as e:
        return [_from_pydantic(error, doc) for error in e.errors(include_url=False, include_input=False)]
    return []


UNION_TAGS: Final = frozenset({"sql step", "bql step", "ledger step", "fn step", "gen", "value", "list"})
"""The branch labels of the models' unions (`app.recipes.format.v3`), as pydantic puts them in an error's place."""


def _union_at(previous: int | str, parts: Sequence[str | int]) -> bool:
    """Whether the place just walked holds a union's value: a step in a list of steps, or a parameter's `default` or
    `options`."""
    if isinstance(previous, int):
        return len(parts) >= 2 and parts[-2] == "steps"
    return previous in ("default", "options") and len(parts) >= 3 and parts[-3] == "params"


def _walk(loc: Sequence[int | str], doc: object, *, keep_last: bool) -> list[str | int]:
    """The data's own path for pydantic's `loc`: a part the data has is followed; a union's branch label is not. A
    label stands right after the place of the union's value (a list's index for a step, `default` or `options` for a
    parameter) and is dropped there even when the data has a key of that name (V2-L2: a step's key `"sql step"`)."""
    parts: list[str | int] = []
    node = doc
    for n, part in enumerate(loc):
        last = n == len(loc) - 1
        if n > 0 and part in UNION_TAGS and _union_at(loc[n - 1], parts):
            continue
        if isinstance(node, dict) and isinstance(part, str) and part in node:
            parts.append(part)
            node = cast("dict[str, object]", node)[part]
        elif isinstance(node, list) and isinstance(part, int) and 0 <= part < len(cast("list[object]", node)):
            parts.append(part)
            node = cast("list[object]", node)[part]
        elif last and keep_last:
            parts.append(part)
    return parts


def _model_at(parts: Sequence[str | int], doc: object) -> type[BaseModel] | None:
    shape = tuple("#" if isinstance(p, int) else p for p in parts)
    if shape in (("steps", "#"), ("widgets", "#", "steps", "#")):
        node = _at(parts, doc)
        return _step_model(cast("dict[str, object]", node).get("kind") if isinstance(node, dict) else None)
    return _model_of(shape)


def _at(parts: Sequence[str | int], doc: object) -> object:
    node = doc
    for part in parts:
        node = cast("Any", node)[part]
    return node


def _keys(model: type[BaseModel]) -> list[str]:
    return [field.alias or name for name, field in model.model_fields.items()]


def _from_pydantic(error: ErrorDetails, doc: dict[str, Any]) -> Issue:
    kind = error["type"]
    if kind == "extra_forbidden":
        parts = _walk(error["loc"], doc, keep_last=True)
        key = str(parts[-1])
        model = _model_at(parts[:-1], doc)
        suggestion = near_miss(key, _keys(model)) if model is not None else None
        return issue(Code.UNKNOWN_KEY, pointer(*parts), key=key, suggestion=suggestion)
    if kind == "missing":
        parts = _walk(error["loc"], doc, keep_last=True)
        return issue(Code.MISSING_KEY, pointer(*parts), key=str(parts[-1]))
    parts = _walk(error["loc"], doc, keep_last=False)
    if kind == "step_kind":
        step = _at(parts, doc)
        if isinstance(step, dict) and "kind" not in step:
            return issue(Code.MISSING_KEY, pointer(*parts, "kind"), key="kind")
        return issue(Code.BAD_VALUE, pointer(*parts, "kind"), rule=error["msg"])
    return issue(Code.BAD_VALUE, pointer(*parts), rule=_rule(error, parts))


def _plain_rule(kind: str) -> str | None:
    """Our words for a wrong type (pydantic's name the rule in its own terms)."""
    match kind:
        case "string_type":
            return "it should be text"
        case "int_type" | "int_from_float":
            return "it should be a whole number"
        case "float_type":
            return "it should be a number"
        case "bool_type":
            return "it should be true or false"
        case "list_type":
            return "it should be a list"
        case "dict_type" | "model_type" | "model_attributes_type":
            return "it should be an object"
        case _:
            return None


def _rule(error: ErrorDetails, parts: Sequence[str | int]) -> str:
    kind = error["type"]
    ctx = error.get("ctx") or {}
    last = parts[-1] if parts else ""
    if kind == "string_pattern_mismatch":
        if last in ("gap", "rowHeight"):
            return "a length is a number with px, rem or em, such as 1.5rem"
        return "an id uses only a-z, 0-9 and -, and starts and ends with a letter or a digit"
    if kind == "too_short":
        return "it needs at least one"
    if kind == "string_too_short":
        return "it cannot be empty"
    if kind in ("greater_than_equal",):
        return f"it should be at least {ctx.get('ge')}"
    if kind == "literal_error":
        return "it should be " + str(ctx.get("expected", "one of the allowed values"))
    if kind == "value_error":
        return str(error["msg"]).removeprefix("Value error, ")
    return _plain_rule(kind) or _lower(str(error["msg"]))


def _placed(found: Issue, *, line: int | None, column: int | None) -> Issue:
    return Issue(
        found.severity,
        found.code,
        found.args,
        found.path,
        widget=found.widget,
        step=found.step,
        line=line,
        column=column,
        suggestion=found.suggestion,
    )


def _named(found: Issue, doc: object) -> Issue:
    """The issue with its widget's title and its step's id from its place, when stage 3 did not name them; every
    echoed text cut (`issues.cut`, RT-H2)."""
    widget, step = found.widget, found.step
    parts = [_part(p) for p in parts_of(found.path)]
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
        found.path,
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
    place = where.at(found.path, key=found.code == Code.UNKNOWN_KEY)
    return _placed(found, line=place[0] if place else None, column=place[1] if place else None)


def _is_index(part: str) -> bool:
    """A list index: ASCII digits (`int("²")` fails, V1-F5), at most 9 of them (`int` refuses 4,300, V2-F1)."""
    return part.isascii() and part.isdigit() and len(part) <= 9


def _part(text: str) -> str | int:
    """A JSON Pointer's part, already unescaped: an index when it is one (`_is_index`), else a key."""
    return int(text) if _is_index(text) else text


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
