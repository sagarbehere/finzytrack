"""What the categorizer reads from the mirror (`app.categorizer.ledger`, `app.mirror.past`; S1514): the declared
accounts, and the past transactions that say one category plainly (the journal's N3): a payee, exactly two postings,
both written by the user, each with an amount, neither with a cost or a price. Any other with a payee is read as
unclear: it stops that payee being filled.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.categorizer.core.suggest import AccountFacts, ByHistory, Leg, Line, Offered, suggest
from app.categorizer.ledger import CategoryLedger, read_ledger
from app.categorizer.rules import NoCategoryRules
from app.domain.text import UntrustedText
from app.mirror.files import MirrorUnavailable
from app.mirror.reader import Reader
from tests.transactions.support import P, T, write_mirror

pytestmark = pytest.mark.cap("CAP-IMP-AUTOCAT")

BANK, FOOD = "Assets:Bank", "Expenses:Food"


def written(index: int, *, price: bool = False, cost: bool = False) -> tuple[object, ...]:
    return (index, "@" if price else None, "2" if price else None, "{}" if cost else None, None, 0)


def two(payee: str | None, other: str = FOOD, *, on: str = "2026-01-02") -> T:
    legs = (P(BANK, "-10.00", written=written(0)), P(other, "10.00", written=written(1)))
    return T(on, payee, "", legs)


def ledger_of(tmp: Path, *txns: T) -> CategoryLedger:
    tmp.mkdir(exist_ok=True)
    path = tmp / "m.db"
    accounts = [(BANK, "Assets", "2020-01-01", None), (FOOD, "Expenses", "2020-01-01", "2027-01-01")]
    write_mirror(path, list(txns), accounts=accounts)
    got = read_ledger(Reader(str(path)))
    assert isinstance(got, CategoryLedger)
    return got


def answers(ledger: CategoryLedger, payee: str) -> object:
    asked = Line(
        on=date(2026, 3, 4),
        payee=UntrustedText(payee),
        narration=UntrustedText(""),
        memo=None,
        others=(Leg(BANK, Decimal("-5.00"), "EUR", cost_or_price=False),),
        currency="EUR",
    )
    (got,) = suggest(
        [asked],
        rules=NoCategoryRules(),
        history=ledger.history,
        classifier=None,
        accounts=ledger.accounts,
        uncategorised=None,
    )
    return got


def test_a_two_sided_transaction_is_learned_and_the_accounts_are_read(tmp_path: Path) -> None:
    ledger = ledger_of(tmp_path, two("Bistro"), two("Bistro", on="2026-01-09"), two(None))
    assert answers(ledger, "bistro") == ByHistory(FOOD, 2, date(2026, 1, 9))
    assert ledger.accounts == {
        BANK: AccountFacts("Assets", date(2020, 1, 1), None, None),
        FOOD: AccountFacts("Expenses", date(2020, 1, 1), date(2027, 1, 1), None),
    }


@pytest.mark.parametrize(
    "legs",
    [
        (P(BANK, "-10.00", written=written(0)),),
        (
            P(BANK, "-10.00", written=written(0)),
            P(FOOD, "6.00", written=written(1)),
            P("Expenses:Fun", "4.00", written=written(2)),
        ),
        (P(BANK, "-10.00"), P(FOOD, "10.00")),  # made by a plugin, or its written place was lost
        (P(BANK, "-10.00", written=written(0)), P(FOOD, "10.00")),
        (P(BANK, "-10.00", written=written(0)), P(FOOD, None, written=written(1))),
        (P(BANK, "-10.00", written=written(0)), P(FOOD, "10.00", written=written(1, cost=True))),
        (P(BANK, "-10.00", written=written(0)), P(FOOD, "10.00", cost=("1", "EUR"), written=written(1))),
        (P(BANK, "-10.00", written=written(0)), P(FOOD, "10.00", written=written(1, price=True))),
        (P(BANK, "-10.00", written=written(0)), P(FOOD, "10.00", price=("1", "EUR"), written=written(1))),
        (P(BANK, "-10.00", written=written(0)), P(FOOD, "10.00", kind=None, written=written(1))),
    ],
    ids=[
        "one",
        "split",
        "unwritten",
        "half-written",
        "no-units",
        "cost-written",
        "cost-booked",
        "price-written",
        "price-booked",
        "no-kind",
    ],
)
def test_N3_any_other_shape_teaches_nothing(tmp_path: Path, legs: tuple[P, ...]) -> None:
    ledger = ledger_of(tmp_path, T("2026-01-02", "Bistro", "", legs), two("Other"))
    assert answers(ledger, "Bistro") is None
    assert answers(ledger, "Other") == ByHistory(FOOD, 1, date(2026, 1, 2))  # its neighbour is still read
    # a payee also seen plainly: the shape stops "one account every time"
    once = ByHistory(FOOD, 1, date(2026, 1, 9))
    seen_plainly = ledger_of(tmp_path / "both", T("2026-01-02", "Bistro", "", legs), two("Bistro", on="2026-01-09"))
    assert answers(seen_plainly, "Bistro") == Offered((once,), total=1)


def test_two_transactions_with_one_id_stay_two(tmp_path: Path) -> None:
    """The mirror's ordinal tells transactions apart, never the id (S0234): merged, these would be a split of four."""
    twins = [T(t.date, t.payee, "", t.postings, id="same") for t in (two("Bistro"), two("Bistro"))]
    assert answers(ledger_of(tmp_path, *twins), "Bistro") == ByHistory(FOOD, 2, date(2026, 1, 2))


def test_the_currencies_an_open_names_are_read(tmp_path: Path) -> None:
    path = tmp_path / "m.db"
    row = {"name": FOOD, "account_kind": "Expenses", "open_date": "2020-01-01", "currencies_json": '["USD"]'}
    write_mirror(path, [], extra={"m_accounts": [row]})
    got = read_ledger(Reader(str(path)))
    assert isinstance(got, CategoryLedger)
    assert got.accounts[FOOD].currencies == frozenset({"USD"})


def test_a_mirror_that_cannot_be_read_is_said_never_an_empty_answer(tmp_path: Path) -> None:
    assert isinstance(read_ledger(Reader(str(tmp_path / "none.db"))), MirrorUnavailable)
    path = tmp_path / "m.db"
    write_mirror(path, [], accounts=[(FOOD, "Nonsense", "2020-01-01", None)])
    assert isinstance(read_ledger(Reader(str(path))), MirrorUnavailable)


def test_an_account_with_no_kind_is_left_out_and_the_rest_read(tmp_path: Path) -> None:
    path = tmp_path / "m.db"
    write_mirror(path, [], accounts=[("Odd:Name", None, "2020-01-01", None), (FOOD, "Expenses", "2020-01-01", None)])
    got = read_ledger(Reader(str(path)))
    assert isinstance(got, CategoryLedger)
    assert set(got.accounts) == {FOOD}


def test_an_amount_the_mirror_never_writes_is_said(tmp_path: Path) -> None:
    path = tmp_path / "m.db"
    write_mirror(path, [two("Bistro")])
    con = sqlite3.connect(path)
    con.execute("UPDATE m_postings SET amount = 'NaN'")
    con.commit()
    con.close()
    assert isinstance(read_ledger(Reader(str(path))), MirrorUnavailable)
