"""The one "undone" rule, pure (`app.changes.undone`; S0261, S-W2 part W2a, BL-0450; shared-layer §3.1, §3.3;
S-U2 B.2 item 7, T2; INV-13, INV-22).

Written from the spec: a change is **undone** when an applied undo names it and that undo is not itself undone; when an
undo naming it may have saved (`unknown`, `pending`) and no applied, not-undone one does, it is **cannot tell** (None);
a not-applied undo is ignored. In three values: each later change U that names X votes `named ∧ saved(U) ∧ ¬undone(U)`;
X is undone when a vote is yes, not undone when every vote is no, else cannot tell. A record by a newer Finzytrack
after X (its `undoes` not read) votes "cannot tell" unless it was not applied; a record naming X from a place not after
X's votes "cannot tell". `undone_by` is the newest yes vote when undone, the newest "cannot tell" vote when cannot tell.
The order is the trail's place (`seq`, then the change id), never the clock.

**One undo per change** (round 1; owner, 2026-12-07: "Limit redo by policy"): `spent` is True once a record that may
have saved (applied, unknown, pending) names the change, None when only a newer record after it may have, else False;
an undo of a spent change is refused (W2c), so a change undone and redone is never undone again (undo the redo).

The property tests check the rule against a model: every way the unknown outcomes (and a newer record's `undoes`) could
have gone is a world, where "undone" is plain two-valued logic. The rule's yes or no must hold in every world
(soundness, over any history); over the histories the undo's refusals and the policy allow (only an applied change the
rule says is not undone and not spent is undone again; outcomes settle later), "cannot tell" must mean the worlds
disagree (exactness); and against the ledger's entries (the red team's effect model): not undone means the change's
effect is in the ledger, and no entry is ever doubled.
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

from app.changes.undone import undone_of
from app.platform.plans import PlanCaller
from app.platform.trail import Newer, TrailPolicy, TrimFacts, trimmed
from app.workspaces.applies import FileChange, Listed, Summary, summary_of
from tests.platform.test_trail import pending

pytestmark = [pytest.mark.inv("INV-13"), pytest.mark.inv("INV-22"), pytest.mark.op("changes.list")]

T0 = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)
WINDOW = PlanCaller("window")
NOT_UNDONE = (False, None)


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


def of(listed: Sequence[Listed], n: int) -> tuple[bool | None, str | None]:
    """Whether change `n` is undone (None: cannot tell), and by which change."""
    got = undone_of(listed)[cid(n)]
    return got.state, got.by


def spent(listed: Sequence[Listed], n: int) -> bool | None:
    """Whether change `n`'s one undo is spent (None: cannot tell)."""
    return undone_of(listed)[cid(n)].spent


# -- the rule's cases --------------------------------------------------------------------------------------------------


def test_a_change_no_record_names_is_not_undone() -> None:
    trail = [change(1), change(2)]
    assert (of(trail, 1), of(trail, 2)) == (NOT_UNDONE, NOT_UNDONE)


def test_an_applied_undo_undoes_what_it_names_and_is_named_by() -> None:
    trail = [change(1), change(2, undoes=[1])]
    assert of(trail, 1) == (True, cid(2))
    assert of(trail, 2) == NOT_UNDONE


def test_a_not_applied_undo_is_ignored() -> None:
    trail = [change(1), change(2, "not_applied", undoes=[1])]
    assert of(trail, 1) == NOT_UNDONE


@pytest.mark.parametrize("status", ["unknown", "pending"])
def test_an_undo_whose_outcome_is_not_known_cannot_tell(status: str) -> None:
    trail = [change(1), change(2, status, undoes=[1])]
    assert of(trail, 1) == (None, cid(2))


@pytest.mark.parametrize("status", ["unknown", "pending"])
def test_after_a_cut_off_undo_was_not_saved_another_applied_undo_undoes_it(status: str) -> None:
    """Settling told the first undo "not saved", so a second undo was made and saved."""
    trail = [change(1), change(2, "not_applied", undoes=[1]), change(3, undoes=[1])]
    assert of(trail, 1) == (True, cid(3))
    trail = [change(1), change(2, status, undoes=[1]), change(3, undoes=[1])]
    assert of(trail, 1) == (True, cid(3))  # one applied, not-undone undo is enough


def test_a_redo_undoes_the_undo_and_the_change_is_not_undone_any_more() -> None:
    trail = [change(1), change(2, undoes=[1]), change(3, undoes=[2])]
    assert of(trail, 1) == NOT_UNDONE
    assert of(trail, 2) == (True, cid(3))
    assert of(trail, 3) == NOT_UNDONE


def test_undoing_the_redo_undoes_the_change_again() -> None:
    trail = [change(1), change(2, undoes=[1]), change(3, undoes=[2]), change(4, undoes=[3])]
    assert of(trail, 1) == (True, cid(2))
    assert of(trail, 2) == NOT_UNDONE
    assert of(trail, 3) == (True, cid(4))


@pytest.mark.parametrize("status", ["unknown", "pending"])
def test_a_redo_whose_outcome_is_not_known_makes_the_undo_and_the_change_cannot_tell(status: str) -> None:
    trail = [change(1), change(2, undoes=[1]), change(3, status, undoes=[2])]
    assert of(trail, 2) == (None, cid(3))
    assert of(trail, 1) == (None, cid(2))  # the vote of 2 is "cannot tell"


def test_a_not_applied_redo_leaves_the_change_undone() -> None:
    trail = [change(1), change(2, undoes=[1]), change(3, "not_applied", undoes=[2])]
    assert of(trail, 1) == (True, cid(2))
    assert of(trail, 2) == NOT_UNDONE


def test_one_undo_of_several_changes_undoes_each() -> None:
    trail = [change(1), change(2), change(3), change(4, undoes=[3, 1])]
    assert of(trail, 1) == (True, cid(4))
    assert of(trail, 2) == NOT_UNDONE
    assert of(trail, 3) == (True, cid(4))


def test_undone_by_names_the_newest_yes_vote() -> None:
    """Never made by Finzytrack (an undone change is refused), but the rule is total: two applied undos."""
    trail = [change(1), change(2, undoes=[1]), change(3, undoes=[1])]
    assert of(trail, 1) == (True, cid(3))


def test_undone_by_names_the_newest_cannot_tell_vote() -> None:
    trail = [change(1), change(2, "unknown", undoes=[1]), change(3, "pending", undoes=[1])]
    assert of(trail, 1) == (None, cid(3))


@pytest.mark.parametrize("status", ["applied", "unknown", "pending"])
def test_a_newer_record_after_a_change_cannot_tell_whether_it_undid_it(status: str) -> None:
    trail = [change(1), change(2, undoes=[1]), change(3), newer(4, status)]
    assert of(trail, 1) == (None, cid(4))
    assert of(trail, 2) == (None, cid(4))
    assert of(trail, 3) == (None, cid(4))


def test_a_newer_record_not_applied_undid_nothing() -> None:
    trail = [change(1), change(2, undoes=[1]), change(3), newer(4, "not_applied")]
    assert of(trail, 1) == (True, cid(2))
    assert of(trail, 3) == NOT_UNDONE


def test_a_newer_record_before_a_change_cannot_have_undone_it() -> None:
    trail = [change(1), newer(2), change(3)]
    assert of(trail, 3) == NOT_UNDONE
    assert of(trail, 2) == NOT_UNDONE  # a newer change can be named by nothing here
    assert of(trail, 1) == (None, cid(2))


def test_a_newer_records_own_undone_state_follows_the_rule() -> None:
    trail = [change(1), newer(2, "applied"), change(3, undoes=[2])]
    assert of(trail, 2) == (True, cid(3))


def test_a_newer_record_undone_by_an_applied_undo_does_not_vote() -> None:
    """Its vote is `named? ∧ saved ∧ ¬undone`: undone, so no."""
    trail = [change(1), newer(2, "applied"), change(3, undoes=[2])]
    assert of(trail, 1) == NOT_UNDONE


def test_a_record_naming_a_change_from_an_earlier_place_cannot_tell() -> None:
    """Finzytrack never writes one (an undo names changes that existed when it was proposed, placed before it): a
    record that does was not written by it, so its vote is "cannot tell", never a guess either way."""
    trail = [change(4, undoes=[5]), change(5)]
    assert of(trail, 5) == (None, cid(4))


def test_a_record_naming_itself_cannot_tell() -> None:
    trail = [change(1, undoes=[1])]
    assert of(trail, 1) == (None, cid(1))


def test_a_name_of_a_change_not_in_the_trail_is_ignored() -> None:
    trail = [change(2, undoes=[1])]
    assert list(undone_of(trail)) == [cid(2)]
    assert (of(trail, 2), spent(trail, 2)) == (NOT_UNDONE, False)


def test_the_order_is_the_trails_place_never_the_clock() -> None:
    """The undo at place 2 was made with a clock set back a day: it is still after change 1."""
    undo = change(2, undoes=[1])
    assert isinstance(undo.summary, Summary)
    undo = dataclasses.replace(undo, summary=dataclasses.replace(undo.summary, at=T0 - timedelta(days=1)))
    assert of([undo, change(1)], 1) == (True, cid(2))


def test_ties_on_place_are_ordered_by_change_id() -> None:
    """Two records at one place (never written by Finzytrack): the change id orders them, as the list does."""
    trail = [change(1, seq=1), change(2, undoes=[1], seq=1)]
    assert of(trail, 1) == (True, cid(2))
    trail = [change(2, seq=1), change(1, undoes=[2], seq=1)]
    assert of(trail, 2) == (None, cid(1))  # cid(1) < cid(2): not after it


# -- one undo per change (round 1: the owner's policy, 2026-12-07; RT-1 to RT-3) -------------------------------------


def test_a_change_never_undone_has_its_undo_left() -> None:
    assert [spent([change(1), change(2)], n) for n in (1, 2)] == [False, False]


@pytest.mark.parametrize("status", ["applied", "unknown", "pending"])
def test_an_undo_that_may_have_saved_spends_the_changes_it_names(status: str) -> None:
    trail = [change(1), change(2), change(3, status, undoes=[1, 2])]
    assert [spent(trail, n) for n in (1, 2, 3)] == [True, True, False]


def test_a_not_applied_undo_spends_nothing() -> None:
    assert spent([change(1), change(2, "not_applied", undoes=[1])], 1) is False


def test_rt1_after_undo_and_redo_the_change_is_not_undone_but_its_undo_is_spent() -> None:
    """RT-1: 1 adds, 2 undoes it, 3 redoes it. 1 reads not undone (its entry is back) but spent: undoing 1 again
    (which would remove the entry a second time once 3 is undone) is refused; undo the redo (3) instead."""
    trail = [change(1), change(2, undoes=[1]), change(3, undoes=[2])]
    assert (of(trail, 1), spent(trail, 1)) == (NOT_UNDONE, True)
    assert (of(trail, 3), spent(trail, 3)) == (NOT_UNDONE, False)  # the one to undo instead


def test_rt2_after_undoing_the_redo_the_undo_is_spent_too() -> None:
    """RT-2: 1, 2 undoes 1, 3 redoes, 4 undoes the redo: 2 reads not undone (its effect holds again) but spent, so it
    is never undone a second time (which would insert a duplicate); undo 4 instead."""
    trail = [change(1), change(2, undoes=[1]), change(3, undoes=[2]), change(4, undoes=[3])]
    assert (of(trail, 2), spent(trail, 2)) == (NOT_UNDONE, True)
    assert (of(trail, 1), spent(trail, 1)) == ((True, cid(2)), True)
    assert (of(trail, 4), spent(trail, 4)) == (NOT_UNDONE, False)


def test_rt3_a_set_holding_a_change_and_its_redo_has_a_spent_member() -> None:
    """RT-3: 1, 2 undoes 1, 3 redoes: "this and every later change" from 1 picks 1 and 3; 1 is spent, so the set
    is refused (both inverses would remove the one entry)."""
    trail = [change(1), change(2, undoes=[1]), change(3, undoes=[2])]
    assert spent(trail, 1) is True
    assert spent(trail, 3) is False


def test_a_newer_record_after_a_change_cannot_tell_whether_its_undo_is_spent() -> None:
    trail = [change(1), change(2, undoes=[1]), change(3), newer(4, "applied")]
    assert [spent(trail, n) for n in (1, 2, 3, 4)] == [True, None, None, False]
    assert spent([change(1), newer(2, "not_applied")], 1) is False


def test_an_undone_newer_record_still_may_have_spent_an_earlier_change() -> None:
    """Its undo may have been the one undo of change 1 (then redone): spent cannot be told, though 1 is not undone."""
    trail = [change(1), newer(2, "applied"), change(3, undoes=[2])]
    assert (of(trail, 1), spent(trail, 1)) == (NOT_UNDONE, None)


def test_f5_m13_the_newest_newer_record_is_the_one_named() -> None:
    """Verifier F5 (M13): two newer records after a change; `by` names the newest."""
    trail = [change(1), newer(2), newer(3)]
    assert of(trail, 1) == (None, cid(3))


def test_f5_m16_a_record_read_beside_a_newer_outcome_is_judged_by_its_names() -> None:
    """Verifier F5 (M16): a change whose pending record this build reads beside a newer build's outcome (`newer` on
    the row, status unknown) has its `undoes` read: naming nothing, it leaves change 1 not undone and not spent."""
    later = dataclasses.replace(change(2, "unknown"), newer=True)
    assert (of([change(1), later], 1), spent([change(1), later], 1)) == (NOT_UNDONE, False)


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
def allowed_history(draw: st.DrawFn, *, policy: bool = True, names: int = 3) -> list[Node]:
    """A history the undo's own refusals allow (S-U2 B.2 item 7; W2c): a step adds a change, undoes a set of at most
    `names` changes each applied and, by the rule, not undone (an undone or cannot-tell change is refused) and, with
    the owner's `policy`, not spent (round 1: one undo per change), or settles an unknown or pending outcome
    (S0259)."""
    out: list[Node] = []
    for _ in range(draw(st.integers(1, 10))):
        step = draw(st.sampled_from(["add", "undo", "settle"]))
        if step == "undo" and out:
            answers = undone_of(listed_of(out))
            allowed = [
                i
                for i, n in enumerate(out, start=1)
                if n.status == "applied"
                and answers[cid(i)].state is False
                and (not policy or answers[cid(i)].spent is False)
            ]
            if allowed:
                chosen = draw(st.lists(st.sampled_from(allowed), min_size=1, max_size=names, unique=True))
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


def exact(history: Sequence[Node]) -> None:
    answers = undone_of(listed_of(history))
    for i, seen in enumerate(model(history), start=1):
        state = answers[cid(i)].state
        assert seen == ({True, False} if state is None else {state}), (i, history)


@settings(max_examples=600, deadline=None)
@given(allowed_history())
def test_exactness_over_the_histories_the_policy_allows_cannot_tell_means_the_worlds_disagree(
    history: list[Node],
) -> None:
    """Round 1: with one undo per change the chains are linear, so the three-valued pass is exact, sets included."""
    exact(history)


@settings(max_examples=600, deadline=None)
@given(allowed_history(policy=False, names=1))
def test_kleene_alone_is_exact_when_every_undo_names_one_change(history: list[Node]) -> None:
    """The verifier's F2: without the policy, still exact while each undo names one change (a tree of chains)."""
    exact(history)


def test_without_the_policy_a_set_undo_of_a_redo_and_a_re_undo_is_where_the_pass_cannot_tell() -> None:
    """Why the policy keeps it exact (round 1's F2 history, now refused: 4 undoes the spent change 1): the cut-off
    undo 6 of 3 and 4 leaves 1 undone either way, yet the pass says cannot tell."""
    history = [
        Node("applied", frozenset()),
        Node("applied", frozenset({1})),
        Node("applied", frozenset({2})),
        Node("applied", frozenset({1})),
        Node("not_applied", frozenset()),
        Node("unknown", frozenset({3, 4})),
    ]
    assert model(history)[0] == {True}
    assert of(listed_of(history), 1) == (None, cid(4))
    assert spent(listed_of(history[:3]), 1) is True  # the policy refuses step 4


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
            assert answers[got.by].state is False  # a yes vote: applied and not undone


# -- the ledger's entries (round 1, the data-safety red team's effect model) -----------------------------------------


def effect(n: int, history: Sequence[Node]) -> dict[int, int]:
    """What change `n` did to the ledger: an add puts its entry in (+1), an undo applies the negation of what each
    change it names did."""
    node = history[n - 1]
    if not node.undoes:
        return {n: 1}
    out: dict[int, int] = {}
    for t in node.undoes:
        for k, v in effect(t, history).items():
            out[k] = out.get(k, 0) - v
    return out


@settings(max_examples=600, deadline=None)
@given(st.lists(st.tuples(st.booleans(), st.lists(st.integers(0, 50), min_size=1, max_size=3)), max_size=10))
def test_with_the_policy_not_undone_means_its_effect_is_in_the_ledger_and_no_entry_is_doubled(
    steps: list[tuple[bool, list[int]]],
) -> None:
    """Every change applied; an undo names changes the rule and the policy allow (not undone, not spent). Then each
    change the rule calls not undone has its effect in the ledger, each one it calls undone has it reversed, and no
    entry is ever in twice or removed twice (RT-1, RT-2, RT-3 must not pass)."""
    history: list[Node] = []
    ledger: dict[int, int] = {}
    for undo, picks in steps:
        answers = undone_of(listed_of(history))
        allowed = [
            i for i in range(1, len(history) + 1) if answers[cid(i)].state is False and answers[cid(i)].spent is False
        ]
        if undo and allowed:
            history.append(Node("applied", frozenset(allowed[p % len(allowed)] for p in picks)))
        else:
            history.append(Node("applied", frozenset()))
        for k, v in effect(len(history), history).items():
            ledger[k] = ledger.get(k, 0) + v
        assert all(v in (0, 1) for v in ledger.values()), history
    answers = undone_of(listed_of(history))
    for n in range(1, len(history) + 1):
        present = all((ledger.get(k, 0) == 1) == (v > 0) for k, v in effect(n, history).items())
        reversed_ = all((ledger.get(k, 0) == 1) == (v < 0) for k, v in effect(n, history).items())
        assert answers[cid(n)].state is (not present), (n, history)
        assert present or reversed_, (n, history)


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
