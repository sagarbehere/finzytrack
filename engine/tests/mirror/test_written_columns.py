"""The postings table's as-written columns (S0318, A-transactions TS1, R2-T2; surface.toml; README "As-written
columns"), one behaviour per test with its near miss (EP-29). The mirror's other posting columns are Beancount's booked
posting: a total price `@@` divided by the units, a per-unit cost, a left-out number filled in, the postings in booked
order. These columns keep the posting as the user wrote it, from Beancount's own parse (its parser's builder):

- `source_posting_index`: the posting's place (from 0) among its transaction's written postings; one written posting
  that booking splits gives several rows with one index; NULL where no written posting stands (a padding transaction,
  a posting a plugin adds, two parsed transactions at one place).
- `price_written` (`@`, `@@`) and `price_written_number` (the number as written: the total for `@@`).
- `cost_written` (`{}`, `{{}}`) and `cost_written_numbers` (JSON: per, total, currency, date, label as written).
- `amount_auto`: 1 when the number was left out, 0 when written.

Ledgers are synthetic (INV-23), built in temp folders (INV-24).
"""

from __future__ import annotations

import inspect
import json
from pathlib import Path
from typing import Any

import pytest

from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger import rebuild
from ledger_engine.mirror.core import rows as row_builders
from ledger_engine.mirror.core import schema

from .support import build_text, load_root, rows, write_ledger

pytestmark = [pytest.mark.inv("INV-02"), pytest.mark.inv("INV-06"), pytest.mark.cap("CAP-TXN-GRID")]

OPEN = """option "operating_currency" "USD"
2020-01-01 open Assets:Bank
2020-01-01 open Assets:Broker
2020-01-01 open Assets:Fifo "FIFO"
2020-01-01 open Expenses:Food
2020-01-01 open Equity:Opening
2020-01-01 open Income:Gains
"""
WRITTEN = "source_posting_index, price_written, price_written_number, cost_written, cost_written_numbers, amount_auto"


def written(con: Any, narration: str) -> list[tuple[Any, ...]]:
    """Per row of the transaction, in booked order: account, the booked amount, and the six as-written columns (the
    cost numbers decoded)."""
    got = rows(
        con,
        f"SELECT account, amount, {WRITTEN} FROM r_postings WHERE transaction_narration = ? ORDER BY posting_id",  # noqa: S608 (test)
        narration,
    )
    return [(*r[:6], None if r[6] is None else json.loads(r[6]), r[7]) for r in got]


def cost(per: str | None, total: str | None, currency: str | None, day: str | None = None, label: str | None = None):
    return {"per": per, "total": total, "currency": currency, "date": day, "label": label}


# ---- the columns exist where SQL reads them --------------------------------------------------------------------------


def test_the_six_columns_are_public_on_postings_and_the_v022_view_is_unchanged() -> None:
    table = schema.BY_NAME["postings"]
    public = [c.name for c in table.public]
    assert public[-6:] == WRITTEN.split(", ")
    assert [c.type for c in table.columns[-6:]] == ["INTEGER", "TEXT", "TEXT", "TEXT", "TEXT", "INTEGER"]
    assert table.legacy is not None
    assert not set(WRITTEN.split(", ")) & set(table.legacy)  # the compatibility view keeps v0.2.2's columns


# ---- prices ----------------------------------------------------------------------------------------------------------


def test_a_total_price_keeps_its_total_as_written_while_the_booked_price_is_per_unit(tmp_path: Path) -> None:
    con = build_text(
        tmp_path,
        OPEN
        + '2021-01-02 * "total"\n  Assets:Broker  10 HOOL @@ 100.50 USD\n  Assets:Bank  -100.50 USD\n'
        + '2021-01-03 * "each"\n  Assets:Broker  4 HOOL @ 2.50 USD\n  Assets:Bank  -10.00 USD\n',
    )
    assert written(con, "total") == [
        ("Assets:Broker", "10", 0, "@@", "100.50", None, None, 0),
        ("Assets:Bank", "-100.50", 1, None, None, None, None, 0),
    ]
    booked = rows(con, "SELECT price_amount FROM r_postings WHERE transaction_narration = 'total' ORDER BY posting_id")
    assert booked[0] == ("10.05",)  # the near miss: the booked price is the total divided by the units
    assert written(con, "each")[0] == ("Assets:Broker", "4", 0, "@", "2.50", None, None, 0)


def test_a_price_written_as_an_expression_keeps_the_value_beancount_read(tmp_path: Path) -> None:
    con = build_text(
        tmp_path, OPEN + '2021-01-02 * "expr"\n  Assets:Broker  3 HOOL @@ (10 + 0.50) USD\n  Assets:Bank  -10.50 USD\n'
    )
    assert written(con, "expr")[0][3:5] == ("@@", "10.50")


def test_a_price_with_its_number_left_out_is_written_without_a_number(tmp_path: Path) -> None:
    con = build_text(tmp_path, OPEN + '2021-01-02 * "fill"\n  Assets:Broker  4 HOOL @ USD\n  Assets:Bank  -10.00 USD\n')
    assert written(con, "fill")[0][3:5] == ("@", None)


# ---- costs -----------------------------------------------------------------------------------------------------------


def test_each_cost_form_keeps_its_braces_and_its_numbers_as_written(tmp_path: Path) -> None:
    con = build_text(
        tmp_path,
        OPEN
        + '2021-01-02 * "total"\n  Assets:Broker  10 HOOL {{1000 USD}}\n  Assets:Bank\n'
        + '2021-01-03 * "compound"\n  Assets:Broker  10 HOOL {5 # 950 USD, 2021-01-01, "lot-a"}\n  Assets:Bank\n'
        + '2021-01-04 * "per"\n  Assets:Broker  2 HOOL {100 USD}\n  Assets:Bank  -200 USD\n'
        + '2021-01-05 * "hash"\n  Assets:Broker  1 HOOL {# 100 USD}\n  Assets:Bank  -100 USD\n'
        + '2021-01-06 * "bare"\n  Assets:Broker  2 HOOL {100}\n  Assets:Bank  -200 USD\n',
    )
    assert written(con, "total")[0][5:7] == ("{{}}", cost(None, "1000", "USD"))
    assert written(con, "compound")[0][5:7] == ("{}", cost("5", "950", "USD", "2021-01-01", "lot-a"))
    assert written(con, "per")[0][5:7] == ("{}", cost("100", None, "USD"))
    assert written(con, "hash")[0][5:7] == ("{}", cost(None, "100", "USD"))
    assert written(con, "bare")[0][5:7] == ("{}", cost("100", None, None))  # the currency left out stays out
    booked = rows(
        con, "SELECT cost_amount FROM r_postings WHERE transaction_narration = 'total' AND cost_amount IS NOT NULL"
    )
    assert booked == [("100",)]  # the near miss: the booked cost is per unit
    assert written(con, "per")[1][5:7] == (None, None)  # no cost: NULL, never an empty form


def test_empty_braces_and_empty_double_braces_are_told_apart(tmp_path: Path) -> None:
    """Beancount's parse gives `{}` and `{{}}` the same cost spec; the written form tells them apart."""
    buy = '2021-01-02 * "buy"\n  Assets:Broker  10 HOOL {100 USD}\n  Assets:Bank\n'
    con = build_text(
        tmp_path,
        OPEN
        + buy
        + '2021-01-03 * "single"\n  Assets:Broker  -1 HOOL {}\n  Assets:Bank  100 USD\n'
        + '2021-01-04 * "double"\n  Assets:Broker  -1 HOOL {{}}\n  Assets:Bank  100 USD\n',
    )
    assert written(con, "single")[0][5:7] == ("{}", cost(None, None, None))
    assert written(con, "double")[0][5:7] == ("{{}}", cost(None, None, None))


# ---- the amount left out ---------------------------------------------------------------------------------------------


def test_a_left_out_number_is_auto_and_a_written_one_is_not(tmp_path: Path) -> None:
    con = build_text(
        tmp_path,
        OPEN
        + '2021-05-10 * "lunch"\n  Expenses:Food  10.50 USD\n  Assets:Bank\n'
        + '2021-05-11 * "currency only"\n  Assets:Bank  USD\n  Equity:Opening  -3 USD\n',
    )
    assert written(con, "lunch") == [
        ("Expenses:Food", "10.50", 0, None, None, None, None, 0),
        ("Assets:Bank", "-10.50", 1, None, None, None, None, 1),
    ]
    assert written(con, "currency only")[0][1:] == ("3", 0, None, None, None, None, 1)


def test_a_cost_number_booking_fills_in_leaves_the_amount_written(tmp_path: Path) -> None:
    """Beancount marks a posting whose cost it filled in as automatic too (`__automatic__`); the amount was written."""
    con = build_text(
        tmp_path, OPEN + '2021-01-05 * "hash"\n  Assets:Broker  1 HOOL {# 100 USD}\n  Assets:Bank  -100 USD\n'
    )
    assert written(con, "hash")[0][7] == 0


# ---- the source index ------------------------------------------------------------------------------------------------


def test_one_written_posting_booking_splits_keeps_one_index_on_each_row(tmp_path: Path) -> None:
    """A left-out amount in two currencies is filled by two booked postings, interleaved with the written ones; a
    reduction across two lots is booked as two postings. Each row keeps the index of the posting it came from."""
    con = build_text(
        tmp_path,
        OPEN
        + '2021-01-02 * "two"\n  Assets:Bank  10 USD\n  Assets:Bank  10 EUR\n  Equity:Opening\n'
        + '2021-01-03 * "buy1"\n  Assets:Fifo  5 HOOL {100 USD}\n  Assets:Bank\n'
        + '2021-01-04 * "buy2"\n  Assets:Fifo  5 HOOL {110 USD}\n  Assets:Bank\n'
        + '2021-01-05 * "sell"\n  Assets:Fifo  -8 HOOL {}\n  Assets:Bank  1000 USD\n  Income:Gains\n',
    )
    two = written(con, "two")
    assert [(r[0], r[1], r[2], r[7]) for r in two] == [
        ("Assets:Bank", "10", 0, 0),
        ("Equity:Opening", "-10", 2, 1),
        ("Assets:Bank", "10", 1, 0),
        ("Equity:Opening", "-10", 2, 1),
    ]
    sell = written(con, "sell")
    assert [(r[1], r[2], r[5]) for r in sell] == [
        ("-5", 0, "{}"),
        ("-3", 0, "{}"),
        ("1000", 1, None),
        ("-170", 2, None),
    ]


REORDER_PLUGIN = '''"""Test plugin (S0318): each transaction's postings in reverse order."""
from beancount.core.data import Transaction

__plugins__ = ["reorder"]


def reorder(entries, options_map):
    return [e._replace(postings=list(reversed(e.postings))) if isinstance(e, Transaction) else e for e in entries], []
'''

ADD_PLUGIN = '''"""Test plugin (S0318): a zero posting added to each transaction, with no metadata, then one at the
transaction's own place (its metadata), as plugins make them."""
from beancount.core.amount import Amount
from beancount.core.data import Posting, Transaction
from decimal import Decimal

__plugins__ = ["add"]


def add(entries, options_map):
    out = []
    for e in entries:
        if isinstance(e, Transaction):
            zero = Amount(Decimal("0"), "USD")
            extra = [Posting("Expenses:Food", zero, None, None, None, None)]
            extra.append(Posting("Expenses:Food", zero, None, None, None, dict(e.meta)))
            e = e._replace(postings=[*e.postings, *extra])
        out.append(e)
    return out, []
'''


def test_a_plugin_that_reorders_postings_keeps_each_ones_written_index(tmp_path: Path) -> None:
    con = build_text(
        tmp_path,
        'option "insert_pythonpath" "TRUE"\nplugin "s0318_reorder"\n'
        + OPEN
        + '2021-05-10 * "lunch"\n  Expenses:Food  10 EUR @@ 10.50 USD\n  Assets:Bank  -10.50 USD\n',
        files={"s0318_reorder.py": REORDER_PLUGIN},
    )
    got = written(con, "lunch")
    assert [(r[0], r[2], r[3]) for r in got] == [("Assets:Bank", 1, None), ("Expenses:Food", 0, "@@")]


def test_a_posting_a_plugin_adds_has_no_written_columns(tmp_path: Path) -> None:
    con = build_text(
        tmp_path,
        'option "insert_pythonpath" "TRUE"\nplugin "s0318_add"\n'
        + OPEN
        + '2021-05-10 * "lunch"\n  Expenses:Food  10.50 USD\n  Assets:Bank\n',
        files={"s0318_add.py": ADD_PLUGIN},
    )
    got = written(con, "lunch")
    assert [r[2] for r in got] == [0, 1, None, None]
    assert got[2][2:] == (None,) * 6
    assert got[3][2:] == (None,) * 6  # at the transaction's own place: still no written posting
    assert got[1][7] == 1  # the near miss: the written left-out posting keeps its facts


def test_a_padding_transaction_has_no_written_columns(tmp_path: Path) -> None:
    con = build_text(
        tmp_path,
        OPEN + "2021-01-01 pad Assets:Bank Equity:Opening\n2021-01-02 balance Assets:Bank  100.00 USD\n",
    )
    got = rows(con, f"SELECT transaction_flag, {WRITTEN} FROM r_postings")  # noqa: S608 (test)
    assert got
    assert all(r == ("P", *(None,) * 6) for r in got)


def test_two_parsed_transactions_at_one_place_have_no_written_columns(tmp_path: Path) -> None:
    """A user's own `lineno:` on the transaction (entry_keys' stated limit): neither can be named by its place."""
    twin = '2021-05-11 * "x"\n  lineno: 3\n  Expenses:Food  1 USD\n  Assets:Bank\n'
    con = build_text(
        tmp_path, OPEN + twin + twin.replace('"x"', '"y"') + '2021-05-12 * "z"\n  Expenses:Food  1 USD\n  Assets:Bank\n'
    )
    got = rows(
        con, "SELECT transaction_narration, source_posting_index, amount_auto FROM r_postings ORDER BY posting_id"
    )
    assert got == [("x", None, None), ("x", None, None), ("y", None, None), ("y", None, None), ("z", 0, 0), ("z", 1, 1)]


# ---- both loads, and the parser left as it was -----------------------------------------------------------------------


def test_the_rebuilds_load_finds_the_same_written_forms_as_the_open(tmp_path: Path) -> None:
    root = write_ledger(
        tmp_path / "l",
        OPEN + '2021-01-02 * "total"\n  Assets:Broker  10 HOOL {{1000 USD}} @@ 1100 USD\n  Assets:Bank\n',
    )
    keys: dict[Any, Any] = {}
    rebuild._real_load(str(root), [], keys)  # pyright: ignore[reportPrivateUsage]
    opened = load_root(root)
    assert keys == opened.keys
    (parsed,) = [v for (kind, _), v in keys.items() if kind is port.Transaction]  # S0322: the opens are keyed too
    first = parsed.postings[0]
    assert (first.price, first.price_number, first.cost) == ("@@", "1100", "{{}}")


def test_the_parsers_builder_is_beancounts_own_after_a_load_and_after_a_parse_that_raises(tmp_path: Path) -> None:
    builder = port.parser_builder()
    own = {name: getattr(builder, name) for name in port.WRITTEN_HOOKS}
    load_root(
        write_ledger(tmp_path / "a", OPEN + '2021-01-02 * "x"\n  Assets:Broker  1 HOOL @@ 1 USD\n  Assets:Bank\n')
    )
    assert {name: getattr(builder, name) for name in port.WRITTEN_HOOKS} == own
    found: dict[Any, Any] = {}
    seen: list[bool] = []

    def parse_that_raises() -> None:
        with port.recording_written(found):
            seen.append({name: getattr(builder, name) for name in port.WRITTEN_HOOKS} != own)
            raise RuntimeError

    with pytest.raises(RuntimeError):
        parse_that_raises()
    assert seen == [True]
    assert {name: getattr(builder, name) for name in port.WRITTEN_HOOKS} == own


def test_the_builder_methods_the_record_wraps_are_pinned_to_beancounts_signature() -> None:
    """ADR-0004: a Beancount upgrade that changes these calls fails here before it reads a form wrongly."""
    builder = port.parser_builder()
    got = {name: list(inspect.signature(getattr(builder, name)).parameters) for name in port.WRITTEN_HOOKS}
    assert got == {
        "posting": ["self", "filename", "lineno", "account", "units", "cost", "price", "istotal", "flag"],
        "cost_spec": ["self", "filename", "lineno", "cost_comp_list", "is_total"],
    }


def test_a_parse_record_missing_a_posting_names_no_posting_of_its_transaction() -> None:
    """Fail closed: a record that misses one posting (it cannot happen while the record runs around the parse) would
    shift every later index, so the transaction's postings get no written facts at all."""
    text = '2021-05-10 * "lunch"\n  Expenses:Food  10.50 USD\n  Assets:Bank\n'
    forms: dict[Any, Any] = {}
    with port.recording_written(forms):
        (txn,), _, _ = port.parse_string(text.encode(), "/any/main.beancount")
    assert isinstance(txn, port.Transaction)
    whole = row_builders.written(txn, forms)
    assert whole is not None
    assert [w.auto for w in whole] == [0, 1]
    del forms[("/any/main.beancount", 2)]
    assert row_builders.written(txn, forms) is None


def test_two_written_postings_claiming_one_place_name_neither() -> None:
    """Defensive (the parser gives each posting its own line): if a record ever held two postings at one place, a
    booked posting there could be either, so it gets no written facts; the posting at its own place keeps them."""
    at, other = ("/any/main.beancount", 3), ("/any/main.beancount", 4)
    plain = row_builders.Written(at, None, None, None, None, 0)
    parsed = row_builders.Parsed("d", (plain, plain, row_builders.Written(other, "@", "1", None, None, 0)))
    columns = row_builders.written_columns(parsed)

    def posting(where: tuple[str, int]) -> port.Posting:
        return port.Posting("Assets:Bank", None, None, None, None, {"filename": where[0], "lineno": where[1]})

    assert columns(posting(at)) == row_builders.NOT_WRITTEN
    assert columns(posting(other)) == (2, "@", "1", None, None, 0)


LOADER_PLUGIN = '''"""Test plugin (S0318, verifier F1): it loads a second ledger file itself and adds its
transactions (as some importer plugins do)."""
import os
from beancount import loader
from beancount.core.data import Transaction

__plugins__ = ["extra"]


def extra(entries, options_map):
    other = os.path.join(os.path.dirname(options_map["filename"]), "extra.bean")
    more, _, _ = loader.load_file(other)
    return entries + [e for e in more if isinstance(e, Transaction)], []
'''


def test_a_plugins_own_load_adds_no_written_facts_in_either_load(tmp_path: Path) -> None:
    """Verifier F1 (the brief's "a plugin's own parse of a ledger file does not add or change facts"): the plugin's
    file is not part of the ledger's own parse, in the open or the rebuild, so both loads give the same parse map,
    holding only the root's own directives (its transaction; its opens since S0322)."""
    root = write_ledger(
        tmp_path / "l",
        'option "insert_pythonpath" "TRUE"\nplugin "s0318_extra"\n'
        + OPEN
        + '2021-05-10 * "own"\n  Expenses:Food  10 USD\n  Assets:Bank\n',
        {
            "s0318_extra.py": LOADER_PLUGIN,
            "extra.bean": OPEN + '2021-05-11 * "theirs"\n  Expenses:Food  2 USD @@ 3 EUR\n  Assets:Bank\n',
        },
    )
    keys: dict[Any, Any] = {}
    rebuild._real_load(str(root), [], keys)  # pyright: ignore[reportPrivateUsage]
    opened = load_root(root)
    assert [kind for kind, _ in opened.keys].count(port.Transaction) == 1
    assert {at[0] for _, at in opened.keys} == {str(root)}
    assert keys == opened.keys
