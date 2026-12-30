"""Helpers other test modules use, moved out of `tests.platform.test_recover_all` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from typing import Any

from tests.host_paths import host

JD1 = host("/app-data/local/k1/journal")


JD2 = host("/app-data/local/k2/journal")


def listed(
    name: str, jd: str = JD1, *, key: str = "k1", lineage: str = "lin1", files: tuple[str, ...] = (host("/L/a"),)
):
    return {
        "journal_dir": jd,
        "name": name,
        "readable": True,
        "workspace_key": key,
        "lineage": lineage,
        "files": [{"path": f, "path_key": f.lower(), "created": False} for f in files],
        "errno": None,
    }


def unreadable(name: str, jd: str = JD1) -> dict[str, Any]:
    return {
        "journal_dir": jd,
        "name": name,
        "readable": False,
        "workspace_key": None,
        "lineage": None,
        "files": [],
        "errno": None,
    }


def listing(
    *journals: dict[str, Any], unlisted: tuple[tuple[str, int | None], ...] = (), linked: bool = False
) -> dict[str, Any]:
    return {
        "journals": list(journals),
        "unlisted": [{"folder": f, "errno": e, "linked": linked} for f, e in unlisted],
        "parts_removed": 0,
    }


def tried(outcome: str, cause: str | None = None, **kw: Any) -> dict[str, Any]:
    return {
        "outcome": outcome,
        "cause": cause,
        "path": kw.get("path"),
        "entry": kw.get("entry"),
        "detail": kw.get("detail"),
        "errno": kw.get("errno"),
        "inspection": kw.get("inspection"),
    }


def acted(outcome: str = "done", reason: str | None = None) -> dict[str, Any]:
    return {"outcome": outcome, "reason": reason, "path": None, "detail": None, "errno": None}
