"""The import matcher (A-import B.2 "The import key" and "Matching", slice I5; ADR-0026, ADR-0027 and its amendments,
ADR-0028; ADR-0077: a domain calculation, placed here by BL-0639 A-8). Pure: it takes plain values; reading the mirror
and the session is the caller's. Two entry points share the keys and the rules: `find` (Import, and Investments'
duplicate advice) lists each line's candidates with their evidence and decides nothing; `pair` (Reconcile, A-accounts
B.3, and Investments' cash matching) pairs statement lines with ledger postings one to one (ADR-0028), with Import's
thresholds (JA-16, JB-18).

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
legacy `content_hash` is never read (backlog I5). An element is *plain* when it carries no `~dup<n>`.

**Import: show, don't pair** (`find`; owner, 2026-12-27: "Show, don't pair (Rec.)": "The matcher stops pairing. For
each line it lists every same-amount candidate within the window (ledger entries and other files' lines) with the
evidence ... Every line with a candidate is flagged for you, and no line ever points at another as its one twin").
A line's candidates, in its currency, are the ledger postings on its account and (`files` given) the lines of the
import's other files (two lines of one file are two bank lines: never each other's candidate), each that:
- shares a plain element with the line within the wide window (`WIDE_WINDOW_DAYS`, 30 days either side; T20), of any
  amount (owner, 2026-12-26: "Same amount, else review (Rec.)"), or
- has the same amount within the narrow window, whatever its ids and payee (owner, 2026-12-27: "Flag them all
  (Rec.)"): for a posting the line's own window (`windows[i]`, its file's rule key `match_window_days`; else
  `Thresholds.window_days`), for a line of another file the wider of the two lines' windows, so two lines list each
  other or neither (S1510 fix round 6, RT3-2: a later file's rule never changes an earlier line's window).
Each candidate carries its evidence (`Seen`), a label for the person that decides nothing (owner, 2026-12-28:
"Remove the bulk buttons (Rec.)": "Every flagged line is decided by you one by one; the candidate list with its
evidence stays and makes each decision quick. No bulk action trusts a bank's ID anymore"), the strongest first:
1. **identical**: a shared plain element of a bank-given kind (`BANK_KINDS`: `ofx`, `email` and the bank payment
   references) that the bank does not repeat, the same amount and the same date (owner, 2026-12-27: "Stricter exact
   (Rec.)": "the same ID, the same amount AND the same date"; a bank reference alone too: "Same date for all (Rec.)";
   and "Bank IDs only (Rec.)"). The bank *repeats* an id (`repeated`) when the call sees it with a `~dup<n>` anywhere,
   on two ledger postings, or on two lines of one file. The `h:` element is Finzytrack's, made from the line's
   content: two look-alike purchases (the same day, amount and payee) in two statements, or a line the bank
   re-dated, carry one `h:` key, so it is never identical (RT3-1, V4-2). A bank that renumbers its ids per download
   or builds them from the content gives two purchases one id the call cannot see as repeated (the red team's R4):
   the label still says identical, which is why nothing acts on it;
2. **transfer** (ledger only; T11): a posting with no element of its own whose transaction's other leg carries
   another account's key, the same amount, within the narrow window;
3. **same_details**: the same date, the same amount and the same payee, the payees compared as written and not
   empty, whatever the keys ("same date, amount and payee", the owner's "Bank IDs only (Rec.)"; S1510 fix round 7,
   V5-2: from the stated fields, so look-alikes get one label whatever their `h:` ordinal, and a saved line whose
   payee was edited since is no longer said to have the same payee);
4. **same_id**: a shared plain element otherwise (another amount, another date, another payee, an id the bank
   repeats, or a kind that is neither the bank's nor `h:`);
5. **nearby**: the same amount within the narrow window and no shared id.
With it, the shared id's `IdBasis` and its `IdSource`: `bank` when a bank-given kind is among the shared elements,
`content` for Finzytrack's `h:` key, `other` for any other kind (V5-4). Every line with a candidate is the user's to
decide (Import's draft carries `needs: review`); nothing is decided or left out here, and whether a line has a
candidate, its count and its evidence do not depend on any other line's answer nor on the order of lines and files
(each candidate is named by its index, the session's lines by the order the caller gives them). Ties between equal
candidates are broken by the caller's file numbers (Import gives each file its place in the session).

**The list's bound** (`Listing`): at most `MAX_LISTED` candidates: the identical ones first, then the transfer legs,
then the rest by the fewest days apart (on a tie a candidate sharing an id first: those are all read, while a
crowd by amount is read nearest first, so a stronger label among the amount's crowd is never promoted past what was
read; S1510 fix round 7), then the ledger's before the import's, then the date, the file's number and the place;
`total` counts every candidate (those
by amount by bisection, so a crowd is counted, never read); a line with a candidate is never answered None. The ids
are read nearest dates first, at most `ID_SCAN` per id and list: past that (one id on hundreds of postings in two
months) `total` is a lower bound and `total_exact` False. `mark` tells the counted set, with what is said of each of
its candidates, apart from another of the same number: the sum of the candidates' own marks and of the evidence each is
found by (`_told`), taken from the matcher's own answer (S1521 fix round 1): a transfer's other half by prefix sums, so
a crowd is not read for it either (S1517); a candidate sharing an id by its `_evidence`, since those are read. The
rest (`same_details` or `nearby`) follows from the candidate's own date and payee, which its own mark is to stand for:
the caller's to see to, and Import's has a stated limit there (`app.importing.matching`, `_mark`; BL-1569).
`kinds` are the kinds (`kind_of`) of all of them, those not listed too (S1523): the identical ones share an id and are
read; the transfers' other halves are counted by bisection; the others are what is left of `total`. Stated limit: past
`ID_SCAN` (`total_exact` False) not every candidate sharing an id is read, so with some 260 files of one import that
share one id, day and amount, the identical ones past those read are told as a possible duplicate too.

**Reconcile: pairs** (`pair`; ADR-0028: "one-to-one assignment"; "First-match pairing" rejected; A-accounts B.3
"Matching" 1; conventions: "probably the same line" is about pairing): a statement line against the ledger only,
never against other lines. A pair is `matched` on a shared plain element of a bank-given kind that the bank does not
repeat (as `find` sees it: a `~dup<n>`, two postings, two statement lines), with the same amount and date, or a
transfer leg as above ("Bank IDs only" in Reconcile too, S1510 fix round 7, V5-3); `probable` on the same amount
within the narrow window when the payees are at least `Thresholds.payee_alike` alike ("Probably the same line"),
whatever else the two share; `pair_to_check` on a shared plain element otherwise; a pair of the same amount whose
payees are not alike is none (Reconcile's leftover pass looks at it). One to one by a
rank-maximal matching (`_assign`): the most exact pairs, then among those the most transfer pairs, then the most pairs
in all; within a tier the closest dates, then the most alike payees, then the line's order, then the posting's. Each
line reads at most `MAX_PAIRS` candidates of each list (exact ones by element, amount and date; ids within 30 days;
amounts within the narrow window), nearest dates first; where a date holds more than the room left, lines that read
the same list on the same date each take their own turn of it, so a crowd of like lines meets a crowd of like postings
one to one; a crowded line left without a pair is a `pair_to_check` of its best candidate (`Found.shared`).

**Payee likeness** (`likeness`): v0.3's measure (inventory 8.3), the best of four `rapidfuzz` scores (`ratio`,
`partial_ratio`, `token_sort_ratio`, `token_set_ratio`) on the first `LIKENESS_CHARS` characters of the two texts in
lower case, as a whole percent rounded down; 0 when either is empty. `find` computes it for the candidates it lists
(shown, never deciding); `pair` where it orders pairs or decides `probable`.

**Cost:** the candidates are indexed by key and by amount, each in date order, and read by bisection: `find` reads at
most `ID_SCAN` per id and `MAX_LISTED` per amount for each line, `pair` at most `MAX_PAIRS` per list. `stopped` is
asked every `STOP_EVERY` steps; when it answers True the call raises `Stopped`, deciding nothing.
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

from app.domain.money import exact_context, negated, plain

__all__ = [
    "BANK_KINDS",
    "EVIDENCE",
    "ID_SCAN",
    "KINDS",
    "LIKENESS_CHARS",
    "MAX_LISTED",
    "MAX_PAIRS",
    "PAYEE_ALIKE",
    "REFERENCE_KINDS",
    "STOP_EVERY",
    "WIDE_WINDOW_DAYS",
    "WINDOW_DAYS",
    "Basis",
    "Candidate",
    "Evidence",
    "Found",
    "IdBasis",
    "IdSource",
    "Item",
    "Kind",
    "Listing",
    "MatchKind",
    "Seen",
    "Stopped",
    "Thresholds",
    "amount_text",
    "base_of",
    "description_text",
    "element_kind",
    "elements",
    "find",
    "h_element",
    "kind_of",
    "legacy_elements",
    "likeness",
    "line_keys",
    "pair",
    "ref_element",
    "transfer_halves",
]

WIDE_WINDOW_DAYS: Final = 30
"""Days either side of a line within which a shared id is looked for (T20: a matching window)."""
WINDOW_DAYS: Final = 3
"""The narrow window's default (`match_window_days`): days either side for a candidate by amount."""
PAYEE_ALIKE: Final = 80
"""The default "alike" threshold (`payee_alike`), percent: v0.3's fuzzy duplicate threshold (inventory 8.3)."""
REFERENCE_KINDS: Final = frozenset({"upi", "imps", "neft", "rrn"})
"""The bank payment references: a candidate sharing only these is found "by reference"."""
BANK_KINDS: Final = frozenset({"ofx", "email", "upi", "imps", "neft", "rrn"})
"""The element kinds the bank gives (an OFX FITID, an email's Message-ID, a payment reference; a legacy key is read as
one of these kinds): only these make a candidate identical ("Bank IDs only (Rec.)"). Never `h:`, Finzytrack's own."""
STOP_EVERY: Final = 1024
MAX_LISTED: Final = 5
"""The most candidates `find` lists for a line (its `total` counts them all)."""
ID_SCAN: Final = 256
"""The most entries of one id's list `find` reads for a line (past it, `total` is a lower bound)."""
MAX_PAIRS: Final = 16
"""The most candidates `pair` reads of each list for a line."""
LIKENESS_CHARS: Final = 64
"""How many characters of each payee the likeness reads (its cost grows with their product)."""

_REF: Final = re.compile(r"[A-Za-z0-9._/-]+")
_ELEMENT: Final = re.compile(r"v[0-9]+:([^:]+):")
_DUP: Final = re.compile(r"~dup[0-9]+\Z")
_LEGACY_KINDS: Final = frozenset({"ofx", "upi", "imps", "neft", "rrn"})

type Evidence = Literal["identical", "transfer", "same_details", "same_id", "nearby"]
EVIDENCE: Final[tuple[Evidence, ...]] = ("identical", "transfer", "same_details", "same_id", "nearby")
"""The evidence a candidate is found by, strongest first (`find`)."""
type MatchKind = Literal["same_bank_id", "transfer_half", "possible_duplicate"]
"""A kind of match a line has (S1523): an identical candidate, a transfer's other half, or any other candidate."""
KINDS: Final[tuple[MatchKind, ...]] = ("same_bank_id", "transfer_half", "possible_duplicate")
type IdBasis = Literal["key", "legacy", "reference"]
"""What a shared id is: an import key element (`ofx`, `email`, `h`), a legacy key, or a bank reference alone."""
type IdSource = Literal["bank", "content", "other"]
"""Who made a shared id: the bank (a `BANK_KINDS` element among those shared), Finzytrack from the line's content
(`h:`), or neither (V5-4)."""
type Kind = Literal["matched", "probable", "pair_to_check"]
"""A pair's kind (`pair`; JA-16, JB-18, JA-5)."""
type Basis = Literal["key", "legacy", "reference", "amount", "transfer"]
"""Why a pair was found (`pair`): a shared id (as `IdBasis`), the amount and the dates, or the transfer rule."""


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


# --- the values ------------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Item:
    """A statement line, or a line of the import: its date, amount (ledger sign), currency, payee for the likeness,
    and its key elements; `mark` as a `Candidate`'s."""

    day: date
    amount: Decimal
    currency: str
    payee: str
    elements: tuple[str, ...]
    mark: int = 0


@dataclass(frozen=True, slots=True)
class Candidate:
    """A ledger posting on the line's account: `elements` its own (its `import-key`, and the transaction's legacy keys
    when they are this account's), `legacy` those of them that came from legacy keys, `other_leg_keyed` when another
    leg of its transaction carries another account's key (the transfer rule). `mark`: a number that is to stand for it
    with its date, amount and payee, given by the caller, so a line's `Listing.mark` tells one set of candidates from
    another; what a line shares with it is told beside it (`_told`)."""

    day: date
    amount: Decimal
    currency: str
    payee: str
    elements: frozenset[str]
    legacy: frozenset[str] = frozenset()
    other_leg_keyed: bool = False
    mark: int = 0

    @property
    def other_half(self) -> bool:
        """The transfer rule: no element of its own, and another account's key on another leg."""
        return not self.elements and self.other_leg_keyed


@dataclass(frozen=True, slots=True)
class Seen:
    """One candidate of a line (`find`): a ledger posting (`against: ledger`, `target` its index) or a line of another
    file of the import (`against: session`, `target` its index in the lines), with its evidence: what it is found by,
    the shared id's kind and who made it (None when no id is shared), whether the bank repeats that id, whether the
    amount is the same, the days apart and how alike the payees are (a whole percent)."""

    against: Literal["ledger", "session"]
    target: int
    evidence: Evidence
    shared_id: IdBasis | None
    id_source: IdSource | None
    id_repeated: bool
    same_amount: bool
    days_apart: int
    likeness: int


@dataclass(frozen=True, slots=True)
class Listing:
    """A line's candidates (`find`): at most `MAX_LISTED`, the strongest evidence first; `total` counts them all, a
    lower bound when `total_exact` is False (the module's docstring); `mark` is the sum over those counted, the ones
    not listed too, of their marks and of what each is found by (S1517; the module's docstring); `kinds` the kinds of
    match among those counted, in `KINDS`' order (S1523)."""

    candidates: tuple[Seen, ...]
    total: int
    total_exact: bool
    mark: int
    kinds: tuple[MatchKind, ...]

    @property
    def strongest(self) -> Evidence:
        """The strongest evidence among the listed candidates (`EVIDENCE`'s order)."""
        return EVIDENCE[min(EVIDENCE.index(s.evidence) for s in self.candidates)]


@dataclass(frozen=True, slots=True)
class Found:
    """A statement line's pair (`pair`): `target` indexes the ledger candidates. `shared`: the line got no pair of
    its own in a crowd, so it is a pair to check against its best candidate, which another line holds."""

    kind: Kind
    target: int
    days_apart: int
    likeness: int
    basis: Basis
    shared: bool = False


class _Steps:
    def __init__(self, stopped: Callable[[], bool] | None) -> None:
        self._stopped = stopped
        self._n = 0

    def tick(self) -> None:
        self._n += 1
        if self._stopped is not None and self._n % STOP_EVERY == 0 and self._stopped():
            raise Stopped


def _apart(a: date, b: date) -> int:
    """Whole days between two dates, either order."""
    return _gap(a.toordinal(), b.toordinal())


def _gap(a: int, b: int) -> int:
    """Days between two day numbers, either order."""
    return max(a, b) - min(a, b)


# --- the indexes -----------------------------------------------------------------------------------------------------


class _List:
    """Candidates of one list in date order (the import's lines: then file order): `codes[k]` is `day * width +
    file`; `marks[k]` is the sum over the first k of their marks, a transfer's other half told apart (`_told`)."""

    __slots__ = ("codes", "idx", "marks")

    def __init__(self) -> None:
        self.codes: list[int] = []
        self.idx: list[int] = []
        self.marks: list[int] = [0]


class _Pool:
    """The candidates indexed: the exact lists by `(currency, plain element, amount)`, the id lists by `(currency,
    plain element)`, the amount lists by `(currency, amount, window)` (`windows[j]`, the candidate's own narrow
    window: 0 for the ledger's, whose reader's window decides) and the transfer legs' by `(currency, amount)`. With
    `files`, codes order by date then file."""

    def __init__(
        self, cands: Sequence[Candidate], files: Sequence[int] | None, windows: Sequence[int] | None = None
    ) -> None:
        self.cands = cands
        self.windows = windows if windows is not None else [0] * len(cands)
        self.spans = sorted(set(self.windows))
        self.plains = [frozenset(e for e in c.elements if _plain(e)) for c in cands]
        self.width = 1 if files is None else max(files, default=0) + 1
        self.codes = [c.day.toordinal() * self.width + (0 if files is None else files[j]) for j, c in enumerate(cands)]
        self.exact: dict[tuple[str, str, Decimal], _List] = {}
        self.ids: dict[tuple[str, str], _List] = {}
        self.amounts: dict[tuple[str, Decimal, int], _List] = {}
        self.transfers: dict[tuple[str, Decimal], _List] = {}
        for code, j in sorted((code, j) for j, code in enumerate(self.codes)):
            c = cands[j]
            for e in self.plains[j]:
                _put(self.exact.setdefault((c.currency, e, c.amount), _List()), code, j)
                _put(self.ids.setdefault((c.currency, e), _List()), code, j)
            amounts = self.amounts.setdefault((c.currency, c.amount, self.windows[j]), _List())
            _put(amounts, code, j)
            amounts.marks.append(amounts.marks[-1] + c.mark + (_told(c, "transfer") if c.other_half else 0))
            if c.other_half:
                _put(self.transfers.setdefault((c.currency, c.amount), _List()), code, j)


def kind_of(evidence: Evidence) -> MatchKind:
    """The kind of match each evidence is of (A-import, "Finance meaning": "Otherwise a possible duplicate")."""
    match evidence:
        case "identical":
            return "same_bank_id"
        case "transfer":
            return "transfer_half"
        case "same_details" | "same_id" | "nearby":
            return "possible_duplicate"


def _told(c: Candidate, *said: object) -> int:
    """What a `Listing.mark` holds of `c` beside its own mark: a digest of it and of what it is found by."""
    return int.from_bytes(hashlib.sha256(repr((c.mark, said)).encode()).digest())


def _put(lst: _List, code: int, j: int) -> None:
    lst.codes.append(code)
    lst.idx.append(j)


def _span(lst: _List, first: int, last: int, lo: int, hi: int) -> tuple[int, int]:
    """The positions in `[lo, hi)` whose codes are in `[first, last)`."""
    a = bisect_left(lst.codes, first, lo, hi)
    return a, bisect_left(lst.codes, last, a, hi)


# --- Import: each line's candidates ----------------------------------------------------------------------------------


def find(
    lines: Sequence[Item],
    ledger: Sequence[Candidate],
    *,
    files: Sequence[int] | None = None,
    thresholds: Thresholds = Thresholds(),  # noqa: B008 (frozen)
    windows: Sequence[int] | None = None,
    stopped: Callable[[], bool] | None = None,
) -> list[Listing | None]:
    """Each line's candidates with their evidence, or None when it has none (the module's docstring). `files[i]`
    names the file line i came from: the lines of other files are candidates too, never those of its own; each
    file's lines come in their file's order. Without `files` only the ledger is read. `windows[i]`: line i's narrow
    window (its file's rule key), each from 0 to `WIDE_WINDOW_DAYS`; without it every line takes
    `thresholds.window_days`."""
    if windows is None:
        windows = [thresholds.window_days] * len(lines)
    elif len(windows) != len(lines) or not all(0 <= w <= WIDE_WINDOW_DAYS for w in windows):
        msg = f"windows must give each line a window from 0 to {WIDE_WINDOW_DAYS}"
        raise ValueError(msg)
    steps = _Steps(stopped)
    pools: list[tuple[_Pool, Literal["ledger", "session"]]] = [(_Pool(ledger, None), "ledger")]
    if files is not None:
        own = [Candidate(x.day, x.amount, x.currency, x.payee, frozenset(x.elements), mark=x.mark) for x in lines]
        pools.append((_Pool(own, files, windows), "session"))
    repeated = _repeated(lines, files, ledger)
    return [_listing(i, x, files, pools, repeated, windows[i], steps) for i, x in enumerate(lines)]


def _repeated(lines: Sequence[Item], files: Sequence[int] | None, ledger: Sequence[Candidate]) -> frozenset[str]:
    """The plain elements the bank repeats, as far as the call sees: held with a `~dup<n>` anywhere, by two ledger
    postings, or by two lines of one file (identical evidence never rests on them)."""
    out: set[str] = set()
    seen: Counter[tuple[int, str]] = Counter()
    for i, x in enumerate(lines):
        for e in x.elements:
            if not _plain(e):
                out.add(base_of(e))
            else:
                seen[(0 if files is None else files[i], e)] += 1
    for c in ledger:
        for e in c.elements:
            if not _plain(e):
                out.add(base_of(e))
            else:
                seen[(-1, e)] += 1
    out.update(e for (_f, e), n in seen.items() if n > 1)
    return frozenset(out)


def _listing(
    i: int,
    x: Item,
    files: Sequence[int] | None,
    pools: Sequence[tuple[_Pool, Literal["ledger", "session"]]],
    repeated: frozenset[str],
    window: int,
    steps: _Steps,
) -> Listing | None:
    at = x.day.toordinal()
    plains = frozenset(e for e in x.elements if _plain(e))
    exact = True
    by_amount = mark = 0
    gathered: list[tuple[tuple[int, int, int, int, int, int], Seen]] = []
    halves = 0  # the transfers' other halves, all of them among `by_amount`
    extra = 0  # candidates by id alone: another amount, or past the narrow window
    for k, (pool, side) in enumerate(pools):
        own = None if side == "ledger" or files is None else files[i]
        got: dict[int, int] = {}
        for e in sorted(plains):
            if (ids := pool.ids.get((x.currency, e))) is not None:
                exact &= not _nearest(ids, at, WIDE_WINDOW_DAYS, pool.width, own, got, ID_SCAN, steps)
        if (legs := pool.transfers.get((x.currency, x.amount))) is not None:
            halves += _within(legs, at, window, pool.width)
            _nearest(legs, at, window, pool.width, own, got, MAX_LISTED, steps)
        for theirs in pool.spans:  # the pair's window: the wider of the line's and the candidate's (the ledger's: 0)
            if (amounts := pool.amounts.get((x.currency, x.amount, theirs))) is not None:
                wider = max(window, theirs)
                counted, marks = _count(amounts, at, wider, pool.width, own)
                by_amount, mark = by_amount + counted, mark + marks
                _nearest(amounts, at, wider, pool.width, own, got, MAX_LISTED, steps)
        for j, days in got.items():
            steps.tick()
            c = pool.cands[j]
            evidence, basis, source, rep = _evidence(x, plains, c, pool.plains[j], repeated, ledger=side == "ledger")
            if not (c.amount == x.amount and days <= max(window, pool.windows[j])):
                extra, mark = extra + 1, mark + c.mark
            if basis is not None:
                mark += _told(c, evidence, basis, source, rep)
            key = (_order(evidence), days, basis is None, k, pool.codes[j], j)
            gathered.append((key, Seen(side, j, evidence, basis, source, rep, c.amount == x.amount, days, -1)))
    if not gathered:
        return None
    gathered.sort(key=lambda g: g[0])
    listed = tuple(
        Seen(
            s.against, s.target, s.evidence, s.shared_id, s.id_source, s.id_repeated, s.same_amount, s.days_apart, alike
        )
        for _key, s in gathered[:MAX_LISTED]
        for alike in (likeness(x.payee, pools[0 if s.against == "ledger" else 1][0].cands[s.target].payee),)
    )
    total = by_amount + extra
    same = sum(s.evidence == "identical" for _key, s in gathered)
    of: dict[MatchKind, int] = {
        "same_bank_id": same,
        "transfer_half": halves,
        "possible_duplicate": total - same - halves,
    }
    return Listing(listed, total, exact, mark, tuple(k for k in KINDS if of[k]))


def _order(evidence: Evidence) -> int:
    """Identical first, then a transfer leg, then the rest by days apart (`_listing`'s key)."""
    return min(EVIDENCE.index(evidence), 2)


def _evidence(
    x: Item, plains: frozenset[str], c: Candidate, theirs: frozenset[str], repeated: frozenset[str], *, ledger: bool
) -> tuple[Evidence, IdBasis | None, IdSource | None, bool]:
    """What candidate `c` is found by (the module's docstring), with the shared id's kind, who made it and whether
    the bank repeats it. `c` was read from a list of the line's currency within its window (a shared id's 30 days, the
    amount's narrow window): each window lives in its read alone."""
    same_day = c.amount == x.amount and c.day == x.day
    details = same_day and x.payee != "" and x.payee == c.payee
    shared = plains & theirs
    if not shared:
        if ledger and c.other_half:
            return "transfer", None, None, False
        return ("same_details" if details else "nearby"), None, None, False
    kinds = {element_kind(e) for e in shared}
    basis: IdBasis = ("legacy" if shared <= c.legacy else "key") if kinds - REFERENCE_KINDS else "reference"
    bank = [e for e in shared if element_kind(e) in BANK_KINDS]
    source: IdSource = "bank" if bank else "content" if "h" in kinds else "other"
    if same_day and any(e not in repeated for e in bank):
        return "identical", basis, source, False
    return ("same_details" if details else "same_id"), basis, source, shared <= repeated


def _nearest(
    lst: _List, at: int, days: int, width: int, own: int | None, out: dict[int, int], limit: int, steps: _Steps
) -> bool:
    """Up to `limit` entries of `lst` within `days` of day `at` that are not in `out` and not of file `own` into `out`
    (index -> days apart), nearest dates first (the earlier date first, then the file, then the place). Answers
    whether such an entry was left unread."""
    lo = bisect_left(lst.codes, (at - days) * width)
    hi = bisect_left(lst.codes, (at + days + 1) * width, lo)
    if lo == hi:
        return False
    took = 0
    for apart in range(days + 1):
        for d in (at,) if apart == 0 else (at - apart, at + apart):
            a, b = _span(lst, d * width, (d + 1) * width, lo, hi)
            if a == b:
                continue
            spans = (
                [(a, b)]
                if own is None
                else [
                    _span(lst, d * width, d * width + own, a, b),
                    _span(lst, d * width + own + 1, (d + 1) * width, a, b),
                ]
            )
            for first, last in spans:
                for p in range(first, last):
                    j = lst.idx[p]
                    if j in out:
                        continue
                    if took == limit:
                        return True
                    steps.tick()
                    out[j] = apart
                    took += 1
    return False


def _within(lst: _List, at: int, days: int, width: int) -> int:
    """How many entries of `lst` are within `days` of day `at` (by bisection)."""
    lo = bisect_left(lst.codes, (at - days) * width)
    return bisect_left(lst.codes, (at + days + 1) * width, lo) - lo


def _count(lst: _List, at: int, days: int, width: int, own: int | None) -> tuple[int, int]:
    """How many entries of `lst` are within `days` of day `at`, none of file `own`, and the sum of their marks (by
    bisection)."""
    lo = bisect_left(lst.codes, (at - days) * width)
    hi = bisect_left(lst.codes, (at + days + 1) * width, lo)
    n, mark = hi - lo, lst.marks[hi] - lst.marks[lo]
    if own is not None and n:
        for d in range(at - days, at + days + 1):
            a, b = _span(lst, d * width + own, d * width + own + 1, lo, hi)
            n, mark = n - (b - a), mark - (lst.marks[b] - lst.marks[a])
    return n, mark


# --- Reconcile: one pair per line, against the ledger only ----------------------------------------------------------

_EXACT, _TRANSFER, _POSSIBLE = 0, 1, 2


@dataclass(slots=True)
class _Edge:
    line: int
    target: int  # a ledger candidate's index
    tier: int  # _EXACT, _TRANSFER or _POSSIBLE (a probable pair or a pair to check)
    kind: Kind
    basis: Basis
    days: int
    alike: int = -1  # computed only when it decides an order, or for the answer (`_Likeness`)


class _Likeness:
    """Each pair's likeness, computed once and only when asked."""

    def __init__(self, lines: Sequence[Item], targets: Sequence[Candidate]) -> None:
        self._lines = lines
        self._targets = targets

    def of(self, e: _Edge) -> int:
        if e.alike < 0:
            e.alike = likeness(self._lines[e.line].payee, self._targets[e.target].payee)
        return e.alike


def pair(
    lines: Sequence[Item],
    ledger: Sequence[Candidate],
    *,
    thresholds: Thresholds = Thresholds(),  # noqa: B008 (frozen)
    stopped: Callable[[], bool] | None = None,
) -> list[Found | None]:
    """Each statement line's pair among the ledger postings, one to one, or None (the module's docstring)."""
    steps = _Steps(stopped)
    pool = _Pool(ledger, None)
    alike = _Likeness(lines, ledger)
    edges, crowded = _pair_edges(lines, pool, thresholds, _repeated(lines, None, ledger), steps)
    out: list[Found | None] = [None] * len(lines)
    for e in _assign(edges, alike, steps):
        out[e.line] = Found(e.kind, e.target, e.days, alike.of(e), e.basis)
    best: dict[int, _Edge] = {}
    for e in edges:  # a crowded line left over: a pair to check against its best candidate
        if out[e.line] is None and e.line in crowded:
            held = best.get(e.line)
            if held is None or _rank(e, alike) < _rank(held, alike):
                best[e.line] = e
    for line, e in best.items():
        out[line] = Found("pair_to_check", e.target, e.days, alike.of(e), e.basis, shared=True)
    return out


def _rank(e: _Edge, alike: _Likeness) -> tuple[int, int, int, int]:
    return (e.tier, e.days, -alike.of(e), e.target)


def _lists(pool: _Pool, x: Item, plains: frozenset[str], t: Thresholds) -> Iterator[tuple[_List, int]]:
    """The lists line `x` reads for `pair`, each with the days either side it reads."""
    for e in sorted(plains):
        if (got := pool.exact.get((x.currency, e, x.amount))) is not None:
            yield got, 0
        if (got := pool.ids.get((x.currency, e))) is not None:
            yield got, WIDE_WINDOW_DAYS
    if (got := pool.amounts.get((x.currency, x.amount, 0))) is not None:
        yield got, t.window_days


def _pair_edges(
    lines: Sequence[Item], pool: _Pool, t: Thresholds, repeated: frozenset[str], steps: _Steps
) -> tuple[list[_Edge], set[int]]:
    """The pairs each line makes, at most `MAX_PAIRS` per list it reads, and the lines that had more candidates in a
    list than they read."""
    edges: list[_Edge] = []
    crowded: set[int] = set()
    turns: Counter[tuple[int, int]] = Counter()
    for i, x in enumerate(lines):
        at = x.day.toordinal()
        plains = frozenset(e for e in x.elements if _plain(e))
        near: dict[int, int] = {}
        for lst, days in _lists(pool, x, plains, t):
            key = (id(lst), at)
            turn = turns[key]
            turns[key] = turn + 1
            if _read(lst, at, days, turn, near):
                crowded.add(i)
        for j in sorted(near):
            steps.tick()
            if (e := _edge(i, x, plains, j, pool, t, repeated)) is not None:
                edges.append(e)
    return edges, crowded


def _read(lst: _List, at: int, days: int, turn: int, out: dict[int, int]) -> bool:
    """A ledger list's candidates within `days` of day `at` into `out` (index -> days apart): all of them when they
    are at most `MAX_PAIRS`, else nearest dates first, the date that overflows the room taken from this line's `turn`
    on. Answers whether there were more than it read."""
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


def _take(lst: _List, spans: Sequence[tuple[int, int]], room: int, turn: int, apart: int, out: dict[int, int]) -> int:
    """At most `room` entries of the spans (one block) into `out` at `apart` days: all when they fit, else `room` in a
    row from `turn * room` on, round the block, so lines that read the same block in turn take different entries.
    Answers how many it took."""
    size = sum(b - a for a, b in spans)
    if size == 0:
        return 0
    start = 0 if size <= room else (turn * room) % size
    took = 0
    for q in range(min(size, room)):
        k = (start + q) % size
        for a, b in spans:
            if k < b - a:
                out[lst.idx[a + k]] = apart
                took += 1
                break
            k -= b - a
    return took


def _edge(
    i: int, x: Item, plains: frozenset[str], j: int, pool: _Pool, t: Thresholds, repeated: frozenset[str]
) -> _Edge | None:
    c = pool.cands[j]
    days = _apart(x.day, c.day)
    same = c.amount == x.amount
    shared = plains & pool.plains[j]
    basis: Basis | None = None
    if shared:  # read within the wide window (the id lists)
        strong = any(element_kind(e) not in REFERENCE_KINDS for e in shared)
        basis = ("legacy" if shared <= c.legacy else "key") if strong else "reference"
        if same and days == 0 and any(element_kind(e) in BANK_KINDS and e not in repeated for e in shared):
            return _Edge(i, j, _EXACT, "matched", basis, days)
        if not (same and days <= t.window_days):  # past the amount's narrow window: the id alone
            return _Edge(i, j, _POSSIBLE, "pair_to_check", basis, days)
    elif not same:  # read within the narrow window (the amount lists)
        return None
    if c.other_half:
        return _Edge(i, j, _TRANSFER, "matched", "transfer", days)
    alike = likeness(x.payee, c.payee)
    if alike >= t.payee_alike:
        return _Edge(i, j, _POSSIBLE, "probable", "amount", days, alike)
    return None if basis is None else _Edge(i, j, _POSSIBLE, "pair_to_check", basis, days, alike)


# --- one to one: a rank-maximal matching ----------------------------------------------------------------------------


def _ranked(edges: list[_Edge], alike: _Likeness) -> list[_Edge]:
    """The order of pairs: the tier, the closest dates, the most alike payees, the line, the candidate. The likeness
    is computed only where it orders pairs that share a line or a candidate."""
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
    """One to one: a rank-maximal matching (Irving, Kavitha, Mehlhorn, Michail and Paluch, "Rank-maximal matchings",
    2006): the most exact pairs, then, among those, the most transfer pairs, then the most pairs. Each tier is first
    taken greedily in `_ranked`'s order, then augmented to a maximum (Hopcroft-Karp); between tiers, the alternating
    labels say which lines and candidates every maximum keeps matched, and the next tier may not take them nor the
    pairs no maximum uses."""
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
    thresholds: Thresholds = Thresholds(),  # noqa: B008 (frozen)
    *,
    stopped: Callable[[], bool] | None = None,
) -> list[tuple[int, ...]]:
    """The direct transfer's other halves within one import (A-import Flow 2, T1; D7), as candidates: line `b` lists
    line `a` when `a`'s category names `b`'s account, the amounts are opposite, in one currency, and the dates within
    the narrow window; nearest dates first, then the line's order. Each line is the user's to decide, never paired
    (owner, 2026-12-27: "Show, don't pair (Rec.)"). `accounts[i]` is line i's anchor account, `categories[i]` the
    accounts its other postings name. Its cost grows with the square of the lines: `stopped` as in `find`."""
    steps = _Steps(stopped)
    out: list[list[tuple[int, int]]] = [[] for _ in lines]
    for a, line_a in enumerate(lines):
        opposite = negated(line_a.amount)  # exact: a minus sign rounds at 28 digits (INV-06)
        for b, line_b in enumerate(lines):
            steps.tick()
            if a == b or accounts[b] not in categories[a] or line_a.currency != line_b.currency:
                continue
            days = _apart(line_a.day, line_b.day)
            if line_b.amount == opposite and days <= thresholds.window_days:
                out[b].append((days, a))
    return [tuple(a for _days, a in sorted(found)) for found in out]
