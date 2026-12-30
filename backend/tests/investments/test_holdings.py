"""`investments.holdings` and `investments.get` (S3001; I-investments D2's first part: B.2's rows, §1 "What counts as
an investment" and "An institution, and how holdings are grouped", §2's Holdings tab and Group by Kind; Finance
meaning 1, 12; [OMR-1], [OMR-4], [R3-D1], [R3-D26]; BL-3001; INV-15, INV-06).

Spec: sections by the `institution` fact only (on the account's `open` or the nearest above it), then "Not grouped
yet"; or by kind in [R3-D26]'s order, cash first, then "Kind not set". Each section's cash per currency, holdings (one
row per account and commodity, units exactly as Beancount holds them, at cost or not) and deposits (balance, rate,
maturity, where interest lands). Sold holdings, paid-out deposits and closed accounts only with `include_sold`. The
running example of Finance meaning, at 2026-12-12. The mirror is synthetic, its rows as the build writes them;
`test_units_oracle.py` reads a mirror the real engine builds.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from app.platform.errors import ErrorCode
from tests.transactions.support import GEN1, GEN2, P, Rig, T, refusal

pytestmark = [
    pytest.mark.op("investments.holdings"),
    pytest.mark.cap("CAP-INV-HOLDINGS-VIEW"),
    pytest.mark.cap("CAP-INV-INSTITUTION"),
    pytest.mark.inv("INV-15"),
]

HARBOR = "Assets:US:Harbor"
CASH = f"{HARBOR}:Cash"
VOO = f"{HARBOR}:VOO"
FXAIX = f"{HARBOR}:FXAIX"
FD = "Assets:IN:Kaveri:FD-2027-03"
SAVINGS = "Assets:IN:Kaveri:Savings"
FOLIO = "Assets:IN:MF:Lotus:Folio-99887766"
K401 = "Assets:Retirement401k"
OLD = "Assets:US:Harbor:Old"
TEAK_CASH = "Assets:Cash:Teak"
TEAK_AAPL = "Assets:Stocks:AAPL"


def account(
    name: str,
    opened: str = "2020-01-01",
    *,
    currencies: list[str] | None = None,
    closed: str | None = None,
    booking: str | None = None,
    facts: dict[str, str] | None = None,
    **meta: str,
) -> dict[str, Any]:
    return {
        "name": name,
        "account_kind": name.split(":")[0],
        "open_date": opened,
        "close_date": closed,
        "currencies_json": json.dumps(currencies or []),
        "booking": booking,
        "metadata_json": json.dumps({"filename": "/books/main.beancount", "lineno": 1, **meta, **(facts or {})}),
    }


ACCOUNTS = [
    account(HARBOR, "2019-03-01", institution="Harbor"),  # the brokerage parent's `open`, holding only the fact
    account(CASH, currencies=["USD"], facts={"cash-position": "USD"}),  # marked as investment cash
    account(VOO, booking="FIFO"),
    account(FXAIX),
    account(OLD),
    account(
        FD,
        "2026-03-31",
        institution="Kaveri",
        facts={"account-type": "cd", "interest-rate": "7.10", "maturity-date": "2027-03-31", "paid-into": SAVINGS},
    ),
    account(SAVINGS, institution="Kaveri", facts={"account-type": "savings"}),
    account(FOLIO, institution="Lotus Mutual Fund", folio="99887766"),
    account(K401),
    account(TEAK_CASH, institution="Teak Investing", facts={"cash-position": "USD"}),
    account(TEAK_AAPL, institution="Teak Investing"),
    account("Assets:US:Chase:Checking", institution="Chase", account_number="1234"),
    account("Equity:Opening"),
    account("Income:Dividends"),
]
COMMODITIES = [
    {"code": "USD", "is_currency": 1, "metadata_json": None},
    {"code": "INR", "is_currency": 1, "metadata_json": None},
    {
        "code": "VOO",
        "is_currency": 0,
        "metadata_json": json.dumps({"name": "Vanguard S&P 500 ETF", "asset-class": " ETF ", "fetch-symbol": "VOO"}),
    },
    {"code": "FXAIX", "is_currency": 0, "metadata_json": json.dumps({"asset-class": "mutual-fund"})},
    {
        "code": "LOTUSFLEXI",
        "is_currency": 0,
        "metadata_json": json.dumps(
            {"name": "Lotus Flexi Cap Fund", "asset-class": "mutual-fund", "price": "amfi:120503"}
        ),
    },
    {"code": "HTF2050", "is_currency": 0, "metadata_json": json.dumps({"asset-class": "target-date"})},
    {"code": "AAPL", "is_currency": 0, "metadata_json": None},
    {"code": "VTI", "is_currency": 0, "metadata_json": None},
]
OPTIONS = [{"key": "operating_currency", "value_json": '["USD"]'}]


def buy(day: str, acct: str, units: str, code: str, cost: str, paid: str) -> T:
    return T(day, "Harbor", f"Buy {code}", (P(acct, units, code, cost=(cost, "USD")), P(CASH, f"-{paid}", "USD")))


TXNS = [
    T("2024-01-02", None, "cash in", (P(CASH, "30000.00", "USD"), P("Equity:Opening", "-30000.00", "USD"))),
    buy("2024-03-04", VOO, "10", "VOO", "380.00", "3800.00"),
    buy("2025-01-10", VOO, "15", "VOO", "390.00", "5850.00"),
    buy("2025-02-01", FXAIX, "140.221", "FXAIX", "100.00", "14022.10"),
    buy("2025-03-01", OLD, "3", "VTI", "200.00", "600.00"),
    T("2025-04-01", None, "sold VTI", (P(OLD, "-3", "VTI", cost=("200.00", "USD")), P(CASH, "600.00", "USD"))),
    T("2026-03-31", "Kaveri", "FD", (P(FD, "100000.00", "INR"), P(SAVINGS, "-100000.00", "INR"))),
    T(
        "2026-06-01",
        "Lotus",
        "SIP",
        (P(FOLIO, "1234.567", "LOTUSFLEXI", cost=("80.00", "INR")), P(SAVINGS, "-98765.36", "INR")),
    ),
    T("2026-07-01", None, "401k", (P(K401, "88.400", "HTF2050"), P("Equity:Opening", "-88.400", "HTF2050"))),
    T(
        "2026-08-01",
        None,
        "Teak",
        (P(TEAK_AAPL, "10", "AAPL", cost=("190.00", "USD")), P(TEAK_CASH, "-1900.00", "USD")),
    ),
    T(
        "2026-11-13",
        "Harbor",
        "reinvest",
        (P(VOO, "0.312", "VOO", cost=("405.00", "USD")), P("Income:Dividends", "-126.36", "USD")),
    ),
    T("2026-12-04", "Harbor", "sell", (P(VOO, "-10", "VOO", cost=("380.00", "USD")), P(CASH, "4195.05", "USD"))),
    T("2026-12-20", "Harbor", "later", (P(VOO, "1", "VOO", cost=("410.00", "USD")), P(CASH, "-410.00", "USD"))),
]
TXNS.sort(key=lambda t: t.date)


def rig_of(tmp: Path, txns: list[T] | None = None, accounts: list[dict[str, Any]] | None = None) -> Rig:
    return Rig(
        tmp,
        TXNS if txns is None else txns,
        extra={
            "m_accounts": ACCOUNTS if accounts is None else accounts,
            "m_commodities": COMMODITIES,
            "m_ledger_options": OPTIONS,
        },
    )


def booked_as_beancount_books(rig: Rig) -> None:
    """The synthetic mirror dates a posting's cost with its transaction; a booked reduction carries its lot's date, as
    the build writes it: the 2026-12-04 FIFO sale reduces the lot of 2024-03-04, the VTI sale the lot of 2025-03-01."""
    for name in (GEN1, GEN2):
        con = sqlite3.connect(rig.folder / name)
        con.execute("UPDATE m_postings SET cost_date = '2024-03-04' WHERE account = ? AND amount = '-10'", (VOO,))
        con.execute("UPDATE m_postings SET cost_date = '2025-03-01' WHERE account = ? AND amount = '-3'", (OLD,))
        con.commit()
        con.close()


def holdings(rig: Rig, **params: Any) -> list[dict[str, Any]]:
    data = rig.get("investments.holdings", **params)["data"]
    return data["sections"]


def by_name(sections: list[dict[str, Any]]) -> dict[str | None, dict[str, Any]]:
    return {None if s["institution"] is None else s["institution"]["name"]: s for s in sections}


def units(section: dict[str, Any]) -> dict[tuple[str, str], str]:
    return {(h["account"], h["commodity"]): h["units"] for h in section["holdings"]}


def test_the_running_example_by_institution(tmp_path: Path) -> None:
    sections = holdings(rig_of(tmp_path), as_of="2026-12-12")
    # one section per institution in name order, then "Not grouped yet"; Chase holds no security: not listed
    assert [None if s["institution"] is None else s["institution"]["name"] for s in sections] == [
        "Harbor",
        "Kaveri",
        "Lotus Mutual Fund",
        "Teak Investing",
        None,
    ]
    s = by_name(sections)
    harbor = s["Harbor"]
    assert harbor["institution"] == {"name": "Harbor", "written_on": [HARBOR], "common_parent": HARBOR}
    assert harbor["accounts"] == [CASH, FXAIX, OLD, VOO]  # the parent holds nothing; the sold VTI account is open
    (cash,) = harbor["cash"]
    assert (cash["commodity"], cash["accounts"], cash["institution"]) == ("USD", [CASH], "Harbor")
    assert units(harbor) == {(FXAIX, "FXAIX"): "140.221", (VOO, "VOO"): "15.312"}  # Finance meaning 1: 15.312
    voo = next(h for h in harbor["holdings"] if h["commodity"] == "VOO")
    assert voo == {
        "account": VOO,
        "commodity": "VOO",
        "name": "Vanguard S&P 500 ETF",
        "kind": "etf",
        "units": "15.312",
        "booking": "FIFO",
        "price_source": "VOO",
        "folios": [],
        "institution": "Harbor",
    }
    assert harbor["deposits"] == []
    # a deposit with its facts as written; its bank's savings account is no investment
    kaveri = s["Kaveri"]
    assert kaveri["accounts"] == [FD]
    assert kaveri["institution"] == {"name": "Kaveri", "written_on": [FD], "common_parent": FD}
    assert kaveri["deposits"] == [
        {
            "account": FD,
            "kind": "cd",
            "balances": [{"commodity": "INR", "units": "100000.00"}],
            "opened": "2026-03-31",
            "rate": "7.10",
            "matures": "2027-03-31",
            "paid_into": SAVINGS,
            "institution": "Kaveri",
        }
    ]
    assert kaveri["cash"] == []
    lotus = s["Lotus Mutual Fund"]
    (flexi,) = lotus["holdings"]
    assert (flexi["folios"], flexi["price_source"], flexi["units"]) == (["99887766"], "amfi:120503", "1234.567")
    # a tree by kind: the fact on each account, so the rows must name their account (no common parent)
    teak = s["Teak Investing"]
    assert teak["institution"] == {
        "name": "Teak Investing",
        "written_on": [TEAK_CASH, TEAK_AAPL],
        "common_parent": None,
    }
    assert [(c["commodity"], c["units"]) for c in teak["cash"]] == [("USD", "-1900.00")]
    not_grouped = s[None]
    assert (not_grouped["not_grouped"], not_grouped["accounts"]) == (True, [K401])
    assert units(not_grouped) == {(K401, "HTF2050"): "88.400"}
    assert not any(sec["not_grouped"] for sec in sections[:-1])


def test_harbors_cash_is_every_money_posting_of_its_accounts(tmp_path: Path) -> None:
    harbor = by_name(holdings(rig_of(tmp_path), as_of="2026-12-12"))["Harbor"]
    (cash,) = harbor["cash"]
    # 30,000.00 in, the buys out (3,800.00 + 5,850.00 + 14,022.10 + 600.00), the VTI sale's 600.00 back, the VOO
    # sale's 4,195.05 in; the 2026-12-20 buy is after the day
    assert cash["units"] == "10522.95"


def test_the_day_cut_and_an_account_opened_later(tmp_path: Path) -> None:
    rig = rig_of(tmp_path)
    # the 2026-12-20 buy is after the day; the day itself counts
    assert units(by_name(holdings(rig, as_of="2026-12-04"))["Harbor"])[(VOO, "VOO")] == "15.312"
    assert units(by_name(holdings(rig, as_of="2026-12-03"))["Harbor"])[(VOO, "VOO")] == "25.312"
    assert units(by_name(holdings(rig, as_of="2026-12-20"))["Harbor"])[(VOO, "VOO")] == "16.312"
    # before the deposit opened, Kaveri has no investment account: no section; opened on the day itself, it counts
    assert "Kaveri" not in by_name(holdings(rig, as_of="2026-03-30"))
    assert [d["account"] for d in by_name(holdings(rig, as_of="2026-03-31"))["Kaveri"]["deposits"]] == [FD]


def test_sold_holdings_are_hidden_unless_asked(tmp_path: Path) -> None:
    rig = rig_of(tmp_path)
    assert (OLD, "VTI") not in units(by_name(holdings(rig, as_of="2026-12-12"))["Harbor"])
    shown = by_name(holdings(rig, as_of="2026-12-12", include_sold="true"))["Harbor"]
    assert units(shown)[(OLD, "VTI")] == "0"
    assert OLD in shown["accounts"]


def test_a_paid_out_or_closed_deposit_is_hidden_unless_asked(tmp_path: Path) -> None:
    txns = [*TXNS, T("2026-12-10", "Kaveri", "FD closed", (P(FD, "-100000.00", "INR"), P(SAVINGS, "100000.00", "INR")))]
    rig = rig_of(tmp_path, sorted(txns, key=lambda t: t.date))
    assert by_name(holdings(rig, as_of="2026-12-12"))["Kaveri"]["deposits"] == []
    (fd,) = by_name(holdings(rig, as_of="2026-12-12", include_sold="true"))["Kaveri"]["deposits"]
    assert fd["balances"] == [{"commodity": "INR", "units": "0"}]  # Beancount holds nothing: no scale to keep
    closed = [a if a["name"] != FD else {**a, "close_date": "2026-12-11"} for a in ACCOUNTS]
    rig2 = rig_of(tmp_path / "closed", accounts=closed)
    assert "Kaveri" not in by_name(holdings(rig2, as_of="2026-12-12"))  # its only account closed by the day
    assert "Kaveri" not in by_name(holdings(rig2, as_of="2026-12-11"))  # closed on the day: closed at its end
    assert "Kaveri" in by_name(holdings(rig2, as_of="2026-12-10"))


def test_no_section_comes_from_a_name(tmp_path: Path) -> None:
    # must-not-pass: a section grouped by an account's segment, or a holding in no section
    accounts = [a for a in ACCOUNTS if a["name"] != HARBOR] + [account(HARBOR)]  # the parent's fact removed
    sections = holdings(rig_of(tmp_path, accounts=accounts), as_of="2026-12-12")
    names = [None if s["institution"] is None else s["institution"]["name"] for s in sections]
    assert "Harbor" not in names
    not_grouped = sections[-1]
    assert not_grouped["not_grouped"] is True
    assert {(VOO, "VOO"), (FXAIX, "FXAIX"), (K401, "HTF2050")} <= set(units(not_grouped))
    # Harbor's cash account is marked: it stays an investment account, and is grouped with nothing by its name
    assert CASH in not_grouped["accounts"]
    every = [h for s in sections for h in s["holdings"]]
    assert len(every) == len({(h["account"], h["commodity"]) for h in every}) == 5


def test_by_kind(tmp_path: Path) -> None:
    sections = holdings(rig_of(tmp_path), as_of="2026-12-12", group_by="kind")
    # cash first, then [R3-D26]'s order (ETF, Mutual fund, …, CD), a value off the list, then "Kind not set"
    assert [s["kind"] for s in sections] == ["cash", "etf", "mutual-fund", "cd", "target-date", None]
    assert all(s["institution"] is None and s["not_grouped"] is False for s in sections)
    cash = sections[0]["cash"]
    assert [(c["institution"], c["commodity"]) for c in cash] == [("Harbor", "USD"), ("Teak Investing", "USD")]
    funds = sections[2]
    assert sorted(h["commodity"] for h in funds["holdings"]) == ["FXAIX", "LOTUSFLEXI"]
    assert {h["institution"] for h in funds["holdings"]} == {"Harbor", "Lotus Mutual Fund"}
    (fd,) = sections[3]["deposits"]
    assert fd["account"] == FD
    unset = sections[-1]
    assert [(h["commodity"], h["institution"]) for h in unset["holdings"]] == [("AAPL", "Teak Investing")]


def test_a_one_account_broker_holds_securities_and_cash_in_one_account(tmp_path: Path) -> None:
    broker = "Assets:Juniper"
    accounts = [account(broker, institution="Juniper", facts={"cash-position": "USD"}), account("Equity:Opening")]
    txns = [
        T("2026-01-02", None, "in", (P(broker, "1000.00", "USD"), P("Equity:Opening", "-1000.00", "USD"))),
        T("2026-01-03", None, "buy", (P(broker, "2", "VOO", cost=("400.00", "USD")), P(broker, "-800.00", "USD"))),
        T("2026-01-04", None, "pad", (P(broker, "1", "VOO"), P("Equity:Opening", "-1", "VOO")), flag="P"),
    ]
    (juniper,) = holdings(rig_of(tmp_path, txns, accounts), as_of="2026-12-12")
    assert juniper["accounts"] == [broker]
    assert units(juniper) == {(broker, "VOO"): "3"}  # a padded unit with no cost counts (BL-3001)
    assert [(c["commodity"], c["units"]) for c in juniper["cash"]] == [("USD", "200.00")]


def test_money_not_marked_is_left_out_and_named(tmp_path: Path) -> None:
    """Owner, 2026-12-30 (BL-3003): "Only if you mark it as cash for investments (recommended)". Must-not-pass: an
    unmarked account's balance in a section's cash, or left out with nothing said."""
    unmarked = [{**a, "metadata_json": account(CASH)["metadata_json"]} if a["name"] == CASH else a for a in ACCOUNTS]
    rig = rig_of(tmp_path, accounts=unmarked)
    for group_by in ("institution", "kind"):
        data = rig.get("investments.holdings", as_of="2026-12-12", group_by=group_by)["data"]
        assert data["cash_not_marked"] == [{"account": CASH, "institution": "Harbor", "commodities": ["USD"]}]
        assert all(CASH not in s["accounts"] for s in data["sections"])
        assert "Harbor" not in {c["institution"] for s in data["sections"] for c in s["cash"]}
    assert rig_of(tmp_path / "m").get("investments.holdings", as_of="2026-12-12")["data"]["cash_not_marked"] == []
    # a closed one is named only with the closed accounts
    closed = [{**a, "close_date": "2026-12-11"} if a["name"] == CASH else a for a in unmarked]
    rig = rig_of(tmp_path / "c", accounts=closed)
    for sold, names in (("false", []), ("true", [CASH])):
        data = rig.get("investments.holdings", as_of="2026-12-12", include_sold=sold)["data"]
        assert [c["account"] for c in data["cash_not_marked"]] == names


BROKER = "Assets:Juniper"


def juniper(tmp: Path, mark: str | None, **params: str) -> dict[str, Any]:
    """A one-account broker holding 2 VOO, 200.00 USD, 50.00 INR and 70 SPAXX, its sweep fund; `mark` its
    `cash-position`."""
    facts = {} if mark is None else {"cash-position": mark}
    accounts = [account(BROKER, institution="Juniper", facts=facts), account("Equity:Opening")]
    held = (("200.00", "USD"), ("50.00", "INR"), ("70", "SPAXX"), ("2", "VOO"))
    txns = [T("2026-01-02", None, c, (P(BROKER, n, c), P("Equity:Opening", f"-{n}", c))) for n, c in held]
    rig = Rig(
        tmp,
        txns,
        extra={
            "m_accounts": accounts,
            "m_commodities": [*COMMODITIES, {"code": "SPAXX", "is_currency": 0, "metadata_json": None}],
            "m_ledger_options": OPTIONS,
        },
    )
    return rig.get("investments.holdings", as_of="2026-12-12", **params)["data"]


@pytest.mark.parametrize("group_by", ["institution", "kind"])
@pytest.mark.parametrize(
    ("mark", "cash", "left"),
    [
        (None, [], ["INR", "USD"]),
        ("USD", [("USD", "200.00")], ["INR"]),
        ("USD SPAXX", [("SPAXX", "70"), ("USD", "200.00")], ["INR"]),
        ("USD INR SPAXX", [("INR", "50.00"), ("SPAXX", "70"), ("USD", "200.00")], []),
        ("EUR", [], ["INR", "USD"]),
        ("FALSE", [], ["INR", "USD"]),
    ],
)
def test_only_the_commodities_the_mark_names_are_cash(
    tmp_path: Path, group_by: str, mark: str | None, cash: list[tuple[str, str]], left: list[str]
) -> None:
    """Owner, 2026-12-30: "No, only with the mark (recommended): one simple rule. You'd mark each brokerage account
    once, and unmarked money is listed." Must-not-pass (R2-2, R2-1): money beside a security counted with no mark, or
    under a mark for another commodity, or left out with nothing said; a sweep fund both a holding and cash."""
    data = juniper(tmp_path, mark, group_by=group_by)
    sections = data["sections"]
    assert [(c["commodity"], c["units"]) for s in sections for c in s["cash"]] == cash
    held = {"VOO", "SPAXX"} - {c for c, _ in cash}
    assert {h["commodity"] for s in sections for h in s["holdings"]} == held
    want = [{"account": BROKER, "institution": "Juniper", "commodities": left}] if left else []
    assert data["cash_not_marked"] == want


def test_an_institutions_cash_adds_its_marked_accounts(tmp_path: Path) -> None:
    # R3-2: 100.10 + 0.25 USD over two marked accounts of Juniper; another institution's never added
    names = {"Assets:J:Cash": "Juniper", "Assets:J:Sweep": "Juniper", "Assets:K:Cash": "Kestrel"}
    accounts = [account(n, institution=i, facts={"cash-position": "USD"}) for n, i in names.items()]
    amounts = (("Assets:J:Cash", "100.10"), ("Assets:J:Sweep", "0.25"), ("Assets:K:Cash", "7.00"))
    txns = [T("2026-01-02", None, "in", (P(a, n, "USD"), P("Equity:Opening", f"-{n}", "USD"))) for a, n in amounts]
    rig = rig_of(tmp_path, txns, [*accounts, account("Equity:Opening")])
    want = [
        ("Juniper", "USD", "100.35", ["Assets:J:Cash", "Assets:J:Sweep"]),
        ("Kestrel", "USD", "7.00", ["Assets:K:Cash"]),
    ]
    for group_by in ("institution", "kind"):
        sections = holdings(rig, as_of="2026-12-12", group_by=group_by)
        cash = [(c["institution"], c["commodity"], c["units"], c["accounts"]) for s in sections for c in s["cash"]]
        assert cash == want


def test_a_broker_whose_securities_account_is_closed_names_no_money(tmp_path: Path) -> None:
    # its section is gone with its closed accounts: the money left there is a bank's, until closed ones are asked for
    accounts = [
        account("Assets:J:Sec", institution="Juniper", closed="2026-06-01"),
        account("Assets:J:Money", institution="Juniper"),
        account("Equity:Opening"),
    ]
    txns = [
        T("2026-01-02", None, "b", (P("Assets:J:Sec", "1", "VOO"), P("Equity:Opening", "-1", "VOO"))),
        T("2026-02-02", None, "s", (P("Assets:J:Sec", "-1", "VOO"), P("Equity:Opening", "1", "VOO"))),
        T("2026-02-03", None, "m", (P("Assets:J:Money", "9.00", "USD"), P("Equity:Opening", "-9.00", "USD"))),
    ]
    rig = rig_of(tmp_path, txns, accounts)
    for sold, names in (("false", []), ("true", ["Assets:J:Money"])):
        data = rig.get("investments.holdings", as_of="2026-12-12", include_sold=sold)["data"]
        assert [c["account"] for c in data["cash_not_marked"]] == names


def test_an_input_not_of_its_form_is_refused(tmp_path: Path) -> None:
    rig = rig_of(tmp_path)
    for params in ({"as_of": "2026-13-01"}, {"as_of": "2026-12-12", "group_by": "currency"}, {}):
        status, code, _ = refusal(rig.request("investments.holdings", **params))
        assert (status, code) == (422, ErrorCode.VALIDATION_FAILED.value)


def test_a_bad_row_is_not_a_mirror(tmp_path: Path) -> None:
    rig = rig_of(tmp_path)
    con = sqlite3.connect(rig.folder / GEN1)
    con.execute("UPDATE m_postings SET amount = '1e3' WHERE account = ?", (VOO,))
    con.commit()
    con.close()
    status, code, _ = refusal(rig.request("investments.holdings", as_of="2026-12-12"))
    assert (status, code) == (503, ErrorCode.MIRROR_UNAVAILABLE.value)


# -- investments.get -------------------------------------------------------------------------------------------------


def get(rig: Rig, **params: Any) -> dict[str, Any]:
    return rig.get("investments.get", **params)["data"]


def price_rows(*lines: tuple[str, str]) -> list[dict[str, Any]]:
    """VOO's price lines in written order (the mirror's `id`)."""
    return [
        {"id": i, "date": d, "base_currency": "VOO", "quote_number": n, "quote_currency": "USD", "metadata_json": None}
        for i, (d, n) in enumerate(lines, start=1)
    ]


@pytest.mark.op("investments.get")
@pytest.mark.cap("CAP-INV-LOTS-WIDGET")
def test_one_holding_its_accounts_lots_and_prices(tmp_path: Path) -> None:
    prices = price_rows(
        ("2026-12-01", "400.00"), ("2026-12-10", "410.00"), ("2026-12-12", "412.30"), ("2026-12-13", "415.00")
    )
    rig = Rig(
        tmp_path,
        TXNS,
        extra={"m_accounts": ACCOUNTS, "m_commodities": COMMODITIES, "m_ledger_options": OPTIONS, "m_prices": prices},
    )
    booked_as_beancount_books(rig)
    voo = get(rig, commodity="VOO", as_of="2026-12-12")
    assert (voo["commodity"], voo["known"], voo["name"], voo["kind"], voo["price_source"]) == (
        "VOO",
        True,
        "Vanguard S&P 500 ETF",
        "etf",
        "VOO",
    )
    assert voo["accounts"] == [{"account": VOO, "units": "15.312", "institution": "Harbor"}]
    assert voo["lots"] == [
        {
            "account": VOO,
            "units": "15",
            "cost": "390.00",
            "cost_currency": "USD",
            "acquired": "2025-01-10",
            "label": None,
            "total_cost": "5850.00",
        },
        {
            "account": VOO,
            "units": "0.312",
            "cost": "405.00",
            "cost_currency": "USD",
            "acquired": "2026-11-13",
            "label": None,
            "total_cost": "126.36000",
        },
    ]
    # the newest price lines on or before the day, newest first, as written (no lookup)
    assert [(p["date"], p["number"]) for p in voo["prices"]] == [
        ("2026-12-12", "412.30"),
        ("2026-12-10", "410.00"),
        ("2026-12-01", "400.00"),
    ]
    assert {"key": "fetch-symbol", "value": "VOO"} in voo["metadata"]
    # one account asked
    assert get(rig, commodity="VOO", as_of="2026-12-12", account=FXAIX)["accounts"] == []
    # a commodity the ledger does not know
    zzz = get(rig, commodity="ZZZ", as_of="2026-12-12")
    assert (zzz["known"], zzz["accounts"], zzz["lots"], zzz["prices"]) == (False, [], [], [])


@pytest.mark.op("investments.get")
def test_two_price_lines_on_one_day_the_later_written_first(tmp_path: Path) -> None:
    # Beancount's price map keeps the later line of a day: newest first means the later written line first
    prices = price_rows(("2026-12-12", "412.30"), ("2026-12-10", "410.00"), ("2026-12-12", "412.90"))
    rig = Rig(
        tmp_path,
        TXNS,
        extra={"m_accounts": ACCOUNTS, "m_commodities": COMMODITIES, "m_ledger_options": OPTIONS, "m_prices": prices},
    )
    got = [(p["date"], p["number"]) for p in get(rig, commodity="VOO", as_of="2026-12-12")["prices"]]
    assert got == [("2026-12-12", "412.90"), ("2026-12-12", "412.30"), ("2026-12-10", "410.00")]


@pytest.mark.op("investments.get")
def test_a_sold_out_account_holds_none(tmp_path: Path) -> None:
    # VTI bought and sold in OLD: known, no account holds it, no lot; it held 3 before the sale
    rig = rig_of(tmp_path)
    booked_as_beancount_books(rig)
    vti = get(rig, commodity="VTI", as_of="2026-12-12")
    assert (vti["known"], vti["accounts"], vti["lots"]) == (True, [], [])
    assert get(rig, commodity="VTI", as_of="2025-03-31")["accounts"] == [
        {"account": OLD, "units": "3", "institution": "Harbor"}
    ]


@pytest.mark.op("investments.get")
def test_an_accounts_institution_is_its_stated_fact_whether_or_not_it_is_an_investment(tmp_path: Path) -> None:
    got = get(rig_of(tmp_path), commodity="INR", as_of="2026-12-12", account=SAVINGS)
    assert [(a["account"], a["institution"]) for a in got["accounts"]] == [(SAVINGS, "Kaveri")]


@pytest.mark.op("investments.get")
def test_a_declared_account_of_another_kind_holds_none(tmp_path: Path) -> None:
    # B.2: ACCOUNT_UNKNOWN is for an account the ledger does not declare; a declared Income account holds no units
    got = get(rig_of(tmp_path), commodity="VOO", as_of="2026-12-12", account="Income:Dividends")
    assert (got["known"], got["accounts"], got["lots"]) == (True, [], [])


@pytest.mark.op("investments.get")
def test_an_account_the_ledger_does_not_have_is_refused(tmp_path: Path) -> None:
    status, code, details = refusal(
        rig_of(tmp_path).request("investments.get", commodity="VOO", as_of="2026-12-12", account="Assets:Nowhere")
    )
    assert (status, code, details) == (422, ErrorCode.ACCOUNT_UNKNOWN.value, {"accounts": ["Assets:Nowhere"]})
