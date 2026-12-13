"""The postings table's transaction columns added by S0234 (BL-0388, BL-0389; shared-layer §5; surface.toml), one
behaviour per test with its near miss (EP-29): the transaction's ordinal, the parse's key digest, and the unbalanced
mark. Ledgers are synthetic (INV-23), built in temp folders (INV-24).

- `transaction_ordinal`: the transaction's position in the load (Beancount's entry order), the same on each posting.
- `transaction_key_digest`: `entry_keys.digest` of the key of the entry **as parsed** (before booking), found by the
  entry's place (`filename`, `lineno`); none for a transaction no parsed transaction stands at, or when two do.
- `transaction_unbalanced_json`: set exactly when Beancount reported "Transaction does not balance" for the
  transaction; the commodities whose residual is beyond their tolerance, from Beancount's own check.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from beancount.ops.validation import ValidationError

from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger import load_failure, overlay, rebuild
from ledger_engine.ledger.core import entry_keys
from ledger_engine.ledger.policy import DESKTOP
from ledger_engine.mirror.core import rows as row_builders
from ledger_engine.mirror.core import schema
from tests.ledger import parity
from tests.mirror import checksums

from .support import STAMP, TODAY, build_text, load_root, rows, write_ledger

pytestmark = [pytest.mark.inv("INV-02"), pytest.mark.inv("INV-06")]

OPEN = """option "operating_currency" "USD"
2020-01-01 open Assets:Bank
2020-01-01 open Assets:Card
2020-01-01 open Expenses:Food
2020-01-01 open Expenses:Fees
2020-01-01 open Equity:Opening
"""
LUNCH = '2021-05-10 * "Cafe" "lunch"\n  Expenses:Food  10.50 USD\n  Assets:Bank\n'


def by_txn(con: Any, column: str) -> list[tuple[Any, ...]]:
    return rows(con, f"SELECT DISTINCT transaction_ordinal, {column} FROM m_postings ORDER BY 1")  # noqa: S608 (test)


# ---- the ordinal -----------------------------------------------------------------------------------------------------


def test_the_ordinal_is_the_load_order_and_the_same_on_each_posting(tmp_path: Path) -> None:
    con = build_text(
        tmp_path,
        OPEN
        + '2021-03-01 * "c"\n  Expenses:Food  3 USD\n  Assets:Bank\n'
        + '2021-01-01 * "a"\n  Expenses:Food  1 USD\n  Expenses:Fees  1 USD\n  Assets:Bank\n'
        + '2021-02-01 * "b"\n  Expenses:Food  2 USD\n  Assets:Bank\n',
    )
    got = rows(con, "SELECT posting_id, transaction_ordinal, transaction_narration FROM r_postings ORDER BY posting_id")
    assert got == [(1, 1, "a"), (2, 1, "a"), (3, 1, "a"), (4, 2, "b"), (5, 2, "b"), (6, 3, "c"), (7, 3, "c")]


def test_two_transactions_alike_in_id_hash_and_metadata_get_two_ordinals(tmp_path: Path) -> None:
    """The case S0231's identity merged: a plugin makes two transactions at one place with one `id`, one date, payee
    and narration and the same source leg, differing in another leg."""
    con = build_text(
        tmp_path,
        'option "insert_pythonpath" "TRUE"\nplugin "s0234_twins"\n'
        + OPEN
        + '2021-05-10 * "Cafe" "lunch"\n  id: "same"\n  Expenses:Food  10.00 USD\n  Assets:Bank  -10.00 USD\n',
        files={"s0234_twins.py": TWINS_PLUGIN},
    )
    got = rows(
        con,
        "SELECT DISTINCT transaction_ordinal, transaction_id, transaction_content_hash, transaction_metadata_json,"
        " transaction_key_digest FROM m_postings ORDER BY 1",
    )
    assert [g[0] for g in got] == [1, 2]
    assert got[0][1:] == got[1][1:]  # alike in id, content hash, metadata and the source entry's key
    accounts = rows(con, "SELECT transaction_ordinal, account FROM r_postings ORDER BY posting_id")
    assert accounts == [(1, "Expenses:Food"), (1, "Assets:Bank"), (2, "Expenses:Fees"), (2, "Assets:Bank")]


TWINS_PLUGIN = '''"""Test plugin (S0234): a copy of each transaction with its first leg moved to Expenses:Fees."""
from beancount.core.data import Transaction

__plugins__ = ["twins"]


def twins(entries, options_map):
    out = []
    for e in entries:
        out.append(e)
        if isinstance(e, Transaction):
            first = e.postings[0]._replace(account="Expenses:Fees")
            out.append(e._replace(postings=[first, *e.postings[1:]]))
    return out, []
'''


# ---- the key digest ----------------------------------------------------------------------------------------------


def key_of(text: str) -> str:
    key = entry_keys.key_of_text(text, "/any/main.beancount")
    assert key is not None
    return entry_keys.digest(key)


def test_the_key_digest_is_the_parsed_entrys_not_the_booked_one(tmp_path: Path) -> None:
    """The lunch's second leg is left blank: booking fills -10.50 USD, the parse holds no number. The digest is the
    parse's (what protocol v3's `entries` carry), so it equals the key of the text as written."""
    con = build_text(tmp_path, OPEN + LUNCH)
    assert by_txn(con, "transaction_key_digest") == [(1, key_of(LUNCH))]
    filled = LUNCH.replace("  Assets:Bank\n", "  Assets:Bank  -10.50 USD\n")
    assert key_of(filled) != key_of(LUNCH)  # the near miss: the booked entry's key differs


def test_the_key_digest_keeps_when_the_entry_moves_and_changes_with_its_text(tmp_path: Path) -> None:
    first = build_text(tmp_path / "a", OPEN + LUNCH)
    moved = build_text(tmp_path / "b", OPEN + "\n\n; a comment\n" + LUNCH)
    edited = build_text(tmp_path / "c", OPEN + LUNCH.replace("10.50", "10.5"))
    digest = by_txn(first, "transaction_key_digest")
    assert by_txn(moved, "transaction_key_digest") == digest
    assert by_txn(edited, "transaction_key_digest") != digest


def test_a_padding_transaction_has_no_key_digest(tmp_path: Path) -> None:
    """Beancount's pad step makes the padding transaction at the `pad`'s place; no parsed transaction stands there."""
    con = build_text(
        tmp_path,
        OPEN + "2021-01-01 pad Assets:Bank Equity:Opening\n" + "2021-01-02 balance Assets:Bank  100.00 USD\n" + LUNCH,
    )
    got = rows(con, "SELECT DISTINCT transaction_flag, transaction_key_digest FROM m_postings ORDER BY 1")
    assert got == [("*", key_of(LUNCH)), ("P", None)]


def test_two_parsed_transactions_at_one_place_have_no_key_digest(tmp_path: Path) -> None:
    """A user's own `lineno:` metadata replaces the place the parser records (entry_keys' stated limit): two entries
    claiming one line cannot be told apart by place, so neither gets a digest; a third elsewhere keeps its own."""
    twin = '2021-05-11 * "x"\n  lineno: 3\n  Expenses:Food  1 USD\n  Assets:Bank\n'
    con = build_text(tmp_path, OPEN + twin + twin.replace('"x"', '"y"') + LUNCH)
    got = rows(con, "SELECT DISTINCT transaction_narration, transaction_key_digest FROM m_postings ORDER BY 1")
    assert got == [("lunch", key_of(LUNCH)), ("x", None), ("y", None)]


def test_a_transaction_a_plugin_derives_keeps_the_written_entrys_digest(tmp_path: Path) -> None:
    con = build_text(
        tmp_path,
        'option "insert_pythonpath" "TRUE"\nplugin "s0234_twins"\n' + OPEN + LUNCH,
        files={"s0234_twins.py": TWINS_PLUGIN},
    )
    assert by_txn(con, "transaction_key_digest") == [(1, key_of(LUNCH)), (2, key_of(LUNCH))]


def test_the_open_and_the_rebuild_find_the_same_parse_keys(tmp_path: Path) -> None:
    """The open's overlay load and the rebuild's real load (Beancount's own loader) each compute the keys from their
    parse; on one ledger with an include they agree, place by place."""
    root = write_ledger(
        tmp_path / "ledger",
        OPEN + 'include "more.beancount"\n' + LUNCH,
        {"more.beancount": '2021-06-01 * "Shop" "more"\n  Expenses:Food  2 USD\n  Assets:Bank\n'},
    )
    opened = load_root(root)
    found: dict[Any, Any] = {}
    port.real_load(str(root), [], on_parse=lambda entries, forms: found.update(entry_keys.parse_keys(entries, forms)))
    assert [kind for kind, _ in opened.keys].count(port.Transaction) == 2  # S0322: other kinds are keyed too
    assert found == opened.keys


# ---- the unbalanced mark ------------------------------------------------------------------------------------------


def marks(con: Any) -> list[tuple[Any, ...]]:
    got = rows(con, "SELECT DISTINCT transaction_narration, transaction_unbalanced_json FROM r_postings ORDER BY 1")
    return [(n, None if j is None else json.loads(j)) for n, j in got]


def test_an_unbalanced_transaction_is_marked_with_beancounts_residual_and_tolerance(tmp_path: Path) -> None:
    con = build_text(
        tmp_path,
        OPEN
        + '2021-05-10 * "off"\n  Expenses:Food  10.10 INR\n  Assets:Bank  -10.00 INR\n'
        + '2021-05-11 * "under"\n  Expenses:Food  9.90 INR\n  Assets:Bank  -10.00 INR\n'
        + '2021-05-12 * "within"\n  Expenses:Food  10.004 INR\n  Assets:Bank  -10.00 INR\n'
        + LUNCH,
    )
    assert marks(con) == [
        ("lunch", None),
        ("off", [{"commodity": "INR", "residual": "0.10", "tolerance": "0.005"}]),
        ("under", [{"commodity": "INR", "residual": "-0.10", "tolerance": "0.005"}]),
        ("within", None),  # 0.004 is within the 0.005 Beancount infers from two decimals
    ]


def test_only_the_commodities_beyond_their_tolerance_are_listed(tmp_path: Path) -> None:
    con = build_text(
        tmp_path,
        OPEN
        + '2021-05-10 * "two"\n  Expenses:Food  10.10 INR\n  Assets:Bank  -10.00 INR\n'
        + "  Expenses:Fees  1.0004 USD\n  Assets:Card  -1.000 USD\n",
    )
    assert marks(con) == [("two", [{"commodity": "INR", "residual": "0.10", "tolerance": "0.005"}])]


def table_rows(loaded: overlay.Loaded, errors: list[port.BeancountError]) -> list[Any]:
    made = row_builders.table_rows(loaded.entries, errors, loaded.options, TODAY, STAMP, loaded.keys)
    return made["postings"]


def _column(name: str) -> int:
    return [c.name for c in schema.BY_NAME["postings"].columns].index(name)


def test_the_mark_is_beancounts_verdict_never_our_own(tmp_path: Path) -> None:
    """No balance error for the transaction, no mark, even when the postings are off (Beancount is the authority);
    an error that names a transaction no commodity of which is beyond its tolerance marks it with an empty list."""
    loaded = load_root(
        write_ledger(
            tmp_path / "l", OPEN + '2021-05-10 * "off"\n  Expenses:Food  10.10 INR\n  Assets:Bank  -10.00 INR\n' + LUNCH
        )
    )
    at = _column("transaction_unbalanced_json")
    off, lunch = [e for e in loaded.entries if isinstance(e, port.Transaction)]
    balance = [e for e in loaded.errors if str(e.message).startswith("Transaction does not balance")]
    assert [e.entry for e in balance] == [off]
    no_error = table_rows(loaded, [e for e in loaded.errors if e not in balance])
    assert {r[at] for r in no_error} == {None}
    lunch_error = ValidationError(lunch.meta, "Transaction does not balance: (0.00 USD)", lunch)
    marked = table_rows(loaded, [lunch_error])
    assert sorted({(r[_column("transaction_narration")], r[at]) for r in marked}) == [("lunch", "[]"), ("off", None)]
    other_error = ValidationError(lunch.meta, "Some other error", lunch)
    assert {r[at] for r in table_rows(loaded, [other_error])} == {None}


def test_a_commodity_without_an_inferred_tolerance_is_held_to_the_default(tmp_path: Path) -> None:
    """Integer amounts infer no tolerance for USD here, so Beancount holds it to `inferred_tolerance_default`'s `*`
    (0.01): 10 EUR at 1.105 USD weighs 11.050 USD against 11 USD, off by 0.050 where 0.01 is allowed."""
    con = build_text(
        tmp_path,
        'option "inferred_tolerance_default" "*:0.01"\n'
        + OPEN
        + '2021-05-10 * "fx"\n  Expenses:Food  10 EUR @ 1.105 USD\n  Assets:Bank  -11 USD\n',
    )
    assert marks(con) == [("fx", [{"commodity": "USD", "residual": "0.050", "tolerance": "0.01"}])]


def test_the_rebuilds_load_fills_the_same_parse_keys_as_the_open(tmp_path: Path) -> None:
    """S0234 round 1 (verifier F1): the rebuild after every save loads through `rebuild._real_load` (`Ports.load`'s
    default); the keys it fills feed the published mirror and must equal the open's."""
    root = write_ledger(tmp_path / "l", OPEN + LUNCH, {})
    keys: dict[Any, Any] = {}
    rebuild._real_load(str(root), [], keys)  # pyright: ignore[reportPrivateUsage]
    opened = load_root(root)
    assert [kind for kind, _ in opened.keys].count(port.Transaction) == 1  # S0322: other kinds are keyed too
    assert keys == opened.keys


def test_the_open_and_the_rebuild_find_the_same_parse_keys_on_every_corpus_root(tmp_path: Path) -> None:
    """The brief's corpus check: on every corpus root of the mirror checksums (`checksums.roots`) both loads parse
    alike, place by place. A root either load refuses, or Beancount's own load raises on, has no keys to compare."""
    compared = 0
    refused: list[str] = []
    for r in checksums.roots(tmp_path):
        checksums.forget_copied_modules()
        with parity.fresh_plugins(r.folder):
            opened = overlay.load(str(r.root), {}, DESKTOP)
            if not isinstance(opened, overlay.Loaded):
                continue
            keys: dict[Any, Any] = {}
            try:
                rebuild._real_load(str(r.root), [], keys)  # pyright: ignore[reportPrivateUsage]
            except Exception as e:  # Beancount's own load raising on the root: the rebuild refuses it
                if not (isinstance(e, port.EncryptedFileMet) or load_failure.beancounts(e)):
                    raise
                refused.append(r.case)
                continue
        assert keys == opened.keys, r.case
        compared += 1
    assert compared >= 40, (compared, refused)


def test_a_second_commodity_exactly_at_its_tolerance_is_not_listed(tmp_path: Path) -> None:
    """S0234 round 1 (verifier F2, red team F5): Beancount's `Inventory.is_small` lists a commodity only when its
    residual is beyond the tolerance. USD here: tolerance max(0.0005 from 5.005, 0.005 from -5.00) = 0.005, residual
    5.005 - 5.00 = 0.005: equal, so within."""
    con = build_text(
        tmp_path,
        OPEN
        + '2021-05-10 * "eq"\n  Expenses:Food  10.10 EUR\n  Assets:Bank  -10.00 EUR\n'
        + "  Expenses:Fees  5.005 USD\n  Assets:Card  -5.00 USD\n",
    )
    assert marks(con) == [("eq", [{"commodity": "EUR", "residual": "0.10", "tolerance": "0.005"}])]
