"""The rules a producer's request text follows before it becomes ledger text (S0235, S0236; moved here from `txn_add`
in S1021, broad review R-19, so the one transaction builder `txn_build`, the posting edits `postings`, the typed
metadata values `meta_values` and the field edits `txn_batch` share them without importing a producer). Pure: no
Beancount, nothing read or written.

- **The invisible-character rule** (`safe_text`; S0235 round 1, the orchestrator's ruling on V-F5): a text (a payee, a
  narration, a metadata text, a cost's label) holds no control character, line or paragraph separator (a line end
  inside a string would end Fava's span inside the entry, `source_edit` rule 1), surrogate, private-use or unassigned
  code point, and no format character except the zero-width joiner and non-joiner (U+200D, U+200C), which emoji
  sequences and Persian and Indic scripts need: bidi embeddings, overrides, isolates and marks, the byte-order mark,
  tag characters and the soft hyphen are refused, since they change what a reader sees without changing what
  Beancount reads. No length is counted (the owner's Q3, 2026-12-10, "Remove all four"; only Beancount's own rules
  refuse).
- **Names admit no invisible or look-alike code point** (`name_safe`; S0236, BL-0400, the orchestrator's correction of
  2026-12-04 on S0235's DS-F6): an account or commodity is refused when it holds a character of the rule above, either
  joiner, any of Unicode's default-ignorable code points (`IGNORABLE`) or the Braille blank U+2800, or when it is not
  in NFC (an NFD `Expenses:Café` looks the same as the NFC one a ledger opens, and is another account to Beancount).
  A name is never normalized. Combining marks with a glyph (the vowel signs of Devanagari, say) are allowed.
- **An amount is a plain number** (`plain_number`, `amount_refusal`): an optional `-`, digits, then `.` and digits or
  nothing; no `+`, grouping, exponent, bracket or second sign; at most `MAX_DIGITS` (64) digits, the exact context's
  precision (`values.EXACT`, S0236 V2-F1: a longer one is a refused request, never a `fault` in the sums); never a
  negative zero (S0236 V2-F2: Beancount books `-0.00` as zero without the sign, so the written amount could never be
  the booked one). It is written exactly as given and never re-formatted (INV-06).
- **A Beancount string** (`quoted`): a backslash and a double quote escaped, which Beancount's lexer reads back.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Final

from ledger_engine.ledger.core import source_edit as se

DATE: Final = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
"""An ISO date as a request writes it (the one home of this shape for the producers, S1011 F7)."""
TAG: Final = re.compile(r"[A-Za-z0-9\-_/.]+")
"""Beancount's tag and link names (the one home for the producers, S1011 F7)."""
TXN_FLAGS: Final = frozenset("*!&#?%ABCDEFGHIJKLMNOPQRSTUVWXYZ")
"""What Beancount's lexer reads as a transaction's flag (`txn` in its grammar: `ASTERISK`, `FLAG` `[!&#?%]`, `HASH`,
`CAPITAL`); `txn.add` itself takes only `*` and `!`."""
_UNSAFE: Final = frozenset({"Cc", "Cf", "Zl", "Zp", "Cs", "Co", "Cn"})  # controls, format, separators, unassigned
JOINERS: Final = frozenset({"‌", "‍"})  # the zero-width non-joiner and joiner: allowed in texts only
MAX_DIGITS: Final = 64  # an amount's digits: the exact context's precision (`values.EXACT`)
IGNORABLE: Final = (
    (0x00AD, 0x00AD),
    (0x034F, 0x034F),
    (0x061C, 0x061C),
    (0x115F, 0x1160),
    (0x17B4, 0x17B5),
    (0x180B, 0x180F),
    (0x200B, 0x200F),
    (0x202A, 0x202E),
    (0x2060, 0x206F),
    (0x3164, 0x3164),
    (0xFE00, 0xFE0F),
    (0xFEFF, 0xFEFF),
    (0xFFA0, 0xFFA0),
    (0xFFF0, 0xFFF8),
    (0x1BCA0, 0x1BCA3),
    (0x1D173, 0x1D17A),
    (0xE0000, 0xE0FFF),
)
"""Unicode's Default_Ignorable_Code_Point ranges (DerivedCoreProperties.txt, unchanged from Unicode 15.1 to 16.0;
`unicodedata` has no such property): characters a font shows as nothing."""
LOOK_BLANK: Final = frozenset({"⠀"})  # the Braille blank: a symbol with no ink, not default-ignorable
NAME_RULE: Final = "{what}, in NFC, without invisible characters (zero-width joiners and blank fillers included)"
PLAIN: Final = "an amount must be a plain number: an optional minus sign, digits, and an optional decimal part"


def _bad(detail: str) -> se.Refusal:
    return se.Refusal(se.Reason.BAD_REQUEST, None, detail)


def safe_text(text: str) -> bool:
    """The invisible-character rule (the module's docstring): no character of an unsafe category, the two joiners
    excepted."""
    return not any(unicodedata.category(c) in _UNSAFE and c not in JOINERS for c in text)


def _invisible(c: str) -> bool:
    code = ord(c)
    return c in LOOK_BLANK or any(lo <= code <= hi for lo, hi in IGNORABLE)


def name_safe(text: str) -> bool:
    """The names' rule (the module's docstring): no character of an unsafe category (the joiners included), no
    default-ignorable code point or blank symbol, and the text in NFC."""
    if any(unicodedata.category(c) in _UNSAFE or _invisible(c) for c in text):
        return False
    return unicodedata.is_normalized("NFC", text)


def _digits(text: str) -> bool:
    return text != "" and text.isascii() and text.isdigit()


def plain_number(text: str) -> bool:
    """An optional `-`, digits, then `.` and digits or nothing (the module's docstring). The wire's other two checks
    of this notation: the sidecar's `app.ops.fields.Money` and its protocol decoder's `_plain_number`."""
    whole, point, fraction = text.removeprefix("-").partition(".")
    return _digits(whole) and (not point or _digits(fraction))


def amount_refusal(amount: str) -> se.Refusal | None:
    """An amount's refusal (the module's docstring), or None when it is a plain number to write as given."""
    if not plain_number(amount):
        return _bad(PLAIN)
    if sum(c.isdigit() for c in amount) > MAX_DIGITS:
        return _bad(f"an amount has at most {MAX_DIGITS} digits")
    if amount.startswith("-") and not amount.strip("-0."):
        return _bad("an amount of zero has no sign: write 0, not -0")
    return None


def quoted(text: str) -> str:
    """A Beancount string: a backslash and a double quote escaped (the lexer reads `\\\\` and `\\"` back)."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'
