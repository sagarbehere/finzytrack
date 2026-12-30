"""A re-sent plan the plan store no longer knows, answered from the activity trail (S1054, BL-1153; INV-22, INV-13).

Spec (the owner, 2026-12-29: "Look up; miss = can't tell (Rec.)"; `design/journal/S1054-plan-lookup.md`): when
`changes.apply` would answer `PLAN_UNKNOWN` (a re-send after a restart, or after the store's bounded memory forgot the
plan), the server looks the plan id up in the workspace's trail. Found (exactly one readable pending record naming the
id, with the same preview hash, for a caller the proposer rule admits) → that change's `{change_id, status}` by
`changes.get`'s rule, exact: `applied` only when the trail (or this run's memory) says applied. Not found → still
`PLAN_UNKNOWN` (`unknown`: the trail keeps only its newest changes, so a miss proves nothing). The cases the owner's
answer does not cover (another hash, two records, a caller the proposer rule refuses) keep today's `PLAN_UNKNOWN`.

Each case shows what the engine was asked to save (the only op that writes the ledger) and that the trail holds no
new record: the lookup is read-only. Must not pass: "applied" for a change not applied, "not applied" for a change
that left the trail, the change told to another AI app, or by another hash, or picked among two records.

The tests under "not found, or not told" are @regression-guard: they pass on the base by design (the base answers
`PLAN_UNKNOWN` to every re-sent unknown plan) and hold the refusals the lookup must keep. The tests under "found" and
the description's test fail on the base `cfaf3ba2`.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from app.changes.operations import APPLY
from app.domain.errors import DomainError
from app.main import REGISTRY
from app.mcp.jobs import MAX_DESCRIPTION, describe
from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.trail_files import TrailFiles
from app.platform.callers import Caller
from app.platform.errors import ErrorCode, outcome_of
from app.platform.plans import PlanPolicy, PlanStore
from app.platform.trail import ScannedChange, Unreadable
from app.workspaces.applies import Applied, ChangeMemory
from app.workspaces.writes import Previewed
from tests.workspaces.applies_support import AGENT, APP_KEY, OTHER_KEY, WINDOW, ApplyRig, uuid_like
from tests.workspaces.writes_support import SAVED, W1

pytestmark = [pytest.mark.inv("INV-22"), pytest.mark.op("changes.apply")]


@pytest.fixture
def rig(tmp_path: Path) -> Iterator[ApplyRig]:
    r = ApplyRig(tmp_path)
    yield r
    r.jobs.close()


def restart(rig: ApplyRig, *, policy: PlanPolicy | None = None) -> None:
    """The app starts again over the same trail: a new plan store, an empty memory of changes, a new session."""
    rig.plans = PlanStore(rig.clock, policy or PlanPolicy(ttl_seconds=15 * 60, max_plans=4))
    rig.services = dataclasses.replace(rig.services, plans=rig.plans, session="s2")
    rig.memory = ChangeMemory()
    rig.applies = dataclasses.replace(rig.applies, services=rig.services, memory=rig.memory)


def saved_plan(rig: ApplyRig, applier: Caller = WINDOW) -> tuple[Previewed, str]:
    p = rig.propose()
    rig.script_saved()
    first = rig.apply(p, applier=applier)
    assert isinstance(first, Applied), first
    assert first.status == "applied"
    return p, first.change_id


def unknown_plan(out: object) -> DomainError:
    assert isinstance(out, DomainError), out
    assert out.code == ErrorCode.PLAN_UNKNOWN
    assert outcome_of(out) == "unknown"
    return out


def nothing_new(rig: ApplyRig, saves: int, records: int = 1) -> None:
    assert rig.saves() == saves  # no second save
    assert len(rig.trail.pending) == records  # the lookup records nothing
    assert len(rig.trail.outcomes) <= records


# -- found: the change, exact --------------------------------------------------------------------------------------


def test_a_saved_plan_re_sent_after_a_restart_answers_its_change_applied(rig: ApplyRig) -> None:
    p, cid = saved_plan(rig)
    restart(rig)
    assert rig.apply(p) == Applied(cid, "applied")
    assert rig.apply(p) == Applied(cid, "applied")  # and again: the lookup is read-only
    nothing_new(rig, saves=1)


def test_a_saved_plan_re_sent_after_a_restart_is_found_in_the_real_trail_files(rig: ApplyRig, tmp_path: Path) -> None:
    app = tmp_path / "app-local-data"
    app.mkdir()
    rig.applies = dataclasses.replace(rig.applies, trail=TrailFiles(AppFolder.of(app)))
    p, cid = saved_plan(rig)
    restart(rig)
    assert rig.apply(p) == Applied(cid, "applied")
    assert rig.saves() == 1
    assert len(list((app / "local" / W1 / "activity").glob("*.pending.json"))) == 1


def test_a_plan_the_store_forgot_within_the_run_answers_its_change(rig: ApplyRig) -> None:
    """The store remembers `max_used` used ids; past them the plan is unknown to it, not to the trail."""
    rig.plans = PlanStore(rig.clock, PlanPolicy(ttl_seconds=15 * 60, max_plans=4, max_used=1))
    rig.services = dataclasses.replace(rig.services, plans=rig.plans)
    rig.applies = dataclasses.replace(rig.applies, services=rig.services)
    p, cid = saved_plan(rig)
    saved_plan(rig)  # a second plan used: the store forgets the first
    assert rig.plans.fate(W1, p.plan_id) == "unknown"
    assert rig.apply(p) == Applied(cid, "applied")
    nothing_new(rig, saves=2, records=2)


def test_a_plan_whose_save_said_not_saved_answers_not_applied_never_applied(rig: ApplyRig) -> None:
    p = rig.propose()
    rig.engine.scripted["save"].append({**SAVED, "outcome": "not_saved", "reason": "io_error"})
    refused = rig.apply(p)
    assert isinstance(refused, DomainError)
    assert refused.code == ErrorCode.CHANGE_NOT_SAVED
    ((cid, _),) = rig.trail.pending.items()
    restart(rig)
    assert rig.apply(p) == Applied(cid, "not_applied")
    nothing_new(rig, saves=1)


def test_a_plan_whose_save_could_not_tell_answers_unknown_never_applied(rig: ApplyRig) -> None:
    """A journal left open: the pending record alone, which reads `unknown` after a restart."""
    p = rig.propose()
    rig.engine.scripted["save"].append({**SAVED, "outcome": "not_saved", "reason": "io_error", "open_journal": True})
    refused = rig.apply(p)
    assert isinstance(refused, DomainError)
    assert refused.code == ErrorCode.WRITES_PAUSED
    ((cid, _),) = rig.trail.pending.items()
    assert rig.trail.outcomes == {}
    restart(rig)
    assert rig.apply(p) == Applied(cid, "unknown")
    nothing_new(rig, saves=1)


def test_an_ai_apps_plan_the_window_applied_is_told_to_that_app_after_a_restart(rig: ApplyRig) -> None:
    """The proposer rule reads the record's proposer: the app that proposed the plan is told its change."""
    p, cid = saved_plan(rig, applier=WINDOW)  # BINDING's proposer is AGENT
    assert rig.trail.pending[cid].proposer == AGENT
    restart(rig)
    assert rig.apply(p, applier=AGENT) == Applied(cid, "applied")
    assert rig.apply(p, applier=WINDOW) == Applied(cid, "applied")  # the window applies (and is told) any plan
    nothing_new(rig, saves=1)


def test_an_ai_apps_own_saved_plan_is_told_to_it_after_a_restart(rig: ApplyRig) -> None:
    p, cid = saved_plan(rig, applier=AGENT)
    restart(rig)
    assert rig.apply(p, applier=AGENT) == Applied(cid, "applied")
    nothing_new(rig, saves=1)


# -- not found, or not told: today's PLAN_UNKNOWN (unknown); @regression-guard -----------------------------------------


def test_a_miss_is_plan_unknown_even_for_a_plan_that_was_saved(rig: ApplyRig) -> None:
    """The owner's "miss = can't tell": the trail no longer holds the change (trimmed by an earlier run)."""
    p, cid = saved_plan(rig)
    del rig.trail.pending[cid]
    del rig.trail.outcomes[cid]
    restart(rig)
    unknown_plan(rig.apply(p))
    assert rig.saves() == 1


def test_an_id_no_plan_ever_had_is_plan_unknown(rig: ApplyRig) -> None:
    saved_plan(rig)
    restart(rig)
    unknown_plan(rig.applies.apply(W1, rig.ledger, "plan-never", "0" * 64, frozenset(), WINDOW))
    assert rig.saves() == 1


def test_an_id_that_only_looks_like_the_plans_is_a_miss(rig: ApplyRig) -> None:
    """Identity is the id exactly: another plan of the same run (the same uuid7 time prefix), sent with the saved
    plan's own hash, is never the saved plan."""
    p, _cid = saved_plan(rig)
    near = p.plan_id[:-1] + ("0" if p.plan_id[-1] != "0" else "1")
    restart(rig)
    unknown_plan(rig.applies.apply(W1, rig.ledger, near, p.preview_hash, frozenset(), WINDOW))
    unknown_plan(rig.applies.apply(W1, rig.ledger, p.plan_id.upper(), p.preview_hash, frozenset(), WINDOW))
    unknown_plan(rig.applies.apply(W1, rig.ledger, p.plan_id + " ", p.preview_hash, frozenset(), WINDOW))
    nothing_new(rig, saves=1)


def test_another_hash_is_never_told_the_change(rig: ApplyRig) -> None:
    """OP-1 (the owner's answer does not say): today's answer kept, nothing told of the change."""
    p, _cid = saved_plan(rig)
    restart(rig)
    unknown_plan(rig.apply(p, preview_hash="0" * 64))
    nothing_new(rig, saves=1)


@pytest.mark.parametrize(
    "other",
    [
        pytest.param(Caller("agent", "Claude Desktop", "conv-1", OTHER_KEY), id="another key, same name"),
        pytest.param(Caller("agent", "Claude Desktop", "conv-2", APP_KEY), id="same key, another thread"),
        pytest.param(Caller("agent", "Claude Desktop", "conv-1"), id="no key"),
        pytest.param(Caller("assistant", "Finzytrack", "conv-1"), id="the built-in assistant"),
    ],
)
def test_another_ai_caller_is_never_told_the_change(rig: ApplyRig, other: Caller) -> None:
    """OP-3: the proposer rule (S0286) on the record's proposer; a refused caller keeps today's answer."""
    p, _cid = saved_plan(rig, applier=AGENT)
    restart(rig)
    unknown_plan(rig.apply(p, applier=other))
    nothing_new(rig, saves=1)


def test_two_records_naming_the_plan_are_never_picked_between(rig: ApplyRig) -> None:
    """OP-2: one take per plan and unique ids make one record per plan; two (planted, copied) are not told."""
    p, cid = saved_plan(rig)
    twin = uuid_like(99)
    rig.trail.pending[twin] = dataclasses.replace(rig.trail.pending[cid], change_id=twin, seq=99)
    restart(rig)
    unknown_plan(rig.apply(p))
    assert rig.saves() == 1


def test_a_record_that_leaves_between_the_lookup_and_the_status_is_never_not_applied(
    rig: ApplyRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A trim or a set-aside between the scan and the status read: "no record" here proves nothing (the change was
    not issued in this run), so never `_answer`'s "not applied"."""
    p, cid = saved_plan(rig)
    restart(rig)
    real: Callable[..., Any] = rig.trail.scan

    def then_gone(workspace: str, keep: Callable[[ScannedChange], Any]) -> Any:
        out = real(workspace, keep)
        rig.trail.pending.pop(cid, None)
        rig.trail.outcomes.pop(cid, None)
        return out

    monkeypatch.setattr(rig.trail, "scan", then_gone)
    unknown_plan(rig.apply(p))
    assert rig.saves() == 1


def test_a_trail_that_cannot_be_read_is_plan_unknown(rig: ApplyRig, monkeypatch: pytest.MonkeyPatch) -> None:
    p, _cid = saved_plan(rig)
    restart(rig)

    def cannot_read(_workspace: str, _keep: Callable[[ScannedChange], Any]) -> Unreadable:
        return Unreadable(passing=True)

    monkeypatch.setattr(rig.trail, "scan", cannot_read)
    unknown_plan(rig.apply(p))
    assert rig.saves() == 1


# -- round 1 (verifier V1, V2; data-safety red team RT-1 to RT-3; the owner, 2026-12-29: "Can't tell for all (Rec.)")


def on_disk(rig: ApplyRig, tmp_path: Path) -> Path:
    """The rig over the real trail files; answers the workspace's activity folder."""
    app = tmp_path / "app-local-data"
    app.mkdir()
    rig.applies = dataclasses.replace(rig.applies, trail=TrailFiles(AppFolder.of(app)))
    return app / "local" / W1 / "activity"


def test_a_record_of_another_ledger_is_never_told(rig: ApplyRig) -> None:
    """RT-2: the workspace now opens another ledger (another lineage): its trail's record is not this ledger's
    change, so can't tell."""
    p, _cid = saved_plan(rig)
    restart(rig)
    rig.ledger = dataclasses.replace(rig.ledger, lineage="lin-other")
    unknown_plan(rig.apply(p))
    assert rig.saves() == 1


def test_a_record_of_another_workspace_is_never_told(rig: ApplyRig, tmp_path: Path) -> None:
    """RT-1: a trail folder copied under another workspace's key holds records naming the first workspace."""
    activity = on_disk(rig, tmp_path)
    p, _cid = saved_plan(rig)
    other = "00000000000000aa"
    copied = activity.parent.parent / other / "activity"
    copied.parent.mkdir()
    copied.mkdir()
    for f in activity.iterdir():
        (copied / f.name).write_bytes(f.read_bytes())
    restart(rig)
    unknown_plan(rig.applies.apply(other, rig.ledger, p.plan_id, p.preview_hash, frozenset(), WINDOW))
    assert rig.saves() == 1


def test_a_damaged_or_newer_record_beside_the_found_one_changes_nothing(rig: ApplyRig, tmp_path: Path) -> None:
    """RT-3: a damaged record and one of a newer format (whose plan id is not read) name no plan; the found change is
    told as it is."""
    activity = on_disk(rig, tmp_path)
    p, cid = saved_plan(rig)
    (activity / f"{uuid_like(77)}.pending.json").write_bytes(b"{not json")
    newer = json.loads((activity / f"{cid}.pending.json").read_text())
    newer.update(format=99, change_id=uuid_like(78), seq=78)
    (activity / f"{uuid_like(78)}.pending.json").write_text(json.dumps(newer))
    restart(rig)
    assert rig.apply(p) == Applied(cid, "applied")
    assert rig.saves() == 1


def test_a_newer_record_of_the_plan_is_a_miss(rig: ApplyRig, tmp_path: Path) -> None:
    activity = on_disk(rig, tmp_path)
    p, cid = saved_plan(rig)
    record = json.loads((activity / f"{cid}.pending.json").read_text())
    record["format"] = 99
    (activity / f"{cid}.pending.json").write_text(json.dumps(record))
    restart(rig)
    unknown_plan(rig.apply(p))


def test_a_keyless_record_is_never_told_to_an_ai_app(rig: ApplyRig, tmp_path: Path) -> None:
    """V1: a format-2 record (before AI app keys) holds no key, so no AI app is its proposer; the window is told."""
    activity = on_disk(rig, tmp_path)
    p, cid = saved_plan(rig, applier=AGENT)
    record = json.loads((activity / f"{cid}.pending.json").read_text())
    record["format"] = 2
    for who in ("proposer", "applier"):
        record[who].pop("key")
    (activity / f"{cid}.pending.json").write_text(json.dumps(record))
    restart(rig)
    unknown_plan(rig.apply(p, applier=AGENT))
    assert rig.apply(p, applier=WINDOW) == Applied(cid, "applied")


def test_a_record_set_aside_between_the_lookup_and_the_status_is_unknown(
    rig: ApplyRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """V2: a damaged record moved to the set-aside folder meanwhile: the status rule says `unknown` (it may have
    saved), never "not applied"."""
    p, cid = saved_plan(rig)
    restart(rig)
    real: Callable[..., Any] = rig.trail.scan

    def then_set_aside(workspace: str, keep: Callable[[ScannedChange], Any]) -> Any:
        out = real(workspace, keep)
        rig.trail.pending.pop(cid, None)
        rig.trail.outcomes.pop(cid, None)
        rig.trail.set_aside(workspace, (cid,))
        return out

    monkeypatch.setattr(rig.trail, "scan", then_set_aside)
    assert rig.apply(p) == Applied(cid, "unknown")
    assert rig.saves() == 1


def test_a_plan_the_store_knows_is_never_looked_up(rig: ApplyRig, monkeypatch: pytest.MonkeyPatch) -> None:
    """Must stay silent: a held, claimed, taken or let-go plan keeps its own rule; the trail is not scanned."""
    scans: list[str] = []
    real: Callable[..., Any] = rig.trail.scan

    def counted(workspace: str, keep: Callable[[ScannedChange], Any]) -> Any:
        scans.append(workspace)
        return real(workspace, keep)

    p, cid = saved_plan(rig)
    monkeypatch.setattr(rig.trail, "scan", counted)
    before = len(scans)  # numbering's own scan at the first save of the session ran before the patch
    assert rig.apply(p) == Applied(cid, "applied")  # taken: the repeat's rule
    q = rig.propose()
    rig.plans.workspace_closed()  # let go unconfirmed: PLAN_EXPIRED
    rig.plans.workspace_opened(W1)
    out = rig.apply(q)
    assert isinstance(out, DomainError)
    assert out.code == ErrorCode.PLAN_EXPIRED
    assert scans[before:] == []


# -- changes_apply's description (S1052 data-safety red team M-2) -------------------------------------------------


def test_the_description_says_to_propose_again_after_not_applied() -> None:
    """An AI app told `not_saved` re-sends the same plan; when that answers `not_applied` (the plan's claim is kept
    after a refusal in the save job), it proposes again instead of re-sending for ever."""
    words = APPLY.summary
    assert "never a new proposal" not in words
    assert "retry with the same plan_id; if that answers not_applied, propose again" in words
    assert len(describe(APPLY, REGISTRY.ops)) <= MAX_DESCRIPTION  # the tool's whole description, as sent
