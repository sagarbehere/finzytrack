"""Which codes the ledger states (`app.mirror.listing.knows_currency`; S1520, BL-1564), on a mirror the real engine
built: one code per place a ledger file can state one in, so a place whose shape the build changes fails here
(INV-23: the ledger is synthetic).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.workspaces.containers import PinnedRead
from tests.ops.operations_real_engine_support import LINEAGE
from tests.transactions.totals_oracle_support import running

pytestmark = [
    pytest.mark.needs_process_control,  # the real engine, through an EngineClient the container holds
    pytest.mark.cap("CAP-IMP-ANCHOR-CHECK"),
]

LEDGER = """\
option "operating_currency" "OPERATING"
option "inferred_tolerance_default" "TOLERANCE:0.01"
option "inferred_tolerance_default" "*:0.001"
option "display_precision" "PRECISION:0.01"
2020-01-01 commodity DECLARED
  sold-as: 10 METAAMOUNT
  also: METACODE
2020-01-01 open Assets:A
2020-01-01 open Assets:B OPENED,OPENED.TOO
2020-01-01 open Assets:Gone CLOSED
2020-01-02 close Assets:Gone
2020-01-01 open Equity:O
2020-01-03 * "units, cost and total cost"
  Assets:A   1 UNITS {2 COSTS}
  Assets:A   1 UNITS {{2 COSTS}}
  Equity:O  -4 COSTS
2020-01-03 * "price"
  Assets:A   1 PRICED @ 2 PRICES
  Equity:O  -2 PRICES
2020-01-03 * "does not balance"
  Assets:A  1 UNBALANCED
2020-01-03 price BASE 5 QUOTE
2020-01-04 balance Assets:A 0 ASSERTED
2020-01-04 custom "budget" Assets:A "10 QUOTED" 10 CUSTOM
"""
STATED = (
    *("OPERATING", "TOLERANCE", "PRECISION", "DECLARED", "OPENED", "OPENED.TOO", "CLOSED", "UNITS", "COSTS"),
    *("PRICED", "PRICES", "UNBALANCED", "BASE", "QUOTE", "ASSERTED", "CUSTOM"),
)
NOT_STATED = (
    *("METAAMOUNT", "METACODE", "QUOTED"),  # text beside the books, or in them
    *("opened", "OPENED\u200b", "OPENED ", "OPENE", "OPENED,OPENED.TOO", "custom", "TOLERANCE:0.01", "operating"),
    *("*", "NOTHING", "0.01", "10", "%", ""),  # an option's wildcard, Beancount's own default, and numbers
)


def test_every_place_the_ledger_states_a_code_counts_and_nothing_near_one(tmp_path: Path) -> None:
    folder = tmp_path / "Books"
    (folder / ".finzytrack").mkdir(parents=True)
    (folder / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}'
    )
    (folder / "main.beancount").write_text(LEDGER, encoding="utf-8")
    with running(folder, tmp_path) as user:
        key = user.current_workspace().key
        assert key is not None
        workspace = user.workspace(key)
        assert workspace is not None
        read = workspace.pinned()
        assert isinstance(read, PinnedRead)
        reader = read.reader
        assert [c for c in STATED if reader.knows_currency(c) is not True] == []
        assert [c for c in NOT_STATED if reader.knows_currency(c) is not False] == []
