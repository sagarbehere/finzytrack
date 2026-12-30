"""The session store's `Step` for tests that do not exercise a request's digest (S1500): `body` is required in the
product (S0307 verifier r3, V3-2), so this gives one fixed digest unless the test names its own."""

from __future__ import annotations

from typing import Any

from app.platform import sessions

TEST_BODY = "test-request-digest"


def Step(event: str, answer: Any, **more: Any) -> sessions.Step:
    more.setdefault("body", TEST_BODY)
    return sessions.Step(event, answer, **more)
