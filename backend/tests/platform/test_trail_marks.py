"""The review markers' writer (`app.platform.adapters.trail_files.TrailFiles.mark_reviewed`; S0254, S-U2 U2-3;
`design/specs/verticals/S-U2-changes-activity.md` B.2 item 3, T4; shared-layer §3.2; INV-13, INV-22). POSIX form;
the Windows form is `test_trail_windows_fake.py` (a model) and `test_trail_windows.py` (the runner).

Written from the spec: a change is reviewed when `<change_id>.reviewed` is a regular file in the activity folder. The
writer creates each marker empty, `O_CREAT | O_EXCL | O_NOFOLLOW`, mode 0600, with no file sync, and syncs the folder
once after the batch; an existing regular file is already reviewed (success); an existing name of another kind is "not
marked" and is never written through; it never touches a record. A change whose pending record is no longer in the
folder gets no marker (it left the trail). Every folder is the test's own (INV-24).
"""

from __future__ import annotations

import dataclasses
import errno
import os
import stat
import sys
from pathlib import Path
from typing import Any

import pytest

from tests.windows_pending import NO_FIFO, TRAIL_POSIX

if sys.platform == "win32":
    raise pytest.skip.Exception(TRAIL_POSIX, allow_module_level=True)

from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.trail_files import FileCalls, TrailFiles, marker_name, outcome_name, pending_name
from app.platform.trail import OutcomeRecord, ReviewMarks, ScannedChange, TrailRead, TrailUnavailableError, Unreadable
from tests.platform.trail_support import AT, pending

pytestmark = [
    pytest.mark.inv("INV-13"),
    pytest.mark.inv("INV-22"),
    pytest.mark.cap("CAP-ACT-REVIEWED"),
]

KEY = "0123456789abcdef"


def cid(n: int) -> str:
    return f"0193a8f0-0000-7abc-8def-{n:012d}"


@pytest.fixture
def app(tmp_path: Path) -> AppFolder:
    folder = tmp_path / "app-local-data"
    folder.mkdir(mode=0o700)
    return AppFolder.of(folder)


def activity(app: AppFolder) -> Path:
    return app.path / "local" / KEY / "activity"


def saved(app: AppFolder, *ns: int) -> TrailFiles:
    """A trail holding changes `ns`, each with its pending and outcome records."""
    trail = TrailFiles(app)
    for n in ns:
        trail.write_pending(KEY, pending(change_id=cid(n), seq=n))
        trail.write_outcome(KEY, OutcomeRecord(cid(n), AT, "applied", None))
    return trail


def snapshot(folder: Path) -> dict[str, bytes | str]:
    out: dict[str, bytes | str] = {}
    for p in sorted(folder.rglob("*")):
        rel = str(p.relative_to(folder))
        if p.is_symlink():
            out[rel] = "link:" + os.readlink(p)
        elif stat.S_ISFIFO(p.lstat().st_mode):
            out[rel] = "fifo"
        elif p.is_file():
            out[rel] = p.read_bytes()
        else:
            out[rel] = "dir"
    return out


def reviewed(trail: TrailFiles) -> dict[str, bool | None]:
    got = trail.scan(KEY, lambda c: c)
    assert not isinstance(got, Unreadable)
    return {c.change_id: c.reviewed for c in got}


def counting(log: list[str]) -> FileCalls:
    """The real calls, each open by name and each sync logged."""
    plain = FileCalls()

    def open_(name: str, flags: int, mode: int = 0o777, *, dir_fd: int) -> int:
        log.append(f"open {name}")
        return plain.open(name, flags, mode, dir_fd=dir_fd)

    def sync(fd: int) -> None:
        log.append("sync " + ("folder" if stat.S_ISDIR(os.fstat(fd).st_mode) else "file"))
        plain.sync(fd)

    return dataclasses.replace(plain, open=open_, sync=sync)


# -- the marker -------------------------------------------------------------------------------------------------------


def test_each_marker_is_an_empty_file_of_the_users_only_and_the_scan_then_tells_it_reviewed(app: AppFolder) -> None:
    trail = saved(app, 1, 2, 3)
    assert trail.mark_reviewed(KEY, (cid(1), cid(3))) == ReviewMarks((cid(1), cid(3)), ())
    for n in (1, 3):
        at = activity(app) / marker_name(cid(n))
        assert at.read_bytes() == b""
        assert stat.S_IMODE(at.stat().st_mode) == 0o600
    assert not (activity(app) / marker_name(cid(2))).exists()  # never one not asked
    assert reviewed(trail) == {cid(1): True, cid(2): False, cid(3): True}


def test_the_records_are_never_touched(app: AppFolder) -> None:
    trail = saved(app, 1)
    records = {n: (activity(app) / n).read_bytes() for n in (pending_name(cid(1)), outcome_name(cid(1)))}
    trail.mark_reviewed(KEY, (cid(1),))
    assert {n: (activity(app) / n).read_bytes() for n in records} == records


def test_no_file_is_synced_and_the_folder_is_synced_once_after_the_batch(app: AppFolder) -> None:
    saved(app, 1, 2, 3)
    log: list[str] = []
    TrailFiles(app, counting(log)).mark_reviewed(KEY, (cid(1), cid(2), cid(3)))
    creates = [i for i, line in enumerate(log) if line.startswith("open ") and line.endswith(".reviewed")]
    assert len(creates) == 3
    assert [line for line in log if line.startswith("sync")] == ["sync folder"]
    assert log.index("sync folder") > max(creates)


def test_a_batch_with_nothing_to_make_syncs_nothing(app: AppFolder) -> None:
    saved(app, 1)
    (activity(app) / marker_name(cid(1))).write_bytes(b"")
    log: list[str] = []
    assert TrailFiles(app, counting(log)).mark_reviewed(KEY, (cid(1),)) == ReviewMarks((cid(1),), ())
    assert [line for line in log if line.startswith("sync")] == []


def test_the_marker_is_created_exclusively_without_following_a_link(app: AppFolder) -> None:
    saved(app, 1)
    flags: list[int] = []
    plain = FileCalls()

    def open_(name: str, f: int, mode: int = 0o777, *, dir_fd: int) -> int:
        if name.endswith(".reviewed"):
            flags.append(f)
        return plain.open(name, f, mode, dir_fd=dir_fd)

    TrailFiles(app, dataclasses.replace(plain, open=open_)).mark_reviewed(KEY, (cid(1),))
    (f,) = flags
    assert f & os.O_CREAT
    assert f & os.O_EXCL
    assert f & os.O_NOFOLLOW


def test_an_existing_regular_file_is_already_reviewed_and_left_as_it_is(app: AppFolder) -> None:
    """Another tab marked it first (the lock serializes them; the second meets the first's file)."""
    trail = saved(app, 1)
    (activity(app) / marker_name(cid(1))).write_bytes(b"left by an earlier mark")
    before = snapshot(app.path)
    assert trail.mark_reviewed(KEY, (cid(1),)) == ReviewMarks((cid(1),), ())
    assert snapshot(app.path) == before


def plant(at: Path, kind: str, elsewhere: Path) -> None:
    if kind == "folder":
        at.mkdir()
    elif kind == "link to a file":
        (elsewhere / "target").write_bytes(b"a file of another program")
        at.symlink_to(elsewhere / "target")
    elif kind == "link to nothing":
        at.symlink_to(elsewhere / "not-there")
    elif kind == "link to a folder":
        (elsewhere / "folder").mkdir()
        at.symlink_to(elsewhere / "folder", target_is_directory=True)
    else:
        os.mkfifo(at)


@pytest.mark.parametrize("kind", ["folder", "link to a file", "link to nothing", "link to a folder", "fifo"])
def test_a_name_of_another_kind_is_not_marked_and_never_written_through(
    app: AppFolder, tmp_path: Path, kind: str
) -> None:
    """Must-not-pass: a link's target made or written (a create that follows it), or a name that is not a regular
    file counted as reviewed (the list would hide the change from "Not reviewed")."""
    if kind == "fifo" and not hasattr(os, "mkfifo"):  # pragma: no cover (POSIX has it)
        pytest.skip(NO_FIFO)
    trail = saved(app, 1, 2)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    plant(activity(app) / marker_name(cid(1)), kind, elsewhere)
    before, outside = snapshot(app.path), snapshot(elsewhere)
    got = trail.mark_reviewed(KEY, (cid(1), cid(2)))
    assert got == ReviewMarks((cid(2),), (cid(1),))
    after = snapshot(app.path)
    assert after.pop(f"local/{KEY}/activity/{marker_name(cid(2))}") == b""
    assert after == before
    assert snapshot(elsewhere) == outside
    assert not (elsewhere / "not-there").exists()
    assert reviewed(trail)[cid(1)] is None  # the list tells it "cannot tell", listed under "Not reviewed"


def test_a_change_no_longer_in_the_folder_gets_no_marker(app: AppFolder) -> None:
    """A change the trim deleted between the selection's scan and the lock: a marker alone would never be removed."""
    trail = saved(app, 1, 2)
    (activity(app) / pending_name(cid(2))).unlink()
    (activity(app) / outcome_name(cid(2))).unlink()
    assert trail.mark_reviewed(KEY, (cid(1), cid(2), cid(9))) == ReviewMarks((cid(1),), ())
    assert sorted(os.listdir(activity(app))) == sorted(
        [pending_name(cid(1)), outcome_name(cid(1)), marker_name(cid(1))]
    )


def test_an_outcome_alone_is_no_change_to_mark(app: AppFolder) -> None:
    trail = saved(app, 1)
    (activity(app) / pending_name(cid(1))).unlink()
    assert trail.mark_reviewed(KEY, (cid(1),)) == ReviewMarks((), ())
    assert not (activity(app) / marker_name(cid(1))).exists()


@pytest.mark.parametrize("err", [errno.EACCES, errno.ENOSPC, errno.EIO])
def test_a_marker_the_system_refuses_is_not_marked_and_the_rest_go_on(app: AppFolder, err: int) -> None:
    trail = saved(app, 1, 2, 3)
    plain = FileCalls()

    def open_(name: str, f: int, mode: int = 0o777, *, dir_fd: int) -> int:
        if name == marker_name(cid(2)):
            raise OSError(err, "injected")
        return plain.open(name, f, mode, dir_fd=dir_fd)

    got = dataclasses.replace(trail, calls=dataclasses.replace(plain, open=open_)).mark_reviewed(
        KEY, (cid(1), cid(2), cid(3))
    )
    assert got == ReviewMarks((cid(1), cid(3)), (cid(2),))
    assert reviewed(trail) == {cid(1): True, cid(2): False, cid(3): True}


def failing_sync(also: Any = None) -> FileCalls:
    """The real calls, with every folder sync failing (`also` runs first, given the folder's descriptor)."""
    plain = FileCalls()

    def sync(fd: int) -> None:
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            if also is not None:
                also(fd)
            raise OSError(errno.EIO, "injected")
        plain.sync(fd)  # pragma: no cover (no file is synced)

    return dataclasses.replace(plain, sync=sync)


def test_a_failed_folder_sync_answers_each_marker_made_as_it_reads_back(app: AppFolder) -> None:
    """Round 1 (RT F1): the answer is what is on disk when it is given; no takeback (which could fail, or not be
    durable, and leave a marker told "not marked"). A crash may still lose the marker: its change then reads "Not
    reviewed" again, the safe direction."""
    trail = saved(app, 1, 2)
    (activity(app) / marker_name(cid(1))).write_bytes(b"")  # an earlier mark: stays, and is reviewed
    got = dataclasses.replace(trail, calls=failing_sync()).mark_reviewed(KEY, (cid(1), cid(2)))
    assert got == ReviewMarks((cid(1), cid(2)), ())
    assert reviewed(trail) == {cid(1): True, cid(2): True}  # the answer and the list agree


def test_a_marker_gone_when_the_failed_sync_reads_it_back_is_not_marked(app: AppFolder) -> None:
    """Must-not-pass: "marked" for a marker that is not on disk when the answer is given."""
    trail = saved(app, 1)

    def lose_it(fd: int) -> None:
        os.unlink(marker_name(cid(1)), dir_fd=fd)

    got = dataclasses.replace(trail, calls=failing_sync(lose_it)).mark_reviewed(KEY, (cid(1),))
    assert got == ReviewMarks((), (cid(1),))
    assert reviewed(trail) == {cid(1): False}


def test_a_marker_replaced_by_another_kind_when_the_failed_sync_reads_it_back_is_not_marked(app: AppFolder) -> None:
    """Round 1 mutant survivor: only a regular file read back is "marked"; a name that now holds something else (which
    the list tells "cannot tell") is not."""
    trail = saved(app, 1)

    def swap_it(fd: int) -> None:
        os.unlink(marker_name(cid(1)), dir_fd=fd)
        os.mkdir(marker_name(cid(1)), dir_fd=fd)

    got = dataclasses.replace(trail, calls=failing_sync(swap_it)).mark_reviewed(KEY, (cid(1),))
    assert got == ReviewMarks((), (cid(1),))
    assert reviewed(trail) == {cid(1): None}


def test_a_file_at_a_name_the_volume_folds_to_the_markers_is_not_marked(app: AppFolder) -> None:
    """Round 1 (verifier F2): on a volume that ignores case, `<id>.REVIEWED` makes the create answer "exists", but the
    scan matches names exactly and keeps the change "Not reviewed": the answer must agree (only a file listed under
    the marker's exact name is "there"). Modelled here by a listing that shows the name in another case."""
    trail = saved(app, 1)
    exact = marker_name(cid(1))
    (activity(app) / exact).write_bytes(b"")
    plain = FileCalls()

    def listdir(fd: int) -> list[str]:
        return [cid(1) + ".REVIEWED" if n == exact else n for n in plain.listdir(fd)]

    got = dataclasses.replace(trail, calls=dataclasses.replace(plain, listdir=listdir)).mark_reviewed(KEY, (cid(1),))
    assert got == ReviewMarks((), (cid(1),))


def test_a_hard_link_at_the_markers_name_is_never_opened_for_writing(app: AppFolder, tmp_path: Path) -> None:
    """Adopted from the round 1 red team (RT-5): a regular file is "reviewed" whatever its link count; the user's
    file it links to is never written."""
    trail = saved(app, 1)
    outside = tmp_path / "users-file.txt"
    outside.write_bytes(b"user bytes")
    os.link(outside, activity(app) / marker_name(cid(1)))
    assert trail.mark_reviewed(KEY, (cid(1),)) == ReviewMarks((cid(1),), ())
    assert outside.read_bytes() == b"user bytes"


def test_changes_reviewed_already_are_counted_only_while_in_the_trail_and_never_made(app: AppFolder) -> None:
    """Round 1 (RT F2): the changes the caller's scan read as reviewed (a marker, or the window's own save) are counted
    under the same rule as the markers made: one the trim removed since is in neither answer."""
    trail = saved(app, 1, 2, 3)
    for n in (2, 3):
        (activity(app) / pending_name(cid(n))).unlink()  # 2 and 3 left the trail since the scan
    (activity(app) / outcome_name(cid(3))).unlink()
    before = snapshot(app.path)
    got = trail.mark_reviewed(KEY, (), (cid(1), cid(2), cid(3)))
    assert got == ReviewMarks((cid(1),), ())
    assert snapshot(app.path) == before  # nothing made for a change reviewed already


def test_the_answer_keeps_the_order_asked_and_names_each_change_once(app: AppFolder) -> None:
    trail = saved(app, 1, 2, 3)
    os.mkdir(activity(app) / marker_name(cid(2)))
    got = trail.mark_reviewed(KEY, (cid(3), cid(2), cid(1), cid(3)))
    assert got == ReviewMarks((cid(3), cid(1)), (cid(2),))


# -- the folder -------------------------------------------------------------------------------------------------------


def test_no_folder_yet_makes_nothing(app: AppFolder) -> None:
    assert TrailFiles(app).mark_reviewed(KEY, (cid(1),)) == ReviewMarks((), ())
    assert not (app.path / "local").exists()


@pytest.mark.parametrize("at", ["local", "key", "activity"])
def test_a_link_in_place_of_a_folder_refuses_before_any_marker(app: AppFolder, tmp_path: Path, at: str) -> None:
    saved(app, 1)
    elsewhere = tmp_path / "elsewhere"
    path = {"local": app.path / "local", "key": app.path / "local" / KEY, "activity": activity(app)}[at]
    path.rename(elsewhere)
    path.symlink_to(elsewhere, target_is_directory=True)
    before = snapshot(elsewhere)
    with pytest.raises(TrailUnavailableError):
        TrailFiles(app).mark_reviewed(KEY, (cid(1),))
    assert snapshot(elsewhere) == before


def test_a_folder_that_cannot_be_listed_refuses_before_any_marker(app: AppFolder) -> None:
    saved(app, 1)

    def listdir(fd: int) -> list[str]:
        raise OSError(errno.EIO, "injected")

    trail = TrailFiles(app, dataclasses.replace(FileCalls(), listdir=listdir))
    with pytest.raises(TrailUnavailableError) as raised:
        trail.mark_reviewed(KEY, (cid(1),))
    assert raised.value.errno_name == "EIO"
    assert not (activity(app) / marker_name(cid(1))).exists()


def test_a_key_outside_the_name_rule_refuses_and_an_id_outside_it_names_nothing(app: AppFolder) -> None:
    trail = saved(app, 1)
    with pytest.raises(TrailUnavailableError):
        trail.mark_reviewed("../" + KEY, (cid(1),))
    before = snapshot(app.path)
    assert trail.mark_reviewed(KEY, ("../" + cid(1), "notes", cid(1).upper())) == ReviewMarks((), ())
    assert snapshot(app.path) == before


def test_the_scan_reads_a_marker_made_here_as_a_file_of_the_change(app: AppFolder) -> None:
    trail = saved(app, 1)
    trail.mark_reviewed(KEY, (cid(1),))
    got: Any = trail.scan(KEY, lambda c: c)
    (one,) = got
    assert isinstance(one, ScannedChange)
    assert (one.change_id, one.reviewed) == (cid(1), True)


def test_a_change_whose_marker_a_failed_trim_took_is_marked_again_from_the_disk(app: AppFolder) -> None:
    """Fix round 2 (RT2-F1): a trim that fails part way (outcome and marker gone, the folder's sync failed, the
    pending record left) leaves a change whose marker the caller's scan had seen; it is sent to the create, which
    makes the marker again, so the answer and the list agree."""
    trail = saved(app, 1)
    (activity(app) / marker_name(cid(1))).write_bytes(b"")
    with pytest.raises(TrailUnavailableError):
        dataclasses.replace(trail, calls=failing_sync()).trim(KEY, (cid(1),))
    assert reviewed(trail) == {cid(1): False}
    assert trail.mark_reviewed(KEY, (cid(1),)) == ReviewMarks((cid(1),), ())
    assert reviewed(trail) == {cid(1): True}


# -- one change's marker, as `read` tells it (S0263 fix round 1, verifier V2: `changes.get` answers `reviewed`) -------


def test_read_tells_one_changes_marker_as_the_scan_does(app: AppFolder, tmp_path: Path) -> None:
    """Must-not-pass: a change's own read telling it reviewed where the scan says not (or cannot tell)."""
    trail = saved(app, 1, 2, 3)
    trail.mark_reviewed(KEY, (cid(1),))
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    plant(activity(app) / marker_name(cid(3)), "folder", elsewhere)
    assert {cid(n): trail.read(KEY, cid(n)).reviewed for n in (1, 2, 3)} == reviewed(trail)
    assert [trail.read(KEY, cid(n)).reviewed for n in (1, 2, 3)] == [True, False, None]


def test_read_matches_the_markers_exact_name_only(app: AppFolder) -> None:
    """As the scan (round 1, verifier F2 of S0254): a name the volume folds to the marker's is not a marker."""
    trail = saved(app, 1)
    exact = marker_name(cid(1))
    (activity(app) / exact).write_bytes(b"")
    plain = FileCalls()

    def listdir(fd: int) -> list[str]:
        return [cid(1) + ".REVIEWED" if n == exact else n for n in plain.listdir(fd)]

    folded = dataclasses.replace(trail, calls=dataclasses.replace(plain, listdir=listdir))
    assert folded.read(KEY, cid(1)).reviewed is False
    assert trail.read(KEY, cid(1)).reviewed is True


def test_a_folder_that_cannot_be_listed_cannot_tell_the_marker(app: AppFolder) -> None:
    trail = saved(app, 1)
    plain = FileCalls()

    def listdir(fd: int) -> list[str]:
        raise OSError(errno.EIO, "listing failed")

    broken = dataclasses.replace(trail, calls=dataclasses.replace(plain, listdir=listdir))
    got = broken.read(KEY, cid(1))
    assert got.reviewed is None
    assert got.pending is not None  # the records still read


def test_a_folder_that_cannot_be_opened_cannot_tell_the_marker(app: AppFolder) -> None:
    """S0263 fix round 2 (verifier R2-F1 i): the activity folder is there but cannot be opened, so a marker in it is
    hidden: "cannot tell" (None), never "not reviewed". Must not pass: "not reviewed" (False) for a marked change."""
    trail = saved(app, 1)
    trail.mark_reviewed(KEY, (cid(1),))
    activity(app).chmod(0o000)
    try:
        got = trail.read(KEY, cid(1))
    finally:
        activity(app).chmod(0o700)
    assert isinstance(got.pending, Unreadable)
    assert got.reviewed is None


def test_no_activity_folder_tells_no_marker(app: AppFolder) -> None:
    """A trail whose folder was never made holds no marker: exactly "not reviewed" (False), as the scan of no folder."""
    assert TrailFiles(app).read(KEY, cid(1)).reviewed is False


def test_a_read_built_without_its_marker_cannot_tell_it() -> None:
    """Fix round 2 (R2-F1): every read of the adapter names its marker; one built without (a future path, a fake)
    says "cannot tell", never "not reviewed"."""
    assert TrailRead(None, None).reviewed is None
