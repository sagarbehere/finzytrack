"""The write contract's preview and confirm use cases (`app.workspaces.writes`; S0117; ADR-0008 steps 4-7, ADR-0014,
ADR-0063, ADR-0067; ARCHITECTURE.md §9.2 steps 3-4; `design/specs/engine-jobs.md` §6.1, §11; BL-0106), over the fake
engine port with a real scheduler. Each rule below is the owner's ownership rule of 2026-11-14 (the S0117 brief), and
each must-not-pass case shows that no `save` reached the engine (so no byte was written: the save is the only op that
writes a ledger file; the same cases on a real disk are `test_writes_end_to_end.py`):

1. a confirm writes exactly the files and bytes of one plan this app's preview prepared, held in the `PlanStore`;
2. a plan is bound to its workspace and ledger state; it expires, is used once, and a switch drops it;
3. the confirm carries the preview's hash; new errors need acknowledgements that cover exactly their keys, else
   `ACK_REQUIRED {error_keys}` and nothing is written; an accounting error never blocks;
5. never a file outside the plan or the ledger set, never an encrypted file;
6. until a mutator is promoted, its plans are confirmed only on test copies (`UNPROMOTED_MUTATOR_ON_REAL_LEDGER`),
   refusing by default.
Rule 4 (the gate's re-check) and rule 7 ("saved" only once durable) are the save's own (`app.platform.engine_jobs.
save`, S0063), which the confirm runs unchanged; a fault in each of the use case's own steps fails closed (INV-22).
Rules 1, 3 and 6 are INV-01's sidecar half: new errors written only on "Save anyway", and no unpromoted mutator on a
real ledger.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest

from app.accounts import checks
from app.changes import undo
from app.domain.errors import DomainError
from app.platform.engine import PreviewDelta, PreviewError, PreviewPad, PreviewSplice
from app.platform.engine_jobs.preview import NotPrepared
from app.platform.engine_jobs.queue import JobSpec
from app.platform.engine_jobs.save import NotDone, Saved
from app.platform.engine_jobs.scheduler import Done, EngineJobs, Failed, JobTicket, WorkResult
from app.platform.errors import (
    AckRequiredDetails,
    ContractStepDetails,
    EncryptedFileDetails,
    ErrorCode,
    MirrorUnavailableDetails,
    PadNotOfferedDetails,
    UnpromotedDetails,
    error,
)
from app.platform.plans import Binding, BrokenBalance, PlanId, PlannedFile, PlanPolicy, PlanStore, WritePlan
from app.transactions import add
from app.workspaces import writes
from app.workspaces.open_record import OpenedLedger
from app.workspaces.writes import (
    CopyMark,
    Guard,
    Previewed,
    WorkspacePreviews,
    WriteServices,
    WriteTarget,
    plan_problems,
    promotion_refusal,
    submit_confirm,
    submit_preview,
)
from tests.platform.fake_job_engine import FakeEngine, Gated
from tests.platform.test_rebuild_job import loaded

DEADLINE = 20.0
W1 = "k1"
T0 = datetime(2026, 11, 14, 10, 0, tzinfo=UTC)
MUTATOR = "test.edits"
SAVED: dict[str, object] = {
    "outcome": "saved",
    "reason": None,
    "path": None,
    "entry": None,
    "detail": None,
    "unchanged": False,
    "changed": None,
    "open_journal": False,
    "cause": None,
    "cause_path": None,
    "published": False,
}
KEY_A, KEY_B = "a" * 64, "b" * 64


class MovingClock:
    def __init__(self) -> None:
        self.at = T0

    def now(self) -> datetime:
        return self.at


class Ids:
    def __init__(self) -> None:
        self.n = 0

    def new_id(self) -> str:
        self.n += 1
        return f"plan-{self.n}"


IDENTITY = ("0b3d5c1e-2f4a-4c6b-8d7e-9f0a1b2c3d4e", "apfs", 1_731_580_000_000_000_000)


def mark(folder: Path) -> CopyMark:
    """A test copy's mark as the copy job records it: the folder's real path and its identity (here a fixed one: the
    engine is faked, so only the sidecar's handling of the value is tested)."""
    return CopyMark(os.path.realpath(folder), *IDENTITY)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def fingerprint(root: str, files: dict[str, str]) -> str:
    """The engine's encoding (`ledger_engine.kernel.ledger_set.encode`, v2) of a set of files at these hashes."""
    value = {
        "v": 2,
        "root": root,
        "files": [[p, ["sha256", h]] for p, h in files.items()],
        "globs": [],
        "documents": [],
        "document_files": [],
        "modules": [],
    }
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


class Rig:
    """A temp test copy with one ledger file, a booted scheduler over the fake engine, the services and a target."""

    def __init__(self, tmp: Path) -> None:
        self.folder = tmp / "copy"
        self.folder.mkdir()
        self.main = self.folder / "main.bean"
        self.before = "2026-01-01 open Assets:Cash\n"
        self.after = self.before + '2026-01-02 note Assets:Cash "s0117"\n'
        self.main.write_text(self.before)
        self.engine = FakeEngine(scripted={"preview": [], "save": [], "rebuild": []})
        self.jobs = EngineJobs(self.engine, wait_engine_lock=lambda: None)
        self.engine.spawned = self.jobs.engine_spawned
        self.engine.ended = self.jobs.engine_ended
        boot = self.jobs.start()
        assert isinstance(boot, JobTicket)
        assert boot.wait(DEADLINE) is not None
        self.jobs.workspace_opened(W1)
        self.clock = MovingClock()
        self.plans = PlanStore(self.clock, PlanPolicy(ttl_seconds=15 * 60, max_plans=4))
        self.generation = 3
        self.services = WriteServices(
            jobs=self.jobs,
            plans=self.plans,
            clock=self.clock,
            ids=Ids(),
            session="s1",
            published_generation=lambda _t: self.generation,
        )
        self.target = WriteTarget(
            workspace=W1,
            root=str(self.main),
            lineage="lin1",
            app_local_data=tmp / "app",
            app_cache=tmp / "cache",
            copy=mark(self.folder),
        )

    def answer(self, new_errors: tuple[str, ...] = (), **kw: object) -> dict[str, object]:
        path = str(self.main)
        out: dict[str, object] = {
            "outcome": "prepared",
            "files": [
                {
                    "path": path,
                    "pre": sha(self.before),
                    "post": sha(self.after),
                    "text": self.after,
                    "pre_size": len(self.before.encode()),
                    "splices": [],
                }
            ],
            "fingerprint": fingerprint(path, {path: sha(self.before)}),
            "new_errors": [
                {
                    "key": k,
                    "type": "ValidationError",
                    "message": "m",
                    "path": path,
                    "line": 2,
                    "account": None,
                    "date": None,
                    "balance": None,
                }
                for k in new_errors
            ],
            "errors": len(new_errors),
            "step": None,
            "reason": None,
            "path": None,
            "detail": None,
            "line": None,
            "stale": None,
            "net_effect": [],
            "entries": None,
            "later": [],
            "pads": [],  # protocol v7 (S2000)
        }
        return {**out, **kw}

    def preview(
        self, answer: dict[str, object] | None = None, target: WriteTarget | None = None, guard: Guard | None = None
    ) -> Previewed:
        self.engine.scripted["preview"].append(answer if answer is not None else self.answer())
        ticket = submit_preview(
            self.services, target or self.target, self.generation, MUTATOR, {"edits": []}, guard=guard
        )
        assert isinstance(ticket, JobTicket), ticket
        out = ticket.wait(DEADLINE)
        assert isinstance(out, Done), out
        assert isinstance(out.value, Previewed), out.value
        return out.value

    def confirm(
        self,
        p: Previewed,
        *,
        acks: frozenset[str] = frozenset(),
        target: WriteTarget | None = None,
        preview_hash: str | None = None,
    ) -> Saved | NotDone | Failed:
        out = submit_confirm(
            self.services, target or self.target, p.plan_id, preview_hash or p.preview_hash, acknowledged=acks
        )
        if isinstance(out, NotDone | Failed):
            return out
        done = out.wait(DEADLINE)
        assert done is not None
        if isinstance(done, Failed):
            return done
        assert isinstance(done, Done), done
        assert isinstance(done.value, Saved | NotDone), done.value
        return done.value

    def saves(self) -> int:
        return [op for _, op in self.engine.calls].count("save")

    def script_saved(self) -> None:
        self.engine.scripted["save"].append(Gated(SAVED))
        self.engine.scripted["rebuild"].append(loaded())


@pytest.fixture
def rig(tmp_path: Path) -> Iterator[Rig]:
    r = Rig(tmp_path)
    yield r
    r.jobs.close()


def code_of(value: object) -> str:
    assert isinstance(value, NotDone | Failed | NotPrepared), value
    return value.error.code


def details_of(value: object) -> object:
    assert isinstance(value, NotDone | Failed | NotPrepared), value
    return value.error.details


# -- the confirm that saves -------------------------------------------------------------------------------------------


def test_a_previewed_plan_is_confirmed_by_the_save_of_exactly_its_files_and_bytes(rig: Rig) -> None:
    p = rig.preview()
    rig.script_saved()
    assert rig.confirm(p) == Saved(published=False)
    sent = [params for _, op, params in rig.engine.params if op == "save"]
    assert len(sent) == 1
    assert sent[0]["changes"] == [{"path": str(rig.main), "pre": sha(rig.before), "post": rig.after}]
    assert sent[0]["fingerprint"] == fingerprint(str(rig.main), {str(rig.main): sha(rig.before)})
    assert (sent[0]["workspace_key"], sent[0]["root"], sent[0]["session"]) == (W1, str(rig.main), "s1")


def test_a_landed_confirm_queues_the_background_rebuild(rig: Rig) -> None:
    p = rig.preview()
    rig.script_saved()
    assert isinstance(rig.confirm(p), Saved)
    for _ in range(int(DEADLINE / 0.01)):
        if "rebuild" in [op for _, op in rig.engine.calls]:
            break
        rig.engine.release_ends()
        threading_pause()
    assert "rebuild" in [op for _, op in rig.engine.calls]


def test_the_preview_answers_its_plan_id_hash_files_and_new_errors(rig: Rig) -> None:
    p = rig.preview(rig.answer(new_errors=(KEY_A,)))
    assert p.plan_id == "plan-1"
    stored = rig.plans.find(W1, p.plan_id)
    assert isinstance(stored, WritePlan)
    assert stored.preview_hash == p.preview_hash
    assert stored.new_error_keys == (KEY_A,)
    assert [e.key for e in p.new_errors] == [KEY_A]
    assert stored.generation == rig.generation
    assert stored.files == (PlannedFile(str(rig.main), sha(rig.before), sha(rig.after), rig.after),)


def test_the_preview_answers_what_the_plan_does(rig: Rig) -> None:
    """Protocol v3 (S0235): the splices of each file, the net effect and the added entries reach `Previewed` as the
    engine answered them (BL-0400's `Proposal` reads them there)."""
    answer = rig.answer()
    files = cast("list[dict[str, object]]", answer["files"])
    at = len(rig.before)
    note = rig.after[at:]
    files[0]["splices"] = [{"start": at, "end": at, "old": "", "new": note, "at": at}]
    delta = {"account": "Assets:Cash", "commodity": "USD", "delta": "-1"}
    entry = {
        "change": "added",
        "key_digest": "d" * 64,
        "content_hash": None,
        "date": "2026-01-02",
        "flag": "!",
        "payee": "P",
        "narration": "N",
        "tags": [],
        "links": ["l"],
        "postings": [{"account": "Assets:Cash", "amount": None, "commodity": None}],
        "old": None,
    }
    p = rig.preview({**answer, "files": files, "net_effect": [delta], "entries": [entry]})
    assert p.splices == ((PreviewSplice(at, at, "", note, at),),)
    assert p.net_effect == (PreviewDelta("Assets:Cash", "USD", "-1"),)
    assert p.entries is not None
    assert [(e.flag, e.payee, e.links, e.content_hash) for e in p.entries] == [("!", "P", ("l",), None)]


def test_a_list_the_changes_record_could_not_hold_is_neither_kept_nor_shown_nor_bound(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Round 1, F5 (owner, 2026-12-08, policy 3: "the save never fails because of the list"): the list is kept only
    while the record the apply writes, measured at the propose (`app.workspaces.records`), fits; over it the plan, its
    hash and the answer carry no list, never a cut one."""
    from app.workspaces import records

    entry = {
        "change": "removed",
        "key_digest": "d" * 64,
        "content_hash": "c" * 64,
        "date": "2026-01-02",
        "flag": "*",
        "payee": "P",
        "narration": "N",
        "tags": [],
        "links": [],
        "postings": [{"account": "Assets:Cash", "amount": "1", "commodity": "USD"}],
        "old": None,
    }
    answer = {**rig.answer(), "entries": [entry, {**entry, "key_digest": "e" * 64}]}
    kept = rig.preview(answer)
    assert kept.entries is not None
    stored = rig.plans.find(W1, kept.plan_id)
    assert isinstance(stored, WritePlan)
    size = records.measured(stored, rig.target.lineage)
    monkeypatch.setattr(records, "MAX_RECORD_BYTES", size + records.APPLY_ROOM - 1)
    dropped = rig.preview(answer)
    assert dropped.entries is None
    plan = rig.plans.find(W1, dropped.plan_id)
    assert isinstance(plan, WritePlan)
    assert plan.binding.entries is None
    assert plan.preview_hash == dropped.preview_hash
    from app.platform.plans import preview_hash

    p = plan
    assert p.preview_hash == preview_hash(
        p.workspace, p.root, p.mutator, p.generation, p.fingerprint, p.files, p.new_error_keys, p.binding
    )
    assert plan.preview_hash != stored.preview_hash
    monkeypatch.setattr(records, "MAX_RECORD_BYTES", size + records.APPLY_ROOM)
    assert rig.preview(answer).entries is not None


def _refused_preview(rig: Rig, answer: dict[str, object]) -> object:
    rig.engine.scripted["preview"].append(answer)
    ticket = submit_preview(rig.services, rig.target, rig.generation, MUTATOR, {"edits": []})
    assert isinstance(ticket, JobTicket), ticket
    out = ticket.wait(DEADLINE)
    assert isinstance(out, Done), out
    return out.value


@pytest.mark.inv("INV-13")
@pytest.mark.inv("INV-22")
def test_s1060_a_change_whose_record_without_its_list_passes_the_budget_is_refused_at_the_preview(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S1060 (BL-1137; ADR-0072 amendment of 2026-12-27, T6, D1): the list is dropped first (S0268); a record that
    still passes `MAX_RECORD_BYTES` less `APPLY_ROOM` without it is refused here, `CHANGE_TOO_LARGE`, with no plan
    kept, so no review ends in a refusal at Save. At the budget exactly, the plan is kept with no list. Must not pass:
    a plan kept a byte over; one refused at the budget; a plan whose list alone made it too large refused."""
    from app.workspaces import records

    entry = {
        "change": "removed",
        "key_digest": "d" * 64,
        "content_hash": "c" * 64,
        "date": "2026-01-02",
        "flag": "*",
        "payee": "P",
        "narration": "N",
        "tags": [],
        "links": [],
        "postings": [{"account": "Assets:Cash", "amount": "1", "commodity": "USD"}],
        "old": None,
    }
    answer = {**rig.answer(), "entries": [entry]}
    kept = rig.preview(answer)
    stored = rig.plans.find(W1, kept.plan_id)
    assert isinstance(stored, WritePlan)
    bare = records.measured(
        dataclasses.replace(stored, binding=dataclasses.replace(stored.binding, entries=None)), "lin1"
    )
    held = len(rig.plans)

    monkeypatch.setattr(records, "MAX_RECORD_BYTES", bare + records.APPLY_ROOM - 1)
    out = _refused_preview(rig, answer)
    assert isinstance(out, NotPrepared), out
    assert out.error.code == ErrorCode.CHANGE_TOO_LARGE
    assert len(rig.plans) == held  # no plan kept: nothing can be applied from it
    assert rig.saves() == 0

    monkeypatch.setattr(records, "MAX_RECORD_BYTES", bare + records.APPLY_ROOM)
    at_the_budget = rig.preview(answer)
    assert at_the_budget.entries is None  # the list dropped, the change kept
    assert len(rig.plans) == held + 1


def test_s1060_a_change_with_no_list_is_measured_too(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    """A plan the engine gave no list (`entries` null) is measured as well: never kept unmeasured."""
    from app.workspaces import records

    kept = rig.preview()
    stored = rig.plans.find(W1, kept.plan_id)
    assert isinstance(stored, WritePlan)
    assert stored.binding.entries is None
    monkeypatch.setattr(records, "MAX_RECORD_BYTES", records.measured(stored, "lin1") + records.APPLY_ROOM - 1)
    out = _refused_preview(rig, rig.answer())
    assert isinstance(out, NotPrepared), out
    assert out.error.code == ErrorCode.CHANGE_TOO_LARGE


def test_new_errors_acknowledged_exactly_are_saved_anyway(rig: Rig) -> None:
    """ADR-0067: an accounting error never blocks; the user's Save anyway covers exactly the listed keys."""
    p = rig.preview(rig.answer(new_errors=(KEY_A, KEY_B)))
    rig.script_saved()
    assert rig.confirm(p, acks=frozenset({KEY_A, KEY_B})) == Saved(published=False)


def test_a_second_copy_of_one_error_key_is_acknowledged_by_that_key(rig: Rig) -> None:
    p = rig.preview(rig.answer(new_errors=(KEY_A, KEY_A)))
    rig.script_saved()
    assert rig.confirm(p, acks=frozenset({KEY_A})) == Saved(published=False)


# -- must not pass: nothing reaches the save --------------------------------------------------------------------------


def test_an_unknown_plan_is_plan_unknown(rig: Rig) -> None:
    """S0117 round 3 (verifier V-R3-5): an id this run never knew (a restart): an earlier confirm may have saved it."""
    p = rig.preview()
    gone = dataclasses.replace(p, plan_id="plan-99")
    assert code_of(rig.confirm(gone)) == ErrorCode.PLAN_UNKNOWN
    assert rig.saves() == 0


def test_an_expired_plan_is_plan_expired(rig: Rig) -> None:
    p = rig.preview()
    rig.clock.at = T0 + timedelta(minutes=15)
    rig.script_saved()
    assert code_of(rig.confirm(p)) == ErrorCode.PLAN_EXPIRED
    assert rig.saves() == 0


def test_a_plan_used_twice_is_refused_the_second_time_as_already_confirmed(rig: Rig) -> None:
    """S0117 round 1 (red team RT-F2): a retry after a lost answer, or a double click, is told the change was already
    confirmed, never "did not save" (which would invite making it twice)."""
    p = rig.preview()
    rig.script_saved()
    assert isinstance(rig.confirm(p), Saved)
    rig.script_saved()
    again = rig.confirm(p)
    assert code_of(again) == ErrorCode.PLAN_ALREADY_CONFIRMED
    assert rig.saves() == 1


def test_a_confirmed_plan_is_still_known_after_a_switch(rig: Rig) -> None:
    """A retry may come after the user switched away and back: the used ids survive the drop of the plans."""
    p = rig.preview()
    rig.script_saved()
    assert isinstance(rig.confirm(p), Saved)
    rig.plans.workspace_closed()
    rig.plans.workspace_opened(W1)
    assert code_of(rig.confirm(p)) == ErrorCode.PLAN_ALREADY_CONFIRMED


def test_a_plan_whose_save_was_refused_is_used_up_too(rig: Rig) -> None:
    """A confirm that reached the save uses its plan whatever the save answered: the ledger is planned again."""
    p = rig.preview()
    rig.engine.scripted["save"].append({**SAVED, "outcome": "refused", "reason": "ledger_changed", "unchanged": True})
    assert code_of(rig.confirm(p)) == ErrorCode.LEDGER_EXTERNALLY_CHANGED
    rig.script_saved()
    assert code_of(rig.confirm(p)) == ErrorCode.PLAN_ALREADY_CONFIRMED
    assert rig.saves() == 1


def test_two_confirms_of_one_plan_queued_together_save_once(rig: Rig) -> None:
    """Both pass the checks before the queue (the plan is still held while they wait behind other work); the first job
    to start takes the plan, the second finds it used."""
    p = rig.preview()
    busy = JobSpec(kind="bql", workspace=W1, waited_for=True, confirmed=False, owner="user")
    blocker = rig.jobs.submit(busy, lambda ctx: WorkResult(ctx.call("block", {})))
    assert isinstance(blocker, JobTicket)
    threading_wait(lambda: "block" in [op for _, op in rig.engine.calls])
    first = submit_confirm(rig.services, rig.target, p.plan_id, p.preview_hash, acknowledged=frozenset())
    second = submit_confirm(rig.services, rig.target, p.plan_id, p.preview_hash, acknowledged=frozenset())
    assert isinstance(first, JobTicket)
    assert isinstance(second, JobTicket)
    rig.script_saved()
    rig.engine.release()
    out1, out2 = first.wait(DEADLINE), second.wait(DEADLINE)
    assert isinstance(out1, Done)
    assert out1.value == Saved(published=False)
    assert isinstance(out2, Done)
    assert code_of(out2.value) == ErrorCode.PLAN_ALREADY_CONFIRMED  # S0117 round 1, red team RT-F2
    assert rig.saves() == 1


def test_a_confirm_the_queue_refuses_keeps_its_plan(rig: Rig) -> None:
    """The plan is taken only when its save job starts: a confirm the queue refuses (here the workspace is not open)
    leaves it for the user's Try again."""
    p = rig.preview()
    rig.jobs.workspace_closed()
    out = rig.confirm(p)
    assert code_of(out) == ErrorCode.WORKSPACE_NOT_OPEN
    assert rig.plans.find(W1, p.plan_id) is not None
    assert rig.saves() == 0


def test_a_plan_of_another_workspace_is_plan_expired(rig: Rig) -> None:
    p = rig.preview()
    other = dataclasses.replace(rig.target, workspace="k2")
    assert code_of(rig.confirm(p, target=other)) == ErrorCode.PLAN_EXPIRED
    assert rig.saves() == 0


def test_a_plan_of_another_root_is_plan_expired(rig: Rig) -> None:
    p = rig.preview()
    other = dataclasses.replace(rig.target, root=str(rig.folder / "other.bean"))
    assert code_of(rig.confirm(p, target=other)) == ErrorCode.PLAN_EXPIRED
    assert rig.saves() == 0


@pytest.mark.parametrize("switch", ["closed", "another_opened"])
def test_a_plan_dropped_by_a_switch_is_plan_expired(rig: Rig, switch: str) -> None:
    p = rig.preview()
    if switch == "closed":
        rig.plans.workspace_closed()
    else:
        rig.plans.workspace_opened("k2")
    assert code_of(rig.confirm(p)) == ErrorCode.PLAN_EXPIRED
    assert rig.saves() == 0


def test_a_wrong_preview_hash_is_preview_stale(rig: Rig) -> None:
    p = rig.preview()
    assert code_of(rig.confirm(p, preview_hash="0" * 64)) == ErrorCode.PREVIEW_STALE
    assert rig.saves() == 0
    rig.script_saved()
    assert isinstance(rig.confirm(p), Saved)  # a wrong hash did not use the plan up


def test_a_plan_made_on_another_generation_is_preview_stale(rig: Rig) -> None:
    """Rule 2: bound to the mirror generation it was made on, read again inside the save's job (one job at a time:
    no publish between that read and the save's gate)."""
    p = rig.preview()
    rig.generation = 4
    assert code_of(rig.confirm(p)) == ErrorCode.PREVIEW_STALE
    assert rig.saves() == 0


def no_generation(_t: WriteTarget) -> int | None:
    return None


def test_no_published_generation_at_the_confirm_is_preview_stale(rig: Rig) -> None:
    p = rig.preview()
    rig.services = dataclasses.replace(rig.services, published_generation=no_generation)
    assert code_of(rig.confirm(p)) == ErrorCode.PREVIEW_STALE
    assert rig.saves() == 0


@pytest.mark.parametrize(
    ("listed", "acks"),
    [
        pytest.param((KEY_A,), frozenset[str](), id="missing"),
        pytest.param((KEY_A, KEY_B), frozenset({KEY_A}), id="one missing"),
        pytest.param((KEY_A,), frozenset({KEY_A, KEY_B}), id="one added"),
        pytest.param((KEY_A,), frozenset({KEY_B}), id="different"),
    ],
)
def test_acknowledgements_that_miss_add_or_differ_are_ack_required(
    rig: Rig, listed: tuple[str, ...], acks: frozenset[str]
) -> None:
    p = rig.preview(rig.answer(new_errors=listed))
    out = rig.confirm(p, acks=acks)
    assert code_of(out) == ErrorCode.ACK_REQUIRED
    assert details_of(out) == AckRequiredDetails(error_keys=tuple(dict.fromkeys(listed)))
    assert rig.saves() == 0
    rig.script_saved()
    assert isinstance(rig.confirm(p, acks=frozenset(listed)), Saved)  # ACK_REQUIRED keeps the plan for Save anyway


def test_acknowledgements_where_none_is_listed_are_ack_unexpected(rig: Rig) -> None:
    """S0117 round 1 (verifier V2): refused, in words that do not say the change adds errors."""
    p = rig.preview()
    out = rig.confirm(p, acks=frozenset({KEY_A}))
    assert code_of(out) == ErrorCode.ACK_UNEXPECTED
    assert rig.saves() == 0
    rig.script_saved()
    assert isinstance(rig.confirm(p), Saved)


def test_an_unpromoted_mutators_save_is_confined_to_the_test_copys_recorded_folder(rig: Rig) -> None:
    """S0117 rounds 1 and 2 (owner, 2026-11-14: "Go with (2), fix it now", then "3"): the save request carries the
    mark as recorded, path and identity, for the engine's writer to check after the gate; nothing resolved here."""
    p = rig.preview()
    rig.script_saved()
    assert isinstance(rig.confirm(p), Saved)
    sent = [params for _, op, params in rig.engine.params if op == "save"]
    assert rig.target.copy is not None
    assert sent[0]["confine"] == {
        "path": rig.target.copy.path,
        "volume": IDENTITY[0],
        "fs_type": IDENTITY[1],
        "born": IDENTITY[2],
    }


def test_the_sidecar_never_resolves_the_copys_folder(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    """V-R2-1 / V-R2-2: the folder is never looked up by the sidecar (it would follow a link put in its place); only
    the plan's files are resolved, and never the mark's path."""
    asked: list[str] = []
    real = os.path.realpath

    def spy(path: object, *, strict: bool = False) -> str:
        asked.append(str(path))
        return real(str(path), strict=strict)

    p = rig.preview()
    rig.script_saved()
    monkeypatch.setattr(os.path, "realpath", spy)
    assert isinstance(rig.confirm(p), Saved)
    assert rig.target.copy is not None
    assert rig.target.copy.path not in asked
    assert asked == [str(rig.main)]


def test_s0281_v3_a_promoted_mutators_save_is_unconfined_only_on_a_workspace_with_no_mark(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S0281 round 1 (V1, V3, RT-F2): promotion lifts only the refusal on a workspace with no test-copy mark; on a
    test copy a promoted mutator's save is confined to the copy's folder as its mark recorded it, like any other's
    (S0117's RT-F1: else a link to a real ledger swapped into the copy is written through). Must not pass: the copy's
    save sent with no `confine`."""
    monkeypatch.setattr(writes, "PROMOTED", frozenset({MUTATOR}))
    for copy in (None, rig.target.copy):
        target = dataclasses.replace(rig.target, copy=copy)
        p = rig.preview(target=target)
        rig.script_saved()
        assert isinstance(rig.confirm(p, target=target), Saved)
    sent = [params for _, op, params in rig.engine.params if op == "save"]
    assert rig.target.copy is not None
    assert sent[0]["confine"] is None
    assert sent[1]["confine"] == {
        "path": rig.target.copy.path,
        "volume": IDENTITY[0],
        "fs_type": IDENTITY[1],
        "born": IDENTITY[2],
    }


def test_s0281_v1_a_promoted_mutators_plan_on_a_test_copy_with_a_file_outside_it_is_refused(
    rig: Rig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S0281 round 1 (V1): on a test copy the guard's early look holds every plan, promoted or not, to the copy's
    folder. Must not pass: a promoted plan writing outside the copy let through."""
    monkeypatch.setattr(writes, "PROMOTED", frozenset({MUTATOR}))
    elsewhere = dataclasses.replace(rig.target, copy=mark(tmp_path / "another"))
    (tmp_path / "another").mkdir()
    p = rig.preview(target=elsewhere)
    assert code_of(rig.confirm(p, target=elsewhere)) == ErrorCode.UNPROMOTED_MUTATOR_ON_REAL_LEDGER
    assert rig.saves() == 0


def test_every_file_of_the_plan_must_lie_in_the_copy(tmp_path: Path) -> None:
    """@regression-guard (the guard already checked every file; this kills the mutant that checks only the first).
    S0117 round 1 (verifier V4): a plan writing one file inside the copy and one of the real ledger outside it."""
    copy, real = tmp_path / "copy", tmp_path / "real"
    copy.mkdir()
    real.mkdir()
    (copy / "main.bean").write_text("x\n")
    (real / "accounts.bean").write_text("y\n")
    files = tuple(PlannedFile(str(p), "a" * 64, "b" * 64, "z\n") for p in (copy / "main.bean", real / "accounts.bean"))
    target = WriteTarget("k1", str(copy / "main.bean"), "lin1", tmp_path, tmp_path, mark(copy))
    out = promotion_refusal(make_plan(files=files), target)
    assert out is not None
    assert out.code == ErrorCode.UNPROMOTED_MUTATOR_ON_REAL_LEDGER


def test_a_real_workspace_with_an_unpromoted_mutator_is_refused_by_default(rig: Rig) -> None:
    """Rule 6, the guard's default: no test-copy mark (none exists before CAP-WS-TEST-COPY, M3) and a mutator that is
    not promoted (the test producer stands for the next one) refuse every confirm."""
    assert MUTATOR not in writes.PROMOTED
    real = dataclasses.replace(rig.target, copy=None)
    p = rig.preview(target=real)
    out = rig.confirm(p, target=real)
    assert code_of(out) == ErrorCode.UNPROMOTED_MUTATOR_ON_REAL_LEDGER
    assert details_of(out) == UnpromotedDetails(mutator=MUTATOR)
    assert rig.saves() == 0


@pytest.mark.inv("INV-13")
@pytest.mark.inv("INV-01")
def test_s2001_exactly_txn_add_data_undo_and_balance_add_are_promoted() -> None:
    """S0281 (W2e, BL-0454; ADR-0014 as amended on 2026-12-03; owner, 2026-12-09: "Promote (Recommended)") promoted
    `txn.add` and `data.undo`; S2001 (owner, 2026-12-17: "Clear balance.add now (Recommended)") promoted `balance.add`,
    and nothing else. Each is the product's own mutator id, the one its plans carry as `mutator` (the engine's
    producers by the same ids: `test_writes_end_to_end.py`, `test_the_shipped_engine_has_no_producer`). Must not pass:
    a fourth id, one missing, or a misspelled id the guard would never match (a promotion that promotes nothing)."""
    promoted = writes.PROMOTED
    assert promoted == frozenset({"txn.add", "data.undo", "balance.add"})
    assert promoted == frozenset({add.MUTATOR, undo.MUTATOR, checks.MUTATOR})


@pytest.mark.inv("INV-01")
@pytest.mark.parametrize("mutator", ["account.edit", "txn.batch", "balance.edit", "balance.delete", MUTATOR])
def test_s2001_every_other_mutator_is_still_refused_on_a_real_workspace(mutator: str) -> None:
    """S2001: the owner cleared `balance.add` only; the engine's other shipped producers (`account.edit`, `txn.batch`),
    the check's edit and delete (AC4b, not built) and the test producer stay refused on a workspace with no test-copy
    mark. Must not pass: promotion by prefix (`balance.`), or every mutator let through."""
    real = WriteTarget("k1", "/L/main.bean", "lin1", Path("/L"), Path("/L"), None)
    out = promotion_refusal(make_plan(mutator=mutator), real)
    assert out is not None
    assert out.code == ErrorCode.UNPROMOTED_MUTATOR_ON_REAL_LEDGER
    assert promotion_refusal(make_plan(mutator=checks.MUTATOR), real) is None


def test_the_guard_comes_before_the_acknowledgements(rig: Rig) -> None:
    """Never ask the user to Save anyway for a change that would be refused anyway."""
    real = dataclasses.replace(rig.target, copy=None)
    p = rig.preview(rig.answer(new_errors=(KEY_A,)), target=real)
    assert code_of(rig.confirm(p, target=real)) == ErrorCode.UNPROMOTED_MUTATOR_ON_REAL_LEDGER


def test_a_promoted_mutator_is_confirmed_on_a_real_workspace(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(writes, "PROMOTED", frozenset({MUTATOR}))
    real = dataclasses.replace(rig.target, copy=None)
    p = rig.preview(target=real)
    rig.script_saved()
    assert isinstance(rig.confirm(p, target=real), Saved)


def test_a_test_copy_whose_file_lies_outside_its_folder_is_refused(rig: Rig, tmp_path: Path) -> None:
    elsewhere = dataclasses.replace(rig.target, copy=mark(tmp_path / "another"))
    (tmp_path / "another").mkdir()
    p = rig.preview(target=elsewhere)
    assert code_of(rig.confirm(p, target=elsewhere)) == ErrorCode.UNPROMOTED_MUTATOR_ON_REAL_LEDGER
    assert rig.saves() == 0


def test_a_test_copy_file_that_links_out_of_its_folder_is_refused(rig: Rig, tmp_path: Path) -> None:
    """The save writes a linked file at its real path (ADR-0008 step 5): a link in the copy to a real ledger would
    write the real ledger."""
    real = tmp_path / "real"
    real.mkdir()
    (real / "main.bean").write_text(rig.before)
    rig.main.unlink()
    rig.main.symlink_to(real / "main.bean")
    p = rig.preview()
    assert code_of(rig.confirm(p)) == ErrorCode.UNPROMOTED_MUTATOR_ON_REAL_LEDGER
    assert rig.saves() == 0
    assert (real / "main.bean").read_text() == rig.before


def test_a_mark_whose_path_is_a_link_to_the_copy_is_not_followed(rig: Rig, tmp_path: Path) -> None:
    """S0117 round 2 (V-R2-1, RT2-F1; inverts round 1's test, which pinned the hole): the mark's path is taken as
    recorded, never resolved; a mark naming a link is not the copy's folder, so the guard refuses (the copy job records
    the real path)."""
    link = tmp_path / "copy-link"
    link.symlink_to(rig.folder)
    p = rig.preview()
    target = dataclasses.replace(rig.target, copy=CopyMark(str(link), *IDENTITY))
    assert code_of(rig.confirm(p, target=target)) == ErrorCode.UNPROMOTED_MUTATOR_ON_REAL_LEDGER
    assert rig.saves() == 0


def test_a_folder_beside_the_copy_whose_name_starts_with_it_is_outside(tmp_path: Path) -> None:
    """`/x/copy-2/main.bean` is not inside `/x/copy` (a prefix of the text is not a parent folder)."""
    (tmp_path / "copy").mkdir()
    (tmp_path / "copy-2").mkdir()
    (tmp_path / "copy-2" / "main.bean").write_text("x")  # it resolves: only the folder test can refuse it
    target = WriteTarget("k1", "/r", "lin1", tmp_path, tmp_path, mark(tmp_path / "copy"))
    f = PlannedFile(str(tmp_path / "copy-2" / "main.bean"), "a" * 64, "b" * 64, "x")
    p = make_plan(files=(f,))
    assert promotion_refusal(p, target) is not None


def test_a_resolution_that_fails_refuses(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """INV-22: a guard that cannot decide refuses."""
    (tmp_path / "main.bean").write_text("x")
    target = WriteTarget("k1", "/r", "lin1", tmp_path, tmp_path, mark(tmp_path))
    p = make_plan(files=(PlannedFile(str(tmp_path / "main.bean"), "a" * 64, "b" * 64, "x"),))
    assert promotion_refusal(p, target) is None

    def broken(path: object, *, strict: bool = False) -> str:
        raise OSError(5, "I/O error")

    monkeypatch.setattr(os.path, "realpath", broken)
    assert promotion_refusal(p, target) is not None


# -- rule 5: the plan's own files ------------------------------------------------------------------------------------


def make_plan(**kw: object) -> WritePlan:
    from app.platform.plans import PlanId, new_plan

    path = "/L/main.bean"
    fields: dict[str, object] = {
        "plan_id": PlanId("p1"),
        "workspace": W1,
        "root": path,
        "mutator": MUTATOR,
        "generation": 3,
        "fingerprint": fingerprint(path, {path: "a" * 64}),
        "files": (PlannedFile(path, "a" * 64, sha("x"), "x"),),
        "new_error_keys": (),
        "made_at": T0,
    }
    fields.update(kw)
    return new_plan(**fields)  # pyright: ignore[reportArgumentType]


def test_a_plan_whose_texts_are_the_checked_ones_passes() -> None:
    assert plan_problems(make_plan()) is None


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(
            {"files": (PlannedFile("/L/main.bean", "a" * 64, sha("y"), "x"),)}, id="a text not the checked one"
        ),
        pytest.param(
            {"files": (PlannedFile("/L/main.bean", "a" * 64, sha("x"), "x"), PlannedFile("/L/b", "a" * 64, "0", "y"))},
            id="the second text not the checked one",
        ),
        pytest.param({"files": ()}, id="no file"),
    ],
)
def test_a_plan_whose_texts_are_not_the_checked_ones_is_refused(change: dict[str, object]) -> None:
    out = plan_problems(make_plan(**change))
    assert out is not None
    assert (out.code, out.details) == (ErrorCode.WRITE_REFUSED_CHECK_FAILED, ContractStepDetails("files"))


@pytest.mark.parametrize("name", ["main.bean.gpg", "main.bean.GPG", "main.asc", "x.Asc"])
def test_a_plan_that_writes_an_encrypted_file_is_refused(name: str) -> None:
    path = f"/L/{name}"
    p = make_plan(fingerprint=fingerprint(path, {path: "a" * 64}), files=(PlannedFile(path, "a" * 64, sha("x"), "x"),))
    out = plan_problems(p)
    assert out is not None
    assert (out.code, out.details) == (ErrorCode.ENCRYPTED_FILE_NOT_EDITABLE, EncryptedFileDetails(path))


def test_a_plan_with_a_changed_text_in_the_store_is_refused_before_the_save(rig: Rig) -> None:
    """Defence in depth: whatever put it in the store, a confirm checks the plan's texts again (the save receives only
    the text, never the hash the preview checked)."""
    p = rig.preview()
    stored = rig.plans.take(W1, p.plan_id)
    assert stored is not None
    bad = dataclasses.replace(stored, files=(dataclasses.replace(stored.files[0], text="; other\n"),))
    rig.plans.add(bad)
    assert code_of(rig.confirm(p)) == ErrorCode.WRITE_REFUSED_CHECK_FAILED
    assert rig.saves() == 0


def test_a_preview_whose_answer_breaks_rule_5_is_not_stored(rig: Rig) -> None:
    path = str(rig.main)
    files = [
        {
            "path": path,
            "pre": sha(rig.before),
            "post": sha(rig.after),
            "text": rig.after + "; not checked\n",
            "pre_size": len(rig.before),
            "splices": list[object](),
        }
    ]
    rig.engine.scripted["preview"].append(rig.answer(files=files))
    ticket = submit_preview(rig.services, rig.target, rig.generation, MUTATOR, {"edits": []})
    assert isinstance(ticket, JobTicket)
    out = ticket.wait(DEADLINE)
    assert isinstance(out, Done)
    assert code_of(out.value) == ErrorCode.WRITE_REFUSED_CHECK_FAILED
    assert len(rig.plans) == 0


# -- INV-22: a fault in each step of the use cases fails closed -------------------------------------------------------


class Broken(Exception):
    pass


def boom(*_a: object, **_k: object) -> Any:
    raise Broken


def test_a_fault_storing_the_plan_ends_the_preview_internal_with_no_plan(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig.engine.scripted["preview"].append(rig.answer())
    monkeypatch.setattr(rig.plans, "add", boom)
    ticket = submit_preview(rig.services, rig.target, rig.generation, MUTATOR, {"edits": []})
    assert isinstance(ticket, JobTicket)
    out = ticket.wait(DEADLINE)
    assert isinstance(out, Failed)
    assert out.error.code == ErrorCode.INTERNAL


def test_a_fault_making_the_plan_id_ends_the_preview_internal(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    rig.engine.scripted["preview"].append(rig.answer())
    monkeypatch.setattr(rig.services.ids, "new_id", boom)
    ticket = submit_preview(rig.services, rig.target, rig.generation, MUTATOR, {"edits": []})
    assert isinstance(ticket, JobTicket)
    out = ticket.wait(DEADLINE)
    assert isinstance(out, Failed)
    assert len(rig.plans) == 0


@pytest.mark.parametrize("step", ["find", "plan_problems", "promotion_refusal"])
def test_a_fault_before_the_queue_raises_and_queues_no_save(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    """The edge answers an exception `INTERNAL` (ARCHITECTURE §6.3); no save job was queued."""
    p = rig.preview()
    if step == "find":
        monkeypatch.setattr(rig.plans, "find", boom)
    else:
        monkeypatch.setattr(writes, step, boom)
    with pytest.raises(Broken):
        submit_confirm(rig.services, rig.target, p.plan_id, p.preview_hash, acknowledged=frozenset())
    assert rig.saves() == 0


@pytest.mark.parametrize("step", ["take", "published_generation"])
def test_a_fault_inside_the_confirms_job_before_the_save_is_internal_and_saves_nothing(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    p = rig.preview()
    if step == "take":
        monkeypatch.setattr(rig.plans, "take", boom)
    else:
        rig.services = dataclasses.replace(rig.services, published_generation=boom)
    out = rig.confirm(p)
    assert code_of(out) == ErrorCode.INTERNAL
    assert rig.saves() == 0


# -- helpers ----------------------------------------------------------------------------------------------------------


def threading_pause() -> None:
    import threading

    threading.Event().wait(0.01)


def threading_wait(cond: Any) -> None:
    for _ in range(int(DEADLINE / 0.01)):
        if cond():
            return
        threading_pause()
    assert cond()


def test_a_file_the_save_creates_in_the_copy_is_judged_by_its_folder(tmp_path: Path) -> None:
    """S0117 round 4 (red team overflow): a created file (and a folder made for it) does not exist yet; the guard
    judges it by the real path of its deepest existing folder, so a new file in the copy passes and one whose folder
    leads out of it does not."""
    copy, real = tmp_path / "copy", tmp_path / "real"
    copy.mkdir()
    real.mkdir()
    (copy / "out").symlink_to(real)
    target = WriteTarget("k1", str(copy / "main.bean"), "lin1", tmp_path, tmp_path, mark(copy))

    def created(*parts: str) -> WritePlan:
        return make_plan(files=(PlannedFile(str(copy.joinpath(*parts)), "a" * 64, "b" * 64, "x"),))

    assert promotion_refusal(created("prices.bean"), target) is None
    assert promotion_refusal(created("y2026", "prices.bean"), target) is None
    assert promotion_refusal(created("out", "prices.bean"), target) is not None


# -- S0120: a file of any size; the plan store's byte budget; the large-file tip ---------------------------------------


def test_a_plan_let_go_for_the_byte_budget_answers_plan_expired_and_writes_nothing(tmp_path: Path) -> None:
    """S0120 (INV-10; ADR-0008 amendment of 2026-11-15). Must not pass: a confirm of a plan the store let go for its
    byte budget reaches the save. The newest plan, alone over the budget, is kept and confirmed."""
    rig = Rig(tmp_path)
    try:
        rig.plans = PlanStore(rig.clock, PlanPolicy(max_text_bytes=len(rig.after.encode()) + 1))
        rig.services = dataclasses.replace(rig.services, plans=rig.plans)
        first = rig.preview()
        second = rig.preview()
        rig.script_saved()
        assert code_of(rig.confirm(first)) == ErrorCode.PLAN_EXPIRED
        assert rig.saves() == 0
        assert rig.confirm(second) == Saved(published=False)
        assert rig.saves() == 1
    finally:
        rig.jobs.close()


def large_answer(rig: Rig, pre_size: int, text: str) -> dict[str, object]:
    path = str(rig.main)
    f = {
        "path": path,
        "pre": sha(rig.before),
        "post": sha(text),
        "text": text,
        "pre_size": pre_size,
        "splices": list[object](),
    }
    return rig.answer(files=[f])


@pytest.mark.parametrize(
    ("pre_size", "grow", "listed"),
    [
        pytest.param(15_000_000, 0, False, id="at the threshold"),
        pytest.param(15_000_001, 0, True, id="the file now over it"),
        pytest.param(10, 15_000_001, True, id="the candidate over it"),
    ],
)
def test_a_plan_that_changes_a_file_over_15_mb_lists_it_for_the_tip(
    rig: Rig, pre_size: int, grow: int, listed: bool
) -> None:
    """S0120: the tip's list. Must not pass: a file over the threshold, by its bytes now or the candidate's, missing
    from `large_files`, or a file at it listed. The plan is kept and confirmed like any other."""
    text = rig.after + ";" * grow
    p = rig.preview(large_answer(rig, pre_size, text))
    assert p.large_files == ((str(rig.main),) if listed else ())
    rig.script_saved()
    assert rig.confirm(p) == Saved(published=False)


def test_the_tip_names_each_large_file_and_says_to_split_it_with_include() -> None:
    """S0120: the preview's tip (`msg:preview.large_file`, `msg:preview.large_files`); no large file, no tip."""
    from app.platform.engine_jobs.save_text import large_file_tip

    assert large_file_tip(()) is None
    one = large_file_tip(("/L/main.bean",))
    assert one is not None
    assert "/L/main.bean" in one
    assert "15 MB" in one
    assert "include" in one
    several = large_file_tip(("/L/a.bean", "/L/b.bean"))
    assert several is not None
    assert "/L/a.bean" in several
    assert "/L/b.bean" in several


# -- S0131 (BL-0295): the guard's "inside the copy" as each OS spells paths -------------------------------------------


@pytest.mark.parametrize(
    ("platform", "folder", "path", "inside"),
    [
        ("darwin", "/c", "/c/main.bean", True),
        ("darwin", "/c", "/c", True),
        ("darwin", "/c", "/cx/main.bean", False),  # a name that only starts like the folder's
        ("darwin", "/c", "/C/main.bean", False),  # another spelling: refused, never folded
        ("darwin", "/c", "/main.bean", False),
        ("win32", "C:\\c", "C:\\c\\main.bean", True),
        ("win32", "C:\\c", "C:\\c", True),
        ("win32", "C:\\", "C:\\main.bean", False),  # a root is never a copy's folder (round 2; the engine refuses one)
        ("win32", "\\\\nas\\s\\c", "\\\\nas\\s\\c\\y2026\\main.bean", True),
        ("win32", "C:\\c", "C:\\cx\\main.bean", False),
        ("win32", "C:\\c", "C:\\C\\main.bean", False),  # another spelling of the folder: refused (fail closed)
        ("win32", "C:\\c", "D:\\c\\main.bean", False),
        ("win32", "C:\\c", "C:/c/main.bean", True),  # `/` separates names on Windows, as the engine splits (round 2)
        ("win32", "\\\\?\\C:\\c", "C:\\c\\main.bean", True),  # the long-path prefix is a spelling (round 2; V2)
        ("win32", "C:\\c", "c:\\c\\main.bean", True),  # the root without case, as the engine compares it
        # S0131 round 2 (fresh verifier R2-1, class a): incomplete roots and device paths are never a copy's folder
        ("win32", "\\\\?\\C:", "\\\\?\\C:\\real\\main.bean", False),
        ("win32", "\\\\?\\", "\\\\?\\C:\\real\\main.bean", False),
        ("win32", "\\\\?\\UNC", "\\\\?\\UNC\\nas\\s\\x.bean", False),
        ("win32", "\\\\nas", "\\\\nas\\s\\x.bean", False),
        ("win32", "\\\\nas\\s", "\\\\nas\\s\\x.bean", False),  # a share is a root
        ("win32", "\\\\.\\C:\\c", "\\\\.\\C:\\c\\x.bean", False),
        ("win32", "C:\\c", "C:\\main.bean", False),
        # S0131 round 1 (verifier V1, class a): a recorded folder that is not an absolute path is never a copy's
        ("win32", "", "\\\\nas\\s\\x.bean", False),
        ("win32", "\\", "\\\\nas\\s\\x.bean", False),
        ("win32", "C:", "C:\\real\\main.bean", False),
        ("win32", "c", "c\\main.bean", False),
        ("darwin", "", "/real/main.bean", False),
        ("darwin", "c", "c/main.bean", False),
        # S0161 (M1b security red team F1, class c): a `..` name is never inside, as on Windows (`windows_paths.split`
        # takes none); `_where_written` keeps one below a folder that does not exist yet, so the path leaves the copy
        ("darwin", "/c", "/c/new/../../etc/main.bean", False),
        ("darwin", "/c", "/c/sub/../main.bean", False),
        ("darwin", "/c/..", "/c/main.bean", False),
        ("win32", "C:\\c", "C:\\c\\new\\..\\..\\etc\\main.bean", False),
    ],
)
def test_inside_the_copy_is_judged_as_each_os_spells_paths(platform: str, folder: str, path: str, inside: bool) -> None:
    """Rule 6's look (INV-22): a file is inside the copy's recorded folder only when its real path is that folder or
    lies below it. On Windows by the engine's rule (S0131 round 2): the root without case, the long-path prefix and `/`
    as spellings of one place, every name exactly; on macOS and Linux component by component. Must not pass: on
    Windows every file judged outside (the POSIX rule there, BL-0295's base), a prefix of a name taken as a folder, a
    name in another case folded into the folder's, or an incomplete root, a root or a malformed path taken as a copy."""
    assert writes.is_inside(folder, path, platform) is inside


# -- S0236: a propose's preview for the open workspace's container (`WorkspacePreviews`) -------------------------------


def previews(rig: Rig) -> WorkspacePreviews:
    return WorkspacePreviews(rig.services, rig.target.app_local_data, rig.target.app_cache)


def test_the_workspace_previews_plan_on_the_open_ledger_and_answer_the_kept_plan(rig: Rig) -> None:
    rig.engine.scripted["preview"].append(rig.answer())
    kept = previews(rig).preview(W1, OpenedLedger(str(rig.main), "lin1"), 7, MUTATOR, {"edits": []})
    assert isinstance(kept, Previewed), kept
    assert rig.plans.find(W1, kept.plan_id) is not None
    [(_, op, params)] = [p for p in rig.engine.params if p[1] == "preview"]
    assert (op, params["root"], params["lineage"], params["generation"], params["mutator"]) == (
        "preview",
        str(rig.main),
        "lin1",
        7,
        MUTATOR,
    )
    assert kept.expires_at == rig.plans.expires_at(cast("WritePlan", rig.plans.find(W1, kept.plan_id)))


def test_the_workspace_previews_answer_a_refusal_as_its_error(rig: Rig) -> None:
    rig.engine.scripted["preview"].append(
        rig.answer(outcome="stale", files=[], fingerprint=None, errors=0, stale="unpublished")
    )
    refused = previews(rig).preview(W1, OpenedLedger(str(rig.main), "lin1"), 7, MUTATOR, {"edits": []})
    assert isinstance(refused, DomainError)
    assert refused.code == ErrorCode.WORKSPACE_NOT_READY
    assert len(rig.plans) == 0


def test_the_workspace_previews_refuse_an_open_without_a_lineage_and_queue_nothing(rig: Rig) -> None:
    refused = previews(rig).preview(W1, OpenedLedger(str(rig.main), None), 7, MUTATOR, {"edits": []})
    assert isinstance(refused, DomainError)
    assert refused.code == ErrorCode.INTERNAL
    assert "preview" not in [op for _, op in rig.engine.calls]


class RecordingLock:
    """A lock that records how each acquire asked (S0236 round 2, R2-2: the AI slot is taken without waiting)."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.asked: list[dict[str, object]] = []

    def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
        self.asked.append({"blocking": blocking} if timeout == -1 else {"blocking": blocking, "timeout": timeout})
        return self.lock.acquire(blocking, timeout)

    def release(self) -> None:
        self.lock.release()


def test_an_ai_preview_while_another_runs_is_busy_at_once_and_the_window_still_previews(rig: Rig) -> None:
    """S0236 round 1 (SR-F1; shared-layer §4.2): at most one AI preview is queued or running, so the window's jobs wait
    behind at most one; another AI preview answers `BUSY` with nothing queued, the window's own preview is not limited,
    and the slot is free again once the AI preview ends."""
    slot = RecordingLock()
    p = dataclasses.replace(previews(rig), ai_slot=cast("threading.Lock", slot))
    ledger = OpenedLedger(str(rig.main), "lin1")
    assert p.ai_slot.acquire(blocking=False)  # an AI preview is running
    busy = p.preview(W1, ledger, 7, MUTATOR, {"edits": []}, ai=True)
    assert slot.asked[-1] == {"blocking": False}  # at once: the slot is never waited for (round 2, R2-2)
    assert isinstance(busy, DomainError)
    assert busy.code == ErrorCode.BUSY
    assert "preview" not in [op for _, op in rig.engine.calls]  # nothing queued
    rig.engine.scripted["preview"].append(rig.answer())
    assert isinstance(p.preview(W1, ledger, 7, MUTATOR, {"edits": []}), Previewed)  # the window is not limited
    p.ai_slot.release()
    rig.engine.scripted["preview"].append(rig.answer())
    assert isinstance(p.preview(W1, ledger, 7, MUTATOR, {"edits": []}, ai=True), Previewed)
    assert p.ai_slot.acquire(blocking=False)  # released after the AI preview ended
    p.ai_slot.release()


def test_an_ai_preview_that_raises_frees_the_slot(rig: Rig) -> None:
    p = previews(rig)
    ledger = OpenedLedger(str(rig.main), "lin1")
    bad = dataclasses.replace(p, services=dataclasses.replace(p.services, jobs=cast("EngineJobs", None)))
    with pytest.raises(AttributeError):
        bad.preview(W1, ledger, 7, MUTATOR, {"edits": []}, ai=True)
    assert bad.ai_slot.acquire(blocking=False)


def test_an_ai_undo_preview_the_engine_refuses_as_a_bad_request_frees_the_slot(rig: Rig) -> None:
    """S0267 round 1, V4 (the brief's Neighbours, "after an internal error"): the engine answers `bad_request` to an
    agent's `data.undo` preview (our own request: `INTERNAL`, no plan kept), and the agent's next propose is planned,
    never `BUSY`: the one AI preview slot was released."""
    p = previews(rig)
    ledger = OpenedLedger(str(rig.main), "lin1")
    refused = rig.answer(
        outcome="refused", files=[], fingerprint=None, errors=0, step="plan", reason="bad_request", detail="x"
    )
    rig.engine.scripted["preview"].append(refused)
    first = p.preview(W1, ledger, 7, "data.undo", {"change": {}, "later": []}, ai=True)
    assert isinstance(first, DomainError)
    assert first.code == ErrorCode.INTERNAL
    assert len(rig.plans) == 0
    rig.engine.scripted["preview"].append(rig.answer())
    assert isinstance(p.preview(W1, ledger, 7, "data.undo", {"change": {}, "later": []}, ai=True), Previewed)


def test_the_confirms_checks_take_an_undo_plan_as_any_plan(rig: Rig) -> None:
    """S0276 (BL-0453): rule 8 (`UNDO_APPLY_NOT_YET`) is gone; an undo's plan passes the confirm's checks as any plan
    and its save runs (`changes.apply` records its `undoes`, `test_applies.py`)."""
    rig.engine.scripted["preview"].append(rig.answer())
    binding = Binding(op="changes.propose_undo@1", summary="Undo 1 change.", undoes=("c-0",))
    ticket = submit_preview(rig.services, rig.target, rig.generation, MUTATOR, {"edits": []}, binding)
    assert isinstance(ticket, JobTicket)
    done = ticket.wait(DEADLINE)
    assert isinstance(done, Done)
    assert isinstance(done.value, Previewed)
    rig.script_saved()
    assert isinstance(rig.confirm(done.value), Saved)
    assert rig.saves() == 1


# -- S0239: the reconciled-balance guard runs before the plan is kept --------------------------------------------------

BREAK = BrokenBalance(KEY_A, "Assets:Cash", "2024-01-10", "USD", "-14.50", "-19.50", "-5.00")


def test_the_guards_list_is_bound_in_the_kept_plan(rig: Rig) -> None:
    """The guard is asked with the engine's new errors; its list is the plan's (`Binding.breaks_reconciled`, in the
    preview hash) and `Previewed`'s."""
    asked: list[tuple[PreviewError, ...]] = []

    def guard(errors: tuple[PreviewError, ...]) -> tuple[BrokenBalance, ...]:
        asked.append(errors)
        return (BREAK,)

    p = rig.preview(rig.answer(new_errors=(KEY_A,)), guard=guard)
    assert [[e.key for e in a] for a in asked] == [[KEY_A]]
    stored = rig.plans.find(W1, p.plan_id)
    assert isinstance(stored, WritePlan)
    assert stored.binding.breaks_reconciled == (BREAK,)
    assert p.breaks_reconciled == (BREAK,)
    unguarded = rig.preview(rig.answer(new_errors=(KEY_A,)), guard=lambda _e: ())
    assert unguarded.preview_hash != p.preview_hash  # must pass: the list is bound


def test_a_guard_that_cannot_tell_keeps_no_plan(rig: Rig) -> None:
    """A baseline the guard cannot read refuses the preview with the guard's error; nothing is kept (INV-22)."""
    refused = error(ErrorCode.MIRROR_UNAVAILABLE, MirrorUnavailableDetails("busy"))
    rig.engine.scripted["preview"].append(rig.answer(new_errors=(KEY_A,)))
    ticket = submit_preview(rig.services, rig.target, rig.generation, MUTATOR, {"edits": []}, guard=lambda _e: refused)
    assert isinstance(ticket, JobTicket), ticket
    out = ticket.wait(DEADLINE)
    assert isinstance(out, Done), out
    assert code_of(out.value) == "MIRROR_UNAVAILABLE"
    assert not isinstance(rig.plans.find(W1, PlanId("plan-1")), WritePlan)


# -- S2000: a propose's own advice on what the plan's pads fill (`advise`, protocol v7) ------------------------------

FILL = {
    "pad_date": "2024-01-31",
    "account": "Assets:Cash",
    "source": "Equity:Adj",
    "amount": "20.00",
    "commodity": "USD",
    "check_account": "Assets:Cash",
    "check_date": "2024-03-10",
    "new_pad": True,
    "new_check": False,
}
ADVICE = PreviewError("c" * 64, "PadFillsMore", "The pad also adds +20.00 USD", None, None, advice=True)


def test_the_advice_is_asked_with_the_pads_and_bound_as_a_new_error(rig: Rig) -> None:
    """`advise` is asked with the engine's fills (protocol v7); its advice follows the engine's new errors in the kept
    plan (its key bound in the hash, its text kept for the trail, verifier W4/X5) and in `Previewed`."""
    asked: list[tuple[PreviewPad, ...]] = []

    def advise(pads: tuple[PreviewPad, ...]) -> tuple[PreviewError, ...]:
        asked.append(pads)
        return (ADVICE,)

    rig.engine.scripted["preview"].append(rig.answer(new_errors=(KEY_A,), pads=[FILL]))
    ticket = submit_preview(rig.services, rig.target, rig.generation, MUTATOR, {"edits": []}, advise=advise)
    assert isinstance(ticket, JobTicket), ticket
    out = ticket.wait(DEADLINE)
    assert isinstance(out, Done), out
    kept = out.value
    assert isinstance(kept, Previewed), kept
    assert [[(p.account, p.amount, p.commodity, p.new_pad, p.new_check) for p in a] for a in asked] == [
        [("Assets:Cash", "20.00", "USD", True, False)]
    ]
    assert [e.key for e in kept.new_errors] == [KEY_A, ADVICE.key]
    stored = rig.plans.find(W1, kept.plan_id)
    assert isinstance(stored, WritePlan)
    assert stored.new_error_keys == (KEY_A, ADVICE.key)
    assert [e.key for e in stored.new_errors] == [KEY_A, ADVICE.key]  # the trail's texts (W4)


def test_an_advise_refusal_keeps_no_plan(rig: Rig) -> None:
    """Verifier X5: a pad that would fill a security refuses the preview with the hook's error; nothing is kept."""
    refused = error(ErrorCode.PAD_NOT_OFFERED, PadNotOfferedDetails("pads_security"))
    rig.engine.scripted["preview"].append(rig.answer(pads=[FILL]))
    ticket = submit_preview(rig.services, rig.target, rig.generation, MUTATOR, {"edits": []}, advise=lambda _p: refused)
    assert isinstance(ticket, JobTicket), ticket
    out = ticket.wait(DEADLINE)
    assert isinstance(out, Done), out
    assert code_of(out.value) == "PAD_NOT_OFFERED"
    assert len(rig.plans) == 0


def test_a_plan_made_with_no_guard_is_not_checked(rig: Rig) -> None:
    """The S0117 confirm's tools plan with no guard: the list is None ("not checked"), never an empty "breaks none"."""
    p = rig.preview(rig.answer(new_errors=(KEY_A,)))
    assert p.breaks_reconciled is None


# -- S0267: every field the propose bound is kept, the engine's own added ------------------------------------------


@pytest.mark.parametrize("list_kept", [True, False], ids=["with-list", "list-dropped"])
def test_the_kept_plan_keeps_every_field_the_propose_bound(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, *, list_kept: bool
) -> None:
    """`submit_preview` puts the engine's net effect, entries and the guard's list into the binding and keeps the
    rest as the propose gave it: an undo's `undoes` and the facts of the change it undoes (W2d records `undoes`).
    Both builds of the plan keep them: with the list, and the rebuild with none when the record would not hold it
    (S0268's `keeps_list`; the lane/engine merge's trap: `Binding`'s defaults let a rebuild drop `undoes` silently)."""
    from datetime import UTC, datetime

    from app.platform.callers import Caller
    from app.platform.plans import Binding, SourceFile, UndoneFacts

    facts = UndoneFacts("c-1", datetime(2026, 12, 8, tzinfo=UTC), Caller("agent", "a", None), Caller("window"), "s")
    given = Binding(
        op="changes.propose_undo@1",
        proposer=Caller("agent", "a", "t"),
        reason="why",
        summary="Undo 1 change.",
        source_files=(SourceFile("/S/x.csv", "f" * 64),),
        undoes=("c-1",),
        undoing=facts,
    )
    if not list_kept:

        def never(_plan: WritePlan, _lineage: str) -> bool:
            return False

        monkeypatch.setattr(writes, "keeps_list", never)
    entry = {
        "change": "removed",
        "key_digest": "d" * 64,
        "content_hash": "c" * 64,
        "date": "2026-01-02",
        "flag": "*",
        "payee": None,
        "narration": "N",
        "tags": [],
        "links": [],
        "postings": [{"account": "Assets:Cash", "amount": "1", "commodity": "USD"}],
        "old": None,
    }
    rig.engine.scripted["preview"].append(rig.answer(entries=[entry]))
    ticket = submit_preview(
        rig.services, rig.target, rig.generation, MUTATOR, {"edits": []}, given, guard=lambda _e: ()
    )
    assert isinstance(ticket, JobTicket), ticket
    out = ticket.wait(DEADLINE)
    assert isinstance(out, Done), out
    assert isinstance(out.value, Previewed), out.value
    stored = rig.plans.find(W1, out.value.plan_id)
    assert isinstance(stored, WritePlan)
    b = stored.binding
    assert (b.op, b.proposer, b.reason, b.summary, b.source_files) == (
        given.op,
        given.proposer,
        given.reason,
        given.summary,
        given.source_files,
    )
    assert (b.undoes, b.undoing, b.breaks_reconciled) == (("c-1",), facts, ())
    assert (b.entries is None) is not list_kept
