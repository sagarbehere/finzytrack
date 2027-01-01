# ruff: noqa: S608 (fixed texts, joined here)
# pyright: reportPrivateUsage=false, reportUnknownLambdaType=false, reportUnknownMemberType=false
# pyright: reportUnknownArgumentType=false
"""The named ways one card, step, parameter or file could take down the rest (S2524; `test_contained.py` is the general
test): each is said on what it broke, and on nothing else."""

from __future__ import annotations

import json
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, get_args, override

import pytest

from app.mirror import run_apart
from app.mirror.files import MirrorUnavailable
from app.platform.observability.events import RECIPE_PART_FAILED
from app.recipes import agent_answer, run_operation
from app.recipes.adapters import folder
from app.recipes.agent_answer import AgentLimits
from app.recipes.core import dashboard_links, params
from app.recipes.usecases import check, run, stage6, store, themes
from app.recipes.usecases.contained import Part
from app.recipes.usecases.run import RunLimits
from tests.recipes.contained_support import but, cards_of, ran_as_agent, read, served
from tests.recipes.ledger_support import rig as ledger_rig
from tests.recipes.run_support import Rig, board, card, codes, fn, sql

pytestmark = [pytest.mark.cap("CAP-DASH-RUN"), pytest.mark.cap("CAP-DASH-VALIDATION"), pytest.mark.op("dashboards.run")]


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def ok(wid: str = "good", **more: Any) -> dict[str, Any]:
    return card(wid, sql("s", "SELECT 1 AS n"), **more)


def limited(monkeypatch: pytest.MonkeyPatch, **limits: Any) -> None:
    monkeypatch.setattr(run_operation, "RunLimits", lambda: RunLimits(**limits))


BAD: dict[str, tuple[Any, str]] = {
    "a card that is a number": (5, "BAD_VALUE"),
    "a card that is null": (None, "BAD_VALUE"),
    "a card without an id": ({k: v for k, v in ok().items() if k != "id"}, "MISSING_KEY"),
    "steps that are a number": ({**ok("bad"), "steps": 5}, "BAD_VALUE"),
    "a step kind nobody knows": ({**ok("bad"), "steps": [{"id": "s", "kind": "zzz"}]}, "BAD_VALUE"),
    "a step that is null": ({**ok("bad"), "steps": [None]}, "BAD_VALUE"),
    "an area that is a number": ({**ok("bad"), "area": 5}, "BAD_VALUE"),
    "a visualization that is text": ({**ok("bad"), "visualization": "x"}, "BAD_VALUE"),
    "a title that is a number": ({**ok("bad"), "title": 5}, "BAD_VALUE"),
    "an unknown key": ({**ok("bad"), "zzz": 1}, "UNKNOWN_KEY"),
    "params that are text": ({**ok("bad"), "params": "x"}, "BAD_VALUE"),
    "a help text that is a number": ({**ok("bad"), "helpText": 5}, "BAD_VALUE"),
    "too many steps": (card("bad", *(sql(f"s{i}", "SELECT 1 AS n") for i in range(60))), "TOO_MANY"),
    "nested too deep": ({**ok("bad"), "zzz": json.loads("[" * 200 + "]" * 200)}, "BAD_VALUE"),
    "half a character": ({**ok("bad"), "description": "\ud800"}, "BAD_VALUE"),
    "SQL that is wrong": (card("bad", sql("s", "SELEC 1")), "SQL_ERROR"),
}


@pytest.mark.parametrize("first", [False, True])
@pytest.mark.parametrize("name", BAD)
def test_a_wrong_card_says_so_and_the_others_answer(rig: Rig, name: str, first: bool) -> None:
    bad, code = BAD[name]
    alone = cards_of(rig.run(board(ok())))
    got = rig.run(board(*((bad, ok()) if first else (ok(), bad))))
    i = 0 if first else 1
    assert but(cards_of(got), i) == alone
    mine = got["widgets"][i]
    assert (mine["status"], mine["frame"], codes(mine)[0]) == ("error", None, code)
    assert mine["id"] == (bad.get("id") if isinstance(bad, dict) else None)


@pytest.mark.parametrize("name", BAD)
def test_the_checks_alone_keep_the_others_too(rig: Rig, name: str) -> None:
    """`check_only`, `validate` and `list`."""
    doc = board(ok(), BAD[name][0])
    got = rig.run(doc, check_only=True)["widgets"]
    assert [one["status"] for one in got] == ["ok", "error"]
    answer = rig.post("dashboards.validate", {"document": doc}).json()["data"]
    assert all(one["path"].startswith("/widgets/1") for one in answer["issues"] if one["severity"] == "error")
    document = json.loads(answer["document"])["widgets"]
    assert document == [ok(), None if name != "SQL that is wrong" else BAD[name][0]]  # a wrong statement has its shape
    rig.write(doc)
    named = isinstance(BAD[name][0], dict) and "id" in BAD[name][0]
    assert [one["params"] for one in served(rig)["param_deps"]] == [[], None][
        : 1 + named
    ]  # nobody can say what it reads
    rig.write({**board(ok()), "id": "other"})
    listed = {one["id"]: one["status"] for one in read(rig, "dashboards.list")["dashboards"]}
    assert (listed["board"], listed["other"]) == ("errors", "ok")


@pytest.mark.parametrize("step", [5, None, {"id": "all", "kind": "zzz"}, {**sql("all", "SELECT 1 AS n"), "zzz": 1}])
def test_a_broken_shared_step_stops_the_cards_that_read_it_alone(rig: Rig, step: Any) -> None:
    doc = board(card("reads", output="all"), card("through", fn("few", "limit", "all", count=1)), ok(), steps=[step])
    got = rig.run(doc)["widgets"]
    assert [one["status"] for one in got] == ["error", "error", "ok"]
    assert all(one["issues"] for one in got[:2])
    rig.write(doc)
    known = [one["params"] for one in served(rig)["param_deps"]]
    assert known[2] == []
    if isinstance(step, dict):
        assert known[:2] == [None, None]


@pytest.mark.parametrize(
    "param",
    [5, {"name": 5, "type": "number"}, {"name": "p", "type": "zzz"}, {"name": "p", "type": "number", "zzz": 1}],
)
def test_a_broken_parameter_stops_the_cards_that_read_it_alone(rig: Rig, param: Any) -> None:
    doc = board(card("reads", sql("s", "SELECT :p AS n")), ok(), params=[param])
    got = rig.run(doc, params={"p": 1})  # the address still has its value: no reason to refuse the run
    assert [one["status"] for one in got["widgets"]] == ["error", "ok"]
    rig.write(doc)
    assert [one["params"] for one in served(rig)["param_deps"]][1] == []


def test_a_broken_cards_values_in_the_address_do_not_refuse_the_run(rig: Rig) -> None:
    bad = {**ok("bad"), "params": [{"name": 5}]}
    got = rig.run(board(ok(), bad), widget_params={"bad": {"p": 1}})
    assert got["issues"] == []  # what its parameters are nobody can say, so nothing is said of the value
    assert [one["status"] for one in got["widgets"]] == ["ok", "error"]


def test_thousands_of_mistakes_in_one_card_hide_no_other_cards(rig: Rig) -> None:
    """The checker lists 1,000 issues in all; what a card says is its own."""
    wrong = card("wrong", sql("s", "SELECT nope FROM r_postings"))
    crowd = {**ok("crowd"), "visualization": {"type": "table", "columns": [{"key": "a", "label": "{{x}}"}] * 200}}
    six = [{**crowd, "id": f"crowd{i}"} for i in range(6)]
    got = rig.run(board(*six, ok(), wrong))["widgets"]
    assert [one["status"] for one in got] == ["error"] * 6 + ["ok", "error"]
    assert got[-1]["issues"][0]["args"] == {"reason": "no such column: nope"}
    assert (codes(got[-1]), got[-1]["issues_total"], got[0]["issues_total"]) == (["SQL_ERROR"], 1, 200)


@pytest.mark.parametrize("first", [False, True])
def test_a_broken_part_never_takes_the_id_of_a_right_one(rig: Rig, first: bool) -> None:
    """The owner's rule for a card, a shared step and a parameter: the right one keeps it, wherever it stands."""

    def pair(right: dict[str, Any]) -> list[dict[str, Any]]:
        wrong = {**right, "zzz": 1}
        return [wrong, right] if first else [right, wrong]

    step, param = sql("all", "SELECT 7 AS n"), {"name": "p", "type": "number", "default": 5}
    good = [
        card("good", sql("s", "SELECT :p AS n")),
        card("reads", output="all"),
        card("last", fn("f", "firstRow", "all")),
    ]
    alone = rig.run(board(*good, steps=[step], params=[param]))
    doc = board(*pair(good[0]), *good[1:], steps=pair(step), params=pair(param))
    got = rig.run(doc, params={"p": 5}, widget_params={"good": {}})
    bad = 0 if first else 1
    assert but(cards_of(got), bad) == cards_of(alone)
    mine = got["widgets"][bad]
    assert (mine["id"], mine["status"], set(codes(mine))) == (None, "error", {"DUPLICATE_ID", "UNKNOWN_KEY"})
    assert [(one["name"], one["value"]) for one in got["params"]] == [("p", 5)]
    assert [one["status"] for one in rig.run(doc, widgets=["good"])["widgets"]] == ["ok"]
    rig.write(doc)
    now = served(rig)
    known: list[dict[str, Any]] = [
        {"widget": "good", "params": ["p"]},
        {"widget": "reads", "params": []},
        {"widget": "last", "params": []},
    ]
    assert now["param_deps"] == known
    assert [one is None for one in now["document"]["widgets"][:2]] == [first, not first]


# -- fix round 1: one part names another -------------------------------------------------------------------------------

YEAR = {"name": "year", "type": "number", "default": 2026}


@pytest.mark.parametrize(
    "param",
    [{"type": "number"}, {**YEAR, "name": 5}, {**YEAR, "name": "other"}, {**YEAR, "name": "y" * 65}, None, 5],
    ids=["no name", "a number", "renamed", "too long", "null", "five"],
)
def test_v1_a_period_of_a_broken_parameter_stops_the_cards_that_read_it(rig: Rig, param: Any) -> None:
    days = "SELECT :period_from AS n"
    cards = [
        ok(),
        card("reads", sql("s", days)),
        card("text", sql("s", "SELECT 1 AS n"), helpText="{{period.from}}"),
        card("through", output="all"),
        card("own", sql("s", days), params=[{**YEAR, "name": "mine"}], period={"year": "mine"}),
    ]
    doc = board(*cards, params=[param], period={"year": "year"}, steps=[sql("all", days)])
    got = rig.run(doc, params={"year": 2026})
    assert [one["status"] for one in got["widgets"]] == ["ok", "error", "error", "error", "ok"]
    assert codes(got["widgets"][1]) == codes(got["widgets"][2]) == codes(got["widgets"][3]) == ["UNKNOWN_REF"]
    assert "UNKNOWN_REF" in codes(got)


def told_of(got: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    return [(one["code"], one["args"]) for one in got["issues"]]


def test_v2_what_is_asked_of_a_part_that_is_not_there_is_told_and_passed_over(rig: Rig) -> None:
    own = {"name": "p", "type": "number", "default": 1}
    doc = board(card("good", sql("s", "SELECT :p AS n"), params=[own]), ok("other"))
    got = rig.run(
        doc, widgets=["good", "gone"], params={"q": 1}, widget_params={"good": {"p": 2, "r": 1}, "lost": {"p": 1}}
    )
    assert [(one["id"], one["frame"]["rows"]) for one in got["widgets"]] == [("good", [["2"]])]
    assert told_of(got) == [
        ("NOT_THERE", {"name": "gone", "what": "card of this dashboard"}),
        ("NOT_THERE", {"name": "q", "what": "parameter of this dashboard"}),
        ("NOT_THERE", {"name": "r", "what": "parameter of this card"}),
        ("NOT_THERE", {"name": "lost", "what": "card of this dashboard"}),
    ]
    assert (got["issues_total"], {one["severity"] for one in got["issues"]}) == (4, {"warning"})
    assert rig.refused(doc, widgets=["gone", "lost"])[1]["code"] == "WIDGET_UNKNOWN"
    many = rig.run(doc, params={f"x{i}": 1 for i in range(100)})
    assert (len(many["issues"]), many["issues_total"]) == (20, 100)


@pytest.mark.parametrize(
    "bad", [None, 5, {**ok("bad"), "id": 5}, ok("renamed"), {k: v for k, v in ok().items() if k != "id"}]
)
def test_v2_a_card_that_lost_its_id_blanks_no_open_dashboard(rig: Rig, bad: Any) -> None:
    doc = board(ok(), bad)
    got = rig.run(doc, widget_params={"bad": {"p": 1}})
    assert (got["widgets"][0]["status"], len(got["widgets"])) == ("ok", 2)
    assert told_of(got) == [("NOT_THERE", {"name": "bad", "what": "card of this dashboard"})]
    assert [one["id"] for one in rig.run(doc, widgets=["good", "bad"])["widgets"]] == ["good"]


def test_v3_a_cards_own_step_wins_inside_it_and_the_clash_is_told_once(rig: Rig) -> None:
    doc = board(*(ok(f"g{i}") for i in range(3)), card("shared", output="s"), steps=[sql("s", "SELECT 3 AS n")])
    got = rig.run(doc)
    assert [(one["status"], codes(one), one["frame"]["rows"]) for one in got["widgets"]] == [
        *[("ok", [], [["1"]])] * 3,
        ("ok", [], [["3"]]),
    ]
    (one,) = got["issues"]
    assert (one["code"], one["severity"], one["path"], one["args"]) == (
        "OWN_STEP_WINS",
        "warning",
        "/steps/0/id",
        {"id": "s"},
    )


LOST_BOUNDS: list[dict[str, Any]] = [
    {"minParam": "low"},
    {"maxParam": "low"},
    {"showWhen": {"param": "low", "equals": 1}},
]


@pytest.mark.parametrize("bound", LOST_BOUNDS, ids=["min", "max", "show"])
def test_a_parameters_bound_that_names_a_broken_one_stops_no_card(rig: Rig, bound: dict[str, Any]) -> None:
    """`minParam`, `maxParam` and `showWhen` are of the window's control and change no value (B.1)."""
    given = {"name": "p", "type": "number", "default": 4, **bound}
    got = rig.run(board(card("a", sql("s", "SELECT :p AS n")), params=[{**YEAR, "name": 5}, given]))
    assert (got["widgets"][0]["status"], got["widgets"][0]["frame"]["rows"]) == ("ok", [["4"]])
    assert codes(got).count("UNKNOWN_REF") == 1  # said of the dashboard, and a save is refused


# -- fix round 2: a card's own parameters ------------------------------------------------------------------------------


@pytest.mark.parametrize("bound", LOST_BOUNDS, ids=["min", "max", "show"])
def test_r2_1_a_cards_own_parameters_bound_that_names_a_broken_one_does_not_stop_it(
    rig: Rig, bound: dict[str, Any]
) -> None:
    own = {"name": "p", "type": "number", "default": 4, **bound}
    got = rig.run(board(card("a", sql("s", "SELECT :p AS n"), params=[own]), ok(), params=[{**YEAR, "name": 5}]))
    a, good = got["widgets"]
    assert (a["status"], a["frame"]["rows"], codes(a), a["issues_total"]) == ("ok", [["4"]], ["UNKNOWN_REF"], 1)
    (key,) = bound
    assert a["issues"][0]["severity"] == "error"  # still a mistake of the document
    assert a["issues"][0]["path"].startswith(f"/widgets/0/params/0/{key}")
    assert (good["status"], codes(good)) == ("ok", [])


def test_r2_1_many_wrong_bounds_never_hide_what_stops_the_card(rig: Rig) -> None:
    """The first 20 issues of a part are kept: what stops the card is among them, whatever stands before it."""
    bounds = {"minParam": "low", "maxParam": "low", "showWhen": {"param": "low", "equals": 1}}
    many = [{"name": f"p{i}", "type": "number", "default": 1, **bounds} for i in range(20)]
    last = {"name": "gone", "type": "number", "default": 1, "inherits": True}
    a, good = rig.run(board(ok("a", params=[*many, last]), ok()))["widgets"]
    assert (a["status"], a["issues"][0]["path"], a["issues_total"]) == ("error", "/widgets/0/params/20/inherits", 61)
    assert good["status"] == "ok"
    b, _ = rig.run(board(ok("b", params=many), ok()))["widgets"]
    assert (b["status"], len(b["issues"]), b["issues_total"]) == ("ok", 20, 60)


def test_a_bound_of_a_wrong_shape_still_stops_the_cards_that_read_the_parameter(rig: Rig) -> None:
    given = {"name": "p", "type": "number", "default": 4, "minParam": 5}
    reads, good = rig.run(board(card("a", sql("s", "SELECT :p AS n")), ok(), params=[given]))["widgets"]
    assert (reads["status"], reads["issues"][0]["path"], good["status"]) == ("error", "/params/0/minParam", "ok")


LOST_YEAR = [{"type": "number", "default": 2026}, {**YEAR, "name": "other"}, {**YEAR, "name": 5}, None]
MONTH = {"name": "month", "type": "number", "default": 2}


@pytest.mark.parametrize("lost", LOST_YEAR, ids=["no name", "renamed", "a number", "null"])
def test_r2_2_a_card_whose_own_parameters_make_the_period_never_reads_the_broken_one(rig: Rig, lost: Any) -> None:
    """A card's parameter hides the dashboard's of its name (B.1), so the period's dates in that card are its own."""
    days, mine = "SELECT :period_from AS n", {**YEAR, "default": 2020}
    cards = [
        card("own", sql("s", days), params=[mine]),
        card("text", sql("s", "SELECT 1 AS n"), params=[mine], helpText="{{period.to}}"),
        card("named", sql("s", days), params=[{"name": "period_from", "type": "number", "default": 7}]),
        card("reads", sql("s", days)),
        card("shared", output="all", params=[mine]),
        card("day", output="all", params=[{"name": "period_from", "type": "number", "default": 7}]),
        card("lent", sql("s", days), params=[{**mine, "inherits": True}]),
        card("apart", output="all", params=[mine], period={"year": "year"}),
    ]
    doc = board(*cards, params=[lost, MONTH], period={"year": "year", "month": "month"}, steps=[sql("all", days)])
    got = {one["id"]: one for one in rig.run(doc)["widgets"]}
    assert (got["own"]["status"], codes(got["own"])) == ("ok", [])
    assert got["own"]["frame"]["rows"] == [["2020-02-01"]]
    assert (got["text"]["status"], got["text"]["help"]["template"]) == ("ok", "2020-02-29")
    assert (got["named"]["status"], got["named"]["frame"]["rows"]) == ("ok", [["7"]])
    for wid in ("reads", "shared", "day", "apart"):  # a shared step has the dashboard's values
        assert (got[wid]["status"], got[wid]["issues"][0]["path"]) == ("error", "/period/year"), wid
    assert got["lent"]["status"] == "error"


def test_r2_2_a_card_that_makes_a_part_of_the_period_reads_the_rest(rig: Rig) -> None:
    """Both of the period's parameters lost their name: a card with its own year alone still reads the month."""
    days = "SELECT :period_from AS n"
    year, month = {**YEAR, "default": 2020}, {**MONTH, "default": 3}
    cards = [
        card("both", sql("s", days), params=[year, month]),
        card("year", sql("s", days), params=[year]),
        card("month", sql("s", days), params=[month]),
    ]
    both, one, other = rig.run(board(*cards, params=[None, 5], period={"year": "year", "month": "month"}))["widgets"]
    assert (both["status"], both["frame"]["rows"]) == ("ok", [["2020-03-01"]])
    assert (one["status"], [x["path"] for x in one["issues"]]) == ("error", ["/period/month"])
    assert (other["status"], [x["path"] for x in other["issues"]]) == ("error", ["/period/year"])


def test_r2_2_a_parameter_called_as_the_periods_day_reads_no_period(rig: Rig) -> None:
    """The same with the period's parameter broken and still named: the plan says the card does not depend on it."""
    day = {"name": "period_from", "type": "number", "default": 7}
    c = card("c", sql("s", "SELECT :period_from AS n"), params=[day])
    doc = board(c, ok(), params=[{**YEAR, "type": "zzz"}], period={"year": "year"})
    rig.write(doc)
    assert served(rig)["param_deps"][0] == {"widget": "c", "params": []}
    got = rig.run(doc)["widgets"][0]
    assert (got["status"], got["frame"]["rows"]) == ("ok", [["7"]])


def test_r3_1_a_card_depends_on_what_its_parameters_inherit_read_or_not(rig: Rig) -> None:
    """A card is stopped by a parameter of its own without a value, and an inheriting one has the dashboard's: the card
    is run again when that one gets a value (B.11 `param_deps`)."""
    day = {"name": "period_from", "type": "number", "default": 7}
    unset = {"name": "year", "type": "number"}
    c = card("c", sql("s", "SELECT :period_from AS n"), params=[{**unset, "inherits": True}, day])
    doc = board(c, ok(params=[{**unset, "default": 1}]), params=[unset], period={"year": "year"})
    rig.write(doc)
    assert served(rig)["param_deps"] == [{"widget": "c", "params": ["year"]}, {"widget": "good", "params": []}]
    nameless = {**doc, "params": [{"type": "number"}]}
    rig.write(nameless)
    assert served(rig)["param_deps"][0] == {"widget": "c", "params": []}  # the dashboard's own names alone
    waits = rig.run(doc)["widgets"][0]
    assert (waits["status"], set(codes(waits))) == ("error", {"PARAM_UNSET"})
    assert rig.run(doc, params={"year": 2026})["widgets"][0]["status"] == "ok"


@pytest.mark.parametrize(
    "broken",
    [{}, {"default": "x"}, {"type": "select", "optionsFrom": "budgetTotals"}],
    ids=["unset", "default", "source"],
)
@pytest.mark.parametrize("text", ["SELECT 1 AS n", "SELECT :p AS n"], ids=["unread", "read"])
def test_r4_1_a_card_with_its_own_value_needs_none_of_the_dashboards(
    rig: Rig, broken: dict[str, Any], text: str
) -> None:
    """B.1: an inheriting parameter takes the dashboard's "with no value of its own"."""
    p = {"name": "p", "type": "number", **broken}
    own = {"name": "p", "type": "number", "inherits": True}
    cards = [card("c", sql("s", text), params=[own]), card("lent", output="all", params=[own])]
    doc = board(*cards, params=[p], steps=[sql("all", "SELECT :p AS n")])
    c, lent = rig.run(doc, widget_params={"c": {"p": 5}, "lent": {"p": 5}})["widgets"]
    assert (c["status"], c["frame"]["rows"], codes(c)) == ("ok", [["5" if ":p" in text else "1"]], [])
    assert lent["status"] == "error"  # a shared step has the dashboard's value, and it has none
    assert lent["issues"][0]["path"].startswith("/params/0")
    waits = rig.run(doc)["widgets"][0]
    assert waits["status"] == "error"
    assert any(one["path"].startswith("/params/0") for one in waits["issues"])  # the cause, where it stands


def test_r3_2_a_parameter_called_as_the_periods_day_is_whose_it_is(rig: Rig) -> None:
    """A card's own is unknown to a shared step; the dashboard's is what every card and shared step reads."""
    days, day = "SELECT :period_from AS n", {"name": "period_from", "type": "number", "default": 7}
    cards = [card("own", sql("s", days), params=[day]), card("lent", output="all", params=[day])]
    doc = board(*cards, params=[YEAR], period={"year": "year"}, steps=[sql("all", days)])
    rig.write(doc)
    assert [one["params"] for one in served(rig)["param_deps"]] == [[], ["year"]]
    doc = board(card("mine", sql("s", days)), card("lent", output="all"), params=[day, YEAR], period={"year": "year"})
    doc["steps"] = [sql("all", days)]
    rig.write(doc)
    assert [one["params"] for one in served(rig)["param_deps"]] == [["period_from"], ["period_from"]]
    doc["params"][1] = {"type": "number", "default": 1}  # the year lost its name, and no card reads it
    assert [(one["status"], one["frame"]["rows"]) for one in rig.run(doc)["widgets"]] == [("ok", [["7"]])] * 2


def test_r3_3_the_order_of_a_cards_issues_and_the_first_of_two_cards(rig: Rig) -> None:
    lost = {"name": "p", "type": "number", "default": 4, "minParam": "low"}
    a = card("a", sql("s", "SELECT 1 AS n"), params=[lost], area="1 / 1 / 2 / 5")
    got = rig.run(board(a, ok("b", area="1 / 1 / 2 / 5")))["widgets"][0]
    assert ([one["severity"] for one in got["issues"]], got["status"]) == (["error", "warning"], "ok")
    twice = rig.run(board(ok("a"), ok("a")), widget_params={"a": {"x": 1}})
    assert [one["path"] for one in twice["issues"] if one["code"] == "NOT_THERE"] == ["/widgets/0"]
    reads = card("r", sql("s", "SELECT :period_from AS n"))
    both = rig.run(board(reads, params=[YEAR], period={"year": "y", "month": "m"}))["widgets"][0]
    assert [one["path"] for one in both["issues"]] == ["/period/year"]


def test_r2_3_what_is_not_there_says_of_whom(rig: Rig) -> None:
    """A dashboard's parameter given to a card that has none of the name: it is the dashboard's, and not that card's."""
    a = card("a", sql("s", "SELECT :low AS n"), title="Food")
    doc = board(a, ok("b"), params=[{**YEAR, "name": "low"}])
    given: dict[str, Any] = {"params": {"q": 1}, "widget_params": {"a": {"low": 9}, "b": {"low": 9}, "gone": {"x": 1}}}
    got = rig.run(doc, **given)
    assert [(one["args"], one["path"], one["widget"]) for one in got["issues"]] == [
        ({"name": "q", "what": "parameter of this dashboard"}, "", None),
        ({"name": "low", "what": "parameter of this card"}, "/widgets/0", "Food"),
        ({"name": "low", "what": "parameter of this card"}, "/widgets/1", "b"),
        ({"name": "gone", "what": "card of this dashboard"}, "", None),
    ]
    assert got["widgets"][0]["frame"]["rows"] == [["2026"]]
    agent = ran_as_agent(rig, doc, **given)
    assert (agent["issues"], agent["issues_total"]) == (got["issues"], 4)


def test_of_three_parameters_with_one_name_the_first_clash_is_said(rig: Rig) -> None:
    p = {**YEAR, "name": "p"}
    got = rig.run(board(card("a", sql("s", "SELECT :p AS n")), ok(), params=[p, p, p]))["widgets"]
    assert ([one["path"] for one in got[0]["issues"]], got[1]["status"]) == (["/params/1/name"], "ok")


def test_one_shared_step_never_takes_all_the_memory(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    limited(monkeypatch, frames_bytes=400_000)
    big = sql("big", f"{ROWS} SELECT x, printf('%0200d', x) AS y FROM n")
    got = rig.run(
        board(card("a", output="big"), card("b", sql("s", f"{ROWS} SELECT x FROM n WHERE x < 50")), steps=[big])
    )
    assert [codes(one) for one in got["widgets"]] == [["ROWS_CAPPED"], []]


def test_a_shipped_theme_that_fails_hides_no_other_and_the_fallback_neither(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    whole = read(rig, "dashboard_themes.list")["themes"]
    rig.container.log.failures_expected = True
    failing(monkeypatch, themes, "_shipped", lambda _pack, fid, *_: fid == themes.FALLBACK)
    got = read(rig, "dashboard_themes.list")
    assert [one for one in got["themes"] if one["id"] != themes.FALLBACK] == [
        one for one in whole if one["id"] != themes.FALLBACK
    ]
    assert (got["fallback"]["unreadable"], got["fallback"]["document"]) == ("failed", None)


def test_a_broken_shared_step_never_takes_the_id_of_a_cards_own(rig: Rig) -> None:
    broken = {**sql("s", "SELECT 9 AS n"), "zzz": 1}
    got = rig.run(board(ok(), card("reads", output="s"), steps=[broken]))
    assert codes(got) == ["UNKNOWN_KEY"]  # no word of a clash: the mistake is the broken one's
    assert [one["status"] for one in got["widgets"]] == ["ok", "error"]


def test_a_reference_two_right_steps_answer_is_an_error_of_its_cards(rig: Rig) -> None:
    """Which of them is meant nobody can say, and a figure is never a guess."""
    two = [sql("all", "SELECT 7 AS n"), sql("all", "SELECT 8 AS n")]
    got = rig.run(board(card("reads", output="all"), ok(), steps=two))["widgets"]
    assert [one["status"] for one in got] == ["error", "ok"]


def test_of_two_cards_with_one_id_the_first_keeps_it(rig: Rig) -> None:
    good = card("a", sql("s", "SELECT :p AS n"))
    doc = board(good, ok("a"), params=[{"name": "p", "type": "number", "default": 1}])
    assert [one["status"] for one in rig.run(doc)["widgets"]] == ["ok", "error"]
    rig.write(doc)
    assert served(rig)["param_deps"] == [{"widget": "a", "params": ["p"]}]


@pytest.mark.parametrize(
    "doc",
    [
        {**board(ok()), "widgets": 5},
        {**board(ok()), "widgets": []},
        {**board(ok()), "layout": 5},
        {**board(ok()), "zzz": 1},
        {**board(ok()), "period": {"year": 5}},
        {**board(ok()), "schemaVersion": 4},
    ],
)
def test_a_broken_frame_fails_that_dashboard_alone(rig: Rig, doc: dict[str, Any]) -> None:
    rig.write(doc)
    rig.write({**board(ok()), "id": "other"})
    assert rig.refused("board")[0] == 422
    assert rig.run("other")["widgets"][0]["status"] == "ok"
    assert {"board", "other"} <= {one["id"] for one in read(rig, "dashboards.list")["dashboards"]}


# -- a fault of ours ---------------------------------------------------------------------------------------------------

BROKEN = "recipes.part_failed"


def failing(monkeypatch: pytest.MonkeyPatch, target: Any, name: str, when: Any) -> None:
    """`target.name` raises once its arguments satisfy `when`."""
    real = getattr(target, name)

    def boom(*args: Any, **kwargs: Any) -> Any:
        if when(*args, **kwargs):
            msg = "secret 12.34 of Assets:Bank"
            raise RuntimeError(msg)
        return real(*args, **kwargs)

    monkeypatch.setattr(target, name, boom)


def told(rig: Rig) -> list[dict[str, object]]:
    return [fields for event, fields in rig.container.log.lines if event.name == BROKEN]


FAULTS: dict[str, Any] = {
    "a step": (run._Steps, "_sql", lambda _s, _step, place, _i: place[:2] == ("widgets", 1)),
    "its answer": (run._Answer, "card", lambda _s, _steps, i, *_: i == 1),
    "its help": (run, "_help", lambda text, *_: text == "h"),
    "its parameters": (run, "resolve", lambda *_a, **_k: len(_a) > 4 and _a[4][:2] == ("widgets", 1)),
    "what it asks of the limits": (run._Cards, "_within", lambda _s, i: i == 1),
    "the answer it is written to": (run_operation, "_card", lambda one, _lists: one.id == "bad"),
    "the check of its links": (dashboard_links, "links", lambda _viz, at: at[1] == 1),
}


@pytest.mark.parametrize("name", FAULTS)
def test_an_exception_in_one_cards_work_is_that_cards(rig: Rig, monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    bad = ok("bad", helpText="h", params=[{"name": "p", "type": "number", "default": 1}])
    whole = rig.run(board(ok(), bad, ok("last")))
    target, function, when = FAULTS[name]
    rig.container.log.failures_expected = True
    failing(monkeypatch, target, function, when)
    got = rig.run(board(ok(), bad, ok("last")))
    assert but(cards_of(got), 1) == but(cards_of(whole), 1)
    mine = got["widgets"][1]
    assert (mine["id"], mine["status"], codes(mine), mine["frame"]) == ("bad", "error", ["INTERNAL"], None)
    (line,) = told(rig)
    assert line["exception_type"] == "RuntimeError"
    assert "secret" not in repr({k: v for k, v in line.items() if k != "exception"})
    assert "secret" not in json.dumps(got)


def test_a_part_our_checker_fails_on_is_told_once_and_no_later_stage_reads_it(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig.container.log.failures_expected = True
    reached: list[str] = []

    def fails(name: str) -> Any:
        real = getattr(check, name)

        def on(doc: Any, *args: Any, **kwargs: Any) -> Any:
            each = next(one for one in (*args, *kwargs.values()) if isinstance(one, check._Stages))

            def boom() -> None:
                reached.append(name)
                raise RuntimeError

            each(("widgets", 1), boom)
            return real(doc, *args, **kwargs)

        return on

    for name in STAGES:
        monkeypatch.setattr(check, name, fails(name))
    got = rig.run(board(ok(), ok("bad")))["widgets"]
    assert [(one["status"], codes(one), one["issues_total"]) for one in got] == [
        ("ok", [], 0),
        ("error", ["INTERNAL"], 1),
    ]
    assert (reached, len(told(rig))) == (["over_limits"], 1)


def test_a_mirror_that_cannot_be_read_is_no_cards_fault(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run_apart.RunSql, "query", lambda *_a, **_k: MirrorUnavailable("cannot_open", "gone"))
    assert rig.refused(board(ok(), ok("other")))[1]["code"] == "MIRROR_UNAVAILABLE"
    assert told(rig) == []


@pytest.mark.parametrize("number", ["1e400", "9" * 5000], ids=["exponent", "digits"])
def test_a_number_nobody_can_read_is_its_cards(rig: Rig, number: str) -> None:
    text = json.dumps(board(ok(), ok("bad", params=[{"name": "p", "type": "number", "default": 5}])))
    (rig.folder / "board.json").write_text(text.replace('"default": 5', f'"default": {number}'), encoding="utf-8")
    got = rig.run("board")["widgets"]
    assert [(one["status"], codes(one)) for one in got] == [("ok", []), ("error", ["BAD_VALUE"])]
    first = got[1]["issues"][0]
    assert (first["path"], first["args"]["rule"]) == (
        "/widgets/1/params/0/default",
        "it holds a number too large to read",
    )


def test_no_memory_for_one_cards_balances_is_no_mirror_that_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A series is worked out while the mirror is read, and the read takes a `MemoryError` for its own (S2522)."""
    rig = ledger_rig(tmp_path)
    rig.container.log.failures_expected = True

    def full(*_: Any) -> Any:
        raise MemoryError

    monkeypatch.setattr("app.measures.ledger._Rows._held_by", full)
    figures = {"id": "s", "kind": "ledger", "ledger": {"measure": "balance"}}
    got = rig.run(board(card("bad", figures), ok()))["widgets"]
    assert [(one["status"], codes(one)) for one in got] == [("error", ["INTERNAL"]), ("ok", [])]


def test_the_log_names_each_kind_of_part() -> None:
    (part, *_) = RECIPE_PART_FAILED.fields
    assert part.values == frozenset(get_args(Part.__value__))


def test_a_check_of_many_mistakes_weighs_them_in_the_cache(rig: Rig) -> None:
    """20 issues are kept for each part, up to 500 parts: a small file must not hold megabytes nobody counts."""
    rig.write(board(ok(), *({**{f"k{j}": 1 for j in range(30)}, "id": f"c{i}"} for i in range(100))))
    read(rig, "dashboards.list")
    size = (rig.folder / "board.json").stat().st_size
    assert rig.ws.recipe_cache.weight > size + 100 * 20 * 100


STAGES = ("references", "stage4", "scan", "stage6", "over_limits")


@pytest.mark.parametrize("name", STAGES)
def test_an_exception_in_the_checker_on_one_card_is_that_cards_and_is_not_kept(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """A stage meets a value it cannot take, in the card `bad` alone."""

    class Mine(dict[str, Any]):
        @override
        def get(self, key: str, default: Any = None) -> Any:
            msg = "a value nobody expected"
            raise RuntimeError(msg)

        @override
        def items(self) -> Any:
            return self.get("")

    rig.container.log.failures_expected = True
    real = getattr(check, name)

    def on(doc: dict[str, Any], *args: Any, **kwargs: Any) -> Any:
        widgets = [Mine(one) if i == 1 else one for i, one in enumerate(doc["widgets"])]
        return real({**doc, "widgets": widgets}, *args, **kwargs)

    doc = board(ok(), ok("bad"), ok("last"))
    rig.write(doc)
    with monkeypatch.context() as broken:
        broken.setattr(check, name, on)
        got = rig.run("board")["widgets"]
        assert [(one["status"], codes(one)) for one in got] == [("ok", []), ("error", ["INTERNAL"]), ("ok", [])]
    assert [one["status"] for one in rig.run("board")["widgets"]] == ["ok"] * 3  # the fault was not kept


def test_an_exception_while_a_query_is_read_leaves_the_next_card_its_own_rows(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig.container.log.failures_expected = True
    n: list[int] = []

    def once(*_a: Any) -> bool:
        n.append(1)
        return len(n) == 1

    failing(monkeypatch, run_apart, "_wire", once)
    got = rig.run(board(ok("bad"), card("good", sql("s", "SELECT 2 AS n"))))["widgets"]
    assert [(one["status"], one["frame"] and one["frame"]["rows"]) for one in got] == [("error", None), ("ok", [["2"]])]


def test_an_exception_in_a_dashboard_parameter_stops_its_readers(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:

    rig.container.log.failures_expected = True
    failing(monkeypatch, params, "_one", lambda _p, name, *_: name == "p")
    names = [{"name": n, "type": "number", "default": 1} for n in ("p", "q")]
    doc = board(card("reads", sql("s", "SELECT :p AS n")), card("other", sql("s", "SELECT :q AS n")), params=names)
    got = rig.run(doc)
    assert [codes(one) for one in got["widgets"]] == [["INTERNAL"], []]
    assert [one["value"] for one in got["params"]] == [None, 1]


# -- the run's time ----------------------------------------------------------------------------------------------------


class Clock:
    def __init__(self) -> None:
        self.ahead = 0.0

    def monotonic(self) -> float:
        return time.monotonic() + self.ahead


def slow(monkeypatch: pytest.MonkeyPatch, *names: str) -> Clock:
    """The cards `names` take 61 seconds each, on a clock of ours."""
    clock = Clock()
    monkeypatch.setattr(run_operation, "time", SimpleNamespace(monotonic=clock.monotonic))
    real = run._Steps._sql

    def slowly(self: Any, step: Any, place: Any, issues: Any) -> Any:
        found = real(self, step, place, issues)
        if self.doc["widgets"][place[1]]["id"] in names:
            clock.ahead += 61
        return found

    monkeypatch.setattr(run._Steps, "_sql", slowly)
    return clock


def test_at_the_deadline_the_cards_done_are_answered_and_the_others_say_why(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    doc = board(ok("first"), ok("slow"), ok("late"), card("never", sql("s", "SELECT nope FROM r_postings")))
    whole = rig.run(doc)
    slow(monkeypatch, "slow")
    got = rig.run(doc)["widgets"]
    assert (got[0], got[1], got[3]) == tuple(cards_of(whole)[i] for i in (0, 1, 3))
    assert (got[2]["status"], codes(got[2]), got[2]["issues"][0]["args"]) == (
        "error",
        ["RUN_DEADLINE"],
        {"seconds": 60},
    )


def test_a_card_without_sql_never_waits_for_one_with_it(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    """The order of a run: the cards that run no SQL first, then the others in the file's order."""
    flow = {"id": "s", "kind": "ledger", "ledger": {"measure": "flow", "by": ["account"]}}
    slow(monkeypatch, "slow")
    got = rig.run(board(ok("slow"), card("figures", flow), ok("late")))["widgets"]
    assert [one["status"] for one in got] == ["ok", "ok", "error"]


def test_a_query_that_never_ends_leaves_what_was_done(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    limited(monkeypatch, run_s=4.0)
    forever = "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n) SELECT count(*) AS n FROM n"
    got = rig.run(board(ok(), card("slow", sql("s", forever))))["widgets"]
    assert [(one["status"], codes(one)) for one in got] == [("ok", []), ("error", ["RUN_DEADLINE"])]


# -- the limits all cards share ----------------------------------------------------------------------------------------


def test_too_many_statements_are_the_error_of_the_card_with_the_most(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    limited(monkeypatch, statements=3)
    many = card("many", sql("a", "SELECT 1 AS n"), fn("b", "limit", "a", count=1), output="b")
    assert [one["status"] for one in rig.run(board(many, ok(), ok("x")))["widgets"]] == ["ok"] * 3
    got = rig.run(board(ok("a"), ok("b"), ok("c"), ok("d")))["widgets"]
    assert [codes(one) for one in got] == [[], [], [], ["TOO_MANY"]]


def years(n: int) -> list[dict[str, Any]]:
    """`n` parameters, each with a list of 100 options of its own."""
    lists = [{"$gen": "yearRange", "startYear": 2000 + i, "count": 100} for i in range(n)]
    return [{"name": f"p{i}", "type": "select", "options": one, "default": 1990} for i, one in enumerate(lists)]


@pytest.mark.parametrize("first", [False, True])
def test_too_many_options_are_the_error_of_the_card_that_has_them(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, first: bool
) -> None:
    limited(monkeypatch, options=450)
    good, bad = ok(params=years(1)), ok("bad", params=years(5))
    alone = cards_of(rig.run(board(good)))
    got = rig.run(board(*((bad, good) if first else (good, bad))))
    assert but(cards_of(got), 0 if first else 1) == alone
    mine = got["widgets"][0 if first else 1]
    assert (mine["status"], codes(mine), mine["params"]) == ("error", ["TOO_MANY"], [])
    assert len(got["option_lists"]) == 1


@pytest.mark.parametrize("first", [False, True])
def test_texts_too_long_for_the_answer_are_the_error_of_their_card(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, first: bool
) -> None:
    limited(monkeypatch, answer_bytes=100_000)
    good, bad = ok(helpText="short"), ok("bad", helpText="x" * 60_000)
    alone = cards_of(rig.run(board(good)))
    got = rig.run(board(*((bad, good) if first else (good, bad))))
    assert but(cards_of(got), 0 if first else 1) == alone
    mine = got["widgets"][0 if first else 1]
    assert (mine["status"], codes(mine), mine["help"]) == ("error", ["TOO_MANY"], None)


ROWS = "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n WHERE x < 3000)"


@pytest.mark.parametrize("limit", ["frames_bytes", "answer_bytes"])
def test_one_card_never_takes_all_the_room_for_rows(rig: Rig, monkeypatch: pytest.MonkeyPatch, limit: str) -> None:
    good = card("good", sql("s", f"{ROWS} SELECT x FROM n WHERE x < 50"))
    alone = cards_of(rig.run(board(good)))
    limited(monkeypatch, **{limit: 400_000})
    got = rig.run(board(card("big", sql("s", f"{ROWS} SELECT x, printf('%0200d', x) AS y FROM n")), good))
    assert but(cards_of(got), 0) == alone
    assert codes(got["widgets"][0]) == ["ROWS_CAPPED"]


def test_the_check_prepares_each_cards_first_statement_before_any_second(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The check's time for SQL is one for all: a card of many costly statements uses it up after the others."""
    asked: list[str] = []
    real = stage6.prepare_apart

    def seen(statements: Any, *more: Any) -> Any:
        asked.extend(str(text) for text, _ in statements)
        return real(statements, *more)

    monkeypatch.setattr(stage6, "prepare_apart", seen)
    many = card("many", *(sql(f"s{i}", f"SELECT {i} AS a") for i in range(3)))
    rig.run(board(many, ok(), steps=[sql("all", "SELECT 9 AS a")]))
    order = [next(n for n in ("9 AS a", "0 AS a", "1 AS n", "1 AS a", "2 AS a") if n in text) for text in asked]
    assert order == ["9 AS a", "0 AS a", "1 AS n", "1 AS a", "2 AS a"]


def test_a_card_that_fails_as_it_is_written_gives_its_room_back(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    """Three cards draw one step in an answer with room for two."""
    shared = sql("all", f"{ROWS} SELECT x FROM n WHERE x < 500")
    doc = board(
        card("bad", output="all", helpText="h"), card("b", output="all"), card("c", output="all"), steps=[shared]
    )
    whole = rig.run(doc)
    limited(monkeypatch, answer_bytes=10_200)
    assert [codes(one) for one in rig.run(doc)["widgets"]] == [[], [], ["ROWS_CAPPED"]]
    rig.container.log.failures_expected = True
    failing(monkeypatch, run, "_asks_lines", lambda text: text == "h")
    got = rig.run(doc)
    assert codes(got["widgets"][0]) == ["INTERNAL"]
    assert but(cards_of(got), 0) == but(cards_of(whole), 0)


# -- an AI app ---------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("first", [False, True])
def test_an_ai_app_gets_the_others_when_one_cards_texts_are_too_long(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, first: bool
) -> None:
    monkeypatch.setattr(run_operation, "AgentLimits", lambda: AgentLimits(answer_bytes=100_000))
    good, bad, third = ok(helpText="short"), ok("bad", helpText="x " * 15_000), ok("third", helpText="y " * 12_000)
    cards = (bad, good, third) if first else (good, bad, third)
    got = ran_as_agent(rig, board(*cards))["widgets"]
    told = {one["id"]: (one["status"], codes(one)) for one in got}
    assert told == {"good": ("ok", []), "third": ("ok", []), "bad": ("error", ["TOO_MANY"])}


def test_an_exception_while_an_ai_apps_answer_is_cut_is_one_cards(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    whole = ran_as_agent(rig, board(ok(), ok("bad"), ok("last")))
    rig.container.log.failures_expected = True
    failing(monkeypatch, agent_answer, "_bare", lambda one: one.id == "bad" and one.frame is not None)
    got = ran_as_agent(rig, board(ok(), ok("bad"), ok("last")))
    assert but(cards_of(got), 1) == but(cards_of(whole), 1)
    assert codes(got["widgets"][1]) == ["INTERNAL"]


# -- the files of a list -----------------------------------------------------------------------------------------------

HOSTILE: dict[str, bytes] = {
    "empty": b"",
    "no JSON": b"{",
    "a list": b"[1]",
    "deep": b"[" * 100_000,
    "half a character in its title": b'{"schemaVersion": 3, "id": "hostile", "title": "\\ud800", "name": "\\ud800"}',
    "half a character in its id": b'{"schemaVersion": 3, "id": "\\udfff", "title": "x", "description": "\\ud801"}',
    "a number nobody can hold": b'{"schemaVersion": 1e99999999999999999999, "id": "hostile", "title": 1e400}',
    "a very long number": b'{"schemaVersion": ' + b"9" * 4000 + b', "id": "hostile"}',
    "keys of every wrong type": b'{"schemaVersion": 3, "id": "hostile", "origin": 5, "params": 5, "widgets": {}}',
    "bytes that are no text": b"\xff\xfe{}",
}


@pytest.mark.parametrize("op", ["dashboards.list", "dashboard_themes.list"])
@pytest.mark.parametrize("name", HOSTILE)
def test_one_hostile_file_hides_no_other(rig: Rig, op: str, name: str) -> None:
    where = rig.folder if op == "dashboards.list" else rig.folder.parent / "dashboard-themes"
    where.mkdir(exist_ok=True)
    key = "dashboards" if op == "dashboards.list" else "themes"
    (where / "good.json").write_text(json.dumps({**board(ok()), "id": "good"}), encoding="utf-8")
    alone = read(rig, op)[key]
    (where / "hostile.json").write_bytes(HOSTILE[name])
    now = read(rig, op)[key]
    assert [one for one in now if one["path"] != "hostile.json"] == alone
    (mine,) = [one for one in now if one["path"] == "hostile.json"]
    assert mine["status"] in ("errors", "newer")
    if op == "dashboards.list":
        assert rig.run("good")["widgets"][0]["status"] == "ok"


@pytest.mark.parametrize("where", ["facts_of", "_check"])
@pytest.mark.parametrize("op", ["dashboards.list", "dashboard_themes.list"])
def test_an_exception_on_one_file_is_that_files(rig: Rig, monkeypatch: pytest.MonkeyPatch, op: str, where: str) -> None:
    dashboards = op == "dashboards.list"
    held = rig.folder if dashboards else rig.folder.parent / "dashboard-themes"
    held.mkdir(exist_ok=True)
    for fid in ("a", "bad", "c"):
        (held / f"{fid}.json").write_text(json.dumps({**board(ok()), "id": fid}), encoding="utf-8")
    key = "dashboards" if dashboards else "themes"
    module: Any = store if dashboards else themes
    rig.container.log.failures_expected = True
    with monkeypatch.context() as broken:
        if where == "facts_of":
            failing(broken, module, "facts_of", lambda name, *_: name == "bad.json")
        else:
            checks = "check_text" if dashboards else "check_theme"
            failing(broken, module, checks, lambda text, *_a, **_k: '"id": "bad"' in text)
        now = read(rig, op)[key]
        assert len(told(rig)) == 1
        if dashboards:
            assert rig.run("a")["widgets"][0]["status"] == "ok"  # the other files are only its links' targets
    whole = read(rig, op)[key]
    assert [one for one in now if one["path"] != "bad.json"] == [one for one in whole if one["path"] != "bad.json"]
    (mine,) = [one for one in now if one["path"] == "bad.json"]
    assert (mine["status"], mine["unreadable"], mine["not_shown"]["code"]) == ("errors", "failed", "FILE_UNREADABLE")


def test_an_exception_on_one_theme_that_was_read_is_that_themes(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    held = rig.folder.parent / "dashboard-themes"
    held.mkdir()
    for fid in ("bad", "good"):
        (held / f"{fid}.json").write_text(json.dumps({"id": fid, "name": fid}), encoding="utf-8")
    rig.container.log.failures_expected = True
    failing(monkeypatch, themes, "_workspace", lambda _pack, fid, *_: fid == "bad")
    listed = {one["path"]: one["unreadable"] for one in read(rig, "dashboard_themes.list")["themes"] if one["path"]}
    assert listed == {"bad.json": "failed", "good.json": None}


def test_an_exception_on_a_file_without_an_id_or_on_a_links_target_is_that_ones(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig.container.log.failures_expected = True
    (rig.folder / "nameless.json").write_text('{"schemaVersion": 3, "title": "nameless"}', encoding="utf-8")
    rig.write({**board(ok()), "id": "good"})
    rig.write({**board(ok()), "id": "other"})
    failing(monkeypatch, store, "check_text", lambda text, *_a, **_k: "nameless" in text)
    listed = {one["path"]: one["unreadable"] for one in read(rig, "dashboards.list")["dashboards"] if one["path"]}
    assert listed == {"good.json": None, "nameless.json": "failed", "other.json": None}
    failing(monkeypatch, store.Store, "_target", lambda _s, fid: fid == "other")
    linked = {"type": "kpi", "clickLink": {"page": "dashboard", "query": {"tab": "other", "x": "1"}}}
    (one,) = rig.run(board(ok(visualization=linked)))["widgets"]
    assert (one["status"], codes(one)) == ("ok", [])  # nothing is said of a dashboard nobody could read


def test_a_file_the_system_will_not_describe_hides_no_other(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:

    rig.write({**board(ok()), "id": "good"})
    rig.write({**board(ok()), "id": "odd"})
    real = folder.os.scandir

    class Entry:
        def __init__(self, entry: Any) -> None:
            self.name = entry.name
            self.entry = entry

        def is_file(self, *, follow_symlinks: bool) -> bool:
            if self.name == "odd.json":
                raise PermissionError
            return bool(self.entry.is_file(follow_symlinks=follow_symlinks))

    class Found:
        def __init__(self, path: Any) -> None:
            self.found = real(path)

        def __enter__(self) -> Any:
            return iter([Entry(one) for one in self.found])

        def __exit__(self, *_: object) -> None:
            self.found.close()

    monkeypatch.setattr(folder.os, "scandir", Found)
    assert "good" in {one["id"] for one in read(rig, "dashboards.list")["dashboards"]}


def test_an_unexpected_failure_that_no_test_expects_fails_it(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    """The recorder of every test's app raises on a contained fault: a bug of ours never passes as one card's error."""
    failing(monkeypatch, run, "_help", lambda *_: True)
    assert rig.refused(board(ok(helpText="h")))[1]["code"] == "INTERNAL"
