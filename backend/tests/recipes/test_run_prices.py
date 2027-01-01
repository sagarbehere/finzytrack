"""`price_asof` in a dashboard's run and in `query.sql`, through the product's own operations (S2527, BC11): each
answers as of the workspace's civil today (INV-07), and a mistake in a call is the card's own error (S2524)."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tests.api.support import body
from tests.recipes.run_support import Rig, board, card, make, sql

pytestmark = [
    pytest.mark.op("dashboards.run"),
    pytest.mark.op("query.sql"),
    pytest.mark.cap("CAP-DASH-SQL-HELPERS"),
    pytest.mark.inv("INV-07"),
]


def build(path: Path) -> None:
    make(path)
    con = sqlite3.connect(path)
    con.executemany(
        "INSERT INTO m_prices (id, date, base_currency, quote_number, quote_currency) VALUES (?, ?, 'VTI', ?, 'USD')",
        [(1, "2026-12-01", "100.50"), (2, "2026-12-29", "101"), (3, "2026-12-30", "999")],
    )
    con.commit()
    con.close()


ASKED = "SELECT price_asof('VTI', 'USD', '2027-12-31') AS p"


@pytest.mark.parametrize(("day", "want"), [(28, 100.5), (29, 101.0), (30, 999.0)])
def test_a_run_and_a_query_answer_as_of_the_workspaces_today(tmp_path: Path, day: int, want: float) -> None:
    rig = Rig(tmp_path, now=datetime(2026, 12, day, 12, 0, tzinfo=UTC), build=build)
    got = rig.card(sql("a", ASKED))
    assert got["issues"] == []
    assert [[float(cell) for cell in row] for row in got["frame"]["rows"]] == [[want]]
    asked = rig.post("query.sql", {"sql": ASKED})
    assert asked.status_code == 200, asked.text
    assert body(asked)["data"]["rows"] == [[want]]


def test_a_date_that_is_none_is_that_cards_error_alone(tmp_path: Path) -> None:
    rig = Rig(tmp_path, build=build)
    doc = board(
        card("bad", sql("a", "SELECT price_asof('VTI', 'USD', '31/12/2026') AS p")), card("good", sql("b", ASKED))
    )
    bad, good = rig.run(doc)["widgets"]
    says: list[dict[str, Any]] = bad["issues"]
    assert [one["code"] for one in says] == ["SQL_ERROR"]
    assert "price_asof takes a date as YYYY-MM-DD" in says[0]["args"]["reason"]
    assert good["issues"] == []
