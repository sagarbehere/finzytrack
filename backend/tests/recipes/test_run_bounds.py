"""Every cap of a run, at its limit and one past it (S2512's Brief, "One cap per input and per run"; S2514's; IMP-0146).
The use case is given small limits here; `test_the_limits_are_the_briefs` holds the product's."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.mirror.listing import Choices
from app.mirror.query import QueryLimits, QueryRefused, QueryRunner, UserSql
from app.mirror.reader import Reader
from app.recipes.core import functions
from app.recipes.usecases.check import check_value
from app.recipes.usecases.run import Asked, Ran, RecipeInvalid, RunDeadline, RunLimits, Stopped, run
from tests.recipes.run_support import GEN1, Rig, board, card, fn, make, sql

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
        check_value(doc), (), asked, choices, QueryRunner(str(path)), date(2026, 12, 29),
        limits, clock() + limits.run_s, clock, stopped,
    )  # fmt: skip


def rows(n: int, cell: str = "x") -> str:
    return f"WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n WHERE x < {n}) SELECT {cell} AS x FROM n"  # noqa: S608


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
    with pytest.raises(RecipeInvalid) as refused:
        ran(path, more, limits)
    assert [(i.code.value, i.args["count"], i.args["limit"]) for i in refused.value.issues] == [("TOO_MANY", 4, 3)]
    assert ran(path, more, limits, widgets=frozenset({"one"})).cards[0].status == "ok"  # only what the run runs


def test_many_fast_steps_stop_at_the_deadline(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock()
    seen: list[float] = []
    real = QueryRunner.run_user_sql

    def slow(self: QueryRunner, *args: Any, **kwargs: Any) -> Any:
        seen.append(kwargs["timeout_s"])
        clock.at += 1
        return real(self, *args, **kwargs)

    monkeypatch.setattr(QueryRunner, "run_user_sql", slow)
    doc = board(*(card(f"c{i}", sql(f"s{i}", "SELECT 1 AS x")) for i in range(200)))
    with pytest.raises(RunDeadline):
        ran(path, doc, clock=clock)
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
    with pytest.raises(RunDeadline):
        ran(path, board(card("c", *steps)), RunLimits(run_s=5), clock)
    assert len(calls) == 5


def test_a_slow_query_is_its_cards_and_the_runs_end_is_the_runs(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def times_out(self: QueryRunner, *args: Any, **kwargs: Any) -> Any:
        return QueryRefused("timed_out", "The query took too long and was stopped.")

    monkeypatch.setattr(QueryRunner, "run_user_sql", times_out)
    doc = board(card("a", sql("s", "SELECT 1 AS x")))
    (one,) = ran(path, doc).cards
    assert (one.status, [i.code.value for i in one.issues], one.issues[0].args) == (
        "error",
        ["RUN_TIMEOUT"],
        {"seconds": 30},
    )
    with pytest.raises(RunDeadline):
        ran(path, doc, RunLimits(run_s=10))


def test_a_query_without_end_is_stopped_in_time(path: Path) -> None:
    import time

    endless = "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n) SELECT count(*) AS x FROM n"
    (one,) = ran(path, board(card("a", sql("s", endless))), RunLimits(query_s=0.2), time.monotonic).cards
    assert [i.code.value for i in one.issues] == ["RUN_TIMEOUT"]


def test_a_workspace_that_closed_stops_the_run_between_steps(path: Path) -> None:
    asked: list[int] = []

    def stopped() -> bool:
        asked.append(1)
        return len(asked) > 2

    doc = board(*(card(f"c{i}", sql(f"s{i}", "SELECT 1 AS x")) for i in range(9)))
    with pytest.raises(Stopped):
        ran(path, doc, stopped=stopped)
    assert len(asked) == 3


def test_all_frames_share_one_memory(path: Path) -> None:
    """A function's rows count too: many steps over one full frame never hold more than the run may."""
    text = rows(1000)
    one = ran(path, board(card("a", sql("s", text)))).cards[0]
    assert (one.status, len(one.rows)) == ("ok", 1000)
    # room for the first frame and a little more: the second card's is cut, the third has none left
    limits = RunLimits(frames_bytes=130_000)
    doc = board(*(card(f"c{i}", sql(f"s{i}", text)) for i in range(3)))
    first, second, third = ran(path, doc, limits).cards
    assert (first.truncated, second.truncated) == (False, True)
    assert 0 < len(second.rows) < 1000
    assert (third.status, third.rows) == ("error", ())
    steps = [sql("s0", text), *(fn(f"s{i}", "sortBy", f"s{i - 1}", field="x") for i in range(1, 40))]
    (chain,) = ran(path, board(card("c", *steps)), limits).cards
    assert (chain.status, [i.code.value for i in chain.issues]) == ("error", ["BAD_ARG"])


def test_each_query_is_given_the_memory_that_is_left(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    given: list[int] = []
    real = QueryRunner.run_user_sql

    def spy(self: QueryRunner, *args: Any, **kwargs: Any) -> Any:
        given.append(kwargs["max_result_bytes"])
        return real(self, *args, **kwargs)

    monkeypatch.setattr(QueryRunner, "run_user_sql", spy)
    ran(path, board(*(card(f"c{i}", sql(f"s{i}", rows(100))) for i in range(3))))
    assert given[0] == RunLimits().frames_bytes
    assert given[0] > given[1] > given[2] > 0


def test_the_answers_bytes_are_counted_for_each_card(path: Path) -> None:
    """A shared step drawn by many cards is sent once for each."""
    doc = board(*(card(f"c{i}", output="s") for i in range(4)), steps=[sql("s", rows(100, "'\u0001\u0001'"))])
    whole = ran(path, doc).cards
    each = len(json.dumps(whole[0].rows, separators=(",", ":")).encode())
    cards = ran(path, doc, RunLimits(answer_bytes=each * 2 + each // 2 + 200)).cards
    assert [len(c.rows) == 100 for c in cards] == [True, True, False, False]
    assert (cards[2].status, cards[2].truncated) == ("ok", True)
    assert (cards[3].status, cards[3].rows) == ("error", ())  # never `empty`
    total = sum(len(json.dumps(c.rows, separators=(",", ":")).encode()) for c in cards)
    assert total <= each * 2 + each // 2 + 200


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
    with pytest.raises(RecipeInvalid) as refused:
        ran(path, board(*apart), limits)
    assert refused.value.issues[0].args["count"] == 400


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

    def none_left(self: QueryRunner, *args: Any, **kwargs: Any) -> Any:
        return MirrorUnavailable("out_of_memory", "")

    monkeypatch.setattr(QueryRunner, "run_user_sql", none_left)
    assert rig.refused(board(card("a", sql("s", "SELECT 1 AS x"))))[1]["code"] == "MIRROR_UNAVAILABLE"


def test_limits_can_only_be_lowered_for_one_query(path: Path) -> None:
    runner = QueryRunner(str(path))
    with pytest.raises(ValueError, match="timeout_s"):
        runner.run_user_sql(UserSql("SELECT 1"), timeout_s=0)

    def looks(own: float, asked: float | None) -> int:
        """How often the clock, a second further at each look, is read before the query is stopped."""
        seen: list[int] = []

        def clock() -> float:
            seen.append(1)
            return len(seen)

        limits = QueryLimits(timeout_s=own, progress_steps=100)
        got = QueryRunner(str(path), limits, clock).run_user_sql(UserSql(rows(10**9, "count(*)")), timeout_s=asked)
        assert isinstance(got, QueryRefused)
        return len(seen)

    assert looks(20, 5) == looks(5, None) < looks(20, None)
    assert looks(5, 20) == looks(5, None)
