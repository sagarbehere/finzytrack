"""`reconcile.check_draft` (S2009; A-accounts UI2b's read for Add balance check: §2 "Add balance check…", MR3-4, MR3-6,
MR2-13, UX-D7, UX-D8, JR2-J1; Finance meaning 8; BL-2002, BL-0646).

What the read answers on a synthetic mirror (`tests/transactions/support.py`): the fields offered on the day, the
ledger's figure at its end, a typed number as the save writes it and its difference (no verdict), the newest check
before it, the pending lines, and whether Pad is offered, the last one checked equal to `reconcile.propose_check`'s
refusal on the same account and check (one predicate, two callers). It plans nothing. Beancount's own verdicts on
written checks are `test_check_draft_real_engine.py`; no verdict is computed (owner, 2027-01-02). Each refusal sits
beside the call that must pass (EP-29).
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path
from typing import Any

import pytest

from app.accounts.checks import MAX_AMOUNTS
from app.workspaces.containers import WorkspaceContainer
from app.workspaces.open_record import OpenedLedger
from tests.accounts.check_support import kept
from tests.api.support import body, client, create_app
from tests.transactions.add_operation_support import FakePreviews
from tests.transactions.support import GEN1, K, P, Rig, T, refusal

pytestmark = [
    pytest.mark.op("reconcile.check_draft"),
    pytest.mark.cap("CAP-ACCT-ASSERTIONS"),
    pytest.mark.inv("INV-02"),
    pytest.mark.inv("INV-13"),
    pytest.mark.inv("INV-15"),
]

ROOT = "/books/main.beancount"


def account(name: str, kind: str, currencies: str = "[]", closed: str | None = None) -> dict[str, Any]:
    return {
        "name": name,
        "account_kind": kind,
        "open_date": "2026-01-01",
        "close_date": closed,
        "currencies_json": currencies,
        "open_key_digest": f"open-{name}",
    }


ACCOUNTS = [
    account("Assets:Bank", "Assets", '["EUR"]'),
    account("Assets:Broker", "Assets"),
    account("Assets:Broker:Cash", "Assets", '["USD"]'),  # a broker's separate cash account keeps Pad
    account("Assets:Broker:VTI", "Assets"),  # holds VTI
    account("Assets:Fresh", "Assets", '["CHF"]'),  # a new CHF account, nothing posted
    account("Assets:Empty", "Assets"),  # any commodity, nothing posted
    account("Assets:Sold", "Assets"),  # VTI bought and sold: holds 0
    account("Assets:Cash", "Assets"),  # any commodity: EUR, then USD from 2026-12-05
    account("Assets:Dual", "Assets", '["EUR", "USD"]'),  # two allowed: the refusal names both
    account("Equity:Adjustments", "Equity"),
    account("Expenses:Gym", "Expenses"),
    account("Income:Salary", "Income"),
]
PARENTS = [("Assets", "Assets"), ("Equity", "Equity"), ("Expenses", "Expenses"), ("Income", "Income")]
LEDGER = [
    T("2026-11-01", "Employer", "pay", (P("Assets:Bank", "6900.00"), P("Income:Salary", "-6900.00"))),
    T("2026-11-02", "Broker", "buy", (P("Assets:Broker:VTI", "3", "VTI"), P("Assets:Broker:Cash", "-300.00", "USD"))),
    T("2026-11-03", "Broker", "buy", (P("Assets:Sold", "5", "VTI"), P("Equity:Adjustments", "-5", "VTI"))),
    T("2026-11-04", "Broker", "sell", (P("Assets:Sold", "-5", "VTI"), P("Equity:Adjustments", "5", "VTI"))),
    T("2026-11-05", "Bank", "opening", (P("Assets:Fresh", "291.58", "CHF"), P("Equity:Adjustments", "-291.58", "CHF"))),
    T("2026-11-06", "Me", "cash", (P("Assets:Cash", "50.00"), P("Income:Salary", "-50.00"))),
    T("2026-11-20", "Corner Shop", "snacks", (P("Assets:Bank", "-10.00"), P("Expenses:Gym", "10.00")), flag="!"),
    T("2026-11-29", "City Gym", "fees", (P("Assets:Bank", "-45.00"), P("Expenses:Gym", "45.00")), flag="!"),
    T("2026-12-01", "Employer", "bonus", (P("Assets:Bank", "100.00"), P("Income:Salary", "-100.00"))),
    T("2026-12-05", "Friend", "dollars", (P("Assets:Bank", "20.00", "USD"), P("Income:Salary", "-20.00", "USD"))),
    T("2026-12-05", "Friend", "dollars", (P("Assets:Cash", "20.00", "USD"), P("Income:Salary", "-20.00", "USD"))),
]
COMMODITIES = [
    {"code": "EUR", "is_currency": 1, "display_precision": 2},
    {"code": "USD", "is_currency": 1, "display_precision": 2},
    {"code": "VTI", "is_currency": 0, "display_precision": 0},
    {"code": "CHF", "is_currency": 1, "display_precision": 0},  # a ledger that writes CHF whole (RF2-5)
]
ASSERTIONS = [
    {"id": 1, "date": "2026-11-01", "account": "Assets:Bank", "amount_number": "0.00", "amount_currency": "EUR",
     "passed": 1},
    {"id": 2, "date": "2026-11-15", "account": "Assets:Bank", "amount_number": "6800.00", "amount_currency": "EUR",
     "passed": 0, "diff_number": "100.00", "diff_currency": "EUR"},
    {"id": 3, "date": "2026-12-01", "account": "Assets:Bank", "amount_number": "6845.00", "amount_currency": "EUR",
     "passed": 1, "pad_date": "2026-11-30", "pad_source_account": "Equity:Adjustments"},
]  # fmt: skip


class DraftRig(Rig):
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

    def post(self, op: str, payload: Any) -> Any:
        app = create_app(lambda: self.container)
        return client(app, raise_app_exceptions=False).request("POST", f"/api/w/{K}/ops/{op}", json=payload)

    def draft(self, **over: Any) -> dict[str, Any]:
        r = self.post("reconcile.check_draft", {"account": "Assets:Bank", "day_end": "2026-11-30", **over})
        assert r.status_code == 200, r.text
        return body(r)["data"]


@pytest.fixture
def rig(tmp_path: Path) -> DraftRig:
    return DraftRig(tmp_path)


def field(answer: dict[str, Any], commodity: str) -> dict[str, Any]:
    [found] = [f for f in answer["fields"] if f["commodity"] == commodity]
    return found


# ---- the fields and the ledger's figure ----------------------------------------------------------------------------


def test_the_ledger_figure_is_the_balance_at_the_end_of_the_day_pending_counted(rig: DraftRig) -> None:
    """UX-D7, MR3-6: 6,900.00 less the two pending lines; the bonus of 2026-12-01 is the next day's."""
    answer = rig.draft()
    assert answer["account"] == "Assets:Bank"
    assert answer["day_end"] == "2026-11-30"
    assert answer["check_date"] == "2026-12-01"
    eur = field(answer, "EUR")
    assert (eur["ledger"], eur["units"], eur["scale"], eur["typed"]) == ("6845.00", False, 2, None)


def test_a_figure_of_the_day_itself_counts_its_lines_and_never_the_next_days(rig: DraftRig) -> None:
    """Must-not-pass: the ledger a day late or a day early."""
    assert field(rig.draft(day_end="2026-11-28"), "EUR")["ledger"] == "6890.00"
    assert field(rig.draft(day_end="2026-11-29"), "EUR")["ledger"] == "6845.00"
    assert field(rig.draft(day_end="2026-12-01"), "EUR")["ledger"] == "6945.00"


def test_a_commodity_is_offered_once_held_by_the_day_never_before(rig: DraftRig) -> None:
    """MR3-4, on an account whose `open` allows any commodity: USD arrives on 2026-12-05: no field for it at the end
    of 2026-11-30; one after."""
    assert [f["commodity"] for f in rig.draft(account="Assets:Cash")["fields"]] == ["EUR"]
    later = rig.draft(account="Assets:Cash", day_end="2026-12-31")
    assert [f["commodity"] for f in later["fields"]] == ["EUR", "USD"]
    assert field(later, "USD")["ledger"] == "20.00"


def test_an_open_that_names_commodities_is_offered_only_those(rig: DraftRig) -> None:
    """Fix round 1, RTF-2 (the open line is the stated fact): Assets:Bank's `open` allows only EUR, so the USD it
    holds is not offered: Beancount refuses a balance of it there ("Invalid currency"). Must-not-pass: USD offered."""
    assert [f["commodity"] for f in rig.draft(day_end="2026-12-31")["fields"]] == ["EUR"]


@pytest.mark.error_code("VALIDATION_FAILED")
def test_a_typed_commodity_the_open_does_not_allow_is_refused_at_its_field(rig: DraftRig) -> None:
    """Fix round 1, RTF-2: refused in plain words at the amount's commodity, beside the one that passes."""
    r = rig.post(
        "reconcile.check_draft",
        {
            "account": "Assets:Bank",
            "day_end": "2026-12-31",
            "amounts": [{"number": "1", "commodity": "EUR"}, {"number": "20", "commodity": "USD"}],
        },
    )
    assert refusal(r)[:2] == (422, "VALIDATION_FAILED")
    assert [(i["path"], i["message"]) for i in body(r)["error"]["issues"]] == [
        ("/amounts/1/commodity", "This account's open line allows only EUR.")
    ]
    assert rig.draft(day_end="2026-12-31", amounts=[{"number": "1", "commodity": "EUR"}])["fields"]


@pytest.mark.error_code("VALIDATION_FAILED")
def test_the_refusal_names_every_commodity_the_open_allows(rig: DraftRig) -> None:
    """Verifier round 2, V2-3: an `open` of EUR and USD, a typed GBP: the words name both, in the `open`'s order."""
    r = rig.post(
        "reconcile.check_draft",
        {"account": "Assets:Dual", "day_end": "2026-11-30", "amounts": [{"number": "1", "commodity": "GBP"}]},
    )
    assert [(i["path"], i["message"]) for i in body(r)["error"]["issues"]] == [
        ("/amounts/0/commodity", "This account's open line allows only EUR, USD.")
    ]


@pytest.mark.error_code("VALIDATION_FAILED")
def test_a_day_before_the_account_opens_is_refused(rig: DraftRig) -> None:
    """Fix round 1, RTF-3: a check dated before the `open` is Beancount's "inactive account"; the end of 2025-12-31 is
    dated 2026-01-01, the open's own day, and passes."""
    r = rig.post("reconcile.check_draft", {"account": "Assets:Bank", "day_end": "2025-12-30"})
    assert refusal(r)[:2] == (422, "VALIDATION_FAILED")
    assert [(i["path"], i["message"]) for i in body(r)["error"]["issues"]] == [
        ("/day_end", "This account opens on 2026-01-01.")
    ]
    assert rig.draft(day_end="2025-12-31")["fields"]


def test_a_parent_is_checked_over_its_sub_accounts(rig: DraftRig) -> None:
    """Beancount's check of a parent sums the accounts under it: USD cash and VTI units, each a field."""
    answer = rig.draft(account="Assets:Broker")
    assert [(f["commodity"], f["ledger"], f["units"], f["scale"]) for f in answer["fields"]] == [
        ("USD", "-300.00", False, 2),
        ("VTI", "3", True, 0),
    ]


def test_a_holding_at_zero_is_offered(rig: DraftRig) -> None:
    """Three VTI bought and sold still read 0 (as `accounts.balances`): a zero check is a real check."""
    assert [(f["commodity"], f["ledger"]) for f in rig.draft(account="Assets:Sold")["fields"]] == [("VTI", "0")]


def test_a_new_account_is_offered_its_own_opens_currencies_at_zero(rig: DraftRig) -> None:
    """I1: an opening check of a new account (the `pad` opening of `propose_open`'s row)."""
    answer = rig.draft(account="Assets:Fresh", day_end="2026-11-04")
    assert [(f["commodity"], f["ledger"], f["scale"]) for f in answer["fields"]] == [("CHF", "0", 2)]


def test_an_account_with_no_commodity_offers_none_and_takes_a_typed_one(rig: DraftRig) -> None:
    """I1: no currency guessed (no operating-currency default); a typed commodity gets its field."""
    assert rig.draft(account="Assets:Empty")["fields"] == []
    typed = rig.draft(account="Assets:Empty", amounts=[{"number": "10", "commodity": "EUR"}])
    assert [(f["commodity"], f["ledger"], f["typed"]) for f in typed["fields"]] == [
        ("EUR", "0", {"written": "10.00", "difference": "10.00"})
    ]


# ---- the typed number (UX-D8, T7, BL-2002) -------------------------------------------------------------------------


def test_a_typed_number_the_ledger_holds_differs_by_nothing(rig: DraftRig) -> None:
    eur = field(rig.draft(amounts=[{"number": "6845", "commodity": "EUR"}]), "EUR")
    assert eur["typed"] == {"written": "6845.00", "difference": "0.00"}


def test_a_typed_number_that_differs_says_the_difference_signed_as_the_numbers(rig: DraftRig) -> None:
    eur = field(rig.draft(amounts=[{"number": "6905.00", "commodity": "EUR"}]), "EUR")
    assert eur["typed"] == {"written": "6905.00", "difference": "60.00"}


def test_the_typed_number_is_written_at_the_saves_scale(rig: DraftRig) -> None:
    """BL-2002's must-not-pass (S2000 RF2-5): on a ledger that writes CHF whole, `291.5` is written `291.50` (ISO's
    scale, never the ledger's habit or as typed), so the figure judged is the one the save writes."""
    chf = field(rig.draft(account="Assets:Fresh", amounts=[{"number": "291.5", "commodity": "CHF"}]), "CHF")
    assert chf["typed"] == {"written": "291.50", "difference": "-0.08"}
    chf = field(rig.draft(account="Assets:Fresh", amounts=[{"number": "291.58", "commodity": "CHF"}]), "CHF")
    assert chf["typed"] == {"written": "291.58", "difference": "0.00"}


def test_units_are_written_at_the_securitys_scale(rig: DraftRig) -> None:
    vti = field(rig.draft(account="Assets:Broker:VTI", amounts=[{"number": "3", "commodity": "VTI"}]), "VTI")
    assert vti["typed"] == {"written": "3", "difference": "0"}


# ---- the check before it and the pending lines (MR2-13, MR3-5, MR3-6) -----------------------------------------------


def test_the_previous_check_is_the_newest_before_the_days_end(rig: DraftRig) -> None:
    """The check of the end of 2026-11-14 fails: the ledger had 100.00 more (`off_by`, ledger less check, as
    `accounts.get` serves it: fix round 1, F4)."""
    assert field(rig.draft(), "EUR")["previous"] == {
        "day_end": "2026-11-14",
        "amount": "6800.00",
        "passes": False,
        "off_by": "100.00",
        "padded_from": None,
    }


def test_a_check_of_the_same_day_is_not_the_previous_one(rig: DraftRig) -> None:
    """The check dated 2026-12-01 states the end of 2026-11-30: not before it. A day later it is the previous one."""
    later = field(rig.draft(day_end="2026-12-01"), "EUR")["previous"]
    assert later == {
        "day_end": "2026-11-30",
        "amount": "6845.00",
        "passes": True,
        "off_by": None,
        "padded_from": "Equity:Adjustments",
    }


def test_no_previous_check_is_none(rig: DraftRig) -> None:
    assert field(rig.draft(day_end="2026-10-31"), "EUR")["previous"] is None
    assert field(rig.draft(account="Assets:Fresh"), "CHF")["previous"] is None


def test_the_pending_lines_on_or_before_the_day(rig: DraftRig) -> None:
    eur = field(rig.draft(), "EUR")
    assert eur["pending"] == [
        {"date": "2026-11-29", "payee": "City Gym", "narration": "fees", "amount": "-45.00"},
        {"date": "2026-11-20", "payee": "Corner Shop", "narration": "snacks", "amount": "-10.00"},
    ]
    assert eur["pending_count"] == 2
    on_the_day = field(rig.draft(day_end="2026-11-29"), "EUR")  # a line of the day itself counts (mutant)
    assert [p["date"] for p in on_the_day["pending"]] == ["2026-11-29", "2026-11-20"]
    early = field(rig.draft(day_end="2026-11-28"), "EUR")
    assert [p["date"] for p in early["pending"]] == ["2026-11-20"]
    assert early["pending_count"] == 1


# ---- Pad (JR2-J1, BL-0646; the same predicate as `propose_check`) ---------------------------------------------------


@pytest.mark.parametrize(
    ("name", "offered", "why"),
    [
        ("Assets:Bank", True, None),
        ("Assets:Broker:Cash", True, None),  # a broker's separate cash account keeps Pad
        ("Assets:Fresh", True, None),
        ("Assets:Broker:VTI", False, "holds_security"),
        ("Assets:Sold", False, "holds_security"),  # held VTI once: the postings say it holds a security
        ("Assets:Broker", False, "has_accounts_under_it"),  # a parent: its line comes first
    ],
)
def test_pad_is_offered_exactly_where_propose_check_would_plan_it(
    rig: DraftRig, name: str, offered: bool, why: str | None
) -> None:
    answer = rig.draft(account=name, day_end="2026-12-31")
    assert answer["pad"] == {"offered": offered, "why": why}
    amounts = [{"number": f["ledger"], "commodity": f["commodity"]} for f in answer["fields"]]
    r = rig.post(
        "reconcile.propose_check",
        {"account": name, "day_end": "2026-12-31", "amounts": amounts, "pad_from": "Equity:Adjustments"},
    )
    if offered:
        assert r.status_code == 200, r.text
    elif why == "has_accounts_under_it":
        assert refusal(r)[:2] == (422, "VALIDATION_FAILED")
        assert [i["path"] for i in body(r)["error"]["issues"]] == ["/pad_from"]
    else:
        assert refusal(r) == (422, "PAD_NOT_OFFERED", {"why": why})


def test_pad_is_not_offered_for_a_typed_security_on_a_money_account(rig: DraftRig) -> None:
    """Owner, 2026-12-16: "Refuse Pad for a security (Recommended)": an empty account checked for VTI."""
    answer = rig.draft(account="Assets:Empty", amounts=[{"number": "25", "commodity": "VTI"}])
    assert answer["pad"] == {"offered": False, "why": "checks_security"}
    assert rig.draft(account="Assets:Empty", amounts=[{"number": "25", "commodity": "EUR"}])["pad"]["offered"]


# ---- what it refuses, and what it never does ------------------------------------------------------------------------


def test_the_read_plans_nothing(rig: DraftRig) -> None:
    rig.draft(amounts=[{"number": "1", "commodity": "EUR"}])
    assert rig.previews.orders == []


@pytest.mark.error_code("ACCOUNT_UNKNOWN")
@pytest.mark.parametrize("name", ["Assets:Bnak", "Assets", "assets:bank"])
def test_an_account_the_ledger_does_not_declare_is_refused(rig: DraftRig, name: str) -> None:
    r = rig.post("reconcile.check_draft", {"account": name, "day_end": "2026-11-30"})
    assert refusal(r) == (422, "ACCOUNT_UNKNOWN", {"accounts": [name]})


@pytest.mark.error_code("VALIDATION_FAILED")
@pytest.mark.parametrize(
    ("over", "path"),
    [
        ({"day_end": "9999-12-31"}, "/day_end"),  # no next day to date the check
        ({"day_end": "2026-02-30"}, "/day_end"),
        ({"amounts": [{"number": "1", "commodity": "EUR"}, {"number": "2", "commodity": "EUR"}]}, "/amounts"),
        ({"amounts": [{"number": "1e3", "commodity": "EUR"}]}, "/amounts/0/number"),
        ({"amounts": [{"number": "9" * 63 + ".5", "commodity": "EUR"}]}, "/amounts/0/number"),  # past 64 at scale
        ({"amounts": [{"number": "1", "commodity": f"C{i}"} for i in range(MAX_AMOUNTS + 1)]}, "/amounts"),
    ],
)
def test_a_shape_propose_check_refuses_is_refused_here(rig: DraftRig, over: dict[str, Any], path: str) -> None:
    r = rig.post("reconcile.check_draft", {"account": "Assets:Bank", "day_end": "2026-11-30", **over})
    assert refusal(r)[:2] == (422, "VALIDATION_FAILED")
    assert path in [i["path"] for i in body(r)["error"]["issues"]]


def test_as_many_amounts_as_a_check_takes_are_read(rig: DraftRig) -> None:
    amounts = [{"number": "1", "commodity": f"C{i}"} for i in range(MAX_AMOUNTS)]
    assert len(rig.draft(account="Assets:Empty", amounts=amounts)["fields"]) == MAX_AMOUNTS


def test_a_mirror_whose_postings_are_not_in_date_order_is_never_cut_by_date(rig: DraftRig) -> None:
    """The day's cut relies on Beancount's entry order (date first) being the postings' order, as
    `accounts.balances`' does: a mirror that breaks it answers MIRROR_UNAVAILABLE, never a figure cut at the wrong
    posting (S2009 self-mutation)."""
    assert rig.draft(day_end="2026-11-15")["fields"]  # the near miss: the same mirror, in order
    con = sqlite3.connect(rig.folder / GEN1)
    try:
        con.execute("UPDATE m_running_balances SET date = '2026-11-01' WHERE date = '2026-11-29'")
        con.commit()
    finally:
        con.close()
    r = rig.post("reconcile.check_draft", {"account": "Assets:Bank", "day_end": "2026-11-15"})
    assert refusal(r)[:2] == (503, "MIRROR_UNAVAILABLE")


def test_the_previous_checks_difference_is_the_one_accounts_get_serves(rig: DraftRig) -> None:
    """Fix round 1, F4: one fact, one sign: `previous.off_by` is `accounts.get`'s `off_by` of the same check, so the
    dialog says it with the panel's words (`marker.needs`)."""
    previous = field(rig.draft(), "EUR")["previous"]
    got = rig.get("accounts.get", account="Assets:Bank")["data"]["checks"]["items"]
    [same] = [c for c in got if c["day_end"] == previous["day_end"] and c["commodity"] == "EUR"]
    keys = ("amount", "passes", "off_by")
    assert [same[k] for k in keys] == [previous[k] for k in keys]


def test_a_number_of_exactly_64_digits_at_its_scale_is_read(rig: DraftRig) -> None:
    """The near miss of the 64-digit cap (verifier F3): 62 + 2 digits at EUR's scale pass; 63 + 2 are refused."""
    eur = field(rig.draft(amounts=[{"number": "9" * 62 + ".5", "commodity": "EUR"}]), "EUR")
    assert eur["typed"]["written"] == "9" * 62 + ".50"


# ---- a parent with a sub-account of another currency (verifier F2) ---------------------------------------------------


@pytest.fixture
def parent_rig(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> DraftRig:
    module = sys.modules[__name__]
    monkeypatch.setattr(module, "ACCOUNTS", [*ACCOUNTS, account("Assets:Bank:Savings", "Assets", '["GBP"]')])
    extra = T(
        "2026-11-25", "Bank", "pending below", (P("Assets:Bank:Savings", "-3.00"), P("Expenses:Gym", "3.00")), flag="!"
    )
    monkeypatch.setattr(module, "LEDGER", sorted([*LEDGER, extra], key=lambda t: t.date))
    return DraftRig(tmp_path)


def test_a_parent_lists_the_pending_lines_of_the_accounts_under_it(parent_rig: DraftRig) -> None:
    """MR3-6, I6: a pending posting on the account or below it (verifier F2)."""
    eur = field(parent_rig.draft(), "EUR")
    assert [(p["date"], p["amount"]) for p in eur["pending"]] == [
        ("2026-11-29", "-45.00"),
        ("2026-11-25", "-3.00"),
        ("2026-11-20", "-10.00"),
    ]
    assert eur["pending_count"] == 3


def test_a_parent_is_not_offered_a_commodity_only_a_sub_accounts_open_names(parent_rig: DraftRig) -> None:
    """I1: the account's own `open` (verifier F2): Savings' GBP is not offered on Assets:Bank."""
    assert [f["commodity"] for f in parent_rig.draft()["fields"]] == ["EUR"]
