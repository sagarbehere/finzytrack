"""The blocked screen's actions, offered and bound (`app.platform.engine_jobs.recovery_actions`; S0191, BL-0103).

Spec: engine-jobs §8.1 "Afterwards" ("Keep ... Its confirmation lists the files it releases"; "Delete the kept copy ...
only a kept copy the journal derives ... and only while its bytes equal those the screen showed"), §11's blocked-screen
rows ("Show it, Delete it (after Show it), Retry, Stay or Back, Keep the files as they are now"; "Delete asks
`msg:recovery.delete_kept`"; "a blocked screen's action refused or failed ... the action's outcome"); ADR-0063 ("Before
the user confirms, it lists the files it releases"); IMP-0078 ("what a write says happened ... is class (a)"); the
brief's answers (1)-(3) (`design/journal/S0191-blocked-actions.md`): the press acts only on the confirmation the user
saw, recomputed from the latest report in the same step; `NOT_DONE` only when the action provably never ran.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest

from app.platform.engine import ActOutcome, EntrySeen, InspectedFile, JournalFile, KeptCopySeen
from app.platform.engine_jobs.recovery import (
    ActionResult,
    Blocking,
    DeleteCreated,
    DeleteKept,
    Journal,
    Keep,
    Report,
)
from app.platform.engine_jobs.recovery_actions import Acted, Offer, acted_of, acted_text, offer_text, offers, resolve
from app.platform.engine_jobs.scheduler import Done, Failed
from app.platform.errors import (
    EngineUnavailableDetails,
    ErrorCode,
    JobCancelledDetails,
    error,
)

pytestmark = [pytest.mark.inv("INV-32"), pytest.mark.cap("CAP-WS-RECOVER-FIRST")]

JD = "/app/local/k1/journal"
FILE = "/L/accounts.beancount"
CREATED_FILE = "/L/y2026/prices.bean"
J = Journal(JD, "s1-j7", True, "k1", "lin1", (JournalFile(FILE, FILE.lower(), False),))
J2 = Journal(JD, "s1-j8", True, "k1", "lin1", (JournalFile(FILE, FILE.lower(), False),))
UNREADABLE = Journal(JD, "s9-j9", False, None, None, ())
SHA_A = "a" * 64
SHA_B = "b" * 64
SHA_C = "c" * 64
K = "k1"
"""The target's registry key the screens were shown for (J's own)."""
LIN = "lin1"


def kept_copy(name: str = "accounts.beancount.kept-s1-j7", sha: str | None = SHA_B, kind: str = "file") -> KeptCopySeen:
    return KeptCopySeen(name, f"/L/{name}", EntrySeen(kind, sha, 10))  # type: ignore[arg-type]


def kept_blocking(*kept: KeptCopySeen, cause: str = "kept_copy") -> Blocking:
    inspection = (InspectedFile(FILE, False, True, EntrySeen("file", SHA_A, 9), kept, None),)
    return Blocking(J, "stopped", cause, FILE, None, None, None, inspection)


def created_blocking(now: EntrySeen | None = None) -> Blocking:
    seen = now if now is not None else EntrySeen("file", SHA_C, 7)
    j = Journal(JD, "s1-j7", True, "k1", "lin1", (JournalFile(CREATED_FILE, CREATED_FILE.lower(), True),))
    inspection = (InspectedFile(CREATED_FILE, True, True, seen, (), None),)
    return Blocking(j, "stopped", "created_path_taken", CREATED_FILE, None, None, None, inspection)


def kinds(b: Blocking) -> list[str]:
    return [o.kind for o in offers(b, K)]


# -- what is offered -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("reason", ["stopped", "failed", "cancelled", "not_tried"])
def test_keep_is_offered_for_every_blocking_journal(reason: str) -> None:
    (keep,) = offers(Blocking(J, reason, "backup_bad" if reason == "stopped" else None), K)  # type: ignore[arg-type]
    assert keep.kind == "keep"
    assert keep.action == Keep(JD, "s1-j7")
    assert keep.removes is None


def test_keep_is_offered_for_a_record_that_cannot_be_read() -> None:
    """ADR-0063: Keep "resolves ... one that cannot be read"."""
    (keep,) = offers(Blocking(UNREADABLE, "stopped", "unreadable"), K)
    assert keep.action == Keep(JD, "s9-j9")


@pytest.mark.parametrize("cause", ["kept_copy", "displaced", "outside_save_in_temp"])
def test_delete_the_kept_copy_is_offered_per_kept_copy_with_the_reports_bytes(cause: str) -> None:
    b = kept_blocking(kept_copy(), kept_copy("accounts.beancount.kept-s1-j7-2", SHA_C), cause=cause)
    deletes = [o for o in offers(b, K) if o.kind == "delete_kept"]
    assert [o.action for o in deletes] == [
        DeleteKept(JD, "s1-j7", FILE, "accounts.beancount.kept-s1-j7", SHA_B),
        DeleteKept(JD, "s1-j7", FILE, "accounts.beancount.kept-s1-j7-2", SHA_C),
    ]
    assert [o.removes for o in deletes] == [
        "/L/accounts.beancount.kept-s1-j7",
        "/L/accounts.beancount.kept-s1-j7-2",
    ]
    assert kinds(b)[0] == "keep"


@pytest.mark.parametrize(
    "copy",
    [
        kept_copy(sha=None),  # its bytes could not be read: nothing the user saw to bind a delete to
        kept_copy(kind="dir"),  # never a folder
        kept_copy(kind="link"),  # never a link
    ],
)
def test_must_not_pass_no_delete_for_a_kept_copy_that_is_not_a_file_with_known_bytes(copy: KeptCopySeen) -> None:
    assert kinds(kept_blocking(copy)) == ["keep"]


def test_must_not_pass_no_delete_of_a_kept_copy_for_another_cause() -> None:
    """A kept copy listed under a stop for another cause is the user's to handle; Delete is the kept-copy row's."""
    assert kinds(kept_blocking(kept_copy(), cause="backup_bad")) == ["keep"]
    b = replace(kept_blocking(kept_copy()), reason="failed")
    assert kinds(b) == ["keep"]


def test_must_not_pass_no_delete_of_a_kept_copy_beside_another_file_than_the_one_stopped_on() -> None:
    other = InspectedFile(
        "/L/other.bean", False, True, EntrySeen("file", SHA_A, 1), (kept_copy("other.bean.kept-x"),), None
    )
    b = replace(kept_blocking(), inspection=(*(kept_blocking().inspection or ()), other))
    assert kinds(b) == ["keep"]


def test_delete_it_is_offered_for_a_file_at_a_created_path_with_the_reports_bytes() -> None:
    b = created_blocking()
    assert kinds(b) == ["keep", "delete_created"]
    delete = offers(b, K)[1]
    assert delete.action == DeleteCreated(JD, "s1-j7", CREATED_FILE, SHA_C)
    assert delete.removes == CREATED_FILE


@pytest.mark.parametrize(
    "now",
    [EntrySeen("dir", None, None), EntrySeen("link", None, None), EntrySeen("file", None, 3)],
)
def test_must_not_pass_no_delete_it_for_a_folder_a_link_or_unread_bytes(now: EntrySeen) -> None:
    assert kinds(created_blocking(now)) == ["keep"]


def test_must_not_pass_no_delete_it_for_a_replaced_file() -> None:
    b = created_blocking()
    inspection = tuple(replace(i, created=False) for i in b.inspection or ())
    assert kinds(replace(b, inspection=inspection)) == ["keep"]


# -- the binding: the id names the confirmation's facts --------------------------------------------------------------


def _ids(b: Blocking) -> list[str]:
    return [o.confirm for o in offers(b, K)]


def test_the_id_is_stable_for_the_same_facts() -> None:
    assert _ids(kept_blocking(kept_copy())) == _ids(kept_blocking(kept_copy()))
    assert len(set(_ids(kept_blocking(kept_copy())))) == 2


def _first(b: Blocking) -> InspectedFile:
    assert b.inspection is not None
    return b.inspection[0]


CHANGES: tuple[Callable[[Blocking], Blocking], ...] = (
    lambda b: replace(b, reason="failed"),
    lambda b: replace(b, cause="displaced"),
    lambda b: replace(b, path="/L/other"),
    lambda b: replace(b, entry="/L"),
    lambda b: replace(b, detail="ACL"),
    lambda b: replace(b, errno=5),
    lambda b: replace(b, journal=replace(b.journal, name="s1-j8")),
    lambda b: replace(b, journal=replace(b.journal, journal_dir="/app/local/k2/journal")),
    lambda b: replace(b, journal=replace(b.journal, files=(*b.journal.files, JournalFile("/L/b", "/l/b", False)))),
    lambda b: replace(b, inspection=(replace(_first(b), now=EntrySeen("file", SHA_C, 9)),)),
    lambda b: replace(b, inspection=(replace(_first(b), backup="/app/b/0"),)),
    lambda b: replace(b, inspection=(replace(_first(b), reachable=False),)),
)


@pytest.mark.parametrize("change", CHANGES)
def test_the_keep_id_changes_with_any_fact_the_confirmation_comes_from(change: Callable[[Blocking], Blocking]) -> None:
    b = kept_blocking(kept_copy())
    assert offers(change(b), K)[0].confirm != offers(b, K)[0].confirm


def test_the_delete_id_changes_with_the_kept_copys_bytes() -> None:
    before = [o.confirm for o in offers(kept_blocking(kept_copy()), K) if o.kind == "delete_kept"]
    after = [o.confirm for o in offers(kept_blocking(kept_copy(sha=SHA_C)), K) if o.kind == "delete_kept"]
    assert before != after


def test_the_id_does_not_carry_the_workspace_name() -> None:
    """The boot words its screen by the target folder's name and the switch by the registry row's (the brief, (2)):
    the same facts must give the same id, or a boot screen's press would be refused for ever."""
    b = kept_blocking(kept_copy())
    keep = offers(b, K)[0]
    assert offer_text(keep, b, "Personal") != offer_text(keep, b, "Business")
    assert keep.confirm == offers(b, K)[0].confirm


def test_resolve_finds_the_offer_only_in_the_report_it_is_given() -> None:
    b = kept_blocking(kept_copy())
    keep, delete = offers(b, K)
    report = Report(listed=True, blocking=(Blocking(J2, "failed"), b))
    assert resolve(report, keep.confirm, target=K, lineage=LIN) == keep
    assert resolve(report, delete.confirm, target=K, lineage=LIN) == delete
    newer = Report(listed=True, blocking=(kept_blocking(kept_copy(sha=SHA_C)),))
    assert resolve(newer, delete.confirm, target=K, lineage=LIN) is None, (
        "a kept copy rewritten since must be looked at again"
    )
    assert resolve(newer, offers(newer.blocking[0], K)[1].confirm, target=K, lineage=LIN) is not None


@pytest.mark.parametrize("confirm", ["", "0" * 64, "keep", "../../etc/passwd"])
def test_must_not_pass_a_made_up_id_resolves_to_nothing(confirm: str) -> None:
    report = Report(listed=True, blocking=(kept_blocking(kept_copy()),))
    assert resolve(report, confirm, target=K, lineage=LIN) is None


def test_each_kept_copy_has_its_own_id_and_resolves_to_itself() -> None:
    """Round 1 V4: two kept copies beside one file get two ids, each naming its own copy (the id without the action's
    params would let the press for copy 2 delete copy 1)."""
    b = kept_blocking(
        kept_copy("accounts.beancount.kept-s1-j7", SHA_B), kept_copy("accounts.beancount.kept-s1-j7-2", SHA_C)
    )
    deletes = [o for o in offers(b, K) if o.kind == "delete_kept"]
    assert len(deletes) == 2
    assert deletes[0].confirm != deletes[1].confirm
    report = Report(listed=True, blocking=(b,))
    for o in deletes:
        got = resolve(report, o.confirm, target=K, lineage=LIN)
        assert got is not None
        assert isinstance(got.action, DeleteKept)
        assert got.action == o.action


# -- the binding to the screen's target (round 1 V1, SEC-F1, RT-F3; INV-28: the action never retargets) ---------------


def test_must_not_pass_the_id_binds_the_target_it_was_shown_for() -> None:
    """A record nobody can read blocks every open, so it shows on every target's screen: the same journal's Keep
    shown for workspace k1 must not run from a press naming k2."""
    b = Blocking(UNREADABLE, "stopped", "unreadable")
    report = Report(listed=True, blocking=(b,))
    (shown_for_k1,) = offers(b, K)
    (shown_for_k2,) = offers(b, "k2")
    assert shown_for_k1.confirm != shown_for_k2.confirm
    assert resolve(report, shown_for_k1.confirm, target="k2", lineage="lin2") is None
    assert resolve(report, shown_for_k2.confirm, target="k2", lineage="lin2") == shown_for_k2
    assert resolve(report, shown_for_k1.confirm, target=K, lineage=LIN) == shown_for_k1


def test_must_not_pass_resolve_looks_only_at_journals_that_block_the_target() -> None:
    """A copy of k1's folder (lineage lin1) registered as kc shows k1's journal on its screen. Once kc's folder holds
    another lineage, the journal no longer blocks kc: its old confirmation names nothing."""
    b = kept_blocking(kept_copy())
    report = Report(listed=True, blocking=(b,))
    keep_for_copy = offers(b, "kc")[0]
    assert resolve(report, keep_for_copy.confirm, target="kc", lineage="lin-other") is None
    assert resolve(report, keep_for_copy.confirm, target="kc", lineage=None) is None


def test_a_journal_of_a_moved_or_copied_folder_resolves_by_its_lineage() -> None:
    """INV-32's supported case: the journal records another key (the folder was registered again, or copied), its
    lineage is the target's; the target's screen offers its Keep and the press finds it (never a plain key equality)."""
    b = kept_blocking(kept_copy())
    assert b.journal.workspace_key == K
    report = Report(listed=True, blocking=(b,))
    keep_for_copy = offers(b, "kc")[0]
    assert resolve(report, keep_for_copy.confirm, target="kc", lineage=LIN) == keep_for_copy


def test_a_journal_resolves_by_its_registry_key_alone() -> None:
    """Round 2 V2-3: the journal records the target's own key and the target's folder now holds another lineage; the
    key alone makes it block the target, so the press finds its offer (`blocking_for` by key, not only lineage)."""
    b = kept_blocking(kept_copy())
    assert b.journal.workspace_key == K
    report = Report(listed=True, blocking=(b,))
    keep = offers(b, K)[0]
    assert resolve(report, keep.confirm, target=K, lineage="other") == keep


def test_must_not_pass_an_id_of_a_journal_that_no_longer_blocks_resolves_to_nothing() -> None:
    b = kept_blocking(kept_copy())
    (keep, _) = offers(b, K)
    assert resolve(Report(listed=True, kept=(J,)), keep.confirm, target=K, lineage=LIN) is None
    assert resolve(Report(listed=True, undone=(J,)), keep.confirm, target=K, lineage=LIN) is None
    assert resolve(Report(listed=False), keep.confirm, target=K, lineage=LIN) is None


# -- the texts of the confirmations ------------------------------------------------------------------------------------


def test_each_offer_has_its_confirmation_text() -> None:
    b = kept_blocking(kept_copy())
    keep, delete = offers(b, K)
    assert offer_text(keep, b, "Personal").startswith("Keep the files as they are now? ")
    assert offer_text(delete, b, "Personal") == (
        "Delete /L/accounts.beancount.kept-s1-j7? It holds the other program's version of accounts.beancount. "
        "This cannot be undone. Then Finzytrack tries again to undo the unfinished save."
    )
    c = created_blocking()
    assert offer_text(offers(c, K)[1], c, "Personal") == (
        "Delete /L/y2026/prices.bean? This cannot be undone. Then Finzytrack tries again to undo the unfinished save."
    )


# -- what the action did: exact (IMP-0078) ---------------------------------------------------------------------------

KEEP_ACTION = Keep(JD, "s1-j7")
DEL_ACTION = DeleteKept(JD, "s1-j7", FILE, "accounts.beancount.kept-s1-j7", SHA_B)
KEEP = Offer("keep", KEEP_ACTION, None, "k")
DEL = Offer("delete_kept", DEL_ACTION, "/L/accounts.beancount.kept-s1-j7", "d")


def _done(*results: ActionResult) -> Done:
    return Done(Report(listed=True, actions=results))


def test_an_action_the_engine_did_is_done() -> None:
    a = acted_of(_done(ActionResult(KEEP_ACTION, ActOutcome("done", None, None, None, None))), KEEP)
    assert a == Acted("keep", "done", None, None)


def test_a_refused_action_carries_its_reason() -> None:
    a = acted_of(_done(ActionResult(DEL_ACTION, ActOutcome("refused", "changed", "/L/x", None, None))), DEL)
    assert (a.outcome, a.reason) == ("refused", "changed")


def test_must_not_pass_a_failed_action_is_never_told_as_not_done() -> None:
    """The engine's `failed` can come after the step that acted (the rename, the removal), and a cut call (death,
    Cancel, a protocol break) is reported `failed` by the run: the outcome is not known."""
    a = acted_of(_done(ActionResult(KEEP_ACTION, ActOutcome("failed", None, None, None, 5))), KEEP)
    assert a.outcome == "unknown"


def test_must_not_pass_a_report_without_this_actions_result_is_unknown() -> None:
    other = ActionResult(DEL_ACTION, ActOutcome("done", None, None, None, None))
    assert acted_of(_done(other), KEEP).outcome == "unknown"
    assert acted_of(Done("not a report"), KEEP).outcome == "unknown"


def test_a_run_that_never_listed_did_not_do_the_action() -> None:
    assert acted_of(Done(Report(listed=False, why_not_listed="cancelled")), KEEP).outcome == "not_done"


def test_a_cancelled_or_never_queued_job_did_not_do_the_action() -> None:
    cancelled = Failed(error(ErrorCode.JOB_CANCELLED, JobCancelledDetails(cannot_stop_ahead=False)))
    assert acted_of(cancelled, KEEP).outcome == "not_done"
    assert acted_of(Failed(error(ErrorCode.ENGINE_QUEUE_FULL)), KEEP).outcome == "not_done"


@pytest.mark.parametrize(
    "failure",
    [
        Failed(error(ErrorCode.ENGINE_UNAVAILABLE, EngineUnavailableDetails(reason="closing"))),  # `_ask`'s fallback
        Failed(error(ErrorCode.INTERNAL)),
        Failed(error(ErrorCode.CHANGE_OUTCOME_UNKNOWN)),
    ],
)
def test_must_not_pass_any_other_failure_is_unknown_never_not_done(failure: Failed) -> None:
    assert acted_of(failure, KEEP).outcome == "unknown"


def test_the_outcome_texts() -> None:
    assert acted_text(Acted("keep", "done", None, None)) == (
        "Finzytrack kept the files as they are now. It will not try to undo this unfinished save again."
    )
    assert acted_text(Acted("delete_kept", "done", None, "/L/a.kept-s1")) == "Finzytrack deleted /L/a.kept-s1."
    assert acted_text(Acted("delete_created", "done", None, "/L/p.bean")) == "Finzytrack deleted /L/p.bean."
    for outcome in ("refused", "not_done"):
        assert acted_text(Acted("keep", outcome, "changed", None)) == "Finzytrack did not do this."
    assert acted_text(Acted("keep", "unknown", None, None)) == (
        "Finzytrack could not finish this. It may or may not have happened."
    )


def test_the_removed_path_of_a_delete_is_the_offers() -> None:
    a = acted_of(_done(ActionResult(DEL_ACTION, ActOutcome("done", None, None, None, None))), DEL)
    assert a.removes == "/L/accounts.beancount.kept-s1-j7"
    (_, created) = offers(created_blocking(), K)
    done = _done(ActionResult(created.action, ActOutcome("done", None, None, None, None)))
    assert acted_of(done, created).removes == CREATED_FILE
