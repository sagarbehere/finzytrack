"""The one decoder of the mirror's `postings` rows (S1019, BL-1034; broad review R-20, A-4): one validation, one class
(`BookedTxn`), which the preview's old values (`effect`) and the TransactionId resolver (`targets`) project from.

Before S1019 two decoders read these rows with different rules: `booked_of_rows` (the preview) raised on some shapes
and took others as they came; `found_of_rows` (the resolver) skipped a row it could not name and marked a transaction
"unreadable" for that reference only. Each case below where one of them accepted a value the other refused, or both
accepted a value neither should, now fails the whole read (the stricter rule, failing closed: INV-22); each names the
decoder that accepted it before.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

import pytest

from ledger_engine.fs.this_os import for_this_os
from ledger_engine.kernel import booked as bk
from ledger_engine.kernel import values
from ledger_engine.kernel.place import Place
from ledger_engine.mirror.build import Built, build
from ledger_engine.mirror.core import schema
from ledger_engine.mirror.store import SqliteStore
from tests.mirror.support import STAMP, TODAY, load_root, write_ledger

pytestmark = pytest.mark.inv("INV-22")

H = "h" * 64
D = "d" * 64
META = '{"filename": "/L/main.bean", "lineno": 3, "memo": "x"}'
HEAD = ("i", H, 1, D, META, "2024-01-05", "*", None, "lunch", '["food"]', "[]")
COLUMN = {name: i for i, name in enumerate(bk.COLUMNS)}


def row(*legs: tuple[object, ...], **changed: object) -> list[tuple[object, ...]]:
    """The rows of one transaction: `HEAD` with `changed` columns (by name), one row per leg (account, amount,
    currency, index)."""
    head: list[object] = list(HEAD)
    for name, value in changed.items():
        head[COLUMN[name]] = value
    return [(*head, *leg) for leg in legs or [("Expenses:Food", "10.50", "USD", 0)]]


def one(rows: Sequence[tuple[object, ...]]) -> bk.BookedTxn:
    (txn,) = bk.decode(rows)
    return txn


def test_the_columns_are_the_tables_and_both_former_decoders_read_a_subset() -> None:
    names = {c.name for c in next(t for t in schema.TABLES if t.name == "postings").columns}
    assert set(bk.COLUMNS) <= names
    assert len(set(bk.COLUMNS)) == len(bk.COLUMNS) == 15


def test_a_transaction_decodes_into_one_booked_txn() -> None:
    rows = row(
        ("Expenses:Food", "10.50", "USD", 0), ("Assets:Cash", "-10.50", "USD", 1), ("Assets:Cash", None, None, None)
    )
    assert one(rows) == bk.BookedTxn(
        ordinal=1,
        id="i",
        content_hash=H,
        key_digest=D,
        place=Place("/L/main.bean", 3),
        meta={"filename": "/L/main.bean", "lineno": 3, "memo": "x"},
        date="2024-01-05",
        flag="*",
        payee=None,
        narration="lunch",
        tags=("food",),
        links=(),
        postings=(
            bk.BookedPosting(0, "Expenses:Food", Decimal("10.50"), "USD"),
            bk.BookedPosting(1, "Assets:Cash", Decimal("-10.50"), "USD"),
            bk.BookedPosting(None, "Assets:Cash", None, None),
        ),
    )


def test_the_mirrors_legitimate_nulls_decode() -> None:
    """A padding transaction (no key digest), an entry without metadata (no place), a payee, an amount Beancount left
    out, a posting no written posting stands at: values the mirror writes, not damage."""
    txn = one(row(("Equity:Pad", None, None, None), transaction_key_digest=None, transaction_metadata_json=None))
    assert (txn.key_digest, txn.place, txn.meta) == (None, None, {})
    assert txn.postings == (bk.BookedPosting(None, "Equity:Pad", None, None),)
    assert one(row(transaction_payee="Shop")).payee == "Shop"


def test_a_plugins_null_flag_and_date_time_decode() -> None:
    """S1019 V-2: the mirror writes a plugin's transaction with no flag (`flag=None`) as NULL and a `datetime` date as
    its ISO text: values it writes, so they decode; each consumer decides (the preview lists no entries, the resolver
    refuses the transaction as a plugin's). Must not pass: `Unreadable`."""
    assert one(row(transaction_date="2024-01-05T09:30:00.250000+05:30")).date == "2024-01-05T09:30:00.250000+05:30"
    txn = one(row(transaction_flag=None, transaction_date="2024-01-05T00:00:00"))
    assert (txn.flag, txn.date) == (None, "2024-01-05T00:00:00")
    assert txn.head() == ("2024-01-05T00:00:00", None, None, "lunch")


@pytest.mark.parametrize(
    ("meta", "place"),
    [
        ('{"filename": "/L/main.bean", "lineno": 3}', Place("/L/main.bean", 3)),
        ('{"filename": "/L/main.bean", "lineno": "3"}', None),  # a user's `lineno: 3` (a Decimal, written as text)
        ('{"filename": "/L/main.bean", "lineno": true}', None),  # a user's `lineno: TRUE`
        ('{"filename": "/L/main.bean", "lineno": 3.0}', None),  # a plugin's float
        ('{"filename": 7, "lineno": 3}', None),
        ('{"lineno": 3}', None),
        ("{}", None),
    ],
)
def test_the_place_is_beancounts_own_or_none(meta: str, place: Place | None) -> None:
    """Formerly `booked_of_rows` took any `filename` and `lineno` values (a `true` or a `3.0` matched line 1 or 3);
    `found_of_rows` held them to a text file and an integer line. The stricter rule: Beancount's own place or none
    (the preview then shows the entry as written, the resolver refuses it: no written entry there)."""
    assert one(row(transaction_metadata_json=meta)).place == place


# Each case: the columns changed, and the former decoder(s) that accepted it (the rest refused it).
DAMAGED: list[tuple[str, dict[str, object], str]] = [
    ("an ordinal that is not an integer", {"transaction_ordinal": "1"}, "booked"),
    ("an ordinal that is a boolean", {"transaction_ordinal": True}, "booked"),
    ("an id that is not text", {"transaction_id": 7}, "booked"),
    ("a content hash that is not text", {"transaction_content_hash": None}, "neither: found skipped the row"),
    ("a key digest that is neither text nor NULL", {"transaction_key_digest": 7}, "found (as no digest)"),
    ("metadata that is not text", {"transaction_metadata_json": 7}, "booked (as none)"),
    ("metadata that is not JSON", {"transaction_metadata_json": "{"}, "found (as unreadable, one reference)"),
    ("metadata that is a JSON list", {"transaction_metadata_json": "[1]"}, "booked (as none)"),
    ("a date that is not text", {"transaction_date": 20240105}, "found (as unreadable, one reference)"),
    ("a date that is not a date", {"transaction_date": "2024-13-05"}, "found"),
    ("a date in another ISO spelling", {"transaction_date": "20240105"}, "booked and found"),
    ("a date-time in another ISO spelling", {"transaction_date": "2024-01-05 00:00"}, "found"),
    ("a flag that is a number", {"transaction_flag": 7}, "neither (found: unreadable, one reference)"),
    ("a payee that is not text", {"transaction_payee": 7}, "found (as unreadable, one reference)"),
    ("a narration that is NULL", {"transaction_narration": None}, "found (as unreadable, one reference)"),
    ("tags that are not JSON", {"transaction_tags": "["}, "found (as unreadable, one reference)"),
    ("tags that are not a list", {"transaction_tags": '{"a": 1}'}, "found (as unreadable, one reference)"),
    ("tags that hold a number", {"transaction_tags": '["a", 1]'}, "found (as unreadable, one reference)"),
    ("links that are NULL", {"transaction_links": None}, "found (as unreadable, one reference)"),
]


@pytest.mark.parametrize(("case", "changed", "accepted_by"), DAMAGED, ids=[c for c, _, _ in DAMAGED])
def test_a_transaction_column_of_another_shape_fails_the_whole_read(
    case: str, changed: dict[str, object], accepted_by: str
) -> None:
    """The whole read fails (`Unreadable`, a `ValueError`: the store answers None), never one transaction of it, and
    never a row skipped: a damaged row at a referenced entry's place must not pass unseen."""
    assert case
    assert accepted_by
    good = row(transaction_id="g", transaction_content_hash="g" * 64, transaction_ordinal=2)
    with pytest.raises(bk.Unreadable):
        bk.decode([*good, *row(**changed)])


LEGS: list[tuple[str, tuple[object, ...], str]] = [
    ("an account that is not text", (5, "1", "USD", 0), "neither (booked raised, found: unreadable)"),
    ("an amount that is not a number", ("Assets:A", "x", "USD", 0), "booked"),
    ("an amount that is not finite", ("Assets:A", "NaN", "USD", 0), "booked"),
    ("an amount that is infinite", ("Assets:A", "-Infinity", "USD", 0), "booked"),
    ("an amount that is not text", ("Assets:A", 1, "USD", 0), "neither"),
    ("a currency that is not text", ("Assets:A", "1", 1, 0), "neither"),
    ("an index that is not an integer", ("Assets:A", "1", "USD", "0"), "booked (it did not read the index)"),
    ("an index that is a boolean", ("Assets:A", "1", "USD", False), "booked"),
    ("a row with a column missing", ("Assets:A", "1", "USD"), "booked (it did not read the index)"),
]


@pytest.mark.parametrize(("case", "leg", "accepted_by"), LEGS, ids=[c for c, _, _ in LEGS])
def test_a_posting_column_of_another_shape_fails_the_whole_read(
    case: str, leg: tuple[object, ...], accepted_by: str
) -> None:
    assert case
    assert accepted_by
    with pytest.raises(bk.Unreadable):
        bk.decode(row(("Assets:B", "-1", "USD", 1), leg))


@pytest.mark.parametrize(
    "column",
    [c for c in bk.COLUMNS[:11] if c != "transaction_ordinal"],
)
def test_the_rows_of_one_transaction_that_disagree_fail_the_read(column: str) -> None:
    """Formerly `found_of_rows` took the first row's transaction columns and dropped the rest unseen; `booked_of_rows`
    did not read the id. Every row of one ordinal must agree on every transaction column."""
    other: object = {"transaction_key_digest": None, "transaction_metadata_json": None, "transaction_payee": "P"}.get(
        column, {"transaction_date": "2024-01-06", "transaction_tags": "[]"}.get(column, "zz")
    )
    first = row()
    second = row(("Assets:Cash", "-10.50", "USD", 1), **{column: other})
    with pytest.raises(bk.Unreadable, match="disagree"):
        bk.decode([*first, *second])


@pytest.mark.parametrize(
    "number",
    ["10.50", "-10.50", "0", "-0", "0.00", "100", "0.00000001", "123456789012345678901234567890.123456789", "1000"],
)
def test_an_amount_keeps_its_text_through_the_decode_and_the_mirrors_notation(number: str) -> None:
    """The preview showed the row's text; it now shows `values.number` of the decoded number, which must be that text
    for every number the mirror writes (`values.number`, positional, the scale kept)."""
    (leg,) = one(row(("Assets:A", number, "USD", 0))).postings
    assert leg.amount is not None
    assert values.number(leg.amount) == number


def test_transactions_come_in_the_rows_order_and_group_by_ordinal() -> None:
    rows = [
        *row(("Assets:A", "1", "USD", 0), transaction_ordinal=5, transaction_id="b"),
        *row(("Assets:A", "2", "USD", 0), transaction_ordinal=2, transaction_id="a"),
        *row(("Assets:B", "-1", "USD", 1), transaction_ordinal=5, transaction_id="b"),
    ]
    got = bk.decode(rows)
    assert [(t.ordinal, len(t.postings)) for t in got] == [(5, 2), (2, 1)]
    assert bk.by_digest(got) == {D: got}


def test_referenced_gives_each_references_transactions_and_those_at_their_places() -> None:
    """`found_of_rows`' selection over decoded transactions: a reference's own, then every other at the place it
    names with the same key digest (V2-1), in the load's order; none at another place, none with no digest."""
    at3 = '{"filename": "/f", "lineno": 3}'
    rows = [
        *row(
            transaction_ordinal=1, transaction_id="j", transaction_content_hash="k" * 64, transaction_metadata_json=at3
        ),
        *row(transaction_ordinal=2, transaction_metadata_json=at3),
        *row(transaction_ordinal=3, transaction_id="t", transaction_metadata_json='{"filename": "/f", "lineno": 9}'),
        *row(transaction_ordinal=4, transaction_id="u", transaction_key_digest=None, transaction_metadata_json=at3),
        *row(transaction_ordinal=5, transaction_id="v", transaction_key_digest="e" * 64, transaction_metadata_json=at3),
        *row(transaction_ordinal=6, transaction_id="w", transaction_metadata_json='{"filename": "/g", "lineno": 3}'),
        *row(transaction_ordinal=7, transaction_id="n", transaction_metadata_json='{"filename": "/f", "lineno": "3"}'),
        *row(transaction_ordinal=8, transaction_id="o", transaction_metadata_json=None),
    ]
    txns = bk.decode(rows)
    ref = bk.Ref("i", H)
    assert [t.ordinal for t in bk.referenced(txns, [ref])[ref]] == [1, 2]
    assert [t.ordinal for t in bk.referenced(txns, [bk.Ref("t", H)])[bk.Ref("t", H)]] == [3]
    assert bk.referenced(txns, [bk.Ref("zz", H)]) == {}
    # no place (a user's `lineno:`, no metadata): never a key, so two such with one digest are not each other's
    assert [t.ordinal for t in bk.referenced(txns, [bk.Ref("n", H)])[bk.Ref("n", H)]] == [7]


def _generation(tmp_path: Path) -> tuple[Path, str]:
    root = write_ledger(
        tmp_path / "ledger",
        "2024-01-01 open Assets:Cash\n2024-01-01 open Expenses:Food\n\n"
        '2024-01-05 * "Shop" "lunch"\n  Expenses:Food  10.50 USD\n  Assets:Cash\n',
    )
    db = tmp_path / "gen-1.db"
    assert isinstance(build(load_root(root), str(db), TODAY, STAMP), Built)
    table = next(t for t in schema.TABLES if t.name == "postings")
    return db, table.base


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("amount", "x"),
        ("transaction_date", "not a date"),
        ("transaction_metadata_json", "[1]"),
        ("source_posting_index", "zero"),
    ],
)
def test_the_store_answers_none_for_a_generation_with_a_damaged_row(tmp_path: Path, column: str, value: object) -> None:
    """Through the store as the preview reads it: both reads of a generation holding a row the decoder refuses give
    None (the preview lists no entries; `txn.batch` refuses `targets_unread`), never a partial answer."""
    db, base = _generation(tmp_path)
    with for_this_os().open_dir(str(tmp_path)) as d:
        good = SqliteStore().booked(d, db.name, [D])
        assert good == {}
    con = sqlite3.connect(db)
    try:
        digest, tid, chash = con.execute(
            f"SELECT transaction_key_digest, transaction_id, transaction_content_hash FROM {base} LIMIT 1"  # noqa: S608
        ).fetchone()
        with for_this_os().open_dir(str(tmp_path)) as d:
            fine = SqliteStore().referenced(d, db.name, [bk.Ref(tid, chash)])
            assert fine is not None
            assert len(fine[bk.Ref(tid, chash)]) == 1
            assert SqliteStore().booked(d, db.name, [digest]) is not None
        con.execute(f"UPDATE {base} SET {column} = ? WHERE posting_id = 1", (value,))  # noqa: S608
        con.commit()
    finally:
        con.close()
    with for_this_os().open_dir(str(tmp_path)) as d:
        assert SqliteStore().booked(d, db.name, [digest]) is None
        assert SqliteStore().referenced(d, db.name, [bk.Ref(tid, chash)]) is None
