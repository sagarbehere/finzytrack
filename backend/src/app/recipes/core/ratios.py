"""`ratio`: one input's amount as a percentage of another's (B-boards B.8 item 13, C6, "Savings rate"; S2537, BB0b).

The two inputs meet on the columns `on` names. Every row of the first is kept, in its order, with two columns more:

- `rate`, the percentage to `places` decimals, rounded half to even once, from the exact quotient (`percent_of`);
- `note`, why there is none, as a code: `DIVISOR_ZERO` and `DIVISOR_NEGATIVE` (a share of nothing, or of a negative
  amount, says nothing), `NOT_KNOWN` when either amount is empty. The codes are values of the column, not issues.

**A key the second input has no row for reads as zero**, since a step leaves out a row only when its amount is zero, or
there is nothing to count. Where that does not hold it is never read so: an input from which rows were left out
(`Frame.part`) is an error then, and with an amount of no currency, which is not known, neither is the missing one.

**Nothing is guessed.** What is divided is an input's one amount with a currency (`money`, `units`); two of them are the
author's to choose between. Two rows of one key in the second input are an error, never the last one; two in the first
have each their rate. Two currencies on one row are refused, never converted, and so are two periods, when both steps
say theirs and `on` names none of those columns. Totals are refused: a total row has no key, and a key with no running
total of its own is not zero. Pure.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Final, cast

from app.domain.money import percent_of
from app.recipes.core.fields import BadArg, Ident, Row, beside, group_field, ident, short
from app.recipes.core.frames import NUMERIC, Cell, Column, Frame

__all__ = ["BadInput", "ratio"]

ZERO: Final = "DIVISOR_ZERO"
NEGATIVE: Final = "DIVISOR_NEGATIVE"
UNKNOWN: Final = "NOT_KNOWN"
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
    names = list(dict.fromkeys(cast("list[str]", args["on"])))
    keys = [(_key(first, 0, name, at), _key(second, 1, name, at)) for at, name in enumerate(names)]
    for at, (one, other) in enumerate(keys):
        kinds = {_kind(first, one, at), _kind(second, other, at)} - {None}
        if len(kinds) > 1:
            raise BadArg(("on", at), f'"{short(names[at])}" holds another type in each input, so they are never equal')
    part, part_of = _amount(first, 0)
    whole, whole_of = _amount(second, 1)
    for column in first.columns:
        if column.name in (RATE, NOTE):
            raise BadInput(0, f'it gives a column "{column.name}", which is the answer\'s own')
    periods = _periods(first, second, names)
    divisors: dict[tuple[Ident, ...], Row] = {}
    for row in second.rows:
        if divisors.setdefault(tuple(ident(row[at]) for _, at in keys), row) is not row:
            rule = 'the second input has two rows of one key; name one more column here, or add them up ("groupBy")'
            raise BadArg(("on",), rule)
    # an amount of no currency is not known, and may be of any
    missing = None if any(row[whole_of] is None for row in second.rows) else "0"

    def rated(row: Row) -> tuple[Cell, Cell]:
        divisor = divisors.get(tuple(ident(row[at]) for at, _ in keys))
        if divisor is None:
            if second.part:
                raise BadInput(1, 'rows were left out of it, so one it lacks may not be zero; do that after "ratio"')
            return _rate(row[part], missing, args)
        if None not in (row[part_of], divisor[whole_of]) and row[part_of] != divisor[whole_of]:
            raise BadArg(("on",), "one row would divide amounts of two currencies, and nothing is converted")
        for one, other in periods:
            if row[one] != divisor[other]:
                name = short(first.columns[one].name)
                raise BadArg(("on",), f'one row would divide amounts of two periods; name "{name}" here')
        return _rate(row[part], divisor[whole], args)

    columns = (*first.columns, Column(RATE, "percent", adds="never"), Column(NOTE, "text"))
    return Frame("rows", columns, tuple((*row, *rated(row)) for row in first.rows))


def _rate(part: Cell, whole: Cell, args: Mapping[str, object]) -> tuple[Cell, Cell]:
    """The `rate` and the `note` of a row; an amount is its decimal text (`frames.typed`)."""
    if not isinstance(part, str) or not isinstance(whole, str):
        return None, UNKNOWN
    if (size := Decimal(whole)) <= 0:  # exact: the amount's text
        return None, NEGATIVE if size < 0 else ZERO
    return percent_of(part, whole, cast("int", args["places"])), None


def _key(frame: Frame, place: int, name: str, at: int) -> int:
    if all(column.name != name for column in frame.columns):
        raise BadArg(("on", at), f'the {INPUTS[place]} input gives no column "{short(name)}"')
    return group_field(frame, name, ("on", at))


def _kind(frame: Frame, at: int, place: int) -> str | None:
    """What the cells of a key's column may equal; None for a column with no cell."""
    column = frame.columns[at]
    if column.type is None:
        if all(row[at] is None for row in frame.rows):
            return None
        raise BadArg(("on", place), f'nothing says what "{short(column.name)}" holds; add it to "columns"')
    return "number" if column.type in NUMERIC else "bool" if column.type == "bool" else "text"


def _amount(frame: Frame, place: int) -> tuple[int, int]:
    """The places of the input's one amount and of its currency."""
    found = [at for at, column in enumerate(frame.columns) if column.type in ("money", "units")]
    if not found:
        raise BadInput(place, 'it gives no amount with a currency; an sql step types one "money:<currency column>"')
    if len(found) > 1:
        raise BadInput(place, f'it gives {len(found)} amounts, and nothing says which is meant; keep one ("groupBy")')
    (at,) = found
    column = frame.columns[at]
    if column.adds == "totalled":
        raise BadInput(place, f'"{short(column.name)}" holds totals of others; divide first, and add them up after')
    try:
        currency = beside(frame, column, ())[0]
    except BadArg as bad:
        raise BadInput(place, bad.why) from None
    return at, cast("int", currency)  # an amount names its currency's column (`frames.typed`)


def _periods(first: Frame, second: Frame, names: list[str]) -> list[tuple[int, int]]:
    """The columns in which both inputs say their period, unless `on` names one: then it says which periods meet."""
    found = [
        (one, other)
        for one, a in enumerate(first.columns)
        for other, b in enumerate(second.columns)
        if a.period and b.period and a.name == b.name
    ]
    return [] if any(first.columns[one].name in names for one, _ in found) else found
