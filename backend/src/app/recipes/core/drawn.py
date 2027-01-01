"""Whether a card can draw its frame (B-core B.3 stage 5; S2514, BC6a part 3).

Each setting of a visualization that names a column names one the frame has; a pivot is drawn from a pivot's frame
(`app.recipes.core.pivots`, S2526), and no other card is; and a figure (`kpi`) with no named field has one column to
draw: the frame's one money column, else its one number column (B.1). Two of them are the author's to choose between,
never ours: a column that says no type is never the one, and unlocks no choice (S2514 F2). A setting that names nothing
is the window's to read by the columns' types.

`lines` gives the money a card draws, for its help (B-boards B.8 item 14; S2522): of a `kpi`, the column it names or
the one money column, in the first row or, with `multiCurrency`, in every row; of a table, the one money column among
those it shows; of any other card, the frame's one money column. Of two, nothing says which a sentence means: none.
The totals `appendTotal` added are not lines beside the rows they are of, unless they are all the card draws. A pivot
has none: its rows hold totals of others.

Not judged: the columns a chart's `options` name (`encode`), which ECharts reads by name or by place. Pure.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import Final, cast

from app.recipes.core.frames import NUMERIC, Cell, Frame
from app.recipes.core.issues import Code, Issue, Parts, issue

__all__ = ["can_draw", "lines"]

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
    if (viz.get("type") == "pivot") != (frame.shape == "pivot"):
        rule = "the step it draws gives a pivot, which only a pivot draws"
        if viz.get("type") == "pivot":
            rule = 'a pivot is drawn from a step that makes one ("fn": "pivot")'
        add(issue(Code.SHAPE, at, rule=rule))
        return False
    if viz.get("type") == "kpi" and not (viz.get("valueField") or viz.get("amountField")) and not _one_figure(frame):
        rule = 'the step it draws gives no one figure; name its column in "valueField" or "amountField"'
        add(issue(Code.SHAPE, at, rule=rule))
        return False
    return good


def lines(viz: Mapping[str, object], frame: Frame, rows: Sequence[Sequence[Cell]]) -> list[tuple[str, str]] | None:
    """The amounts, each with its currency, that `viz` draws of `rows` (of `frame`, as many as are shown), in their
    order; None when what it draws is not money."""
    if frame.shape == "pivot":
        return None
    money = [i for i, column in enumerate(frame.columns) if column.type == "money"]
    named = (viz.get("valueField") or viz.get("amountField")) if viz.get("type") == "kpi" else None
    if named is not None:
        money = [i for i in money if frame.columns[i].name == named]
    elif viz.get("type") in ("table", "tree-table"):
        columns = cast("list[Mapping[str, object]]", viz.get("columns") or [])
        shown = {column.get("key") for column in columns if not column.get("hidden")}
        money = [i for i in money if frame.columns[i].name in shown]
    if len(money) != 1:
        return None
    names = [column.name for column in frame.columns]
    currency = frame.columns[money[0]].currency_column
    if currency not in names:
        return None
    if viz.get("type") == "kpi" and not viz.get("multiCurrency"):
        rows = rows[:1]
    total = frame.columns[money[0]].total_column
    if total in names:
        own = [row for row in rows if row[names.index(total)] is not True]
        rows = own or rows
    cells = [(row[money[0]], row[names.index(currency)]) for row in rows]
    return [(amount, code) for amount, code in cells if isinstance(amount, str) and isinstance(code, str)]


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
