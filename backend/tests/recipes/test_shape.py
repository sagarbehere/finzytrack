"""The checker's stage 2: the version 3 models (B-core B.1, B.3 stage 2; M15; [RR-F18]; S2500).

Spec: B.1's tables (every key, `R`/`o`; a format 3 document is a closed object, ADR-0038's B-core amendment), B.3 stage
2 ("unknown keys, wrong types and enums are located; a key close to exactly one allowed key (M15's distances: 1 for
keys of four letters or fewer, else 2) is suggested … A version 3 document is checked by version 3 rules only: a
near-miss in it is an error, never a warning"). Each refusal sits beside what must pass (EP-29).
"""

from __future__ import annotations

from typing import Any, cast

import pytest

from app.recipes.core.nearmiss import distance, near_miss
from app.recipes.usecases.check import check_text
from tests.recipes.support import LEDGER_STEP, both, errors, found, month, text_of

pytestmark = [pytest.mark.cap("CAP-DASH-SCHEMA"), pytest.mark.cap("CAP-DASH-VALIDATION")]


def test_b1s_example_is_a_format_3_dashboard_with_no_issue_and_comes_back_as_its_document() -> None:
    doc = month()
    as_text, as_value = both(doc)
    assert as_text.issues == ()
    assert as_value.issues == ()
    assert as_text.document == doc
    assert as_value.document == doc


@pytest.mark.parametrize(
    "step",
    [
        LEDGER_STEP,
        {"id": "main", "kind": "bql", "bql": "SELECT account, sum(position)", "columns": {"x": "number"}},
        {"id": "main", "kind": "fn", "fn": "budget_for_range", "args": {"from": "{{period.from}}", "n": 2}},
        {"id": "main", "kind": "sql", "sql": "SELECT 1 AS n", "inputs": []},
    ],
    ids=["ledger", "bql", "fn", "sql"],
)
def test_each_step_kind_is_read(step: dict[str, Any]) -> None:
    doc = month()
    doc["widgets"][0]["steps"] = [step]
    assert found(doc) == []


def test_a_widget_may_draw_a_shared_step_with_no_steps_of_its_own() -> None:
    doc = month()
    doc["steps"] = [LEDGER_STEP]
    del doc["widgets"][0]["steps"]
    doc["widgets"][0]["output"] = "main"
    assert found(doc) == []


DROP = object()
"""Removes the key (`changed`)."""


def changed(at: str, key: str, value: object) -> dict[str, Any]:
    """`month()` with `key` of the object at `at` (a JSON Pointer) set to `value`, or removed for `DROP`."""
    doc = month()
    node: Any = doc
    for part in at.split("/")[1:]:
        node = cast("list[Any]", node)[int(part)] if isinstance(node, list) else cast("dict[str, Any]", node)[part]
    if value is DROP:
        del node[key]
    else:
        node[key] = value
    return doc


S0 = "/widgets/0/steps/0"


@pytest.mark.parametrize(
    ("at", "key", "value", "expected"),
    [
        pytest.param("", "colour", "x", [("UNKNOWN_KEY", "/colour")], id="unknown top key"),
        pytest.param("/layout", "widgets", [], [("UNKNOWN_KEY", "/layout/widgets")], id="v2 layout.widgets"),
        pytest.param("/params/0", "engine", "x", [("UNKNOWN_KEY", "/params/0/engine")], id="unknown param key"),
        pytest.param(S0, "engine", "sqlite", [("UNKNOWN_KEY", f"{S0}/engine")], id="v2 engine"),
        pytest.param("/widgets/0", "gridArea", "1 / 1 / 2 / 2", [("UNKNOWN_KEY", "/widgets/0/gridArea")], id="v2 area"),
        pytest.param("/period", "from_", "year", [("UNKNOWN_KEY", "/period/from_")], id="a field name, not its key"),
        pytest.param("", "title", DROP, [("MISSING_KEY", "/title")], id="no title"),
        pytest.param("/widgets/0", "visualization", DROP, [("MISSING_KEY", "/widgets/0/visualization")], id="no viz"),
        pytest.param(S0, "sql", DROP, [("MISSING_KEY", f"{S0}/sql")], id="no sql"),
        pytest.param(S0, "kind", DROP, [("MISSING_KEY", f"{S0}/kind")], id="no kind"),
        pytest.param(S0, "kind", "query", [("BAD_VALUE", f"{S0}/kind")], id="v2 kind"),
        pytest.param(
            "/widgets/0/visualization", "type", "gauge", [("BAD_VALUE", "/widgets/0/visualization/type")], id="viz type"
        ),
        pytest.param("/layout", "columns", "12", [("BAD_VALUE", "/layout/columns")], id="columns as text"),
        pytest.param("/layout", "columns", True, [("BAD_VALUE", "/layout/columns")], id="columns as true"),
        pytest.param("/layout", "gap", "1.5", [("BAD_VALUE", "/layout/gap")], id="gap without unit"),
        pytest.param("/layout", "rowHeight", "calc(1px)", [("BAD_VALUE", "/layout/rowHeight")], id="not a length"),
        pytest.param("", "id", "Month Summary", [("BAD_VALUE", "/id")], id="id with spaces"),
        pytest.param(S0, "id", "-main", [("BAD_VALUE", f"{S0}/id")], id="step id starting with -"),
        pytest.param("/params/0", "type", "text", [("BAD_VALUE", "/params/0/type")], id="param type"),
        pytest.param("/params/0", "default", [2026], [("BAD_VALUE", "/params/0/default")], id="default a list"),
        pytest.param(
            "/params/1",
            "options",
            [{"value": 1, "lable": "x"}],
            [("MISSING_KEY", "/params/1/options/0/label"), ("UNKNOWN_KEY", "/params/1/options/0/lable")],
            id="option keys",
        ),
        pytest.param("", "widgets", [], [("BAD_VALUE", "/widgets")], id="no widgets"),
        pytest.param("", "period", {"year": "year", "from": "year"}, [("BAD_VALUE", "/period")], id="mixed period"),
        pytest.param("", "actions", ["refresh"], [("BAD_VALUE", "/actions/0")], id="unknown action"),
        pytest.param(
            "", "metadataHint", {"scope": "account"}, [("MISSING_KEY", "/metadataHint/text")], id="hint without text"
        ),
    ],
)
def test_a_wrong_key_or_value_is_an_error_at_its_place(
    at: str, key: str, value: object, expected: list[tuple[str, str]]
) -> None:
    doc = changed(at, key, value)
    assert sorted(errors(doc)) == sorted(expected)


def test_a_boolean_is_not_a_number_and_a_number_is_not_text() -> None:
    doc = month()
    doc["params"][0]["hidden"] = 1
    doc["params"][0]["label"] = 2026
    assert sorted(errors(doc)) == [("BAD_VALUE", "/params/0/hidden"), ("BAD_VALUE", "/params/0/label")]


def test_one_wrong_value_gets_one_issue_not_one_per_branch_of_its_union() -> None:
    doc = month()
    doc["params"][0]["default"] = {"year": 2026}  # an object without "$gen": neither a generator nor a value
    doc["widgets"][0]["steps"][0]["kind"] = "sqll"
    assert sorted(errors(doc)) == [("BAD_VALUE", "/params/0/default"), ("BAD_VALUE", "/widgets/0/steps/0/kind")]


def test_an_unknown_key_issue_points_at_the_key_in_the_text() -> None:
    doc = month()
    doc["layout"]["gapp"] = "1rem"
    text = text_of(doc)
    (one,) = check_text(text).issues
    line = text.splitlines()[one.line - 1] if one.line else ""
    assert line[one.column - 1 :].startswith('"gapp"') if one.column else False


# -- the near-miss rule (M15, F18) -------------------------------------------------------------------------------------


def test_F18_a_near_miss_in_a_version_3_document_is_an_error_with_its_suggestion() -> None:
    doc = month()
    doc["widgets"][0]["titel"] = "x"
    doc["layout"]["rowHeigth"] = "1px"
    issues = {one.path: one for one in check_text(text_of(doc)).issues}
    assert issues["/widgets/0/titel"].severity == "error"
    assert issues["/widgets/0/titel"].suggestion == "title"
    assert issues["/layout/rowHeigth"].severity == "error"
    assert issues["/layout/rowHeigth"].suggestion == "rowHeight"


def test_F18_typ_is_suggested_as_type_on_a_parameter() -> None:
    doc = month()
    doc["params"][0]["typ"] = "select"
    (one,) = [i for i in check_text(text_of(doc)).issues if i.path == "/params/0/typ"]
    assert (one.code.value, one.severity, one.suggestion) == ("UNKNOWN_KEY", "error", "type")


@pytest.mark.parametrize(
    ("key", "allowed", "expected"),
    [
        ("typ", ["type", "id"], "type"),  # 3 letters, distance 1
        ("tpe", ["type"], "type"),
        ("xyz", ["xy"], "xy"),
        ("ab", ["abcd"], None),  # 2 letters at distance 2: too far for a key of four letters or fewer
        ("abc", ["axyc"], None),  # 3 letters, distance 2
        ("emptyTxt", ["emptyText"], "emptyText"),  # longer: distance 1
        ("emptTxt", ["emptyText"], "emptyText"),  # longer: distance 2
        ("emTxt", ["emptyText"], None),  # longer: distance 4
        ("colr", ["color", "colx"], None),  # a tie at the closest distance: no guess
        ("cols", ["color", "col"], "col"),  # the single closest wins
    ],
)
def test_F18_the_near_miss_distances(key: str, allowed: list[str], expected: str | None) -> None:
    assert near_miss(key, allowed) == expected


def test_the_distance_is_levenshteins() -> None:
    assert [distance("kitten", "sitting"), distance("", "abc"), distance("abc", "abc"), distance("ab", "ba")] == [
        3,
        3,
        0,
        2,
    ]


def test_a_visualizations_own_keys_are_left_to_the_catalog_stage() -> None:
    doc = month()
    doc["widgets"][0]["visualization"]["anyKey"] = {"x": 1}  # BC2's option schemas judge these
    assert found(doc) == []
