"""What a reader's work costs, counted in steps instead of timed (S1533; the owner, 2027-01-01, EP-33: "any design that
generally relies on timing is bound to fail eventually"). The same input gives the same count on every machine.

**How.** `CountedCode(roots)` loads its own copies of the modules under `roots` (the product's own, and the library's in
Python that it uses) from their source files, compiled with each place that does work charged to a meter. Nothing is
patched: the modules the process has imported stay as they are, and a copy imports copies.
- **Python**: one step for each call and each turn of a loop or a comprehension (a `while`'s test too).
- **A call into C** costs what it may look at: the length of every text and container it is given, its own object
  included, and of what it makes. Less only where a rule here says why: `find` from a place costs the characters it
  passed, a list's `append` one step. So a call nobody thought of is charged too much, never too little.
- **A slice, a join of two texts, an f-string, `in`, `==` of two texts** cost the characters they copy or compare.
- **A regular expression** costs the steps of a backtracking match (`tests.regex_steps`), checked against `re`'s answer.
- **A Python function outside the roots**, called or given to a call, raises `Uncounted`: the guard fails until its
  module is counted too.

**The rule** (`Growth`): an input is read at n, 2n and 4n, and what 4n adds over 2n is 2 times what 2n adds over n when
the steps are linear in the input (whatever their fixed part), 4 times when they are quadratic. It must be under 2.1
(`BOUND`), which a quadratic part of about 2% of the steps passes, and at least 1.9 (`LEAST`), so an input past a cap of
the reader, where it stops reading, is refused rather than taken for linear. The count is exact, so the bound needs no
room for noise. A count that passes its bound stops there, so a quadratic reader ends soon on any input.

**What it cannot see**: what the machine does under the code (memory given back and asked for again, caches, freeing a
deep tree); a hash table's collisions; arithmetic on very long numbers; Python run by an operator or a property of a
class outside the roots; a cost that starts only past the sizes read; and a smaller quadratic part than the bound
shows. `s += t` is charged as a copy of both,
though CPython often grows `s` in place."""

from __future__ import annotations

import ast
import builtins
import importlib
import importlib.util
import math
import re
import sys
from collections import deque
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, fields, is_dataclass
from enum import Enum
from importlib.machinery import ModuleSpec
from pathlib import Path
from types import BuiltinFunctionType, FunctionType, MethodType, MethodWrapperType, ModuleType
from typing import Any, Literal, cast, override
from xml.etree.ElementTree import Element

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


class TooManySteps(BaseException):
    """The budget is spent (a `BaseException`: a reader's own `except Exception` never catches it)."""


class Uncounted(BaseException):
    """Code whose work no rule here counts, and where it stands."""


@dataclass(frozen=True)
class Growth:
    """The steps of a reader at each of `SIZES`; fewer than three when one reached its budget."""

    steps: tuple[int, ...]

    @property
    def verdict(self) -> Literal["linear", "steeper", "flatter"]:
        if len(self.steps) < len(SIZES):
            return "steeper"
        small, middle, large = self.steps
        if large - middle >= BOUND * (middle - small) > 0:
            return "steeper"
        return "linear" if middle > small and large - middle >= LEAST * (middle - small) else "flatter"


def plain(value: object) -> object:
    """`value` by its names and contents, so an answer of the copies' classes compares with the product's own."""
    if is_dataclass(value):
        return type(value).__qualname__, [(f.name, plain(getattr(value, f.name))) for f in fields(value)]
    if isinstance(value, list | tuple):
        return [plain(item) for item in cast("Sequence[object]", value)]
    return str(value) if isinstance(value, Enum) else value


_Text: tuple[type[Any], ...] = (str, bytes, bytearray, memoryview)
_Sized: tuple[type[Any], ...] = (*_Text, list, tuple, set, frozenset, dict, deque)
_FREE = frozenset(
    {len, isinstance, issubclass, id, callable, hasattr, getattr, setattr, type, iter, next, ord, chr, cast}
)
"""Functions that look at no text, however long what they are given."""
_ONE_STEP: dict[type, frozenset[str]] = {
    list: frozenset({"append"}),
    deque: frozenset({"append", "appendleft", "pop", "popleft"}),
    dict: frozenset({"get", "setdefault", "pop", "__contains__", "keys", "values", "items"}),
    set: frozenset({"add", "discard", "__contains__"}),
    frozenset: frozenset({"__contains__"}),
    Element: frozenset({"append", "get", "set"}),
}
"""Methods that take one step whatever their container holds (a view of a dict is walked by a counted loop)."""
_CHARGED_WHOLE = frozenset({re.compile})
"""Python outside the roots that is charged as a call into C is: all it is given."""
_RE_METHODS = frozenset({"match", "fullmatch", "search", "finditer", "findall", "sub", "subn", "split"})


def _is(value: object, kinds: type[Any] | tuple[type[Any], ...]) -> bool:
    """`isinstance`, which leaves `value` untyped."""
    return isinstance(value, kinds)


def _size(value: Any) -> int:
    return len(value) if _is(value, _Sized) else 0


def _made(value: object) -> int:
    """What making `value` cost: its length, and its texts' when it is a list of them."""
    if isinstance(value, list | tuple):
        items = cast("Sequence[object]", value)
        return len(items) + sum(_size(item) for item in items if isinstance(item, _Text))
    return _size(value)


def _find_cost(text: Any, name: str, args: tuple[Any, ...], found: int) -> int:
    """`find` and its kind pass the characters between where they start and what they find."""
    what, start, stop = (*args, None, None)[:3]
    low, high, _ = slice(start, stop).indices(len(text))
    if name == "count" or found < 0:
        return max(0, high - low)
    return (high - found if name.startswith("r") else found - low) + _size(what)


class _Meter:
    """The steps so far, and the charged forms of Python's own operations the copies call."""

    def __init__(self) -> None:
        self.on = False
        self.steps = 0
        self.budget: int | None = None

    def spend(self, steps: int) -> None:
        self.steps += steps
        if self.budget is not None and self.steps >= self.budget:
            raise TooManySteps

    # --- what the compiled copies call ---

    def call(self, f: Any, /, *args: Any, **kwargs: Any) -> Any:
        if not self.on:
            return f(*args, **kwargs)
        owner = getattr(f, "__self__", None)  # a built-in function's is its module
        if isinstance(f, BuiltinFunctionType | MethodWrapperType) and not isinstance(owner, ModuleType | None):
            return self._method(f, owner, args, kwargs)
        self.spend(1)
        if f in _FREE or self._in_python(f):
            return f(*args, **kwargs)
        self.spend(self._given(args, kwargs))
        out = f(*args, **kwargs)
        self.spend(_made(out))
        return out

    def _given(self, args: tuple[Any, ...], kwargs: dict[str, Any]) -> int:
        """What a call into C may look at of its arguments; a function among them (a sort's key) must be counted too."""
        given = (*args, *kwargs.values())
        for value in given:
            if isinstance(value, FunctionType | MethodType):
                self._in_python(value)
        return sum(map(_size, given))

    def _in_python(self, called: object) -> bool:
        """Whether `f` is Python whose own steps are counted as it runs; raises for Python that is not."""
        f: Any = called  # untyped from here: what follows asks what it is
        if f in _CHARGED_WHOLE:
            return False
        if isinstance(f, MethodType):
            f = f.__func__
        if isinstance(f, FunctionType):
            file = f.__code__.co_filename
            if file.startswith((_COUNTED, "<string>")):  # "<string>": a dataclass's own methods, one step a field
                return True
            raise Uncounted(file, f.__code__.co_qualname)
        if isinstance(f, type):
            makers = [m for m in (f.__new__, f.__init__) if isinstance(m, FunctionType)]
            return [self._in_python(m) for m in makers] != []
        if (inner := getattr(f, "__wrapped__", None) or getattr(f, "func", None)) is not None:  # a cache, a partial
            self._in_python(inner)
        kind: type[Any] = f.__class__
        runs = vars(kind).get("__call__")
        return isinstance(runs, FunctionType) and self._in_python(runs)

    def _method(self, f: Any, owner: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
        name: str = f.__name__
        if _is(owner, re.Pattern) and name in _RE_METHODS:
            self._pattern(owner, name, args, kwargs)
            out = f(*args, **kwargs)
            self.spend(1 + _made(out))
            return out
        if _is(owner, _Text) and name in ("find", "rfind", "index", "rindex", "count"):
            try:
                out = f(*args)
            except ValueError:  # `index` of what is not there: it looked at everything
                self.spend(1 + _find_cost(owner, name, args, -1))
                raise
            self.spend(1 + _find_cost(owner, name, args, out))
            return out
        if _is(owner, _Text) and name in ("startswith", "endswith"):
            self.spend(1 + (sum(map(_size, args[0])) if _is(args[0], tuple) else _size(args[0])))
            return f(*args)
        last = _is(owner, list) and name == "pop" and (not args or args[0] == -1)
        if last or name in _ONE_STEP.get(owner.__class__, ()):
            self.spend(1)
            return f(*args, **kwargs)
        if _is(owner, Element):
            self.spend(1 + self._walked(owner, name, args))
            return f(*args, **kwargs)
        self.spend(1 + _size(owner) + self._given(args, kwargs))
        out = f(*args, **kwargs)
        self.spend(_made(out))
        return out

    @staticmethod
    def _walked(element: Element, name: str, args: tuple[Any, ...]) -> int:
        """`iter` and a path go through everything under the element, a plain name through its children."""
        if name in ("find", "findall", "findtext") and "/" not in args[0]:
            return len(element)
        return sum(1 for _ in element.iter())

    def _pattern(self, pattern: re.Pattern[Any], name: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> None:
        if kwargs:
            raise Uncounted(name, "a pattern's method given named arguments")
        text, *rest = args[1:] if name in ("sub", "subn") else args
        pos, endpos = (
            (*rest, *(0, sys.maxsize)[len(rest) :]) if name not in ("sub", "subn", "split") else (0, sys.maxsize)
        )
        regex_steps(pattern, name, text, pos, endpos, self.spend)

    def each(self, items: Iterable[Any]) -> Iterator[Any]:
        for item in items:
            if self.on:
                self.spend(1)
            yield item

    def turn(self, test: Any) -> Any:
        if self.on:
            self.spend(1)
        return test

    def item(self, value: Any, key: Any) -> Any:
        out = value[key]
        if self.on:
            self.spend(1 + (_size(out) if isinstance(key, slice) or isinstance(value, re.Match) else 0))
        return out

    def made(self, value: Any) -> Any:
        if self.on:
            self.spend(1 + _size(value))
        return value

    def grown(self, value: Any, more: Any) -> Any:
        """`value += more`: a list grows in place, a text is made again."""
        if self.on:
            self.spend(1 + _size(more) + (_size(value) if isinstance(value, _Text) else 0))
        return more

    def whole(self, value: Any) -> None:
        """A part of a list deleted or replaced moves what follows it."""
        if self.on:
            self.spend(1 + (_size(value) if _is(value, (list, bytearray)) else 0))

    def within(self, item: Any, container: Any) -> bool:
        found = item in container
        if self.on:
            cost = _size(container) if isinstance(container, (*_Text, list, tuple, deque)) else 0
            if found and isinstance(container, str | bytes) and isinstance(item, str | bytes):
                cost = cast("Any", container).find(item) + len(item)
            self.spend(1 + cost)
        return found

    def same(self, left: Any, right: Any) -> Any:
        if self.on and isinstance(left, _Text) and isinstance(right, _Text) and len(left) == len(right):
            self.spend(1 + len(left))
        return left == right


_COUNTED = "<counted "
_NAMES = {
    name: f"__ft_{name}__" for name in ("call", "each", "turn", "item", "made", "grown", "whole", "within", "same")
}


class _Charge(ast.NodeTransformer):
    """A module's tree with each operation that does work sent through the meter."""

    @staticmethod
    def _through(name: str, *args: ast.expr, at: ast.AST) -> ast.Call:
        made = ast.Call(ast.Name(_NAMES[name], ast.Load()), list(args), [])
        return ast.fix_missing_locations(ast.copy_location(made, at))

    def _expr(self, node: ast.expr) -> ast.expr:
        return cast("ast.expr", self.visit(node))

    # Annotations are never evaluated (`from __future__ import annotations`) or only once, at import.
    @override
    def visit_arg(self, node: ast.arg) -> ast.arg:
        return node

    @override
    def visit_TypeAlias(self, node: ast.TypeAlias) -> ast.TypeAlias:
        return node

    @override
    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.FunctionDef:
        returns, node.returns = node.returns, None
        self.generic_visit(node)
        node.returns = returns
        return node

    @override
    def visit_AnnAssign(self, node: ast.AnnAssign) -> ast.AnnAssign:
        node.value = self._expr(node.value) if node.value is not None else None
        return node

    @override
    def visit_Call(self, node: ast.Call) -> ast.expr:
        self.generic_visit(node)
        if isinstance(node.func, ast.Name) and node.func.id == "super":
            return node  # reads its caller's frame
        made = self._through("call", at=node)
        made.args, made.keywords = [node.func, *node.args], node.keywords
        return made

    @override
    def visit_For(self, node: ast.For) -> ast.For:
        self.generic_visit(node)
        node.iter = self._through("each", node.iter, at=node.iter)
        return node

    @override
    def visit_comprehension(self, node: ast.comprehension) -> ast.comprehension:
        self.generic_visit(node)
        node.iter = self._through("each", node.iter, at=node.iter)
        return node

    @override
    def visit_While(self, node: ast.While) -> ast.While:
        self.generic_visit(node)
        node.test = self._through("turn", node.test, at=node.test)
        return node

    @override
    def visit_Starred(self, node: ast.Starred) -> ast.Starred:
        self.generic_visit(node)
        if isinstance(node.ctx, ast.Load):
            node.value = self._through("each", node.value, at=node)
        return node

    @override
    def visit_Subscript(self, node: ast.Subscript) -> ast.expr:
        self.generic_visit(node)
        if not isinstance(node.ctx, ast.Load):
            return node
        key = node.slice
        if isinstance(key, ast.Slice):
            none = ast.Constant(None)
            parts = [key.lower or none, key.upper or none, key.step or none]
            key = ast.fix_missing_locations(ast.copy_location(ast.Call(ast.Name("slice", ast.Load()), parts, []), node))
        return self._through("item", node.value, key, at=node)

    @override
    def visit_BinOp(self, node: ast.BinOp) -> ast.expr:
        self.generic_visit(node)
        return self._through("made", node, at=node) if isinstance(node.op, ast.Add | ast.Mult | ast.Mod) else node

    @override
    def visit_JoinedStr(self, node: ast.JoinedStr) -> ast.expr:
        for part in node.values:
            if isinstance(part, ast.FormattedValue):
                part.value = self._expr(part.value)
        return self._through("made", node, at=node)

    @override
    def visit_Compare(self, node: ast.Compare) -> ast.expr:
        self.generic_visit(node)
        kinds = (ast.In, ast.NotIn, ast.Eq, ast.NotEq)
        if len(node.ops) > 1:
            if any(isinstance(o, ast.In | ast.NotIn) for o in node.ops):
                raise Uncounted(node.lineno, "a chain of comparisons with `in`")
            return node
        (kind,), (right,) = node.ops, node.comparators
        if not isinstance(kind, kinds):
            return node
        made: ast.expr = self._through(
            "within" if isinstance(kind, ast.In | ast.NotIn) else "same", node.left, right, at=node
        )
        if isinstance(kind, ast.NotIn | ast.NotEq):
            made = ast.copy_location(ast.UnaryOp(ast.Not(), made), node)
        return made

    @override
    def visit_AugAssign(self, node: ast.AugAssign) -> ast.AugAssign:
        now = ast.parse(ast.unparse(node.target), mode="eval").body  # the target, read
        if any(isinstance(n, ast.Call | ast.NamedExpr) for n in ast.walk(now)):
            raise Uncounted(node.lineno, "`+=` on what a call gives")
        self.generic_visit(node)
        node.value = self._through("grown", now, node.value, at=node)
        return node

    def _parts(self, targets: list[ast.expr], node: ast.stmt) -> list[ast.stmt]:
        self.generic_visit(node)
        cut = [t.value for t in targets if isinstance(t, ast.Subscript)]
        return [*(ast.copy_location(ast.Expr(self._through("whole", v, at=node)), node) for v in cut), node]

    @override
    def visit_Delete(self, node: ast.Delete) -> list[ast.stmt]:
        return self._parts(node.targets, node)

    @override
    def visit_Assign(self, node: ast.Assign) -> list[ast.stmt]:
        sliced = [t for t in node.targets if isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Slice)]
        return self._parts(cast("list[ast.expr]", sliced), node)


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
        copy = ModuleType(name)
        copy.__package__ = spec.parent
        if spec.submodule_search_locations is not None:
            copy.__path__ = list(spec.submodule_search_locations)
        copy.__dict__["__builtins__"] = {**vars(builtins), "__import__": self._import}
        for plain, charged in _NAMES.items():
            copy.__dict__[charged] = getattr(self._meter, plain)
        self._modules[name] = copy
        code = compile(_Charge().visit(ast.parse(source)), f"{_COUNTED}{name}>", "exec", dont_inherit=True)
        on, self._meter.on = self._meter.on, False  # what an import costs is no input's
        try:
            exec(code, copy.__dict__)  # noqa: S102 (the repository's and the library's own source)
        except BaseException:
            del self._modules[name]
            raise
        finally:
            self._meter.on = on
        return copy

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
        meter = self._meter
        meter.on, meter.steps, meter.budget = True, 0, budget
        try:
            call()
        finally:
            meter.on, meter.budget = False, None
        return meter.steps

    def growth[T](self, read: Callable[[T], object], make: Callable[[int], T], size: int) -> Growth:
        """What `read` takes of the inputs `make` gives at `SIZES` times `size`."""
        taken: list[int] = []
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
        except TooManySteps:
            pass
        return Growth(tuple(taken))
