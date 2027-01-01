"""The `txn.batch` producer, part 2 (`ledger.core.txn_batch` with `ledger.core.postings`; A-transactions TS3; S1010):
posting edits by `source_posting_index` (account, units, commodity, cost, price, add, remove), spliced into the
entry's whole-span `Replace` (ADR-0009 and its amendment), Q4's `@@` rule (the total stays as written), the written
scale kept, and the plugin rule's posting comparison.

Every expectation comes from Beancount: the exact text Beancount's parser reads (its own parse of the new text, never
the producer's), Beancount's own loader on a written copy for the errors an edit adds (`oracle_new_errors`), and the
mirror's rows for the targets (`tests/ledger/lookup.py`). Plans go through `contract.prepare`.
"""

from __future__ import annotations

import datetime
import shutil
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from beancount import loader
from beancount.core import data
from beancount.core.number import MISSING
from beancount.parser import parser

from ledger_engine.kernel import booked as bk
from ledger_engine.ledger import contract
from ledger_engine.ledger.core import entry_keys, postings, targets, txn_batch
from ledger_engine.ledger.core import entry_text as et
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.policy import DESKTOP
from tests.ledger.contract_support import (
    CORPUS,
    LOAD_CASES,
    SUFFIXES,
    baseline,
    forget_plugins,
    oracle_new_errors,
    strip_entries,
)
from tests.ledger.lookup import mirror_of
from tests.ledger.txn_batch_support import Ledger, edit, refusal

pytestmark = [
    pytest.mark.inv("INV-01"),
    pytest.mark.inv("INV-02"),
    pytest.mark.inv("INV-03"),
    pytest.mark.inv("INV-22"),
]

HEAD = (
    'option "operating_currency" "USD"\n'
    'option "booking_method" "FIFO"\n'
    "2024-01-01 open Assets:Cash USD\n"
    "2024-01-01 open Expenses:Food USD\n"
    "2024-01-01 open Liabilities:Card USD\n"
    "2024-01-01 open Assets:Broker\n"
    "2024-01-01 open Equity:Opening\n"
    "2024-01-01 open Income:Gains\n"
    "\n"
)
LUNCH = (
    '2024-01-05 * "Shop"   "lunch" #food ; paid cash\n'
    '  memo: "x"\n'
    "  ; a comment line\n"
    "  Expenses:Food    10.50 USD ; inline\n"
    "    pm:   2024-01-01 ; odd spacing\n"
    "  ; after the first posting\n"
    "  Assets:Cash  -10.50 USD\n"
)
DINNER = '2024-01-06 * "dinner"\n  Expenses:Food  20 USD\n  Liabilities:Card\n'
FX = '2024-01-08 * "fx"\n  ! Assets:Broker  5 EUR @ 1.10 USD\n  Assets:Cash\n'
BUYV = '2024-01-10 * "buyv"\n  Assets:Broker  10 VTI {200.00 USD, 2024-01-10, "first"}\n  Assets:Cash  -2000.00 USD\n'
BRING = (
    '2024-01-11 * "bring" #starting-holdings\n'
    '  Assets:Broker  10 VTI {{1000.00 USD, 2024-01-11, "valued at statement"}} ; from the statement\n'
    "    note: 1\n"
    "  Equity:Opening  -1000.00 USD\n"
)
SALE = (
    '2024-02-01 * "sell"\n'
    "  Assets:Broker  -10 VTI {} @@ 2300.00 USD ; sold\n"
    '    pm: "keep"\n'
    "  Assets:Cash   2300.00 USD\n"
    "  Income:Gains\n"
)
MAIN = HEAD + "\n".join([LUNCH, DINNER, FX, BUYV, BRING, SALE])


def make(tmp_path: Path, text: str = MAIN) -> Ledger:
    return Ledger.make(tmp_path, {"main.beancount": text})


def posting(lg_text: str, narration: str, index: int) -> Any:
    entries, errors, _ = parser.parse_string(lg_text)
    assert not errors, errors
    t = next(e for e in entries if isinstance(e, data.Transaction) and e.narration == narration)
    return t.postings[index]


def exact(a: object, b: Decimal) -> bool:
    return isinstance(a, Decimal) and a.as_tuple() == b.as_tuple()


# ---- each field, spliced alone ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("who", "op", "old", "new"),
    [
        ("lunch", {"index": 1, "account": "Liabilities:Card"}, "  Assets:Cash  -10.50", "  Liabilities:Card  -10.50"),
        ("lunch", {"index": 0, "units": "10.500"}, "    10.50 USD ; inline", "    10.500 USD ; inline"),
        ("fx", {"index": 0, "commodity": "GBP"}, "5 EUR @ 1.10 USD", "5 GBP @ 1.10 USD"),
        ("fx", {"index": 0, "units": "6"}, "5 EUR @ 1.10 USD", "6 EUR @ 1.10 USD"),
        ("fx", {"index": 0, "price": {"form": "@@", "number": "5.50", "currency": "USD"}}, "@ 1.10 USD", "@@ 5.50 USD"),
        ("fx", {"index": 0, "price": None}, "5 EUR @ 1.10 USD\n", "5 EUR\n"),
        (
            "dinner",
            {"index": 0, "price": {"form": "@", "number": "1", "currency": "USD"}},
            "20 USD\n",
            "20 USD @ 1 USD\n",
        ),
        (
            "buyv",
            {"index": 0, "cost": {"form": "{}", "per": "201.50", "currency": "USD"}},
            '{200.00 USD, 2024-01-10, "first"}',
            "{201.50 USD}",
        ),
        (
            "buyv",
            {"index": 0, "cost": {"form": "{}", "per": "200", "total": "5", "currency": "USD", "date": "2024-01-09"}},
            '{200.00 USD, 2024-01-10, "first"}',
            "{200 # 5 USD, 2024-01-09}",
        ),
        (
            "buyv",
            {"index": 0, "cost": {"form": "{}", "total": "2000.00", "currency": "USD", "label": 'a "q" \\ b'}},
            '{200.00 USD, 2024-01-10, "first"}',
            '{# 2000.00 USD, "a \\"q\\" \\\\ b"}',
        ),
        (
            "buyv",
            {"index": 0, "cost": {"form": "{{}}", "total": "2000.10", "currency": "USD", "date": "2024-01-10"}},
            '{200.00 USD, 2024-01-10, "first"}',
            "{{2000.10 USD, 2024-01-10}}",
        ),
        ("buyv", {"index": 0, "cost": None}, ' {200.00 USD, 2024-01-10, "first"}\n', "\n"),
        (
            "sell",
            {"index": 0, "cost": {"form": "{}", "date": "2024-01-10"}},
            "-10 VTI {} @@",
            "-10 VTI {2024-01-10} @@",
        ),
        ("sell", {"index": 0, "cost": {"form": "{}", "label": "first"}}, "-10 VTI {} @@", '-10 VTI {"first"} @@'),
        ("sell", {"index": 2, "account": "Income:Gains:Other"}, "  Income:Gains\n", "  Income:Gains:Other\n"),
    ],
)
def test_each_posting_field_changes_only_its_own_characters(
    tmp_path: Path, who: str, op: dict[str, Any], old: str, new: str
) -> None:
    lg = make(tmp_path)
    assert MAIN.count(old) == 1
    assert lg.after(edit(lg, who, postings=[op])) == MAIN.replace(old, new)


def test_a_units_edit_keeps_the_written_scale_and_trailing_zeros(tmp_path: Path) -> None:
    lg = make(tmp_path)
    new = lg.after(edit(lg, "lunch", postings=[{"index": 0, "units": "12.500"}, {"index": 1, "units": "-12.500"}]))
    assert exact(posting(new, "lunch", 0).units.number, Decimal("12.500"))
    assert exact(posting(new, "lunch", 1).units.number, Decimal("-12.500"))
    assert "    pm:   2024-01-01 ; odd spacing\n  ; after the first posting\n" in new


def test_q4_a_units_edit_keeps_a_total_price_as_written(tmp_path: Path) -> None:
    """Q4 (owner: "Keep the total (Recommended)"): `-10 VTI {} @@ 2300.00 USD` with units -5 keeps `@@ 2300.00 USD`;
    Beancount itself then reads 460 per unit (its parser divides the total by the units)."""
    lg = make(tmp_path)
    new = lg.after(edit(lg, "sell", postings=[{"index": 0, "units": "-5"}]))
    assert new == MAIN.replace("-10 VTI {} @@ 2300.00 USD ; sold", "-5 VTI {} @@ 2300.00 USD ; sold")
    price = posting(new, "sell", 0).price
    assert price is not None
    assert price.number == Decimal("460")
    assert price.currency == "USD"


def test_a_units_edit_keeps_a_per_unit_price_as_written(tmp_path: Path) -> None:
    lg = make(tmp_path)
    new = lg.after(edit(lg, "fx", postings=[{"index": 0, "units": "7.25"}]))
    price = posting(new, "fx", 0).price
    assert price is not None
    assert exact(price.number, Decimal("1.10"))


def test_an_expression_stays_when_only_the_commodity_changes_and_goes_when_the_units_do(tmp_path: Path) -> None:
    text = MAIN.replace("  Expenses:Food  20 USD\n", "  Expenses:Food  (41/2) USD\n")
    lg = make(tmp_path, text)
    assert lg.after(edit(lg, "dinner", postings=[{"index": 0, "commodity": "EUR"}])) == text.replace(
        "(41/2) USD", "(41/2) EUR"
    )
    assert lg.after(edit(lg, "dinner", postings=[{"index": 0, "units": "20.50"}])) == text.replace(
        "(41/2) USD", "20.50 USD"
    )
    refusal(lg.produce(edit(lg, "dinner", postings=[{"index": 0, "units": "20.5"}])), se.Reason.NOTHING_TO_CHANGE)


def test_the_same_values_asked_are_no_change(tmp_path: Path) -> None:
    text = MAIN.replace("  Expenses:Food  20 USD\n", "  Expenses:Food  (41/2) USD\n")
    lg = make(tmp_path, text)
    same = [
        {"index": 0, "units": "20.5", "commodity": "USD", "account": "Expenses:Food"},
        {"index": 1, "units": None},
    ]
    refusal(lg.produce(edit(lg, "dinner", postings=same)), se.Reason.NOTHING_TO_CHANGE)
    fx = [{"index": 0, "price": {"form": "@", "number": "1.10", "currency": "USD"}}]
    refusal(lg.produce(edit(lg, "fx", postings=fx)), se.Reason.NOTHING_TO_CHANGE)
    cost = [
        {"index": 0, "cost": {"form": "{}", "per": "200.00", "currency": "USD", "date": "2024-01-10", "label": "first"}}
    ]
    refusal(lg.produce(edit(lg, "buyv", postings=cost)), se.Reason.NOTHING_TO_CHANGE)


def test_a_number_at_another_scale_is_another_value(tmp_path: Path) -> None:
    lg = make(tmp_path)
    cost = [
        {"index": 0, "cost": {"form": "{}", "per": "200.0", "currency": "USD", "date": "2024-01-10", "label": "first"}}
    ]
    assert lg.after(edit(lg, "buyv", postings=cost)) == MAIN.replace(
        '{200.00 USD, 2024-01-10, "first"}', '{200.0 USD, 2024-01-10, "first"}'
    )


def test_a_posting_flag_and_metadata_stay_byte_for_byte(tmp_path: Path) -> None:
    lg = make(tmp_path)
    new = lg.after(edit(lg, "fx", postings=[{"index": 0, "account": "Assets:Cash", "units": "5.0"}]))
    assert new == MAIN.replace("  ! Assets:Broker  5 EUR @ 1.10 USD\n", "  ! Assets:Cash  5.0 EUR @ 1.10 USD\n")
    assert posting(new, "fx", 0).flag == "!"
    new = lg.after(edit(lg, "sell", postings=[{"index": 0, "units": "-4"}]))
    assert '  Assets:Broker  -4 VTI {} @@ 2300.00 USD ; sold\n    pm: "keep"\n' in new
    assert posting(new, "sell", 0).meta["pm"] == "keep"


# ---- elided amounts -----------------------------------------------------------------------------------------------


def test_a_number_is_written_on_a_posting_whose_amount_was_left_out(tmp_path: Path) -> None:
    lg = make(tmp_path)
    op = {"index": 1, "units": "-20", "commodity": "USD"}
    assert lg.after(edit(lg, "dinner", postings=[op])) == MAIN.replace(
        "  Liabilities:Card\n", "  Liabilities:Card  -20 USD\n"
    )


def test_a_number_goes_before_a_written_currency_whose_number_was_left_out(tmp_path: Path) -> None:
    text = MAIN.replace("  Liabilities:Card\n", "  Liabilities:Card  USD\n")
    lg = make(tmp_path, text)
    assert lg.after(edit(lg, "dinner", postings=[{"index": 1, "units": "-20"}])) == text.replace(
        "Card  USD\n", "Card  -20 USD\n"
    )


def test_units_and_commodity_null_leave_the_amount_out(tmp_path: Path) -> None:
    lg = make(tmp_path)
    new = lg.after(edit(lg, "lunch", postings=[{"index": 1, "units": None, "commodity": None}]))
    assert new == MAIN.replace("  Assets:Cash  -10.50 USD\n", "  Assets:Cash\n")
    assert posting(new, "lunch", 1).units is MISSING


def test_units_null_leaves_the_number_out_and_keeps_the_commodity(tmp_path: Path) -> None:
    """Beancount's two parts of an amount, each left out on its own: `Assets:Cash  USD` is filled in USD."""
    lg = make(tmp_path)
    new = lg.after(edit(lg, "lunch", postings=[{"index": 1, "units": None}]))
    assert new == MAIN.replace("  Assets:Cash  -10.50 USD\n", "  Assets:Cash  USD\n")
    units = posting(new, "lunch", 1).units
    assert units.number is MISSING
    assert units.currency == "USD"


def test_a_commodity_alone_is_written_on_a_posting_with_no_amount(tmp_path: Path) -> None:
    lg = make(tmp_path)
    assert lg.after(edit(lg, "dinner", postings=[{"index": 1, "commodity": "USD"}])) == MAIN.replace(
        "  Liabilities:Card\n", "  Liabilities:Card  USD\n"
    )


@pytest.mark.parametrize(
    ("who", "op"),
    [
        ("sell", {"index": 0, "units": None}),  # a total price on a posting with no units: Beancount's parser error
        ("sell", {"index": 0, "units": None, "commodity": None}),
    ],
)
def test_an_amount_left_out_that_beancount_cannot_read_as_asked_is_refused(
    tmp_path: Path, who: str, op: dict[str, Any]
) -> None:
    lg = make(tmp_path)
    refusal(lg.produce(edit(lg, who, postings=[op])), se.Reason.UNITS_LEFT_OUT)  # S1079: its own reason


# ---- add and remove -----------------------------------------------------------------------------------------------


def test_an_added_posting_goes_after_the_last_posting_and_its_metadata(tmp_path: Path) -> None:
    lg = make(tmp_path)
    new = lg.after(
        edit(
            lg,
            "sell",
            postings=[
                {"add": {"account": "Expenses:Food", "units": "1.00", "commodity": "USD"}},
                {
                    "add": {
                        "account": "Assets:Broker",
                        "units": "1",
                        "commodity": "VTI",
                        "cost": {"form": "{{}}", "total": "200", "currency": "USD"},
                        "price": {"form": "@", "number": "230", "currency": "USD"},
                    }
                },
            ],
        )
    )
    assert new == MAIN.replace(
        "  Income:Gains\n",
        "  Income:Gains\n  Expenses:Food  1.00 USD\n  Assets:Broker  1 VTI {{200 USD}} @ 230 USD\n",
    )


def test_an_added_posting_with_its_amount_left_out(tmp_path: Path) -> None:
    lg = make(tmp_path)
    new = lg.after(
        edit(lg, "lunch", postings=[{"index": 1, "units": "-10.00"}, {"add": {"account": "Liabilities:Card"}}])
    )
    assert new == MAIN.replace("  Assets:Cash  -10.50 USD\n", "  Assets:Cash  -10.00 USD\n  Liabilities:Card\n")
    assert posting(new, "lunch", 2).units is MISSING


def test_an_added_posting_takes_the_first_postings_indent(tmp_path: Path) -> None:
    text = MAIN.replace(
        "  Expenses:Food  20 USD\n  Liabilities:Card\n", "\tExpenses:Food  20 USD\n\tLiabilities:Card\n"
    )
    lg = make(tmp_path, text)
    new = lg.after(edit(lg, "dinner", postings=[{"add": {"account": "Assets:Cash", "units": "0", "commodity": "USD"}}]))
    assert "\tLiabilities:Card\n\tAssets:Cash  0 USD\n" in new


def test_a_removed_posting_takes_its_metadata_lines_and_leaves_the_comment_after_it(tmp_path: Path) -> None:
    lg = make(tmp_path)
    new = lg.after(edit(lg, "lunch", postings=[{"remove": 0}, {"add": {"account": "Expenses:Food"}}]))
    assert new == MAIN.replace(
        "  Expenses:Food    10.50 USD ; inline\n    pm:   2024-01-01 ; odd spacing\n", ""
    ).replace("  Assets:Cash  -10.50 USD\n", "  Assets:Cash  -10.50 USD\n  Expenses:Food\n")


def test_indexes_name_the_base_postings_across_composed_edits(tmp_path: Path) -> None:
    lg = make(tmp_path)
    target = lg.target("sell")
    new = lg.after(
        {"target": target, "postings": [{"remove": 0}]},
        {"target": target, "postings": [{"index": 1, "units": "2300"}, {"index": 1, "account": "Liabilities:Card"}]},
        {"target": target, "postings": [{"index": 2, "account": "Income:Gains:Other"}]},
    )
    assert new == MAIN.replace(
        SALE.removeprefix('2024-02-01 * "sell"\n'),
        "  Liabilities:Card   2300 USD\n  Income:Gains:Other\n",
    )


def test_investments_correct_cost_drops_the_label_and_rewrites_a_sales_lot_spec(tmp_path: Path) -> None:
    """I-investments [RR-T18]: the lot posting's total corrected, its date kept, its label dropped; the Equity amount
    corrected; a later sale's lot spec rewritten to the lot's date ([RR-T1]: a `txn.batch` plan, no producer of its
    own)."""
    text = MAIN.replace("-10 VTI {} @@", '-10 VTI {"valued at statement"} @@').replace(BUYV + "\n", "")
    lg = make(tmp_path, text)
    new = lg.after(
        edit(
            lg,
            "bring",
            postings=[
                {"index": 0, "cost": {"form": "{{}}", "total": "1046.10", "currency": "USD", "date": "2024-01-11"}},
                {"index": 1, "units": "-1046.10"},
            ],
        ),
        edit(lg, "sell", postings=[{"index": 0, "cost": {"form": "{}", "date": "2024-01-11"}}]),
    )
    assert new == text.replace(
        '{{1000.00 USD, 2024-01-11, "valued at statement"}} ; from the statement',
        "{{1046.10 USD, 2024-01-11}} ; from the statement",
    ).replace("Equity:Opening  -1000.00 USD", "Equity:Opening  -1046.10 USD").replace(
        '{"valued at statement"} @@', "{2024-01-11} @@"
    )
    (tmp_path / "check.beancount").write_text(new)
    entries, errors, _ = loader.load_file(str(tmp_path / "check.beancount"))
    assert not errors, errors
    sale = next(e for e in entries if isinstance(e, data.Transaction) and e.narration == "sell")
    cost: Any = sale.postings[0].cost
    assert cost is not None
    assert cost.number == Decimal("104.61")  # Beancount's booking found the corrected lot
    forget_plugins(lg.folder)


def test_pair_line_sets_the_other_postings_account(tmp_path: Path) -> None:
    lg = make(tmp_path)
    new = lg.after(edit(lg, "dinner", postings=[{"index": 1, "account": "Assets:Cash"}]))
    assert new == MAIN.replace("  Liabilities:Card\n", "  Assets:Cash\n", 1)


def test_crlf_and_no_final_newline_are_kept(tmp_path: Path) -> None:
    for final in (True, False):
        folder = tmp_path / str(final)
        folder.mkdir()
        text = MAIN.replace("\n", "\r\n")
        text = text if final else text.removesuffix("\r\n")
        lg = Ledger.make(folder, {"main.beancount": text.encode()})
        new = lg.after(
            edit(
                lg,
                "sell",
                postings=[
                    {"index": 0, "units": "-5", "cost": {"form": "{}", "date": "2024-01-10"}},
                    {"remove": 2},
                    {"add": {"account": "Income:Gains", "units": "-850.00", "commodity": "USD"}},
                    {"index": 1, "units": "1150.00"},
                ],
            )
        )
        want = MAIN.replace(
            SALE.removeprefix('2024-02-01 * "sell"\n'),
            '  Assets:Broker  -5 VTI {2024-01-10} @@ 2300.00 USD ; sold\n    pm: "keep"\n'
            "  Assets:Cash   1150.00 USD\n  Income:Gains  -850.00 USD\n",
        ).replace("\n", "\r\n")
        assert new == (want if final else want.removesuffix("\r\n"))


def test_inside_a_pushtag_region_a_posting_is_edited_and_the_pushed_tag_stays_unwritten(tmp_path: Path) -> None:
    text = "pushtag #trip\n" + MAIN + "poptag #trip\n"
    lg = make(tmp_path, text)
    assert lg.after(edit(lg, "dinner", postings=[{"index": 0, "units": "21"}])) == text.replace(
        "Expenses:Food  20 USD", "Expenses:Food  21 USD"
    )


# ---- an edit that does not balance: Beancount's error, listed ------------------------------------------------------


def test_an_edit_that_unbalances_the_transaction_is_planned_and_beancounts_error_is_listed(tmp_path: Path) -> None:
    """ADR-0067: accounting advises. The plan changes only the asked number; the contract lists exactly the errors
    Beancount's own loader reports anew on the written copy, a "does not balance" among them; no other leg moves."""
    lg = make(tmp_path)
    made = lg.produce(edit(lg, "lunch", postings=[{"index": 0, "units": "11.00"}]))
    assert not isinstance(made, se.Refusal), made
    out = contract.prepare(lg.files, made, lg.root, baseline(lg.root), DESKTOP)
    assert isinstance(out, contract.Prepared), out
    files = {f.path: f.text for f in out.files}
    assert files[lg.root] == MAIN.replace("    10.50 USD ; inline", "    11.00 USD ; inline")
    new = strip_entries(out.new_errors)
    assert new == oracle_new_errors(lg.folder, tmp_path / "errors", files)
    assert sum(new.values()) == 1
    assert any("does not balance" in e.message for e in out.new_errors)


# ---- refusals ------------------------------------------------------------------------------------------------------

BAD: list[tuple[str, Any]] = [
    ("not a list", {"index": 0}),
    ("an empty list", []),
    ("an item that is not an object", ["x"]),
    ("an index that is text", [{"index": "0", "account": "Assets:Cash"}]),
    ("an index that is a bool", [{"index": True, "account": "Assets:Cash"}]),
    ("a negative index", [{"index": -1, "account": "Assets:Cash"}]),
    ("an index with no field", [{"index": 0}]),
    ("an unknown field", [{"index": 0, "amount": "1"}]),
    ("index and remove together", [{"index": 0, "remove": 0}]),
    ("a remove that is not an index", [{"remove": "0"}]),
    ("an add that is not an object", [{"add": "Assets:Cash"}]),
    ("an add with no account", [{"add": {"units": "1", "commodity": "USD"}}]),
    ("an add with an unknown key", [{"add": {"account": "Assets:Cash", "memo": "x"}}]),
    ("units in exponent notation", [{"index": 0, "units": "1E+2"}]),
    ("units with a thousands comma", [{"index": 0, "units": "1,000"}]),
    ("units of minus zero", [{"index": 0, "units": "-0.00"}]),
    ("units as a JSON number", [{"index": 0, "units": 10}]),
    ("units with too many digits", [{"index": 0, "units": "1" * 65}]),
    ("a commodity Beancount does not read", [{"index": 0, "commodity": "usd"}]),
    ("an account that is not one", [{"index": 0, "account": "food"}]),
    ("an account under an unknown root", [{"index": 0, "account": "Foo:Bar"}]),
    ("an account null", [{"index": 0, "account": None}]),
    ("a cost of another form", [{"index": 0, "cost": {"form": "{x}"}}]),
    ("a cost with an unknown key", [{"index": 0, "cost": {"form": "{}", "merge": True}}]),
    (
        "a total cost with a per-unit number",
        [{"index": 0, "cost": {"form": "{{}}", "per": "1", "total": "2", "currency": "USD"}}],
    ),
    ("a cost date that is not a date", [{"index": 0, "cost": {"form": "{}", "date": "2024-13-01"}}]),
    ("a cost label with a control", [{"index": 0, "cost": {"form": "{}", "label": "a\x07"}}]),
    ("a cost number that is not plain", [{"index": 0, "cost": {"form": "{}", "per": "1e2", "currency": "USD"}}]),
    ("a cost currency Beancount does not read", [{"index": 0, "cost": {"form": "{}", "per": "1", "currency": "u"}}]),
    ("a price of another form", [{"index": 0, "price": {"form": "@@@", "number": "1", "currency": "USD"}}]),
    ("a price with no number", [{"index": 0, "price": {"form": "@", "currency": "USD"}}]),
    ("a price with no currency", [{"index": 0, "price": {"form": "@", "number": "1"}}]),
    # a negative price: refused with its own reason since S1079 (`test_refusal_reasons.py`)
    ("an index past the last posting", [{"index": 2, "account": "Assets:Cash"}]),
    ("a remove past the last posting", [{"remove": 5}]),
    ("a posting removed twice", [{"remove": 0}, {"remove": 0}]),
    ("a removed posting edited", [{"remove": 0}, {"index": 0, "units": "1"}]),
    ("every posting removed", [{"remove": 0}, {"remove": 1}]),
]


@pytest.mark.parametrize(("why", "postings"), BAD, ids=[b[0] for b in BAD])
def test_a_posting_edit_that_is_not_one_is_refused_and_nothing_planned(tmp_path: Path, why: str, postings: Any) -> None:
    lg = make(tmp_path)
    refusal(lg.produce(edit(lg, "dinner", postings=postings)), se.Reason.BAD_REQUEST)


def test_a_posting_removed_in_one_edit_cannot_be_edited_in_a_later_one(tmp_path: Path) -> None:
    lg = make(tmp_path)
    target = lg.target("dinner")
    made = lg.produce(
        {"target": target, "postings": [{"remove": 1}]}, {"target": target, "postings": [{"index": 1, "units": "1"}]}
    )
    refusal(made, se.Reason.BAD_REQUEST)


def test_a_posting_token_the_splice_does_not_place_is_refused_first(tmp_path: Path) -> None:
    """A one-letter commodity Beancount's lexer reads as `CAPITAL` is outside the posting grammar the splice reads:
    a change of that posting is refused, never spliced at a guess; another posting of the entry is still edited."""
    text = MAIN.replace("  Expenses:Food  20 USD\n", "  Expenses:Food  20 V\n")
    lg = make(tmp_path, text)
    made = lg.produce(edit(lg, "dinner", postings=[{"index": 0, "units": "21"}]))
    assert refusal(made, se.Reason.NOT_EDITABLE).detail.endswith(postings.POSTING_LINE)
    assert lg.after(edit(lg, "dinner", postings=[{"index": 1, "account": "Assets:Cash"}])) == text.replace(
        "  Liabilities:Card\n", "  Assets:Cash\n"
    )


# ---- plugins: the loaded postings must be the written ones ---------------------------------------------------------

PLUGIN_SPLIT = """from beancount.core import data
from beancount.core.amount import Amount
from decimal import Decimal
__plugins__ = ["split"]
def split(entries, options):
    out = []
    for e in entries:
        if isinstance(e, data.Transaction) and e.narration == "dinner":
            p = e.postings[0]
            half = p._replace(units=Amount(Decimal("10"), "USD"))
            e = e._replace(postings=[half, half] + list(e.postings[1:]))
        out.append(e)
    return out, []
"""
"""A plugin that splits the dinner's first posting into two halves keeping its metadata (both take its index): the
user sees two postings of 10 where the file holds one of 20."""
PLUGIN_LEG = """from beancount.core import data
from beancount.core.amount import Amount
from decimal import Decimal
__plugins__ = ["leg"]
def leg(entries, options):
    out = []
    for e in entries:
        if isinstance(e, data.Transaction) and e.narration == "dinner":
            extra = data.Posting("Expenses:Food", Amount(Decimal("0"), "USD"), None, None, None, None)
            e = e._replace(postings=list(e.postings) + [extra])
        out.append(e)
    return out, []
"""
"""A plugin that adds a posting with no metadata (no written index)."""
PLUGIN_ACCOUNT = """from beancount.core import data
__plugins__ = ["acct"]
def acct(entries, options):
    out = []
    for e in entries:
        if isinstance(e, data.Transaction) and e.narration == "dinner":
            e = e._replace(postings=[e.postings[0]._replace(account="Expenses:Food:Sub")] + list(e.postings[1:]))
        out.append(e)
    return out, []
"""


def with_plugin(tmp_path: Path, name: str, source: str) -> Ledger:
    head = 'option "insert_pythonpath" "TRUE"\n' + f'plugin "{name}"\n'
    text = head + MAIN.replace("2024-01-01 open Expenses:Food USD\n", "2024-01-01 open Expenses:Food\n")
    lg = Ledger.make(tmp_path, {"main.beancount": text, f"{name}.py": source})
    lg.files = {p: b for p, b in lg.files.items() if p.endswith(".beancount")}
    return lg


PLUGIN_DROP = """from beancount.core import data
__plugins__ = ["drop"]
def drop(entries, options):
    out = []
    for e in entries:
        if isinstance(e, data.Transaction) and e.narration == "dinner":
            e = e._replace(postings=list(e.postings[:1]))
        out.append(e)
    return out, []
"""
"""A plugin that drops the dinner's second posting."""
PLUGIN_COMMODITY = """from beancount.core import data, amount
__plugins__ = ["cur"]
def cur(entries, options):
    out = []
    for e in entries:
        if isinstance(e, data.Transaction) and e.narration == "dinner":
            p = e.postings[0]
            e = e._replace(postings=[p._replace(units=amount.Amount(p.units.number, "EUR"))] + e.postings[1:])
        out.append(e)
    return out, []
"""
"""A plugin that changes the dinner's first posting's commodity (the verifier's F1)."""
PLUGIN_NUMBER = (
    PLUGIN_COMMODITY.replace(
        'amount.Amount(p.units.number, "EUR")', "amount.Amount(p.units.number * 2, p.units.currency)"
    )
    .replace('"cur"', '"num"')
    .replace("def cur", "def num")
)
"""A plugin that doubles the dinner's first posting's number (the verifier's F1)."""


@pytest.mark.parametrize(
    ("name", "source"),
    [
        ("split", PLUGIN_SPLIT),
        ("leg", PLUGIN_LEG),
        ("acct", PLUGIN_ACCOUNT),
        ("drop", PLUGIN_DROP),
        ("cur", PLUGIN_COMMODITY),
        ("num", PLUGIN_NUMBER),
    ],
)
def test_a_posting_edit_on_a_transaction_whose_postings_a_plugin_changes_is_refused(
    tmp_path: Path, name: str, source: str
) -> None:
    """B.2.4 "As built (S0330)": TS3 adds the postings to the plugin rule. The user sees the loaded postings; an edit
    of the written ones would not be what they see, so it is refused (why: plugin). A header edit still plans as in
    TS2 (its postings untouched)."""
    lg = with_plugin(tmp_path, name, source)
    made = lg.produce(edit(lg, "dinner", postings=[{"index": 1, "account": "Assets:Cash"}]))
    refused = refusal(made, se.Reason.NOT_EDITABLE)
    assert "plugin" in refused.detail
    assert not isinstance(lg.produce(edit(lg, "dinner", narration="supper")), se.Refusal)


def test_a_sale_booked_from_two_lots_is_still_its_written_posting(tmp_path: Path) -> None:
    """Booking splits a reduction over two lots into two rows with one written index whose units sum to the written
    number: that is Beancount's booking, not a plugin, and the posting stays editable."""
    text = (
        MAIN.replace(
            BUYV,
            BUYV + '\n2024-01-12 * "buyv2"\n  Assets:Broker  5 VTI {210.00 USD}\n  Assets:Cash  -1050.00 USD\n',
        )
        .replace("-10 VTI {} @@ 2300.00 USD", "-12 VTI {} @@ 2760.00 USD")
        .replace("Assets:Cash   2300.00 USD", "Assets:Cash   2760.00 USD")
    )
    lg = make(tmp_path, text)
    m = lg.mirror()
    rows = [r for r in m.rows if r["transaction_narration"] == "sell" and r["source_posting_index"] == 0]
    assert len(rows) >= 2  # the sale booked from two lots (the first is FIFO's)
    new = lg.after(edit(lg, "sell", postings=[{"index": 0, "cost": {"form": "{}", "date": "2024-01-10"}}]))
    assert "-12 VTI {2024-01-10} @@ 2760.00 USD" in new


# ---- the plan's shape -----------------------------------------------------------------------------------------------


def test_every_posting_plan_is_whole_entry_edits(tmp_path: Path) -> None:
    lg = make(tmp_path)
    made = lg.produce(
        edit(
            lg, "sell", postings=[{"remove": 1}, {"add": {"account": "Assets:Cash", "units": "1", "commodity": "USD"}}]
        ),
        edit(lg, "fx", postings=[{"index": 0, "price": None}]),
    )
    assert not isinstance(made, se.Refusal), made
    assert txn_batch.whole_entry_only(se.Snapshot(lg.files), made.plan) is None
    assert all(isinstance(e, se.Replace) for e in made.plan.edits)
    assert len(made.plan.edits) == 2


def test_the_intended_entry_is_the_one_beancount_reads_from_the_file(tmp_path: Path) -> None:
    """The intent's new key is the key of the file's own parse of the new text (the contract's step 2), for a `@@`
    units edit whose per-unit price only Beancount computes."""
    lg = make(tmp_path)
    out = lg.prepare(edit(lg, "sell", postings=[{"index": 0, "units": "-3"}]))
    assert out.files
    entries = parser.parse_string(out.files[0].text, lg.root)[0]
    sale = next(e for e in entries if isinstance(e, data.Transaction) and e.narration == "sell")
    assert sale.postings[0].price is not None
    assert sale.postings[0].price.number == Decimal("2300.00") / Decimal("3")
    assert sale.date == datetime.date(2024, 2, 1)
    assert Counter(type(e).__name__ for e in entries)["Transaction"] == 6


# ---- the D1 write corpus ------------------------------------------------------------------------------------------


def corpus_posting_case(case: str, tmp_path: Path) -> str:
    """Each case's first written transaction with a written number: that posting's number written at one more
    decimal place (the same value, another key: Beancount reads the scale), checked against Beancount's parse and
    loader; `none` when the case has no such transaction, `not editable` for one in an `.asc` file (ADR-0059)."""
    case_dir = tmp_path / "case"
    shutil.copytree(CORPUS / case, case_dir, ignore=shutil.ignore_patterns("__pycache__"))
    suffixes = (*SUFFIXES, ".asc")
    current = {str(p): p.read_bytes() for p in sorted(case_dir.rglob("*")) if p.is_file() and p.name.endswith(suffixes)}
    root = str(case_dir / "main.beancount")
    current = {root: current.pop(root), **current}
    found: tuple[str, data.Transaction, int] | None = None
    for path, b in current.items():
        for e in parser.parse_string(b.decode(), path)[0]:
            if found is None and isinstance(e, data.Transaction):
                index = next(
                    (i for i, p in enumerate(e.postings) if isinstance(getattr(p.units, "number", None), Decimal)),
                    None,
                )
                if index is not None:
                    found = (path, e, index)
    forget_plugins(case_dir)
    m = mirror_of(root, {p: b for p, b in current.items() if not p.endswith(".asc")})
    forget_plugins(case_dir)
    if found is None:
        return "none"
    path, written, index = found
    number = getattr(written.postings[index].units, "number", None)
    assert isinstance(number, Decimal)
    text = format(number, "f")
    units = text + ("0" if "." in text else ".0")
    digest = entry_keys.digest(entry_keys.entry_key(written))
    rows = [r for r in m.rows if r["transaction_key_digest"] == digest]
    assert rows, case
    target = {"id": rows[0]["transaction_id"], "content_hash": rows[0]["transaction_content_hash"], "base": digest}
    request = {"edits": [{"target": target, "postings": [{"index": index, "units": units}]}]}
    made = txn_batch.produce(se.Snapshot(current), request, root, m.lookup)
    if path.endswith(".asc"):
        assert refusal(made, se.Reason.NOT_EDITABLE), case
        return "not editable"
    assert not isinstance(made, se.Refusal), (case, made)
    base = baseline(root)
    forget_plugins(case_dir)
    out = contract.prepare(current, made, root, base, DESKTOP)
    forget_plugins(case_dir)
    assert isinstance(out, contract.Prepared), (case, out)
    files = {f.path: f.text for f in out.files}
    assert set(files) == {path}, case
    assert strip_entries(out.new_errors) == oracle_new_errors(case_dir, tmp_path / "errors", files), case
    old_entries = parser.parse_string(current[path].decode(), path)[0]
    new_entries = parser.parse_string(files[path], path)[0]
    old_keys = Counter(entry_keys.entry_key(e) for e in old_entries) - Counter([entry_keys.entry_key(written)])
    rest = Counter(entry_keys.entry_key(e) for e in new_entries) - old_keys
    assert sum(rest.values()) == 1, case
    (edited,) = [e for e in new_entries if entry_keys.entry_key(e) in rest]
    assert isinstance(edited, data.Transaction), case
    got = getattr(edited.postings[index].units, "number", None)
    assert isinstance(got, Decimal), case
    assert got.as_tuple() == Decimal(units).as_tuple(), case
    others = [p._replace(meta=None) for i, p in enumerate(edited.postings) if i != index]
    assert others == [p._replace(meta=None) for i, p in enumerate(written.postings) if i != index], case
    return "edited"


def test_the_d1_corpus_first_postings_are_edited_as_beancount_reads_them(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """Every `load` case of the D1 write corpus (no parametrize: a case cannot be switched off by an empty list); the
    counts are the population recorded in the S1010 journal's Hand-off."""
    failures: list[str] = []
    outcomes: Counter[str] = Counter()
    for case in LOAD_CASES:
        try:
            outcomes[corpus_posting_case(case, tmp_path_factory.mktemp(case))] += 1
        except AssertionError as err:
            failures.append(f"{case}: {err}")
    assert failures == []
    assert len(LOAD_CASES) == 17
    assert outcomes == {"edited": 14, "none": 2, "not editable": 1}


def test_a_crlf_file_with_a_posting_value_over_two_lines_keeps_it(tmp_path: Path) -> None:
    """In a CRLF file a string over two lines holds `\\r\\n` in the file's parse and `\\n` in the entry's own: the
    intended entry keeps the file's (else the contract would refuse a correct plan)."""
    text = MAIN.replace('    pm: "keep"\n', '    pm: "two\n   lines"\n').replace("\n", "\r\n")
    lg = Ledger.make(tmp_path, {"main.beancount": text.encode()})
    new = lg.after(
        edit(lg, "sell", postings=[{"index": 0, "units": "-4"}, {"index": 1, "account": "Liabilities:Card"}])
    )
    assert new == text.replace("-10 VTI {} @@", "-4 VTI {} @@").replace(
        "  Assets:Cash   2300.00 USD", "  Liabilities:Card   2300.00 USD"
    )


# ---- Beancount's own posting grammar, case by case (S2000's retro) -------------------------------------------------


@pytest.mark.parametrize("flag", ["*", "!", "#", "P"])
def test_every_posting_flag_beancount_reads_stays(tmp_path: Path, flag: str) -> None:
    text = MAIN.replace("  Expenses:Food  20 USD\n", f"  {flag} Expenses:Food  20 USD\n")
    lg = make(tmp_path, text)
    new = lg.after(edit(lg, "dinner", postings=[{"index": 0, "units": "21", "account": "Expenses:Food:Out"}]))
    assert new == text.replace(f"  {flag} Expenses:Food  20 USD\n", f"  {flag} Expenses:Food:Out  21 USD\n")
    assert posting(new, "dinner", 0).flag == flag


def test_commodity_null_leaves_the_commodity_out_and_keeps_the_number(tmp_path: Path) -> None:
    lg = make(tmp_path)
    new = lg.after(edit(lg, "lunch", postings=[{"index": 1, "commodity": None}]))
    assert new == MAIN.replace("  Assets:Cash  -10.50 USD\n", "  Assets:Cash  -10.50\n")
    units = posting(new, "lunch", 1).units
    assert exact(units.number, Decimal("-10.50"))


def test_a_number_with_thousands_commas_stays_when_another_part_changes(tmp_path: Path) -> None:
    text = MAIN.replace(
        "  Expenses:Food  20 USD\n  Liabilities:Card\n", "  Expenses:Food  1,020.00 USD\n  Liabilities:Card\n"
    )
    lg = make(tmp_path, text)
    assert lg.after(edit(lg, "dinner", postings=[{"index": 0, "account": "Assets:Cash"}])) == text.replace(
        "  Expenses:Food  1,020.00 USD\n", "  Assets:Cash  1,020.00 USD\n"
    )


def test_a_cost_written_in_another_order_or_with_spaces_stays_when_it_is_not_asked(tmp_path: Path) -> None:
    text = MAIN.replace('{200.00 USD, 2024-01-10, "first"}', '{ "first" ,2024-01-10,  200.00 USD }')
    lg = make(tmp_path, text)
    new = lg.after(edit(lg, "buyv", postings=[{"index": 0, "units": "10.0"}]))
    assert new == text.replace('10 VTI { "first"', '10.0 VTI { "first"')


def test_an_empty_total_cost_and_a_currency_only_cost_are_written_as_asked(tmp_path: Path) -> None:
    lg = make(tmp_path)
    for cost, written in [({"form": "{{}}"}, "{{}}"), ({"form": "{}", "currency": "USD"}, "{USD}")]:
        assert lg.after(edit(lg, "sell", postings=[{"index": 0, "cost": cost}])) == MAIN.replace(
            "-10 VTI {} @@", f"-10 VTI {written} @@"
        )


def test_units_beancount_would_round_are_refused(tmp_path: Path) -> None:
    """Beancount's parser negates a number in its 28-digit context: a negative number of more digits is read rounded,
    so it is never what was asked (INV-02)."""
    lg = make(tmp_path)
    many = "1234567890123456789012345678901.5"
    refusal(lg.produce(edit(lg, "dinner", postings=[{"index": 0, "units": "-" + many}])), se.Reason.BAD_REQUEST)


def test_a_comment_line_between_a_posting_and_its_metadata_goes_with_it(tmp_path: Path) -> None:
    text = MAIN.replace(
        '  Assets:Broker  -10 VTI {} @@ 2300.00 USD ; sold\n    pm: "keep"\n',
        '  Assets:Broker  -10 VTI {} @@ 2300.00 USD ; sold\n    ; why\n    pm: "keep"\n',
    )
    lg = make(tmp_path, text)
    new = lg.after(edit(lg, "sell", postings=[{"remove": 0}]))
    assert new == text.replace('  Assets:Broker  -10 VTI {} @@ 2300.00 USD ; sold\n    ; why\n    pm: "keep"\n', "")


def test_a_second_amount_left_out_is_beancounts_error_listed_never_refused(tmp_path: Path) -> None:
    lg = make(tmp_path)
    made = lg.produce(edit(lg, "dinner", postings=[{"add": {"account": "Assets:Cash"}}]))
    assert not isinstance(made, se.Refusal), made
    out = contract.prepare(lg.files, made, lg.root, baseline(lg.root), DESKTOP)
    assert isinstance(out, contract.Prepared), out
    files = {f.path: f.text for f in out.files}
    assert files[lg.root] == MAIN.replace("  Liabilities:Card\n", "  Liabilities:Card\n  Assets:Cash\n", 1)
    assert strip_entries(out.new_errors) == oracle_new_errors(lg.folder, tmp_path / "errors", files)
    assert out.new_errors


def test_a_negative_number_beancount_reads_at_another_scale_is_refused(tmp_path: Path) -> None:
    """Beancount negates in its 28-digit context: `-1.000…0` with 30 zeros is read as the same value at 27 decimals,
    never as written, so the read-back refuses it (the written scale is part of the number, ADR-0023); a cost's
    per-unit number is read the same way."""
    lg = make(tmp_path)
    long = "-1." + "0" * 30
    refusal(lg.produce(edit(lg, "dinner", postings=[{"index": 0, "units": long}])), se.Reason.BAD_REQUEST)
    cost = {"form": "{}", "per": long, "currency": "USD"}
    refusal(lg.produce(edit(lg, "buyv", postings=[{"index": 0, "cost": cost}])), se.Reason.BAD_REQUEST)


def test_a_posting_account_under_a_root_the_ledger_renamed_is_refused(tmp_path: Path) -> None:
    """The ledger names its income root `Revenue`: `Income:Gains` is not one of its accounts (`grammar.parse_account`
    under the ledger's roots), though the entry's text read alone with Beancount's default roots would take it."""
    text = 'option "name_income" "Revenue"\n' + MAIN.replace("Income:Gains", "Revenue:Gains")
    lg = make(tmp_path, text)
    made = lg.produce(edit(lg, "dinner", postings=[{"index": 1, "account": "Income:Gains"}]))
    refusal(made, se.Reason.BAD_REQUEST)


# ---- the read-back's own must-not-pass cases (`postings.reads_as`, `txn_batch.reads_back`) --------------------------

OLD = (
    '2024-01-01 * "x"\n'
    '  ! Assets:A  10.50 USD {100 USD, 2020-01-01, "l"} @ 1 USD\n'
    "    pm: 1\n"
    "  Assets:B  -5 EUR @@ 3 USD\n"
    "  Assets:C\n"
)


def expects_of(ops: list[postings.Op]) -> list[postings.Expect]:
    read = postings.parse_alone(OLD, "/x.beancount")
    assert read is not None
    t, forms = read
    w = postings.Wanted(len(t.postings))
    assert w.fold(ops) is None
    _, expects = postings.splice(OLD, txn_batch.read_text(OLD).postings, t, forms, w, "  ")
    return expects


def reads(new: str, ops: list[postings.Op]) -> bool:
    read = postings.parse_alone(new, "/x.beancount")
    assert read is not None
    return postings.reads_as(read[0], read[1], expects_of(ops))


U11 = ("10.50 USD {", "11 USD {")  # the asked units of the first posting, written


@pytest.mark.parametrize(
    ("ops", "edits"),
    [
        ([], [("-5 EUR @@ 3 USD", "-5 EUR @@ 4 USD")]),  # an untouched posting changed
        ([], [("  Assets:C\n", "  Assets:C\n  Assets:D  1 USD\n")]),  # a posting more
        ([postings.Change(0, units="11")], [U11, ("! Assets:A", "! Assets:Z")]),  # an account not asked
        ([postings.Change(0, units="11")], [U11, ("  ! Assets:A", "  Assets:A")]),  # its flag dropped
        ([postings.Change(0, units="11")], [U11, ("    pm: 1\n", "")]),  # its metadata dropped
        ([postings.Change(0, units="11")], [("10.50 USD {", "11.0 USD {")]),  # another scale
        ([postings.Change(0, units="11")], [U11, ("{100 USD,", "{101 USD,")]),  # a cost not asked
        ([postings.Change(0, units="11")], [U11, ("@ 1 USD\n", "@ 2 USD\n")]),  # a price not asked
        ([postings.Change(1, units="-6")], [("-5 EUR @@ 3 USD", "-6 EUR @@ 3.0 USD")]),  # Q4: the total as written
        ([postings.Change(0, cost=None)], []),  # a cost asked away, left
        (
            [postings.Change(0, cost=postings.Cost(True, None, "1050", "USD", None, None))],
            [('{100 USD, 2020-01-01, "l"}', "{{1050 USD, 2020-01-01}}")],
        ),  # a cost part not asked
        ([postings.Change(1, price=None)], []),  # a price asked away, left
        (
            [postings.Change(1, price=postings.Price(True, "4", "USD"))],
            [("@@ 3 USD", "@@ 4 EUR")],
        ),  # an asked price's currency
        ([postings.Change(2, account="Assets:D")], [("  Assets:C\n", "  Assets:D  0 USD\n")]),  # a number not asked
        ([postings.Add("Assets:D", "1", "USD", None, None)], [("  Assets:C\n", "  Assets:C\n  Assets:D  1 EUR\n")]),
    ],
)
def test_the_read_back_refuses_a_posting_read_otherwise_than_asked(
    ops: list[postings.Op], edits: list[tuple[str, str]]
) -> None:
    """Must-not-pass: each text is what the splice would write with the asked change and one fault; Beancount's
    reading of it is not the asked posting, so the read-back refuses it (the producer then answers `bad_request`)."""
    text = OLD
    for old, new in edits:
        assert text.count(old) == 1
        text = text.replace(old, new)
    assert reads(text, ops) is False


def test_the_read_back_takes_the_faultless_text() -> None:
    assert reads(OLD.replace(*U11), [postings.Change(0, units="11")]) is True
    assert reads(OLD.replace(' {100 USD, 2020-01-01, "l"}', ""), [postings.Change(0, cost=None)]) is True
    assert reads(OLD.replace(" @@ 3 USD", ""), [postings.Change(1, price=None)]) is True
    assert reads(OLD.replace("-5 EUR @@", "-6 EUR @@"), [postings.Change(1, units="-6")]) is True
    assert reads(OLD + "  Assets:D  1 USD\n", [postings.Add("Assets:D", "1", "USD", None, None)]) is True


def test_the_read_back_refuses_a_head_read_otherwise_than_asked(tmp_path: Path) -> None:
    """With a posting edit the transaction's own fields are compared apart from the postings: a narration the edit
    did not ask is refused."""
    lg = make(tmp_path)
    found = lg.mirror().lookup([bk.Ref(**{k: v for k, v in lg.target("dinner").items() if k != "base"})])
    assert found is not None
    (located,) = [targets.resolve(se.Snapshot(lg.files), lg.target("dinner")["base"], f) for f in found.values()]
    assert isinstance(located, targets.Located)
    w = txn_batch.Wanted.of(located)
    assert w.postings.fold([postings.Change(0, units="21")]) is None
    span = se.locate(se.Snapshot(lg.files), located.target)
    assert isinstance(span, se.Span)
    t = et.span_text(se.Snapshot(lg.files), span)
    made = txn_batch.splice(t, located.entry, w)
    assert txn_batch.reads_back(made.new, t.path, made) is not None  # the faultless text
    assert txn_batch.reads_back(made.new.replace('"dinner"', '"supper"'), t.path, made) is None


@pytest.mark.parametrize(
    ("who", "op"),
    [
        ("bring", {"index": 0, "units": "0"}),  # under {{1000.00 USD}}: Beancount's load raises
        ("sell", {"index": 0, "units": "0.00"}),  # under @@ 2300.00 USD: Beancount reads the price as 0
        ("buyv", {"index": 0, "units": "0", "cost": {"form": "{}", "per": "1", "total": "5", "currency": "USD"}}),
        ("dinner", {"index": 0, "units": "0", "price": {"form": "@@", "number": "5", "currency": "USD"}}),
        (
            "dinner",
            {
                "add": {
                    "account": "Assets:Cash",
                    "units": "0",
                    "commodity": "EUR",
                    "price": {"form": "@@", "number": "5", "currency": "USD"},
                }
            },
        ),  # an added posting (V2-4, N7)
    ],
)
def test_zero_units_under_a_total_are_refused(tmp_path: Path, who: str, op: dict[str, Any]) -> None:
    """F6 (S1010 round 1): a total (`@@`, a cost's `# total` or `{{}}`) cannot be spread over zero units; Beancount
    reads such a `@@` as a price of 0 and raises under a total cost, so the producer refuses it with its reason."""
    lg = make(tmp_path)
    refused = refusal(lg.produce(edit(lg, who, postings=[op])), se.Reason.ZERO_UNDER_TOTAL)  # S1079: its reason
    assert refused.detail == postings.ZERO_UNDER_TOTAL


def test_zero_units_under_a_per_unit_price_or_cost_are_planned(tmp_path: Path) -> None:
    """Near misses (V2-4, N10): zero units under a per-unit price or a per-unit cost are Beancount's to judge."""
    lg = make(tmp_path)
    assert "0 EUR @ 1.10 USD" in lg.after(edit(lg, "fx", postings=[{"index": 0, "units": "0"}]))
    assert '  Assets:Broker  0 VTI {200.00 USD, 2024-01-10, "first"}\n' in lg.after(
        edit(lg, "buyv", postings=[{"index": 0, "units": "0"}])
    )


ZERO_ATAT = '2024-03-03 * "zero fx"\n  Assets:Cash  0 EUR @@ 11.00 USD\n  Liabilities:Card  -11.00 USD\n'


def test_a_zero_already_under_a_total_is_left_to_beancounts_error(tmp_path: Path) -> None:
    """V2-3, V2-4 (N5): the edit did not write the zero, so an edit of the other leg, or of that posting's account
    only, plans (Beancount's balance error stays as it was); a bulk recategorise holding it plans whole."""
    lg = make(tmp_path, MAIN + "\n" + ZERO_ATAT)
    text = MAIN + "\n" + ZERO_ATAT
    assert lg.after(edit(lg, "zero fx", postings=[{"index": 1, "units": "-11.0"}])) == text.replace(
        "-11.00 USD\n", "-11.0 USD\n"
    )
    assert lg.after(edit(lg, "zero fx", postings=[{"index": 0, "account": "Assets:Broker"}])) == text.replace(
        "  Assets:Cash  0 EUR @@", "  Assets:Broker  0 EUR @@"
    )
    bulk = lg.after(
        edit(lg, "zero fx", postings=[{"index": 0, "account": "Assets:Broker"}]),
        edit(lg, "fx", postings=[{"index": 1, "account": "Assets:Broker"}]),
    )
    assert bulk == text.replace("  Assets:Cash  0 EUR @@", "  Assets:Broker  0 EUR @@").replace(
        "@ 1.10 USD\n  Assets:Cash\n", "@ 1.10 USD\n  Assets:Broker\n"
    )


EL = '2024-03-01 * "el"\n  Expenses:Food  10.00 USD\n  Assets:Cash\n'
START = (
    '2024-03-02 * "start" #starting-holdings\n'
    '  Assets:Broker  10 VTI {{1000.00 USD, 2024-03-02, "valued at statement"}}\n'
    "  Equity:Opening\n"
)


@pytest.mark.parametrize(
    ("who", "ops"),
    [
        ("el", [{"remove": 0}]),  # the red team's `orphan`: only an elided leg is left
        ("el", [{"index": 0, "units": None}]),  # the number left out: both legs elided
        ("start", [{"remove": 0}]),  # `remove_start` on a Bring in whose Equity leg is elided
        ("el", [{"remove": 0}, {"add": {"account": "Expenses:Food"}}]),  # an added leg with no number either
    ],
)
def test_no_posting_left_with_a_number_is_refused_as_a_delete(
    tmp_path: Path, who: str, ops: list[dict[str, Any]]
) -> None:
    """RF-1 (S1010 round 1): Beancount loads a transaction whose postings all leave their number out with no posting
    and no error, and the mirror then has no row to name it by: that is a delete (TS4), refused here."""
    lg = make(tmp_path, MAIN + "\n" + EL + "\n" + START)
    refused = refusal(lg.produce(edit(lg, who, postings=ops)), se.Reason.BAD_REQUEST)
    assert refused.detail == postings.NOTHING_BOOKED


def test_one_number_left_beside_an_elided_leg_is_planned(tmp_path: Path) -> None:
    lg = make(tmp_path, MAIN + "\n" + EL)
    new = lg.after(edit(lg, "el", postings=[{"index": 0, "units": "0.00"}]))
    assert "  Expenses:Food  0.00 USD\n  Assets:Cash\n" in new


def test_the_read_back_refuses_an_untouched_total_cost_written_in_another_form() -> None:
    """F2: Beancount reads `{{1000 USD}}` and `{0 # 1000 USD}` as equal cost specs; only its record of the written
    form tells them apart, so an untouched posting whose cost changed form is refused."""
    old = '2024-01-01 * "x"\n  Assets:A  10 VTI {{1000 USD}}\n  Assets:B  1 USD\n  Assets:C\n'
    read = postings.parse_alone(old, "/x.beancount")
    assert read is not None
    t, forms = read
    w = postings.Wanted(len(t.postings))
    assert w.fold([postings.Change(1, units="2")]) is None
    _, expects = postings.splice(old, txn_batch.read_text(old).postings, t, forms, w, "  ")
    for alt in ("{0 # 1000 USD}", "{# 1000 USD}"):
        new = old.replace("{{1000 USD}}", alt).replace("Assets:B  1 USD", "Assets:B  2 USD")
        got = postings.parse_alone(new, "/x.beancount")
        assert got is not None
        assert postings.reads_as(got[0], got[1], expects) is False
    right = postings.parse_alone(old.replace("Assets:B  1 USD", "Assets:B  2 USD"), "/x.beancount")
    assert right is not None
    assert postings.reads_as(right[0], right[1], expects) is True


def test_an_added_posting_goes_after_the_last_postings_metadata(tmp_path: Path) -> None:
    """F3: the last posting has metadata; the new posting goes after it, never between the posting and its
    metadata."""
    text = MAIN.replace("  Liabilities:Card\n", '  Liabilities:Card\n    lm: "z"\n', 1)
    lg = make(tmp_path, text)
    new = lg.after(edit(lg, "dinner", postings=[{"add": {"account": "Assets:Cash", "units": "0", "commodity": "USD"}}]))
    assert new == text.replace(
        '  Liabilities:Card\n    lm: "z"\n', '  Liabilities:Card\n    lm: "z"\n  Assets:Cash  0 USD\n'
    )


def test_the_same_cost_written_in_another_order_is_no_change(tmp_path: Path) -> None:
    """F4: "nothing to change" is by Beancount's reading of the written cost, not by its bytes."""
    text = MAIN.replace('{200.00 USD, 2024-01-10, "first"}', '{ "first" ,2024-01-10,  200.00 USD }')
    lg = make(tmp_path, text)
    cost = {"form": "{}", "per": "200.00", "currency": "USD", "date": "2024-01-10", "label": "first"}
    refusal(lg.produce(edit(lg, "buyv", postings=[{"index": 0, "cost": cost}])), se.Reason.NOTHING_TO_CHANGE)


def test_a_crlf_cost_label_over_two_lines_is_kept_when_the_units_change(tmp_path: Path) -> None:
    """F5: a cost not asked keeps the file's own parse in the intended entry (`\\r\\n` inside its label there)."""
    text = MAIN.replace('{200.00 USD, 2024-01-10, "first"}', '{200.00 USD, 2024-01-10, "fi\n rst"}').replace(
        "\n", "\r\n"
    )
    lg = Ledger.make(tmp_path, {"main.beancount": text.encode()})
    new = lg.after(edit(lg, "buyv", postings=[{"index": 0, "units": "10.0"}, {"index": 1, "units": "-2000.0"}]))
    assert new == text.replace("10 VTI {200.00", "10.0 VTI {200.00").replace("-2000.00 USD", "-2000.0 USD")


def test_a_posting_booked_in_parts_is_summed_exactly_past_28_digits() -> None:
    """S1019 V-4 (must not pass: the parts summed in Python's 28-digit context): a written number with a cost that
    booking splits over lots is the parts' exact sum (`values.EXACT`), here 32 digits; a part off in its last
    digit is not. (A buy: Beancount's parser negates a written `-` number in its 28-digit context.)"""
    text = '2024-03-01 * "buy"\n  Assets:Broker  1.0000000000000000000000000000001 STK {}\n  Assets:Cash\n'
    (entry,) = parser.parse_string(text, "/L/main.bean")[0]
    assert isinstance(entry, data.Transaction)

    def legs(second: str) -> list[bk.BookedPosting]:
        return [
            bk.BookedPosting(0, "Assets:Broker", Decimal("0.5"), "STK"),
            bk.BookedPosting(0, "Assets:Broker", Decimal(second), "STK"),
            bk.BookedPosting(1, "Assets:Cash", Decimal(7), "USD"),
        ]

    assert targets.postings_as_written(entry, legs("0.5000000000000000000000000000001"))
    assert not targets.postings_as_written(entry, legs("0.5000000000000000000000000000002"))
