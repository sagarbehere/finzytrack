"""`accounts.balances` on a synthetic mirror (S0324; A-accounts AC1b; Full weight: money).

Spec: `design/specs/verticals/A-accounts.md` B.2's `accounts.balances` row and Finance meaning 1 (the balance at the end
of the as-of day: Assets, Liabilities, Equity), 2 (the total over the period: Income, Expenses; Equity is a balance,
L3-06), 3 (a parent's figure is its own postings plus every sub-account's; the panel says what it holds that its rows
do not: its own postings, MR2-7, MR4-6, and the money in closed accounts, MR3-1), 4 (pending = the `!` transactions,
counted in the balance; the cleared figure leaves them out), 5 (units, never cost); conventions §3 (a computed
balance's display precision, JB-13). The mirror's running balances are written as the engine's build writes them
(`tests.transactions.support.running_of`); Beancount itself is the oracle in `test_balances_oracle.py`.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.platform.errors import ErrorCode
from tests.transactions.support import GEN1, GEN2, P, Rig, T, refusal

pytestmark = [
    pytest.mark.op("accounts.balances"),
    pytest.mark.cap("CAP-ACCT-TREE"),
    pytest.mark.cap("CAP-ACCT-PERIOD-BAL"),
    pytest.mark.inv("INV-06"),
]

OPENED = "2026-01-01"


def chart(
    names: list[str], closed: dict[str, str] | None = None, kinds: dict[str, str | None] | None = None
) -> tuple[list[tuple[str, str | None, str, str | None]], list[tuple[str, str | None]]]:
    """The mirror's `accounts` rows for `names` and its `account_parents` rows (each parent no name opens), as the
    build derives them; a kind is the root's unless `kinds` names the root (a custom root)."""
    closed, kinds = closed or {}, kinds or {}

    def kind(name: str) -> str | None:
        root = name.split(":")[0]
        return kinds.get(root, root)

    accounts = [(n, kind(n), OPENED, closed.get(n)) for n in names]
    parents = sorted(
        {(":".join(n.split(":")[:k]), kind(n)) for n in names for k in range(1, n.count(":") + 1)}
        - {(n, kind(n)) for n in names}
    )
    return accounts, parents


NAMES = [
    "Assets:Bank",
    "Assets:Bank:Checking",
    "Assets:Bank:Savings",
    "Assets:Bank:OldSav",
    "Assets:Brokerage",
    "Assets:Transfer",
    "Liabilities:Card",
    "Equity:Opening",
    "Income:Salary",
    "Income:Interest",
    "Expenses:Groceries",
    "Expenses:Gym",
    "Expenses:Rent",
]
HOUSEHOLD = [
    T(
        "2026-10-01",
        "Bank",
        "opening",
        (
            P("Assets:Bank:Checking", "5000.00"),
            P("Assets:Bank:Savings", "10000.00"),
            P("Assets:Bank:OldSav", "12.40"),
            P("Equity:Opening", "-15012.40"),
        ),
    ),
    T("2026-11-02", "Employer", "salary", (P("Assets:Bank:Checking", "3200.00"), P("Income:Salary", "-3200.00"))),
    T("2026-11-03", "Landlord", "rent", (P("Assets:Bank:Checking", "-1200.00"), P("Expenses:Rent", "1200.00"))),
    T(
        "2026-11-06",
        "Broker",
        "buy",
        (
            P("Assets:Brokerage", "10", "VTI", cost=("58.50", "USD")),
            P("Equity:Opening", "-585.00", "USD"),
        ),
    ),
    T("2026-11-08", "Corner Bakery", "bread", (P("Assets:Bank:Checking", "-38.00"), P("Expenses:Groceries", "38.00"))),
    T("2026-11-14", "Market Hall", "veg", (P("Assets:Bank:Checking", "-30.00"), P("Expenses:Groceries", "30.00"))),
    T("2026-11-14", "Market Hall", "veg", (P("Assets:Bank:Checking", "-30.00"), P("Expenses:Groceries", "30.00"))),
    T("2026-11-25", "Me", "sent", (P("Assets:Bank:Checking", "-100.00"), P("Assets:Transfer", "100.00"))),
    T("2026-11-26", "Me", "received", (P("Assets:Transfer", "-100.00"), P("Assets:Bank:Savings", "100.00"))),
    T("2026-11-27", "Coffee", "coffee", (P("Assets:Bank:Checking", "-22.00"), P("Expenses:Groceries", "22.00"))),
    T("2026-11-29", "City Gym", "gym", (P("Assets:Bank:Checking", "-45.00"), P("Expenses:Gym", "45.00")), flag="!"),
    T("2026-11-30", "Bank", "interest", (P("Assets:Bank", "5.00"), P("Income:Interest", "-5.00"))),
    T(
        "2027-01-05",
        "Landlord",
        "scheduled rent",
        (P("Assets:Bank:Checking", "-1200.00"), P("Expenses:Rent", "1200.00")),
    ),
]


def household(tmp_path: Path, **more: Any) -> Rig:
    accounts, parents = chart(NAMES, closed={"Assets:Bank:OldSav": "2026-10-20"})
    return Rig(tmp_path, HOUSEHOLD, accounts=accounts, parents=parents, **more)


def held(units: str, cleared: str | None = None, own: str | None = None, pending: str | None = None) -> dict[str, Any]:
    cleared = units if cleared is None else cleared
    return {
        "units": units,
        "cleared_units": cleared,
        "pending_units": pending if pending is not None else format(Decimal(units) - Decimal(cleared), "f"),
        "own_units": own,
    }


def by_name(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {a["name"]: a for a in data["items"]}


def figures(item: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {c["commodity"]: {k: v for k, v in c.items() if k != "commodity"} for c in item["commodities"]}


def balances(rig: Rig, **params: Any) -> dict[str, Any]:
    return rig.get("accounts.balances", limit=1000, **params)["data"]


def summed(in_closed: dict[str, Any] | None) -> dict[str, Any] | None:
    """`in_closed`'s count and sums, without S0329's `items` (each closed account, its own tests below)."""
    return None if in_closed is None else {"accounts": in_closed["accounts"], "units": in_closed["units"]}


# -- the household example (A-accounts Finance meaning 1-4) --------------------------------------------------------


def test_the_household_example_at_the_end_of_november(tmp_path: Path) -> None:
    data = balances(household(tmp_path), as_of="2026-11-30", period_from="2026-11-01")
    got = by_name(data)
    # Meaning 1 and 4: the balance at the end of the day counts the pending gym; cleared leaves it out.
    assert figures(got["Assets:Bank:Checking"]) == {"EUR": held("6735.00", "6780.00", pending="-45.00")}
    # Meaning 3: a parent counts its own postings and every sub-account's, the closed one's too.
    assert figures(got["Assets:Bank"]) == {"EUR": held("16852.40", "16897.40", own="5.00")}
    assert summed(got["Assets:Bank"]["in_closed"]) == {"accounts": 1, "units": [{"commodity": "EUR", "units": "12.40"}]}
    assert summed(got["Assets"]["in_closed"]) == summed(got["Assets:Bank"]["in_closed"])
    assert got["Assets:Bank:Checking"]["in_closed"] is None
    # Meaning 5: a lot at cost counts its units, never its cost; each commodity its own sum.
    assert figures(got["Assets:Brokerage"]) == {"VTI": held("10")}
    assert figures(got["Assets"]) == {"EUR": held("16852.40", "16897.40", own="0.00"), "VTI": held("10", own="0")}
    # Meaning 2: a total over the period, never a balance; the pending gym is in it, and not in its cleared part.
    assert figures(got["Expenses:Groceries"]) == {"EUR": held("120.00")}
    # Nothing cleared yet reads 0 with no decimals (the mirror's running sum, S0319); the screen applies precision.
    assert figures(got["Expenses:Gym"]) == {"EUR": held("45.00", "0", pending="45.00")}
    assert figures(got["Expenses"]) == {"EUR": held("1365.00", "1320.00", own="0.00")}
    assert figures(got["Income"]) == {"EUR": held("-3205.00", own="0.00")}
    # Equity is a balance at any date, never a period's flow (L3-06).
    assert figures(got["Equity:Opening"]) == {"EUR": held("-15012.40"), "USD": held("-585.00")}
    assert [got[n]["basis"] for n in ("Assets", "Liabilities", "Equity", "Income", "Expenses")] == [
        "balance",
        "balance",
        "balance",
        "period",
        "period",
    ]
    # A holding account at zero shows its zero; a leaf has no own figure.
    assert figures(got["Assets:Transfer"]) == {"EUR": held("0.00")}


def test_the_scheduled_rent_counts_only_from_its_day(tmp_path: Path) -> None:
    rig = household(tmp_path)
    before = by_name(balances(rig, as_of="2026-12-31", period_from="2026-01-01"))
    after = by_name(balances(rig, as_of="2027-01-05", period_from="2026-01-01"))
    assert figures(before["Assets:Bank:Checking"])["EUR"]["units"] == "6735.00"
    assert figures(after["Assets:Bank:Checking"])["EUR"]["units"] == "5535.00"
    assert figures(before["Expenses:Rent"])["EUR"]["units"] == "1200.00"
    assert figures(after["Expenses:Rent"])["EUR"]["units"] == "2400.00"


def test_the_period_bounds_are_both_included(tmp_path: Path) -> None:
    """The near miss of an off-by-one cut: the first day and the last day of the period each count."""
    rig = household(tmp_path)
    day = by_name(balances(rig, as_of="2026-11-14", period_from="2026-11-14"))
    assert figures(day["Expenses:Groceries"]) == {"EUR": held("60.00")}
    eve = by_name(balances(rig, as_of="2026-11-13", period_from="2026-11-08"))
    assert figures(eve["Expenses:Groceries"]) == {"EUR": held("38.00")}


def test_an_account_with_no_posting_in_the_period_lists_no_commodity(tmp_path: Path) -> None:
    got = by_name(balances(household(tmp_path), as_of="2026-12-31", period_from="2026-12-01"))
    assert got["Expenses:Groceries"]["commodities"] == []
    assert got["Expenses"]["commodities"] == []
    # a balance still holds what it held: the period never applies to it
    assert figures(got["Assets:Bank:Savings"]) == {"EUR": held("10100.00")}


def test_without_a_period_start_income_and_expenses_count_from_the_first_posting(tmp_path: Path) -> None:
    got = by_name(balances(household(tmp_path), as_of="2026-11-30"))
    assert figures(got["Expenses:Groceries"]) == {"EUR": held("120.00")}
    assert figures(got["Income:Salary"]) == {"EUR": held("-3200.00")}


def test_before_any_posting_every_account_is_empty(tmp_path: Path) -> None:
    data = balances(household(tmp_path), as_of="2025-12-31")
    assert all(a["commodities"] == [] and a["in_closed"] is None for a in data["items"])
    assert all(r["commodities"] == [] for r in data["roots"])
    assert data["precision"] == []


def test_a_commodity_sold_out_reads_zero_and_another_with_no_posting_in_scope_is_left_out(tmp_path: Path) -> None:
    txns = [
        T("2026-01-02", "Broker", "buy", (P("Assets:Broker", "3", "VTI"), P("Assets:Broker:Cash", "-300.00", "USD"))),
        T("2026-02-02", "Broker", "sell", (P("Assets:Broker", "-3", "VTI"), P("Assets:Broker:Cash", "310.00", "USD"))),
        T("2026-03-02", "Shop", "gift", (P("Expenses:Gifts", "10.00"), P("Assets:Broker:Cash", "-10.00"))),
    ]
    accounts, parents = chart(["Assets:Broker", "Assets:Broker:Cash", "Expenses:Gifts"])
    got = by_name(balances(Rig(tmp_path, txns, accounts=accounts, parents=parents), as_of="2026-02-28"))
    assert figures(got["Assets:Broker"]) == {"USD": held("10.00", own="0.00"), "VTI": held("0", own="0")}
    assert "EUR" not in figures(got["Assets:Broker:Cash"])


# -- own postings and closed accounts (MR2-7, MR3-1, MR4-6) -----------------------------------------------------------


def test_own_is_the_parent_less_its_sub_accounts_also_one_no_open_names(tmp_path: Path) -> None:
    """A sub-account the ledger never opened (Beancount reports it, and still counts its postings) is a sub-account:
    its money is never taken for the parent's own."""
    txns = [
        T("2026-01-02", "A", "own", (P("Assets:Bank", "5.00"), P("Income:X", "-5.00"))),
        T("2026-01-03", "A", "child", (P("Assets:Bank:Ghost", "7.00"), P("Income:X", "-7.00"))),
        T("2026-01-04", "A", "grandchild", (P("Assets:Bank:Ghost:Deep", "1.00"), P("Income:X", "-1.00"))),
    ]
    accounts, parents = chart(["Assets:Bank", "Income:X"])
    got = by_name(balances(Rig(tmp_path, txns, accounts=accounts, parents=parents), as_of="2026-12-31"))
    assert figures(got["Assets:Bank"]) == {"EUR": held("13.00", own="5.00")}
    assert figures(got["Assets"]) == {"EUR": held("13.00", own="0.00")}
    assert figures(got["Income:X"]) == {"EUR": held("-13.00")}


def test_own_is_absent_when_the_sub_accounts_hold_no_posting(tmp_path: Path) -> None:
    """B.2 "As built": `own_units` only on an account with a sub-account holding postings; one opened and never used
    is no reason to show it (S0324 fix round 1, verifier F2)."""
    txns = [T("2026-01-02", "A", "a", (P("Assets:Bank", "5.00"), P("Equity:E", "-5.00")))]
    accounts, parents = chart(["Assets:Bank", "Assets:Bank:Unused", "Equity:E"])
    got = by_name(balances(Rig(tmp_path, txns, accounts=accounts, parents=parents), as_of="2026-12-31"))
    assert figures(got["Assets:Bank"]) == {"EUR": held("5.00")}
    assert figures(got["Assets"]) == {"EUR": held("5.00", own="0.00")}  # the near miss: Bank holds postings


def test_a_parent_is_the_longest_name_it_sits_under_never_one_that_only_starts_alike(tmp_path: Path) -> None:
    """Finance meaning 3 on names that start alike (`Assets:Ba`, `Assets:Bank-X` sort between `Assets:Bank` and its
    sub-accounts) and on non-ASCII names: own = the account less its direct sub-accounts (fix round 1, verifier F5:
    the parent is found among the names by `_under`)."""
    txns = [
        T(
            "2026-01-02",
            "A",
            "a",
            (
                P("Assets:Ba", "1.00"),
                P("Assets:Bank", "2.00"),
                P("Assets:Bank-X", "4.00"),
                P("Assets:Bank:Y", "8.00"),
                P("Assets:Bänk", "16.00"),
                P("Assets:Bänk:Girö€", "32.00"),
                P("Assets:Bänk:Girö€:Ünter", "64.00"),
                P("Equity:E", "-127.00"),
            ),
        )
    ]
    names = ["Assets:Ba", "Assets:Bank", "Assets:Bank-X", "Assets:Bank:Y", "Assets:Bänk:Girö€:Ünter", "Equity:E"]
    accounts, parents = chart([*names, "Assets:Bänk", "Assets:Bänk:Girö€"])
    got = by_name(balances(Rig(tmp_path, txns, accounts=accounts, parents=parents), as_of="2026-12-31"))
    assert figures(got["Assets:Ba"]) == {"EUR": held("1.00")}
    assert figures(got["Assets:Bank"]) == {"EUR": held("10.00", own="2.00")}
    assert figures(got["Assets:Bank-X"]) == {"EUR": held("4.00")}
    assert figures(got["Assets:Bänk"]) == {"EUR": held("112.00", own="16.00")}
    assert figures(got["Assets:Bänk:Girö€"]) == {"EUR": held("96.00", own="32.00")}
    assert figures(got["Assets"]) == {"EUR": held("127.00", own="0.00")}


def test_money_in_closed_accounts_counts_each_holding_account_once(tmp_path: Path) -> None:
    txns = [
        T("2026-01-02", "A", "a", (P("Assets:Old", "2.00"), P("Assets:Old:Inner", "3.00"), P("Equity:E", "-5.00"))),
        T("2026-01-03", "A", "b", (P("Assets:Gone", "4.00", "USD"), P("Equity:E", "-4.00", "USD"))),
        T("2026-01-04", "A", "c", (P("Assets:Empty", "1.00"), P("Equity:E", "-1.00"))),
        T("2026-01-05", "A", "d", (P("Assets:Empty", "-1.00"), P("Equity:E", "1.00"))),
        T("2026-01-06", "A", "e", (P("Assets:Open", "9.00"), P("Equity:E", "-9.00"))),
    ]
    names = ["Assets:Old", "Assets:Old:Inner", "Assets:Gone", "Assets:Empty", "Assets:Open", "Equity:E"]
    closed = {
        "Assets:Old": "2026-02-01",
        "Assets:Old:Inner": "2026-02-01",
        "Assets:Gone": "2026-02-01",
        "Assets:Empty": "2026-02-01",
    }
    accounts, parents = chart(names, closed=closed)
    got = by_name(balances(Rig(tmp_path, txns, accounts=accounts, parents=parents), as_of="2026-12-31"))
    # Old holds 2.00 of its own and Inner 3.00: two accounts, 5.00, never Old's 5.00 again; Empty holds nothing.
    assert summed(got["Assets"]["in_closed"]) == {
        "accounts": 3,
        "units": [{"commodity": "EUR", "units": "5.00"}, {"commodity": "USD", "units": "4.00"}],
    }
    assert summed(got["Assets:Old"]["in_closed"]) == {"accounts": 1, "units": [{"commodity": "EUR", "units": "3.00"}]}
    assert got["Assets:Empty"]["in_closed"] is None
    assert got["Equity"]["in_closed"] is None


def test_an_account_closed_after_as_of_counts_as_closed(tmp_path: Path) -> None:
    """Decision: closed means closed now (a `close` at any date), as the page hides it; the contract says so. At
    2026-10-10 OldSav (closed 2026-10-20) was still open, and its 12.40 is "in 1 closed account" (fix round 1,
    verifier F4, finance red team F1/F2)."""
    got = by_name(balances(household(tmp_path), as_of="2026-10-10"))
    assert summed(got["Assets:Bank"]["in_closed"]) == {"accounts": 1, "units": [{"commodity": "EUR", "units": "12.40"}]}
    assert summed(got["Assets"]["in_closed"]) == {"accounts": 1, "units": [{"commodity": "EUR", "units": "12.40"}]}


def test_a_closed_accounts_money_cancelling_out_is_still_two_accounts(tmp_path: Path) -> None:
    txns = [T("2026-01-02", "A", "a", (P("Assets:P:One", "5.00"), P("Assets:P:Two", "-5.00")))]
    closed = {"Assets:P:One": "2026-02-01", "Assets:P:Two": "2026-02-01"}
    accounts, parents = chart(["Assets:P:One", "Assets:P:Two"], closed=closed)
    got = by_name(balances(Rig(tmp_path, txns, accounts=accounts, parents=parents), as_of="2026-12-31"))
    assert summed(got["Assets:P"]["in_closed"]) == {"accounts": 2, "units": [{"commodity": "EUR", "units": "0.00"}]}


def test_a_closed_expense_account_counts_only_within_the_period(tmp_path: Path) -> None:
    txns = [T("2026-01-02", "A", "a", (P("Expenses:Old", "19.90"), P("Liabilities:Card", "-19.90")))]
    accounts, parents = chart(["Expenses:Old", "Liabilities:Card"], closed={"Expenses:Old": "2026-03-01"})
    rig = Rig(tmp_path, txns, accounts=accounts, parents=parents)
    year = by_name(balances(rig, as_of="2026-12-31", period_from="2026-01-01"))
    assert summed(year["Expenses"]["in_closed"]) == {"accounts": 1, "units": [{"commodity": "EUR", "units": "19.90"}]}
    later = by_name(balances(rig, as_of="2026-12-31", period_from="2026-02-01"))
    assert later["Expenses"]["in_closed"] is None


# -- kinds, roots, precision, documents ---------------------------------------------------------------------------


def test_custom_root_names_take_the_mirrors_kind(tmp_path: Path) -> None:
    kinds: dict[str, str | None] = {"Vermoegen": "Assets", "Ausgaben": "Expenses", "Fremd": None}
    txns = [
        T(
            "2026-01-02",
            "A",
            "a",
            (P("Vermoegen:Giro", "100.00", kind="Assets"), P("Ausgaben:Essen", "-100.00", kind="Expenses")),
        ),
        T(
            "2026-03-02",
            "A",
            "b",
            (P("Vermoegen:Giro", "-7.30", kind="Assets"), P("Ausgaben:Essen", "7.30", kind="Expenses")),
        ),
        T("2026-03-03", "A", "c", (P("Fremd:X", "1.00", kind=None), P("Vermoegen:Giro", "-1.00", kind="Assets"))),
    ]
    accounts, parents = chart(["Vermoegen:Giro", "Ausgaben:Essen", "Fremd:X"], kinds=kinds)
    data = balances(
        Rig(tmp_path, txns, accounts=accounts, parents=parents), as_of="2026-12-31", period_from="2026-03-01"
    )
    got = by_name(data)
    assert (got["Vermoegen"]["account_kind"], got["Vermoegen"]["basis"]) == ("Assets", "balance")
    assert figures(got["Vermoegen:Giro"]) == {"EUR": held("91.70")}
    assert (got["Ausgaben"]["account_kind"], got["Ausgaben"]["basis"]) == ("Expenses", "period")
    assert figures(got["Ausgaben:Essen"]) == {"EUR": held("7.30")}
    # A root the mirror cannot map is never taken for Income or Expenses (CAP-ACCT-CUSTOM-ROOTS): a balance.
    assert (got["Fremd:X"]["account_kind"], got["Fremd:X"]["basis"]) == (None, "balance")
    assert figures(got["Fremd:X"]) == {"EUR": held("1.00")}
    # The roots, on every page, in the kinds' order, an unknown one last.
    assert [(r["name"], r["account_kind"]) for r in data["roots"]] == [
        ("Vermoegen", "Assets"),
        ("Ausgaben", "Expenses"),
        ("Fremd", None),
    ]


def test_a_one_letter_root_is_a_parent(tmp_path: Path) -> None:
    """CAP-ACCT-CUSTOM-ROOTS (verifier r2 F2): `option "name_assets" "A"` is a valid ledger, so a name's first start
    is one character long: `A:B` sits under `A`, and `A` counts it (Finance meaning 3)."""
    kinds: dict[str, str | None] = {"A": "Assets", "E": "Equity"}
    txns = [
        T(
            "2026-01-02",
            "A",
            "a",
            (
                P("A:B", "2.00", kind="Assets"),
                P("A:B:C", "4.00", kind="Assets"),
                P("E:O", "-6.00", kind="Equity"),
            ),
        )
    ]
    accounts, parents = chart(["A:B", "A:B:C", "E:O"], kinds=kinds)
    data = balances(Rig(tmp_path, txns, accounts=accounts, parents=parents), as_of="2026-12-31")
    got = by_name(data)
    assert figures(got["A:B"]) == {"EUR": held("6.00", own="2.00")}  # the near miss: a two-letter start
    assert figures(got["A"]) == {"EUR": held("6.00", own="0.00")}
    assert [r["name"] for r in data["roots"]] == ["A", "E"]


def test_the_roots_come_with_every_page(tmp_path: Path) -> None:
    rig = household(tmp_path)
    whole = balances(rig, as_of="2026-11-30", period_from="2026-11-01")
    first = rig.get("accounts.balances", as_of="2026-11-30", period_from="2026-11-01", limit=2)["data"]
    later = rig.get(
        "accounts.balances", as_of="2026-11-30", period_from="2026-11-01", limit=2, cursor=first["next_cursor"]
    )["data"]
    assert first["roots"] == later["roots"] == whole["roots"]
    assert [r["name"] for r in whole["roots"]] == ["Assets", "Liabilities", "Equity", "Income", "Expenses"]
    assert whole["roots"][0] == by_name(whole)["Assets"]


def test_precision_is_the_ledgers_display_precision_else_two(tmp_path: Path) -> None:
    rig = household(tmp_path, commodities=[("EUR", 2), ("USD", 3), ("VTI", None)])
    data = balances(rig, as_of="2026-11-30")
    assert data["precision"] == [
        {"commodity": "EUR", "digits": 2},
        {"commodity": "USD", "digits": 3},
        {"commodity": "VTI", "digits": 2},
    ]
    later = balances(household(tmp_path / "none"), as_of="2026-11-30")  # no commodity row at all
    assert {p["digits"] for p in later["precision"]} == {2}


def test_the_precision_covers_the_roots_commodities_on_a_small_page(tmp_path: Path) -> None:
    """B.2 "As built": `precision` for every commodity the page shows, the roots' included (fix round 1, verifier F3):
    the first page of one account shows the roots' USD and VTI too."""
    rig = household(tmp_path, commodities=[("EUR", 2), ("USD", 3), ("VTI", 0)])
    first = rig.get("accounts.balances", as_of="2026-11-30", limit=1)["data"]
    assert [i["name"] for i in first["items"]] == ["Assets"]
    shown = {c["commodity"] for r in first["roots"] + first["items"] for c in r["commodities"]}
    assert shown == {"EUR", "USD", "VTI"}
    assert first["precision"] == [
        {"commodity": "EUR", "digits": 2},
        {"commodity": "USD", "digits": 3},
        {"commodity": "VTI", "digits": 0},
    ]


@pytest.mark.cap("CAP-ACCT-DOC-COUNT")
def test_the_document_count_is_the_accounts_own(tmp_path: Path) -> None:
    rig = household(
        tmp_path,
        documents=[
            ("Assets:Bank:Checking", "2026-10-31"),
            ("Assets:Bank:Checking", "2027-02-01"),
            ("Assets:Bank", "2026-01-01"),
        ],
    )
    got = by_name(balances(rig, as_of="2026-11-30"))
    assert (got["Assets:Bank:Checking"]["document_count"], got["Assets:Bank"]["document_count"]) == (2, 1)
    assert got["Assets"]["document_count"] == 0


def test_the_balance_is_the_one_figure_the_one_account_list_shows(tmp_path: Path) -> None:
    """One figure on both screens (TS32, R2-TQ2): the balance at the end of the day equals `transactions.list`'s
    `balance_after` on the day's last posting of the account."""
    rig = household(tmp_path)
    got = by_name(balances(rig, as_of="2026-11-14"))
    items = rig.get(
        "transactions.list",
        account="Assets:Bank",
        account_match="subtree",
        date_to="2026-11-14",
        sort="date",
        direction="desc",
        limit=1,
    )["data"]["items"]
    last = next(p for p in items[0]["postings"] if p["account"].startswith("Assets:Bank"))
    assert {"commodity": "EUR", "units": figures(got["Assets:Bank"])["EUR"]["units"]} in last["balance_after"]


# -- paging, cursors, refusals ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("limit", [1, 3, 7])
def test_pages_walk_accounts_lists_order_both_ways(tmp_path: Path, limit: int) -> None:
    rig = household(tmp_path)
    params = {"as_of": "2026-11-30", "period_from": "2026-11-01"}
    whole = balances(rig, **params)["items"]
    listed = [a["name"] for a in rig.get("accounts.list", limit=1000)["data"]["items"]]
    assert [a["name"] for a in whole] == listed
    seen: list[dict[str, Any]] = []
    cursor: str | None = None
    last: dict[str, Any] = {}
    while True:
        extra = {} if cursor is None else {"cursor": cursor}
        last = rig.get("accounts.balances", limit=limit, **params, **extra)["data"]
        seen += last["items"]
        cursor = last["next_cursor"]
        if cursor is None:
            break
    assert seen == whole
    cursor = last["prev_cursor"]
    back: list[dict[str, Any]] = last["items"]
    while cursor is not None:
        page = rig.get("accounts.balances", limit=limit, cursor=cursor, **params)["data"]
        back = page["items"] + back
        cursor = page["prev_cursor"]
    assert back == whole


@pytest.mark.error_code("CURSOR_MISMATCH")
@pytest.mark.parametrize("other", [{"as_of": "2026-11-29"}, {"period_from": "2026-11-02"}, {"period_from": None}])
def test_a_cursor_read_with_another_period_is_a_mismatch(tmp_path: Path, other: dict[str, Any]) -> None:
    rig = household(tmp_path)
    params: dict[str, Any] = {"as_of": "2026-11-30", "period_from": "2026-11-01"}
    cursor = rig.get("accounts.balances", limit=2, **params)["data"]["next_cursor"]
    changed = {k: v for k, v in {**params, **other}.items() if v is not None}
    assert refusal(rig.request("accounts.balances", limit=2, cursor=cursor, **changed))[1] == ErrorCode.CURSOR_MISMATCH
    assert rig.get("accounts.balances", limit=2, cursor=cursor, **params)["data"]["items"]  # the near miss


@pytest.mark.error_code("CURSOR_STALE")
def test_a_cursor_of_another_generation_is_stale(tmp_path: Path) -> None:
    rig = household(tmp_path)
    cursor = rig.get("accounts.balances", as_of="2026-11-30", limit=2)["data"]["next_cursor"]
    rig.swap(GEN2)
    _, code, details = refusal(rig.request("accounts.balances", as_of="2026-11-30", limit=2, cursor=cursor))
    assert code == ErrorCode.CURSOR_STALE
    restarted = rig.get("accounts.balances", as_of="2026-11-30", limit=2, cursor=details["restart_cursor"])["data"]
    assert [a["name"] for a in restarted["items"]] == ["Assets:Bank:Checking", "Assets:Bank:OldSav"]


@pytest.mark.parametrize(
    "params",
    [
        pytest.param({}, id="no as_of"),
        pytest.param({"as_of": "2026-11-31"}, id="not a day"),
        pytest.param({"as_of": "2026-11-30", "period_from": "2026-12-01"}, id="a period that starts after it ends"),
        pytest.param({"as_of": "2026-11-30", "period_from": "30.11.2026"}, id="not ISO"),
    ],
)
def test_a_period_out_of_its_shape_is_refused(tmp_path: Path, params: dict[str, Any]) -> None:
    status, code, _ = refusal(household(tmp_path).request("accounts.balances", **params))
    assert (status, code) == (422, ErrorCode.VALIDATION_FAILED)


def test_a_one_day_period_is_not_refused(tmp_path: Path) -> None:
    """The near miss of the refusal above: a period may start on the day it ends."""
    assert balances(household(tmp_path), as_of="2026-11-30", period_from="2026-11-30")["items"]


def corrupt(rig: Rig, sql: str, *params: object) -> None:
    con = sqlite3.connect(rig.folder / GEN1)
    try:
        con.execute(sql, params)
        con.commit()
    finally:
        con.close()


@pytest.mark.parametrize("units", ["NaN", "1E+2", " 5.00", "+5.00", "5.", "", "5\n"])
def test_a_figure_not_in_the_mirrors_notation_is_never_answered(tmp_path: Path, units: str) -> None:
    rig = household(tmp_path)
    corrupt(rig, "UPDATE m_running_balances SET units = ? WHERE account = 'Assets:Bank:Savings'", units)
    status, code, _ = refusal(rig.request("accounts.balances", as_of="2026-11-30"))
    assert (status, code) == (503, "MIRROR_UNAVAILABLE")


def test_a_cleared_figure_not_in_the_mirrors_notation_is_never_answered(tmp_path: Path) -> None:
    rig = household(tmp_path)
    corrupt(rig, "UPDATE m_running_balances SET cleared_units = 'x' WHERE account = 'Expenses:Gym'")
    status, code, _ = refusal(rig.request("accounts.balances", as_of="2026-11-30"))
    assert (status, code) == (503, "MIRROR_UNAVAILABLE")


def test_a_mirror_whose_postings_are_not_in_date_order_is_never_cut_by_date(tmp_path: Path) -> None:
    """The day cuts rely on Beancount's entry order (date first) being the postings' order; a mirror that breaks it
    answers MIRROR_UNAVAILABLE, never a figure cut at the wrong posting."""
    rig = household(tmp_path)
    corrupt(rig, "UPDATE m_running_balances SET date = '2026-11-01' WHERE date = '2026-11-30'")
    status, code, _ = refusal(rig.request("accounts.balances", as_of="2026-11-15"))
    assert (status, code) == (503, "MIRROR_UNAVAILABLE")
    assert balances(household(tmp_path / "fine"), as_of="2026-11-15")["items"]  # the near miss


def test_a_mirror_out_of_date_order_at_the_start_cut_only_is_never_cut_by_date(tmp_path: Path) -> None:
    """The start cut checks the order too (fix round 1, verifier F1): the end cut (2027-12-31, after every posting) is
    sound, only the start cut (2026-11-15) falls inside the broken order."""
    rig = household(tmp_path)
    corrupt(rig, "UPDATE m_running_balances SET date = '2026-11-01' WHERE date = '2026-11-30'")
    status, code, _ = refusal(rig.request("accounts.balances", as_of="2027-12-31", period_from="2026-11-15"))
    assert (status, code) == (503, "MIRROR_UNAVAILABLE")
    assert balances(rig, as_of="2027-12-31")["items"]  # the near miss: the same mirror with no start cut


@pytest.mark.parametrize("digits", ["two", -1, 2.5])
def test_a_precision_not_a_whole_number_of_decimals_is_never_answered(tmp_path: Path, digits: object) -> None:
    rig = household(tmp_path, commodities=[("EUR", 2)])
    corrupt(rig, "UPDATE m_commodities SET display_precision = ? WHERE code = 'EUR'", digits)
    status, code, _ = refusal(rig.request("accounts.balances", as_of="2026-11-30"))
    assert (status, code) == (503, "MIRROR_UNAVAILABLE")


# -- S0329 (A-accounts UI1a; BL-0561): each closed account, and the ledger's operating currencies --------------------


def closed_item(account: str, close_date: str, **units: str) -> dict[str, Any]:
    return {
        "account": account,
        "close_date": close_date,
        "units": [{"commodity": c, "units": u} for c, u in units.items()],
    }


def test_each_closed_account_below_is_listed_with_its_close_date_and_own_figure(tmp_path: Path) -> None:
    """BL-0561 (S0324 finance red team F1 (b), F5; MR3-1, MR2-7): the list the "incl. … in 1 closed account" words
    open names each closed account with its close date and what it holds itself, the terms `in_closed` sums."""
    got = by_name(balances(household(tmp_path), as_of="2026-11-30", period_from="2026-11-01"))
    expected = [closed_item("Assets:Bank:OldSav", "2026-10-20", EUR="12.40")]
    assert got["Assets:Bank"]["in_closed"]["items"] == expected
    assert got["Assets"]["in_closed"]["items"] == expected


def test_a_closed_account_inside_a_closed_one_is_listed_once_with_its_own_part(tmp_path: Path) -> None:
    txns = [
        T("2026-01-02", "A", "a", (P("Assets:Old", "2.00"), P("Assets:Old:Inner", "3.00"), P("Equity:E", "-5.00"))),
        T("2026-01-03", "A", "b", (P("Assets:Gone", "4.00", "USD"), P("Equity:E", "-4.00", "USD"))),
        T("2026-01-03", "A", "b2", (P("Assets:Gone", "0.50"), P("Equity:E", "-0.50"))),
        T("2026-01-04", "A", "c", (P("Assets:Empty", "1.00"), P("Equity:E", "-1.00"))),
        T("2026-01-05", "A", "d", (P("Assets:Empty", "-1.00"), P("Equity:E", "1.00"))),
    ]
    names = ["Assets:Old", "Assets:Old:Inner", "Assets:Gone", "Assets:Empty", "Equity:E"]
    closed = {"Assets:Old": "2026-02-01", "Assets:Old:Inner": "2026-02-03", "Assets:Gone": "2026-02-02"}
    closed["Assets:Empty"] = "2026-02-04"
    accounts, parents = chart(names, closed=closed)
    got = by_name(balances(Rig(tmp_path, txns, accounts=accounts, parents=parents), as_of="2026-12-31"))
    # by name; Old's own 2.00 (never its 5.00 with Inner); Gone's two commodities; Empty holds nothing: not listed
    assert got["Assets"]["in_closed"]["items"] == [
        closed_item("Assets:Gone", "2026-02-02", EUR="0.50", USD="4.00"),
        closed_item("Assets:Old", "2026-02-01", EUR="2.00"),
        closed_item("Assets:Old:Inner", "2026-02-03", EUR="3.00"),
    ]
    assert got["Assets:Old"]["in_closed"]["items"] == [closed_item("Assets:Old:Inner", "2026-02-03", EUR="3.00")]
    assert summed(got["Assets"]["in_closed"]) == {
        "accounts": 3,
        "units": [{"commodity": "EUR", "units": "5.50"}, {"commodity": "USD", "units": "4.00"}],
    }


def test_a_closed_account_lists_only_the_commodities_it_holds_money_in(tmp_path: Path) -> None:
    txns = [
        T("2026-01-02", "A", "a", (P("Assets:Old", "2.00"), P("Equity:E", "-2.00"))),
        T("2026-01-03", "A", "b", (P("Assets:Old", "3", "VTI"), P("Equity:E", "-3", "VTI"))),
        T("2026-01-04", "A", "c", (P("Assets:Old", "-3", "VTI"), P("Equity:E", "3", "VTI"))),
    ]
    accounts, parents = chart(["Assets:Old", "Equity:E"], closed={"Assets:Old": "2026-02-01"})
    got = by_name(balances(Rig(tmp_path, txns, accounts=accounts, parents=parents), as_of="2026-12-31"))
    assert got["Assets"]["in_closed"]["items"] == [closed_item("Assets:Old", "2026-02-01", EUR="2.00")]


def test_closed_accounts_cancelling_out_are_each_listed(tmp_path: Path) -> None:
    """S0324 finance red team F4: the sum reads 0.00, so the window words it from the accounts; each one is here."""
    txns = [T("2026-01-02", "A", "a", (P("Assets:P:One", "5.00"), P("Assets:P:Two", "-5.00")))]
    closed = {"Assets:P:One": "2026-02-01", "Assets:P:Two": "2026-02-01"}
    accounts, parents = chart(["Assets:P:One", "Assets:P:Two"], closed=closed)
    got = by_name(balances(Rig(tmp_path, txns, accounts=accounts, parents=parents), as_of="2026-12-31"))
    assert got["Assets:P"]["in_closed"]["items"] == [
        closed_item("Assets:P:One", "2026-02-01", EUR="5.00"),
        closed_item("Assets:P:Two", "2026-02-01", EUR="-5.00"),
    ]


def test_an_account_closed_after_as_of_is_listed_with_its_later_close_date(tmp_path: Path) -> None:
    """Closed now (S0324 fix round 1): at 2026-10-10 OldSav was still open; its date, 2026-10-20, says so."""
    got = by_name(balances(household(tmp_path), as_of="2026-10-10"))
    assert got["Assets:Bank"]["in_closed"]["items"] == [closed_item("Assets:Bank:OldSav", "2026-10-20", EUR="12.40")]


def options(value_json: str | None, *more: Mapping[str, Any]) -> dict[str, list[Mapping[str, Any]]]:
    rows: list[Mapping[str, Any]] = [{"key": "title", "value_json": '"Books"'}, *more]
    if value_json is not None:
        rows.append({"key": "operating_currency", "value_json": value_json})
    return {"m_ledger_options": rows}


def test_the_operating_currencies_come_as_the_ledger_loaded_them(tmp_path: Path) -> None:
    """S.7, parity 2.10 (S0329): the tree shows operating currencies first, in the ledger's order."""
    data = balances(household(tmp_path, extra=options('["USD", "EUR"]')), as_of="2026-11-30")
    assert data["operating_currencies"] == ["USD", "EUR"]
    none = balances(household(tmp_path / "none", extra=options("[]")), as_of="2026-11-30")
    assert none["operating_currencies"] == []


def test_a_mirror_with_no_operating_currency_row_names_none(tmp_path: Path) -> None:
    """The build writes every option, set or defaulted; a mirror with no row (a synthetic one) names none: the order
    of the commodities is only the display's, never a figure."""
    assert balances(household(tmp_path), as_of="2026-11-30")["operating_currencies"] == []


@pytest.mark.parametrize("value_json", ['"USD"', "[1]", '{"USD": 1}', "not json", '[["USD"]]'])
def test_an_operating_currency_row_not_of_its_form_is_never_answered(tmp_path: Path, value_json: str) -> None:
    rig = household(tmp_path, extra=options(value_json))
    status, code, _ = refusal(rig.request("accounts.balances", as_of="2026-11-30"))
    assert (status, code) == (503, "MIRROR_UNAVAILABLE")


def test_two_operating_currency_rows_are_never_answered(tmp_path: Path) -> None:
    rig = household(tmp_path, extra=options('["USD"]', {"key": "operating_currency", "value_json": '["EUR"]'}))
    status, code, _ = refusal(rig.request("accounts.balances", as_of="2026-11-30"))
    assert (status, code) == (503, "MIRROR_UNAVAILABLE")
