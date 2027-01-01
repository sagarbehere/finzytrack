"""One price lookup, in `app.domain.prices` (S2527, BC11; ADR-0077, EP-32, EP-23; I-investments [R15-T8], [R15-T5];
L5-01: one fact worked out in several places showed two totals for one day).

Which price holds on a day is chosen in `app.domain.prices` and nowhere else. A lookup needs the ledger's prices, so
the rule is held where they enter the app, by structure:

- **who may import what** (`IMPORTS`, default-deny): each name of the lookup and of its reader has its listed
  importers; everyone may import `Price`, an answer. Neither module is imported whole, so no name comes round the list.
  A slice that needs one adds itself there. Only the reader makes a `WrittenPrice` or a `PriceIndex`, whatever it calls
  them;
- **who may name the table**: `m_prices`, `r_prices`, the 0.2.2 view `prices` in any SQL and the column `quote_number`
  stand in no text of the app but the reader's one statement, held here word for word (`STATEMENT`: every row, by `id`,
  no condition), and the generated copies of the mirror's DDL, its surface and the shipped dashboards (`GENERATED`);
- **the reader chooses nothing**: each row it reads is given on at once, by one `yield`; it leaves none out
  (`continue`, `break`, a comprehension, `filter`), sorts and compares none, and looks at no price's day;
- **no text of the app calls `price_asof`**, in quotes or not, nor is its name alone: a REAL is for a user's statement
  (ADR-0016);
- **a list of price lines is no lookup** (`LISTED`, S2531): `investments.get` shows a holding's last price lines as
  written (S3001). Its one statement is held here word for word, and who may call or import it or its statement;
- no function elsewhere is named as a price lookup: a hint for the writer, no proof.

Docstrings and comments may say any of it. **Stated limits**, held by the reviews (EP-32): a chooser under another name
over rows it was given (`def newest(rows): return max(rows)`), also one handed a `PriceIndex` or its private parts; a
table's name put together from parts; a figure worked out in `LISTING` or in a module of `LISTED_BY` from the lines
they list; an import made by a name put together from parts."""

from __future__ import annotations

import ast
import re

import pytest

from tests.architecture.loop_calls import SRC, module_name

pytestmark = [pytest.mark.inv("INV-02"), pytest.mark.cap("CAP-DASH-SQL-HELPERS")]

HOME = "app.domain.prices"
READER = "app.mirror.prices"
RUNNER = "app.mirror.query"
VALUATION = "app.domain.investments.valuation"
"""What a holding is worth (S2532): it asks the index; `app.measures.holdings` holds one for a run and asks nothing."""
IMPORTS: dict[str, dict[str, frozenset[str]]] = {
    HOME: {
        "PriceIndex": frozenset({READER, RUNNER, "app.mirror.reader", VALUATION, "app.measures.holdings"}),
        "WrittenPrice": frozenset({READER}),
    },
    READER: {
        "price_index": frozenset({RUNNER, "app.mirror.reader"}),
        "PriceAsof": frozenset({RUNNER}),
        "register_price_asof": frozenset({RUNNER, "app.mirror.schema_only"}),
        "PRICE_ASOF": frozenset({"app.mirror.schema_only"}),
    },
}
"""module -> name -> who may import it."""
ANYONE = frozenset({(HOME, "Price")})
MADE = frozenset({"WrittenPrice", "PriceIndex"})
GENERATED = frozenset({"app.mirror.ddl_gen", "app.query.surface_gen", "app.content.shipped_gen"})
STATEMENT = "SELECT date, base_currency, quote_number, quote_currency FROM m_prices ORDER BY id"
LISTING = "app.mirror.listing"
LISTED = "last_prices"
LISTED_STATEMENT = (
    "SELECT date, base_currency, quote_number, quote_currency FROM m_prices"
    " WHERE base_currency = ? AND date <= ? ORDER BY date DESC, id DESC LIMIT ?"
)
LISTED_BY = frozenset({"app.mirror.reader", "app.investments.operations"})
"""Who may call `last_prices`: the reader's method over the listing's function, and `investments.get`."""
TABLE = re.compile(r"\b[mr]_prices\b|\bquote_number\b", re.IGNORECASE)
VIEW = re.compile(r"\bprices\b", re.IGNORECASE)
IN_SQL = re.compile(r"\b(?:SELECT|FROM|JOIN)\b", re.IGNORECASE)
CALL = re.compile(r"price_asof[\"'`\]]?\s*\(", re.IGNORECASE)
LOOKUP = re.compile(
    r"(?:price|rate)s?_(?:on|asof|as_of|at|for)\b|(?:latest|last|newest|current|closing)_(?:price|rate)", re.IGNORECASE
)
CHOOSERS = frozenset({"sorted", "sort", "min", "max", "bisect", "bisect_left", "bisect_right", "filter", "reversed"})
ORDERS = (ast.Lt, ast.LtE, ast.Gt, ast.GtE)
LEAVES_OUT = (ast.Continue, ast.Break, ast.ListComp, ast.SetComp, ast.DictComp, ast.Lambda)


ALLOWED_NAMES = frozenset({(READER, "register_price_asof"), (LISTING, LISTED), ("app.mirror.reader", LISTED)})


def _texts(tree: ast.Module) -> list[tuple[ast.AST, str]]:
    """Every text but the docstrings; an f-string whole too, a space where it has a value."""
    told = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}
    out: list[tuple[ast.AST, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in told:
            out.append((node, node.value))
        if isinstance(node, ast.JoinedStr):
            parts = [str(v.value) if isinstance(v, ast.Constant) else " " for v in node.values]
            out.append((node, "".join(parts)))
    return out


def _says(node: ast.AST) -> set[str]:
    """The names `node` says: its own, an import's (whatever it calls them after), or a text that is one name."""
    match node:
        case ast.Attribute(attr=name) | ast.Name(id=name):
            return {name}
        case ast.ImportFrom(names=names):
            return {a.name for a in names}
        case ast.Constant(value=str() as text):
            return {text}
        case _:
            return set()


def _source(node: ast.ImportFrom, module: str) -> str:
    """The module a `from … import` names, a relative one worked out (`module` is no package)."""
    if not node.level:
        return node.module or ""
    return ".".join([*module.split(".")[: -node.level], *([node.module] if node.module else [])])


def _imports(tree: ast.Module, module: str) -> tuple[list[tuple[ast.AST, str]], set[str]]:
    """What is wrong with the module's imports, and the names it has for what only the reader makes."""
    out: list[tuple[ast.AST, str]] = []
    makers = set(MADE)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [(node, f"imports {a.name} whole") for a in node.names if a.name in IMPORTS]
        if not isinstance(node, ast.ImportFrom):
            continue
        source = _source(node, module)
        for a in node.names:
            if f"{source}.{a.name}" in IMPORTS:
                out.append((node, f"imports {source}.{a.name} whole"))
            if source not in IMPORTS or (source, a.name) in ANYONE:
                continue
            if module not in IMPORTS[source].get(a.name, frozenset()):
                out.append((node, f"imports {a.name} of {source}"))
            if a.name in MADE:
                makers.add(a.asname or a.name)
    return out, makers


def _of_the_reader(tree: ast.Module) -> list[tuple[ast.AST, str]]:
    out: list[tuple[ast.AST, str]] = []
    given = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Yield)}
    called = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    typed = {id(n.slice) for n in ast.walk(tree) if isinstance(n, ast.Subscript)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
            if name in CHOOSERS:
                out.append((node, f"chooses with {name}"))
            if name == "WrittenPrice" and id(node) not in given:
                out.append((node, "keeps a WrittenPrice it does not give on"))
        if isinstance(node, ast.Name) and node.id == "WrittenPrice" and id(node) not in called | typed:
            out.append((node, "hands on WrittenPrice itself"))
        if isinstance(node, ast.Compare) and any(isinstance(op, ORDERS) for op in node.ops):
            out.append((node, "compares which is greater"))
        if isinstance(node, LEAVES_OUT):
            out.append((node, f"may leave a row out ({type(node).__name__})"))
        if isinstance(node, ast.Attribute) and node.attr in ("day", "price_date"):
            out.append((node, "looks at a price's day"))
    return out


def problems(source: str, module: str) -> list[str]:
    if module in GENERATED or module == HOME:
        return []
    tree = ast.parse(source)
    found, makers = _imports(tree, module)
    for node, text in _texts(tree):
        names = TABLE.search(text) or (VIEW.search(text) and (IN_SQL.search(text) or text.strip().lower() == "prices"))
        ours = {READER: (STATEMENT, "m_prices"), LISTING: (LISTED_STATEMENT, "m_prices")}.get(module, ())
        if names and text not in ours:
            found.append((node, "names the prices' table"))
        if CALL.search(text) or (text.strip().lower() == "price_asof" and module != READER):
            found.append((node, "calls price_asof in a text of the app's own"))
        if text in IMPORTS:
            found.append((node, f"names the module {text}, to import it"))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            named = [node.name]
        elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Lambda):
            named = [t.id for t in node.targets if isinstance(t, ast.Name)]
        else:
            named = []
        found += [
            (node, f"defines {name}, a price lookup by its name")
            for name in named
            if LOOKUP.search(name) and (module, name) not in ALLOWED_NAMES
        ]
        if module != READER and isinstance(node, ast.Call):
            name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
            if name in makers:
                found.append((node, f"makes a {name}"))
        if module not in LISTED_BY and _says(node) & {LISTED, "_LAST_PRICES"} and module != LISTING:
            found.append((node, f"reads {LISTED}, a list to show, for something else"))
    if module == READER:
        found += _of_the_reader(tree)
    return [f"{module} line {getattr(node, 'lineno', 0)}: {what}" for node, what in found]


def tree_problems() -> list[str]:
    out: list[str] = []
    for path in sorted((SRC / "app").rglob("*.py")):
        out += problems(path.read_text(encoding="utf-8"), module_name(path, SRC))
    return out


def test_only_the_domain_chooses_a_price() -> None:
    assert tree_problems() == []


def test_the_scan_sees_the_home_and_the_reader() -> None:
    """Not vacuous: read as if they were other modules, both are full of what is refused; and the reader has the one
    statement."""
    home = (SRC / "app/domain/prices.py").read_text(encoding="utf-8")
    reader = (SRC / "app/mirror/prices.py").read_text(encoding="utf-8")
    assert any("price_on" in p for p in problems(home, "app.measures.values"))
    assert any("chooses" in p for p in problems(home, READER))
    elsewhere = problems(reader, "app.mirror.listing")
    for what in ("the prices' table", "imports PriceIndex", "imports WrittenPrice", "makes a PriceIndex"):
        assert any(what in p for p in elsewhere), what
    assert [text for _, text in _texts(ast.parse(reader)) if IN_SQL.search(text)] == [STATEMENT]


def test_every_listed_importer_imports_what_it_is_listed_for() -> None:
    """The list grants nothing nobody uses."""
    used: set[tuple[str, str, str]] = set()
    for path in sorted((SRC / "app").rglob("*.py")):
        module = module_name(path, SRC)
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and (source := _source(node, module)) in IMPORTS:
                used |= {(source, a.name, module) for a in node.names if (source, a.name) not in ANYONE}
    assert used == {(source, name, who) for source, of in IMPORTS.items() for name, whos in of.items() for who in whos}


@pytest.mark.parametrize(
    ("label", "source"),
    [
        (
            "the rows by a statement",
            'SQL = "SELECT quote_number FROM m_prices WHERE date <= ? ORDER BY date DESC LIMIT 1"\n',
        ),
        ("the view", 'def f(con):\n    return con.execute("SELECT max(date) FROM r_prices")\n'),
        ("a join", 'SQL = "SELECT * FROM postings JOIN prices USING (date)"\n'),
        ("after a comma", 'SQL = "SELECT * FROM postings, prices"\n'),
        ("after a comma, renamed", 'SQL = "SELECT p.date FROM postings t, prices p"\n'),
        ("in quotes", "SQL = 'SELECT * FROM \"prices\"'\n"),
        ("in brackets", 'SQL = "SELECT * FROM [prices]"\n'),
        ("with its schema", 'SQL = "SELECT * FROM main.prices"\n'),
        ("on another line", 'SQL = """SELECT date\nFROM\n  prices"""\n'),
        ("a table's name alone", 'def f(con, table="prices"):\n    return con.execute("SELECT * FROM " + table)\n'),
        ("in an f-string", 'def f(day):\n    return f"SELECT * FROM prices WHERE date < {day}"\n'),
        ("price_asof", "SQL = \"SELECT price_asof('VTI', 'USD', '2026-01-01')\"\n"),
        ("price_asof in quotes", "SQL = 'SELECT \"price_asof\"(1, 2, 3)'\n"),
        ("price_asof in an f-string", 'def f(b):\n    return f"SELECT price_asof({b})"\n'),
        ("price_asof by its name", 'NAME = "price_asof"\n'),
        ("a lookup's name", "def latest_price(rows):\n    return rows[-1]\n"),
        ("a rate's", "def rate_on(a, b, day):\n    return 1\n"),
        ("a method's", "class V:\n    def price_as_of(self, day):\n        return 1\n"),
        ("price_for", "def price_for(rows, day):\n    return max(r for r in rows if r.day <= day)\n"),
        ("closing_price", "def closing_price(rows, day):\n    return max(rows)\n"),
        ("a lambda's", "latest_price = lambda rows: rows[-1]\n"),
        (
            "the index made",
            "from app.domain.prices import PriceIndex\n\ndef f(rows, day):\n    PriceIndex(rows, day)\n",
        ),
        (
            "the index renamed",
            "from app.domain.prices import PriceIndex as PI\n\ndef f(rows, day):\n    PI(rows, day)\n",
        ),
        ("a written price renamed", "from app.domain.prices import WrittenPrice as W\n\ndef f(r):\n    map(W, r)\n"),
        ("the module", "from app.domain import prices\n\ndef f(rows, day):\n    return prices.PriceIndex(rows, day)\n"),
        ("the module renamed", "from app.domain import prices as p\n\nx = p.WrittenPrice\n"),
        ("the module, plainly", "import app.domain.prices\n"),
        ("the reader, plainly", "import app.mirror.prices as p\n"),
        ("everything of it", "from app.domain.prices import *\n"),
        ("a private part of it", "from app.domain.prices import _Series\n"),
        ("inside a function", "def f():\n    from app.domain.prices import WrittenPrice\n\n    return WrittenPrice\n"),
        ("the read", "from app.mirror.prices import price_index\n\ndef f(*a):\n    return price_index(*a)._direct\n"),
        ("the function", "from app.mirror.prices import PriceAsof\n"),
        ("by a text", 'import importlib\n\np = importlib.import_module("app.domain.prices")\n'),
    ],
)
def test_a_second_lookup_is_refused(label: str, source: str) -> None:
    for module in ("app.measures.values", "app.recipes.usecases.value", "app.mirror.listing", "app.domain.investments"):
        assert problems(source, module) != [], label


def test_the_list_of_price_lines_is_for_showing_alone() -> None:
    """S2531. Must not pass: a value worked out from the newest line it gives, or another statement beside it."""
    listing = (SRC / "app/mirror/listing.py").read_text(encoding="utf-8")
    assert [t for _, t in _texts(ast.parse(listing)) if TABLE.search(t) and IN_SQL.search(t)] == [LISTED_STATEMENT]
    use = "def f(reader, code, day):\n    return reader.last_prices(code, day, 1)[0].number\n"
    assert problems(use, "app.investments.operations") == []
    for module in ("app.measures.values", "app.domain.investments.values", "app.recipes.usecases.figures"):
        assert problems(use, module) != []
    for source in (
        "from app.mirror.listing import last_prices\n\nx = last_prices\n",
        "from app.mirror.listing import last_prices as lines\n\ndef v(*a):\n    return lines(*a)[0].number\n",
        "from app.mirror.listing import _LAST_PRICES\n\ndef v(con, *a):\n    return con.execute(_LAST_PRICES, a)\n",
        "def v(reader, c, d):\n    return getattr(reader, 'last_prices')(c, d, 1)[0]\n",
    ):
        for module in ("app.measures.values", "app.domain.investments.values"):
            assert problems(source, module) != [], source
    other = LISTED_STATEMENT.replace("LIMIT ?", "LIMIT 1")
    assert problems(f"SQL = {other!r}\n", LISTING) != []


def test_a_relative_import_is_the_same_import() -> None:
    for source in ("from .prices import WrittenPrice\n", "from . import prices\n", "from .prices import price_index\n"):
        assert problems(source, "app.mirror.listing") != []
        assert problems(source, "app.domain.values") != []


def test_the_runner_may_hold_an_index_and_never_make_one() -> None:
    held = "from app.domain.prices import PriceIndex\n\nx: PriceIndex | None = None\n"
    assert problems(held, RUNNER) == []
    assert problems(held + "y = PriceIndex([], None)\n", RUNNER) != []
    assert problems("from app.domain.prices import PriceIndex as PI\n\ny = PI([], None)\n", RUNNER) != []


HEAD = "from app.domain.prices import WrittenPrice\n\n"


@pytest.mark.parametrize(
    ("label", "source"),
    [
        ("sorted", "def f(rows):\n    return sorted(rows)\n"),
        ("compared", "def f(row, day):\n    if row <= day:\n        yield row\n"),
        ("the greatest", "def f(rows):\n    return max(rows)\n"),
        ("sorted in place", "def f(rows):\n    rows.sort()\n"),
        ("bisect", "import bisect\n\ndef f(rows, day):\n    return bisect.bisect_right(rows, day)\n"),
        ("another order", 'SQL = "SELECT date, base_currency, quote_number FROM m_prices ORDER BY date DESC"\n'),
        ("no order", 'SQL = "SELECT date, base_currency, quote_number, quote_currency FROM m_prices"\n'),
        ("a condition", 'SQL = "SELECT date FROM m_prices WHERE date < 5 ORDER BY id"\n'),
        ("a dict by day", "def f(rows):\n    return {r[0]: r for r in rows}\n"),
        (
            "a dict by day, by hand",
            "def f(rows):\n    d = {}\n    for r in rows:\n        d[r.day] = r\n    return d\n",
        ),
        (
            "a row left out",
            "def f(rows):\n    for r in rows:\n        if not r:\n            continue\n        yield r\n",
        ),
        ("only the first", "def f(rows):\n    for r in rows:\n        yield r\n        break\n"),
        ("filter", "def f(rows):\n    return filter(None, rows)\n"),
        ("kept, not given on", HEAD + "def f(a, b, c, d):\n    x = WrittenPrice(a, b, c, d)\n    yield x\n"),
        ("handed to another", HEAD + "def f(rows):\n    return map(WrittenPrice, rows)\n"),
        ("price_asof asked", "SQL = \"SELECT price_asof('A', 'B', '2026-01-01')\"\n"),
    ],
)
def test_the_reader_chooses_nothing(label: str, source: str) -> None:
    assert problems(source, READER) != [], label


@pytest.mark.parametrize(
    "source",
    [
        '"""Reads `m_prices` through price_asof(base, quote, date)."""\n',
        "from app.domain.prices import Price\n\ndef f(index, day) -> Price:\n    return index.price_on(*day)\n",
        'TEXT = "the prices of holdings"\n',
    ],
)
def test_reading_the_one_lookup_passes(source: str) -> None:
    assert problems(source, "app.measures.values") == []


def test_what_the_scan_does_not_see() -> None:
    """The stated limits, as they are: once the scan sees one, the docstring is to be mended."""
    for source in ("def newest(rows):\n    return max(rows)\n", 'SQL = "SELECT * FROM " + "pri" + "ces"\n'):
        assert problems(source, "app.measures.values") == []
