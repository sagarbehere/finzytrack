"""`app.measures` works out no money figure (S2532, BC13; ADR-0077, EP-32; B-core B.15 BC13's must-not-pass: `value`,
`cost` or `unrealized_gain` computed under `app/measures/`). By structure, default-deny, in every module below it:

- **what it may import** (`IMPORTS`): each name from its module, and under that name alone; no module whole. So there is
  no `replace` of a dataclass, no `operator`, `math` or decimal context to compute with;
- it multiplies, divides and subtracts nothing (but a whole number taken from a place, sets, the calendar's own days
  and the count between two looks at the stop), turns no sign with `-`, asks no price (`price_on`, `newest_on`) and
  makes no `Part` or `Worth`;
- **`exact_sum` adds what the domain gave**: a list it was handed by name or looked up, never one put together in the
  call or by another, and `negated` only turns an amount as it is written (`plain(negated(...))`, the step's `sign`).
  Neither goes by another name; `sum`, `round`, `getattr` and the like are not
  used, and no `__name__` but a module's and a class's own.

**Stated limits**, the reviews' (EP-32): a whole number taken from an amount (`value - 1`,
`-(value + 0)`), a sign taken away
(`abs`) or written in a text (`Decimal(f"-{cost}")`), an amount rounded or cut by `int`, `to_integral_value`,
`remainder_near`, `copy_sign` or a text's format (`f"{value:.2f}"`), a class made again by `type(worth)(...)` or
`worth._replace(...)`, two amounts added with `+`
or in a list filled line by line, a figure read off a `Worth` and shown under another name, a class handed on by a name
of its own (`made = Worth`), what a module of `app.mirror` has under its own name, and a helper of another package that
does the work."""

from __future__ import annotations

import ast

import pytest

from tests.architecture.loop_calls import SRC

pytestmark = [pytest.mark.cap("CAP-FN-LEDGER-MEASURES")]

IMPORTS: dict[str, frozenset[str]] = {
    "__future__": frozenset({"annotations"}),
    "bisect": frozenset({"bisect_right"}),
    "collections.abc": frozenset({"Callable", "Collection", "Iterable", "Iterator", "Mapping", "Sequence"}),
    "dataclasses": frozenset({"dataclass", "field"}),
    "datetime": frozenset({"date", "timedelta"}),
    "decimal": frozenset({"Decimal"}),
    "heapq": frozenset({"merge"}),
    "itertools": frozenset({"batched", "islice"}),
    "typing": frozenset({"Final", "Literal"}),
    "app.domain.account_keys": frozenset({"read_as"}),
    "app.domain.account_labels": frozenset({"AccountLabel", "itself", "label_of"}),
    "app.domain.accounts": frozenset({"KINDS"}),
    "app.domain.balances": frozenset({"HeldAt", "PostingAmount", "own_figures", "per_commodity"}),
    "app.domain.currency_order": frozenset({"currency_order"}),
    "app.domain.dates": frozenset({"MONTHS", "is_date"}),
    "app.domain.investments.valuation": frozenset({"Holdings", "Part", "Worth", "money", "nothing", "totals"}),
    "app.domain.money": frozenset({"exact_sum", "is_amount", "negated", "plain"}),
    "app.domain.prices": frozenset({"PriceIndex"}),
    "app.domain.securities": frozenset({"is_security"}),
}
"""What a module may take from outside; the mirror's readers and the package's own modules it may take whole by name."""
OWN = ("app.measures.", "app.mirror.")
ASKS = frozenset({"price_on", "newest_on"})
MAKES = frozenset({"Part", "Worth"})
COMPUTES = frozenset(
    {"getattr", "eval", "exec", "sum", "divmod", "pow", "round"}
    | {"multiply", "divide", "subtract", "remainder", "fma", "quantize", "scaleb", "copy_negate"}
)
OURS = frozenset({"__all__", "__init__", "__slots__"})
OPERATORS = (ast.Mult, ast.Div, ast.FloorDiv, ast.Pow, ast.Sub, ast.Mod)
DAYS = frozenset(("app/measures/periods.py", op) for op in (ast.Sub, ast.Mult, ast.FloorDiv))
"""The calendar's own arithmetic."""


def problems(source: str, path: str = "app/measures/other.py") -> list[str]:
    tree = ast.parse(source)
    turned = {
        id(one)
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and _name(node.func) == "plain"
        for arg in node.args
        for one in (arg, *((arg.body, arg.orelse) if isinstance(arg, ast.IfExp) else ()))
    }
    called = {id(node.func) for node in ast.walk(tree) if isinstance(node, ast.Call)}
    out: list[str] = []
    for node in ast.walk(tree):
        what = _imported(node) or _done(node, path, turned, called)
        if what:
            out.append(f"{path} line {getattr(node, 'lineno', 0)}: {what}")
    return out


def _imported(node: ast.AST) -> str:
    if isinstance(node, ast.Import):
        return f"imports {node.names[0].name} whole"
    if not isinstance(node, ast.ImportFrom):
        return ""
    source = "." * node.level + (node.module or "")
    renamed = [f"{one.name} {one.asname}" for one in node.names if one.asname is not None]
    if renamed:
        return f"calls {renamed[0]}"
    wrong = [one.name for one in node.names if one.name not in IMPORTS.get(source, frozenset())]
    return f"imports {', '.join(wrong)} of {source}" if wrong and not source.startswith(OWN) else ""


def _done(node: ast.AST, path: str, turned: set[int], called: set[int]) -> str:
    match node:
        case ast.Call(func=func, args=args):
            name = _name(func)
            if name in MAKES:
                return f"makes a {name}"
            if name == "exact_sum" and not (args and _given(args[0])):
                return "puts a sum together"
            if name == "negated" and id(node) not in turned:
                return "turns an amount that it does not write"
        case ast.Name(id=name) if name in ("exact_sum", "negated") and id(node) not in called:
            return f"hands {name} on"
        case ast.BinOp(op=ast.Mod(), right=ast.Name(id="LOOK_EVERY")):
            return ""
        case ast.Attribute(attr=name) | ast.Name(id=name) if name in ASKS | COMPUTES or (
            name[:2] == "__" and name not in OURS
        ):
            return f"uses {name}"
        case ast.BinOp(op=op) | ast.AugAssign(op=op) if isinstance(op, OPERATORS):
            return "" if (path, type(op)) in DAYS or _places(node) else type(op).__name__
        case ast.UnaryOp(op=ast.USub(), operand=operand) if not isinstance(operand, ast.Constant):
            return "" if _index(operand) else "turns a sign"
        case _:
            pass
    return ""


def _name(func: ast.expr) -> str:
    return func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")


def _index(operand: ast.expr) -> bool:
    """A place from the end: a whole number added to a name, `line[-(level + 1)]`."""
    return isinstance(operand, ast.BinOp) and _places(operand)


def _given(arg: ast.expr) -> bool:
    """A list by its name, or one looked up (`closed.get(group, ())`): never one a call makes."""
    return isinstance(arg, ast.Name | ast.Attribute) or (isinstance(arg, ast.Call) and _name(arg.func) == "get")


def _places(node: ast.AST) -> bool:
    """Whether it counts places, a whole number written in the code added or taken away; or is of sets or tuples."""
    sides = (node.left, node.right) if isinstance(node, ast.BinOp) else (getattr(node, "value", None),)
    counts = isinstance(getattr(node, "op", None), ast.Add | ast.Sub)
    return any(_gathers(one) or (counts and isinstance(one, ast.Constant) and type(one.value) is int) for one in sides)


def _gathers(side: ast.expr | None) -> bool:
    called = isinstance(side, ast.Call) and isinstance(side.func, ast.Name) and side.func.id == "set"
    return called or isinstance(side, ast.Set | ast.SetComp | ast.Tuple | ast.List)


def test_no_measure_computes_a_figure() -> None:
    paths = sorted((SRC / "app/measures").rglob("*.py"))
    assert len(paths) >= 5
    found = [one for path in paths for one in problems(path.read_text("utf-8"), path.relative_to(SRC).as_posix())]
    assert found == []


@pytest.mark.parametrize(
    "source",
    [
        "value = units * price.number\n",
        "gain = value - cost\n",
        "gain = exact.subtract(value, cost)\n",
        "value = exact.multiply(units, price)\n",
        "times = exact.multiply\n",
        "price = index.price_on(code, currency, day)\n",
        "price = index.newest_on(code, day, money)[0]\n",
        "ask = index.price_on\n",
        "total = Worth(value, True, False, 0, None, cost, gain)\n",
        "value *= rate\n",
        "gain = exact_sum([worth.value, other])\n",
        "gain = exact_sum(one.value for one in worths)\n",
        "less = negated(worth.cost)\n",
        "total = sum(values)\n",
        "less = -worth.cost\n",
        "value = units.__mul__(price)\n",
        "from dataclasses import replace\n",
        "from dataclasses import field as made\n",
        "from app.domain.investments.valuation import Part as P\n",
        "from app.domain.money import exact_context\n",
        "from app.domain.investments.lots import lots_of\n",
        "from math import prod\n",
        "import operator\n",
        "total = exact_sum(list(one.value for one in worths))\n",
        "total = exact_sum(tuple([value, other]))\n",
        "total = exact_sum(map(turn, worths))\n",
        "total = exact_sum(lessened(worth))\n",
        "turn = negated\n",
        "add = exact_sum\n",
        "half = value / 2\n",
        "rest = price % 2\n",
        "twice = value * 2\n",
        "made = __import__(name)\n",
        "half = divmod(value, price)[0]\n",
        "v = pow(value, 2)\n",
        "v = round(value)\n",
        "v = price.remainder(units)\n",
        "v = value.__pow__(x)\n",
        "v = value.__divmod__(x)\n",
        "made = getattr(one, name)\n",
        "import app.domain.investments.valuation as v\n",
        "from ..domain.money import exact_context\n",
    ],
)
def test_a_figure_worked_out_there_is_refused(source: str) -> None:
    assert len(problems(source)) == 1, problems(source)


def test_the_verifiers_way_round_is_closed() -> None:
    """V-F3: with what `app.measures.ledger` imports already."""
    assert problems("gain = exact_sum([worth.value, negated(worth.cost)])\n")
    assert problems("terms = [worth.value, negated(worth.cost)]\ngain = exact_sum(terms)\n")


@pytest.mark.parametrize(
    "source",
    [
        "total = exact_sum(units)\n",
        "total = exact_sum(closed.get(group, ()))\n",
        "text = plain(negated(cell) if turned else cell)\n",
        "at = line[-(level + 1)]\n",
        "left = set(names) - {one}\n",
        "if worked % LOOK_EVERY == 0:\n    look()\n",
        "from app.mirror.reader import Reader\n",
    ],
)
def test_adding_what_the_domain_gave_passes(source: str) -> None:
    assert problems(source) == []


def test_the_domain_read_as_a_measure_is_refused() -> None:
    """Not vacuous."""
    found = problems((SRC / "app/domain/investments/valuation.py").read_text("utf-8"))
    for what in ("price_on", "newest_on", "multiply", "subtract", "Part", "OpenLots"):
        assert any(what in one for one in found), what
