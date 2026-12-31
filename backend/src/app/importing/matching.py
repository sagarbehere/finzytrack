"""Import's use of the matcher (A-import B.2 "Matching", "The Draft", "The import key"; slice I5 part 1, S1510): the
domain's plain values made from what `import.parse_file` holds, and a draft's `keys` and `status.match` made from the
answer. Pure: the mirror rows and the session's earlier drafts are read by the operation (`app.importing.operations`),
the rules are `app.domain.match`'s.

- **A line's keys** (`line_keys`): its own element (`ofx:<FITID>` when the file states one, else `h:` over the date,
  the anchor amount, the currency, the description and the ordinal), the description being the payee as read, or the
  narration when the reader maps no payee (a rule without a `payee` column; an OFX file always maps `NAME`). A FITID
  the file repeats is `~dup<n>` on its later lines, n the lowest that the ledger's postings read for the call and the
  import's lines of the account do not hold (`held`; ADR-0026 amendment of 2026-12-17, item 2).
  **Rows an AI app sent** (`stated_keys`; S1518, E8) have the `h:` element only: the app's word for a line's id is not
  the bank's, so a row's `reference` is shown and never keyed. The description is the row's payee, or its narration when
  it has none, and the ordinal goes on over the batches of one source, from the texts as they were sent.
- **A ledger candidate** (`candidates`): a posting of `listing.match_candidates`, its elements its own `import-key`'s.
  The transaction's legacy exact keys (`ofx_id`, `external_id` with its type; INV-21) are this posting's unless the
  transaction's `source_account` names another account that one of its legs is on: then they are that leg's, and the
  posting is a transfer's other leg, never found by that leg's id. A `source_account` that names no leg of the
  transaction (an account renamed since) leaves them this posting's (S1510 fix round 2, DR-4).
- **A line by hand** (S1526) has the `h:` element too, its ordinal counting the lines by hand of one account and
  currency in the order added (`hand_keys`): it says the same thing as a file's line of the same facts would.
- **An earlier line** (`earlier_line`): a draft of an earlier source of the same account and currency, or a line by hand
  whose date, amount, account and currency are all stated (`matchable`), kept only as
  what the matcher and the answer read of it (its id, date, anchor amount, payee, keys, and its status as text),
  never the draft. Every parse lists the candidates of all the import's lines of that account again: an earlier line
  whose list changes (a later file brings it a candidate) is given its new `status` by an edit in the same call
  (`restatus`).
- **The files' numbers**: each file's place in the session (the order it was added; the operation's), from 1; the lines
  by hand together are file 0, whatever files come (S1526): a line never
  lists a line of its own file, and the matcher breaks ties between equal candidates by these numbers. Whether a line
  is flagged, its count and its evidence do not depend on that order.
- **The windows**: each line is listed with its own file's `match_window_days` (the source's meta holds it;
  a source staged before S1510 fix round 6 has none, and a line by hand no file: both take the rule key's default),
  never a later file's (RT3-2).
- **The draft's status** (`status_fields`, `restatus`): `keys`, and `status.match` `{strongest, total, total_exact,
  kinds, candidates: [{against, target?, draft_id?, date, payee, amount, account, evidence, shared_id, id_source,
  id_repeated, same_amount, days_apart, payee_likeness}]}` (owner, 2026-12-27: "Show, don't pair (Rec.)"); a line
  with any candidate needs `review`: nothing is decided or left out here (owner, 2026-12-27, "1. A"); Save waits until
  each is decided, one by one: no action leaves lines out by their evidence (owner, 2026-12-28: "Remove the bulk
  buttons (Rec.)"; I8, I10, I10b; BL-1542).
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
    elements,
    legacy_elements,
)
from app.domain.match import line_keys as domain_line_keys
from app.importing.core.buckets import Line
from app.importing.core.session import canonical, listed, match_digest
from app.mirror.listing import MatchRow

__all__ = [
    "Earlier",
    "Target",
    "as_matched",
    "candidates",
    "earlier_line",
    "hand_keys",
    "line_items",
    "line_keys",
    "matchable",
    "restatus",
    "stated_keys",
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


def stated_keys(lines: Sequence[Line], currency: str, before: Sequence[Item]) -> list[tuple[str, ...]]:
    """The elements of the rows an AI app sent (the module's docstring), after the source's earlier lines `before`."""
    rows = [
        *(KeyRow(x.day, x.amount, currency, x.payee) for x in before),
        *(KeyRow(x.date, x.amount, currency, _payee(_text(x.payee), _text(x.narration))) for x in lines),
    ]
    return domain_line_keys(rows)[len(before) :]


def hand_keys(lines: Sequence[Item]) -> list[tuple[str, ...]]:
    """The elements of the lines by hand of one account and currency, in the order added (the module's docstring)."""
    return domain_line_keys(KeyRow(x.day, x.amount, x.currency, x.payee) for x in lines)


def _mark(*facts: Any) -> int:
    """A candidate's `mark`: a digest of what names it, so another one is another (S1517 fix round 1). A line's
    `status.match` keeps their sum with what the matcher finds each by, its shared ids among them, which covers those
    past the five listed (`app.domain.match`). What the matcher says of a candidate is never worked out here a second
    time: an id the line does not share, or a transfer's fact it does not read, changes no mark (S1521 fix round 1).

    **Stated limit** (S1521 R2-1; BL-1569): a ledger candidate's date, payee and narration are in its `content_hash`
    alone, which joins them with `|` unescaped (a frozen format, INV-21). So an entry whose payee and narration move a
    `|` between them ("A|B" and "C", then "A" and "B|C") keeps its mark, though its payee is another one, and one past
    the five listed can turn from `nearby` to `same_details` with the decision left standing.

    **A line by hand** can change, so its date, amount (by value) and payee are in its mark; a file's line is matched as
    it was read, so its id is enough (S1526 fix round 1, FR-1)."""
    return int.from_bytes(hashlib.sha256(canonical(facts).encode()).digest())


def line_items(
    lines: Sequence[Line], keys: Sequence[tuple[str, ...]], currency: str, draft_ids: Sequence[str]
) -> list[Item]:
    return [
        Item(x.date, x.amount, currency, _payee(_text(x.payee), _text(x.narration)), k, _mark(d))
        for x, k, d in zip(lines, keys, draft_ids, strict=True)
    ]


def windows(days: Iterable[date]) -> list[tuple[str, str]]:
    """The dates within `WIDE_WINDOW_DAYS` of any of `days`, as merged ISO intervals in order: the ledger is read only
    around each line's date (S1510 fix round 2, the security red team's SR-M). A window ends at the first and the last
    date there is, beyond which no line lies (S1518 fix round 1, V2)."""
    wide = timedelta(days=WIDE_WINDOW_DAYS)
    out: list[tuple[date, date]] = []
    for d in sorted(set(days)):
        lo = d - min(wide, d - date.min)
        hi = d + min(wide, date.max - d)
        if out and lo - out[-1][1] <= timedelta(days=1):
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
            _mark(row.transaction_id, row.content_hash, row.amount),
        )
        out.append((row, cand))
    return out


def matchable(draft: Mapping[str, Any]) -> tuple[str, str] | None:
    """The account and currency a draft is matched in, or None while its date or one of its own posting's parts is not
    stated, or once it was removed."""
    own: Mapping[str, Any] = draft["anchor"]
    if not listed(draft) or None in (draft["date"], own["account"], own["amount"], own["currency"]):
        return None
    return own["account"], own["currency"]


def as_matched(draft: Mapping[str, Any]) -> tuple[object, ...] | None:
    """All that the matcher reads of a line by hand, its keys aside, which follow from it; None while it reads none. An
    edit that leaves it alone changes no line's candidates."""
    pair = matchable(draft)
    if pair is None:
        return None
    amount = Decimal(draft["anchor"]["amount"])  # exact: the draft's amount text (`plain`)
    return (*pair, draft["date"], amount, _payee(draft["payee"], draft["narration"]))


@dataclass(frozen=True, slots=True)
class Earlier:
    """An earlier line of the import (the module's docstring): its draft's id, its anchor amount as written, its
    status as held without its match (canonical JSON text, so a large import keeps no dicts of it), a digest of its
    match, whether a decision holds on it, the matcher's view of it, and `own`, a digest of its own date and payee when
    it is a line by hand, which can change, else 0 (`status_fields`)."""

    draft_id: str
    amount: str
    status: str
    match: str
    decided: bool
    item: Item
    own: int = 0


def earlier_line(draft: Mapping[str, Any]) -> Earlier:
    """What is kept of an earlier source's draft (the operation chose the sources): one staged before S1510 carries
    no `keys` and is compared by amount only here, though such an import is no longer answered (`import.drafts.list`
    and `.totals` need the keys and the match: BL-1555). An edited payee or narration is read as the statement wrote
    it (`as_read`), so an edit never changes a line's evidence (S1516, E15)."""
    anchor = draft["anchor"]
    text: Mapping[str, Any] = draft.get("as_read") or draft
    keys = tuple(draft.get("keys") or ())
    amount = Decimal(anchor["amount"])  # exact: the draft's amount text (`plain`)
    payee = _payee(text.get("payee") or "", text.get("narration") or "")
    by_hand = draft.get("source_id") is None
    own = _mark(draft["date"], payee) if by_hand else 0
    named = (draft["draft_id"], draft["date"], amount_text(amount), payee) if by_hand else (draft["draft_id"],)
    item = Item(date.fromisoformat(draft["date"]), amount, anchor["currency"], payee, keys, _mark(*named))
    status: Mapping[str, Any] = draft.get("status") or {}
    rest = {k: v for k, v in status.items() if k != "match"}
    match = match_digest(status.get("match"))
    made: Mapping[str, Any] = draft.get("decision") or {}
    return Earlier(draft["draft_id"], anchor["amount"], canonical(rest), match, made.get("match") == match, item, own)


def restatus(line: Earlier, match: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """An earlier line's new `status` for its new candidates, or None when it is unchanged: `review` in `needs` when it
    has a candidate, and kept on a line that was flagged before (RT2-3), its other needs as held. Also for a decided
    line whose candidates were not all read (`total_exact` false): nothing can tell that they are the same. The fold
    opens the decision again with such an edit (`core.session.fold_draft`; S1517, BL-1542 (4))."""
    status: dict[str, Any] = json.loads(line.status, parse_float=Decimal)
    held: list[str] = [str(n) for n in status.get("needs") or ()]
    needs = [n for n in held if n != "review"]
    if match is not None or "review" in held:  # every candidate is the user's to decide (owner, 2026-12-27: "1. A");
        needs.append("review")  # a flag is never cleared by a later file: a line whose candidates changed is re-opened
    unread = match is not None and not match["total_exact"]
    if match_digest(match) == line.match and needs == held and not (line.decided and unread):
        return None
    return {**status, "needs": needs, "match": None if match is None else dict(match)}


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
    own: int = 0,
) -> dict[str, Any] | None:
    """A draft's `status.match` for `listing` (the module's docstring), or None. A candidate `against: session` names
    `lines[target]`, the import's lines in the order given to the matcher. `own` (`Earlier.own`) joins the `mark` when
    not every candidate is listed: what is said of those past the five (the days apart, the same payee) follows from the
    line's own date and payee too, and is kept nowhere else. When all are listed, it stands in the list itself."""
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
        entry["id_source"] = seen.id_source
        entry["id_repeated"] = seen.id_repeated
        entry["same_amount"] = seen.same_amount
        entry["days_apart"] = seen.days_apart
        entry["payee_likeness"] = seen.likeness
        entries.append(entry)
    mark = listing.mark + (own if listing.total > len(listing.candidates) else 0)
    return {
        "strongest": listing.strongest,
        "total": listing.total,
        "total_exact": listing.total_exact,
        "mark": f"{mark:x}",  # every candidate counted, those not listed too; kept, never answered
        "kinds": list(listing.kinds),  # of every candidate counted; `core.session.match_digest` leaves them out
        "candidates": entries,
    }
