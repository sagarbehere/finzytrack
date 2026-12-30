"""A synthetic mirror of transactions for the list and totals tests (S0231), from the build's own DDL snapshot
(`contracts/mirror-ddl.sql`), with rows written as the engine's build writes them (`ledger_engine.mirror.core.rows
.posting_rows`): the transaction's columns repeated on each posting (its ordinal is its position in the list), its
metadata with the entry's `filename` and `lineno` (Beancount's location keys), tags and links as sorted JSON arrays,
amounts as plain decimal text. The ledgers are synthetic (INV-23). The real build is checked by
`test_totals_oracle.py`, through the real engine.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.workspaces.access import Open, WorkspaceKey
from app.workspaces.containers import GenerationFloors, WorkspaceContainer
from tests.api.support import FakeContainer, FixedAccess, body, client, create_app
from tests.mirror.support import META, make_mirror, publish
from tests.ops.dispatcher_support import Everyone

K = WorkspaceKey("000000000000000a")
V1 = "1/sha256:" + "1" * 64
V2 = "2/sha256:" + "2" * 64
GEN1 = "gen-1-" + "a" * 16 + ".db"
GEN2 = "gen-2-" + "b" * 16 + ".db"


@dataclass(frozen=True)
class P:
    """One posting: account, amount and commodity (None: Beancount left it without units), and the rest."""

    account: str
    amount: str | None
    commodity: str | None = "EUR"
    meta: dict[str, Any] | None = None
    cost: tuple[str, str] | None = None
    price: tuple[str, str] | None = None
    kind: str | None = "same"  # the mirror's canonical kind: "same" = the written root (a default ledger)
    written: tuple[Any, ...] = (None,) * 6  # the as-written columns (S0318): index, price form and number, cost form
    # and numbers (JSON text), amount_auto


@dataclass(frozen=True)
class T:
    """One transaction."""

    date: str
    payee: str | None
    narration: str
    postings: tuple[P, ...]
    flag: str = "*"
    tags: tuple[str, ...] = ()
    links: tuple[str, ...] = ()
    meta: dict[str, Any] = field(default_factory=dict[str, Any])
    id: str | None = None
    lineno: int | None = None  # the entry's line in its metadata (default: its own); a pad's transactions share one
    content: str | None = None  # the content hash's input (default: one of its own); alike twins share one
    key: str | None = "own"  # the parse's key digest: "own" = one of its own; None: no parsed entry stands there
    unbalanced: list[dict[str, str]] | None = None  # the mirror's mark: the commodities it is off in


def key_digest(t: T, line: int) -> str | None:
    """The key digest the mirror holds for `t`, the `line`-th transaction (`T.key`)."""
    return hashlib.sha256(f"key|{line}".encode()).hexdigest() if t.key == "own" else t.key


def rows_of(txns: list[T]) -> list[tuple[Any, ...]]:
    out: list[tuple[Any, ...]] = []
    for line, t in enumerate(txns, start=1):
        meta = {"filename": "/books/main.beancount", "lineno": t.lineno or line * 10, **t.meta}
        digest = hashlib.sha256((t.content or f"{t.date}|{t.payee}|{t.narration}|{line}").encode()).hexdigest()
        unbalanced = None if t.unbalanced is None else json.dumps(t.unbalanced)
        docs = sum(1 for k in t.meta if k.startswith("document"))
        for p in t.postings:
            root = p.account.split(":")[0]
            kind = root if p.kind == "same" else p.kind
            pmeta = {"filename": "/books/main.beancount", "lineno": line * 10 + 1, **(p.meta or {})}
            out.append(
                (
                    len(out) + 1,
                    t.id or digest,
                    digest,
                    t.date,
                    t.flag,
                    t.payee,
                    t.narration,
                    json.dumps(sorted(t.tags)),
                    json.dumps(sorted(t.links)),
                    p.account,
                    root,
                    p.amount,
                    p.commodity if p.amount is not None else None,
                    None if p.cost is None else p.cost[0],
                    None if p.cost is None else p.cost[1],
                    None if p.cost is None else t.date,
                    None if p.price is None else p.price[0],
                    None if p.price is None else p.price[1],
                    json.dumps(meta),
                    json.dumps(pmeta),
                    docs,
                    kind,
                    line,
                    key_digest(t, line),
                    unbalanced,
                    *p.written,
                )
            )
    return out


def running_of(txns: list[T]) -> list[tuple[Any, ...]]:
    """The running balances the engine's build writes for `txns` (`rows.running_balance_rows`, S0319): per posting with
    units and per account at or above its account, the balance with sub-accounts in its commodity after it, and the
    same leaving out `!` transactions; `posting_id` counted as `rows_of` counts it."""
    sums: dict[tuple[str, str], tuple[Decimal, Decimal]] = {}
    out: list[tuple[Any, ...]] = []
    posting_id = 0
    for t in txns:
        for p in t.postings:
            posting_id += 1
            if p.amount is None or p.commodity is None:
                continue
            parts = p.account.split(":")
            for end in range(len(parts), 0, -1):
                name = ":".join(parts[:end])
                total, cleared = sums.get((name, p.commodity), (Decimal(0), Decimal(0)))
                total += Decimal(p.amount)
                if t.flag != "!":
                    cleared += Decimal(p.amount)
                sums[(name, p.commodity)] = (total, cleared)
                out.append((name, p.commodity, t.date, posting_id, format(total, "f"), format(cleared, "f")))
    return out


COLUMNS = (
    "posting_id, transaction_id, transaction_content_hash, transaction_date, transaction_flag, transaction_payee,"
    " transaction_narration, transaction_tags, transaction_links, account, account_type, amount, currency,"
    " cost_amount, cost_currency, cost_date, price_amount, price_currency, transaction_metadata_json,"
    " posting_metadata_json, document_count, account_kind, transaction_ordinal, transaction_key_digest,"
    " transaction_unbalanced_json, source_posting_index, price_written, price_written_number, cost_written,"
    " cost_written_numbers, amount_auto"
)


def write_mirror(
    path: Path,
    txns: list[T],
    *,
    version: str = V1,
    accounts: Sequence[tuple[str, str | None, str, str | None]] | None = None,
    parents: Sequence[tuple[str, str | None]] | None = None,
    documents: Sequence[tuple[str, str]] = (),
    commodities: Sequence[tuple[str, int | None]] = (),
    extra: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
) -> None:
    """`parents` are `m_account_parents` rows (name, kind), written as given: the build derives them (S0243).
    `documents` are `m_documents` rows (account, date); `commodities` are `m_commodities` rows (code,
    display_precision) (S0324). `extra` holds more rows by table, each a mapping of its columns (S0325: the rows
    `accounts.get` reads, as the build writes them). `m_ledger_profile` holds the build's one row at the default
    multiplier 0.5 unless `extra` gives its rows (S0328)."""
    make_mirror(path, meta=[(k, version if k == "ledger_version" else v) for k, v in META])
    con = sqlite3.connect(path)
    try:
        con.execute("DELETE FROM m_postings")
        marks = ", ".join("?" for _ in COLUMNS.split(","))
        con.executemany(f"INSERT INTO m_postings ({COLUMNS}) VALUES ({marks})", rows_of(txns))  # noqa: S608 (test)
        con.executemany(  # an `open` with no currency list: the build writes `[]` (S0325 reads it)
            "INSERT INTO m_accounts (name, account_kind, open_date, close_date, currencies_json)"
            " VALUES (?, ?, ?, ?, '[]')",
            accounts or [],
        )
        con.executemany("INSERT INTO m_account_parents (name, account_kind) VALUES (?, ?)", parents or [])
        con.executemany("INSERT INTO m_running_balances VALUES (?, ?, ?, ?, ?, ?)", running_of(txns))
        con.executemany("INSERT INTO m_documents (account, date) VALUES (?, ?)", documents)
        con.executemany("INSERT INTO m_commodities (code, display_precision) VALUES (?, ?)", commodities)
        if "m_ledger_profile" not in (extra or {}):  # the build writes its one row on every load (S0322)
            con.execute("INSERT INTO m_ledger_profile (tolerance_multiplier) VALUES ('0.5')")
        for table, rows in (extra or {}).items():
            for row in rows:
                columns = ", ".join(row)
                marks = ", ".join("?" for _ in row)
                con.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", list(row.values()))  # noqa: S608 (test)
        con.commit()
    finally:
        con.close()


class Rig:
    """A workspace container over a mirror folder whose current entry names GEN1; `swap` names GEN2."""

    def __init__(
        self,
        tmp: Path,
        txns: list[T],
        accounts: Sequence[tuple[str, str | None, str, str | None]] | None = None,
        parents: Sequence[tuple[str, str | None]] | None = None,
        documents: Sequence[tuple[str, str]] = (),
        commodities: Sequence[tuple[str, int | None]] = (),
        extra: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    ):
        from app.mirror.files import mirror_dir

        self.folder = Path(mirror_dir(tmp / "cache", K))
        self.folder.mkdir(parents=True)
        for name, version in ((GEN1, V1), (GEN2, V2)):
            write_mirror(
                self.folder / name,
                txns,
                version=version,
                accounts=accounts,
                parents=parents,
                documents=documents,
                commodities=commodities,
                extra=extra,
            )
        publish(self.folder, GEN1)
        self.floors = GenerationFloors(Everyone())
        self.container = FakeContainer(FixedAccess(Open(K)))
        self.container.containers[K] = WorkspaceContainer(K, str(self.folder), self.floors)

    def rewrite(self, name: str, txns: list[T], version: str) -> None:
        (self.folder / name).unlink()
        write_mirror(self.folder / name, txns, version=version)

    def swap(self, name: str) -> None:
        publish(self.folder, name)

    def get(self, op: str, **params: Any) -> Any:
        """The answer's body (status 200 asserted); `params` go in the query string."""
        r = self.request(op, **params)
        assert r.status_code == 200, r.text
        return body(r)

    def request(self, op: str, **params: Any) -> Any:
        app = create_app(lambda: self.container)
        return client(app, raise_app_exceptions=False).get(f"/api/w/{K}/ops/{op}", params=params)


def refusal(response: Any) -> tuple[int, str, Any]:
    error = body(response)["error"]
    return response.status_code, error["code"], error["details"]
