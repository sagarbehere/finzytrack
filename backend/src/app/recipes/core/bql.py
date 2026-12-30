"""The BQL statement allowlist (B-core B.5: "BQL: SELECT, BALANCES, JOURNAL and PRINT only"; ADR-0016; B.3 stage 6's
`BQL_REFUSED`; S2504, BC5b).

The rule is beanquery's own grammar (version 0.2.0, the engine's pin; the main sidecar never imports it, ADR-0054): a
BQL text is exactly one statement, then an optional `;`, then the end of the text, and each statement starts with its
keyword (SELECT, BALANCES, JOURNAL, PRINT, CREATE TABLE or INSERT), matched in any case and not followed by a letter or
a digit. Before it, beanquery passes over whitespace (`\\s`), `/* … */` comments and `;` comments (a `;` and the rest of
the text, when it holds no newline). So the text is allowed when, past whitespace and `/* … */` comments, it starts with
one of the four keywords: no other statement can follow (beanquery reads one statement to the end), and none can hide in
front of it. A text that starts with `;` is refused (beanquery reads nothing after it, or refuses it).

What this does not copy, and why it is safe: a text beanquery refuses (a syntax error) may pass here, and the run
reports it; where the two could differ (a character `\\s` counts as space that beanquery's parser would not, a keyword
written with letters outside ASCII), this rule refuses or beanquery fails, never another statement through. The comment
pattern is the classic, unambiguous one (beanquery's own backtracks on each line of an unterminated comment).
"""

from __future__ import annotations

import re
from typing import Final

__all__ = ["KINDS", "allowed"]

KINDS: Final = ("SELECT", "BALANCES", "JOURNAL", "PRINT")
_SPACE: Final = re.compile(r"\s*")
_COMMENT: Final = re.compile(r"/\*[^*]*\*+(?:[^*/][^*]*\*+)*/")


def allowed(bql: str) -> bool:
    """Whether `bql` is one statement of an allowed kind (the module's docstring)."""
    at = 0
    while True:
        space = _SPACE.match(bql, at)  # `\s*` always matches
        at = space.end() if space is not None else at
        comment = _COMMENT.match(bql, at)
        if comment is None:
            break
        at = comment.end()
    for kind in KINDS:
        end = at + len(kind)
        word = bql[at:end]
        if word.isascii() and word.upper() == kind and not (end < len(bql) and bql[end].isalnum()):
            return True
    return False
