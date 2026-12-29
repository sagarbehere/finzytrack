"""Which posting to fill and what to suggest for it (`app.categorizer.core`; S1514, A-import I9a part 1).

Spec: A-import B.2 Categorization and "Tier 1, your rules" (Q4, J-D3, J-D5), A-transactions R2-D24 (a), ADR-0027 and its
amendment of 2026-12-19, and the inference list N1-N9 of `design/journal/S1514-categorizer.md`: a tier acts on what the
ledger or the user states, and answers nothing otherwise.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from typing import override

import pytest

from app.categorizer.core.history import History, PastLeg, PastTransaction, learn
from app.categorizer.core.suggest import (
    MAX_OFFERED,
    AccountFacts,
    Answer,
    ByClassifier,
    ByHistory,
    ByRule,
    Guess,
    Leg,
    Line,
    Offered,
    RuleMatch,
    suggest,
    to_fill,
)
from app.categorizer.rules import NoCategoryRules
from app.domain.accounts import AccountKind
from app.domain.text import UntrustedText
from tests.cpu_time import cost, tick, window

pytestmark = pytest.mark.cap("CAP-IMP-AUTOCAT")

BANK, CARD, SAVINGS, HOLDING = "Assets:Bank", "Liabilities:Card", "Assets:Savings", "Assets:Transfer"
FOOD, FUN, SALARY, UNCAT = "Expenses:Food", "Expenses:Fun", "Income:Salary", "Expenses:ToSort"
KINDS: dict[str, AccountKind] = {
    "Assets": "Assets",
    "Liabilities": "Liabilities",
    "Expenses": "Expenses",
    "Income": "Income",
    "Equity": "Equity",
}
DAY = date(2026, 3, 4)


def facts(name: str, **changes: object) -> AccountFacts:
    base = AccountFacts(kind=KINDS[name.split(":")[0]], opened=date(2020, 1, 1), closed=None, currencies=None)
    return replace(base, **changes)


ACCOUNTS = {n: facts(n) for n in (BANK, CARD, SAVINGS, HOLDING, FOOD, FUN, SALARY, UNCAT)}


def past(
    payee: str | None,
    a: str,
    b: str,
    amount: str = "-10.00",
    *,
    on: date = DAY,
    currencies: tuple[str, str] = ("USD", "USD"),
) -> PastTransaction:
    """`amount` on `a`, its opposite on `b`."""
    n = Decimal(amount)
    legs = (
        PastLeg(a, KINDS[a.split(":")[0]], n, currencies[0]),
        PastLeg(b, KINDS[b.split(":")[0]], -n, currencies[1]),
    )
    return PastTransaction(on, None if payee is None else UntrustedText(payee), legs)


def line(payee: str | None = "Corner Bistro", amount: str = "-12.00", account: str = BANK, **changes: object) -> Line:
    base = Line(
        on=DAY,
        payee=None if payee is None else UntrustedText(payee),
        narration=UntrustedText(""),
        memo=None,
        others=(Leg(account, Decimal(amount)),),
        currency="USD",
    )
    return replace(base, **changes)


@dataclass
class Rules:
    matches: tuple[RuleMatch, ...]
    asked: int = 0

    def matching(self, payee: UntrustedText | None, narration: UntrustedText) -> Sequence[RuleMatch]:
        self.asked += 1
        return self.matches


@dataclass
class Model:
    guess: Guess | None
    batches: list[tuple[Line, ...]] = field(default_factory=list[tuple[Line, ...]])

    def guesses(self, lines: Sequence[Line]) -> Sequence[Guess | None]:
        self.batches.append(tuple(lines))
        return [self.guess for _ in lines]


def ask(
    one: Line,
    *pasts: PastTransaction,
    rules: tuple[RuleMatch, ...] = (),
    model: Model | None = None,
    accounts: dict[str, AccountFacts] = ACCOUNTS,
    uncategorised: str | None = UNCAT,
) -> Answer | None:
    (answer,) = suggest(
        [one],
        rules=Rules(rules),
        history=learn(pasts),
        classifier=model,
        accounts=accounts,
        uncategorised=uncategorised,
    )
    return answer


# -- which posting to fill (N7, N8; L4-01) -----------------------------------------------------------------------------


def test_L4_01_only_the_one_empty_or_uncategorised_posting_is_filled() -> None:
    assert to_fill([BANK, None], UNCAT) == 1
    assert to_fill([UNCAT, BANK], UNCAT) == 0
    assert to_fill([BANK, FOOD, None], UNCAT) == 2  # a split's empty slot
    assert to_fill([BANK, FOOD], UNCAT) == "none"  # a categorised line, a buy's cash leg, a transfer: untouched
    assert to_fill([], UNCAT) == "none"


def test_several_postings_to_fill_are_never_chosen_between() -> None:
    assert to_fill([None, None], UNCAT) == "several"
    assert to_fill([BANK, None, UNCAT], UNCAT) == "several"


def test_INV_15_no_uncategorised_account_is_assumed() -> None:
    assert to_fill([BANK, "Expenses:Unknown"], None) == "none"
    assert to_fill([BANK, None], None) == 1


@pytest.mark.parametrize(
    ("accounts", "v03"),
    [
        (["Expenses:Unknown", "Assets:Bank"], 0),
        (["Liabilities:CC", "Expenses:Unknown"], 1),
        (["Expenses:Food", "Assets:Bank"], None),
        (["Expenses:Unknown", "Expenses:Unknown", "Assets:Bank"], None),
    ],
)
def test_v03_target_rule_is_kept(accounts: list[str], v03: int | None) -> None:
    """@characterization: `v03` is `autocategorizeTarget`'s `postingIndex` (or null) on the cases of v0.3's own test
    (tag legacy-final, `frontend/src/utils/__tests__/autocategorize.test.ts`)."""
    got = to_fill(accounts, "Expenses:Unknown")
    assert (got if isinstance(got, int) else None) == v03


# -- the tiers' order (ADR-0027) ---------------------------------------------------------------------------------------


def test_the_tiers_answer_in_their_order() -> None:
    seen = past("Corner Bistro", BANK, FOOD)
    model = Model(Guess(SALARY, 0.82))
    assert ask(line(), seen, rules=(RuleMatch(3, FUN),), model=model) == ByRule(FUN, 3)
    assert ask(line(), seen, model=model) == ByHistory(FOOD, times=1, last=DAY)
    assert model.batches == []  # a line an earlier tier answers never reaches the classifier
    assert ask(line(), model=model) == ByClassifier(SALARY, 0.82)
    assert ask(line()) is None
    assert ask(line(), model=Model(None)) is None


def test_the_first_matching_rule_wins() -> None:
    assert ask(line(), rules=(RuleMatch(2, FOOD), RuleMatch(5, FUN))) == ByRule(FOOD, 2)


def test_a_rule_with_an_unusable_account_is_skipped_for_the_next() -> None:
    for bad in ("Expenses:Gone", UNCAT, BANK):
        assert ask(line(), rules=(RuleMatch(1, bad), RuleMatch(2, FUN))) == ByRule(FUN, 2)


def test_the_empty_rules_adapter_matches_nothing() -> None:
    assert tuple(NoCategoryRules().matching(UntrustedText("Corner Bistro"), UntrustedText("lunch"))) == ()


def test_L4_13_the_classifier_is_asked_once_for_the_lines_left_and_answers_stay_in_place() -> None:
    model = Model(Guess(FUN, 0.5))
    lines = [line("New A"), line("Corner Bistro"), line("New B")]
    got = suggest(
        lines,
        rules=NoCategoryRules(),
        history=learn([past("Corner Bistro", BANK, FOOD)]),
        classifier=model,
        accounts=ACCOUNTS,
        uncategorised=UNCAT,
    )
    assert got == (ByClassifier(FUN, 0.5), ByHistory(FOOD, 1, DAY), ByClassifier(FUN, 0.5))
    assert model.batches == [(lines[0], lines[2])]


def test_a_classifier_that_answers_too_few_is_an_error() -> None:
    class Short(Model):
        @override
        def guesses(self, lines: Sequence[Line]) -> Sequence[Guess | None]:
            return []

    with pytest.raises(ValueError, match="shorter"):
        ask(line(), model=Short(None))


@pytest.mark.parametrize("bad", [UNCAT, "Expenses:Gone", BANK])
def test_a_guess_on_an_unusable_account_is_no_answer(bad: str) -> None:
    assert ask(line(), model=Model(Guess(bad, 0.99))) is None


# -- "last time" (N1-N6) -----------------------------------------------------------------------------------------------


def test_one_account_every_time_fills_and_says_how_often() -> None:
    days = [date(2026, 1, d) for d in (5, 9, 7)]
    assert ask(line(), *(past("Corner Bistro", BANK, FOOD, on=d) for d in days)) == ByHistory(FOOD, 3, days[1])


def test_N1_the_payee_is_the_one_written_but_for_case_and_spaces() -> None:
    seen = past("SHOP  0142 ", BANK, FOOD)
    assert ask(line(" shop 0142"), seen) == ByHistory(FOOD, 1, DAY)
    for other in ("SHOP 0187", "SHOP", "SHOP-0142", "SHOP 0142 COM"):
        assert ask(line(other), seen) is None


def test_N2_no_payee_answers_nothing() -> None:
    for none in (None, "", "  "):
        assert (
            ask(
                line(none, narration=UntrustedText("lunch")),
                past(None, BANK, FOOD),
                past("", BANK, FOOD),
                past(" ", BANK, FOOD),
            )
            is None
        )


def test_N3_a_past_transaction_whose_category_is_not_plain_teaches_nothing() -> None:
    other_commodity = past("Corner Bistro", BANK, FOOD, currencies=("USD", "EUR"))
    zero = past("Corner Bistro", BANK, FOOD, "0.00")
    a, b = past("Corner Bistro", BANK, FOOD).legs
    same_sign = PastTransaction(DAY, UntrustedText("Corner Bistro"), (a, replace(b, amount=a.amount)))
    no_own = past("Corner Bistro", SALARY, FOOD)
    to_itself = past("Corner Bistro", BANK, BANK)
    for one in (other_commodity, zero, same_sign, no_own, to_itself):
        assert ask(line(), one) is None


def test_N3_a_split_line_is_not_answered_from_two_sided_history() -> None:
    split = line(others=(Leg(BANK, Decimal("-12.00")), Leg(FUN, Decimal("4.00"))))
    assert ask(split, past("Corner Bistro", BANK, FOOD)) is None
    assert ask(split, rules=(RuleMatch(1, FOOD),)) == ByRule(FOOD, 1)  # a rule is the user's word


def test_N4_L4_08_money_in_and_money_out_are_remembered_apart() -> None:
    seen = past("Northwind", BANK, SALARY, "2400.00")
    assert ask(line("Northwind", "100.00"), seen) == ByHistory(SALARY, 1, DAY)
    assert ask(line("Northwind", "-100.00"), seen) is None
    assert ask(line("Northwind", "0.00"), seen) is None


def test_a_category_is_learned_whichever_account_paid() -> None:
    assert ask(line(account=CARD), past("Corner Bistro", BANK, FOOD)) == ByHistory(FOOD, 1, DAY)


def test_N5_a_transfer_teaches_only_lines_on_the_same_account() -> None:
    seen = past("Transfer", BANK, SAVINGS, "-500.00")
    assert ask(line("Transfer", "-20.00", BANK), seen) == ByHistory(SAVINGS, 1, DAY)
    assert ask(line("Transfer", "20.00", SAVINGS), seen) == ByHistory(BANK, 1, DAY)
    assert ask(line("Transfer", "-20.00", CARD), seen) is None


def test_L4_08_both_halves_of_a_transfer_get_the_holding_account() -> None:
    halves = (past("Transfer", BANK, HOLDING, "-500.00"), past("Transfer", SAVINGS, HOLDING, "500.00"))
    assert ask(line("Transfer", "-500.00", BANK), *halves) == ByHistory(HOLDING, 1, DAY)
    assert ask(line("Transfer", "500.00", SAVINGS), *halves) == ByHistory(HOLDING, 1, DAY)


def test_N6_a_mixed_payee_is_offered_never_filled_and_asks_no_later_tier() -> None:
    model = Model(Guess(SALARY, 0.99))
    seen = [past("Corner Bistro", BANK, FOOD, on=date(2026, 1, d)) for d in (1, 2, 3)]
    latest = past("Corner Bistro", BANK, FUN, on=date(2026, 2, 1))
    got = ask(line(), *seen, latest, model=model)
    assert got == Offered((ByHistory(FOOD, 3, date(2026, 1, 3)), ByHistory(FUN, 1, date(2026, 2, 1))), total=2)
    assert model.batches == []


def test_an_offer_ranks_by_times_then_latest_then_name_and_is_bounded() -> None:
    names = [f"Expenses:C{i}" for i in range(MAX_OFFERED + 2)]
    accounts = ACCOUNTS | {n: facts(n) for n in names}
    seen = [past("Corner Bistro", BANK, n, on=date(2026, 1, 1)) for n in reversed(names)]
    seen.append(past("Corner Bistro", BANK, FUN, on=date(2026, 1, 2)))
    got = ask(line(), *seen, accounts=accounts)
    assert isinstance(got, Offered)
    assert [c.account for c in got.choices] == [FUN, *names[: MAX_OFFERED - 1]]
    assert got.total == MAX_OFFERED + 3


def test_N7_J_D5_the_uncategorised_account_is_not_learned_and_not_suggested() -> None:
    unsorted_ = [past("Corner Bistro", BANK, UNCAT)] * 3
    assert ask(line(), *unsorted_) is None
    assert ask(line(), *unsorted_, past("Corner Bistro", BANK, FOOD)) == ByHistory(FOOD, 1, DAY)
    # the same history when Settings names no such account: it is an account like any other
    assert ask(line(), *unsorted_, uncategorised=None) == ByHistory(UNCAT, 3, DAY)


# -- a suggested account is usable on the line (N9; J-D3) --------------------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "usable"),
    [
        ({"opened": DAY}, True),
        ({"opened": date(2026, 3, 5)}, False),
        ({"closed": DAY}, True),
        ({"closed": date(2026, 3, 3)}, False),
        ({"currencies": frozenset({"USD", "EUR"})}, True),
        ({"currencies": frozenset({"EUR"})}, False),
    ],
)
def test_N9_the_account_is_open_on_the_day_and_takes_the_currency(changes: dict[str, object], usable: bool) -> None:
    accounts = ACCOUNTS | {FOOD: facts(FOOD, **changes)}
    assert ask(line(), past("Corner Bistro", BANK, FOOD), accounts=accounts) == (
        ByHistory(FOOD, 1, DAY) if usable else None
    )
    assert ask(line(), rules=(RuleMatch(1, FOOD),), accounts=accounts) == (ByRule(FOOD, 1) if usable else None)


def test_N9_a_closed_account_in_a_mixed_history_is_left_out_but_the_payee_stays_mixed() -> None:
    accounts = ACCOUNTS | {FUN: facts(FUN, closed=date(2026, 3, 1))}
    got = ask(line(), past("Corner Bistro", BANK, FOOD), past("Corner Bistro", BANK, FUN), accounts=accounts)
    assert got == Offered((ByHistory(FOOD, 1, DAY),), total=1)


def test_a_mixed_history_with_no_usable_account_goes_on_to_the_classifier() -> None:
    accounts = {k: v for k, v in ACCOUNTS.items() if k not in (FOOD, FUN)}
    seen = (past("Corner Bistro", BANK, FOOD), past("Corner Bistro", BANK, FUN))
    assert ask(line(), *seen, accounts=accounts, model=Model(Guess(SALARY, 0.6))) == ByClassifier(SALARY, 0.6)


# -- cost --------------------------------------------------------------------------------------------------------------


def test_learning_and_suggesting_grow_with_their_input() -> None:
    """A-import "What each step costs": O(postings) to learn, O(lines) to suggest. The worst shape for a scan of one
    payee's accounts is one payee with as many accounts as transactions. Ten times the input costs about ten times;
    a quadratic step would cost a hundred."""
    import time

    span = window(tick(time.thread_time))

    def run(n: int, *, one_payee: bool) -> None:
        def payee(i: int) -> str:
            return "Shop" if one_payee else f"Shop {i}"

        learned: History = learn([past(payee(i), BANK, f"Expenses:C{i}") for i in range(n)])
        suggest(
            [line(payee(i)) for i in range(20 if one_payee else n)],
            rules=NoCategoryRules(),
            history=learned,
            classifier=None,
            accounts=ACCOUNTS,
            uncategorised=None,
        )

    for one_payee in (False, True):
        small = min(cost(lambda p=one_payee: run(300, one_payee=p), span, time.thread_time) for _ in range(3))
        large = min(cost(lambda p=one_payee: run(3000, one_payee=p), span, time.thread_time) for _ in range(3))
        assert large < 30 * small, (one_payee, small, large)
