"""`investments.layouts` (S3003; I-investments D3, B.2's row, §1 "Ledger plugins Finzytrack adapts to", B.3; [RR-T9],
[R10-T5], [RR-T15]; INV-15). The table itself is `tests/domain/test_layouts.py`; here the operation: what it reads from
the mirror, one institution or every one of a kind, the evidence it names, and the ledger's plugin lines. The mirror
is synthetic, its rows as the build writes them; `test_layouts_real_engine.py` reads one the real engine builds.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from app.platform.errors import ErrorCode
from tests.transactions.support import GEN1, P, Rig, T, refusal

pytestmark = [
    pytest.mark.op("investments.layouts"),
    pytest.mark.cap("CAP-INV-BRING-IN"),
    pytest.mark.inv("INV-15"),
]

DAY = "2026-12-12"
HARBOR = "Assets:US:Harbor"
TEAK = "Assets:US:Teak"
LOTUS = "Assets:IN:Lotus:Folio-11"
ONE_COMMODITY = "beancount.plugins.onecommodity"
NO_UNUSED = "beancount.plugins.nounused"


def account(name: str, opened: str = "2020-01-01", currencies: list[str] | None = None, **facts: str) -> dict[str, Any]:
    meta = {k.replace("_", "-"): v for k, v in facts.items()}
    return {
        "name": name,
        "account_kind": name.split(":")[0],
        "open_date": opened,
        "close_date": None,
        "currencies_json": json.dumps(currencies or []),
        "booking": None,
        "metadata_json": json.dumps({"filename": "/books/main.beancount", "lineno": 1, **meta}),
    }


ACCOUNTS = [
    account(HARBOR, institution="Harbor"),
    account(f"{HARBOR}:Cash", currencies=["USD"]),
    account(f"{HARBOR}:Securities"),
    account(TEAK, institution="Teak Investing"),
    account(LOTUS, institution="Lotus Mutual Fund", folio="11"),
    account("Assets:US:TreasuryDirect", institution="TreasuryDirect"),
    account("Assets:Loose"),
    account("Equity:Opening"),
]
COMMODITIES: list[dict[str, Any]] = [
    {"code": "USD", "is_currency": 1, "metadata_json": None},
    *({"code": c, "is_currency": 0, "metadata_json": None} for c in ("VOO", "VTI", "BND", "FLEXI")),
    {"code": "IB-2024-03", "is_currency": 0, "metadata_json": json.dumps({"asset-class": " I-Bond "})},
]


def put(day: str, name: str, units: str, code: str) -> T:
    return T(day, None, "in", (P(name, units, code), P("Equity:Opening", f"-{units}", code)))


TXNS = [
    put("2024-01-02", TEAK, "100.00", "USD"),
    put("2024-01-03", TEAK, "2", "VOO"),
    put("2024-01-04", f"{HARBOR}:Securities", "1", "VOO"),
    put("2024-01-05", f"{HARBOR}:Securities", "1", "VTI"),
    put("2024-01-06", LOTUS, "10", "FLEXI"),
    put("2024-01-07", "Assets:US:TreasuryDirect", "100", "IB-2024-03"),
    put("2024-01-08", "Assets:Loose", "1", "BND"),
    T("2026-12-13", None, "out", (P(TEAK, "-100.00", "USD"), P("Equity:Opening", "100.00", "USD"))),
]


def options(plugins: object = ()) -> list[dict[str, str]]:
    return [
        {"key": "operating_currency", "value_json": '["USD"]'},
        {"key": "plugin", "value_json": json.dumps(plugins)},
    ]


def rig_of(
    tmp: Path,
    txns: list[T] | None = None,
    accounts: list[dict[str, Any]] | None = None,
    opts: list[dict[str, str]] | None = None,
) -> Rig:
    return Rig(
        tmp,
        sorted(TXNS if txns is None else txns, key=lambda t: t.date),
        extra={
            "m_accounts": ACCOUNTS if accounts is None else accounts,
            "m_commodities": COMMODITIES,
            "m_ledger_options": options() if opts is None else opts,
        },
    )


def layouts(rig: Rig, as_of: str = DAY, **params: str) -> dict[str, Any]:
    return rig.get("investments.layouts", as_of=as_of, **params)["data"]


def test_one_institution_with_the_accounts_it_was_read_from(tmp_path: Path) -> None:
    got = layouts(rig_of(tmp_path), institution=" Harbor ")
    assert got == {
        "as_of": DAY,
        "layout": "account_and_cash",
        "why": "securities_beside_cash",
        "institutions": [
            {
                "institution": "Harbor",
                "kind": "broker",
                "layout": "account_and_cash",
                "why": "securities_beside_cash",
                "accounts": [
                    {"account": f"{HARBOR}:Cash", "folios": [], "securities": [], "cash_only": True},
                    {
                        "account": f"{HARBOR}:Securities",
                        "folios": [],
                        "securities": ["VOO", "VTI"],
                        "cash_only": False,
                    },
                ],
            }
        ],
        "plugins": [],
    }


def test_the_cash_of_the_as_of_day_decides_row_eight(tmp_path: Path) -> None:
    rig = rig_of(tmp_path)
    before = layouts(rig, institution="Teak Investing")
    assert (before["layout"], before["why"]) == ("account", "one_security_with_cash")
    # its cash left on 2026-12-13: at the end of that day nothing says it is one account for everything
    after = layouts(rig, "2026-12-13", institution="Teak Investing")
    assert (after["layout"], after["why"]) == ("unclear", "not_enough")


def test_an_institution_with_nothing_to_read_or_not_in_the_ledger(tmp_path: Path) -> None:
    rig = rig_of(tmp_path)
    for name in ("TreasuryDirect", "Nobody", "harbor"):  # I Bonds only; no such name; a name's case is kept
        got = layouts(rig, institution=name)
        assert (got["layout"], got["why"], got["institutions"]) == ("none", "no_accounts", [])


def test_every_institution_of_a_kind(tmp_path: Path) -> None:
    rig = rig_of(tmp_path)
    brokers = layouts(rig, kind="broker")
    # Harbor keeps cash apart, Teak does not: two ways, so no default; the account with no institution is in neither
    assert (brokers["layout"], brokers["why"]) == ("mixed", "several_ways")
    assert [(i["institution"], i["layout"]) for i in brokers["institutions"]] == [
        ("Harbor", "account_and_cash"),
        ("Teak Investing", "account"),
    ]
    funds = layouts(rig, kind="fund_house")
    assert (funds["layout"], funds["why"]) == ("none", "none_counted")
    assert [(i["institution"], i["layout"]) for i in funds["institutions"]] == [("Lotus Mutual Fund", "unclear")]


def test_an_institution_of_neither_kind_is_in_no_kind(tmp_path: Path) -> None:
    accounts = [*ACCOUNTS, account("Assets:IN:Lotus:Demat", institution="Lotus Mutual Fund")]
    txns = [*TXNS, put("2024-02-01", "Assets:IN:Lotus:Demat", "1", "BND")]
    rig = rig_of(tmp_path, txns, accounts)
    (lotus,) = layouts(rig, institution="Lotus Mutual Fund")["institutions"]
    assert (lotus["kind"], lotus["layout"], lotus["why"]) == (None, "unclear", "folio_on_some")
    for kind in ("broker", "fund_house"):
        assert "Lotus Mutual Fund" not in {i["institution"] for i in layouts(rig, kind=kind)["institutions"]}


def test_an_exchange_in_one_transaction_is_flagged_not_read_as_a_merger(tmp_path: Path) -> None:
    both = f"{HARBOR}:VOO"
    accounts = [account(HARBOR, institution="Harbor"), account(both), account(f"{HARBOR}:VTI")]
    kept = [put("2024-01-03", both, "2", "VOO"), put("2024-01-04", f"{HARBOR}:VTI", "1", "VTI")]
    swap = T("2025-01-02", None, "merger", (P(both, "-2", "VOO"), P(both, "3", "BND")))
    got = layouts(rig_of(tmp_path / "a", [*kept, swap], accounts), institution="Harbor")
    assert (got["layout"], got["why"]) == ("unclear", "exchanged")
    # bought beside it, in a transaction of its own: two holdings in one account
    bought = [*kept, put("2025-01-02", both, "3", "BND")]
    got = layouts(rig_of(tmp_path / "b", bought, accounts), institution="Harbor")
    assert (got["layout"], got["why"]) == ("account", "several_securities")
    # two buys in one transaction exchange nothing; nor does a move to another account
    buys = T("2025-01-02", None, "buys", (P(both, "1", "VOO"), P(both, "3", "BND")))
    got = layouts(rig_of(tmp_path / "c", [*kept, buys], accounts), institution="Harbor")
    assert got["why"] == "several_securities"
    apart = T("2025-01-02", None, "merger", (P(both, "-2", "VOO"), P(f"{HARBOR}:VTI", "3", "VTI")))
    got = layouts(rig_of(tmp_path / "d", [*kept, apart], accounts), institution="Harbor")
    assert (got["layout"], got["why"]) == ("holding", "one_security_each")
    # the two sides in two transactions, or in two accounts, are no exchange inside this account
    sold = T("2025-01-01", None, "sale", (P(both, "-2", "VOO"), P("Equity:Opening", "2", "VOO")))
    got = layouts(rig_of(tmp_path / "e", [*bought, sold], accounts), institution="Harbor")
    assert got["why"] == "several_securities"
    moved = T("2025-02-02", None, "out", (P(both, "-2", "VOO"), P(f"{HARBOR}:VTI", "3", "BND")))
    got = layouts(rig_of(tmp_path / "f", [*bought, moved], accounts), institution="Harbor")
    assert got["why"] == "several_securities"


def test_the_two_plugins_as_the_ledger_writes_them(tmp_path: Path) -> None:
    lines = [["beancount.plugins.auto", None], [ONE_COMMODITY, "Assets:Broker:.*"], [NO_UNUSED, None]]
    got = layouts(rig_of(tmp_path, opts=options(lines)), institution="Harbor")
    assert got["plugins"] == [
        {"name": ONE_COMMODITY, "config": "Assets:Broker:.*"},
        {"name": NO_UNUSED, "config": None},
    ]


@pytest.mark.parametrize(
    "opts",
    [
        [{"key": "operating_currency", "value_json": '["USD"]'}],  # Beancount always has the option
        options("beancount.plugins.nounused"),
        options([NO_UNUSED]),
        options([[NO_UNUSED]]),
        options([[NO_UNUSED, 3]]),
        [*options(), {"key": "plugin", "value_json": "[]"}],
        [options()[0], {"key": "plugin", "value_json": "[["}],
    ],
)
def test_a_plugin_option_not_as_the_build_writes_it_is_not_a_mirror(tmp_path: Path, opts: list[dict[str, str]]) -> None:
    # must-not-pass: "no plugin" answered because the row could not be read
    status, code, _ = refusal(rig_of(tmp_path, opts=opts).request("investments.layouts", as_of=DAY, kind="broker"))
    assert (status, code) == (503, ErrorCode.MIRROR_UNAVAILABLE.value)


def test_a_bad_amount_is_not_a_mirror(tmp_path: Path) -> None:
    rig = rig_of(tmp_path)
    con = sqlite3.connect(rig.folder / GEN1)
    con.execute("UPDATE m_postings SET amount = '1e3' WHERE account = ?", (TEAK,))
    con.commit()
    con.close()
    status, code, _ = refusal(rig.request("investments.layouts", as_of=DAY, institution="Teak Investing"))
    assert (status, code) == (503, ErrorCode.MIRROR_UNAVAILABLE.value)


def test_an_input_not_of_its_form_is_refused(tmp_path: Path) -> None:
    rig = rig_of(tmp_path)
    for params in (
        {"as_of": DAY},
        {"as_of": DAY, "institution": "Harbor", "kind": "broker"},
        {"as_of": DAY, "institution": "  "},
        {"as_of": DAY, "kind": "bank"},
        {"kind": "broker"},
    ):
        status, code, _ = refusal(rig.request("investments.layouts", **params))
        assert (status, code) == (422, ErrorCode.VALIDATION_FAILED.value), params
