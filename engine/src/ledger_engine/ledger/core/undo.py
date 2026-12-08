"""The `data.undo` mutator's edit producer: the inverse of one change Finzytrack saved (intent-table row `data.undo`;
shared-layer §3.3; ADR-0009: every mutator is an edit producer; S0262). Pure over the snapshot and the request:
Beancount's parser only, nothing read or written.

**One change per call, never an undo** (owner, 2026-12-07, in session: "Undo once, no redo (Recommended)"): each change
is undone once, one at a time; an undo itself is not undone, so the sidecar never asks for the inverse of one (W2c
refuses it before planning; the request carries no record of what a change undid, so this module cannot tell).
**No fallback** (owner, 2026-12-08, in session: "No fallback (Cheapest, Cleanest, Recommended)"): when a file was
changed outside Finzytrack since the change, the undo is refused, never placed by searching for text.

**The request** (`PreviewParams.request`, built by the sidecar from the trail's records, W2c; every key present, no
other key): `{"change": record, "later": [record]}`, each record `{"change_id", "files": [{"path", "pre_sha",
"post_sha", "splices": [{"start", "end", "old", "new", "at"}]}]}` as the trail keeps it (`source_edit.Splice`: code
points of the decoded texts, in the order the save made them). `change` is the change to undo; `later` is every change
the trail holds as applied after it that names one of its files, oldest first. A later change and the undo of it that
follows it directly in a file's chain may be left out together: their bytes cancel and the hashes still chain. A
request that does not hold together (an id of another shape or twice, a change with no file, a file twice in a
change, a hash of another shape, splices out of order or overlapping, an `old` not as long as its range, an `at` that
is not the splice's own) is refused `bad_request`, nothing planned.

**Per file** of the change (each must be in the ledger now, else `file_missing`): the hashes must chain from the
change to the file now: the change's `post_sha` is the first later record's `pre_sha`, each later record's
`post_sha` the next one's `pre_sha`, and the last `post_sha` (the change's, with none later) the file's hash now;
any break is an edit made outside Finzytrack since, refused `changed_outside` (W2c's text: "This file was changed
outside Finzytrack since. Undo it by hand."). Later records out of order, or one left out, break the chain the same
way: the records cannot tell them from an outside edit, and a request the sidecar built wrong is W2c's fault, for
W2c's tests (verifier V2-1, S0262 round 2).
Each span the change wrote (`at` to `at + len(new)` of its new text) is then carried forward through the later
changes' splices by their length changes (a splice ending at or before the span shifts it, except a later insert at
the very place an empty span stands, which goes after it; one starting at or after its end does not) and must then
hold exactly the recorded `new` text, else `bad_request` (the records do not match the file). **A later change that
touches a span refuses the plan** `touched_later`, naming every such change (`Refusal.later`, in the trail's order;
each span grows over the later splices that touch it as it is carried forward, so a change that touched the text
another later change wrote over the span is named too). Example: change C added a dinner at the end; D renamed its
`Expenses:Food`: undoing C names D; undo D first, then C (D and its undo cancel, so the sidecar may leave both out).
Spans that land on one place (two adjacent deletes, or deletes a later delete brought together) get their texts back
in the change's recorded order. **An order the request cannot tell** (ADR-0074; red team RT2-1, S0262 round 2): a
deleted text goes back first, before what later changes inserted at that very place since; when that was an undo's
put-back of text that stood beside it, the right order is in records before the change, not in the request (file
"X Y Z" and file "Y X Z", change 1 deleting X, change 2 Y, undo 1, then undo 2, give byte-identical requests), and a
later addition there has no order at all. So the two texts are held to ADR-0074's allow-list (`_order_safe`): the
same text from one insert, or every pair of their entries identical, of other dates or sort ranks, or two
transactions with no cost and no price; anything else is refused `order_unknown` (W2c's text: "Finzytrack cannot tell
the order these entries stood in. Undo it by hand."). Example: two lots of one day deleted by two changes and put
back oldest first could change which lot a FIFO sale took: refused; two same-day meals come back swapped, with every
total and balance as before. Since the hashes must chain, an inverse whose removed text is already gone, or whose
put-back text is already there, through a change the trail cannot see (set aside as damaged), is refused
(BL-0451's must-not-pass; S0261 RT-4).

**The plan**: per file, the result as `source_edit.Restore` edits over the text now, one per changed run (never two
touching), each with the entries its range touches (`source_edit.touched`); the intended change removes exactly those
entries (by their keys in the text now) and inserts the entries of the new text the put-back text touches (by their
keys in the new text, parsed as that file). The contract then holds the result to it like any plan (ADR-0008 steps
1-3): every untouched entry identical and in order, every byte outside the ranges identical, new errors listed. Bytes
it protects: the files of the undone change only.

**Stated limits:** `touched_later` may name a change that touched only text another named change wrote over the
span; a change whose splices put back what was there leaves its file out of the plan, and an undo that would change
no byte is refused `bad_request`; later records sent out of order or with one left out are refused
`changed_outside`, as an outside edit (the records cannot tell the two apart). An order the request cannot tell may
leave entries in another file order where ADR-0074 allows it (running balances within a day list in another order);
a plugin outside Beancount that depends on file order is not covered. A later change and its undo that are not next
to each other in the chain are both named `touched_later` when the first touched a span, a dead end (BL-0467).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final, cast

from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger.core import entry_keys
from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se

MUTATOR: Final = "data.undo"
KEYS: Final = frozenset({"change", "later"})
CHANGE_KEYS: Final = frozenset({"change_id", "files"})
FILE_KEYS: Final = frozenset({"path", "pre_sha", "post_sha", "splices"})
SPLICE_KEYS: Final = frozenset({"start", "end", "old", "new", "at"})
ID: Final = re.compile(r"[0-9a-z][0-9a-z-]{0,63}")  # a trail change id's shape (`app.platform.trail`)
SHA: Final = re.compile(r"[0-9a-f]{64}")
OUTSIDE: Final = "the file was changed outside Finzytrack since the change"
TOUCHED: Final = "a later change touched these entries: undo it first"
NOT_MATCHING: Final = "the change records do not match the file's text"
ORDER: Final = "the order these entries stood in cannot be told, and it could change Beancount's results"


@dataclass(frozen=True, slots=True)
class Splice:
    """A recorded splice in its change's old text: characters `start` to `end` held `old` and got `new`."""

    start: int
    end: int
    old: str
    new: str


@dataclass(frozen=True, slots=True)
class FileRecord:
    path: str
    pre_sha: str
    post_sha: str
    splices: tuple[Splice, ...]


@dataclass(frozen=True, slots=True)
class Change:
    change_id: str
    files: Mapping[str, FileRecord]


@dataclass(frozen=True, slots=True)
class Request:
    change: Change
    later: tuple[Change, ...]


def _bad(detail: str, path: str | None = None) -> se.Refusal:
    return se.Refusal(se.Reason.BAD_REQUEST, path, detail)


def _nat(value: object) -> bool:
    return type(value) is int and value >= 0


def _delta(s: Splice) -> int:
    return len(s.new) - (s.end - s.start)


def with_at(splices: Sequence[Splice]) -> list[tuple[Splice, int]]:
    """Each splice with the place its new text starts in its change's new text (the record's `at`)."""
    out: list[tuple[Splice, int]] = []
    shift = 0
    for s in splices:
        out.append((s, s.start + shift))
        shift += _delta(s)
    return out


def _splices(value: object) -> tuple[Splice, ...] | se.Refusal:
    """The splices in the order the save made them: by place, none overlapping (`source_edit`'s rule: ranges share no
    character, no two points at one place, no point at the start of a range), each `old` as long as its range, each
    `at` its own."""
    if not isinstance(value, list):
        return _bad("splices must be a list")
    out: list[Splice] = []
    shift = 0
    for item in cast("list[object]", value):
        if not isinstance(item, dict) or frozenset(cast("dict[str, object]", item)) != SPLICE_KEYS:
            return _bad("a splice has exactly start, end, old, new and at")
        o = cast("dict[str, object]", item)
        start, end, at, old, new = o["start"], o["end"], o["at"], o["old"], o["new"]
        if not (_nat(start) and _nat(end) and _nat(at)) or not isinstance(old, str) or not isinstance(new, str):
            return _bad("a splice's places are whole numbers from 0 and its texts are text")
        start, end, at = cast("int", start), cast("int", end), cast("int", at)
        if end < start or len(old) != end - start:
            return _bad("a splice's old text is not as long as its range")
        if out and (start < out[-1].end or start == out[-1].start):
            return _bad("splices out of order or overlapping")
        if at != start + shift:
            return _bad("a splice's place in the new text is not its own")
        out.append(Splice(start, end, old, new))
        shift += len(new) - (end - start)
    return tuple(out)


def _file(value: object) -> FileRecord | se.Refusal:
    if not isinstance(value, dict) or frozenset(cast("dict[str, object]", value)) != FILE_KEYS:
        return _bad("a file has exactly path, pre_sha, post_sha and splices")
    o = cast("dict[str, object]", value)
    path, pre, post = o["path"], o["pre_sha"], o["post_sha"]
    if not isinstance(path, str) or not path:
        return _bad("a file's path is text")
    if not isinstance(pre, str) or not SHA.fullmatch(pre) or not isinstance(post, str) or not SHA.fullmatch(post):
        return _bad("a file's hashes are SHA-256 in lower-case hex")
    splices = _splices(o["splices"])
    if isinstance(splices, se.Refusal):
        return splices
    return FileRecord(path, pre, post, splices)


def _change(value: object) -> Change | se.Refusal:
    if not isinstance(value, dict) or frozenset(cast("dict[str, object]", value)) != CHANGE_KEYS:
        return _bad("a change has exactly change_id and files")
    o = cast("dict[str, object]", value)
    change_id, files = o["change_id"], o["files"]
    if not isinstance(change_id, str) or not ID.fullmatch(change_id):
        return _bad("a change id has the trail's shape")
    if not isinstance(files, list):
        return _bad("a change's files are a list")
    out: dict[str, FileRecord] = {}
    for item in cast("list[object]", files):
        f = _file(item)
        if isinstance(f, se.Refusal):
            return f
        if f.path in out:
            return _bad("a change names a file twice")
        out[f.path] = f
    return Change(change_id, out)


def request_of(value: object) -> Request | se.Refusal:
    """The request, checked for its shape (the module's docstring)."""
    if not isinstance(value, Mapping) or frozenset(cast("Mapping[str, object]", value)) != KEYS:
        return _bad("the request has exactly change and later")
    o = cast("Mapping[str, object]", value)
    change = _change(o["change"])
    if isinstance(change, se.Refusal):
        return change
    if not change.files:
        return _bad("the change names no file")
    if not isinstance(o["later"], list):
        return _bad("later is a list")
    later: list[Change] = []
    for item in cast("list[object]", o["later"]):
        c = _change(item)
        if isinstance(c, se.Refusal):
            return c
        if c.change_id in {change.change_id, *(d.change_id for d in later)}:
            return _bad("a change is named twice")
        later.append(c)
    return Request(change, tuple(later))


# ---- the text being undone ------------------------------------------------------------------------------------------


type _Seg = tuple[int, int, str | None]  # characters `a` to `b` of the text now (None), or text put there


class _Working:
    """The text now with the splices undone so far, kept as runs of the text now and put-back text, so the plan's
    edits are the runs between (`pieces`)."""

    def __init__(self, now: str) -> None:
        self.now: Final = now
        self.segs: list[_Seg] = [(0, len(now), None)] if now else []

    @staticmethod
    def _size(seg: _Seg) -> int:
        a, b, put = seg
        return b - a if put is None else len(put)

    @staticmethod
    def _cut(seg: _Seg, i: int, j: int) -> _Seg:
        a, _, put = seg
        return (a + i, a + j, None) if put is None else (0, 0, put[i:j])

    def text(self) -> str:
        return "".join(self.now[a:b] if put is None else put for a, b, put in self.segs)

    def splice(self, start: int, end: int, put: str) -> None:
        before: list[_Seg] = []
        after: list[_Seg] = []
        pos = 0
        for seg in self.segs:
            n = self._size(seg)
            if pos < start:
                before.append(self._cut(seg, 0, min(n, start - pos)))
            if pos + n > end:
                after.append(self._cut(seg, max(0, end - pos), n))
            pos += n
        middle: list[_Seg] = [(0, 0, put)] if put else []
        self.segs = [g for g in [*before, *middle, *after] if self._size(g) > 0]

    def pieces(self) -> list[tuple[int, int, str]]:
        """The runs of the text now that changed: `start` to `end` of the text now get the text; never two touching,
        no run that changes nothing."""
        out: list[tuple[int, int, str]] = []
        pos = 0
        put: list[str] = []
        for a, b, text in [*self.segs, (len(self.now), len(self.now), None)]:
            if text is not None:
                put.append(text)
                continue
            new = "".join(put)
            if (a != pos or new) and self.now[pos:a] != new:
                out.append((pos, a, new))
            pos, put = b, []
        return out


# ---- mapped through the later changes ------------------------------------------------------------------------------


def _before(s: Splice, a: int, b: int) -> bool:
    """A later splice lies before the span `a` to `b`: it ends before the span's start, or at it, unless both are
    points at one place (a later insert at the very place an empty span stands goes after it, so the text comes back
    where it stood, before what was added there since)."""
    return s.end < a or (s.end == a and (s.start < s.end or a < b))


def _carried(a: int, b: int, splices: Sequence[Splice]) -> tuple[int, int, bool]:
    """The span `a` to `b` of a change's old text carried into its new text, grown over every splice that touches it;
    whether one did. A splice is before the span (`_before`), after it (it starts at or after the span's end), or
    touches it. One pass is enough: a change's splices do not overlap, so growing over one never makes another touch.
    With none touching, the span is carried exactly."""
    touching = [s for s in splices if not (_before(s, a, b) or s.start >= b)]
    before = sum(_delta(s) for s in splices if _before(s, a, b))
    if touching:
        a, b = min(a, *(s.start for s in touching)), max(b, *(s.end for s in touching))
    inside = sum(_delta(s) for s in touching)
    return a + before, b + before + inside, bool(touching)


type _Span = tuple[int, int, str, str, int, int]  # a, b, the recorded new text, the text put back, tied's end, blocks


def _tied(a: int, b: int, tail: int, blocks: int, splices: Sequence[Splice], a2: int) -> tuple[int, int]:
    """The text later changes put on the very place where the empty span `a` to `b` stands (`a` to `tail` of the old
    text, from `blocks` inserts), carried into the new text: it starts where the span goes (`a2`) and grows by each
    later insert at that very place, which goes after the span (`_before`) and before the text tied so far. The
    request cannot tell which side of that text the put-back stood on (ADR-0074; red team RT2-1)."""
    ties = [s for s in splices if s.start == s.end == a == b and s.new]
    if tail > a:
        return _carried(a, tail, splices)[1], blocks + len(ties)
    return a2 + sum(len(s.new) for s in ties), len(ties)


def _apart(e: port.Directive, f: port.Directive) -> bool:
    """Two entries whose file order cannot change Beancount's results (ADR-0074's allow-list): identical (their keys
    without their location), or of other dates or sort ranks (Beancount sorts by date, then rank, then file position),
    or both transactions with no posting holding a cost or a price (no lot a sale could take, no price of the day)."""
    if entry_keys.entry_key(e) == entry_keys.entry_key(f):
        return True
    if e.date != f.date or port.sort_order(e) != port.sort_order(f):
        return True
    return all(
        isinstance(x, port.Transaction) and all(p.cost is None and p.price is None for p in x.postings) for x in (e, f)
    )


def _order_safe(path: str, now: str, a: int, tail: int, put: str, blocks: int) -> bool:
    """`put` goes back at `a`, before `now[a:tail]`, the text `blocks` later inserts put on that very place, though it
    may have stood after some of it (ADR-0074): safe when the two texts are identical and that text came in one block
    (either side gives the same bytes), or when every entry of one and every entry of the other are `_apart`, read by
    Beancount's parser (INV-02) in the text now with `put` put back. Two texts that share an entry (a posting line put
    back beside another) are not apart: their order is inside one entry."""
    if blocks == 1 and put == now[a:tail]:
        return True
    snapshot = se.Snapshot({path: (now[:a] + put + now[a:]).encode("utf-8")})
    parsed = snapshot.parsed(path)
    mine = se.touched(snapshot, path, a, a + len(put))
    theirs = se.touched(snapshot, path, a + len(put), tail + len(put))
    if isinstance(parsed, se.Refusal) or isinstance(mine, se.Refusal) or isinstance(theirs, se.Refusal):
        return False
    if {t.lineno for t in mine} & {t.lineno for t in theirs}:
        return False
    return all(_apart(parsed.entries[t.lineno], parsed.entries[u.lineno]) for t in mine for u in theirs)


def _mapped(change: Change, later: Sequence[Change], path: str, now: str) -> _Working | se.Refusal:
    """Step 1: each span carried through the later changes; a later change that touches one is named. Put-backs on
    one place whose order the request cannot tell are held to ADR-0074 (`_order_safe`), else `order_unknown`."""
    spans: list[_Span] = [
        (at, at + len(s.new), s.new, s.old, at, 0) for s, at in with_at(change.files[path].splices)
    ]  # in record order
    named: list[str] = []
    for c in later:
        moved: list[_Span] = []
        for a, b, expect, put, tail, blocks in spans:
            a2, b2, hit = _carried(a, b, c.files[path].splices)
            if hit and c.change_id not in named:
                named.append(c.change_id)
            moved.append((a2, b2, expect, put, *_tied(a, b, tail, blocks, c.files[path].splices, a2)))
        spans = moved
    if named:
        return se.Refusal(se.Reason.TOUCHED_LATER, path, TOUCHED, later=tuple(named))
    working = _Working(now)
    for a, b, expect, _, _, _ in spans:
        if not 0 <= a <= b <= len(now) or now[a:b] != expect:
            return _bad(NOT_MATCHING, path)
    for a, _, _, put, tail, blocks in spans:
        if tail > a and not _order_safe(path, now, a, tail, put, blocks):
            return se.Refusal(se.Reason.ORDER_UNKNOWN, path, ORDER)
    # Right to left; spans on one place in reverse record order, so each put-back lands before the later ones' (V1).
    for _, (a, b, _, put, _, _) in sorted(enumerate(spans), key=lambda k: (k[1][0], k[0]), reverse=True):
        working.splice(a, b, put)
    return working


# ---- the producer ---------------------------------------------------------------------------------------------------


def _chain(change: Change, later: Sequence[Change], path: str, sha_now: str) -> se.Refusal | None:
    """The hashes chain from the change to the file now (the module's docstring): each `post_sha` is the next
    record's `pre_sha`, the last one the file's hash now. Any break is an outside edit to the user (verifier V2-1)."""
    ends = [change.files[path].post_sha, *(h for c in later for h in (c.files[path].pre_sha, c.files[path].post_sha))]
    ends.append(sha_now)
    if any(post != pre for post, pre in zip(ends[::2], ends[1::2], strict=True)):
        return se.Refusal(se.Reason.CHANGED_OUTSIDE, path, OUTSIDE)
    return None


def _plan_file(
    snapshot: se.Snapshot, path: str, working: _Working
) -> tuple[list[se.Restore], list[sd.Removal], list[sd.Insertion]] | se.Refusal:
    pieces = working.pieces()
    edits: list[se.Restore] = []
    removes: dict[int, sd.Removal] = {}
    parsed = snapshot.parsed(path)
    if isinstance(parsed, se.Refusal):
        return parsed
    for start, end, new in pieces:
        targets = se.touched(snapshot, path, start, end)
        if isinstance(targets, se.Refusal):
            return targets
        edits.append(se.Restore(path, snapshot.hashes[path], start, end, working.now[start:end], new, targets))
        for t in targets:
            removes.setdefault(t.lineno, sd.Removal(t, entry_keys.entry_key(parsed.entries[t.lineno])))
    inserts: dict[int, sd.Insertion] = {}
    if any(new for _, _, new in pieces):
        after = se.Snapshot({path: working.text().encode("utf-8")})
        later = after.parsed(path)
        if isinstance(later, se.Refusal):
            return later
        shift = 0
        for start, end, new in pieces:
            if new:
                found = se.touched(after, path, start + shift, start + shift + len(new))
                if isinstance(found, se.Refusal):
                    return found
                for t in found:
                    inserts.setdefault(t.lineno, sd.Insertion(path, entry_keys.entry_key(later.entries[t.lineno])))
            shift += len(new) - (end - start)
    return edits, list(removes.values()), list(inserts.values())


def produce(snapshot: se.Snapshot, request: Mapping[str, object], root: str) -> sd.Produced | se.Refusal:
    """The plan and the intended change of the undo (the module's docstring); `root` is not read (an undo puts text
    back where it was, never routed)."""
    del root
    r = request_of(request)
    if isinstance(r, se.Refusal):
        return r
    chains: dict[str, list[Change]] = {}
    for path in r.change.files:
        if path not in snapshot.files:
            return se.Refusal(se.Reason.MISSING_FILE, path, "the file is not in the ledger now")
        text = snapshot.text(path)
        if isinstance(text, se.Refusal):
            return text
        later = [c for c in r.later if path in c.files]
        broken = _chain(r.change, later, path, snapshot.hashes[path])
        if broken is not None:
            return broken
        chains[path] = later
    named: set[str] = set()
    working: dict[str, _Working] = {}
    for path, later in chains.items():
        text = snapshot.text(path)
        assert not isinstance(text, se.Refusal)  # noqa: S101 (read above)
        done = _mapped(r.change, later, path, text.text)
        if isinstance(done, se.Refusal) and done.reason == se.Reason.TOUCHED_LATER:
            named |= set(done.later)
            continue
        if isinstance(done, se.Refusal):
            return done
        working[path] = done
    if named:
        first = next(path for path in chains if path not in working)
        order = tuple(c.change_id for c in r.later if c.change_id in named)
        return se.Refusal(se.Reason.TOUCHED_LATER, first, TOUCHED, later=order)
    edits: list[se.Edit] = []
    removes: list[sd.Removal] = []
    inserts: list[sd.Insertion] = []
    changed: list[str] = []
    for path, done in working.items():
        planned = _plan_file(snapshot, path, done)
        if isinstance(planned, se.Refusal):
            return planned
        file_edits, file_removes, file_inserts = planned
        if file_edits:
            changed.append(path)
        edits += file_edits
        removes += file_removes
        inserts += file_inserts
    if not edits:
        return _bad("the undo changes no byte")
    plan = se.EditPlan.of(snapshot, changed, edits)
    return sd.Produced(plan, sd.IntendedChange(inserts=tuple(inserts), removes=tuple(removes)))
