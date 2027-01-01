"""Every cell of `value`, `cost` and `unrealized_gain` is 0, a number or empty as B-core B.4 says (S2532 fix round 4):
over random books, against the rule written here a second time from B.4 and I-investments B.2a, before the code was
changed. The books have what the earlier random test never met: months without a posting, prices that come later and
in another currency, units with no recorded cost, accounts emptied. And what each way of adding makes of the rows by
account is the step's own total, or empty where B.4's one limit says so: never a 0, nor an amount, beside an empty."""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Iterator, Sequence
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
ENDS = ("2026-01-31", "2026-02-28", "2026-03-31", "2026-04-30", LAST)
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
        return dict.fromkeys(ALL)  # a balance's own row: 10 VTI are not worth 0 VTI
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
    {"measure": list(measures), "as_of": LAST, **series}
    for measures in (ALL, ("balance", *ALL), ("cost",), ("balance", "value"))
    for series in ({}, {"every": "month", "start": "2026-01-01"})
]


def rows_of(got: dict[str, Any]) -> list[dict[str, Any]]:
    assert got["frame"] is not None, got["issues"]
    names = [one["name"] for one in got["frame"]["columns"]]
    return [dict(zip(names, row, strict=True)) for row in got["frame"]["rows"]]


def amount(cell: str | None) -> Decimal | None:
    return None if cell is None else Decimal(cell)


def added(spec: dict[str, Any], month: str) -> dict[str, list[dict[str, Any]]]:
    """The rows by account of `spec` added up by each function, in a series month by month or in `month` alone."""
    shown = [one for one in spec["measure"] if one in ALL]
    rows = step(by=["account"], **spec)
    if "every" not in spec:
        steps, group, across = [rows], {"key": "currency"}, "account_kind"
        rows = steps[0] = step(by=["account", "account_kind"], **spec)
    else:
        steps = [rows, fn("one", "where", "main", field="period", equals=month)]
        group, across = {"key": ["period", "currency"]}, "period"
    last = steps[-1]["id"]
    out = {
        "groupBy": [rows, fn("f", "groupBy", "main", sum=shown, **group)],
        "runningSum": [*steps, fn("f", "runningSum", last, fields=shown)],
    }
    for name in shown:
        out[f"appendTotal {name}"] = [*steps, fn("f", "appendTotal", last, field=name, labelField="account")]
        turned = {"rowField": "account", "columnField": across, "valueField": name}
        out[f"pivot {name}"] = [rows, fn("f", "pivot", "main", **turned)]
    return out


def totals_of(way: str, got: dict[str, Any], month: str | None) -> Iterator[tuple[str | None, str, str, str | None]]:
    """Each total an answer has: its month in a series, its currency, the measure, and the amount."""
    if way.startswith("pivot"):
        found = got["frame"]["pivot"]
        for line in found["totals"]:
            if month is None:
                yield None, line["currency"], way.split()[1], line["total"]
            for cell in line["cells"] if month is not None else ():
                yield found["columns"][cell["column"]]["key"], line["currency"], way.split()[1], cell["value"]
        return
    rows = rows_of(got)
    for name in ALL:
        if way == "groupBy" and rows and name in rows[0]:
            yield from ((row.get("period"), row["currency"], name, row[name]) for row in rows)
        if way == f"appendTotal {name}":
            yield from ((month, row["currency"], name, row[name]) for row in rows if row["isTotal"])
        last = {row["currency"]: row for row in rows}
        if way == "runningSum" and rows and name in rows[0]:
            running = f"cumulative{name[0].upper()}{name[1:]}"
            yield from ((month, currency, name, row[running]) for currency, row in last.items())


@dataclass(frozen=True)
class Answer:
    book: Drawn
    spec: dict[str, Any]
    own: list[dict[str, Any]]
    rows: list[dict[str, Any]]
    totals: list[tuple[str, str | None, str, str, str | None]]
    """How it was added, and what `totals_of` gives."""


@pytest.fixture(scope="module")
def answers(tmp_path_factory: pytest.TempPathFactory) -> list[Answer]:
    rng = random.Random(2532)  # noqa: S311 (a fixed seed)
    out: list[Answer] = []
    for _ in range(25):
        book, month = drawn(rng), f"2026-0{rng.randrange(1, 6)}"
        txns = [txn(d, (a, u, c) if p is None else (a, u, c, cost(p))) for d, a, u, c, p in book.postings]
        r = rig(tmp_path_factory.mktemp("book"), Held(txns=txns, prices=tuple(" ".join(one) for one in book.prices)))
        cards: list[dict[str, Any]] = []
        for at, spec in enumerate(ASKED):
            cards += [card(f"own{at}", step(**spec)), card(f"rows{at}", step(by=["account"], **spec))]
            for n, (way, steps) in enumerate(added(spec, month).items()):
                more = {"visualization": {"type": "pivot"}} if way.startswith("pivot") else {}
                cards.append(card(f"way{at}-{n}", *steps, **more))
        found = iter(r.run(board(*cards))["widgets"])
        for spec in ASKED:
            own, rows = rows_of(next(found)), rows_of(next(found))
            at = month if "every" in spec else None
            totals = [(way, *one) for way in added(spec, month) for one in totals_of(way, next(found), at)]
            out.append(Answer(book, spec, own, rows, totals))
    return out


def test_each_cell_is_0_a_number_or_empty_as_b4_says(answers: list[Answer]) -> None:
    met: Counter[str] = Counter()
    for one in answers:
        posted = {posting[0][:7] for posting in one.book.postings}
        for row in (*one.own, *one.rows):
            want = cells(one.book.held(row, one.spec["measure"]), row["currency"])
            for name in (name for name in one.spec["measure"] if name in ALL):
                got = amount(row[name])
                assert got == want[name], (one.book, one.spec, row, name)
                kind = "empty" if got is None else "0" if got == 0 else "a number"
                met[kind] += 1
                met[f"{kind}, in a month without a posting"] += row.get("period", "2026-01") not in posted
    for kind in ("0", "a number", "empty"):
        assert met[kind] > 500, met
        assert met[f"{kind}, in a month without a posting"] > 100, met


def test_every_row_with_an_amount_is_there_and_none_of_zeros_alone(answers: list[Answer]) -> None:
    """Each row has an amount that is not 0, or one that is not known; and what has no row has neither, by B.4."""
    left_out = 0
    for one in answers:
        measures = one.spec["measure"]
        for row in (*one.own, *one.rows):
            held = one.book.held(row, measures)
            says = [
                name
                for name in measures
                if (amount(row[name]) != 0 if row[name] else not unsaid(held, row["currency"], name))
            ]
            assert says, (one.book, one.spec, row)
        ends = {end[:7]: end for end in ENDS} if "every" in one.spec else {None: LAST}
        there = {(row.get("period"), row["account"], row["currency"]) for row in one.rows}
        for period, day in ends.items():
            for account in ACCOUNTS:
                held = one.book.held({"period_to": day, "account": account}, measures)
                for currency in {thing.currency for thing in held} | {paid for thing in held for paid in thing.paid}:
                    want = cells(held, currency)
                    if (period, account, currency) in there:
                        continue
                    left_out += 1
                    assert all(want[name] == 0 or unsaid(held, currency, name) for name in measures if name in ALL)
    assert left_out > 20


def unsaid(held: Sequence[Thing], currency: str, name: str) -> bool:
    """Whether the measure has nothing to say in `currency`: nothing of it is valued, or was paid, in it."""
    if name == "value":
        return all(one.currency != currency for one in held)
    here = [one for one in held if one.currency == currency or currency in one.paid]
    return name == "cost" and all(one.cost is not None and currency not in one.paid for one in here)


def test_each_way_of_adding_gives_the_steps_own_total_or_none_where_the_limit_says(answers: list[Answer]) -> None:
    """Empty beside a known total only for a cost, beside `value` or the gain, when a holding paid in another currency
    is valued in the row's. Where the step has no row every amount of it is 0."""
    met: Counter[str] = Counter()
    for one in answers:
        own = {(row.get("period"), row["currency"]): row for row in one.own}
        for way, period, currency, name, cell in one.totals:
            mine, got = own.get((period, currency)), amount(cell)
            total = Decimal(0) if mine is None else amount(mine[name])
            if mine is None and got is None:  # the rows of a balance that comes to 0, 1 BTC less 1 BTC
                assert "balance" in one.spec["measure"], (one.book, one.spec, way, currency)
                assert currency in ("VTI", "BTC"), (one.book, one.spec, way, currency)
                continue
            if got != total:
                assert mine is not None, (one.book, one.spec, way, currency)
                assert got is None, (one.book, one.spec, way, mine, name, got)
                assert name == "cost", (one.book, one.spec, way, mine, name)
                assert "value" in one.spec["measure"], (one.book, one.spec, way)
                there = one.book.held(mine, one.spec["measure"])
                assert any(thing.currency == currency not in thing.paid for thing in there), (one.book, one.spec, way)
            how = "the limit" if got != total else "both empty" if got is None else "the same"
            met[f"{way.split()[0]}{', series' if 'every' in one.spec else ''}: {how}"] += 1
    for way in ("groupBy", "appendTotal", "runningSum", "pivot"):
        for series in ("", ", series"):
            assert met[f"{way}{series}: the same"] > 50, met
            assert met[f"{way}{series}: both empty"] > 20, met
        assert met[f"{way}: the limit"] > 0, met
