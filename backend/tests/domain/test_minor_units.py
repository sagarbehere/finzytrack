"""ISO 4217 minor units (S0304 fix round 2; `app.domain.minor_units`): the table's stated facts."""

from __future__ import annotations

import pytest

from app.domain import minor_units
from app.domain.minor_units import minor_unit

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


@pytest.mark.parametrize("code", ["XAU", "XDR", "XXX", "HRK", "SLL", "ZWL", "CUC", "BTC", "eur", "", "EURO"])
def test_a_code_without_a_minor_unit_in_the_list_has_none(code: str) -> None:
    assert minor_unit(code) is None


def test_the_lists_are_apart_and_hold_iso_codes() -> None:
    lists = (minor_units._TWO, minor_units._ZERO, minor_units._THREE, minor_units._FOUR)  # pyright: ignore[reportPrivateUsage]
    every = [code for codes in lists for code in codes]
    assert len(every) == len(set(every)) == 166
    assert all(len(code) == 3 and code.isascii() and code.isupper() for code in every)
