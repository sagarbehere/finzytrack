"""`reconcile.propose_check_edit` and `reconcile.propose_check_delete` (S2006; A-accounts AC4b, B.2's Proposes row,
MR5-2, MR5-5; BL-0646's Edit half; ADR-0028, ADR-0067, ADR-0076).

What each operation reads (the target and its own pad, by Beancount's pairing), sends the engine, and refuses before
planning, on a synthetic mirror (`tests/transactions/support.py`) with the engine's preview job faked; the pads' fills
after the change (M4) through the recorded `advise`. Each refusal sits beside the call that must pass (EP-29). The real
engine is `test_propose_check_edit_real_engine.py`.

The ledger the mirror stands for (lines as in `/books/main.beancount`):
    90  2024-01-31 pad Assets:Bank Equity:Adjustments          (P1: fills C1 with +30.00 EUR)
   100  2024-02-01 balance Assets:Bank  6930.00 EUR            (C1)
   110  2024-03-01 balance Assets:Bank  6900.00 EUR            (C2: no pad)
   190  2024-01-31 pad Assets:Parent Equity:Adjustments        (P3: a parent's pad, fills C3)
   200  2024-02-01 balance Assets:Parent:Kid  5.00 EUR         (C3)
   290  2024-01-31 pad Assets:Broker:VTI Equity:Adjustments    (P4: fills C4 with +1 VTI)
   300  2024-02-01 balance Assets:Broker:VTI  4 VTI            (C4)
   400  2024-02-01 balance Assets:Parent  0.00 EUR             (C6: a parent's own check)
   500, 510  2024-04-01 balance Assets:Bank  6900.00 EUR       (C5, written twice alike: one key digest)
"""

from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from anyio import to_thread

from app.accounts import check_edits
from app.domain.errors import DomainError
from app.main import REGISTRY
from app.mirror.files import MirrorUnavailable
from app.mirror.reader import Reader
from app.ops.dispatcher import Dispatcher
from app.platform.callers import Caller, CallerKind
from app.platform.engine import PreviewError, PreviewPad, PreviewSplice
from app.platform.errors import ErrorCode
from app.platform.plans import PlanId, PlannedFile, PreviewHash
from app.workspaces.containers import WorkspaceContainer
from app.workspaces.open_record import OpenedLedger
from app.workspaces.writes import Previewed
from tests.api.support import body, client, create_app
from tests.transactions.add_operation_support import MADE, FakePreviews
from tests.transactions.support import K, P, Rig, T, refusal

pytestmark = [
    pytest.mark.cap("CAP-ACCT-ASSERTIONS"),
    pytest.mark.inv("INV-13"),
    pytest.mark.inv("INV-15"),
]

ROOT = "/books/main.beancount"
PAD = "Equity:Adjustments"


def digest(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()


def meta(line: int) -> str:
    return json.dumps({"filename": ROOT, "lineno": line})


def account(name: str, kind: str, currencies: str = "[]") -> dict[str, Any]:
    return {
        "name": name,
        "account_kind": kind,
        "open_date": "2024-01-01",
        "close_date": None,
        "currencies_json": currencies,
        "open_key_digest": f"open-{name}",
    }


ACCOUNTS = [
    account("Assets:Bank", "Assets", '["EUR"]'),
    account("Assets:Parent", "Assets", '["EUR"]'),
    account("Assets:Parent:Kid", "Assets", '["EUR"]'),
    account("Assets:Broker:VTI", "Assets"),
    account("Equity:Adjustments", "Equity"),
    account("Equity:Old", "Equity"),
    account("Income:Salary", "Income"),
]
PARENTS = [("Assets", "Assets"), ("Assets:Broker", "Assets"), ("Equity", "Equity"), ("Income", "Income")]


def padding(date: str, pad_line: int, into: str, amount: str, check_line: int, commodity: str = "EUR") -> T:
    """Beancount's padding transaction: flag `P`, at the pad's place, its postings at the check's place."""
    neg = amount[1:] if amount.startswith("-") else f"-{amount}"
    return T(
        date,
        None,
        "(Padding inserted)",
        (
            P(into, amount, commodity, meta={"lineno": check_line}),
            P(PAD, neg, commodity, meta={"lineno": check_line}),
        ),
        flag="P",
        lineno=pad_line,
        key=None,
    )


LEDGER = [
    T("2024-01-05", "Employer", "pay", (P("Assets:Bank", "6900.00"), P("Income:Salary", "-6900.00"))),
    T("2024-01-06", "Broker", "buy", (P("Assets:Broker:VTI", "3", "VTI"), P("Income:Salary", "-300.00"))),
    padding("2024-01-31", 90, "Assets:Bank", "30.00", 100),
    padding("2024-01-31", 190, "Assets:Parent", "5.00", 200),
    padding("2024-01-31", 290, "Assets:Broker:VTI", "1", 300, "VTI"),
]


def check_row(
    line: int, date: str, acc: str, number: str, commodity: str, name: str, pad: str | None
) -> dict[str, Any]:
    return {
        "date": date,
        "account": acc,
        "amount_number": number,
        "amount_currency": commodity,
        "passed": 1,
        "metadata_json": meta(line),
        "pad_date": None if pad is None else "2024-01-31",
        "pad_source_account": pad,
        "key_digest": digest(name),
    }


ASSERTIONS = [
    check_row(100, "2024-02-01", "Assets:Bank", "6930.00", "EUR", "C1", PAD),
    check_row(110, "2024-03-01", "Assets:Bank", "6900.00", "EUR", "C2", None),
    check_row(200, "2024-02-01", "Assets:Parent:Kid", "5.00", "EUR", "C3", PAD),
    check_row(300, "2024-02-01", "Assets:Broker:VTI", "4", "VTI", "C4", PAD),
    check_row(400, "2024-02-01", "Assets:Parent", "0.00", "EUR", "C6", None),
    check_row(500, "2024-04-01", "Assets:Bank", "6900.00", "EUR", "C5", None),
    check_row(510, "2024-04-01", "Assets:Bank", "6900.00", "EUR", "C5", None),
]


def pad_row(line: int, acc: str, name: str, date: str = "2024-01-31", source: str = PAD) -> dict[str, Any]:
    return {
        "date": date,
        "account": acc,
        "source_account": source,
        "metadata_json": meta(line),
        "key_digest": digest(name),
    }


PADS = [pad_row(90, "Assets:Bank", "P1"), pad_row(190, "Assets:Parent", "P3"), pad_row(290, "Assets:Broker:VTI", "P4")]
COMMODITIES = [
    {"code": "EUR", "is_currency": 1, "display_precision": 2},
    {"code": "VTI", "is_currency": 0, "display_precision": 0},
]


def kept(pads: tuple[PreviewPad, ...] = (), errors: tuple[PreviewError, ...] = ()) -> Previewed:
    old = "2024-02-01 balance Assets:Bank  6930.00 EUR\n"
    new = "2024-02-01 balance Assets:Bank  6940.00 EUR\n"
    return Previewed(
        plan_id=PlanId("plan-1"),
        preview_hash=PreviewHash("h" * 64),
        files=(PlannedFile(ROOT, "a" * 64, "b" * 64, new),),
        new_errors=errors,
        errors=0,
        splices=((PreviewSplice(0, len(old), old, new, 0),),),
        net_effect=(),
        entries=None,
        expires_at=MADE,
        pads=pads,
    )


class EditRig(Rig):
    def __init__(
        self,
        tmp: Path,
        *,
        ledger: list[T] = LEDGER,
        assertions: list[dict[str, Any]] = ASSERTIONS,
        pads: list[dict[str, Any]] = PADS,
    ) -> None:
        super().__init__(
            tmp,
            ledger,
            parents=PARENTS,
            extra={
                "m_accounts": ACCOUNTS,
                "m_commodities": COMMODITIES,
                "m_ledger_options": [{"key": "operating_currency", "value_json": '["EUR"]'}],
                "m_balance_assertions": assertions,
                "m_pad_directives": pads,
            },
        )
        self.previews = FakePreviews(answer=kept())
        self.container.containers[K] = WorkspaceContainer(
            K, str(self.folder), self.floors, OpenedLedger(ROOT, "lineage-1"), previews=self.previews
        )

    def post(self, op: str, payload: Any) -> Any:
        app = create_app(lambda: self.container)
        return client(app, raise_app_exceptions=False).request("POST", f"/api/w/{K}/ops/{op}", json=payload)

    def edit(self, payload: Any) -> Any:
        return self.post("reconcile.propose_check_edit", payload)

    def delete(self, payload: Any) -> Any:
        return self.post("reconcile.propose_check_delete", payload)

    def sent(self, mutator: str = "balance.edit") -> dict[str, Any]:
        [(_, _, _, sent_mutator, request)] = self.previews.orders
        assert sent_mutator == mutator
        return request


@pytest.fixture
def rig(tmp_path: Path) -> EditRig:
    return EditRig(tmp_path)


def target(name: str = "C1", acc: str = "Assets:Bank", date: str = "2024-02-01") -> dict[str, Any]:
    return {"kind": "balance", "account": acc, "date": date, "key_digest": digest(name)}


C1 = {"date": "2024-02-01", "key_digest": digest("C1"), "number": "6930.00", "commodity": "EUR"}
P1 = {"date": "2024-01-31", "key_digest": digest("P1"), "source": PAD}


def ok(response: Any) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    return body(response)


# ---- what is sent ----------------------------------------------------------------------------------------------------


@pytest.mark.op("reconcile.propose_check_edit")
def test_an_amount_edit_sends_the_check_with_its_tuple_and_keeps_its_own_pad(rig: EditRig) -> None:
    ok(rig.edit({"target": target(), "set": {"number": "6940"}}))
    assert rig.sent() == {
        "account": "Assets:Bank",
        "check": C1,  # the guard's tuple read from the generation ([T15])
        "new": {"date": "2024-02-01", "number": "6940.00"},  # at EUR's scale (Finance meaning 8)
        "pad": None,  # its own pad kept as it is: not sent, so not touched (V3)
        "new_pad": None,
    }


@pytest.mark.op("reconcile.propose_check_edit")
def test_a_day_edit_moves_the_check_and_its_pad_to_the_new_day(rig: EditRig) -> None:
    ok(rig.edit({"target": target(), "set": {"day_end": "2024-02-14"}}))
    sent = rig.sent()
    assert sent["new"] == {"date": "2024-02-15", "number": "6930.00"}  # ADR-0028; the number's bytes kept
    assert sent["new_pad"] == {"date": "2024-02-14", "source": PAD}


@pytest.mark.op("reconcile.propose_check_edit")
def test_the_pad_can_be_removed_given_another_source_or_added(rig: EditRig) -> None:
    ok(rig.edit({"target": target(), "pad": "remove"}))
    assert rig.sent()["new_pad"] is None
    rig.previews.orders.clear()
    ok(rig.edit({"target": target(), "pad": {"source": "Equity:Old"}}))
    assert rig.sent()["new_pad"] == {"date": "2024-01-31", "source": "Equity:Old"}
    rig.previews.orders.clear()
    ok(rig.edit({"target": target("C2", date="2024-03-01"), "pad": {"source": PAD}}))
    sent = rig.sent()
    assert (sent["pad"], sent["new_pad"]) == (None, {"date": "2024-02-29", "source": PAD})


@pytest.mark.op("reconcile.propose_check_delete")
def test_a_delete_sends_its_pad_only_when_asked(rig: EditRig) -> None:
    ok(rig.delete({"target": target(), "with_pad": True}))
    assert rig.sent("balance.delete") == {"account": "Assets:Bank", "check": C1, "pad": P1}
    rig.previews.orders.clear()
    ok(rig.delete({"target": target(), "with_pad": False}))
    assert rig.sent("balance.delete")["pad"] is None


@pytest.mark.op("reconcile.propose_check_edit")
def test_the_summaries_name_no_ledger_text_and_say_the_review_cannot_list_them(rig: EditRig) -> None:
    """D6 (a): until AC8 the review shows the file change and says it cannot list a check or a pad."""
    one = ok(rig.edit({"target": target(), "set": {"day_end": "2024-02-14", "number": "1"}, "reason": "x"}))
    assert one["data"]["summary"] == (
        "Change the balance check at the end of 2024-01-31: move it to the end of 2024-02-14, change its amount,"
        f" move its pad. {check_edits.NOT_LISTED}"
    )
    two = ok(rig.delete({"target": target(), "with_pad": True}))
    assert (
        two["data"]["summary"]
        == f"Delete the balance check at the end of 2024-01-31 and its pad. {check_edits.NOT_LISTED}"
    )
    assert two["data"]["entries"] is None
    assert "Assets" not in one["data"]["summary"] + two["data"]["summary"]


# ---- the target and its pad ------------------------------------------------------------------------------------------


@pytest.mark.op("reconcile.propose_check_edit")
@pytest.mark.error_code("TARGET_CHANGED")
def test_a_reference_the_generation_does_not_hold_is_target_changed_and_nothing_is_planned(rig: EditRig) -> None:
    for t in (target("gone"), target(date="2024-02-02"), target(acc="Assets:Parent")):
        assert refusal(rig.edit({"target": t, "set": {"number": "1"}}))[:2] == (409, "TARGET_CHANGED")
        assert refusal(rig.delete({"target": t, "with_pad": False}))[:2] == (409, "TARGET_CHANGED")
    assert rig.previews.orders == []


@pytest.mark.op("reconcile.propose_check_delete")
@pytest.mark.error_code("TARGET_AMBIGUOUS")
def test_a_check_written_twice_alike_is_target_ambiguous(rig: EditRig) -> None:
    t = target("C5", date="2024-04-01")
    assert refusal(rig.delete({"target": t, "with_pad": False}))[:2] == (409, "TARGET_AMBIGUOUS")
    assert refusal(rig.edit({"target": t, "set": {"number": "1"}}))[:2] == (409, "TARGET_AMBIGUOUS")
    assert rig.previews.orders == []


@pytest.mark.op("reconcile.propose_check_delete")
def test_a_check_with_no_pad_of_its_own_cannot_lose_one(rig: EditRig) -> None:
    status, code, _ = refusal(rig.delete({"target": target("C2", date="2024-03-01"), "with_pad": True}))
    assert (status, code) == (422, "VALIDATION_FAILED")
    status, code, _ = refusal(rig.edit({"target": target("C2", date="2024-03-01"), "pad": "remove"}))
    assert (status, code) == (422, "VALIDATION_FAILED")
    assert rig.previews.orders == []
    ok(rig.delete({"target": target("C2", date="2024-03-01"), "with_pad": False}))


@pytest.mark.op("reconcile.propose_check_delete")
def test_a_parents_pad_is_never_the_checks_own(rig: EditRig) -> None:
    """C3 is filled by Assets:Parent's pad (Beancount books it on the parent): it has no pad of its own, so "its pad"
    is refused with the parent named, and a delete without it never sends the parent's pad."""
    t = target("C3", acc="Assets:Parent:Kid")
    r = rig.delete({"target": t, "with_pad": True})
    assert r.status_code == 422
    assert "Assets:Parent" in body(r)["error"]["issues"][0]["message"]
    ok(rig.delete({"target": t, "with_pad": False}))
    assert rig.sent("balance.delete")["pad"] is None
    rig.previews.orders.clear()
    ok(rig.edit({"target": t, "set": {"number": "6"}}))
    assert (rig.sent()["pad"], rig.sent()["new_pad"]) == (None, None)


# ---- the result's Pad rules (BL-0646's Edit half) --------------------------------------------------------------------


@pytest.mark.op("reconcile.propose_check_edit")
@pytest.mark.error_code("PAD_NOT_OFFERED")
def test_a_kept_pad_on_a_security_account_refuses_the_edit_and_removing_it_passes(rig: EditRig) -> None:
    t = target("C4", acc="Assets:Broker:VTI")
    status, code, details = refusal(rig.edit({"target": t, "set": {"number": "5"}}))
    assert (status, code, details) == (422, "PAD_NOT_OFFERED", {"why": "holds_security"})
    assert rig.previews.orders == []
    ok(rig.edit({"target": t, "set": {"number": "5"}, "pad": "remove"}))
    rig.previews.orders.clear()
    ok(rig.delete({"target": t, "with_pad": False}))  # a delete is never refused for Pad


@pytest.mark.op("reconcile.propose_check_edit")
def test_a_pad_on_a_parent_or_from_the_account_itself_or_unknown_is_refused(rig: EditRig) -> None:
    parent = rig.edit({"target": target("C6", acc="Assets:Parent"), "pad": {"source": PAD}})
    assert refusal(parent)[:2] == (422, "VALIDATION_FAILED")
    assert body(parent)["error"]["issues"][0]["path"] == "/pad"
    itself = rig.edit({"target": target(), "pad": {"source": "Assets:Bank"}})
    assert body(itself)["error"]["issues"][0]["path"] == "/pad/source"
    unknown = rig.edit({"target": target(), "pad": {"source": "Equity:Nowhere"}})
    assert refusal(unknown) == (422, "ACCOUNT_UNKNOWN", {"accounts": ["Equity:Nowhere"]})
    assert rig.previews.orders == []


@pytest.mark.op("reconcile.propose_check_edit")
@pytest.mark.error_code("NOTHING_TO_CHANGE")
def test_an_edit_that_changes_nothing_is_refused_before_planning(rig: EditRig) -> None:
    for asked in ({"number": "6930"}, {"day_end": "2024-01-31"}):  # at EUR's scale 6930 is 6930.00
        assert refusal(rig.edit({"target": target(), "set": asked}))[:2] == (422, "NOTHING_TO_CHANGE")
    assert refusal(rig.edit({"target": target(), "pad": {"source": PAD}}))[:2] == (422, "NOTHING_TO_CHANGE")
    assert refusal(rig.edit({"target": target()}))[:2] == (422, "VALIDATION_FAILED")  # nothing asked
    assert refusal(rig.edit({"target": target(), "set": {"day_end": "9999-12-31"}}))[:2] == (422, "VALIDATION_FAILED")
    assert rig.previews.orders == []
    ok(rig.edit({"target": target(), "set": {"number": "6930.000"}}))  # typed decimals: a change


# ---- what the pads fill after the change (M4) ------------------------------------------------------------------------


def fill(
    check_date: str = "2024-03-01", amount: str = "30.00", *, account_: str = "Assets:Bank", commodity: str = "EUR"
) -> PreviewPad:
    return PreviewPad("2024-01-31", account_, PAD, amount, commodity, account_, check_date, False, False)


@pytest.mark.op("reconcile.propose_check_delete")
def test_a_fill_the_generation_already_had_is_silent_and_a_new_one_is_advice(rig: EditRig) -> None:
    """Beancount's pad P1 filling C1 by +30.00 stood before (the mirror's padding): no advice. Delete C1 keeping P1, and
    Beancount hands P1 on to C2: a fill the generation never had, advised in true words and bound to acknowledge."""
    rig.previews.answer = kept(pads=(fill("2024-02-01"),))
    assert ok(rig.delete({"target": target(), "with_pad": False}))["data"]["new_errors"] == []
    rig.previews.answer = kept(pads=(fill(),))
    answer = ok(rig.delete({"target": target(), "with_pad": False}))["data"]
    (advice,) = answer["new_errors"]
    assert advice["advice"] is True
    assert advice["type"] == "EarlierPadFills"
    assert advice["message"] == (
        "After this change, the pad of Assets:Bank, dated 2024-01-31 from Equity:Adjustments, adds +30.00 EUR to meet"
        " the EUR balance check at the end of 2024-02-29."
    )
    assert answer["ack_required"] is True


@pytest.mark.op("reconcile.propose_check_delete")
def test_a_known_fill_with_another_amount_is_a_change(rig: EditRig) -> None:
    """RF2-1's class: the same pad and check with another amount (a takeover that nets to zero elsewhere) is new."""
    rig.previews.answer = kept(pads=(fill("2024-02-01", "45.00"),))
    (advice,) = ok(rig.delete({"target": target(), "with_pad": False}))["data"]["new_errors"]
    assert "+45.00 EUR" in advice["message"]


@pytest.mark.op("reconcile.propose_check_edit")
def test_the_own_pad_filling_the_edited_check_is_what_was_asked(rig: EditRig) -> None:
    rig.previews.answer = kept(pads=(fill("2024-02-01", "40.00"),))  # P1 now fills C1 by +40.00: asked
    assert ok(rig.edit({"target": target(), "set": {"number": "6940"}}))["data"]["new_errors"] == []
    moved = PreviewPad("2024-02-14", "Assets:Bank", PAD, "30.00", "EUR", "Assets:Bank", "2024-02-15", True, True)
    rig.previews.answer = kept(pads=(moved,))
    assert ok(rig.edit({"target": target(), "set": {"day_end": "2024-02-14"}}))["data"]["new_errors"] == []


@pytest.mark.op("reconcile.propose_check_edit")
def test_a_moved_pad_filling_another_check_is_advice_naming_the_pad_the_plan_writes(rig: EditRig) -> None:
    other = PreviewPad("2024-02-14", "Assets:Bank", PAD, "-30.00", "EUR", "Assets:Bank", "2024-03-01", True, False)
    rig.previews.answer = kept(pads=(other,))
    (advice,) = ok(rig.edit({"target": target(), "set": {"day_end": "2024-02-14"}}))["data"]["new_errors"]
    assert advice["type"] == "PadFillsMore"
    assert "-30.00 EUR" in advice["message"]


@pytest.mark.op("reconcile.propose_check_delete")
@pytest.mark.error_code("EARLIER_PAD_FILLS_SECURITY")
def test_a_new_fill_of_a_security_refuses_and_keeps_no_plan(rig: EditRig) -> None:
    vti = fill("2024-03-01", "2", account_="Assets:Broker:VTI", commodity="VTI")
    rig.previews.answer = kept(pads=(vti,))
    status, code, details = refusal(rig.delete({"target": target(), "with_pad": False}))
    assert (status, code) == (422, "EARLIER_PAD_FILLS_SECURITY")
    assert details == {"pad_date": "2024-01-31", "account": "Assets:Broker:VTI", "source": PAD, "commodity": "VTI"}
    written = dataclasses.replace(vti, new_pad=True)
    rig.previews.answer = kept(pads=(written,))
    assert refusal(rig.edit({"target": target(), "set": {"day_end": "2024-02-14"}}))[:3] == (
        422,
        "PAD_NOT_OFFERED",
        {"why": "pads_security"},
    )


@pytest.mark.op("reconcile.propose_check_edit")
def test_a_day_change_onto_a_day_with_a_check_of_the_commodity_is_advice(rig: EditRig) -> None:
    (advice,) = ok(rig.edit({"target": target(), "set": {"day_end": "2024-02-29"}}))["data"]["new_errors"]
    assert advice["type"] == "BalanceCheckExists"
    assert advice["message"] == (
        "This account already has a balance check of EUR at the end of 2024-02-29. Saving adds a second one."
    )


# ---- what the pads no longer fill (M4; verifier and red team round 1, F1, F5, V1, V3) -------------------------------

SHARED_USD = check_row(120, "2024-02-01", "Assets:Bank", "7.00", "USD", "C8", PAD)
"""C8: a USD check on C1's day, which P1 fills too (Beancount's pad fills the first check of each commodity)."""


@pytest.fixture
def shared(tmp_path: Path) -> EditRig:
    """The ledger with P1 also filling C8 by +7.00 USD."""
    return EditRig(
        tmp_path,
        ledger=[*LEDGER, padding("2024-01-31", 90, "Assets:Bank", "7.00", 120, "USD")],
        assertions=[*ASSERTIONS, SHARED_USD],
    )


@pytest.mark.op("reconcile.propose_check_edit")
def test_a_fill_the_plan_no_longer_has_is_advice(rig: EditRig) -> None:
    """F1: P3, the parent's pad, filled C3 by +5.00 EUR before; in Beancount's padding of the plan it fills nothing. A
    fill that is gone is a fill that differs (owner, 2026-12-30: "Any fill that is new or different ... is shown"):
    Assets:Parent no longer holds the +5.00 EUR, and only this advice says so."""
    rig.previews.answer = kept(pads=())
    answer = ok(rig.edit({"target": target("C3", "Assets:Parent:Kid"), "set": {"number": "6.00"}}))["data"]
    (advice,) = answer["new_errors"]
    assert (advice["type"], advice["advice"], advice["account"], advice["date"]) == (
        "EarlierPadFills",
        True,
        "Assets:Parent",
        "2024-01-31",
    )
    assert advice["message"] == (
        "After this change, the pad of the parent account Assets:Parent, dated 2024-01-31 from Equity:Adjustments,"
        " no longer adds +5.00 EUR to Assets:Parent itself for the EUR balance check of Assets:Parent:Kid at the end"
        " of 2024-01-31."
    )
    assert answer["ack_required"] is True
    rig.previews.orders.clear()
    gone = ok(rig.delete({"target": target("C3", "Assets:Parent:Kid"), "with_pad": False}))["data"]["new_errors"]
    assert [e["type"] for e in gone] == ["EarlierPadFills"]  # a parent's pad is never the deleted check's own


@pytest.mark.op("reconcile.propose_check_edit")
def test_a_fill_that_only_changes_its_amount_is_advised_once(rig: EditRig) -> None:
    """The same pad filling the same check with another amount is one change, named by its new amount."""
    kid = "Assets:Parent:Kid"
    more = PreviewPad("2024-01-31", "Assets:Parent", PAD, "6.00", "EUR", kid, "2024-02-01", False, False)
    rig.previews.answer = kept(pads=(more,))
    errors = ok(rig.edit({"target": target("C3", "Assets:Parent:Kid"), "set": {"number": "6.00"}}))["data"]
    assert [("+6.00 EUR" in e["message"], "no longer" in e["message"]) for e in errors["new_errors"]] == [(True, False)]


@pytest.mark.op("reconcile.propose_check_edit")
def test_a_pad_that_moves_from_one_check_to_another_is_said_both_ways(rig: EditRig) -> None:
    """P3 no longer fills C3 and fills C6 instead: the new fill and the one gone are two changes, both advised."""
    to_c6 = PreviewPad("2024-01-31", "Assets:Parent", PAD, "1.00", "EUR", "Assets:Parent", "2024-02-01", False, False)
    rig.previews.answer = kept(pads=(to_c6,))
    errors = ok(rig.edit({"target": target("C3", "Assets:Parent:Kid"), "set": {"number": "6.00"}}))["data"]
    assert [("no longer" in e["message"], e["type"]) for e in errors["new_errors"]] == [
        (False, "EarlierPadFills"),
        (True, "EarlierPadFills"),
    ]


@pytest.mark.op("reconcile.propose_check_edit")
def test_the_own_pad_moved_still_filling_the_other_commoditys_check_is_not_also_said_gone(shared: EditRig) -> None:
    """C1 moved earlier: its pad moves with it and still fills C8 (USD) by the same amount. That fill moves to the pad's
    new day, so it is advised as the plan's (a stated limit); it is not also advised as gone."""
    own = PreviewPad("2024-01-19", "Assets:Bank", PAD, "30.00", "EUR", "Assets:Bank", "2024-01-20", True, True)
    usd = PreviewPad("2024-01-19", "Assets:Bank", PAD, "7.00", "USD", "Assets:Bank", "2024-02-01", True, False)
    shared.previews.answer = kept(pads=(own, usd))
    errors = ok(shared.edit({"target": target(), "set": {"day_end": "2024-01-19"}}))["data"]["new_errors"]
    assert [(e["type"], "no longer" in e["message"]) for e in errors] == [("PadFillsMore", False)]


@pytest.mark.op("reconcile.propose_check_delete")
def test_only_the_checks_own_pads_fill_of_it_is_asked_when_a_parents_pad_fills_it_too(tmp_path: Path) -> None:
    """Beancount walks each pad's account on its own, so a check can be filled by its own pad and a parent's pad at
    once. Deleting C3 takes both fills away: its own (P5, asked) is silent, the parent's (P3) is advised."""
    both = EditRig(
        tmp_path,
        ledger=[*LEDGER, padding("2024-01-31", 195, "Assets:Parent:Kid", "2.00", 200)],
        pads=[*PADS, pad_row(195, "Assets:Parent:Kid", "P5")],
    )
    both.previews.answer = kept(pads=())
    errors = ok(both.delete({"target": target("C3", "Assets:Parent:Kid"), "with_pad": False}))["data"]["new_errors"]
    assert [(e["account"], "no longer adds +5.00 EUR" in e["message"]) for e in errors] == [("Assets:Parent", True)]


@pytest.mark.op("reconcile.propose_check_delete")
def test_deleting_a_check_with_its_pad_names_what_else_the_pad_no_longer_fills(shared: EditRig) -> None:
    """F5: P1 fills C1 (EUR) and C8 (USD) on the same day. Deleting C1 with its pad takes C1's fill away (asked) and
    C8's too (not asked): the advice names the USD check the pad no longer fills."""
    shared.previews.answer = kept(pads=())
    (advice,) = ok(shared.delete({"target": target(), "with_pad": True}))["data"]["new_errors"]
    assert advice["message"] == (
        "After this change, the pad of Assets:Bank, dated 2024-01-31 from Equity:Adjustments, no longer adds +7.00 USD"
        " to meet the USD balance check at the end of 2024-01-31."
    )
    shared.previews.orders.clear()
    still = PreviewPad("2024-01-31", "Assets:Bank", PAD, "7.00", "USD", "Assets:Bank", "2024-02-01", False, False)
    shared.previews.answer = kept(pads=(still,))
    assert ok(shared.delete({"target": target(), "with_pad": False}))["data"]["new_errors"] == []


@pytest.mark.op("reconcile.propose_check_edit")
def test_removing_the_pad_names_what_else_it_no_longer_fills(shared: EditRig) -> None:
    shared.previews.answer = kept(pads=())
    errors = ok(shared.edit({"target": target(), "pad": "remove"}))["data"]["new_errors"]
    assert ["+7.00 USD" in e["message"] and "no longer" in e["message"] for e in errors] == [True]


@pytest.mark.op("reconcile.propose_check_edit")
def test_the_moved_own_pad_filling_another_commodity_on_the_new_day_is_advice(rig: EditRig) -> None:
    """V1 (red team F2): only the own pad's fill of the edited check's own commodity is what was asked."""
    own = PreviewPad("2024-02-14", "Assets:Bank", PAD, "30.00", "EUR", "Assets:Bank", "2024-02-15", True, True)
    usd = PreviewPad("2024-02-14", "Assets:Bank", PAD, "7.00", "USD", "Assets:Bank", "2024-02-15", True, False)
    rig.previews.answer = kept(pads=(own, usd))
    errors = ok(rig.edit({"target": target(), "set": {"day_end": "2024-02-14"}}))["data"]["new_errors"]
    assert [(e["type"], "+7.00 USD" in e["message"]) for e in errors] == [("PadFillsMore", True)]


@pytest.mark.op("reconcile.propose_check_edit")
@pytest.mark.error_code("TARGET_NOT_EDITABLE")
def test_a_pad_the_edit_leaves_as_it_is_is_not_sent_so_a_plugins_pad_does_not_block_it(tmp_path: Path) -> None:
    """V3, F4: a pad no file holds (a plugin's) cannot be changed, but an edit that keeps it as it is (the amount
    only) does not touch it and plans; the engine is sent no pad to find (nor a twin to find twice)."""
    plugin = EditRig(tmp_path, pads=[{**PADS[0], "key_digest": None}, *PADS[1:]])
    ok(plugin.edit({"target": target(), "set": {"number": "6940"}}))
    assert (plugin.sent()["pad"], plugin.sent()["new_pad"]) == (None, None)
    plugin.previews.orders.clear()
    for change in ({"set": {"day_end": "2024-02-14"}}, {"pad": "remove"}, {"pad": {"source": "Equity:Old"}}):
        assert refusal(plugin.edit({"target": target(), **change}))[1] == "TARGET_NOT_EDITABLE"
    assert refusal(plugin.delete({"target": target(), "with_pad": True}))[1] == "TARGET_NOT_EDITABLE"
    assert plugin.previews.orders == []
    ok(plugin.delete({"target": target(), "with_pad": False}))


# ---- two pads Finzytrack cannot tell apart (fix round 2; owner, 2026-12-30: "option 2") -----------------------------


def twin_of_p1(tmp_path: Path) -> EditRig:
    """P1b: a second pad of Assets:Bank dated 2024-01-31 from Equity:Adjustments (another digest). Beancount pairs the
    later one, P1, with C1; P1b is unused. A fill names its pad by date, account and source only, so P1b would take
    over P1's fills unseen."""
    return EditRig(tmp_path, pads=[pad_row(80, "Assets:Bank", "P1b"), *PADS])


@pytest.mark.op("reconcile.propose_check_edit")
@pytest.mark.error_code("PAD_AMBIGUOUS")
def test_a_change_to_a_pad_that_has_a_twin_is_refused_and_one_that_leaves_it_plans(tmp_path: Path) -> None:
    """Verifier round 2 V2-1 (with-pad delete), red team RT2-2 (remove): with a twin, the change to the own pad is
    refused before planning, naming the shared date and source; an amount edit and a delete that keep the pad as it is
    still plan (the pad is not sent, the twin stays unused, every fill keeps its pad)."""
    twin = twin_of_p1(tmp_path)
    for change in (
        {"pad": "remove"},
        {"set": {"day_end": "2024-02-14"}},
        {"pad": {"source": "Equity:Old"}},
    ):
        status, code, details = refusal(twin.edit({"target": target(), **change}))
        assert (status, code) == (422, "PAD_AMBIGUOUS"), change
        assert details == {"pad_date": "2024-01-31", "account": "Assets:Bank", "source": PAD}
    assert refusal(twin.delete({"target": target(), "with_pad": True}))[:2] == (422, "PAD_AMBIGUOUS")
    assert twin.previews.orders == []
    ok(twin.edit({"target": target(), "set": {"number": "6940"}}))
    assert (twin.sent()["pad"], twin.sent()["new_pad"]) == (None, None)
    twin.previews.orders.clear()
    ok(twin.delete({"target": target(), "with_pad": False}))


@pytest.mark.op("reconcile.propose_check_delete")
@pytest.mark.error_code("PAD_AMBIGUOUS")
def test_a_twin_no_file_holds_is_counted_too(tmp_path: Path) -> None:
    """Verifier round 3, V3-1: a plugin's pad (no file holds it, no key digest) with P1's date and source is a twin all
    the same: Beancount's fills name it by the same three, so removing or deleting P1 is refused; an amount edit
    plans."""
    plugin_twin = EditRig(tmp_path, pads=[{**pad_row(80, "Assets:Bank", "P1b"), "key_digest": None}, *PADS])
    assert refusal(plugin_twin.edit({"target": target(), "pad": "remove"}))[:2] == (422, "PAD_AMBIGUOUS")
    assert refusal(plugin_twin.delete({"target": target(), "with_pad": True}))[:2] == (422, "PAD_AMBIGUOUS")
    assert plugin_twin.previews.orders == []
    ok(plugin_twin.edit({"target": target(), "set": {"number": "6940"}}))


@pytest.mark.op("reconcile.propose_check_edit")
@pytest.mark.error_code("PAD_AMBIGUOUS")
def test_a_change_that_gives_the_own_pad_another_pads_date_and_source_is_refused(tmp_path: Path) -> None:
    """Red team RT2-1: Q, a pad of Assets:Bank dated 2024-02-28 from Equity:Old, fills another check. Moving C1 to the
    end of 2024-02-28 with its pad from Equity:Old would give the own pad Q's date and source; the plan's fills of the
    two could not be told apart (Q's unchanged fill was said gone). Refused; the same move from another source, or to
    another day, plans."""
    q = EditRig(tmp_path, pads=[*PADS, pad_row(120, "Assets:Bank", "Q", "2024-02-28", "Equity:Old")])
    onto_q = {"target": target(), "set": {"day_end": "2024-02-28"}, "pad": {"source": "Equity:Old"}}
    status, code, details = refusal(q.edit(onto_q))
    assert (status, code, details) == (
        422,
        "PAD_AMBIGUOUS",
        {"pad_date": "2024-02-28", "account": "Assets:Bank", "source": "Equity:Old"},
    )
    assert q.previews.orders == []
    ok(q.edit({"target": target(), "set": {"day_end": "2024-02-28"}}))  # its own source: another pad
    q.previews.orders.clear()
    ok(q.edit({"target": target(), "set": {"day_end": "2024-02-27"}, "pad": {"source": "Equity:Old"}}))


@pytest.mark.op("reconcile.propose_check_edit")
@pytest.mark.error_code("PAD_AMBIGUOUS")
def test_a_plain_move_or_an_added_pad_onto_another_pads_date_and_source_is_refused(tmp_path: Path) -> None:
    """Red team t6b's shape: a pad of Assets:Bank from Equity:Adjustments already stands on 2024-02-29 (unused: C2
    agrees). Moving C1 there moves its pad onto that pad's date and source; adding a pad to C2 writes one there too.
    Both refused; C2's pad from another source plans."""
    r = EditRig(tmp_path, pads=[*PADS, pad_row(105, "Assets:Bank", "P2", "2024-02-29")])
    for t, change in (
        (target(), {"set": {"day_end": "2024-02-29"}}),
        (target("C2", date="2024-03-01"), {"pad": {"source": PAD}}),
    ):
        assert refusal(r.edit({"target": t, **change}))[:2] == (422, "PAD_AMBIGUOUS"), change
    assert r.previews.orders == []
    ok(r.edit({"target": target("C2", date="2024-03-01"), "pad": {"source": "Equity:Old"}}))


def test_the_baseline_is_the_padding_of_the_pads_on_the_account_and_above_it(rig: EditRig) -> None:
    """`listing.padding_of`: a sub-account's check sees its parent's pad (P3), an account beside it does not."""
    reader = rig.container.containers[K].pinned().reader
    kid = reader.padding_of("Assets:Parent:Kid")
    assert kid == frozenset({("2024-01-31", "Assets:Parent", PAD, "5.00", "EUR", "Assets:Parent:Kid", "2024-02-01")})
    assert {p[1] for p in reader.padding_of("Assets:Bank")} == {"Assets:Bank"}
    assert reader.padding_of("Assets:Parent2") == frozenset()


# ---- an AI's edited check must agree (ADR-0076 item 6) ---------------------------------------------------------------


def as_caller(rig: EditRig, kind: CallerKind, op: str, payload: dict[str, Any]) -> Any:
    dispatcher = Dispatcher(REGISTRY, rig.container, to_thread.run_sync, strict=True)
    return asyncio.run(dispatcher.call(op, K, payload, Caller(kind, client="tests"))).envelope


@pytest.mark.op("reconcile.propose_check_edit")
@pytest.mark.error_code("CHECK_DOES_NOT_AGREE")
def test_an_ai_callers_edited_check_that_fails_is_refused_and_the_windows_is_listed(rig: EditRig) -> None:
    failing = PreviewError("e" * 64, "BalanceError", "Balance failed", ROOT, 100, "Assets:Bank", "2024-02-01", None)
    rig.previews.answer = kept(errors=(failing,))
    with pytest.raises(DomainError) as refused:
        as_caller(rig, "assistant", "reconcile.propose_check_edit", {"target": target(), "set": {"number": "1"}})
    assert refused.value.code == ErrorCode.CHECK_DOES_NOT_AGREE
    answer = ok(rig.edit({"target": target(), "set": {"number": "1"}}))["data"]
    assert [e["type"] for e in answer["new_errors"]] == ["BalanceError"]


@pytest.mark.op("reconcile.propose_check_delete")
@pytest.mark.error_code("MIRROR_UNAVAILABLE")
def test_a_baseline_that_cannot_be_read_refuses_and_never_reads_as_no_fill(
    rig: EditRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """INV-22, as the guard's (S0238's rule): an unreadable generation is its own outcome, never "filled nothing
    before", which would advise every fill as new or, worse, none."""

    def unreadable(self: Reader, account: str) -> MirrorUnavailable:
        del self, account
        return MirrorUnavailable("not_a_mirror", "test")

    monkeypatch.setattr(Reader, "padding_of", unreadable)
    rig.previews.answer = kept(pads=(fill(),))
    assert refusal(rig.delete({"target": target(), "with_pad": False}))[:2] == (503, "MIRROR_UNAVAILABLE")
