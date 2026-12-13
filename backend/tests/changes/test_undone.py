"""The one "undone" rule, pure (`app.changes.undone`; S0261, S-W2 part W2a, BL-0450; shared-layer §3.1, §3.3;
S-U2 B.2 item 7, T2; INV-13, INV-22).

Written from the spec, at the owner's scope of 2026-12-07 ("Undo once, no redo (Recommended)": each change undone once,
one at a time; an undo itself never undone): a change is **undone** when an applied undo names it; **cannot tell**
(None) when an undo naming it may have saved (`unknown`, `pending`) or a record by a newer Finzytrack lies after it
(its `undoes` not read), or the applied undo may itself have been undone (a record names it, or a newer record follows
it); a not-applied undo is ignored. A record this build never writes (naming several changes, naming an undo, naming a
change from a place not after it) makes what it names "cannot tell". `refused` says why Undo may not be offered:
`not_applied`, `not_settled`, `newer`, `an_undo`, `undone`, `cannot_tell`. The order is the trail's place (`seq`, then
the change id), never the clock.

The property tests check the rule against an independent model: every way the unknown outcomes (and a newer record's
`undoes`) could have gone is a world, where "undone" is plain two-valued logic over any history (an undo of an undo
included, as a newer build might write). The rule's yes or no must hold in every world (soundness); over the histories
the scope allows (each undo names one change whose Undo is offered; outcomes settle later), "cannot tell" must mean
the worlds disagree (exactness); and, against the ledger's entries, not undone means the change's effect is in the
ledger and no entry is ever doubled.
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


def refused(listed: Sequence[Listed], n: int) -> str | None:
    """Why Undo may not be offered for change `n` (None: it may)."""
    return undone_of(listed)[cid(n)].refused


# -- the rule's cases --------------------------------------------------------------------------------------------------


def test_a_change_no_record_names_is_not_undone_and_may_be_undone() -> None:
    trail = [change(1), change(2)]
    assert [(of(trail, n), refused(trail, n)) for n in (1, 2)] == [(NOT_UNDONE, None), (NOT_UNDONE, None)]


def test_an_applied_undo_undoes_what_it_names_and_is_named_by() -> None:
    trail = [change(1), change(2, undoes=[1])]
    assert (of(trail, 1), refused(trail, 1)) == ((True, cid(2)), "undone")


def test_an_undo_cannot_be_undone() -> None:
    """The owner's scope: an undo itself is never undone (re-apply, or ask the agent again)."""
    trail = [change(1), change(2, undoes=[1])]
    assert (of(trail, 2), refused(trail, 2)) == (NOT_UNDONE, "an_undo")


def test_a_not_applied_undo_is_ignored() -> None:
    trail = [change(1), change(2, "not_applied", undoes=[1])]
    assert (of(trail, 1), refused(trail, 1)) == (NOT_UNDONE, None)
    assert refused(trail, 2) == "not_applied"


@pytest.mark.parametrize("status", ["unknown", "pending"])
def test_an_undo_whose_outcome_is_not_known_cannot_tell(status: str) -> None:
    trail = [change(1), change(2, status, undoes=[1])]
    assert (of(trail, 1), refused(trail, 1)) == ((None, cid(2)), "cannot_tell")
    assert refused(trail, 2) == "not_settled"


def test_after_a_cut_off_undo_was_not_saved_another_applied_undo_undoes_it() -> None:
    """Settling told the first undo "not saved", so a second undo was made and saved."""
    trail = [change(1), change(2, "not_applied", undoes=[1]), change(3, undoes=[1])]
    assert of(trail, 1) == (True, cid(3))


@pytest.mark.parametrize(
    ("status", "why"), [("not_applied", "not_applied"), ("unknown", "not_settled"), ("pending", "not_settled")]
)
def test_a_change_not_known_to_be_saved_is_not_offered_undo(status: str, why: str) -> None:
    assert refused([change(1, status)], 1) == why


# -- the extras the scope dropped cannot be made (round 1's RT-1 to RT-3) ----------------------------------------------


def test_rt1_rt2_a_redo_cannot_be_made_since_an_undo_is_refused() -> None:
    """RT-1 and RT-2 begin with a redo (an undo of the undo 2): Undo of 2 is refused, so neither chain exists; and
    undoing 1 again is refused since it is undone."""
    trail = [change(1), change(2, undoes=[1])]
    assert (refused(trail, 2), refused(trail, 1)) == ("an_undo", "undone")


def test_rt3_a_set_cannot_be_made_and_a_record_naming_several_changes_cannot_tell() -> None:
    """RT-3 is one undo of several changes: W2c takes one change id; a record naming several (never written by this
    build) makes each "cannot tell"."""
    trail = [change(1), change(2), change(3, undoes=[1, 2])]
    assert (of(trail, 1), of(trail, 2)) == ((None, cid(3)), (None, cid(3)))


def test_a_record_naming_an_undo_makes_the_undo_and_its_change_cannot_tell() -> None:
    """Never written by this build (a newer one might redo): 3 names the undo 2, so 2 may be undone, and so 1."""
    trail = [change(1), change(2, undoes=[1]), change(3, undoes=[2])]
    assert (of(trail, 2), of(trail, 1)) == ((None, cid(3)), (None, cid(2)))


def test_a_not_applied_record_naming_the_undo_changes_nothing() -> None:
    trail = [change(1), change(2, undoes=[1]), change(3, "not_applied", undoes=[2])]
    assert of(trail, 1) == (True, cid(2))


# -- records by a newer Finzytrack -------------------------------------------------------------------------------------


@pytest.mark.parametrize("status", ["applied", "unknown", "pending"])
def test_a_newer_record_after_a_change_cannot_tell_whether_it_undid_it(status: str) -> None:
    trail = [change(1), change(2), newer(3, status)]
    assert [of(trail, n) for n in (1, 2)] == [(None, cid(3)), (None, cid(3))]


def test_a_newer_record_after_an_undo_may_have_undone_it() -> None:
    trail = [change(1), change(2, undoes=[1]), newer(3, "applied")]
    assert of(trail, 1) == (None, cid(3))


def test_a_newer_record_before_the_undo_leaves_the_change_undone() -> None:
    trail = [change(1), newer(2, "applied"), change(3, undoes=[1])]
    assert of(trail, 1) == (True, cid(3))


def test_a_newer_record_not_applied_changes_nothing() -> None:
    trail = [change(1), change(2, undoes=[1]), change(3), newer(4, "not_applied")]
    assert (of(trail, 1), of(trail, 3)) == ((True, cid(2)), NOT_UNDONE)


def test_the_newest_newer_record_is_the_one_named() -> None:
    """Round 1's F5 (M13): two newer records after a change; `by` names the newest."""
    assert of([change(1), newer(2), newer(3)], 1) == (None, cid(3))


def test_a_newer_records_own_change_is_refused_as_newer() -> None:
    assert refused([newer(1, "applied")], 1) == "newer"


# -- S0300 (BL-0465): the two causes of "cannot tell" are told apart -------------------------------------------------


@pytest.mark.parametrize("status", ["applied", "unknown", "pending"])
def test_s0300_a_newer_record_alone_after_a_change_is_newer_after(status: str) -> None:
    """Owner, 2026-12-08 (S0267 policy 4): "Specific reason now (Cleanest)". Must not pass: the cut-off text
    (`cannot_tell`) for a change whose only unknown is a newer Finzytrack's later record."""
    trail = [change(1), change(2), newer(3, status)]
    assert [refused(trail, n) for n in (1, 2)] == ["newer_after", "newer_after"]


def test_s0300_an_applied_undo_before_a_newer_record_is_newer_after() -> None:
    """The undo 2 is saved; only the newer record 3 may have undone it (a newer build may redo)."""
    trail = [change(1), change(2, undoes=[1]), newer(3, "applied")]
    assert (of(trail, 1), refused(trail, 1)) == ((None, cid(3)), "newer_after")


@pytest.mark.parametrize("status", ["unknown", "pending"])
def test_s0300_a_cut_off_undo_and_a_newer_record_after_it_stay_cannot_tell(status: str) -> None:
    """@regression-guard (passes on base, which says `cannot_tell` for every cause). Must not pass: "open it in the
    newer Finzytrack" while this build's own undo of it is cut off (the newer build cannot settle that either)."""
    trail = [change(1), change(2, status, undoes=[1]), newer(3, "applied")]
    assert refused(trail, 1) == "cannot_tell"


def test_s0300_a_record_naming_an_undo_before_a_newer_record_stays_cannot_tell() -> None:
    """@regression-guard: a cause other than the newer record keeps `cannot_tell`."""
    trail = [change(1), change(2, undoes=[1]), change(3, undoes=[2]), newer(4, "applied")]
    assert refused(trail, 1) == "cannot_tell"


def test_s0300_r1_f1_a_record_naming_two_changes_before_a_newer_record_stays_cannot_tell() -> None:
    """@regression-guard. Verifier round 1, F1 (kills dropping `regular` from `after_newer`): a record this build never
    writes is a cause of its own, so a newer record after it does not make the reason `newer_after`."""
    trail = [change(1), change(2), change(3, undoes=[1, 2]), newer(4, "applied")]
    assert [refused(trail, n) for n in (1, 2)] == ["cannot_tell", "cannot_tell"]


def test_s0300_r1_f1_a_record_naming_a_later_change_before_a_newer_record_stays_cannot_tell() -> None:
    """@regression-guard (F1)."""
    trail = [change(1, undoes=[2]), change(2), newer(3, "applied")]
    assert refused(trail, 2) == "cannot_tell"


def test_s0300_a_newer_record_before_the_change_says_nothing() -> None:
    """@regression-guard: only a newer record after the change counts."""
    trail = [newer(1, "applied"), change(2)]
    assert (of(trail, 2), refused(trail, 2)) == (NOT_UNDONE, None)


def test_s0300_the_changes_own_status_still_comes_first() -> None:
    """@regression-guard: `not_settled` before `newer_after`."""
    trail = [change(1, "pending"), newer(2, "applied")]
    assert refused(trail, 1) == "not_settled"


def test_undone_by_names_the_newest_applied_undo() -> None:
    """Round 2's V4 (mutant A, `min`): two applied undos of one change (never written by this build) link the newest."""
    assert of([change(1), change(2, undoes=[1]), change(3, undoes=[1])], 1) == (True, cid(3))


@pytest.mark.parametrize(("status", "why"), [("not_applied", "not_applied"), ("unknown", "not_settled")])
def test_a_newer_records_own_status_comes_before_newer(status: str, why: str) -> None:
    """Round 2's V4 (mutant F): a newer record's change not saved, or not known saved, says so first."""
    assert refused([newer(1, status)], 1) == why


def test_a_record_read_beside_a_newer_outcome_is_judged_by_its_names() -> None:
    """Round 1's F5 (M16): its pending record reads (only its outcome is newer), so its `undoes` is read: naming
    nothing, it leaves change 1 not undone."""
    later = dataclasses.replace(change(2, "unknown"), newer=True)
    assert of([change(1), later], 1) == NOT_UNDONE


# -- names this build never writes -------------------------------------------------------------------------------------


def test_a_record_naming_a_change_from_an_earlier_place_cannot_tell() -> None:
    trail = [change(4, undoes=[5]), change(5)]
    assert of(trail, 5) == (None, cid(4))


def test_a_record_naming_itself_cannot_tell() -> None:
    assert of([change(1, undoes=[1])], 1) == (None, cid(1))


def test_a_name_of_a_change_not_in_the_trail_is_ignored() -> None:
    trail = [change(2, undoes=[1])]
    assert list(undone_of(trail)) == [cid(2)]
    assert (of(trail, 2), refused(trail, 2)) == (NOT_UNDONE, "an_undo")


def test_the_order_is_the_trails_place_never_the_clock() -> None:
    """The undo at place 2 was made with a clock set back a day: it is still after change 1."""
    undo = change(2, undoes=[1])
    assert isinstance(undo.summary, Summary)
    undo = dataclasses.replace(undo, summary=dataclasses.replace(undo.summary, at=T0 - timedelta(days=1)))
    assert of([undo, change(1)], 1) == (True, cid(2))


def test_ties_on_place_are_ordered_by_change_id() -> None:
    """Two records at one place (never written by Finzytrack): the change id orders them, as the list does."""
    assert of([change(1, seq=1), change(2, undoes=[1], seq=1)], 1) == (True, cid(2))
    assert of([change(2, seq=1), change(1, undoes=[2], seq=1)], 2) == (None, cid(1))  # not after it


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
    """A history the owner's scope allows (W2c's refusals by `refused`): a step adds a change, undoes one change whose
    Undo is offered (`refused` None: applied, not an undo, not undone, not "cannot tell"), or settles an unknown or
    pending outcome (S0259)."""
    out: list[Node] = []
    for _ in range(draw(st.integers(1, 10))):
        step = draw(st.sampled_from(["add", "undo", "settle"]))
        if step == "undo" and out:
            answers = undone_of(listed_of(out))
            offered = [i for i in range(1, len(out) + 1) if answers[cid(i)].refused is None]
            if offered:
                out.append(Node(draw(st.sampled_from(STATUSES)), frozenset([draw(st.sampled_from(offered))])))
                continue
        if step == "settle":
            open_ = [i for i, n in enumerate(out) if n.status in ("unknown", "pending")]
            if open_:
                i = draw(st.sampled_from(open_))
                out[i] = Node(draw(st.sampled_from(["applied", "not_applied"])), out[i].undoes)
                continue
        out.append(Node(draw(st.sampled_from(STATUSES)), frozenset()))
    return out


@settings(max_examples=600, deadline=None)
@given(allowed_history())
def test_exactness_over_the_histories_the_scope_allows_cannot_tell_means_the_worlds_disagree(
    history: list[Node],
) -> None:
    answers = undone_of(listed_of(history))
    for i, seen in enumerate(model(history), start=1):
        state = answers[cid(i)].state
        assert seen == ({True, False} if state is None else {state}), (i, history)


@settings(max_examples=300, deadline=None)
@given(any_history())
def test_undone_by_is_a_later_change_naming_it_or_a_later_newer_record(history: list[Node]) -> None:
    answers = undone_of(listed_of(history))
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
@given(st.lists(st.tuples(st.booleans(), st.integers(0, 50)), max_size=12))
def test_in_scope_not_undone_means_its_effect_is_in_the_ledger_and_no_entry_is_doubled(
    steps: list[tuple[bool, int]],
) -> None:
    """Every change applied; an undo names one change whose Undo the rule offers. Then each change the rule calls not
    undone has its effect in the ledger, each one it calls undone has it reversed, and no entry is ever in twice or
    removed twice (round 1's RT-1, RT-2, RT-3 must not pass)."""
    history: list[Node] = []
    ledger: dict[int, int] = {}
    for undo, pick in steps:
        answers = undone_of(listed_of(history))
        offered = [i for i in range(1, len(history) + 1) if answers[cid(i)].refused is None]
        names = frozenset([offered[pick % len(offered)]]) if undo and offered else frozenset[int]()
        history.append(Node("applied", names))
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
