"""Which Assets accounts are investments, and their units at a day (S3001; I-investments §1 "What counts as an
investment" and "An institution's cash account", Finance meaning 1; BL-3001; `app.domain.investments.holdings`).

Spec: a security account (its own `open` names a security or it has a posting in one, on any date, that it does not name
as cash), else a deposit (`account-type` cd or bond), else investment cash: an account that names what it holds as cash
in the `cash-position` of its own `open`, a list of commodity codes (owner, 2026-12-30: "Only if you mark it as cash for
investments (recommended)"; "No, only with the mark (recommended)" for money beside securities; "Allow a list"). Money
in none of these is not counted, and named. Nothing by name (INV-15); only accounts opened by the day. Units: every
posting at cost or not, folded by D1's atom, summed exactly per commodity.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.domain.institution import Institution
from app.domain.investments.holdings import (
    AccountFacts,
    Investment,
    cash_not_marked,
    cash_position,
    investment_accounts,
    may_hold_cash,
    units_held,
)
from app.domain.investments.lots import AtCost

pytestmark = [pytest.mark.cap("CAP-INV-HOLDINGS-VIEW"), pytest.mark.inv("INV-15")]

DAY = date(2026, 12, 12)
OPENED = date(2020, 1, 1)
HARBOR = Institution("Harbor", "Assets:US:Harbor")


def acct(
    name: str,
    *meta: tuple[str, str | None],
    held: tuple[str, ...] = (),
    currencies: tuple[str, ...] | None = None,
    opened: date = OPENED,
) -> AccountFacts:
    return AccountFacts(name, opened, currencies, meta, held)


ACCOUNTS = [
    acct("Assets:US:Harbor", ("institution", "Harbor")),  # the parent's added `open`: holds nothing
    acct("Assets:US:Harbor:Cash", ("cash-position", "USD"), held=("USD",)),
    acct("Assets:US:Harbor:Settlement", held=("USD",)),  # money at Harbor, not marked: not counted, but named
    acct("Assets:US:Harbor:VOO", held=("VOO",)),
    acct("Assets:US:Harbor:New", currencies=("FXAIX",)),  # allows a security, nothing posted yet
    acct("Assets:US:Harbor:Sweep", ("ofx-bank-id", "991 992"), held=("USD",)),  # a bank id, not marked
    acct("Assets:US:Harbor:Checking", ("account-type", " Checking "), held=("USD",)),  # Accounts'
    acct("Assets:US:Chase", ("institution", "Chase"), held=("USD",)),  # cash at an institution with no security
    acct("Assets:IN:Kaveri:FD-2027-03", ("institution", "Kaveri"), ("account-type", "CD"), held=("INR",)),
    acct("Assets:IN:Kaveri:Savings", ("institution", "Kaveri"), ("account-type", "savings"), held=("INR",)),
    acct("Assets:Retirement401k", held=("HTF2050",)),  # no institution: "Not grouped yet"
    acct("Assets:Bond:Old", ("account-type", "bond")),  # a deposit with no institution
    acct("Assets:Cash:Wallet", held=("USD",)),  # no institution, only money: not an investment
    acct("Assets:US:Harbor:Later", held=("VTI",), opened=date(2027, 1, 1)),  # opened after the day
    acct("Assets:Gold", held=("XAU",), currencies=("XAU",)),  # an unrowed metal code: a security
    acct("Assets:EUR", currencies=("EUR",), held=("EUR",)),  # an unrowed ISO code: money
]


def tree(accounts: list[AccountFacts]) -> dict[str, str | None]:
    """Each name's direct parent, every name above an account included, as the mirror's `_parents` gives it."""
    names = {a.name for a in accounts}
    names |= {":".join(n.split(":")[:i]) for n in list(names) for i in range(1, n.count(":") + 1)}
    return {n: (n.rsplit(":", 1)[0] if ":" in n else None) for n in names}


def test_each_account_is_classed_by_its_postings_open_and_facts() -> None:
    got = investment_accounts(ACCOUNTS, DAY, {"USD": True, "INR": True, "VOO": False}, ("USD",), tree(ACCOUNTS))
    assert got == {
        "Assets:Bond:Old": Investment("deposit", None),
        "Assets:Gold": Investment("security", None),
        "Assets:IN:Kaveri:FD-2027-03": Investment("deposit", Institution("Kaveri", "Assets:IN:Kaveri:FD-2027-03")),
        "Assets:Retirement401k": Investment("security", None),
        "Assets:US:Harbor:Cash": Investment("cash", HARBOR),
        "Assets:US:Harbor:New": Investment("security", HARBOR),
        "Assets:US:Harbor:VOO": Investment("security", HARBOR),
    }


def test_a_row_mark_wins_over_the_codes_look() -> None:
    # a fund code the ledger declares a currency (`asset-class: cash`) is money; "USD" marked no currency is a security
    accounts = [acct("Assets:A", ("institution", "A"), held=("LIQUIDBEES",)), acct("Assets:B", held=("USD",))]
    assert investment_accounts(accounts, DAY, {"LIQUIDBEES": True, "USD": False}, ("USD",), tree(accounts)) == {
        "Assets:B": Investment("security", None)
    }


def test_money_is_investment_cash_only_where_the_account_is_marked() -> None:
    # must-not-pass: everyday money at the broker's institution counted among the holdings, whatever it looks like
    got = investment_accounts(ACCOUNTS, DAY, {"USD": True, "INR": True}, ("USD",), tree(ACCOUNTS))
    for name in (
        "Assets:US:Harbor:Settlement",
        "Assets:US:Harbor:Sweep",
        "Assets:US:Harbor:Checking",
        "Assets:US:Chase",
    ):
        assert name not in got
    # the mark decides alone: with a bank id, a checking type, before the first posting, with no institution
    marked = [
        acct("Assets:A", ("cash-position", " USD "), ("account_number", "1"), held=("USD",)),
        acct("Assets:B", ("cash-position", "USD"), ("institution", "B")),
        acct("Assets:C", ("cash-position", "USD"), ("account-type", "checking"), held=("USD",)),
        acct("Assets:C:Sub", held=("USD",)),  # the mark is the account's own, never inherited
        acct("Assets:D", ("cash-position", "USD SPAXX"), held=("SPAXX", "USD")),  # its sweep fund is its cash
        acct("Assets:E", ("cash-position", "EUR"), held=("USD",)),  # a mark for money it does not hold
        acct("Assets:F", ("cash-position", "EUR"), currencies=("USD",)),
        acct("Assets:G", ("cash-position", "EUR"), currencies=("EUR", "USD")),
    ]
    assert investment_accounts(marked, DAY, {"USD": True, "SPAXX": False}, ("USD",), tree(marked)) == {
        "Assets:A": Investment("cash", None),
        "Assets:B": Investment("cash", Institution("B", "Assets:B")),
        "Assets:C": Investment("cash", None),
        "Assets:D": Investment("cash", None),
        "Assets:G": Investment("cash", None),
    }
    # an empty mark names nothing; a deposit marked too is a deposit; a security account stays one
    others = [
        acct("Assets:A", ("cash-position", " "), held=("USD",)),
        acct("Assets:B", ("cash-position", "USD"), ("account-type", "cd"), held=("USD",)),
        acct("Assets:C", ("cash-position", "USD"), held=("USD", "VOO")),
    ]
    found = investment_accounts(others, DAY, {"USD": True, "VOO": False}, ("USD",), tree(others))
    assert {n: i.role for n, i in found.items()} == {"Assets:B": "deposit", "Assets:C": "security"}
    # none counts before it opened
    later = investment_accounts(ACCOUNTS, date(2019, 12, 31), {"USD": True}, ("USD",), tree(ACCOUNTS))
    assert later == {}


@pytest.mark.parametrize(
    ("value", "codes"),
    [
        ("USD", ("USD",)),
        (" USD  SPAXX ", ("USD", "SPAXX")),
        ("SPAXX USD SPAXX", ("SPAXX", "USD")),
        ("V", ("V",)),
        ("/ESM24 A'B.C_D-E1", ("/ESM24", "A'B.C_D-E1")),
        (None, ()),
        (" ", ()),
        ("FALSE", ()),  # Beancount reads these three words as values, never as a commodity
        ("TRUE", ()),
        ("NULL", ()),
        ("no", ()),
        ("Yes", ()),
        ("10.50 USD", ()),  # an amount
        ("USD, SPAXX", ()),
        ("USD no", ()),  # one word that is no code: not a list of codes
        ("USD-", ()),
        ("2026-01-01", ()),
    ],
)
def test_a_mark_is_a_list_of_commodity_codes_and_nothing_else(value: str | None, codes: tuple[str, ...]) -> None:
    # must-not-pass (R2-1): `cash-position: FALSE` read as a mark
    assert cash_position((("institution", "Harbor"), ("cash-position", value))) == codes
    assert cash_position((("institution", "USD"),)) == ()


def test_money_not_counted_is_named_with_its_commodities() -> None:
    marks = {"USD": True, "INR": True, "EUR": True, "VOO": False, "SPAXX": False}
    accounts = [
        *ACCOUNTS,
        acct("Assets:US:Harbor:All", held=("EUR", "USD", "VOO")),  # money beside a security, not marked
        acct("Assets:US:Harbor:Half", ("cash-position", "USD"), held=("EUR", "USD", "VOO")),
        acct("Assets:US:Harbor:Typed", ("account-type", "checking"), held=("USD", "VOO")),  # typed: not named
        acct("Assets:US:Harbor:Zero", held=("USD",)),
        acct("Assets:Loose", held=("USD", "VOO")),  # in "Not grouped yet"
        acct("Assets:MarkedBank", ("institution", "Chase"), ("cash-position", "USD"), held=("EUR", "USD")),
        # a bank's money beside its fixed deposit: the bank is listed
        acct("Assets:IN:Kaveri:Everyday", ("institution", "Kaveri"), held=("INR",)),
        acct("Assets:US:Harbor:Late", held=("USD",), opened=date(2026, 12, 13)),
        acct("Assets:US:Harbor:Today", held=("USD",), opened=DAY),  # opened on the day itself
        acct("Assets:US:Harbor:Cd", ("account-type", "cd"), held=("USD", "VOO")),  # typed a deposit, holds a security
    ]
    found = investment_accounts(accounts, DAY, marks, ("USD",), tree(accounts))
    asked = may_hold_cash(accounts, DAY, found, tree(accounts))
    every = {(a.name, c): Decimal("-0.01") for a in accounts for c in a.held}
    units = {**every, ("Assets:US:Harbor:Zero", "USD"): Decimal("0.00")}
    got = cash_not_marked(accounts, asked, units, marks, ("USD",))
    assert got == {
        "Assets:IN:Kaveri:Everyday": ("INR",),
        "Assets:Loose": ("USD",),
        "Assets:MarkedBank": ("EUR",),
        "Assets:US:Chase": ("USD",),  # listed through its marked account
        "Assets:US:Harbor:All": ("EUR", "USD"),
        "Assets:US:Harbor:Cd": ("USD",),
        "Assets:US:Harbor:Half": ("EUR",),
        "Assets:US:Harbor:Settlement": ("USD",),
        "Assets:US:Harbor:Sweep": ("USD",),
        "Assets:US:Harbor:Today": ("USD",),
    }
    assert (asked["Assets:US:Harbor:All"], asked["Assets:Loose"]) == (HARBOR, None)
    assert asked.keys().isdisjoint(
        {"Assets:IN:Kaveri:FD-2027-03", "Assets:US:Harbor:Checking", "Assets:US:Harbor:Late"}
    )


def p(account: str, units: str, commodity: str = "VOO", cost: str | None = None, on: str = "2024-03-04") -> AtCost:
    return AtCost(account, commodity, units, cost, None if cost is None else "USD", date.fromisoformat(on), None)


def test_units_are_the_sum_of_beancounts_positions_at_cost_or_not() -> None:
    a = "Assets:US:Harbor:VOO"
    postings = [
        p(a, "10", cost="380.00"),
        p(a, "15", cost="390.00", on="2025-01-10"),
        p(a, "0.312", cost="405.00", on="2026-11-13"),
        p(a, "-10", cost="380.00"),  # the FIFO sale, booked against the 380.00 lot
        p(a, "-2"),  # a sale written without cost: a position with no cost
        p(a, "2"),  # a pad back: the no-cost position at zero is gone
        p("Assets:US:Harbor:Cash", "1204.55", "USD"),
        p("Assets:US:Harbor:Cash", "4195.05", "USD"),
        p("Assets:Old", "3", "VTI"),
        p("Assets:Old", "-3", "VTI"),  # sold out: listed at 0
    ]
    assert units_held(postings) == {
        ("Assets:Old", "VTI"): Decimal(0),
        ("Assets:US:Harbor:Cash", "USD"): Decimal("5399.60"),
        ("Assets:US:Harbor:VOO", "VOO"): Decimal("15.312"),
    }
    # must-not-pass: units held with no cost left out (only the lots counted)
    assert units_held([p(a, "1", cost="1.00"), p(a, "2")])[(a, "VOO")] == Decimal(3)


def test_units_keep_beancounts_scale() -> None:
    a = "Assets:A"
    # a no-cost position emptied and bought again restarts in its new notation, as Beancount's inventory does
    assert str(units_held([p(a, "10.00"), p(a, "-10"), p(a, "5")])[(a, "VOO")]) == "5"
    assert str(units_held([p(a, "1.50"), p(a, "2.5")])[(a, "VOO")]) == "4.00"
    assert str(units_held([p(a, "5E+1")])[(a, "VOO")]) == "5E+1"  # one position: as held, never 0 + it
