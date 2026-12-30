"""The Transactions search finds a tiny metadata number as the user wrote it, through the real mirror (S1024, broad
review A-8, R-35; owner, 2026-12-19: "Option 2" of `design/inbox/answered/20261218-mirror-json-decimal-spelling.md`).

Beancount parses `rate: 0.00000001` as a Decimal whose Python text is `1E-8`; the mirror's metadata JSON now holds it
in plain notation, so the search box (`text`) and the metadata filter (`meta_key`, `meta_value`) find it by what the
ledger says. Here the product's own engine opens the ledger as a workspace and publishes its mirror (as
`test_totals_oracle.py`). The ledger is synthetic (INV-23).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.ops.operations_real_engine_support import LINEAGE
from tests.transactions.totals_oracle_support import call, running

pytestmark = [
    pytest.mark.needs_process_control,  # the real engine, through an EngineClient the container holds
    pytest.mark.op("transactions.list"),
    pytest.mark.cap("CAP-TXN-QUERY"),
]

LEDGER = """option "operating_currency" "EUR"
2024-01-01 open Assets:Wallet
2024-01-01 open Assets:Bank
2024-01-01 open Expenses:Fees

2024-02-01 * "Exchange" "tiny rate"
  rate: 0.00000001
  Assets:Wallet   0.00000002 BTC
  Expenses:Fees  -0.00000002 BTC

2024-02-02 * "Shop" "bigger rate"
  rate: 0.5
  Expenses:Fees   1.00 EUR
  Assets:Bank    -1.00 EUR
"""


def books(root: Path) -> Path:
    folder = root / "Books"
    (folder / ".finzytrack").mkdir(parents=True)
    (folder / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}'
    )
    (folder / "main.beancount").write_text(LEDGER, encoding="utf-8")
    return folder


def narrations(answer: Any) -> list[str]:
    return sorted(item.narration for item in answer.data.items)


def test_a_tiny_metadata_number_is_found_as_written(tmp_path: Path) -> None:
    with running(books(tmp_path), tmp_path) as user:
        assert narrations(call(user, "transactions.list", {"text": "0.00000001"})) == ["tiny rate"]
        assert narrations(call(user, "transactions.list", {"meta_key": "rate", "meta_value": "0.00000001"})) == [
            "tiny rate"
        ]
        # Near misses (EP-29): the exponent form is not what the ledger says, and another value is another number.
        assert narrations(call(user, "transactions.list", {"text": "1E-8"})) == []
        assert narrations(call(user, "transactions.list", {"meta_key": "rate", "meta_value": "0.00000002"})) == []
        assert narrations(call(user, "transactions.list", {"meta_key": "rate", "meta_value": "0.5"})) == ["bigger rate"]
