"""How an institution's accounts are kept: the classification of `investments.layouts` (S3003; I-investments D3, B.2's
table; [RR-T9], [R10-T5], [R10-T8], [R11-T14]; INV-15). Pure.

Owner, 2026-12-30 (BL-3007), on a ledger that does not clearly show an arrangement: "Say it's unclear and ask you
(recommended)". So a layout is answered only when every account read fits it, and `unclear` otherwise.

**The layouts**: `account` (one ledger account per account at the institution, a folio or a broker account, its cash
included), `account_and_cash` (the securities in one account, the cash in another beside it), `institution` (one
account for all its folios), `holding` (one account per holding), `mixed` (kept in more than one way), `unclear` (the
ledger does not clearly show it) and `none` (nothing to read).

**Which accounts are read** (`kept_accounts`): the Assets accounts whose institution (`app.domain.institution`, the
`institution` fact only) is this one, when at least one of them holds or allows a security or carries a `folio`; else
none: money alone, marked as cash or not, makes no broker (a bank, or TreasuryDirect beside its cash). Left out: a
deposit (`account-type` cd or bond), an account of I Bond issues (commodities whose `asset-class` is `i-bond`), an
unmarked money account whose `account-type` says checking or savings, and an `open` that says nothing (a parent's,
holding only the institution).

**What is read of each**, stated facts only, on any date, so nothing is forgotten by selling:
- its `folio` list, as written, split at spaces: two texts are two folios;
- the securities it **has held**; the commodities its own `cash-position` names are its cash, never securities here,
  and no other fund is taken for cash;
- its **cash**, for an account holding and allowing only money: `marked` when its `cash-position` names a commodity it
  holds or allows (`app.domain.investments.holdings`' one rule; owner, BL-3003), else `not_marked`: the ledger does not
  say whose money it is. Money in an account that holds securities is part of that account, marked or not.

**The table** (`classify`), the first row that matches. Rows 1-3 read accounts with a folio (a fund house), rows 4-7
those without (a broker); "under one parent" is one direct parent in the tree. An account *of several* has held two or
more securities, a *single* one has held one; an *unused* one, opened for securities, none: it fits no row but 1 and 3
(owner, 2026-12-30: "Fix the wrong suggestion").

| Row | The accounts | Layout | `why` |
|---|---|---|---|
| 1 | the only one with a folio lists two or more | `institution` | `folios_in_one_account` |
| 2 | each one folio and one fund, two of one folio, no fund twice in it | `holding` | `folio_on_several_accounts` |
| 3 | a folio of its own each, two or more, one of them of several funds | `account` | `account_per_folio` |
| 4 | row 7's singles, and one of several beside them | `mixed` | `several_and_single` |
| 5 | every one of several, marked cash under each one's parent | `account_and_cash` | `securities_beside_cash` |
| 6 | every one of several, and no other money account | `account` | `several_securities` |
| 7 | every one single, no security twice, two or more under one parent | `holding` | `one_security_each` |

Else `unclear`, `why` the first that holds:
- `folio_on_some`: accounts with securities, some with a folio and some without: neither a fund house's nor a broker's
  (`kind_of` None), so it is in neither kind's answer, and both are `none` when it is the only institution (a stated
  limit, BL-3009);
- `exchanged`: one transaction took one security out of an account and put another in it, the first that account ever
  had of it (one it already had was a second holding before, whatever this transaction was): a merger (one holding,
  replaced), a switch between two funds, or a sale and a purchase written together; no fact tells them apart (owner,
  BL-3005: "Say it's unclear and ask (recommended)"). Only when the account is one of several, or single, depending on
  it; row 1 does not read it, and row 3 stands when another account is of several for certain. A stated limit (owner,
  2026-12-30: "accept the extra 'unclear'"): two holdings sold for a third in one transaction, or part of one switched
  for another, read so too, though the account held two at once;
- `cash_elsewhere`: row 6, but a marked cash account stands elsewhere in the tree;
- `cash_not_marked`: row 6, but there is a money account that is not marked, so "its cash included" is not known;
- `not_enough`: anything else (an unused account; one security, with or without cash in its account; one single
  beside one of several).

**What can move one layout to another**, tried over every small institution (`test_every_one_step_change_of_a_small_
institution`): `account` to `account_and_cash`, when a cash account the user marked stands beside the securities; and
`holding` to `mixed`, when an account that has held several stands beside one account per holding. Every other one-step
change moves to or from `unclear`.

**Across a kind** (`over_kind`): `unclear` institutions are not counted; the others all one way give that layout, two
ways (or one kept in several) `mixed`; all of them unclear `unclear`; no institution of the kind `none`.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from app.domain.institution import institution_of
from app.domain.investments.holdings import (
    BANK_TYPES,
    DEPOSIT_TYPES,
    AccountFacts,
    cash_position,
    folded,
    meta_value,
)
from app.domain.securities import is_security

__all__ = [
    "Cash",
    "KeptAccount",
    "Kind",
    "Layout",
    "Reading",
    "Why",
    "classify",
    "kept_accounts",
    "kind_of",
    "over_kind",
]

type Layout = Literal["account", "account_and_cash", "institution", "holding", "unclear", "mixed", "none"]
type Kind = Literal["broker", "fund_house"]
type Cash = Literal["marked", "not_marked"]
type Why = Literal[
    "folios_in_one_account",
    "folio_on_several_accounts",
    "account_per_folio",
    "several_and_single",
    "securities_beside_cash",
    "several_securities",
    "one_security_each",
    "folio_on_some",
    "exchanged",
    "cash_elsewhere",
    "cash_not_marked",
    "not_enough",
    "no_accounts",
    "all_one_way",
    "several_ways",
    "all_unclear",
]


@dataclass(frozen=True, slots=True)
class KeptAccount:
    """One account read (the module's rule): its direct parent in the tree, its folios, the securities it has held on
    any date (its cash and I Bonds left out, sorted), and, when it holds and allows only money, whether it is
    marked as cash (None: an account for securities)."""

    name: str
    parent: str | None
    folios: tuple[str, ...]
    securities: tuple[str, ...]
    cash: Cash | None


@dataclass(frozen=True, slots=True)
class Reading:
    """A layout and the row or rule that gave it."""

    layout: Layout
    why: Why


def kept_accounts(
    accounts: Iterable[AccountFacts],
    marks: Mapping[str, bool],
    operating: Collection[str],
    parent: Mapping[str, str | None],
    i_bonds: Collection[str],
) -> dict[str, tuple[KeptAccount, ...]]:
    """Each institution's accounts that are read (the module's rule), by its name, both sorted: `marks` is the
    mirror's `is_currency` of the codes it has a row for, `operating` the ledger's operating currencies, `parent` each
    name's direct parent, `i_bonds` the commodities whose kind is written as I Bond."""
    every = list(accounts)
    facts = {a.name: v for a in every if (v := meta_value(a.meta, ("institution",))) is not None}
    out: dict[str, list[KeptAccount]] = {}
    for a in every:
        where = institution_of(a.name, facts, parent)
        account = None if where is None else _kept(a, marks, operating, parent, i_bonds)
        if where is not None and account is not None:
            out.setdefault(where.name, []).append(account)
    return {
        name: tuple(sorted(out[name], key=lambda k: k.name))
        for name in sorted(out)
        if any(a.folios or a.cash is None for a in out[name])
    }


def _kept(
    a: AccountFacts,
    marks: Mapping[str, bool],
    operating: Collection[str],
    parent: Mapping[str, str | None],
    i_bonds: Collection[str],
) -> KeptAccount | None:
    account_type = folded(meta_value(a.meta, ("account-type",)))
    if account_type in DEPOSIT_TYPES:
        return None
    folios = tuple(dict.fromkeys((meta_value(a.meta, ("folio",)) or "").split()))
    named = cash_position(a.meta)
    codes = {*a.held, *(a.currencies or ())}
    not_cash = {c for c in codes.difference(named) if is_security(c, marks, operating)}
    securities = tuple(sorted(c for c in not_cash if c in a.held and c not in i_bonds))
    cash: Cash | None = None
    if not not_cash and named and (not codes or codes.intersection(named)):
        cash = "marked"
    elif not not_cash and codes:
        cash = "not_marked"
    if not folios:
        if cash == "not_marked" and account_type in BANK_TYPES:
            return None  # a bank's
        if cash is None and not_cash <= set(i_bonds):
            return None  # I Bond issues only, or an `open` that says nothing
    return KeptAccount(a.name, parent.get(a.name), folios, securities, cash)


def kind_of(accounts: Iterable[KeptAccount]) -> Kind | None:
    """A fund house's accounts carry a `folio`, a broker's do not; None when only some do. A money account with no
    folio says nothing of the kind, beside one that does."""
    every = list(accounts)
    if not any(a.folios for a in every):
        return "broker"
    return "fund_house" if all(a.folios or a.cash is not None for a in every) else None


def _fewest(account: KeptAccount, exchanged: Iterable[tuple[str, str]]) -> int:
    """The fewest holdings the account can have had: its securities, those a transaction exchanged counted as one."""
    joined: dict[str, set[str]] = {c: set() for c in account.securities}
    for out, into in exchanged:
        if out in joined and into in joined:
            joined[out].add(into)
            joined[into].add(out)
    groups = 0
    left = set(joined)
    while left:
        groups += 1
        reach = [left.pop()]
        while reach:
            beside = joined[reach.pop()] & left
            left -= beside
            reach.extend(beside)
    return groups


def classify(accounts: Sequence[KeptAccount], exchanges: Mapping[str, Sequence[tuple[str, str]]]) -> Reading:
    """The layout of one institution's `accounts` (the module's table and rules): `exchanges` is, by account, each
    (security out, security in) of one transaction (`app.mirror.listing.exchanges`)."""
    if not accounts:
        return Reading("none", "no_accounts")
    if kind_of(accounts) is None:
        return Reading("unclear", "folio_on_some")
    fewest = {a.name: _fewest(a, exchanges.get(a.name, ())) for a in accounts}
    several = [a for a in accounts if fewest[a.name] > 1]
    unused = any(a.cash is None and not a.securities for a in accounts)
    unsure = any(fewest[a.name] == 1 < len(a.securities) for a in accounts)
    if any(a.folios for a in accounts):
        return _fund_house([a for a in accounts if a.folios], bool(several), unsure, unused)
    if unsure:
        return Reading("unclear", "exchanged")
    if unused:
        return Reading("unclear", "not_enough")
    return _broker(accounts, several)


def _fund_house(accounts: Sequence[KeptAccount], several: bool, unsure: bool, unused: bool) -> Reading:
    folios = [a.folios[0] for a in accounts if len(a.folios) == 1]
    if len(accounts) == 1 and not folios:
        return Reading("institution", "folios_in_one_account")
    if len(folios) == len(accounts):
        own = len(set(folios)) == len(folios)
        if own and len(folios) > 1 and several:
            return Reading("account", "account_per_folio")
        funds = {(a.folios[0], a.securities) for a in accounts}
        if not own and not unused and len(funds) == len(accounts) and all(len(a.securities) < 2 for a in accounts):
            return Reading("holding", "folio_on_several_accounts")
    return Reading("unclear", "exchanged" if unsure else "not_enough")


def _broker(accounts: Sequence[KeptAccount], several: Sequence[KeptAccount]) -> Reading:
    single = [a for a in accounts if len(a.securities) == 1]
    parents = {a.parent for a in single}
    apart = len({a.securities for a in single}) == len(single) and len(parents) < len(single)
    if apart:
        return Reading("mixed", "several_and_single") if several else Reading("holding", "one_security_each")
    if not several or single:
        return Reading("unclear", "not_enough")
    marked = {a.parent for a in accounts if a.cash == "marked"}
    if marked:
        if all(a.parent in marked for a in several):
            return Reading("account_and_cash", "securities_beside_cash")
        return Reading("unclear", "cash_elsewhere")
    if any(a.cash == "not_marked" for a in accounts):
        return Reading("unclear", "cash_not_marked")
    return Reading("account", "several_securities")


def over_kind(layouts: Iterable[Layout]) -> Reading:
    """The layout of a kind from its institutions' (the module's last rule)."""
    every = list(layouts)
    counted: set[Layout] = {layout for layout in every if layout != "unclear"}
    if not counted:
        return Reading("unclear", "all_unclear") if every else Reading("none", "no_accounts")
    if len(counted) > 1 or "mixed" in counted:
        return Reading("mixed", "several_ways")
    (layout,) = counted
    return Reading(layout, "all_one_way")
