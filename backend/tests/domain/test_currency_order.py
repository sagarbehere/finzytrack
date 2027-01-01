"""The one order of currencies (S2536; B-boards [UX4-D6]): the ledger's default currencies as listed, then A to Z."""

from __future__ import annotations

from app.domain.currency_order import currency_order


def test_the_default_currencies_as_listed_then_a_to_z() -> None:
    codes = ["VTI", "JPY", "USD", "AUD", "EUR"]
    assert sorted(codes, key=currency_order(("USD", "EUR"))) == ["USD", "EUR", "AUD", "JPY", "VTI"]
    assert sorted(codes, key=currency_order(())) == ["AUD", "EUR", "JPY", "USD", "VTI"]


def test_a_default_currency_listed_twice_moves_no_other() -> None:
    """Must not pass: AUD before the default EUR, whose place the second USD had pushed to the others'."""
    assert sorted(["AUD", "EUR", "USD"], key=currency_order(("USD", "USD", "EUR"))) == ["USD", "EUR", "AUD"]
