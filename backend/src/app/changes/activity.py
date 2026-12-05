"""The Activity list's rules, pure (S0240; `design/specs/shared-layer.md` §3.2 "Finding changes" and "Outside changes
in the timeline", §5 paging, §6 Activity; ADR-0073 decision 3; INV-13, INV-22; BL-0409).

`timeline` puts the trail's changes (`app.workspaces.applies.Listed`) newest first and derives the outside rows;
`select` applies the filters; `page` cuts one page by its keyset. Nothing here reads a file or the clock.

**The order** (S0240 round 1, the orchestrator's ruling on V2: never the clock, which can step back): the changes
whose pending record reads, by their place in the trail (`seq`, given by the save jobs, which run one at a time), then
the changes with no place (a pending record that cannot be read, or none), newest first by their record file's time and
listed above the others, since they could stand anywhere. Each line's key is `(group, order, change id, slot)`: group 0
for a placed change and its order its `seq` as fixed-width digits, group 1 for one with no place and its order the
file's time as fixed-width UTC text; slot 1 for a change and 0 for the outside row just below it. Every key is
unique and bounded (a change id is a uuid7's 36 characters), so the cursor stays within the decoder's cap. The time
(`at`) is for display and for `since`/`until` only.

**The filters** combine with AND: `account` (one of the record's accounts, exactly: a parent is not its children; a
subtree match would test account names by hand, which the concept counter gives to the engine's grammar alone),
`since` (inclusive) and `until` (exclusive) on the change's time, `client` (the proposer's or the
applier's claimed name, exactly), `reviewed` (`reviewed_of`; `False` takes the changes not known to be reviewed, so
"Not reviewed" never hides one), `entry` (an entry's `key_digest` or `content_hash`: every change that names it, since
two entries written alike share both, so a client is never told "the" change where there may be two). **A change whose
pending record cannot be read, or is missing, is listed under every filter** (it might match: INV-22, S0238's rule
"every read error is its own outcome, never 'absent'").

**Outside changes** (derived, never written), one rule set over each file's sha chain, in `seq` order:
- **a proof:** an `applied` record proves its file was at its `pre_sha` before the save (the save's gate checked it)
  and at its `post_sha` after; it starts the chain again: the shas the file may have are `{post_sha}`;
- **a change that cannot be told** (`unknown`, `pending`): it may have saved, so its `post_sha` joins the shas the file
  may have, but only when its `pre_sha` is one of them (it could not have saved from any other: its gate would have
  refused); its `pre_sha` alone proves nothing (S0240 round 1, DS V-2: adding its `post_sha` whatever its `pre_sha`
  hid a real editor's edit);
- **a change not applied** leaves the file as it was;
- **a break:** an applied record whose `pre_sha` is none of the shas the file may have since the last proof: every way
  the recorded changes could have gone is excluded, so the file was changed outside Finzytrack. The row sits just below
  that change and names each such file with the last applied change before it (S0240 round 1, V5);
- **certain or not:** a change whose pending record cannot be read (or is missing) has no place and no files: it could
  stand anywhere and have changed any file, so while the trail holds one, every outside row is `uncertain` (S0240
  round 1, V1, DS V-1). Before a file's first proof nothing is excluded, so no row is derived.
Outside rows are listed when no filter but `since`/`until` is set, by their later change's time. Stated limits: a file
named by two spellings of its path is two chains; an edit made after the last change shows once the next change exists
(§3.2).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from app.workspaces.applies import Listed

__all__ = [
    "Filters",
    "Key",
    "Line",
    "Outside",
    "OutsideFile",
    "outside_id",
    "page",
    "reviewed_of",
    "select",
    "timeline",
]

type Key = tuple[int, str, str, int]
CHANGE: int = 1
OUTSIDE: int = 0
PLACED: int = 0
UNPLACED: int = 1


@dataclass(frozen=True, slots=True)
class Filters:
    """`changes.list`'s filters (the module's docstring); every field None selects everything."""

    account: str | None = None
    since: datetime | None = None
    until: datetime | None = None
    client: str | None = None
    reviewed: bool | None = None
    entry: str | None = None

    def on_records(self) -> bool:
        """Whether a filter reads a change's record (outside rows have none, so they are left out)."""
        return any(v is not None for v in (self.account, self.client, self.reviewed, self.entry))


@dataclass(frozen=True, slots=True)
class OutsideFile:
    """A file changed outside Finzytrack, and the change that last left it as it was expected to be."""

    path: str
    last_change: str


@dataclass(frozen=True, slots=True)
class Outside:
    """An "Outside change, no Undo" row: the files, the change it was found at, and whether a record that cannot be read
    lies between (then its change may be the difference)."""

    files: tuple[OutsideFile, ...]
    next_change: str
    uncertain: bool


@dataclass(frozen=True, slots=True)
class Line:
    """One row of the list: a change or an outside row, its keyset key, its id and its time."""

    key: Key
    id: str
    at: datetime | None
    change: Listed | None = None
    outside: Outside | None = None


def outside_id(change_id: str) -> str:
    return f"outside-{change_id}"


def _time_text(t: datetime | None) -> str:
    if t is None:
        return ""  # sorts before every time: oldest
    try:
        u = t.astimezone(UTC)
    except (OverflowError, ValueError):  # a time at the calendar's edge (S0240 round 1, DS V-4): its own row, oldest
        return ""
    return f"{u.year:04d}-{u.month:02d}-{u.day:02d}T{u.hour:02d}:{u.minute:02d}:{u.second:02d}.{u.microsecond:06d}"


@dataclass(slots=True)
class _Chain:
    shas: set[str]
    last: str


def timeline(listed: Iterable[Listed]) -> list[Line]:
    """Every change, newest first, with the outside rows derived from the sha chains (the module's docstring)."""
    changes = list(listed)
    placed = sorted(
        (c for c in changes if c.seq is not None and c.summary is not None), key=lambda c: (c.seq, c.change_id)
    )
    unplaced = [c for c in changes if c.seq is None or c.summary is None]
    blind = bool(unplaced)  # a change with no place could stand anywhere: no break is certain
    lines = [Line((UNPLACED, _time_text(c.order), c.change_id, CHANGE), c.change_id, c.at, change=c) for c in unplaced]
    chains: dict[str, _Chain] = {}
    for c in placed:
        order = f"{c.seq:020d}"
        lines.append(Line((PLACED, order, c.change_id, CHANGE), c.change_id, c.at, change=c))
        s = c.summary
        if s is None:  # pragma: no cover (placed changes have a summary)
            continue
        broken: list[OutsideFile] = []
        for f in s.files:
            chain = chains.get(f.path)
            if c.status == "applied":
                if chain is not None and f.pre_sha not in chain.shas:
                    broken.append(OutsideFile(f.path, chain.last))
                chains[f.path] = _Chain({f.post_sha}, c.change_id)
            elif c.status in ("unknown", "pending") and chain is not None and f.pre_sha in chain.shas:
                chain.shas.add(f.post_sha)
        if broken:
            out = Outside(tuple(broken), c.change_id, blind)
            lines.append(Line((PLACED, order, c.change_id, OUTSIDE), outside_id(c.change_id), c.at, outside=out))
    lines.sort(key=lambda line: line.key, reverse=True)
    return lines


def reviewed_of(c: Listed) -> bool | None:
    """Whether a person has reviewed the change (D1): the window applied it (the person pressed Save), or its review
    marker is there; False only when neither and the record reads; None when it cannot be told."""
    if c.summary is not None and c.summary.applier.kind == "window":
        return True
    if c.marker is True:
        return True
    if c.marker is False and c.summary is not None:
        return False
    return None


def _in_time(at: datetime | None, f: Filters) -> bool:
    if at is None:
        return True  # pragma: no cover (a readable record and an outside row always have a time)
    return (f.since is None or at >= f.since) and (f.until is None or at < f.until)


def _account(accounts: Sequence[str], f: Filters) -> bool:
    if f.account is None:
        return True
    return f.account in accounts


def _selects(line: Line, f: Filters) -> bool:
    if line.outside is not None:
        return not f.on_records() and _in_time(line.at, f)
    c = line.change
    if c is None or c.summary is None:
        return True  # a record that cannot be read, or is missing, might match: listed under every filter
    s = c.summary
    reviewed = reviewed_of(c)
    return (
        _in_time(s.at, f)
        and _account(s.accounts, f)
        and (f.client is None or f.client in (s.proposer.client, s.applier.client))
        and (f.reviewed is None or (reviewed is True) == f.reviewed)
        and (f.entry is None or s.names_entry is True)
    )


def select(lines: Iterable[Line], f: Filters) -> list[Line]:
    """The lines the filters select, in their order (the module's docstring)."""
    return [line for line in lines if _selects(line, f)]


def page(lines: Sequence[Line], at: tuple[Key, bool] | None, limit: int) -> tuple[list[Line], bool, bool]:
    """One page of `lines` (newest first): the first `limit` when `at` is None; else the `limit` lines after the key
    (`(key, True)`) or the `limit` lines just before it (`(key, False)`). Answers the page and whether lines come before
    it and after it. A key no line has any more still finds its place (keyset)."""
    if at is None:
        return list(lines[:limit]), False, len(lines) > limit
    key, forward = at
    if forward:
        start = next((i for i, line in enumerate(lines) if line.key < key), len(lines))
        end = min(start + limit, len(lines))
        return list(lines[start:end]), start > 0, end < len(lines)
    end = next((i for i, line in enumerate(lines) if line.key <= key), len(lines))
    start = max(0, end - limit)
    return list(lines[start:end]), start > 0, end < len(lines)
