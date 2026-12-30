"""Helpers other test modules use, moved out of `tests.importing.test_spreadsheet` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from tests.importing import sheets
from tests.importing.sheets import Sheet

D = Decimal


SEEDS: list[tuple[str, dict[str, object], list[Sheet], int, list[tuple[int, date, Decimal, str, str]]]] = [
    (
        "axis-nre",
        sheets.AXIS_NRE_RULE,
        [sheets.AXIS_NRE],
        7,
        [
            (18, date(2026, 3, 2), D("-12000.00"), "CHQ PAID HOUSE PAINTER", "000101"),
            (19, date(2026, 3, 3), D("150000.00"), "INWARD REMITTANCE", ""),
            (20, date(2026, 3, 4), D("-59.00"), "BANK CHARGES", ""),
            (21, date(2026, 3, 5), D("-42.50"), "UPI/P2M/REF0002/TEA STALL", ""),
        ],
    ),
    (
        "axis-nro",
        sheets.AXIS_NRO_RULE,
        [sheets.AXIS_NRO_COVER, sheets.AXIS_NRO],
        7,
        [
            (19, date(2026, 3, 2), D("-420.00"), "UPI/P2M/REF0001/CORNER BAKERY", ""),
            (20, date(2026, 3, 4), D("85000.00"), "NEFT/SALARY NORTHWIND", ""),
            (21, date(2026, 3, 6), D("-25000.00"), "IMPS/P2A/RENT", ""),
            (22, date(2026, 3, 7), D("312.40"), "INT.CREDIT", ""),
        ],
    ),
    (
        "icici-current",
        sheets.ICICI_CURRENT_RULE,
        [sheets.ICICI_CURRENT],
        10,
        [
            (18, date(2026, 3, 2), D("125000.00"), "NEFT-NORTHWIND", "C0001"),
            (19, date(2026, 3, 5), D("-18000.00"), "GST PAYMENT", ""),
            (20, date(2026, 3, 9), D("-40000.50"), "OFFICE RENT", ""),
        ],
    ),
    (
        "icici-savings",
        sheets.ICICI_SAVINGS_RULE,
        [sheets.ICICI_SAVINGS],
        9,
        [
            (14, date(2026, 3, 2), D("-2000"), "ATM WDL", ""),
            (15, date(2026, 3, 3), D("91000.75"), "SALARY", ""),
            (16, date(2026, 3, 8), D("-1234.56"), "ELECTRICITY", ""),
        ],
    ),
]
