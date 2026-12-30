"""Helpers other test modules use, moved out of `tests.platform.test_session_store` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.importing.session_family import FAMILY
from app.platform.callers import Caller
from app.platform.sessions import (
    Answered,
    NewSource,
    SessionStore,
    View,
)
from tests.platform.steps import Step

WINDOW = Caller("window")


KEY_A = "AbCdEfGh-_1"  # S1006: an AI app is known by its key's id


KEY_B = "ZyXwVuTs012"


AGENT = Caller("agent", "Claude Desktop", "conv-1", KEY_A)


AGENT_OTHER_THREAD = Caller("agent", "Claude Desktop", "conv-2", KEY_A)


OTHER = Caller("agent", "Other Agent", None, KEY_B)


T0 = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)


def uid() -> str:
    return str(uuid.uuid4())


class Clock:
    def __init__(self) -> None:
        self.at = T0

    def now(self) -> datetime:
        return self.at


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store(tmp_path: Path, clock: Clock) -> SessionStore:
    return SessionStore(tmp_path / "local" / "k", FAMILY, clock.now)


def root(tmp_path: Path) -> Path:
    return tmp_path / "local" / "k" / "import-sessions"


def echo(v: View) -> dict[str, Any]:
    return {"revision": v.revision, "state": v.state}


def drafts(n: int, start: int = 0) -> Iterator[dict[str, Any]]:
    for i in range(start, start + n):
        yield {"draft_id": f"d{i}", "payee": f"Payee {i}", "amount": "1.00"}


def source(n: int = 3) -> tuple[str, NewSource]:
    """Its last draft is padded so that the drafts are about 650 bytes: with the create's line (about 300) and an
    edit's (about 240) counted whole (S1515), the first edit does not fold and the second does."""
    sid = uid()
    made = [*drafts(n)]
    if 0 < n < 11:
        made[-1]["memo"] = "m" * (590 - 52 * (n - 1))
    return sid, NewSource(sid, {"path_name": "statement.csv"}, made)


def created(store: SessionStore, owner: Caller = WINDOW, n: int = 3) -> tuple[str, str]:
    """A session with one source of `n` drafts: (session id, source id)."""
    session_id, (source_id, src) = uid(), source(n)
    out = store.create(owner, session_id, uid(), Step("source_added", echo, source=src))
    assert isinstance(out, Answered), out
    return session_id, source_id
