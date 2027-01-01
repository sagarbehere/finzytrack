"""The checker's stage 3: references, the step graph, tokens and the grid (B-core B.1, B.3 stage 3; S2500).

Spec: B.3 stage 3 ("unique ids; `inputs`, `output`, `params`, `minParam`/`maxParam`/`showWhen`, `period` … name what
exists; no cycle; tokens allowed where they stand; `area` inside `layout.columns`; overlapping areas (warning); widget
without `area` (note)"), B.1 (step ids unique across the widget's steps and the shared steps; a widget without `steps`
names a shared step in `output`; `inherits`; the templates' table; SQL and BQL never hold `{{…}}`; M12), and v0.3's
schema ("array order is for readability only; execution order is the topological sort"). Each refusal sits beside what
must pass (EP-29).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

import pytest

from app.recipes.core import references as refs
from app.recipes.core.references import AUTO, GRAMMAR, Area, parse_area
from app.recipes.usecases.check import check_text
from tests.recipes.support import LEDGER_STEP, errors, found, month, text_of

pytestmark = pytest.mark.cap("CAP-DASH-VALIDATION")


def step(sid: str, *inputs: str) -> dict[str, Any]:
    """A step reading `inputs` (an `sql` step reads any number; a function reads as many as the catalog says)."""
    return {"id": sid, "kind": "sql", "sql": "SELECT 1", "inputs": list(inputs)}


def widget(wid: str, area: str | None = "2 / 1 / 3 / 5", **extra: Any) -> dict[str, Any]:
    w: dict[str, Any] = {
        "id": wid,
        "title": wid.title(),
        "visualization": {"type": "table", "columns": []},
        "steps": [{"id": "main", "kind": "sql", "sql": "SELECT 1"}],
        **extra,
    }
    if area is not None:
        w["area"] = area
    return w


# -- ids ---------------------------------------------------------------------------------------------------------------


def test_two_widgets_with_one_id_are_an_error_and_two_widgets_may_each_have_a_step_main() -> None:
    doc = month()
    doc["widgets"].append(widget("monthly-income", "3 / 1 / 4 / 5"))
    assert errors(doc) == [("DUPLICATE_ID", "/widgets/1/id")]
    doc["widgets"][1]["id"] = "other"
    assert found(doc) == []  # both widgets have a step "main": ids are per widget


def test_a_widget_step_with_a_shared_steps_id_wins_in_its_widget_with_a_warning() -> None:
    doc = month()
    doc["steps"] = [dict(LEDGER_STEP)]
    assert errors(doc) == []
    assert ("OWN_STEP_WINS", "/steps/0/id") in found(doc)


def test_two_steps_and_two_params_with_one_name_are_errors() -> None:
    doc = month()
    doc["widgets"][0]["steps"].append({"id": "main", "kind": "sql", "sql": "SELECT 2"})
    doc["params"].append({"name": "year", "type": "number"})
    assert sorted(errors(doc)) == [("DUPLICATE_ID", "/params/2/name"), ("DUPLICATE_ID", "/widgets/0/steps/1/id")]


# -- references --------------------------------------------------------------------------------------------------------


def test_inputs_and_output_name_steps_in_scope() -> None:
    doc = month()
    doc["steps"] = [step("shared")]
    doc["widgets"][0]["steps"] += [step("total", "main", "shared"), step("lost", "nowhere")]
    doc["widgets"][0]["output"] = "total"
    assert errors(doc) == [("UNKNOWN_REF", "/widgets/0/steps/2/inputs/0")]
    doc["widgets"][0]["output"] = "gone"
    assert ("UNKNOWN_REF", "/widgets/0/output") in errors(doc)


def test_a_shared_step_cannot_read_a_widgets_step() -> None:
    doc = month()
    doc["steps"] = [step("shared", "main")]
    assert errors(doc) == [("UNKNOWN_REF", "/steps/0/inputs/0")]


def test_a_widget_with_no_steps_must_name_a_shared_step() -> None:
    doc = month()
    del doc["widgets"][0]["steps"]
    assert errors(doc) == [("MISSING_KEY", "/widgets/0/output")]
    doc["steps"] = [LEDGER_STEP]
    doc["widgets"][0]["output"] = "main"
    assert errors(doc) == []


def test_step_order_is_free_and_a_cycle_is_an_error_once() -> None:
    doc = month()
    doc["widgets"][0]["steps"] += [step("b", "a"), step("a", "main")]  # b reads a, written after it: fine
    assert found(doc) == []
    doc["widgets"][0]["steps"] += [step("x", "y"), step("y", "x")]
    assert errors(doc) == [("CYCLE", "/widgets/0/steps/3/inputs")]


def test_V1_F3_one_cycle_per_scope_named_once_and_bounded() -> None:
    doc = month()
    ring = [step(f"s{i}", f"s{(i + 1) % 180}") for i in range(180)]  # shared steps: at most 200 (B.1)
    doc["steps"] = [*ring, step("x", "y"), step("y", "x")]
    (one,) = check_text(text_of(doc)).issues
    assert one.code.value == "CYCLE"
    assert dict(one.args)["steps"] == " → ".join(f"s{i}" for i in range(10)) + " → … (180 steps)"


def test_a_step_reading_itself_is_a_cycle() -> None:
    doc = month()
    doc["widgets"][0]["steps"].append(step("self", "self"))
    (one,) = check_text(text_of(doc)).issues
    assert (one.code.value, one.path, dict(one.args)) == (
        "CYCLE",
        "/widgets/0/steps/1/inputs",
        {"steps": "self → self"},
    )


def test_params_named_by_other_params_and_periods_must_exist() -> None:
    doc = month()
    doc["params"][0].update(minParam="start", maxParam="month", showWhen={"param": "mode", "equals": True})
    doc["period"] = {"from": "start", "to": "end"}
    doc["widgets"][0]["period"] = {"year": "year"}
    assert sorted(errors(doc)) == [
        ("UNKNOWN_REF", "/params/0/minParam"),
        ("UNKNOWN_REF", "/params/0/showWhen/param"),
        ("UNKNOWN_REF", "/period/from"),
        ("UNKNOWN_REF", "/period/to"),
    ]


def test_a_widget_param_sees_the_dashboards_and_inherits_needs_a_dashboard_param_of_its_name() -> None:
    doc = month()
    doc["widgets"][0]["params"] = [
        {"name": "currency", "type": "select", "inherits": True, "minParam": "year"},
        {"name": "year", "type": "number", "inherits": True},
    ]
    assert errors(doc) == [("UNKNOWN_REF", "/widgets/0/params/0/inherits")]


def test_inherits_is_a_widget_params_key_only() -> None:
    doc = month()
    doc["params"][0]["inherits"] = True
    assert errors(doc) == [("UNKNOWN_KEY", "/params/0/inherits")]


# -- tokens ------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("where", "text", "expected"),
    [
        ("title", "Income in {{params.month}}", []),
        ("title", "Income in {{params.month:monthName}}", []),
        ("title", "From {{period.from}} to {{period.to}}", []),
        ("title", "In {{params.nope}}", [("UNKNOWN_REF", "/widgets/0/title")]),
        ("title", "{{row.amount}}", [("BAD_VALUE", "/widgets/0/title")]),
        ("title", "{{theme.brand}}", [("BAD_VALUE", "/widgets/0/title")]),
        ("title", "{{lines.negated}}", [("BAD_VALUE", "/widgets/0/title")]),
        ("title", "{{whatever}}", [("BAD_VALUE", "/widgets/0/title")]),
        ("helpText", "Shown for {{params.year}}: {{lines.negated}}", []),
    ],
)
def test_a_widget_text_holds_only_the_tokens_allowed_there(
    where: str, text: str, expected: list[tuple[str, str]]
) -> None:
    doc = month()
    doc["widgets"][0][where] = text
    assert errors(doc) == [(code, path.replace("title", where)) for code, path in expected]


def test_a_period_token_needs_a_period() -> None:
    doc = month()
    del doc["period"]
    doc["widgets"][0]["title"] = "Since {{period.from}}"
    link = "/widgets/0/visualization/clickLink/query"  # a link's values too (S2502: stage 3 reads a visualization)
    assert errors(doc) == [
        ("BAD_VALUE", "/widgets/0/title"),
        ("BAD_VALUE", f"{link}/dateFrom"),
        ("BAD_VALUE", f"{link}/dateTo"),
    ]
    doc["widgets"][0]["period"] = {"year": "year"}
    assert errors(doc) == []


def test_args_and_a_ledger_spec_take_params_and_period_tokens_never_a_steps_token() -> None:
    doc = month()
    doc["widgets"][0]["steps"] = [
        dict(LEDGER_STEP),
        {"id": "f", "kind": "fn", "fn": "x", "args": {"year": "{{params.year}}", "deep": [{"x": "{{steps.main}}"}]}},
        {"id": "g", "kind": "fn", "fn": "x", "args": {"y": "{{params.gone}}"}},
    ]
    assert errors(doc) == [  # "x" is no function (stage 4, S2502); its args' tokens are still stage 3's
        ("UNKNOWN_NAME", "/widgets/0/steps/1/fn"),
        ("BAD_VALUE", "/widgets/0/steps/1/args/deep/0/x"),
        ("UNKNOWN_NAME", "/widgets/0/steps/2/fn"),
        ("UNKNOWN_REF", "/widgets/0/steps/2/args/y"),
    ]


@pytest.mark.parametrize("kind", ["sql", "bql"])
def test_sql_and_bql_hold_no_token(kind: str) -> None:
    doc = month()
    doc["widgets"][0]["steps"] = [{"id": "main", "kind": kind, kind: "SELECT 1 WHERE year = {{params.year}}"}]
    assert errors(doc) == [("BAD_VALUE", f"/widgets/0/steps/0/{kind}")]


def test_shown_texts_outside_a_widget_hold_no_token() -> None:
    doc = month()
    doc["title"] = "Month {{params.month}}"
    doc["params"][0]["label"] = "{{params.year}}"
    doc["params"].append({"name": "c", "type": "select", "options": [{"value": "x", "label": "{{value}}"}]})
    doc["metadataHint"] = {"scope": "account", "text": "Tag {{row.x}}"}
    assert sorted(errors(doc)) == [
        ("BAD_VALUE", "/metadataHint/text"),
        ("BAD_VALUE", "/params/0/label"),
        ("BAD_VALUE", "/params/2/options/0/label"),
        ("BAD_VALUE", "/title"),
    ]


def test_a_description_is_an_authors_note_and_is_not_read_for_tokens() -> None:
    doc = month()
    doc["description"] = "uses {{row.x}} in links"
    doc["widgets"][0]["description"] = "{{anything}}"
    assert found(doc) == []


# -- the grid ----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1 / 1 / 2 / 5", Area((1, 2), (1, 5))),
        ("1/1/2/5", Area((1, 2), (1, 5))),
        ("1 / 3 / span 2 / span 4", Area((1, 3), (3, 7))),
        ("span 2 / span 3 / 4 / 7", Area((2, 4), (4, 7))),
        ("span 2 / 1 / span 1 / 5", Area(AUTO, (1, 5))),
        ("1 / 1 / 2", GRAMMAR),
        ("1 / 1 / 2 / auto", GRAMMAR),
        ("-1 / 1 / 2 / 3", GRAMMAR),
        ("1 / 1 / 2 / \uff15", GRAMMAR),  # a full-width digit is not a grid line
        ("0 / 1 / 2 / 3", "grid lines and spans start at 1"),
        ("1 / 1 / 2 / span 0", "grid lines and spans start at 1"),
        ("2 / 1 / 1 / 3", "an end line must come after its start line"),
        ("1 / span 3 / 2 / 2", "a span before an end line cannot reach back past line 1"),
        pytest.param(  # V1-F5: never int() on it
            "1 / 1 / 2 / 1" + "0" * 5000, "a grid line or a span has at most 9 digits", id="a-line-of-5001-digits"
        ),
        ("1 / 1 / 2 / span 1234567890", "a grid line or a span has at most 9 digits"),
        ("1 / 1 / 2 / 999999999", Area((1, 2), (1, 999999999))),
    ],
)
def test_areas_grammar_and_its_reasons(text: str, expected: Area | str) -> None:
    assert parse_area(text) == expected


def test_an_area_must_lie_inside_the_columns() -> None:
    doc = month()
    doc["widgets"][0]["area"] = "1 / 9 / 2 / 14"
    assert errors(doc) == [("BAD_VALUE", "/widgets/0/area")]
    doc["widgets"][0]["area"] = "1 / 9 / 2 / 13"  # line 13 ends column 12
    assert found(doc) == []
    doc["widgets"][0]["area"] = "1 / 1 / two / 5"
    assert errors(doc) == [("BAD_VALUE", "/widgets/0/area")]


def test_overlapping_areas_warn_on_both_widgets_and_touching_ones_do_not() -> None:
    doc = month()
    doc["widgets"].append(widget("next", "1 / 5 / 2 / 9"))  # touches at line 5
    assert found(doc) == []
    doc["widgets"].append(widget("over", "1 / 4 / 3 / 6"))
    issues = check_text(text_of(doc)).issues
    assert [(i.severity, i.code.value, i.path, dict(i.args)) for i in issues] == [
        ("warning", "AREA_OVERLAP", "/widgets/0/area", {"other": "Over"}),
        ("warning", "AREA_OVERLAP", "/widgets/1/area", {"other": "Over"}),
        ("warning", "AREA_OVERLAP", "/widgets/2/area", {"other": "Total Income"}),  # one per widget, never per pair
    ]


def test_V1_F2_overlaps_give_one_issue_per_widget_not_per_pair() -> None:
    doc = month()
    doc["widgets"] = [widget(f"w{i}", "1 / 1 / 2 / 2") for i in range(200)]  # 200 on one place: 19,900 pairs
    issues = check_text(text_of(doc)).issues
    assert [i.code.value for i in issues] == ["AREA_OVERLAP"] * 200
    assert {dict(i.args)["other"] for i in issues[1:]} == {"W0"}


def test_a_widget_without_an_area_is_a_note_and_still_checked() -> None:
    doc = month()
    doc["widgets"].append(widget("hidden", None))
    (one,) = check_text(text_of(doc)).issues
    assert (one.severity, one.code.value, one.path, one.widget) == ("note", "NOT_SHOWN", "/widgets/1", "Hidden")


def test_V3_F1_a_texts_place_is_built_once_whatever_its_issues(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stage 3 builds a text's place once, at its first issue, never once per token or per issue (V3-F1)."""
    built: list[tuple[str | int, ...]] = []
    real = refs._place  # pyright: ignore[reportPrivateUsage] - the builder under test

    def counting(start: tuple[str | int, ...], inner: Sequence[str | int]) -> Callable[[], tuple[str | int, ...]]:
        make = real(start, inner)

        def where() -> tuple[str | int, ...]:
            built.append(make())
            return built[-1]

        return where

    monkeypatch.setattr(refs, "_place", counting)
    doc = month()
    doc["widgets"][0]["title"] = "".join(f"{{{{params.p{i}}}}}" for i in range(50))
    checked = check_text(text_of(doc))
    assert checked.total == 50
    assert built == [("widgets", 0, "title")]
