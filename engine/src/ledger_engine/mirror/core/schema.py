"""The mirror's SQL surface: its tables, their columns and the DDL that creates them (ADR-0015, ADR-0048; spec
design/specs/mirror/README.md "Three layers" and surface.toml). Pure: names and text only.

Three layers per table: the base table `m_<name>` (internal; every column not stored elsewhere), the public view
`r_<name>` (the columns documented for user SQL), and the compatibility view under the v0.2.2 name (exactly v0.2.2's
columns, in v0.2.2's order, read from `r_<name>`; `meta` has no public view and its compatibility view reads
`m_meta`). Every view column is a plain reference to a base column, so it keeps the column's declared type and
affinity (README "Three layers"). A column stored elsewhere (`Column.stored_in`, S1022: `ledger_errors.entry_json`,
each distinct entry once in `m_ledger_error_entries`) is read by the public view through a `LEFT JOIN` on that
table's `id`, so the view keeps every row of its base table, in the base table's order.

This list is checked against `surface.toml` by `engine/tests/mirror/test_surface.py`, on the built file (BL-0057);
`engine/scripts/gen_mirror_ddl.py` writes the DDL snapshot `contracts/mirror-ddl.sql` from it (S0234). Base tables carry
no keys or constraints: a uniqueness constraint lost lots in v0.2.2 and would refuse legitimately shared TransactionIds
(BL-0059). Indexes come with the reads that need them (BL-0122); the first is `running_balances`' (S0319).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Final, Literal

type SqlType = Literal["TEXT", "INTEGER"]

TEXT: Final = "TEXT"
INTEGER: Final = "INTEGER"
SURFACE_VERSION: Final = 1


@dataclass(frozen=True, slots=True)
class Stored:
    """Where a column stored elsewhere lives (S1022): the column of the same name of the internal table
    `m_<table>`, in the row whose `id` is this table's `key` column (NULL there: the column is NULL)."""

    table: str
    key: str


@dataclass(frozen=True, slots=True)
class Column:
    name: str
    type: SqlType
    public: bool = True
    stored_in: Stored | None = None


@dataclass(frozen=True, slots=True)
class Table:
    """`name` is the public name (the `r_` view's suffix and the compatibility view); `legacy` the v0.2.2 columns, or
    None for a table v0.2.2 did not have (no compatibility view; S0243); `indexes` the base table's indexes, each
    a tuple of its columns, added only with the read that needs one (BL-0122)."""

    name: str
    columns: tuple[Column, ...]
    legacy: tuple[str, ...] | None
    indexes: tuple[tuple[str, ...], ...] = ()

    @property
    def base(self) -> str:
        return f"m_{self.name}"

    @property
    def view(self) -> str:
        return f"r_{self.name}"

    @property
    def public(self) -> tuple[Column, ...]:
        return tuple(c for c in self.columns if c.public)

    @property
    def base_columns(self) -> tuple[Column, ...]:
        """The base table's columns, in order: the columns not stored elsewhere (a row's layout)."""
        return tuple(c for c in self.columns if c.stored_in is None)


TABLES: Final[tuple[Table, ...]] = (
    Table(
        "postings",
        (
            Column("posting_id", INTEGER),
            Column("transaction_id", TEXT),
            Column("transaction_content_hash", TEXT),
            Column("transaction_date", TEXT),
            Column("transaction_flag", TEXT),
            Column("transaction_payee", TEXT),
            Column("transaction_narration", TEXT),
            Column("transaction_tags", TEXT),
            Column("transaction_links", TEXT),
            Column("account", TEXT),
            Column("account_type", TEXT),
            Column("amount", TEXT),
            Column("currency", TEXT),
            Column("cost_amount", TEXT),
            Column("cost_currency", TEXT),
            Column("cost_date", TEXT),
            Column("price_amount", TEXT),
            Column("price_currency", TEXT),
            Column("source_account", TEXT),
            Column("source_account_type", TEXT),
            Column("transaction_metadata_json", TEXT),
            Column("posting_metadata_json", TEXT),
            Column("document_count", INTEGER),
            Column("year", INTEGER),
            Column("month", INTEGER),
            Column("quarter", INTEGER),
            Column("year_month", TEXT),
            Column("account_kind", TEXT),
            Column("cost_label", TEXT),
            Column("transaction_ordinal", INTEGER),
            Column("transaction_key_digest", TEXT, public=False),
            Column("transaction_unbalanced_json", TEXT),
            Column("source_posting_index", INTEGER),
            Column("price_written", TEXT),
            Column("price_written_number", TEXT),
            Column("cost_written", TEXT),
            Column("cost_written_numbers", TEXT),
            Column("amount_auto", INTEGER),
        ),
        legacy=(
            "posting_id",
            "transaction_id",
            "transaction_content_hash",
            "transaction_date",
            "transaction_flag",
            "transaction_payee",
            "transaction_narration",
            "transaction_tags",
            "transaction_links",
            "account",
            "account_type",
            "amount",
            "currency",
            "cost_amount",
            "cost_currency",
            "price_amount",
            "price_currency",
            "source_account",
            "source_account_type",
            "transaction_metadata_json",
            "posting_metadata_json",
            "document_count",
            "year",
            "month",
            "quarter",
            "year_month",
        ),
    ),
    Table(
        "accounts",
        (
            Column("name", TEXT),
            Column("open_date", TEXT),
            Column("close_date", TEXT),
            Column("currencies_json", TEXT),
            Column("booking", TEXT),
            Column("metadata_json", TEXT),
            Column("account_kind", TEXT),
            Column("open_key_digest", TEXT, public=False),
            Column("close_key_digest", TEXT, public=False),
            Column("close_metadata_json", TEXT),
            Column("path_below_root", TEXT, public=False),
            Column("path_segments_json", TEXT, public=False),
        ),
        legacy=("name", "open_date", "close_date", "currencies_json", "booking", "metadata_json"),
    ),
    Table(
        "account_parents",
        (
            Column("name", TEXT, public=False),
            Column("account_kind", TEXT, public=False),
            Column("path_below_root", TEXT, public=False),
            Column("path_segments_json", TEXT, public=False),
        ),
        legacy=None,
    ),
    Table(
        "running_balances",
        (
            Column("account", TEXT),
            Column("commodity", TEXT),
            Column("date", TEXT),
            Column("posting_id", INTEGER),
            Column("units", TEXT),
            Column("cleared_units", TEXT),
        ),
        legacy=None,
        indexes=(("account", "commodity", "posting_id"),),  # `transactions.list`'s balance after a posting (S0319)
    ),
    Table(
        "commodities",
        (
            Column("code", TEXT),
            Column("declaration_date", TEXT),
            Column("name", TEXT),
            Column("asset_class", TEXT),
            Column("is_currency", INTEGER),
            Column("metadata_json", TEXT),
            Column("display_precision", INTEGER),
        ),
        legacy=("code", "declaration_date", "name", "asset_class", "is_currency", "metadata_json"),
    ),
    Table(
        "balance_assertions",
        (
            Column("id", INTEGER),
            Column("date", TEXT),
            Column("account", TEXT),
            Column("amount_number", TEXT),
            Column("amount_currency", TEXT),
            Column("tolerance", TEXT),
            Column("passed", INTEGER),
            Column("diff_number", TEXT),
            Column("diff_currency", TEXT),
            Column("metadata_json", TEXT),
            Column("pad_date", TEXT),
            Column("pad_source_account", TEXT),
            Column("key_digest", TEXT, public=False),
        ),
        legacy=(
            "id",
            "date",
            "account",
            "amount_number",
            "amount_currency",
            "tolerance",
            "passed",
            "diff_number",
            "diff_currency",
            "metadata_json",
            "pad_date",
            "pad_source_account",
        ),
    ),
    Table(
        "pad_directives",
        (
            Column("id", INTEGER),
            Column("date", TEXT),
            Column("account", TEXT),
            Column("source_account", TEXT),
            Column("metadata_json", TEXT),
            Column("key_digest", TEXT, public=False),
        ),
        legacy=("id", "date", "account", "source_account", "metadata_json"),
    ),
    Table(
        "prices",
        (
            Column("id", INTEGER),
            Column("date", TEXT),
            Column("base_currency", TEXT),
            Column("quote_number", TEXT),
            Column("quote_currency", TEXT),
            Column("metadata_json", TEXT),
        ),
        legacy=("id", "date", "base_currency", "quote_number", "quote_currency", "metadata_json"),
    ),
    Table(
        "notes",
        (
            Column("id", INTEGER),
            Column("date", TEXT),
            Column("account", TEXT),
            Column("comment", TEXT),
            Column("tags_json", TEXT),
            Column("links_json", TEXT),
            Column("metadata_json", TEXT),
            Column("key_digest", TEXT, public=False),
        ),
        legacy=("id", "date", "account", "comment", "tags_json", "links_json", "metadata_json"),
    ),
    Table(
        "events",
        (
            Column("id", INTEGER),
            Column("date", TEXT),
            Column("type", TEXT),
            Column("description", TEXT),
            Column("metadata_json", TEXT),
        ),
        legacy=("id", "date", "type", "description", "metadata_json"),
    ),
    Table(
        "documents",
        (
            Column("id", INTEGER),
            Column("date", TEXT),
            Column("account", TEXT),
            Column("filename", TEXT),
            Column("tags_json", TEXT),
            Column("links_json", TEXT),
            Column("metadata_json", TEXT),
            Column("source", TEXT),
            Column("key_digest", TEXT, public=False),
        ),
        legacy=("id", "date", "account", "filename", "tags_json", "links_json", "metadata_json"),
    ),
    Table(
        "custom_directives",
        (
            Column("id", INTEGER),
            Column("date", TEXT),
            Column("type", TEXT),
            Column("values_json", TEXT),
            Column("metadata_json", TEXT),
        ),
        legacy=("id", "date", "type", "values_json", "metadata_json"),
    ),
    Table(
        "stored_queries",
        (
            Column("id", INTEGER),
            Column("date", TEXT),
            Column("name", TEXT),
            Column("query_string", TEXT),
            Column("metadata_json", TEXT),
        ),
        legacy=("id", "date", "name", "query_string", "metadata_json"),
    ),
    Table(
        "ledger_options",
        (
            Column("key", TEXT),
            Column("value_json", TEXT),
        ),
        legacy=("key", "value_json"),
    ),
    Table(
        "ledger_profile",
        (Column("tolerance_multiplier", TEXT),),
        legacy=None,
    ),
    Table(
        "account_balances",
        (
            Column("account", TEXT),
            Column("currency", TEXT),
            Column("balance", TEXT),
            Column("transaction_count", INTEGER),
            Column("last_transaction_date", TEXT),
        ),
        legacy=("account", "currency", "balance", "transaction_count", "last_transaction_date"),
    ),
    Table(
        "lots",
        (
            Column("id", INTEGER),
            Column("account", TEXT),
            Column("units_number", TEXT),
            Column("units_currency", TEXT),
            Column("cost_number", TEXT),
            Column("cost_currency", TEXT),
            Column("acquisition_date", TEXT),
            Column("label", TEXT),
            Column("book_value", TEXT),
        ),
        legacy=(
            "id",
            "account",
            "units_number",
            "units_currency",
            "cost_number",
            "cost_currency",
            "acquisition_date",
            "label",
            "book_value",
        ),
    ),
    Table(
        "commodity_usage",
        (
            Column("code", TEXT),
            Column("transaction_count", INTEGER),
            Column("total_volume", TEXT),
            Column("first_seen", TEXT),
            Column("last_seen", TEXT),
        ),
        legacy=("code", "transaction_count", "total_volume", "first_seen", "last_seen"),
    ),
    Table(
        "ledger_errors",
        (
            Column("id", INTEGER),
            Column("source_file", TEXT),
            Column("line_number", INTEGER),
            Column("message", TEXT),
            Column("entry_json", TEXT, stored_in=Stored("ledger_error_entries", "entry_id")),
            Column("error_type", TEXT),
            Column("entry_id", INTEGER, public=False),
        ),
        legacy=("id", "source_file", "line_number", "message", "entry_json"),
    ),
    Table(
        "ledger_error_entries",
        (
            Column("id", INTEGER, public=False),
            Column("entry_json", TEXT, public=False),
        ),
        legacy=None,
        indexes=(("id",),),
    ),
    Table(
        "training_data",
        (
            Column("id", INTEGER),
            Column("description", TEXT),
            Column("category", TEXT),
        ),
        legacy=("id", "description", "category"),
    ),
    Table(
        "meta",
        (
            Column("key", TEXT, public=False),
            Column("value", TEXT, public=False),
        ),
        legacy=("key", "value"),
    ),
)
BY_NAME: Final = {t.name: t for t in TABLES}


def _names(columns: tuple[Column, ...] | tuple[str, ...]) -> str:
    return ", ".join(c if isinstance(c, str) else c.name for c in columns)


def index_statements() -> list[str]:
    """Each base table's indexes, named `i_<table>_<n>` counting from 1 in the table's order. The build runs them after
    the rows are in (an index built once is cheaper than one kept up row by row)."""
    return [
        f"CREATE INDEX i_{t.name}_{n} ON {t.base} ({', '.join(columns)})"
        for t in TABLES
        for n, columns in enumerate(t.indexes, start=1)
    ]


def _public_view(t: Table) -> str:
    """`r_<name>`: the public columns read from the base table, or, when one is stored elsewhere, from the base table
    `t` and each table its stored columns live in (`s1`, `s2`, ... in the order first named), joined `LEFT` on that
    table's `id`, so every base row stays, in its order. Each column is a plain reference (README "Three layers")."""
    stored = list(dict.fromkeys(c.stored_in for c in t.public if c.stored_in is not None))
    # S608: every name is a constant of TABLES above, none comes from a ledger or a user.
    if not stored:
        return f"CREATE VIEW {t.view} AS SELECT {_names(t.public)} FROM {t.base}"  # noqa: S608
    alias = {s: f"s{n}" for n, s in enumerate(stored, start=1)}
    columns = ", ".join(f"t.{c.name}" if c.stored_in is None else f"{alias[c.stored_in]}.{c.name}" for c in t.public)
    joins = "".join(f" LEFT JOIN m_{s.table} AS {a} ON {a}.id = t.{s.key}" for s, a in alias.items())
    return f"CREATE VIEW {t.view} AS SELECT {columns} FROM {t.base} AS t{joins}"  # noqa: S608


def statements(*, indexes: bool = True) -> list[str]:
    """The DDL, one statement each: the base tables, their indexes (unless `indexes` is False), then the public views,
    then the compatibility views."""
    out = [
        f"CREATE TABLE {t.base} (\n" + ",\n".join(f"  {c.name} {c.type}" for c in t.base_columns) + "\n)"
        for t in TABLES
    ]
    if indexes:
        out += index_statements()
    out += [_public_view(t) for t in TABLES if t.public]
    out += [
        f"CREATE VIEW {t.name} AS SELECT {_names(t.legacy)} FROM {t.view if t.public else t.base}"  # noqa: S608
        for t in TABLES
        if t.legacy is not None
    ]
    return out


def ddl() -> str:
    """The whole DDL as one script (the snapshot's body, and what `export_version` hashes)."""
    return "".join(f"{s};\n" for s in statements())


EXPORT_VERSION: Final = hashlib.sha256(ddl().encode("utf-8")).hexdigest()
"""The `meta` table's `export_version`: a hash of this DDL (surface.toml `meta`)."""
