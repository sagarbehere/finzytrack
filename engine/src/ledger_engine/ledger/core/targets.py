"""The TransactionId resolver (BL-0059; A-transactions B.2.2 "Identity, location and change", R2-T1; ADR-0026; S0330):
a reference `{id, content_hash}` to a ledger transaction, as the mirror shows it, is found again in the published
generation the preview pins, held to the key digest the caller read (`base`), and located in the snapshot's text.
Pure: the generation's rows come through a `Lookup` (the preview's port, `mirror.publish.read_targets`).

**Why the generation, not the text:** the TransactionId's content fallback counts repeats in the load's order, and the
content hash reads the number booking filled in, so both need Beancount's whole load, which the preview runs once,
in the contract (one load with plugins per engine process). The generation the preview pins is that load's result
for the very bytes of the snapshot (`preview.run` steps 1 and 2), so its rows and the text agree.

**The rules** (`resolve`), each refused before anything is planned:
- the rows (`Found`, one per loaded transaction with postings: its `transaction_ordinal`, `transaction_key_digest`
  and the place its metadata names) of every transaction whose `transaction_id` and `transaction_content_hash` are
  the reference's. None: `target_changed` (the entry was edited, removed, or never had that reference);
- they must name one written entry: a key digest and a place, the same on every row (a plugin's copy that keeps its
  entry's metadata stands at that entry's place with its digest; the last rule decides whether it may be edited).
  Two places: `target_ambiguous` (a legacy `id` copied with the same content; BL-0059). A
  transaction no written transaction stands at (a padding transaction, one a plugin made, a place two parsed
  transactions claim): `target_not_editable`;
- the digest must be the caller's `base` (None when the row the caller read had none), else `target_changed` (the
  entry changed since it was read: tags, metadata, another posting, a cost or a price, which the content hash does
  not cover; R2-T1);
- the place must be a file of the snapshot that Finzytrack edits (else `target_not_editable`: a file the snapshot
  does not hold, an encrypted one) and a line Beancount's parse of that file keeps a transaction at, whose `lineno`
  is Beancount's own (an `int`: a user's `lineno:` key is a `Decimal`) and whose key digest is `base`; else
  `target_changed` (the text and the rows disagree) or `target_not_editable` (the line is claimed by a `lineno:`
  key).
- **a plugin-generated target is refused** (A-transactions B.2.4 the `txn.batch` row; B.2.2 `TARGET_NOT_EDITABLE
  {why: plugin}`; S0330 round 1, V1, and round 2, V2-1): every loaded transaction that stands at the written entry's
  place (the reference's own and every other: `found_of_rows` reads both, by the place's key digest, in the same
  generation) must show the written entry's date, flag, payee and narration (`Shown`, read from the rows and
  computed from the written entry by the mirror's own functions, so the two sides are compared in one form). A
  transaction a plugin made from the entry (an occurrence of a recurrence, forecast or spread, which keeps the
  entry's `filename` and `lineno`) or rewrote is refused `target_not_editable` (`PLUGIN`), and so is every other
  transaction at that place, the first occurrence included, whose head equals the entry's (owner, 2026-12-14, option
  2 of inbox 20261214-plugin-series-first-occurrence): its edit would land on the written entry and move, rename or
  end the whole series. An exact copy shows the same fields, so it and its source still edit the source (the user
  sees the same transaction twice). Why these four and not "any difference": a plugin that only adds a tag, link or
  key (Fava's `link_documents`, an auto-tagger) touches every transaction; refusing it would block editing whole
  ledgers. The tags, links and metadata each loaded transaction at the place shows are returned with the target
  (`Located.shown`), and the producer refuses an edit of a name or key whose loaded state differs from the written
  one (`txn_batch`, F1). Postings are not compared here: a field edit leaves them as they are; a posting edit
  (TS3, S1010) is refused by the producer when a loaded transaction at the place shows other postings than the
  written ones as booking leaves them (`postings_as_written`, over `Shown.postings`, the rows' `account`, `amount`,
  `currency` and `source_posting_index`).
  Only transactions at the written place are seen (BL-0623, S0330 round 3, V3-1): a series plugin that keeps the
  first occurrence (or the source) at the place but gives the later occurrences fresh metadata (`lineno` 0, or
  Beancount's `new_metadata(...)`) leaves nothing that links them to the entry; the later ones are refused (no written
  entry at their place), but the first is the only one at the place, shows the entry's head and edits the written
  entry, which moves the whole series once saved (TS3/TS5's change list is to tell the user before saving).

**Stated limits:** a transaction with no postings has no `postings` row, so no reference finds it (`target_changed`).
A generation's row whose metadata cannot be read as JSON with a text `filename` and an integer `lineno` has no place
(`target_not_editable`); a row whose shown fields cannot be read refuses (`targets_unread`). A value a plugin
changes only in type (a number to the same text) reads as the same value, so it is not seen as the plugin's.
"""

from __future__ import annotations

import dataclasses
import decimal
import json
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, cast

from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger.core import entry_keys
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.mirror.core import rows

COLUMNS: Final = (
    "transaction_id",
    "transaction_content_hash",
    "transaction_ordinal",
    "transaction_key_digest",
    "transaction_metadata_json",
    "transaction_date",
    "transaction_flag",
    "transaction_payee",
    "transaction_narration",
    "transaction_tags",
    "transaction_links",
    "account",
    "amount",
    "currency",
    "source_posting_index",
)
"""The `postings` columns `found_of_rows` reads, in its order: the transaction's (one row per posting), then the
posting's own as booked, with its written place among the transaction's postings (S1010)."""
_HEAD_COLUMNS: Final = 6  # the shown transaction fields after the first five columns
_POSTING_COLUMNS: Final = 4


@dataclass(frozen=True, slots=True)
class Ref:
    """A reference to a ledger transaction as the mirror shows it: its TransactionId and content hash (a `Target` of
    A-transactions B.2.2; conventions: never one of them alone)."""

    id: str
    content_hash: str


PLUGIN: Final = "a plugin made or changed this transaction (why: plugin)"


@dataclass(frozen=True, slots=True)
class ShownPosting:
    """One booked posting as the mirror's row shows it (S1010): its written place among the transaction's postings
    (`source_posting_index`; None: no written posting stands at it, as a plugin's added leg), its account, its units'
    number (None: booking left none) and commodity."""

    index: int | None
    account: str
    amount: Decimal | None
    currency: str | None


@dataclass(frozen=True, slots=True)
class Shown:
    """A transaction's own fields as the mirror's rows show them (`rows.posting_rows`): the date's ISO text, the flag,
    the payee, the narration (`""` for none), the tags and links, and the metadata as `rows.meta_json` writes it
    (read back from JSON; location keys included); with its booked postings, in the load's order, when read from rows
    (`found_of_rows`; empty for a written entry's `Shown.of`)."""

    date: str
    flag: str | None
    payee: str | None
    narration: str
    tags: frozenset[str]
    links: frozenset[str]
    meta: Mapping[str, object]
    postings: tuple[ShownPosting, ...] = ()

    @classmethod
    def of(cls, e: port.Transaction) -> Shown:
        """The written entry `e` shown as the rows show a loaded one (the mirror's own functions)."""
        meta = rows.meta_json(e.meta)
        return cls(
            e.date.isoformat(),
            e.flag,
            e.payee,
            e.narration or "",
            frozenset(e.tags or ()),
            frozenset(e.links or ()),
            {} if meta is None else cast("dict[str, object]", json.loads(meta, parse_float=Decimal)),
        )

    def head(self) -> tuple[str, str | None, str | None, str]:
        """The fields a plugin's occurrence or rewrite differs in (the module's rules)."""
        return self.date, self.flag, self.payee, self.narration


@dataclass(frozen=True, slots=True)
class Found:
    """One loaded transaction a reference names, or one standing at the written place such a transaction names
    (`found_of_rows`): its place in the load (`ordinal`), the key digest of the written transaction at its place
    (None: none, or two), that place (`filename`, `lineno`; None: unreadable), and its own fields as shown (None:
    unreadable)."""

    ordinal: int
    key_digest: str | None
    place: tuple[str, int] | None
    shown: Shown | None


type Lookup = Callable[[Collection[Ref]], Mapping[Ref, tuple[Found, ...]] | None]
"""The published generation's transactions for each reference, with every other one at the written places they name
(`found_of_rows`; absent: none); None when its rows cannot be read."""


@dataclass(frozen=True, slots=True)
class Located:
    """A resolved reference: the target of its written entry, that entry as Beancount parses its file, and each
    loaded transaction at the entry's place as shown (`Shown`; equal to the entry in `Shown.head`)."""

    target: se.Target
    entry: port.Transaction
    shown: tuple[Shown, ...]


def _place(meta_json: object) -> tuple[str, int] | None:
    if not isinstance(meta_json, str):
        return None
    try:
        meta = json.loads(meta_json, parse_float=Decimal)
    except ValueError:
        return None
    if not isinstance(meta, dict):
        return None
    m = cast("dict[str, object]", meta)
    filename, lineno = m.get("filename"), m.get("lineno")
    if not isinstance(filename, str) or type(lineno) is not int:
        return None
    return filename, lineno


def _names(value: object) -> frozenset[str] | None:
    if not isinstance(value, str):
        return None
    try:
        items = json.loads(value, parse_float=Decimal)
    except ValueError:
        return None
    if not isinstance(items, list) or not all(isinstance(i, str) for i in cast("list[object]", items)):
        return None
    return frozenset(cast("list[str]", items))


def _shown(
    meta_json: object, date: object, flag: object, payee: object, narration: object, tags: object, links: object
) -> Shown | None:
    meta: object = {}
    if meta_json is not None:
        if not isinstance(meta_json, str):
            return None
        try:
            meta = json.loads(meta_json, parse_float=Decimal)
        except ValueError:
            return None
    t, ln = _names(tags), _names(links)
    if (
        not isinstance(meta, dict)
        or not isinstance(date, str)
        or not (flag is None or isinstance(flag, str))
        or not (payee is None or isinstance(payee, str))
        or not isinstance(narration, str)
        or t is None
        or ln is None
    ):
        return None
    return Shown(date, flag, payee, narration, t, ln, cast("dict[str, object]", meta))


def _posting(account: object, amount: object, currency: object, index: object) -> ShownPosting | None:
    """A row's posting columns (`COLUMNS`' last four); None when they cannot be read."""
    if not isinstance(account, str) or not (currency is None or isinstance(currency, str)):
        return None
    if not (index is None or type(index) is int):
        return None
    if amount is None:
        return ShownPosting(index, account, None, currency)
    if not isinstance(amount, str):
        return None
    try:
        number = Decimal(amount)  # exact: the mirror's decimal text
    except ArithmeticError:
        return None
    if not number.is_finite():
        return None
    return ShownPosting(index, account, number, currency)


def found_of_rows(rows: Iterable[tuple[object, ...]], wanted: Collection[Ref]) -> dict[Ref, tuple[Found, ...]]:
    """The `postings` rows (`COLUMNS`) of the wanted references, one `Found` per transaction (by ordinal, its first
    row's fields, with every row's posting: `Shown.postings`), in the load's order; and with them every other loaded
    transaction that stands at a written place one of them names (the same key digest, not None, and the same place:
    a plugin's occurrence or copy of the entry; V2-1), which the resolver holds to the entry's head too. A row of
    another shape is skipped (it names no wanted reference); a transaction one of whose rows cannot be read shows
    None."""
    want = set(wanted)
    per: dict[int, tuple[Ref, Found, list[ShownPosting | None]]] = {}
    for row in rows:
        tid, chash, ordinal, digest, meta_json, *fields = row
        if not isinstance(tid, str) or not isinstance(chash, str) or type(ordinal) is not int:
            continue
        whole = len(fields) == _HEAD_COLUMNS + _POSTING_COLUMNS
        leg = _posting(*fields[_HEAD_COLUMNS:]) if whole else None
        held = per.get(ordinal)
        if held is not None:
            held[2].append(leg)
            continue
        shown = _shown(meta_json, *fields[:_HEAD_COLUMNS]) if whole else None
        found = Found(ordinal, digest if isinstance(digest, str) else None, _place(meta_json), shown)
        per[ordinal] = (Ref(tid, chash), found, [leg])
    every: list[tuple[Ref, Found]] = []
    for ref, found, legs in per.values():
        complete = found.shown is not None and all(leg is not None for leg in legs)
        shown = (
            dataclasses.replace(found.shown, postings=tuple(cast("list[ShownPosting]", legs)))
            if complete and found.shown is not None
            else None
        )
        every.append((ref, dataclasses.replace(found, shown=shown)))
    by_ref: dict[Ref, dict[int, Found]] = {}
    named: dict[tuple[str | None, tuple[str, int] | None], set[Ref]] = {}  # never a None in a key
    for ref, found in every:
        if ref not in want:
            continue
        by_ref.setdefault(ref, {}).setdefault(found.ordinal, found)
        if found.key_digest is not None and found.place is not None:
            named.setdefault((found.key_digest, found.place), set()).add(ref)
    for _, found in every:  # a None digest or place is never a key of `named`
        for named_by in named.get((found.key_digest, found.place), ()):
            by_ref[named_by].setdefault(found.ordinal, found)
    return {ref: tuple(f for _, f in sorted(seen.items())) for ref, seen in by_ref.items()}


_SUM: Final = decimal.Context(prec=200, traps=[decimal.Inexact, decimal.InvalidOperation])
"""Exact sums of a posting's booked parts (the mirror's numbers have at most 64 digits)."""


def postings_as_written(entry: port.Transaction, shown: Sequence[ShownPosting]) -> bool:
    """Whether a loaded transaction's booked postings are the written entry's postings as Beancount's booking leaves
    them (S1010; the plugin rule's posting half, A-transactions B.2.4 "As built (S0330)"): each booked posting stands
    at a written posting's place, every written posting has at least one, each has the written account and, when
    the units were written, their commodity; a written number with no cost is one booked posting with that number,
    and a written number with a cost is one or more (booking splits a reduction over lots) whose numbers sum to it.
    A number left out is filled in by booking (any number, any commodity, several when filled in two). A plugin that
    adds a posting with no written place, drops one, changes an account or a number, or splits a posting without a
    cost fails it; a plugin that copies a written posting's metadata onto a posting of its own making with the same
    account and number is not seen (the mirror's own stated limit of `source_posting_index`), and neither is a plugin
    that sets or changes a posting's cost or price (S1010 RF-2, F7: the rows hold the booked cost and price, which
    booking fills in; Beancount's balance error usually shows the gap)."""
    by_index: dict[int, list[ShownPosting]] = {}
    for leg in shown:
        if leg.index is None or not 0 <= leg.index < len(entry.postings):
            return False
        by_index.setdefault(leg.index, []).append(leg)
    if len(by_index) != len(entry.postings):
        return False
    for i, written in enumerate(entry.postings):
        legs = by_index[i]
        if any(leg.account != written.account for leg in legs):
            return False
        currency = getattr(written.units, "currency", None)
        if isinstance(currency, str) and any(leg.currency != currency for leg in legs):
            return False
        number = getattr(written.units, "number", None)
        if not isinstance(number, Decimal):
            continue
        if written.cost is None and len(legs) != 1:
            return False
        amounts = [leg.amount for leg in legs]
        if any(a is None for a in amounts):
            return False
        try:
            total = _SUM.create_decimal(0)
            for a in cast("list[Decimal]", amounts):
                total = _SUM.add(total, a)
        except ArithmeticError:
            return False
        if total != number:
            return False
    return True


def _refused(reason: se.Reason, path: str | None, detail: str) -> se.Refusal:
    return se.Refusal(reason, path, detail)


def resolve(snapshot: se.Snapshot, base: str | None, found: tuple[Found, ...]) -> Located | se.Refusal:
    """The written entry `found` (a reference's rows) names, held to `base` (the module's rules)."""
    if not found:
        return _refused(se.Reason.TARGET_CHANGED, None, "no transaction has that id and content hash")
    named = {(f.key_digest, f.place) for f in found}
    if any(digest is None or place is None for digest, place in named):
        return _refused(se.Reason.NOT_EDITABLE, None, "no written transaction stands where the transaction was loaded")
    if len(named) > 1:
        return _refused(se.Reason.TARGET_AMBIGUOUS, None, f"{len(named)} written transactions have that reference")
    ((digest, at),) = named
    if digest != base:
        return _refused(se.Reason.TARGET_CHANGED, None, "the transaction changed since it was read")
    path, lineno = cast("tuple[str, int]", at)  # not None: the check above
    parsed = snapshot.parsed(path)
    if isinstance(parsed, se.Refusal):
        return _refused(se.Reason.NOT_EDITABLE, path, f"the file is not one Finzytrack edits: {parsed.reason}")
    entry = parsed.entries.get(lineno)
    if not isinstance(entry, port.Transaction):
        return _refused(se.Reason.TARGET_CHANGED, path, f"no transaction is written at line {lineno}")
    if type(entry.meta.get("lineno")) is not int:
        return _refused(se.Reason.NOT_EDITABLE, path, f"line {lineno} is claimed by a lineno key")
    if entry_keys.digest(entry_keys.entry_key(entry)) != base:
        return _refused(se.Reason.TARGET_CHANGED, path, f"the transaction at line {lineno} is not the one read")
    shown = tuple(f.shown for f in found if f.shown is not None)
    if len(shown) != len(found):
        return _refused(se.Reason.TARGETS_UNREAD, path, "a loaded transaction's fields could not be read")
    written = Shown.of(entry).head()
    if any(s.head() != written for s in shown):
        return _refused(se.Reason.NOT_EDITABLE, path, PLUGIN)
    return Located(se.Target(path, lineno, entry.date, "txn"), entry, shown)
