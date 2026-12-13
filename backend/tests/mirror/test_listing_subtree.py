"""Which names are an account or below it, by the mirror's one subtree test (`app.mirror.listing.in_subtree`; S0250,
BL-0414; EP-23: the backend has one implementation of "below an account", the SQL `transactions.list` filters with).

Spec: `in_subtree(root, names)` answers exactly those of `names` that the transaction filter's `account_match:
subtree` would select as a posting's account: the root itself and every name that starts with the root and then
`:`; never a name that only shares the root's first characters (`Expenses:FoodX`), never a parent of the root, `%`
and `_` taken literally, compared byte for byte (no case folding); and it depends on no account the ledger holds, so a
name the ledger no longer has (a renamed account in an old change record) is still told.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.mirror.files import MirrorUnavailable
from app.mirror.listing import TxnFilter
from app.mirror.reader import Reader
from tests.transactions.support import P, T, write_mirror

NAMES = (
    "Expenses",
    "Expenses:Food",
    "Expenses:Food:Dining",
    "Expenses:Food:Dining:Late",
    "Expenses:FoodX",
    "Expenses:Foo",
    "expenses:food:dining",
    "Expenses:Food_%",
    "Expenses:Food_%:Café",
    "Expenses:Fooda:Dining",
    "Expenses:Food:Dîner:\U0001f37d",
    "Assets:Expenses:Food",
    "Expenses:Food:",
)

ROOTS = ("Expenses:Food", "Expenses", "Expenses:Food_%", "Expenses:Food:Dining", "Assets", "Income", "Expenses:Fo")


def mirror_of(tmp: Path) -> Path:
    path = tmp / "m.db"
    write_mirror(path, [T("2026-12-01", None, f"t{i}", (P(n, "1.00"),)) for i, n in enumerate(NAMES)])
    return path


def filtered(reader: Reader, root: str) -> frozenset[str]:
    """The accounts `transactions.list`'s subtree filter selects among one posting per name."""
    got = reader.list_transactions(TxnFilter(account=root, account_subtree=True), "date", False, None, 1000)
    assert not isinstance(got, MirrorUnavailable), got
    page, _count, _balances = got
    return frozenset(p.account.text for row in page.rows for p in row.postings)


@pytest.mark.parametrize("root", ROOTS)
def test_the_names_are_those_the_transaction_filters_subtree_selects(tmp_path: Path, root: str) -> None:
    reader = Reader(str(mirror_of(tmp_path)))
    assert reader.in_subtree(root, NAMES) == filtered(reader, root)


def test_the_subtree_is_the_root_and_its_children_only(tmp_path: Path) -> None:
    reader = Reader(str(mirror_of(tmp_path)))
    assert reader.in_subtree("Expenses:Food", NAMES) == {
        "Expenses:Food",
        "Expenses:Food:Dining",
        "Expenses:Food:Dining:Late",
        "Expenses:Food:Dîner:\U0001f37d",
        "Expenses:Food:",
    }
    assert reader.in_subtree("Expenses:Food_%", NAMES) == {"Expenses:Food_%", "Expenses:Food_%:Café"}
    # byte for byte: the lower-case look-alike is another account (S0250's mutant `subtree-case-folded`)
    assert reader.in_subtree("Expenses:Food:Dining", NAMES) == {"Expenses:Food:Dining", "Expenses:Food:Dining:Late"}
    assert reader.in_subtree("expenses:food", NAMES) == {"expenses:food:dining"}


def test_a_name_the_ledger_does_not_hold_is_still_told(tmp_path: Path) -> None:
    """A change record keeps the name its change wrote; after a rename (ADR-0049) the ledger no longer has it."""
    reader = Reader(str(mirror_of(tmp_path)))
    gone = ("Expenses:Food:Groceries-old", "Expenses:Travel")
    assert reader.in_subtree("Expenses:Food", gone) == {"Expenses:Food:Groceries-old"}


def test_no_names_are_none(tmp_path: Path) -> None:
    assert Reader(str(mirror_of(tmp_path))).in_subtree("Expenses", ()) == frozenset()


def test_a_file_that_is_not_a_mirror_is_unavailable_never_no_names(tmp_path: Path) -> None:
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"not a database")
    got = Reader(str(bad)).in_subtree("Expenses", NAMES)
    assert isinstance(got, MirrorUnavailable)
