"""The one session store of every stage family (A-import B.2 "The session" and "One store, two families", JB-3;
B.3 "Session store"; shared-layer §2.8; S0307).

**On disk, read per call, never held in memory** (T8; ADR-0011): `local/<key>/<family folder>/<session_id>/` holds

- `drafts-<source_id>.<gen>.jsonl`: a source's drafts as read, one JSON object per line, **written once**, with
  `drafts-<source_id>.<gen>.idx`, each draft's byte offset as 8 bytes (a page read seeks, never reads the whole file);
- `edits.jsonl`: one line per applied call, **appended**: its revision `r`, its `request_id` `q`, its event `e`, its
  answer `a`, its edits `t` (each `[target, ops]`, the target a draft, a ledger entry with its `key_digest`, or a
  pair: `draft_target`, `ledger_target`, `pair_target`), and what it changed of the session (`st` state, `o` owner,
  `s` a source, `p` plan);
- `answers/<request_id>.json`: the answer of each applied call, written once after its line;
- `session.json`: the snapshot (family, owner, state, revision, plan, sources, times, `folded_through`), **replaced**
  after each call.

**The commit point of a call is its edit line.** After it come its answer and the snapshot; a crash before them is
repaired by the next call (`_load`): the lines past the snapshot's revision are read back from the end of the edits
and applied to it, and the last line's answer is written when it is missing. A torn last line (no line break) was
never applied: it is dropped whole, and cut away before the next append. Any other line that does not read, or a
snapshot that does not, makes the session unreadable (`Unreadable`), never half read (INV-22).

**A repeated `request_id`** (B-J13) answers the first answer and changes nothing: found by its answer file in O(1),
before the revision check, so a retry after a lost answer is never applied twice and never refused as stale.
**The revision** rises by one per applied call; a call naming an older `expected_revision` is `Stale`.
**One writer** (J-D1): only the owner stages into, proposes from or discards a session; another caller's id is
`Unknown`, so its existence is not told. The window may read an agent's session (it shows it live, read-only) and
**take it over** (`take_over`: the user's choice, ADR-0076), after which it is the window's.
**The count bound** (`app.platform.staged`): a create past the caller's bound is `Full`; nothing is evicted.
**The statechart** is the family's table: an event with no row from the session's state is `NotNow`; a state the
table calls an end removes the session's folder; a `held` state refuses discard and take-over.

**The fold** (keyed by edit target): a page of drafts applies, to each draft in it, the ops of every line past
`folded_through` that targets it, in revision order (O(page + e)). When the edits that target drafts grow past the
drafts' own bytes, they are folded into a new generation of each source's drafts (amortised linear): the new files
are written beside the old, the snapshot naming them is the fold's commit point, then the old generation and the
folded edits go. Edits of other targets (Reconcile's ledger entries and pairs) are kept.

**The stop check** (T7): a source's drafts are written with the caller's `stop`, asked before each draft; a stop
writes nothing and leaves the session at its revision (`StoppedWrite`).

**Concurrency:** every call that reads or writes a session's files holds that session's turn in the workspace's
queue map (`app.workspaces.queues`), and a create holds its owner's creation turn; the store itself takes no lock.
**No deletion by age** (D9): a session ends only by its statechart (committed, discarded).
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

from app.platform.adapters import session_files as files
from app.platform.plans import PlanCaller
from app.platform.staged import Chart, bound_for, count_key

__all__ = [
    "Answered",
    "Damaged",
    "Family",
    "Full",
    "NewSource",
    "NotNow",
    "Refused",
    "SessionStore",
    "Source",
    "Stale",
    "Step",
    "StoppedWrite",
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
FORMAT: Final = 1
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


BAD_CALL: Final = "the session store was called with an id of another shape or a source id used twice"


class BadCall(ValueError):
    """A call the store's callers never make (an id of another shape, a source id used twice): a bug of ours."""


class Unreadable(Exception):
    """A session whose files do not read as the store wrote them (damaged, or not ours): refused whole (INV-22)."""


@dataclass(frozen=True, slots=True)
class Family:
    """One stage family (`app.platform.staged`): its name (its bound's), its folder, its statechart, how one edit's
    ops apply to a record (pure), and any take-over refusal of its own (Reconcile's `window_has_one_for_this_account`,
    JB-3), given the session and the window's own sessions of the family."""

    name: str
    folder: str
    chart: Chart
    fold: Callable[[dict[str, Any], Any], dict[str, Any]]
    take_over_refusal: Callable[[View, Sequence[View]], str | None] | None = None


@dataclass(frozen=True, slots=True)
class Source:
    """A source of drafts in a session: its id, the family's facts about it, its draft count, bytes and generation."""

    source_id: str
    meta: Mapping[str, Any]
    drafts: int
    size: int
    gen: int = 0


@dataclass(frozen=True, slots=True)
class View:
    """A session as its snapshot and the lines past it say (no drafts in it)."""

    session_id: str
    family: str
    owner: PlanCaller
    state: str
    revision: int
    plan_id: str | None
    sources: tuple[Source, ...]
    created: str
    touched: str
    folded_through: int = 0
    unfolded: int = 0


@dataclass(frozen=True, slots=True)
class NewSource:
    """A source to add: its id, facts and drafts (each a JSON object with a `draft_id`), read lazily."""

    source_id: str
    meta: Mapping[str, Any]
    drafts: Iterable[Mapping[str, Any]]


_KEEP: Final = "\x00keep"


@dataclass(frozen=True, slots=True)
class Step:
    """One call's change: its statechart event, its edits (`[target, ops]`), a source to add, the plan it now holds
    (`_KEEP` keeps the one it has), and its answer, made from the session after it (stored for a repeat)."""

    event: str
    answer: Callable[[View], Any]
    edits: tuple[tuple[str, Any], ...] = ()
    source: NewSource | None = None
    plan_id: str | None = _KEEP


@dataclass(frozen=True, slots=True)
class Answered:
    answer: Any
    view: View | None
    repeated: bool = False


@dataclass(frozen=True, slots=True)
class Unknown:
    """No such session for this caller (never there, another caller's, or ended)."""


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
class Refused:
    """A take-over refused: `held`, `window_has_one`, or the family's own reason."""

    why: str


@dataclass(frozen=True, slots=True)
class Damaged:
    """A session folder whose files do not read: whose it is cannot be told. Only the window is shown it, and only
    the window may remove it (`remove_damaged`), the way out of INV-22's refusal; it counts in no caller's bound."""

    session_id: str


@dataclass(frozen=True, slots=True)
class StoppedWrite:
    """The caller's stop came while the source was written: nothing was applied."""


type Outcome = Answered | Unknown | Stale | NotNow | Full | Refused | StoppedWrite


def _owner_json(owner: PlanCaller) -> list[str | None]:
    return [owner.kind, owner.client, owner.conversation]


def _owner(raw: Any) -> PlanCaller:
    if not (isinstance(raw, list) and len(raw) == 3 and raw[0] in ("window", "agent", "assistant")):  # pyright: ignore[reportUnknownArgumentType]
        raise Unreadable
    kind, client, conversation = raw  # pyright: ignore[reportUnknownVariableType]
    if not all(v is None or isinstance(v, str) for v in (client, conversation)):  # pyright: ignore[reportUnknownVariableType]
        raise Unreadable
    return PlanCaller(kind, client, conversation)  # pyright: ignore[reportUnknownArgumentType]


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
    return {"id": s.source_id, "meta": dict(s.meta), "drafts": s.drafts, "size": s.size, "gen": s.gen}


def _source(raw: Any) -> Source:
    try:
        sid, meta, n, size, gen = raw["id"], raw["meta"], raw["drafts"], raw["size"], raw["gen"]
    except (KeyError, TypeError) as e:
        raise Unreadable from e
    if not (isinstance(sid, str) and valid_id(sid) and isinstance(meta, dict)):
        raise Unreadable
    if not all(isinstance(v, int) and v >= 0 for v in (n, size, gen)):
        raise Unreadable
    return Source(sid, meta, n, size, gen)  # pyright: ignore[reportUnknownArgumentType]


def _snapshot_json(v: View) -> dict[str, Any]:
    return {
        "format": FORMAT,
        "family": v.family,
        "id": v.session_id,
        "owner": _owner_json(v.owner),
        "state": v.state,
        "revision": v.revision,
        "plan": v.plan_id,
        "sources": [_source_json(s) for s in v.sources],
        "created": v.created,
        "touched": v.touched,
        "folded_through": v.folded_through,
        "unfolded": v.unfolded,
    }


@dataclass(slots=True)
class _Line:
    r: int
    q: str
    raw: dict[str, Any] = field(default_factory=lambda: {})


def _drafts_name(source_id: str, gen: int) -> str:
    return f"drafts-{source_id}.{gen}.jsonl"


def _idx_name(source_id: str, gen: int) -> str:
    return f"drafts-{source_id}.{gen}.idx"


class SessionStore:
    """One family's sessions in one workspace's machine-local folder (the module's docstring). Made per call: it
    holds only its folder, family and clock."""

    __slots__ = ("_family", "_now", "_root")

    def __init__(self, local: Path, family: Family, now: Callable[[], datetime]) -> None:
        self._root = local / family.folder
        self._family = family
        self._now = now

    # -- reads ------------------------------------------------------------------------------------------------------

    def view(self, viewer: PlanCaller, session_id: str) -> View | Unknown:
        """The session as `viewer` may see it: its owner, or the window reading an agent's (read-only). A damaged
        session raises `Unreadable` to the window and is `Unknown` to an AI caller (whose it is cannot be told)."""
        if not valid_id(session_id):
            return Unknown()
        try:
            loaded = self._load(session_id, repair=False)
        except Unreadable:
            if viewer.kind == "window":
                raise
            return Unknown()
        if loaded is None or not _may_read(viewer, loaded.owner):
            return Unknown()
        return loaded

    def views(self, viewer: PlanCaller) -> list[View | Damaged]:
        """Every session `viewer` may see, oldest first, then the damaged ones (the window only)."""
        out = [v for v in self._all() if isinstance(v, Damaged) or _may_read(viewer, v.owner)]
        if viewer.kind != "window":
            out = [v for v in out if not isinstance(v, Damaged)]
        return sorted(
            out, key=lambda v: ("~", "", v.session_id) if isinstance(v, Damaged) else ("", v.created, v.session_id)
        )

    def remove_damaged(self, window: PlanCaller, session_id: str) -> bool:
        """The window removes a damaged session (its way out); False when the session reads or is not there."""
        if window.kind != "window" or not valid_id(session_id):
            return False
        try:
            if self._load(session_id, repair=False) is not None:
                return False
        except Unreadable:
            files.retire_folder(self._root, session_id)
            return True
        return False

    def _all(self) -> list[View | Damaged]:
        out: list[View | Damaged] = []
        for name in files.listed(self._root):
            if not valid_id(name):
                continue
            try:
                loaded = self._load(name, repair=False)
            except (Unreadable, files.NotRegular):
                out.append(Damaged(name))
                continue
            if loaded is not None:
                out.append(loaded)
        return out

    def page(self, viewer: PlanCaller, session_id: str, source_id: str, start: int, count: int) -> list[dict[str, Any]]:
        """Drafts `start` to `start + count` of a source, each with its edits folded in (O(page + e))."""
        v = self.view(viewer, session_id)
        if isinstance(v, Unknown):
            return []
        source = next((s for s in v.sources if s.source_id == source_id), None)
        if source is None or start >= source.drafts or count <= 0:
            return []
        folder = self._root / session_id
        end = min(source.drafts, start + count)
        idx = files.read_at(folder / _idx_name(source_id, source.gen), start * OFFSET_BYTES, (end - start) * 8)
        offsets = [int.from_bytes(idx[i : i + OFFSET_BYTES], "big") for i in range(0, len(idx), OFFSET_BYTES)]
        if len(offsets) != end - start:
            raise Unreadable
        stop = source.size
        if end < source.drafts:
            stop = int.from_bytes(files.read_at(folder / _idx_name(source_id, source.gen), end * 8, 8), "big")
        chunk = files.read_at(folder / _drafts_name(source_id, source.gen), offsets[0], stop - offsets[0])
        records: list[dict[str, Any]] = []
        for i, off in enumerate(offsets):
            to = (offsets[i + 1] if i + 1 < len(offsets) else stop) - offsets[0]
            record = _loads(chunk[off - offsets[0] : to])
            if not isinstance(record, dict):
                raise Unreadable
            records.append(record)  # pyright: ignore[reportUnknownArgumentType]
        wanted = {draft_target(str(r.get("draft_id"))): i for i, r in enumerate(records)}
        for line in self._lines(folder, after=v.folded_through):
            for target, ops in _edits_of(line):
                i = wanted.get(target)
                if i is not None:
                    records[i] = self._family.fold(records[i], ops)
        return records

    # -- writes -----------------------------------------------------------------------------------------------------

    def create(
        self, owner: PlanCaller, session_id: str, request_id: str, step: Step, stop: Callable[[], bool] = lambda: False
    ) -> Outcome:
        """A new session of `owner`, made whole with its first call (`step` from the chart's first state), or the
        first answer of `request_id` when one of the owner's sessions applied it, or `Full`."""
        if not (valid_id(session_id) and valid_id(request_id)):
            raise BadCall(BAD_CALL)  # ids are lower-case UUIDs
        prefix = _prefix(owner)
        files.sweep(self._root, prefix)
        mine = [v for v in self._all() if isinstance(v, View) and count_key(v.owner) == count_key(owner)]
        for v in mine:
            if v.owner == owner:
                earlier = self._answer(v.session_id, request_id)
                if earlier is not None:
                    return Answered(earlier, v, repeated=True)
        bound = bound_for(self._family.name, owner)
        if bound is not None and len(mine) >= bound:
            return Full(bound)
        chart = self._family.chart
        to = chart.to(chart.first, step.event)
        if to is None:
            return NotNow(chart.first, False)
        now = self._now().isoformat()
        before = View(session_id, self._family.name, owner, chart.first, 0, None, (), now, now)
        result: list[Outcome] = []

        def fill(folder: Path) -> None:
            result.append(self._apply(folder, before, request_id, step, to, stop))

        try:
            files.publish_folder(self._root, session_id, fill, prefix)
        except files.Stopped:
            return StoppedWrite()
        return result[0]

    def stage(
        self,
        owner: PlanCaller,
        session_id: str,
        request_id: str,
        step: Step,
        expected_revision: int | None = None,
        stop: Callable[[], bool] = lambda: False,
    ) -> Outcome:
        """One call on the owner's session (the module's docstring)."""
        if not valid_id(request_id):
            raise BadCall(BAD_CALL)  # a request id is a lower-case UUID
        if not valid_id(session_id):
            return Unknown()
        try:
            v = self._load(session_id, repair=True)
        except Unreadable:
            if owner.kind == "window":
                raise
            return Unknown()  # whose it is cannot be told: never told to an AI caller
        if v is None or v.owner != owner:
            return Unknown()
        earlier = self._answer(session_id, request_id)
        if earlier is not None:
            return Answered(earlier, v, repeated=True)
        if expected_revision is not None and expected_revision != v.revision:
            return Stale(v.revision)
        to = self._family.chart.to(v.state, step.event)
        if to is None:
            return NotNow(v.state, v.state in self._family.chart.held)
        folder = self._root / session_id
        try:
            done = self._apply(folder, v, request_id, step, to, stop)
        except files.Stopped:
            return StoppedWrite()
        # After the commit point nothing may turn an applied call's answer into a failure: the removal of an ended
        # session and the fold are best effort (an ended session reads as gone; a fold not done is done later)
        if to in self._family.chart.ends:
            with contextlib.suppress(OSError):
                files.retire_folder(self._root, session_id)
        elif isinstance(done, Answered) and done.view is not None:
            self._maybe_fold(folder, done.view)
        return done

    def take_over(self, window: PlanCaller, session_id: str, request_id: str, answer: Callable[[View], Any]) -> Outcome:
        """The window takes an AI caller's session (J-D1, ADR-0076): from then on it is the window's."""
        if window.kind != "window" or not valid_id(request_id):
            raise BadCall(BAD_CALL)  # only the window takes a session over, with a lower-case UUID request id
        if not valid_id(session_id):
            return Unknown()
        v = self._load(session_id, repair=True)
        if v is None:
            return Unknown()
        earlier = self._answer(session_id, request_id)
        if earlier is not None:
            return Answered(earlier, v, repeated=True)
        if v.owner == window:
            return Answered(answer(v), v)
        if v.state in self._family.chart.held:
            return Refused("held")
        own = [o for o in self._all() if isinstance(o, View) and o.owner.kind == "window"]
        bound = bound_for(self._family.name, window)
        if bound is not None and len(own) >= bound:
            return Refused("window_has_one")
        hook = self._family.take_over_refusal
        why = hook(v, own) if hook is not None else None
        if why is not None:
            return Refused(why)
        step = Step(event="", answer=answer, plan_id=_KEEP)
        return self._apply(self._root / session_id, v, request_id, step, v.state, lambda: False, owner=window)

    # -- inside -----------------------------------------------------------------------------------------------------

    def _apply(
        self,
        folder: Path,
        v: View,
        request_id: str,
        step: Step,
        to: str,
        stop: Callable[[], bool],
        owner: PlanCaller | None = None,
    ) -> Outcome:
        revision = v.revision + 1
        sources = v.sources
        added: Source | None = None
        if step.source is not None:
            if not valid_id(step.source.source_id) or any(s.source_id == step.source.source_id for s in sources):
                raise BadCall(BAD_CALL)  # a new source has a new lower-case UUID id
            added = _write_source(folder, step.source, stop)
            sources = (*sources, added)
        plan = v.plan_id if step.plan_id == _KEEP else step.plan_id
        new_owner = owner if owner is not None else v.owner
        draft_bytes = sum(len(_dumps(ops)) for target, ops in step.edits if is_draft_target(target))
        after = replace(
            v,
            owner=new_owner,
            state=to,
            revision=revision,
            plan_id=plan,
            sources=sources,
            touched=self._now().isoformat(),
            unfolded=v.unfolded + draft_bytes,
        )
        line: dict[str, Any] = {"r": revision, "q": request_id, "e": step.event, "st": to, "at": after.touched}
        if step.edits:
            line["t"] = [[t, ops] for t, ops in step.edits]
        if added is not None:
            line["s"] = _source_json(added)
        if step.plan_id != _KEEP:
            line["p"] = plan
        if owner is not None:
            line["o"] = _owner_json(owner)
        if draft_bytes:
            line["u"] = draft_bytes
        answer = step.answer(after)
        line["a"] = answer  # in the line, so a crash before its answer file is repaired with this very answer
        files.append(folder / EDITS, _dumps(line) + b"\n")  # the commit point
        self._write_answer(folder, request_id, answer)
        self._snapshot(folder, after)
        return Answered(answer, after)

    def _write_answer(self, folder: Path, request_id: str, answer: Any) -> None:
        (folder / ANSWERS).mkdir(mode=files.FOLDER_MODE, exist_ok=True)
        files.write_new(folder / ANSWERS, f"{request_id}.json", (_dumps(answer),))

    def _snapshot(self, folder: Path, v: View) -> None:
        # Best effort after the commit point: a snapshot not replaced is rebuilt from the lines past it (`_load`), so
        # a failure here never makes an applied call's answer untrue
        try:
            files.replace(folder, SESSION, _dumps(_snapshot_json(v)))
        except OSError:
            return

    def _answer(self, session_id: str, request_id: str) -> Any | None:
        data = files.read(self._root / session_id / ANSWERS / f"{request_id}.json")
        return None if data is None else _loads(data)

    def _load(self, session_id: str, *, repair: bool) -> View | None:
        """The session from its snapshot and the lines past it; None when its folder is not there. With `repair`
        (a write's load, holding the session's turn), a torn last line is cut away and a missing last answer written."""
        folder = self._root / session_id
        try:
            data = files.read(folder / SESSION)
        except files.NotRegular as e:
            raise Unreadable from e
        if data is None:
            if (folder / EDITS).exists() or (folder / ANSWERS).exists():
                raise Unreadable  # a session's files without its snapshot: not as the store leaves them
            return None
        raw = _loads(data)
        v = _view(raw, session_id, self._family.name)
        ahead, last, whole = _tail(folder / EDITS, v.revision)
        for line in ahead:
            v = _applied(v, line)
        if v.state in self._family.chart.ends:
            return None  # an ended session whose removal did not finish reads as gone
        if repair:
            if whole is not None:
                files.cut(folder / EDITS, whole)
            if last is not None and self._answer(session_id, last.q) is None:
                if "a" not in last.raw:
                    raise Unreadable  # every line the store writes carries its answer
                self._write_answer(folder, last.q, last.raw["a"])
            if ahead:
                self._snapshot(folder, v)
        return v

    def _lines(self, folder: Path, *, after: int) -> Iterator[_Line]:
        data = files.read(folder / EDITS) or b""
        end = data.rfind(b"\n") + 1  # a torn last line was never applied
        for text in data[:end].splitlines():
            line = _line(text)
            if line.r > after:
                yield line

    def _maybe_fold(self, folder: Path, v: View) -> None:
        size = sum(s.size for s in v.sources)
        if size == 0 or v.unfolded <= size:
            return
        by_target: dict[str, list[Any]] = {}
        kept: list[bytes] = []
        for line in self._lines(folder, after=0):
            others = [[t, ops] for t, ops in _edits_of(line) if not is_draft_target(t)]
            if others:
                kept.append(_dumps({"r": line.r, "q": line.q, "e": line.raw.get("e", ""), "t": others}) + b"\n")
            if line.r > v.folded_through:
                for t, ops in _edits_of(line):
                    if is_draft_target(t):
                        by_target.setdefault(t, []).append(ops)
        new_sources: list[Source] = []
        try:
            for s in v.sources:
                new_sources.append(self._fold_source(folder, s, by_target))
            after = replace(v, sources=tuple(new_sources), folded_through=v.revision, unfolded=0)
            files.replace(folder, SESSION, _dumps(_snapshot_json(after)))  # the fold's commit point
        except OSError:
            for s in new_sources:  # the new generation is named by no snapshot: removed, the old one stays
                for name in (_drafts_name(s.source_id, s.gen), _idx_name(s.source_id, s.gen)):
                    files.remove(folder, name)
            return
        for s in v.sources:
            for name in (_drafts_name(s.source_id, s.gen), _idx_name(s.source_id, s.gen)):
                files.remove(folder, name)
        with contextlib.suppress(OSError):  # the old edits stay readable: the snapshot's folded_through skips them
            files.replace(folder, EDITS, b"".join(kept))

    def _fold_source(self, folder: Path, s: Source, by_target: Mapping[str, list[Any]]) -> Source:
        def folded() -> Iterator[Mapping[str, Any]]:
            for text in files.lines(folder / _drafts_name(s.source_id, s.gen)):
                record = _loads(text)
                for ops in by_target.get(draft_target(str(record.get("draft_id"))), ()):
                    record = self._family.fold(record, ops)
                yield record

        gen = s.gen + 1
        for name in (_drafts_name(s.source_id, gen), _idx_name(s.source_id, gen)):
            files.remove(folder, name)  # a crashed fold's leftover, never named by the snapshot
        return _write_source(folder, NewSource(s.source_id, s.meta, folded()), lambda: False, gen)


def _prefix(owner: PlanCaller) -> str:
    """A file-name-safe name of the owner's count (its creates are serialized by its creation turn)."""
    kind, client = count_key(owner)
    return f"{kind}-{hashlib.sha256((client or '').encode()).hexdigest()[:16]}"


def _may_read(viewer: PlanCaller, owner: PlanCaller) -> bool:
    return viewer == owner or (viewer.kind == "window" and owner.kind != "window")


def _write_source(folder: Path, source: NewSource, stop: Callable[[], bool], gen: int = 0) -> Source:
    offsets = bytearray()
    sizes: list[int] = []  # each draft's line length, in order (its offset is the sum before it)

    def lines() -> Iterator[bytes]:
        at = 0
        for draft in source.drafts:
            data = _dumps(dict(draft)) + b"\n"
            offsets.extend(at.to_bytes(OFFSET_BYTES, "big"))
            sizes.append(len(data))
            at += len(data)
            yield data

    files.write_new(folder, _drafts_name(source.source_id, gen), lines(), stop)
    indexed = False
    try:
        files.write_new(folder, _idx_name(source.source_id, gen), (bytes(offsets),), stop)
        indexed = True
    finally:
        if not indexed:  # drafts without their index are named by nothing: removed
            files.remove(folder, _drafts_name(source.source_id, gen))
    return Source(source.source_id, source.meta, len(sizes), sum(sizes), gen)


def _int(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise Unreadable
    return value


def _text(value: object) -> str:
    if not isinstance(value, str):
        raise Unreadable
    return value


def _view(raw: Any, session_id: str, family: str) -> View:
    if not isinstance(raw, dict):
        raise Unreadable
    snap: dict[str, Any] = raw  # pyright: ignore[reportUnknownVariableType]
    if snap.get("format") != FORMAT or snap.get("id") != session_id or snap.get("family") != family:
        raise Unreadable
    plan = snap.get("plan")
    sources = snap.get("sources")
    if not isinstance(sources, list) or (plan is not None and not isinstance(plan, str)):
        raise Unreadable
    return View(
        session_id,
        family,
        _owner(snap.get("owner")),
        _text(snap.get("state")),
        _int(snap.get("revision")),
        plan,
        tuple(_source(x) for x in sources),  # pyright: ignore[reportUnknownVariableType]
        _text(snap.get("created")),
        _text(snap.get("touched")),
        _int(snap.get("folded_through")),
        _int(snap.get("unfolded")),
    )


def _line(text: bytes) -> _Line:
    raw = _loads(text)
    if not isinstance(raw, dict):
        raise Unreadable
    r, q = raw.get("r"), raw.get("q")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    if not (isinstance(r, int) and not isinstance(r, bool) and r > 0 and isinstance(q, str) and valid_id(q)):
        raise Unreadable
    return _Line(r, q, raw)  # pyright: ignore[reportUnknownArgumentType]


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
        sources = (*sources, _source(raw["s"]))
    plan = raw.get("p", v.plan_id)
    owner = _owner(raw["o"]) if "o" in raw else v.owner
    unfolded = raw.get("u", 0)
    touched = raw.get("at", v.touched)
    if not (isinstance(unfolded, int) and isinstance(touched, str) and (plan is None or isinstance(plan, str))):
        raise Unreadable
    return replace(
        v,
        revision=line.r,
        state=state,
        sources=sources,
        plan_id=plan,
        owner=owner,
        unfolded=v.unfolded + unfolded,
        touched=touched,
    )


def _tail(path: Path, revision: int) -> tuple[list[_Line], _Line | None, int | None]:
    """The whole lines past `revision` (read back from the end: O(lines past it)), the last whole line, and the length
    to cut the file to when its last line is torn (None when it is not)."""
    total = files.size(path)
    if total == 0:
        return [], None, None
    pos, buf = total, b""
    while pos > 0 and b"\n" not in buf:
        start = max(0, pos - TAIL_BLOCK)
        buf = files.read_at(path, start, pos - start) + buf
        pos = start
    nl = buf.rfind(b"\n")
    if nl < 0:
        return [], None, 0  # one torn line and nothing before it
    end = pos + nl + 1
    ahead: list[_Line] = []
    last: _Line | None = None
    for text in _backwards(path, end):
        line = _line(text)
        if last is None:
            last = line
        if line.r <= revision:
            break
        ahead.append(line)
    ahead.reverse()
    return ahead, last, (end if end < total else None)


def _backwards(path: Path, end: int) -> Iterator[bytes]:
    """The file's lines before `end` (which follows a line break), last first."""
    pos, carry = end, b""
    while pos > 0:
        start = max(0, pos - TAIL_BLOCK)
        block = files.read_at(path, start, pos - start) + carry
        pos = start
        parts = block.split(b"\n")
        yield from reversed(parts[1:-1] if pos > 0 else parts[:-1])
        carry = parts[0] + b"\n" if pos > 0 else b""
