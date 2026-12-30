"""Import's stage family: its statechart and how an edit applies to a draft (A-import B.2 "The session", "Import's
statechart", JB-3, JB-20; S0307). Pure: the store (`app.platform.sessions`) keeps the files; the family over it is
declared in the slice's shell (`app.importing.session_family`; S1018: a core imports no store).

**The states** kept on disk: `created` (no line read yet), `reviewing`, `proposed` (a plan is held), `held` (an apply
named the plan and its outcome is not known), and the two ends, `committed` and `discarded`, whose session is then
removed. Reading a file and revalidating against a new ledger version are phases inside one call, never kept: such a
call is applied whole or not at all, so a crash never leaves a session "reading" (S0307 decision).

**The events:** `source_added` (a file read or rows staged: I4b, I6), `edited` (drafts.update, add_blank, a source
removed or read again, suggestions filled, a revalidation that changed something: I6, I9), `proposed`
(propose_commit, I8), `plan_gone` (the held plan is no longer in the plan store, `PLAN_UNKNOWN` or `PLAN_EXPIRED`:
back to reviewing with "Preview again", JB-20; constraint for I8, S1052: the session is marked `held` before the
apply is sent, since `PLAN_UNKNOWN` says `unknown` after a restart, so only a session never applied may go back to
reviewing; BL-1154), the plan's outcome as `changes.get` tells it (`applied`,
`not_applied`, `outcome_unknown`; I8) and `discarded`. A `held` session refuses a discard, the window's too (there is
no take-over: owner, 2026-12-12).

**A source's facts** (`Source.meta`) name its file as `SOURCE_NAME` (the file's name, never its path), shown in the
window's line about an AI's import (I4b writes it).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from app.platform.staged import Chart, Row

__all__ = ["CHART", "FOLDER", "SOURCE_NAME", "fold_draft", "set_fields"]

FOLDER: Final = "import-sessions"
SOURCE_NAME: Final = "name"
"""The key of a source's file name in its facts (never a path: INV-23)."""

CHART: Final = Chart(
    first="created",
    rows=(
        Row("created", "source_added", "reviewing"),
        Row("created", "edited", "reviewing"),  # a hand line into a new import (add_blank, I6)
        Row("created", "discarded", "discarded"),
        Row("reviewing", "source_added", "reviewing"),
        Row("reviewing", "edited", "reviewing"),
        Row("reviewing", "proposed", "proposed"),
        Row("reviewing", "discarded", "discarded"),
        Row("proposed", "source_added", "reviewing"),  # T3: the plan is dropped, its preview no longer matches
        Row("proposed", "edited", "reviewing"),  # T3
        Row("proposed", "proposed", "proposed"),  # Preview again: a new plan replaces the old
        Row("proposed", "plan_gone", "reviewing"),  # JB-20
        Row("proposed", "applied", "committed"),
        Row("proposed", "not_applied", "reviewing"),
        Row("proposed", "outcome_unknown", "held"),
        Row("proposed", "discarded", "discarded"),
        Row("held", "applied", "committed"),
        Row("held", "not_applied", "reviewing"),
        Row("held", "outcome_unknown", "held"),
    ),
    ends=frozenset({"committed", "discarded"}),
    held=frozenset({"held"}),
)
"""Import's statechart: one row per transition, a test per row (`tests/importing/test_session_chart.py`)."""


def set_fields(fields: Mapping[str, Any]) -> dict[str, Any]:
    """The ops of an edit that sets a draft's fields (the one op I4 defines; I6 adds the others, J-D4)."""
    return {"set": dict(fields)}


def fold_draft(draft: dict[str, Any], ops: Any) -> dict[str, Any]:
    """One edit's ops applied to a draft (the fold keyed by edit target): `set` replaces the fields it names; a
    draft's own id is never changed."""
    if not isinstance(ops, dict):
        return draft
    fields: Any = ops.get("set")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    if not isinstance(fields, dict):
        return draft
    return {**draft, **{k: v for k, v in fields.items() if k != "draft_id"}}  # pyright: ignore[reportUnknownVariableType]
