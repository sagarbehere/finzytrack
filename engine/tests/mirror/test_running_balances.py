"""The mirror's running balances (S0319, A-transactions TS32; R2-T9, R2-T10, JB-5; README "Running balances"), one
behaviour per test with its near miss (EP-29), and the oracle: Beancount's own `units(balance)` through bean-query on
every corpus root (INV-02).

One row per posting and per account at or above the posting's account (its ancestors, the root included), for the
posting's commodity: `units`, the account's balance **with all its sub-accounts** in that commodity after the posting,
in the load's order (`posting_id`); `cleared_units`, the same leaving out pending lines (the postings of a
transaction flagged `!`). Units, never cost. Ledgers are synthetic (INV-23), built in temp folders (INV-24).
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import beanquery  # pyright: ignore[reportMissingTypeStubs]
import pytest
import tatsu.color  # pyright: ignore[reportMissingTypeStubs]
from beancount.core.amount import Amount

from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger import overlay
from ledger_engine.ledger.policy import DESKTOP
from ledger_engine.mirror.build import Built, build
from ledger_engine.mirror.core import rows as row_builders
from ledger_engine.mirror.core import schema
from tests.ledger import parity
from tests.mirror import checksums

from .support import build_text, load_root, rows, write_ledger

pytestmark = [pytest.mark.inv("INV-02"), pytest.mark.inv("INV-06"), pytest.mark.cap("CAP-RECON-THROUGH")]

OPEN = """option "operating_currency" "EUR"
2020-01-01 open Assets:Bank:Checking
2020-01-01 open Assets:Bank:Savings
2020-01-01 open Assets:Broker
2020-01-01 open Expenses:Food
2020-01-01 open Expenses:Sport
2020-01-01 open Equity:Opening
2020-01-01 open Income:Salary
"""
BOARD_6 = (
    '2026-11-01 * "Statement" "opening"\n  Assets:Bank:Checking  5000.00 EUR\n  Equity:Opening\n'
    '2026-11-02 * "Employer" "salary"\n  Assets:Bank:Checking  3200.00 EUR\n  Income:Salary\n'
    '2026-11-08 * "Corner Bakery" "bread"\n  Expenses:Food  38.00 EUR\n  Assets:Bank:Checking\n'
    '2026-11-29 ! "City Gym" "pending"\n  Expenses:Sport  45.00 EUR\n  Assets:Bank:Checking\n'
)


def balances(con: Any, account: str) -> list[tuple[Any, ...]]:
    """The account's rows in the load's order: date, commodity, units, cleared units."""
    return rows(
        con,
        "SELECT date, commodity, units, cleared_units FROM r_running_balances WHERE account = ? ORDER BY posting_id",
        account,
    )


def test_the_table_is_public_with_its_columns() -> None:
    table = schema.BY_NAME["running_balances"]
    assert [(c.name, c.type) for c in table.public] == [
        ("account", "TEXT"),
        ("commodity", "TEXT"),
        ("date", "TEXT"),
        ("posting_id", "INTEGER"),
        ("units", "TEXT"),
        ("cleared_units", "TEXT"),
    ]
    assert table.legacy is None


def test_board_6_reads_like_the_statement_and_the_pending_line_stays_out_of_cleared(tmp_path: Path) -> None:
    con = build_text(tmp_path, OPEN + BOARD_6)
    assert balances(con, "Assets:Bank:Checking") == [
        ("2026-11-01", "EUR", "5000.00", "5000.00"),
        ("2026-11-02", "EUR", "8200.00", "8200.00"),
        ("2026-11-08", "EUR", "8162.00", "8162.00"),
        ("2026-11-29", "EUR", "8117.00", "8162.00"),  # the pending gym counts in the balance, not in cleared
    ]


def test_a_parent_counts_every_sub_account_in_the_loads_order(tmp_path: Path) -> None:
    """R2-T9: as Beancount's `balance Assets:Bank` check counts it. Savings' posting sits between Checking's."""
    con = build_text(
        tmp_path,
        OPEN
        + BOARD_6
        + '2026-11-03 * "Bank" "interest"\n  Assets:Bank:Savings  10.00 EUR\n  Income:Salary\n'
        + '2026-11-04 * "Bank" "own"\n  Assets:Bank  5.00 EUR\n  Income:Salary\n',
    )
    assert [r[2] for r in balances(con, "Assets:Bank")] == [
        "5000.00",
        "8200.00",
        "8210.00",
        "8215.00",
        "8177.00",
        "8132.00",
    ]
    assert [r[2] for r in balances(con, "Assets:Bank:Savings")] == ["10.00"]  # the near miss: a child counts itself
    assert [r[2] for r in balances(con, "Assets")] == ["5000.00", "8200.00", "8210.00", "8215.00", "8177.00", "8132.00"]
    roots = rows(con, "SELECT DISTINCT account FROM r_running_balances WHERE account NOT LIKE '%:%' ORDER BY 1")
    assert roots == [("Assets",), ("Equity",), ("Expenses",), ("Income",)]


def test_each_commodity_has_its_own_sum_and_a_lot_counts_its_units_never_its_cost(tmp_path: Path) -> None:
    """R2-T10: `balance Assets:Broker 2 VTI` counts units; the lot's cost (200 EUR) is no balance of the broker."""
    con = build_text(
        tmp_path,
        OPEN
        + '2026-11-01 * "buy"\n  Assets:Broker  2 VTI {100 EUR}\n  Assets:Bank:Checking\n'
        + '2026-11-02 * "cash"\n  Assets:Broker  40.00 USD @ 1 EUR\n  Assets:Bank:Checking\n'
        + '2026-11-03 * "buy more"\n  Assets:Broker  1 VTI {110 EUR}\n  Assets:Bank:Checking\n',
    )
    assert balances(con, "Assets:Broker") == [
        ("2026-11-01", "VTI", "2", "2"),
        ("2026-11-02", "USD", "40.00", "40.00"),
        ("2026-11-03", "VTI", "3", "3"),
    ]
    assert [r[1:3] for r in balances(con, "Assets")] == [
        ("VTI", "2"),
        ("EUR", "-200"),
        ("USD", "40.00"),
        ("EUR", "-240.00"),
        ("VTI", "3"),
        ("EUR", "-350.00"),
    ]


def test_a_posting_flagged_on_its_own_in_a_cleared_transaction_stays_cleared(tmp_path: Path) -> None:
    """Fix round 1 (finance F1): pending is the transaction's flag only, as "! Pending", the marker's count and
    Reconcile's clearing read it; a `!` on one leg of a `*` transaction (Beancount's "look at this leg") is no
    pending line. The near miss: the same amounts in a `!` transaction stay out of the cleared figure."""
    con = build_text(
        tmp_path,
        OPEN
        + '2026-11-01 * "split"\n  ! Assets:Bank:Checking  -10.00 EUR\n  Assets:Bank:Savings  10.00 EUR\n'
        + '2026-11-02 ! "pending split"\n  Assets:Bank:Checking  -5.00 EUR\n  Assets:Bank:Savings  5.00 EUR\n',
    )
    assert [r[2:] for r in balances(con, "Assets:Bank:Checking")] == [("-10.00", "-10.00"), ("-15.00", "-10.00")]
    assert [r[2:] for r in balances(con, "Assets:Bank")] == [
        ("-10.00", "-10.00"),
        ("0.00", "0.00"),
        ("-5.00", "0.00"),
        ("0.00", "0.00"),
    ]


def test_padding_and_future_transactions_count_as_beancount_counts_them(tmp_path: Path) -> None:
    con = build_text(
        tmp_path,
        OPEN
        + "2026-10-31 pad Assets:Bank:Checking Equity:Opening\n2026-11-01 balance Assets:Bank:Checking  5000.00 EUR\n"
        + '2099-01-01 * "future"\n  Assets:Bank:Checking  1.00 EUR\n  Income:Salary\n',
    )
    assert balances(con, "Assets:Bank:Checking") == [
        ("2026-10-31", "EUR", "5000.00", "5000.00"),
        ("2099-01-01", "EUR", "5001.00", "5001.00"),
    ]


def test_posting_id_stays_aligned_past_a_posting_without_units() -> None:
    """Verifier F2: the count matches `posting_rows` (every posting, with units or not). Booking drops a transaction
    it cannot fill entirely, so only a plugin can hand the build a posting without units; the rows after it must
    still name their own postings."""
    day = date(2026, 11, 1)
    meta = {"filename": "x", "lineno": 1}
    eur = Amount(Decimal("5.00"), "EUR")
    plugin = port.Transaction(meta, day, "*", None, "plugin", frozenset(), frozenset(), [posting("Assets:A", None)])
    ok = port.Transaction(
        meta, day, "*", None, "ok", frozenset(), frozenset(), [posting("Assets:A", eur), posting("Equity:O", -eur)]
    )
    got = row_builders.running_balance_rows([plugin, ok])
    assert [(r[0], r[3], r[4]) for r in got if r[0] == "Assets:A"] == [("Assets:A", 2, "5.00")]


def posting(account: str, units: Any) -> port.Posting:
    return port.Posting(account, units, None, None, None, None)


def test_sums_past_28_digits_are_exact_and_past_64_the_build_fails(tmp_path: Path) -> None:
    big = "1234567890123456789012345678901.25"  # 33 digits
    con = build_text(
        tmp_path / "a",
        OPEN
        + f'2026-11-01 * "a"\n  Assets:Bank:Checking  {big} EUR\n  Equity:Opening  -{big} EUR\n'
        + '2026-11-02 * "b"\n  Assets:Bank:Checking  0.000001 EUR\n  Equity:Opening  -0.000001 EUR\n',
    )
    assert [r[2] for r in balances(con, "Assets:Bank:Checking")] == [big, "1234567890123456789012345678901.250001"]
    # A running sum that needs 72 digits (Equity:Opening's, Assets:Bank's), checked on the table's own builder, since
    # the build's other aggregates (`commodity_usage`) refuse the same ledger first.
    huge, tiny = "9" * 60 + ".5", "0." + "0" * 10 + "1"
    loaded = load_root(
        write_ledger(
            tmp_path / "b",
            OPEN
            + f'2026-11-01 * "a"\n  Assets:Bank:Checking  {huge} EUR\n  Equity:Opening  -{huge} EUR\n'
            + f'2026-11-02 * "b"\n  Assets:Bank:Savings  {tiny} EUR\n  Equity:Opening  -{tiny} EUR\n',
        )
    )
    txns = [e for e in loaded.entries if isinstance(e, port.Transaction)]
    with pytest.raises(row_builders.InexactError) as refused:
        row_builders.running_balance_rows(txns)
    assert (refused.value.table, refused.value.column) == ("running_balances", "units")
    row_builders.running_balance_rows(txns[:1])  # the near miss: one posting's sum fits


def test_a_sum_past_28_significant_digits_is_exact_where_beancounts_own_balance_rounds(tmp_path: Path) -> None:
    """Finance F3 (README "Exact numbers", owner 2026-11-10: "Keep exact, no warning"): the mirror's sums keep every
    digit; Beancount's inventory sums in its 28-digit context, so bean-query's running balance rounds here. The
    corpus oracle holds only where no sum needs more than 28 significant digits."""
    pepe = (
        '2026-01-06 * "pepe 1"\n  Assets:Broker  1234567890.123456789012345678 PEPE\n  Equity:Opening\n'
        '2026-01-07 * "pepe 2"\n  Assets:Broker  9876543210.123456789012345678 PEPE\n  Equity:Opening\n'
    )
    loaded = load_root(write_ledger(tmp_path / "l", OPEN + pepe))
    con = build_text(tmp_path / "b", OPEN + pepe)
    assert [r[2] for r in balances(con, "Assets:Broker")] == [
        "1234567890.123456789012345678",
        "11111111100.246913578024691356",
    ]
    oracle = _oracle(loaded.entries, loaded.errors, loaded.options, "Assets:Broker", cleared=False)
    assert oracle[-1] == ("PEPE", "11111111100.24691357802469136")  # the near miss: Beancount's 28 digits


# ---- the oracle: Beancount's own running balance on every corpus root ---------------------------------------------


@pytest.fixture(autouse=True)
def _no_colour(monkeypatch: pytest.MonkeyPatch) -> None:
    """beanquery's parser (TatSu) calls `tatsu.color.init` on every parse, which calls `colorama.init()` where colorama
    is installed (Windows): each call wraps stdout again, until colorama's `isatty` recurses past Python's limit
    (CI engine-windows on 446d231c, on the corpus oracle's thousands of queries). The oracle needs no colour."""
    monkeypatch.setattr(tatsu.color, "init", lambda: None)


def test_the_colour_patch_is_where_beanquerys_parser_calls_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """The near miss of `_no_colour`: the parse does call `tatsu.color.init`, so patching that name takes effect (a
    TatSu that moved the call would make the patch a silent no-op and bring the recursion back on Windows)."""
    calls: list[None] = []
    monkeypatch.setattr(tatsu.color, "init", lambda: calls.append(None))
    beanquery.connect("beancount:", entries=[], errors=[], options=port.default_options()).execute(  # pyright: ignore[reportUnknownMemberType]
        "SELECT account"
    )
    assert calls


def _oracle(entries: Any, errors: Any, options: Any, account: str, *, cleared: bool) -> list[tuple[str, str]]:
    """bean-query's running `units(balance)` over the account's subtree, as (commodity, units) of each posting's own
    commodity after it, in its order."""
    conn = beanquery.connect("beancount:", entries=entries, errors=errors, options=options)  # pyright: ignore[reportUnknownMemberType]
    where = f"account ~ '^{re.escape(account)}(:|$)'"
    if cleared:
        where += " AND flag != '!'"
    out: list[tuple[str, str]] = []
    found = cast("list[tuple[Any, Any]]", conn.execute(f"SELECT position, units(balance) WHERE {where}").fetchall())  # pyright: ignore[reportUnknownMemberType]
    for row in found:
        position, balance = row
        currency = str(position.units.currency)
        units = cast("Decimal", balance.get_currency_units(currency).number)
        out.append((currency, format(units, "f")))
    return out


def _same(got: list[tuple[str, str]], want: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """`got` with each figure that equals bean-query's in value written as bean-query writes it. Beancount's inventory
    drops a position that sums to zero, so after a zero its `units(balance)` restarts at the next number's scale
    (`0.00` then `18500` reads `18500`), where the mirror's exact sum keeps the largest scale of its inputs
    (`18500.00`). The values must be equal; README "Running balances" states the scale."""
    out: list[tuple[str, str]] = []
    for (c, u), (_, w) in zip(got, want, strict=False):
        out.append((c, w if Decimal(u) == Decimal(w) else u))
    out.extend(got[len(want) :])
    return out


def test_every_row_equals_beancounts_running_balance_on_every_corpus_root(tmp_path: Path) -> None:
    """INV-02, R2-TQ2: on each corpus root, every account's rows equal bean-query's running `units(balance)` over that
    account's subtree, posting by posting; the rows of postings not in a `!` transaction carry `cleared_units` equal to
    bean-query's with `flag != '!'` (bean-query's flag is the transaction's; a posting's own flag is the synthetic
    test's). Counts: every root that loads and builds, every account with a row."""
    compared = rows_in = 0
    for r in checksums.roots(tmp_path):
        checksums.forget_copied_modules()
        with parity.fresh_plugins(r.folder):
            loaded = overlay.load(str(r.root), {}, DESKTOP)
            if not isinstance(loaded, overlay.Loaded):
                continue
            out = tmp_path / "m" / r.case.replace("/", "_")
            out.parent.mkdir(parents=True, exist_ok=True)
            if not isinstance(build(loaded, str(out), checksums.TODAY, checksums.STAMP), Built):
                continue
            con = sqlite3.connect(f"file:{out}?mode=ro", uri=True)
            try:
                linked = con.execute(
                    "SELECT r.account, r.commodity, r.date, p.account, p.currency, p.transaction_date"
                    " FROM m_running_balances r LEFT JOIN m_postings p ON p.posting_id = r.posting_id"
                ).fetchall()
                for (
                    account,
                    commodity,
                    day,
                    posting_account,
                    currency,
                    posting_day,
                ) in linked:  # the link is the posting
                    assert posting_account == account or str(posting_account).startswith(account + ":"), r.case
                    assert (currency, posting_day) == (commodity, day), r.case
                accounts = [a for (a,) in con.execute("SELECT DISTINCT account FROM m_running_balances ORDER BY 1")]
                for account in accounts:
                    got = con.execute(
                        "SELECT r.commodity, r.units, r.cleared_units, p.transaction_flag FROM m_running_balances r"
                        " JOIN m_postings p ON p.posting_id = r.posting_id WHERE r.account = ? ORDER BY r.posting_id",
                        (account,),
                    ).fetchall()
                    want = _oracle(loaded.entries, loaded.errors, loaded.options, account, cleared=False)
                    assert _same([(c, u) for c, u, _, _ in got], want) == want, (r.case, account)
                    want_cleared = _oracle(loaded.entries, loaded.errors, loaded.options, account, cleared=True)
                    mine = [(c, cu) for c, _, cu, flag in got if flag != "!"]
                    assert _same(mine, want_cleared) == want_cleared, (r.case, account)
                    rows_in += len(got)
            finally:
                con.close()
            compared += 1
    assert compared >= 35, compared
    assert rows_in > 1000, rows_in


def test_a_pending_line_that_changes_only_the_scale_leaves_cleared_at_its_own_scale(tmp_path: Path) -> None:
    """The two figures are written apart whenever they differ, in value or in scale: a pending 0.000 makes the
    balance 5.000 while the cleared figure stays 5.00."""
    con = build_text(
        tmp_path,
        OPEN
        + '2026-11-01 * "in"\n  Assets:Bank:Checking  5.00 EUR\n  Equity:Opening\n'
        + '2026-11-02 ! "zero"\n  Assets:Bank:Checking  0.000 EUR\n  Equity:Opening\n',
    )
    assert [r[2:] for r in balances(con, "Assets:Bank:Checking")] == [("5.00", "5.00"), ("5.000", "5.00")]


PENDING_LEDGER = (
    OPEN
    + '2026-11-01 * "opening"\n  Assets:Bank:Checking  5000.00 EUR\n  Equity:Opening\n'
    + '2026-11-02 ! "gym, pending"\n  Expenses:Sport  45.00 EUR\n  Assets:Bank:Checking\n'
    + '2026-11-03 * "split, one leg flagged"\n  ! Assets:Bank:Checking  -10.00 EUR\n  Assets:Bank:Savings  10.00 EUR\n'
    + '2026-11-04 * "cleared"\n  Assets:Bank:Savings  1.00 EUR\n  Equity:Opening\n'
)


def test_cleared_units_equal_bean_querys_running_balance_without_pending_transactions(tmp_path: Path) -> None:
    """Verifier F1: the corpus holds no `!` line, so its cleared comparison cannot fail; this ledger has a pending
    transaction and a flagged leg of a cleared one. On the rows of lines not in a `!` transaction, `cleared_units`
    equals bean-query's running `units(balance)` with `flag != '!'` (the transaction's flag), on every account."""
    loaded = load_root(write_ledger(tmp_path / "l", PENDING_LEDGER))
    out = tmp_path / "m.db"
    assert isinstance(build(loaded, str(out), checksums.TODAY, checksums.STAMP), Built)
    con = sqlite3.connect(f"file:{out}?mode=ro", uri=True)
    try:
        accounts = [a for (a,) in con.execute("SELECT DISTINCT account FROM m_running_balances ORDER BY 1")]
        assert len(accounts) == 8
        differ = 0
        for account in accounts:
            got = con.execute(
                "SELECT r.commodity, r.units, r.cleared_units, p.transaction_flag FROM m_running_balances r"
                " JOIN m_postings p ON p.posting_id = r.posting_id WHERE r.account = ? ORDER BY r.posting_id",
                (account,),
            ).fetchall()
            want = _oracle(loaded.entries, loaded.errors, loaded.options, account, cleared=True)
            assert [(c, cu) for c, _, cu, flag in got if flag != "!"] == want, account
            differ += sum(1 for _, u, cu, _ in got if u != cu)
        assert differ > 0  # the comparison has something to find
    finally:
        con.close()
