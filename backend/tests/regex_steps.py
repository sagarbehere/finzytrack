"""How many steps a regular expression takes on a text, counted instead of timed (S1533, EP-33).

`re` runs inside C and tells nothing of its work, and a pattern that backtracks is the commonest way a reader turns
quadratic. So the pattern, as `re` itself parses it, is run here by a small backtracking matcher of the same strategy
(leftmost start, first alternative, greedy or lazy as written, a run of one character class as one scan that gives back
one character at a time) that counts one step per instruction and per character scanned. **Every answer is compared with
`re`'s, groups included** (`WrongAnswer`), so the matcher cannot drift from the pattern it stands for.

What the count is not: `re`'s own number of instructions. `re` skips ahead to a literal first character faster, by a
constant factor per character, never by another power of the text's length.

It reads `re._parser`, private to CPython (the version is pinned, ADR-0004); an opcode it does not know raises."""

from __future__ import annotations

import importlib
import re
from collections.abc import Callable
from functools import lru_cache
from typing import Any

__all__ = ["WrongAnswer", "steps"]

_op: Any = importlib.import_module("re._constants")
_parser: Any = importlib.import_module("re._parser")

Test = Callable[[str], bool]
Spend = Callable[[int], None]
type Span = tuple[int, int]

_BATCH = 4096  # steps between two looks at the budget


class WrongAnswer(AssertionError):
    """The matcher here and `re` disagree (the pattern, the method, both answers): its count stands for another one."""


_CATEGORIES = {
    _op.CATEGORY_DIGIT: r"\d",
    _op.CATEGORY_NOT_DIGIT: r"\D",
    _op.CATEGORY_SPACE: r"\s",
    _op.CATEGORY_NOT_SPACE: r"\S",
    _op.CATEGORY_WORD: r"\w",
    _op.CATEGORY_NOT_WORD: r"\W",
}


class _Program:
    """A pattern as a list of instructions; `slots` holds the groups' starts and ends, then the loops' marks."""

    def __init__(self, pattern: re.Pattern[Any]) -> None:
        self.ascii = isinstance(pattern.pattern, bytes) or bool(pattern.flags & re.ASCII)
        self.groups = pattern.groups
        self.slots = 2 * pattern.groups
        self.code: list[tuple[Any, ...]] = []
        self._sequence(self.code, _parser.parse(pattern.pattern, pattern.flags & ~re.DEBUG), pattern.flags)
        self.code.append(("match",))

    def _one(self, node: tuple[Any, Any], flags: int) -> Test | None:
        """The test of a node that takes exactly one character, else None."""
        kind, arg = node
        test: Test
        if kind is _op.LITERAL:
            test = self._literal(arg, flags)
        elif kind is _op.NOT_LITERAL:
            inner = self._literal(arg, flags)
            test = lambda c: not inner(c)  # noqa: E731
        elif kind is _op.ANY:
            test = (lambda _c: True) if flags & re.DOTALL else (lambda c: c != "\n")
        elif kind is _op.IN:
            negate = arg[0][0] is _op.NEGATE
            tests = [self._item(item, flags) for item in arg[negate:]]
            test = lambda c: any(t(c) for t in tests) is not negate  # noqa: E731
        else:
            return None
        return lru_cache(maxsize=None)(test)

    def _item(self, item: tuple[Any, Any], flags: int) -> Test:
        kind, arg = item
        if kind is _op.LITERAL:
            return self._literal(arg, flags)
        if kind is _op.RANGE:
            low, high = arg
            return self._folded(lambda c: low <= ord(c) <= high, flags)
        if kind is _op.CATEGORY:
            known = re.compile(_CATEGORIES[arg], re.ASCII if self.ascii else 0)
            return lambda c: known.match(c) is not None
        raise NotImplementedError(kind)

    def _literal(self, code: int, flags: int) -> Test:
        return self._folded(lambda c: ord(c) == code, flags)

    def _folded(self, test: Test, flags: int) -> Test:
        if not flags & re.IGNORECASE:
            return test
        ascii_only = self.ascii
        return lambda c: (
            test(c)
            or ((c.isascii() or not ascii_only) and any(len(o) == 1 and test(o) for o in (c.lower(), c.upper())))
        )

    def _sequence(self, code: list[tuple[Any, ...]], nodes: Any, flags: int) -> None:
        for node in nodes:
            self._node(code, node, flags)

    def _node(self, code: list[tuple[Any, ...]], node: tuple[Any, Any], flags: int) -> None:
        kind, arg = node
        part: list[tuple[Any, ...]]
        if (one := self._one(node, flags)) is not None:
            code.append(("one", one))
        elif kind is _op.SUBPATTERN:
            group, add, remove, inner = arg
            if group is not None:
                code.append(("save", 2 * (group - 1)))
            self._sequence(code, inner, (flags | add) & ~remove)
            if group is not None:
                code.append(("save", 2 * (group - 1) + 1))
        elif kind is _op.BRANCH:
            ends: list[int] = []
            for i, choice in enumerate(arg[1]):
                last = i == len(arg[1]) - 1
                fork = len(code)
                if not last:
                    code.append(())
                self._sequence(code, choice, flags)
                if not last:
                    ends.append(len(code))
                    code.append(())
                    code[fork] = ("fork", fork + 1, len(code))
            for end in ends:
                code[end] = ("jump", len(code))
        elif kind in (_op.MAX_REPEAT, _op.MIN_REPEAT):
            self._repeat(code, arg, flags, lazy=kind is _op.MIN_REPEAT)
        elif kind in (_op.POSSESSIVE_REPEAT, _op.ATOMIC_GROUP):
            part = []
            if kind is _op.ATOMIC_GROUP:
                self._sequence(part, arg, flags)
            else:
                self._repeat(part, arg, flags, lazy=False)
            code.append(("atomic", [*part, ("match",)]))
        elif kind is _op.AT:
            code.append(("at", arg, bool(flags & re.MULTILINE)))
        elif kind is _op.GROUPREF:
            code.append(("ref", 2 * (arg - 1)))
        elif kind in (_op.ASSERT, _op.ASSERT_NOT):
            direction, inner = arg
            low, high = inner.getwidth()
            if direction < 0 and low != high:
                raise NotImplementedError("a look behind of several widths")
            part = []
            self._sequence(part, inner, flags)
            part.append(("match",))
            code.append(("look", part, low if direction < 0 else 0, kind is _op.ASSERT))
        else:
            raise NotImplementedError(kind, "the matcher lacks it: add a case here, and its step to `_Matcher.run`")

    def _repeat(self, code: list[tuple[Any, ...]], arg: Any, flags: int, *, lazy: bool) -> None:
        low, high, inner = arg
        endless = high is _op.MAXREPEAT
        if len(inner) == 1 and not lazy and (one := self._one(inner[0], flags)) is not None:
            code.append(("run", one, low, None if endless else high))
            return
        for _ in range(low):
            self._sequence(code, inner, flags)
        if endless:
            mark, self.slots = self.slots, self.slots + 1
            fork = len(code)
            code += [(), ("save", mark)]
            self._sequence(code, inner, flags)
            code += [("moved", mark, len(code) + 2), ("jump", fork)]
            code[fork] = self._fork(fork + 1, len(code), lazy)
            return
        forks: list[int] = []
        for _ in range(high - low):
            forks.append(len(code))
            code.append(())
            self._sequence(code, inner, flags)
        for fork in forks:
            code[fork] = self._fork(fork + 1, len(code), lazy)

    @staticmethod
    def _fork(body: int, after: int, lazy: bool) -> tuple[Any, ...]:
        return ("fork", after, body) if lazy else ("fork", body, after)


_program = lru_cache(maxsize=None)(_Program)


def _at(kind: Any, multiline: bool, text: str, pos: int, end: int) -> bool:
    if kind is _op.AT_BEGINNING:
        return pos == 0 or (multiline and text[pos - 1] == "\n")
    if kind is _op.AT_BEGINNING_STRING:
        return pos == 0
    if kind is _op.AT_END_STRING:
        return pos == end
    if kind is _op.AT_END:
        return pos == end or (pos == end - 1 and text[pos] == "\n") or (multiline and text[pos] == "\n")
    raise NotImplementedError(kind)


class _Matcher:
    """Runs a program from one place, telling `spend` the steps as they are taken, so a caller's budget stops it."""

    def __init__(self, spend: Spend) -> None:
        self.spend = spend
        self.taken: int = 0

    def settle(self) -> None:
        self.spend(self.taken)
        self.taken = 0

    def run(
        self,
        code: list[tuple[Any, ...]],
        text: str,
        at: int,
        end: int,
        slots: tuple[int, ...],
        accept: Callable[[int], bool],
    ) -> tuple[int, tuple[int, ...]] | None:
        # what to go back to: a place in the code, the text, its slots, and the lowest place a run may be given back to
        waiting: list[tuple[int, int, tuple[int, ...], int]] = []
        pc: int = 0
        pos: int = at
        taken: int = 0
        found: tuple[int, tuple[int, ...]] | None
        while True:
            taken += 1
            if taken >= _BATCH:
                self.taken += taken
                taken = 0
                self.settle()
            step: tuple[Any, ...] = code[pc]
            pc += 1
            kind = step[0]
            if kind == "one":
                if pos < end and step[1](text[pos]):
                    pos += 1
                    continue
            elif kind == "run":
                _, test, low, high = step
                stop = end if high is None else min(end, pos + high)
                start = pos
                while pos < stop and test(text[pos]):
                    pos += 1
                taken += pos - start
                if pos - start >= low:
                    if pos - start > low:
                        waiting.append((pc, pos - 1, slots, start + low))
                    continue
            elif kind == "fork":
                waiting.append((step[2], pos, slots, pos))
                pc = step[1]
                continue
            elif kind == "jump":
                pc = step[1]
                continue
            elif kind == "save":
                n: int = step[1]
                slots = (*slots[:n], pos, *slots[n + 1 :])
                continue
            elif kind == "moved":
                if slots[step[1]] == pos:  # a turn that took nothing ends the loop
                    pc = step[2]
                continue
            elif kind == "at":
                if _at(step[1], step[2], text, pos, end):
                    continue
            elif kind == "ref":
                group: int = step[1]
                first, last = slots[group], slots[group + 1]
                taken += max(0, last - first)
                if first >= 0 and last >= 0 and text.startswith(text[first:last], pos) and pos + last - first <= end:
                    pos += last - first
                    continue
            elif kind == "atomic":  # matched on its own: nothing in it is gone back to
                if (found := self.run(step[1], text, pos, end, slots, lambda _p: True)) is not None:
                    pos, slots = found
                    continue
            elif kind == "look":
                _, part, back, wanted = step
                found = None if pos < back else self.run(part, text, pos - back, end, slots, lambda _p: True)
                if (found is not None) is wanted:
                    slots = found[1] if found is not None else slots
                    continue
            elif accept(pos):  # "match"
                self.taken += taken
                return pos, slots
            if not waiting:
                self.taken += taken
                return None
            pc, pos, slots, lowest = waiting.pop()
            if pos > lowest:
                waiting.append((pc, pos - 1, slots, lowest))


def _spans(found: re.Match[Any] | None) -> list[Span] | None:
    return None if found is None else [found.span(i) for i in range(found.re.groups + 1)]


def steps(pattern: re.Pattern[Any], method: str, text: Any, pos: int, endpos: int, spend: Spend) -> None:
    """Tells `spend` the steps `pattern.<method>` takes on `text` from `pos` to `endpos`: `match`, `fullmatch`,
    `search`, or one that goes over every match (`finditer`, `findall`, `sub`, `subn`, `split`), counted to the end."""
    program = _program(pattern)
    chars = text if isinstance(text, str) else bytes(text).decode("latin-1")
    end = max(0, min(endpos, len(chars)))
    pos = max(0, min(pos, len(chars)))
    matcher = _Matcher(spend)

    def seek(first: int, last: int, *, whole: bool = False, moving: bool = False) -> list[Span] | None:
        for start in range(first, last + 1):
            got = matcher.run(
                program.code,
                chars,
                start,
                end,
                (-1,) * program.slots,
                lambda p, s=start: (not whole or p == end) and not (moving and s == first and p == s),
            )
            if got is not None:
                stop, slots = got
                groups = [(slots[2 * i], slots[2 * i + 1]) for i in range(program.groups)]
                return [(start, stop), *((a, b) if a >= 0 and b >= 0 else (-1, -1) for a, b in groups)]
        return None

    def same(ours: list[Span] | None, real: re.Match[Any] | None) -> None:
        if ours != _spans(real):
            raise WrongAnswer(pattern.pattern, method, ours, _spans(real))

    if method == "match":
        same(seek(pos, min(pos, end)), pattern.match(text, pos, endpos))
    elif method == "fullmatch":
        same(seek(pos, min(pos, end), whole=True), pattern.fullmatch(text, pos, endpos))
    elif method == "search":
        same(seek(pos, end), pattern.search(text, pos, endpos))
    elif method in ("finditer", "findall", "sub", "subn", "split"):
        moving = False
        for real in [*pattern.finditer(text, pos, endpos), None]:
            ours = seek(pos, end, moving=moving)
            same(ours, real)
            if ours is not None:
                pos, moving = ours[0][1], ours[0][0] == ours[0][1]
    else:
        raise NotImplementedError(method)
    matcher.settle()
