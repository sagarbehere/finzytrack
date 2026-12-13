"""The activity trail's bound and trim (S0244, BL-0410; shared-layer §3.2 "Bound"; INV-10, INV-13, INV-22).

Spec (the owner, 2026-12-05: "1000 changes, 256 MB (Recommended)"; the orchestrator's W1 and P1): the trail keeps the
newest `max_changes` changes and at most `max_bytes` of records, oldest first by the change's place (`seq`, never the
clock), the newest always; a change of this session is never deleted (so a repeat apply never answers "not applied"
for a saved change, S0238 round 2, R2-2); a trail that cannot be read whole is never trimmed (a record it cannot
read, an outcome alone, a marker it cannot tell); the outcome and the marker go first, the folder is synced, then the
pending record (a power loss never leaves an outcome alone, which is damaged); a record's leftover temporary file
`<record>.part` goes too; nothing else in the folder, and nothing in `set-aside/`, is touched. Every folder is the
test's own (INV-24).

The file tests run on every OS through the trail's form that OS uses (S0283, BL-0491): the POSIX form on macOS and
Linux, the Windows form on the Windows runner (the manual CI run's `backend-windows` job); a test that fails a call,
stops at one or reads their order takes this OS's form from `trail_faults.trail_logged`, which logs both forms' calls
in the same words.
"""

from __future__ import annotations

import errno
import os
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.platform.adapters.app_folder import AppFolder
from app.platform.adapters.trail_files import TrailFiles, marker_name, outcome_name, pending_name
from app.platform.plans import PlanCaller
from app.platform.trail import (
    OutcomeRecord,
    ScannedChange,
    TrailPolicy,
    TrailUnavailableError,
    TrimFacts,
    Unreadable,
    trim_facts,
    trimmed,
)
from tests.platform.test_trail import AT, pending
from tests.platform.trail_faults import folder_link, trail_logged

pytestmark = pytest.mark.inv("INV-13")

KEY = "0123456789abcdef"
SESSION = "s1"


def cid(n: int) -> str:
    return f"0193a8f0-0000-7abc-8def-{n:012d}"


def fact(n: int, *, seq: int | None = None, size: int = 10, tag: str = "s0-job", whole: bool = True) -> TrimFacts:
    return TrimFacts(cid(n), n if seq is None else seq, size, whole, tag)


def policy(changes: int = 1000, size: int = 10**9) -> TrailPolicy:
    return TrailPolicy(max_changes=changes, max_bytes=size)


# -- the choice (pure) ------------------------------------------------------------------------------------------------


@settings(max_examples=300, deadline=None)
@given(
    sizes=st.lists(st.integers(min_value=1, max_value=50), min_size=2, max_size=30),
    pairs=st.lists(st.tuples(st.integers(0, 29), st.integers(1, 29)), max_size=10),
    changes=st.integers(min_value=1, max_value=30),
    limit=st.integers(min_value=1, max_value=600),
    ours_from=st.integers(0, 30),
)
def test_an_undos_record_is_never_trimmed_while_the_change_it_undoes_is_kept(
    sizes: list[int], pairs: list[tuple[int, int]], changes: int, limit: int, ours_from: int
) -> None:
    """@regression-guard (it holds on the base; S0276's policy 5 rests on it): an undo is always placed after the
    change it undoes, and the trim keeps the newest run, so an undo's record is never deleted while its change's is
    kept, this session's changes being the newest (the other way round is policy 5 (a), accepted: the undo's row then
    says only "Undo 1 change.")."""
    n = len(sizes)
    facts = [fact(i, size=sizes[i], tag="s1-job" if i >= ours_from else "s0-job") for i in range(n)]
    gone = trimmed(facts, policy(changes, limit), SESSION)
    assert gone is not None
    deleted = set(gone)
    for c, after in pairs:
        u = c + after
        if c < n and u < n and cid(u) in deleted:
            assert cid(c) in deleted


def test_the_defaults_are_the_owners_1000_changes_and_256_mb() -> None:
    assert TrailPolicy() == TrailPolicy(max_changes=1000, max_bytes=256_000_000)


@pytest.mark.parametrize("bad", [{"max_changes": 0}, {"max_changes": -1}, {"max_bytes": -1}])
def test_a_bound_that_keeps_nothing_is_refused(bad: dict[str, int]) -> None:
    with pytest.raises(ValueError, match="bound"):
        TrailPolicy(**bad)


def test_within_the_bound_nothing_is_deleted() -> None:
    assert trimmed([fact(1), fact(2), fact(3)], policy(changes=3, size=30), SESSION) == ()
    assert trimmed([], policy(changes=1), SESSION) == ()


def test_the_newest_changes_by_place_are_kept_and_the_older_deleted_oldest_first() -> None:
    """The change ids run against the places (the scan's order is the ids'): the place decides, never the id."""
    facts = [fact(1, seq=5), fact(2, seq=4), fact(3, seq=3), fact(4, seq=2), fact(5, seq=1)]
    assert trimmed(facts, policy(changes=3), SESSION) == (cid(5), cid(4))
    assert trimmed(facts, policy(changes=4), SESSION) == (cid(5),)
    assert trimmed(facts, policy(changes=1), SESSION) == (cid(5), cid(4), cid(3), cid(2))


@pytest.mark.parametrize(("limit", "kept"), [(19, 1), (20, 2), (21, 2), (29, 2), (30, 3)])
def test_the_bytes_kept_never_pass_the_bound(limit: int, kept: int) -> None:
    facts = [fact(1), fact(2), fact(3)]  # 10 bytes each; the newest is place 3
    gone = trimmed(facts, policy(size=limit), SESSION)
    assert gone == tuple(cid(n) for n in range(1, 4 - kept))


def test_the_newest_change_is_always_kept_whatever_its_size() -> None:
    assert trimmed([fact(1), fact(2, size=500)], policy(changes=1, size=10), SESSION) == (cid(1),)
    assert trimmed([fact(1, size=500)], policy(changes=1, size=0), SESSION) == ()


def test_the_kept_changes_are_the_newest_run_never_an_older_one_past_a_gap() -> None:
    """A small older change behind a large one is not kept: the trim deletes oldest first, so every kept change has
    every later change of the trail beside it (S-W2's undo maps a change through the later ones)."""
    facts = [fact(1, size=1), fact(2, size=100), fact(3, size=5)]
    assert trimmed(facts, policy(size=50), SESSION) == (cid(1), cid(2))


def test_a_change_of_this_session_is_never_deleted() -> None:
    """R2-2 (S0238 round 2): a repeat apply of a plan this session issued answers `not_applied` when its change has
    no record; so a change whose save's record name carries this session is never trimmed, whatever the bound."""
    facts = [fact(1, tag="s1-a"), fact(2), fact(3, tag="s1-b"), fact(4, tag="s1-c")]
    assert trimmed(facts, policy(changes=1), SESSION) == (cid(2),)


def test_a_session_whose_name_only_starts_alike_is_another_session() -> None:
    facts = [fact(1, tag="s10-a"), fact(2, tag="s1x-b"), fact(3, tag="s1-c")]
    assert trimmed(facts, policy(changes=1), SESSION) == (cid(1), cid(2))


def test_a_trail_not_read_whole_is_never_trimmed() -> None:
    facts = [fact(1), fact(2, whole=False), fact(3), fact(4)]
    assert trimmed(facts, policy(changes=1), SESSION) is None
    assert trimmed([fact(1, whole=False)], policy(), SESSION) is None  # even within the bound: nothing at all


def test_equal_places_are_ordered_by_change_id() -> None:
    """Two changes can share a place only after a damaged pending record was set aside (S0240 round 4); the order
    between them is fixed, never the scan's."""
    facts = [fact(2, seq=7), fact(1, seq=7), fact(3, seq=8)]
    assert trimmed(facts, policy(changes=2), SESSION) == (cid(1),)
    assert trimmed(list(reversed(facts)), policy(changes=2), SESSION) == (cid(1),)


# -- S0317 (data-safety red team RT-1): an AI's change waiting for a look -------------------------------------------


def look(n: int, **over: object) -> TrimFacts:
    return TrimFacts(cid(n), n, 10, True, "s0-job", look=True, **over)  # type: ignore[arg-type]


def test_s0317_an_ai_change_waiting_for_a_look_is_kept_past_the_bound_with_every_later_change() -> None:
    """ADR-0076 decision 4 and S-U2 D2: an agent's change that broke a reconciled balance and is not reviewed stays in
    Activity and on the band until a person looks; the kept run reaches back to it, so every later change stays beside
    it (the undo's chain and the outside rows read the run whole); older changes still go. Before S0317 the bound
    deleted it (cid(2) here) with the rest."""
    facts = [fact(1), look(2), fact(3), fact(4), fact(5)]
    assert trimmed(facts, policy(changes=2), SESSION) == (cid(1),)
    assert trimmed(facts, policy(size=15), SESSION) == (cid(1),)
    assert trimmed([look(1), look(2), fact(3), fact(4)], policy(changes=1), SESSION) == ()


def test_s0317_a_change_a_person_undid_no_longer_holds_the_run() -> None:
    """S0310 (BL-0525): the window's applied undo clears the flag, so that change no longer waits; an AI's undo does
    not (`clears` is set only for the window's applied undo: `trim_facts`)."""
    undo = TrimFacts(cid(5), 5, 10, True, "s0-job", clears=(cid(2),))
    assert trimmed([fact(1), look(2), fact(3), fact(4), undo], policy(changes=2), SESSION) == (cid(1), cid(2), cid(3))


AGENT = PlanCaller("agent", "Claude Desktop")
NOT_SAVED = OutcomeRecord(cid(1), AT, "not_applied", "LEDGER_EXTERNALLY_CHANGED")


@pytest.mark.parametrize(
    ("change", "waits"),
    [
        pytest.param(
            ScannedChange(cid(1), pending(seq=4, applier=AGENT), None, False), True, id="agent, outcome not yet"
        ),
        pytest.param(
            ScannedChange(cid(1), pending(seq=4, applier=AGENT), OutcomeRecord(cid(1), AT, "applied", None), False),
            True,
            id="agent, applied",
        ),
        pytest.param(
            ScannedChange(cid(1), pending(seq=4, applier=AGENT), OutcomeRecord(cid(1), AT, "unknown", None), False),
            True,
            id="agent, unknown",
        ),
        pytest.param(
            ScannedChange(cid(1), pending(seq=4, applier=PlanCaller("assistant")), None, False), True, id="assistant"
        ),
        pytest.param(ScannedChange(cid(1), pending(seq=4, applier=AGENT), None, True), False, id="reviewed"),
        pytest.param(ScannedChange(cid(1), pending(seq=4, applier=AGENT), NOT_SAVED, False), False, id="not saved"),
        pytest.param(ScannedChange(cid(1), pending(seq=4), None, False), False, id="the window saved it"),
        pytest.param(
            ScannedChange(cid(1), pending(seq=4, applier=AGENT, breaks_reconciled=()), None, False),
            False,
            id="broke nothing",
        ),
        pytest.param(
            ScannedChange(cid(1), pending(seq=4, applier=AGENT, breaks_reconciled=None), None, False),
            False,
            id="plan not checked",
        ),
    ],
)
def test_s0317_what_waits_for_a_look(change: ScannedChange, waits: bool) -> None:
    assert trim_facts(change).look is waits


@pytest.mark.parametrize(
    ("applier", "status", "clears"),
    [
        (PlanCaller("window"), "applied", (cid(9),)),
        (PlanCaller("window"), "unknown", ()),
        (PlanCaller("window"), "not_applied", ()),
        (AGENT, "applied", ()),
    ],
)
def test_s0317_only_the_windows_applied_undo_clears(applier: PlanCaller, status: str, clears: tuple[str, ...]) -> None:
    undo = pending(seq=4, applier=applier, undoes=(cid(9),), breaks_reconciled=())
    outcome = OutcomeRecord(cid(1), AT, status, None)  # type: ignore[arg-type]
    assert trim_facts(ScannedChange(cid(1), undo, outcome, True)).clears == clears


GOOD = pending(change_id=cid(1), seq=4, journal_tag="s0-job")
DONE = OutcomeRecord(cid(1), AT, "applied", None)


@pytest.mark.parametrize(
    ("change", "whole"),
    [
        pytest.param(ScannedChange(cid(1), GOOD, DONE, True, 123), True, id="pending, outcome, marker"),
        pytest.param(ScannedChange(cid(1), GOOD, None, False, 123), True, id="pending alone"),
        pytest.param(ScannedChange(cid(1), Unreadable(), DONE, False, 123), False, id="a damaged pending record"),
        pytest.param(ScannedChange(cid(1), Unreadable(passing=True), None, False), False, id="a pending read failing"),
        pytest.param(ScannedChange(cid(1), GOOD, Unreadable(), False, 123), False, id="a damaged outcome"),
        pytest.param(ScannedChange(cid(1), GOOD, Unreadable(passing=True), False), False, id="an outcome read failing"),
        pytest.param(ScannedChange(cid(1), None, DONE, False, 123), False, id="an outcome alone"),
        pytest.param(ScannedChange(cid(1), GOOD, DONE, None, 123), False, id="a marker that cannot be told"),
    ],
)
def test_what_the_trim_knows_of_a_change(change: ScannedChange, whole: bool) -> None:
    f = trim_facts(change)
    assert (f.change_id, f.size, f.whole) == (cid(1), change.size, whole)
    if whole:
        assert (f.seq, f.tag) == (4, "s0-job")


# -- the files --------------------------------------------------------------------------------------------------------


@pytest.fixture
def app(tmp_path: Path) -> AppFolder:
    folder = tmp_path / "app-local-data"
    folder.mkdir(mode=0o700)
    return AppFolder.of(folder)


def activity(app: AppFolder) -> Path:
    return app.path / "local" / KEY / "activity"


def recorded(app: AppFolder, *ns: int, outcome: bool = True, marker: bool = False) -> TrailFiles:
    trail = TrailFiles(app)
    for n in ns:
        trail.write_pending(KEY, pending(change_id=cid(n), seq=n))
        if outcome:
            trail.write_outcome(KEY, OutcomeRecord(cid(n), AT, "applied", None))
        if marker:
            (activity(app) / marker_name(cid(n))).write_bytes(b"")
    return trail


def names(app: AppFolder) -> set[str]:
    return set(os.listdir(activity(app)))


def test_the_trim_deletes_every_file_of_the_named_changes_and_nothing_else(app: AppFolder) -> None:
    trail = recorded(app, 1, 2, 3, marker=True)
    (activity(app) / "notes.txt").write_bytes(b"mine")
    aside = activity(app) / "set-aside" / cid(9)
    aside.mkdir(parents=True)
    (aside / pending_name(cid(9))).write_bytes(b"x")
    assert trail.trim(KEY, (cid(1), cid(2))) == (2, 0)
    assert names(app) == {pending_name(cid(3)), outcome_name(cid(3)), marker_name(cid(3)), "notes.txt", "set-aside"}
    assert os.listdir(aside) == [pending_name(cid(9))]


def test_the_scan_tells_each_changes_size_in_bytes(app: AppFolder) -> None:
    trail = recorded(app, 1)
    recorded(app, 2, outcome=False)
    got = trail.scan(KEY, lambda c: (c.change_id, c.size))
    assert not isinstance(got, Unreadable)
    sizes = dict(got)
    folder = activity(app)
    one = (folder / pending_name(cid(1))).stat().st_size + (folder / outcome_name(cid(1))).stat().st_size
    assert sizes == {cid(1): one, cid(2): (folder / pending_name(cid(2))).stat().st_size}


def test_outcomes_and_markers_go_then_the_folder_is_synced_then_the_pending_records(app: AppFolder) -> None:
    """F-B: two removals in one folder are ordered on disk only by a sync between them; without it a power loss
    could keep an outcome whose pending record is gone (damaged: the list refuses)."""
    recorded(app, 1, 2, marker=True)
    trail, calls = trail_logged(app)
    trail.trim(KEY, (cid(1), cid(2)))
    log = [c for c in calls if c.startswith(("remove", "sync"))]
    first = {f"remove {outcome_name(cid(n))}" for n in (1, 2)} | {f"remove {marker_name(cid(n))}" for n in (1, 2)}
    assert set(log[:4]) == first
    assert log[4] == "sync activity"
    assert set(log[5:7]) == {f"remove {pending_name(cid(1))}", f"remove {pending_name(cid(2))}"}
    assert log[7:] == ["sync activity"]


@pytest.mark.parametrize(
    "fail",
    [
        pytest.param(f"remove {outcome_name(cid(2))}", id="an outcome's removal"),
        pytest.param(f"remove {marker_name(cid(1))}", id="a marker's removal"),
        pytest.param("sync activity", id="the sync between"),
    ],
)
def test_a_failure_before_the_pending_records_go_deletes_no_pending_record(app: AppFolder, fail: str) -> None:
    recorded(app, 1, 2, marker=True)

    def no_space(step: str) -> None:
        if step == fail:
            raise OSError(errno.ENOSPC, "no space")

    trail, calls = trail_logged(app, before=no_space)
    with pytest.raises(TrailUnavailableError) as raised:
        trail.trim(KEY, (cid(1), cid(2)))
    assert raised.value.errno_name == "ENOSPC"
    assert fail in calls
    assert {pending_name(cid(1)), pending_name(cid(2))} <= names(app)
    assert not {f"remove {pending_name(cid(1))}", f"remove {pending_name(cid(2))}"} & set(calls)


class Crash(BaseException):
    """A stop at a chosen call (a power loss's software side)."""


def test_a_stop_while_the_pending_records_go_leaves_pending_records_alone_never_an_outcome(app: AppFolder) -> None:
    trail = recorded(app, 1, 2)

    def stop(step: str) -> None:
        if step == f"remove {pending_name(cid(2))}":
            raise Crash

    stopping, calls = trail_logged(app, before=stop)
    with pytest.raises(Crash):
        stopping.trim(KEY, (cid(1), cid(2)))
    assert f"remove {pending_name(cid(2))}" in calls
    got = trail.scan(KEY, lambda c: c)
    assert not isinstance(got, Unreadable)
    seen = {c.change_id: (c.pending, c.outcome) for c in got}
    assert set(seen) <= {cid(1), cid(2)}
    for p, o in seen.values():
        assert o is None  # never an outcome alone or beside a removed pending record
        assert p is not None


def test_leftover_record_parts_go_and_nothing_else_named_part(app: AppFolder) -> None:
    trail = recorded(app, 1)
    folder = activity(app)
    ours = [f"{pending_name(cid(5))}.part", f"{outcome_name(cid(6))}.part"]
    theirs = [
        "notes.part",
        f"{marker_name(cid(5))}.part",
        "0193A8F0-0000-7ABC-8DEF-000000000015.pending.json.part",  # no twin: the volume may fold case
        "not-an-id.pending.json.part",
        f"{pending_name(cid(5))}.part.part",
    ]
    for n in ours + theirs:
        (folder / n).write_bytes(b"torn")
    (folder / f"{pending_name(cid(7))}.part").mkdir()  # not a file: left, and no failure
    aside = folder / "set-aside" / cid(8)
    aside.mkdir(parents=True)
    (aside / f"{pending_name(cid(8))}.part").write_bytes(b"x")
    assert trail.trim(KEY, ()) == (0, 2)
    left = names(app)
    assert not set(ours) & left
    assert set(theirs) | {f"{pending_name(cid(7))}.part", pending_name(cid(1)), outcome_name(cid(1))} <= left
    assert os.listdir(aside) == [f"{pending_name(cid(8))}.part"]


def test_with_nothing_to_delete_the_trim_writes_nothing(app: AppFolder) -> None:
    recorded(app, 1)
    trail, calls = trail_logged(app)
    assert trail.trim(KEY, ()) == (0, 0)
    assert "list activity" in calls  # the trim ran to its listing
    assert not [c for c in calls if c.startswith(("make", "create", "write", "link", "rename", "remove", "sync"))]


def test_a_missing_folder_trims_nothing_and_makes_nothing(app: AppFolder) -> None:
    assert TrailFiles(app).trim(KEY, (cid(1),)) == (0, 0)
    assert os.listdir(app.path) == []


def test_a_folder_that_cannot_be_opened_refuses(app: AppFolder, tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (app.path / "local" / KEY).mkdir(parents=True)
    folder_link(app.path / "local" / KEY / "activity", elsewhere)
    with pytest.raises(TrailUnavailableError):
        TrailFiles(app).trim(KEY, (cid(1),))


def test_a_listing_that_fails_refuses_and_deletes_nothing(app: AppFolder) -> None:
    recorded(app, 1)

    def listing_fails(step: str) -> None:
        if step == "list activity":
            raise OSError(errno.EIO, "io")

    trail, calls = trail_logged(app, before=listing_fails)
    with pytest.raises(TrailUnavailableError):
        trail.trim(KEY, (cid(1),))
    assert "list activity" in calls
    assert names(app) == {pending_name(cid(1)), outcome_name(cid(1))}


@pytest.mark.parametrize("bad", ["x", "../x", "", "0193A8F0-0000-7ABC-8DEF-000000000001", "x" * 70])
def test_a_name_that_is_not_a_change_id_is_never_deleted(app: AppFolder, bad: str) -> None:
    recorded(app, 1)
    (activity(app) / "x.pending.json").write_bytes(b"other")
    assert TrailFiles(app).trim(KEY, (bad,)) == (0, 0)
    assert names(app) == {pending_name(cid(1)), outcome_name(cid(1)), "x.pending.json"}


def test_a_change_gone_meanwhile_is_no_failure(app: AppFolder) -> None:
    recorded(app, 1, 2)
    assert TrailFiles(app).trim(KEY, (cid(1), cid(3))) == (1, 0)
    assert names(app) == {pending_name(cid(2)), outcome_name(cid(2))}
