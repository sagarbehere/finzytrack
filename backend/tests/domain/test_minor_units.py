"""ISO 4217 minor units (S0304 fix round 2; `app.domain.minor_units`): the table's stated facts."""

from __future__ import annotations

import pytest

from app.domain import minor_units
from app.domain.minor_units import ISO_4217_CODES, minor_unit

pytestmark = [pytest.mark.cap("CAP-IMP-OFX")]


@pytest.mark.parametrize(
    ("code", "unit"),
    [
        ("EUR", 2),
        ("USD", 2),
        ("INR", 2),
        ("GBP", 2),
        ("JPY", 0),
        ("KRW", 0),
        ("CLP", 0),
        ("ISK", 0),
        ("KWD", 3),
        ("BHD", 3),
        ("TND", 3),
        ("CLF", 4),
        ("UYW", 4),
        ("XCG", 2),
        ("ZWG", 2),
    ],
)
def test_a_listed_currency_has_its_iso_4217_minor_unit(code: str, unit: int) -> None:
    assert minor_unit(code) == unit


@pytest.mark.parametrize("code", ["XAU", "XDR", "XXX", "BTC", "eur", "", "EURO"])
def test_a_code_without_a_minor_unit_in_the_list_has_none(code: str) -> None:
    assert minor_unit(code) is None


@pytest.mark.parametrize("code", ["CUC", "HRK", "SLL", "ZWL"])
def test_a_recently_withdrawn_currency_keeps_its_last_minor_unit(code: str) -> None:
    """An old statement may name it (ISO 4217 List Three gives its last unit)."""
    assert minor_unit(code) == 2
    assert code in ISO_4217_CODES


def test_one_iso_4217_list() -> None:
    """Verifier R3-2: the amount parser's currency words are this module's codes, one list."""
    from app.domain import parse

    assert parse._ISO_4217 is ISO_4217_CODES  # pyright: ignore[reportPrivateUsage]
    assert {"XAU", "XDR", "XXX"} <= ISO_4217_CODES


def test_the_lists_are_apart_and_hold_iso_codes() -> None:
    lists = (minor_units._TWO, minor_units._ZERO, minor_units._THREE, minor_units._FOUR, minor_units._NO_UNIT)  # pyright: ignore[reportPrivateUsage]
    every = [code for codes in lists for code in codes]
    assert len(every) == len(set(every)) == len(ISO_4217_CODES) == 183
    assert all(len(code) == 3 and code.isascii() and code.isupper() for code in every)
