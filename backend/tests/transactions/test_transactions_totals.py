"""`transactions.totals` (S0231; Full weight: money; `design/specs/shared-layer.md` §5 "`transactions.totals`";
`verticals/A-transactions.md` Part A "Finance meaning"; S4's SQ3; O1).

Spec: "it takes the same filters as `transactions.list`, which select transactions"; "it returns `{by_root: [{root,
commodity, total}], account: [{commodity, total}] | null}` for the whole filter, never the loaded rows"; "`by_root`
sums every posting of the selected transactions per top-level account type (from the backend, ADR-0024) and
commodity"; "`account` is present only when an `account` filter is set, and sums only the postings in that account
(exact or subtree, per `account_match`)"; the worked example (a card payment of 100.00 split Groceries +70.00 and
Household +30.00, filtered on Groceries: `account` is 70.00, `by_root` shows Expenses +100.00 and Liabilities
-100.00); "the sums are done in `Decimal`, per commodity, over the pinned generation"; SQ3's count (`transactions`,
the same as the list's `total`); O1 ("every Money is plain notation (`format(d, "f")`): no exponent, never `0E-8`").
Beancount's own sums are the oracle in `test_totals_oracle.py`; these cases are hand-checked. The mirror is synthetic.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.domain.money import exact_sum, plain
from tests.transactions.support import V1, P, Rig, T

pytestmark = [
    pytest.mark.op("transactions.totals"),
    pytest.mark.cap("CAP-TXN-SUMMARY"),
    pytest.mark.inv("INV-06"),
]

CARD = T(
    "2026-11-03",
    "Market",
    "card payment",
    (P("Liabilities:Card", "-100.00"), P("Expenses:Groceries", "70.00"), P("Expenses:Household", "30.00")),
)


def totals(rig: Rig, **params: Any) -> dict[str, Any]:
    return rig.get("transactions.totals", **params)["data"]


def roots(data: dict[str, Any]) -> list[tuple[str, str, str]]:
    return [(r["root"], r["commodity"], r["total"]) for r in data["by_root"]]


def test_the_split_card_payment_of_the_spec(tmp_path: Path) -> None:
    rig = Rig(
        tmp_path, [CARD, T("2026-11-04", "Bakery", "bread", (P("Expenses:Food", "4.20"), P("Assets:Bank", "-4.20")))]
    )
    data = totals(rig, account="Expenses:Groceries")
    assert data["account"] == [{"commodity": "EUR", "total": "70.00"}]
    assert roots(data) == [("Liabilities", "EUR", "-100.00"), ("Expenses", "EUR", "100.00")]
    assert data["transactions"] == 1


def test_no_account_filter_gives_no_account_total_and_every_transaction(tmp_path: Path) -> None:
    rig = Rig(
        tmp_path, [CARD, T("2026-11-04", "Bakery", "bread", (P("Expenses:Food", "4.20"), P("Assets:Bank", "-4.20")))]
    )
    data = totals(rig)
    assert data["account"] is None
    assert data["transactions"] == 2
    assert roots(data) == [("Assets", "EUR", "-4.20"), ("Liabilities", "EUR", "-100.00"), ("Expenses", "EUR", "104.20")]


def test_the_whole_filter_is_summed_not_a_page(tmp_path: Path) -> None:
    """250 transactions of 0.01: more than any page (100 by default)."""
    many = [T("2026-01-01", "x", f"n{i}", (P("Expenses:Food", "0.01"), P("Assets:Bank", "-0.01"))) for i in range(250)]
    rig = Rig(tmp_path, many)
    data = totals(rig, account="Expenses:Food")
    assert data["account"] == [{"commodity": "EUR", "total": "2.50"}]
    assert data["transactions"] == 250
    assert rig.get("transactions.list")["data"]["total"] == 250


def test_per_commodity_never_mixed(tmp_path: Path) -> None:
    rig = Rig(
        tmp_path,
        [
            T("2026-01-01", "a", "eur", (P("Expenses:Food", "10.00"), P("Assets:Bank", "-10.00"))),
            T("2026-01-02", "b", "usd", (P("Expenses:Food", "3.50", "USD"), P("Assets:Card", "-3.50", "USD"))),
        ],
    )
    data = totals(rig, account="Expenses:Food")
    assert data["account"] == [{"commodity": "EUR", "total": "10.00"}, {"commodity": "USD", "total": "3.50"}]
    assert roots(data) == [
        ("Assets", "EUR", "-10.00"),
        ("Assets", "USD", "-3.50"),
        ("Expenses", "EUR", "10.00"),
        ("Expenses", "USD", "3.50"),
    ]


def test_a_purchase_at_cost_sums_units_so_its_roots_do_not_cancel(tmp_path: Path) -> None:
    """The corrected sentence of §5: Beancount balances by weight; the totals sum units."""
    buy = T(
        "2026-03-01",
        "Broker",
        "buy",
        (P("Assets:Broker:VTI", "10", "VTI", cost=("100", "USD")), P("Assets:Cash", "-1000", "USD")),
    )
    data = totals(Rig(tmp_path, [buy]))
    assert roots(data) == [("Assets", "USD", "-1000"), ("Assets", "VTI", "10")]


def test_exact_beyond_a_float_and_beyond_28_digits(tmp_path: Path) -> None:
    """A float has about 15 significant digits and Python's default decimal context 28; the sum keeps every digit."""
    a = "12345678901234567890.123456789012"
    b = "0.000000000000000000000000000001"
    rig = Rig(
        tmp_path,
        [
            T("2026-01-01", "a", "one", (P("Assets:Bank", a), P("Equity:Opening", "-" + a))),
            T("2026-01-02", "b", "two", (P("Assets:Bank", b), P("Equity:Opening", "-" + b))),
            T("2026-01-03", "c", "three", (P("Assets:Bank", "0.1"), P("Equity:Opening", "-0.1"))),
            T("2026-01-04", "d", "four", (P("Assets:Bank", "0.2"), P("Equity:Opening", "-0.2"))),
        ],
    )
    data = totals(rig, account="Assets:Bank")
    assert data["account"] == [{"commodity": "EUR", "total": "12345678901234567890.423456789012000000000000000001"}]
    assert roots(data)[0] == ("Assets", "EUR", "12345678901234567890.423456789012000000000000000001")


def test_a_zero_sum_is_plain_and_never_negative(tmp_path: Path) -> None:
    rig = Rig(
        tmp_path,
        [
            T("2026-01-01", "a", "in", (P("Assets:Bank", "0.00000001"), P("Income:Interest", "-0.00000001"))),
            T("2026-01-02", "b", "out", (P("Assets:Bank", "-0.00000001"), P("Income:Interest", "0.00000001"))),
            T("2026-01-03", "c", "zero", (P("Assets:Cash", "-0.00"), P("Income:Interest", "0.00"))),
        ],
    )
    data = totals(rig)
    assert roots(data) == [("Assets", "EUR", "0.00000000"), ("Income", "EUR", "0.00000000")]
    data = totals(rig, account="Assets:Cash")
    assert data["account"] == [{"commodity": "EUR", "total": "0.00"}]


def test_the_root_is_the_canonical_kind_under_custom_root_names(tmp_path: Path) -> None:
    """ADR-0024: a ledger that names its roots `Vermoegen` and `Ausgaben` sums under `Assets` and `Expenses`; a root
    the mirror could not map keeps its written name, after the five."""
    rig = Rig(
        tmp_path,
        [
            T(
                "2026-01-01",
                "a",
                "one",
                (
                    P("Ausgaben:Essen", "5.00", kind="Expenses"),
                    P("Vermoegen:Bank", "-5.00", kind="Assets"),
                    P("Odd:Thing", "1.00", kind=None),
                    P("Vermoegen:Bank", "-1.00", kind="Assets"),
                ),
            )
        ],
    )
    assert roots(totals(rig)) == [("Assets", "EUR", "-6.00"), ("Expenses", "EUR", "5.00"), ("Odd", "EUR", "1.00")]
    assert totals(rig, account_kind="Expenses")["transactions"] == 1


def test_the_account_total_follows_the_match_exact_or_subtree(tmp_path: Path) -> None:
    rig = Rig(
        tmp_path,
        [
            T(
                "2026-01-01",
                "a",
                "one",
                (
                    P("Expenses:Food", "1.00"),
                    P("Expenses:Food:Snacks", "2.00"),
                    P("Expenses:Foodstuff", "4.00"),
                    P("Assets:Bank", "-7.00"),
                ),
            ),
        ],
    )
    assert totals(rig, account="Expenses:Food")["account"] == [{"commodity": "EUR", "total": "1.00"}]
    sub = totals(rig, account="Expenses:Food", account_match="subtree")["account"]
    assert sub == [{"commodity": "EUR", "total": "3.00"}]


def test_the_account_total_is_not_narrowed_by_the_other_posting_filters(tmp_path: Path) -> None:
    """§5: `account` sums the postings in that account of the selected transactions."""
    rig = Rig(
        tmp_path,
        [
            T(
                "2026-01-01",
                "a",
                "big",
                (P("Expenses:Food", "50.00"), P("Expenses:Food", "5.00"), P("Assets:Bank", "-55.00")),
            ),
            T("2026-01-02", "b", "small", (P("Expenses:Food", "3.00"), P("Assets:Bank", "-3.00"))),
        ],
    )
    data = totals(rig, account="Expenses:Food", amount_min="10")
    assert data["transactions"] == 1
    assert data["account"] == [{"commodity": "EUR", "total": "55.00"}]


def test_the_count_and_the_sums_follow_every_filter_of_the_list(tmp_path: Path) -> None:
    rig = Rig(
        tmp_path,
        [
            T("2026-01-01", "Shop", "a", (P("Expenses:Food", "1.00"), P("Assets:Bank", "-1.00")), tags=("x",)),
            T("2026-02-01", "Shop", "b", (P("Expenses:Food", "2.00"), P("Assets:Bank", "-2.00"))),
            T("2026-03-01", "Other", "c", (P("Expenses:Food", "4.00"), P("Assets:Bank", "-4.00")), tags=("x",)),
        ],
    )
    for params, expected in (
        ({"payee_contains": "shop"}, "3.00"),
        ({"tag": "x"}, "5.00"),
        ({"date_from": "2026-02-01"}, "6.00"),
        ({"text": "other"}, "4.00"),
    ):
        data = totals(rig, **params)
        assert dict(((r, c), t) for r, c, t in roots(data))[("Expenses", "EUR")] == expected, params
        assert data["transactions"] == rig.get("transactions.list", **params)["data"]["total"]


def test_two_transactions_sharing_an_id_are_summed_as_two(tmp_path: Path) -> None:
    """BL-0059: the second has the same id; only it carries Expenses:Fees, so only it is selected."""
    rig = Rig(
        tmp_path,
        [
            T("2026-01-01", "A", "first", (P("Expenses:Food", "1.00"), P("Assets:Bank", "-1.00")), id="same"),
            T("2026-01-01", "B", "second", (P("Expenses:Fees", "2.00"), P("Assets:Bank", "-2.00")), id="same"),
        ],
    )
    data = totals(rig, account="Expenses:Fees")
    assert roots(data) == [("Assets", "EUR", "-2.00"), ("Expenses", "EUR", "2.00")]
    assert data["transactions"] == 1


def test_a_posting_without_units_is_left_out(tmp_path: Path) -> None:
    rig = Rig(tmp_path, [T("2026-01-01", "a", "one", (P("Expenses:Food", "1.00"), P("Assets:Bank", None)))])
    assert roots(totals(rig)) == [("Expenses", "EUR", "1.00")]


def test_the_answer_names_its_generation(tmp_path: Path) -> None:
    rig = Rig(tmp_path, [CARD])
    assert rig.get("transactions.totals")["meta"]["ledger_version"] == V1


def test_exact_sum_and_plain_writing() -> None:
    assert plain(exact_sum(["0.1", "0.2"])) == "0.3"
    assert plain(exact_sum(["1E+2"])) == "100"
    assert plain(exact_sum(["-0.00"])) == "0.00"
    assert plain(exact_sum([])) == "0"
    assert plain(exact_sum(["9" * 60, "1"])) == "1" + "0" * 60
    with pytest.raises(ValueError, match="finite"):
        exact_sum(["Infinity"])
    assert exact_sum(["10.50", "-10.5"]) == Decimal(0)


def test_F1_two_padding_transactions_of_one_pad_with_an_id_are_two(tmp_path: Path) -> None:
    """S0231 fix round 1, red team F1 (High, b): a `pad` with `id:` padding two currencies makes two transactions with
    the same id and the same metadata (the pad's file and line); only their content tells them apart. Merged, a USD
    filter would sum the EUR padding too and count one transaction."""
    pads = [
        T(
            "2025-01-05",
            None,
            "Padding 100.00 EUR",
            (P("Assets:Bank", "100.00"), P("Equity:Opening", "-100.00")),
            flag="P",
            id="pad-1",
            lineno=7,
        ),
        T(
            "2025-01-05",
            None,
            "Padding 50.00 USD",
            (P("Assets:Bank", "50.00", "USD"), P("Equity:Opening", "-50.00", "USD")),
            flag="P",
            id="pad-1",
            lineno=7,
        ),
    ]
    rig = Rig(tmp_path, pads)
    data = totals(rig, currency="USD")
    assert roots(data) == [("Assets", "USD", "50.00"), ("Equity", "USD", "-50.00")]
    assert data["transactions"] == 1
    assert totals(rig)["transactions"] == 2
    page = rig.get("transactions.list")["data"]
    assert page["total"] == 2
    assert [len(b["postings"]) for b in page["items"]] == [2, 2]


# -- S0234: the transaction ordinal and the unbalanced count ---------------------------------------------------------


def test_two_transactions_alike_in_id_hash_and_metadata_are_summed_as_two(tmp_path: Path) -> None:
    """S0234 (BL-0388): alike in id, content hash and metadata (a plugin's twins), differing in one leg. S0231's
    identity merged them, so a filter on the Fees leg summed both: Assets -20.00, Expenses +20.00 (Food and Fees)."""
    common: dict[str, Any] = {"id": "twin", "lineno": 7, "content": "2026-01-01|Cafe|lunch|-10.00 EUR|Assets:Bank"}
    rig = Rig(
        tmp_path,
        [
            T("2026-01-01", "Cafe", "lunch", (P("Expenses:Food", "10.00"), P("Assets:Bank", "-10.00")), **common),
            T("2026-01-01", "Cafe", "lunch", (P("Expenses:Fees", "10.00"), P("Assets:Bank", "-10.00")), **common),
        ],
    )
    data = totals(rig, account="Expenses:Fees")
    assert roots(data) == [("Assets", "EUR", "-10.00"), ("Expenses", "EUR", "10.00")]
    assert data["account"] == [{"commodity": "EUR", "total": "10.00"}]
    assert data["transactions"] == 1
    every = totals(rig)
    assert roots(every) == [("Assets", "EUR", "-20.00"), ("Expenses", "EUR", "20.00")]
    assert every["transactions"] == 2


OFF = [{"commodity": "EUR", "residual": "0.10", "tolerance": "0.005"}]


def test_the_unbalanced_count_is_of_the_selected_transactions(tmp_path: Path) -> None:
    """SQ3: the totals' `unbalanced` counts the selected transactions the mirror marks (Beancount's verdict); with the
    `unbalanced` filter it equals `transactions`."""
    rig = Rig(
        tmp_path,
        [
            T("2026-01-01", "A", "fine", (P("Expenses:Food", "1.00"), P("Assets:Bank", "-1.00"))),
            T("2026-01-02", "B", "off", (P("Expenses:Food", "1.10"), P("Assets:Bank", "-1.00")), unbalanced=OFF),
            T("2026-02-02", "C", "off", (P("Expenses:Fees", "2.10"), P("Assets:Bank", "-2.00")), unbalanced=OFF),
        ],
    )
    assert (totals(rig)["transactions"], totals(rig)["unbalanced"]) == (3, 2)
    assert (
        totals(rig, account="Expenses:Food")["transactions"],
        totals(rig, account="Expenses:Food")["unbalanced"],
    ) == (2, 1)
    assert totals(rig, date_from="2026-02-01")["unbalanced"] == 1
    assert totals(rig, payee_contains="A")["unbalanced"] == 0
    only = totals(rig, unbalanced="true")
    assert (only["transactions"], only["unbalanced"]) == (2, 2)
    assert roots(only) == [("Assets", "EUR", "-3.00"), ("Expenses", "EUR", "3.20")]
