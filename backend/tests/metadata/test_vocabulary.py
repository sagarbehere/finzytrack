"""`metadata.vocabulary` (S0327; A-accounts AC1d, B.2's `metadata.vocabulary` row, G1-G5, MR15, BI-Q2, MR3-21, MR3-24).

Spec: one read serves New and Edit, Investments' forms and an AI: for each account key Finzytrack knows, its spellings
(ADR-0026: kebab case first, the released snake_case read too), label, one-line hint, kind, known values with their
labels (`cd` "CD or fixed deposit", BI-Q2), the condition it needs, the accounts it belongs to (G5: an Assets account
whose currencies are all currencies; an Income account) and, for an account field, the kinds it may name (G4); each of
Beancount's booking methods with its line, AVERAGE unavailable with Beancount's reason (G3, ADR-0031); and the ledger's
own default method. The registry is `app.domain.account_keys` (S0325's records, extended), the methods
`app.domain.booking`. S3001 (I-investments D2, [JR2-T11], [JR-M5]): each field says where it is written (`scope`:
`open`, `commodity` or `transaction`), its `applies_to` says `holds_security` too, and `many` marks a value of several
separated by spaces; Investments' sixteen keys follow v0.3's six. The mirror is synthetic, its option row as the build
writes it (`ledger_engine.mirror.core.rows.option_rows`: Python's text of Beancount's enum, JSON-quoted); the real build
is `test_vocabulary_engine.py`."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from app.platform.errors import ErrorCode
from tests.transactions.support import GEN1, GEN2, Rig, refusal

pytestmark = [pytest.mark.op("metadata.vocabulary"), pytest.mark.cap("CAP-INV-SETUP-META")]

OP = "metadata.vocabulary"

CASH: dict[str, Any] = {"kinds": ["Assets"], "cash_only": True, "holds_security": False}
SECURITY: dict[str, Any] = {"kinds": ["Assets"], "cash_only": False, "holds_security": True}
ASSETS: dict[str, Any] = {"kinds": ["Assets"], "cash_only": False, "holds_security": False}
HELD: dict[str, Any] = {"kinds": ["Assets", "Liabilities"], "cash_only": False, "holds_security": False}
INCOME: dict[str, Any] = {"kinds": ["Income"], "cash_only": False, "holds_security": False}
NONE: dict[str, Any] = {"kinds": [], "cash_only": False, "holds_security": False}


def item(key: str, scope: str, label: str, hint: str, kind: str, applies_to: dict[str, Any], **more: Any) -> Any:
    """One field as the answer gives it: `more` sets `spellings` (default: the key alone), `values` (pairs),
    `requires`, `account_kinds` and `many`."""
    values = more.get("values")
    return {
        "key": key,
        "scope": scope,
        "spellings": more.get("spellings", [key]),
        "label": label,
        "hint": hint,
        "kind": kind,
        "values": None if values is None else [{"value": v, "label": lab} for v, lab in values],
        "requires": more.get("requires"),
        "applies_to": applies_to,
        "account_kinds": more.get("account_kinds"),
        "many": more.get("many", False),
    }


FIELDS: list[dict[str, Any]] = [
    {
        "scope": "open",
        "many": False,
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
        "scope": "open",
        "many": False,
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
        "scope": "open",
        "many": False,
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
        "scope": "open",
        "many": False,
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
        "scope": "open",
        "many": False,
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
        "scope": "open",
        "many": False,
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
    # Investments' keys (S3001; I-investments B.2's row, ADR-0026 (3), (6), (8)-(10); [JR2-T11], [JR-M5])
    item(
        "folio",
        "open",
        "Folio",
        "Used for: matching a CAS to this account. One folio number, or several separated by spaces.",
        "text",
        SECURITY,
        many=True,
    ),
    item(
        "demat-account",
        "open",
        "Demat account",
        "Used for: matching a demat statement to this account.",
        "text",
        SECURITY,
    ),
    item(
        "cash-position",
        "open",
        "Counted as cash",
        "Used for: marking your broker's cash. The currencies and funds its statement lists as cash, separated by"
        " spaces.",
        "commodity",
        ASSETS,  # any Assets account: a broker's cash account or a one-account broker (§3 [D7])
        many=True,
    ),
    item(
        "paid-into",
        "open",
        "Interest lands in",
        "Used for: the account this deposit's interest is paid into.",
        "account",
        CASH,
        requires={"key": "account-type", "values": ["cd", "bond"]},
        account_kinds=["Assets"],
    ),
    item(
        "renewed-from",
        "open",
        "Renewed from",
        "Used for: the deposit term this one renewed.",
        "account",
        CASH,
        requires={"key": "account-type", "values": ["cd", "bond"]},
        account_kinds=["Assets"],
    ),
    item(
        "institution",
        "open",
        "Held at",
        "Used for: grouping your holdings by where they are held and who sends their statement.",
        "text",
        HELD,
    ),
    item("name", "commodity", "Name", "Used for: a readable name next to the code.", "text", NONE),
    item(
        "asset-class",
        "commodity",
        "Kind",
        "Used for: grouping your holdings by kind, and allocation in your dashboards.",
        "list",
        NONE,
        values=[
            ("stock", "Stock"),
            ("etf", "ETF"),
            ("mutual-fund", "Mutual fund"),
            ("bond", "Bond"),
            ("treasury-bill", "Treasury bill"),
            ("cd", "CD"),
            ("i-bond", "I Bond"),
            ("money-market", "Money market"),
            ("gold", "Gold"),
            ("other", "Other"),
        ],
    ),
    item(
        "exposure",
        "commodity",
        "Exposure",
        "Used for: allocation by exposure in your dashboards.",
        "list",
        NONE,
        values=[
            ("equity", "Equity"),
            ("debt", "Debt"),
            ("hybrid", "Hybrid"),
            ("gold", "Gold"),
            ("cash", "Cash"),
            ("real-estate", "Real estate"),
        ],
    ),
    item(
        "fetch-symbol",
        "commodity",
        "Price source",
        "Used for: Update prices. The symbol or scheme code a price service knows this holding by.",
        "text",
        NONE,
        spellings=["fetch-symbol", "fetch_symbol", "price"],
    ),
    item("isin", "commodity", "ISIN", "Used for: matching statements to this holding.", "text", NONE),
    item(
        "issue-date",
        "commodity",
        "Issue month",
        "Used for: an I Bond's value, from the month it was issued.",
        "month",
        NONE,
        spellings=["issue-date", "issue_date"],
        requires={"key": "asset-class", "values": ["i-bond"]},
    ),
    item(
        "denomination",
        "commodity",
        "Face value per unit",
        "Used for: an I Bond's value. One unit is one dollar of face value.",
        "number",
        NONE,
        requires={"key": "asset-class", "values": ["i-bond"]},
    ),
    item(
        "dividend-of",
        "transaction",
        "Dividend of",
        "Used for: dividends in your returns. The holding that paid this dividend.",
        "commodity",
        NONE,
        spellings=["dividend-of", "dividend_of"],
    ),
    item(
        "deposit",
        "transaction",
        "Deposit",
        "Used for: interest earned per deposit. The deposit this interest or maturity came from.",
        "account",
        NONE,
        account_kinds=["Assets"],
    ),
    item(
        "starting-holdings",
        "transaction",
        "Starting holdings",
        "Used for: holdings brought in from a statement. The units held at the end of this day.",
        "date",
        NONE,
    ),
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
