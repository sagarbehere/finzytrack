"""The `Proposal`'s entries, as a shape (S0230; `design/specs/shared-layer.md` §2.4 item 1 and item 3).

Spec: §2.4 ("`entries: [{change: added|changed|removed, key_digest, content_hash, date, flag, payee, narration,
postings [{account, amount, commodity}], old?: {the fields that changed}}]`, made from the `IntendedChange`"; "This
list is the source of D2's entry table"), §6 (ChangeView: a changed field shows its old value), INV-09 (ledger text is
`UntrustedText`). Shape only: no route exports it before S-W1a fills it (BL-0013). Each refusal sits beside the entry
that must pass (EP-29).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from app.ops.proposal import EntryOld, EntryPosting, Proposal, ProposalEntry

CARD: dict[str, str] = {"account": "Liabilities:Card", "amount": "-45.00", "commodity": "USD"}
DINNER: dict[str, Any] = {
    "change": "added",
    "key_digest": "k" * 32,
    "content_hash": "c" * 64,
    "date": "2026-12-03",
    "flag": "*",
    "payee": "Corner Bistro",
    "narration": "Dinner",
    "tags": [],
    "links": [],
    "postings": [
        {"account": "Expenses:Food", "amount": "45.00", "commodity": "USD"},
        CARD,
    ],
    "old": None,
}


def test_an_added_entry_holds_its_postings_and_no_old_values() -> None:
    entry = ProposalEntry.model_validate(DINNER)
    assert entry.postings[0] == EntryPosting(account="Expenses:Food", amount="45.00", commodity="USD")
    assert entry.old is None


def test_a_changed_entry_names_only_the_fields_that_changed() -> None:
    """A recategorized dinner: the postings changed, the payee did not (left null in `old`)."""
    misc: list[dict[str, str]] = [{"account": "Expenses:Misc", "amount": "45.00", "commodity": "USD"}, CARD]
    old: dict[str, Any] = {
        "changed": ["postings"],
        "date": None,
        "flag": None,
        "payee": None,
        "narration": None,
        "tags": None,
        "links": None,
        "postings": misc,
    }
    entry = ProposalEntry.model_validate({**DINNER, "change": "changed", "old": old})
    assert entry.old is not None
    assert entry.old.changed == ["postings"]
    assert entry.old.postings is not None
    assert entry.old.postings[0].account == "Expenses:Misc"
    assert (entry.old.date, entry.old.flag, entry.old.payee, entry.old.narration) == (None, None, None, None)
    with pytest.raises(ValidationError):
        EntryOld.model_validate({"postings": misc})  # an answer names every field (ADR-0038 amendment: no defaults)
    with pytest.raises(ValidationError):  # S1013 (BL-0473): a field outside the trail's list is no changed field
        EntryOld.model_validate({**old, "changed": ["memo"]})


@pytest.mark.parametrize(
    "bad",
    [
        {"change": "moved"},  # a closed set
        {"change": None},
        {"postings": [{"account": "Expenses:Food", "amount": 45.0, "commodity": "USD"}]},  # money is text (INV-06)
        {"extra": 1},
    ],
)
def test_an_entry_outside_the_shape_is_refused(bad: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ProposalEntry.model_validate({**DINNER, **bad})


def test_the_entrys_ledger_text_is_untrusted() -> None:
    schema = ProposalEntry.model_json_schema()
    props = schema["properties"]
    for name in ("payee", "narration", "tags", "links"):
        assert "UntrustedText" in json.dumps(props[name]), name
    assert "UntrustedText" in json.dumps(schema["$defs"]["EntryPosting"]["properties"]["account"])


def test_every_account_name_in_a_proposal_is_untrusted_text_and_money_is_money() -> None:
    """S0236: account names are ledger text, marked as `accounts.list` and `transactions.list` mark them (so the MCP
    adapter wraps them for agents; no `AccountName` brand); amounts are the shared `Money` field."""
    defs = Proposal.model_json_schema()["$defs"]
    for model in ("NetEffect", "EntryPosting", "NewLedgerError", "BrokenBalanceItem"):
        assert "UntrustedText" in json.dumps(defs[model]["properties"]["account"]), model
    for name in ("expected", "actual", "off_by"):  # S0239: the guard's numbers are money (INV-06), or withheld
        assert "Money" in json.dumps(defs["BrokenBalanceItem"]["properties"][name]), name
    # S0239 round 1 (the orchestrator's ruling, INV-09): the commodity is the ledger's text, as the record's is
    assert "UntrustedText" in json.dumps(defs["BrokenBalanceItem"]["properties"]["commodity"])
    assert "AccountName" not in json.dumps(Proposal.model_json_schema())
    assert defs["NetEffect"]["properties"]["delta"]["x-ft-type"] == "Money"
    assert "Money" in json.dumps(defs["EntryPosting"]["properties"]["amount"])


def test_a_proposal_carries_its_entries() -> None:
    proposal = Proposal(
        plan_id="p",
        preview_hash="h",
        summary="Add one transaction",
        net_effect=[],
        entries=[ProposalEntry.model_validate(DINNER)],
        diff=[],
        new_errors=[],
        ack_required=False,
        breaks_reconciled=[],
        warnings=[],
        review_reasons=[],
        expires_at=datetime(2026, 12, 3, 12, tzinfo=UTC),
    )
    assert proposal.entries is not None
    assert [e.change for e in proposal.entries] == ["added"]
