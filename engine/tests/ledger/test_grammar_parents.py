"""`grammar.account_parents`: the names above an account, as Beancount's own `account.parents` gives them (S0243,
BL-0421; EP-23: the account grammar's one home; ADR-0024: Beancount is the oracle)."""

from __future__ import annotations

import pytest
from beancount.core import account as beancount_account

from ledger_engine.ledger import grammar

pytestmark = pytest.mark.inv("INV-02")

NAMES = [
    "Assets:Bank",
    "Expenses:Food:Groceries",
    "Expenses:Food:Bakery:Rye:Dark",
    "Vermoegen:Depot:Konto",  # a custom root name
    "Ausgaben:Café:Bäckerei",  # non-ASCII components
    "Assets:2024:Q1",  # a component that starts with a digit
]


@pytest.mark.parametrize("name", NAMES)
def test_the_parents_are_beancounts_from_the_nearest_to_the_root(name: str) -> None:
    assert list(grammar.account_parents(name)) == list(beancount_account.parents(name))[1:]


def test_a_two_component_name_has_only_its_root_and_a_root_has_none() -> None:
    assert grammar.account_parents("Expenses:Food") == ("Expenses",)
    assert grammar.account_parents("Expenses") == ()
