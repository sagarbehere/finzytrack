"""User SQL over the mirror, and the mirror's schema, as operations (S0228; BL-0365; ADR-0016, ADR-0073; shared-layer §5
item 2).

- **`query.schema`** (app): the public views a query may read (`r_<name>`), each with its documented columns (type,
  format, meaning, sign convention), generated from the mirror surface spec (`app.query.surface_gen`), and the
  conventions every query needs (`NOTES`). The same for every workspace of this build. ADR-0016's describe views
  (`r_tables`, `r_columns`) are M7's and would replace nothing here.
- **`query.sql`** (ledger; POST, `x-ft-writes: none`): one `SELECT` with named parameters (`:name`), run over the one
  hardened runner (`app.mirror.query.QueryRunner`: an authorizer allowlist, no `ATTACH`, read-only, a time limit, row
  and byte caps) on the generation `current.db` names, pinned once (`WorkspaceContainer.run_sql`). The answer is
  `{columns, rows, truncated}`: `truncated` is `rows` or `bytes` when a cap ended the rows early, else null; its
  `meta.ledger_version` is the pinned generation's, and serving it raises the floor. A refused query is
  `QUERY_REFUSED {reason, message}`: `not_allowed`, `timed_out`, `too_large` or `invalid`. A parameter is an integer,
  a text or null (money is text, INV-06: a float is `VALIDATION_FAILED`).
  - A cell is an integer, a real, a text or null, as SQLite returns it. A **blob** cell (only a query can make one;
    the mirror stores none) is refused, `QUERY_REFUSED {invalid}`, with a hint to use `hex()`.
  - Stated limits: a REAL that is infinite (`SELECT 1e999`) is sent as null (JSON has no infinity); every text cell
    may be ledger text and is untrusted (INV-09: a client shows it as text, never markup), but carries no `x-ft-type`,
    since a row's cells are of mixed kinds; the query's text and parameters are never logged, while SQLite's message
    in a refusal may quote the query back to its caller.
"""

from __future__ import annotations

from typing import Any, Final, Literal

from pydantic import BaseModel, Field, StrictInt, StrictStr

from app.mirror.files import MirrorUnavailable
from app.mirror.query import QueryRefused, UserSql
from app.ops.context import OpContext, unavailable
from app.ops.op import NoInput, Op
from app.platform.errors import ErrorCode, QueryRefusedDetails, error
from app.query.surface_gen import SURFACE_VERSION, TABLES

__all__ = ["NOTES", "OPERATIONS", "SCHEMA", "SQL", "QuerySchema", "SqlInput", "SqlRows"]

NOTES: Final = (
    "Read the r_<name> views listed here; the v0.2.2 table names also work, with v0.2.2's columns.",
    "Exact numbers (format decimal) are TEXT, written as the ledger wrote them. Compare or sort them with"
    " CAST(column AS REAL); SUM(CAST(...)) is approximate beyond about 15 significant digits.",
    "Amounts: positive is a debit, negative a credit. Buying groceries for 10.50 from a bank account gives"
    " Expenses:Food 10.50 and Assets:Bank -10.50; a salary of 1000 gives Income:Salary -1000.",
    "Dates are TEXT in ISO form (2026-12-03). Metadata columns are JSON: read a key with json_extract.",
    "Only one SELECT runs, with named parameters (:name); at most 10000 rows come back.",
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
)


# -- query.sql ---------------------------------------------------------------------------------------------------------

type Cell = StrictInt | float | StrictStr | None


class SqlInput(BaseModel, frozen=True, extra="forbid"):
    sql: str = Field(min_length=1)
    params: dict[str, StrictInt | StrictStr | None] = Field(default_factory=dict)


class SqlRows(BaseModel, frozen=True):
    """A query's columns, its rows in SQLite's order, and which cap ended the rows early (`null`: every row is here)."""

    columns: list[str]
    rows: list[list[Cell]]
    truncated: Literal["rows", "bytes"] | None


BLOB = "A value is binary data (a blob), which cannot be sent. Select hex(value) instead."


def sql(ctx: OpContext, inp: SqlInput) -> SqlRows:
    read = ctx.ws.run_sql(UserSql(inp.sql), inp.params)
    if isinstance(read, MirrorUnavailable):
        raise unavailable(read)
    if isinstance(read, QueryRefused):
        raise error(ErrorCode.QUERY_REFUSED, QueryRefusedDetails(read.reason, read.message))
    rows: list[list[Cell]] = []
    for row in read.rows.rows:
        cells: list[Cell] = []
        for value in row:
            if isinstance(value, bytes):
                raise error(ErrorCode.QUERY_REFUSED, QueryRefusedDetails("invalid", BLOB))
            cells.append(value)
        rows.append(cells)
    ctx.answered(read.info.ledger_version)
    return SqlRows(columns=list(read.rows.columns), rows=rows, truncated=read.rows.truncated)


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
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (SCHEMA, SQL)
