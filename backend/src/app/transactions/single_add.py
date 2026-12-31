"""Which writer plans a Transactions draft (S1073, A-transactions TS19b; the owner's Q1 of 2026-12-30, "Server picks the
writer (Rec.)"; B.2.2 "`transactions.add` stays" as amended). Pure.

`transactions.propose_changes` folds a draft's steps into `txn.batch`'s request (`app.transactions.fold`). When that
request is **exactly one new transaction that `txn.add` takes**, the operation plans it with the promoted `txn.add`
instead (`as_add` gives `txn.add`'s request), so a draft of one new transaction saves on a real ledger (Δ6) through
the draft's own save, whose proposed state and settle cover it by the plan's id (TS18). Both writers build the text
with the engine's one builder (`txn_build`) and place it with the same `route_insert`, so the ledger's bytes are the
same either way (`tests/transactions/test_single_add_real_engine.py`).

**It fits** (`txn_add`'s request, the engine's `builder_request`): the request holds `adds` and nothing else, one add;
the add has only the keys `txn.add` writes (date, flag, payee, narration, tags, links, postings: no metadata or
document); its flag is `*` or `!`; it has two or more postings, each only an account, units and a commodity (no cost,
price or metadata), with units and commodity both given or both left out; at most one posting leaves them out.
Anything else, or anything unknown, is `txn.batch`'s (None), whose plan a real ledger refuses until its promotion:
the rule picks a writer, it never loosens the promotion guard (`app.workspaces.writes.promotion_refusal`).

**`txn.add`'s request** has every key: a part the fold left out is null (payee) or empty (tags, links), and a
posting's `units` is its `amount` (`app.transactions.add.engine_request`'s shape). An empty payee stays empty
(Beancount tells it from none).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final, cast

__all__ = ["FLAGS", "as_add"]

FLAGS: Final = frozenset({"*", "!"})
"""The flags `txn.add` writes (`txn_add.FLAGS`)."""
TXN_KEYS: Final = frozenset({"date", "flag", "payee", "narration", "tags", "links", "postings"})
"""The keys of a new transaction `txn.add` can write (`REQUIRED` always: the fold's add holds them)."""
REQUIRED: Final = frozenset({"date", "flag", "narration", "postings"})
POSTING_KEYS: Final = frozenset({"account", "units", "commodity"})
ONLY_ADDS: Final = frozenset({"adds"})


def _leg(value: object) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    p = cast("dict[str, Any]", value)
    if not frozenset(p) <= POSTING_KEYS or "account" not in p or ("units" in p) != ("commodity" in p):
        return None
    return {"account": p["account"], "amount": p.get("units"), "commodity": p.get("commodity")}


def as_add(request: Mapping[str, Any]) -> dict[str, Any] | None:
    """`txn.add`'s request for a `txn.batch` request that is exactly one new transaction `txn.add` takes, else None
    (the module's docstring)."""
    if frozenset(request) != ONLY_ADDS:
        return None
    adds = request["adds"]
    if not isinstance(adds, list) or len(cast("list[object]", adds)) != 1:
        return None
    t = cast("list[object]", adds)[0]
    if not isinstance(t, dict):
        return None
    txn = cast("dict[str, Any]", t)
    if not REQUIRED <= frozenset(txn) <= TXN_KEYS or txn["flag"] not in FLAGS:
        return None
    postings = txn.get("postings")
    if not isinstance(postings, list):
        return None
    legs = [_leg(p) for p in cast("list[object]", postings)]
    if len(legs) < 2 or any(leg is None for leg in legs):
        return None
    if sum(1 for leg in legs if leg is not None and leg["amount"] is None) > 1:
        return None
    return {
        "date": txn["date"],
        "flag": txn["flag"],
        "payee": txn.get("payee"),
        "narration": txn["narration"],
        "tags": list(txn.get("tags", ())),
        "links": list(txn.get("links", ())),
        "postings": legs,
    }
