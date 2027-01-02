"""The one "holds or allows a security" predicate (`app.domain.securities`; conventions §1; BL-0645, BL-0646; S2000)
and the scale a written check takes (`app.domain.check_scale`; A-accounts Finance meaning 8, L3-05).

Each must-not-pass row of BL-0645 and Finance meaning 8 sits beside the case that must pass (EP-29).
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

import pytest

from app.domain.cash_codes import CASH
from app.domain.check_scale import at_scale, check_scale
from app.domain.securities import holds_or_allows_security, is_security, pad_fills_beyond, pad_refusal, pad_withheld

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


@pytest.mark.parametrize("code", ["XAU", "XAG", "XPT", "XPD", "XDR", "XTS", "XXX", "BOV", "CLF"])
def test_an_unrowed_metal_fund_or_unit_is_a_security(code: str) -> None:
    """Verifier V2 (S2000 round 1): the mirror's own rule (ADR-0025; `iso4217.CASH`, owner 2026-10-29) marks metals,
    funds and accounting units a holding once anything is posted in them. Before that (no row) the predicate must say
    the same, or a new gold account would offer Pad and then lose it at its first posting."""
    assert is_security(code, NO_ROWS, ("EUR",))
    assert holds_or_allows_security([code], [], NO_ROWS, ("EUR",))


@pytest.mark.parametrize("code", ["BEF", "DEM", "FRF", "ITL", "EUR", "CHF", "XAF"])
def test_an_unrowed_code_that_was_ever_a_countrys_money_is_money(code: str) -> None:
    """Verifier V2: a historic currency (BEF) is money in the mirror; so it is before its first posting."""
    assert not is_security(code, NO_ROWS, ("EUR",))


def _engine_cash() -> frozenset[str]:
    """The engine's `iso4217.CASH`, read from its source (the sidecar never imports the engine, ADR-0054)."""
    source = Path(__file__).resolve().parents[3] / "engine/src/ledger_engine/mirror/core/iso4217.py"
    for node in ast.parse(source.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.AnnAssign | ast.Assign):
            targets = [node.target] if isinstance(node, ast.AnnAssign) else node.targets
            if any(isinstance(t, ast.Name) and t.id == "_CASH_CODES" for t in targets):
                assert isinstance(node.value, ast.Constant)
                assert isinstance(node.value.value, str)
                return frozenset(node.value.value.split())
    msg = "no _CASH_CODES in the engine's iso4217.py"
    raise AssertionError(msg)


def test_the_money_codes_are_the_mirrors() -> None:
    """One definition (EP-23, ADR-0025): the sidecar's twin of the mirror's cash list is that list, code for code."""
    assert frozenset(CASH) == _engine_cash()
    assert len(CASH) == 277


# ---- Pad (A-accounts §2; owner, 2026-12-16: "Refuse Pad for a security (Recommended)") ---------------------------


def test_pad_is_refused_when_a_checked_commodity_is_a_security() -> None:
    """Verifier V1: an empty account whose `open` names nothing (or only money), checked for 25 VTI with a pad: the
    pad would create 25 VTI from equity with no cost. A checked commodity counts as the subtree's own codes do."""
    marks = {"VTI": False}
    assert pad_refusal([], [], ["VTI"], marks, ("EUR",)) == "checks_security"
    assert pad_refusal(["EUR"], ["EUR"], ["EUR", "VTI"], marks, ("EUR",)) == "checks_security"
    assert pad_refusal([], [], ["XAU"], NO_ROWS, ("EUR",)) == "checks_security"  # unrowed gold: a security
    assert pad_refusal([], [], ["ZEN-MULTIASSET-G"], NO_ROWS, ("EUR",)) == "checks_security"


def test_pad_is_offered_on_a_new_eur_account_checked_in_eur() -> None:
    assert pad_refusal(["EUR"], [], ["EUR"], NO_ROWS, ("EUR",)) is None
    assert pad_refusal([], [], ["EUR", "BEF"], NO_ROWS, ("EUR",)) is None
    assert pad_refusal(["VTI"], [], ["EUR"], {"VTI": False}, ("EUR",)) == "holds_security"  # the subtree still counts
    assert pad_refusal([], ["VTI"], ["VTI"], {"VTI": False}, ()) == "holds_security"  # the subtree's reason first


def test_pad_is_withheld_first_on_a_parent_then_for_a_security() -> None:
    """One order for `propose_check` and `check_draft` (S2009 fix round 1, F4; owner 2026-12-16, "No Pad on a parent
    (Recommended)"): an account with a sub-account a pad could reach, then `pad_refusal`'s reasons."""
    vti = {"VTI": False}
    assert pad_withheld(True, [], ["VTI"], ["VTI"], vti, ()) == "has_accounts_under_it"
    assert pad_withheld(False, [], ["VTI"], ["VTI"], vti, ()) == "holds_security"
    assert pad_withheld(False, [], [], ["VTI"], vti, ()) == "checks_security"
    assert pad_withheld(False, ["EUR"], [], ["EUR"], NO_ROWS, ("EUR",)) is None


@dataclass(frozen=True)
class Fill:
    """One of Beancount's padding entries, as `pad_fills_beyond` reads it."""

    name: str
    new_pad: bool
    new_check: bool


def test_what_a_pad_fills_beyond_the_check() -> None:
    """Owner, 2026-12-16: "Warn from Beancount's own pad entries (Recommended)" and "Refuse, same as a new pad
    (Recommended)": of the plan's padding entries only the new pad's fill of a new check was asked for. The new pad
    filling an older check (RF-1, RF2-1) and an older pad filling a new check (verifier X1) are beyond it."""
    asked = Fill("the new pad fills the new check", True, True)
    later = Fill("the new pad fills a later check", True, False)
    earlier = Fill("an older pad fills the new check", False, True)
    assert pad_fills_beyond([asked, later, earlier]) == [later, earlier]
    assert pad_fills_beyond([asked]) == []
    assert pad_fills_beyond([]) == []


# ---- the scale ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("code", "display", "money", "digits"),
    [
        # Owner, 2026-12-16: "ISO for currencies (Recommended)": money is written at its ISO 4217 minor unit
        ("EUR", 2, True, 2),
        (
            "CHF",
            0,
            True,
            2,
        ),  # red team RF-2: a ledger that writes CHF as whole numbers; 291.5 must not pass at 0.08 off
        ("GBP", 4, True, 2),  # red team RF-3: price lines at 4 decimals; 996.30 must not fail where Beancount passes it
        ("EUR", 3, True, 2),
        ("KWD", None, True, 3),
        ("KWD", 2, True, 3),
        ("JPY", 2, True, 0),  # no point added to a whole yen amount
        ("JPY", None, True, 0),
        # securities, and money with no ISO minor unit: the ledger's own display scale, else 2
        ("VOO", 0, False, 0),  # units written as whole numbers
        ("ZEN-FUND", 3, False, 3),
        ("VOO", None, False, 2),
        ("XAU", None, False, 2),  # a metal: ISO gives no minor unit
        ("XAU", 3, False, 3),
        ("CLF", 0, False, 0),  # a fund ISO lists with 4 decimals: a security, so the ledger's scale, not ISO's
        ("SATS", 8, True, 8),  # an operating currency ISO does not list
        ("BEF", None, True, 2),  # a withdrawn currency: money, no minor unit listed
    ],
)
def test_money_takes_isos_scale_and_the_rest_the_ledgers_else_two(
    code: str, display: int | None, money: bool, digits: int
) -> None:
    assert check_scale(code, display, money=money) == digits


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
