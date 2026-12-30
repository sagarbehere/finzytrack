"""How an institution's accounts are kept: the classification of `investments.layouts` (S3003; I-investments D3, B.2's
table; [RR-T9], [R10-T5], [R10-T8], [R11-T14]; INV-15). Pure.

**The layouts**: `account` (one ledger account per account at the institution, a folio or a broker account, its cash
included), `account_and_cash` (the securities in one account, the cash in another beside it), `institution` (one
account for all its folios), `holding` (one account per holding), `mixed` (kept in more than one way), `unclear` (the
ledger does not say) and `none` (nothing to read).

**Which accounts count** (`kept_accounts`): the Assets accounts opened by the day whose institution
(`app.domain.institution`, the `institution` fact only) is this one and that hold or allow a security, are the
institution's cash account (`app.domain.investments.holdings`' roles, so the two reads list the same ones), or carry
a `folio`. Left out: a deposit (`account-type` cd or bond) and an account of I Bond issues (commodities whose
`asset-class` is `i-bond`), a bank or TreasuryDirect being no broker.

**What is read of each**, stated facts only:
- its `folio` list, as written, split at spaces: two texts are two folios;
- the securities it **has held**: a posting on any date, so nothing is forgotten by selling. The commodity its own
  `cash-position` names is its cash, never a security here (a sweep fund bought in the cash account would otherwise
  move the institution from `account_and_cash` to `account`), and no other fund is taken for cash;
- whether it is **cash-only**: its `open` lists only money, or, with no list, it has held only money, at least once.

**The table** (`classify`): its rows tried in order, the first that matches decides. Rows 1-3 read accounts with a
folio (a fund house), rows 4-8 those without (a broker); "under one parent" is one direct parent in the tree.

| Row | The accounts | Layout | `why` |
|---|---|---|---|
| 1 | one lists two or more folios | `institution` | `folios_in_one_account` |
| 2 | two or more carry one folio | `holding` | `folio_on_several_accounts` |
| 3 | one folio's has held two or more funds, and another folio has its own | `account` | `account_per_folio` |
| 4 | one has held several securities, two or more others one each | `mixed` | `several_and_single` |
| 5 | one has held several, a cash-only account under the same parent | `account_and_cash` | `securities_beside_cash` |
| 6 | one has held several | `account` | `several_securities` |
| 7 | two or more have held one each, under one parent | `holding` | `one_security_each` |
| 8 | the only one with a security has held one, and holds cash on the day | `account` | `one_security_with_cash` |
| 9 | anything else | `unclear` | `not_enough` |

**Where the ledger does not say, `unclear`:**
- `folio_on_some`: accounts with securities, some with a folio and some without, are neither a fund house's nor a
  broker's (`kind_of` None). Read by the rows in order, a broker's layout would turn into a fund house's as a folio is
  added;
- `exchanged`: one transaction took one security out of an account and put another in it. That may be a merger (one
  holding, replaced: [R11-T15]), a switch between two funds, or a sale and a purchase written together; no fact tells
  them apart. When the account has held several securities only if those are two holdings, rows 3 to 8 are not read
  from it, and only a row 3 that other accounts prove still answers. TODO(BL-3005): the owner's choice.

**Across a kind** (`over_kind`): `unclear` institutions are not counted; the others all one way give that layout, two
ways (or one kept in several) `mixed`, none counted `none`.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from app.domain.institution import institution_of
from app.domain.investments.holdings import (
    BANK_ID_KEYS,
    BANK_TYPES,
    DEPOSIT_TYPES,
    AccountFacts,
    folded,
    investment_accounts,
    meta_value,
)
from app.domain.securities import is_security

__all__ = [
    "KeptAccount",
    "Kind",
    "Layout",
    "Reading",
    "Why",
    "classify",
    "holding_cash",
    "kept_accounts",
    "kind_of",
    "over_kind",
]

type Layout = Literal["account", "account_and_cash", "institution", "holding", "unclear", "mixed", "none"]
type Kind = Literal["broker", "fund_house"]
type Why = Literal[
    "folios_in_one_account",
    "folio_on_several_accounts",
    "account_per_folio",
    "several_and_single",
    "securities_beside_cash",
    "several_securities",
    "one_security_each",
    "one_security_with_cash",
    "not_enough",
    "folio_on_some",
    "exchanged",
    "no_accounts",
    "all_one_way",
    "several_ways",
    "none_counted",
]


@dataclass(frozen=True, slots=True)
class KeptAccount:
    """One account that counts (the module's rule): its direct parent in the tree, its folios, the securities it has
    held on any date (its cash position and I Bonds left out, sorted), the commodity it names as its cash position,
    and whether it is cash-only."""

    name: str
    parent: str | None
    folios: tuple[str, ...]
    securities: tuple[str, ...]
    cash_position: str | None
    cash_only: bool


@dataclass(frozen=True, slots=True)
class Reading:
    """A layout and the row or rule that gave it."""

    layout: Layout
    why: Why


def kept_accounts(
    accounts: Iterable[AccountFacts],
    day: date,
    marks: Mapping[str, bool],
    operating: Collection[str],
    parent: Mapping[str, str | None],
    i_bonds: Collection[str],
) -> dict[str, tuple[KeptAccount, ...]]:
    """Each institution's accounts that count (the module's rule), by its name, both sorted; `marks`, `operating` and
    `parent` as `investment_accounts` takes them, `i_bonds` the commodities whose kind is written as I Bond."""
    every = list(accounts)
    facts = {a.name: v for a in every if (v := meta_value(a.meta, ("institution",))) is not None}
    roles = investment_accounts(every, day, marks, operating, parent)
    out: dict[str, list[KeptAccount]] = {}
    for a in every:
        where = institution_of(a.name, facts, parent)
        if where is None or a.opened > day:
            continue
        account = _kept(a, a.name in roles, marks, operating, parent, i_bonds)
        if account is not None:
            out.setdefault(where.name, []).append(account)
    return {name: tuple(sorted(out[name], key=lambda k: k.name)) for name in sorted(out)}


def _kept(
    a: AccountFacts,
    invests: bool,
    marks: Mapping[str, bool],
    operating: Collection[str],
    parent: Mapping[str, str | None],
    i_bonds: Collection[str],
) -> KeptAccount | None:
    account_type = folded(meta_value(a.meta, ("account-type",)))
    if account_type in DEPOSIT_TYPES:
        return None
    folios = tuple(dict.fromkeys((meta_value(a.meta, ("folio",)) or "").split()))
    if not invests and not folios:
        return None
    position = (meta_value(a.meta, ("cash-position",)) or "").strip() or None

    def not_cash(codes: Iterable[str]) -> list[str]:
        return sorted(c for c in set(codes) if c != position and is_security(c, marks, operating))

    held, allowed = not_cash(a.held), not_cash(a.currencies or ())
    securities = tuple(c for c in held if c not in i_bonds)
    cash_only = not held and not allowed and bool(a.currencies or a.held)
    if not folios:
        if cash_only and (account_type in BANK_TYPES or meta_value(a.meta, BANK_ID_KEYS) is not None):
            return None  # a bank's own account, its sweep fund included (§1)
        if held and not securities:
            return None  # I Bond issues only
    return KeptAccount(a.name, parent.get(a.name), folios, securities, position, cash_only)


def kind_of(accounts: Iterable[KeptAccount]) -> Kind | None:
    """A fund house's accounts carry a `folio`, a broker's do not; None when only some do. A cash-only account with no
    folio says nothing of the kind, beside one that does."""
    every = list(accounts)
    with_folio = [a for a in every if a.folios]
    if not with_folio:
        return "broker"
    return "fund_house" if all(a.folios or a.cash_only for a in every) else None


def holding_cash(
    accounts: Iterable[KeptAccount],
    units: Mapping[tuple[str, str], Decimal],
    marks: Mapping[str, bool],
    operating: Collection[str],
) -> frozenset[str]:
    """The accounts holding cash other than zero, in `units` (`units_held` at the end of the day): money, or the
    commodity the account names as its cash position."""
    position = {a.name: a.cash_position for a in accounts}
    return frozenset(
        account
        for (account, code), n in units.items()
        if n != 0 and account in position and (code == position[account] or not is_security(code, marks, operating))
    )


def _fewest(account: KeptAccount, exchanges: Iterable[tuple[str, str, str]]) -> int:
    """The fewest holdings the account can have had: its securities, those one transaction exchanged counted as one."""
    group = {c: c for c in account.securities}
    for name, out, into in exchanges:
        if name == account.name and out in group and into in group:
            old, new = group[into], group[out]
            group = {c: new if g == old else g for c, g in group.items()}
    return len(set(group.values()))


def classify(
    accounts: Sequence[KeptAccount], cash: Collection[str], exchanges: Collection[tuple[str, str, str]]
) -> Reading:
    """The layout of one institution's `accounts` (the module's table and rules): `cash` names the accounts holding
    cash on the day (`holding_cash`), `exchanges` each (account, security out, security in) of one transaction."""
    if not accounts:
        return Reading("none", "no_accounts")
    if kind_of(accounts) is None:
        return Reading("unclear", "folio_on_some")
    fewest = {a.name: _fewest(a, exchanges) for a in accounts}
    several = [a for a in accounts if fewest[a.name] > 1]
    unsure = any(fewest[a.name] == 1 < len(a.securities) for a in accounts)
    if any(a.folios for a in accounts):
        return _fund_house([a for a in accounts if a.folios], several, unsure)
    if unsure:
        return Reading("unclear", "exchanged")
    return _broker(accounts, several, [a for a in accounts if fewest[a.name] == 1], cash)


def _fund_house(accounts: Sequence[KeptAccount], several: Sequence[KeptAccount], unsure: bool) -> Reading:
    if any(len(a.folios) > 1 for a in accounts):
        return Reading("institution", "folios_in_one_account")
    folios = {a.folios[0] for a in accounts}
    if len(folios) < len(accounts):
        return Reading("holding", "folio_on_several_accounts")
    if several and len(folios) > 1:
        return Reading("account", "account_per_folio")
    return Reading("unclear", "exchanged" if unsure else "not_enough")


def _broker(
    accounts: Sequence[KeptAccount],
    several: Sequence[KeptAccount],
    single: Sequence[KeptAccount],
    cash: Collection[str],
) -> Reading:
    if several:
        if len(single) > 1:
            return Reading("mixed", "several_and_single")
        beside = {a.parent for a in accounts if a.cash_only}
        if any(a.parent in beside for a in several):
            return Reading("account_and_cash", "securities_beside_cash")
        return Reading("account", "several_securities")
    parents = [a.parent for a in single]
    if len(set(parents)) < len(parents):
        return Reading("holding", "one_security_each")
    if len(single) == 1 and single[0].name in cash:
        return Reading("account", "one_security_with_cash")
    return Reading("unclear", "not_enough")


def over_kind(layouts: Iterable[Layout]) -> Reading:
    """The layout of a kind from its institutions' (the module's last rule)."""
    counted: set[Layout] = {layout for layout in layouts if layout != "unclear"}
    if not counted:
        return Reading("none", "none_counted")
    if len(counted) > 1 or "mixed" in counted:
        return Reading("mixed", "several_ways")
    (layout,) = counted
    return Reading(layout, "all_one_way")
