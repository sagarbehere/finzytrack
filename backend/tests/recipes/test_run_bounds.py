"""Every cap of a run, at its limit and one past it (S2512's Brief, "One cap per input and per run"; S2514's; IMP-0146).
The use case is given small limits here; `test_the_limits_are_the_briefs` holds the product's."""

# ruff: noqa: S608 (the statements are fixed texts, joined here)

from __future__ import annotations

import json
import sqlite3
import sys
import time
from bisect import bisect_left
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.mirror.apart import SqlChildren
from app.mirror.listing import Choices
from app.mirror.query import SLOT
from app.mirror.reader import Reader
from app.mirror.run_apart import NoAnswer, RunSql
from app.recipes.core import functions
from app.recipes.core.issues import Code, issue
from app.recipes.core.limits import MAX_WIDGETS
from app.recipes.usecases import run as run_module
from app.recipes.usecases.check import MAX_DEPTH, check_value, issue_size
from app.recipes.usecases.contained import Contained
from app.recipes.usecases.run import ISSUES_PART, Asked, CardRun, Ran, RunLimits, Stopped, run
from tests.recipes.run_support import GEN1, Rig, board, card, fn, make, many_cells, sql

ONE_COLUMN = {"name": "x", "type": "number", "currency_column": None, "day_column": None, "additive": False}
"""The column of `rows`, as the answer has it."""

pytestmark = [pytest.mark.cap("CAP-DASH-RUN"), pytest.mark.inv("INV-10")]


class Clock:
    """Seconds that pass only when told."""

    def __init__(self) -> None:
        self.at = 0.0

    def __call__(self) -> float:
        return self.at


@pytest.fixture
def path(tmp_path: Path) -> Path:
    make(tmp_path / GEN1)
    return tmp_path / GEN1


def ran(
    path: Path,
    doc: dict[str, Any],
    limits: RunLimits | None = None,
    clock: Callable[[], float] | None = None,
    stopped: Callable[[], bool] = lambda: False,
    params: Mapping[str, str | int | bool] | None = None,
    widgets: frozenset[str] | None = None,
) -> Ran:
    choices = Reader(str(path)).choices()
    assert isinstance(choices, Choices)
    clock = clock or Clock()
    limits = limits or RunLimits()
    asked = Asked(widgets=widgets, params=params or {})
    return run(
        check_value(doc), (), asked, choices, str(path), SqlChildren().until(stopped), date(2026, 12, 29),
        limits, clock() + limits.run_s, clock, Contained(),
    )  # fmt: skip


def told(ran: Ran) -> list[tuple[str, list[str]]]:
    """Each card's status, and the codes it says."""
    return [(one.status, [i.code.value for i in one.issues]) for one in ran.cards]


def rows(n: int, cell: str = "x") -> str:
    return f"WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n WHERE x < {n}) SELECT {cell} AS x FROM n"


def test_the_limits_are_the_briefs() -> None:
    assert RunLimits() == RunLimits(
        run_s=60.0, query_s=30.0, statements=200, rows=10_000, frames_bytes=64 << 20, answer_bytes=64 << 20,
        options=200_000,
        card_issues=20,
    )  # fmt: skip


def test_statements_in_one_run_a_shared_one_counted_once(path: Path) -> None:
    shared = [sql(f"s{i}", "SELECT 1 AS x") for i in range(3)]
    cards = [card(f"c{i}", fn(f"f{i}", "firstRow", f"s{i % 3}")) for i in range(6)]
    limits = RunLimits(statements=3)
    assert [c.status for c in ran(path, board(*cards, steps=shared), limits).cards] == ["ok"] * 6
    more = board(*cards, card("one", sql("m", "SELECT 1 AS x")), steps=shared)
    got = ran(path, more, limits)  # S2524: the last card's, and no other's
    assert told(got) == [("ok", [])] * 6 + [("error", ["TOO_MANY"])]
    assert got.cards[-1].issues[0].args == {"count": 4, "limit": 3, "what": "SQL statements to run at once"}
    assert ran(path, more, limits, widgets=frozenset({"one"})).cards[0].status == "ok"  # only what the run runs


def test_many_fast_steps_stop_at_the_deadline(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    seen: list[float] = []
    real = RunSql.query

    def slow(self: RunSql, *args: Any, **kwargs: Any) -> Any:
        seen.append(min(kwargs["timeout_s"], kwargs["until"] - clock.at))
        got = real(self, *args, **kwargs)
        clock.at += 1  # after it: the thread that ends a slow query reads this clock too, and the last one ends at 60
        return got

    monkeypatch.setattr(RunSql, "query", slow)
    doc = board(*(card(f"c{i}", sql(f"s{i}", "SELECT 1 AS x")) for i in range(200)))
    assert told(ran(path, doc, clock=clock)) == [("ok", [])] * 60 + [("error", ["RUN_DEADLINE"])] * 140  # S2524
    assert len(seen) == 60
    assert seen[0] == 30.0  # one query's own limit
    assert seen[-1] == 1.0  # what is left of the run


def test_functions_alone_stop_at_the_deadline(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    real = functions.apply
    calls: list[str] = []

    def slow(fn_: str, *args: Any) -> Any:
        calls.append(fn_)
        clock.at += 1
        return real(fn_, *args)

    monkeypatch.setattr(functions, "apply", slow)
    steps = [sql("s0", "SELECT 1 AS x"), *(fn(f"s{i}", "firstRow", f"s{i - 1}") for i in range(1, 50))]
    assert told(ran(path, board(card("c", *steps)), RunLimits(run_s=5), clock)) == [("error", ["RUN_DEADLINE"])]
    assert len(calls) == 5


def test_a_slow_query_is_its_cards_and_the_runs_end_is_the_runs(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def times_out(self: RunSql, *args: Any, **kwargs: Any) -> Any:
        return NoAnswer("timeout")

    monkeypatch.setattr(RunSql, "query", times_out)
    doc = board(card("a", sql("s", "SELECT 1 AS x")))
    (one,) = ran(path, doc).cards
    assert (one.status, [i.code.value for i in one.issues], one.issues[0].args) == (
        "error",
        ["RUN_TIMEOUT"],
        {"seconds": 30},
    )
    assert told(ran(path, doc, RunLimits(run_s=10))) == [("error", ["RUN_DEADLINE"])]


def test_a_query_without_end_is_stopped_in_time(path: Path) -> None:
    (one,) = ran(path, board(card("a", sql("s", ENDLESS))), RunLimits(query_s=0.2), time.monotonic).cards
    assert [i.code.value for i in one.issues] == ["RUN_TIMEOUT"]


ENDLESS = "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n) SELECT count(*) AS x FROM n"


def test_a_workspace_that_closed_stops_the_run_in_a_query_too(path: Path) -> None:
    started = time.monotonic()
    with pytest.raises(Stopped):
        ran(path, board(card("a", sql("s", ENDLESS))), stopped=lambda: time.monotonic() > started + 0.5)
    assert time.monotonic() - started < 15  # never the query's 30 s
    started = time.monotonic()
    with pytest.raises(Stopped):  # nor called the run's end when less than a query's time was left
        ran(
            path, board(card("a", sql("s", ENDLESS))), RunLimits(run_s=20),
            stopped=lambda: time.monotonic() > started + 0.5,
        )  # fmt: skip


def test_the_parameters_of_each_card_are_read_within_the_time(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """RT-L1: long lists of accounts, many parameters, many cards."""
    clock = Clock()
    real = run_module.resolve
    read: list[int] = []

    def slow(*args: Any, **kwargs: Any) -> Any:
        read.append(1)
        clock.at += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(run_module, "resolve", slow)
    doc = board(*(card(f"c{i}", sql("s", "SELECT 1 AS x")) for i in range(9)))
    assert told(ran(path, doc, RunLimits(run_s=5), clock)) == [("error", ["RUN_DEADLINE"])] * 9
    assert len(read) == 5


def test_a_process_that_gives_no_answer_is_its_cards_error_never_empty(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = RunSql.query

    def fails(self: RunSql, passed: Any, *args: Any, **kwargs: Any) -> Any:
        return NoAnswer("failed") if "'bad'" in passed.sql else real(self, passed, *args, **kwargs)

    monkeypatch.setattr(RunSql, "query", fails)
    doc = board(card("a", sql("s", "SELECT 'bad' AS x")), card("b", sql("t", "SELECT 1 AS x")))
    a, b = ran(path, doc).cards
    assert (a.status, a.frame, b.status) == ("error", None, "ok")
    assert [(i.code.value, i.path) for i in a.issues] == [("SQL_REFUSED", "/widgets/0/steps/0/sql")]
    assert "stopped before it had answered" in str(a.issues[0].args["what"])


def test_a_long_text_in_the_ledger_breaks_no_card(path: Path) -> None:
    """V2-F1, V2-F2: a text over 8 KiB in a column a card reads, and a long name in a pattern."""
    con = sqlite3.connect(path)
    con.execute("UPDATE m_postings SET transaction_narration = ? WHERE posting_id = 1", ("न" * 5_000,))
    con.commit()
    con.close()
    account = "Expenses:घर-और-किराना-सब्ज़ी-बाज़ार-मासिक-ख़र्च"
    doc = board(
        card("a", sql("s", "SELECT transaction_narration AS n FROM r_postings ORDER BY posting_id")),
        card("b", sql("t", "SELECT count(*) AS n FROM r_postings WHERE :a LIKE :a || '%'")),
        params=[{"name": "a", "type": "select", "default": account}],
    )
    a, b = ran(path, doc).cards
    assert (a.status, len(str(a.rows[0][0])), len(a.rows)) == ("ok", 5_000, 4)
    assert (b.status, b.rows) == ("ok", [["4"]])


def test_all_frames_share_one_memory(path: Path) -> None:
    """A function's rows count too: many steps over one full frame never hold more than the run may."""
    text = rows(1000)
    one = ran(path, board(card("a", sql("s", text)))).cards[0]
    assert (one.status, len(one.rows)) == ("ok", 1000)
    # room for two frames and a little more: the third card's is cut, the fourth has none left
    doc = board(*(card(f"c{i}", sql(f"s{i}", text)) for i in range(4)))
    first, second, third, fourth = ran(path, doc, RunLimits(frames_bytes=200_000)).cards
    assert (first.truncated, second.truncated, third.truncated) == (False, False, True)
    assert 0 < len(third.rows) < 1000
    assert (fourth.status, fourth.rows) == ("error", ())
    limits = RunLimits(frames_bytes=130_000)
    steps = [sql("s0", text), *(fn(f"s{i}", "sortBy", f"s{i - 1}", field="x") for i in range(1, 40))]
    (chain,) = ran(path, board(card("c", *steps)), limits).cards
    assert (chain.status, [i.code.value for i in chain.issues]) == ("error", ["BAD_ARG"])


def test_each_query_is_given_the_memory_that_is_left(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    given: list[int] = []
    real = RunSql.query

    def spy(self: RunSql, *args: Any, **kwargs: Any) -> Any:
        given.append(kwargs["room"])
        return real(self, *args, **kwargs)

    monkeypatch.setattr(RunSql, "query", spy)
    shared = [sql(f"s{i}", rows(100)) for i in range(3)]
    ran(path, board(*(card(f"c{i}", output=f"s{i}") for i in range(3)), steps=shared))
    assert given == [RunLimits().frames_bytes // 2] * 3  # S2524: one shared step takes at most half too
    given.clear()
    ran(path, board(card("c", fn("f", "firstRow", "s0")), steps=shared[:1]))
    assert given == [RunLimits().frames_bytes]
    given.clear()  # S2524: a card's own steps have half of it while others run too, and all alone
    ran(path, board(*(card(f"c{i}", sql(f"s{i}", rows(100))) for i in range(2))))
    ran(path, board(card("c", sql("s", rows(100)))))
    assert given == [RunLimits().frames_bytes // 2] * 2 + [RunLimits().frames_bytes]


def test_no_answer_is_larger_than_the_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """RT-H2, RT-L2: the names of an empty frame's columns, filled help, values, issues at long places: over HTTP."""
    limit = 400_000
    monkeypatch.setattr("app.recipes.run_operation.RunLimits", lambda: RunLimits(answer_bytes=limit))
    rig = Rig(tmp_path)
    names = ", ".join(f'1 AS "{chr(1) * 200}{i}"' for i in range(20))
    empty = board(*(card(f"c{i}", output="s") for i in range(50)), steps=[sql("s", f"SELECT {names} WHERE 0")])
    long = {"name": "p", "type": "select", "default": "\u0001" * 1000}
    helped = board(
        *(card(f"c{i}", sql("s", "SELECT 1 AS x"), helpText="{{params.p}}" * 40) for i in range(50)), params=[long]
    )
    own = {"name": "p", "type": "select", "inherits": True}
    valued = board(*(card(f"c{i}", sql("s", "SELECT 1 AS x"), params=[own]) for i in range(80)), params=[long])
    columns = {f"{chr(1) * 150}{i}": "number" for i in range(30)}
    wrong = ", ".join(f"'x' AS \"{name}\"" for name in columns)
    mistaken = board(
        *(card(f"c{i}", output="s") for i in range(200)), steps=[sql("s", f"SELECT {wrong}", columns=columns)]
    )
    sizes: list[int] = []
    for doc in (empty, helped, valued, mistaken):
        r = rig.post("dashboards.run", {"document": doc})
        assert r.status_code in (200, 422)
        sizes.append(len(r.content))
        if r.status_code == 200:
            assert all(one["issues"] for one in r.json()["data"]["widgets"] if one["status"] == "error")
    assert max(sizes[:3]) <= limit
    assert sizes[3] <= limit + 200 * 5_000  # each card says at least one issue, whatever the share of a tiny limit


def test_the_share_for_issues_holds_the_longest_one() -> None:
    """One issue's place has at most 64 parts of 64 characters, each written in six bytes (`MAX_DEPTH`, `MAX_PART`)."""
    share = RunLimits().answer_bytes // ISSUES_PART // MAX_WIDGETS
    found = issue(Code.BAD_ARG, tuple("\u0001" * 80 for _ in range(MAX_DEPTH)), rule="\u0001" * 200)
    assert issue_size(replace(found, widget="\u0001" * 120, step="\u0001" * 120)) < share


def test_the_last_row_fits_exactly_or_not_at_all(path: Path) -> None:
    doc = board(card("a", sql("s", rows(50)), fn("f", "sortBy", "s", field="x")))

    def kept(**limits: int) -> int:
        return len(ran(path, doc, RunLimits(**limits)).cards[0].rows)

    cells = [str(n) for n in range(1, 51)]
    row = SLOT + sys.getsizeof((1,))
    both = 50 * (2 * row + sys.getsizeof(1))  # the query's rows and cells, then the function's rows over those cells
    assert (kept(frames_bytes=both), kept(frames_bytes=both - 1)) == (50, 49)
    doc = board(card("a", output="s"), steps=[sql("s", rows(50))])
    column = len(json.dumps([ONE_COLUMN]))
    frame = column + sum(len(json.dumps([c])) + 1 for c in cells)
    exact = bisect_left(range(4 * frame), 50, key=lambda n: kept(answer_bytes=n) if n >= frame else 0)
    assert kept(answer_bytes=exact - 2) == 49
    part = exact - exact // ISSUES_PART
    others = part - frame  # what every other part of the answer takes
    assert 0 < others < 300


def test_the_answers_bytes_are_counted_for_each_card(path: Path) -> None:
    """A shared step drawn by many cards is sent once for each."""
    doc = board(*(card(f"c{i}", output="s") for i in range(4)), steps=[sql("s", rows(100, "'\u0001\u0001'"))])
    whole = ran(path, doc).cards
    each = len(json.dumps(whole[0].rows, separators=(",", ":")).encode())
    budget = (each * 2 + each // 2) * 4 // 3  # a part of it is the issues'
    cards = ran(path, doc, RunLimits(answer_bytes=budget)).cards
    assert [len(c.rows) == 100 for c in cards] == [True, True, False, False]
    assert (cards[2].status, cards[2].truncated) == ("ok", True)
    assert (cards[3].status, cards[3].rows) == ("error", ())  # never `empty`
    total = sum(len(json.dumps(c.rows, separators=(",", ":")).encode()) for c in cards)
    assert total <= budget


def test_no_cell_is_written_that_the_answer_has_no_room_for(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """S2520 RT-2: many functions over one step share its numbers, and each number is a long text once it is written.
    Must not pass: a frame written in full for a card that has room for a part of it, or for none; or kept for it."""
    written = 0
    real = run_module._written  # pyright: ignore[reportPrivateUsage]

    def counted(cell: Any) -> Any:
        nonlocal written
        written += 1
        return real(cell)

    monkeypatch.setattr(run_module, "_written", counted)
    held: list[int] = []
    real_card = run_module._Answer.card  # pyright: ignore[reportPrivateUsage]

    def carded(self: Any, *args: Any) -> Any:
        found = real_card(self, *args)
        held.append(sum(len(wire.rows) for wire in self.wires.values()))
        return found

    monkeypatch.setattr(run_module._Answer, "card", carded)  # pyright: ignore[reportPrivateUsage]
    doc = board(
        *(card(f"c{i}", fn("f", "sortBy", "s", field="x", order="desc" if i % 2 else "asc")) for i in range(20)),
        steps=[sql("s", rows(1000, "x * 1.2345678901234e-300"))],
    )
    whole = ran(path, doc, widgets=frozenset({"c0"})).cards[0]
    each = len(json.dumps(whole.rows, separators=(",", ":")).encode())
    written = 0
    held.clear()
    cards = ran(path, doc, RunLimits(answer_bytes=(each * 5 // 2) * 8 // 7)).cards
    sent = [len(one.rows) for one in cards]
    assert sent[:2] == [1000, 1000]
    assert 400 < sent[2] < 500
    assert {one.status for one in cards[3:]} == {"error"}
    assert written <= sum(sent) + len(cards)  # one row more a card: the one that did not fit
    assert max(held) <= sum(sent) + 1


def test_cards_of_one_step_share_its_written_rows_and_fill_the_room_exactly(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S2520 R2-4. Must not pass: rows past the room by what the columns' names take; or a shared step written again
    for each card."""
    written: list[Any] = []
    rooms: list[int] = []
    real = run_module._written  # pyright: ignore[reportPrivateUsage]
    real_card = run_module._Answer.card  # pyright: ignore[reportPrivateUsage]

    def counted(cell: Any) -> Any:
        written.append(cell)
        return real(cell)

    def carded(self: Any, *args: Any) -> Any:
        rooms.append(self.room)
        return real_card(self, *args)

    monkeypatch.setattr(run_module, "_written", counted)
    monkeypatch.setattr(run_module._Answer, "card", carded)  # pyright: ignore[reportPrivateUsage]
    doc = board(*(card(f"c{i}", output="s") for i in range(5)), steps=[sql("s", rows(200))])
    cards = ran(path, doc, RunLimits(answer_bytes=5000)).cards
    head = len(json.dumps([ONE_COLUMN]))
    room = rooms[0]
    expected: list[int] = []
    for _ in cards:
        left = room - head
        fits = 0
        while fits < 200 and left >= (size := len(json.dumps([str(fits + 1)])) + 1):
            left -= size
            fits += 1
        expected.append(fits)
        room = left if fits else room
    assert [len(one.rows) for one in cards] == expected
    assert expected[:2] == [200, 200]
    assert 0 < expected[2] < 200
    assert len(written) == 200


def test_a_cards_issues_are_listed_up_to_their_limit_and_all_counted(path: Path) -> None:
    columns = {f"c{i}": "number" for i in range(30)}
    text = "SELECT " + ", ".join(f"'x' AS c{i}" for i in range(30))
    (one,) = ran(path, board(card("a", sql("s", text, columns=columns)))).cards
    assert (len(one.issues), one.issues_total) == (20, 30)


def test_a_long_text_never_becomes_a_value(path: Path) -> None:
    def param(text: str) -> dict[str, Any]:
        doc = board(
            card("a", sql("s", "SELECT length(:p) AS n")), params=[{"name": "p", "type": "select", "default": text}]
        )
        (one,) = ran(path, doc).cards
        return {"status": one.status, "codes": [i.code.value for i in one.issues]}

    assert param("x" * 1000) == {"status": "ok", "codes": []}
    assert param("x" * 1001) == {"status": "error", "codes": ["BAD_VALUE"]}


def test_each_list_of_options_is_answered_once(tmp_path: Path) -> None:
    """S2513's note: 200 cards of many parameters over one long list of accounts."""
    accounts = [(2026, f"Expenses:A{i:05}", "Expenses", "1", "INR") for i in range(10_500)]
    rig = Rig(tmp_path, rows=accounts)
    params = [{"name": f"p{i}", "type": "select", "default": "x", "optionsFrom": "accounts"} for i in range(60)]
    params += [{**p, "name": f"q{i}", "allowAll": True} for i, p in enumerate(params)]
    cards = [card(f"c{i}", sql(f"s{i}", "SELECT 1 AS x"), params=params[i % 2 :: 2][:50]) for i in range(60)]
    got = rig.run(board(*cards))
    assert [(len(one["options"]), one["cut"]) for one in got["option_lists"]] == [(10_000, True)] * 2
    assert {p["options"] for one in got["widgets"] for p in one["params"]} == {0, 1}


def test_the_options_of_all_lists_are_counted_each_list_once(path: Path) -> None:
    def years(start: int) -> dict[str, Any]:
        gen = {"$gen": "yearRange", "count": 100, "startYear": start}
        return {"name": f"p{start}", "type": "select", "default": 1, "options": gen}

    limits = RunLimits(options=300)
    alike = [card(f"c{i}", sql(f"s{i}", "SELECT 1 AS x"), params=[years(2000)]) for i in range(9)]
    assert {c.status for c in ran(path, board(*alike), limits).cards} == {"ok"}
    apart = [card(f"c{i}", sql(f"s{i}", "SELECT 1 AS x"), params=[years(2000 + i)]) for i in range(4)]
    assert {c.status for c in ran(path, board(*apart[:3]), limits).cards} == {"ok"}
    got = ran(path, board(*apart), limits)
    assert told(got) == [("ok", [])] * 3 + [("error", ["TOO_MANY"])]
    assert got.cards[-1].issues[0].args["count"] == 400


def test_a_generated_list_is_as_short_as_a_written_one(path: Path) -> None:
    def errors(count: int) -> list[str]:
        param = {"name": "p", "type": "select", "options": {"$gen": "yearRange", "count": count}}
        return [i.path for i in check_value(board(card("a", sql("s", "SELECT 1 AS x")), params=[param])).issues
                if i.severity == "error"]  # fmt: skip

    assert errors(200) == []
    assert errors(201) == ["/params/0/options/count"]


def test_the_mirrors_memory_used_up_is_the_runs_and_never_a_cards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.mirror.files import MirrorUnavailable

    rig = Rig(tmp_path)

    def none_left(self: RunSql, *args: Any, **kwargs: Any) -> Any:
        return MirrorUnavailable("out_of_memory", "")

    monkeypatch.setattr(RunSql, "query", none_left)
    assert rig.refused(board(card("a", sql("s", "SELECT 1 AS x"))))[1]["code"] == "MIRROR_UNAVAILABLE"


# -- a pivot (S2526) ---------------------------------------------------------------------------------------------------


def pivot_of(*cells: Any) -> dict[str, Any]:
    return card("p", *many_cells(*cells), visualization={"type": "pivot"})


def one(path: Path, doc: dict[str, Any], limits: RunLimits | None = None) -> CardRun:
    (got,) = ran(path, doc, limits or RunLimits(), time.monotonic).cards
    return got


def test_a_pivot_is_whole_or_an_error_never_cut(path: Path) -> None:
    """Must not pass: a table whose missing cells read as "nothing there"."""
    doc = board(pivot_of(999))
    whole = one(path, doc)
    assert (whole.status, whole.truncated, len(whole.rows)) == ("ok", False, 999 + 100 + 10 + 1)
    assert whole.pivot is not None
    sent = len(json.dumps(whole.pivot, ensure_ascii=False).encode())
    for limits in (RunLimits(answer_bytes=sent), RunLimits(frames_bytes=250_000)):
        got = one(path, doc, limits)
        assert (got.status, got.frame, got.rows, got.pivot) == ("error", None, (), None)
        assert ["do not fit" in str(issue.args["rule"]) for issue in got.issues] == [True]


def test_a_pivot_is_whole_or_an_error_at_any_room(path: Path) -> None:
    doc = board(pivot_of(300))
    whole = one(path, doc)
    sent = len(json.dumps([whole.pivot, whole.rows], ensure_ascii=False).encode())
    seen = [one(path, doc, RunLimits(answer_bytes=sent * n // 16)) for n in range(8, 32, 2)]
    assert {(got.status, len(got.rows)) for got in seen} == {("error", 0), ("ok", len(whole.rows))}


def test_a_pivot_takes_the_memory_of_its_rows_and_its_table(path: Path) -> None:
    query, made = many_cells(300)
    doc = board(card("p", query, made, visualization={"type": "pivot"}))
    got = one(path, doc)
    source = one(path, board(card("q", query)))
    assert got.frame is not None
    assert source.frame is not None

    def cells(rows: Any) -> int:
        return sum(sys.getsizeof(cell) for row in rows for cell in row)

    def places(rows: Any) -> int:
        return sum(SLOT + sys.getsizeof(row) for row in rows)

    read, pivoted = source.frame.rows, got.frame.rows
    needed = places(read) + cells(read) + 2 * places(pivoted) + cells(pivoted)
    assert one(path, doc, RunLimits(frames_bytes=needed)).status == "ok"
    assert one(path, doc, RunLimits(frames_bytes=needed - 1)).status == "error"


def test_what_is_sent_of_a_pivot_is_counted(path: Path) -> None:
    """The room taken is at least the bytes of what the window, or an AI app, gets."""
    doc = board(pivot_of(500))
    whole = one(path, doc)
    needed = max(
        len(json.dumps(part, ensure_ascii=False, separators=(",", ":")).encode()) for part in (whole.pivot, whole.rows)
    )
    room = needed * 8 // 7  # an eighth is kept for the issues
    assert one(path, doc, RunLimits(answer_bytes=room)).status == "error"
    assert one(path, doc, RunLimits(answer_bytes=room * 4)).status == "ok"


def test_each_card_that_draws_a_pivot_is_counted_whole(path: Path) -> None:
    query, made = many_cells(300)
    cards = (card(f"c{i}", output="f", visualization={"type": "pivot"}) for i in range(20))
    got = ran(path, board(*cards, steps=[query, made]), RunLimits(answer_bytes=300_000), time.monotonic).cards
    drawn = [one for one in got if one.status == "ok"]
    sent = sum(
        len(json.dumps(part, ensure_ascii=False, separators=(",", ":")).encode())
        for one in drawn
        for part in (one.pivot, one.rows)
    )
    assert 1 < len(drawn) < 20
    assert sent <= 300_000 * 7 // 8


def test_ten_thousand_cells_that_share_no_row_or_column_stay_small(path: Path) -> None:
    """As a grid they would be 100 million cells."""
    start = time.monotonic()
    got = one(path, board(pivot_of(10_000, "x", "x")))
    assert (got.status, len(got.rows)) == ("ok", 30_001)
    assert time.monotonic() - start < 10
