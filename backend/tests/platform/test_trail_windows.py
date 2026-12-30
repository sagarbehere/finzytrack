"""The activity trail's files on a real Windows disk (S0246, BL-0407; `app.platform.adapters.trail_files`, "On
Windows"; shared-layer §3.2; INV-13, INV-22). Windows only: the manual CI run's `backend-windows` job runs it
(ADR-0060), with FAT32, exFAT and ReFS scratch volumes (`FT_TEST_VOLUMES`). The same rules run over a model of the
calls on every OS in `test_trail_windows_fake.py`; this module checks the calls themselves: the folder opens that never
enter a junction, the exclusive rename through the written handle, the listing through a folder's handle, the moves,
the removals, the sharing, the share refusal and each volume kind. Junctions need no privilege
(`_winapi.CreateJunction`); symbolic links do, so they are not used. Every folder is the test's own (INV-24).
"""

from __future__ import annotations

import dataclasses
import errno
import os
import sys
import uuid
from pathlib import Path

import pytest

from tests.windows_pending import WINDOWS_ONLY

if sys.platform != "win32":
    raise pytest.skip.Exception(WINDOWS_ONLY, allow_module_level=True)

import _winapi  # Windows only

from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.trail_files import (
    TrailFiles,
    marker_name,
    outcome_name,
    pending_name,
    real_win_calls,
)
from app.platform.trail import (
    OutcomeRecord,
    ReviewMarks,
    TrailRead,
    TrailUnavailableError,
    Unreadable,
    encode_pending,
)
from tests.platform.trail_support import AT, CID, pending

pytestmark = pytest.mark.inv("INV-13")

KEY = "0123456789abcdef"


def cid(n: int) -> str:
    return f"0193a8f0-0000-7abc-8def-{n:012d}"


@pytest.fixture
def app(tmp_path: Path) -> AppFolder:
    folder = tmp_path / "app-local-data"
    folder.mkdir()
    return AppFolder.of(folder)


def activity(app: AppFolder) -> Path:
    return app.path / "local" / KEY / "activity"


def junction(at: Path, target: Path) -> None:
    _winapi.CreateJunction(str(target), str(at))


def names(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir())


def test_on_windows_records_are_written_once_read_listed_and_trimmed(app: AppFolder) -> None:
    t = TrailFiles(app)
    t.write_pending(KEY, pending())
    t.write_outcome(KEY, OutcomeRecord(CID, AT, "applied", None))
    assert names(activity(app)) == [outcome_name(CID), pending_name(CID)]  # no temporary left
    assert (activity(app) / pending_name(CID)).read_bytes() == encode_pending(pending())
    assert t.read(KEY, CID) == TrailRead(pending(), OutcomeRecord(CID, AT, "applied", None), False)
    with pytest.raises(TrailUnavailableError) as raised:
        t.write_pending(KEY, pending(reason="another"))
    assert raised.value.errno_name == "EEXIST"
    assert (activity(app) / pending_name(CID)).read_bytes() == encode_pending(pending())
    got = t.scan(KEY, lambda c: c)
    assert not isinstance(got, Unreadable)
    assert [c.change_id for c in got] == [CID]
    assert t.trim(KEY, (CID,)) == (1, 0)
    assert names(activity(app)) == []


def test_on_windows_the_listing_pages_through_a_large_folder(app: AppFolder) -> None:
    """The folder's names come through its handle in buffers of 64 KiB: 600 changes take several."""
    t = TrailFiles(app)
    ids = [cid(n) for n in range(600)]
    for n, i in enumerate(ids):
        t.write_pending(KEY, pending(change_id=i, seq=n + 1))
    got = t.scan(KEY, lambda c: c.change_id)
    assert not isinstance(got, Unreadable)
    assert sorted(got) == sorted(ids)


@pytest.mark.parametrize("at", ["local", "key", "activity"])
def test_on_windows_a_junction_at_a_folders_name_is_never_written_or_read_through(
    app: AppFolder, tmp_path: Path, at: str
) -> None:
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / KEY / "activity").mkdir(parents=True)
    (elsewhere / "activity").mkdir()
    planted = elsewhere / KEY / "activity" / pending_name(CID)
    planted.write_bytes(encode_pending(pending()))
    parts = {"local": ("local",), "key": ("local", KEY), "activity": ("local", KEY, "activity")}[at]
    app.path.joinpath(*parts[:-1]).mkdir(parents=True, exist_ok=True)
    junction(app.path.joinpath(*parts), elsewhere)
    t = TrailFiles(app)
    with pytest.raises(TrailUnavailableError) as raised:
        t.write_outcome(KEY, OutcomeRecord(CID, AT, "applied", None))
    assert raised.value.errno_name == errno.errorcode[errno.ELOOP]  # "WSAELOOP" on Windows: its C runtime's name
    assert t.read(KEY, CID) == TrailRead(Unreadable(), Unreadable())
    assert t.scan(KEY, lambda c: c) == Unreadable()
    assert sorted(p.name for p in elsewhere.rglob("*")) == sorted(["activity", KEY, "activity", pending_name(CID)])
    assert planted.read_bytes() == encode_pending(pending())


def test_on_windows_a_junction_or_a_folder_at_a_records_name_is_damaged_and_set_aside_as_itself(
    app: AppFolder, tmp_path: Path
) -> None:
    target = tmp_path / "target"
    target.mkdir()
    (target / "theirs.txt").write_bytes(b"theirs")
    activity(app).mkdir(parents=True)
    junction(activity(app) / pending_name(cid(1)), target)
    (activity(app) / pending_name(cid(2))).mkdir()
    t = TrailFiles(app)
    assert t.read(KEY, cid(1)).pending == Unreadable()
    assert t.read(KEY, cid(2)).pending == Unreadable()
    with pytest.raises(TrailUnavailableError) as raised:
        t.write_pending(KEY, pending(change_id=cid(1)))
    assert raised.value.errno_name == "EEXIST"
    assert t.set_aside(KEY, (cid(1), cid(2))) == 2
    assert names(activity(app)) == ["set-aside"]
    assert (activity(app) / "set-aside" / cid(1) / pending_name(cid(1))).is_junction()
    assert (activity(app) / "set-aside" / cid(2) / pending_name(cid(2))).is_dir()
    assert names(target) == ["theirs.txt"]
    assert t.set_aside_count(KEY) == 2


def test_on_windows_a_review_marker_is_a_file_or_cannot_be_told(app: AppFolder) -> None:
    t = TrailFiles(app)
    t.write_pending(KEY, pending(change_id=cid(1), seq=1))
    t.write_pending(KEY, pending(change_id=cid(2), seq=2))
    (activity(app) / marker_name(cid(1))).write_bytes(b"")
    (activity(app) / marker_name(cid(2))).mkdir()
    got = t.scan(KEY, lambda c: (c.change_id, c.reviewed))
    assert not isinstance(got, Unreadable)
    assert dict(got) == {cid(1): True, cid(2): None}


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_on_windows_marking_makes_an_empty_marker_and_never_enters_a_junction(app: AppFolder, tmp_path: Path) -> None:
    """S0254 (S-U2 U2-3): a marker made new; an existing file is success; a junction at the name is not marked."""
    target = tmp_path / "target"
    target.mkdir()
    t = TrailFiles(app)
    for n in (1, 2, 3):
        t.write_pending(KEY, pending(change_id=cid(n), seq=n))
    (activity(app) / marker_name(cid(2))).write_bytes(b"")
    junction(activity(app) / marker_name(cid(3)), target)
    assert t.mark_reviewed(KEY, (cid(1), cid(2), cid(3))) == ReviewMarks((cid(1), cid(2)), (cid(3),))
    assert (activity(app) / marker_name(cid(1))).read_bytes() == b""
    assert names(target) == []
    got = t.scan(KEY, lambda c: (c.change_id, c.reviewed))
    assert not isinstance(got, Unreadable)
    assert dict(got) == {cid(1): True, cid(2): True, cid(3): None}


def test_on_windows_a_leftover_temporary_refuses_its_write_and_the_trim_removes_it(app: AppFolder) -> None:
    activity(app).mkdir(parents=True)
    (activity(app) / f"{pending_name(CID)}.part").write_bytes(b"left")
    (activity(app) / f"{outcome_name(cid(2))}.part").mkdir()
    t = TrailFiles(app)
    with pytest.raises(TrailUnavailableError):
        t.write_pending(KEY, pending())
    assert t.trim(KEY, ()) == (0, 1)
    assert names(activity(app)) == [f"{outcome_name(cid(2))}.part"]  # a folder at a temporary name is left
    t.write_pending(KEY, pending())


def test_on_windows_while_a_record_is_written_its_folders_cannot_be_moved_and_a_read_is_not_refused(
    app: AppFolder, tmp_path: Path
) -> None:
    """The activity folder is held without delete sharing (so neither it nor the app folder can be renamed), and the
    record's handle shares reading, so a list that reads the record just after its rename reads it whole."""
    real = real_win_calls()
    tried: list[str] = []
    part: list[int] = []

    def create_and_note(root: int, name: str) -> int:
        h = real.create_new(root, name)
        if name == pending_name(CID) + ".part":
            part.append(h)
        return h

    def flush_then_move(h: int) -> None:
        real.flush(h)
        if part and h == part[0] and not tried:  # the record's own flush, before its rename: every folder is held
            with pytest.raises(PermissionError):
                activity(app).rename(tmp_path / "moved")
            with pytest.raises(PermissionError):
                app.path.rename(tmp_path / "moved-app")
            tried.append("moved")

    def rename_then_read(h: int, name: str, folder: int) -> None:
        real.rename(h, name, folder)
        if name == pending_name(CID):  # the record's handle is still open: a read shares with it
            assert TrailFiles(app).read(KEY, CID).pending == pending()
            tried.append("read")

    calls = dataclasses.replace(real, create_new=create_and_note, flush=flush_then_move, rename=rename_then_read)
    TrailFiles(app, windows=calls).write_pending(KEY, pending())
    assert tried == ["moved", "read"]
    assert names(activity(app)) == [pending_name(CID)]


def test_on_windows_a_failed_rename_leaves_no_record_and_no_temporary(app: AppFolder) -> None:
    real = real_win_calls()

    def failing(h: int, name: str, folder: int) -> None:
        raise OSError(errno.EIO, "injected")

    with pytest.raises(TrailUnavailableError):
        TrailFiles(app, windows=dataclasses.replace(real, rename=failing)).write_pending(KEY, pending())
    assert names(activity(app)) == []


def test_on_windows_an_app_folder_on_a_network_share_is_refused_before_any_effect(tmp_path: Path) -> None:
    """Refuse first (IMP-0075), as `app_files`: a share's server refuses a folder's flush (S0136)."""
    local = tmp_path / "app-local-data"
    local.mkdir()
    unc = Path(f"\\\\localhost\\{str(local)[0]}$" + str(local)[2:])
    try:
        app = AppFolder.of(unc)
    except OSError as e:
        pytest.skip(f"the runner's administrative share is not reachable: {e}")
    t = TrailFiles(app)
    with pytest.raises(TrailUnavailableError) as raised:
        t.write_pending(KEY, pending())
    assert raised.value.errno_name == "ENOTSUP"
    with pytest.raises(TrailUnavailableError):
        t.trim(KEY, (CID,))
    assert names(local) == []
    assert t.read(KEY, CID) == TrailRead(None, None, False)


def _volumes() -> list[Path]:
    """The scratch drives `ci.yml` formats on the runner (FAT32, exFAT, ReFS)."""
    return [Path(v) for v in os.environ.get("FT_TEST_VOLUMES", "").split(";") if v]


@pytest.mark.parametrize("kind", ["fat32", "exfat", "refs"])
def test_on_windows_the_trail_works_on_each_volume_kind_the_engine_writes(kind: str) -> None:
    """FAT32, exFAT and ReFS take the same steps (ADR-0069, as `app_files`; engine-jobs §6.8's stated limit)."""
    import ctypes

    def fs_of(drive: Path) -> str:
        name = ctypes.create_unicode_buffer(261)
        if not ctypes.windll.kernel32.GetVolumeInformationW(str(drive), None, 0, None, None, None, name, 261):
            return ""
        return name.value.lower()

    drives = [v for v in _volumes() if fs_of(v) == kind]
    if not drives:
        pytest.skip(f"no {kind} scratch drive (FT_TEST_VOLUMES)")
    folder = drives[0] / f"ft-app-{uuid.uuid4().hex}"
    folder.mkdir()
    app = AppFolder.of(folder)
    t = TrailFiles(app)
    t.write_pending(KEY, pending())
    t.write_outcome(KEY, OutcomeRecord(CID, AT, "applied", None))
    with pytest.raises(TrailUnavailableError) as raised:
        t.write_pending(KEY, pending(reason="another"))
    assert raised.value.errno_name == "EEXIST"
    assert t.read(KEY, CID) == TrailRead(pending(), OutcomeRecord(CID, AT, "applied", None), False)
    (activity(app) / pending_name(cid(2))).write_bytes(b"{torn")
    assert t.set_aside(KEY, (cid(2),)) == 1
    assert t.trim(KEY, (CID,)) == (1, 0)
    assert names(activity(app)) == ["set-aside"]
