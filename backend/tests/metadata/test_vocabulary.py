"""`metadata.vocabulary` (S0327; A-accounts AC1d, B.2's `metadata.vocabulary` row, G1-G5, MR15, BI-Q2, MR3-21, MR3-24).

Spec: one read serves New and Edit, Investments' forms and an AI: for each account key Finzytrack knows, its spellings
(ADR-0026: kebab case first, the released snake_case read too), label, one-line hint, kind, known values with their
labels (`cd` "CD or fixed deposit", BI-Q2), the condition it needs, the accounts it belongs to (G5: an Assets account
whose currencies are all currencies; an Income account) and, for an account field, the kinds it may name (G4); each of
Beancount's booking methods with its line, AVERAGE unavailable with Beancount's reason (G3, ADR-0031); and the
ledger's own default method. The registry is `app.domain.account_keys` (S0325's records, extended), the methods
`app.domain.booking`. The mirror is synthetic, its option row as the build writes it
(`ledger_engine.mirror.core.rows.option_rows`: Python's text of Beancount's enum, JSON-quoted); the real build is
`test_vocabulary_engine.py`.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from app.platform.errors import ErrorCode
from tests.transactions.support import GEN1, GEN2, Rig, refusal

pytestmark = [pytest.mark.op("metadata.vocabulary"), pytest.mark.cap("CAP-INV-SETUP-META")]

OP = "metadata.vocabulary"

CASH = {"kinds": ["Assets"], "cash_only": True}
INCOME = {"kinds": ["Income"], "cash_only": False}

FIELDS: list[dict[str, Any]] = [
    {
        "key": "account-type",
        "spellings": ["account-type"],
        "label": "Account type",
        "hint": "Used for: grouping your cash and deposits, and interest earned, in your dashboards.",
        "kind": "list",
        "values": [
            {"value": "checking", "label": "Checking"},
            {"value": "savings", "label": "Savings"},
            {"value": "cd", "label": "CD or fixed deposit"},
            {"value": "bond", "label": "Bond"},
            {"value": "cash", "label": "Cash"},
        ],
        "requires": None,
        "applies_to": CASH,
        "account_kinds": None,
    },
    {
        "key": "interest-rate",
        "spellings": ["interest-rate", "interest_rate"],
        "label": "Interest rate",
        "hint": "Used for: the stated rate, in your dashboards.",
        "kind": "percent",
        "values": None,
        "requires": {"key": "account-type", "values": ["checking", "savings", "cd", "bond"]},
        "applies_to": CASH,
        "account_kinds": None,
    },
    {
        "key": "maturity-date",
        "spellings": ["maturity-date", "maturity_date"],
        "label": "Matures on",
        "hint": "Used for: the maturity date, in your dashboards.",
        "kind": "date",
        "values": None,
        "requires": {"key": "account-type", "values": ["cd", "bond"]},
        "applies_to": CASH,
        "account_kinds": None,
    },
    {
        "key": "interest-account",
        "spellings": ["interest-account", "interest_account"],
        "label": "Interest income account",
        "hint": (
            "Used for: interest earned, in your dashboards. The Income account that records this account's interest."
        ),
        "kind": "account",
        "values": None,
        "requires": {"key": "account-type", "values": ["savings", "cd", "bond"]},
        "applies_to": CASH,
        "account_kinds": ["Income"],
    },
    {
        "key": "income-type",
        "spellings": ["income-type"],
        "label": "Income type",
        "hint": "Used for: telling interest from dividends, in your dashboards.",
        "kind": "list",
        "values": [
            {"value": "interest", "label": "Interest"},
            {"value": "dividend", "label": "Dividend"},
            {"value": "capital-gains", "label": "Capital gains"},
            {"value": "rental", "label": "Rental"},
            {"value": "royalty", "label": "Royalty"},
            {"value": "business", "label": "Business"},
            {"value": "salary", "label": "Salary"},
            {"value": "other", "label": "Other"},
        ],
        "requires": None,
        "applies_to": INCOME,
        "account_kinds": None,
    },
    {
        "key": "dividend-of",
        "spellings": ["dividend-of", "dividend_of"],
        "label": "Dividends of",
        "hint": "Used for: dividends in your returns. The commodity that pays them.",
        "kind": "commodity",
        "values": None,
        "requires": {"key": "income-type", "values": ["dividend"]},
        "applies_to": INCOME,
        "account_kinds": None,
    },
]

BOOKING: list[dict[str, Any]] = [
    {
        "method": "STRICT",
        "label": "STRICT",
        "line": "A sale must name its lot when more than one could match.",
        "available": True,
        "why_not": None,
    },
    {
        "method": "STRICT_WITH_SIZE",
        "label": "STRICT_WITH_SIZE",
        "line": "Like STRICT, but a lot of exactly the sold size is taken.",
        "available": True,
        "why_not": None,
    },
    {
        "method": "NONE",
        "label": "NONE",
        "line": "No lot matching: a sale may leave mixed lots, and gains are not tracked.",
        "available": True,
        "why_not": None,
    },
    {
        "method": "AVERAGE",
        "label": "AVERAGE",
        "line": "Sell at the average cost of all lots.",
        "available": False,
        "why_not": "Average cost is not offered: Finzytrack keeps each lot's own cost.",
    },
    {"method": "FIFO", "label": "FIFO", "line": "Sell the oldest lots first.", "available": True, "why_not": None},
    {"method": "LIFO", "label": "LIFO", "line": "Sell the newest lots first.", "available": True, "why_not": None},
    {
        "method": "HIFO",
        "label": "HIFO",
        "line": "Sell the lots with the highest cost first.",
        "available": True,
        "why_not": None,
    },
]


def rig(tmp: Path, value_json: str | None = '"Booking.STRICT"') -> Rig:
    """A mirror whose `booking_method` option row holds `value_json` (None: no row), beside another option."""
    options = [{"key": "operating_currency", "value_json": '["EUR"]'}]
    if value_json is not None:
        options.append({"key": "booking_method", "value_json": value_json})
    return Rig(tmp, [], extra={"m_ledger_options": options})


def test_the_fields_spellings_labels_kinds_values_conditions_and_scope(tmp_path: Path) -> None:
    answer = rig(tmp_path).get(OP)["data"]
    assert answer["fields"] == FIELDS
    assert set(answer) == {"fields", "booking", "default_booking"}


def test_the_booking_methods_in_beancounts_order_with_average_unavailable(tmp_path: Path) -> None:
    assert rig(tmp_path).get(OP)["data"]["booking"] == BOOKING


@pytest.mark.parametrize(("value_json", "method"), [('"Booking.STRICT"', "STRICT"), ('"Booking.FIFO"', "FIFO")])
def test_the_default_booking_is_the_ledgers_option(tmp_path: Path, value_json: str, method: str) -> None:
    assert rig(tmp_path, value_json).get(OP)["data"]["default_booking"] == method


def test_the_answer_follows_the_generation(tmp_path: Path) -> None:
    # the ledger's option changed on disk: the next generation answers its default
    r = rig(tmp_path, '"Booking.STRICT"')
    con = sqlite3.connect(r.folder / GEN2)
    con.execute("UPDATE m_ledger_options SET value_json = '\"Booking.HIFO\"' WHERE key = 'booking_method'")
    con.commit()
    con.close()
    assert r.get(OP)["data"]["default_booking"] == "STRICT"
    r.swap(GEN2)
    assert r.get(OP)["data"]["default_booking"] == "HIFO"


@pytest.mark.parametrize(
    "value_json",
    [
        None,  # no row: Beancount always has the option, so the mirror is not the build's
        '"FIFO"',  # not Python's text of the enum
        '"Booking.FIRST"',  # not one of Beancount's methods
        '"Booking.FIFO "',
        '"booking.FIFO"',
        '"Booking."',
        "7",
        "null",
        '["Booking.FIFO"]',
        "{not json",
    ],
)
def test_an_option_row_not_of_the_builds_form_is_never_a_guessed_default(
    tmp_path: Path, value_json: str | None
) -> None:
    status, code, _ = refusal(rig(tmp_path, value_json).request(OP))
    assert (status, code) == (503, ErrorCode.MIRROR_UNAVAILABLE)


def test_two_option_rows_are_not_the_builds(tmp_path: Path) -> None:
    r = rig(tmp_path, '"Booking.FIFO"')
    for name in (GEN1, GEN2):
        con = sqlite3.connect(r.folder / name)
        con.execute("INSERT INTO m_ledger_options (key, value_json) VALUES ('booking_method', '\"Booking.LIFO\"')")
        con.commit()
        con.close()
    status, code, _ = refusal(r.request(OP))
    assert (status, code) == (503, ErrorCode.MIRROR_UNAVAILABLE)
