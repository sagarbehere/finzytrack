"""Import's use of the matcher (A-import B.2 "Matching", "The Draft", "The import key"; slice I5 part 1, S1510): the
domain's plain values made from what `import.parse_file` holds, and a draft's `keys` and `status.match` made from the
answer. Pure: the mirror rows and the session's earlier drafts are read by the operation (`app.importing.operations`),
the rules are `app.domain.match`'s.

- **A line's keys** (`line_keys`): its own element (`ofx:<FITID>` when the file states one, else `h:` over the date,
  the anchor amount, the currency, the description and the ordinal), the description being the payee as read, or the
  narration when the reader maps no payee (a rule without a `payee` column; an OFX file always maps `NAME`). A FITID
  the file repeats is `~dup<n>` on its later lines, n the lowest that the ledger's postings read for the call and the
  import's lines of the account do not hold (`held`; ADR-0026 amendment of 2026-12-17, item 2).
- **A ledger candidate** (`candidates`): a posting of `listing.match_candidates`, its elements its own `import-key`'s.
  The transaction's legacy exact keys (`ofx_id`, `external_id` with its type; INV-21) are this posting's unless the
  transaction's `source_account` names another account that one of its legs is on: then they are that leg's, and the
  posting is a transfer's other leg, never found by that leg's id. A `source_account` that names no leg of the
  transaction (an account renamed since) leaves them this posting's (S1510 fix round 2, DR-4).
- **An earlier line** (`earlier_line`): a draft of an earlier source of the same account and currency, kept only as
  what the matcher and the answer read of it (its id, date, anchor amount, payee, keys, and its status as text),
  never the draft. Every parse lists the candidates of all the import's lines of that account again: an earlier line
  whose list changes (a later file brings it a candidate) is given its new `status` by an edit in the same call
  (`restatus`).
- **The files' numbers** (`file_numbers`): the matcher breaks ties between the import's lines by their file's number,
  so the files are numbered by their content (`signature`), never by the order they were added: adding the same files
  in any order gives every line the same list.
- **The draft's status** (`status_fields`, `restatus`): `keys`, and `status.match` `{strongest, total, total_exact,
  candidates: [{against, target?, draft_id?, date, payee, amount, account, evidence, shared_id, id_repeated,
  same_amount, days_apart, payee_likeness}]}` (owner, 2026-12-27: "Show, don't pair (Rec.)"); a line with any
  candidate needs `review`: nothing is decided or left out here (owner, 2026-12-27, "1. A"); Save waits until each is
  decided, and the bulk actions work by the evidence (I8, I10, I10b; BL-1542).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from app.domain.match import (
    WIDE_WINDOW_DAYS,
    Candidate,
    Item,
    KeyRow,
    Listing,
    amount_text,
    base_of,
    elements,
    legacy_elements,
)
from app.domain.match import line_keys as domain_line_keys
from app.importing.core.buckets import Line
from app.mirror.listing import MatchRow

__all__ = [
    "Earlier",
    "Target",
    "candidates",
    "earlier_line",
    "file_numbers",
    "line_items",
    "line_keys",
    "restatus",
    "signature",
    "status_fields",
    "windows",
]


def _text(value: Any) -> str:
    return value.text if hasattr(value, "text") else str(value)


def line_keys(
    lines: Sequence[Line], currency: str, *, payee_mapped: bool, held: Collection[str] = frozenset()
) -> list[tuple[str, ...]]:
    """Each line's elements, in the file's order (the module's docstring)."""
    return domain_line_keys(
        (
            KeyRow(
                x.date,
                x.amount,
                currency,
                _text(x.payee) if payee_mapped else _text(x.narration),
                ofx=None if x.reference is None else _text(x.reference),
            )
            for x in lines
        ),
        held,
    )


def _payee(payee: str, narration: str) -> str:
    return payee or narration


def line_items(lines: Sequence[Line], keys: Sequence[tuple[str, ...]], currency: str) -> list[Item]:
    return [
        Item(x.date, x.amount, currency, _payee(_text(x.payee), _text(x.narration)), k)
        for x, k in zip(lines, keys, strict=True)
    ]


def windows(days: Iterable[date]) -> list[tuple[str, str]]:
    """The dates within `WIDE_WINDOW_DAYS` of any of `days`, as merged ISO intervals in order: the ledger is read only
    around each line's date (S1510 fix round 2, the security red team's SR-M)."""
    out: list[tuple[date, date]] = []
    for d in sorted(set(days)):
        lo, hi = d - timedelta(days=WIDE_WINDOW_DAYS), d + timedelta(days=WIDE_WINDOW_DAYS)
        if out and lo <= out[-1][1] + timedelta(days=1):
            out[-1] = (out[-1][0], hi)
        else:
            out.append((lo, hi))
    return [(a.isoformat(), b.isoformat()) for a, b in out]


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
        elsewhere = isinstance(source, str) and source != anchor and source in row.legs  # DR-4: a leg is there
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
    status as held without its match (canonical JSON text, so a large import keeps no dicts of it), a digest of its
    match, and the matcher's view of it."""

    draft_id: str
    amount: str
    status: str
    match: str
    item: Item


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _digest(value: Any) -> str:
    """A match as `restatus` compares it: the SHA-256 of its canonical JSON (a large import keeps no copy of it)."""
    return hashlib.sha256(_canonical(value).encode()).hexdigest()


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
    status: Mapping[str, Any] = draft.get("status") or {}
    rest = {k: v for k, v in status.items() if k != "match"}
    return Earlier(draft["draft_id"], anchor["amount"], _canonical(rest), _digest(status.get("match")), item)


def restatus(line: Earlier, match: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """An earlier line's new `status` for its new candidates, or None when it is unchanged: `review` in `needs` when it
    has a candidate, and kept on a line that was flagged before (its candidates changed, so its decision is re-opened,
    never cleared; RT2-3, BL-1542 (4)), its other needs as held."""
    status: dict[str, Any] = json.loads(line.status, parse_float=Decimal)
    held: list[str] = [str(n) for n in status.get("needs") or ()]
    needs = [n for n in held if n != "review"]
    if match is not None or "review" in held:  # every candidate is the user's to decide (owner, 2026-12-27: "1. A");
        needs.append("review")  # a flag is never cleared by a later file: a line whose candidates changed is re-opened
    if _digest(match) == line.match and needs == held:
        return None
    return {**status, "needs": needs, "match": None if match is None else dict(match)}


def signature(items: Iterable[Item]) -> str:
    """A file's content as the order of the files reads it: its lines' dates, amounts, currencies, payees and key
    bases, in the file's order (never a `~dup` number, which depends on what the import held when it was read)."""
    h = hashlib.sha256()
    for x in items:
        bases = sorted({base_of(e) for e in x.elements})
        h.update(_canonical([x.day.isoformat(), amount_text(x.amount), x.currency, x.payee, bases]).encode())
        h.update(b"\n")
    return h.hexdigest()


def file_numbers(items: Sequence[Item], sources: Sequence[int]) -> list[int]:
    """Each line's file number for the matcher: the files (`sources[i]`, the order line i's file was added) ranked by
    their `signature`; two files of the same content keep the order they were added (they cannot be told apart)."""
    groups: dict[int, list[Item]] = {}
    for x, s in zip(items, sources, strict=True):
        groups.setdefault(s, []).append(x)
    ranked = sorted(groups, key=lambda s: (signature(groups[s]), s))
    number = {s: k for k, s in enumerate(ranked)}
    return [number[s] for s in sources]


@dataclass(frozen=True, slots=True)
class Target:
    """A line of the import as another line's match names it: its draft id, date, payee and amount as written."""

    draft_id: str
    day: date
    payee: str
    amount: str


def status_fields(
    listing: Listing | None,
    *,
    anchor: str,
    ledger: Sequence[tuple[MatchRow, Candidate]],
    lines: Sequence[Target],
) -> dict[str, Any] | None:
    """A draft's `status.match` for `listing` (the module's docstring), or None. A candidate `against: session` names
    `lines[target]`, the import's lines in the order given to the matcher."""
    if listing is None:
        return None
    entries: list[dict[str, Any]] = []
    for seen in listing.candidates:
        if seen.against == "ledger":
            row, cand = ledger[seen.target]
            entry: dict[str, Any] = {
                "against": "ledger",
                "target": {"id": row.transaction_id, "content_hash": row.content_hash},
                "draft_id": None,
                "date": cand.day.isoformat(),
                "payee": cand.payee,
                "amount": row.amount,
            }
        else:
            line = lines[seen.target]
            entry = {
                "against": "session",
                "target": None,
                "draft_id": line.draft_id,
                "date": line.day.isoformat(),
                "payee": line.payee,
                "amount": line.amount,
            }
        entry["account"] = anchor
        entry["evidence"] = seen.evidence
        entry["shared_id"] = seen.shared_id
        entry["id_repeated"] = seen.id_repeated
        entry["same_amount"] = seen.same_amount
        entry["days_apart"] = seen.days_apart
        entry["payee_likeness"] = seen.likeness
        entries.append(entry)
    return {
        "strongest": listing.strongest,
        "total": listing.total,
        "total_exact": listing.total_exact,
        "candidates": entries,
    }
