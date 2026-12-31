"""`reconcile.propose_check` (S2000; A-accounts AC4, B.2's Proposes row, §2 "Add balance check…", Finance meaning 8;
ADR-0028; BL-0645, BL-0646; shared-layer §2.4, §2.7).

What the operation sends the engine and what it refuses before planning, on a synthetic mirror
(`tests/transactions/support.py`) with the engine's preview job faked (as `tests/transactions/test_add_operation.py`'s);
the real engine is `test_propose_check_real_engine.py`. Each refusal sits beside the call that must pass (EP-29).
"""

from __future__ import annotations

import asyncio
import dataclasses
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from anyio import to_thread

from app.accounts import checks
from app.changes import undo
from app.domain.errors import DomainError
from app.main import REGISTRY
from app.ops.dispatcher import Dispatcher
from app.platform.callers import Caller, CallerKind
from app.platform.engine import PreviewError, PreviewPad, PreviewSplice
from app.platform.errors import ErrorCode
from app.platform.plans import PlanId, PlannedFile, PreviewHash
from app.transactions import add, propose
from app.workspaces.containers import WorkspaceContainer
from app.workspaces.open_record import OpenedLedger
from app.workspaces.writes import Previewed
from tests.api.support import body, client, create_app
from tests.transactions.add_operation_support import MADE, FakePreviews
from tests.transactions.support import K, P, Rig, T, refusal

pytestmark = [
    pytest.mark.op("reconcile.propose_check"),
    pytest.mark.cap("CAP-ACCT-ASSERTIONS"),
    pytest.mark.inv("INV-15"),
    pytest.mark.inv("INV-13"),
]

ROOT = "/books/main.beancount"


def account(
    name: str, kind: str, currencies: str = "[]", opened: str = "2024-01-01", closed: str | None = None
) -> dict[str, Any]:
    return {
        "name": name,
        "account_kind": kind,
        "open_date": opened,
        "close_date": closed,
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
    # Round 5 (owner, 2026-12-17: "Count only open ones (Recommended)"): which sub-accounts make a parent, for a pad
    # dated 2024-01-31 (the check's date 2024-02-01)
    account("Assets:Retired", "Assets", '["EUR"]'),
    account("Assets:Retired:Old", "Assets", closed="2024-01-31"),  # closed on the pad's day: no check can follow
    account("Assets:Shut", "Assets", '["EUR"]'),
    account("Assets:Shut:Old", "Assets", closed="2024-02-01"),  # closed on the check's day: a check that day is valid
    account("Assets:Later", "Assets", '["EUR"]'),
    account("Assets:Later:Kid", "Assets", opened="2025-01-01"),  # opened after the pad: the pad reaches its checks
    account("Assets:Loose", "Assets", '["EUR"]'),  # Assets:Loose:Sub has postings but no open (V5-1)
    account("Assets:Stray", "Assets", '["EUR"]'),  # Assets:Stray:Sub has a check but no open
    account("Assets:Kept", "Assets", '["EUR"]'),
    account("Assets:Kept:Old", "Assets", closed="2023-12-31"),  # closed, but a check of it follows the pad
    account("Assets:Gone", "Assets", '["EUR"]'),
    account("Assets:Gone:Old", "Assets", closed="2023-12-31"),  # closed, its stray check on the pad's day
    account("Equity:Adjustments", "Equity"),
    account("Income:Salary", "Income"),
]
PARENTS = [("Assets", "Assets"), ("Equity", "Equity"), ("Income", "Income")]
LEDGER = [
    T("2024-01-05", "Employer", "pay", (P("Assets:Bank", "6900.00"), P("Income:Salary", "-6900.00"))),
    T("2024-01-06", "Broker", "buy", (P("Assets:Broker:VTI", "3", "VTI"), P("Assets:Broker:Cash", "-300.00", "USD"))),
    T("2024-01-07", "Employer", "pay", (P("Assets:Loose:Sub", "40.00"), P("Income:Salary", "-40.00"))),
]
COMMODITIES = [
    {"code": "EUR", "is_currency": 1, "display_precision": 2},
    {"code": "USD", "is_currency": 1, "display_precision": 2},
    {"code": "VTI", "is_currency": 0, "display_precision": 0},
    {"code": "KWD", "is_currency": 1, "display_precision": 3},
    {"code": "NOK", "is_currency": 1, "display_precision": 0},  # a ledger that writes NOK as whole numbers (RF-2)
    {"code": "GBP", "is_currency": 1, "display_precision": 4},  # price lines at 4 decimals (RF-3)
    {"code": "FUND", "is_currency": 0, "display_precision": 3},
    {"code": "SEK", "is_currency": 0, "display_precision": 0},  # the ledger marks an ISO code a security (X7)
]

ASSERTIONS = [  # the checks the ledger has: Assets:Bank's EUR at the start of 2024-03-01 (Q1)
    {"date": "2024-03-01", "account": "Assets:Bank", "amount_number": "6900.00", "amount_currency": "EUR", "passed": 1},
    {"date": "2024-03-01", "account": "Assets:Bank", "amount_number": "0.00", "amount_currency": "CHF", "passed": 0},
    {
        "date": "2024-03-01",
        "account": "Assets:Broker:Cash",
        "amount_number": "1.00",
        "amount_currency": "USD",
        "passed": 1,
    },
    {
        "date": "2024-06-01",
        "account": "Assets:Stray:Sub",
        "amount_number": "1.00",
        "amount_currency": "EUR",
        "passed": 0,
    },
    {
        "date": "2024-02-01",
        "account": "Assets:Kept:Old",
        "amount_number": "0.00",
        "amount_currency": "EUR",
        "passed": 0,
    },
    {
        "date": "2024-01-31",
        "account": "Assets:Gone:Old",
        "amount_number": "0.00",
        "amount_currency": "EUR",
        "passed": 0,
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
        ("KWD", "1.5", "1.500"),  # ISO's 3 decimals
        ("JPY", "1000", "1000"),  # ISO's 0 decimals, no point added
        # owner, 2026-12-16: "ISO for currencies (Recommended)": money at its ISO minor unit, whatever the habit
        ("NOK", "291.5", "291.50"),  # red team RF-2: the ledger writes NOK whole; 291.5 would pass at 0.08 off
        (
            "GBP",
            "996.30",
            "996.30",
        ),  # red team RF-3: price lines at 4 decimals; 996.3000 would fail where 996.30 passes
        ("XYZ", "3", "3.00"),  # no row, no ISO unit: 2
        ("VTI", "3", "3"),  # a security: the ledger's display scale (units written as whole numbers stay whole)
        ("FUND", "1.5", "1.500"),  # a security written at 3 decimals
        ("SEK", "3.5", "3.5"),  # verifier X7: a security by its row, though ISO gives SEK 2: the ledger's scale (0)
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
        "Assets:Broker:VTI",  # holds VTI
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


@pytest.mark.parametrize("account", ["Assets:Broker", "Assets:Plan"])
def test_pad_is_refused_on_a_parent_account(rig: CheckRig, account: str) -> None:
    """Owner, 2026-12-16: "No Pad on a parent (Recommended)": Beancount books a parent's pad on the parent itself, so
    it never meets a sub-account's check (red team RF3-3, verifier F1). Pad is offered only on an account with no
    account under it; refused at `/pad_from`, nothing planned; the same check without a pad is planned."""
    amounts = [{"number": "0", "commodity": "USD"}]
    r = rig.post(check(account=account, amounts=amounts, pad_from="Equity:Adjustments"))
    status, code, _ = refusal(r)
    assert (status, code) == (422, "VALIDATION_FAILED")
    assert [(i["path"], i["message"]) for i in body(r)["error"]["issues"]] == [
        ("/pad_from", f"{account} has accounts under it. Check and pad the sub-account the difference belongs to.")
    ]  # owner, 2026-12-17: "Use proposed (Recommended)" (red team RF4-3)
    assert rig.previews.orders == []
    ok(rig, check(account=account, amounts=amounts))


@pytest.mark.parametrize(
    "account",
    [
        "Assets:Shut",  # its sub-account is closed on the check's day, so a check of it that day follows the pad
        "Assets:Later",  # its sub-account opens after the pad's day: the pad stays active and reaches its checks
        "Assets:Loose",  # its sub-account has postings but no `open` (verifier V5-1)
        "Assets:Stray",  # its sub-account has a check but no `open`
        "Assets:Kept",  # its sub-account is closed, but a check of it is dated after the pad
    ],
)
def test_pad_is_refused_on_a_parent_whose_sub_account_the_pad_can_reach(rig: CheckRig, account: str) -> None:
    """Owner, 2026-12-17: "Count only open ones (Recommended)": a sub-account counts while a check of it can follow
    the pad, by Beancount's `ops.pad` (it walks the whole subtree until the account's next pad)."""
    amounts = [{"number": "0", "commodity": "EUR"}]
    status, code, _ = refusal(rig.post(check(account=account, amounts=amounts, pad_from="Equity:Adjustments")))
    assert (status, code) == (422, "VALIDATION_FAILED")
    assert rig.previews.orders == []


@pytest.mark.parametrize(
    "account",
    [
        "Assets:Retired",  # its only sub-account was closed on the pad's day (red team RF4-2, PR2)
        "Assets:Gone",  # its closed sub-account's stray check is on the pad's day, before the pad in Beancount's order
    ],
)
def test_pad_is_offered_on_a_parent_whose_sub_accounts_were_closed_before_it(rig: CheckRig, account: str) -> None:
    """Red team RF4-2: a sub-account closed by the pad's day can have no check the pad reaches (a `balance` after its
    `close` is a Beancount error, and one on the pad's day sorts before the pad), so it does not block Pad."""
    ok(rig, check(account=account, amounts=[{"number": "0", "commodity": "EUR"}], pad_from="Equity:Adjustments"))
    assert rig.sent()["pad_from"] == "Equity:Adjustments"


@pytest.mark.parametrize("account", ["Assets:Bank", "Assets:Fresh", "Assets:Broker:Cash", "Assets:Jpy"])
def test_pad_is_offered_on_an_account_that_holds_only_money(rig: CheckRig, account: str) -> None:
    """BL-0645's must-not-pass: Pad refused on a new account in a currency the mirror has no row for yet
    (`Assets:Fresh`, CHF: an ISO 4217 code, so money); a broker's separate cash account keeps Pad."""
    amounts = [{"number": "0", "commodity": "EUR"}]
    ok(rig, check(account=account, amounts=amounts, pad_from="Equity:Adjustments"))
    assert rig.sent()["pad_from"] == "Equity:Adjustments"


@pytest.mark.error_code("PAD_NOT_OFFERED")
@pytest.mark.parametrize(
    ("account", "commodity", "why"),
    [
        # verifier V1: an open with no list, nothing held: the pad would create 25 VTI. Verifier W1 (round 2): the
        # account holds and allows nothing, so the reason is the check's own commodity
        ("Assets:Empty", "VTI", "checks_security"),
        ("Assets:Bank", "VTI", "checks_security"),  # an open that names only money
        ("Assets:Empty", "ZENFUND", "checks_security"),  # an unrowed fund code checked
        ("Assets:Gold", "XAU", "holds_security"),  # verifier V2: a new gold account (its open allows XAU, a metal)
        ("Assets:Empty", "XAU", "checks_security"),
    ],
)
def test_pad_is_refused_when_a_checked_commodity_is_a_security(
    rig: CheckRig, account: str, commodity: str, why: str
) -> None:
    """Owner, 2026-12-16: "Refuse Pad for a security (Recommended)": Beancount pads whatever the check names, a
    security's units too, with no cost, so a pad is refused when any checked commodity is a security (conventions §1),
    whatever the account holds. Nothing is sent to the engine; the same check without a pad is planned."""
    amounts = [{"number": "25", "commodity": commodity}]
    payload = check(account=account, amounts=amounts, pad_from="Equity:Adjustments")
    status, code, details = refusal(rig.post(payload))
    assert (status, code, details) == (422, "PAD_NOT_OFFERED", {"why": why})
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
    ok(rig, check(amounts=[{"number": "1" * 62 + ".5", "commodity": "EUR"}]))  # exactly 64 at EUR's scale (W5)
    assert rig.sent()["amounts"][0]["number"] == "1" * 62 + ".50"


# ---- a second check of one account, commodity and day (Q1) ---------------------------------------------------------


def advice_of(answer: dict[str, Any]) -> list[dict[str, Any]]:
    return [e for e in answer["data"]["new_errors"] if e["advice"]]


def test_a_second_check_of_the_same_account_commodity_and_day_is_advice_to_acknowledge(rig: CheckRig) -> None:
    """Owner, 2026-12-16: "Advice, 'Save anyway?' (Recommended)". The ledger has Assets:Bank's EUR check at the start
    of 2024-03-01; a new one for the end of 2024-02-29 is planned, with one piece of Finzytrack's advice listed with the
    new errors to acknowledge (`ack_required`), never a refusal (ADR-0067). It names the check by the end of the day it
    confirms (conventions §1; red team RF-4, verifier W2); its `date` is the written one, as Beancount's errors have."""
    answer = ok(rig, check(day_end="2024-02-29"))
    [advice] = advice_of(answer)
    assert (advice["type"], advice["account"], advice["date"]) == ("BalanceCheckExists", "Assets:Bank", "2024-03-01")
    assert advice["message"] == (
        "This account already has a balance check of EUR at the end of 2024-02-29. Saving adds a second one."
    )
    assert len(advice["key"]) == 64
    assert answer["data"]["ack_required"] is True
    assert rig.sent()["date"] == "2024-03-01"


@pytest.mark.parametrize(
    "payload",
    [
        check(),  # another day
        check(  # USD: a sub-account's check only
            day_end="2024-02-29", account="Assets:Broker", amounts=[{"number": "1", "commodity": "USD"}]
        ),
        check(day_end="2024-02-29", account="Assets:Fresh", amounts=[{"number": "1", "commodity": "EUR"}]),
    ],
)
def test_no_advice_without_a_check_of_that_account_commodity_and_day(rig: CheckRig, payload: dict[str, Any]) -> None:
    answer = ok(rig, payload)
    assert advice_of(answer) == []
    assert answer["data"]["ack_required"] is False


def test_each_commodity_already_checked_that_day_is_its_own_advice_with_its_own_key(rig: CheckRig) -> None:
    """Three commodities, two already checked that day (EUR, and CHF whose check fails): one advice each, in the order
    asked, with keys that differ by commodity (verifier W6); USD has none."""
    amounts = [
        {"number": "1", "commodity": "CHF"},
        {"number": "1", "commodity": "USD"},
        {"number": "2", "commodity": "EUR"},
    ]
    found = advice_of(ok(rig, check(day_end="2024-02-29", amounts=amounts)))
    assert [a["message"].split(" of ")[1].split(" ")[0] for a in found] == ["CHF", "EUR"]
    assert len({a["key"] for a in found}) == 2


# ---- what the pads fill (red team RF-1, RF2-1, RF2-2; verifier X1, X6, X8) --------------------------------------

PAD = "Equity:Adjustments"


def fill(
    commodity: str,
    amount: str,
    *,
    new_pad: bool = True,
    new_check: bool = False,
    account: str = "Assets:Bank",
    source: str = PAD,
    pad_date: str = "2024-01-31",
    check_account: str = "Assets:Bank",
    check_date: str = "2024-03-10",
) -> PreviewPad:
    """One of Beancount's padding entries of the plan's load (protocol v7)."""
    return PreviewPad(pad_date, account, source, amount, commodity, check_account, check_date, new_pad, new_check)


OWN = fill("EUR", "12.00", new_check=True, check_date="2024-02-01")  # the new pad fills the new check: asked


def padded(*fills: PreviewPad) -> Previewed:
    """The fake job's plan with Beancount's padding entries of its load."""
    return dataclasses.replace(kept(), pads=fills)


def test_a_pad_that_also_fills_a_later_check_is_advice_naming_the_fill(rig: CheckRig) -> None:
    """Owner, 2026-12-16: "Warn from Beancount's own pad entries (Recommended)". The new pad also fills the later USD
    check of 2024-03-10 (Beancount's padding entry says so, whatever the summed balances show, RF2-1): advice naming
    the account, the signed amount, the source and the check by the end of the day it confirms (RF2-2)."""
    rig.previews.answer = padded(OWN, fill("USD", "20.00"))
    answer = ok(rig, check(pad_from=PAD))
    [advice] = advice_of(answer)
    assert (advice["type"], advice["account"], advice["date"]) == ("PadFillsMore", "Assets:Bank", "2024-01-31")
    assert advice["message"] == (
        "The pad also adds +20.00 USD to Assets:Bank from Equity:Adjustments, to meet the USD balance check of"
        " Assets:Bank at the end of 2024-03-09."
    )
    assert answer["data"]["ack_required"] is True


def test_an_earlier_pad_on_a_parent_says_it_books_on_the_parent_and_does_not_meet_the_check(rig: CheckRig) -> None:
    """Verifier F1, red team RF3-3: an earlier pad on a parent (written by hand) fills around a sub-account's new
    check. Beancount books the fill on the parent, and the check measures the sub-account only: the advice says so,
    never "to meet"."""
    parent = {"account": "Assets:Broker", "check_account": "Assets:Broker:Cash", "check_date": "2024-02-01"}
    rig.previews.answer = padded(fill("USD", "5.00", **{**EARLIER, **parent}))  # type: ignore[arg-type]
    [advice] = advice_of(ok(rig, check(account="Assets:Broker:Cash", amounts=[{"number": "45", "commodity": "USD"}])))
    assert advice["type"] == "EarlierPadFills"
    assert advice["message"] == (
        "An earlier pad of the parent account Assets:Broker, dated 2024-01-10 from Equity:Old, adds +5.00 USD to"
        " Assets:Broker itself for this USD balance check at the end of 2024-01-31. It does not change"
        " Assets:Broker:Cash; Assets:Broker then holds +5.00 USD that no account under it holds."
    )  # red team RF4-1: whether the check is met is Beancount's to tell (its BalanceError, or none)
    assert "meet" not in advice["message"]


def test_a_pad_that_fills_only_its_own_check_has_no_advice(rig: CheckRig) -> None:
    rig.previews.answer = padded(OWN)
    answer = ok(rig, check(pad_from=PAD))
    assert advice_of(answer) == []
    assert answer["data"]["ack_required"] is False


@pytest.mark.error_code("PAD_NOT_OFFERED")
@pytest.mark.parametrize("security", ["VTI", "XAU"])
def test_a_pad_that_would_fill_a_security_is_refused(rig: CheckRig, security: str) -> None:
    """Red team RF-1's case C: the new pad would also create 25 VTI with no cost: refused, `pads_security`."""
    rig.previews.answer = padded(OWN, fill(security, "25"))
    status, code, details = refusal(rig.post(check(pad_from=PAD)))
    assert (status, code, details) == (422, "PAD_NOT_OFFERED", {"why": "pads_security"})


EARLIER = {"new_pad": False, "new_check": True, "source": "Equity:Old", "pad_date": "2024-01-10"}


def test_an_earlier_pad_filling_a_check_without_a_pad_is_advice_naming_that_pad(rig: CheckRig) -> None:
    """Verifier X1 (owner, 2026-12-16: "Refuse, same as a new pad (Recommended)"): the check is proposed without a
    pad, and the account's older pad, still active, fills it: "Save anyway?" advice naming the fill and the pad."""
    rig.previews.answer = padded(fill("USD", "30.00", check_date="2024-02-01", **EARLIER))  # type: ignore[arg-type]
    answer = ok(rig, check(amounts=[{"number": "80", "commodity": "USD"}]))
    [advice] = advice_of(answer)
    assert (advice["type"], advice["account"], advice["date"]) == ("EarlierPadFills", "Assets:Bank", "2024-01-10")
    assert advice["message"] == (
        "An earlier pad of Assets:Bank, dated 2024-01-10 from Equity:Old, adds +30.00 USD to meet this USD balance"
        " check at the end of 2024-01-31."
    )
    assert answer["data"]["ack_required"] is True


@pytest.mark.error_code("EARLIER_PAD_FILLS_SECURITY")
def test_an_earlier_pad_that_would_fill_a_security_is_refused_naming_that_pad(rig: CheckRig) -> None:
    """Verifier X1's security form: a check of 25 VTI without a pad that the older pad fills from equity at no cost.
    Refused, naming the pad to fix first."""
    rig.previews.answer = padded(fill("VTI", "25", check_date="2024-02-01", **EARLIER))  # type: ignore[arg-type]
    status, code, details = refusal(rig.post(check(amounts=[{"number": "25", "commodity": "VTI"}])))
    assert (status, code) == (422, "EARLIER_PAD_FILLS_SECURITY")
    assert details == {"pad_date": "2024-01-10", "account": "Assets:Bank", "source": "Equity:Old", "commodity": "VTI"}


def test_each_fill_has_its_own_key(rig: CheckRig) -> None:
    """Verifier X8, red team RF2-7: the key covers the commodity, the amount and the source, so two fills never share
    one and a changed fill is never taken as one acknowledged before."""
    rig.previews.answer = padded(OWN, fill("USD", "20.00"), fill("GBP", "20.00"), fill("CHF", "21.00"))
    keys = [a["key"] for a in advice_of(ok(rig, check(pad_from=PAD)))]
    assert len(set(keys)) == 3
    rig.previews.answer = padded(OWN, fill("USD", "20.00", source="Equity:Other"))
    other = [a["key"] for a in advice_of(ok(rig, check(pad_from="Equity:Adjustments")))]
    assert other[0] not in keys
    rig.previews.answer = padded(OWN, fill("USD", "21.00"))  # the same fill, another amount
    more = [a["key"] for a in advice_of(ok(rig, check(pad_from="Equity:Adjustments")))]
    assert more[0] not in keys


def test_marks_that_cannot_be_read_refuse_and_never_plan_a_fill(rig: CheckRig, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verifier X6 (INV-22): the padded commodities' marks cannot be read: refused, never taken as money."""
    from app.mirror.files import MirrorUnavailable
    from app.mirror.reader import Reader

    def unreadable(_self: Reader, _codes: Sequence[str]) -> MirrorUnavailable:
        return MirrorUnavailable("out_of_memory", "test")

    monkeypatch.setattr(Reader, "currency_marks", unreadable)
    rig.previews.answer = padded(OWN, fill("VTI", "25"))
    _, code, _ = refusal(rig.post(check(pad_from=PAD)))
    assert code == "MIRROR_UNAVAILABLE"
    assert isinstance(rig.previews.answer, Previewed)
    assert rig.previews.answer.pads  # the fake did answer the fills; the refusal is the operation's


@pytest.mark.parametrize("pad_from", ["Assets:Bank"])
def test_a_pad_from_the_checked_account_itself_is_refused_at_its_field(rig: CheckRig, pad_from: str) -> None:
    """Red team RF2-3: its padding would cancel on the one account; refused at `/pad_from`, nothing planned."""
    r = rig.post(check(pad_from=pad_from))
    status, code, _ = refusal(r)
    assert (status, code) == (422, "VALIDATION_FAILED")
    assert [i["path"] for i in body(r)["error"]["issues"]] == ["/pad_from"]
    assert rig.previews.orders == []


# ---- the words (verifier W1, W3) -------------------------------------------------------------------------------


def test_the_pad_refusal_is_true_for_every_reason(rig: CheckRig) -> None:
    """W1: the account need not hold anything (a check of 25 VTI on an empty account); gold is no share or fund."""
    r = rig.post(check(account="Assets:Empty", amounts=[{"number": "25", "commodity": "VTI"}], pad_from=PAD))
    message = body(r)["error"]["message"]
    assert message == (
        "Pad is not offered for this check: a pad could add units of shares, funds or metals with no cost."
        " Nothing was changed."
    )


def test_the_acknowledgement_words_name_advice_beside_new_errors() -> None:
    """W3: a plan whose only item is Finzytrack's advice adds no error to the ledger; ACK_REQUIRED's words must not say
    it does, and ACK_UNEXPECTED's must count advice too."""
    from app.platform.errors import ErrorCode
    from app.platform.errors.registry import spec_for

    required = spec_for(ErrorCode.ACK_REQUIRED)
    unexpected = spec_for(ErrorCode.ACK_UNEXPECTED)
    assert required is not None
    assert unexpected is not None
    assert required.message == "This change has new errors or advice to accept, so Finzytrack did not save it yet."
    assert required.next_step == (
        "Check the new errors and advice listed. To save the change anyway, accept them and save it again."
    )
    assert unexpected.message == (
        "This change has no new errors or advice to accept, but the request accepted some, so Finzytrack did not save"
        " it."
    )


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
    from tests.transactions.add_operation_support import kept as added

    listed = added().entries
    assert listed is not None
    entry = dataclasses.replace(listed[0], change="changed")
    rig.previews.answer = dataclasses.replace(kept(), entries=(entry,))
    status, code, _ = refusal(rig.post(check()))
    assert (status, code) == (500, "INTERNAL")


# ---- an AI records a check only when the ledger already agrees (S2003; ADR-0076 decision 5) ------------------------

CHECK_DATE = "2024-02-01"  # `check()`'s written date: the end of 2024-01-31


def beancount_error(
    kind: str = "BalanceError",
    account: str | None = "Assets:Bank",
    date: str | None = CHECK_DATE,
    *,
    advice: bool = False,
) -> PreviewError:
    """One new error of the plan's load, as the engine answers it (or Finzytrack's advice)."""
    return PreviewError("e" * 64, kind, "Balance failed", ROOT, 2, account, date, None, advice=advice)


def with_errors(*errors: PreviewError) -> Previewed:
    return dataclasses.replace(kept(), new_errors=errors)


def as_caller(rig: CheckRig, kind: CallerKind, payload: dict[str, Any]) -> Any:
    """The operation called by `kind` through the dispatcher (the HTTP route is the window's)."""
    dispatcher = Dispatcher(REGISTRY, rig.container, to_thread.run_sync, strict=True)
    return asyncio.run(dispatcher.call("reconcile.propose_check", K, payload, Caller(kind, client="tests"))).envelope


@pytest.mark.parametrize("kind", ["agent", "assistant"])
def test_s2003_an_ai_callers_failing_check_is_refused(kind: CallerKind) -> None:
    """ADR-0076 decision 5: "`check: anyway` (a failing check …) is window only"; A-accounts AI path item 6. Must not
    pass: Beancount's `BalanceError` on the check the plan adds, for an AI app (`agent`) or the built-in assistant."""
    refused = checks.when_agrees(Caller(kind), "Assets:Bank", CHECK_DATE, (beancount_error(),))
    assert refused is not None
    assert refused.code == ErrorCode.CHECK_DOES_NOT_AGREE


def test_s2003_the_windows_failing_check_is_never_refused() -> None:
    """ADR-0067: the window's person may save a failing check anyway (a reminder)."""
    assert checks.when_agrees(Caller("window"), "Assets:Bank", CHECK_DATE, (beancount_error(),)) is None


@pytest.mark.parametrize(
    "found",
    [
        beancount_error(account=None),  # fail closed: Beancount's error names no account
        beancount_error(date=None),  # nor a date
        beancount_error(account=None, date=None),
        beancount_error(account=None, date="2024-03-01"),  # verifier V1: no account, another day
        beancount_error(account="Assets:Broker:Cash", date=None),  # verifier V1: another account, no date
    ],
)
def test_s2003_a_balance_error_that_does_not_say_which_check_it_is_counts_as_the_new_checks(
    found: PreviewError,
) -> None:
    """INV-22, fail closed: a `BalanceError` that cannot be placed is read as the new check's, never as another's."""
    assert checks.own_check_fails((found,), "Assets:Bank", CHECK_DATE)
    assert checks.when_agrees(Caller("agent"), "Assets:Bank", CHECK_DATE, (found,)) is not None


@pytest.mark.parametrize(
    "other",
    [
        beancount_error(account="Assets:Broker:Cash"),  # another account's check the plan breaks: a flag (decision 3)
        beancount_error(date="2024-03-01"),  # the account's later check: the reconciled-balance guard's flag
        beancount_error("ValidationError", date="2024-01-31"),  # an unused pad (Beancount's own type for it)
        beancount_error("ValidationError"),  # a check before the account opens: advice, not a failing check
        beancount_error("BalanceCheckExists", advice=True),  # Finzytrack's own advice
    ],
)
def test_s2003_an_ai_callers_plan_with_only_other_errors_is_not_refused(other: PreviewError) -> None:
    """What stays silent: only a failing check the plan itself adds is refused; every other new error stays advice the
    AI relays (ADR-0076 decision 3)."""
    assert not checks.own_check_fails((other,), "Assets:Bank", CHECK_DATE)
    assert checks.when_agrees(Caller("agent"), "Assets:Bank", CHECK_DATE, (other,)) is None


def test_s2003_any_failing_commodity_of_the_check_refuses() -> None:
    """A check of two commodities is two `balance` entries; one failing is enough."""
    errors = (beancount_error("ValidationError"), beancount_error())
    assert checks.when_agrees(Caller("assistant"), "Assets:Bank", CHECK_DATE, errors) is not None


@pytest.mark.error_code("CHECK_DOES_NOT_AGREE")
def test_s2003_the_assistants_propose_of_a_failing_check_keeps_no_plan(rig: CheckRig) -> None:
    """Through the operation: the assistant's propose is refused `CHECK_DOES_NOT_AGREE` by the preview's guard, so no
    plan is kept (`submit_preview`: a guard's refusal keeps none) and no AI can apply one."""
    rig.previews.answer = with_errors(beancount_error())
    with pytest.raises(DomainError) as refused:
        as_caller(rig, "assistant", check())
    assert refused.value.code == ErrorCode.CHECK_DOES_NOT_AGREE
    assert rig.previews.ai == [True]


def test_s2003_the_windows_propose_of_a_failing_check_lists_it_to_acknowledge(rig: CheckRig) -> None:
    """The window keeps "Save anyway?" (ADR-0067): the same plan is kept with Beancount's error to acknowledge.
    @regression-guard: it holds on the base too (the rule must not reach the window)."""
    rig.previews.answer = with_errors(beancount_error())
    answer = ok(rig, check())
    assert [e["type"] for e in answer["data"]["new_errors"]] == ["BalanceError"]
    assert answer["data"]["ack_required"] is True
    assert as_caller(rig, "window", check()).data.ack_required is True


def test_s2003_the_assistants_agreeing_check_is_planned(rig: CheckRig) -> None:
    assert list(as_caller(rig, "assistant", check()).data.new_errors) == []


def test_s2003_the_only_propose_that_adds_a_balance_check_is_propose_check() -> None:
    """The population (S2003: every write operation on the lane checked for the rule): the registry's proposes, each by
    the engine mutator it plans. Only `balance.add` writes a `balance` or `pad`: `txn.add` writes one transaction,
    `data.undo` takes a change's lines back out (no producer removed a check before S2006),
    and `next`'s S1013 proposes (`transactions.propose_changes`, `_edit`, `_delete`) plan `txn.batch`, which edits,
    deletes and adds transactions only (its adds by the transaction builder, its edits whole transactions,
    `txn_batch.whole_entry_only`). A new propose that adds a check must apply `when_agrees` and be named here.
    S2006: `reconcile.propose_check_edit` (`balance.edit`) changes a check and applies `when_agrees` to it
    (`test_propose_check_edit.py`); `reconcile.propose_check_delete` (`balance.delete`) only removes one. An undo of
    that delete puts the check back as the ledger had it (a stated limit, A-accounts B.2 "As built (S2006)").
    @regression-guard: a population pin."""
    proposes = sorted(op.name for op in REGISTRY.ops if op.kind == "propose")
    assert proposes == [
        "changes.propose_undo",
        "reconcile.propose_check",
        "reconcile.propose_check_delete",  # S2006: removes a check, adds none
        "reconcile.propose_check_edit",  # S2006: `when_agrees` on the edited check
        "transactions.add",
        "transactions.propose_changes",  # S1013: txn.batch, transactions only
        "transactions.propose_delete",
        "transactions.propose_edit",
    ]
    # verifier V2: each one's mutator (the constant each passes the preview; that each sends it is held by its own
    # operation test: `test_add_operation.py`, `test_propose_undo.py`, `test_the_check_is_dated_the_day_after…`)
    planned = {"transactions.add": add.MUTATOR, "changes.propose_undo": undo.MUTATOR, checks.NAME: checks.MUTATOR}
    planned |= {name: propose.MUTATOR for name in proposes if name.startswith("transactions.propose_")}
    assert planned == {
        "transactions.add": "txn.add",
        "changes.propose_undo": "data.undo",
        "reconcile.propose_check": "balance.add",
        "transactions.propose_changes": "txn.batch",
        "transactions.propose_delete": "txn.batch",
        "transactions.propose_edit": "txn.batch",
    }
    assert [name for name, mutator in planned.items() if mutator == "balance.add"] == ["reconcile.propose_check"]
