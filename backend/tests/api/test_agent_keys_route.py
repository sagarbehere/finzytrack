"""The AI app keys' routes: `/api/app/agents/keys…`, the window's only (S0323, BL-0518 K1a).

Spec: `design/specs/verticals/S-K-ai-app-keys.md` §3 ("The answer carries the key once (`Cache-Control: no-store`);
never logged, never in a URL"; the 51st key's words; the three cases; "Not saved: … is blocked until Finzytrack
restarts"), §8 ("keys change only through the window's routes `/api/app/agents/keys…` (shell token only)"), §4.1 (the
key in the AI app's environment, never in `args`), INV-22, INV-23. Each refusal sits beside the call that must pass
(EP-29).
"""

from __future__ import annotations

import errno
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.api.callers import TOKEN_HEADER
from app.platform.adapters.app_files import ReplaceFailedError
from app.platform.adapters.app_folder import AppFolder
from app.platform.agent_keys import KEYS_FILE, AgentKeys
from app.platform.clock import FrozenClock
from app.workspaces.access import Unknown
from tests.api.support import AGENT_TOKEN, FakeContainer, FixedAccess, body, client, create_app

pytestmark = [pytest.mark.cap("CAP-MCP-KEYS")]

URL = "/api/app/agents/keys"
CLOCK = FrozenClock(datetime(2026, 12, 13, 10, 0, tzinfo=UTC))


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "local"
    path.mkdir()
    return path


def rig(folder: Path, fails: bool = False) -> tuple[FakeContainer, Any]:
    def replace(app: AppFolder, name: str, data: bytes) -> None:
        raise ReplaceFailedError(errno.EIO, replaced=False)

    keys = (
        AgentKeys.load(AppFolder.of(folder), CLOCK, replace) if fails else AgentKeys.load(AppFolder.of(folder), CLOCK)
    )
    container = FakeContainer(FixedAccess(Unknown()), keys=keys)
    return container, client(create_app(lambda: container), raise_app_exceptions=False)


def create(c: Any, name: str = "Tallyfox", may: str = "change", **more: Any) -> Any:
    return c.request("POST", URL, json={"name": name, "may": may, **more})


def code(r: Any) -> str:
    return body(r)["error"]["code"]


def test_create_answers_the_key_once_with_no_store_and_the_desktop_config_holding_it(folder: Path) -> None:
    container, c = rig(folder)
    r = create(c)
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store"
    data = body(r)["data"]
    key = data["key"]
    assert key.startswith("ftk_")
    assert data["entry"]["name"] == "Tallyfox"
    assert data["entry"]["may"] == "change"
    assert data["entry"]["per_hour"] == 60
    assert data["entry"]["blocked"] is False
    assert "hash" not in data["entry"]
    server = json.loads(data["desktop_config"])["mcpServers"]["finzytrack"]
    assert server["env"] == {"FINZYTRACK_KEY": key}
    assert key not in json.dumps(server["args"])  # never in argv
    assert server["command"] == container.bridge.python
    listed = c.get(URL)
    assert listed.status_code == 200
    assert key not in listed.text
    assert key.split("_", 2)[2][-43:] not in listed.text
    assert "hash" not in listed.text
    assert body(listed)["data"] == {"state": "ok", "keys": [data["entry"]]}
    assert key not in (folder / KEYS_FILE).read_text()


def test_the_list_is_empty_with_no_file(folder: Path) -> None:
    _, c = rig(folder)
    assert body(c.get(URL))["data"] == {"state": "ok", "keys": []}


def test_change_revoke_and_remove(folder: Path) -> None:
    _, c = rig(folder)
    key_id = body(create(c, per_hour=5))["data"]["entry"]["id"]
    r = c.request("POST", f"{URL}/{key_id}", json={"name": "Ledgerbot", "may": "read", "per_hour": 7})
    assert r.status_code == 200
    entry = body(r)["data"]["entry"]
    assert (entry["name"], entry["may"], entry["per_hour"]) == ("Ledgerbot", "read", 7)
    r = c.request("POST", f"{URL}/{key_id}/remove")
    assert r.status_code == 409
    assert code(r) == "AGENT_KEY_NOT_REVOKED"
    r = c.request("POST", f"{URL}/{key_id}/revoke")
    assert body(r)["data"]["entry"]["revoked_at"] == CLOCK.at.isoformat()
    r = c.request("POST", f"{URL}/{key_id}", json={"name": "Again"})
    assert r.status_code == 409
    assert code(r) == "AGENT_KEY_REVOKED"
    r = c.request("POST", f"{URL}/{key_id}/remove")
    assert body(r)["data"] == {"entry": None}
    assert body(c.get(URL))["data"]["keys"] == []


@pytest.mark.error_code("AGENT_KEY_UNKNOWN")
def test_an_unknown_id_is_not_found(folder: Path) -> None:
    _, c = rig(folder)
    for path in (f"{URL}/ZZZZZZZZZZZ", f"{URL}/ZZZZZZZZZZZ/revoke", f"{URL}/ZZZZZZZZZZZ/remove"):
        r = c.request("POST", path, json={"name": "X"} if path.endswith("Z") else None)
        assert r.status_code == 404, path
        assert code(r) == "AGENT_KEY_UNKNOWN"


@pytest.mark.error_code("AGENT_KEY_REVOKED")
def test_a_revoked_key_cannot_be_revoked_again(folder: Path) -> None:
    _, c = rig(folder)
    key_id = body(create(c))["data"]["entry"]["id"]
    c.request("POST", f"{URL}/{key_id}/revoke")
    r = c.request("POST", f"{URL}/{key_id}/revoke")
    assert code(r) == "AGENT_KEY_REVOKED"


@pytest.mark.error_code("AGENT_KEY_NOT_REVOKED")
def test_an_active_key_is_not_removed(folder: Path) -> None:
    _, c = rig(folder)
    key_id = body(create(c))["data"]["entry"]["id"]
    assert code(c.request("POST", f"{URL}/{key_id}/remove")) == "AGENT_KEY_NOT_REVOKED"
    assert len(body(c.get(URL))["data"]["keys"]) == 1


@pytest.mark.error_code("AGENT_KEY_NAME_TAKEN")
def test_a_taken_name_is_refused_ignoring_case(folder: Path) -> None:
    _, c = rig(folder)
    create(c)
    r = create(c, name="TALLYFOX")
    assert r.status_code == 409
    assert code(r) == "AGENT_KEY_NAME_TAKEN"


@pytest.mark.error_code("AGENT_KEYS_FULL")
def test_the_fifty_first_key_is_refused_with_the_designs_words(folder: Path) -> None:
    _, c = rig(folder)
    for i in range(50):
        assert create(c, name=f"App {i}").status_code == 200
    r = create(c, name="One more")
    assert r.status_code == 409
    error = body(r)["error"]
    assert error["code"] == "AGENT_KEYS_FULL"
    assert error["message"] == "Finzytrack keeps at most 50 AI app keys, revoked ones included."
    assert error["next_step"] == "Remove a revoked key first."


@pytest.mark.error_code("AGENT_KEYS_UNAVAILABLE")
@pytest.mark.parametrize(
    ("data", "why"),
    [(b"{not json", "damaged"), (json.dumps({"format": 2, "keys": []}).encode(), "newer")],
)
def test_a_damaged_or_newer_list_is_said_and_refuses_every_change(folder: Path, data: bytes, why: str) -> None:
    (folder / KEYS_FILE).write_bytes(data)
    _, c = rig(folder)
    assert body(c.get(URL))["data"] == {"state": why, "keys": []}
    r = create(c)
    assert r.status_code == 503
    assert code(r) == "AGENT_KEYS_UNAVAILABLE"
    assert body(r)["error"]["details"] == {"why": why}
    assert (folder / KEYS_FILE).read_bytes() == data


@pytest.mark.error_code("AGENT_KEYS_NOT_SAVED")
def test_a_create_whose_write_failed_changed_nothing(folder: Path) -> None:
    _, c = rig(folder, fails=True)
    r = create(c)
    assert r.status_code == 503
    assert code(r) == "AGENT_KEYS_NOT_SAVED"
    assert "ftk_" not in r.text
    assert body(c.get(URL))["data"]["keys"] == []


@pytest.mark.error_code("AGENT_KEY_REVOKE_NOT_SAVED")
def test_a_revoke_whose_write_failed_blocks_the_key_and_says_the_revoke_was_not_saved(folder: Path) -> None:
    """S0323 round 1, red team RT-4: the words say the revoke did not happen and the key works again after a restart
    unless the revoke is tried again (the outcome exactly, class (a))."""
    _, ok = rig(folder)
    key_id = body(create(ok))["data"]["entry"]["id"]
    container, c = rig(folder, fails=True)
    r = c.request("POST", f"{URL}/{key_id}/revoke")
    assert r.status_code == 503
    error = body(r)["error"]
    assert error["code"] == "AGENT_KEY_REVOKE_NOT_SAVED"
    assert error["message"] == (
        "Not revoked: Finzytrack could not save the revoke. The app is blocked until Finzytrack restarts, but then "
        "its key works again."
    )
    assert error["next_step"] == (
        "Revoke the key again now. If it keeps failing, check that Finzytrack's app data folder can be written."
    )
    entry = body(c.get(URL))["data"]["keys"][0]
    assert entry["blocked"] is True
    assert entry["revoked_at"] is None  # the file still holds the key as it was
    assert container.keys.blocked(key_id)


@pytest.mark.error_code("AGENT_KEY_BLOCKED")
def test_a_change_whose_write_failed_blocks_the_key_and_says_so(folder: Path) -> None:
    """Design §3: "Not saved: … is blocked until Finzytrack restarts. It may then connect again." (the window puts
    the app's name with it, D11)."""
    _, ok = rig(folder)
    key_id = body(create(ok))["data"]["entry"]["id"]
    container, c = rig(folder, fails=True)
    r = c.request("POST", f"{URL}/{key_id}", json={"may": "read"})
    assert r.status_code == 503
    error = body(r)["error"]
    assert error["code"] == "AGENT_KEY_BLOCKED"
    assert error["message"] == (
        "Not saved: Finzytrack could not save the change to this AI app's key. The app is blocked until Finzytrack "
        "restarts. It may then connect again, as before the change."
    )
    assert container.keys.blocked(key_id)


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param({}, id="nothing"),
        pytest.param({"name": "Tallyfox"}, id="no level"),
        pytest.param({"name": "Tallyfox", "may": "propose"}, id="a third level"),
        pytest.param({"name": "", "may": "read"}, id="an empty name"),
        pytest.param({"name": " Tallyfox", "may": "read"}, id="a space before"),
        pytest.param({"name": "x" * 41, "may": "read"}, id="a long name"),
        pytest.param({"name": 5, "may": "read"}, id="a number for a name"),
        pytest.param({"name": "Tallyfox", "may": "read", "per_hour": 0}, id="a limit of 0"),
        pytest.param({"name": "Tallyfox", "may": "read", "per_hour": 1001}, id="a limit over 1000"),
        pytest.param({"name": "Tallyfox", "may": "read", "per_hour": "60"}, id="a text limit"),
        pytest.param({"name": "Tallyfox", "may": "read", "per_hour": True}, id="a boolean limit"),
        pytest.param({"name": "Tallyfox", "may": "read", "other": 1}, id="an extra field"),
    ],
)
def test_a_bad_create_is_refused_before_the_store_and_writes_nothing(folder: Path, payload: dict[str, Any]) -> None:
    _, c = rig(folder)
    r = c.request("POST", URL, json=payload)
    assert r.status_code == 422
    assert code(r) == "VALIDATION_FAILED"
    assert not (folder / KEYS_FILE).exists()


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param({"name": "X", "revoked": True}, id="an extra field"),
        pytest.param({"name": ""}, id="an empty name"),
        pytest.param({"name": "Tallyfox "}, id="a space after"),
        pytest.param({"name": "x" * 41}, id="a long name"),
        pytest.param({"may": "propose"}, id="a third level"),
        pytest.param({"per_hour": 0}, id="a limit of 0"),
        pytest.param({"per_hour": 1001}, id="a limit over 1000"),
        pytest.param({"per_hour": "60"}, id="a text limit"),
        pytest.param({"name": None, "may": None, "per_hour": True}, id="a boolean limit"),
    ],
)
def test_a_bad_change_is_refused_before_the_store_and_writes_nothing(folder: Path, payload: dict[str, Any]) -> None:
    """S0323 round 1, verifier V-5 (EP-29): the change route's body is checked as the create's is."""
    _, c = rig(folder)
    key_id = body(create(c))["data"]["entry"]["id"]
    before = (folder / KEYS_FILE).read_bytes()
    r = c.request("POST", f"{URL}/{key_id}", json=payload)
    assert r.status_code == 422, r.text
    assert code(r) == "VALIDATION_FAILED"
    assert (folder / KEYS_FILE).read_bytes() == before


def test_an_empty_change_answers_the_key_and_writes_nothing(folder: Path) -> None:
    """V-5: `{}` changes nothing, so nothing is written, and a failing write can never block the key."""
    _, ok = rig(folder)
    made = body(create(ok))["data"]["entry"]
    container, c = rig(folder, fails=True)
    r = c.request("POST", f"{URL}/{made['id']}", json={})
    assert r.status_code == 200, r.text
    assert body(r)["data"]["entry"] == made
    assert not container.keys.blocked(made["id"])


@pytest.mark.error_code("AGENT_KEYS_UNAVAILABLE")
@pytest.mark.skipif(sys.platform == "win32", reason="POSIX mode bits")
def test_a_key_file_others_may_write_is_said_and_refuses_every_change(folder: Path) -> None:
    """S0323 round 1, red team RT-1: `shared`, never read, never rewritten."""
    path = folder / KEYS_FILE
    path.write_bytes(json.dumps({"format": 1, "keys": []}).encode())
    path.chmod(0o666)
    _, c = rig(folder)
    assert body(c.get(URL))["data"] == {"state": "shared", "keys": []}
    r = create(c)
    assert r.status_code == 503
    assert code(r) == "AGENT_KEYS_UNAVAILABLE"
    assert body(r)["error"]["details"] == {"why": "shared"}
    assert path.read_bytes() == json.dumps({"format": 1, "keys": []}).encode()


def test_a_path_id_not_of_the_keys_form_is_refused(folder: Path) -> None:
    _, c = rig(folder)
    r = c.request("POST", f"{URL}/short/revoke")
    assert r.status_code == 422
    assert code(r) == "VALIDATION_FAILED"


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", URL),
        ("POST", URL),
        ("POST", URL + "/AAAAAAAAAAA"),
        ("POST", URL + "/AAAAAAAAAAA/revoke"),
        ("POST", URL + "/AAAAAAAAAAA/remove"),
    ],
)
def test_the_agent_token_reaches_no_key_route(folder: Path, method: str, path: str) -> None:
    _, c = rig(folder)
    r = c.request(method, path, json={"name": "Tallyfox", "may": "change"}, headers={TOKEN_HEADER: AGENT_TOKEN})
    assert r.status_code == 403
    assert code(r) == "CALLER_NOT_ALLOWED"
    assert not (folder / KEYS_FILE).exists()


def test_the_key_routes_are_app_routes_that_write_app_config() -> None:
    from app.api.contract import export_openapi
    from app.main import REGISTRY

    paths = export_openapi(REGISTRY)["paths"]
    assert paths[URL]["get"]["x-ft-scope"] == "app"
    assert paths[URL]["get"]["x-ft-writes"] == "none"
    for path in (URL, URL + "/{key_id}", URL + "/{key_id}/revoke", URL + "/{key_id}/remove"):
        assert paths[path]["post"]["x-ft-scope"] == "app"
        assert paths[path]["post"]["x-ft-writes"] == "config"
