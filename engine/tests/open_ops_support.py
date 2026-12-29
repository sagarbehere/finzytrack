"""Helpers other test modules use, moved out of `tests.test_open_ops` (S1063): a test module never imports another
(`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest


def on_a_share(monkeypatch: pytest.MonkeyPatch, folder: Path) -> None:
    """The adapter answers `remote()` True for `folder` and every folder in it, as Windows' answers for a network
    share there, and its own answer elsewhere (S0134). On macOS and Linux, whose adapters never answer True (owner,
    2026-11-19: "Windows only (Recommended)"), this tests the ops' handling of the refusal only."""
    from ledger_engine.fs.this_os import for_this_os

    with for_this_os().open_dir(str(folder)) as h:
        cls = type(h)
    real = cls.remote

    def remote(self: Any) -> bool | None:
        p = Path(self.path()).resolve()
        return p == folder or folder in p.parents or real(self)

    monkeypatch.setattr(cls, "remote", remote)


def tree(folder: Path) -> list[str]:
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*"))
