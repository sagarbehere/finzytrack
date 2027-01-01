"""Helpers other test modules use, moved out of `tests.architecture.test_globals` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import ast
from dataclasses import dataclass

# Calls whose result cannot change. Adding one is a reviewed change to this list (EP-04).
IMMUTABLE_CALLS = frozenset({"re.compile", "NewType", "TypeVar", "ParamSpec", "TypeVarTuple"})


# Immutable only when every element is: `tuple([[]])` holds a list.
CONTAINER_CALLS = frozenset({"frozenset", "tuple"})


# Frozen, slotted records of this tree, immutable only when every argument is (S0035: the registry's own entries,
# `StateEntry`, a frozen dataclass of strings; before its first entry the registry was `()`. S0039: the event
# registry's `Event` and `Field`, frozen dataclasses of strings, enums, frozensets and tuples of `Field`).
# S0228: the operations kernel's records: an operation (`Op`), the caller, the registry (its own check runs when it is
# made) and the generated mirror surface's tables and columns, each a frozen, slotted dataclass.
# S0238: a plan's caller and binding (`app.platform.callers.Caller` since S1035, `app.platform.plans.Binding`), frozen,
# slotted, of texts and tuples.
# S0282: the import parsers' reasons (`app.domain.parse.Unreadable`), frozen, slotted, of two texts.
# S0333: tool guidance (`app.mcp.jobs.GuideJob`, `app.mcp.guide.Recipe` and `RecipeStep`, `app.ops.op.WrongTool`),
# frozen, slotted, of texts, tuples, a frozenset of texts and an error code.
# S1508: the AI provider's presets (`app.platform.ai_provider.Preset`: texts, an int or None) and the `Llm` port's
# `Tuning` (a float or None and a mapping or None; its class default is `Tuning()`, both None), frozen and slotted.
# S0307: the staged-state kernel's records (`app.platform.staged.FamilyBound`, `Chart`, `Row`) and a stage family
# (`app.platform.sessions.Family`: texts, a chart and pure functions), each frozen and slotted.
# S0325: a recognised account key (`app.domain.account_keys.AccountKey`), frozen, slotted, of texts, tuples and a
# frozenset of texts. S0327: its known values and conditions (`KnownValue`, `Requires`) and a booking method
# (`app.domain.booking.BookingMethod`), frozen, slotted, of texts and tuples of texts.
RECORD_CALLS = frozenset(
    {
        "FamilyBound",
        "Chart",
        "Row",
        "Family",
        "AccountKey",
        "KnownValue",
        "Requires",
        "BookingMethod",
        "StateEntry",
        "Event",
        "Field",
        "Op",
        "Caller",
        "Registry",
        "SurfaceTable",
        "SurfaceColumn",
        "Binding",
        "Unreadable",
        "GuideJob",
        "Recipe",
        "RecipeStep",
        "WrongTool",
        "Preset",
        "Tuning",
        "Source",
    }
)


# In a class body, a per-instance default is not class state.
CLASS_CALLS = frozenset({"field", "dataclasses.field"})


# Memoizing decorators by their last name part, wherever imported from (functools, cachetools, ...).
MEMOIZER_NAMES = frozenset({"lru_cache", "cache", "cached", "memoize", "memoized"})


MEMOIZER_MODULES = frozenset({"cachetools"})


@dataclass(frozen=True)
class Found:
    module: str
    name: str
    why: str


def dotted(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{dotted(node.value)}.{node.attr}"
    return ""


def immutable(value: ast.expr) -> bool:
    if isinstance(value, ast.Constant):
        return True
    if isinstance(value, ast.Tuple):
        return all(immutable(e) for e in value.elts)
    if isinstance(value, ast.Call):
        name = dotted(value.func)
        if name in IMMUTABLE_CALLS:
            return True
        if name in CONTAINER_CALLS:
            return all(elements_immutable(a) for a in value.args) and not value.keywords
        if name in RECORD_CALLS:
            return all(immutable(a) for a in value.args) and all(immutable(k.value) for k in value.keywords)
        return False
    if isinstance(value, ast.BinOp | ast.UnaryOp):
        return all(immutable(v) for v in ast.iter_child_nodes(value) if isinstance(v, ast.expr))
    if isinstance(value, ast.Subscript):
        return isinstance(value.value, ast.Name | ast.Attribute)  # a type expression such as `Literal[...]`
    # A name or attribute is an alias; the definition it points to is scanned where it lives. Stated limit:
    # an alias of the stdlib's own mutable state (`os.environ`) passes.
    return isinstance(value, ast.Name | ast.Attribute)


def elements_immutable(arg: ast.expr) -> bool:
    if isinstance(arg, ast.List | ast.Set | ast.Tuple):
        return all(immutable(e) for e in arg.elts)
    return immutable(arg)


def targets(node: ast.Assign | ast.AnnAssign | ast.AugAssign) -> list[str]:
    nodes = node.targets if isinstance(node, ast.Assign) else [node.target]
    return [n.id for t in nodes for n in ast.walk(t) if isinstance(n, ast.Name)]


def import_aliases(tree: ast.Module) -> dict[str, str]:
    """Local name -> the dotted name it was imported as (`memo` -> `functools.lru_cache`, `ft` -> `functools`)."""
    out: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            for a in node.names:
                out[a.asname or a.name] = f"{node.module}.{a.name}"
        elif isinstance(node, ast.Import):
            for a in node.names:
                out[a.asname or a.name.split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
    return out


def scan(source: str, module: str) -> list[Found]:
    found: list[Found] = []
    tree = ast.parse(source)
    aliases = import_aliases(tree)

    def resolved(node: ast.expr) -> str:
        name = dotted(node)
        head, _, rest = name.partition(".")
        base = aliases.get(head, head)
        return f"{base}.{rest}" if rest else base

    def body(stmts: list[ast.stmt], in_class: bool) -> None:
        for s in stmts:
            if isinstance(s, ast.Assign | ast.AnnAssign | ast.AugAssign):
                names = targets(s)
                if (names == ["__all__"] and not in_class) or s.value is None:
                    continue
                if isinstance(s, ast.AugAssign):
                    found.extend(Found(module, n, "augmented assignment at module or class level") for n in names)
                elif not (
                    immutable(s.value)
                    or (in_class and isinstance(s.value, ast.Call) and dotted(s.value.func) in CLASS_CALLS)
                ):
                    where = "class attribute" if in_class else "module-level value"
                    found.extend(Found(module, n, f"mutable or unknown {where}") for n in names)
            elif isinstance(s, ast.Expr):
                if not isinstance(s.value, ast.Constant):  # a docstring or `...` is fine; anything else acts
                    found.append(Found(module, "<expression>", f"module-level expression at line {s.lineno}"))
            elif isinstance(s, ast.ClassDef):
                body(s.body, in_class=True)
                for item in s.body:
                    if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef):
                        decorated(item)
            elif isinstance(s, ast.FunctionDef | ast.AsyncFunctionDef):
                decorated(s)
            elif isinstance(s, ast.Match):
                for case in s.cases:
                    body(case.body, in_class)
            else:
                # if, for, while, try, try/except*, with (sync and async): every nested block of statements
                for part in ("body", "orelse", "finalbody"):
                    body(getattr(s, part, []), in_class)
                for handler in getattr(s, "handlers", []):
                    body(handler.body, in_class)
                if isinstance(s, ast.For | ast.AsyncFor):
                    found.extend(
                        Found(module, n, "module-level loop variable")
                        for n in [x.id for x in ast.walk(s.target) if isinstance(x, ast.Name)]
                    )

    def decorated(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        for d in fn.decorator_list:
            name = resolved(d.func if isinstance(d, ast.Call) else d)
            parts = name.split(".")
            if parts[-1] in MEMOIZER_NAMES or parts[0] in MEMOIZER_MODULES:
                found.append(Found(module, fn.name, f"memoizing decorator {name}"))

    body(tree.body, in_class=False)
    for node in ast.walk(tree):
        if isinstance(node, ast.Global | ast.Nonlocal):
            found.extend(Found(module, n, f"{type(node).__name__.lower()} statement") for n in node.names)
    return found
