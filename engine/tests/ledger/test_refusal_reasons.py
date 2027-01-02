"""The posting shapes the engine refuses with their own reason (S1079, BL-1195; `ledger.core.postings.shape_refusal`):
a negative price, zero units under a total (`@@`, `{{}}`, `{per # total}`), units left out under a total price or a
cost. Each was refused before this slice too (Beancount's parser error at the read-back, or the booking rule after
it), with one generic reason; now the producer states which, **before** Beancount's read-back, for an edit
(`txn_batch`) and an add (`txn_build`, so `txn.add` too). Each case stands beside a near miss that plans.

The oracle (`expected`) is written from the rule as BL-1195 and `postings`' docstring state it, in its order: a price
below zero; else units left out under `@@` or any cost; else zero units under `@@` or a cost with a total. A shape
none of them names is never refused with one of these reasons.
"""

from __future__ import annotations

import itertools
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.core import txn_build
from tests.ledger.txn_batch_support import Ledger, edit

pytestmark = [pytest.mark.inv("INV-02"), pytest.mark.inv("INV-22")]

NEGATIVE = "negative_price"
ZERO = "zero_under_total"
LEFT_OUT = "units_left_out"
STATED = frozenset({NEGATIVE, ZERO, LEFT_OUT})
"""The reasons by their protocol names (`source_edit.Reason`'s values), so a near miss runs on a base without them."""


def refused_with(made: sd.Produced | se.Refusal, reason: str) -> se.Refusal:
    assert isinstance(made, se.Refusal), made
    assert made.reason.value == reason, made
    return made


HEAD = (
    'option "operating_currency" "USD"\n'
    'option "booking_method" "FIFO"\n'
    "2024-01-01 open Assets:Cash\n"
    "2024-01-01 open Assets:Broker\n"
    "2024-01-01 open Expenses:Food\n"
    "2024-01-01 open Equity:Opening\n"
    "\n"
)
LUNCH = '2024-01-05 * "lunch"\n  Expenses:Food  10.50 USD\n  Assets:Cash  -10.50 USD\n'
FX = '2024-01-08 * "fx"\n  Assets:Broker  5 EUR @ 1.10 USD\n  Assets:Cash  -5.50 USD\n'
SELL = '2024-01-09 * "sell"\n  Assets:Broker  -5 EUR @@ 5.50 USD\n  Assets:Cash  5.50 USD\n'
BUYV = '2024-01-10 * "buyv"\n  Assets:Broker  10 VTI {200.00 USD, 2024-01-10}\n  Assets:Cash  -2000.00 USD\n'
BRING = '2024-01-11 * "bring"\n  Assets:Broker  10 VTI {{1000.00 USD, 2024-01-11}}\n  Equity:Opening  -1000.00 USD\n'
ZERO_ATAT = '2024-01-12 * "zero fx"\n  Assets:Cash  0 EUR @@ 11.00 USD\n  Expenses:Food  -11.00 USD\n'
MAIN = HEAD + "\n".join([LUNCH, FX, SELL, BUYV, BRING, ZERO_ATAT])


def make(tmp_path: Path) -> Ledger:
    return Ledger.make(tmp_path, {"main.beancount": MAIN})


def price(form: str, number: str) -> dict[str, str]:
    return {"form": form, "number": number, "currency": "USD"}


# ---- an edit of a posting ------------------------------------------------------------------------------------------

REFUSED_EDITS: list[tuple[str, str, dict[str, Any], str]] = [
    ("a negative per-unit price", "fx", {"index": 0, "price": price("@", "-1.10")}, NEGATIVE),
    ("a negative total price", "fx", {"index": 0, "price": price("@@", "-5.50")}, NEGATIVE),
    (
        "a negative price on a new posting",
        "lunch",
        {"add": {"account": "Assets:Broker", "units": "1", "commodity": "EUR", "price": price("@", "-1")}},
        NEGATIVE,
    ),
    ("zero units under a total price", "fx", {"index": 0, "units": "0", "price": price("@@", "5.50")}, ZERO),
    ("zero units under a total price kept", "sell", {"index": 0, "units": "0.00"}, ZERO),
    ("zero units under a total cost", "bring", {"index": 0, "units": "0"}, ZERO),
    (
        "zero units under a per-unit and total cost",
        "buyv",
        {"index": 0, "units": "0", "cost": {"form": "{}", "per": "1", "total": "5", "currency": "USD"}},
        ZERO,
    ),
    ("units left out under a total price", "lunch", {"index": 0, "units": None, "price": price("@@", "5")}, LEFT_OUT),
    (
        "the amount left out under a total price",
        "lunch",
        {"index": 0, "units": None, "commodity": None, "price": price("@@", "5")},
        LEFT_OUT,
    ),
    ("units left out under a total price kept", "sell", {"index": 0, "units": None}, LEFT_OUT),
    ("units left out under a total cost", "bring", {"index": 0, "units": None}, LEFT_OUT),
    ("units left out under a per-unit cost", "buyv", {"index": 0, "units": None}, LEFT_OUT),
    (
        "a negative price with zero units under it",
        "fx",
        {"index": 0, "units": "0", "price": price("@@", "-5")},
        NEGATIVE,
    ),
]


@pytest.mark.parametrize(("why", "who", "op", "reason"), REFUSED_EDITS, ids=[c[0] for c in REFUSED_EDITS])
def test_an_edit_of_each_shape_is_refused_with_its_reason(
    tmp_path: Path, why: str, who: str, op: dict[str, Any], reason: str
) -> None:
    lg = make(tmp_path)
    refused_with(lg.produce(edit(lg, who, postings=[op])), reason)


PLANNED_EDITS: list[tuple[str, str, dict[str, Any]]] = [
    ("a zero price", "fx", {"index": 0, "price": price("@", "0")}),
    ("a total price of zero", "fx", {"index": 0, "price": price("@@", "0")}),
    ("negative units under a positive price", "fx", {"index": 0, "units": "-5", "price": price("@", "1.10")}),
    ("zero units under a per-unit price", "fx", {"index": 0, "units": "0"}),
    ("zero units under a per-unit cost", "buyv", {"index": 0, "units": "0"}),
    ("a total cost with no amount", "bring", {"index": 0, "cost": {"form": "{{}}", "currency": "USD"}}),
    ("units written under a total price", "sell", {"index": 0, "units": "-4"}),
    ("a zero under a total, its account only", "zero fx", {"index": 0, "account": "Assets:Broker"}),
    ("a zero under a total, the other leg", "zero fx", {"index": 1, "units": "-11.0"}),
]


@pytest.mark.parametrize(("why", "who", "op"), PLANNED_EDITS, ids=[c[0] for c in PLANNED_EDITS])
def test_the_near_misses_of_an_edit_plan(tmp_path: Path, why: str, who: str, op: dict[str, Any]) -> None:
    lg = make(tmp_path)
    made = lg.produce(edit(lg, who, postings=[op]))
    assert isinstance(made, sd.Produced), made


def test_a_units_left_out_under_a_per_unit_price_is_not_one_of_these(tmp_path: Path) -> None:
    """A near miss the rule does not name: units left out under `@` (Beancount infers them, or says why as advice)."""
    lg = make(tmp_path)
    made = lg.produce(edit(lg, "lunch", postings=[{"index": 0, "units": None, "price": price("@", "1")}]))
    assert not (isinstance(made, se.Refusal) and made.reason.value in STATED), made


def test_the_reason_comes_before_the_read_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The producer states the reason from the asked values: Beancount's read-back is not reached."""
    from ledger_engine.ledger.core import txn_batch

    ran: list[object] = []

    def never(*args: object) -> None:
        ran.append(args)

    monkeypatch.setattr(txn_batch, "reads_back", never)
    lg = make(tmp_path)
    refused_with(lg.produce(edit(lg, "fx", postings=[{"index": 0, "price": price("@", "-1")}])), NEGATIVE)
    assert ran == []  # the read-back was never reached


# ---- an add (`txn_build`: `txn.batch`'s adds and `txn.add`) ----------------------------------------------------------

PATH = "/x/main.beancount"


def add(leg: dict[str, Any]) -> dict[str, Any]:
    return {
        "date": "2024-03-01",
        "flag": "*",
        "narration": "new",
        "postings": [leg, {"account": "Assets:Cash", "units": "-10.00", "commodity": "USD"}],
    }


UNITS: tuple[str | None, ...] = ("5", "-5", "0", "0.00", None)
PRICES: tuple[dict[str, str] | None, ...] = (
    None,
    price("@", "2"),
    price("@", "0"),
    price("@", "-2"),
    price("@@", "10"),
    price("@@", "0"),
    price("@@", "-10"),
)
COSTS: tuple[dict[str, str] | None, ...] = (
    None,
    {"form": "{}", "per": "2", "currency": "USD"},
    {"form": "{}", "per": "2", "total": "1", "currency": "USD"},
    {"form": "{}"},
    {"form": "{{}}", "total": "10", "currency": "USD"},
    {"form": "{{}}", "currency": "USD"},
)


def expected(units: str | None, p: dict[str, str] | None, cost: dict[str, str] | None) -> str | None:
    """The rule as stated (the module's docstring), never read from the code."""
    if p is not None and Decimal(p["number"]) < 0:
        return NEGATIVE
    total_price = p is not None and p["form"] == "@@"
    if units is None and (total_price or cost is not None):
        return LEFT_OUT
    if units is not None and Decimal(units) == 0 and (total_price or (cost is not None and "total" in cost)):
        return ZERO
    return None


GRID = list(itertools.product(UNITS, PRICES, COSTS))


@pytest.mark.parametrize(("units", "p", "cost"), GRID)
def test_every_shape_of_an_added_posting_gets_the_stated_reason_or_none_of_them(
    units: str | None, p: dict[str, str] | None, cost: dict[str, str] | None
) -> None:
    leg: dict[str, Any] = {"account": "Assets:Broker", "commodity": "VTI"}
    if units is not None:
        leg["units"] = units
    if p is not None:
        leg["price"] = p
    if cost is not None:
        leg["cost"] = cost
    out = txn_build.build(add(leg), PATH)
    want = expected(units, p, cost)
    if want is None:
        assert not (isinstance(out, se.Refusal) and out.reason.value in STATED), out
    else:
        assert isinstance(out, se.Refusal), out
        assert out.reason.value == want, out


def test_the_grid_holds_each_reason_and_its_near_misses() -> None:
    """The population of the grid above, by the oracle: every reason is met, and most shapes are none of them."""
    counts: dict[str | None, int] = {}
    for units, p, cost in GRID:
        w = expected(units, p, cost)
        counts[w] = counts.get(w, 0) + 1
    assert set(counts) == {NEGATIVE, ZERO, LEFT_OUT, None}
    assert sum(counts.values()) == len(UNITS) * len(PRICES) * len(COSTS) == 210


# ---- an edit of the cost alone (verifier S1079 round 1, V1-1) -------------------------------------------------------
# A change that sets only a posting's cost is judged too: without it, a cost put on a leg whose units are left out (a
# lot with no date, S1011 RT-1) and a total cost put over zero units (F6) would plan, which the base refused.

ELIDED = '2024-01-06 * "elided"\n  Expenses:Food  10 USD\n  Assets:Cash\n'
ZERO_PER = '2024-01-07 * "zero per"\n  Assets:Broker  0 VTI {200 USD}\n  Assets:Cash  0 USD\n'
COST_ONLY: list[tuple[str, str, dict[str, Any], str]] = [
    (
        "a cost put on a leg whose units are left out",
        "elided",
        {"index": 1, "cost": {"form": "{}", "per": "2", "currency": "USD"}},
        LEFT_OUT,
    ),
    (
        "a total cost put on a leg whose units are left out",
        "elided",
        {"index": 1, "cost": {"form": "{{}}", "total": "10", "currency": "USD"}},
        LEFT_OUT,
    ),
    (
        "a total cost put over zero units",
        "zero per",
        {"index": 0, "cost": {"form": "{{}}", "total": "10", "currency": "USD"}},
        ZERO,
    ),
]


@pytest.mark.parametrize(("why", "who", "op", "reason"), COST_ONLY, ids=[c[0] for c in COST_ONLY])
def test_must_not_pass_an_edit_of_the_cost_alone_is_not_judged(
    tmp_path: Path, why: str, who: str, op: dict[str, Any], reason: str
) -> None:
    lg = Ledger.make(tmp_path, {"main.beancount": HEAD + ELIDED + "\n" + ZERO_PER})
    refused_with(lg.produce(edit(lg, who, postings=[op])), reason)
