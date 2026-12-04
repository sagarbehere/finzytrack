"""A planned file's change as unified-diff hunks, from protocol v3's splices (S0236; `design/specs/shared-layer.md` §2.4
item 3: "`diff` is per-file hunks derived from the splices").

A splice says that characters `start` to `end` of the file's old text held `old`, and that the new text holds `new` from
character `at` (`app.platform.engine.PreviewSplice`, code points of the decoded texts). The engine sends the new text
and the splices, never the old text, so `old_text` puts the old text back together from them, and checks that the
splices hold together (in order, not overlapping, each `old` where its `start` says): a set that does not is a bug of
ours and raises `ValueError` (fail closed, INV-22: no diff is shown that is not the plan's).

`hunks` then writes each changed region as `diff -u` writes it, with lines counted as Beancount, Fava's splices and
`diff` count them: **a line ends at `\\n` only** (a form feed, a vertical tab, U+0085, U+2028, U+2029 or a lone CR is
text inside a line, never a line end; S0236 round 1, F1/DS-1). Each change shows the lines it touches, `CONTEXT`
unchanged lines around them, regions whose context meets merged into one hunk, and `\\ No newline at end of file` after
a last line with no `\\n`. The tests hold it to `difflib.unified_diff` over the texts split at `\\n` only. A client
reads a hunk's lines by splitting it at `\\n` only, for the same reason. It works on the touched lines only, so a 15 MB
file with one insert costs one pass to count lines, never a line-by-line comparison.
**Exact for line-aligned splices only** (S0236 round 2, verifier R2-1): a splice with one side empty at a line start and
the other side not whole lines (`x` inserted before `a`) gives a wrong hunk; `txn.add` makes only line-aligned splices,
and BL-0401 (changes, removals, undo) handles partial-line splices or refuses them.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from app.platform.engine import PreviewSplice

__all__ = ["CONTEXT", "hunks", "old_text"]

CONTEXT: Final = 3
"""The unchanged lines shown before and after each change (`diff -u`'s default)."""
NO_NEWLINE: Final = "\\ No newline at end of file\n"


def old_text(new: str, splices: Sequence[PreviewSplice]) -> str:
    """The file's text before the change (the module's docstring); `ValueError` when the splices do not hold
    together over `new`."""
    parts: list[str] = []
    old_at = new_at = 0
    for s in splices:
        if not (new_at <= s.at <= s.at + len(s.new) <= len(new)) or new[s.at : s.at + len(s.new)] != s.new:
            msg = "a splice's new text is not where it says"
            raise ValueError(msg)
        same = new[new_at : s.at]
        if s.start != old_at + len(same) or s.end != s.start + len(s.old):
            msg = "a splice's old text is not where it says"
            raise ValueError(msg)
        parts += [same, s.old]
        old_at, new_at = s.end, s.at + len(s.new)
    parts.append(new[new_at:])
    return "".join(parts)


@dataclass(frozen=True, slots=True)
class _Region:
    """The lines one change touches: `[old_from, old_to)` of the old text's lines, `[new_from, new_to)` of the new's."""

    old_from: int
    old_to: int
    new_from: int
    new_to: int


def _line_starts(text: str) -> list[int]:
    starts = [0]
    at = text.find("\n")
    while at != -1:
        starts.append(at + 1)
        at = text.find("\n", at + 1)
    return starts


def _line_of(starts: list[int], position: int) -> int:
    """The index of the line holding character `position` (bisect over the line starts)."""
    lo, hi = 0, len(starts)
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if starts[mid] <= position:
            lo = mid
        else:
            hi = mid
    return lo


def _span(starts: list[int], text: str, first: int, last: int) -> tuple[int, int]:
    """The lines `[from, to)` that characters `first` to `last` touch: the line of `first`, through the line of `last`
    unless `last` begins a line (a change that ends at a line end leaves the next line alone)."""
    begin = _line_of(starts, first)
    at_line_start = last == 0 or text[last - 1] == "\n"
    end = _line_of(starts, last) + (0 if at_line_start else 1)
    return begin, max(begin, end)


def _lines(text: str) -> list[str]:
    """The text's lines, each ended by `\\n` (the last one may have none): never `str.splitlines`, which also breaks at
    a form feed, a vertical tab, U+0085, U+2028, U+2029 and a lone CR (S0236 round 1, F1/DS-1)."""
    parts = text.split("\n")
    return [p + "\n" for p in parts[:-1]] + ([parts[-1]] if parts[-1] else [])


def _range(start: int, stop: int) -> str:
    """A hunk header's range, as `difflib` writes it: 1-based, the length left out when it is 1, and for an empty
    range the line before it."""
    length = stop - start
    if length == 1:
        return str(start + 1)
    return f"{start if length == 0 else start + 1},{length}"


def _line(mark: str, line: str) -> str:
    return mark + line if line.endswith("\n") else mark + line + "\n" + NO_NEWLINE


def hunks(new: str, splices: Sequence[PreviewSplice]) -> list[str]:
    """The change as unified-diff hunks (the module's docstring), each one string: its `@@ -a,b +c,d @@` header line
    and its lines. `ValueError` when the splices do not hold together over `new`."""
    old = old_text(new, splices)
    old_starts, new_starts = _line_starts(old), _line_starts(new)
    old_lines, new_lines = _lines(old), _lines(new)
    groups: list[list[_Region]] = []  # the regions of each hunk: those whose contexts meet share one
    for s in splices:
        if s.old == s.new:
            continue
        old_from, old_to = _span(old_starts, old, s.start, s.end)
        new_from, new_to = _span(new_starts, new, s.at, s.at + len(s.new))
        region = _Region(old_from, old_to, new_from, new_to)
        if groups and old_from - groups[-1][-1].old_to <= 2 * CONTEXT:
            groups[-1].append(region)
        else:
            groups.append([region])
    out: list[str] = []
    for group in groups:
        first, last = group[0], group[-1]
        before = min(CONTEXT, first.old_from)
        after = min(CONTEXT, len(old_lines) - last.old_to)
        o0, o1 = first.old_from - before, last.old_to + after
        n0, n1 = first.new_from - before, last.new_to + after
        body = [_line(" ", x) for x in old_lines[o0 : first.old_from]]
        for k, r in enumerate(group):
            body += _changed(old_lines[r.old_from : r.old_to], new_lines[r.new_from : r.new_to])
            upto = group[k + 1].old_from if k + 1 < len(group) else o1
            body += [_line(" ", x) for x in old_lines[r.old_to : upto]]
        out.append(f"@@ -{_range(o0, o1)} +{_range(n0, n1)} @@\n" + "".join(body))
    return out


def _changed(old: list[str], new: list[str]) -> list[str]:
    """A region's lines: the lines both sides share at its start and end as context, the rest removed then added
    (`difflib` shows a merged region's unchanged middle lines as context the same way)."""
    head = 0
    while head < min(len(old), len(new)) and old[head] == new[head]:
        head += 1
    tail = 0
    while tail < min(len(old), len(new)) - head and old[-1 - tail] == new[-1 - tail]:
        tail += 1
    lines = [_line(" ", x) for x in old[:head]]
    lines += [_line("-", x) for x in old[head : len(old) - tail]]
    lines += [_line("+", x) for x in new[head : len(new) - tail]]
    lines += [_line(" ", x) for x in old[len(old) - tail :]]
    return lines
