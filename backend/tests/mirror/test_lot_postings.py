"""`Reader.lot_postings`: the booked postings held at cost on or before a day, in the load's order (S3000;
I-investments D1, B.3, [T5]). The mirror is the build's DDL with invented rows (INV-23)."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from app.domain.investments.lots import AtCost
from app.mirror.files import MirrorUnavailable
from app.mirror.reader import Reader
from tests.mirror.support import make_mirror

pytestmark = [pytest.mark.cap("CAP-INV-LOTS-WIDGET")]

# (posting_id, date, account, units, commodity, cost, cost currency, cost date, label): the load's order is posting_id,
# written here out of order so the read's ORDER BY is what puts them in it.
ROWS: tuple[tuple[object, ...], ...] = (
    (3, "2024-03-01", "Assets:Broker:VOO", "-4", "VOO", "380.00", "USD", "2024-02-01", None),
    (1, "2024-02-01", "Assets:Broker:VOO", "10", "VOO", "380.00", "USD", "2024-02-01", None),
    (2, "2024-02-01", "Assets:Broker:Cash", "-3800.00", "USD", None, None, None, None),
    (4, "2024-03-02", "Assets:Broker:VTI", "2.5", "VTI", "200", "USD", "2024-03-02", "lot-a"),
    (5, "2024-03-02", "Assets:Broker:Cash", "-500", "USD", None, None, None, None),
    (8, "2099-01-01", "Assets:Broker:VOO", "1", "VOO", "400.00", "USD", "2099-01-01", None),
    (7, "2024-03-02", "Assets:Broker:X", "3", "X", None, "USD", "2024-03-02", None),  # a cost with no number
)


def mirror(tmp_path: Path, rows: tuple[tuple[object, ...], ...] = ROWS) -> Reader:
    path = make_mirror(tmp_path / "m.db")
    con = sqlite3.connect(path)
    try:
        con.execute("DELETE FROM m_postings")
        con.executemany(
            "INSERT INTO m_postings (posting_id, transaction_date, account, amount, currency, cost_amount,"
            " cost_currency, cost_date, cost_label) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
        con.commit()
    finally:
        con.close()
    return Reader(str(path))


def test_only_postings_at_cost_on_or_before_the_day_in_the_loads_order(tmp_path: Path) -> None:
    got = mirror(tmp_path).lot_postings(date(2024, 3, 2))
    assert got == (
        AtCost("Assets:Broker:VOO", "VOO", "10", "380.00", "USD", date(2024, 2, 1), None),
        AtCost("Assets:Broker:VOO", "VOO", "-4", "380.00", "USD", date(2024, 2, 1), None),
        AtCost("Assets:Broker:VTI", "VTI", "2.5", "200", "USD", date(2024, 3, 2), "lot-a"),
        AtCost("Assets:Broker:X", "X", "3", None, "USD", date(2024, 3, 2), None),
    )


def test_the_day_itself_counts_and_the_day_before_does_not(tmp_path: Path) -> None:
    reader = mirror(tmp_path)
    on_the_day, day_before = reader.lot_postings(date(2024, 3, 1)), reader.lot_postings(date(2024, 2, 29))
    assert isinstance(on_the_day, tuple)
    assert isinstance(day_before, tuple)
    assert len(on_the_day) == 2
    assert len(day_before) == 1
    assert reader.lot_postings(date(2024, 1, 31)) == ()


def test_a_day_after_every_posting_reads_them_all(tmp_path: Path) -> None:
    got = mirror(tmp_path).lot_postings(date(2100, 1, 1))
    assert isinstance(got, tuple)
    assert [p.units for p in got] == ["10", "-4", "2.5", "3", "1"]


def test_one_commodity_or_one_account(tmp_path: Path) -> None:
    reader = mirror(tmp_path)
    vti = reader.lot_postings(date(2024, 12, 31), commodity="VTI")
    assert isinstance(vti, tuple)
    assert [p.commodity for p in vti] == ["VTI"]
    voo = reader.lot_postings(date(2024, 12, 31), account="Assets:Broker:VOO")
    assert isinstance(voo, tuple)
    assert [p.units for p in voo] == ["10", "-4"]
    assert reader.lot_postings(date(2024, 12, 31), account="Assets:Broker") == ()  # exact, never a subtree
    both = reader.lot_postings(date(2024, 12, 31), commodity="VOO", account="Assets:Broker:VTI")
    assert both == ()


@pytest.mark.parametrize("bad", ["1e3", "NaN", " 10", "1,000"])
def test_a_bad_amount_is_not_a_mirror(tmp_path: Path, bad: str) -> None:
    rows = ((1, "2024-02-01", "Assets:Broker:VOO", bad, "VOO", "380.00", "USD", "2024-02-01", None),)
    got = mirror(tmp_path, rows).lot_postings(date(2024, 3, 2))
    assert isinstance(got, MirrorUnavailable)
    assert got.reason == "not_a_mirror"


def test_a_bad_cost_or_date_is_not_a_mirror(tmp_path: Path) -> None:
    for n, row in enumerate(
        (
            (1, "2024-02-01", "Assets:Broker:VOO", "1", "VOO", "3.8e2", "USD", "2024-02-01", None),
            (1, "2024-02-01", "Assets:Broker:VOO", "1", "VOO", "380.00", "USD", "02/01/2024", None),
            (1, "2024-02-01", None, "1", "VOO", "380.00", "USD", "2024-02-01", None),
        )
    ):
        folder = tmp_path / str(n)
        folder.mkdir()
        got = mirror(folder, (row,)).lot_postings(date(2024, 3, 2))
        assert isinstance(got, MirrorUnavailable), row
