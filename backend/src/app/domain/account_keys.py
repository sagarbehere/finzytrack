"""The account metadata keys Finzytrack recognises: their spellings, labels, kinds and known values, and when each
applies to an account (A-accounts G1, G2, G4, G5, T18, MR15, BI-Q2, MR3-24; ADR-0026; v0.3's `FIELDS` of
`metadata_vocabulary.py` as the model; S0325, S0327).

Recognition, never validation: nothing here refuses a key or a value. It tells which of an account's own keys are the
investment keys (`accounts.get`'s `recognised`), under which spelling the ledger wrote each, and whether it applies to
that account, so the details panel can say "Not used for a savings account" (v0.3 7.14) and Edit can keep a value
under the spelling found (T18). The same records are `metadata.vocabulary`'s fields (S0327, AC1d): the label, the
one-line hint of what the key is used for, the kind (how a form edits it), a list field's known values with their
labels, and an account field's allowed kinds. One registry, read by the `accounts` slice (`recognised`; AC3 sends
each set item's `spellings` from here, so the engine's rename refusal holds, S0326) and the `metadata` slice; owned
with Investments, which extends it.

- **Spellings** (ADR-0026): every key is kebab-case; the keys v0.3 wrote in snake_case before the contract
  (`interest_rate`, `maturity_date`, `interest_account`, `dividend_of`) are read under that spelling too. An account
  may carry both spellings of one key; each is its own recognised item (Edit says "Two spellings of …").
- **Where a key is written** (I-investments [JR2-T11]; S3001): on an account's `open`, on a `commodity`, or on a
  transaction (`deposit`, `starting-holdings`, `dividend-of`, which an Income account's `open` may carry too: one
  record for each place). Only the `open` keys are an account's recognised keys.
- **Which accounts an `open` key belongs to** (G5, as v0.3's metadata review; conventions §1, BL-0645, S2000): the cash
  keys belong to an Assets account that is `cash_only`, the complement of "holds or allows a security"
  (`app.domain.securities`, the one predicate): no commodity its own `open` names and none it or an account under it
  has a posting in may be a security. A code with no commodity row is money only when it is an operating currency or
  was ever a country's money in ISO 4217 (`app.domain.cash_codes`, the mirror's list: a new EUR or BEF account is in
  scope; an `open` naming gold, `XAU`, or an unrowed fund code is not), so "any currency" is in scope until the account
  holds a security. The security keys (`folio`, `demat-account`; [JR-M5], [RR-T14]) belong to an Assets account that
  holds or allows one, the predicate itself, so `cash_only` and `holds_security` are never both true or both false for
  one Assets account ([R15-T4]). `cash-position` (what a broker's statement lists as cash in this account, a list: a
  currency, a sweep fund; the only thing that makes money investment cash, BL-3003; read by
  `app.domain.investments.holdings.cash_position` alone) belongs to any Assets account: a broker's cash account, which
  may hold the sweep fund's units, and a one-account broker, which holds securities (S3001 verifier F1). `institution`
  belongs to every Assets and Liabilities account (I-investments §1). The income keys belong to an Income account. The
  kind is the mirror's canonical kind (ADR-0024), never read from a name.
- **Conditions:** a key that needs another key's value applies only while the account carries that key (under any
  spelling) with one of the listed values, compared with spaces trimmed and the case folded (v0.3: `Savings` and
  ` savings ` name `savings`). A condition names a list key and only values on its list.
- **Kinds:** `list` (one of the known values), `text`, `date` (a Beancount date), `month` (a year and month,
  `2024-03`), `number`, `percent` (written as typed, `4.50%`, until AC3 writes a plain number: BL-0647), `account` (an
  existing account of `account_kinds`), `commodity`. `many`: the value holds several, separated by single spaces
  (`folio`, as `ofx-bank-id`; `cash-position`; ADR-0026 (3) and its amendments of 2026-12-30).
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Literal

from app.domain.accounts import ASSETS, INCOME, KINDS, AccountKind
from app.domain.securities import holds_or_allows_security

__all__ = [
    "KEYS",
    "AccountKey",
    "Applies",
    "AppliesTo",
    "Directive",
    "FieldKind",
    "KnownValue",
    "Recognised",
    "Requires",
    "applies_to",
    "read_as",
    "recognised",
]

type Applies = Literal["cash", "income", "security", "assets", "held", "commodity", "transaction"]
"""Where a key is written and, on an `open`, which accounts it belongs to (the module's docstring): `cash` an Assets
account holding only money, `security` an Assets account that holds or allows a security, `assets` any Assets
account, `held` any Assets or Liabilities account, `income` an Income account; `commodity` a `commodity` directive;
`transaction` a transaction."""
type Directive = Literal["open", "commodity", "transaction"]
type FieldKind = Literal["list", "text", "date", "month", "number", "percent", "account", "commodity"]


@dataclass(frozen=True, slots=True)
class KnownValue:
    """One value of a list key as Finzytrack writes it, and its label."""

    value: str
    label: str


@dataclass(frozen=True, slots=True)
class Requires:
    """The other key a key needs, and the values of it under which the key applies (in that key's list order)."""

    key: str
    values: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AccountKey:
    """One recognised key: its kebab-case name, every spelling read (the kebab-case one first), where it is written
    and which accounts it belongs to (`applies`), its label, hint and kind, a list key's known values, an account
    key's allowed kinds, the other key and values it needs (None: none), and whether it holds several values
    separated by spaces (`many`)."""

    key: str
    spellings: tuple[str, ...]
    applies: Applies
    label: str
    hint: str
    kind: FieldKind
    values: tuple[KnownValue, ...] = ()
    requires: Requires | None = None
    account_kinds: tuple[AccountKind, ...] = ()
    many: bool = False


@dataclass(frozen=True, slots=True)
class AppliesTo:
    """Where a key of `Applies` is written, and on an `open` the canonical kinds it belongs to and whether only to an
    account holding only money (`cash_only`) or only to one that holds or allows a security (`holds_security`); both
    false: any account of those kinds. A commodity or transaction key names no kind."""

    directive: Directive
    kinds: tuple[AccountKind, ...]
    cash_only: bool
    holds_security: bool


def applies_to(applies: Applies) -> AppliesTo:
    """Where a key of `applies` is written and which accounts it belongs to (the module's docstring)."""
    match applies:
        case "cash":
            return AppliesTo("open", (ASSETS,), cash_only=True, holds_security=False)
        case "security":
            return AppliesTo("open", (ASSETS,), cash_only=False, holds_security=True)
        case "assets":
            return AppliesTo("open", (ASSETS,), cash_only=False, holds_security=False)
        case "held":
            return AppliesTo("open", (ASSETS, KINDS[1]), cash_only=False, holds_security=False)
        case "income":
            return AppliesTo("open", (INCOME,), cash_only=False, holds_security=False)
        case "commodity" | "transaction":
            return AppliesTo(applies, (), cash_only=False, holds_security=False)


KEYS: Final[tuple[AccountKey, ...]] = (
    AccountKey(
        "account-type",
        ("account-type",),
        "cash",
        "Account type",
        "Used for: grouping your cash and deposits, and interest earned, in your dashboards.",
        "list",
        (
            KnownValue("checking", "Checking"),
            KnownValue("savings", "Savings"),
            KnownValue("cd", "CD or fixed deposit"),
            KnownValue("bond", "Bond"),
            KnownValue("cash", "Cash"),
        ),
    ),
    AccountKey(
        "interest-rate",
        ("interest-rate", "interest_rate"),
        "cash",
        "Interest rate",
        "Used for: the stated rate, in your dashboards.",
        "percent",
        requires=Requires("account-type", ("checking", "savings", "cd", "bond")),
    ),
    AccountKey(
        "maturity-date",
        ("maturity-date", "maturity_date"),
        "cash",
        "Matures on",
        "Used for: the maturity date, in your dashboards.",
        "date",
        requires=Requires("account-type", ("cd", "bond")),
    ),
    AccountKey(
        "interest-account",
        ("interest-account", "interest_account"),
        "cash",
        "Interest income account",
        "Used for: interest earned, in your dashboards. The Income account that records this account's interest.",
        "account",
        requires=Requires("account-type", ("savings", "cd", "bond")),
        account_kinds=(INCOME,),
    ),
    AccountKey(
        "income-type",
        ("income-type",),
        "income",
        "Income type",
        "Used for: telling interest from dividends, in your dashboards.",
        "list",
        (
            KnownValue("interest", "Interest"),
            KnownValue("dividend", "Dividend"),
            KnownValue("capital-gains", "Capital gains"),
            KnownValue("rental", "Rental"),
            KnownValue("royalty", "Royalty"),
            KnownValue("business", "Business"),
            KnownValue("salary", "Salary"),
            KnownValue("other", "Other"),
        ),
    ),
    AccountKey(
        "dividend-of",
        ("dividend-of", "dividend_of"),
        "income",
        "Dividends of",
        "Used for: dividends in your returns. The commodity that pays them.",
        "commodity",
        requires=Requires("income-type", ("dividend",)),
    ),
    # Investments' keys (I-investments B.2's `metadata.vocabulary` row; ADR-0026 (3), (6), (8)-(10); S3001)
    AccountKey(
        "folio",
        ("folio",),
        "security",
        "Folio",
        "Used for: matching a CAS to this account. One folio number, or several separated by spaces.",
        "text",
        many=True,
    ),
    AccountKey(
        "demat-account",
        ("demat-account",),
        "security",
        "Demat account",
        "Used for: matching a demat statement to this account.",
        "text",
    ),
    AccountKey(
        "cash-position",
        ("cash-position",),
        "assets",
        "Counted as cash",
        "Used for: marking your broker's cash. The currencies and funds its statement lists as cash, separated by"
        " spaces.",
        "commodity",
        many=True,
    ),
    AccountKey(
        "paid-into",
        ("paid-into",),
        "cash",
        "Interest lands in",
        "Used for: the account this deposit's interest is paid into.",
        "account",
        requires=Requires("account-type", ("cd", "bond")),
        account_kinds=(ASSETS,),
    ),
    AccountKey(
        "renewed-from",
        ("renewed-from",),
        "cash",
        "Renewed from",
        "Used for: the deposit term this one renewed.",
        "account",
        requires=Requires("account-type", ("cd", "bond")),
        account_kinds=(ASSETS,),
    ),
    AccountKey(
        "institution",
        ("institution",),
        "held",
        "Held at",
        "Used for: grouping your holdings by where they are held and who sends their statement.",
        "text",
    ),
    AccountKey("name", ("name",), "commodity", "Name", "Used for: a readable name next to the code.", "text"),
    AccountKey(
        "asset-class",
        ("asset-class",),
        "commodity",
        "Kind",
        "Used for: grouping your holdings by kind, and allocation in your dashboards.",
        "list",
        (
            KnownValue("stock", "Stock"),
            KnownValue("etf", "ETF"),
            KnownValue("mutual-fund", "Mutual fund"),
            KnownValue("bond", "Bond"),
            KnownValue("treasury-bill", "Treasury bill"),
            KnownValue("cd", "CD"),
            KnownValue("i-bond", "I Bond"),
            KnownValue("money-market", "Money market"),
            KnownValue("gold", "Gold"),
            KnownValue("other", "Other"),
        ),
    ),
    AccountKey(
        "exposure",
        ("exposure",),
        "commodity",
        "Exposure",
        "Used for: allocation by exposure in your dashboards.",
        "list",
        (
            KnownValue("equity", "Equity"),
            KnownValue("debt", "Debt"),
            KnownValue("hybrid", "Hybrid"),
            KnownValue("gold", "Gold"),
            KnownValue("cash", "Cash"),
            KnownValue("real-estate", "Real estate"),
        ),
    ),
    AccountKey(
        "fetch-symbol",
        ("fetch-symbol", "fetch_symbol", "price"),
        "commodity",
        "Price source",
        "Used for: Update prices. The symbol or scheme code a price service knows this holding by.",
        "text",
    ),
    AccountKey("isin", ("isin",), "commodity", "ISIN", "Used for: matching statements to this holding.", "text"),
    AccountKey(
        "issue-date",
        ("issue-date", "issue_date"),
        "commodity",
        "Issue month",
        "Used for: an I Bond's value, from the month it was issued.",
        "month",
        requires=Requires("asset-class", ("i-bond",)),
    ),
    AccountKey(
        "denomination",
        ("denomination",),
        "commodity",
        "Face value per unit",
        "Used for: an I Bond's value. One unit is one dollar of face value.",
        "number",
        requires=Requires("asset-class", ("i-bond",)),
    ),
    AccountKey(
        "dividend-of",
        ("dividend-of", "dividend_of"),
        "transaction",
        "Dividend of",
        "Used for: dividends in your returns. The holding that paid this dividend.",
        "commodity",
    ),
    AccountKey(
        "deposit",
        ("deposit",),
        "transaction",
        "Deposit",
        "Used for: interest earned per deposit. The deposit this interest or maturity came from.",
        "account",
        account_kinds=(ASSETS,),
    ),
    AccountKey(
        "starting-holdings",
        ("starting-holdings",),
        "transaction",
        "Starting holdings",
        "Used for: holdings brought in from a statement. The units held at the end of this day.",
        "date",
    ),
)
"""The account keys of v0.3's vocabulary, renamed to kebab-case by ADR-0026 (MR15: the six keys Investments reads),
with the labels of A-accounts §2 (`cd` "CD or fixed deposit", BI-Q2) and v0.3's values; then Investments' keys
(S3001): on `open`, on a `commodity` and on a transaction, with the labels of I-investments §2 and §6 ("Held at",
[JR2-J30]; "Kind" and its values in the order of §6's Details, [R3-D26]; the written values kebab-case, ADR-0026, as
v0.3 wrote `mutual-fund` and `i-bond`). One record per place a key is written: `dividend-of` on an Income account's
`open` and on a transaction."""


@dataclass(frozen=True, slots=True)
class Recognised:
    """One of the account's own keys that is a recognised key: its kebab-case name, the spelling the ledger wrote,
    and whether it applies to this account."""

    key: str
    spelling_found: str
    applies: bool


def _folded(value: str) -> str:
    return value.strip().casefold()


def _known(spelling: str) -> AccountKey | None:
    """The `open` key a spelling names (a commodity's or a transaction's key is never an account's)."""
    return next((k for k in KEYS if spelling in k.spellings and applies_to(k.applies).directive == "open"), None)


def read_as(key: str) -> tuple[tuple[str, ...], FieldKind | None]:
    """How a key written on an `open`, a transaction or a posting is read: its spellings, `key` itself first, and its
    kind; a key that is none of the registry's (or only a commodity's) has its own name and no kind."""
    known = next((k for k in KEYS if key in k.spellings and applies_to(k.applies).directive != "commodity"), None)
    if known is None:
        return (key,), None
    return (key, *(one for one in known.spellings if one != key)), known.kind


def recognised(
    kind: str | None,
    meta: Sequence[tuple[str, str]],
    commodities: Iterable[str],
    is_currency: Mapping[str, bool],
    operating: Collection[str],
) -> list[Recognised]:
    """The recognised keys among `meta` (the `open`'s keys and values as written, in written order), each with whether
    it applies to an account of canonical kind `kind` whose own `open` names, or whose postings and its sub-accounts'
    hold, `commodities` (`is_currency`: the mirror's mark for the codes it has a row for; `operating`: the ledger's
    operating currencies)."""
    security = holds_or_allows_security(commodities, (), is_currency, operating)
    values: dict[str, list[str]] = {}
    for spelling, value in meta:
        if (known := _known(spelling)) is not None:
            values.setdefault(known.key, []).append(_folded(value))
    out: list[Recognised] = []
    for spelling, _ in meta:
        known = _known(spelling)
        if known is None:
            continue
        to = applies_to(known.applies)
        in_scope = kind in to.kinds and not (to.cash_only and security) and not (to.holds_security and not security)
        need = known.requires
        condition = need is None or any(v in need.values for v in values.get(need.key, ()))
        out.append(Recognised(known.key, spelling, in_scope and condition))
    return out
