"""Import's tests keep one app per test (S1522; `tests.importing.session_support.one_app_per_test`)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from tests.importing.session_support import one_app_per_test


@pytest.fixture(autouse=True)
def _one_app_per_test() -> Iterator[None]:
    """Closed at the end of the test, a failed one's too: a fixture's teardown always runs."""
    with one_app_per_test():
        yield
