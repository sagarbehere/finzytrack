"""`transactions.list` (S0231; `design/specs/shared-layer.md` §5; S4's requirements SQ2, SQ4-SQ7).

Spec: §5 "Paging" (keyset order: the sort keys, then a stable row id; the opaque cursor; `CURSOR_MISMATCH`,
`CURSOR_STALE` with `restart_cursor`; every cursor within the decoder's cap, S0230 V3), "Filters" and "Every filter
selects transactions" (a transaction is in the result when it, or any of its postings, matches; the posting filters on
one posting together, SQ6; the result rows keep all their postings), "Money" (amounts are text, compared cast), SQ2
(pages by transaction, never by posting; `total` = matching transactions), SQ5 (sorting by date, amount or payee with a
direction, over the whole filter; the amount key is the largest absolute units amount among the postings that satisfy
the posting filters, all of them when there are none), SQ6 (the filter table: text ignores case and matches anywhere,
`%` and `_` literal), SQ7 (paging both ways; a stale restart), O1 (plain notation). Each refusal or near miss sits
beside the case that must pass (EP-29). The mirror is synthetic (`tests/transactions/support.py`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.ops.paging import MAX_CURSOR_CHARS
from app.platform.errors import ErrorCode
from tests.transactions.support import GEN2, V1, V2, P, Rig, T, refusal

pytestmark = [pytest.mark.op("transactions.list"), pytest.mark.cap("CAP-TXN-QUERY")]

LEDGER: list[T] = [
    T("2026-01-05", "Cafe", "lunch", (P("Expenses:Food", "10.50"), P("Assets:Bank", "-10.50"))),
    T(
        "2026-01-10",
        "Shop",
        "groceries",
        (P("Liabilities:Card", "-100.00"), P("Expenses:Groceries", "70.00"), P("Expenses:Household", "30.00")),
        tags=("home",),
        links=("bill-7",),
    ),
    T(
        "2026-02-01",
        "Employer",
        "salary",
        (P("Assets:Bank", "1000"), P("Income:Salary", "-1000")),
        tags=("work", "monthly"),
        links=("pay_1",),
        meta={"document": "payslip.pdf", "ref": "Feb run"},
    ),
    T(
        "2026-02-03",
        None,
        "100% cashback_offer",
        (P("Assets:Bank", "5.00", meta={"memo": "Card reward"}), P("Income:Rewards", "-5.00")),
        flag="!",
    ),
    T(
        "2026-02-03",
        "café du Nord",
        "dinner",
        (P("Expenses:Food", "42.00", "USD"), P("Liabilities:Card", "-42.00", "USD")),
        meta={"document": "r.pdf", "document2": "s.pdf"},
    ),
    T(
        "2026-03-01",
        "Broker",
        "buy",
        (P("Assets:Broker:VTI", "10", "VTI", cost=("100", "USD")), P("Assets:Broker:Cash", "-1000", "USD")),
    ),
]


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path, LEDGER)


def narrations(page: dict[str, Any]) -> list[str]:
    return [b["narration"] for b in page["data"]["items"]]


def listed(rig: Rig, **params: Any) -> list[str]:
    return narrations(rig.get("transactions.list", **params))


# -- the page ----------------------------------------------------------------------------------------------------------


def test_a_page_holds_whole_transactions_newest_first_with_all_postings_and_the_count(rig: Rig) -> None:
    page = rig.get("transactions.list")
    assert page["meta"]["ledger_version"] == V1
    data = page["data"]
    assert data["total"] == 6
    assert data["next_cursor"] is None
    assert data["prev_cursor"] is None
    assert narrations(page) == ["buy", "dinner", "100% cashback_offer", "salary", "groceries", "lunch"]
    groceries = data["items"][4]
    assert [(p["account"], p["amount"], p["commodity"]) for p in groceries["postings"]] == [
        ("Liabilities:Card", "-100.00", "EUR"),
        ("Expenses:Groceries", "70.00", "EUR"),
        ("Expenses:Household", "30.00", "EUR"),
    ]
    assert groceries["date"] == "2026-01-10"
    assert groceries["tags"] == ["home"]
    assert groceries["links"] == ["bill-7"]
    assert groceries["postings"][0]["account_kind"] == "Liabilities"
    buy = data["items"][0]["postings"][0]
    assert (buy["cost_amount"], buy["cost_commodity"], buy["cost_date"]) == ("100", "USD", "2026-03-01")
    reward = data["items"][2]
    assert reward["payee"] is None
    assert reward["flag"] == "!"
    assert reward["postings"][0]["memo"] == "Card reward"
    assert data["items"][3]["document_count"] == 1


def test_a_page_never_splits_a_transaction_and_the_cursors_walk_the_whole_filter_both_ways(rig: Rig) -> None:
    """SQ2 (by transaction, never by posting) and SQ7 (both ways): 6 transactions, 15 postings, pages of 2."""
    seen: list[str] = []
    pages: list[dict[str, Any]] = []
    params: dict[str, Any] = {"limit": 2}
    while True:
        data = rig.get("transactions.list", **params)["data"]
        pages.append(data)
        assert len(data["items"]) <= 2
        assert data["total"] == 6
        seen += [b["narration"] for b in data["items"]]
        if data["next_cursor"] is None:
            break
        params = {"limit": 2, "cursor": data["next_cursor"]}
    assert seen == ["buy", "dinner", "100% cashback_offer", "salary", "groceries", "lunch"]
    assert pages[0]["prev_cursor"] is None
    assert all(p["prev_cursor"] is not None for p in pages[1:])
    back: list[str] = []
    cursor = pages[-1]["prev_cursor"]
    while cursor is not None:
        data = rig.get("transactions.list", limit=2, cursor=cursor)["data"]
        back = [b["narration"] for b in data["items"]] + back
        cursor = data["prev_cursor"]
    assert back == seen[:4]


@pytest.mark.parametrize("sort", ["date", "amount", "payee"])
@pytest.mark.parametrize("direction", ["asc", "desc"])
def test_every_sort_pages_through_every_transaction_once_in_its_order(rig: Rig, sort: str, direction: str) -> None:
    whole = listed(rig, sort=sort, direction=direction, limit=1000)
    walked: list[str] = []
    params: dict[str, Any] = {"sort": sort, "direction": direction, "limit": 1}
    while True:
        data = rig.get("transactions.list", **params)["data"]
        walked += [b["narration"] for b in data["items"]]
        if data["next_cursor"] is None:
            break
        params = {"sort": sort, "direction": direction, "limit": 1, "cursor": data["next_cursor"]}
    assert walked == whole
    assert sorted(whole) == sorted(t.narration for t in LEDGER)


def test_date_ties_keep_the_ledgers_order_and_reverse_with_the_direction(rig: Rig) -> None:
    """1.6: newest first, then by id; the two 2026-02-03 transactions keep the load's order between them."""
    assert listed(rig, direction="asc") == ["lunch", "groceries", "salary", "100% cashback_offer", "dinner", "buy"]


def test_the_amount_sort_takes_the_largest_absolute_amount_whatever_the_commodity(rig: Rig) -> None:
    """SQ5: salary 1000, buy 1000 USD (its cash leg), groceries 100.00, dinner 42.00 USD, lunch 10.50, reward 5.00."""
    assert listed(rig, sort="amount", direction="desc") == [
        "buy",
        "salary",
        "groceries",
        "dinner",
        "lunch",
        "100% cashback_offer",
    ]


def test_the_amount_sort_under_a_posting_filter_takes_the_matching_postings_only(rig: Rig) -> None:
    """SQ5: with `account_kind: Expenses`, groceries' key is 70.00 (not the card's 100.00), dinner's 42.00, lunch's
    10.50; adding `amount_max: 50`, groceries' key is its Household 30.00, the one Expenses posting under 50."""
    page = rig.get("transactions.list", sort="amount", direction="asc", account_kind="Expenses")
    assert narrations(page) == ["lunch", "dinner", "groceries"]
    page = rig.get("transactions.list", sort="amount", direction="asc", account_kind="Expenses", amount_max="50")
    assert narrations(page) == ["lunch", "groceries", "dinner"]  # groceries by its Household 30.00 now


def test_the_payee_sort_ignores_ascii_case_and_puts_no_payee_first(rig: Rig) -> None:
    assert listed(rig, sort="payee", direction="asc") == [
        "100% cashback_offer",
        "buy",
        "lunch",
        "dinner",
        "salary",
        "groceries",
    ]


# -- what each filter selects (SQ6) ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"date_from": "2026-02-01", "date_to": "2026-02-03"}, ["dinner", "100% cashback_offer", "salary"]),
        ({"date_from": "2026-02-02"}, ["buy", "dinner", "100% cashback_offer"]),
        ({"payee_contains": "SHOP"}, ["groceries"]),
        ({"payee_contains": "caf"}, ["dinner", "lunch"]),
        ({"narration_contains": "100%"}, ["100% cashback_offer"]),
        ({"narration_contains": "0%"}, ["100% cashback_offer"]),
        ({"narration_contains": "_"}, ["100% cashback_offer"]),
        ({"narration_contains": "a_"}, []),
        ({"tags_contain": "ork"}, ["salary"]),
        ({"links_contain": "pay_"}, ["salary"]),
        ({"links_contain": "payX"}, []),
        ({"tag": "work"}, ["salary"]),
        ({"tag": "wor"}, []),
        ({"link": "bill-7"}, ["groceries"]),
        ({"flag": "!"}, ["100% cashback_offer"]),
        ({"account": "Expenses:Food"}, ["dinner", "lunch"]),
        ({"account": "Assets:Broker"}, []),
        ({"account": "Assets:Broker", "account_match": "subtree"}, ["buy"]),
        ({"account": "Assets:Bro", "account_match": "subtree"}, []),
        ({"account_contains": "broker"}, ["buy"]),
        ({"account_kind": "Income"}, ["100% cashback_offer", "salary"]),
        ({"currency": "USD"}, ["buy", "dinner"]),
        ({"currency": "US"}, []),
        ({"amount_min": "70"}, ["buy", "salary", "groceries"]),
        ({"amount_min": "70.00", "amount_max": "1000"}, ["groceries"]),
        ({"amount_max": "5.00"}, []),
        ({"amount_min": "42", "amount_max": "43"}, []),  # 42.00 is on the bound: strict, as v0.3's 7.18
        ({"amount_min": "41.99", "amount_max": "42.01"}, ["dinner"]),
        ({"docs": "with"}, ["dinner", "salary"]),
        ({"docs": "without"}, ["buy", "100% cashback_offer", "groceries", "lunch"]),
        ({"docs": "at_least", "docs_count": 2}, ["dinner"]),
        ({"docs": "at_most", "docs_count": 1}, ["buy", "100% cashback_offer", "salary", "groceries", "lunch"]),
        ({"meta_key": "ref"}, ["salary"]),
        ({"meta_key": "ref", "meta_value": "Feb run"}, ["salary"]),
        ({"meta_key": "ref", "meta_value": "Feb"}, []),
        ({"meta_key": "memo", "meta_value": "Card reward"}, ["100% cashback_offer"]),
    ],
)
def test_each_filter_selects_whole_transactions(rig: Rig, params: dict[str, Any], expected: list[str]) -> None:
    page = rig.get("transactions.list", **params)
    assert narrations(page) == expected
    assert page["data"]["total"] == len(expected)
    for block in page["data"]["items"]:  # every posting is kept, not only the matching one
        txn = next(t for t in LEDGER if t.narration == block["narration"])
        assert len(block["postings"]) == len(txn.postings)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("employer", ["salary"]),  # the payee, any case
        ("GROCER", ["groceries"]),  # the narration
        ("reward", ["100% cashback_offer"]),  # a posting's memo
        ("feb RUN", ["salary"]),  # a transaction's metadata value
        ("payslip", ["salary"]),  # a document's name is metadata too
        ("main.beancount", []),  # never Beancount's location keys
        ("books", []),
        ("%", ["100% cashback_offer"]),  # taken literally
        ("work", []),  # tags are not searched by text (SQ6)
    ],
)
def test_text_searches_payee_narration_and_metadata_values_never_the_location(
    rig: Rig, text: str, expected: list[str]
) -> None:
    assert listed(rig, text=text) == expected


def test_the_posting_filters_hold_on_one_posting_together(rig: Rig) -> None:
    """SQ6: groceries has a Liabilities posting and a posting of 70.00, but no Liabilities posting of 70.00 or more
    below 90; the card's -100.00 is Liabilities and above 90."""
    assert listed(rig, account_kind="Liabilities", amount_min="60", amount_max="90") == []
    assert listed(rig, account_kind="Expenses", amount_min="60", amount_max="90") == ["groceries"]
    assert listed(rig, account_kind="Liabilities", amount_min="90") == ["groceries"]


def test_filters_combine_with_and(rig: Rig) -> None:
    assert listed(rig, account="Expenses:Food", currency="EUR") == ["lunch"]
    assert listed(rig, account="Expenses:Food", date_to="2026-01-31") == ["lunch"]


@pytest.mark.parametrize(
    "params",
    [
        {"date_from": "2026-02-30"},
        {"date_from": "2026-2-3"},
        {"amount_min": "-5"},
        {"amount_min": "1e3"},
        {"amount_min": "0.5.0"},
        {"docs": "at_least"},
        {"docs": "with", "docs_count": 1},
        {"docs_count": 1},
        {"meta_value": "x"},
        {"text": ""},
        {"flag": "**"},
        {"sort": "narration"},
        {"direction": "up"},
        {"limit": 0},
        {"limit": 1001},
        {"unknown": "x"},
    ],
)
def test_a_filter_out_of_its_shape_is_refused(rig: Rig, params: dict[str, Any]) -> None:
    status, code, _ = refusal(rig.request("transactions.list", **params))
    assert (status, code) == (422, ErrorCode.VALIDATION_FAILED)


# -- the identity of a transaction -------------------------------------------------------------------------------------


def test_two_transactions_sharing_an_id_stay_two(tmp_path: Path) -> None:
    """BL-0059: a repeated legacy `id` is legal. Grouping by the id alone would list them as one transaction with four
    postings, and select both when one matches."""
    shared = [
        T("2026-01-01", "A", "first", (P("Expenses:Food", "1"), P("Assets:Bank", "-1")), id="same"),
        T("2026-01-01", "B", "second", (P("Expenses:Fees", "2"), P("Assets:Bank", "-2")), id="same"),
    ]
    rig = Rig(tmp_path, shared)
    page = rig.get("transactions.list")["data"]
    assert [(b["id"], b["narration"], len(b["postings"])) for b in page["items"]] == [
        ("same", "second", 2),
        ("same", "first", 2),
    ]
    assert listed(rig, account="Expenses:Fees") == ["second"]
    for limit in (1, 2):
        walked: list[str] = []
        params: dict[str, Any] = {"limit": limit}
        while True:
            data = rig.get("transactions.list", **params)["data"]
            walked += [b["narration"] for b in data["items"]]
            if data["next_cursor"] is None:
                break
            params = {"limit": limit, "cursor": data["next_cursor"]}
        assert walked == ["second", "first"]


# -- cursors -----------------------------------------------------------------------------------------------------------


@pytest.mark.error_code("CURSOR_MISMATCH")
def test_a_cursor_with_other_filters_or_sort_is_a_mismatch(rig: Rig) -> None:
    cursor = rig.get("transactions.list", limit=1)["data"]["next_cursor"]
    for other in ({"account": "Assets:Bank"}, {"sort": "payee"}, {"direction": "asc"}):
        _, code, _ = refusal(rig.request("transactions.list", limit=1, cursor=cursor, **other))
        assert code == ErrorCode.CURSOR_MISMATCH
    assert rig.get("transactions.list", limit=3, cursor=cursor)["data"]["items"]  # the page size is not bound


@pytest.mark.error_code("CURSOR_STALE")
def test_a_cursor_of_another_generation_is_stale_and_its_restart_reads_on(rig: Rig) -> None:
    first = rig.get("transactions.list", limit=2)["data"]
    rig.swap(GEN2)
    response = rig.request("transactions.list", limit=2, cursor=first["next_cursor"])
    _, code, details = refusal(response)
    assert code == ErrorCode.CURSOR_STALE
    again = rig.get("transactions.list", limit=2, cursor=details["restart_cursor"])
    assert again["meta"]["ledger_version"] == V2
    assert narrations(again) == ["100% cashback_offer", "salary"]


@pytest.mark.parametrize("sort", ["date", "amount", "payee"])
def test_the_longest_cursor_the_list_can_make_is_within_the_cap_and_reads_back(tmp_path: Path, sort: str) -> None:
    """S0230 V3: every key is bounded. The longest JSON for a character is a surrogate pair (`\\ud83d\\ude00`, 12
    characters); payees of 5000 of them, an amount of 300 digits and a 5000-character id make the longest keys."""
    long_payee = "\U0001f600" * 5000
    huge = "9" * 300 + ".5"
    txns = [
        T(
            "2026-01-01",
            long_payee + "a",
            "one",
            (P("Expenses:Food", huge), P("Assets:Bank", "-" + huge)),
            id="x" * 5000,
        ),
        T(
            "2026-01-01",
            long_payee + "b",
            "two",
            (P("Expenses:Food", huge), P("Assets:Bank", "-" + huge)),
            id="y" * 5000,
        ),
        T("2026-01-01", long_payee + "c", "three", (P("Expenses:Food", "1"), P("Assets:Bank", "-1")), id="z" * 5000),
    ]
    rig = Rig(tmp_path, txns)
    params: dict[str, Any] = {"sort": sort, "limit": 1, "text": "\U0001f600" * 100}
    walked: list[str] = []
    while True:
        data = rig.get("transactions.list", **params)["data"]
        walked += [b["narration"] for b in data["items"]]
        for cursor in (data["next_cursor"], data["prev_cursor"]):
            assert cursor is None or len(cursor) <= MAX_CURSOR_CHARS
        if data["next_cursor"] is None:
            break
        params = {**params, "cursor": data["next_cursor"]}
    assert sorted(walked) == ["one", "three", "two"]
    rig.swap(GEN2)
    _, code, details = refusal(rig.request("transactions.list", **params))
    assert code == ErrorCode.CURSOR_STALE
    assert len(details["restart_cursor"]) <= MAX_CURSOR_CHARS


def test_the_answer_is_one_generation_and_a_list_logs_no_filter_text(rig: Rig) -> None:
    page = rig.get("transactions.list", text="secret-words", payee_contains="hidden-payee")
    assert page["meta"]["ledger_version"] == V1
    logged = repr(rig.container.log.lines)
    assert "secret-words" not in logged
    assert "hidden-payee" not in logged
