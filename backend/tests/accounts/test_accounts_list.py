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

import json
from pathlib import Path
from typing import Any

import pytest

from app.mirror.listing import NAME_KEY_CHARS
from app.ops.paging import MAX_CURSOR_CHARS
from app.platform.errors import ErrorCode
from tests.transactions.support import GEN1, GEN2, P, Rig, T, refusal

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


NO_EXTRAS: dict[str, Any] = {"currencies": None, "last_line": None, "bank_ids": []}


def place(name: str) -> dict[str, Any]:
    """The test's own reading of where `name` sits (S0329): its parent and its last part, by the test ledger's `:`
    (written out here, never taken from the code under test)."""
    up, _, last = name.rpartition(":")
    return {"parent": up or None, "segment": last}


def reconciled(kind: str | None) -> dict[str, Any]:
    """The test's own reading of the kinds a statement reconciles (MR6: Assets and Liabilities; S0337)."""
    return {"reconciled_kind": kind in {"Assets", "Liabilities"}}


def declared(name: str, kind: str, opened: str, closed: str | None) -> dict[str, Any]:
    return {
        "name": name,
        "account_kind": kind,
        **reconciled(kind),
        "declared": True,
        "open_date": opened,
        "close_date": closed,
        **NO_EXTRAS,
        **place(name),
    }


def parent(name: str, kind: str) -> dict[str, Any]:
    return {
        "name": name,
        "account_kind": kind,
        **reconciled(kind),
        "declared": False,
        "open_date": None,
        "close_date": None,
        **NO_EXTRAS,
        **place(name),
    }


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


# -- S0325 (A-accounts AC1c, T20): the tree's columns and search ----------------------------------------------------


def opened(name: str, kind: str, currencies: str = "[]", **meta: Any) -> dict[str, Any]:
    row: dict[str, Any] = {"name": name, "account_kind": kind, "open_date": "2020-01-01", "currencies_json": currencies}
    if meta:
        row["metadata_json"] = json.dumps({"filename": "/books/main.beancount", "lineno": 1, **meta})
    return row


BANKS = [
    opened(
        "Assets:Bank:Checking",
        "Assets",
        '["EUR", "USD"]',
        **{"account_number": "DE-12_34", "ofx-bank-id": "AB12  CD34", "account-type": "checking"},
    ),
    opened("Assets:Bank:Savings", "Assets", **{"ofx-bank-id": "4455", "account_number": "IBAN 99"}),
    opened("Assets:Cash", "Assets"),
    opened("Expenses:Food", "Expenses", **{"note": "AB12"}),
    opened("Liabilities:Card", "Liabilities", **{"ofx_bank_id": "777"}),
]
BANK_PARENTS = [
    ("Assets", "Assets"),
    ("Assets:Bank", "Assets"),
    ("Expenses", "Expenses"),
    ("Liabilities", "Liabilities"),
]
BANK_TXNS = [
    T("2026-01-02", None, "pay", (P("Assets:Bank:Checking", "-5.00"), P("Expenses:Food", "5.00"))),
    T(
        "2026-03-04",
        None,
        "fx",
        (P("Assets:Bank:Checking", "-2", commodity="USD"), P("Expenses:Food", "2", commodity="USD")),
    ),
    T("2027-05-06", None, "scheduled", (P("Assets:Bank:Savings", "-1.00"), P("Expenses:Food", "1.00"))),
]


def banks(tmp: Path) -> Rig:
    return Rig(tmp, BANK_TXNS, parents=BANK_PARENTS, extra={"m_accounts": BANKS})


def by_name(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {a["name"]: a for a in data["items"]}


def test_each_row_answers_its_currencies_last_line_and_bank_ids_as_found(tmp_path: Path) -> None:
    rows = by_name(banks(tmp_path).get("accounts.list")["data"])
    checking = rows["Assets:Bank:Checking"]
    assert checking["currencies"] == ["EUR", "USD"]
    assert checking["last_line"] == "2026-03-04"
    # the keys as found; an `ofx-bank-id` set gives one item per id (ADR-0026, 2026-12-11), in written order
    assert checking["bank_ids"] == [
        {"key": "account_number", "value": "DE-12_34"},
        {"key": "ofx-bank-id", "value": "AB12"},
        {"key": "ofx-bank-id", "value": "CD34"},
    ]
    assert rows["Assets:Bank:Savings"]["bank_ids"] == [
        {"key": "ofx-bank-id", "value": "4455"},
        {"key": "account_number", "value": "IBAN 99"},
    ]
    assert rows["Assets:Bank:Savings"]["currencies"] is None  # `[]`: any currency
    assert rows["Assets:Bank:Savings"]["last_line"] == "2027-05-06"  # scheduled lines count: the latest posting
    assert rows["Assets:Cash"]["last_line"] is None
    assert rows["Liabilities:Card"]["bank_ids"] == []  # not a bank-id key
    # a parent: its sub-accounts' latest line; no `open`, so no currencies and no bank ids
    assert (rows["Assets:Bank"]["last_line"], rows["Assets:Bank"]["currencies"]) == ("2027-05-06", None)
    assert rows["Assets"]["last_line"] == "2027-05-06"


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("bank", ["Assets:Bank", "Assets:Bank:Checking", "Assets:Bank:Savings"]),  # ASCII case ignored
        ("D3", ["Assets:Bank:Checking"]),  # inside an ofx-bank-id element
        ("cd34", ["Assets:Bank:Checking"]),  # ASCII case ignored
        ("4455", ["Assets:Bank:Savings"]),  # a number Beancount read as a Decimal: the mirror's text
        ("iban 9", ["Assets:Bank:Savings"]),
        ("B_2", []),  # `_` is literal, not "any character" (which would match AB12)
        ("12_34", ["Assets:Bank:Checking"]),
        ("AB12", ["Assets:Bank:Checking"]),  # not Food's `note`: only bank ids are searched
        ("777", []),  # `ofx_bank_id` is no bank-id key
        ("checking", ["Assets:Bank:Checking"]),  # the name, not the `account-type` value
        ("%", []),
    ],
)
def test_text_finds_names_and_bank_ids(tmp_path: Path, text: str, found: list[str]) -> None:
    assert names(banks(tmp_path).get("accounts.list", text=text)["data"]) == found


def test_a_filtered_list_pages_both_ways_and_its_cursor_is_bound_to_its_text(tmp_path: Path) -> None:
    rig = banks(tmp_path)
    first = rig.get("accounts.list", text="assets", limit=1)["data"]
    seen = names(first)
    data = first
    while data["next_cursor"] is not None:
        data = rig.get("accounts.list", text="assets", limit=1, cursor=data["next_cursor"])["data"]
        seen += names(data)
    assert seen == ["Assets", "Assets:Bank", "Assets:Bank:Checking", "Assets:Bank:Savings", "Assets:Cash"]
    back: list[str] = []
    cursor = data["prev_cursor"]
    while cursor is not None:
        page = rig.get("accounts.list", text="assets", limit=1, cursor=cursor)["data"]
        back = names(page) + back
        cursor = page["prev_cursor"]
    assert back == seen[:-1]
    # the first page has nothing before it, the last nothing after it: the filter bounds both edges
    assert (first["prev_cursor"], data["next_cursor"]) == (None, None)
    other = rig.request("accounts.list", text="bank", limit=1, cursor=first["next_cursor"])
    assert refusal(other)[1] == ErrorCode.CURSOR_MISMATCH
    plain = rig.request("accounts.list", limit=1, cursor=first["next_cursor"])
    assert refusal(plain)[1] == ErrorCode.CURSOR_MISMATCH


def test_an_empty_text_is_refused(tmp_path: Path) -> None:
    rig = banks(tmp_path)
    assert names(rig.get("accounts.list", text="a")["data"])  # its near miss: one character is a search
    status, code, _ = refusal(rig.request("accounts.list", text=""))
    assert (status, code) == (422, ErrorCode.VALIDATION_FAILED)


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE m_accounts SET currencies_json = '{\"EUR\": 1}' WHERE name = 'Assets:Cash'",
        "UPDATE m_accounts SET currencies_json = '[1]' WHERE name = 'Assets:Cash'",
        "UPDATE m_accounts SET metadata_json = '[]' WHERE name = 'Assets:Cash'",
    ],
)
def test_a_row_not_of_its_columns_kind_is_never_listed(tmp_path: Path, sql: str) -> None:
    import sqlite3

    rig = banks(tmp_path)
    con = sqlite3.connect(rig.folder / GEN1)
    con.execute(sql)
    con.commit()
    con.close()
    status, code, _ = refusal(rig.request("accounts.list"))
    assert (status, code) == (503, ErrorCode.MIRROR_UNAVAILABLE)


def test_a_filtered_page_says_more_only_when_a_match_lies_beyond(tmp_path: Path) -> None:
    # "bank" matches three names between ones it does not match (`Assets` before them, `Assets:Cash` and the rest
    # after): read back from the last match, a page ends where the matches end, never at a name the filter leaves out.
    rig = banks(tmp_path)
    pages = [rig.get("accounts.list", text="bank", limit=1)["data"]]
    while pages[-1]["next_cursor"] is not None:
        pages.append(rig.get("accounts.list", text="bank", limit=1, cursor=pages[-1]["next_cursor"])["data"])
    assert [names(p) for p in pages] == [["Assets:Bank"], ["Assets:Bank:Checking"], ["Assets:Bank:Savings"]]
    middle = rig.get("accounts.list", text="bank", limit=1, cursor=pages[2]["prev_cursor"])["data"]
    assert names(middle) == ["Assets:Bank:Checking"]
    first = rig.get("accounts.list", text="bank", limit=1, cursor=middle["prev_cursor"])["data"]
    assert names(first) == ["Assets:Bank"]
    assert first["prev_cursor"] is None  # `Assets` comes before, but the filter leaves it out
    assert first["next_cursor"] is not None
    back_from_end = rig.get("accounts.list", text="bank", limit=2, cursor=pages[2]["prev_cursor"])["data"]
    assert names(back_from_end) == ["Assets:Bank", "Assets:Bank:Checking"]
    assert back_from_end["prev_cursor"] is None


# -- S0329 (A-accounts UI1a): where each account sits, for the tree -------------------------------------------------


def test_each_row_names_its_parent_and_the_part_of_its_name_the_tree_shows(tmp_path: Path) -> None:
    """The window may not take a name apart (EP-23, ADR-0024; B.5's must-not-pass "a parent built by the window"):
    each row says its parent (null for a root) and its last part, found among the listed names as `accounts.balances`
    finds them (the mirror reads' one reading of the separator)."""
    rows = by_name(banks(tmp_path).get("accounts.list")["data"])
    assert (rows["Assets"]["parent"], rows["Assets"]["segment"]) == (None, "Assets")
    assert (rows["Assets:Bank"]["parent"], rows["Assets:Bank"]["segment"]) == ("Assets", "Bank")
    assert (rows["Assets:Bank:Checking"]["parent"], rows["Assets:Bank:Checking"]["segment"]) == (
        "Assets:Bank",
        "Checking",
    )
    assert (rows["Assets:Cash"]["parent"], rows["Assets:Cash"]["segment"]) == ("Assets", "Cash")


def test_a_parent_is_never_a_name_that_only_starts_alike_and_non_ascii_names_keep_their_parts(tmp_path: Path) -> None:
    accounts = [
        ("Assets:Ba", "Assets", "2020-01-01", None),
        ("Assets:Bank", "Assets", "2020-01-01", None),
        ("Assets:Bank-X", "Assets", "2020-01-01", None),
        ("Assets:Bank:Y", "Assets", "2020-01-01", None),
        ("Assets:Bänk:Girö€:Ünter", "Assets", "2020-01-01", "2026-01-01"),
    ]
    parents = [("Assets", "Assets"), ("Assets:Bänk", "Assets"), ("Assets:Bänk:Girö€", "Assets")]
    rows = by_name(Rig(tmp_path, [], accounts=accounts, parents=parents).get("accounts.list")["data"])
    assert {n: (r["parent"], r["segment"]) for n, r in rows.items()} == {
        "Assets": (None, "Assets"),
        "Assets:Ba": ("Assets", "Ba"),
        "Assets:Bank": ("Assets", "Bank"),
        "Assets:Bank-X": ("Assets", "Bank-X"),
        "Assets:Bank:Y": ("Assets:Bank", "Y"),
        "Assets:Bänk": ("Assets", "Bänk"),
        "Assets:Bänk:Girö€": ("Assets:Bänk", "Girö€"),
        "Assets:Bänk:Girö€:Ünter": ("Assets:Bänk:Girö€", "Ünter"),
    }


def test_a_filtered_page_names_parents_it_does_not_list(tmp_path: Path) -> None:
    """A search lists the matches only; each still names its parent among every listed name, so the window can draw
    the match under its ancestors."""
    rows = by_name(banks(tmp_path).get("accounts.list", text="CD34")["data"])
    assert list(rows) == ["Assets:Bank:Checking"]
    assert (rows["Assets:Bank:Checking"]["parent"], rows["Assets:Bank:Checking"]["segment"]) == (
        "Assets:Bank",
        "Checking",
    )


def test_a_custom_root_is_a_root_whatever_its_kind(tmp_path: Path) -> None:
    rows = by_name(Rig(tmp_path, [], accounts=ACCOUNTS, parents=PARENTS).get("accounts.list")["data"])
    assert (rows["Vermoegen"]["parent"], rows["Vermoegen"]["segment"]) == (None, "Vermoegen")
    assert (rows["Vermoegen:Depot"]["parent"], rows["Vermoegen:Depot"]["segment"]) == ("Vermoegen", "Depot")


# -- S0337 (A-accounts UI1b): which rows take the reconciliation marker -----------------------------------------------


def test_reconciled_kind_is_true_on_assets_and_liabilities_only_whatever_the_root_is_called(tmp_path: Path) -> None:
    """[CAP-ACCT-TREE] The marker shows only on Assets and Liabilities rows (A-accounts MR6, the owner's pick (a)), and
    the window may not compare a kind's name (EP-23): each row says whether it is of a kind a statement reconciles.
    A custom-named root of kind Assets (`Vermoegen`), an undeclared parent and a closed account count; Equity, Income,
    Expenses and a root of no known kind do not. Must not pass: a flag read from the root's name."""
    accounts = [
        *ACCOUNTS,
        ("Equity:Opening", "Equity", "2020-01-01", None),
        ("Income:Salary", "Income", "2020-01-01", None),
        ("Odd:Thing", None, "2020-01-01", None),
    ]
    parents = [*PARENTS, ("Equity", "Equity"), ("Income", "Income"), ("Odd", None)]
    rows = by_name(Rig(tmp_path, [], accounts=accounts, parents=parents).get("accounts.list")["data"])
    assert {n: r["reconciled_kind"] for n, r in rows.items()} == {
        "Assets": True,
        "Assets:Bank": True,
        "Assets:Bank:Checking": True,
        "Equity": False,
        "Equity:Opening": False,
        "Expenses": False,
        "Expenses:Food": False,
        "Income": False,
        "Income:Salary": False,
        "Liabilities": True,
        "Liabilities:Card": True,
        "Odd": False,
        "Odd:Thing": False,
        "Vermoegen": True,
        "Vermoegen:Depot": True,
    }
