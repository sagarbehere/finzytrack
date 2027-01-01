"""`pivot`: rows turned into rows by columns (B-core B.7 "Frames", B.8, B.15 BC8; S2526).

A **line** for each `rowField` and currency, a column for each `columnField`; rows of one cell are added (v0.3 kept the
last one, L5-13). The totals of the lines, of the columns and of everything are here, for each currency its own, so the
renderer adds nothing (EP-32). What does not add up has no totals: a percentage, and balances of different days. With
more than one day in the table, only a period's own line or column has totals (each month's across the accounts), and
nothing across the periods, also when each line holds one month: 1,000 that moved from A to B would read as 2,000. The
period is what the step says it is (`Column.period`). All the totals of an axis are given or none. Two rows for one
cell of what does not add up are an error, never the last one; so are the rows `appendTotal` made.

**Order.** Columns by their key, as its type compares. `total_desc` (the default) and `total_asc` put the lines of one
currency together, since totals of two are never compared, the currencies in `app.domain.currency_order`'s order, as
`sortBy` has them (S2536); a line with no total comes last in its currency, and without totals the input's order stays
there. `label_asc` and `label_desc` go by the line's key.

`label` is the key, or with `formatColumn: "monthYear"` "January 2026" for a text `2026-01`, any other text as it is.
A column's first and last day are its rows' `period_from` and `period_to`, when the frame has both as dates and all its
rows are of one period: January of two years has none, for its link would open the months between too.

**As plain rows** (an AI app's form, and what the run counts): a row for each cell and each total, with the line's key,
the column's, the currency, the amount and `totalOf`: `row`, `column` or `all` for a total, nothing for a cell. Pure.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Final, cast

from app.domain.currency_order import currency_order
from app.domain.dates import MONTHS
from app.domain.money import negated
from app.recipes.core.fields import (
    Amounts,
    BadArg,
    Ident,
    NotAdditive,
    Row,
    amounts,
    beside,
    field_of,
    group_field,
    ident,
    key_of,
    short,
)
from app.recipes.core.frames import Cell, Column, Frame, Pivot, PivotColumn, PivotLine
from app.recipes.core.sums import given_or

__all__ = ["pivot"]

TOTAL_OF: Final = "totalOf"
MONTH: Final = re.compile(r"([0-9]{4})-(0[1-9]|1[0-2])")


@dataclass(slots=True)
class _Line:
    """The rows of one key and one currency, by their column."""

    key: Cell
    currency: Cell
    cells: dict[Ident, list[Row]] = field(default_factory=dict[Ident, list[Row]])

    @property
    def rows(self) -> list[Row]:
        return [row for rows in self.cells.values() for row in rows]


def pivot(frame: Frame, args: Mapping[str, object], operating: Sequence[str]) -> tuple[Frame, int]:
    """The pivot of `frame`, and how many amounts its sums leave out because they are not known. `operating`: the
    ledger's default currencies, in its order."""
    of_line = group_field(frame, given_or(frame, args, "rowField", "account"), ("rowField",))
    of_column = group_field(frame, given_or(frame, args, "columnField", "year_month"), ("columnField",))
    value, adds = _value(frame, given_or(frame, args, "valueField", "amount"))
    if len({of_line, of_column, value.at}) < 3:
        raise BadArg((), '"rowField", "columnField" and "valueField" name three columns')
    lines: dict[tuple[Ident, Ident], _Line] = {}
    columns: dict[Ident, list[Row]] = {}
    by_currency: dict[Ident, _Line] = {}
    for row in frame.rows:
        at, code = ident(row[of_column]), value.currency_of(row)
        columns.setdefault(at, []).append(row)
        line = lines.setdefault((ident(row[of_line]), ident(code)), _Line(row[of_line], code))
        for one in (line, by_currency.setdefault(ident(code), _Line(None, code))):
            one.cells.setdefault(at, []).append(row)
    most = max((len(rows) for line in lines.values() for rows in line.cells.values()), default=0)
    if most > 1 and not adds:
        raise NotAdditive(value.key, f'"{short(value.column.name)}" does not add up, and one cell has {most} rows')
    grand = adds and _one_day(value, frame.rows)
    timed, across = frame.columns[of_line].period, frame.columns[of_column].period
    each_line = all(_one_day(value, line.rows) for line in lines.values())
    each_column = all(_one_day(value, rows) for one in by_currency.values() for rows in one.cells.values())
    row_totals = grand or (adds and timed and not across and each_line)
    column_totals = grand or (adds and across and not timed and each_column)

    order = sorted(columns, key=lambda at: key_of(frame.columns[of_column], columns[at][0][of_column]))
    places = {at: n for n, at in enumerate(order)}

    def made(line: _Line, *, cells: bool, total: bool) -> PivotLine:
        found = sorted((places[at], rows) for at, rows in line.cells.items()) if cells else ()
        sums = tuple((at, _cell(value, rows)) for at, rows in found)
        return PivotLine(line.key, line.currency, sums, value.sum(line.rows) if total else None)

    place = currency_order(operating)
    # a line with no currency has no total, and stands last whichever way the totals go, as such a line does
    ordered = sorted(by_currency.values(), key=lambda one: (not one.currency, place(str(one.currency or ""))))
    done = _sorted(
        [made(line, cells=True, total=row_totals) for line in lines.values()],
        frame.columns[of_line],
        [ident(one.currency) for one in ordered],
        cast("str", args.get("sortRowsBy") or "total_desc"),
    )
    totals = [made(one, cells=column_totals, total=grand) for one in ordered] if column_totals or grand else []
    days = _days(frame)
    shown = tuple(
        PivotColumn(key, _label(key, args.get("formatColumn")), *_span(columns[at], days))
        for at in order
        for key in [columns[at][0][of_column]]
    )
    table = Pivot(shown, tuple(done), tuple(totals), row_totals, column_totals)
    heads, rows = _plain(table, frame, (of_line, of_column), value, grand=grand)
    unknown = value.unknown(frame.rows) if row_totals or column_totals or most > 1 else 0
    return Frame("pivot", heads, rows, table), unknown


def _value(frame: Frame, name: object) -> tuple[Amounts, bool]:
    """The column the cells are of, and whether its amounts add up."""
    key = ("valueField",)
    try:
        return amounts(frame, name, key), True
    except NotAdditive:
        at = field_of(frame, name, key)
        column = frame.columns[at]
        if column.total_column is not None:  # a total would be a line, or a cell of a column with no name
            raise
        return Amounts(at, column, key, beside(frame, column, key)[0], None), False


def _one_day(value: Amounts, rows: Iterable[Row]) -> bool:
    return len(value.days(rows)) <= 1


def _cell(value: Amounts, rows: Sequence[Row]) -> Cell:
    """One cell's figure: its rows added, which refuses balances of two days."""
    return rows[0][value.at] if len(rows) == 1 else value.sum(rows)


def _sorted(lines: Sequence[PivotLine], keys: Column, currencies: Sequence[Ident], by: str) -> list[PivotLine]:
    rank = {code: n for n, code in enumerate(currencies)}
    out = sorted(lines, key=lambda line: rank[ident(line.currency)])
    if by.startswith("label"):
        return sorted(out, key=lambda line: key_of(keys, line.key), reverse=by == "label_desc")

    def place(line: PivotLine) -> tuple[int, bool, Decimal]:
        if line.total is None:
            return rank[ident(line.currency)], True, Decimal(0)
        total = line.total if isinstance(line.total, Decimal) else Decimal(str(line.total))
        return rank[ident(line.currency)], False, total if by == "total_asc" else negated(total)

    return sorted(out, key=place)


def _label(key: Cell, form: object) -> Cell:
    if form == "monthYear" and isinstance(key, str) and (month := MONTH.fullmatch(key)) is not None:
        return f"{MONTHS[int(month.group(2)) - 1]} {month.group(1)}"
    return key


def _days(frame: Frame) -> tuple[int, int] | None:
    places = {column.name: at for at, column in enumerate(frame.columns) if column.type == "date"}
    return (places["period_from"], places["period_to"]) if {"period_from", "period_to"} <= places.keys() else None


def _span(rows: Sequence[Row], days: tuple[int, int] | None) -> tuple[str | None, str | None]:
    if days is None:
        return None, None
    periods = {(row[days[0]], row[days[1]]) for row in rows}
    first, last = periods.pop() if len(periods) == 1 else (None, None)
    return (str(first), str(last)) if first is not None and last is not None else (None, None)


def _plain(
    table: Pivot, frame: Frame, fields: tuple[int, int], value: Amounts, *, grand: bool
) -> tuple[tuple[Column, ...], tuple[Row, ...]]:
    """The pivot as plain rows (the module's docstring). A line's or column's key that is the currency itself says it
    in the totals too, and there is no second column of it."""
    of_line, of_column = fields
    apart = value.currency is not None and value.currency not in fields
    columns = [
        frame.columns[at] for at in (*fields, *((value.currency,) if apart and value.currency is not None else ()))
    ]
    columns += [replace(value.column, day_column=None, adds="totalled"), Column(TOTAL_OF, "text")]
    if any(column.name == TOTAL_OF for column in columns[:-1]):
        raise BadArg((), f'a pivot has a column "{TOTAL_OF}" of its own; give the step\'s another name')
    rows: list[Row] = []

    def add(line: PivotLine, column: Cell, amount: Cell, total_of: str | None) -> None:
        key = line.currency if of_line == value.currency else line.key
        column = line.currency if of_column == value.currency else column
        rows.append((key, column, *((line.currency,) if apart else ()), amount, total_of))

    for line in table.lines:
        for at, amount in line.cells:
            add(line, table.columns[at].key, amount, None)
        if table.row_totals:
            add(line, None, line.total, "row")
    for line in table.totals:
        for at, amount in line.cells:
            add(line, table.columns[at].key, amount, "column")
        if grand:
            add(line, None, line.total, "all")
    return tuple(columns), tuple(rows)
