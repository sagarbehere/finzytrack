"""One price lookup, in `app.domain.prices` (S2527, BC11; ADR-0077, EP-32, EP-23; I-investments [R15-T8], [R15-T5];
L5-01: one fact worked out in several places showed two totals for one day).

Which price holds on a day is chosen in `app.domain.prices` and nowhere else. A lookup needs the ledger's prices, so
the rule is held where they enter the app:

- the prices' table is named (`m_prices`, `r_prices`, the 0.2.2 view `prices`, the column `quote_number`) only by
  `app.mirror.prices`, which reads every row in entry order and hands it over; the generated copies of the mirror's
  DDL, of its surface and of the shipped dashboards name it too (`GENERATED`);
- only `app.mirror.prices` makes a `WrittenPrice` or a `PriceIndex`, and it orders, compares and sorts nothing;
- no SQL of the app's own calls `price_asof`: a REAL is for a user's statement (ADR-0016);
- no function elsewhere is named as a price lookup.

Docstrings and comments may say any of it. Stated limits: a table's name put together from parts, and a lookup handed
its prices as plain numbers under another name; the reviews hold those (EP-32)."""

from __future__ import annotations

import ast
import re

import pytest

from tests.architecture.loop_calls import SRC, module_name

pytestmark = [pytest.mark.inv("INV-02"), pytest.mark.cap("CAP-DASH-SQL-HELPERS")]

HOME = "app.domain.prices"
READER = "app.mirror.prices"
GENERATED = frozenset({"app.mirror.ddl_gen", "app.query.surface_gen", "app.content.shipped_gen"})
TABLE = re.compile(r"\b[mr]_prices\b|\bquote_number\b|\b(?:FROM|JOIN)\s+prices\b", re.IGNORECASE)
CALL = re.compile(r"\bprice_asof\s*\(", re.IGNORECASE)
LOOKUP = re.compile(
    r"(?:price|rate)s?_(?:on|asof|as_of|at)\b|(?:latest|last|newest|current)_(?:price|rate)", re.IGNORECASE
)
MADE = frozenset({"WrittenPrice", "PriceIndex"})
CHOOSERS = frozenset({"sorted", "min", "max", "bisect", "bisect_left", "bisect_right"})
ORDERS = (ast.Lt, ast.LtE, ast.Gt, ast.GtE)


def _docstrings(tree: ast.Module) -> set[int]:
    return {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}


def problems(source: str, module: str) -> list[str]:
    if module in GENERATED or module == HOME:
        return []
    tree = ast.parse(source)
    told = _docstrings(tree)
    out: list[str] = []

    def say(node: ast.AST, what: str) -> None:
        out.append(f"{module} line {getattr(node, 'lineno', 0)}: {what}")

    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in told:
            if module != READER and TABLE.search(node.value):
                say(node, "names the prices' table")
            if CALL.search(node.value):
                say(node, "calls price_asof in SQL of the app's own")
        if (
            isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
            and LOOKUP.search(node.name)
            and (module, node.name) != (READER, "register_price_asof")
        ):
            say(node, f"defines {node.name}, a price lookup by its name")
        if (
            isinstance(node, ast.Name)
            and isinstance(node.ctx, ast.Load)
            and module != READER
            and node.id == "WrittenPrice"
        ):
            say(node, "makes a WrittenPrice")
        if isinstance(node, ast.Call):
            name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
            if name in MADE and module != READER:
                say(node, f"makes a {name}")
            if module == READER and (name in CHOOSERS or name == "sort"):
                say(node, f"chooses with {name}")
        if module == READER and isinstance(node, ast.Compare) and any(isinstance(op, ORDERS) for op in node.ops):
            say(node, "compares which is greater")
    return out


def tree_problems() -> list[str]:
    out: list[str] = []
    for path in sorted((SRC / "app").rglob("*.py")):
        out += problems(path.read_text(encoding="utf-8"), module_name(path, SRC))
    return out


def test_only_the_domain_chooses_a_price() -> None:
    assert tree_problems() == []


def test_the_scan_sees_the_home_and_the_reader() -> None:
    """Not vacuous: read as if they were other modules, both are full of what is refused."""
    home = (SRC / "app/domain/prices.py").read_text(encoding="utf-8")
    reader = (SRC / "app/mirror/prices.py").read_text(encoding="utf-8")
    assert any("price_on" in p for p in problems(home, "app.measures.values"))
    assert any("table" in p for p in problems(reader, "app.mirror.listing"))
    assert any("PriceIndex" in p for p in problems(reader, "app.mirror.listing"))
    assert any("chooses" in p for p in problems(home, READER))


@pytest.mark.parametrize(
    "source",
    [
        'SQL = "SELECT quote_number FROM m_prices WHERE date <= ? ORDER BY date DESC LIMIT 1"\n',
        'def f(con):\n    return con.execute("SELECT max(date) FROM r_prices")\n',
        'SQL = "SELECT * FROM postings JOIN prices USING (date)"\n',
        "SQL = \"SELECT price_asof('VTI', 'USD', '2026-01-01')\"\n",
        "def latest_price(rows):\n    return rows[-1]\n",
        "def rate_on(a, b, day):\n    return 1\n",
        "class V:\n    def price_as_of(self, day):\n        return 1\n",
        "from app.domain.prices import PriceIndex\n\ndef f(rows, day):\n    return PriceIndex(rows, day)\n",
        "from app.domain import prices\n\ndef f(rows, day):\n    return prices.PriceIndex(rows, day)\n",
        "from app.domain.prices import WrittenPrice\n\ndef f(rows):\n    return [*map(WrittenPrice, rows)]\n",
    ],
)
def test_a_second_lookup_is_refused(source: str) -> None:
    for module in ("app.measures.values", "app.recipes.usecases.value", "app.mirror.listing", "app.domain.investments"):
        assert problems(source, module) != []


@pytest.mark.parametrize(
    "source",
    [
        "def f(rows):\n    return sorted(rows)\n",
        "def f(rows, day):\n    return [r for r in rows if r.day <= day]\n",
        "def f(rows):\n    return max(rows)\n",
        "def f(rows):\n    rows.sort()\n",
        "import bisect\n\ndef f(rows, day):\n    return bisect.bisect_right(rows, day)\n",
    ],
)
def test_the_reader_chooses_nothing(source: str) -> None:
    assert problems(source, READER) != []


@pytest.mark.parametrize(
    "source",
    [
        '"""Reads `m_prices` through price_asof(base, quote, date)."""\n',
        "def f(index, day):\n    return index.price_on('VTI', 'USD', day)\n",
        'TEXT = "the prices of holdings"\n',
    ],
)
def test_reading_the_one_lookup_passes(source: str) -> None:
    assert problems(source, "app.measures.values") == []
