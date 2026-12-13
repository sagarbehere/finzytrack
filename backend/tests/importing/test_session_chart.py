"""Import's statechart (`app.importing.core.session`; A-import B.2 "The session", "Import's statechart", JB-20; S0307).

Spec: one table, a test per row. Stored states only (reading and revalidating are phases inside one call); the ends
remove the session; `held` refuses a discard; JB-20: a proposed session whose plan is gone returns to reviewing.
"""

from __future__ import annotations

import pytest

from app.importing.core.session import CHART, fold_draft, set_fields
from app.platform.staged import Row

EXPECTED = (
    ("created", "source_added", "reviewing"),
    ("created", "edited", "reviewing"),
    ("created", "discarded", "discarded"),
    ("reviewing", "source_added", "reviewing"),
    ("reviewing", "edited", "reviewing"),
    ("reviewing", "proposed", "proposed"),
    ("reviewing", "discarded", "discarded"),
    ("proposed", "source_added", "reviewing"),
    ("proposed", "edited", "reviewing"),
    ("proposed", "proposed", "proposed"),
    ("proposed", "plan_gone", "reviewing"),
    ("proposed", "applied", "committed"),
    ("proposed", "not_applied", "reviewing"),
    ("proposed", "outcome_unknown", "held"),
    ("proposed", "discarded", "discarded"),
    ("held", "applied", "committed"),
    ("held", "not_applied", "reviewing"),
    ("held", "outcome_unknown", "held"),
)
EVENTS = sorted({e for _, e, _ in EXPECTED})


@pytest.mark.parametrize(("state", "event", "to"), EXPECTED)
def test_each_row_leads_where_the_design_says(state: str, event: str, to: str) -> None:
    assert CHART.to(state, event) == to


def test_the_table_has_exactly_the_designs_rows() -> None:
    assert {(r.state, r.event, r.to) for r in CHART.rows} == set(EXPECTED)
    assert len(CHART.rows) == len(EXPECTED)


@pytest.mark.parametrize("state", ["created", "reviewing", "proposed", "held"])
def test_every_other_event_is_refused_in_each_state(state: str) -> None:
    allowed = {e for s, e, _ in EXPECTED if s == state}
    for event in EVENTS:
        if event not in allowed:
            assert CHART.to(state, event) is None, (state, event)


def test_the_ends_take_no_event_and_held_is_the_one_held_state() -> None:
    for end in CHART.ends:
        assert all(CHART.to(end, e) is None for e in EVENTS)
    assert CHART.ends == frozenset({"committed", "discarded"})
    assert CHART.held == frozenset({"held"})
    assert CHART.first == "created"
    assert "reading" not in CHART.states()
    assert "revalidating" not in CHART.states()


def test_jb20_a_plan_gone_from_the_store_returns_to_reviewing() -> None:
    assert CHART.to("proposed", "plan_gone") == "reviewing"
    assert CHART.to("held", "plan_gone") is None  # an apply named it: its outcome decides, never the plan store


def test_a_held_session_cannot_be_discarded() -> None:
    assert CHART.to("held", "discarded") is None


def test_a_chart_with_two_rows_for_one_state_and_event_is_refused() -> None:
    from app.platform.staged import Chart

    with pytest.raises(ValueError, match="one row"):
        Chart("a", (Row("a", "e", "b"), Row("a", "e", "c")), frozenset(), frozenset())


def test_set_replaces_the_named_fields_and_never_the_draft_id() -> None:
    draft = {"draft_id": "d1", "payee": "A", "narration": "n"}
    assert fold_draft(draft, set_fields({"payee": "B", "draft_id": "zz"})) == {
        "draft_id": "d1",
        "payee": "B",
        "narration": "n",
    }
    assert fold_draft(draft, {"unknown": 1}) == draft
    assert fold_draft(draft, None) == draft
