"""How an institution's accounts are kept (S3003; I-investments D3, B.2's `investments.layouts` table; [RR-T9],
[R10-T5], [R11-T14], [R11-T15]; INV-15; `app.domain.investments.layouts`).

Spec: the table's rows tried in order, the first that matches decides; "has held" is a posting on any date; a
cash-only account by its `open`'s list, else by what it held; deposits and I Bonds left out; rows 1-3 read accounts
with a `folio`, rows 4-8 those without. Must-not-pass, one per row: a listed change moving a class
from one layout to another. The facts are stated ones only: where the ledger does not say (an exchange of one security
for another in one transaction, folios on some accounts), `unclear`.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from datetime import date
from decimal import Decimal

import pytest

from app.domain.investments.holdings import AccountFacts
from app.domain.investments.layouts import (
    Kind,
    Layout,
    classify,
    holding_cash,
    kept_accounts,
    kind_of,
    over_kind,
)

pytestmark = [pytest.mark.cap("CAP-INV-BRING-IN"), pytest.mark.inv("INV-15")]

DAY = date(2026, 12, 12)
MARKS = {"USD": True, **dict.fromkeys(("VOO", "VTI", "BND", "FUNDA", "FUNDB", "SPAXX", "IBOND-2024-03"), False)}
P = "Assets:US:Harbor"


def acct(
    name: str,
    *held: str,
    currencies: tuple[str, ...] | None = None,
    opened: date = date(2020, 1, 1),
    institution: str | None = "Harbor",
    **facts: str,
) -> AccountFacts:
    meta = {k if k == "account_number" else k.replace("_", "-"): v for k, v in facts.items()}
    if institution is not None:
        meta["institution"] = institution
    return AccountFacts(name, opened, currencies, tuple(meta.items()), held)


def parents(accounts: Iterable[AccountFacts]) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for a in accounts:
        parts = a.name.split(":")
        for i in range(len(parts), 0, -1):
            out[":".join(parts[:i])] = ":".join(parts[: i - 1]) or None
    return out


def read(
    accounts: list[AccountFacts],
    cash: Collection[str] = (),
    exchanges: Collection[tuple[str, str, str]] = (),
    institution: str = "Harbor",
) -> tuple[Layout, str]:
    kept = kept_accounts(accounts, DAY, MARKS, ("USD",), parents(accounts), {"IBOND-2024-03"})
    got = classify(kept.get(institution, ()), cash, exchanges)
    return got.layout, got.why


def folio(n: str, *held: str, number: str | None = None, currencies: tuple[str, ...] | None = None) -> AccountFacts:
    return acct(f"Assets:IN:MF:{n}", *held, folio=number or n, currencies=currencies)


ONE = acct(f"{P}:Brokerage", "VOO", "USD")
MANY = acct(f"{P}:Brokerage", "VOO", "VTI", "USD")
CASH = acct(f"{P}:Cash", "USD")
VOO, VTI, BND = acct(f"{P}:VOO", "VOO"), acct(f"{P}:VTI", "VTI"), acct(f"{P}:BND", "BND")

ROWS: dict[str, tuple[list[AccountFacts], tuple[str, ...], Layout, str]] = {
    "1 a list of folios": ([folio("L", "FUNDA", number="11 22")], (), "institution", "folios_in_one_account"),
    "1 before any purchase": ([folio("L", number="11 22")], (), "institution", "folios_in_one_account"),
    "2 one folio on two accounts": (
        [folio("A", "FUNDA", number="11"), folio("B", "FUNDB", number="11")],
        (),
        "holding",
        "folio_on_several_accounts",
    ),
    "3 an account per folio": (
        [folio("11", "FUNDA", "FUNDB"), folio("22", "FUNDA")],
        (),
        "account",
        "account_per_folio",
    ),
    "4 several beside singles": (
        [MANY, VOO, BND],
        (),
        "mixed",
        "several_and_single",
    ),
    "5 securities and a cash account": ([MANY, CASH], (), "account_and_cash", "securities_beside_cash"),
    "6 several in one account": ([MANY], (), "account", "several_securities"),
    "6 one single beside it": ([MANY, BND], (), "account", "several_securities"),
    "6 a demat account": (
        [acct("Assets:IN:Demat", "VOO", "VTI", demat_account="1")],
        (),
        "account",
        "several_securities",
    ),
    "7 one each under one parent": ([VOO, VTI, CASH], (), "holding", "one_security_each"),
    "8 one security and cash": ([ONE], (ONE.name,), "account", "one_security_with_cash"),
    "9 one security, no cash": ([ONE], (), "unclear", "not_enough"),
    "9 one security, cash elsewhere": ([VOO, CASH], (CASH.name,), "unclear", "not_enough"),
    "9 one fund, one folio": ([folio("11", "FUNDA")], (), "unclear", "not_enough"),
    "9 two funds, one folio": ([folio("11", "FUNDA", "FUNDB")], (), "unclear", "not_enough"),
    "9 two singles apart, one with cash": (
        [acct("Assets:Stocks:VOO", "VOO", "USD"), acct("Assets:Bonds:BND", "BND")],
        ("Assets:Stocks:VOO",),
        "unclear",
        "not_enough",
    ),
    "9 one fund in each of two folios": (
        [folio("11", "FUNDA"), folio("22", "FUNDB")],
        (),
        "unclear",
        "not_enough",
    ),
    "9 one each, no common parent": (
        [acct("Assets:Stocks:VOO", "VOO"), acct("Assets:Bonds:BND", "BND")],
        (),
        "unclear",
        "not_enough",
    ),
}


@pytest.mark.parametrize("row", ROWS)
def test_each_row_of_the_table(row: str) -> None:
    accounts, cash, layout, why = ROWS[row]
    assert read(accounts, cash) == (layout, why)
    assert read(accounts[::-1], cash) == (layout, why)  # never the order the accounts come in


# must-not-pass, one per row ([R10-T5], [R11-T14]): the change leaves the layout, or moves it to or from `unclear`
CHANGES: dict[str, tuple[list[AccountFacts], tuple[str, ...], list[AccountFacts], tuple[str, ...], set[Layout]]] = {
    "8 to 6, a second security": ([ONE], (ONE.name,), [MANY], (ONE.name,), {"account"}),
    "8, its cash spent": ([ONE], (ONE.name,), [ONE], (), {"account", "unclear"}),
    "7, a dividend posted into a holding's account": (
        [VOO, VTI],
        (),
        [acct(VOO.name, "VOO", "USD"), VTI],
        (VOO.name,),
        {"holding"},
    ),
    "9 to 1, a folio added": (
        [folio("11", "FUNDA")],
        (),
        [folio("11", "FUNDA", number="11 22")],
        (),
        {"unclear", "institution"},
    ),
    "1, two folios and two funds": (
        [folio("L", "FUNDA", number="11 22")],
        (),
        [folio("L", "FUNDA", "FUNDB", number="11 22")],
        (),
        {"institution"},
    ),
    "2, a fund's account that takes a second fund": (
        [folio("A", "FUNDA", number="11"), folio("B", "FUNDB", number="11")],
        (),
        [folio("A", "FUNDA", "FUNDB", number="11"), folio("B", "FUNDB", number="11")],
        (),
        {"holding"},
    ),
    "3, a third folio": (
        [folio("11", "FUNDA", "FUNDB"), folio("22", "FUNDA")],
        (),
        [folio("11", "FUNDA", "FUNDB"), folio("22", "FUNDA"), folio("33", "FUNDA")],
        (),
        {"account"},
    ),
    "5, the empty cash account's first cash": (
        [MANY, acct(CASH.name, currencies=("USD",))],
        (),
        [MANY, CASH],
        (CASH.name,),
        {"account_and_cash"},
    ),
    "5, the cash account's sweep fund": (
        [MANY, acct(CASH.name, "USD", cash_position="SPAXX")],
        (CASH.name,),
        [MANY, acct(CASH.name, "USD", "SPAXX", cash_position="SPAXX")],
        (CASH.name,),
        {"account_and_cash"},
    ),
    "4, one single sold": ([MANY, VOO, BND], (), [MANY, VOO, BND, VTI], (), {"mixed"}),
}


@pytest.mark.parametrize("change", CHANGES)
def test_a_listed_change_never_moves_one_layout_to_another(change: str) -> None:
    before, cash, after, cash_after, layouts = CHANGES[change]
    assert {read(before, cash)[0], read(after, cash_after)[0]} == layouts


def test_one_folio_in_two_accounts_wins_over_an_account_per_folio() -> None:
    # rows 2 and 3 both match: the first decides
    both = [folio("A", "FUNDA", "FUNDB", number="11"), folio("B", "FUNDA", number="11"), folio("C", number="22")]
    assert read(both)[0] == "holding"


def test_cash_only_is_the_opens_list_or_what_it_has_held() -> None:
    # stated limit ([R11-T14]): opened with no list and never used, it says nothing
    assert read([MANY, acct(f"{P}:Cash")])[0] == "account"
    # its `open` allows a security: not cash-only before the first purchase
    assert read([MANY, acct(f"{P}:New", currencies=("USD", "BND"))])[0] == "account"
    # a cash account elsewhere in the tree is not beside it (row 5: under one parent)
    assert read([MANY, acct("Assets:Cash:Harbor", "USD")])[0] == "account"
    # a bank's own account is not the broker's cash (§1, one rule with `investments.holdings`)
    assert read([MANY, acct(f"{P}:Checking", "USD", account_type="checking")])[0] == "account"
    assert read([MANY, acct(f"{P}:Bank", "USD", account_number="1")])[0] == "account"
    # nor is a sweep fund's account with a bank id, whatever its `cash-position` says
    assert read([MANY, acct(f"{P}:Bank", "USD", "SPAXX", cash_position="SPAXX", account_number="1")])[0] == "account"


def test_a_sweep_fund_is_cash_only_where_the_account_says_so() -> None:
    held = ("USD", "SPAXX")
    # no `cash-position`: SPAXX is a security like any other, never cash for being a money-market fund
    assert read([VOO, acct(f"{P}:Cash", *held)]) == ("holding", "one_security_each")
    assert read([VOO, acct(f"{P}:Cash", *held, cash_position="SPAXX")]) == ("unclear", "not_enough")
    # named on a one-account broker, that fund is its cash and the account has held one security
    assert read([acct(P, "VOO", "SPAXX", cash_position="SPAXX")]) == ("unclear", "not_enough")


def test_deposits_and_i_bonds_are_left_out() -> None:
    cd = acct(f"{P}:CD", "USD", account_type="cd")
    assert read([cd]) == ("none", "no_accounts")
    assert read([VOO, acct(f"{P}:CD-VTI", "VTI", account_type="cd")]) == ("unclear", "not_enough")
    issue = acct("Assets:US:Harbor:IBond", "IBOND-2024-03")
    assert read([issue]) == ("none", "no_accounts")
    assert read([VOO, issue]) == ("unclear", "not_enough")


def test_an_institution_is_only_the_stated_fact() -> None:
    # a parent's fact is inherited; an account with none is in no institution, whatever its name says
    parent = acct(P)
    under = [acct(f"{P}:VOO", "VOO", institution=None), acct(f"{P}:VTI", "VTI", institution=None)]
    assert read([parent, *under]) == ("holding", "one_security_each")
    assert kept_accounts(under, DAY, MARKS, ("USD",), parents(under), ()) == {}
    # two institutions under one parent are two
    two = [acct(f"{P}:VOO", "VOO"), acct(f"{P}:VTI", "VTI", institution="Teak")]
    assert read(two)[0] == read(two, institution="Teak")[0] == "unclear"


def test_an_account_opened_after_the_day_does_not_count() -> None:
    later = acct(f"{P}:VTI", "VTI", opened=date(2026, 12, 13))
    assert read([VOO, later])[0] == "unclear"
    assert read([VOO, acct(f"{P}:VTI", "VTI", opened=DAY)])[0] == "holding"
    # nor its folio, a fact written on an `open` of a later day
    second = acct("Assets:IN:MF:B", "FUNDB", folio="11", opened=date(2026, 12, 13))
    assert read([folio("A", "FUNDA", number="11"), second])[0] == "unclear"


def test_one_transaction_that_exchanges_two_securities_is_not_read_as_a_merger() -> None:
    """A merger, a switch between two funds, and a sale and a purchase written together have one shape, and no fact
    says which: the account may have kept one holding or two, so nothing is claimed either way."""
    merged = acct(VOO.name, "VOO", "BND")
    swap = [(VOO.name, "VOO", "BND")]
    assert read([merged, VTI], exchanges=swap) == ("unclear", "exchanged")  # never `account` nor `holding`
    third = acct(f"{P}:FUNDA", "FUNDA")
    assert read([merged, VTI, third], exchanges=swap) == ("unclear", "exchanged")  # never `mixed`
    assert read([merged], (VOO.name,), swap) == ("unclear", "exchanged")
    # two holdings without that transaction: it has held several, a stated fact
    assert read([merged, VTI]) == ("account", "several_securities")
    # a third security no exchange explains: it has held several, however the exchange is read
    assert read([acct(VOO.name, "VOO", "BND", "FUNDA")], exchanges=swap) == ("account", "several_securities")
    # a chain of exchanges may be one holding all along
    chain = [*swap, (VOO.name, "BND", "FUNDA")]
    assert read([acct(VOO.name, "VOO", "BND", "FUNDA")], exchanges=chain) == ("unclear", "exchanged")
    # a sweep fund named as cash is no holding exchanged
    sweep = acct(P, "VOO", "VTI", "SPAXX", cash_position="SPAXX")
    assert read([sweep], exchanges=[(P, "SPAXX", "VOO"), (P, "SPAXX", "VTI")]) == ("account", "several_securities")


def test_a_switch_in_a_folio_is_not_two_funds() -> None:
    a, b = folio("11", "FUNDA", "FUNDB"), folio("22", "FUNDA")
    swap = [(a.name, "FUNDA", "FUNDB")]
    assert read([a, b], exchanges=swap) == ("unclear", "exchanged")
    # rows 1 and 2 read the folios alone
    assert read([a, folio("B", "FUNDA", number="11")], exchanges=swap)[0] == "holding"
    # another folio's account that held two funds for certain still decides
    assert read([a, folio("22", "FUNDA", "FUNDB")], exchanges=swap) == ("account", "account_per_folio")


def test_folios_on_some_accounts_only_say_neither_kind() -> None:
    some = [MANY, folio("11", "FUNDA")]
    kept = kept_accounts(some, DAY, MARKS, ("USD",), parents(some), ())["Harbor"]
    assert kind_of(kept) is None
    assert read(some) == ("unclear", "folio_on_some")
    # a cash account with no folio does not make a fund house a broker
    fund_house = [folio("11", "FUNDA"), acct("Assets:IN:MF:Cash", "USD")]
    kinds: list[tuple[list[AccountFacts], Kind | None]] = [([MANY, CASH], "broker"), (fund_house, "fund_house")]
    for accounts, kind in kinds:
        assert kind_of(kept_accounts(accounts, DAY, MARKS, ("USD",), parents(accounts), ())["Harbor"]) == kind


@pytest.mark.parametrize(
    ("layouts", "want"),
    [
        ([], ("none", "none_counted")),
        (["unclear", "unclear"], ("none", "none_counted")),
        (["account", "unclear", "account"], ("account", "all_one_way")),
        (["account", "holding"], ("mixed", "several_ways")),
        (["account", "account_and_cash"], ("mixed", "several_ways")),
        (["mixed", "account"], ("mixed", "several_ways")),
        (["mixed"], ("mixed", "several_ways")),
    ],
)
def test_across_a_kind(layouts: list[Layout], want: tuple[str, str]) -> None:
    got = over_kind(layouts)
    assert (got.layout, got.why) == want


def test_holding_cash_is_money_or_the_named_sweep_fund_other_than_zero() -> None:
    accounts = [ONE, acct(f"{P}:B", "VTI", "SPAXX", cash_position="SPAXX"), VOO]
    kept = kept_accounts(accounts, DAY, MARKS, ("USD",), parents(accounts), ())["Harbor"]
    b = f"{P}:B"
    units = {(ONE.name, "USD"): Decimal("-0.01"), (b, "SPAXX"): Decimal(5), (VOO.name, "VOO"): Decimal(3)}
    assert holding_cash(kept, units, MARKS, ("USD",)) == {ONE.name, b}
    assert holding_cash(kept, {(ONE.name, "USD"): Decimal("0.00")}, MARKS, ("USD",)) == frozenset()
