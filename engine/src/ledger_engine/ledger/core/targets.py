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
- they must name one written entry: a key digest and a place, the same on every row; a plugin's copy that keeps its
  entry's metadata stands at that entry's place with its digest, so it names the same entry (editing it edits the
  entry it came from). Two places: `target_ambiguous` (a legacy `id` copied with the same content; BL-0059). A
  transaction no written transaction stands at (a padding transaction, one a plugin made, a place two parsed
  transactions claim): `target_not_editable`;
- the digest must be the caller's `base`, else `target_changed` (the entry changed since it was read: tags,
  metadata, another posting, a cost or a price, which the content hash does not cover; R2-T1);
- the place must be a file of the snapshot that Finzytrack edits (else `target_not_editable`: a file the snapshot
  does not hold, an encrypted one) and a line Beancount's parse of that file keeps a transaction at, whose `lineno`
  is Beancount's own (an `int`: a user's `lineno:` key is a `Decimal`) and whose key digest is `base`; else
  `target_changed` (the text and the rows disagree) or `target_not_editable` (the line is claimed by a `lineno:`
  key).

**Stated limits:** a transaction with no postings has no `postings` row, so no reference finds it (`target_changed`).
A generation's row whose metadata cannot be read as JSON with a text `filename` and an integer `lineno` has no place
(`target_not_editable`).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, cast

from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger.core import entry_keys
from ledger_engine.ledger.core import source_edit as se

COLUMNS: Final = (
    "transaction_id",
    "transaction_content_hash",
    "transaction_ordinal",
    "transaction_key_digest",
    "transaction_metadata_json",
)
"""The `postings` columns `found_of_rows` reads, in its order."""


@dataclass(frozen=True, slots=True)
class Ref:
    """A reference to a ledger transaction as the mirror shows it: its TransactionId and content hash (a `Target` of
    A-transactions B.2.2; conventions: never one of them alone)."""

    id: str
    content_hash: str


@dataclass(frozen=True, slots=True)
class Found:
    """One loaded transaction a reference names: its place in the load (`ordinal`), the key digest of the written
    transaction at its place (None: none, or two), and that place (`filename`, `lineno`; None: unreadable)."""

    ordinal: int
    key_digest: str | None
    place: tuple[str, int] | None


type Lookup = Callable[[Collection[Ref]], Mapping[Ref, tuple[Found, ...]] | None]
"""The published generation's transactions for each reference (absent: none); None when its rows cannot be read."""


@dataclass(frozen=True, slots=True)
class Located:
    """A resolved reference: the target of its written entry and that entry as Beancount parses its file."""

    target: se.Target
    entry: port.Transaction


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


def found_of_rows(rows: Iterable[tuple[object, ...]], wanted: Collection[Ref]) -> dict[Ref, tuple[Found, ...]]:
    """The `postings` rows (`COLUMNS`) of the wanted references, one `Found` per transaction (by ordinal), in the
    load's order. A row of another shape is skipped (it names no wanted reference)."""
    want = set(wanted)
    by_ref: dict[Ref, dict[int, Found]] = {}
    for row in rows:
        tid, chash, ordinal, digest, meta_json = row
        if not isinstance(tid, str) or not isinstance(chash, str) or type(ordinal) is not int:
            continue
        ref = Ref(tid, chash)
        if ref not in want:
            continue
        found = Found(ordinal, digest if isinstance(digest, str) else None, _place(meta_json))
        by_ref.setdefault(ref, {}).setdefault(ordinal, found)
    return {ref: tuple(f for _, f in sorted(seen.items())) for ref, seen in by_ref.items()}


def _refused(reason: se.Reason, path: str | None, detail: str) -> se.Refusal:
    return se.Refusal(reason, path, detail)


def resolve(snapshot: se.Snapshot, base: str, found: tuple[Found, ...]) -> Located | se.Refusal:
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
    return Located(se.Target(path, lineno, entry.date, "txn"), entry)
