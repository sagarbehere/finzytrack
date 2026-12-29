"""The Activity list's rules, pure (S0240; `design/specs/shared-layer.md` §3.2 "Finding changes" and "Outside
changes in the timeline", §5 paging, §6 Activity; ADR-0073 decision 3; INV-13, INV-22; BL-0409).

`timeline` puts the trail's changes (`app.workspaces.applies.Listed`) newest first and derives the outside rows;
`select` applies the filters; `page` cuts one page by its keyset. Nothing here reads a file or the clock. Every change
handed in has every record read: a trail with a record that cannot be read is refused before (S0240 round 2; owner,
2026-12-05: "Fail closed (Recommended)"; `app.workspaces.applies`).

**The order** (S0240 round 1, the orchestrator's ruling on V2: never the clock, which can step back): by the change's
place in the trail (`seq`, given by the save jobs, which run one at a time), then its change id. Each line's key is
`(order, change id, slot)`: the `seq` as 18 fixed-width digits (the codec holds it below `trail.MAX_SEQ`), slot 1 for a
change and 0 for the outside row just below it. Every key is unique and bounded (a change id is a uuid7's 36
characters), so the cursor stays within the decoder's cap. The time (`at`) is for display and `since`/`until` only.

**The filters** combine with AND: `accounts` (one of the record's accounts is one of these names, exactly; an empty set
selects nothing: `changes.list` hands in the one account asked, or for a subtree the record names the mirror's subtree
test answers, S0250, BL-0414, so no name is tested here), `since` (inclusive) and `until` (exclusive) on the change's
time, `client` (the proposer's or the applier's claimed name, exactly), `reviewed` (`reviewed_of`; `False` takes the
changes not known to be reviewed, so "Not reviewed" never hides one), `entry` (whether the change names an entry's
`key_digest` or `content_hash`, `Summary.names_entry`: every change that names it, since two entries written alike
share both, so a client is never told "the" change where there may be two), `kind` (the proposer's or the applier's
kind: `window`, `agent` or `assistant`; S0251, BL-0428) and `flagged` (S0251: `True` takes the changes that break one or
more reconciled balances and were saved or cannot be told (S0288, BL-0447: a change not saved broke nothing) and are not
undone by a person (S0301, BL-0505: by the undone rule over the whole trail, `timeline`'s; its undo put the balance
back; one that cannot tell whether it is undone keeps its flag; S0310, BL-0525, owner, 2026-12-12: "Only a person's undo
(Recommended)": the undo must be one the window applied, the person having pressed Save on it, whoever proposed it; an
undo an outside agent or the AI Assistant applied leaves the change flagged until a person looks), `False` every other
change, one whose plan was not checked, that was not saved or that a person undid included, so the two halves partition
the changes whose record is read; a change recorded by a newer Finzytrack is in neither, S0256).

**The names in the trail** (S0251; S-U2 T10): `clients_of` answers the distinct claimed names of either party (a window
party has none), newest first by the trail's place (never the clock), each name at its newest place, the proposer's
before the applier's within one change, at most `most` of them, and how many more. Every change counts, whatever its
status or the filters: the window offers these names in its Who filter.

**What a mark selects** (S0254, S-U2 U2-3: B.2 item 3, D1, D2): `mark_named` takes the changes asked by id, each once
(an id not in the trail: None, nothing marked); `mark_through` takes the changes the list's filters select at or before
`through`'s place (the key `(seq, change id)`, never the clock), so a change applied after the user pressed "Mark all"
is never marked unseen; `through` is found in the whole trail, since the row the user saw may have left the filter since
(another tab marked it); outside rows are never marked; with `skip_flagged` the changes not yet reviewed that break a
reconciled balance (`flagged_of`, as the filter: a change a person undid is not left, S0301 and S0310, judged by the
whole trail even when its undo lies after `through`) are left and counted (each needs a look of its own, D2; round 1,
verifier F1: one already reviewed is not "left"). A change the window applied is reviewed by rule (`reviewed_by_rule`)
and only handed on to be counted under the trail's lock (round 1, RT F2); every other change goes to the create, where a
marker already there is found and counted "there" from the disk, never from the scan's word (fix round 2, RT2-F1).

**A row's net effect** (S0251; S-U2 T7, D9): `ordered_effect` puts the lines of accounts that have a broken reconciled
balance first, then by the account's canonical kind (`KINDS`, ADR-0024; a line of no known kind after the five), then
by account name, then by commodity, names compared by code point. The kind is the record's: a format-1 record holds
none, so its lines' kind is None (S0251, Decisions; the record's format 2, S-U2's U2-1, holds it).

**A change recorded by a newer Finzytrack** (S0256, S-U2 T1): its row has only its time and place; it is selected by
the time filters and `reviewed` (its marker) alone, never by a filter that reads the record, is never reviewed by rule
nor flagged, names no client, and, unless it was not applied, restarts every file's chain (its files are not read, so
no outside row is derived from what it wrote).

**Outside changes** (derived, never written): these rules, taken together, over each file's sha chain in `seq` order.
- **A proof:** an `applied` record proves its file was at its `pre_sha` before the save (the save's gate checked it)
  and at its `post_sha` after; the shas the file may have become `{post_sha}`.
- **A change that cannot be told** (`unknown`, `pending`): it may have saved, so its `post_sha`s join the shas its files
  may have, but only when every one of its files' `pre_sha`s is one of them (a save is all or nothing: its gate checked
  every file; S0240 round 2, R3, V2-1); its `pre_sha`s alone prove nothing (round 1, DS V-2).
- **A change not applied** leaves its files as they were.
- **A break:** an applied record whose `pre_sha` is none of the shas the file may have since the last proof: every way
  the recorded changes could have gone is excluded, so the file was changed outside Finzytrack. The row sits just below
  that change and names each such file with the last applied change before it (round 1, V5). Before a file's first
  proof nothing is excluded, so no row is derived.
Outside rows are listed when no filter but `since`/`until` is set, by their later change's time. Stated limits: a file
named by two spellings of its path is two chains; an edit made after the last change shows once the next change exists
(§3.2); when a change's outcome is lost (`unknown`) and another program edited one of its files just before it
(unsupported while the workspace is open, ADR-0063 amendment of 2026-12-05), a row may name a file the outside edit
did not touch (S0240 round 3, DS1; owner, 2026-12-05: "Stated limit (Recommended)"); and when a pending record is
damaged by something outside Finzytrack and set aside although its change saved, the next applied change shows a
certain outside row for Finzytrack's own edit (round 4, V4-2; the same family, the owner's stated-limit answer).
S0259's settling at open (`app.workspaces.settling`) shrinks the first; the second stays.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime

from app.changes.undone import Undone, undone_of
from app.domain.accounts import KINDS, AccountKind
from app.platform.callers import CallerKind, is_ai_caller
from app.workspaces.applies import Listed, Summary

__all__ = [
    "KINDS",
    "AccountKind",
    "EffectLine",
    "Filters",
    "Key",
    "Line",
    "Marking",
    "Outside",
    "OutsideFile",
    "clients_of",
    "flagged_of",
    "mark_named",
    "mark_through",
    "ordered_effect",
    "outside_id",
    "page",
    "reviewed_by_rule",
    "reviewed_from",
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

    accounts: frozenset[str] | None = None
    since: datetime | None = None
    until: datetime | None = None
    client: str | None = None
    reviewed: bool | None = None
    entry: str | None = None
    kind: CallerKind | None = None
    flagged: bool | None = None
    key: str | None = None
    """S1006 (K1c): an AI app's key id: every change whose proposer or applier has it, under any name."""

    def on_records(self) -> bool:
        """Whether a filter reads a change's record (outside rows have none, so they are left out)."""
        return any(
            v is not None
            for v in (self.accounts, self.client, self.reviewed, self.entry, self.kind, self.flagged, self.key)
        )


@dataclass(frozen=True, slots=True)
class OutsideFile:
    """A file changed outside Finzytrack, and the applied change that last left it as it was expected to be."""

    path: str
    last_change: str


@dataclass(frozen=True, slots=True)
class Outside:
    """An "Outside change, no Undo" row: the files, and the change it was found at."""

    files: tuple[OutsideFile, ...]
    next_change: str


@dataclass(frozen=True, slots=True)
class Line:
    """One row of the list: a change or an outside row, its keyset key, its id and its time; a change's line also holds
    the undone rule's answer for it, judged over the whole trail `timeline` was given (S0301, BL-0505)."""

    key: Key
    id: str
    at: datetime
    change: Listed | None = None
    outside: Outside | None = None
    undone: Undone | None = None
    undone_by_person: bool = False
    """S0310 (BL-0525): the undo that makes it undone (`undone.by`) was applied by the window, a person's."""


def outside_id(change_id: str) -> str:
    return f"outside-{change_id}"


@dataclass(slots=True)
class _Chain:
    shas: set[str]
    last: str


def timeline(listed: Iterable[Listed]) -> list[Line]:
    """Every change, newest first, with the outside rows derived from the sha chains and each change's undone answer
    (`undone_of`, S0301), both over the whole trail, which is what `listed` must be (the module's docstring)."""
    every = list(listed)
    undone = undone_of(every)
    by_id = {c.change_id: c for c in every}
    chains: dict[str, _Chain] = {}
    lines: list[Line] = []
    for c in sorted(every, key=lambda c: (c.seq, c.change_id)):
        order, s = f"{c.seq:018d}", c.summary
        u = undone[c.change_id]
        undoer = by_id.get(u.by) if u.state is True and u.by is not None else None
        person = undoer is not None and reviewed_by_rule(undoer)  # S0310: the window applied the undo
        line = Line((order, c.change_id, CHANGE), c.change_id, s.at, change=c, undone=u, undone_by_person=person)
        lines.append(line)
        if not isinstance(s, Summary):
            if c.status != "not_applied":
                chains.clear()  # S0256: a newer change's files are not read, so nothing is excluded after it
            continue
        broken: list[OutsideFile] = []
        if c.status == "applied":
            for f in s.files:
                chain = chains.get(f.path)
                if chain is not None and f.pre_sha not in chain.shas:
                    broken.append(OutsideFile(f.path, chain.last))
                chains[f.path] = _Chain({f.post_sha}, c.change_id)
        elif c.status in ("unknown", "pending") and all(
            f.path not in chains or f.pre_sha in chains[f.path].shas for f in s.files
        ):
            for f in s.files:
                if f.path in chains:
                    chains[f.path].shas.add(f.post_sha)
        if broken:
            out = Outside(tuple(broken), c.change_id)
            lines.append(Line((order, c.change_id, OUTSIDE), outside_id(c.change_id), s.at, outside=out))
    lines.sort(key=lambda line: line.key, reverse=True)
    return lines


def reviewed_of(c: Listed) -> bool | None:
    """Whether a person has reviewed the change (D1): the window applied it (the person pressed Save), or its review
    marker is there; False when neither; None when the marker cannot be told."""
    return reviewed_from(reviewed_by_rule(c), c.marker)


def reviewed_from(window_saved: bool | None, marker: bool | None) -> bool | None:
    """The review rule (D1) from its two facts, each None when it cannot be told: the window applied the change, and
    its review marker (True there, False not there). Shared by the list and `changes.get` (S0263 fix round 1, verifier
    V2); "not reviewed" only when both are known False (fix round 2, verifier R2-F1)."""
    if window_saved is True or marker is True:
        return True
    return False if window_saved is False and marker is False else None


def reviewed_by_rule(c: Listed) -> bool:
    """Whether the change is reviewed whatever its marker: the window applied it (the person pressed Save; D1). A
    change recorded by a newer Finzytrack is not (its applier is not read; S0256)."""
    return isinstance(c.summary, Summary) and not is_ai_caller(c.summary.applier)


def flagged_of(c: Listed, *, undone: bool | None, by_person: bool) -> bool:
    """Whether the change breaks, or may break, one or more reconciled balances and still needs a person's look: its
    plan's guard flag (S0239), a save that happened or cannot be told (S0288, BL-0447: a change not saved broke
    nothing, as the window's Status and the change's page say; INV-22: "cannot tell" is never "not saved"), and not
    undone by a person (S0301, BL-0505: `undone`, the undone rule's state over the whole trail; an undo put the balance
    back, as the window's Status and the band say since S0280; "cannot tell whether undone", None, stays flagged;
    S0310, BL-0525: `by_person`, the undo was applied by the window, so a person saw the change; an agent's or the
    assistant's undo leaves the flag, D2's "a look each"). A plan not checked is not flagged, nor a change recorded by
    a newer Finzytrack, whose record is not read."""
    s = c.summary
    return (
        isinstance(s, Summary)
        and c.status != "not_applied"
        and not (undone is True and by_person)
        and s.breaks is not None
        and s.breaks >= 1
    )


def _flagged(line: Line) -> bool:
    """`flagged_of` for a change's line, by the undone answer `timeline` gave it (none: not judged, so
    it keeps its flag, as "cannot tell")."""
    c = line.change
    undone = None if line.undone is None else line.undone.state
    return c is not None and flagged_of(c, undone=undone, by_person=line.undone_by_person)


def _in_time(at: datetime, f: Filters) -> bool:
    return (f.since is None or at >= f.since) and (f.until is None or at < f.until)


def _account(accounts: Sequence[str], f: Filters) -> bool:
    return f.accounts is None or not f.accounts.isdisjoint(accounts)


def _selects(line: Line, f: Filters) -> bool:
    if line.outside is not None:
        return not f.on_records() and _in_time(line.at, f)
    c = line.change
    if c is None:  # pragma: no cover (a line is a change or an outside row)
        return False
    s = c.summary
    reviewed = reviewed_of(c)
    if not isinstance(s, Summary):  # S0256: a newer record is told by its time and its marker only
        others = (f.accounts, f.client, f.entry, f.kind, f.flagged, f.key)
        return (
            _in_time(s.at, f)
            and all(v is None for v in others)
            and (f.reviewed is None or (reviewed is True) == f.reviewed)
        )
    return (
        _in_time(s.at, f)
        and _account(s.accounts, f)
        and (f.client is None or f.client in (s.proposer.client, s.applier.client))
        and (f.key is None or f.key in (s.proposer.key, s.applier.key))
        and (f.reviewed is None or (reviewed is True) == f.reviewed)
        and (f.entry is None or s.names_entry is True)
        and (f.kind is None or f.kind in (s.proposer.kind, s.applier.kind))
        and (f.flagged is None or _flagged(line) == f.flagged)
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


def clients_of(listed: Iterable[Listed], most: int) -> tuple[list[str], int]:
    """The distinct claimed names in the trail, newest first, at most `most`, and how many more (the module's
    docstring)."""
    names: dict[str, None] = {}
    for c in sorted(listed, key=lambda c: (c.seq, c.change_id), reverse=True):
        if not isinstance(c.summary, Summary):
            continue  # a newer record's parties are not read (S0256)
        for party in (c.summary.proposer, c.summary.applier):
            if party.client:
                names.setdefault(party.client)
    every = list(names)
    return every[:most], max(0, len(every) - most)


@dataclass(frozen=True, slots=True)
class EffectLine:
    """A line of a change's net effect, with its account's canonical kind (None: the record holds none)."""

    account: str
    commodity: str
    delta: str
    kind: AccountKind | None


def ordered_effect(lines: Iterable[EffectLine], broken: frozenset[str]) -> list[EffectLine]:
    """The lines in the server's order (the module's docstring); `broken` names the accounts of the change's broken
    reconciled balances."""

    def rank(x: EffectLine) -> tuple[bool, int, str, str]:
        kind = len(KINDS) if x.kind is None else KINDS.index(x.kind)
        return (x.account not in broken, kind, x.account, x.commodity)

    return sorted(lines, key=rank)


@dataclass(frozen=True, slots=True)
class Marking:
    """What a mark selected (the module's docstring, "What a mark selects"): the changes whose marker is to be made (a
    marker already there is found by the create), the changes reviewed by rule (the window's own saves), each in the
    order chosen, and how many flagged changes not yet reviewed `skip_flagged` left."""

    create: tuple[str, ...]
    reviewed: tuple[str, ...]
    left_flagged: int


def _marking(chosen: Iterable[Listed], *, flagged: frozenset[str] = frozenset()) -> Marking:
    """The marking of `chosen`; `flagged` names the chosen changes `skip_flagged` leaves when not yet reviewed."""
    create: list[str] = []
    reviewed: list[str] = []
    left = 0
    for c in chosen:
        if reviewed_by_rule(c):
            reviewed.append(c.change_id)
        elif c.change_id in flagged and c.marker is not True:
            left += 1  # round 1, verifier F1: only a change not yet reviewed is "left: review each one"
        else:
            # fix round 2 (RT2-F1): a change whose marker the scan saw goes to the create too, so the locked step
            # counts it from the marker on disk ("there"), never from the scan's word
            create.append(c.change_id)
    return Marking(tuple(create), tuple(reviewed), left)


def mark_named(listed: Iterable[Listed], ids: Sequence[str]) -> Marking | None:
    """The changes asked by id, each once, in the order asked; None when one is not in the trail."""
    by_id = {c.change_id: c for c in listed}
    asked = list(dict.fromkeys(ids))
    if any(i not in by_id for i in asked):
        return None
    return _marking(by_id[i] for i in asked)


def mark_through(listed: Iterable[Listed], through: str, f: Filters, *, skip_flagged: bool) -> Marking | None:
    """The changes `f` selects at or before `through`'s place, newest first, the flagged ones not yet reviewed left
    when `skip_flagged`; None when `through` is not in the trail."""
    every = list(listed)
    last = next(((c.seq, c.change_id) for c in every if c.change_id == through), None)
    if last is None:
        return None
    lines = [
        line
        for line in select(timeline(every), f)
        if line.change is not None and (line.change.seq, line.change.change_id) <= last
    ]
    flagged = frozenset(line.id for line in lines if skip_flagged and _flagged(line))
    return _marking((line.change for line in lines if line.change is not None), flagged=flagged)
