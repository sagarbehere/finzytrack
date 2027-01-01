"""The build's schema-only database and SQL prepared on it under the QueryRunner's confinement (B-core B.2 "The build's
schema", B.3 stage 6, B.5; [RR-F1]; S2504, BC5b).

Spec: B.2: "one in-memory, schema-only SQLite database built from `contracts/mirror-ddl.sql` and the `r_*` and 0.2.2
compatibility views, with no rows"; B.3 stage 6: "SQL prepared under the QueryRunner's authorizer, against the build's
schema-only database, without running (one statement, no PRAGMA or ATTACH, a `steps.<id>` read only if listed in
`inputs`)"; B.5: our code attaches one in-memory schema named `steps` before the confinement. BL-2507 as settled for
S2504 (option (a)): a statement that reads a step is not prepared here, since its columns are known only when the run
makes its frame. Each refusal sits beside what must pass (EP-29).
"""

from __future__ import annotations

import re
import sqlite3
import time
from pathlib import Path
from typing import Any

import pytest

from app.mirror import query, schema_only
from app.mirror.query import QueryLimits, QueryRefused, QueryRunner, UserSql
from app.mirror.schema_only import Mistake, Passed, Refused, SchemaOnly, Unchecked, starts_a_select
from tests.mirror.query_support import REFUSED
from tests.mirror.support import make_mirror

pytestmark = [pytest.mark.inv("INV-09"), pytest.mark.cap("CAP-DASH-VALIDATION")]

DDL = Path(__file__).resolve().parents[3] / "contracts" / "mirror-ddl.sql"


def prepare(sql: str, inputs: tuple[str, ...] = ()) -> object:
    with SchemaOnly() as db:
        return db.prepare(UserSql(sql), inputs)


# ---------------------------------------------------------------- the database


def test_the_database_holds_exactly_the_builds_tables_and_views_and_no_rows() -> None:
    """The oracle is the contract file itself: every `CREATE TABLE` and `CREATE VIEW` it states."""
    text = DDL.read_text(encoding="utf-8")
    stated = {(m[1].lower(), m[2]) for m in re.finditer(r"^CREATE (TABLE|VIEW) (\w+)", text, re.MULTILINE)}
    assert len(stated) == 59  # 22 tables, 37 views (the `r_*` and the 0.2.2 compatibility views)
    with SchemaOnly() as db:
        con = db._con  # pyright: ignore[reportPrivateUsage]
        assert con is not None
        con.set_authorizer(None)
        objects = set(con.execute("SELECT type, name FROM main.sqlite_schema WHERE type IN ('table', 'view')"))
        assert objects == stated
        for kind, name in stated:
            if kind == "table":
                assert con.execute(f'SELECT count(*) FROM "{name}"').fetchone() == (0,)  # noqa: S608 (the DDL's names)
        assert con.execute("PRAGMA query_only").fetchone() == (1,)
        # the runner's own confinement (`query.confine`): no further ATTACH, the runner's value and column limits
        assert con.getlimit(sqlite3.SQLITE_LIMIT_ATTACHED) == 0
        assert con.getlimit(sqlite3.SQLITE_LIMIT_LENGTH) == QueryLimits().max_value_bytes
        assert con.getlimit(sqlite3.SQLITE_LIMIT_COLUMN) == QueryLimits().max_columns
        assert con.execute("PRAGMA temp_store").fetchone() == (2,)  # MEMORY
        assert [n for _, n, _ in con.execute("PRAGMA database_list")] == ["main", "steps"]
        assert con.execute("SELECT count(*) FROM steps.sqlite_schema").fetchone() == (0,)


def test_the_generated_ddl_is_the_contract_file() -> None:
    from app.mirror.ddl_gen import DDL as GENERATED

    assert DDL.read_text(encoding="utf-8") == GENERATED


def test_each_check_builds_its_own_database_and_keeps_nothing() -> None:
    """INV-10/INV-11: nothing is kept for the process; a closed database refuses to be used."""
    with SchemaOnly() as first:
        assert isinstance(first.prepare(UserSql("SELECT 1"), ()), Passed)
    with pytest.raises(sqlite3.ProgrammingError):
        first.prepare(UserSql("SELECT 1"), ())
    with SchemaOnly() as second:
        assert isinstance(second.prepare(UserSql("SELECT 1"), ()), Passed)


# ---------------------------------------------------------------- what prepares


@pytest.mark.parametrize(
    "sql",
    [
        # B.1's example, over a 0.2.2 compatibility view
        "SELECT currency, SUM(CAST(amount AS REAL)) * -1 AS amount FROM postings p"
        " WHERE account_type = 'Income' AND year = :year GROUP BY currency",
        "SELECT account, amount FROM r_postings WHERE transaction_date >= :from",
        "SELECT * FROM r_accounts",
        "SELECT count(*) FROM m_postings",
        "WITH c AS (SELECT 1 AS x) SELECT count(*) FROM c",
        "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n) SELECT x FROM n",
        "SELECT currency, dsum(amount) FROM r_postings GROUP BY currency",
        "SELECT price_asof('USD', 'EUR', '2026-01-01')",
        "SELECT value FROM json_each('[1, 2]')",
        "SELECT name FROM sqlite_schema",
        "SELECT 1; ",
        "SELECT 1; -- done",
        "  /* a comment */ select 1",
        "-- a comment\n\f\r\tWITH x AS (SELECT 1) SELECT * FROM x",
        "/* one */ /* two */ SELECT 1",
        "SELECT(1)",
        "VALUES (1), (2)",
        "SELECT * FROM postings",  # every 0.2.2 name is served
        "SELECT * FROM r_ledger_profile",
    ],
)
def test_sql_over_the_ledgers_views_prepares(sql: str) -> None:
    assert isinstance(prepare(sql), Passed)


# ---------------------------------------------------------------- what is refused: the runner's own corpus


@pytest.mark.parametrize("template", REFUSED)
def test_every_statement_the_runner_refuses_is_refused_here_too(template: str, tmp_path: Path) -> None:
    """One confinement, two uses: each statement of the runner's refusal corpus (tests/mirror/test_query.py) is refused
    by both, never prepared here."""
    sql = template.format(dir=tmp_path)
    mirror = make_mirror(tmp_path / "mirror.db")
    ran = QueryRunner(str(mirror)).run_user_sql(UserSql(sql))
    assert isinstance(ran, QueryRefused), ran
    assert isinstance(prepare(sql), Refused), sql
    assert sorted(p.name for p in tmp_path.iterdir()) == ["mirror.db"]  # nothing written beside it


@pytest.mark.parametrize(
    ("sql", "what"),
    [
        ("PRAGMA table_info(m_postings)", "PRAGMA"),
        ("ATTACH DATABASE ':memory:' AS other", "ATTACH"),
        ("SELECT load_extension('x')", "the function load_extension"),
        ("SELECT * FROM pragma_table_info('m_postings')", "reading pragma_table_info"),
        ("SELECT 1; SELECT 2", "a second statement"),
        ("VACUUM", "it is not a SELECT"),
        ("-- only a comment", "it is not a SELECT"),
        ("   ", "there is no statement"),
        ("SELECT * FROM temp.sqlite_master", "reading sqlite_temp_master"),
        ("DELETE FROM m_meta", "changing the database"),
        # the authorizer sees only the inner SELECT; the runner refuses it when it runs (its ATTACH)
        ("VACUUM INTO (SELECT 'x')", "it is not a SELECT"),
        ("EXPLAIN SELECT 1", "it is not a SELECT"),
        ("EXPLAIN QUERY PLAN SELECT * FROM r_postings", "it is not a SELECT"),
        ("/* SELECT */ VACUUM", "it is not a SELECT"),
        ("-- SELECT\nVACUUM", "it is not a SELECT"),
    ],
)
def test_a_refusal_says_what_was_refused(sql: str, what: str) -> None:
    assert prepare(sql) == Refused(what)


@pytest.mark.parametrize(
    ("sql", "starts"),
    [
        ("SELECT 1", True),
        ("select 1", True),
        ("WITH x AS (SELECT 1) SELECT 1", True),
        ("VALUES (1)", True),
        ("  \t\n\f\r-- c\n/* d */SELECT 1", True),
        ("/* unterminated", False),
        ("-- only", False),
        ("\vSELECT 1", False),  # not SQLite's space: SQLite refuses the character too
        ("SELECTED", False),
        ("SELECT_1", False),
        ("SELECT$", False),
        ("SELECTé", False),
        ("VACUUM", False),
        ("EXPLAIN SELECT 1", False),
        ("(SELECT 1)", False),
        ("", False),
    ],
)
def test_a_select_starts_with_one_of_sqlites_three_words(sql: str, starts: bool) -> None:
    assert starts_a_select(sql) is starts


def test_the_first_word_is_found_in_linear_time() -> None:
    """Timed at the runner's length limit by ratio: 64 times the comments take well under 640 times the time."""

    def took(n: int) -> float:
        text = "/**/" * n + "-- x\n" * n
        best = float("inf")
        for _ in range(3):
            started = time.perf_counter()
            assert not starts_a_select(text)
            best = min(best, time.perf_counter() - started)
        return best

    assert took(64 * 200) < 640 * max(took(200), 1e-6)


def test_a_statement_past_the_runners_length_limit_is_refused() -> None:
    long = "SELECT 1" + " " * 100_000
    out = prepare(long)
    assert isinstance(out, Refused)
    assert out.what == "it is longer than 100000 bytes"
    assert isinstance(prepare("SELECT 1" + " " * (100_000 - 8)), Passed)  # at the limit


def test_the_length_limit_counts_bytes_not_characters() -> None:
    """V1-F3: the runner's limit is in UTF-8 bytes; a text of two-byte letters passes it at half as many characters."""
    over = "SELECT '" + "\u00e9" * 50_000 + "'"  # 50,009 characters, 100,009 bytes
    assert prepare(over) == Refused("it is longer than 100000 bytes")
    assert isinstance(prepare("SELECT '" + "\u00e9" * 49_995 + "'"), Passed)  # 99,999 bytes


def test_a_character_that_is_not_valid_text_is_a_mistake_never_an_exception() -> None:
    """RT-L3: a lone surrogate (JSON's escaped `\\ud800` gives one) cannot be UTF-8; the runner calls it invalid."""
    assert prepare("SELECT '\ud800'") == Mistake("it has a character that is not valid text")
    assert isinstance(prepare("SELECT '\U0001f600'"), Passed)  # a character past U+FFFF is valid text


@pytest.mark.parametrize("sql", ["SELECT ?", "SELECT ?5", "SELECT :1", "SELECT :a, ?", "SELECT :a, ?2", "SELECT $1"])
def test_a_parameter_with_no_name_is_refused_in_plain_words(sql: str) -> None:
    """RT-L2: a recipe binds its parameters by name (`:name`, B.1); a number or `?` is no name. Python's own message
    spoke of dictionaries."""
    assert prepare(sql) == Refused("a parameter with no name (?, ?1 or :1)")


@pytest.mark.parametrize("sql", ["SELECT :a", "SELECT :a1, @b, $c", "SELECT :_x", "SELECT 1 WHERE '?' = ':1'"])
def test_a_named_parameter_passes(sql: str) -> None:
    assert isinstance(prepare(sql), Passed)


# ---------------------------------------------------------------- SQLite's mistakes


@pytest.mark.parametrize(
    ("sql", "reason"),
    [
        ("SELEC 1", 'near "SELEC": syntax error'),
        ("SELECT * FROM nope", "no such table: nope"),
        ("SELECT nope FROM r_postings", "no such column: nope"),
        ("SELECT nothing_here(1)", "no such function: nothing_here"),
        ("SELECT dsum(1, 2) FROM r_postings", "wrong number of arguments to function dsum()"),
        ("SELECT price_asof('USD', 'EUR')", "wrong number of arguments to function price_asof()"),
        ("SELECT * FROM main.nope", "no such table: main.nope"),
        ("SELECT * FROM temp.nope", "no such table: temp.nope"),
    ],
)
def test_a_mistake_is_sqlites_own_words(sql: str, reason: str) -> None:
    assert prepare(sql) == Mistake(reason)


# ---------------------------------------------------------------- steps: never prepared here (BL-2507, option (a))


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM steps.main",
        'SELECT * FROM steps."by-month"',
        'SELECT * FROM STEPS."BY-MONTH"',
        "SELECT month FROM steps.main JOIN r_postings ON 1",
        "SELECT * FROM (SELECT * FROM steps.main)",
        "SELECT (SELECT count(*) FROM steps.main)",
        "SELECT * FROM main",  # a bare name: SQLite looks in the attached `steps` too, as the run's connection does
        "SELECT x FROM steps.main WHERE load_extension('x')",  # the run's confinement refuses it: B.5
    ],
)
def test_sql_that_reads_a_listed_step_is_left_to_the_run(sql: str) -> None:
    assert prepare(sql, ("main", "by-month")) == Unchecked("reads_step")


@pytest.mark.parametrize(
    ("sql", "inputs", "what"),
    [
        ("SELECT * FROM steps.other", ("main",), "reading steps.other, which is not in its inputs"),
        ("SELECT * FROM steps.main", (), "reading steps.main, which is not in its inputs"),
        ('SELECT * FROM steps."a.b"', ("a",), "reading steps.a.b, which is not in its inputs"),
    ],
)
def test_a_step_read_not_listed_in_inputs_is_refused(sql: str, inputs: tuple[str, ...], what: str) -> None:
    assert prepare(sql, inputs) == Refused(what)


def test_a_bare_name_that_is_no_input_is_sqlites_mistake() -> None:
    assert prepare("SELECT * FROM other", ("main",)) == Mistake("no such table: other")


def test_a_ledger_view_named_like_an_input_is_the_view() -> None:
    """SQLite looks in `main` first, in the run as here: the view is read, and prepared."""
    assert isinstance(prepare("SELECT account FROM postings", ("postings",)), Passed)
    assert prepare("SELECT nope FROM postings", ("postings",)) == Mistake("no such column: nope")


# ---------------------------------------------------------------- prepared, never run


def test_the_statement_never_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    """The helpers are stubs that are never called (they are what the statements call), and an endless statement returns
    at once."""
    calls: list[str] = []

    class Recorded:
        def step(self, *_: Any) -> None:
            calls.append("dsum")

        def finalize(self) -> int:
            calls.append("dsum")
            return 0

    monkeypatch.setattr(schema_only, "_Aggregate", Recorded)

    def scalar(*_: object) -> None:
        calls.append("price_asof")

    monkeypatch.setattr(schema_only, "_scalar", scalar)
    started = time.monotonic()
    for sql in (
        "SELECT price_asof('USD', 'EUR', '2026-01-01')",
        "SELECT dsum('1')",
        "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n) SELECT price_asof(x, x, x) FROM n",
        "SELECT dsum(x) FROM (WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n) SELECT x FROM n)",
        "SELECT 1 WHERE price_asof('USD', 'EUR', '2026-01-01') = 1 UNION ALL SELECT dsum('1') WHERE 1 = 1",
    ):
        assert isinstance(prepare(sql), Passed), sql
    assert time.monotonic() - started < 5
    assert calls == []


def test_a_statement_that_fails_when_it_runs_passes_here() -> None:
    """Each raises in its first step when run (shown on a plain connection), so a pass means no step of it ran."""
    for sql in ("SELECT abs(-9223372036854775808)", "SELECT json('x')", "SELECT 1 WHERE json_extract('x', '$') = 1"):
        con = sqlite3.connect(":memory:")
        try:
            with pytest.raises(sqlite3.OperationalError):
                con.execute(sql).fetchall()
        finally:
            con.close()
        assert prepare(sql) == Passed(UserSql(sql), ())


def test_sqlite_itself_reports_no_statement_started(monkeypatch: pytest.MonkeyPatch) -> None:
    """SQLite's own trace names each statement whose program starts to run. For the runner's refusal corpus, second
    statements and what passes, it names none; the same connection's trace does name a statement that runs."""
    real_open = schema_only._open  # pyright: ignore[reportPrivateUsage]
    texts = (
        *REFUSED,
        "SELECT 1",
        "SELECT 1; -- done",
        "VALUES (1)",
        "SELECT 1; SELECT 2",
        "; SELECT 1",
        "EXPLAIN SELECT 1",
    )
    for sql in texts:
        started: list[str] = []
        con = real_open()
        monkeypatch.setattr(schema_only, "_open", lambda con=con: con)
        with SchemaOnly() as db:
            con.set_trace_callback(started.append)
            db.prepare(UserSql(sql), ())
            assert started == [], sql
            con.set_authorizer(None)
            con.execute("SELECT 2")
            assert started == ["SELECT 2"]


@pytest.mark.parametrize(
    "sql",
    [
        "EXPLAIN SELECT 1",
        "explain select 1",
        "/* c */ EXPLAIN QUERY PLAN SELECT 1",
        "QUERY PLAN SELECT 1",
        "\ufeffSELECT 1",
    ],
)
def test_an_explain_of_its_own_and_a_byte_order_mark_are_not_a_select(sql: str) -> None:
    """BL-2510: our own `EXPLAIN` in front changes neither answer, and `QUERY PLAN …` does not complete it to a pass."""
    assert prepare(sql) == Refused("it is not a SELECT")
    assert not isinstance(prepare("\ufeffEXPLAIN SELECT 1"), Passed)


@pytest.mark.parametrize(
    ("sql", "params"),
    [
        (
            'SELECT \':no\', :yes /* :c */, "@d" -- $e\n FROM (SELECT 1 AS "@d", 2 AS year) WHERE year = @y',
            ("yes", "y"),
        ),
        ("SELECT :a, @a, $a, :b, :a", ("a", "b")),
        ("SELECT account FROM postings WHERE year = :y UNION ALL SELECT :last", ("y", "last")),
        ("WITH c AS (SELECT :unread) SELECT 1", ("unread",)),
        ("SELECT :Year, :year", ("Year", "year")),
        ("SELECT 1", ()),
    ],
)
def test_the_parameters_are_the_names_sqlite_asks_for(sql: str, params: tuple[str, ...]) -> None:
    """Never a reading of the text: a name in a string, a quoted name or a comment is none."""
    assert prepare(sql) == Passed(UserSql(sql), params)


def test_parameters_are_bound_as_null_whatever_their_names() -> None:
    assert isinstance(prepare("SELECT :a, :b, :year FROM r_postings WHERE year = :year"), Passed)
    assert isinstance(prepare("SELECT @a, $b"), Passed)


# ---------------------------------------------------------------- memory


def test_a_lack_of_memory_while_preparing_is_unchecked_never_a_mistake(monkeypatch: pytest.MonkeyPatch) -> None:
    """In the check's own process (`prepare_apart`) SQLite's heap is the statement's alone: a statement that needs more
    than it is too costly to check here, which says nothing about whether it is right."""

    class Starved:
        def __init__(self, real: sqlite3.Connection) -> None:
            self.real = real

        def execute(self, sql: str, params: Any = ()) -> Any:
            if sql == "EXPLAIN SELECT 1":
                raise MemoryError
            return self.real.execute(sql, params)

        def __getattr__(self, name: str) -> Any:
            return getattr(self.real, name)

    real_open = schema_only._open  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(schema_only, "_open", lambda: Starved(real_open()))
    assert prepare("SELECT 1") == Unchecked("needs_memory")
    assert isinstance(prepare("SELECT 2"), Passed)


CTE_COUNT = (
    "WITH c AS (SELECT 1) SELECT count(*) FROM c"  # a no-column read of a bare name: the guard asks the resolver
)


def test_a_lack_of_memory_in_the_resolver_is_that_statements_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    """V1-F2: the resolver's fail-closed answer after a lack of memory is never kept for the next statement of the same
    check (one resolver per statement)."""
    real = query.Resolver._ask  # pyright: ignore[reportPrivateUsage]
    starved = {"on": True}

    def ask(self: query.Resolver, name: str) -> bool:
        if starved["on"]:
            raise MemoryError
        return real(self, name)

    monkeypatch.setattr(query.Resolver, "_ask", ask)
    with SchemaOnly() as db:
        assert db.prepare(UserSql(CTE_COUNT), ()) == Unchecked("needs_memory")
        starved["on"] = False  # the next statement of the same check
        assert isinstance(db.prepare(UserSql(CTE_COUNT), ()), Passed)
        assert db.prepare(UserSql("SELECT count(*) FROM dbstat"), ()) == Refused("reading dbstat")


def test_a_lack_of_memory_while_building_the_database_leaves_every_statement_unchecked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def starved() -> sqlite3.Connection:
        raise MemoryError

    monkeypatch.setattr(schema_only, "_open", starved)
    with SchemaOnly() as db:
        assert db.prepare(UserSql("SELECT 1"), ()) == Unchecked("not_checked")
        assert db.prepare(UserSql("PRAGMA x"), ()) == Unchecked("not_checked")
