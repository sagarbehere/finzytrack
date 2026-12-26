"""Where each transaction a `txn.batch` plan names goes (S1013, A-transactions TS6; `app.transactions.moves`).

Spec: B.2.2 `transactions.propose_changes`' `targets` ("the old → new map of BL-0059, for focus, selection and the
draft's remap"), exact or absent as `entries` are (S0268's policy); the engine lists changed entries by file, then
line (`ledger_engine.ledger.core.effect`'s "Order"); ids by the mirror README's "Ids" (a metadata id kept; a
content-fallback id follows its hash, with an ordinal only the next build counts).
"""

from __future__ import annotations

import dataclasses
import json

from app.domain.text import UntrustedText
from app.mirror.listing import TransactionRow
from app.platform.engine import PreviewEntry, PreviewOld
from app.transactions.fold import Folded, TargetKey
from app.transactions.moves import moves


def row(key: TargetKey, line: int, path: str = "/b/main.bean", narration: str = "lunch") -> TransactionRow:
    return TransactionRow(
        row_id=1,
        key=None,
        id=UntrustedText(key[0]),
        content_hash=key[1],
        date="2024-01-05",
        flag="*",
        payee=UntrustedText("Shop"),
        narration=UntrustedText(narration),
        tags_json=UntrustedText("[]"),
        links_json=UntrustedText("[]"),
        document_count=0,
        key_digest="k-" + key[0],
        unbalanced=None,
        postings=(),
        metadata_json=UntrustedText(json.dumps({"filename": path, "lineno": line})),
    )


def changed(digest: str, chash: str | None, narration: str, was: str) -> PreviewEntry:
    return PreviewEntry(
        key_digest=digest,
        content_hash=chash,
        date="2024-01-05",
        flag="*",
        payee="Shop",
        narration=narration,
        tags=(),
        links=(),
        postings=(),
        change="changed",
        old=PreviewOld(changed=("narration",), narration=was),
    )


def removed(digest: str) -> PreviewEntry:
    return PreviewEntry(digest, "x", "2024-01-05", "*", "Shop", "lunch", (), (), (), change="removed", old=None)


H1, H2 = "a" * 64, "b" * 64
FALLBACK: TargetKey = (H1, H1)  # a content-fallback id: the hash itself
TWIN: TargetKey = (f"{H2}-1", H2)  # the second of two alike: the hash and its ordinal
META: TargetKey = ("k:import-1", "c" * 64)  # an id from an import key


def folded(edited: list[TargetKey], deleted: tuple[TargetKey, ...] = (), same: tuple[TargetKey, ...] = ()) -> Folded:
    named = [*edited, *deleted, *same]
    return Folded(
        request={},
        targets=tuple((k, "k-" + k[0]) for k in named),
        edited=tuple(edited),
        deleted=tuple(deleted),
        added=0,
        import_keys_deleted=0,
        accounts=(),
    )


def test_edited_targets_pair_with_changed_entries_by_file_and_line() -> None:
    rows: dict[TargetKey, TransactionRow] = {
        FALLBACK: row(FALLBACK, 30),
        META: row(META, 10),
        TWIN: row(TWIN, 5, path="/b/2024.bean"),
    }
    # the engine's order: /b/2024.bean first, then /b/main.bean by line (10 before 30)
    entries = [
        changed("n-twin", "d" * 64, "x2", "lunch"),
        changed("n-meta", "e" * 64, "x1", "lunch"),
        changed("n-fallback", "f" * 64, "x0", "lunch"),  # its narration is in the content hash: a new hash
    ]
    got = moves(folded([FALLBACK, META, TWIN]), rows, entries)
    assert got is not None
    by_old = {(m.old.id, m.old.content_hash): m.new for m in got}
    meta = by_old[META]
    assert meta is not None
    assert (meta.id, meta.key_digest) == ("k:import-1", "n-meta")
    fb = by_old[FALLBACK]
    assert fb is not None
    assert (fb.id, fb.content_hash) == (None, "f" * 64)  # a content-fallback id: only the next build tells it
    tw = by_old[TWIN]
    assert tw is not None
    assert (tw.id, tw.content_hash, tw.key_digest) == (None, "d" * 64, "n-twin")
    assert [(m.old.id, m.old.key_digest) for m in got] == [
        (H1, "k-" + H1),
        ("k:import-1", "k-k:import-1"),
        (TWIN[0], "k-" + TWIN[0]),
    ]


def test_a_deleted_target_goes_nowhere_and_an_untouched_one_stays() -> None:
    a: TargetKey = ("t-a", H1)
    b: TargetKey = ("t-b", H2)
    rows: dict[TargetKey, TransactionRow] = {a: row(a, 1), b: row(b, 2)}
    got = moves(folded([], deleted=(a,), same=(b,)), rows, [removed("k-t-a")])
    assert got is not None
    assert got[0].new is None
    assert got[1].new is not None
    assert (got[1].new.id, got[1].new.key_digest) == ("t-b", "k-t-b")  # an id from metadata: kept


def test_a_content_fallback_id_is_never_told_moved_or_not() -> None:
    """S1013 round 1, RT-3 and V2: twins `h` and `h-1` (the README's rule 4); the plan deletes `h` and edits `h-1`
    without moving its hash, so after the save the survivor's id is `h`. Its ordinal counts every transaction of its
    hash in the ledger's load order, which only the next build counts: the id is absent, never `h-1` (exact or absent,
    INV-22); so is an untouched twin's beside a deleted one. Must not pass: `h-1` told."""
    elder: TargetKey = (H2, H2)
    younger: TargetKey = (f"{H2}-1", H2)
    rows: dict[TargetKey, TransactionRow] = {elder: row(elder, 10), younger: row(younger, 20)}
    edited = moves(
        folded([younger], deleted=(elder,)), rows, [removed("k-" + H2), changed("n-y", H2, "lunch", "lunch")]
    )
    assert edited is not None
    assert [m.new.id if m.new is not None else "gone" for m in edited] == [None, "gone"]
    untouched = moves(folded([], deleted=(elder,), same=(younger,)), rows, [removed("k-" + H2)])
    assert untouched is not None
    assert untouched[1].new is not None
    assert (untouched[1].new.id, untouched[1].new.content_hash) == (None, H2)


def test_the_map_is_absent_when_the_plan_lists_no_entries_or_the_pairing_does_not_hold() -> None:
    a: TargetKey = ("t-a", H1)
    b: TargetKey = ("t-b", H2)
    rows: dict[TargetKey, TransactionRow] = {a: row(a, 1), b: row(b, 2)}
    assert moves(folded([a]), rows, None) is None
    assert moves(folded([a, b]), rows, [changed("n", None, "x", "lunch")]) is None  # one entry for two edits
    assert moves(folded([a]), rows, [changed("n", None, "x", "dinner")]) is None  # its before is not the target's
    no_place: dict[TargetKey, TransactionRow] = {
        a: dataclasses.replace(rows[a], metadata_json=None)
    }  # no place to pair it by
    assert moves(folded([a]), no_place, [changed("n", None, "x", "lunch")]) is None
