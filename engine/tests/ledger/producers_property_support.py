"""Helpers other test modules use, moved out of `tests.ledger.test_producers_property` (S1063): a test module never
imports another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from typing import Any

from ledger_engine.ledger import contract


def record(change_id: str, out: contract.Prepared) -> dict[str, Any]:
    """The trail's record of a saved change (as `app.changes` writes it from the preview's answer)."""
    return {
        "change_id": change_id,
        "files": [
            {
                "path": f.path,
                "pre_sha": f.pre,
                "post_sha": f.post,
                "splices": [
                    {"start": s.start, "end": s.end, "old": s.old, "new": s.new, "at": s.at} for s in f.splices
                ],
            }
            for f in out.files
        ],
    }
