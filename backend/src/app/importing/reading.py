"""A statement read into an import's source (A-import B.2 `import.parse_file`, "The Draft", "The buckets", "The
statement check"; slice I4b part 1, OFX; S1500): the facts a source keeps and the drafts it holds, as the session
store stores them (JSON objects) and the operations answer them. Pure: the file is already read, the anchor already
checked (`app.importing.operations`).

**A source's facts** (`source_facts`): its id, the file's own name (never its path: INV-23; the path and the sha256
are kept beside the facts in the session's machine-local folder, for Read again, never answered; none for rows an AI
app sent), its kind (`ofx`, `csv`, `xlsx`, `xls`, or `rows`: `import.stage_rows`, S1518), who read it when an AI did
(`read_by`), its rule's name (none for OFX; S1509), its account and where it came from (`detected` from
the file's OFX account id, `given`, or `rule`, the parsing rule's `default_account`),
its currency, the lines' first and last dates, where the account's lines end in the ledger (`ledger_ends`, D3), its
buckets (INV-14: the counts and, for the rows that are not lines, entries of their numbers and reason, a run of rows
of one kind as one entry `{row, through, ...}`, `SourceRows`; S1509 RT-2), quoting nothing of the file:
`raw_line` reaches the window only, with slice I6's window-only fields) and its statement check
(`app.importing.core.statement`). **A source sent in batches** (S1518) goes on from its facts as held (`before`): the
row numbers, the buckets, the count of lines and the dates are those of every batch.

**A draft** (one per line, in the file's order; "The Draft"): its id, its source, its row, date, payee, narration,
memo and reference as read (untrusted text, INV-09), **the anchor posting** (the statement's account, the line's amount
in the ledger's sign, the currency: read-only), **one other posting** with no account and the opposite amount (the
category, still to give: `status.needs` is `category`), no tags or links, the `*` flag (A-J25), its import key
elements (`keys`, I5) and its candidates when the matcher found any (`status.match`, I5: the line then needs review).
The edits (I6) add the rest of the contract's fields.
"""

from __future__ import annotations

import uuid
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from decimal import Decimal
from types import MappingProxyType
from typing import Any, Final, Literal

from app.domain.money import negated, plain
from app.importing.core.buckets import CUT_SHORT, Line, NotTransaction, NotTransactionWhy, Rejected, RowOutcome
from app.importing.core.statement import Statement

__all__ = [
    "FLAG",
    "RAW_LINE_LIMIT",
    "AnchorFrom",
    "FileKind",
    "SourceKind",
    "SourceRows",
    "buckets_json",
    "cut_short",
    "draft_of",
    "hand_draft",
    "source_facts",
    "source_rows",
    "statement_json",
]

type AnchorFrom = Literal["detected", "given", "rule"]
"""Where the source's account came from: the file's OFX account id, the caller, or the parsing rule (S1509)."""
type FileKind = Literal["ofx", "csv", "xlsx", "xls"]
"""A statement file's type."""
type SourceKind = FileKind | Literal["rows"]
"""A source's kind: its file's type, or `rows` an AI app read and sent (`import.stage_rows`)."""

FLAG: Final = "*"
"""A saved import line's flag unless the user changes it (A-J25)."""


def _text(value: Any) -> str:
    return value.text if hasattr(value, "text") else str(value)


def _money(value: Decimal | None) -> str | None:
    return None if value is None else plain(value)


def _day(value: date | None) -> str | None:
    return None if value is None else value.isoformat()


MAX_ENTRIES: Final = 1000
"""The most entries a bucket lists (owner, 2026-12-26, BL-1528: "Cap now, page later (Rec.)"): the rest are counted,
by reason, and not listed until I4c's row file and paged list replace the cap without loss."""


def statement_json(s: Statement) -> dict[str, Any]:
    """The statement check as a source keeps and answers it (exact decimal text, ISO dates). Its `breaks` and
    `not_checked` list at most `MAX_ENTRIES` each (the owner, 2026-12-26, BL-1528: "Same cap (Rec.)"): each counted
    in full by reason (`counts`; a break that is arithmetic counts as `differs`, one of an unreadable cell by its
    reason) with the rows past the cap in `unlisted`; the check itself runs over every row."""
    breaks = Counter("differs" if b.reason is None else b.reason.why for b in s.breaks)
    not_checked = Counter(n.why for n in s.not_checked)
    return {
        "kind": s.source,
        "opening": _money(s.opening),
        "closing": _money(s.closing),
        "as_of": _day(s.as_of),
        "closing_ledger_sign": _money(s.closing_ledger_sign),
        "opening_ledger_sign": _money(s.opening_ledger_sign),  # kept for `import.drafts.totals`, which answers it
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
            for b in s.breaks[:MAX_ENTRIES]
        ],
        "not_checked": [{"row": n.row, "why": n.why} for n in s.not_checked[:MAX_ENTRIES]],
        "counts": {"breaks": dict(sorted(breaks.items())), "not_checked": dict(sorted(not_checked.items()))},
        "unlisted": {
            "breaks": max(0, len(s.breaks) - MAX_ENTRIES),
            "not_checked": max(0, len(s.not_checked) - MAX_ENTRIES),
        },
        "sign_reversed": s.sign_reversed,
        "closed_day": s.closed_day,
        "lines_on_day": s.lines_on_day,
        "lines_after": s.lines_after,
        "stated_time": None if s.stated_time is None else s.stated_time.isoformat(),
        "zones_differ": s.zones_differ,
    }


RAW_LINE_LIMIT: Final = 1024
"""The most characters of a row, or of a file's first line, shown to the window."""


def cut_short(text: str) -> str:
    return text if len(text) <= RAW_LINE_LIMIT else text[:RAW_LINE_LIMIT] + CUT_SHORT


class Bucket:
    """One bucket's rows (`not_transactions` or `rejected`): at most `MAX_ENTRIES` entries, each a run of consecutive
    rows of one kind; every row counted by its reason (`counts`); `unlisted`, the rows no listed entry covers. `before`
    and `name`: the buckets of the source's earlier batches, and this one's name in them."""

    def __init__(self, before: Mapping[str, Any] | None, name: str) -> None:
        self.entries: list[dict[str, Any]] = [] if before is None else [dict(e) for e in before[name]]
        self.counts: Counter[str] = Counter(None if before is None else before["counts"][name])
        self.unlisted: int = 0 if before is None else before["unlisted"][name]

    def add(self, row: int, kind: dict[str, Any], first: Mapping[str, str] = MappingProxyType({})) -> None:
        """Row `row` of `kind` (its `why` and, for a rejected row, its column and message): the last entry's run when
        it is of that kind and ends on the row before; else a new entry while there is room, with `first`, what is kept
        of an entry's first row alone; else counted only."""
        self.counts[kind["why"]] += 1
        last = self.entries[-1] if self.entries else None
        if (
            last is not None
            and (last["through"] or last["row"]) == row - 1
            and all(last[k] == v for k, v in kind.items())
        ):
            last["through"] = row
        elif len(self.entries) < MAX_ENTRIES:
            self.entries.append({"row": row, "through": None, **kind, **first})
        else:
            self.unlisted += 1


class SourceRows:
    """A source's outcomes taken one at a time, in row order (S1509 security red team RT-2: no list of every outcome):
    the lines (each a draft), the rows the statement check reads (`kept`: the lines and the balance-only rows, in the
    file's order) and the two buckets (`Bucket`). **A run of consecutive rows of one kind is one entry**, `{row,
    through, why}` (`through` its last row, null for a run of one): a run of not-transaction rows of one `why`, or of
    rejected rows of one column, `why` and message; **a bucket lists at most `MAX_ENTRIES`** and counts every row by its
    reason (owner, BL-1528), so INV-14's count stays exact: `rows = lines + the rows each bucket counts`. Raises
    `ValueError` when the rows are not 1, 2, 3, ... in order (a row dropped or counted twice). `before`: the facts of
    the source these rows are appended to, whose row numbers and buckets go on (`lines` and `kept`: the new ones).
    `raw_lines` (S1537, `import.rules.try`): a rejected entry also holds `raw_line`, the text of its first row, cut at
    `RAW_LINE_LIMIT`; never for an import, whose session keeps these entries."""

    def __init__(self, before: Mapping[str, Any] | None = None, *, raw_lines: bool = False) -> None:
        buckets = None if before is None else before["buckets"]
        self.before = before
        self.raw_lines = raw_lines
        self.rows: int = 0 if buckets is None else buckets["rows"]
        self.lines: list[Line] = []
        self.kept: list[RowOutcome] = []
        self.not_transactions = Bucket(buckets, "not_transactions")
        self.rejected = Bucket(buckets, "rejected")

    @property
    def line_count(self) -> int:
        """The source's lines, those of its earlier batches included."""
        return len(self.lines) + (0 if self.before is None else self.before["buckets"]["lines"])

    @property
    def unread(self) -> int:
        """How many of the source's rows could not be read, those of its earlier batches included."""
        return self.rejected.counts.total()

    @property
    def dates(self) -> dict[str, str] | None:
        """The first and last date of the source's lines, as ISO texts (which order as their days do)."""
        days = [x.date.isoformat() for x in self.lines]
        if self.before is not None and self.before["dates"] is not None:
            days.extend(self.before["dates"].values())
        return {"first": min(days), "last": max(days)} if days else None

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
                self.not_transactions.add(outcome.row, {"why": str(outcome.why)})
            case Rejected():
                self.rejected.add(
                    outcome.row,
                    {"column": outcome.column, "why": outcome.why, "message": outcome.message},
                    {"raw_line": cut_short(outcome.raw_line.text)} if self.raw_lines else {},
                )


def source_rows(outcomes: Iterable[RowOutcome]) -> SourceRows:
    """`outcomes` taken into a `SourceRows`."""
    taken = SourceRows()
    for outcome in outcomes:
        taken.add(outcome)
    return taken


def buckets_json(rows: SourceRows) -> dict[str, Any]:
    """The two buckets and the count of lines, as a source keeps and answers them (INV-14)."""
    return {
        "rows": rows.rows,
        "lines": rows.line_count,
        "not_transactions": rows.not_transactions.entries,
        "rejected": rows.rejected.entries,
        "counts": {
            "not_transactions": dict(sorted(rows.not_transactions.counts.items())),
            "rejected": dict(sorted(rows.rejected.counts.items())),
        },
        "unlisted": {"not_transactions": rows.not_transactions.unlisted, "rejected": rows.rejected.unlisted},
    }


def source_facts(
    *,
    source_id: str,
    name: str | None,
    kind: SourceKind,
    rule: str | None,
    anchor: str,
    anchor_from: AnchorFrom,
    currency: str,
    rows: SourceRows,
    ledger_ends: str | None,
    statement: Statement,
    read_by: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """A source's facts (the module's docstring)."""
    return {
        "source_id": source_id,
        "name": name,
        "kind": kind,
        "rule": rule,
        "anchor_account": anchor,
        "anchor_from": anchor_from,
        "currency": currency,
        "read_by": None if read_by is None else dict(read_by),
        "dates": rows.dates,
        "ledger_ends": ledger_ends,
        "buckets": buckets_json(rows),
        "statement": statement_json(statement),
    }


def draft_of(
    line: Line,
    *,
    source_id: str,
    anchor: str,
    currency: str,
    keys: Sequence[str] = (),
    match: Mapping[str, Any] | None = None,
    draft_id: str | None = None,
) -> dict[str, Any]:
    """One line's draft (the module's docstring); a fresh id (`draft_id`, made by the caller when another line's list
    names this one before it is written), never reused in its session (the store's contract). `keys` are the line's
    import key elements and `match` its `status.match` (its candidates, I5; `app.importing.matching`): a line with any
    candidate needs review, whatever its evidence; none is left out or decided (owner, 2026-12-27: "1. A", "Show,
    don't pair (Rec.)")."""
    memo = _text(line.memo)
    status: dict[str, Any] = {
        "needs": ["category"] if match is None else ["category", "review"]  # every candidate is the user's to decide
    }
    status["match"] = None if match is None else dict(match)
    return {
        "draft_id": draft_id or str(uuid.uuid4()),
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
        "keys": list(keys),
        "status": status,
    }


def hand_draft(*, account: str | None, currency: str | None, day: str | None, read_by: Any) -> dict[str, Any]:
    """An empty line by hand, but its id (S1526): what is stated of it, everything else empty. `read_by`: the AI caller
    that adds it, or None."""
    return {
        "source_id": None,
        "row": None,
        "read_by": read_by,
        "date": day,
        "payee": "",
        "narration": "",
        "memo": None,
        "reference": None,
        "anchor": {"account": account, "amount": None, "currency": currency},
        "other": [{"account": None, "amount": None, "currency": None}],
        "tags": [],
        "links": [],
        "flag": FLAG,
        "keys": [],
        "status": {"needs": ["category"], "match": None},
    }
