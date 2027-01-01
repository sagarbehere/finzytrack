"""S1534: the engine's and the backend's property tests get their steady draws from one file, `tests/steady_draws.py`,
kept the same in both with its test (their environments are apart, ADR-0054)."""

from __future__ import annotations

import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


class SameFile(unittest.TestCase):
    def test_the_engine_and_the_backend_share_one_file(self) -> None:
        for name in ("steady_draws.py", "test_steady_draws.py"):
            with self.subTest(name=name):
                backend, engine = ((REPO / p / "tests" / name).read_bytes() for p in ("backend", "engine"))
                self.assertEqual(engine, backend, f"engine/tests/{name} differs from backend/tests/{name}")


if __name__ == "__main__":
    unittest.main()
