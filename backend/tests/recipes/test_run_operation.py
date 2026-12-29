"""`dashboards.run` as an operation (B-core B.11's row, B.7 "Partial run" and "Check only", B.15a F19; S2512's Brief,
Part 3; S2514): its input and refusals, the window alone, one generation, no byte written, nothing in the log."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest

from app.mirror.query import QueryRunner
from app.recipes.usecases.run import RunLimits
from tests.api.support import body, create_app
from tests.mcp.support import Agent, error_of
from tests.mirror.support import publish, unpublish
from tests.recipes.run_support import GEN2, ROWS, V1, V2, K, Rig, board, card, codes, fn, make, sql

pytestmark = [pytest.mark.cap("CAP-DASH-RUN"), pytest.mark.op("dashboards.run")]

ONE = board(card("a", sql("x", "SELECT 1 AS n")), card("b", sql("y", "SELECT 2 AS n")))


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def test_an_id_a_document_and_a_part_of_it_give_the_same_cards(rig: Rig) -> None:
    rig.write(ONE)
    whole = rig.run("board")
    assert whole == rig.run(ONE)
    assert [one["id"] for one in whole["widgets"]] == ["a", "b"]
    assert rig.run(ONE, widgets=["b"])["widgets"] == whole["widgets"][1:]


@pytest.mark.error_code("DASHBOARD_UNKNOWN")
@pytest.mark.error_code("WIDGET_UNKNOWN")
@pytest.mark.error_code("PARAM_UNKNOWN")
@pytest.mark.error_code("FORMAT_NEWER")
@pytest.mark.error_code("RECIPE_TOO_LARGE")
def test_what_is_not_there_is_refused(rig: Rig) -> None:
    def refused(doc: Any, **more: Any) -> tuple[int, str]:
        status, error = rig.refused(doc, **more)
        return status, error["code"]

    assert refused("nope") == (404, "DASHBOARD_UNKNOWN")
    assert refused(ONE, widgets=["a", "c"]) == (404, "WIDGET_UNKNOWN")
    assert refused(ONE, widget_params={"c": {}}) == (404, "WIDGET_UNKNOWN")
    assert refused(ONE, params={"p": 1}) == (404, "PARAM_UNKNOWN")
    assert refused(ONE, widget_params={"a": {"p": 1}}) == (404, "PARAM_UNKNOWN")
    assert refused({**ONE, "schemaVersion": 4}) == (422, "FORMAT_NEWER")
    assert refused({**ONE, "description": "x" * 600_000}) == (422, "RECIPE_TOO_LARGE")


@pytest.mark.error_code("RECIPE_INVALID")
def test_a_recipe_that_is_no_dashboard_is_refused_with_its_issues(rig: Rig) -> None:
    status, error = rig.refused({**ONE, "layout": {"columns": 0}})
    assert (status, error["code"]) == (422, "RECIPE_INVALID")
    first, *notes = error["details"]["issues"]
    assert (first["path"], {one["severity"] for one in notes}) == ("/layout/columns", {"note"})
    assert error["details"]["issues_total"] == 1 + len(notes)
    # right in shape, wrong at the top: no card can say it
    status, error = rig.refused({**ONE, "period": {"year": "nope"}})
    assert (status, error["details"]["issues"][0]["code"]) == (422, "UNKNOWN_REF")


def test_a_dashboard_with_more_mistakes_than_are_listed_does_not_run(rig: Rig) -> None:
    bad = {"type": "table", "columns": [{"key": "a", "label": "{{x}}"}] * 200}
    doc = board(*(card(f"c{i}", sql(f"s{i}", "SELECT 1 AS a"), visualization=bad) for i in range(6)))
    status, error = rig.refused(doc)
    assert (status, error["code"]) == (422, "RECIPE_INVALID")
    assert error["details"]["issues_total"] == 1206  # and a note a card: it has no place


BAD_INPUTS: list[dict[str, Any]] = [
    {},
    {"id": "board", "document": ONE},
    {"document": ONE, "widgets": ["a"] * 201},
    {"document": ONE, "widgets": []},
    {"document": ONE, "params": {"p": "x" * 1001}},
    {"document": ONE, "params": {"p": 1.5}},
    {"document": ONE, "params": {"p": 2**63}},
    {"document": ONE, "params": {f"p{i}": 1 for i in range(101)}},
    {"document": ONE, "widget_params": {f"w{i}": {} for i in range(201)}},
    {"document": ONE, "extra": 1},
]


@pytest.mark.parametrize("payload", BAD_INPUTS)
def test_the_input_is_bounded(rig: Rig, payload: dict[str, Any]) -> None:
    r = rig.post("dashboards.run", payload)
    assert (r.status_code, body(r)["error"]["code"]) == (422, "VALIDATION_FAILED")


def test_check_only_gives_issues_and_no_frame(rig: Rig) -> None:
    many = "SELECT account FROM r_postings"
    doc = board(
        card("ok", sql("x", many), fn("f", "firstRow", "x")),
        card("bad", sql("y", many, columns={"account": "number"})),
        card("none", sql("z", many + " LIMIT 0")),
    )
    got = rig.run(doc, check_only=True)["widgets"]
    assert [(one["status"], one["frame"]) for one in got] == [("not_judged", None), ("error", None), ("empty", None)]
    assert [codes(one) for one in got] == [[], ["SHAPE"], []]


def test_check_only_never_says_empty_of_what_it_did_not_read(rig: Rig) -> None:
    many = "SELECT account, currency FROM r_postings ORDER BY posting_id"
    away = card("a", sql("x", many), fn("w", "where", "x", field="account", equals="Expenses:Food"))
    none = card("n", sql("y", many + " LIMIT 1"), fn("v", "where", "y", field="account", equals="Expenses:Food"))
    assert [one["status"] for one in rig.run(board(away, none))["widgets"]] == ["ok", "empty"]
    assert [one["status"] for one in rig.run(board(away, none), check_only=True)["widgets"]] == ["not_judged", "empty"]


def test_check_only_with_no_room_for_a_row_is_an_error(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.recipes.run_operation.RunLimits", lambda: RunLimits(frames_bytes=60))
    doc = board(card("a", sql("x", "SELECT account FROM r_postings")))
    assert [rig.run(doc, check_only=c)["widgets"][0]["status"] for c in (True, False)] == ["error", "error"]


def test_check_only_reads_one_row_of_each_query(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[int | None] = []
    real = QueryRunner.run_user_sql

    def spy(self: QueryRunner, *args: Any, **kwargs: Any) -> Any:
        asked.append(kwargs["max_rows"])
        return real(self, *args, **kwargs)

    monkeypatch.setattr(QueryRunner, "run_user_sql", spy)
    rig.run(ONE, check_only=True)
    rig.run(ONE)
    assert asked == [1, 1, 10_000, 10_000]


@pytest.mark.error_code("OPERATION_UNKNOWN")
def test_an_ai_app_has_no_such_tool(rig: Rig) -> None:
    agent = Agent(create_app(lambda: rig.container, routers=()))
    names = [tool["name"] for tool in agent.result("tools/list")["tools"]]
    assert "dashboards_validate" in names
    assert "dashboards_run" not in names
    assert error_of(agent.call("dashboards_run", {"workspace": K, "id": "board"}))["code"] == "OPERATION_UNKNOWN"


def test_every_figure_is_of_one_generation(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    make(rig.mirror / GEN2, V2, rows=[(y, a, k, "7.00", c) for y, a, k, _, c in ROWS])
    real = QueryRunner.run_user_sql

    def publishes(self: QueryRunner, *args: Any, **kwargs: Any) -> Any:
        publish(rig.mirror, GEN2)  # a save lands before the first query is done, and before every later one
        return real(self, *args, **kwargs)

    monkeypatch.setattr(QueryRunner, "run_user_sql", publishes)
    text = "SELECT DISTINCT amount FROM r_postings WHERE account = 'Expenses:Food' AND currency = 'INR'"
    r = rig.post("dashboards.run", {"document": board(card("a", sql("x", text)), card("b", sql("y", text)))})
    assert [one["frame"]["rows"] for one in body(r)["data"]["widgets"]] == [[["10.50"]]] * 2
    assert body(r)["meta"]["ledger_version"] == V1


@pytest.mark.error_code("MIRROR_UNAVAILABLE")
def test_without_a_mirror_it_says_so_never_empty(rig: Rig) -> None:
    unpublish(rig.mirror)
    status, error = rig.refused(ONE)
    assert (status, error["code"]) == (503, "MIRROR_UNAVAILABLE")
    assert rig.post("dashboards.validate", {"document": ONE}).status_code == 200  # F19: no mirror is opened


@pytest.mark.error_code("RUN_BUSY")
def test_a_third_run_is_refused_and_a_place_comes_back_after_a_failure(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    inside, go = threading.Semaphore(0), threading.Event()
    real = QueryRunner.run_user_sql

    def waits(self: QueryRunner, *args: Any, **kwargs: Any) -> Any:
        inside.release()
        assert go.wait(30)
        return real(self, *args, **kwargs)

    doc = board(card("a", sql("x", "SELECT 1 AS n")))
    monkeypatch.setattr(QueryRunner, "run_user_sql", waits)
    done: list[int] = []
    threads = [
        threading.Thread(target=lambda: done.append(rig.post("dashboards.run", {"document": doc}).status_code))
        for _ in range(2)
    ]
    for thread in threads:
        thread.start()
    assert all(inside.acquire(timeout=30) for _ in threads)
    status, error = rig.refused(doc)
    assert (status, error["code"], error["retryable"]) == (503, "RUN_BUSY", True)
    go.set()
    for thread in threads:
        thread.join(30)
    assert done == [200, 200]

    def breaks(self: QueryRunner, *args: Any, **kwargs: Any) -> Any:
        raise RuntimeError

    monkeypatch.setattr(QueryRunner, "run_user_sql", breaks)
    assert [rig.refused(doc)[1]["code"] for _ in range(3)] == ["INTERNAL"] * 3
    assert [rig.refused("nope")[1]["code"] for _ in range(3)] == ["DASHBOARD_UNKNOWN"] * 3
    monkeypatch.setattr(QueryRunner, "run_user_sql", real)
    assert rig.run(doc)["widgets"][0]["status"] == "ok"


@pytest.mark.error_code("RUN_DEADLINE")
def test_a_run_past_its_time_has_no_answer(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.recipes.run_operation.RunLimits", lambda: RunLimits(run_s=1e-6))
    status, error = rig.refused(ONE)
    assert (status, error["code"], error["retryable"]) == (422, "RUN_DEADLINE", False)


@pytest.mark.inv("INV-24")
@pytest.mark.inv("INV-23")
def test_a_run_writes_nothing_and_logs_no_text_or_figure(rig: Rig, tmp_path: Path) -> None:
    rig.write(ONE)

    def files() -> dict[Path, bytes]:
        return {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    before = files()
    secret = board(card("a", sql("x", "SELECT 'secret' AS n, nope")), card("b", sql("y", "SELECT 'secret' AS n")))
    rig.run("board")
    rig.run(secret)
    assert files() == before
    assert "secret" not in repr(rig.container.log.lines)


def test_a_changed_parameter_of_a_stored_dashboard_starts_no_child(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    """The gate's answer is kept with the cached check (S2512's Neighbours (2))."""
    from app.recipes.usecases import stage6

    calls: list[int] = []
    real = stage6.prepare_apart

    def counted(statements: Any, *args: Any) -> Any:
        calls.append(len(statements))
        return real(statements, *args)

    monkeypatch.setattr(stage6, "prepare_apart", counted)
    rig.write(board(card("a", sql("x", "SELECT :n AS n")), params=[{"name": "n", "type": "number"}]))
    got = [rig.run("board", params={"n": n})["widgets"][0]["frame"]["rows"] for n in (1, 2, 3)]
    assert (got, calls) == ([[["1"]], [["2"]], [["3"]]], [1])


def test_a_link_to_a_dashboard_that_is_not_there_warns_on_its_card(rig: Rig) -> None:
    viz = {"type": "kpi", "clickLink": {"page": "dashboard", "query": {"tab": "gone"}}}
    (got,) = rig.run(board(card("a", sql("x", "SELECT 1 AS n"), visualization=viz)))["widgets"]
    assert (got["status"], codes(got), got["issues"][0]["widget"]) == ("ok", ["DASHBOARD_LINK_TARGET"], "a")
