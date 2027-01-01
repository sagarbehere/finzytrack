"""`reconcile.propose_check_edit` and `_delete` end to end on a demo copy with the real engine (S2006; A-accounts AC4b;
ADR-0028, ADR-0067, ADR-0014 as amended; INV-01, INV-13).

Each check is first added through `reconcile.propose_check` (its figure from `accounts.balances`, so Beancount alone
says whether it agrees) and its reference read back from `accounts.get`, as the window and an AI read it. The bytes
the slice protects are compared with the files before: only the check's and its pad's lines change. `balance.edit` and
`balance.delete` are not promoted (ADR-0014), so the tests run on a workspace with the test-copy mark, and a real
ledger refuses the save.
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


def balance(user: main.UserContainer, key: str, day: str) -> Decimal:
    page = call(user, "accounts.balances", key, {"as_of": day, "limit": 1000}).envelope.data
    item = next(i for i in page.items if i.name == BANK)
    return next(Decimal(c.units) for c in item.commodities if c.commodity == "USD")


def apply(user: main.UserContainer, key: str, plan: Any, *, ack: bool = False) -> Any:
    args: dict[str, Any] = {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash}
    if ack:
        args["acknowledged_error_keys"] = [e.key for e in plan.new_errors]
    out = call(user, "changes.apply", key, args).envelope.data
    call(user, "workspace.version", key, {})  # waits for the save's rebuild
    return out


def add(user: main.UserContainer, key: str, day_end: str, figure: Decimal, *, pad: bool) -> None:
    amounts = [{"number": f"{figure:.2f}", "commodity": "USD"}]
    inp: dict[str, Any] = {"account": BANK, "day_end": day_end, "amounts": amounts}
    if pad:
        inp["pad_from"] = EQUITY
    plan = call(user, "reconcile.propose_check", key, inp).envelope.data
    assert apply(user, key, plan, ack=True).status == "applied"


def target_of(user: main.UserContainer, key: str, day_end: str) -> dict[str, Any]:
    checks = call(user, "accounts.get", key, {"account": BANK}).envelope.data.checks.items
    (found,) = [c for c in checks if str(c.day_end) == day_end and c.commodity == "USD"]
    assert found.target is not None
    return found.target.model_dump(mode="json")


@pytest.mark.op("reconcile.propose_check_edit")
def test_an_amount_edit_changes_only_the_number_and_its_pad_fills_the_new_difference(
    copy: main.UserContainer, tmp_path: Path
) -> None:
    key = key_of(copy)
    folder = tmp_path / "Demo"
    figure = balance(copy, key, "2026-10-31") + Decimal("60.00")
    add(copy, key, "2026-10-31", figure, pad=True)
    before = ledger_bytes(folder)
    plan = call(
        copy,
        "reconcile.propose_check_edit",
        key,
        {"target": target_of(copy, key, "2026-10-31"), "set": {"number": f"{figure + 10}"}},
    ).envelope.data
    assert plan.new_errors == []  # its own pad fills the new difference: asked, no advice
    assert ledger_bytes(folder) == before  # INV-13
    assert apply(copy, key, plan).status == "applied"
    after = ledger_bytes(folder)
    [changed] = [p for p in after if after[p] != before[p]]
    assert after[changed].decode() == before[changed].decode().replace(
        f"2026-11-01 balance {BANK}  {figure:.2f} USD", f"2026-11-01 balance {BANK}  {figure + 10:.2f} USD"
    )


@pytest.mark.op("reconcile.propose_check_edit")
def test_a_day_edit_moves_the_check_and_its_pad_and_the_undo_gives_the_bytes_back(
    copy: main.UserContainer, tmp_path: Path
) -> None:
    key = key_of(copy)
    folder = tmp_path / "Demo"
    figure = balance(copy, key, "2026-10-31") + Decimal("60.00")
    add(copy, key, "2026-10-31", figure, pad=True)
    before = ledger_bytes(folder)
    edit = {"target": target_of(copy, key, "2026-10-31"), "set": {"day_end": "2026-10-30"}}
    plan = call(copy, "reconcile.propose_check_edit", key, edit).envelope.data
    applied = apply(copy, key, plan, ack=True)
    assert applied.status == "applied"
    after = ledger_bytes(folder)
    [changed] = [p for p in after if after[p] != before[p]]
    nl = newline_of(before[changed])
    old = before[changed].decode()
    assert after[changed].decode() == old.replace(
        f"2026-10-31 pad {BANK} {EQUITY}{nl}", f"2026-10-30 pad {BANK} {EQUITY}{nl}"
    ).replace(f"2026-11-01 balance {BANK}", f"2026-10-31 balance {BANK}")
    undo = call(copy, "changes.propose_undo", key, {"change_id": applied.change_id}).envelope.data
    assert apply(copy, key, undo, ack=True).status == "applied"
    assert ledger_bytes(folder) == before


@pytest.mark.op("reconcile.propose_check_delete")
def test_a_delete_with_its_pad_removes_exactly_both_entries(copy: main.UserContainer, tmp_path: Path) -> None:
    key = key_of(copy)
    folder = tmp_path / "Demo"
    figure = balance(copy, key, "2026-10-31") + Decimal("60.00")
    add(copy, key, "2026-10-31", figure, pad=True)
    before = ledger_bytes(folder)
    plan = call(
        copy, "reconcile.propose_check_delete", key, {"target": target_of(copy, key, "2026-10-31"), "with_pad": True}
    ).envelope.data
    assert plan.entries is None  # D6 (a): the review cannot list a check or a pad yet
    assert apply(copy, key, plan, ack=True).status == "applied"
    after = ledger_bytes(folder)
    [changed] = [p for p in after if after[p] != before[p]]
    nl = newline_of(before[changed])
    assert after[changed].decode() == before[changed].decode().replace(
        f"2026-10-31 pad {BANK} {EQUITY}{nl}", ""
    ).replace(f"2026-11-01 balance {BANK}  {figure:.2f} USD{nl}", "")


@pytest.mark.op("reconcile.propose_check_delete")
def test_deleting_a_padded_check_but_keeping_its_pad_advises_what_the_pad_fills_next(
    copy: main.UserContainer,
) -> None:
    """S2006's M4, through Beancount: check A (end of 2026-10-15) is padded +60.00; check B (end of 2026-10-31) agrees
    with the ledger as padded. Delete A keeping its pad: Beancount hands the pad on to B, which now passes only by the
    pad. Nothing the plan writes says so; the advice does, and the save asks for it."""
    key = key_of(copy)
    add(copy, key, "2026-10-15", balance(copy, key, "2026-10-15") + Decimal("60.00"), pad=True)
    add(copy, key, "2026-10-31", balance(copy, key, "2026-10-31"), pad=False)
    plan = call(
        copy, "reconcile.propose_check_delete", key, {"target": target_of(copy, key, "2026-10-15"), "with_pad": False}
    ).envelope.data
    advice = [e for e in plan.new_errors if e.advice]
    assert [(e.type, str(e.date)) for e in advice] == [("EarlierPadFills", "2026-10-15")]
    assert "+60.00 USD" in str(advice[0].message)
    assert "at the end of 2026-10-31" in str(advice[0].message)
    assert plan.ack_required is True


@pytest.mark.op("reconcile.propose_check_edit")
def test_a_fill_that_stays_as_it_was_is_silent(copy: main.UserContainer) -> None:
    """Verifier round 1, V4: two padded checks; the later one's amount edited. The earlier pad's fill is the same in
    the generation's padding and the plan's (the mirror's text and the engine's agree), so nothing is advised: neither
    as new nor as gone."""
    key = key_of(copy)
    add(copy, key, "2026-10-15", balance(copy, key, "2026-10-15") + Decimal("60.00"), pad=True)
    add(copy, key, "2026-10-31", balance(copy, key, "2026-10-31") + Decimal("25.50"), pad=True)
    figure = balance(copy, key, "2026-10-31")
    edit = {"target": target_of(copy, key, "2026-10-31"), "set": {"number": f"{figure + 1}"}}
    plan = call(copy, "reconcile.propose_check_edit", key, edit).envelope.data
    assert [e for e in plan.new_errors if e.advice] == []


PARENT_PAD = (
    "\n2023-12-01 open Assets:Bank\n"
    "2023-12-01 open Assets:Bank:Wallet\n"
    "2023-12-01 open Equity:Other\n"
    '2026-10-01 * "Bureau" "cash"\n'
    "  Assets:Bank:Wallet  5.00 EUR\n"
    "  Equity:Other  -5.00 EUR\n"
    "2026-10-14 pad Assets:Bank Equity:Other\n"
    "2026-10-16 balance Assets:Bank:Wallet  7.00 EUR\n"
)
"""A pad on the account above the checked one, written by hand (Finzytrack offers none on a parent), which also fills
a EUR check, so it stays used whatever happens to a USD check (red team round 1's a9 on the demo)."""


@pytest.fixture
def parent_padded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[main.UserContainer]:
    container = marked(tmp_path, monkeypatch, lambda root: root + PARENT_PAD.encode())
    try:
        yield container
    finally:
        stopped(container)


def units(user: main.UserContainer, key: str, account: str, day: str) -> Decimal:
    page = call(user, "accounts.balances", key, {"as_of": day, "limit": 1000}).envelope.data
    item = next(i for i in page.items if i.name == account)
    return next(Decimal(c.units) for c in item.commodities if c.commodity == "USD")


@pytest.mark.op("reconcile.propose_check_delete")
def test_deleting_a_check_a_parents_pad_filled_advises_the_fill_that_goes(parent_padded: main.UserContainer) -> None:
    """F1, through Beancount: the parent's pad fills the Checking check by minus the Savings balance (Beancount
    compares a check with the pad's whole subtree and books the difference on the parent). Delete the check: the
    fill is gone, so Assets:Bank changes by that amount, and Beancount says nothing (the pad still fills the EUR
    check, so it is not unused). The advice says so, and the save asks for it."""
    user = parent_padded
    key = key_of(user)
    savings = units(user, key, "Assets:Bank:Savings", "2026-10-15")
    assert savings != 0
    add(user, key, "2026-10-15", balance(user, key, "2026-10-15"), pad=False)  # agrees; the parent's pad fills it
    plan = call(
        user, "reconcile.propose_check_delete", key, {"target": target_of(user, key, "2026-10-15"), "with_pad": False}
    ).envelope.data
    advice = [e for e in plan.new_errors if e.advice]
    assert [(e.type, e.account, str(e.date)) for e in advice] == [("EarlierPadFills", "Assets:Bank", "2026-10-14")]
    assert str(advice[0].message) == (
        "After this change, the pad of the parent account Assets:Bank, dated 2026-10-14 from Equity:Other, no longer"
        f" adds {-savings:+.2f} USD to Assets:Bank itself for the USD balance check of {BANK} at the end of 2026-10-15."
    )
    assert [e for e in plan.new_errors if not e.advice] == []  # Beancount itself reports nothing
    assert plan.ack_required is True


@pytest.mark.op("reconcile.propose_check_edit")
def test_a_stale_reference_is_target_changed(copy: main.UserContainer) -> None:
    key = key_of(copy)
    figure = balance(copy, key, "2026-10-31")
    add(copy, key, "2026-10-31", figure, pad=False)
    stale = target_of(copy, key, "2026-10-31")
    plan = call(copy, "reconcile.propose_check_edit", key, {"target": stale, "set": {"number": f"{figure + 1}"}})
    assert apply(copy, key, plan.envelope.data, ack=True).status == "applied"
    with pytest.raises(DomainError) as refused:
        call(copy, "reconcile.propose_check_edit", key, {"target": stale, "set": {"number": f"{figure + 2}"}})
    assert refused.value.code == ErrorCode.TARGET_CHANGED


@pytest.mark.op("reconcile.propose_check_delete")
def test_on_a_real_ledger_the_unpromoted_delete_is_refused_and_nothing_is_written(tmp_path: Path) -> None:
    """ADR-0014 as amended: `balance.delete` is not promoted; a workspace with no test-copy mark refuses the save."""
    user = started(tmp_path)
    try:
        key = key_of(user)
        add(user, key, "2026-10-31", balance(user, key, "2026-10-31"), pad=False)  # `balance.add` is promoted (S2001)
        before = ledger_bytes(tmp_path / "Demo")
        plan = call(
            user,
            "reconcile.propose_check_delete",
            key,
            {"target": target_of(user, key, "2026-10-31"), "with_pad": False},
        ).envelope.data
        with pytest.raises(DomainError) as refused:
            apply(user, key, plan)
        assert refused.value.code == ErrorCode.UNPROMOTED_MUTATOR_ON_REAL_LEDGER
        assert ledger_bytes(tmp_path / "Demo") == before
    finally:
        stopped(user)


TWINS = """option "operating_currency" "EUR"
2024-01-01 commodity EUR
2024-01-01 commodity USD
2024-01-01 open Assets:Bank:Checking
2024-01-01 open Equity:Adj
2024-01-01 open Equity:Other
2024-01-01 open Income:Salary
2024-01-05 * "pay"
  Assets:Bank:Checking  100.00 EUR
  Assets:Bank:Checking  10.00 USD
  Income:Salary  -100.00 EUR
  Income:Salary  -10.00 USD
2024-01-20 pad Assets:Bank:Checking Equity:Adj
  memo: "first"
2024-01-20 pad Assets:Bank:Checking Equity:Adj
  memo: "second"
2024-02-01 balance Assets:Bank:Checking  150.00 EUR
2024-02-28 pad Assets:Bank:Checking Equity:Other
2024-03-01 balance Assets:Bank:Checking  17.00 USD
"""
"""Red team round 2's rigs on one ledger: two pads of the checking account dated 2024-01-20 from Equity:Adj (another
memo, so another digest; Beancount pairs the later one with the EUR check and reports the first unused), and a pad
dated 2024-02-28 from Equity:Other filling the USD check."""


@pytest.fixture
def twins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[main.UserContainer]:
    container = marked(tmp_path, monkeypatch, lambda _root: TWINS.encode())
    try:
        yield container
    finally:
        stopped(container)


def eur_target(user: main.UserContainer, key: str) -> dict[str, Any]:
    checks = call(user, "accounts.get", key, {"account": BANK}).envelope.data.checks.items
    (found,) = [c for c in checks if c.commodity == "EUR"]
    assert found.target is not None
    return found.target.model_dump(mode="json")


@pytest.mark.op("reconcile.propose_check_edit")
@pytest.mark.error_code("PAD_AMBIGUOUS")
def test_pads_finzytrack_cannot_tell_apart_are_refused_through_beancount(twins: main.UserContainer) -> None:
    """Fix round 2 (owner, 2026-12-30: "option 2"): removing the EUR check's pad, or deleting it with the check, would
    hand its fill to the twin unseen (RT2-2, V2-1); moving the check to the end of 2024-02-28 with its pad from
    Equity:Other would give it the USD pad's date and source (RT2-1). Each is refused before planning; an amount
    edit leaves the pad as it is and plans with no advice (the own pad fills the new difference; the twin stays
    unused; the USD fill is as it was)."""
    key = key_of(twins)
    t = eur_target(twins, key)
    refused_changes: list[tuple[str, dict[str, Any]]] = [
        ("reconcile.propose_check_edit", {"target": t, "pad": "remove"}),
        ("reconcile.propose_check_delete", {"target": t, "with_pad": True}),
        (
            "reconcile.propose_check_edit",
            {"target": t, "set": {"day_end": "2024-02-28"}, "pad": {"source": "Equity:Other"}},
        ),
    ]
    for op, args in refused_changes:
        with pytest.raises(DomainError) as refused:
            call(twins, op, key, args)
        assert refused.value.code == ErrorCode.PAD_AMBIGUOUS, args
    plan = call(twins, "reconcile.propose_check_edit", key, {"target": t, "set": {"number": "160.00"}}).envelope.data
    assert [e for e in plan.new_errors if e.advice] == []


def _usd(user: main.UserContainer, key: str, day: str) -> dict[str, Decimal]:
    """Every account's own USD balance at the end of `day` (`accounts.balances`)."""
    page = call(user, "accounts.balances", key, {"as_of": day, "limit": 1000}).envelope.data
    return {i.name: Decimal(c.units) for i in page.items for c in i.commodities if c.commodity == "USD"}


@pytest.mark.op("reconcile.propose_check_edit")
def test_an_edit_gives_no_advice_about_a_pad_whose_source_is_the_edited_account(copy: main.UserContainer) -> None:
    """S1070 verifier round 3, V3-1: another account's check padded FROM the checking account (an ordinary pattern),
    then the checking account's own padded check edited. The other pad's fill does not change (Beancount pads that
    account by its own balance), and the watched pads are those on the edited account or above it, as the sidecar's
    `padding_of` reads them: the edit gives no advice, as the plain amount edit above."""
    key = key_of(copy)
    declared = {a.name for a in call(copy, "accounts.list", key, {"limit": 1000}).envelope.data.items if a.declared}
    held = _usd(copy, key, "2026-11-30")
    other = next(
        n
        for n in sorted(held)
        if n in declared and n.startswith("Assets:") and not n.startswith(BANK) and not BANK.startswith(n)
    )
    inp: dict[str, Any] = {
        "account": other,
        "day_end": "2026-11-30",
        "amounts": [{"number": f"{held[other] + Decimal('25.00'):.2f}", "commodity": "USD"}],
        "pad_from": BANK,
    }
    plan = call(copy, "reconcile.propose_check", key, inp).envelope.data
    assert apply(copy, key, plan, ack=True).status == "applied"
    figure = balance(copy, key, "2026-10-31") + Decimal("60.00")
    add(copy, key, "2026-10-31", figure, pad=True)
    edit = {"target": target_of(copy, key, "2026-10-31"), "set": {"number": f"{figure + 10}"}}
    plan = call(copy, "reconcile.propose_check_edit", key, edit).envelope.data
    assert plan.new_errors == []
