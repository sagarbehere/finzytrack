"""@characterization: v0.3's XLS/XLSX import against v0.4's spreadsheet reader on the same files (A-import slice I2,
IR9; review:L4 L4.M5; inventory V 3.17; S0296).

`V03` is what v0.3's own parser gave: `frontend/src/composables/useXlsParser.ts` (`parseXlsContent`, its logic
verbatim with the TypeScript types removed) and `utils/money.ts` (`toMoney`, `neg`, `abs`, `sign`), run under node
24.21 with the legacy worktree's xlsx (SheetJS) 0.18.5 and decimal.js 10.6.0 (legacy HEAD 0b2f855d, read only) on the
files `tests/importing/sheets.py` builds (S0296, 2026-12-11). v0.3 wrote amounts without their scale, so they are
compared by value. Its readings of the same sheets saved as XLSX and as the old binary XLS (BIFF8, written with xlwt
1.3.0) were identical on every file; v0.4 reads XLSX only for now (BL-0512), so the files here are XLSX.

v0.4 gives the same date, amount, payee and memo for every row v0.3 read right. Each other row is a listed difference:
v0.3 read a cell as the sheet showed it (SheetJS `raw: false`), so it dropped a typed date its format showed in
another order than the rule's (`3/3/26`, `04-Mar-2026` under `%d-%m-%Y`), read 0.05 shown as `5%` as 5, 123456 shown as
`1.23E+05` as 1.2305, 1234.567 shown as `1234.57` as 1234.57, wrote a 13-digit number in a text column as
`1.23457E+12`, and dropped a serial number in the date column silently (INV-14). v0.4 reads a typed cell as what it
is (`app.importing.core.sheet_rows`) and lists what it cannot read.
"""

from __future__ import annotations

import io
from datetime import date
from decimal import Decimal

import pytest

from app.importing.adapters.spreadsheet import open_spreadsheet
from app.importing.core.buckets import Line, Rejected, RowOutcome
from app.importing.core.tabular import ColumnsNotConfirmed, read_rows
from app.importing.rules.model import RuleRead, read_rule
from tests.importing import sheets
from tests.importing.sheets import Sheet, xlsx

pytestmark = [pytest.mark.cap("CAP-IMP-XLS"), pytest.mark.closes("L4.M5")]

# (date, amount, payee, narration, memo) as v0.3's parseXlsContent returned them, in its order.
type V03Line = tuple[str, str, str, str, str]
V03: dict[str, list[V03Line]] = {
    "axis-nre": [
        ("2026-03-02", "-12000", "CHQ PAID HOUSE PAINTER", "", "000101"),
        ("2026-03-03", "150000", "INWARD REMITTANCE", "", ""),
        ("2026-03-04", "-59", "BANK CHARGES", "", ""),
        ("2026-03-05", "-42.5", "UPI/P2M/REF0002/TEA STALL", "", ""),
    ],
    "axis-nro": [
        ("2026-03-02", "-420", "UPI/P2M/REF0001/CORNER BAKERY", "", ""),
        ("2026-03-04", "85000", "NEFT/SALARY NORTHWIND", "", ""),
        ("2026-03-06", "-25000", "IMPS/P2A/RENT", "", ""),
        ("2026-03-07", "312.4", "INT.CREDIT", "", ""),
    ],
    "icici-current": [
        ("2026-03-02", "125000", "NEFT-NORTHWIND", "", "C0001"),
        ("2026-03-05", "-18000", "GST PAYMENT", "", ""),
        ("2026-03-09", "-40000.5", "OFFICE RENT", "", ""),
    ],
    "icici-savings": [
        ("2026-03-02", "-2000", "ATM WDL", "", ""),
        ("2026-03-03", "91000.75", "SALARY", "", ""),
        ("2026-03-08", "-1234.56", "ELECTRICITY", "", ""),
    ],
    "edge": [
        ("2026-03-02", "-42.5", "TYPED DMY", "", "neg grouped"),
        ("2026-03-05", "0.3", "FLOAT NOISE", "", "noise"),
        ("2026-03-06", "1234.57", "MORE DECIMALS", "", "more decimals than shown"),
        ("2026-03-07", "1234.5", "GENERAL", "", "000101"),
        ("2026-03-08", "1000", "INT", "", "TRUE"),
        ("2026-03-09", "12345678.9", "BIG", "", "1.23457E+12"),
        ("2026-03-10", "7", "DATETIME", "", "with time"),
        ("2026-03-11", "-10", "AFTER BLANK", "", "text amount"),
        ("2026-03-12", "125000", "LAKH", "", "indian"),
        ("2026-03-13", "5", "PCT", "", "percent"),
        ("2026-03-14", "1.2305", "SCI", "", "scientific"),
        ("2026-03-15", "99.5", "CURRENCY", "", "currency text"),
        ("2026-03-16", "-5", "NEG RED", "", "red"),
    ],
    "offset": [("2026-03-02", "-42.5", "TYPED DMY", "", "neg grouped")],
}

FILES: dict[str, tuple[list[Sheet], dict[str, object], int]] = {
    "axis-nre": ([sheets.AXIS_NRE], sheets.AXIS_NRE_RULE, 7),
    "axis-nro": ([sheets.AXIS_NRO_COVER, sheets.AXIS_NRO], sheets.AXIS_NRO_RULE, 7),
    "icici-current": ([sheets.ICICI_CURRENT], sheets.ICICI_CURRENT_RULE, 10),
    "icici-savings": ([sheets.ICICI_SAVINGS], sheets.ICICI_SAVINGS_RULE, 9),
    "edge": ([sheets.EDGE], sheets.EDGE_RULE, 4),
    "offset": ([sheets.OFFSET], sheets.EDGE_RULE, 4),
}

# Payee -> (what v0.4 reads instead: a line's (date, amount, memo) or a rejection's reason; why).
DIFFERENCES: dict[tuple[str, str], tuple[tuple[str, str, str] | str, str]] = {
    ("edge", "FORMAT 14"): (("2026-03-03", "1234.50", "format 14 date"), "a typed date is its day (v0.3: dropped)"),
    ("edge", "MON NAME"): (("2026-03-04", "-1234.50", "parens format"), "a typed date is its day (v0.3: dropped)"),
    ("edge", "MORE DECIMALS"): (
        ("2026-03-06", "1234.567", "more decimals than shown"),
        "a money cell under a rule with no currency keeps its stored value (S0320 fix round 1, V2; BL-0535)",
    ),
    ("edge", "BIG"): (("2026-03-09", "12345678.90", "1234567890123"), "a number cell's every digit"),
    ("edge", "SERIAL IN DATE"): ("date_not_in_format", "listed, never dropped (INV-14)"),
    ("edge", "PCT"): (("2026-03-13", "0.05", "percent"), "the cell holds 0.05 (v0.3: 5, a hundredfold)"),
    ("edge", "SCI"): (("2026-03-14", "123456", "scientific"), "every digit (v0.3: 1.2305 from 1.23E+05)"),
    ("offset", "FORMAT 14"): (("2026-03-03", "1234.50", "format 14 date"), "a typed date is its day"),
    ("offset", "MON NAME"): (("2026-03-04", "-1234.50", "parens format"), "a typed date is its day"),
}


def read(name: str) -> list[RowOutcome]:
    book, base, columns = FILES[name]
    rule = read_rule({**base, "column_count": columns})
    assert isinstance(rule, RuleRead), rule
    result = read_rows(open_spreadsheet(io.BytesIO(xlsx(*book)), rule.rule), rule.rule)
    assert not isinstance(result, ColumnsNotConfirmed)
    return list(result)


def payee_of(outcome: RowOutcome) -> str:
    """The payee cell of a rejected row (column 2), from its text for the window."""
    assert isinstance(outcome, Rejected)
    assert outcome.raw_line is not None
    return outcome.raw_line.text.split(",")[1]


@pytest.mark.parametrize("name", sorted(FILES))
def test_v04_reads_what_v03_read_right_and_each_difference_is_listed(name: str) -> None:
    out = read(name)
    v04 = {o.payee.text: o for o in out if isinstance(o, Line)}
    rejected = {payee_of(o): o for o in out if isinstance(o, Rejected)}
    v03 = {payee: (when, amount, memo) for when, amount, payee, _narration, memo in V03[name]}
    for payee in sorted(set(v03) | set(v04) | set(rejected)):
        difference = DIFFERENCES.get((name, payee))
        if difference is None:
            when, amount, memo = v03[payee]
            line = v04[payee]
            assert (line.date, line.amount, line.memo.text) == (date.fromisoformat(when), Decimal(amount), memo)
            continue
        expected, _why = difference
        if isinstance(expected, str):
            assert rejected[payee].why == expected
            continue
        when, amount, memo = expected
        line = v04[payee]
        assert (line.date, line.memo.text) == (date.fromisoformat(when), memo)
        assert line.amount == Decimal(amount)
        assert str(line.amount) == amount  # the written scale
        if payee in v03:
            assert Decimal(v03[payee][1]) != line.amount or v03[payee][2] != memo
