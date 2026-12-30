"""`changes.mark_reviewed`, the operation (`app.changes.operations`; S0254, S-U2 U2-3;
`design/specs/verticals/S-U2-changes-activity.md` B.2 item 3, B.5 "Mark reviewed", D1, D2; shared-layer §3.2; INV-13,
INV-22), over the HTTP edge and the dispatcher with a fake of the open workspace's trail list and marks, and end to end
over real trail files (the selection's rules are `test_activity.py`, the use case `tests/workspaces/test_applies.py`,
the files `tests/platform/test_trail_marks.py`).

Spec: a `stage` the window calls (⌥R, the menu, the detail's button: `{change_ids}`; Mark all: `{filters…, through,
skip_flagged}`), never offered to an agent or the assistant (an agent marking its own change reviewed would hide it
from "Not reviewed": INV-13's "findable"); it marks the changes asked, or those the list's filters select at or before
`through`'s place (never one applied after the press), leaving the flagged ones when `skip_flagged`; it answers how
many are reviewed now (`marked`), how many could not be marked (`not_marked`) and how many flagged ones it left
(`left_flagged`); an id not in the trail is `CHANGE_NOT_FOUND`, and a trail the list cannot read refuses as the list
does, nothing marked.
"""

from __future__ import annotations

import asyncio
import dataclasses
import errno
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast, override

import pytest
from anyio import to_thread

from app.domain.errors import DomainError
from app.main import REGISTRY
from app.ops.dispatcher import Dispatcher
from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.trail_files import TrailFiles, marker_name
from app.platform.callers import Caller
from app.platform.change_limit import ChangesPerHour
from app.platform.errors import ErrorCode, error
from app.platform.trail import OutcomeRecord, ReviewMarks, TrailUnavailableError
from app.workspaces.applies import ChangeMemory, Listed, Summary, WorkspaceApplies
from app.workspaces.containers import WorkspaceContainer
from app.workspaces.open_record import OpenedLedger
from app.workspaces.writes import WriteServices
from tests.api.support import AGENT_KEY_ID, body, client, create_app
from tests.changes.list_operation_support import CLAUDE, ROOT, WINDOW, ListRig, agent_of, cid, listed
from tests.mcp.support import error_of
from tests.mcp.tools_support import tools
from tests.platform.trail_faults import trail_with
from tests.platform.trail_support import AT, pending
from tests.transactions.support import K


def no_key(_key_id: str) -> None:
    """S1008: no AI app key in force (these tests apply as the window only; an app's apply would be refused)."""
    return None


pytestmark = [
    pytest.mark.op("changes.mark_reviewed"),
    pytest.mark.inv("INV-13"),
    pytest.mark.inv("INV-22"),
    pytest.mark.cap("CAP-ACT-REVIEWED"),
]

NAME = "changes.mark_reviewed"


def agent_change(n: int, *, breaks: int | None = 0, marker: bool | None = False) -> Listed:
    c = listed(n, pre=n - 1, post=n, applier=CLAUDE, breaks=breaks)
    return dataclasses.replace(c, marker=marker)


@pytest.fixture
def rig(tmp_path: Path) -> ListRig:
    r = ListRig(tmp_path)
    r.applies.rows = tuple(agent_change(n) for n in range(1, 6))
    return r


def post(rig: ListRig, payload: Any) -> Any:
    """The call, with a fresh `request_id` unless the payload names one (S0307 fix round 1, F9)."""
    app = create_app(lambda: rig.container)
    body = {"request_id": str(uuid.uuid4()), **payload}
    return client(app, raise_app_exceptions=False).request("POST", f"/api/w/{K}/ops/{NAME}", json=body)


def answer(rig: ListRig, payload: Any) -> dict[str, Any]:
    r = post(rig, payload)
    assert r.status_code == 200, r.text
    return body(r)["data"]


def refused(rig: ListRig, payload: Any) -> tuple[int, str]:
    r = post(rig, payload)
    return r.status_code, body(r)["error"]["code"]


# -- the window --------------------------------------------------------------------------------------------------------


def test_the_window_marks_the_changes_it_names(rig: ListRig) -> None:
    assert answer(rig, {"change_ids": [cid(2), cid(4)]}) == {"marked": 2, "not_marked": 0, "left_flagged": 0}
    assert rig.applies.marks_asked == [(cid(2), cid(4))]


def test_the_answer_says_how_many_could_not_be_marked(rig: ListRig) -> None:
    rig.applies.refuse_marks = frozenset({cid(4)})
    assert answer(rig, {"change_ids": [cid(2), cid(4)]}) == {"marked": 1, "not_marked": 1, "left_flagged": 0}


def test_mark_all_marks_the_filters_changes_up_to_through_and_leaves_the_flagged_ones(rig: ListRig) -> None:
    rig.applies.rows = (*(agent_change(n) for n in (1, 2)), agent_change(3, breaks=1), agent_change(4), agent_change(5))
    got = answer(rig, {"through": cid(4), "reviewed": False, "skip_flagged": True})
    assert got == {"marked": 3, "not_marked": 0, "left_flagged": 1}
    assert rig.applies.marks_asked == [(cid(4), cid(2), cid(1))]  # never 5, applied after the press; never 3


def test_mark_all_matches_the_account_exactly_unless_subtree_is_sent(rig: ListRig) -> None:
    """Fix round 2: `account_match` is null unless sent; null is exact, as the list's default."""
    assert answer(rig, {"through": cid(5), "account": "Expenses"}) == {"marked": 0, "not_marked": 0, "left_flagged": 0}
    got = answer(rig, {"through": cid(5), "account": "Expenses:Food"})
    assert got == {"marked": 5, "not_marked": 0, "left_flagged": 0}


def test_mark_all_reads_the_list_with_the_entry_asked(rig: ListRig) -> None:
    """The `entry` filter is told while the trail is read (`Summary.names_entry`), as for the list."""
    answer(rig, {"through": cid(5), "entry": "a" * 64})
    assert rig.applies.entries == ["a" * 64]


def test_a_window_change_is_counted_by_rule_and_a_marked_one_goes_to_the_create(rig: ListRig) -> None:
    """Round 1 (RT F2) and fix round 2 (RT2-F1): both are counted under the trail's lock, the window's own save by
    rule, an agent change the scan saw a marker of from the marker on disk (the create finds it)."""
    rig.applies.rows = (agent_change(1, marker=True), agent_change(2), listed(3, pre=2, post=3))
    got = answer(rig, {"change_ids": [cid(1), cid(2), cid(3)]})
    assert got == {"marked": 3, "not_marked": 0, "left_flagged": 0}
    assert rig.applies.marks_asked == [(cid(1), cid(2))]
    assert rig.applies.reviewed_asked == [(cid(3),)]


def test_the_ids_body_needs_no_field_but_change_ids(rig: ListRig) -> None:
    """Fix round 2 (V2-F1): the generated client's type makes a defaulted field required; every field but the shape's
    own is null by default, so the window's ⌥R body is `{request_id, change_ids}` and nothing else (the request id
    since S0307 fix round 1, F9: required of every stage)."""
    schema = REGISTRY.get(NAME).input.model_json_schema()
    assert schema.get("required", []) == ["request_id"]
    fields = REGISTRY.get(NAME).input.model_fields
    assert all(f.default is None for name, f in fields.items() if name != "request_id")
    assert answer(rig, {"change_ids": [cid(2)]}) == {"marked": 1, "not_marked": 0, "left_flagged": 0}


def test_mark_all_leaves_the_flagged_changes_unless_told_otherwise(rig: ListRig) -> None:
    """Round 1 (RT F3; B.5: "Mark all never marks a flagged change"): `skip_flagged` is true unless false is sent.
    Must-not-pass: a Mark all without it that marks an agent change which broke a reconciled balance."""
    rig.applies.rows = (agent_change(1), agent_change(2, breaks=1), agent_change(3))
    assert answer(rig, {"through": cid(3), "reviewed": False}) == {"marked": 2, "not_marked": 0, "left_flagged": 1}
    assert rig.applies.marks_asked == [(cid(3), cid(1))]
    got = answer(rig, {"through": cid(3), "reviewed": False, "skip_flagged": False})
    assert got == {"marked": 3, "not_marked": 0, "left_flagged": 0}
    assert rig.applies.marks_asked[-1] == (cid(3), cid(2), cid(1))


def test_s0288_mark_all_marks_a_flagged_change_not_saved_and_leaves_one_that_cannot_be_told(rig: ListRig) -> None:
    """BL-0447: "2 that broke a reconciled balance were left" never counts a change not saved; a flagged change that
    cannot be told may have broken one, so it is still left (D2, INV-22)."""
    rig.applies.rows = (
        agent_change(1),
        dataclasses.replace(agent_change(2, breaks=1), status="not_applied"),
        dataclasses.replace(agent_change(3, breaks=1), status="unknown"),
    )
    assert answer(rig, {"through": cid(3), "reviewed": False}) == {"marked": 2, "not_marked": 0, "left_flagged": 1}
    assert rig.applies.marks_asked == [(cid(2), cid(1))]


@pytest.mark.error_code("CHANGE_NOT_FOUND")
@pytest.mark.parametrize("payload", [{"change_ids": [cid(1), cid(9)]}, {"through": cid(9)}])
def test_an_id_not_in_the_trail_is_not_found_and_nothing_is_marked(rig: ListRig, payload: Any) -> None:
    assert refused(rig, payload) == (404, "CHANGE_NOT_FOUND")
    assert rig.applies.marks_asked == []


@pytest.mark.parametrize(
    ("code", "status"), [(ErrorCode.TRAIL_UNREADABLE, 503), (ErrorCode.TRAIL_RECORDS_DAMAGED, 503)]
)
def test_a_trail_the_list_cannot_read_refuses_as_the_list_does(rig: ListRig, code: ErrorCode, status: int) -> None:
    rig.applies.rows = error(code)
    assert refused(rig, {"change_ids": [cid(1)]}) == (status, code)
    assert rig.applies.marks_asked == []


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param({}, id="neither"),
        pytest.param({"change_ids": [cid(1)], "through": cid(1)}, id="both"),
        pytest.param({"change_ids": [cid(1)], "reviewed": False}, id="a filter beside ids"),
        pytest.param({"change_ids": [cid(1)], "key": "AbCdEfGh-_1"}, id="the key filter beside ids (S1006)"),
        pytest.param({"change_ids": [cid(1)], "account_match": "subtree"}, id="a match beside ids"),
        pytest.param({"change_ids": [cid(1)], "skip_flagged": True}, id="skip_flagged beside ids"),
        pytest.param({"change_ids": [cid(1)], "skip_flagged": False}, id="skip_flagged false beside ids"),
        pytest.param({"change_ids": [cid(1)], "account_match": "exact"}, id="exact beside ids"),
        pytest.param({"through": cid(1), "skip_flagged": "false"}, id="skip_flagged as text"),
        pytest.param({"through": cid(1), "skip_flagged": 0}, id="skip_flagged as a number"),
        pytest.param({"through": cid(1), "skip_flagged": "no"}, id="skip_flagged as a word"),
        pytest.param({"skip_flagged": True}, id="skip_flagged alone"),
        pytest.param({"change_ids": []}, id="no id"),
        pytest.param({"change_ids": [cid(1)] * 1001}, id="over 1000"),
        pytest.param({"change_ids": ["../" + cid(1)]}, id="not an id"),
        pytest.param({"through": "outside-" + cid(1)}, id="an outside row"),
        pytest.param({"change_ids": [cid(1)], "path": "/etc"}, id="an unknown field"),
    ],
)
def test_the_shapes_outside_the_contract_are_refused_before_the_trail_is_read(rig: ListRig, payload: Any) -> None:
    assert refused(rig, payload) == (422, "VALIDATION_FAILED")
    assert rig.applies.asked == []
    assert rig.applies.marks_asked == []


def test_a_thousand_ids_are_taken(rig: ListRig) -> None:
    rig.applies.rows = tuple(agent_change(n) for n in range(1, 1001))
    assert answer(rig, {"change_ids": [cid(n) for n in range(1, 1001)]})["marked"] == 1000


# -- never an AI caller (INV-13: a wrong change stays findable) -------------------------------------------------------


def test_the_tool_is_not_listed_for_agents(rig: ListRig) -> None:
    """Must-not-pass: an MCP `tools/list` that lists `changes_mark_reviewed`."""
    listed_tools = tools(agent_of(rig))
    assert "changes_mark_reviewed" not in listed_tools
    assert "changes_list" in listed_tools  # the list is offered: the agent sees the same trail, and cannot mark it


def test_an_agent_calling_it_is_told_it_does_not_exist_and_nothing_is_read(rig: ListRig) -> None:
    got = error_of(agent_of(rig).call("changes_mark_reviewed", {"workspace": K, "change_ids": [cid(1)]}))
    assert got["code"] == "OPERATION_UNKNOWN"
    assert rig.applies.asked == []
    assert rig.applies.marks_asked == []


@pytest.mark.parametrize("kind", ["agent", "assistant"])
def test_no_ai_caller_reaches_it_through_the_dispatcher(rig: ListRig, kind: str) -> None:
    dispatcher = Dispatcher(REGISTRY, rig.container, to_thread.run_sync, strict=True)
    caller = Caller(kind, "Claude Desktop", key=AGENT_KEY_ID if kind == "agent" else None)  # pyright: ignore[reportArgumentType]
    with pytest.raises(DomainError) as e:
        asyncio.run(dispatcher.call(NAME, K, {"change_ids": [cid(1)]}, caller))
    assert e.value.code == ErrorCode.OPERATION_UNKNOWN
    assert rig.applies.marks_asked == []


def test_the_declaration_is_a_stage_the_agents_are_not_offered() -> None:
    op = REGISTRY.get(NAME)
    # S1057 (BL-1043): it changes the change log, and says so (`x-ft-writes: trail`), so the window's afterWrite reads
    # the log again
    assert (op.kind, op.scope, op.agents, op.method, op.writes) == ("stage", "ledger", False, "POST", "trail")


# -- end to end over the real trail files -----------------------------------------------------------------------------


AGENT = Caller("agent", "Claude Desktop", "conv-1")


def real_trail(
    rig: ListRig, tmp_path: Path, *ns: int, between: Callable[[WorkspaceApplies], None] | None = None
) -> Path:
    """Changes `ns` of an agent in real trail files, behind the real use case; `between` runs after the operation's
    unlocked scan and before its locked marks (a save or a trim meanwhile). Answers the activity folder."""
    (tmp_path / "app-local-data").mkdir()
    app = AppFolder.of(tmp_path / "app-local-data")
    files = TrailFiles(app)
    for n in ns:
        files.write_pending(K, pending(change_id=cid(n), seq=n, workspace=K, applier=AGENT, breaks_reconciled=()))
        files.write_outcome(K, OutcomeRecord(cid(n), AT, "applied", None))
    # the use case's list and marks need no write service (only `apply` does)
    real = WorkspaceApplies(
        cast("WriteServices", None), files, ChangeMemory(), app.path, tmp_path / "cache", limit=ChangesPerHour(no_key)
    )

    class Hooked(WorkspaceApplies):
        @override
        def mark_reviewed(self, key: str, change_ids: tuple[str, ...], reviewed: tuple[str, ...] = ()) -> ReviewMarks:
            if between is not None:
                between(real)
            return super().mark_reviewed(key, change_ids, reviewed)

    applies = Hooked(real.services, files, real.memory, app.path, tmp_path / "cache", limit=real.limit)
    rig.container.containers[K] = WorkspaceContainer(
        K, str(rig.folder), rig.floors, OpenedLedger(ROOT, "lineage-1"), applies=applies
    )
    return app.path / "local" / K / "activity"


def test_a_change_saved_between_the_scan_and_the_marks_is_never_marked(rig: ListRig, tmp_path: Path) -> None:
    """Adopted from the round 1 red team (RT-3): the save job writes its record under the trail's lock; a Mark all
    whose scan ran before it never marks it."""

    def save(real: WorkspaceApplies) -> None:
        with real.memory.records():
            real.trail.write_pending(
                K, pending(change_id=cid(3), seq=3, workspace=K, applier=AGENT, breaks_reconciled=())
            )

    folder = real_trail(rig, tmp_path, 1, 2, between=save)
    assert answer(rig, {"through": cid(2), "reviewed": False}) == {"marked": 2, "not_marked": 0, "left_flagged": 0}
    assert not (folder / marker_name(cid(3))).exists()


def test_a_trim_that_failed_part_way_never_leaves_a_change_told_marked_but_listed_not_reviewed(
    rig: ListRig, tmp_path: Path
) -> None:
    """Fix round 2 (RT2-F1): the session's first save trims change 1 under the lock; its outcome and marker go, the
    folder's sync fails, so its pending record stays and the trim stops (logged; the save goes on). The scan had seen
    1's marker; the mark must not count it from that. Must-not-pass: `marked` for 1 while the list says "Not
    reviewed"."""

    def partial_trim(real: WorkspaceApplies) -> None:
        def fail() -> None:
            raise OSError(errno.EIO, "injected")

        # S0258: the folder's sync fails in the form this OS runs (POSIX `fsync`, Windows' flush), never only POSIX's
        files = cast("TrailFiles", real.trail)
        with real.memory.records(), pytest.raises(TrailUnavailableError):
            trail_with(files.app, folder_sync=fail).trim(K, (cid(1),))

    folder = real_trail(rig, tmp_path, 1, 2, between=partial_trim)
    (folder / marker_name(cid(1))).write_bytes(b"")
    got = answer(rig, {"through": cid(2)})
    r = client(create_app(lambda: rig.container)).get(f"/api/w/{K}/ops/changes.list")
    now = {row["id"]: row["change"]["reviewed"] for row in body(r)["data"]["items"] if row["change"] is not None}
    assert got == {"marked": 2, "not_marked": 0, "left_flagged": 0}  # 1's marker made again: the list agrees
    assert now == {cid(2): True, cid(1): True}


def test_a_change_trimmed_between_the_scan_and_the_marks_is_counted_neither_way(rig: ListRig, tmp_path: Path) -> None:
    """Round 1 (RT F2): a change the trim removed meanwhile, reviewed already or not, is in neither count, and gets no
    marker. Must-not-pass: a change that left the trail counted "marked"."""

    def trim(real: WorkspaceApplies) -> None:  # a save job's trim at a session's first save, under the lock
        with real.memory.records():
            real.trail.trim(K, (cid(1), cid(2)))

    folder = real_trail(rig, tmp_path, 1, 2, 3, between=trim)
    (folder / marker_name(cid(1))).write_bytes(b"")  # 1 is reviewed already
    assert answer(rig, {"through": cid(3)}) == {"marked": 1, "not_marked": 0, "left_flagged": 0}
    assert sorted(p.name for p in folder.iterdir() if p.name.startswith(cid(1)) or p.name.startswith(cid(2))) == []


def test_an_agents_change_marked_by_the_window_is_reviewed_in_the_list(rig: ListRig, tmp_path: Path) -> None:
    (tmp_path / "app-local-data").mkdir()
    app = AppFolder.of(tmp_path / "app-local-data")
    files = TrailFiles(app)
    agent = Caller("agent", "Claude Desktop", "conv-1")
    for n in (1, 2):
        files.write_pending(K, pending(change_id=cid(n), seq=n, workspace=K, applier=agent, breaks_reconciled=()))
        files.write_outcome(K, OutcomeRecord(cid(n), AT, "applied", None))
    # the use case's list and marks need no write service (only `apply` does)
    real = WorkspaceApplies(
        cast("WriteServices", None), files, ChangeMemory(), app.path, tmp_path / "cache", limit=ChangesPerHour(no_key)
    )
    rig.container.containers[K] = WorkspaceContainer(
        K, str(rig.folder), rig.floors, OpenedLedger(ROOT, "lineage-1"), applies=real
    )

    def reviewed() -> dict[str, Any]:
        r = client(create_app(lambda: rig.container)).get(f"/api/w/{K}/ops/changes.list")
        return {row["id"]: row["change"]["reviewed"] for row in body(r)["data"]["items"] if row["change"] is not None}

    assert reviewed() == {cid(2): False, cid(1): False}
    assert answer(rig, {"through": cid(1), "reviewed": False}) == {"marked": 1, "not_marked": 0, "left_flagged": 0}
    assert reviewed() == {cid(2): False, cid(1): True}  # 2 is after `through`: never marked
    (app.path / "local" / K / "activity" / marker_name(cid(2))).mkdir()  # another program's folder at the name
    assert answer(rig, {"change_ids": [cid(1), cid(2)]}) == {"marked": 1, "not_marked": 1, "left_flagged": 0}
    assert reviewed() == {cid(2): None, cid(1): True}


@pytest.mark.error_code("REQUEST_ID_REUSED")
def test_a_request_id_sent_again_with_another_body_is_refused_and_marks_nothing(rig: ListRig) -> None:
    """RT2-3 (owner, 2026-12-13: "I agree with your recommended fix for RT2-3"): the book answers a repeat of the same
    request only; the same id with other changes named is refused, never answered with the first call's count."""
    rid = str(uuid.uuid4())
    assert answer(rig, {"request_id": rid, "change_ids": [cid(2)]})["marked"] == 1
    r = post(rig, {"request_id": rid, "change_ids": [cid(4)]})
    err = body(r)["error"]
    assert (r.status_code, err["code"], err["data_safe"], err["retryable"]) == (422, "REQUEST_ID_REUSED", True, False)
    assert rig.applies.marks_asked == [(cid(2),)]
    assert answer(rig, {"request_id": rid, "change_ids": [cid(2)]})["marked"] == 1  # the same body: its first answer
    assert rig.applies.marks_asked == [(cid(2),)]


def test_s0301_mark_all_marks_an_undone_flagged_change_and_leaves_one_whose_undo_cannot_be_told(rig: ListRig) -> None:
    """@regression-guard (S0310: reshaped so the undos are a person's; passes on the base; the agent's undo is the next
    test). BL-0505: an undone change breaks no balance now (its undo put it back), so "left" never counts it; one whose
    undo's outcome is not known may still break one, so it is left (D2, INV-22)."""

    rig.applies.rows = (agent_change(1, breaks=1), undo(2, 1), agent_change(3, breaks=1), undo(4, 3, "unknown"))
    assert answer(rig, {"through": cid(4), "reviewed": False}) == {"marked": 1, "not_marked": 0, "left_flagged": 1}
    # S0310: the undos are the window's (a person's), reviewed by rule, so "Not reviewed" does not select them
    assert rig.applies.marks_asked == [(cid(1),)]


def undo(n: int, target: int, status: str = "applied", applier: Caller | None = None) -> Listed:
    """Change `n`, an undo of `target`, saved in the window (a person's undo) unless `applier` is given."""
    c = dataclasses.replace(listed(n, pre=n - 1, post=n, applier=applier or WINDOW), status=status)
    assert isinstance(c.summary, Summary)
    return dataclasses.replace(c, summary=dataclasses.replace(c.summary, undoes=(cid(target),)))


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_s0310_mark_all_leaves_a_flagged_change_an_agent_undid_itself(rig: ListRig) -> None:
    """BL-0525 (owner, 2026-12-12: "Only a person's undo (Recommended)"): Claude Desktop's undo of its own change
    leaves the change for a person's look; Mark all leaves it and counts it. Must-not-pass: change 1 marked."""
    rig.applies.rows = (agent_change(1, breaks=1), undo(2, 1, applier=CLAUDE))
    assert answer(rig, {"through": cid(2), "reviewed": False}) == {"marked": 1, "not_marked": 0, "left_flagged": 1}
    assert rig.applies.marks_asked == [(cid(2),)]
