"""`investments.layouts` (S3003; I-investments D3, B.2's row, §1 "Ledger plugins Finzytrack adapts to", B.3; [RR-T9],
[R10-T5], [RR-T15]; INV-15). The table itself is `tests/domain/test_layouts.py`; here the operation: what it reads from
the mirror, one institution or every one of a kind, the evidence it names, and the ledger's plugin lines. The mirror
is synthetic, its rows as the build writes them; `test_layouts_real_engine.py` reads one the real engine builds.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.mirror.files import MirrorUnavailable
from app.mirror.reader import Reader
from app.platform.errors import ErrorCode
from tests.transactions.support import GEN1, P, Rig, T, refusal

pytestmark = [
    pytest.mark.op("investments.layouts"),
    pytest.mark.cap("CAP-INV-BRING-IN"),
    pytest.mark.inv("INV-15"),
]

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
    account(f"{HARBOR}:Cash", currencies=["USD"], cash_position="USD"),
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
    put("2024-01-09", TEAK, "1", "BND"),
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


def layouts(rig: Rig, **params: str) -> dict[str, Any]:
    return rig.get("investments.layouts", **params)["data"]


def test_one_institution_with_the_accounts_it_was_read_from(tmp_path: Path) -> None:
    got = layouts(rig_of(tmp_path), institution=" Harbor ")
    assert got == {
        "layout": "account_and_cash",
        "why": "securities_beside_cash",
        "institutions": [
            {
                "institution": "Harbor",
                "kind": "broker",
                "layout": "account_and_cash",
                "why": "securities_beside_cash",
                "accounts": [
                    {"account": f"{HARBOR}:Cash", "folios": [], "securities": [], "cash": "marked"},
                    {
                        "account": f"{HARBOR}:Securities",
                        "folios": [],
                        "securities": ["VOO", "VTI"],
                        "cash": None,
                    },
                ],
            }
        ],
        "plugins": [],
    }


def test_money_not_marked_is_named_and_the_layout_unclear(tmp_path: Path) -> None:
    # must-not-pass: one account said to hold everything while money sits in another (owner, BL-3003, BL-3007)
    accounts = [{**a, "metadata_json": None} if a["name"] == f"{HARBOR}:Cash" else a for a in ACCOUNTS]
    got = layouts(rig_of(tmp_path, accounts=accounts), institution="Harbor")
    assert (got["layout"], got["why"]) == ("unclear", "cash_not_marked")
    assert [(a["account"], a["cash"]) for a in got["institutions"][0]["accounts"]] == [
        (f"{HARBOR}:Cash", "not_marked"),
        (f"{HARBOR}:Securities", None),
    ]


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
    # must-not-pass: "none", which opens a new ledger's default, while there is a fund house nobody can tell
    assert (funds["layout"], funds["why"]) == ("unclear", "all_unclear")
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
    assert (got["layout"], got["why"]) == ("unclear", "not_enough")
    # two buys in one transaction exchange nothing; nor does a move to another account
    buys = T("2025-01-02", None, "buys", (P(both, "1", "VOO"), P(both, "3", "BND")))
    got = layouts(rig_of(tmp_path / "c", [*kept, buys], accounts), institution="Harbor")
    assert got["why"] == "not_enough"
    apart = T("2025-01-02", None, "merger", (P(both, "-2", "VOO"), P(f"{HARBOR}:VTI", "3", "VTI")))
    got = layouts(rig_of(tmp_path / "d", [*kept, apart], accounts), institution="Harbor")
    assert (got["layout"], got["why"]) == ("holding", "one_security_each")
    # the two sides in two transactions, or in two accounts, are no exchange inside this account
    sold = T("2025-01-01", None, "sale", (P(both, "-2", "VOO"), P("Equity:Opening", "2", "VOO")))
    got = layouts(rig_of(tmp_path / "e", [*bought, sold], accounts), institution="Harbor")
    assert got["why"] == "not_enough"
    moved = T("2025-02-02", None, "out", (P(both, "-2", "VOO"), P(f"{HARBOR}:VTI", "3", "BND")))
    got = layouts(rig_of(tmp_path / "f", [*bought, moved], accounts), institution="Harbor")
    assert got["why"] == "several_securities"


def test_an_exchange_for_a_holding_already_there_says_nothing_new(tmp_path: Path) -> None:
    """Verifier V1. Must-not-pass: an account that bought two securities apart, so certainly held both, `exchanged`
    after one switch between them; for a broker's account and a fund house's, whichever way the postings are written."""
    broker = f"{HARBOR}:All"
    accounts = [
        account(broker, institution="Harbor"),
        account(LOTUS, institution="Lotus Mutual Fund", folio="11"),
        account("Assets:IN:Lotus:Folio-22", institution="Lotus Mutual Fund", folio="22"),
    ]
    other = put("2024-01-01", "Assets:IN:Lotus:Folio-22", "1", "VOO")
    for n, (first, second, name, params, want) in enumerate(
        (first, second, name, params, want)
        for name, params, want in (
            (broker, {"institution": "Harbor"}, ("account", "several_securities")),
            (LOTUS, {"institution": "Lotus Mutual Fund"}, ("account", "account_per_folio")),
        )
        for first, second in (("VOO", "VTI"), ("VTI", "VOO"))
    ):
        buys = [other, put("2024-01-02", name, "5", first), put("2024-01-03", name, "5", second)]
        for k, legs in enumerate(
            ((P(name, "-1", "VOO"), P(name, "1", "VTI")), (P(name, "1", "VTI"), P(name, "-1", "VOO")))
        ):
            switch = T("2024-02-01", None, "switch", legs)
            got = layouts(rig_of(tmp_path / f"{n}{k}", [*buys, switch], accounts), **params)
            assert (got["layout"], got["why"]) == want
            # bought only after the switch brought it in: it may still be the one holding, replaced
            late = [other, put("2024-01-02", name, "5", "VOO"), switch, put("2024-03-01", name, "5", "VTI")]
            got = layouts(rig_of(tmp_path / f"{n}{k}late", late, accounts), **params)
            assert (got["layout"], got["why"]) == ("unclear", "exchanged")


def test_an_exchange_with_cash_on_both_sides_is_still_one(tmp_path: Path) -> None:
    # money in the same transaction, its codes sorting first, never hides which securities were exchanged
    legs = (P(HARBOR, "-1", "VOO"), P(HARBOR, "-3", "AED"), P(HARBOR, "1", "BND"), P(HARBOR, "2", "AUD"))
    txns = [put("2024-01-02", HARBOR, "1", "VOO"), T("2024-02-01", None, "merger", legs)]
    got = layouts(rig_of(tmp_path, txns, [account(HARBOR, institution="Harbor")]), institution="Harbor")
    assert (got["layout"], got["why"]) == ("unclear", "exchanged")


def test_a_holding_sold_before_the_exchange_was_there_already(tmp_path: Path) -> None:
    sold = T("2024-01-03", None, "short", (P(HARBOR, "-1", "BND"), P("Equity:Opening", "1", "BND")))
    swap = T("2024-02-01", None, "swap", (P(HARBOR, "-1", "VOO"), P(HARBOR, "1", "BND")))
    txns = [put("2024-01-02", HARBOR, "5", "VOO"), sold, swap]
    got = layouts(rig_of(tmp_path, txns, [account(HARBOR, institution="Harbor")]), institution="Harbor")
    assert (got["layout"], got["why"]) == ("account", "several_securities")


def test_two_sales_in_one_transaction_exchange_nothing(tmp_path: Path) -> None:
    accounts = [account(HARBOR, institution="Harbor")]
    sales = T("2024-02-01", None, "sales", (P(HARBOR, "-1", "VOO"), P(HARBOR, "-1", "BND")))
    got = layouts(rig_of(tmp_path, [put("2024-01-02", HARBOR, "5", "VOO"), sales], accounts), institution="Harbor")
    assert (got["layout"], got["why"]) == ("account", "several_securities")


def test_one_transaction_of_many_securities_is_read_in_a_few_rows(tmp_path: Path) -> None:
    # verifier V6: 200 securities out and 200 in join into one group by 399 pairs, never by 40,000
    codes = [(f"OUT{i}", f"IN{i}") for i in range(200)]
    legs = tuple(leg for out, into in codes for leg in (P(TEAK, "-1", out), P(TEAK, "1", into)))
    rig = rig_of(tmp_path, [T("2024-01-02", None, "all", legs)])
    path = rig.folder / GEN1
    read = Reader(str(path)).layouts(lambda _: [(TEAK, code) for pair in codes for code in pair])
    assert not isinstance(read, MirrorUnavailable), read
    assert len(read.exchanges) == 399
    got = layouts(rig, institution="Teak Investing")
    assert (got["layout"], got["why"]) == ("unclear", "exchanged")


def test_the_two_plugins_as_the_ledger_writes_them(tmp_path: Path) -> None:
    lines = [["beancount.plugins.auto", None], [ONE_COMMODITY, "Assets:Broker:.*"], [NO_UNUSED, None]]
    got = layouts(rig_of(tmp_path, opts=options(lines)), institution="Harbor")
    assert got["plugins"] == [
        {"name": ONE_COMMODITY, "config": "Assets:Broker:.*", "checks": ["one_commodity"]},
        {"name": NO_UNUSED, "config": None, "checks": ["no_unused"]},
    ]
    # Beancount's strict bundle runs both under its own name (owner, 2026-12-30, BL-3006: "Yes (recommended)")
    got = layouts(rig_of(tmp_path / "p", opts=options([["beancount.plugins.pedantic", None]])), institution="Harbor")
    assert got["plugins"] == [
        {"name": "beancount.plugins.pedantic", "config": None, "checks": ["one_commodity", "no_unused"]}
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
    status, code, _ = refusal(rig_of(tmp_path, opts=opts).request("investments.layouts", kind="broker"))
    assert (status, code) == (503, ErrorCode.MIRROR_UNAVAILABLE.value)


def test_an_input_not_of_its_form_is_refused(tmp_path: Path) -> None:
    rig = rig_of(tmp_path)
    for params in (
        {},
        {"institution": "Harbor", "kind": "broker"},
        {"institution": "  "},
        {"institution": ""},
        {"kind": "bank"},
        {"kind": "broker", "as_of": "2026-12-12"},
    ):
        status, code, _ = refusal(rig.request("investments.layouts", **params))
        assert (status, code) == (422, ErrorCode.VALIDATION_FAILED.value), params
