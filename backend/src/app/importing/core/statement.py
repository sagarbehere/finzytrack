"""The import's statement check (A-import B.2 "The statement check", Part A "Finance meaning"; D1, D2, D5, D16;
ADR-0028; CAP-RECON-IMPORT-CHECK, its check half; L4-04; S1500). Pure: a source's read rows in, the verdict out.

It checks **the reading of the file**, never the ledger (whether the ledger agrees with the statement is
Reconciliation's): opening balance + the lines = closing balance. Nothing of it is written to the ledger, and **a break
is a warning, never a block** (D1). All amounts are exact `Decimal`, and so is every step: sums are
`app.domain.money.exact_sum`, and `day_end` and `check_balance_column` run in `exact_context()` (S1503, the broad
review's E-6: Python's default context keeps 28 digits and rounds silently, and a statement may write 31), so an
operation that could not be exact raises `decimal.Inexact`, never a rounded figure.

**A Balance column** (`check_balance_column`; a rule's `columns.balance`): many bank files print, on each row, the
account's balance after that row.
- **The order:** the file's own, reversed when its dates descend (the first line's date after the last's), so the
  check always runs from the oldest line.
- **One day's consecutive rows are one group** (D5): a bank may list a day's rows in any order, so the balances between
  them prove nothing in the listed order. **A day checks out only when its rows chain** from the balance before it
  (owner, 2026-12-15, the verifier's V-2: "Require the chain (Recommended)"): in some order, each row's stated balance
  is the one before it plus its own amount (`day_end`: an order exists exactly when the rows, each an edge from its
  stated balance minus its amount to its stated balance, form one trail from the balance before the day). The day's sum
  alone landing on one of its balances is not enough: a misread amount can land there. **A row with an empty balance
  cell** is taken with the next row of its day, in check order, that states one (the carry rule: their amounts together
  make one step of the chain), and **the rows after the day's last stated balance are not in the day**: they are carried
  to the next day that states one, or not checked after the last (S1500 finance red team RF-1: a day's whole sum is
  never compared with a balance its last rows came after). A day that does not agree is a break naming the day
  (`Break.day`), or the row when the day has one row (`Break.row`); on a day of several rows the break also names **the
  row that breaks the chain** when exactly one does (its stated balance minus its amount is neither the balance before
  the day nor another row's stated balance: a misread amount, or the row after a missing one), unless rows with an empty
  cell are taken with it (which of them is at fault cannot be told). Its numbers are the day's: the day's end in the
  file (`stated`), the balance the lines give (`expected`) and `off_by = stated - expected` (negative: the file's
  balance is lower). **The day's end in the file** is the balance no other row of the day continues from (when the rows
  chain with every amount the other way round, the end that chain gives; when two balances qualify, the one that is not
  the lines' own sum, then the last in check order; the old rule, the last stated balance, when none does), so an
  out-of-order day is off by its own error (V-3). The check then goes on **from that balance**, so a misread amount
  breaks at its own row or day and the next one agrees, and a line missing from the file (or one that could not be read,
  `Rejected`) breaks at the next read row.
- **Empty balance cells** are carried: a group with no stated balance is checked with the next group that has one,
  and so are a day's rows after its last stated balance (above).
- **A balance cell that is not an amount** is a break at its row with the reason (`Break.reason`), never a reason to
  reject the line; its cell is then carried as an empty one.
- **A row that could not be read** (`Rejected`; S1520, BL-1563): its amount and its date are not known, only its place
  in the file, so a sum it can belong to proves and contradicts nothing (`check_stated`'s rule for unread rows, here by
  day). It can be a line of the day before it, of the day after it, or of one between them, and stand anywhere in that
  day. So a day with an unread row among its lines or beside them is not compared; nor is a day whose balance before is
  not known, because an unread row stands between the two, or beside the day before it, whose last line it can be. The
  check goes on from the end of the first day that no unread row stands beside: the balance its own lines run to
  (`_own_end`), when they show one and show no other with every sign turned round. A balance-only row states a balance
  of its own, so the check goes on from it at once. The lines not compared are `NotChecked(row, UNREAD_ROW)`, and no
  break and no `sign_reversed` rests on them.
- **The opening** is the stated opening when the file gives one: a balance-only row (`NotTransaction` `no_amount` with
  its balance) before the first line; the first line is then checked against it (and a second balance-only row before
  the first line against the first, as any checkpoint). Otherwise it is worked out: the first
  stated balance - its own row's amount (and the amounts of the rows before it with empty cells), and those rows are
  reported "not checked (the opening is worked out from it)" (`NotChecked(row, OPENING)`). With an unread row before
  or beside those rows' days there is none (None): its amount would be missing from it. A balance-only row after the
  first line is a checkpoint like any stated balance (its amount is none).
- **The closing** is the last stated balance, `as_of` the date of its row (a balance-only row has no date: the date of
  the last line before it); None when an unread row stands beside its day and the day's lines do not show which balance
  is the last. **Rows after the last stated balance are not checked** (`AFTER_LAST_BALANCE`; S0282's red
  team RT-F6): no balance follows them.
- **The sign** (D2): the check runs in the file's own sign (each line's `statement_amount`, the balances as written
  times the rule's `balance_sign`, which the reader applied), so it holds whatever the rule's `sign`; the opening,
  closing and `lines_sum` are in that sign, and `closing_ledger_sign` and `opening_ledger_sign` are the two after the
  rule's flip, which the window words as "you owe" or "in credit" on a Liabilities account.
  **"The wrong way round"** (`sign_reversed`; Part A, D2: "when **every** checked row is off by exactly twice its
  own amount"; V-1): when every checked day breaks (none agrees), every break is an arithmetic one (an unreadable
  balance cell is not checked) and each is off by exactly twice its own lines' amount (-2 x their sum, not zero), the
  amounts and the balances count in opposite directions ("check the rule's sign"; or set `balance_sign: flip`). One
  sign misread among rows that agree is a break at its row, never this advice.

**OFX's closing balance** (`check_ofx`; `LEDGERBAL`, D16; the owner's answer of 2026-12-12, "Closed day only if proven
(Recommended)", `design/inbox/answered/20261212-ofx-closing-balance-meaning.md`): one figure and the date of DTASOF
(`stated`), nothing to add up, so no break. It is shown **at the end of the day before `stated`** (`closed_day`) only
when the file proves that day closed: no line is dated on `stated`, no row was listed (a listed row's date is not
known) and the statement's list ends (DTEND) after `stated`. Otherwise it is the bank's figure at `stated` itself, with
`lines_on_day` (lines dated on `stated`, which may or may not be in it) and `lines_after` (lines dated after it, which
are not). **The file's dates must state one zone** (S1500 finance red team RF-2): when DTASOF, DTEND and the lines'
DTPOSTED state different offsets from UTC (`zones_differ`), a line's date and DTASOF's are not on one calendar, so the
closed day is not claimed and a line near DTASOF, on either side of it by date, may or may not be in the figure (the
window says so). The dates agree only when every one of them states the same zone, or none states one (owner,
2026-12-16: "Only when they agree (Recommended)"; verifier V3-3, V4-1: OFX reads no zone as GMT, a bank may mean its
local time). `stated_time`
keeps DTASOF's time of day as the file writes it (None for a date only), for the window's "as the bank states it (time
given: 09:12)" (the answer's case 1, option 2; V-12). One flip turns the lines and the closing together (the answer's
case 2, option 1: stated). An unreadable LEDGERBAL is a break with its reason; no LEDGERBAL is "no balance"
(`no_balance`).

**The balances an AI app states** (`check_stated`; `import.stage_rows`, S1518, JA-9): an opening and a closing, each in
the rows' own sign and each with what the statement calls it, money owed or money held (owner, 2026-12-29: "Ask what the
statement says (recommended)"). Three things contradict the declared sign, and then nothing is staged (`Contradiction`):
an opening or a closing that is owed but not negative in the ledger's sign, or held but not positive; and rows that lead
from the opening to the closing only when turned round (S1515, E3). A balance of zero has no side. The account's type is
never read. A sum that holds neither way is a break with its difference, a warning (D1). **While any row of the source
is unread, the rows are not compared with the balances at all** (S1518 fix round 1, V1): their sum lacks an amount
nobody knows, so it neither proves nor contradicts anything, and `checked_rows` is 0; each balance is still held to its
own word. `proves_sign`: the sign is shown to be right only when the rows were compared with both balances, they agree,
and the rows do not add up to zero, which reads the same both ways round.

**`day_groups` and `day_end` are exported** (A-accounts JA-18): Reconcile's closing and its day-ends use the same
functions, owned here; `day_end(before, rows)` is the one home of D5's rule (each row its amount and its stated
balance, or None for an empty cell).

Stated limits: a worked-out opening comes from the first stated row's own amount, so when the first day has several
rows listed out of the bank's order, that opening can be off and the first day breaks (a warning; a file that states
its opening avoids it). A row with an empty balance cell is placed by the file's order within its day: a bank that
lists a day's rows the other way round from its days (oldest first in a newest-first file) and leaves cells empty
breaks that day and the next (warnings, never a pass). A misread that leaves a day's
rows chaining in another order (possible only when a balance repeats within the day, the one before it included)
agrees with the file, and no check of the file can see it.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date, time, timedelta
from decimal import Decimal, localcontext
from functools import wraps
from typing import Final, Literal

from app.domain.money import exact_context, exact_sum, negated
from app.domain.parse import Unreadable
from app.importing.core.buckets import Line, NotTransaction, NotTransactionWhy, Rejected, RowOutcome

__all__ = [
    "AFTER_LAST_BALANCE",
    "OPENING",
    "UNREAD_ROW",
    "Break",
    "Contradiction",
    "NotChecked",
    "StatedBalance",
    "Statement",
    "check_balance_column",
    "check_ofx",
    "check_stated",
    "day_end",
    "day_groups",
    "no_balance",
    "proves_sign",
]

type Source = Literal["balance_column", "ofx", "agent", "none"]
type Contradiction = Literal["opening", "closing", "rows"]
"""What contradicts the declared sign (`check_stated`)."""
type NotCheckedWhy = Literal["opening", "after_last_balance", "unread_row"]

OPENING: Final[NotCheckedWhy] = "opening"
"""The opening is worked out from this row, so the row itself is not checked."""
AFTER_LAST_BALANCE: Final[NotCheckedWhy] = "after_last_balance"
"""No stated balance follows this row."""
UNREAD_ROW: Final[NotCheckedWhy] = "unread_row"
"""A row that could not be read may have changed the balance this row is checked with (the module's docstring)."""


@dataclass(frozen=True, slots=True)
class Break:
    """Where the file's balance and its lines disagree: a row (`row`, a day of one row or an unreadable balance cell)
    or a day (`day`, a day of several rows, with `row` too when one row breaks its chain); `stated` the file's balance
    there (a day's: its end in the file), `expected` what the lines give, `off_by = stated - expected`; or `reason`, a
    balance cell that is not an amount (then no numbers)."""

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
    `lines_on_day`, `lines_after`, `zones_differ`) are None on every other source."""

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
    stated_time: time | None = None
    zones_differ: bool | None = None
    opening_ledger_sign: Decimal | None = None


def _exact[**P, R](function: Callable[P, R]) -> Callable[P, R]:
    """`function` run in `exact_context()` (a fresh one per call, the caller's context restored after), so every `+`,
    `-` and negation in it is exact or raises (the module's docstring)."""

    @wraps(function)
    def run(*args: P.args, **kwargs: P.kwargs) -> R:
        with localcontext(exact_context()):
            return function(*args, **kwargs)

    return run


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


type DayRow = tuple[Decimal, Decimal | None]
"""One row of a day: its amount and its stated balance (None: an empty cell)."""


@_exact
def day_end(before: Decimal, rows: Sequence[DayRow]) -> Decimal | None:
    """The day's end balance when the day agrees with its stated balances, else None (D5 as the owner amended it,
    2026-12-15; JA-18): `rows` in check order; each row with an empty cell taken with the next row of the day that
    states a balance (the carry rule), the rows after the day's last stated balance left out (they are carried to the
    next day; S1500 finance red team RF-1), and the result chained from `before` in some order (the module's
    docstring). A day with no stated balance has no end (None)."""
    edges = _edges(rows)
    if not edges or not _chains(before, edges):
        return None
    return before + exact_sum(a for a, _ in edges)


def _edges(rows: Sequence[DayRow]) -> list[tuple[Decimal, Decimal]]:
    """The day's rows as its chain takes them (`day_end`): each row that states a balance, with the amounts of the rows
    with an empty cell just before it; the rows after the last one that states a balance are not in it."""
    out: list[tuple[Decimal, Decimal]] = []
    carried = Decimal(0)
    for amount, balance in rows:
        carried += amount
        if balance is not None:
            out.append((carried, balance))
            carried = Decimal(0)
    return out


def _chains(start: Decimal, rows: Sequence[tuple[Decimal, Decimal]]) -> bool:
    """Whether some order of `rows` (amount, stated balance) runs from `start`, each stated balance the one before it
    plus its amount: each row an edge from `balance - amount` to `balance`, the order a trail from `start` that takes
    every edge once (Euler's rule: one weakly connected set of balances; `start` leaves one more time than it is
    reached, and one balance, the end, is reached one more time than it is left; or every balance is left as often
    as reached, a trail that ends where it began)."""
    if not rows:
        return False
    leaves: Counter[Decimal] = Counter()
    reached: Counter[Decimal] = Counter()
    joined: dict[Decimal, Decimal] = {}

    def root(x: Decimal) -> Decimal:
        while joined.setdefault(x, x) != x:
            x = joined[x]
        return x

    for amount, balance in rows:
        leaves[balance - amount] += 1
        reached[balance] += 1
        joined[root(balance - amount)] = root(balance)
    if leaves[start] == 0 or len({root(x) for x in joined}) != 1:
        return False
    surplus = Counter({x: leaves[x] - reached[x] for x in joined})
    if all(v == 0 for v in surplus.values()):
        return True
    return surplus[start] == 1 and sorted(surplus.values()) == [-1, *([0] * (len(surplus) - 2)), 1]


def _breaker(start: Decimal, rows: Sequence[tuple[int | None, Decimal, Decimal]]) -> int | None:
    """The one row (row number, amount, stated) whose stated balance minus its amount is neither `start` nor another
    row's stated balance (it breaks the chain), else None (none, or several, or one taken with rows with an empty cell
    before it, whose number is None: which of them is at fault cannot be told)."""
    held = Counter(s for _, _, s in rows)
    broken = [row for row, a, s in rows if s - a != start and held[s - a] - (1 if s - a == s else 0) <= 0]
    return broken[0] if len(broken) == 1 else None


def _file_end(start: Decimal, rows: Sequence[tuple[Decimal, Decimal]], *, flipped: Decimal) -> Decimal:
    """The day's end in the file, for a day that does not agree (the module's docstring); `rows` in check order;
    `flipped` the balance before the day when every amount, the carried ones included, is the other way round."""
    total = exact_sum(a for a, _ in rows)
    if _chains(flipped, [(-a, s) for a, s in rows]):
        return flipped - total  # every amount the other way round
    taken = Counter(s - a for a, s in rows)
    ends = [s for a, s in rows if taken[s] - (1 if s - a == s else 0) <= 0]
    other = [s for s in ends if s != start + total]
    return (other or ends or [s for _, s in rows])[-1]


def _lines(outcomes: Iterable[RowOutcome]) -> list[Line]:
    return [o for o in outcomes if isinstance(o, Line)]


def no_balance(outcomes: Sequence[RowOutcome], before: Decimal = Decimal(0)) -> Statement:
    """A source with nothing to check against: the lines' sum only, with that of the batches `before`."""
    total = exact_sum([before, *(x.statement_amount for x in _lines(outcomes))])
    return Statement("none", None, None, None, None, total, 0, ())


# --- the balances an AI app states ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StatedBalance:
    """A balance as the caller states it: its amount in the rows' own sign and whether the statement calls it money
    owed; `owed` is None for a balance of zero only."""

    amount: Decimal
    owed: bool | None


@_exact
def check_stated(
    lines_sum: Decimal,
    lines: int,
    *,
    unread: int,
    opening: StatedBalance | None,
    closing: StatedBalance | None,
    as_of: date | None,
    flip: bool,
) -> Statement | Contradiction:
    """A source whose balances the caller states (the module's docstring), its `lines` lines adding up to `lines_sum`
    in the rows' own sign; `unread`: how many of its rows could not be read; `flip`: the declared sign flips amounts."""
    ledger: dict[str, Decimal | None] = {"opening": None, "closing": None}
    sides: tuple[tuple[Literal["opening", "closing"], StatedBalance | None], ...] = (
        ("opening", opening),
        ("closing", closing),
    )
    for name, stated in sides:
        if stated is None:
            continue
        amount = negated(stated.amount) if flip else stated.amount
        if amount != 0 and stated.owed is not (amount < 0):
            return name
        ledger[name] = amount
    breaks: tuple[Break, ...] = ()
    compared = opening is not None and closing is not None and unread == 0
    if opening is not None and closing is not None and compared and opening.amount + lines_sum != closing.amount:
        if opening.amount - lines_sum == closing.amount:
            return "rows"
        expected = opening.amount + lines_sum
        breaks = (Break(None, as_of, closing.amount, expected, closing.amount - expected),)
    return Statement(
        source="agent",
        opening=None if opening is None else opening.amount,
        closing=None if closing is None else closing.amount,
        as_of=as_of,
        closing_ledger_sign=ledger["closing"],
        lines_sum=lines_sum,
        checked_rows=lines if compared else 0,
        breaks=breaks,
        opening_ledger_sign=ledger["opening"],
    )


def proves_sign(s: Statement) -> bool:
    """Whether the balances of `check_stated`'s verdict, or `no_balance`'s, show that the declared sign is right (the
    module's docstring)."""
    return s.checked_rows > 0 and not s.breaks and s.lines_sum != 0


# --- the Balance column -----------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Point:
    """A balance-only row in check order: a stated balance with no amount and no date."""

    row: int
    balance: Decimal


type _Item = Line | _Point


def _in_order(outcomes: Sequence[RowOutcome]) -> tuple[list[_Item], frozenset[int]]:
    """The lines and the balance-only rows, oldest first (the file's order, reversed when its dates descend), and where
    rows that could not be read stand among them: n for one between the items n - 1 and n."""
    items: list[_Item] = []
    unread: set[int] = set()
    for o in outcomes:
        if isinstance(o, Line):
            items.append(o)
        elif isinstance(o, NotTransaction) and o.why is NotTransactionWhy.NO_AMOUNT and o.balance is not None:
            items.append(_Point(o.row, o.balance))
        elif isinstance(o, Rejected):
            unread.add(len(items))
    lines = [i for i in items if isinstance(i, Line)]
    if lines and lines[0].date > lines[-1].date:
        items.reverse()
        unread = {len(items) - n for n in unread}
    return items, frozenset(unread)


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


@_exact
def check_balance_column(outcomes: Sequence[RowOutcome], *, flip: bool) -> Statement:
    """A source whose rule maps a Balance column (the module's docstring); `flip`: the rule's `sign` flips amounts."""
    items, unread = _in_order(outcomes)
    lines = [i for i in items if isinstance(i, Line)]
    lines_sum = exact_sum(x.statement_amount for x in lines)
    reasons = [(i, x) for i, x in enumerate(items) if isinstance(x, Line) and isinstance(x.balance, Unreadable)]
    if not any(_stated(i) is not None for i in items) and not reasons:
        return no_balance(outcomes)
    # each break keyed by its place in check order (an unreadable cell before its group's own break)
    found: list[tuple[int, int, Break]] = [(i, 0, Break(x.row, None, None, None, None, _reason(x))) for i, x in reasons]
    not_checked: list[NotChecked] = []
    opening, running, start = _opening(items, unread, not_checked)
    pending: list[_Item] = []
    checked = 0
    last_date = next((x.date for x in reversed(items[:start]) if isinstance(x, Line)), None)
    closing, as_of = running, last_date  # the opening's own row, until a later stated balance
    twice = True
    position = start - 1
    gap = False  # an unread row stands between the balance before (`running`) and this group's last line
    for group in _groups(items[start:]):
        first, position = position + 1, position + len(group)
        last_date = next((x.date for x in reversed(group) if isinstance(x, Line)), last_date)
        beside = _beside(unread, group, first)
        gap = gap or beside
        if all(_stated(item) is None for item in group):
            pending.extend(group)
            continue
        # the rows after the day's last stated balance are carried to the next day (RF-1): they are not in it
        cut = 1 + max(i for i, x in enumerate(group) if _stated(x) is not None)
        day, after = group[:cut], group[cut:]
        if gap or running is None:
            closing = _own_end(day)
            as_of = None if closing is None else last_date
            running = None if beside and isinstance(group[0], Line) else closing
            pending.extend(day if running is not None else group)
            not_checked.extend(NotChecked(x.row, UNREAD_ROW) for x in pending if isinstance(x, Line))
            pending = list(after) if running is not None else []
            gap = False
            continue
        # the carried rows (earlier days with empty cells) come before this day: the day starts after them
        before = running + exact_sum(x.statement_amount for x in pending if isinstance(x, Line))
        rows = [(x.statement_amount if isinstance(x, Line) else Decimal(0), _stated(x)) for x in day]
        pending.extend(day)
        amounts = exact_sum(x.statement_amount for x in pending if isinstance(x, Line))
        end = day_end(before, rows)
        if end is None:
            expected = running + amounts
            edges = _numbered(day, rows)
            # read the other way round, the carried amounts are too: that chain starts from running - carried (V3-2)
            stated = _file_end(before, [(a, s) for _, a, s in edges], flipped=running - (before - running))
            off_by = stated - expected
            place = position - len(after)
            if sum(1 for x in day if isinstance(x, Line)) > 1 and isinstance(day[0], Line):
                one = _breaker(before, edges)
                found.append((place, 1, Break(one, day[0].date, stated, expected, off_by)))
            else:
                found.append((place, 1, Break(day[-1].row, None, stated, expected, off_by)))
            twice = twice and amounts != 0 and off_by == -2 * amounts
            end = stated
        elif any(isinstance(x, Line) for x in pending):
            twice = False  # a checked day agrees: not every checked row is off (V-1)
        checked += sum(1 for x in pending if isinstance(x, Line))
        pending = list(after)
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
        closing_ledger_sign=None if closing is None else (negated(closing) if flip else closing),
        lines_sum=lines_sum,
        checked_rows=checked,
        breaks=breaks,
        not_checked=tuple(not_checked),
        sign_reversed=arithmetic > 0 and arithmetic == len(breaks) and twice,
        opening_ledger_sign=None if opening is None else (negated(opening) if flip else opening),
    )


def _numbered(day: Sequence[_Item], rows: Sequence[DayRow]) -> list[tuple[int | None, Decimal, Decimal]]:
    """`_edges` with each edge's row: the row that states its balance, or None when rows with an empty cell are taken
    with it."""
    out: list[tuple[int | None, Decimal, Decimal]] = []
    carried: list[Decimal] = []
    for item, (amount, balance) in zip(day, rows, strict=True):
        carried.append(amount)
        if balance is not None:
            out.append((item.row if len(carried) == 1 else None, exact_sum(carried), balance))
            carried = []
    return out


def _reason(line: Line) -> Unreadable | None:
    return line.balance if isinstance(line.balance, Unreadable) else None


def _beside(unread: frozenset[int], group: Sequence[_Item], first: int) -> bool:
    """Whether a row that could not be read stands before `group` (its first item the item `first`), or among or after
    a day's lines: it can be one of them. A balance-only row is no day: one after it does not change what it states."""
    after = 1 + len(group) if isinstance(group[0], Line) else 1
    return any(n in unread for n in range(first, first + after))


def _own_end(day: Sequence[_Item]) -> Decimal | None:
    """The balance `day` (its last item states one) ends on, shown by its own rows with no balance before it: they run
    from one balance in one chain. None when they do not, or when they also run to another one with every amount the
    other way round (+20.00 and +20.00, 120.00 and 140.00): nothing before the day says which way is right."""
    edges = _edges([(x.statement_amount if isinstance(x, Line) else Decimal(0), _stated(x)) for x in day])
    ends = {_chain_end(edges), _chain_end([(-a, s) for a, s in edges])} - {None}
    return ends.pop() if len(ends) == 1 else None


def _chain_end(edges: Sequence[tuple[Decimal, Decimal]]) -> Decimal | None:
    """The balance `edges` (`_edges`) end on when they run in one chain from one balance; None when they do not, or run
    in a circle, whose end could be any of its balances."""
    surplus: Counter[Decimal] = Counter()
    for amount, balance in edges:
        surplus[balance - amount] += 1
        surplus[balance] -= 1
    starts = [x for x, n in surplus.items() if n == 1] or (list(surplus) if len(surplus) == 1 else [])
    if not starts or not _chains(starts[0], edges):
        return None
    return starts[0] + exact_sum(a for a, _ in edges)


def _opening(
    items: list[_Item], unread: frozenset[int], not_checked: list[NotChecked]
) -> tuple[Decimal | None, Decimal | None, int]:
    """The opening, the balance the check starts from and the item it starts at (the module's docstring, "The
    opening"); with an unread row that can stand among the rows it is worked out from, none, and the check starts at
    the first item with no balance before it."""
    for i, item in enumerate(items):
        balance = _stated(item)
        if balance is None:
            continue
        end = i + 1  # the end of the day the balance stands in
        while isinstance(item, Line) and end < len(items):
            other = items[end]
            if not isinstance(other, Line) or other.date != item.date:
                break
            end += 1
        if any(n in unread for n in range(end + 1 if isinstance(item, Line) else end)):
            return None, None, 0
        worked: list[Line] = [x for x in items[: i + 1] if isinstance(x, Line)]
        not_checked.extend(NotChecked(x.row, OPENING) for x in worked)
        return balance - exact_sum(x.statement_amount for x in worked), balance, i + 1
    return None, None, len(items)


# --- OFX --------------------------------------------------------------------------------------------------------------


def check_ofx(
    outcomes: Sequence[RowOutcome],
    *,
    closing: Decimal | Unreadable | None,
    closing_ledger: Decimal | None,
    stated: date | None,
    end: date | Unreadable | None,
    stated_time: time | None = None,
    zones_differ: bool = False,
) -> Statement:
    """An OFX statement's closing (the module's docstring, "OFX's closing balance"): `closing` in the file's sign,
    `closing_ledger` after the flip, `stated` DTASOF's date and `stated_time` its time of day, `end` DTEND's;
    `zones_differ`: DTASOF, DTEND and the lines' dates state different offsets from UTC."""
    lines = _lines(outcomes)
    lines_sum = exact_sum(x.statement_amount for x in lines)
    if isinstance(closing, Unreadable):
        return Statement("ofx", None, None, None, None, lines_sum, 0, (Break(None, None, None, None, None, closing),))
    if closing is None or stated is None:
        return no_balance(outcomes)
    on_day = sum(1 for x in lines if x.date == stated)
    after = sum(1 for x in lines if x.date > stated)
    listed = any(isinstance(o, Rejected) for o in outcomes)
    proven = on_day == 0 and not listed and isinstance(end, date) and end > stated and not zones_differ
    proven = proven and stated > date.min  # the first date there is has no day before it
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
        stated_time=stated_time,
        zones_differ=zones_differ,
    )
