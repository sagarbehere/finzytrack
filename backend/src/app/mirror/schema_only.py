"""The build's schema-only database, and user SQL prepared on it under the QueryRunner's confinement, never run (B-core
B.2 "The build's schema", B.3 stage 6, B.5; [RR-F1]; S2504, BC5b).

**The database** is built from the build's own DDL (`contracts/mirror-ddl.sql`, carried as `ddl_gen.DDL`: the mirror's
tables, the `r_*` views and the 0.2.2 compatibility views), with no rows, in memory, once per check (`SchemaOnly` is a
context manager: a check opens it, prepares each statement, and closes it). It is built anew for each check, about a
millisecond, so nothing is kept for the process (INV-10, INV-11). So the checker reads no workspace and opens no mirror
(F1, F19): the same recipe is judged the same on every ledger. **The checker uses it only in a process of its own**
(`prepare_apart`): SQLite bounds no statement while it prepares, and its heap limit is process-wide.

**On it, in B.5's order**: the helpers `dsum(x)` and `price_asof(base, quote, date)` (ADR-0016, B.5) registered by
name and argument count as stubs that are never called (`HELPERS`; the run's `price_asof` is registered by the same
`register_price_asof`; the real `dsum`, BC7, registers from the same list, BL-2509). So a check says of `price_asof`
that it takes three values, and never judges them: a date that is none is found when the run calls it; `printf` and
`format` with as many values as a run gives them (`query.register_printf`), so a longer call is a mistake here;
one empty in-memory schema attached as `steps`; `query_only`; then the QueryRunner's own `confine` (the
authorizer allowlist over the database's own objects, `SQLITE_LIMIT_ATTACHED` = 0, the value and column limits,
`temp_store = MEMORY` under SQLite's hard heap limit).

**A statement is prepared whole and never run** (S2512, BL-2519): what SQLite is given is `EXPLAIN <the statement>`,
with no progress handler. SQLite then parses it all, resolves every name and shows every action to the authorizer in
what it keeps (a part it drops, the run drops too: B.3), makes its whole program, and answers with that program's
listing instead of running it: a function it calls is never called, an endless recursive CTE ends at once. Until S2512
a progress handler stopped the statement itself; SQLite also calls that handler inside its planner, so a statement
with a `WHERE` could be stopped before the rest of it was prepared, and read as passed. SQLite takes one `EXPLAIN`,
only at a statement's start, so the statement's text cannot undo it.

**A statement's outcome** (`prepare`): `Passed` when all of it prepares as one SELECT, with the names of the parameters
SQLite asks for; `Refused` when the confinement refuses it (the guard's first refusal, a second statement, a text past
the runner's length limit) or when it is not a SELECT: its first word, past SQLite's whitespace and comments, is not
`SELECT`, `WITH` or `VALUES` (`starts_a_select`; SQLite's grammar, and it only ever refuses; an `EXPLAIN` of the
statement's own and a text of comments alone are refused before they are prepared, since after our `EXPLAIN` SQLite
calls them syntax errors); `Mistake` with SQLite's own words for anything else SQLite refuses (syntax, an unknown table,
column or function, a wrong argument count); `Unchecked` when it cannot be judged here: it reads a step that its
`inputs` list (`reads_step`; BL-2507, option (a): a step's columns are known only when the run makes its frame, so such
a statement is judged by `dashboards.run {check_only}` inside the run's own confinement; SQLite stops at the first step
it cannot find, so any other refusal in the statement is found only then), SQLite's heap was used up while preparing it
(`needs_memory`: in `prepare_apart`'s process the heap is the statement's own), or the database could not be built
(`not_checked`). Text that is not valid Unicode (a lone surrogate) is a `Mistake`, as the runner calls it invalid; a
parameter with no name (`?`, `?5`, `:1`) is `Refused`: a recipe binds its parameters by name (B.1).

**Whether a statement reads a step** is SQLite's own answer, never a reading of the SQL's text: with the `steps` schema
empty, SQLite refuses a read of any step with "no such table", naming `steps.<x>` (as written) or a bare name (which
SQLite also looks for in an attached schema, as the run's connection does). That message is matched, as
`query.Resolver` matches it (SQLite gives no code of its own for it); its schema and name are folded to lower case in
ASCII, as SQLite folds names. A mismatch only moves a judgement: a statement that reads a step is never called
prepared, since no step table exists here. A `steps.<x>` read whose `x` the step's `inputs` do not list is refused
(B.3 stage 6); the first missing table SQLite names decides, so one statement gets one answer.

Parameters are bound as NULL whatever their names: a value never changes whether a statement prepares. Their names are
the ones SQLite asks for (`Passed.params`), never read from the text.

**The gate** (BL-2510, BL-2511): `Passed` holds the statement it judged, and a dashboard's run gives the QueryRunner
only a `Passed.sql`, from `prepare_apart`; any other outcome is an error on its widget and is never prepared in the
main process.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Collection
from dataclasses import dataclass
from types import TracebackType
from typing import Final, Literal, Self

from app.mirror.ddl_gen import DDL
from app.mirror.prices import PRICE_ASOF, register_price_asof
from app.mirror.query import Guard, QueryLimits, Resolver, UserSql, confine, printf_values, register_printf

__all__ = ["HELPERS", "Mistake", "Passed", "Prepared", "Refused", "SchemaOnly", "Unchecked", "Why", "starts_a_select"]

DSUM: Final = ("dsum", 1)
HELPERS: Final = (DSUM, PRICE_ASOF)
"""The SQL helpers user SQL may call (ADR-0016, B.5): `dsum(x)`, an aggregate, and `price_asof(base, quote, date)`."""
ATTACH_STEPS: Final = "ATTACH DATABASE ':memory:' AS steps"
QUERY_ONLY: Final = "PRAGMA query_only = ON"
OBJECTS_SQL: Final = "SELECT name FROM main.sqlite_schema WHERE type IN ('table', 'view')"
NO_SUCH_TABLE: Final = "no such table: "
SECOND_STATEMENT: Final = "You can only execute one statement at a time."
"""Python's sqlite3 refuses a second statement with this text before running anything (and with no SQLite code)."""
STEPS: Final = "steps"
NOT_A_SELECT: Final = "it is not a SELECT"
NO_NAME: Final = "a parameter with no name (?, ?1 or :1)"
NOT_TEXT: Final = "it has a character that is not valid text"
NO_NAME_BINDING: Final = ("Binding ", " has no name, but you supplied a dictionary (which has only names).")
"""Python's sqlite3 refuses a `?` bound by name with this text, before running and with no SQLite code."""
EXPLAIN: Final = "EXPLAIN "
"""Put before a statement: SQLite prepares all of it and lists its program, never running it (the docstring)."""
SQL_SPACE: Final = " \t\n\f\r"
SELECT_WORDS: Final = ("SELECT", "WITH", "VALUES")
_WORD: Final = re.compile(r"[A-Za-z]+")


@dataclass(frozen=True, slots=True)
class Passed:
    """All of `sql` was prepared, and it is one SELECT the confinement allows. `params` are the names of the parameters
    SQLite asks for, without their `:`, `@` or `$`, each once, in SQLite's order."""

    sql: UserSql
    params: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Refused:
    """The confinement refuses the statement: `what` names the first thing refused, in our words (with the recipe's
    names in them, as the runner's message has them)."""

    what: str


@dataclass(frozen=True, slots=True)
class Mistake:
    """SQLite refused the statement: `reason` is its own message (with the recipe's names in it)."""

    reason: str


type Why = Literal["reads_step", "needs_memory", "needs_time", "not_checked"]
"""`needs_memory` is the statement's own, the same at every check; `needs_time` (`prepare_apart`'s) and `not_checked`
may be the machine's load, so another check may answer otherwise."""


@dataclass(frozen=True, slots=True)
class Unchecked:
    """The statement is not judged here (the module's docstring)."""

    why: Why


type Prepared = Passed | Refused | Mistake | Unchecked


class _Aggregate:
    """`dsum`'s stub: never called (the statement never runs)."""

    def step(self, *_: object) -> None:
        return None

    def finalize(self) -> int:
        return 0


def _scalar(*_: object) -> None:
    """The stub of `price_asof` and of a run's `printf`: never called."""
    return


class _AnyName(dict[str, None]):
    """Binds NULL to every named parameter, and keeps each name asked for (Python asks for it without its first
    character)."""

    __slots__ = ()

    def __missing__(self, key: str) -> None:
        self[key] = None


def _resolves_any(_name: str) -> bool:
    """The guard `confine` sets before the first statement: every bare name resolves (fail closed). Each statement
    replaces it with its own guard and resolver."""
    return True


def _open() -> sqlite3.Connection:
    """The database before its confinement (B.5's order): the DDL, the helpers' stubs, `steps`, `query_only`."""
    con = sqlite3.connect(":memory:")
    built = False
    try:
        con.executescript(DDL)
        con.create_aggregate(*DSUM, _Aggregate)
        register_price_asof(con, _scalar)
        register_printf(con, _scalar)
        con.execute(ATTACH_STEPS)
        con.execute(QUERY_ONLY)
        built = True
    finally:
        if not built:
            con.close()
    return con


def _fold(name: str) -> str:
    """`name` in lower case for its ASCII letters only, as SQLite compares names."""
    return "".join(chr(ord(c) + 32) if "A" <= c <= "Z" else c for c in name)


class SchemaOnly:
    """The schema-only database of one check (the module's docstring)."""

    __slots__ = ("_con", "_limits", "_objects")

    def __init__(self, limits: QueryLimits | None = None) -> None:
        self._limits = limits if limits is not None else QueryLimits()
        self._con: sqlite3.Connection | None = None
        self._objects: frozenset[str] = frozenset()

    def __enter__(self) -> Self:
        try:
            con = _open()
        except MemoryError:  # SQLite's shared heap is used up: every statement stays unchecked
            return self
        try:
            self._objects = frozenset(name.lower() for (name,) in con.execute(OBJECTS_SQL))
            confine(con, self._limits, self._objects, _resolves_any)
            self._con = con
        except MemoryError:
            pass  # every statement stays unchecked
        finally:
            if self._con is None:
                con.close()
        return self

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None, tb: TracebackType | None) -> None:
        if self._con is not None:
            self._con.close()

    def prepare(self, sql: UserSql, inputs: Collection[str]) -> Prepared:
        """`sql`, a step's text, prepared whole, never run; `inputs` the steps it may read (the module's docstring)."""
        con = self._con
        if con is None:
            return Unchecked("not_checked")
        resolver = Resolver()  # one per statement: a fail-closed answer is never kept for the next (V1-F2)
        guard = Guard(self._objects, resolver)
        con.set_authorizer(guard)  # first: a closed database refuses it
        try:
            if not sql.strip():
                return Refused("there is no statement")
            try:
                size = len(sql.encode("utf-8"))
            except UnicodeEncodeError:
                return Mistake(NOT_TEXT)
            if size > self._limits.max_sql_bytes:
                return Refused(f"it is longer than {self._limits.max_sql_bytes} bytes")
            if _first_word(sql) in (None, EXPLAIN.strip()):
                return Refused(NOT_A_SELECT)
            names = _AnyName()
            try:
                con.execute(EXPLAIN + sql, names).close()
            except MemoryError:
                return Unchecked("needs_memory")
            except sqlite3.Error as e:
                return _error(e, guard, resolver, inputs)
            if any("0" <= name[:1] <= "9" for name in names):  # `:1`
                return Refused(NO_NAME)
            return Passed(sql, tuple(names)) if starts_a_select(sql) else Refused(NOT_A_SELECT)
        finally:
            resolver.close()


def _error(error: sqlite3.Error, guard: Guard, resolver: Resolver, inputs: Collection[str]) -> Prepared:
    if resolver.out_of_memory:  # the guard refused a read because it could not ask SQLite
        return Unchecked("needs_memory")
    if guard.refused is not None:
        return Refused(guard.refused)
    # with no code, raised by Python's sqlite3 before running: a second statement, a `?` it cannot bind by name
    if getattr(error, "sqlite_errorcode", None) is None:
        if _second_statement(error):
            return Refused("a second statement")
        return Refused(NO_NAME) if _no_name(error) else Mistake(str(error))
    if (why := printf_values(error)) is not None:
        return Mistake(why)
    if (name := _missing_table(error)) is not None:
        return _missing(name, inputs)
    return Mistake(str(error))


def starts_a_select(sql: str) -> bool:
    """Whether `sql`'s first word, past SQLite's own whitespace (space, tab, newline, form feed, carriage return) and
    comments (`--` to the line's end, `/* … */` or to the text's end), is `SELECT`, `WITH` or `VALUES`, the words a
    select-stmt starts with in SQLite's grammar (B.1: "one SELECT or WITH"). The authorizer cannot say it: a `VACUUM`
    reports no action of its own, and `VACUUM INTO (SELECT 'x')` reports a SELECT (found by S2504's own mutant run).
    Where this reading and SQLite's could differ, the statement must also prepare: this rule only refuses."""
    return _first_word(sql) in SELECT_WORDS


def _first_word(sql: str) -> str | None:
    """`sql`'s first word in capitals, as `starts_a_select` reads it: None when nothing follows the whitespace and
    comments, "" when what follows is no word of ASCII letters alone (a word is SQLite's: no letter, digit, `_`, `$` or
    character past ASCII comes after it)."""
    at, end = 0, len(sql)
    while at < end:
        if sql[at] in SQL_SPACE:
            at += 1
        elif sql.startswith("--", at):
            newline = sql.find("\n", at)
            at = end if newline < 0 else newline + 1
        elif sql.startswith("/*", at):
            close = sql.find("*/", at + 2)
            at = end if close < 0 else close + 2
        else:
            break
    if at == end:
        return None
    word = _WORD.match(sql, at)
    if word is None:
        return ""
    after = word.end()
    whole = after == end or not (sql[after].isalnum() or sql[after] in "_$" or not sql[after].isascii())
    return word.group().upper() if whole else ""


def _second_statement(error: sqlite3.Error) -> bool:
    """Python's sqlite3 refuses a second statement with this text alone (no SQLite code); a change of it could only
    make a second statement a `Mistake`, still an error."""
    return str(error) == SECOND_STATEMENT


def _no_name(error: sqlite3.Error) -> bool:
    """Python's sqlite3 refuses a `?` with no name, bound by name, with this text alone (no SQLite code); a change of
    it could only make such a parameter a `Mistake`, still an error."""
    head, tail = NO_NAME_BINDING
    message = str(error)
    return message.startswith(head) and message.endswith(tail)


def _missing_table(error: sqlite3.Error) -> str | None:
    """The name in SQLite's "no such table: <name>", which it gives only as the generic SQLITE_ERROR (as
    `query.Resolver` reads it); None for any other error."""
    message = str(error)
    return message.removeprefix(NO_SUCH_TABLE) if message.startswith(NO_SUCH_TABLE) else None


def _missing(name: str, inputs: Collection[str]) -> Prepared:
    """A table SQLite did not find (the module's docstring): a step the statement may read, one it may not, or none."""
    listed = {_fold(i) for i in inputs}
    schema, dot, table = name.partition(".")
    if dot and _fold(schema) == STEPS:
        if _fold(table) in listed:
            return Unchecked("reads_step")
        return Refused(f"reading steps.{table}, which is not in its inputs")
    if not dot and _fold(name) in listed:
        return Unchecked("reads_step")
    return Mistake(NO_SUCH_TABLE + name)
