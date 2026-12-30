"""Helpers other test modules use, moved out of `tests.ledger.test_balance_add` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ledger_engine.ledger import contract
from ledger_engine.ledger.core import balance_add
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.policy import DESKTOP
from tests.ledger.contract_support import (
    baseline,
)
from tests.ledger.txn_add_support import beancount_sums

MAIN = (
    'option "operating_currency" "EUR"\n'
    "2024-01-01 open Assets:Bank EUR,USD\n"
    "2024-01-01 open Equity:Adjustments\n"
    "2024-01-01 open Income:Salary\n"
    "\n"
    '2024-01-05 * "Employer" "pay"\n'
    "  Assets:Bank  100.00 EUR\n"
    "  Income:Salary  -100.00 EUR\n"
)


def req(**over: Any) -> dict[str, Any]:
    """A check of 100.00 EUR at the start of 2024-02-01 (the end of 2024-01-31), no pad."""
    base: dict[str, Any] = {
        "account": "Assets:Bank",
        "date": "2024-02-01",
        "amounts": [{"number": "100.00", "commodity": "EUR"}],
        "pad_from": None,
    }
    return {**base, **over}


def amt(number: str = "100.00", commodity: str = "EUR") -> dict[str, Any]:
    return {"number": number, "commodity": commodity}


def write(tmp_path: Path, files: Mapping[str, str] | None = None, main: str = MAIN) -> tuple[str, dict[str, bytes]]:
    folder = tmp_path / "L"
    folder.mkdir()
    texts = {"main.beancount": main, **(files or {})}
    for name, text in texts.items():
        (folder / name).write_bytes(text.encode())
    root = str(folder / "main.beancount")
    return root, {str(folder / n): (folder / n).read_bytes() for n in texts}


def prepare(
    root: str, current: Mapping[str, bytes], request: Mapping[str, Any]
) -> contract.Prepared | contract.Refused:
    made = balance_add.produce(se.Snapshot(current), request, root)
    if isinstance(made, se.Refusal):
        return contract.Refused("plan", str(made.reason), made.path, made.detail)
    return contract.prepare(current, made, root, baseline(root), DESKTOP, baseline_sums=beancount_sums(root))


def texts(**over: Any) -> tuple[str, ...]:
    r = balance_add.request_of(req(**over))
    assert isinstance(r, balance_add.Request), r
    return balance_add.texts_of(r)
