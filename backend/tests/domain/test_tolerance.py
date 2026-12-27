"""The main sidecar's tolerance port against Beancount's own numbers (S0328; A-accounts T7, Finance meaning 8; ADR-0024
as amended 2026-12-14; INV-02).

Spec: `app.domain.tolerance.balance_tolerance` gives the tolerance Beancount's `get_balance_tolerance` gives: the
written `~` tolerance, else `multiplier x 2 x 10^exponent` of the amount as written, else 0; None (never a guessed 0.5)
when decimals were written and the ledger's multiplier is unknown; a negative multiplier kept. The oracle is the
Beancount-generated `balance` family of `corpora/vectors/vectors.json` (every vector, the same number with the same
scale) and, in the oracle's own environment, Beancount's function on a generated grid
(`scripts/oracle/tests/test_tolerance_port.py`).
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.domain.tolerance import balance_tolerance

pytestmark = [pytest.mark.inv("INV-02"), pytest.mark.cap("CAP-RECON-THROUGH")]

VECTORS = Path(__file__).resolve().parents[3] / "corpora" / "vectors" / "vectors.json"


def balance_vectors() -> list[dict[str, Any]]:
    data = json.loads(VECTORS.read_text(encoding="utf-8"), parse_float=Decimal)
    return list(data["families"]["balance"])


def port(vector: dict[str, Any]) -> Decimal | None:
    inp = vector["input"]
    number = inp["amount"].split()[0]
    explicit = None if inp["tolerance"] is None else Decimal(inp["tolerance"])
    return balance_tolerance(Decimal(number), Decimal(inp["multiplier"]), explicit)


def failed_by_tolerance(vector: dict[str, Any]) -> bool | None:
    """Beancount's verdict on the check: True when it failed on the difference, False when it passed, None when it
    refused the check for another reason (a currency the account does not allow)."""
    errors = vector["output"]["errors"]
    if not errors:
        return False
    return True if all(e.startswith("Balance failed") for e in errors) else None


@pytest.mark.parametrize("vector", balance_vectors(), ids=lambda v: v["id"])
def test_the_port_gives_beancounts_tolerance_with_its_scale(vector: dict[str, Any]) -> None:
    got = port(vector)
    assert got is not None
    assert format(got, "f") == vector["output"]["tolerance"]  # the same number and scale: 0.010, never 0.01


@pytest.mark.parametrize("vector", balance_vectors(), ids=lambda v: v["id"])
def test_the_ports_tolerance_explains_beancounts_verdict(vector: dict[str, Any]) -> None:
    verdict = failed_by_tolerance(vector)
    tolerance = port(vector)
    assert tolerance is not None
    if verdict is None:  # refused for another reason (a currency the account does not allow): no verdict to explain
        assert vector["id"] == "balance/currency-not-allowed"
        return
    assert (abs(Decimal(vector["output"]["difference"])) > tolerance) is verdict


def test_the_vectors_hold_the_cases_the_design_names() -> None:
    """The population: every vector of the family is checked above; these are the cases T7 names, by id."""
    ids = {v["id"] for v in balance_vectors()}
    named = {
        "balance/two-decimals-0.008-agrees",
        "balance/two-decimals-0.02-differs",
        "balance/integer-zero-tolerance",
        "balance/explicit-tolerance",
        "balance/explicit-on-an-integer",
        "balance/multiplier-option",
        "balance/negative-multiplier-kept",
        "balance/one-decimal-tolerates-0.1",
    }
    assert named <= ids
    assert len(ids) == 16


def test_must_not_pass_0_008_at_two_decimals_is_no_difference() -> None:
    tolerance = balance_tolerance(Decimal("6992.00"), Decimal("0.5"), None)
    assert tolerance is not None
    assert tolerance == Decimal("0.010")
    assert abs(Decimal("6992.008") - Decimal("6992.00")) <= tolerance


def test_must_not_pass_0_02_at_two_decimals_never_agrees() -> None:
    tolerance = balance_tolerance(Decimal("6992.00"), Decimal("0.5"), None)
    assert tolerance is not None
    assert abs(Decimal("6992.02") - Decimal("6992.00")) > tolerance


def test_must_not_pass_an_integer_amount_gets_no_tolerance() -> None:
    assert balance_tolerance(Decimal("6992"), Decimal("0.5"), None) == 0
    assert balance_tolerance(Decimal("-6992"), Decimal("7"), None) == 0
    assert balance_tolerance(Decimal("1E+2"), Decimal("0.5"), None) == 0  # a positive exponent is no decimal


def test_must_not_pass_an_unknown_multiplier_is_never_a_guessed_half() -> None:
    assert balance_tolerance(Decimal("6992.00"), None, None) is None
    # where the multiplier is not read, its absence changes nothing (Beancount does not read it either)
    assert balance_tolerance(Decimal("6992"), None, None) == 0
    assert balance_tolerance(Decimal("6992.00"), None, Decimal("0.1")) == Decimal("0.1")


def test_a_negative_multiplier_is_kept() -> None:
    assert format(balance_tolerance(Decimal("100.00"), Decimal("-0.5"), None) or 0, "f") == "-0.010"


def test_the_explicit_tolerance_is_returned_as_written() -> None:
    explicit = Decimal("0.100")
    got = balance_tolerance(Decimal("100.00"), Decimal("0.5"), explicit)
    assert got is explicit


def test_the_scale_of_the_amount_decides_never_its_value() -> None:
    assert format(balance_tolerance(Decimal("6992.5"), Decimal("0.5"), None) or 0, "f") == "0.10"
    assert format(balance_tolerance(Decimal("6992.50"), Decimal("0.5"), None) or 0, "f") == "0.010"
    assert format(balance_tolerance(Decimal("0.00000000"), Decimal("0.5"), None) or 0, "f") == "0.000000010"


def test_a_number_that_is_not_finite_is_refused() -> None:
    for text in ("NaN", "Infinity", "-Infinity", "sNaN"):
        with pytest.raises(ValueError, match="finite"):
            balance_tolerance(Decimal(text), Decimal("0.5"), None)
