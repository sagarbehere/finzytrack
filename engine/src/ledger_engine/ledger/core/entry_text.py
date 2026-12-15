"""An entry's own text read token by token, and spliced (ADR-0009 and its amendment of 2026-11-28: an edit of an entry
is a whole-entry `Replace` whose text the producer splices from the entry's own bytes, never re-printed; S0326's
implementation note: each producer that splices states its own rule and pins it). Pure over text: Beancount's lexer
only, nothing read or written.

What a splicing producer shares (S0330, `txn_batch`; the same reading as `account.edit`'s on lane/accounts, S0326,
which moves onto this module when it merges, BL-0620):
- `tokens`: Beancount's lexer's tokens of the entry's text, each placed in the text; only whitespace and a comment
  may lie between two tokens of a line, else the shape is refused (`NotEditable`), never spliced at a guess;
- `lines`: those tokens line by line (each up to its `EOL`), with where the line starts and ends;
- `span_text`: the span's text with `\\n` line ends (the `Replace` primitive writes the file's own), a final line end
  added where the file has none (`apply_edits` removes it again), and mixed line ends refused;
- `spliced`: the text with each `Piece`'s characters replaced; pieces never overlap (two at one point keep the order
  they were made in);
- `same`: one value to Beancount, its type and scale included (`True` is not `Decimal(1)`; `4.5` is not `4.50`).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from ledger_engine.ledger import beancount_port as port
from ledger_engine.ledger.core import source_edit as se

_GAP: Final = re.compile(r"[ \t]*(?:;[^\n]*)?")  # what Beancount's lexer skips between two tokens on a line

UNPLACED: Final = "a token not placed in the text"
TRAILING: Final = "text after the last token"
LINE_ENDS: Final = "mixed line endings"
UNREAD: Final = "a file the target was found in no longer reads"
OVERLAP: Final = "overlapping changes"


class NotEditable(Exception):
    """The entry's text has a shape the producer does not splice (refused `target_not_editable`); its one argument
    names the shape."""


@dataclass(frozen=True, slots=True)
class Tok:
    kind: str
    start: int
    end: int
    value: object


@dataclass(frozen=True, slots=True)
class Line:
    """One line of the entry: its tokens without `INDENT` and `EOL` (`body`), where it starts (its indent's start),
    where its last token ends, and where it ends (after its line end); `indent` is its `INDENT` token's text, or ""."""

    body: tuple[Tok, ...]
    start: int
    last: int
    end: int
    indent: str


def tokens(text: str) -> list[Tok]:
    """Beancount's lexer's tokens of `text` (whole `\\n` lines), each placed in the text: only whitespace and comments
    lie between two tokens, else `NotEditable`."""
    out: list[Tok] = []
    pos = 0
    for t in port.lex(text.encode()):
        token = t.text.decode()
        if t.kind != "INDENT":
            gap = _GAP.match(text, pos)
            pos = gap.end() if gap else pos
        if not token or not text.startswith(token, pos):
            raise NotEditable(UNPLACED)
        out.append(Tok(t.kind, pos, pos + len(token), t.value))
        pos += len(token)
    rest = _GAP.match(text, pos)
    if rest is None or rest.end() != len(text):
        raise NotEditable(TRAILING)
    return out


def lines(text: str) -> list[Line]:
    """`tokens(text)` line by line; text after the last line end refuses (`NotEditable`)."""
    out: list[Line] = []
    current: list[Tok] = []
    for t in tokens(text):
        current.append(t)
        if t.kind != "EOL":
            continue
        indent = current[0] if current[0].kind == "INDENT" else None
        body = tuple(x for x in current if x.kind not in ("INDENT", "EOL"))
        start = current[0].start
        last = body[-1].end if body else (indent.end if indent else start)
        out.append(Line(body, start, last, t.end, text[indent.start : indent.end] if indent else ""))
        current = []
    if current:
        raise NotEditable(TRAILING)
    return out


@dataclass(frozen=True, slots=True)
class SpanText:
    path: str
    old: str  # the span's text, `\n` line ends, ending in one
    newline: str  # the file's line end


def span_text(snapshot: se.Snapshot, span: se.Span) -> SpanText:
    """The span's text with `\\n` line ends; a final line end added when the file has none, as `apply_edits` removes
    it again. Mixed line ends: `NotEditable`."""
    whole = snapshot.text(span.target.path)
    if isinstance(whole, se.Refusal):  # never: `locate` read it
        raise NotEditable(UNREAD)
    raw = whole.text[span.start : span.end]
    norm = raw.replace("\r\n", "\n") if whole.newline == "\r\n" else raw
    if "\r" in norm or norm.replace("\n", whole.newline) != raw:
        raise NotEditable(LINE_ENDS)
    return SpanText(span.target.path, norm if norm.endswith("\n") else norm + "\n", whole.newline)


@dataclass(frozen=True, slots=True)
class Piece:
    start: int
    end: int
    new: str


def spliced(text: str, pieces: Sequence[Piece]) -> str:
    """`text` with each piece's characters replaced by its text; pieces at one point keep their order in `pieces`."""
    out: list[str] = []
    pos = 0
    for p in sorted(pieces, key=lambda p: (p.start, p.end)):  # a stable sort: ties keep their order
        if p.start < pos:
            raise NotEditable(OVERLAP)  # never: each piece owns its own tokens or lines
        out.append(text[pos : p.start])
        out.append(p.new)
        pos = p.end
    out.append(text[pos:])
    return "".join(out)


def same(a: object, b: object) -> bool:
    """One value to Beancount, its type included (`True` is not `Decimal(1)`; `4.5` is not `4.50`, also inside an
    amount: Python's `repr` of a `Decimal` keeps its scale)."""
    if type(a) is not type(b):
        return False
    if isinstance(a, Decimal) and isinstance(b, Decimal):
        return a.as_tuple() == b.as_tuple()
    return repr(a) == repr(b)
