"""The Transactions draft family (`app.transactions.drafts`; A-transactions B.2.2 "Staged and kept drafts", TS8;
S1012): its statechart, its line format and the fold of a draft's lines into its steps. Pure.

Spec: a draft is created by its first stage call and stays open until it is discarded (the window's: never by age);
each stage call's line holds the steps it added (with the ids derived from its request id) and the ids it removed; the
fold reads the lines in revision order; a line of a newer format is refused as newer, a line that does not read as
this build writes it as damaged (INV-22, shared-layer §2.8).
"""

from __future__ import annotations

from typing import Any

import pytest

from app.platform.callers import Caller
from app.platform.plans import PlanPolicy
from app.platform.staged import bound_for
from app.transactions.drafts import (
    CHART,
    FAMILY,
    FOLDER,
    FORMAT,
    TARGET,
    DraftDamaged,
    DraftNewer,
    check_line,
    line_ops,
    page_of,
    steps_of,
)
from app.transactions.steps import Step, StepInput, step_id

pytestmark = [pytest.mark.inv("INV-22")]

R1 = "11111111-1111-4111-8111-111111111111"
R2 = "22222222-2222-4222-8222-222222222222"
T = {"id": "t1", "content_hash": "h1", "key_digest": "k1"}


def _input(label: str) -> StepInput:
    return StepInput.model_validate(
        {"label": label, "scope": {"kind": "targets", "targets": [T]}, "action": {"kind": "delete"}}
    )


def test_the_chart_rows() -> None:
    assert CHART.first == "new"
    assert CHART.to("new", "staged") == "open"
    assert CHART.to("open", "staged") == "open"
    assert CHART.to("open", "discarded") == "discarded"
    # S1013 (TS6): the window's propose records its plan; a propose renews it; round 2 (owner's policy A, "a proposed
    # draft is final"): a proposed draft takes no stage
    assert CHART.to("open", "proposed") == "proposed"
    assert CHART.to("proposed", "staged") is None
    assert CHART.to("proposed", "proposed") == "proposed"
    assert CHART.to("proposed", "discarded") == "discarded"
    # S1066 (TS18; owner, 2026-12-30, "Settle from this run's proof (Rec.)"): a settle opens a proposed draft again
    # only on this run's proof its plan never saved ("reopened"); on an open draft it changes nothing ("settled")
    assert CHART.to("proposed", "reopened") == "open"
    assert CHART.to("open", "settled") == "open"
    assert CHART.ends == frozenset({"discarded"})
    assert CHART.held == frozenset()  # held is asked of the plan's save, never a state (`app.transactions.propose`)
    for state in CHART.states():
        for event in ("staged", "discarded", "proposed", "applied", "reopened", "settled"):
            expected = {
                ("new", "staged"),
                ("open", "staged"),
                ("open", "discarded"),
                ("open", "proposed"),
                ("proposed", "proposed"),
                ("proposed", "discarded"),
                ("proposed", "reopened"),
                ("open", "settled"),
            }
            assert (CHART.to(state, event) is not None) == ((state, event) in expected)


def test_the_family_is_declared_once_with_its_bounds_and_folder() -> None:
    assert FOLDER == "transactions-drafts"
    assert bound_for(FAMILY.name, Caller("window")) == 1  # shared-layer §2.8: one kept draft per workspace
    assert bound_for(FAMILY.name, Caller("agent", "A", None, "AbCdEfGh-_1")) == 1  # one staged draft per AI app
    assert FAMILY.idle == PlanPolicy().ttl  # B.2.2 "Release": an AI's draft goes after the plan store's TTL


def test_a_line_holds_the_added_steps_with_their_derived_ids_and_the_removed_ids() -> None:
    ops, added = line_ops(R1, [_input("a"), _input("b")], [])
    assert [s.id for s in added] == [step_id(R1, 0), step_id(R1, 1)]
    assert ops["f"] == FORMAT
    assert [s["id"] for s in ops["add"]] == [step_id(R1, 0), step_id(R1, 1)]
    assert "remove" not in ops
    ops2, added2 = line_ops(R2, [], [step_id(R1, 0)])
    assert (added2, ops2["remove"], "add" in ops2) == ([], [step_id(R1, 0)], False)


def _edits(*lines: tuple[str, list[StepInput], list[str]]) -> list[tuple[int, str, Any]]:
    out: list[tuple[int, str, Any]] = []
    for r, (rid, adds, removes) in enumerate(lines, start=1):
        ops, _ = line_ops(rid, adds, removes)
        out.append((r, TARGET, ops))
    return out


def test_the_fold_reads_the_lines_in_order_and_drops_the_removed_steps() -> None:
    edits = _edits((R1, [_input("a"), _input("b")], []), (R2, [_input("c")], [step_id(R1, 0)]))
    steps = steps_of(edits)
    assert [(s.id, s.label) for s in steps] == [(step_id(R1, 1), "b"), (step_id(R2, 0), "c")]
    assert all(isinstance(s, Step) for s in steps)


def test_a_removed_id_removed_again_changes_nothing() -> None:
    edits = _edits((R1, [_input("a")], []), (R2, [], [step_id(R1, 0)]))
    edits += [(3, TARGET, line_ops("33333333-3333-4333-8333-333333333333", [], [step_id(R1, 0)])[0])]
    assert steps_of(edits) == []


@pytest.mark.parametrize("newer", [FORMAT + 1, FORMAT + 7])
def test_a_line_of_a_newer_format_is_newer_never_damaged(newer: int) -> None:
    edits = _edits((R1, [_input("a")], []))
    edits.append((2, TARGET, {"f": newer, "add": [{"id": step_id(R2, 0), "a kind": "this build does not know"}]}))
    with pytest.raises(DraftNewer):
        steps_of(edits)


@pytest.mark.parametrize(
    "ops",
    [
        {"add": []},  # no format
        {"f": 0, "add": []},
        {"f": "1", "add": []},
        {"f": True, "add": []},
        {"f": FORMAT, "add": [{"id": step_id(R2, 0), "action": {"kind": "delete"}}]},  # no scope: not a step
        {
            "f": FORMAT,
            "add": [{"label": "x", "scope": {"kind": "targets", "targets": [T]}, "action": {"kind": "delete"}}],
        },
        {"f": FORMAT, "add": {}},
        {"f": FORMAT, "remove": ["not an id"]},
        {"f": FORMAT, "remove": "x"},
        {"f": FORMAT, "add": [], "other": 1},
        ["f", FORMAT],
    ],
)
def test_a_line_that_does_not_read_as_written_is_damaged(ops: Any) -> None:
    edits = _edits((R1, [_input("a")], []))
    edits.append((2, TARGET, ops))
    with pytest.raises(DraftDamaged):
        steps_of(edits)


def test_an_edit_of_another_target_is_damaged() -> None:
    ops, _ = line_ops(R1, [_input("a")], [])
    with pytest.raises(DraftDamaged):
        steps_of([(1, "d:x", ops)])


def test_a_step_added_twice_is_damaged() -> None:
    ops, _ = line_ops(R1, [_input("a")], [])
    with pytest.raises(DraftDamaged):
        steps_of([(1, TARGET, ops), (2, TARGET, ops)])


def _log(edits: list[tuple[int, str, Any]]) -> Any:
    return lambda: iter(edits)


@pytest.mark.parametrize(("start", "count"), [(0, 1), (0, 100), (1, 2), (3, 5), (5, 1), (9, 3)])
def test_a_page_is_the_slice_of_the_whole_fold(start: int, count: int) -> None:
    """S1012 RT-3/F2: the two-pass page holds what the whole fold holds at those places, and the same total."""
    r3 = "33333333-3333-4333-8333-333333333333"
    edits = _edits(
        (R1, [_input(f"a{i}") for i in range(4)], []),
        (R2, [_input(f"b{i}") for i in range(4)], [step_id(R1, 1)]),
        (r3, [_input("c")], [step_id(R2, 0), step_id(R1, 3)]),
    )
    whole = steps_of(edits)
    page, total = page_of(_log(edits), start, count)
    assert (page, total) == (whole[start : start + count], len(whole))


@pytest.mark.parametrize("where", [0, 1])
def test_a_page_refuses_the_draft_whole_when_any_line_does_not_read(where: int) -> None:
    """INV-22: a page that does not hold the damaged step still refuses the draft. Must not pass: only the page read."""
    edits = _edits((R1, [_input("a")], []), (R2, [_input("b")], []))
    bad = dict(edits[where][2])
    bad["add"] = [{**bad["add"][0], "scope": "not a scope"}]
    edits[where] = (edits[where][0], TARGET, bad)
    with pytest.raises(DraftDamaged):
        page_of(_log(edits), 1 - where, 1)


def test_a_page_of_a_draft_with_a_newer_line_is_newer() -> None:
    edits = _edits((R1, [_input("a")], []))
    edits.append((2, TARGET, {"f": FORMAT + 1, "add": []}))
    with pytest.raises(DraftNewer):
        page_of(_log(edits), 0, 1)


def test_a_page_refuses_a_step_added_twice() -> None:
    ops, _ = line_ops(R1, [_input("a")], [])
    with pytest.raises(DraftDamaged):
        page_of(_log([(1, TARGET, ops), (2, TARGET, ops)]), 0, 1)


def test_check_line_reads_one_line_whole() -> None:
    ops, _ = line_ops(R1, [_input("a")], [])
    check_line([(TARGET, ops)])
    with pytest.raises(DraftNewer):
        check_line([(TARGET, {**ops, "f": FORMAT + 1})])
    with pytest.raises(DraftDamaged):
        check_line([(TARGET, {**ops, "add": [{"id": step_id(R1, 0), "label": "\ud800", "action": {"kind": "keep"}}]})])


def test_i1_the_whole_fold_and_a_page_agree_a_newer_line_is_told_before_damage() -> None:
    """Verifier r2 I-1: a damaged step before a newer line; both say newer (never offered for removal as damaged)."""
    edits = _edits((R1, [_input("a")], []))
    bad = dict(edits[0][2])
    bad["add"] = [{**bad["add"][0], "scope": "not a scope"}]
    edits: list[tuple[int, str, Any]] = [(1, TARGET, bad), (2, TARGET, {"f": FORMAT + 1, "add": []})]
    with pytest.raises(DraftNewer):
        page_of(_log(edits), 0, 1)
    with pytest.raises(DraftNewer):
        steps_of(edits)
