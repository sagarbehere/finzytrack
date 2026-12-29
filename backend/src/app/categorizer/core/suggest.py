"""The tiers in their one order, and which posting they may fill (ADR-0027, A-import B.2 Categorization; S1514).

**What is filled** (L4-01, J-D5, R2-D24 (a)): the one posting of a transaction with no account, or on the account
Settings names as uncategorised. None or several: nothing is filled, and the caller says so.

**The order:** your rules, top to bottom, the first match wins; then "last time" (`history`); then the classifier, for
the lines the first two leave. "Last time" fills only when the payee went to one account every time; a mixed payee, or
one with a past transaction that names no one account (`History.unclear`), gets ranked choices and stays open, and the
classifier is not asked about it. Each answer says its source and its evidence.

**A `Fill` may go in the slot; an `Offered` never does.** The classifier only ever offers (the owner, 2026-12-29: "only
suggest it"): its answer is a choice inside an `Offered`, whatever its confidence.

**"Last time" asks of the line what it asks of the past** (the journal's N3): one other posting, on a declared Assets or
Liabilities account, stated to have no cost or price and to be in the commodity of the side to fill. A fact the caller
leaves as not known gets no answer.

**An account is suggested only when the ledger says it can be used** (J-D3): declared, open on the line's date, taking
its currency, not the uncategorised account, and not among the line's other accounts. A rule whose account fails
this is passed over for the next match (its problem is Settings' to show); a mixed payee's unusable accounts are left
out of the offer.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final, Literal, Protocol

from app.categorizer.core.history import History
from app.domain.accounts import RECONCILED_KINDS, AccountKind
from app.domain.text import UntrustedText

__all__ = [
    "MAX_OFFERED",
    "AccountFacts",
    "Answer",
    "ByClassifier",
    "ByHistory",
    "ByRule",
    "CategoryRules",
    "Classifier",
    "Fill",
    "Guess",
    "Leg",
    "Line",
    "Offered",
    "RuleMatch",
    "suggest",
    "to_fill",
]

MAX_OFFERED: Final = 5
"""The most choices an offer lists; `Offered.total` counts them all."""


@dataclass(frozen=True, slots=True)
class Leg:
    """A posting as written: its commodity, and whether it has a cost or a price; None says the caller does not know."""

    account: str
    amount: Decimal
    currency: str | None
    cost_or_price: bool | None


@dataclass(frozen=True, slots=True)
class Line:
    """A transaction with one posting to fill: `others` are its other postings, `currency` the empty one's (None when
    it is not known yet)."""

    on: date
    payee: UntrustedText | None
    narration: UntrustedText
    memo: UntrustedText | None
    others: tuple[Leg, ...]
    currency: str | None


@dataclass(frozen=True, slots=True)
class AccountFacts:
    """A declared account; `currencies` is None when its `open` allows any."""

    kind: AccountKind
    opened: date
    closed: date | None
    currencies: frozenset[str] | None


@dataclass(frozen=True, slots=True)
class RuleMatch:
    """One of the user's rules that matches a line: its number in their list (from 1) and the account it names."""

    number: int
    account: str


class CategoryRules(Protocol):
    """Tier 1's port: the user's rules (Settings → Categories). How a rule matches is the adapter's, so its pattern
    engine stays there."""

    def matching(self, payee: UntrustedText | None, narration: UntrustedText) -> Sequence[RuleMatch]:
        """Every rule that matches, in the list's order."""
        ...


@dataclass(frozen=True, slots=True)
class Guess:
    account: str
    confidence: float


class Classifier(Protocol):
    """Tier 3's port (BL-1560): one batch per call (L4-13)."""

    def guesses(self, lines: Sequence[Line]) -> Sequence[Guess | None]:
        """One answer for each line, in order."""
        ...


@dataclass(frozen=True, slots=True)
class ByRule:
    account: str
    number: int


@dataclass(frozen=True, slots=True)
class ByHistory:
    """The payee's past transactions that went to `account`: how many, and the latest one's date."""

    account: str
    times: int
    last: date


@dataclass(frozen=True, slots=True)
class ByClassifier:
    """A guess: a choice of an `Offered`, never an `Answer` by itself."""

    account: str
    confidence: float


@dataclass(frozen=True, slots=True)
class Offered:
    """Choices the user picks from, nothing filled: a payee's past accounts, the most used first, or the
    classifier's one guess."""

    choices: tuple[ByHistory, ...] | tuple[ByClassifier]
    total: int


type Fill = ByRule | ByHistory
type Answer = Fill | Offered


def to_fill(accounts: Sequence[str | None], uncategorised: str | None) -> int | Literal["none", "several"]:
    """The place of the one posting to fill among a transaction's postings (`accounts`, None for an empty slot)."""
    places = [i for i, name in enumerate(accounts) if name is None or name == uncategorised]
    if len(places) == 1:
        return places[0]
    return "several" if places else "none"


def suggest(
    lines: Sequence[Line],
    *,
    rules: CategoryRules,
    history: History,
    classifier: Classifier | None,
    accounts: Mapping[str, AccountFacts],
    uncategorised: str | None,
) -> tuple[Answer | None, ...]:
    """An answer for each line, in order; None leaves it open."""

    def usable(name: str, line: Line) -> bool:
        facts = accounts.get(name)
        return (
            facts is not None
            and name != uncategorised
            and all(leg.account != name for leg in line.others)
            and facts.opened <= line.on
            and (facts.closed is None or line.on <= facts.closed)
            and (facts.currencies is None or line.currency is None or line.currency in facts.currencies)
        )

    def ruled(line: Line) -> ByRule | None:
        matches = rules.matching(line.payee, line.narration)
        return next((ByRule(m.account, m.number) for m in matches if usable(m.account, line)), None)

    def remembered(line: Line) -> ByHistory | Offered | None:
        if len(line.others) != 1:
            return None
        (own,) = line.others
        if own.cost_or_price is not False or own.currency is None or own.currency != line.currency:
            return None
        facts = accounts.get(own.account)
        if facts is None or facts.kind not in RECONCILED_KINDS:
            return None
        went = history.of(line.payee, own.account, own.amount)
        seen = [ByHistory(name, t.count, t.last) for name, t in went.items() if name != uncategorised]
        choices = [c for c in seen if usable(c.account, line)]
        if not choices:
            return None
        if len(seen) == 1 and not history.unclear(line.payee, own.amount):
            return choices[0]
        choices.sort(key=lambda c: (-c.times, -c.last.toordinal(), c.account))
        return Offered(tuple(choices[:MAX_OFFERED]), total=len(choices))

    answers: list[Answer | None] = [ruled(line) or remembered(line) for line in lines]
    left = [i for i, answer in enumerate(answers) if answer is None]
    if classifier is not None and left:
        guesses = classifier.guesses([lines[i] for i in left])
        for i, guess in zip(left, guesses, strict=True):
            if guess is not None and usable(guess.account, lines[i]):
                answers[i] = Offered((ByClassifier(guess.account, guess.confidence),), total=1)
    return tuple(answers)
