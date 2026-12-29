"""Helpers other test modules use, moved out of `tests.ledger.test_journal_record` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from dataclasses import replace

from ledger_engine.ledger.core.journal import (
    DirEntry,
    FileEntry,
    FolderEntry,
    Record,
    needed_folders,
)

VOL = "6d3f0a52-8b1c-4e7a-9f20-3c5b7d9e1a40"  # the drive /w/L is on (S0089, BL-0188)


BORN = 1_794_157_282_123_456_789  # a folder's creation time, ns


RECORD = Record(
    session="s1",
    job="j7",
    workspace_key="k1",
    lineage="lin1",
    engine_build="build1",
    backup_dir="/app/local/k1/backups/s1-j7",
    files=(
        FileEntry("/w/L/inc/a.bean", "/w/l/inc/a.bean", "1" * 64, "2" * 64, "0-a.bean", ".a.bean.ft-s1-j7.tmp"),
        FileEntry(
            "/w/L/y2026/Caf\u00e9.bean",
            "/w/l/y2026/cafe\u0301.bean",
            None,
            "3" * 64,
            None,
            ".Caf\u00e9.bean.ft-s1-j7.tmp",
        ),
    ),
    created_dirs=(DirEntry("/w/L/y2026", "/w/l/y2026"),),
    folders=(
        FolderEntry("/w/L", VOL, "apfs", BORN),
        FolderEntry("/w/L/inc", VOL, "apfs", BORN + 1),
        FolderEntry("/w/L/y2026", VOL, "apfs", None),  # made by the save, after the record
    ),
)


def refit(r: Record) -> Record:
    """`r` with the `folders` its files and created folders need (on `VOL`), as a save would record them."""
    made = {d.canonical_path for d in r.created_dirs}
    need = sorted(needed_folders(r.files, r.created_dirs))
    return replace(r, folders=tuple(FolderEntry(p, VOL, "apfs", None if p in made else BORN) for p in need))
