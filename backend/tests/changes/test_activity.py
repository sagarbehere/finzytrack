"""The Activity list's rules, pure (`app.changes.activity`; S0240; shared-layer §3.2 "Finding changes" and "Outside
changes in the timeline", §5 paging, §6 Activity; ADR-0073 decision 3; INV-13, INV-22; BL-0409).

Written from the spec: changes newest first; filters by account (exact or subtree), time (`since` inclusive, `until`
exclusive), client (the proposer's or the applier's claimed name), reviewed and entry (a `content_hash` or
`key_digest`), combined with AND; **a change whose record cannot be read is listed under every filter** (it may match:
never silently skipped); an "Outside change, no Undo" row is derived where a file's sha chain breaks between two
records (an applied record's `pre_sha` is not what the earlier records left), never from evidence that cannot tell
(a `not_applied` change left the file as it was; an `unknown` one left it at either sha), and says `uncertain` when a
record that cannot be read lies between; outside rows only when no filter but the time is set; pages hold every row
exactly once, forward and back.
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
    digests: frozenset[str] = frozenset(),
    marker: bool | None = False,
    at: datetime | None = None,
) -> Listed:
    """Change `n`, made at T0 + n minutes, writing each file from sha `pre` to sha `post`."""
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
        digests=digests,
        files=tuple(FileChange(p, sha(a), sha(b)) for p, a, b in files),
    )
    return Listed(cid(n), status, None, "readable", when, when, marker, summary)  # pyright: ignore[reportArgumentType]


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


def test_changes_are_listed_newest_first_by_the_records_time() -> None:
    lines = timeline(
        [change(1, files=((MAIN, 0, 1),)), change(3, files=((MAIN, 2, 3),)), change(2, files=((MAIN, 1, 2),))]
    )
    assert changes_of(lines) == [cid(3), cid(2), cid(1)]
    assert outside(lines) == []


def test_a_record_that_cannot_be_read_takes_its_files_time_and_one_with_none_sorts_oldest() -> None:
    lines = timeline([change(1), unreadable(2), Listed(cid(9), "unknown", None, "unreadable", None, None, None, None)])
    assert changes_of(lines) == [cid(2), cid(1), cid(9)]


def test_equal_times_are_ordered_by_the_change_id() -> None:
    lines = timeline([change(2, at=T0), change(1, at=T0)])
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
        pytest.param(Filters(account="Expenses", account_match="subtree"), [3, 2, 1], id="subtree"),
        pytest.param(Filters(account="Expenses:Fo", account_match="subtree"), [], id="a subtree is whole names"),
        pytest.param(Filters(account="Expenses:Food:Dining", account_match="subtree"), [3], id="subtree itself"),
        pytest.param(Filters(client="Claude Desktop"), [3, 2], id="client as proposer or applier"),
        pytest.param(Filters(client="claude desktop"), [], id="client exactly"),
        pytest.param(Filters(since=T0 + timedelta(minutes=2)), [3, 2], id="since inclusive"),
        pytest.param(Filters(until=T0 + timedelta(minutes=2)), [1], id="until exclusive"),
        pytest.param(
            Filters(since=T0 + timedelta(minutes=2), until=T0 + timedelta(minutes=3)), [2], id="since and until"
        ),
        pytest.param(Filters(entry=D1), [2, 1], id="entry by key digest, both changes"),
        pytest.param(Filters(entry=C1), [1], id="entry by content hash"),
        pytest.param(Filters(entry="e" * 64), [], id="an entry no change names"),
        pytest.param(Filters(account="Expenses:Food", client="Claude Desktop"), [2], id="filters combine with and"),
    ],
)
def test_each_filter_selects_the_changes_it_names(filters: Filters, expected: list[int]) -> None:
    lines = timeline(
        [
            change(1, digests=frozenset({D1, C1}), files=((MAIN, 0, 1),)),
            change(2, proposer=CLAUDE, digests=frozenset({D1}), files=((MAIN, 1, 2),)),
            change(3, applier=CLAUDE, accounts=("Expenses:Food:Dining",), files=((MAIN, 2, 3),)),
        ]
    )
    assert changes_of(select(lines, filters)) == [cid(n) for n in expected]


def test_find_by_entry_lists_every_change_that_names_it_never_one() -> None:
    """The orchestrator's note (S0234/S0236): one key digest can name two rows (entries written alike; a plugin's copy
    keeps its source's digest), so two changes may hold it, and both are listed."""
    lines = timeline([change(1, digests=frozenset({D1})), change(2, digests=frozenset({D1}))])
    assert len(select(lines, Filters(entry=D1))) == 2


@pytest.mark.parametrize(
    "filters",
    [
        Filters(account="Assets:Nowhere"),
        Filters(account="Assets", account_match="subtree"),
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


def test_a_first_change_that_cannot_be_told_starts_the_chain_at_either_sha() -> None:
    for then in (0, 1):
        lines = timeline([change(1, status="unknown", files=((MAIN, 0, 1),)), change(2, files=((MAIN, then, 2),))])
        assert outside(lines) == [], then
    assert (
        len(outside(timeline([change(1, status="unknown", files=((MAIN, 0, 1),)), change(2, files=((MAIN, 5, 2),))])))
        == 1
    )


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


def test_a_record_that_cannot_be_read_outside_the_gap_leaves_it_certain() -> None:
    lines = timeline([unreadable(1), change(2, files=((MAIN, 0, 1),)), change(3, files=((MAIN, 5, 6),)), unreadable(4)])
    rows = outside(lines)
    assert len(rows) == 1
    assert rows[0].outside is not None
    assert rows[0].outside.uncertain is False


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


def test_a_record_that_cannot_be_read_and_has_no_time_makes_every_outside_change_uncertain() -> None:
    nowhere = Listed(cid(9), "unknown", None, "unreadable", None, None, None, None)
    rows = outside(timeline([change(1, files=((MAIN, 0, 1),)), change(3, files=((MAIN, 5, 6),)), nowhere]))
    assert len(rows) == 1
    assert rows[0].outside is not None
    assert rows[0].outside.uncertain is True
