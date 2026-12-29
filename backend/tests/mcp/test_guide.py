"""`guide.get`: the recipes for jobs that take several tools (S0333, BL-0625; `design/specs/shared-layer.md` §4.6 item
3: "`guide.get` (a query, scope none): with no topic, it lists the recipes (key, one line each); with a topic, it
answers the recipe's steps, each naming its tool and what to pass on to the next step, plus the pitfalls the recipe
guards against … The keyless `tools/list` (K1b) includes `guide_get`; it reads nothing of the user's"). Through the
MCP server in process; each refusal beside the call that must pass (EP-29).
"""

from __future__ import annotations

from typing import get_args

import pytest

from app.main import REGISTRY
from app.mcp.guide import RECIPES, GuideInput
from app.workspaces.access import Unknown
from tests.api.support import FakeContainer, FixedAccess, create_app
from tests.mcp.support import Agent, data_of, error_of

pytestmark = pytest.mark.cap("CAP-MCP-SERVER")

FIRST = ("add_transaction", "change_transaction", "undo_change", "check_balance")


def agent(*, agents: bool = True, keyless: bool = False) -> Agent:
    container = FakeContainer(FixedAccess(Unknown()), agents=agents)
    app = create_app(lambda: container, routers=())
    return Agent(app, key=None) if keyless else Agent(app)


@pytest.mark.op("guide.get")
def test_with_no_topic_the_guide_lists_every_recipe_and_its_one_line() -> None:
    data = data_of(agent().call("guide_get", {}))
    assert [r["topic"] for r in data["recipes"]] == list(FIRST)
    assert all(r["job"] and "\n" not in r["job"] for r in data["recipes"])
    assert data["recipe"] is None


@pytest.mark.op("guide.get")
@pytest.mark.parametrize("topic", FIRST)
def test_a_topic_answers_its_steps_each_a_tool_and_what_to_pass_on_and_its_pitfalls(topic: str) -> None:
    data = data_of(agent().call("guide_get", {"topic": topic}))
    recipe = data["recipe"]
    assert recipe["topic"] == topic
    assert len(recipe["steps"]) >= 2
    tools = {op.mcp_name for op in REGISTRY.ops if op.agents}
    for step in recipe["steps"]:
        assert step["tool"] in tools
        assert step["does"]
    assert recipe["pitfalls"]
    assert [r["topic"] for r in data["recipes"]] == list(FIRST)  # the list comes with it


def test_the_first_recipes_carry_the_steps_their_job_needs() -> None:
    steps = {r.topic: [s.tool for s in r.steps] for r in RECIPES}
    assert steps["add_transaction"][:2] == ["workspaces_current", "accounts_list"]
    assert steps["add_transaction"][-3:] == ["transactions_add", "changes_apply", "changes_get"]
    assert steps["undo_change"] == ["workspaces_current", "changes_list", "changes_propose_undo", "changes_apply"]
    assert steps["check_balance"] == [
        "workspaces_current",
        "accounts_list",
        "accounts_balances",
        "transactions_list",
        "reconcile_propose_check",  # S2000: record the check once the user asks
    ]
    assert steps["change_transaction"] == [  # S1013 (BL-0627): the edit tool, then the apply
        "workspaces_current",
        "transactions_list",
        "transactions_propose_edit",
        "changes_apply",
    ]
    change = next(r for r in RECIPES if r.topic == "change_transaction")
    assert any("transactions_add" in p for p in change.pitfalls)  # never a corrected copy


def test_the_topic_type_lists_exactly_the_recipes() -> None:
    """The input's `Literal` is the recipes' keys, so `inputSchema` lists every topic and no other."""
    (topics, _none) = get_args(GuideInput.model_fields["topic"].annotation)
    assert list(get_args(topics)) == [r.topic for r in RECIPES]
    schema = REGISTRY.get("guide.get").input.model_json_schema()
    assert "topic" not in schema.get("required", [])


@pytest.mark.op("guide.get")
@pytest.mark.parametrize("topic", ["import_statement", "", 7])
def test_an_unknown_topic_is_refused_at_the_topic(topic: object) -> None:
    err = error_of(agent().call("guide_get", {"topic": topic}))
    assert err["code"] == "VALIDATION_FAILED"
    assert [i["path"] for i in err["issues"]] == ["/topic"]


@pytest.mark.op("guide.get")
def test_the_guide_takes_no_workspace_and_is_a_read_only_tool() -> None:
    listed = {t["name"]: t for t in agent().result("tools/list")["tools"]}
    tool = listed["guide_get"]
    assert "workspace" not in tool["inputSchema"].get("properties", {})
    assert tool["annotations"]["readOnlyHint"] is True
    assert tool["annotations"]["destructiveHint"] is False


@pytest.mark.op("guide.get")
def test_a_keyless_app_sees_the_guide_listed_but_its_call_answers_no_key() -> None:
    """K1b's rule holds: a keyless app learns no more than a switched-off one; the catalogue is public."""
    keyless = agent(keyless=True)
    assert "guide_get" in {t["name"] for t in keyless.result("tools/list")["tools"]}
    assert error_of(keyless.call("guide_get", {}))["code"] == "AGENT_NO_KEY"


@pytest.mark.op("guide.get")
def test_with_agent_access_off_the_guide_is_refused_as_every_tool() -> None:
    assert error_of(agent(agents=False).call("guide_get", {}))["code"] == "AGENT_ACCESS_OFF"
