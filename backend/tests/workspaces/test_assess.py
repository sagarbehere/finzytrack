"""The open's read-only assessment of a workspace folder (ADR-0019 `assess_workspace`; ADR-0063 decision 1 step 2;
INV-29, INV-30; L10-13, L10.M-1; S0173).

Spec: a folder that is not there, a path that is not a folder, a folder with no manifest, a manifest that names a
ledger root that is missing or is not a file, a manifest whose ledger lives elsewhere and any read the system refuses
are `LEDGER_UNAVAILABLE` with their reason and the path concerned, never a created file (ADR-0019: "Never an
auto-created ledger. A missing ledger is `LEDGER_UNAVAILABLE`"); a manifest this app cannot read is
`WS_CONFIG_INVALID`; one written for newer readers is `NEWER_WORKSPACE`, told apart before anything else is checked
(INV-17, EP-14); otherwise the folder may open. The probe only looks: every case leaves every path and byte of the tree
as it was (INV-30: opening never writes the folder). `RECOVERY_BLOCKED` needs the boot's or switch's recover-all report
and is combined by the caller (`tests/boot/test_boot.py`).
"""

from __future__ import annotations

import errno
import os
from pathlib import Path, PurePath
from typing import get_args

import pytest

from app.platform.errors import ConfigInvalidReason as RegistryConfigInvalidReason
from app.platform.errors import LedgerUnavailableReason
from app.workspaces.format.assess import (
    MAX_MANIFEST_BYTES,
    ConfigInvalid,
    LedgerUnavailable,
    Look,
    Newer,
    Openable,
    UnavailableReason,
    WorkspaceProbe,
    assess_workspace,
)
from app.workspaces.format.manifest import FORMAT, MANIFEST_PATH, External, Inside, InvalidReason
from app.workspaces.probe import probe_workspace

pytestmark = pytest.mark.cap("CAP-DATA-BOOT")

LINEAGE = "0192f3a4-5b6c-7d8e-9f00-a1b2c3d4e5f6"
FOLDER = str(PurePath("/books/Personal"))


def manifest(ledger: str = '{"root": "main.beancount"}', fmt: int = 1, min_reader: int = 1) -> bytes:
    return (
        f'{{"format": {fmt}, "min_reader": {min_reader}, "lineage_id": "{LINEAGE}", "ledger": {ledger}}}\n'
    ).encode()


def in_folder(*parts: str) -> str:
    return str(PurePath(FOLDER, *parts))


def probe_of(
    folder: Look, manifest: Look | None = None, data: bytes | None = None, ledger: Look | None = None
) -> WorkspaceProbe:
    """A probe's answer with the paths the real probe would have looked at."""
    return WorkspaceProbe(folder, manifest, data, ledger, in_folder(MANIFEST_PATH), in_folder("main.beancount"))


# -- the pure assessment ------------------------------------------------------------------------------------------


def test_a_folder_that_is_not_there_is_unavailable_folder_missing() -> None:
    assert assess_workspace(FOLDER, probe_of(Look("missing"))) == LedgerUnavailable("folder_missing", FOLDER)


@pytest.mark.parametrize("seen", ["file", "other"])
def test_a_path_that_is_not_a_folder_is_unavailable_not_a_folder(seen: str) -> None:
    probe = probe_of(Look(seen))  # pyright: ignore[reportArgumentType] (a parametrized literal)
    assert assess_workspace(FOLDER, probe) == LedgerUnavailable("not_a_folder", FOLDER)


def test_a_folder_the_system_will_not_show_is_unavailable_unreadable_with_its_error() -> None:
    probe = probe_of(Look("unreadable", errno.EACCES))
    assert assess_workspace(FOLDER, probe) == LedgerUnavailable("unreadable", FOLDER, errno.EACCES)


def test_a_folder_with_no_manifest_is_not_a_workspace() -> None:
    probe = probe_of(Look("folder"), Look("missing"))
    assert assess_workspace(FOLDER, probe) == LedgerUnavailable("not_a_workspace", FOLDER)


def test_a_manifest_that_cannot_be_read_is_unavailable_unreadable_naming_it() -> None:
    probe = probe_of(Look("folder"), Look("unreadable", errno.EIO))
    assert assess_workspace(FOLDER, probe) == LedgerUnavailable("unreadable", in_folder(MANIFEST_PATH), errno.EIO)


@pytest.mark.parametrize("seen", ["folder", "other"])
def test_a_manifest_that_is_not_a_file_is_config_invalid(seen: str) -> None:
    probe = probe_of(Look("folder"), Look(seen))  # pyright: ignore[reportArgumentType] (a parametrized literal)
    assert assess_workspace(FOLDER, probe) == ConfigInvalid("not-a-file", in_folder(MANIFEST_PATH))


@pytest.mark.parametrize(
    ("data", "reason", "field"),
    [
        (b"\xff\xfe", "not-utf8", None),
        (b"{", "not-json", None),
        (b"[]", "not-an-object", None),
        (manifest(ledger='{"root": "../outside.beancount"}'), "invalid", "ledger"),
    ],
)
def test_a_manifest_this_app_cannot_read_is_config_invalid_with_its_reason(
    data: bytes, reason: str, field: str | None
) -> None:
    probe = probe_of(Look("folder"), Look("file"), data)
    assert assess_workspace(FOLDER, probe) == ConfigInvalid(reason, in_folder(MANIFEST_PATH), field)  # pyright: ignore[reportArgumentType]


def test_a_manifest_longer_than_the_bound_is_config_invalid_too_large() -> None:
    probe = probe_of(Look("folder"), Look("file"), b" " * (MAX_MANIFEST_BYTES + 1))
    assert assess_workspace(FOLDER, probe) == ConfigInvalid("too-large", in_folder(MANIFEST_PATH))


def test_a_manifest_for_newer_readers_is_newer_before_anything_else_is_checked() -> None:
    data = manifest(fmt=FORMAT + 1, min_reader=FORMAT + 1, ledger='"something new"')
    probe = probe_of(Look("folder"), Look("file"), data)  # no ledger looked at
    assert assess_workspace(FOLDER, probe) == Newer(FORMAT + 1, FORMAT + 1)


def test_a_missing_ledger_root_is_unavailable_ledger_missing_naming_the_file() -> None:
    probe = probe_of(Look("folder"), Look("file"), manifest(), Look("missing"))
    assert assess_workspace(FOLDER, probe) == LedgerUnavailable("ledger_missing", in_folder("main.beancount"))


@pytest.mark.parametrize("seen", ["folder", "other"])
def test_a_ledger_root_that_is_not_a_file_is_unavailable_ledger_not_a_file(seen: str) -> None:
    probe = probe_of(Look("folder"), Look("file"), manifest(), Look(seen))  # pyright: ignore[reportArgumentType]
    assert assess_workspace(FOLDER, probe) == LedgerUnavailable("ledger_not_a_file", in_folder("main.beancount"))


def test_a_ledger_root_the_system_will_not_show_is_unavailable_unreadable() -> None:
    probe = probe_of(Look("folder"), Look("file"), manifest(), Look("unreadable", errno.EACCES))
    assert assess_workspace(FOLDER, probe) == LedgerUnavailable("unreadable", in_folder("main.beancount"), errno.EACCES)


def test_a_ledger_that_lives_elsewhere_is_unavailable_until_the_registry_names_it() -> None:
    """ADR-0017: an external ledger's path is only in the machine-local registry row (BL-0102)."""
    probe = probe_of(Look("folder"), Look("file"), manifest(ledger='"external"'))
    assert assess_workspace(FOLDER, probe) == LedgerUnavailable("ledger_elsewhere", FOLDER)


def test_a_manifest_naming_a_ledger_that_was_not_looked_at_never_counts_as_openable() -> None:
    """The probe's answer without the ledger's look (a probe that stopped early) fails closed."""
    probe = probe_of(Look("folder"), Look("file"), manifest(), None)
    assert assess_workspace(FOLDER, probe) == LedgerUnavailable("ledger_missing", in_folder("main.beancount"))


def test_a_manifest_file_without_its_bytes_never_counts_as_openable() -> None:
    probe = probe_of(Look("folder"), Look("file"), None, Look("file"))
    assert assess_workspace(FOLDER, probe) == LedgerUnavailable("unreadable", in_folder(MANIFEST_PATH))


def test_a_workspace_whose_ledger_root_is_a_file_may_open_with_its_manifest() -> None:
    probe = probe_of(Look("folder"), Look("file"), manifest(), Look("file"))
    result = assess_workspace(FOLDER, probe)
    assert isinstance(result, Openable)
    assert result.manifest.lineage_id == LINEAGE
    assert isinstance(result.manifest.ledger, Inside)
    assert str(result.manifest.ledger.root) == "main.beancount"
    assert not isinstance(result.manifest.ledger, External)


# -- the probe on real folders: it reports what is there and changes nothing ------------------------------------------


def snapshot(root: Path) -> dict[str, bytes | None]:
    """Every path under `root` (folders as None, files as their bytes), and `root` itself."""
    out: dict[str, bytes | None] = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        here = Path(dirpath)
        out[here.relative_to(root.parent).as_posix() + "/"] = None
        for name in dirnames:
            if (here / name).is_symlink():
                out[(here / name).relative_to(root.parent).as_posix()] = os.readlink(here / name).encode()
        for name in filenames:
            p = here / name
            if p.is_symlink():
                out[p.relative_to(root.parent).as_posix()] = os.readlink(p).encode()
            elif p.is_file():
                out[p.relative_to(root.parent).as_posix()] = p.read_bytes()
            else:  # a FIFO or a device: its kind and inode, never its content (a read would wait)
                st = p.lstat()
                out[p.relative_to(root.parent).as_posix()] = f"{st.st_mode:o}:{st.st_ino}".encode()
    return out


def workspace(parent: Path, name: str = "Personal", *, data: bytes | None = None, ledger: bool = True) -> Path:
    folder = parent / name
    (folder / ".finzytrack").mkdir(parents=True)
    (folder / ".finzytrack" / "workspace.json").write_bytes(manifest() if data is None else data)
    if ledger:
        (folder / "main.beancount").write_text('option "operating_currency" "USD"\n')
    return folder


def assessed_unchanged(parent: Path, folder: Path) -> object:
    before = snapshot(parent)
    result = assess_workspace(str(folder), probe_workspace(folder))
    assert snapshot(parent) == before  # INV-30: nothing created, written, renamed or removed
    return result


def test_the_probe_of_a_missing_folder_creates_nothing(tmp_path: Path) -> None:
    folder = tmp_path / "books" / "Moved"
    (tmp_path / "books").mkdir()
    assert assessed_unchanged(tmp_path / "books", folder) == LedgerUnavailable("folder_missing", str(folder))
    assert not folder.exists()


def test_the_probe_of_a_folder_whose_parent_is_missing_creates_nothing(tmp_path: Path) -> None:
    folder = tmp_path / "books" / "gone" / "Personal"
    (tmp_path / "books").mkdir()
    assert assessed_unchanged(tmp_path / "books", folder) == LedgerUnavailable("folder_missing", str(folder))
    assert not (tmp_path / "books" / "gone").exists()


def test_the_probe_of_a_file_says_not_a_folder(tmp_path: Path) -> None:
    path = tmp_path / "main.beancount"
    path.write_text("x")
    assert assessed_unchanged(tmp_path, path) == LedgerUnavailable("not_a_folder", str(path))


def test_the_probe_of_a_folder_with_no_manifest_says_not_a_workspace(tmp_path: Path) -> None:
    folder = tmp_path / "Plain"
    folder.mkdir()
    (folder / "main.beancount").write_text("x")
    assert assessed_unchanged(tmp_path, folder) == LedgerUnavailable("not_a_workspace", str(folder))
    assert not (folder / ".finzytrack").exists()


def test_the_probe_of_a_missing_ledger_says_ledger_missing_and_never_creates_it(tmp_path: Path) -> None:
    folder = workspace(tmp_path, ledger=False)
    assert assessed_unchanged(tmp_path, folder) == LedgerUnavailable("ledger_missing", str(folder / "main.beancount"))
    assert not (folder / "main.beancount").exists()


def test_the_probe_of_a_ledger_root_that_is_a_folder_says_ledger_not_a_file(tmp_path: Path) -> None:
    folder = workspace(tmp_path, ledger=False)
    (folder / "main.beancount").mkdir()
    assert assessed_unchanged(tmp_path, folder) == LedgerUnavailable(
        "ledger_not_a_file", str(folder / "main.beancount")
    )


def test_the_probe_of_an_invalid_manifest_says_config_invalid(tmp_path: Path) -> None:
    folder = workspace(tmp_path, data=b"{not json")
    assert assessed_unchanged(tmp_path, folder) == ConfigInvalid("not-json", str(folder / MANIFEST_PATH))


def test_the_probe_of_a_manifest_folder_says_config_invalid_not_a_file(tmp_path: Path) -> None:
    folder = tmp_path / "Odd"
    (folder / ".finzytrack" / "workspace.json").mkdir(parents=True)
    assert assessed_unchanged(tmp_path, folder) == ConfigInvalid("not-a-file", str(folder / MANIFEST_PATH))


def test_the_probe_reads_at_most_the_bound_of_a_long_manifest(tmp_path: Path) -> None:
    folder = workspace(tmp_path, data=b" " * (4 * MAX_MANIFEST_BYTES))
    probe = probe_workspace(folder)
    assert probe.manifest_bytes is not None
    assert len(probe.manifest_bytes) == MAX_MANIFEST_BYTES + 1
    assert assess_workspace(str(folder), probe) == ConfigInvalid("too-large", str(folder / MANIFEST_PATH))


def test_the_probe_of_a_newer_manifest_says_newer(tmp_path: Path) -> None:
    folder = workspace(tmp_path, data=manifest(fmt=FORMAT + 1, min_reader=FORMAT + 1), ledger=False)
    assert assessed_unchanged(tmp_path, folder) == Newer(FORMAT + 1, FORMAT + 1)


def test_the_probe_of_an_external_ledger_says_ledger_elsewhere(tmp_path: Path) -> None:
    folder = workspace(tmp_path, data=manifest(ledger='"external"'), ledger=False)
    assert assessed_unchanged(tmp_path, folder) == LedgerUnavailable("ledger_elsewhere", str(folder))


def test_the_probe_of_a_complete_workspace_may_open(tmp_path: Path) -> None:
    folder = workspace(tmp_path)
    result = assessed_unchanged(tmp_path, folder)
    assert isinstance(result, Openable)
    assert result.manifest.lineage_id == LINEAGE


def test_the_reasons_are_the_registrys() -> None:
    """The pure package keeps its own copies of the registry's reason types (it stays free of the platform)."""
    assert set(get_args(UnavailableReason.__value__)) == set(get_args(LedgerUnavailableReason.__value__))
    ours = set(get_args(InvalidReason.__value__)) | {"not-a-file", "too-large"}
    assert ours == set(get_args(RegistryConfigInvalidReason.__value__))
