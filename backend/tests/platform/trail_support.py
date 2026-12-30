"""Helpers other test modules use, moved out of `tests.platform.test_trail` (S1063): a test module never imports another
(`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

from datetime import UTC, datetime

from app.platform.callers import Caller
from app.platform.engine import (
    PreviewDelta,
    PreviewEntry,
    PreviewPosting,
    PreviewSplice,
)
from app.platform.plans import BrokenBalance, SourceFile
from app.platform.trail import (
    AckedError,
    PendingRecord,
    RecordedDiff,
    RecordedFile,
    TrailEntry,
)

AT = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)


CID = "0193a8f0-1234-7abc-8def-0123456789ab"


ENTRY = PreviewEntry(
    key_digest="d" * 64,
    content_hash="c" * 64,
    date="2026-12-03",
    flag="*",
    payee="Corner Bistro",
    narration="Dinner",
    tags=("trip",),
    links=(),
    postings=(PreviewPosting("Expenses:Food", "45.00", "USD"), PreviewPosting("Liabilities:Card", "-45.00", "USD")),
    change="added",
    old=None,
)


NET = (PreviewDelta("Expenses:Food", "USD", "45.00"), PreviewDelta("Liabilities:Card", "USD", "-45.00"))


BROKE = BrokenBalance("e" * 64, "Liabilities:Card", "2026-12-05", "USD", "-100.00", "-145.00", "-45.00")


def pending(**over: object) -> PendingRecord:
    fields: dict[str, object] = {
        "change_id": CID,
        "at": AT,
        "workspace": "0123456789abcdef",
        "lineage": "lin-1",
        "proposer": Caller("agent", "Claude Desktop", "conv-1"),
        "applier": Caller("window"),
        "reason": "import my November statement",
        "summary": "Add 1 transaction dated 2026-12-03 with 2 postings.",
        "op": "transactions.add@1",
        "mutator": "txn.add",
        "files": (RecordedFile("/L/main.bean", "a" * 64, "b" * 64, (PreviewSplice(10, 10, "", "x\n", 10),)),),
        "entries": (TrailEntry.added(ENTRY),),
        "accounts": ("Expenses:Food", "Liabilities:Card"),
        "net_effect": NET,
        "acknowledged": ("e" * 64,),
        "source_files": (SourceFile("/S/nov.csv", "f" * 64),),
        "plan_id": "plan-1",
        "preview_hash": "h" * 64,
        "journal_tag": "s1-job1",
        "seq": 1,
        "breaks_reconciled": (BROKE,),
        "undoes": (),
        "diff": (RecordedDiff("/L/main.bean", ("@@ -1,0 +2 @@\n+x\n",)),),
        "acknowledged_errors": (
            AckedError("e" * 64, "BalanceError", "Balance failed", "Liabilities:Card", "2026-12-05"),
        ),
        "account_kinds": (("Expenses:Food", "Expenses"), ("Liabilities:Card", "Liabilities")),
    }
    fields.update(over)
    return PendingRecord(**fields)  # pyright: ignore[reportArgumentType] (a test's fields)
