"""The `ledger` step where S2522's two reviews looked (fix round 1): wrong shapes of a step, the notes' counts, the
lines a card draws, and what no test held.

Spec: `design/specs/verticals/B-dashboards-core.md` B.3 and B.4 with its "As built". Every figure and count is worked
out by hand from the postings written here or from `ledger_support.BOOK`; today is 2026-12-14."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path
from typing import Any, override

import pytest

from app.measures.ledger import Ask, Measure, MeasuredRows, measured
from app.mirror.listing import MeasuredAccounts
from app.mirror.reader import Reader
from app.recipes import run_operation
from app.recipes.usecases.run import RunLimits
from tests.recipes.ledger_support import BOOK, KINDS, Book, board, card, rig, step, table, txn
from tests.recipes.run_support import GEN1, Rig, codes, fn, sql

pytestmark = [pytest.mark.op("dashboards.run"), pytest.mark.cap("CAP-DASH-LEDGER-STEP")]

BANK = {"under": ["Assets:Bank"]}
OPEN_ONLY = {"kind": ["Assets"], "include_closed": False}


@pytest.fixture
def r(tmp_path: Path) -> Rig:
    return rig(tmp_path)


# -- a step of a wrong shape (V1) --------------------------------------------------------------------------------------

SPEC: dict[str, Any] = {"measure": "flow", "by": ["account"], "accounts": {"kind": ["Expenses"]}, "every": "month"}
SPEC_KEYS = (
    "measure", "by", "account_level", "as_of", "from", "to", "every", "accounts", "future", "sign", "zeros", "where",
    "convert", "tree",
)  # fmt: skip
WRONG: tuple[Any, ...] = tuple(
    json.loads('[5, true, null, "x", "", 1.5, [], [5], [null], [[]], [{}], {}, {"x": 5}, {"measure": [5]}]')
)


def shapes() -> list[tuple[str, dict[str, Any]]]:
    """Every key of a `ledger` spec and of its `accounts`, and an argument of a function, with every wrong value: the
    parts of a step the format leaves to the catalog. A step's own keys of a wrong shape refuse the whole dashboard."""
    out: list[tuple[str, dict[str, Any]]] = []
    for wrong in WRONG:
        out += [(f"{key}={wrong!r}", step(**{**SPEC, key: wrong})) for key in SPEC_KEYS]
        out += [
            (f"accounts.{key}={wrong!r}", step(**{**SPEC, "accounts": {key: wrong}}))
            for key in ("kind", "under", "not_under", "self_only", "include_closed", "meta")
        ]
        out.append((f"count={wrong!r}", fn("s", "limit", "one", count=wrong)))
    return out


@pytest.mark.parametrize("check_only", [False, True])
def test_a_shared_step_of_any_wrong_shape_fails_its_card_alone(r: Rig, check_only: bool) -> None:
    """Must not pass: a 500, or the healthy card beside it lost. A hundred shapes at a time, each read by a card."""
    healthy = card("healthy", step(measure="flow", accounts={"under": ["Expenses:Gym"]}))
    every = shapes()
    assert len(every) == 14 * 21
    for at in range(0, len(every), 100):
        wrong = every[at : at + 100]
        steps = [{**shape, "id": f"s{n}"} for n, (_, shape) in enumerate(wrong)]
        cards = [card(f"c{n}", output=f"s{n}") for n in range(len(wrong))]
        doc = board(healthy, *cards, steps=[sql("one", "SELECT 1 AS x"), *steps])
        got = r.post("dashboards.run", {"document": doc, "check_only": check_only})
        assert got.status_code == 200, (got.text[:300], [name for name, _ in wrong])
        first, *others = got.json()["data"]["widgets"]
        assert first["status"] == "ok"
        assert all(one["issues"] for one in others if one["status"] == "error")


@pytest.mark.parametrize("wrong", [5, True, "x", [5]])
def test_accounts_that_are_no_object_are_located(r: Rig, wrong: object) -> None:
    doc = board(
        card("bad", output="s"), steps=[{"id": "s", "kind": "ledger", "ledger": {"measure": "flow", "accounts": wrong}}]
    )
    [got] = r.run(doc)["widgets"]
    assert (got["status"], [(i["code"], i["path"]) for i in got["issues"]]) == (
        "error",
        [("BAD_VALUE", "/steps/0/ledger/accounts")],
    )


@pytest.mark.parametrize("more", [{"where": None}, {"convert": None}, {"accounts": {"meta": None}}])
def test_a_key_not_built_is_refused_with_null_in_it_too(r: Rig, more: dict[str, Any]) -> None:
    assert codes(r.card(step(measure="flow", **more))) == ["NOT_BUILT_YET"]


# -- closed accounts (V2, V5) ------------------------------------------------------------------------------------------

EMPTIED = (
    txn("2026-01-10", ("Assets:Old", "100.00", "USD"), ("Income:Pay", "-100.00", "USD")),
    txn("2026-03-10", ("Assets:Old", "-100.00", "USD"), ("Assets:Main", "100.00", "USD")),
)


def test_a_flow_series_says_what_it_leaves_out_of_any_period(tmp_path: Path) -> None:
    """100.00 came in January and left in March: nothing over the range, and two rows' money."""
    r = rig(tmp_path, Book(txns=EMPTIED, closed={"Assets:Old": "2026-04-01"}))
    spec: dict[str, Any] = {"measure": "flow", "by": ["account"], "accounts": OPEN_ONLY, "start": "2026-01-01"}
    series = r.card(step(**spec, end="2026-03-31", every="month"))
    assert table(series, "period", "account", "flow") == [("2026-03", "Assets:Main", "100.00")]
    assert [(i["code"], i["args"]) for i in series["issues"]] == [("CLOSED_LEFT_OUT", {"count": 1})]
    assert codes(r.card(step(**spec, end="2026-03-31"))) == []  # in one period it nets to nothing


def test_the_count_of_closed_accounts_left_out_does_not_stop_where_the_rows_are_cut(tmp_path: Path) -> None:
    names = [f"Assets:A{n:03}" for n in range(101)]
    txns = [
        txn("2026-01-01", *((name, "1.00", "USD") for name in names), ("Assets:Old", "5.00", "USD")),
        txn("2026-05-01", ("Assets:Late", "7.00", "USD")),
    ]
    r = rig(tmp_path, Book(txns=txns, closed={"Assets:Old": "2026-02-01", "Assets:Late": "2026-06-01"}))
    one = step(
        measure="balance", by=["account"], every="day", start="2026-01-01", as_of="2026-07-01", accounts=OPEN_ONLY
    )
    got = r.card(one)
    assert len(got["frame"]["rows"]) == 10_000
    assert {i["code"]: i["args"]["count"] for i in got["issues"] if i["code"] != "ROWS_CAPPED"} == {
        "CLOSED_LEFT_OUT": 2
    }


def test_lines_of_an_account_with_no_row_are_not_said_to_be_included(tmp_path: Path) -> None:
    shoe = txn("2026-12-20", ("Assets:Shoe", "4.00", "USD"), ("Assets:Cash", "-4.00", "USD"))
    r = rig(tmp_path, Book(txns=(*BOOK, shoe), closed={"Assets:Shoe": "2027-02-01"}))
    spec: dict[str, Any] = {"measure": "balance", "by": ["account"], "as_of": "2026-12-21"}
    only = r.card(step(**spec, accounts={"under": ["Assets:Shoe"], "include_closed": False}))
    assert codes(only) == ["CLOSED_LEFT_OUT"]
    both = r.card(step(**spec, accounts={"under": ["Assets:Shoe", "Assets:Cash"], "include_closed": False}))
    assert [(i["code"], i["args"]["count"]) for i in both["issues"]] == [
        ("SCHEDULED_INCLUDED", 1),
        ("CLOSED_LEFT_OUT", 1),
    ]


def test_closed_is_by_a_close_at_any_date(tmp_path: Path) -> None:
    """As on Accounts: an account that closes in 2027 is a closed one today."""
    r = rig(tmp_path, Book(closed={"Assets:Bank:Old": "2027-06-30"}))
    got = r.card(step(measure="balance", accounts=BANK, as_of="2026-03-31"))
    assert table(got, "closed_included", "closed_accounts") == [("50.00", "1")]


def test_zeros_kept_give_no_row_to_a_closed_account_left_out(r: Rig) -> None:
    hidden = {**BANK, "include_closed": False}
    got = r.card(step(measure="balance", by=["account"], accounts=hidden, as_of="2026-03-31", zeros="keep"))
    assert table(got, "account") == [("Assets:Bank:Checking",)]


def test_an_account_with_no_kind_is_of_none(tmp_path: Path) -> None:
    book = Book(kinds={k: v for k, v in KINDS.items() if k != "Equity"})
    r = rig(tmp_path, book)
    got = r.card(step(measure="balance", by=["account_kind"], as_of="2026-01-01"))
    assert table(got, "account_kind", "balance") == [("Assets", "1670.00"), (None, "-1670.00")]
    every = {"kind": list(KINDS)}
    alone = r.card(step(measure="balance", accounts=every, as_of="2026-01-01"))
    assert table(alone, "balance") == [("1670.00",)]


# -- entries after today (V4, V6) --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("as_of", "start", "end", "count"),
    [
        ("2026-12-14", "2027-01-01", "2027-01-31", 1),  # only January's rent: the balance leaves nothing out
        ("2026-12-20", "2027-01-01", "2027-01-31", 2),  # and the rent of the 20th, not the groceries of the 28th
        ("2026-12-31", "2026-12-01", "2027-01-31", 3),  # the two ranges meet: each entry once
        ("2026-12-31", "2026-01-01", "2026-06-30", 2),  # the flow leaves nothing out
    ],
)
def test_the_entries_left_out_are_those_of_the_two_ranges(r: Rig, as_of: str, start: str, end: str, count: int) -> None:
    both = step(measure=["balance", "flow"], accounts=BANK, future="exclude", as_of=as_of, start=start, end=end)
    got = r.card(both)
    assert [(i["code"], i["args"]) for i in got["issues"]] == [("FUTURE_EXCLUDED", {"count": count})]


def test_a_flow_alone_leaves_out_only_its_own_days(r: Rig) -> None:
    """`to` is a flow's last day: the groceries of the 28th are past it, whatever `as_of` says."""
    one = step(
        measure="flow", accounts=BANK, future="exclude", start="2026-12-01", end="2026-12-20", as_of="2026-12-31"
    )
    assert [i["args"] for i in r.card(one)["issues"]] == [{"count": 1}]


def test_a_series_that_counts_later_entries_goes_on_to_its_end(r: Rig) -> None:
    rent = {"measure": "flow", "accounts": {"under": ["Expenses:Rent"]}, "every": "month"}
    got = r.card(step(**rent, start="2026-11-01", end="2027-01-31"))
    assert table(got, "period", "period_to", "flow") == [
        ("2026-12", "2026-12-31", "900.00"),
        ("2027-01", "2027-01-31", "900.00"),
    ]


@pytest.mark.parametrize("measure", ["flow", "balance"])
def test_a_series_without_later_entries_ends_today(r: Rig, measure: str) -> None:
    """So a bar's link (`period_from` to `period_to`) gives the bar's figure, and no bar stands for days to come."""
    ends = {"end": "2027-02-28"} if measure == "flow" else {"as_of": "2027-02-28"}
    spec: dict[str, Any] = {"measure": measure, "accounts": BANK, "every": "month", "zeros": "keep", **ends}
    got = r.card(step(**spec, start="2026-11-01", future="exclude"))
    assert table(got, "period", "period_from", "period_to") == [
        ("2026-11", "2026-11-01", "2026-11-30"),
        ("2026-12", "2026-12-01", "2026-12-14"),
    ]
    assert codes(got) == ["FUTURE_EXCLUDED"]
    later = r.card(step(**spec, start="2027-01-01", future="exclude"))
    assert (later["status"], codes(later)) == ("empty", ["FUTURE_EXCLUDED"])


def test_a_balance_series_that_starts_after_its_day_is_an_error(r: Rig) -> None:
    got = r.card(step(measure="balance", every="month", start="2026-05-01", as_of="2026-04-30"))
    assert (got["status"], [(i["code"], i["path"]) for i in got["issues"]]) == (
        "error",
        [("BAD_ARG", "/widgets/0/steps/0/ledger/from")],
    )


def test_a_series_of_both_needs_its_two_days_also_when_one_is_a_token(r: Rig) -> None:
    spec: dict[str, Any] = {"measure": ["flow", "balance"], "every": "month", "end": "{{period.to}}"}
    more: dict[str, Any] = {"params": [{"name": "y", "type": "number", "default": 2026}], "period": {"year": "y"}}

    def of(**days: str) -> dict[str, Any]:
        [got] = r.run(board(card("c", step(**spec, **days)), **more))["widgets"]
        return got

    alone, two, same = of(), of(as_of="2026-11-30"), of(as_of="{{period.to}}")
    assert [(g["status"], codes(g)) for g in (alone, two)] == [("error", ["BAD_VALUE"])] * 2
    assert same["status"] == "ok"
    doc = board(card("c", step(**spec)), **more)  # the checker says it too, before any value is known
    checked = r.post("dashboards.validate", {"document": doc}).json()["data"]["issues"]
    assert [i["code"] for i in checked if i["severity"] == "error"] == ["BAD_VALUE"]


# -- the lines a card draws (V7) ---------------------------------------------------------------------------------------

HELP = "Your ledger has {{lines.negated}}."


def lines(r: Rig, one: dict[str, Any], viz: dict[str, Any]) -> Any:
    [got] = r.run(board(card("k", one, helpText=HELP, visualization=viz)))["widgets"]
    assert got["status"] == "ok", got["issues"]
    found = got["help"]["lines_negated"]
    return None if found is None else [(one["amount"], one["currency"]) for one in found]


def columns(*keys: str) -> list[dict[str, str]]:
    return [{"key": key, "label": key} for key in keys]


@pytest.mark.parametrize("kind", ["table", "tree-table"])
def test_a_tables_lines_are_of_the_money_column_it_draws(r: Rig, kind: str) -> None:
    viz: dict[str, Any] = {"type": kind, **({"pathField": "account"} if kind == "tree-table" else {})}
    old = step(measure="balance", by=["account"], accounts={"under": ["Assets:Bank:Old"]}, as_of="2026-03-31")
    drawn = {**viz, "columns": columns("currency", "balance")}
    assert lines(r, old, drawn) == [("-50.00", "USD")]
    none = {**viz, "columns": columns("currency", "closed_accounts")}
    assert lines(r, old, none) is None
    two = {**viz, "columns": columns("balance", "closed_included")}
    assert lines(r, old, two) is None  # one sentence cannot say which is which


def test_a_chart_has_lines_only_of_a_frame_with_one_money_column(r: Rig) -> None:
    chart = {"type": "chart", "chartType": "bar"}
    assert lines(r, step(measure="flow", accounts={"under": ["Expenses:Gym"]}), chart) == [("-45.00", "USD")]
    assert lines(r, step(measure="balance", accounts={"under": ["Expenses:Gym"]}), chart) is None


# -- in the run --------------------------------------------------------------------------------------------------------


def test_a_shared_step_reads_the_dashboards_values_never_a_cards(r: Rig) -> None:
    def param(value: str) -> dict[str, Any]:
        options = [{"value": v, "label": v} for v in ("as_stored", "negated")]
        return {"name": "sign", "type": "select", "default": value, "options": options}

    shared = step("s", measure="flow", accounts={"under": ["Expenses:Gym"]}, sign="{{params.sign}}")
    doc = board(card("c", output="s", params=[param("negated")]), steps=[shared], params=[param("as_stored")])
    [got] = r.run(doc)["widgets"]
    assert table(got, "flow") == [("45.00",)]


def test_rows_with_no_room_left_are_an_error_never_empty(r: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run_operation, "RunLimits", lambda: RunLimits(frames_bytes=10))
    got = r.card(step(measure="flow", accounts={"kind": ["Expenses"]}))
    assert (got["status"], got["frame"], codes(got)) == ("error", None, ["BAD_ARG"])
    assert "do not fit in the memory" in json.dumps(got["issues"])


def test_the_columns_say_what_they_hold(r: Rig) -> None:
    got = r.card(step(measure=["flow", "balance"], by=["account", "account_kind"]))
    assert [(c["name"], c["type"], c["currency_column"]) for c in got["frame"]["columns"]] == [
        ("account", "account", None),
        ("account_kind", "text", None),
        ("currency", "text", None),
        ("flow", "money", "currency"),
        ("balance", "money", "currency"),
        ("closed_included", "money", "currency"),
        ("closed_accounts", "number", None),
    ]


# -- what a step reads and when it looks at the clock (V3, V9) ---------------------------------------------------------


class Counting(Reader):
    """A reader that counts its reads."""

    __slots__ = ("reads",)

    def __init__(self, path: str) -> None:
        super().__init__(path)
        self.reads = 0

    @override
    def _read[T](self, read: Callable[..., T]) -> Any:
        self.reads += 1
        return super()._read(read)


def asked(path: Path, tick: Callable[[], None], measures: Sequence[Measure], **more: Any) -> tuple[MeasuredRows, int]:
    """What `measured` answers on the mirror at `path`, and how many reads it made."""
    reader = Counting(str(path))
    accounts = reader.measured_accounts()
    assert isinstance(accounts, MeasuredAccounts)
    reader.reads = 0
    ask = Ask(tuple(measures), **more)
    return measured(ask, accounts, reader, ("USD",), date(2026, 12, 14), 10_000, tick), reader.reads


def test_a_balance_series_is_read_once_whatever_its_periods(tmp_path: Path) -> None:
    Book().build(tmp_path / GEN1)
    days: dict[str, Any] = {"as_of": date(2026, 12, 14), "end": date(2026, 12, 14), "start": date(2026, 1, 1)}
    counts = {
        every: asked(tmp_path / GEN1, lambda: None, ["balance"], every=every, **days)[1] for every in ("year", "day")
    }
    assert counts == {"year": 1, "day": 1}


def test_a_series_has_every_posting_of_a_day_its_last_day_too(tmp_path: Path) -> None:
    cash = [(d, n) for d, n in (("01-05", "1.00"), ("01-05", "2.00"), ("01-07", "4.00"), ("01-07", "8.00"))]
    r = rig(tmp_path, Book(txns=[txn(f"2026-{d}", ("Assets:Cash", n, "USD")) for d, n in cash], closed={}))
    got = r.card(step(measure="balance", every="day", start="2026-01-05", as_of="2026-01-07"))
    assert table(got, "period_to", "balance") == [
        ("2026-01-05", "3.00"),
        ("2026-01-06", "3.00"),
        ("2026-01-07", "15.00"),
    ]


def test_rows_that_just_fit_are_not_cut(tmp_path: Path) -> None:
    Book().build(tmp_path / GEN1)
    day = date(2026, 3, 31)
    ask = Ask(("balance",), as_of=day, end=day, by=("account",))
    reader = Reader(str(tmp_path / GEN1))
    accounts = reader.measured_accounts()
    assert isinstance(accounts, MeasuredAccounts)

    def of(limit: int) -> tuple[int, bool]:
        got = measured(ask, accounts, reader, ("USD",), date(2026, 12, 14), limit, lambda: None)
        return len(got.rows), got.cut

    # Checking, Old, Cash, Card, Opening, Salary, Groceries, Food and Dining
    assert (of(9), of(8)) == ((9, False), (8, True))


def test_a_series_looks_at_the_clock_before_each_period(tmp_path: Path) -> None:
    Book().build(tmp_path / GEN1)
    looks: list[int] = []

    def tick() -> None:
        looks.append(1)
        if len(looks) == 5:
            raise TimeoutError

    days: dict[str, Any] = {"as_of": date(2026, 12, 14), "end": date(2026, 12, 14), "start": date(2026, 1, 1)}
    with pytest.raises(TimeoutError):
        asked(tmp_path / GEN1, tick, ["balance"], every="day", **days)
    assert len(looks) == 5


def test_a_thousand_periods_and_no_more(r: Rig) -> None:
    spec: dict[str, Any] = {"measure": "flow", "every": "day", "accounts": {"under": ["Expenses:Gym"]}}
    assert r.card(step(**spec, start="2024-03-20", end="2026-12-14"))["status"] == "ok"  # 1,000 days
    over = r.card(step(**spec, start="2024-03-19", end="2026-12-14"))
    assert (over["status"], codes(over)) == ("error", ["BAD_ARG"])
