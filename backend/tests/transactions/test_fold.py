"""The fold of a draft's steps into one `txn.batch` request (S1013, A-transactions TS6; `app.transactions.fold`).

Spec: B.2.3 "The model" (the steps and their actions), B.2.4 the `txn.batch` row (one plan per draft: edits, deletes,
adds; a deleted row sends only its delete, TS4's `BOTH` refusal), the engine's request (`txn_batch`, `postings` and
`txn_build` docstrings: `{edits, deletes, adds}`, a posting item `{index, account?, units?, commodity?, cost?,
price?}` with null to leave a part out, `{remove: i}`, `{add: {...}}`, tags and links as `{add, remove}`, meta as
`{set, kind, value}` / `{remove}`), TS6's notes: a cost is the whole cost, so the parts a step does not give are kept
(S1010: "a cost correction keeps the lot's date"); a delete of an imported transaction is told (S1011 RT-2). Each
refusal sits beside the shape that must pass (EP-29). Pure: the rows are built here, as the mirror's reader gives them.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

import pytest

from app.domain.errors import DomainError
from app.domain.text import UntrustedText
from app.mirror.listing import PostingRow, TransactionRow, Written, WrittenCost
from app.platform.errors import ErrorCode, TargetRef, TargetsDetails
from app.transactions.fold import IMPORT_KEYS, TargetKey, fold, merged_cost
from app.transactions.steps import CostSpec, StepInput

pytestmark = [pytest.mark.inv("INV-21"), pytest.mark.inv("INV-15")]

A: TargetKey = ("t-a", "h-a")
B: TargetKey = ("t-b", "h-b")


def posting(
    account: str,
    amount: str | None,
    index: int | None,
    *,
    cost: WrittenCost | None = None,
    form: Any = None,
    meta: dict[str, Any] | None = None,
) -> PostingRow:
    written = None if index is None else Written(index, None, None, form, cost, amount is None)
    return PostingRow(
        account=UntrustedText(account),
        account_kind=None,
        amount=amount,
        commodity=None if amount is None else "USD",
        cost_amount=None,
        cost_commodity=None,
        cost_date=None,
        cost_label=None,
        price_amount=None,
        price_commodity=None,
        metadata_json=None if meta is None else UntrustedText(json.dumps(meta)),
        written=written,
    )


def row(
    key: tuple[str, str] = A,
    *,
    payee: str | None = "Shop",
    narration: str = "lunch",
    tags: tuple[str, ...] = (),
    links: tuple[str, ...] = (),
    postings: tuple[PostingRow, ...] | None = None,
    meta: dict[str, Any] | None = None,
) -> TransactionRow:
    return TransactionRow(
        row_id=1,
        key=None,
        id=UntrustedText(key[0]),
        content_hash=key[1],
        date="2024-01-05",
        flag="*",
        payee=None if payee is None else UntrustedText(payee),
        narration=UntrustedText(narration),
        tags_json=UntrustedText(json.dumps(list(tags))),
        links_json=UntrustedText(json.dumps(list(links))),
        document_count=0,
        key_digest="k-" + key[0],
        unbalanced=None,
        postings=postings or (posting("Expenses:Uncategorized", "10.00", 0), posting("Assets:Cash", "-10.00", 1)),
        metadata_json=UntrustedText(json.dumps({"filename": "/b/main.bean", "lineno": 3, **(meta or {})})),
    )


def target(key: tuple[str, str] = A, digest: str | None = None) -> dict[str, str]:
    return {"id": key[0], "content_hash": key[1], "key_digest": digest or "k-" + key[0]}


def step(action: dict[str, Any], *keys: tuple[str, str]) -> StepInput:
    scope = {"kind": "targets", "targets": [target(k) for k in keys or (A,)]}
    return StepInput.model_validate({"scope": scope, "action": action})


def run(*steps: StepInput, rows: Mapping[TargetKey, TransactionRow] | None = None) -> Any:
    return fold([(f"/steps/{i}", s) for i, s in enumerate(steps)], rows or {A: row(), B: row(B)})


def refused(*steps: StepInput, rows: Mapping[TargetKey, TransactionRow] | None = None) -> DomainError:
    with pytest.raises(DomainError) as e:
        run(*steps, rows=rows)
    return e.value


def ref(key: tuple[str, str] = A) -> dict[str, str]:
    return {"id": key[0], "content_hash": key[1], "base": "k-" + key[0]}


# -- each action's request part ----------------------------------------------------------------------------------------


def test_fields_are_set_as_asked() -> None:
    f = run(
        step({"kind": "set", "field": "narration", "value": "dinner"}),
        step({"kind": "set", "field": "payee", "value": None}),
        step({"kind": "set", "field": "date", "value": "2024-02-01"}),
        step({"kind": "set", "field": "flag", "value": "!"}),
    )
    assert f.request == {
        "edits": [{"target": ref(), "narration": "dinner", "payee": None, "date": "2024-02-01", "flag": "!"}]
    }
    assert (f.edited, f.deleted, f.added) == ((A,), (), 0)


def test_append_adds_to_the_text_as_it_is_then() -> None:
    f = run(
        step({"kind": "append", "field": "narration", "text": " (work)"}),
        step({"kind": "append", "field": "narration", "text": "!"}),
        step({"kind": "append", "field": "payee", "text": " Ltd"}),
    )
    assert f.request["edits"][0] | {} == {"target": ref(), "narration": "lunch (work)!", "payee": "Shop Ltd"}
    none = run(step({"kind": "append", "field": "payee", "text": "Cafe"}), rows={A: row(payee=None)})
    assert none.request["edits"][0]["payee"] == "Cafe"  # no payee: the text alone


def test_tags_and_links_go_as_a_difference_against_the_ledgers_set() -> None:
    rows = {A: row(tags=("food", "trip"), links=("bill",))}
    f = run(
        step({"kind": "tags", "add": ["work"], "remove": ["food"]}),
        step({"kind": "tags", "add": ["food"]}),  # back again: no change for it
        step({"kind": "set", "field": "links", "value": ["inv-2"]}),
        rows=rows,
    )
    edit = f.request["edits"][0]
    assert edit["tags"] == {"add": ["work"], "remove": []}
    assert edit["links"] == {"add": ["inv-2"], "remove": ["bill"]}
    same = refused(step({"kind": "set", "field": "tags", "value": ["trip", "food"]}), rows=rows)
    assert same.code == ErrorCode.NOTHING_TO_CHANGE  # the same set: nothing to send


def test_a_posting_step_sends_its_parts_and_its_clears_in_order() -> None:
    f = run(
        step({"kind": "posting", "source_index": 0, "set": {"account": "Expenses:Food", "units": "12.00"}}),
        step({"kind": "posting", "source_index": 1, "clear": ["units", "commodity"]}),
        step(
            {
                "kind": "posting",
                "source_index": 0,
                "set": {"price": {"form": "@@", "number": "20", "currency": "EUR"}},
            }
        ),
    )
    assert f.request["edits"][0]["postings"] == [
        {"index": 0, "account": "Expenses:Food", "units": "12.00"},
        {"index": 1, "units": None, "commodity": None},
        {"index": 0, "price": {"form": "@@", "number": "20", "currency": "EUR"}},
    ]
    assert f.accounts == ("Expenses:Food",)


LOT = WrittenCost(per="10.00", total=None, currency="USD", date="2024-01-05", label=UntrustedText("first"))


def lot_row() -> TransactionRow:
    return row(postings=(posting("Assets:Broker", "5", 0, cost=LOT, form="{}"), posting("Assets:Cash", "-50.00", 1)))


def test_a_cost_correction_keeps_the_lots_date_label_and_currency() -> None:
    """S1010's note on TS6: the engine writes a cost whole, so the parts the step leaves out are resent."""
    f = run(
        step({"kind": "posting", "source_index": 0, "set": {"cost": {"form": "{}", "per": "12.00"}}}),
        rows={A: lot_row()},
    )
    assert f.request["edits"][0]["postings"] == [
        {"index": 0, "cost": {"form": "{}", "per": "12.00", "currency": "USD", "date": "2024-01-05", "label": "first"}}
    ]


def test_a_cost_step_with_no_number_keeps_the_numbers_and_one_in_another_form_does_not() -> None:
    date_only = merged_cost(CostSpec(form="{}", date="2019-06-03"), {"form": "{}", "per": "10", "currency": "USD"})
    assert date_only == {"form": "{}", "per": "10", "currency": "USD", "date": "2019-06-03"}
    total = merged_cost(CostSpec(form="{{}}", total="100"), {"form": "{}", "per": "10", "currency": "USD"})
    assert total == {"form": "{{}}", "total": "100", "currency": "USD"}
    other_form = merged_cost(CostSpec(form="{{}}"), {"form": "{}", "per": "10", "date": "2024-01-01"})
    assert other_form == {"form": "{{}}", "date": "2024-01-01"}  # a per-unit number never moves into {{}}
    assert merged_cost(CostSpec(form="{}"), None) == {"form": "{}"}


def test_a_cost_merges_with_an_earlier_steps_cost_and_a_cleared_cost_keeps_nothing() -> None:
    f = run(
        step({"kind": "posting", "source_index": 0, "set": {"cost": {"form": "{}", "date": "2023-12-01"}}}),
        step({"kind": "posting", "source_index": 0, "set": {"cost": {"form": "{}", "per": "11"}}}),
        rows={A: lot_row()},
    )
    second = f.request["edits"][0]["postings"][1]["cost"]
    assert second == {"form": "{}", "per": "11", "currency": "USD", "date": "2023-12-01", "label": "first"}
    g = run(
        step({"kind": "posting", "source_index": 0, "clear": ["cost"]}),
        step({"kind": "posting", "source_index": 0, "set": {"cost": {"form": "{}", "per": "11", "currency": "USD"}}}),
        rows={A: lot_row()},
    )
    assert g.request["edits"][0]["postings"][1]["cost"] == {"form": "{}", "per": "11", "currency": "USD"}


def test_posting_add_and_remove() -> None:
    f = run(
        step({"kind": "posting_remove", "source_index": 1}),
        step(
            {"kind": "posting_add", "posting": {"account": "Liabilities:Card", "units": "-10.00", "commodity": "USD"}}
        ),
    )
    assert f.request["edits"][0]["postings"] == [
        {"remove": 1},
        {"add": {"account": "Liabilities:Card", "units": "-10.00", "commodity": "USD"}},
    ]
    assert f.accounts == ("Liabilities:Card",)


def test_replace_account_moves_every_matching_written_posting_and_leaves_others() -> None:
    rows = {
        A: row(
            postings=(
                posting("Expenses:Uncategorized", "4", 0),
                posting("Expenses:Uncategorized", "6", 1),
                posting("Assets:Cash", "-10", 2),
            )
        ),
        B: row(B, postings=(posting("Expenses:Food", "1", 0), posting("Assets:Cash", "-1", 1))),
    }
    f = run(
        step(
            {"kind": "replace_account", "from_account": "Expenses:Uncategorized", "to_account": "Expenses:Food"}, A, B
        ),
        rows=rows,
    )
    assert f.request == {
        "edits": [
            {
                "target": ref(),
                "postings": [{"index": 0, "account": "Expenses:Food"}, {"index": 1, "account": "Expenses:Food"}],
            }
        ]
    }
    assert f.edited == (A,)  # B has no such posting: left as it is
    assert [k for k, _ in f.targets] == [A, B]  # but named, so its read is checked
    assert f.accounts == ("Expenses:Food",)


def test_replace_account_follows_an_earlier_steps_account_and_skips_a_removed_posting() -> None:
    f = run(
        step({"kind": "posting", "source_index": 1, "set": {"account": "Expenses:Uncategorized"}}),
        step({"kind": "posting_remove", "source_index": 0}),
        step({"kind": "replace_account", "from_account": "Expenses:Uncategorized", "to_account": "Expenses:Rent"}),
    )
    assert f.request["edits"][0]["postings"] == [
        {"index": 1, "account": "Expenses:Uncategorized"},
        {"remove": 0},
        {"index": 1, "account": "Expenses:Rent"},
    ]


def test_metadata_set_and_remove() -> None:
    f = run(
        step({"kind": "meta", "op": "set", "key": "memo", "type": "text", "value": "x"}),
        step({"kind": "meta", "op": "remove", "key": "old"}),
    )
    assert f.request["edits"][0]["meta"] == [{"set": "memo", "kind": "text", "value": "x"}, {"remove": "old"}]


def test_delete_then_keep_and_a_deleted_row_sends_only_its_delete() -> None:
    f = run(step({"kind": "set", "field": "narration", "value": "x"}, A, B), step({"kind": "delete"}, A))
    assert f.request == {"edits": [{"target": ref(B), "narration": "x"}], "deletes": [ref(A)]}
    assert (f.edited, f.deleted) == ((B,), (A,))
    g = run(step({"kind": "set", "field": "narration", "value": "x"}), step({"kind": "delete"}), step({"kind": "keep"}))
    assert g.request == {"edits": [{"target": ref(), "narration": "x"}]}  # Keep reverses the delete; edits stay


def test_an_add_is_the_builders_request() -> None:
    new = {
        "date": "2024-03-01",
        "payee": "Broker",
        "narration": "sell",
        "tags": ["inv"],
        "meta": [{"key": "memo", "type": "text", "value": "y"}],
        "postings": [
            {
                "account": "Assets:Broker",
                "units": "-5",
                "commodity": "VTI",
                "cost": {"form": "{}"},
                "price": {"form": "@", "number": "120.00", "currency": "USD"},
                "meta": [{"key": "lot", "type": "text", "value": "a"}],
            },
            {"account": "Assets:Cash", "units": "600.00", "commodity": "USD"},
            {"account": "Income:Gains"},
        ],
    }
    f = run(StepInput.model_validate({"action": {"kind": "add", "transaction": new}}))
    assert f.request == {
        "adds": [
            {
                "date": "2024-03-01",
                "flag": "*",
                "narration": "sell",
                "payee": "Broker",
                "tags": ["inv"],
                "meta": [{"key": "memo", "kind": "text", "value": "y"}],
                "postings": [
                    {
                        "account": "Assets:Broker",
                        "units": "-5",
                        "commodity": "VTI",
                        "cost": {"form": "{}"},
                        "price": {"form": "@", "number": "120.00", "currency": "USD"},
                        "meta": [{"key": "lot", "kind": "text", "value": "a"}],
                    },
                    {"account": "Assets:Cash", "units": "600.00", "commodity": "USD"},
                    {"account": "Income:Gains"},
                ],
            }
        ]
    }
    assert (f.added, f.targets) == (1, ())
    assert f.accounts == ("Assets:Broker", "Assets:Cash", "Income:Gains")


def test_every_target_is_sent_once_in_the_order_first_named() -> None:
    f = run(
        step({"kind": "set", "field": "narration", "value": "b"}, B),
        step({"kind": "set", "field": "narration", "value": "a"}, A, B),
    )
    assert [e["target"]["id"] for e in f.request["edits"]] == ["t-b", "t-a"]
    assert f.request["edits"][0]["narration"] == "a"


# -- the import keys (S1011 RT-2) --------------------------------------------------------------------------------------


@pytest.mark.parametrize("where", ["transaction", "posting"])
@pytest.mark.parametrize("key", sorted(IMPORT_KEYS))
def test_a_deleted_imported_transaction_is_counted(where: str, key: str) -> None:
    keyed = (
        row(meta={key: "x"})
        if where == "transaction"
        else row(postings=(posting("Assets:Bank", "-1", 0, meta={key: "x"}), posting("Expenses:Food", "1", 1)))
    )
    f = run(step({"kind": "delete"}, A, B), rows={A: keyed, B: row(B)})
    assert f.import_keys_deleted == 1


def test_an_edited_imported_transaction_and_another_key_are_not_counted() -> None:
    f = run(step({"kind": "set", "field": "narration", "value": "x"}), rows={A: row(meta={"import-key": "x"})})
    assert f.import_keys_deleted == 0
    g = run(step({"kind": "delete"}), rows={A: row(meta={"memo": "x", "source_account": "Assets:Bank"})})
    assert g.import_keys_deleted == 0


# -- the refusals ------------------------------------------------------------------------------------------------------


def issue(e: DomainError) -> tuple[str, str]:
    assert e.code == ErrorCode.VALIDATION_FAILED
    [i] = e.issues
    return i.path, i.message


def test_a_step_on_all_matching_transactions_is_refused_until_ts7() -> None:
    s = StepInput.model_validate(
        {
            "scope": {"kind": "all", "filters": {}, "at_step": {"ledger_version": "v", "count": 3}},
            "action": {"kind": "delete"},
        }
    )
    assert issue(refused(s))[0] == "/steps/0/scope"


@pytest.mark.parametrize(
    ("action", "path"),
    [
        ({"kind": "meta", "op": "set", "source_index": 0, "key": "k", "type": "text", "value": "v"}, "source_index"),
        ({"kind": "meta", "op": "rename", "key": "k", "to": "j"}, "op"),
        ({"kind": "replace_account", "to_account": "Expenses:Food"}, "from_account"),
        (
            {
                "kind": "posting_add",
                "posting": {"account": "A:B", "meta": [{"key": "k", "type": "text", "value": "v"}]},
            },
            "posting/meta",
        ),
        ({"kind": "posting", "source_index": 7, "set": {"units": "1"}}, "source_index"),
        ({"kind": "posting_remove", "source_index": 7}, "source_index"),
    ],
)
def test_a_shape_not_supported_yet_is_refused_at_its_field(action: dict[str, Any], path: str) -> None:
    assert issue(refused(step(action)))[0] == f"/steps/0/action/{path}"


@pytest.mark.parametrize(
    "second",
    [{"kind": "posting", "source_index": 0, "set": {"units": "1"}}, {"kind": "posting_remove", "source_index": 0}],
)
def test_a_step_on_a_removed_posting_is_refused(second: dict[str, Any]) -> None:
    path, why = issue(refused(step({"kind": "posting_remove", "source_index": 0}), step(second)))
    assert path == "/steps/1/action/source_index"
    assert "removed" in why


def test_two_readings_of_one_target_are_target_changed() -> None:
    old = StepInput.model_validate(
        {"scope": {"kind": "targets", "targets": [target(A, "k-older")]}, "action": {"kind": "delete"}}
    )
    e = refused(step({"kind": "set", "field": "narration", "value": "x"}), old)
    assert e.code == ErrorCode.TARGET_CHANGED
    assert e.details == TargetsDetails((TargetRef("t-a", "h-a"),))


def test_steps_that_change_nothing_are_nothing_to_change() -> None:
    e = refused(step({"kind": "replace_account", "from_account": "Expenses:Nope", "to_account": "Expenses:Food"}))
    assert e.code == ErrorCode.NOTHING_TO_CHANGE
    e = refused(step({"kind": "delete"}), step({"kind": "keep"}))
    assert e.code == ErrorCode.NOTHING_TO_CHANGE


COMPOUND = WrittenCost(per="10.00", total="5.00", currency="USD", date="2024-01-05", label=None)


def compound_row() -> TransactionRow:
    lot = posting("Assets:Broker", "3", 0, cost=COMPOUND, form="{}")
    return row(postings=(lot, posting("Assets:Cash", "-35.00", 1)))


@pytest.mark.parametrize("given", [{"per": "12.00"}, {"total": "6.00"}])
def test_one_number_of_a_compound_cost_alone_is_refused(given: dict[str, str]) -> None:
    """S1013 round 1, RT-4: `3 X {10.00 # 5.00 USD}` (a basis of 35.00 USD) with only a per-unit number would drop the
    `# 5.00` total, a basis the step did not ask. Must not pass: a cost sent without it."""
    s = step({"kind": "posting", "source_index": 0, "set": {"cost": {"form": "{}", **given}}})
    path, why = issue(refused(s, rows={A: compound_row()}))
    assert path == "/steps/0/action/set/cost"
    assert "per-unit number and a total" in why


def test_both_numbers_of_a_compound_cost_or_another_form_are_sent() -> None:
    both = step(
        {"kind": "posting", "source_index": 0, "set": {"cost": {"form": "{}", "per": "12.00", "total": "6.00"}}}
    )
    got = run(both, rows={A: compound_row()}).request["edits"][0]["postings"][0]["cost"]
    assert got == {"form": "{}", "per": "12.00", "total": "6.00", "currency": "USD", "date": "2024-01-05"}
    whole = step({"kind": "posting", "source_index": 0, "set": {"cost": {"form": "{{}}", "total": "41.00"}}})
    got = run(whole, rows={A: compound_row()}).request["edits"][0]["postings"][0]["cost"]
    assert got == {"form": "{{}}", "total": "41.00", "currency": "USD", "date": "2024-01-05"}
