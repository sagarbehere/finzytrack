"""A `targets.Lookup` over a ledger's load, for tests of producers that name targets by reference (S0330; BL-0059).

The preview reads the references' rows from the published generation (`SqliteStore.referenced`); here the same rows
are built in memory as the mirror builds them (`overlay.load`, then `rows.posting_rows` with the load's parse keys),
so a test can name a transaction as the window would, by its `{id, content_hash}` and the key digest it read, with no
mirror on disk. The SQL read itself is tested through the `preview` op (`tests/test_preview_ops.py`).
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any

from ledger_engine.kernel import booked as bk
from ledger_engine.kernel import values
from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger import overlay
from ledger_engine.ledger.policy import DESKTOP
from ledger_engine.mirror.core import rows, schema

POSTINGS: list[str] = [c.name for c in next(t for t in schema.TABLES if t.name == "postings").columns]


@dataclass(frozen=True, slots=True)
class Mirror:
    """The `postings` rows of a load, by column name, and a lookup over them."""

    rows: list[dict[str, Any]]

    def lookup(self, refs: Collection[bk.Ref]) -> Mapping[bk.Ref, tuple[bk.BookedTxn, ...]] | None:
        picked = [tuple(r[c] for c in bk.COLUMNS) for r in self.rows]
        try:
            return bk.referenced(bk.decode(picked), refs)
        except bk.Unreadable:  # as the store answers (`SqliteStore.referenced`)
            return None

    def target(self, narration: str, nth: int = 0) -> dict[str, str]:
        """The window's reference to the `nth` loaded transaction (in the load's order) with this narration: its id,
        content hash and key digest (`base`)."""
        seen: dict[int, dict[str, Any]] = {}
        for r in self.rows:
            if r["transaction_narration"] == narration:
                seen.setdefault(r["transaction_ordinal"], r)
        r = [seen[k] for k in sorted(seen)][nth]
        return {
            "id": r["transaction_id"],
            "content_hash": r["transaction_content_hash"],
            "base": r["transaction_key_digest"],
        }


def mirror_of(root: str, files: Mapping[str, bytes]) -> Mirror:
    """The ledger loaded as the open loads it (`files` over the disk), its `postings` rows as the mirror builds them."""
    loaded = overlay.load(root, files, DESKTOP)
    assert isinstance(loaded, overlay.Loaded), loaded
    txns = [e for e in loaded.entries if isinstance(e, port.Transaction)]
    keys = rows.loaded_keys(loaded.entries, loaded.keys)
    built = rows.posting_rows(
        txns, values.kinds(loaded.options), keys, rows.unbalanced_marks(txns, loaded.errors, loaded.options)
    )
    return Mirror([dict(zip(POSTINGS, r, strict=True)) for r in built])
