"""`groupBy`, `appendTotal`, `runningSum` and `pivot` beside v0.3's own (S2526, BC8; B-core B.15: "golden vectors from
v0.3's transforms over the `ledger` step's typed frames").

`v03_sums.json` holds the calls and what v0.3's code answered them (`scripts/oracle/gen_v03_sums.mjs`: the commit, the
version of decimal.js). Where v0.3 was right, amounts are equal as numbers: it wrote `8` for `8.00`, and a pivot's as
floats. A call named `D…` is a declared difference (B-core B.4 "How it ends v0.3's wrong numbers", the owner's two
answers of 2026-12-31): what is right is written here by hand, and v0.3's own figure beside it, so that a difference
that went away would be seen."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.recipes.core.frames import Cell, Column, Frame, Pivot
from tests.recipes.ledger_support import Book, board, card, rig
from tests.recipes.sums_support import MONEY, SPENDING, made, refused

pytestmark = [
    pytest.mark.cap("CAP-TX-GROUPBY"),
    pytest.mark.cap("CAP-TX-APPENDTOTAL"),
    pytest.mark.cap("CAP-TX-RUNNINGSUM"),
    pytest.mark.cap("CAP-TX-PIVOT"),
]

HELD: dict[str, Any] = json.loads((Path(__file__).parent / "v03_sums.json").read_text(encoding="utf-8"))
CALLS: dict[str, dict[str, Any]] = {one["id"]: one for one in HELD["calls"]}
RIGHT = [name for name in CALLS if not name.startswith("D")]
BOOKS = {"spending in two currencies": Book()}


def without_labels(frame: dict[str, Any]) -> dict[str, Any]:
    """The frame as v0.3's calls were given it, before a row had its account's label (S2539)."""
    kept = [i for i, c in enumerate(frame["columns"]) if c["name"] not in ("account_label", "label_parts")]
    return {"columns": [frame["columns"][i] for i in kept], "rows": [[row[i] for i in kept] for row in frame["rows"]]}


@pytest.fixture(scope="module")
def frames(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Frame]:
    """Each input, typed: the step's own columns and rows, or the hand-made rows."""
    out: dict[str, Frame] = {}
    for name, one in HELD["inputs"].items():
        if "spec" not in one:
            out[name] = Frame("rows", MONEY, tuple(map(tuple, one["rows"])))
            continue
        r = rig(tmp_path_factory.mktemp("book"), BOOKS.get(name, SPENDING))
        (got,) = r.run(board(card("c", {"id": "s", "kind": "ledger", "ledger": one["spec"]})))["widgets"]
        wire = without_labels(got["frame"])
        assert ([c["name"] for c in wire["columns"]], wire["rows"]) == (one["columns"], one["rows"]), name
        columns = tuple(
            Column(
                c["name"],
                c["type"],
                c["currency_column"],
                c["day_column"],
                "yes" if c["additive"] else "never",
                period=c["name"].startswith("period"),
            )
            for c in wire["columns"]
        )
        out[name] = Frame("rows", columns, tuple(map(tuple, wire["rows"])))
    return out


def same(ours: Cell, theirs: Any) -> bool:
    if isinstance(ours, str) and isinstance(theirs, str):
        try:
            return Decimal(ours) == Decimal(theirs)
        except ArithmeticError:
            return ours == theirs
    return ours == theirs


def records(frame: Frame) -> list[dict[str, Cell]]:
    names = [column.name for column in frame.columns]
    return [dict(zip(names, row, strict=True)) for row in frame.rows]


def test_the_vectors_are_v03s_own() -> None:
    assert set(HELD["v03"]) == {"code", "decimal.js"}
    assert HELD["v03"]["code"].startswith("origin/main at ")
    assert all("v03" in one for one in HELD["calls"])
    assert (len(RIGHT), len(CALLS)) == (15, 31)


@pytest.mark.parametrize("name", RIGHT)
def test_where_v03_was_right_the_figures_are_its(frames: dict[str, Frame], name: str) -> None:
    call = CALLS[name]
    got = made(call["fn"], frames[call["input"]], **call["args"])
    if got.pivot is not None:
        as_v03(got.pivot, call["v03"])
        return
    ours = records(got)
    assert len(ours) == len(call["v03"])
    for mine, theirs in zip(ours, call["v03"], strict=True):
        assert all(same(mine[key], value) for key, value in theirs.items()), (mine, theirs)
        more = {key: value for key, value in mine.items() if key not in theirs and value is not None}
        # besides: the currency of a sum, and a yes or no on every row
        assert more.keys() <= {"currency", "isTotal"}
        assert more.get("isTotal", False) is False


def as_v03(ours: Pivot, theirs: dict[str, Any]) -> None:
    shown = [str(one.label) for one in ours.columns]
    assert shown == theirs["columns"]
    dated = [one for one in ours.columns if one.first_day is not None]
    meta = {one["rawValue"]: one for one in theirs["columnMeta"]}
    assert [(one.first_day, one.last_day) for one in dated] == [
        (meta[str(one.key)]["startDate"], meta[str(one.key)]["endDate"]) for one in dated
    ]

    def number(cell: Cell) -> float:
        return float(str(cell))  # not money: v0.3's own form of it

    def cells(line: Any) -> dict[str, float]:
        return {shown[at]: number(cell) for at, cell in line.cells}

    mine = [{"label": one.key, "values": cells(one), "total": number(one.total)} for one in ours.lines]
    assert mine == theirs["rows"]
    (total,) = ours.totals
    assert (cells(total), number(total.total)) == (theirs["columnTotals"], theirs["grandTotal"])


def right(frames: dict[str, Frame], name: str, unknown: int = 0) -> Frame:
    call = CALLS[name]
    return made(call["fn"], frames[call["input"]], unknown=unknown, **call["args"])


def amount(record: dict[str, Any], *names: str) -> tuple[Any, ...]:
    return tuple(record.get(name) for name in names)


def test_d1_two_currencies_are_never_one_sum(frames: dict[str, Frame]) -> None:
    """USD: 440.00 in March, 45.00 in November, 910.00 in December (8 + 12 + 420, then the gym, then 10 + 900)."""
    assert right(frames, "D1 groups of two currencies").rows == (("2026", "USD", "1395.00"), ("2026", "INR", "700.00"))
    assert CALLS["D1 groups of two currencies"]["v03"] == [{"period_year": "2026", "flow": "2095"}]
    totals = [one for one in records(right(frames, "D1 a total of two currencies")) if one["isTotal"]]
    assert [amount(one, "account", "currency", "flow") for one in totals] == [
        ("Total", "USD", "1395.00"),
        ("Total", "INR", "700.00"),
    ]
    assert CALLS["D1 a total of two currencies"]["v03"][-1]["flow"] == "2095"
    running = records(right(frames, "D1 a running total of two currencies"))
    assert [amount(one, "currency", "cumulativeFlow") for one in running] == [
        ("USD", "8.00"),
        ("USD", "20.00"),
        ("USD", "440.00"),
        ("INR", "700.00"),
        ("USD", "485.00"),
        ("USD", "495.00"),
        ("USD", "1395.00"),
    ]
    assert CALLS["D1 a running total of two currencies"]["v03"][-1]["cumulativeFlow"] == "2095"
    table = right(frames, "D1 a pivot of two currencies").pivot
    assert table is not None
    assert [(one.key, one.currency, one.total) for one in table.lines] == [
        ("Expenses:Rent", "USD", "900.00"),
        ("Expenses:Groceries", "USD", "430.00"),
        ("Expenses:Gym", "USD", "45.00"),
        ("Expenses:Food:Dining", "USD", "12.00"),
        ("Expenses:Food", "USD", "8.00"),
        ("Expenses:Food:Dining", "INR", "700.00"),
    ]
    assert [(one.currency, one.total) for one in table.totals] == [("USD", "1395.00"), ("INR", "700.00")]
    assert CALLS["D1 a pivot of two currencies"]["v03"]["grandTotal"] == 2095


def test_d2_two_rows_of_one_cell_are_added(frames: dict[str, Frame]) -> None:
    """v0.3 kept the last: 0.20 of 10.10 and 0.20."""
    table = right(frames, "D2 two rows of one cell").pivot
    assert table is not None
    assert [(one.key, one.cells, one.total) for one in table.lines] == [
        ("A", ((0, "10.30"),), "10.30"),
        ("B", ((0, "5"),), "5"),
    ]
    assert table.totals[0].total == "15.30"
    assert CALLS["D2 two rows of one cell"]["v03"]["grandTotal"] == 5.2


def test_d3_balances_of_different_days_are_never_added(frames: dict[str, Frame]) -> None:
    for name in ("D3 balances of different days", "D3 a running total of balances"):
        call = CALLS[name]
        place = "/field" if call["fn"] == "appendTotal" else "/fields/0"
        assert refused(call["fn"], frames[call["input"]], **call["args"]) == ("NOT_ADDITIVE", place)
    table = right(frames, "D3 a pivot of balances").pivot
    assert table is not None
    # 479.90 + 50.00, -250.85 + 50.00, -0.35 + 50.00
    assert table.totals[0].cells == ((0, "529.90"), (1, "-200.85"), (2, "49.65"))
    assert [table.totals[0].total, *(one.total for one in table.lines)] == [None, None, None]
    assert (table.row_totals, table.column_totals) == (False, True)
    assert CALLS["D3 a pivot of balances"]["v03"]["grandTotal"] == 378.7


def test_d4_an_amount_not_known_is_left_out_never_zero(frames: dict[str, Frame]) -> None:
    total = records(right(frames, "D4 a total with amounts not known", unknown=2))[-1]
    assert amount(total, "account", "currency", "amount") == ("Total", "USD", "10")
    assert right(frames, "D4 groups with amounts not known", unknown=2).rows == (
        ("2026-01", "USD", "10"),
        ("2026-02", "USD", None),
    )
    assert CALLS["D4 groups with amounts not known"]["v03"][-1]["amount"] == "0"


def test_d5_two_keys_never_merge(frames: dict[str, Frame]) -> None:
    got = right(frames, "D5 keys that join to one text")
    assert [row[-1] for row in got.rows] == ["1", "2", "4", "8"]
    assert [one["amount"] for one in CALLS["D5 keys that join to one text"]["v03"]] == ["3", "12"]


def test_d6_a_sum_is_exact_at_any_length(frames: dict[str, Frame]) -> None:
    assert right(frames, "D6 a sum of 23 digits").rows == (("2026-01", "USD", "123456789012345678901.24"),)
    assert CALLS["D6 a sum of 23 digits"]["v03"] == [{"period": "2026-01", "amount": "123456789012345678900"}]
    table = right(frames, "D6 a pivot of 23 digits").pivot
    assert table is not None
    assert table.totals[0].total == "123456789012345678901.24"


def test_d7_no_row_has_no_total(frames: dict[str, Frame]) -> None:
    assert right(frames, "D7 a total of no rows").rows == ()
    assert len(CALLS["D7 a total of no rows"]["v03"]) == 1


def test_d8_a_column_named_twice_is_added_once(frames: dict[str, Frame]) -> None:
    got = right(frames, "D8 a column named twice")
    assert got.rows == (("2026-01", "USD", "520.10"), ("2026-02", "USD", "730.75"), ("2026-03", "USD", "-250.50"))
    assert CALLS["D8 a column named twice"]["v03"][0]["flow"] == "1040.2"


def test_d9_no_key_is_one_group(frames: dict[str, Frame]) -> None:
    assert right(frames, "D9 no key").rows == (("USD", "1000.35"),)
    assert len(CALLS["D9 no key"]["v03"]) == 7
