"""The Activity list's rules, pure (`app.changes.activity`; S0240; shared-layer §3.2 "Finding changes" and "Outside
changes in the timeline", §5 paging, §6 Activity; ADR-0073 decision 3; INV-13, INV-22; BL-0409).

Written from the spec: changes newest first, by their place in the trail (`seq`, never the clock: S0240 round 1, V2);
filters by account (one of the record's accounts is one of the names asked, exactly: S0250 hands in a subtree's
names, BL-0414), time (`since` inclusive, `until` exclusive), client (the proposer's or the applier's
claimed name), reviewed and entry (whether the change names a `content_hash` or `key_digest`, `Summary.names_entry`),
combined with AND; every change handed in has every record read (a trail with one that cannot be read is refused
before: S0240 round 2, the owner's "Fail closed"); an "Outside change, no Undo" row is derived where an applied record's
`pre_sha` is none of the shas the file may have since the last proof (an applied record proves; an `unknown` or
`pending` change adds its `post_sha`s only when every one of its files' `pre_sha`s is reachable; a `not_applied` one
changes nothing); outside rows only when no filter but the time is set; pages hold every row exactly once, forward and
back.
"""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.changes.activity import Filters, Line, page, reviewed_of, select, timeline
from app.platform.engine import PreviewDelta
from app.platform.plans import PlanCaller
from app.platform.trail import TrailPolicy, TrimFacts, trimmed
from app.workspaces.applies import FileChange, Listed, Summary

pytestmark = [pytest.mark.inv("INV-13"), pytest.mark.inv("INV-22"), pytest.mark.op("changes.list")]

T0 = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
WINDOW = PlanCaller("window")
CLAUDE = PlanCaller("agent", "Claude Desktop", "conv-1")
MAIN = "/L/main.beancount"
OTHER = "/L/2026.beancount"
D1 = "d" * 64
C1 = "c" * 64


def sha(n: int) -> str:
    return f"{n:064x}"


def cid(n: int) -> str:
    return f"0193a8f0-0000-7abc-8def-{n:012d}"


def change(
    n: int,
    *,
    status: str = "applied",
    files: tuple[tuple[str, int, int], ...] = ((MAIN, 0, 0),),
    accounts: tuple[str, ...] = ("Assets:Cash", "Expenses:Food"),
    proposer: PlanCaller = WINDOW,
    applier: PlanCaller = WINDOW,
    names: bool | None = None,
    marker: bool | None = False,
    at: datetime | None = None,
    seq: int | None = None,
) -> Listed:
    """Change `n`, the `n`th in the trail (`seq`), made at T0 + n minutes, writing each file from sha `pre` to sha
    `post`; `names`: whether it names the entry the list was asked for."""
    when = at if at is not None else T0 + timedelta(minutes=n)
    summary = Summary(
        at=when,
        proposer=proposer,
        applier=applier,
        reason=None,
        summary="Add 1 transaction.",
        accounts=accounts,
        net_effect=(PreviewDelta("Assets:Cash", "USD", "-4.50"),),
        breaks=0,
        entries=1,
        names_entry=names,
        files=tuple(FileChange(p, sha(a), sha(b)) for p, a, b in files),
    )
    place = seq if seq is not None else n
    return Listed(cid(n), status, None, place, marker, summary)  # pyright: ignore[reportArgumentType]


def ids(lines: list[Line]) -> list[str]:
    return [line.id for line in lines]


def changes_of(lines: list[Line]) -> list[str]:
    return [line.change.change_id for line in lines if line.change is not None]


def outside(lines: list[Line]) -> list[Line]:
    return [line for line in lines if line.outside is not None]


# -- the order --------------------------------------------------------------------------------------------------------


def test_changes_are_listed_newest_first_by_their_place_in_the_trail() -> None:
    lines = timeline(
        [change(1, files=((MAIN, 0, 1),)), change(3, files=((MAIN, 2, 3),)), change(2, files=((MAIN, 1, 2),))]
    )
    assert changes_of(lines) == [cid(3), cid(2), cid(1)]
    assert outside(lines) == []


def test_the_order_is_the_trails_never_the_clock() -> None:
    """S0240 round 1 (V2, rt3; the orchestrator's ruling): the clock stepped back between two saves; the list keeps
    the order they were saved in, and the unbroken chain claims no outside change."""
    a = change(1, files=((MAIN, 0, 1),), at=T0 + timedelta(minutes=60))
    b = change(2, files=((MAIN, 1, 2),), at=T0 + timedelta(minutes=59))
    lines = timeline([b, a])
    assert changes_of(lines) == [cid(2), cid(1)]
    assert outside(lines) == []


# -- the filters ------------------------------------------------------------------------------------------------------


def test_no_filter_selects_everything() -> None:
    lines = timeline([change(1), change(2, files=((MAIN, 0, 0),))])
    assert select(lines, Filters()) == lines


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        pytest.param(Filters(accounts=frozenset({"Expenses:Food"})), [2, 1], id="account exact"),
        pytest.param(Filters(accounts=frozenset({"Expenses"})), [], id="a parent is not the account"),
        pytest.param(Filters(accounts=frozenset({"Expenses:Food:Dining"})), [3], id="a child is its own account"),
        pytest.param(
            Filters(accounts=frozenset({"Expenses:Food", "Expenses:Food:Dining"})), [3, 2, 1], id="any of the names"
        ),
        pytest.param(Filters(accounts=frozenset()), [], id="no names select nothing, never everything"),
        pytest.param(Filters(client="Claude Desktop"), [3, 2], id="client as proposer or applier"),
        pytest.param(Filters(client="claude desktop"), [], id="client exactly"),
        pytest.param(Filters(since=T0 + timedelta(minutes=2)), [3, 2], id="since inclusive"),
        pytest.param(Filters(until=T0 + timedelta(minutes=2)), [1], id="until exclusive"),
        pytest.param(
            Filters(since=T0 + timedelta(minutes=2), until=T0 + timedelta(minutes=3)), [2], id="since and until"
        ),
        pytest.param(Filters(entry=D1), [2, 1], id="every change that names the entry"),
        pytest.param(
            Filters(accounts=frozenset({"Expenses:Food"}), client="Claude Desktop"), [2], id="filters combine with and"
        ),
    ],
)
def test_each_filter_selects_the_changes_it_names(filters: Filters, expected: list[int]) -> None:
    lines = timeline(
        [
            change(1, names=True, files=((MAIN, 0, 1),)),
            change(2, proposer=CLAUDE, names=True, files=((MAIN, 1, 2),)),
            change(3, applier=CLAUDE, accounts=("Expenses:Food:Dining",), files=((MAIN, 2, 3),)),
        ]
    )
    assert changes_of(select(lines, filters)) == [cid(n) for n in expected]


def test_find_by_entry_lists_every_change_that_names_it_never_one() -> None:
    """The orchestrator's note (S0234/S0236): one key digest can name two rows (entries written alike; a plugin's copy
    keeps its source's digest), so two changes may hold it, and both are listed."""
    lines = timeline([change(1, names=True), change(2, names=True, files=((MAIN, 0, 0),))])
    assert len(select(lines, Filters(entry=D1))) == 2


@pytest.mark.parametrize(
    ("applier", "marker", "reviewed"),
    [
        pytest.param(WINDOW, False, True, id="the window applied it"),
        pytest.param(WINDOW, None, True, id="the window applied it, a marker that cannot be told"),
        pytest.param(CLAUDE, False, False, id="an agent applied it"),
        pytest.param(CLAUDE, True, True, id="an agent applied it and it was marked"),
        pytest.param(CLAUDE, None, None, id="an agent applied it and its marker cannot be told"),
    ],
)
def test_reviewed_is_the_windows_apply_or_the_marker(
    applier: PlanCaller, marker: bool | None, reviewed: bool | None
) -> None:
    assert reviewed_of(change(1, applier=applier, marker=marker)) is reviewed


def test_not_reviewed_lists_every_change_not_known_reviewed() -> None:
    """D1's "Not reviewed" never hides a change: `reviewed: false` takes the ones that cannot be told too."""
    lines = timeline(
        [
            change(1, applier=CLAUDE, marker=False, files=((MAIN, 0, 1),)),
            change(2, applier=CLAUDE, marker=None, files=((MAIN, 1, 2),)),
            change(3, applier=CLAUDE, marker=True, files=((MAIN, 2, 3),)),
            change(4, applier=WINDOW, files=((MAIN, 3, 4),)),
        ]
    )
    assert changes_of(select(lines, Filters(reviewed=False))) == [cid(2), cid(1)]
    assert changes_of(select(lines, Filters(reviewed=True))) == [cid(4), cid(3)]


# -- outside changes --------------------------------------------------------------------------------------------------


def test_a_broken_sha_chain_is_an_outside_change_between_the_two_records() -> None:
    lines = timeline([change(1, files=((MAIN, 0, 1),)), change(2, files=((MAIN, 7, 8),))])
    assert ids(lines)[0] == cid(2)
    row = lines[1]
    assert row.outside is not None
    assert [(f.path, f.last_change) for f in row.outside.files] == [(MAIN, cid(1))]
    assert row.outside.next_change == cid(2)
    assert lines[2].id == cid(1)


def test_an_unbroken_chain_has_no_outside_change() -> None:
    lines = timeline(
        [change(1, files=((MAIN, 0, 1),)), change(2, files=((MAIN, 1, 2),)), change(3, files=((OTHER, 5, 6),))]
    )
    assert outside(lines) == []


def test_the_first_record_of_a_file_starts_its_chain() -> None:
    assert outside(timeline([change(1, files=((MAIN, 4, 5),))])) == []


def test_a_change_not_applied_left_the_file_as_it_was() -> None:
    lines = timeline(
        [
            change(1, files=((MAIN, 0, 1),)),
            change(2, status="not_applied", files=((MAIN, 1, 2),)),
            change(3, files=((MAIN, 1, 3),)),
        ]
    )
    assert outside(lines) == []


def test_a_change_not_applied_whose_file_had_changed_shows_the_break_at_the_next_applied_change() -> None:
    lines = timeline(
        [
            change(1, files=((MAIN, 0, 1),)),
            change(2, status="not_applied", files=((MAIN, 7, 8),)),  # LEDGER_EXTERNALLY_CHANGED, say
            change(3, files=((MAIN, 7, 9),)),
        ]
    )
    rows = outside(lines)
    assert len(rows) == 1
    assert rows[0].outside is not None
    assert rows[0].outside.next_change == cid(3)
    assert [f.last_change for f in rows[0].outside.files] == [cid(1)]


@pytest.mark.parametrize("status", ["unknown", "pending"])
@pytest.mark.parametrize("then", [1, 2], ids=["at its pre", "at its post"])
def test_a_change_that_cannot_be_told_leaves_its_file_at_either_sha(status: str, then: int) -> None:
    lines = timeline(
        [
            change(1, files=((MAIN, 0, 1),)),
            change(2, status=status, files=((MAIN, 1, 2),)),
            change(3, files=((MAIN, then, 3),)),
        ]
    )
    assert outside(lines) == []


def test_after_a_change_that_cannot_be_told_another_sha_is_still_an_outside_change() -> None:
    lines = timeline(
        [
            change(1, files=((MAIN, 0, 1),)),
            change(2, status="unknown", files=((MAIN, 1, 2),)),
            change(3, files=((MAIN, 9, 3),)),
        ]
    )
    rows = outside(lines)
    assert len(rows) == 1
    assert rows[0].outside is not None
    assert rows[0].outside.next_change == cid(3)


def test_before_a_files_first_proof_nothing_is_excluded() -> None:
    """S0240 round 1's rule set: only an applied record proves the file's sha; before the first, any sha is possible."""
    for then in (0, 1, 5):
        lines = timeline([change(1, status="unknown", files=((MAIN, 0, 1),)), change(2, files=((MAIN, then, 2),))])
        assert outside(lines) == [], then


def test_only_an_applied_record_proves_its_pre_sha() -> None:
    """A record that was not applied, or cannot be told, read its `pre_sha` at its preview only; the save's gate proved
    only an applied one's. So an unknown record whose `pre_sha` is off claims no outside change by itself."""
    lines = timeline([change(1, files=((MAIN, 0, 1),)), change(2, status="unknown", files=((MAIN, 7, 8),))])
    assert outside(lines) == []


def test_two_files_broken_at_one_change_are_one_row_and_a_file_untouched_is_not_named() -> None:
    lines = timeline(
        [
            change(1, files=((MAIN, 0, 1), (OTHER, 10, 11))),
            change(2, files=((OTHER, 11, 12),)),
            change(3, files=((MAIN, 5, 6), (OTHER, 13, 14))),
        ]
    )
    rows = outside(lines)
    assert len(rows) == 1
    assert rows[0].outside is not None
    assert sorted((f.path, f.last_change) for f in rows[0].outside.files) == sorted([(MAIN, cid(1)), (OTHER, cid(2))])


@pytest.mark.parametrize("status", ["unknown", "pending"])
def test_ds_v2_a_change_that_cannot_be_told_adds_its_post_only_from_a_reachable_pre(status: str) -> None:
    """S0240 round 1 (DS V-2 High, rt5's shape): applied 0->1, an editor's edit 1->5, a change that cannot be told
    5->6, applied 6->7. Either the middle change saved (then its gate saw 5, not 1) or it did not (then the file was 1,
    not 6): an outside change both ways, certain, named after the last applied change (V5)."""
    lines = timeline(
        [
            change(1, files=((MAIN, 0, 1),)),
            change(2, status=status, files=((MAIN, 5, 6),)),
            change(3, files=((MAIN, 6, 7),)),
        ]
    )
    rows = outside(lines)
    assert len(rows) == 1
    out = rows[0].outside
    assert out is not None
    assert (out.next_change, [f.last_change for f in out.files]) == (cid(3), [cid(1)])


def test_v5_an_edit_seen_by_a_change_that_cannot_be_told_names_the_last_applied_change() -> None:
    lines = timeline(
        [
            change(1, files=((MAIN, 0, 1),)),
            change(2, status="unknown", files=((MAIN, 5, 6),)),
            change(3, files=((MAIN, 5, 7),)),
        ]
    )
    rows = outside(lines)
    assert len(rows) == 1
    assert rows[0].outside is not None
    assert [f.last_change for f in rows[0].outside.files] == [cid(1)]


def test_rt2_a_change_that_cannot_be_told_whose_pre_breaks_the_chain_still_shows_the_outside_change() -> None:
    lines = timeline(
        [
            change(1, files=((MAIN, 0, 1),)),
            change(2, status="unknown", files=((MAIN, 2, 3),)),
            change(3, files=((MAIN, 3, 4),)),
        ]
    )
    assert len(outside(lines)) == 1


def test_outside_rows_are_listed_with_no_filter_or_a_time_filter_only() -> None:
    lines = timeline([change(1, files=((MAIN, 0, 1),)), change(2, files=((MAIN, 5, 6),))])
    assert len(outside(select(lines, Filters()))) == 1
    assert len(outside(select(lines, Filters(since=T0 + timedelta(minutes=2))))) == 1  # by its later change's time
    assert outside(select(lines, Filters(until=T0 + timedelta(minutes=2)))) == []
    for filters in (
        Filters(accounts=frozenset({"Assets:Cash"})),
        Filters(accounts=frozenset()),
        Filters(client="x"),
        Filters(reviewed=False),
        Filters(entry=D1),
    ):
        assert outside(select(lines, filters)) == [], filters


# -- paging -----------------------------------------------------------------------------------------------------------


def walk_forward(lines: list[Line], limit: int) -> list[str]:
    seen: list[str] = []
    rows, _before, after = page(lines, None, limit)
    seen += ids(rows)
    while after:
        rows, before, after = page(lines, (rows[-1].key, True), limit)
        assert before
        seen += ids(rows)
    return seen


def walk_back(lines: list[Line], limit: int) -> list[str]:
    rows, _b, after = page(lines, None, limit)
    while after:  # to the last page
        rows, _b, after = page(lines, (rows[-1].key, True), limit)
    seen = ids(rows)
    before = bool(rows) and page(lines, (rows[0].key, False), limit)[0] != []
    while before:
        rows, before, after = page(lines, (rows[0].key, False), limit)
        assert after
        seen = ids(rows) + seen
    return seen


@settings(max_examples=60, deadline=None)
@given(
    shape=st.lists(st.sampled_from(["applied", "broken", "unknown", "same-time"]), max_size=25),
    limit=st.integers(1, 7),
)
def test_every_row_is_on_exactly_one_page_forward_and_back(shape: list[str], limit: int) -> None:
    listed: list[Listed] = []
    sha_now = 0
    for n, kind in enumerate(shape, start=1):
        if kind == "unknown":
            listed.append(change(n, status="unknown", files=((MAIN, sha_now, sha_now + 1),)))
            continue
        pre = sha_now if kind != "broken" else sha_now + 1000
        listed.append(change(n, files=((MAIN, pre, pre + 1),), at=T0 if kind == "same-time" else None))
        sha_now = pre + 1
    lines = timeline(listed)
    assert len({line.key for line in lines}) == len(lines)
    assert walk_forward(lines, limit) == ids(lines)
    assert walk_back(lines, limit) == ids(lines)


def test_a_first_page_has_no_earlier_page_and_the_last_none_after() -> None:
    lines = timeline([change(n, files=((MAIN, n - 1, n),)) for n in range(1, 6)])
    rows, before, after = page(lines, None, 2)
    assert (ids(rows), before, after) == ([cid(5), cid(4)], False, True)
    rows, before, after = page(lines, (rows[-1].key, True), 3)
    assert (ids(rows), before, after) == ([cid(3), cid(2), cid(1)], True, False)
    rows, before, after = page(lines, (rows[0].key, False), 3)
    assert (ids(rows), before, after) == ([cid(5), cid(4)], False, True)


def test_a_page_after_a_row_that_is_gone_starts_at_the_next_older_one() -> None:
    lines = timeline([change(n, files=((MAIN, n - 1, n),)) for n in range(1, 4)])
    gone = timeline([dataclasses.replace(change(2, files=((MAIN, 1, 2),)))])[0].key
    without = [line for line in lines if line.id != cid(2)]
    rows, _b, _a = page(without, (gone, True), 5)
    assert ids(rows) == [cid(1)]


def test_a_break_after_a_change_that_cannot_be_told_names_the_last_applied_change() -> None:
    """S0240 round 1 (V5; the fix round's survivor `untold-names-itself-last`): only an applied change is named as the
    one that last left the file, even when a change that cannot be told followed it from a reachable sha."""
    lines = timeline(
        [
            change(1, files=((MAIN, 0, 1),)),
            change(2, status="unknown", files=((MAIN, 1, 2),)),
            change(3, files=((MAIN, 9, 10),)),
        ]
    )
    rows = outside(lines)
    assert len(rows) == 1
    assert rows[0].outside is not None
    assert [f.last_change for f in rows[0].outside.files] == [cid(1)]


def test_r3_a_change_that_cannot_be_told_and_could_not_have_saved_one_file_saved_none() -> None:
    """S0240 round 2 (R3, V2-1, rt6): a save is all or nothing over its files (one gate over every pre_sha). The middle
    change's second file was not at its pre_sha, so it saved nothing, and its first file's post_sha is not one the file
    may have: the next applied change from it shows an outside change."""
    for second in ((OTHER, 7, 8), (OTHER, 12, 13)):
        lines = timeline(
            [
                change(1, files=((MAIN, 0, 1), (OTHER, 10, 11))),
                change(2, status="unknown", files=((MAIN, 1, 2), second)),
                change(3, files=((MAIN, 2, 3),)),
            ]
        )
        assert len(outside(lines)) == 1, second


def test_r3_a_change_that_cannot_be_told_with_every_pre_reachable_may_have_saved_every_file() -> None:
    lines = timeline(
        [
            change(1, files=((MAIN, 0, 1), (OTHER, 10, 11))),
            change(2, status="unknown", files=((MAIN, 1, 2), (OTHER, 11, 12))),
            change(3, files=((MAIN, 2, 3), (OTHER, 12, 13))),
        ]
    )
    assert outside(lines) == []  # must pass


def test_r3_a_file_before_its_first_proof_does_not_stop_a_change_that_cannot_be_told() -> None:
    lines = timeline(
        [
            change(1, files=((MAIN, 0, 1),)),
            change(2, status="unknown", files=((MAIN, 1, 2), (OTHER, 50, 51))),
            change(3, files=((MAIN, 2, 3),)),
        ]
    )
    assert outside(lines) == []


def test_v3_2_place_10_is_newer_than_place_9() -> None:
    """@regression-guard (S0240 round 3, the verifier's V3-2: the order key's fixed width had no test; a mutant
    writing the place unpadded, which sorts "10" below "9", lived)."""
    lines = timeline([change(n) for n in (1, 9, 10, 11)])
    assert changes_of(lines) == [cid(11), cid(10), cid(9), cid(1)]


def test_after_a_trim_the_outside_rule_holds_over_the_changes_kept() -> None:
    """S0244 (the verifier's V1): the trim moves a file's first proof later and never makes a break. Changes 1-5
    write one file, with an outside edit before change 2 and one before change 5; the bound keeps the newest 3: the
    edit before change 5 is still shown, the one before change 2 left with the trimmed changes, and change 3, now the
    file's first record, starts its chain (no false break)."""
    listed = [
        change(1, files=((MAIN, 0, 1),)),
        change(2, files=((MAIN, 9, 2),)),
        change(3, files=((MAIN, 2, 3),)),
        change(4, files=((MAIN, 3, 4),)),
        change(5, files=((MAIN, 8, 5),)),
    ]
    assert [line.id for line in outside(timeline(listed))] == ["outside-" + cid(5), "outside-" + cid(2)]
    facts = [TrimFacts(c.change_id, c.seq, 10, True, "s0-job") for c in listed]
    gone = trimmed(facts, TrailPolicy(max_changes=3), "s1")
    assert gone == (cid(1), cid(2))
    kept = [c for c in listed if c.change_id not in (gone or ())]
    rows = outside(timeline(kept))
    assert [line.id for line in rows] == ["outside-" + cid(5)]
    assert rows[0].outside is not None
    assert [(f.path, f.last_change) for f in rows[0].outside.files] == [(MAIN, cid(4))]
