"""INV-09's scan of a recipe's texts: data is never markup (B-core B.6, B.3 stage 6; S2503, BC5).

Every text a recipe holds, each string value and each object key, is read once (`app.recipes.core.walk.texts`), but the
`sql` and `bql` text of a step, which is code, never shown, and where `<` is a comparison: only at a step's own place,
`steps/<j>/sql` or `widgets/<i>/steps/<j>/sql` (and `bql`), under the key the step's `kind` names, never the same
words deeper in an open map. Each text gets
at most one issue of each code, at its place (a key's place is its object's place and the key):

- **`MARKUP`**, B.6's three rules as written, nothing more: `<` followed by an ASCII letter, `/` or `!`; a character
  reference, `&#` and digits and `;`, `&#x` and hex digits and `;`, or `&name;` where `name;` is one of the HTML
  standard's named references (`html.entities.html5`), so "R&D; travel" and "AT&T" pass (**[TR-T30]**); and
  `javascript:` in any ASCII letter case.
- **`URL_IN_OPTION`**: `image://`, wherever it stands (**[TR-T29]**), and `url(` in a chart's `options`, each in any
  ASCII letter case. A URL in a title or a help text is plain text and passes (**[TR-T30]**): no recipe makes the app
  fetch anything, and the option fields that could (an `image` key, rich text, `graphic` images) are not in the
  allow-list at all (`app.recipes.format.options`).

**The scan is the spec's rule, not a browser** (the owner's lesson, 2026-12-27/28: "Whenever we try to do something
clever or make a guess about the data, edge cases come back to bite us"): it does not model how a browser or ECharts
would read a text (no `<?`, no reference without its `;`, no `java\tscript:`). The defence is the renderer, which
builds text nodes and never hands a template to ECharts' HTML tooltip (B.6, B-boards); this scan refuses early, with
a place, what B.6 names.

Bounded as the walk is: the recipe's size, depth and count limits hold before any stage runs
(`app.recipes.usecases.check`); each text is matched by a few linear patterns.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from functools import partial
from html.entities import html5
from typing import Final, cast

from app.recipes.core.issues import Code, Each, Issue, issue, plainly
from app.recipes.core.walk import texts

__all__ = ["scan"]

type Part = str | int

_TAG: Final = re.compile(r"<[A-Za-z/!]")
_NUMERIC: Final = re.compile(r"&#(?:[0-9]+|[xX][0-9a-fA-F]+);")
_NAMED: Final = re.compile(r"&([A-Za-z][A-Za-z0-9]*);")
_SCRIPT: Final = re.compile(r"javascript:", re.IGNORECASE | re.ASCII)
_IMAGE: Final = re.compile(r"image://", re.IGNORECASE | re.ASCII)
_URL: Final = re.compile(r"url\(", re.IGNORECASE | re.ASCII)
_LISTS: Final = ("params", "steps", "widgets")
_SHOWN: Final = 24
"""The most characters of the text an issue repeats from where the markup starts."""


def _markup(text: str) -> int | None:
    """Where the first markup B.6 names starts in `text`, or None."""
    starts = [m.start() for m in (_TAG.search(text), _NUMERIC.search(text), _SCRIPT.search(text)) if m is not None]
    if "&" in text:
        starts.extend(m.start() for m in _NAMED.finditer(text) if m.group(1) + ";" in html5)
    return min(starts, default=None)


def _url(text: str, in_options: bool) -> int | None:
    starts = [m.start() for m in (_IMAGE.search(text), _URL.search(text) if in_options else None) if m is not None]
    return min(starts, default=None)


def _code(doc: object, place: Sequence[Part]) -> bool:
    """Whether the text at `place` is a step's own SQL or BQL: exactly `steps/<j>/sql` (or `bql`), a shared step's, or
    `widgets/<i>/steps/<j>/sql`, a widget step's, `i` and `j` list indexes, and only under the key the step's `kind`
    names (S2503 R2-F3: a `sql` key on a `ledger` step is text). The same words deeper (in a `ledger` spec, an `fn`
    step's or a generator's arguments, a note text) are text like any other (S2503 V2)."""
    match place:
        case ["steps", int(j), "sql" | "bql" as key]:
            return _kind(_at(doc, "steps", j)) == key
        case ["widgets", int(i), "steps", int(j), "sql" | "bql" as key]:
            return _kind(_at(_at(doc, "widgets", i), "steps", j)) == key
        case _:
            return False


def _at(node: object, key: str, index: int) -> object:
    """`node[key][index]`, or None where the value does not hold it."""
    held = cast("dict[str, object]", node).get(key) if isinstance(node, dict) else None
    items = cast("list[object]", held) if isinstance(held, list) else []
    return items[index] if 0 <= index < len(items) else None


def _kind(step: object) -> object:
    return cast("dict[str, object]", step).get("kind") if isinstance(step, dict) else None


def _in_options(place: Sequence[Part]) -> bool:
    """Whether `place` is inside a chart's `options` (`widgets/<i>/visualization/options/…`)."""
    return len(place) >= 4 and place[0] == "widgets" and place[2] == "visualization" and place[3] == "options"


def scan(doc: object, add: Callable[[Issue], None], each: Each = plainly) -> None:
    """INV-09's issues of `doc` (any parsed JSON value), each given to `add` as found (the module's docstring): first
    the dashboard's own, then each of its parts'."""
    if not isinstance(doc, dict):
        _scan(doc, doc, (), add)
        return
    whole = cast("dict[str, object]", doc)
    frame = dict(whole)
    lists: list[tuple[str, list[object]]] = []
    for key in _LISTS:
        held = frame.get(key)
        if isinstance(held, list):
            lists.append((key, cast("list[object]", held)))
            frame[key] = None
    _scan(frame, whole, (), add)
    for key, parts in lists:
        for i, part in enumerate(parts):
            each((key, i), partial(_scan, part, whole, (key, i), add))


def _scan(value: object, doc: object, at: Sequence[Part], add: Callable[[Issue], None]) -> None:
    """The issues of `value`, which stands at `at` in `doc`."""
    for place, text, is_key in texts(value, keys=True, start=at):
        if not is_key and _code(doc, place):
            continue
        markup = _markup(text)
        url = _url(text, _in_options(place))
        if markup is None and url is None:
            continue
        at = (*place, text) if is_key else tuple(place)
        if markup is not None:
            add(issue(Code.MARKUP, at, found=text[markup : markup + _SHOWN]))
        if url is not None:
            add(issue(Code.URL_IN_OPTION, at, found=text[url : url + _SHOWN]))
