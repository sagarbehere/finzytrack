"""The characters that show nothing (A-import's email text; S2539: an account's `display-name`). One list for all who
ask. Pure."""

from __future__ import annotations

import re
from typing import Final

__all__ = ["INVISIBLE", "shows_nothing"]

_INVISIBLE_RANGES: Final = (
    "\x00-\x09\x0b-\x1f\x7f-\x9f"
    "\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f"
    "\u200b-\u200f\u202a-\u202e\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufffb"
    "\U00013430-\U0001343f\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff"
)
INVISIBLE: Final = re.compile("[" + _INVISIBLE_RANGES + "]")
"""Every character that shows nothing: the controls but the line end (the tabs among them are spaces by the time an
email's text meets it), every format character (`Cf`), the twelve direction controls among them, and every
default-ignorable code point (Unicode's `Default_Ignorable_Code_Point`: soft hyphen, joiners, zero-width spaces,
fillers, variation selectors, tag characters). Not the thirteen prepended concatenation marks (`Cf`, such as U+0600
ARABIC NUMBER SIGN): they show a sign over the digits after them. Not U+2800 BRAILLE PATTERN BLANK either: a visible
pattern character (`So`), kept. A test holds it to Python's Unicode data and to Unicode's lists."""


def shows_nothing(text: str) -> bool:
    """Whether `text` has only spaces and characters that show nothing."""
    return not INVISIBLE.sub("", text).strip()
