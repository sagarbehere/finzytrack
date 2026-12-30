"""User SQL over the mirror, and the mirror's schema, as operations (S0228; BL-0365; ADR-0016, ADR-0073; shared-layer §5
item 2).

- **`query.schema`** (app): the public views a query may read (`r_<name>`), each with its documented columns (type,
  format, meaning, sign convention), generated from the mirror surface spec (`app.query.surface_gen`), and the
  conventions every query needs (`NOTES`). The same for every workspace of this build. ADR-0016's describe views
  (`r_tables`, `r_columns`) are M7's and would replace nothing here.
- **`query.sql`** (ledger; POST, `x-ft-writes: none`): one `SELECT` with named parameters (`:name`), run over the one
  hardened runner (`app.mirror.query.QueryRunner`: an authorizer allowlist, no `ATTACH`, read-only, a time limit, row
  and byte caps) on the generation `current.db` names, pinned once for the call (`OpContext.read()`, S0230).
  The answer is `{columns, rows, truncated}`: `truncated` is `rows` or `bytes` when a cap ended the rows early, else
  null (an AI caller's caps are `AGENT_MAX_ROWS`, 1000, and `AGENT_MAX_BYTES`, 1 MiB, S0232); its
  `meta.ledger_version` is the pinned generation's, and serving it raises the floor. A refused query is
  `QUERY_REFUSED {reason, message}`: `not_allowed`, `timed_out`, `too_large` or `invalid`. A parameter is an
  integer, a text or null (money is text, INV-06: a float is `VALIDATION_FAILED`).
  - A cell is an integer, a real, a text or null, as SQLite returns it. A **blob** cell (only a query can make one;
    the mirror stores none) is refused, `QUERY_REFUSED {invalid}`, with a hint to use `hex()`.
  - **Agents' queries run one at a time** (S0311, BL-0395), and never beside an agent's `dashboards.run`
    (`SQL_GROUP`, S2520): SQLite's heap limit is process-wide (no per-connection
    limit, `app.mirror.query.QueryLimits`), so the queries running at once share it with the window's own reads;
    `AGENT_QUERIES` (1) of an agent's `query.sql` run at once, another answers `BUSY` (retryable, nothing started;
    `Op.agents_at_once`, the MCP server's bound). The window's queries are not counted. Stated limit: the one agent
    query may still take the whole heap by itself (a query over the 54k mirror needs 64 to 128 MiB of its 256), and it
    holds the only slot for up to `QueryLimits.timeout_s` (30 s), every other agent query `BUSY` meanwhile (the tool's
    summary tells agents; S0311 verifier V2).
  - Stated limits: a REAL that is infinite (`SELECT 1e999`) is sent as null (JSON has no infinity); every text cell
    may be ledger text and is untrusted (INV-09: a client shows it as text, never markup): a row's cells are of mixed
    kinds, so they carry no `x-ft-type`, and `rows` is marked as a whole instead (`x-ft-untrusted-cells`, S0232,
    BL-0386), which the agents' encoder reads; the query's text and parameters are never logged, while SQLite's message
    in a refusal may quote the query back to its caller.
"""

from __future__ import annotations

from itertools import chain
from typing import Annotated, Any, Final, Literal, cast

from pydantic import BaseModel, Field, StrictInt, StrictStr

from app.mirror.files import MirrorUnavailable
from app.mirror.query import QueryRefused, UserSql
from app.ops.context import OpContext, unavailable
from app.ops.op import NoInput, Op
from app.platform.callers import is_ai_caller
from app.platform.errors import ErrorCode, QueryRefusedDetails, error
from app.query.surface_gen import SURFACE_VERSION, TABLES

__all__ = [
    "AGENT_MAX_BYTES",
    "AGENT_MAX_ROWS",
    "AGENT_QUERIES",
    "NOTES",
    "OPERATIONS",
    "SCHEMA",
    "SQL",
    "SQL_GROUP",
    "QuerySchema",
    "SqlInput",
    "SqlRows",
    "sql_rows",
]

NOTES: Final = (
    "Read the r_<name> views listed here; the v0.2.2 table names also work, with v0.2.2's columns.",
    "Exact numbers (format decimal) are TEXT, written as the ledger wrote them. Compare or sort them with"
    " CAST(column AS REAL).",
    "REAL is a binary float, approximate at every size: SUM(CAST(amount AS REAL)) over 10.10, 20.20, 0.10 and 0.20"
    " does not give 30.6 but a number ending in ...998. Exact totals: r_account_balances.balance,"
    " r_running_balances.units, or the operations accounts.balances and transactions.totals (AI tools"
    " accounts_balances, transactions_totals). Round any REAL sum to the currency's decimals"
    " (r_commodities.display_precision) before showing it, and call it approximate.",
    "Amounts: positive is a debit, negative a credit. Buying groceries for 10.50 from a bank account gives"
    " Expenses:Food 10.50 and Assets:Bank -10.50; a salary of 1000 gives Income:Salary -1000.",
    "Dates are TEXT in ISO form (2026-12-03). Metadata columns are JSON: read a key with json_extract.",
    "Only one SELECT runs, with named parameters (:name); at most 10000 rows come back, 1000 to an AI agent:"
    " aggregate in SQL (GROUP BY, SUM) rather than reading rows one by one.",
)
"""What every query needs to know, from the surface spec's conventions (`design/specs/mirror/README.md`)."""


# -- query.schema ------------------------------------------------------------------------------------------------------


class SchemaColumn(BaseModel, frozen=True):
    """One documented column: `format` names how its text reads (`decimal`, `date`, `json-meta`, …); `sign` is the
    sign convention of an amount, null where it has none."""

    name: str
    type: str
    format: str
    meaning: str
    sign: str | None


class SchemaTable(BaseModel, frozen=True):
    """One public view: what one row is, and its documented columns in order."""

    name: str
    row: str
    columns: list[SchemaColumn]


class QuerySchema(BaseModel, frozen=True):
    """The views `query.sql` may read and the conventions of their values."""

    surface_version: int
    notes: list[str]
    tables: list[SchemaTable]


def schema(ctx: OpContext, inp: NoInput) -> QuerySchema:
    return QuerySchema(
        surface_version=SURFACE_VERSION,
        notes=list(NOTES),
        tables=[
            SchemaTable(
                name=t.name,
                row=t.row,
                columns=[
                    SchemaColumn(name=c.name, type=c.type, format=c.format, meaning=c.meaning, sign=c.sign)
                    for c in t.columns
                ],
            )
            for t in TABLES
        ],
    )


SCHEMA = Op(
    name="query.schema",
    version=1,
    kind="query",
    scope="app",
    summary="The ledger views query.sql can read, their columns and what each means, and how to read the values.",
    input=NoInput,
    output=QuerySchema,
    errors=(),
    run=schema,
    use_for=("query.views",),
)


# -- query.sql ---------------------------------------------------------------------------------------------------------

# A plain alias, so the schema writes it out in place, never as a `$defs` entry (S0232: the agents' untrusted mark).
Cell = StrictInt | float | StrictStr | None  # not money: SQLite's REAL cell, as the query returns it


class SqlInput(BaseModel, frozen=True, extra="forbid"):
    sql: str = Field(min_length=1)
    params: dict[str, StrictInt | StrictStr | None] = Field(default_factory=dict)


class SqlRows(BaseModel, frozen=True):
    """A query's columns, its rows in SQLite's order, and which cap ended the rows early (`null`: every row is here).
    Every text cell may be ledger text: `rows` is marked so (`x-ft-untrusted-cells`, BL-0386), and an agent receives
    each as `{"untrusted": …}` (`app.mcp.encoding`)."""

    columns: list[str]
    rows: Annotated[list[list[Cell]], Field(json_schema_extra={"x-ft-untrusted-cells": True})]
    truncated: Literal["rows", "bytes"] | None


def sql_rows(columns: list[str], rows: list[list[Cell]], truncated: Literal["rows", "bytes"] | None) -> SqlRows:
    """The answer built without validating its rows again (BL-0384): the cells are SQLite's own values (an integer, a
    real, a text or null; a blob was refused before), which is what `Cell` admits, so validating 10,000 rows of 29
    cells (about 11 ms holding the GIL in one call) would only copy them."""
    return SqlRows.model_construct(columns=columns, rows=rows, truncated=truncated)


BLOB = "A value is binary data (a blob), which cannot be sent. Select hex(value) instead."


AGENT_MAX_BYTES: Final = 1024 * 1024
"""The most memory an AI caller's rows may take as they arrive (the runner's count, `sys.getsizeof`; S0232 round 1,
RT-F2, BL-0393): the window's 64 MiB let 4 rows of 64 cells of 250 KB become a 384 MB answer for an agent. An answer
cut by it says `truncated: "bytes"`. Its answer's bytes are not bounded by the same number: measured worst case
about 13 times it per call (round 2, F-R2-1: control characters are counted once here, written `\u0001` in the JSON
and escaped again in the text block, plus each text's wrapper), about 13 MB, with at most 4 agent calls at once."""
AGENT_QUERIES: Final = 1
"""How many of the agents' `query.sql` calls run at once (S0311, BL-0395): one 54k self-join of postings needs 64 to 128
MiB of SQLite's one 256 MiB heap, so two could fill it and leave the window's reads `MIRROR_UNAVAILABLE`; four agents
running huge sorts at once did (S0232 round 2, R2-L1)."""

SQL_GROUP: Final = "sql"
"""The agents' calls that run SQL share those slots (S2520, B-core B.7): `query.sql` and `dashboards.run`."""

AGENT_MAX_ROWS: Final = 1000
"""The most rows an AI caller's query answers (S0232): an agent reads its answer as text in its context, where 10,000
rows of 29 cells (about 13 MB of JSON, its text block included) are of no use, and encoding them for four agents at
once held the event loop up to 160 ms (BL-0384). `truncated: "rows"` tells it to narrow or aggregate."""


def sql(ctx: OpContext, inp: SqlInput) -> SqlRows:
    window = not is_ai_caller(ctx.caller)
    read = ctx.read().runner.run_user_sql(
        UserSql(inp.sql),
        inp.params,
        max_rows=None if window else AGENT_MAX_ROWS,
        max_result_bytes=None if window else AGENT_MAX_BYTES,
    )
    if isinstance(read, MirrorUnavailable):
        raise unavailable(read)
    if isinstance(read, QueryRefused):
        raise error(ErrorCode.QUERY_REFUSED, QueryRefusedDetails(read.reason, read.message))
    if bytes in set(map(type, chain.from_iterable(read.rows))):  # the cells' kinds, in C (BL-0384: no step per cell)
        raise error(ErrorCode.QUERY_REFUSED, QueryRefusedDetails("invalid", BLOB))
    rows = cast("list[list[Cell]]", [list(row) for row in read.rows])  # no blob among them: checked above
    return sql_rows(list(read.columns), rows, read.truncated)


SQL = Op(
    name="query.sql",
    version=1,
    kind="query",
    scope="ledger",
    summary="Run one read-only SELECT over the ledger's views (see query.schema) with named parameters.",
    input=SqlInput,
    output=SqlRows,
    errors=(ErrorCode.QUERY_REFUSED, ErrorCode.MIRROR_UNAVAILABLE),
    run=sql,
    transport="post",
    agents_at_once=AGENT_QUERIES,
    agent_heap_group=SQL_GROUP,
    use_for=("query.custom",),
    not_for=("accounts.balance", "txn.totals"),
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (SCHEMA, SQL)
