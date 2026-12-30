"""Units at a day against Beancount's own inventory (S3001; I-investments D2, Finance meaning 1; BL-3001; INV-02,
INV-06).

`investments.holdings`' units, a deposit's balance and an institution's cash are each Assets account's positions at
the end of the day, at cost or not (`app.domain.investments.holdings.units_held` over `Reader.holdings`' postings).
They must equal bean-query's `units(sum(position))` per account and commodity at every day of
`corpora/vectors/lots/cases.toml` (`lots.json`'s `units`, by `scripts/oracle/gen_lots_vectors.py`), the scale
included; a commodity Beancount holds nothing of is at 0 here. Must-not-pass: units counted from the lots alone (a sale
written without cost, a pad of units and a gift at no cost are in `nocost.beancount`).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.domain.investments.holdings import units_held
from app.mirror.files import MirrorUnavailable
from app.mirror.listing import HoldingsFacts
from app.mirror.reader import Reader
from tests.investments.lots_oracle_support import LOTS, VECTORS, ledger_id, publishing

pytestmark = [
    pytest.mark.needs_process_control,  # the real engine, through an EngineClient the container holds
    pytest.mark.cap("CAP-INV-HOLDINGS-VIEW"),
    pytest.mark.inv("INV-02"),
    pytest.mark.inv("INV-06"),
]


def every_assets_account(facts: HoldingsFacts) -> list[str]:
    return [a.name for a in facts.accounts]


@pytest.mark.parametrize("ledger", sorted(VECTORS), ids=lambda n: ledger_id((LOTS / n, "")))
def test_units_at_past_days_equal_bean_query(ledger: str, tmp_path: Path) -> None:
    with publishing(LOTS / ledger, "main.beancount", tmp_path) as path:
        reader = Reader(path)
        for day, want in VECTORS[ledger]["units"].items():
            read = reader.holdings(date.fromisoformat(day), every_assets_account)
            assert not isinstance(read, MirrorUnavailable), read
            got = [[a, c, format(n, "f")] for (a, c), n in units_held(read[1]).items() if n != Decimal(0)]
            assert got == want, (ledger, day)


def test_the_units_vectors_hold_positions_with_no_cost() -> None:
    units = VECTORS["nocost.beancount"]["units"]
    lots = VECTORS["nocost.beancount"]["days"]
    # 8 VOO held: the 10 at cost and a sale of 2 written without cost; the lots alone say 10
    assert ["Assets:Broker:VOO", "VOO", "8"] in units["2024-03-01"]
    assert [lot[1] for lot in lots["2024-03-01"]] == ["10"]
    assert ["Assets:Broker:Gifted", "VOO", "3"] in units["2024-04-02"]  # a pad's units
    assert ["Assets:Broker:Gifted", "VOO", "4"] in units["2024-05-03"]  # emptied, then bought again: its own scale
