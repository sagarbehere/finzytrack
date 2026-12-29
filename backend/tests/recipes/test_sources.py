"""What the ledger offers a parameter, read from a mirror (B-boards B.8 items 15 and 19 (a); B-core B.7 "Params";
S2512's Brief items 12 and 13; S2513, BC6a part 2 and BC6d)."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import pytest

from app.mirror.listing import Choices
from app.mirror.reader import Reader
from app.recipes.core.params import SOURCES, option_list
from tests.mirror.support import DDL, META

pytestmark = [pytest.mark.cap("CAP-GEN-OPTIONS-FROM"), pytest.mark.cap("CAP-GEN-OPTIONS")]

TODAY = date(2026, 12, 29)
type Posting = tuple[int, str, str, str]


def mirror(
    path: Path,
    postings: Sequence[Posting] = (),
    accounts: Sequence[tuple[str, str]] = (),
    parents: Sequence[tuple[str, str]] = (),
    operating: str | None = "[]",
    commodities: Sequence[tuple[str, int]] = (),
) -> Choices:
    """The choices of a mirror with these rows: a posting is (year, account, kind, currency); every `open` is 2019's."""
    con = sqlite3.connect(path)
    con.executescript(DDL.read_text(encoding="utf-8"))
    con.executemany("INSERT INTO m_postings (year, account, account_kind, currency) VALUES (?, ?, ?, ?)", postings)
    con.executemany("INSERT INTO m_accounts (name, account_kind, open_date) VALUES (?, ?, '2019-01-01')", accounts)
    con.executemany("INSERT INTO m_account_parents (name, account_kind) VALUES (?, ?)", parents)
    con.executemany("INSERT INTO m_commodities (code, is_currency) VALUES (?, ?)", commodities)
    if operating is not None:
        con.execute("INSERT INTO m_ledger_options VALUES ('operating_currency', ?)", (operating,))
    con.executemany("INSERT INTO m_meta (key, value) VALUES (?, ?)", META)
    con.commit()
    con.close()
    got = Reader(str(path)).choices()
    assert isinstance(got, Choices), got
    return got


def offered(choices: Choices, source: str) -> list[object]:
    return [o.value for o in option_list(source, choices, TODAY)]


def food(year: int, currency: str = "USD") -> Posting:
    return (year, "Expenses:Food", "Expenses", currency)


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "m.db"


def test_the_years_run_from_the_first_transaction_never_an_open(path: Path) -> None:
    got = mirror(path, [food(2023), food(2027)], [("Expenses:Food", "Expenses")])
    assert offered(got, "years") == [2027, 2026, 2025, 2024, 2023]


def test_this_year_is_offered_when_the_last_entry_is_last_years(path: Path) -> None:
    assert offered(mirror(path, [food(2025)]), "years") == [2026, 2025]


def test_a_ledger_with_no_transaction_offers_this_year(path: Path) -> None:
    assert offered(mirror(path), "years") == [2026]


def test_the_currencies_of_income_and_expenses_the_operating_ones_first(path: Path) -> None:
    rows = [
        food(2026, "INR"),
        (2026, "Einkommen:Lohn", "Income", "EUR"),
        food(2026, "AED"),
        (2026, "Assets:Broker", "Assets", "VTI"),
        food(2026, "MILES"),  # not declared a currency: still offered (W7)
    ]
    got = mirror(path, rows, operating='["USD", "INR"]', commodities=[("MILES", 0)])
    # USD, the main currency, is offered with nothing posted in it (S2515)
    assert offered(got, "currencies") == ["USD", "INR", "AED", "EUR", "MILES"]
    assert got.operating == ("USD", "INR")


def test_only_the_main_currency_is_offered_with_nothing_posted_in_it(path: Path) -> None:
    """S2515. Must not pass: a second operating currency with no income or expenses; the main one twice."""
    got = mirror(path, [food(2026, "INR"), food(2026, "AED")], operating='["INR", "USD", "INR"]')
    assert offered(got, "currencies") == ["INR", "AED"]


def test_an_empty_operating_currency_states_none(path: Path) -> None:
    """S2515 V1: `option "operating_currency" ""` loads. Must not pass: a blank currency offered, or the main one."""
    got = mirror(path, [food(2026, "INR")], operating='["", "INR"]')
    assert got.operating == ("INR",)
    assert offered(mirror(path.with_name("b.db"), [food(2026, "INR")], operating='[""]'), "currencies") == ["INR"]


def test_accounts_by_kind_never_by_name(path: Path) -> None:
    names = [("Expenses:Food", "Income"), ("Ausgaben:Miete", "Expenses"), ("Assets:Bank", "Assets")]
    got = mirror(path, accounts=names)
    assert offered(got, "incomeAccounts") == ["Expenses:Food"]
    assert offered(got, "expenseAccounts") == ["Ausgaben:Miete"]
    assert offered(got, "accounts") == ["Assets:Bank", "Ausgaben:Miete", "Expenses:Food"]


def test_commodities_and_holdings(path: Path) -> None:
    got = mirror(path, commodities=[("VTI", 0), ("USD", 1), ("AAPL", 0)])
    assert offered(got, "commodities") == ["AAPL", "USD", "VTI"]
    assert offered(got, "holdings") == ["AAPL", "VTI"]


def test_each_kinds_roots_are_the_ledgers_own_names(path: Path) -> None:
    """Must not pass: `Income` on a ledger whose option says `name_income "Revenue"`."""
    got = mirror(
        path,
        accounts=[("Revenue:Salary", "Income"), ("Assets:Bank", "Assets")],
        parents=[("Revenue", "Income"), ("Assets", "Assets")],
    )
    assert got.roots == {
        "Assets": ("Assets",),
        "Liabilities": (),
        "Equity": (),
        "Income": ("Revenue",),
        "Expenses": (),
    }


def test_every_source_is_read_on_an_empty_ledger(path: Path) -> None:
    got = mirror(path, operating=None)
    assert {name: offered(got, name) for name in SOURCES if name != "years"} == {
        name: [] for name in SOURCES if name != "years"
    }
