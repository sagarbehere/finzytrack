"""The agents' freshness check: before an agent's ledger read, the MCP server asks `workspace.version` (S0248,
BL-0392; `design/specs/shared-layer.md` §4.5).

Spec: §4.5 ("Before an agent's ledger-scope read, the MCP adapter runs `check_version` (joined, `CheckJoin`) ... This
catches edits made in an editor. ... Propose re-checks freshness itself"), as built (the brief's mechanism question 2:
before **every** agent ledger-scope query, since §4.5's "when the last check is older than the previous MCP call" lets
an edit through depending on how many calls the previous turn made: `test_section_4_5s_rule_would_miss_an_edit`);
§4.2 (the caller policy runs first: an agent while access is off learns nothing, and starts no check). The operations
here are fakes in a registry of the test's own, so the order of the calls is seen; the real check through a real engine
is `tests/test_main.py::test_S0248_*`. Each call that must not check sits beside one that must (EP-29).
"""

from __future__ import annotations

import threading
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import BaseModel

from app.ops.context import OpContext
from app.ops.op import NoInput, propose, query
from app.ops.registry import Registry
from app.platform.errors import ErrorCode, error
from app.workspaces.access import Open, WorkspaceKey
from tests.api.support import FakeContainer, FixedAccess, create_app
from tests.mcp.support import Agent, data_of, error_of

K = WorkspaceKey("000000000000000b")
VERSION = "1/sha256:" + "1" * 64


class Out(BaseModel, frozen=True):
    n: int


class Seen:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.refuse: ErrorCode | None = None
        self.in_read = threading.Event()
        self.release = threading.Event()
        self.release.set()


def registry(seen: Seen) -> Registry:
    def version(ctx: OpContext, inp: NoInput) -> Out:
        seen.calls.append("workspace.version")
        if seen.refuse is not None:
            raise error(seen.refuse)
        ctx.answered(VERSION)
        return Out(n=0)

    def read(name: str) -> Any:
        def run(ctx: OpContext, inp: NoInput) -> Out:
            seen.calls.append(name)
            seen.in_read.set()
            assert seen.release.wait(30)
            if name != "test.app":
                ctx.answered(VERSION)
            return Out(n=1)

        return run

    return Registry(
        (
            query(
                name="workspace.version",
                version=1,
                scope="ledger",
                summary="s",
                input=NoInput,
                output=Out,
                errors=(ErrorCode.LEDGER_CHANGING, ErrorCode.ENGINE_QUEUE_FULL),
                run=version,
            ),
            query(
                name="test.read", version=1, scope="ledger", summary="s", input=NoInput, output=Out, errors=(),
                run=read("test.read"),
            ),
            query(
                name="test.app", version=1, scope="app", summary="s", input=NoInput, output=Out, errors=(),
                run=read("test.app"),
            ),
            propose(
                name="test.propose", version=1, scope="ledger", summary="s", input=NoInput, output=Out, errors=(),
                run=read("test.propose"),
            ),
        )
    )  # fmt: skip


def agent_of(seen: Seen, *, allowed: bool = True) -> tuple[Agent, FakeContainer]:
    container = FakeContainer(FixedAccess(Open(K)), agents=allowed)
    container.containers[K] = SimpleNamespace(key=K)
    app = create_app(lambda: container, routers=(), ops=registry(seen), fresh_agents=True)
    return Agent(app), container


@pytest.mark.cap("CAP-MCP-SERVER")
def test_an_agents_ledger_read_checks_the_ledger_on_disk_first() -> None:
    seen = Seen()
    agent, _ = agent_of(seen)
    assert data_of(agent.call("test_read", {"workspace": K})) == {"n": 1}
    assert seen.calls == ["workspace.version", "test.read"]


def test_every_read_checks_again_however_many_calls_came_before() -> None:
    seen = Seen()
    agent, _ = agent_of(seen)
    for _ in range(3):
        agent.call("test_read", {"workspace": K})
    assert seen.calls == ["workspace.version", "test.read"] * 3


def test_section_4_5s_rule_would_miss_an_edit() -> None:
    """The evidence for the deviation (the brief): §4.5's rule, "check when the last check is older than the previous
    MCP call", on one turn of three calls and the next turn's first call, with an edit saved between the turns. The
    rule skips that call's check, since a check (the third call's) began after the previous call began."""
    previous_call: float | None = None
    last_check: float | None = None
    checked: list[bool] = []
    for now in (1.0, 2.0, 3.0, 100.0):  # one turn (1-3), the user edits at 50, the next turn (100)
        check = last_check is None or (previous_call is not None and last_check < previous_call)
        if check:
            last_check = now
        previous_call = now
        checked.append(check)
    assert checked == [True, False, True, False]  # the call at 100 reads the ledger as it was before the edit at 50


def test_the_check_runs_through_the_caller_policy_and_an_agent_refused_starts_none() -> None:
    seen = Seen()
    agent, _ = agent_of(seen, allowed=False)
    assert error_of(agent.call("test_read", {"workspace": K}))["code"] == "AGENT_ACCESS_OFF"
    assert seen.calls == []


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        pytest.param("test_app", {}, id="an app read"),
        pytest.param("test_propose", {"workspace": K}, id="a propose (it re-checks itself)"),
        pytest.param("workspace_version", {"workspace": K}, id="the check itself"),
    ],
)
def test_a_call_that_is_not_a_ledger_read_checks_nothing_more(tool: str, arguments: dict[str, Any]) -> None:
    seen = Seen()
    agent, _ = agent_of(seen)
    agent.call(tool, arguments)
    assert seen.calls.count("workspace.version") == (1 if tool == "workspace_version" else 0)


@pytest.mark.parametrize("code", [ErrorCode.LEDGER_CHANGING, ErrorCode.ENGINE_QUEUE_FULL])
def test_a_checks_refusal_is_the_reads_answer_and_nothing_is_read(code: ErrorCode) -> None:
    seen = Seen()
    seen.refuse = code
    agent, _ = agent_of(seen)
    assert error_of(agent.call("test_read", {"workspace": K}))["code"] == code
    assert seen.calls == ["workspace.version"]


def test_a_call_admitted_before_the_switch_went_off_finishes_and_the_next_is_refused() -> None:
    seen = Seen()
    seen.release.clear()
    agent, container = agent_of(seen)
    answers: list[dict[str, Any]] = []
    caller = threading.Thread(target=lambda: answers.append(agent.call("test_read", {"workspace": K})))
    caller.start()
    assert seen.in_read.wait(30)
    container.agents = False  # the window turned the switch off while the read ran
    seen.release.set()
    caller.join(30)
    assert data_of(answers[0]) == {"n": 1}
    assert error_of(agent.call("test_read", {"workspace": K}))["code"] == "AGENT_ACCESS_OFF"
    assert seen.calls == ["workspace.version", "test.read"]
