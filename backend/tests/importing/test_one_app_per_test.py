"""One app per test in Import's tests (`tests.importing.session_support`, `conftest.py`; S1522).

Must not pass: an app built at every call again; one kept past its test, passed or failed; one shared by two rigs; a
restart asked for that gives the same app.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.importing import session_support
from tests.importing.session_support import SessionRig, one_app_per_test
from tests.mcp.support import data_of
from tests.transactions.support import K

LIST = "import.sessions.list"


@pytest.fixture
def built(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Every app a rig builds."""
    apps: list[Any] = []
    real = session_support.create_app

    def counted(*a: Any, **k: Any) -> Any:
        apps.append(real(*a, **k))
        return apps[-1]

    monkeypatch.setattr(session_support, "create_app", counted)
    return apps


def test_a_rig_builds_one_app_for_the_window_and_one_for_its_ai_apps(tmp_path: Path, built: list[Any]) -> None:
    rig = SessionRig(tmp_path)
    rig.get(LIST)
    rig.get(LIST)
    rig.post(LIST, {})
    rig.post_text(LIST, "{}")
    assert len(built) == 1
    first, second = rig.agent(), rig.agent()
    assert data_of(first.call("import_sessions_list", {"workspace": K})) == {"sessions": []}
    assert first.app is second.app is built[1]
    assert rig.http.app is built[0]
    assert len(built) == 2


def test_a_restart_and_another_rig_each_get_an_app_of_their_own(tmp_path: Path, built: list[Any]) -> None:
    folders = tmp_path / "a", tmp_path / "b"
    for folder in folders:
        folder.mkdir()
    rig, other = (SessionRig(folder) for folder in folders)
    before = rig.http.app, rig.agent().app, other.http.app
    rig.restart_app()
    after = rig.http.app, rig.agent().app
    assert len({id(a) for a in (*before, *after)}) == len(built) == 5
    assert other.http.app is before[2]


def test_an_app_is_closed_when_its_test_ends_and_when_it_fails(tmp_path: Path) -> None:
    held: list[Any] = []

    def failing() -> None:
        with one_app_per_test() as kept:
            rig = SessionRig(tmp_path)
            held.extend((kept, rig))
            rig.get(LIST)
            raise AssertionError

    with pytest.raises(AssertionError):
        failing()
    kept, rig = held
    assert kept.closed
    with pytest.raises(RuntimeError, match="test has ended"):
        rig.get(LIST)
    folder = tmp_path / "next"
    folder.mkdir()
    SessionRig(folder).get(LIST)  # the test around it goes on with its own


def test_the_folders_fixture_has_opened_this_test(request: pytest.FixtureRequest, tmp_path: Path) -> None:
    assert "_one_app_per_test" in request.fixturenames
    rig = SessionRig(tmp_path)
    assert rig.http.app is rig.http.app
