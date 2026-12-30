"""An outside agent applies its own plan, end to end (S0317, S-U2 U2-11; ADR-0076; shared-layer §2.4 items 4-5, §4.4;
INV-13, INV-22, INV-23): the composition root's container on a demo copy with the real engine, a real ledger (no
test-copy mark: `txn.add` and `data.undo` are promoted since S0281), and the agent speaking MCP through the signed
exchange in process (`tests.mcp.support.Agent`, "Allow AI agents" turned on).

Spec (ADR-0076, owner 2026-12-12: "For AI changes, let's go with B."): an agent finishes what the user asked for. It
proposes, then applies its own plan by naming it; the change is saved and recorded with the agent as proposer and
applier, listed in Activity "Not reviewed" with Undo, and the agent may undo it. It applies only its own plans
(S0286): the window's plan is refused and stays the window's to save. Integrity checks still block, and a broken
reconciled balance is advice the agent relays: its apply without the user's acknowledgement is refused with nothing
written; acknowledged, it is saved and the band's read lists it. Nothing the agent sent is logged.

The ledger is synthetic (INV-23): the demo copy plus four lines of our own with one reconciled `balance` assertion.
"""

from __future__ import annotations

import functools
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from app import main
from app.platform.adapters.app_folder import AppFolder
from app.platform.agent_keys import Created
from app.platform.observability import Event
from app.platform.trail import TrailPolicy
from app.workspaces.applies import WorkspaceApplies
from tests.api.support import create_app
from tests.mcp.support import Agent, data_of, error_of
from tests.ops.operations_real_engine_support import (
    DEADLINE,
    ENGINE_VENV,
    call,
    ledger_bytes,
    newline_of,
    started,
    stopped,
)

pytestmark = [
    pytest.mark.needs_process_control,
    pytest.mark.inv("INV-13"),
    pytest.mark.inv("INV-22"),
    pytest.mark.inv("INV-23"),
    pytest.mark.cap("CAP-MCP-SERVER"),
    pytest.mark.cap("CAP-AI-PROPOSALS"),
]

CLIENT = "Claude Desktop"  # what the app claims: since S1006 only its key's "last seen as"
KEY_NAME = "Ledger helper"  # the key's name, chosen by the user: the app's name in the record (S1006, K1c)
REASON = "the user asked for the snack s0317-sent-reason"
PAYEE = "s0317-sent-payee"

OURS = (
    b"\n"
    b"2026-01-01 open Assets:Pocket USD\n"
    b"2026-01-01 open Expenses:Snacks USD\n"
    b"2026-01-01 open Equity:Topups USD\n"
    b"\n"
    b'2026-11-01 * "Topup" "cash"\n'
    b"  Assets:Pocket  100.00 USD\n"
    b"  Equity:Topups\n"
    b"\n"
    b"2026-11-30 balance Assets:Pocket  100.00 USD\n"  # passes: reconciled
)


@dataclass
class Logged:
    """An `EventSink` that keeps every event, so a test can read what reached the log."""

    lines: list[tuple[str, dict[str, object]]] = field(default_factory=lambda: [])

    def __call__(self, event: Event, /, **fields: object) -> None:
        self.lines.append((event.name, fields))


@dataclass(frozen=True)
class Rig:
    user: main.UserContainer
    agent: Agent
    key: str
    folder: Path
    log: Logged
    newline: bytes | None = None  # the line ending `rig_newline` gave every line of the root file (S2002)

    def tool(self, name: str, **arguments: Any) -> dict[str, Any]:
        return self.agent.call(name, {"workspace": self.key, **arguments})

    def records(self) -> list[str]:
        trail = self.folder.parent / "local" / "local" / self.key / "activity"
        return sorted(p.name for p in trail.iterdir()) if trail.exists() else []


def a_key(user: main.UserContainer) -> str:
    """A key made through the container's own store (S0331: an AI app's calls need one)."""
    made = user.agent_keys.create(KEY_NAME, "change")
    assert isinstance(made, Created), made
    return made.key


@pytest.fixture
def rig(tmp_path: Path) -> Iterator[Rig]:
    yield from rigged(tmp_path, lambda root: root + OURS)


def with_newline(data: bytes, nl: bytes) -> bytes:
    """`data` with every line ended by `nl` (the demo root is CRLF in a Windows checkout, LF elsewhere; S2002)."""
    return data.replace(b"\r\n", b"\n").replace(b"\n", nl)


@pytest.fixture(params=[b"\n", b"\r\n"], ids=["lf", "crlf"])
def rig_newline(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Rig]:
    """A rig whose root file ends every line with the param, the same on every OS (S2002: S2001's test assumed LF and
    failed on the Windows runner, where git checks the demo ledger out with CRLF)."""
    nl: bytes = request.param
    yield from rigged(tmp_path, lambda root: with_newline(root + OURS, nl), nl)


def rigged(tmp_path: Path, root_bytes: Callable[[bytes], bytes], newline: bytes | None = None) -> Iterator[Rig]:
    log = Logged()
    user = started(tmp_path, root_bytes, log)
    try:
        assert user.agent_switch.turn(on=True)
        key = user.current_workspace().key
        assert key is not None
        agent = Agent(create_app(lambda: user, fresh_agents=True), client=CLIENT, key=a_key(user))
        yield Rig(user, agent, key, tmp_path / "Demo", log, newline)
    finally:
        stopped(user)


def snack(date: str) -> dict[str, Any]:
    return {
        "date": date,
        "payee": PAYEE,
        "narration": "Snack",
        "postings": [
            {"account": "Expenses:Snacks", "amount": "5.00", "commodity": "USD"},
            {"account": "Assets:Pocket"},
        ],
        "reason": REASON,
    }


def plan_args(plan: Mapping[str, Any], **over: Any) -> dict[str, Any]:
    return {"plan_id": plan["plan_id"], "preview_hash": plan["preview_hash"], **over}


def row_of(rows: list[Any], change_id: str) -> Any:
    [row] = [r.change for r in rows if r.change is not None and r.change.change_id == change_id]
    return row


@pytest.mark.op("transactions.add")
@pytest.mark.op("changes.apply")
@pytest.mark.op("changes.get")
@pytest.mark.op("changes.list")
@pytest.mark.op("changes.propose_undo")
def test_an_agent_applies_its_own_plan_activity_lists_it_not_reviewed_with_undo_and_the_agent_undoes_it(
    rig: Rig,
) -> None:
    before = ledger_bytes(rig.folder)
    plan = data_of(rig.tool("transactions_add", **snack("2026-12-02")))
    assert plan["ack_required"] is False
    applied = data_of(rig.tool("changes_apply", **plan_args(plan)))
    assert applied["status"] == "applied"
    assert applied["link"] is None  # no `--ui-origin` here; the window's address when the sidecar is told it
    change = applied["change_id"]
    after = ledger_bytes(rig.folder)
    assert after != before
    assert any(PAYEE.encode() in data for data in after.values())

    # the record: the agent proposed and saved it, with its reason (every text wrapped for the agent)
    got = data_of(rig.tool("changes_get", change_id=change))
    key_id = got["change"]["proposer"]["key"]
    assert rig.user.agent_keys.admits(key_id)  # the very key the app called with (S1006)
    party = {"kind": "agent", "client": {"untrusted": KEY_NAME}, "conversation": None, "key": key_id}
    assert (got["status"], got["change"]["proposer"], got["change"]["applier"]) == ("applied", party, party)
    assert got["change"]["reason"] == {"untrusted": REASON}

    # Activity, as the window reads it: the agent's change, not reviewed, Undo offered (ADR-0076 decision 4)
    rows = call(rig.user, "changes.list", rig.key, {}).envelope.data.items
    listed = row_of(rows, change)
    assert (listed.proposer.kind, listed.applier.kind, listed.applier.client) == ("agent", "agent", KEY_NAME)
    assert (listed.status, listed.reviewed, listed.undone, listed.undo_refused) == ("applied", False, False, None)

    # the agent undoes its own change: the ledger's bytes come back (INV-13: undone once)
    call(rig.user, "workspace.version", rig.key, {})  # waits for the save's rebuild
    undo = data_of(rig.tool("changes_propose_undo", change_id=change))
    undone = data_of(rig.tool("changes_apply", **plan_args(undo)))
    assert undone["status"] == "applied"
    assert ledger_bytes(rig.folder) == before
    again = call(rig.user, "changes.get", rig.key, {"change_id": change}).envelope.data
    assert (again.undone, again.undone_by) == (True, undone["change_id"])

    # INV-23: nothing the agent sent reached the log (the trail keeps it; the log never does)
    text = repr(rig.log.lines)
    for sent in (REASON, PAYEE, CLIENT, KEY_NAME, "s0317-sent"):
        assert sent not in text, sent


@pytest.mark.op("reconcile.propose_check")
@pytest.mark.op("changes.apply")
@pytest.mark.cap("CAP-RECON-MCP")
def test_s2001_an_agent_records_a_balance_check_on_the_real_ledger(rig_newline: Rig) -> None:
    """S2001 (verifier F7; `balance.add` promoted, owner 2026-12-17: "Clear balance.add now (Recommended)"): an
    agent's own check, through `reconcile_propose_check` then `changes_apply`, is saved on the workspace with no
    test-copy mark (A-accounts AI path item 6), recorded as the agent's. Before S2001:
    `UNPROMOTED_MUTATOR_ON_REAL_LEDGER`, nothing written. S2002: the added lines end as the file's own lines do (the
    engine's rule, `source_edit`: its first line's ending), on an LF and on a CRLF root alike."""
    rig = rig_newline
    before = ledger_bytes(rig.folder)
    amounts = [{"number": "100.00", "commodity": "USD"}]
    plan = data_of(rig.tool("reconcile_propose_check", account="Assets:Pocket", day_end="2026-12-01", amounts=amounts))
    assert plan["new_errors"] == []
    applied = data_of(rig.tool("changes_apply", **plan_args(plan)))
    assert applied["status"] == "applied"
    after = ledger_bytes(rig.folder)
    [changed] = [p for p in after if after[p] != before.get(p)]
    assert after[changed].startswith(before[changed])  # inserts only
    nl = newline_of(before[changed]).encode()
    assert nl == rig.newline  # the root really has the param's ending (S2002 verifier F1)
    assert (b"\r\n" in before[changed]) == (nl == b"\r\n")  # and one ending throughout
    assert after[changed][len(before[changed]) :] == nl + b"2026-12-02 balance Assets:Pocket  100.00 USD" + nl
    got = data_of(rig.tool("changes_get", change_id=applied["change_id"]))
    assert got["change"]["applier"]["kind"] == "agent"


POCKET_90 = {"account": "Assets:Pocket", "day_end": "2026-12-01", "amounts": [{"number": "90.00", "commodity": "USD"}]}
"""A check the ledger does not agree with: the statement says 90.00 USD; Assets:Pocket holds 100.00 USD then."""


@pytest.mark.op("reconcile.propose_check")
@pytest.mark.error_code("CHECK_DOES_NOT_AGREE")
@pytest.mark.cap("CAP-RECON-MCP")
def test_s2003_an_agents_check_the_ledger_does_not_agree_with_is_refused_and_nothing_is_written(rig: Rig) -> None:
    """S2003 (the broad review's E-2 and E-18; ADR-0076 decision 5: "`check: anyway` (a failing check …) is window
    only"; A-accounts AI path item 6: "when the ledger already agrees"). Must not pass: an AI app's propose of a check
    Beancount fails is answered with a plan whose `BalanceError` it may acknowledge and save (before S2003, on base
    d22df986, its acknowledged apply wrote `2026-12-02 balance Assets:Pocket  90.00 USD` to the real ledger). Refused
    `CHECK_DOES_NOT_AGREE`, nothing planned, written or recorded; its agreeing check right after is planned (the AI
    slot is free again)."""
    before = ledger_bytes(rig.folder)
    err = error_of(rig.tool("reconcile_propose_check", **POCKET_90))
    assert (err["code"], err["data_safe"]) == ("CHECK_DOES_NOT_AGREE", True)
    assert ledger_bytes(rig.folder) == before
    assert rig.records() == []
    agrees = {**POCKET_90, "amounts": [{"number": "100.00", "commodity": "USD"}]}
    plan = data_of(rig.tool("reconcile_propose_check", **agrees))
    assert plan["new_errors"] == []


@pytest.mark.op("reconcile.propose_check")
@pytest.mark.op("changes.apply")
@pytest.mark.error_code("PLAN_NOT_PROPOSED_BY_CALLER")
@pytest.mark.cap("CAP-RECON-MCP")
def test_s2003_the_window_saves_a_check_that_does_not_agree_anyway_and_an_agent_cannot_apply_that_plan(
    rig: Rig,
) -> None:
    """S2003: "Save anyway" stays the window's (ADR-0067, ADR-0076 decision 5). The window's propose of the same
    check lists Beancount's `BalanceError` to acknowledge; an AI app's apply of that plan with the key acknowledged is
    refused with nothing written (S0286: an AI applies only its own plans); the window's acknowledged apply saves it.
    @regression-guard: it holds on the base too (the rule must not reach the window, nor open the window's plan to an
    AI)."""
    before = ledger_bytes(rig.folder)
    plan = call(rig.user, "reconcile.propose_check", rig.key, POCKET_90).envelope.data
    assert [e.type for e in plan.new_errors] == ["BalanceError"]
    keys = [e.key for e in plan.new_errors]
    args = {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash, "acknowledged_error_keys": keys}
    err = error_of(rig.tool("changes_apply", **args))
    assert (err["code"], err["data_safe"]) == ("PLAN_NOT_PROPOSED_BY_CALLER", True)
    assert ledger_bytes(rig.folder) == before
    assert rig.records() == []
    saved = call(rig.user, "changes.apply", rig.key, args).envelope.data
    assert saved.status == "applied"
    after = ledger_bytes(rig.folder)
    assert any(b"2026-12-02 balance Assets:Pocket  90.00 USD" in data for data in after.values())


@pytest.mark.op("reconcile.propose_check")
@pytest.mark.op("changes.apply")
@pytest.mark.cap("CAP-RECON-MCP")
def test_s2003_an_agents_check_that_its_pad_makes_agree_is_saved(rig: Rig) -> None:
    """S2003, what stays allowed: with a pad, Beancount fills the difference and the check passes, so the AI's plan has
    no failing check and is saved (the pad is the user's asked-for write-off, shown in Activity with Undo; ADR-0076's
    "the agent may save fixes and a write-off line"). @regression-guard: it holds on the base too (the rule must not
    refuse a check Beancount passes)."""
    plan = data_of(rig.tool("reconcile_propose_check", **POCKET_90, pad_from="Equity:Topups"))
    assert plan["new_errors"] == []
    applied = data_of(rig.tool("changes_apply", **plan_args(plan)))
    assert applied["status"] == "applied"
    after = ledger_bytes(rig.folder)
    assert any(b"2026-12-01 pad Assets:Pocket Equity:Topups" in data for data in after.values())
    assert any(b"2026-12-02 balance Assets:Pocket  90.00 USD" in data for data in after.values())


@pytest.mark.op("changes.apply")
@pytest.mark.error_code("PLAN_NOT_PROPOSED_BY_CALLER")
def test_an_agents_apply_of_the_windows_plan_is_refused_with_nothing_written_and_the_window_then_saves_it(
    rig: Rig,
) -> None:
    """S0286 (BL-0476), now reachable: an agent applies only its own plans; the window's plan stays the window's."""
    before = ledger_bytes(rig.folder)
    plan = call(rig.user, "transactions.add", rig.key, snack("2026-12-02")).envelope.data
    args = {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash}
    err = error_of(rig.tool("changes_apply", **args))
    assert (err["code"], err["data_safe"]) == ("PLAN_NOT_PROPOSED_BY_CALLER", True)
    assert ledger_bytes(rig.folder) == before
    assert rig.records() == []
    saved = call(rig.user, "changes.apply", rig.key, args).envelope.data
    assert saved.status == "applied"


@pytest.mark.op("transactions.add")
@pytest.mark.op("changes.apply")
@pytest.mark.op("changes.list")
@pytest.mark.error_code("ACK_REQUIRED")
def test_a_broken_reconciled_balance_is_saved_only_when_acknowledged_and_then_the_band_lists_it(rig: Rig) -> None:
    """ADR-0076 decisions 2-4 and shared-layer §4.4: the proposal tells the agent the balance it breaks
    (`ack_required`); an apply that does not acknowledge it is refused with nothing written or recorded; acknowledged
    (after asking the user, the instructions' rule), it is saved, and the band's and the bell's read (`kind: agent`,
    `flagged`, not reviewed) lists it until a person looks."""
    before = ledger_bytes(rig.folder)
    plan = data_of(rig.tool("transactions_add", **snack("2026-11-20")))
    assert plan["ack_required"] is True
    [broken] = plan["breaks_reconciled"]
    assert (broken["account"], broken["off_by"]) == ({"untrusted": "Assets:Pocket"}, "-5.00")
    err = error_of(rig.tool("changes_apply", **plan_args(plan)))
    assert (err["code"], err["data_safe"]) == ("ACK_REQUIRED", True)
    assert ledger_bytes(rig.folder) == before
    assert rig.records() == []

    keys = [e["key"] for e in plan["new_errors"]]
    applied = data_of(rig.tool("changes_apply", **plan_args(plan, acknowledged_error_keys=keys)))
    assert applied["status"] == "applied"
    band = call(rig.user, "changes.list", rig.key, {"kind": "agent", "flagged": True, "reviewed": False})
    listed = row_of(band.envelope.data.items, applied["change_id"])
    assert (listed.breaks_reconciled, listed.reviewed) == (1, False)


@pytest.mark.op("changes.propose_undo")
@pytest.mark.op("changes.apply")
@pytest.mark.op("changes.list")
def test_an_agent_may_undo_the_windows_change_and_that_undo_is_final_and_not_reviewed(rig: Rig) -> None:
    """Owner, 2026-12-13, in session (`design/inbox/answered/20261213-agent-undo-of-others-changes.md`): "Any change":
    an AI may undo any change, the user's included. Stated limit: that undo is final ("Undo once, no redo", ADR-0073
    amendment of 2026-12-07), so it is listed "Not reviewed" with no Undo of its own (`undo_refused: an_undo`); the
    user's change reads undone, and getting it back means entering it again."""
    before = ledger_bytes(rig.folder)
    plan = call(rig.user, "transactions.add", rig.key, snack("2026-12-02")).envelope.data
    saved = call(rig.user, "changes.apply", rig.key, {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash})
    window_change = saved.envelope.data.change_id
    call(rig.user, "workspace.version", rig.key, {})  # waits for the save's rebuild
    undo = data_of(rig.tool("changes_propose_undo", change_id=window_change))
    undone = data_of(rig.tool("changes_apply", **plan_args(undo)))
    assert undone["status"] == "applied"
    assert ledger_bytes(rig.folder) == before
    rows = call(rig.user, "changes.list", rig.key, {}).envelope.data.items
    theirs = row_of(rows, undone["change_id"])
    assert (theirs.proposer.kind, theirs.applier.kind, theirs.reviewed, theirs.undo_refused) == (
        "agent",
        "agent",
        False,
        "an_undo",
    )
    ours = row_of(rows, window_change)
    assert (ours.applier.kind, ours.undone, ours.undone_by) == ("window", True, undone["change_id"])


def test_an_agents_repeat_apply_answers_the_same_change_and_saves_once(rig: Rig) -> None:
    """S0317 verifier F3 (adopted as written): shared-layer §2.4's repeat rule through MCP: the agent's second
    `changes_apply` of the same plan answers the same change, `applied`, and the ledger holds the change once
    (INV-01)."""
    plan = data_of(rig.tool("transactions_add", **snack("2026-12-02")))
    first = data_of(rig.tool("changes_apply", **plan_args(plan)))
    after = ledger_bytes(rig.folder)
    second = data_of(rig.tool("changes_apply", **plan_args(plan)))
    assert (second["change_id"], second["status"]) == (first["change_id"], "applied")
    assert ledger_bytes(rig.folder) == after
    assert sum(d.count(PAYEE.encode()) for d in after.values()) == 1


def reopened(tmp_path: Path) -> main.UserContainer:
    """The same app folder and workspace opened again by a new container: a new session (the trim spares only this
    session's changes)."""
    args = main.parse_args(
        [
            "--app-local-data",
            str(tmp_path / "local"),
            "--app-cache",
            str(tmp_path / "cache"),
            "--workspace",
            str(tmp_path / "Demo"),
            "--engine-venv",
            str(ENGINE_VENV),
        ]
    )
    user = main.build_user_container(args, AppFolder.of(args.app_local_data), Logged(), "9.9.9-test")
    user.boot.start(user.jobs.start(hold_window=True))
    end = time.monotonic() + DEADLINE
    tick = threading.Event()
    while user.current_workspace().key is None and time.monotonic() < end:
        tick.wait(0.05)
    assert user.current_workspace().key is not None, user.boot.state()
    return user


@pytest.mark.op("changes.list")
@pytest.mark.op("changes.apply")
def test_an_agents_change_that_broke_a_reconciled_balance_outlives_the_trails_bound_until_a_person_looks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S0317 data-safety red team RT-1 (its `trim.py` shape; the orchestrator's call): with the bound at 3 changes, an
    agent's change that broke a reconciled balance, then three more agent changes; at the next session's first save
    the trim runs. The flagged change, not reviewed, stays listed and on the band's read, with every later change;
    Before S0317 it was deleted (gone from Activity and the band, its undo "not found"), its bytes still in the
    ledger. Stated: an AI's change that broke nothing may still be trimmed unreviewed (shared-layer §3.2)."""
    monkeypatch.setattr(
        main, "WorkspaceApplies", functools.partial(WorkspaceApplies, trail_policy=TrailPolicy(max_changes=3))
    )
    user = started(tmp_path, lambda root: root + OURS)
    try:
        assert user.agent_switch.turn(on=True)
        key = user.current_workspace().key
        assert key is not None
        agent = Agent(create_app(lambda: user, fresh_agents=True), client=CLIENT, key=a_key(user))
        plan = data_of(agent.call("transactions_add", {"workspace": key, **snack("2026-11-20")}))
        keys = [e["key"] for e in plan["new_errors"]]
        args = {"workspace": key, **plan_args(plan, acknowledged_error_keys=keys)}
        flagged = data_of(agent.call("changes_apply", args))["change_id"]
        later: list[str] = []
        for _ in range(3):
            call(user, "workspace.version", key, {})
            more = data_of(agent.call("transactions_add", {"workspace": key, **snack("2026-12-02")}))
            later.append(data_of(agent.call("changes_apply", {"workspace": key, **plan_args(more)}))["change_id"])
    finally:
        stopped(user)
    user = reopened(tmp_path)
    try:
        key = user.current_workspace().key
        assert key is not None
        mine = call(user, "transactions.add", key, snack("2026-12-03")).envelope.data
        saved = call(user, "changes.apply", key, {"plan_id": mine.plan_id, "preview_hash": mine.preview_hash})
        assert saved.envelope.data.status == "applied"  # this session's first save: the trim ran
        listed = [r.change.change_id for r in call(user, "changes.list", key, {}).envelope.data.items if r.change]
        assert set(listed) >= {flagged, *later}
        band = call(user, "changes.list", key, {"kind": "agent", "flagged": True, "reviewed": False}).envelope.data
        assert [r.change.change_id for r in band.items if r.change] == [flagged]
    finally:
        stopped(user)


@pytest.mark.op("changes.apply")
@pytest.mark.error_code("PLAN_EXPIRED")
def test_turning_agents_off_drops_their_plans_so_turned_on_again_an_older_plan_is_never_applied(rig: Rig) -> None:
    """S0317 security red team RT-4: a user who turns "Allow AI agents" off out of distrust drops what the agents had
    proposed; turned on again, the old plan's apply is `PLAN_EXPIRED` with nothing written. Before S0317 it applied."""
    before = ledger_bytes(rig.folder)
    plan = data_of(rig.tool("transactions_add", **snack("2026-12-02")))
    assert rig.user.agent_switch.turn(on=False)
    assert rig.user.agent_switch.turn(on=True)
    err = error_of(rig.tool("changes_apply", **plan_args(plan)))
    assert (err["code"], err["data_safe"]) == ("PLAN_EXPIRED", True)
    assert ledger_bytes(rig.folder) == before
    assert rig.records() == []
