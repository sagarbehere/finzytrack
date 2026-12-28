"""The Transactions search, widened (S1045, A-transactions TS11; R2-D9, B-J31, B-J18).

Spec: `design/specs/verticals/A-transactions.md` Part A "Filter bar" [R2-D9]: the text field also matches **amounts**
(a number typed, such as `84.30` or `84.3`, finds any posting of that amount in either sign), **account names** of any
posting, **tags** and **links**; [B-J31]: it never matches the values of identity keys (`import-key`, `external_id`,
`ofx_id`, INV-21). A number is read as the app writes numbers (ADR-0023 amendment: `.` decimal mark, `,` group
separator), so `1,234.50` is a number and `1.234,50` only text. "Layout and columns" [B-J18]: the transaction's own
`memo` (else its `ofx_memo`, INV-21 (a)) is answered with the block, for the Memo cell's fallback. Every case that must
pass sits beside its near miss (EP-29). The mirror is synthetic (`tests/transactions/support.py`; INV-23).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from app.mirror.listing import _SEARCHED, BANK_ID_KEYS, IDENTITY_KEYS  # pyright: ignore[reportPrivateUsage]
from app.transactions.fold import IMPORT_KEYS
from tests.transactions.support import P, Rig, T

pytestmark = [
    pytest.mark.op("transactions.list"),
    pytest.mark.cap("CAP-TXN-QUERY"),
    pytest.mark.cap("CAP-TXN-QUICKFIND"),
]

LEDGER: list[T] = [
    T("2026-01-05", "Market Hall", "weekly shop", (P("Expenses:Food:Groceries", "84.30"), P("Assets:Bank", "-84.30"))),
    T("2026-01-06", "Corner Bakery", "cake", (P("Expenses:Food:Bakery", "184.30"), P("Assets:Bank", "-184.30"))),
    T("2026-01-07", "Refund desk", "returned", (P("Assets:Bank", "84.3"), P("Income:Refunds", "-84.3"))),
    T("2026-01-08", "Landlord", "rent", (P("Expenses:Home:Rent", "1234.50"), P("Assets:Bank", "-1234.50"))),
    T(
        "2026-01-09",
        "Broker",
        "big transfer",
        (P("Assets:Broker", "123456.00", "INR"), P("Assets:Bank:INR", "-123456.00", "INR")),
    ),
    T(
        "2026-01-10",
        "Seaside Hotel",
        "two nights",
        (P("Expenses:Travel:Lodging", "612.00"), P("Liabilities:Card", "-612.00")),
        tags=("trip", "summer"),
        links=("lease-2026",),
    ),
    T(
        "2026-01-11",
        "Bank",
        "imported",
        (P("Expenses:Misc", "7.00", meta={"ofx_id": "FIT-PAIR-0077"}), P("Assets:Bank", "-7.00")),
        meta={"import-key": "v1:zq81kx", "external_id": "EXT-55a9", "note": "kept note"},
    ),
    T(
        "2026-01-12",
        "Shop",
        "with a memo",
        (P("Expenses:Misc", "3.00"), P("Assets:Bank", "-3.00", meta={"memo": "on the card"})),
        meta={"memo": "Imported memo"},
    ),
    T(
        "2026-01-13",
        "Shop",
        "legacy memo",
        (P("Expenses:Misc", "2.00"), P("Assets:Bank", "-2.00")),
        meta={"ofx_memo": "Old OFX memo"},
    ),
    T("2026-01-14", "Shop", "no units", (P("Expenses:Misc", "5.00"), P("Assets:Bank", None))),
]


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path, LEDGER)


def found(rig: Rig, **params: Any) -> list[str]:
    return sorted(b["narration"] for b in rig.get("transactions.list", **params)["data"]["items"])


# -- amounts (R2-D9) ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("84.30", ["returned", "weekly shop"]),  # either sign, any written scale
        ("84.3", ["returned", "weekly shop"]),
        ("84.300", ["returned", "weekly shop"]),
        ("-84.30", ["returned", "weekly shop"]),  # the sign typed is ignored: either sign
        ("+84.30", ["returned", "weekly shop"]),
        ("\u221284.30", ["returned", "weekly shop"]),  # the real minus sign the app draws
        ("184.30", ["cake"]),  # equal, never a substring: 84.30 is not inside 184.30's match
        ("84", []),  # 84 is not 84.30
        ("1,234.50", ["rent"]),  # grouped as the app writes it (ADR-0023)
        ("1234.5", ["rent"]),
        ("1,23,456.00", ["big transfer"]),  # lakh grouping (INR)
        ("123,456", ["big transfer"]),
        ("1.234,50", []),  # not the app's notation: only text, which nothing holds
        ("12,34", []),  # no grouping the app writes: only text, never 1234
        ("1,2345", []),
        ("612", ["two nights"]),
        ("84.30 ", ["returned", "weekly shop"]),  # V4: spaces around the number are ignored
        (" -84.30", ["returned", "weekly shop"]),
        ("007", []),  # V4: a leading zero is not the app's notation (7.00 is in the ledger): only text
        ("07.00", []),
        ("0,612", []),  # a leading zero in a group: not 612 (two nights)
    ],
)
def test_a_typed_number_finds_postings_of_that_amount_in_either_sign(rig: Rig, text: str, expected: list[str]) -> None:
    assert found(rig, text=text) == expected


def test_a_number_still_matches_as_text_too(tmp_path: Path) -> None:
    """The amount match is added to the text match, never in place of it: an invoice number in a narration is still
    found."""
    rig = Rig(
        tmp_path,
        [
            T("2026-01-01", "p", "invoice 4471", (P("Expenses:X", "1.00"), P("Assets:Bank", "-1.00"))),
            T("2026-01-02", "p", "other", (P("Expenses:X", "4471"), P("Assets:Bank", "-4471"))),
            T("2026-01-03", "p", "none", (P("Expenses:X", "2"), P("Assets:Bank", "-2"))),
        ],
    )
    assert found(rig, text="4471") == ["invoice 4471", "other"]


def test_a_split_is_found_by_its_bank_line_only_in_the_negative(tmp_path: Path) -> None:
    """V2: a split purchase has no posting of +84.30, only the bank's -84.30: the typed statement amount finds it in
    either sign (the `ABS` of the amount clause)."""
    rig = Rig(
        tmp_path,
        [
            T(
                "2026-01-05",
                "Market",
                "split",
                (P("Expenses:A", "50.00"), P("Expenses:B", "34.30"), P("Assets:Bank", "-84.30")),
            ),
            T("2026-01-06", "Market", "other", (P("Expenses:A", "50.00"), P("Assets:Bank", "-50.00"))),
        ],
    )
    assert found(rig, text="84.30") == ["split"]
    assert found(rig, text="-84.30") == ["split"]
    assert found(rig, text="34.3") == ["split"]


def test_a_posting_without_units_is_never_an_amount_match(rig: Rig) -> None:
    assert found(rig, text="0.00") == []
    assert found(rig, text="5") == ["no units"]


# -- account names, tags, links (R2-D9) --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("lodging", ["two nights"]),  # an account name, any case, anywhere in it
        ("food:", ["cake", "weekly shop"]),
        ("Liabilities:Card", ["two nights"]),
        ("summ", ["two nights"]),  # a tag
        ("lease-20", ["two nights"]),  # a link
        ("Expenses:Nowhere", []),
        ("#trip", ["two nights"]),  # V3: a tag as the ledger and the grid write it
        ("#summ", ["two nights"]),
        ("^lease-2026", ["two nights"]),  # a link as written
        ("#lease-2026", []),  # `#` names a tag, never a link
        ("^trip", []),  # `^` names a link, never a tag
        ("#", []),  # a mark alone is only text
    ],
)
def test_account_names_tags_and_links_are_searched(rig: Rig, text: str, expected: list[str]) -> None:
    assert found(rig, text=text) == expected


def test_the_account_matched_by_text_may_be_any_posting_not_the_filtered_one(rig: Rig) -> None:
    """Text selects a transaction (shared-layer §5): the account filter holds on one posting (Assets:Bank), the text
    on another (Expenses:Food:Groceries)."""
    assert found(rig, account="Assets:Bank", text="groceries") == ["weekly shop"]
    assert found(rig, account="Expenses:Food:Groceries", text="assets:bank") == ["weekly shop"]


# -- identity keys (B-J31) ---------------------------------------------------------------------------------------------


def test_identity_keys_are_one_set_with_the_folds() -> None:
    assert frozenset({"import-key", "external_id", "ofx_id"}) == IDENTITY_KEYS
    assert IMPORT_KEYS == IDENTITY_KEYS
    skipped = re.findall(r"'([^']+)'", _SEARCHED.split("AND j.key NOT IN", 1)[1])
    assert frozenset(skipped) == IDENTITY_KEYS  # the SQL's literal names the same set


def test_the_accounts_search_reads_no_identity_key() -> None:
    """V7: B-J31's skip is the transactions search's rule; `accounts.list`'s `text` reads names and bank ids only
    (`BANK_ID_KEYS`), a set apart from the identity keys, so the skip leaves its answers as they were
    (`tests/accounts/test_accounts_list.py` `test_text_finds_names_and_bank_ids`, unchanged)."""
    assert not set(BANK_ID_KEYS) & IDENTITY_KEYS


@pytest.mark.parametrize("text", ["zq81kx", "EXT-55a9", "FIT-PAIR"])
def test_identity_key_values_are_never_searched(rig: Rig, text: str) -> None:
    assert found(rig, text=text) == []


def test_other_metadata_of_the_same_transaction_is_still_searched(rig: Rig) -> None:
    assert found(rig, text="kept note") == ["imported"]


def test_the_metadata_filter_still_reads_identity_keys(rig: Rig) -> None:
    """B-J31 is the search box's rule only: `meta_key` and `meta_value` find any key the user names."""
    assert found(rig, meta_key="import-key") == ["imported"]
    assert found(rig, meta_key="external_id", meta_value="EXT-55a9") == ["imported"]
    assert found(rig, meta_key="ofx_id") == ["imported"]


# -- one selection for the list and the totals -------------------------------------------------------------------------


@pytest.mark.parametrize("text", ["84.30", "lodging", "summ", "zq81kx"])
def test_the_totals_select_what_the_list_selects(rig: Rig, text: str) -> None:
    listed = rig.get("transactions.list", text=text)["data"]["total"]
    totals = rig.get("transactions.totals", text=text)["data"]["transactions"]
    assert listed == totals


# -- the transaction's memo (B-J18) ------------------------------------------------------------------------------------


def blocks(rig: Rig) -> dict[str, dict[str, Any]]:
    return {b["narration"]: b for b in rig.get("transactions.list", limit=100)["data"]["items"]}


def test_the_block_answers_the_transactions_own_memo(rig: Rig) -> None:
    got = blocks(rig)
    assert got["with a memo"]["memo"] == "Imported memo"
    assert got["with a memo"]["postings"][1]["memo"] == "on the card"  # the posting's own stays its own
    assert got["with a memo"]["postings"][0]["memo"] is None
    assert got["legacy memo"]["memo"] == "Old OFX memo"  # INV-21 (a): ofx_memo is an alias of memo
    assert got["weekly shop"]["memo"] is None
    assert got["imported"]["memo"] is None  # other metadata is not a memo
