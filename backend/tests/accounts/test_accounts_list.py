"""`accounts.list` (S0231; `design/specs/shared-layer.md` §5; S4's requirement SQ1).

Spec: SQ1 as amended by the owner, 2026-12-05 (S0243, BL-0421: "Parents in the list (Recommended)"): each parent
of a declared account with no `open` of its own is listed too, `declared: false`, with no dates. First written:
SQ1 ("every declared account (an `open` directive) with `name`, `account_type` (the mirror's, ADR-0024),
`open_date`, `close_date | null`; implicit parents are not choices; by name; paged with `limit` up to 1000"), as §5 now
states it with the field named `account_kind` (the mirror's canonical kind); §5 "Paging" (both ways, the cursor within
the decoder's cap). The mirror is synthetic: its `accounts` table holds one row per `open` (the build's rule), its
`account_parents` table the parents the build derives (`engine/tests/mirror/test_account_parents.py`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.mirror.listing import NAME_KEY_CHARS
from app.ops.paging import MAX_CURSOR_CHARS
from app.platform.errors import ErrorCode
from tests.transactions.support import GEN1, GEN2, Rig, refusal

pytestmark = [pytest.mark.op("accounts.list"), pytest.mark.cap("CAP-ACCT-TREE")]

ACCOUNTS: list[tuple[str, str | None, str, str | None]] = [
    ("Liabilities:Card", "Liabilities", "2020-01-01", None),
    ("Assets:Bank:Checking", "Assets", "2020-01-01", "2026-06-30"),
    ("Expenses:Food", "Expenses", "2021-03-04", None),
    ("Vermoegen:Depot", "Assets", "2022-01-01", None),
]
PARENTS: list[tuple[str, str | None]] = [
    ("Assets", "Assets"),
    ("Assets:Bank", "Assets"),
    ("Expenses", "Expenses"),
    ("Liabilities", "Liabilities"),
    ("Vermoegen", "Assets"),
]


def names(data: dict[str, Any]) -> list[str]:
    return [a["name"] for a in data["items"]]


def declared(name: str, kind: str, opened: str, closed: str | None) -> dict[str, Any]:
    return {"name": name, "account_kind": kind, "declared": True, "open_date": opened, "close_date": closed}


def parent(name: str, kind: str) -> dict[str, Any]:
    return {"name": name, "account_kind": kind, "declared": False, "open_date": None, "close_date": None}


def test_every_declared_account_and_parent_by_name_with_its_kind(tmp_path: Path) -> None:
    rig = Rig(tmp_path, [], accounts=ACCOUNTS, parents=PARENTS)
    data = rig.get("accounts.list")["data"]
    assert data["items"] == [
        parent("Assets", "Assets"),
        parent("Assets:Bank", "Assets"),
        # every child of `Assets:Bank` is closed: the parent has no dates, never "closed" (S0243)
        declared("Assets:Bank:Checking", "Assets", "2020-01-01", "2026-06-30"),
        parent("Expenses", "Expenses"),
        declared("Expenses:Food", "Expenses", "2021-03-04", None),
        parent("Liabilities", "Liabilities"),
        declared("Liabilities:Card", "Liabilities", "2020-01-01", None),
        parent("Vermoegen", "Assets"),
        declared("Vermoegen:Depot", "Assets", "2022-01-01", None),
    ]
    assert (data["next_cursor"], data["prev_cursor"], data["total"]) == (None, None, None)


def test_a_ledger_with_no_parents_lists_its_declared_accounts_alone(tmp_path: Path) -> None:
    rig = Rig(tmp_path, [], accounts=ACCOUNTS)
    assert [a["declared"] for a in rig.get("accounts.list")["data"]["items"]] == [True] * 4


@pytest.mark.parametrize("limit", [1, 2, 3, 4])
def test_pages_walk_declared_accounts_and_parents_in_one_order_both_ways(tmp_path: Path, limit: int) -> None:
    rig = Rig(tmp_path, [], accounts=ACCOUNTS, parents=PARENTS)
    whole = names(rig.get("accounts.list")["data"])
    seen: list[str] = []
    last: dict[str, Any] = {}
    params: dict[str, Any] = {"limit": limit}
    while True:
        last = rig.get("accounts.list", **params)["data"]
        seen += names(last)
        if last["next_cursor"] is None:
            break
        params = {"limit": limit, "cursor": last["next_cursor"]}
    assert seen == whole
    back: list[str] = []
    cursor = last["prev_cursor"]
    while cursor is not None:
        data = rig.get("accounts.list", limit=limit, cursor=cursor)["data"]
        back = names(data) + back
        cursor = data["prev_cursor"]
    assert back == whole[: len(whole) - len(names(last))]


def test_a_parent_and_a_declared_account_sharing_the_sort_key_page_apart(tmp_path: Path) -> None:
    # Names alike in their first NAME_KEY_CHARS characters sort by their row; a parent's row never equals a declared
    # account's, so a page boundary between them loses and repeats nothing (both directions).
    long = "Assets:" + "x" * NAME_KEY_CHARS
    accounts = [(long + ":b", "Assets", "2020-01-01", None), (long + ":a", "Assets", "2020-01-01", None)]
    parents = [("Assets", "Assets"), (long, "Assets")]
    rig = Rig(tmp_path, [], accounts=accounts, parents=parents)
    whole = names(rig.get("accounts.list")["data"])
    assert sorted(whole) == sorted(["Assets", long, long + ":a", long + ":b"])
    for limit in (1, 2, 3):
        seen: list[str] = []
        params: dict[str, Any] = {"limit": limit}
        while True:
            data = rig.get("accounts.list", **params)["data"]
            seen += names(data)
            if data["next_cursor"] is None:
                break
            params = {"limit": limit, "cursor": data["next_cursor"]}
        assert seen == whole, limit
        back: list[str] = []
        cursor: str | None = data["prev_cursor"]
        while cursor is not None:
            page = rig.get("accounts.list", limit=limit, cursor=cursor)["data"]
            back = names(page) + back
            cursor = page["prev_cursor"]
        assert back + names(data) == whole, limit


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
    with_parents = Rig(tmp_path / "p", [], accounts=ACCOUNTS, parents=PARENTS)
    assert len(with_parents.get("accounts.list", limit=1000)["data"]["items"]) == 9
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


def test_a_mirror_without_the_parents_table_is_unavailable_never_a_list_without_parents(tmp_path: Path) -> None:
    # A generation built before S0243 has no `m_account_parents`; it is stale by its `export_version`, and read
    # anyway it is no mirror of this build, never an answer that silently lacks the parents.
    import sqlite3

    rig = Rig(tmp_path, [], accounts=ACCOUNTS, parents=PARENTS)
    con = sqlite3.connect(rig.folder / GEN1)
    con.execute("DROP TABLE m_account_parents")
    con.commit()
    con.close()
    status, code, _ = refusal(rig.request("accounts.list"))
    assert (status, code) == (503, ErrorCode.MIRROR_UNAVAILABLE)
