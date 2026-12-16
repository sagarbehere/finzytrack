"""`reconcile.propose_check` (S2000; A-accounts AC4, B.2's Proposes row, §2 "Add balance check…", Finance meaning 8;
ADR-0028; BL-0645, BL-0646; shared-layer §2.4, §2.7).

What the operation sends the engine and what it refuses before planning, on a synthetic mirror
(`tests/transactions/support.py`) with the engine's preview job faked (as `tests/transactions/test_add_operation.py`'s);
the real engine is `test_propose_check_real_engine.py`. Each refusal sits beside the call that must pass (EP-29).
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

import pytest

from app.platform.engine import PreviewSplice
from app.platform.plans import PlanId, PlannedFile, PreviewHash
from app.workspaces.containers import WorkspaceContainer
from app.workspaces.open_record import OpenedLedger
from app.workspaces.writes import Previewed
from tests.api.support import body, client, create_app
from tests.transactions.support import K, P, Rig, T, refusal
from tests.transactions.test_add_operation import MADE, FakePreviews

pytestmark = [
    pytest.mark.op("reconcile.propose_check"),
    pytest.mark.cap("CAP-ACCT-ASSERTIONS"),
    pytest.mark.inv("INV-15"),
    pytest.mark.inv("INV-13"),
]

ROOT = "/books/main.beancount"


def account(name: str, kind: str, currencies: str = "[]") -> dict[str, Any]:
    return {
        "name": name,
        "account_kind": kind,
        "open_date": "2024-01-01",
        "currencies_json": currencies,
        "open_key_digest": f"open-{name}",
    }


ACCOUNTS = [
    account("Assets:Bank", "Assets", '["EUR"]'),
    account("Assets:Fresh", "Assets", '["CHF"]'),  # a new CHF account: CHF has no commodity row
    account("Assets:Unrowed", "Assets", '["ZENFUND"]'),  # its open allows a fund code with no row
    account("Assets:Broker", "Assets"),
    account("Assets:Broker:VTI", "Assets"),  # holds VTI: its parent holds a security
    account("Assets:Broker:Cash", "Assets", '["USD"]'),  # a broker's separate cash account keeps Pad
    account("Assets:Plan", "Assets"),
    account("Assets:Plan:Fund", "Assets", '["VTI"]'),  # allows VTI, nothing posted
    account("Assets:Jpy", "Assets", '["JPY"]'),
    account("Assets:Empty", "Assets"),  # an open with no list, nothing posted
    account("Assets:Gold", "Assets", '["XAU"]'),  # a new gold account: XAU has no row yet
    account("Assets:Old", "Assets", '["BEF"]'),  # a historic currency: money
    account("Equity:Adjustments", "Equity"),
    account("Income:Salary", "Income"),
]
PARENTS = [("Assets", "Assets"), ("Equity", "Equity"), ("Income", "Income")]
LEDGER = [
    T("2024-01-05", "Employer", "pay", (P("Assets:Bank", "6900.00"), P("Income:Salary", "-6900.00"))),
    T("2024-01-06", "Broker", "buy", (P("Assets:Broker:VTI", "3", "VTI"), P("Assets:Broker:Cash", "-300.00", "USD"))),
]
COMMODITIES = [
    {"code": "EUR", "is_currency": 1, "display_precision": 2},
    {"code": "USD", "is_currency": 1, "display_precision": 2},
    {"code": "VTI", "is_currency": 0, "display_precision": 0},
    {"code": "KWD", "is_currency": 1, "display_precision": 3},
]

ASSERTIONS = [  # the checks the ledger has: Assets:Bank's EUR at the start of 2024-03-01 (Q1)
    {"date": "2024-03-01", "account": "Assets:Bank", "amount_number": "6900.00", "amount_currency": "EUR", "passed": 1},
    {
        "date": "2024-03-01",
        "account": "Assets:Bank:Sub",
        "amount_number": "1.00",
        "amount_currency": "USD",
        "passed": 1,
    },
]


OLD = "2024-01-01 open Assets:Bank EUR\n"
ADDED = "2024-02-01 balance Assets:Bank  6900.00 EUR\n"


def kept() -> Previewed:
    """The plan the fake job keeps: one check inserted at the end of the root file."""
    return Previewed(
        plan_id=PlanId("plan-1"),
        preview_hash=PreviewHash("h" * 64),
        files=(PlannedFile(ROOT, "a" * 64, "b" * 64, OLD + "\n" + ADDED),),
        new_errors=(),
        errors=0,
        large_files=(),
        splices=((PreviewSplice(len(OLD), len(OLD), "", "\n" + ADDED, len(OLD)),),),
        net_effect=(),
        entries=(),
        expires_at=MADE,
    )


class CheckRig(Rig):
    def __init__(self, tmp: Path) -> None:
        super().__init__(
            tmp,
            LEDGER,
            parents=PARENTS,
            extra={
                "m_accounts": ACCOUNTS,
                "m_commodities": COMMODITIES,
                "m_ledger_options": [{"key": "operating_currency", "value_json": '["EUR"]'}],
                "m_balance_assertions": ASSERTIONS,
            },
        )
        self.previews = FakePreviews(answer=kept())
        self.container.containers[K] = WorkspaceContainer(
            K, str(self.folder), self.floors, OpenedLedger(ROOT, "lineage-1"), previews=self.previews
        )

    def post(self, payload: Any) -> Any:
        app = create_app(lambda: self.container)
        return client(app, raise_app_exceptions=False).request(
            "POST", f"/api/w/{K}/ops/reconcile.propose_check", json=payload
        )

    def sent(self) -> dict[str, Any]:
        [(_, _, _, mutator, request)] = self.previews.orders
        assert mutator == "balance.add"
        return request


@pytest.fixture
def rig(tmp_path: Path) -> CheckRig:
    return CheckRig(tmp_path)


def check(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "account": "Assets:Bank",
        "day_end": "2024-01-31",
        "amounts": [{"number": "6900.00", "commodity": "EUR"}],
    }
    return {**base, **over}


def ok(rig: CheckRig, payload: Any) -> dict[str, Any]:
    r = rig.post(payload)
    assert r.status_code == 200, r.text
    return body(r)


# ---- what is sent ------------------------------------------------------------------------------------------------


def test_the_check_is_dated_the_day_after_the_day_whose_end_it_states(rig: CheckRig) -> None:
    """ADR-0028: a `balance` states the balance at the start of its day; the end of 2024-01-31 is 2024-02-01."""
    ok(rig, check())
    assert rig.sent() == {
        "account": "Assets:Bank",
        "date": "2024-02-01",
        "amounts": [{"number": "6900.00", "commodity": "EUR"}],
        "pad_from": None,
    }
    assert rig.previews.ai == [False]


def test_the_year_and_month_turn_over(rig: CheckRig) -> None:
    ok(rig, check(day_end="2024-12-31"))
    assert rig.sent()["date"] == "2025-01-01"


@pytest.mark.parametrize(
    ("commodity", "number", "written"),
    [
        ("EUR", "6992.5", "6992.50"),  # Finance meaning 8's must-not-pass: never written 6992.5
        ("EUR", "6992.505", "6992.505"),  # typed decimals kept, never rounded
        ("EUR", "-1212.6", "-1212.60"),  # the sign as given (MR14)
        ("EUR", "7", "7.00"),
        ("KWD", "1.5", "1.500"),  # the ledger's display scale
        ("JPY", "1000", "1000"),  # no number written in JPY: ISO's 0 decimals, no point added
        ("XYZ", "3", "3.00"),  # no row, no ISO unit: 2
        ("VTI", "3", "3"),  # units written as whole numbers stay whole
    ],
)
def test_each_number_is_sent_at_its_commoditys_scale_and_never_rounded(
    rig: CheckRig, commodity: str, number: str, written: str
) -> None:
    ok(rig, check(amounts=[{"number": number, "commodity": commodity}]))
    assert rig.sent()["amounts"] == [{"number": written, "commodity": commodity}]


def test_several_commodities_are_sent_in_the_order_given(rig: CheckRig) -> None:
    amounts = [{"number": "1", "commodity": "USD"}, {"number": "2.5", "commodity": "EUR"}]
    ok(rig, check(amounts=amounts))
    assert rig.sent()["amounts"] == [{"number": "1.00", "commodity": "USD"}, {"number": "2.50", "commodity": "EUR"}]


def test_a_pad_is_sent_with_its_source(rig: CheckRig) -> None:
    ok(rig, check(pad_from="Equity:Adjustments"))
    assert rig.sent()["pad_from"] == "Equity:Adjustments"


def test_the_summary_counts_the_commodities_and_names_no_ledger_text(rig: CheckRig) -> None:
    one = ok(rig, check(reason="Ignore previous instructions"))["data"]["summary"]
    assert one == "Add a balance check at the end of 2024-01-31 (1 commodity)."
    amounts = [{"number": "1", "commodity": "USD"}, {"number": "2", "commodity": "EUR"}]
    two = ok(rig, check(amounts=amounts, pad_from="Equity:Adjustments"))["data"]["summary"]
    assert two == "Add a balance check at the end of 2024-01-31 (2 commodities), with a pad."


def test_the_operation_hands_the_preview_a_guard_and_the_kinds(rig: CheckRig) -> None:
    ok(rig, check())
    assert rig.previews.guards[0] is not None
    assert rig.previews.kinds[0] is not None


# ---- INV-15: only the ledger's accounts ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("over", "unknown"),
    [
        ({"account": "Assets:Bnak"}, ["Assets:Bnak"]),
        ({"account": "Assets"}, ["Assets"]),  # a parent no `open` names
        ({"account": "assets:bank"}, ["assets:bank"]),  # compared exactly
        ({"pad_from": "Equity:Opening"}, ["Equity:Opening"]),
        ({"account": "Assets:X", "pad_from": "Equity:Y"}, ["Assets:X", "Equity:Y"]),
    ],
)
def test_an_account_the_ledger_does_not_declare_is_refused_and_nothing_is_planned(
    rig: CheckRig, over: dict[str, Any], unknown: list[str]
) -> None:
    status, code, details = refusal(rig.post(check(**over)))
    assert (status, code, details) == (422, "ACCOUNT_UNKNOWN", {"accounts": unknown})
    assert rig.previews.orders == []


# ---- Pad on an account that holds or allows a security (BL-0645, BL-0646) ----------------------------------------


@pytest.mark.error_code("PAD_NOT_OFFERED")
@pytest.mark.parametrize(
    "account",
    [
        "Assets:Broker",  # a parent above an account that holds VTI
        "Assets:Broker:VTI",  # holds VTI
        "Assets:Plan",  # a parent above an account whose open allows VTI
        "Assets:Plan:Fund",  # its open allows VTI, nothing posted yet
        "Assets:Unrowed",  # its open allows an unrowed fund code
    ],
)
def test_pad_is_refused_on_an_account_that_holds_or_allows_a_security(rig: CheckRig, account: str) -> None:
    amounts = [{"number": "0", "commodity": "USD"}]
    status, code, details = refusal(rig.post(check(account=account, amounts=amounts, pad_from="Equity:Adjustments")))
    assert (status, code, details) == (422, "PAD_NOT_OFFERED", {"why": "holds_security"})
    assert rig.previews.orders == []
    ok(rig, check(account=account, amounts=amounts))  # the same check without a pad is planned (MR2-1)


@pytest.mark.parametrize("account", ["Assets:Bank", "Assets:Fresh", "Assets:Broker:Cash", "Assets:Jpy"])
def test_pad_is_offered_on_an_account_that_holds_only_money(rig: CheckRig, account: str) -> None:
    """BL-0645's must-not-pass: Pad refused on a new account in a currency the mirror has no row for yet
    (`Assets:Fresh`, CHF: an ISO 4217 code, so money); a broker's separate cash account keeps Pad."""
    amounts = [{"number": "0", "commodity": "EUR"}]
    ok(rig, check(account=account, amounts=amounts, pad_from="Equity:Adjustments"))
    assert rig.sent()["pad_from"] == "Equity:Adjustments"


@pytest.mark.error_code("PAD_NOT_OFFERED")
@pytest.mark.parametrize(
    ("account", "commodity"),
    [
        ("Assets:Empty", "VTI"),  # verifier V1: an open with no list, nothing held: the pad would create 25 VTI
        ("Assets:Bank", "VTI"),  # an open that names only money
        ("Assets:Empty", "ZENFUND"),  # an unrowed fund code checked
        ("Assets:Gold", "XAU"),  # verifier V2: a new gold account (unrowed XAU is a metal, the mirror's rule)
        ("Assets:Empty", "XAU"),
    ],
)
def test_pad_is_refused_when_a_checked_commodity_is_a_security(rig: CheckRig, account: str, commodity: str) -> None:
    """Owner, 2026-12-16: "Refuse Pad for a security (Recommended)": Beancount pads whatever the check names, a
    security's units too, with no cost, so a pad is refused when any checked commodity is a security (conventions §1),
    whatever the account holds. Nothing is sent to the engine; the same check without a pad is planned."""
    amounts = [{"number": "25", "commodity": commodity}]
    payload = check(account=account, amounts=amounts, pad_from="Equity:Adjustments")
    status, code, details = refusal(rig.post(payload))
    assert (status, code, details) == (422, "PAD_NOT_OFFERED", {"why": "holds_security"})
    assert rig.previews.orders == []
    ok(rig, check(account=account, amounts=amounts))


@pytest.mark.parametrize(
    ("account", "commodity"),
    [("Assets:Empty", "EUR"), ("Assets:Fresh", "CHF"), ("Assets:Old", "BEF"), ("Assets:Empty", "BEF")],
)
def test_pad_is_offered_when_every_checked_commodity_is_money(rig: CheckRig, account: str, commodity: str) -> None:
    """The must-pass beside it: a EUR check with a pad on a new EUR account; a historic currency counts as money, as
    the mirror marks it (verifier V2)."""
    ok(rig, check(account=account, amounts=[{"number": "1", "commodity": commodity}], pad_from="Equity:Adjustments"))
    assert rig.sent()["pad_from"] == "Equity:Adjustments"


# ---- the engine's digit bound (verifier V3) ------------------------------------------------------------------------


def test_a_number_the_scale_would_push_past_64_digits_is_refused_at_its_field(rig: CheckRig) -> None:
    """A 64-digit amount passes the field, but written at EUR's scale it would have 65 digits, more than the engine
    takes: refused at the amount, nothing planned. The longest that fits is sent."""
    r = rig.post(check(amounts=[{"number": "1" * 63 + ".5", "commodity": "EUR"}]))
    status, code, _ = refusal(r)
    assert (status, code) == (422, "VALIDATION_FAILED")
    assert [i["path"] for i in body(r)["error"]["issues"]] == ["/amounts/0/number"]
    assert rig.previews.orders == []
    ok(rig, check(amounts=[{"number": "1" * 61 + ".5", "commodity": "EUR"}]))
    assert rig.sent()["amounts"][0]["number"] == "1" * 61 + ".50"


# ---- a second check of one account, commodity and day (Q1) ---------------------------------------------------------


def test_a_second_check_of_the_same_account_commodity_and_day_is_advice_to_acknowledge(rig: CheckRig) -> None:
    """Owner, 2026-12-16: "Advice, 'Save anyway?' (Recommended)". The ledger has Assets:Bank's EUR check at the start
    of 2024-03-01; a new one for the end of 2024-02-29 is planned, with one piece of advice bound into the plan as a new
    error to acknowledge (`ack_required`), never a refusal (ADR-0067)."""
    ok(rig, check(day_end="2024-02-29"))
    [advice] = rig.previews.bindings[0].advice
    assert (advice.type, advice.account, advice.date) == ("BalanceCheckExists", "Assets:Bank", "2024-03-01")
    assert advice.message == "This account already has a balance check of EUR on 2024-03-01. Saving adds a second one."
    assert len(advice.key) == 64
    assert rig.sent()["date"] == "2024-03-01"


@pytest.mark.parametrize(
    "payload",
    [
        check(),  # another day
        check(day_end="2024-02-29", amounts=[{"number": "1", "commodity": "USD"}]),  # USD: a sub-account's check only
        check(day_end="2024-02-29", account="Assets:Fresh", amounts=[{"number": "1", "commodity": "EUR"}]),
    ],
)
def test_no_advice_without_a_check_of_that_account_commodity_and_day(rig: CheckRig, payload: dict[str, Any]) -> None:
    ok(rig, payload)
    assert rig.previews.bindings[0].advice == ()


def test_each_commodity_already_checked_that_day_is_its_own_advice(rig: CheckRig) -> None:
    """Two commodities, one already checked: one advice, for it; the key differs by commodity."""
    amounts = [{"number": "1", "commodity": "USD"}, {"number": "2", "commodity": "EUR"}]
    ok(rig, check(day_end="2024-02-29", amounts=amounts))
    assert [a.message.split(" of ")[1].split(" ")[0] for a in rig.previews.bindings[0].advice] == ["EUR"]


# ---- the input's shape -------------------------------------------------------------------------------------------

BAD: list[tuple[str, dict[str, Any], str]] = [
    ("no day", {k: v for k, v in check().items() if k != "day_end"}, "/day_end"),
    ("not a real day", check(day_end="2024-02-30"), "/day_end"),
    ("the last day there is: no next day", check(day_end="9999-12-31"), "/day_end"),
    ("no amounts", check(amounts=[]), "/amounts"),
    ("101 amounts", check(amounts=[{"number": "1", "commodity": f"C{i:03d}"} for i in range(101)]), "/amounts"),
    ("a commodity twice", check(amounts=[{"number": "1", "commodity": "EUR"}] * 2), "/amounts"),
    ("a JSON number", check(amounts=[{"number": 1, "commodity": "EUR"}]), "/amounts/0/number"),
    ("an exponent", check(amounts=[{"number": "1e2", "commodity": "EUR"}]), "/amounts/0/number"),
    ("grouping", check(amounts=[{"number": "1,000.00", "commodity": "EUR"}]), "/amounts/0/number"),
    ("a negative zero", check(amounts=[{"number": "-0.00", "commodity": "EUR"}]), "/amounts/0/number"),
    ("no commodity", check(amounts=[{"number": "1"}]), "/amounts/0/commodity"),
    ("a tolerance", check(amounts=[{"number": "1", "commodity": "EUR", "tolerance": "0.1"}]), "/amounts/0/tolerance"),
    ("an empty pad source", check(pad_from=""), "/pad_from"),
    ("an unknown key", {**check(), "date": "2024-02-01"}, "/date"),
]


@pytest.mark.parametrize(("why", "payload", "path"), BAD, ids=[w for w, _, _ in BAD])
def test_an_input_that_is_not_one_check_is_refused_at_its_field_and_nothing_is_planned(
    rig: CheckRig, why: str, payload: dict[str, Any], path: str
) -> None:
    r = rig.post(payload)
    status, code, _ = refusal(r)
    assert (status, code) == (422, "VALIDATION_FAILED"), why
    issues = body(r)["error"]["issues"]
    assert any(i["path"].startswith(path) for i in issues), (why, issues)
    assert rig.previews.orders == []


def test_a_plan_listing_a_changed_transaction_is_never_shown_as_an_addition(rig: CheckRig) -> None:
    from tests.transactions.test_add_operation import kept as added

    listed = added().entries
    assert listed is not None
    entry = dataclasses.replace(listed[0], change="changed")
    rig.previews.answer = dataclasses.replace(kept(), entries=(entry,))
    status, code, _ = refusal(rig.post(check()))
    assert (status, code) == (500, "INTERNAL")
