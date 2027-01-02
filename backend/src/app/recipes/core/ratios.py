"""`ratio`: one flow as a percentage of another (B-boards B.8 item 13, C6, "Savings rate"; S2537, BB0b).

Every row of the first input is kept, in its order, with two columns more:

- `rate`, the percentage to `places` decimals, rounded half to even once, from the exact quotient (`percent_of`);
- `note`, why there is none, as a code: `DIVISOR_ZERO` or `DIVISOR_NEGATIVE` (a share of nothing, or of a negative
  amount, says nothing). The codes are values of the column, not issues.

**It divides only the `flow` of a `ledger` step, all of it, by another of the same days** (`Column.flow`). So two things
are true without looking at a row: an amount is always known, and a currency the second input has no row for had no
flow, which reads as zero.

**A row is divided by the one row of its currency, and of its period in a series**; nobody chooses it (the owner,
2027-01-02: "remove that choice, match by currency and period"). So the second input has no column but these and its
flow, and the first may have others: each account's share of the whole.

**What fits is judged by the columns, before any row**: what both steps were asked for (the first and last day, `every`,
`future`), and that both inputs still have their whole periods, or neither has. Pure.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Final, cast

from app.domain.money import percent_of
from app.measures.periods import StepFlow
from app.recipes.core.fields import Row, short
from app.recipes.core.frames import Cell, Column, Frame

__all__ = ["BadInput", "ratio"]

ZERO: Final = "DIVISOR_ZERO"
NEGATIVE: Final = "DIVISOR_NEGATIVE"


class BadInput(Exception):
    """The input at `place` (0 or 1) cannot be divided, or divided by."""

    def __init__(self, place: int, why: str) -> None:
        super().__init__(why)
        self.place = place
        self.why = why


def ratio(first: Frame, second: Frame, args: Mapping[str, object]) -> Frame:
    part, of = _flow(first, 0)
    whole, other = _flow(second, 1)
    if (of.first, of.last) != (other.first, other.last):
        raise BadInput(1, 'it counts other days than the first input; give both steps the same "from" and "to"')
    if of.every != other.every:
        raise BadInput(1, 'its "every" is not the first input\'s; give both steps the same one, or none')
    if of.exclude != other.exclude:
        raise BadInput(1, 'its "future" is not the first input\'s; give both steps the same one')
    keys, its = _keys(first, 0, part, of), _keys(second, 1, whole, other)
    if len(keys) != len(its):
        raise BadInput(1, 'only one of the two still has its periods; add both up over them ("groupBy"), or neither')
    if second.columns[whole].adds == "repeated":  # so "groupBy" adds none of it up either
        raise BadInput(1, 'its step counts a posting under each of its tags; take "tag" out of the step\'s "by"')
    for at, column in enumerate(second.columns):
        if at not in (*its, whole) and not column.period:
            name = short(column.name, 24)
            if column.type == "money":
                raise BadInput(1, f'it has a second figure, "{name}"; ask its step for "flow" alone')
            rule = f'its rows also go by "{name}"; add them up first, with "groupBy" on "currency"'
            raise BadInput(1, rule + (' and "period"' if len(its) > 1 else ""))
    divisors = {tuple(row[at] for at in its): cast("str", row[whole]) for row in second.rows}
    if len(divisors) < len(second.rows):
        msg = "two rows of one currency and period, which no step and no kept function gives"
        raise ValueError(msg)

    def rated(row: Row) -> tuple[Cell, Cell]:
        return _rate(cast("str", row[part]), divisors.get(tuple(row[at] for at in keys), "0"), args)

    columns = (*first.columns, Column("rate", "percent", adds="never"), Column("note", "text"))
    return Frame("rows", columns, tuple((*row, *rated(row)) for row in first.rows))


def _rate(part: str, whole: str, args: Mapping[str, object]) -> tuple[Cell, Cell]:
    """The `rate` and the `note` of a row."""
    if (size := Decimal(whole)) <= 0:  # exact: the amount's text
        return None, NEGATIVE if size < 0 else ZERO
    return percent_of(part, whole, cast("int", args["places"])), None


def _flow(frame: Frame, place: int) -> tuple[int, StepFlow]:
    """The place of the input's whole flow, and what it was asked for: a step gives one at most."""
    for at, column in enumerate(frame.columns):
        if column.flow is not None:
            if not column.flow.closed:
                raise BadInput(place, 'a rate needs every account; take "include_closed" out of its step')
            return at, column.flow
    rule = 'it must be a "ledger" step\'s "flow", only "sortBy" or "groupBy" between; filter in the step or after this'
    raise BadInput(place, rule)


def _keys(frame: Frame, place: int, at: int, flow: StepFlow) -> tuple[int, ...]:
    """The places of the columns a row is matched by: its currency's and, in a series, its whole period's."""
    names = [column.name for column in frame.columns]
    currency = names.index(cast("str", frame.columns[at].currency_column))  # a kept flow keeps it beside it
    if not any(column.period for column in frame.columns):
        return (currency,)
    if flow.period not in names:
        rule = 'its rows lost their whole "period"; add "period" to the key of "groupBy"'
        raise BadInput(place, rule + ("" if flow.every == "year" else ', or give both steps "every": "year"'))
    return currency, names.index(flow.period)
