"""An amount's text in the wire's plain notation, by one definition (ADR-0038 S7; S2535, the broad review's BR-44)."""

from __future__ import annotations

import re
from itertools import product

import pytest

from app.domain.money import MAX_AMOUNT, MAX_AMOUNT_DIGITS, PLAIN_NOTATION, is_amount

pytestmark = pytest.mark.inv("INV-06")


@pytest.mark.parametrize("text", ["0", "-0", "007", "12.50", "-12.50", "0.00000001", "9" * MAX_AMOUNT])
def test_plain_notation_is_an_amount(text: str) -> None:
    assert is_amount(text)


@pytest.mark.parametrize(
    "text",
    [
        *("", "-", "+1", "--1", ".5", "5.", "1.2.3", "1,000", "1_000", "1E+3", "1e1000000000", "NaN", "Infinity"),
        *(" 1", "1 ", "1\n", "\n1", "1\n2", "\u0661", "1.\u0662", "\u00b2", "1\x00", "9" * (MAX_AMOUNT + 1)),
    ],
)
def test_any_other_text_is_none(text: str) -> None:
    assert not is_amount(text)


def test_the_notation_and_the_judgement_agree_on_every_short_text() -> None:
    """The oracle is the notation written out by hand: an optional minus, digits, and a point with digits after it."""

    def by_hand(text: str) -> bool:
        whole, point, part = text.removeprefix("-").partition(".")
        return all(run != "" and set(run) <= set("0123456789") for run in ((whole, part) if point else (whole,)))

    for size in range(6):
        for chars in product("-.07\ne", repeat=size):
            text = "".join(chars)
            assert is_amount(text) is by_hand(text) is (re.fullmatch(PLAIN_NOTATION, text) is not None), repr(text)


def test_an_amounts_text_has_one_length() -> None:
    assert MAX_AMOUNT == 2 * MAX_AMOUNT_DIGITS
