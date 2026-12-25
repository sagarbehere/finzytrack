"""A statement read into an import's source (A-import B.2 `import.parse_file`, "The Draft", "The buckets", "The
statement check"; slice I4b part 1, OFX; S1500): the facts a source keeps and the drafts it holds, as the session
store stores them (JSON objects) and the operations answer them. Pure: the file is already read, the anchor already
checked (`app.importing.operations`).

**A source's facts** (`source_facts`): its id, the file's own name (never its path: INV-23; the path and the sha256
are kept beside the facts in the session's machine-local folder, for Read again, never answered), its kind (`ofx`,
`csv`, `xlsx` or `xls`), its rule's name (none for OFX; S1509), its account and where it came from (`detected` from
the file's OFX account id, `given`, or `rule`, the parsing rule's `default_account`),
its currency, the lines' first and last dates, where the account's lines end in the ledger (`ledger_ends`, D3), its
buckets (INV-14: the counts and, for each row that is not a line, its number and reason (a run of blank rows as one
entry, `through` its last row; S1509), quoting nothing of the file:
`raw_line` reaches the window only, with slice I6's window-only fields) and its statement check
(`app.importing.core.statement`).

**A draft** (one per line, in the file's order; "The Draft"): its id, its source, its row, date, payee, narration,
memo and reference as read (untrusted text, INV-09), **the anchor posting** (the statement's account, the line's amount
in the ledger's sign, the currency: read-only), **one other posting** with no account and the opposite amount (the
category, still to give: `status.needs` is `category`), no tags or links, the `*` flag (A-J25). The matcher (I5) and the
edits (I6) add the rest of the contract's fields.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Any, Final, Literal

from app.domain.money import negated, plain
from app.importing.core.buckets import Line, NotTransaction, NotTransactionWhy, RowOutcome, tally
from app.importing.core.statement import Statement

__all__ = ["FLAG", "AnchorFrom", "SourceKind", "draft_of", "source_facts", "statement_json"]

type AnchorFrom = Literal["detected", "given", "rule"]
"""Where the source's account came from: the file's OFX account id, the caller, or the parsing rule (S1509)."""
type SourceKind = Literal["ofx", "csv", "xlsx", "xls"]

FLAG: Final = "*"
"""A saved import line's flag unless the user changes it (A-J25)."""


def _text(value: Any) -> str:
    return value.text if hasattr(value, "text") else str(value)


def _money(value: Decimal | None) -> str | None:
    return None if value is None else plain(value)


def _day(value: date | None) -> str | None:
    return None if value is None else value.isoformat()


def statement_json(s: Statement) -> dict[str, Any]:
    """The statement check as a source keeps and answers it (exact decimal text, ISO dates)."""
    return {
        "kind": s.source,
        "opening": _money(s.opening),
        "closing": _money(s.closing),
        "as_of": _day(s.as_of),
        "closing_ledger_sign": _money(s.closing_ledger_sign),
        "lines_sum": plain(s.lines_sum),
        "checked_rows": s.checked_rows,
        "breaks": [
            {
                "row": b.row,
                "day": _day(b.day),
                "stated": _money(b.stated),
                "expected": _money(b.expected),
                "off_by": _money(b.off_by),
                "why": None if b.reason is None else b.reason.why,
                "message": None if b.reason is None else b.reason.message,
            }
            for b in s.breaks
        ],
        "not_checked": [{"row": n.row, "why": n.why} for n in s.not_checked],
        "sign_reversed": s.sign_reversed,
        "closed_day": s.closed_day,
        "lines_on_day": s.lines_on_day,
        "lines_after": s.lines_after,
        "stated_time": None if s.stated_time is None else s.stated_time.isoformat(),
        "zones_differ": s.zones_differ,
    }


def source_facts(
    *,
    source_id: str,
    name: str,
    kind: SourceKind,
    rule: str | None,
    anchor: str,
    anchor_from: AnchorFrom,
    currency: str,
    outcomes: Sequence[RowOutcome],
    ledger_ends: str | None,
    statement: Statement,
) -> dict[str, Any]:
    """A source's facts (the module's docstring)."""
    buckets = tally(outcomes)
    lines = [o for o in outcomes if isinstance(o, Line)]
    return {
        "source_id": source_id,
        "name": name,
        "kind": kind,
        "rule": rule,
        "anchor_account": anchor,
        "anchor_from": anchor_from,
        "currency": currency,
        "dates": None
        if not lines
        else {"first": min(x.date for x in lines).isoformat(), "last": max(x.date for x in lines).isoformat()},
        "ledger_ends": ledger_ends,
        "buckets": {
            "rows": buckets.rows,
            "lines": buckets.lines,
            "not_transactions": _not_transactions(buckets.not_transactions),
            "rejected": [
                {"row": r.row, "column": r.column, "why": r.why, "message": r.message} for r in buckets.rejected
            ],
        },
        "statement": statement_json(statement),
    }


def _not_transactions(rows: Sequence[NotTransaction]) -> list[dict[str, Any]]:
    """The rows that are not transactions, each `{row, why, through}`: a run of consecutive blank rows is one entry
    from its first row `through` its last (S1509: a sheet's stated range or a file of empty lines makes blank rows for
    nothing, a million from a few bytes, which listed one by one cost the import a hundred bytes each); any other row
    is one entry, `through` null."""
    out: list[dict[str, Any]] = []
    for n in rows:
        last = out[-1] if out else None
        if (
            n.why is NotTransactionWhy.BLANK
            and last is not None
            and last["why"] == NotTransactionWhy.BLANK.value
            and (last["through"] or last["row"]) == n.row - 1
        ):
            last["through"] = n.row
            continue
        out.append({"row": n.row, "why": str(n.why), "through": None})
    return out


def draft_of(line: Line, *, source_id: str, anchor: str, currency: str) -> dict[str, Any]:
    """One line's draft (the module's docstring); a fresh id, never reused in its session (the store's contract)."""
    memo = _text(line.memo)
    return {
        "draft_id": str(uuid.uuid4()),
        "source_id": source_id,
        "row": line.row,
        "date": line.date.isoformat(),
        "payee": _text(line.payee),
        "narration": _text(line.narration),
        "memo": memo or None,
        "reference": None if line.reference is None else _text(line.reference),
        "anchor": {"account": anchor, "amount": plain(line.amount), "currency": currency},
        # negated: exact at any length (unary minus and `0 - amount` round to 28 digits, the broad review's E-6), and a
        # zero line's other side is 0.00, never a negative zero (INV-06)
        "other": [{"account": None, "amount": plain(negated(line.amount)), "currency": currency}],
        "tags": [],
        "links": [],
        "flag": FLAG,
        "status": {"needs": ["category"]},
    }
