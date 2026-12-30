"""Helpers other test modules use, moved out of `tests.workspaces.test_records` (S1063): a test module never imports
another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime

from app.platform.callers import Caller
from app.platform.engine import PreviewDelta, PreviewEntry, PreviewError, PreviewSplice
from app.platform.plans import Binding, PlanId, PlannedFile, WritePlan, new_plan

T0 = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)


PATH = "/L/main.bean"


TEXT = '2026-12-03 * "Shop" "lunch"\n  Expenses:Food  1 USD\n  Assets:Cash\n'


def plan(entries: tuple[PreviewEntry, ...] | None, errors: tuple[PreviewError, ...] = ()) -> WritePlan:
    return new_plan(
        plan_id=PlanId("p1"),
        workspace="ws-1",
        root=PATH,
        mutator="txn.add",
        generation=3,
        fingerprint="f",
        files=(PlannedFile(PATH, "a" * 64, "b" * 64, TEXT, (PreviewSplice(0, 0, "", TEXT, 0),)),),
        new_error_keys=tuple(e.key for e in errors),
        made_at=T0,
        binding=Binding(
            op="transactions.add@1",
            proposer=Caller("agent", "Claude", "c1"),
            summary="Rename an account.",
            net_effect=(PreviewDelta("Expenses:Food", "JPY", "1"),),
            entries=entries,
            breaks_reconciled=(),
        ),
        new_errors=errors,
    )


UNDONE = "0193a8f0-1234-7abc-8def-0123456789aa"


def undo_plan(p: WritePlan, undoes: tuple[str, ...] = (UNDONE,)) -> WritePlan:
    """`p` as an undo's plan: its binding names `undoes` (as `changes.propose_undo` binds it)."""
    binding = dataclasses.replace(p.binding, op="changes.propose_undo@1", summary="Undo 1 change.", undoes=undoes)
    return dataclasses.replace(p, mutator="data.undo", binding=binding)
