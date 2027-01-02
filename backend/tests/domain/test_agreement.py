"""`app.domain.agreement`: the difference between a balance check of a typed number and the ledger, the number as the
save will write it, the commodities a check is offered in and the pending lines the ledger's figure counts (S2009;
A-accounts Finance meaning 8 [L3-05, L3-09], MR3-4, MR3-6; BL-2002).

The oracle is the design's rule (Finance meaning 8: the check written at its commodity's scale; the difference the
check less the ledger, exact); Beancount's verdicts on the same written checks are
`tests/accounts/test_check_draft_real_engine.py`. No verdict is computed (owner, 2027-01-02: "1: No verdict before
Save").
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.domain.agreement import MAX_PENDING, Gap, PendingPosting, gap, offered, outside_open, pending_lines
from app.domain.check_scale import past_the_cap

pytestmark = [pytest.mark.cap("CAP-ACCT-ASSERTIONS"), pytest.mark.inv("INV-02")]


def test_a_number_the_ledger_holds_differs_by_nothing() -> None:
    assert gap(Decimal("6835.00"), "6835.00", 2) == Gap("6835.00", Decimal("0.00"))


def test_the_difference_is_the_check_less_the_ledger() -> None:
    """+60.00 when the check is 60.00 above the ledger; a difference, never a verdict (owner, 2027-01-02)."""
    assert gap(Decimal("6835.00"), "6895.00", 2) == Gap("6895.00", Decimal("60.00"))
    assert gap(Decimal("6835.00"), "6775.00", 2) == Gap("6775.00", Decimal("-60.00"))


def test_the_sign_is_never_read_from_anything_but_the_numbers() -> None:
    """MR14: a card stored negative and typed positive differs by the whole sum."""
    assert gap(Decimal("-1212.65"), "-1212.65", 2).difference == 0
    assert gap(Decimal("-1212.65"), "1212.65", 2).difference == Decimal("2425.30")


def test_the_number_is_written_at_its_scale_never_as_typed() -> None:
    """BL-2002 (S2000 RF2-5): `291.5` CHF is written `291.50`; the difference is the written check's."""
    assert gap(Decimal("291.58"), "291.5", 2) == Gap("291.50", Decimal("-0.08"))
    assert gap(Decimal("0"), "7", 2) == Gap("7.00", Decimal("7.00"))


def test_typed_decimals_are_kept_and_nothing_is_rounded() -> None:
    assert gap(Decimal("6992.5"), "6992.505", 2) == Gap("6992.505", Decimal("0.005"))
    assert gap(Decimal("25"), "25", 0) == Gap("25", Decimal("0"))


def test_the_difference_is_exact_past_beancounts_28_digits() -> None:
    ledger = Decimal("1234567890123456789012345678.91")
    assert gap(ledger, "1234567890123456789012345678.92", 2).difference == Decimal("0.01")


def test_a_zero_difference_has_no_sign() -> None:
    got = gap(Decimal("-0.00"), "0", 2)
    assert got.written == "0.00"
    assert str(got.difference) == "0.00"
    assert str(gap(Decimal("5.00"), "5", 2).difference) == "0.00"
    assert str(gap(Decimal("0.00"), "-0", 2).difference) == "0.00"  # -0.00 less 0.00 is -0.00 in Decimal


def test_an_open_that_names_commodities_offers_only_those() -> None:
    """I1 as amended in fix round 1 (RTF-2): Beancount refuses a balance check in a commodity the account's own `open`
    does not allow, so a commodity held only below it (USD, VOO) is not offered, and one typed outside is named."""
    assert offered(("EUR",), ("USD", "EUR", "VOO"), ()) == ("EUR",)
    assert offered(("EUR", "CHF"), (), ("CHF",)) == ("EUR", "CHF")
    assert outside_open(("EUR",), ("EUR", "USD", "GBP")) == (1, 2)
    assert outside_open(("EUR",), ("EUR",)) == ()


def test_an_open_that_allows_any_commodity_offers_what_is_held_then_what_is_typed() -> None:
    assert offered((), ("VOO",), ("USD",)) == ("VOO", "USD")
    assert offered((), ("VOO",), ("VOO",)) == ("VOO",)
    assert offered((), (), ()) == ()
    assert outside_open((), ("USD", "VOO")) == ()


def test_the_cap_is_on_the_number_as_written() -> None:
    """One rule for `propose_check` and `check_draft` (fix round 1, F4): 64 digits pass, 65 do not."""
    assert not past_the_cap("9" * 62 + ".50")
    assert past_the_cap("9" * 63 + ".50")
    assert not past_the_cap("-" + "9" * 64)


def pp(txn: int, date: str, amount: str, commodity: str = "EUR", payee: str | None = "City Gym") -> PendingPosting:
    return PendingPosting(txn, date, payee, "fees", commodity, amount)


def test_pending_lines_are_each_transactions_net_on_the_account_newest_first() -> None:
    lines, count = pending_lines(
        [pp(1, "2026-11-20", "-10.00"), pp(2, "2026-11-29", "-45.00"), pp(2, "2026-11-29", "5.00")], "EUR"
    )
    assert count == 2
    assert [(line.date, line.amount) for line in lines] == [
        ("2026-11-29", Decimal("-40.00")),
        ("2026-11-20", Decimal("-10.00")),
    ]


def test_a_pending_transfer_inside_the_account_nets_to_nothing_and_is_not_listed() -> None:
    lines, count = pending_lines([pp(1, "2026-11-20", "-10.00"), pp(1, "2026-11-20", "10.00")], "EUR")
    assert (lines, count) == ((), 0)


def test_pending_lines_are_per_commodity() -> None:
    lines, count = pending_lines([pp(1, "2026-11-20", "-10.00", "USD"), pp(2, "2026-11-21", "-3.00")], "EUR")
    assert count == 1
    assert [line.amount for line in lines] == [Decimal("-3.00")]


def test_pending_lines_list_at_most_the_cap_and_count_them_all() -> None:
    many = [pp(i, f"2026-01-{i:02d}", "-1.00") for i in range(1, MAX_PENDING + 6)]
    lines, count = pending_lines(many, "EUR")
    assert count == MAX_PENDING + 5
    assert len(lines) == MAX_PENDING
    assert lines[0].date == f"2026-01-{MAX_PENDING + 5:02d}"
