"""ADR-0016: one hardened `QueryRunner` for every user query, and no second query path (L1-10; S0103).

@regression-guard (S0103: `next` already meets the rule since S0052; this pins it). The import contract
`one-sqlite-home` keeps `sqlite3` inside `app.mirror`. This file holds what an import contract cannot see:

- every SQL statement executed anywhere in `app` (`execute`, `executemany`, `executescript`, on any object) is a
  text constant of ours (a literal, or a module-level name bound to one, `LiteralString` by convention), except the
  reviewed sites in `SQL_SITES`; the one site that runs SQL a user wrote is `QueryRunner.run_user_sql`, and the one
  that prepares it without running it is `SchemaOnly.prepare` (S2504: the checker's stage 6, on the build's
  schema-only database, under the runner's own `confine`);
- every SQLite connection is opened at a reviewed site (`CONNECT_SITES`): the checked read-only open of the mirror
  (`files.open_mirror`, used by the reader and the runner), the runner's empty in-memory resolver and `printf`, and the
  checker's in-memory schema-only database. The opener is
  `sqlite3.connect` or `sqlite3.Connection` under any import spelling, called or bound to another name (a name in an
  annotation opens nothing);
- every other entry point of a connection (a function, collation or authorizer registered, a limit or extension
  loading changed, a backup, serialize or blob) is at a reviewed site (`ENTRY_SITES`); a method reached by its name
  (`getattr(con, "execute")`, `methodcaller`) counts as SQL that is not ours.

Stated limits (S0103 round 1, verifier F4), each mitigated by the `one-sqlite-home` contract (no `sqlite3` import
outside `app.mirror`, so no other package can open a connection): a module-level constant imported from the package
by an upper-case name is taken as ours without reading it; a connection reached through `getattr` with a name that
is not a constant, or an opener reached through `importlib`, is not seen.

Default-deny: an unreviewed site fails, and so does a reviewed site that is gone. The runner's own guards (the
authorizer, the limits, the time limit, the row and result caps) are tested in `tests/mirror/test_query.py`.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass

import pytest

from tests.architecture.loop_calls import SRC, module_name

EXECUTE = frozenset({"execute", "executemany", "executescript"})
ENTRY_POINTS = frozenset(
    {
        "create_function", "create_aggregate", "create_window_function", "create_collation", "set_authorizer",
        "set_progress_handler", "set_trace_callback", "enable_load_extension", "load_extension", "setlimit",
        "backup", "serialize", "deserialize", "blobopen", "iterdump",
    }
)  # fmt: skip
"""Connection methods that register code SQL runs, change the confinement, or read or write a database other than
by a statement (S0103 round 1, verifier F4)."""
OPENERS = frozenset({"connect", "Connection"})

SQL_SITES: dict[tuple[str, str], str] = {
    (
        "app.mirror.query",
        "QueryRunner.run_user_sql",
    ): "THE user query: `sql: UserSql`, run on a confined connection (ADR-0016)",
    ("app.mirror.query", "Resolver._ask"): (
        "a quoted name prepared on an empty in-memory connection, to ask SQLite whether it resolves (never the mirror)"
    ),
    ("app.mirror.query", "Printf.__call__"): (
        "SQLite's own `printf` asked on an empty in-memory connection, every argument bound (S2514; never the mirror)"
    ),
    ("app.mirror.query", "Printf._too_long"): "the same call once more, to ask whether its answer was too long",
    ("app.mirror.query", "confine"): "`PRAGMA hard_heap_limit` with an int of the configured limits",
    ("app.mirror.schema_only", "SchemaOnly.prepare"): (
        "a recipe's SQL (`sql: UserSql`) prepared on the in-memory schema-only database under the runner's own"
        " `confine` as `EXPLAIN <sql>`: SQLite lists its program and never runs it (S2504, S2512, B.3 stage 6)"
    ),
    ("app.mirror.listing", "_run"): (
        "the list reads' one execute (S0231): SQL assembled only from `listing`'s fixed fragments by the filters set,"
        " every value a bound parameter (shared-layer §5: bound parameters only)"
    ),
}
"""(module, function) -> why its SQL that is not a constant of ours is safe."""

CONNECT_SITES: dict[tuple[str, str], str] = {
    ("app.mirror.files", "open_mirror"): "the checked read-only open of a pinned generation, `query_only` set",
    ("app.mirror.query", "Resolver._ask"): "an empty in-memory database: no file",
    ("app.mirror.query", "Printf.__init__"): "an empty in-memory database: no file",
    ("app.mirror.schema_only", "_open"): "the schema-only database: in memory, built from the build's DDL, no file",
}

ENTRY_SITES: dict[tuple[str, str], str] = {
    ("app.mirror.query", "confine"): "the confinement itself: the limits and the authorizer of `confine`",
    ("app.mirror.query", "Resolver._ask"): "the resolver's recording authorizer, on its empty in-memory connection",
    ("app.mirror.query", "QueryRunner.run_user_sql"): "the time limit's progress handler (L1-10)",
    ("app.mirror.query", "Printf.__init__"): "the length limit of its empty in-memory connection",
    (
        "app.mirror.query",
        "Printf._too_long",
    ): "its length limit lifted for one more call, after which the statement ends",
    ("app.mirror.query", "register_printf"): (
        "`printf` and `format` that raise where SQLite's give NULL for a text that is too long, before the confinement"
    ),
    ("app.mirror.prices", "register_price_asof"): (
        "`price_asof`, which only computes from the generation's prices (S2527), before the confinement"
    ),
    ("app.mirror.prices", "price_index"): "the statement's own time limit on the app's read of the prices",
    ("app.mirror.schema_only", "_open"): "the helpers' stubs, never called (`HELPERS`), before the confinement",
    ("app.mirror.schema_only", "SchemaOnly.prepare"): (
        "each statement's own guard, the runner's `Guard` with a resolver of its own, replacing the last one"
    ),
}


@dataclass(frozen=True, slots=True)
class Found:
    module: str
    function: str
    kind: str  # "sql", "connect" or "entry"
    line: int


def _constants(tree: ast.Module) -> set[str]:
    out: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Assign):
            value, targets = node.value, list(node.targets)
        elif isinstance(node, ast.AnnAssign):
            value, targets = node.value, [node.target]
        else:
            value, targets = None, []
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            out.update(t.id for t in targets if isinstance(t, ast.Name))
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("app."):
            out.update(a.asname or a.name for a in node.names if a.name.isupper())
    return out


def _constant_sql(arg: ast.expr, constants: set[str]) -> bool:
    return (isinstance(arg, ast.Constant) and isinstance(arg.value, str)) or (
        isinstance(arg, ast.Name) and arg.id in constants
    )


def _connect_names(tree: ast.Module) -> set[str]:
    """Local spellings of `sqlite3.connect` and `sqlite3.Connection`."""
    out = {f"sqlite3.{o}" for o in OPENERS}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "sqlite3":
            out.update(a.asname or a.name for a in node.names if a.name in OPENERS)
        if isinstance(node, ast.Import):
            out.update(f"{a.asname}.{o}" for a in node.names if a.name == "sqlite3" and a.asname for o in OPENERS)
    return out


def _annotations(tree: ast.Module) -> set[int]:
    """The nodes inside annotations: a type named there opens nothing."""
    out: set[int] = set()
    for node in ast.walk(tree):
        found: list[ast.expr | None] = []
        if isinstance(node, ast.arg | ast.AnnAssign):
            found.append(node.annotation)
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            found.append(node.returns)
        for ann in found:
            if ann is not None:
                out.update(id(n) for n in ast.walk(ann))
    return out


def scan(source: str, module: str) -> list[Found]:
    """Every statement run that is not a constant of ours (`sql`), every opener of a connection, called or bound to
    another name (`connect`), and every other entry point (`entry`), by the function it is in."""
    tree = ast.parse(source)
    constants = _constants(tree)
    connects = _connect_names(tree)
    typed = _annotations(tree)
    out: list[Found] = []

    def visit(node: ast.AST, scope: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                visit(child, f"{scope}.{child.name}" if scope else child.name)
                continue
            if isinstance(child, ast.Call):
                func = child.func
                if isinstance(func, ast.Attribute) and func.attr in EXECUTE:
                    if not child.args or not _constant_sql(child.args[0], constants):
                        out.append(Found(module, scope, "sql", child.lineno))
                elif isinstance(func, ast.Attribute) and func.attr in ENTRY_POINTS:
                    out.append(Found(module, scope, "entry", child.lineno))
                elif (
                    isinstance(func, ast.Name)
                    and func.id in ("getattr", "methodcaller", "attrgetter")
                    and any(
                        isinstance(a, ast.Constant) and a.value in EXECUTE | ENTRY_POINTS | OPENERS for a in child.args
                    )
                ):
                    out.append(Found(module, scope, "sql", child.lineno))  # a method reached by its name
            if (
                isinstance(child, ast.Name | ast.Attribute)
                and id(child) not in typed
                and ast.unparse(child) in connects
                and isinstance(child.ctx, ast.Load)
            ):
                out.append(Found(module, scope, "connect", child.lineno))  # called, or bound to another name
            visit(child, scope)

    visit(tree, "")
    return out


def problems(found: list[Found]) -> list[str]:
    out: list[str] = []
    whats = {"sql": "SQL that is not a constant of ours", "connect": "a SQLite connection", "entry": "an entry point"}
    for kind, sites in (("sql", SQL_SITES), ("connect", CONNECT_SITES), ("entry", ENTRY_SITES)):
        seen = {(f.module, f.function) for f in found if f.kind == kind}
        what = whats[kind]
        out.extend(
            f"{f.module}:{f.function} line {f.line}: {what} outside the reviewed sites"
            for f in found
            if f.kind == kind and (f.module, f.function) not in sites
        )
        out.extend(f"stale {kind} site: {m}:{fn}" for m, fn in sorted(sites.keys() - seen))
    return sorted(out)


def tree_findings() -> list[Found]:
    out: list[Found] = []
    for path in sorted((SRC / "app").rglob("*.py")):
        out.extend(scan(path.read_text(encoding="utf-8"), module_name(path, SRC)))
    return out


def test_only_the_runner_runs_sql_that_is_not_ours_and_connections_open_at_reviewed_sites() -> None:
    assert problems(tree_findings()) == []


def test_the_scan_sees_the_runners_user_query() -> None:
    assert any(
        (f.module, f.function, f.kind) == ("app.mirror.query", "QueryRunner.run_user_sql", "sql")
        for f in tree_findings()
    )


@pytest.mark.parametrize(
    ("source", "kind"),
    [
        ("def run(con, sql):\n    return con.execute(sql)\n", "sql"),
        ("def run(con, t):\n    return con.execute(f'SELECT * FROM {t}')\n", "sql"),
        ("def run(con, a):\n    return con.execute('SELECT ' + a)\n", "sql"),
        ("def run(cur, rows, sql):\n    cur.executemany(sql, rows)\n", "sql"),
        ("def run(con, script):\n    con.executescript(script)\n", "sql"),
        ("class R:\n    def read(self, q):\n        return self.con.execute(q.text)\n", "sql"),
        ("import sqlite3\n\ndef open_db(p):\n    return sqlite3.connect(p)\n", "connect"),
        ("from sqlite3 import connect\n\ndef open_db(p):\n    return connect(p)\n", "connect"),
        ("import sqlite3 as lite\n\ndef open_db(p):\n    return lite.connect(p)\n", "connect"),
        # S0103 round 1 (verifier F4)
        ("import sqlite3\n\ndef open_db(p):\n    return sqlite3.Connection(p)\n", "connect"),
        ("from sqlite3 import Connection\n\ndef open_db(p):\n    return Connection(p)\n", "connect"),
        ("def run(con, sql):\n    return getattr(con, 'execute')(sql)\n", "sql"),
        (
            "from operator import methodcaller\n\n"
            "def run(con, sql):\n    return methodcaller('executescript', sql)(con)\n",
            "sql",
        ),
        ("def run(con):\n    con.create_function('f', 1, eval)\n", "entry"),
        ("def run(con):\n    con.enable_load_extension(True)\n", "entry"),
        ("def run(con):\n    con.set_authorizer(None)\n", "entry"),
        ("def run(con, other):\n    con.backup(other)\n", "entry"),
        ("def run(con, data):\n    con.deserialize(data)\n", "entry"),
    ],
)
def test_a_second_query_path_is_refused(source: str, kind: str) -> None:
    found = scan(source, "app.api.planted")
    assert kind in [f.kind for f in found]
    assert problems(found + tree_findings()) != []


@pytest.mark.parametrize(
    "source",
    [
        "SQL = 'SELECT 1'\n\ndef run(con):\n    return con.execute(SQL)\n",
        "def run(con):\n    return con.execute('SELECT 2', (1,))\n",
        "from app.mirror.files import META_SQL\n\ndef run(con):\n    return con.execute(META_SQL)\n",
    ],
)
def test_constant_sql_of_ours_passes(source: str) -> None:
    assert scan(source, "app.mirror.planted") == []


def test_a_reviewed_site_that_is_gone_is_stale() -> None:
    found = [f for f in tree_findings() if f.function != "QueryRunner.run_user_sql"]
    assert "stale sql site: app.mirror.query:QueryRunner.run_user_sql" in problems(found)


def test_the_tree_is_scanned() -> None:
    """Not vacuous: the mirror's three modules are read."""
    names = {module_name(p, SRC) for p in (SRC / "app" / "mirror").rglob("*.py")}
    assert {"app.mirror.query", "app.mirror.reader", "app.mirror.files"} <= names


def test_a_module_level_alias_of_the_opener_is_found() -> None:
    """S0103 round 1 (verifier F4): `connect = sqlite3.connect` binds the opener at module level."""
    found = scan("import sqlite3\nconnect = sqlite3.connect\n\ndef o(p):\n    return connect(p)\n", "app.mirror.x")
    assert ("", "connect") in {(f.function, f.kind) for f in found}
    assert problems(found + tree_findings()) != []


def test_a_connection_named_in_an_annotation_opens_nothing() -> None:
    source = (
        "import sqlite3\n\nclass R:\n    con: sqlite3.Connection\n\n"
        "def f(c: sqlite3.Connection) -> sqlite3.Connection:\n    return c\n"
    )
    assert scan(source, "app.mirror.x") == []
