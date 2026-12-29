"""The reconciled-balance guard end to end (S0239; shared-layer §3.4, §10 A's T4; ADR-0073 decision 3): the composition
root's container, the real engine, a demo copy with four balance assertions of our own, marked as a test copy as
`test_apply_real_engine.py` marks it.

Beancount decides every verdict and number; the guard decides only "passed in the generation the propose read". The
ledger is synthetic (INV-23). Spec: a payment dated before an assertion that passes breaks it, with `expected` its
amount, `actual` the balance after and `off_by` the difference; an assertion that already failed, or one dated before
the payment, is not listed; a `pad` before the assertion absorbs the change (the stated limit); the apply records the
list in the trail and `changes.get` answers it.
"""

from __future__ import annotations

import functools
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app import main
from app.workspaces.applies import WorkspaceApplies
from tests.ops.operations_real_engine_support import call, started, stopped
from tests.workspaces.writes_end_to_end_support import recorded_mark

pytestmark = [
    pytest.mark.needs_process_control,
    pytest.mark.inv("INV-06"),
    pytest.mark.inv("INV-13"),
    pytest.mark.cap("CAP-AI-PROPOSALS"),
]

OURS = (
    b"\n"
    b"2026-01-01 open Assets:Pocket USD\n"
    b"2026-01-01 open Assets:Jar USD\n"
    b"2026-01-01 open Assets:Padded USD\n"
    b"2026-01-01 open Expenses:Snacks USD\n"
    b"2026-01-01 open Equity:Topups USD\n"
    b"\n"
    b'2026-11-01 * "Topup" "cash"\n'
    b"  Assets:Pocket  100.00 USD\n"
    b"  Equity:Topups\n"
    b"\n"
    b"2026-11-01 pad Assets:Padded Equity:Topups\n"
    b"\n"
    b"2026-11-30 balance Assets:Pocket  100.00 USD\n"  # passes: reconciled
    b"2026-11-30 balance Assets:Jar  5.00 USD\n"  # fails already: the jar holds nothing
    b"2026-11-30 balance Assets:Padded  50.00 USD\n"  # passes through the pad
)


@pytest.fixture
def copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[main.UserContainer]:
    books = tmp_path / "Demo"
    marks: dict[str, Any] = {}

    def mark(_key: str) -> Any:
        if "mark" not in marks:
            marks["mark"] = recorded_mark(books)
        return marks["mark"]

    monkeypatch.setattr(main, "WorkspaceApplies", functools.partial(WorkspaceApplies, mark=mark))
    container = started(tmp_path, lambda root: root + OURS)
    try:
        yield container
    finally:
        stopped(container)


def snack(date: str, account: str) -> dict[str, Any]:
    return {
        "date": date,
        "narration": "Snack",
        "postings": [
            {"account": "Expenses:Snacks", "amount": "5.00", "commodity": "USD"},
            {"account": account},
        ],
    }


def propose(user: main.UserContainer, payload: dict[str, Any]) -> Any:
    key = user.current_workspace().key
    assert key is not None
    return call(user, "transactions.add", key, payload).envelope.data


@pytest.mark.op("transactions.add")
@pytest.mark.op("changes.apply")
@pytest.mark.op("changes.get")
def test_a_snack_dated_before_a_reconciled_assertion_breaks_it_and_the_apply_records_it(
    copy: main.UserContainer,
) -> None:
    key = copy.current_workspace().key
    assert key is not None
    plan = propose(copy, snack("2026-11-20", "Assets:Pocket"))
    [error] = plan.new_errors
    assert (error.type, error.account, error.date) == ("BalanceError", "Assets:Pocket", "2026-11-30")
    [broken] = plan.breaks_reconciled
    assert (broken.key, broken.account, broken.date, broken.commodity) == (
        error.key,
        "Assets:Pocket",
        "2026-11-30",
        "USD",
    )
    assert (broken.expected, broken.actual, broken.off_by) == ("100.00", "95.00", "-5.00")
    assert plan.ack_required is True

    applied = call(
        copy,
        "changes.apply",
        key,
        {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash, "acknowledged_error_keys": [error.key]},
    ).envelope.data
    assert applied.status == "applied"
    record = call(copy, "changes.get", key, {"change_id": applied.change_id}).envelope.data.change
    assert record is not None
    assert record.breaks_reconciled is not None
    assert [(b.key, b.account, b.expected, b.actual, b.off_by) for b in record.breaks_reconciled] == [
        (error.key, "Assets:Pocket", "100.00", "95.00", "-5.00")
    ]


@pytest.mark.op("transactions.add")
@pytest.mark.parametrize(
    ("date", "account", "errors"),
    [
        pytest.param("2026-11-20", "Assets:Jar", 1, id="an assertion that already failed"),
        pytest.param("2026-12-02", "Assets:Pocket", 0, id="a snack after the assertion"),
        pytest.param("2026-11-20", "Assets:Padded", 0, id="a pad before the assertion absorbs it (stated limit)"),
    ],
)
def test_a_snack_that_breaks_no_reconciled_assertion_lists_none(
    copy: main.UserContainer, date: str, account: str, errors: int
) -> None:
    """The jar's assertion failed before the snack: its error is new (its numbers changed) and listed to acknowledge,
    but nothing reconciled broke. After the assertion's date nothing is checked. The pad pads the change away: the
    assertion keeps passing, and the pad's account moves in `net_effect` instead."""
    plan = propose(copy, snack(date, account))
    assert len(plan.new_errors) == errors
    assert plan.breaks_reconciled == []
    if account == "Assets:Padded":
        moved = {(d.account, d.delta) for d in plan.net_effect}
        # the pad's own transaction took the change: 5.00 USD more from Equity:Topups, the padded account unmoved
        assert moved == {("Expenses:Snacks", "5.00"), ("Equity:Topups", "-5.00")}
