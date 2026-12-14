"""`reconcile.status` (S0328; A-accounts RC1, B.2's row, Finance meaning 7 and 10, the marker table of §1; T8, JB-6,
MR3-4, MR5-1, MR2-5, MR2-10, D20).

Spec: per account holding a `balance` check dated on or before `as_of + 1`, and per commodity it has a check in or
holds (with its sub-accounts) a non-zero amount of at the end of `as_of`: the day the newest passing check confirms
(`reconciled_through`, its date less one day) with that check (target, amount, the pad that fed it: a padded check
counts, MR5-1); the newest failing check with Beancount's difference and how many older ones fail (any failing check
makes the commodity `fails`, MR2-5); the transactions after the through day up to `as_of`, and the pending ones
(MR2-10, D20); the commodity's state; the account's state (`reconciled` only when every listed commodity is, MR3-4).
Every verdict is the mirror's `passed`, never recomputed (T8). The mirror is synthetic, its rows as the build writes
them; `test_reconcile_status_engine.py` reads a mirror the real engine builds.
"""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from app.platform.errors import ErrorCode
from tests.transactions.support import GEN1, GEN2, P, Rig, T, refusal

pytestmark = [pytest.mark.op("reconcile.status"), pytest.mark.cap("CAP-RECON-THROUGH")]

FILE = "/books/main.beancount"
CHECKING = "Assets:Bank:Checking"
SAVINGS = "Assets:Bank:Savings"


def meta(line: int) -> str:
    return json.dumps({"filename": FILE, "lineno": line})


def account(name: str, kind: str) -> dict[str, Any]:
    return {"name": name, "account_kind": kind, "open_date": "2020-01-01", "currencies_json": "[]"}


ACCOUNTS = [
    account(CHECKING, "Assets"),
    account(SAVINGS, "Assets"),
    account("Assets:Cash", "Assets"),
    account("Assets:Broker", "Assets"),
    account("Assets:Old", "Assets"),
    account("Equity:Opening", "Equity"),
    account("Equity:Adjustments", "Equity"),
    account("Income:Salary", "Income"),
    account("Expenses:Food", "Expenses"),
]
PARENTS = [
    ("Assets", "Assets"),
    ("Assets:Bank", "Assets"),
    ("Equity", "Equity"),
    ("Income", "Income"),
    ("Expenses", "Expenses"),
]

# Finance meaning 10's worked example: Checking agreed 5,000.00 at the end of 2026-10-31; November brings seven
# transactions (one pending), 6,835.00 at the end of 2026-11-30; the statement says 6,992.00.
TXNS = [
    T("2026-10-01", "Opening", "", (P(CHECKING, "5000.00"), P("Equity:Opening", "-5000.00"))),
    T("2026-10-02", "Savings", "", (P(SAVINGS, "100.00"), P("Equity:Opening", "-100.00"))),
    T(
        "2026-09-30",
        None,
        "(Padding inserted)",
        (P("Assets:Cash", "12.00", meta={"lineno": 90}), P("Equity:Adjustments", "-12.00")),
        flag="P",
        key=None,
    ),
    T(
        "2026-10-05",
        "Broker",
        "",
        (P("Assets:Broker", "40.00", commodity="USD"), P("Equity:Opening", "-40.00", commodity="USD")),
    ),
    T(
        "2026-10-06",
        "Broker",
        "buy",
        (P("Assets:Broker", "10", commodity="VTI"), P("Equity:Opening", "-10", commodity="VTI")),
    ),
    T("2026-10-07", "Old", "", (P("Assets:Old", "3", commodity="VTI"), P("Equity:Opening", "-3", commodity="VTI"))),
    T("2026-10-08", "Old", "sold", (P("Assets:Old", "-3", commodity="VTI"), P("Equity:Opening", "3", commodity="VTI"))),
    T("2026-11-03", "Employer", "Salary", (P(CHECKING, "3200.00"), P("Income:Salary", "-3200.00"))),
    T("2026-11-05", "Landlord", "Rent", (P(CHECKING, "-1200.00"), P("Expenses:Food", "1200.00"))),
    T("2026-11-08", "Corner Bakery", "", (P(CHECKING, "-38.00"), P("Expenses:Food", "38.00"))),
    T("2026-11-14", "Market Hall", "", (P(CHECKING, "-30.00"), P("Expenses:Food", "30.00"))),
    T("2026-11-14", "Market Hall", "", (P(CHECKING, "-30.00"), P("Expenses:Food", "30.00"))),
    T("2026-11-20", "Savings", "interest", (P(SAVINGS, "1.00"), P("Income:Salary", "-1.00"))),
    T("2026-11-27", "Coffee", "", (P(CHECKING, "-22.00"), P("Expenses:Food", "22.00"))),
    T("2026-11-29", "City Gym", "", (P(CHECKING, "-45.00"), P("Expenses:Food", "45.00")), flag="!"),
    T("2026-12-02", "Coffee", "", (P(CHECKING, "-5.00"), P("Expenses:Food", "5.00"))),
]
TXNS.sort(key=lambda t: t.date)  # the load's order is date first (`posting_id` grows with the date)


def check(
    row: int,
    day: str,
    name: str,
    amount: str,
    *,
    passed: bool = True,
    diff: str | None = None,
    commodity: str = "EUR",
    digest: str | None = "own",
    pad: tuple[str, str] | None = None,
    line: int | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": row,
        "date": day,
        "account": name,
        "amount_number": amount,
        "amount_currency": commodity,
        "passed": 1 if passed else 0,
        "diff_number": diff,
        "diff_currency": None if diff is None else commodity,
        "metadata_json": meta(line or 200 + row),
        "key_digest": f"b-{row}" if digest == "own" else digest,
    }
    if pad is not None:
        out["pad_date"], out["pad_source_account"] = pad
    return out


CHECKS = [
    check(1, "2026-10-01", "Assets:Cash", "12.00", pad=("2026-09-30", "Equity:Adjustments"), line=90),
    check(2, "2026-11-01", CHECKING, "5000.00"),
    check(3, "2026-11-01", "Assets:Bank", "5100.00"),  # the parent's own check, of Checking and Savings together
    check(4, "2026-11-01", "Assets:Broker", "40.00", commodity="USD"),
    check(5, "2026-11-01", "Assets:Old", "0", commodity="USD"),
    check(6, "2026-12-01", CHECKING, "6992.00", passed=False, diff="-157.00"),
]


def rig_of(tmp: Path, checks: list[dict[str, Any]] | None = None, txns: list[T] | None = None) -> Rig:
    return Rig(
        tmp,
        TXNS if txns is None else txns,
        parents=PARENTS,
        extra={"m_accounts": ACCOUNTS, "m_balance_assertions": CHECKS if checks is None else checks},
    )


def status(rig: Rig, **params: Any) -> dict[str, Any]:
    return rig.get("reconcile.status", **params)["data"]


def marks(rig: Rig, **params: Any) -> dict[str, dict[str, Any]]:
    return {a["account"]: a for a in status(rig, **params)["items"]}


def ref(name: str, day: str, digest: str) -> dict[str, Any]:
    return {"kind": "balance", "account": name, "date": day, "key_digest": digest}


def test_the_worked_example_a_failing_check_after_a_passing_one(tmp_path: Path) -> None:
    mark = marks(rig_of(tmp_path), as_of="2026-11-30")[CHECKING]
    assert mark == {
        "account": CHECKING,
        "state": "fails",
        "commodities": [
            {
                "commodity": "EUR",
                "state": "fails",
                "reconciled_through": "2026-10-31",  # the 2026-11-01 check confirms the end of 2026-10-31
                "through_account": CHECKING,  # S0334: the account the check is on, its own
                "through_check": {"target": ref(CHECKING, "2026-11-01", "b-2"), "amount": "5000.00", "pad": None},
                "newest_failing": {
                    "target": ref(CHECKING, "2026-12-01", "b-6"),
                    "day_end": "2026-11-30",
                    "expected": "6992.00",
                    "off_by": "-157.00",  # Beancount's: the ledger needs +157.00
                },
                "older_failing": 0,
                "transactions_since": 7,  # salary, rent, bakery, two Market Hall, coffee, the gym
                "pending_after_through": 1,  # the gym (!)
                "failing_below": 0,
                "unchecked_holders": 0,
            }
        ],
    }


def test_as_of_reads_the_checks_up_to_the_next_day_only(tmp_path: Path) -> None:
    rig = rig_of(tmp_path)
    # the 2026-12-01 check confirms the end of 2026-11-30: read at as_of 2026-11-30, ignored at 2026-11-29
    before = marks(rig, as_of="2026-11-29")[CHECKING]
    assert before["state"] == "reconciled"
    (eur,) = before["commodities"]
    assert (eur["reconciled_through"], eur["newest_failing"]) == ("2026-10-31", None)
    assert (eur["transactions_since"], eur["pending_after_through"]) == (7, 1)
    early = marks(rig, as_of="2026-11-10")[CHECKING]["commodities"][0]
    assert (early["transactions_since"], early["pending_after_through"]) == (3, 0)  # salary, rent, bakery
    # without as_of every check and every line counts: the 2026-12-02 coffee too
    late = marks(rig)[CHECKING]["commodities"][0]
    assert (late["state"], late["transactions_since"], late["pending_after_through"]) == ("fails", 8, 1)


def test_as_of_before_the_newest_check_reads_the_older_one_and_before_every_check_lists_nothing(
    tmp_path: Path,
) -> None:
    rig = rig_of(tmp_path)
    assert CHECKING in marks(rig, as_of="2026-10-31")
    assert list(marks(rig, as_of="2026-10-30")) == ["Assets:Cash"]  # the only check dated on or before 2026-10-31
    assert status(rig, as_of="2026-09-29")["items"] == []


def test_a_padded_check_counts_as_reconciled_with_the_amount_padded(tmp_path: Path) -> None:
    mark = marks(rig_of(tmp_path), as_of="2026-11-30")["Assets:Cash"]
    assert mark["state"] == "reconciled"
    (eur,) = mark["commodities"]
    assert eur["reconciled_through"] == "2026-09-30"
    assert eur["through_check"]["pad"] == {"date": "2026-09-30", "source": "Equity:Adjustments", "units": "12.00"}
    assert (eur["transactions_since"], eur["pending_after_through"]) == (0, 0)


def test_a_parents_check_covers_its_sub_accounts_and_only_its_own_checks_count(tmp_path: Path) -> None:
    rig = rig_of(tmp_path)
    parent = marks(rig, as_of="2026-11-29")["Assets:Bank"]
    (eur,) = parent["commodities"]
    assert (parent["state"], eur["reconciled_through"]) == ("reconciled", "2026-10-31")
    # the sub-accounts' November lines count after the parent's check: Checking's 7 and Savings' interest
    assert (eur["transactions_since"], eur["pending_after_through"]) == (8, 1)
    # Savings has no check of its own: it is not listed
    assert SAVINGS not in marks(rig, as_of="2026-11-30")
    # Beancount's subtree rule (owner, 2026-12-14): Checking's failing check of 2026-12-01 fails the parent too; the
    # parent's own newest failing check stays its own (none), the failing account below it is counted
    failing = marks(rig, as_of="2026-11-30")["Assets:Bank"]
    (eur,) = failing["commodities"]
    assert (failing["state"], eur["state"], eur["newest_failing"]) == ("fails", "fails", None)
    assert (eur["failing_below"], eur["unchecked_holders"], eur["reconciled_through"]) == (1, 0, "2026-10-31")


def test_a_held_commodity_with_no_check_is_never_reconciled(tmp_path: Path) -> None:
    mark = marks(rig_of(tmp_path), as_of="2026-11-30")["Assets:Broker"]
    assert mark["state"] == "not_reconciled"  # MR3-4: USD agrees, VTI has no check: ○, never ✓
    usd, vti = mark["commodities"]
    assert (usd["commodity"], usd["state"], usd["reconciled_through"]) == ("USD", "reconciled", "2026-10-31")
    assert vti == {
        "commodity": "VTI",
        "state": "never_checked",
        "reconciled_through": None,
        "through_account": None,
        "through_check": None,
        "newest_failing": None,
        "older_failing": 0,
        "transactions_since": None,
        "pending_after_through": None,
        "failing_below": 0,
        "unchecked_holders": 1,  # the broker itself holds the 10 VTI
    }


def test_a_commodity_sold_out_and_never_checked_does_not_block(tmp_path: Path) -> None:
    mark = marks(rig_of(tmp_path), as_of="2026-11-30")["Assets:Old"]
    # 3 VTI bought and sold read 0: not held; the USD check passes
    assert (mark["state"], [c["commodity"] for c in mark["commodities"]]) == ("reconciled", ["USD"])


def test_a_held_commodity_is_read_at_as_of(tmp_path: Path) -> None:
    # the broker sells its 10 VTI on 2026-12-03: held at the end of 2026-11-30, not after the sale
    sold = [
        *TXNS,
        T(
            "2026-12-03",
            "Broker",
            "sell",
            (P("Assets:Broker", "-10", commodity="VTI"), P("Equity:Opening", "10", commodity="VTI")),
        ),
    ]
    rig = rig_of(tmp_path, txns=sold)
    assert marks(rig, as_of="2026-11-30")["Assets:Broker"]["state"] == "not_reconciled"
    after = marks(rig)["Assets:Broker"]
    assert (after["state"], [c["commodity"] for c in after["commodities"]]) == ("reconciled", ["USD"])


def test_any_failing_check_fails_even_one_older_than_the_newest_passing(tmp_path: Path) -> None:
    checks = [
        check(1, "2026-10-15", CHECKING, "4000.00", passed=False, diff="1000.00"),
        check(2, "2026-10-20", CHECKING, "4900.00", passed=False, diff="100.00"),
        check(3, "2026-11-01", CHECKING, "5000.00"),
    ]
    (eur,) = marks(rig_of(tmp_path, checks), as_of="2026-11-30")[CHECKING]["commodities"]
    assert eur["state"] == "fails"
    assert eur["reconciled_through"] == "2026-10-31"  # MR2-5: the older failure keeps the date
    assert eur["newest_failing"]["day_end"] == "2026-10-19"
    assert eur["older_failing"] == 1


def test_must_not_pass_the_verdict_is_beancounts_never_recomputed(tmp_path: Path) -> None:
    # A plugin may change a check, and Beancount's verdict is what counts: a check the running balance does not
    # match that Beancount passed reads reconciled; one it matches that Beancount failed reads fails.
    checks = [
        check(1, "2026-11-01", CHECKING, "1.00"),
        check(2, "2026-11-01", SAVINGS, "100.00", passed=False, diff="0.00"),
    ]
    found = marks(rig_of(tmp_path, checks), as_of="2026-11-30")
    assert found[CHECKING]["state"] == "reconciled"
    assert found[SAVINGS]["state"] == "fails"
    assert found[SAVINGS]["commodities"][0]["newest_failing"]["off_by"] == "0.00"


def test_a_check_no_file_holds_has_no_target(tmp_path: Path) -> None:
    checks = [check(1, "2026-11-01", CHECKING, "5000.00", digest=None)]
    (eur,) = marks(rig_of(tmp_path, checks))[CHECKING]["commodities"]
    assert eur["through_check"]["target"] is None


def test_one_account_and_its_subtree(tmp_path: Path) -> None:
    rig = rig_of(tmp_path)
    assert list(marks(rig, account=CHECKING)) == [CHECKING]
    assert list(marks(rig, account="Assets:Bank", subtree="true")) == ["Assets:Bank", CHECKING]
    assert list(marks(rig, account="Assets:Bank")) == ["Assets:Bank"]
    assert list(marks(rig, account="Expenses:Food")) == []  # a known account with no check


@pytest.mark.error_code("ACCOUNT_UNKNOWN")
@pytest.mark.parametrize("name", ["Assets:Nope", "assets:bank:checking", "Assets:Ban"])
def test_a_name_the_ledger_does_not_have_is_unknown(tmp_path: Path, name: str) -> None:
    status_code, code, details = refusal(rig_of(tmp_path).request("reconcile.status", account=name))
    assert (status_code, code, details) == (422, ErrorCode.ACCOUNT_UNKNOWN, {"accounts": [name]})


@pytest.mark.error_code("VALIDATION_FAILED")
@pytest.mark.parametrize(
    "params",
    [{"subtree": "true"}, {"as_of": "2026-13-01"}, {"account": ""}, {"limit": 0}, {"other": "x"}],
)
def test_an_input_out_of_its_shape_is_refused(tmp_path: Path, params: dict[str, Any]) -> None:
    assert refusal(rig_of(tmp_path).request("reconcile.status", **params))[1] == ErrorCode.VALIDATION_FAILED


def test_pages_both_ways_in_name_order(tmp_path: Path) -> None:
    rig = rig_of(tmp_path)
    seen: list[str] = []
    cursors: list[str] = []
    params: dict[str, Any] = {"limit": 2}
    while True:
        page = status(rig, **params)
        seen += [a["account"] for a in page["items"]]
        if page["next_cursor"] is None:
            break
        cursors.append(page["next_cursor"])
        params = {"limit": 2, "cursor": page["next_cursor"]}
    assert seen == ["Assets:Bank", CHECKING, "Assets:Broker", "Assets:Cash", "Assets:Old"]
    last = status(rig, limit=2, cursor=cursors[-1])
    back = status(rig, limit=2, cursor=last["prev_cursor"])
    assert [a["account"] for a in back["items"]] == ["Assets:Broker", "Assets:Cash"]
    assert back["prev_cursor"] is not None
    assert status(rig)["prev_cursor"] is None


@pytest.mark.error_code("CURSOR_MISMATCH")
def test_a_cursor_read_with_other_filters_is_a_mismatch(tmp_path: Path) -> None:
    rig = rig_of(tmp_path)
    cursor = status(rig, limit=1, as_of="2026-11-30")["next_cursor"]
    assert status(rig, limit=1, as_of="2026-11-30", cursor=cursor)["items"]  # its near miss: the same filters
    for other in ({"as_of": "2026-11-29"}, {}, {"account": "Assets:Bank", "subtree": "true", "as_of": "2026-11-30"}):
        refused = rig.request("reconcile.status", limit=1, cursor=cursor, **other)
        assert refusal(refused)[1] == ErrorCode.CURSOR_MISMATCH


@pytest.mark.error_code("CURSOR_STALE")
def test_a_cursor_of_another_generation_is_stale(tmp_path: Path) -> None:
    rig = rig_of(tmp_path)
    cursor = status(rig, limit=1)["next_cursor"]
    rig.swap(GEN2)
    assert refusal(rig.request("reconcile.status", limit=1, cursor=cursor))[1] == ErrorCode.CURSOR_STALE


def corrupt(rig: Rig, sql: str) -> None:
    for name in (GEN1, GEN2):
        con = sqlite3.connect(rig.folder / name)
        con.execute(sql)
        con.commit()
        con.close()


@pytest.mark.error_code("MIRROR_UNAVAILABLE")
@pytest.mark.parametrize(
    "sql",
    [
        # a posting dated before an earlier-numbered one: no day cut can be read
        "UPDATE m_postings SET transaction_date = '2026-01-01' WHERE transaction_payee = 'Coffee'"
        " AND transaction_date = '2026-12-02'",
        "UPDATE m_balance_assertions SET passed = 2 WHERE id = 2",
        "UPDATE m_balance_assertions SET diff_number = NULL WHERE id = 6",
        "UPDATE m_balance_assertions SET amount_number = '5E+3' WHERE id = 2",
        "UPDATE m_running_balances SET units = '1e3' WHERE account = 'Assets:Broker'",
        "DELETE FROM m_postings WHERE transaction_payee = 'Coffee'",
    ],
)
def test_a_mirror_not_of_the_builds_shape_is_never_answered(tmp_path: Path, sql: str) -> None:
    rig = rig_of(tmp_path)
    corrupt(rig, sql)
    status_code, code, _ = refusal(rig.request("reconcile.status", as_of="2026-11-30"))
    assert (status_code, code) == (503, ErrorCode.MIRROR_UNAVAILABLE)


def test_a_sound_mirror_is_answered(tmp_path: Path) -> None:
    # the near miss of the test above
    assert len(status(rig_of(tmp_path), as_of="2026-11-30")["items"]) == 5


def test_what_follows_a_check_counts_transactions_from_its_own_day(tmp_path: Path) -> None:
    # A check dated 2026-11-01 confirms the end of 2026-10-31, so a line dated 2026-11-01 follows it; a transfer
    # between two accounts under the checked parent is one transaction (two postings); Beancount's padding (`P` at no
    # parsed transaction's place) is no transaction since (RF-2: the user never wrote it), a transaction the user wrote
    # with the flag `P` is one; the `!` one is pending. A name that only starts alike (`Assets:BankX`) is no
    # sub-account.
    txns = [
        T("2026-10-01", "Opening", "", (P(CHECKING, "100.00"), P("Equity:Opening", "-100.00"))),
        T("2026-11-01", "Shop", "on the check's day", (P(CHECKING, "-1.00"), P("Expenses:Food", "1.00"))),
        T("2026-11-02", None, "transfer", (P(CHECKING, "-10.00"), P(SAVINGS, "10.00"))),
        T(
            "2026-11-03",
            None,
            "(Padding inserted)",
            (P(CHECKING, "2.00"), P("Equity:Adjustments", "-2.00")),
            flag="P",
            key=None,
        ),
        T("2026-11-03", "Written", "flag P", (P(CHECKING, "-0.50"), P("Expenses:Food", "0.50")), flag="P"),
        T("2026-11-04", "Gym", "", (P(CHECKING, "-3.00"), P("Expenses:Food", "3.00")), flag="!"),
        T("2026-11-05", "Other", "", (P("Assets:BankX", "5.00"), P("Equity:Opening", "-5.00"))),
    ]
    checks = [
        check(1, "2026-11-01", "Assets:Bank", "100.00"),
        check(2, "2026-11-01", CHECKING, "100.00"),
        check(3, "2026-11-01", "Assets:BankX", "0"),
    ]
    rig = rig_of(tmp_path, checks, txns)
    found = marks(rig, account="Assets:Bank", subtree="true", as_of="2026-11-30")
    assert list(found) == ["Assets:Bank", CHECKING]
    for name in found:
        (eur,) = found[name]["commodities"]
        assert (eur["transactions_since"], eur["pending_after_through"]) == (4, 1), name


def test_the_last_day_of_the_calendar_reads_every_check(tmp_path: Path) -> None:
    # as_of 9999-12-31 has no next day: every check is read, never an overflow
    assert marks(rig_of(tmp_path), as_of="9999-12-31")[CHECKING]["state"] == "fails"


# -- fix round 1 (S0328: V-1, V-2, V-4, RF-1, RF-8) --------------------------------------------------------------------

BANK_TXNS = [
    T("2026-10-01", "Opening", "", (P(CHECKING, "100.00"), P("Equity:Opening", "-100.00"))),
    T("2026-10-10", "Shop", "", (P(CHECKING, "-10.00"), P("Expenses:Food", "10.00"))),
    T("2026-10-25", "Coffee", "", (P(CHECKING, "-1.00"), P("Expenses:Food", "1.00"))),
]


def test_of_two_passing_checks_the_newest_gives_the_date_and_what_follows(tmp_path: Path) -> None:
    # V-1 (Finance meaning 7: "Reconciled through" is the newest check that agrees): 100.00 agrees at the end of
    # 2026-10-04, 90.00 at the end of 2026-10-19; only the coffee follows the newer one
    checks = [check(1, "2026-10-05", CHECKING, "100.00"), check(2, "2026-10-20", CHECKING, "90.00")]
    (eur,) = marks(rig_of(tmp_path, checks, BANK_TXNS), as_of="2026-10-31")[CHECKING]["commodities"]
    assert (eur["state"], eur["reconciled_through"], eur["through_check"]["amount"]) == (
        "reconciled",
        "2026-10-19",
        "90.00",
    )
    assert (eur["transactions_since"], eur["pending_after_through"]) == (1, 0)


def test_two_checks_on_one_day_the_later_in_the_ledger_is_the_newest(tmp_path: Path) -> None:
    # V-4: same day, same commodity: the load's later check (Beancount's order: the later line) is the one named
    passing = [check(1, "2026-10-20", CHECKING, "90.0"), check(2, "2026-10-20", CHECKING, "90.00")]
    (eur,) = marks(rig_of(tmp_path, passing, BANK_TXNS), as_of="2026-10-31")[CHECKING]["commodities"]
    assert (eur["through_check"]["amount"], eur["through_check"]["target"]["key_digest"]) == ("90.00", "b-2")
    failing = [
        check(1, "2026-10-20", CHECKING, "95.00", passed=False, diff="-5.00"),
        check(2, "2026-10-20", CHECKING, "96.00", passed=False, diff="-6.00"),
    ]
    (eur,) = marks(rig_of(tmp_path / "failing", failing, BANK_TXNS), as_of="2026-10-31")[CHECKING]["commodities"]
    assert (eur["newest_failing"]["off_by"], eur["older_failing"]) == ("-6.00", 1)


def test_two_commodities_checked_on_one_day_one_passing_one_failing(tmp_path: Path) -> None:
    # RF-8 (Assets:Multi): the account fails, each commodity keeps its own state
    txns = [
        T(
            "2026-10-01",
            "multi",
            "",
            (
                P(CHECKING, "100.00"),
                P(CHECKING, "50.00", commodity="USD"),
                P("Equity:Opening", "-100.00"),
                P("Equity:Opening", "-50.00", commodity="USD"),
            ),
        )
    ]
    checks = [
        check(1, "2026-11-01", CHECKING, "100.00"),
        check(2, "2026-11-01", CHECKING, "60.00", commodity="USD", passed=False, diff="-10.00"),
    ]
    mark = marks(rig_of(tmp_path, checks, txns), as_of="2026-11-30")[CHECKING]
    assert mark["state"] == "fails"
    assert [(c["commodity"], c["state"]) for c in mark["commodities"]] == [("EUR", "reconciled"), ("USD", "fails")]


BROKER_VTI = "Assets:Broker:VTI"
BROKER_VOO = "Assets:Broker:VOO"
BROKER_ACCOUNTS = [*ACCOUNTS, account(BROKER_VTI, "Assets"), account(BROKER_VOO, "Assets")]
BROKER_TXNS = [
    T(
        "2026-10-05",
        "buy",
        "",
        (
            P("Assets:Broker", "40.00", commodity="USD"),
            P(BROKER_VTI, "10", commodity="VTI"),
            P("Equity:Opening", "-40.00", commodity="USD"),
            P("Equity:Opening", "-10", commodity="VTI"),
        ),
    ),
    T("2026-10-06", "buy", "", (P(BROKER_VOO, "5", commodity="VOO"), P("Equity:Opening", "-5", commodity="VOO"))),
    T("2026-11-10", "buy", "", (P(BROKER_VTI, "1", commodity="VTI"), P("Equity:Opening", "-1", commodity="VTI"))),
]


def broker(tmp: Path, checks: list[dict[str, Any]], txns: list[T] | None = None) -> dict[str, dict[str, Any]]:
    rig = Rig(
        tmp,
        sorted(BROKER_TXNS if txns is None else txns, key=lambda t: t.date),
        parents=PARENTS,
        extra={"m_accounts": BROKER_ACCOUNTS, "m_balance_assertions": checks},
    )
    return marks(rig, as_of="2026-11-30")


def by_commodity(mark: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {c["commodity"]: c for c in mark["commodities"]}


def test_a_parents_units_checked_on_the_sub_accounts_that_hold_them_are_reconciled(tmp_path: Path) -> None:
    # RF-1 (owner, 2026-12-14: "For RC1, APply Beancount's own subtree rule"): cash checked on the broker, each
    # security on the sub-account that holds it: the broker is ✓, though it has no VTI or VOO check of its own
    checks = [
        check(1, "2026-11-01", "Assets:Broker", "40.00", commodity="USD"),
        check(2, "2026-11-01", BROKER_VTI, "10", commodity="VTI"),
        check(3, "2026-11-01", BROKER_VOO, "5", commodity="VOO"),
    ]
    found = broker(tmp_path, checks)
    mark = found["Assets:Broker"]
    assert mark["state"] == "reconciled"
    vti = by_commodity(mark)["VTI"]
    # S0334 (owner, 2026-12-14, option 3): the VTI check that covers the holder dates the broker's ✓, named with the
    # account it is on, and what follows is that check's (the buy of 2026-11-10)
    assert (vti["state"], vti["reconciled_through"], vti["through_account"], vti["transactions_since"]) == (
        "reconciled",
        "2026-10-31",
        BROKER_VTI,
        1,
    )
    assert vti["through_check"] == {"target": ref(BROKER_VTI, "2026-11-01", "b-2"), "amount": "10", "pad": None}
    assert (vti["failing_below"], vti["unchecked_holders"]) == (0, 0)
    assert found[BROKER_VTI]["state"] == "reconciled"


def test_a_failing_check_on_a_sub_account_fails_the_parent(tmp_path: Path) -> None:
    # RF-1: the VTI account holds 11 at the end of 2026-11-30 and its 2026-12-01 check says 12: ✕ on the broker too
    checks = [
        check(1, "2026-11-01", "Assets:Broker", "40.00", commodity="USD"),
        check(2, "2026-11-01", BROKER_VTI, "10", commodity="VTI"),
        check(3, "2026-12-01", BROKER_VTI, "12", commodity="VTI", passed=False, diff="-1"),
        check(4, "2026-11-01", BROKER_VOO, "5", commodity="VOO"),
    ]
    mark = broker(tmp_path, checks)["Assets:Broker"]
    assert mark["state"] == "fails"
    vti = by_commodity(mark)["VTI"]
    assert (vti["state"], vti["failing_below"], vti["unchecked_holders"], vti["newest_failing"]) == (
        "fails",
        1,
        0,
        None,
    )
    # S0334: a failing state keeps the date rule: the passing check covering the holder dates it
    assert (vti["reconciled_through"], vti["through_account"], vti["transactions_since"]) == (
        "2026-10-31",
        BROKER_VTI,
        1,
    )
    assert by_commodity(mark)["USD"]["state"] == "reconciled"


def test_a_failing_check_below_fails_the_parent_even_where_nothing_is_held(tmp_path: Path) -> None:
    # a check that says 3 VTI on an account that holds none is a difference all the same
    checks = [
        check(1, "2026-11-01", "Assets:Broker", "40.00", commodity="USD"),
        check(2, "2026-11-01", BROKER_VTI, "10", commodity="VTI"),
        check(3, "2026-11-01", BROKER_VOO, "5", commodity="VOO"),
        check(4, "2026-11-01", BROKER_VOO, "3", commodity="VTI", passed=False, diff="-3"),
    ]
    vti = by_commodity(broker(tmp_path, checks)["Assets:Broker"])["VTI"]
    assert (vti["state"], vti["failing_below"]) == ("fails", 1)
    # S0334: the VOO account has a check in VTI, so it counts, and no passing VTI check covers it: no date
    assert (vti["reconciled_through"], vti["through_account"], vti["through_check"], vti["transactions_since"]) == (
        None,
        None,
        None,
        None,
    )


def test_a_holder_with_no_check_on_itself_or_above_it_leaves_the_parent_not_reconciled(tmp_path: Path) -> None:
    # RF-1: VOO is checked below, VTI is held below with no check on the VTI account nor on the broker: ○
    checks = [
        check(1, "2026-11-01", "Assets:Broker", "40.00", commodity="USD"),
        check(2, "2026-11-01", BROKER_VOO, "5", commodity="VOO"),
    ]
    mark = broker(tmp_path, checks)["Assets:Broker"]
    assert mark["state"] == "not_reconciled"
    states = {c: (m["state"], m["unchecked_holders"]) for c, m in by_commodity(mark).items()}
    assert states == {"USD": ("reconciled", 0), "VOO": ("reconciled", 0), "VTI": ("never_checked", 1)}
    # S0334: a part never checked gives no date; VOO is dated by its own account's check
    dates = {c: (m["reconciled_through"], m["through_account"]) for c, m in by_commodity(mark).items()}
    assert dates == {
        "USD": ("2026-10-31", "Assets:Broker"),
        "VOO": ("2026-10-31", BROKER_VOO),
        "VTI": (None, None),
    }


def test_a_check_on_the_parent_covers_every_holder_below_it(tmp_path: Path) -> None:
    # the near miss of the test above: the broker's own VTI check covers the VTI account (Beancount sums the subtree)
    checks = [
        check(1, "2026-11-01", "Assets:Broker", "40.00", commodity="USD"),
        check(2, "2026-11-01", "Assets:Broker", "10", commodity="VTI"),
        check(3, "2026-11-01", BROKER_VOO, "5", commodity="VOO"),
    ]
    mark = broker(tmp_path, checks)["Assets:Broker"]
    assert mark["state"] == "reconciled"
    vti = by_commodity(mark)["VTI"]
    assert (vti["reconciled_through"], vti["transactions_since"], vti["unchecked_holders"]) == ("2026-10-31", 1, 0)
    assert vti["through_account"] == "Assets:Broker"


def test_holders_are_each_account_with_its_own_amount_not_the_parents_sum(tmp_path: Path) -> None:
    # two sub-accounts holding +5 and -5 VTI sum to 0 on the broker, yet each holds VTI with no check: ○
    txns = [
        T(
            "2026-10-05",
            "move",
            "",
            (P(BROKER_VTI, "5", commodity="VTI"), P(BROKER_VOO, "-5", commodity="VTI")),
        )
    ]
    checks = [check(1, "2026-11-01", "Assets:Broker", "0.00", commodity="USD")]
    vti = by_commodity(broker(tmp_path, checks, txns)["Assets:Broker"])["VTI"]
    assert (vti["state"], vti["unchecked_holders"]) == ("never_checked", 2)


def test_a_check_on_an_account_no_open_names_is_neither_listed_nor_asked(tmp_path: Path) -> None:
    # V-2: Beancount keeps a `balance` on an undeclared account (it reports the account unknown); the Accounts page has
    # no row for it, so reconcile.status lists it nowhere and answers its name as every other read does
    checks = [*CHECKS, check(9, "2026-11-01", "Assets:Ghost", "0")]
    rig = rig_of(tmp_path, checks)
    assert "Assets:Ghost" not in marks(rig)
    assert refusal(rig.request("reconcile.status", account="Assets:Ghost"))[1] == ErrorCode.ACCOUNT_UNKNOWN
    # its near miss: an undeclared parent of a declared account is a name of the ledger, listed with its check
    parent = [*CHECKS, check(9, "2026-11-01", "Assets", "5100.00")]
    assert "Assets" in marks(rig_of(tmp_path / "p", parent))


def test_a_holder_two_levels_down_is_its_own_holder_not_its_grandparents(tmp_path: Path) -> None:
    # S0328 verifier r2 V2-1: an account's own amount is its sum less its DIRECT sub-accounts' sums. Top holds 0 VTI
    # of its own, Mid 0, Leaf 7; only Leaf holds VTI and its own check covers it, so Top is reconciled (subtracting
    # every account below, not only the direct ones, would give Top -7 VTI of its own: ○)
    leaf, mid, top = "Assets:Top:Mid:Leaf", "Assets:Top:Mid", "Assets:Top"
    rig = Rig(
        tmp_path,
        [T("2026-10-05", "buy", "", (P(leaf, "7", commodity="VTI"), P("Equity:Opening", "-7", commodity="VTI")))],
        parents=[*PARENTS, (top, "Assets"), (mid, "Assets")],
        extra={
            "m_accounts": [*ACCOUNTS, account(leaf, "Assets")],
            "m_balance_assertions": [
                check(1, "2026-11-01", top, "0.00"),
                check(2, "2026-11-01", leaf, "7", commodity="VTI"),
            ],
        },
    )
    vti = by_commodity(marks(rig, as_of="2026-11-30")[top])["VTI"]
    assert (vti["state"], vti["unchecked_holders"]) == ("reconciled", 0)


def test_a_transaction_at_no_parsed_place_without_the_padding_flag_counts(tmp_path: Path) -> None:
    # S0328 verifier r2 V2-2: RF-2 leaves out only Beancount's padding (flag P at no parsed place); a plugin's
    # transaction (no parsed place, flag *) is still a transaction since
    txns = [
        T("2026-10-01", "Opening", "", (P(CHECKING, "100.00"), P("Equity:Opening", "-100.00"))),
        T("2026-11-03", "Plugin", "made by a plugin", (P(CHECKING, "-1.00"), P("Expenses:Food", "1.00")), key=None),
    ]
    rig = Rig(
        tmp_path,
        txns,
        parents=PARENTS,
        extra={"m_accounts": ACCOUNTS, "m_balance_assertions": [check(1, "2026-11-01", CHECKING, "100.00")]},
    )
    (eur,) = marks(rig, as_of="2026-11-30")[CHECKING]["commodities"]
    assert eur["transactions_since"] == 1


# -- S0334 (BL-0603): which check dates a commodity covered below the account ---------------------------------------
# Owner, 2026-12-14 (option 3 of the inbox note, "I am tending to accept all ten as recommended", then "Yes, A."):
# "reconciled through" is the oldest, over the accounts (the listed one or below it) that hold the commodity or have a
# check in it, of the newest passing check on that account or on an account above it up to the listed one;
# `through_account` names the account that check is on, and what follows is that check's own.

BROKER = "Assets:Broker"
JOINT, ALICE, BOB = "Assets:Broker:Joint", "Assets:Broker:Joint:Alice", "Assets:Broker:Joint:Bob"
SOLD_A, SOLD_OLD = "Assets:Broker:A", "Assets:Broker:Old"


def vti_buy(day: str, name: str, units: str) -> T:
    return T(
        day, "trade", "", (P(name, units, commodity="VTI"), P("Equity:Opening", f"{-int(units)}", commodity="VTI"))
    )


def cash(day: str = "2020-06-01") -> T:
    return T(day, "cash", "", (P(BROKER, "40.00", commodity="USD"), P("Equity:Opening", "-40.00", commodity="USD")))


def tree(
    tmp: Path, names: list[str], txns: list[T], checks: list[dict[str, Any]], **params: Any
) -> dict[str, dict[str, Any]]:
    rig = Rig(
        tmp,
        sorted(txns, key=lambda t: t.date),
        parents=PARENTS,
        extra={"m_accounts": [*ACCOUNTS, *(account(n, "Assets") for n in names)], "m_balance_assertions": checks},
    )
    return marks(rig, **params)


JOINT_TXNS = [
    cash(),
    vti_buy("2020-12-15", ALICE, "6"),
    vti_buy("2022-03-01", ALICE, "1"),
    vti_buy("2023-03-01", ALICE, "-1"),
    vti_buy("2024-05-01", BOB, "4"),
]
JOINT_CHECKS = [
    check(1, "2026-11-01", BROKER, "40.00", commodity="USD"),
    check(2, "2021-01-01", ALICE, "6", commodity="VTI"),
    check(3, "2026-12-01", JOINT, "10", commodity="VTI"),
]


def test_an_account_covered_by_two_checks_is_dated_by_the_newer(tmp_path: Path) -> None:
    # the inbox note's question 1: Alice is covered by her own 2021 check and by Joint's of 2026-12-01; Joint's
    # confirms the 10 VTI that make all of the broker's VTI, so the broker reads through 2026-11-30 on Joint, 0 since
    # (must-not-pass: the nearest check, Alice's, would read through 2020-12-31 on Alice with 2 since)
    found = tree(tmp_path, [JOINT, ALICE, BOB], JOINT_TXNS, JOINT_CHECKS, as_of="2026-11-30")
    vti = by_commodity(found[BROKER])["VTI"]
    assert (vti["state"], vti["reconciled_through"], vti["through_account"], vti["transactions_since"]) == (
        "reconciled",
        "2026-11-30",
        JOINT,
        0,
    )
    assert vti["through_check"] == {"target": ref(JOINT, "2026-12-01", "b-3"), "amount": "10", "pad": None}
    # Alice's own row keeps her own old date and what followed it (a check above her is not hers)
    alice = by_commodity(found[ALICE])["VTI"]
    assert (alice["reconciled_through"], alice["through_account"], alice["transactions_since"]) == (
        "2020-12-31",
        ALICE,
        2,
    )


def test_a_check_after_the_cut_dates_nothing(tmp_path: Path) -> None:
    # as_of 2026-11-29 ignores Joint's check of 2026-12-01: Bob is then covered by nothing, so no date
    vti = by_commodity(tree(tmp_path, [JOINT, ALICE, BOB], JOINT_TXNS, JOINT_CHECKS, as_of="2026-11-29")[BROKER])
    assert (vti["VTI"]["state"], vti["VTI"]["reconciled_through"], vti["VTI"]["through_account"]) == (
        "never_checked",
        None,
        None,
    )


SOLD_TXNS = [
    cash(),
    vti_buy("2020-12-01", SOLD_OLD, "5"),
    vti_buy("2022-02-01", SOLD_OLD, "-5"),
    vti_buy("2025-01-10", SOLD_A, "4"),
    vti_buy("2025-06-10", SOLD_A, "6"),
]
SOLD_CHECKS = [
    check(1, "2026-11-01", BROKER, "40.00", commodity="USD"),
    check(2, "2026-12-01", SOLD_A, "10", commodity="VTI"),
    check(3, "2021-01-01", SOLD_OLD, "5", commodity="VTI"),
]


def test_a_sold_out_account_with_a_check_counts_and_what_follows_is_its_checks(tmp_path: Path) -> None:
    # the inbox note's question 2: Old holds none now; its 2021 check is the oldest part, so the broker reads through
    # 2020-12-31 on Old with 1 transaction since (the 2022 sale; must-not-pass: Old ignored would read through
    # 2026-11-30 on A; counting on the broker instead of Old would also count A's two buys: 3)
    found = tree(tmp_path, [SOLD_A, SOLD_OLD], SOLD_TXNS, SOLD_CHECKS, as_of="2026-11-30")
    vti = by_commodity(found[BROKER])["VTI"]
    assert (vti["state"], vti["reconciled_through"], vti["through_account"], vti["transactions_since"]) == (
        "reconciled",
        "2020-12-31",
        SOLD_OLD,
        1,
    )
    assert vti["through_check"]["target"] == ref(SOLD_OLD, "2021-01-01", "b-3")


def test_a_zero_check_on_the_sold_out_account_brings_the_date_forward_up_to_the_cut(tmp_path: Path) -> None:
    # one zero check on Old of 2026-12-01 (and A checked on 2026-11-01 too): A and Old are both through 2026-11-30,
    # and the tie names the account first in name order (A); read at 2026-11-29 both 2026-12-01 checks are after the
    # cut, so A's 2026-11-01 and Old's 2021 checks count, and Old's dates the broker again
    checks = [
        *SOLD_CHECKS,
        check(4, "2026-12-01", SOLD_OLD, "0", commodity="VTI"),
        check(5, "2026-11-01", SOLD_A, "10", commodity="VTI"),
    ]
    now = by_commodity(tree(tmp_path, [SOLD_A, SOLD_OLD], SOLD_TXNS, checks, as_of="2026-11-30")[BROKER])["VTI"]
    assert (now["reconciled_through"], now["through_account"], now["transactions_since"]) == ("2026-11-30", SOLD_A, 0)
    assert now["through_check"]["target"] == ref(SOLD_A, "2026-12-01", "b-2")
    found = tree(tmp_path / "b", [SOLD_A, SOLD_OLD], SOLD_TXNS, checks, as_of="2026-11-29")
    before = by_commodity(found[BROKER])["VTI"]
    assert (before["reconciled_through"], before["through_account"], before["transactions_since"]) == (
        "2020-12-31",
        SOLD_OLD,
        1,
    )


def test_a_stale_check_below_reads_old_with_every_buy_since(tmp_path: Path) -> None:
    # BL-0603's case: the broker's ✓ on VTI rests on a 2020-12-31 check below it with 12 buys since: it says so
    stale = "Assets:Broker:Stale"
    txns = [cash(), vti_buy("2020-12-01", stale, "1")] + [vti_buy(f"2021-{m:02d}-15", stale, "1") for m in range(1, 13)]
    checks = [
        check(1, "2026-11-01", BROKER, "40.00", commodity="USD"),
        check(2, "2021-01-01", stale, "1", commodity="VTI"),
    ]
    vti = by_commodity(tree(tmp_path, [stale], txns, checks, as_of="2026-11-30")[BROKER])["VTI"]
    assert (vti["state"], vti["reconciled_through"], vti["through_account"], vti["transactions_since"]) == (
        "reconciled",
        "2020-12-31",
        stale,
        12,
    )


TOP, MID, LEAF, SIDE = "Assets:Top", "Assets:Top:Mid", "Assets:Top:Mid:Leaf", "Assets:Top:Side"


def three_levels(tmp: Path, checks: list[dict[str, Any]], **params: Any) -> dict[str, dict[str, Any]]:
    txns = [
        T("2026-01-01", "cash", "", (P(TOP, "10.00"), P("Equity:Opening", "-10.00"))),
        T("2026-01-01", "cash", "", (P(MID, "5.00"), P("Equity:Opening", "-5.00"))),
        vti_buy("2026-02-01", LEAF, "3"),
        vti_buy("2026-02-02", SIDE, "2"),
        vti_buy("2026-07-01", LEAF, "1"),
        vti_buy("2026-08-01", SIDE, "1"),
    ]
    return tree(tmp, [TOP, MID, LEAF, SIDE], txns, checks, as_of="2026-11-30", **params)


def test_three_levels_the_oldest_part_dates_the_top(tmp_path: Path) -> None:
    # Leaf is covered by Mid's check (06-01) and its own newer one (09-01): the newer, 09-01; Mid by its own (06-01);
    # Side by its own (05-01): the oldest of the three parts is Side's (must-not-pass: the newest part, Leaf's)
    checks = [
        check(1, "2026-11-01", TOP, "10.00"),
        check(2, "2026-11-01", MID, "5.00"),
        check(3, "2026-06-01", MID, "3", commodity="VTI"),
        check(4, "2026-09-01", LEAF, "4", commodity="VTI"),
        check(5, "2026-05-01", SIDE, "2", commodity="VTI"),
    ]
    found = three_levels(tmp_path, checks)
    top = by_commodity(found[TOP])["VTI"]
    assert (top["reconciled_through"], top["through_account"], top["transactions_since"]) == ("2026-04-30", SIDE, 1)
    # Mid's own VTI check dates Mid (nothing below it is older than what covers it there); Leaf's buy of 2026-07-01
    # follows Mid's check but Leaf's own check of 2026-09-01 confirms it, so nothing is unconfirmed since (S0334 fix
    # round 2, RT-1/RT-4; must-not-pass: 1, every line after Mid's check)
    mid = by_commodity(found[MID])["VTI"]
    assert (mid["reconciled_through"], mid["through_account"], mid["transactions_since"]) == ("2026-05-31", MID, 0)


def test_the_walk_up_stops_at_the_listed_account(tmp_path: Path) -> None:
    # Top's own VTI check (10-01) covers Leaf on Top's row only: on Mid's row (EUR checked, no VTI check of its own),
    # Leaf is dated by its own check (03-01), never by the check above Mid
    checks = [
        check(1, "2026-11-01", TOP, "10.00"),
        check(2, "2026-10-01", TOP, "7", commodity="VTI"),
        check(3, "2026-11-01", MID, "5.00"),
        check(4, "2026-03-01", LEAF, "3", commodity="VTI"),
    ]
    found = three_levels(tmp_path, checks)
    mid = by_commodity(found[MID])["VTI"]
    assert (mid["reconciled_through"], mid["through_account"], mid["transactions_since"]) == ("2026-02-28", LEAF, 1)
    top = by_commodity(found[TOP])["VTI"]
    assert (top["reconciled_through"], top["through_account"], top["transactions_since"]) == ("2026-09-30", TOP, 0)


def test_one_part_never_checked_gives_no_date_though_another_is_checked(tmp_path: Path) -> None:
    # Leaf's VTI is checked, Side's is not: ○, and no date (must-not-pass: the oldest of the checked parts only)
    checks = [
        check(1, "2026-11-01", TOP, "10.00"),
        check(2, "2026-09-01", LEAF, "4", commodity="VTI"),
    ]
    top = by_commodity(three_levels(tmp_path, checks)[TOP])["VTI"]
    assert (top["state"], top["unchecked_holders"], top["reconciled_through"], top["through_account"]) == (
        "never_checked",
        1,
        None,
        None,
    )
    assert (top["through_check"], top["transactions_since"], top["pending_after_through"]) == (None, None, None)


def test_an_own_check_dates_its_account_even_when_a_check_below_shares_its_day(tmp_path: Path) -> None:
    # an account with a passing check of its own is dated by it, as before S0334: here Top's own VTI check and Side's
    # share 2026-06-01, the tie names Top (first in name order); since counts Side's buy of 2026-08-01 only, Leaf's of
    # 2026-07-01 being confirmed by Leaf's own check of 2026-09-01 (S0334 fix round 2, RT-1/RT-4; must-not-pass: 2)
    checks = [
        check(1, "2026-11-01", TOP, "10.00"),
        check(2, "2026-06-01", TOP, "5", commodity="VTI"),
        check(3, "2026-06-01", SIDE, "2", commodity="VTI"),
        check(4, "2026-09-01", LEAF, "4", commodity="VTI"),
    ]
    top = by_commodity(three_levels(tmp_path, checks)[TOP])["VTI"]
    assert (top["reconciled_through"], top["through_account"], top["transactions_since"]) == ("2026-05-31", TOP, 1)
    assert top["through_check"]["target"] == ref(TOP, "2026-06-01", "b-2")


def test_a_checked_account_that_never_held_anything_is_covered_from_above(tmp_path: Path) -> None:
    # an account below with checks but no posting ever (no running balance): the broker's own VTI check still covers
    # it, so the broker keeps its own date though Empty's zero check is older and Bad's check only fails
    empty, bad = "Assets:Broker:Empty", "Assets:Broker:Bad"
    txns = [cash(), vti_buy("2025-01-10", SOLD_A, "10")]
    checks = [
        check(1, "2026-11-01", BROKER, "40.00", commodity="USD"),
        check(2, "2026-11-01", BROKER, "10", commodity="VTI"),
        check(3, "2025-01-01", empty, "0", commodity="VTI"),
        check(4, "2025-01-01", bad, "3", commodity="VTI", passed=False, diff="-3"),
    ]
    vti = by_commodity(tree(tmp_path, [SOLD_A, empty, bad], txns, checks, as_of="2026-11-30")[BROKER])["VTI"]
    assert (vti["state"], vti["failing_below"], vti["reconciled_through"], vti["through_account"]) == (
        "fails",
        1,
        "2026-10-31",
        BROKER,
    )


def own_newest(checks: list[dict[str, Any]], name: str, commodity: str, cut: str | None) -> dict[str, Any] | None:
    mine = [
        c
        for c in checks
        if c["account"] == name
        and c["amount_currency"] == commodity
        and c["passed"] == 1
        and (cut is None or c["date"] <= cut)
    ]
    return max(mine, key=lambda c: (c["date"], c["id"]), default=None)


def test_every_own_passing_check_still_dates_its_own_account(tmp_path: Path) -> None:
    # the rule's claim (S0334): where an account has a passing check of its own in a commodity, its date, check, account
    # are that check's, as S0328 served, over every listed account and commodity of the suite's trees
    cases = [
        (
            tree(tmp_path / "j", [JOINT, ALICE, BOB], JOINT_TXNS, JOINT_CHECKS, as_of="2026-11-30"),
            JOINT_CHECKS,
            "2026-12-01",
        ),
        (
            tree(tmp_path / "s", [SOLD_A, SOLD_OLD], SOLD_TXNS, SOLD_CHECKS, as_of="2026-11-30"),
            SOLD_CHECKS,
            "2026-12-01",
        ),
        (marks(rig_of(tmp_path / "w"), as_of="2026-11-30"), CHECKS, "2026-12-01"),
        (marks(rig_of(tmp_path / "a")), CHECKS, None),
    ]
    seen = 0
    for found, checks, cut in cases:
        for name, mark in found.items():
            for c in mark["commodities"]:
                own = own_newest(checks, name, c["commodity"], cut)
                if own is None:
                    continue
                seen += 1
                day = dt.date.fromisoformat(own["date"]) - dt.timedelta(days=1)
                assert (c["reconciled_through"], c["through_account"]) == (day.isoformat(), name)
                assert c["through_check"]["target"] == ref(name, own["date"], own["key_digest"])
    assert seen == 16  # 3 in Joint's tree, 3 in the sold-out one, 5 each in the worked example's two reads


TYPO = "Assets:Broker:Typo"  # a name no `open` declares (Beancount keeps its lines and reports the account unknown)


def test_unopened_sub_account_check_is_not_a_part(tmp_path: Path) -> None:
    # S0334 verifier r1 V1-1 (must-not-pass): a check on an account no `open` names is listed nowhere (B.2, S0328 V-2),
    # so it makes no part: a stray passing zero check of 2020 on Typo must not date the broker's VTI at 2020-01-31 on
    # Typo, an account reconcile.status answers ACCOUNT_UNKNOWN for; A's 2026-12-01 check dates it
    txns = [cash(), vti_buy("2025-01-10", SOLD_A, "10")]
    checks = [
        check(1, "2026-11-01", BROKER, "40.00", commodity="USD"),
        check(2, "2026-12-01", SOLD_A, "10", commodity="VTI"),
        check(3, "2020-02-01", TYPO, "0", commodity="VTI"),
    ]
    vti = by_commodity(tree(tmp_path, [SOLD_A], txns, checks, as_of="2026-11-30")[BROKER])["VTI"]
    assert (vti["state"], vti["reconciled_through"], vti["through_account"], vti["transactions_since"]) == (
        "reconciled",
        "2026-11-30",
        SOLD_A,
        0,
    )


def test_an_unopened_sub_account_that_holds_is_still_a_part(tmp_path: Path) -> None:
    # S0334 fix round 1: lines on an account no `open` names are in the broker's VTI all the same (Beancount sums a
    # parent's check by name), so such an account that holds VTI is a part, as `unchecked_holders` counts it: with no
    # check over it, no date (never a date on a commodity read never_checked); with a passing check of its own, that
    # check covers it and dates the broker when it is the oldest part (never a ✓ without its date, RF-7)
    txns = [cash(), vti_buy("2020-12-01", TYPO, "3"), vti_buy("2025-01-10", SOLD_A, "10")]
    checks = [
        check(1, "2026-11-01", BROKER, "40.00", commodity="USD"),
        check(2, "2026-12-01", SOLD_A, "10", commodity="VTI"),
    ]
    vti = by_commodity(tree(tmp_path / "bare", [SOLD_A], txns, checks, as_of="2026-11-30")[BROKER])["VTI"]
    assert (vti["state"], vti["unchecked_holders"], vti["reconciled_through"], vti["through_account"]) == (
        "never_checked",
        1,
        None,
        None,
    )
    checked = [*checks, check(3, "2021-01-01", TYPO, "3", commodity="VTI")]
    vti = by_commodity(tree(tmp_path / "checked", [SOLD_A], txns, checked, as_of="2026-11-30")[BROKER])["VTI"]
    assert (vti["state"], vti["reconciled_through"], vti["through_account"], vti["transactions_since"]) == (
        "reconciled",
        "2020-12-31",
        TYPO,
        0,
    )


def test_two_passing_checks_one_day_one_account_names_the_later_line(tmp_path: Path) -> None:
    # S0334 verifier r1 V1-2 (must-not-pass: the earlier line of the two): a sub-account's covering check is picked as
    # an account's own checks are ordered (B.2: "date, then the load's order"), so the parent and the account's own
    # mark name the same line, the later one
    txns = [cash(), vti_buy("2025-01-10", SOLD_A, "10")]
    checks = [
        check(1, "2026-11-01", BROKER, "40.00", commodity="USD"),
        check(2, "2026-12-01", SOLD_A, "10", commodity="VTI"),
        check(3, "2026-12-01", SOLD_A, "10.0", commodity="VTI"),
    ]
    found = tree(tmp_path, [SOLD_A], txns, checks, as_of="2026-11-30")
    parent = by_commodity(found[BROKER])["VTI"]["through_check"]
    own = by_commodity(found[SOLD_A])["VTI"]["through_check"]
    assert parent == own == {"target": ref(SOLD_A, "2026-12-01", "b-3"), "amount": "10.0", "pad": None}


def test_a_padded_covering_check_below_names_its_pad(tmp_path: Path) -> None:
    # S0334 verifier r1 V1-2, MR5-1: a padded check counts and its detail always shows the pad; when it dates the
    # parent, the parent's detail names the same pad
    txns = [cash(), vti_buy("2020-12-01", SOLD_OLD, "5"), vti_buy("2025-01-10", SOLD_A, "10")]
    checks = [
        check(1, "2026-11-01", BROKER, "40.00", commodity="USD"),
        check(2, "2026-12-01", SOLD_A, "10", commodity="VTI"),
        check(3, "2021-01-01", SOLD_OLD, "5", commodity="VTI", pad=("2020-12-20", "Equity:Adjustments")),
    ]
    found = tree(tmp_path, [SOLD_A, SOLD_OLD], txns, checks, as_of="2026-11-30")
    parent = by_commodity(found[BROKER])["VTI"]
    own = by_commodity(found[SOLD_OLD])["VTI"]
    assert (parent["reconciled_through"], parent["through_account"]) == ("2020-12-31", SOLD_OLD)
    assert parent["through_check"] == own["through_check"]
    assert parent["through_check"]["pad"] is not None
    assert parent["through_check"]["pad"]["source"] == "Equity:Adjustments"


def test_a_failing_only_check_on_an_unopened_account_with_no_lines_makes_no_part(tmp_path: Path) -> None:
    # S0334 verifier r2 V2-2 (kills "only a passing check on an unopened account is left out"): a check that only fails
    # on a name no `open` declares, with no line there, makes no part either; `failing_below` still counts it (S0328
    # V2-5), so the broker reads ✕ and keeps A's date
    txns = [cash(), vti_buy("2025-01-10", SOLD_A, "10")]
    checks = [
        check(1, "2026-11-01", BROKER, "40.00", commodity="USD"),
        check(2, "2026-12-01", SOLD_A, "10", commodity="VTI"),
        check(3, "2021-01-01", TYPO, "5", commodity="VTI", passed=False, diff="-5"),
    ]
    vti = by_commodity(tree(tmp_path, [SOLD_A], txns, checks, as_of="2026-11-30")[BROKER])["VTI"]
    assert (vti["state"], vti["failing_below"], vti["reconciled_through"], vti["through_account"]) == (
        "fails",
        1,
        "2026-11-30",
        SOLD_A,
    )


# -- S0334 fix round 2: the finance red team's RT-1, RT-2, RT-3 and the verifier's V2-1 (owner, 2026-12-14: "Apply the
# fixes.") -------------------------------------------------------------------------------------------------------------
# "Transactions since" counts what no check has confirmed: a transaction with a line in the commodity, on an account of
# the subtree, dated after the reconciled-through day and on or after that account's own covering check. A part is also
# any account with a line in the commodity after the date (RT-2). An account emptied before its zero check, with no line
# after it, no longer holds the date back (RT-3). A check on an account no `open` names counts when that account has
# lines in the commodity (V2-1).

X, Y, OLD2 = "Assets:Broker:X", "Assets:Broker:Y", "Assets:Broker:Old2"


def vti_move(day: str, source: str, target: str, units: str) -> T:
    return T(day, "move", "", (P(source, f"-{units}", commodity="VTI"), P(target, units, commodity="VTI")))


def test_transactions_since_count_every_parts_lines_that_no_check_has_confirmed(tmp_path: Path) -> None:
    # RT-1 (must-not-pass: counting only on the account the dating check is on, X: 1, or 0 without the move): X's check
    # of 2026-06-01 dates the broker (Y's of 2026-12-01 is newer), and Y moved three times after its own check, one of
    # them pending; the move from Y to X is one transaction, counted once. Y's buy of 2026-11-30, the day's last line,
    # is confirmed by Y's check (must-not-pass: counted)
    txns = [
        cash(),
        vti_buy("2026-05-01", X, "10"),
        vti_buy("2026-05-01", Y, "5"),
        T("2026-11-30", "trade", "", (P("Equity:Opening", "-1", commodity="VTI"), P(Y, "1", commodity="VTI"))),
        vti_buy("2026-12-05", Y, "3"),
        T(
            "2026-12-06",
            "trade",
            "",
            (P(Y, "2", commodity="VTI"), P("Equity:Opening", "-2", commodity="VTI")),
            flag="!",
        ),
        vti_buy("2026-12-07", Y, "-4"),
        vti_move("2026-12-08", Y, X, "1"),
    ]
    checks = [
        check(1, "2026-11-01", BROKER, "40.00", commodity="USD"),
        check(2, "2026-06-01", X, "10", commodity="VTI"),
        check(3, "2026-12-01", Y, "6", commodity="VTI"),
    ]
    found = tree(tmp_path, [X, Y], txns, checks, as_of="2026-12-13")
    vti = by_commodity(found[BROKER])["VTI"]
    assert (vti["state"], vti["reconciled_through"], vti["through_account"]) == ("reconciled", "2026-05-31", X)
    assert (vti["transactions_since"], vti["pending_after_through"]) == (4, 1)
    # each sub-account's own row counts what follows its own check, as before
    own = {name: by_commodity(found[name])["VTI"] for name in (X, Y)}
    assert {
        n: (m["reconciled_through"], m["transactions_since"], m["pending_after_through"]) for n, m in own.items()
    } == {
        X: ("2026-05-31", 1, 0),
        Y: ("2026-11-30", 4, 1),
    }


def test_an_account_that_moved_the_commodity_after_the_date_with_no_check_leaves_no_date(tmp_path: Path) -> None:
    # RT-2 (must-not-pass: Old2 sold its 5 VTI after X's check, a sale no check confirms, and the broker read ✓
    # through 2026-11-30): an account with a line in the commodity after the date is a part; with no check over it, ○
    # and no date, as it read while it still held them
    # X:Z bought and sold one after X's check, which covers it: a line after the date too, but checked, so not counted
    # among the unchecked (must-not-pass: 2)
    z = f"{X}:Z"
    txns = [
        cash(),
        vti_buy("2020-05-01", X, "10"),
        vti_buy("2020-05-01", OLD2, "5"),
        vti_buy("2026-12-05", OLD2, "-5"),
        vti_buy("2026-12-06", z, "1"),
        vti_buy("2026-12-07", z, "-1"),
    ]
    checks = [
        check(1, "2026-11-01", BROKER, "40.00", commodity="USD"),
        check(2, "2026-12-01", X, "10", commodity="VTI"),
    ]
    for as_of in ("2026-11-30", "2026-12-13"):
        vti = by_commodity(tree(tmp_path / as_of, [X, OLD2, z], txns, checks, as_of=as_of)[BROKER])["VTI"]
        assert (vti["state"], vti["unchecked_holders"], vti["reconciled_through"], vti["through_account"]) == (
            "never_checked",
            1,
            None,
            None,
        ), as_of
        assert (vti["through_check"], vti["transactions_since"]) == (None, None)
    # the same with the units moved into a checked account (Y, checked after X): Old2's line is still unconfirmed
    moved = [cash(), vti_buy("2020-05-01", X, "10"), vti_buy("2020-05-01", Y, "10"), vti_buy("2020-05-01", OLD2, "5")]
    moved.append(vti_move("2026-12-05", OLD2, Y, "5"))
    checks = [
        check(1, "2026-11-01", BROKER, "40.00", commodity="USD"),
        check(2, "2026-06-01", X, "10", commodity="VTI"),
        check(3, "2026-12-01", Y, "10", commodity="VTI"),
    ]
    vti = by_commodity(tree(tmp_path / "moved", [X, Y, OLD2], moved, checks, as_of="2026-12-13")[BROKER])["VTI"]
    assert (vti["state"], vti["unchecked_holders"], vti["reconciled_through"]) == ("never_checked", 1, None)


def test_an_unchecked_account_emptied_before_the_date_is_no_part(tmp_path: Path) -> None:
    # RT-2's near miss (option 3 as the owner picked it: a sold-out account counts by its check): Old2 never checked
    # and emptied on 2026-11-15, before the day X's check confirms, holds nothing back
    txns = [cash(), vti_buy("2020-05-01", X, "10"), vti_buy("2020-05-01", OLD2, "5"), vti_buy("2026-11-15", OLD2, "-5")]
    checks = [
        check(1, "2026-11-01", BROKER, "40.00", commodity="USD"),
        check(2, "2026-12-01", X, "10", commodity="VTI"),
    ]
    vti = by_commodity(tree(tmp_path, [X, OLD2], txns, checks, as_of="2026-12-13")[BROKER])["VTI"]
    assert (vti["state"], vti["unchecked_holders"], vti["reconciled_through"], vti["through_account"]) == (
        "reconciled",
        0,
        "2026-11-30",
        X,
    )
    assert vti["transactions_since"] == 0


CLOSED_TXNS = [
    cash(),
    vti_buy("2020-12-01", SOLD_OLD, "5"),
    vti_buy("2021-06-01", SOLD_A, "10"),
    # the sale's line on Old is the last of its day (the zero check of the next day follows it)
    T("2022-02-01", "trade", "", (P("Equity:Opening", "5", commodity="VTI"), P(SOLD_OLD, "-5", commodity="VTI"))),
]
CLOSED_CHECKS = [
    check(1, "2026-11-01", BROKER, "40.00", commodity="USD"),
    check(2, "2021-01-01", SOLD_OLD, "5", commodity="VTI"),
    check(3, "2022-02-02", SOLD_OLD, "0", commodity="VTI"),
    check(4, "2026-12-01", SOLD_A, "10", commodity="VTI"),
]


def test_an_empty_account_whose_zero_check_follows_its_last_line_no_longer_holds_the_date(tmp_path: Path) -> None:
    # RT-3 (must-not-pass: the broker read "through 2022-02-01 on Old" for ever, Old being closed and hidden): Old's
    # zero check of 2022-02-02 follows its sale, so nothing on it is unconfirmed; A's check dates the broker
    found = tree(tmp_path, [SOLD_A, SOLD_OLD], CLOSED_TXNS, CLOSED_CHECKS, as_of="2026-11-30")
    vti = by_commodity(found[BROKER])["VTI"]
    assert (vti["state"], vti["reconciled_through"], vti["through_account"], vti["transactions_since"]) == (
        "reconciled",
        "2026-11-30",
        SOLD_A,
        0,
    )
    # Old's own row keeps its own zero check (an account's own check always dates it)
    old = by_commodity(found[SOLD_OLD])["VTI"]
    assert (old["reconciled_through"], old["through_account"]) == ("2022-02-01", SOLD_OLD)


def test_a_line_after_the_zero_check_keeps_the_account_a_part(tmp_path: Path) -> None:
    # RT-3's near miss: a buy and a sale on Old after its zero check: unconfirmed, so Old's zero check dates the broker
    # with the two since
    txns = [*CLOSED_TXNS, vti_buy("2023-03-01", SOLD_OLD, "1"), vti_buy("2023-04-01", SOLD_OLD, "-1")]
    vti = by_commodity(tree(tmp_path, [SOLD_A, SOLD_OLD], txns, CLOSED_CHECKS, as_of="2026-11-30")[BROKER])["VTI"]
    assert (vti["reconciled_through"], vti["through_account"], vti["transactions_since"]) == (
        "2022-02-01",
        SOLD_OLD,
        2,
    )


def test_a_settled_account_dates_the_commodity_when_nothing_else_does(tmp_path: Path) -> None:
    # RT-3's edge (RF-7: never a ✓ without its date): VTI below the broker is only Old's, bought, sold and checked at
    # zero after the sale; with no other part, Old's zero check still dates it
    txns = [cash(), vti_buy("2020-12-01", SOLD_OLD, "5"), vti_buy("2022-02-01", SOLD_OLD, "-5")]
    checks = [CLOSED_CHECKS[0], CLOSED_CHECKS[2]]
    vti = by_commodity(tree(tmp_path, [SOLD_OLD], txns, checks, as_of="2026-11-30")[BROKER])["VTI"]
    assert (vti["state"], vti["reconciled_through"], vti["through_account"], vti["transactions_since"]) == (
        "reconciled",
        "2022-02-01",
        SOLD_OLD,
        0,
    )


def test_a_non_zero_check_above_a_sub_account_still_counts_though_nothing_followed_it(tmp_path: Path) -> None:
    # RT-3's other near miss: only a ZERO check settles an account. Mid holds no VTI of its own; its 3 VTI check of
    # 2026-06-01 is a part as option 3 has it (a check confirms the subtree it names), so Top reads through 2026-05-31
    # on Mid though Leaf's and Side's own checks are newer
    txns = [
        T("2026-01-01", "cash", "", (P(TOP, "10.00"), P("Equity:Opening", "-10.00"))),
        vti_buy("2026-02-01", LEAF, "3"),
        vti_buy("2026-02-02", SIDE, "2"),
    ]
    checks = [
        check(1, "2026-11-01", TOP, "10.00"),
        check(2, "2026-06-01", MID, "3", commodity="VTI"),
        check(3, "2026-09-01", LEAF, "3", commodity="VTI"),
        check(4, "2026-10-01", SIDE, "2", commodity="VTI"),
    ]
    top = by_commodity(tree(tmp_path, [TOP, MID, LEAF, SIDE], txns, checks, as_of="2026-11-30")[TOP])["VTI"]
    assert (top["reconciled_through"], top["through_account"], top["transactions_since"]) == ("2026-05-31", MID, 0)


def test_the_listed_account_and_a_holder_are_parts_whatever_their_zero_check(tmp_path: Path) -> None:
    # S0328's dates unchanged by RT-3: the broker's own VTI check of 2023-01-01 says 0 after every line (A at +5, B at
    # -5, each with a check of 2025): it dates the broker, though A's and B's are newer
    a, b = "Assets:Broker:A", "Assets:Broker:B"
    txns = [cash(), vti_move("2020-12-01", b, a, "5")]
    checks = [
        check(1, "2026-11-01", BROKER, "40.00", commodity="USD"),
        check(2, "2023-01-01", BROKER, "0", commodity="VTI"),
        check(3, "2025-01-01", a, "5", commodity="VTI"),
        check(4, "2025-01-01", b, "-5", commodity="VTI"),
    ]
    vti = by_commodity(tree(tmp_path, [a, b], txns, checks, as_of="2026-11-30")[BROKER])["VTI"]
    assert (vti["reconciled_through"], vti["through_account"], vti["transactions_since"]) == ("2022-12-31", BROKER, 0)
    # and an account that holds is always a part: B holds -5 of its own, its sub-account C +5, B's zero check of
    # 2023-01-01 follows both lines; C's own check of 2025 is newer, B's zero check still dates the broker
    c = "Assets:Broker:B:C"
    txns = [cash(), vti_move("2020-12-01", b, c, "5")]
    checks = [
        check(1, "2026-11-01", BROKER, "40.00", commodity="USD"),
        check(2, "2023-01-01", b, "0", commodity="VTI"),
        check(3, "2025-01-01", c, "5", commodity="VTI"),
    ]
    vti = by_commodity(tree(tmp_path / "held", [b, c], txns, checks, as_of="2026-11-30")[BROKER])["VTI"]
    assert (vti["reconciled_through"], vti["through_account"], vti["transactions_since"]) == ("2022-12-31", b, 0)


def test_a_sold_out_unopened_account_with_a_check_counts_as_old_does(tmp_path: Path) -> None:
    # S0334 verifier r2 V2-1 (must-not-pass: A's date, 2026-11-30, as if Typo's sale had been confirmed): lines on an
    # account no `open` names are summed into the broker by Beancount, so its check counts as Old's does in Finance
    # meaning 7: through 2020-12-31 on Typo, its sale the one transaction since
    txns = [
        cash(),
        vti_buy("2020-12-01", TYPO, "5"),
        vti_buy("2022-02-01", TYPO, "-5"),
        vti_buy("2025-01-10", SOLD_A, "10"),
    ]
    checks = [
        check(1, "2026-11-01", BROKER, "40.00", commodity="USD"),
        check(2, "2026-12-01", SOLD_A, "10", commodity="VTI"),
        check(3, "2021-01-01", TYPO, "5", commodity="VTI"),
    ]
    vti = by_commodity(tree(tmp_path, [SOLD_A], txns, checks, as_of="2026-11-30")[BROKER])["VTI"]
    assert (vti["state"], vti["reconciled_through"], vti["through_account"], vti["transactions_since"]) == (
        "reconciled",
        "2020-12-31",
        TYPO,
        1,
    )


def test_a_check_on_an_unopened_account_with_no_lines_dates_the_commodity_when_nothing_else_does(
    tmp_path: Path,
) -> None:
    # found in fix round 2 (RF-7, never a ✓ without its date): the broker's VTI is listed only by a passing zero check
    # on a name no `open` declares; it is left out of the parts while another part is there, and dates the commodity
    # alone (at f247d02c: ✓ with no date)
    checks = [
        check(1, "2026-11-01", BROKER, "40.00", commodity="USD"),
        check(2, "2020-02-01", TYPO, "0", commodity="VTI"),
    ]
    vti = by_commodity(tree(tmp_path, [], [cash()], checks, as_of="2026-11-30")[BROKER])["VTI"]
    assert (vti["state"], vti["reconciled_through"], vti["through_account"], vti["transactions_since"]) == (
        "reconciled",
        "2020-01-31",
        TYPO,
        0,
    )


# -- S0334 fix round 3: verifier r3 (V3-1, V3-2) and the finance red team's second run (RT2-1, RT2-2, RT2-4) -----------
# An account below holding none of the commodity is settled when its cover (the newest passing check on it or above it
# up to the listed account) says zero, follows every line on it or below it, and no failing check on it or above it is
# newer (RT2-1, RT2-2). When only settled accounts are left, the newest of their covers dates the commodity (V3-1).

SUB = "Assets:Broker:Old:Sub"
USD_CHECK = check(1, "2026-11-01", BROKER, "40.00", commodity="USD")


def test_a_zero_check_with_a_newer_failing_check_still_holds_the_date(tmp_path: Path) -> None:
    # RT2-1 (must-not-pass: "fails" with 2026-11-30 on A, a date later than Old's failing check of 2025-01-01, as at
    # a898db81): Old's newest check says 5 VTI where the ledger has 0, so its zero check of 2022-02-02 leaves something
    # unconfirmed; Old stays a part and its zero check dates the broker
    failing = check(5, "2025-01-01", SOLD_OLD, "5", commodity="VTI", passed=False, diff="-5")
    found = tree(tmp_path, [SOLD_A, SOLD_OLD], CLOSED_TXNS, [*CLOSED_CHECKS, failing], as_of="2026-11-30")
    vti = by_commodity(found[BROKER])["VTI"]
    assert (vti["state"], vti["failing_below"], vti["reconciled_through"], vti["through_account"]) == (
        "fails",
        1,
        "2022-02-01",
        SOLD_OLD,
    )
    assert vti["transactions_since"] == 0
    # near miss (MR2-5): a failing check OLDER than the zero check leaves Old settled: A's date, the state still fails
    older = check(5, "2021-06-01", SOLD_OLD, "3", commodity="VTI", passed=False, diff="2")
    found = tree(tmp_path / "older", [SOLD_A, SOLD_OLD], CLOSED_TXNS, [*CLOSED_CHECKS, older], as_of="2026-11-30")
    vti = by_commodity(found[BROKER])["VTI"]
    assert (vti["state"], vti["failing_below"], vti["reconciled_through"], vti["through_account"]) == (
        "fails",
        1,
        "2026-11-30",
        SOLD_A,
    )
    # the newest failing check counts, not the oldest: with both, Old stays a part
    both = [*CLOSED_CHECKS, older, failing]
    found = tree(tmp_path / "both", [SOLD_A, SOLD_OLD], CLOSED_TXNS, both, as_of="2026-11-30")
    vti = by_commodity(found[BROKER])["VTI"]
    assert (vti["reconciled_through"], vti["through_account"]) == ("2022-02-01", SOLD_OLD)
    # on the zero check's own day, the load's order decides: a failing check after it in the ledger keeps Old a part,
    # one before it does not
    for row, want in ((5, ("2022-02-01", SOLD_OLD)), (0, ("2026-11-30", SOLD_A))):
        same = check(row, "2022-02-02", SOLD_OLD, "5", commodity="VTI", passed=False, diff="-5")
        day = [*CLOSED_CHECKS, same]
        found = tree(tmp_path / f"day{row}", [SOLD_A, SOLD_OLD], CLOSED_TXNS, day, as_of="2026-11-30")
        vti = by_commodity(found[BROKER])["VTI"]
        assert (vti["reconciled_through"], vti["through_account"]) == want, row
    # two failing checks on that day, one before the zero check and one after it: the later one is Old's newest
    # failing check and keeps Old a part (S0334 fix round 4; kills reading the day's first failing check as newest)
    pair = [
        *CLOSED_CHECKS,
        check(0, "2022-02-02", SOLD_OLD, "5", commodity="VTI", passed=False, diff="-5"),
        check(5, "2022-02-02", SOLD_OLD, "4", commodity="VTI", passed=False, diff="-4"),
    ]
    found = tree(tmp_path / "pair", [SOLD_A, SOLD_OLD], CLOSED_TXNS, pair, as_of="2026-11-30")
    vti = by_commodity(found[BROKER])["VTI"]
    assert (vti["reconciled_through"], vti["through_account"]) == ("2022-02-01", SOLD_OLD)
    # a failing check after the cut is not read: as of 2026-11-30, a failing check of 2026-12-05 leaves Old settled
    late = check(5, "2026-12-05", SOLD_OLD, "5", commodity="VTI", passed=False, diff="-5")
    found = tree(tmp_path / "late", [SOLD_A, SOLD_OLD], CLOSED_TXNS, [*CLOSED_CHECKS, late], as_of="2026-11-30")
    vti = by_commodity(found[BROKER])["VTI"]
    assert (vti["state"], vti["reconciled_through"], vti["through_account"]) == ("reconciled", "2026-11-30", SOLD_A)


SUB_TXNS = [
    cash(),
    vti_buy("2020-12-01", SUB, "5"),
    vti_buy("2021-05-01", SUB, "-5"),
    vti_buy("2021-06-01", SOLD_A, "10"),
]
SUB_CHECKS = [
    USD_CHECK,
    check(2, "2021-01-01", SUB, "5", commodity="VTI"),
    check(3, "2022-01-01", SOLD_OLD, "0", commodity="VTI"),
    check(4, "2026-12-01", SOLD_A, "10", commodity="VTI"),
]


def test_a_zero_check_above_settles_a_sub_account_with_an_older_check_of_its_own(tmp_path: Path) -> None:
    # RT2-2 (must-not-pass: "through 2021-12-31 on Old" for good, as at a898db81): Sub's own 5 VTI check of 2021 is
    # older than Old's zero check of 2022-01-01, which covers Sub and follows its sale; so Sub, like Old, has nothing
    # left to confirm, and A's check dates the broker (Finance meaning 7's remedy, a zero check on Old, on three levels)
    names = [SOLD_A, SOLD_OLD, SUB]
    vti = by_commodity(tree(tmp_path, names, SUB_TXNS, SUB_CHECKS, as_of="2026-11-30")[BROKER])["VTI"]
    assert (vti["state"], vti["reconciled_through"], vti["through_account"], vti["transactions_since"]) == (
        "reconciled",
        "2026-11-30",
        SOLD_A,
        0,
    )
    # near miss: a line on Sub after Old's zero check (bought and sold in 2023) keeps Sub and Old parts
    txns = [*SUB_TXNS, vti_buy("2023-03-01", SUB, "1"), vti_buy("2023-04-01", SUB, "-1")]
    vti = by_commodity(tree(tmp_path / "line", names, txns, SUB_CHECKS, as_of="2026-11-30")[BROKER])["VTI"]
    assert (vti["reconciled_through"], vti["through_account"], vti["transactions_since"]) == (
        "2021-12-31",
        SOLD_OLD,
        2,
    )
    # near miss (RT2-1 on the cover's account): Old's newer failing check keeps both parts, the state fails
    failing = check(5, "2025-01-01", SOLD_OLD, "5", commodity="VTI", passed=False, diff="-5")
    found = tree(tmp_path / "failing", names, SUB_TXNS, [*SUB_CHECKS, failing], as_of="2026-11-30")
    vti = by_commodity(found[BROKER])["VTI"]
    assert (vti["state"], vti["reconciled_through"], vti["through_account"]) == ("fails", "2021-12-31", SOLD_OLD)


def test_two_settled_accounts_fallback(tmp_path: Path) -> None:
    # S0334 verifier r3 V3-1 (adopted; must-not-pass: 2022-02-01 on Old, the oldest settled check, as at a898db81):
    # the broker's VTI is sold out on Old (zero check 2022-02-02) and on A (zero check 2026-12-01); nothing else is a
    # part, so the newest settled check dates it, as it would with A alone
    txns = [
        cash(),
        vti_buy("2020-12-01", SOLD_OLD, "5"),
        vti_buy("2021-06-01", SOLD_A, "10"),
        vti_buy("2022-02-01", SOLD_OLD, "-5"),
        vti_buy("2025-03-01", SOLD_A, "-10"),
    ]
    checks = [
        USD_CHECK,
        check(2, "2021-01-01", SOLD_OLD, "5", commodity="VTI"),
        check(3, "2022-02-02", SOLD_OLD, "0", commodity="VTI"),
        check(4, "2026-12-01", SOLD_A, "0", commodity="VTI"),
    ]
    vti = by_commodity(tree(tmp_path, [SOLD_A, SOLD_OLD], txns, checks, as_of="2026-12-13")[BROKER])["VTI"]
    assert (vti["state"], vti["reconciled_through"], vti["through_account"], vti["transactions_since"]) == (
        "reconciled",
        "2026-11-30",
        SOLD_A,
        0,
    )
    alone = [t for t in txns if SOLD_OLD not in str(t)]
    vti = by_commodity(tree(tmp_path / "b", [SOLD_A], alone, [USD_CHECK, checks[3]], as_of="2026-12-13")[BROKER])["VTI"]
    assert (vti["reconciled_through"], vti["through_account"]) == ("2026-11-30", SOLD_A)


def test_the_fallback_dates_by_the_newest_settled_check_so_an_older_trade_between_is_confirmed(tmp_path: Path) -> None:
    # S0334 red team 2, RT2-4 (must-not-pass: ○, the date 2020-06-30 on Old1 making Z's 2022 trade "after the date",
    # as at a898db81): nothing is held; Old1 and Old2 are settled (zero checks 2020-07-01, 2024-02-01); unchecked Z
    # bought and sold in 2022, before Old2's check. The newest settled check dates VTI, as it does without Old1
    old1, old2, z = "Assets:Broker:Old1", "Assets:Broker:Old2", "Assets:Broker:Z"
    txns = [
        cash(),
        vti_buy("2020-02-01", old1, "5"),
        vti_buy("2020-06-01", old1, "-5"),
        vti_buy("2022-01-01", z, "3"),
        vti_buy("2022-06-01", z, "-3"),
        vti_buy("2023-01-01", old2, "5"),
        vti_buy("2024-01-01", old2, "-5"),
    ]
    checks = [
        USD_CHECK,
        check(2, "2020-07-01", old1, "0", commodity="VTI"),
        check(3, "2024-02-01", old2, "0", commodity="VTI"),
    ]
    found = tree(tmp_path, [old1, old2, z], txns, checks, as_of="2026-11-30")
    vti = by_commodity(found[BROKER])["VTI"]
    assert (vti["state"], vti["unchecked_holders"], vti["reconciled_through"], vti["through_account"]) == (
        "reconciled",
        0,
        "2024-01-31",
        old2,
    )
    assert found[BROKER]["state"] == "reconciled"


def test_a_zero_check_on_a_declared_account_that_never_had_a_line_holds_nothing_back(tmp_path: Path) -> None:
    # S0334 verifier r3 V3-2 (adopted): RT-3's rule read on its vacuous case: Empty (opened) never had a VTI line; its
    # passing zero check of 2020-02-01 follows every line on it (none), so it is settled and A's 2026-12-01 check
    # dates the broker (kills `_settled`'s "no line" read as "not settled": 2020-01-31 on Empty)
    empty = "Assets:Broker:Empty"
    txns = [cash(), vti_buy("2025-01-10", SOLD_A, "10")]
    checks = [
        USD_CHECK,
        check(2, "2026-12-01", SOLD_A, "10", commodity="VTI"),
        check(3, "2020-02-01", empty, "0", commodity="VTI"),
    ]
    vti = by_commodity(tree(tmp_path, [SOLD_A, empty], txns, checks, as_of="2026-11-30")[BROKER])["VTI"]
    assert (vti["state"], vti["reconciled_through"], vti["through_account"], vti["transactions_since"]) == (
        "reconciled",
        "2026-11-30",
        SOLD_A,
        0,
    )


def test_a_line_on_the_zero_checks_own_day_comes_after_it(tmp_path: Path) -> None:
    # a check confirms the start of its day: Old's buy and sale of one VTI on 2022-02-02, the zero check's own day, are
    # after it, so Old is no settled account and its zero check dates the broker with those two since (kills reading
    # the check's own day as before it: A's 2026-11-30)
    txns = [*CLOSED_TXNS, vti_buy("2022-02-02", SOLD_OLD, "1"), vti_buy("2022-02-02", SOLD_OLD, "-1")]
    vti = by_commodity(tree(tmp_path, [SOLD_A, SOLD_OLD], txns, CLOSED_CHECKS, as_of="2026-11-30")[BROKER])["VTI"]
    assert (vti["reconciled_through"], vti["through_account"], vti["transactions_since"]) == (
        "2022-02-01",
        SOLD_OLD,
        2,
    )


def test_the_fallback_names_the_first_account_on_a_tie_and_skips_an_uncovered_one(tmp_path: Path) -> None:
    # V3-1's rule, its two edges: Old1 and Old2 sold out and checked at zero on the same day: the account first in name
    # order names the date; a failing-only check on a name no `open` declares, with no line, has no cover and is no
    # candidate (the date stays Old1's, the state fails)
    old1, old2 = "Assets:Broker:Old1", "Assets:Broker:Old2"
    txns = [
        cash(),
        vti_buy("2020-02-01", old1, "5"),
        vti_buy("2020-02-01", old2, "5"),
        vti_buy("2023-01-01", old1, "-5"),
        vti_buy("2023-01-01", old2, "-5"),
    ]
    checks = [
        USD_CHECK,
        check(2, "2024-02-01", old2, "0", commodity="VTI"),
        check(3, "2024-02-01", old1, "0", commodity="VTI"),
    ]
    vti = by_commodity(tree(tmp_path, [old1, old2], txns, checks, as_of="2026-11-30")[BROKER])["VTI"]
    assert (vti["state"], vti["reconciled_through"], vti["through_account"]) == ("reconciled", "2024-01-31", old1)
    checks = [*checks, check(4, "2021-01-01", TYPO, "5", commodity="VTI", passed=False, diff="-5")]
    vti = by_commodity(tree(tmp_path / "typo", [old1, old2], txns, checks, as_of="2026-11-30")[BROKER])["VTI"]
    assert (vti["state"], vti["reconciled_through"], vti["through_account"]) == ("fails", "2024-01-31", old1)


# -- S0334 fix round 4: verifier r4 (V4-1, V4-2, V4-3), tests adopted from its repros ---------------------------------
# (owner, 2026-12-14: "Fix and land now")


def test_a_failing_check_on_a_sub_account_settled_by_a_cover_above_keeps_it_a_part(tmp_path: Path) -> None:
    # S0334 verifier r4 V4-2 (adopted; kills reading the failing check only when the cover is the account's own): Sub's
    # own 5 VTI check of 2025 fails (ledger 0), newer than Old's zero check of 2022 that covers it, so Sub is a part and
    # the broker "fails" through 2021-12-31 on Old, never 2026-11-30 on A
    failing = check(5, "2025-01-01", SUB, "5", commodity="VTI", passed=False, diff="-5")
    found = tree(tmp_path, [SOLD_A, SOLD_OLD, SUB], SUB_TXNS, [*SUB_CHECKS, failing], as_of="2026-11-30")
    vti = by_commodity(found[BROKER])["VTI"]
    assert (vti["state"], vti["reconciled_through"], vti["through_account"]) == ("fails", "2021-12-31", SOLD_OLD)


def test_a_same_day_failing_check_below_a_zero_cover_on_another_account_does_not_depend_on_file_order(
    tmp_path: Path,
) -> None:
    # S0334 verifier r4 V4-1 (adopted; must-not-pass: row 0 reads "fails" through 2026-11-30 on A, as at 99542bec):
    # Sub's failing 5 VTI check and Old's zero check over it share the day 2022-01-01; Beancount checks both at the
    # start of that day, so neither follows the other, and the order of two lines on two accounts says nothing. When
    # the cover is on another account, a failing check of the account's own on the cover's day keeps it a part,
    # whichever line comes first (row 6 after Old's row 3, row 0 before it)
    for row in (6, 0):
        same = check(row, "2022-01-01", SUB, "5", commodity="VTI", passed=False, diff="-5")
        found = tree(tmp_path / f"r{row}", [SOLD_A, SOLD_OLD, SUB], SUB_TXNS, [*SUB_CHECKS, same], as_of="2026-11-30")
        vti = by_commodity(found[BROKER])["VTI"]
        got = (vti["state"], vti["reconciled_through"], vti["through_account"])
        assert got == ("fails", "2021-12-31", SOLD_OLD), row
    # near miss: on the day before the cover's, the failing check is older, so Sub is settled and A dates the broker
    older = check(0, "2021-12-31", SUB, "5", commodity="VTI", passed=False, diff="-5")
    found = tree(tmp_path / "older", [SOLD_A, SOLD_OLD, SUB], SUB_TXNS, [*SUB_CHECKS, older], as_of="2026-11-30")
    vti = by_commodity(found[BROKER])["VTI"]
    assert (vti["state"], vti["reconciled_through"], vti["through_account"]) == ("fails", "2026-11-30", SOLD_A)


def test_an_unopened_check_with_no_line_does_not_outrank_a_settled_account_in_the_fallback(tmp_path: Path) -> None:
    # S0334 verifier r4 V4-3 (adopted, the expected values pinned; must-not-pass: "✓ through 2026-11-30 on Typo" with
    # Z's trade never mentioned, as at 99542bec): nothing is held; Old sold out and was checked at zero on 2021-06-01;
    # unchecked Z bought and sold 3 VTI in 2023; a zero check on the unopened name Typo (no line) of 2026-12-01 confirms
    # nothing in the ledger, so it dates the commodity only when no settled account is left. Old's check dates it, Z's
    # trade comes after that date with no check over Z: ○, one unchecked, no date (as at a898db81)
    z = "Assets:Broker:Z"
    txns = [
        cash(),
        vti_buy("2020-12-01", SOLD_OLD, "5"),
        vti_buy("2021-05-01", SOLD_OLD, "-5"),
        vti_buy("2023-01-01", z, "3"),
        vti_buy("2023-06-01", z, "-3"),
    ]
    checks = [
        USD_CHECK,
        check(2, "2021-06-01", SOLD_OLD, "0", commodity="VTI"),
        check(3, "2026-12-01", TYPO, "0", commodity="VTI"),
    ]
    vti = by_commodity(tree(tmp_path, [SOLD_OLD, z], txns, checks, as_of="2026-11-30")[BROKER])["VTI"]
    assert (vti["state"], vti["unchecked_holders"], vti["reconciled_through"], vti["through_account"]) == (
        "never_checked",
        1,
        None,
        None,
    )
    # near miss: without Z's trade, Old's check dates the broker, not Typo's newer one
    quiet = txns[:3]
    vti = by_commodity(tree(tmp_path / "quiet", [SOLD_OLD, z], quiet, checks, as_of="2026-11-30")[BROKER])["VTI"]
    assert (vti["state"], vti["reconciled_through"], vti["through_account"]) == ("reconciled", "2021-05-31", SOLD_OLD)
