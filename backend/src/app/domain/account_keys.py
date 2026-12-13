"""The account metadata keys Finzytrack recognises, their spellings, and when each applies to an account (A-accounts
G2, G5, T18, MR15; ADR-0026; v0.3's `FIELDS` of `metadata_vocabulary.py` as the model; S0325).

Recognition, never validation: nothing here refuses a key or a value. It tells which of an account's own keys are the
investment keys (`accounts.get`'s `recognised`), under which spelling the ledger wrote each, and whether it applies to
that account, so the details panel can say "Not used for a savings account" (v0.3 7.14) and Edit can keep a value
under the spelling found (T18). AC1d's `metadata.vocabulary` adds the labels, hints, value lists and kinds to these
same keys (one registry, owned with Investments, which extends it).

- **Spellings** (ADR-0026): every key is kebab-case; the keys v0.3 wrote in snake_case before the contract
  (`interest_rate`, `maturity_date`, `interest_account`, `dividend_of`) are read under that spelling too. An account
  may carry both spellings of one key; each is its own recognised item (Edit says "Two spellings of …").
- **Scope** (G5, as v0.3's metadata review): the account keys belong to an Assets account whose currencies are all
  money, not securities: every commodity its `open` names and every commodity it has a posting in is a currency
  (`commodities.is_currency`, ADR-0025); a commodity the mirror has no row for counts as a currency (v0.3's
  `is_currency.get(code, True)`: a currency declared on the `open` before anything is posted), so "any currency" is in
  scope until the account holds a security. The income keys belong to an Income account. The kind is the mirror's
  canonical kind (ADR-0024), never read from a name.
- **Conditions:** a key that needs another key's value applies only while the account carries that key (under any
  spelling) with one of the listed values, compared with spaces trimmed and the case folded (v0.3: `Savings` and
  ` savings ` name `savings`).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Literal

from app.domain.accounts import ASSETS, INCOME

__all__ = ["KEYS", "AccountKey", "Recognised", "recognised"]

type Scope = Literal["cash", "income"]


@dataclass(frozen=True, slots=True)
class AccountKey:
    """One recognised key: its kebab-case name, every spelling read (the kebab-case one first), which accounts it
    belongs to, and the other key and values it needs (None: none)."""

    key: str
    spellings: tuple[str, ...]
    scope: Scope
    requires: tuple[str, frozenset[str]] | None = None


KEYS: Final[tuple[AccountKey, ...]] = (
    AccountKey("account-type", ("account-type",), "cash"),
    AccountKey(
        "interest-rate",
        ("interest-rate", "interest_rate"),
        "cash",
        ("account-type", frozenset({"checking", "savings", "cd", "bond"})),
    ),
    AccountKey(
        "maturity-date", ("maturity-date", "maturity_date"), "cash", ("account-type", frozenset({"cd", "bond"}))
    ),
    AccountKey(
        "interest-account",
        ("interest-account", "interest_account"),
        "cash",
        ("account-type", frozenset({"savings", "cd", "bond"})),
    ),
    AccountKey("income-type", ("income-type",), "income"),
    AccountKey("dividend-of", ("dividend-of", "dividend_of"), "income", ("income-type", frozenset({"dividend"}))),
)
"""The account keys of v0.3's vocabulary, renamed to kebab-case by ADR-0026 (MR15: the six keys Investments reads)."""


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
    return next((k for k in KEYS if spelling in k.spellings), None)


def recognised(
    kind: str | None,
    meta: Sequence[tuple[str, str]],
    commodities: Iterable[str],
    is_currency: Mapping[str, bool],
) -> list[Recognised]:
    """The recognised keys among `meta` (the `open`'s keys and values as written, in written order), each with whether
    it applies to an account of canonical kind `kind` whose `open` names or whose postings hold `commodities`
    (`is_currency`: the mirror's mark for the codes it has a row for)."""
    cash = kind == ASSETS and all(is_currency.get(code, True) for code in commodities)
    values: dict[str, list[str]] = {}
    for spelling, value in meta:
        if (known := _known(spelling)) is not None:
            values.setdefault(known.key, []).append(_folded(value))
    out: list[Recognised] = []
    for spelling, _ in meta:
        known = _known(spelling)
        if known is None:
            continue
        in_scope = cash if known.scope == "cash" else kind == INCOME
        condition = known.requires is None or any(v in known.requires[1] for v in values.get(known.requires[0], ()))
        out.append(Recognised(known.key, spelling, in_scope and condition))
    return out
