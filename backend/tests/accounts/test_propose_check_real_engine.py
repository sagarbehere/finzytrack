"""`reconcile.propose_check` end to end on a demo copy with the real engine (S2000; A-accounts AC4; ADR-0028,
ADR-0067, ADR-0014 as amended; INV-13, INV-15, INV-01).

The figures come from `accounts.balances` on the same copy (the ledger's own balance at the end of the day), so a check
that agrees and one that does not are told apart by Beancount, never by this test. Most tests run on a workspace
carrying the test-copy mark (`recorded_mark`, as `test_apply_real_engine.py`); `balance.add` is promoted since S2001,
so a real ledger saves it too (`test_s2001_…`).
"""

from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app import main
from app.domain.errors import DomainError
from app.platform.errors import ErrorCode
from tests.changes.apply_real_engine_support import marked
from tests.ops.operations_real_engine_support import call, ledger_bytes, newline_of, started, stopped

pytestmark = [
    pytest.mark.needs_process_control,
    pytest.mark.op("reconcile.propose_check"),
    pytest.mark.cap("CAP-ACCT-ASSERTIONS"),
    pytest.mark.inv("INV-13"),
    pytest.mark.inv("INV-01"),
]

BANK = "Assets:Bank:Checking"
EQUITY = "Equity:Opening-Balances"


@pytest.fixture
def copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[main.UserContainer]:
    container = marked(tmp_path, monkeypatch)
    try:
        yield container
    finally:
        stopped(container)


def key_of(user: main.UserContainer) -> str:
    key = user.current_workspace().key
    assert key is not None
    return key


def balance(user: main.UserContainer, key: str, account: str, day: str) -> Decimal:
    """The ledger's own USD balance of `account` at the end of `day` (`accounts.balances`)."""
    page = call(user, "accounts.balances", key, {"as_of": day, "limit": 1000}).envelope.data
    item = next(i for i in page.items if i.name == account)
    return next(Decimal(c.units) for c in item.commodities if c.commodity == "USD")


def propose(user: main.UserContainer, key: str, **inp: Any) -> Any:
    return call(user, "reconcile.propose_check", key, inp).envelope.data


def apply(user: main.UserContainer, key: str, plan: Any) -> Any:
    args: dict[str, Any] = {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash}
    return call(user, "changes.apply", key, args).envelope.data


def test_an_agreeing_check_is_planned_with_no_error_and_saved_as_one_line_dated_the_next_day(
    copy: main.UserContainer, tmp_path: Path
) -> None:
    key = key_of(copy)
    folder = tmp_path / "Demo"
    before = ledger_bytes(folder)
    figure = balance(copy, key, BANK, "2026-10-31")
    plan = propose(copy, key, account=BANK, day_end="2026-10-31", amounts=[{"number": str(figure), "commodity": "USD"}])
    assert plan.new_errors == []
    assert plan.ack_required is False
    assert plan.summary == "Add a balance check at the end of 2026-10-31 (1 commodity)."
    assert ledger_bytes(folder) == before  # INV-13: a propose writes nothing
    assert apply(copy, key, plan).status == "applied"
    after = ledger_bytes(folder)
    [changed] = [p for p in after if after[p] != before.get(p)]
    old, new = before[changed].decode(), after[changed].decode()
    assert new.startswith(old)  # inserts only: every byte before is kept
    nl = newline_of(before[changed])
    exponent = figure.as_tuple().exponent
    assert isinstance(exponent, int)
    assert exponent >= -2  # the demo writes USD with two decimals, so its scale is 2
    written = f"{figure:.2f}"
    assert new[len(old) :] == f"{nl}2026-11-01 balance {BANK}  {written} USD{nl}"
    call(copy, "workspace.version", key, {})  # waits for the save's rebuild
    marks = call(copy, "reconcile.status", key, {"account": BANK}).envelope.data.items
    [usd] = [c for m in marks for c in m.commodities if c.commodity == "USD"]
    assert (usd.state, usd.reconciled_through) == ("reconciled", "2026-10-31")


def test_a_check_that_does_not_agree_lists_beancounts_error_to_acknowledge(copy: main.UserContainer) -> None:
    """ADR-0067: a failing check is advice; Beancount's own `BalanceError` is listed and must be acknowledged."""
    key = key_of(copy)
    figure = balance(copy, key, BANK, "2026-10-31") + Decimal("60.00")
    plan = propose(copy, key, account=BANK, day_end="2026-10-31", amounts=[{"number": str(figure), "commodity": "USD"}])
    assert [e.type for e in plan.new_errors] == ["BalanceError"]
    assert plan.ack_required is True


def test_a_padded_check_fills_the_difference_from_the_source(copy: main.UserContainer, tmp_path: Path) -> None:
    key = key_of(copy)
    figure = balance(copy, key, BANK, "2026-10-31") + Decimal("60.00")
    plan = propose(
        copy,
        key,
        account=BANK,
        day_end="2026-10-31",
        amounts=[{"number": str(figure), "commodity": "USD"}],
        pad_from=EQUITY,
    )
    assert plan.new_errors == []
    assert {(d.account, d.commodity, Decimal(d.delta)) for d in plan.net_effect} == {
        (BANK, "USD", Decimal("60.00")),
        (EQUITY, "USD", Decimal("-60.00")),
    }
    assert apply(copy, key, plan).status == "applied"
    text = "".join(b.decode() for b in ledger_bytes(tmp_path / "Demo").values())
    assert f"2026-10-31 pad {BANK} {EQUITY}" in text


def test_a_pad_that_breaks_an_earlier_passing_check_is_reported_by_the_guard(copy: main.UserContainer) -> None:
    """shared-layer §3.4 (S0239): a pad moves money in its source too, so a check on the source after it that passed
    now fails; the Proposal names it in `breaks_reconciled` before anything is saved."""
    key = key_of(copy)
    held = balance(copy, key, EQUITY, "2026-10-31")
    first = propose(
        copy, key, account=EQUITY, day_end="2026-10-31", amounts=[{"number": str(held), "commodity": "USD"}]
    )
    assert first.new_errors == []
    assert apply(copy, key, first).status == "applied"
    call(copy, "workspace.version", key, {})
    figure = balance(copy, key, BANK, "2026-10-15") + Decimal("60.00")
    plan = propose(
        copy,
        key,
        account=BANK,
        day_end="2026-10-15",
        amounts=[{"number": str(figure), "commodity": "USD"}],
        pad_from=EQUITY,
    )
    assert [(str(b.account), str(b.date)) for b in plan.breaks_reconciled] == [(EQUITY, "2026-11-01")]


def test_s2001_on_a_real_ledger_the_padded_check_is_saved_recorded_and_undone_back_to_its_bytes(
    tmp_path: Path,
) -> None:
    """S2001 (ADR-0014 as amended; owner, 2026-12-17: "Clear balance.add now (Recommended)"): `balance.add` is
    promoted, so on a workspace with no test-copy mark (every workspace before M3: a real ledger) the check and its
    pad are saved as planned and recorded, and the undo gives back the ledger's bytes before exactly. Before S2001
    the apply was `UNPROMOTED_MUTATOR_ON_REAL_LEDGER`, nothing written."""
    user = started(tmp_path)
    try:
        key = key_of(user)
        folder = tmp_path / "Demo"
        before = ledger_bytes(folder)
        figure = balance(user, key, BANK, "2026-10-31") + Decimal("60.00")
        amounts = [{"number": str(figure), "commodity": "USD"}]
        plan = propose(user, key, account=BANK, day_end="2026-10-31", amounts=amounts, pad_from=EQUITY)
        assert plan.new_errors == []
        applied = apply(user, key, plan)
        assert applied.status == "applied"
        after = ledger_bytes(folder)
        [changed] = [p for p in after if after[p] != before.get(p)]
        old, new = before[changed].decode(), after[changed].decode()
        assert new.startswith(old)  # inserts only
        nl = newline_of(before[changed])
        assert new[len(old) :] == (
            f"{nl}2026-10-31 pad {BANK} {EQUITY}{nl}{nl}2026-11-01 balance {BANK}  {figure:.2f} USD{nl}"
        )
        call(user, "workspace.version", key, {})  # waits for the save's rebuild
        undo = call(user, "changes.propose_undo", key, {"change_id": applied.change_id}).envelope.data
        undone = call(user, "changes.apply", key, {"plan_id": undo.plan_id, "preview_hash": undo.preview_hash})
        assert undone.envelope.data.status == "applied"
        assert ledger_bytes(folder) == before
        got = call(user, "changes.get", key, {"change_id": applied.change_id}).envelope.data
        assert (got.status, got.undone) == ("applied", True)
    finally:
        stopped(user)


def test_an_unknown_account_is_refused_before_the_engine_is_asked(copy: main.UserContainer) -> None:
    key = key_of(copy)
    with pytest.raises(DomainError) as refused:
        propose(
            copy, key, account="Assets:Bank:Nope", day_end="2026-10-31", amounts=[{"number": "1", "commodity": "USD"}]
        )
    assert refused.value.code == ErrorCode.ACCOUNT_UNKNOWN


def test_a_second_check_of_the_same_day_is_advice_the_save_asks_to_acknowledge(
    copy: main.UserContainer, tmp_path: Path
) -> None:
    """Owner, 2026-12-16: "Advice, 'Save anyway?' (Recommended)". Beancount accepts an equal second check silently;
    Finzytrack lists one advice to acknowledge (`ack_required`), the apply without it is `ACK_REQUIRED` and writes
    nothing, and with it the second check is saved (integrity blocks, accounting advises: ADR-0067)."""
    key = key_of(copy)
    folder = tmp_path / "Demo"
    figure = balance(copy, key, BANK, "2026-10-31")
    amounts = [{"number": str(figure), "commodity": "USD"}]
    first = propose(copy, key, account=BANK, day_end="2026-10-31", amounts=amounts)
    assert first.ack_required is False
    assert apply(copy, key, first).status == "applied"
    call(copy, "workspace.version", key, {})  # waits for the save's rebuild
    again = propose(copy, key, account=BANK, day_end="2026-10-31", amounts=amounts)
    assert [(e.type, str(e.account), str(e.date)) for e in again.new_errors] == [
        ("BalanceCheckExists", BANK, "2026-11-01")
    ]
    assert again.ack_required is True
    assert [e.advice for e in again.new_errors] == [True]  # Finzytrack's advice, not a Beancount error (W3)
    assert again.breaks_reconciled == []
    before = ledger_bytes(folder)
    with pytest.raises(DomainError) as refused:
        apply(copy, key, again)
    assert refused.value.code == ErrorCode.ACK_REQUIRED
    assert ledger_bytes(folder) == before
    args = {
        "plan_id": again.plan_id,
        "preview_hash": again.preview_hash,
        "acknowledged_error_keys": [again.new_errors[0].key],
    }
    applied = call(copy, "changes.apply", key, args).envelope.data
    assert applied.status == "applied"
    # verifier W4: the change's record keeps the acknowledged advice's own text (its type and words)
    record = call(copy, "changes.get", key, {"change_id": applied.change_id}).envelope.data.change
    assert [(e.type, e.message) for e in record.acknowledged_errors] == [
        (
            "BalanceCheckExists",
            "This account already has a balance check of USD at the end of 2026-10-31. Saving adds a second one.",
        )
    ]
    text = "".join(b.decode() for b in ledger_bytes(folder).values())
    assert text.count(f"2026-11-01 balance {BANK}  {figure:.2f} USD") == 2
