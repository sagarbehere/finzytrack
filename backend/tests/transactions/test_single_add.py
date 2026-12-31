"""The single add's writer rule (S1073, A-transactions TS19b; the owner's Q1 of 2026-12-30, "Server picks the writer
(Rec.)"; `app.transactions.single_add`).

Spec: B.2.2 "`transactions.add` stays" as amended: a draft of exactly one new transaction is planned with the
promoted `txn.add` when it fits `txn.add`'s request: flag `*` or `!`, no metadata, cost, price or document, 2 or more
postings with at most one amount left out (`txn_add`'s docstring: each posting has an amount with its commodity, or
neither). Everything else is `txn.batch`'s. The oracle is that sentence, not the code: each case below names the
clause it holds.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.transactions.single_add import as_add

pytestmark = [pytest.mark.cap("CAP-TXN-SAVE")]

FOOD: dict[str, Any] = {"account": "Expenses:Food", "units": "5.00", "commodity": "USD"}
CASH: dict[str, Any] = {"account": "Assets:Cash"}
RENT: dict[str, Any] = {"date": "2024-02-01", "flag": "*", "narration": "rent", "postings": [FOOD, CASH]}
"""A new transaction as the fold sends it to `txn.batch` (`fold._new_transaction`: a part not given is left out)."""


def batch(*adds: dict[str, Any], **parts: Any) -> dict[str, Any]:
    return {"adds": list(adds), **parts}


def test_one_add_that_fits_is_txn_adds_request_every_key_present() -> None:
    full = {**RENT, "payee": "Landlord", "tags": ["home"], "links": ["lease-1"]}
    assert as_add(batch(full)) == {
        "date": "2024-02-01",
        "flag": "*",
        "payee": "Landlord",
        "narration": "rent",
        "tags": ["home"],
        "links": ["lease-1"],
        "postings": [
            {"account": "Expenses:Food", "amount": "5.00", "commodity": "USD"},
            {"account": "Assets:Cash", "amount": None, "commodity": None},
        ],
    }


def test_a_part_left_out_is_txn_adds_none_or_empty() -> None:
    got = as_add(batch({**RENT, "flag": "!"}))
    assert got is not None
    assert (got["payee"], got["tags"], got["links"], got["flag"]) == (None, [], [], "!")


def test_an_empty_payee_stays_empty_never_none() -> None:
    """Beancount tells an empty payee from none (`txn_build`: "absent and empty told apart")."""
    got = as_add(batch({**RENT, "payee": ""}))
    assert got is not None
    assert got["payee"] == ""


def test_every_posting_kept_in_order() -> None:
    third = {"account": "Assets:Bank", "units": "-1.00", "commodity": "USD"}
    got = as_add(batch({**RENT, "postings": [FOOD, third, CASH]}))
    assert got is not None
    assert [p["account"] for p in got["postings"]] == ["Expenses:Food", "Assets:Bank", "Assets:Cash"]
    assert [p["amount"] for p in got["postings"]] == ["5.00", "-1.00", None]


def test_all_postings_with_amounts_fit() -> None:
    cash = {"account": "Assets:Cash", "units": "-5.00", "commodity": "USD"}
    assert as_add(batch({**RENT, "postings": [FOOD, cash]})) is not None


NOT_TXN_ADD: list[tuple[str, dict[str, Any]]] = [
    ("no add", {"edits": [{"target": {}, "narration": "x"}]}),
    ("two adds", batch(RENT, RENT)),
    ("an add and an edit", batch(RENT, edits=[{"target": {}, "narration": "x"}])),
    ("an add and a delete", batch(RENT, deletes=[{"id": "a", "content_hash": "b", "base": "c"}])),
    ("an add and an empty edit list", batch(RENT, edits=[])),
    ("metadata on the transaction", batch({**RENT, "meta": [{"key": "note", "kind": "text", "value": "x"}]})),
    (
        "metadata on a posting",
        batch({**RENT, "postings": [FOOD, {**CASH, "meta": [{"key": "n", "kind": "text", "value": "x"}]}]}),
    ),
    ("a cost", batch({**RENT, "postings": [{**FOOD, "cost": {"form": "{}", "per": "1"}}, CASH]})),
    ("a price", batch({**RENT, "postings": [{**FOOD, "price": {"form": "@", "number": "1"}}, CASH]})),
    ("flag #", batch({**RENT, "flag": "#"})),
    ("flag P", batch({**RENT, "flag": "P"})),
    ("one posting", batch({**RENT, "postings": [FOOD]})),
    ("no posting", batch({**RENT, "postings": []})),
    ("two postings left out", batch({**RENT, "postings": [CASH, {"account": "Expenses:Food"}]})),
    ("units without a commodity", batch({**RENT, "postings": [{"account": "Expenses:Food", "units": "5"}, CASH]})),
    (
        "a commodity without units",
        batch({**RENT, "postings": [{"account": "Expenses:Food", "commodity": "USD"}, CASH]}),
    ),
    ("a key txn.add has no place for", batch({**RENT, "document": "x.pdf"})),
]


@pytest.mark.parametrize(("why", "request_"), NOT_TXN_ADD, ids=[w for w, _ in NOT_TXN_ADD])
def test_must_not_pass_a_request_txn_add_does_not_take(why: str, request_: dict[str, Any]) -> None:
    assert as_add(request_) is None, why
