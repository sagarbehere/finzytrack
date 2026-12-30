"""Helpers other test modules use, moved out of `tests.boot.test_boot_open` (S1063): a test module never imports another
(`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from pathlib import Path

LINEAGE = "0192f3a4-5b6c-7d8e-9f00-a1b2c3d4e5f6"


OPEN_REASONS = frozenset(
    {
        "ledger_changing",
        "writes_paused",
        "internal",
        "engine_stopped",
        "engine_unavailable",
        "job_cancelled",
        "encrypted",
        "number_failed",
        "beancount_failed",
        "cache_on_share",
        "cloud_unavailable",
        "not_recorded",
        "app_folder",
        "not_prepared",  # S0205 (W1)
    }
)
"""`boot.ended`'s reasons for `NOT_OPENED` (the log's closed list; `test_boot.py` holds the event's list equal)."""


def loaded(publish: str = "published", drives: tuple[str, ...] = ()) -> dict[str, object]:
    ready = publish in ("published", "fresh")
    return {
        "outcome": "loaded",
        "entries": 3,
        "errors": 0,
        "publish": publish,
        "number": 1 if ready else None,
        "ledger_version": ("1/sha256:" + "0" * 64) if ready else None,
        "removed": 0,
        "remove_failed": 0,
        "refused": None,
        "refusal": None,
        "line": None,
        "drives": list(drives),
    }


def refused(refusal: str, path: str, line: int | None = None) -> dict[str, object]:
    return {**loaded(), "outcome": "refused", "publish": None, "number": None, "ledger_version": None} | {
        "refused": path,
        "refusal": refusal,
        "line": line,
    }


def make_workspace(root: Path, name: str = "Books", lineage: str = LINEAGE) -> Path:
    folder = root / name
    (folder / ".finzytrack").mkdir(parents=True)
    (folder / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{lineage}", "ledger": {{"root": "main.beancount"}}}}'
    )
    (folder / "main.beancount").write_bytes(b"2026-01-01 open Assets:Cash\n")
    return folder
