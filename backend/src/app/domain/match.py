"""The import matcher (A-import B.2 "The import key" and "Matching", slice I5; ADR-0026, ADR-0027 and its amendments,
ADR-0028; ADR-0077: a domain calculation, placed here by BL-0639 A-8). Pure: it takes plain values and decides which
statement line is which ledger posting or other line of the import; reading the mirror and the session is the
caller's. Import calls it in `import` mode, Reconcile (A-accounts B.3) and Investments in `reconcile` mode, with
Import's thresholds.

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
  reuses ids) is written plain on its first line and `~dup<n>` on each later one, n the lowest number of 2 or more that
  no element the caller says is held (in the ledger or in the import) and no earlier line of the file holds (ADR-0026
  amendment of 2026-12-17, item 2; S1510 fix round 2, R2-1).
Elements are compared as written, `~dup<n>` included (`h:X~dup2` is not `h:X`); a ledger value is read as a set
(`elements`). The legacy exact keys (INV-21) are read as elements of their kind: a transaction's `ofx_id`, and its
`external_id` with an `external_id_type` of `OFX`, `UPI`, `IMPS`, `NEFT` or `RRN` (any case; `legacy_elements`). The
legacy `content_hash` is never read (backlog I5).

**The rules** (`match`), for a line against a candidate in the same currency: a ledger posting on the line's account,
or (import mode, `files` given) a line of another file of the import. An element is *plain* when it carries no
`~dup<n>`; its *base* is the element without it.
1. **Exact** when they share a plain element (any kind, a legacy key included), have the same amount (sign included)
   and the same date (owner, 2026-12-27: "Stricter exact (Rec.)": "\"Already in your ledger\" needs the same ID, the
   same amount AND the same date"). Flagged for the user to decide, never left out by default (owner, 2026-12-27:
   "1. A"; Import's draft carries `needs: review`).
2. **The same id otherwise**: a shared plain element within the wide window (`WIDE_WINDOW_DAYS`, 30 days either side;
   T20) with another amount (owner, 2026-12-26: "Same amount, else review (Rec.)") or another date (a bank that
   re-sends a line weeks later with a new date) is a possible duplicate (reconcile mode: a pair to check). A reversal
   (one bank reference, the other sign) is never exact.
3. **Transfer counterpart** (T11; ledger candidates only): a posting that carries no element of its own, whose
   transaction's other leg carries another account's key, with the same amount, within the narrow window
   (`Thresholds.window_days`).
4. **Possible duplicate by amount**: the same amount within the narrow window, whatever the ids and payees (owner,
   2026-12-27: "Flag them all (Rec.)": "Any line with a same-amount candidate within the window gets a
   possible-duplicate flag, whatever its ID or payee"; v0.3's same-day look-alike rule, fix round 2's rule 5, is
   folded in).
5. **Copies first** (import mode; owner, 2026-12-27: "Group copies first (Rec.)"): the exact copies of one bank line
   in the import's files (rule 1 between lines: a shared plain element, the amount and the date) are one group, joined
   in the one order (rule 6), never two lines of one file in one group (they are two bank lines). The group's first
   line in the one order stands for it; every other line of it is "already in this import" against that first line.
   Rules 1-4 and 6-7 then run on the groups only: a flag never points at a copy, and groups that hold a line of one
   file are never compared (two bank lines of one statement).
6. **One assignment** (ADR-0028: "two identical payments on nearby dates would both match one entry"; S1510 fix rounds
   2 and 4): a rank-maximal matching (`_assign`) over the groups and the ledger together: the most exact pairs, then
   among those the most transfer pairs, then the most pairs in all; within a tier the closest dates, then the most
   alike payees, then the group's order, then the candidate's (the ledger's postings before the import's). The lines
   are taken in one order that does not depend on the order the files were added: by date, then by `files` (which the
   caller numbers by the files' content), then by their order in their file. A group may point at a ledger posting or
   at a group before it in that order (`against: session`: a possible duplicate of it), so no two point at each
   other, every chain of pairs ends at a ledger posting or at a group with no pair, and adding the same files in any
   order gives every line the same match.
7. **Never silently new** (import mode): a group left without a pair that has a candidate (by rules 1-4, in the ledger
   or among the other groups, other than one whose chain of pairs ends at it) is a possible duplicate of its best
   candidate, which another group may hold too (`Found.shared`): truthful and reviewed. In reconcile mode only a
   crowded line (rule 8) is so marked (a pair to check); any other line left over is Reconcile's.
8. **Crowds** (S1510 fix rounds 1, 2 and 4, V-4, R2-2, R2-4, V3-1): each line reads at most `MAX_PAIRS` candidates of
   each list: exact ones by `(currency, plain element, amount)` on its date, ids by `(currency, plain element)` within
   the wide window (rules 1 and 2 read no further), amounts by `(currency, amount)` within the narrow window. Nearest
   dates first (of the import's groups on the same date, the nearest files first); where a date holds more than the
   room left, lines that read the same list on the same date each take their own turn of it, so a crowd of like lines
   meets a crowd of like candidates one to one; a group sharing a file with the reader takes no room (at most
   `SCAN_LIMIT` entries of a block are looked at). An exact list holds the ledger's postings of that element, amount
   and date, so every line of it finds an exact partner whenever the list has room for one.

**Payee likeness** (`likeness`): v0.3's measure (inventory 8.3), the best of four `rapidfuzz` scores (`ratio`,
`partial_ratio`, `token_sort_ratio`, `token_set_ratio`) on the first `LIKENESS_CHARS` characters of the two texts in
lower case, as a whole percent rounded down; 0 when either is empty. In `import` mode it only ranks, computed only for
pairs whose order it decides and for the answer; in `reconcile` mode a possible pair counts only when it is at least
`Thresholds.payee_alike` (JA-16, JB-18: "Probably the same line").

**Mode** (JA-16, JB-18, JA-5): `import` answers `exact`, `possible` and `transfer_counterpart`; `reconcile` answers
`matched` (an exact pair or a transfer counterpart), `probable` (a possible pair whose payees are alike) and
`pair_to_check` (a shared id that fails the amount or the date), drops a possible pair whose payees are not alike
before the assignment, so it takes no candidate (Reconcile's leftover pass looks at it), and ignores `files`.

**Cost:** the candidates are indexed by the lists above, each in date order (the import's lines: then file order);
each line reads its share of each list by bisection, so the pairs are at most `MAX_PAIRS` times the lines times the
lists a line reads, and the assignment is Hopcroft-Karp on them, three times. `stopped` is asked every `STOP_EVERY`
comparisons and steps; when it answers True the call raises `Stopped`, deciding nothing.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from bisect import bisect_left
from collections import Counter, deque
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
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
    "base_of",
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
"""Days either side of a line within which a shared id is looked for (T20: a matching window)."""
WINDOW_DAYS: Final = 3
"""The narrow window's default (`match_window_days`): days either side for a possible duplicate."""
PAYEE_ALIKE: Final = 80
"""The default "alike" threshold (`payee_alike`), percent: v0.3's fuzzy duplicate threshold (inventory 8.3)."""
REFERENCE_KINDS: Final = frozenset({"upi", "imps", "neft", "rrn"})
"""The bank payment references: a pair sharing only these is found "by reference"."""
DISTINCT_KINDS: Final = frozenset({"ofx", "upi", "imps", "neft", "rrn"})
"""Kinds whose differing values tell two lines apart (rule 4): `ofx` and the bank references."""
STOP_EVERY: Final = 1024
SCAN_LIMIT: Final = 128
"""The most entries of one block a line looks at to fill its room from lines of other files (rule 8)."""
MAX_PAIRS: Final = 16
"""The most candidates a line reads of each list (rule 8)."""
LIKENESS_CHARS: Final = 64
"""How many characters of each payee the likeness reads (its cost grows with their product)."""

_REF: Final = re.compile(r"[A-Za-z0-9._/-]+")
_ELEMENT: Final = re.compile(r"v[0-9]+:([^:]+):")
_DUP: Final = re.compile(r"~dup[0-9]+\Z")
_LEGACY_KINDS: Final = frozenset({"ofx", "upi", "imps", "neft", "rrn"})

type Mode = Literal["import", "reconcile"]
type Kind = Literal["exact", "possible", "transfer_counterpart", "matched", "probable", "pair_to_check"]
type Basis = Literal["key", "legacy", "reference", "amount", "payee", "transfer"]
"""Why a pair was found: a shared key element, a shared legacy key, a shared bank reference alone, the amount and the
dates (rule 4), the amount, the date and alike payees (rule 5), or the transfer rule (rule 3)."""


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


def line_keys(rows: Iterable[KeyRow], held: Collection[str] = frozenset()) -> list[tuple[str, ...]]:
    """Each row's elements, in the order `import.commit` writes them (the module's docstring), for the rows of one
    source in file order (the `h:` ordinal counts within it). `held`: the elements the ledger and the import already
    hold, which a `~dup<n>` number never takes."""
    seen: dict[tuple[date, str, str, str], int] = {}
    dups: dict[str, int] = {}  # a FITID's first line: the next `~dup` number to try
    out: list[tuple[str, ...]] = []
    for row in rows:
        if row.ofx:
            first = ref_element("ofx", row.ofx)
            n = dups.get(first)
            if n is None:
                dups[first] = 2
            else:  # the bank used one id for two lines of this file: each line keeps its own (ADR-0026's suffix)
                while f"{first}~dup{n}" in held:
                    n += 1
                dups[first] = n + 1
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


def base_of(element: str) -> str:
    """An element without its `~dup<n>` (an id and its kept duplicates are one id when telling lines apart)."""
    return _DUP.sub("", element)


def _plain(element: str) -> bool:
    return _DUP.search(element) is None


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
    """A statement line, or a line of the import: its date, amount (ledger sign), currency, payee for the likeness,
    and its key elements."""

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
    `shared`: the line got no pair of its own (each candidate it could take went to another line), so it is a possible
    duplicate (reconcile mode: a pair to check) of its best candidate all the same (rule 7)."""

    kind: Kind
    against: Literal["ledger", "session"]
    target: int
    days_apart: int
    likeness: int
    basis: Basis
    shared: bool = False


_EXACT, _TRANSFER, _POSSIBLE = 0, 1, 2
type _Side = Literal["before", "after"] | None
"""Which of the import's lines a line reads: those before it in the one order (`before`: a pair it may take), those
after it (`after`: for rule 7 only), or the ledger (None)."""


@dataclass(slots=True)
class _Edge:
    line: int  # the line's place in the one order
    target: int  # a ledger candidate's index, or the ledger's length plus a line's place in the one order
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
    """Each line's match, or None (the module's docstring). `files[i]` names the file line i came from (import mode):
    lines of one file are never compared, and the numbers order the lines of one date, so the caller numbers the files
    by their content; each file's lines come in their file's order."""
    steps = _Steps(stopped)
    n = len(lines)
    within = files is not None and mode == "import"
    numbers = list(files) if within and files is not None else [0] * n
    order = sorted(range(n), key=lambda i: (lines[i].day, numbers[i], i))  # the one order (rule 6)
    every = [lines[i] for i in order]
    groups = _copies(every, [numbers[i] for i in order]) if within else [[k] for k in range(n)]
    # rule 6: the exact copies of one bank line in several files are one unit, its first line kept and the others
    # marked "already in this import" against it; the units are what is matched against the ledger and each other
    ls = [_unit(every, g) for g in groups]
    fs = [numbers[order[g[0]]] for g in groups]
    sets = [frozenset(numbers[order[k]] for k in g) for g in groups]
    base = len(ledger)
    targets = [*ledger, *(Candidate(x.day, x.amount, x.currency, x.payee, frozenset(x.elements)) for x in ls)]
    alike = _Likeness(ls, targets)
    pools: list[tuple[_Pool, int, _Side]] = [(_Pool(ledger, None), 0, None)]
    if within:
        own = _Pool(targets[base:], fs)
        pools.append((own, base, "before"))
        pools.append((own, base, "after"))
    edges, later, crowded = _edges(ls, fs, sets, pools, thresholds, mode, steps)
    chosen = _assign(edges, alike, steps)
    units: list[Found | None] = [None] * len(groups)
    for e in chosen:
        units[e.line] = _found(e, base, alike)
    if mode == "import":
        _never_silent(units, [*edges, *later], base, alike, None)
    else:
        _never_silent(units, edges, base, alike, crowded)
    out: list[Found | None] = [None] * n
    for u, g in enumerate(groups):
        f = units[u]
        if f is not None and f.against == "session":  # a unit's place is its first line's
            f = Found(f.kind, f.against, groups[f.target][0], f.days_apart, f.likeness, f.basis, f.shared)
        out[g[0]] = f
        for k in g[1:]:
            out[k] = Found(
                "exact", "session", g[0], 0, likeness(every[k].payee, every[g[0]].payee), _copy_basis(every, g, k)
            )
    answer: list[Found | None] = [None] * n
    for place, f in enumerate(out):
        if f is not None and f.against == "session":
            f = Found(f.kind, f.against, order[f.target], f.days_apart, f.likeness, f.basis, f.shared)
        answer[order[place]] = f
    return answer


def _copies(ls: Sequence[Item], fs: Sequence[int]) -> list[list[int]]:
    """The import's lines (in the one order) grouped into exact copies of one bank line (rule 6): lines of other
    files that share a plain element, the amount and the date, joined in the one order; a join that would put two
    lines of one file in one group is not made (two lines of one file are two bank lines). Answers each group's places
    in order, the groups in the order of their first line."""
    parent = list(range(len(ls)))
    held = [{f} for f in fs]

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    keys: dict[tuple[str, str, Decimal, date], list[int]] = {}
    for i, x in enumerate(ls):
        for e in sorted(e for e in x.elements if _plain(e)):
            keys.setdefault((x.currency, e, x.amount, x.day), []).append(i)
    for key in sorted(keys, key=lambda k: (keys[k][0], k[1])):
        members = keys[key]
        for k in members[1:]:
            a, b = root(members[0]), root(k)
            if a == b or held[a] & held[b]:
                continue
            if len(held[a]) < len(held[b]):
                a, b = b, a
            parent[b] = a
            held[a] |= held[b]
    out: dict[int, list[int]] = {}
    for i in range(len(ls)):
        out.setdefault(root(i), []).append(i)
    return sorted(out.values(), key=lambda g: g[0])


def _unit(ls: Sequence[Item], g: Sequence[int]) -> Item:
    """A group of copies as one line: its first line's date, amount, currency and payee, and every copy's elements."""
    x = ls[g[0]]
    return Item(x.day, x.amount, x.currency, x.payee, tuple(dict.fromkeys(e for k in g for e in ls[k].elements)))


def _copy_basis(ls: Sequence[Item], g: Sequence[int], k: int) -> Basis:
    """Why line `k` is a copy in group `g`: a shared id of a kind other than a bank reference, or a reference alone."""
    mine = {e for e in ls[k].elements if _plain(e)}
    shared = {e for j in g if j != k for e in ls[j].elements if e in mine}
    return "key" if any(element_kind(e) not in REFERENCE_KINDS for e in shared) else "reference"


def _found(e: _Edge, base: int, alike: _Likeness, *, shared: bool = False) -> Found:
    ledger = e.target < base
    target = e.target if ledger else e.target - base
    return Found(e.kind, "ledger" if ledger else "session", target, e.days, alike.of(e), e.basis, shared)


def _never_silent(
    out: list[Found | None],
    edges: Iterable[_Edge],
    base: int,
    alike: _Likeness,
    crowded: set[int] | None,
) -> None:
    """Rule 7: a line left without a pair that had a candidate is a possible duplicate (reconcile mode: a pair to
    check, a crowded line only) of its best one: the ledger's first, then the tier, the closest date, the most alike
    payee, the candidate's order. A line whose chain of pairs already ends at this one is no candidate (they are marked
    already, and a chain never comes back on itself); the lines are taken from the last in the one order to the
    first, so of two lines left without a pair the later one points at the earlier."""
    n = len(out)
    parent = list(range(n))  # each line's chain, as a union-find: a line points at its pair's line
    for place, f in enumerate(out):
        if f is not None and f.against == "session":
            parent[place] = f.target

    def root(i: int) -> int:
        top = i
        while parent[top] != top:
            top = parent[top]
        while parent[i] != top:
            parent[i], i = top, parent[i]
        return top

    options: dict[int, list[_Edge]] = {}
    for e in edges:
        if out[e.line] is None and (crowded is None or e.line in crowded):
            options.setdefault(e.line, []).append(e)
    for place in sorted(options, reverse=True):
        allowed = [e for e in options[place] if e.target < base or root(e.target - base) != place]
        if not allowed:
            continue
        e = min(allowed, key=lambda e: _rank(e, base, alike))
        f = _found(e, base, alike, shared=True)
        kind: Kind = "possible" if crowded is None else "pair_to_check"
        out[place] = Found(kind, f.against, f.target, f.days_apart, f.likeness, f.basis, shared=True)
        if e.target >= base:
            parent[place] = root(e.target - base)


def _rank(e: _Edge, base: int, alike: _Likeness) -> tuple[bool, int, int, int, int]:
    return (e.target >= base, e.tier, e.days, -alike.of(e), e.target)


# --- which pairs are compared: the lists (cost: at most `MAX_PAIRS` candidates per line and list) -----------------


class _List:
    """Candidates of one list in date order (the import's lines: then file order): `codes[k]` is `day * width +
    file`."""

    __slots__ = ("codes", "idx")

    def __init__(self) -> None:
        self.codes: list[int] = []
        self.idx: list[int] = []


class _Pool:
    """The candidates indexed for the pairs a line can make (rule 8): the exact lists by `(currency, plain element,
    amount)`, the id lists by `(currency, plain element)` and the amount lists by `(currency, amount)`. With `files`,
    codes order by date then file."""

    def __init__(self, cands: Sequence[Candidate], files: Sequence[int] | None) -> None:
        self.cands = cands
        self.plains = [frozenset(e for e in c.elements if _plain(e)) for c in cands]
        self.width = 1 if files is None else max(files, default=0) + 1
        rows = sorted(
            (c.day.toordinal() * self.width + (0 if files is None else files[j]), j) for j, c in enumerate(cands)
        )
        self.exact: dict[tuple[str, str, Decimal], _List] = {}
        self.ids: dict[tuple[str, str], _List] = {}
        self.amounts: dict[tuple[str, Decimal], _List] = {}
        for code, j in rows:
            c = cands[j]
            for e in self.plains[j]:
                _put(self.exact.setdefault((c.currency, e, c.amount), _List()), code, j)
                _put(self.ids.setdefault((c.currency, e), _List()), code, j)
            _put(self.amounts.setdefault((c.currency, c.amount), _List()), code, j)

    def lists(self, x: Item, plains: frozenset[str], t: Thresholds) -> Iterator[tuple[_List, int]]:
        """The lists line `x` reads, each with the days either side it reads (rule 8)."""
        for e in sorted(plains):
            if (got := self.exact.get((x.currency, e, x.amount))) is not None:
                yield got, 0
            if (got := self.ids.get((x.currency, e))) is not None:
                yield got, WIDE_WINDOW_DAYS
        if (got := self.amounts.get((x.currency, x.amount))) is not None:
            yield got, t.window_days  # rule 4: every candidate of the amount, whatever its id and payee


def _put(lst: _List, code: int, j: int) -> None:
    lst.codes.append(code)
    lst.idx.append(j)


def _edges(
    ls: Sequence[Item],
    fs: Sequence[int],
    sets: Sequence[frozenset[int]],
    pools: Sequence[tuple[_Pool, int, _Side]],
    t: Thresholds,
    mode: Mode,
    steps: _Steps,
) -> tuple[list[_Edge], list[_Edge], set[int]]:
    """The pairs each line makes (rules 1-5), at most `MAX_PAIRS` per list it reads: the pairs it may take, those with
    lines after it (rule 7 only), and the lines that had more candidates in a ledger list than they read."""
    edges: list[_Edge] = []
    later: list[_Edge] = []
    crowded: set[int] = set()
    turns: Counter[tuple[int, int, _Side]] = Counter()
    for i, x in enumerate(ls):
        at = x.day.toordinal()
        plains = frozenset(e for e in x.elements if _plain(e))
        mine = sets[i]

        def other(j: int, mine: frozenset[int] = mine) -> bool:  # a line no file of this one holds (never compared)
            return not (mine & sets[j])

        for pool, offset, side in pools:
            near: dict[int, int] = {}
            for lst, days in pool.lists(x, plains, t):
                key = (id(lst), at, side)
                turn = turns[key]
                turns[key] = turn + 1
                if side is None:
                    over = _read(lst, at, days, turn, near)
                    if over:
                        crowded.add(i)
                else:
                    _read_lines(lst, at, days, pool.width, fs[i], side, turn, near, other)
            for j in sorted(near):
                steps.tick()
                c = pool.cands[j]
                e = _edge(i, x, plains, offset + j, c, pool, j, t, mode, ledger=side is None)
                if e is not None:
                    (later if side == "after" else edges).append(e)
    return edges, later, crowded


def _read(lst: _List, at: int, days: int, turn: int, out: dict[int, int]) -> bool:
    """A ledger list's candidates within `days` of day `at` into `out` (index -> days apart): all of them when they
    are at most `MAX_PAIRS`, else nearest dates first, the date that overflows the room taken from this line's `turn`
    on (rule 8). Answers whether there were more than it read."""
    lo = bisect_left(lst.codes, at - days)
    hi = bisect_left(lst.codes, at + days + 1)
    if hi - lo <= MAX_PAIRS:
        for k in range(lo, hi):
            out[lst.idx[k]] = _gap(lst.codes[k], at)
        return False
    room = MAX_PAIRS
    for apart in range(days + 1):
        spans = [_span(lst, d, d + 1, lo, hi) for d in ((at,) if apart == 0 else (at - apart, at + apart))]
        room -= _take(lst, spans, room, turn, apart, out)
        if room == 0:
            break
    return True


def _read_lines(
    lst: _List,
    at: int,
    days: int,
    width: int,
    f: int,
    side: Literal["before", "after"],
    turn: int,
    out: dict[int, int],
    keep: Callable[[int], bool],
) -> None:
    """The import's lines of other files in a list, `before` the line in the one order (dates before its own, and its
    own date's lines of files numbered below its own) or `after` it, within `days`, into `out`: all when they are at
    most `MAX_PAIRS`, else nearest dates first (its own date's nearest files first), the block that overflows the room
    taken from this line's `turn` on."""
    if side == "before":
        lo, hi = bisect_left(lst.codes, (at - days) * width), bisect_left(lst.codes, at * width + f)
    else:
        lo, hi = bisect_left(lst.codes, at * width + f + 1), bisect_left(lst.codes, (at + days + 1) * width)
    if hi - lo <= MAX_PAIRS:
        for k in range(lo, hi):
            if lst.codes[k] % width != f and keep(lst.idx[k]):
                out[lst.idx[k]] = _gap(lst.codes[k] // width, at)
        return
    room = MAX_PAIRS
    # its own date: the nearest files first, each file a block
    if side == "before":
        end = hi
        while room and end > lo and lst.codes[end - 1] >= at * width:
            g = lst.codes[end - 1] % width
            first = bisect_left(lst.codes, at * width + g, lo, end)
            room -= _take(lst, [(first, end)], room, turn, 0, out, keep)
            end = first
    else:
        start = lo
        while room and start < hi and lst.codes[start] < (at + 1) * width:
            g = lst.codes[start] % width
            last = bisect_left(lst.codes, at * width + g + 1, start, hi)
            room -= _take(lst, [(start, last)], room, turn, 0, out, keep)
            start = last
    for apart in range(1, days + 1):
        if room == 0:
            break
        d = at - apart if side == "before" else at + apart
        spans = [_span(lst, d * width, d * width + f, lo, hi), _span(lst, d * width + f + 1, (d + 1) * width, lo, hi)]
        room -= _take(lst, spans, room, turn, apart, out, keep)


def _span(lst: _List, first: int, last: int, lo: int, hi: int) -> tuple[int, int]:
    """The positions in `[lo, hi)` whose codes are in `[first, last)`."""
    a = bisect_left(lst.codes, first, lo, hi)
    return a, bisect_left(lst.codes, last, a, hi)


def _take(
    lst: _List,
    spans: Sequence[tuple[int, int]],
    room: int,
    turn: int,
    apart: int,
    out: dict[int, int],
    keep: Callable[[int], bool] | None = None,
) -> int:
    """At most `room` entries of the spans (one block) into `out` at `apart` days: all when they fit, else `room` in a
    row from `turn * room` on, round the block, so lines that read the same block in turn take different entries. With
    `keep`, an entry it refuses (a line sharing a file with the reader) takes no room; at most `SCAN_LIMIT` entries of
    the block are looked at. Answers how many it took."""
    size = sum(b - a for a, b in spans)
    if size == 0:
        return 0
    start = 0 if size <= room else (turn * room) % size
    took = 0
    for q in range(min(size, SCAN_LIMIT)):
        if took == room:
            break
        k = (start + q) % size
        for a, b in spans:
            if k < b - a:
                j = lst.idx[a + k]
                if keep is None or keep(j):
                    out[j] = apart
                    took += 1
                break
            k -= b - a
    return took


def _edge(
    i: int,
    x: Item,
    plains: frozenset[str],
    target: int,
    c: Candidate,
    pool: _Pool,
    j: int,
    t: Thresholds,
    mode: Mode,
    *,
    ledger: bool,
) -> _Edge | None:
    days = _apart(x.day, c.day)
    same = c.amount == x.amount
    shared = plains & pool.plains[j]
    if shared:  # read within the wide window (the id lists): rules 1 and 2
        strong = any(element_kind(e) not in REFERENCE_KINDS for e in shared)
        basis: Basis = ("legacy" if shared <= c.legacy else "key") if strong else "reference"
        if same and days == 0:  # rule 1: the same id, amount and date (owner, 2026-12-27)
            return _Edge(i, target, _EXACT, "matched" if mode == "reconcile" else "exact", basis, days)
        return _Edge(i, target, _POSSIBLE, "pair_to_check" if mode == "reconcile" else "possible", basis, days)
    if not same:  # read within the narrow window (the amount lists): rules 3 and 4
        return None
    if ledger and not c.elements and c.other_leg_keyed:  # rule 3
        return _Edge(
            i, target, _TRANSFER, "matched" if mode == "reconcile" else "transfer_counterpart", "transfer", days
        )
    if mode == "reconcile":
        alike = likeness(x.payee, c.payee)
        return _Edge(i, target, _POSSIBLE, "probable", "amount", days, alike) if alike >= t.payee_alike else None
    return _Edge(i, target, _POSSIBLE, "possible", "amount", days)


def _apart(a: date, b: date) -> int:
    """Whole days between two dates, either order."""
    return _gap(a.toordinal(), b.toordinal())


def _gap(a: int, b: int) -> int:
    """Days between two day numbers, either order."""
    return max(a, b) - min(a, b)


# --- one to one: a rank-maximal matching ----------------------------------------------------------------------------


def _ranked(edges: list[_Edge], alike: _Likeness) -> list[_Edge]:
    """The design's order (rule 6): the tier, the closest dates, the most alike payees, the line, the candidate. The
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
    """One to one (rule 6): a rank-maximal matching (Irving, Kavitha, Mehlhorn, Michail and Paluch, "Rank-maximal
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
    """The direct transfer's other half within one import (A-import Flow 2, T1; D7): line `b` is flagged as the other
    half of line `a` (for the user to decide; owner, 2026-12-27: "1. A") when `a`'s category names `b`'s account, the
    amounts are opposite and the dates within the narrow window. When each names the other's account, the earlier date
    stays, then the file added first (`files`), then the earlier line. One to one. Answers `{b: a}`. `accounts[i]` is
    line i's anchor account, `categories[i]` the accounts its other postings name."""
    pairs: list[tuple[int, int, int, int]] = []  # (days, file of the kept, kept, the other half)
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
