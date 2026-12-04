"""The Activity list's rules, pure (S0240; `design/specs/shared-layer.md` §3.2 "Finding changes" and "Outside changes
in the timeline", §5 paging, §6 Activity; ADR-0073 decision 3; INV-13, INV-22; BL-0409).

`timeline` puts the trail's changes (`app.workspaces.applies.Listed`) newest first and derives the outside rows;
`select` applies the filters; `page` cuts one page by its keyset. Nothing here reads a file or the clock.

**The order:** a change's time (its pending record's, else its outcome's, else its record file's modification time for
a record that cannot be read; none sorts oldest), then its change id. Each line's key is `(time, change id, slot)`, the
time as fixed-width UTC text, slot 1 for a change and 0 for the outside row just below it, so every key is unique and
bounded (a change id is at most 64 characters): the cursor stays within the decoder's cap.

**The filters** combine with AND: `account` (the record's accounts: exactly, or the account and every account below it
for `subtree`), `since` (inclusive) and `until` (exclusive) on the change's time, `client` (the proposer's or the
applier's claimed name, exactly), `reviewed` (`reviewed_of`; `False` takes the changes not known to be reviewed, so
"Not reviewed" never hides one), `entry` (an entry's `key_digest` or `content_hash`: every change that names it, since
two entries written alike share both, so a client is never told "the" change where there may be two). **A change whose
pending record cannot be read, or is missing, is listed under every filter** (it might match: INV-22, S0238's rule
"every read error is its own outcome, never 'absent'").

**Outside changes** (derived, never written): per file path, in time order, the SHA-256 the file may have after the
records so far: after an `applied` change its `post_sha`; after a change that cannot be told (`unknown`, `pending`)
its `pre_sha` or its `post_sha`, added to what it may have had; after a `not_applied` one what it had. Only an
`applied` record's `pre_sha` is proven (the save's gate checked the file was at it), so only there is a break looked
for: a `pre_sha` the file could not have had is an "Outside change, no Undo" row just below that change, naming each
such file and the change that last left it. The row is `uncertain` when a change whose record cannot be read lies
between (its change may be the difference), or has no time at all (it could stand anywhere). Outside rows are listed
when no filter but `since`/`until` is set, by their later change's time. Stated limits: a file named by two spellings of
its path is two chains; an edit made after the last change shows once the next change exists (§3.2).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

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

type Key = tuple[str, str, int]
CHANGE: int = 1
OUTSIDE: int = 0


@dataclass(frozen=True, slots=True)
class Filters:
    """`changes.list`'s filters (the module's docstring); every field None selects everything."""

    account: str | None = None
    account_match: Literal["exact", "subtree"] = "exact"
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
    u = t.astimezone(UTC)
    return f"{u.year:04d}-{u.month:02d}-{u.day:02d}T{u.hour:02d}:{u.minute:02d}:{u.second:02d}.{u.microsecond:06d}"


@dataclass(slots=True)
class _Chain:
    shas: frozenset[str]
    last: str
    at: int


def timeline(listed: Iterable[Listed]) -> list[Line]:
    """Every change, newest first, with the outside rows derived from the sha chains (the module's docstring)."""
    ascending = sorted(listed, key=lambda c: (_time_text(c.order), c.change_id))
    chains: dict[str, _Chain] = {}
    unclear: list[int] = []
    # a record that cannot be read and has no time could stand anywhere: every break may be its change
    unplaced = any(c.order is None and c.summary is None for c in ascending)
    lines: list[Line] = []
    for i, c in enumerate(ascending):
        text = _time_text(c.order)
        lines.append(Line((text, c.change_id, CHANGE), c.change_id, c.at, change=c))
        s = c.summary
        if s is None:
            unclear.append(i)  # its files cannot be known
            continue
        broken: list[OutsideFile] = []
        uncertain = False
        for f in s.files:
            chain = chains.get(f.path)
            if c.status == "applied" and chain is not None and f.pre_sha not in chain.shas:
                broken.append(OutsideFile(f.path, chain.last))
                uncertain = uncertain or unplaced or any(chain.at < u < i for u in unclear)
            if c.status == "applied":
                chains[f.path] = _Chain(frozenset({f.post_sha}), c.change_id, i)
            elif c.status in ("unknown", "pending"):
                before = chain.shas if chain is not None else frozenset({f.pre_sha})
                chains[f.path] = _Chain(before | {f.post_sha}, c.change_id, i)
        if broken:
            out = Outside(tuple(broken), c.change_id, uncertain)
            lines.append(Line((text, c.change_id, OUTSIDE), outside_id(c.change_id), c.at, outside=out))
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
    if f.account_match == "subtree":
        below = f.account + ":"
        return any(a == f.account or a.startswith(below) for a in accounts)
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
        and (f.entry is None or f.entry in s.digests)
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
