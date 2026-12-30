"""`dashboards.catalog` over HTTP and MCP (B-core B.11's row, B.8, B.3 "Which stages run where"; F19; S2502, BC2).

Spec: B.11 (`dashboards.catalog`: query / **app**; input `{section?, name?}`; output "index, or one entry"; errors
`CATALOG_SECTION_UNKNOWN`, `CATALOG_ENTRY_UNKNOWN`), B.8 ("the AI's view through `dashboards.catalog` (an index of names
and one-liners without a name; one entry with schema and example with a name), so a model fetches only what it
needs"), B.3 ("`dashboards.catalog` has scope `app`: it reads nothing of a workspace") and F19's must-not-pass
(B.15a: "`dashboards.catalog` answers with no workspace open (BC2)"). The tool guidance is B.11's table.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.main import REGISTRY
from app.recipes.catalog.registry import SECTIONS, catalog
from app.workspaces.access import Unknown
from tests.api.support import FakeContainer, FixedAccess, body, client, create_app
from tests.mcp.support import Agent, data_of, error_of

pytestmark = [pytest.mark.op("dashboards.catalog"), pytest.mark.cap("CAP-DASH-SCHEMA")]

URL = "/api/ops/dashboards.catalog"


def nothing_open() -> FakeContainer:
    container = FakeContainer(FixedAccess(Unknown()))
    container.agents = True
    return container


def get(params: dict[str, str] | None = None) -> Any:
    return client(create_app(nothing_open), raise_app_exceptions=False).get(URL, params=params or {})


def test_F19_the_catalog_answers_with_no_workspace_open() -> None:
    r = get()
    assert r.status_code == 200, r.text
    answer = body(r)
    assert answer["meta"]["ledger_version"] is None
    assert answer["data"]["version"] == catalog().version
    assert REGISTRY.get("dashboards.catalog").scope == "app"


def test_the_index_lists_every_section_with_names_and_one_liners_only() -> None:
    data = body(get())["data"]
    assert data["entry"] is None
    assert [s["name"] for s in data["sections"]] == list(SECTIONS)
    functions = next(s for s in data["sections"] if s["name"] == "functions")
    group = next(e for e in functions["entries"] if e["name"] == "groupBy")
    assert set(group) == {"name", "summary", "status"}
    assert group["status"] == "current"


def test_one_section_lists_only_its_entries() -> None:
    data = body(get({"section": "formats"}))["data"]
    assert [s["name"] for s in data["sections"]] == ["formats"]
    assert {e["name"] for e in data["sections"][0]["entries"]} >= {"currency", "monthShort"}


def test_one_entry_comes_whole_with_its_schema_and_example() -> None:
    data = body(get({"section": "functions", "name": "sortBy"}))["data"]
    assert data["sections"] is None
    entry = data["entry"]
    assert entry["name"] == "sortBy"
    assert entry["args"]["additionalProperties"] is False
    assert set(entry["args"]["properties"]) == {"field", "order"}
    assert entry["example"] is not None
    assert entry["docs"].startswith("/reference/dashboard-catalog/#")


def refused(params: dict[str, str]) -> str:
    r = get(params)
    assert r.status_code >= 400
    return str(body(r)["error"]["code"])


@pytest.mark.error_code("CATALOG_SECTION_UNKNOWN")
def test_an_unknown_section_is_refused() -> None:
    assert refused({"section": "measures"}) == "CATALOG_SECTION_UNKNOWN"  # the ledger step's own (BC12a)


@pytest.mark.error_code("CATALOG_ENTRY_UNKNOWN")
def test_an_unknown_entry_is_refused() -> None:
    assert refused({"section": "functions", "name": "sumBy"}) == "CATALOG_ENTRY_UNKNOWN"
    assert body(get({"section": "functions", "name": "pivot"}))["data"]["entry"]["name"] == "pivot"  # one that is


@pytest.mark.parametrize(
    "params",
    [{"name": "sortBy"}, {"section": "x" * 65}, {"section": "formats", "name": "y" * 65}],
    ids=["a name needs its section", "a section name is short", "an entry name is short"],
)
def test_a_name_without_its_section_or_over_64_characters_is_refused_before_any_lookup(params: dict[str, str]) -> None:
    assert refused(params) == "VALIDATION_FAILED"


def test_an_ai_app_reads_the_catalog_with_no_workspace() -> None:
    agent = Agent(create_app(nothing_open, routers=()))
    index = data_of(agent.call("dashboards_catalog", {}))
    assert [s["name"] for s in index["sections"]] == list(SECTIONS)
    one = data_of(agent.call("dashboards_catalog", {"section": "visualizations", "name": "kpi"}))
    assert one["entry"]["name"] == "kpi"
    refused = error_of(agent.call("dashboards_catalog", {"section": "visualizations", "name": "gauge"}))
    assert refused["code"] == "CATALOG_ENTRY_UNKNOWN"


def test_its_tool_says_what_it_is_for_and_what_not() -> None:
    op = REGISTRY.get("dashboards.catalog")
    assert op.use_for == ("dashboards.learn",)
    assert set(op.not_for) == {"query.views", "guide.recipes"}
