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
is not the splice's own, an `old` or `new` text no UTF-8 file can hold: a lone surrogate, which JSON's escape carries;
S0297, BL-0490) is refused `bad_request`, nothing planned. A lone surrogate is a request fault, never `changed_outside`:
it is told from the record alone, and the sidecar's trail reads such a record as damaged, so it never sends one.

**Per file** of the change (each must be in the ledger now, else `file_missing`): the hashes must chain from the
change to the file now: the change's `post_sha` is the first later record's `pre_sha`, each later record's
`post_sha` the next one's `pre_sha`, and the last `post_sha` (the change's, with none later) the file's hash now;
any break is an edit made outside Finzytrack since, refused `changed_outside` (W2c's text: "This file was changed
outside Finzytrack since. Undo it by hand."). Later records out of order, or one left out, break the chain the same
way: the records cannot tell them from an outside edit, and a request the sidecar built wrong is W2c's fault, for
W2c's tests (verifier V2-1, S0262 round 2). **The chain walked back** (S0281 round 1, red team RT-F1): the forward
chain holds only the hashes after each record, so a record whose `old` texts are wrong (damaged or hand-edited, of the
right shape) would put back text that never stood there. So, once the undo is planned for a file, the text now with
each later record's splices undone, newest first, then the change's own, must hash to each record's `pre_sha` in turn
(`_rewound`); else `changed_outside`. A later change and its undo left out together cancel in the bytes and need no
step. Stated limit (S0281 round 2, verifier F2; S0297 D3): this catches a record whose `old` text is wrong only while
its `pre_sha` is still the one the save wrote; a record edited with its `pre_sha` recomputed to match passes. The trail
is the app's own machine-local record, so this guards against damage (which cannot recompute a SHA-256), not against a
deliberate edit of it (whoever can write the trail can write the ledger, and the preview shows what the undo removes and
adds). The change's own `pre_sha` cannot be checked against the previous record's `post_sha` either: the file may
rightly have been edited outside Finzytrack between the two changes, and that undo must still be planned
(`backend/tests/changes/test_propose_undo_real_engine.py::test_s0297_d3_…`).
Each span the change wrote (`at` to `at + len(new)` of its new text) is then carried forward through the later
changes' splices by their length changes (a splice ending at or before the span shifts it, except a later insert at
the very place an empty span stands, which goes after it; one starting at or after its end does not) and must then
hold exactly the recorded `new` text, else `bad_request` (the records do not match the file). **A later change that
touches a span refuses the plan** `touched_later`, naming every such change (`Refusal.later`, in the trail's order;
each span grows over the later splices that touch it as it is carried forward, so a change that touched the text
another later change wrote over the span is named too). Example: change C added a dinner at the end; D renamed its
`Expenses:Food`: undoing C names D; undo D first, then C (D and its undo cancel, so the sidecar may leave both out).
Spans that land on one place (two adjacent deletes, or deletes a later delete brought together) get their texts back
in the change's recorded order. **A tie is refused, every one** (ADR-0074 as amended, owner, 2026-12-08: "Refuse
every tie (Cheapest, Recommended)"; red team RT2-1, S0262 round 2; verifier V3-1, round 3): a deleted text whose place
a later change wrote text at (an insert at that very place, or a replaced range that starts or ends there: `_tied`)
cannot be placed for certain. That text may be an undo's put-back of text that stood on either side, which only
records before the change tell (file "X Y Z" and file "Y X Z", change 1 deleting X, change 2 Y, undo 1, then undo 2,
give byte-identical requests), or an addition that never stood beside it. So the undo is refused `order_unknown`
(W2c's text: "Finzytrack cannot tell the order these entries stood in. Undo it by hand."), whatever the entries.
A later delete at the place writes no text and keeps the order known; a text the change added or replaced stands in
its own text, so a later change at its ends has a known side. Every planned undo is therefore the bytes exactly.
Example: the lunch, the file's last entry, deleted, then a dinner added at the end: undoing the delete is refused;
undo the dinner first, then the delete. **A part of an entry** (verifier V3-3, red team RT3-2, round 3): a span whose
text now, or whose put-back in the result, does not begin and end at entry boundaries (a posting line, a token; read
by Beancount's parser) goes back exactly only into its own entry as it stood, so every later change that wrote within
the entries it reaches, either end included, is named `touched_later` (`_own_entry`). Example: C deleted a posting
line of W, D deleted W's other lines; undoing C would put the line into the entry before W: D is named. Since the
hashes must chain, an inverse whose removed text is already gone, or whose put-back text is already there, through a
change the trail cannot see (set aside as damaged), is refused (BL-0451's must-not-pass; S0261 RT-4).

**The plan**: per file, the result as `source_edit.Restore` edits over the text now, one per changed run (never two
touching), each with the entries its range touches (`source_edit.touched`); the intended change removes exactly those
entries (by their keys in the text now) and inserts the entries of the new text the put-back text touches (by their
keys in the new text, parsed as that file). The contract then holds the result to it like any plan (ADR-0008 steps
1-3): every untouched entry identical and in order, every byte outside the ranges identical, new errors listed. Bytes
it protects: the files of the undone change only.

**Stated limits:** `touched_later` may name a change that touched only text another named change wrote over the
span, and names the changes that touched a part of an entry's own entry only once none touched the span itself; a
change whose splices put back what was there leaves its file out of the plan, and an undo that would change no byte is
refused `bad_request`; later records sent out of order or with one left out are refused `changed_outside`, as an
outside edit (the records cannot tell the two apart). Refused where a placement might have been right (refuse first):
every tie, two identical put-backs and a later addition at a deleted text's place included (the most common: a
file's last entry deleted, then an addition at the end; undo the addition first), and a later replace that only ends
or starts at the place; a part of an entry whose entry a later change touched anywhere, at its first or last
character included. A later change and its undo that are not next to each other in the chain are both named
`touched_later` when the first touched a span, a dead end (BL-0467). Allowing a tie where Beancount's results of the
whole ledger are equal in both orders is BL-0468, only if tie refusals show up in real use. Two everyday flows meet
a tie too (verifier V4-2, round 4): the file's last entry deleted, an entry added (at the end), then the delete undone;
and an entry deleted, the entry right beside it edited in a file without blank lines between entries, then the delete
undone. Undoing newest first works in both. **A part of an entry where no entry is read** (verifier V4-1, red team
RT4-1, round 4; BL-0471): when a posting line goes back where Beancount reads no entry before it (after a note
Beancount drops when a posting line follows it, a pushtag, a column-0 comment, the file's start), or where Fava's span
of the entry before stops short of it (a narration over two lines), or into a file without a final newline,
`_own_entry` finds no entry and names no change; the contract then refuses the plan (`parse_error`,
`not_intended_change`) and nothing is written, but the user is not told `touched_later` (what to undo first).
**A precondition of the tie rule** (verifier V4-4, round 4; its check is BL-0471): every recorded splice is the
producer's whole edit range: a `Replace` is the entry's whole span, a move is a `Delete` plus an `Insert`; never a
narrowed minimal diff, never a delete and an addition elsewhere joined in one `Replace`. A narrowed splice may stop
short of a deleted text's place, and the undo would then be planned in an order the records cannot tell. Today's
producers record each edit's own range (`source_edit.apply_edits`). **The text goes back as it was** (red team RT4-2,
round 4; owner, 2026-12-08, in session: "Exact text + visible error (Cheapest, Recommended)"; ADR-0074): C deletes a
transaction on `Expenses:Food`, a later change renames `Expenses:Food` to `Expenses:Meals`; undoing C puts back
exactly the deleted text, on the old name (as `git revert` would), and the preview lists the new error (an unknown
account) as advice before the user applies it; the user fixes the account by hand, or undoes the rename first.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final, cast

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
ORDER: Final = "where these entries go among text written at their place since cannot be told"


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


def _utf8(text: str) -> bool:
    """`text` is one a UTF-8 file can hold: no lone surrogate, which JSON's escape can carry (S0297, BL-0490)."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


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
        if not (_utf8(old) and _utf8(new)):
            return _bad("a splice's texts are UTF-8 text (no lone surrogate)")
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


type _Span = tuple[int, int, str, str, bool]  # a, b, the recorded new text, the text put back, tied


def _tied(a: int, b: int, splices: Sequence[Splice]) -> bool:
    """A deleted text's place (the empty span `a` to `b`, `a == b`) is tied by a later splice that writes text
    anywhere in that place's closed range: an insert at it, or a replaced range that starts or ends at it. That text
    may be an undo's put-back of text that stood on either side of the deleted one, or an addition that never stood
    beside it, and the request cannot tell which (ADR-0074 as amended in S0262 fix round 4: every tie is refused).
    A later delete at the place writes no text, so the order stays known (`_before`); a text the change added or
    replaced stands in its own new text, so a later splice at its ends has a known side."""
    return a == b and any(s.new and s.start <= a <= s.end for s in splices)


def _back(a: int, b: int, splices: Sequence[Splice]) -> tuple[int, int, bool]:
    """The range `a` to `b` of a change's new text taken back into its old text, grown over every splice whose new
    text touches it, at either end included (closed); whether one did."""
    placed = with_at(splices)
    touching = [(s, at) for s, at in placed if at <= b and at + len(s.new) >= a]
    before = sum(_delta(s) for s, at in placed if at + len(s.new) < a)
    a2, b2 = a - before, b - before - sum(_delta(s) for s, _ in touching)
    if touching:
        a2, b2 = min(a2, *(s.start for s, _ in touching)), max(b2, *(s.end for s, _ in touching))
    return a2, b2, bool(touching)


def _mapped(change: Change, later: Sequence[Change], path: str, now: str) -> tuple[_Working, list[_Span]] | se.Refusal:
    """Step 1: each span carried through the later changes; a later change that touches one is named. A deleted
    text's place a later change wrote text at is tied (`_tied`). The text now with every span undone, and the spans."""
    spans: list[_Span] = [(at, at + len(s.new), s.new, s.old, False) for s, at in with_at(change.files[path].splices)]
    named: list[str] = []
    for c in later:
        moved: list[_Span] = []
        splices = c.files[path].splices
        for a, b, expect, put, tied in spans:
            a2, b2, hit = _carried(a, b, splices)
            if hit and c.change_id not in named:
                named.append(c.change_id)
            moved.append((a2, b2, expect, put, tied or _tied(a, b, splices)))
        spans = moved
    if named:
        return se.Refusal(se.Reason.TOUCHED_LATER, path, TOUCHED, later=tuple(named))
    working = _Working(now)
    for a, b, expect, _, _ in spans:
        if not 0 <= a <= b <= len(now) or now[a:b] != expect:
            return _bad(NOT_MATCHING, path)
    # Right to left; spans on one place in reverse record order, so each put-back lands before the later ones' (V1).
    for _, (a, b, _, put, _) in sorted(enumerate(spans), key=lambda k: (k[1][0], k[0]), reverse=True):
        working.splice(a, b, put)
    return working, spans


def _reach(found: Sequence[tuple[se.Target, int, int]], a: int, b: int) -> tuple[int, int]:
    """The range `a` to `b` grown over the content of every entry it touches (`source_edit.touches`): itself when it
    begins and ends at entry boundaries (it holds whole entries, or none, and no entry reaches into it)."""
    hit = [(x, y) for _, x, y in found if se.touches((x, y), a, b)]
    return min([a, *(x for x, _ in hit)]), max([b, *(y for _, y in hit)])


def _own_entry(
    snapshot: se.Snapshot, after: se.Snapshot, path: str, spans: Sequence[_Span], later: Sequence[Change]
) -> se.Refusal | None:
    """Step 2: a span that is part of an entry (verifier V3-3, red team RT3-2: a posting line, a token) goes back
    exactly only into its own entry as it stood. Such a span is one whose text now, or whose put-back in the result
    (`after`), does not begin and end at entry boundaries (`_reach`, read by Beancount's parser, INV-02); the entries
    it reaches, on either side, are its own, and every later change that wrote within their range, at either end
    included, is named `touched_later` (undo it first). Example: C deleted a posting line from W, D then deleted W's
    other lines; undoing C would put the posting line into the entry before: D is named. With no later change,
    nothing can have moved an entry: nothing to read."""
    if not later:
        return None
    now_found = se.contents(snapshot, path)
    after_found = se.contents(after, path)
    if isinstance(now_found, se.Refusal):
        return now_found
    if isinstance(after_found, se.Refusal):
        return after_found
    order = sorted(range(len(spans)), key=lambda i: (spans[i][0], i))  # the result's order of the spans
    places: dict[int, int] = {}
    off = 0
    for i in order:
        a, b, _, put, _ = spans[i]
        places[i] = a + off
        off += len(put) - (b - a)

    def to_now(q: int, end: bool) -> int:
        """A place of the result in the text now; inside a put-back, its span's start (or end)."""
        shift = 0
        for i in order:
            a, b, _, put, _ = spans[i]
            if q < places[i]:
                return q - shift
            if q <= places[i] + len(put):
                return b if end else a
            shift += len(put) - (b - a)
        return q - shift

    named: set[str] = set()
    for i, (a, b, _, put, _) in enumerate(spans):
        x, y = _reach(now_found, a, b)
        rx, ry = _reach(after_found, places[i], places[i] + len(put))
        r0, r1 = min(x, to_now(rx, end=False)), max(y, to_now(ry, end=True))
        if (r0, r1) == (a, b):
            continue
        for c in reversed(later):
            r0, r1, hit = _back(r0, r1, c.files[path].splices)
            if hit:
                named.add(c.change_id)
    if named:
        return se.Refusal(
            se.Reason.TOUCHED_LATER, path, TOUCHED, later=tuple(c.change_id for c in later if c.change_id in named)
        )
    return None


def _undone(
    snapshot: se.Snapshot, path: str, change: Change, later: Sequence[Change]
) -> tuple[_Working, se.Snapshot, bool] | se.Refusal:
    """Steps 1 and 2 for one file whose records chain: the text now with the change undone (`_mapped`), that text
    as a snapshot, and whether a put-back is tied; or `touched_later` naming what to undo first (`_mapped`,
    `_own_entry`)."""
    text = snapshot.text(path)
    if isinstance(text, se.Refusal):
        return text
    done = _mapped(change, later, path, text.text)
    if isinstance(done, se.Refusal):
        return done
    result, spans = done
    after = se.Snapshot({path: result.text().encode("utf-8")})
    own = _own_entry(snapshot, after, path, spans, later)
    if own is not None:
        return own
    return result, after, any(tied for *_, tied in spans)


# ---- the producer ---------------------------------------------------------------------------------------------------


def _chain(change: Change, later: Sequence[Change], path: str, sha_now: str) -> se.Refusal | None:
    """The hashes chain from the change to the file now (the module's docstring): each `post_sha` is the next
    record's `pre_sha`, the last one the file's hash now. Any break is an outside edit to the user (verifier V2-1)."""
    ends = [change.files[path].post_sha, *(h for c in later for h in (c.files[path].pre_sha, c.files[path].post_sha))]
    ends.append(sha_now)
    if any(post != pre for post, pre in zip(ends[::2], ends[1::2], strict=True)):
        return se.Refusal(se.Reason.CHANGED_OUTSIDE, path, OUTSIDE)
    return None


def _unapplied(text: str, splices: Sequence[Splice]) -> str | None:
    """A change's old text from its new text: each splice's new text, at its own place (`at`), replaced by its old
    text, right to left; None when a splice's new text does not stand there."""
    for s, at in reversed(with_at(splices)):
        if text[at : at + len(s.new)] != s.new:
            return None
        text = text[:at] + s.old + text[at + len(s.new) :]
    return text


def _rewound(change: Change, later: Sequence[Change], path: str, now: str) -> se.Refusal | None:
    """The chain walked back (S0281 red team RT-F1): from the text now, each later record's splices undone, newest
    first, then the change's own; each result must hash to that record's `pre_sha`. `_chain` holds only the hashes
    after each record, so a record whose `old` texts are not what the file held (a damaged or hand-edited record of
    the right shape) would otherwise put back text that never stood there, and the undo would read "undone". A break
    is refused `changed_outside`, as the forward chain's: the records no longer tell the file's past. It catches a
    wrong `old` only while the record's `pre_sha` is the one the save wrote (the module's stated limit). A later change
    and its undo left out together (`undo_request`) cancel in the bytes, so the walk needs neither."""
    text = now
    for c in [*reversed(later), change]:
        f = c.files[path]
        back = _unapplied(text, f.splices)
        if back is None or hashlib.sha256(back.encode("utf-8")).hexdigest() != f.pre_sha:
            return se.Refusal(se.Reason.CHANGED_OUTSIDE, path, OUTSIDE)
        text = back
    return None


def _plan_file(
    snapshot: se.Snapshot, after: se.Snapshot, path: str, working: _Working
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
    tie: str | None = None
    working: dict[str, tuple[_Working, se.Snapshot]] = {}
    for path, later in chains.items():
        done = _undone(snapshot, path, r.change, later)
        if isinstance(done, se.Refusal) and done.reason == se.Reason.TOUCHED_LATER:
            named |= set(done.later)
            continue
        if isinstance(done, se.Refusal):
            return done
        text = snapshot.text(path)
        if isinstance(text, se.Refusal):
            return text
        rewound = _rewound(r.change, later, path, text.text)
        if rewound is not None:
            return rewound
        result, after, tied = done
        if tied:
            tie = tie or path
        working[path] = (result, after)
    if named:
        first = next(path for path in chains if path not in working)
        order = tuple(c.change_id for c in r.later if c.change_id in named)
        return se.Refusal(se.Reason.TOUCHED_LATER, first, TOUCHED, later=order)
    if tie is not None:  # after `touched_later`, which says what to undo first
        return se.Refusal(se.Reason.ORDER_UNKNOWN, tie, ORDER)
    edits: list[se.Edit] = []
    removes: list[sd.Removal] = []
    inserts: list[sd.Insertion] = []
    changed: list[str] = []
    for path, (done, after) in working.items():
        planned = _plan_file(snapshot, after, path, done)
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
