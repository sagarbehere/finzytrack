"""The one "holds or allows a security" predicate (`app.domain.securities`; conventions §1; BL-0645, BL-0646; S2000)
and the scale a written check takes (`app.domain.check_scale`; A-accounts Finance meaning 8, L3-05).

Each must-not-pass row of BL-0645 and Finance meaning 8 sits beside the case that must pass (EP-29).
"""

from __future__ import annotations

import pytest

from app.domain.check_scale import at_scale, check_scale
from app.domain.securities import holds_or_allows_security, is_security

pytestmark = [pytest.mark.cap("CAP-ACCT-ASSERTIONS")]

NO_ROWS: dict[str, bool] = {}


# ---- is_security ---------------------------------------------------------------------------------------------------


def test_a_new_eur_account_is_no_security_account() -> None:
    """BL-0645's must-not-pass: Pad refused on a new EUR account. EUR has no commodity row yet (nothing posted, no
    `commodity` line) and is an ISO 4217 code: money."""
    assert not is_security("EUR", NO_ROWS, ())
    assert not holds_or_allows_security(["EUR"], [], NO_ROWS, ())


def test_an_unrowed_fund_code_an_open_names_is_a_security() -> None:
    """BL-0645's must-not-pass: Pad offered on an account whose `open` names an unrowed fund code."""
    assert is_security("ZEN-MULTIASSET-G", NO_ROWS, ("EUR",))
    assert holds_or_allows_security(["EUR", "ZEN-MULTIASSET-G"], [], NO_ROWS, ("EUR",))


def test_an_operating_currency_with_no_row_is_money_even_when_iso_does_not_list_it() -> None:
    assert not is_security("SATS", NO_ROWS, ("EUR", "SATS"))
    assert is_security("SATS", NO_ROWS, ("EUR",))


def test_the_rows_mark_wins_over_the_codes_look() -> None:
    """The mirror's `is_currency` (ADR-0025) decides a code it has a row for: a row may say a code that looks like a
    currency is a security, and one that looks like a fund is money."""
    assert is_security("EUR", {"EUR": False}, ("EUR",))
    assert not is_security("VTI", {"VTI": True}, ())
    assert is_security("VTI", {"VTI": False}, ())


def test_postings_and_allowed_codes_both_count() -> None:
    marks = {"EUR": True, "VTI": False}
    assert holds_or_allows_security([], ["VTI"], marks, ())  # a posting in VTI (the account or one below it)
    assert holds_or_allows_security(["VTI"], [], marks, ())  # an open that allows VTI
    assert not holds_or_allows_security(["EUR"], ["EUR"], marks, ())
    assert not holds_or_allows_security([], [], marks, ())  # an open that names none: any currency, no security yet


# ---- the scale ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("code", "display", "digits"),
    [
        ("EUR", 2, 2),  # the ledger's own scale
        ("EUR", 3, 3),  # the ledger's display wins over ISO's 2
        ("KWD", None, 3),  # no number written yet: ISO 4217's minor unit
        ("JPY", None, 0),
        ("XAU", None, 2),  # ISO lists it with no minor unit: 2
        ("VOO", None, 2),  # no row, no ISO unit: 2
        ("VOO", 0, 0),  # units written as whole numbers
    ],
)
def test_the_checks_scale_is_the_ledgers_else_isos_else_two(code: str, display: int | None, digits: int) -> None:
    assert check_scale(code, display) == digits


@pytest.mark.parametrize(
    ("number", "digits", "written"),
    [
        ("6992.5", 2, "6992.50"),  # Finance meaning 8: an XLS closing of 6,992.50 is never written 6992.5
        ("6992.505", 2, "6992.505"),  # more decimals typed: kept, never rounded
        ("6992", 2, "6992.00"),
        ("-1212.65", 2, "-1212.65"),  # the sign as given
        ("-1212.6", 2, "-1212.60"),
        ("25", 0, "25"),  # an integer at scale 0: no point added, so no tolerance invented
        ("25.0", 0, "25.0"),
        ("0", 2, "0.00"),
        ("1000", 3, "1000.000"),
    ],
)
def test_a_number_is_padded_to_the_scale_and_never_rounded(number: str, digits: int, written: str) -> None:
    assert at_scale(number, digits) == written


def test_padding_never_changes_the_value() -> None:
    from decimal import Decimal

    for number in ("0.1", "123456789012345678901234567890.123", "-0.5", "7"):
        for digits in range(5):
            assert Decimal(at_scale(number, digits)) == Decimal(number)
