"""The blocked screen's actions through the switch (`app.boot.switching.Switcher`, `app.api.boot`, `app.api.switch`;
S0191, BL-0103).

Spec: BL-0103 ("Keep the files as they are now ... drops the journal, writes nothing to the ledger files, lists the
files it releases ... and is logged"; "the blocked workspaces then open"); ADR-0063 ("The action is logged"); engine-
jobs §8.1 "Afterwards" (Keep, Delete the kept copy "only while its bytes equal those the screen showed"), §9.1 step 6
(Retry recovers first), §11 ("a blocked screen's action refused or failed ... the action's outcome"); INV-31 (recovery
only while no workspace is open); INV-32; the brief (`design/journal/S0191-blocked-actions.md`): the press runs only the
action of an offer the latest recover-all the record holds still makes, built from that report, never the request; a
Keep that did not happen is not followed by a try of its journal; `NOT_DONE` only when the action provably never ran.
The scheduler is the product's over the fake engine (`tests/workspaces/test_switch_flow.py`'s rig).
"""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest

from app.api.boot import boot_data
from app.api.switch import switch_data
from app.boot.core import Blocked, Ended
from app.domain.errors import DomainError
from app.platform.engine import EngineRefusal
from app.platform.engine_jobs.recovery import Blocking
from app.platform.engine_jobs.recovery_actions import Acted
from app.platform.engine_jobs.recovery_text import undone_notice
from app.platform.errors import ErrorCode
from app.platform.observability.events import RECOVERY_ACTION
from app.workspaces.access import NotOpen, Open
from app.workspaces.switch import Broken, Cancelled, NeedsUser, NotOpened
from app.workspaces.switch import Opened as SwitchOpened
from app.workspaces.switch import Recovering as SwitchRecovering
from tests.host_paths import host
from tests.platform.engine_scheduler_support import DEADLINE, wait_until
from tests.platform.fake_job_engine import BLOCK, CRASH
from tests.platform.recover_all_support import JD1, JD2, acted, listed, listing, tried, unreadable
from tests.workspaces.switch_flow_support import (
    CREATE,
    KA,
    KB,
    LIN_A,
    LIN_B,
    UNKNOWN_KEY,
    Rig,
    blocking_work,
    make_rig,
    opened_a,
)

pytestmark = [pytest.mark.cap("CAP-WS-RECOVER-FIRST"), pytest.mark.inv("INV-32")]


@pytest.fixture
def rig(tmp_path: Path) -> Iterator[Rig]:
    r = make_rig(tmp_path)
    yield r
    if hasattr(r, "jobs"):
        r.jobs.close()


FILE = host("/L/accounts.beancount")
KEPT = "accounts.beancount.kept-s1-j1"
KEPT_PATH = host(f"/L/{KEPT}")
SHA_FILE = "a" * 64
SHA_KEPT = "b" * 64
SHA_NEWER = "c" * 64
FILE_B = host("/LB/b.beancount")


def inspection(kept_sha: str = SHA_KEPT) -> list[dict[str, Any]]:
    seen = {"kind": "file", "sha256": SHA_FILE, "size": 9}
    kept = [{"name": KEPT, "path": KEPT_PATH, "seen": {"kind": "file", "sha256": kept_sha, "size": 10}}]
    return [
        {"path": FILE, "created": False, "reachable": True, "now": seen, "kept": kept, "errno": None, "backup": None}
    ]


def journal(key: str, lineage: str) -> dict[str, Any]:
    return listing(listed("s1-j1", key=key, lineage=lineage, files=(FILE,)))


def stopped_on_kept_copy(kept_sha: str = SHA_KEPT) -> dict[str, Any]:
    return tried("stopped", "kept_copy", path=FILE, inspection=inspection(kept_sha))


def problem_of(answer: dict[str, Any]) -> dict[str, Any]:
    problem = answer["problem"]
    assert problem["code"] == "RECOVERY_BLOCKED"
    return problem


def offer(problem: dict[str, Any], kind: str) -> dict[str, Any]:
    return next(o for o in problem["offers"] if o["kind"] == kind)


def boot_blocked_on_a(rig: Rig) -> dict[str, Any]:
    """The boot's recover-all leaves A's journal stopped on a kept copy: the boot ends blocked; its answer."""
    rig.engine.scripted = {"recover_list": [journal(KA, LIN_A)], "recover_try": [stopped_on_kept_copy()]}
    end = rig.start()
    assert isinstance(end.workspace, Blocked)
    assert isinstance(end.workspace.cause, Blocking)
    workspace = boot_data(end, "0.4").model_dump(mode="json")["workspace"]
    return problem_of(workspace)


def switched_blocked_on_b(rig: Rig) -> dict[str, Any]:
    """A open; a switch to B whose journal stops on a kept copy ends `NOT_OPENED` blocked; that end's problem."""
    opened_a(rig)
    rig.engine.scripted = {"recover_list": [journal(KB, LIN_B)], "recover_try": [stopped_on_kept_copy()]}
    end = rig.switch(KB, retry=True)
    assert isinstance(end.end, NotOpened)
    data = switch_data(rig.switcher.view()).model_dump(mode="json")
    return problem_of(data["end"]["workspace"])


def acts(rig: Rig) -> list[dict[str, object]]:
    return [p for _, op, p in rig.engine.params if op == "recover_act"]


def tries(rig: Rig) -> list[str]:
    return [str(p["name"]) for _, op, p in rig.engine.params if op == "recover_try"]


def refused_changed(rig: Rig, key: str, confirm: str) -> None:
    with pytest.raises(DomainError) as e:
        rig.switcher.request(key, confirm=confirm)
    assert e.value.code == ErrorCode.CONFIRMATION_CHANGED


# -- what the screen carries -------------------------------------------------------------------------------------------


def test_the_blocked_answer_carries_the_screens_actions_offers_and_what_the_try_saw(rig: Rig) -> None:
    problem = boot_blocked_on_a(rig)
    assert problem["actions"] == ["retry", "stay_or_back", "keep", "show_both", "delete_kept"]
    assert [o["kind"] for o in problem["offers"]] == ["keep", "delete_kept"]
    keep, delete = problem["offers"]
    assert keep["text"].startswith("Keep the files as they are now? Finzytrack will stop trying to undo")
    assert keep["removes"] is None
    assert delete["removes"] == KEPT_PATH
    assert delete["text"].startswith(f"Delete {KEPT_PATH}? It holds the other program's version of accounts.beancount.")
    assert all(len(o["confirm"]) == 64 for o in problem["offers"])
    (seen,) = problem["files"]
    assert seen["path"] == FILE
    assert seen["now"] == {"kind": "file", "size": 9}
    assert seen["kept"] == [{"path": KEPT_PATH, "now": {"kind": "file", "size": 10}}]
    assert "sha256" not in str(problem), "the hashes stay on the server: the request names an offer, not bytes"


# -- Keep --------------------------------------------------------------------------------------------------------------


@pytest.mark.inv("INV-01")
def test_keep_from_the_boots_blocked_screen_runs_the_reports_keep_then_a_opens_and_says_kept(rig: Rig) -> None:
    keep = offer(boot_blocked_on_a(rig), "keep")
    rig.engine.scripted = {"recover_list": [journal(KA, LIN_A)], "recover_act": [acted()]}
    rig.switcher.request(KA, confirm=keep["confirm"])
    end = rig.switcher.wait(DEADLINE)
    assert end is not None
    assert not isinstance(end, Broken)
    assert acts(rig) == [{"app_local_data": str(rig.app.path), "journal_dir": JD1, "name": "s1-j1", "action": "keep"}]
    assert tries(rig) == ["s1-j1"], "only the boot's try: the kept journal is not tried again"
    assert isinstance(end.end, SwitchOpened)
    assert end.acted == Acted("keep", "done", None, None)
    assert rig.record.access(KA) == Open(KA)
    data = switch_data(rig.switcher.view()).model_dump(mode="json")
    assert data["end"]["acted"] == {
        "kind": "keep",
        "outcome": "DONE",
        "text": "Finzytrack kept the files as they are now. It will not try to undo this unfinished save again.",
        "cause": None,
        "removes": None,
    }


def test_the_action_is_logged_with_no_key_or_path_outside_debug_detail(rig: Rig) -> None:
    keep = offer(boot_blocked_on_a(rig), "keep")
    rig.engine.scripted = {"recover_list": [journal(KA, LIN_A)], "recover_act": [acted()]}
    rig.switcher.request(KA, confirm=keep["confirm"])
    assert rig.switcher.wait(DEADLINE) is not None
    (fields,) = [f for e, f in rig.log.lines if e == RECOVERY_ACTION]
    assert {k: v for k, v in fields.items() if k != "paths"} == {"action": "keep", "outcome": "done", "files": 1}
    assert FILE in str(fields["paths"]), "the log names the files (BL-0103), as debug detail only"
    debug = {f.name for f in RECOVERY_ACTION.fields if f.kind == "debug_detail"}
    assert debug == {"paths"}


@pytest.mark.inv("INV-31")
def test_keep_from_needs_user_runs_only_after_a_has_closed(rig: Rig) -> None:
    """A open, B blocked by the last run (`NEEDS_USER`): the press closes A first; the action runs in the switch's
    window, never while a workspace is open."""
    rig.engine.scripted = {"recover_list": [journal(KB, LIN_B)], "recover_try": [stopped_on_kept_copy()]}
    opened_a(rig)
    first = rig.switch(KB)
    assert isinstance(first.end, NeedsUser)
    keep = offer(problem_of(switch_data(rig.switcher.view()).model_dump(mode="json")["end"]["workspace"]), "keep")
    assert rig.record.access(KA) == Open(KA)
    rig.engine.scripted = {"recover_list": [journal(KB, LIN_B)], "recover_act": [BLOCK, acted()]}
    rig.switcher.request(KB, confirm=keep["confirm"])
    wait_until(lambda: "recover_act" in rig.engine.ops())
    assert rig.record.access(KA) == NotOpen(None, switching=True), "A served while the action ran"
    assert rig.jobs.status().queue.open_workspace is None
    rig.engine.release("recover_act")
    end = rig.switcher.wait(DEADLINE)
    assert end is not None
    assert not isinstance(end, Broken)
    assert isinstance(end.end, SwitchOpened)
    assert rig.record.access(KB) == Open(KB)


def test_must_not_pass_a_keep_the_engine_refused_is_not_followed_by_a_try_and_the_target_stays_blocked(
    rig: Rig,
) -> None:
    keep = offer(boot_blocked_on_a(rig), "keep")
    rig.engine.scripted = {
        "recover_list": [journal(KA, LIN_A)],
        "recover_act": [acted("refused", "path_moved")],
        "recover_try": [tried("resolved")],  # what a try would do: undo the save the user chose to keep
    }
    rig.switcher.request(KA, confirm=keep["confirm"])
    end = rig.switcher.wait(DEADLINE)
    assert end is not None
    assert not isinstance(end, Broken)
    assert tries(rig) == ["s1-j1"], "only the boot's try"
    assert isinstance(end.end, NotOpened)
    assert end.acted == Acted("keep", "refused", "path_moved", None)
    data = switch_data(rig.switcher.view()).model_dump(mode="json")["end"]
    assert data["acted"]["text"] == "Finzytrack did not do this."
    assert data["acted"]["cause"] == "The folder moved. Press Retry."
    problem = problem_of(data["workspace"])
    assert problem["details"]["reason"] == "failed"
    assert [o["kind"] for o in problem["offers"]] == ["keep"], "Keep may be pressed again"


# -- Delete the kept copy ----------------------------------------------------------------------------------------------


@pytest.mark.inv("INV-01")
def test_delete_the_kept_copy_from_a_switch_sends_the_reports_file_name_and_bytes_then_tries_and_opens(
    rig: Rig,
) -> None:
    delete = offer(switched_blocked_on_b(rig), "delete_kept")
    rig.engine.scripted = {
        "recover_list": [journal(KB, LIN_B)],
        "recover_act": [acted()],
        "recover_try": [tried("resolved")],
    }
    rig.switcher.request(KB, confirm=delete["confirm"])
    end = rig.switcher.wait(DEADLINE)
    assert end is not None
    assert not isinstance(end, Broken)
    assert acts(rig) == [
        {
            "app_local_data": str(rig.app.path),
            "journal_dir": JD1,
            "name": "s1-j1",
            "action": "delete_kept",
            "file": FILE,
            "kept": KEPT,
            "sha256": SHA_KEPT,
        }
    ]
    assert isinstance(end.end, SwitchOpened)
    assert end.notices == (undone_notice("B"),)
    assert end.acted == Acted("delete_kept", "done", None, KEPT_PATH)
    data = switch_data(rig.switcher.view()).model_dump(mode="json")["end"]
    assert data["acted"]["text"] == f"Finzytrack deleted {KEPT_PATH}."


# -- the binding: only what the user saw -------------------------------------------------------------------------------


@pytest.mark.parametrize("confirm", ["0" * 64, "f" * 64])
def test_must_not_pass_a_made_up_id_is_refused_before_anything(rig: Rig, confirm: str) -> None:
    boot_blocked_on_a(rig)
    ops = list(rig.engine.ops())
    refused_changed(rig, KA, confirm)
    assert rig.engine.ops() == ops, "no engine call: nothing ran"
    assert isinstance(rig.boot.state(), Ended)
    assert rig.switcher.view().state.serials == 0, "no switch started"


def test_must_not_pass_an_id_whose_kept_copy_changed_since_is_refused_with_a_open_and_nothing_run(rig: Rig) -> None:
    """The screen showed the kept copy's bytes; a later run (another tab's Retry) saw it rewritten: the old id names
    no offer, so nothing closes and no delete is sent. The new screen's id works."""
    rig.engine.scripted = {"recover_list": [journal(KB, LIN_B)], "recover_try": [stopped_on_kept_copy()]}
    opened_a(rig)
    first = rig.switch(KB)
    assert isinstance(first.end, NeedsUser)
    old = offer(problem_of(switch_data(rig.switcher.view()).model_dump(mode="json")["end"]["workspace"]), "delete_kept")
    rig.engine.scripted = {"recover_list": [journal(KB, LIN_B)], "recover_try": [stopped_on_kept_copy(SHA_NEWER)]}
    again = rig.switch(KB, retry=True)  # A closes; B still blocked, now with the rewritten kept copy
    assert isinstance(again.end, NotOpened)
    ops = list(rig.engine.ops())
    refused_changed(rig, KB, old["confirm"])
    assert rig.engine.ops() == ops
    assert acts(rig) == []
    new = offer(problem_of(switch_data(rig.switcher.view()).model_dump(mode="json")["end"]["workspace"]), "delete_kept")
    assert new["confirm"] != old["confirm"]
    rig.engine.scripted = {
        "recover_list": [journal(KB, LIN_B)],
        "recover_act": [acted()],
        "recover_try": [tried("resolved")],
    }
    rig.switcher.request(KB, confirm=new["confirm"])
    assert rig.switcher.wait(DEADLINE) is not None
    assert [a["sha256"] for a in acts(rig)] == [SHA_NEWER]


def test_must_not_pass_an_id_of_a_journal_already_kept_is_refused(rig: Rig) -> None:
    keep = offer(boot_blocked_on_a(rig), "keep")
    rig.engine.scripted = {"recover_list": [journal(KA, LIN_A)], "recover_act": [acted()]}
    rig.switcher.request(KA, confirm=keep["confirm"])
    assert rig.switcher.wait(DEADLINE) is not None
    refused_changed(rig, KA, keep["confirm"])
    assert len(acts(rig)) == 1


# -- outcomes when the action never ran, or may have -------------------------------------------------------------------


def test_a_press_whose_recover_all_is_cancelled_while_queued_did_not_do_it(rig: Rig) -> None:
    keep = offer(switched_blocked_on_b(rig), "keep")
    create = rig.jobs.submit(CREATE, blocking_work())
    wait_until(lambda: rig.jobs.status().queue.running is not None)
    rig.switcher.request(KB, confirm=keep["confirm"])
    wait_until(lambda: isinstance(p := rig.phase(), SwitchRecovering) and p.job is not None)
    rig.switcher.cancel()
    end = rig.switcher.wait(DEADLINE)
    rig.engine.release()
    assert create is not None
    assert end is not None
    assert not isinstance(end, Broken)
    assert isinstance(end.end, Cancelled)
    assert end.acted == Acted("keep", "not_done", None, None)
    assert acts(rig) == []


def test_a_raise_after_the_run_finished_shows_the_actions_outcome_on_the_broken_screen(rig: Rig) -> None:
    keep = offer(boot_blocked_on_a(rig), "keep")

    @dataclass
    class Raising:
        def open(self, folder: str, manifest: Any, recovery: Any, on_queued: Any = None) -> Any:
            msg = "boom"
            raise RuntimeError(msg)

    rig.switcher._opener = Raising()  # pyright: ignore[reportPrivateUsage]
    rig.engine.scripted = {"recover_list": [journal(KA, LIN_A)], "recover_act": [acted()]}
    rig.switcher.request(KA, confirm=keep["confirm"])
    end = rig.switcher.wait(DEADLINE)
    assert isinstance(end, Broken)
    assert end.acted == Acted("keep", "done", None, None)
    data = switch_data(rig.switcher.view()).model_dump(mode="json")["end"]
    assert data["outcome"] == "BROKEN"
    assert data["acted"]["outcome"] == "DONE"


# -- round 1: the binding to the screen's target (V1, SEC-F1, RT-F3; INV-28: the action never retargets) --------------


def test_must_not_pass_an_offer_of_a_pressed_with_bs_key_is_refused_before_anything(rig: Rig) -> None:
    """A's screen's Keep sent with B's key: the request names B, so nothing of A's may run and no switch starts."""
    keep = offer(boot_blocked_on_a(rig), "keep")
    ops = list(rig.engine.ops())
    refused_changed(rig, KB, keep["confirm"])
    assert rig.engine.ops() == ops
    assert rig.switcher.view().state.serials == 0, "no switch started"


def test_must_not_pass_an_id_of_another_workspaces_journal_is_refused(rig: Rig) -> None:
    """Both A's and B's journals stop. The switch to B shows B's offers; a press naming A with B's Keep is refused
    (round 1 V1): the id belongs to B's journal and B's screen."""
    both = listing(
        listed("s1-j1", key=KA, lineage=LIN_A, files=(FILE,)),
        listed("s1-j2", JD2, key=KB, lineage=LIN_B, files=(FILE_B,)),
    )
    rig.engine.scripted = {"recover_list": [both], "recover_try": [stopped_on_kept_copy(), stopped_on_kept_copy()]}
    rig.start()
    rig.engine.scripted = {"recover_list": [both], "recover_try": [stopped_on_kept_copy(), stopped_on_kept_copy()]}
    end = rig.switch(KB, retry=True)
    assert isinstance(end.end, NotOpened)
    b_keep = offer(problem_of(switch_data(rig.switcher.view()).model_dump(mode="json")["end"]["workspace"]), "keep")
    ops = list(rig.engine.ops())
    refused_changed(rig, KA, b_keep["confirm"])
    assert rig.engine.ops() == ops
    assert acts(rig) == []


def test_must_not_pass_a_record_nobody_can_read_shown_for_a_does_not_run_from_a_press_naming_b(rig: Rig) -> None:
    """An unreadable record blocks every open, so A's screen and B's both show it: A's confirmation must not run
    from a press naming B; A's own press runs it."""
    rig.engine.scripted = {"recover_list": [listing(unreadable("s9-j9"))]}
    end = rig.start()
    assert isinstance(end.workspace, Blocked)
    keep = offer(problem_of(boot_data(end, "0.4").model_dump(mode="json")["workspace"]), "keep")
    refused_changed(rig, KB, keep["confirm"])
    assert acts(rig) == []
    rig.engine.scripted = {"recover_list": [listing(unreadable("s9-j9"))], "recover_act": [acted()]}
    rig.switcher.request(KA, confirm=keep["confirm"])
    done = rig.switcher.wait(DEADLINE)
    assert done is not None
    assert [a["name"] for a in acts(rig)] == ["s9-j9"]


@pytest.mark.inv("INV-32")
def test_a_journal_of_a_moved_or_copied_folder_is_kept_from_its_targets_screen(rig: Rig) -> None:
    """INV-32's supported case: the journal records another registry key (the folder was registered again, or this
    is its copy) and A's lineage; it blocks A by lineage and A's screen's Keep runs it (never a plain key equality)."""
    moved = listing(listed("s1-j1", key=UNKNOWN_KEY, lineage=LIN_A, files=(FILE,)))
    rig.engine.scripted = {"recover_list": [moved], "recover_try": [stopped_on_kept_copy()]}
    end = rig.start()
    assert isinstance(end.workspace, Blocked)
    keep = offer(problem_of(boot_data(end, "0.4").model_dump(mode="json")["workspace"]), "keep")
    rig.engine.scripted = {"recover_list": [moved], "recover_act": [acted()]}
    rig.switcher.request(KA, confirm=keep["confirm"])
    done = rig.switcher.wait(DEADLINE)
    assert done is not None
    assert not isinstance(done, Broken)
    assert [a["action"] for a in acts(rig)] == ["keep"]
    assert done.acted == Acted("keep", "done", None, None)
    assert isinstance(done.end, SwitchOpened)


# -- round 1: a Keep whose call was lost (V3, RT-F1; V5) ---------------------------------------------------------------


@pytest.mark.parametrize(
    "lost", [CRASH, EngineRefusal("engine.internal", "boom", None)], ids=["engine_death", "refusal"]
)
def test_must_not_pass_a_keep_whose_call_was_lost_is_not_tried_and_its_screen_never_pushes_retry(
    rig: Rig, lost: object
) -> None:
    keep = offer(boot_blocked_on_a(rig), "keep")
    rig.engine.scripted = {
        "recover_list": [journal(KA, LIN_A)],
        "recover_act": [lost],
        "recover_try": [tried("resolved")],  # what a try would do: undo the save the user chose to keep
    }
    rig.switcher.request(KA, confirm=keep["confirm"])
    end = rig.switcher.wait(DEADLINE)
    assert end is not None
    assert not isinstance(end, Broken)
    assert tries(rig) == ["s1-j1"], "only the boot's try"
    assert isinstance(end.end, NotOpened)
    _told_as_a_keep(switch_data(rig.switcher.view()).model_dump(mode="json")["end"])


def test_must_not_pass_a_keep_cut_by_cancel_is_not_tried_and_its_screen_never_pushes_retry(rig: Rig) -> None:
    keep = offer(boot_blocked_on_a(rig), "keep")
    rig.engine.scripted = {
        "recover_list": [journal(KA, LIN_A)],
        "recover_act": [BLOCK, acted()],
        "recover_try": [tried("resolved")],
    }
    rig.switcher.request(KA, confirm=keep["confirm"])
    wait_until(lambda: "recover_act" in rig.engine.ops())
    rig.switcher.cancel()
    end = rig.switcher.wait(DEADLINE)
    assert end is not None
    assert not isinstance(end, Broken)
    assert tries(rig) == ["s1-j1"], "only the boot's try"
    _told_as_a_keep(switch_data(rig.switcher.view()).model_dump(mode="json")["end"])


def _told_as_a_keep(data: dict[str, Any]) -> None:
    assert data["acted"]["outcome"] == "UNKNOWN"
    problem = problem_of(data["workspace"])
    assert problem["details"]["reason"] == "failed"
    words = f"{problem['cause']} {problem['next_step']}"
    assert "Retry" not in words, words
    assert "undoing" not in words, words
    assert "choose Keep the files as they are now again" in problem["cause"]
    assert [o["kind"] for o in problem["offers"]] == ["keep"], "Keep may be pressed again"


# -- round 1: a press whose switch ends before the close (V2, RT-F2) ---------------------------------------------------


def test_a_press_whose_switch_ends_at_the_assessment_says_the_action_was_not_done(rig: Rig) -> None:
    keep = offer(boot_blocked_on_a(rig), "keep")
    shutil.rmtree(rig.a)
    rig.switcher.request(KA, confirm=keep["confirm"])
    end = rig.switcher.wait(DEADLINE)
    assert end is not None
    assert not isinstance(end, Broken)
    assert acts(rig) == []
    assert end.acted == Acted("keep", "not_done", None, None)
    data = switch_data(rig.switcher.view()).model_dump(mode="json")["end"]
    assert data["acted"]["outcome"] == "NOT_DONE"
    assert data["acted"]["text"] == "Finzytrack did not do this."


def test_a_press_from_needs_user_whose_target_breaks_before_the_close_says_not_done(rig: Rig) -> None:
    rig.engine.scripted = {"recover_list": [journal(KB, LIN_B)], "recover_try": [stopped_on_kept_copy()]}
    opened_a(rig)
    first = rig.switch(KB)
    assert isinstance(first.end, NeedsUser)
    keep = offer(problem_of(switch_data(rig.switcher.view()).model_dump(mode="json")["end"]["workspace"]), "keep")
    (rig.b / "main.beancount").unlink()
    rig.switcher.request(KB, confirm=keep["confirm"])
    end = rig.switcher.wait(DEADLINE)
    assert end is not None
    assert not isinstance(end, Broken)
    assert isinstance(end.end, NeedsUser)
    assert acts(rig) == []
    assert end.acted == Acted("keep", "not_done", None, None)
    assert rig.record.access(KA) == Open(KA), "A stays open: nothing closed"


# -- round 1: Delete it end to end (V5) --------------------------------------------------------------------------------

CREATED = host("/L/y2026/prices.bean")
SHA_CREATED = "d" * 64


def test_delete_it_from_a_switch_sends_the_reports_path_and_bytes_then_tries_and_opens(rig: Rig) -> None:
    created_journal = listing(listed("s1-j1", key=KB, lineage=LIN_B, files=(CREATED,)))
    seen = {"kind": "file", "sha256": SHA_CREATED, "size": 7}
    taken = tried(
        "stopped",
        "created_path_taken",
        path=CREATED,
        inspection=[
            {
                "path": CREATED,
                "created": True,
                "reachable": True,
                "now": seen,
                "kept": [],
                "errno": None,
                "backup": None,
            }
        ],
    )
    opened_a(rig)
    rig.engine.scripted = {"recover_list": [created_journal], "recover_try": [taken]}
    first = rig.switch(KB, retry=True)
    assert isinstance(first.end, NotOpened)
    problem = problem_of(switch_data(rig.switcher.view()).model_dump(mode="json")["end"]["workspace"])
    delete = offer(problem, "delete_created")
    assert delete["removes"] == CREATED
    rig.engine.scripted = {
        "recover_list": [created_journal],
        "recover_act": [acted()],
        "recover_try": [tried("resolved")],
    }
    rig.switcher.request(KB, confirm=delete["confirm"])
    end = rig.switcher.wait(DEADLINE)
    assert end is not None
    assert not isinstance(end, Broken)
    assert acts(rig) == [
        {
            "app_local_data": str(rig.app.path),
            "journal_dir": JD1,
            "name": "s1-j1",
            "action": "delete_created",
            "file": CREATED,
            "sha256": SHA_CREATED,
        }
    ]
    assert tries(rig)[-1] == "s1-j1", "then the journal is tried again"
    assert isinstance(end.end, SwitchOpened)
    assert end.acted == Acted("delete_created", "done", None, CREATED)
    data = switch_data(rig.switcher.view()).model_dump(mode="json")["end"]
    assert data["acted"]["text"] == f"Finzytrack deleted {CREATED}."


def test_a_blocked_folder_the_registry_does_not_know_offers_nothing_to_confirm(rig: Rig) -> None:
    """The offers are bound to the target's registry key (round 1 V1); a folder with no key could never be pressed
    (the route takes a key), so its screen offers no confirmation it would refuse."""
    rig.engine.scripted = {"recover_list": [journal(KA, LIN_A)], "recover_try": [stopped_on_kept_copy()]}
    end = rig.start()
    assert isinstance(end, Ended)
    assert end.key == KA
    problem = problem_of(boot_data(replace(end, key=None), "0.4").model_dump(mode="json")["workspace"])
    assert problem["offers"] == []
    assert "keep" in problem["actions"], "the screen still names its actions; only the confirmations need a key"
