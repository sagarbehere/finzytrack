"""`investments.layouts` (S3003; I-investments D3, B.2's row and table, §1 "Ledger plugins Finzytrack adapts to", B.3):
how the ledger keeps an institution's accounts, so that Bring in, Buy and the CAS matcher follow the ledger's own way
and impose none. Light: it reads structure and stated facts, and answers no figure.

- **One institution** (`institution`, its name as written, spaces around it trimmed) or **every institution of a kind**
  (`kind`: a `fund_house` is one whose accounts carry a `folio`, a `broker` one whose do not). The rules, their rows
  and every `why` are `app.domain.investments.layouts`'. An institution the ledger does not have, or one with only
  deposits, I Bonds or its bank's own accounts, answers `none` with no institution listed.
- **Each institution's accounts are listed with what was read of them**, so the window can say how each is kept and a
  person can see why.
- **`plugins`**: the ledger's own `plugin` lines that check how many commodities an account holds or that every account
  is used, the two whose checks an account Finzytrack opens can fail ([RR-T15]), with the configuration as written and
  the `checks` each runs (`CHECKS`). Beancount's strict bundle, `beancount.plugins.pedantic`, runs both (owner,
  2026-12-30, BL-3006), its configuration passed to each; no other plugin Beancount ships runs either, `auto` included
  (`engine/tests/ledger/test_bundled_plugins.py`, against the installed Beancount). A plugin of the user's own that
  runs them is not known to (its name is all the ledger says of it).
"""

from __future__ import annotations

from typing import Any, Final, Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.domain.investments.holdings import folded, meta_value
from app.domain.investments.layouts import (
    Cash,
    KeptAccount,
    Kind,
    Layout,
    Reading,
    Why,
    classify,
    kept_accounts,
    kind_of,
    over_kind,
)
from app.investments.operations import account_facts, marks_of, metadata
from app.mirror.files import MirrorUnavailable
from app.mirror.listing import HoldingsFacts
from app.ops.context import OpContext, unavailable
from app.ops.fields import Untrusted
from app.ops.op import Op

__all__ = ["CHECKS", "LAYOUTS", "OPERATIONS", "InstitutionLayout", "Layouts", "LayoutsInput"]

type Check = Literal["one_commodity", "no_unused"]
CHECKS: Final[tuple[tuple[str, tuple[Check, ...]], ...]] = (
    ("beancount.plugins.onecommodity", ("one_commodity",)),
    ("beancount.plugins.nounused", ("no_unused",)),
    ("beancount.plugins.pedantic", ("one_commodity", "no_unused")),
)
"""[RR-T15]: the plugins Finzytrack adapts to, and which of the two checks each runs (Beancount's own source)."""


class LayoutsInput(BaseModel, frozen=True, extra="forbid"):
    """One institution, or one kind of them."""

    institution: str | None = Field(
        default=None, max_length=1000, description="One institution: its name as the ledger writes it."
    )
    kind: Literal["broker", "fund_house"] | None = Field(
        default=None,
        description="Every institution of a kind instead: fund_house (its accounts carry a folio) or broker.",
    )

    @model_validator(mode="after")
    def _one(self) -> Self:
        if (self.institution is None) == (self.kind is None) or not (self.institution or self.kind or "").strip():
            msg = "give an institution (its name, not empty) or a kind, one of them"
            raise ValueError(msg)
        return self


WHY: Final = (
    "Why. The layout's own reason: folios_in_one_account, folio_on_several_accounts (one account per fund),"
    " account_per_folio, several_and_single (some accounts of one holding, one of several), securities_beside_cash,"
    " several_securities (several in one account), one_security_each. Why unclear: folio_on_some (only some accounts"
    " carry a folio); exchanged (one transaction replaced a security by another: a merger or a switch, the ledger does"
    " not say); cash_elsewhere (the marked cash account is not beside the securities); cash_not_marked (a money"
    " account that names no currency of its own in cash-position, so whose cash it is is not known); not_enough (too"
    " few holdings to tell, or an unused account that does not fit). No accounts: no_accounts. Across a kind:"
    " all_one_way, several_ways, all_unclear."
)


class LayoutAccount(BaseModel, frozen=True):
    """One account the layout was read from: its folios, the securities it has held on any date (not its cash
    position, nor I Bonds), and its `cash` when it holds only money: marked, its `cash-position` naming a commodity
    it holds, or not (null: an account for securities)."""

    account: Untrusted
    folios: list[Untrusted]
    securities: list[str]
    cash: Cash | None


class InstitutionLayout(BaseModel, frozen=True):
    """How one institution's accounts are kept: `kind` is null when only some of its accounts carry a folio."""

    institution: Untrusted
    kind: Kind | None
    layout: Layout
    why: Why = Field(description=WHY)
    accounts: list[LayoutAccount]


class LedgerPlugin(BaseModel, frozen=True):
    """One of the ledger's `plugin` lines, its configuration as written (null: none), and the checks it runs:
    `one_commodity` (an account holds one commodity) and `no_unused` (every account is used)."""

    name: str
    config: Untrusted | None
    checks: list[Check]


class Layouts(BaseModel, frozen=True):
    """The layout asked for, the reason, each institution it was read from in name order, and the ledger's `plugin`
    lines that check how accounts are kept (the module's docstring)."""

    layout: Layout
    why: Why = Field(description=WHY)
    institutions: list[InstitutionLayout]
    plugins: list[LedgerPlugin]


def _i_bonds(facts: HoldingsFacts) -> frozenset[str]:
    return frozenset(
        code
        for code, c in facts.commodities.items()
        if folded(meta_value(metadata(c.meta), ("asset-class",))) == "i-bond"
    )


def _asked(facts: HoldingsFacts, inp: LayoutsInput) -> dict[str, tuple[KeptAccount, ...]]:
    kept = kept_accounts(
        (account_facts(a) for a in facts.accounts), marks_of(facts), facts.operating, facts.parent, _i_bonds(facts)
    )
    if inp.institution is not None:
        name = inp.institution.strip()
        return {n: accounts for n, accounts in kept.items() if n == name}
    return {n: accounts for n, accounts in kept.items() if kind_of(accounts) == inp.kind}


def layouts(ctx: OpContext, inp: LayoutsInput) -> Layouts:
    def choose(facts: HoldingsFacts) -> list[tuple[str, str]]:
        several = (a for accounts in _asked(facts, inp).values() for a in accounts if len(a.securities) > 1)
        return [(a.name, code) for a in several for code in a.securities]

    read = ctx.read().reader.layouts(choose)
    if isinstance(read, MirrorUnavailable):
        raise unavailable(read)
    exchanged: dict[str, list[tuple[str, str]]] = {}
    for account, out, into in read.exchanges:
        exchanged.setdefault(account, []).append((out, into))
    checks = dict(CHECKS)
    found: list[InstitutionLayout] = []
    for name, accounts in _asked(read.facts, inp).items():
        got = classify(accounts, exchanged)
        found.append(
            InstitutionLayout(
                institution=name,
                kind=kind_of(accounts),
                layout=got.layout,
                why=got.why,
                accounts=[
                    LayoutAccount(account=a.name, folios=list(a.folios), securities=list(a.securities), cash=a.cash)
                    for a in accounts
                ],
            )
        )
    if inp.kind is not None:
        overall = over_kind(i.layout for i in found)
    else:
        overall = Reading(found[0].layout, found[0].why) if found else classify((), {})
    return Layouts(
        layout=overall.layout,
        why=overall.why,
        institutions=found,
        plugins=[
            LedgerPlugin(name=p.name, config=p.config, checks=list(checks[p.name]))
            for p in read.plugins
            if p.name in checks
        ],
    )


LAYOUTS = Op(
    name="investments.layouts",
    version=1,
    kind="query",
    scope="ledger",
    summary=(
        "How the ledger keeps an institution's investment accounts, or those of every broker or fund house: one account"
        " for everything (account), securities with cash apart (account_and_cash), one for all its folios"
        " (institution), one per holding (holding), in several ways (mixed), or not clearly shown by the ledger"
        " (unclear: ask the user); none: no such accounts. Lists the accounts it was read from, and the plugin lines"
        " that limit how accounts are kept."
    ),
    input=LayoutsInput,
    output=Layouts,
    errors=(),
    run=layouts,
    use_for=("investments.layouts",),
)

OPERATIONS: Final[tuple[Op[Any, Any], ...]] = (LAYOUTS,)
