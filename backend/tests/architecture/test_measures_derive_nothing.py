"""`app.measures` works out no money figure (S2532, BC13; ADR-0077, EP-32; B-core B.15 BC13's must-not-pass: `value`,
`cost` or `unrealized_gain` computed under `app/measures/`). By structure: a module there never asks a price
(`price_on`, `newest_on`), never makes a `Part`, a `Worth` or an `AtCost` of its own, and never multiplies, divides or
subtracts, by an operator or by a decimal context. What it may do is add what the domain gave, exactly (`exact_sum`).

**Stated limits**, the reviews' (EP-32): a loop that adds by hand, a figure read off a `Worth` and shown under another
name, and a helper of another package that does the work."""

from __future__ import annotations

import ast

import pytest

from tests.architecture.loop_calls import SRC

pytestmark = [pytest.mark.cap("CAP-FN-LEDGER-MEASURES")]

NEVER = frozenset(
    {"price_on", "newest_on", "Part", "Worth", "AtCost", "multiply", "divide", "subtract", "fma", "quantize", "scaleb"}
)
OPERATORS = (ast.Mult, ast.Div, ast.FloorDiv, ast.Pow, ast.Sub)
DAYS = frozenset({("app/measures/periods.py", ast.Sub), ("app/measures/periods.py", ast.FloorDiv)})
"""The calendar's own arithmetic."""


def problems(source: str, path: str = "app/measures/other.py") -> list[str]:
    out: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
            if name in NEVER:
                out.append(f"{path} line {node.lineno}: calls {name}")
        if isinstance(node, ast.BinOp | ast.AugAssign) and isinstance(node.op, OPERATORS):
            if (path, type(node.op)) in DAYS or _places(node):
                continue
            out.append(f"{path} line {node.lineno}: {type(node.op).__name__}")
    return out


def _places(node: ast.BinOp | ast.AugAssign) -> bool:
    """Whether it counts places: a whole number written in the code is one side; or is of sets or tuples."""
    sides = (node.left, node.right) if isinstance(node, ast.BinOp) else (node.value,)
    return any((isinstance(side, ast.Constant) and type(side.value) is int) or _gathers(side) for side in sides)


def _gathers(side: ast.expr) -> bool:
    called = isinstance(side, ast.Call) and isinstance(side.func, ast.Name) and side.func.id == "set"
    return called or isinstance(side, ast.Set | ast.SetComp | ast.Tuple | ast.List)


def test_no_measure_computes_a_figure() -> None:
    paths = sorted((SRC / "app/measures").glob("*.py"))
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
        "price = index.price_on(code, currency, day)\n",
        "price = index.newest_on(code, day, money)[0]\n",
        "total = Worth(value, True, False, 0, None, cost, gain)\n",
        "value *= rate\n",
    ],
)
def test_a_figure_worked_out_there_is_refused(source: str) -> None:
    assert len(problems(source)) == 1


def test_the_domain_read_as_a_measure_is_refused() -> None:
    """Not vacuous."""
    found = problems((SRC / "app/domain/investments/valuation.py").read_text("utf-8"))
    for what in ("price_on", "newest_on", "multiply", "subtract", "Part"):
        assert any(what in one for one in found), what
