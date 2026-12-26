"""A statement read into an import's source (A-import B.2 `import.parse_file`, "The Draft", "The buckets", "The
statement check"; slice I4b part 1, OFX; S1500): the facts a source keeps and the drafts it holds, as the session
store stores them (JSON objects) and the operations answer them. Pure: the file is already read, the anchor already
checked (`app.importing.operations`).

**A source's facts** (`source_facts`): its id, the file's own name (never its path: INV-23; the path and the sha256
are kept beside the facts in the session's machine-local folder, for Read again, never answered), its kind (`ofx`,
`csv`, `xlsx` or `xls`), its rule's name (none for OFX; S1509), its account and where it came from (`detected` from
the file's OFX account id, `given`, or `rule`, the parsing rule's `default_account`),
its currency, the lines' first and last dates, where the account's lines end in the ledger (`ledger_ends`, D3), its
buckets (INV-14: the counts and, for the rows that are not lines, entries of their numbers and reason, a run of rows
of one kind as one entry `{row, through, ...}`, `SourceRows`; S1509 RT-2), quoting nothing of the file:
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
from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from typing import Any, Final, Literal

from app.domain.money import negated, plain
from app.importing.core.buckets import Line, NotTransaction, NotTransactionWhy, Rejected, RowOutcome
from app.importing.core.statement import Statement

__all__ = [
    "FLAG",
    "AnchorFrom",
    "SourceKind",
    "SourceRows",
    "draft_of",
    "source_facts",
    "source_rows",
    "statement_json",
]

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


class SourceRows:
    """A source's outcomes taken one at a time, in row order (S1509 security red team RT-2: no list of every outcome):
    the lines (each a draft), the rows the statement check reads (`kept`: the lines and the balance-only rows, in the
    file's order) and the bucket entries. **A run of consecutive rows of one kind is one entry**, `{row, through, why}`
    (`through` its last row, null for a run of one): a run of not-transaction rows of one `why`, or of rejected rows of
    one column, `why` and message. So a file of one repeated shape (a sheet's stated range of blank rows, a file of
    `x` lines) costs a few entries, however many rows; `rows` counts every row (INV-14: `rows = lines + every row each
    entry covers`). Raises `ValueError` when the rows are not 1, 2, 3, ... in order (a row dropped or counted twice)."""

    def __init__(self) -> None:
        self.rows = 0
        self.lines: list[Line] = []
        self.kept: list[RowOutcome] = []
        self.not_transactions: list[dict[str, Any]] = []
        self.rejected: list[dict[str, Any]] = []

    def add(self, outcome: RowOutcome) -> None:
        self.rows += 1
        if outcome.row != self.rows:
            msg = f"row {outcome.row} where row {self.rows} was expected: a row was dropped or counted twice"
            raise ValueError(msg)
        match outcome:
            case Line():
                self.lines.append(outcome)
                self.kept.append(outcome)
            case NotTransaction():
                if outcome.why is NotTransactionWhy.NO_AMOUNT and outcome.balance is not None:
                    self.kept.append(outcome)  # an opening or closing balance line: the statement check reads it
                _entry(self.not_transactions, outcome.row, {"why": str(outcome.why)})
            case Rejected():
                _entry(
                    self.rejected,
                    outcome.row,
                    {"column": outcome.column, "why": outcome.why, "message": outcome.message},
                )


def _entry(entries: list[dict[str, Any]], row: int, kind: dict[str, Any]) -> None:
    """Row `row` of `kind` into `entries`: the last entry's run when it is of that kind and ends on the row before."""
    last = entries[-1] if entries else None
    if last is not None and (last["through"] or last["row"]) == row - 1 and all(last[k] == v for k, v in kind.items()):
        last["through"] = row
        return
    entries.append({"row": row, "through": None, **kind})


def source_rows(outcomes: Iterable[RowOutcome]) -> SourceRows:
    """`outcomes` taken into a `SourceRows`."""
    taken = SourceRows()
    for outcome in outcomes:
        taken.add(outcome)
    return taken


def source_facts(
    *,
    source_id: str,
    name: str,
    kind: SourceKind,
    rule: str | None,
    anchor: str,
    anchor_from: AnchorFrom,
    currency: str,
    rows: SourceRows,
    ledger_ends: str | None,
    statement: Statement,
) -> dict[str, Any]:
    """A source's facts (the module's docstring)."""
    lines = rows.lines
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
            "rows": rows.rows,
            "lines": len(lines),
            "not_transactions": rows.not_transactions,
            "rejected": rows.rejected,
        },
        "statement": statement_json(statement),
    }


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
