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
  never first (ADR-0026 amendment of 2026-12-17, item 3).
Elements are compared as written, `~dup<n>` included (`h:X~dup2` is not `h:X`); a ledger value is read as a set
(`elements`). The legacy exact keys (INV-21) are read as elements of their kind: a transaction's `ofx_id`, and its
`external_id` with an `external_id_type` of `OFX`, `UPI`, `IMPS`, `NEFT` or `RRN` (any case; `legacy_elements`). The
legacy `content_hash` is never read (backlog I5).

**The rules** (`match`), for a line against a candidate in the same currency:
1. **Exact** when they share an element of a kind other than a bank reference (`ofx`, `h`, `email`, `brk`, `cas`, …),
   dated within the wide window (`WIDE_WINDOW_DAYS`, 30 days either side: a bank may send a line again weeks later;
   T20).
2. **A bank reference alone** (they share only `upi`, `imps`, `neft` or `rrn` elements): exact only with the same
   amount (sign included) and dates within the narrow window (`Thresholds.window_days`); otherwise, inside the wide
   window, a possible duplicate (reconcile mode: a pair to check). A reversal (the same reference, the other sign) is
   never exact (ADR-0027 amendment of 2026-12-17).
3. **Transfer counterpart** (T11; ledger candidates only): a posting that carries no element of its own, whose
   transaction's other leg carries another account's key, with the same amount, within the narrow window.
4. **Possible duplicate**: the same amount within the narrow window, unless both carry an element of one kind that
   tells lines apart (`ofx` or a bank reference) and these differ: two lines with different OFX ids are two lines.
5. **One to one** (ADR-0028: "two identical payments on nearby dates would both match one entry"): exact and transfer
   pairs first, then possible ones; within each, the closest dates, then the most alike payees, then the line's order,
   then the candidate's; then the possible pairs are rearranged, when that matches more lines, so no line is left
   unmarked because an earlier one took the candidate it needed (augmenting paths; a maximum matching).
6. **Within the session** (T1; `session`, after the ledger): earlier lines of the same account, by rules 1, 2 and 4
   (`against: session`); a candidate the ledger pass took is not offered again. The direct transfer's other half
   within one import (a line whose account is another line's category) is decided by `transfer_halves`.

**Payee likeness** (`likeness`): v0.3's measure (inventory 8.3), the best of four `rapidfuzz` scores (`ratio`,
`partial_ratio`, `token_sort_ratio`, `token_set_ratio`) on the two texts in lower case, as a whole percent rounded
down; 0 when either is empty. In `import` mode it only ranks; in `reconcile` mode a possible pair counts only when it
is at least `Thresholds.payee_alike` (JA-16, JB-18: "Probably the same line").

**Mode** (JA-16, JB-18, JA-5): `import` answers `exact`, `possible` and `transfer_counterpart`; `reconcile` answers
`matched` (an exact pair or a transfer counterpart), `probable` (a possible pair whose payees are alike) and
`pair_to_check` (a reference alone that fails the amount or the dates), and drops a possible pair whose payees are not
alike before the assignment, so it takes no candidate (Reconcile's leftover pass looks at it).

**Cost:** each line is compared with the candidates in its currency within the wide window (found by bisection); the
possible pairs' rearrangement is O(lines * pairs) at worst, reached only by many lines of one amount within a few days
of each other. `stopped` is asked every `STOP_EVERY` comparisons and steps; when it answers True the call raises
`Stopped`, deciding nothing.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final, Literal

from rapidfuzz import fuzz

from app.domain.money import plain

__all__ = [
    "DISTINCT_KINDS",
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
    """The amount as the `h:` hash takes it: plain digits, no exponent, no trailing zeros, `0` for any zero."""
    if amount.is_zero():
        return "0"
    return plain(amount.normalize())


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
    out: list[tuple[str, ...]] = []
    for row in rows:
        if row.ofx:
            first = ref_element("ofx", row.ofx)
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
    x, y = a.lower(), b.lower()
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
    """A line's match: `target` indexes the ledger candidates (`against: ledger`) or the session's lines."""

    kind: Kind
    against: Literal["ledger", "session"]
    target: int
    days_apart: int
    likeness: int
    basis: Basis


@dataclass(frozen=True, slots=True)
class _Edge:
    line: int
    target: int
    tier: int  # 0: exact or transfer; 1: possible or a pair to check
    kind: Kind
    basis: Basis
    days: int
    alike: int

    def rank(self) -> tuple[int, int, int, int]:
        return (self.days, -self.alike, self.line, self.target)


class _Steps:
    def __init__(self, stopped: Callable[[], bool] | None) -> None:
        self._stopped = stopped
        self._n = 0

    def tick(self) -> None:
        self._n += 1
        if self._stopped is not None and self._n % STOP_EVERY == 0 and self._stopped():
            raise Stopped


def match(
    lines: Sequence[Item],
    ledger: Sequence[Candidate],
    *,
    session: Sequence[Item] = (),
    thresholds: Thresholds = Thresholds(),  # noqa: B008 (frozen)
    mode: Mode = "import",
    stopped: Callable[[], bool] | None = None,
) -> list[Found | None]:
    """Each line's match, or None (the module's docstring): the ledger first, then the session's earlier lines for the
    lines the ledger did not match."""
    steps = _Steps(stopped)
    found: list[Found | None] = [None] * len(lines)
    edges = _edges(lines, ledger, range(len(lines)), thresholds, mode, steps, ledger=True)
    for e in _assign(edges, steps):
        found[e.line] = Found(e.kind, "ledger", e.target, e.days, e.alike, e.basis)
    if session and mode == "import":
        left = [i for i, f in enumerate(found) if f is None]
        cands = [Candidate(s.day, s.amount, s.currency, s.payee, frozenset(s.elements)) for s in session]
        for e in _assign(_edges(lines, cands, left, thresholds, mode, steps, ledger=False), steps):
            found[e.line] = Found(e.kind, "session", e.target, e.days, e.alike, e.basis)
    return found


def _edges(
    lines: Sequence[Item],
    cands: Sequence[Candidate],
    which: Iterable[int],
    t: Thresholds,
    mode: Mode,
    steps: _Steps,
    *,
    ledger: bool,
) -> list[_Edge]:
    by_currency: dict[str, list[int]] = {}
    for j in sorted(range(len(cands)), key=lambda j: (cands[j].day, j)):
        by_currency.setdefault(cands[j].currency, []).append(j)
    days = {c: [cands[j].day.toordinal() for j in js] for c, js in by_currency.items()}
    out: list[_Edge] = []
    for i in which:
        line = lines[i]
        js = by_currency.get(line.currency)
        if not js:
            continue
        at = line.day.toordinal()
        lo = bisect_left(days[line.currency], at - WIDE_WINDOW_DAYS)
        hi = bisect_right(days[line.currency], at + WIDE_WINDOW_DAYS)
        mine = frozenset(line.elements)
        for j in js[lo:hi]:
            steps.tick()
            edge = _edge(i, line, mine, j, cands[j], t, mode, ledger=ledger)
            if edge is not None:
                out.append(edge)
    return out


def _edge(
    i: int, line: Item, mine: frozenset[str], j: int, c: Candidate, t: Thresholds, mode: Mode, *, ledger: bool
) -> _Edge | None:
    days = _apart(line.day, c.day)
    near = days <= t.window_days
    same = c.amount == line.amount
    shared = mine & c.elements
    if shared:
        alike = likeness(line.payee, c.payee)
        if any(element_kind(e) not in REFERENCE_KINDS for e in shared):
            basis: Basis = "legacy" if shared <= c.legacy else "key"
            return _Edge(i, j, 0, "matched" if mode == "reconcile" else "exact", basis, days, alike)
        if same and near:  # a bank reference alone (rule 2)
            return _Edge(i, j, 0, "matched" if mode == "reconcile" else "exact", "reference", days, alike)
        return _Edge(i, j, 1, "pair_to_check" if mode == "reconcile" else "possible", "reference", days, alike)
    if not (same and near):
        return None
    if ledger and not c.elements and c.other_leg_keyed:  # rule 3
        alike = likeness(line.payee, c.payee)
        return _Edge(i, j, 0, "matched" if mode == "reconcile" else "transfer_counterpart", "transfer", days, alike)
    if _kinds(mine) & _kinds(c.elements) & DISTINCT_KINDS:  # rule 4: two different ids are two lines
        return None
    alike = likeness(line.payee, c.payee)
    if mode == "reconcile":
        return _Edge(i, j, 1, "probable", "amount", days, alike) if alike >= t.payee_alike else None
    return _Edge(i, j, 1, "possible", "amount", days, alike)


def _apart(a: date, b: date) -> int:
    """Whole days between two dates, either order."""
    return max(a, b).toordinal() - min(a, b).toordinal()


def _kinds(values: Iterable[str]) -> frozenset[str]:
    return frozenset(k for v in values if (k := element_kind(v)) is not None)


def _assign(edges: list[_Edge], steps: _Steps) -> list[_Edge]:
    """One to one (rule 5): the tier-0 pairs greedily by rank, then the tier-1 pairs greedily, then augmented to a
    maximum matching among the lines and candidates the tier-0 pairs left."""
    by_line: dict[int, _Edge] = {}
    by_target: dict[int, _Edge] = {}
    for tier in (0, 1):
        ranked = sorted((e for e in edges if e.tier == tier), key=_Edge.rank)
        for e in ranked:
            steps.tick()
            if e.line not in by_line and e.target not in by_target:
                by_line[e.line] = by_target[e.target] = e
    fixed = {e.line for e in by_line.values() if e.tier == 0}
    taken = {e.target for e in by_line.values() if e.tier == 0}
    adj: dict[int, list[_Edge]] = {}
    for e in sorted(
        (e for e in edges if e.tier == 1 and e.line not in fixed and e.target not in taken), key=_Edge.rank
    ):
        adj.setdefault(e.line, []).append(e)
    for root in sorted(adj):
        if root not in by_line:
            _augment(root, adj, by_line, by_target, steps)
    return sorted(by_line.values(), key=lambda e: e.line)


def _augment(
    root: int, adj: dict[int, list[_Edge]], by_line: dict[int, _Edge], by_target: dict[int, _Edge], steps: _Steps
) -> None:
    """One augmenting path from the unmatched `root` (an iterative depth-first search, Kuhn's algorithm)."""
    seen: set[int] = set()
    stack: list[tuple[int, int]] = [(root, 0)]  # (line, the next index into its edges)
    path: list[_Edge] = []
    while stack:
        line, k = stack[-1]
        options = adj.get(line, [])
        if k >= len(options):
            stack.pop()
            if path:
                path.pop()
            continue
        stack[-1] = (line, k + 1)
        e = options[k]
        steps.tick()
        if e.target in seen:
            continue
        seen.add(e.target)
        path.append(e)
        owner = by_target.get(e.target)
        if owner is None:
            for step in path:  # flip the path: each line takes its step's target
                by_line[step.line] = by_target[step.target] = step
            return
        stack.append((owner.line, 0))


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
