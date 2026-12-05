"""The mirror's `m_account_parents` (S0243, BL-0421; shared-layer §5 `accounts.list`): each parent of a declared
account that has no `open` of its own, once, with the canonical kind (ADR-0024); an internal base table with no
public or compatibility view (`design/specs/mirror/README.md` "Three layers"). Synthetic ledgers only (INV-23)."""

from __future__ import annotations

from pathlib import Path

import pytest

from .support import build_text, rows

pytestmark = pytest.mark.inv("INV-05")

LEDGER = """\
2020-01-01 open Expenses:Food:Bakery
2020-01-01 open Expenses:Food:Groceries
2020-01-01 open Assets:Bank:Checking
2020-01-01 open Assets:Bank
2020-01-01 open Liabilities:Card
2020-01-01 open Income:Salary
2021-01-01 close Expenses:Food:Bakery
2021-01-01 * "bread"
  Expenses:Food:Bakery  2.00 USD
  Assets:Bank:Checking
2021-01-02 * "a posting to an account nobody opened"
  Expenses:Travel:Train  5.00 USD
  Assets:Bank:Checking
"""


def test_every_root_and_intermediate_parent_once_and_none_that_is_declared(tmp_path: Path) -> None:
    con = build_text(tmp_path, LEDGER)
    found = rows(con, "SELECT name, account_kind FROM m_account_parents ORDER BY name")
    assert found == [
        ("Assets", "Assets"),
        ("Expenses", "Expenses"),
        ("Expenses:Food", "Expenses"),
        ("Income", "Income"),
        ("Liabilities", "Liabilities"),
    ]
    # `Assets:Bank` is opened, so it is a declared account, never a parent row; `Expenses:Travel` is above an account
    # used only in a posting (Beancount's error), which is not declared, so it is no parent of a declared account.


def test_the_kind_follows_custom_root_names(tmp_path: Path) -> None:
    text = 'option "name_assets" "Vermoegen"\noption "name_expenses" "Ausgaben"\n'
    text += "2020-01-01 open Vermoegen:Depot:Konto\n2020-01-01 open Ausgaben:Café:Bäckerei\n"
    con = build_text(tmp_path, text)
    assert rows(con, "SELECT name, account_kind FROM m_account_parents ORDER BY name") == [
        ("Ausgaben", "Expenses"),
        ("Ausgaben:Café", "Expenses"),
        ("Vermoegen", "Assets"),
        ("Vermoegen:Depot", "Assets"),
    ]


def test_an_account_opened_twice_gives_its_parents_once(tmp_path: Path) -> None:
    con = build_text(
        tmp_path, "2020-01-01 open Assets:Bank:A\n2020-02-01 open Assets:Bank:A\n2020-01-01 open Assets:Bank:B\n"
    )
    assert rows(con, "SELECT name FROM m_account_parents ORDER BY name") == [("Assets",), ("Assets:Bank",)]


def test_the_table_has_no_public_or_compatibility_view(tmp_path: Path) -> None:
    con = build_text(tmp_path, LEDGER)
    named = {n for (n,) in rows(con, "SELECT name FROM sqlite_master WHERE name LIKE '%account_parents%'")}
    assert named == {"m_account_parents"}
