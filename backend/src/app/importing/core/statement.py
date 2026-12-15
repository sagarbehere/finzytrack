"""The import's statement check (A-import B.2 "The statement check", Part A "Finance meaning"; D1, D2, D5, D16;
ADR-0028; CAP-RECON-IMPORT-CHECK, its check half; L4-04; S1500). Pure: a source's read rows in, the verdict out.

It checks **the reading of the file**, never the ledger (whether the ledger agrees with the statement is
Reconciliation's): opening balance + the lines = closing balance. Nothing of it is written to the ledger, and **a break
is a warning, never a block** (D1). All amounts are exact `Decimal`.

**A Balance column** (`check_balance_column`; a rule's `columns.balance`): many bank files print, on each row, the
account's balance after that row.
- **The order:** the file's own, reversed when its dates descend (the first line's date after the last's), so the
  check always runs from the oldest line.
- **One day's consecutive rows are one group** (D5): a bank may list a day's rows in any order, so the balances between
  them prove nothing. A group agrees when the balance before it + the sum of its amounts equals one of its stated
  balances (`day_end`), and that balance is the day's end; otherwise the break names the day (`Break.day`), or the row
  when the day has one row (`Break.row`), with the file's last stated balance of the group (`stated`), the balance the
  lines give (`expected`) and `off_by = stated - expected` (negative: the file's balance is lower). The check then
  goes on **from the file's balance**, so a misread amount breaks at its own row and the next row agrees, and a line
  missing from the file (or one that could not be read, `Rejected`) breaks at the next read row.
- **Empty balance cells** are carried: a group with no stated balance is checked with the next group that has one.
- **A balance cell that is not an amount** is a break at its row with the reason (`Break.reason`), never a reason to
  reject the line; its cell is then carried as an empty one.
- **The opening** is the stated opening when the file gives one: a balance-only row (`NotTransaction` `no_amount` with
  its balance) before the first line; the first line is then checked against it (and a second balance-only row before
  the first line against the first, as any checkpoint). Otherwise it is worked out: the first
  stated balance - its own row's amount (and the amounts of the rows before it with empty cells), and those rows are
  reported "not checked (the opening is worked out from it)" (`NotChecked(row, OPENING)`). A balance-only row after
  the first line is a checkpoint like any stated balance (its amount is none).
- **The closing** is the last stated balance, `as_of` the date of its row (a balance-only row has no date: the date of
  the last line before it). **Rows after the last stated balance are not checked** (`AFTER_LAST_BALANCE`; S0282's red
  team RT-F6): no balance follows them.
- **The sign** (D2): the check runs in the file's own sign (each line's `statement_amount`, the balances as written
  times the rule's `balance_sign`, which the reader applied), so it holds whatever the rule's `sign`; the opening,
  closing and `lines_sum` are in that sign, and `closing_ledger_sign` is the closing after the rule's flip, which the
  window words as "you owe" or "in credit" on a Liabilities account. **"The wrong way round"** (`sign_reversed`): when
  every break is an arithmetic one and each is off by exactly twice its own lines' amount (-2 x their sum, not zero),
  the amounts and the balances count in opposite directions ("check the rule's sign"; or set `balance_sign: flip`).

**OFX's closing balance** (`check_ofx`; `LEDGERBAL`, D16; the owner's answer of 2026-12-12, "Closed day only if proven
(Recommended)", `design/inbox/answered/20261212-ofx-closing-balance-meaning.md`): one figure and the date of DTASOF
(`stated`), nothing to add up, so no break. It is shown **at the end of the day before `stated`** (`closed_day`) only
when the file proves that day closed: no line is dated on `stated`, no row was listed (a listed row's date is not
known) and the statement's list ends (DTEND) after `stated`. Otherwise it is the bank's figure at `stated` itself, with
`lines_on_day` (lines dated on `stated`, which may or may not be in it) and `lines_after` (lines dated after it, which
are not). One flip turns the lines and the closing together (the answer's case 2, option 1: stated). An unreadable
LEDGERBAL is a break with its reason; no LEDGERBAL is "no balance" (`no_balance`).

**`day_groups` and `day_end` are exported** (A-accounts JA-18): Reconcile's closing and its day-ends use the same
functions, owned here.

Stated limit: a worked-out opening comes from the first stated row's own amount, so when the first day has several
rows listed out of the bank's order, that opening can be off and the first day breaks (a warning; a file that states
its opening avoids it).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Final, Literal

from app.domain.parse import Unreadable
from app.importing.core.buckets import Line, NotTransaction, NotTransactionWhy, Rejected, RowOutcome

__all__ = [
    "AFTER_LAST_BALANCE",
    "OPENING",
    "Break",
    "NotChecked",
    "Statement",
    "check_balance_column",
    "check_ofx",
    "day_end",
    "day_groups",
    "no_balance",
]

type Source = Literal["balance_column", "ofx", "none"]
type NotCheckedWhy = Literal["opening", "after_last_balance"]

OPENING: Final[NotCheckedWhy] = "opening"
"""The opening is worked out from this row, so the row itself is not checked."""
AFTER_LAST_BALANCE: Final[NotCheckedWhy] = "after_last_balance"
"""No stated balance follows this row."""


@dataclass(frozen=True, slots=True)
class Break:
    """Where the file's balance and its lines disagree: a row (`row`, a day of one row or an unreadable balance cell)
    or a day (`day`, a day of several rows); `stated` the file's balance there, `expected` what the lines give,
    `off_by = stated - expected`; or `reason`, a balance cell that is not an amount (then no numbers)."""

    row: int | None
    day: date | None
    stated: Decimal | None
    expected: Decimal | None
    off_by: Decimal | None
    reason: Unreadable | None = None


@dataclass(frozen=True, slots=True)
class NotChecked:
    row: int
    why: NotCheckedWhy


@dataclass(frozen=True, slots=True)
class Statement:
    """The verdict (the module's docstring); `source` is the wire's `from`. The OFX fields (`closed_day`,
    `lines_on_day`, `lines_after`) are None on every other source."""

    source: Source
    opening: Decimal | None
    closing: Decimal | None
    as_of: date | None
    closing_ledger_sign: Decimal | None
    lines_sum: Decimal
    checked_rows: int
    breaks: tuple[Break, ...]
    not_checked: tuple[NotChecked, ...] = ()
    sign_reversed: bool = False
    closed_day: bool | None = None
    lines_on_day: int | None = None
    lines_after: int | None = None


def day_groups[T](items: Iterable[T], day: Callable[[T], date]) -> Iterator[list[T]]:
    """`items` cut into runs of consecutive items of one `day` (D5; JA-18)."""
    group: list[T] = []
    for item in items:
        if group and day(group[0]) != day(item):
            yield group
            group = []
        group.append(item)
    if group:
        yield group


def day_end(before: Decimal, amounts: Iterable[Decimal], stated: Iterable[Decimal]) -> Decimal | None:
    """The day's end balance when `before` + the day's `amounts` is one of its `stated` balances, else None (D5;
    JA-18)."""
    end = before + sum(amounts, Decimal(0))
    return end if end in set(stated) else None


def _lines(outcomes: Iterable[RowOutcome]) -> list[Line]:
    return [o for o in outcomes if isinstance(o, Line)]


def no_balance(outcomes: Sequence[RowOutcome]) -> Statement:
    """A source with nothing to check against: the lines' sum only."""
    return Statement(
        "none", None, None, None, None, sum((x.statement_amount for x in _lines(outcomes)), Decimal(0)), 0, ()
    )


# --- the Balance column -----------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Point:
    """A balance-only row in check order: a stated balance with no amount and no date."""

    row: int
    balance: Decimal


type _Item = Line | _Point


def _in_order(outcomes: Sequence[RowOutcome]) -> list[_Item]:
    """The lines and the balance-only rows, oldest first (the file's order, reversed when its dates descend)."""
    items: list[_Item] = []
    for o in outcomes:
        if isinstance(o, Line):
            items.append(o)
        elif isinstance(o, NotTransaction) and o.why is NotTransactionWhy.NO_AMOUNT and o.balance is not None:
            items.append(_Point(o.row, o.balance))
    lines = [i for i in items if isinstance(i, Line)]
    if lines and lines[0].date > lines[-1].date:
        items.reverse()
    return items


def _stated(item: _Item) -> Decimal | None:
    if isinstance(item, _Point):
        return item.balance
    return item.balance if isinstance(item.balance, Decimal) else None


def _groups(items: list[_Item]) -> Iterator[list[_Item]]:
    """Day groups of lines; a balance-only row is a group of its own (it has no date)."""
    run: list[Line] = []
    for item in [*items, None]:
        if isinstance(item, Line):
            run.append(item)
            continue
        for group in day_groups(run, lambda x: x.date):
            out: list[_Item] = [*group]
            yield out
        run = []
        if item is not None:
            yield [item]


def check_balance_column(outcomes: Sequence[RowOutcome], *, flip: bool) -> Statement:
    """A source whose rule maps a Balance column (the module's docstring); `flip`: the rule's `sign` flips amounts."""
    items = _in_order(outcomes)
    lines = [i for i in items if isinstance(i, Line)]
    lines_sum = sum((x.statement_amount for x in lines), Decimal(0))
    reasons = [(i, x) for i, x in enumerate(items) if isinstance(x, Line) and isinstance(x.balance, Unreadable)]
    if not any(_stated(i) is not None for i in items) and not reasons:
        return no_balance(outcomes)
    # each break keyed by its place in check order (an unreadable cell before its group's own break)
    found: list[tuple[int, int, Break]] = [(i, 0, Break(x.row, None, None, None, None, _reason(x))) for i, x in reasons]
    not_checked: list[NotChecked] = []
    opening, running, start = _opening(items, not_checked)
    pending: list[_Item] = []
    checked = 0
    last_date = next((x.date for x in reversed(items[:start]) if isinstance(x, Line)), None)
    closing, as_of = running, last_date  # the opening's own row, until a later stated balance
    twice = True
    position = start - 1
    for group in _groups(items[start:]):
        position += len(group)
        pending.extend(group)
        last_date = next((x.date for x in reversed(group) if isinstance(x, Line)), last_date)
        stated = [s for item in group if (s := _stated(item)) is not None]
        if not stated or running is None:
            continue
        amounts = [x.statement_amount for x in pending if isinstance(x, Line)]
        end = day_end(running, amounts, stated)
        if end is None:
            expected = running + sum(amounts, Decimal(0))
            several = sum(1 for x in group if isinstance(x, Line)) > 1
            off_by = stated[-1] - expected
            day = group[0].date if several and isinstance(group[0], Line) else None
            found.append((position, 1, Break(None if several else group[-1].row, day, stated[-1], expected, off_by)))
            twice = twice and sum(amounts, Decimal(0)) != 0 and off_by == -2 * sum(amounts, Decimal(0))
            end = stated[-1]
        checked += sum(1 for x in pending if isinstance(x, Line))
        pending = []
        running = end
        closing, as_of = end, last_date
    not_checked.extend(NotChecked(x.row, AFTER_LAST_BALANCE) for x in pending if isinstance(x, Line))
    breaks = tuple(b for _, _, b in sorted(found, key=lambda f: (f[0], f[1])))
    arithmetic = sum(1 for b in breaks if b.reason is None)
    return Statement(
        source="balance_column",
        opening=opening,
        closing=closing,
        as_of=as_of,
        closing_ledger_sign=None if closing is None else (-closing if flip else closing),
        lines_sum=lines_sum,
        checked_rows=checked,
        breaks=breaks,
        not_checked=tuple(not_checked),
        sign_reversed=arithmetic > 0 and arithmetic == len(breaks) and twice,
    )


def _reason(line: Line) -> Unreadable | None:
    return line.balance if isinstance(line.balance, Unreadable) else None


def _opening(items: list[_Item], not_checked: list[NotChecked]) -> tuple[Decimal | None, Decimal | None, int]:
    """The opening, the balance the check starts from and the item it starts at (the module's docstring, "The
    opening")."""
    for i, item in enumerate(items):
        balance = _stated(item)
        if balance is None:
            continue
        worked: list[Line] = [x for x in items[: i + 1] if isinstance(x, Line)]
        not_checked.extend(NotChecked(x.row, OPENING) for x in worked)
        return balance - sum((x.statement_amount for x in worked), Decimal(0)), balance, i + 1
    return None, None, len(items)


# --- OFX --------------------------------------------------------------------------------------------------------------


def check_ofx(
    outcomes: Sequence[RowOutcome],
    *,
    closing: Decimal | Unreadable | None,
    closing_ledger: Decimal | None,
    stated: date | None,
    end: date | Unreadable | None,
) -> Statement:
    """An OFX statement's closing (the module's docstring, "OFX's closing balance"): `closing` in the file's sign,
    `closing_ledger` after the flip, `stated` DTASOF's date, `end` DTEND's."""
    lines = _lines(outcomes)
    lines_sum = sum((x.statement_amount for x in lines), Decimal(0))
    if isinstance(closing, Unreadable):
        return Statement("ofx", None, None, None, None, lines_sum, 0, (Break(None, None, None, None, None, closing),))
    if closing is None or stated is None:
        return no_balance(outcomes)
    on_day = sum(1 for x in lines if x.date == stated)
    after = sum(1 for x in lines if x.date > stated)
    listed = any(isinstance(o, Rejected) for o in outcomes)
    proven = on_day == 0 and not listed and isinstance(end, date) and end > stated
    return Statement(
        source="ofx",
        opening=None,
        closing=closing,
        as_of=stated - timedelta(days=1) if proven else stated,
        closing_ledger_sign=closing_ledger,
        lines_sum=lines_sum,
        checked_rows=0,
        breaks=(),
        closed_day=proven,
        lines_on_day=on_day,
        lines_after=after,
    )
