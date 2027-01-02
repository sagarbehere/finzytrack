"""The catalog functions (B-core B.1 `fn`, B.8; S2513, BC6a part 2).

Here `firstRow`, `firstValue`, `sortBy`, `limit`, `pluck` and `where`, which sum nothing; `groupBy`, `appendTotal` and
`runningSum` are `app.recipes.core.sums`', `pivot` is `app.recipes.core.pivots`' (S2526, BC8); `ratio`, which reads two
frames, is `app.recipes.core.ratios`' (S2537, BB0b); the budget joins are BC14's and BC15's
(`app.recipes.core.plan.NOT_BUILT`). Their arguments were read by the catalog's models after substitution
(`app.recipes.usecases.arguments`); what those cannot know, the frame's columns, is judged here:

- **cells compare by their column's type**: money, units, numbers and percentages as decimals; everything else as it
  is written, so a text column sorts `10` before `9`. A column nobody typed cannot be compared (`BAD_ARG`), unless it
  is empty;
- an empty cell sorts first (last with `desc`), as in SQLite; equal rows keep their order;
- **`sortBy` never ranks amounts of two currencies** (S2536; the owner, 2027-01-01): in a column that names its
  currency's column (or its holding's), the rows of one currency stand together and sort by themselves, the currencies
  in `app.domain.currency_order`'s order whichever way the amounts go. A row with no currency has no amount, and stands
  where an empty cell does. Any other column sorts as one list, a `number` beside a column of currencies too;
- `where` keeps the rows that meet every condition given (v0.3 used one: `in`, else `notEquals`, else `equals`);
  `notEquals` keeps an empty cell, as v0.3 did;
- an amount taken out of its row (`firstValue`, `pluck`) keeps beside it its currency's column, its day's and, after
  `appendTotal`, `isTotal`, in this order: a chart that reads columns by place finds the first two where v0.3 had them.

Pure.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Final, cast

from app.domain.currency_order import currency_order
from app.domain.dates import is_date
from app.domain.money import is_amount
from app.recipes.core.fields import BadArg, Key, NotAdditive, beside, comparable, field_of, key_of
from app.recipes.core.frames import NUMERIC, Cell, Column, Frame
from app.recipes.core.issues import Code, Issue, Parts, issue
from app.recipes.core.pivots import pivot
from app.recipes.core.ratios import BadInput, ratio
from app.recipes.core.sums import append_total, group_by, running_sum

__all__ = ["MAKES", "RUNS", "apply"]

RUNS: Final = (
    "firstRow", "firstValue", "sortBy", "limit", "pluck", "where", "groupBy", "appendTotal", "runningSum", "pivot",
    "ratio",
)  # fmt: skip
MAKES: Final = ("groupBy", "appendTotal", "runningSum", "pivot", "ratio")
"""Those that make cells of their own."""
PARTS: Final = ("firstRow", "firstValue", "limit", "pluck", "where")
"""Those that may leave rows out, or what says which row an amount is of: what they give is no whole flow
(`Column.flow`), whatever the rows are."""
DEFAULT_LIMIT: Final = 10


def apply(
    fn: str,
    frame: Frame,
    args: Mapping[str, object],
    at: Parts,
    add: Callable[[Issue], None],
    operating: Sequence[str],
    *more: Frame,
) -> Frame | None:
    """`fn` (one of `RUNS`) over `frame` and the inputs after it (`more`), or None after an issue about an input or an
    argument (the step stands at `at`). With a frame it may add a note of what the figures count (`UNKNOWN_LEFT_OUT`).
    `operating`: the ledger's default currencies, in its order."""
    unknown = 0
    try:
        match fn:
            case "groupBy":
                made, unknown = group_by(frame, args)
            case "appendTotal":
                made, unknown = append_total(frame, args)
            case "runningSum":
                made, unknown = running_sum(frame, args)
            case "pivot":
                made, unknown = pivot(frame, args, operating)
            case "ratio":
                (second,) = more
                made = ratio(frame, second, args)
            case _:
                made = _apply(fn, frame, args, operating)
    except BadArg as bad:
        add(issue(Code.BAD_ARG, (*at, "args", *bad.key), rule=bad.why))
        return None
    except BadInput as bad:
        add(issue(Code.BAD_ARG, (*at, "inputs", bad.place), rule=bad.why))
        return None
    except NotAdditive as bad:
        add(issue(Code.NOT_ADDITIVE, (*at, "args", *bad.key), why=bad.why))
        return None
    if unknown:
        add(issue(Code.UNKNOWN_LEFT_OUT, at, count=unknown))
    if fn in PARTS:
        return replace(made, columns=tuple(replace(column, flow=None) for column in made.columns))
    return made


def _apply(fn: str, frame: Frame, args: Mapping[str, object], operating: Sequence[str]) -> Frame:
    match fn:
        case "firstRow":
            return Frame("row", frame.columns, frame.rows[:1])
        case "firstValue":
            return _only(Frame("scalar", frame.columns, frame.rows[:1]), 0)
        case "limit":
            count = args.get("count")
            return Frame("rows", frame.columns, frame.rows[: count if isinstance(count, int) else DEFAULT_LIMIT])
        case "pluck":
            return _only(Frame("rows", frame.columns, frame.rows), field_of(frame, args.get("field"), ("field",)))
        case "sortBy":
            return _sorted(frame, args, operating)
        case _:
            return _where(frame, args)


def _sorted(frame: Frame, args: Mapping[str, object], operating: Sequence[str]) -> Frame:
    at = comparable(frame, args.get("field"), ("field",))
    column, down = frame.columns[at], args.get("order") == "desc"
    rows = sorted(frame.rows, key=lambda row: key_of(column, row[at]), reverse=down)
    of = beside(frame, column, ("field",))[0]
    if of is not None and len({row[of] for row in rows if row[of]}) > 1:
        place = currency_order(operating)
        # the rows with no currency first, or last with `desc`, where their empty amounts stand
        rows.sort(key=lambda row: (bool(row[of]) != down, place(str(row[of] or ""))))
    return Frame("rows", frame.columns, tuple(rows))


def _where(frame: Frame, args: Mapping[str, object]) -> Frame:
    given = [key for key in ("equals", "notEquals", "in") if key in args]
    if not given:
        return Frame("rows", frame.columns, frame.rows)
    at = comparable(frame, args.get("field"), ("field",))
    column = frame.columns[at]
    listed = [_as_cell(column, v, ("in", i)) for i, v in enumerate(cast("list[object]", args.get("in") or []))]
    equals = _as_cell(column, args.get("equals"), ("equals",))
    differs = _as_cell(column, args.get("notEquals"), ("notEquals",))

    def keeps(row: tuple[Cell, ...]) -> bool:
        cell = key_of(column, row[at])
        return (
            ("equals" not in given or cell == equals)
            and ("notEquals" not in given or cell != differs)
            and ("in" not in given or cell in listed)
        )

    return Frame("rows", frame.columns, tuple(row for row in frame.rows if keeps(row)))


def _as_cell(column: Column, value: object, key: Parts) -> Key:
    """An argument as a cell of `column`; an argument that is none of its type's values is refused."""
    if value is None:
        return False, ""
    if column.type is None:  # `comparable`: nobody stated it and no row has a value, so nothing equals this one
        return True, str(value)
    if column.type in NUMERIC:
        # a text is a number only as an amount is written: `Decimal` also reads `1_000` and other scripts' digits
        if is_amount(value) if isinstance(value, str) else type(value) is int or _finite(value):
            return True, Decimal(str(value))
    elif column.type == "bool":
        if isinstance(value, bool):
            return True, str(value)
    elif isinstance(value, str) and (column.type != "date" or is_date(value)):
        return True, value
    raise BadArg(key, f'"{column.name}" holds {column.type} values, and this is not one')


def _finite(value: object) -> bool:
    return isinstance(value, float) and math.isfinite(value)


def _only(frame: Frame, at: int) -> Frame:
    """The column `at`, then those that say what its cells are of: a currency, a day, whether a row is a total."""
    if not frame.columns:
        return frame
    column = frame.columns[at]
    beside = (column.currency_column, column.day_column, column.total_column)
    keep = [at, *(i for name in beside for i, c in enumerate(frame.columns) if c.name == name and i != at)]
    return Frame(
        frame.shape, tuple(frame.columns[i] for i in keep), tuple(tuple(r[i] for i in keep) for r in frame.rows)
    )
