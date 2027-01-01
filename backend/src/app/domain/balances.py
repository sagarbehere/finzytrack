"""The exact balances and sums of the ledger's accounts, pure: the one home that `accounts.balances`,
`transactions.totals` and the dashboards' measures share (S2521, from `app.accounts.balances` and
`app.transactions.totals`; BL-0638, ADR-0077).

`per_commodity` sums postings per commodity: the drill-down headline (a card payment split Groceries +70.00 and
Household +30.00, filtered on Groceries, gives 70.00). The rest are the figures of `accounts.balances`
(S0324; A-accounts AC1b, Finance meaning 1-5; Full weight: money).

Each figure is read off TS32's running sums (`app.mirror.listing.balance_page`: an account's balance **with all its
sub-accounts** after a posting, with and without the pending `!` transactions) at two day cuts, and is exact:

- **basis** (Finance meaning 1, 2; L3-06): an account whose kind is Income or Expenses has a **total over the
  period**, its sums at the end cut less its sums at the start cut (the sum of the period's postings: "what did I
  spend on groceries this year"); every other account, Equity and an account of no known kind included, has its
  **balance at the end of the as-of day**, its sums at the end cut (never a period's flow: `Equity:Opening-Balances`
  reads -5,000.00 at any date after the opening). A commodity is listed when the account has a posting in it within
  that scope, also when its figure is zero (a holding account at 0.00; three VTI bought and sold read 0);
- **pending** (Finance meaning 4): `units` counts the `!` transactions, as Beancount's balance check does;
  `cleared` leaves them out; the pending part is their difference (6,735.00 with a -45.00 gym payment pending is
  cleared 6,780.00);
- **own** (Finance meaning 3, MR2-7, MR4-6): what the account holds itself, its figure less its direct sub-accounts'
  (5.00 of interest posted to `Assets:Bank` itself), given only for an account with sub-accounts holding postings;
- **in closed accounts** (MR3-1, conventions §3): what the closed accounts strictly below it hold themselves (each
  one's own figure, so money is never counted twice), and how many of them hold a non-zero amount; listed per
  commodity where one of those does ("incl. 12.40 EUR in 1 closed account"); and (S0329, BL-0561) each of those
  accounts by name with its own figure in the commodities it holds money in, the terms of that sum, so the window
  lists them ("OldSavings, closed 2025-06-30, 12.40 EUR") without adding anything up.

`own_figures` gives each account's own figure under a basis the caller names, whatever the account's kind: a dashboard's
`balance` of an Income account is its balance (S2522).

Every subtraction is in the context that never rounds (`app.domain.money.exact_context`); a zero is never `-0`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from app.domain.accounts import PERIOD_KINDS
from app.domain.money import exact_context, exact_sum

__all__ = [
    "Basis",
    "Closed",
    "ClosedAccount",
    "Figure",
    "Figures",
    "HeldAt",
    "PostingAmount",
    "Sums",
    "basis_of",
    "figures_of",
    "own_figures",
    "per_commodity",
]

type Basis = Literal["balance", "period"]


@dataclass(frozen=True, slots=True)
class Sums:
    """An account's running sums (with all its sub-accounts) in one commodity after one posting (README "Running
    balances"): `units` counts every transaction, `cleared` leaves out the pending (`!`) ones; both the mirror's plain
    decimal text, checked."""

    posting_id: int
    units: str
    cleared: str


@dataclass(frozen=True, slots=True)
class HeldAt:
    """One commodity an account (with its sub-accounts) has a posting in up to the end cut: its sums at the end cut
    and at the start cut (None: no posting in the commodity up to that cut, or no start cut was asked)."""

    commodity: str
    end: Sums
    start: Sums | None


@dataclass(frozen=True, slots=True)
class PostingAmount:
    """One posting a total sums: its canonical kind (`account_kind`; the root as written when the mirror has no
    kind), its commodity and its amount as the ledger's decimal text."""

    root: str
    commodity: str
    amount: str


@dataclass(frozen=True, slots=True)
class Figure:
    """One commodity of an account's figure: with its sub-accounts (`units`, `cleared`, and `pending`, their
    difference) and its own (`own`, None when it has no sub-account holding postings)."""

    commodity: str
    units: Decimal
    cleared: Decimal
    pending: Decimal
    own: Decimal | None


@dataclass(frozen=True, slots=True)
class ClosedAccount:
    """One closed account below: its name and what it holds itself, in each commodity it holds a non-zero amount in."""

    account: str
    units: tuple[tuple[str, Decimal], ...]


@dataclass(frozen=True, slots=True)
class Closed:
    """What the closed accounts below an account hold themselves: how many hold a non-zero amount, their sum per
    commodity where one of them does, and each of them (by name: the terms of the sum)."""

    accounts: int
    units: tuple[tuple[str, Decimal], ...]
    items: tuple[ClosedAccount, ...]


@dataclass(frozen=True, slots=True)
class Figures:
    basis: Basis
    commodities: tuple[Figure, ...]
    in_closed: Closed | None


def basis_of(kind: str | None) -> Basis:
    """`period` for Income and Expenses (the mirror's canonical kind, ADR-0024), `balance` for every other kind and
    for none: an account the mirror cannot map is never taken for a flow."""
    return "period" if kind in PERIOD_KINDS else "balance"


def figures_of(
    account: str,
    kind: str | None,
    held: Mapping[str, Sequence[HeldAt]],
    parent: Mapping[str, str | None],
    closed: frozenset[str],
) -> Figures:
    """`account`'s figures under its kind's basis. `held` holds the sums of every account the page needs (an account
    absent from it holds nothing), `parent` every name's parent, `closed` the closed accounts."""
    basis = basis_of(kind)
    children = _children(parent, held)
    mine = _scoped(held.get(account, ()), basis)
    own = _own(account, mine, children, held, basis) if children.get(account) else None
    exact = exact_context()
    figures = tuple(
        Figure(c, units, cleared, _unsigned(exact.subtract(units, cleared)), None if own is None else own[c])
        for c, (units, cleared) in mine.items()
    )
    below = [name for name in sorted(closed) if _below(name, account, parent)]
    return Figures(basis, figures, _in_closed(below, children, held, basis))


def own_figures(
    accounts: Iterable[str], basis: Basis, held: Mapping[str, Sequence[HeldAt]], parent: Mapping[str, str | None]
) -> dict[str, dict[str, Decimal]]:
    """What each of `accounts` holds itself under `basis`, per commodity it or an account below it has a posting in
    within that scope. `held` holds the sums of each of `accounts` and of its direct sub-accounts (one absent holds
    nothing), `parent` every name's parent."""
    children = _children(parent, held)
    return {name: _itself(name, children, held, basis) for name in accounts}


def _itself(
    name: str, children: Mapping[str, Sequence[str]], held: Mapping[str, Sequence[HeldAt]], basis: Basis
) -> dict[str, Decimal]:
    mine = _scoped(held.get(name, ()), basis)
    return _own(name, mine, children, held, basis) if children.get(name) else {c: u for c, (u, _) in mine.items()}


def _children(parent: Mapping[str, str | None], held: Mapping[str, Sequence[HeldAt]]) -> dict[str, list[str]]:
    """Each account's direct sub-accounts that hold postings (only those count in a figure)."""
    out: dict[str, list[str]] = {}
    for name, up in parent.items():
        if up is not None and name in held:
            out.setdefault(up, []).append(name)
    return out


def _below(name: str, account: str, parent: Mapping[str, str | None]) -> bool:
    up = parent.get(name)
    while up is not None:
        if up == account:
            return True
        up = parent.get(up)
    return False


def _scoped(sums: Sequence[HeldAt], basis: Basis) -> dict[str, tuple[Decimal, Decimal]]:
    """(units, cleared) per commodity with a posting in scope, by code."""
    exact = exact_context()
    out: dict[str, tuple[Decimal, Decimal]] = {}
    for h in sorted(sums, key=lambda h: h.commodity):
        end_units = exact.create_decimal(h.end.units)  # exact: the mirror's plain decimal text, checked by the read
        end_cleared = exact.create_decimal(h.end.cleared)  # exact: the mirror's plain decimal text, checked
        if basis == "balance":
            out[h.commodity] = (_unsigned(end_units), _unsigned(end_cleared))
            continue
        start = h.start
        if start is None:
            out[h.commodity] = (_unsigned(end_units), _unsigned(end_cleared))
        elif start.posting_id != h.end.posting_id:  # a posting in the commodity within the period
            units = exact.subtract(end_units, exact.create_decimal(start.units))  # exact: checked plain text
            cleared = exact.subtract(end_cleared, exact.create_decimal(start.cleared))  # exact: checked plain text
            out[h.commodity] = (_unsigned(units), _unsigned(cleared))
    return out


def _own(
    account: str,
    mine: Mapping[str, tuple[Decimal, Decimal]],
    children: Mapping[str, Sequence[str]],
    held: Mapping[str, Sequence[HeldAt]],
    basis: Basis,
) -> dict[str, Decimal]:
    exact = exact_context()
    theirs = [_scoped(held.get(child, ()), basis) for child in children.get(account, ())]
    out: dict[str, Decimal] = {}
    for commodity, (units, _) in mine.items():
        rest = units
        for child in theirs:
            if commodity in child:
                rest = exact.subtract(rest, child[commodity][0])
        out[commodity] = _unsigned(rest)
    return out


def _in_closed(
    accounts: Sequence[str],
    children: Mapping[str, Sequence[str]],
    held: Mapping[str, Sequence[HeldAt]],
    basis: Basis,
) -> Closed | None:
    exact = exact_context()
    holding: list[tuple[str, dict[str, Decimal]]] = []
    for name in accounts:
        own = _itself(name, children, held, basis)
        if any(v != Decimal(0) for v in own.values()):
            holding.append((name, own))
    if not holding:
        return None
    shown = sorted({c for _, own in holding for c, v in own.items() if v != Decimal(0)})
    totals: list[tuple[str, Decimal]] = []
    for commodity in shown:
        total = Decimal(0)
        for _, own in holding:
            total = exact.add(total, own.get(commodity, Decimal(0)))
        totals.append((commodity, _unsigned(total)))
    items = tuple(
        ClosedAccount(name, tuple((c, v) for c, v in sorted(own.items()) if v != Decimal(0))) for name, own in holding
    )
    return Closed(len(holding), tuple(totals), items)


def _unsigned(value: Decimal) -> Decimal:
    """A zero without its sign (`-0.00` is `0.00`), any other number as it is."""
    return value.copy_abs() if value.is_zero() else value


def per_commodity(amounts: Iterable[PostingAmount]) -> list[tuple[str, Decimal]]:
    """(commodity, total) for every commodity the postings hold, by code."""
    groups: dict[str, list[str]] = {}
    for a in amounts:
        groups.setdefault(a.commodity, []).append(a.amount)
    return [(commodity, exact_sum(groups[commodity])) for commodity in sorted(groups)]
