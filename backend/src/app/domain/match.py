"""The import matcher (A-import B.2 "The import key" and "Matching", slice I5; ADR-0026, ADR-0027 and its amendments,
ADR-0028; ADR-0077: a domain calculation, placed here by BL-0639 A-8). Pure: it takes plain values and decides which
statement line is which ledger posting or earlier line; reading the mirror and the session is the caller's. Import
calls it in `import` mode, Reconcile (A-accounts B.3) and Investments in `reconcile` mode, with Import's thresholds.

**The keys** (ADR-0026: `import-key` on the anchor posting, a space-separated set of elements `v<N>:<kind>:<ref>`;
T19, frozen; every form below is a `v1` and a change to one is a `v2`, read beside it forever, INV-21):
- `v1:ofx:<FITID>` for a line whose file states the bank's id; a reference outside `[A-Za-z0-9._/-]` (or empty) is
  written as the first 32 hex digits of SHA-256 over its UTF-8 bytes (`ref_element`; the same rule for the bank
  payment references `upi`, `imps`, `neft`, `rrn`);
- `v1:h:<16 hex>` for any other line: the first 16 hex digits of SHA-256 over the UTF-8 bytes of
  `v1|<date ISO>|<amount>|<currency>|<description>|<ordinal>`, where the amount is the anchor amount in the ledger's
  sign as plain digits with no exponent and no trailing zeros (`-12.5`, `2400`, `0`), the description the payee as read
  (the narration when the line's reader maps no payee) NFKC-normalised, then casefolded, then each run of whitespace
  one space, trimmed; the ordinal counts the earlier rows of the same source with the same four values, from 0. No
  account and no other column goes in (L4.M8), so two rules that differ only in other columns give the same keys.
- the first element of a line is the one unique to it (`ofx` or `h`); a bank reference read from the line follows it,
  never first (ADR-0026 amendment of 2026-12-17, item 3). A FITID a file gives to more than one line (a bank that
  reuses ids) is written `~dup2` on its second line, `~dup3` on its third, in the file's order (ADR-0026's suffix,
  numbered by the file alone, so a second download of the file gives the same keys; S1510 fix round 1, V-1).
Elements are compared as written, `~dup<n>` included (`h:X~dup2` is not `h:X`); a ledger value is read as a set
(`elements`). The legacy exact keys (INV-21) are read as elements of their kind: a transaction's `ofx_id`, and its
`external_id` with an `external_id_type` of `OFX`, `UPI`, `IMPS`, `NEFT` or `RRN` (any case; `legacy_elements`). The
legacy `content_hash` is never read (backlog I5).

**The rules** (`match`), for a line against a candidate in the same currency:
1. **Exact** when they share an element of a kind other than a bank reference (`ofx`, `h`, `email`, `brk`, `cas`, …)
   **and the same amount** (sign included), dated within the wide window (`WIDE_WINDOW_DAYS`, 30 days either side: a
   bank may send a line again weeks later; T20). The same element with another amount is a possible duplicate
   (reconcile mode: a pair to check), never exact: a bank may reuse an id (owner, 2026-12-26: "Same amount, else
   review (Rec.)"; v0.3's rule, `duplicate_detector.check_external_id_match`).
2. **A bank reference alone** (they share only `upi`, `imps`, `neft` or `rrn` elements): exact only with the same
   amount (sign included) and dates within the narrow window (`Thresholds.window_days`); otherwise, inside the wide
   window, a possible duplicate (reconcile mode: a pair to check). A reversal (the same reference, the other sign) is
   never exact (ADR-0027 amendment of 2026-12-17).
3. **Transfer counterpart** (T11; ledger candidates only): a posting that carries no element of its own, whose
   transaction's other leg carries another account's key, with the same amount, within the narrow window.
4. **Possible duplicate**: the same amount within the narrow window, unless both carry an element of one kind that
   tells lines apart (`ofx` or a bank reference) and no such id of one is the other's (an id and its `~dup<n>` are one
   id here): two lines with different OFX ids are two lines.
5. **One to one** (ADR-0028: "two identical payments on nearby dates would both match one entry"): a rank-maximal
   matching (`_assign`): the most exact pairs, then among those the most transfer pairs, then the most pairs in all;
   within a tier the closest dates, then the most alike payees, then the line's order, then the candidate's, so no
   line is left unmarked because another took the candidate it needed (S1510 fix round 1, V-2).
6. **Within the import** (T1; import mode, `files` given): the lines of all the import's files of one account are
   matched together. First a line and an earlier file's line with the same key and amount (rule 1, or 2): "already in
   this import" (`against: session`), whatever their dates; then the rest against the ledger (rules 1-5, one
   assignment over every file's lines, so a later file's closer line takes a posting from an earlier file's: V-3);
   then the lines still unmatched against the earlier files' lines by rules 1, 2 and 4 (a possible duplicate). Two
   lines of one file are never compared, and a line is compared only with earlier files' lines, so no two lines are
   ever "in this import" as each other. The direct transfer's other half within one import (a line whose account is
   another line's category) is decided by `transfer_halves`.
7. **Crowds** (S1510 fix round 1, V-4): a line is compared with at most `MAX_PAIRS` candidates in each list it reads
   (its keys' and its amount's), the nearest by date. A line that had more and ends unmatched is a possible duplicate
   (reconcile mode: a pair to check) of its best candidate, which another line may hold too (`Found.crowded`): never
   silently new.

**Payee likeness** (`likeness`): v0.3's measure (inventory 8.3), the best of four `rapidfuzz` scores (`ratio`,
`partial_ratio`, `token_sort_ratio`, `token_set_ratio`) on the first `LIKENESS_CHARS` characters of the two texts in
lower case, as a whole percent rounded down; 0 when either is empty. In `import` mode it only ranks, and is computed
only for pairs whose order it decides and for the answer; in `reconcile` mode a possible pair counts only when it is
at least `Thresholds.payee_alike` (JA-16, JB-18: "Probably the same line").

**Mode** (JA-16, JB-18, JA-5): `import` answers `exact`, `possible` and `transfer_counterpart`; `reconcile` answers
`matched` (an exact pair or a transfer counterpart), `probable` (a possible pair whose payees are alike) and
`pair_to_check` (a reference alone, or a shared id with another amount, that fails the amount or the dates), drops a
possible pair whose payees are not alike before the assignment, so it takes no candidate (Reconcile's leftover pass
looks at it), and ignores `files`.

**Cost:** the candidates are indexed by `(currency, id without its ~dup)` and by `(currency, amount, the kinds that
tell lines apart)`, each in date order (then file order); each line reads its nearest `MAX_PAIRS` per list by
bisection (with `files`, date by date when a list holds more), so the pairs are at most `MAX_PAIRS` times the lines
times the lists a line reads, and the assignment is Hopcroft-Karp on them, three times. `stopped` is asked every
`STOP_EVERY` comparisons and steps; when it answers True the call raises `Stopped`, deciding nothing.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from bisect import bisect_left
from collections import Counter, deque
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final, Literal

from rapidfuzz import fuzz

from app.domain.money import exact_context, plain

__all__ = [
    "DISTINCT_KINDS",
    "LIKENESS_CHARS",
    "MAX_PAIRS",
    "PAYEE_ALIKE",
    "REFERENCE_KINDS",
    "STOP_EVERY",
    "WIDE_WINDOW_DAYS",
    "WINDOW_DAYS",
    "Basis",
    "Candidate",
    "Found",
    "Item",
    "Kind",
    "Mode",
    "Stopped",
    "Thresholds",
    "amount_text",
    "description_text",
    "element_kind",
    "elements",
    "h_element",
    "legacy_elements",
    "likeness",
    "line_keys",
    "match",
    "ref_element",
    "transfer_halves",
]

WIDE_WINDOW_DAYS: Final = 30
"""Days either side of a line within which an exact match by key is looked for (T20: a matching window)."""
WINDOW_DAYS: Final = 3
"""The narrow window's default (`match_window_days`): days either side for a possible duplicate."""
PAYEE_ALIKE: Final = 80
"""The default "alike" threshold (`payee_alike`), percent: v0.3's fuzzy duplicate threshold (inventory 8.3)."""
REFERENCE_KINDS: Final = frozenset({"upi", "imps", "neft", "rrn"})
"""The bank payment references: shared alone, they make an exact match only with the amount and the dates (rule 2)."""
DISTINCT_KINDS: Final = frozenset({"ofx", "upi", "imps", "neft", "rrn"})
"""Kinds whose differing values tell two lines apart (rule 4): `ofx` and the bank references."""
STOP_EVERY: Final = 1024
MAX_PAIRS: Final = 16
"""The most candidates a line is compared with in each list it reads (rule 7): the nearest by date."""
LIKENESS_CHARS: Final = 64
"""How many characters of each payee the likeness reads (its cost grows with their product)."""

_REF: Final = re.compile(r"[A-Za-z0-9._/-]+")
_ELEMENT: Final = re.compile(r"v[0-9]+:([^:]+):")
_LEGACY_KINDS: Final = frozenset({"ofx", "upi", "imps", "neft", "rrn"})

type Mode = Literal["import", "reconcile"]
type Kind = Literal["exact", "possible", "transfer_counterpart", "matched", "probable", "pair_to_check"]
type Basis = Literal["key", "legacy", "reference", "amount", "transfer"]
"""Why a pair was found: a shared key element, a shared legacy key, a bank reference alone, the amount and the dates,
or the transfer rule (rule 3)."""


class Stopped(Exception):
    """`stopped` answered True: nothing was decided."""


@dataclass(frozen=True, slots=True)
class Thresholds:
    """The rule keys `match_window_days` and `payee_alike` (A-import B.2, JA-16, JB-18), with their defaults."""

    window_days: int = WINDOW_DAYS
    payee_alike: int = PAYEE_ALIKE

    def __post_init__(self) -> None:
        if not 0 <= self.window_days <= WIDE_WINDOW_DAYS:
            msg = f"window_days must be from 0 to {WIDE_WINDOW_DAYS}"
            raise ValueError(msg)
        if not 0 <= self.payee_alike <= 100:
            msg = "payee_alike must be from 0 to 100"
            raise ValueError(msg)


# --- the keys --------------------------------------------------------------------------------------------------------


def amount_text(amount: Decimal) -> str:
    """The amount as the `h:` hash takes it: plain digits, no exponent, no trailing zeros, `0` for any zero; every
    digit kept, whatever the thread's context (`exact_context`)."""
    if amount.is_zero():
        return "0"
    return plain(amount.normalize(exact_context()))


def description_text(text: str) -> str:
    """The description as the `h:` hash takes it: NFKC, then casefold, then each whitespace run one space, trimmed."""
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def h_element(day: date, amount: Decimal, currency: str, description: str, ordinal: int) -> str:
    """`v1:h:<16 hex>` (the module's docstring; T19, frozen by `tests/domain/test_match_keys.py`)."""
    text = f"v1|{day.isoformat()}|{amount_text(amount)}|{currency}|{description_text(description)}|{ordinal}"
    return "v1:h:" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def ref_element(kind: str, ref: str) -> str:
    """`v1:<kind>:<ref>`, the reference as read when every character is in `[A-Za-z0-9._/-]`, else the first 32 hex
    digits of SHA-256 over its UTF-8 bytes (ADR-0026: "refs outside [A-Za-z0-9._/-] are hashed")."""
    if _REF.fullmatch(ref):
        return f"v1:{kind}:{ref}"
    return f"v1:{kind}:" + hashlib.sha256(ref.encode("utf-8", "surrogatepass")).hexdigest()[:32]


@dataclass(frozen=True, slots=True)
class KeyRow:
    """What a line's keys are made from: its date, anchor amount (ledger sign), currency, description (payee, or
    narration when the reader maps no payee), the bank's id (`ofx`) and the bank references read from the line."""

    day: date
    amount: Decimal
    currency: str
    description: str
    ofx: str | None = None
    references: tuple[tuple[str, str], ...] = ()


def line_keys(rows: Iterable[KeyRow]) -> list[tuple[str, ...]]:
    """Each row's elements, in the order `import.commit` writes them (the module's docstring), for the rows of one
    source in file order (the `h:` ordinal counts within it)."""
    seen: dict[tuple[date, str, str, str], int] = {}
    ids: dict[str, int] = {}
    out: list[tuple[str, ...]] = []
    for row in rows:
        if row.ofx:
            first = ref_element("ofx", row.ofx)
            n = ids[first] = ids.get(first, 0) + 1
            if n > 1:  # the bank used one id for two lines of this file: each line keeps its own (ADR-0026's suffix)
                first += f"~dup{n}"
        else:
            same = (row.day, amount_text(row.amount), row.currency, description_text(row.description))
            ordinal = seen.get(same, 0)
            seen[same] = ordinal + 1
            first = h_element(row.day, row.amount, row.currency, row.description, ordinal)
        out.append((first, *(ref_element(k, r) for k, r in row.references)))
    return out


def elements(value: object) -> frozenset[str]:
    """The elements of an `import-key` value as the ledger holds it: text split at whitespace; anything else none."""
    if not isinstance(value, str):
        return frozenset()
    return frozenset(value.split())


def element_kind(element: str) -> str | None:
    """An element's kind (`v1:ofx:F-1~dup2` → `ofx`), or None for text not of the form `v<N>:<kind>:<ref>`."""
    m = _ELEMENT.match(element)
    return None if m is None else m.group(1)


def legacy_elements(meta: Mapping[str, object]) -> tuple[str, ...]:
    """A transaction's legacy exact keys (INV-21) as elements: `ofx_id`, and `external_id` with its
    `external_id_type` when that names an OFX id or a bank reference (any case). Values that are not text are none."""
    out: list[str] = []
    ofx_id = meta.get("ofx_id")
    if isinstance(ofx_id, str) and ofx_id:
        out.append(ref_element("ofx", ofx_id))
    ext, kind = meta.get("external_id"), meta.get("external_id_type")
    if isinstance(ext, str) and ext and isinstance(kind, str) and kind.strip().casefold() in _LEGACY_KINDS:
        out.append(ref_element(kind.strip().casefold(), ext))
    return tuple(out)


def likeness(a: str, b: str) -> int:
    """How alike two payees are, a whole percent (the module's docstring)."""
    if not a or not b:
        return 0
    x, y = a.lower()[:LIKENESS_CHARS], b.lower()[:LIKENESS_CHARS]
    best = max(fuzz.ratio(x, y), fuzz.partial_ratio(x, y), fuzz.token_sort_ratio(x, y), fuzz.token_set_ratio(x, y))
    return int(best)


# --- the matcher -----------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Item:
    """A statement line, or an earlier line of the session: its date, amount (ledger sign), currency, payee for the
    likeness, and its key elements."""

    day: date
    amount: Decimal
    currency: str
    payee: str
    elements: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Candidate:
    """A ledger posting on the line's account: `elements` its own (its `import-key`, and the transaction's legacy keys
    when they are this account's), `legacy` those of them that came from legacy keys, `other_leg_keyed` when another
    leg of its transaction carries another account's key (rule 3)."""

    day: date
    amount: Decimal
    currency: str
    payee: str
    elements: frozenset[str]
    legacy: frozenset[str] = frozenset()
    other_leg_keyed: bool = False


@dataclass(frozen=True, slots=True)
class Found:
    """A line's match: `target` indexes the ledger candidates (`against: ledger`) or the lines (`against: session`).
    `crowded`: the line had more than `MAX_PAIRS` candidates and every one it was offered went to another line, so it
    is a possible duplicate of its best one, which another line may hold too (rule 7)."""

    kind: Kind
    against: Literal["ledger", "session"]
    target: int
    days_apart: int
    likeness: int
    basis: Basis
    crowded: bool = False


_EXACT, _TRANSFER, _POSSIBLE = 0, 1, 2
_FAR: Final = 1 << 62


@dataclass(slots=True)
class _Edge:
    line: int
    target: int
    tier: int  # _EXACT, _TRANSFER or _POSSIBLE (a possible pair, a probable one or a pair to check)
    kind: Kind
    basis: Basis
    days: int
    alike: int = -1  # computed only when it decides an order, or for the answer (`_Likeness`)


class _Steps:
    def __init__(self, stopped: Callable[[], bool] | None) -> None:
        self._stopped = stopped
        self._n = 0

    def tick(self) -> None:
        self._n += 1
        if self._stopped is not None and self._n % STOP_EVERY == 0 and self._stopped():
            raise Stopped


class _Likeness:
    """Each pair's likeness, computed once and only when asked."""

    def __init__(self, lines: Sequence[Item], targets: Sequence[Candidate]) -> None:
        self._lines = lines
        self._targets = targets

    def of(self, e: _Edge) -> int:
        if e.alike < 0:
            e.alike = likeness(self._lines[e.line].payee, self._targets[e.target].payee)
        return e.alike


def match(
    lines: Sequence[Item],
    ledger: Sequence[Candidate],
    *,
    files: Sequence[int] | None = None,
    thresholds: Thresholds = Thresholds(),  # noqa: B008 (frozen)
    mode: Mode = "import",
    stopped: Callable[[], bool] | None = None,
) -> list[Found | None]:
    """Each line's match, or None (the module's docstring). `files[i]` is the order of the file line i came from
    (import mode): lines of one file are never compared, and a line is compared only with earlier files' lines."""
    steps = _Steps(stopped)
    n = len(lines)
    found: list[Found | None] = [None] * n
    every = range(n)
    order = files if mode == "import" else None
    own = [_Side.of(x.elements) for x in lines]
    targets = [Candidate(x.day, x.amount, x.currency, x.payee, frozenset(x.elements)) for x in lines]
    crowded: set[int] = set()
    spare: dict[int, list[tuple[_Edge, Literal["ledger", "session"]]]] = {}
    taken: set[int] = set()  # earlier lines a twin took (one to one)
    pool = None if order is None else _Pool(targets, order)
    if pool is not None and order is not None:  # rule 6: an earlier file's twin first
        alike = _Likeness(lines, targets)
        edges = _edges(lines, own, every, pool, order, thresholds, mode, steps, crowded, ledger=False, amounts=False)
        for e in _assign([e for e in edges if e.tier == _EXACT], alike, steps):
            found[e.line] = _found(e, "session", alike)
            taken.add(e.target)
        _keep(spare, edges, "session")
    left = [i for i in every if found[i] is None]
    alike = _Likeness(lines, ledger)
    edges = _edges(lines, own, left, _Pool(ledger, None), None, thresholds, mode, steps, crowded, ledger=True)
    for e in _assign(edges, alike, steps):
        found[e.line] = _found(e, "ledger", alike)
    _keep(spare, edges, "ledger")
    if pool is not None and order is not None:  # rule 6: then the earlier files' lines by amount
        alike = _Likeness(lines, targets)
        left = [i for i in every if found[i] is None]
        edges = _edges(lines, own, left, pool, order, thresholds, mode, steps, crowded, ledger=False)
        for e in _assign([e for e in edges if e.tier != _EXACT and e.target not in taken], alike, steps):
            found[e.line] = _found(e, "session", alike)
        _keep(spare, edges, "session")
    for i in sorted(crowded):
        if found[i] is None and i in spare:
            found[i] = _fallback(spare[i], lines, ledger, targets, mode)
    return found


def _keep(
    spare: dict[int, list[tuple[_Edge, Literal["ledger", "session"]]]],
    edges: Iterable[_Edge],
    against: Literal["ledger", "session"],
) -> None:
    for e in edges:
        spare.setdefault(e.line, []).append((e, against))


def _found(e: _Edge, against: Literal["ledger", "session"], alike: _Likeness) -> Found:
    return Found(e.kind, against, e.target, e.days, alike.of(e), e.basis)


def _fallback(
    edges: list[tuple[_Edge, Literal["ledger", "session"]]],
    lines: Sequence[Item],
    ledger: Sequence[Candidate],
    targets: Sequence[Candidate],
    mode: Mode,
) -> Found:
    """A crowded line every candidate of which went to other lines (rule 7): a possible duplicate (reconcile: a pair
    to check) of its best candidate, the ledger's first."""

    def rank(pair: tuple[_Edge, Literal["ledger", "session"]]) -> tuple[int, int, int, int, int]:
        e, against = pair
        alike = _Likeness(lines, ledger if against == "ledger" else targets).of(e)
        return (against != "ledger", e.tier, e.days, -alike, e.target)

    e, against = min(edges, key=rank)
    kind: Kind = "pair_to_check" if mode == "reconcile" else "possible"
    return Found(kind, against, e.target, e.days, e.alike, e.basis, crowded=True)


# --- which pairs are compared: the indexes (cost: at most `MAX_PAIRS` candidates per line and list) ---------------


_DUP: Final = re.compile(r"~dup[0-9]+\Z")


def _base(element: str) -> str:
    """An element without its `~dup<n>` (an id and its kept duplicates are one id when telling lines apart)."""
    return _DUP.sub("", element)


@dataclass(frozen=True, slots=True)
class _Side:
    """What rule 4 reads of one side's elements: the kinds that tell lines apart, and those elements' bases."""

    kinds: frozenset[str]
    bases: frozenset[str]

    @staticmethod
    def of(values: Iterable[str]) -> _Side:
        kinds: set[str] = set()
        bases: set[str] = set()
        for v in values:
            k = element_kind(v)
            if k in DISTINCT_KINDS:
                kinds.add(k)
                bases.add(_base(v))
        return _Side(frozenset(kinds), frozenset(bases))

    def apart(self, other: _Side) -> bool:
        """Rule 4: both carry an id of one kind and no id of one is the other's."""
        return bool(self.kinds & other.kinds) and not (self.bases & other.bases)


class _List:
    """Candidates of one group in date order (then file order): `codes[k]` is `day * width + file`."""

    __slots__ = ("codes", "idx")

    def __init__(self) -> None:
        self.codes: list[int] = []
        self.idx: list[int] = []


class _Pool:
    """The candidates indexed for the pairs a line can make (rules 1-4): by `(currency, base)` of each element, and by
    `(currency, amount, kinds that tell lines apart)`. With `files`, each is ordered by date then file, so the
    candidates of the files before a line's are found by bisection, date by date."""

    def __init__(self, cands: Sequence[Candidate], files: Sequence[int] | None) -> None:
        self.cands = cands
        self.sides = [_Side.of(c.elements) for c in cands]
        self.width = 1 if files is None else max(files, default=0) + 2
        rows: list[tuple[int, int]] = []
        for j, c in enumerate(cands):
            rows.append((c.day.toordinal() * self.width + (0 if files is None else files[j]), j))
        rows.sort()
        self.by_base: dict[tuple[str, str], _List] = {}
        self.by_amount: dict[tuple[str, Decimal], dict[frozenset[str], _List]] = {}
        for code, j in rows:
            c = self.cands[j]
            for base in {_base(e) for e in c.elements}:
                _put(self.by_base.setdefault((c.currency, base), _List()), code, j)
            kinds = self.sides[j].kinds
            _put(self.by_amount.setdefault((c.currency, c.amount), {}).setdefault(kinds, _List()), code, j)


def _put(lst: _List, code: int, j: int) -> None:
    lst.codes.append(code)
    lst.idx.append(j)


def _nearest(lst: _List, at: int, days: int, width: int, before: int | None, out: list[tuple[int, int]]) -> int:
    """Up to `MAX_PAIRS` of the list's candidates nearest to day `at` within `days` either side (of files before
    `before`, when given), appended to `out` as `(days apart, index)`; answers how many there are in all."""
    lo = bisect_left(lst.codes, (at - days) * width)
    hi = bisect_left(lst.codes, (at + days + 1) * width)
    if before is None:
        if hi - lo > MAX_PAIRS:
            out.extend(_closest(lst, at, width, lo, hi))
        else:
            out.extend((_gap(lst.codes[k] // width, at), lst.idx[k]) for k in range(lo, hi))
        return hi - lo
    if hi - lo <= MAX_PAIRS:
        got = [(_gap(lst.codes[k] // width, at), lst.idx[k]) for k in range(lo, hi) if lst.codes[k] % width < before]
        out.extend(got)
        return len(got)
    total = 0
    room = MAX_PAIRS
    for apart in range(days + 1):  # date by date, nearest first: one date's files before `before` are one run
        for d in (at,) if apart == 0 else (at - apart, at + apart):
            first = bisect_left(lst.codes, d * width, lo, hi)
            last = bisect_left(lst.codes, d * width + before, first, hi)
            total += last - first
            take = min(last - first, room)
            out.extend((apart, lst.idx[k]) for k in range(first, first + take))
            room -= take
    return total


def _closest(lst: _List, at: int, width: int, lo: int, hi: int) -> list[tuple[int, int]]:
    """The `MAX_PAIRS` entries of `[lo, hi)` nearest to day `at` (two pointers from where `at` falls)."""
    mid = bisect_left(lst.codes, at * width, lo, hi)
    left, right = mid - 1, mid
    got: list[tuple[int, int]] = []
    while len(got) < MAX_PAIRS and (left >= lo or right < hi):
        dl = at - lst.codes[left] // width if left >= lo else _FAR
        dr = lst.codes[right] // width - at if right < hi else _FAR
        if dl <= dr:
            got.append((dl, lst.idx[left]))
            left -= 1
        else:
            got.append((dr, lst.idx[right]))
            right += 1
    return got


def _edges(
    lines: Sequence[Item],
    own: Sequence[_Side],
    which: Iterable[int],
    pool: _Pool,
    files: Sequence[int] | None,
    t: Thresholds,
    mode: Mode,
    steps: _Steps,
    crowded: set[int],
    *,
    ledger: bool,
    amounts: bool = True,
) -> list[_Edge]:
    """The pairs each line in `which` makes with the pool's candidates (rules 1-4), at most `MAX_PAIRS` per list it
    reads: the nearest by date. A line with more is `crowded`."""
    out: list[_Edge] = []
    for i in which:
        line = lines[i]
        at = line.day.toordinal()
        before = None if files is None else files[i]
        near: list[tuple[int, int]] = []
        over = False
        for base in {_base(e) for e in line.elements}:
            lst = pool.by_base.get((line.currency, base))
            if lst is not None:
                over |= _nearest(lst, at, WIDE_WINDOW_DAYS, pool.width, before, near) > MAX_PAIRS
        groups = pool.by_amount.get((line.currency, line.amount), {}) if amounts else {}
        same: list[tuple[int, int]] = []
        total = 0
        for kinds, lst in groups.items():
            if kinds & own[i].kinds:
                continue  # rule 4's candidates: different ids (or the same base, which `by_base` found)
            total += _nearest(lst, at, t.window_days, pool.width, before, same)
        if total > MAX_PAIRS:
            over = True
            same.sort()
            same = same[:MAX_PAIRS]
        if over:
            crowded.add(i)
        mine = frozenset(line.elements)
        for _apart_days, j in sorted(set(near) | set(same)):
            steps.tick()
            edge = _edge(i, line, mine, own[i], j, pool.cands[j], pool.sides[j], t, mode, ledger=ledger)
            if edge is not None:
                out.append(edge)
    return _unique(out)


def _unique(edges: list[_Edge]) -> list[_Edge]:
    seen: set[tuple[int, int]] = set()
    out: list[_Edge] = []
    for e in edges:
        if (e.line, e.target) not in seen:
            seen.add((e.line, e.target))
            out.append(e)
    return out


def _edge(
    i: int,
    line: Item,
    mine: frozenset[str],
    side: _Side,
    j: int,
    c: Candidate,
    cside: _Side,
    t: Thresholds,
    mode: Mode,
    *,
    ledger: bool,
) -> _Edge | None:
    days = _apart(line.day, c.day)
    near = days <= t.window_days
    same = c.amount == line.amount
    shared = mine & c.elements
    if shared:  # found within the wide window (`_edges`)
        strong = any(element_kind(e) not in REFERENCE_KINDS for e in shared)
        if strong:  # rule 1: the same id; "already in your ledger" only with the same amount (owner, 2026-12-26)
            basis: Basis = "legacy" if shared <= c.legacy else "key"
            if same:
                return _Edge(i, j, _EXACT, "matched" if mode == "reconcile" else "exact", basis, days)
            return _Edge(i, j, _POSSIBLE, "pair_to_check" if mode == "reconcile" else "possible", basis, days)
        if same and near:  # a bank reference alone (rule 2)
            return _Edge(i, j, _EXACT, "matched" if mode == "reconcile" else "exact", "reference", days)
        return _Edge(i, j, _POSSIBLE, "pair_to_check" if mode == "reconcile" else "possible", "reference", days)
    if not (same and near):
        return None
    if ledger and not c.elements and c.other_leg_keyed:  # rule 3
        return _Edge(i, j, _TRANSFER, "matched" if mode == "reconcile" else "transfer_counterpart", "transfer", days)
    if side.apart(cside):  # rule 4: two different ids are two lines
        return None
    if mode == "reconcile":
        alike = likeness(line.payee, c.payee)
        return _Edge(i, j, _POSSIBLE, "probable", "amount", days, alike) if alike >= t.payee_alike else None
    return _Edge(i, j, _POSSIBLE, "possible", "amount", days)


def _apart(a: date, b: date) -> int:
    """Whole days between two dates, either order."""
    return _gap(a.toordinal(), b.toordinal())


def _gap(a: int, b: int) -> int:
    """Days between two day numbers, either order."""
    return max(a, b) - min(a, b)


# --- one to one: a rank-maximal matching ----------------------------------------------------------------------------


def _ranked(edges: list[_Edge], alike: _Likeness) -> list[_Edge]:
    """The design's order (rule 5): the tier, the closest dates, the most alike payees, the line, the candidate. The
    likeness is computed only where it orders pairs that share a line or a candidate."""
    edges = sorted(edges, key=lambda e: (e.tier, e.days, e.line, e.target))
    out: list[_Edge] = []
    k = 0
    while k < len(edges):
        end = k
        while end < len(edges) and (edges[end].tier, edges[end].days) == (edges[k].tier, edges[k].days):
            end += 1
        run = edges[k:end]
        if len(run) > 1:
            lines = Counter(e.line for e in run)
            targets = Counter(e.target for e in run)
            for e in run:
                if lines[e.line] > 1 or targets[e.target] > 1:
                    alike.of(e)
            run.sort(key=lambda e: (-max(e.alike, 0), e.line, e.target))
        out.extend(run)
        k = end
    return out


def _assign(edges: list[_Edge], alike: _Likeness, steps: _Steps) -> list[_Edge]:
    """One to one (rule 5): a rank-maximal matching (Irving, Kavitha, Mehlhorn, Michail and Paluch, "Rank-maximal
    matchings", 2006): the most exact pairs, then, among those, the most transfer pairs, then the most pairs. Each
    tier is first taken greedily in the design's order, then augmented to a maximum (Hopcroft-Karp); between tiers,
    the alternating labels say which lines and candidates every maximum keeps matched, and the next tier may not
    take them nor the pairs no maximum uses."""
    ranked = _ranked(edges, alike)
    by_line: dict[int, _Edge] = {}
    by_target: dict[int, _Edge] = {}
    closed_lines: set[int] = set()
    closed_targets: set[int] = set()
    live: list[_Edge] = []
    for tier in (_EXACT, _TRANSFER, _POSSIBLE):
        new = [e for e in ranked if e.tier == tier and e.line not in closed_lines and e.target not in closed_targets]
        for e in new:
            steps.tick()
            if e.line not in by_line and e.target not in by_target:
                by_line[e.line] = by_target[e.target] = e
        live = sorted([*live, *new], key=_ranked_order(ranked))
        _maximise(live, by_line, by_target, steps)
        if tier != _POSSIBLE:
            live = _prune(live, by_line, by_target, closed_lines, closed_targets, steps)
    return sorted(by_line.values(), key=lambda e: e.line)


def _ranked_order(ranked: list[_Edge]) -> Callable[[_Edge], int]:
    place = {id(e): k for k, e in enumerate(ranked)}
    return lambda e: place[id(e)]


def _maximise(live: list[_Edge], by_line: dict[int, _Edge], by_target: dict[int, _Edge], steps: _Steps) -> None:
    """Augment the matching to a maximum of `live` (Hopcroft-Karp: shortest augmenting paths in phases)."""
    adj: dict[int, list[_Edge]] = {}
    for e in live:
        adj.setdefault(e.line, []).append(e)
    while True:
        dist: dict[int, int] = {}
        queue: deque[int] = deque()
        for line in adj:
            if line not in by_line:
                dist[line] = 0
                queue.append(line)
        free = False
        while queue:
            line = queue.popleft()
            for e in adj[line]:
                steps.tick()
                owner = by_target.get(e.target)
                if owner is None:
                    free = True
                elif owner.line not in dist:
                    dist[owner.line] = dist[line] + 1
                    queue.append(owner.line)
        if not free:
            return
        cursor = dict.fromkeys(dist, 0)
        grew = False
        for root in [x for x in adj if x not in by_line]:
            grew |= _path(root, adj, dist, cursor, by_line, by_target, steps)
        if not grew:
            return


def _path(
    root: int,
    adj: dict[int, list[_Edge]],
    dist: dict[int, int],
    cursor: dict[int, int],
    by_line: dict[int, _Edge],
    by_target: dict[int, _Edge],
    steps: _Steps,
) -> bool:
    """One augmenting path from the free `root` along the layers (an iterative depth-first search)."""
    stack = [root]
    path: list[_Edge] = []
    while stack:
        line = stack[-1]
        k = cursor[line]
        options = adj[line]
        if k >= len(options) or dist.get(line, -1) < 0:
            dist[line] = -1  # a dead end for the rest of this phase
            stack.pop()
            if path:
                path.pop()
            continue
        cursor[line] = k + 1
        e = options[k]
        steps.tick()
        owner = by_target.get(e.target)
        if owner is None:
            path.append(e)
            for step in path:  # flip the path: each line takes its step's target
                by_line[step.line] = by_target[step.target] = step
            return True
        if dist.get(owner.line, -1) == dist[line] + 1:
            path.append(e)
            stack.append(owner.line)
    return False


def _prune(
    live: list[_Edge],
    by_line: dict[int, _Edge],
    by_target: dict[int, _Edge],
    closed_lines: set[int],
    closed_targets: set[int],
    steps: _Steps,
) -> list[_Edge]:
    """Irving et al.'s step between tiers: label lines and candidates even, odd or unreachable by alternating paths
    from the free ones; odd and unreachable ones are matched in every maximum, so they take no lower tier's pair
    (closed), and a pair joining two of them (odd-odd, odd-unreachable) is in no maximum (dropped)."""
    by_l: dict[int, list[_Edge]] = {}
    by_t: dict[int, list[_Edge]] = {}
    for e in live:
        by_l.setdefault(e.line, []).append(e)
        by_t.setdefault(e.target, []).append(e)
    even_l: set[int] = set()
    odd_l: set[int] = set()
    even_t: set[int] = set()
    odd_t: set[int] = set()
    queue: deque[tuple[bool, int]] = deque()  # (a line?, its index), each even
    for x in by_l:
        if x not in by_line:
            even_l.add(x)
            queue.append((True, x))
    for x in by_t:
        if x not in by_target:
            even_t.add(x)
            queue.append((False, x))
    while queue:
        is_line, x = queue.popleft()
        for e in by_l[x] if is_line else by_t[x]:
            steps.tick()
            if is_line:
                if by_line.get(x) is e or e.target in odd_t:
                    continue
                odd_t.add(e.target)
                mate = by_target[e.target].line
                if mate not in even_l:
                    even_l.add(mate)
                    queue.append((True, mate))
            else:
                if by_target.get(x) is e or e.line in odd_l:
                    continue
                odd_l.add(e.line)
                mate = by_line[e.line].target
                if mate not in even_t:
                    even_t.add(mate)
                    queue.append((False, mate))
    for x in by_l:
        if x not in even_l:
            closed_lines.add(x)
    for x in by_t:
        if x not in even_t:
            closed_targets.add(x)
    return [
        e
        for e in live
        if not ((e.line in odd_l and e.target not in even_t) or (e.target in odd_t and e.line not in even_l))
    ]


def transfer_halves(
    lines: Sequence[Item],
    accounts: Sequence[str],
    categories: Sequence[frozenset[str]],
    files: Sequence[int],
    thresholds: Thresholds = Thresholds(),  # noqa: B008 (frozen)
) -> dict[int, int]:
    """The direct transfer's other half within one import (A-import Flow 2, T1; D7): line `b` is left out as the other
    half of line `a` when `a`'s category names `b`'s account, the amounts are opposite and the dates within the narrow
    window. When each names the other's account, the earlier date stays, then the file added first (`files`), then
    the earlier line. One to one. Answers `{b: a}`. `accounts[i]` is line i's anchor account, `categories[i]` the
    accounts its other postings name."""
    pairs: list[tuple[int, int, int, int]] = []  # (days, file of the kept, kept, left out)
    for a, line_a in enumerate(lines):
        for b, line_b in enumerate(lines):
            if a == b or accounts[b] not in categories[a] or line_a.currency != line_b.currency:
                continue
            days = _apart(line_a.day, line_b.day)
            if line_b.amount != -line_a.amount or days > thresholds.window_days:
                continue
            if accounts[a] in categories[b] and _stays(b, a, lines, files):
                continue  # each names the other's account: only the one that stays keeps the pair
            pairs.append((days, files[a], a, b))
    out: dict[int, int] = {}
    kept: set[int] = set()
    for _days, _file, a, b in sorted(pairs):
        if b in out or a in out or b in kept or a in kept:
            continue
        out[b] = a
        kept.add(a)
    return out


def _stays(a: int, b: int, lines: Sequence[Item], files: Sequence[int]) -> bool:
    """Whether line `a` stays over line `b` when each names the other's account: the earlier date, then the file
    added first, then the earlier line."""
    return (lines[a].day, files[a], a) < (lines[b].day, files[b], b)
