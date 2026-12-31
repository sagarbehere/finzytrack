"""`dashboards.run` as an operation (B-core B.11's row, B.7 "Partial run" and "Check only", B.15a F19; S2512's Brief,
Part 3; S2514): its input and refusals, the window alone, one generation, no byte written, nothing in the log."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from app.mirror.apart import SqlChildren
from app.mirror.run_apart import RunSql
from app.recipes.usecases import stage6
from app.recipes.usecases.run import RunLimits
from tests.api.support import body, client, create_app
from tests.mirror.apart_support import ONE_STEP, SOON, in_thread, record_children, wait_until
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
@pytest.mark.error_code("FORMAT_NEWER")
@pytest.mark.error_code("RECIPE_TOO_LARGE")
def test_what_is_not_there_is_refused(rig: Rig) -> None:
    def refused(doc: Any, **more: Any) -> tuple[int, str]:
        status, error = rig.refused(doc, **more)
        return status, error["code"]

    assert refused("nope") == (404, "DASHBOARD_UNKNOWN")
    assert refused(ONE, widgets=["c", "d"]) == (404, "WIDGET_UNKNOWN")
    assert refused({**ONE, "schemaVersion": 4}) == (422, "FORMAT_NEWER")
    assert refused({**ONE, "description": "x" * 600_000}) == (422, "RECIPE_TOO_LARGE")


@pytest.mark.parametrize(
    ("body_", "why"),
    [
        (b'{"document": ' + b"[" * 20_000 + b"]" * 20_000 + b"}", "it is nested too deeply"),
        (b'{"document": "\xff"}', "it is not UTF-8 text"),
        (b'{"document": {"n": ' + b"9" * 5000 + b"}}", "it holds a number too long to read"),
    ],
    ids=["deep", "not text", "digits"],
)
def test_a_body_nobody_can_read_is_refused_with_a_true_reason(rig: Rig, body_: bytes, why: str) -> None:
    """V5, BL-2502: never a 500, and no fault of ours in the log."""
    app = client(create_app(lambda: rig.container), raise_app_exceptions=False)
    headers = {"content-type": "application/json"}
    r = app.request("POST", f"/api/w/{K}/ops/dashboards.run", content=body_, headers=headers)
    assert (r.status_code, r.json()["error"]["code"]) == (422, "VALIDATION_FAILED")
    assert r.json()["error"]["issues"] == [{"path": "/body", "message": f"The request's body cannot be read: {why}."}]
    assert rig.container.log.lines == []


@pytest.mark.error_code("RECIPE_INVALID")
def test_a_recipe_that_is_no_dashboard_is_refused_with_its_issues(rig: Rig) -> None:
    status, error = rig.refused({**ONE, "layout": {"columns": 0}})
    assert (status, error["code"]) == (422, "RECIPE_INVALID")
    first, *notes = error["details"]["issues"]
    assert (first["path"], {one["severity"] for one in notes}) == ("/layout/columns", {"note"})
    assert error["details"]["issues_total"] == 1 + len(notes)
    # right in shape, wrong at the top: no card can say it
    status, error = rig.refused({**ONE, "title": "{{params.x}}"})
    assert (status, error["details"]["issues"][0]["path"]) == (422, "/title")


def test_cards_with_more_mistakes_than_are_listed_each_say_their_own(rig: Rig) -> None:
    bad = {"type": "table", "columns": [{"key": "a", "label": "{{x}}"}] * 200}
    doc = board(*(card(f"c{i}", sql(f"s{i}", "SELECT 1 AS a"), visualization=bad) for i in range(6)))
    got = rig.run(doc)["widgets"]
    assert [(one["status"], one["issues_total"], len(one["issues"])) for one in got] == [("error", 200, 20)] * 6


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


MANY = "SELECT account FROM r_postings"
NUMBERS = "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n WHERE x < 10001) SELECT x FROM n"
CHECKED: dict[str, dict[str, Any]] = {
    "fine": card("fine", sql("x", MANY), fn("f", "firstRow", "x")),
    "typed wrong": card("a", sql("y", MANY, columns={"account": "number"})),
    "none": card("a", sql("z", MANY + " LIMIT 0")),
    "wrong in a later row": card(
        "a", sql("y", "SELECT 'INR' AS c, iif(posting_id > 2, 'x', '1') AS a FROM r_postings", columns={"a": "money:c"})
    ),
    "V2-F3, a figure": card(
        "a", sql("m", "SELECT 1 AS n, 2 AS m UNION ALL SELECT 3, 'text'"), visualization={"type": "kpi"}
    ),
    "V2-F3, a comparison": card(
        "a", sql("m", "SELECT NULL AS n UNION ALL SELECT 'text'"), fn("w", "where", "m", field="n", equals="text")
    ),
    "a row that is not the first": card(
        "a",
        sql("x", "SELECT account FROM r_postings ORDER BY posting_id"),
        fn("w", "where", "x", field="account", equals="Expenses:Food"),
    ),
    "cut": card("a", sql("x", NUMBERS)),
    "from a part": card("a", sql("x", NUMBERS), fn("f", "firstRow", "x")),
}


@pytest.mark.parametrize("name", sorted(CHECKED))
def test_check_only_says_what_the_run_says_without_its_frame(rig: Rig, name: str) -> None:
    (ran,) = rig.run(board(CHECKED[name]))["widgets"]
    (checked,) = rig.run(board(CHECKED[name]), check_only=True)["widgets"]
    assert checked == {**ran, "frame": None}
    wanted = {"typed wrong": "error", "none": "empty", "wrong in a later row": "error", "from a part": "error"}
    assert ran["status"] == wanted.get(name, "ok")


def test_check_only_with_no_room_for_a_row_is_an_error(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.recipes.run_operation.RunLimits", lambda: RunLimits(frames_bytes=60))
    doc = board(card("a", sql("x", "SELECT account FROM r_postings")))
    assert [rig.run(doc, check_only=c)["widgets"][0]["status"] for c in (True, False)] == ["error", "error"]


def test_every_figure_is_of_one_generation(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    make(rig.mirror / GEN2, V2, rows=[(y, a, k, "7.00", c) for y, a, k, _, c in ROWS])
    real = RunSql.query

    def publishes(self: RunSql, *args: Any, **kwargs: Any) -> Any:
        publish(rig.mirror, GEN2)  # a save lands before the first query is done, and before every later one
        return real(self, *args, **kwargs)

    monkeypatch.setattr(RunSql, "query", publishes)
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
    real = RunSql.query

    def waits(self: RunSql, *args: Any, **kwargs: Any) -> Any:
        inside.release()
        assert go.wait(30)
        return real(self, *args, **kwargs)

    doc = board(card("a", sql("x", "SELECT 1 AS n")))
    monkeypatch.setattr(RunSql, "query", waits)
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

    def breaks(self: RunSql, *args: Any, **kwargs: Any) -> Any:
        raise RuntimeError

    monkeypatch.setattr(RunSql, "query", breaks)
    rig.container.log.failures_expected = True
    assert [codes(rig.run(doc)["widgets"][0]) for _ in range(3)] == [["INTERNAL"]] * 3
    assert [rig.refused("nope")[1]["code"] for _ in range(3)] == ["DASHBOARD_UNKNOWN"] * 3
    monkeypatch.setattr(RunSql, "query", real)
    assert rig.run(doc)["widgets"][0]["status"] == "ok"


def test_a_run_past_its_time_says_so_on_each_card(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.recipes.run_operation.RunLimits", lambda: RunLimits(run_s=1e-6))
    got = rig.run(ONE)["widgets"]
    assert [(one["status"], codes(one)) for one in got] == [("error", ["RUN_DEADLINE"])] * 2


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


@pytest.mark.parametrize("how", ["closes", "quits"])
def test_a_run_ends_when_its_workspace_closes_or_the_app_quits(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    """RT2-H1: whatever its statement is doing. Three such cards took 90 s to quit."""
    started = record_children(monkeypatch)
    doc = board(*(card(f"c{i}", sql(f"s{i}", ONE_STEP)) for i in range(3)))
    thread, got = in_thread(lambda: rig.refused(doc))
    assert wait_until(lambda: len(started) == 2)  # the check's, then the run's
    thread.join(1)  # it is at work
    assert thread.is_alive()
    if how == "closes":
        rig.container.containers.clear()
    else:
        rig.container.sql_children.close()
    thread.join(SOON)
    ((status, error),) = got
    assert (status, error["code"]) == (503, "MIRROR_UNAVAILABLE")
    assert [p.returncode is not None for p in started] == [True, True]


def test_two_hostile_runs_end_in_their_time_and_other_reads_go_on(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.recipes.run_operation.RunLimits", lambda: RunLimits(run_s=4.0))
    doc = board(card("a", sql("s", ONE_STEP)))
    begun = time.monotonic()
    runs = [in_thread(lambda: rig.run(doc)["widgets"][0]) for _ in range(2)]
    while any(thread.is_alive() for thread, _ in runs):
        assert rig.post("query.sql", {"sql": "SELECT count(*) AS n FROM r_postings"}).status_code == 200
        assert time.monotonic() - begun < SOON
    assert [codes(got[0]) for _, got in runs] == [["RUN_DEADLINE"]] * 2


@pytest.mark.parametrize(
    "given", ["1e99999999999999999999999", "1e-99999999999999999999999", "-1E+99999999999999999999"]
)
def test_a_number_no_decimal_holds_is_no_value(rig: Rig, given: str) -> None:
    """RT2-M1: it answered 500."""
    param = {"name": "p", "type": "number", "default": 7}
    text = "SELECT :p AS x"
    got = rig.run(board(card("a", sql("s", text)), params=[param]), params={"p": given})
    assert (got["params"][0]["rejected"], got["widgets"][0]["frame"]["rows"]) == (True, [["7"]])
    wrong = board(card("a", sql("s", text)), params=[{**param, "default": given}])
    assert codes(rig.run(wrong)["widgets"][0]) == ["BAD_VALUE"]
    own = board(card("a", sql("s", text), params=[{**param, "default": given}]))
    assert codes(rig.run(own)["widgets"][0]) == ["BAD_VALUE"]
    text_above = {"name": "p", "type": "select", "default": given}  # a text there, and no number here
    inherits = card("a", sql("s", text), params=[{"name": "p", "type": "number", "inherits": True}])
    assert codes(rig.run(board(inherits, params=[text_above]))["widgets"][0]) == ["PARAM_UNSET"]
    dated = board(
        card("a", sql("s", "SELECT :period_from AS x")), params=[{**param, "default": given}], period={"year": "p"}
    )
    assert codes(rig.run(dated)["widgets"][0]) == ["BAD_VALUE"]


def test_a_file_with_such_a_number_is_a_mistake_and_stops_no_other_dashboard(rig: Rig) -> None:
    """RT2-M1's cause at its other places: a recipe's text, as the editor sends it and as a file holds it."""
    text = json.dumps({**ONE, "id": "huge", "params": [{"name": "p", "type": "number", "default": 5}]})
    text = text.replace('"default": 5', '"default": 1e99999999999999999999999')
    r = rig.post("dashboards.validate", {"text": text})
    first = body(r)["data"]["issues"][0]
    assert (first["code"], first["path"], first["line"]) == ("BAD_VALUE", "/params/0/default", 1)
    (rig.folder / "huge.json").write_text(text, encoding="utf-8")
    rig.write(ONE)
    assert [one["status"] for one in rig.run("board")["widgets"]] == ["ok", "ok"]


def test_every_check_stops_when_its_workspace_closes(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    """A run's check of a document, the store's of a file, and `validate`'s: each asks its own workspace's open."""
    given: list[SqlChildren] = []
    real = stage6.prepare_apart

    def spy(statements: Any, children: SqlChildren) -> Any:
        given.append(children)
        return real(statements, children)

    monkeypatch.setattr(stage6, "prepare_apart", spy)
    rig.run(ONE)
    rig.write(ONE)
    rig.run("board")
    assert rig.post("dashboards.validate", {"document": ONE}).status_code == 200
    assert [one.stopped() for one in given] == [False] * 3
    rig.container.containers.clear()
    assert [one.stopped() for one in given] == [True] * 3
    assert not rig.container.sql_children.stopped()  # the app's own go on
