"""A synthetic mirror of a small book of holdings (S2532): postings with their costs, prices and the commodities' marks,
beside what `ledger_support.Book` writes. Everything in it is invented."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import override

from tests.recipes.ledger_support import Book, Txn

CASH: Mapping[str, bool] = {"USD": True, "EUR": True, "INR": True}


def cost(said: str) -> dict[str, str]:
    """A posting's cost, `cost("200.00 USD")`: a fourth part of its leg, which `Held` moves to the cost's columns."""
    return {"held": said}


@dataclass(frozen=True)
class Held(Book):
    """`Book` with `prices` (`2026-02-02 VTI 110 USD`, in entry order) and `marks`: every commodity not in them is a
    holding."""

    prices: Sequence[str] = ()
    marks: Mapping[str, bool] = field(default_factory=lambda: CASH)

    @override
    def build(self, path: Path) -> None:
        super().build(path)
        con = sqlite3.connect(path)
        con.execute(
            "UPDATE m_postings SET cost_amount = substr(said, 1, instr(said, ' ') - 1),"
            " cost_currency = substr(said, instr(said, ' ') + 1), cost_date = '2026-01-05'"
            " FROM (SELECT posting_id AS id, json_extract(posting_metadata_json, '$.held') AS said FROM m_postings)"
            " WHERE posting_id = id AND said IS NOT NULL"
        )
        codes = {code for t in self.txns for _, _, code, *_ in t.legs} | set(self.marks)
        con.executemany(
            "INSERT INTO m_commodities (code, is_currency) VALUES (?, ?)",
            [(code, int(self.marks.get(code, False))) for code in sorted(codes)],
        )
        con.executemany(
            "INSERT INTO m_prices (id, date, base_currency, quote_number, quote_currency) VALUES (?, ?, ?, ?, ?)",
            [(n, *line.split()) for n, line in enumerate(self.prices, start=1)],
        )
        con.commit()
        con.close()


__all__ = ["CASH", "Held", "Txn", "cost"]
