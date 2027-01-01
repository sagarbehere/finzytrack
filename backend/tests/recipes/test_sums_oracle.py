"""`groupBy`, `appendTotal`, `runningSum` and `pivot` against Beancount (S2526, BC8; INV-02): for random calls over a
random ledger, each sum they give of the `ledger` step's rows is bean-query's own sum of the postings behind it, in
each currency and exactly (`corpora/vectors/sums/`, made by `scripts/oracle/gen_sum_vectors.py`). Here the product's
own engine opens the ledger and `dashboards.run` runs the cards. A sum of zero is left out on both sides: the step
gives no row for one, so a group of nothing else has none."""

from __future__ import annotations

import json
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app import main
from tests.ops.operations_real_engine_support import LINEAGE
from tests.recipes.ledger_support import board, card
from tests.recipes.run_support import fn
from tests.transactions.totals_oracle_support import call, running

pytestmark = [
    pytest.mark.needs_process_control,  # the real engine, through an EngineClient the container holds
    pytest.mark.op("dashboards.run"),
    pytest.mark.cap("CAP-TX-GROUPBY"),
    pytest.mark.cap("CAP-TX-APPENDTOTAL"),
    pytest.mark.cap("CAP-TX-RUNNINGSUM"),
    pytest.mark.cap("CAP-TX-PIVOT"),
    pytest.mark.inv("INV-02"),
]

FOLDER = Path(__file__).resolve().parents[3] / "corpora" / "vectors" / "sums"
HELD: dict[str, Any] = json.loads((FOLDER / "sums.json").read_text(encoding="utf-8"))
FLOWS: list[dict[str, Any]] = HELD["flows"]
BALANCES: list[dict[str, Any]] = HELD["balances"]
AT_ONCE = 100

type Sums = list[tuple[Any, ...]]


@pytest.fixture(scope="module")
def user(tmp_path_factory: pytest.TempPathFactory) -> Iterator[main.UserContainer]:
    root = tmp_path_factory.mktemp("sums")
    folder = root / "Books"
    (folder / ".finzytrack").mkdir(parents=True)
    (folder / "main.beancount").write_bytes((FOLDER / "main.beancount").read_bytes())
    marker = f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}'
    (folder / ".finzytrack" / "workspace.json").write_text(marker)
    with running(folder, root) as found:
        yield found


def frames(user: main.UserContainer, calls: list[tuple[dict[str, Any], dict[str, Any], str]]) -> list[Any]:
    """The frame of each (step's spec, function, visualization)."""
    out: list[Any] = []
    for start in range(0, len(calls), AT_ONCE):
        cards = [
            card(f"c{n}", {"id": "s", "kind": "ledger", "ledger": spec}, made, visualization=viz(kind))
            for n, (spec, made, kind) in enumerate(calls[start : start + AT_ONCE])
        ]
        for got in call(user, "dashboards.run", {"document": board(*cards)}).data.widgets:
            assert got.status in ("ok", "empty"), got.issues
            out.append(got.frame)
    return out


def viz(kind: str) -> dict[str, Any]:
    return {"type": "pivot"} if kind == "pivot" else {"type": "chart", "chartType": "bar"}


def theirs(rows: list[list[str]]) -> Sums:
    return sorted((*row[:-1], Decimal(row[-1])) for row in rows)


def ours(frame: Any, names: list[str]) -> Sums:
    """The rows' cells under `names`, the last an amount, without those of zero."""
    at = [[one.name for one in frame.columns].index(name) for name in names]
    rows = [tuple(row[i] for i in at) for row in frame.rows]
    return sorted((*row[:-1], Decimal(row[-1])) for row in rows if Decimal(row[-1]) != 0)


def test_the_vectors_ask_enough() -> None:
    assert (len(FLOWS), len(BALANCES)) == (40, 16)
    assert {one["total"]["group"] for one in FLOWS} == {None, "period", "currency"}
    assert len({(one["pivot"]["row"], one["pivot"]["column"]) for one in FLOWS}) == 6
    assert sum(len({row[-2] for row in one["pivot"]["all"]}) > 1 for one in FLOWS) > 30  # of more than one currency


def test_groups_are_beancounts_sums(user: main.UserContainer) -> None:
    calls = [(one["spec"], fn("f", "groupBy", "s", key=one["group"]["key"], sum=["flow"]), "chart") for one in FLOWS]
    for one, frame in zip(FLOWS, frames(user, calls), strict=True):
        assert ours(frame, [*one["group"]["key"], "currency", "flow"]) == theirs(one["group"]["sums"]), one["spec"]


def test_totals_are_beancounts_sums(user: main.UserContainer) -> None:
    calls: list[Any] = []
    for one in FLOWS:
        group = one["total"]["group"]
        more = {} if group is None else {"groupField": group}
        calls.append((one["spec"], fn("f", "appendTotal", "s", field="flow", count=1, **more), "chart"))
    for one, frame in zip(FLOWS, frames(user, calls), strict=True):
        totals = frame.model_copy(update={"rows": [row for row in frame.rows if row[-1]]})
        assert len(totals.rows) == max(0, len(frame.rows) - 1)  # `count`: one row of the step's, and every total
        group = [one["total"]["group"]] if one["total"]["group"] == "period" else []
        assert ours(totals, [*group, "currency", "flow"]) == theirs(one["total"]["sums"]), one["spec"]


def test_running_totals_end_at_beancounts_sums(user: main.UserContainer) -> None:
    """Each currency's last is its sum of all; the others are the unit tests'."""
    calls = [(one["spec"], fn("f", "runningSum", "s", fields=["flow"], orderBy="period"), "chart") for one in FLOWS]
    for one, frame in zip(FLOWS, frames(user, calls), strict=True):
        at = [column.name for column in frame.columns].index("currency")
        last = {row[at]: row for row in frame.rows}
        ends = frame.model_copy(update={"rows": list(last.values())})
        assert ours(ends, ["currency", "cumulativeFlow"]) == theirs(one["pivot"]["all"]), one["spec"]


def test_a_pivots_cells_and_totals_are_beancounts_sums(user: main.UserContainer) -> None:
    calls: list[Any] = []
    for one in FLOWS:
        args = {"rowField": one["pivot"]["row"], "columnField": one["pivot"]["column"], "valueField": "flow"}
        calls.append((one["spec"], fn("f", "pivot", "s", **args), "pivot"))
    for one, frame in zip(FLOWS, frames(user, calls), strict=True):
        expected, table = one["pivot"], frame.pivot
        assert table.row_totals is table.column_totals is True
        keys = [column.key for column in table.columns]
        found = {
            "cells": [(row.key, keys[c.column], row.currency, c.value) for row in table.rows for c in row.cells],
            "rows": [(row.key, row.currency, row.total) for row in table.rows],
            "columns": [(keys[c.column], row.currency, c.value) for row in table.totals for c in row.cells],
            "all": [(row.currency, row.total) for row in table.totals],
        }
        for part, rows in found.items():
            mine = sorted((*row[:-1], Decimal(row[-1])) for row in rows if Decimal(row[-1]) != 0)
            assert mine == theirs(expected[part]), (part, one["spec"])


def test_a_pivot_of_balances_adds_the_accounts_of_each_day(user: main.UserContainer) -> None:
    args = {"rowField": "account", "columnField": "period", "valueField": "balance"}
    calls = [(one["spec"], fn("f", "pivot", "s", **args), "pivot") for one in BALANCES]
    blank = 0
    for one, frame in zip(BALANCES, frames(user, calls), strict=True):
        table = frame.pivot
        keys = [column.key for column in table.columns]
        rows = [(keys[c.column], row.currency, Decimal(c.value)) for row in table.totals for c in row.cells]
        assert sorted(row for row in rows if row[-1] != 0) == theirs(one["columns"]), one["spec"]
        if len(keys) > 1:
            blank += 1
            assert {row.total for row in (*table.rows, *table.totals)} == {None}
    assert blank > 8
