"""The workspace probe on what only some systems have: links, FIFOs and mode bits (S0173). The rule they check is
the probe's, in `test_assess.py`: it only looks, and changes nothing."""

from __future__ import annotations

import errno
import os
import sys
from pathlib import Path

import pytest

from app.workspaces.format.assess import ConfigInvalid, LedgerUnavailable, Openable, assess_workspace
from app.workspaces.format.manifest import MANIFEST_PATH
from app.workspaces.probe import probe_workspace
from tests.workspaces.assess_support import assessed_unchanged, workspace

pytestmark = pytest.mark.cap("CAP-DATA-BOOT")

NO_LINKS = "symlinks need a privilege on Windows"
NO_FIFOS = "no FIFOs on Windows"
NO_MODES = "POSIX mode bits, as a normal user"


def test_the_probe_follows_a_link_to_the_ledger_and_writes_nothing_through_it(tmp_path: Path) -> None:
    """A ledger root that is a link to a file elsewhere counts as there; the probe only looks (stat follows links)."""
    if sys.platform == "win32":
        raise pytest.skip.Exception(NO_LINKS)
    elsewhere = tmp_path / "elsewhere.beancount"
    elsewhere.write_text("x")
    folder = workspace(tmp_path, ledger=False)
    (folder / "main.beancount").symlink_to(elsewhere)
    assert isinstance(assessed_unchanged(tmp_path, folder), Openable)


def test_the_probe_of_a_dangling_ledger_link_says_ledger_missing(tmp_path: Path) -> None:
    if sys.platform == "win32":
        raise pytest.skip.Exception(NO_LINKS)
    folder = workspace(tmp_path, ledger=False)
    (folder / "main.beancount").symlink_to(tmp_path / "nowhere.beancount")
    assert assessed_unchanged(tmp_path, folder) == LedgerUnavailable("ledger_missing", str(folder / "main.beancount"))


def test_the_probe_of_a_fifo_manifest_does_not_open_it(tmp_path: Path) -> None:
    """A FIFO in place of the manifest is not a file: the probe never opens it (an open would wait for a writer)."""
    if sys.platform == "win32":
        raise pytest.skip.Exception(NO_FIFOS)
    folder = tmp_path / "Odd"
    (folder / ".finzytrack").mkdir(parents=True)
    os.mkfifo(folder / MANIFEST_PATH)
    assert assessed_unchanged(tmp_path, folder) == ConfigInvalid("not-a-file", str(folder / MANIFEST_PATH))


def test_the_probe_of_a_folder_it_may_not_read_says_unreadable(tmp_path: Path) -> None:
    if sys.platform == "win32" or os.geteuid() == 0:
        raise pytest.skip.Exception(NO_MODES)
    folder = workspace(tmp_path)
    (folder / ".finzytrack").chmod(0)
    try:
        result = assess_workspace(str(folder), probe_workspace(folder))
    finally:
        (folder / ".finzytrack").chmod(0o700)
    assert result == LedgerUnavailable("unreadable", str(folder / MANIFEST_PATH), errno.EACCES)
