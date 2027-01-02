"""`groupBy`, `appendTotal` and `runningSum` (B-core B.8, B.15 BC8; S2526): v0.3's functions, exact, for each currency
its own sum, whatever the arguments say (L5-13); what adds up is `app.recipes.core.fields`' to say.

- `groupBy` gives a row for each group: its keys, the currency (and the day) of its sums, and the sums; the groups in
  the order they first come. Any other column is not given: nobody said which row's it would be.
- `appendTotal` gives the rows (only the first `count` of them, the totals still of all), then a total for each
  `groupField` and currency, in the order they first come; `isTotal` is yes on those. With no row there is no total.
- `runningSum` gives every row, in the order of `orderBy`, with `cumulative<Field>`: the sum of the amounts known up to
  it in its currency.

A sum of costs or gains with one not known is not known (`Column.whole`).

What a total row or a running total holds is never added again (`Column.adds`). Each function answers its frame and how
many amounts of what it adds are empty. Pure.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Final, cast

from app.recipes.core.fields import (
    BadArg,
    Ident,
    Row,
    amounts,
    comparable,
    field_of,
    group_field,
    ident,
    key_of,
    short,
    two_days,
)
from app.recipes.core.frames import Cell, Column, Frame

__all__ = ["append_total", "given_or", "group_by", "running_sum"]

IS_TOTAL: Final = "isTotal"


def group_by(frame: Frame, args: Mapping[str, object]) -> tuple[Frame, int]:
    named = args["key"]
    listed = isinstance(named, list)
    names = cast("list[str]", named if listed else [named])
    keys = list(
        dict.fromkeys(group_field(frame, name, ("key", i) if listed else ("key",)) for i, name in enumerate(names))
    )
    added = {one.at: one for i, name in enumerate(_sums(args, "sum")) for one in [amounts(frame, name, ("sum", i))]}
    for one in added.values():
        if one.at in keys:
            raise BadArg(one.key, f'"{short(one.column.name)}" is in "key" too')
    beside = list(dict.fromkeys(at for one in added.values() for at in one.beside if at not in keys))
    currencies = {one.currency for one in added.values() if one.currency is not None}
    apart = [*keys, *(at for at in beside if at in currencies)]
    groups: dict[tuple[Ident, ...], list[Row]] = {}
    for row in frame.rows:
        groups.setdefault(tuple(ident(row[at]) for at in apart), []).append(row)
    first = [*keys, *beside]

    def of(rows: list[Row]) -> list[Cell]:
        """What the group is of; the day is its amounts', which a row with no amount may not have."""
        days = {one.day: one.the_day(rows) for one in added.values() if one.day in beside}
        return [days.get(at, rows[0][at]) for at in first]

    return (
        Frame(
            "rows",
            tuple(frame.columns[at] for at in (*first, *added)),
            tuple((*of(rows), *(one.sum(rows) for one in added.values())) for rows in groups.values()),
        ),
        sum(one.unknown(frame.rows) for one in added.values()),
    )


def append_total(frame: Frame, args: Mapping[str, object]) -> tuple[Frame, int]:
    one = amounts(frame, given_or(frame, args, "field", "actual"), ("field",))
    label = field_of(frame, given_or(frame, args, "labelField", "account"), ("labelField",))
    group = None if args.get("groupField") is None else group_field(frame, args["groupField"], ("groupField",))
    said = {one.at, *one.beside, *(() if group is None else (group,))}
    if label in said or frame.columns[label].type not in ("text", "account", None):
        name = short(frame.columns[label].name)
        raise BadArg(("labelField",), f'"{name}" has no place for the word of a total; name a column of text')
    if any(column.name == IS_TOTAL for column in frame.columns):
        raise BadArg((), f'the step it reads gives a column "{IS_TOTAL}" already')
    groups: dict[tuple[Ident, Ident], list[Row]] = {}
    for row in frame.rows:
        groups.setdefault((ident(None if group is None else row[group]), ident(one.currency_of(row))), []).append(row)
    word = args.get("label")
    totals: list[Row] = []
    for rows in groups.values():
        cells: list[Cell] = [rows[0][at] if at in said else None for at in range(len(frame.columns))]
        cells[one.at] = one.sum(rows)
        if one.day is not None:
            cells[one.day] = one.the_day(rows)
        cells[label] = "Total" if word is None else str(word)
        totals.append((*cells, True))
    count = args.get("count")
    shown = frame.rows[:count] if isinstance(count, int) else frame.rows
    # a total row has nothing in the other columns, so no column of the answer adds up to what it says
    columns = (
        *(replace(column, adds="totalled", total_column=IS_TOTAL, flow=None) for column in frame.columns),
        Column(IS_TOTAL, "bool"),
    )
    return Frame("rows", columns, (*((*row, False) for row in shown), *totals)), one.unknown(frame.rows)


def running_sum(frame: Frame, args: Mapping[str, object]) -> tuple[Frame, int]:
    added = {
        one.at: one for i, name in enumerate(_sums(args, "fields")) for one in [amounts(frame, name, ("fields", i))]
    }
    rows = frame.rows
    if args.get("orderBy") is not None:
        by = comparable(frame, args["orderBy"], ("orderBy",))
        rows = tuple(sorted(rows, key=lambda row: key_of(frame.columns[by], row[by])))
    names = {column.name for column in frame.columns}
    columns = list(frame.columns)
    for one in added.values():
        name = f"cumulative{one.column.name[:1].upper()}{one.column.name[1:]}"
        if name in names:
            raise BadArg(one.key, f'its running total is "{short(name)}", and there is a column of that name')
        names.add(name)
        columns.append(replace(one.column, name=name, adds="totalled", flow=None))
    so_far: dict[tuple[int, Ident], Cell] = {}
    days: dict[tuple[int, Ident], Cell] = {}
    out: list[Row] = []
    for row in rows:
        more: list[Cell] = []
        for one in added.values():
            of = one.at, ident(one.currency_of(row))
            day = one.day_of(row)
            if day is not None and days.setdefault(of, day) != day:
                raise two_days(one.column.name, one.key)
            so_far[of] = one.added((so_far[of], row[one.at]) if of in so_far else (row[one.at],))
            more.append(so_far[of])
        out.append((*row, *more))
    return Frame("rows", tuple(columns), tuple(out)), sum(one.unknown(rows) for one in added.values())


def given_or(frame: Frame, args: Mapping[str, object], key: str, default: str) -> object:
    """The column the argument `key` names, or v0.3's `default` when the frame has it: never a name nobody gave."""
    name = args.get(key)
    if name is None and all(column.name != default for column in frame.columns):
        raise BadArg((key,), f'name the column in "{key}"; the step it reads gives no "{default}"')
    return default if name is None else name


def _sums(args: Mapping[str, object], key: str) -> list[str]:
    return cast("list[str]", args[key])
