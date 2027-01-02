"""A synthetic mirror of a small book, for the `ledger` step's tests (S2522): postings, `open`s and `close`s, and the
running balances the engine's build writes from them (each account with its sub-accounts;
`design/specs/mirror/README.md`, "Running balances"). Everything in it is invented; the figures the tests expect are
worked out by hand."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import MAX_PREC, Context, Decimal, Inexact
from pathlib import Path
from typing import Any

from tests.mirror.support import DDL, META
from tests.recipes.run_support import V1, Rig, board, card

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
KINDS = {k: k for k in ("Assets", "Liabilities", "Equity", "Income", "Expenses")}

type Leg = tuple[str, str, str] | tuple[str, str, str, Mapping[str, Any]]
"""(account, amount, currency), and the posting's own metadata as the mirror holds it"""


@dataclass(frozen=True)
class Txn:
    date: str
    legs: tuple[Leg, ...]
    flag: str = "*"
    payee: str | None = None
    narration: str = ""
    tags: Sequence[str] = ()
    links: Sequence[str] = ()
    meta: Mapping[str, Any] = field(default_factory=dict[str, Any])


def txn(date: str, *legs: Leg, **more: Any) -> Txn:
    return Txn(date, legs, **more)


def written(meta: Mapping[str, Any]) -> str:
    """Metadata as the build writes it: Beancount's own two keys first."""
    return json.dumps({"filename": "/books/main.beancount", "lineno": 7, **meta})


# Checking is 1,620.00 - 450.00 + 30.00 = 1,200.00 at the end of March, and Old 50.00 (Part A's example of `balance`).
BOOK: tuple[Txn, ...] = (
    txn(
        "2026-01-01",
        ("Assets:Bank:Checking", "1620.00", "USD"),
        ("Assets:Bank:Old", "50.00", "USD"),
        ("Equity:Opening", "-1670.00", "USD"),
    ),
    txn("2026-03-05", ("Expenses:Groceries", "450.00", "USD"), ("Assets:Bank:Checking", "-450.00", "USD")),
    txn("2026-03-20", ("Expenses:Groceries", "-30.00", "USD"), ("Assets:Bank:Checking", "30.00", "USD")),
    txn("2026-03-25", ("Income:Salary", "-5000.00", "USD"), ("Assets:Cash", "5000.00", "USD")),
    txn(
        "2026-03-28",
        ("Expenses:Food", "8.00", "USD"),
        ("Expenses:Food:Dining", "12.00", "USD"),
        ("Liabilities:Card", "-20.00", "USD"),
    ),
    txn("2026-04-02", ("Expenses:Food:Dining", "700.00", "INR"), ("Liabilities:Card", "-700.00", "INR")),
    txn("2026-11-10", ("Expenses:Gym", "45.00", "USD"), ("Assets:Bank:Checking", "-45.00", "USD"), flag="!"),
    # after today, 2026-12-14
    txn("2026-12-20", ("Expenses:Rent", "900.00", "USD"), ("Assets:Bank:Checking", "-900.00", "USD")),
    txn("2026-12-28", ("Expenses:Groceries", "10.00", "USD"), ("Assets:Bank:Checking", "-10.00", "USD")),
    txn("2027-01-05", ("Expenses:Rent", "900.00", "USD"), ("Assets:Bank:Checking", "-900.00", "USD")),
)


@dataclass(frozen=True)
class Book:
    txns: Sequence[Txn] = BOOK
    closed: Mapping[str, str] = field(default_factory=lambda: {"Assets:Bank:Old": "2026-02-01"})
    operating: Sequence[str] = ("USD",)
    kinds: Mapping[str, str] = field(default_factory=lambda: KINDS)
    opened: Sequence[str] = ()
    """Accounts opened and never posted to."""
    unopened: Sequence[str] = ()
    """Accounts with postings and no `open` (an error of the ledger)."""
    opens: Mapping[str, Mapping[str, Any]] = field(default_factory=dict[str, Mapping[str, Any]])
    """The metadata of an account's `open`."""

    def build(self, path: Path) -> None:
        con = sqlite3.connect(path)
        con.executescript(DDL.read_text(encoding="utf-8"))
        posted = {account for t in self.txns for account, *_ in t.legs}
        names = sorted((posted | set(self.opened)) - set(self.unopened))
        ups = {up for name in names for up in above(name)} - set(names)

        def kind(name: str) -> str | None:
            return self.kinds.get(name.split(":")[0])

        con.executemany(
            "INSERT INTO m_accounts (name, account_kind, open_date, close_date, metadata_json, path_below_root,"
            " path_segments_json) VALUES (?, ?, '2020-01-01', ?, ?, ?, ?)",
            [(n, kind(n), self.closed.get(n), written(self.opens.get(n, {})), *below(n)) for n in names],
        )
        con.executemany(
            "INSERT INTO m_account_parents VALUES (?, ?, ?, ?)", [(n, kind(n), *below(n)) for n in sorted(ups)]
        )
        sums: dict[tuple[str, str], tuple[Decimal, Decimal]] = {}
        at = 0
        exact = Context(prec=MAX_PREC, traps=[Inexact])
        for ordinal, t in enumerate(sorted(self.txns, key=lambda t: t.date), start=1):
            for account, amount, currency, *own in t.legs:
                at += 1
                con.execute(
                    "INSERT INTO m_postings (posting_id, transaction_ordinal, transaction_date, transaction_flag, year,"
                    " account, account_kind, amount, currency, transaction_payee, transaction_narration,"
                    " transaction_tags, transaction_links, transaction_metadata_json, posting_metadata_json)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        at,
                        ordinal,
                        t.date,
                        t.flag,
                        int(t.date[:4]),
                        account,
                        kind(account),
                        amount,
                        currency,
                        t.payee,
                        t.narration,
                        json.dumps(sorted(t.tags)),
                        json.dumps(sorted(t.links)),
                        written(t.meta),
                        written(own[0] if own else {}),
                    ),
                )
                for name in (account, *above(account)):
                    units, cleared = sums.get((name, currency), (Decimal(0), Decimal(0)))
                    units = exact.add(units, Decimal(amount))
                    cleared = cleared if t.flag == "!" else exact.add(cleared, Decimal(amount))
                    sums[name, currency] = units, cleared
                    con.execute(
                        "INSERT INTO m_running_balances VALUES (?, ?, ?, ?, ?, ?)",
                        (name, currency, t.date, at, f"{units:f}", f"{cleared:f}"),
                    )
        con.execute(
            "INSERT INTO m_ledger_options VALUES ('operating_currency', ?)", (json.dumps(list(self.operating)),)
        )
        con.executemany(
            "INSERT INTO m_meta (key, value) VALUES (?, ?)", [(k, V1 if k == "ledger_version" else v) for k, v in META]
        )
        con.commit()
        con.close()


def below(name: str) -> tuple[str | None, str | None]:
    """The two columns of a name's path, as the engine's build writes them (README "Account paths")."""
    parts = name.split(":")[1:]
    return (":".join(parts), json.dumps(parts, ensure_ascii=False)) if parts else (None, None)


def above(name: str) -> list[str]:
    parts = name.split(":")
    return [":".join(parts[:n]) for n in range(1, len(parts))]


def rig(tmp: Path, book: Book | None = None, now: datetime = NOW) -> Rig:
    return Rig(tmp, now, build=(book or Book()).build)


def step(sid: str = "main", /, **spec: Any) -> dict[str, Any]:
    """A `ledger` step; `start` and `end` are its `from` and `to`, which Python keeps for itself."""
    for ours, key in (("start", "from"), ("end", "to")):
        if ours in spec:
            spec[key] = spec.pop(ours)
    return {"id": sid, "kind": "ledger", "ledger": spec}


def table(got: dict[str, Any], *columns: str) -> list[tuple[Any, ...]]:
    """The card's rows, only `columns` of them, in that order."""
    assert got["frame"] is not None, got["issues"]
    names = [c["name"] for c in got["frame"]["columns"]]
    return [tuple(row[names.index(c)] for c in columns) for row in got["frame"]["rows"]]


__all__ = ["BOOK", "NOW", "Book", "Txn", "board", "card", "rig", "step", "table", "txn"]
