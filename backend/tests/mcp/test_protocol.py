"""The MCP server's protocol: JSON-RPC over `POST /mcp` (S0232; `design/specs/shared-layer.md` §4.1, §4.4).

Spec: §4.1 ("`app.api.mcp_route` mounts `POST /mcp` and hands the JSON body to `app.mcp`… Its responses are plain JSON,
never SSE"; "it speaks tools only, statelessly"), §4.4 (used: `initialize` with `instructions`, `tools/list`,
`tools/call`; "JSON-RPC errors are for protocol faults only"; not used: resources, prompts, sampling, elicitation,
roots, notifications, progress). JSON-RPC 2.0: a request has `jsonrpc: "2.0"`, a method and an id (MCP: a string or an
integer, never null); a message without an id is a notification and gets no answer (an empty signed answer since
S0248 round 1; MCP's HTTP transport said 202 and no
body); a parse error is -32700, an invalid request -32600, an unknown method -32601, invalid params -32602. Batches
were removed from MCP in its 2025-06-18 revision. The handshake revisions are the ones `mcp-types` 2.3.0 negotiates
through `initialize`; the stateless 2026-07-28 revision (`server/discover`) is not served, so a client falls back to
`initialize` (stated limit). Each refusal sits beside the message that must pass (EP-29).
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from mcp_types.version import HANDSHAKE_PROTOCOL_VERSIONS, LATEST_HANDSHAKE_VERSION

from app.workspaces.access import Unknown
from tests.api.support import VERSION, FakeContainer, FixedAccess, create_app
from tests.mcp.support import Agent


def agent(*, agents: bool = True) -> Agent:
    container = FakeContainer(FixedAccess(Unknown()), agents=agents)
    return Agent(create_app(lambda: container, routers=()))


def answer_to(body: bytes) -> dict[str, Any]:
    r = agent().post(body)
    assert r.status_code == 200, r.text
    parsed: dict[str, Any] = json.loads(r.content)
    return parsed


@pytest.mark.parametrize("revision", HANDSHAKE_PROTOCOL_VERSIONS)
def test_initialize_answers_the_clients_revision_when_known(revision: str) -> None:
    result = agent().result(
        "initialize",
        {"protocolVersion": revision, "capabilities": {}, "clientInfo": {"name": "c", "version": "1"}},
    )
    assert result["protocolVersion"] == revision
    assert result["capabilities"] == {"tools": {"listChanged": False}}  # tools only (§4.4)
    assert result["serverInfo"]["name"] == "finzytrack"
    assert result["serverInfo"]["version"] == VERSION


@pytest.mark.parametrize("revision", ["1999-01-01", "2026-07-28", "", None])
def test_initialize_answers_the_newest_handshake_revision_for_another(revision: str | None) -> None:
    params: dict[str, Any] = {"capabilities": {}, "clientInfo": {"name": "c", "version": "1"}}
    if revision is not None:
        params["protocolVersion"] = revision
    result = agent().result("initialize", params)
    assert result["protocolVersion"] == LATEST_HANDSHAKE_VERSION


def test_the_instructions_name_the_first_call_untrusted_text_and_the_two_step_write() -> None:
    instructions: str = agent().result("initialize", {"protocolVersion": LATEST_HANDSHAKE_VERSION})["instructions"]
    for needed in ("workspaces_current", '{"untrusted":', "changes_apply", "query_schema", "query_sql", "workspace"):
        assert needed in instructions
    assert len(instructions.splitlines()) <= 25  # about 20 lines (§4.4)


def test_s0317_the_instructions_say_to_apply_what_the_user_asked_and_report_it_and_when_to_ask_first() -> None:
    """S-U2 U2-11 (ADR-0076, owner 2026-12-12: "For AI changes, let's go with B."; shared-layer §4.4): the lines that
    said agents may not apply are gone; in their place, apply your own plan when the user asked for the change, then
    tell the summary, the net effect and the change's link (Activity: review and Undo); ask the user first only when
    the proposal has `ack_required`, and accept its errors with `acknowledged_error_keys`; on `queued` or `pending`,
    poll `changes_get` and never propose the same change again meanwhile."""
    instructions: str = agent().result("initialize", {"protocolVersion": LATEST_HANDSHAKE_VERSION})["instructions"]
    flat = " ".join(instructions.split())
    assert "AGENT_APPLY_NOT_YET" not in flat
    assert "may not apply" not in flat
    assert "say that it was not saved" not in flat
    for needed in (
        "Before any change",  # S1025 (verifier F-4, the orchestrator's call): every change, not only one asked for
        "your own plan",
        "link",
        "Activity",
        "ack_required",
        "acknowledged_error_keys",
        "queued or pending",
        "changes_get",
        "PLAN_NOT_PROPOSED_BY_CALLER",
    ):
        assert needed in flat, needed


def test_initialize_and_the_tool_list_answer_while_agents_are_off() -> None:
    """The client connects and sees the tools; only a call is refused while access is off (§4.2: a tool error that
    says how to turn access on)."""
    off = agent(agents=False)
    assert off.result("initialize", {"protocolVersion": LATEST_HANDSHAKE_VERSION})["serverInfo"]["name"] == "finzytrack"
    assert off.result("tools/list")["tools"]


def test_ping_answers_an_empty_result() -> None:
    assert agent().result("ping") == {}


@pytest.mark.parametrize("method", ["notifications/initialized", "notifications/cancelled", "anything/else"])
def test_a_notification_gets_no_answer(method: str) -> None:
    r = agent().post(json.dumps({"jsonrpc": "2.0", "method": method}).encode())
    assert r.status_code == 200  # S0248 round 1: every signed call is answered 200, the answer signed; here empty
    assert r.content == b""


@pytest.mark.parametrize(
    ("body", "code"),
    [
        pytest.param(b"{not json", -32700, id="not JSON"),
        pytest.param(
            b'{"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {"x": 1e99999999999999999999999999999}}',
            -32700,
            id="a number no Decimal holds",
        ),
        pytest.param(b"\xff\xfe", -32700, id="not UTF-8"),
        pytest.param(b"", -32700, id="empty"),
        pytest.param(b'[{"jsonrpc": "2.0", "id": 1, "method": "ping"}]', -32600, id="a batch"),
        pytest.param(b'"ping"', -32600, id="a string"),
        pytest.param(b'{"id": 1, "method": "ping"}', -32600, id="no jsonrpc"),
        pytest.param(b'{"jsonrpc": "1.0", "id": 1, "method": "ping"}', -32600, id="another jsonrpc"),
        pytest.param(b'{"jsonrpc": "2.0", "id": 1}', -32600, id="no method"),
        pytest.param(b'{"jsonrpc": "2.0", "id": 1, "method": 7}', -32600, id="a method that is no text"),
        pytest.param(b'{"jsonrpc": "2.0", "id": null, "method": "ping"}', -32600, id="a null id"),
        pytest.param(b'{"jsonrpc": "2.0", "id": true, "method": "ping"}', -32600, id="a boolean id"),
        pytest.param(b'{"jsonrpc": "2.0", "id": 1.5, "method": "ping"}', -32600, id="a fractional id"),
        pytest.param(b'{"jsonrpc": "2.0", "id": {}, "method": "ping"}', -32600, id="an object id"),
    ],
)
def test_a_message_that_is_not_one_request_is_a_protocol_error_without_an_id(body: bytes, code: int) -> None:
    answer = answer_to(body)
    assert answer["jsonrpc"] == "2.0"
    assert answer["id"] is None
    assert answer["error"]["code"] == code
    assert "result" not in answer


@pytest.mark.parametrize("an_id", [0, 7, -3, "abc", ""])
def test_the_requests_id_comes_back_as_sent(an_id: int | str) -> None:
    answer = answer_to(json.dumps({"jsonrpc": "2.0", "id": an_id, "method": "ping"}).encode())
    assert answer == {"jsonrpc": "2.0", "id": an_id, "result": {}}


@pytest.mark.parametrize(
    "method", ["server/discover", "resources/list", "prompts/list", "sampling/createMessage", "logging/setLevel", "x"]
)
def test_a_method_the_server_does_not_speak_is_method_not_found(method: str) -> None:
    answer = agent().rpc(method)
    assert answer["error"]["code"] == -32601
    assert "result" not in answer


@pytest.mark.parametrize(
    "params",
    [
        pytest.param([], id="a list"),
        pytest.param({}, id="no name"),
        pytest.param({"name": 3}, id="a name that is no text"),
        pytest.param({"name": "query_schema", "arguments": []}, id="arguments that are no object"),
        pytest.param({"name": "query_schema", "arguments": "x"}, id="arguments that are a text"),
    ],
)
def test_a_tool_call_without_a_name_and_an_argument_object_is_invalid_params(params: Any) -> None:
    answer = agent().rpc("tools/call", params)
    assert answer["error"]["code"] == -32602


def test_a_tool_call_with_its_name_and_no_arguments_runs() -> None:
    result = agent().call("query_schema")
    assert result["isError"] is False


# -- S0232 round 1 (RT-F3, V-F4): bodies past what the parser or an answer can hold are protocol faults, unlogged ---


@pytest.mark.parametrize("agents", [True, False])
@pytest.mark.parametrize(
    ("body", "code"),
    [
        pytest.param(b"[" * 200_000 + b"]" * 200_000, -32700, id="nested past Python's depth"),
        pytest.param(b'{"jsonrpc": "2.0", "id": "\\ud800MARK", "method": "ping"}', -32600, id="a lone surrogate id"),
        pytest.param(
            b'{"jsonrpc": "2.0", "id": 1, "method": "tools/call",'
            b' "params": {"name": "x", "arguments": {"a": "MARK\\udfff"}}}',
            -32600,
            id="a lone surrogate argument",
        ),
        pytest.param(b'{"jsonrpc": "2.0", "id": 1, "method": "ping", "\\ud800": 1}', -32600, id="a lone surrogate key"),
    ],
)
def test_RT3_a_body_no_answer_could_carry_is_a_protocol_error_and_nothing_is_logged(
    body: bytes, code: int, agents: bool
) -> None:
    container = FakeContainer(FixedAccess(Unknown()), agents=agents)
    r = Agent(create_app(lambda: container, routers=())).post(body)
    assert r.status_code == 200
    answer = json.loads(r.content)
    assert answer["id"] is None
    assert answer["error"]["code"] == code
    assert container.log.lines == []


def test_a_surrogate_pair_is_text_and_passes() -> None:
    answer = answer_to(b'{"jsonrpc": "2.0", "id": "\\ud83d\\ude00", "method": "ping"}')
    assert answer == {"jsonrpc": "2.0", "id": "\U0001f600", "result": {}}


def test_s1025_the_instructions_say_to_ask_looks_right_and_apply_only_when_the_user_agrees() -> None:
    """S1025 (BL-1068; ADR-0076 amendment of 2026-12-19; owner: "This is what I'm intending to do. Looks right?";
    shared-layer §4.4): item 5 no longer applies at once; it proposes, tells the user what it intends, asks "Looks
    right?" and applies only on agreement, once per plan; acknowledgements only after the user agreed to them in that
    question; the review afterwards (Activity, Undo, an undo final) stays. Still within the 25-line cap."""
    instructions: str = agent().result("initialize", {"protocolVersion": LATEST_HANDSHAKE_VERSION})["instructions"]
    flat = " ".join(instructions.split())
    assert "apply it at once" not in flat
    for needed in (
        "Before any change: propose it, tell the user in one short message what you intend (its summary, "
        'net effect and warnings), ask "Looks right?" and apply only when they agree: once per plan, never per '
        "transaction.",
        "Then give its summary, net effect and link: they review it in Finzytrack's Activity and can undo it there, "
        "except an undo, which is final.",
        "in acknowledged_error_keys only if they agreed to them in that question.",
    ):
        assert needed in flat, needed
    assert len(instructions.splitlines()) <= 25
    assert max(len(line) for line in instructions.splitlines()) <= 120


def test_the_instructions_never_promise_undo_for_an_undo_the_agent_applied() -> None:
    """S0317 verifier F1 (adopted): ADR-0076's note of 2026-12-13 and shared-layer §3.3: an AI's undo is final, so the
    line that tells the agent to say the user "can undo it there" must except an undo (the outcome relayed is exact,
    INV-22)."""
    instructions: str = agent().result("initialize", {"protocolVersion": LATEST_HANDSHAKE_VERSION})["instructions"]
    flat = " ".join(instructions.split())
    promises_undo = "can undo it there" in flat
    qualifies_undo = any(w in flat for w in ("an undo cannot be undone", "undo is final", "except an undo"))
    assert not promises_undo or qualifies_undo, "item 5 promises Undo for every applied plan, an undo included"


def test_the_instructions_say_what_unknown_and_a_queued_change_not_found_mean() -> None:
    """S0317 data-safety red team RT-2: the two other ends of an agent's poll. `unknown` may or may not be saved (no
    second apply; the user checks Activity); a change told `queued` that is later not found (after a restart) was not
    saved."""
    instructions: str = agent().result("initialize", {"protocolVersion": LATEST_HANDSHAKE_VERSION})["instructions"]
    flat = " ".join(instructions.split())
    assert "If it settles unknown, it may or may not be saved" in flat
    assert "do not apply it again" in flat
    assert "told was queued that is later not found was not saved" in flat


def test_the_instructions_say_a_stage_tool_takes_a_new_request_id_per_call_and_the_same_one_to_retry() -> None:
    """Shared-layer §4.4 (joint review B-J30) and §2.8 (B-J13, built on `lane/import` in S0307, merged with S0317): a
    stage tool changes only the caller's own working state and is keyed by its `request_id`, so a retry with the same
    id answers the first result and a new call needs a new id (`REQUEST_ID_REUSED` otherwise)."""
    instructions: str = agent().result("initialize", {"protocolVersion": LATEST_HANDSHAKE_VERSION})["instructions"]
    flat = " ".join(instructions.split())
    assert "A stage tool changes only working state that is yours" in flat
    assert "send a new request_id with each call, the same one to retry" in flat
    assert "with their agreement, call changes_set_aside_damaged" in flat


def test_s0333_the_instructions_send_a_job_of_several_steps_to_guide_get_and_the_keyless_ones_do_not() -> None:
    """§4.6 item 3: `INSTRUCTIONS` gains "For a job of several steps, call `guide_get` first; it lists the recipes."
    The keyless instructions do not name it (S0333 D8): a keyless app's `guide_get` answers `AGENT_NO_KEY`."""
    from app.mcp.server import INSTRUCTIONS, KEYLESS_INSTRUCTIONS

    flat = " ".join(INSTRUCTIONS.split())
    assert "For a job of several steps, call guide_get first; it lists the recipes." in flat
    assert len(INSTRUCTIONS.splitlines()) <= 25
    assert "guide_get" not in KEYLESS_INSTRUCTIONS
