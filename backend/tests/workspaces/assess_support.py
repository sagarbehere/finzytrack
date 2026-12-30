"""Helpers other test modules use, moved out of `tests.workspaces.test_assess` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import os
from pathlib import Path

from app.workspaces.format.assess import (
    assess_workspace,
)
from app.workspaces.probe import probe_workspace

LINEAGE = "0192f3a4-5b6c-7d8e-9f00-a1b2c3d4e5f6"


def manifest(ledger: str = '{"root": "main.beancount"}', fmt: int = 1, min_reader: int = 1) -> bytes:
    return (
        f'{{"format": {fmt}, "min_reader": {min_reader}, "lineage_id": "{LINEAGE}", "ledger": {ledger}}}\n'
    ).encode()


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
