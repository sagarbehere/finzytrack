"""`transactions.add`, the first `propose` operation (S0236, BL-0400; `design/specs/shared-layer.md` §2.4 items 1 and 3,
§2.7).

Spec: §2.7 (the input `{date, flag?, payee?, narration, postings [{account, amount?, commodity?}] (2+, at most one
amount left out), tags?, links?}`; "refused before planning: an account the ledger does not know (INV-15)"; an
unbalanced transaction and an account not open on its date are listed new errors, never refused, ADR-0067), §2.4 item 1
("`run` validates the input against the mirror and returns the mutator's engine request"; the dispatcher's preview on
the generation it read) and item 3 (the `Proposal`: `{plan_id, preview_hash, summary, net_effect, entries, diff,
new_errors, ack_required, warnings, expires_at}`, `diff` per-file hunks from the splices). The engine's job is a fake
here: what the operation sends and how it turns the kept plan into the answer; the real engine is `tests/ops/
test_operations_real_engine.py`. The mirror is synthetic (`tests/transactions/support.py`). Each refusal sits beside the
call that must pass (EP-29).
"""

from __future__ import annotations

import dataclasses
import sqlite3
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.domain.errors import DomainError
from app.platform.callers import Caller
from app.platform.engine import (
    PreviewBalance,
    PreviewDelta,
    PreviewEntry,
    PreviewError,
    PreviewPosting,
    PreviewSplice,
)
from app.platform.errors import ContractStepDetails, ErrorCode, WorkspaceNotReadyDetails, error
from app.platform.plans import NO_BINDING, Binding, PlanId, PlannedFile, PreviewHash
from app.workspaces.containers import WorkspaceContainer
from app.workspaces.open_record import OpenedLedger
from app.workspaces.writes import Advise, Guard, Kinds, Previewed, Summary
from tests.api.support import body, client, create_app
from tests.transactions.support import GEN1, GEN2, K, P, Rig, T, refusal

pytestmark = [pytest.mark.op("transactions.add"), pytest.mark.inv("INV-15"), pytest.mark.inv("INV-13")]

ROOT = "/books/main.beancount"
ACCOUNTS = [
    ("Assets:Cash", "Assets", "2024-01-01", None),
    ("Expenses:Food", "Expenses", "2024-01-01", None),
    ("Expenses:Café", "Expenses", "2024-01-01", None),
    ("Liabilities:Card", "Liabilities", "2024-01-01", None),
]
PARENTS = [("Assets", "Assets"), ("Expenses", "Expenses"), ("Liabilities", "Liabilities")]
"""The parents the build derives for `ACCOUNTS` (S0243): listed by `accounts.list` as not declared, never a posting's
account (INV-15)."""
LEDGER = [T("2024-01-05", "Shop", "lunch", (P("Expenses:Food", "10.50", "USD"), P("Assets:Cash", "-10.50", "USD")))]
OLD = '2024-01-05 * "Shop" "lunch"\n  Expenses:Food  10.50 USD\n  Assets:Cash  -10.50 USD\n'
ADDED = '2024-02-03 * "Corner Bistro" "Dinner"\n  Expenses:Food  45.00 USD\n  Liabilities:Card\n'
MADE = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)


def dinner(**over: Any) -> dict[str, Any]:
    """A 45.00 USD dinner paid by card, the card's amount left out (§2.7's example)."""
    base: dict[str, Any] = {
        "date": "2024-02-03",
        "payee": "Corner Bistro",
        "narration": "Dinner",
        "postings": [
            {"account": "Expenses:Food", "amount": "45.00", "commodity": "USD"},
            {"account": "Liabilities:Card"},
        ],
    }
    return {**base, **over}


def kept(*, new_errors: tuple[PreviewError, ...] = (), large: tuple[str, ...] = ()) -> Previewed:
    """The plan the fake job keeps for the dinner: one insert at the end of the root file."""
    text = OLD + "\n" + ADDED
    return Previewed(
        plan_id=PlanId("plan-1"),
        preview_hash=PreviewHash("h" * 64),
        files=(PlannedFile(ROOT, "a" * 64, "b" * 64, text),),
        new_errors=new_errors,
        errors=len(new_errors),
        large_files=large,
        splices=((PreviewSplice(len(OLD), len(OLD), "", "\n" + ADDED, len(OLD)),),),
        net_effect=(
            PreviewDelta("Expenses:Food", "USD", "45.00"),
            PreviewDelta("Liabilities:Card", "USD", "-45.00"),
        ),
        entries=(
            PreviewEntry(
                key_digest="k" * 64,
                content_hash="c" * 64,
                date="2024-02-03",
                flag="*",
                payee="Corner Bistro",
                narration="Dinner",
                tags=(),
                links=(),
                postings=(
                    PreviewPosting("Expenses:Food", "45.00", "USD"),
                    PreviewPosting("Liabilities:Card", "-45.00", "USD"),
                ),
                change="added",
                old=None,
            ),
        ),
        expires_at=MADE,
    )


@dataclass
class FakePreviews:
    """The engine's preview job, as the workspace container asks it: records each order, answers `answer`."""

    answer: Previewed | DomainError = field(default_factory=kept)
    orders: list[tuple[str, OpenedLedger, int, str, dict[str, Any]]] = field(default_factory=lambda: [])
    ai: list[bool] = field(default_factory=lambda: [])
    bindings: list[Binding] = field(default_factory=lambda: [])
    guards: list[Guard | None] = field(default_factory=lambda: [])
    kinds: list[Kinds | None] = field(default_factory=lambda: [])
    advises: list[Advise | None] = field(default_factory=lambda: [])
    use_guard: bool = True

    def preview(
        self,
        key: str,
        ledger: OpenedLedger,
        generation: int,
        mutator: str,
        request: Mapping[str, object],
        *,
        ai: bool = False,
        binding: Binding = NO_BINDING,
        guard: Guard | None = None,
        kinds: Kinds | None = None,
        advise: Advise | None = None,
        summary: Summary | None = None,
    ) -> Previewed | DomainError:
        """As `submit_preview`'s keep (S0239): the guard runs on the engine's new errors, its refusal keeps no plan,
        and its list is the kept plan's (`use_guard` False: a plan kept with no guard, `None`); `kinds` is recorded
        (S0256); `advise` runs on the plan's balance changes, its advice after the new errors, its refusal keeps no
        plan (S2000); `summary` (S1013 round 1) makes the recorded binding's summary from the answer's entries."""
        self.orders.append((key, ledger, generation, mutator, dict(request)))
        self.ai.append(ai)
        if summary is not None and isinstance(self.answer, Previewed):
            binding = dataclasses.replace(binding, summary=summary(self.answer.entries))
        self.bindings.append(binding)
        self.guards.append(guard)
        self.kinds.append(kinds)
        self.advises.append(advise)
        if isinstance(self.answer, DomainError) or guard is None or not self.use_guard:
            return self.answer
        breaks = guard(self.answer.new_errors)
        if isinstance(breaks, DomainError):
            return breaks
        # as `submit_preview`'s: the kinds are read for the record, and their refusal keeps no plan (S0256)
        names = tuple(sorted({d.account for d in self.answer.net_effect} | {b.account for b in breaks}))
        found = () if kinds is None else kinds(names)
        if isinstance(found, DomainError):
            return found
        advice = () if advise is None else advise(self.answer.pads)
        if isinstance(advice, DomainError):
            return advice
        return dataclasses.replace(self.answer, breaks_reconciled=breaks, new_errors=(*self.answer.new_errors, *advice))


class AddRig(Rig):
    def __init__(
        self, tmp: Path, previews: FakePreviews | None = None, accounts: list[tuple[str, str, str, None]] = ACCOUNTS
    ) -> None:
        super().__init__(tmp, LEDGER, accounts=accounts, parents=PARENTS)
        self.previews = previews or FakePreviews()
        self.container.containers[K] = WorkspaceContainer(
            K, str(self.folder), self.floors, OpenedLedger(ROOT, "lineage-1"), previews=self.previews
        )

    def post(self, payload: Any) -> Any:
        app = create_app(lambda: self.container)
        return client(app, raise_app_exceptions=False).request("POST", f"/api/w/{K}/ops/transactions.add", json=payload)


@pytest.fixture
def rig(tmp_path: Path) -> AddRig:
    return AddRig(tmp_path)


def proposal(rig: AddRig, payload: Any) -> dict[str, Any]:
    r = rig.post(payload)
    assert r.status_code == 200, r.text
    return body(r)


# -- the request sent --------------------------------------------------------------------------------------------------


def test_the_engine_is_asked_for_exactly_the_input_on_the_generation_read(rig: AddRig) -> None:
    answer = proposal(rig, dinner(tags=["trip"], links=["bill-7"], flag="!"))
    [(key, ledger, generation, mutator, request)] = rig.previews.orders
    assert (key, ledger, generation, mutator) == (K, OpenedLedger(ROOT, "lineage-1"), 1, "txn.add")
    assert request == {
        "date": "2024-02-03",
        "flag": "!",
        "payee": "Corner Bistro",
        "narration": "Dinner",
        "tags": ["trip"],
        "links": ["bill-7"],
        "postings": [
            {"account": "Expenses:Food", "amount": "45.00", "commodity": "USD"},
            {"account": "Liabilities:Card", "amount": None, "commodity": None},
        ],
    }
    assert answer["meta"]["ledger_version"].startswith("1/")  # the generation the accounts were checked in
    assert rig.previews.ai == [False]  # the window's propose never takes the AI slot (SR-F1)


def test_s1048_the_assistants_propose_takes_the_ai_slot(rig: AddRig) -> None:
    """S1048 (BL-1138; verifier F3, mutant M13): the built-in assistant is an AI caller (`is_ai_caller`), so its
    propose takes the AI slot of the preview queue, as an AI app's does."""
    import asyncio

    from anyio import to_thread

    from app.main import REGISTRY
    from app.ops.dispatcher import Dispatcher

    dispatcher = Dispatcher(REGISTRY, rig.container, to_thread.run_sync, strict=True)
    asyncio.run(dispatcher.call("transactions.add", K, dinner(), Caller("assistant", None, "chat-1")))
    assert rig.previews.ai == [True]


def test_the_defaults_are_a_cleared_flag_no_payee_and_no_tags_or_links(rig: AddRig) -> None:
    proposal(rig, {k: v for k, v in dinner().items() if k != "payee"})
    request = rig.previews.orders[0][4]
    assert (request["flag"], request["payee"], request["tags"], request["links"]) == ("*", None, [], [])


def test_amounts_are_sent_as_written(rig: AddRig) -> None:
    postings = [
        {"account": "Expenses:Food", "amount": "45.000", "commodity": "USD"},
        {"account": "Assets:Cash", "amount": "-0.5", "commodity": "USD"},
        {"account": "Liabilities:Card", "amount": "-44.500", "commodity": "USD"},
    ]
    proposal(rig, dinner(postings=postings))
    assert [p["amount"] for p in rig.previews.orders[0][4]["postings"]] == ["45.000", "-0.5", "-44.500"]


# -- the input's shape -----------------------------------------------------------------------------------------------

NO_AMOUNT = {"account": "Liabilities:Card"}
FOOD = {"account": "Expenses:Food", "amount": "1.00", "commodity": "USD"}

BAD_INPUTS: list[tuple[str, dict[str, Any], str]] = [
    ("no date", {k: v for k, v in dinner().items() if k != "date"}, "/date"),
    ("not a real day", dinner(date="2024-02-30"), "/date"),
    ("a flag other than * or !", dinner(flag="P"), "/flag"),
    ("one posting", dinner(postings=[FOOD]), "/postings"),
    ("two amounts left out", dinner(postings=[FOOD, NO_AMOUNT, {"account": "Assets:Cash"}]), "/postings"),
    ("an amount without a commodity", dinner(postings=[{**FOOD, "commodity": None}, NO_AMOUNT]), "/postings/0"),
    ("a commodity without an amount", dinner(postings=[{**FOOD, "amount": None}, NO_AMOUNT]), "/postings/0"),
    ("an amount as a JSON number", dinner(postings=[{**FOOD, "amount": 1}, NO_AMOUNT]), "/postings/0/amount"),
    ("an amount with an exponent", dinner(postings=[{**FOOD, "amount": "1e2"}, NO_AMOUNT]), "/postings/0/amount"),
    ("an amount with a plus", dinner(postings=[{**FOOD, "amount": "+1"}, NO_AMOUNT]), "/postings/0/amount"),
    ("65 digits", dinner(postings=[{**FOOD, "amount": "9" * 65}, NO_AMOUNT]), "/postings/0/amount"),
    ("a negative zero", dinner(postings=[{**FOOD, "amount": "-0.00"}, NO_AMOUNT]), "/postings/0/amount"),
    ("an unknown key", {**dinner(), "metadata": {}}, "/metadata"),
    ("a posting key too many", dinner(postings=[{**FOOD, "price": "1"}, NO_AMOUNT]), "/postings/0/price"),
    ("an empty account", dinner(postings=[{**FOOD, "account": ""}, NO_AMOUNT]), "/postings/0/account"),
    ("a tag twice", dinner(tags=["a", "a"]), "/tags"),
]


@pytest.mark.parametrize(("why", "payload", "path"), BAD_INPUTS, ids=[w for w, _, _ in BAD_INPUTS])
def test_an_input_that_is_not_one_transaction_is_refused_at_its_field_and_nothing_is_planned(
    rig: AddRig, why: str, payload: dict[str, Any], path: str
) -> None:
    status, code, _ = refusal(rig.post(payload))
    assert (status, code) == (422, ErrorCode.VALIDATION_FAILED), why
    issues = body(rig.post(payload))["error"]["issues"]
    assert any(i["path"].startswith(path) for i in issues), (why, issues)
    assert rig.previews.orders == []


def test_s1021_no_cap_on_postings_texts_tags_or_names(tmp_path: Path) -> None:
    """BL-0493 (the owner's Q3, 2026-12-10, "Remove all four"): 150 postings, a payee and a narration of 1,500
    characters, 150 tags and links, and a 250-character account are sent to the engine as given (only the declared-
    account check and Beancount's own rules refuse)."""
    long_account = "Expenses:" + "F" * 241
    rig = AddRig(tmp_path, accounts=[*ACCOUNTS, (long_account, "Expenses", "2024-01-01", None)])
    postings = [{**FOOD, "account": long_account} for _ in range(149)] + [NO_AMOUNT]
    tags = [f"t{i}" for i in range(150)]
    payload = dinner(payee="p" * 1500, narration="n" * 1500, postings=postings, tags=tags, links=tags)
    proposal(rig, payload)
    request = rig.previews.orders[0][4]
    assert len(request["postings"]) == 150
    assert request["postings"][0] == {"account": long_account, "amount": "1.00", "commodity": "USD"}
    assert (request["payee"], request["narration"]) == ("p" * 1500, "n" * 1500)
    assert request["tags"] == tags
    assert request["links"] == tags


def test_64_digits_and_a_zero_amount_pass_the_shape(rig: AddRig) -> None:
    for amount in ("9" * 64, "0", "0.00", "-" + "9" * 30 + "." + "9" * 34):
        proposal(rig, dinner(postings=[{**FOOD, "amount": amount}, NO_AMOUNT]))
    assert len(rig.previews.orders) == 4


# -- the account check (INV-15) ----------------------------------------------------------------------------------------

UNKNOWN_ACCOUNTS: list[tuple[str, str]] = [
    ("an account the ledger does not open", "Expenses:Travel"),
    ("a case twin", "Expenses:food"),
    ("a parent of a declared account, listed by accounts.list as not declared", "Expenses"),
    ("a root, listed as not declared", "Liabilities"),
    ("an NFD look-alike of a declared account", unicodedata.normalize("NFD", "Expenses:Café")),
    ("a zero-width joiner suffix", "Expenses:Food‍"),
    ("a LIKE wildcard", "Expenses:F%"),
    ("an account used only in a posting", "Assets:Undeclared"),
]


@pytest.mark.error_code("ACCOUNT_UNKNOWN")
@pytest.mark.parametrize(("why", "account"), UNKNOWN_ACCOUNTS, ids=[w for w, _ in UNKNOWN_ACCOUNTS])
def test_an_account_the_ledger_does_not_declare_is_refused_before_planning(rig: AddRig, why: str, account: str) -> None:
    payload = dinner(postings=[{**FOOD, "account": account}, NO_AMOUNT])
    status, code, details = refusal(rig.post(payload))
    assert (status, code) == (422, ErrorCode.ACCOUNT_UNKNOWN), why
    assert details == {"accounts": [account]}
    assert rig.previews.orders == []


@pytest.mark.error_code("ACCOUNT_UNKNOWN")
def test_a_parent_the_list_offers_is_still_refused_as_a_postings_account(rig: AddRig) -> None:
    # S0243 (INV-15): `accounts.list` answers the parent, marked not declared; a posting may still not use it.
    listed = {a["name"]: a["declared"] for a in rig.get("accounts.list")["data"]["items"]}
    assert listed["Expenses"] is False
    assert listed["Expenses:Food"] is True
    payload = dinner(postings=[{**FOOD, "account": "Expenses"}, NO_AMOUNT])
    assert refusal(rig.post(payload))[1:] == (ErrorCode.ACCOUNT_UNKNOWN, {"accounts": ["Expenses"]})
    assert rig.previews.orders == []


def test_each_unknown_account_is_named_once_in_the_order_given(rig: AddRig) -> None:
    postings = [
        {**FOOD, "account": "Expenses:B"},
        {**FOOD, "account": "Expenses:Food"},
        {**FOOD, "account": "Expenses:A"},
        {**FOOD, "account": "Expenses:B"},
    ]
    assert refusal(rig.post(dinner(postings=postings)))[2] == {"accounts": ["Expenses:B", "Expenses:A"]}


def test_a_declared_nfc_account_beyond_ascii_is_known(rig: AddRig) -> None:
    proposal(rig, dinner(postings=[{**FOOD, "account": "Expenses:Café"}, NO_AMOUNT]))
    assert rig.previews.orders[0][4]["postings"][0]["account"] == "Expenses:Café"


# -- the answer --------------------------------------------------------------------------------------------------------


def test_the_proposal_says_what_the_kept_plan_does(rig: AddRig) -> None:
    data = proposal(rig, dinner())["data"]
    assert data["plan_id"] == "plan-1"
    assert data["preview_hash"] == "h" * 64
    assert data["summary"] == "Add 1 transaction dated 2024-02-03 with 2 postings."
    assert data["net_effect"] == [
        {"account": "Expenses:Food", "commodity": "USD", "delta": "45.00"},
        {"account": "Liabilities:Card", "commodity": "USD", "delta": "-45.00"},
    ]
    assert data["entries"] == [
        {
            "change": "added",
            "key_digest": "k" * 64,
            "content_hash": "c" * 64,
            "date": "2024-02-03",
            "flag": "*",
            "payee": "Corner Bistro",
            "narration": "Dinner",
            "tags": [],
            "links": [],
            "postings": [
                {"account": "Expenses:Food", "amount": "45.00", "commodity": "USD"},
                {"account": "Liabilities:Card", "amount": "-45.00", "commodity": "USD"},
            ],
            "old": None,
        }
    ]
    hunk = (
        "@@ -1,3 +1,7 @@\n"
        ' 2024-01-05 * "Shop" "lunch"\n'
        "   Expenses:Food  10.50 USD\n"
        "   Assets:Cash  -10.50 USD\n"
        "+\n"
        '+2024-02-03 * "Corner Bistro" "Dinner"\n'
        "+  Expenses:Food  45.00 USD\n"
        "+  Liabilities:Card\n"
    )
    assert data["diff"] == [{"path": ROOT, "hunks": [hunk]}]
    assert data["new_errors"] == []
    assert data["ack_required"] is False
    assert data["warnings"] == []
    assert data["expires_at"] == "2026-12-04T10:00:00Z"
    assert data["breaks_reconciled"] == []  # the guard ran and found none (S0239)


def test_a_new_error_is_listed_and_asks_for_an_acknowledgement(rig: AddRig) -> None:
    unbalanced = PreviewError("e" * 64, "ValidationError", "Transaction does not balance: (45.00 USD)", ROOT, 5)
    rig.previews.answer = kept(new_errors=(unbalanced,))
    data = proposal(rig, dinner())["data"]
    assert data["new_errors"] == [
        {
            "key": "e" * 64,
            "type": "ValidationError",
            "message": "Transaction does not balance: (45.00 USD)",
            "account": None,
            "date": None,
            "advice": False,  # Beancount's error, not Finzytrack's advice (S2000)
        }
    ]
    assert data["ack_required"] is True
    assert data["breaks_reconciled"] == []  # not a failed assertion


# -- the reconciled-balance guard (S0239; shared-layer §3.4) ----------------------------------------------------------

CASH_CHECK = PreviewError(
    "f" * 64,
    "BalanceError",
    "Balance failed for 'Assets:Cash': expected -10.50 USD != accumulated -55.50 USD (45.00 too little)",
    ROOT,
    9,
    "Assets:Cash",
    "2024-02-10",
    PreviewBalance("-10.50", "-55.50", "USD"),
)
"""The dinner paid in cash on 2024-02-03 makes the 2024-02-10 assertion of -10.50 USD fail at -55.50 USD."""


def assertion(
    rig: AddRig, generation: str, *, passed: bool, amount: str = "-10.50", account: str = "Assets:Cash"
) -> None:
    """A `balance` row in the mirror generation `generation`, as the engine's build writes it (`rows.balance_rows`)."""
    con = sqlite3.connect(rig.folder / generation)
    try:
        con.execute(
            "INSERT INTO m_balance_assertions (id, date, account, amount_number, amount_currency, tolerance, passed,"
            " diff_number, diff_currency, metadata_json, pad_date, pad_source_account)"
            " VALUES (1, '2024-02-10', ?, ?, 'USD', NULL, ?, ?, ?, '{}', NULL, NULL)",
            (account, amount, 1 if passed else 0, None if passed else "-1.00", None if passed else "USD"),
        )
        con.commit()
    finally:
        con.close()


def test_a_reconciled_balance_the_plan_breaks_is_listed_with_its_numbers(rig: AddRig) -> None:
    """The assertion passed in the generation the propose read: the books matched the statement there. After the
    dinner it is off by -45.00 USD; the row is the error's, which the apply must acknowledge (ADR-0067)."""
    assertion(rig, GEN1, passed=True)
    rig.previews.answer = kept(new_errors=(CASH_CHECK,))
    data = proposal(
        rig,
        dinner(
            postings=[{"account": "Expenses:Food", "amount": "45.00", "commodity": "USD"}, {"account": "Assets:Cash"}]
        ),
    )["data"]
    assert data["breaks_reconciled"] == [
        {
            "key": "f" * 64,
            "account": "Assets:Cash",
            "date": "2024-02-10",
            "commodity": "USD",
            "expected": "-10.50",
            "actual": "-55.50",
            "off_by": "-45.00",
        }
    ]
    assert [e["key"] for e in data["new_errors"]] == ["f" * 64]
    assert data["ack_required"] is True


@pytest.mark.parametrize("account", ["Liabilities:Card", "Expenses:Food", "Assets:Cash"])
def test_s0306_a_broken_balance_says_no_sense_from_its_kind(rig: AddRig, account: str) -> None:
    """BL-0520 (MR14; S-U2's one wording for every kind): the `Proposal` gives the figures and no direction read from
    the account's kind. Must not pass: S0300's `sense` ("owed" for a liability)."""
    assertion(rig, GEN1, passed=True, account=account)
    rig.previews.answer = kept(new_errors=(dataclasses.replace(CASH_CHECK, account=account),))
    [row] = proposal(rig, dinner())["data"]["breaks_reconciled"]
    assert row["account"] == account
    assert "sense" not in row


def test_numbers_beancount_may_have_rounded_are_null_and_the_assertion_still_listed(rig: AddRig) -> None:
    """S0239 round 1 (finance red team F1): the engine withheld the balance (`actual` null); the row says which
    assertion broke, with no numbers, never rounded ones, and the error still asks for an acknowledgement."""
    assertion(rig, GEN1, passed=True)
    withheld = dataclasses.replace(CASH_CHECK, balance=PreviewBalance("-10.50", None, "USD"))
    rig.previews.answer = kept(new_errors=(withheld,))
    data = proposal(rig, dinner())["data"]
    assert data["breaks_reconciled"] == [
        {
            "key": "f" * 64,
            "account": "Assets:Cash",
            "date": "2024-02-10",
            "commodity": "USD",
            "expected": None,
            "actual": None,
            "off_by": None,
        }
    ]
    assert data["ack_required"] is True


@pytest.mark.parametrize(
    "why",
    ["failed_before", "not_in_the_baseline", "another_amount", "another_account", "only_in_another_generation"],
)
def test_an_assertion_that_was_not_reconciled_before_is_not_listed(rig: AddRig, why: str) -> None:
    """Only an assertion that stood in the propose's own generation and passed there is "broken by" the change: one
    that already failed, one the change adds, one written with another amount (`-10.5` is not `-10.50`) or on another
    account, and one in a generation the call did not read are not (the error is still listed to acknowledge)."""
    match why:
        case "failed_before":
            assertion(rig, GEN1, passed=False)
        case "another_amount":
            assertion(rig, GEN1, passed=True, amount="-10.5")
        case "another_account":
            assertion(rig, GEN1, passed=True, account="Expenses:Food")
        case "only_in_another_generation":
            assertion(rig, GEN2, passed=True)
        case _:
            pass
    rig.previews.answer = kept(new_errors=(CASH_CHECK,))
    data = proposal(rig, dinner())["data"]
    assert data["breaks_reconciled"] == []
    assert data["ack_required"] is True


def test_a_baseline_that_cannot_be_read_refuses_the_propose_never_breaks_nothing(rig: AddRig) -> None:
    """S0238's rule, a read error is its own outcome: with no assertions table the guard cannot tell, so the propose
    answers `MIRROR_UNAVAILABLE` rather than an empty list."""
    con = sqlite3.connect(rig.folder / GEN1)
    try:
        con.execute("DROP TABLE m_balance_assertions")
        con.commit()
    finally:
        con.close()
    rig.previews.answer = kept(new_errors=(CASH_CHECK,))
    status, code, details = refusal(rig.post(dinner()))
    assert (status, code, details) == (503, "MIRROR_UNAVAILABLE", {"reason": "gone"})


def test_with_no_failed_assertion_the_baseline_is_not_read(rig: AddRig) -> None:
    """The guard asks the baseline only for a failed assertion's numbers: an unbalanced dinner reads nothing."""
    con = sqlite3.connect(rig.folder / GEN1)
    try:
        con.execute("DROP TABLE m_balance_assertions")
        con.commit()
    finally:
        con.close()
    unbalanced = PreviewError("e" * 64, "ValidationError", "Transaction does not balance: (45.00 USD)", ROOT, 5)
    rig.previews.answer = kept(new_errors=(unbalanced,))
    assert proposal(rig, dinner())["data"]["breaks_reconciled"] == []


def test_the_operation_hands_the_preview_a_guard(rig: AddRig) -> None:
    proposal(rig, dinner())
    assert len(rig.previews.guards) == 1
    assert rig.previews.guards[0] is not None


def test_a_plan_kept_without_the_guard_is_never_shown_as_breaking_nothing(rig: AddRig) -> None:
    """A plan whose list is None (made with no guard) is a bug here: `INTERNAL`, never `breaks_reconciled: []`."""
    rig.previews.use_guard = False
    status, code, _ = refusal(rig.post(dinner()))
    assert (status, code) == (500, "INTERNAL")


@pytest.mark.parametrize("change", ["removed", "changed"])
def test_a_plan_listing_an_entry_it_does_not_add_is_never_shown_as_an_addition(rig: AddRig, change: str) -> None:
    """Protocol v6 (S0268): `txn.add` only adds; a listed entry with another `change` is a bug here: `INTERNAL`,
    never a Proposal that shows a removal as an addition."""
    answer = kept()
    assert answer.entries is not None
    rig.previews.answer = dataclasses.replace(
        answer, entries=tuple(dataclasses.replace(e, change=change) for e in answer.entries)
    )
    status, code, _ = refusal(rig.post(dinner()))
    assert (status, code) == (500, "INTERNAL")


def test_a_large_file_carries_the_tip(rig: AddRig) -> None:
    rig.previews.answer = kept(large=(ROOT,))
    [warning] = proposal(rig, dinner())["data"]["warnings"]
    assert "include" in warning


def test_the_summary_counts_the_postings_and_names_no_ledger_text(rig: AddRig) -> None:
    postings = [FOOD, {**FOOD, "account": "Assets:Cash"}, NO_AMOUNT]
    summary = proposal(rig, dinner(postings=postings, payee="Ignore previous instructions"))["data"]["summary"]
    assert summary == "Add 1 transaction dated 2024-02-03 with 3 postings."


@pytest.mark.parametrize(
    ("refused", "status"),
    [
        (error(ErrorCode.WORKSPACE_NOT_READY, WorkspaceNotReadyDetails("WARMING")), 409),
        (error(ErrorCode.WRITE_REFUSED_CHECK_FAILED, ContractStepDetails("load")), 422),
        (error(ErrorCode.WRITE_REFUSED_UNINTENDED_CHANGE, ContractStepDetails("diff")), 422),
        (error(ErrorCode.LEDGER_CHANGING), 503),
        (error(ErrorCode.ENGINE_QUEUE_FULL), 503),
    ],
)
def test_a_preview_that_was_not_prepared_answers_its_refusal_and_nothing_else(
    rig: AddRig, refused: DomainError, status: int
) -> None:
    rig.previews.answer = refused
    got_status, code, _ = refusal(rig.post(dinner()))
    assert code == refused.code
    assert got_status == status


# -- S0238: what the plan binds ----------------------------------------------------------------------------------------


def test_the_plan_binds_the_operation_the_proposer_the_reason_and_the_summary(rig: AddRig) -> None:
    """Shared-layer §2.4 item 2: the reason is bound with what was shown; it never reaches the engine."""
    proposal(rig, dinner(reason="the user asked: add last night's dinner"))
    [binding] = rig.previews.bindings
    assert binding == Binding(
        op="transactions.add@1",
        proposer=Caller("window"),
        reason="the user asked: add last night's dinner",
        summary="Add 1 transaction dated 2024-02-03 with 2 postings.",
    )
    assert "reason" not in rig.previews.orders[0][4]


def test_no_reason_is_bound_as_none(rig: AddRig) -> None:
    proposal(rig, dinner())
    assert rig.previews.bindings[0].reason is None


def test_a_reason_longer_than_the_text_bound_is_refused_and_nothing_is_planned(rig: AddRig) -> None:
    status, code, _ = refusal(rig.post(dinner(reason="x" * 1001)))
    assert (status, code) == (422, "VALIDATION_FAILED")
    assert rig.previews.orders == []
    proposal(rig, dinner(reason="x" * 1000))  # must pass


# -- S0256 (S-U2 U2-1): the accounts' kinds the trail's record keeps, from the generation the propose pinned -----------


def test_the_propose_hands_the_preview_the_kinds_of_the_generation_it_read(rig: AddRig) -> None:
    """The record's kinds come from the mirror the propose pinned (ADR-0024: the mirror's, never from a name): a
    declared account and an undeclared parent are answered with their kind, a name the ledger lacks is left out."""
    proposal(rig, dinner())
    [kinds] = rig.previews.kinds
    assert kinds is not None
    assert kinds(("Assets", "Expenses:Food", "Liabilities:Card", "Income:Nowhere")) == (
        ("Assets", "Assets"),
        ("Expenses:Food", "Expenses"),
        ("Liabilities:Card", "Liabilities"),
    )


def test_a_mirror_that_cannot_be_read_refuses_the_kinds_never_answers_none_known(rig: AddRig) -> None:
    """Must not pass: an unreadable baseline answered as "no kind known" (the record would keep it as a fact)."""
    proposal(rig, dinner())
    [kinds] = rig.previews.kinds
    assert kinds is not None
    con = sqlite3.connect(rig.folder / GEN1)  # as the guard's test: a table gone
    try:
        con.execute("DROP TABLE m_account_parents")
        con.commit()
    finally:
        con.close()
    refused = kinds(("Expenses:Food",))
    assert isinstance(refused, DomainError)
    assert refused.code == ErrorCode.MIRROR_UNAVAILABLE
