"""The Activity list's rules, pure (`app.changes.activity`; S0240; shared-layer §3.2 "Finding changes" and "Outside
changes in the timeline", §5 paging, §6 Activity; ADR-0073 decision 3; INV-13, INV-22; BL-0409).

Written from the spec: changes newest first, by their place in the trail (`seq`, never the clock: S0240 round 1, V2),
changes with no place listed above them; filters by account (exactly), time (`since` inclusive, `until` exclusive),
client (the proposer's or the applier's claimed name), reviewed and entry (whether the change names a `content_hash` or
`key_digest`, `Summary.names_entry`), combined with AND; **a change whose record cannot be read is listed under every
filter** (it may match: never silently skipped); an "Outside change, no Undo" row is derived where an applied record's
`pre_sha` is none of the shas the file may have since the last proof (S0240 round 1's rule set: an applied record
proves; an `unknown` or `pending` change adds its `post_sha` only from a reachable `pre_sha`; a `not_applied` one
changes nothing), and is `uncertain` while any change has no place (its record cannot be read); outside rows only when
no filter but the time is set; pages hold every row exactly once, forward and back.
"""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime, timedelta, timezone

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.changes.activity import Filters, Line, page, reviewed_of, select, timeline
from app.platform.engine import PreviewDelta
from app.platform.plans import PlanCaller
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
    return Listed(cid(n), status, None, "readable", when, when, marker, summary, place)  # pyright: ignore[reportArgumentType]


def unreadable(n: int, *, marker: bool | None = False, modified: datetime | None = None) -> Listed:
    """Change `n`, whose pending record cannot be read (its file's time is T0 + n minutes)."""
    when = modified if modified is not None else T0 + timedelta(minutes=n)
    return Listed(cid(n), "unknown", None, "unreadable", None, when, marker, None)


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


def test_changes_with_no_place_are_listed_above_by_their_files_time_and_one_with_none_last_of_them() -> None:
    nowhere = Listed(cid(9), "unknown", None, "unreadable", None, None, None, None)
    lines = timeline([change(1), unreadable(2), nowhere, change(3, files=((MAIN, 0, 0),))])
    assert changes_of(lines) == [cid(2), cid(9), cid(3), cid(1)]


def test_the_order_is_the_trails_never_the_clock() -> None:
    """S0240 round 1 (V2, rt3; the orchestrator's ruling): the clock stepped back between two saves; the list keeps
    the order they were saved in, and the unbroken chain claims no outside change."""
    a = change(1, files=((MAIN, 0, 1),), at=T0 + timedelta(minutes=60))
    b = change(2, files=((MAIN, 1, 2),), at=T0 + timedelta(minutes=59))
    lines = timeline([b, a])
    assert changes_of(lines) == [cid(2), cid(1)]
    assert outside(lines) == []


def test_a_time_at_the_calendars_edge_is_that_changes_own_row() -> None:
    """S0240 round 1 (DS V-4, rt4): a time with no instant in UTC never fails the whole list."""
    odd = datetime(1, 1, 1, 0, 0, tzinfo=timezone(timedelta(hours=5)))
    lines = timeline([change(1), Listed(cid(2), "unknown", None, "unreadable", None, odd, None, None)])
    assert changes_of(lines) == [cid(2), cid(1)]


# -- the filters ------------------------------------------------------------------------------------------------------


def test_no_filter_selects_everything() -> None:
    lines = timeline([change(1), unreadable(2)])
    assert select(lines, Filters()) == lines


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        pytest.param(Filters(account="Expenses:Food"), [2, 1], id="account exact"),
        pytest.param(Filters(account="Expenses"), [], id="a parent is not the account"),
        pytest.param(Filters(account="Expenses:Food:Dining"), [3], id="a child is its own account"),
        pytest.param(Filters(client="Claude Desktop"), [3, 2], id="client as proposer or applier"),
        pytest.param(Filters(client="claude desktop"), [], id="client exactly"),
        pytest.param(Filters(since=T0 + timedelta(minutes=2)), [3, 2], id="since inclusive"),
        pytest.param(Filters(until=T0 + timedelta(minutes=2)), [1], id="until exclusive"),
        pytest.param(
            Filters(since=T0 + timedelta(minutes=2), until=T0 + timedelta(minutes=3)), [2], id="since and until"
        ),
        pytest.param(Filters(entry=D1), [2, 1], id="every change that names the entry"),
        pytest.param(Filters(account="Expenses:Food", client="Claude Desktop"), [2], id="filters combine with and"),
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
    "filters",
    [
        Filters(account="Assets:Nowhere"),
        Filters(client="nobody"),
        Filters(since=T0 + timedelta(days=9)),
        Filters(until=T0 - timedelta(days=9)),
        Filters(reviewed=True),
        Filters(reviewed=False),
        Filters(entry="e" * 64),
    ],
)
def test_a_change_whose_record_cannot_be_read_is_listed_under_every_filter(filters: Filters) -> None:
    """INV-22 (S0238's retro: "every read error is its own outcome, never 'absent'"): a record that cannot be read
    might match, so a filter never hides it."""
    lines = timeline([unreadable(1, marker=None), change(2, files=((MAIN, 5, 6),))])
    assert cid(1) in changes_of(select(lines, filters))


def test_an_outcome_with_no_pending_record_is_listed_under_every_filter() -> None:
    missing = Listed(cid(1), "applied", None, "missing", T0, T0, False, None)
    assert changes_of(select(timeline([missing]), Filters(client="nobody"))) == [cid(1)]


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


def test_reviewed_of_a_record_that_cannot_be_read_is_the_marker_when_set_else_cannot_tell() -> None:
    assert reviewed_of(unreadable(1, marker=True)) is True
    assert reviewed_of(unreadable(1, marker=False)) is None
    assert reviewed_of(unreadable(1, marker=None)) is None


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
    assert row.outside.uncertain is False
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


def test_a_record_that_cannot_be_read_between_makes_the_outside_change_uncertain() -> None:
    lines = timeline([change(1, files=((MAIN, 0, 1),)), unreadable(2), change(3, files=((MAIN, 5, 6),))])
    rows = outside(lines)
    assert len(rows) == 1
    assert rows[0].outside is not None
    assert rows[0].outside.uncertain is True
    missing = Listed(cid(2), "applied", None, "missing", T0, T0 + timedelta(minutes=2), False, None)
    rows = outside(timeline([change(1, files=((MAIN, 0, 1),)), missing, change(3, files=((MAIN, 5, 6),))]))
    assert rows[0].outside is not None
    assert rows[0].outside.uncertain is True


def test_a_record_that_cannot_be_read_anywhere_makes_every_outside_change_uncertain() -> None:
    """A change whose record cannot be read has no place in the trail (no `seq`): it could stand in any gap."""
    for listed in ([unreadable(1)], [unreadable(4)], []):
        lines = timeline([*listed, change(2, files=((MAIN, 0, 1),)), change(3, files=((MAIN, 5, 6),))])
        rows = outside(lines)
        assert len(rows) == 1
        assert rows[0].outside is not None
        assert rows[0].outside.uncertain is bool(listed)  # must pass: certain with none


@pytest.mark.parametrize("status", ["unknown", "pending"])
def test_v1_a_record_that_cannot_be_read_before_one_that_cannot_be_told_keeps_the_break_uncertain(status: str) -> None:
    """S0240 round 1 (V1, DS V-1 High, rt1): the change that cannot be told did not reset what the unreadable one may
    have done."""
    for pre in (7, 2):
        lines = timeline(
            [
                change(1, files=((MAIN, 0, 1),)),
                unreadable(2),
                change(3, status=status, files=((MAIN, 1, 2),)),
                change(4, files=((MAIN, pre, 8),)),
            ]
        )
        rows = outside(lines)
        assert all(r.outside is not None and r.outside.uncertain for r in rows), pre
        assert rows != [] or pre == 2  # with pre 2 the unknown change explains it: no row


def test_v4_a_missing_pending_record_between_makes_the_break_uncertain() -> None:
    missing = Listed(cid(2), "applied", None, "missing", T0, T0 + timedelta(minutes=2), False, None)
    rows = outside(timeline([change(1, files=((MAIN, 0, 1),)), missing, change(3, files=((MAIN, 7, 8),))]))
    assert len(rows) == 1
    assert rows[0].outside is not None
    assert rows[0].outside.uncertain is True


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
    assert (out.next_change, out.uncertain, [f.last_change for f in out.files]) == (cid(3), False, [cid(1)])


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
    for filters in (Filters(account="Assets:Cash"), Filters(client="x"), Filters(reviewed=False), Filters(entry=D1)):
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
    shape=st.lists(st.sampled_from(["applied", "broken", "unreadable", "same-time"]), max_size=25),
    limit=st.integers(1, 7),
)
def test_every_row_is_on_exactly_one_page_forward_and_back(shape: list[str], limit: int) -> None:
    listed: list[Listed] = []
    sha_now = 0
    for n, kind in enumerate(shape, start=1):
        if kind == "unreadable":
            listed.append(unreadable(n))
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


def test_a_record_that_cannot_be_read_and_has_no_time_makes_every_outside_change_uncertain_too() -> None:
    nowhere = Listed(cid(9), "unknown", None, "unreadable", None, None, None, None)
    rows = outside(timeline([change(1, files=((MAIN, 0, 1),)), change(3, files=((MAIN, 5, 6),)), nowhere]))
    assert len(rows) == 1
    assert rows[0].outside is not None
    assert rows[0].outside.uncertain is True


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
