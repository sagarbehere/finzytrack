"""What the plan's pads fill is computed only for a producer that asks (S1070, broad review BR-8, A-1).

S2000 made the contract compute the fills in every preview, and a padding it could not place refused the whole plan
as a fault: on a ledger with a `pad` and a following `balance` that carries a user's `lineno:` line, every edit through
Finzytrack was refused. Only the balance checks' mutators read the fills (`balance.add`'s advice, `balance.edit` and
`balance.delete`'s changed and gone fills), so only they ask (`Produced.watch` not None); every other producer
prepares on such a ledger, and on one whose padding cannot say which check it fills, with no fills.
"""

from __future__ import annotations

import ast
import inspect
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from beancount.core import data
from beancount.parser import parser

from ledger_engine.ledger import contract, preview
from ledger_engine.ledger.core import account_edit, balance_add, balance_edit, entry_keys, txn_add
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.policy import DESKTOP
from tests.ledger import producer as pr
from tests.ledger.contract_support import baseline, ok, produced
from tests.ledger.txn_add_support import beancount_sums
from tests.ledger.txn_add_support import req as txn_req

pytestmark = [pytest.mark.inv("INV-22")]

OPENS = (
    'option "operating_currency" "USD"\n'
    "2020-01-01 open Assets:Cash\n"
    "2020-01-01 open Assets:Bank\n"
    "2020-01-01 open Equity:Opening\n"
    "2020-01-01 open Expenses:Food\n"
    "2020-01-01 open Liabilities:Card\n"
)
USER_LINENO = OPENS + (
    "2020-01-01 pad Assets:Cash Equity:Opening\n2020-01-05 balance Assets:Cash  100.00 USD\n  lineno: 7\n"
)
"""Broad review A-1's ledger: the check Beancount's pad fills carries a user's `lineno:` line."""
NOT_TOLD = OPENS + (
    "2020-01-01 pad Assets:Cash Equity:Opening\n"
    "2020-01-05 balance Assets:Cash  100.00 USD\n  lineno: 50\n"
    "2020-01-06 balance Assets:Bank  0.00 USD\n  lineno: 50\n"
)
"""A padding that cannot say which of two checks it fills (both claim line 50)."""
LEDGERS = {"user_lineno": USER_LINENO, "not_told": NOT_TOLD}


def write(tmp_path: Path, main: str) -> tuple[str, dict[str, bytes]]:
    folder = tmp_path / "L"
    folder.mkdir()
    (folder / "main.beancount").write_bytes(main.encode())
    root = str(folder / "main.beancount")
    return root, {root: (folder / "main.beancount").read_bytes()}


def prepare(root: str, current: Mapping[str, bytes], made: sd.Produced | se.Refusal) -> contract.Prepared:
    assert isinstance(made, sd.Produced), made
    return ok(contract.prepare(current, made, root, baseline(root), DESKTOP, baseline_sums=beancount_sums(root)))


def open_digest(current: Mapping[str, bytes], account: str) -> str:
    for path, b in current.items():
        entries = parser.parse_string(b.decode(), path)[0]
        for (cls, _), got in entry_keys.parse_keys(entries, {}).items():
            if cls is data.Open and got is not None and got.names is not None and got.names[0] == account:
                return got.digest
    raise AssertionError(account)


@pytest.mark.parametrize("ledger", sorted(LEDGERS))
def test_an_edit_prepares_with_no_fills(tmp_path: Path, ledger: str) -> None:
    """The test producer's insert of an unrelated transaction: prepared (before S1070, `errors` `fault`)."""
    root, current = write(tmp_path, LEDGERS[ledger])
    text = '2020-02-01 * "Cafe"\n  Expenses:Food  4.00 USD\n  Assets:Bank\n'
    got = prepare(root, current, produced(current, [pr.InsertReq(text, root)]))
    assert got.pads == ()
    assert len(got.files) == 1


def test_a_producer_that_does_not_ask_prepares_even_when_it_inserts_a_pad(tmp_path: Path) -> None:
    """A plan of a producer that does not ask may still insert a `pad` (an undo bringing a deleted one back): on the
    untold ledger its pad's fill would be unknown, and it still prepares, with no fills (the fills are never computed
    for it, not only skipped)."""
    root, current = write(tmp_path, NOT_TOLD)
    text = "2020-01-03 pad Assets:Cash Equity:Opening\n"
    got = prepare(root, current, produced(current, [pr.InsertReq(text, root)]))
    assert got.pads == ()


@pytest.mark.parametrize("ledger", sorted(LEDGERS))
def test_a_transaction_added_prepares_with_no_fills(tmp_path: Path, ledger: str) -> None:
    root, current = write(tmp_path, LEDGERS[ledger])
    got = prepare(root, current, txn_add.produce(se.Snapshot(current), txn_req(date="2020-02-03"), root))
    assert got.pads == ()


@pytest.mark.parametrize("ledger", sorted(LEDGERS))
def test_an_account_edit_prepares_with_no_fills(tmp_path: Path, ledger: str) -> None:
    """`account.edit` on the very account whose pad fills the check."""
    root, current = write(tmp_path, LEDGERS[ledger])
    request: dict[str, Any] = {
        "account": "Assets:Cash",
        "open": open_digest(current, "Assets:Cash"),
        "set_meta": [{"key": "note", "kind": "text", "value": "wallet"}],
    }
    got = prepare(root, current, account_edit.produce(se.Snapshot(current), request, root))
    assert got.pads == ()


def test_a_balance_check_on_another_account_of_the_user_lineno_ledger_lists_no_fill(tmp_path: Path) -> None:
    """A-1's ledger through `balance.add` (the producer that asks) on Assets:Bank: the older pad's fill of the told
    check is not the plan's, so the plan prepares with no fill listed (before S1070, a fault)."""
    root, current = write(tmp_path, USER_LINENO)
    request = {"account": "Assets:Bank", "date": "2020-02-01", "amounts": [{"number": "0.00", "commodity": "USD"}]}
    got = prepare(root, current, balance_add.produce(se.Snapshot(current), {**request, "pad_from": None}, root))
    assert got.pads == ()


def test_a_balance_check_the_older_pad_fills_on_the_user_lineno_ledger_names_the_fill(tmp_path: Path) -> None:
    """The brief's example: A-1's ledger, a EUR check on Assets:Cash with no pad of its own. The 2020-01-01 pad is
    still active for EUR (its only check was USD), so Beancount fills the new check from it: the fill is named, the
    told USD check beside it is not the plan's (before S1070, a fault)."""
    root, current = write(tmp_path, USER_LINENO)
    request = {"account": "Assets:Cash", "date": "2020-02-01", "amounts": [{"number": "5.00", "commodity": "EUR"}]}
    got = prepare(root, current, balance_add.produce(se.Snapshot(current), {**request, "pad_from": None}, root))
    assert [
        (f.pad_date.isoformat(), f.source, f.amount, f.commodity, f.check_date.isoformat(), f.new_pad, f.new_check)
        for f in got.pads
    ] == [("2020-01-01", "Equity:Opening", "5.00", "EUR", "2020-02-01", False, True)]


ASKING = frozenset({balance_add.MUTATOR, balance_edit.EDIT, balance_edit.DELETE})
"""The mutators that read the fills (`app.accounts.checks`, `app.accounts.check_edits`): written from the sidecar's
uses, never read from the producers."""


def _asks(module: ModuleType) -> bool:
    """Whether a producer's module builds its plans with `watch` (a third argument to `Produced`): all of them or
    none (a module whose plans differ fails)."""
    calls = [
        n
        for n in ast.walk(ast.parse(inspect.getsource(module)))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "Produced"
    ]
    asks = {len(c.args) + len(c.keywords) >= 3 for c in calls}
    assert len(asks) == 1, module.__name__
    return asks.pop()


def test_only_the_balance_checks_producers_ask_for_fills() -> None:
    """Every producer in `preview.PRODUCERS`, by its source: exactly the `ASKING` mutators' build their plans with
    `watch`. A new producer that asks, or one that stops, fails here until `ASKING` says so."""
    asking = set[str]()
    for mutator, made in preview.PRODUCERS.items():
        module = inspect.getmodule(made.produce if isinstance(made, preview.Resolving | preview.Typed) else made)
        assert module is not None, mutator
        if _asks(module):
            asking.add(mutator)
    assert asking == ASKING
