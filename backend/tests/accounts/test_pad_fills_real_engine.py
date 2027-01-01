"""What the plan's pads fill, end to end on the real engine (S1070, broad review BR-8: A-1 confirmed, A-2).

Before S1070 the engine computed the fills in every preview and refused the whole plan as a fault when a padding's
check had no place of Beancount's own: on a ledger with a `pad` and a following `balance` that carries a user's
`lineno:` line, every change through Finzytrack was refused ("write refused, check failed"). Now only the balance
checks' mutators ask for the fills; the others plan on such a ledger, and a balance check whose fill Beancount's padding
cannot tell (two checks claim one place) is refused by name, `PAD_FILLS_UNKNOWN`, never guessed.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from app import main
from app.domain.errors import DomainError
from app.platform.errors import ErrorCode
from tests.ops.operations_real_engine_support import LINEAGE, call
from tests.transactions.totals_oracle_support import running

pytestmark = [pytest.mark.needs_process_control, pytest.mark.cap("CAP-ACCT-ASSERTIONS"), pytest.mark.inv("INV-22")]

OPENS = """option "operating_currency" "USD"

2020-01-01 open Assets:Cash
2020-01-01 open Assets:Bank
2020-01-01 open Equity:Opening
2020-01-01 open Expenses:Food
"""
USER_LINENO = (
    OPENS
    + """
2020-01-01 pad Assets:Cash Equity:Opening
2020-01-05 balance Assets:Cash  100.00 USD
  lineno: 7
"""
)
"""Broad review A-1's ledger: the check the pad fills carries a user's `lineno:` line."""
NOT_TOLD = (
    OPENS
    + """
2020-01-01 pad Assets:Cash Equity:Opening
2020-01-05 balance Assets:Cash  100.00 USD
  lineno: 50
2020-01-06 balance Assets:Bank  0.00 USD
  lineno: 50
"""
)
"""Two USD checks of two accounts claim one line (50): the pad's padding at that place cannot say which it fills."""


def opened(tmp_path_factory: pytest.TempPathFactory, text: str) -> Iterator[main.UserContainer]:
    root = tmp_path_factory.mktemp("padfills")
    books = root / "Books"
    books.mkdir()
    (books / "main.beancount").write_text(text, encoding="utf-8")
    (books / ".finzytrack").mkdir()
    (books / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}',
        encoding="utf-8",
    )
    with running(books, root) as container:
        yield container


@pytest.fixture(scope="module")
def user_lineno(tmp_path_factory: pytest.TempPathFactory) -> Iterator[main.UserContainer]:
    yield from opened(tmp_path_factory, USER_LINENO)


@pytest.fixture(scope="module")
def not_told(tmp_path_factory: pytest.TempPathFactory) -> Iterator[main.UserContainer]:
    yield from opened(tmp_path_factory, NOT_TOLD)


def key_of(user: main.UserContainer) -> str:
    key = user.current_workspace().key
    assert key is not None
    return key


def lunch(user: main.UserContainer) -> Any:
    payload = {
        "date": "2020-02-01",
        "payee": "Cafe",
        "narration": "Lunch",
        "postings": [{"account": "Expenses:Food", "amount": "4.00", "commodity": "USD"}, {"account": "Assets:Bank"}],
    }
    return call(user, "transactions.add", key_of(user), payload).envelope.data


@pytest.mark.op("transactions.add")
@pytest.mark.op("changes.apply")
@pytest.mark.op("changes.propose_undo")
def test_a_transaction_added_and_its_undo_plan_on_the_user_lineno_ledger(user_lineno: main.UserContainer) -> None:
    """A-1's probe end to end: before S1070 the add was `WRITE_REFUSED_CHECK_FAILED {errors}` (a fault)."""
    key = key_of(user_lineno)
    plan = lunch(user_lineno)
    assert plan.new_errors == []
    args = {"plan_id": plan.plan_id, "preview_hash": plan.preview_hash}
    applied = call(user_lineno, "changes.apply", key, args).envelope.data
    assert applied.status == "applied"
    call(user_lineno, "workspace.version", key, {})  # waits for the save's rebuild
    undo = call(user_lineno, "changes.propose_undo", key, {"change_id": applied.change_id}).envelope.data
    assert undo.new_errors == []


@pytest.mark.op("reconcile.propose_check")
def test_a_balance_check_plans_on_the_user_lineno_ledger(user_lineno: main.UserContainer) -> None:
    """The producer that asks: an older pad's fill of the told check is not the plan's, so the check plans."""
    inp = {"account": "Assets:Bank", "day_end": "2020-01-20", "amounts": [{"number": "0.00", "commodity": "USD"}]}
    plan = call(user_lineno, "reconcile.propose_check", key_of(user_lineno), inp).envelope.data
    assert plan.new_errors == []


@pytest.mark.op("transactions.add")
def test_a_transaction_added_plans_where_the_padding_is_not_told(not_told: main.UserContainer) -> None:
    assert lunch(not_told).new_errors == []


@pytest.mark.op("reconcile.propose_check")
@pytest.mark.error_code("PAD_FILLS_UNKNOWN")
def test_a_pad_whose_fill_is_not_told_is_refused_by_name(not_told: main.UserContainer) -> None:
    """A EUR check on Assets:Cash with a pad: the pad also fills the later USD check at line 50, which Assets:Bank's
    check claims too. Which check it fills is not told, so the plan is refused by name; nothing is guessed or
    written."""
    inp = {
        "account": "Assets:Cash",
        "day_end": "2020-01-02",
        "amounts": [{"number": "0.00", "commodity": "EUR"}],  # agrees: the pad stays free for USD
        "pad_from": "Equity:Opening",
    }
    with pytest.raises(DomainError) as refused:
        call(not_told, "reconcile.propose_check", key_of(not_told), inp)
    assert refused.value.code == ErrorCode.PAD_FILLS_UNKNOWN
