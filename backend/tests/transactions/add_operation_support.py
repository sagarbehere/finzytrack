"""Helpers other test modules use, moved out of `tests.transactions.test_add_operation` (S1063): a test module never
imports another (`scripts/tests/test_test_module_imports.py`)."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.domain.errors import DomainError
from app.platform.engine import (
    PreviewDelta,
    PreviewEntry,
    PreviewError,
    PreviewPosting,
    PreviewSplice,
)
from app.platform.plans import NO_BINDING, Binding, PlanId, PlannedFile, PreviewHash
from app.workspaces.containers import WorkspaceContainer
from app.workspaces.open_record import OpenedLedger
from app.workspaces.writes import Advise, Guard, Kinds, Previewed, Summary
from tests.api.support import client, create_app
from tests.transactions.support import K, P, Rig, T

ROOT = "/books/main.beancount"


ACCOUNTS = [
    ("Assets:Cash", "Assets", "2024-01-01", None),
    ("Expenses:Food", "Expenses", "2024-01-01", None),
    ("Expenses:Café", "Expenses", "2024-01-01", None),
    ("Liabilities:Card", "Liabilities", "2024-01-01", None),
]


PARENTS = [("Assets", "Assets"), ("Expenses", "Expenses"), ("Liabilities", "Liabilities")]
"""The parents the build derives for `ACCOUNTS` (S0243): listed by `accounts.list` as not declared, never a posting's
account (INV-15)."""


LEDGER = [T("2024-01-05", "Shop", "lunch", (P("Expenses:Food", "10.50", "USD"), P("Assets:Cash", "-10.50", "USD")))]


OLD = '2024-01-05 * "Shop" "lunch"\n  Expenses:Food  10.50 USD\n  Assets:Cash  -10.50 USD\n'


ADDED = '2024-02-03 * "Corner Bistro" "Dinner"\n  Expenses:Food  45.00 USD\n  Liabilities:Card\n'


MADE = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)


def dinner(**over: Any) -> dict[str, Any]:
    """A 45.00 USD dinner paid by card, the card's amount left out (§2.7's example)."""
    base: dict[str, Any] = {
        "date": "2024-02-03",
        "payee": "Corner Bistro",
        "narration": "Dinner",
        "postings": [
            {"account": "Expenses:Food", "amount": "45.00", "commodity": "USD"},
            {"account": "Liabilities:Card"},
        ],
    }
    return {**base, **over}


def kept(*, new_errors: tuple[PreviewError, ...] = (), large: tuple[str, ...] = ()) -> Previewed:
    """The plan the fake job keeps for the dinner: one insert at the end of the root file."""
    text = OLD + "\n" + ADDED
    return Previewed(
        plan_id=PlanId("plan-1"),
        preview_hash=PreviewHash("h" * 64),
        files=(PlannedFile(ROOT, "a" * 64, "b" * 64, text),),
        new_errors=new_errors,
        errors=len(new_errors),
        large_files=large,
        splices=((PreviewSplice(len(OLD), len(OLD), "", "\n" + ADDED, len(OLD)),),),
        net_effect=(
            PreviewDelta("Expenses:Food", "USD", "45.00"),
            PreviewDelta("Liabilities:Card", "USD", "-45.00"),
        ),
        entries=(
            PreviewEntry(
                key_digest="k" * 64,
                content_hash="c" * 64,
                date="2024-02-03",
                flag="*",
                payee="Corner Bistro",
                narration="Dinner",
                tags=(),
                links=(),
                postings=(
                    PreviewPosting("Expenses:Food", "45.00", "USD"),
                    PreviewPosting("Liabilities:Card", "-45.00", "USD"),
                ),
                change="added",
                old=None,
            ),
        ),
        expires_at=MADE,
    )


@dataclass
class FakePreviews:
    """The engine's preview job, as the workspace container asks it: records each order, answers `answer`."""

    answer: Previewed | DomainError = field(default_factory=kept)
    orders: list[tuple[str, OpenedLedger, int, str, dict[str, Any]]] = field(default_factory=lambda: [])
    ai: list[bool] = field(default_factory=lambda: [])
    bindings: list[Binding] = field(default_factory=lambda: [])
    guards: list[Guard | None] = field(default_factory=lambda: [])
    kinds: list[Kinds | None] = field(default_factory=lambda: [])
    advises: list[Advise | None] = field(default_factory=lambda: [])
    use_guard: bool = True
    checked: DomainError | None = None
    """What `check_plan` answers (S1074): None, the engine plans it, or its refusal."""
    refuses: Callable[[Mapping[str, object]], DomainError | None] | None = None
    """When given, what `check_plan` answers for each request (S1074 fix round 2: the engine refusing one edit)."""
    checks: list[tuple[str, OpenedLedger, int, str, dict[str, Any]]] = field(default_factory=lambda: [])
    check_ai: list[bool] = field(default_factory=lambda: [])

    def check_plan(
        self,
        key: str,
        ledger: OpenedLedger,
        generation: int,
        mutator: str,
        request: Mapping[str, object],
        *,
        ai: bool = False,
    ) -> DomainError | None:
        """As `WorkspacePreviews.check_plan`: records the order (and whether an AI caller's), answers `checked`."""
        self.checks.append((key, ledger, generation, mutator, dict(request)))
        self.check_ai.append(ai)
        return self.checked if self.refuses is None else self.refuses(request)

    def preview(
        self,
        key: str,
        ledger: OpenedLedger,
        generation: int,
        mutator: str,
        request: Mapping[str, object],
        *,
        ai: bool = False,
        binding: Binding = NO_BINDING,
        guard: Guard | None = None,
        kinds: Kinds | None = None,
        advise: Advise | None = None,
        summary: Summary | None = None,
    ) -> Previewed | DomainError:
        """As `submit_preview`'s keep (S0239): the guard runs on the engine's new errors, its refusal keeps no plan,
        and its list is the kept plan's (`use_guard` False: a plan kept with no guard, `None`); `kinds` is recorded
        (S0256); `advise` runs on the plan's balance changes, its advice after the new errors, its refusal keeps no
        plan (S2000); `summary` (S1013 round 1) makes the recorded binding's summary from the answer's entries."""
        self.orders.append((key, ledger, generation, mutator, dict(request)))
        self.ai.append(ai)
        if summary is not None and isinstance(self.answer, Previewed):
            binding = dataclasses.replace(binding, summary=summary(self.answer.entries))
        self.bindings.append(binding)
        self.guards.append(guard)
        self.kinds.append(kinds)
        self.advises.append(advise)
        if isinstance(self.answer, DomainError) or guard is None or not self.use_guard:
            return self.answer
        breaks = guard(self.answer.new_errors)
        if isinstance(breaks, DomainError):
            return breaks
        # as `submit_preview`'s: the kinds are read for the record, and their refusal keeps no plan (S0256)
        names = tuple(sorted({d.account for d in self.answer.net_effect} | {b.account for b in breaks}))
        found = () if kinds is None else kinds(names)
        if isinstance(found, DomainError):
            return found
        advice = () if advise is None else advise(self.answer.pads)
        if isinstance(advice, DomainError):
            return advice
        return dataclasses.replace(self.answer, breaks_reconciled=breaks, new_errors=(*self.answer.new_errors, *advice))


class AddRig(Rig):
    def __init__(
        self, tmp: Path, previews: FakePreviews | None = None, accounts: list[tuple[str, str, str, None]] = ACCOUNTS
    ) -> None:
        super().__init__(tmp, LEDGER, accounts=accounts, parents=PARENTS)
        self.previews = previews or FakePreviews()
        self.container.containers[K] = WorkspaceContainer(
            K, str(self.folder), self.floors, OpenedLedger(ROOT, "lineage-1"), previews=self.previews
        )

    def post(self, payload: Any) -> Any:
        app = create_app(lambda: self.container)
        return client(app, raise_app_exceptions=False).request("POST", f"/api/w/{K}/ops/transactions.add", json=payload)
