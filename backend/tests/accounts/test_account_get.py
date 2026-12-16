"""`accounts.get` (S0325; A-accounts AC1c, B.2's `accounts.get` row, G2, MR17, Q4 "paged").

Spec: the details panel's read (A-accounts §1 "The details panel"): the account's header, its `open` (date,
currencies, booking, metadata as written, its key digest) and latest `close` (date, reason, key digest); all-time counts
of the account with its sub-accounts (the transactions `transactions.list {account, account_match: subtree}` lists);
its balance checks, notes and documents, newest first, each list paged on its own (Q4) with references `{kind,
account, date, key_digest}` (conventions §4; null for an entry no file holds, JB-16); each check's verdict and
difference as Beancount reported them (`off_by` = ledger minus check, the trail's sign) and the padding Beancount made
for it with its amount (MR4-3); the recognised investment keys with the spelling found and whether they apply (G2,
G5, T18); the newest `pad` (MR17). The mirror is synthetic, its rows as the build writes them
(`ledger_engine.mirror.core.rows`); the real build is `test_account_get_engine.py`.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from app.platform.errors import ErrorCode
from tests.transactions.support import GEN1, GEN2, P, Rig, T, refusal

pytestmark = [pytest.mark.op("accounts.get"), pytest.mark.cap("CAP-ACCT-DRAWER")]

FILE = "/books/main.beancount"
CHECKING = "Assets:Bank:Checking"


def meta(line: int, **keys: Any) -> str:
    return json.dumps({"filename": FILE, "lineno": line, **keys})


def account(name: str, kind: str, opened: str, **more: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "name": name,
        "account_kind": kind,
        "open_date": opened,
        "currencies_json": "[]",
        "open_key_digest": f"open-{name}",
    }
    row.update(more)
    return row


ACCOUNTS = [
    account(
        CHECKING,
        "Assets",
        "2020-01-01",
        currencies_json='["EUR"]',
        booking="FIFO",
        metadata_json=meta(
            3,
            **{
                "account-type": "savings",
                "maturity_date": "2027-03-31",
                "maturity-date": "2027-04-30",
                "interest-rate": "4.50%",
                "account_number": "12345",
                "ofx-bank-id": "AB12 CD34",
                "limit": ["10.50", "USD"],
                "joint": True,
                "__internal__": "x",
            },
        ),
    ),
    account(
        "Assets:Bank:Old",
        "Assets",
        "2019-01-01",
        close_date="2024-03-01",
        close_key_digest="close-old",
        close_metadata_json=meta(9, reason="card cancelled"),
    ),
    account("Assets:Broker", "Assets", "2020-01-01", metadata_json=meta(5, **{"account-type": "savings"})),
    account(
        "Assets:Cash",
        "Assets",
        "2020-01-01",
        metadata_json=meta(6, **{"account-type": " Checking ", "interest_rate": "1%"}),
    ),
    account(
        "Assets:Fresh",
        "Assets",
        "2026-12-01",
        currencies_json='["USD"]',
        metadata_json=meta(7, **{"account-type": "cd"}),
    ),
    account(
        "Assets:Fund",
        "Assets",
        "2020-01-01",
        currencies_json='["VTI"]',
        metadata_json=meta(8, **{"account-type": "cd"}),
    ),
    account(
        "Income:Dividends",
        "Income",
        "2020-01-01",
        metadata_json=meta(10, **{"income-type": "Dividend", "dividend_of": "VTI", "maturity-date": "2027-01-01"}),
    ),
    account(
        "Expenses:Food",
        "Expenses",
        "2020-01-01",
        metadata_json=meta(11, **{"account-type": "savings", "income-type": "interest"}),
    ),
    account("Equity:Adjustments", "Equity", "2019-01-01", open_key_digest=None),
]
PARENTS = [
    ("Assets", "Assets"),
    ("Assets:Bank", "Assets"),
    ("Income", "Income"),
    ("Expenses", "Expenses"),
    ("Equity", "Equity"),
]

TXNS = [
    T("2020-02-01", "Shop", "groceries", (P(CHECKING, "-20.00"), P("Expenses:Food", "20.00"))),
    T(
        "2026-09-30",
        None,
        "(Padding inserted)",
        (P(CHECKING, "12.00", meta={"lineno": 30}), P("Equity:Adjustments", "-12.00")),
        flag="P",
        key=None,
    ),
    T("2026-11-02", "Bank", "interest", (P("Assets:Bank", "5.00"), P("Income:Dividends", "-5.00"))),
    T("2026-11-03", "Broker", "buy", (P("Assets:Broker", "3", commodity="VTI"), P("Assets:Cash", "-300.00"))),
    T("2027-01-05", "Shop", "scheduled", (P("Assets:Bank:Old", "-1.00"), P("Expenses:Food", "1.00"))),
]
CHECKS = [
    {
        "id": 1,
        "date": "2026-10-01",
        "account": CHECKING,
        "amount_number": "50.00",
        "amount_currency": "EUR",
        "passed": 1,
        "metadata_json": meta(30),
        "pad_date": "2026-09-30",
        "pad_source_account": "Equity:Adjustments",
        "key_digest": "b-1",
    },
    {
        "id": 2,
        "date": "2026-11-01",
        "account": CHECKING,
        "amount_number": "100.00",
        "amount_currency": "EUR",
        "passed": 1,
        "metadata_json": meta(40),
        "key_digest": "b-2",
    },
    {
        "id": 3,
        "date": "2026-11-15",
        "account": CHECKING,
        "amount_number": "100.00",
        "amount_currency": "EUR",
        "passed": 1,
        "metadata_json": meta(0),
        "key_digest": None,
    },
    {
        "id": 4,
        "date": "2026-12-01",
        "account": CHECKING,
        "amount_number": "6992.00",
        "amount_currency": "EUR",
        "passed": 0,
        "diff_number": "-157.00",
        "diff_currency": "EUR",
        "metadata_json": meta(50),
        "key_digest": "b-4",
    },
    {
        "id": 5,
        "date": "2026-12-01",
        "account": "Assets:Cash",
        "amount_number": "1.00",
        "amount_currency": "EUR",
        "passed": 1,
        "metadata_json": meta(51),
        "key_digest": "b-5",
    },
]
NOTES = [
    {
        "id": 1,
        "date": "2026-12-20",
        "account": CHECKING,
        "comment": "card replaced",
        "metadata_json": meta(60),
        "key_digest": "n-1",
    },
    {
        "id": 2,
        "date": "2026-01-02",
        "account": CHECKING,
        "comment": "<b>opened</b>",
        "metadata_json": meta(61),
        "key_digest": None,
    },
    {
        "id": 3,
        "date": "2026-12-21",
        "account": "Assets:Cash",
        "comment": "elsewhere",
        "metadata_json": meta(62),
        "key_digest": "n-3",
    },
]
DOCUMENTS = [
    {
        "id": 1,
        "date": "2026-11-30",
        "account": CHECKING,
        "filename": "/books/docs/statement-11.pdf",
        "source": "ledger",
        "metadata_json": meta(70),
        "key_digest": "d-1",
    },
    {
        "id": 2,
        "date": "2026-10-31",
        "account": CHECKING,
        "filename": "/books/documents/Assets/Bank/Checking/2026-10-31.oct.pdf",
        "source": "folder",
        "metadata_json": meta(0),
        "key_digest": None,
    },
    {
        "id": 3,
        "date": "2026-09-30",
        "account": CHECKING,
        "filename": "/books/x.pdf",
        "source": None,
        "metadata_json": meta(0),
        "key_digest": None,
    },
]
PADS = [
    {
        "id": 1,
        "date": "2025-01-01",
        "account": CHECKING,
        "source_account": "Equity:Opening",
        "metadata_json": meta(20),
        "key_digest": "p-1",
    },
    {
        "id": 2,
        "date": "2026-09-30",
        "account": CHECKING,
        "source_account": "Equity:Adjustments",
        "metadata_json": meta(29),
        "key_digest": "p-2",
    },
    {
        "id": 3,
        "date": "2026-12-30",
        "account": "Assets:Cash",
        "source_account": "Equity:Other",
        "metadata_json": meta(31),
        "key_digest": "p-3",
    },
]
COMMODITIES = [{"code": "EUR", "is_currency": 1}, {"code": "VTI", "is_currency": 0}]


def household(tmp: Path, **changes: Any) -> Rig:
    extra: dict[str, Any] = {
        "m_accounts": ACCOUNTS,
        "m_balance_assertions": CHECKS,
        "m_notes": NOTES,
        "m_documents": DOCUMENTS,
        "m_pad_directives": PADS,
        "m_commodities": COMMODITIES,
    }
    extra.update(changes)
    return Rig(tmp, TXNS, parents=PARENTS, extra=extra)


def get(rig: Rig, name: str, **params: Any) -> dict[str, Any]:
    return rig.get("accounts.get", account=name, **params)["data"]


def ref(kind: str, name: str, date: str, digest: str) -> dict[str, Any]:
    return {"kind": kind, "account": name, "date": date, "key_digest": digest}


def test_the_header_open_and_metadata_as_written(tmp_path: Path) -> None:
    data = get(household(tmp_path), CHECKING)
    assert (data["name"], data["account_kind"], data["declared"]) == (CHECKING, "Assets", True)
    assert data["open"] == {
        "date": "2020-01-01",
        "currencies": ["EUR"],
        "booking": "FIFO",
        "key_digest": f"open-{CHECKING}",
        # every key the user wrote, as the ledger writes its value (an Amount `10.50 USD`, a boolean `TRUE`), in
        # written order; Beancount's location keys and its `__…` keys are not the user's
        "meta": [
            {"key": "account-type", "value": "savings"},
            {"key": "maturity_date", "value": "2027-03-31"},
            {"key": "maturity-date", "value": "2027-04-30"},
            {"key": "interest-rate", "value": "4.50%"},
            {"key": "account_number", "value": "12345"},
            {"key": "ofx-bank-id", "value": "AB12 CD34"},
            {"key": "limit", "value": "10.50 USD"},
            {"key": "joint", "value": "TRUE"},
        ],
    }
    assert data["close"] is None


def test_a_closed_account_has_its_close_with_the_reason(tmp_path: Path) -> None:
    data = get(household(tmp_path), "Assets:Bank:Old")
    assert data["close"] == {"date": "2024-03-01", "reason": "card cancelled", "key_digest": "close-old"}
    assert data["open"]["currencies"] is None  # `[]`: any currency
    assert data["open"]["meta"] == []
    assert data["open"]["booking"] is None


def test_a_plugins_open_has_no_digest(tmp_path: Path) -> None:
    assert get(household(tmp_path), "Equity:Adjustments")["open"]["key_digest"] is None


def test_a_parent_no_open_names_is_answered_undeclared(tmp_path: Path) -> None:
    data = get(household(tmp_path), "Assets:Bank")
    assert (data["declared"], data["account_kind"], data["open"], data["close"]) == (False, "Assets", None, None)
    assert data["recognised"] == []
    assert data["last_pad"] is None


@pytest.mark.error_code("ACCOUNT_UNKNOWN")
@pytest.mark.parametrize("name", ["Assets:Nope", "assets:bank:checking", "Assets:Bank:Checking:", "Assets:Ban"])
def test_a_name_the_ledger_does_not_have_is_unknown(tmp_path: Path, name: str) -> None:
    status, code, details = refusal(household(tmp_path).request("accounts.get", account=name))
    assert (status, code, details) == (422, ErrorCode.ACCOUNT_UNKNOWN, {"accounts": [name]})


def test_counts_are_of_the_account_with_its_sub_accounts_as_transactions_list_lists_them(tmp_path: Path) -> None:
    rig = household(tmp_path)
    data = get(rig, "Assets:Bank")
    # Checking's grocery and padding lines, the parent's own interest line, Old's scheduled line (future-dated too)
    assert data["counts"] == {"lines": 4, "transactions": 4, "first": "2020-02-01", "last": "2027-01-05"}
    listed = rig.get("transactions.list", account="Assets:Bank", account_match="subtree", limit=1000)["data"]
    assert len(listed["items"]) == data["counts"]["transactions"]
    assert get(rig, "Equity")["counts"] == {"lines": 1, "transactions": 1, "first": "2026-09-30", "last": "2026-09-30"}
    assert get(rig, "Assets:Fresh")["counts"] == {"lines": 0, "transactions": 0, "first": None, "last": None}


def test_two_postings_of_one_transaction_count_two_lines_and_one_transaction(tmp_path: Path) -> None:
    txns = [
        T("2026-01-01", None, "split", (P("Expenses:Food", "1.00"), P("Expenses:Food", "2.00"), P(CHECKING, "-3.00")))
    ]
    rig = Rig(tmp_path, txns, parents=PARENTS, extra={"m_accounts": ACCOUNTS})
    assert get(rig, "Expenses:Food")["counts"] == {
        "lines": 2,
        "transactions": 1,
        "first": "2026-01-01",
        "last": "2026-01-01",
    }


def test_checks_newest_first_with_beancounts_verdict_difference_and_padding(tmp_path: Path) -> None:
    checks = get(household(tmp_path), CHECKING)["checks"]
    assert checks["items"] == [
        {
            "target": ref("balance", CHECKING, "2026-12-01", "b-4"),
            "day_end": "2026-11-30",
            "commodity": "EUR",
            "amount": "6992.00",
            "passes": False,
            "off_by": "-157.00",  # Beancount's: the ledger has 157.00 less than the check says
            "pad": None,
            "tolerance": "0.010",  # 2 x 0.5 x 0.01, Beancount's number with its scale (S0328, BL-0570)
        },
        {
            "target": None,  # a plugin's check: no file holds it, nothing can target it
            "day_end": "2026-11-14",
            "commodity": "EUR",
            "amount": "100.00",
            "passes": True,
            "off_by": None,
            "pad": None,
            "tolerance": "0.010",
        },
        {
            "target": ref("balance", CHECKING, "2026-11-01", "b-2"),
            "day_end": "2026-10-31",
            "commodity": "EUR",
            "amount": "100.00",
            "passes": True,
            "off_by": None,
            "pad": None,
            "tolerance": "0.010",
        },
        {
            "target": ref("balance", CHECKING, "2026-10-01", "b-1"),
            "day_end": "2026-09-30",
            "commodity": "EUR",
            "amount": "50.00",
            "passes": True,
            "off_by": None,
            "pad": {"date": "2026-09-30", "source": "Equity:Adjustments", "units": "12.00"},
            "tolerance": "0.010",
        },
    ]
    assert (checks["next_cursor"], checks["prev_cursor"], checks["total"]) == (None, None, None)


def test_a_pad_is_paired_to_its_own_check_by_place_never_by_day_alone(tmp_path: Path) -> None:
    # Two checks on the day after one pad, in two commodities: each takes the padding of its own commodity and place;
    # a padding line written for another check's place is not this one's.
    txns = [
        T(
            "2026-09-30",
            None,
            "pad EUR",
            (P(CHECKING, "12.00", meta={"lineno": 30}), P("Equity:Adjustments", "-12.00")),
            flag="P",
            key=None,
        ),
        T(
            "2026-09-30",
            None,
            "pad USD",
            (P(CHECKING, "7", commodity="USD", meta={"lineno": 31}), P("Equity:Adjustments", "-7", commodity="USD")),
            flag="P",
            key=None,
        ),
        T(
            "2026-09-30",
            None,
            "twin one",
            (P(CHECKING, "3.00", meta={"lineno": 33}), P("Equity:Adjustments", "-3.00")),
            flag="P",
            key=None,
        ),
        T(
            "2026-09-30",
            None,
            "twin two",
            (P(CHECKING, "4.00", meta={"lineno": 33}), P("Equity:Adjustments", "-4.00")),
            flag="P",
            key=None,
        ),
        T(
            "2026-09-30",
            None,
            "other",
            (P(CHECKING, "99.00", meta={"lineno": 99}), P("Equity:Adjustments", "-99.00")),
            flag="P",
            key=None,
        ),
    ]
    checks = [
        {
            "id": 1,
            "date": "2026-10-01",
            "account": CHECKING,
            "amount_number": "50.00",
            "amount_currency": "EUR",
            "passed": 1,
            "metadata_json": meta(30),
            "pad_date": "2026-09-30",
            "pad_source_account": "Equity:Adjustments",
            "key_digest": "e",
        },
        {
            "id": 2,
            "date": "2026-10-01",
            "account": CHECKING,
            "amount_number": "7",
            "amount_currency": "USD",
            "passed": 1,
            "metadata_json": meta(31),
            "pad_date": "2026-09-30",
            "pad_source_account": "Equity:Adjustments",
            "key_digest": "u",
        },
        {
            "id": 3,
            "date": "2026-10-01",
            "account": CHECKING,
            "amount_number": "1.00",
            "amount_currency": "EUR",
            "passed": 1,
            "metadata_json": meta(32),
            "pad_date": "2026-09-30",
            "pad_source_account": "Equity:Adjustments",
            "key_digest": "x",
        },
        {
            "id": 4,
            "date": "2026-10-01",
            "account": CHECKING,
            "amount_number": "2.00",
            "amount_currency": "EUR",
            "passed": 1,
            "metadata_json": meta(33),
            "pad_date": "2026-09-30",
            "pad_source_account": "Equity:Adjustments",
            "key_digest": "y",
        },
    ]
    rig = Rig(tmp_path, txns, parents=PARENTS, extra={"m_accounts": ACCOUNTS, "m_balance_assertions": checks})
    pads = {c["target"]["key_digest"]: c["pad"] for c in get(rig, CHECKING)["checks"]["items"]}
    assert pads == {
        "e": {"date": "2026-09-30", "source": "Equity:Adjustments", "units": "12.00"},
        "u": {"date": "2026-09-30", "source": "Equity:Adjustments", "units": "7"},
        # the mirror says it was padded, but holds no padding line at its place: the amount is not guessed
        "x": {"date": "2026-09-30", "source": "Equity:Adjustments", "units": None},
        # two padding lines at one place: neither is taken for the check's
        "y": {"date": "2026-09-30", "source": "Equity:Adjustments", "units": None},
    }


def test_notes_and_documents_newest_first_with_their_references(tmp_path: Path) -> None:
    data = get(household(tmp_path), CHECKING)
    assert data["notes"]["items"] == [
        {"target": ref("note", CHECKING, "2026-12-20", "n-1"), "date": "2026-12-20", "comment": "card replaced"},
        {"target": None, "date": "2026-01-02", "comment": "<b>opened</b>"},
    ]
    assert data["documents"]["items"] == [
        {
            "target": ref("document", CHECKING, "2026-11-30", "d-1"),
            "date": "2026-11-30",
            "path": "/books/docs/statement-11.pdf",
            "source": "ledger",
        },
        {
            "target": None,
            "date": "2026-10-31",
            "path": "/books/documents/Assets/Bank/Checking/2026-10-31.oct.pdf",
            "source": "folder",
        },
        {"target": None, "date": "2026-09-30", "path": "/books/x.pdf", "source": None},
    ]


def test_the_newest_pad_is_the_last_pad_and_none_without_one(tmp_path: Path) -> None:
    rig = household(tmp_path)
    assert get(rig, CHECKING)["last_pad"] == {"date": "2026-09-30", "source": "Equity:Adjustments"}
    assert get(rig, "Assets:Cash")["last_pad"] == {"date": "2026-12-30", "source": "Equity:Other"}
    assert get(rig, "Assets:Broker")["last_pad"] is None  # INV-15: never a suggested source the ledger has not used


def test_of_two_pads_on_one_day_the_later_written_is_the_last(tmp_path: Path) -> None:
    pads = [
        {"id": 1, "date": "2026-09-30", "account": CHECKING, "source_account": "Equity:A", "key_digest": "a"},
        {"id": 2, "date": "2026-09-30", "account": CHECKING, "source_account": "Equity:B", "key_digest": "b"},
        {"id": 3, "date": "2026-09-29", "account": CHECKING, "source_account": "Equity:C", "key_digest": "c"},
    ]
    rig = Rig(tmp_path, [], parents=PARENTS, extra={"m_accounts": ACCOUNTS, "m_pad_directives": pads})
    assert get(rig, CHECKING)["last_pad"] == {"date": "2026-09-30", "source": "Equity:B"}


def keys(data: dict[str, Any]) -> list[tuple[str, str, bool]]:
    return [(r["key"], r["spelling_found"], r["applies"]) for r in data["recognised"]]


def test_recognised_keys_with_the_spelling_found_and_whether_they_apply(tmp_path: Path) -> None:
    rig = household(tmp_path)
    # Checking (EUR only, savings): both spellings of the maturity date are listed (Edit says "two spellings"), and a
    # maturity date is for a CD or a bond, not a savings account
    assert keys(get(rig, CHECKING)) == [
        ("account-type", "account-type", True),
        ("maturity-date", "maturity_date", False),
        ("maturity-date", "maturity-date", False),
        ("interest-rate", "interest-rate", True),
    ]
    # a value in another case and with spaces still names the type (v0.3: trimmed, case folded)
    assert keys(get(rig, "Assets:Cash")) == [
        ("account-type", "account-type", True),
        ("interest-rate", "interest_rate", True),
    ]
    # an Assets account that holds a security: the account keys are not for it
    assert keys(get(rig, "Assets:Broker")) == [("account-type", "account-type", False)]
    # "any currency" is in scope until it holds a security; a declared currency the mirror has no row for is a currency
    assert keys(get(rig, "Assets:Fresh")) == [("account-type", "account-type", True)]
    # a declared security in its currency list
    assert keys(get(rig, "Assets:Fund")) == [("account-type", "account-type", False)]
    # income keys on an Income account, under their condition; an account key on it does not apply
    assert keys(get(rig, "Income:Dividends")) == [
        ("income-type", "income-type", True),
        ("dividend-of", "dividend_of", True),
        ("maturity-date", "maturity-date", False),
    ]
    # an account key on an Expenses account does not apply
    # neither an account key nor an income key applies to an Expenses account
    assert keys(get(rig, "Expenses:Food")) == [
        ("account-type", "account-type", False),
        ("income-type", "income-type", False),
    ]


def test_each_conditional_key_applies_only_under_its_own_values_and_only_on_its_kind(tmp_path: Path) -> None:
    # Each condition in its failing case and beside it the passing one (v0.3 7.14's `FIELDS`): the interest rate is
    # for checking, savings, a CD or a bond; the interest account for savings, a CD or a bond (not checking); the
    # dividend's security for a dividend income. A Liabilities account is outside the account keys' scope, though it
    # carries them and holds only money.
    def acct(name: str, kind: str, line: int, **keys_: str) -> dict[str, Any]:
        return account(name, kind, "2020-01-01", metadata_json=meta(line, **keys_))

    rig = Rig(
        tmp_path,
        [],
        parents=[*PARENTS, ("Liabilities", "Liabilities")],
        extra={
            "m_accounts": [
                acct(
                    "Assets:Bank:Current",
                    "Assets",
                    1,
                    **{"account-type": "checking", "interest-rate": "1%", "interest-account": "Income:Interest"},
                ),
                acct(
                    "Assets:Bank:Wallet",
                    "Assets",
                    2,
                    **{"account-type": "cash", "interest_rate": "1%", "interest_account": "Income:Interest"},
                ),
                acct(
                    "Assets:Bank:Deposit",
                    "Assets",
                    3,
                    **{"account-type": "Bond", "interest-rate": "3%", "interest-account": "Income:Interest"},
                ),
                acct("Income:Interest", "Income", 4, **{"income-type": "interest", "dividend-of": "VTI"}),
                acct("Liabilities:Card", "Liabilities", 5, **{"account-type": "checking", "interest-rate": "20%"}),
            ]
        },
    )
    assert keys(get(rig, "Assets:Bank:Current")) == [
        ("account-type", "account-type", True),
        ("interest-rate", "interest-rate", True),
        ("interest-account", "interest-account", False),
    ]
    assert keys(get(rig, "Assets:Bank:Wallet")) == [
        ("account-type", "account-type", True),
        ("interest-rate", "interest_rate", False),
        ("interest-account", "interest_account", False),
    ]
    assert keys(get(rig, "Assets:Bank:Deposit")) == [
        ("account-type", "account-type", True),
        ("interest-rate", "interest-rate", True),
        ("interest-account", "interest-account", True),
    ]
    assert keys(get(rig, "Income:Interest")) == [
        ("income-type", "income-type", True),
        ("dividend-of", "dividend-of", False),
    ]
    assert keys(get(rig, "Liabilities:Card")) == [
        ("account-type", "account-type", False),
        ("interest-rate", "interest-rate", False),
    ]


def test_the_income_keys_apply_to_an_income_account_that_holds_a_security(tmp_path: Path) -> None:
    # S0327 (self-mutation survivor): only the account keys are for an account holding currencies alone (G5); an
    # Income account's keys apply whatever it holds (v0.3: every Income account), e.g. rewards paid in a security
    rig = Rig(
        tmp_path,
        [],
        parents=PARENTS,
        extra={
            "m_accounts": [
                account(
                    "Income:Rewards",
                    "Income",
                    "2020-01-01",
                    currencies_json='["VTI"]',
                    metadata_json=meta(1, **{"income-type": "dividend", "dividend-of": "VTI"}),
                ),
                account(
                    "Assets:Broker:Cash",
                    "Assets",
                    "2020-01-01",
                    currencies_json='["VTI"]',
                    metadata_json=meta(2, **{"account-type": "savings"}),
                ),
            ],
            "m_commodities": COMMODITIES,
        },
    )
    assert keys(get(rig, "Income:Rewards")) == [
        ("income-type", "income-type", True),
        ("dividend-of", "dividend-of", True),
    ]
    assert keys(get(rig, "Assets:Broker:Cash")) == [("account-type", "account-type", False)]  # the near miss


@pytest.mark.parametrize("which", ["checks", "notes", "documents"])
@pytest.mark.parametrize("limit", [1, 2, 3])
def test_each_list_pages_on_its_own_both_ways(tmp_path: Path, which: str, limit: int) -> None:
    rig = household(tmp_path)
    whole = get(rig, CHECKING)[which]["items"]
    seen: list[Any] = []
    params: dict[str, Any] = {"limit": limit}
    while True:
        page = get(rig, CHECKING, **params)[which]
        seen += page["items"]
        if page["next_cursor"] is None:
            break
        params = {"limit": limit, f"{which}_cursor": page["next_cursor"]}
    assert seen == whole
    back: list[Any] = []
    cursor = page["prev_cursor"]
    while cursor is not None:
        earlier = get(rig, CHECKING, limit=limit, **{f"{which}_cursor": cursor})[which]
        back = earlier["items"] + back
        cursor = earlier["prev_cursor"]
    assert back + page["items"] == whole


def test_one_lists_cursor_leaves_the_others_on_their_first_page(tmp_path: Path) -> None:
    rig = household(tmp_path)
    first = get(rig, CHECKING, limit=1)
    second = get(rig, CHECKING, limit=1, checks_cursor=first["checks"]["next_cursor"])
    assert second["checks"]["items"] != first["checks"]["items"]
    assert (second["notes"], second["documents"]) == (first["notes"], first["documents"])


def test_checks_on_one_day_page_by_their_row(tmp_path: Path) -> None:
    same_day = [
        {
            "id": i,
            "date": "2026-10-01",
            "account": CHECKING,
            "amount_number": f"{i}.00",
            "amount_currency": "EUR",
            "passed": 1,
            "metadata_json": meta(i),
            "key_digest": f"k{i}",
        }
        for i in range(1, 6)
    ]
    rig = Rig(tmp_path, [], parents=PARENTS, extra={"m_accounts": ACCOUNTS, "m_balance_assertions": same_day})
    seen: list[str] = []
    params: dict[str, Any] = {"limit": 2}
    while True:
        page = get(rig, CHECKING, **params)["checks"]
        seen += [c["amount"] for c in page["items"]]
        if page["next_cursor"] is None:
            break
        params = {"limit": 2, "checks_cursor": page["next_cursor"]}
    assert seen == ["5.00", "4.00", "3.00", "2.00", "1.00"]


@pytest.mark.error_code("CURSOR_MISMATCH")
def test_a_cursor_of_another_list_or_account_is_a_mismatch(tmp_path: Path) -> None:
    rig = household(tmp_path)
    cursor = get(rig, CHECKING, limit=1)["checks"]["next_cursor"]
    assert refusal(rig.request("accounts.get", account=CHECKING, notes_cursor=cursor))[1] == ErrorCode.CURSOR_MISMATCH
    other = rig.request("accounts.get", account="Assets:Cash", checks_cursor=cursor)
    assert refusal(other)[1] == ErrorCode.CURSOR_MISMATCH
    listed = rig.get("accounts.list", limit=1)["data"]["next_cursor"]
    assert refusal(rig.request("accounts.get", account=CHECKING, checks_cursor=listed))[1] == ErrorCode.CURSOR_MISMATCH


@pytest.mark.error_code("CURSOR_STALE")
def test_a_cursor_of_another_generation_is_stale_with_its_restart(tmp_path: Path) -> None:
    rig = household(tmp_path)
    cursor = get(rig, CHECKING, limit=1)["documents"]["next_cursor"]
    rig.swap(GEN2)
    _, code, details = refusal(rig.request("accounts.get", account=CHECKING, limit=1, documents_cursor=cursor))
    assert code == ErrorCode.CURSOR_STALE
    page = get(rig, CHECKING, limit=1, documents_cursor=details["restart_cursor"])["documents"]
    assert [d["date"] for d in page["items"]] == ["2026-10-31"]


def corrupt(rig: Rig, sql: str) -> None:
    for name in (GEN1, GEN2):
        con = sqlite3.connect(rig.folder / name)
        con.execute(sql)
        con.commit()
        con.close()


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE m_balance_assertions SET diff_number = '1E+2' WHERE id = 4",
        "UPDATE m_balance_assertions SET amount_number = 'NaN' WHERE id = 2",
        "UPDATE m_balance_assertions SET passed = 2 WHERE id = 2",
        "UPDATE m_balance_assertions SET diff_number = NULL WHERE id = 4",
        "UPDATE m_balance_assertions SET diff_number = '3.00' WHERE id = 2",
        "UPDATE m_postings SET amount = '1.2e1' WHERE transaction_flag = 'P' AND account = 'Assets:Bank:Checking'",
        "UPDATE m_accounts SET metadata_json = '{not json' WHERE name = 'Assets:Bank:Checking'",
        "UPDATE m_accounts SET currencies_json = '\"EUR\"' WHERE name = 'Assets:Bank:Checking'",
        "UPDATE m_accounts SET currencies_json = NULL WHERE name = 'Assets:Bank:Checking'",
        "UPDATE m_documents SET source = 'disk' WHERE id = 1",
        "UPDATE m_notes SET comment = NULL WHERE id = 1",
        "UPDATE m_balance_assertions SET tolerance = '1e-1' WHERE id = 2",
        "UPDATE m_ledger_profile SET tolerance_multiplier = '5E-1'",
        "UPDATE m_ledger_profile SET tolerance_multiplier = 'half'",
        "DELETE FROM m_ledger_profile",
        "INSERT INTO m_ledger_profile (tolerance_multiplier) VALUES ('0.5')",
    ],
)
def test_a_row_not_of_its_columns_kind_is_never_answered(tmp_path: Path, sql: str) -> None:
    rig = household(tmp_path)
    corrupt(rig, sql)
    status, code, _ = refusal(rig.request("accounts.get", account=CHECKING))
    assert (status, code) == (503, ErrorCode.MIRROR_UNAVAILABLE)


def test_a_sound_mirror_reads_the_same_account(tmp_path: Path) -> None:
    # the near miss of the test above: the same rows untouched are answered
    assert get(household(tmp_path), CHECKING)["checks"]["items"][0]["off_by"] == "-157.00"


# -- the check's tolerance (S0328, BL-0570; A-accounts T7, ADR-0024 as amended 2026-12-14) -----------------------------


def check_at(day: str, amount: str, *, tolerance: str | None = None, row: int = 1) -> dict[str, Any]:
    return {
        "id": row,
        "date": day,
        "account": CHECKING,
        "amount_number": amount,
        "amount_currency": "EUR",
        "tolerance": tolerance,
        "passed": 1,
        "metadata_json": meta(100 + row),
        "key_digest": f"t-{row}",
    }


def tolerances(tmp: Path, checks: list[dict[str, Any]], multiplier: str | None) -> list[str | None]:
    rig = household(tmp, m_balance_assertions=checks, m_ledger_profile=[{"tolerance_multiplier": multiplier}])
    return [c["tolerance"] for c in get(rig, CHECKING)["checks"]["items"]]


def test_a_checks_tolerance_is_beancounts_from_the_amount_as_written(tmp_path: Path) -> None:
    checks = [
        check_at("2026-12-05", "6992.00", row=1),
        check_at("2026-12-04", "6992.5", row=2),
        check_at("2026-12-03", "6992", row=3),
        check_at("2026-12-02", "6992.00", tolerance="0.1", row=4),
        check_at("2026-12-01", "-1212.65", row=5),
    ]
    # newest first: two decimals 0.010, one decimal 0.10, none 0, the written ~ as written, a card's like any other
    assert tolerances(tmp_path, checks, "0.5") == ["0.010", "0.10", "0", "0.1", "0.010"]


def test_the_ledgers_multiplier_is_used_and_a_negative_one_kept(tmp_path: Path) -> None:
    checks = [check_at("2026-12-01", "100.00")]
    assert tolerances(tmp_path / "a", checks, "0.6") == ["0.012"]
    assert tolerances(tmp_path / "b", checks, "-0.5") == ["-0.010"]


def test_must_not_pass_an_unknown_multiplier_is_never_a_guessed_half(tmp_path: Path) -> None:
    checks = [
        check_at("2026-12-03", "6992.00", row=1),
        check_at("2026-12-02", "6992", row=2),
        check_at("2026-12-01", "6992.00", tolerance="0.1", row=3),
    ]
    # decimals with no ~: cannot be told (null); no decimals: 0; a written ~: itself, as Beancount needs no multiplier
    assert tolerances(tmp_path, checks, None) == [None, "0", "0.1"]


def test_the_scope_takes_the_one_security_rule(tmp_path: Path) -> None:
    """BL-0645 (S2000; conventions §1, owner 2026-12-15: "Currency rule (Recommended)"): the account keys' scope
    (`cash_only`) is the complement of "holds or allows a security". A code an `open` names with no commodity row is
    money only when it is an operating currency or an ISO 4217 code (before: every unrowed code was money), and an
    account holds a security when it or an account under it has a posting in one (before: its own postings only)."""
    savings = {"account-type": "savings"}
    rig = Rig(
        tmp_path,
        [
            T(
                "2026-11-03",
                "Broker",
                "buy",
                (P("Assets:Holdings:VTI", "3", commodity="VTI"), P("Assets:Cash", "-300.00")),
            )
        ],
        parents=PARENTS,
        extra={
            "m_accounts": [
                account("Assets:Cash", "Assets", "2020-01-01"),
                account(
                    "Assets:Unrowed",
                    "Assets",
                    "2020-01-01",
                    currencies_json='["ZENFUND"]',
                    metadata_json=meta(1, **savings),
                ),
                account(
                    "Assets:Euro", "Assets", "2020-01-01", currencies_json='["EUR"]', metadata_json=meta(2, **savings)
                ),
                account(
                    "Assets:Sats", "Assets", "2020-01-01", currencies_json='["SATS"]', metadata_json=meta(3, **savings)
                ),
                account("Assets:Holdings", "Assets", "2020-01-01", metadata_json=meta(4, **savings)),
                account("Assets:Holdings:VTI", "Assets", "2020-01-01"),
                account(
                    "Assets:Gold", "Assets", "2020-01-01", currencies_json='["XAU"]', metadata_json=meta(5, **savings)
                ),
                account(
                    "Assets:Francs", "Assets", "2020-01-01", currencies_json='["BEF"]', metadata_json=meta(6, **savings)
                ),
            ],
            "m_commodities": COMMODITIES,
            "m_ledger_options": [{"key": "operating_currency", "value_json": '["EUR", "SATS"]'}],
        },
    )
    assert keys(get(rig, "Assets:Unrowed")) == [("account-type", "account-type", False)]  # a fund code, no row
    assert keys(get(rig, "Assets:Euro")) == [("account-type", "account-type", True)]  # EUR: money
    assert keys(get(rig, "Assets:Sats")) == [("account-type", "account-type", True)]  # an operating currency, no row
    assert keys(get(rig, "Assets:Holdings")) == [("account-type", "account-type", False)]  # VTI held below it
    # verifier V2 (S2000 round 1): the mirror's money list (ADR-0025), not the amount parser's: a metal is no money,
    # a historic currency is
    assert keys(get(rig, "Assets:Gold")) == [("account-type", "account-type", False)]
    assert keys(get(rig, "Assets:Francs")) == [("account-type", "account-type", True)]
