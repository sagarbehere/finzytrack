"""`balance`, `flow`, `value`, `cost` and `unrealized_gain` by dimension: what a `ledger` step answers (B-core Part A
"Finance meaning", B.4; ADR-0025 as amended 2026-12-17; S2522, BC12a; by a transaction's facts and metadata S2533,
BC12e; what holdings are worth S2532, BC13).

**The figures are the domain's** (`app.domain.balances`; ADR-0077). A `flow` is the exact sum of the postings of the
period (`per_commodity`); a `balance` is what each account holds itself at the end of a day, read off the engine's
running sums (`own_figures`, the figures `accounts.balances` gives), those of a row added exactly. What holdings are
worth, cost and gained is `app.domain.investments.valuation`'s, its totals too; money is worth its balance. Here only:
which accounts, which days, which row. The measure decides which it is, never the account's kind, and no sign is read
from a kind: `negate` turns every amount of the step, because its author wrote so.

- **Accounts.** The filters hold together: one of `kinds`, `under` one of the names (or, with `self_only`, one of
  them), under none of `not_under`. Each account counted has its own postings once, a closed one's and a pending (`!`)
  transaction's too, so the rows add up to the whole. `by` `account` gives a row to each account, or to its ancestor
  `level` steps below the root (1 is a root's child; an account above that stays itself). `account_meta` takes the
  accounts whose own `open` says so (`app.measures.facts`).
- **Held on a day** (`HELD`): `value`, `cost` and `unrealized_gain` take accounts, days, closed accounts and metadata as
  a balance does, and a row's currency is the one they are in: a holding valued in EUR and paid in USD has a row in
  each. An empty cell is a figure not known, or none in that currency; it is never 0. `unpriced` names what has neither
  a price nor a known cost and `at_cost` counts the holdings valued at cost, each on the last day that has any.
- **Facts** (S2533). A flow counts the postings that meet all of `where`, and goes by their transaction's payee, by its
  tags and by the metadata keys of `keys`; a posting that does not say has a row of its own, its cell empty, and what
  reads the same in its column is one row. A posting
  with two tags counts whole under each, so no amount by `tag` is ever added (`adds` `repeated`; the owner,
  2026-12-31: "For 2, I want A"), and `where`'s `tag` picks postings, not rows: their other tags have rows too (the
  owner, 2027-01-01: "1. B"). A balance is an account's, so it goes by the keys of the account's own `open`.
- **Closed accounts** (a `close` at any date): a balance says how much of each row they hold, and how many of them hold
  something. With `include_closed` off a closed account has no row, unless an open one counts in it, and
  `closed_left_out` is how many of those left out hold money, or had a flow in a row they would have had; in any other
  row its money counts.
- **Days.** Every entry up to the step's end counts, or up to today with `exclude`. `scheduled` is the number of
  postings after today a balance counts; `excluded` the number of transactions after today left out of the days asked
  for; both of the accounts that have a row, and of what `where` takes. A series that leaves them out ends today.
- **Series.** `every` gives each period of the range (`app.measures.periods`): a flow over its days, a balance at the
  end of its last day, the running sums read once for all of them. With no first day the range starts at the first
  posting of the accounts counted.
- **What adds up** its columns say (S2526): flows do; balances do for one day, which a series names in `period_to`.
- **Rows** come by period, account, kind, payee, tag, the keys as asked (nothing last) and currency (the ledger's
  operating currencies first, in their order, then by code), at most `limit` of them (`cut`). A row whose amounts are
  all zero is left out, unless `keep_zeros`: then each group with a posting of its own in the range has one, in every
  period.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from heapq import merge
from itertools import batched, islice
from typing import Final, Literal

from app.domain.accounts import KINDS
from app.domain.balances import HeldAt, PostingAmount, own_figures, per_commodity
from app.domain.currency_order import currency_order
from app.domain.dates import MONTHS
from app.domain.investments.valuation import Part, Worth, money, nothing, totals
from app.domain.money import exact_sum, negated, plain
from app.measures.facts import Fact, FactType, MetaIs, Shown, Where, fact_of, meets, named, nearest, shown, type_of
from app.measures.holdings import HeldOn, Market, NoReading
from app.measures.periods import Every, Period, split
from app.mirror.files import MirrorUnavailable
from app.mirror.listing import DatedAmount, Facts, MeasuredAccounts, MetaValue, TxnFilter
from app.mirror.reader import Reader

__all__ = [
    "HELD",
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

type Measure = Literal["balance", "flow", "value", "cost", "unrealized_gain"]
type Dimension = Literal["account", "account_kind", "payee", "tag"]
MEASURES: Final[tuple[Measure, ...]] = ("balance", "flow", "value", "cost", "unrealized_gain")
HELD: Final[tuple[Measure, ...]] = ("balance", "value", "cost", "unrealized_gain")
"""The measures of a day, not of a period."""
VALUED: Final = HELD[1:]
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
    keys: tuple[str, ...] = ()
    """The metadata keys the rows go by, after `by`."""
    level: int | None = None
    every: Every | None = None
    kinds: tuple[str, ...] | None = None
    under: tuple[str, ...] | None = None
    not_under: tuple[str, ...] = ()
    self_only: bool = False
    include_closed: bool = True
    account_meta: tuple[MetaIs, ...] = ()
    where: Where | None = None
    exclude: bool = False
    negate: bool = False
    keep_zeros: bool = False

    @property
    def held(self) -> bool:
        """Whether a measure is of a day."""
        return any(one in HELD for one in self.measures)

    @property
    def valued(self) -> bool:
        """Whether a measure is what holdings are worth, cost or gained."""
        return any(one in VALUED for one in self.measures)


@dataclass(frozen=True, slots=True)
class MeasuredColumn:
    name: str
    type: Literal["money", "text", "account", "date", "number", "percent", "bool"] | None
    """None for a metadata key nobody stated and no row has."""
    currency_column: str | None = None
    day_column: str | None = None
    """For a balance in a series, the column with the day it is held on: balances of two days are never added."""
    adds: Literal["yes", "never", "repeated"] = "yes"
    """`never`, a number whose sum means nothing: a year, a month, a count of accounts; `repeated`, an amount that
    counts one posting in several rows."""
    period: bool = False
    """Whether its cells say which period a row is of."""
    whole: bool = False
    """Whether a sum with an empty amount in it is not known either: a cost's and a gain's."""


@dataclass(frozen=True, slots=True)
class MeasuredRows:
    columns: tuple[MeasuredColumn, ...]
    rows: tuple[Line, ...]
    cut: bool
    scheduled: int
    excluded: int
    closed_left_out: int
    unpriced: tuple[date, tuple[str, ...]] | None = None
    """The commodities shown in themselves for want of a price and a cost, and the last day it is so."""
    at_cost: tuple[date, int] | None = None
    """How many holdings are valued at cost, and the last day it is so."""
    elsewhere: tuple[date, int, tuple[tuple[str, str, str], ...]] | None = None
    """How many holdings are valued in another currency than the one paid, for want of a price in it, each commodity
    with the two, by name; and the last day it is so."""


class BadAsk(Exception):
    """The step asks what cannot be answered: `key` names the part of `Ask`, `at` its entry; `unknown` is a name the
    ledger has no account of, else `why` says it in our words."""

    def __init__(self, key: str, at: int | None = None, unknown: str | None = None, why: str = "") -> None:
        super().__init__(why or key)
        self.key = key
        self.at = at
        self.unknown = unknown
        self.why = why


type Raw = tuple[str | None, str | None, tuple[Fact, ...]]
"""An account, a kind and facts (payee, tag, then the keys), each only when asked for."""
type Head = tuple[str | None, str | None, tuple[Shown, ...]]
"""`Raw` as its row shows it: what reads the same is one row."""
type Group = tuple[str | None, str | None, tuple[Shown, ...], str]
"""`Head` and the row's commodity."""
type Kinds = tuple[FactType | None, ...]
"""The type of each fact's column."""
type Line = tuple[str | int | bool | Decimal | None, ...]
SORTED_AT_ONCE: Final = 20_000
LOOK_EVERY: Final = 1_000
"""The most postings or rows worked on between two looks at the stop."""
type Balances = Mapping[Group, tuple[Decimal, Decimal, int]]
"""By group: what it holds, what closed accounts hold of it, and how many of them hold something."""
type Holding = tuple[str, str]
"""An account and a commodity it holds."""
type Worths = Mapping[Group, Worth]
type Heads = Mapping[Head, Sequence[Part]]
"""What the accounts of each row hold."""


def measured(
    ask: Ask,
    accounts: MeasuredAccounts,
    reader: Reader,
    operating: Sequence[str],
    today: date,
    limit: int,
    tick: Callable[[], None],
    market: Market | None = None,
) -> MeasuredRows:
    """The step's answer on `reader`'s generation, whose accounts are `accounts`; `market`, what the steps of one run
    share of its prices. `tick` is called all along, at least
    once for `LOOK_EVERY` postings, groups or rows, and may raise to end it."""
    if "flow" in ask.measures and ask.start is not None and ask.start > ask.end:
        raise BadAsk("start", why="the first day is after the last one")
    if ask.every is not None and ask.start is not None and ask.start > _last(ask):
        raise BadAsk("start", why="the first day is after the last one")
    opens = _opens(ask, reader)
    chosen = _chosen(ask, accounts, opens)
    market = market or Market(reader, operating, today)
    rows = _Rows(ask, accounts, chosen, opens, reader, market, operating, today, tick)
    periods = rows.periods()
    found, cut = rows.rows(periods, limit)
    scheduled, excluded = rows.after_today(periods)
    lines = tuple((*_labels(ask, period, group), *figures) for period, group, figures in found)
    return MeasuredRows(
        _columns(ask, rows.kinds), lines, cut, scheduled, excluded, len(rows.closed_left_out),
        None if rows.unpriced is None else (rows.unpriced[0], tuple(sorted(rows.unpriced[1]))),
        None if rows.at_cost is None else (rows.at_cost[0], len(rows.at_cost[1])),
        None if rows.elsewhere is None else _named_elsewhere(*rows.elsewhere),
    )  # fmt: skip


type Opens = Mapping[str, Mapping[str, MetaValue]]
"""For each metadata key the step names, what each account's own `open` says of it."""


def _opens(ask: Ask, reader: Reader) -> Opens:
    where = () if ask.where is None else ask.where.meta
    keys = list(dict.fromkeys((*ask.keys, *(one.key for one in (*ask.account_meta, *where)))))
    if not keys:
        return {}
    found = reader.open_meta([named(key) for key in keys])
    if isinstance(found, MirrorUnavailable):
        raise NoReading(found)
    return dict(zip(keys, found, strict=True))


def _last(ask: Ask) -> date:
    """The last day of a series: a flow's, or a balance's (a step of both has one last day)."""
    return ask.end if "flow" in ask.measures else ask.as_of


def _chosen(ask: Ask, accounts: MeasuredAccounts, opens: Opens) -> list[str]:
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
        if not all(meets(one, opens[one.key].get(name), ask.as_of) for one in ask.account_meta):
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
        opens: Opens,
        reader: Reader,
        market: Market,
        operating: Sequence[str],
        today: date,
        tick: Callable[[], None],
    ) -> None:
        self.ask = ask
        self.market = market
        self.accounts = accounts
        self.chosen = chosen
        self.opens = opens
        self.reader = reader
        self.today = today
        self.tick = tick
        self.currency_place = currency_order(operating)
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
        self.where = Where() if ask.where is None else ask.where
        self.only = TxnFilter(
            payee_contains=self.where.payee_contains,
            narration_contains=self.where.narration_contains,
            tag=self.where.tag,
            link=self.where.link,
        )
        self.asked = tuple(dict.fromkeys((*ask.keys, *(one.key for one in self.where.meta))))
        """The keys read of each posting."""
        self.kinds: Kinds = ("text",) * len(_facts(ask)) + (None,) * len(ask.keys)
        self.held: dict[str, Head] = {}
        """The row of each account a balance counts, for those with a row and a posting by its last day."""
        self.holdings: HeldOn | None = None
        self.waiting: _Waiting | None = None
        self.unpriced: tuple[date, set[str]] | None = None
        self.at_cost: tuple[date, set[tuple[str, str]]] | None = None
        self.elsewhere: tuple[date, list[Part]] | None = None
        self.costs_alone = not {"value", "unrealized_gain"} & set(ask.measures)
        self.worked = 0

    def _row_of(self, name: str) -> tuple[str | None, str | None]:
        account = kind = None
        if "account" in self.ask.by:
            line = _line(name, self.accounts.parent)
            level = self.ask.level
            account = name if level is None or len(line) <= level + 1 else line[-(level + 1)]
        if "account_kind" in self.ask.by:
            kind = self.accounts.kinds.get(name)
        return account, kind

    def _look(self) -> None:
        self.worked += 1
        if self.worked % LOOK_EVERY == 0:
            self.tick()

    def _kinds(self, heads: Iterable[Raw]) -> Kinds:
        """The types of the facts' columns, for rows of `heads`."""
        before = len(_facts(self.ask))
        said: list[set[Fact]] = [set() for _ in self.ask.keys]
        for _, _, facts in heads:
            self._look()
            for values, fact in zip(said, facts[before:], strict=True):
                values.add(fact)
        keys: Kinds = tuple(type_of(key, one) for key, one in zip(self.ask.keys, said, strict=True))
        return (*self.kinds[:before], *keys)

    def _held_in(self, name: str) -> Raw:
        """The row of what `name` holds: its account's, and what its own `open` says."""
        return (*self.shown[name], tuple(fact_of(self.opens[key].get(name)) for key in self.ask.keys))

    def _flows_in(self, one: DatedAmount) -> list[Raw]:
        """The rows the posting counts in: one, or one for each of its tags; none when it does not meet `where`."""
        said = {
            key: nearest(found, one.account, self.opens[key]) for key, found in zip(self.asked, one.meta, strict=True)
        }
        if not all(meets(asked, said[asked.key], self.ask.as_of) for asked in self.where.meta):
            return []
        payee: tuple[Fact, ...] = ()
        if "payee" in self.ask.by:
            payee = (None if one.payee is None else ("text", one.payee),)
        keys = tuple(fact_of(said[key]) for key in self.ask.keys)
        if "tag" not in self.ask.by:
            return [(*self.shown[one.account], (*payee, *keys))]
        tags: list[Fact] = [("text", tag) for tag in one.tags] or [None]
        return [(*self.shown[one.account], (*payee, tag, *keys)) for tag in tags]

    def _dated(self, names: Sequence[str], first: date, last: date, *, facts: bool) -> Sequence[DatedAmount]:
        """The postings of `names` that the transaction's part of `where` takes, with what `_flows_in` reads."""
        by = self.ask.by if facts else ()
        wanted = Facts("payee" in by, "tag" in by, tuple(named(key) for key in self.asked))
        found = self.reader.dated_amounts(names, first.isoformat(), last.isoformat(), self.only, wanted, self.tick)
        if isinstance(found, MirrorUnavailable):
            raise NoReading(found)
        return found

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

    def rows(self, periods: Sequence[Period | None], limit: int) -> tuple[list[Found], bool]:
        """At most `limit` rows, and whether there are more; past them the balances are still looked through for what
        closed accounts hold that no row shows."""
        flows = self._flows(periods)
        if self.ask.held and periods:
            self._hold(self._balance_day(periods[-1]))
        kept: set[Group] = {group for cells in flows for group in cells} if self.ask.keep_zeros else set()
        if self.ask.keep_zeros and "balance" in self.ask.measures and periods:
            kept |= self._posted_by(self._balance_day(periods[-1]))
        worth: set[Group] = set()
        if self.ask.valued and periods:
            self.holdings = self._held_on(periods)
        out: list[Found] = []
        left = iter(zip(periods, flows, strict=True))

        zero = nothing()

        def add(balances: Balances, worths: Worths, empty: Collection[Group] = ()) -> bool:
            """The next period's rows, up to one past the limit; whether the periods after it are wanted. `empty`: the
            groups the holdings have nothing in and that are no 0 all the same."""
            self.tick()
            period, flow = next(left)
            spoken = [group for group, one in worths.items() if _speaks(self.ask, one)]
            for group in self._ordered({*flow, *balances, *spoken, *kept}) if len(out) <= limit else ():
                self._look()
                one = worths.get(group, None if group in empty else zero)
                cells = self._cells(flow.get(group), balances.get(group), one)
                if self.ask.keep_zeros or _unlike_zero(self.ask, cells, one):
                    out.append((period, group, tuple(self._written(cell) for cell in cells)))
                    if len(out) > limit:
                        break
            return len(out) <= limit or bool(self.hidden)

        turn = iter(flows)

        def no_zeros(balances: Balances, worths: Worths, heads: Heads) -> set[Group]:
            """Of the next period's groups with a flow or a balance and nothing of the holdings, those that are no 0."""
            groups = [group for group in (*next(turn), *balances) if group not in worths]
            unsaid = {head: _unsaid(heads.get(head, ())) for head in {group[:3] for group in groups}}
            return {group for group in groups if (codes := unsaid[group[:3]]) is None or group[3] in codes}

        if self.ask.valued and self.ask.keep_zeros and periods:
            waiting = self.waiting = _Waiting(self.ask, limit, no_zeros)
            self._balances(periods, waiting.take)
            last = self._balance_day(periods[-1])
            worth |= waiting.groups | {group for group in self._posted_by(last) if self.market.is_money(group[-1])}
            kept |= worth
            all(add(*figures, waiting.empty(n)) for n, figures in enumerate(waiting.figures))
        elif self.ask.held and periods:
            self._balances(periods, lambda b, w, heads: add(b, w, no_zeros(b, w, heads) if self.ask.valued else ()))
        else:
            all(add({}, {}) for _ in periods)
        return out[:limit], len(out) > limit

    def _ordered(self, groups: Iterable[Group]) -> Iterable[Group]:
        """`groups` in the rows' order, sorted a part at a time: one sort of a million looks at no stop for seconds."""
        parts = [sorted(part, key=self._place) for part in batched(groups, SORTED_AT_ONCE, strict=False)]
        return merge(*parts, key=self._place)

    def _place(self, group: Group) -> tuple[str, int, tuple[tuple[bool, Decimal, str], ...], tuple[int, str]]:
        self._look()
        account, kind, facts, code = group
        place = next((n for n, one in enumerate(KINDS) if one == kind), len(KINDS))
        by_fact = tuple(
            (one is None, one if isinstance(one, Decimal) else Decimal(0), "" if isinstance(one, Decimal) else str(one))
            for one in facts
        )
        return account or "", place, by_fact, self.currency_place(code)

    # -- the figures --------------------------------------------------------------------------------------------------

    def _flows(self, periods: Sequence[Period | None]) -> list[dict[Group, Decimal]]:
        """Each period's flow by group; nothing for a step without one. The columns' types are settled by every posting
        it counts in a row, also in one that comes to zero."""
        if "flow" not in self.ask.measures:
            return [{} for _ in periods]
        start = date.min if self.ask.start is None else self.ask.start
        end = min(self.ask.end, self.today) if self.ask.exclude else self.ask.end
        found = self._dated(self.chosen, start, end, facts=True)
        starts = [p.first.isoformat() for p in periods if p is not None]
        postings: list[dict[Raw, list[PostingAmount]]] = [{} for _ in periods]
        unshown: dict[tuple[str, int, Raw], list[PostingAmount]] = {}
        for one in found:
            self._look()
            amount = PostingAmount(one.account, one.commodity, one.amount)
            at = bisect_right(starts, one.date) - 1 if starts else 0
            for row in self._flows_in(one):
                if row[0] in self.hidden:
                    unshown.setdefault((one.account, at, row), []).append(amount)
                else:
                    postings[at].setdefault(row, []).append(amount)
        self.kinds = self._kinds(row for cells in postings for row in cells)
        would = self._kinds([*(row for _, _, row in unshown), *(row for cells in postings for row in cells)])
        left: dict[tuple[str, int, Head], list[PostingAmount]] = {}
        for (name, at, row), amounts in unshown.items():
            left.setdefault((name, at, _shown(would, row)), []).extend(amounts)
        for (name, _, _), amounts in left.items():
            if any(total != 0 for _, total in per_commodity(amounts)):
                self.closed_left_out.add(name)
        return [self._added(cells) for cells in postings]

    def _added(self, cells: Mapping[Raw, Sequence[PostingAmount]]) -> dict[Group, Decimal]:
        """One period's flow by group: the exact sum of all that reads the same."""
        rows: dict[Head, list[PostingAmount]] = {}
        for row, amounts in cells.items():
            self._look()
            rows.setdefault(_shown(self.kinds, row), []).extend(amounts)
        out: dict[Group, Decimal] = {}
        for row, amounts in rows.items():
            self._look()
            out |= {(*row, code): total for code, total in per_commodity(amounts)}
        return out

    def _balance_day(self, period: Period | None) -> date:
        if period is not None:
            return period.last
        return min(self.ask.as_of, self.today) if self.ask.exclude else self.ask.as_of

    def _hold(self, day: date) -> None:
        """Settles the row of each account the balances up to `day` count, and the columns' types by all of them."""
        last, chosen = day.isoformat(), set(self.chosen) - {n for n, row in self.shown.items() if row[0] in self.hidden}
        posted = {name for (name, _), first in self.accounts.first.items() if first <= last and name in chosen}
        raw = {name: self._held_in(name) for name in sorted(posted)}
        if self.ask.keys:
            self.kinds = self._kinds(raw.values())
        self.held = {name: _shown(self.kinds, head) for name, head in raw.items()}

    def _balances(self, periods: Sequence[Period | None], add: Callable[[Balances, Worths, Heads], bool]) -> None:
        """Gives `add`, for each period, what each group holds at the end of its day, what closed accounts hold of it,
        and how many of them hold something, and what it is worth, until it answers False. The running sums are read
        once, a period's at a time."""
        days = [self._balance_day(period).isoformat() for period in periods]
        left = iter(days)
        held: dict[str, dict[str, HeldAt]] = {}
        every = "balance" in self.ask.measures or bool(self.hidden)  # else a holding's units are its lots' alone

        def each(changed: Mapping[tuple[str, str], HeldAt]) -> bool:
            self.tick()
            for (name, code), one in changed.items():
                if every or self.market.is_money(code):
                    held.setdefault(name, {})[code] = one
            try:
                return add(*self._held_by({name: tuple(sums.values()) for name, sums in held.items()}, next(left)))
            except MemoryError as e:  # our own work, never taken by the read around it for a mirror it cannot read
                msg = "no memory for a period's balances"
                raise RuntimeError(msg) from e

        if (failed := self.reader.held_over(self.needed, days, each, self.tick)) is not None:
            raise NoReading(failed)

    def _held_by(self, held: Mapping[str, Sequence[HeldAt]], day: str) -> tuple[Balances, Worths, Heads]:
        parts: dict[Head, list[Part]] = {}
        terms: dict[Group, list[Decimal]] = {}
        closed: dict[Group, list[Decimal]] = {}
        for name, figures in own_figures(self.chosen, "balance", held, self.accounts.parent).items():
            for code, units in figures.items():
                if self.accounts.first.get((name, code), "9999-99-99") > day:
                    continue  # only accounts below it have a posting in this commodity by then
                if self.shown[name][0] in self.hidden:
                    if units != 0:
                        self.closed_left_out.add(name)
                    continue
                row = self.held[name]
                if self.ask.valued and self.market.is_money(code):
                    parts.setdefault(row, []).extend(money(name, code, units))
                terms.setdefault((*row, code), []).append(units)
                if name in self.accounts.closed and units != 0:
                    closed.setdefault((*row, code), []).append(units)
        worths: Worths = {}
        if self.holdings is not None:
            on = date.fromisoformat(day)
            holds = self.holdings.parts(on)
            for name, found in holds.items():
                parts.setdefault(self.held[name], []).extend(found)
                self._note(found, on)
            if self.waiting is not None:
                self.waiting.held([(self.held[part.account], part) for some in holds.values() for part in some])
            worths = self._worths(parts)
        if "balance" not in self.ask.measures:
            return {}, worths, parts
        return (
            {
                group: (exact_sum(units), exact_sum(closed.get(group, ())), len(closed.get(group, ())))
                for group, units in terms.items()
            },
            worths,
            parts,
        )

    def _worths(self, parts: Mapping[Head, Sequence[Part]]) -> dict[Group, Worth]:
        out: dict[Group, Worth] = {}
        for row, found in parts.items():
            self._look()
            out |= {(*row, currency): one for currency, one in totals(found).items()}
        return out

    def _held_on(self, periods: Sequence[Period | None]) -> HeldOn:
        """What the accounts with a row hold, other than money, for the periods' days."""
        last = self._balance_day(periods[-1])
        codes = {
            code
            for (name, code), first in self.accounts.first.items()
            if name in self.held and first <= last.isoformat() and not self.market.is_money(code)
        }
        return self.market.held(sorted(self.held), sorted(codes), last, self.tick, costs_alone=self.costs_alone)

    def _note(self, parts: Iterable[Part], day: date) -> None:
        """Keeps what the card says of holdings without a price."""
        if self.costs_alone:
            return
        for part in parts:
            if part.valued_at_cost:
                if self.at_cost is None or self.at_cost[0] != day:
                    self.at_cost = (day, set())
                self.at_cost[1].add((part.account, part.commodity))
            if part.unpriced:
                if self.unpriced is None or self.unpriced[0] != day:
                    self.unpriced = (day, set())
                self.unpriced[1].add(part.commodity)
            if part.elsewhere:
                if self.elsewhere is None or self.elsewhere[0] != day:
                    self.elsewhere = (day, [])
                self.elsewhere[1].append(part)

    def _posted_by(self, day: date) -> set[Group]:
        """The groups with a posting of their own on or before `day`."""
        last = day.isoformat()
        return {
            (*self.held[name], code)
            for (name, code), first in self.accounts.first.items()
            if first <= last and name in self.shown and self.shown[name][0] not in self.hidden
        }

    def after_today(self, periods: Sequence[Period | None]) -> tuple[int, int]:
        """The postings after today a balance counts, and the transactions after today the step leaves out: those of a
        flow's days and those up to a balance's, each once."""
        if self.ask.exclude:
            up_to = max(self.today, self.ask.as_of) if self.ask.held else self.today
            left_out = self._counts(self.today, up_to)[1]
            if "flow" in self.ask.measures:
                left_out += self._counts(up_to, self.ask.end, self.ask.start)[1]
            return 0, left_out
        if not self.ask.held or not periods:
            return 0, 0
        return self._counts(self.today, self.ask.as_of)[0], 0

    def _counts(self, after: date, end: date, start: date | None = None) -> tuple[int, int]:
        """The postings and the transactions dated after `after` (and not before `start`), up to `end`."""
        if end <= after:  # so there is a day after `after`, also at the calendar's end
            return 0, 0
        first = max(after + timedelta(days=1), start or date.min)
        names = [name for name in self.chosen if self.shown[name][0] not in self.hidden]
        if self.where.meta:
            taken: list[int] = []
            for one in self._dated(names, first, end, facts=False):
                self._look()
                if self._flows_in(one):
                    taken.append(one.transaction)
            return len(taken), len(set(taken))
        found = self.reader.dated_counts(names, first.isoformat(), end.isoformat(), self.only)
        if isinstance(found, MirrorUnavailable):
            raise NoReading(found)
        return found

    # -- a row's cells ------------------------------------------------------------------------------------------------

    def _cells(
        self, flow: Decimal | None, balance: tuple[Decimal, Decimal, int] | None, worth: Worth | None
    ) -> list[Cell]:
        cells: list[Cell] = []
        for measure in self.ask.measures:
            match measure:
                case "flow":
                    cells.append(Decimal(0) if flow is None else flow)
                case "balance":
                    cells += (Decimal(0), Decimal(0), 0) if balance is None else balance
                case "value":
                    if worth is None:
                        cells += (None,) * 5
                    else:
                        cells += (worth.value, worth.priced, worth.valued_at_cost, worth.valued_at_cost_count)
                        cells.append(worth.price_date)
                case "cost":
                    cells.append(None if worth is None else worth.cost)
                case "unrealized_gain":
                    cells.append(None if worth is None else worth.gain)
        return cells

    def _written(self, cell: Cell) -> str | int | None:
        if isinstance(cell, Decimal):
            return plain(negated(cell) if self.ask.negate else cell)
        return cell.isoformat() if isinstance(cell, date) else cell


type Cell = Decimal | int | date | None
type Figures = tuple[str | int | None, ...]
type Found = tuple[Period | None, Group, Figures]
"""A row as it is worked out."""


@dataclass(slots=True)
class _Waiting:
    """The figures of a step that keeps its zeros: which rows it has is known only after the last period, so they wait,
    for no more rows than are shown."""

    ask: Ask
    limit: int
    no_zeros: Callable[[Balances, Worths, Heads], set[Group]]
    figures: list[tuple[Balances, Worths]] = field(default_factory=list[tuple[Balances, Worths]])
    groups: set[Group] = field(default_factory=set[Group])
    """Those a measure of holdings says something of in any period."""
    holds: list[frozenset[Holding]] = field(default_factory=list[frozenset[Holding]])
    """What is held in each period, one set for as long as it stays the same."""
    ever: dict[Holding, set[Group]] = field(default_factory=dict[Holding, set[Group]])
    """The groups a holding was ever valued in; those it was paid in are there whenever it is held."""
    empties: list[set[Group]] = field(default_factory=list[set[Group]])
    rows: int = 0

    def held(self, parts: Iterable[tuple[Head, Part]]) -> None:
        """What is held, other than money, in the period `take` is called for next."""
        seen: set[Holding] = set()
        for head, part in parts:
            one = (part.account, part.commodity)
            seen.add(one)
            self.ever.setdefault(one, set()).add((*head, part.currency))
        now = frozenset(seen)
        self.holds.append(self.holds[-1] if self.holds and self.holds[-1] == now else now)

    def empty(self, period: int) -> set[Group]:
        """The groups of what is held in `period`, those of other periods too, and the period's own that are no 0."""
        return self.empties[period] | {group for one in self.holds[period] for group in self.ever[one]}

    def take(self, balances: Balances, worths: Worths, heads: Heads) -> bool:
        spoken = {group for group, one in worths.items() if _speaks(self.ask, one)}
        self.groups |= spoken
        if self.rows <= self.limit:
            self.figures.append((balances, worths))
            self.empties.append(self.no_zeros(balances, worths, heads))
            self.rows += len(spoken | balances.keys())
        return True


def _unsaid(parts: Sequence[Part]) -> set[str] | None:
    """What of a row's accounts no 0 may be said in: the commodities they hold; every currency (None) when something
    they hold has an unknown cost or is valued in another currency than it was paid in."""
    return {part.commodity for part in parts} if all(part.in_its_place for part in parts) else None


def _named_elsewhere(day: date, parts: Sequence[Part]) -> tuple[date, int, tuple[tuple[str, str, str], ...]]:
    holdings = {(part.account, part.commodity) for part in parts}
    return day, len(holdings), tuple(sorted({(part.commodity, part.paid_in[0], part.currency) for part in parts}))


def _speaks(ask: Ask, one: Worth) -> bool:
    """Whether a measure asked for says something of `one`, be it that a figure is not known."""
    return (
        ("value" in ask.measures and one.value is not None)
        or ("cost" in ask.measures and not one.no_cost)
        or "unrealized_gain" in ask.measures
    )


def _unlike_zero(ask: Ask, cells: Iterable[Cell], one: Worth | None) -> bool:
    """Whether a row has an amount that is not 0, or one that is not known."""
    if any(isinstance(cell, Decimal) and cell != 0 for cell in cells):
        return True
    unknown_cost = "cost" in ask.measures and one is not None and one.cost is None and not one.no_cost
    return unknown_cost or ("unrealized_gain" in ask.measures and one is not None and one.gain is None)


def _shown(kinds: Kinds, row: Raw) -> Head:
    account, kind, facts = row
    return account, kind, tuple(shown(one, fact) for one, fact in zip(kinds, facts, strict=True))


def _facts(ask: Ask) -> tuple[Dimension, ...]:
    return tuple(one for one in ("payee", "tag") if one in ask.by)


def _labels(ask: Ask, period: Period | None, group: Group) -> Line:
    """The row's cells before its figures."""
    account, kind, facts, code = group
    out: list[str | int | bool | Decimal | None] = []
    if period is not None:
        out += [period.key, period.first.isoformat(), period.last.isoformat(), period.year]
        if ask.every in ("month", "quarter"):
            out.append(period.month)
        if ask.every == "month" and period.month is not None:
            out.append(MONTHS[period.month - 1])
    out += [account] if "account" in ask.by else []
    out += [kind] if "account_kind" in ask.by else []
    return (*out, *facts, code)


def _columns(ask: Ask, kinds: Kinds) -> tuple[MeasuredColumn, ...]:
    out: list[MeasuredColumn] = []
    if ask.every is not None:
        out += [
            MeasuredColumn("period", "text", period=True),
            MeasuredColumn("period_from", "date", period=True),
            MeasuredColumn("period_to", "date", period=True),
            MeasuredColumn("period_year", "number", adds="never", period=True),
        ]
        if ask.every in ("month", "quarter"):
            out.append(MeasuredColumn("period_month", "number", adds="never", period=True))
        if ask.every == "month":
            out.append(MeasuredColumn("period_month_name", "text", period=True))
    out += [MeasuredColumn("account", "account")] if "account" in ask.by else []
    out += [MeasuredColumn("account_kind", "text")] if "account_kind" in ask.by else []
    names = (*_facts(ask), *(f"meta.{key}" for key in ask.keys))
    out += [
        MeasuredColumn(name, kind, adds="never" if kind in ("number", "percent") else "yes")
        for name, kind in zip(names, kinds, strict=True)
    ]
    out.append(MeasuredColumn("currency", "text"))
    for measure in ask.measures:
        if measure == "flow":
            out.append(MeasuredColumn("flow", "money", "currency", adds="repeated" if "tag" in ask.by else "yes"))
            continue
        day = None if ask.every is None else "period_to"  # without a series every row is of the one day
        if measure != "balance":
            out.append(MeasuredColumn(measure, "money", "currency", day, whole=measure != "value"))
            if measure == "value":
                out += [MeasuredColumn("priced", "bool"), MeasuredColumn("valued_at_cost", "bool")]
                out.append(MeasuredColumn("valued_at_cost_count", "number", adds="never"))  # as closed_accounts
                out.append(MeasuredColumn("price_date", "date"))
            continue
        out += [MeasuredColumn(name, "money", "currency", day) for name in ("balance", "closed_included")]
        out.append(MeasuredColumn("closed_accounts", "number", adds="never"))  # one of two currencies is in two rows
    return tuple(out)
