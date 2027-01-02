"""A ledger opened by the product's own engine, and `ledger` steps run on it (S2539: moved out of `test_ledger_oracle`,
which a second test module may not import)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app import main
from tests.ops.operations_real_engine_support import LINEAGE
from tests.recipes.ledger_support import board, card
from tests.transactions.totals_oracle_support import call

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
