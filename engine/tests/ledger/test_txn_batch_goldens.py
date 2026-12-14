"""The TransactionId resolver passes the INV-21 goldens (BL-0059's own acceptance: "each golden id resolves to its
entry, a shared id with its entry_hash to exactly one or to a refusal"; S0330 round 1, V2, adopted from the
verifier's repro).

Every reference of every INV-21 case (`corpora/ledgers/inv21/`) is edited (its narration) through
`txn_batch.produce`, named as the window names it: its `{id, content_hash}` and the row's own key digest as `base`
(null for a row no written entry stands at). A planned `Replace` must be the entry at that row's own place; a
`target_ambiguous` only where two written places share the reference. The other refusals are the stated ones, pinned
per case: a custom root (BL-0402), a narration that continues at column 0 (BL-0471 (1)), and a pad's transaction
(`target_not_editable`).
"""

from __future__ import annotations

import json
from collections import Counter

import pytest

from ledger_engine.ledger.core import semantic_diff as sd
from ledger_engine.ledger.core import source_edit as se
from ledger_engine.ledger.core import txn_batch
from tests.ledger.lookup import mirror_of
from tests.mirror.test_inv21 import CORPUS

pytestmark = pytest.mark.inv("INV-21")

CASES = sorted(p.name for p in CORPUS.iterdir() if (p / "main.beancount").is_file())

EXPECTED: dict[str, dict[str, int]] = {
    "custom-roots": {"span_not_whole_entry": 4},
    "fallback-twins": {"edited": 10, "target_not_editable": 1},
    "ids-legacy": {"edited": 11, "target_ambiguous": 1},
    "import-key": {"edited": 9},
    "metadata-keys": {"edited": 4},
    "move-files-a": {"edited": 3},
    "move-files-b": {"edited": 3},
    "source-account": {"edited": 15},
    "source-account-amount": {"edited": 1},
    "text-whitespace": {"edited": 9, "span_not_whole_entry": 1},
    "twins-reorder-a": {"edited": 2},
    "twins-reorder-b": {"edited": 2},
}


def test_every_case_is_pinned() -> None:
    assert sorted(EXPECTED) == CASES


@pytest.mark.parametrize("case", CASES)
def test_every_golden_reference_resolves_to_its_own_entry_or_refuses(case: str) -> None:
    folder = CORPUS / case
    files = {str(p): p.read_bytes() for p in sorted(folder.rglob("*.beancount"))}
    root = str(folder / "main.beancount")
    files = {root: files.pop(root), **files}
    m = mirror_of(root, files)
    refs: dict[tuple[str, str], set[tuple[str, int, str | None]]] = {}
    for r in m.rows:
        meta = json.loads(r["transaction_metadata_json"])
        refs.setdefault((r["transaction_id"], r["transaction_content_hash"]), set()).add(
            (meta["filename"], meta["lineno"], r["transaction_key_digest"])
        )
    outcomes: Counter[str] = Counter()
    for (tid, chash), places in refs.items():
        digests = {d for _, _, d in places}
        base = digests.pop() if len(digests) == 1 else None
        req = {"edits": [{"target": {"id": tid, "content_hash": chash, "base": base}, "narration": "zz"}]}
        made = txn_batch.produce(se.Snapshot(files), req, root, m.lookup)
        if isinstance(made, sd.Produced):
            ((r,),) = (made.plan.edits,)
            assert isinstance(r, se.Replace)
            ((path, line, _),) = places
            assert (r.span.target.path, r.span.target.lineno) == (path, line), (case, tid)
            outcomes["edited"] += 1
            continue
        if made.reason is se.Reason.TARGET_AMBIGUOUS:
            assert len({(p, n) for p, n, _ in places}) > 1, (case, tid, made, places)
        if made.reason is se.Reason.NOT_EDITABLE:
            assert base is None, (case, tid, made)  # a pad's transaction: no written entry at its place
        outcomes[made.reason.value] += 1
    assert dict(outcomes) == EXPECTED[case]
