"""Helpers other test modules use, moved out of `tests.importing.test_parse_file` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from pathlib import Path

from tests.importing.ofx_files import bank, trn, v1
from tests.transactions.support import P, T

ACCOUNTS = [
    ("Assets:Bank:Checking", "Assets", "2026-01-01", None),
    ("Liabilities:Card", "Liabilities", "2026-01-01", None),
    ("Expenses:Food", "Expenses", "2026-01-01", None),
    ("Assets:Late", "Assets", "2026-03-05", None),
    ("Assets:Closed", "Assets", "2025-01-01", "2026-03-05"),
    ("Assets:Twin", "Assets", "2026-01-01", None),
    ("Equity:Opening", "Equity", "2026-01-01", None),
]


META = {
    "Assets:Bank:Checking": {"ofx-bank-id": "OLD-0001 CHK-0042", "account_number": "0042"},
    "Liabilities:Card": {"ofx-bank-id": "CARD-0007"},
    "Assets:Twin": {"ofx-bank-id": "TWIN-0001"},
    "Assets:Late": {"ofx-bank-id": "TWIN-0001"},
}


LEDGER = [
    T(
        "2026-03-01",
        "Opening",
        "",
        (P("Assets:Bank:Checking", "1000.00"), P("Equity:Opening", "-1000.00")),
    ),
]


LINES = (
    trn("-12.50", "CORNER BAKERY", "20260304", "F-1"),
    trn("2400.00", "PAYROLL", "20260305", "F-2", kind="CREDIT"),
    trn("-3.00", "COFFEE", "20260306", "F-3"),
)


def write(tmp: Path, data: bytes, name: str = "march.ofx") -> str:
    path = tmp / name
    path.write_bytes(data)
    return str(path)


def ofx(*lines: str, acct: str = "CHK-0042", end: str = "20260316", balance: str | None = None) -> bytes:
    return v1(bank(*lines, acct=acct, end=end, balance=balance))
