"""Where each transaction a `txn.batch` plan names goes (A-transactions B.2.2, `targets`: BL-0059's old → new map, for
the window's focus, selection and the draft's remap; TS6, S1013). Pure: it reads the fold, the targets' rows at the
pinned generation and the plan's `entries` (protocol v6, `ledger_engine.ledger.core.effect`).

**Exact or absent**, as `entries`: `None` when the plan lists no entries (the engine's own null cases) or when the
pairing below does not hold, never a guessed map.
- A **deleted** target goes nowhere (`new` null).
- A target the plan **leaves as it is** (its steps changed nothing of it, such as a bulk step that does not apply to
  it) keeps its content hash and key digest (`new` is the old reference, its id as below).
- An **edited** target is paired with the plan's `changed` entries: the engine lists them by file, then line, and a
  whole-entry edit never reorders entries, so within each file (by path, as the engine sorts it) the edited targets
  in the order of their lines (the transaction's `filename` and `lineno` in the mirror's metadata) are the `changed`
  entries in their order. The pairing holds only when the counts agree and each entry's values before (its `old`
  where it names a field, else its value now) have the target's date, payee and narration; else the whole map is
  `None`.
  - `key_digest` and `content_hash` are the entry's (the content hash null when the engine could not tell it).
  - `id` (ADR-0026, the mirror README "Ids"): an id from metadata (a legacy `id` or `transaction_id`, or `k:` and an
    `import-key`) is kept, since no step may change those keys (INV-21 (c)); a content-fallback id (the content hash,
    or the hash with `-n` for its n-th twin) is null, on every target, moved or not (S1013 round 1, RT-3/V2): its
    ordinal counts every transaction of its hash in the ledger's load order, which a delete, an add or a moved line
    anywhere can shift, and only the next build counts it; the window reads it from the list again by key digest.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

from pydantic import BaseModel

from app.mirror.listing import TransactionRow
from app.ops.fields import Untrusted
from app.platform.engine import PreviewEntry
from app.transactions.fold import Folded, TargetKey

__all__ = ["Moved", "TargetMove", "TargetNow", "moves"]


class TargetNow(BaseModel, frozen=True, extra="forbid"):
    """A transaction as a change names it: `id` and `content_hash` locate it, `key_digest` is its entry."""

    id: Untrusted
    content_hash: str
    key_digest: str


class Moved(BaseModel, frozen=True, extra="forbid"):
    """Where a transaction is after the plan is saved: its id (null when only the next read can tell it), content hash
    (null when the engine could not tell it) and key digest."""

    id: Untrusted | None
    content_hash: str | None
    key_digest: str


class TargetMove(BaseModel, frozen=True, extra="forbid"):
    """One transaction the plan names, before (`old`) and after (`new`; null: the plan deletes it)."""

    old: TargetNow
    new: Moved | None


def _place(row: TransactionRow) -> tuple[str, int] | None:
    try:
        meta: object = (
            json.loads(row.metadata_json.text, parse_float=Decimal) if row.metadata_json is not None else None
        )
    except ValueError:
        return None
    if not isinstance(meta, dict):
        return None
    m: dict[str, Any] = meta  # pyright: ignore[reportUnknownVariableType]
    path, line = m.get("filename"), m.get("lineno")
    if not isinstance(path, str) or not isinstance(line, int) or isinstance(line, bool):
        return None
    return path, line


def _before(e: PreviewEntry, name: str) -> object:
    old = e.old
    if old is not None and name in old.changed:
        return getattr(old, name)
    return getattr(e, name)


def _same_before(row: TransactionRow, e: PreviewEntry) -> bool:
    payee = None if row.payee is None else row.payee.text
    return (_before(e, "date"), _before(e, "payee"), _before(e, "narration")) == (row.date, payee, row.narration.text)


def _fallback(row: TransactionRow) -> bool:
    """Whether the row's id is the content fallback (the README's rule 4): its hash, or the hash and `-n`."""
    tid = row.id.text
    return tid == row.content_hash or re.fullmatch(rf"{re.escape(row.content_hash)}-[1-9][0-9]*", tid) is not None


def _new_id(row: TransactionRow) -> str | None:
    return None if _fallback(row) else row.id.text


def moves(
    folded: Folded, rows: Mapping[TargetKey, TransactionRow], entries: Sequence[PreviewEntry] | None
) -> list[TargetMove] | None:
    """The map for every target `folded` names, in its order (the module's docstring), or None."""
    if entries is None:
        return None
    changed = [e for e in entries if e.change == "changed"]
    places: dict[TargetKey, tuple[str, int]] = {}
    for key in folded.edited:
        place = _place(rows[key])
        if place is None:
            return None
        places[key] = place
    order = sorted(folded.edited, key=lambda k: places[k])
    if len(order) != len(changed):
        return None
    paired: dict[TargetKey, PreviewEntry] = {}
    for key, e in zip(order, changed, strict=True):
        if not _same_before(rows[key], e):
            return None
        paired[key] = e
    deleted = set(folded.deleted)
    out: list[TargetMove] = []
    for key, base in folded.targets:
        row = rows[key]
        old = TargetNow(id=key[0], content_hash=key[1], key_digest=base)
        if key in deleted:
            out.append(TargetMove(old=old, new=None))
        elif key in paired:
            e = paired[key]
            out.append(
                TargetMove(
                    old=old,
                    new=Moved(id=_new_id(row), content_hash=e.content_hash, key_digest=e.key_digest),
                )
            )
        else:
            out.append(TargetMove(old=old, new=Moved(id=_new_id(row), content_hash=key[1], key_digest=base)))
    return out
