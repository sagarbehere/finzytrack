"""Lots at a date against Beancount's own inventory (S3000; I-investments D1, B.3; carried [T5], High; INV-02).

[T5]'s must-not-pass: "lots at a date that differ from the mirror's `lots` today or bean-query at a past date on any
corpus file". The product's own engine opens each ledger as a workspace and publishes its mirror (as the totals and
balances oracles do); then the mirror's booked postings at cost (`Reader.lot_postings`) folded by
`app.domain.investments.lots.lots_of` must equal:

- **today**: the mirror's `lots` table, which the engine builds from Beancount's inventory up to the build day, on
  every ledger of the oracle corpora (`corpora/vectors/lots`, `totals` and `balances`: the population, counted in
  `test_the_population_is_every_oracle_ledger`);
- **past days**: bean-query's `sum(position)` per account at the end of each day of `corpora/vectors/lots/cases.toml`
  (`lots.json`, by `scripts/oracle/gen_lots_vectors.py`), every booking method Beancount 3.2.3 knows among them.

Units and cost per unit are compared as text, so the scale Beancount holds is checked too (INV-06). The total cost
is the exact product of units and cost per unit (never rounded): against the `lots` table it is equal as text (the
engine multiplies exactly too); against bean-query it is equal **to bean-query's 28 significant digits**, since
Beancount's `convert.get_cost` multiplies in Python's default context (S3000 red team, finding 1: a cost written as a
total over fractional units, `7 ETH {{1000.01 USD}}`, has an exact total of `1000.0099999999999999999999998` where
bean-query says `1000.010000000000000000000000`).
"""

from __future__ import annotations

import decimal
import json
import shutil
import sqlite3
import tomllib
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.domain.investments.lots import Lot, lots_of
from app.mirror.files import MirrorUnavailable, pin
from app.mirror.reader import Reader
from tests.ops.test_operations_real_engine import LINEAGE
from tests.transactions.test_totals_oracle import running

pytestmark = [
    pytest.mark.needs_process_control,  # the real engine, through an EngineClient the container holds
    pytest.mark.cap("CAP-INV-LOTS-WIDGET"),
    pytest.mark.inv("INV-02"),
    pytest.mark.inv("INV-06"),
]

CORPORA = Path(__file__).resolve().parents[3] / "corpora"
VECTORS_DIR = CORPORA / "vectors"
PARITY = CORPORA / "ledgers" / "parity"
LOTS = VECTORS_DIR / "lots"
VECTORS: dict[str, Any] = json.loads((LOTS / "lots.json").read_text(encoding="utf-8"))["ledgers"]
PARITY_CASES: dict[str, Any] = tomllib.loads((PARITY / "cases.toml").read_text(encoding="utf-8"))
# Every ledger of the oracle corpora (a single file, or a folder with its `main.beancount`) and every case of the
# parity corpus that loads (its `expect`; an encrypted one is refused, ADR-0059), each with its root file.
POPULATION: list[tuple[Path, str]] = sorted(
    [
        *((p, "main.beancount") for p in VECTORS_DIR.glob("*/*.beancount")),
        *((p.parent, p.name) for p in VECTORS_DIR.glob("*/*/main.beancount")),
        *(
            (PARITY / name, case.get("root", "main.beancount"))
            for name, case in PARITY_CASES.items()
            if case["expect"] == "load"
        ),
    ]
)


def workspace(root: Path, ledger: Path, root_file: str) -> Path:
    folder = root / "Books"
    if ledger.is_dir():
        shutil.copytree(ledger, folder)
    else:
        folder.mkdir()
        shutil.copyfile(ledger, folder / root_file)
        for plugin in ledger.parent.glob("*.py"):  # a ledger's local plugin, beside it as in the corpus
            shutil.copyfile(plugin, folder / plugin.name)
    (folder / ".finzytrack").mkdir()
    (folder / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "{root_file}"}}}}'
    )
    return folder


@contextmanager
def publishing(ledger: Path, root_file: str, tmp_path: Path) -> Generator[str]:
    """The path of the mirror generation the ledger's workspace published, with the real engine."""
    with running(workspace(tmp_path, ledger, root_file), tmp_path) as user:
        key = user.current_workspace().key
        assert key is not None
        ws = user.workspace(key)
        assert ws is not None
        path = pin(ws.mirror_dir)
        assert not isinstance(path, MirrorUnavailable), path
        yield path


def ledger_id(case: tuple[Path, str]) -> str:
    return case[0].relative_to(CORPORA).as_posix()


@pytest.fixture(params=POPULATION, ids=ledger_id)
def published(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[tuple[Path, str]]:
    ledger, root_file = request.param
    with publishing(ledger, root_file, tmp_path) as path:
        yield ledger, path


@pytest.fixture(params=sorted((LOTS / name, "main.beancount") for name in VECTORS), ids=ledger_id)
def published_lots(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[tuple[Path, str]]:
    ledger, root_file = request.param
    with publishing(ledger, root_file, tmp_path) as path:
        yield ledger, path


def row(lot: Lot) -> list[str | None]:
    """A lot as the vectors and the `lots` table write it."""
    return [
        lot.account,
        format(lot.units, "f"),
        lot.commodity,
        None if lot.cost is None else format(lot.cost, "f"),
        lot.cost_currency,
        None if lot.acquired is None else lot.acquired.isoformat(),
        lot.label,
        None if lot.total_cost is None else format(lot.total_cost, "f"),
    ]


def folded(reader: Reader, day: date) -> list[list[str | None]]:
    postings = reader.lot_postings(day)
    assert not isinstance(postings, MirrorUnavailable), postings
    return [row(lot) for lot in lots_of(postings)]


def test_lots_today_equal_the_mirrors_lots_table(published: tuple[Path, str]) -> None:
    ledger, path = published
    reader = Reader(path)
    info = reader.info()
    assert not isinstance(info, MirrorUnavailable), info
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        table = [
            list(r)
            for r in con.execute(
                "SELECT account, units_number, units_currency, cost_number, cost_currency, acquisition_date, label,"
                " book_value FROM m_lots ORDER BY id"
            )
        ]
    finally:
        con.close()
    assert folded(reader, date.fromisoformat(info.as_of)) == table
    if ledger.name == "methods.beancount":
        assert len(table) == 14  # every method's lots and the total-cost lot, the one bought in 2099 left out


BEAN_QUERY_DIGITS = decimal.Context(prec=28)  # Python's default context, where `convert.get_cost` multiplies


def as_bean_query(lot: list[str | None]) -> list[str | None]:
    """A folded lot with its exact total rounded as bean-query rounds it (28 significant digits, half to even); every
    other field unchanged."""
    total = lot[7]
    return [*lot[:7], None if total is None else format(BEAN_QUERY_DIGITS.plus(decimal.Decimal(total)), "f")]


def test_lots_at_past_days_equal_bean_query(published_lots: tuple[Path, str]) -> None:
    ledger, path = published_lots
    reader = Reader(path)
    days = VECTORS[ledger.name]["days"]
    assert days
    for day, want in days.items():
        assert [as_bean_query(lot) for lot in folded(reader, date.fromisoformat(day))] == want, (ledger.name, day)


def test_the_population_is_every_oracle_ledger() -> None:
    """The inventory, by what the corpora hold: every `.beancount` file at an oracle corpus's top, every folder ledger
    there, and every parity case declared to load; the counts are pinned so a ledger added or lost is seen."""
    names = [ledger_id(case) for case in POPULATION]
    assert len(names) == len(set(names))
    assert "vectors/lots/methods.beancount" in names
    assert "vectors/lots/default-fifo.beancount" in names
    counts = {kind: sum(1 for n in names if n.startswith(kind)) for kind in ("vectors/", "ledgers/parity/")}
    assert counts == {"vectors/": 10, "ledgers/parity/": 8}  # S3001 added vectors/lots/nocost.beancount
    refused = sorted(n for n, c in PARITY_CASES.items() if c["expect"] != "load")
    assert len(refused) == 4


def test_the_vectors_cover_every_booking_method_and_each_rule() -> None:
    """Every method of Beancount 3.2.3's `Booking` is written on an account of the lots corpus; the days include an
    emptied lot bought again, a negative lot (NONE), a refused sale (AVERAGE), a label, a cost in another currency."""
    text = (LOTS / "methods.beancount").read_text(encoding="utf-8")
    for method in ("STRICT", "STRICT_WITH_SIZE", "FIFO", "LIFO", "HIFO", "NONE", "AVERAGE"):
        assert f'"{method}"' in text, method
    assert VECTORS["methods.beancount"]["errors"] == ["AVERAGE method is not supported"]
    lots = [lot for v in VECTORS.values() for day in v["days"].values() for lot in day]
    assert any(lot[1].startswith("-") for lot in lots)  # a negative lot
    assert any(lot[6] is not None for lot in lots)  # a label
    assert any(lot[4] == "EUR" for lot in lots)  # a cost in another currency
    # a total past 28 digits: bean-query's total is not units x cost per unit exactly (red team, finding 1)
    assert any(
        decimal.Context(prec=decimal.MAX_PREC).multiply(decimal.Decimal(lot[1]), decimal.Decimal(lot[3]))
        != decimal.Decimal(lot[7])
        for lot in lots
        if lot[3] is not None and lot[7] is not None and len(lot[3].replace(".", "").lstrip("0")) >= 28
    )
    cases = tomllib.loads((LOTS / "cases.toml").read_text(encoding="utf-8"))["ledger"]
    assert sorted(c["file"] for c in cases) == sorted(VECTORS)
