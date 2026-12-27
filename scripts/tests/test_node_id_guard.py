"""S1511: the backend's and the engine's suites refuse a test id over 1,000 characters at collection through one
guard, `tests/node_id_guard.py`, kept as the same file in both (their environments are apart, ADR-0054); the backend's
tests run the guard itself (`backend/tests/test_node_id_guard.py`), so the engine's copy must be byte for byte the
same."""

from __future__ import annotations

import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


class SameGuard(unittest.TestCase):
    def test_the_engine_and_the_backend_share_one_guard(self) -> None:
        backend = (REPO / "backend/tests/node_id_guard.py").read_bytes()
        engine = (REPO / "engine/tests/node_id_guard.py").read_bytes()
        self.assertEqual(engine, backend, "engine/tests/node_id_guard.py differs from backend/tests/node_id_guard.py")


if __name__ == "__main__":
    unittest.main()
