"""@characterization: v0.3's CSV import against v0.4's reader on the same files (A-import slice I1; L3-11, L4-03,
L4-04; inventory V 3.12-3.18).

`V03` is what v0.3's own parser gave: `frontend/src/composables/useCsvParser.ts` (`parseCsvContent`, its logic
verbatim with the TypeScript types removed) and `utils/money.ts` (`toMoney`, `neg`, `abs`, `sign`), run under node
24 with the legacy worktree's PapaParse 5.5.3 and decimal.js 10.6.0 (legacy HEAD 0b2f855d, read only) on the
fixtures of `statements.py` (S0282, 2026-12-10). v0.3 wrote amounts without their scale (`-42.5`), so they are
compared by value.

v0.4 gives the same date, amount, payee, narration and memo for every row v0.3 read correctly. Every other row is a
listed difference with the spec line behind it:
- F1, INV-14 (V 3.13): v0.3 dropped unreadable rows silently; v0.4 rejects them with the column and the reason, or
  names them as not transactions;
- F6, L3-11 (V 3.15): v0.3 lost the `Dr` and U+2212 signs, garbled `1.23E+05`, read `12,50` as 1250 under a `.`
  rule and dropped a trailing minus; v0.4 reads each sign and refuses the rest;
- L4-03 (V 3.14): a `0.00` credit beside a real debit was +0.00; it is the debit;
- L3-11: v0.3 accepted `31/02/2026` and read `06/03/2026 10:22` by its prefix; v0.4 refuses both; v0.3's CSV reader
  knew no `%b`, so every row of such a rule was dropped.
"""

from __future__ import annotations

import csv
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from app.domain.parse import (
    AMOUNT_SCIENTIFIC,
    AMOUNT_SEPARATORS,
    DATE_NO_SUCH_DAY,
    DATE_NOT_IN_FORMAT,
)
from app.domain.text import UntrustedText
from app.importing.core.buckets import Line, NotTransaction, NotTransactionWhy, Rejected, RowOutcome
from app.importing.core.csv_rows import csv_rows
from app.importing.core.tabular import ColumnsNotConfirmed, read_rows
from app.importing.rules.model import RuleRead, TabularRule, read_rule
from tests.importing import statements

pytestmark = [pytest.mark.closes("L3-11"), pytest.mark.closes("L4-03"), pytest.mark.cap("CAP-IMP-CSV")]

# (date, amount, payee, narration, memo) as v0.3's parseCsvContent returned them, in its order.
V03: dict[str, list[tuple[str, str, str, str, str]]] = {
    "BOFA_CHECKING": [
        ("2026-03-02", "-42.5", "CORNER BAKERY", "", ""),
        ("2026-03-03", "-18.2", "CITY TRANSIT", "", ""),
        ("2026-03-05", "2400", "PAYROLL NORTHWIND LTD", "", ""),
        ("2026-03-07", "-96.1", "GREEN GROCER", "", ""),
        ("2026-03-07", "-12", "MUSEUM CAFE", "", ""),
        ("2026-03-10", "-250", "TRANSFER TO SAVINGS", "", ""),
        ("2026-03-12", "-63.75", "POWER AND LIGHT CO", "", ""),
        ("2026-03-14", "-389", "AUTO LOAN PAYMENT", "", ""),
    ],
    "AXIS_NRO": [
        ("2026-03-02", "-420", "UPI/P2M/REF0001/CORNER BAKERY", "", ""),
        ("2026-03-04", "85000", "NEFT/SALARY NORTHWIND", "", ""),
        ("2026-03-05", "0", "ATM-CASH WDL", "", ""),
        ("2026-03-06", "-25000", "IMPS/P2A/RENT", "", ""),
        ("2026-02-31", "-100", "ROW WITH AN IMPOSSIBLE DATE", "", ""),
        ("2026-03-07", "312.4", "INT.CREDIT", "", ""),
    ],
    "AXIS_NRE": [
        ("2026-03-02", "-12000", "CHQ PAID HOUSE PAINTER", "", "000101"),
        ("2026-03-03", "150000", "INWARD REMITTANCE", "", ""),
        ("2026-03-04", "-59", "BANK CHARGES", "", ""),
    ],
    "EDGE": [
        ("2026-03-02", "1234", "SHOP A", "a Dr suffix", ""),
        ("2026-03-03", "45", "SHOP B", "a Unicode minus", ""),
        ("2026-03-04", "1.2305", "SHOP C", "scientific notation", ""),
        ("2026-03-05", "-12", "SHOP D", "parentheses", ""),
        ("2026-02-31", "10", "SHOP E", "an impossible date", ""),
        ("2026-03-06", "11", "SHOP F", "a date with a time", ""),
        ("2026-03-09", "1250", "SHOP J", "a decimal comma under a dot rule", ""),
        ("2026-03-10", "1234.56", "SHOP K", "a currency symbol", ""),
        ("2026-03-11", "5", "SHOP L", "a plus sign", ""),
        ("2026-03-12", "500", "SHOP M", "a Cr suffix", ""),
        ("2026-03-13", "7", "SHOP N", "a whole number", ""),
        ("2026-03-05", "8", "SHOP O", "a one-digit day and month", ""),
    ],
    "COMMA": [
        ("2026-03-03", "-12", "SHOP Q", "", ""),
        ("2026-03-04", "1234.5", "SHOP R", "", ""),
    ],
    "MONTHS": [],
}

# The rows where v0.4 differs on purpose: payee → (v0.4's amount, or the rejection's reason code).
DIFFERENCES: dict[str, dict[str, str]] = {
    "BOFA_CHECKING": {},
    "AXIS_NRO": {"ATM-CASH WDL": "-5000.00", "ROW WITH AN IMPOSSIBLE DATE": DATE_NO_SUCH_DAY.why},
    "AXIS_NRE": {},
    "EDGE": {
        "SHOP A": "-1234.00",
        "SHOP B": "-45.00",
        "SHOP C": AMOUNT_SCIENTIFIC.why,
        "SHOP E": DATE_NO_SUCH_DAY.why,
        "SHOP F": DATE_NOT_IN_FORMAT.why,
        "SHOP J": AMOUNT_SEPARATORS.why,
    },
    "COMMA": {},
    "MONTHS": {},
}

# Rows v0.3 dropped silently that v0.4 reads as lines: payee → (date, amount).
NOW_READ: dict[str, dict[str, tuple[date, str]]] = {
    "COMMA": {"SHOP P": (date(2026, 3, 2), "-1234.56")},
    "MONTHS": {"SHOP S": (date(2026, 10, 5), "-20.00"), "SHOP T": (date(2026, 10, 6), "-21.00")},
}

FILES: dict[str, tuple[str, dict[str, Any]]] = {
    "BOFA_CHECKING": (statements.BOFA_CHECKING_CSV, statements.BOFA_CHECKING_RULE),
    "AXIS_NRO": (statements.AXIS_NRO_CSV, statements.AXIS_NRO_RULE),
    "AXIS_NRE": (statements.AXIS_NRE_CSV, statements.AXIS_NRE_RULE),
    "EDGE": (statements.EDGE_CSV, statements.EDGE_RULE),
    "COMMA": (statements.COMMA_CSV, statements.COMMA_RULE),
    "MONTHS": (statements.MONTHS_CSV, statements.MONTHS_RULE),
}


def rule_of(name: str) -> TabularRule:
    read = read_rule(FILES[name][1])
    assert isinstance(read, RuleRead)
    return read.rule


def read_v04(name: str) -> list[RowOutcome]:
    rule = rule_of(name)
    data = FILES[name][0].encode(rule.encoding)
    out = read_rows(lambda start, end: csv_rows([data], rule.encoding, rule.separator, start, end), rule)
    assert not isinstance(out, ColumnsNotConfirmed), out
    return list(out)


def payee_of(outcome: Line | Rejected, rule: TabularRule) -> str:
    if isinstance(outcome, Line):
        return outcome.payee.text
    assert rule.columns.payee is not None
    return next(csv.reader([outcome.raw_line.text], delimiter=rule.separator))[rule.columns.payee - 1].strip()


@pytest.mark.parametrize("name", sorted(FILES))
def test_v04_reads_every_row_v03_read_correctly_and_differs_only_where_listed(name: str) -> None:
    rule = rule_of(name)
    by_payee = {payee_of(o, rule): o for o in read_v04(name) if isinstance(o, Line | Rejected)}
    for when, amount, payee, narration, memo in V03[name]:
        got = by_payee.pop(payee)
        expected = DIFFERENCES[name].get(payee)
        if expected is None:
            assert isinstance(got, Line), (payee, got)
            assert (got.date.isoformat(), got.amount) == (when, Decimal(amount))
            assert (got.narration.text, got.memo.text) == (narration, memo)
        elif isinstance(got, Rejected):
            assert got.why == expected, payee
        else:
            assert got.amount == Decimal(expected) != Decimal(amount), payee
            assert str(got.amount) == expected
    now_read = NOW_READ.get(name, {})
    assert {p: (o.date, str(o.amount)) for p, o in by_payee.items() if isinstance(o, Line)} == now_read
    assert all(not isinstance(o, Line) for p, o in by_payee.items() if p not in now_read)


def test_the_rows_v03_dropped_are_named_or_rejected_never_lost() -> None:
    """F1 (V 3.13): EDGE's rows with no amount, no date and a word for an amount, each listed as could not be read
    (owner, 2026-12-10: a dated row with no number where the money goes is listed)."""
    out = {o.row: o for o in read_v04("EDGE")}
    assert all(isinstance(out[n], Rejected) for n in (8, 9, 10))
    assert {n: (out[n].column, out[n].why) for n in (8, 9, 10)} == {  # type: ignore[union-attr]
        8: (2, "amount_missing"),  # 07/03/2026, no amount
        9: (1, "date_empty"),  # no date, 13.00
        10: (2, "amount_missing"),  # "abc" in the amount column
    }
    assert out[1] == NotTransaction(1, NotTransactionWhy.HEADER, raw_line=UntrustedText("Date,Amount,Payee,Narration"))
