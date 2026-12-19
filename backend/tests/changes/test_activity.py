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
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.changes.activity import (
    KINDS,
    EffectLine,
    Filters,
    Line,
    Marking,
    clients_of,
    flagged_of,
    mark_named,
    mark_through,
    ordered_effect,
    page,
    reviewed_of,
    select,
    timeline,
)
from app.platform.engine import PreviewDelta
from app.platform.plans import PlanCaller
from app.platform.trail import Newer, TrailPolicy, TrimFacts, trimmed
from app.workspaces.applies import FileChange, Listed, Summary

pytestmark = [pytest.mark.inv("INV-13"), pytest.mark.inv("INV-22"), pytest.mark.op("changes.list")]

T0 = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
WINDOW = PlanCaller("window")
CLAUDE = PlanCaller("agent", "Claude Desktop", "conv-1", "AbCdEfGh-_1")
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
        Filters(key="AbCdEfGh-_1"),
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


# -- who and the flag (S0251, BL-0428; S-U2 B.2 item 1, D2) -----------------------------------------------------------

ASSISTANT = PlanCaller("assistant", "AI Assistant")


def flagged_change(n: int, breaks: int | None, **kw: Any) -> Listed:
    c = change(n, files=((MAIN, n - 1, n),), **kw)
    return dataclasses.replace(c, summary=dataclasses.replace(c.summary, breaks=breaks))


def who_lines() -> list[Line]:
    return timeline(
        [
            change(1, files=((MAIN, 0, 1),)),
            change(2, proposer=CLAUDE, files=((MAIN, 1, 2),)),
            change(3, proposer=CLAUDE, applier=CLAUDE, files=((MAIN, 2, 3),)),
            change(4, proposer=ASSISTANT, files=((MAIN, 3, 4),)),
        ]
    )


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        pytest.param("window", [4, 2, 1], id="the window, as either party"),
        pytest.param("agent", [3, 2], id="an agent proposed it, whoever applied it"),
        pytest.param("assistant", [4], id="the assistant"),
    ],
)
def test_kind_selects_the_changes_either_party_of_that_kind_made(kind: Any, expected: list[int]) -> None:
    assert changes_of(select(who_lines(), Filters(kind=kind))) == [cid(n) for n in expected]


def test_flagged_takes_the_changes_that_break_a_reconciled_balance_and_false_takes_every_other() -> None:
    lines = timeline([flagged_change(1, 0), flagged_change(2, 1), flagged_change(3, None), flagged_change(4, 3)])
    assert changes_of(select(lines, Filters(flagged=True))) == [cid(4), cid(2)]
    assert changes_of(select(lines, Filters(flagged=False))) == [cid(3), cid(1)]  # not checked is not flagged
    every = changes_of(select(lines, Filters(flagged=True))) + changes_of(select(lines, Filters(flagged=False)))
    assert sorted(every) == sorted(changes_of(lines))


def test_kind_and_flagged_combine_with_the_other_filters_and_hide_outside_rows() -> None:
    lines = timeline(
        [
            flagged_change(1, 1, proposer=CLAUDE),
            flagged_change(2, 1),
            change(3, proposer=CLAUDE, files=((MAIN, 7, 8),)),  # an outside edit before it
        ]
    )
    assert len(outside(select(lines, Filters()))) == 1
    assert changes_of(select(lines, Filters(kind="agent", flagged=True))) == [cid(1)]
    for filters in (Filters(kind="agent"), Filters(kind="window"), Filters(flagged=True), Filters(flagged=False)):
        assert outside(select(lines, filters)) == [], filters


# -- the key filter (S1006, K1c: design S-K §10; T4's rename test for Activity's filter) -----------------------------


def test_the_key_filter_selects_the_keys_changes_whatever_name_each_was_recorded_under() -> None:
    """Every change whose proposer or applier has the key, under the name each was made with; never another key, nor
    an app without a key (a format 1-2 record), that had the same name. Must not pass: a filter by name."""
    renamed = PlanCaller("agent", "Ledger helper", "conv-1", "AbCdEfGh-_1")
    same_name = PlanCaller("agent", "Claude Desktop", "conv-1", "ZyXwVuTs012")
    keyless = PlanCaller("agent", "Claude Desktop", "conv-1")
    lines = timeline(
        [
            change(1, proposer=CLAUDE, applier=CLAUDE),
            change(2, proposer=same_name, applier=same_name),
            change(3, proposer=keyless, applier=keyless),
            change(4, proposer=renamed, applier=renamed),
            change(5, proposer=CLAUDE, applier=WINDOW),  # proposed by the app, saved by you
            change(6),
        ]
    )
    assert changes_of(select(lines, Filters(key="AbCdEfGh-_1"))) == [cid(5), cid(4), cid(1)]
    assert changes_of(select(lines, Filters(key="ZyXwVuTs012"))) == [cid(2)]
    assert changes_of(select(lines, Filters(key="nokey000000"))) == []
    assert changes_of(select(lines, Filters(key="AbCdEfGh-_1", client="Ledger helper"))) == [cid(4)]


def test_the_key_filter_finds_a_change_the_app_only_applied() -> None:
    """S1006 verifier V1-F2: either party, the applier too (a plan another caller proposed and the app saved)."""
    lines = timeline([change(1, proposer=WINDOW, applier=CLAUDE), change(2)])
    assert changes_of(select(lines, Filters(key="AbCdEfGh-_1"))) == [cid(1)]


# -- the net effect's order (S0251; T7, D9) ---------------------------------------------------------------------------


def line(account: str, kind: Any, commodity: str = "EUR") -> EffectLine:
    return EffectLine(account, commodity, "1", kind)


def test_the_net_effect_puts_broken_accounts_first_then_the_kinds_then_names() -> None:
    lines = [
        line("Expenses:Food", "Expenses"),
        line("Income:Salary", "Income"),
        line("Assets:Bank", "Assets"),
        line("Equity:Opening", "Equity"),
        line("Liabilities:Card", "Liabilities"),
        line("Assets:Broker", "Assets"),
        line("Expenses:Coffee", "Expenses"),
    ]
    got = ordered_effect(lines, frozenset({"Expenses:Food", "Liabilities:Card"}))
    assert [x.account for x in got] == [
        "Liabilities:Card",  # broken, a liability
        "Expenses:Food",  # broken, an expense
        "Assets:Bank",
        "Assets:Broker",
        "Equity:Opening",
        "Income:Salary",
        "Expenses:Coffee",
    ]


def test_a_line_of_no_known_kind_comes_after_the_five_and_names_then_commodities_order_it() -> None:
    """A format-1 record holds no kind (S0251, Decisions): the order is then broken first, then the name; the
    commodity orders one account's two lines; text compares by code point, never by locale."""
    lines = [
        line("Expenses:Food", None),
        line("Assets:Cash", None, "USD"),
        line("Assets:Cash", None, "EUR"),
        line("Zebra", "Expenses"),
        line("assets:lower", None),
    ]
    got = ordered_effect(lines, frozenset())
    assert [(x.account, x.commodity) for x in got] == [
        ("Zebra", "EUR"),
        ("Assets:Cash", "EUR"),
        ("Assets:Cash", "USD"),
        ("Expenses:Food", "EUR"),
        ("assets:lower", "EUR"),
    ]
    broken = ordered_effect(lines, frozenset({"Expenses:Food"}))
    assert broken[0].account == "Expenses:Food"  # a broken account first, its kind unknown or not


def test_no_broken_account_and_no_lines() -> None:
    assert ordered_effect([], frozenset({"Assets:Bank"})) == []
    one = [line("Assets:Bank", "Assets")]
    assert ordered_effect(one, frozenset()) == one


@settings(max_examples=60, deadline=None)
@given(
    data=st.lists(
        st.tuples(
            st.sampled_from(["Assets:A", "Assets:B", "Liabilities:C", "Expenses:D", "Income:E", "Equity:F"]),
            st.sampled_from(["EUR", "USD", "VTI"]),
            st.sampled_from([*KINDS, None]),
        ),
        unique_by=lambda t: (t[0], t[1]),
        max_size=12,
    ),
    broken=st.frozensets(st.sampled_from(["Assets:A", "Liabilities:C", "Expenses:D", "Nowhere"])),
    rnd=st.randoms(use_true_random=False),
)
def test_the_order_is_one_total_order_whatever_order_the_lines_come_in(
    data: list[tuple[str, str, Any]], broken: frozenset[str], rnd: Any
) -> None:
    lines = [line(a, k, c) for a, c, k in data]
    shuffled = list(lines)
    rnd.shuffle(shuffled)
    got = ordered_effect(shuffled, broken)
    assert got == ordered_effect(lines, broken)
    assert sorted(got, key=id) == sorted(lines, key=id)  # every line, once
    ranks = [
        (x.account not in broken, KINDS.index(x.kind) if x.kind else len(KINDS), x.account, x.commodity) for x in got
    ]
    assert ranks == sorted(ranks)


# -- the names in the trail (S0251; T10) ------------------------------------------------------------------------------


def named(n: int, proposer: PlanCaller, applier: PlanCaller = WINDOW, **kw: Any) -> Listed:
    return change(n, proposer=proposer, applier=applier, files=((MAIN, n - 1, n),), **kw)


def test_the_names_are_newest_first_by_place_each_once_and_the_window_has_none() -> None:
    codex = PlanCaller("agent", "Codex")
    listed = [
        named(1, CLAUDE),
        named(2, codex, at=T0 - timedelta(days=1)),  # the clock stepped back: the place still says newer
        named(3, WINDOW),
        named(4, CLAUDE, ASSISTANT),
        named(5, PlanCaller("agent", "Claude desktop")),  # another name: matched exactly, as the filter is
    ]
    assert clients_of(listed, 50) == (["Claude desktop", "Claude Desktop", "AI Assistant", "Codex"], 0)
    assert clients_of(list(reversed(listed)), 50) == clients_of(listed, 50)  # the place, not the order handed in
    late_clock = [named(1, codex, at=T0 + timedelta(days=1)), named(2, CLAUDE)]  # place 1 has the later time
    assert clients_of(late_clock, 50) == (["Claude Desktop", "Codex"], 0)  # by place, never by the clock


def test_the_names_are_cut_at_the_most_and_the_rest_counted() -> None:
    listed = [named(n, PlanCaller("agent", f"agent {n:02d}")) for n in range(1, 8)]
    assert clients_of(listed, 3) == (["agent 07", "agent 06", "agent 05"], 4)
    assert clients_of(listed, 7) == ([f"agent {n:02d}" for n in range(7, 0, -1)], 0)
    assert clients_of([], 3) == ([], 0)


def test_the_names_of_one_change_are_the_proposers_then_the_appliers_and_any_status_counts() -> None:
    listed = [named(1, ASSISTANT, CLAUDE, status="not_applied")]
    assert clients_of(listed, 50) == (["AI Assistant", "Claude Desktop"], 0)


# -- what a mark selects (S0254, S-U2 U2-3: B.2 item 3, D1, D2) -------------------------------------------------------


def agents(*ns: int, marker: bool | None = False, breaks: int | None = 0) -> list[Listed]:
    """Agent changes `ns` (not reviewed unless `marker`), each writing its own step of the one file."""
    return [flagged_change(n, breaks, proposer=CLAUDE, applier=CLAUDE, marker=marker) for n in ns]


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_a_mark_by_ids_makes_a_marker_for_each_change_asked_once_and_never_another() -> None:
    listed = agents(1, 2, 3)
    assert mark_named(listed, (cid(3), cid(1), cid(3))) == Marking((cid(3), cid(1)), (), 0)


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_a_mark_by_ids_naming_a_change_not_in_the_trail_marks_nothing() -> None:
    assert mark_named(agents(1, 2), (cid(1), cid(9))) is None


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_only_a_change_reviewed_by_rule_is_counted_without_a_create() -> None:
    """The window applied it (the person pressed Save): reviewed by §3.2's rule whatever its marker. A change whose
    marker the scan saw is sent to the create, which finds the file there (never the scan's word: fix round 2)."""
    listed = [*agents(1), *agents(2, marker=True), change(3, files=((MAIN, 2, 3),)), *agents(4, marker=None)]
    # fix round 2 (RT2-F1): a marker the scan saw goes to the create, which counts it from the disk; only the
    # window's own save is counted by rule
    assert mark_named(listed, (cid(1), cid(2), cid(3), cid(4))) == Marking((cid(1), cid(2), cid(4)), (cid(3),), 0)


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_a_flagged_change_asked_by_id_is_marked() -> None:
    """⌥R is allowed on every change; only Mark all leaves the flagged ones (D2)."""
    assert mark_named(agents(1, breaks=2), (cid(1),)) == Marking((cid(1),), (), 0)


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_mark_all_takes_the_filters_changes_at_or_before_through_and_never_a_later_one() -> None:
    """Must-not-pass: a change applied after the user pressed (a later place) marked unseen."""
    listed = agents(1, 2, 3, 4, 5)
    got = mark_through(listed, cid(3), Filters(reviewed=False), skip_flagged=False)
    assert got == Marking((cid(3), cid(2), cid(1)), (), 0)


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_mark_all_goes_by_place_never_by_the_clock() -> None:
    late = flagged_change(1, 0, proposer=CLAUDE, applier=CLAUDE, at=T0 + timedelta(days=1))
    listed = [late, *agents(2, 3)]
    assert mark_through(listed, cid(2), Filters(), skip_flagged=False) == Marking((cid(2), cid(1)), (), 0)


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_mark_all_marks_only_what_the_filters_select() -> None:
    listed = [
        *agents(1),
        flagged_change(2, 0, proposer=PlanCaller("agent", "Codex"), applier=PlanCaller("agent", "Codex")),
        *agents(3),
    ]
    got = mark_through(listed, cid(3), Filters(client="Claude Desktop", reviewed=False), skip_flagged=False)
    assert got == Marking((cid(3), cid(1)), (), 0)


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_through_is_found_in_the_whole_trail_even_when_the_filters_leave_it_out() -> None:
    """The newest row the user saw may have been marked by another tab since: its place still bounds the batch."""
    listed = [*agents(1, 2), *agents(3, marker=True), *agents(4)]
    assert mark_through(listed, cid(3), Filters(reviewed=False), skip_flagged=False) == Marking((cid(2), cid(1)), (), 0)
    assert mark_through(listed, cid(9), Filters(reviewed=False), skip_flagged=False) is None


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_skip_flagged_leaves_the_changes_that_broke_a_reconciled_balance_and_counts_them() -> None:
    """D2: each of those needs a look of its own. Must-not-pass: a flagged change marked by Mark all."""
    listed = [*agents(1), *agents(2, breaks=1), *agents(3, breaks=None), *agents(4, breaks=3), *agents(5, breaks=1)]
    got = mark_through(listed, cid(4), Filters(reviewed=False), skip_flagged=True)
    assert got == Marking((cid(3), cid(1)), (), 2)  # a plan not checked is not flagged (S0251); 5 is after `through`
    assert mark_through(listed, cid(4), Filters(reviewed=False), skip_flagged=False) == Marking(
        (cid(4), cid(3), cid(2), cid(1)), (), 0
    )


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_mark_all_never_marks_an_outside_row_and_counts_the_window_changes_as_reviewed() -> None:
    listed = [
        flagged_change(1, 0, proposer=CLAUDE, applier=CLAUDE),
        change(2, files=((MAIN, 7, 8),)),  # the file changed outside Finzytrack before it: an outside row
        change(3, proposer=CLAUDE, applier=CLAUDE, files=((MAIN, 8, 9),)),
    ]
    assert outside(timeline(listed))
    assert mark_through(listed, cid(3), Filters(), skip_flagged=False) == Marking((cid(3), cid(1)), (cid(2),), 0)


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_a_flagged_change_already_reviewed_is_never_told_left_for_review() -> None:
    """Round 1, verifier F1: "2 that broke a reconciled balance were left: review each one." counts only changes not
    yet reviewed; a flagged change the window saved is counted by rule, one marked before goes to the create."""
    listed = [
        flagged_change(1, 1),  # the window saved it ("Save anyway"): reviewed by rule
        flagged_change(2, 1, proposer=CLAUDE, applier=CLAUDE, marker=True),  # an agent's, marked before
        flagged_change(3, 1, proposer=CLAUDE, applier=CLAUDE),  # an agent's, not reviewed: the only one left
    ]
    assert mark_through(listed, cid(3), Filters(), skip_flagged=True) == Marking((cid(2),), (cid(1),), 1)


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_a_flagged_change_whose_marker_cannot_be_told_is_left_for_review() -> None:
    """Round 3 (verifier F1): a marker that cannot be told (`reviewed: null`, listed under "Not reviewed") is not a
    review: Mark all leaves the flagged change and counts it."""
    listed = [flagged_change(1, 1, proposer=CLAUDE, applier=CLAUDE, marker=None)]
    assert mark_through(listed, cid(1), Filters(), skip_flagged=True) == Marking((), (), 1)


# -- S0288 (BL-0447): a change not saved broke no balance --------------------------------------------------------------

SAVED_OR_MAYBE = ("applied", "unknown", "pending", "queued")


def test_s0288_only_a_change_that_was_or_may_have_been_saved_is_flagged() -> None:
    """The window's rule (S0252 Status, S0263's page): a change not saved broke nothing; one that cannot be told may
    have (INV-22: "cannot tell" is never "not saved"). Must-not-pass: a `not_applied` change flagged; a flagged change
    saved, saving or that cannot be told not flagged."""
    got = {
        s: flagged_of(dataclasses.replace(flagged_change(1, 2), status=s), undone=False, by_person=False)
        for s in (*SAVED_OR_MAYBE, "not_applied")
    }
    assert got == {"applied": True, "unknown": True, "pending": True, "queued": True, "not_applied": False}
    for status in got:
        assert (
            flagged_of(dataclasses.replace(flagged_change(1, 0), status=status), undone=False, by_person=False) is False
        )
        assert (
            flagged_of(dataclasses.replace(flagged_change(1, None), status=status), undone=False, by_person=False)
            is False
        )


def test_s0288_the_flagged_filter_leaves_a_change_not_saved_to_the_other_half() -> None:
    statuses = [*SAVED_OR_MAYBE, "not_applied"]
    listed = [dataclasses.replace(flagged_change(n, 1), status=s) for n, s in enumerate(statuses, 1)]
    lines = timeline(listed)
    assert changes_of(select(lines, Filters(flagged=True))) == [cid(4), cid(3), cid(2), cid(1)]
    assert changes_of(select(lines, Filters(flagged=False))) == [cid(5)]


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_s0288_mark_all_marks_a_flagged_change_not_saved_and_never_counts_it_left() -> None:
    """D2 leaves only the changes that broke a balance; a change not saved broke none, so Mark all marks it and the
    toast never says it was left. Must-not-pass (the loosening's other side): a flagged change that was saved or cannot
    be told marked by Mark all."""
    listed = [
        dataclasses.replace(agents(n, breaks=1)[0], status=s)
        for n, s in enumerate(("applied", "not_applied", "unknown", "pending", "queued"), 1)
    ]
    got = mark_through(listed, cid(5), Filters(reviewed=False), skip_flagged=True)
    assert got == Marking((cid(2),), (), 4)


# -- S0256 (S-U2 U2-1, T1): a change recorded by a newer Finzytrack ----------------------------------------------------


def newer(n: int, *, marker: bool | None = False, status: str = "unknown") -> Listed:
    """Change `n` whose pending record a newer Finzytrack wrote: only its time and place are read."""
    at = T0 + timedelta(minutes=n)
    return Listed(cid(n), status, None, n, marker, Newer(4, at, n), True)  # pyright: ignore[reportArgumentType]


def test_a_newer_change_is_listed_in_its_place_with_its_time() -> None:
    lines = timeline([change(1), newer(2), change(3, files=((MAIN, 0, 0),))])
    assert ids(lines) == [cid(3), cid(2), cid(1)]
    assert lines[1].at == T0 + timedelta(minutes=2)


def test_no_outside_row_follows_a_newer_change_whose_files_are_not_read() -> None:
    """Must not pass: an "Outside change" row below change 3 for the file the newer change 2 wrote (its shas are not
    read: after it nothing is excluded until the next proof)."""
    lines = timeline([change(1, files=((MAIN, 0, 1),)), newer(2), change(3, files=((MAIN, 7, 8),))])
    assert outside(lines) == []


def test_a_newer_change_not_applied_keeps_the_chain() -> None:
    lines = timeline(
        [change(1, files=((MAIN, 0, 1),)), newer(2, status="not_applied"), change(3, files=((MAIN, 7, 8),))]
    )
    assert [line.id for line in outside(lines)] == [f"outside-{cid(3)}"]


@pytest.mark.parametrize(
    ("filters", "selected"),
    [
        pytest.param(Filters(), True, id="no filter"),
        pytest.param(Filters(since=T0, until=T0 + timedelta(hours=1)), True, id="in the period"),
        pytest.param(Filters(since=T0 + timedelta(minutes=3)), False, id="before the period"),
        pytest.param(Filters(reviewed=False), True, id="not reviewed (no marker)"),
        pytest.param(Filters(reviewed=True), False, id="reviewed"),
        pytest.param(Filters(accounts=frozenset({"Assets:Cash"})), False, id="an account: cannot be told"),
        pytest.param(Filters(client="Claude Desktop"), False, id="a client: cannot be told"),
        pytest.param(Filters(key="AbCdEfGh-_1"), False, id="a key: cannot be told"),
        pytest.param(Filters(kind="window"), False, id="a kind: cannot be told"),
        pytest.param(Filters(flagged=False), False, id="not flagged: cannot be told"),
        pytest.param(Filters(entry=D1), False, id="an entry: cannot be told"),
    ],
)
def test_a_newer_change_is_selected_by_its_time_and_its_review_mark_only(filters: Filters, selected: bool) -> None:
    assert changes_of(select(timeline([newer(2)]), filters)) == ([cid(2)] if selected else [])


def test_s0288_the_flagged_halves_partition_the_changes_whose_record_is_read() -> None:
    """S0288 verifier F1: a change recorded by a newer Finzytrack is in neither half (S0256); every other change is in
    exactly one."""
    lines = timeline([flagged_change(1, 1), newer(2), dataclasses.replace(flagged_change(3, 1), status="not_applied")])
    flagged = changes_of(select(lines, Filters(flagged=True)))
    not_flagged = changes_of(select(lines, Filters(flagged=False)))
    assert (flagged, not_flagged) == ([cid(1)], [cid(3)])
    assert cid(2) in changes_of(select(lines, Filters()))


def test_a_newer_change_is_never_reviewed_by_rule_nor_flagged_and_names_no_client() -> None:
    assert reviewed_of(newer(2)) is False
    assert reviewed_of(newer(2, marker=True)) is True
    assert clients_of([newer(2), change(1, proposer=CLAUDE)], 10) == (["Claude Desktop"], 0)
    marking = mark_named([newer(2)], [cid(2)])
    assert marking == Marking((cid(2),), (), 0)


# -- S0301 (BL-0505): an undone change no longer breaks a reconciled balance -----------------------------------------


def undo_of(n: int, *targets: int, status: str = "applied", breaks: int | None = 0, **kw: Any) -> Listed:
    """Change `n`, an undo naming `targets` (an undo puts the balance back, so by default it breaks none)."""
    c = flagged_change(n, breaks, status=status, **kw)
    assert isinstance(c.summary, Summary)
    return dataclasses.replace(c, summary=dataclasses.replace(c.summary, undoes=tuple(cid(t) for t in targets)))


@pytest.mark.parametrize(
    ("undone", "by_person", "flagged"),
    [
        pytest.param(False, False, True, id="not undone: flagged"),
        pytest.param(None, False, True, id="cannot tell whether undone: flagged (the safe side)"),
        pytest.param(True, True, False, id="undone by a person: not flagged"),
        pytest.param(True, False, True, id="S0310: undone by an agent or the assistant: flagged"),
        pytest.param(None, True, True, id="S0310: cannot tell, whoever made the undo: flagged"),
    ],
)
def test_s0301_an_undone_change_is_not_flagged_and_one_that_cannot_be_told_is(
    undone: bool | None, by_person: bool, flagged: bool
) -> None:
    """S-U2 as built (S0280): Status drops "Breaks balance" and the band leaves on undo; the filter and Mark all take
    the same rule, for a person's undo only (S0310, BL-0525; owner, 2026-12-12: "Only a person's undo (Recommended)").
    Must-not-pass: a change a person undid flagged; a change not known to be undone, or undone by an agent, not
    flagged."""
    for status in SAVED_OR_MAYBE:
        c = dataclasses.replace(flagged_change(1, 2), status=status)
        assert flagged_of(c, undone=undone, by_person=by_person) is flagged
    for c in (
        flagged_change(1, 0),
        flagged_change(1, None),
        dataclasses.replace(flagged_change(1, 2), status="not_applied"),
    ):
        assert flagged_of(c, undone=undone, by_person=by_person) is False


def test_s0301_the_flagged_filter_leaves_an_undone_change_to_the_other_half() -> None:
    """Change 1 is undone by 2; change 3's undo (4) was cut off (cannot tell); change 5's undo (6) was not saved
    (ignored). Must-not-pass: 1 under `flagged=True`; 3 or 5 under `flagged=False`."""
    listed = [
        flagged_change(1, 1),
        undo_of(2, 1),
        flagged_change(3, 1),
        undo_of(4, 3, status="unknown"),
        flagged_change(5, 1),
        undo_of(6, 5, status="not_applied"),
    ]
    lines = timeline(listed)
    assert changes_of(select(lines, Filters(flagged=True))) == [cid(5), cid(3)]
    assert changes_of(select(lines, Filters(flagged=False))) == [cid(6), cid(4), cid(2), cid(1)]


def test_s0301_an_undo_that_breaks_a_balance_stays_flagged() -> None:
    """An undo cannot be undone (the owner's scope), so an undo whose own plan breaks a reconciled balance (the
    statement was reconciled with the change in it) stays flagged, as the change it undid leaves."""
    lines = timeline([flagged_change(1, 1), undo_of(2, 1, breaks=1)])
    assert changes_of(select(lines, Filters(flagged=True))) == [cid(2)]


def test_s0301_a_change_followed_by_a_newer_record_stays_flagged() -> None:
    """@regression-guard (S0301: passes on the base, where nothing is judged undone; it pins the safe side of the
    loosening): a newer Finzytrack's record after it may be an undo of it, or of its undo: cannot tell, so it stays
    flagged."""
    lines = timeline([flagged_change(1, 1), undo_of(2, 1), newer(3, status="applied")])
    assert changes_of(select(lines, Filters(flagged=True))) == [cid(1)]


def test_s0301_undone_is_judged_over_the_whole_trail_whatever_the_other_filters() -> None:
    """The undo (the window's, so reviewed by rule) is outside `reviewed=False` and `kind=agent`; the agent's change it
    undid is still judged undone. Must-not-pass: the filter judging undone over the selected lines only."""
    lines = timeline([flagged_change(1, 1, proposer=CLAUDE, applier=CLAUDE), undo_of(2, 1)])
    for f in (
        Filters(flagged=True, reviewed=False),
        Filters(flagged=True, kind="agent"),
        Filters(flagged=True, client="Claude Desktop"),
    ):
        assert changes_of(select(lines, f)) == []
    assert changes_of(select(lines, Filters(flagged=False, kind="agent"))) == [cid(1)]


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_s0301_mark_all_marks_an_undone_flagged_change_and_never_counts_it_left() -> None:
    """@regression-guard (S0310: reshaped so the undos are a person's, as S0301 meant; it passes on the base, and the
    agent's undo is `test_s0310_mark_all_leaves_a_change_undone_by_an_agent`). D2 leaves the changes that break a
    reconciled balance; one a person undid breaks none now (its undo put the balance back, and the person saw it), so
    Mark all marks it and the toast never says it was left. Must-not-pass (the loosening's other side): a flagged change
    whose undo was cut off, or was not saved, marked by Mark all."""
    listed = [
        *agents(1, breaks=1),
        undo_of(2, 1, proposer=CLAUDE),
        *agents(3, breaks=1),
        undo_of(4, 3, status="unknown", proposer=CLAUDE),
        *agents(5, breaks=1),
        undo_of(6, 5, status="not_applied", proposer=CLAUDE),
    ]
    got = mark_through(listed, cid(6), Filters(reviewed=False), skip_flagged=True)
    # the window's undos are reviewed by rule (the person pressed Save), so "Not reviewed" does not select them
    assert got == Marking((cid(1),), (), 2)


# -- S0310 (BL-0525): only a person's undo clears the flag -------------------------------------------------------------


@pytest.mark.cap("CAP-ACT-REVIEWED")
@pytest.mark.parametrize(
    ("proposer", "applier", "left"),
    [
        pytest.param(WINDOW, WINDOW, 0, id="a person's undo: marked"),
        pytest.param(CLAUDE, WINDOW, 0, id="an agent's undo plan saved in the window: a person's, marked"),
        pytest.param(CLAUDE, CLAUDE, 1, id="an agent's own undo: left"),
        pytest.param(ASSISTANT, ASSISTANT, 1, id="the assistant's undo: left"),
    ],
)
def test_s0310_mark_all_leaves_a_change_undone_by_an_agent(
    proposer: PlanCaller, applier: PlanCaller, left: int
) -> None:
    """The owner's answer (2026-12-12, inbox `20261212-agent-self-undo-and-mark-all`: "Only a person's undo
    (Recommended)"): an undo made by an agent or the assistant leaves the change it undid flagged, so Mark all leaves
    it and counts it, until a person looks. Must-not-pass: a change an agent undid marked by Mark all, or a change a
    person undid left."""
    listed = [*agents(1, breaks=1), undo_of(2, 1, proposer=proposer, applier=applier)]
    got = mark_through(listed, cid(2), Filters(reviewed=False), skip_flagged=True)
    assert got is not None
    assert (cid(1) in got.create, got.left_flagged) == (left == 0, left)


def test_s0310_the_flagged_filter_keeps_a_change_an_agent_undid() -> None:
    """The filter and Mark all are one rule, so the change Mark all left is found under "Breaks a reconciled balance"
    and under the band's filters. Must-not-pass: change 1 (undone by Claude Desktop itself) under `flagged=False`."""
    lines = timeline(
        [
            *agents(1, breaks=1),
            undo_of(2, 1, proposer=CLAUDE, applier=CLAUDE),
            *agents(3, breaks=1),
            undo_of(4, 3, proposer=CLAUDE),
        ]
    )
    assert changes_of(select(lines, Filters(flagged=True))) == [cid(1)]
    assert changes_of(select(lines, Filters(flagged=True, kind="agent", reviewed=False))) == [cid(1)]
    assert changes_of(select(lines, Filters(flagged=False))) == [cid(4), cid(3), cid(2)]
    undone = {line.id: line.undone for line in lines if line.undone is not None}
    assert undone[cid(1)] is not None
    assert undone[cid(1)].state is True  # its row still says undone


@pytest.mark.cap("CAP-ACT-REVIEWED")
def test_s0301_mark_all_judges_undone_by_the_whole_trail_even_past_through() -> None:
    """`through` bounds what is marked, never what is known: an undo saved after the press (after `through`) puts the
    balance back, so the change it undid is marked; the undo itself, after `through`, is not (Decisions D2). A change
    after which a newer record lies stays left."""
    listed = [*agents(1, breaks=1), *agents(2), undo_of(3, 1, proposer=CLAUDE)]
    assert mark_through(listed, cid(2), Filters(reviewed=False), skip_flagged=True) == Marking((cid(2), cid(1)), (), 0)
    held = [*agents(1, breaks=1), undo_of(2, 1, proposer=CLAUDE), newer(3, status="applied")]
    assert mark_through(held, cid(2), Filters(reviewed=False), skip_flagged=True) == Marking((), (), 1)
    # S0310 (BL-0525): an agent's own undo after the press does not clear it either
    own = [*agents(1, breaks=1), *agents(2), undo_of(3, 1, proposer=CLAUDE, applier=CLAUDE)]
    assert mark_through(own, cid(2), Filters(reviewed=False), skip_flagged=True) == Marking((cid(2),), (), 1)
