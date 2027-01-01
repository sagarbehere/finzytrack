"""Every cell of `value`, `cost` and `unrealized_gain` is 0, a number or empty as B-core B.4 says (S2532 fix round 4):
over random books, against the rule written here a second time from B.4 and I-investments B.2a, before the code was
changed. The books have what the earlier random test never met: months without a posting, prices that come later and
in another currency, units with no recorded cost, accounts emptied, `zeros: "keep"` in a series. And what a function
adds of such rows is the step's own total, or empty where B.4's stated limits say so."""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import pytest

from tests.recipes.holdings_support import Held, cost
from tests.recipes.ledger_support import board, card, rig, step, txn
from tests.recipes.run_support import fn

pytestmark = [
    pytest.mark.op("dashboards.run"),
    pytest.mark.cap("CAP-DASH-LEDGER-STEP"),
    pytest.mark.cap("CAP-FN-LEDGER-MEASURES"),
    pytest.mark.inv("INV-06"),
]

ALL = ("value", "cost", "unrealized_gain")
ACCOUNTS = ("Assets:A", "Assets:B", "Assets:B:X", "Liabilities:C")
LAST = "2026-05-31"
type Posting = tuple[str, str, str, str, str | None]
"""Day, account, units, commodity, and what one unit cost ("3 USD")."""
type Price = tuple[str, str, str, str]
"""Day, commodity, number, currency."""
type Cells = dict[str, Decimal | None]


@dataclass(frozen=True)
class Thing:
    """What an account holds of one commodity and goes by one currency paid in."""

    commodity: str
    currency: str
    value: Decimal
    paid: tuple[str, ...]
    cost: Decimal | None
    gain: Decimal | None

    @property
    def plain(self) -> bool:
        """Its cost known, and valued in the currency paid."""
        return self.cost is not None and self.currency in self.paid


def things(postings: Sequence[Posting], prices: Sequence[Price], account: str, day: str, *, costs: bool) -> list[Thing]:
    """What `account` holds at the end of `day`; `costs`: of a step of `cost` alone, which values no known cost."""
    out: list[Thing] = []
    mine = [one for one in postings if one[1] == account and one[0] <= day]
    for code in sorted({one[3] for one in mine}):
        units = sum((Decimal(one[2]) for one in mine if one[3] == code), Decimal(0))
        if units == 0:
            continue
        if code in ("USD", "EUR", "INR"):
            out.append(Thing(code, code, units, (code,), units, Decimal(0)))
            continue
        bought = [(Decimal(one[2]), *_each(one[4])) for one in mine if one[3] == code and one[4] is not None]
        known = [one for one in prices if one[1] == code and one[0] <= day]
        currencies = tuple(dict.fromkeys(one[2] for one in bought))
        if sum(one[0] for one in bought) == units:
            for currency in currencies:
                lots = [(n, number) for n, number, paid in bought if paid == currency]
                held = sum((n for n, _ in lots), Decimal(0))
                cost = sum((n * number for n, number in lots), Decimal(0))
                out.append(_valued(code, held, (currency,), cost, [] if costs else known))
        else:
            out.append(_valued(code, units, currencies, None, known))
    return out


def _each(paid: str) -> tuple[Decimal, str]:
    number, currency = paid.split()
    return Decimal(number), currency


def _valued(code: str, units: Decimal, paid: tuple[str, ...], cost: Decimal | None, known: list[Price]) -> Thing:
    asked = paid[0] if len(paid) == 1 else None
    found = max((one for one in known if one[3] == asked), default=None) or max(known, default=None)
    if found is not None:
        value = units * Decimal(found[2])
        return Thing(
            code, found[3], value, paid, cost, value - cost if cost is not None and found[3] == asked else None
        )
    if cost is not None:
        return Thing(code, paid[0], cost, paid, cost, None)
    return Thing(code, code, units, paid, None, None)


def cells(held: Sequence[Thing], currency: str) -> Cells:
    """A row's three cells by B.4, for all its accounts hold on its day."""
    here = [one for one in held if one.currency == currency or currency in one.paid]
    if not here:
        true = all(one.plain for one in held) and currency not in {one.commodity for one in held}
        return dict.fromkeys(ALL, Decimal(0) if true else None)
    valued = [one.value for one in here if one.currency == currency]
    paid = [one.cost for one in here if currency in one.paid]
    costs = [one.cost for one in here if one.cost is not None and currency in one.paid]
    gains = [one.gain for one in here if one.gain is not None]
    whole = costs and len(costs) == len(paid) and all(one.cost is not None for one in here)
    return {
        "value": sum(valued, Decimal(0)) if valued else None,
        "cost": sum(costs, Decimal(0)) if whole else None,
        "unrealized_gain": sum(gains, Decimal(0)) if len(gains) == len(here) else None,
    }


@dataclass(frozen=True)
class Drawn:
    postings: tuple[Posting, ...]
    prices: tuple[Price, ...]

    def held(self, row: dict[str, Any], measures: Sequence[str]) -> list[Thing]:
        """What the accounts of `row` hold on its day."""
        day, costs = row.get("period_to", LAST), not {"value", "unrealized_gain"} & set(measures)
        who = [row["account"]] if "account" in row else ACCOUNTS
        return [one for name in who for one in things(self.postings, self.prices, name, day, costs=costs)]


def drawn(rng: random.Random) -> Drawn:
    """Nothing is posted in March nor in May; a price may come later than what it prices, and in another currency."""
    postings: list[Posting] = []
    for _ in range(rng.randrange(3, 10)):
        day = f"2026-0{rng.choice([1, 1, 2, 4])}-{rng.randrange(1, 28):02}"
        account = rng.choice(ACCOUNTS)
        if rng.random() < 0.5:
            postings.append((day, account, rng.choice(["5.00", "-5.00"]), rng.choice(["USD", "EUR", "INR"]), None))
            continue
        paid = rng.choice([None, "2 USD", "3 USD", "4 EUR"])
        postings.append((day, account, "1" if paid else rng.choice(["1", "-1", "2"]), rng.choice(["VTI", "BTC"]), paid))
    prices: list[Price] = []
    for n in rng.sample(range(140), 6)[: rng.randrange(6)]:
        day = f"2026-0{1 + n // 28}-{1 + n % 28:02}"
        prices.append((day, rng.choice(["VTI", "BTC"]), str(rng.randrange(1, 9)), rng.choice(["USD", "EUR"])))
    return Drawn(tuple(postings), tuple(prices))


ASKED: list[dict[str, Any]] = [
    {"measure": list(measures), "zeros": zeros, "as_of": LAST, **series}
    for measures in (ALL, ("balance", *ALL), ("cost",), ("balance", "value"))
    for zeros in ("omit", "keep")
    for series in ({}, {"every": "month", "start": "2026-01-01"})
]


def rows_of(got: dict[str, Any]) -> list[dict[str, Any]]:
    assert got["frame"] is not None, got["issues"]
    names = [one["name"] for one in got["frame"]["columns"]]
    return [dict(zip(names, row, strict=True)) for row in got["frame"]["rows"]]


def amount(cell: str | None) -> Decimal | None:
    return None if cell is None else Decimal(cell)


@pytest.fixture(scope="module")
def answers(tmp_path_factory: pytest.TempPathFactory) -> list[tuple[Drawn, dict[str, Any], list[list[dict[str, Any]]]]]:
    """For each book and step: its rows, those by account, and the latter added up by a function."""
    rng = random.Random(2532)  # noqa: S311 (a fixed seed)
    out: list[tuple[Drawn, dict[str, Any], list[list[dict[str, Any]]]]] = []
    for _ in range(25):
        book = drawn(rng)
        txns = [txn(d, (a, u, c) if p is None else (a, u, c, cost(p))) for d, a, u, c, p in book.postings]
        r = rig(tmp_path_factory.mktemp("book"), Held(txns=txns, prices=tuple(" ".join(one) for one in book.prices)))
        cards: list[dict[str, Any]] = []
        for at, spec in enumerate(ASKED):
            shown = [one for one in spec["measure"] if one in ALL]
            key = ["period", "currency"] if "every" in spec else "currency"
            apart = step(by=["account"], **spec)
            cards += [card(f"own{at}", step(**spec)), card(f"rows{at}", apart)]
            cards.append(card(f"sum{at}", apart, fn("f", "groupBy", "main", key=key, sum=shown)))
        found = [rows_of(one) for one in r.run(board(*cards))["widgets"]]
        out += [(book, spec, found[3 * at : 3 * at + 3]) for at, spec in enumerate(ASKED)]
    return out


def test_each_cell_is_0_a_number_or_empty_as_b4_says(answers: Any) -> None:
    met: Counter[str] = Counter()
    for book, spec, (own, rows, _) in answers:
        posted = {one[0][:7] for one in book.postings}
        for row in (*own, *rows):
            held = book.held(row, spec["measure"])
            want = cells(held, row["currency"])
            for name in (one for one in spec["measure"] if one in ALL):
                got = amount(row[name])
                assert got == want[name], (book, spec, row, name)
                kind = "empty" if got is None else "0" if got == 0 else "a number"
                met[f"{kind}, {spec['zeros']}"] += 1
                if held and row.get("period", "2026-01") not in posted:
                    met[f"{kind}, {spec['zeros']}, held in a month without a posting"] += 1
        if spec["zeros"] == "keep" and "every" in spec:
            months = Counter((row["account"], row["currency"]) for row in rows)
            assert set(months.values()) <= {5}, "a kept row is there in every month"
    for kind in ("0", "a number", "empty"):
        assert met[f"{kind}, keep"] > 1000, met
        assert met[f"{kind}, keep, held in a month without a posting"] > 200, met


def test_what_a_function_adds_is_the_steps_own_or_empty_where_the_limit_says(answers: Any) -> None:
    """With the zeros left out. Never a 0, nor another amount, where the step's own is empty; empty where that is known
    only when a holding has an unknown cost or is valued in another currency than paid (B.4's stated limit)."""
    met: Counter[str] = Counter()
    for book, spec, (own, _, added) in answers:
        if spec["zeros"] == "keep":
            continue
        whole = {(row.get("period"), row["currency"]): row for row in own}
        for row in added:
            mine = whole.get((row.get("period"), row["currency"]), dict.fromkeys(ALL, "0"))  # every amount is 0
            for name in (one for one in spec["measure"] if one in ALL):
                total, got = amount(mine[name]), amount(row[name])
                if got != total:
                    assert got is None, (book, spec, row, name, total)
                    assert "currency" in mine, (book, spec, row, name)
                    assert not all(one.plain for one in book.held(mine, spec["measure"])), (book, spec, row, name)
                met["the limit" if got != total else "both empty" if got is None else "the same"] += 1
    for what, least in (("the same", 2000), ("both empty", 500), ("the limit", 5)):
        assert met[what] > least, met
