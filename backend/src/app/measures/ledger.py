"""`balance` and `flow` by dimension: what a `ledger` step answers (B-core Part A "Finance meaning", B.4; ADR-0025 as
amended 2026-12-17; S2522, BC12a).

**The figures are the domain's** (`app.domain.balances`; ADR-0077). A `flow` is the exact sum of the postings of the
period (`per_commodity`); a `balance` is what each account holds itself at the end of a day, read off the engine's
running sums (`own_figures`, the figures `accounts.balances` gives), those of a row added exactly. Here only: which
accounts, which days, which row. The measure decides which of the two it is, never the account's kind, and no sign is
read from a kind: `negate` turns every amount of the step, because its author wrote so.

- **Accounts.** The filters hold together: one of `kinds`, `under` one of the names (or, with `self_only`, one of
  them), under none of `not_under`. Each account counted has its own postings once, a closed one's and a pending (`!`)
  transaction's too, so the rows add up to the whole. `by` `account` gives a row to each account, or to its ancestor
  `level` steps below the root (1 is a root's child; an account above that stays itself).
- **Closed accounts** (a `close` at any date): a balance says how much of each row they hold, and how many of them hold
  something. With `include_closed` off a closed account has no row, unless an open one counts in it, and
  `closed_left_out` is how many of those left out hold money; in any other row its money counts.
- **Days.** Every entry up to the step's end counts, or up to today with `exclude`. `scheduled` is the number of
  postings after today a balance counts; `excluded` the number of transactions after today left out of the days asked
  for; both of the accounts that have a row. A series that leaves them out ends today.
- **Series.** `every` gives each period of the range (`app.measures.periods`): a flow over its days, a balance at the
  end of its last day, the running sums read once for all of them. With no first day the range starts at the first
  posting of the accounts counted.
- **What adds up** its columns say (S2526): flows do; balances do for one day, which a series names in `period_to`.
- **Rows** come by period, account, kind and currency (the ledger's operating currencies first, in their order, then by
  code), at most `limit` of them (`cut`). A row whose amounts are all zero is left out, unless `keep_zeros`: then each
  group with a posting of its own in the range has one, in every period.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from itertools import islice
from typing import Final, Literal

from app.domain.accounts import KINDS
from app.domain.balances import HeldAt, PostingAmount, own_figures, per_commodity
from app.domain.dates import MONTHS
from app.domain.money import exact_sum, negated, plain
from app.measures.periods import Every, Period, split
from app.mirror.files import MirrorUnavailable
from app.mirror.listing import MeasuredAccounts
from app.mirror.reader import Reader

__all__ = [
    "MAX_PERIODS",
    "MEASURES",
    "Ask",
    "BadAsk",
    "Dimension",
    "Measure",
    "MeasuredColumn",
    "MeasuredRows",
    "NoReading",
    "measured",
]

type Measure = Literal["balance", "flow"]
type Dimension = Literal["account", "account_kind"]
MEASURES: Final[tuple[Measure, ...]] = ("balance", "flow")
MAX_PERIODS: Final = 1000
"""The most periods of one step: over two years of days, or 83 of months."""


@dataclass(frozen=True, slots=True)
class Ask:
    """What one step asks (the module's docstring); every date is given."""

    measures: tuple[Measure, ...]
    as_of: date
    end: date
    """A flow's last day."""
    start: date | None = None
    by: tuple[Dimension, ...] = ()
    level: int | None = None
    every: Every | None = None
    kinds: tuple[str, ...] | None = None
    under: tuple[str, ...] | None = None
    not_under: tuple[str, ...] = ()
    self_only: bool = False
    include_closed: bool = True
    exclude: bool = False
    negate: bool = False
    keep_zeros: bool = False


@dataclass(frozen=True, slots=True)
class MeasuredColumn:
    name: str
    type: Literal["money", "text", "account", "date", "number"]
    currency_column: str | None = None
    day_column: str | None = None
    """For a balance in a series, the column with the day it is held on: balances of two days are never added."""
    additive: bool = True
    """False for a number whose sum means nothing: a year, a month, a count of accounts."""
    period: bool = False
    """Whether its cells say which period a row is of."""


@dataclass(frozen=True, slots=True)
class MeasuredRows:
    columns: tuple[MeasuredColumn, ...]
    rows: tuple[tuple[str | int | None, ...], ...]
    cut: bool
    scheduled: int
    excluded: int
    closed_left_out: int


class BadAsk(Exception):
    """The step asks what cannot be answered: `key` names the part of `Ask`, `at` its entry; `unknown` is a name the
    ledger has no account of, else `why` says it in our words."""

    def __init__(self, key: str, at: int | None = None, unknown: str | None = None, why: str = "") -> None:
        super().__init__(why or key)
        self.key = key
        self.at = at
        self.unknown = unknown
        self.why = why


class NoReading(Exception):
    """The mirror could not be read."""

    def __init__(self, read: MirrorUnavailable) -> None:
        super().__init__(read.reason)
        self.read = read


type Group = tuple[str | None, str | None, str]
"""A row's account, kind and commodity, the first two only when asked for."""
type Balances = Mapping[Group, tuple[Decimal, Decimal, int]]
"""By group: what it holds, what closed accounts hold of it, and how many of them hold something."""


def measured(
    ask: Ask,
    accounts: MeasuredAccounts,
    reader: Reader,
    operating: Sequence[str],
    today: date,
    limit: int,
    tick: Callable[[], None],
) -> MeasuredRows:
    """The step's answer on `reader`'s generation, whose accounts are `accounts`. `tick` is called while the
    balances are read and before each period's are worked out, and may raise to end it."""
    if "flow" in ask.measures and ask.start is not None and ask.start > ask.end:
        raise BadAsk("start", why="the first day is after the last one")
    if ask.every is not None and ask.start is not None and ask.start > _last(ask):
        raise BadAsk("start", why="the first day is after the last one")
    chosen = _chosen(ask, accounts)
    rows = _Rows(ask, accounts, chosen, reader, operating, today, tick)
    periods = rows.periods()
    found, cut = rows.rows(periods, limit)
    scheduled, excluded = rows.after_today(periods)
    return MeasuredRows(_columns(ask), tuple(found), cut, scheduled, excluded, len(rows.closed_left_out))


def _last(ask: Ask) -> date:
    """The last day of a series: a flow's, or a balance's (a step of both has one last day)."""
    return ask.end if "flow" in ask.measures else ask.as_of


def _chosen(ask: Ask, accounts: MeasuredAccounts) -> list[str]:
    """The accounts the step counts, by name."""
    for key, names in (("under", ask.under or ()), ("not_under", ask.not_under)):
        for i, name in enumerate(names):
            if name not in accounts.parent:
                raise BadAsk(key, i, unknown=name)
    under, not_under = set(ask.under or ()), set(ask.not_under)

    def counts(name: str) -> bool:
        line = set(_line(name, accounts.parent))
        if ask.kinds is not None and accounts.kinds.get(name) not in ask.kinds:
            return False
        if ask.under is not None and not (name in under if ask.self_only else under & line):
            return False
        return not not_under & line

    return [name for name in sorted(accounts.parent) if counts(name)]


def _line(name: str, parent: Mapping[str, str | None]) -> list[str]:
    """`name` and every account above it, the root last."""
    line = [name]
    while (up := parent.get(line[-1])) is not None:
        line.append(up)
    return line


class _Rows:
    def __init__(
        self,
        ask: Ask,
        accounts: MeasuredAccounts,
        chosen: Sequence[str],
        reader: Reader,
        operating: Sequence[str],
        today: date,
        tick: Callable[[], None],
    ) -> None:
        self.ask = ask
        self.accounts = accounts
        self.chosen = chosen
        self.reader = reader
        self.today = today
        self.tick = tick
        self.rank = {code: n for n, code in reversed(list(enumerate(operating)))}
        self.shown = {name: self._row_of(name) for name in chosen}
        counted = [name for name in chosen if name not in accounts.closed]
        open_rows = {self.shown[name][0] for name in counted}
        self.hidden = {
            row
            for row, _ in self.shown.values()
            if not ask.include_closed and row in accounts.closed and row not in open_rows
        }
        self.closed_left_out: set[str] = set()
        """The closed accounts whose money no row shows, because the step asked for none of theirs."""
        wanted = set(chosen)
        self.needed = sorted(wanted | {name for name, up in accounts.parent.items() if up in wanted})
        """The accounts whose running sums the balances are made from: a parent's own is its sum less its children's."""

    def _row_of(self, name: str) -> tuple[str | None, str | None]:
        account = kind = None
        if "account" in self.ask.by:
            line = _line(name, self.accounts.parent)
            level = self.ask.level
            account = name if level is None or len(line) <= level + 1 else line[-(level + 1)]
        if "account_kind" in self.ask.by:
            kind = self.accounts.kinds.get(name)
        return account, kind

    def periods(self) -> list[Period | None]:
        """The periods of a series, or one None for a step without `every`; none when nothing was ever posted."""
        if self.ask.every is None:
            return [None]
        start = self.ask.start
        if start is None:
            names = set(self.chosen)
            first = min((day for (name, _), day in self.accounts.first.items() if name in names), default=None)
            if first is None:
                return []
            start = date.fromisoformat(first)
        last = min(_last(self.ask), self.today) if self.ask.exclude else _last(self.ask)
        found = list(islice(split(start, last, self.ask.every), MAX_PERIODS + 1))
        if len(found) > MAX_PERIODS:
            why = f'its dates hold more than {MAX_PERIODS} periods; ask for fewer days or a longer "every"'
            raise BadAsk("every", why=why)
        return list(found)

    def rows(self, periods: Sequence[Period | None], limit: int) -> tuple[list[tuple[str | int | None, ...]], bool]:
        """At most `limit` rows, and whether there are more; past them the balances are still looked through for what
        closed accounts hold that no row shows."""
        flows = self._flows(periods)
        kept: set[Group] = {group for cells in flows for group in cells} if self.ask.keep_zeros else set()
        if self.ask.keep_zeros and "balance" in self.ask.measures and periods:
            kept |= self._posted_by(self._balance_day(periods[-1]))
        out: list[tuple[str | int | None, ...]] = []
        left = iter(zip(periods, flows, strict=True))

        def add(balances: Balances) -> bool:
            """The next period's rows, up to one past the limit; whether the periods after it are wanted."""
            period, flow = next(left)
            for group in sorted({*flow, *balances, *kept}, key=self._place) if len(out) <= limit else ():
                cells = self._cells(flow.get(group), balances.get(group))
                if self.ask.keep_zeros or any(isinstance(cell, Decimal) and cell != 0 for cell in cells):
                    out.append((*self._labels(period, group), *(self._written(cell) for cell in cells)))
                    if len(out) > limit:
                        break
            return len(out) <= limit or bool(self.hidden)

        if "balance" in self.ask.measures and periods:
            self._balances(periods, add)
        else:
            all(add({}) for _ in periods)
        return out[:limit], len(out) > limit

    def _place(self, group: Group) -> tuple[str, int, int, str]:
        account, kind, code = group
        place = next((n for n, one in enumerate(KINDS) if one == kind), len(KINDS))
        return account or "", place, self.rank.get(code, len(self.rank)), code

    # -- the figures --------------------------------------------------------------------------------------------------

    def _flows(self, periods: Sequence[Period | None]) -> list[dict[Group, Decimal]]:
        """Each period's flow by group; nothing for a step without one."""
        if "flow" not in self.ask.measures:
            return [{} for _ in periods]
        start = date.min if self.ask.start is None else self.ask.start
        end = min(self.ask.end, self.today) if self.ask.exclude else self.ask.end
        found = self.reader.dated_amounts(self.chosen, start.isoformat(), end.isoformat())
        if isinstance(found, MirrorUnavailable):
            raise NoReading(found)
        starts = [p.first.isoformat() for p in periods if p is not None]
        postings: list[dict[tuple[str | None, str | None], list[PostingAmount]]] = [{} for _ in periods]
        unshown: dict[tuple[str, int], list[PostingAmount]] = {}
        for one in found:
            amount = PostingAmount(one.account, one.commodity, one.amount)
            row = self.shown[one.account]
            at = bisect_right(starts, one.date) - 1 if starts else 0
            if row[0] in self.hidden:
                unshown.setdefault((one.account, at), []).append(amount)
            else:
                postings[at].setdefault(row, []).append(amount)
        for (name, _), amounts in unshown.items():
            if any(total != 0 for _, total in per_commodity(amounts)):
                self.closed_left_out.add(name)
        return [
            {(*row, code): total for row, amounts in cells.items() for code, total in per_commodity(amounts)}
            for cells in postings
        ]

    def _balance_day(self, period: Period | None) -> date:
        if period is not None:
            return period.last
        return min(self.ask.as_of, self.today) if self.ask.exclude else self.ask.as_of

    def _balances(self, periods: Sequence[Period | None], add: Callable[[Balances], bool]) -> None:
        """Gives `add`, for each period, what each group holds at the end of its day, what closed accounts hold of it,
        and how many of them hold something, until it answers False. The running sums are read once, a period's at a
        time."""
        days = [self._balance_day(period).isoformat() for period in periods]
        left = iter(days)
        held: dict[str, dict[str, HeldAt]] = {}

        def each(changed: Mapping[tuple[str, str], HeldAt]) -> bool:
            self.tick()
            for (name, code), one in changed.items():
                held.setdefault(name, {})[code] = one
            try:
                return add(self._held_by({name: tuple(sums.values()) for name, sums in held.items()}, next(left)))
            except MemoryError as e:  # our own work, never taken by the read around it for a mirror it cannot read
                msg = "no memory for a period's balances"
                raise RuntimeError(msg) from e

        if (failed := self.reader.held_over(self.needed, days, each, self.tick)) is not None:
            raise NoReading(failed)

    def _held_by(self, held: Mapping[str, Sequence[HeldAt]], day: str) -> dict[Group, tuple[Decimal, Decimal, int]]:
        terms: dict[Group, list[Decimal]] = {}
        closed: dict[Group, list[Decimal]] = {}
        for name, figures in own_figures(self.chosen, "balance", held, self.accounts.parent).items():
            row = self.shown[name]
            for code, units in figures.items():
                if self.accounts.first.get((name, code), "9999-99-99") > day:
                    continue  # only accounts below it have a posting in this commodity by then
                if row[0] in self.hidden:
                    if units != 0:
                        self.closed_left_out.add(name)
                    continue
                terms.setdefault((*row, code), []).append(units)
                if name in self.accounts.closed and units != 0:
                    closed.setdefault((*row, code), []).append(units)
        return {
            group: (exact_sum(units), exact_sum(closed.get(group, ())), len(closed.get(group, ())))
            for group, units in terms.items()
        }

    def _posted_by(self, day: date) -> set[Group]:
        """The groups with a posting of their own on or before `day`."""
        last = day.isoformat()
        return {
            (*self.shown[name], code)
            for (name, code), first in self.accounts.first.items()
            if first <= last and name in self.shown and self.shown[name][0] not in self.hidden
        }

    def after_today(self, periods: Sequence[Period | None]) -> tuple[int, int]:
        """The postings after today a balance counts, and the transactions after today the step leaves out: those of a
        flow's days and those up to a balance's, each once."""
        if self.ask.exclude:
            up_to = max(self.today, self.ask.as_of) if "balance" in self.ask.measures else self.today
            left_out = self._counts(self.today, up_to)[1]
            if "flow" in self.ask.measures:
                left_out += self._counts(up_to, self.ask.end, self.ask.start)[1]
            return 0, left_out
        if "balance" not in self.ask.measures or not periods:
            return 0, 0
        return self._counts(self.today, self.ask.as_of)[0], 0

    def _counts(self, after: date, end: date, start: date | None = None) -> tuple[int, int]:
        """The postings and the transactions dated after `after` (and not before `start`), up to `end`."""
        if end <= after:  # so there is a day after `after`, also at the calendar's end
            return 0, 0
        first = max(after + timedelta(days=1), start or date.min)
        shown = [name for name in self.chosen if self.shown[name][0] not in self.hidden]
        found = self.reader.dated_counts(shown, first.isoformat(), end.isoformat())
        if isinstance(found, MirrorUnavailable):
            raise NoReading(found)
        return found

    # -- a row's cells ------------------------------------------------------------------------------------------------

    def _cells(self, flow: Decimal | None, balance: tuple[Decimal, Decimal, int] | None) -> list[Decimal | int]:
        cells: list[Decimal | int] = []
        for measure in self.ask.measures:
            if measure == "flow":
                cells.append(Decimal(0) if flow is None else flow)
            else:
                cells += (Decimal(0), Decimal(0), 0) if balance is None else balance
        return cells

    def _written(self, cell: Decimal | int) -> str | int:
        if isinstance(cell, int):
            return cell
        return plain(negated(cell) if self.ask.negate else cell)

    def _labels(self, period: Period | None, group: Group) -> list[str | int | None]:
        account, kind, code = group
        out: list[str | int | None] = []
        if period is not None:
            out += [period.key, period.first.isoformat(), period.last.isoformat(), period.year]
            if self.ask.every in ("month", "quarter"):
                out.append(period.month)
            if self.ask.every == "month" and period.month is not None:
                out.append(MONTHS[period.month - 1])
        out += [account] if "account" in self.ask.by else []
        out += [kind] if "account_kind" in self.ask.by else []
        return [*out, code]


def _columns(ask: Ask) -> tuple[MeasuredColumn, ...]:
    out: list[MeasuredColumn] = []
    if ask.every is not None:
        out += [
            MeasuredColumn("period", "text", period=True),
            MeasuredColumn("period_from", "date", period=True),
            MeasuredColumn("period_to", "date", period=True),
            MeasuredColumn("period_year", "number", additive=False, period=True),
        ]
        if ask.every in ("month", "quarter"):
            out.append(MeasuredColumn("period_month", "number", additive=False, period=True))
        if ask.every == "month":
            out.append(MeasuredColumn("period_month_name", "text", period=True))
    out += [MeasuredColumn("account", "account")] if "account" in ask.by else []
    out += [MeasuredColumn("account_kind", "text")] if "account_kind" in ask.by else []
    out.append(MeasuredColumn("currency", "text"))
    for measure in ask.measures:
        if measure == "flow":
            out.append(MeasuredColumn("flow", "money", "currency"))
            continue
        day = None if ask.every is None else "period_to"  # without a series every row is of the one day
        out += [MeasuredColumn(name, "money", "currency", day) for name in ("balance", "closed_included")]
        out.append(MeasuredColumn("closed_accounts", "number", additive=False))  # one of two currencies is in two rows
    return tuple(out)
