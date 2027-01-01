"""The one hardened runner for user SQL over the mirror (ADR-0016; ARCHITECTURE.md §2.2; L1-10, L5-07; INV-09, INV-10).

Every user query (a dashboard's `query` step, Analyze, the assistant's tools) runs here, never on a connection of
its own. A read-only open alone is not enough: on a `mode=ro` connection SQLite still runs `ATTACH`, `PRAGMA`,
`CREATE TEMP TABLE` and `VACUUM INTO` (which writes a new file wherever the process may write). So, on top of the
checked read-only open with `query_only` (`files.open_mirror`), `confine` sets on each connection:

- an authorizer **allowlist**: only `SELECT`, reads, function calls and recursive CTEs pass. Every read is checked
  by its table's name, whatever schema SQLite reports: it must name an object of the mirror file itself (its tables
  and views, `sqlite_schema`) or a JSON table function. That keeps out every `pragma_*()` table, `dbstat` (and any
  other eponymous virtual table) and the `temp` schema. A read that names no column (`COUNT(*)`, `SELECT 1 FROM x`)
  comes with no schema, and SQLite reports it the same way for a stored table, an eponymous virtual table and a
  CTE of the query. So for such a read of any other name, the guard asks SQLite itself whether the bare name
  resolves outside the query (`Resolver`: a statement prepared, never run, on an empty in-memory connection): only
  when SQLite answers "no such table" can the name be a CTE of the query, and the read passes; any other answer,
  error or lack of memory refuses it (fail closed). A function call passes unless it is
  `load_extension` or `fts3_tokenizer`, the two core functions that reach outside the query (SQLite's other
  built-ins only compute). Anything else (`PRAGMA`, `ATTACH`, writes, `CREATE`, transactions, `ANALYZE`, `VACUUM`)
  is refused before it runs;
- `SQLITE_LIMIT_ATTACHED` = 0 (no other file, even if the authorizer were bypassed);
- the memory and disk bounds of `QueryLimits` (its docstring says what each bounds): `SQLITE_LIMIT_LENGTH` and
  `SQLITE_LIMIT_COLUMN`, `temp_store = MEMORY` (a sort, a `DISTINCT` or a CTE's table never spills to a temp file)
  under SQLite's hard heap limit;
- a progress handler that stops the query in SQLite itself once its time is up, so a slow query frees its thread
  (L1-10 "working timeout"; v0.3's `wait_for` left the query running).

Python's `sqlite3` refuses a second statement before running anything, and binds parameters by name only; the text
and the parameters are checked first, so input SQLite cannot take is `invalid`, not an exception. Rows are fetched
one at a time and counted as they arrive (`QueryRows.truncated` says which cap ended them). Expected outcomes are
values (EP-13): `QueryRows`, `QueryRefused` (the query, not the app, is at fault), `MirrorUnavailable`. That holds
when SQLite's process-wide heap is used up by the queries running at the same moment (`QueryLimits`): while the
query runs (also inside the authorizer) it is `too_large`, before it (the open, the setup) `MirrorUnavailable(
"out_of_memory")`; neither raises. Limits are configuration values (INV-10 style), not development targets.

A request's runner reads the generation it pinned (`files.pin`, publish.md §7; S0087): the path it is given, for the
request's whole life.
"""

from __future__ import annotations

import math
import sqlite3
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Final, Literal, NewType

from app.domain.prices import PriceIndex
from app.mirror.files import OUT_OF_MEMORY, MirrorUnavailable, absolute, open_mirror, unavailable
from app.mirror.prices import PriceAsof, price_index, register_price_asof

__all__ = [
    "Guard",
    "QueryLimits",
    "QueryRefused",
    "QueryRows",
    "QueryRunner",
    "Resolver",
    "SqlParam",
    "SqlValue",
    "UserSql",
    "confine",
    "row_bound",
]

UserSql = NewType("UserSql", str)
"""SQL text a user, a recipe or the assistant wrote (ARCHITECTURE.md §2.6). Only `QueryRunner` runs it."""

type SqlValue = int | float | str | bytes | None
# No float parameter: money is text (INV-06); a recipe passes a decimal as its text. Checked at run time too.
type SqlParam = int | str | None

type RefusalReason = Literal[
    "not_allowed",  # outside the allowlist (PRAGMA, ATTACH, a write, a denied function or table)
    "timed_out",  # stopped at its time limit
    "too_large",  # past a size limit: its text, a value, or the memory SQLite may use
    "invalid",  # a mistake in the query: syntax, an unknown name, a bad or missing parameter, two statements
]

ALLOWED_ACTIONS = frozenset(
    {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
)
DENIED_FUNCTIONS = frozenset({"load_extension", "fts3_tokenizer"})
TABLE_FUNCTIONS = frozenset({"json_each", "json_tree"})
SCHEMA_TABLES = frozenset({"sqlite_schema", "sqlite_master"})
ONLY_SELECT = "Only a SELECT that reads the mirror can run here."
NO_MEMORY = "The query needs more memory than queries may use now (the queries running at the same time share it)."
# The mirror's own objects are read from the file itself, not from a list here, so a new table is readable at once.
OBJECTS_SQL = "SELECT name FROM sqlite_schema WHERE type IN ('table', 'view')"
RAISED: Final = "user-defined function raised exception"
"""SQLite's error when Python's side of a function fails, whatever it raised."""
INT64: Final = (-(2**63), 2**63 - 1)  # what SQLite can bind

# The most memory Python's objects take for one value and one row, from `sys.getsizeof` on CPython 3.13: a str is at
# most 4 bytes a character (one character past U+FFFF makes every character 4 bytes) plus its header, under 64
# bytes; an int or a float under 64 bytes; a tuple 40 bytes plus 8 a column (`test_row_bound_holds_for_the_worst_row`).
VALUE_OVERHEAD: Final = 64
TUPLE_OVERHEAD: Final = 40
SLOT: Final = 8


def row_bound(max_columns: int, max_value_bytes: int) -> int:
    """The most memory one fetched row can take in Python: `max_columns` values of `max_value_bytes` UTF-8 bytes."""
    return TUPLE_OVERHEAD + max_columns * (SLOT + VALUE_OVERHEAD + 4 * max_value_bytes)


@dataclass(frozen=True, slots=True)
class QueryLimits:
    """Bounds of one user query. Desktop defaults; a hosted deployment sets its own (INV-10).

    What is bounded, and how (INV-10: every bound is real):
    - time: `timeout_s`, checked inside SQLite every `progress_steps` virtual-machine steps;
    - SQLite's memory: `max_sqlite_heap_bytes`, SQLite's hard heap limit. SQLite has no per-connection limit, so it
      is process-wide: it bounds all SQLite memory of the main sidecar (only mirror reads use SQLite there) and the
      queries running at once share it, with the app's own reads; the lowest value set in the process wins. A
      query that meets it while it runs is `too_large` (its own size or the others' at that moment: SQLite cannot
      tell which); the open or setup of a query and the app's own reads (`reader.Reader`) that meet it are
      `MirrorUnavailable("out_of_memory")`, for the caller to try again. SQLite cannot keep part of the heap for the
      app's small reads (no per-connection limit), so nothing is reserved (BL-0128). With `temp_store = MEMORY` the
      sorter and every temporary table live under this limit, so a query writes no temp file at all and cannot
      fill the disk;
    - one value: `max_value_bytes` (`SQLITE_LIMIT_LENGTH`), also for a value read from the file and inside the query;
    - one row: `max_columns` (`SQLITE_LIMIT_COLUMN`, also the widest view or join a query may use; the mirror's
      widest view, `r_postings`, has 37) times `max_value_bytes`; `row_bound` of the two must fit in `max_result_bytes`;
    - the rows handed back: `max_rows`, and `max_result_bytes`, their memory in Python (`sys.getsizeof` of each row,
      value and column name), counted as each row arrives. The row that passes the cap is dropped, so the rows
      kept stay under it and Python holds at most `max_result_bytes` plus one row (both under `max_result_bytes`);
    - the query's text: `max_sql_bytes` (UTF-8), which also bounds the column names SQLite makes from it.
    A query that asks for no price therefore holds at most `max_sqlite_heap_bytes` in SQLite plus twice
    `max_result_bytes` in Python. **None of these bounds the prices `price_asof` reads**, held in Python beside them:
    only how many the generation has does (`QueryRunner`, with what was measured).
    """

    timeout_s: float = 30.0  # v0.3's limit, now enforced inside SQLite
    max_rows: int = 10_000
    max_columns: int = 64
    max_value_bytes: int = 250_000
    max_result_bytes: int = 64 * 1024 * 1024
    max_sql_bytes: int = 100_000
    max_sqlite_heap_bytes: int = 256 * 1024 * 1024  # the 54k mirror's self-join of postings needs 64 to 128 MiB
    progress_steps: int = 10_000  # SQLite virtual-machine steps between two looks at the clock

    def __post_init__(self) -> None:
        for name in (
            "timeout_s",
            "max_rows",
            "max_columns",
            "max_value_bytes",
            "max_result_bytes",
            "max_sql_bytes",
            "max_sqlite_heap_bytes",
            "progress_steps",
        ):
            value = getattr(self, name)
            if not (value > 0 and math.isfinite(value)):
                msg = f"{name} must be a positive, finite number, not {value!r}"
                raise ValueError(msg)
        if (row := row_bound(self.max_columns, self.max_value_bytes)) > self.max_result_bytes:
            msg = (
                f"max_result_bytes ({self.max_result_bytes}) must hold one row of max_columns values of"
                f" max_value_bytes ({row} bytes in Python)"
            )
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class QueryRows:
    """The answer: column names, rows in SQLite's order, and which cap ended it early (None: every row is here)."""

    columns: tuple[str, ...]
    rows: tuple[tuple[SqlValue, ...], ...]
    truncated: Literal["rows", "bytes"] | None


@dataclass(frozen=True, slots=True)
class QueryRefused:
    """The query did not run to its end. `message` is plain text for the person who wrote the query."""

    reason: RefusalReason
    message: str


class Resolver:
    """Whether SQLite resolves a bare table name outside any query: a table of an empty database's schemas or an
    eponymous virtual table (`dbstat`, `pragma_*`, `json_each`, and any a later SQLite adds, also the ones it
    registers only when first named, which `PRAGMA module_list` does not show). It prepares `SELECT 1 FROM "<name>"`
    on its own in-memory connection under an authorizer that records the read and refuses everything, so nothing
    runs. Every connection of the process gets the same built-in modules, so the answer holds for the mirror's
    connection too. Opened on first use, once per query at most; `close` ends it.

    It fails closed: only SQLite's "no such table" (the name is the query's own CTE) answers False. Any other error,
    and SQLite out of memory (`out_of_memory` then says so, for the runner's outcome), answers True: the read is
    refused. SQLite has no result code of its own for "no such table" (it is `SQLITE_ERROR`), so its message is
    matched; a change of that text could only refuse more."""

    __slots__ = ("_answers", "_con", "out_of_memory")

    def __init__(self) -> None:
        self._con: sqlite3.Connection | None = None
        self._answers: dict[str, bool] = {}
        self.out_of_memory = False

    def __call__(self, name: str) -> bool:
        if (known := self._answers.get(name)) is None:
            try:
                known = self._ask(name)
            except MemoryError:  # SQLite's NOMEM in the connect or the prepare
                self.out_of_memory = True
                known = True
            self._answers[name] = known
        return known

    def _ask(self, name: str) -> bool:
        if self._con is None:
            self._con = sqlite3.connect(":memory:")
        reads: list[str | None] = []

        def record(action: int, arg1: str | None, *_: str | None) -> int:
            if action == sqlite3.SQLITE_SELECT:
                return sqlite3.SQLITE_OK
            if action == sqlite3.SQLITE_READ:
                reads.append(arg1)
            return sqlite3.SQLITE_DENY

        self._con.set_authorizer(record)
        quoted = name.replace('"', '""')
        # Always refused, so it never runs: "no such table" (a CTE's name) or "not authorized" (it resolves).
        try:
            self._con.execute(f'SELECT 1 FROM "{quoted}"')  # noqa: S608 (a quoted name, on an empty in-memory db)
        except sqlite3.Error as e:
            return bool(reads) or not _no_such_table(e)
        return True  # it ran: it cannot, as every read is refused; if it ever did, the name resolved

    def close(self) -> None:
        if self._con is not None:
            self._con.close()


def _no_such_table(error: sqlite3.Error) -> bool:
    return str(error).startswith("no such table: ")  # SQLite gives it only with SQLITE_ERROR


class Guard:
    """The authorizer of one query. It records the first thing it refused, for the message."""

    __slots__ = ("_objects", "_resolves", "refused")

    def __init__(self, objects: frozenset[str], resolves: Callable[[str], bool]) -> None:
        self._objects = objects
        self._resolves = resolves
        self.refused: str | None = None

    def __call__(self, action: int, arg1: str | None, arg2: str | None, db: str | None, _source: str | None) -> int:
        if self._allowed(action, arg1, arg2, db):
            return sqlite3.SQLITE_OK
        if self.refused is None:
            self.refused = _describe(action, arg1, arg2)
        return sqlite3.SQLITE_DENY

    def _allowed(self, action: int, arg1: str | None, arg2: str | None, db: str | None) -> bool:
        if action not in ALLOWED_ACTIONS:
            return False
        if action == sqlite3.SQLITE_READ:
            # The name is checked whatever the schema: a read that names no column comes with none, also for an
            # eponymous virtual table such as `dbstat`. Such a read of a name SQLite cannot resolve outside the
            # query is of the query's own CTE.
            table = (arg1 or "").lower()
            if db not in (None, "main"):
                return False
            if table in self._objects or table in SCHEMA_TABLES or table in TABLE_FUNCTIONS:
                return True
            return db is None and not arg2 and arg1 is not None and not self._resolves(arg1)
        if action == sqlite3.SQLITE_FUNCTION:
            return (arg2 or "").lower() not in DENIED_FUNCTIONS
        return True


PRINTF: Final = ("printf", "format")
"""One function under two names."""
MAX_PRINTF_VALUES: Final = 100
"""The most values a call of either takes after its format in a dashboard (the owner, 2026-12-30: "keep our printf
version and limit it to 100 values"): Python makes a text of each before `Printf` is asked."""
PRINTF_VALUES: Final = "printf and format take a format and at most 100 values in a dashboard"
PRINTF_NOTHING: Final = (
    "printf or format gave no text: SQLite does not know a % conversion of its format, or cannot make it so wide"
)
PRINTF_CUT: Final = (
    "printf or format made a text that is not valid UTF-8: it was given binary data, or a precision cut a character (a"
    " precision counts bytes; with !, as in %!.10s, characters)"
)
GIVEN: Final = "printf, format or price_asof was given a text that is not valid UTF-8"
"""For a call of a function of ours that Python could not make: it could not read a text it was given."""
NO_LIMIT: Final = 1_000_000_000
"""SQLite's own most for a value's length. Its heap ends a text long before; a conversion that asks for a wider one is
still NULL."""


def register_printf(con: sqlite3.Connection, function: Callable[..., SqlValue]) -> None:
    """`function` as `printf` and `format` on `con`, for a format and at most `MAX_PRINTF_VALUES` values. SQLite's own,
    which take any number, are taken away on this connection, so SQLite refuses a longer call while it prepares the
    statement (`printf_values`): none of its values is ever read. No other function is touched."""
    for name in PRINTF:
        for count in range(MAX_PRINTF_VALUES + 2):  # no format at all, then the format and each number of values
            con.create_function(name, count, function, deterministic=True)
        con.create_window_function(name, -1, None)  # Python's way to remove a function: SQLite finds no other


def printf_values(error: sqlite3.Error) -> str | None:
    """`PRINTF_VALUES` when `error` is SQLite's for a call `register_printf` left no function for; else None. SQLite
    gives it no code of its own, so its message is matched."""
    message = str(error).lower()
    asked = (f"wrong number of arguments to function {name}()" for name in PRINTF)
    return PRINTF_VALUES if message in asked else None


class Printf:
    """SQLite's `printf` and `format` for a dashboard's run, asked on an empty in-memory connection of the same limits
    (S2514 fix rounds 2 and 3). It is there for one silent answer: past `max_value_bytes` SQLite's own give NULL, so a
    condition on it drops its row and a figure is wrong with nothing said (RT2-H2). Of SQLite 3.53.1's functions only
    these two do (`test_query.py::test_only_printf_is_silent_past_the_length_limit`).

    **A NULL is asked about, never read** (RT3-L3): the same call is made again with no length limit. A text now means
    it was too long, an error as SQLite's other functions give it; NULL again means SQLite makes no text of this
    format at all (before any text stands a conversion it does not know, or one is wider than SQLite's own most), an
    error that says both. No format, and an empty one, give NULL as SQLite's do. A text that is not UTF-8, given or
    made, is an error with its own words (`problem`, `GIVEN`): Python holds none, and binary data, or a precision
    without `!`, which counts bytes, can make one.

    **Memory**: one call's values are Python texts while it runs, `MAX_PRINTF_VALUES` and the format of at most
    `max_value_bytes` each; calls in one another run one after the other, their answers in SQLite's heap. The call made
    again may fill that heap beside them: 378 MB in all, the most measured (S2514's review round 4)."""

    __slots__ = ("_con", "problem")

    def __init__(self, limits: QueryLimits) -> None:
        self.problem: str | None = None
        """The words for the call that raised: SQLite says only that a function did."""
        self._con = sqlite3.connect(":memory:")
        self._con.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, limits.max_value_bytes)

    def __call__(self, *args: SqlValue) -> SqlValue:
        if not args:
            return None
        holes = ",".join("?" * len(args))
        (made, empty) = self._con.execute(
            f"SELECT CAST(printf({holes}) AS BLOB), ifnull(length(CAST(? AS TEXT)), 0) = 0", (*args, args[0])
        ).fetchone()
        if made is None:
            if empty:
                return None
            if self._too_long(f"SELECT printf({holes}) IS NOT NULL", args):
                raise OverflowError  # Python gives it to SQLite as "string or blob too big"
            self.problem = PRINTF_NOTHING
            raise ValueError(PRINTF_NOTHING)
        try:
            return made.decode("utf-8")
        except UnicodeDecodeError:
            self.problem = PRINTF_CUT
            raise

    def _too_long(self, sql: str, args: tuple[SqlValue, ...]) -> bool:
        """The limit stays off: whatever this answers, the call is an error and the statement ends."""
        self._con.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, NO_LIMIT)
        return bool(self._con.execute(sql, args).fetchone()[0])

    def close(self) -> None:
        self._con.close()


def _describe(action: int, arg1: str | None, arg2: str | None) -> str:
    if action == sqlite3.SQLITE_READ:
        return f"reading {arg1}"
    if action == sqlite3.SQLITE_FUNCTION:
        return f"the function {arg2}"
    if action == sqlite3.SQLITE_PRAGMA:
        return "PRAGMA"
    if action == sqlite3.SQLITE_ATTACH:
        return "ATTACH"
    return "changing the database"


def confine(
    con: sqlite3.Connection, limits: QueryLimits, objects: frozenset[str], resolves: Callable[[str], bool]
) -> Guard:
    """Lock a read-only connection down for user SQL: the limits and the authorizer (module docstring). `objects` are
    the lower-case names of the tables and views a query may read; `resolves` says whether SQLite resolves a bare
    table name outside a query (`Resolver`). Anything the app runs on the connection itself (the `steps` schema of
    ADR-0029, M7) runs before this."""
    con.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
    con.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, limits.max_value_bytes)
    con.setlimit(sqlite3.SQLITE_LIMIT_COLUMN, limits.max_columns)
    con.execute("PRAGMA temp_store = MEMORY")
    # The pragma only ever lowers SQLite's process-wide limit; read back what holds now.
    con.execute(f"PRAGMA hard_heap_limit = {int(limits.max_sqlite_heap_bytes)}")
    (heap,) = con.execute("PRAGMA hard_heap_limit").fetchone()
    if not 0 < heap <= limits.max_sqlite_heap_bytes:
        msg = f"SQLite's hard heap limit is {heap}, not at most {limits.max_sqlite_heap_bytes}"
        raise RuntimeError(msg)
    guard = Guard(objects, resolves)
    con.set_authorizer(guard)
    return guard


class QueryRunner:
    """Runs user SQL against one mirror file. Holds no connection: each call opens, confines, runs and closes its
    own, so calls on worker threads never share one (ARCHITECTURE.md §9.1) and nothing stays resident (INV-10).

    `price_asof` (`app.mirror.prices`) is there when the runner is given `today`, the caller's civil day (INV-07). Its
    index is made at the first call of it, once for the runner's life (one request, or one run's process), within that
    statement's time. It is held in Python beside SQLite's heap, one number for each pair and day, so what bounds it is
    how many prices the generation has: measured (Linux x86-64), 100,000 take 19 MB and 0.3 s, 1,000,000 of 200
    commodities 168 MB and 3 s; a call about 2 microseconds. The worst shape, 1,000,000 prices each of a pair of its
    own, took 869 MB in a run's process, and 519 MB more in the sidecar for `query.sql`. **Stated limit**: the
    statement's clock is looked at while the prices are read, not while the index is then put in order, 2.2 s past the
    time at that worst shape. A run's process is ended all the same; for `query.sql` it goes with BL-1151.
    """

    __slots__ = ("_index", "_limits", "_monotonic", "_never_silent", "_today", "path")

    def __init__(
        self,
        path: str,
        limits: QueryLimits | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        *,
        never_silent: bool = False,
        today: date | None = None,
    ) -> None:
        """`never_silent`: `printf` and `format` raise where SQLite's own give NULL for a text that is too long
        (`Printf`; a dashboard's run)."""
        absolute(path)
        self.path = path
        self._never_silent = never_silent
        self._limits = limits if limits is not None else QueryLimits()
        self._monotonic = monotonic
        self._today = today
        self._index: PriceIndex | None = None

    def _prices(self, today: date, late: Callable[[], bool]) -> PriceIndex | MirrorUnavailable:
        if self._index is None:
            found = price_index(self.path, today, late, self._limits.progress_steps)
            if isinstance(found, MirrorUnavailable):
                return found
            self._index = found
        return self._index

    def run_user_sql(
        self,
        sql: UserSql,
        params: Mapping[str, SqlParam] | None = None,
        *,
        max_rows: int | None = None,
        max_result_bytes: int | None = None,
    ) -> QueryRows | QueryRefused | MirrorUnavailable:
        """Run one SELECT with named parameters (`:name`). `max_rows` and `max_result_bytes` may lower the configured
        caps, never raise them (S0232: an AI caller's smaller answer). A parameter that is not an int, a str or None
        (a float above all, INV-06) is a caller error (`TypeError`)."""
        for name, value in (("max_rows", max_rows), ("max_result_bytes", max_result_bytes)):
            if value is not None and value <= 0:
                msg = f"{name} must be positive, not {value}"
                raise ValueError(msg)
        limits = self._limits
        bound = dict(params or {})
        if (bad := _check_input(sql, bound, limits)) is not None:
            return bad
        cap = limits.max_rows if max_rows is None else min(max_rows, limits.max_rows)
        mirror = open_mirror(self.path)
        if isinstance(mirror, MirrorUnavailable):
            return mirror
        con = mirror.con
        deadline = self._monotonic() + limits.timeout_s

        def late() -> bool:
            return self._monotonic() >= deadline

        today = self._today
        prices = None if today is None else PriceAsof(lambda: self._prices(today, late))
        resolver = Resolver()
        printf = Printf(limits) if self._never_silent else None
        try:
            try:
                if printf is not None:
                    register_printf(con, printf)
                if prices is not None:
                    register_price_asof(con, prices)
                objects = frozenset(name.lower() for (name,) in con.execute(OBJECTS_SQL))
                guard = confine(con, limits, objects, resolver)
            except MemoryError:  # the shared heap was used up before the query ran: not the query's fault
                return MirrorUnavailable("out_of_memory", OUT_OF_MEMORY)
            con.set_progress_handler(late, limits.progress_steps)
            try:
                cursor = con.execute(sql, bound)
                if cursor.description is None:  # it ran and returns no rows: no statement, or a no-op such as REINDEX
                    return QueryRefused("not_allowed", ONLY_SELECT)
                columns = tuple(str(d[0]) for d in cursor.description)
                most = (
                    limits.max_result_bytes
                    if max_result_bytes is None
                    else min(max_result_bytes, limits.max_result_bytes)
                )
                return _fetch(cursor, columns, cap, most)
            except sqlite3.Error as e:
                if resolver.out_of_memory:  # the guard refused a read because it could not ask SQLite
                    return QueryRefused("too_large", NO_MEMORY)
                if (raised := _raised(e, printf, prices, guard)) is not None:
                    return raised
                if printf is not None and (why := printf_values(e)) is not None:
                    return QueryRefused("invalid", why)
                return _refusal(e, guard)
            except MemoryError:  # SQLite reached its hard heap limit (SQLITE_NOMEM; Python raises MemoryError)
                return QueryRefused("too_large", NO_MEMORY)
        finally:
            con.close()
            resolver.close()
            if printf is not None:
                printf.close()


def _check_input(sql: str, params: dict[str, SqlParam], limits: QueryLimits) -> QueryRefused | None:
    """Input SQLite cannot take is the query's mistake, found before running: text that is not valid Unicode (a lone
    surrogate), a number past SQLite's 64-bit integers, a text past `max_sql_bytes`."""
    if not sql.strip():
        return QueryRefused("invalid", "There is no statement to run.")
    try:
        size = len(sql.encode("utf-8"))
    except UnicodeEncodeError:
        return QueryRefused("invalid", "The query has a character that is not valid text.")
    if size > limits.max_sql_bytes:
        return QueryRefused("too_large", f"The query is longer than {limits.max_sql_bytes} bytes.")
    for name, value in params.items():
        if value is None:
            continue
        if isinstance(value, int):
            if not INT64[0] <= value <= INT64[1]:
                return QueryRefused("invalid", f"The parameter {name} is a number too large for SQLite.")
        elif isinstance(value, str):  # pyright: ignore[reportUnnecessaryIsInstance] (a caller may pass anything)
            try:
                value.encode("utf-8")
            except UnicodeEncodeError:
                return QueryRefused("invalid", f"The parameter {name} has a character that is not valid text.")
        else:
            msg = f"parameter {name!r} must be an int, a str or None, not {type(value).__name__} (a decimal is text)"
            raise TypeError(msg)
    return None


def _fetch(cursor: sqlite3.Cursor, columns: tuple[str, ...], cap: int, max_bytes: int) -> QueryRows:
    """Rows one at a time, each counted as it arrives: Python never holds more than the kept rows and one more."""
    rows: list[tuple[SqlValue, ...]] = []
    size = sys.getsizeof(columns) + sum(map(sys.getsizeof, columns))
    for row in cursor:
        if len(rows) == cap:
            return QueryRows(columns, tuple(rows), "rows")
        size += SLOT + sys.getsizeof(row) + sum(map(sys.getsizeof, row))
        if size > max_bytes:
            return QueryRows(columns, tuple(rows), "bytes")
        rows.append(row)
    return QueryRows(columns, tuple(rows), None)


def _raised(
    error: sqlite3.Error, printf: Printf | None, prices: PriceAsof | None, guard: Guard
) -> QueryRefused | MirrorUnavailable | None:
    """The outcome when a function of ours raised, from what it kept: SQLite says only that one did. None for any other
    error."""
    if str(error) != RAISED:
        return None
    if prices is not None:
        if prices.unavailable is not None:
            return prices.unavailable
        if isinstance(prices.fault, sqlite3.Error):  # its own read ran past the statement's time
            return _refusal(prices.fault, guard)
        if prices.fault is not None:
            raise prices.fault
        if prices.why is not None:
            return QueryRefused("invalid", prices.why)
    return QueryRefused("invalid", (None if printf is None else printf.problem) or GIVEN)


def _refusal(error: sqlite3.Error, guard: Guard) -> QueryRefused | MirrorUnavailable:
    """The outcome of an error while the query ran. An error that is neither the query's nor the file's (a disk
    error) is the app's and propagates (EP-13)."""
    if guard.refused is not None:  # SQLite reports a refused function as a plain error, so ask the guard
        return QueryRefused("not_allowed", f"{ONLY_SELECT} Not allowed: {guard.refused}.")
    code = getattr(error, "sqlite_errorcode", None)
    if code is None:  # raised by Python's sqlite3 before running: a second statement, a missing parameter
        return QueryRefused("invalid", str(error))
    if code == sqlite3.SQLITE_INTERRUPT:
        return QueryRefused("timed_out", "The query took too long and was stopped.")
    if code == sqlite3.SQLITE_TOOBIG:
        return QueryRefused("too_large", "The query made or read a text or blob that is too long.")
    if code in (sqlite3.SQLITE_ERROR, sqlite3.SQLITE_RANGE, sqlite3.SQLITE_MISMATCH):
        return QueryRefused("invalid", str(error))
    if (outcome := unavailable(error)) is not None:
        return outcome
    raise error
