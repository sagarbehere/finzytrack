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
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from anyio import to_thread

from app.domain.errors import DomainError
from app.main import REGISTRY
from app.ops.dispatcher import Dispatcher
from app.platform.callers import Caller
from app.platform.sessions import ANSWERS, EDITS, SESSION
from tests.api.support import AGENT_KEY_ID, body
from tests.mcp.tools_support import tools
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
    assert rig.ok("transactions.drafts.discard", {"request_id": rid, "draft_id": draft_id}) == {"last_save": "none"}
    assert not (rig.sessions_dir / draft_id).exists()
    assert rig.ok("transactions.drafts.discard", {"request_id": rid, "draft_id": draft_id}) == {"last_save": "none"}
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
        assert rig.ok("transactions.drafts.discard", {"request_id": uid(), "draft_id": draft_id}) == {
            "last_save": "unknown"
        }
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
    assert rig.ok("transactions.drafts.discard", {"request_id": uid(), "draft_id": mine}) == {"last_save": "none"}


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
    assert rig.agent_ok(agent, DISCARD, request_id=uid(), draft_id=theirs) == {"last_save": "none"}


# -- fix round 1 (verifier r1 and the data-safety red team) -------------------------------------------------------


@pytest.mark.error_code("VALIDATION_FAILED")
@pytest.mark.parametrize(
    ("body_text", "where"),
    [
        ('"label":"\\ud800","scope":{"kind":"targets","targets":[T]},"action":{"kind":"delete"}', "/append/0/label"),
        (
            '"scope":{"kind":"targets","targets":[T]},"action":{"kind":"set","field":"payee","value":"a\\udc00"}',
            "/append/0/action/set/value",
        ),
    ],
)
def test_rt1_a_lone_surrogate_is_refused_at_its_field_and_nothing_is_written(
    rig: DraftRig, body_text: str, where: str
) -> None:
    """RT-1 (High): staged, it made every read of the draft INTERNAL and the window's kept draft unreachable. Must not
    pass: "staged"."""
    target = json.dumps({"id": "t1", "content_hash": "h1", "key_digest": "k1"})
    rid = uid()
    raw = '{"request_id":"' + rid + '","append":[{' + body_text.replace("[T]", f"[{target}]") + "}]}"
    r = rig.client_post_raw("transactions.drafts.stage", raw)
    assert code(r) == (422, "VALIDATION_FAILED")
    assert where in [i["path"] for i in body(r)["error"]["issues"]]
    assert rig.files() == {}


@pytest.mark.error_code("DRAFT_UNREADABLE")
def test_rt1_a_stored_text_utf8_cannot_write_is_the_drafts_damage_and_the_window_discards_it(rig: DraftRig) -> None:
    """Defence in depth: a draft holding such a text (written by an older build, or by hand) is DRAFT_UNREADABLE with
    its id, never INTERNAL, so the discard stays reachable."""
    mine = rig.staged(append=[step("a")])["draft_id"]
    edits = rig.sessions_dir / mine / EDITS
    edits.write_bytes(edits.read_bytes().replace(b'"label":"a"', b'"label":"\\ud800"'))
    for r in (rig.request("transactions.drafts.get"), rig.request("transactions.drafts.get", draft_id=mine)):
        assert code(r) == (503, "DRAFT_UNREADABLE")
        assert body(r)["error"]["details"] == {"draft_id": mine}
    assert rig.ok("transactions.drafts.discard", {"request_id": uid(), "draft_id": mine}) == {"last_save": "none"}


def test_f3_the_windows_kept_draft_is_found_while_an_ais_draft_is_listed_to_it(rig: DraftRig) -> None:
    """F3: the window lists an AI's sessions too; its read without an id answers its own. Must not pass: the AI's (or
    none) picked as the oldest listed."""
    agent = rig.agent()
    rig.agent_ok(agent, STAGE, request_id=uid(), append=[step("theirs")])  # made first: the oldest listed
    mine = rig.staged(append=[step("mine")])["draft_id"]
    got = rig.draft()["draft"]
    assert (got["draft_id"], [s["label"] for s in got["steps"]["items"]]) == (mine, ["mine"])


@pytest.mark.error_code("DRAFT_NEWER")
def test_rt4_a_stage_after_a_newer_last_line_is_refused_as_newer(rig: DraftRig) -> None:
    rid = uid()
    mine = rig.staged(request_id=rid, append=[step("a")])["draft_id"]
    edits = rig.sessions_dir / mine / EDITS
    line = json.loads(edits.read_bytes())
    line["t"][0][1]["f"] = 2
    edits.write_bytes(json.dumps(line, separators=(",", ":")).encode() + b"\n")
    before = rig.files()
    for payload in ({"append": [step("b")]}, {"remove": [f"{rid}.0"]}):
        r = rig.stage(draft_id=mine, **payload)
        assert code(r) == (503, "DRAFT_NEWER")
        assert body(r)["error"]["details"] == {"draft_id": mine}
    assert rig.files() == before


@pytest.mark.error_code("DRAFT_UNREADABLE")
def test_f8_a_stage_after_a_last_line_that_does_not_read_is_refused(rig: DraftRig) -> None:
    mine = rig.staged(append=[step("a")])["draft_id"]
    edits = rig.sessions_dir / mine / EDITS
    line = json.loads(edits.read_bytes())
    line["t"][0][1]["add"][0]["scope"] = "not a scope"
    edits.write_bytes(json.dumps(line, separators=(",", ":")).encode() + b"\n")
    before = rig.files()
    assert code(rig.stage(draft_id=mine, append=[step("b")])) == (503, "DRAFT_UNREADABLE")
    assert rig.files() == before


def test_f8_stated_a_stage_after_an_earlier_line_that_does_not_read_is_applied_and_reads_refuse_the_draft(
    rig: DraftRig,
) -> None:
    """The stated limit (a stage stays O(1)): damage before the last line is found by a read, which refuses the
    draft whole; the window's discard removes it."""
    mine = rig.staged(append=[step("a")])["draft_id"]
    rig.staged(draft_id=mine, append=[step("b")])
    edits = rig.sessions_dir / mine / EDITS
    first, second = edits.read_bytes().splitlines(keepends=True)
    line = json.loads(first)
    line["t"][0][1]["add"][0]["scope"] = "not a scope"
    edits.write_bytes(json.dumps(line, separators=(",", ":")).encode() + b"\n" + second)
    assert rig.staged(draft_id=mine, append=[step("c")])["revision"] == 3
    assert code(rig.request("transactions.drafts.get")) == (503, "DRAFT_UNREADABLE")
    assert rig.ok("transactions.drafts.discard", {"request_id": uid(), "draft_id": mine}) == {"last_save": "none"}


@pytest.mark.error_code("REQUEST_ID_REUSED")
def test_rt6_a_reused_request_id_with_a_bad_remove_is_told_reused(rig: DraftRig) -> None:
    rid = uid()
    mine = rig.staged(append=[step("a")])["draft_id"]
    rig.staged(request_id=rid, draft_id=mine, append=[step("b")])
    r = rig.stage(request_id=rid, draft_id=mine, remove=[f"{uid()}.0"])
    assert code(r) == (422, "REQUEST_ID_REUSED")


@pytest.mark.error_code("VALIDATION_FAILED")
def test_rt7_a_number_of_thousands_of_digits_is_refused_at_its_field(rig: DraftRig) -> None:
    """RT-7: a step's counts and places are bounded (`MAX_INT`). A number past Python's 4,300-digit conversion limit
    fails the edge's JSON decode before any operation reads it, for every operation: BL-1015."""
    raw = (
        '{"request_id":"' + uid() + '","append":[{"scope":{"kind":"targets","targets":[{"id":"t","content_hash":"h",'
        '"key_digest":"k"}]},"action":{"kind":"posting_remove","source_index":' + "9" * 4000 + "}}]}"
    )
    r = rig.client_post_raw("transactions.drafts.stage", raw)
    assert code(r) == (422, "VALIDATION_FAILED")
    assert rig.files() == {}


def test_f11_a_failed_append_leaves_nothing_and_its_retry_applies_once(
    rig: DraftRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The brief's "after an internal error": the line is the commit point, so a failed append leaves no trace of the
    call and the retry with the same request id is applied, once."""
    from app.platform.adapters import session_files

    mine = rig.staged(append=[step("a")])["draft_id"]
    before = rig.files()
    real = session_files.append
    failing = [True]

    def append_once_failing(path: Path, data: bytes) -> None:
        if failing:
            failing.clear()
            raise OSError(5, "I/O error")
        real(path, data)

    monkeypatch.setattr(session_files, "append", append_once_failing)
    rid = uid()
    payload = {"request_id": rid, "draft_id": mine, "append": [step("b")]}
    r = rig.stage(**payload)
    assert code(r) == (500, "INTERNAL")
    assert rig.files() == before
    first = rig.staged(**payload)
    assert first["revision"] == 2
    assert rig.staged(**payload) == first
    assert [s["label"] for s in rig.draft()["draft"]["steps"]["items"]] == ["a", "b"]


def _bounded(limit: int | None) -> Callable[[str], int | None]:
    """A family's byte bound replaced by `limit` (a test's small bound in place of 64 MiB)."""

    def bound(_family: str) -> int | None:
        return limit

    return bound


# -- the byte bound (owner, 2026-12-18: "Fixed 64 MB cap is fine, go ahead.") ---------------------------------------


def test_the_draft_familys_byte_bound_is_64_mib_fixed() -> None:
    from app.platform.staged import MAX_DRAFT_BYTES, bytes_bound
    from app.transactions.drafts import NAME

    assert MAX_DRAFT_BYTES == 64 * 1024 * 1024
    assert bytes_bound(NAME) == MAX_DRAFT_BYTES
    assert bytes_bound("import") == MAX_DRAFT_BYTES  # an import's too, since S1510 fix round 2 (owner, 2026-12-27)


@pytest.mark.error_code("DRAFT_TOO_LARGE")
def test_a_stage_past_the_byte_bound_is_refused_whole_at_the_boundary(
    rig: DraftRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stage whose line would take the log past the bound is refused before anything is written; one that lands
    exactly on it is applied; one that only removes is never refused by size. Must not pass: a line written past the
    bound, or the bound off by one."""
    from app.platform import sessions

    rid = uid()
    mine = rig.staged(request_id=rid, append=[step("a")])["draft_id"]
    edits = rig.sessions_dir / mine / EDITS
    size = edits.stat().st_size
    rid2 = uid()
    payload = {"request_id": rid2, "draft_id": mine, "append": [step("b")]}
    monkeypatch.setattr(sessions, "bytes_bound", _bounded(size))  # nothing more fits
    before = rig.files()
    r = rig.stage(**payload)
    assert code(r) == (409, "DRAFT_TOO_LARGE")
    assert body(r)["error"]["details"] == {"bound": size}
    assert rig.files() == before
    monkeypatch.setattr(sessions, "bytes_bound", _bounded(None))
    out = rig.staged(**payload)  # the same call, unbounded: its line's size
    line = edits.stat().st_size - size
    assert out["revision"] == 2
    # a fresh draft to try the boundary again: exactly at the bound is applied, a byte under is refused
    rig.ok("transactions.drafts.discard", {"request_id": uid(), "draft_id": mine})
    for room, expected in ((line - 1, 409), (line, 200)):
        monkeypatch.setattr(sessions, "bytes_bound", _bounded(None))
        rid3 = uid()
        again = rig.staged(request_id=rid3, append=[step("a")])["draft_id"]
        first = (rig.sessions_dir / again / EDITS).stat().st_size
        monkeypatch.setattr(sessions, "bytes_bound", _bounded(first + room))
        same = {"request_id": uid(), "draft_id": again, "append": [step("b")]}
        assert rig.stage(**same).status_code == expected
        # a remove past the bound is still applied: it only takes away
        assert rig.staged(draft_id=again, remove=[f"{rid3}.0"])["revision"] in (2, 3)
        rig.ok("transactions.drafts.discard", {"request_id": uid(), "draft_id": again})


@pytest.mark.error_code("DRAFT_TOO_LARGE")
def test_a_create_past_the_byte_bound_makes_no_draft(rig: DraftRig, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.platform import sessions

    monkeypatch.setattr(sessions, "bytes_bound", _bounded(10))
    r = rig.stage(append=[step("a")])
    assert code(r) == (409, "DRAFT_TOO_LARGE")
    assert [p for p in rig.sessions_dir.iterdir() if not p.name.startswith(".")] == []
    assert rig.draft() == {"draft": None, "damaged": []}


def test_rt3_a_page_of_a_large_draft_holds_the_page_not_the_draft(rig: DraftRig) -> None:
    """RT-3/F2 (B.2.8: memory O(1) in the sidecar): a one-step page of a draft of several MB costs memory for the page,
    the ids and one line at a time, never the whole draft. Must not pass: the log read or folded whole (several times
    its size)."""
    import tracemalloc

    from app.platform.callers import WINDOW
    from app.platform.sessions import Answered
    from app.platform.sessions import Step as Call
    from app.transactions.drafts import TARGET, line_ops, page_of
    from app.transactions.steps import StepInput

    filler = "x" * 1500
    store = rig.store
    mine = rig.staged(append=[step("first")])["draft_id"]
    for n in range(300):  # many small lines, as the window stages them
        rid = uid()
        ops, _ = line_ops(rid, [StepInput.model_validate(step(f"{filler}{n}.{i}")) for i in range(10)], [])
        call = Call("staged", lambda _v: {}, edits=((TARGET, ops),), body=rid)
        assert isinstance(store.stage(WINDOW, mine, rid, call), Answered)
    size = (rig.sessions_dir / mine / EDITS).stat().st_size
    assert size > 4_000_000
    tracemalloc.start()
    try:
        got = store.read_edits(WINDOW, mine, lambda _v, log: page_of(log, 0, 1))
        _now, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert not isinstance(got, type(None))
    assert peak < size / 8, (peak, size)


@pytest.mark.error_code("DRAFT_TOO_LARGE")
def test_f_r2_2_removes_pass_the_bound_by_one_requests_headroom_only(
    rig: DraftRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verifier r2 F-R2-2 (adopted repro): an undo at the bound works, a loop of removes stops at the headroom. Must not
    pass: the log growing without end."""
    from app.platform import sessions

    rid = uid()
    mine = rig.staged(request_id=rid, append=[step("a"), step("b")])["draft_id"]
    edits = rig.sessions_dir / mine / EDITS
    limit = edits.stat().st_size
    monkeypatch.setattr(sessions, "bytes_bound", _bounded(limit))
    monkeypatch.setattr(sessions, "SHRINK_HEADROOM", 1000)
    assert code(rig.stage(draft_id=mine, append=[step("c")])) == (409, "DRAFT_TOO_LARGE")
    assert rig.staged(draft_id=mine, remove=[f"{rid}.0"])["revision"] == 2  # a real undo at the bound
    refused = 0
    for _ in range(40):
        r = rig.stage(draft_id=mine, remove=[f"{rid}.0"])
        if r.status_code == 409:
            refused += 1
    assert refused > 0
    assert edits.stat().st_size <= limit + 1000
    assert rig.ok("transactions.drafts.discard", {"request_id": uid(), "draft_id": mine}) == {
        "last_save": "none"
    }  # never refused


def test_f_r2_5_pages_walked_forward_then_back_are_disjoint_and_in_order(rig: DraftRig) -> None:
    """Verifier r2 F-R2-5: the `prev_cursor`. Must not pass: a backward page one longer than the forward one."""
    rig.staged(append=[step(str(i)) for i in range(7)])
    forward: list[list[str]] = []
    cursors: list[str | None] = []
    page = rig.draft(limit=2)["draft"]["steps"]
    while True:
        forward.append([s["label"] for s in page["items"]])
        cursors.append(page["prev_cursor"])
        if page["next_cursor"] is None:
            break
        page = rig.draft(limit=2, cursor=page["next_cursor"])["draft"]["steps"]
    assert forward == [["0", "1"], ["2", "3"], ["4", "5"], ["6"]]
    back: list[list[str]] = []
    prev = page["prev_cursor"]
    while prev is not None:
        page = rig.draft(limit=2, cursor=prev)["draft"]["steps"]
        back.append([s["label"] for s in page["items"]])
        prev = page["prev_cursor"]
    assert back == [["4", "5"], ["2", "3"], ["0", "1"]]


def test_a_repeated_discard_whose_answer_an_earlier_build_stored_is_answered_unknown(rig: DraftRig) -> None:
    """S1013 round 3 (V3-5): a discard answered `{}` by a build before `last_save` existed; its repeat reads that
    answer, which does not say what the last save did: `unknown`, never a crash."""
    from app.ops.fields import request_digest
    from app.platform.callers import Caller
    from app.platform.sessions import Answered
    from app.platform.sessions import Step as Call
    from app.transactions.draft_operations import DiscardDraft

    draft_id = rig.staged(append=[step()])["draft_id"]
    rid = uid()
    body_digest = request_digest(DiscardDraft(request_id=rid, draft_id=draft_id))
    out = rig.store.stage(Caller("window"), draft_id, rid, Call("discarded", lambda _v: {}, body=body_digest))
    assert isinstance(out, Answered)
    again = rig.ok("transactions.drafts.discard", {"request_id": rid, "draft_id": draft_id})
    assert again == {"last_save": "unknown"}
