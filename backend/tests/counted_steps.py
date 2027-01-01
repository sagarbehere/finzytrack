"""What a reader's work costs, counted in steps instead of timed (S1533; the owner, 2027-01-01, EP-33: "any design that
generally relies on timing is bound to fail eventually"). The same input gives the same count on every machine.

**How.** `CountedCode(roots)` loads its own copies of the modules under `roots` (the product's own, and the library's in
Python that it uses) from their source files, compiled with each place that does work sent through a meter. The modules
the process has imported stay as they are, and a copy imports copies.
- **Every call, operator, comparison, subscript, store and deletion is one call** (`_Meter.op`): one step, and, when C
  runs it, the size of everything it is given and of what it makes. What it is given is sized (its length, and its
  texts' lengths for a list), or wrapped so that it counts as it is used (an iterator, a function in C), or refused.
- **`LESS` is the one list of exceptions**: what costs less than that, and by what.
- **A turn of a loop, and an item unpacked or spread**, is one step.
- **A regular expression** costs the steps of a backtracking match (`tests.regex_steps`), checked against `re`'s answer.
- **What is not known is refused** (`Uncounted`): Python outside the roots, an object of no known size, a kind of syntax
  the compiler here has no case for.

**The rule** (`Growth`): an input is read at n, 2n and 4n, and what 4n adds over 2n is 2 times what 2n adds over n when
the steps are linear in the input (whatever their fixed part), 4 times when they are quadratic. It must be under 2.1
(`BOUND`), which a quadratic part of about 2% of the steps passes, and at least 1.9 (`LEAST`), so an input past a cap of
the reader, where it stops reading, is refused rather than taken for linear. A count that passes its bound stops there.

**What it cannot see**: what the machine does under the code (memory given back and asked for again, caches, freeing a
deep tree); a hash table's collisions; arithmetic on very long numbers; Python that C runs by itself, such as a
property or an operator of a class outside the roots; texts deeper than one list; a cost that starts only past the
sizes read; a smaller quadratic part than the bound shows. `s += t` is a copy of both, though CPython often grows `s`
in place. **What runs without a bound**: those, and one call into C whose result is far larger than what it is given
(`"a" * 10**12`), whose size is charged once it is made. So a test that plants code has a limit of its own."""

# pyright: reportImplicitOverride=false, reportUnknownLambdaType=false, reportUnknownArgumentType=false
# (`visit_<Kind>` below are `ast.NodeTransformer`'s by name)
from __future__ import annotations

import ast
import builtins
import faulthandler
import importlib
import importlib.util
import io
import math
import operator
import re
import sys
from collections import Counter, deque
from collections.abc import Callable, Iterable, Iterator, Sequence
from copy import copy
from dataclasses import dataclass, fields, is_dataclass, replace
from datetime import date, time, timedelta, tzinfo
from decimal import Context, Decimal
from enum import Enum
from functools import partial
from heapq import heappop, heappush
from importlib.machinery import ModuleSpec
from pathlib import Path
from types import (
    BuiltinFunctionType,
    FunctionType,
    MethodDescriptorType,
    MethodType,
    MethodWrapperType,
    ModuleType,
    SimpleNamespace,
    WrapperDescriptorType,
)
from typing import Any, Literal, cast, override
from xml.etree.ElementTree import Element, TreeBuilder

from tests.regex_steps import steps as regex_steps

__all__ = ["BOUND", "LEAST", "SIZES", "CountedCode", "Growth", "TooManySteps", "Uncounted", "plain"]

SIZES = (1, 2, 4)
"""The inputs' sizes, in times the smallest."""
BOUND = 2.1
LEAST = 1.9
"""The rule's bounds (module docstring)."""
_MOST = 6_000_000
"""The smallest input's steps stop here, a few seconds: no shape read so takes half of it."""
_STEEP = 5
"""The middle input's steps stop at this many times the smallest one's: no linear reader takes over twice as many."""

_HANG = 300
"""Seconds after which a reading that hangs where nothing is counted ends its process and tells where it was. It detects
a hang alone: no verdict, budget or bound comes from it (EP-33), and the longest reading here takes a few seconds."""
_TEXT_GROWN = "a text grown by `+=`, charged as the copy CPython may make (keep a list and `join` it)"

type Place = tuple[str, int, str]
"""A module, a line of it, and the operation there."""


class TooManySteps(BaseException):
    """The budget is spent (a `BaseException`: a reader's own `except Exception` never catches it)."""


class Uncounted(BaseException):
    """Code whose work no rule here counts, and where it stands."""


@dataclass(frozen=True)
class Growth:
    """The steps of a reader at each of `SIZES`, fewer than three when one reached its budget; and each place's steps,
    up to the budget in the last."""

    steps: tuple[int, ...]
    places: tuple[Counter[Place], ...] = ()

    @property
    def verdict(self) -> Literal["linear", "steeper", "flatter"]:
        if len(self.steps) < len(SIZES):
            return "steeper"
        small, middle, large = self.steps
        if large - middle >= BOUND * (middle - small) > 0:
            return "steeper"
        return "linear" if middle > small and large - middle >= LEAST * (middle - small) else "flatter"

    @override
    def __repr__(self) -> str:
        """The places that grew most past twice, each with its steps at n, 2n and 4n."""
        last, before = [*reversed(self.places), Counter[Place](), Counter[Place]()][:2]
        top = sorted(last, key=lambda place: 2 * before[place] - last[place])[:6]
        said = [
            f"{m}:{line} {what}: {', '.join(f'{c[m, line, what]:,}' for c in self.places)}" for m, line, what in top
        ]
        stopped = "" if len(self.steps) == len(SIZES) else ", then stopped at its bound"
        return "\n  ".join([f"{self.verdict}: {self.steps} steps{stopped}; by place:", *said])


def plain(value: object) -> object:
    """`value` by its names and contents, so an answer of the copies' classes compares with the product's own."""
    if is_dataclass(value):
        return type(value).__qualname__, [(f.name, plain(getattr(value, f.name))) for f in fields(value)]
    if isinstance(value, list | tuple):
        return [plain(item) for item in cast("Sequence[object]", value)]
    return str(value) if isinstance(value, Enum) else value


# --- what things cost ------------------------------------------------------------------------------------------------

_TEXT = (str, bytes, bytearray, memoryview)
_IN_C = (BuiltinFunctionType, MethodWrapperType, MethodDescriptorType, WrapperDescriptorType, type, partial)
_NO_SIZE = (
    *(type(None), bool, int, float, Decimal, Context, date, time, timedelta, tzinfo, slice, BaseException, ModuleType),
    *(*_IN_C, FunctionType, MethodType, re.Pattern, re.Match, io.IOBase, TreeBuilder),
)
"""Kinds whose values hold nothing to walk: what a call makes of one is charged as made."""
_RE_METHODS = {
    **dict.fromkeys(("match", "fullmatch", "search", "finditer", "findall"), ("string", "pos", "endpos")),
    **{"sub": ("repl", "string", "count"), "subn": ("repl", "string", "count"), "split": ("string", "maxsplit")},
}


def _is(value: object, kinds: Any) -> bool:
    """`isinstance`, which leaves `value` untyped."""
    return isinstance(value, kinds)


def _size(value: Any) -> int:
    """The items a call may walk in `value`, and the characters of the texts in a list."""
    kind: Any = value.__class__
    if _is(value, (list, tuple)):
        return len(value) + sum(len(item) for item in value if _is(item, _TEXT))
    if hasattr(kind, "__len__"):
        return len(value)
    if (
        kind is object or _is(value, _NO_SIZE) or hasattr(kind, "__next__") or "__firstlineno__" in vars(kind)
    ):  # a class in Python
        return 0
    raise Uncounted(kind.__qualname__, "a kind of value of no known size: see `_size`")


def _deep(value: Any) -> int:
    parts = value.values() if _is(value, dict) else value if _is(value, (list, tuple)) else ()
    return _size(value) + sum(map(_deep, parts))


def _sought(name: str, text: Any, what: Any, start: int | None = None, stop: int | None = None) -> int:
    """`find` and its kind pass the characters between where they start and what they find."""
    low, high, _ = slice(start, stop).indices(len(text))
    at = -1 if name == "count" else text.rfind(what, low, high) if name[0] == "r" else text.find(what, low, high)
    return max(0, high - low) if at < 0 else (high - at if name[0] == "r" else at - low) + _size(what)


def _within(item: Any, container: Any) -> int | None:
    if _is(container, (dict, set, frozenset, type({}.keys()))):
        return 0
    return _sought("find", container, item) if _is(container, (str, bytes)) else None


def _tree(element: Element, path: str = "/") -> int | None:
    """A path, `iter` and `itertext` go through everything under the element, a name through its children."""
    return sum(1 for _ in element.iter()) if "/" in path else None


def _nothing(*_: Any) -> int:
    return 0


def _added(_owner: Any, *args: Any) -> int:
    return sum(map(_size, args))


_OPS: Any = SimpleNamespace(
    **{**vars(operator), "slice": slice, "format": format, "str": str, "repr": repr, "ascii": ascii},
    holds=lambda item, container: item in container,
    lacks=lambda item, container: item not in container,
    joined=lambda *texts: "".join(texts),
    looked=lambda value: value,  # what may walk all of `value`
    cut=lambda owner: owner,  # a container about to have a part put in or taken out
)
"""Python's operators as functions, with those that `operator` lacks."""
_AS_IF_IN_C = frozenset({re.compile, replace, _OPS.holds, _OPS.lacks, _OPS.joined, _OPS.looked, _OPS.cut})
"""Python outside the roots that is charged as a call into C is."""

_METHODS: Any = (
    (_nothing, (list, deque, Element), "append"),
    (_nothing, (deque,), "appendleft pop popleft"),
    (_nothing, (dict,), "get setdefault pop keys values items"),
    (_nothing, (set,), "add discard remove"),
    (_nothing, (Element,), "get set"),
    (_added, (list, deque, dict, set), "extend update"),
    (_added, (str, bytes), "startswith endswith"),
    *((partial(_sought, name), (str, bytes), name) for name in ("find", "rfind", "index", "rindex", "count")),
    (_tree, (Element,), "iter itertext find findall findtext"),
    (lambda owner, at=-1: 0 if at == -1 else _size(owner), (list,), "pop"),
)
LESS: dict[Any, Callable[..., int | None]] = {
    **{(kind, name): cost for cost, kinds, names in _METHODS for kind in kinds for name in names.split()},
    **dict.fromkeys((len, isinstance, issubclass, id, callable, hasattr, getattr, setattr, type, iter, next), _nothing),
    **dict.fromkeys(
        (range, slice, cast, _OPS.truth, heappush, heappop), _nothing
    ),  # a heap's steps are its length's logarithm
    **dict.fromkeys((_OPS.holds, _OPS.lacks), _within),
    **dict.fromkeys(
        (_OPS.iadd, _OPS.ior, _OPS.isub), lambda a, b: _size(b) if _is(a, (list, set, dict, deque)) else None
    ),
    **dict.fromkeys((_OPS.eq, _OPS.ne, _OPS.lt, _OPS.le, _OPS.gt, _OPS.ge), lambda a, b: min(_size(a), _size(b))),
    _OPS.getitem: lambda a, key: _size(a[key]) if _is(key, slice) or _is(a, re.Match) else 0,
    _OPS.cut: lambda owner: 0 if _is(owner, dict) else _size(owner),
    _OPS.looked: _deep,
}
"""**The exceptions**: what C does for less (or, for `looked`, more) than the size of all it is given and makes. A
function, or a class and its method, and its cost beyond one step; None when this call is no exception."""


class _Meter:
    """The steps so far, by place, and the charged forms of Python's own operations the copies call."""

    def __init__(self) -> None:
        self.start(None)
        self.on = False

    def start(self, budget: int | None) -> None:
        self.on, self.steps, self.budget, self.places = True, 0, budget, Counter[Place]()

    def spend(self, place: Place, steps: int) -> None:
        self.steps += steps
        self.places[place] += steps
        if self.budget is not None and self.steps >= self.budget:
            raise TooManySteps

    def op(self, module: str, line: int, f: Any, /, *args: Any, **kwargs: Any) -> Any:
        """`f(*args, **kwargs)`, charged."""
        if not self.on:
            return f(*args, **kwargs)
        if isinstance(f, partial):
            return self.op(module, line, f.func, *f.args, *args, **{**f.keywords, **kwargs})
        if f.__class__ is FunctionType and f.__module__ == "re" and f.__name__ in _RE_METHODS and 1 < len(args) < 4:
            f, args = getattr(re.compile(args[0]), f.__name__), args[1:]
        grows_text = f is _OPS.iadd and _is(args[0], _TEXT)
        place = module, line, _TEXT_GROWN if grows_text else getattr(f, "__qualname__", f.__class__.__qualname__)
        self.spend(place, 1)
        owner: Any = getattr(f, "__self__", None) if _is(f, (BuiltinFunctionType, MethodWrapperType)) else None
        if _is(owner, re.Pattern) and f.__name__ in _RE_METHODS:
            self._pattern(place, owner, f.__name__, args, kwargs)
            return f(*args, **kwargs)
        holder = () if owner is None or _is(owner, ModuleType) else (owner,)  # a built-in function's is its module
        keys = [(kind, f.__name__) for kind in owner.__class__.__mro__] if holder else [f] if f.__hash__ else []
        less = next((LESS[key] for key in keys if key in LESS), None)
        cost = None if less is None else less(*holder, *args)
        if (cost is not None and less is not _added) or (less is None and self._in_python(f)):
            self.spend(place, cost or 0)
            return f(*args, **kwargs)
        args = tuple(self._ready(place, value) for value in args)
        kwargs = {name: self._ready(place, value) for name, value in kwargs.items()}
        self.spend(place, sum(map(_size, (*holder, *args, *kwargs.values()))) if cost is None else cost)
        out = f(*args, **kwargs)
        self.spend(place, _size(out) if cost is None else 0)
        return out

    def _ready(self, place: Place, value: Any) -> Any:
        """An argument of a call into C, so that what C does with it is counted: an iterator by its items, a function
        by its calls."""
        if isinstance(value, io.IOBase):
            raise Uncounted(*place, "a file given to a call into C")
        if hasattr(value.__class__, "__next__"):
            return self.each(*place, value)
        if callable(value) and "__firstlineno__" not in vars(value.__class__) and not self._in_python(value):
            return partial(self.op, place[0], place[1], value)
        return value

    def _in_python(self, called: object) -> bool:
        """Whether `called` is Python whose own steps are counted as it runs; raises for Python that is not."""
        f: Any = called  # untyped from here: what follows asks what it is
        if f.__hash__ and f in _AS_IF_IN_C:
            return False
        if isinstance(f, MethodType):
            f = f.__func__
        if isinstance(f, FunctionType):
            file = f.__code__.co_filename
            if file.startswith((_COUNTED, "<string>")):  # "<string>": a dataclass's own methods, one step a field
                return True
            raise Uncounted(file, f.__code__.co_qualname, "Python not counted: add its module to the guard's roots")
        if isinstance(f, type):
            return [self._in_python(m) for m in (f.__new__, f.__init__) if isinstance(m, FunctionType)] != []
        if (inner := getattr(f, "__wrapped__", None) or getattr(f, "func", None)) is not None:  # a cache, a partial
            self._in_python(inner)
        kind: type[Any] = f.__class__
        runs = vars(kind).get("__call__")
        return isinstance(runs, FunctionType) and self._in_python(runs)

    def _pattern(self, place: Place, pattern: re.Pattern[Any], name: str, args: tuple[Any, ...], kwargs: Any) -> None:
        given = {**dict(zip(_RE_METHODS[name], args, strict=False)), **kwargs}
        text, repl = given["string"], given.get("repl", "")
        if callable(repl) and not self._in_python(repl):
            raise Uncounted(*place, "a pattern's replacement made in C")
        pos, endpos = given.get("pos", 0), given.get("endpos", sys.maxsize)
        regex_steps(pattern, name, text, pos, endpos, partial(self.spend, place))

    def each(self, module: str, line: int, what: str, items: Iterable[Any]) -> Iterator[Any]:
        walk = iter(items)
        while True:
            try:
                item = next(walk)
            except StopIteration as end:
                return end.value  # a generator's own, for a `yield from`
            if self.on:
                self.spend((module, line, what), 1)
            yield item


# --- the copies' source ----------------------------------------------------------------------------------------------

_COUNTED = "<counted "
_NAMES = {name: f"__ft_{name}__" for name in ("op", "each", "ops")}
_OPERATORS: dict[type[ast.AST], str] = {
    **{ast.Add: "add", ast.Sub: "sub", ast.Mult: "mul", ast.MatMult: "matmul", ast.Div: "truediv", ast.Mod: "mod"},
    **{ast.Pow: "pow", ast.LShift: "lshift", ast.RShift: "rshift", ast.BitOr: "or_", ast.BitXor: "xor"},
    **{ast.BitAnd: "and_", ast.FloorDiv: "floordiv", ast.Invert: "invert", ast.UAdd: "pos", ast.USub: "neg"},
    **{ast.Eq: "eq", ast.NotEq: "ne", ast.Lt: "lt", ast.LtE: "le", ast.Gt: "gt", ast.GtE: "ge"},
    **{ast.Is: "is_", ast.IsNot: "is_not", ast.In: "holds", ast.NotIn: "lacks", ast.Not: "not_"},
}
_PLAIN = (
    *(ast.Module, ast.Expr, ast.Return, ast.If, ast.Raise, ast.Assert, ast.Pass, ast.Break, ast.Continue, ast.Global),
    *(
        ast.Nonlocal,
        ast.Import,
        ast.ImportFrom,
        ast.alias,
        ast.ClassDef,
        ast.Try,
        ast.ExceptHandler,
        ast.With,
        ast.Delete,
    ),
    *(ast.Name, ast.Constant, ast.Attribute, ast.IfExp, ast.BoolOp, ast.NamedExpr, ast.Lambda, ast.keyword),
    *(ast.arguments, ast.Tuple, ast.List, ast.Set, ast.GeneratorExp, ast.ListComp, ast.SetComp, ast.DictComp),
    *(ast.Yield, ast.match_case, ast.pattern, ast.expr_context, ast.boolop, ast.operator, ast.unaryop, ast.cmpop),
)
"""Syntax that does no work beyond its parts' (a display or a comprehension is its items, each counted; what a pattern
looks at is charged with the subject)."""


class _Charge(ast.NodeTransformer):
    """A module's tree with each operation that does work sent through the meter. A kind of node with no case here is
    refused (`generic_visit`), so new syntax is never passed over."""

    def __init__(self, module: str) -> None:
        self._module = module
        self._kept = 0

    def generic_visit(self, node: ast.AST) -> ast.AST:
        if not isinstance(node, _PLAIN):
            raise Uncounted(self._module, getattr(node, "lineno", 0), f"no case for `{type(node).__name__}`")
        return self._inside(node)

    def _inside(self, node: ast.AST) -> Any:
        return super().generic_visit(node)

    def _through(self, name: str, at: ast.AST, *args: ast.expr) -> ast.Call:
        """A call of the meter's `name`, told where `at` stands."""
        where = [ast.Constant(self._module), ast.Constant(getattr(at, "lineno", 0))]
        return ast.copy_location(ast.Call(ast.Name(_NAMES[name], ast.Load()), [*where, *args], []), at)

    def _op(self, at: ast.AST, name: str, *args: ast.expr) -> ast.Call:
        return self._through("op", at, ast.Attribute(ast.Name(_NAMES["ops"], ast.Load()), name, ast.Load()), *args)

    def _each(self, what: str, items: ast.expr, target: ast.AST | None = None) -> ast.Call:
        """`items` counted one by one; also whole when `target` names the rest of some of them."""
        rest = target is not None and any(isinstance(part, ast.Starred) for part in ast.walk(target))
        return self._through("each", items, ast.Constant(what), self._op(items, "looked", items) if rest else items)

    # An annotation is never evaluated (`from __future__ import annotations`), or only once, at import.
    def _as_it_is(self, node: Any) -> ast.AST:
        return node

    visit_TypeAlias = visit_TypeVar = visit_ParamSpec = visit_TypeVarTuple = visit_arg = _as_it_is

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        returns, node.returns = node.returns, None
        self._inside(node).returns = returns
        return node

    def visit_AnnAssign(self, node: ast.AnnAssign) -> ast.AST:
        node.target, node.value = self.visit(node.target), node.value and self.visit(node.value)
        return node

    def visit_Call(self, node: ast.Call) -> ast.AST:
        self._inside(node)
        if isinstance(node.func, ast.Name) and node.func.id == "super":
            return node  # reads its caller's frame
        made = self._through("op", node, node.func, *node.args)
        made.keywords = [k if k.arg else ast.keyword(None, self._op(node, "looked", k.value)) for k in node.keywords]
        return made

    def visit_BinOp(self, node: ast.BinOp) -> ast.AST:
        self._inside(node)
        return self._op(node, _OPERATORS[type(node.op)], node.left, node.right)

    def visit_UnaryOp(self, node: ast.UnaryOp) -> ast.AST:
        self._inside(node)
        free = isinstance(node.operand, ast.Constant) or isinstance(node.op, ast.Not)
        return node if free else self._op(node, _OPERATORS[type(node.op)], node.operand)

    def visit_Compare(self, node: ast.Compare) -> ast.AST:
        self._inside(node)
        if len(node.ops) == 1:
            return self._op(node, _OPERATORS[type(node.ops[0])], node.left, *node.comparators)
        node.left = self._op(node, "looked", node.left)
        node.comparators = [self._op(node, "looked", part) for part in node.comparators]
        return node

    def visit_Dict(self, node: ast.Dict) -> ast.AST:
        self._inside(node)
        pairs = zip(node.keys, node.values, strict=True)
        node.values = [value if key else self._op(node, "looked", value) for key, value in pairs]
        return node

    def visit_JoinedStr(self, node: ast.JoinedStr) -> ast.AST:
        return self._op(node, "joined", *self._inside(node).values)

    def visit_FormattedValue(self, node: ast.FormattedValue) -> ast.AST:
        self._inside(node)
        kind = {ord("s"): "str", ord("r"): "repr", ord("a"): "ascii"}.get(node.conversion)
        value = self._op(node, kind, node.value) if kind else node.value
        return self._op(node, "format", value, node.format_spec or ast.Constant(""))

    def visit_Starred(self, node: ast.Starred) -> ast.AST:
        self._inside(node)
        node.value = self._each("*", node.value) if isinstance(node.ctx, ast.Load) else node.value
        return node

    def visit_Subscript(self, node: ast.Subscript) -> ast.AST:
        """Read, it is an operator; set or deleted, its owner is charged where it stands."""
        cut = isinstance(node.slice, ast.Slice)
        if isinstance(node.slice, ast.Slice):
            parts = [part or ast.Constant(None) for part in (node.slice.lower, node.slice.upper, node.slice.step)]
            node.slice = ast.copy_location(ast.Call(ast.Name("slice", ast.Load()), parts, []), node)
        self._inside(node)
        if isinstance(node.ctx, ast.Load):
            return self._op(node, "getitem", node.value, node.slice)
        if cut or isinstance(node.ctx, ast.Del):
            node.value = self._op(node, "cut", node.value)
        return node

    def visit_For(self, node: ast.For | ast.comprehension) -> ast.AST:
        self._inside(node)
        node.iter = self._each("for", node.iter, node.target)
        return node

    visit_comprehension = visit_For

    def visit_While(self, node: ast.While) -> ast.AST:
        self._inside(node).test = self._op(node, "truth", node.test)
        return node

    def visit_YieldFrom(self, node: ast.YieldFrom) -> ast.AST:
        node.value = self._each("yield from", self.visit(node.value))
        return node

    def visit_withitem(self, node: ast.withitem) -> ast.AST:
        if not isinstance(node.optional_vars, ast.Name | None):
            raise Uncounted(self._module, "a `with` that unpacks")
        return self._inside(node)

    def visit_Match(self, node: ast.Match) -> ast.AST:
        self._inside(node).subject = self._op(node, "looked", node.subject)
        return node

    def visit_Assign(self, node: ast.Assign) -> ast.AST:
        """Items unpacked, or put in the place of a slice, are counted one by one."""
        cut = [
            target
            for target in node.targets
            if isinstance(getattr(target, "slice", target), ast.Slice | ast.Tuple | ast.List)
        ]
        if cut and len(node.targets) > 1:
            raise Uncounted(self._module, node.lineno, "items given to several targets")
        self._inside(node)
        node.value = self._each("unpack", node.value, cut[0]) if cut else node.value
        return node

    def visit_AugAssign(self, node: ast.AugAssign) -> list[ast.stmt]:
        """`t += v` as `t = iadd(t, v)`, the parts of `t` worked out once and kept under names of their own."""
        out: list[ast.stmt] = []
        for field in ("value", "slice"):
            if (part := getattr(node.target, field, None)) is not None:
                self._kept += 1
                name = f"__ft_{self._kept}__"
                out.append(ast.Assign([ast.Name(name, ast.Store())], self.visit(part)))
                setattr(node.target, field, ast.Name(name, ast.Load()))
        read = copy(node.target)
        read.ctx = ast.Load()
        name = "i" + _OPERATORS[type(node.op)].removesuffix("_")
        out.append(ast.Assign([node.target], self._op(node, name, read, self.visit(node.value))))
        return [ast.copy_location(statement, node) for statement in out]


class CountedCode:
    """The counted copies of every module under `roots` (a module's or a package's name), loaded as they are imported.

    `edits` plants a change for a must-not-pass test: for a module, pairs of a text that stands in its source exactly
    once and what replaces it."""

    def __init__(self, *roots: str, edits: dict[str, list[tuple[str, str]]] | None = None) -> None:
        self._roots = roots
        self._edits = edits or {}
        self._modules: dict[str, ModuleType] = {}
        self._tops: dict[str, ModuleType] = {}  # what `import package.module` names: the package, with such modules
        self._meter = _Meter()

    def _counted(self, name: str) -> bool:
        return any(name == root or name.startswith(root + ".") for root in self._roots)

    def module(self, name: str) -> Any:
        """The counted copy of the module `name`."""
        if name in self._modules:
            return self._modules[name]
        importlib.import_module(name)  # a dataclass looks its module up by its name
        spec = importlib.util.find_spec(name)
        assert spec is not None
        assert spec.origin is not None, name
        return self._load(name, Path(spec.origin).read_text("utf-8"), spec)

    def written(self, source: str) -> Any:
        """A counted module of `source`, for the tests of the counting itself."""
        return self._load("written", source, ModuleSpec("written", None))

    def _load(self, name: str, source: str, spec: ModuleSpec) -> ModuleType:
        for old, new in self._edits.get(name, []):
            assert source.count(old) == 1, f"{old!r} stands {source.count(old)} times in {name}"
            source = source.replace(old, new)
        made = ModuleType(name)
        made.__package__ = spec.parent
        if spec.submodule_search_locations is not None:
            made.__path__ = list(spec.submodule_search_locations)
        made.__dict__["__builtins__"] = {**vars(builtins), "__import__": self._import}
        meter = self._meter
        made.__dict__.update(zip(_NAMES.values(), (meter.op, meter.each, _OPS), strict=True))
        self._modules[name] = made
        code = compile(
            ast.fix_missing_locations(_Charge(name).visit(ast.parse(source))),
            f"{_COUNTED}{name}>",
            "exec",
            dont_inherit=True,
        )
        on, self._meter.on = self._meter.on, False  # what an import costs is no input's
        try:
            exec(code, made.__dict__)  # noqa: S102 (the repository's and the library's own source)
        except BaseException:
            del self._modules[name]
            raise
        finally:
            self._meter.on = on
        return made

    def _import(self, name: str, globals: Any = None, locals: Any = None, fromlist: Any = (), level: int = 0) -> Any:
        full = importlib.util.resolve_name("." * level + name, globals["__package__"]) if level else name
        counted = [part for part in fromlist or () if self._counted(f"{full}.{part}")]
        if not self._counted(full):
            real = builtins.__import__(name, globals, locals, fromlist, level)
            if not counted:
                return real
            found = ModuleType(full)  # a package not counted, asked for a module that is
            for part in fromlist:
                setattr(found, part, self.module(f"{full}.{part}") if part in counted else getattr(real, part))
            return found
        if not fromlist:
            top, _, rest = full.partition(".")
            if not rest:
                return self.module(full)
            if "." in rest or not self._counted(top):
                raise Uncounted(full, "an import of a deeper module by its dotted name")
            setattr(found := self._tops.setdefault(top, ModuleType(top)), rest, self.module(full))
            return found
        spec = importlib.util.find_spec(full)
        if spec is None or spec.submodule_search_locations is None:
            return self.module(full)
        parts = {part: f"{full}.{part}" for part in fromlist if importlib.util.find_spec(f"{full}.{part}") is not None}
        # a package's own body runs only when something of it is asked for (ofxtools' would load its network client)
        found = ModuleType(full) if len(parts) == len(fromlist) else self.module(full)
        for part, where in parts.items():
            setattr(found, part, self.module(where))
        return found

    def steps(self, call: Callable[[], object], budget: int) -> int:
        """The steps of `call`, a call of the copies' code; `TooManySteps` at `budget`."""
        self._meter.start(budget)
        try:
            call()
        finally:
            self._meter.on = False
        return self._meter.steps

    def growth[T](self, read: Callable[[T], object], make: Callable[[int], T], size: int) -> Growth:
        """What `read` takes of the inputs `make` gives at `SIZES` times `size`."""
        taken: list[int] = []
        places: list[Counter[Place]] = []
        faulthandler.dump_traceback_later(_HANG, exit=True)
        try:
            self.steps(lambda: read(make(size)), _MOST)  # what a first call loads and keeps is not the input's
            for times in SIZES:
                match taken:
                    case []:
                        budget = _MOST
                    case [small]:
                        budget = _STEEP * small
                    case _:
                        budget = taken[1] + math.ceil(BOUND * (taken[1] - taken[0]))
                data = make(times * size)
                taken.append(self.steps(lambda data=data: read(data), budget))
                places.append(self._meter.places)
        except TooManySteps:
            places.append(self._meter.places)
        finally:
            faulthandler.cancel_dump_traceback_later()
        return Growth(tuple(taken), tuple(places))
