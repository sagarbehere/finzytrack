"""Whether a card can draw its frame (B-core B.3 stage 5; S2514, BC6a part 3).

Each setting of a visualization that names a column names one the frame has; a pivot is drawn from a pivot's frame,
which no step gives before BC8; and a figure (`kpi`) with no named field has one column to draw: the frame's one money
column, else its one number column (B.1). Two of them are the author's to choose between, never ours: a column that says
no type is never the one, and unlocks no choice (S2514 F2). A setting that names nothing is the window's to read by the
columns' types.

Not judged: the columns a chart's `options` name (`encode`), which ECharts reads by name or by place. Pure.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from typing import Final, cast

from app.recipes.core.frames import NUMERIC, Frame
from app.recipes.core.issues import Code, Issue, Parts, issue

__all__ = ["can_draw"]

KPI: Final = ("valueField", "trendField", "amountField", "currencyField", "secondaryField", "noteField")
TREE: Final = ("pathField", "groupBy", "labelField", "dimField")
BUDGET: Final = (
    "accountField", "budgetField", "actualField", "remainingField", "pctUsedField", "currencyField", "directionField",
)  # fmt: skip
COLUMN: Final = ("key", "currencyField")


def can_draw(viz: Mapping[str, object], frame: Frame, at: Parts, add: Callable[[Issue], None]) -> bool:
    """Whether `viz` (at `at`) can draw `frame`; an issue for each setting that cannot."""
    has = {column.name for column in frame.columns}
    good = True
    for place, name in _named(viz):
        if name not in has:
            add(issue(Code.SHAPE, (*at, *place), rule=f'the step it draws gives no column "{name}"'))
            good = False
    if viz.get("type") == "pivot":
        add(issue(Code.SHAPE, at, rule="a pivot is drawn from a step that makes one"))
        return False
    if viz.get("type") == "kpi" and not (viz.get("valueField") or viz.get("amountField")) and not _one_figure(frame):
        rule = 'the step it draws gives no one figure; name its column in "valueField" or "amountField"'
        add(issue(Code.SHAPE, at, rule=rule))
        return False
    return good


def _one_figure(frame: Frame) -> bool:
    types = [column.type for column in frame.columns]
    money = types.count("money")
    numbers = sum(kind in NUMERIC for kind in types)
    return money == 1 or (money == 0 and (numbers == 1 or (numbers == 0 and None in types)))


def _named(viz: Mapping[str, object]) -> Iterator[tuple[Parts, str]]:
    """The settings of `viz` that name a column, with their places."""
    keys = {"kpi": KPI, "tree-table": TREE, "budget-progress": BUDGET}.get(cast("str", viz.get("type")), ())
    for key in keys:
        if isinstance(name := viz.get(key), str):
            yield (key,), name
    if viz.get("type") in ("table", "tree-table"):
        for i, column in enumerate(cast("list[Mapping[str, object]]", viz.get("columns") or [])):
            for key in COLUMN:
                if isinstance(name := column.get(key), str):
                    yield ("columns", i, key), name
