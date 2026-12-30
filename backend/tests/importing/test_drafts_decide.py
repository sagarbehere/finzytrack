"""`import.drafts.update {decide}`: one flagged line kept, left out or put back to undecided (
`app.importing.operations`, `app.importing.edits`, `app.importing.core.session`; A-import B.2; S1517, I6 part P3;
BL-1542), over the HTTP edge and through MCP, with a real session store and a synthetic mirror (INV-23).

Spec (S1515's brief, P3, E9 and E14; S1517's): a call decides one line, named by its id; there is no form for two. A
decision is kept with the candidates the line listed then and with who made it. It holds while the line lists those
candidates; when they are others, the line needs review again and says what was decided before. `undecided` takes the
decision away. A line left out needs nothing.

Must not pass: two decisions in one call, in any shape; a decision in `edits` or `scope`; a decision that survives
another candidate; one lost to a file that brings none; an undone Keep that reads "left out"; an evidence label
deciding a line; another caller's import; a decision lost to a fold or read past by an older build.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.domain.match import ID_SCAN, Item, find
from app.domain.text import UntrustedText
from app.importing.core.session import fold_draft, shown_status
from app.importing.matching import candidates
from app.importing.operations import UPDATE as OP
from app.mirror.listing import MatchRow
from app.platform import sessions
from app.platform.callers import Caller, caller_json
from app.platform.sessions import Answered, SessionStore, Unknown, View
from tests.api.support import body
from tests.importing.drafts_support import FOOD, UPDATE, Import, add, decide
from tests.importing.ofx_files import card, trn, v1
from tests.importing.parse_file_support import ACCOUNTS, LEDGER, META, ofx, write
from tests.importing.session_support import AGENT, WINDOW, SessionRig, echo, uid
from tests.mcp.support import data_of, error_of
from tests.platform.steps import Step
from tests.transactions.support import GEN1, GEN2, K, P, T

pytestmark = [
    pytest.mark.op("import.drafts.update"),
    pytest.mark.cap("CAP-IMP-REVIEW"),
    pytest.mark.cap("CAP-IMP-DEDUPE"),
]

BAKERY = trn("-12.50", "CORNER BAKERY", "20260304", "F-1")
COFFEE = trn("-3.00", "COFFEE", "20260306", "F-3")
AGAIN = trn("-12.50", "CORNER BAKERY", "20260304", "Z-9")


@pytest.fixture
def rig(tmp_path: Path) -> SessionRig:
    return SessionRig(tmp_path, LEDGER, ACCOUNTS, META)


@pytest.fixture
def imp(rig: SessionRig, tmp_path: Path) -> Import:
    """The bakery (flagged: another file has it too), a coffee nobody else lists, and the other file's bakery."""
    made = Import(rig, tmp_path, BAKERY, COFFEE)
    add(made, "b.ofx", ofx(AGAIN))
    made.ids = [x["draft_id"] for x in made.lines()]
    return made


def status(imp: Import, line: int = 0) -> dict[str, Any]:
    return imp.lines()[line]["status"]


def said(imp: Import, line: int = 0) -> tuple[list[str], str | None, str | None]:
    s = status(imp, line)
    return s["needs"], s["decision"], s["reopened"]


def stored(imp: Import, owner: Caller = WINDOW, session_id: str | None = None) -> list[Any]:
    """Each line's decision as the store keeps it."""
    store, at = imp.rig.store, session_id or imp.id
    v = store.view(owner, at)
    assert isinstance(v, View)
    return store.drafts(owner, at, [s.source_id for s in v.sources], lambda d: d.get("decision"), lambda: False)


# --- one line, one word -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("decision", "needs"), [("keep", ["category"]), ("leave_out", [])])
def test_a_flagged_line_is_decided_and_only_that_line(imp: Import, decision: str, needs: list[str]) -> None:
    before = imp.lines()
    assert [x["status"]["decision"] for x in before] == [None] * 3  # "same details" decides nothing
    assert before[0]["status"]["needs"] == ["category", "review"]
    data = decide(imp, 0, decision)
    assert (data["changed"], data["lines"]) == (1, [{"draft_id": imp.ids[0], "needs": needs}])
    now = imp.lines()
    assert now[0] == {
        **before[0],
        "status": {**before[0]["status"], "needs": needs, "decision": decision, "reopened": None},
    }
    assert now[1:] == before[1:]  # its candidate, the other file's line, is a decision of its own


@pytest.mark.parametrize("decision", ["keep", "leave_out"])
def test_undecided_takes_the_decision_away_and_never_turns_it_round(imp: Import, decision: str) -> None:
    before = imp.lines()
    decide(imp, 0, decision)
    data = decide(imp, 0, "undecided")
    assert data["lines"] == [{"draft_id": imp.ids[0], "needs": ["category", "review"]}]
    assert imp.lines() == before
    assert stored(imp) == [None] * 3


def test_a_decision_is_changed_by_another(imp: Import) -> None:
    decide(imp, 0, "keep")
    decide(imp, 0, "leave_out")
    assert said(imp) == ([], "leave_out", None)
    decide(imp, 0, "keep")
    assert said(imp) == (["category"], "keep", None)


def test_a_line_nobody_flagged_may_be_left_out_and_brought_back(imp: Import) -> None:
    """The only way out for a wrong statement line (S1515). It is never said to be flagged."""
    assert said(imp, 1) == (["category"], None, None)
    decide(imp, 1, "leave_out")
    assert said(imp, 1) == ([], "leave_out", None)
    decide(imp, 1, "undecided")
    assert said(imp, 1) == (["category"], None, None)


SHAPES: list[Any] = [
    {"decide": None},
    {"decide": []},
    {"decide": [{"draft_id": "D0", "decision": "keep"}]},
    {"decide": [{"draft_id": "D0", "decision": "keep"}, {"draft_id": "D1", "decision": "keep"}]},
    {"decide": {"draft_id": ["D0", "D1"], "decision": "keep"}},
    {"decide": {"draft_ids": ["D0", "D1"], "decision": "keep"}},
    {"decide": {"all": True, "decision": "leave_out"}},
    {"decide": {"draft_id": "D0", "decision": "leave_out", "draft_ids": ["D1"]}},
    {"decide": {"draft_id": "D0", "decision": "leave_out", "evidence": "identical"}},
    {"decide": {"draft_id": "D0"}},
    {"decide": {"decision": "keep"}},
    {"decide": {"draft_id": "D0", "decision": None}},
    {"decide": {"draft_id": "D0", "decision": "Keep"}},
    {"decide": {"draft_id": "D0", "decision": "keep", "by": {"kind": "window"}}},
    {"decide": {"draft_id": "D0", "decision": "keep"}, "edits": [{"draft_id": "D1", "set": {"flag": "!"}}]},
    {"decide": {"draft_id": "D0", "decision": "keep"}, "scope": {"all": True, "set": {"flag": "!"}}},
    {"edits": [{"draft_id": "D0", "decision": "keep"}, {"draft_id": "D1", "decision": "keep"}]},
    {"edits": [{"draft_id": "D0", "decide": {"decision": "keep"}}]},
    {"edits": [{"draft_id": "D0", "set": {"decision": "keep"}}]},
    {"scope": {"all": True, "decision": "leave_out"}},
    {"scope": {"draft_ids": ["D0"], "decide": {"decision": "leave_out"}}},
    {"scope": {"all": True, "set": {"decision": "leave_out"}}},
]


def _named(value: Any, ids: list[str]) -> Any:
    if isinstance(value, dict):
        return {k: _named(v, ids) for k, v in value.items()}  # pyright: ignore[reportUnknownVariableType]
    if isinstance(value, list):
        return [_named(v, ids) for v in value]  # pyright: ignore[reportUnknownVariableType]
    return ids[int(value[1])] if value in ("D0", "D1") else value


@pytest.mark.parametrize("change", SHAPES)
def test_no_shape_decides_two_lines_or_any_line_another_way(imp: Import, change: dict[str, Any]) -> None:
    assert imp.refused(**_named(change, imp.ids))[0] == "VALIDATION_FAILED"


def test_the_operation_tells_an_ai_app_to_ask_first() -> None:
    assert "Ask the user about each flagged line before you decide it, one line per call" in OP.summary


# --- a decision is about the candidates shown then (E9) ---------------------------------------------------------------


@pytest.mark.parametrize("decision", ["keep", "leave_out"])
def test_another_candidate_flags_the_line_again_and_says_what_was_decided(imp: Import, decision: str) -> None:
    decide(imp, 0, decision)
    add(imp, "c.ofx", ofx(trn("-12.50", "BAKERY CORNER", "20260305", "Y-1")))
    assert status(imp)["match"]["total"] == 2
    assert said(imp) == (["category", "review"], None, decision)
    decide(imp, 0, decision)  # decided again, about the two
    assert said(imp) == (["category"] if decision == "keep" else [], decision, None)


@pytest.mark.parametrize("decision", ["keep", "leave_out"])
def test_a_file_that_brings_no_candidate_keeps_the_decision(imp: Import, decision: str) -> None:
    """Of the same account and of another one, read twice over. Must not pass: flagged again at every file."""
    decide(imp, 0, decision)
    held = status(imp)
    add(imp, "c.ofx", ofx(trn("-99.00", "SHOES", "20260304", "Y-1")))
    assert status(imp) == held
    add(imp, "card.qfx", v1(cards=card(trn("-12.50", "CORNER BAKERY", "20260304", "C-1"))))
    assert status(imp) == held
    add(imp, "d.ofx", ofx(trn("-98.00", "HAT", "20260304", "Y-2")))
    assert status(imp) == held


def test_a_line_left_out_before_it_was_flagged_is_flagged_when_a_candidate_comes(imp: Import) -> None:
    decide(imp, 1, "leave_out")
    add(imp, "c.ofx", ofx(trn("-3.00", "COFFEE", "20260306", "Y-1")))
    assert said(imp, 1) == (["category", "review"], None, "leave_out")


def _match(*payees: str) -> dict[str, Any]:
    return {
        "strongest": "nearby",
        "total": len(payees),
        "total_exact": True,
        "kinds": ["possible_duplicate"],
        "candidates": [{"payee": p, "evidence": "nearby"} for p in payees],
    }


def _line(match: Any, needs: tuple[str, ...] = ("category", "review")) -> dict[str, Any]:
    return {
        "draft_id": "d",
        "source_id": "s",
        "other": [{"account": None}],
        "status": {"needs": [*needs], "match": match},
    }


def _decided(draft: dict[str, Any], decision: str) -> dict[str, Any]:
    return fold_draft(draft, {"decide": {"decision": decision, "by": caller_json(WINDOW)}})


def _then(draft: dict[str, Any], match: Any, needs: tuple[str, ...] = ("category", "review")) -> dict[str, Any]:
    return fold_draft(draft, {"set": {"status": {"needs": [*needs], "match": match}}})


@pytest.mark.parametrize("before", ["with", "without"])
def test_kinds_alone_open_no_decision(before: str) -> None:
    """S1523: they follow from the candidates, which the mark stands for. Must not pass: a decision opened because this
    build keeps them and the one before did not, or the other way round."""
    kept = _match("a", "b")
    bare = {k: v for k, v in kept.items() if k != "kinds"}
    first, then = (kept, bare) if before == "with" else (bare, kept)
    held = _then(_decided(_line(first), "leave_out"), then)
    assert shown_status(held)["decision"] == "leave_out"


@pytest.mark.parametrize(
    "later",
    [
        _match("a", "b", "c"),
        _match("a"),
        _match("a", "x"),
        _match("b", "a"),
        {**_match("a", "b"), "total": 3},
        {**_match("a", "b"), "strongest": "identical"},
        None,
    ],
)
def test_any_other_list_of_candidates_opens_the_decision_again(later: Any) -> None:
    """One more, one less, another one, another order, count or evidence, and none at all (D1)."""
    held = _then(_decided(_line(_match("a", "b")), "leave_out"), later)
    assert shown_status(held) == {
        "needs": ["category", "review"],
        "match": later,
        "decision": None,
        "reopened": "leave_out",
    }
    again = shown_status(_decided(held, "keep"))
    assert (again["needs"], again["decision"], again["reopened"]) == (["category"], "keep", None)
    assert shown_status(_decided(held, "undecided"))["reopened"] is None


def test_a_line_opened_again_stays_open_when_the_same_candidates_come_back() -> None:
    """They changed and changed back (V1): only a decision takes the flag away, never a file."""
    held = _then(_then(_decided(_line(_match("a")), "keep"), _match("a", "b")), _match("a"))
    assert (shown_status(held)["decision"], shown_status(held)["reopened"]) == (None, "keep")
    assert shown_status(held)["needs"] == ["category", "review"]
    assert shown_status(_decided(held, "leave_out"))["decision"] == "leave_out"


def _bank(day: str, payee: str, amount: str = "-12.50", key: str | None = None) -> T:
    meta = {} if key is None else {"import-key": key}
    return T(day, payee, "", (P("Assets:Bank:Checking", amount, meta=meta), P("Expenses:Food", amount[1:])))


def _half(i: int) -> T:
    """The bakery's amount and day, as the other half of a transfer another statement wrote."""
    legs = (P("Assets:Bank:Checking", "-12.50"), P(FOOD, "12.50", meta={"import-key": f"v1:ofx:S-{i}"}))
    return T("2026-03-04", f"MOVE {i}", "", legs)


def _on(tmp: Path, before: list[T], after: list[T]) -> tuple[SessionRig, Import]:
    """An import of the bakery alone, its ledger `before`; `after` is what `swap(GEN2)` publishes."""
    rig, other = tmp / "rig", tmp / "other"
    rig.mkdir()
    other.mkdir()
    made = SessionRig(rig, [*LEDGER, *before], ACCOUNTS, META)
    later = SessionRig(other, [*LEDGER, *after], ACCOUNTS, META)
    (made.folder / GEN2).write_bytes((later.folder / GEN2).read_bytes())
    return made, Import(made, tmp, BAKERY)


SHOES, HAT = (ofx(trn(f"-{n}.00", "SHOES", "20260304", f"Y-{n}")) for n in (98, 99))


@pytest.mark.parametrize("decision", ["keep", "leave_out"])
def test_a_file_never_brings_an_opened_decision_back(tmp_path: Path, decision: str) -> None:
    """V1: a ledger entry comes, a file is added, the entry goes, another file is added."""
    one = _bank("2026-03-04", "CORNER BAKERY")
    rig, imp = _on(tmp_path, [one], [one, _bank("2026-03-05", "BAKERY 2")])
    decide(imp, 0, decision)
    rig.swap(GEN2)
    add(imp, "a.ofx", SHOES)
    assert said(imp) == (["category", "review"], None, decision)
    rig.swap(GEN1)
    add(imp, "b.ofx", HAT)
    assert status(imp)["match"]["total"] == 1  # as when it was decided
    assert said(imp) == (["category", "review"], None, decision)


def test_a_replaced_candidate_past_the_five_listed_opens_the_decision_again(tmp_path: Path) -> None:
    """V2, F1: the same five listed and the same total."""
    near = [_bank("2026-03-04", f"BUS {i}") for i in range(5)]
    rig, imp = _on(tmp_path, [*near, _bank("2026-03-06", "OLD")], [*near, _bank("2026-03-06", "OTHER")])
    decide(imp, 0, "leave_out")
    add(imp, "a.ofx", SHOES)
    assert said(imp) == ([], "leave_out", None)  # nothing changed yet
    match = status(imp)["match"]
    rig.swap(GEN2)
    add(imp, "b.ofx", HAT)
    assert status(imp)["match"] == match
    assert match["total"] == 6
    assert said(imp) == (["category", "review"], None, "leave_out")


def test_a_candidate_past_the_five_listed_that_becomes_a_transfer_opens_the_decision_again(tmp_path: Path) -> None:
    """BL-1557 (S1517 R3): the sixth's other leg gains another statement's key, so it is the other half of a transfer.
    Must not pass: the decision made when it was only near."""

    def crowd(meta: dict[str, Any]) -> list[T]:
        sixth = (P("Assets:Bank:Checking", "-12.50"), P(FOOD, "12.50", meta=meta))
        return [*(_half(i) for i in range(5)), T("2026-03-06", "SIXTH", "", sixth)]

    rig, imp = _on(tmp_path, crowd({}), crowd({"import-key": "v1:ofx:S-9"}))
    decide(imp, 0, "leave_out")
    add(imp, "a.ofx", SHOES)
    assert said(imp) == ([], "leave_out", None)
    match = status(imp)["match"]
    assert (match["total"], [c["evidence"] for c in match["candidates"]]) == (6, ["transfer"] * 5)
    rig.swap(GEN2)
    add(imp, "b.ofx", HAT)
    now = status(imp)["match"]
    assert (now["candidates"], now["total"]) == (match["candidates"], 6)  # nothing listed tells it
    assert (match["kinds"], now["kinds"]) == (["transfer_half", "possible_duplicate"], ["transfer_half"])
    assert said(imp) == (["category", "review"], None, "leave_out")


def test_a_candidate_past_the_five_listed_whose_id_the_bank_now_repeats_opens_the_decision_again(
    tmp_path: Path,
) -> None:
    """S1521 RT-L1: another entry gives the sixth's id with `~dup1`, so "same id" says less than it did. Must not pass:
    the decision made on the id alone."""
    listed = [_half(i) for i in range(5)]
    sixth = _bank("2026-03-06", "SIXTH", key="v1:ofx:F-1")
    rig, imp = _on(
        tmp_path, [*listed, sixth], [*listed, sixth, _bank("2026-03-10", "OTHER", "-44.00", "v1:ofx:F-1~dup1")]
    )
    decide(imp, 0, "leave_out")
    match = status(imp)["match"]
    assert (match["total"], [c["evidence"] for c in match["candidates"]]) == (6, ["transfer"] * 5)
    rig.swap(GEN2)
    add(imp, "a.ofx", SHOES)
    assert status(imp)["match"] == match  # nothing listed tells it
    assert said(imp) == (["category", "review"], None, "leave_out")


@pytest.mark.parametrize(
    "then",
    [
        pytest.param({"payee": "OTHER"}, id="payee"),
        pytest.param({"day": "2026-03-07"}, id="date"),
        pytest.param({"amount": "-45.00"}, id="amount"),
    ],
)
def test_an_unlisted_candidate_that_changes_in_place_opens_the_decision_again(
    tmp_path: Path, then: dict[str, str]
) -> None:
    """S1521 R2-2. The same entry by its id: another payee or date changes its content, another amount changes neither
    (it shares the line's bank id, so any amount is a candidate). Must not pass: the decision left standing."""

    def ledger(day: str = "2026-03-06", payee: str = "SIXTH", amount: str = "-44.00") -> list[T]:
        return [*(_half(i) for i in range(5)), replace(_bank(day, payee, amount, "v1:ofx:F-1"), id="t-6")]

    rig, imp = _on(tmp_path, ledger(), ledger(**then))
    decide(imp, 0, "keep")
    match = status(imp)["match"]
    assert (match["total"], {c["evidence"] for c in match["candidates"]}) == (6, {"transfer"})
    rig.swap(GEN2)
    add(imp, "a.ofx", SHOES)
    assert status(imp)["match"] == match  # nothing listed tells it, nor the kinds
    assert said(imp) == (["category", "review"], None, "keep")


def test_another_legs_key_opens_nothing_where_the_matcher_does_not_read_it(tmp_path: Path) -> None:
    """S1521 V1, RT-L4: an entry with a key of its own is no transfer's other half, whatever its other leg gains."""

    def entry(meta: dict[str, Any]) -> list[T]:
        own = P("Assets:Bank:Checking", "-12.50", meta={"import-key": "v1:ofx:OWN-1"})
        return [T("2026-03-04", "MOVE", "", (own, P(FOOD, "12.50", meta=meta)))]

    rig, imp = _on(tmp_path, entry({}), entry({"import-key": "v1:ofx:S-9"}))
    decide(imp, 0, "leave_out")
    rig.swap(GEN2)
    add(imp, "a.ofx", SHOES)
    assert said(imp) == ([], "leave_out", None)


def test_a_decision_among_more_candidates_than_are_read_is_opened_by_the_next_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F1: one bank id on more entries than are read, so nothing can tell that they are the same."""
    monkeypatch.setattr(SessionStore, "_maybe_fold", lambda *_a: None)  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    crowd = [_bank("2026-03-04", f"P{i}", "-9.00", "v1:ofx:F-1") for i in range(ID_SCAN + 1)]
    _rig, imp = _on(tmp_path, crowd, crowd)
    assert (status(imp)["match"]["total_exact"], said(imp)[0]) == (False, ["category", "review"])

    def written() -> list[str]:
        out = imp.rig.store.last_edits(WINDOW, imp.id)
        assert not isinstance(out, Unknown)
        return [target for target, _ops in out[1]]

    add(imp, "a.ofx", SHOES)
    assert written() == []  # not decided: nothing to open
    decide(imp, 0, "keep")
    add(imp, "card.qfx", v1(cards=card(trn("-12.50", "CORNER BAKERY", "20260304", "C-1"))))
    assert said(imp) == (["category"], "keep", None)  # another account's lines are never its candidates
    add(imp, "b.ofx", HAT)
    assert (said(imp), len(written())) == ((["category", "review"], None, "keep"), 1)
    add(imp, "c.ofx", ofx(trn("-97.00", "BELT", "20260304", "Y-97")))
    assert (said(imp), written()) == ((["category", "review"], None, "keep"), [])


def test_a_change_that_forgot_the_flag_still_needs_review() -> None:
    """The flag follows from the two stored facts, not from what the last writer of the status remembered."""
    held = _then(_decided(_line(None, ("category",)), "leave_out"), _match("a"), ("category",))
    assert shown_status(held)["needs"] == ["category", "review"]


# --- beside the other edits, a fold, an older build -------------------------------------------------------------------


def test_edits_leave_a_decision_and_a_line_left_out_needs_nothing(imp: Import) -> None:
    decide(imp, 0, "leave_out")
    decide(imp, 2, "keep")
    data = imp.ok(edits=[{"draft_id": imp.ids[0], "set": {"payee": "Lunch"}}])
    assert data["lines"] == [{"draft_id": imp.ids[0], "needs": []}]
    imp.ok(scope={"all": True, "set": {"account": FOOD}})
    assert [said(imp, i) for i in range(3)] == [([], "leave_out", None), ([], None, None), ([], "keep", None)]
    imp.ok(scope={"all": True, "clear": ["account"]})
    assert [said(imp, i)[0] for i in range(3)] == [[], ["category"], ["category"]]
    decide(imp, 0, "undecided")
    assert said(imp) == (["category", "review"], None, None)


def test_a_fold_keeps_each_decision_with_its_candidates(imp: Import, monkeypatch: pytest.MonkeyPatch) -> None:
    with monkeypatch.context() as m:
        m.setattr(SessionStore, "_maybe_fold", lambda *_a: None)  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
        decide(imp, 0, "leave_out")
        decide(imp, 1, "keep")
        decide(imp, 2, "keep")
        decide(imp, 2, "undecided")
        kept, before = stored(imp), imp.lines()
        view = imp.rig.store.view(WINDOW, imp.id)
        assert isinstance(view, View)
        assert view.folded_through < imp.revision
        folder = imp.rig.sessions_dir / imp.id
        assert imp.rig.store._fold(folder, view, lambda: False, None) is not None  # pyright: ignore[reportPrivateUsage]
    assert (stored(imp), imp.lines()) == (kept, before)
    add(imp, "c.ofx", ofx(trn("-12.50", "BAKERY CORNER", "20260305", "Y-1")))
    assert [said(imp, i)[1:] for i in range(3)] == [(None, "leave_out"), ("keep", None), (None, None)]


@pytest.mark.inv("INV-17")
def test_an_older_build_finds_a_decided_import_not_there_and_changes_no_byte(
    imp: Import, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A build that writes format 4 (S1516's) knows no decision: it would show a line left out as undecided, and its
    next fold would drop the decision."""
    decide(imp, 0, "leave_out")
    held, store = imp.rig.files(), imp.rig.store
    monkeypatch.setattr(sessions, "FORMAT", 4)
    assert store.views(WINDOW) == []
    assert store.view(WINDOW, imp.id) == Unknown()
    assert store.stage(WINDOW, imp.id, uid(), Step("edited", echo)) == Unknown()
    assert store.remove_damaged(WINDOW, imp.id) is False
    assert imp.rig.files() == held


# --- whose, and refused -----------------------------------------------------------------------------------------------


def test_who_decided_is_kept_with_the_decision(imp: Import, tmp_path: Path) -> None:
    decide(imp, 0, "keep")
    assert [d and (d["decision"], d["by"]) for d in stored(imp)] == [("keep", caller_json(WINDOW)), None, None]
    agent = imp.rig.agent()
    path = write(tmp_path, ofx(BAKERY), "theirs.ofx")
    theirs = data_of(agent.call("import_parse_file", {"workspace": K, "request_id": uid(), "file": {"path": path}}))
    at, line = theirs["session_id"], theirs["drafts_page"]["items"][0]["draft_id"]
    args = {
        "workspace": K,
        "request_id": uid(),
        "session_id": at,
        "expected_revision": 1,
        "decide": {"draft_id": line, "decision": "leave_out"},
    }
    done = data_of(agent.call("import_drafts_update", args))
    assert (done["changed"], done["lines"][0]["needs"]) == (1, [])
    (kept,) = stored(imp, AGENT, at)
    assert (kept["decision"], kept["by"]["kind"], kept["by"]["key"]) == ("leave_out", "agent", AGENT.key)


@pytest.mark.error_code("SESSION_UNKNOWN")
def test_nobody_decides_in_another_callers_import(imp: Import, tmp_path: Path) -> None:
    rig, agent = imp.rig, imp.rig.agent()
    args = {
        "request_id": uid(),
        "session_id": imp.id,
        "expected_revision": imp.revision,
        "decide": {"draft_id": imp.ids[0], "decision": "leave_out"},
    }
    before = rig.files()
    assert error_of(agent.call("import_drafts_update", {"workspace": K, **args}))["code"] == "SESSION_UNKNOWN"
    assert rig.files() == before
    path = write(tmp_path, ofx(BAKERY), "theirs.ofx")
    theirs = data_of(agent.call("import_parse_file", {"workspace": K, "request_id": uid(), "file": {"path": path}}))
    line = theirs["drafts_page"]["items"][0]["draft_id"]
    before = rig.files()
    mine = {**args, "session_id": theirs["session_id"], "expected_revision": 1}
    mine["decide"] = {"draft_id": line, "decision": "leave_out"}
    assert body(rig.post(UPDATE, mine))["error"]["code"] == "SESSION_UNKNOWN"
    assert rig.files() == before


def test_a_decision_is_refused_whole(imp: Import) -> None:
    other = uid()
    told = ("IMPORT_LINE_UNKNOWN", {"draft_ids": [other], "total": 1})
    assert imp.refused(decide={"draft_id": other, "decision": "keep"}) == told
    imp.revision -= 1  # decided on candidates read before the last file
    change = {"draft_id": imp.ids[0], "decision": "keep"}
    assert imp.refused(decide=change) == ("SESSION_STALE", {"revision": imp.revision + 1})
    imp.revision += 1
    for event in ("proposed", "outcome_unknown"):
        assert isinstance(imp.rig.store.stage(WINDOW, imp.id, uid(), Step(event, echo, plan_id="p1")), Answered)
        imp.revision += 1
    assert imp.refused(decide=change)[0] == "SESSION_HELD"


def test_a_decision_in_a_proposed_import_drops_its_plan(imp: Import) -> None:
    assert isinstance(imp.rig.store.stage(WINDOW, imp.id, uid(), Step("proposed", echo, plan_id="p1")), Answered)
    imp.revision += 1
    decide(imp, 0, "keep")
    v = imp.rig.store.view(WINDOW, imp.id)
    assert (getattr(v, "state", None), getattr(v, "plan_id", "?")) == ("reviewing", None)


def test_a_repeat_decides_nothing_again(imp: Import) -> None:
    payload: dict[str, Any] = {
        "request_id": uid(),
        "session_id": imp.id,
        "expected_revision": imp.revision,
        "decide": {"draft_id": imp.ids[0], "decision": "leave_out"},
    }
    first = imp.rig.ok(UPDATE, payload)
    imp.revision += 1
    decide(imp, 0, "keep")
    before = imp.rig.files()
    assert imp.rig.ok(UPDATE, payload) == first
    assert imp.rig.files() == before
    assert said(imp)[1] == "keep"
    payload["decide"] = {"draft_id": imp.ids[0], "decision": "keep"}
    assert body(imp.rig.post(UPDATE, payload))["error"]["code"] == "REQUEST_ID_REUSED"


def test_a_lines_mark_tells_a_ledger_candidates_ids_apart() -> None:
    """S1517's fresh round R4, and S1521 fix round 1: read through the matcher, whose answer the mark holds. Must not
    pass: an entry that gains, loses or changes an id the line shares and leaves the line's mark."""
    line = Item(date(2026, 1, 2), Decimal("-12.50"), "USD", "Shop", ("v1:ofx:F-1", "v1:upi:R-1"))

    def mark(meta: str | None) -> int:
        row = MatchRow("t1", "h1", "2026-01-02", None, UntrustedText("Shop"), "-12.50", meta, None, False)
        ((_, found),) = candidates([row], "Assets:Bank", "USD")
        (listing,) = find([line], [found])
        assert listing is not None
        return listing.mark

    shared = ("v1:ofx:F-1", "v1:upi:R-1", "v1:ofx:F-1 v1:upi:R-1")
    assert mark(None) not in {mark(f'{{"import-key": "{ids}"}}') for ids in shared}
    assert mark('{"import-key": "v1:ofx:F-2"}') == mark(None)  # an id the line does not have says nothing of it
