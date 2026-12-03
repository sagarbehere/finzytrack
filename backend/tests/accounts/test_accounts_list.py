"""`accounts.list` (S0231; `design/specs/shared-layer.md` §5; S4's requirement SQ1).

Spec: SQ1 ("every declared account (an `open` directive) with `name`, `account_type` (the mirror's, ADR-0024),
`open_date`, `close_date | null`; implicit parents are not choices; by name; paged with `limit` up to 1000"), as §5 now
states it with the field named `account_kind` (the mirror's canonical kind); §5 "Paging" (both ways, the cursor within
the decoder's cap). The mirror is synthetic: its `accounts` table holds one row per `open` (the build's rule).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.ops.paging import MAX_CURSOR_CHARS
from app.platform.errors import ErrorCode
from tests.transactions.support import GEN2, Rig, refusal

pytestmark = [pytest.mark.op("accounts.list"), pytest.mark.cap("CAP-ACCT-TREE")]

ACCOUNTS: list[tuple[str, str | None, str, str | None]] = [
    ("Liabilities:Card", "Liabilities", "2020-01-01", None),
    ("Assets:Bank:Checking", "Assets", "2020-01-01", "2026-06-30"),
    ("Expenses:Food", "Expenses", "2021-03-04", None),
    ("Vermoegen:Depot", "Assets", "2022-01-01", None),
]


def names(data: dict[str, Any]) -> list[str]:
    return [a["name"] for a in data["items"]]


def test_every_declared_account_by_name_with_its_kind_and_dates(tmp_path: Path) -> None:
    rig = Rig(tmp_path, [], accounts=ACCOUNTS)
    data = rig.get("accounts.list")["data"]
    assert data["items"] == [
        {
            "name": "Assets:Bank:Checking",
            "account_kind": "Assets",
            "open_date": "2020-01-01",
            "close_date": "2026-06-30",
        },
        {"name": "Expenses:Food", "account_kind": "Expenses", "open_date": "2021-03-04", "close_date": None},
        {"name": "Liabilities:Card", "account_kind": "Liabilities", "open_date": "2020-01-01", "close_date": None},
        {"name": "Vermoegen:Depot", "account_kind": "Assets", "open_date": "2022-01-01", "close_date": None},
    ]
    assert "Assets:Bank" not in names(data)  # an implicit parent is not a declared account
    assert (data["next_cursor"], data["prev_cursor"], data["total"]) == (None, None, None)


def test_pages_walk_every_account_both_ways(tmp_path: Path) -> None:
    many = [(f"Expenses:A{i:04d}", "Expenses", "2020-01-01", None) for i in range(25)]
    rig = Rig(tmp_path, [], accounts=many)
    seen: list[str] = []
    last: dict[str, Any] = {}
    params: dict[str, Any] = {"limit": 10}
    while True:
        last = rig.get("accounts.list", **params)["data"]
        seen += names(last)
        if last["next_cursor"] is None:
            break
        params = {"limit": 10, "cursor": last["next_cursor"]}
    assert seen == [m[0] for m in many]
    back: list[str] = []
    cursor = last["prev_cursor"]
    while cursor is not None:
        data = rig.get("accounts.list", limit=10, cursor=cursor)["data"]
        back = names(data) + back
        cursor = data["prev_cursor"]
    assert back == seen[:20]


def test_a_limit_of_1000_is_served_and_1001_refused(tmp_path: Path) -> None:
    rig = Rig(tmp_path, [], accounts=ACCOUNTS)
    assert len(rig.get("accounts.list", limit=1000)["data"]["items"]) == 4
    assert refusal(rig.request("accounts.list", limit=1001))[1] == ErrorCode.VALIDATION_FAILED


@pytest.mark.error_code("CURSOR_STALE")
def test_the_longest_name_keeps_the_cursor_within_the_cap_and_a_stale_one_restarts(tmp_path: Path) -> None:
    long = "Assets:" + "\U0001f600" * 3000
    rig = Rig(
        tmp_path, [], accounts=[(long + "a", "Assets", "2020-01-01", None), (long + "b", "Assets", "2020-01-01", None)]
    )
    data = rig.get("accounts.list", limit=1)["data"]
    assert len(data["next_cursor"]) <= MAX_CURSOR_CHARS
    second = rig.get("accounts.list", limit=1, cursor=data["next_cursor"])["data"]
    assert names(second) == [long + "b"]
    assert len(second["prev_cursor"]) <= MAX_CURSOR_CHARS
    rig.swap(GEN2)
    _, code, details = refusal(rig.request("accounts.list", limit=1, cursor=data["next_cursor"]))
    assert code == ErrorCode.CURSOR_STALE
    assert names(rig.get("accounts.list", limit=1, cursor=details["restart_cursor"])["data"]) == [long + "b"]


@pytest.mark.error_code("CURSOR_MISMATCH")
def test_a_cursor_of_another_list_is_a_mismatch(tmp_path: Path) -> None:
    rig = Rig(tmp_path, [], accounts=ACCOUNTS)
    cursor = rig.get("accounts.list", limit=1)["data"]["next_cursor"]
    assert refusal(rig.request("transactions.list", cursor=cursor))[1] == ErrorCode.CURSOR_MISMATCH
