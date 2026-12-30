"""Helpers other test modules use, moved out of `tests.ledger.test_txn_add` (S1063): a test module never imports another
(`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Any

import beancount.core.realization as realization
from beancount import loader
from beancount.core import data
from beancount.parser import parser

from ledger_engine.kernel import booked as bk
from ledger_engine.ledger.core import (
    effect,
)


def req(**over: Any) -> dict[str, Any]:
    """A 45.00 USD dinner paid by card, with the card's amount left out (the module docstring's example)."""
    base: dict[str, Any] = {
        "date": "2024-02-03",
        "flag": "*",
        "payee": "Corner Bistro",
        "narration": "Dinner",
        "tags": [],
        "links": [],
        "postings": [
            {"account": "Expenses:Food", "amount": "45.00", "commodity": "USD"},
            {"account": "Liabilities:Card", "amount": None, "commodity": None},
        ],
    }
    return {**base, **over}


def beancount_sums(root: str) -> bk.Sums:
    """Independent of `core.effect`: Beancount's own loader and its realization, each account's balance per
    commodity (the units of every position)."""
    entries, _, _ = loader.load_file(root)
    out: bk.Sums = {}

    def walk(real: realization.RealAccount) -> None:
        for pos in real.balance:
            key = (real.account, pos.units.currency)
            assert pos.units.number is not None
            out[key] = out.get(key, Decimal(0)) + pos.units.number
        for child in list(real.values()):
            walk(child)

    walk(realization.realize(entries))
    return out


def oracle_deltas(before: bk.Sums, after: bk.Sums) -> dict[tuple[str, str], Decimal]:
    keys = set(before) | set(after)
    deltas = {k: after.get(k, Decimal(0)) - before.get(k, Decimal(0)) for k in keys}
    return {k: v for k, v in deltas.items() if v != 0}


def ours(net: tuple[effect.Delta, ...] | None) -> dict[tuple[str, str], Decimal]:
    assert net is not None
    return {(d.account, d.commodity): Decimal(d.delta) for d in net}


def leg(account: str = "Expenses:Food", amount: str | None = "1.00", commodity: str | None = "USD") -> dict[str, Any]:
    return {"account": account, "amount": amount, "commodity": commodity}


def corpus_requests(current: Mapping[str, bytes]) -> list[tuple[str, dict[str, Any]]]:
    """Two additions per case on the first two accounts the case opens: one late (after every entry, its card leg left
    out), one on the first open's date (both amounts given; it may break assertions and pads, which the oracle then
    lists)."""
    opens = [e for p, b in current.items() for e in parser.parse_string(b.decode(), p)[0] if isinstance(e, data.Open)]
    first = opens[0]
    second = next(o for o in opens if o.account != first.account)
    commodity = (first.currencies or second.currencies or ["USD"])[0]
    late = req(
        date="2099-01-01",
        narration="s0235 late",
        postings=[leg(first.account, "12.34", commodity), leg(second.account, None, None)],
    )
    early = req(
        date=first.date.isoformat(),
        narration="s0235 early",
        payee=None,
        postings=[leg(first.account, "-7.5", commodity), leg(second.account, "7.5", commodity)],
    )
    return [("late", late), ("early", early)]
