"""The one "undone" rule, pure (`app.changes.undone`; S0261, S-W2 part W2a, BL-0450; shared-layer §3.1, §3.3;
S-U2 B.2 item 7, T2; INV-13, INV-22).

Written from the spec: a change is **undone** when an applied undo names it and that undo is not itself undone; when an
undo naming it may have saved (`unknown`, `pending`) and no applied, not-undone one does, it is **cannot tell** (None);
a not-applied undo is ignored. In three values: each later change U that names X votes `named ∧ saved(U) ∧ ¬undone(U)`;
X is undone when a vote is yes, not undone when every vote is no, else cannot tell. A record by a newer Finzytrack
after X (its `undoes` not read) votes "cannot tell" unless it was not applied; a record naming X from a place not after
X's votes "cannot tell". `undone_by` is the newest yes vote when undone, the newest "cannot tell" vote when cannot tell.
The order is the trail's place (`seq`, then the change id), never the clock.

The property tests check the rule against a model: every way the unknown outcomes (and a newer record's `undoes`) could
have gone is a world, where "undone" is plain two-valued logic. The rule's yes or no must hold in every world
(soundness, over any history); over the histories the undo's own refusals allow (only an applied change the rule says
is not undone is undone again; outcomes settle later), "cannot tell" must mean the worlds disagree (exactness).
"""

from __future__ import annotations

import dataclasses
import itertools
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.changes.undone import MAX_OPEN_UNDOS, Undone, undone_of
from app.platform.plans import PlanCaller
from app.platform.trail import Newer, TrailPolicy, TrimFacts, trimmed
from app.workspaces.applies import FileChange, Listed, Summary, summary_of
from tests.platform.test_trail import pending

pytestmark = [pytest.mark.inv("INV-13"), pytest.mark.inv("INV-22"), pytest.mark.op("changes.list")]

T0 = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)
WINDOW = PlanCaller("window")
NOT_UNDONE = Undone(False, None)


def cid(n: int) -> str:
    return f"0193a8f0-0000-7abc-8def-{n:012d}"


def change(n: int, status: str = "applied", undoes: Sequence[int] = (), *, seq: int | None = None) -> Listed:
    """Change `n` at place `n` (or `seq`), naming changes `undoes` in its record's `undoes`."""
    summary = Summary(
        at=T0 + timedelta(minutes=n),
        proposer=WINDOW,
        applier=WINDOW,
        reason=None,
        summary="Undo 1 change." if undoes else "Add 1 transaction.",
        accounts=("Assets:Cash",),
        net_effect=(),
        breaks=0,
        entries=1,
        names_entry=None,
        files=(FileChange("/L/main.bean", f"{n:064x}", f"{n + 1:064x}"),),
        undoes=tuple(cid(u) for u in undoes),
    )
    return Listed(cid(n), status, None, n if seq is None else seq, False, summary)  # pyright: ignore[reportArgumentType]


def newer(n: int, status: str = "unknown") -> Listed:
    """A record by a newer Finzytrack at place `n`: only its time and place are read (S0256)."""
    at = T0 + timedelta(minutes=n)
    return Listed(cid(n), status, None, n, False, Newer(3, at, n), newer=True)  # pyright: ignore[reportArgumentType]


def of(listed: Sequence[Listed], n: int) -> Undone:
    return undone_of(listed)[cid(n)]


# -- the rule's cases --------------------------------------------------------------------------------------------------


def test_a_change_no_record_names_is_not_undone() -> None:
    trail = [change(1), change(2)]
    assert undone_of(trail) == {cid(1): NOT_UNDONE, cid(2): NOT_UNDONE}


def test_an_applied_undo_undoes_what_it_names_and_is_named_by() -> None:
    trail = [change(1), change(2, undoes=[1])]
    assert of(trail, 1) == Undone(True, cid(2))
    assert of(trail, 2) == NOT_UNDONE


def test_a_not_applied_undo_is_ignored() -> None:
    trail = [change(1), change(2, "not_applied", undoes=[1])]
    assert of(trail, 1) == NOT_UNDONE


@pytest.mark.parametrize("status", ["unknown", "pending"])
def test_an_undo_whose_outcome_is_not_known_cannot_tell(status: str) -> None:
    trail = [change(1), change(2, status, undoes=[1])]
    assert of(trail, 1) == Undone(None, cid(2))


@pytest.mark.parametrize("status", ["unknown", "pending"])
def test_after_a_cut_off_undo_was_not_saved_another_applied_undo_undoes_it(status: str) -> None:
    """Settling told the first undo "not saved", so a second undo was made and saved."""
    trail = [change(1), change(2, "not_applied", undoes=[1]), change(3, undoes=[1])]
    assert of(trail, 1) == Undone(True, cid(3))
    trail = [change(1), change(2, status, undoes=[1]), change(3, undoes=[1])]
    assert of(trail, 1) == Undone(True, cid(3))  # one applied, not-undone undo is enough


def test_a_redo_undoes_the_undo_and_the_change_is_not_undone_any_more() -> None:
    trail = [change(1), change(2, undoes=[1]), change(3, undoes=[2])]
    assert of(trail, 1) == NOT_UNDONE
    assert of(trail, 2) == Undone(True, cid(3))
    assert of(trail, 3) == NOT_UNDONE


def test_undoing_the_redo_undoes_the_change_again() -> None:
    trail = [change(1), change(2, undoes=[1]), change(3, undoes=[2]), change(4, undoes=[3])]
    assert of(trail, 1) == Undone(True, cid(2))
    assert of(trail, 2) == NOT_UNDONE
    assert of(trail, 3) == Undone(True, cid(4))


@pytest.mark.parametrize("status", ["unknown", "pending"])
def test_a_redo_whose_outcome_is_not_known_makes_the_undo_and_the_change_cannot_tell(status: str) -> None:
    trail = [change(1), change(2, undoes=[1]), change(3, status, undoes=[2])]
    assert of(trail, 2) == Undone(None, cid(3))
    assert of(trail, 1) == Undone(None, cid(2))  # the vote of 2 is "cannot tell"


def test_a_not_applied_redo_leaves_the_change_undone() -> None:
    trail = [change(1), change(2, undoes=[1]), change(3, "not_applied", undoes=[2])]
    assert of(trail, 1) == Undone(True, cid(2))
    assert of(trail, 2) == NOT_UNDONE


def test_one_undo_of_several_changes_undoes_each() -> None:
    trail = [change(1), change(2), change(3), change(4, undoes=[3, 1])]
    assert of(trail, 1) == Undone(True, cid(4))
    assert of(trail, 2) == NOT_UNDONE
    assert of(trail, 3) == Undone(True, cid(4))


def test_undone_by_names_the_newest_yes_vote() -> None:
    """Never made by Finzytrack (an undone change is refused), but the rule is total: two applied undos."""
    trail = [change(1), change(2, undoes=[1]), change(3, undoes=[1])]
    assert of(trail, 1) == Undone(True, cid(3))


def test_undone_by_names_the_newest_cannot_tell_vote() -> None:
    trail = [change(1), change(2, "unknown", undoes=[1]), change(3, "pending", undoes=[1])]
    assert of(trail, 1) == Undone(None, cid(3))


@pytest.mark.parametrize("status", ["applied", "unknown", "pending"])
def test_a_newer_record_after_a_change_cannot_tell_whether_it_undid_it(status: str) -> None:
    trail = [change(1), change(2, undoes=[1]), change(3), newer(4, status)]
    assert of(trail, 1) == Undone(None, cid(4))
    assert of(trail, 2) == Undone(None, cid(4))
    assert of(trail, 3) == Undone(None, cid(4))


def test_a_newer_record_not_applied_undid_nothing() -> None:
    trail = [change(1), change(2, undoes=[1]), change(3), newer(4, "not_applied")]
    assert of(trail, 1) == Undone(True, cid(2))
    assert of(trail, 3) == NOT_UNDONE


def test_a_newer_record_before_a_change_cannot_have_undone_it() -> None:
    trail = [change(1), newer(2), change(3)]
    assert of(trail, 3) == NOT_UNDONE
    assert of(trail, 2) == NOT_UNDONE  # a newer change can be named by nothing here
    assert of(trail, 1) == Undone(None, cid(2))


def test_a_newer_records_own_undone_state_follows_the_rule() -> None:
    trail = [change(1), newer(2, "applied"), change(3, undoes=[2])]
    assert of(trail, 2) == Undone(True, cid(3))


def test_a_newer_record_undone_by_an_applied_undo_does_not_vote() -> None:
    """Its vote is `named? ∧ saved ∧ ¬undone`: undone, so no."""
    trail = [change(1), newer(2, "applied"), change(3, undoes=[2])]
    assert of(trail, 1) == NOT_UNDONE


def test_a_record_naming_a_change_from_an_earlier_place_cannot_tell() -> None:
    """Finzytrack never writes one (an undo names changes that existed when it was proposed, placed before it): a
    record that does was not written by it, so its vote is "cannot tell", never a guess either way."""
    trail = [change(4, undoes=[5]), change(5)]
    assert of(trail, 5) == Undone(None, cid(4))


def test_a_record_naming_itself_cannot_tell() -> None:
    trail = [change(1, undoes=[1])]
    assert of(trail, 1) == Undone(None, cid(1))


def test_a_name_of_a_change_not_in_the_trail_is_ignored() -> None:
    trail = [change(2, undoes=[1])]
    assert undone_of(trail) == {cid(2): NOT_UNDONE}


def test_the_order_is_the_trails_place_never_the_clock() -> None:
    """The undo at place 2 was made with a clock set back a day: it is still after change 1."""
    undo = change(2, undoes=[1])
    assert isinstance(undo.summary, Summary)
    undo = dataclasses.replace(undo, summary=dataclasses.replace(undo.summary, at=T0 - timedelta(days=1)))
    assert of([undo, change(1)], 1) == Undone(True, cid(2))


def test_ties_on_place_are_ordered_by_change_id() -> None:
    """Two records at one place (never written by Finzytrack): the change id orders them, as the list does."""
    trail = [change(1, seq=1), change(2, undoes=[1], seq=1)]
    assert of(trail, 1) == Undone(True, cid(2))
    trail = [change(2, seq=1), change(1, undoes=[2], seq=1)]
    assert of(trail, 2) == Undone(None, cid(1))  # cid(1) < cid(2): not after it


def test_every_way_an_open_undo_could_have_gone_agrees_so_the_change_is_undone() -> None:
    """Found by the exactness property: 1 added, 2 undoes it, 3 redoes it, 4 undoes it again, then one undo of 3 and 4
    together (6) is cut off. Saved or not, 1 is undone (by 2 if 6 saved, by 4 if not), so the rule says undone, never
    "cannot tell"; the link is the applied undo the one three-valued pass cannot be sure of, the newest (4)."""
    trail = [
        change(1),
        change(2, undoes=[1]),
        change(3, undoes=[2]),
        change(4, undoes=[1]),
        change(5, "not_applied"),
        change(6, "unknown", undoes=[3, 4]),
    ]
    assert of(trail, 1) == Undone(True, cid(4))
    assert of(trail, 3) == Undone(None, cid(6))
    assert of(trail, 4) == Undone(None, cid(6))


def test_past_the_most_open_undos_judged_world_by_world_the_rule_may_only_say_cannot_tell() -> None:
    """Stated limit (`MAX_OPEN_UNDOS`): with more undos whose outcome is not known, the one three-valued pass answers,
    which is never wrong but may say "cannot tell" where every world agrees. Must not pass: a yes or no there."""
    trail = [
        change(1),
        change(2, undoes=[1]),
        change(3, undoes=[2]),
        change(4, undoes=[1]),
        change(5, "unknown", undoes=[3, 4]),
    ]
    first = 6
    for k in range(MAX_OPEN_UNDOS):  # more open undos elsewhere in the trail, each of its own change
        n = first + 2 * k
        trail += [change(n), change(n + 1, "unknown", undoes=[n])]
    assert of(trail, 1) == Undone(None, cid(4))
    assert of(trail[:5], 1) == Undone(True, cid(4))  # within the bound the worlds are asked


# -- the model ---------------------------------------------------------------------------------------------------------

type Status = str
STATUSES: tuple[Status, ...] = ("applied", "not_applied", "unknown", "pending")


@dataclass(frozen=True)
class Node:
    """A change of a model history: its status and the earlier changes it names (None: a newer record, unread)."""

    status: Status
    undoes: frozenset[int] | None


def listed_of(history: Sequence[Node]) -> list[Listed]:
    return [
        newer(i, n.status) if n.undoes is None else change(i, n.status, sorted(n.undoes))
        for i, n in enumerate(history, start=1)
    ]


def worlds(history: Sequence[Node]) -> Iterator[list[tuple[bool, frozenset[int]]]]:
    """Every way the history could have gone: each unknown or pending outcome saved or not, each newer record's
    `undoes` any set of earlier changes. A world is (saved, undoes) per change, numbered from 1."""
    choices: list[list[tuple[bool, frozenset[int]]]] = []
    for i, n in enumerate(history, start=1):
        saves = [True, False] if n.status in ("unknown", "pending") else [n.status == "applied"]
        if n.undoes is None:
            earlier = range(1, i)
            names = [frozenset(c) for r in range(i) for c in itertools.combinations(earlier, r)]
        else:
            names = [frozenset(n.undoes)]
        choices.append([(s, u) for s in saves for u in names])
    for world in itertools.product(*choices):
        yield list(world)


def undone_in(world: Sequence[tuple[bool, frozenset[int]]]) -> list[bool]:
    """Two-valued: change i is undone when a later saved change names it and is not itself undone."""
    out = [False] * (len(world) + 1)
    for i in range(len(world), 0, -1):
        out[i] = any(world[j - 1][0] and i in world[j - 1][1] and not out[j] for j in range(i + 1, len(world) + 1))
    return out[1:]


def model(history: Sequence[Node]) -> list[set[bool]]:
    """Per change, the set of answers the worlds give."""
    seen: list[set[bool]] = [set() for _ in history]
    for world in worlds(history):
        for i, u in enumerate(undone_in(world)):
            seen[i].add(u)
    return seen


@st.composite
def any_history(draw: st.DrawFn) -> list[Node]:
    size = draw(st.integers(1, 6))
    out: list[Node] = []
    newer_left = 1
    for i in range(size):
        status = draw(st.sampled_from(STATUSES))
        if newer_left and draw(st.integers(0, 5)) == 0:
            newer_left -= 1
            out.append(Node(status, None))
            continue
        undoes = draw(st.frozensets(st.integers(1, i), max_size=3)) if i else frozenset[int]()
        out.append(Node(status, undoes))
    return out


@settings(max_examples=400, deadline=None)
@given(any_history())
def test_soundness_the_rules_yes_or_no_holds_in_every_world(history: list[Node]) -> None:
    answers = undone_of(listed_of(history))
    for i, seen in enumerate(model(history), start=1):
        state = answers[cid(i)].state
        if state is not None:
            assert seen == {state}, (i, history)


@st.composite
def allowed_history(draw: st.DrawFn) -> list[Node]:
    """A history the undo's own refusals allow (S-U2 B.2 item 7; W2c): a step adds a change, undoes a set of changes
    each applied and, by the rule, not undone (an undone or cannot-tell change is refused), or settles an unknown or
    pending outcome (S0259)."""
    out: list[Node] = []
    for _ in range(draw(st.integers(1, 10))):
        step = draw(st.sampled_from(["add", "undo", "settle"]))
        if step == "undo" and out:
            answers = undone_of(listed_of(out))
            allowed = [
                i for i, n in enumerate(out, start=1) if n.status == "applied" and answers[cid(i)].state is False
            ]
            if allowed:
                chosen = draw(st.lists(st.sampled_from(allowed), min_size=1, max_size=3, unique=True))
                out.append(Node(draw(st.sampled_from(STATUSES)), frozenset(chosen)))
                continue
        if step == "settle":
            open_ = [i for i, n in enumerate(out) if n.status in ("unknown", "pending")]
            if open_:
                i = draw(st.sampled_from(open_))
                out[i] = Node(draw(st.sampled_from(["applied", "not_applied"])), out[i].undoes)
                continue
        out.append(Node(draw(st.sampled_from(STATUSES)), frozenset()))
    return out


@settings(max_examples=400, deadline=None)
@given(allowed_history())
def test_exactness_over_the_histories_the_undo_allows_cannot_tell_means_the_worlds_disagree(
    history: list[Node],
) -> None:
    answers = undone_of(listed_of(history))
    for i, seen in enumerate(model(history), start=1):
        state = answers[cid(i)].state
        assert seen == ({True, False} if state is None else {state}), (i, history)


@settings(max_examples=200, deadline=None)
@given(any_history())
def test_undone_by_is_a_later_change_naming_it_or_a_later_newer_record(history: list[Node]) -> None:
    listed = listed_of(history)
    answers = undone_of(listed)
    for i in range(1, len(history) + 1):
        got = answers[cid(i)]
        if got.state is False:
            assert got.by is None
            continue
        assert got.by is not None
        j = next(k for k in range(1, len(history) + 1) if cid(k) == got.by)
        by = history[j - 1]
        assert (by.undoes is None and j > i) or (by.undoes is not None and i in by.undoes)
        if got.state is True:
            assert by.status == "applied"
            assert answers[got.by].state is not True  # never an undo that is itself surely undone


# -- the trim never takes an undo away from the change it undoes (S0244's rule) ----------------------------------------


@settings(max_examples=200, deadline=None)
@given(allowed_history(), st.integers(1, 8), st.integers(0, 8))
def test_after_a_trim_an_undo_is_never_gone_while_its_change_stays(
    history: list[Node], max_changes: int, earlier_sessions: int
) -> None:
    """The newest changes are kept and this session's never trimmed; an undo is placed after what it undoes, so a
    trim that keeps a change keeps every undo of it, and the rule answers the same for every change kept."""
    n = len(history)
    tags = [("s0-job" if i <= earlier_sessions else "s1-job") for i in range(1, n + 1)]
    facts = [TrimFacts(cid(i), i, 10, True, tags[i - 1]) for i in range(1, n + 1)]
    gone = set(trimmed(facts, TrailPolicy(max_changes=max_changes), "s1") or ())
    listed = listed_of(history)
    before = undone_of(listed)
    kept = [c for c in listed if c.change_id not in gone]
    after = undone_of(kept)
    for c in kept:
        assert after[c.change_id] == before[c.change_id]


# -- what the scan hands the rule (`app.workspaces.applies.summary_of`) ------------------------------------------------


def test_the_listed_summary_holds_the_records_undoes() -> None:
    """Format 2's `undoes`; a format-1 record's `undo_of` reads as `undoes` of that one change (S0256); none: ()."""
    assert summary_of(pending(undoes=(cid(1), cid(2)))).undoes == (cid(1), cid(2))
    assert summary_of(pending(undoes=None)).undoes == ()
