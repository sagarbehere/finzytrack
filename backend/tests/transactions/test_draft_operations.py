"""The Transactions drafts operations (`app.transactions.draft_operations`; A-transactions B.2.2 "Staged and kept
drafts", J-D2, R2-T13, R2-T22; shared-layer §2.8; TS8, S1012), over the HTTP edge and MCP, with a real draft store in
the test's app folder.

Spec: a stage call without a draft id creates the caller's draft; each call is applied whole, its steps named
`<request_id>.<n>`; a repeated `request_id` answers the first answer and changes nothing, another request under it is
`REQUEST_ID_REUSED`; an older `expected_revision` is `DRAFT_STALE` with the revision now; a remove names only steps this
draft added; another caller's id is `DRAFT_UNKNOWN` on every call, its existence never told; one draft per caller
(`DRAFTS_FULL`, nothing evicted); a damaged draft is `DRAFT_UNREADABLE` to the window, which may discard it, and unknown
to an agent; a draft of a newer format is `DRAFT_NEWER`, never damaged; get pages the steps; a "Read only" key may read
and never stage.
"""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

import pytest
from anyio import to_thread

from app.domain.errors import DomainError
from app.main import REGISTRY
from app.ops.dispatcher import Dispatcher
from app.ops.op import Caller
from app.platform.sessions import ANSWERS, EDITS, SESSION
from tests.api.support import AGENT_KEY_ID, body
from tests.mcp.test_tools import tools
from tests.transactions.draft_support import DraftRig, step, uid
from tests.transactions.support import K

pytestmark = [
    pytest.mark.op("transactions.drafts.stage"),
    pytest.mark.op("transactions.drafts.get"),
    pytest.mark.op("transactions.drafts.discard"),
    pytest.mark.inv("INV-22"),
    pytest.mark.inv("INV-10"),
]

STAGE, GET, DISCARD = "transactions_drafts_stage", "transactions_drafts_get", "transactions_drafts_discard"


@pytest.fixture
def rig(tmp_path: Path) -> DraftRig:
    return DraftRig(tmp_path)


def code(r: Any) -> tuple[int, str]:
    return r.status_code, body(r)["error"]["code"]


def dispatch(rig: DraftRig, name: str, payload: dict[str, Any], caller: Caller) -> Any:
    """One call through the strict dispatcher as `caller` (a conversation the MCP test agent cannot name)."""
    dispatcher = Dispatcher(REGISTRY, rig.container, to_thread.run_sync, strict=True)

    async def go() -> Any:
        try:
            return (await dispatcher.call(name, K, payload, caller)).envelope.data.model_dump(mode="json")
        except DomainError as e:
            return e.code

    return asyncio.run(go())


def test_a_first_stage_creates_the_draft_and_names_its_steps(rig: DraftRig) -> None:
    rid = uid()
    data = rig.staged(request_id=rid, append=[step("a"), step("b")])
    assert data == {"draft_id": data["draft_id"], "revision": 1, "added": [f"{rid}.0", f"{rid}.1"]}
    assert (rig.sessions_dir / data["draft_id"] / EDITS).exists()
    got = rig.draft()
    assert got["draft"]["draft_id"] == data["draft_id"]
    assert got["draft"]["revision"] == 1
    assert [(s["id"], s["label"]) for s in got["draft"]["steps"]["items"]] == [(f"{rid}.0", "a"), (f"{rid}.1", "b")]
    assert got["damaged"] == []
    assert rig.draft(draft_id=data["draft_id"]) == got


def test_a_draft_id_is_128_random_bits_never_the_request_id(rig: DraftRig) -> None:
    rid = uid()
    draft_id = rig.staged(request_id=rid, append=[step()])["draft_id"]
    assert draft_id != rid
    assert len(draft_id.replace("-", "")) == 32


def test_no_draft_reads_as_none(rig: DraftRig) -> None:
    assert rig.draft() == {"draft": None, "damaged": []}


def test_steps_are_appended_and_removed_by_their_ids(rig: DraftRig) -> None:
    rid = uid()
    draft_id = rig.staged(request_id=rid, append=[step("a"), step("b")])["draft_id"]
    rid2 = uid()
    out = rig.staged(request_id=rid2, draft_id=draft_id, expected_revision=1, remove=[f"{rid}.0"], append=[step("c")])
    assert out == {"draft_id": draft_id, "revision": 2, "added": [f"{rid2}.0"]}
    labels = [s["label"] for s in rig.draft()["draft"]["steps"]["items"]]
    assert labels == ["b", "c"]
    again = rig.staged(draft_id=draft_id, remove=[f"{rid}.0"])  # already gone: nothing more to remove
    assert again["revision"] == 3
    assert [s["label"] for s in rig.draft()["draft"]["steps"]["items"]] == ["b", "c"]


def test_a_step_keeps_every_part_as_given(rig: DraftRig) -> None:
    sent: dict[str, Any] = {
        "label": "Fix cost",
        "scope": {
            "kind": "all",
            "filters": {"payee_contains": "Broker"},
            "excluded": [],
            "at_step": {"ledger_version": "v1", "count": 3},
        },
        "action": {
            "kind": "posting",
            "source_index": 0,
            "set": {"cost": {"form": "{}", "per": "5.00", "currency": "USD"}},
            "clear": ["price"],
        },
        "reached_off_screen": True,
    }
    rig.staged(append=[sent])
    (got,) = rig.draft()["draft"]["steps"]["items"]
    # what get answers can be sent again as the same step
    resent = {k: v for k, v in got.items() if k != "id"}
    rig.staged(draft_id=rig.draft()["draft"]["draft_id"], append=[resent])
    first, second = rig.draft()["draft"]["steps"]["items"]
    assert {k: v for k, v in first.items() if k != "id"} == {k: v for k, v in second.items() if k != "id"}
    assert second["action"]["clear"] == ["price"]
    assert second["action"]["set"]["cost"]["per"] == "5.00"


@pytest.mark.error_code("VALIDATION_FAILED")
@pytest.mark.parametrize(
    "payload",
    [
        {},  # nothing to stage
        {"append": []},
        {"expected_revision": 1, "append": [step()]},  # a revision of what? no draft named
        {"append": [{"label": "x", "action": {"kind": "delete"}}]},  # a delete names its rows
        {"remove": ["11111111-1111-4111-8111-111111111111.0", "11111111-1111-4111-8111-111111111111.0"]},
        {"remove": ["s1"]},
    ],
)
def test_a_stage_of_another_shape_is_refused_and_nothing_is_made(rig: DraftRig, payload: dict[str, Any]) -> None:
    assert code(rig.stage(**payload)) == (422, "VALIDATION_FAILED")
    assert rig.files() == {}


@pytest.mark.error_code("VALIDATION_FAILED")
def test_a_remove_names_only_steps_this_draft_added(rig: DraftRig) -> None:
    """Must not pass: a remove of an id the draft never gave (another draft's, a place past the call's steps, a request
    never made) answered as done, leaving the step the caller meant to remove (a later save would write it)."""
    rid = uid()
    mine = rig.staged(request_id=rid, append=[step("a")])["draft_id"]
    agent = rig.agent()
    theirs_rid = uid()
    rig.agent_ok(agent, STAGE, request_id=theirs_rid, append=[step("x")])
    before = rig.files()
    for bad in (f"{rid}.1", f"{uid()}.0", f"{theirs_rid}.0"):
        r = rig.stage(draft_id=mine, remove=[f"{rid}.0", bad])
        assert code(r) == (422, "VALIDATION_FAILED")
        assert [i["path"] for i in body(r)["error"]["issues"]] == ["/remove/1"]
    assert rig.files() == before


def test_a_repeated_request_id_answers_the_first_answer_and_changes_nothing(rig: DraftRig) -> None:
    rid = uid()
    payload = {"request_id": rid, "append": [step("a")]}
    first = rig.staged(**payload)
    before = rig.files()
    assert rig.staged(**payload) == first  # a create's repeat: the same draft, never a second one or DRAFTS_FULL
    assert rig.files() == before
    rid2 = uid()
    payload2 = {"request_id": rid2, "draft_id": first["draft_id"], "append": [step("b")]}
    second = rig.staged(**payload2)
    before = rig.files()
    assert rig.staged(**payload2) == second
    assert rig.files() == before
    assert [s["label"] for s in rig.draft()["draft"]["steps"]["items"]] == ["a", "b"]


@pytest.mark.error_code("REQUEST_ID_REUSED")
def test_a_request_id_reused_for_another_request_is_refused(rig: DraftRig) -> None:
    rid = uid()
    draft_id = rig.staged(request_id=rid, append=[step("a")])["draft_id"]
    before = rig.files()
    assert code(rig.stage(request_id=rid, append=[step("other")])) == (422, "REQUEST_ID_REUSED")
    rid2 = uid()
    rig.staged(request_id=rid2, draft_id=draft_id, append=[step("b")])
    before = rig.files()
    assert code(rig.stage(request_id=rid2, draft_id=draft_id, append=[step("c")])) == (422, "REQUEST_ID_REUSED")
    assert rig.files() == before


def test_a_repeat_after_a_crash_between_the_line_and_the_snapshot_is_answered_from_the_line(rig: DraftRig) -> None:
    """The store's commit point is the line (S0307 F2/RT-4): a crash before the answer file and the snapshot keeps the
    call applied, once."""
    draft_id = rig.staged(append=[step("a")])["draft_id"]
    folder = rig.sessions_dir / draft_id
    snapshot = (folder / SESSION).read_bytes()
    rid = uid()
    payload = {"request_id": rid, "draft_id": draft_id, "append": [step("b")]}
    first = rig.staged(**payload)
    (folder / SESSION).write_bytes(snapshot)
    (folder / ANSWERS / f"{rid}.json").unlink()
    assert rig.staged(**payload) == first
    assert [s["label"] for s in rig.draft()["draft"]["steps"]["items"]] == ["a", "b"]
    assert rig.draft()["draft"]["revision"] == 2


def test_a_torn_last_line_was_never_applied_and_the_next_call_cuts_it(rig: DraftRig) -> None:
    draft_id = rig.staged(append=[step("a")])["draft_id"]
    edits = rig.sessions_dir / draft_id / EDITS
    whole = edits.read_bytes()
    edits.write_bytes(whole + b'{"r":2,"q":"x","t":[["steps",{"f":1,"add":[')
    assert [s["label"] for s in rig.draft()["draft"]["steps"]["items"]] == ["a"]
    assert rig.staged(draft_id=draft_id, expected_revision=1, append=[step("b")])["revision"] == 2
    assert edits.read_bytes().startswith(whole)
    assert [s["label"] for s in rig.draft()["draft"]["steps"]["items"]] == ["a", "b"]


@pytest.mark.error_code("DRAFT_STALE")
def test_a_stale_expected_revision_is_refused_with_the_revision_now(rig: DraftRig) -> None:
    draft_id = rig.staged(append=[step("a")])["draft_id"]
    rig.staged(draft_id=draft_id, append=[step("b")])
    before = rig.files()
    r = rig.stage(draft_id=draft_id, expected_revision=1, append=[step("c")])
    assert code(r) == (409, "DRAFT_STALE")
    assert body(r)["error"]["details"] == {"revision": 2}
    assert rig.files() == before


@pytest.mark.error_code("DRAFT_UNKNOWN")
def test_another_callers_draft_is_unknown_to_every_call_and_unchanged(rig: DraftRig) -> None:
    """Shared-layer §2.8: another caller's id answers as unknown, as one never made (never "forbidden")."""
    mine = rig.staged(append=[step("a")])["draft_id"]
    agent = rig.agent()
    theirs = rig.agent_ok(agent, STAGE, request_id=uid(), append=[step("x")])["draft_id"]
    before = rig.files()
    for draft_id in (mine, uid()):
        assert (
            rig.agent_error(agent, STAGE, request_id=uid(), draft_id=draft_id, append=[step()])["code"]
            == "DRAFT_UNKNOWN"
        )
        assert rig.agent_error(agent, GET, draft_id=draft_id)["code"] == "DRAFT_UNKNOWN"
        assert rig.agent_error(agent, DISCARD, request_id=uid(), draft_id=draft_id)["code"] == "DRAFT_UNKNOWN"
    for draft_id in (theirs, uid()):
        assert code(rig.stage(draft_id=draft_id, append=[step()])) == (404, "DRAFT_UNKNOWN")
        # a remove the draft could check would tell the window the draft is there: still unknown
        assert code(rig.stage(draft_id=draft_id, remove=[f"{uid()}.0"])) == (404, "DRAFT_UNKNOWN")
        assert code(rig.request("transactions.drafts.get", draft_id=draft_id)) == (404, "DRAFT_UNKNOWN")
        r = rig.post("transactions.drafts.discard", {"request_id": uid(), "draft_id": draft_id})
        assert code(r) == (404, "DRAFT_UNKNOWN")
    assert rig.files() == before
    # each reads only its own without an id
    assert rig.draft()["draft"]["draft_id"] == mine
    assert rig.agent_ok(agent, GET)["draft"]["draft_id"] == theirs


def test_the_same_apps_other_conversation_and_another_app_are_other_callers(rig: DraftRig) -> None:
    one = Caller("agent", "Tests", "conv-1", AGENT_KEY_ID)
    other_thread = Caller("agent", "Tests", "conv-2", AGENT_KEY_ID)
    renamed = Caller("agent", "Renamed app", "conv-1", AGENT_KEY_ID)
    out = dispatch(rig, "transactions.drafts.stage", {"request_id": uid(), "append": [step()]}, one)
    draft_id = out["draft_id"]
    payload = {"request_id": uid(), "draft_id": draft_id, "append": [step()]}
    assert dispatch(rig, "transactions.drafts.stage", payload, other_thread) == "DRAFT_UNKNOWN"
    assert dispatch(rig, "transactions.drafts.get", {"draft_id": draft_id}, other_thread) == "DRAFT_UNKNOWN"
    assert dispatch(rig, "transactions.drafts.get", {}, other_thread)["draft"] is None
    # S1006: the key, never the name
    assert dispatch(rig, "transactions.drafts.stage", payload, renamed)["revision"] == 2


@pytest.mark.error_code("DRAFTS_FULL")
def test_one_draft_per_caller_and_a_second_is_refused_without_evicting(rig: DraftRig) -> None:
    mine = rig.staged(append=[step()])["draft_id"]
    before = rig.files()
    r = rig.stage(append=[step()])
    assert code(r) == (409, "DRAFTS_FULL")
    assert body(r)["error"]["details"] == {"bound": 1}
    assert rig.files() == before
    agent = rig.agent()
    rig.agent_ok(agent, STAGE, request_id=uid(), append=[step()])  # the window's draft does not count for the agent
    err = rig.agent_error(agent, STAGE, request_id=uid(), append=[step()])
    assert (err["code"], err["details"]) == ("DRAFTS_FULL", {"bound": 1})
    assert rig.draft()["draft"]["draft_id"] == mine


def test_discard_ends_the_draft_and_its_repeat_answers_alike(rig: DraftRig) -> None:
    draft_id = rig.staged(append=[step()])["draft_id"]
    rid = uid()
    assert rig.ok("transactions.drafts.discard", {"request_id": rid, "draft_id": draft_id}) == {}
    assert not (rig.sessions_dir / draft_id).exists()
    assert rig.ok("transactions.drafts.discard", {"request_id": rid, "draft_id": draft_id}) == {}
    r = rig.post("transactions.drafts.discard", {"request_id": uid(), "draft_id": draft_id})
    assert code(r) == (404, "DRAFT_UNKNOWN")
    assert rig.draft()["draft"] is None
    assert rig.staged(append=[step()])["revision"] == 1  # a new draft may be made


@pytest.mark.error_code("DRAFT_UNREADABLE")
def test_a_damaged_draft_is_unreadable_to_the_window_unknown_to_an_agent_and_the_window_discards_it(
    rig: DraftRig,
) -> None:
    agent = rig.agent()
    theirs = rig.agent_ok(agent, STAGE, request_id=uid(), append=[step()])["draft_id"]
    mine = rig.staged(append=[step()])["draft_id"]
    for draft_id in (mine, theirs):
        (rig.sessions_dir / draft_id / SESSION).write_bytes(b"{")
    r = rig.request("transactions.drafts.get", draft_id=mine)
    assert code(r) == (503, "DRAFT_UNREADABLE")
    assert body(r)["error"]["details"] == {"draft_id": mine}
    got = rig.draft()
    assert (got["draft"], sorted(got["damaged"])) == (None, sorted([mine, theirs]))
    assert rig.agent_error(agent, GET, draft_id=theirs)["code"] == "DRAFT_UNKNOWN"
    assert rig.agent_ok(agent, GET) == {"draft": None, "damaged": []}
    assert code(rig.stage(draft_id=mine, append=[step()])) == (503, "DRAFT_UNREADABLE")
    for draft_id in (mine, theirs):  # INV-22's way out: the window removes a draft it cannot read
        assert rig.ok("transactions.drafts.discard", {"request_id": uid(), "draft_id": draft_id}) == {}
        assert not (rig.sessions_dir / draft_id).exists()


@pytest.mark.error_code("DRAFT_UNREADABLE")
def test_a_draft_whose_steps_do_not_read_is_unreadable_and_the_window_discards_it(rig: DraftRig) -> None:
    mine = rig.staged(append=[step()])["draft_id"]
    edits = rig.sessions_dir / mine / EDITS
    line = json.loads(edits.read_bytes())
    line["t"][0][1]["add"][0]["action"] = {"kind": "delete", "extra": 1}
    edits.write_bytes(json.dumps(line, separators=(",", ":")).encode() + b"\n")
    r = rig.request("transactions.drafts.get")
    assert code(r) == (503, "DRAFT_UNREADABLE")
    assert body(r)["error"]["details"] == {"draft_id": mine}
    assert rig.ok("transactions.drafts.discard", {"request_id": uid(), "draft_id": mine}) == {}


@pytest.mark.error_code("DRAFT_NEWER")
def test_a_draft_of_a_newer_format_is_newer_never_damaged(rig: DraftRig) -> None:
    """Shared-layer §2.8: a newer build's draft is refused as newer; the window never lists it as damaged, so it is
    never offered for removal as damaged. Must not pass: DRAFT_UNREADABLE, or the id in `damaged`."""
    mine = rig.staged(append=[step()])["draft_id"]
    edits = rig.sessions_dir / mine / EDITS
    line = json.loads(edits.read_bytes())
    line["t"][0][1]["f"] = 2
    line["t"][0][1]["add"][0]["action"] = {"kind": "attach", "source": "a later kind"}
    edits.write_bytes(json.dumps(line, separators=(",", ":")).encode() + b"\n")
    for r in (rig.request("transactions.drafts.get"), rig.request("transactions.drafts.get", draft_id=mine)):
        assert code(r) == (503, "DRAFT_NEWER")
        assert body(r)["error"]["details"] == {"draft_id": mine}
    assert (rig.sessions_dir / mine).exists()


def test_get_pages_the_steps_and_a_stage_between_pages_is_cursor_stale(rig: DraftRig) -> None:
    rid = uid()
    draft_id = rig.staged(request_id=rid, append=[step(str(i)) for i in range(5)])["draft_id"]
    first = rig.draft(limit=2)["draft"]["steps"]
    assert ([s["label"] for s in first["items"]], first["total"], first["prev_cursor"]) == (["0", "1"], 5, None)
    second = rig.draft(limit=2, cursor=first["next_cursor"])["draft"]["steps"]
    assert [s["label"] for s in second["items"]] == ["2", "3"]
    third = rig.draft(limit=2, cursor=second["next_cursor"])["draft"]["steps"]
    assert ([s["label"] for s in third["items"]], third["next_cursor"]) == (["4"], None)
    rig.staged(draft_id=draft_id, append=[step("5")])
    r = rig.request("transactions.drafts.get", limit=2, cursor=first["next_cursor"])
    assert code(r) == (409, "CURSOR_STALE")
    restart = body(r)["error"]["details"]["restart_cursor"]
    assert [s["label"] for s in rig.draft(limit=2, cursor=restart)["draft"]["steps"]["items"]] == ["2", "3"]
    r = rig.request("transactions.drafts.get", limit=2, cursor="not-a-cursor")
    assert code(r) == (422, "CURSOR_MISMATCH")


def test_a_draft_lives_on_disk_and_a_new_open_reads_it(rig: DraftRig) -> None:
    """INV-10: nothing resident; a restart (a new container over the same app folder) reads the draft."""
    from app.workspaces.containers import WorkspaceContainer

    draft_id = rig.staged(append=[step("a")])["draft_id"]
    old = rig.container.containers[K]
    rig.container.containers[K] = WorkspaceContainer(old.key, old.mirror_dir, old.floors, old.ledger, old.checks)
    got = rig.draft()["draft"]
    assert (got["draft_id"], [s["label"] for s in got["steps"]["items"]]) == (draft_id, ["a"])


@pytest.mark.error_code("AGENT_READ_ONLY")
def test_a_read_only_key_reads_but_never_stages(rig: DraftRig) -> None:
    """S1008: a stage is not a query, so a "Read only" key is refused it."""
    agent = rig.agent()
    draft_id = rig.agent_ok(agent, STAGE, request_id=uid(), append=[step()])["draft_id"]
    rig.container.keys.level = "read"
    before = rig.files()
    assert (
        rig.agent_error(agent, STAGE, request_id=uid(), draft_id=draft_id, append=[step()])["code"] == "AGENT_READ_ONLY"
    )
    assert rig.agent_error(agent, DISCARD, request_id=uid(), draft_id=draft_id)["code"] == "AGENT_READ_ONLY"
    assert rig.agent_ok(agent, GET)["draft"]["draft_id"] == draft_id
    assert rig.files() == before


def test_the_three_tools_are_offered_to_agents(rig: DraftRig) -> None:
    names = tools(rig.agent())
    assert {STAGE, GET, DISCARD} <= set(names)


def test_no_log_line_carries_a_steps_text_or_a_path(rig: DraftRig, caplog: pytest.LogCaptureFixture) -> None:
    """INV-23: a step's text is the user's; the draft's folder is a path."""
    caplog.set_level(logging.DEBUG)
    marker = "Narration-7f3a-not-for-logs"
    draft_id = rig.staged(append=[step(marker, kind="set", field="narration", value=marker)])["draft_id"]
    rig.draft()
    (rig.sessions_dir / draft_id / SESSION).write_bytes(b"{")
    rig.request("transactions.drafts.get", draft_id=draft_id)
    text = caplog.text
    assert marker not in text
    assert str(rig.sessions_dir) not in text


def test_the_window_without_a_draft_is_never_answered_an_agents(rig: DraftRig) -> None:
    """Must not pass: the window's read without an id answering the AI's draft it lists (the store's listing shows the
    window an AI's sessions; a draft is its owner's only)."""
    agent = rig.agent()
    rig.agent_ok(agent, STAGE, request_id=uid(), append=[step("theirs")])
    assert rig.draft() == {"draft": None, "damaged": []}


@pytest.mark.error_code("DRAFT_UNREADABLE")
def test_an_agents_own_draft_whose_steps_do_not_read_is_unreadable_to_it_and_it_may_discard_it(rig: DraftRig) -> None:
    """Its owner is known (the folder reads), so the agent is told, with the id it discards it by."""
    agent = rig.agent()
    theirs = rig.agent_ok(agent, STAGE, request_id=uid(), append=[step()])["draft_id"]
    edits = rig.sessions_dir / theirs / EDITS
    line = json.loads(edits.read_bytes())
    line["t"][0][1]["add"][0]["scope"] = "not a scope"
    edits.write_bytes(json.dumps(line, separators=(",", ":")).encode() + b"\n")
    err = rig.agent_error(agent, GET)
    assert (err["code"], err["details"]) == ("DRAFT_UNREADABLE", {"draft_id": theirs})
    assert rig.agent_ok(agent, DISCARD, request_id=uid(), draft_id=theirs) == {}
