"""The one session store of every stage family (A-import B.2 "The session" and "One store, two families", JB-3;
B.3 "Session store"; shared-layer §2.8; S0307).

**On disk, read per call, never held in memory** (T8; ADR-0011): `local/<key>/<family folder>/<session_id>/` holds

- `drafts-<source_id>.<n>.jsonl`: one segment of a source's drafts as read, one JSON object per line, **written
  once**, with `drafts-<source_id>.<n>.idx`, each draft's byte offset as 8 bytes (a page read seeks, never reads the
  whole file). A source is its segments in the order the snapshot names them; `n` rises and is in use once;
- `edits.jsonl`: one line per applied call, **appended**: its revision `r`, its `request_id` `q`, its event `e`, its
  answer `a`, its edits `t` (each `[target, ops]`, the target a draft, a ledger entry with its `key_digest`, or a
  pair: `draft_target`, `ledger_target`, `pair_target`), and what it changed of the session (`st` state, `o` owner,
  `s` a source with the one segment the call wrote, `p` plan, `by` the window when it discarded another caller's
  session);
- `answers/<request_id>.json`: the answer of each applied call, written once after its line;
- `session.json`: the snapshot (family, owner, state, revision, plan, sources with each segment's sizes,
  times, `folded_through`, `unfolded`, `kept`), **replaced** after each call.

**The commit point of a call is its edit line** (a create's: its folder renamed into place). After it come its answer
file and the snapshot, each best effort: a failure there never turns the applied call's answer into an error, since
the line carries both (S0307 fix round 1, F2/RT-4). **The log is synced before anything is based on it** (S1515 RT-1):
a line whose sync did not come (the app died first, or the disk refused it) is synced before a repeat is answered from
it and before an answer file, a snapshot or an ending record is written from it, and a create's folder before its repeat
is answered or a second call applied. The last line's answer file is synced by name before another line follows it
(fix round 2, RT2-3). A sync that fails fails that call, and the line is told as a failure until it is
synced. The next call on the session repairs what is missing before it
applies anything: a torn last line (no line break; never applied) is cut away, the last line's answer file is written
(a failure here fails that next call, so only the last line can ever lack its answer file, and a repeat of it is
answered from the line), the snapshot is replaced. A rename whose folder's sync failed (`files.NotDurable`) counts as
made. A create is made whole or not at all: its answer and snapshot are written inside its folder before it is
renamed into place, and their failure fails the create (RT-3). A call that fails before its line leaves no file of
its own: a source's files are removed, and written anew by a retry with the same source id (F8/RT-11).

**Damage** (INV-22): a session is unreadable (`Unreadable`) when what a call reads does not read as the store wrote
it: its folder or a name in it not of its kind (a link, a file where the answers folder belongs; F4, F11), its
snapshot, the lines past the snapshot and the line before them (revisions rise by one past the snapshot and strictly
throughout, RT-12), a named segment's files of other sizes than the snapshot names, the last line's answer file, and a
log that is missing, lacks lines since the last fold (`_unbroken`, S1515 RT-2) or lacks one that fold kept (S1526).
Every read and every write reads these, so the list, a get, a page and a stage agree. **Stated limits:** an earlier
line damaged in place (its size kept; in a session with no sources, any) is read only by a page and a fold (a stage
stays O(1), A-import B.2's cost table): a page refuses it whole, a fold that meets it leaves the session as it is, and
a stage still appends, but not at the byte bound, where it needs the fold. What a disk that refuses a sync and then a
power loss can still cost (a create told as done; a call whose cut back was refused too): shared-layer §2.8 (RT2-2,
RT2-4).

**A repeated `request_id`** (B-J13) answers the first answer and changes nothing: found by its answer file in O(1),
or the last line when its file is missing, before the revision check, so a retry after a lost answer is never applied
twice and never refused as stale. **The call that ended a session** keeps its answer for a repeat after the folder is
gone (`.ended/<session_id>.json`, the last `ENDED_KEPT` of the family), so a retried discard answers its first answer
while another caller's id stays unknown (owner, 2026-12-12, F5: "Unknown (Recommended)"); any other call on an ended
session is `Unknown`. **A create's repeat** is found in the sessions of the very caller (`Caller.same`: kind, key
and conversation, never the name, since S1006), never another thread's. **The revision** rises by one per applied
call; a call naming another `expected_revision` is `Stale`. **The owner** (the snapshot's `owner`, a line's `by`, an
ended record's `owner`) is written as the caller codec's object (`app.platform.callers.caller_json`, the trail's shape;
S1035). **Formats** (shared-layer §2.8): this build writes the session file in format 6 (`FORMAT`;
S1526: an import's lines by hand and edits of postings, and `kept`, the log's size after a fold; S1517, format 5: a
decision on an import's line; S1516, format 4: an import's texts and categories: an edit may hold operations an earlier
build does not know, so that build finds the session not there, never without those edits) and reads formats 5 to 3
(S1515: a source as its segments), of the same shape but `kept`, format 2, whose source is one drafts
file (its one segment, under the same name), and format 1, whose owner is a list, `[kind, client, conversation, key]`
(S1006) or three items with no key (before it). An earlier
format's snapshot is written as format 6 by the session's next call before that call writes anything else, so an older
build finds a later format, never a line it cannot read. A line and an ended record carry no format and are read by
the shape of their owner (a list is format 1's) and source. A snapshot of a higher format that
holds the envelope every format keeps (an integer `format`, its folder's `id`, the store's `family`) is a later
build's: it reads as not there (listed to nobody, every call on it `Unknown`), never as damage, so it is never removed,
swept, folded or written. Stated limit (as S1006's): a build before S1035 reads a format-2 session as damaged.
**One writer** (J-D1): only the owner stages into or proposes from a session; another caller's id is `Unknown`, so
its existence is not told. **The window may discard any session of the family** (`discard`; owner, 2026-12-12: the
user may trash an AI's session even while it works, and the AI's next call fails, so it tells the user to start
again; no take-over: "One rule, no take-over (Recommended)"). The window reads an AI caller's sessions (to name
them in one line with Discard) and never edits them. After the window's discard every call of the AI on that session
is `Unknown`, its repeats of earlier calls too: only the ending call (the window's) keeps its answer.
**The count bound** (`app.platform.staged`): a create past the caller's bound is `Full`; nothing is evicted. **The
byte bound** (a family's `max_bytes`, S1012; an import's since S1510 fix round 2): a call whose line and drafts
would take the session past it (its edit log and its sources' drafts) is `TooLarge`, nothing written (a source's
drafts stop being written as soon as they alone pass the bound). At the bound the session is folded first
and the call then judged again (S1515), so an import whose edits fill it can still be finished; a fold that fails or
meets damage fails the call for that reason, never as `TooLarge` (V-1); a refused call may
leave the session folded, which no read can tell. A call that only takes away (`Step.grows` false)
may pass it by `SHRINK_HEADROOM` only (one request: an undo
at the bound works, a loop of such calls stops; verifier r2, F-R2-2); an end or a plain event is never refused by size.
**The statechart** is the family's table: an event with no row from the session's state is `NotNow`; a state the
table calls an end removes the session's folder (a create's sweep finishes a removal that failed, RT-10); a `held`
state refuses a discard, the window's included (its save's outcome would lose its session).

**A whole read** (`drafts`; S1510 fix round 2, SR-H1): every draft of the named sources with its edits folded, the
edit log read once and each drafts file streamed (O(drafts + e)), the caller's stop asked at each draft.

**Append segments** (S1515): `NewSource.append` adds a batch to a source the session holds, as one new segment, so a
batch costs its own size. The call's line names the segment, so a batch is there whole or not at all; a segment no line
or snapshot names is never read, and the source's next segment or the next fold removes it.

**Hand lines** (`hand_lines`; `drafts` with `hand`; S1526): the drafts that are only edits, on an id no source holds.
The edit that makes one says so (`Family.makes`), so they are read from the log alone, never told apart by reading the
sources. They are in no source's count. The log is all that holds them, so the snapshot states its size after a fold
(`kept`: the bytes of the lines the fold keeps, and of the log as it was, which a crash before its rewrite leaves), and
a log of another size is damage (BL-1551).

**The fold** (keyed by edit target): a page of drafts applies, to each draft in it, the ops of every line past
`folded_through` that targets it, in revision order (O(page + e)). When the lines since the last fold, with
`SEGMENT_CHARGE` for each segment past a source's first, outgrow the drafts and the lines that fold kept
(`_maybe_fold`; amortised linear), each source's segments and edits are folded into one new segment, streamed (the log
held as bytes, once, at most; BL-1543): the new files are written beside the old, the snapshot naming them is the fold's
commit point (once renamed, never undone, F1/RT-1), then the old segments and the folded edits go; every drafts file
the snapshot does not name (a crash's leftover) is removed by the next fold (RT-14). Edits of other targets
(Reconcile's ledger entries and pairs), and of a draft target no source holds (RT-7: I6's hand lines), are kept, fold
after fold. **The contract a family keeps:** a draft id names
one draft in a session for its life (a source never holds a draft id another source or an edit already used for
another draft).

**The stop check** (T7): a source's drafts are written with the caller's `stop`, asked before each draft; a stop
writes nothing and leaves the session at its revision (`StoppedWrite`).

**Concurrency:** every call that writes a session's files holds that session's turn in the app's queue map
(`app.workspaces.queues`, one map for every open of every workspace, RT-2), and a create holds its owner's creation
turn. Reads (`view`, `views`, `page`) take no turn: a read compares the snapshot before and after it and reads again
when a write changed it meanwhile, so it never sees a session half written nor calls it damaged for that (RT-5, F6,
RT-6). The store itself takes no lock. A create's sweep removes the folders of ended sessions without their turn: no
call writes an ended session.
**No deletion by age** (D9): a session ends only by its statechart (committed, discarded), unless its family names an
`idle` time: then a create of an AI caller releases that caller's count's sessions untouched for that long before it
counts (S1012: the Transactions draft family, the plan store's TTL; never the window's, never another count's).

**A family with no sources** (S1012, the Transactions draft) keeps its whole state in its edit lines: `edits` reads the
owner's whole log in revision order (O(lines); nothing is folded away, so a line missing from the log is damage), and
`answer_of` reads one applied request's first answer in O(1).
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any, BinaryIO, Final, cast

from app.platform.adapters import session_files as files
from app.platform.callers import BadCaller, Caller, caller_json, caller_of, is_ai_caller
from app.platform.staged import SHRINK_HEADROOM, Chart, bound_for, bytes_bound, count_key

__all__ = [
    "Answered",
    "Damaged",
    "Edit",
    "Family",
    "Full",
    "NewSource",
    "NotNow",
    "Reused",
    "Segment",
    "SessionStore",
    "Source",
    "Stale",
    "Step",
    "StoppedRead",
    "StoppedWrite",
    "TooLarge",
    "Unknown",
    "Unreadable",
    "View",
    "draft_target",
    "is_draft_target",
    "ledger_target",
    "pair_target",
    "valid_id",
]

SESSION: Final = "session.json"
EDITS: Final = "edits.jsonl"
ANSWERS: Final = "answers"
ENDED: Final = ".ended"
ENDED_KEPT: Final = 256
"""How many ended sessions of a family keep their ending call's answer for a repeat (the oldest goes first)."""
FORMAT: Final = 6
"""The session file's format this build writes. A new kind of edit raises it, whatever the family (S1516; shared-layer
§2.8): 6, S1526's lines by hand and edits of postings, with the log's size after a fold; 5, S1517's decisions; 4,
S1516's texts and categories. Format 3, S1515: a source as its segments, the whole lines counted; format 2, S1035: the
owner as the caller codec's object. It reads 1 to 5, and a higher one by its envelope as a later build's (`_newer`)."""
SEGMENT_CHARGE: Final = 1 << 16
"""What each segment past a source's first counts toward the fold, in bytes: a source appended to in any batches costs
at most this much rewriting per batch, and at the 64 MiB bound a session holds about a thousand segments at most."""
OFFSET_BYTES: Final = 8
TAIL_BLOCK: Final = 1 << 16
ID: Final = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def valid_id(text: str) -> bool:
    """A session, source or request id of the store: a lower-case UUID (safe as a file name)."""
    return ID.fullmatch(text) is not None


def draft_target(draft_id: str) -> str:
    return f"d:{draft_id}"


def is_draft_target(target: str) -> bool:
    """Whether an edit targets a draft (its kind is the target's first letter: `d`, `l` or `p`)."""
    return target[:1] == "d"


def ledger_target(entry_id: str, key_digest: str) -> str:
    return f"l:{entry_id}@{key_digest}"


def pair_target(first: str, second: str) -> str:
    return f"p:{first}+{second}"


BAD_CALL: Final = (
    "the session store was called with an id of another shape, a source id used twice or a step without its request's"
    " digest"
)


class BadCall(ValueError):
    """A call the store's callers never make (an id of another shape, a source id used twice): a bug of ours."""


class Unreadable(Exception):
    """A session whose files do not read as the store wrote them (damaged, or not ours): refused whole (INV-22)."""


@dataclass(frozen=True, slots=True)
class Family:
    """One stage family (`app.platform.staged`): its name (its bound's), its folder, its statechart, and how one
    edit's ops apply to a record (pure)."""

    name: str
    folder: str
    chart: Chart
    fold: Callable[[dict[str, Any], Any], dict[str, Any]]
    idle: timedelta | None = None
    """How long an AI caller's session may go untouched before a create of the same count releases it (S1012: the
    Transactions draft's "Release", the plan store's TTL); None: never by age (Import's D9). The window's never are."""
    makes: Callable[[Any], bool] | None = None
    """Whether one edit's ops make a draft no source holds (a hand line; the module's docstring); None: none does."""


@dataclass(frozen=True, slots=True)
class Segment:
    """One drafts file of a source, written once: its number (in its name; a source never names one twice), its draft
    count and its bytes."""

    number: int
    drafts: int
    size: int


@dataclass(frozen=True, slots=True)
class Source:
    """A source of drafts in a session: its id, the family's facts about it, and its segments in the order added."""

    source_id: str
    meta: Mapping[str, Any]
    segments: tuple[Segment, ...]

    @property
    def drafts(self) -> int:
        return sum(s.drafts for s in self.segments)

    @property
    def size(self) -> int:
        return sum(s.size for s in self.segments)


@dataclass(frozen=True, slots=True)
class View:
    """A session as its snapshot and the lines past it say (no drafts in it)."""

    session_id: str
    family: str
    owner: Caller
    state: str
    revision: int
    plan_id: str | None
    sources: tuple[Source, ...]
    created: str
    touched: str
    folded_through: int = 0
    unfolded: int = 0
    kept: tuple[int, int] | None = (0, 0)
    """The log's size at the last fold: of the lines it keeps, and before its rewrite. None: a build that did not state
    it folded the session."""


@dataclass(frozen=True, slots=True)
class NewSource:
    """A source to add: its id, facts and drafts (each a JSON object with a `draft_id`), read lazily, once. `append`:
    the drafts go after those of a source the session holds (one new segment), and the facts replace its facts."""

    source_id: str
    meta: Mapping[str, Any]
    drafts: Iterable[Mapping[str, Any]]
    append: bool = False


_KEEP: Final = "\x00keep"


@dataclass(frozen=True, slots=True)
class Step:
    """One call's change: its statechart event, its edits (`[target, ops]`), a source to add, the plan it now holds
    (`_KEEP` keeps the one it has), its answer, made from the session after it (stored for a repeat), and `body`, a
    digest of the call's request (`app.ops.fields.request_digest`): a repeat of its request id with another body is
    `Reused` (S0307 fix round 3, RT2-3). `body` is required and never empty (S0307 verifier r3, V3-2; S1500): a stage
    that forgot its digest would answer a repeat with another body as if it were the same request, so the store
    refuses it (`BadCall`)."""

    event: str
    answer: Callable[[View], Any]
    edits: tuple[tuple[str, Any], ...] = ()
    source: NewSource | None = None
    plan_id: str | None = _KEEP
    body: str = field(kw_only=True)
    grows: bool = True
    """Whether the call adds to what the session holds; one that only takes away (a draft's remove) may pass the
    family's byte bound by `SHRINK_HEADROOM` only (S1012)."""


@dataclass(frozen=True, slots=True)
class Answered:
    answer: Any
    view: View | None
    repeated: bool = False


@dataclass(frozen=True, slots=True)
class Unknown:
    """No such session for this caller (never there, another caller's, or ended)."""


@dataclass(frozen=True, slots=True)
class Reused:
    """The request id was applied before for another request (another body): refused, nothing changed (RT2-3)."""


@dataclass(frozen=True, slots=True)
class Stale:
    revision: int


@dataclass(frozen=True, slots=True)
class NotNow:
    """The family's table has no row for this event in the session's `state`."""

    state: str
    held: bool


@dataclass(frozen=True, slots=True)
class Full:
    """The caller holds as many sessions of the family as its bound allows."""

    bound: int


@dataclass(frozen=True, slots=True)
class Damaged:
    """A session folder whose files do not read: whose it is cannot be told. Only the window is shown it, and only
    the window may remove it (`remove_damaged`), the way out of INV-22's refusal; it counts in no caller's bound."""

    session_id: str


@dataclass(frozen=True, slots=True)
class TooLarge:
    """The call's line would take the session's log past the family's byte bound: nothing was written (S1012)."""

    bound: int


class _OverBound(Exception):
    def __init__(self, bound: int) -> None:
        super().__init__(bound)
        self.bound = bound


class StoppedRead(Exception):
    """The caller's stop came while the drafts were read (`SessionStore.drafts`): nothing was decided."""


@dataclass(frozen=True, slots=True)
class StoppedWrite:
    """The caller's stop came while the source was written: nothing was applied."""


type Outcome = Answered | Reused | Unknown | Stale | NotNow | Full | StoppedWrite | TooLarge
type Edit = tuple[int, str, Any]
"""One edit of a session's log: the revision of its line, its target and its ops."""


@dataclass(frozen=True, slots=True)
class _Earlier:
    """The first answer of a request id and the digest of its request's body (an answer may itself be JSON null, so
    None means "none")."""

    answer: Any
    body: str

    def outcome(self, step: Step, view: View | None) -> Answered | Reused:
        """The repeat's answer: the first one for the same request, `Reused` for another body (RT2-3)."""
        return Answered(self.answer, view, repeated=True) if self.body == step.body else Reused()


def _earlier_of(raw: Mapping[str, Any]) -> _Earlier:
    """The answer a line, an answer file or an ending record keeps: `a` the answer, `h` its request's digest."""
    if "a" not in raw or not isinstance(raw.get("h", ""), str):
        raise Unreadable
    return _Earlier(raw["a"], raw.get("h", ""))


def _owner(raw: Any) -> Caller:
    """An owner as written by either format, by its shape (a line's `by` and an ended record carry no format): the
    caller codec's object (format 2), or format 1's list (`_owner_1`)."""
    return _owner_1(raw) if isinstance(raw, list) else _owner_2(raw)


def _owner_2(raw: Any) -> Caller:
    """An owner as format 2 writes it: the caller codec's object (`caller_json`, the trail's shape)."""
    try:
        return caller_of(raw)
    except BadCaller:
        raise Unreadable from None


def _owner_1(raw: Any) -> Caller:
    """An owner as format 1 wrote it: `[kind, client, conversation, key]` (S1006), or the three items every session
    written before it holds (no key: INV-21 as the K1c dispatch asks it); read through the caller codec, so a kind, a
    name and a key are held to one rule. A key is an AI app's id (`agent` only)."""
    if not (isinstance(raw, list) and len(raw) in (3, 4)):  # pyright: ignore[reportUnknownArgumentType]
        raise Unreadable
    items = [*cast("list[Any]", raw), None][:4]  # three items: no key
    return _owner_2(dict(zip(("kind", "client", "conversation", "key"), items, strict=True)))


def _dumps(value: Any) -> bytes:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=True, default=_encode).encode("ascii")


def _encode(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    msg = f"not JSON: {type(value).__name__}"
    raise TypeError(msg)


def _loads(data: bytes) -> Any:
    try:
        return json.loads(data, parse_float=Decimal)
    except ValueError as e:  # UnicodeDecodeError and JSONDecodeError are ValueErrors
        raise Unreadable from e


def _source_json(s: Source) -> dict[str, Any]:
    segments = [[x.number, x.drafts, x.size] for x in s.segments]
    return {"id": s.source_id, "meta": dict(s.meta), "segments": segments}


def _source(raw: Any) -> Source:
    """A source as written, by its shape (a line carries no format): format 3's segments, or the one drafts file of a
    generation that formats 1 and 2 name, which is that source's one segment (its file's name is the same)."""
    try:
        sid, meta = raw["id"], raw["meta"]
        held = raw["segments"] if "segments" in raw else [[raw["gen"], raw["drafts"], raw["size"]]]
        segments = tuple(Segment(_int(number), _int(n), _int(size)) for number, n, size in held)
    except (KeyError, TypeError, ValueError) as e:
        raise Unreadable from e
    if not (isinstance(sid, str) and valid_id(sid) and isinstance(meta, dict)):
        raise Unreadable
    if not segments or len({s.number for s in segments}) != len(segments):
        raise Unreadable  # a segment named twice would show its drafts twice
    return Source(sid, meta, segments)  # pyright: ignore[reportUnknownArgumentType]


def _with(sources: tuple[Source, ...], new: Source) -> tuple[Source, ...]:
    """The sources after a call that wrote `new`: a source of its own at the end, or, when the session holds its id,
    that source with `new`'s facts and its segments after the ones there."""
    if all(s.source_id != new.source_id for s in sources):
        return (*sources, new)
    return tuple(
        Source(s.source_id, new.meta, (*s.segments, *new.segments)) if s.source_id == new.source_id else s
        for s in sources
    )


def _snapshot_json(v: View) -> dict[str, Any]:
    return {
        "format": FORMAT,
        "family": v.family,
        "id": v.session_id,
        "owner": caller_json(v.owner),
        "state": v.state,
        "revision": v.revision,
        "plan": v.plan_id,
        "sources": [_source_json(s) for s in v.sources],
        "created": v.created,
        "touched": v.touched,
        "folded_through": v.folded_through,
        "unfolded": v.unfolded,
        "kept": None if v.kept is None else list(v.kept),
    }


@dataclass(slots=True)
class _Line:
    r: int
    q: str
    size: int  # its bytes in the file, the line break included
    raw: dict[str, Any] = field(default_factory=lambda: {})


@dataclass(frozen=True, slots=True)
class _Loaded:
    """A session as a call reads it: its view, its last whole line, the length to cut a torn last line back to, whether
    the last line's answer file is in place, whether the snapshot is behind the lines, whether it has ended, and
    whether its snapshot is of an earlier format."""

    view: View
    last: _Line | None
    whole: int | None
    answered: bool
    behind: bool
    ended: bool
    earlier_format: bool = False


def _drafts_name(source_id: str, number: int) -> str:
    return f"drafts-{source_id}.{number}.jsonl"


def _idx_name(source_id: str, number: int) -> str:
    return f"drafts-{source_id}.{number}.idx"


def _names(source: Source) -> list[str]:
    """The files of a source's segments."""
    return [name(source.source_id, s.number) for s in source.segments for name in (_drafts_name, _idx_name)]


class SessionStore:
    """One family's sessions in one workspace's machine-local folder (the module's docstring). Made per call: it
    holds only its folder, family and clock."""

    __slots__ = ("_family", "_now", "_root")

    def __init__(self, local: Path, family: Family, now: Callable[[], datetime]) -> None:
        self._root = local / family.folder
        self._family = family
        self._now = now

    # -- reads ------------------------------------------------------------------------------------------------------

    def view(self, viewer: Caller, session_id: str) -> View | Unknown:
        """The session as `viewer` may see it: its owner, or the window reading an agent's (read-only). A damaged
        session raises `Unreadable` to the window and is `Unknown` to an AI caller (whose it is cannot be told)."""
        if not valid_id(session_id):
            return Unknown()
        try:
            loaded = self._read(session_id)
        except Unreadable:
            if not is_ai_caller(viewer):
                raise
            return Unknown()
        if loaded is None or loaded.ended or not _may_read(viewer, loaded.view.owner):
            return Unknown()
        return loaded.view

    def views(self, viewer: Caller) -> list[View | Damaged]:
        """Every session `viewer` may see, oldest first, then the damaged ones (the window only)."""
        out: list[View | Damaged] = []
        for got in self._scan():
            if isinstance(got, Damaged):
                if not is_ai_caller(viewer):
                    out.append(got)
            elif not got.ended and _may_read(viewer, got.view.owner):
                out.append(got.view)
        return sorted(
            out, key=lambda v: ("~", "", v.session_id) if isinstance(v, Damaged) else ("", v.created, v.session_id)
        )

    def remove_damaged(self, window: Caller, session_id: str) -> bool:
        """The window removes a damaged session (its way out); False when the session reads or is not there."""
        if is_ai_caller(window) or not valid_id(session_id):
            return False
        try:
            self._read(session_id)
        except Unreadable:
            files.retire_folder(self._root, session_id)
            return True
        return False

    def earlier(self, owner: Caller, session_id: str | None, request_id: str, body: str) -> Answered | Reused | None:
        """The first answer of `request_id` when `owner` applied it before (in `session_id`, or, for a create, in any of
        its open sessions), `Reused` when that was another request (`body`), else None: taken before a call does work
        that a repeat must not redo (S1500: `import.parse_file` reads its file only for a new request, so a
        retry after a lost answer answers the first result even when the file is gone since). A damaged session, an
        ended one or another caller's is None here: the call itself then answers as it would. It changes nothing a
        reader sees, but is no mere read: what it answers from is synced first, as `create` and `stage` do (RT-1,
        RT2-1), so a sync that fails fails it."""
        if not valid_id(request_id):
            return None
        try:
            if session_id is None:
                candidates = [got for got in self._scan() if isinstance(got, _Loaded)]
            else:
                one = self._read(session_id) if valid_id(session_id) else None
                candidates = [] if one is None else [one]
            for loaded in candidates:
                v = loaded.view
                if loaded.ended or not v.owner.same(owner):
                    continue
                found = self._repeat(v.session_id, request_id, loaded)
                if found is not None:
                    files.sync_folder(self._root)  # a crash may have come before the create's own sync (RT2-1)
                    return Answered(found.answer, v, repeated=True) if found.body == body else Reused()
        except Unreadable:
            return None
        return None

    def full(self, owner: Caller) -> Full | None:
        """`Full` when `owner` holds as many open sessions as its bound allows, else None: a read, taken before a call
        does work that a create would refuse (S1500 fix round 1, V-8: `import.parse_file` reads no file for a caller
        at its bound). The create checks again under its own key."""
        bound = bound_for(self._family.name, owner)
        if bound is None:
            return None
        held = [
            got
            for got in self._scan()
            if isinstance(got, _Loaded) and not got.ended and count_key(got.view.owner) == count_key(owner)
        ]
        return Full(bound) if len(held) >= bound else None

    def read_edits[T](
        self, owner: Caller, session_id: str, read: Callable[[View, Callable[[], Iterator[Edit]]], T]
    ) -> tuple[View, T] | Unknown:
        """`read` over the whole edit log of `owner`'s session (S1012: a family with no sources, the Transactions draft,
        keeps its state in its lines). `read` gets the session's view and `log`: each call of `log` streams the edits
        again, in revision order, `(revision, target, ops)` per edit, one line held at a time (S1012 RT-3/F2: a page of
        a large draft costs memory for the page, never for the log). Only the owner reads it (`Caller.same`);
        another caller, an ended session and a missing one are `Unknown`. A damaged session raises `Unreadable` to the
        window and is `Unknown` to an AI caller, as `view`: so does a log `read` streams to its end whose lines are not
        1 to the revision, once each and in order, when nothing was folded away (a line lost from the middle would be a
        lost call). Settled against a write meanwhile: `read` may run again, so it must have no effect of its own."""
        if not valid_id(session_id):
            return Unknown()
        try:
            return self._settled(session_id, partial(self._read_edits, owner, session_id, read))
        except Unreadable:
            if not is_ai_caller(owner):
                raise
            return Unknown()

    def edits(self, owner: Caller, session_id: str) -> tuple[View, list[Edit]] | Unknown:
        """The whole edit log of `owner`'s session as a list (`read_edits`, every edit held: O(log) memory)."""
        return self.read_edits(owner, session_id, lambda _v, log: list(log()))

    def _read_edits[T](
        self, owner: Caller, session_id: str, read: Callable[[View, Callable[[], Iterator[Edit]]], T]
    ) -> tuple[View, T] | Unknown:
        loaded = self._load(session_id)
        if loaded is None or loaded.ended or not loaded.view.owner.same(owner):
            return Unknown()
        v = loaded.view
        whole = not v.sources and v.folded_through == 0
        path = self._root / session_id / EDITS
        return v, read(v, partial(_streamed, path, v.revision if whole else None))

    def last_edits(self, owner: Caller, session_id: str) -> tuple[View, list[tuple[str, Any]]] | Unknown:
        """`owner`'s open session and the edits of its last applied line (O(1): the tail the store reads anyway; S1012:
        a draft refuses a stage after a line it cannot read, RT-4/F7, F8). Unknown and `Unreadable` as `read_edits`.
        Taken inside the session's turn, so it agrees with the call that follows."""
        if not valid_id(session_id):
            return Unknown()
        try:
            loaded = self._read(session_id)
        except Unreadable:
            if not is_ai_caller(owner):
                raise
            return Unknown()
        if loaded is None or loaded.ended or not loaded.view.owner.same(owner):
            return Unknown()
        try:
            return loaded.view, ([] if loaded.last is None else _edits_of(loaded.last))
        except Unreadable:
            if not is_ai_caller(owner):
                raise
            return Unknown()

    def answer_of(self, owner: Caller, session_id: str, request_id: str) -> Any | None:
        """The first answer of `request_id` in `owner`'s open session (its answer file, or the last line when a crash
        lost that file); None when the session applied no such request, is not `owner`'s or is not open (S1012: a
        draft's remove names steps by the stage call that added them). `Unreadable` when the session does not read.
        Taken inside the session's turn, so it agrees with the call that follows."""
        if not (valid_id(session_id) and valid_id(request_id)):
            return None
        loaded = self._read(session_id)
        if loaded is None or loaded.ended or not loaded.view.owner.same(owner):
            return None
        earlier = self._repeat(session_id, request_id, loaded)
        return None if earlier is None else earlier.answer

    def page(self, viewer: Caller, session_id: str, source_id: str, start: int, count: int) -> list[dict[str, Any]]:
        """Drafts `start` to `start + count` of a source, each with its edits folded in (O(page + e))."""
        if not valid_id(session_id):
            return []
        try:
            return self._settled(session_id, partial(self._page, viewer, session_id, source_id, start, count))
        except Unreadable:
            if not is_ai_caller(viewer):
                raise
            return []

    def _page(self, viewer: Caller, session_id: str, source_id: str, start: int, count: int) -> list[dict[str, Any]]:
        loaded = self._load(session_id)
        if loaded is None or loaded.ended or not _may_read(viewer, loaded.view.owner):
            return []
        v = loaded.view
        source = next((s for s in v.sources if s.source_id == source_id), None)
        if source is None or start >= source.drafts or count <= 0:
            return []
        folder = self._root / session_id
        end = min(source.drafts, start + count)
        records: list[dict[str, Any]] = []
        at = 0  # the place of the segment's first draft in the source
        for segment in source.segments:
            first, last = max(start - at, 0), min(end - at, segment.drafts)
            if first < last:
                records.extend(_slice(folder, source_id, segment, first, last))
            at += segment.drafts
        wanted = {draft_target(str(r.get("draft_id"))): i for i, r in enumerate(records)}
        for line in self._lines(folder, v.folded_through, after=v.folded_through):
            for target, ops in _edits_of(line):
                i = wanted.get(target)
                if i is not None:
                    records[i] = self._family.fold(records[i], ops)
        return records

    def drafts[T](
        self,
        viewer: Caller,
        session_id: str,
        source_ids: Collection[str],
        keep: Callable[[dict[str, Any]], T],
        stop: Callable[[], bool],
        *,
        hand: bool = False,
    ) -> list[T]:
        """Every draft of the named sources, in the session's order and each source's, and with `hand` the hand lines
        after them, of the same state of the session; each with its edits folded in, given to
        `keep` and kept as it answers (O(drafts + e): the edit log read once, each drafts file streamed; S1510 fix
        round 2, SR-H1: a page read per hundred drafts read the whole log each time). `stop` is asked at each draft
        (`StoppedRead`). `Unreadable` as a page; none for a session `viewer` may not read."""
        if not valid_id(session_id):
            return []
        return self._settled(session_id, partial(self._drafts, viewer, session_id, source_ids, keep, stop, hand))

    def _drafts[T](
        self,
        viewer: Caller,
        session_id: str,
        source_ids: Collection[str],
        keep: Callable[[dict[str, Any]], T],
        stop: Callable[[], bool],
        hand: bool,
    ) -> list[T]:
        loaded = self._load(session_id)
        if loaded is None or loaded.ended or not _may_read(viewer, loaded.view.owner):
            return []
        v = loaded.view
        folder = self._root / session_id
        out: list[T] = []
        held = [s for s in v.sources if s.source_id in source_ids]
        ops, made = self._read_ops(folder, v, stop, sources=bool(held), hand=hand)
        for s in held:
            for draft in _records(folder, s):
                if stop():
                    raise StoppedRead
                out.append(keep(self._folded(draft, ops)))
        out.extend(keep(self._folded({"draft_id": target[2:]}, made)) for target in made)
        return out

    def hand_lines[T](
        self, viewer: Caller, session_id: str, keep: Callable[[dict[str, Any]], T], stop: Callable[[], bool]
    ) -> list[T]:
        """The drafts edits made (the module's docstring, "Hand lines"), in the order made, each with its edits folded
        into `{"draft_id": id}` and given to `keep`: O(e), whatever the sources hold. `stop`, `Unreadable` and another
        caller's session as `drafts`."""
        return self.drafts(viewer, session_id, (), keep, stop, hand=True)

    def _read_ops(
        self, folder: Path, v: View, stop: Callable[[], bool], *, sources: bool, hand: bool
    ) -> tuple[dict[str, list[bytes]], dict[str, list[bytes]]]:
        """With `sources` the ops of the sources' drafts, as `_draft_ops` past the last fold, and with `hand` those of
        the drafts edits made, in the order made: from the log's start, where a fold keeps them. One pass over the log,
        so a call that lands meanwhile is in both or in neither (S1526 fix round 1, F1)."""
        ops: dict[str, list[bytes]] = {}
        made: dict[str, list[bytes]] = {}
        makes = self._family.makes if hand else None
        for line in self._lines(folder, v.folded_through, after=0 if hand else v.folded_through):
            if stop():
                raise StoppedRead
            for target, op in _edits_of(line):
                if target in made or (makes is not None and is_draft_target(target) and makes(op)):
                    made.setdefault(target, []).append(_dumps(op))
                elif sources and is_draft_target(target) and line.r > v.folded_through:
                    ops.setdefault(target, []).append(_dumps(op))
        return ops, made

    def _draft_ops(
        self, folder: Path, v: View, *, after: int, stop: Callable[[], bool] = lambda: False
    ) -> dict[str, list[bytes]]:
        """Each draft target's ops in the lines past `after`, in revision order, the targets in the order first met:
        kept as bytes, one line parsed at a time (never the parsed values of them all; BL-1543)."""
        ops: dict[str, list[bytes]] = {}
        for line in self._lines(folder, v.folded_through, after=after):
            if stop():
                raise files.Stopped
            for target, op in _edits_of(line):
                if is_draft_target(target):
                    ops.setdefault(target, []).append(_dumps(op))
        return ops

    def _folded(self, draft: dict[str, Any], ops: Mapping[str, list[bytes]]) -> dict[str, Any]:
        for op in ops.get(_target_of(draft), ()):
            draft = self._family.fold(draft, _loads(op))
        return draft

    def _read(self, session_id: str) -> _Loaded | None:
        """A read's load: settled against the writes that land meanwhile (the module's docstring, "Concurrency")."""
        return self._settled(session_id, partial(self._load, session_id))

    def _settled[T](self, session_id: str, read: Callable[[], T]) -> T:
        """`read` run until the session's snapshot is the same before and after it: a write that lands meanwhile (its
        line, its snapshot, a fold's new generation and its removals) changes the snapshot, so the read is done again
        rather than answering a mix or calling the session damaged. Each retry follows a write's commit, and one
        session's writes run one at a time, so a read ends as soon as it fits between two of them."""
        while True:
            before = self._stamp(session_id)
            try:
                out = read()
            except (Unreadable, OSError):
                if self._stamp(session_id) == before:
                    raise
                continue
            if self._stamp(session_id) == before:
                return out

    def _stamp(self, session_id: str) -> bytes | None:
        try:
            return files.read(self._root / session_id / SESSION)
        except OSError:
            return None  # not a snapshot the store wrote: the read itself says so

    def _scan(self) -> list[_Loaded | Damaged]:
        """Every session folder of the family, read: its session, or `Damaged`."""
        out: list[_Loaded | Damaged] = []
        for name in files.listed(self._root):
            if not valid_id(name):
                continue
            try:
                loaded = self._read(name)
            except Unreadable:
                out.append(Damaged(name))
                continue
            if loaded is not None:
                out.append(loaded)
        return out

    # -- writes -----------------------------------------------------------------------------------------------------

    def create(
        self, owner: Caller, session_id: str, request_id: str, step: Step, stop: Callable[[], bool] = lambda: False
    ) -> Outcome:
        """A new session of `owner`, made whole with its first call (`step` from the chart's first state), or the
        first answer of `request_id` when a session `owner` created applied it, or `Full`."""
        if not (valid_id(session_id) and valid_id(request_id) and step.body):
            raise BadCall(BAD_CALL)  # ids are lower-case UUIDs; a step carries its request's digest (V3-2)
        prefix = _prefix(owner)
        files.sweep(self._root, prefix)
        scanned = self._scan()
        for got in scanned:
            if isinstance(got, _Loaded) and got.ended:
                self._finish_end(got)  # RT-10: an ended session whose removal failed
        open_ = [got.view for got in scanned if isinstance(got, _Loaded) and not got.ended]
        for v in open_:
            if v.owner.same(owner):  # the very caller: another thread's request ids are its own (F10(c))
                earlier = self._answer(v.session_id, request_id)
                if earlier is not None:
                    files.sync_folder(self._root)  # a crash may have come before its folder's name was synced (RT-1)
                    return earlier.outcome(step, v)
        open_ = self._release_idle(open_)
        bound = bound_for(self._family.name, owner)
        if bound is not None and len([v for v in open_ if count_key(v.owner) == count_key(owner)]) >= bound:
            return Full(bound)
        chart = self._family.chart
        to = chart.to(chart.first, step.event)
        if to is None:
            return NotNow(chart.first, False)
        now = self._now().isoformat()
        before = View(
            session_id=session_id,
            family=self._family.name,
            owner=owner,
            state=chart.first,
            revision=0,
            plan_id=None,
            sources=(),
            created=now,
            touched=now,
        )
        result: list[Answered] = []

        def fill(folder: Path) -> None:
            result.append(self._apply(folder, before, request_id, step, to, stop, strict=True)[0])

        try:
            files.publish_folder(self._root, session_id, fill, prefix)
        except files.Stopped:
            return StoppedWrite()
        except _OverBound as e:
            return TooLarge(e.bound)
        except files.NotDurable:
            pass  # the folder is in place: the session is made
        return result[0]

    def stage(
        self,
        owner: Caller,
        session_id: str,
        request_id: str,
        step: Step,
        expected_revision: int | None = None,
        stop: Callable[[], bool] = lambda: False,
    ) -> Outcome:
        """One call on the owner's session (the module's docstring)."""
        return self._call(owner, session_id, request_id, step, expected_revision, stop, anyones=False)

    def discard(self, caller: Caller, session_id: str, request_id: str, step: Step) -> Outcome:
        """The family's discard (`step`, an event its chart leads to an end) by the session's owner, or by the window
        of any AI caller's session (the module's docstring, "One writer")."""
        if step.source is not None or step.edits:
            raise BadCall(BAD_CALL)  # a discard writes nothing but its line
        return self._call(caller, session_id, request_id, step, None, lambda: False, anyones=not is_ai_caller(caller))

    def _call(
        self,
        owner: Caller,
        session_id: str,
        request_id: str,
        step: Step,
        expected_revision: int | None,
        stop: Callable[[], bool],
        *,
        anyones: bool,
    ) -> Outcome:
        """A call by `owner`; `anyones`: on any session of the family (the window's discard), else on its own."""
        if not (valid_id(request_id) and step.body):
            raise BadCall(BAD_CALL)  # a request id is a lower-case UUID
        if not valid_id(session_id):
            return Unknown()
        folder = self._root / session_id
        try:
            loaded = self._load(session_id)
            if loaded is None or loaded.ended:
                return self._after_end(owner, session_id, request_id, step, loaded)
            v = loaded.view
            if not v.owner.same(owner) and not anyones:
                return Unknown()
            earlier = self._repeat(session_id, request_id, loaded)
            if earlier is not None:
                return earlier.outcome(step, v)
            self._repair(folder, loaded)
        except Unreadable:
            if not is_ai_caller(owner):
                raise
            return Unknown()  # whose it is cannot be told: never told to an AI caller
        if expected_revision is not None and expected_revision != v.revision:
            return Stale(v.revision)
        to = self._family.chart.to(v.state, step.event)
        if to is None:
            return NotNow(v.state, v.state in self._family.chart.held)
        if to not in self._family.chart.ends and not v.owner.same(owner):
            raise BadCall(BAD_CALL)  # another caller's session is only ever ended (discarded) by the window
        try:
            done, clean = self._apply(folder, v, request_id, step, to, stop, by=None if v.owner.same(owner) else owner)
        except files.Stopped:
            return StoppedWrite()
        except _OverBound as e:
            return TooLarge(e.bound)
        except Unreadable:  # damage the fold at the bound met: told as damage, not as a size (V-1)
            if not is_ai_caller(owner):
                raise
            return Unknown()
        # After the commit point nothing turns the applied call's answer into a failure: the end's removal and the
        # fold are best effort; a fold waits for a call whose answer file and snapshot are both in place (`clean`), so
        # it never drops the line a missing answer file is read from
        if to in self._family.chart.ends:
            self._end(session_id, owner, request_id, _Earlier(done.answer, step.body))
        elif clean and done.view is not None:
            self._maybe_fold(folder, done.view)
        return done

    def _release_idle(self, open_: list[View]) -> list[View]:
        """The family's idle release before a create counts (`Family.idle`): every AI caller's session untouched for
        `idle` or longer (by this store's clock; a clock set back releases nothing) is removed, whoever creates, so a
        conversation that left its draft never blocks its app's others and a draft of a key the user deleted does not
        stay (S1012 RT-5/F6). Never the window's. Best effort: a session that cannot be removed stays and counts.

        **A call that lands meanwhile** (S1012 RT-2/F1): the release takes the creation turn, not the released
        session's, so a late call of that session may be applied between this create's scan and the release. The folder
        is first renamed out of the listing under a name a create's sweep puts back rather than removes (`files.
        hide_folder`, F-R2-3); its last line is then read again there, and when the session moved since the scan
        (another revision, or a torn line written within the idle time: one being written, F-R2-4), it is renamed back
        and counts. **Stated limit:** an append
        already under way on an open file at the rename, whose bytes land after that read, is lost with the folder after
        its call was answered "staged"; its owner's next call is `Unknown`, as after any release."""
        idle = self._family.idle
        if idle is None:
            return open_
        now = self._now()
        kept: list[View] = []
        for v in open_:
            if is_ai_caller(v.owner) and _idle_for(v, now, idle) and self._released(v):
                continue
            kept.append(v)
        return kept

    def _released(self, v: View) -> bool:
        """`v`'s session removed unless it moved since `v` was read (`_release_idle`); whether it went."""
        try:
            held = files.hide_folder(self._root, v.session_id)
        except OSError:
            return False  # it stays, and counts
        try:
            _ahead, last, torn = _tail(held / EDITS, v.revision)
            moved = (last.r if last is not None else 0) != v.revision or (
                torn is not None and self._written_lately(held / EDITS)
            )
        except (OSError, Unreadable):
            moved = True  # what cannot be read again is kept as it was
        if moved:
            try:
                files.unhide_folder(self._root, v.session_id, held)
            except OSError:
                return False  # a create's sweep put it back meanwhile (`files.sweep`): it stays
            return False
        return files.remove_hidden(held)

    def _written_lately(self, path: Path) -> bool:
        """Whether the file was written within the family's idle time (a torn last line then is a line being written;
        an older one is a crash's leftover, which keeps no session from its release: verifier r2, F-R2-4)."""
        idle = self._family.idle
        try:
            written = files.modified_at(path)
        except OSError:
            return True
        return idle is None or self._now().timestamp() - written < idle.total_seconds()

    # -- inside -----------------------------------------------------------------------------------------------------

    def _apply(
        self,
        folder: Path,
        v: View,
        request_id: str,
        step: Step,
        to: str,
        stop: Callable[[], bool],
        *,
        strict: bool = False,
        by: Caller | None = None,
    ) -> tuple[Answered, bool]:
        """The call applied: its source written, its line appended (the commit point), then its answer file and the
        snapshot. `strict` (a create, inside its folder not yet in place): their failure fails the call. Answers the
        outcome and whether the answer file and the snapshot are both in place."""
        limit = bytes_bound(self._family.name)
        writes = bool(step.edits) or step.source is not None  # an end or a plain event is never refused by size
        ceiling = None if limit is None or not writes else limit if step.grows else limit + SHRINK_HEADROOM
        added: Source | None = None
        if step.source is not None:
            held = next((s for s in v.sources if s.source_id == step.source.source_id), None)
            if not valid_id(step.source.source_id) or (held is not None) != step.source.append:
                raise BadCall(BAD_CALL)  # a new source has a new lower-case UUID id; an append names one held
            # judged after the fold, which may shorten the drafts too: only a batch past the bound alone stops here
            room = None if ceiling is None else _Room(ceiling, limit or 0)
            number = 0 if held is None else _next_number(held)
            added = _write_source(folder, step.source, stop, number, room=room)  # stops at the bound: nothing kept
        committed = False
        try:
            after, data, answer = self._line_for(v, request_id, step, to, added, by)
            if ceiling is not None and _bytes_after(folder, v, added, data) > ceiling:
                # at the bound: folded, then judged again (S1515); the session reads the same before and after the fold
                folded = self._fold(folder, v, stop, added) if _foldable(folder, v) else None
                if folded is None:
                    raise _OverBound(limit or 0)
                v = folded  # a fold that failed raised what failed (V-1)
                after, data, answer = self._line_for(v, request_id, step, to, added, by)
                if _bytes_after(folder, v, added, data) > ceiling:
                    raise _OverBound(limit or 0)  # before the commit point: nothing of the call is written
            try:
                files.append(folder / EDITS, data)  # the commit point
            except files.NotDurable as e:
                committed = True  # the line may be in place, so what it names stays; not synced, so not answered (RT-1)
                raise OSError(e.errno, "the call's line could not be synced") from e
            committed = True
        finally:
            if not committed and added is not None:  # not applied: the source's files are this call's own (F8/RT-11)
                for name in _names(added):
                    files.remove(folder, name)
        clean = True
        earlier = _Earlier(answer, step.body)
        for write in (partial(self._write_answer, folder, request_id, earlier), partial(self._snapshot, folder, after)):
            try:
                write()
            except files.NotDurable:
                pass  # in place
            except OSError:
                if strict:
                    raise
                clean = False  # best effort after the commit point: the line carries both (F2/RT-4)
        return Answered(answer, after), clean

    def _line_for(
        self, v: View, request_id: str, step: Step, to: str, added: Source | None, by: Caller | None
    ) -> tuple[View, bytes, Any]:
        """The session after the call, its line as written, and its answer."""
        plan = v.plan_id if step.plan_id == _KEEP else step.plan_id
        after = replace(
            v,
            state=to,
            revision=v.revision + 1,
            plan_id=plan,
            sources=v.sources if added is None else _with(v.sources, added),
            touched=self._now().isoformat(),
        )
        line: dict[str, Any] = {"r": after.revision, "q": request_id, "e": step.event, "st": to, "at": after.touched}
        if step.edits:
            line["t"] = [[t, ops] for t, ops in step.edits]
        if added is not None:
            line["s"] = _source_json(added)
        if step.plan_id != _KEEP:
            line["p"] = plan
        if by is not None:
            line["by"] = caller_json(by)  # the window, ending another caller's session
        answer = step.answer(after)
        line["a"] = answer  # in the line, so a crash before its answer file is repaired with this very answer
        line["h"] = step.body  # and its request's digest, so a reused request id is told apart (RT2-3)
        data = _dumps(line) + b"\n"
        return replace(after, unfolded=v.unfolded + len(data)), data, answer

    def _write_answer(self, folder: Path, request_id: str, earlier: _Earlier) -> None:
        (folder / ANSWERS).mkdir(mode=files.FOLDER_MODE, exist_ok=True)
        files.write_new(folder / ANSWERS, f"{request_id}.json", (_dumps({"a": earlier.answer, "h": earlier.body}),))

    def _snapshot(self, folder: Path, v: View) -> None:
        files.replace(folder, SESSION, (_dumps(_snapshot_json(v)),))

    def _answer(self, session_id: str, request_id: str) -> _Earlier | None:
        """The answer file of `request_id` in the session; `Unreadable` when it does not read."""
        try:
            data = files.read(self._root / session_id / ANSWERS / f"{request_id}.json")
        except files.NotRegular as e:
            raise Unreadable from e
        if data is None:
            return None
        raw = _loads(data)
        if not isinstance(raw, dict):
            raise Unreadable
        return _earlier_of(raw)  # pyright: ignore[reportUnknownArgumentType]

    def _repeat(self, session_id: str, request_id: str, loaded: _Loaded) -> _Earlier | None:
        """The first answer of `request_id` in the session: its answer file, or the last line when that line's own
        file is missing (the only line that can lack it), the log synced first (RT-1; an answer file is only written
        after that sync)."""
        earlier = self._answer(session_id, request_id)
        last = loaded.last
        if earlier is None and last is not None and last.q == request_id:
            files.sync(self._root / session_id / EDITS)
            return _earlier_of(last.raw)
        return earlier

    def _repair(self, folder: Path, loaded: _Loaded) -> None:
        """What a crash or a failed write after a commit point left, mended before this call applies anything: the
        torn last line cut away, the log synced before anything is written from it (RT-1), the last line's answer
        file written and its name synced (a failure of either fails this call, nothing applied),
        then the snapshot replaced (best effort). A snapshot of an earlier format is replaced first of all writes of
        this build's shapes, and its failure fails this call: an older build then finds a later format, not a line it
        would call damage (S1515)."""
        if loaded.whole is not None:
            files.cut(folder / EDITS, loaded.whole)
        last = loaded.last
        if loaded.view.revision == 1:
            files.sync_folder(self._root)  # its create's rename, when a crash came before that sync
        if loaded.behind:  # a snapshot is written after its line's sync, so only the lines past it may lack theirs
            files.sync(folder / EDITS)
        if last is not None and not loaded.answered:
            with contextlib.suppress(files.NotDurable):  # in place
                self._write_answer(folder, last.q, _earlier_of(last.raw))
        if last is not None:  # once another line follows, only this file has its answer (RT2-3)
            files.sync_folder(folder / ANSWERS)
        if loaded.earlier_format:
            with contextlib.suppress(files.NotDurable):  # in place
                self._snapshot(folder, loaded.view)
        elif loaded.behind:
            with contextlib.suppress(OSError):
                self._snapshot(folder, loaded.view)

    def _load(self, session_id: str) -> _Loaded | None:
        """The session from its snapshot and the lines past it, checked as the module's docstring says ("Damage");
        None when its folder is not there. Reads only: a write repairs (`_repair`), a read settles (`_settled`)."""
        folder = self._root / session_id
        try:
            kind = files.kind(folder)
            if kind == "none":
                return None
            if kind != "folder":
                raise Unreadable  # a link at the session's name is never followed (F11)
            data = files.read(folder / SESSION)
            if data is None:
                if files.kind(folder / EDITS) != "none" or files.kind(folder / ANSWERS) != "none":
                    raise Unreadable  # a session's files without its snapshot: not as the store leaves them
                return None
            if files.kind(folder / ANSWERS) not in ("none", "folder"):
                raise Unreadable
            snapshot = _loads(data)
            if _newer(snapshot, session_id, self._family.name):
                return None  # a later build's session: not there for this build, never damaged, never written to
            v = _view(snapshot, session_id, self._family.name)
            earlier = snapshot["format"] != FORMAT
            with files.opened(folder / EDITS) as f:  # one open file for all of it (S0307 fix round 3)
                if f is None:
                    raise Unreadable  # a create writes it and nothing removes it (RT-2)
                total = files.size_of(f)  # a line appended meanwhile is past it: not this read's
                ahead, last, whole = _tail_of(f, v.revision, total)
                for line in ahead:
                    v = _applied(v, line)
                if v.state in self._family.chart.ends:  # an ended session whose removal did not finish
                    return _Loaded(v, last, whole, answered=True, behind=bool(ahead), ended=True)
                v = _unbroken(f, v, last, total if whole is None else whole, counted=not earlier)
            for s in v.sources:
                for x in s.segments:
                    drafts, idx = (
                        folder / _drafts_name(s.source_id, x.number),
                        folder / _idx_name(s.source_id, x.number),
                    )
                    if files.size(drafts) != x.size or files.size(idx) != OFFSET_BYTES * x.drafts:
                        raise Unreadable  # a segment cut short, grown or gone
            answered = True
            if last is not None:
                answer = files.read(folder / ANSWERS / f"{last.q}.json")
                if answer is None:
                    answered = False
                    if "a" not in last.raw:
                        raise Unreadable  # every line the store writes carries its answer
                else:
                    raw = _loads(answer)
                    if not isinstance(raw, dict):
                        raise Unreadable
                    _earlier_of(raw)  # pyright: ignore[reportUnknownArgumentType]
        except files.NotRegular as e:
            raise Unreadable from e
        return _Loaded(v, last, whole, answered=answered, behind=bool(ahead), ended=False, earlier_format=earlier)

    def _lines(self, folder: Path, folded: int, *, after: int) -> Iterator[_Line]:
        """The edits' whole lines past `after`, one held at a time (BL-1543); their revisions rise strictly through the
        file (RT-12), and by one past `folded`, the revision of the last fold (S1515 RT-2)."""
        try:
            with files.opened(folder / EDITS) as f:
                previous = 0
                for text in f if f is not None else ():
                    if not text.endswith(b"\n"):
                        break  # a torn last line was never applied
                    line = _line(text)
                    if line.r <= previous or line.r > max(previous, folded) + 1:
                        raise Unreadable  # a repeat, a step back or a gap: not as the store writes them
                    previous = line.r
                    if line.r > after:
                        yield line
        except files.NotRegular as e:
            raise Unreadable from e

    # -- an end -------------------------------------------------------------------------------------------------------

    def _end(self, session_id: str, owner: Caller, request_id: str, earlier: _Earlier) -> None:
        """An ended session: its ending answer kept for a repeat, then its folder removed (best effort, after the
        commit point). The folder goes only once the answer is kept; a removal that fails is finished by a create."""
        if self._keep_ending(session_id, owner, request_id, earlier):
            with contextlib.suppress(OSError):
                files.retire_folder(self._root, session_id)

    def _finish_end(self, loaded: _Loaded) -> None:
        last = loaded.last
        if last is not None and "a" in last.raw:
            try:
                files.sync(self._root / loaded.view.session_id / EDITS)  # before its record is written from it (RT-1)
            except OSError:
                return  # a later create finishes it
            self._end(loaded.view.session_id, _ender(loaded.view, last), last.q, _earlier_of(last.raw))

    def _keep_ending(self, session_id: str, owner: Caller, request_id: str, earlier: _Earlier) -> bool:
        """The ending call's answer written to `.ended/<session_id>.json` with its place in the order the records were
        written (`n`), then the earliest past `ENDED_KEPT` removed (by that order, never by the files' times: a clock
        set back would make the newest look oldest, RT2-2); False when it could not be written."""
        ended = self._root / ENDED
        try:
            ended.mkdir(mode=files.FOLDER_MODE, exist_ok=True)
            order = _ending_order(ended)
            n = max(order.values(), default=0) + 1
            record = {"owner": caller_json(owner), "q": request_id, "a": earlier.answer, "h": earlier.body, "n": n}
            files.write_new(ended, f"{session_id}.json", (_dumps(record),))
        except (FileExistsError, files.NotDurable):
            pass  # in place (a create's sweep and the ending call may both finish one end)
        except OSError:
            return False
        with contextlib.suppress(OSError):
            order = _ending_order(ended)
            if len(order) > ENDED_KEPT:
                for name in sorted(order, key=lambda k: (order[k], k))[: len(order) - ENDED_KEPT]:
                    files.remove(ended, name)
        return True

    def _after_end(
        self, owner: Caller, session_id: str, request_id: str, step: Step, loaded: _Loaded | None
    ) -> Outcome:
        """A call on a session that has ended (or never was): the ending call's own repeat is answered (F5, F13), every
        other call is `Unknown`."""
        if loaded is not None:  # ended, its folder still here
            last = loaded.last
            mine = last is not None and _ender(loaded.view, last).same(owner) and last.q == request_id
            if mine:
                files.sync(self._root / session_id / EDITS)  # before the repeat is answered from it (RT-1)
            self._finish_end(loaded)
            if last is not None and mine and "a" in last.raw:
                return _earlier_of(last.raw).outcome(step, None)
            return Unknown()
        try:
            data = files.read(self._root / ENDED / f"{session_id}.json")
            raw = _loads(data) if data is not None else None
            if isinstance(raw, dict) and _owner(raw.get("owner")).same(owner) and raw.get("q") == request_id:  # pyright: ignore[reportUnknownMemberType]
                return _earlier_of(raw).outcome(step, None)  # pyright: ignore[reportUnknownArgumentType]
        except (OSError, Unreadable):
            pass  # a kept answer that does not read answers nothing
        return Unknown()

    # -- the fold ----------------------------------------------------------------------------------------------------

    def _maybe_fold(self, folder: Path, v: View) -> None:
        """The fold after an applied call, when what it would drop (the whole lines since the last one, and
        `SEGMENT_CHARGE` for each segment past a source's first) outgrows what it must write again (the drafts, and the
        lines the last fold kept): so folding costs at most a constant times what the calls wrote."""
        with contextlib.suppress(OSError, Unreadable):  # damage the fold meets is the next page's to refuse
            kept = max(files.size(folder / EDITS) - v.unfolded, 0)
            joined = SEGMENT_CHARGE * sum(len(s.segments) - 1 for s in v.sources)
            if v.unfolded + joined > sum(s.size for s in v.sources) + kept:
                self._fold(folder, v, lambda: False, None)

    def _fold(self, folder: Path, v: View, stop: Callable[[], bool], added: Source | None) -> View | None:
        """Every source's segments and draft edits written as one new segment, then the snapshot that names them (the
        commit point), then the old segments and the folded lines gone. The session after it, or None when it has no
        source to fold into. What fails or reads as damage is raised: before the commit point the old files stay as they
        are; after it the session is folded, and what is left over goes with a later fold. `added` is the source the
        call under way has written and no line names yet: kept, not folded. `stop` before the commit point raises
        `files.Stopped`."""
        if not v.sources:
            return None
        files.sync_folder(folder / ANSWERS)  # a line's answer file outlives the line only once its name is synced
        made: list[Source] = []
        committed = False
        try:
            ops = self._draft_ops(folder, v, after=v.folded_through, stop=stop)
            _sweep_drafts(folder, v, added)
            held: set[str] = set()  # the targets of the drafts the sources hold
            for s in v.sources:
                number = _next_number(s, *([added] if added is not None and added.source_id == s.source_id else []))
                drafts = (self._folded(draft, ops) for draft in _records(folder, s, held))
                made.append(_write_source(folder, NewSource(s.source_id, s.meta, drafts), stop, number))
            size = files.size(folder / EDITS)
            stays = sum(len(line) for line in self._kept(folder, v, held))
            after = replace(v, sources=tuple(made), folded_through=v.revision, unfolded=0, kept=(stays, size))
            try:
                self._snapshot(folder, after)  # the fold's commit point
            except files.NotDurable:
                committed = True  # renamed: the new segments are named; the old ones go with a later fold (F1/RT-1)
                raise
            committed = True
        finally:
            if not committed:  # the new segments are named by no snapshot: removed, the old ones stay
                for s in made:
                    for name in _names(s):
                        files.remove(folder, name)
        for s in v.sources:
            for name in _names(s):
                files.remove(folder, name)
        files.replace(folder, EDITS, self._kept(folder, v, held))  # failed: `folded_through` skips the old lines
        return after

    def _kept(self, folder: Path, v: View, held: Collection[str]) -> Iterator[bytes]:
        """The log, line by line, without the edits of the drafts the sources hold (`held`): those of other targets, and
        of draft targets no source holds (RT-7), stay with their revisions."""
        for line in self._lines(folder, v.folded_through, after=0):
            keep = [[t, ops] for t, ops in _edits_of(line) if t not in held]
            if keep:
                yield _dumps({"r": line.r, "q": line.q, "e": line.raw.get("e", ""), "t": keep}) + b"\n"


def _foldable(folder: Path, v: View) -> bool:
    """Whether a fold can free anything: the log's last line still carries its answer, which a fold's rewrite drops, so
    there are lines since the last fold, or folded lines a crash left. Else a call refused at the bound would rewrite
    the import each time it is repeated (S1515 RT-5)."""
    last = _tail(folder / EDITS, v.revision)[1]
    return last is not None and "a" in last.raw


def _next_number(*sources: Source) -> int:
    """The number of a source's next segment: above every one it holds."""
    return max(x.number for s in sources for x in s.segments) + 1


def _bytes_after(folder: Path, v: View, added: Source | None, line: bytes) -> int:
    """What the session would hold with the call applied: its edit log and its sources' drafts (S1510 fix round 2)."""
    drafts = sum(s.size for s in v.sources) + (0 if added is None else added.size)
    return files.size(folder / EDITS) + len(line) + drafts


def _target_of(draft: Mapping[str, Any]) -> str:
    return draft_target(str(draft.get("draft_id")))


def _records(folder: Path, s: Source, held: set[str] | None = None) -> Iterator[dict[str, Any]]:
    """A source's drafts as written, streamed, segment after segment, each one's target added to `held`; `Unreadable`
    when they are not its count."""
    for segment in s.segments:
        count = 0
        try:
            for text in files.lines(folder / _drafts_name(s.source_id, segment.number)):
                raw = _loads(text)
                if not isinstance(raw, dict):
                    raise Unreadable
                record: dict[str, Any] = raw  # pyright: ignore[reportUnknownVariableType]
                if held is not None:
                    held.add(_target_of(record))
                yield record
                count += 1
        except files.NotRegular as e:
            raise Unreadable from e
        if count != segment.drafts:
            raise Unreadable


def _slice(folder: Path, source_id: str, segment: Segment, start: int, end: int) -> list[dict[str, Any]]:
    """Drafts `start` to `end` of one segment as written, read from their offsets."""
    try:
        index = folder / _idx_name(source_id, segment.number)
        idx = files.read_at(index, start * OFFSET_BYTES, (end - start) * OFFSET_BYTES)
        offsets = [int.from_bytes(idx[i : i + OFFSET_BYTES], "big") for i in range(0, len(idx), OFFSET_BYTES)]
        if len(offsets) != end - start:
            raise Unreadable
        stop = segment.size
        if end < segment.drafts:
            stop = int.from_bytes(files.read_at(index, end * OFFSET_BYTES, OFFSET_BYTES), "big")
        chunk = files.read_at(folder / _drafts_name(source_id, segment.number), offsets[0], stop - offsets[0])
    except files.NotRegular as e:
        raise Unreadable from e
    records: list[dict[str, Any]] = []
    for i, off in enumerate(offsets):
        to = (offsets[i + 1] if i + 1 < len(offsets) else stop) - offsets[0]
        record = _loads(chunk[off - offsets[0] : to])
        if not isinstance(record, dict):
            raise Unreadable
        records.append(record)  # pyright: ignore[reportUnknownArgumentType]
    return records


def _sweep_drafts(folder: Path, v: View, added: Source | None) -> None:
    """Every drafts file (and temporary) in the folder that neither the session nor `added` (`_fold`) names removed: a
    crash's leftover of an old segment, a fold's or a source's (RT-14, RT-11). Called by a fold, which holds the
    session's turn."""
    named = {n for s in (*v.sources, *([] if added is None else [added])) for n in _names(s)}
    for name in files.entries(folder):
        if name.startswith("drafts-") and name not in named:
            files.remove(folder, name)


def _ending_order(ended: Path) -> dict[str, int]:
    """Each ending record's name and its place in the order they were written (`n`; 0 when it does not read)."""
    order: dict[str, int] = {}
    for name in files.entries(ended):
        if not name.endswith(".json"):
            continue
        try:
            raw = _loads(files.read(ended / name) or b"")
        except (OSError, Unreadable):
            raw = None
        n = raw.get("n") if isinstance(raw, dict) else None  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
        order[name] = n if isinstance(n, int) and not isinstance(n, bool) else 0
    return order


def _ender(v: View, last: _Line) -> Caller:
    """Who applied an ended session's last line: the window when it discarded another caller's session, else the
    owner."""
    return _owner(last.raw["by"]) if "by" in last.raw else v.owner


def _prefix(owner: Caller) -> str:
    """A file-name-safe name of the owner's count (its creates are serialized by its creation turn)."""
    kind, who = count_key(owner)
    return f"{kind}-{hashlib.sha256((who or '').encode()).hexdigest()[:16]}"


def _streamed(path: Path, revision: int | None) -> Iterator[Edit]:
    """The edits of the log at `path`, streamed through one open file, a torn last line left out. Revisions rise
    strictly (RT-12); with `revision` (nothing folded away) they are 1 to `revision` exactly, checked as the stream
    reaches its end (`Unreadable` otherwise), and the stream stops there: a line past it is a later call's, written
    after the snapshot the read began with, never damage (S1012 verifier r2, F-R2-1: a read that overlaps a stage)."""
    try:
        with files.opened(path) as f:
            previous = 0
            for text in f if f is not None else ():
                if revision is not None and previous == revision:
                    break  # a later call's line: not this read's
                if not text.endswith(b"\n"):
                    break  # a torn last line was never applied
                line = _line(text)
                if line.r <= previous or (revision is not None and line.r != previous + 1):
                    raise Unreadable  # a repeat, a step back or a gap: not as the store writes them
                previous = line.r
                for target, ops in _edits_of(line):
                    yield line.r, target, ops
            if revision is not None and previous != revision:
                raise Unreadable  # a line the snapshot names is missing
    except files.NotRegular as e:
        raise Unreadable from e


def _idle_for(v: View, now: datetime, idle: timedelta) -> bool:
    """Whether the session was last touched `idle` or longer before `now` (its time as written; one that does not read
    as a time, or lies ahead of `now`, is not idle)."""
    try:
        touched = datetime.fromisoformat(v.touched)
        return now - touched >= idle
    except (ValueError, TypeError):
        return False


def _may_read(viewer: Caller, owner: Caller) -> bool:
    return viewer.same(owner) or (not is_ai_caller(viewer) and is_ai_caller(owner))


@dataclass(frozen=True, slots=True)
class _Room:
    """How many bytes a source's drafts may take before the session passes its family's byte bound (`bound`)."""

    left: int
    bound: int


def _write_source(
    folder: Path, source: NewSource, stop: Callable[[], bool], number: int, *, room: _Room | None = None
) -> Source:
    """The source's drafts written as one segment of this number, with its index."""
    offsets = bytearray()
    sizes: list[int] = []  # each draft's line length, in order (its offset is the sum before it)

    def lines() -> Iterator[bytes]:
        at = 0
        for draft in source.drafts:
            data = _dumps(dict(draft)) + b"\n"
            if room is not None and at + len(data) > room.left:
                raise _OverBound(room.bound)  # the temporary goes (`files.write_new`): nothing is at the name
            offsets.extend(at.to_bytes(OFFSET_BYTES, "big"))
            sizes.append(len(data))
            at += len(data)
            yield data

    for name in (_drafts_name(source.source_id, number), _idx_name(source.source_id, number)):
        files.remove(folder, name)  # a leftover of this very source: a crash, or a failed call before its line
    files.write_new(folder, _drafts_name(source.source_id, number), lines(), stop)
    indexed = False
    try:
        files.write_new(folder, _idx_name(source.source_id, number), (bytes(offsets),), stop)
        indexed = True
    finally:
        if not indexed:  # drafts without their index are named by nothing: removed
            files.remove(folder, _drafts_name(source.source_id, number))
    return Source(source.source_id, source.meta, (Segment(number, len(sizes), sum(sizes)),))


def _int(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise Unreadable
    return value


def _text(value: object) -> str:
    if not isinstance(value, str):
        raise Unreadable
    return value


def _newer(raw: Any, session_id: str, family: str) -> bool:
    """Whether the snapshot is a later build's: a format above `FORMAT` (an integer) with the envelope every format
    keeps, its folder's `id` and the store's `family` (shared-layer §2.8, as the trail's record, INV-17). Any other
    snapshot is read by `_view`, which calls one it cannot read damage."""
    if not isinstance(raw, dict):
        return False
    snap: dict[str, Any] = raw  # pyright: ignore[reportUnknownVariableType]
    fmt = snap.get("format")
    return type(fmt) is int and fmt > FORMAT and snap.get("id") == session_id and snap.get("family") == family


def _view(raw: Any, session_id: str, family: str) -> View:
    if not isinstance(raw, dict):
        raise Unreadable
    snap: dict[str, Any] = raw  # pyright: ignore[reportUnknownVariableType]
    fmt = snap.get("format")
    if type(fmt) is not int or not 1 <= fmt <= FORMAT or snap.get("id") != session_id or snap.get("family") != family:
        raise Unreadable
    plan = snap.get("plan")
    sources = snap.get("sources")
    if not isinstance(sources, list) or (plan is not None and not isinstance(plan, str)):
        raise Unreadable
    return View(
        session_id=session_id,
        family=family,
        owner=_owner_1(snap.get("owner")) if fmt == 1 else _owner_2(snap.get("owner")),
        state=_text(snap.get("state")),
        revision=_int(snap.get("revision")),
        plan_id=plan,
        sources=tuple(_source(x) for x in sources),  # pyright: ignore[reportUnknownVariableType]
        created=_text(snap.get("created")),
        touched=_text(snap.get("touched")),
        folded_through=_int(snap.get("folded_through")),
        unfolded=_int(snap.get("unfolded")),
        kept=_kept_sizes(snap.get("kept")) if fmt == FORMAT else None,
    )


def _kept_sizes(raw: Any) -> tuple[int, int] | None:
    if raw is None:
        return None
    if not isinstance(raw, list) or len(cast("list[object]", raw)) != 2:
        raise Unreadable
    stays, size = cast("list[object]", raw)
    return _int(stays), _int(size)


def _line(text: bytes) -> _Line:
    raw = _loads(text)
    if not isinstance(raw, dict):
        raise Unreadable
    r, q = raw.get("r"), raw.get("q")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    if not (isinstance(r, int) and not isinstance(r, bool) and r > 0 and isinstance(q, str) and valid_id(q)):
        raise Unreadable
    return _Line(r, q, len(text.rstrip(b"\n")) + 1, raw)  # pyright: ignore[reportUnknownArgumentType]


def _edits_of(line: _Line) -> list[tuple[str, Any]]:
    t = line.raw.get("t", [])
    if not isinstance(t, list):
        raise Unreadable
    out: list[tuple[str, Any]] = []
    for item in t:  # pyright: ignore[reportUnknownVariableType]
        if not (isinstance(item, list) and len(item) == 2 and isinstance(item[0], str)):  # pyright: ignore[reportUnknownArgumentType]
            raise Unreadable
        out.append((item[0], item[1]))  # pyright: ignore[reportUnknownArgumentType]
    return out


def _applied(v: View, line: _Line) -> View:
    """A line past the snapshot applied to it (a crash after the commit point, before the snapshot)."""
    if line.r != v.revision + 1:
        raise Unreadable  # a gap or a repeat in the revisions: not as the store writes them
    raw = line.raw
    state = raw.get("st")
    if not isinstance(state, str):
        raise Unreadable
    sources = v.sources
    if "s" in raw:
        sources = _with(sources, _source(raw["s"]))
    plan = raw.get("p", v.plan_id)
    touched = raw.get("at", v.touched)
    if not (isinstance(touched, str) and (plan is None or isinstance(plan, str))):
        raise Unreadable
    return replace(
        v,
        revision=line.r,
        state=state,
        sources=sources,
        plan_id=plan,
        unfolded=v.unfolded + line.size,
        touched=touched,
    )


def _unbroken(f: BinaryIO, v: View, last: _Line | None, end: int, *, counted: bool) -> View:
    """`v` when the log's lines since the last fold run without a gap from `folded_through` + 1 to its revision, else
    `Unreadable` (S1515 RT-2: a log emptied, or short of whole lines, never reads as a session with fewer edits). O(1):
    those lines are the `unfolded` bytes before `end`, so a line lost anywhere among them moves their start off the line
    the snapshot says is first. Before them stands what the last fold kept, at the size the snapshot states
    (`View.kept`; BL-1551). A session with no sources is asked for its last line only: nothing in it is folded, and
    each whole read of it finds a gap (`_streamed`, `_lines`). Formats 1 and 2 counted other bytes there; an earlier
    format is not `counted`: its lines are read one by one and counted, until its next call writes this format."""
    first = v.folded_through + 1
    if v.revision < first:
        if v.kept is not None and end not in v.kept:
            raise Unreadable
        return v
    if last is None or last.r != v.revision:
        raise Unreadable
    if not v.sources:
        return v
    if counted:
        start = end - v.unfolded
        if start < 0 or (v.kept is not None and start not in v.kept):
            raise Unreadable
        f.seek(start)
        if _line(f.readline()).r != first:  # the rest of a line, met from its middle, does not read at all
            raise Unreadable
        return v
    unfolded = 0
    f.seek(0)
    while first <= v.revision:
        line = _line(f.readline())
        if line.r >= first:
            if line.r != first:
                raise Unreadable
            first += 1
            unfolded += line.size
    return replace(v, unfolded=unfolded)


def _tail(path: Path, revision: int) -> tuple[list[_Line], _Line | None, int | None]:
    """The whole lines past `revision` (read back from the end: O(lines past it)), the last whole line, and the length
    to cut the file to when its last line is torn (None when it is not). Read through one open file, so a fold that
    rewrites the edits meanwhile is never read half old, half new (S0307 fix round 3, V2-1/RT2-1)."""
    with files.opened(path) as f:
        if f is None:
            return [], None, None
        return _tail_of(f, revision, files.size_of(f))


def _tail_of(f: BinaryIO, revision: int, total: int) -> tuple[list[_Line], _Line | None, int | None]:
    if total == 0:
        return [], None, None
    pos = total
    blocks: list[bytes] = []  # read back to front, joined once (S1510 fix round 5: never re-copied per block)
    while pos > 0:
        start = max(0, pos - TAIL_BLOCK)
        blocks.append(files.read_block(f, start, pos - start))
        pos = start
        if b"\n" in blocks[-1]:
            break
    buf = b"".join(reversed(blocks))
    nl = buf.rfind(b"\n")
    if nl < 0:
        return [], None, 0  # one torn line and nothing before it
    end = pos + nl + 1
    ahead: list[_Line] = []
    last: _Line | None = None
    later: int | None = None
    past = False
    for text in _backwards(f, end):
        line = _line(text)
        if later is not None and line.r >= later:
            raise Unreadable  # revisions rise strictly: a repeated or swapped line (RT-12)
        later = line.r
        if last is None:
            last = line
        if past:
            break  # the line before the first one at or below the snapshot: read to check its order, then done
        if line.r <= revision:
            past = True
            continue
        ahead.append(line)
    ahead.reverse()
    return ahead, last, (end if end < total else None)


def _backwards(f: BinaryIO, end: int) -> Iterator[bytes]:
    """The file's lines before `end` (which follows a line break), last first. Linear in the bytes read: a line longer
    than a block is kept as its pieces and joined once (S1510 fix round 5: re-copying a growing remainder at every
    block took about 70 times a 10 MB line's size)."""
    if end <= 0:
        return
    pos = end
    pieces: list[bytes] = []  # the line being read, its pieces last first
    trailing = True  # the break that ends the last line
    while pos > 0:
        start = max(0, pos - TAIL_BLOCK)
        block = files.read_block(f, start, pos - start)
        pos = start
        hi = len(block)
        if trailing:
            hi -= 1  # `end` follows a line break
            trailing = False
        while (nl := block.rfind(b"\n", 0, hi)) >= 0:
            pieces.append(block[nl + 1 : hi])
            yield b"".join(reversed(pieces))
            pieces = []
            hi = nl
        pieces.append(block[:hi])
    yield b"".join(reversed(pieces))  # the file's first line
