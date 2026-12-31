"""`transactions.of_targets` (S1067, A-transactions TS19a; R2-D8 "Draft rows the filters hide"; the journal's I4).

The window holds a draft whose rows it names by reference `(id, content_hash)`; it must say how many of them the
filters do not select ("42 transactions changed (5 not shown by these filters)") and show only the draft's rows ("Show
draft only"). Both are stated by the server, never inferred from the pages the window has loaded: this query answers,
for each transaction the references name, the transaction as `transactions.list` gives it and whether the filters
select it, at one ledger version.

The oracle is `transactions.list` itself: a transaction is `selected` exactly when the list with the same filters
holds it (the spec's "every filter selects transactions", shared-layer §5), and each answered transaction equals the
list's block for it. Must not pass: a transaction the filters do not select answered as selected; a reference that
names nothing answered; a reference answered twice; the query offered to AI apps (it serves the window's draft only).
The mirror is synthetic (`tests/transactions/support.py`, INV-23).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.transactions.operations import OPERATIONS
from tests.api.support import body, client, create_app
from tests.transactions.support import V1, K, P, Rig, T

pytestmark = [pytest.mark.op("transactions.of_targets"), pytest.mark.cap("CAP-TXN-MODIFIED")]

LEDGER: list[T] = [
    T("2026-01-05", "Cafe", "lunch", (P("Expenses:Food", "10.50"), P("Assets:Bank", "-10.50"))),
    T("2026-01-10", "Shop", "groceries", (P("Expenses:Groceries", "70.00"), P("Assets:Bank", "-70.00"))),
    T("2026-02-01", "Employer", "salary", (P("Assets:Bank", "1000"), P("Income:Salary", "-1000")), tags=("work",)),
    T("2026-02-03", "Bistro", "dinner", (P("Expenses:Food", "42.00"), P("Liabilities:Card", "-42.00"))),
    # two written entries with one reference (BL-0059: a copied block with a copied id): both are answered
    T("2026-03-01", "Twin", "copy", (P("Expenses:Food", "1.00"), P("Assets:Bank", "-1.00")), id="twin", content="twin"),
    T("2026-03-01", "Twin", "copy", (P("Expenses:Food", "1.00"), P("Assets:Bank", "-1.00")), id="twin", content="twin"),
]


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path, LEDGER)


def post(rig: Rig, data: dict[str, Any]) -> Any:
    app = create_app(lambda: rig.container)
    return client(app, raise_app_exceptions=False).request("POST", f"/api/w/{K}/ops/transactions.of_targets", json=data)


def answer(rig: Rig, targets: list[dict[str, str]], **filters: Any) -> dict[str, Any]:
    r = post(rig, {"targets": targets, "filters": filters})
    assert r.status_code == 200, r.text
    return body(r)


def everything(rig: Rig) -> list[dict[str, Any]]:
    return rig.get("transactions.list", date_from="2000-01-01", limit=100)["data"]["items"]


def ref(block: dict[str, Any]) -> dict[str, str]:
    return {"id": block["id"], "content_hash": block["content_hash"]}


def by_narration(rig: Rig) -> dict[str, dict[str, Any]]:
    return {b["narration"]: b for b in everything(rig)}


FILTERS: list[dict[str, Any]] = [
    {},
    {"date_from": "2026-02-01"},
    {"account": "Expenses:Food"},
    {"account": "Expenses", "account_match": "subtree"},
    {"text": "bistro"},
    {"tag": "work"},
    {"date_from": "2026-01-06", "date_to": "2026-02-02"},
]


@pytest.mark.parametrize("filters", FILTERS)
def test_selected_is_exactly_what_the_list_holds_under_the_same_filters(rig: Rig, filters: dict[str, Any]) -> None:
    """The oracle: the list with the same filters. Each transaction is answered as the list gives it."""
    blocks = everything(rig)
    targets = [ref(b) for b in blocks if b["payee"] != "Twin"]
    got = answer(rig, targets, **filters)
    assert got["meta"]["ledger_version"] == V1
    listed = rig.get("transactions.list", limit=100, **({"date_from": "2000-01-01"} | filters))["data"]["items"]
    shown = {(b["id"], b["content_hash"]) for b in listed}
    items = got["data"]["items"]
    assert sorted((i["transaction"]["narration"], i["selected"]) for i in items) == sorted(
        (b["narration"], (b["id"], b["content_hash"]) in shown) for b in blocks if b["payee"] != "Twin"
    )
    plain = {(b["id"], b["content_hash"]): b for b in blocks}
    for i in items:
        t = i["transaction"]
        assert t == plain[(t["id"], t["content_hash"])]


def test_must_not_pass_a_transaction_the_filters_leave_out_answered_as_selected(rig: Rig) -> None:
    rows = by_narration(rig)
    got = answer(rig, [ref(rows["lunch"]), ref(rows["salary"])], account="Expenses:Food")
    assert {i["transaction"]["narration"]: i["selected"] for i in got["data"]["items"]} == {
        "lunch": True,
        "salary": False,
    }


def test_the_answer_is_in_the_lists_order_newest_first(rig: Rig) -> None:
    rows = by_narration(rig)
    got = answer(rig, [ref(rows["lunch"]), ref(rows["dinner"]), ref(rows["groceries"])])
    assert [i["transaction"]["narration"] for i in got["data"]["items"]] == ["dinner", "groceries", "lunch"]


def test_a_reference_that_names_nothing_is_left_out_and_one_named_twice_is_answered_once(rig: Rig) -> None:
    rows = by_narration(rig)
    gone = {"id": rows["lunch"]["id"], "content_hash": "0" * 64}
    got = answer(rig, [ref(rows["lunch"]), ref(rows["lunch"]), gone])
    assert [i["transaction"]["narration"] for i in got["data"]["items"]] == ["lunch"]


def test_twins_are_both_answered(rig: Rig) -> None:
    twin = next(b for b in everything(rig) if b["payee"] == "Twin")
    got = answer(rig, [ref(twin)], date_from="2026-03-01")
    assert [(i["transaction"]["payee"], i["selected"]) for i in got["data"]["items"]] == [
        ("Twin", True),
        ("Twin", True),
    ]


def test_no_targets_answers_nothing(rig: Rig) -> None:
    assert answer(rig, [])["data"]["items"] == []


def test_it_is_the_windows_only() -> None:
    """It serves the window's kept draft (an AI app reads `transactions.list`): no MCP tool."""
    (op,) = [o for o in OPERATIONS if o.name == "transactions.of_targets"]
    assert op.agents is False
    assert op.method == "POST"
    assert op.kind == "query"
