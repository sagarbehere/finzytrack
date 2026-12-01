"""The workspace registry's holder (`app.workspaces.registry.WorkspaceRegistry`; ADR-0017, ADR-0019, ADR-0062, ADR-0063;
INV-17, INV-28, INV-29; S0182, BL-0337).

Written from the invariants and the row, each must-not-pass:
- INV-17: a newer registry is read (when its `min_reader` allows) and never written; one it may not read resolves
  nothing; either way every change is refused and the file's bytes stay as they were.
- INV-29: "last opened and every registry change happen only after `assess_workspace` returns READY/WARMING": only an
  open job's `Opened` (the workspace is then READY; no WARMING since S0205) records; every other answer of the open,
  `NotPrepared` among them, records nothing.
  Loading the registry writes nothing. A refused or failed write leaves the bytes, and what the app holds, unchanged.
- ADR-0019: a damaged registry is refused with its reason, never replaced or repaired.
- ADR-0063 decision 2: forget removes the row only; journals in `local/<key>/` stay.
- INV-28: `{ws}` resolves only in the caller's registry: the open-workspace gate asks this registry.
Every folder is the test's own temp app folder (INV-24); never the real app folder.
"""

from __future__ import annotations

import errno
import json
import os
import sys
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.platform.adapters.app_files import ReplaceFailedError, replace_app_file
from app.platform.adapters.app_folder import AppFolder
from app.platform.clock import FrozenClock
from app.platform.engine_jobs.opening import (
    CacheOnShare,
    CloudOnly,
    EncryptedFile,
    NotLoadable,
    NotOpened,
    NotPrepared,
    Opened,
    OpenValue,
)
from app.platform.errors import ErrorCode, error
from app.workspaces.access import NotOpen, Unknown, WorkspaceKey
from app.workspaces.format.manifest import LineageId
from app.workspaces.format.registry import (
    MAX_REGISTRY_BYTES,
    REGISTRY_FILE,
    Place,
    Registry,
    RegistryInvalid,
    RegistryNewer,
    read_registry,
)
from app.workspaces.open_workspace import OpenWorkspace
from app.workspaces.registry import (
    Changed,
    Refused,
    RegistryUnreadable,
    WorkspaceRegistry,
    WriteFailed,
    new_workspace_key,
)
from tests.tree_state import tree_state
from tests.windows_pending import NO_MODE_BITS

pytestmark = pytest.mark.cap("CAP-WS-REGISTRY")

FIXTURES = Path(__file__).resolve().parents[3] / "corpora" / "app" / "registry"
AT = datetime(2026, 11, 29, 10, 0, tzinfo=UTC)
LINEAGE = LineageId("0192f3a4-5b6c-7d8e-9f00-a1b2c3d4e5f6")
OPENED = Opened(entries=10, errors=0, tries=1, publish="published")
FRESH = Opened(entries=0, errors=0, tries=1, publish="fresh")  # opened on a generation found fresh


@pytest.fixture
def app(tmp_path: Path) -> AppFolder:
    folder = tmp_path / "app-local-data"
    folder.mkdir(mode=0o700)
    return AppFolder.of(folder)


def keys(*made: str) -> Callable[[], str]:
    it: Iterator[str] = iter(made)
    return lambda: next(it)


def load(app: AppFolder, *made: str, **kw: object) -> WorkspaceRegistry:
    return WorkspaceRegistry.load(
        app,
        clock=FrozenClock(AT),
        new_key=keys(*(made or ("1111111111111111", "2222222222222222", "3333333333333333"))),
        **kw,  # type: ignore[arg-type]
    )


def place(folder: str = "/srv/books/a", ledger: str | None = None) -> Place:
    return Place(folder=folder, folder_key=folder.lower(), lineage_id=LINEAGE, ledger=ledger)


def on_disk(app: AppFolder) -> bytes | None:
    path = app.path / REGISTRY_FILE
    return path.read_bytes() if path.exists() else None


FAILED_OPENS: list[OpenValue] = [
    NotOpened(error(ErrorCode.INTERNAL)),
    EncryptedFile("/srv/books/a/secret.beancount.gpg"),
    NotLoadable("beancount_failed", "/srv/books/a/main.beancount", 3),
    CacheOnShare("/srv/share"),
    CloudOnly("/srv/books/a/main.beancount"),
    NotPrepared("inexact"),  # S0205 (W1): an open whose mirror could not be published
]


# ---- keys ------------------------------------------------------------------------------------------------------------


def test_a_new_key_is_sixteen_lower_case_hex_digits_and_random() -> None:
    made = {new_workspace_key() for _ in range(200)}
    assert len(made) == 200
    assert all(len(k) == 16 and set(k) <= set("0123456789abcdef") for k in made)


# ---- load ------------------------------------------------------------------------------------------------------------


@pytest.mark.inv("INV-29")
def test_a_missing_registry_is_empty_and_loading_makes_nothing(app: AppFolder) -> None:
    before = tree_state(app.path)
    reg = load(app)
    assert reg.state() == Registry(1, 1, ())
    assert tree_state(app.path) == before


@pytest.mark.inv("INV-29")
@pytest.mark.parametrize("fixture", ["v1.json", "v2-readable.json", "v3-newer.json"])
def test_loading_any_registry_writes_nothing(app: AppFolder, fixture: str) -> None:
    (app.path / REGISTRY_FILE).write_bytes((FIXTURES / fixture).read_bytes())
    before = tree_state(app.path)
    load(app)
    assert tree_state(app.path) == before


def test_a_v1_registry_resolves_its_keys(app: AppFolder) -> None:
    (app.path / REGISTRY_FILE).write_bytes((FIXTURES / "v1.json").read_bytes())
    reg = load(app)
    row = reg.resolve("000000000000000a")
    assert row is not None
    assert row.folder == "/srv/books/household"
    assert reg.registered("000000000000000b")
    assert not reg.registered("ffffffffffffffff")
    assert reg.resolve("ffffffffffffffff") is None


# ---- INV-29: only an open that reached READY records -----------------------------------------------------------------


@pytest.mark.inv("INV-29")
@pytest.mark.parametrize("opened", [OPENED, FRESH])
def test_an_opened_workspace_is_recorded_with_a_new_key(app: AppFolder, opened: Opened) -> None:
    reg = load(app, "1111111111111111")
    got = reg.record_open(opened, place("/srv/books/a"))
    assert isinstance(got, Changed)
    assert got.key == "1111111111111111"
    assert reg.registered("1111111111111111")
    disk = read_registry(on_disk(app) or b"")
    assert isinstance(disk, Registry)
    assert disk == reg.state()
    assert disk.rows[0].last_opened == AT
    assert disk.rows[0].lineage_id == LINEAGE


@pytest.mark.inv("INV-29")
@pytest.mark.parametrize("end", FAILED_OPENS, ids=lambda e: type(e).__name__)
def test_a_failed_open_records_nothing(app: AppFolder, end: OpenValue) -> None:
    reg = load(app)
    assert reg.record_open(end, place()) == Refused("not_opened")
    assert on_disk(app) is None
    assert reg.state() == Registry(1, 1, ())


@pytest.mark.inv("INV-29")
@pytest.mark.parametrize("end", FAILED_OPENS, ids=lambda e: type(e).__name__)
def test_a_failed_open_leaves_the_registry_bytes_unchanged(app: AppFolder, end: OpenValue) -> None:
    reg = load(app, "1111111111111111", "2222222222222222")
    assert isinstance(reg.record_open(OPENED, place("/srv/books/a")), Changed)
    before = tree_state(app.path)
    state = reg.state()
    assert reg.record_open(end, place("/srv/books/a")) == Refused("not_opened")  # a known folder: no new "last opened"
    assert reg.record_open(end, place("/srv/books/b")) == Refused("not_opened")  # a new folder: no row
    assert tree_state(app.path) == before
    assert reg.state() == state


def test_reopening_a_known_folder_keeps_its_key(app: AppFolder) -> None:
    clock_times = iter([AT, AT + timedelta(days=1)])
    reg = WorkspaceRegistry.load(app, clock=_Ticking(clock_times), new_key=keys("1111111111111111", "2222222222222222"))
    first = reg.record_open(OPENED, place("/srv/books/a"))
    again = reg.record_open(OPENED, place("/srv/books/A"))  # another spelling of the same folder (its path key)
    assert isinstance(first, Changed)
    assert isinstance(again, Changed)
    assert again.key == first.key
    state = reg.state()
    assert isinstance(state, Registry)
    assert len(state.rows) == 1
    assert state.rows[0].last_opened == AT + timedelta(days=1)


class _Ticking:
    def __init__(self, times: Iterator[datetime]) -> None:
        self._times = times

    def now(self) -> datetime:
        return next(self._times)


def test_a_new_key_that_is_already_taken_is_drawn_again(app: AppFolder) -> None:
    reg = load(app, "1111111111111111", "1111111111111111", "2222222222222222")
    a = reg.record_open(OPENED, place("/srv/books/a"))
    b = reg.record_open(OPENED, place("/srv/books/b"))
    assert isinstance(a, Changed)
    assert isinstance(b, Changed)
    assert (a.key, b.key) == ("1111111111111111", "2222222222222222")


# ---- INV-17: a newer registry is never written -----------------------------------------------------------------------


@pytest.mark.inv("INV-17")
def test_a_newer_registry_it_may_read_resolves_its_keys_and_is_never_written(app: AppFolder) -> None:
    (app.path / REGISTRY_FILE).write_bytes((FIXTURES / "v2-readable.json").read_bytes())
    reg = load(app)
    assert reg.registered("000000000000000a")
    before = tree_state(app.path)
    assert reg.record_open(OPENED, place("/srv/books/household")) == Refused("newer")
    assert reg.record_open(OPENED, place("/srv/books/new")) == Refused("newer")
    assert reg.forget("000000000000000a") == Refused("newer")
    assert tree_state(app.path) == before
    assert reg.registered("000000000000000a")


@pytest.mark.inv("INV-17")
def test_a_newer_registry_it_may_not_read_resolves_nothing_and_is_never_written(app: AppFolder) -> None:
    (app.path / REGISTRY_FILE).write_bytes((FIXTURES / "v3-newer.json").read_bytes())
    reg = load(app)
    assert reg.state() == RegistryNewer(3, 3)
    assert not reg.registered("000000000000000a")
    before = tree_state(app.path)
    assert reg.record_open(OPENED, place()) == Refused("newer")
    assert reg.forget("000000000000000a") == Refused("newer")
    assert tree_state(app.path) == before


# ---- a damaged registry is refused, never replaced -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b"", "not-json"),
        (b'{"format": 1, "min_reader": 1, "workspaces": [', "not-json"),
        (b"\xff", "not-utf8"),
        (b'{"format": 1, "min_reader": 1, "workspaces": [{"key": "x"}]}', "invalid"),
        (b" " * (MAX_REGISTRY_BYTES + 1), "too-large"),
    ],
    ids=["empty", "cut", "not-utf8", "invalid", "too-large"],  # Windows: a test's id must fit in an env variable
)
def test_a_damaged_registry_refuses_every_change_and_is_never_replaced(
    app: AppFolder, data: bytes, reason: str
) -> None:
    (app.path / REGISTRY_FILE).write_bytes(data)
    reg = load(app)
    state = reg.state()
    assert isinstance(state, RegistryInvalid)
    assert state.reason == reason
    before = tree_state(app.path)
    assert reg.record_open(OPENED, place()) == Refused("damaged")
    assert reg.forget("1111111111111111") == Refused("damaged")
    assert not reg.registered("1111111111111111")
    assert tree_state(app.path) == before


def test_a_link_at_the_registrys_name_is_damaged_and_never_followed(app: AppFolder, tmp_path: Path) -> None:
    outside = tmp_path / "elsewhere.json"
    outside.write_bytes((FIXTURES / "v1.json").read_bytes())
    (app.path / REGISTRY_FILE).symlink_to(outside)
    reg = load(app)
    assert reg.state() == RegistryInvalid(None, "not-a-file")
    before = tree_state(tmp_path)
    assert reg.record_open(OPENED, place()) == Refused("damaged")
    assert tree_state(tmp_path) == before


@pytest.mark.skipif(sys.platform == "win32", reason=NO_MODE_BITS)
@pytest.mark.skipif(sys.platform != "win32" and os.geteuid() == 0, reason="root reads a file with no permission bits")
def test_a_registry_that_cannot_be_read_refuses_every_change(app: AppFolder) -> None:
    (app.path / REGISTRY_FILE).write_bytes((FIXTURES / "v1.json").read_bytes())
    (app.path / REGISTRY_FILE).chmod(0o000)
    try:
        reg = load(app)
        assert reg.state() == RegistryUnreadable(errno.EACCES)
        assert not reg.registered("000000000000000a")
        assert reg.record_open(OPENED, place()) == Refused("unreadable")
        assert reg.forget("000000000000000a") == Refused("unreadable")
    finally:
        (app.path / REGISTRY_FILE).chmod(0o600)
    assert (app.path / REGISTRY_FILE).read_bytes() == (FIXTURES / "v1.json").read_bytes()


def test_an_app_folder_replaced_since_the_start_is_unreadable_and_gets_nothing(app: AppFolder, tmp_path: Path) -> None:
    (app.path / REGISTRY_FILE).write_bytes((FIXTURES / "v1.json").read_bytes())
    app.path.rename(tmp_path / "moved")
    app.path.mkdir(mode=0o700)  # another folder at the start's path
    reg = load(app)
    state = reg.state()
    assert isinstance(state, RegistryUnreadable)  # never the empty registry of a first start
    assert reg.record_open(OPENED, place()) == Refused("unreadable")
    assert list(app.path.iterdir()) == []


# ---- failed writes ---------------------------------------------------------------------------------------------------


def _failing_replace(replaced: bool) -> Callable[[AppFolder, str, bytes], None]:
    def replace(app: AppFolder, name: str, data: bytes) -> None:
        if replaced:
            replace_app_file(app, name, data)
        raise ReplaceFailedError(errno.EIO, replaced=replaced)

    return replace


@pytest.mark.inv("INV-29")
def test_a_write_that_fails_before_the_rename_leaves_the_bytes_and_the_memory_unchanged(app: AppFolder) -> None:
    (app.path / REGISTRY_FILE).write_bytes((FIXTURES / "v1.json").read_bytes())
    reg = load(app, replace=_failing_replace(replaced=False))
    state = reg.state()
    before = tree_state(app.path)
    assert reg.record_open(OPENED, place("/srv/books/new")) == WriteFailed(errno.EIO, replaced=False)
    assert reg.forget("000000000000000a") == WriteFailed(errno.EIO, replaced=False)
    assert tree_state(app.path) == before
    assert reg.state() == state
    assert not reg.registered("1111111111111111")
    assert reg.registered("000000000000000a")


def test_a_write_whose_folder_sync_failed_holds_what_is_on_disk(app: AppFolder) -> None:
    reg = load(app, "1111111111111111", replace=_failing_replace(replaced=True))
    assert reg.record_open(OPENED, place("/srv/books/a")) == WriteFailed(
        errno.EIO, replaced=True, key=WorkspaceKey("1111111111111111")
    )
    assert read_registry(on_disk(app) or b"") == reg.state()  # memory follows the file now in place
    assert reg.registered("1111111111111111")


def test_a_change_that_would_make_the_file_too_large_to_read_back_is_refused(app: AppFolder) -> None:
    reg = load(app, "1111111111111111")
    huge = "/srv/" + "x" * MAX_REGISTRY_BYTES
    assert reg.record_open(OPENED, place(huge)) == Refused("full")
    assert on_disk(app) is None


# ---- forget (ADR-0063 decision 2) ------------------------------------------------------------------------------------


def test_forget_removes_the_row_and_keeps_its_journals(app: AppFolder) -> None:
    reg = load(app, "1111111111111111", "2222222222222222")
    assert isinstance(reg.record_open(OPENED, place("/srv/books/a")), Changed)
    assert isinstance(reg.record_open(OPENED, place("/srv/books/b")), Changed)
    journal = app.path / "local" / "1111111111111111" / "journal"
    journal.mkdir(parents=True)
    (journal / "s1-j1.open").write_bytes(b"an unfinished save")
    local = tree_state(app.path / "local")
    assert reg.forget("1111111111111111") == Changed(WorkspaceKey("1111111111111111"))
    assert not reg.registered("1111111111111111")
    assert reg.registered("2222222222222222")
    assert tree_state(app.path / "local") == local
    disk = read_registry(on_disk(app) or b"")
    assert isinstance(disk, Registry)
    assert [r.key for r in disk.rows] == ["2222222222222222"]


def test_forgetting_an_unknown_key_is_refused_and_writes_nothing(app: AppFolder) -> None:
    reg = load(app, "1111111111111111")
    assert isinstance(reg.record_open(OPENED, place("/srv/books/a")), Changed)
    before = tree_state(app.path)
    assert reg.forget("ffffffffffffffff") == Refused("unknown_key")
    assert tree_state(app.path) == before


def test_a_folder_forgotten_and_opened_again_gets_a_new_key(app: AppFolder) -> None:
    """engine-jobs §6.5: records are matched by key or lineage, so a re-added folder may (and does) get a new key."""
    reg = load(app, "1111111111111111", "2222222222222222")
    assert isinstance(reg.record_open(OPENED, place("/srv/books/a")), Changed)
    assert isinstance(reg.forget("1111111111111111"), Changed)
    again = reg.record_open(OPENED, place("/srv/books/a"))
    assert again == Changed(WorkspaceKey("2222222222222222"))


# ---- the gate asks this registry (INV-28) ----------------------------------------------------------------------------


@pytest.mark.inv("INV-28")
def test_the_open_workspace_gate_resolves_keys_in_this_registry(app: AppFolder) -> None:
    (app.path / REGISTRY_FILE).write_bytes((FIXTURES / "v1.json").read_bytes())
    gate = OpenWorkspace(load(app), ())
    assert gate.access("000000000000000a") == NotOpen(None, switching=False)  # registered, nothing open yet
    assert gate.access("ffffffffffffffff") == Unknown()


@pytest.mark.inv("INV-28")
def test_a_damaged_registry_makes_every_key_unknown(app: AppFolder) -> None:
    data = json.loads((FIXTURES / "v1.json").read_bytes())
    data["workspaces"].append(data["workspaces"][0])  # one key twice
    (app.path / REGISTRY_FILE).write_bytes(json.dumps(data).encode())
    gate = OpenWorkspace(load(app), ())
    assert gate.access("000000000000000a") == Unknown()


# ---- round 1 -------------------------------------------------------------------------------------------------------


@pytest.mark.inv("INV-17")
@pytest.mark.parametrize("where", ["top", "row"])
def test_RT_F1_unknown_fields_in_a_format_1_registry_refuse_every_change_and_survive(
    app: AppFolder, where: str
) -> None:
    data = json.loads((FIXTURES / "v1.json").read_bytes())
    if where == "top":
        data["settings"] = {"keep": "me"}
    else:
        data["workspaces"][0]["colour"] = "red"
    (app.path / REGISTRY_FILE).write_bytes(json.dumps(data).encode())
    reg = load(app)
    assert reg.registered("000000000000000a")  # still read: the gate knows its keys
    before = tree_state(app.path)
    assert reg.forget("000000000000000a") == Refused("unknown_fields")
    assert reg.record_open(OPENED, place("/srv/books/new")) == Refused("unknown_fields")
    assert tree_state(app.path) == before


def test_F1_a_first_open_whose_folder_sync_failed_tells_its_new_key(app: AppFolder) -> None:
    reg = load(app, "1111111111111111", replace=_failing_replace(replaced=True))
    out = reg.record_open(OPENED, place("/srv/books/a"))
    assert out == WriteFailed(errno.EIO, replaced=True, key=WorkspaceKey("1111111111111111"))
    assert reg.registered("1111111111111111")


def test_F1_a_write_failed_before_the_rename_names_no_key(app: AppFolder) -> None:
    reg = load(app, "1111111111111111", replace=_failing_replace(replaced=False))
    assert reg.record_open(OPENED, place("/srv/books/a")) == WriteFailed(errno.EIO, replaced=False, key=None)


def test_F2_a_place_the_schema_refuses_is_a_refusal_and_writes_nothing(app: AppFolder) -> None:
    reg = load(app, "1111111111111111")
    bad = Place(folder="relative/folder", folder_key="relative/folder", lineage_id=LINEAGE, ledger=None)
    assert reg.record_open(OPENED, bad) == Refused("invalid_place")
    assert on_disk(app) is None
    assert reg.state() == Registry(1, 1, ())


def test_RT_F2_only_the_composition_root_makes_a_registry_holder() -> None:
    """One holder per app folder per process (two would share the temporary's name): `app.main.build_user_container`
    is the one place in the product that makes one. **Limit:** a source scan of direct calls; an import alias,
    `getattr` or `functools.partial` escapes it, which only a deliberate bypass would use (S0182 round 2, R2-F2;
    PROCESS.md §9)."""
    import ast

    src = Path(__file__).resolve().parents[2] / "src"
    sites: list[tuple[str, str]] = []
    for path in sorted(src.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                f = node.func
                name = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
                target = ast.unparse(f)
                if name == "WorkspaceRegistry" or target.endswith("WorkspaceRegistry.load"):
                    sites.append((path.relative_to(src).as_posix(), target))
    assert sites == [("app/main.py", "WorkspaceRegistry.load")]


@pytest.mark.inv("INV-17")
def test_R2_an_unknown_field_in_a_later_row_also_makes_the_registry_read_only(app: AppFolder) -> None:
    data = json.loads((FIXTURES / "v1.json").read_bytes())
    data["workspaces"][1]["colour"] = "red"  # not the first row
    (app.path / REGISTRY_FILE).write_bytes(json.dumps(data).encode())
    reg = load(app)
    before = tree_state(app.path)
    assert reg.forget("000000000000000a") == Refused("unknown_fields")
    assert tree_state(app.path) == before


@pytest.mark.inv("INV-17")
def test_R2_a_newer_readable_registry_with_unknown_fields_is_refused_as_newer(app: AppFolder) -> None:
    data = json.loads((FIXTURES / "v2-readable.json").read_bytes())  # format 2: it has fields format 1 does not
    (app.path / REGISTRY_FILE).write_bytes(json.dumps(data).encode())
    reg = load(app)
    assert reg.forget("000000000000000a") == Refused("newer")


# ---- S0184: the key an open ran with -------------------------------------------------------------------------------


@pytest.mark.inv("INV-29")
def test_S0184_a_new_folder_gets_the_key_its_open_ran_with_and_a_known_one_keeps_its_own(app: AppFolder) -> None:
    reg = load(app)
    key = reg.key_for(place().folder_key)
    assert key == "1111111111111111"
    assert not reg.registered(key)  # drawn, not recorded: nothing is written before the open reached Opened
    assert on_disk(app) is None
    assert reg.record_open(OPENED, place(), key) == Changed(key)
    assert reg.key_for(place().folder_key) == key  # the folder's row's key from now on
    assert reg.record_open(OPENED, place(), WorkspaceKey("9999999999999999")) == Changed(key)


@pytest.mark.inv("INV-29")
def test_S0184_a_key_another_row_holds_is_refused_and_nothing_is_written(app: AppFolder) -> None:
    reg = load(app)
    assert reg.record_open(OPENED, place("/srv/books/a")) == Changed(WorkspaceKey("1111111111111111"))
    before = on_disk(app)
    assert reg.record_open(OPENED, place("/srv/books/b"), WorkspaceKey("1111111111111111")) == Refused("key_taken")
    assert on_disk(app) == before
    assert [r.folder for r in reg.rows()] == ["/srv/books/a"]


def test_S0184_the_last_opened_workspace_is_the_newest(app: AppFolder) -> None:
    assert load(app).last_opened() is None
    early = WorkspaceRegistry.load(app, clock=FrozenClock(AT), new_key=keys("1111111111111111"))
    early.record_open(OPENED, place("/srv/books/a"))
    late = WorkspaceRegistry.load(app, clock=FrozenClock(AT + timedelta(hours=1)), new_key=keys("2222222222222222"))
    late.record_open(OPENED, place("/srv/books/b"))
    newest = WorkspaceRegistry.load(app, clock=FrozenClock(AT)).last_opened()
    assert newest is not None
    assert newest.folder == "/srv/books/b"
