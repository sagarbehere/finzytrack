"""The `ledger` step against Beancount, and against `accounts.balances` (S2522; INV-02; B-core B.4 "Oracles", B.15a T10
and F9; BL-0630).

- **bean-query**: `corpora/vectors/ledger_step/` holds steps, each with a query written by hand that states the same
  figure; Beancount ran the queries (`scripts/oracle/gen_ledger_step_vectors.py`). Here the product's own engine opens
  the ledger and `dashboards.run` runs the step.
- **The facts** (S2533): 200 random steps by payee, tag and metadata and filtered by them, over a ledger of random
  entries, both from one seed; every row of each is bean-query's, and there is no other.
- **One meaning on two pages**: for every account that `accounts.balances` answers, on the balances oracle's ledgers and
  on the demo household at its own size and at 54,000 transactions, the step's `balance` (`flow` for Income and
  Expenses) under that account is the page's figure, and `closed_included` its closed accounts' part. The page reads
  the engine's running sums at two cuts, the step's `flow` the period's postings, so the two do not share a mistake
  there."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app import main
from app.content.demo import Size, anchor_from_iso, default_fragments, generate
from tests.ops.operations_real_engine_support import LINEAGE
from tests.recipes.ledger_support import board, card, step
from tests.transactions.totals_oracle_support import call, running

pytestmark = [
    pytest.mark.needs_process_control,  # the real engine, through an EngineClient the container holds
    pytest.mark.op("dashboards.run"),
    pytest.mark.cap("CAP-DASH-LEDGER-STEP"),
    pytest.mark.cap("CAP-FN-LEDGER-MEASURES"),
    pytest.mark.inv("INV-02"),
]

VECTORS = Path(__file__).resolve().parents[3] / "corpora" / "vectors"
HELD: dict[str, Any] = json.loads((VECTORS / "ledger_step/ledger_step.json").read_text(encoding="utf-8"))
CASES: dict[str, Any] = HELD["cases"]
LEDGERS = sorted({one["ledger"] for one in CASES.values()})
AT_ONCE = 150
"""The cards of one run: a dashboard holds at most 200."""


def workspace(root: Path, files: dict[str, str]) -> Path:
    folder = root / "Books"
    for name, text in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8")
    (folder / ".finzytrack").mkdir()
    (folder / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}'
    )
    return folder


def corpus(ledger: str) -> dict[str, str]:
    folder = VECTORS / "balances" / ledger
    return {str(p.relative_to(folder)): p.read_text(encoding="utf-8") for p in folder.rglob("*") if p.is_file()}


def answers(user: main.UserContainer, steps: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Each step's rows, by column."""
    out: list[list[dict[str, Any]]] = []
    for start in range(0, len(steps), AT_ONCE):
        cards = [card(f"c{n}", one) for n, one in enumerate(steps[start : start + AT_ONCE])]
        for got in call(user, "dashboards.run", {"document": board(*cards)}).data.widgets:
            assert got.status in ("ok", "empty"), got.issues
            names = [column.name for column in got.frame.columns]
            out.append([dict(zip(names, row, strict=True)) for row in got.frame.rows])
    return out


@pytest.mark.parametrize("ledger", LEDGERS)
def test_every_case_equals_bean_query(tmp_path: Path, ledger: str) -> None:
    cases = {name: one for name, one in CASES.items() if one["ledger"] == ledger}
    with running(workspace(tmp_path, corpus(ledger)), tmp_path) as user:
        got = answers(user, [{"id": "main", "kind": "ledger", "ledger": one["spec"]} for one in cases.values()])
    for (name, one), rows in zip(cases.items(), got, strict=True):
        amounts = [i for i, column in enumerate(one["columns"]) if column in ("flow", "balance", "closed_included")]

        def line(row: list[Any], money: list[int] = amounts) -> tuple[Any, ...]:
            return tuple(Decimal(cell) if i in money else str(cell) for i, cell in enumerate(row))

        found = sorted(line([row[column] for column in one["columns"]]) for row in rows)
        assert found == sorted(line(row) for row in one["rows"]), name


def test_every_random_step_by_the_facts_equals_bean_query(tmp_path: Path) -> None:
    ledger = (VECTORS / "ledger_step/facts/main.beancount").read_text(encoding="utf-8")
    steps = [{"id": "main", "kind": "ledger", "ledger": one["spec"]} for one in HELD["facts"]]
    with running(workspace(tmp_path, {"main.beancount": ledger}), tmp_path) as user:
        got = answers(user, steps)
    assert sum(bool(rows) for rows in got) > len(steps) / 2
    by_tag = [(one["spec"], rows) for one, rows in zip(HELD["facts"], got, strict=True) if "tag" in one["spec"]["by"]]
    others = [{row["tag"] for row in rows} - {spec["where"]["tag"]} for spec, rows in by_tag if spec_tag(spec)]
    assert sum(bool(tags) for tags in others) >= 5  # steps by tag and only one: a row for the others too (S2534)
    for one, rows in zip(HELD["facts"], got, strict=True):
        names = [*one["spec"]["by"], "currency"]
        measure = one["spec"]["measure"]
        ours = [(*(said(row[name]) for name in names), Decimal(row[measure])) for row in rows]
        assert len(set(ours)) == len(ours), one["spec"]
        assert set(ours) == {(*row[:-1], Decimal(row[-1])) for row in one["rows"]}, one["spec"]


def spec_tag(spec: dict[str, Any]) -> Any:
    return spec.get("where", {}).get("tag")


def said(cell: Any) -> Any:
    """A cell as the ledger writes it."""
    return str(cell).upper() if isinstance(cell, bool) else cell


def agree(user: main.UserContainer, as_of: str, start: str) -> int:
    """Hold the step to the page for every account; how many amounts were compared."""
    items: list[Any] = []
    cursor: str | None = None
    while True:
        more = {} if cursor is None else {"cursor": cursor}
        page = call(user, "accounts.balances", {"as_of": as_of, "period_from": start, "limit": 200, **more}).data
        items += page.items
        cursor = page.next_cursor
        if cursor is None:
            break
    steps = [
        step(measure="balance", accounts={"under": [item.name]}, as_of=as_of, zeros="keep")
        if item.basis == "balance"
        else step(measure="flow", accounts={"under": [item.name]}, start=start, end=as_of, zeros="keep")
        for item in items
    ]
    listed = call(user, "accounts.list", {"limit": 1000}).data.items
    closed = {one.name for one in listed if one.close_date is not None}
    compared = 0
    for item, rows in zip(items, answers(user, steps), strict=True):
        got = {row["currency"]: Decimal(row["balance" if item.basis == "balance" else "flow"]) for row in rows}
        assert got == {c.commodity: Decimal(c.units) for c in item.commodities}, item.name
        if item.basis == "balance":
            inside: list[Any] = [] if item.in_closed is None else item.in_closed.units
            below = {c.commodity: Decimal(c.units) for c in inside if Decimal(c.units) != 0}
            held = {row["currency"]: Decimal(row["closed_included"]) for row in rows}
            if item.name not in closed:  # the page's figure is of the accounts strictly below
                assert {code: units for code, units in held.items() if units != 0} == below, item.name
        compared += len(got)
    return compared


@pytest.mark.parametrize("ledger", LEDGERS)
def test_the_step_and_the_accounts_page_say_the_same(tmp_path: Path, ledger: str) -> None:
    with running(workspace(tmp_path, corpus(ledger)), tmp_path) as user:
        for as_of, start in (("2026-11-30", "2026-11-01"), ("2026-02-15", "2026-01-01"), ("2027-12-31", "2026-01-01")):
            assert agree(user, as_of, start) > 0


@pytest.mark.parametrize("size", [Size.DEMO, Size.K54], ids=["demo", "54k"])
def test_they_say_the_same_on_the_demo_household(tmp_path: Path, size: Size) -> None:
    ledger = generate(anchor_from_iso("2026-12-01"), size, default_fragments())
    with running(workspace(tmp_path, dict(ledger.files)), tmp_path) as user:
        assert agree(user, "2026-10-15", "2026-03-10") > 20
