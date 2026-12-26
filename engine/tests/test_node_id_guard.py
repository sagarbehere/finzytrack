"""A test id over `MAX_ID` characters fails the run at collection (S1511; `tests/node_id_guard.py`, the same file as
the backend's, whose tests run the guard itself: `backend/tests/test_node_id_guard.py`). Here: the engine's conftest
wires it."""

from __future__ import annotations

import pytest

from tests import node_id_guard


def test_the_conftest_wires_the_guard(request: pytest.FixtureRequest) -> None:
    assert request.config.stash.get(node_id_guard.CHECKED, False)
    hook = request.config.pluginmanager.hook
    if request.config.pluginmanager.has_plugin("xdist"):
        impls = [impl.function for impl in hook.pytest_xdist_node_collection_finished.get_hookimpls()]
        assert node_id_guard.pytest_xdist_node_collection_finished in impls
