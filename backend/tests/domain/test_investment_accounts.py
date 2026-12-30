"""Which Assets accounts are investments, and their units at a day (S3001; I-investments §1 "What counts as an
investment" and "An institution's cash account", Finance meaning 1; BL-3001; `app.domain.investments.holdings`).

Spec: a security account (its own `open` names a security or it has a posting in one, on any date), else a deposit
(`account-type` cd or bond), else investment cash: only money, and marked so by a `cash-position` on its own `open`
(owner, 2026-12-30: "Only if you mark it as cash for investments (recommended)"); nothing by name (INV-15); only
accounts opened by the day. Units: every posting at cost or not, folded by D1's atom, summed exactly per commodity.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.domain.institution import Institution
from app.domain.investments.holdings import AccountFacts, Investment, cash_not_marked, investment_accounts, units_held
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
    # the mark decides alone: with a bank id, before the first posting, with no institution or no security beside it
    marked = [
        acct("Assets:A", ("cash-position", " SPAXX "), ("account_number", "1"), held=("USD",)),
        acct("Assets:B", ("cash-position", "USD"), ("institution", "B")),
    ]
    assert investment_accounts(marked, DAY, {"USD": True}, ("USD",), tree(marked)) == {
        "Assets:A": Investment("cash", None),
        "Assets:B": Investment("cash", Institution("B", "Assets:B")),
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


def test_the_money_accounts_not_counted_are_named() -> None:
    marks = {"USD": True, "INR": True, "VOO": False}
    found = investment_accounts(ACCOUNTS, DAY, marks, ("USD",), tree(ACCOUNTS))
    # at an institution holding a security: not one whose type says checking or savings, not the parent that holds
    # nothing, not a bank's (no security there), nor an account with no institution
    assert cash_not_marked(ACCOUNTS, DAY, found, tree(ACCOUNTS)) == {
        "Assets:US:Harbor:Settlement": HARBOR,
        "Assets:US:Harbor:Sweep": HARBOR,
    }
    # nor where the institution holds only a deposit: a bank's account beside its fixed deposit
    bank = [*ACCOUNTS, acct("Assets:IN:Kaveri:Everyday", ("institution", "Kaveri"), held=("INR",))]
    found_there = investment_accounts(bank, DAY, marks, ("USD",), tree(bank))
    assert "Assets:IN:Kaveri:Everyday" not in cash_not_marked(bank, DAY, found_there, tree(bank))
    later = acct("Assets:US:Harbor:X", held=("USD",), opened=date(2026, 12, 13))
    assert cash_not_marked([*ACCOUNTS, later], DAY, found, tree([*ACCOUNTS, later])).keys() == {
        "Assets:US:Harbor:Settlement",
        "Assets:US:Harbor:Sweep",
    }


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
