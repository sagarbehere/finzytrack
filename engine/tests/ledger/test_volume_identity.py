"""Recovery writes only on the drive the journal names (`design/specs/engine-jobs.md` §6.3 "Drive identity", §6.4,
§8.1 step 2, §11; ADR-0012 amendment of 2026-11-08; S0089, BL-0188), over the in-memory file system.

Owner, 2026-11-08, "Volume ID in journal (Recommended)": "Each save journal records the drive's volume UUID. Before
recovery writes, it checks the drive at that path has the same UUID; if not, it writes nothing, keeps the journal, and
blocks that workspace with a message naming the drive ('plug in the drive that held your ledger, then Retry'). v0.4 is
unreleased, so every journal will carry the UUID; one without it is refused the same way."

The bytes it protects: the files on another drive mounted at the path a journal names (never written, renamed or
removed by recovery), and the ledger on the right drive (recovered only there). Each must-not-pass case below checks
that the try made no port effect at all and that every entry, its bytes and its modification time are as before; the
matching case recovers as before (`check_recovered`).
"""

from __future__ import annotations

import errno
from dataclasses import replace

import pytest

from ledger_engine.ledger.core import journal
from ledger_engine.ledger.core.journal import FolderEntry, Record, State
from ledger_engine.ledger.core.recovery import Cause
from ledger_engine.ledger.recover_all import Done, Refused, delete_created, delete_kept, inspect, keep
from ledger_engine.ledger.restore import Failed, Resolved, Stopped, recover_journal
from ledger_engine.ledger.writer import Landed, NotSaved, Reason, Unfinished, durable_commit, sha256
from tests.fakes.memfs import Crash, MemFS
from tests.ledger.worlds import BD, JD, NAME, Target, World, check_recovered, commit_for, journals, world

pytestmark = [pytest.mark.inv("INV-32"), pytest.mark.inv("INV-22"), pytest.mark.inv("INV-01")]

USB = 2  # the drive the ledger folder `/w/L` is on; the journal stays on the Mac's own disk (dev 1)
CLONE = "3f2a9c1e-7b45-4d08-a6e3-91c0d5b7e2f4"  # another drive's UUID (a cloned stick with the same files)
AFTER_CREATE = 30  # a.bean at post, prices.bean placed (a created path), main.bean at pre (`test_recover_all`)


def on_drive(*, new_dir: bool = False, inc_drive: int | None = None, volume: str = "swap") -> World:
    """The test world with `/w/L` on the drive `USB` (and, with `inc_drive`, `/w/L/inc` on a drive of its own);
    `volume`: the world's write mode (`plain`: a drive without the swap or the exclusive rename, as FAT)."""
    w = world(new_dir=new_dir, volume=volume)
    w.fs.outside_mount("/w/L", USB)
    if inc_drive is not None:
        w.fs.outside_mount("/w/L/inc", inc_drive)
    return replace(w, before=w.fs.snapshot())


def effects_of_the_save(*, new_dir: bool = False, volume: str = "swap") -> list[str]:
    w = on_drive(new_dir=new_dir, volume=volume)
    durable_commit(w.fs, w.commit)
    return w.fs.effects


EFFECTS = effects_of_the_save()
CLOSE = EFFECTS.index(f"rename {JD}:{NAME}.open,{NAME}.closed")  # every file at post, temps removed
FIRST_SWAP = next(i for i, e in enumerate(EFFECTS) if e.startswith("swap "))
NEW_DIR_CLOSE = effects_of_the_save(new_dir=True).index(f"rename {JD}:{NAME}.open,{NAME}.closed")
PLAIN_EFFECTS = effects_of_the_save(volume="plain")
AFTER_CREATE_PLAIN = PLAIN_EFFECTS.index(f"rename {JD}:{NAME}.open,{NAME}.closed")  # every file at post
NEW_DIR_MKDIR = effects_of_the_save(new_dir=True).index("mkdir /w/L:y2026")  # a.bean at post, y2026 not made yet
CUTS = [(i, False) for i in (FIRST_SWAP + 1, AFTER_CREATE, CLOSE)] + [(NEW_DIR_CLOSE, True)]


def crashed(at: int, *, new_dir: bool = False, inc_drive: int | None = None) -> World:
    w = on_drive(new_dir=new_dir, inc_drive=inc_drive)
    w.fs.inject(at, crash=True)
    with pytest.raises(Crash):
        durable_commit(w.fs, w.commit)
    assert State.OPEN in journals(w.fs)
    return w


def state_of(fs: MemFS) -> tuple[object, ...]:
    """Everything a write could change: every entry with its bytes, the modification times, the effects made."""
    return (fs.snapshot(), dict(fs.mtimes), len(fs.effects), [s.snapshot() for s in fs.power_loss_states()])


def born_of(fs: MemFS, path: str) -> int:
    born = fs.open_dir(path).mark().born
    assert born is not None
    return born


def record_of(fs: MemFS) -> Record:
    data = fs.file(f"{JD}/{journal.file_name(NAME, State.OPEN)}")
    assert data is not None
    r = journal.decode(data)
    assert isinstance(r, Record)
    return r


# -- the save records the drive -----------------------------------------------------------------------------------


def test_the_journal_names_every_folder_with_its_drive_file_system_and_birth() -> None:
    """Format 6 (owner, 2026-11-08: "Drive ID + folder birth (Recommended)"): each folder the undo may write in, with
    the drive's UUID, the file system and the folder's creation time; a folder the save makes has none (it is made
    after the record) and is on the drive of the folder it is made in."""
    w = on_drive(new_dir=True, inc_drive=3)
    w.fs.outside_fs_type(3, "msdos")
    born = {p: w.fs.open_dir(p).mark().born for p in ("/w/L", "/w/L/inc")}
    assert isinstance(durable_commit(w.fs, w.commit), Landed)
    data = w.fs.file(f"{JD}/{journal.file_name(NAME, State.CLOSED)}")
    assert data is not None
    r = journal.decode(data)
    assert isinstance(r, Record)
    usb, inc = w.fs.volume_of(USB), w.fs.volume_of(3)
    assert usb is not None
    assert inc is not None
    assert r.folders == (
        FolderEntry("/w/L", usb, "apfs", born["/w/L"]),
        FolderEntry("/w/L/inc", inc, "msdos", born["/w/L/inc"]),
        FolderEntry("/w/L/y2026", usb, "apfs", None),
    )


def test_a_save_on_a_drive_with_no_uuid_is_refused_before_anything_is_written() -> None:
    """Owner: "every journal will carry the UUID; one without it is refused the same way": a journal that could
    never be undone is never written, so the save refuses before its first effect (`no_drive_id`)."""
    w = on_drive()
    w.fs.outside_volume_id(USB, None)
    out = durable_commit(w.fs, w.commit)
    assert isinstance(out, NotSaved)
    assert (out.reason, out.unchanged, out.open_journal) == (Reason.NO_DRIVE_ID, True, False)
    assert out.path is not None
    assert out.path.startswith("/w/L/")
    assert w.fs.effects == []
    assert w.fs.snapshot() == w.before


def test_a_save_whose_drive_uuid_cannot_be_read_is_not_saved_and_writes_nothing() -> None:
    w = on_drive()
    w.fs.outside_volume_error(USB)
    out = durable_commit(w.fs, w.commit)
    assert isinstance(out, NotSaved)
    assert (out.reason, out.open_journal) == (Reason.IO_ERROR, False)
    assert w.fs.effects == []
    assert w.fs.snapshot() == w.before


# -- recover-all's try ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("at", "new_dir"), CUTS)
@pytest.mark.parametrize(
    ("drive", "cause"), [(CLONE, Cause.WRONG_DRIVE), (None, Cause.UNKNOWN_DRIVE)], ids=["other", "none"]
)
def test_another_drive_at_the_path_is_never_written_and_the_journal_stays(
    at: int, new_dir: bool, drive: str | None, cause: Cause
) -> None:
    """Must not pass: the drive at `/w/L` now reports another UUID (a cloned stick with the same files) or none:
    the try stops with nothing written anywhere, the journal `.open`."""
    w = crashed(at, new_dir=new_dir)
    w.fs.outside_volume_id(USB, drive)
    before = state_of(w.fs)
    out = recover_journal(w.fs, JD, NAME)
    assert isinstance(out, Stopped), out
    assert out.cause is cause
    assert out.entry is not None
    assert out.entry.startswith("/w/L")
    assert state_of(w.fs) == before
    assert State.OPEN in journals(w.fs)


@pytest.mark.parametrize(("at", "new_dir"), CUTS)
def test_a_drive_uuid_that_cannot_be_read_fails_the_try_with_nothing_written(at: int, new_dir: bool) -> None:
    w = crashed(at, new_dir=new_dir)
    w.fs.outside_volume_error(USB)
    before = state_of(w.fs)
    out = recover_journal(w.fs, JD, NAME)
    assert isinstance(out, Failed), out
    assert (out.cause, out.errno) == (Cause.IO_ERROR, errno.EIO)
    assert out.entry is not None
    assert out.entry.startswith("/w/L")
    assert state_of(w.fs) == before


@pytest.mark.parametrize(("at", "new_dir"), CUTS)
def test_the_right_drive_plugged_in_again_is_recovered_as_before(at: int, new_dir: bool) -> None:
    """The matching case: the drive that held the ledger back at its path; Retry undoes the save."""
    w = crashed(at, new_dir=new_dir)
    right = w.fs.volume_of(USB)
    w.fs.outside_volume_id(USB, CLONE)
    assert isinstance(recover_journal(w.fs, JD, NAME), Stopped)
    w.fs.outside_volume_id(USB, right)
    out = recover_journal(w.fs, JD, NAME)
    if isinstance(out, Stopped) and out.cause is Cause.CREATED_PATH_TAKEN:
        assert out.path is not None
        w.fs.outside_remove(out.path)
        out = recover_journal(w.fs, JD, NAME)
    assert isinstance(out, Resolved), out
    check_recovered(w.fs, w, out)


def test_one_wrong_drive_stops_the_try_before_any_write_on_the_right_one() -> None:
    """`inc/` on a drive of its own, `/w/L` on another: only `inc/`'s drive changed. The try writes nothing at all,
    not on `/w/L` either, whose drive is right (owner: on any mismatch "it writes nothing")."""
    w = crashed(CLOSE, inc_drive=3)
    w.fs.outside_volume_id(3, CLONE)
    before = state_of(w.fs)
    out = recover_journal(w.fs, JD, NAME)
    assert isinstance(out, Stopped)
    assert (out.cause, out.entry) == (Cause.WRONG_DRIVE, "/w/L/inc")
    assert state_of(w.fs) == before


def test_a_different_drive_with_other_files_at_the_same_path_is_never_touched() -> None:
    """The stick that held the ledger is gone; another stick with its own `L` folder is mounted at the same path.
    Recovery writes nothing there; when the right stick is back, Retry recovers it."""
    w = crashed(AFTER_CREATE)
    w.fs.outside_mkdirs("/away")
    w.fs.outside_move("/w/L", "/away/L")  # the ledger's stick unplugged (kept aside in the fake)
    w.fs.outside_mkdirs("/w/L/inc")
    for path, data in (("/w/L/main.bean", b"theirs\n"), ("/w/L/inc/a.bean", b"theirs too\n")):
        w.fs.outside_write(path, data)
    w.fs.outside_write(f"/w/L/.main.bean.ft-{NAME}.tmp", b"a file of theirs at one of our names\n")
    w.fs.outside_mount("/w/L", 4)
    before = state_of(w.fs)
    out = recover_journal(w.fs, JD, NAME)
    assert isinstance(out, Stopped)
    assert out.cause is Cause.WRONG_DRIVE
    assert state_of(w.fs) == before
    w.fs.outside_move("/w/L", "/away/theirs")
    w.fs.outside_move("/away/L", "/w/L")
    w.fs.outside_remove("/w/L/prices.bean")  # the created path, as the user would after `created_path_taken`
    assert isinstance(recover_journal(w.fs, JD, NAME), Resolved)
    assert w.fs.file("/away/theirs/main.bean") == b"theirs\n"


# -- the save's own undo (§6.4) -----------------------------------------------------------------------------------


def test_the_saves_rollback_writes_nothing_once_its_drive_is_another() -> None:
    """The drive changes under a running save (it was unplugged and another one mounted there) and the swap fails:
    the rollback writes nothing on the drive now at the path; the journal stays `.open` for recover-all."""
    w = on_drive()

    def swap_drive(i: int, label: str) -> None:
        if i == FIRST_SWAP:
            w.fs.outside_volume_id(USB, CLONE)

    w.fs.on_effect = swap_drive
    w.fs.inject(FIRST_SWAP, crash=False, err=errno.EIO)
    out = durable_commit(w.fs, w.commit)
    assert isinstance(out, Unfinished | NotSaved), out
    if isinstance(out, Unfinished):
        assert out.cause == Cause.WRONG_DRIVE.value
    else:
        assert out.open_journal
    assert len(w.fs.effects) == FIRST_SWAP + 1, w.fs.effects[FIRST_SWAP:]  # the failed swap was the last effect
    assert State.OPEN in journals(w.fs)


# -- the blocked screen's actions -----------------------------------------------------------------------------------


KEPT = "main.bean.kept-s1-j7"
KEPT_BYTES = b"the editor's version\n"
POST = b"2026-01-03 price X 1 EUR\n"


@pytest.mark.parametrize(("drive", "reason"), [(CLONE, "wrong_drive"), (None, "unknown_drive")])
def test_delete_actions_refuse_a_file_on_another_drive_and_remove_nothing(drive: str | None, reason: str) -> None:
    w = crashed(AFTER_CREATE)
    w.fs.outside_write(f"/w/L/{KEPT}", KEPT_BYTES)
    w.fs.outside_volume_id(USB, drive)
    before = state_of(w.fs)
    for out in (
        delete_kept(w.fs, JD, NAME, "/w/L/main.bean", KEPT, sha256(KEPT_BYTES)),
        delete_created(w.fs, JD, NAME, "/w/L/prices.bean", sha256(POST)),
    ):
        assert out == Refused(reason, "/w/L"), out
    assert state_of(w.fs) == before


def test_keep_on_another_drive_syncs_nothing_there_and_keeps_the_journal_as_asked() -> None:
    """Keep writes no ledger byte (§8.1); on another drive it syncs nothing there, as for a folder that is not
    there, and renames the journal `.kept` as the user chose. The confirmation says the save will not be undone."""
    w = crashed(AFTER_CREATE)
    w.fs.outside_volume_id(USB, CLONE)
    n = len(w.fs.effects)
    assert keep(w.fs, JD, NAME) == Done()
    assert all(not e.split(" ", 1)[1].startswith("/w/L") for e in w.fs.effects[n:]), w.fs.effects[n:]
    assert set(w.fs.names_in(JD)) == {f"{NAME}.kept"}


def test_inspect_shows_a_file_on_another_drive_as_not_reachable() -> None:
    w = crashed(AFTER_CREATE)
    w.fs.outside_volume_id(USB, CLONE)
    seen = inspect(w.fs, record_of(w.fs))
    assert [(i.path, i.reachable, i.now, i.kept) for i in seen] == [
        ("/w/L/inc/a.bean", False, None, ()),
        ("/w/L/prices.bean", False, None, ()),
        ("/w/L/main.bean", False, None, ()),
    ]  # the screen never shows the other drive's files as this save's
    # S0090 (BL-0220 V2-3): but it names each replaced file's backup, which is on the Mac's own disk, so the user can
    # copy the old version back by hand if this is the right drive and the file is missing there (Keep's way out)
    assert [i.backup for i in seen] == [f"{BD}/{NAME}/0-a.bean", None, f"{BD}/{NAME}/2-main.bean"]


def test_the_drives_are_checked_before_step_2_moves_an_outside_save_to_its_kept_name() -> None:
    """Step 2 may write once before step 3: an outside save found at one of our names is moved to its kept name. With
    `inc/` on a drive that is right and `/w/L` on one that is not, that move must not happen either: every drive is
    checked first (owner: on any mismatch "it writes nothing")."""
    w = crashed(CLOSE, inc_drive=3)
    w.fs.outside_write(f"/w/L/inc/.a.bean.ft-{NAME}.tmp", b"an editor's save into our temp\n")
    w.fs.outside_volume_id(USB, CLONE)
    before = state_of(w.fs)
    out = recover_journal(w.fs, JD, NAME)
    assert isinstance(out, Stopped)
    assert (out.cause, out.entry) == (Cause.WRONG_DRIVE, "/w/L")
    assert state_of(w.fs) == before


# -- S0089 round 1: the folder's birth and file system (red team H1, M1, L1; verifier F3) ---------------------------


def _twin_stick(w: World, *, born: int | None, fs_type: str, main: bytes | None) -> None:
    """The ledger's stick unplugged (kept aside at `/away/L`) and another one mounted at `/w/L` that reports the same
    drive UUID (FAT derives it from a 32-bit format serial, red team H1: two sticks formatted with one serial share it)
    and the same file system, with its own `L` folder made at `born` (None: the same moment, a block-for-block clone).
    `main`: its `main.bean`, or none at all (the red team's case: recovery put the pre bytes there)."""
    usb = w.fs.volume_of(USB)
    l_born, inc_born = born_of(w.fs, "/w/L"), born_of(w.fs, "/w/L/inc")
    w.fs.outside_mkdirs("/away")
    w.fs.outside_move("/w/L", "/away/L")
    w.fs.outside_mkdirs("/w/L", no_swap=True, no_excl=True)  # a FAT or exFAT stick: no swap, no exclusive rename
    w.fs.outside_mkdirs("/w/L/inc")
    w.fs.outside_mount("/w/L", 9)
    w.fs.outside_volume_id(9, usb)
    w.fs.outside_fs_type(9, fs_type)
    w.fs.outside_born("/w/L", l_born if born is None else born)
    w.fs.outside_born("/w/L/inc", inc_born if born is None else born + 1)
    if main is not None:
        w.fs.outside_write("/w/L/main.bean", main)


@pytest.mark.parametrize("main", [None, b'include "inc/a.bean"\n'], ids=["missing", "at_pre"])
def test_another_stick_with_the_same_drive_id_but_its_own_folder_is_never_written(main: bytes | None) -> None:
    """Red team H1 on the fake (FAT, best effort): the other stick reports the same drive UUID and file system; its
    ledger folder was made at another moment. Must not pass: recovery writes nothing there (before, it put the pre
    bytes on its missing `main.bean`, resolved the journal, and the right stick stayed at post with no journal)."""
    w = on_drive(volume="plain")
    w.fs.outside_fs_type(USB, "msdos")
    w.fs.inject(AFTER_CREATE_PLAIN, crash=True)
    with pytest.raises(Crash):
        durable_commit(w.fs, w.commit)
    _twin_stick(w, born=1_794_157_294 * 10**9, fs_type="msdos", main=main)
    before = state_of(w.fs)
    out = recover_journal(w.fs, JD, NAME)
    assert isinstance(out, Stopped), out
    assert (out.cause, out.entry) == (Cause.WRONG_DRIVE, "/w/L/inc")
    assert state_of(w.fs) == before
    assert State.OPEN in journals(w.fs)


def test_a_block_for_block_clone_is_taken_for_the_same_stick() -> None:
    """The stated limit (§6.3 "Limit (drive identity)"): a clone keeps the drive UUID, the file system and every
    folder's creation time, so recovery undoes the save on it as on the original."""
    w = on_drive(volume="plain")
    w.fs.outside_fs_type(USB, "msdos")
    w.fs.inject(AFTER_CREATE_PLAIN, crash=True)
    with pytest.raises(Crash):
        durable_commit(w.fs, w.commit)
    _twin_stick(w, born=None, fs_type="msdos", main=b'include "inc/a.bean"\n')
    w.fs.outside_write("/w/L/inc/a.bean", b"2026-01-01 open Assets:A\n")
    assert isinstance(recover_journal(w.fs, JD, NAME), Resolved)  # its files at pre: nothing to put back


def test_the_same_drive_id_on_another_file_system_is_another_drive() -> None:
    w = crashed(CLOSE)
    _twin_stick(w, born=None, fs_type="exfat", main=None)
    before = state_of(w.fs)
    out = recover_journal(w.fs, JD, NAME)
    assert isinstance(out, Stopped)
    assert out.cause is Cause.WRONG_DRIVE
    assert state_of(w.fs) == before


def test_a_folder_made_again_at_the_same_path_on_the_same_drive_is_another_folder() -> None:
    """The ledger folder deleted and made again (another program's, a restore from a copy) after the save was cut:
    another creation time, so the undo writes nothing there (fails closed; Keep stays the way out)."""
    w = crashed(CLOSE)
    w.fs.outside_born("/w/L/inc", born_of(w.fs, "/w/L/inc") + 1)
    before = state_of(w.fs)
    out = recover_journal(w.fs, JD, NAME)
    assert isinstance(out, Stopped)
    assert (out.cause, out.entry) == (Cause.WRONG_DRIVE, "/w/L/inc")
    assert state_of(w.fs) == before


@pytest.mark.parametrize(
    ("fs_type", "shift"),
    [
        (f, s)
        for f in ("msdos", "exfat", "apfs", "hfs")
        for s in (3600 * 10**9, -(5 * 3600 + 45 * 60) * 10**9, 1)
        if not (f == "exfat" and s == 1)  # S0090 (BL-0221): exFAT is compared to the second (the tests below)
    ],
)
def test_a_folders_birth_read_any_other_way_is_another_folder(fs_type: str, shift: int) -> None:
    """Round 2 (owner, 2026-11-09: "Drop the time-zone tolerance (fails closed after a real zone change; Keep is the
    way out)"): the verifier's F1 twin made exactly one hour later, and a FAT folder read after the Mac's zone moved,
    are both another folder: nothing written, the journal kept. On exFAT a shift within the same second is the same
    folder since S0090 (`test_an_exfat_folder_read_to_the_second_then_to_10_ms_is_the_same_folder`)."""
    w = on_drive(volume="plain")
    w.fs.outside_fs_type(USB, fs_type)
    w.fs.inject(AFTER_CREATE_PLAIN, crash=True)
    with pytest.raises(Crash):
        durable_commit(w.fs, w.commit)
    for p in ("/w/L", "/w/L/inc"):
        born = w.fs.open_dir(p).mark().born
        assert born is not None
        w.fs.outside_born(p, born + shift)
    before = state_of(w.fs)
    out = recover_journal(w.fs, JD, NAME)
    assert isinstance(out, Stopped)
    assert out.cause is Cause.WRONG_DRIVE
    assert state_of(w.fs) == before


def test_a_version_4_uuid_on_fat_names_no_drive() -> None:
    """Red team M1 (round 1) and L1 (round 2): macOS gives a FAT drive whose serial clashes with a mounted one a random
    version 4 UUID, new at every mount (exFAT keeps the serial's UUID). A save there is refused before anything is
    written (`no_drive_id`); recovery meeting one is `unknown_drive`."""
    w = on_drive(volume="plain")
    w.fs.outside_fs_type(USB, "msdos")
    w.fs.outside_volume_id(USB, "5b0f3c2e-8d1a-4e6b-9c7f-2a4d6e8b0c1d")  # version 4
    out = durable_commit(w.fs, w.commit)
    assert isinstance(out, NotSaved)
    assert (out.reason, out.unchanged) == (Reason.NO_DRIVE_ID, True)
    assert w.fs.effects == []
    w2 = on_drive(volume="plain")
    w2.fs.outside_fs_type(USB, "msdos")
    w2.fs.outside_volume_id(USB, "4e386abb-6e49-38eb-8ef8-a36ba10a34aa")  # version 3: from the serial
    w2.fs.inject(AFTER_CREATE_PLAIN, crash=True)
    with pytest.raises(Crash):
        durable_commit(w2.fs, w2.commit)
    w2.fs.outside_volume_id(USB, "5b0f3c2e-8d1a-4e6b-9c7f-2a4d6e8b0c1d")
    before = state_of(w2.fs)
    got = recover_journal(w2.fs, JD, NAME)
    assert isinstance(got, Stopped)
    assert got.cause is Cause.UNKNOWN_DRIVE
    assert state_of(w2.fs) == before


@pytest.mark.parametrize("fs_type", ["exfat", "apfs"])
def test_a_version_4_uuid_on_apfs_or_exfat_is_a_drive_id(fs_type: str) -> None:
    """APFS's own volume UUIDs are random (version 4) and stable: they name the drive; exFAT gets no made-up one."""
    w = on_drive()
    w.fs.outside_fs_type(USB, fs_type)
    w.fs.outside_volume_id(USB, "5b0f3c2e-8d1a-4e6b-9c7f-2a4d6e8b0c1d")
    assert isinstance(durable_commit(w.fs, w.commit), Landed)


def test_a_link_to_another_drive_in_place_of_a_ledger_folder_is_path_moved_and_keep_refuses() -> None:
    """Red team L1 (S0071 R1-3): the path guard runs before the drive check, so a link in place of a ledger folder is
    `path_moved` (as before S0089), and Keep refuses it rather than skipping it as another drive."""
    w = crashed(AFTER_CREATE)
    w.fs.outside_mkdirs("/other/L")
    w.fs.outside_mount("/other", 4)
    w.fs.outside_mkdirs("/away")
    w.fs.outside_move("/w/L/inc", "/away/inc")
    w.fs.outside_symlink("/w/L/inc", "/other/L")
    before = state_of(w.fs)
    out = recover_journal(w.fs, JD, NAME)
    assert isinstance(out, Stopped)
    assert out.cause is Cause.PATH_MOVED
    assert state_of(w.fs) == before
    assert keep(w.fs, JD, NAME) == Refused("path_moved", "/w/L/inc")
    assert State.OPEN in journals(w.fs)


def test_a_folder_the_save_makes_appearing_on_another_drive_during_step_3_stops_the_try() -> None:
    """Verifier F3: a folder the save makes, not there at step 2, made during step 3 with another drive mounted on
    it: it is first opened in step 3 and refused there (`wrong_drive`); nothing is written in it."""
    w = crashed(NEW_DIR_MKDIR, new_dir=True)
    n = len(w.fs.effects)

    def mount_there(i: int, label: str) -> None:
        if i == n:
            w.fs.outside_mkdirs("/w/L/y2026")
            w.fs.outside_mount("/w/L/y2026", 6)

    w.fs.on_effect = mount_there
    out = recover_journal(w.fs, JD, NAME)
    assert isinstance(out, Stopped), out
    assert (out.cause, out.entry) == (Cause.WRONG_DRIVE, "/w/L/y2026")
    assert w.fs.names_in("/w/L/y2026") == []
    assert all("/w/L/y2026" not in e for e in w.fs.effects[n:])


@pytest.mark.parametrize("fs_type", ["msdos", "exfat"])
def test_a_ledger_at_the_top_level_of_a_fat_or_exfat_drive_is_not_saved(fs_type: str) -> None:
    """S0089 round 1 (red team H1's residue): FAT and exFAT keep no creation time for a drive's top level (0, probed),
    so a ledger there could not be told from one on a twin stick; the save refuses before writing (`no_folder_id`).
    The same folder on APFS (a real creation time) saves."""
    w = on_drive(volume="plain")
    w.fs.outside_fs_type(USB, fs_type)
    w.fs.outside_born("/w/L", 0)
    out = durable_commit(w.fs, w.commit)
    assert isinstance(out, NotSaved)
    assert (out.reason, out.unchanged, out.path) == (Reason.NO_FOLDER_ID, True, "/w/L/prices.bean")
    assert w.fs.effects == []
    w2 = on_drive()
    w2.fs.outside_born("/w/L", 0)
    assert isinstance(durable_commit(w2.fs, w2.commit), Landed)


# -- S0089 round 2: a missing file on a FAT or exFAT drive needs evidence (owner, 2026-11-09) ----------------------

MAIN_PRE, MAIN_POST = b'include "inc/a.bean"\n', b'include "inc/a.bean"\n2026-02-01 *\n'
A_PRE, A_POST = b"2026-01-01 open Assets:A\n", b"2026-01-01 open Assets:A\n2026-01-02 *\n"
BACKUP_OF_MAIN = f"{BD}/{NAME}/0-main.bean"  # the one-file save's


def stick(fs_type: str, *targets: Target) -> World:
    """The test world on a best-effort drive (`USB`) of `fs_type`, saving `targets` (all replaced files), cut just
    before the close (every file at post)."""
    w = on_drive(volume="plain")
    w.fs.outside_fs_type(USB, fs_type)
    w = replace(w, commit=commit_for(targets), targets=targets)
    cut = w.fs.effects.__len__()
    durable_commit(w.fs, w.commit)  # learn the close's effect number on a twin world, then cut there
    close = w.fs.effects.index(f"rename {JD}:{NAME}.open,{NAME}.closed", cut)
    v = on_drive(volume="plain")
    v.fs.outside_fs_type(USB, fs_type)
    v = replace(v, commit=commit_for(targets), targets=targets)
    v.fs.inject(close, crash=True)
    with pytest.raises(Crash):
        durable_commit(v.fs, v.commit)
    return v


ONE = (Target("/w/L/main.bean", MAIN_PRE, MAIN_POST),)
TWO = (Target("/w/L/inc/a.bean", A_PRE, A_POST), Target("/w/L/main.bean", MAIN_PRE, MAIN_POST))


@pytest.mark.parametrize("fs_type", ["msdos", "exfat"])
def test_a_one_file_save_missing_its_file_on_fat_puts_nothing_back_and_names_the_backup(fs_type: str) -> None:
    """Round 2 (owner: "on FAT/exFAT, recovery re-creates a missing file only if another file of the same save is on
    that drive at its before or after bytes; otherwise it writes nothing and blocks, telling the user where the kept
    copy is"): the right stick, its only file missing after a cut in the unsafe window. Nothing is written; the stop
    names the file and the backup; the user copies the backup there, and Retry resolves."""
    w = stick(fs_type, *ONE)
    w.fs.outside_remove("/w/L/main.bean")
    before = state_of(w.fs)
    out = recover_journal(w.fs, JD, NAME)
    assert out == Stopped(Cause.MISSING_UNCONFIRMED, "/w/L/main.bean", BACKUP_OF_MAIN), out
    assert state_of(w.fs) == before
    assert State.OPEN in journals(w.fs)
    backup = w.fs.file(BACKUP_OF_MAIN)
    assert backup == MAIN_PRE
    w.fs.outside_write("/w/L/main.bean", backup)  # the user's manual copy
    assert isinstance(recover_journal(w.fs, JD, NAME), Resolved)
    assert w.fs.file("/w/L/main.bean") == MAIN_PRE


@pytest.mark.parametrize("fs_type", ["msdos", "exfat"])
@pytest.mark.parametrize("other", [A_POST, A_PRE], ids=["other_at_post", "other_at_pre"])
def test_a_missing_file_with_another_file_of_the_save_on_the_drive_is_put_back(fs_type: str, other: bytes) -> None:
    """The evidence: `inc/a.bean`, on the same stick, holds its new (or old) bytes, so this is the stick that held the
    ledger: the missing `main.bean` is put back from its backup and the journal resolves."""
    w = stick(fs_type, *TWO)
    w.fs.outside_remove("/w/L/main.bean")
    w.fs.outside_write("/w/L/inc/a.bean", other)
    out = recover_journal(w.fs, JD, NAME)
    assert isinstance(out, Resolved), out
    assert (w.fs.file("/w/L/main.bean"), w.fs.file("/w/L/inc/a.bean")) == (MAIN_PRE, A_PRE)


@pytest.mark.parametrize("fs_type", ["msdos", "exfat"])
def test_a_twin_stick_with_matching_folder_births_and_missing_files_is_never_written(fs_type: str) -> None:
    """Red team H1/H2 within the stated limit (round 2): a twin stick (one format serial) whose folders read the
    same creation times (exFAT within 10 ms, FAT within 2 s, a clone), holding neither file: both are missing there,
    neither is evidence, so nothing is written on it and the journal stays `.open`."""
    w = stick(fs_type, *TWO)
    _twin_stick(w, born=None, fs_type=fs_type, main=None)
    before = state_of(w.fs)
    out = recover_journal(w.fs, JD, NAME)
    assert isinstance(out, Stopped), out
    assert out.cause is Cause.MISSING_UNCONFIRMED
    assert state_of(w.fs) == before
    assert w.fs.names_in("/w/L") == ["inc"]


def test_evidence_on_another_drive_does_not_count() -> None:
    """`inc/` on a stick of its own, its file at post: that proves its own stick, not the one `main.bean` is missing
    on. Nothing is written."""
    w = on_drive(volume="plain", inc_drive=3)
    for dev in (USB, 3):
        w.fs.outside_fs_type(dev, "msdos")
    w = replace(w, commit=commit_for(TWO), targets=TWO)
    n = len(w.fs.effects)
    probe = on_drive(volume="plain", inc_drive=3)
    for dev in (USB, 3):
        probe.fs.outside_fs_type(dev, "msdos")
    durable_commit(probe.fs, commit_for(TWO))
    w.fs.inject(probe.fs.effects.index(f"rename {JD}:{NAME}.open,{NAME}.closed", n), crash=True)
    with pytest.raises(Crash):
        durable_commit(w.fs, w.commit)
    w.fs.outside_remove("/w/L/main.bean")
    before = state_of(w.fs)
    out = recover_journal(w.fs, JD, NAME)
    assert isinstance(out, Stopped)
    assert (out.cause, out.path) == (Cause.MISSING_UNCONFIRMED, "/w/L/main.bean")
    assert state_of(w.fs) == before


@pytest.mark.parametrize("fs_type", ["apfs", "hfs"])
def test_a_missing_file_on_a_drive_identified_by_more_than_a_serial_is_put_back_alone(fs_type: str) -> None:
    """HFS+ (and any drive without the swap whose UUID is not a format serial's): a one-file save's missing file is put
    back from its backup as before (S0071)."""
    w = stick(fs_type, *ONE)
    w.fs.outside_remove("/w/L/main.bean")
    assert isinstance(recover_journal(w.fs, JD, NAME), Resolved)
    assert w.fs.file("/w/L/main.bean") == MAIN_PRE


def test_a_folder_made_before_1970_saves_and_recovers() -> None:
    """S0089 round 2, verifier F3: a negative creation time (HFS+ and APFS keep dates before 1970) is recorded; the save
    lands, and a cut save recovers."""
    w = on_drive()
    w.fs.outside_born("/w/L", -315_619_200 * 10**9)
    assert isinstance(durable_commit(w.fs, w.commit), Landed)
    v = on_drive()
    v.fs.outside_born("/w/L", -315_619_200 * 10**9)
    v.fs.inject(CLOSE, crash=True)
    with pytest.raises(Crash):
        durable_commit(v.fs, v.commit)
    out = recover_journal(v.fs, JD, NAME)
    if isinstance(out, Stopped) and out.cause is Cause.CREATED_PATH_TAKEN:
        assert out.path is not None
        v.fs.outside_remove(out.path)
        out = recover_journal(v.fs, JD, NAME)
    assert isinstance(out, Resolved), out


def test_a_mark_the_record_cannot_hold_refuses_the_save_before_any_write() -> None:
    """Verifier F3's class: whatever a drive reports, a folder entry the journal could not encode refuses the save
    before its first effect (`no_drive_id`), never an exception after the backups were written."""
    w = on_drive()
    w.fs.outside_fs_type(USB, "my fs")  # not a type name the record takes
    out = durable_commit(w.fs, w.commit)
    assert isinstance(out, NotSaved)
    assert (out.reason, out.unchanged) == (Reason.NO_DRIVE_ID, True)
    assert w.fs.effects == []


@pytest.mark.parametrize("fs_type", ["msdos", "exfat"])
def test_a_created_file_absent_on_the_drive_is_no_evidence(fs_type: str) -> None:
    """A path the save was creating, found empty, says nothing about which stick this is (round 2 mutant
    `evidence-created-file-counts`): a twin with the created file absent and the replaced one missing gets nothing."""
    targets = (Target("/w/L/prices.bean", None, b"2026-01-03 price X 1 EUR\n"), *ONE)
    w = stick(fs_type, *targets)
    _twin_stick(w, born=None, fs_type=fs_type, main=None)
    before = state_of(w.fs)
    out = recover_journal(w.fs, JD, NAME)
    assert isinstance(out, Stopped), out
    assert (out.cause, out.path) == (Cause.MISSING_UNCONFIRMED, "/w/L/main.bean")
    assert state_of(w.fs) == before


def test_a_drive_that_keeps_no_creation_time_is_not_saved_on() -> None:
    """Round 2, verifier F2: a drive with a UUID but no folder creation time (some network shares may be so) refuses
    the save before writing (`no_folder_id`); one with neither tells `no_drive_id` first."""
    w = on_drive()
    w.fs.no_crtime.add(USB)
    out = durable_commit(w.fs, w.commit)
    assert isinstance(out, NotSaved)
    assert (out.reason, out.unchanged) == (Reason.NO_FOLDER_ID, True)
    assert w.fs.effects == []
    w.fs.outside_volume_id(USB, None)
    out = durable_commit(w.fs, w.commit)
    assert isinstance(out, NotSaved)
    assert out.reason is Reason.NO_DRIVE_ID
    assert w.fs.effects == []


# -- S0090 (BL-0221): exFAT folder births compared to the second -------------------------------------------------

SECOND = 10**9
X = 1_794_000_000 * SECOND  # a whole second (2026-11-08)
INC = X + 7 * SECOND  # `inc/`, made 7 s later


def _cut_with_births(fs_type: str, l_born: int, inc_born: int) -> World:
    """A save on a best-effort drive of `fs_type` whose folders read `l_born` and `inc_born` (ns), cut just after the
    created file is placed (`a.bean` at post, `main.bean` at pre)."""
    w = on_drive(volume="plain")
    w.fs.outside_fs_type(USB, fs_type)
    w.fs.outside_born("/w/L", l_born)
    w.fs.outside_born("/w/L/inc", inc_born)
    w.fs.inject(AFTER_CREATE_PLAIN, crash=True)
    with pytest.raises(Crash):
        durable_commit(w.fs, w.commit)
    return w


@pytest.mark.parametrize(
    ("saved", "found"),
    [(0, 990_000_000), (990_000_000, 0), (0, 999_999_999), (390_000_000, 0)],
    ids=["mounted_then_remounted", "remounted_then_mounted", "last_nanosecond", "red_team_x39"],
)
def test_an_exfat_folder_read_to_the_second_then_to_10_ms_is_the_same_folder(saved: int, found: int) -> None:
    """BL-0221 (S0089 red team r3 F3; owner, 2026-11-09: "On exFAT, folder creation times are compared to the second,
    not 10 ms. The right stick is always recognized"): a folder given a creation time with a fraction (Finder's copy)
    reads whole seconds while that mount lasts and its stored 10 ms value after a remount (probed, S0090). A save in one
    of those reads and recovery in the other is the same folder: recovery undoes the save (before: `wrong_drive`, and
    Keep left the ledger half-changed)."""
    w = _cut_with_births("exfat", X + saved, INC + saved)
    w.fs.outside_born("/w/L", X + found)
    w.fs.outside_born("/w/L/inc", INC + found)
    check_recovered(w.fs, w, recover_journal(w.fs, JD, NAME))


@pytest.mark.parametrize(
    ("fs_type", "saved", "found"),
    [
        ("exfat", 0, SECOND),  # one second apart
        ("exfat", 990_000_000, SECOND),  # 10 ms apart, but in two seconds
        ("exfat", 0, -1),  # the last nanosecond of the second before
        ("msdos", 0, 990_000_000),  # FAT stays exact (2 s): never loosened to the second by mistake
        ("msdos", 0, 1),
        ("hfs", 0, 990_000_000),  # HFS+ (1 s) and APFS (1 ns) stay exact
        ("apfs", 0, 1),
        ("apfs", 0, 990_000_000),
    ],
)
def test_a_birth_in_another_second_or_on_another_file_system_within_the_second_is_another_folder(
    fs_type: str, saved: int, found: int
) -> None:
    """@regression-guard (every case held on dc656deb; they kill the mutants that loosen FAT, HFS+ or APFS to the second
    and exFAT beyond its second). Must not pass: nothing written, the journal kept, `wrong_drive`."""
    w = _cut_with_births(fs_type, X + saved, INC + saved)
    w.fs.outside_born("/w/L", X + found)
    w.fs.outside_born("/w/L/inc", INC + found)
    before = state_of(w.fs)
    out = recover_journal(w.fs, JD, NAME)
    assert isinstance(out, Stopped), out
    assert out.cause is Cause.WRONG_DRIVE
    assert state_of(w.fs) == before
    assert State.OPEN in journals(w.fs)


@pytest.mark.parametrize(
    ("recorded", "found", "same"),
    [
        (X, X + 999_999_999, True),
        (X + 999_999_999, X, True),
        (X - 1, X, False),
        (-SECOND // 2, -1, True),  # before 1970: -0.5 s and -1 ns are both in the second [-1 s, 0)
        (-1, 0, False),
    ],
)
def test_the_exfat_rule_takes_the_floor_of_the_second(recorded: int, found: int, same: bool) -> None:
    """The `False` cases are @regression-guard (they held on dc656deb). The reduction to the second is the floor of the
    time read (what the drive answers while mounted, X.000, is the
    floor of its stored X.390: probed), never a rounding (X.6 would round to the next second)."""
    from ledger_engine.fs.port import FolderMark
    from ledger_engine.ledger.handles import folder_verdict

    vol = "4e386abb-6e49-38eb-8ef8-a36ba10a34aa"
    entry = FolderEntry("/w/L", vol, "exfat", recorded)
    assert (folder_verdict(entry, FolderMark(vol, "exfat", found)) == "same") is same


@pytest.mark.parametrize("name", ["my fs", "\ufffdxfat", ""])
def test_a_drive_whose_file_system_name_the_record_cannot_hold_is_unknown(name: str) -> None:
    """BL-0221's overflow: a file-system type name the record cannot hold (a space, a byte the adapter could not read
    as ASCII, none) names no drive Finzytrack can identify: the save refuses `no_drive_id` before its first effect,
    and recovery meeting one is `unknown_drive` (it was `wrong_drive`, "the folder is not the one saved in")."""
    w = crashed(CLOSE)
    w.fs.outside_fs_type(USB, name)
    before = state_of(w.fs)
    out = recover_journal(w.fs, JD, NAME)
    assert isinstance(out, Stopped), out
    assert out.cause is Cause.UNKNOWN_DRIVE
    assert state_of(w.fs) == before


def test_a_recorded_folder_that_now_reports_no_creation_time_is_another_folder() -> None:
    """@regression-guard (it held on dc656deb; S0090 mutant `missing-born-accepted`, which survived until this test):
    a folder whose creation time the journal recorded, found on a drive with the same UUID and file system but now
    reporting none, is not the folder the save saw: nothing written, the journal kept."""
    w = crashed(CLOSE)
    w.fs.no_crtime.add(USB)
    before = state_of(w.fs)
    out = recover_journal(w.fs, JD, NAME)
    assert isinstance(out, Stopped), out
    assert out.cause is Cause.WRONG_DRIVE
    assert state_of(w.fs) == before
    assert State.OPEN in journals(w.fs)


@pytest.mark.parametrize("fs_type", ["msdos", "vfat", "exfat"])
def test_S0125_a_fat_drive_on_linux_follows_the_fat_rules(fs_type: str) -> None:
    """Linux names FAT `vfat` (`ledger_engine.fs.linux`; macOS says `msdos`): its drive UUID is a format serial's too,
    so its top level's creation time 0 tells no folder apart, and a missing file needs evidence (§6.3)."""
    from ledger_engine.fs.port import FolderMark
    from ledger_engine.ledger.handles import SERIAL_IDENTIFIED, known_birth

    assert fs_type in SERIAL_IDENTIFIED
    assert known_birth(FolderMark("8ee4a534-0000-5000-8000-000000000000", fs_type, 0)) is None
    assert known_birth(FolderMark("8ee4a534-0000-5000-8000-000000000000", fs_type, 5)) == 5


# -- S0265 (BL-0303): Linux's exFAT sets a folder's creation time to now at every rename in it ----------------------
# Owner, 2026-12-08: "Identify without the time there (Recommended)": "On Linux exFAT only, the folder is identified by
# drive ID + file-system type. Twin sticks stay kept out by the format serial, the exact-bytes checks and your
# 'evidence for missing' rule." The fake's `birth_moves` drive moves a folder's time one second on at each of the
# port's renames in it, as the kernel does (`tests/fakes/memfs.py`); `tests/fs/test_linux.py` runs it on a real exFAT.

SERIAL_UUID = "8ee4a534-0000-5000-8000-000000000000"  # a format serial's name-based UUID, as Linux spells exFAT's
LINUX_EXFAT_CUTS = [
    PLAIN_EFFECTS.index(next(e for e in PLAIN_EFFECTS if e.startswith("move /w/L/inc:"))) + 1,  # after `inc`'s rename
    AFTER_CREATE_PLAIN,  # every file at post, the journal still `.open`
]


def linux_exfat() -> World:
    """The test world on a Linux exFAT stick (`USB`): no swap, the drive's UUID a format serial's, and every rename in
    one of its folders moves that folder's creation time (`birth_moves`)."""
    w = on_drive(volume="plain")
    w.fs.outside_fs_type(USB, "exfat")
    w.fs.outside_volume_id(USB, SERIAL_UUID)
    w.fs.birth_moves.add(USB)
    return replace(w, before=w.fs.snapshot())


@pytest.mark.parametrize("at", LINUX_EXFAT_CUTS)
def test_S0265_a_save_on_linux_exfat_cut_after_its_renames_recovers_on_the_right_stick(at: int) -> None:
    """The fault (BL-0303): the save's own renames moved its folders' creation times past the ones its record holds,
    and recovery called the right stick `wrong_drive` for good (Retry never helped; Keep left the ledger half
    changed). Now it is the same folder: recovery undoes the save, files at pre, in every power-loss state."""
    w = linux_exfat()
    was = {p: born_of(w.fs, p) for p in ("/w/L", "/w/L/inc")}
    w.fs.inject(at, crash=True)
    with pytest.raises(Crash):
        durable_commit(w.fs, w.commit)
    assert State.OPEN in journals(w.fs)
    assert any(born_of(w.fs, p) // SECOND > b // SECOND for p, b in was.items()), "the fake moves it, as the kernel"
    check_recovered(w.fs, w, recover_journal(w.fs, JD, NAME))


def test_S0265_a_save_on_linux_exfat_lands_and_records_its_folders() -> None:
    w = linux_exfat()
    born = born_of(w.fs, "/w/L")
    assert isinstance(durable_commit(w.fs, w.commit), Landed)
    for t in w.targets:
        assert w.fs.file(t.path) == t.post
    data = w.fs.file(f"{JD}/{journal.file_name(NAME, State.CLOSED)}")
    assert data is not None
    r = journal.decode(data)
    assert isinstance(r, Record)
    assert r.folders[0] == FolderEntry("/w/L", SERIAL_UUID, "exfat", born)  # the record is as on every drive


@pytest.mark.parametrize(
    ("volume", "fs_type"),
    [(CLONE, "exfat"), (SERIAL_UUID, "vfat")],
    ids=["another_serial", "another_file_system"],
)
def test_S0265_a_twin_stick_with_another_serial_or_file_system_is_never_written_on_linux_exfat(
    volume: str, fs_type: str
) -> None:
    """Must not pass: the time is not compared on Linux exFAT, but the drive's UUID (its format serial) and its file
    system still are. Another stick mounted at the path, with its own folders and files, gets nothing."""
    w = linux_exfat()
    w.fs.inject(AFTER_CREATE_PLAIN, crash=True)
    with pytest.raises(Crash):
        durable_commit(w.fs, w.commit)
    _twin_stick(w, born=None, fs_type=fs_type, main=b'include "inc/a.bean"\n')
    w.fs.outside_volume_id(9, volume)
    w.fs.birth_moves.add(9)
    before = state_of(w.fs)
    out = recover_journal(w.fs, JD, NAME)
    assert isinstance(out, Stopped), out
    assert out.cause is Cause.WRONG_DRIVE
    assert state_of(w.fs) == before
    assert State.OPEN in journals(w.fs)


@pytest.mark.parametrize("main", [None, b"; someone else's ledger\n"], ids=["missing", "other_bytes"])
def test_S0265_a_twin_stick_with_the_same_serial_and_its_own_files_is_never_written_on_linux_exfat(
    main: bytes | None,
) -> None:
    """Must not pass (what keeps a twin stick out without the time): one format serial, one file system, its folders
    made at other moments; its files missing, or holding other bytes. A missing file is no evidence and other bytes are
    never the save's, so nothing is written there and the journal stays `.open`."""
    w = stick("exfat", *TWO)  # cut before its close: every file at post
    w.fs.birth_moves.add(USB)
    _twin_stick(w, born=1_794_157_294 * 10**9, fs_type="exfat", main=main)
    w.fs.birth_moves.add(9)
    before = state_of(w.fs)
    out = recover_journal(w.fs, JD, NAME)
    assert isinstance(out, Stopped), out
    assert state_of(w.fs) == before
    assert State.OPEN in journals(w.fs)


@pytest.mark.parametrize("moves", [False, True], ids=["macos_exfat", "linux_exfat"])
def test_S0265_limit_a_same_serial_twin_holding_a_file_copy_at_pre_is_written_on_linux_exfat(moves: bool) -> None:
    """A pinned limit, not a wish (verifier S0265 F1; the owner's decision of 2026-12-08 disclosed "a file-by-file copy
    onto a same-serial stick"; ADR-0012's amendment of 2026-12-08, engine-jobs §6.3 "Limit (drive identity)"): a twin
    stick with the ledger's format serial and file system, holding a file copy of the ledger at the save's pre bytes
    (`main.bean` at pre, `inc/a.bean` missing). Without the time, the twin's `main.bean` at pre is evidence, so on
    Linux's exFAT recovery puts `a.bean`'s pre bytes on the twin and answers Resolved; the original stick stays at post
    with no open journal (S0089's red team H1 outcome). Where the time is compared (macOS's and Windows' exFAT) the
    twin's folders are another folder: Stopped, nothing written. If this starts failing on Linux, the limit closed:
    update the ADR and §6.3 too."""
    w = linux_exfat()
    if not moves:
        w.fs.birth_moves.discard(USB)
    w.fs.inject(AFTER_CREATE_PLAIN, crash=True)
    with pytest.raises(Crash):
        durable_commit(w.fs, w.commit)
    a, _created, main = w.targets
    _twin_stick(w, born=1_794_157_294 * 10**9, fs_type="exfat", main=main.pre)
    if moves:
        w.fs.birth_moves.add(9)
    before = state_of(w.fs)
    out = recover_journal(w.fs, JD, NAME)
    if not moves:
        assert isinstance(out, Stopped), out
        assert out.cause is Cause.WRONG_DRIVE
        assert state_of(w.fs) == before
        assert State.OPEN in journals(w.fs)
        return
    assert isinstance(out, Resolved), out
    assert w.fs.file("/w/L/inc/a.bean") == a.pre  # written on the twin
    assert w.fs.file("/away/L/inc/a.bean") == a.post  # the original stick stays half-saved
    assert w.fs.file("/away/L/main.bean") == main.post
    assert State.OPEN not in journals(w.fs)  # with no pending recovery to flag it


def test_S0265_a_ledger_at_the_top_level_of_a_linux_exfat_stick_is_not_saved() -> None:
    """The owner's refusal of 2026-11-09 holds on Linux's exFAT: its top level reads 0 (the adapter answers 0 there,
    `linux.UNTIMED_TOP_LEVEL`), so the save refuses before writing (`no_folder_id`)."""
    w = linux_exfat()
    w.fs.outside_born("/w/L", 0)
    out = durable_commit(w.fs, w.commit)
    assert isinstance(out, NotSaved)
    assert (out.reason, out.unchanged) == (Reason.NO_FOLDER_ID, True)
    assert w.fs.effects == []


VOL = "4e386abb-6e49-38eb-8ef8-a36ba10a34aa"


@pytest.mark.parametrize(
    ("volume", "fs_type", "born", "moves", "verdict"),
    [
        (VOL, "exfat", X + 5 * SECOND, True, "same"),  # Linux's exFAT: a later time, the same folder
        (VOL, "exfat", X - 5 * SECOND, True, "same"),  # a clock set back, too
        (VOL, "exfat", X + 5 * SECOND, False, "wrong_drive"),  # macOS's and Windows' exFAT: still compared
        (VOL, "apfs", X + 1, False, "wrong_drive"),
        (VOL, "msdos", X + 2 * SECOND, False, "wrong_drive"),
        (CLONE, "exfat", X, True, "wrong_drive"),  # another serial
        (VOL, "vfat", X, True, "wrong_drive"),  # another file system
        (VOL, "exfat", 0, True, "wrong_drive"),  # a drive's top level: no time to rely on
        (VOL, "exfat", None, True, "wrong_drive"),
        (None, "exfat", X, True, "unknown_drive"),
    ],
)
def test_S0265_the_verdict_skips_the_time_only_where_a_rename_moves_it(
    volume: str | None, fs_type: str, born: int | None, moves: bool, verdict: str
) -> None:
    """The pure rule (`handles.folder_verdict`), on every OS: the time is left out only for a mark whose adapter says a
    rename moves it (`born_moves`); every other case is as before S0265."""
    from ledger_engine.fs.port import FolderMark
    from ledger_engine.ledger.handles import folder_verdict

    entry = FolderEntry("/w/L", VOL, {"vfat": "exfat"}.get(fs_type, fs_type), X)  # vfat: found where exFAT was
    assert folder_verdict(entry, FolderMark(volume, fs_type, born, born_moves=moves)) == verdict


def test_S0265_a_folder_the_save_made_is_the_same_on_linux_exfat_as_before() -> None:
    from ledger_engine.fs.port import FolderMark
    from ledger_engine.ledger.handles import folder_verdict

    entry = FolderEntry("/w/L/y2026", VOL, "exfat", None)
    assert folder_verdict(entry, FolderMark(VOL, "exfat", X, born_moves=True)) == "same"
    assert folder_verdict(entry, FolderMark(VOL, "exfat", X)) == "same"


@pytest.mark.parametrize(
    ("platform", "fs_type", "moves"),
    [
        ("linux", "exfat", True),
        ("darwin", "exfat", False),
        ("win32", "exfat", False),
        ("linux", "vfat", False),
        ("linux", "ext4", False),
        ("linux", "msdos", False),
        ("linux", "EXFAT", False),  # Linux spells it in lower case: another spelling is not it
    ],
)
def test_S0265_only_linuxs_exfat_moves_a_folders_creation_time(platform: str, fs_type: str, moves: bool) -> None:
    from ledger_engine.fs.port import birth_moved_by_a_rename

    assert birth_moved_by_a_rename(platform, fs_type) is moves
