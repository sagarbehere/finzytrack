"""The draft's step model (`app.transactions.steps`; A-transactions B.2.3 "The model", TS8; S1012).

Spec: a step is a scope (hand-picked targets, each with the key digest it was made on, or "all matching" a filter with
its excluded targets and the count it was made on) and one action of the kinds TS6 folds; an add has no scope and
every other action has one; an optional part left out stays left out through a round trip (null means "not given"
everywhere, so a part to leave out of a posting is named in `clear`, never sent as null); unknown kinds and fields are
refused; a step's id is the id of the stage call that added it with its place, `<request_id>.<n>`.
"""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from app.transactions.steps import STEP_ID, Step, StepInput, step_id

pytestmark = [pytest.mark.inv("INV-22")]

T = {"id": "t1", "content_hash": "h1", "key_digest": "k1"}
TARGETS = {"kind": "targets", "targets": [T]}
ALL = {
    "kind": "all",
    "filters": {"payee_contains": "Shop"},
    "excluded": [T],
    "at_step": {"ledger_version": "gen-3-0000000000000001", "count": 12},
}
RID = "0b6f3c1e-5a2b-4c7d-8e9f-0123456789ab"

ACTIONS: list[dict[str, Any]] = [
    {"kind": "set", "field": "date", "value": "2024-01-05"},
    {"kind": "set", "field": "flag", "value": "!"},
    {"kind": "set", "field": "payee", "value": None},
    {"kind": "set", "field": "payee", "value": "Shop"},
    {"kind": "set", "field": "narration", "value": "lunch"},
    {"kind": "set", "field": "tags", "value": ["work"]},
    {"kind": "set", "field": "links", "value": []},
    {"kind": "append", "field": "narration", "text": " with Ana"},
    {"kind": "tags", "add": ["work"], "remove": ["food"]},
    {"kind": "links", "add": ["inv-1"]},
    {"kind": "posting", "source_index": 1, "set": {"account": "Expenses:Food", "units": "-12.50"}},
    {"kind": "posting", "source_index": 0, "set": {"cost": {"form": "{}", "per": "5", "currency": "USD"}}},
    {"kind": "posting", "source_index": 0, "clear": ["price", "units"]},
    {"kind": "posting_add", "posting": {"account": "Expenses:Tips", "units": "2", "commodity": "USD"}},
    {"kind": "posting_remove", "source_index": 2},
    {"kind": "replace_account", "to_account": "Expenses:Food"},
    {"kind": "replace_account", "from_account": "Expenses:Uncategorized", "to_account": "Expenses:Food"},
    {"kind": "meta", "op": "set", "key": "memo", "type": "text", "value": "x"},
    {"kind": "meta", "op": "remove", "key": "memo"},
    {"kind": "meta", "op": "rename", "key": "memo", "to": "note"},
    {"kind": "meta", "op": "set", "source_index": 1, "key": "memo", "type": "text", "value": "x"},  # a posting's (F4)
    {"kind": "meta", "op": "remove", "source_index": 0, "key": "memo"},
    {"kind": "delete"},
    {"kind": "keep"},
]

NEW = {
    "date": "2024-03-01",
    "flag": "*",
    "payee": "Broker",
    "narration": "sell",
    "postings": [
        {
            "account": "Assets:Broker",
            "units": "-5",
            "commodity": "VTI",
            "cost": {"form": "{}"},
            "price": {"form": "@", "number": "120.00", "currency": "USD"},
        },
        {"account": "Assets:Cash", "units": "600.00", "commodity": "USD"},
        {"account": "Income:Gains"},
    ],
}


@pytest.mark.parametrize("action", ACTIONS, ids=lambda a: f"{a['kind']}-{a.get('field', a.get('op', ''))}")
@pytest.mark.parametrize("scope", [TARGETS, ALL], ids=["targets", "all"])
def test_every_action_with_a_scope_is_a_step_and_round_trips_as_given(
    scope: dict[str, Any], action: dict[str, Any]
) -> None:
    raw = {"label": "Fill account · 12 txns", "scope": scope, "action": action}
    step = StepInput.model_validate(raw)
    assert step.model_dump(mode="json", exclude_unset=True) == raw
    again = StepInput.model_validate(step.model_dump(mode="json", exclude_unset=True))
    assert again == step


def test_an_add_has_no_scope_and_keeps_its_transaction_as_given() -> None:
    raw = {"action": {"kind": "add", "transaction": NEW}}
    step = StepInput.model_validate(raw)
    assert step.model_dump(mode="json", exclude_unset=True) == raw


@pytest.mark.parametrize(
    "raw",
    [
        {"action": {"kind": "add", "transaction": NEW}, "scope": TARGETS},  # an add names no rows
        {"action": {"kind": "delete"}},  # every other action needs its rows
        {"scope": TARGETS, "action": {"kind": "suggested"}},  # a kind this build does not know
        {"scope": TARGETS, "action": {"kind": "delete", "extra": 1}},
        {"scope": TARGETS, "action": {"kind": "delete"}, "extra": 1},
        {"scope": {"kind": "targets", "targets": []}, "action": {"kind": "delete"}},
        {"scope": {"kind": "targets", "targets": [{"id": "t1", "content_hash": "h1"}]}, "action": {"kind": "delete"}},
        {"scope": TARGETS, "action": {"kind": "set", "field": "date", "value": "2024-02-30"}},
        {"scope": TARGETS, "action": {"kind": "set", "field": "flag", "value": "**"}},
        {"scope": TARGETS, "action": {"kind": "set", "field": "memo", "value": "x"}},
        {"scope": TARGETS, "action": {"kind": "tags"}},  # nothing to change
        {"scope": TARGETS, "action": {"kind": "tags", "add": ["a"], "remove": ["a"]}},
        {"scope": TARGETS, "action": {"kind": "posting", "source_index": 0}},  # nothing to change
        {"scope": TARGETS, "action": {"kind": "posting", "source_index": -1, "set": {"account": "A:B"}}},
        {"scope": TARGETS, "action": {"kind": "posting", "source_index": 0, "set": {"units": "1"}, "clear": ["units"]}},
        {
            "scope": TARGETS,
            "action": {"kind": "posting", "source_index": 0, "set": {"units": None}},
        },  # null is not given: no change
        {"scope": TARGETS, "action": {"kind": "posting", "source_index": 0, "set": {"units": "-0"}}},
        {"scope": TARGETS, "action": {"kind": "posting", "source_index": 0, "clear": ["units", "units"]}},
        {"scope": TARGETS, "action": {"kind": "meta", "op": "set", "key": "memo"}},  # no value
        {"scope": TARGETS, "action": {"kind": "meta", "op": "remove", "key": "memo", "value": "x"}},
        {"scope": TARGETS, "action": {"kind": "meta", "op": "rename", "key": "memo"}},  # renamed to what
        {"scope": TARGETS, "action": {"kind": "replace_account", "from_account": "A:B"}},
        {"action": {"kind": "add", "transaction": {**NEW, "postings": []}}},
        {"scope": TARGETS, "action": {"kind": "meta", "op": "remove", "source_index": -1, "key": "memo"}},
        {"scope": TARGETS, "action": {"kind": "posting_remove", "source_index": 10**16}},  # RT-7: digits bounded
        {"scope": {**ALL, "at_step": {"ledger_version": "v", "count": 10**4400}}, "action": {"kind": "delete"}},
    ],
)
def test_a_step_of_another_shape_is_refused(raw: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        StepInput.model_validate(raw)


def test_a_step_carries_the_id_its_stage_call_gave_it() -> None:
    assert step_id(RID, 0) == f"{RID}.0"
    assert step_id(RID, 12) == f"{RID}.12"
    step = Step.model_validate({"id": step_id(RID, 3), "scope": TARGETS, "action": {"kind": "delete"}})
    assert step.id == f"{RID}.3"
    for bad in (f"{RID}", f"{RID}.", f"{RID}.01", f"{RID}.-1", f"{RID.upper()}.0", "s1"):
        assert STEP_ID.fullmatch(bad) is None
        with pytest.raises(ValidationError):
            Step.model_validate({"id": bad, "scope": TARGETS, "action": {"kind": "delete"}})


def test_the_label_and_the_off_screen_mark_are_kept() -> None:
    step = StepInput.model_validate(
        {"label": "Delete · 3 txns", "scope": ALL, "action": {"kind": "delete"}, "reached_off_screen": True}
    )
    assert (step.label, step.reached_off_screen) == ("Delete · 3 txns", True)
    assert TypeAdapter(StepInput).validate_python({"scope": TARGETS, "action": {"kind": "keep"}}).label == ""


def test_null_is_not_given_so_an_answered_step_sent_back_is_the_same_step() -> None:
    """What `transactions.drafts.get` answers writes every field, nulls included."""
    raw = {"scope": TARGETS, "action": {"kind": "posting", "source_index": 0, "set": {"account": "Expenses:Food"}}}
    step = StepInput.model_validate(raw)
    answered = step.model_dump(mode="json")
    assert answered["action"]["set"]["units"] is None
    assert StepInput.model_validate(answered) == step
    assert StepInput.model_validate(answered).model_dump(mode="json", exclude_unset=True) == {
        **raw,
        "label": "",
        "reached_off_screen": False,
        "action": {**raw["action"], "clear": []},
    }


LONE = "\ud800"  # a lone surrogate, as JSON's escape carries it


@pytest.mark.parametrize(
    "raw",
    [
        {"label": LONE, "scope": TARGETS, "action": {"kind": "delete"}},
        {"scope": TARGETS, "action": {"kind": "set", "field": "payee", "value": f"Shop{LONE}"}},
        {"scope": TARGETS, "action": {"kind": "set", "field": "tags", "value": ["ok", LONE]}},
        {"scope": TARGETS, "action": {"kind": "append", "field": "narration", "text": LONE}},
        {"scope": TARGETS, "action": {"kind": "meta", "op": "set", "key": "memo", "type": "text", "value": LONE}},
        {"scope": {"kind": "targets", "targets": [{**T, "id": LONE}]}, "action": {"kind": "delete"}},
        {"scope": {**ALL, "filters": {"payee_contains": LONE}}, "action": {"kind": "delete"}},
        {"action": {"kind": "add", "transaction": {**NEW, "narration": LONE}}},
        {"action": {"kind": "add", "transaction": {**NEW, "postings": [{"account": f"A:{LONE}"}]}}},
    ],
)
def test_a_text_utf8_cannot_write_is_refused(raw: dict[str, Any]) -> None:
    """S1012 RT-1 (High): a lone surrogate staged would make every answer of the draft fail. Must not pass: any text
    of a step, a name in a list, a filter or a new transaction's posting taking one (pydantic itself refuses one in a
    text with a length rule; the step's own rule covers the rest)."""
    with pytest.raises(ValidationError):
        StepInput.model_validate(raw)


def test_every_text_a_whole_emoji_is_kept() -> None:
    step = StepInput.model_validate({"label": "Lunch \U0001f35c", "scope": TARGETS, "action": {"kind": "delete"}})
    assert step.label == "Lunch \U0001f35c"
