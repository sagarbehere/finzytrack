"""What the user reads about recover-all and its blocked screen (S0062; `design/specs/engine-jobs.md` §8.1
"Afterwards", §11's blocked-screen rows, §15; ADR-0063's text and its "Keep the files as they are now").

Pure: words from a `recovery.Report`'s parts and the workspace's display name (the registry's; the caller passes it).
The screen that shows them is M2's (BL-0092); the open that raises `RECOVERY_BLOCKED` is BL-0152/BL-0154's. Each
text is short and plain, for readers whose first language is not English. Files are named by their file name; a
folder, a kept copy and an entry the user must act on by its full path.

**Actions** are named, not worded, so the screen can place them (`Action`): `retry`; `stay_or_back` ("Stay" or "Back
to <previous workspace>" at a switch, "Open another workspace" at boot, §9.1, §9.2); `keep` ("Keep the files as they
are now"); `show_both` and `delete_kept` (the kept copy; Delete only after Show both); `show_it` and `delete_created`
(a file at a created path; Delete only after Show it). The rule "only after the user saw it" is the screen's; the
engine refuses any delete whose bytes differ from the SHA-256 the report showed.
"""

from __future__ import annotations

import errno as errnos
import os
import platform
import sys
from dataclasses import dataclass
from typing import Final, Literal

from app.platform.engine import ActOutcome, InspectedFile
from app.platform.engine_jobs.recovery import ENGINE_STOPPED, KEEP_NOT_DONE, UNREADABLE, Blocking, NotRecovered
from app.platform.engine_paths import folder_of, last_name

type Action = Literal["retry", "stay_or_back", "keep", "show_both", "delete_kept", "show_it", "delete_created"]

BASE: Final[tuple[Action, ...]] = ("retry", "stay_or_back", "keep")


@dataclass(frozen=True, slots=True)
class Screen:
    message: str
    actions: tuple[Action, ...]


def _name(path: str | None) -> str:
    return "A ledger file" if not path else last_name(path)


def _file_of(b: Blocking) -> str | None:
    return b.path or (b.journal.files[0].path if b.journal.files else None)


KEPT_COPY_CAUSES: Final = frozenset({"kept_copy", "displaced", "outside_save_in_temp"})
"""Causes whose screen is the kept-copy row: an outside save Finzytrack moved to a kept name (§6.4)."""
CREATED: Final = "created_path_taken"
PERMISSION: Final = "permission"
MISSING_UNCONFIRMED: Final = "missing_unconfirmed"
DRIVE_CAUSES: Final = frozenset({"wrong_drive", "unknown_drive", MISSING_UNCONFIRMED})
"""A folder of the journal is on another drive than the one the save wrote on, or on one with no UUID (S0089)."""
PLUG_IN: Final = "Plug in the drive that held your ledger, then press Retry."


def undone_notice(workspace: str) -> str:
    """§11 "recovery done"."""
    return f"Finzytrack undid an interrupted save in {workspace}."


def _kept_names(b: Blocking) -> list[str]:
    path = b.path
    for i in b.inspection or ():
        if path is None or i.path == path:
            names = [k.path for k in i.kept]
            if names:
                return names
    return []


def _missing(b: Blocking) -> tuple[list[str], list[str]]:
    """The replaced files a stopped try found absent, by name: those whose backup the engine found holding the old
    version (`InspectedFile.backup`), then the others. On a drive without the swap a power loss can leave a file
    missing (§6.8); Keep leaves it missing, so the screen and the Keep confirmation name it (S0071 red team F2), and
    they promise the backup only where it was checked (round 2, R2-1: a try that stops `backup_bad` there). A file the
    save was creating, or one whose folder is not there or could not be read, is not counted."""
    absent = _absent(b)
    return [_name(i.path) for i in absent if i.backup], [_name(i.path) for i in absent if not i.backup]


def _absent(b: Blocking) -> list[InspectedFile]:
    return [i for i in b.inspection or () if not i.created and i.reachable and i.now is None and i.errno is None]


def _are(names: list[str]) -> str:
    """ "main.bean is", "a.bean and main.bean are", "a.bean, b.bean and main.bean are"."""
    if len(names) == 1:
        return f"{names[0]} is"
    return f"{', '.join(names[:-1])} and {names[-1]} are"


def _missing_now(b: Blocking) -> str:
    """§11's sentences for the stop screen when a replaced file is absent ("" when none is)."""
    good, other = _missing(b)
    text = ""
    if good:
        old = "its old version" if len(good) == 1 else "their old versions"
        text += f" {_are(good)} missing now. Finzytrack has {old} in its backup."
    if other:
        text += f" {_are(other)} missing now."
    return text


KEPT_BACKUPS: Final = 16
"""The `.kept` saves whose backups the history trim keeps per workspace (engine-jobs §6.5; the engine's
`ledger_engine.ledger.core.history.KEEP`, held equal by `test_recovery_text`)."""


def _missing_kept(b: Blocking) -> str:
    """§11's sentences for Keep's confirmation when a replaced file is absent ("" when none is). The backup is named by
    its path and is not kept for ever: the history trim deletes a kept save's backups at the first landed save after
    16 newer saves were kept (S0161, M1b data-safety red team DS-F3; owner, 2026-11-27: "Say it in the text")."""
    backups = [i.backup for i in _absent(b) if i.backup]
    good, other = _missing(b)
    text = ""
    if good:
        one = len(good) == 1
        old = "Its old version is" if one else "Their old versions are"
        where = "backup" if one else "backups"
        files = "that file" if one else "those files"
        them = "it" if one else "them"
        text += (
            f" {_are(good)} missing now and will stay missing. {old} only in Finzytrack's {where}: "
            f"{', '.join(backups)}. Finzytrack keeps backups only for the last {KEPT_BACKUPS} saves you chose to "
            f"keep, so copy {files} to a safe place if you need {them}."
        )
    if other:
        text += f" {_are(other)} missing now and will stay missing."
    return text


def _behind_the_drive(b: Blocking) -> list[tuple[str, str]]:
    """For a drive stop (`wrong_drive`, `unknown_drive`): each replaced file in a folder the engine did not look into
    (`reachable` False), with the backup it read again and found holding the old version (S0090, BL-0220 V2-3). The
    engine cannot say whether such a file is missing (the folder may be another drive's), but on the right drive (a
    FAT stick read after a time-zone change) it may be, and Keep then leaves it missing: so the texts say where its
    old version is, as a condition. A file whose backup is not known good is not named."""
    if b.cause not in ("wrong_drive", "unknown_drive"):
        return []
    return [(_name(i.path), i.backup) for i in b.inspection or () if not i.reachable and not i.created and i.backup]


DRIVE_BACKUP_OTHERS: Final = (
    "Other files of this save may hold its new version, so copying back only a missing file can leave your ledger "
    "part old, part new."
)
"""S0100 (BL-0223 F2): said after the backups when the save has files beside those named."""
DRIVE_BACKUP_CHECK: Final = "Before you copy a file back, check that the drive is the one you saved on."
"""S0100 (BL-0223 F3): a twin or backup stick may be plugged in at the same place."""


def _drive_backup_tail(b: Blocking, named: int) -> str:
    """After the backups a drive stop names (S0100, BL-0223): the other files of the save (F2), then the drive to
    check before copying (F3). No promise that the listed old versions return the whole ledger: some of the other files
    may have no checked backup, and a created file may stand where the save was making it."""
    if not named:
        return ""
    others = f" {DRIVE_BACKUP_OTHERS}" if len(b.journal.files) > named else ""
    return f"{others} {DRIVE_BACKUP_CHECK}"


def _drive_backups(b: Blocking) -> str:
    """F4 (S0100): "from its folder", which holds for a folder on the computer's own disk too."""
    named = _behind_the_drive(b)
    listed = "".join(
        f" If {name} is missing from its folder, its old version is in {backup}." for name, backup in named
    )
    return listed + _drive_backup_tail(b, len(named))


def _drive_backups_kept(b: Blocking) -> str:
    named = _behind_the_drive(b)
    listed = "".join(
        f" If {name} is missing from its folder, it will stay missing. Its old version is in {backup}."
        for name, backup in named
    )
    if not named:
        return listed + _drive_backup_tail(b, 0)
    # S0161 round 1, L2: the same `.kept` save's backups are trimmed like any kept save's (DS-F3)
    tail = (
        f" Finzytrack keeps backups only for the last {KEPT_BACKUPS} saves you chose to keep, so copy "
        f"{'that file' if len(named) == 1 else 'those files'} to a safe place if you need "
        f"{'it' if len(named) == 1 else 'them'}."
    )
    return listed + tail + _drive_backup_tail(b, len(named))


def _kept_copy(b: Blocking, workspace: str) -> Screen:
    """§11's kept-copy row (owner, 2026-10-29: "Offer to delete it (Recommended)"). Which of the two moved the outside
    save to its kept name is known only for a copy this try made (`displaced`, `outside_save_in_temp`: while undoing);
    one found when the try began may come from the save or from an earlier try, so it says both (S0062)."""
    file = _name(_file_of(b))
    when = (
        "undoing an unfinished change"
        if b.cause in ("displaced", "outside_save_in_temp")
        else "saving or undoing a change"
    )
    kept = _kept_names(b)
    copy = " and ".join(kept) if kept else f"a file next to {file} whose name contains .kept-"
    message = (
        f"Another program changed {file} while Finzytrack was {when} in {workspace}. "
        f"Finzytrack kept the other program's version as {copy}. Compare the two files. "
        "To undo Finzytrack's unfinished change, delete the kept copy and press Retry. "
        "To keep the files as they are now, choose Keep the files as they are now, "
        "then delete or move the kept copy before you use the ledger."
    )
    return Screen(message, (*BASE, "show_both", "delete_kept"))


def _created(b: Blocking) -> Screen:
    """§11's created-path row (owner, 2026-10-30: "Never remove it (Recommended)"; the owner's text)."""
    message = (
        f"Finzytrack was creating {_name(b.path)} when the save was interrupted. It cannot tell whether this file "
        "holds that unfinished change or another program's file, so it left it alone. Look at it; if you don't want "
        "it, delete it and press Retry, or choose Keep the files as they are now."
    )
    return Screen(message, ("show_it", "delete_created", *BASE))


def _permission(b: Blocking, workspace: str) -> Screen:
    """§11's ACL row for an undo (owner, 2026-10-30: "Allowlist (Recommended)", "Any subject (Recommended)") and §15's
    entry added during a save: the folder's entry while it is there; then the file that inherited it."""
    head = f"Finzytrack could not undo an unfinished save in {workspace}."
    where = b.entry or b.path
    if b.detail is not None and where is not None:
        return Screen(
            f"{head} The folder {where} has a permission entry (ACL) that stops Finzytrack from saving safely: "
            f"{b.detail}. Remove that entry, then press Retry.",
            BASE,
        )
    target = where or "the file"
    return Screen(
        f"{head} Finzytrack has no permission to change {target}. Check its permissions, then press Retry.", BASE
    )


def _drive(b: Blocking, workspace: str) -> Screen:
    """The owner's row for a journal whose drive is not at its path (2026-11-08, "Volume ID in journal
    (Recommended)": "blocks that workspace with a message naming the drive ('plug in the drive that held your ledger,
    then Retry')"). The drive is named by the folder where it is mounted now (`entry`)."""
    head = f"Finzytrack could not undo an unfinished save in {workspace}."
    where = b.entry or "its folder"
    file = _name(_file_of(b))
    if b.cause == "wrong_drive":  # round 2 (red team M1, verifier F4): another drive, or the folder made or changed
        return Screen(
            f"{head} The folder {where} is not the one Finzytrack saved {file} in: it is on another drive, or the "
            "folder was made again or changed since. If the drive that held your ledger is not plugged in, plug it "
            "in, then press Retry. Otherwise choose Keep the files as they are now.",
            BASE,
        )
    if b.cause == MISSING_UNCONFIRMED:  # round 2 (owner, 2026-11-09: "Evidence for missing (Recommended)")
        path = b.path or "the file"
        folder = folder_of(path) or "its folder"
        return Screen(
            f"{head} {file} is missing on the drive at {folder}, and nothing else on that drive shows that it is the "
            "drive that held your ledger, so Finzytrack did not put the file back. If it is that drive, copy "
            f"{b.entry or 'its backup'} (the old version Finzytrack kept) to {path}, then press Retry. Otherwise plug "
            "in the drive that held your ledger, then press Retry, or choose Keep the files as they are now.",
            BASE,
        )
    middle = f"Finzytrack cannot identify the drive at {where}, so it cannot tell whether it held {file}."
    return Screen(f"{head} {middle} {PLUG_IN}", BASE)


def _stopped(b: Blocking, workspace: str) -> Screen:
    """ADR-0063's text for a journal that could not be undone."""
    if b.cause == UNREADABLE:
        return Screen(
            "Finzytrack cannot read the record of an unfinished save, so it cannot tell which files it changed. "
            "No workspace opens until you press Retry or choose Keep the files as they are now.",
            BASE,
        )
    return Screen(
        f"{_name(_file_of(b))} has an unfinished save from {workspace} that could not be undone.",
        BASE,
    )


def system_answer(code: int) -> str:
    """The system's answer in its own words (`strerror`), as §11 asks: "says what the system answered"."""
    return os.strerror(code)


APP_FOLDER_MISSING: Final = "engine.app_folder_missing"
"""The engine's refusal of a recovery op in an app folder that is not the one of the start (S0102, BL-0244)."""
APP_FOLDER_CAUSES: Final = frozenset({APP_FOLDER_MISSING, "app_folder_missing"})
"""The refusal, or the scheduler's failure for a fresh engine the lock wait refused for the same reason (`not_tried`,
`why_not_listed`; S0102 round 1), or the reason of a recover-all job that ended `ENGINE_UNAVAILABLE` with no report
(`recovery.blocking_for`: the lock wait found the folder gone; S0159, BL-0248)."""
APP_FOLDER_GONE: Final = (
    "Its data folder was removed or replaced while Finzytrack was open. Quit Finzytrack and open it again."
)


def in_use(name: str, then: str = "try again") -> str:
    """What a held file is told (S0148, BL-0284; owner, 2026-11-21: one clear "in use, try again" text naming the
    file, no retry): the save's `in_use` (`save_text`) and recovery's try on Windows. `name`: the file or folder."""
    return (
        f"Another program is using {name}, for example an editor, antivirus or OneDrive. Close that program or wait "
        f"a moment, then {then}."
    )


def not_downloaded(name: str) -> str:
    """What a ledger file only in the cloud that Windows could not download is told (S0149, BL-0283; owner,
    2026-11-21, change D, and 2026-11-22: every sync app alike, "word the text accordingly"): the save's, the open's
    and Copy's `cloud_unavailable`. `name`: the file. It names no cause Windows did not give: the sync app may be
    offline, closed, paused or signed out (`ERROR_CLOUD_FILE_PROVIDER_NOT_RUNNING` and its kin)."""
    return f"{cloud_only_fact(name)} {CLOUD_ONLY_STEP}"


def cloud_only_fact(name: str) -> str:
    """`not_downloaded`'s first sentence alone, what happened (S0205 verifier V2: the focus check's answer gives the
    step once, as its next step)."""
    return f"{name} is only in the cloud (OneDrive or another sync app), and Windows could not download it."


CLOUD_ONLY_STEP: Final = "Check that you are online and that the sync app is running, then try again."
"""`not_downloaded`'s second sentence: what to do."""


def holds_are_in_use() -> bool:
    """On Windows a try's `EBUSY` is the engine's `InUseError` (a sharing violation: another program holds the file;
    S0148; also a rename over a file the try had checked, refused `ACCESS_DENIED`, which the engine raises as it: owner,
    2026-11-22: "Fix it"); on macOS and Linux it is the system's own (a mount point in use), told in its own words."""
    return sys.platform == "win32"


def keep_not_done(b: Blocking, workspace: str) -> str:
    """§11's `msg:recovery.keep_not_done` (S0191, round 1 V3): the journal was not tried after a Keep that was refused,
    failed or lost. The Keep may have happened (the engine's `failed` after the rename, a lost call: the press's own
    `acted` says "may or may not"), so this claims only what the run did (no undo tried) and invites Keep again, which
    is right either way (a kept record refuses it as already resolved); never Retry as the way on (it undoes). The
    file named is the journal's own first file: `b.path` is where the engine's Keep failed (its journal folder)."""
    file = _name(b.journal.files[0].path if b.journal.files else None)
    message = (
        f"{file} has an unfinished save from {workspace}. Finzytrack did not try to undo it, because you chose to keep "
        "the files as they are now."
    )
    if b.errno is not None:
        message += f" Finzytrack could not read or change {b.path or file}: {system_answer(b.errno)}."
    return message + " To keep them, choose Keep the files as they are now again."


KEEP_NOT_DONE_NEXT_STEP: Final = "Read the details, then choose what to do."
"""The next step of a `keep_not_done` screen (round 1 V3) in place of the registry's "... then press Retry."."""


def _not_undone(b: Blocking, workspace: str) -> Screen:
    """§11's row for `cancelled`, `failed` and `not_tried`; for `failed` with an error, the file, the entry that
    failed when it is not the file, and the system's answer (S0061 rounds 5-7), with the read-only-drive wording for
    `EROFS` (red team r8 F1) and the ACL way out for a permission error (§15)."""
    if b.reason == "failed" and b.cause == KEEP_NOT_DONE:  # S0191: not tried after a Keep that did not happen
        return Screen(keep_not_done(b, workspace), BASE)
    file = _name(_file_of(b))
    message = f"{file} has an unfinished save from {workspace} that Finzytrack has not undone yet."
    if b.cause in APP_FOLDER_CAUSES:
        message += f" {APP_FOLDER_GONE}"
    elif b.reason == "failed" and b.cause == ENGINE_STOPPED:
        # S0191 round 2 V2-1: also a lost Delete the kept copy / Delete it, so the words name no one step
        message += " The ledger engine stopped while it was working on it. Press Retry to try again."
    elif b.reason == "failed" and b.errno is not None:
        where = b.entry or b.path or file
        if b.errno == errnos.EROFS:
            message += (
                f" The drive with {where} is read-only, so Finzytrack cannot undo the change there. "
                "Make the drive writable and press Retry, or choose Keep the files as they are now."
            )
        elif b.errno == errnos.EBUSY and holds_are_in_use():  # S0148 (BL-0284): another program holds it
            message += " " + in_use(where, "press Retry")
        else:
            message += f" Finzytrack could not read or change {where}: {system_answer(b.errno)}."
            if b.errno in (errnos.EACCES, errnos.EPERM):
                message += " Check its permissions."
            message += " Then press Retry."
    elif b.reason == "not_tried":
        message += " The ledger engine is not working. Press Retry when it works again."
    elif b.reason == "cancelled":
        message += " You cancelled it. Press Retry to undo it."
    elif b.reason == "failed":
        message += " Press Retry to try again."  # a step the engine refused (red team r1 O3)
    return Screen(message, BASE)


def blocked_screen(b: Blocking, workspace: str) -> Screen:
    """The blocked screen for one blocking journal (§11), `workspace` the display name of the journal's own
    workspace. A stopped try that found a replaced file absent says so after its row's text (`_missing_now`); a drive
    stop names each backup behind that drive (`_drive_backups`; S0090)."""
    if b.reason != "stopped":
        return _not_undone(b, workspace)
    if b.cause in KEPT_COPY_CAUSES:
        screen = _kept_copy(b, workspace)
    elif b.cause == CREATED:
        screen = _created(b)
    elif b.cause == PERMISSION:
        screen = _permission(b, workspace)
    elif b.cause in DRIVE_CAUSES:
        screen = _drive(b, workspace)
    else:
        screen = _stopped(b, workspace)
    return Screen(screen.message + _missing_now(b) + _drive_backups(b), screen.actions)


UNSUPPORTED_PLATFORM: Final = "engine.unsupported_platform"
"""The engine's refusal on an operating system without its file-system port (S0125, BL-0261), and on Windows since
S0150 only when Windows refused the engine's placeholder mode (ADR-0070)."""


def not_recovered_screen(n: NotRecovered) -> Screen:
    """Every open is blocked: a journal folder could not be listed, or recover-all never listed (fail closed)."""
    if n.why == UNSUPPORTED_PLATFORM:  # BL-0261: the platform, never "the data folder was removed"; Retry cannot help
        if platform.system() == "Windows":  # S0150 (BL-0087): Windows is ported; only a refused pin refuses there
            return Screen(
                "Finzytrack cannot open or save ledgers on this computer: Windows did not let its ledger engine read "
                "cloud files (OneDrive and other sync apps) as plain files.",
                (),
            )
        return Screen(f"Finzytrack cannot open or save ledgers on {platform.system() or 'this system'}.", ())
    if n.why in APP_FOLDER_CAUSES:  # S0102 (BL-0244): Retry would meet the same folder
        return Screen(f"Finzytrack could not check for unfinished saves. {APP_FOLDER_GONE}", ())
    if n.folder is not None and n.linked:  # S0077 (BL-0193): the way out is the user's, so the screen names it
        answer = f" ({system_answer(n.errno)})" if n.errno is not None else ""
        return Screen(
            f"{n.folder} is a link to another place{answer}. Finzytrack does not use its save records through a link, "
            "and it may hold an unfinished save. No workspace opens until it is a real folder again. "
            "Put the real folder back in its place, then press Retry. If there is no real folder (the link is a "
            "mistake, or its disk is gone), remove the link, then press Retry.",
            ("retry",),
        )
    if n.folder is not None:
        answer = f": {system_answer(n.errno)}" if n.errno is not None else ""
        return Screen(
            f"Finzytrack could not read its list of unfinished saves in {n.folder}{answer}. "
            "No workspace opens until it can. Press Retry.",
            ("retry",),
        )
    return Screen(
        "Finzytrack could not check for unfinished saves, so no workspace opens yet. Press Retry.",
        ("retry",),
    )


# -- confirmations ------------------------------------------------------------------------------------------------


def keep_confirmation(b: Blocking, workspace: str) -> str:
    """§8.1 "Afterwards", ADR-0063: it lists the files it releases; for `cancelled`, `failed` and `not_tried` it says
    Retry may still undo the save (review 7 L6); a kept copy stays and must be deleted or moved first (owner,
    2026-10-29); a replaced file a stopped try found absent stays missing, and its old version is only in the backup
    when the engine found it there (`_missing_kept`; S0071 red team F2, round 2 R2-1); after a drive stop, where each
    file's old version is if it is missing on the right drive (`_drive_backups_kept`; S0090)."""
    files = ", ".join(_name(f.path) for f in b.journal.files) or "the files of this save"
    text = (
        f"Keep the files as they are now? Finzytrack will stop trying to undo the unfinished save in {workspace} "
        f"and will not change these files: {files}."
    )
    if b.reason in ("cancelled", "failed", "not_tried"):
        text += " Finzytrack has not tried, or not finished, undoing this save. Retry may still undo it."
    if b.cause == "wrong_drive":  # S0089: Keep stops the undo for good, on the drive that held the files too
        text += (
            " At least one of these files is not in the folder Finzytrack saved it in, so Finzytrack will not "
            "undo the save there, now or later."
        )
    elif b.cause == "unknown_drive":
        text += (
            " Finzytrack cannot identify the drive with at least one of these files, so it will not undo the save "
            "there, now or later."
        )
    text += _missing_kept(b) + _drive_backups_kept(b)
    kept = _kept_names(b)
    if kept:
        text += f" The kept copy {' and '.join(kept)} stays. Delete or move it before you use the ledger."
    return text


TRIES_AGAIN: Final = "Then Finzytrack tries again to undo the unfinished save."
"""S0191: the press of a delete runs recover-all with the delete first, then every journal still `.open` is tried
(S0062's order): the owner's "delete it and press Retry" in one press, so its confirmation says the second half."""


def delete_kept_confirmation(file: str, kept: str) -> str:
    return f"Delete {kept}? It holds the other program's version of {_name(file)}. This cannot be undone. {TRIES_AGAIN}"


def delete_created_confirmation(file: str) -> str:
    return f"Delete {file}? This cannot be undone. {TRIES_AGAIN}"


ACTION_REFUSED: Final[tuple[tuple[str, str], ...]] = (
    ("changed", "The file changed after you looked at it, so Finzytrack did not delete it. Look at it again."),
    ("absent", "The file is no longer there."),
    ("not_open", "This unfinished save was already resolved."),
    ("unlisted", "Finzytrack could not read the folder of this unfinished save, so it did not do this. Press Retry."),
    ("path_moved", "The folder moved. Press Retry."),
    ("permission", "Finzytrack has no permission to change this folder. Check its permissions."),
    (
        "wrong_drive",
        "This file is not in the folder Finzytrack saved it in (another drive, or the folder changed). "
        "Plug in the drive that held your ledger, then press Retry.",
    ),
    (
        "unknown_drive",
        "Finzytrack cannot identify the drive with this file. "
        "Plug in the drive that held your ledger, then press Retry.",
    ),
)
"""What a refused action tells (`ActOutcome.reason`); any other reason gets `ACTION_REFUSED_OTHER`."""
ACTION_REFUSED_OTHER: Final = "Finzytrack did not do this. Press Retry."
"""S0191: no "and changed nothing": the same press tries every other journal, which may undo other saves."""
ACTION_FAILED: Final = "Finzytrack could not finish this. It may or may not have happened."
"""S0191 (IMP-0078): the engine's `failed` can come after the step that acted (Keep's rename, a delete's removal,
then a folder sync failed), and a lost call's outcome is not known, so the text claims neither."""


def action_text(outcome: ActOutcome) -> str | None:
    """None for an action that was done."""
    if outcome.outcome == "done":
        return None
    if outcome.outcome == "failed":
        return ACTION_FAILED
    return next((t for r, t in ACTION_REFUSED if r == outcome.reason), ACTION_REFUSED_OTHER)


# -- for the save (BL-0151 slice 4) -----------------------------------------------------------------------------

REOPEN: Final = (
    "Finzytrack could not finish your change. Reopen the workspace so Finzytrack can check your files and undo the "
    "unfinished change."
)
"""§11 "unfinished save in this session" (`WRITES_PAUSED {unfinished_save}`)."""


def reopen_after_created(file: str) -> str:
    """§11's Reopen text when the save's rollback stopped at a path it was creating (`created_path_taken`): Reopen
    will ask about that file, so the text does not promise to undo the change (red team r8 overflow 1)."""
    return (
        "Finzytrack could not finish your change. Reopen the workspace so Finzytrack can check your files. "
        f"It will ask you about {_name(file)}, which it was creating."
    )
