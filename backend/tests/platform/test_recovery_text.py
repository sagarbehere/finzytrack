"""What the user reads about recover-all (`app.platform.engine_jobs.recovery_text`; `design/specs/engine-jobs.md`
§8.1 "Afterwards", §11's blocked-screen rows, §15; S0062).

Written from §11: each blocking reason and cause has its row's text and actions; the kept-copy row names the copy by
its real name and says when the keep happened; the created-path row is the owner's text with Show it and Delete it;
the ACL row names the folder and the entry; `failed` names the file, the entry that failed and the system's answer,
and says when the drive is read-only (red team r8 F1); the Keep confirmation says Retry may still undo it for
`cancelled`, `failed` and `not_tried`, and that a kept copy must be deleted or moved; the Reopen text after a stop
at a created path does not promise an undo (r8 overflow 1).
"""

from __future__ import annotations

import errno
import os
from dataclasses import replace

import pytest

from app.platform.engine import ActOutcome, EntrySeen, InspectedFile, JournalFile, KeptCopySeen
from app.platform.engine_jobs.recovery import ENGINE_STOPPED, Blocking, Journal, NotRecovered
from app.platform.engine_jobs.recovery_text import (
    KEPT_BACKUPS,
    REOPEN,
    action_text,
    blocked_screen,
    delete_created_confirmation,
    delete_kept_confirmation,
    keep_confirmation,
    not_recovered_screen,
    reopen_after_created,
    undone_notice,
)

WS = "Personal"
J = Journal(
    "/app/local/k1/journal",
    "s1-j7",
    True,
    "k1",
    "lin1",
    (JournalFile("/L/accounts.beancount", "/l/accounts.beancount", False), JournalFile("/L/prices.bean", "/l/p", True)),
)
SEEN = EntrySeen("file", "0" * 64, 10)


def kept_inspection(*names: str) -> tuple[InspectedFile, ...]:
    kept = tuple(KeptCopySeen(n, f"/L/{n}", SEEN) for n in names)
    return (InspectedFile("/L/accounts.beancount", False, True, SEEN, kept, None),)


def test_the_undo_notice() -> None:
    assert undone_notice(WS) == "Finzytrack undid an interrupted save in Personal."


@pytest.mark.parametrize(
    ("cause", "when"),
    [
        ("kept_copy", "saving or undoing a change"),
        ("displaced", "undoing an unfinished change"),
        ("outside_save_in_temp", "undoing an unfinished change"),
    ],
)
def test_the_kept_copy_row_names_the_real_copy_and_when_it_was_kept(cause: str, when: str) -> None:
    b = Blocking(
        J,
        "stopped",
        cause,
        "/L/accounts.beancount",
        inspection=kept_inspection("accounts.beancount.kept-s1-j7-2"),
    )
    screen = blocked_screen(b, WS)
    assert f"while Finzytrack was {when}" in screen.message
    assert "/L/accounts.beancount.kept-s1-j7-2" in screen.message, "the copy's real name (a `-2` variant)"
    assert "delete the kept copy and press Retry" in screen.message
    assert "delete or move the kept copy before you use the ledger" in screen.message
    assert screen.actions == ("retry", "stay_or_back", "keep", "show_both", "delete_kept")


def test_the_created_path_row_is_the_owners_text() -> None:
    b = Blocking(J, "stopped", "created_path_taken", "/L/prices.bean")
    screen = blocked_screen(b, WS)
    assert screen.message == (
        "Finzytrack was creating prices.bean when the save was interrupted. It cannot tell whether this file holds "
        "that unfinished change or another program's file, so it left it alone. Look at it; if you don't want it, "
        "delete it and press Retry, or choose Keep the files as they are now."
    )
    assert screen.actions == ("show_it", "delete_created", "retry", "stay_or_back", "keep")


def test_the_acl_row_names_the_folder_and_the_entry() -> None:
    b = Blocking(J, "stopped", "permission", "/L/accounts.beancount", "/L", "deny delete_child,directory_inherit")
    message = blocked_screen(b, WS).message
    assert "The folder /L has a permission entry (ACL)" in message
    assert "deny delete_child,directory_inherit" in message
    assert "Remove that entry, then press Retry." in message


def test_a_permission_stop_on_a_file_names_that_file() -> None:
    """§15: an entry added during a save may be inherited by a hidden file of ours; the screen names that file and
    says to check its permissions (S0150: no one OS's way to do it)."""
    b = Blocking(J, "stopped", "permission", "/L/accounts.beancount", "/L/.accounts.beancount.ft-s1-j7.tmp")
    message = blocked_screen(b, WS).message
    assert (
        "Finzytrack has no permission to change /L/.accounts.beancount.ft-s1-j7.tmp. Check its permissions, then "
        "press Retry." in message
    )


def test_a_journal_that_could_not_be_undone_has_adr_0063s_text() -> None:
    b = Blocking(J, "stopped", "foreign", "/L/accounts.beancount")
    screen = blocked_screen(b, WS)
    assert screen.message == "accounts.beancount has an unfinished save from Personal that could not be undone."
    assert screen.actions == ("retry", "stay_or_back", "keep")


def test_a_record_that_cannot_be_read_blocks_every_open_and_says_so() -> None:
    b = Blocking(Journal("/app/local/k1/journal", "s9-j9", False, None, None, ()), "stopped", "unreadable")
    screen = blocked_screen(b, WS)
    assert "cannot read the record" in screen.message
    assert "No workspace opens" in screen.message
    assert screen.actions == ("retry", "stay_or_back", "keep"), "§11: Retry, Stay or Back, Keep (verifier r1 O4)"


def test_failed_on_a_refusal_has_a_next_step() -> None:
    """Red team r1 O3: a `failed` journal whose step the engine refused (no errno, not a stop) still says what to do."""
    message = blocked_screen(Blocking(J, "failed", "engine.internal"), WS).message
    assert message.endswith("Press Retry to try again.")


def test_an_action_on_a_folder_that_could_not_be_listed_is_not_called_resolved() -> None:
    """Red team r1 R1-4."""
    text = action_text(ActOutcome("refused", "unlisted", None, None, None))
    assert text is not None
    assert "resolved" not in text
    assert "could not read" in text


@pytest.mark.parametrize("reason", ["cancelled", "failed", "not_tried"])
def test_cancelled_failed_and_not_tried_say_it_is_not_undone_yet(reason: str) -> None:
    b = Blocking(J, reason, "io_error" if reason == "failed" else None)  # type: ignore[arg-type]
    screen = blocked_screen(b, WS)
    assert screen.message.startswith(
        "accounts.beancount has an unfinished save from Personal that Finzytrack has not undone yet."
    )
    assert screen.actions == ("retry", "stay_or_back", "keep")


def test_failed_names_the_file_the_entry_and_the_systems_answer() -> None:
    b = Blocking(J, "failed", "io_error", "/L/accounts.beancount", "/L/.accounts.beancount.ft-s1-j7.tmp", None, 5)
    message = blocked_screen(b, WS).message
    assert "accounts.beancount has an unfinished save" in message
    assert f"/L/.accounts.beancount.ft-s1-j7.tmp: {os.strerror(5)}" in message


def test_failed_on_a_read_only_drive_says_so() -> None:
    """Red team r8 F1: every Retry fails `EROFS` while the drive is read-only; Keep or a read-write remount clears
    it."""
    b = Blocking(J, "failed", "io_error", "/L/accounts.beancount", "/L", None, errno.EROFS)
    message = blocked_screen(b, WS).message
    assert "read-only" in message
    assert "Make the drive writable and press Retry, or choose Keep the files as they are now." in message


def test_failed_with_no_read_permission_says_to_check_the_permissions() -> None:
    """S0150: the entry named with the system's answer, then the generic way out (no one OS's way to do it)."""
    b = Blocking(J, "failed", "io_error", "/L/accounts.beancount", "/app/local/k1/journal/s1-j7.open", None, 13)
    message = blocked_screen(b, WS).message
    assert f"could not read or change /app/local/k1/journal/s1-j7.open: {os.strerror(13)}." in message
    assert message.endswith(" Check its permissions. Then press Retry."), message


def test_an_engine_that_stopped_while_undoing() -> None:
    """S0191 round 2 V2-1: the same words for a lost try and a lost delete, so they name neither step."""
    message = blocked_screen(Blocking(J, "failed", ENGINE_STOPPED), WS).message
    assert message.endswith(" The ledger engine stopped while it was working on it. Press Retry to try again."), message


def test_nothing_listed_blocks_every_open_with_retry() -> None:
    assert not_recovered_screen(NotRecovered(None, None)).actions == ("retry",)
    message = not_recovered_screen(NotRecovered("/app/local/k1/journal", 5)).message
    assert "/app/local/k1/journal" in message
    assert os.strerror(5) in message


@pytest.mark.parametrize("why", [None, "no_report", "stopped_often", "incompatible", "cannot_start", "closing"])
def test_S0159_other_unavailable_reasons_keep_the_retry_screen(why: str | None) -> None:
    """@regression-guard (holds on 3cb50b79): S0159 (BL-0248) carries a report-less job's `ENGINE_UNAVAILABLE` reason
    into `NotRecovered.why`; every reason but `app_folder_missing` keeps today's screen, with Retry."""
    screen = not_recovered_screen(NotRecovered(None, None, why))
    assert screen.message == "Finzytrack could not check for unfinished saves, so no workspace opens yet. Press Retry."
    assert screen.actions == ("retry",)


def test_a_linked_journal_folder_says_to_put_the_real_folder_back() -> None:
    """S0077 (BL-0193): the cause is named, and the way out; "could not read" would send the user to Retry alone."""
    screen = not_recovered_screen(NotRecovered("/app/local/k1/journal", None, linked=True))
    assert screen.actions == ("retry",)
    assert "/app/local/k1/journal is a link to another place" in screen.message
    assert "Put the real folder back in its place, then press Retry." in screen.message
    assert "If there is no real folder (the link is a mistake, or its disk is gone), remove the link" in screen.message
    assert "could not read" not in screen.message
    unreachable = not_recovered_screen(NotRecovered("/app/local/k1/journal", 2, linked=True)).message
    assert os.strerror(2) in unreachable


@pytest.mark.parametrize(("reason", "retry_may"), [("stopped", False), ("cancelled", True), ("failed", True)])
def test_the_keep_confirmation(reason: str, retry_may: bool) -> None:
    b = Blocking(J, reason, None, None, inspection=kept_inspection("accounts.beancount.kept-s1-j7"))  # type: ignore[arg-type]
    text = keep_confirmation(b, WS)
    assert "accounts.beancount, prices.bean" in text, "the files it releases"
    assert ("Retry may still undo it." in text) == retry_may
    assert "The kept copy /L/accounts.beancount.kept-s1-j7 stays. Delete or move it before you use the ledger." in text


def _backup(path: str) -> str:
    return f"/app/local/k1/backups/s1-j7/0-{path.rpartition('/')[2]}"


def _with_missing(*missing: str, good: bool = True, cause: str = "foreign") -> Blocking:
    """A try stopped on a.bean (another program's file) while the files `missing` are absent: on a drive without the
    swap a power loss in the middle of a replace can leave them so (§6.8; S0071 red team F2). `good`: the engine found
    their backups holding the old versions (`backup`: its path, when the engine found it good)."""
    files = ("/L/inc/a.bean", "/L/prices.bean", "/L/elsewhere/b.bean", "/L/d.bean", *(f"/L/{m}" for m in missing))
    journal = Journal(J.journal_dir, J.name, True, "k1", "lin1", tuple(JournalFile(f, f, False) for f in files))
    inspection = (
        InspectedFile("/L/inc/a.bean", False, True, SEEN, (), None, _backup("a.bean")),
        InspectedFile("/L/prices.bean", True, True, None, (), None),  # created, not there: never "missing"
        *(InspectedFile(f"/L/{m}", False, True, None, (), None, _backup(m) if good else None) for m in missing),
        InspectedFile("/L/elsewhere/b.bean", False, False, None, (), None, _backup("b")),  # folder not there: unknown
        InspectedFile("/L/d.bean", False, True, None, (), errno.EIO, _backup("d")),  # the look failed: not known
    )
    return Blocking(journal, "stopped", cause, "/L/inc/a.bean", inspection=inspection)


def test_a_replaced_file_found_missing_is_named_on_the_screen_and_in_the_keep_confirmation() -> None:
    """Keep leaves a missing file missing (ADR-0068 D2), so the user is told before choosing it (§11)."""
    b = _with_missing("main.bean")
    assert blocked_screen(b, WS).message == (
        "a.bean has an unfinished save from Personal that could not be undone. "
        "main.bean is missing now. Finzytrack has its old version in its backup."
    )
    assert keep_confirmation(b, WS).endswith(  # S0161 (DS-F3): the backup by its path, and how long it is kept
        " main.bean is missing now and will stay missing. Its old version is only in Finzytrack's backup: "
        "/app/local/k1/backups/s1-j7/0-main.bean. Finzytrack keeps backups only for the last 16 saves you chose to "
        "keep, so copy that file to a safe place if you need it."
    )
    two = _with_missing("main.bean", "c.bean")
    assert "main.bean and c.bean are missing now. Finzytrack has their old versions in its backup." in (
        blocked_screen(two, WS).message
    )
    assert (
        "main.bean and c.bean are missing now and will stay missing. Their old versions are only in Finzytrack's "
        "backups: /app/local/k1/backups/s1-j7/0-main.bean, /app/local/k1/backups/s1-j7/0-c.bean. Finzytrack keeps "
        "backups only for the last 16 saves you chose to keep, so copy those files to a safe place if you need them."
    ) in keep_confirmation(two, WS)
    nothing_missing = _with_missing()
    assert "missing" not in blocked_screen(nothing_missing, WS).message
    assert "missing" not in keep_confirmation(nothing_missing, WS)


@pytest.mark.parametrize("cause", ["foreign", "backup_bad"])
def test_a_missing_file_whose_backup_is_not_known_good_is_named_without_promising_the_backup(cause: str) -> None:
    """S0071 round 2 (R2-1): a try that stops `backup_bad` at the missing file, or never reached its backup; the
    engine names no `backup`, so neither text claims one (and nothing else says "backup")."""
    b = _with_missing("main.bean", good=False, cause=cause)
    screen, keep = blocked_screen(b, WS).message, keep_confirmation(b, WS)
    assert screen.endswith(" main.bean is missing now."), screen
    assert keep.endswith(" main.bean is missing now and will stay missing."), keep
    assert "backup" not in screen
    assert "backup" not in keep
    mixed = _with_missing("main.bean", "c.bean", good=False)
    mixed = Blocking(
        mixed.journal,
        "stopped",
        "foreign",
        mixed.path,
        inspection=tuple(
            replace(i, backup=_backup("c.bean")) if i.path == "/L/c.bean" else i for i in mixed.inspection or ()
        ),
    )
    assert blocked_screen(mixed, WS).message.endswith(
        " c.bean is missing now. Finzytrack has its old version in its backup. main.bean is missing now."
    )
    assert keep_confirmation(mixed, WS).endswith(
        " c.bean is missing now and will stay missing. Its old version is only in Finzytrack's backup: "
        "/app/local/k1/backups/s1-j7/0-c.bean. Finzytrack keeps backups only for the last 16 saves you chose to "
        "keep, so copy that file to a safe place if you need it. main.bean is missing now and will stay missing."
    )


def test_the_delete_confirmations() -> None:
    assert "the other program's version of accounts.beancount" in delete_kept_confirmation(
        "/L/accounts.beancount", "accounts.beancount.kept-s1-j7"
    )
    assert delete_created_confirmation("prices.bean") == (
        "Delete prices.bean? This cannot be undone. Then Finzytrack tries again to undo the unfinished save."
    )


def test_S0191_a_delete_confirmation_says_the_press_tries_the_undo_again() -> None:
    """The press runs the delete, then every journal still `.open` is tried (S0062's order): the confirmation names
    that second half, so the press changes nothing the user was not told of."""
    text = delete_kept_confirmation("/L/a.bean", "/L/a.bean.kept-s1")
    assert text.endswith("This cannot be undone. Then Finzytrack tries again to undo the unfinished save.")


def test_S0191_a_failed_action_claims_neither_done_nor_not_done() -> None:
    """IMP-0078: the engine's `failed` can follow the rename or the removal (then a folder sync failed)."""
    text = action_text(ActOutcome("failed", None, None, None, 5))
    assert text == "Finzytrack could not finish this. It may or may not have happened."


def test_S0191_a_refusal_for_another_reason_does_not_claim_nothing_changed() -> None:
    """The same press tries every other journal, which may undo other saves."""
    text = action_text(ActOutcome("refused", "not_in_record", None, None, None))
    assert text == "Finzytrack did not do this. Press Retry."


def test_an_action_refused_because_the_bytes_changed() -> None:
    text = action_text(ActOutcome("refused", "changed", "/L/x", None, None))
    assert text is not None
    assert "changed after you looked at it" in text
    assert action_text(ActOutcome("done", None, None, None, None)) is None


def test_the_reopen_text_after_a_created_path_does_not_promise_an_undo() -> None:
    assert "undo" in REOPEN
    text = reopen_after_created("/L/prices.bean")
    assert "undo" not in text
    assert "It will ask you about prices.bean, which it was creating." in text


def test_a_folder_that_is_not_the_one_saved_in_says_drive_or_folder() -> None:
    """S0089 round 2 (red team M1, verifier F4): `wrong_drive` covers another drive, a folder made again on the same
    drive, and a creation time moved back by a copy tool; one text for all, naming the folder, with both ways out."""
    b = Blocking(J, "stopped", "wrong_drive", "/mnt/USB/L/accounts.beancount", "/mnt/USB/L")
    screen = blocked_screen(b, WS)
    assert screen.message == (
        "Finzytrack could not undo an unfinished save in Personal. The folder /mnt/USB/L is not the one Finzytrack "
        "saved accounts.beancount in: it is on another drive, or the folder was made again or changed since. If the "
        "drive that held your ledger is not plugged in, plug it in, then press Retry. Otherwise choose Keep the files "
        "as they are now."
    )
    assert screen.actions == ("retry", "stay_or_back", "keep")


def test_a_drive_finzytrack_cannot_identify_says_to_plug_in_the_right_one() -> None:
    """S0089 (BL-0188; owner, 2026-11-08: "blocks that workspace with a message naming the drive ('plug in the drive
    that held your ledger, then Retry')"): the drive is named by the folder at which it is mounted now."""
    b = Blocking(J, "stopped", "unknown_drive", "/mnt/USB/L/accounts.beancount", "/mnt/USB/L")
    screen = blocked_screen(b, WS)
    assert "Finzytrack cannot identify the drive at /mnt/USB/L" in screen.message
    assert screen.message.startswith("Finzytrack could not undo an unfinished save in Personal.")
    assert screen.message.endswith("Plug in the drive that held your ledger, then press Retry.")


def test_a_missing_file_without_evidence_names_where_its_old_version_is() -> None:
    """S0089 round 2 (owner, 2026-11-09: "otherwise it writes nothing and blocks, telling the user where the kept copy
    is"): the file, its drive's folder, and the backup to copy by hand; Keep stays offered."""
    b = Blocking(
        J, "stopped", "missing_unconfirmed", "/mnt/USB/L/accounts.beancount", "/app/local/k1/backups/s1-j7/0-a"
    )
    screen = blocked_screen(b, WS)
    assert screen.message == (
        "Finzytrack could not undo an unfinished save in Personal. accounts.beancount is missing on the drive at "
        "/mnt/USB/L, and nothing else on that drive shows that it is the drive that held your ledger, so Finzytrack "
        "did not put the file back. If it is that drive, copy /app/local/k1/backups/s1-j7/0-a "
        "(the old version Finzytrack kept) to /mnt/USB/L/accounts.beancount, then press Retry. Otherwise plug in "
        "the drive that held your ledger, then press Retry, or choose Keep the files as they are now."
    )
    assert screen.actions == ("retry", "stay_or_back", "keep")


@pytest.mark.parametrize(
    ("cause", "says"),
    [
        ("wrong_drive", "At least one of these files is not in the folder Finzytrack saved it in"),
        ("unknown_drive", "Finzytrack cannot identify the drive with at least one of these files"),
    ],
)
def test_keep_on_another_drive_says_the_save_will_not_be_undone_there(cause: str, says: str) -> None:
    """Verifier questions (S0089 round 1): `unknown_drive` says "cannot identify", not "cannot reach"; a journal may
    name folders on several drives, so the sentence does not speak of one drive for all of its files."""
    text = keep_confirmation(Blocking(J, "stopped", cause, "/L/accounts.beancount", "/L"), WS)
    assert says in text
    assert "will not undo the save there, now or later" in text


@pytest.mark.parametrize("reason", ["wrong_drive", "unknown_drive"])
def test_a_delete_refused_on_another_drive_says_to_plug_in_the_right_one(reason: str) -> None:
    text = action_text(ActOutcome("refused", reason, "/L", None, None))
    assert text is not None
    assert text.endswith("Plug in the drive that held your ledger, then press Retry.")
    if reason == "wrong_drive":  # round 2: the folder, not only the drive, may be another
        assert text.startswith("This file is not in the folder Finzytrack saved it in")


def _on_another_drive(cause: str) -> Blocking:
    """BL-0220 V2-3 (S0089 final verifier): the right FAT stick read after a UTC-offset change is `wrong_drive`, and a
    power loss may have left `main.bean` missing on it. The folder is not checked, so the engine shows no file there
    (`reachable` False), but it read each backup again: `main.bean`'s holds the old version (`backup`), `a.bean`'s
    could not be confirmed, `prices.bean` was being created (no backup); `/mnt/finance/b.bean` is on a drive that
    matches and is there."""
    files = ("/mnt/USB/L/main.bean", "/mnt/USB/L/a.bean", "/mnt/USB/L/prices.bean", "/mnt/finance/b.bean")
    journal = Journal(J.journal_dir, J.name, True, "k1", "lin1", tuple(JournalFile(f, f, False) for f in files))
    inspection = (
        InspectedFile("/mnt/USB/L/main.bean", False, False, None, (), None, _backup("main.bean")),
        InspectedFile("/mnt/USB/L/a.bean", False, False, None, (), None, None),
        InspectedFile("/mnt/USB/L/prices.bean", True, False, None, (), None),
        InspectedFile("/mnt/finance/b.bean", False, True, SEEN, (), None, _backup("b.bean")),
    )
    return Blocking(journal, "stopped", cause, "/mnt/USB/L/main.bean", "/mnt/USB/L", inspection=inspection)


@pytest.mark.parametrize("cause", ["wrong_drive", "unknown_drive"])
def test_a_drive_stop_names_the_backup_of_each_file_on_that_drive(cause: str) -> None:
    """BL-0220 V2-3: Keep is the way out of a drive stop on the right stick (a zone change on FAT), and a file a power
    loss left missing there stays missing, so the screen and Keep's confirmation say where its old version is. Only a
    backup the engine read again and found holding the old version is named; a file on a drive that matches is not
    concerned, and a file the save was creating has none."""
    b = _on_another_drive(cause)
    where = _backup("main.bean")
    screen, keep = blocked_screen(b, WS).message, keep_confirmation(b, WS)
    assert screen.endswith(  # S0100 (BL-0223 F2-F4): the folder, the other files, the drive checked first
        f" If main.bean is missing from its folder, its old version is in {where}. {OTHERS} {CHECK_DRIVE}"
    ), screen
    assert keep.endswith(
        f" If main.bean is missing from its folder, it will stay missing. Its old version is in {where}. Finzytrack "
        f"keeps backups only for the last {KEPT_BACKUPS} saves you chose to keep, so copy that file to a "
        f"safe place if you need it. {OTHERS} {CHECK_DRIVE}"
    ), keep  # S0161 round 1, L2: the drive stop's Keep says the backup is trimmed too (DS-F3)
    for text in (screen, keep):
        assert text.count("/app/local/k1/backups/") == 1, text  # not a.bean's (not confirmed), not b.bean's
        assert "a.bean is missing" not in text
        assert "prices.bean is missing" not in text


OTHERS = (
    "Other files of this save may hold its new version, so copying back only a missing file can leave your ledger "
    "part old, part new."
)
CHECK_DRIVE = "Before you copy a file back, check that the drive is the one you saved on."


@pytest.mark.parametrize("cause", ["wrong_drive", "unknown_drive"])
def test_S0100_BL0223_a_save_of_one_file_has_no_other_files_sentence(cause: str) -> None:
    """BL-0223 (F2), must not pass: the warning about the other files is said only when the save has other files."""
    b = _on_another_drive(cause)
    assert b.inspection is not None
    one = replace(b, journal=replace(b.journal, files=b.journal.files[:1]), inspection=b.inspection[:1])
    screen, keep = blocked_screen(one, WS).message, keep_confirmation(one, WS)
    for text in (screen, keep):
        assert OTHERS not in text, text
        assert text.endswith(CHECK_DRIVE), text
        assert "on the drive that held your ledger, its old version" not in text  # F4


@pytest.mark.parametrize("cause", ["wrong_drive", "unknown_drive"])
def test_S0100_BL0223_no_backup_sentence_no_drive_check(cause: str) -> None:
    """@regression-guard (holds on 437d6298). Must not pass: with no backup named there is nothing to copy back, so no
    check of the drive is asked."""
    b = _on_another_drive(cause)
    assert b.inspection is not None
    none = replace(b, inspection=tuple(replace(i, backup=None) for i in b.inspection))
    for text in (blocked_screen(none, WS).message, keep_confirmation(none, WS)):
        assert CHECK_DRIVE not in text
        assert OTHERS not in text


def test_BL0261_an_engine_without_a_port_names_the_platform_not_a_missing_data_folder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BL-0261 (S0112, S0125): on an OS without a port the engine refuses `engine.unsupported_platform`; the screen
    names the system and offers no Retry (it cannot help), and never says the data folder was removed."""
    import platform

    monkeypatch.setattr(platform, "system", lambda: "FreeBSD")
    screen = not_recovered_screen(NotRecovered(None, None, "engine.unsupported_platform"))
    assert screen.message == "Finzytrack cannot open or save ledgers on FreeBSD."
    assert screen.actions == ()


def test_S0150_on_windows_the_refusal_is_the_refused_placeholder_mode_never_windows_unsupported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """S0150 round 1 (V1, M1): Windows is ported, so there `engine.unsupported_platform` comes only from a refused
    placeholder-mode pin (ADR-0070). Must not pass: the screen says Windows is not supported yet."""
    import platform

    monkeypatch.setattr(platform, "system", lambda: "Windows")
    screen = not_recovered_screen(NotRecovered(None, None, "engine.unsupported_platform"))
    assert screen.message == (
        "Finzytrack cannot open or save ledgers on this computer: Windows did not let its ledger engine read cloud "
        "files (OneDrive and other sync apps) as plain files."
    )
    assert "yet" not in screen.message
    assert screen.actions == ()


# -- S0148 (BL-0284): a held file at recovery's try ------------------------------------------------------------------


def test_S0148_on_windows_a_try_that_met_a_held_file_says_another_program_is_using_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On Windows `EBUSY` is the engine's in-use error: the screen keeps its row (not undone yet, Retry) and names the
    file another program holds, with what to do."""
    from app.platform.engine_jobs import recovery_text

    monkeypatch.setattr(recovery_text, "holds_are_in_use", lambda: True)
    b = Blocking(J, "failed", "io_error", "/L/accounts.beancount", None, None, errno.EBUSY)
    screen = blocked_screen(b, WS)
    assert screen.message == (
        "accounts.beancount has an unfinished save from Personal that Finzytrack has not undone yet. Another program "
        "is using /L/accounts.beancount, for example an editor, antivirus or OneDrive. Close that program or wait a "
        "moment, then press Retry."
    )
    assert screen.actions == blocked_screen(replace(b, errno=errno.EIO), WS).actions


@pytest.mark.parametrize(("windows", "err"), [(False, errno.EBUSY), (True, errno.EACCES), (True, errno.EIO)])
def test_S0148_must_not_pass_another_error_or_posixs_ebusy_is_never_told_in_use(
    monkeypatch: pytest.MonkeyPatch, windows: bool, err: int
) -> None:
    """Must not pass: macOS's and Linux's own `EBUSY` (a mount point) and every other error keep the system's answer."""
    from app.platform.engine_jobs import recovery_text

    monkeypatch.setattr(recovery_text, "holds_are_in_use", lambda: windows)
    message = blocked_screen(Blocking(J, "failed", "io_error", "/L/a.bean", None, None, err), WS).message
    assert "Another program is using" not in message
    assert os.strerror(err) in message


@pytest.mark.parametrize(("plat", "held"), [("darwin", False), ("linux", False), ("win32", True)])
def test_S0148_V1_the_in_use_rule_is_windows_only_by_the_platform_itself(
    monkeypatch: pytest.MonkeyPatch, plat: str, held: bool
) -> None:
    """S0148 round 1, V1: the predicate itself, not patched: only on Windows is a try's `EBUSY` told in use; on macOS
    and Linux (a busy mount point) the system's answer stays."""
    import sys

    from app.platform.engine_jobs import recovery_text

    monkeypatch.setattr(sys, "platform", plat)
    assert recovery_text.holds_are_in_use() is held
    message = blocked_screen(Blocking(J, "failed", "io_error", "/L/a.bean", None, None, errno.EBUSY), WS).message
    assert ("Another program is using" in message) is held
    assert (os.strerror(errno.EBUSY) in message) is not held


def test_S0161_keeps_count_is_the_history_trims() -> None:
    """DS-F3: Keep's confirmation says how many kept saves keep their backups; the engine's trim decides it (§6.5).
    Read from the engine's source, since the sidecar never imports the engine (ADR-0054)."""
    import re
    from pathlib import Path

    from app.platform.engine_jobs import recovery_text

    src = Path(__file__).resolve().parents[3] / "engine/src/ledger_engine/ledger/core/history.py"
    found = re.search(r"^KEEP: Final = (\d+)$", src.read_text(encoding="utf-8"), re.M)
    assert found is not None
    assert int(found.group(1)) == recovery_text.KEPT_BACKUPS


def test_S0191_a_journal_whose_keep_did_not_happen_offers_keep_again_and_never_pushes_the_undo() -> None:
    """Not tried after a Keep that was refused, failed or cut (round 1 V3, RT-F1): the record may already be kept (the
    engine's `failed` after the rename, a cut call), so the screen claims no outcome of the Keep (the press's own
    `acted` does), says only what the run did (no undo was tried) and invites Keep again, never Retry as "the undo"."""
    b = Blocking(J, "failed", "keep_not_done", "/app/local/k1/journal", errno=5)
    screen = blocked_screen(b, WS)
    assert screen.message.startswith(
        "accounts.beancount has an unfinished save from Personal. Finzytrack did not try to undo it, because you chose "
        "to keep the files as they are now."
    )
    assert "could not read or change /app/local/k1/journal" in screen.message
    assert screen.message.endswith("To keep them, choose Keep the files as they are now again.")
    assert "keep" in screen.actions
    lost = blocked_screen(Blocking(J, "failed", "keep_not_done"), WS).message
    assert lost == (
        "accounts.beancount has an unfinished save from Personal. Finzytrack did not try to undo it, because you chose "
        "to keep the files as they are now. To keep them, choose Keep the files as they are now again."
    )
    for text in (screen.message, lost):
        assert "Retry" not in text
        assert "undoing" not in text
        assert "not undone yet" not in text
