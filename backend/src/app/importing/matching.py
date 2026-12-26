"""Import's use of the matcher (A-import B.2 "Matching", "The Draft", "The import key"; slice I5 part 1, S1510): the
domain's plain values made from what `import.parse_file` holds, and a draft's `keys` and `status.match` made from the
answer. Pure: the mirror rows and the session's earlier drafts are read by the operation (`app.importing.operations`),
the rules are `app.domain.match`'s.

- **A line's keys** (`line_keys`): its own element (`ofx:<FITID>` when the file states one, else `h:` over the date,
  the anchor amount, the currency, the description and the ordinal), the description being the payee as read, or the
  narration when the reader maps no payee (a rule without a `payee` column; an OFX file always maps `NAME`).
- **A ledger candidate** (`candidates`): a posting of `listing.match_candidates`, its elements its own `import-key`'s.
  The transaction's legacy exact keys (`ofx_id`, `external_id` with its type; INV-21) are this posting's when the
  transaction's `source_account` names this account or is not stated (a pre-v0.1 `ofx_id`), and another leg's when it
  names another account: then the posting is a transfer's other leg (rule 3), never matched by that leg's id.
- **An earlier line** (`earlier_line`): a draft of an earlier source of the same account and currency, kept only as
  what the matcher and the answer read of it (its id, date, anchor amount, payee, keys and status), never the draft.
  Every parse matches the import's lines of that account again, all together (B.2: "Assignment is one to one"; the
  verifier's V-3, S1510 fix round 1): an earlier line whose match changes is given its new `status` by an edit in
  the same call (`restatus`).
- **The draft's status** (`status_fields`, `restatus`): `keys`, and `status.match` `{kind, against, matches:
  [{target?, draft_id?, date, payee, amount, account, days_apart, payee_likeness}]}`; a possible duplicate adds
  `review` to `needs`. An exact match and a transfer counterpart are left out by default (their `decision` is I6's),
  and keep `category` in `needs`: `needs` says what the line lacks, not what the user decided.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from app.domain.match import Candidate, Found, Item, KeyRow, elements, legacy_elements
from app.domain.match import line_keys as domain_line_keys
from app.importing.core.buckets import Line
from app.mirror.listing import MatchRow

__all__ = ["Earlier", "candidates", "earlier_line", "line_items", "line_keys", "restatus", "status_fields"]


def _text(value: Any) -> str:
    return value.text if hasattr(value, "text") else str(value)


def line_keys(lines: Sequence[Line], currency: str, *, payee_mapped: bool) -> list[tuple[str, ...]]:
    """Each line's elements, in the file's order (the module's docstring)."""
    return domain_line_keys(
        KeyRow(
            x.date,
            x.amount,
            currency,
            _text(x.payee) if payee_mapped else _text(x.narration),
            ofx=None if x.reference is None else _text(x.reference),
        )
        for x in lines
    )


def _payee(payee: str, narration: str) -> str:
    return payee or narration


def line_items(lines: Sequence[Line], keys: Sequence[tuple[str, ...]], currency: str) -> list[Item]:
    return [
        Item(x.date, x.amount, currency, _payee(_text(x.payee), _text(x.narration)), k)
        for x, k in zip(lines, keys, strict=True)
    ]


def _meta(text: str | None) -> Mapping[str, object]:
    if text is None:
        return {}
    try:
        value: object = json.loads(text, parse_float=Decimal)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}  # pyright: ignore[reportUnknownVariableType]


def candidates(rows: Iterable[MatchRow], anchor: str, currency: str) -> list[tuple[MatchRow, Candidate]]:
    """The ledger side (the module's docstring), each with the row it came from."""
    out: list[tuple[MatchRow, Candidate]] = []
    for row in rows:
        own = elements(_meta(row.posting_meta).get("import-key"))
        tmeta = _meta(row.transaction_meta)
        legacy = frozenset(legacy_elements(tmeta))
        source = tmeta.get("source_account")
        elsewhere = isinstance(source, str) and source != anchor
        mine: frozenset[str] = frozenset() if elsewhere else legacy
        payee = _payee(_text(row.payee) if row.payee is not None else "", _text(row.narration))
        cand = Candidate(
            date.fromisoformat(row.date),
            Decimal(row.amount),  # exact: the mirror's amount text as written
            currency,
            payee,
            own | mine,
            mine - own,
            row.other_leg_keyed or (elsewhere and bool(legacy)),
        )
        out.append((row, cand))
    return out


@dataclass(frozen=True, slots=True)
class Earlier:
    """An earlier line of the import (the module's docstring): its draft's id, its anchor amount as written, its
    status as held, and the matcher's view of it."""

    draft_id: str
    amount: str
    status: Mapping[str, Any]
    item: Item


def earlier_line(draft: Mapping[str, Any]) -> Earlier:
    """What is kept of an earlier source's draft (the operation chose the sources): drafts staged before S1510 carry
    no `keys` and are compared by amount only."""
    anchor = draft["anchor"]
    item = Item(
        date.fromisoformat(draft["date"]),
        Decimal(anchor["amount"]),  # exact: the draft's amount text (`plain`)
        anchor["currency"],
        _payee(draft.get("payee") or "", draft.get("narration") or ""),
        tuple(draft.get("keys") or ()),
    )
    return Earlier(draft["draft_id"], anchor["amount"], draft.get("status") or {}, item)


def restatus(status: Mapping[str, Any], match: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """An earlier line's new `status` for its new `match`, or None when it is unchanged: `review` in `needs` for a
    possible duplicate only, its other needs as held."""
    needs = [n for n in status.get("needs") or () if n != "review"]
    if match is not None and match["kind"] == "possible":
        needs.append("review")
    new = {**status, "needs": needs, "match": None if match is None else dict(match)}
    return None if new == dict(status) else new


def status_fields(
    found: Found | None,
    *,
    anchor: str,
    ledger: Sequence[tuple[MatchRow, Candidate]],
    earlier: Sequence[Earlier],
) -> dict[str, Any] | None:
    """A draft's `status.match` for `found` (the module's docstring), or None. A line of the session matches only an
    earlier file's line, so `found.target` of `against: session` indexes `earlier`."""
    if found is None:
        return None
    if found.against == "ledger":
        row, cand = ledger[found.target]
        entry: dict[str, Any] = {
            "target": {"id": row.transaction_id, "content_hash": row.content_hash},
            "draft_id": None,
            "date": cand.day.isoformat(),
            "payee": cand.payee,
            "amount": row.amount,
            "account": anchor,
        }
    else:
        line = earlier[found.target]
        entry = {
            "target": None,
            "draft_id": line.draft_id,
            "date": line.item.day.isoformat(),
            "payee": line.item.payee,
            "amount": line.amount,
            "account": anchor,
        }
    entry["days_apart"] = found.days_apart
    entry["payee_likeness"] = found.likeness
    return {"kind": found.kind, "against": found.against, "matches": [entry]}
