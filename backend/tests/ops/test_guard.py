"""The reconciled-balance guard (`app.ops.guard`; S0239; shared-layer §3.4, §10 A's T4; ADR-0073 decision 3).

Spec (§3.4): "a `NewError` of type `BalanceError` on a `balance` entry that **was in the baseline with no
`BalanceError` of its own** is a broken reconciled balance. [...] An assertion that already failed before is not
'broken by' this change." `expected` is the assertion's amount, `actual` the balance after the change from the
`BalanceError`, `off_by` = `actual - expected` in `Decimal`. Each refusal sits beside the case that must pass (EP-29).
The baseline here is a fake of the pinned generation's reader; the reader itself is `tests/mirror/test_listing.py`,
the whole path through the engine `tests/transactions/test_add_real_engine.py`.
"""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from app.domain.errors import DomainError
from app.mirror.files import MirrorUnavailable, UnavailableReason
from app.mirror.listing import Assertion
from app.ops.guard import account_kinds, breaks_reconciled
from app.platform.engine import PreviewBalance, PreviewError
from app.platform.errors import MirrorUnavailableDetails
from app.platform.plans import BrokenBalance

pytestmark = [pytest.mark.cap("CAP-AI-PROPOSALS"), pytest.mark.inv("INV-06"), pytest.mark.inv("INV-22")]

KEY = "a" * 64
CHECKING = Assertion("2026-11-30", "Assets:Checking", "4210.00", "EUR")


def failed(
    key: str = KEY,
    *,
    kind: str = "BalanceError",
    account: str | None = "Assets:Checking",
    date: str | None = "2026-11-30",
    balance: PreviewBalance | None = PreviewBalance("4210.00", "4150.00", "EUR"),  # noqa: B008 (a frozen value)
) -> PreviewError:
    """The assertion of 4210.00 EUR on 2026-11-30 after a 60.00 EUR payment dated before it."""
    return PreviewError(key, kind, "Balance failed for 'Assets:Checking'", "/L/main.bean", 9, account, date, balance)


class Baseline:
    """The pinned generation's assertions that passed; records what it was asked."""

    def __init__(self, *passed: Assertion, unreadable: MirrorUnavailable | None = None) -> None:
        self.passed = frozenset(passed)
        self.unreadable = unreadable
        self.asked: list[list[Assertion]] = []

    def __call__(self, candidates: Sequence[Assertion]) -> frozenset[Assertion] | MirrorUnavailable:
        self.asked.append(list(candidates))
        return self.unreadable if self.unreadable is not None else self.passed & frozenset(candidates)


def test_an_assertion_that_passed_before_and_fails_after_is_listed_with_its_numbers() -> None:
    """Shared-layer §3.4's example: "was 4,210.00 = statement; after this change 4,150.00, off by -60.00 EUR"."""
    baseline = Baseline(CHECKING)
    assert breaks_reconciled([failed()], baseline) == (
        BrokenBalance(KEY, "Assets:Checking", "2026-11-30", "EUR", "4210.00", "4150.00", "-60.00"),
    )
    assert baseline.asked == [[CHECKING]]


@pytest.mark.parametrize(
    ("baseline", "why"),
    [
        pytest.param(Baseline(), "it failed before, or the change adds it", id="not passed in the baseline"),
        pytest.param(Baseline(Assertion("2026-11-30", "Assets:Checking", "4210.0", "EUR")), "", id="another scale"),
        pytest.param(Baseline(Assertion("2026-11-29", "Assets:Checking", "4210.00", "EUR")), "", id="another date"),
        pytest.param(Baseline(Assertion("2026-11-30", "Assets:Savings", "4210.00", "EUR")), "", id="another account"),
        pytest.param(Baseline(Assertion("2026-11-30", "Assets:Checking", "4210.00", "USD")), "", id="another currency"),
    ],
)
def test_an_assertion_not_reconciled_in_the_baseline_is_not_listed(baseline: Baseline, why: str) -> None:
    assert breaks_reconciled([failed()], baseline) == ()
    assert breaks_reconciled([failed()], Baseline(CHECKING)) != ()  # must pass: the same error, reconciled before


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(failed(balance=None), id="a BalanceError with no numbers (an unknown account)"),
        pytest.param(failed(kind="ValidationError"), id="another type with numbers"),
        pytest.param(failed(account=None), id="no account"),
        pytest.param(failed(date=None), id="no date"),
    ],
)
def test_an_error_that_is_not_a_failed_assertion_with_its_numbers_is_not_listed_and_reads_nothing(
    error: PreviewError,
) -> None:
    baseline = Baseline(CHECKING)
    assert breaks_reconciled([error], baseline) == ()
    assert baseline.asked == []


def test_no_new_error_reads_nothing() -> None:
    baseline = Baseline(unreadable=MirrorUnavailable("not_a_mirror", "x"))
    assert breaks_reconciled([], baseline) == ()
    assert baseline.asked == []


@pytest.mark.parametrize(
    ("reason", "answer"), [("out_of_memory", "busy"), ("cannot_open", "busy"), ("not_a_mirror", "gone")]
)
def test_a_baseline_that_cannot_be_read_is_a_refusal_never_breaks_nothing(
    reason: UnavailableReason, answer: str
) -> None:
    """S0238's rule: a read error is its own outcome, never "absent" (INV-22)."""
    out = breaks_reconciled([failed()], Baseline(CHECKING, unreadable=MirrorUnavailable(reason, "x")))
    assert isinstance(out, DomainError)
    assert out.code == "MIRROR_UNAVAILABLE"
    assert out.details == MirrorUnavailableDetails(answer)  # pyright: ignore[reportArgumentType] (busy or gone)


def test_two_errors_on_one_assertion_are_one_row_and_the_order_is_the_errors() -> None:
    """An assertion with two new errors (its amount and an unknown currency, say) is one break; rows follow the new
    errors' order."""
    savings = Assertion("2026-11-30", "Assets:Savings", "100", "EUR")
    other = failed("b" * 64, account="Assets:Savings", balance=PreviewBalance("100", "40", "EUR"))
    out = breaks_reconciled([other, failed(), failed("c" * 64)], Baseline(CHECKING, savings))
    assert not isinstance(out, DomainError)
    assert [(b.key, b.account, b.off_by) for b in out] == [
        ("b" * 64, "Assets:Savings", "-60"),
        (KEY, "Assets:Checking", "-60.00"),
    ]


@pytest.mark.parametrize(
    ("expected", "actual", "off_by"),
    [
        pytest.param("4210.00", "4150.00", "-60.00", id="less"),
        pytest.param("-14.50", "-19.50", "-5.00", id="a negative balance less"),
        pytest.param("0", "0.01", "0.01", id="more, at a finer scale"),
        pytest.param("1" + "0" * 30, "0.01", "-" + "9" * 30 + ".99", id="a difference of 32 digits, exact"),
        pytest.param("100", "100.000", "0.000", id="a zero difference keeps its scale"),
    ],
)
def test_off_by_is_actual_minus_expected_exactly(expected: str, actual: str, off_by: str) -> None:
    """INV-06: computed in `Decimal` with no rounding (Python's 28-digit default would round the fourth case)."""
    error = failed(balance=PreviewBalance(expected, actual, "EUR"))
    out = breaks_reconciled([error], Baseline(Assertion("2026-11-30", "Assets:Checking", expected, "EUR")))
    assert not isinstance(out, DomainError)
    [row] = out
    assert (row.expected, row.actual, row.off_by) == (expected, actual, off_by)


def test_off_by_below_a_millionth_stays_plain() -> None:
    """S0239 round 1 (verifier V2): the wire's plain notation, never `-1E-7` (`str` of a small Decimal)."""
    error = failed(balance=PreviewBalance("0.0000001", "0", "EUR"))
    out = breaks_reconciled([error], Baseline(Assertion("2026-11-30", "Assets:Checking", "0.0000001", "EUR")))
    assert not isinstance(out, DomainError)
    [row] = out
    assert row.off_by == "-0.0000001"


def test_withheld_numbers_list_the_assertion_with_none() -> None:
    """S0239 round 1 (finance red team F1): the engine withholds a balance Beancount's 28 digits may have rounded
    (`actual` None); the assertion is still listed, its numbers all None, never rounded ones."""
    big = "1234567890123456789012345678.99"
    error = failed(balance=PreviewBalance(big, None, "USD"))
    out = breaks_reconciled([error], Baseline(Assertion("2026-11-30", "Assets:Checking", big, "USD")))
    assert out == (BrokenBalance(KEY, "Assets:Checking", "2026-11-30", "USD", None, None, None),)
    assert breaks_reconciled([error], Baseline()) == ()  # must pass: not listed when it failed before


# -- S0256: the accounts' kinds a plan keeps for the trail's record ----------------------------------------------------


def test_only_the_five_kinds_are_kept_by_name_never_another_value() -> None:
    """Must not pass: a value the record's codec refuses kept (the writer would refuse the record, so every apply of
    such a plan would fail): only `Assets`, `Liabilities`, `Equity`, `Income` and `Expenses` are kept, by name."""
    found = {"Liabilities:Card": "Liabilities", "Assets:Bank": "Assets", "Odd:One": "Odd", "Lower:One": "assets"}
    assert account_kinds(["x"], lambda _names: found) == (
        ("Assets:Bank", "Assets"),
        ("Liabilities:Card", "Liabilities"),
    )


def test_a_baseline_that_cannot_be_read_is_mirror_unavailable_never_no_kind() -> None:
    out = account_kinds(["Assets:Bank"], lambda _names: MirrorUnavailable("not_a_mirror", "x"))
    assert isinstance(out, DomainError)
    assert out.code == "MIRROR_UNAVAILABLE"
    assert isinstance(out.details, MirrorUnavailableDetails)
