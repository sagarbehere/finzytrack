"""A link to another dashboard (B-boards B.8 item 18 (c), joint read L7; B-core B.3's codes; BL-2500's carried item;
S2505).

Spec: "the checker confirms that `tab` names a dashboard in the workspace and that each other query key is a parameter
of that dashboard with a value its list can hold: `DASHBOARD_LINK_TARGET` and `DASHBOARD_LINK_PARAM`, warnings (a user
may delete the target later; a run never fails on it), computed in `validate` and `run`, never kept in list/get's
cache". BL-2500's must-not-pass: "a `dashboard` link whose `tab` names no dashboard of the workspace warns; one naming a
dashboard and its parameter does not".
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.recipes.core.dashboard_links import NO_PARAM, NO_VALUE, Target, target_of
from app.recipes.usecases.check import check_value
from tests.api.support import body
from tests.recipes.store_operations_support import Rig
from tests.recipes.store_support import dash

pytestmark = [pytest.mark.cap("CAP-DASH-VALIDATION")]

YEARS = {
    "name": "year",
    "type": "select",
    "options": [{"value": "2025", "label": "2025"}, {"value": 2026, "label": "x"}],
}


def linking(query: dict[str, Any]) -> dict[str, Any]:
    doc = dash("travel", "Travel")
    doc["widgets"][0]["visualization"]["clickLink"] = {"page": "dashboard", "query": query}
    return doc


def warned(doc: dict[str, Any], targets: dict[str, Target]) -> list[tuple[str, str, dict[str, Any]]]:
    return [
        (i.code.value, i.path, dict(i.args))
        for i in check_value(doc, None, targets).issues
        if i.code.value.startswith("DASHBOARD_LINK")
    ]


AT = "/widgets/0/visualization/clickLink/query"
TARGETS = {
    "year-summary": target_of({"schemaVersion": 3, "params": [YEARS, {"name": "currency", "type": "select"}]}),
    "old": Target(None),
}


def test_a_link_to_no_dashboard_of_the_workspace_warns() -> None:
    assert warned(linking({"tab": "gone"}), TARGETS) == [("DASHBOARD_LINK_TARGET", f"{AT}/tab", {"tab": "gone"})]
    (one,) = [i for i in check_value(linking({"tab": "gone"}), None, TARGETS).issues if i.code.value.endswith("TARGET")]
    assert one.severity == "warning"


def test_a_link_to_a_dashboard_and_its_parameter_does_not_warn() -> None:
    assert warned(linking({"tab": "year-summary", "year": "2025", "currency": "EUR"}), TARGETS) == []
    assert warned(linking({"tab": "year-summary", "year": 2026}), TARGETS) == []  # a number as its URL text


def test_a_key_that_is_no_parameter_or_a_value_its_list_cannot_hold_warns() -> None:
    assert warned(linking({"tab": "year-summary", "yaer": "2025", "year": "2027"}), TARGETS) == [
        ("DASHBOARD_LINK_PARAM", f"{AT}/yaer", {"key": "yaer", "tab": "year-summary", "why": NO_PARAM}),
        ("DASHBOARD_LINK_PARAM", f"{AT}/year", {"key": "year", "tab": "year-summary", "why": NO_VALUE}),
    ]


@pytest.mark.parametrize(
    "query",
    [
        {"tab": "{{params.target}}"},  # known only when it runs
        {"tab": "year-summary", "year": "{{row.period_year}}"},
        {"tab": "old", "anything": "x"},  # a target whose parameters cannot be read takes any key
    ],
)
def test_only_what_is_stated_is_judged(query: dict[str, Any]) -> None:
    assert warned(linking(query), TARGETS) == []


@pytest.mark.parametrize(
    "param",
    [
        {"name": "year", "type": "select", "optionsFrom": "years", "options": [{"value": "1", "label": "1"}]},
        {"name": "year", "type": "select", "allowAll": True, "options": [{"value": "1", "label": "1"}]},
        {"name": "year", "type": "select", "options": {"$gen": "monthOptions"}},
        {"name": "year", "type": "number", "min": 1, "max": 2},
    ],
)
def test_a_parameter_whose_list_is_the_runs_takes_any_value(param: dict[str, Any]) -> None:
    targets = {"t": target_of({"schemaVersion": 3, "params": [param]})}
    assert warned(linking({"tab": "t", "year": "1999"}), targets) == []


def test_without_the_workspaces_dashboards_no_link_is_judged() -> None:
    assert [i for i in check_value(linking({"tab": "gone"})).issues if "LINK" in i.code.value] == []


# -- in the operations: computed in validate, never in list/get's cache ------------------------------------------------


@pytest.fixture
def rig(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Rig:
    return Rig(tmp_path, monkeypatch)


def codes(answer: Any) -> list[str]:
    return [i["code"] for i in body(answer)["data"]["issues"]]


def test_validate_judges_links_against_the_workspaces_dashboards(rig: Rig) -> None:
    doc = linking({"tab": "trips", "year": "2026"})
    assert codes(rig.call("dashboards.validate", {"document": doc})) == ["DASHBOARD_LINK_TARGET"]
    trips = dash("trips", "Trips")
    trips["params"] = [YEARS]
    rig.write("trips.json", trips)
    assert codes(rig.call("dashboards.validate", {"document": doc})) == []
    assert codes(rig.call("dashboards.validate", {"text": json.dumps(doc)})) == []
    rig.write("travel.json", doc)
    assert codes(rig.call("dashboards.validate", {"id": "travel"})) == []
    (rig.folder / "trips.json").unlink()  # the target deleted: the warning comes back at once
    assert codes(rig.call("dashboards.validate", {"id": "travel"})) == ["DASHBOARD_LINK_TARGET"]


def test_a_shipped_dashboard_is_a_target(rig: Rig) -> None:
    doc = linking({"tab": "month-summary", "month": "3"})
    assert codes(rig.call("dashboards.validate", {"document": doc})) == []


def test_the_recipe_checked_is_a_target_under_its_own_id(rig: Rig) -> None:
    assert codes(rig.call("dashboards.validate", {"document": linking({"tab": "travel", "month": "3"})})) == []
    as_text = json.dumps(linking({"tab": "travel", "month": "3"}))
    assert codes(rig.call("dashboards.validate", {"text": as_text})) == []  # the text form too (verifier M9)
    assert codes(rig.call("dashboards.validate", {"document": linking({"tab": "travel", "nope": "3"})})) == [
        "DASHBOARD_LINK_PARAM"
    ]


def test_list_and_get_carry_no_link_warning(rig: Rig) -> None:
    rig.write("travel.json", linking({"tab": "gone"}))
    (item,) = [i for i in body(rig.call("dashboards.list"))["data"]["dashboards"] if i["id"] == "travel"]
    assert (item["status"], item["issue_counts"]["warnings"]) == ("ok", 0)
    assert codes(rig.call("dashboards.get", {"id": "travel"})) == []


def test_a_fraction_in_a_files_options_matches_the_same_fraction_in_a_link(rig: Rig) -> None:
    # the store reads a file's fractions as Decimals (INV-06's rule for every JSON read); a URL value is text
    target = dash("rates", "Rates")
    target["params"] = [
        {"name": "rate", "type": "select", "options": [{"value": 2.5, "label": "2.5"}, {"value": 1e2, "label": "x"}]}
    ]
    rig.write("rates.json", target)
    for value, warns in (("2.5", []), ("100.0", []), ("2.25", ["DASHBOARD_LINK_PARAM"])):
        doc = linking({"tab": "rates", "rate": value})
        assert codes(rig.call("dashboards.validate", {"document": doc})) == warns, value
