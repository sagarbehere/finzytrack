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

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from app.ops.paging import MAX_CURSOR_CHARS
from app.platform.errors import ErrorCode
from app.transactions.operations import ListTransactions
from tests.transactions.support import GEN1, GEN2, V1, V2, P, Rig, T, key_digest, refusal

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
        ("work", ["salary"]),  # a tag (S1045, R2-D9: tags, links, accounts and amounts are searched too)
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


# -- S0231 fix round 1 -------------------------------------------------------------------------------------------------


def names(rig: Rig, **params: Any) -> list[str]:
    return [b["narration"] for b in rig.get("transactions.list", **params)["data"]["items"]]


def test_V1_a_metadata_amount_is_found_by_its_key_and_as_written(tmp_path: Path) -> None:
    """Verifier V1 (Medium, a): the mirror writes `refund: 10.50 USD` as `["10.50", "USD"]`; §5: `meta_key` selects a
    transaction that has the key, and a value compares as the ledger writes it."""
    txn = T(
        "2026-01-01", "p", "refunded", (P("Expenses:X", "1"), P("Assets:Bank", "-1")), meta={"refund": ["10.50", "USD"]}
    )
    rig = Rig(tmp_path, [txn, T("2026-01-02", "p", "other", (P("Expenses:X", "2"), P("Assets:Bank", "-2")))])
    assert names(rig, meta_key="refund") == ["refunded"]
    assert names(rig, meta_key="refund", meta_value="10.50 USD") == ["refunded"]
    assert names(rig, meta_key="refund", meta_value="10.50") == []
    assert names(rig, text="50 usd") == ["refunded"]
    assert rig.get("transactions.totals", meta_key="refund")["data"]["transactions"] == 1


def test_V2_a_metadata_boolean_compares_as_written(tmp_path: Path) -> None:
    """Verifier V2 (Low, a): Beancount's `reviewed: TRUE` is JSON `true` in the mirror; it compares as `TRUE`."""
    rig = Rig(
        tmp_path,
        [
            T("2026-01-01", "p", "yes", (P("Expenses:X", "1"), P("Assets:Bank", "-1")), meta={"reviewed": True}),
            T("2026-01-02", "p", "no", (P("Expenses:X", "1"), P("Assets:Bank", "-1")), meta={"reviewed": False}),
        ],
    )
    assert names(rig, meta_key="reviewed") == ["no", "yes"]
    assert names(rig, meta_key="reviewed", meta_value="TRUE") == ["yes"]
    assert names(rig, meta_key="reviewed", meta_value="FALSE") == ["no"]
    assert names(rig, meta_key="reviewed", meta_value="1") == []
    assert names(rig, text="true") == ["yes"]


def test_V3_an_entrys_line_number_is_never_matched(rig: Rig) -> None:
    """Verifier V3 (Low, c): `lineno` is Beancount's location, like `filename`. Line 30 is salary's, 41 a posting's."""
    assert listed(rig, text="30") == ["groceries"]  # S1045 (R2-D9): its 30.00 posting, never salary's line 30
    assert listed(rig, text="41") == []
    assert listed(rig, meta_key="lineno") == []
    assert listed(rig, meta_key="filename") == []


def mixed() -> list[T]:
    payees = ["b", "A", "a", "B", None, "", "ab", "AB", "c"]
    amounts = ["100", "100.00", "-100", "99.999999999999999999", "1" + "0" * 70, "5", None, "0", "-0.00"]
    return [
        T(
            f"2026-01-0{1 + i % 3}",
            payee,
            f"n{i}",
            (P("Expenses:X", amt), P("Assets:Bank", None if amt is None else "-1")),
        )
        for i, (payee, amt) in enumerate(zip(payees, amounts, strict=True))
    ]


def walk(rig: Rig, **params: Any) -> tuple[list[str], list[dict[str, Any]]]:
    out: list[str] = []
    pages: list[dict[str, Any]] = []
    p = dict(params)
    while True:
        data = rig.get("transactions.list", **p)["data"]
        pages.append(data)
        out += [b["narration"] for b in data["items"]]
        if data["next_cursor"] is None:
            return out, pages
        p = {**params, "cursor": data["next_cursor"]}


def walk_back(rig: Rig, cursor: str | None, **params: Any) -> list[str]:
    back: list[str] = []
    while cursor is not None:
        data = rig.get("transactions.list", **params, cursor=cursor)["data"]
        back = [b["narration"] for b in data["items"]] + back
        cursor = data["prev_cursor"]
    return back


@pytest.mark.parametrize("sort", ["date", "amount", "payee"])
@pytest.mark.parametrize("direction", ["asc", "desc"])
@pytest.mark.parametrize("limit", [1, 2, 4])
def test_every_sort_walks_both_ways_over_ties_case_and_null_keys(
    tmp_path: Path, sort: str, direction: str, limit: int
) -> None:
    """The verifier's missing case (Low, c): backward paging under every sort, with payees alike but for case, none
    and empty, amounts equal as numbers but not as text, a 71-digit amount and none."""
    rig = Rig(tmp_path, mixed())
    whole = listed(rig, sort=sort, direction=direction, limit=1000)
    assert len(whole) == 9
    forward, pages = walk(rig, sort=sort, direction=direction, limit=limit)
    assert forward == whole
    back = walk_back(rig, pages[-1]["prev_cursor"], sort=sort, direction=direction, limit=limit)
    assert back + [b["narration"] for b in pages[-1]["items"]] == whole


@pytest.mark.error_code("CURSOR_STALE")
def test_a_stale_prev_cursor_restarts_backwards(tmp_path: Path) -> None:
    rig = Rig(tmp_path, mixed())
    _, pages = walk(rig, limit=3)
    rig.swap(GEN2)
    _, code, details = refusal(rig.request("transactions.list", limit=3, cursor=pages[-1]["prev_cursor"]))
    assert code == ErrorCode.CURSOR_STALE
    again = rig.get("transactions.list", limit=3, cursor=details["restart_cursor"])
    assert again["meta"]["ledger_version"] == V2
    assert narrations(again) == [b["narration"] for b in pages[-2]["items"]]


@pytest.mark.error_code("CURSOR_STALE")
def test_a_keyless_amount_cursor_reads_on_both_ways_and_restarts(tmp_path: Path) -> None:
    """An amount over 64 characters is carried as no key and found again by its row."""
    big = "7" * 80
    txns = [T("2026-01-01", "p", f"n{i}", (P("Expenses:X", big), P("Assets:Bank", "-" + big))) for i in range(4)]
    txns.append(T("2026-01-01", "p", "small", (P("Expenses:X", "1"), P("Assets:Bank", "-1"))))
    rig = Rig(tmp_path, txns)
    for direction in ("asc", "desc"):
        whole = listed(rig, sort="amount", direction=direction)
        forward, pages = walk(rig, sort="amount", direction=direction, limit=1)
        assert forward == whole
        back = walk_back(rig, pages[-1]["prev_cursor"], sort="amount", direction=direction, limit=1)
        assert [*back, pages[-1]["items"][0]["narration"]] == whole
    _, pages = walk(rig, sort="amount", direction="desc", limit=1)
    rig.swap(GEN2)
    request = rig.request("transactions.list", sort="amount", direction="desc", limit=1, cursor=pages[1]["next_cursor"])
    _, code, details = refusal(request)
    assert code == ErrorCode.CURSOR_STALE
    again = rig.get("transactions.list", sort="amount", direction="desc", limit=1, cursor=details["restart_cursor"])
    assert narrations(again) == [pages[2]["items"][0]["narration"]]


# -- S0231 round 2 (verifier R2-1) -------------------------------------------------------------------------------------


def twins(meta_on_first: dict[str, Any]) -> list[T]:
    """Two transactions with the same id and the same metadata (a pad's two currencies), told apart by content only."""
    return [
        T(
            "2025-01-05",
            None,
            "first",
            (P("Assets:Bank", "100.00", meta=meta_on_first), P("Equity:Opening", "-100.00")),
            flag="P",
            id="pad-1",
            lineno=7,
        ),
        T(
            "2025-01-05",
            None,
            "second",
            (P("Assets:Bank", "50.00", "USD"), P("Equity:Opening", "-50.00", "USD")),
            flag="P",
            id="pad-1",
            lineno=7,
        ),
    ]


def test_text_in_one_twins_posting_meta_selects_that_twin_only(tmp_path: Path) -> None:
    """R2-1: the posting-metadata subquery tells twins apart by their content hash too."""
    rig = Rig(tmp_path, twins({"memo": "needle"}))
    assert names(rig, text="needle") == ["first"]
    assert rig.get("transactions.totals", text="needle")["data"]["transactions"] == 1


def test_meta_key_on_one_twins_posting_selects_that_twin_only(tmp_path: Path) -> None:
    rig = Rig(tmp_path, twins({"receipt": "r1"}))
    assert names(rig, meta_key="receipt") == ["first"]
    assert names(rig, meta_key="receipt", meta_value="r1") == ["first"]
    assert rig.get("transactions.totals", meta_key="receipt")["data"]["transactions"] == 1


def test_internal_automatic_flag_is_never_text_true(tmp_path: Path) -> None:
    """R2-1: Beancount's `__automatic__: True` on an interpolated posting is internal: never `TRUE` to a search."""
    txn = T("2025-01-05", "p", "auto", (P("Expenses:X", "1"), P("Assets:Bank", "-1", meta={"__automatic__": True})))
    rig = Rig(tmp_path, [txn])
    assert names(rig, text="true") == []
    assert names(rig, meta_key="__automatic__") == []


# -- S0234: the mirror's transaction ordinal, the key digest and the unbalanced mark -----------------------------------


def alike_twins() -> list[T]:
    """Two transactions alike in id, content hash and metadata (one place, one `id:`), differing in a leg: what a plugin
    can make (S0231's stated limit). Only the mirror's transaction ordinal tells them apart."""
    common: dict[str, Any] = {"id": "twin", "lineno": 7, "content": "2026-01-01|Cafe|lunch|-10 EUR|Assets:Bank"}
    return [
        T("2026-01-01", "Cafe", "lunch", (P("Expenses:Food", "10"), P("Assets:Bank", "-10")), **common),
        T("2026-01-01", "Cafe", "lunch", (P("Expenses:Fees", "10"), P("Assets:Bank", "-10")), **common),
    ]


def test_two_transactions_alike_in_id_hash_and_metadata_stay_two(tmp_path: Path) -> None:
    """S0234 (BL-0388): S0231 grouped by id, content hash and metadata, so these two were one transaction with four
    postings, and a filter on one leg selected both."""
    rig = Rig(tmp_path, alike_twins())
    page = rig.get("transactions.list")["data"]
    assert page["total"] == 2
    assert [[p["account"] for p in b["postings"]] for b in page["items"]] == [
        ["Expenses:Fees", "Assets:Bank"],
        ["Expenses:Food", "Assets:Bank"],
    ]
    fees = rig.get("transactions.list", account="Expenses:Fees")["data"]
    assert [[p["account"] for p in b["postings"]] for b in fees["items"]] == [["Expenses:Fees", "Assets:Bank"]]
    assert fees["total"] == 1
    for sort in ("date", "amount", "payee"):
        for limit in (1, 2):
            walked: list[str] = []
            params: dict[str, Any] = {"limit": limit, "sort": sort}
            while True:
                data = rig.get("transactions.list", **params)["data"]
                walked += [b["postings"][0]["account"] for b in data["items"]]
                if data["next_cursor"] is None:
                    break
                params = {"limit": limit, "sort": sort, "cursor": data["next_cursor"]}
            assert sorted(walked) == ["Expenses:Fees", "Expenses:Food"], (sort, limit)


def test_text_and_meta_in_one_alike_twin_select_that_twin_only(tmp_path: Path) -> None:
    twins = alike_twins()
    first = twins[0]
    marked = T(first.date, first.payee, first.narration, (P("Expenses:Food", "10", meta={"memo": "needle"}),
               P("Assets:Bank", "-10")), id="twin", lineno=7, content=first.content)  # fmt: skip
    rig = Rig(tmp_path, [marked, twins[1]])
    for params in ({"text": "needle"}, {"meta_key": "memo"}, {"meta_key": "memo", "meta_value": "needle"}):
        data = rig.get("transactions.list", **params)["data"]
        assert [[p["account"] for p in b["postings"]] for b in data["items"]] == [["Expenses:Food", "Assets:Bank"]]
        assert rig.get("transactions.totals", **params)["data"]["transactions"] == 1, params


OFF = [{"commodity": "EUR", "residual": "0.10", "tolerance": "0.005"}]


def test_each_block_carries_its_key_digest_and_unbalanced_mark(tmp_path: Path) -> None:
    """SQ2 (T8): the block's `key_digest` is the mirror's `transaction_key_digest` (null where no parsed entry stands);
    D17: `unbalanced` lists the commodities it is off in, null when it balances."""
    ledger = [
        T("2026-01-01", "A", "fine", (P("Expenses:Food", "1"), P("Assets:Bank", "-1"))),
        T("2026-01-02", "B", "off", (P("Expenses:Food", "1.10"), P("Assets:Bank", "-1.00")), unbalanced=OFF),
        T("2026-01-03", None, "pad", (P("Assets:Bank", "5"), P("Equity:Opening", "-5")), flag="P", key=None),
    ]
    rig = Rig(tmp_path, ledger)
    items = rig.get("transactions.list", sort="date", direction="asc")["data"]["items"]
    assert [(b["narration"], b["key_digest"], b["unbalanced"]) for b in items] == [
        ("fine", key_digest(ledger[0], 1), None),
        ("off", key_digest(ledger[1], 2), OFF),
        ("pad", None, None),
    ]
    assert all(len(b["key_digest"]) == 64 for b in items[:2])


def test_the_unbalanced_filter_selects_the_marked_transactions_only(tmp_path: Path) -> None:
    ledger = [
        T("2026-01-01", "A", "fine", (P("Expenses:Food", "1"), P("Assets:Bank", "-1"))),
        T("2026-01-02", "B", "off", (P("Expenses:Food", "1.10"), P("Assets:Bank", "-1.00")), unbalanced=OFF),
        T("2026-01-03", "C", "empty mark", (P("Expenses:Food", "1"), P("Assets:Bank", "-1")), unbalanced=[]),
        T("2026-01-04", "D", "off too", (P("Expenses:Fees", "2.10"), P("Assets:Bank", "-2.00")), unbalanced=OFF),
    ]
    rig = Rig(tmp_path, ledger)
    assert listed(rig, unbalanced="true") == ["off too", "empty mark", "off"]
    assert listed(rig, unbalanced="true", account="Expenses:Fees") == ["off too"]
    assert rig.get("transactions.list", unbalanced="true")["data"]["total"] == 3


@pytest.mark.parametrize("value", ["false", "0", "maybe"])
def test_the_unbalanced_filter_takes_true_only(tmp_path: Path, value: str) -> None:
    """@regression-guard: passes on 94b2e8ec, where `unbalanced` is an unknown field and refused alike; it pins that
    `false` is no filter value now that `true` is one."""
    rig = Rig(tmp_path, LEDGER)
    status, code, _ = refusal(rig.request("transactions.list", unbalanced=value))
    assert (status, code) == (422, ErrorCode.VALIDATION_FAILED)


# -- S0253 (BL-0397): the contract says `unbalanced` takes true only -------------------------------------------------


def _contract(name: str) -> tuple[dict[str, Any], dict[str, Any]]:
    root = Path(__file__).resolve().parents[3] / "contracts"
    ops: dict[str, Any] = json.loads((root / "operations.json").read_text())
    (op,) = [o for o in ops["operations"] if o["name"] == name]
    api: dict[str, Any] = json.loads((root / "openapi.json").read_text())
    params = api["paths"][f"/api/w/{{ws}}/ops/{name}"]["get"]["parameters"]
    (param,) = [p for p in params if p["name"] == "unbalanced"]
    return op["input"]["properties"]["unbalanced"], param["schema"]


@pytest.mark.parametrize("name", ["transactions.list", "transactions.totals"])
def test_the_contract_types_unbalanced_as_true_or_null(name: str) -> None:
    """S0234 verifier F4: the contract said boolean, so a generated client could send `false` and meet a 422."""
    for schema in _contract(name):
        assert schema["anyOf"] == [{"const": True, "type": "boolean"}, {"type": "null"}], schema


def test_the_filter_model_takes_true_and_the_query_strings_true_only() -> None:
    assert ListTransactions.model_validate({"unbalanced": True}).unbalanced is True
    assert ListTransactions.model_validate({"unbalanced": "true"}).unbalanced is True  # the query string's text
    for bad in (False, "false", "True", "1", "yes", 1, 1.0, 0, None):  # 1 and 1.0: round 1, F1 (JSON is not `true`)
        if bad is None:
            assert ListTransactions.model_validate({"unbalanced": None}).unbalanced is None
            continue
        with pytest.raises(ValueError, match="unbalanced"):
            ListTransactions.model_validate({"unbalanced": bad})


def test_each_posting_answers_how_it_was_written(tmp_path: Path) -> None:
    """S0318 (A-transactions TS1, R2-T2): each posting answers the mirror's as-written columns beside the booked ones:
    `source_index` (its place among the written postings), `price_written` (`@` or `@@` with the number as written:
    the total for `@@`), `cost_written` (`{}` or `{{}}` with its numbers, currency, date and label as written) and
    `auto` (the number left out). A posting with no written posting (a plugin's, a padding transaction's) answers null
    for each; the booked amounts are unchanged."""
    lot = json.dumps({"per": None, "total": "1000", "currency": "USD", "date": "2026-01-01", "label": "lot-a"})
    ledger = [
        T(
            "2026-03-01",
            "Broker",
            "buy",
            (
                P(
                    "Assets:Broker",
                    "10",
                    "HOOL",
                    cost=("100", "USD"),
                    price=("110", "USD"),
                    written=(0, "@@", "1100", "{{}}", lot, 0),
                ),
                P("Assets:Bank", "-1000", "USD", written=(1, None, None, None, None, 1)),
                P("Expenses:Fees", "0", "USD"),
            ),
        ),
    ]
    rig = Rig(tmp_path, ledger)
    (block,) = rig.get("transactions.list")["data"]["items"]
    first, bank, added = block["postings"]
    assert (first["price_amount"], first["cost_amount"]) == ("110", "100")  # booked: per unit
    assert first["source_index"] == 0
    assert first["price_written"] == {"form": "@@", "amount": "1100"}
    assert first["cost_written"] == {
        "form": "{{}}",
        "per": None,
        "total": "1000",
        "commodity": "USD",
        "date": "2026-01-01",
        "label": "lot-a",
    }
    assert first["auto"] is False
    assert (bank["source_index"], bank["price_written"], bank["cost_written"], bank["auto"]) == (1, None, None, True)
    assert (added["source_index"], added["price_written"], added["cost_written"], added["auto"]) == (None,) * 4


@pytest.mark.parametrize(
    "written",
    [
        pytest.param((0, None, None, None, None, 2), id="auto not 0 or 1"),
        pytest.param((0, None, None, "{}", None, 0), id="a cost form without its numbers"),
        pytest.param((0, None, None, None, '{"per": null}', 0), id="cost numbers without a form"),
        pytest.param((0, "@@@", "1", None, None, 0), id="an unknown price form"),
        pytest.param((None, "@", "1", None, None, None), id="facts with no index"),
    ],
)
def test_as_written_columns_not_of_their_shapes_are_a_mirror_the_list_cannot_read(
    tmp_path: Path, written: tuple[Any, ...]
) -> None:
    """S0318, verifier F3: the reader never guesses at a row the engine's build cannot make; the list answers
    MIRROR_UNAVAILABLE, never a posting with made-up facts. The near miss beside it reads."""
    good = T("2026-01-01", "A", "fine", (P("Expenses:Food", "1", written=(0, None, None, None, None, 0)),))
    assert Rig(tmp_path / "good", [good]).get("transactions.list")["data"]["items"][0]["postings"][0]["auto"] is False
    bad = T("2026-01-01", "A", "bad", (P("Expenses:Food", "1", written=written),))
    status, code, _ = refusal(Rig(tmp_path / "bad", [bad]).request("transactions.list"))
    assert (status, code) == (503, "MIRROR_UNAVAILABLE")


BOOK = [
    T("2026-11-01", "Statement", "opening", (P("Assets:Bank:Checking", "5000.00"), P("Equity:Opening", "-5000.00"))),
    T("2026-11-02", "Employer", "salary", (P("Assets:Bank:Checking", "3200.00"), P("Income:Salary", "-3200.00"))),
    T("2026-11-03", "Bank", "pocket", (P("Assets:Bank:Checking:Pocket", "100.00"), P("Income:Salary", "-100.00"))),
    T("2026-11-04", "Broker", "shares", (P("Assets:Bank:Checking", "3", "VTI"), P("Equity:Opening", "-3", "VTI"))),
    T("2026-11-08", "Corner Bakery", "bread", (P("Expenses:Food", "38.00"), P("Assets:Bank:Checking", "-38.00"))),
    T("2026-11-09", "Broker", "sold", (P("Assets:Bank:Checking", "-3", "VTI"), P("Equity:Opening", "3", "VTI"))),
    T("2026-11-10", "Me", "move", (P("Assets:Bank:Checking", "-50.00"), P("Assets:Bank:Checking:Pocket", "50.00"))),
]


def after(rig: Rig, **params: Any) -> list[tuple[str, str, Any]]:
    items = rig.get("transactions.list", sort="date", direction="asc", **params)["data"]["items"]
    return [(b["narration"], p["account"], p["balance_after"]) for b in items for p in b["postings"]]


def held(*pairs: tuple[str, str]) -> list[dict[str, str]]:
    return [{"commodity": c, "units": u} for c, u in pairs]


def test_one_account_answers_its_balance_with_sub_accounts_after_each_of_its_postings(tmp_path: Path) -> None:
    """S0319 (A-transactions TS32, B.2.2, R2-T9, R2-T10): with one exact account and the date sort, each of its own
    postings answers the balance of the account **with its sub-accounts** after it (the pocket's 100.00 counts), its
    own commodity first, then every other one held then (not zero); every other posting answers null."""
    rig = Rig(tmp_path, BOOK)
    got = after(rig, account="Assets:Bank:Checking")
    assert got == [
        ("opening", "Assets:Bank:Checking", held(("EUR", "5000.00"))),
        ("opening", "Equity:Opening", None),
        ("salary", "Assets:Bank:Checking", held(("EUR", "8200.00"))),
        ("salary", "Income:Salary", None),
        ("shares", "Assets:Bank:Checking", held(("VTI", "3"), ("EUR", "8300.00"))),
        ("shares", "Equity:Opening", None),
        ("bread", "Expenses:Food", None),
        ("bread", "Assets:Bank:Checking", held(("EUR", "8262.00"), ("VTI", "3"))),
        ("sold", "Assets:Bank:Checking", held(("VTI", "0"), ("EUR", "8262.00"))),  # its own commodity, even at zero
        ("sold", "Equity:Opening", None),
        ("move", "Assets:Bank:Checking", held(("EUR", "8212.00"))),  # VTI is no longer held
        ("move", "Assets:Bank:Checking:Pocket", None),  # the near miss: a sub-account's own posting, exact filter
    ]


def test_with_sub_accounts_the_sub_accounts_postings_answer_too(tmp_path: Path) -> None:
    rig = Rig(tmp_path, BOOK)
    got = after(rig, account="Assets:Bank:Checking", account_match="subtree")
    assert ("pocket", "Assets:Bank:Checking:Pocket", held(("EUR", "8300.00"))) in got
    assert ("pocket", "Income:Salary", None) in got
    assert ("move", "Assets:Bank:Checking:Pocket", held(("EUR", "8262.00"))) in got


def test_the_balance_counts_the_postings_other_filters_hide(tmp_path: Path) -> None:
    """R2-D2: a text filter hides the salary; the bakery's balance still counts it."""
    rig = Rig(tmp_path, BOOK)
    got = after(rig, account="Assets:Bank:Checking", text="Bakery")
    assert got == [
        ("bread", "Expenses:Food", None),
        ("bread", "Assets:Bank:Checking", held(("EUR", "8262.00"), ("VTI", "3"))),
    ]


@pytest.mark.parametrize(
    "params",
    [
        pytest.param({"sort": "amount"}, id="another sort"),
        pytest.param({"sort": "payee"}, id="the payee sort"),
    ],
)
def test_no_balance_under_another_sort(tmp_path: Path, params: dict[str, Any]) -> None:
    rig = Rig(tmp_path, BOOK)
    items = rig.get("transactions.list", account="Assets:Bank:Checking", **params)["data"]["items"]
    assert items
    assert all(p["balance_after"] is None for b in items for p in b["postings"])


def test_no_balance_without_an_account_filter_and_the_date_sort_descending_answers_it(tmp_path: Path) -> None:
    rig = Rig(tmp_path, BOOK)
    items = rig.get("transactions.list", sort="date")["data"]["items"]
    assert all(p["balance_after"] is None for b in items for p in b["postings"])
    newest = rig.get("transactions.list", sort="date", direction="desc", account="Assets:Bank:Checking")
    first = newest["data"]["items"][0]["postings"][0]
    assert first["balance_after"] == held(("EUR", "8212.00"))  # the near miss: newest first, the same figure


THREE = [
    T("2026-11-01", "A", "eur", (P("Assets:Broker", "10.00"), P("Equity:Opening", "-10.00"))),
    T("2026-11-02", "A", "vti", (P("Assets:Broker", "3", "VTI"), P("Equity:Opening", "-3", "VTI"))),
    T("2026-11-03", "A", "aapl", (P("Assets:Broker", "2", "AAPL"), P("Equity:Opening", "-2", "AAPL"))),
    T("2026-11-04", "A", "usd", (P("Assets:Broker", "1.00", "USD"), P("Equity:Opening", "-1.00", "USD"))),
]


def test_the_other_commodities_follow_by_code(tmp_path: Path) -> None:
    """Verifier F3 (B.2.2, Part A): the posting's own commodity first, then every other one held, by code."""
    got = after(Rig(tmp_path, THREE), account="Assets:Broker")
    assert got[-2] == ("usd", "Assets:Broker", held(("USD", "1.00"), ("AAPL", "2"), ("EUR", "10.00"), ("VTI", "3")))


@pytest.mark.parametrize("bad", ["abc", "NaN", "Infinity", "1E+3", " 5 ", "+5", "5.", "", "5\n"])
def test_a_balance_not_in_the_mirrors_notation_is_mirror_unavailable(tmp_path: Path, bad: str) -> None:
    """Verifier F4 (the brief: "a malformed row makes the list MIRROR_UNAVAILABLE, never a guessed balance"): the
    reader takes only the mirror's plain notation (`-?digits[.digits]`); the near miss, the same row as built, reads."""
    rig = Rig(tmp_path, THREE)
    assert after(rig, account="Assets:Broker")[0][2] == held(("EUR", "10.00"))
    con = sqlite3.connect(rig.folder / GEN1)
    con.execute("UPDATE m_running_balances SET units = ? WHERE account = 'Assets:Broker' AND posting_id = 1", (bad,))
    con.commit()
    con.close()
    status, code, _ = refusal(rig.request("transactions.list", sort="date", account="Assets:Broker"))
    assert (status, code) == (503, "MIRROR_UNAVAILABLE")


@pytest.mark.parametrize("bad", ["abc", "NaN", "1E+3", " 5 ", ""])
def test_a_cleared_balance_not_in_the_mirrors_notation_is_mirror_unavailable(tmp_path: Path, bad: str) -> None:
    """S0324 fix round 1 (verifier r2 F1): `balance_after` reads through `_sums_at`, so a malformed `cleared_units`
    refuses the list too (fail closed, S0319 brief), although the answer shows no cleared figure. The near miss, the
    same row as built, reads."""
    rig = Rig(tmp_path, THREE)
    assert after(rig, account="Assets:Broker")[0][2] == held(("EUR", "10.00"))
    con = sqlite3.connect(rig.folder / GEN1)
    con.execute(
        "UPDATE m_running_balances SET cleared_units = ? WHERE account = 'Assets:Broker' AND posting_id = 1", (bad,)
    )
    con.commit()
    con.close()
    status, code, _ = refusal(rig.request("transactions.list", sort="date", account="Assets:Broker"))
    assert (status, code) == (503, "MIRROR_UNAVAILABLE")
