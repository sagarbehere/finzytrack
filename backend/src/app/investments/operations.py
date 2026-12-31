"""The investments slice's reads (S3001; I-investments D2's first part, B.2's `investments.holdings` and
`investments.get`, §1, §2; [OMR-1], [OMR-4], [R3-D1]; BL-3001). Light: they show what Beancount holds and compute no
money of their own ([PD]: no value, cost total, gain or price figure).

- **`investments.holdings`** (ledger, query): what you hold at the end of `as_of`, in sections. By **institution**
  (the default): one section per institution, by the `institution` fact only (`app.domain.institution`, the one
  resolver), in name order, then **"Not grouped yet"** (`not_grouped`) for the investment accounts with no fact; each
  with its accounts, where its fact is written (`written_on`; `common_parent` when one account above all of them
  carries it), its cash per currency or fund, its holdings (one row per account and commodity) and its deposits. By
  **kind** ([OMR-4]): first the institutions' cash, then one section per holding kind (the commodity's `asset-class`,
  its written value folded) in [R3-D26]'s order (ETF, Mutual fund, Stock, Bond, Treasury bill, CD, I Bond, Money
  market, Gold, Other; a deposit by its `account-type`, `cd` or `bond`), any other written value after them in
  name order, then "Kind not set" (`kind` null); each row names its institution. Which accounts are investments,
  and their units, are `app.domain.investments.holdings`' (D1's atom over every posting on or before the day).
  Sold holdings (units 0), deposits paid out (balance 0) or closed, and accounts closed by the day are left out
  unless `include_sold`. An account's cash is exactly the commodities its own `cash-position` names (owner, 2026-12-30:
  "only with the mark", BL-3003), a sweep fund among them, in its own units, then no holding; every other currency held
  by an account listed, or by any account of an institution listed, is in no section and named in `cash_not_marked`,
  but for accounts typed checking or savings.
- **`investments.get`** (ledger, query): one commodity at the end of `as_of`: its name, kind, price source and
  metadata as written; each Assets account holding it (or the one asked) with its units and institution; **its lots**
  (D1's atom, `app.domain.investments.lots`: the positions held at cost); and its newest five price lines on or before
  the day, as written (no lookup: that is B.2a's atom). A commodity the ledger does not know answers `known` false with
  nothing in it. An `account` the ledger does not declare is `ACCOUNT_UNKNOWN` (`app.ops.declared`); a declared one
  that holds none of it, of any kind (`Income:Dividends`), answers no accounts and no lots (S3001 verifier F5).

Neither has a page cursor: an answer has one row per investment account and commodity, a few hundred in a large
ledger; a page is added when a measured ledger needs one (S3001's decision).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Sequence
from decimal import Decimal
from typing import Any, Final, Literal

from pydantic import BaseModel, Field

from app.domain import account_keys
from app.domain.institution import Institution, institution_of
from app.domain.investments.holdings import (
    AccountFacts,
    Investment,
    cash_not_marked,
    cash_position,
    investment_accounts,
    may_hold_cash,
    meta_value,
    units_held,
)
from app.domain.investments.lots import lots_of
from app.domain.money import exact_context, plain
from app.domain.securities import is_security
from app.mirror.files import MirrorUnavailable
from app.mirror.listing import AssetsAccount, CommodityFacts, HoldingsFacts, MetaEntry
from app.ops.context import OpContext, unavailable
from app.ops.declared import require_declared
from app.ops.fields import CivilDate, CivilDateInput, Money, Untrusted
from app.ops.op import Op
from app.platform.errors import ErrorCode

__all__ = [
    "GET",
    "HOLDINGS",
    "OPERATIONS",
    "CashRow",
    "DepositRow",
    "GetHolding",
    "HoldingDetails",
    "HoldingRow",
    "Holdings",
    "HoldingsInput",
    "Section",
    "UnmarkedCash",
    "account_facts",
    "marks_of",
    "metadata",
]

KIND_ORDER: Final = (
    "etf",
    "mutual-fund",
    "stock",
    "bond",
    "treasury-bill",
    "cd",
    "i-bond",
    "money-market",
    "gold",
    "other",
)
"""[R3-D26]'s order of the kinds (I-investments §2, Group by Kind)."""
PRICES_SHOWN: Final = 5
"""E4: the details panel's last five prices."""


def _spellings(key: str) -> tuple[str, ...]:
    """Every spelling of a registry key (`app.domain.account_keys`: one place for them, EP-23)."""
    return next(k.spellings for k in account_keys.KEYS if k.key == key)


def metadata(entries: Iterable[MetaEntry]) -> tuple[tuple[str, str | None], ...]:
    """A row's metadata as `meta_value` reads it."""
    return tuple((e.key.text, None if e.value is None else e.value.text) for e in entries)


def _folded(value: str | None) -> str | None:
    if value is None or not (text := value.strip().casefold()):
        return None
    return text


# -- models -----------------------------------------------------------------------------------------------------------


class HoldingsInput(BaseModel, frozen=True, extra="forbid"):
    """The day and the grouping."""

    as_of: CivilDateInput = Field(description="What you hold at the end of this day (YYYY-MM-DD).")
    group_by: Literal["institution", "kind"] = Field(
        default="institution", description="One section per institution (by its `institution` fact), or per kind."
    )
    include_sold: bool = Field(
        default=False, description="Also list holdings sold to zero, deposits paid out and closed accounts."
    )


class InstitutionInfo(BaseModel, frozen=True):
    """An institution: its name as written, the accounts whose `open` carries it for this section's accounts, and,
    when that is one account, that account, which is or is above every account of the section (null: the fact is
    written on several accounts)."""

    name: Untrusted
    written_on: list[Untrusted]
    common_parent: Untrusted | None


class CashRow(BaseModel, frozen=True):
    """One commodity held as cash at the day, summed over `accounts`, each of which names it in its `cash-position`: a
    currency, or a sweep fund in its own units (never added to a currency); in Beancount's notation; may be 0."""

    commodity: str
    units: Money
    accounts: list[Untrusted]
    institution: Untrusted | None


class HoldingRow(BaseModel, frozen=True):
    """One commodity in one account: its units at the day exactly as Beancount holds them (`15.312`, never rounded),
    its `name` and kind (`asset-class`, folded; null: not set), the account's booking method (null: the ledger's
    default), its price source (`fetch-symbol`, or bean-price's `price`; null: none), the account's folios, and the
    account's institution."""

    account: Untrusted
    commodity: str
    name: Untrusted | None
    kind: Untrusted | None
    units: Money
    booking: str | None
    price_source: Untrusted | None
    folios: list[Untrusted]
    institution: Untrusted | None


class Balance(BaseModel, frozen=True):
    commodity: str
    units: Money


class DepositRow(BaseModel, frozen=True):
    """A deposit (`account-type` cd or bond): what it holds at the day (its balance, interest compounded into it
    included), its type, the day it opened, and its rate, maturity and where its interest lands as written (null:
    not written). Its principal is not here (I-investments B.2a: M2's atom)."""

    account: Untrusted
    kind: Literal["cd", "bond"]
    balances: list[Balance]
    opened: CivilDate
    rate: Untrusted | None
    matures: Untrusted | None
    paid_into: Untrusted | None
    institution: Untrusted | None


class Section(BaseModel, frozen=True):
    """One section. By institution: `institution` set, or `not_grouped` true for the accounts with no fact. By kind:
    `kind` the folded `asset-class` value, `cd` or `bond` for deposits, `cash` for the institutions' cash, null for
    "Kind not set"."""

    institution: InstitutionInfo | None
    not_grouped: bool
    kind: Untrusted | None
    accounts: list[Untrusted]
    cash: list[CashRow]
    holdings: list[HoldingRow]
    deposits: list[DepositRow]


class UnmarkedCash(BaseModel, frozen=True):
    """An account holding money that no section counts, the currencies it is in, and the account's institution (null:
    none written)."""

    account: Untrusted
    institution: Untrusted | None
    commodities: list[str]


class Holdings(BaseModel, frozen=True):
    """What you hold at the end of `as_of`, in sections (the module's docstring). `cash_not_marked`: the money left out
    of every section's cash, because the account's own `open` does not name its currency in `cash-position`: in the
    accounts listed, those holding securities included, and in every other account of an institution listed. Accounts
    whose `account-type` is checking or savings are not listed here, whatever they hold. Naming the currency in
    `cash-position` (`cash-position: USD`; several separated by spaces, as `"USD SPAXX"`) counts it."""

    as_of: CivilDate
    group_by: Literal["institution", "kind"]
    sections: list[Section]
    cash_not_marked: list[UnmarkedCash]


# -- investments.holdings ----------------------------------------------------------------------------------------------


def account_facts(a: AssetsAccount) -> AccountFacts:
    """The mirror's account as the domain's rules take it."""
    return AccountFacts(a.name, a.open_date, a.currencies, metadata(a.meta), a.held)


def _chosen(day: dt.date, include_sold: bool) -> Any:
    def choose(facts: HoldingsFacts) -> list[str]:
        shown = _investments(facts, day, include_sold)
        return [*shown, *(name for name in _may_hold_cash(facts, day, include_sold, shown) if name not in shown)]

    return choose


def marks_of(facts: HoldingsFacts) -> dict[str, bool]:
    """The mirror's `is_currency` mark of every code it has a row for."""
    return {code: c.is_currency for code, c in facts.commodities.items()}


def _closed(facts: HoldingsFacts, day: dt.date) -> set[str]:
    return {a.name for a in facts.accounts if a.close_date is not None and a.close_date <= day}


def _investments(facts: HoldingsFacts, day: dt.date, include_sold: bool) -> dict[str, Investment]:
    found = investment_accounts(
        (account_facts(a) for a in facts.accounts), day, marks_of(facts), facts.operating, facts.parent
    )
    closed = _closed(facts, day)
    return {n: i for n, i in found.items() if include_sold or n not in closed}


def _may_hold_cash(
    facts: HoldingsFacts, day: dt.date, include_sold: bool, shown: dict[str, Investment]
) -> dict[str, Institution | None]:
    closed = _closed(facts, day)
    found = may_hold_cash((account_facts(a) for a in facts.accounts), day, shown, facts.parent)
    return {n: where for n, where in found.items() if include_sold or n not in closed}


class _Rows:
    """The rows of every investment account, built once and grouped by either rule."""

    def __init__(self, facts: HoldingsFacts, day: dt.date, include_sold: bool, units: dict[tuple[str, str], Decimal]):
        self.invest = _investments(facts, day, include_sold)
        self.accounts = {a.name: a for a in facts.accounts}
        self.commodities = facts.commodities
        marks, operating = marks_of(facts), facts.operating
        self.cash: dict[tuple[str | None, str], tuple[Decimal, list[str]]] = {}
        self.holdings: list[tuple[str | None, HoldingRow]] = []
        self.deposits: list[tuple[str | None, DepositRow]] = []
        exact = exact_context()
        by_account: dict[str, list[tuple[str, Decimal]]] = {}
        for (account, code), n in units.items():
            by_account.setdefault(account, []).append((code, n))
        for name, inv in self.invest.items():
            where = None if inv.institution is None else inv.institution.name
            held = by_account.get(name, [])
            if inv.role == "deposit":
                row = self._deposit(name, held, where)
                if include_sold or self._deposit_shown(name, held, day):
                    self.deposits.append((where, row))
                continue
            named = cash_position(metadata(self.accounts[name].meta))
            for code, n in held:
                if code in named:
                    total, names = self.cash.get((where, code), (Decimal(0), []))
                    self.cash[(where, code)] = (n if not names else exact.add(total, n), [*names, name])
                elif is_security(code, marks, operating) and (n != 0 or include_sold):
                    self.holdings.append((where, self._holding(name, code, n, where)))

    def _deposit_shown(self, name: str, held: Sequence[tuple[str, Decimal]], day: dt.date) -> bool:
        a = self.accounts[name]
        paid_out = bool(held) and all(n == 0 for _, n in held)
        return not paid_out and (a.close_date is None or a.close_date > day)

    def _deposit(self, name: str, held: Sequence[tuple[str, Decimal]], where: str | None) -> DepositRow:
        a = self.accounts[name]
        meta = metadata(a.meta)
        kind = _folded(meta_value(meta, ("account-type",)))
        return DepositRow(
            account=name,
            kind="bond" if kind == "bond" else "cd",
            balances=[Balance(commodity=c, units=plain(n)) for c, n in held],
            opened=a.open_date.isoformat(),
            rate=meta_value(meta, _spellings("interest-rate")),
            matures=meta_value(meta, _spellings("maturity-date")),
            paid_into=meta_value(meta, _spellings("paid-into")),
            institution=where,
        )

    def _holding(self, name: str, code: str, n: Decimal, where: str | None) -> HoldingRow:
        a = self.accounts[name]
        c = self.commodities.get(code)
        cmeta = () if c is None else metadata(c.meta)
        folios = meta_value(metadata(a.meta), _spellings("folio"))
        return HoldingRow(
            account=name,
            commodity=code,
            name=meta_value(cmeta, _spellings("name")),
            kind=_folded(meta_value(cmeta, _spellings("asset-class"))),
            units=plain(n),
            booking=a.booking,
            price_source=meta_value(cmeta, _spellings("fetch-symbol")),
            folios=[] if folios is None else folios.split(),
            institution=where,
        )

    def cash_rows(self) -> list[CashRow]:
        """Per institution (by name, none last), then currency."""
        order = sorted(self.cash, key=lambda k: (k[0] is None, (k[0] or "").casefold(), k[0] or "", k[1]))
        return [
            CashRow(commodity=code, units=plain(n), accounts=names, institution=where)
            for where, code in order
            for n, names in (self.cash[(where, code)],)
        ]


def _section_of_institution(name: str, members: list[str], institutions: dict[str, Institution]) -> InstitutionInfo:
    """The section's institution; `common_parent` is the one account carrying the fact when there is one: every
    member is that account or below it, since each takes the fact from itself or an account above it."""
    written = sorted({institutions[m].written_on for m in members})
    (only, *more) = written
    return InstitutionInfo(name=name, written_on=written, common_parent=None if more else only)


def _by_institution(rows: _Rows) -> list[Section]:
    institutions = {n: i.institution for n, i in rows.invest.items() if i.institution is not None}
    names = sorted({i.name for i in institutions.values()}, key=lambda s: (s.casefold(), s))
    cash = rows.cash_rows()
    out: list[Section] = []
    for where in [*names, None]:
        members = [n for n, i in rows.invest.items() if (i.institution and i.institution.name) == where]
        if not members:
            continue
        out.append(
            Section(
                institution=None if where is None else _section_of_institution(where, members, institutions),
                not_grouped=where is None,
                kind=None,
                accounts=members,
                cash=[c for c in cash if c.institution == where],
                holdings=[h for w, h in rows.holdings if w == where],
                deposits=[d for w, d in rows.deposits if w == where],
            )
        )
    return out


def _kind_key(kind: str | None) -> tuple[int, str]:
    if kind is None:
        return (2, "")
    return (0, f"{KIND_ORDER.index(kind):02}") if kind in KIND_ORDER else (1, kind)


def _by_kind(rows: _Rows) -> list[Section]:
    out: list[Section] = []
    cash = rows.cash_rows()
    if cash:
        out.append(_kind_section("cash", cash=cash))
    kinds: dict[str | None, tuple[list[HoldingRow], list[DepositRow]]] = {}
    for _, h in rows.holdings:
        kinds.setdefault(h.kind, ([], []))[0].append(h)
    for _, d in rows.deposits:
        kinds.setdefault(d.kind, ([], []))[1].append(d)
    for kind in sorted(kinds, key=_kind_key):
        holdings, deposits = kinds[kind]
        out.append(_kind_section(kind, holdings=holdings, deposits=deposits))
    return out


def _kind_section(
    kind: str | None,
    *,
    cash: Sequence[CashRow] = (),
    holdings: Sequence[HoldingRow] = (),
    deposits: Sequence[DepositRow] = (),
) -> Section:
    accounts = sorted(
        {*(a for c in cash for a in c.accounts), *(h.account for h in holdings), *(d.account for d in deposits)}
    )
    return Section(
        institution=None,
        not_grouped=False,
        kind=kind,
        accounts=accounts,
        cash=list(cash),
        holdings=list(holdings),
        deposits=list(deposits),
    )


def holdings(ctx: OpContext, inp: HoldingsInput) -> Holdings:
    day = dt.date.fromisoformat(inp.as_of)
    read = ctx.read().reader.holdings(day, _chosen(day, inp.include_sold))
    if isinstance(read, MirrorUnavailable):
        raise unavailable(read)
    facts, postings = read
    units = units_held(postings)
    rows = _Rows(facts, day, inp.include_sold, units)
    sections = _by_institution(rows) if inp.group_by == "institution" else _by_kind(rows)
    asked = _may_hold_cash(facts, day, inp.include_sold, rows.invest)
    unmarked = cash_not_marked(
        (account_facts(a) for a in facts.accounts), asked, units, marks_of(facts), facts.operating
    )
    return Holdings(
        as_of=inp.as_of,
        group_by=inp.group_by,
        sections=sections,
        cash_not_marked=[
            UnmarkedCash(account=name, institution=_institution_name(asked[name]), commodities=list(codes))
            for name, codes in unmarked.items()
        ],
    )


HOLDINGS = Op(
    name="investments.holdings",
    version=1,
    kind="query",
    scope="ledger",
    summary=(
        "What you hold at the end of a day, by institution (each account's institution metadata, or the nearest account"
        " above it; those with none as not grouped) or by kind: each section's cash per currency or fund, holdings with"
        " exact units, and deposits. Money an account does not mark as investment cash (cash-position) is left out and"
        " named. No values, costs or gains."
    ),
    input=HoldingsInput,
    output=Holdings,
    errors=(),
    run=holdings,
    use_for=("investments.holdings",),
    not_for=("accounts.balance",),
)


# -- investments.get ---------------------------------------------------------------------------------------------------


class GetHolding(BaseModel, frozen=True, extra="forbid"):
    """The commodity, the day, and optionally one account."""

    commodity: str = Field(min_length=1, max_length=200, description="The commodity's code, as the ledger writes it.")
    as_of: CivilDateInput = Field(description="At the end of this day (YYYY-MM-DD).")
    account: str | None = Field(
        default=None, min_length=1, max_length=1000, description="Only this Assets account (its exact name)."
    )


class AccountUnits(BaseModel, frozen=True):
    account: Untrusted
    units: Money
    institution: Untrusted | None


class LotItem(BaseModel, frozen=True):
    """One lot at the day, as Beancount holds it: units, cost per unit and its currency, acquisition date, label, and
    the exact total cost (null when the cost has no number)."""

    account: Untrusted
    units: Money
    cost: Money | None
    cost_currency: str | None
    acquired: CivilDate | None
    label: Untrusted | None
    total_cost: Money | None


class MetaItem(BaseModel, frozen=True):
    key: Untrusted
    value: Untrusted | None


class PriceItem(BaseModel, frozen=True):
    date: CivilDate
    number: Money
    currency: str


class HoldingDetails(BaseModel, frozen=True):
    """One commodity at the end of `as_of` (the module's docstring)."""

    commodity: str
    known: bool
    name: Untrusted | None
    kind: Untrusted | None
    price_source: Untrusted | None
    metadata: list[MetaItem]
    accounts: list[AccountUnits]
    lots: list[LotItem]
    prices: list[PriceItem]


def get_holding(ctx: OpContext, inp: GetHolding) -> HoldingDetails:
    day = dt.date.fromisoformat(inp.as_of)
    code = inp.commodity
    asked = inp.account

    def choose(facts: HoldingsFacts) -> list[str]:
        names = [a.name for a in facts.accounts if code in a.held]
        return [n for n in names if n == asked] if asked is not None else names

    reader = ctx.read().reader
    read = reader.holdings(day, choose, code)
    if isinstance(read, MirrorUnavailable):
        raise unavailable(read)
    facts, postings = read
    if asked is not None and all(a.name != asked for a in facts.accounts):
        require_declared(reader, (asked,))  # not an Assets account: declared (no holdings), else ACCOUNT_UNKNOWN
    prices = reader.last_prices(code, day, PRICES_SHOWN)
    if isinstance(prices, MirrorUnavailable):
        raise unavailable(prices)
    row: CommodityFacts | None = facts.commodities.get(code)
    meta = () if row is None else metadata(row.meta)
    named = {a.name: v for a in facts.accounts if (v := meta_value(metadata(a.meta), ("institution",))) is not None}
    units = units_held(postings)
    return HoldingDetails(
        commodity=code,
        known=row is not None or any(code in a.held for a in facts.accounts),
        name=meta_value(meta, _spellings("name")),
        kind=_folded(meta_value(meta, _spellings("asset-class"))),
        price_source=meta_value(meta, _spellings("fetch-symbol")),
        metadata=[MetaItem(key=k, value=v) for k, v in meta],
        accounts=[
            AccountUnits(
                account=a, units=plain(n), institution=_institution_name(institution_of(a, named, facts.parent))
            )
            for (a, _), n in units.items()
            if n != 0
        ],
        lots=[
            LotItem(
                account=lot.account,
                units=plain(lot.units),
                cost=None if lot.cost is None else plain(lot.cost),
                cost_currency=lot.cost_currency,
                acquired=None if lot.acquired is None else lot.acquired.isoformat(),
                label=lot.label,
                total_cost=None if lot.total_cost is None else plain(lot.total_cost),
            )
            for lot in lots_of(postings)
            if lot.cost_currency is not None
        ],
        prices=[PriceItem(date=p.date.isoformat(), number=p.number, currency=p.currency) for p in prices],
    )


def _institution_name(where: Institution | None) -> str | None:
    return None if where is None else where.name


GET = Op(
    name="investments.get",
    version=1,
    kind="query",
    scope="ledger",
    summary=(
        "One holding at the end of a day: its name, kind, price source and metadata, the units each account holds,"
        " its lots (units, cost per unit, date, label, total cost) and its newest price lines. No values or gains."
    ),
    input=GetHolding,
    output=HoldingDetails,
    errors=(ErrorCode.ACCOUNT_UNKNOWN,),
    run=get_holding,
    use_for=("investments.holding",),
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (HOLDINGS, GET)
