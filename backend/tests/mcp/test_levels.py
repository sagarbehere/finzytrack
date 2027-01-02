"""What an AI app's key allows at the MCP server: its level (S1008, BL-0518 K2).

Spec: `design/specs/verticals/S-K-ai-app-keys.md` §5 ("Read only": `query` operations; "Read and change": every kind;
"The level rule: `query` needs `read`, every other kind `change`; a registry test pins the table"; "Hidden:
`tools/list` lists only what the key's level allows; instructions have one variant per level within the 25-line
cap"; "Called anyway: a tool error, nothing run", the name and level as details; "Every call is checked against the
level now"), §4.1 step 4 (a keyless call keeps the public catalogue), §3 (a level change holds in memory at once).
Through the app with a real `AgentKeys` over a temporary app folder and the product's registry; each refusal sits
beside the call that must pass (EP-29).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.main import REGISTRY
from app.mcp.server import INSTRUCTIONS, KEYLESS_INSTRUCTIONS, READ_INSTRUCTIONS, McpServer
from app.ops.dispatcher import level_allows
from app.platform.agent_keys import Created
from tests.api.support import create_app
from tests.mcp.keys_gate_support import Rig, rig
from tests.mcp.support import Agent, data_of, error_of

pytestmark = [pytest.mark.cap("CAP-MCP-KEYS"), pytest.mark.inv("INV-22")]

READ_ONLY_MESSAGE = "This AI app may only read your ledger."
READ_ONLY_NEXT = "To let it make changes, open Finzytrack's Settings, AI apps."

QUERIES: frozenset[str] = frozenset(
    {
        "accounts.balances",
        "accounts.get",  # lane/accounts S0325, placed at its merge of next
        "accounts.list",
        "changes.get",
        "changes.list",
        "commodities.list",  # S1055
        "dashboard_themes.list",  # S2513
        "dashboards.catalog",  # S2502
        "dashboards.get",  # S2505
        "dashboards.list",  # S2505
        "dashboards.run",  # S2520
        "dashboards.validate",  # S2500
        "guide.get",
        "import.drafts.list",  # S1500 (lane/import; placed at its merge of next, S1504)
        "import.drafts.totals",  # S1517
        "import.rules.get",  # S1537
        "import.rules.list",  # S1537
        "import.rules.try",  # S1537
        "import.sessions.get",
        "import.sessions.list",
        "investments.get",  # S3001
        "investments.holdings",  # S3001
        "investments.layouts",  # S3003
        "ledger.errors",
        "metadata.vocabulary",  # lane/accounts S0327
        "query.schema",
        "reconcile.status",  # lane/accounts S0328
        "query.sql",
        "transactions.drafts.get",  # S1012
        "transactions.get",  # S1013
        "transactions.list",
        "transactions.totals",
        "workspace.version",
        "workspaces.current",
    }
)
CHANGES: frozenset[str] = frozenset(
    {
        "changes.apply",
        "changes.propose_undo",
        "changes.set_aside_damaged",
        "import.add_blank",  # S1526
        "import.drafts.update",  # S1516
        "import.parse_file",  # S1500: a stage (S1504)
        "import.sessions.discard",
        "import.stage_rows",  # S1518
        "reconcile.propose_check",  # lane/accounts S2000: a propose needs "Read and change"
        "reconcile.propose_check_delete",  # S2006
        "reconcile.propose_check_edit",  # S2006
        "transactions.add",
        "transactions.drafts.discard",  # S1012: a stage is not a query (S1008)
        "transactions.drafts.stage",
        "transactions.propose_changes",  # S1013
        "transactions.propose_delete",
        "transactions.propose_edit",
    }
)
"""The level table on `next` at S1008 (design §5's table, as built: 14 operations "Read only" allows, 5 more "Read and
change" allows; each added since is marked). An operation added to the agents' catalogue fails this test until
it is placed here."""


def product(r: Rig, key: str | None) -> Agent:
    """An agent of the product's registry (listing and refusals only: no workspace is open in this container)."""
    return Agent(create_app(lambda: r.container, routers=(), ops=REGISTRY), key=key)


def reader(r: Rig) -> str:
    made = r.keys.create("Reader", "read")
    assert isinstance(made, Created), made
    return made.key


def names(listing: dict[str, Any]) -> set[str]:
    return {t["name"] for t in listing["tools"]}


def mcp(names_: frozenset[str]) -> set[str]:
    return {n.replace(".", "_") for n in names_}


# --- the table ---


def test_the_level_table_pins_every_operation_offered_to_ai_apps() -> None:
    """Design §5: `query` needs `read`, every other kind `change`. Must not pass: an operation that writes (or makes a
    plan) allowed to "Read only", or the catalogue growing without its level being decided here."""
    offered = {op.name: op for op in REGISTRY.ops if op.agents}
    assert set(offered) == QUERIES | CHANGES
    for name, op in offered.items():
        assert level_allows("read", op.kind) is (name in QUERIES), name
        assert level_allows("change", op.kind) is True, name


# --- hidden tools ---


def test_a_read_only_key_is_listed_only_the_tools_it_may_call(tmp_path: Path) -> None:
    """Must not pass: a "Read only" app sees a tool that writes or plans a write, or is pointed to one ("use …").
    Stated: an operation's one-line summary may still name another tool (`changes_get`'s names `changes_apply`)."""
    r = rig(tmp_path)
    listing = product(r, reader(r)).result("tools/list")
    assert names(listing) == mcp(QUERIES)
    hidden = mcp(CHANGES)
    for tool in listing["tools"]:
        pointers = tool["description"].split("\n")[1:]  # "Use for: …" and "Not for: … (use <tool>)"
        assert not any(f"use {h}" in line for h in hidden for line in pointers), (tool["name"], tool["description"])


def test_a_read_and_change_key_and_a_keyless_call_are_listed_every_tool(tmp_path: Path) -> None:
    r = rig(tmp_path)
    full = product(r, r.key).result("tools/list")
    assert names(full) == mcp(QUERIES | CHANGES)
    assert product(r, None).result("tools/list") == full  # the public catalogue (S0331, design §4.1 step 4)
    assert any("(use changes_propose_undo)" in t["description"] for t in full["tools"])  # it points to write tools


def test_a_read_only_listing_describes_its_tools_as_the_full_one_does_but_for_hidden_tools(tmp_path: Path) -> None:
    """The read listing's tools are the same tools (schemas, hints) as the full listing's; only a description's
    pointer to a hidden tool is left out."""
    r = rig(tmp_path)
    read = {t["name"]: t for t in product(r, reader(r)).result("tools/list")["tools"]}
    full = {t["name"]: t for t in product(r, r.key).result("tools/list")["tools"]}
    for name, tool in read.items():
        assert {k: v for k, v in tool.items() if k != "description"} == {
            k: v for k, v in full[name].items() if k != "description"
        }
        assert tool["description"].split("\n")[0] == full[name]["description"].split("\n")[0]


def test_a_level_changed_shows_in_the_next_listing(tmp_path: Path) -> None:
    """The listing follows the level in force at each call (an app sees it when it reconnects: design §13 item 5)."""
    r = rig(tmp_path)
    agent = product(r, r.key)
    assert names(agent.result("tools/list")) == mcp(QUERIES | CHANGES)
    r.keys.change(r.key_id, may="read")
    assert names(agent.result("tools/list")) == mcp(QUERIES)


# --- instructions per level ---


def test_each_level_has_its_instructions_within_the_cap(tmp_path: Path) -> None:
    r = rig(tmp_path)
    params = {"protocolVersion": "2025-11-25"}
    assert product(r, reader(r)).result("initialize", params)["instructions"] == READ_INSTRUCTIONS
    assert product(r, r.key).result("initialize", params)["instructions"] == INSTRUCTIONS
    assert product(r, None).result("initialize", params)["instructions"] == KEYLESS_INSTRUCTIONS
    for text in (READ_INSTRUCTIONS, INSTRUCTIONS):
        assert len(text.splitlines()) <= 25
    flat = " ".join(READ_INSTRUCTIONS.split())
    assert (
        "This connection may only read. To let it make changes, the user changes it in Finzytrack: Settings, AI apps."
        in flat
    )
    assert not any(h in READ_INSTRUCTIONS for h in mcp(CHANGES))  # names no tool it may not call
    assert "workspaces_current" in READ_INSTRUCTIONS
    assert "query_sql" in READ_INSTRUCTIONS
    assert '{"untrusted":' in READ_INSTRUCTIONS


def test_the_change_instructions_say_to_relay_the_limit_and_not_retry_before_then() -> None:
    """Design §6: "The instructions say to relay it and not to retry before then"."""
    flat = " ".join(INSTRUCTIONS.split())
    assert "AGENT_CHANGE_LIMIT" in flat
    assert "AGENT_CHANGE_LIMIT" not in READ_INSTRUCTIONS


# --- called anyway ---


@pytest.mark.error_code("AGENT_READ_ONLY")
@pytest.mark.parametrize(
    "tool",
    [
        "transactions_add",
        "changes_apply",
        "changes_propose_undo",
        "changes_set_aside_damaged",
        "import_sessions_discard",
        "transactions_drafts_stage",
        "transactions_drafts_discard",
    ],
)
def test_a_read_only_key_calling_a_hidden_tool_is_refused_and_nothing_runs(tmp_path: Path, tool: str) -> None:
    """Must not pass: a "Read only" app's call of a write tool reaching its run, its input check or the workspace gate
    (the arguments are nonsense: any of those would answer another code)."""
    r = rig(tmp_path)
    refused = error_of(product(r, reader(r)).call(tool, {"workspace": "nope", "x": 1}))
    assert (refused["code"], refused["message"], refused["next_step"]) == (
        "AGENT_READ_ONLY",
        READ_ONLY_MESSAGE,
        READ_ONLY_NEXT,
    )
    assert refused["details"] == {"name": {"untrusted": "Reader"}, "may": "read"}  # the name is text: wrapped
    assert refused["retryable"] is False
    assert refused["data_safe"] is True
    assert r.container.workspaces.asked == []


@pytest.mark.error_code("AGENT_READ_ONLY")
def test_a_level_lowered_after_the_routes_check_stops_a_write_not_yet_dispatched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Must not pass (design §3, §5: "Every call is checked against the level now"): the route admitted a "Read and
    change" key; while the server prepares the call (before the dispatch) the user sets it to "Read only". The call is
    refused with nothing run."""
    r = rig(tmp_path)
    agent = product(r, r.key)
    prepare = McpServer._prepare  # pyright: ignore[reportPrivateUsage]

    def prepared(self: McpServer, *args: Any) -> Any:
        r.keys.change(r.key_id, may="read")
        return prepare(self, *args)

    monkeypatch.setattr(McpServer, "_prepare", prepared)
    refused = error_of(agent.call("transactions_add", {"workspace": "nope", "x": 1}))
    assert refused["code"] == "AGENT_READ_ONLY"
    assert r.container.workspaces.asked == []


def test_a_read_only_keys_query_is_served(tmp_path: Path) -> None:
    """The neighbour of the refusals: a "Read only" key's query runs (the test registry's one query)."""
    r = rig(tmp_path)
    assert data_of(r.agent(reader(r)).call("test_quick")) == {"n": 1}
    assert r.runs.ran == 1


def test_a_read_only_listing_never_points_to_a_hidden_tool() -> None:
    """Must not pass: a query's "Not for: … (use <tool>)" naming a tool its "Read only" reader is not listed (no query
    on `next` points to one yet, so a registry of two test operations: a query whose not-for job a propose owns)."""
    from pydantic import BaseModel

    from app.ops.op import NoInput, Op
    from app.ops.registry import Registry

    class Out(BaseModel, frozen=True):
        n: int

    def run(ctx: Any, inp: NoInput) -> Out:
        return Out(n=1)

    look = Op(
        name="txn.look",
        version=1,
        kind="query",
        scope="app",
        summary="Look.",
        input=NoInput,
        output=Out,
        errors=(),
        run=run,
        use_for=("txn.find",),
        not_for=("txn.add",),
    )
    add = Op(name="txn.put", version=1, kind="propose", scope="app", summary="Put.", input=NoInput, output=Out,
             errors=(), run=run, use_for=("txn.add",))  # fmt: skip
    registry = object.__new__(Registry)
    object.__setattr__(registry, "ops", (look, add))
    server = McpServer(registry)
    full = {t["name"]: t["description"] for t in json.loads(server.listed)["tools"]}
    read = {t["name"]: t["description"] for t in json.loads(server.read_listed)["tools"]}
    assert "(use txn_put)" in full["txn_look"]
    assert set(read) == {"txn_look"}
    assert read["txn_look"].endswith("Not for: record a new transaction.")
