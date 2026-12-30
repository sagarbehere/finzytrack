"""Helpers other test modules use, moved out of `tests.ledger.test_cloud_unavailable` (S1063): a test module never
imports another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest

from ledger_engine.fs.port import CloudUnavailable
from ledger_engine.ledger import fingerprint


def _cloud(p: str) -> OSError:
    return CloudUnavailable(p, "ReadFile")


def offline(monkeypatch: pytest.MonkeyPatch, path: str, err: Callable[[str], OSError] | None = None) -> None:
    """`fingerprint.chunks` of `path` raises `err(path)` (default: `CloudUnavailable`, as on Windows offline)."""
    real = fingerprint.chunks

    def chunks(p: str, size: int = 1 << 20) -> Iterator[bytes]:
        if p == path:
            raise (err or _cloud)(p)
        return real(p, size)

    monkeypatch.setattr(fingerprint, "chunks", chunks)
