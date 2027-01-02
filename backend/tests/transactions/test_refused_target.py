"""The search for the transaction the engine refuses (S1074 fix round 3; `app.transactions.propose._refused_target`):
a halving over the transactions in their final state, then the one found alone. Its cost over a large draft: about
log2(transactions) + 2 previews, never one per step or per transaction. Invented rows (INV-23); the engine a stub
that refuses any request leaving a transaction with a negative price (its last price step).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import pytest

from app.domain.errors import DomainError, Issue
from app.domain.text import UntrustedText
from app.mirror.listing import PostingRow, TransactionRow, Written
from app.platform.callers import Caller
from app.platform.errors import ErrorCode, error
from app.transactions.fold import TargetKey
from app.transactions.propose import _refused_target  # pyright: ignore[reportPrivateUsage]
from app.transactions.steps import StepInput

pytestmark = [pytest.mark.inv("INV-22")]


def _row(n: int) -> TransactionRow:
    def posting(account: str, amount: str, index: int) -> PostingRow:
        return PostingRow(
            account=UntrustedText(account),
            account_kind=None,
            amount=amount,
            commodity="USD",
            cost_amount=None,
            cost_commodity=None,
            cost_date=None,
            cost_label=None,
            price_amount=None,
            price_commodity=None,
            metadata_json=None,
            written=Written(index, None, None, None, None, False),
        )

    return TransactionRow(
        row_id=n,
        key=None,
        id=UntrustedText(f"t-{n}"),
        content_hash=f"h-{n}",
        date="2024-01-05",
        flag="*",
        payee=UntrustedText("Shop"),
        narration=UntrustedText(f"line {n}"),
        tags_json=UntrustedText("[]"),
        links_json=UntrustedText("[]"),
        document_count=0,
        key_digest=f"k-{n}",
        unbalanced=None,
        postings=(posting("Expenses:Food", "10.00", 0), posting("Assets:Cash", "-10.00", 1)),
        metadata_json=UntrustedText(json.dumps({"filename": "/b/main.bean", "lineno": n})),
    )


def _price(n: int, number: str) -> tuple[str, StepInput]:
    scope = {"kind": "targets", "targets": [{"id": f"t-{n}", "content_hash": f"h-{n}", "key_digest": f"k-{n}"}]}
    action = {
        "kind": "posting",
        "source_index": 0,
        "set": {"price": {"form": "@", "number": number, "currency": "EUR"}},
    }
    return (f"/steps/{n}", StepInput.model_validate({"scope": scope, "action": action}))


@dataclass
class _Ws:
    checks: int = 0
    ai: list[bool] = field(default_factory=lambda: [])

    def check_plan(self, _generation: int, _mutator: str, request: Any, *, ai: bool = False) -> DomainError | None:
        self.checks += 1
        self.ai.append(ai)
        for edit in request.get("edits", ()):
            prices = [i["price"] for i in edit.get("postings", ()) if "price" in i]
            if prices and prices[-1]["number"].startswith("-"):  # a transaction left with a negative price
                return error(ErrorCode.VALIDATION_FAILED, issues=(Issue(path="", message="not read"),))
        return None


@dataclass
class _Ctx:
    ws: _Ws
    caller: Caller = field(default_factory=lambda: Caller("window"))


@pytest.mark.parametrize(("count", "bad"), [(64, 50), (64, 1), (64, 64), (200, 137)])
def test_a_large_draft_is_searched_in_about_log2_previews_and_the_refused_transaction_found(
    count: int, bad: int
) -> None:
    rows: dict[TargetKey, TransactionRow] = {(f"t-{n}", f"h-{n}"): _row(n) for n in range(1, count + 1)}
    steps = [_price(n, "-2" if n == bad else "2") for n in range(1, count + 1)]
    ws = _Ws()
    found = _refused_target(_Ctx(ws), 1, steps, rows)  # pyright: ignore[reportArgumentType]
    assert found is not None
    assert found[0] == (f"t-{bad}", f"h-{bad}")  # S1079: with the engine's refusal of it alone
    assert ws.checks <= count.bit_length() + 2


def test_must_not_pass_a_fixed_transaction_is_named_when_a_later_step_fixed_it() -> None:
    rows: dict[TargetKey, TransactionRow] = {(f"t-{n}", f"h-{n}"): _row(n) for n in range(1, 9)}
    steps = [_price(n, "-2") for n in range(1, 9)] + [_price(n, "2") for n in range(1, 9) if n != 6]
    ws = _Ws()
    found = _refused_target(_Ctx(ws), 1, steps, rows)  # pyright: ignore[reportArgumentType]
    assert found is not None
    assert found[0] == ("t-6", "h-6")
