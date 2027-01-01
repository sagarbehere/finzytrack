"""The mirror the real engine builds keeps Beancount's entry order of prices in `m_prices.id` (S2527, BC11; INV-02):
the whole table, by `id`, is each ledger's `price` entries as Beancount's own loader lists them
(`corpora/vectors/prices/prices.json`), one row for one entry. So "the last of a day" read by `id` is Beancount's, also
where the lines stand in several files, out of date order, or are a plugin's. And `price_asof` read through a run's
process on that mirror gives the domain's answer for every question of the corpus."""

from __future__ import annotations

import json
import shutil
import sqlite3
import time
from contextlib import closing
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.domain.prices import PriceIndex, WrittenPrice
from app.mirror.apart import SqlChildren
from app.mirror.query import QueryRows
from app.mirror.run_apart import RunSql
from app.workspaces.containers import PinnedRead
from tests.mirror.apart_support import ask
from tests.ops.operations_real_engine_support import LINEAGE
from tests.transactions.totals_oracle_support import running

pytestmark = [
    pytest.mark.needs_process_control,  # the real engine, through an EngineClient the container holds
    pytest.mark.inv("INV-02"),
    pytest.mark.cap("CAP-DASH-SQL-HELPERS"),
]

CORPUS = Path(__file__).resolve().parents[3] / "corpora" / "vectors" / "prices"
LEDGERS: dict[str, Any] = json.loads((CORPUS / "prices.json").read_text(encoding="utf-8"))["ledgers"]
TODAY = date(2099, 12, 31)


@pytest.mark.parametrize("ledger", LEDGERS)
def test_the_ids_are_beancounts_entry_order_and_every_question_is_answered(ledger: str, tmp_path: Path) -> None:
    folder = tmp_path / "Books"
    shutil.copytree(CORPUS / ledger, folder)
    (folder / ".finzytrack").mkdir()
    (folder / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}'
    )
    want = LEDGERS[ledger]["prices"]
    index = PriceIndex([WrittenPrice(date.fromisoformat(d), b, Decimal(n), q) for d, b, n, q in want], TODAY)
    asked = [[base, quote, day] for base, quote, day, _, _ in LEDGERS[ledger]["answers"]]
    with running(folder, tmp_path) as user:
        key = user.current_workspace().key
        assert key is not None
        workspace = user.workspace(key)
        assert workspace is not None
        read = workspace.pinned()
        assert isinstance(read, PinnedRead)
        with closing(sqlite3.connect(f"{Path(read.runner.path).as_uri()}?mode=ro", uri=True)) as con:
            rows = con.execute("SELECT id, date, base_currency, quote_number, quote_currency FROM m_prices ORDER BY id")
            assert [list(row) for row in rows] == [[n, *row] for n, row in enumerate(want, start=1)]
        with RunSql(read.runner.path, TODAY, SqlChildren(), time.monotonic) as run:
            got = ask(
                run,
                "SELECT price_asof(json_extract(value, '$[0]'), json_extract(value, '$[1]'), json_extract(value,"
                " '$[2]')) AS p FROM json_each(:asked) ORDER BY key",
                params={"asked": json.dumps(asked)},
            )
    assert isinstance(got, QueryRows)
    answers = [index.price_on(base, quote, date.fromisoformat(day)) for base, quote, day in asked]
    assert [p for (p,) in got.rows] == [None if a is None else float(a.number) for a in answers]
    assert sum(a is not None for a in answers) > 10
