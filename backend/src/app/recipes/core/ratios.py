"""`ratio`: one flow as a percentage of another (B-boards B.8 item 13, C6, "Savings rate"; S2537, BB0b).

The two inputs meet on the columns `on` names. Every row of the first is kept, in its order, with two columns more:

- `rate`, the percentage to `places` decimals, rounded half to even once, from the exact quotient (`percent_of`);
- `note`, why there is none, as a code: `DIVISOR_ZERO` or `DIVISOR_NEGATIVE` (a share of nothing, or of a negative
  amount, says nothing). The codes are values of the column, not issues.

**It divides only the `flow` of a `ledger` step, all of it, by another of the same days** (`Column.flow`, which the step
states and a function that may leave rows out takes away). So two things are true without looking at a row: an amount is
always known, and a key the second input has no row for had no flow, which reads as zero.

**What fits is judged by what the steps say, before any row**: the same first and last day, `every` and `future`; `on`
names the currency's column, so nothing is ever converted; of a series, `on` names the column of the whole period, and
both inputs still have their periods or neither does. Two rows of one key in the second input are an error, never the
last one; two in the first have each their rate. Pure.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Final, cast

from app.domain.money import percent_of
from app.measures.periods import WholeFlow
from app.recipes.core.fields import BadArg, Ident, Row, group_field, ident, short
from app.recipes.core.frames import NUMERIC, Cell, Column, Frame

__all__ = ["BadInput", "ratio"]

ZERO: Final = "DIVISOR_ZERO"
NEGATIVE: Final = "DIVISOR_NEGATIVE"
RATE: Final = "rate"
NOTE: Final = "note"
INPUTS: Final = ("first", "second")


class BadInput(Exception):
    """The input at `place` (0 or 1) cannot be divided, or divided by."""

    def __init__(self, place: int, why: str) -> None:
        super().__init__(why)
        self.place = place
        self.why = why


def ratio(first: Frame, second: Frame, args: Mapping[str, object]) -> Frame:
    names = cast("list[str]", args["on"])
    part, whole = _flow(first, 0), _flow(second, 1)
    of = first.columns[part]
    if of.flow != second.columns[whole].flow:
        raise BadInput(1, 'it counts other days than the first; give both the same "from", "to", "every" and "future"')
    for column in first.columns:
        if column.name in (RATE, NOTE):
            raise BadInput(0, f'it gives a column "{column.name}", which is the answer\'s own')
    keys = [(_key(first, 0, name, at), _key(second, 1, name, at)) for at, name in enumerate(names)]
    for at, (one, other) in enumerate(keys):
        if len({_kind(first.columns[one]), _kind(second.columns[other])} - {None}) > 1:
            raise BadArg(("on", at), f'"{short(names[at])}" holds another type in each input, so they are never equal')
    if of.currency_column not in names:
        raise BadArg(("on",), f'name "{of.currency_column}" too: amounts of two currencies are never divided')
    _periods(first, second, of.flow, names)
    divisors: dict[tuple[Ident, ...], Row] = {}
    for row in second.rows:
        if divisors.setdefault(tuple(ident(row[at]) for _, at in keys), row) is not row:
            rule = 'the second input has two rows of one key; name one more column here, or add them up ("groupBy")'
            raise BadArg(("on",), rule)

    def rated(row: Row) -> tuple[Cell, Cell]:
        divisor = divisors.get(tuple(ident(row[at]) for at, _ in keys))
        return _rate(cast("str", row[part]), "0" if divisor is None else cast("str", divisor[whole]), args)

    columns = (*first.columns, Column(RATE, "percent", adds="never"), Column(NOTE, "text"))
    return Frame("rows", columns, tuple((*row, *rated(row)) for row in first.rows))


def _rate(part: str, whole: str, args: Mapping[str, object]) -> tuple[Cell, Cell]:
    """The `rate` and the `note` of a row."""
    if (size := Decimal(whole)) <= 0:  # exact: the amount's text
        return None, NEGATIVE if size < 0 else ZERO
    return percent_of(part, whole, cast("int", args["places"])), None


def _flow(frame: Frame, place: int) -> int:
    """The place of the input's whole flow: a step gives one at most, and no function makes another."""
    for at, column in enumerate(frame.columns):
        if column.flow is not None:
            return at
    raise BadInput(
        place,
        'it is not the whole "flow" of a "ledger" step; leave rows out ("where", "limit") after this, never before',
    )


def _key(frame: Frame, place: int, name: str, at: int) -> int:
    if all(column.name != name for column in frame.columns):
        raise BadArg(("on", at), f'the {INPUTS[place]} input gives no column "{short(name)}"')
    return group_field(frame, name, ("on", at))


def _kind(column: Column) -> str | None:
    """What the cells of a key's column may equal; None for a column with no cell (`MeasuredColumn.type`)."""
    if column.type is None:
        return None
    return "number" if column.type in NUMERIC else "bool" if column.type == "bool" else "text"


def _periods(first: Frame, second: Frame, flow: WholeFlow | None, names: list[str]) -> None:
    """Refuses a row that would divide amounts of two periods: in a series each row is of one."""
    has = [any(column.period for column in frame.columns) for frame in (first, second)]
    if has[0] != has[1]:
        raise BadInput(1, 'only one of the two still has its periods; add both up over them ("groupBy"), or neither')
    if has[0] and flow is not None and flow.period not in names:
        raise BadArg(("on",), f'name "{flow.period}" too: each amount is of one period')
