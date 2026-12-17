"""Compare the legacy app's actual change with the intended change, and tag every divergence (ADR-0014).

Classes: I2 (entries of files reached only through a glob copied into the root), I3 (plugin- or pad-generated
entries persisted, or a plugin's change to an entry), I10
(elided amounts or `{}` baked in as Beancount booked them; comments lost), M28 (metadata contract: legacy machinery
keys instead of v0.4's, on entries the mutator creates), FIX-L3-02 (a `@@` total written as exactly the legacy's rounded
unit price; a lot's label dropped), FIX-L3-05 (the written decimal scale changed,
`10` → `10.00`), FIX-L3-15 (typed metadata written as strings), CUSTOM-ACCT (an account value of a `custom` entry
written as a quoted string).

An entry the legacy wrote differently is paired with the entry it should have been, and tagged with the smallest set
of classes whose erasers make the two equal ("I10+M28"). Each pairing allows only the erasers that can apply to it:
an untargeted entry may differ only by what the load made of it, booking's fills (I10) or a plugin's change (I3), each
checked against Beancount's own load; M28 applies only to entries the mutator creates. A new Beancount error after
the write that the intended ledger has new too is the intended change's own (ADR-0014 amendment of 2026-12-17); any
other is explained only by undoing its tagged causes (below; BL-0047). A class the mutator's intent-table row does not
name blocks too (`restricted`, applied by the harness). Anything else is UNEXPLAINED (an unexpected
change) or NOT_APPLIED (an intended change that did not happen); either blocks promotion.

The parsed comparison cannot see a change of money that leaves every entry as written: Beancount sorts entries by
date, kind and line number, across files, so a reprint that moves lines can make a reduction take another lot and
change a realized gain (S0122 verifier F1). `booked` (BL-0275) therefore compares Beancount's booked result of the
intended ledger with the legacy's: per entry, the lots each reduction took and the amounts booking filled in
(generated entries too); and over the whole result, each account's end inventory per currency, lots included, with
no entry left out.

A class explains a booked difference only by undoing its own cause (ADR-0014 amendment of 2026-11-16): when the
booked results differ and the parsed comparison tagged divergences with classes, each tagged cause is undone on the
legacy's parsed result (`Undo`: I2's copies taken out, or moved back to their place; I3's persisted entries taken
out; for every other class, the written entry with its eraser's change applied), that is booked again with
Beancount's own steps, and only an exact match with the intended booked result explains the difference. Whatever is
left is UNEXPLAINED. No class hides a booked difference by being present.

New Beancount errors (`errors_after_undo`): an error of the legacy's result that the source did not have, and that
the reference (the intended ledger) has new too, is the intended change's own and no divergence, counted as often as
the reference has it new (ADR-0014 amendment of 2026-12-17: a balance check that does not agree, a pad not used).
Every other new error follows the rule above (BL-0047, S0164; ADR-0014 amendment of 2026-11-28): it is explained only
when, with the tagged causes undone and the result booked again, the errors are exactly the reference's and the undo
itself took every such error away; it is then tagged with the smallest set of the classes undone that does so. The
shape it serves: a rename on a glob-include ledger leaves the old account name in the glob-reached file the legacy
never rewrites ("Invalid reference to unknown account"), and I2's undo puts the renamed entry back there. Otherwise
it is UNEXPLAINED.
"""

from __future__ import annotations

import itertools
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from beancount import loader
from beancount.core import account as bc_account
from beancount.core import data
from beancount.core.number import MISSING
from beancount.core.position import Cost, CostSpec
from beancount.parser import printer

from model import Expected, intended_entries, placed
from semantic_diff import (LedgerSet, LoadFacts, Parsed, at_kind, book, booked_of, canonical_key, diff, error_key, location,
                           strip_location)

BLOCKING = frozenset({"UNEXPLAINED", "NOT_APPLIED"})
# ADR-0026: what the legacy app writes that v0.4 does not, and what v0.4 writes instead.
LEGACY_KEYS = frozenset({"id", "content_hash", "source_account", "external_id", "external_id_type", "source_rule",
                         "status", "import-batch"})
V04_KEYS = frozenset({"import-key", "txn-date", "original", "statement-amount"})
M28_RENAMES = {"interest_rate": "interest-rate", "maturity_date": "maturity-date", "interest_account": "interest-account",
               "dividend_of": "dividend-of", "fetch_symbol": "fetch-symbol", "issue_date": "issue-date"}


def legacy_unit_price(units: Decimal, total: Decimal) -> Decimal:
    """The unit price the legacy commit endpoint writes for `units @@ total`: the fewest decimal places (2 to 28) with
    |units × price − total| < 0.005, else the full quotient (legacy app/api/routers/importer/transaction.py). Used only
    to recognise that rule's output, never as a tolerance of ours (INV-02)."""
    units = abs(units)
    raw = total / units
    for places in range(2, 29):
        q = raw.quantize(Decimal(10) ** -places)
        if abs(units * q - total) < Decimal("0.005"):
            return q
    return raw


@dataclass(frozen=True)
class Ctx:
    """What an eraser may know about the entry *x* the legacy should have written: its booked form (an untargeted
    entry's in the source's load; an intended entry's in the reference, the intended ledger booked by Beancount)
    and its `@@` postings."""
    booked: Any | None = None
    totals: dict[int, Decimal] = field(default_factory=dict)  # posting index → its `@@` total as written


Pair = tuple[Any, Any]


def _unset(v: Any) -> bool:  # identity only: Beancount's Amount.__eq__ fails on None and MISSING
    return v is None or v is MISSING


def _map_meta(entry: Any, fn: Callable[[dict[str, Any]], dict[str, Any]]) -> Any:
    entry = entry._replace(meta=fn(dict(entry.meta or {})))
    if isinstance(entry, data.Transaction):
        entry = entry._replace(postings=[p._replace(meta=fn(dict(p.meta or {})) or None) for p in entry.postings])
    return entry


def _all_keys(entry: Any) -> set[str]:
    keys = set(entry.meta or {})
    for p in getattr(entry, "postings", ()):
        keys |= set(p.meta or {})
    return keys


def erase_m28(x: Any, y: Any, ctx: Ctx) -> Pair:
    """v0.4 keys the legacy app did not write are dropped from *x*; legacy machinery keys v0.4 does not write are
    dropped from *y*; the renamed vocabulary is compared under its new name. A key both sides carry stays compared."""
    on_x, on_y = _all_keys(x), _all_keys(y)
    x = _map_meta(x, lambda m: {k: v for k, v in m.items() if not (k in V04_KEYS and k not in on_y)})
    y = _map_meta(y, lambda m: {M28_RENAMES.get(k, k): v for k, v in m.items() if not (k in LEGACY_KEYS and k not in on_x)})
    if isinstance(x, data.Transaction) and isinstance(y, data.Transaction):
        # v0.4 writes `memo` only when it differs from the narration; the legacy app writes it whenever given.
        y = _map_meta(y, lambda m: {k: v for k, v in m.items() if not (k == "memo" and v == y.narration and "memo" not in (x.meta or {}))})
    return x, y


def _stringify(meta: dict[str, Any]) -> dict[str, Any]:
    return {k: (v if k in ("filename", "lineno") else str(v)) for k, v in meta.items()}


def erase_l3_15(x: Any, y: Any, ctx: Ctx) -> Pair:
    return _map_meta(x, _stringify), _map_meta(y, _stringify)


def _postings_pairwise(x: Any, y: Any, fn: Callable[[int, Any, Any], Pair]) -> Pair:
    if not (isinstance(x, data.Transaction) and isinstance(y, data.Transaction)) or len(x.postings) != len(y.postings):
        return x, y
    pairs = [fn(i, px, py) if px.account == py.account else (px, py) for i, (px, py) in enumerate(zip(x.postings, y.postings))]
    return x._replace(postings=[p for p, _ in pairs]), y._replace(postings=[q for _, q in pairs])


def erase_l3_02(x: Any, y: Any, ctx: Ctx) -> Pair:
    def fix(i: int, px: Any, py: Any) -> Pair:
        if i in ctx.totals and not (_unset(px.price) or _unset(py.price) or _unset(px.units) or _unset(py.units)) \
                and px.units == py.units and px.price.currency == py.price.currency \
                and py.price.number == legacy_unit_price(px.units.number, ctx.totals[i]):
            py = py._replace(price=px.price)
        if isinstance(px.cost, CostSpec) and isinstance(py.cost, CostSpec) and px.cost.label is not None \
                and py.cost == px.cost._replace(label=None):
            py = py._replace(cost=px.cost)  # the legacy edit payload carries no lot label; everything else kept
        return px, py
    return _postings_pairwise(x, y, fix)


def erase_l3_05(x: Any, y: Any, ctx: Ctx) -> Pair:
    """Numerically equal amounts written at another scale (`10` → `10.00`)."""
    def fix(i: int, px: Any, py: Any) -> Pair:
        for name in ("units", "price"):
            a, b = getattr(px, name), getattr(py, name)
            if not (_unset(a) or _unset(b)) and isinstance(a.number, Decimal) and isinstance(b.number, Decimal) \
                    and a.number == b.number and a.currency == b.currency:
                py = py._replace(**{name: a})
        return px, py
    return _postings_pairwise(x, y, fix)


def _as_spec(cost: Cost) -> CostSpec:
    return CostSpec(cost.number, None, cost.currency, cost.date, cost.label, False)


def _booked_by_account(x: Any, booked: Any) -> list[Any] | None:
    """Each posting of *x* with the booked posting that is the same account's same place in *booked*, or None when the
    two do not have the same postings per account. Beancount's booking regroups an entry's postings by currency, so the
    booked posting at index i is not always posting i (S0161, the M1b finance red team F1: a bake that swapped two
    lots between postings was accepted as I10)."""
    if not (isinstance(booked, data.Transaction) and len(booked.postings) == len(x.postings)):
        return None
    by_account: dict[str, list[Any]] = {}
    for pb in booked.postings:
        by_account.setdefault(pb.account, []).append(pb)
    seen: dict[str, int] = {}
    out = []
    for px in x.postings:
        k = seen.get(px.account, 0)
        same = by_account.get(px.account, [])
        if k >= len(same):
            return None
        seen[px.account] = k + 1
        out.append(same[k])
    return out


def erase_i10(x: Any, y: Any, ctx: Ctx) -> Pair:
    """Where *x* left something for Beancount to fill (elided units, `{}`), accept what the legacy app wrote only if
    it is exactly what Beancount booked for *x* (`ctx.booked`: for an intended entry, the reference's booking).
    Without a booked form nothing is accepted: Beancount's tolerance loads a filled number that is off by less than
    it (`-10.54` for `-10.5`) with no error, so no other check would see it (S0124 verifier F1). A cost spec is
    accepted as written with what booking filled in (a lot's date, a `{}` reduction's lot) only when it is exactly the
    booked lot, on an intended entry too (S0160: a rename's replacement `{1.00 USD}` written `{1.00 USD, 2020-04-15}`;
    the reference books the intended entry, so a stale or wrong lot does not match). The booked posting is the same
    account's same place (`_booked_by_account`), and a lot is taken from it only when its booked units are the written
    ones (S0161, M1b finance red team F1). **Limit:** booking regroups by currency inside one account too, so a correct
    bake of two reductions in one account with different currencies, written in the other order, is not accepted
    (UNEXPLAINED: a false alarm, never a false acceptance)."""
    if not isinstance(x, data.Transaction):
        return x, y
    booked = _booked_by_account(x, ctx.booked)

    def fix(i: int, px: Any, py: Any) -> Pair:
        pb = booked[i] if booked is not None else None
        wrote = py.units
        if px.units is MISSING or (not _unset(px.units) and px.units.number is MISSING):
            if pb is not None and not _unset(pb.units) and not _unset(py.units) and pb.units == py.units:
                py = py._replace(units=px.units)
        if isinstance(px.cost, CostSpec) and px.cost != py.cost and isinstance(py.cost, CostSpec) \
                and pb is not None and isinstance(pb.cost, Cost) and _as_spec(pb.cost) == py.cost \
                and pb.units == wrote:  # the booked lot of this very posting, not another one's of its account
            py = py._replace(cost=px.cost)
        return px, py
    return _postings_pairwise(x, y, fix)


def erase_i3(x: Any, y: Any, ctx: Ctx) -> Pair:
    """The legacy writes the entries of its full load, so a plugin's change to an entry lands in the file (a tag, a
    posting; S0160). Accepted only when the written entry is exactly *x* as the load gave it (`ctx.booked`: an
    untargeted entry's in the source's load, an intended entry's in the reference, plugins run); its undo is *x*,
    which the next load changes again. Tried after I10, so an entry that differs only by what booking filled in
    stays I10."""
    if ctx.booked is not None and canonical_key(ctx.booked) == canonical_key(y):
        return x, x
    return x, y


def erase_custom_acct(x: Any, y: Any, ctx: Ctx) -> Pair:
    """On some runs the legacy writes an account value of a `custom` entry as a quoted string of the same account
    (`custom "budget" Expenses:Rent` → `"Expenses:Rent"`): Beancount's printer writes it bare only when its type `is`
    `account.TYPE`, compared by identity (S0160; ADR-0014 amendment of 2026-11-26). Only that direction, only the
    same text; the undo puts the account back."""
    if not (isinstance(x, data.Custom) and isinstance(y, data.Custom)) or len(x.values) != len(y.values):
        return x, y
    values = [vx if vx.dtype is bc_account.TYPE and vy.dtype is str and vy.value == vx.value else vy
              for vx, vy in zip(x.values, y.values)]
    return x, y._replace(values=values)


ERASERS: dict[str, Callable[[Any, Any, Ctx], Pair]] = {
    "I10": erase_i10, "I3": erase_i3, "M28": erase_m28, "FIX-L3-02": erase_l3_02, "FIX-L3-05": erase_l3_05,
    "FIX-L3-15": erase_l3_15, "CUSTOM-ACCT": erase_custom_acct,
}
UNTARGETED = ("I10", "I3", "CUSTOM-ACCT")  # a full rewrite may only re-print what the load made of the entry
REPLACED = ("I10", "I3", "FIX-L3-02", "FIX-L3-05", "FIX-L3-15", "CUSTOM-ACCT")  # an entry the legacy payload carried
CREATED = REPLACED + ("M28",)  # an entry the mutator creates


def _same_slot(x: Any, y: Any) -> bool:
    return type(x) is type(y) and x.date == y.date


def _combo(x: Any, y: Any, allowed: tuple[str, ...], ctx: Ctx) -> tuple[str, ...] | None:
    if not _same_slot(x, y):
        return None
    for size in range(1, len(allowed) + 1):
        for combo in itertools.combinations(allowed, size):
            a, b = x, y
            for name in combo:
                a, b = ERASERS[name](a, b, ctx)
            if canonical_key(a) == canonical_key(b):
                return combo
    return None


def explain(x: Any, y: Any, allowed: tuple[str, ...] = tuple(ERASERS), ctx: Ctx = Ctx()) -> str | None:
    """The smallest set of allowed classes whose erasers make intended entry *x* and written entry *y* equal."""
    combo = _combo(x, y, allowed, ctx)
    return None if combo is None else "+".join(sorted(combo))


def undone(x: Any, y: Any, combo: tuple[str, ...], ctx: Ctx) -> Any:
    """The written entry *y* with the causes of *combo* undone: each class's eraser applied in the order that made it
    equal to *x*, and the written side kept. The erasers change *y*'s money only by taking *x*'s value (units, cost,
    price), so it books as *x* would at *y*'s place; anything they do not name stays as the legacy wrote it."""
    a, b = x, y
    for name in combo:
        a, b = ERASERS[name](a, b, ctx)
    return b


@dataclass(frozen=True)
class Undo:
    """One tagged divergence's cause, undone on the legacy's parsed result (ADR-0014 amendment of 2026-11-16): the
    written instance of *key* in *file* is taken out (*entry* None) or replaced by *entry*, at its own place, or at
    *to* (file, line) when the class's cause is the place itself (I2: the root instead of the glob-included file)."""
    cls: str
    file: str
    key: str
    entry: Any | None = None
    to: tuple[str, int] | None = None


@dataclass(frozen=True)
class Divergence:
    cls: str
    file: str
    intended: str | None  # canonical key of the entry that should be there (or was there), if any
    written: str | None  # canonical key of the entry the legacy app wrote, if any
    note: str = ""
    check: str = "parsed"  # "parsed" (the entries as written), "booked" (an entry's booked money) or "balance"


@dataclass
class Report:
    divergences: list[Divergence]
    undone: Counter[str] = field(default_factory=Counter)  # causes undone per class, when the booked results differed

    @property
    def verdict(self) -> str:
        if not self.divergences:
            return "MATCH"
        return "UNEXPLAINED" if any(d.cls in BLOCKING for d in self.divergences) else "EXPECTED_DIVERGENCE"

    def class_counts(self) -> Counter[str]:
        return Counter(d.cls for d in self.divergences)


def _take(counter: Counter[str], key: str) -> bool:
    if counter[key] > 0:
        counter[key] -= 1
        return True
    return False


def _tag(*parts: str | None) -> str:
    return "+".join(sorted({c for p in parts if p for c in p.split("+")}))


@dataclass(frozen=True)
class Rebooked:
    """The legacy's parsed result with every tagged cause undone (`apply_undo`), booked again (`semantic_diff.book`):
    its entries, the key of each parsed one by kind and place, and its errors keyed (`semantic_diff.error_key`)."""
    entries: list[Any]
    keys: dict[tuple[str, str, int], str]
    errors: Counter[str]


def rebook(after: LedgerSet, after_facts: LoadFacts, undo: list[Undo]) -> Rebooked:
    if after_facts.parsed is None:
        raise ValueError("undoing a class needs the legacy result's parse (load_facts(keep_parsed=True))")
    entries, keys = apply_undo(after_facts.parsed, after, after_facts.keys_at, undo)
    booked_entries, errors = book(entries, after_facts.parsed)
    return Rebooked(booked_entries, keys, Counter(error_key(e, after.base) for e in errors))


def errors_after_undo(before_facts: LoadFacts, after_facts: LoadFacts, ref_errors: Counter[str], undo: list[Undo],
                      rebooked: Callable[[], Rebooked], rebook_only: Callable[[list[Undo]], Rebooked],
                      root: str) -> tuple[list[Divergence], bool]:
    """Beancount errors after the write that the source did not have (BL-0047; ADR-0014 amendments of 2026-11-28 and
    2026-12-17). A new error the reference has new too (the intended change brings it) is no divergence. The others
    are explained only when the tagged causes are undone (*undo*, `rebooked`) and the errors left are exactly
    *ref_errors*, the reference's (the intended ledger booked by Beancount), and the undo itself took every new error
    away: an error the reference has too, which the undo did not remove, is no class's cause (the intended change
    made it). Otherwise each is UNEXPLAINED. An explained error is tagged with the smallest set of the case's classes
    whose undo alone (`rebook_only`: the causes whose classes are all in the set) meets the same test, as an entry is
    tagged with the smallest set of erasers; the whole set when no smaller one does. The second result tells whether
    the undo was used."""
    new = after_facts.errors - before_facts.errors
    # ADR-0014 amendment of 2026-12-17 (S2001; owner: "Count it as explained (Recommended)"): a new error the intended
    # ledger has too, counted as often as the reference has it new, is the intended change's own (a balance check
    # that does not agree, a pad that is not used: the intent row's `ack`), so it is no divergence; only the rest
    # must be removed by undoing a tagged cause.
    new -= new & (ref_errors - before_facts.errors)
    if not new:
        return [], False

    def removes(r: Rebooked) -> bool:
        return r.errors == ref_errors and not (new - (after_facts.errors - r.errors))

    tag = None
    if undo and removes(rebooked()):
        classes = sorted({c for u in undo for c in u.cls.split("+")})
        tag = "+".join(classes)
        for size in range(1, len(classes)):
            found = next((s for s in itertools.combinations(classes, size)
                          if removes(rebook_only([u for u in undo if set(u.cls.split("+")) <= set(s)]))), None)
            if found is not None:
                tag = "+".join(found)
                break
    return [Divergence(tag or "UNEXPLAINED", root, None, None,
                       f"new Beancount error: {k.split('|', 1)[0]}" + (f", gone after undoing {tag}" if tag else ""))
            for k in new.elements()], bool(undo)


def restricted(report: Report, named: frozenset[str]) -> Report:
    """*report* with every divergence whose class (each part of a `+` tag) the mutator's intent-table row does not
    name (*named*, its `oracle` classes) turned UNEXPLAINED (ADR-0014: the intent table records each mutator's
    expected divergence classes; S2001 verifier F2). UNEXPLAINED and NOT_APPLIED stay as they are."""
    def check(d: Divergence) -> Divergence:
        if d.cls in BLOCKING or set(d.cls.split("+")) <= named:
            return d
        return Divergence("UNEXPLAINED", d.file, d.intended, d.written,
                          f"class {d.cls} is not named by the intent row" + (f"; {d.note}" if d.note else ""), d.check)
    return Report([check(d) for d in report.divergences], report.undone)


def compare(before: LedgerSet, after: LedgerSet, expected: Expected, before_facts: LoadFacts,
            after_facts: LoadFacts) -> Report:
    actual = diff(before, after)
    files = sorted(set(actual.files) | set(expected.files))
    u_rem: dict[str, Counter[str]] = {}
    u_add: dict[str, Counter[str]] = {}
    n_rem: dict[str, Counter[str]] = {}
    n_add: dict[str, Counter[str]] = {}
    for f in files:
        a, e = actual.files.get(f), expected.files.get(f)
        a_rem, a_add = (a.removed, a.added) if a else (Counter(), Counter())
        e_rem, e_add = (e.removed, e.added) if e else (Counter(), Counter())
        same = e_rem & e_add  # an edit to the entry it replaces changes nothing in the file (S0160: demo upd-017)
        e_rem, e_add = e_rem - same, e_add - same
        u_rem[f], u_add[f], n_rem[f], n_add[f] = a_rem - e_rem, a_add - e_add, e_rem - a_rem, e_add - a_add

    def entry(key: str) -> Any:
        """An intended entry, else the source's instance, else the written one: the booked form of an untargeted
        entry is looked up by the source's file and line, so the source instance must win over the copy's."""
        if key in expected.entries:
            return expected.entries[key]
        for s in (before, after):
            try:
                return s.entry(key)
            except KeyError:
                pass
        raise KeyError(key)

    reference, ref_keys, ref_errors = _reference(before, expected, before_facts)
    ref_booked: dict[str, Any] = {}  # an intended entry's key → its booked form in the reference
    for e in reference:
        if at_kind(e) in ref_keys:
            ref_booked.setdefault(ref_keys[at_kind(e)], e)

    def intended_ctx(key: str) -> tuple[tuple[str, ...], Ctx]:
        allowed = CREATED if key in expected.created else REPLACED
        return allowed, Ctx(ref_booked.get(key), expected.totals.get(key, {}))

    def untargeted_ctx(key: str, facts: LoadFacts) -> tuple[tuple[str, ...], Ctx]:
        return UNTARGETED, Ctx(booked_of(facts, entry(key)))

    def placed_at(rel: str, key: str) -> tuple[str, int]:
        """The place an I2 entry goes back to in glob-included file *rel*: the line the intended change puts *key*
        at, else the line *key* held in the source; each place used once."""
        lines = [ln for (r, ln), k in sorted(expected.at.items(), key=lambda i: i[0][1]) if r == rel and k == key] \
            or list(before.files[rel].lines.get(key, ()))
        free = [ln for ln in lines if (rel, ln) not in used]
        if not free:
            raise ValueError(f"no place left for an I2 entry in {rel}")
        used.add((rel, free[0]))
        return rel, free[0]

    held_glob = [(c, e) for g in sorted(before.glob_files) if g in after.files for c, e in after.files[g].by_key.items()]
    out: list[Divergence] = []
    pairs: list[tuple[str, str]] = []  # (intended, written): one entry, written differently with a class
    undo: list[Undo] = []  # each tagged cause, to undo when the booked results differ
    used: set[tuple[str, int]] = set()
    for f in files:  # entries the legacy app wrote that were not intended
        for k in list(u_add[f].elements()):
            if not _take(u_add[f], k):
                continue
            moved_from = next((g for g in files if g != f and u_rem[g][k] > 0), None)
            if moved_from is not None:
                _take(u_rem[moved_from], k)
                glob_to_root = moved_from in before.glob_files and f == before.root
                out.append(Divergence("I2" if glob_to_root else "UNEXPLAINED", f, k, k, f"moved from {moved_from}"))
                if glob_to_root:
                    undo.append(Undo("I2", f, k, after.entry(k), placed_at(moved_from, k)))
                continue
            if k in before_facts.generated:
                out.append(Divergence("I3", f, None, k, "generated by a plugin or a pad"))
                undo.append(Undo("I3", f, k))
                continue
            y = after.entry(k)
            to_root = f == before.root
            if to_root:  # I2: a glob-included entry duplicated into the root (the glob file still holds it)
                dup = next(((c, "") for c, _ in held_glob if c == k), None) or next(
                    ((c, cls) for c, e in held_glob
                     if (cls := explain(e, y, UNTARGETED, Ctx(booked_of(after_facts, e)))) is not None), None)
                if dup is not None:
                    out.append(Divergence(_tag("I2", dup[1]), f, dup[0], k, "a glob-included entry duplicated into the root"))
                    undo.append(Undo(_tag("I2", dup[1]), f, k))
                    continue
            # Where the written entry may come from: an intended entry of this file, an untargeted entry of this
            # file, or (I2) an intended entry of a glob-included file that the legacy app wrote into the root.
            pools: list[tuple[Counter[str], str | None, Callable[[str], tuple[tuple[str, ...], Ctx]]]] = [
                (n_add[f], None, intended_ctx), (u_rem[f], None, lambda c: untargeted_ctx(c, before_facts))]
            if to_root:
                pools += [(n_add[g], g, intended_ctx) for g in sorted(before.glob_files) if g in n_add]
            match = None
            for pool, glob_file, ctx_of in pools:
                for cand in [c for c in pool if pool[c] > 0]:
                    allowed, ctx = ctx_of(cand)
                    combo = () if cand == k else _combo(entry(cand), y, allowed, ctx)
                    if combo is not None and (combo or glob_file):
                        match = (pool, cand, combo, ctx, glob_file)
                        break
                if match:
                    break
            if match:
                pool, cand, combo, ctx, glob_file = match
                _take(pool, cand)
                cls = _tag("I2" if glob_file else None, "+".join(combo))
                out.append(Divergence(cls, f, cand, k))
                # The undo: the entry with its classes' changes undone, at its place (I2: back in its glob file).
                undo.append(Undo(cls, f, k, undone(entry(cand), y, combo, ctx),
                                 placed_at(glob_file, cand) if glob_file else None))
                if cand != k:
                    pairs.append((cand, k))
                continue
            was = next((c for c in u_rem[f] if u_rem[f][c] > 0 and _same_slot(entry(c), y)), None)
            if was is not None:
                _take(u_rem[f], was)
                out.append(Divergence("UNEXPLAINED", f, was, k, "an entry that was not targeted changed"))
            else:
                out.append(Divergence("UNEXPLAINED", f, None, k, "written but not intended"))
    for f in files:  # what is left over
        out += [Divergence("UNEXPLAINED", f, k, None, "removed but not intended") for k in u_rem[f].elements()]
        # I2: the legacy app never rewrites a glob-included file, so an intended change inside one is not applied.
        unwritten_glob = f in before.glob_files and f not in actual.files
        cls, why = ("I2", "glob-included file not rewritten") if unwritten_glob else ("NOT_APPLIED", "")
        out += [Divergence(cls, f, k, None, why or "intended removal did not happen") for k in n_rem[f].elements()]
        if unwritten_glob:  # the entry the change replaces, left in place: taken out
            undo += [Undo("I2", f, k) for k in n_rem[f].elements()]
        out += [Divergence(cls, f, k, None, why or "intended entry was not written") for k in n_add[f].elements()]
    for f in actual.header_changed:
        out.append(Divergence("UNEXPLAINED", f, None, None, "options, plugins or includes changed"))
    for f, n in actual.comments_lost.items():
        out.append(Divergence("I10", f, None, None, f"{n} comment line(s) lost"))
    cache: list[Rebooked] = []

    def rebooked() -> Rebooked:  # one undo and booking per case, shared by the errors and the booked comparison
        if not cache:
            cache.append(rebook(after, after_facts, undo))
        return cache[0]

    errors, undid = errors_after_undo(before_facts, after_facts, ref_errors, undo, rebooked,
                                      lambda some: rebook(after, after_facts, some), before.root)
    left, undone_classes = booked(before, after, reference, ref_keys, after_facts, pairs, undo, rebooked)
    if undid and not undone_classes:
        undone_classes = Counter(c for u in undo for c in u.cls.split("+"))
    return Report(out + errors + left, undone_classes)


# --- the booked comparison (BL-0275) ------------------------------------------------------------------------------

def _num(n: Any) -> str:
    return format(n.normalize(), "f") if isinstance(n, Decimal) and n != 0 else ("0" if isinstance(n, Decimal) else repr(n))


def _amount(a: Any) -> tuple[str, str]:
    return ("", "") if _unset(a) else (_num(a.number), str(a.currency))


def _lot(c: Any) -> tuple[str, ...] | None:
    return None if c is None else (_num(c.number), str(c.currency), str(c.date), str(c.label))


Money = tuple[Any, tuple[tuple[Any, ...], ...]]


def money(entry: Any) -> Money:
    """What a booked transaction does to the money: its date and, per posting, the account, the units and the lot
    it holds or reduces (number, currency, date, label). Amounts compare by value (`10` = `10.00`). Prices, flags,
    text and metadata are left to the parsed comparison."""
    return entry.date, tuple(sorted(((p.account, *_amount(p.units), _lot(p.cost)) for p in entry.postings), key=repr))


def _monies(entries: Any, keys_at: dict[tuple[str, str, int], str], keep: Counter[str]) -> Counter[Money]:
    """The money of every booked transaction: a generated one always (no file holds it), a parsed one while its
    key has room in *keep*."""
    room, seen, out = Counter(keep), set(), Counter()
    for e in entries:
        if not isinstance(e, data.Transaction):
            continue
        loc = at_kind(e)
        k = keys_at.get(loc) if loc not in seen else None
        seen.add(loc)
        if k is not None:
            if room[k] <= 0:
                continue
            room[k] -= 1
        out[money(e)] += 1
    return out


Holdings = dict[tuple[str, str], Counter[tuple[str, ...] | None]]


def holdings(entries: Any) -> Holdings:
    """Each account's end inventory per currency, from every booked transaction of a load (generated ones
    included): the units held of each lot (cost number, currency, date, label; None for units held without cost).
    Booking puts the lot it reduced on a reducing posting, so the sums are Beancount's inventory."""
    out: Holdings = {}
    for e in entries:
        if not isinstance(e, data.Transaction):
            continue
        for p in e.postings:
            if _unset(p.units) or not isinstance(p.units.number, Decimal):  # an amount booking could not fill
                continue
            out.setdefault((p.account, str(p.units.currency)), Counter())[_lot(p.cost)] += p.units.number
    return {k: Counter({lot: n for lot, n in v.items() if n != 0}) for k, v in out.items()}


def _held(inv: Counter[Any]) -> str:
    def lot(c: tuple[str, ...] | None) -> str:
        return "" if c is None else " {" + f"{c[0]} {c[1]}, {c[2]}" + ("" if c[3] == "None" else f', "{c[3]}"') + "}"
    return ", ".join(f"{_num(n)}{lot(c)}" for c, n in sorted(inv.items(), key=repr)) or "0"


def _show(m: Money) -> str:
    def lot(c: tuple[str, ...] | None) -> str:
        return "" if c is None else " {" + f"{c[0]} {c[1]}, {c[2]}" + ("" if c[3] == "None" else f', "{c[3]}"') + "}"
    date, postings = m
    return f"{date} " + "; ".join(f"{a} {n} {c}{lot(cost)}" for a, n, c, cost in postings)


def _differences(reference: Any, ref_keys: dict[tuple[str, str, int], str], legacy: Any,
                 legacy_keys: dict[tuple[str, str, int], str], pairs: list[tuple[str, str]], root: str,
                 prefix: str = "") -> list[Divergence]:
    """Every difference between two booked results: per entry (`check` "booked"), then each account's end
    inventory per currency, lots included, from the two full results (`check` "balance")."""
    common = Counter(ref_keys.values()) & Counter(legacy_keys.values())
    ref = _monies(reference, ref_keys, common + Counter(i for i, _ in pairs))
    new = _monies(legacy, legacy_keys, common + Counter(w for _, w in pairs))
    only_ref, only_new = list((ref - new).elements()), list((new - ref).elements())
    out = []
    for r in only_ref:
        accounts = {p[0] for p in r[1]}  # its twin, for the note: the same date and an account in common
        twin = next((n for n in only_new if n[0] == r[0] and accounts & {p[0] for p in n[1]}), None)
        if twin is not None:
            only_new.remove(twin)
            lots_differ = sorted((p[0], repr(p[3])) for p in twin[1]) != sorted((p[0], repr(p[3])) for p in r[1])
            amounts_differ = sorted(p[:3] for p in twin[1]) != sorted(p[:3] for p in r[1])
            what = " and ".join(w for w, on in (("took another lot", lots_differ),
                                                ("booked other amounts", amounts_differ)) if on) or "booked otherwise"
            out.append(Divergence("UNEXPLAINED", root, None, None,
                                  f"{prefix}booked: an entry {what}: {_show(r)} -> {_show(twin)}", "booked"))
        else:
            out.append(Divergence("UNEXPLAINED", root, None, None, f"{prefix}booked: missing: {_show(r)}", "booked"))
    out += [Divergence("UNEXPLAINED", root, None, None, f"{prefix}booked: not intended: {_show(n)}", "booked")
            for n in only_new]
    h_ref, h_new = holdings(reference), holdings(legacy)
    for account, currency in sorted(set(h_ref) | set(h_new)):
        x, y = h_ref.get((account, currency), Counter()), h_new.get((account, currency), Counter())
        if x != y:
            out.append(Divergence("UNEXPLAINED", root, None, None,
                                  f"{prefix}balance: {account} {currency}: {_held(x)} -> {_held(y)}", "balance"))
    return out


def apply_undo(parsed: Parsed, after: LedgerSet, keys_at: dict[tuple[str, str, int], str],
               undo: list[Undo]) -> tuple[list[Any], dict[tuple[str, str, int], str]]:
    """The legacy's parsed result (the loader's parse, in its order) with each cause in *undo* undone, and the key
    of each parsed entry by its kind and place. Entries to take out go first; each undo takes the last written
    instance of its key in its file; an entry moved back to a file (I2) follows that file's last entry in the list.
    A written entry that is not there is a defect of this code, so it raises."""
    entries: list[Any | None] = list(parsed.entries)
    keys = {at_kind(e): keys_at[at_kind(e)] for e in entries if at_kind(e) in keys_at}
    # Entries are taken out first: an I2 edit goes back to the place of the entry it replaces, taken out here.
    for u in sorted(undo, key=lambda u: u.entry is not None):
        path = str((after.base / u.file).resolve())
        found = [i for i, e in enumerate(entries)
                 if e is not None and location(e)[0] == path and keys.get(at_kind(e)) == u.key]
        if not found:
            raise ValueError(f"{u.cls}: the written entry to undo is not in {u.file}")
        i = found[-1]
        old, entries[i] = entries[i], None
        if u.entry is None:
            continue
        if u.to is None:
            entries[i] = placed(u.entry, path, location(old)[1])
            keys[at_kind(entries[i])] = u.key
            continue
        to = str((after.base / u.to[0]).resolve())
        new = placed(u.entry, to, u.to[1])
        keys[at_kind(new)] = u.key
        last = max((j for j, e in enumerate(entries) if e is not None and location(e)[0] == to), default=len(entries) - 1)
        entries.insert(last + 1, new)
    kept = [e for e in entries if e is not None]
    return kept, {at_kind(e): keys[at_kind(e)] for e in kept if at_kind(e) in keys}


def _reference(before: LedgerSet, expected: Expected,
               before_facts: LoadFacts) -> tuple[list[Any], dict[tuple[str, str, int], str], Counter[str]]:
    """The intended ledger booked by Beancount (`model.intended_entries`, then `semantic_diff.book`), the key of
    each of its parsed entries by kind and place, and its errors keyed (`semantic_diff.error_key`)."""
    if before_facts.parsed is None:
        raise ValueError("the booked comparison needs the source's parse (load_facts(keep_parsed=True))")
    intended = intended_entries(before_facts.parsed, before, expected)
    reference, errors = book(intended, before_facts.parsed)
    return reference, {at_kind(e): canonical_key(e) for e in intended}, Counter(error_key(e, before.base) for e in errors)


def booked(before: LedgerSet, after: LedgerSet, reference: list[Any], ref_keys: dict[tuple[str, str, int], str],
           after_facts: LoadFacts, pairs: list[tuple[str, str]], undo: list[Undo],
           rebooked: Callable[[], Rebooked] | None = None) -> tuple[list[Divergence], Counter[str]]:
    """Beancount's booked result of the intended ledger against the legacy's (INV-02: its booking, not ours).

    The reference is the intended ledger booked by Beancount (`model.intended_entries`, then `semantic_diff.book`,
    the loader's own steps): untargeted entries at their lines, a replacement at its target's, an import at the end
    of its file. Per entry: both sides keep the entries the parsed comparison holds to be the same (an entry with the
    same key on both sides, and each pair it tagged with a class: an intended or untargeted entry and the legacy's
    version of it) and every generated entry (pads, plugins); each must book the same: the same lots taken (cost
    number, currency, date, label) and the same amounts, including what booking fills in, such as a realized gain.
    An entry the parsed comparison reports on one side only is left out of this per-entry check. Then the whole
    result: each account's end inventory per currency, lots included (`holdings`), from the two full booked
    results, with nothing left out. Every difference is UNEXPLAINED (one per entry, `check` "booked"; one per
    account and currency, `check` "balance").

    When the two differ and the parsed comparison tagged divergences with classes (*undo*), each class's own cause
    is undone on the legacy's parsed result (`apply_undo`), booked again (`semantic_diff.book`; *rebooked*, which
    `compare` shares with `errors_after_undo`, so a case is undone and booked again at most once) and compared again:
    - I2: a copy of a glob-included entry left in its file is taken out; an entry moved out of it is put back at its
      line there; an edit written into the root goes back to the place of the entry it replaces in the glob file,
      and that entry, left in place, is taken out;
    - I3: the persisted generated entry is taken out (the load generates it again, if it still does);
    - I10, M28, FIX-L3-02, FIX-L3-05, FIX-L3-15: the written entry with its classes' erasers applied (`undone`), at
      the place the legacy wrote it (a lot's label or date put back, a `@@` total's price, an elision, a scale).
    Only an exact match explains the difference; what is left is UNEXPLAINED, its note starting "after undoing
    <classes>:". The second result returned counts the causes undone per class (empty when nothing was undone).
    Limits: the place of an entry is not a class's cause except for I2, so an entry the legacy moved stays moved;
    an entry moved back to a file is ordered after that file's entries for Beancount's ties (same date, kind and
    line) only; where a file holds several instances of the key undone, the last one is taken. No test pins three
    of these placement rules (S0124 verifier F2): the last instance rather than the first, after the file's last
    entry rather than at the end of the list, and the first free line rather than the last; each matters only for
    Beancount's ties."""
    left = _differences(reference, ref_keys, after_facts.booked, after_facts.keys_at, pairs, before.root)
    if not left or not undo:
        return left, Counter()
    r = (rebooked or (lambda: rebook(after, after_facts, undo)))()
    classes = Counter(c for u in undo for c in u.cls.split("+"))
    prefix = f"after undoing {', '.join(sorted(classes))}: "
    return _differences(reference, ref_keys, r.entries, r.keys, pairs, before.root, prefix), classes


def balances(entries: list[Any], before: LedgerSet) -> bool:
    """Whether Beancount itself accepts the entries next to the ledger's own `open` lines for their accounts
    (currency constraints and booking methods included): its weights and tolerances, not ours (INV-02). An account
    the ledger never opens, or a reduction with no lots to reduce, counts as not accepted (the safe side)."""
    accounts = {p.account for e in entries for p in getattr(e, "postings", ())}
    opens = [e for f in before.files.values() for e in f.by_key.values() if isinstance(e, data.Open) and e.account in accounts]
    text = "\n".join(printer.format_entry(strip_location(e)) for e in opens + list(entries))
    _, errors, _ = loader.load_string(text)
    return not errors


def _priced(entries: list[Any]) -> bool:
    return any(p.cost is not None or p.price is not None for e in entries for p in getattr(e, "postings", ()))


def refused(before: LedgerSet, after: LedgerSet, expected: Expected, before_facts: LoadFacts, after_facts: LoadFacts,
            mutator: str, code: str | None) -> Report:
    """The legacy app refused the intent. One divergence for the refusal, plus anything that changed anyway.
    FIX-L3-02 only when the legacy validator refuses a priced or cost edit that Beancount itself accepts (the legacy
    validator sums units and ignores price and cost weights)."""
    targets = [before.entry(k) for f in expected.files.values() for k in f.removed]
    intended = list(expected.entries.values())
    if mutator == "update_transaction" and code == "TRANSACTION_INVALID" and _priced(targets + intended) \
            and intended and balances(intended, before):
        first = Divergence("FIX-L3-02", before.root, None, None, "refused: the legacy validator ignores price and cost weights")
    else:
        first = Divergence("NOT_APPLIED", before.root, None, None, f"the legacy app refused ({code})")
    rest = compare(before, after, Expected(), before_facts, after_facts)
    return Report([first] + rest.divergences, rest.undone)
