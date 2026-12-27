"""The "Allow AI agents" switch's operations: `agents.get` and `agents.allow` (S0248, BL-0392, routes until S1038;
BL-1036: window-only registry operations; `design/specs/shared-layer.md` §4.2; ADR-0021; the owner, 2026-12-03: agent
access "Off until switched on (Recommended)").

Spec: §4.2 ("Settings gets an 'Allow AI agents' switch, off by default"; "an app-level file, `agents.json` ... written
with `replace_app_file`"; "Turning it on shows the one-time setup for Claude Desktop: the config snippet with the bridge
command and a Copy button"), the brief (the route updates the switch in memory, so the next agent call sees it at once;
a failed write leaves agents off, `AGENT_SWITCH_NOT_SAVED`), INV-22 (fail closed), ADR-0040 (only the window reaches
it: the agent token reaches `POST /mcp` only, which `tests/api/test_callers.py` holds for every route of the route
table; over MCP the operations are unknown, `tests/agents/test_window_only.py`). Each refusal sits beside the call that
must pass (EP-29).
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest

from app.api.callers import TOKEN_HEADER
from app.workspaces.access import Unknown
from tests.api.support import AGENT_TOKEN, FakeContainer, FixedAccess, body, client, create_app
from tests.mcp.support import Agent, error_of

GET = "/api/ops/agents.get"
URL = "/api/ops/agents.allow"


def choice(allowed: object, **more: Any) -> dict[str, Any]:
    return {"request_id": str(uuid.uuid4()), "allowed": allowed, **more}


def app_of(container: FakeContainer) -> Any:
    return create_app(lambda: container)


@pytest.mark.cap("CAP-MCP-AGENT-SWITCH")
@pytest.mark.op("agents.get")
def test_the_switch_reads_off_with_the_desktop_setup_for_this_install() -> None:
    container = FakeContainer(FixedAccess(Unknown()))
    r = client(app_of(container)).get(GET)
    assert r.status_code == 200
    data = body(r)["data"]
    assert data["allowed"] is False
    assert json.loads(data["desktop_config"]) == {
        "mcpServers": {
            "finzytrack": {
                "command": container.bridge.python,
                "args": ["-I", "-m", "app.mcp.bridge", "--app-local-data", container.bridge.app_local_data],
            }
        }
    }


@pytest.mark.cap("CAP-MCP-AGENT-SWITCH")
@pytest.mark.op("agents.allow")
def test_turning_it_on_answers_on_and_the_next_agent_call_is_served_then_off_refuses_it() -> None:
    container = FakeContainer(FixedAccess(Unknown()))
    app = app_of(container)
    agent = Agent(app)
    assert error_of(agent.call("workspaces_current"))["code"] == "AGENT_ACCESS_OFF"
    on = client(app).request("POST", URL, json=choice(True))
    assert on.status_code == 200
    assert body(on)["data"]["allowed"] is True
    assert agent.call("workspaces_current")["isError"] is False
    assert body(client(app).get(GET))["data"]["allowed"] is True
    off = client(app).request("POST", URL, json=choice(False))
    assert body(off)["data"]["allowed"] is False
    assert error_of(agent.call("workspaces_current"))["code"] == "AGENT_ACCESS_OFF"


@pytest.mark.error_code("AGENT_SWITCH_NOT_SAVED")
@pytest.mark.parametrize("asked", [True, False])
def test_a_failed_write_is_not_saved_and_leaves_agents_off(asked: bool) -> None:
    container = FakeContainer(FixedAccess(Unknown()), agents=not asked, switch_fails=True)
    app = app_of(container)
    r = client(app, raise_app_exceptions=False).request("POST", URL, json=choice(asked))
    assert r.status_code == 503
    error = body(r)["error"]
    assert error["code"] == "AGENT_SWITCH_NOT_SAVED"
    assert "off" in error["message"]
    assert container.agents is False
    assert body(client(app).get(GET))["data"]["allowed"] is False


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param({"request_id": str(uuid.uuid4())}, id="no answer"),
        pytest.param(choice("true"), id="a text"),
        pytest.param(choice(1), id="a number"),
        pytest.param(choice(None), id="null"),
        pytest.param(choice(True, other=1), id="an extra field"),
        pytest.param({"allowed": True}, id="no request id"),
    ],
)
def test_anything_but_a_json_boolean_is_refused_and_changes_nothing(payload: dict[str, Any]) -> None:
    container = FakeContainer(FixedAccess(Unknown()))
    r = client(app_of(container), raise_app_exceptions=False).request("POST", URL, json=payload)
    assert r.status_code == 422
    assert body(r)["error"]["code"] == "VALIDATION_FAILED"
    assert container.agents is False


def test_the_agent_token_cannot_turn_agents_on() -> None:
    from app.api.contract import export_openapi
    from app.main import REGISTRY

    assert "post" in export_openapi(REGISTRY)["paths"][URL]  # the window's operation is served there
    container = FakeContainer(FixedAccess(Unknown()))
    r = client(app_of(container), raise_app_exceptions=False).request(
        "POST", URL, json=choice(True), headers={TOKEN_HEADER: AGENT_TOKEN}
    )
    assert r.status_code == 403
    assert body(r)["error"]["code"] == "CALLER_NOT_ALLOWED"
    assert container.agents is False


def test_the_switch_is_an_app_operation_that_writes_app_config() -> None:
    from app.api.contract import export_openapi
    from app.main import REGISTRY

    paths = export_openapi(REGISTRY)["paths"]
    assert paths[GET]["get"]["x-ft-scope"] == "app"
    assert paths[GET]["get"]["x-ft-writes"] == "none"
    assert paths[URL]["post"]["x-ft-scope"] == "app"
    assert paths[URL]["post"]["x-ft-writes"] == "config"


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_s1038_the_switchs_old_route_is_gone(method: str) -> None:
    container = FakeContainer(FixedAccess(Unknown()))
    r = client(app_of(container), raise_app_exceptions=False).request(method, "/api/app/agents", json={"allowed": True})
    assert r.status_code == 404
    assert body(r)["error"]["code"] == "ROUTE_NOT_FOUND"
    assert container.agents is False


def test_s1038_every_answer_is_never_cached() -> None:
    container = FakeContainer(FixedAccess(Unknown()))
    c = client(app_of(container))
    assert c.get(GET).headers["cache-control"] == "no-store"
    assert c.request("POST", URL, json=choice(True)).headers["cache-control"] == "no-store"


@pytest.mark.error_code("AGENT_SWITCH_NOT_SAVED")
def test_s1038_a_refused_switch_is_never_cached_either() -> None:
    """Verifier F2: the failed write's 503 and a bad body's 422 say `no-store` as the answer that passes does."""
    container = FakeContainer(FixedAccess(Unknown()), switch_fails=True)
    c = client(app_of(container), raise_app_exceptions=False)
    failed = c.request("POST", URL, json=choice(True))
    bad = c.request("POST", URL, json=choice("yes"))
    assert (failed.status_code, bad.status_code) == (503, 422)
    assert failed.headers.get("cache-control") == "no-store"
    assert bad.headers.get("cache-control") == "no-store"
