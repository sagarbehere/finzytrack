"""The `ledger` step where S2522's two reviews looked (fix round 1): wrong shapes of a step, the notes' counts, the
lines a card draws, and what no test held.

Spec: `design/specs/verticals/B-dashboards-core.md` B.3 and B.4 with its "As built". Every figure and count is worked
out by hand from the postings written here or from `ledger_support.BOOK`; today is 2026-12-14."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Any, override

import pytest

from app.domain.balances import HeldAt
from app.measures.facts import MetaIs, Where
from app.measures.ledger import Ask, Measure, MeasuredRows, measured
from app.measures.periods import Every, Period, split
from app.mirror.files import MirrorUnavailable
from app.mirror.listing import FEW_DAYS, LOOK_EVERY, MeasuredAccounts
from app.mirror.reader import Reader
from app.recipes import run_operation
from app.recipes.usecases.run import RunLimits, Stopped, _TimeUp  # pyright: ignore[reportPrivateUsage]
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
    """Every key of a `ledger` spec, of its `accounts` and of its `where`, what `meta` asks, and an argument of a
    function, with every wrong value: the parts of a step the format leaves to the catalog. A step's own keys of a
    wrong shape refuse the whole dashboard."""
    out: list[tuple[str, dict[str, Any]]] = []
    for wrong in WRONG:
        out += [(f"{key}={wrong!r}", step(**{**SPEC, key: wrong})) for key in SPEC_KEYS]
        out += [
            (f"accounts.{key}={wrong!r}", step(**{**SPEC, "accounts": {key: wrong}}))
            for key in ("kind", "under", "not_under", "self_only", "include_closed", "meta")
        ]
        out += [
            (f"where.{key}={wrong!r}", step(**{**SPEC, "where": {key: wrong}}))
            for key in ("payee_contains", "narration_contains", "tag", "link", "meta")
        ]
        out += [
            (f"{part}.meta {asked}", step(**{**SPEC, part: {"meta": asked}}))
            for part in ("accounts", "where")
            for asked in ({"city": wrong}, {"maturity-date": wrong}, {"maturity-date": {"after": wrong}})
        ]
        out.append((f"count={wrong!r}", fn("s", "limit", "one", count=wrong)))
    return out


@pytest.mark.parametrize("check_only", [False, True])
def test_a_shared_step_of_any_wrong_shape_fails_its_card_alone(r: Rig, check_only: bool) -> None:
    """Must not pass: a 500, or the healthy card beside it lost. A hundred shapes at a time, each read by a card."""
    healthy = card("healthy", step(measure="flow", accounts={"under": ["Expenses:Gym"]}))
    every = shapes()
    assert len(every) == 14 * 32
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


@pytest.mark.parametrize("more", [{"convert": None}, {"tree": None}])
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


@pytest.mark.parametrize("future", ["include", "exclude"])
@pytest.mark.parametrize("measure", [["balance", "flow"], ["balance"], ["flow"]])
def test_the_calendars_two_ends_are_days_as_others(r: Rig, measure: list[str], future: str) -> None:
    """V10. Must not pass: a 500 on 9999-12-31, or on 0001-01-01."""
    cards: list[dict[str, Any]] = []
    for every in (None, "day", "week", "month", "quarter", "year"):
        for start, end in (("9999-12-30", "9999-12-31"), ("0001-01-01", "0001-01-02"), ("0001-01-01", "9999-12-31")):
            spec: dict[str, Any] = {"measure": measure, "future": future, "as_of": end, "accounts": BANK}
            spec |= {"every": every} if every else {}
            spec |= {"start": start} if every or measure != ["balance"] else {}
            spec |= {"end": end} if measure != ["balance"] else {}
            cards.append(card(f"c{len(cards)}", step(**spec)))
    got = r.post("dashboards.run", {"document": board(*cards)})
    assert got.status_code == 200, got.text[:300]
    far = r.card(step(measure=measure, future=future, as_of="9999-12-31", accounts=BANK))
    if "balance" in measure:  # 1,205.00 today, less 910.00 in December and the rent of 2027
        assert table(far, "balance") == [("-605.00" if future == "include" else "1205.00",)]


def test_an_entry_on_the_balances_own_day_is_left_out_once(r: Rig) -> None:
    """The rent of the 20th is of the balance's day and in the flow's month; the groceries of the 28th in the month."""
    both = step(
        measure=["balance", "flow"], accounts=BANK, future="exclude",
        as_of="2026-12-20", start="2026-12-01", end="2026-12-31",
    )  # fmt: skip
    assert [i["args"] for i in r.card(both)["issues"]] == [{"count": 2}]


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


def test_a_column_that_is_not_shown_gives_no_lines(r: Rig) -> None:
    old = step(measure="balance", by=["account"], accounts={"under": ["Assets:Bank:Old"]}, as_of="2026-03-31")
    tree: dict[str, Any] = {"type": "tree-table", "pathField": "account"}
    balance, closed = columns("balance", "closed_included")
    assert lines(r, old, {**tree, "columns": [balance, {**closed, "hidden": True}]}) == [("-50.00", "USD")]
    assert lines(r, old, {**tree, "columns": [{**balance, "hidden": True}]}) is None
    assert lines(r, old, {**tree, "columns": [{**balance, "hidden": False}]}) == [("-50.00", "USD")]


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
        ("account_label", "text", None),
        ("label_parts", "text_list", None),
        ("account_kind", "text", None),
        ("currency", "text", None),
        ("flow", "money", "currency"),
        ("balance", "money", "currency"),
        ("closed_included", "money", "currency"),
        ("closed_accounts", "number", None),
    ]


def test_a_card_that_failed_later_still_says_what_its_step_counted(r: Rig) -> None:
    main = step("main", measure="balance", accounts=BANK, as_of="2026-12-31")
    got = r.card(main, fn("f", "sortBy", "main", field="none"))
    assert (got["status"], codes(got)) == ("error", ["BAD_ARG", "SCHEDULED_INCLUDED"])


def test_lines_the_answer_has_no_room_for_are_not_given(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """As the answer's room grows, the forty rows fit first and their lines after them, never past the room."""
    legs = [(f"Expenses:A{n}", "1.00", "USD") for n in range(40)]
    r = rig(tmp_path, Book(txns=[txn("2026-01-01", *legs)], closed={}))
    doc = board(card("k", step(measure="flow", by=["account"]), helpText=HELP))
    seen: list[tuple[bool, bool]] = []
    for size in range(1000, 4600, 200):
        monkeypatch.setattr(run_operation, "RunLimits", lambda size=size: RunLimits(answer_bytes=size))
        [one] = r.run(doc)["widgets"]
        seen.append((one["frame"]["truncated"], one["help"]["lines_negated"] is not None))
    assert list(dict.fromkeys(seen)) == [(True, False), (False, False), (False, True)]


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


def long_book(tmp_path: Path) -> Reader:
    """30 days of 100 payments, 6,000 postings of 11 accounts; a row of the running sums for each of their levels."""
    pays = [
        txn(f"2026-01-{day:02}", (f"Expenses:A{n % 10}", "1.00", "USD"), ("Assets:Cash", "-1.00", "USD"))
        for day in range(1, 31)
        for n in range(100)
    ]
    Book(txns=pays, closed={}).build(tmp_path / GEN1)
    return Reader(str(tmp_path / GEN1))


def test_a_series_holds_one_period_and_looks_at_the_stop_while_it_reads(tmp_path: Path) -> None:
    """V11. Counted, never timed: what each period is given is at most one figure for an account and commodity (13
    accounts and roots), and between two looks at the stop at most `LOOK_EVERY` rows are read."""
    reader = long_book(tmp_path)
    names = ["Assets", "Assets:Cash", "Expenses", *(f"Expenses:A{n}" for n in range(10))]
    days = [f"2026-01-{day:02}" for day in range(1, 31)]
    sizes: list[int] = []
    looks: list[int] = []

    def each(changed: Mapping[tuple[str, str], HeldAt]) -> bool:
        sizes.append(len(changed))
        return True

    assert reader.held_over(names, days, each, lambda: looks.append(1)) is None
    assert sizes == [13] * 30
    rows = 4 * 100 * 29  # after the first day: two postings of two levels each
    assert len(looks) >= rows // LOOK_EVERY > 0


@pytest.mark.parametrize(
    ("first", "count", "wanted"),
    [(date(2026, 1, 1), 5, 3), (date(2026, 1, 1), 30, 3), (date(2026, 1, 25), 20, 10)],
    ids=["by the index", "in the one pass", "after the last posting"],
)
def test_a_series_stops_reading_once_no_period_is_wanted(tmp_path: Path, first: date, count: int, wanted: int) -> None:
    reader = long_book(tmp_path)
    given: list[int] = []

    def each(changed: Mapping[tuple[str, str], HeldAt]) -> bool:
        given.append(len(changed))
        return len(given) < wanted

    days = [(first + timedelta(days=n)).isoformat() for n in range(count)]
    assert reader.held_over(["Assets:Cash"], days, each, lambda: None) is None
    assert len(given) == wanted


class Periods(Reader):
    """A reader that counts the periods whose balances it gave."""

    __slots__ = ("given",)

    @override
    def held_over(
        self,
        accounts: Sequence[str],
        days: Sequence[str],
        each: Callable[[Mapping[tuple[str, str], HeldAt]], bool],
        look: Callable[[], None],
    ) -> MirrorUnavailable | None:
        self.given = 0

        def counted(changed: Mapping[tuple[str, str], HeldAt]) -> bool:
            self.given += 1
            return each(changed)

        return super().held_over(accounts, days, counted, look)


class Drawn(list[Period]):
    """Periods that count how many times one was taken."""

    taken = 0

    @override
    def __iter__(self) -> Iterator[Period]:
        for one in super().__iter__():
            self.taken += 1
            yield one


@pytest.mark.parametrize("every", ["week", "day"])
def test_a_balance_series_whose_rows_are_full_is_read_no_further(tmp_path: Path, every: Every) -> None:
    """Five weeks by the index and thirty days in one pass: the second period is past the one row there is room for."""
    long_book(tmp_path)
    reader = Periods(str(tmp_path / GEN1))
    accounts = reader.measured_accounts()
    assert isinstance(accounts, MeasuredAccounts)
    last = date(2026, 1, 30)
    ask = Ask(("balance",), as_of=last, end=last, start=date(2026, 1, 1), every=every, under=("Assets:Cash",))
    got = measured(ask, accounts, reader, ("USD",), date(2026, 12, 14), 1, lambda: None)
    assert (len(got.rows), got.cut, reader.given) == (1, True, 2)


def test_a_flow_series_whose_rows_are_full_goes_through_no_more_periods(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reader = long_book(tmp_path)
    accounts = reader.measured_accounts()
    assert isinstance(accounts, MeasuredAccounts)
    first, last = date(2026, 1, 1), date(2026, 1, 30)
    periods = Drawn(split(first, last, "day"))

    def drawn(_: object) -> Drawn:
        return periods

    monkeypatch.setattr("app.measures.ledger._Rows.periods", drawn)
    ask = Ask(("flow",), as_of=last, end=last, start=first, every="day", under=("Assets:Cash",))

    def taken(limit: int) -> int:
        periods.taken = 0
        measured(ask, accounts, reader, ("USD",), date(2026, 12, 14), limit, lambda: None)
        return periods.taken

    # with room for one row, the 28 days after the second are taken neither for their rows nor for their labels
    assert taken(30) - taken(1) == 2 * 28


@pytest.mark.parametrize("ends", [_TimeUp, Stopped])
def test_a_stop_inside_the_one_pass_ends_the_run_and_the_deadline_the_card(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ends: type[Exception]
) -> None:
    """All 300 postings are of the last of 14 days, so past some twenty looks for the steps, the cards and the days,
    the hundredth can only be the read's own."""
    legs = [("Assets:Cash", "1.00", "USD")] * 300
    r = rig(tmp_path, Book(txns=[txn("2026-01-14", *legs)], closed={}))
    one = step(measure="balance", every="day", start="2026-01-01", as_of="2026-01-14")
    doc = board(card("c", one))
    monkeypatch.setattr("app.mirror.listing.LOOK_EVERY", 3)
    looks: list[int] = []
    stop_at = [0]

    def tick(_: object) -> None:
        looks.append(1)
        if len(looks) == stop_at[0]:
            raise ends

    monkeypatch.setattr("app.recipes.usecases.run._Steps.tick", tick)
    [whole] = r.run(doc)["widgets"]
    assert table(whole, "period_to", "balance") == [("2026-01-14", "300.00")]
    looks.clear()
    stop_at[0] = 100
    if ends is Stopped:
        assert r.refused(doc)[1]["code"] == "MIRROR_UNAVAILABLE"
    else:  # S2524: the time is up for this card, and those done before it are answered
        assert [codes(one) for one in r.run(doc)["widgets"]] == [["RUN_DEADLINE"]]
    assert len(looks) == 100


@pytest.mark.parametrize("day", [1, FEW_DAYS, FEW_DAYS + 1])
def test_the_two_reads_of_a_series_give_the_same_sums(tmp_path: Path, day: int) -> None:
    """Few days by the index, more by one pass: the figures at the last day are the ledger's either way."""
    reader = long_book(tmp_path)
    held: dict[tuple[str, str], str] = {}

    def each(changed: Mapping[tuple[str, str], HeldAt]) -> bool:
        held.update({key: one.end.units for key, one in changed.items()})
        return True

    names = ["Assets:Cash", "Expenses", "Expenses:A3"]
    assert reader.held_over(names, [f"2026-01-{n:02}" for n in range(1, day + 1)], each, lambda: None) is None
    assert held == {
        ("Assets:Cash", "USD"): f"-{day * 100}.00",
        ("Expenses", "USD"): f"{day * 100}.00",
        ("Expenses:A3", "USD"): f"{day * 10}.00",
    }


def spoiled(tmp_path: Path, sql_: str) -> Reader:
    reader = long_book(tmp_path)
    con = sqlite3.connect(tmp_path / GEN1)
    con.execute(sql_)
    con.commit()
    con.close()
    return reader


@pytest.mark.parametrize("days", [1, 30])
@pytest.mark.parametrize("column", ["units", "cleared_units"])
def test_a_running_sum_that_is_no_amount_is_no_mirror(tmp_path: Path, column: str, days: int) -> None:
    last = "(SELECT MAX(posting_id) FROM m_running_balances WHERE date = '2026-01-01')"
    change = f"UPDATE m_running_balances SET {column} = '1E+3' WHERE posting_id = {last}"  # noqa: S608 (fixed texts)
    reader = spoiled(tmp_path, change + ("" if days == 1 else " + 4000"))
    got = reader.held_over(
        ["Assets:Cash"], [f"2026-01-{n:02}" for n in range(1, days + 1)], lambda _: True, lambda: None
    )
    assert isinstance(got, MirrorUnavailable)
    assert got.reason == "not_a_mirror"


def test_running_sums_out_of_the_loads_order_are_no_mirror(tmp_path: Path) -> None:
    """The one pass takes the last row of a period for its last: rows in another order would give a wrong balance."""
    swap = "UPDATE m_running_balances SET posting_id = 6001 - posting_id"
    reader = spoiled(tmp_path, swap)
    got = reader.held_over(["Assets:Cash"], [f"2026-01-{n:02}" for n in range(1, 31)], lambda _: True, lambda: None)
    assert isinstance(got, MirrorUnavailable)


def test_postings_out_of_date_order_are_no_mirror(tmp_path: Path) -> None:
    reader = spoiled(tmp_path, "UPDATE m_postings SET transaction_date = '2026-02-01' WHERE posting_id = 1")
    got = reader.measured_accounts()
    assert isinstance(got, MirrorUnavailable)
    assert got.reason == "not_a_mirror"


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


def test_a_series_keeps_the_currency_that_did_not_move(tmp_path: Path) -> None:
    """5.00 EUR came on the 1st and only dollars move after it: each later day still holds them."""
    days = [txn(f"2026-01-{d:02}", ("Assets:Cash", "1.00", "USD")) for d in range(2, 21)]
    r = rig(tmp_path, Book(txns=[txn("2026-01-01", ("Assets:Cash", "5.00", "EUR")), *days], closed={}))
    spec: dict[str, Any] = {"measure": "balance", "every": "day", "start": "2026-01-01"}
    for count in (3, 20):  # by the index, and by the one pass
        got = table(r.card(step(**spec, as_of=f"2026-01-{count:02}")), "currency", "balance")
        assert [row for row in got if row[0] == "EUR"] == [("EUR", "5.00")] * count


def test_rows_cut_where_a_period_ends_are_said_to_be_cut(tmp_path: Path) -> None:
    Book().build(tmp_path / GEN1)
    days: dict[str, Any] = {"as_of": date(2026, 2, 28), "end": date(2026, 2, 28), "start": date(2026, 1, 1)}
    reader = Reader(str(tmp_path / GEN1))
    accounts = reader.measured_accounts()
    assert isinstance(accounts, MeasuredAccounts)
    ask = Ask(("balance",), by=("account",), every="month", **days)  # Checking, Old and Opening in each month
    cuts = {
        limit: measured(ask, accounts, reader, ("USD",), date(2026, 12, 14), limit, lambda: None).cut
        for limit in (3, 5, 6)
    }
    assert cuts == {3: True, 5: True, 6: False}


def test_running_sums_that_cannot_be_read_give_no_figure(tmp_path: Path) -> None:
    r = rig(tmp_path)
    con = sqlite3.connect(r.mirror / GEN1)
    con.execute("UPDATE m_running_balances SET units = 'x'")
    con.commit()
    con.close()
    status, error = r.refused(board(card("c", step(measure="balance"))))
    assert (status >= 500, error["code"]) == (True, "MIRROR_UNAVAILABLE")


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


def test_a_flow_looks_at_the_stop_while_it_reads_groups_and_sorts(tmp_path: Path) -> None:
    """S2533 V3. Counted, never timed: 30,000 postings of 5 tags, each payee its own, are read in 3 looks, grouped,
    typed, added and sorted in many more; a stop at any look ends it there."""
    pays = [
        txn("2026-01-01", ("Expenses:A", "1", "USD"), payee=f"P{n:05}", tags=("a", "b", "c", "d", "e"))
        for n in range(30_000)
    ]
    Book(txns=pays, closed={}).build(tmp_path / GEN1)
    day = date(2026, 1, 1)
    looks: list[int] = []
    asked(tmp_path / GEN1, lambda: looks.append(1), ["flow"], as_of=day, end=day, by=("payee", "tag"), keys=("city",))
    # read 3, grouped 30, typed 150 (twice), put together, added and sorted 150 each, and the 10,000 rows with room
    assert len(looks) >= 3 + 30 + 2 * 150 + 3 * 150 + 10

    looks.clear()
    reader = Reader(str(tmp_path / GEN1))
    found = reader.dated_amounts(["Expenses:A"], "2026-01-01", "2026-01-01", look=lambda: looks.append(1))
    assert not isinstance(found, MirrorUnavailable)
    assert (len(found), len(looks)) == (30_000, 30_000 // LOOK_EVERY)

    looks.clear()
    where = Where(meta=(MetaIs("city", values=("x",)),))
    later = date(2026, 12, 31)
    pays = [txn("2026-12-20", ("Expenses:A", "1", "USD")) for _ in range(5_000)]
    Book(txns=pays, closed={}).build(tmp_path / "gen-2.db")
    asked(tmp_path / "gen-2.db", lambda: looks.append(1), ["flow"], as_of=later, end=later, exclude=True, where=where)
    assert len(looks) == 5 + 1  # those left out are counted, and the one period

    class Stopped(Exception):
        pass

    for at in (1, 3, 20, 100, 250, 400, 550, 700, len(looks)):
        left = iter(range(at - 1))

        def stop(left: Iterator[int] = left) -> None:
            if next(left, None) is None:
                raise Stopped

        with pytest.raises(Stopped):
            asked(tmp_path / GEN1, stop, ["flow"], as_of=day, end=day, by=("payee", "tag"), keys=("city",))
