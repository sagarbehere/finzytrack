"""The main sidecar's tolerance port equals Beancount's `get_balance_tolerance` on a generated grid (S0328; A-accounts
T7; ADR-0024 as amended 2026-12-14; INV-02).

`backend/src/app/domain/tolerance.py` is stdlib only, so it is loaded here by its path, in the oracle's environment
where Beancount is installed (the main sidecar never imports Beancount, ADR-0054). Every amount, multiplier and
explicit tolerance of the grid goes through both, and the two numbers must be the same with the same scale (`0.010`,
never `0.01`). The vectors (`corpora/vectors/`, family `balance`) are the backend suite's oracle; this grid adds the
shapes a ledger rarely writes: many decimals, a positive exponent, a negative or zero multiplier, a multiplier past
Beancount's 28 digits (rounded alike), an explicit tolerance with trailing zeros or a sign.
"""

from __future__ import annotations

import datetime
import importlib.util
import itertools
import unittest
from decimal import Decimal
from pathlib import Path
from types import ModuleType

from beancount.core import amount, data
from beancount.ops.balance import get_balance_tolerance

PORT = Path(__file__).resolve().parents[3] / "backend" / "src" / "app" / "domain" / "tolerance.py"

AMOUNTS = (
    "0", "7", "100", "-1212", "1E+2", "100.0", "100.00", "-1212.65", "6992.5", "6992.50", "6992.505", "0.001",
    "0E-8", "0.00000001", "12345678901234567890.123456", "1.0000000000000000000000000000001", "-0.5",
)
MULTIPLIERS = ("0.5", "0.6", "-0.5", "0", "1", "3", "0.25", "0.1234567890123456789012345678901", "1E+3", "0.50")
EXPLICIT = (None, "0.1", "0", "0.0100", "-0.1", "5")


def load_port() -> ModuleType:
    spec = importlib.util.spec_from_file_location("finzytrack_tolerance_port", PORT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def beancount(number: str, multiplier: str, explicit: str | None) -> Decimal:
    entry = data.Balance(
        {"filename": "<grid>", "lineno": 1},
        datetime.date(2026, 12, 1),
        "Assets:Bank",
        amount.Amount(Decimal(number), "EUR"),
        None if explicit is None else Decimal(explicit),
        None,
    )
    return get_balance_tolerance(entry, {"tolerance_multiplier": Decimal(multiplier)})


class Grid(unittest.TestCase):
    def test_the_port_equals_beancount_on_every_point(self) -> None:
        port = load_port()
        points = 0
        for number, multiplier, explicit in itertools.product(AMOUNTS, MULTIPLIERS, EXPLICIT):
            with self.subTest(number=number, multiplier=multiplier, explicit=explicit):
                want = beancount(number, multiplier, explicit)
                got = port.balance_tolerance(
                    Decimal(number), Decimal(multiplier), None if explicit is None else Decimal(explicit)
                )
                self.assertIsNotNone(got)
                self.assertEqual(format(got, "f"), format(want, "f"))
                self.assertEqual(got.as_tuple(), want.as_tuple())  # the sign of a zero and the scale too
            points += 1
        self.assertEqual(points, len(AMOUNTS) * len(MULTIPLIERS) * len(EXPLICIT))

    def test_an_unknown_multiplier_is_never_guessed(self) -> None:
        port = load_port()
        self.assertIsNone(port.balance_tolerance(Decimal("100.00"), None, None))
        with self.assertRaises(TypeError):  # Beancount cannot compute it either: None x 2
            beancount_none = data.Balance(
                {}, datetime.date(2026, 12, 1), "Assets:Bank", amount.Amount(Decimal("100.00"), "EUR"), None, None
            )
            get_balance_tolerance(beancount_none, {"tolerance_multiplier": None})


if __name__ == "__main__":
    unittest.main()
