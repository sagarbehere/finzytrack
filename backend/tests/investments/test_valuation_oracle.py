"""What holdings are worth against Beancount (S2532; INV-02; I-investments Finance meaning 1-4, B.2a; the owner's
decision of 2027-01-01, "2. A").

`corpora/vectors/holding_values/` holds a ledger written by hand, each rule once, and three drawn from a seed.
`scripts/oracle/gen_holding_values_vectors.py`, which imports nothing of the product, asked bean-query for the units,
the `cost()` and the `value()` of every holding on some days, and wrote beside them what the definitions give; where the
two differ it says which declared kind of difference it is, or it stops. Here the product's own engine opens each
ledger:
- every holding of every day, by `app.domain.investments.valuation` on the published mirror, is the definitions' figure,
  and bean-query's wherever no difference is declared, the kinds counted;
- random steps of `dashboards.run` over the three measures give the rows of the aggregate rule, and no other."""

from __future__ import annotations

import json
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.domain.investments.valuation import Undecided, Worth, money, totals
from app.measures.holdings import Market
from app.mirror.files import MirrorUnavailable
from app.mirror.reader import Reader
from tests.investments.lots_oracle_support import publishing, workspace
from tests.recipes.ledger_support import board, card
from tests.transactions.totals_oracle_support import call, running

pytestmark = [
    pytest.mark.needs_process_control,  # the real engine, through an EngineClient the container holds
    pytest.mark.cap("CAP-FN-LEDGER-MEASURES"),
    pytest.mark.inv("INV-02"),
]

FOLDER = Path(__file__).resolve().parents[3] / "corpora" / "vectors" / "holding_values"
HELD: dict[str, Any] = json.loads((FOLDER / "holding_values.json").read_text(encoding="utf-8"))
LEDGERS: dict[str, Any] = HELD["ledgers"]
COLUMNS = ("value", "priced", "valued_at_cost", "valued_at_cost_count", "price_date", "cost", "unrealized_gain")
TODAY = date(2027, 1, 1)
"""After every entry of the corpus."""


def test_the_kinds_of_difference_are_the_declared_ones() -> None:
    """Each kind is seen, and the differences are fewer than what was compared."""
    counted = Counter[str]()
    for ledger in LEDGERS.values():
        for one in ledger["answers"]:
            counted.update(one["kinds"] or ["the same"])
    assert counted == HELD["counts"]
    assert counted.keys() == {*HELD["kinds"], "the same"}
    assert counted["the same"] > 300


def test_the_drawn_ledgers_have_the_shapes_that_were_got_wrong() -> None:
    """Fix round 1 (RT-F3): the first corpus had none of them, and its rule was the product's."""
    assert {name: one["drawn"] >= 5 for name, one in HELD["shapes"].items()} == {
        "a newer line prices the other holding of the pair": True,
        "no price, and some units without a cost": True,
        "two currencies on the newest day": True,
    }
    refused = [one for one in HELD["steps"] if one["rows"] is None]
    assert 5 <= len(refused) < len(HELD["steps"]) / 2


def figures(one: Worth) -> tuple[Any, ...]:
    return (
        one.value,
        one.priced,
        one.valued_at_cost,
        one.valued_at_cost_count,
        None if one.price_date is None else one.price_date.isoformat(),
        "?" if one.cost is None and not one.no_cost else one.cost,
        one.gain,
    )


def read(line: str) -> tuple[Any, ...]:
    """A line of the vectors, as `figures`."""
    out: list[Any] = []
    for column, cell in zip(COLUMNS, line.split(" "), strict=True):
        if cell in ("-", "?"):
            out.append(None if cell == "-" else cell)
        elif column in ("priced", "valued_at_cost"):
            out.append(cell == "True")
        else:
            out.append(cell if column == "price_date" else Decimal(cell))
    return tuple(out)


@pytest.mark.parametrize("name", LEDGERS)
def test_every_holding_is_the_definitions_and_beancounts_but_for_the_declared_kinds(name: str, tmp_path: Path) -> None:
    ledger = LEDGERS[name]
    path = FOLDER / ledger["file"]
    compared = 0
    with publishing(path, path.name, tmp_path) as mirror:
        reader = Reader(mirror)
        accounts = reader.measured_accounts()
        assert not isinstance(accounts, MirrorUnavailable)
        market = Market(reader, ("USD",), TODAY)
        names = sorted({one["account"] for one in ledger["answers"]})
        codes = sorted({code for name, code in accounts.first if name in names and not market.is_money(code)})
        held = market.held(names, codes, TODAY, lambda: None)
        for day in sorted({one["day"] for one in ledger["answers"]}):
            parts = held.parts(date.fromisoformat(day))
            left = {(part.account, part.commodity) for found in parts.values() for part in found}
            for one in (one for one in ledger["answers"] if one["day"] == day):
                account, code = one["account"], one["commodity"]
                mine = [part for part in parts.get(account, []) if part.commodity == code]
                if market.is_money(code):
                    mine = [money(account, code, Decimal(one["units"]))]
                left.discard((account, code))
                compared += 1
                if one.get("undecided"):
                    with pytest.raises(Undecided):
                        totals(mine)
                    if one["costs"] is None:
                        with pytest.raises(Undecided):
                            totals(mine, costs_alone=True)
                        continue
                    costs = {c: worth.cost for c, worth in totals(mine, costs_alone=True).items()}
                    assert costs == {c: Decimal(n) for c, n in one["costs"].items()}, one
                    continue
                got = {currency: figures(worth) for currency, worth in totals(mine).items()}
                assert got == {currency: read(line) for currency, line in one["figures"].items()}, one
                if not one["kinds"]:
                    for what, at in (("value", 0), ("cost", 5)):
                        ours = {c: cells[at] for c, cells in got.items() if cells[at] not in (None, "?", 0)}
                        theirs = {c: Decimal(n) for c, n in one["beancount"][what].items()}
                        assert ours.keys() == theirs.keys(), one
                        assert all(abs(ours[c] - theirs[c]) < Decimal("1e-20") for c in ours), one
            assert not left, "a holding Beancount does not have"
    assert compared == len(ledger["answers"])


@pytest.mark.op("dashboards.run")
@pytest.mark.cap("CAP-DASH-LEDGER-STEP")
@pytest.mark.parametrize("name", LEDGERS)
def test_every_random_step_gives_the_rows_of_the_aggregate_rule(name: str, tmp_path: Path) -> None:
    path = FOLDER / LEDGERS[name]["file"]
    cases = [one for one in HELD["steps"] if one["ledger"] == name]
    with running(workspace(tmp_path, path, path.name), tmp_path) as user:
        cards = [card(f"c{n}", {"id": "main", "kind": "ledger", "ledger": one["spec"]}) for n, one in enumerate(cases)]
        answered = call(user, "dashboards.run", {"document": board(*cards)}).data.widgets
    shown = 0
    for one, got in zip(cases, answered, strict=True):
        if one["rows"] is None:
            assert (got.status, [issue.code for issue in got.issues]) == ("error", ["BAD_ARG"]), one["spec"]
            continue
        assert got.status in ("ok", "empty"), (one["spec"], got.issues)
        names = [column.name for column in got.frame.columns]
        measures = one["spec"]["measure"]
        ours = [asked(dict(zip(names, row, strict=True)), measures) for row in got.frame.rows]
        theirs: list[tuple[Any, ...]] = []
        for period, account, kind, currency, line in one["rows"]:
            cells = dict(zip(COLUMNS, read(line), strict=True))
            cells |= {"period": period, "account": account, "account_kind": kind, "currency": currency}
            cells["cost"] = None if cells["cost"] == "?" else cells["cost"]
            theirs.append(asked(cells, measures))
        assert sorted(ours, key=str) == sorted(theirs, key=str), one["spec"]
        assert len(set(ours)) == len(ours), one["spec"]
        shown += len(ours)
    assert shown > len(cases)


def asked(row: dict[str, Any], measures: list[str]) -> tuple[Any, ...]:
    """The cells of a row that the step asked for, each amount by its value."""
    columns = [c for c in COLUMNS if c in measures or ("value" in measures and c not in ("cost", "unrealized_gain"))]
    cells = [row.get(c) for c in ("period", "account", "account_kind", "currency")]
    for column in columns:
        cell = row[column]
        money_cell = column in ("value", "cost", "unrealized_gain")
        cells.append(None if cell is None else Decimal(cell).normalize() if money_cell else str(cell))
    return tuple(cells)
