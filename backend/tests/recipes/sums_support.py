"""Frames for the tests of the functions that sum (S2526), and a book whose spending is in one currency."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from app.recipes.core.frames import Cell, Column, Frame
from app.recipes.core.functions import apply
from app.recipes.core.issues import Issue
from tests.recipes.ledger_support import Book, txn

SPENDING = Book(
    txns=(
        txn(
            "2026-01-02",
            ("Assets:Bank", "1000.00", "USD"),
            ("Assets:Old", "50.00", "USD"),
            ("Equity:O", "-1050", "USD"),
        ),
        txn("2026-01-10", ("Expenses:Food", "120.10", "USD"), ("Assets:Bank", "-120.10", "USD")),
        txn("2026-01-11", ("Expenses:Rent", "400.00", "USD"), ("Assets:Bank", "-400.00", "USD")),
        txn("2026-02-10", ("Expenses:Food", "80.20", "USD"), ("Assets:Bank", "-80.20", "USD")),
        txn("2026-02-11", ("Expenses:Rent", "400.00", "USD"), ("Assets:Bank", "-400.00", "USD")),
        txn("2026-02-12", ("Expenses:Air", "250.55", "USD"), ("Assets:Bank", "-250.55", "USD")),
        txn("2026-03-10", ("Expenses:Air", "-250.55", "USD"), ("Assets:Bank", "250.55", "USD")),
        txn("2026-03-11", ("Expenses:Food", "0.05", "USD"), ("Assets:Bank", "-0.05", "USD")),
    ),
    closed={"Assets:Old": "2026-01-15"},
)
"""Bank holds 479.90, -250.85 and -0.35 at the ends of January, February and March, and Old 50.00."""

MONEY = (
    Column("account", "account"),
    Column("period", "text"),
    Column("currency", "text"),
    Column("amount", "money", "currency"),
)
HELD = (
    Column("account", "account"),
    Column("period", "text", period=True),
    Column("period_from", "date", period=True),
    Column("period_to", "date", period=True),
    Column("currency", "text"),
    Column("balance", "money", "currency", "period_to"),
)
"""A `balance` series, as the `ledger` step types it."""


def money(*rows: tuple[Cell, ...], columns: Sequence[Column] = MONEY) -> Frame:
    return Frame("rows", tuple(columns), rows)


ENDS = {"2026-01": "2026-01-31", "2026-02": "2026-02-28", "2026-03": "2026-03-31"}


def held(*rows: tuple[str, str, str, str | None]) -> Frame:
    """Balances: (account, month, currency, amount)."""
    return Frame("rows", HELD, tuple((a, m, f"{m}-01", ENDS[m], c, n) for a, m, c, n in rows))


def tried(
    fn: str, frame: Frame, operating: Sequence[str] = ("USD",), /, **args: Any
) -> tuple[Frame | None, list[tuple[str, str, dict[str, Any]]]]:
    """`operating`: the ledger's default currencies."""
    issues: list[Issue] = []
    got = apply(fn, frame, args, ("steps", 0), issues.append, operating)
    return got, [(one.code.value, one.path.removeprefix("/steps/0"), dict(one.args)) for one in issues]


def made(fn: str, frame: Frame, operating: Sequence[str] = ("USD",), /, *, unknown: int = 0, **args: Any) -> Frame:
    """The frame, after what it says it left out."""
    got, said = tried(fn, frame, operating, **args)
    assert said == ([("UNKNOWN_LEFT_OUT", "", {"count": unknown})] if unknown else [])
    assert got is not None
    return got


def refused(fn: str, frame: Frame, **args: Any) -> tuple[str, str]:
    """The one issue's code and place."""
    got, said = tried(fn, frame, **args)
    assert got is None
    ((code, path, _),) = said
    return code, path.removeprefix("/args")


def names(frame: Frame) -> list[str]:
    return [column.name for column in frame.columns]
