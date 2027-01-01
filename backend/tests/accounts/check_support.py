"""The plan a faked `balance.add` preview keeps, shared by the balance-check operations' synthetic tests
(`test_propose_check.py`, S2000; `test_check_draft.py`, S2009): a test module imports no other (S1063)."""

from __future__ import annotations

from app.platform.engine import PreviewSplice
from app.platform.plans import PlanId, PlannedFile, PreviewHash
from app.workspaces.writes import Previewed
from tests.transactions.add_operation_support import MADE

ROOT = "/books/main.beancount"
OLD = "2024-01-01 open Assets:Bank EUR\n"
ADDED = "2024-02-01 balance Assets:Bank  6900.00 EUR\n"


def kept() -> Previewed:
    """The plan the fake job keeps: one check inserted at the end of the root file."""
    return Previewed(
        plan_id=PlanId("plan-1"),
        preview_hash=PreviewHash("h" * 64),
        files=(PlannedFile(ROOT, "a" * 64, "b" * 64, OLD + "\n" + ADDED),),
        new_errors=(),
        errors=0,
        large_files=(),
        splices=((PreviewSplice(len(OLD), len(OLD), "", "\n" + ADDED, len(OLD)),),),
        net_effect=(),
        entries=(),
        expires_at=MADE,
    )
