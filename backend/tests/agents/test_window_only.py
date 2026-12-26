"""The AI apps' switch and keys are the window's alone, as registry operations (S1038, BL-1036; the owner's OQ-1 B,
2026-12-18: every durable action is a registry operation, marked window-only or AI-allowed).

Spec: S-K §8 (an AI app can never make or change a key), shared-layer §4.2 (an agent can never turn itself on),
§2.1 (`agents=False`: no MCP tool, `OPERATION_UNKNOWN` to every caller but the window; the assistant follows
`agents`). Before S1038 the caller gate alone held this (the agent token reaches `POST /mcp` only); now the registry's
declaration holds it on the one path every caller shares, so it cannot be lost by adding a tool. Each refusal sits
beside the window's call that passes (EP-29).
"""

from __future__ import annotations

import uuid
from typing import Any

import anyio
import pytest
from anyio import to_thread

from app.domain.errors import DomainError
from app.main import REGISTRY
from app.ops.dispatcher import Dispatcher
from app.platform.callers import WINDOW, Caller
from app.workspaces.access import Unknown
from tests.api.support import FakeContainer, FixedAccess, body, client, create_app
from tests.mcp.support import Agent, error_of

READS = ("agents.get", "agents.keys.list")
WRITES = ("agents.allow", "agents.keys.create", "agents.keys.change", "agents.keys.revoke", "agents.keys.remove")
ALL = READS + WRITES


def arguments(name: str) -> dict[str, Any]:
    """A valid input for each operation: so a refusal is the caller's, never the input's."""
    base: dict[str, Any] = {} if name in READS else {"request_id": str(uuid.uuid4())}
    match name:
        case "agents.allow":
            base["allowed"] = False
        case "agents.keys.create":
            base.update(name="Sneaky", may="change")
        case "agents.keys.change" | "agents.keys.revoke" | "agents.keys.remove":
            base["id"] = "AAAAAAAAAAA"
        case _:
            pass
    return base


def test_each_is_declared_window_only_in_the_app_scope_and_the_writes_write_config() -> None:
    for name in ALL:
        op = REGISTRY.get(name)
        assert (op.agents, op.scope) == (False, "app"), name
        assert op.writes == ("none" if name in READS else "config"), name


def test_an_ai_app_with_a_key_that_may_change_sees_no_tool_and_each_call_is_unknown() -> None:
    container = FakeContainer(FixedAccess(Unknown()), agents=True)
    agent = Agent(create_app(lambda: container))
    for name in ALL:
        REGISTRY.get(name)  # each is an operation (the window's), so "unknown" below is the caller's refusal
    listed = {tool["name"] for tool in agent.result("tools/list")["tools"]}
    assert listed  # the agent is served: the refusals below are of these operations, not of the agent
    for name in ALL:
        assert name.replace(".", "_") not in listed, name
        assert error_of(agent.call(name.replace(".", "_"), arguments(name)))["code"] == "OPERATION_UNKNOWN", name
    assert container.agents is True  # `agents.allow` with `allowed: false` never ran


@pytest.mark.parametrize("name", ALL)
def test_the_assistant_is_refused_each_as_unknown_and_the_window_is_served(name: str) -> None:
    container = FakeContainer(FixedAccess(Unknown()), agents=True)
    dispatcher = Dispatcher(REGISTRY, container, to_thread.run_sync, strict=True)
    assistant = Caller("assistant", conversation="c-1")
    REGISTRY.get(name)  # an operation (the window's), so "unknown" below is the caller's refusal

    async def call() -> None:
        await dispatcher.call(name, None, arguments(name), assistant)

    with pytest.raises(DomainError) as e:
        anyio.run(call)
    assert e.value.code == "OPERATION_UNKNOWN"
    assert container.agents is True
    if name == "agents.get":  # the same call as the window is served (its keys' fake answers only the agent half)
        answered = anyio.run(lambda: dispatcher.call(name, None, arguments(name), WINDOW))
        assert answered.envelope.data.allowed is True


def test_the_window_turns_the_switch_through_its_operation() -> None:
    container = FakeContainer(FixedAccess(Unknown()), agents=True)
    r = client(create_app(lambda: container)).request("POST", "/api/ops/agents.allow", json=arguments("agents.allow"))
    assert r.status_code == 200
    assert body(r)["data"]["allowed"] is False
    assert container.agents is False
