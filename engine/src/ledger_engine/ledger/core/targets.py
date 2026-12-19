"""The TransactionId resolver (BL-0059; A-transactions B.2.2 "Identity, location and change", R2-T1; ADR-0026; S0330):
a reference `{id, content_hash}` to a ledger transaction, as the mirror shows it, is found again in the published
generation the preview pins, held to the key digest the caller read (`base`), and located in the snapshot's text.
Pure: the generation's rows come through a `Lookup` (the preview's port, `mirror.publish.read_targets`).

**Why the generation, not the text:** the TransactionId's content fallback counts repeats in the load's order, and the
content hash reads the number booking filled in, so both need Beancount's whole load, which the preview runs once,
in the contract (one load with plugins per engine process). The generation the preview pins is that load's result
for the very bytes of the snapshot (`preview.run` steps 1 and 2), so its rows and the text agree.

**The rules** (`resolve`), each refused before anything is planned:
- the rows (`kernel.booked.BookedTxn`, one per loaded transaction with postings: its ordinal, its key digest and
  Beancount's own place from its metadata) of every transaction whose TransactionId and content hash are the
  reference's. None: `target_changed` (the entry was edited, removed, or never had that reference);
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
  place (the reference's own and every other: `kernel.booked.referenced` reads both, by the place's key digest, in
  the same generation) must show the written entry's date, flag, payee and narration (`BookedTxn.head`, read from the
  rows, against the written entry's `head`). A
  transaction a plugin made from the entry (an occurrence of a recurrence, forecast or spread, which keeps the
  entry's `filename` and `lineno`) or rewrote is refused `target_not_editable` (`PLUGIN`), and so is every other
  transaction at that place, the first occurrence included, whose head equals the entry's (owner, 2026-12-14, option
  2 of inbox 20261214-plugin-series-first-occurrence): its edit would land on the written entry and move, rename or
  end the whole series. An exact copy shows the same fields, so it and its source still edit the source (the user
  sees the same transaction twice). Why these four and not "any difference": a plugin that only adds a tag, link or
  key (Fava's `link_documents`, an auto-tagger) touches every transaction; refusing it would block editing whole
  ledgers. Each loaded transaction at the place is returned with the target (`Located.shown`: its tags, links,
  metadata and postings), and the producer refuses an edit of a name or key whose loaded state differs from the written
  one (`txn_batch`, F1). Postings are not compared here: a field edit leaves them as they are; a posting edit
  (TS3, S1010) is refused by the producer when a loaded transaction at the place shows other postings than the
  written ones as booking leaves them (`postings_as_written`, over `BookedTxn.postings`, the rows' `account`,
  `amount`, `currency` and `source_posting_index`).
  Only transactions at the written place are seen (BL-0623, S0330 round 3, V3-1): a series plugin that keeps the
  first occurrence (or the source) at the place but gives the later occurrences fresh metadata (`lineno` 0, or
  Beancount's `new_metadata(...)`) leaves nothing that links them to the entry; the later ones are refused (no written
  entry at their place), but the first is the only one at the place, shows the entry's head and edits the written
  entry, which moves the whole series once saved (TS3/TS5's change list is to tell the user before saving).

**Stated limits:** a transaction with no postings has no `postings` row, so no reference finds it (`target_changed`).
A transaction whose metadata holds no text `filename` and integer `lineno` (a user's `lineno:` line) has no place
(`target_not_editable`); a generation with a row of another shape than the mirror writes cannot be read at all
(`kernel.booked.decode`; `txn_batch` refuses `targets_unread`). A value a plugin
changes only in type (a number to the same text) reads as the same value, so it is not seen as the plugin's.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, cast

from ledger_engine.kernel import booked as bk
from ledger_engine.kernel import place, values
from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger.core import entry_keys
from ledger_engine.ledger.core import source_edit as se

PLUGIN: Final = "a plugin made or changed this transaction (why: plugin)"


@dataclass(frozen=True, slots=True)
class Located:
    """A resolved reference: the target of its written entry, that entry as Beancount parses its file, and each
    loaded transaction at the entry's place as its rows show it (equal to the entry in `head`)."""

    target: se.Target
    entry: port.Transaction
    shown: tuple[bk.BookedTxn, ...]


def head(entry: port.Transaction) -> tuple[str, str | None, str | None, str]:
    """The written entry's fields a plugin's occurrence or rewrite differs in, as `BookedTxn.head` shows a loaded
    one (the date's ISO text; a narration written as none is `""`, as the mirror stores it). A plugin's date-time, or
    its transaction with no flag, differs."""
    return entry.date.isoformat(), entry.flag, entry.payee, entry.narration or ""


def meta_shown(entry: port.Transaction) -> Mapping[str, object]:
    """The written entry's metadata as the mirror shows a loaded one (`values.meta_json` read back, as
    `BookedTxn.meta`), so the two are compared in one form."""
    text = values.meta_json(entry.meta)
    return {} if text is None else cast("dict[str, object]", json.loads(text, parse_float=Decimal))


def postings_as_written(entry: port.Transaction, shown: Sequence[bk.BookedPosting]) -> bool:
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
    by_index: dict[int, list[bk.BookedPosting]] = {}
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
            total = Decimal(0)
            for a in cast("list[Decimal]", amounts):
                total = values.EXACT.add(total, a)
        except ArithmeticError:  # a sum that would round (`values.ROUNDING`): not the written number
            return False
        if total != number:
            return False
    return True


def _refused(reason: se.Reason, path: str | None, detail: str) -> se.Refusal:
    return se.Refusal(reason, path, detail)


def resolve(snapshot: se.Snapshot, base: str | None, found: tuple[bk.BookedTxn, ...]) -> Located | se.Refusal:
    """The written entry `found` (a reference's rows) names, held to `base` (the module's rules)."""
    if not found:
        return _refused(se.Reason.TARGET_CHANGED, None, "no transaction has that id and content hash")
    named = {(f.key_digest, f.place) for f in found}
    if any(d is None or p is None for d, p in named):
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
    if place.lineno(entry.meta) is None:
        return _refused(se.Reason.NOT_EDITABLE, path, f"line {lineno} is claimed by a lineno key")
    if entry_keys.digest(entry_keys.entry_key(entry)) != base:
        return _refused(se.Reason.TARGET_CHANGED, path, f"the transaction at line {lineno} is not the one read")
    written = head(entry)
    if any(f.head() != written for f in found):
        return _refused(se.Reason.NOT_EDITABLE, path, PLUGIN)
    return Located(se.Target(path, lineno, entry.date, "txn"), entry, found)
