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
  names another account: then the posting is a transfer's other leg (rule 3), never matched by that leg's id. A posting
  whose transaction a line of this import already matched (`taken`, by `{id, content_hash}`) is not offered again, so
  the assignment is one to one across the import's files (B.2: "Assignment is one to one").
- **An earlier line** (`session_items`): a draft of an earlier source of the same account and currency, by its date,
  anchor amount, payee and keys.
- **The draft's status** (`status_fields`): `keys`, and `status.match` `{kind, against, matches: [{target?, draft_id?,
  date, payee, amount, account, days_apart, payee_likeness}]}`; a possible duplicate adds `review` to `needs`. An exact
  match and a transfer counterpart are left out by default (their `decision` is I6's), and keep `category` in `needs`:
  `needs` says what the line lacks, not what the user decided.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from app.domain.match import Candidate, Found, Item, KeyRow, elements, legacy_elements
from app.domain.match import line_keys as domain_line_keys
from app.importing.core.buckets import Line
from app.mirror.listing import MatchRow

__all__ = ["candidates", "line_items", "line_keys", "session_items", "status_fields", "taken_targets"]

type Target = tuple[str, str]
"""A ledger transaction as a draft names it: its id and content hash (B-J25)."""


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


def candidates(
    rows: Iterable[MatchRow], anchor: str, currency: str, taken: frozenset[Target]
) -> list[tuple[MatchRow, Candidate]]:
    """The ledger side (the module's docstring), each with the row it came from."""
    out: list[tuple[MatchRow, Candidate]] = []
    for row in rows:
        if (row.transaction_id, row.content_hash) in taken:
            continue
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


def session_items(drafts: Iterable[Mapping[str, Any]]) -> tuple[list[Mapping[str, Any]], list[Item]]:
    """The earlier lines of the same account (the operation chose the sources), with the drafts they came from."""
    kept: list[Mapping[str, Any]] = []
    items: list[Item] = []
    for d in drafts:
        anchor = d["anchor"]
        keys = d.get("keys") or ()
        items.append(
            Item(
                date.fromisoformat(d["date"]),
                Decimal(anchor["amount"]),  # exact: the draft's amount text (`plain`)
                anchor["currency"],
                _payee(d.get("payee") or "", d.get("narration") or ""),
                tuple(keys),
            )
        )
        kept.append(d)
    return kept, items


def taken_targets(drafts: Iterable[Mapping[str, Any]]) -> frozenset[Target]:
    """The ledger transactions earlier drafts of this import matched (their `status.match`, `against: ledger`)."""
    out: set[Target] = set()
    for d in drafts:
        status: Mapping[str, Any] = d.get("status") or {}
        m: Mapping[str, Any] | None = status.get("match")
        if not m or m.get("against") != "ledger":
            continue
        entries: Sequence[Mapping[str, Any]] = m.get("matches") or ()
        for entry in entries:
            target: Mapping[str, str] | None = entry.get("target")
            if target:
                out.add((target["id"], target["content_hash"]))
    return frozenset(out)


def status_fields(
    found: Found | None,
    *,
    anchor: str,
    ledger: Sequence[tuple[MatchRow, Candidate]],
    session: Sequence[Mapping[str, Any]],
    items: Sequence[Item],
) -> dict[str, Any] | None:
    """A draft's `status.match` for `found` (the module's docstring), or None."""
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
        draft, item = session[found.target], items[found.target]
        entry = {
            "target": None,
            "draft_id": draft["draft_id"],
            "date": item.day.isoformat(),
            "payee": item.payee,
            "amount": draft["anchor"]["amount"],
            "account": draft["anchor"]["account"],
        }
    entry["days_apart"] = found.days_apart
    entry["payee_likeness"] = found.likeness
    return {"kind": found.kind, "against": found.against, "matches": [entry]}
