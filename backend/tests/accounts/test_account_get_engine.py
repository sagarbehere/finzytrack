"""`accounts.get` and `accounts.list`'s additions on a mirror the real engine builds (S0325; A-accounts AC1c).

The synthetic suites (`test_account_get.py`, `test_accounts_list.py`) write rows as the build writes them; this file
checks those assumptions against the build itself, on one small synthetic ledger (INV-23): a written check's and
note's digest is present and a folder document's absent (S0322), Beancount's padding for a check is found at the
check's place with its amount (the pad plugin puts the check's location on the padding posting), a failing check
carries Beancount's own difference (ledger minus check), a check's tolerance is Beancount's from the built profile and
its own `~` (S0328), metadata reads as written (a date, a Decimal, a quoted
text), and the bank ids and the last line are the build's.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from app import main
from tests.ops.operations_real_engine_support import LINEAGE
from tests.transactions.totals_oracle_support import call, running

pytestmark = [
    pytest.mark.needs_process_control,  # the real engine, through an EngineClient the container holds
    pytest.mark.op("accounts.get"),
    pytest.mark.cap("CAP-ACCT-DRAWER"),
    pytest.mark.inv("INV-02"),
]

LEDGER = """option "operating_currency" "EUR"
option "documents" "documents"

2020-01-01 open Assets:Bank:Checking EUR
  account-type: "savings"
  maturity_date: 2027-03-31
  interest-rate: 4.5
  ofx-bank-id: "AB12 CD34"
2020-01-01 open Equity:Adjustments
2020-01-01 open Expenses:Food
2020-01-01 open Assets:Bank:Old
2024-03-01 close Assets:Bank:Old
  reason: "card cancelled"

2020-02-01 * "Shop" "groceries"
  Assets:Bank:Checking  -20.00 EUR
  Expenses:Food

2026-09-30 pad Assets:Bank:Checking Equity:Adjustments
2026-10-01 balance Assets:Bank:Checking 50.00 EUR
2026-11-01 balance Assets:Bank:Checking 100.00 ~ 0.5 EUR
2026-11-02 note Assets:Bank:Checking "card replaced"
2026-11-03 document Assets:Bank:Checking "statement.pdf"
"""


@pytest.fixture(scope="module")
def user(tmp_path_factory: pytest.TempPathFactory) -> Iterator[main.UserContainer]:
    root = tmp_path_factory.mktemp("get")
    books = root / "Books"
    (books / "documents" / "Assets" / "Bank" / "Checking").mkdir(parents=True)
    (books / "documents" / "Assets" / "Bank" / "Checking" / "2026-10-31.oct.pdf").write_bytes(b"%PDF-1.4\n")
    (books / "statement.pdf").write_bytes(b"%PDF-1.4\n")
    (books / "main.beancount").write_text(LEDGER, encoding="utf-8")
    (books / ".finzytrack").mkdir()
    (books / ".finzytrack" / "workspace.json").write_text(
        f'{{"format": 1, "min_reader": 1, "lineage_id": "{LINEAGE}", "ledger": {{"root": "main.beancount"}}}}'
    )
    with running(books, root) as container:
        yield container


def is_digest(value: object) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def test_the_built_mirror_answers_the_panels_facts(user: main.UserContainer) -> None:
    data = call(user, "accounts.get", {"account": "Assets:Bank:Checking"}).data
    assert data.open is not None
    assert (data.open.date, data.open.currencies, data.open.booking) == ("2020-01-01", ["EUR"], None)
    assert is_digest(data.open.key_digest)
    assert [(m.key, m.value) for m in data.open.meta] == [
        ("account-type", "savings"),
        ("maturity_date", "2027-03-31"),  # a date
        ("interest-rate", "4.5"),  # a Decimal
        ("ofx-bank-id", "AB12 CD34"),
    ]
    assert (data.counts.lines, data.counts.transactions) == (2, 2)  # the groceries and Beancount's padding
    assert (data.counts.first, data.counts.last) == ("2020-02-01", "2026-09-30")
    checks = data.checks.items
    assert [(c.day_end, c.amount, c.passes, c.off_by, c.tolerance) for c in checks] == [
        ("2026-10-31", "100.00", False, "-50.00", "0.5"),  # the ledger has 50.00, the check says 100.00; its own ~
        ("2026-09-30", "50.00", True, None, "0.010"),  # the built profile's multiplier 0.5 (S0328, BL-0570)
    ]
    assert all(c.target is not None and is_digest(c.target.key_digest) for c in checks)
    padded = checks[1].pad
    assert padded is not None
    assert (padded.date, padded.source, padded.units) == ("2026-09-30", "Equity:Adjustments", "70.00")
    assert checks[0].pad is None
    (note,) = data.notes.items
    assert (note.date, note.comment) == ("2026-11-02", "card replaced")
    assert note.target is not None
    assert is_digest(note.target.key_digest)
    docs = [(d.date, d.source, d.target is None, Path(d.path).name) for d in data.documents.items]
    assert docs == [
        ("2026-11-03", "ledger", False, "statement.pdf"),
        ("2026-10-31", "folder", True, "2026-10-31.oct.pdf"),
    ]
    assert data.last_pad is not None
    assert (data.last_pad.date, data.last_pad.source) == ("2026-09-30", "Equity:Adjustments")
    assert [(r.key, r.spelling_found, r.applies) for r in data.recognised] == [
        ("account-type", "account-type", True),
        ("maturity-date", "maturity_date", False),
        ("interest-rate", "interest-rate", True),
    ]


def test_the_close_and_its_reason(user: main.UserContainer) -> None:
    data = call(user, "accounts.get", {"account": "Assets:Bank:Old"}).data
    assert data.close is not None
    assert (data.close.date, data.close.reason) == ("2024-03-01", "card cancelled")
    assert is_digest(data.close.key_digest)


def test_the_list_answers_bank_ids_and_the_last_line(user: main.UserContainer) -> None:
    data = call(user, "accounts.list", {"text": "CD34"}).data
    (row,) = data.items
    assert row.name == "Assets:Bank:Checking"
    assert [(b.key, b.value) for b in row.bank_ids] == [("ofx-bank-id", "AB12"), ("ofx-bank-id", "CD34")]
    assert (row.currencies, row.last_line) == (["EUR"], "2026-09-30")
