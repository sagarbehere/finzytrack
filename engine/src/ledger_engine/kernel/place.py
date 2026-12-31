"""Where an entry stands, as its metadata says: the one home of every reader of the `filename` and `lineno` metadata
(S1019, BL-1034; broad review R-47, A-11). Pure, Beancount-free.

Beancount sets `filename` (text) and `lineno` (an `int`) on every entry and posting it parses; a user's own
`lineno:` or `filename:` metadata line replaces them (a number is a `Decimal`, `TRUE` a `bool`), and a plugin may set
anything. The readers need different answers from that, so each rule has a name here, and nothing else in the
engine reads `lineno` (`tests/architecture/test_kernel_homes.py`; its reviewed sites keep a rule of their own; a
reader of `filename` alone is not checked: a document's own `filename` field is another thing of that name):

- `Place.of`: Beancount's own place, a text file and an `int` line (never a bool, never a user's number), or None.
  The resolver and the `postings` rows' decoder use it (a place no written entry can be told by is none).
- `lineno`: Beancount's own line alone, whatever the file.
- `key`: the raw pair as an identity (the mirror's parse keys, the preview's loaded entry at a place, the padding's
  pad and check, `kernel.padding`): two entries with the same pair, whatever its values, stand at one place.
- `location`: v0.2.2's pair, which the contract uses to find a failing balance assertion's copies
  (`contract._assertions`): the file as text, the line cut to an `int` (0 when none). Stated limit: a user's
  `lineno: 7.5` reads as line 7.
- `line`: a parsed file's entry's line, a user's number included (`int`, cut): the splicer's and the contract's
  index of a parse by line (`entry_keys`' stated limit: a `lineno:` line claims another line). Raises `KeyError`
  when there is none, and `TypeError` or `ValueError` for a value that is not a number.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, NamedTuple

type Meta = Mapping[Any, Any]


class Place(NamedTuple):
    """Beancount's own place of an entry or posting: its file and line."""

    path: str
    line: int

    @classmethod
    def of(cls, meta: Meta | None) -> Place | None:
        """The place Beancount gave, or None when the metadata holds no text `filename` or no `int` `lineno` (a
        user's `lineno:` or `filename:` line, a plugin's value, none at all)."""
        line = lineno(meta)
        filename: object = None if meta is None else meta.get("filename")
        return cls(filename, line) if isinstance(filename, str) and line is not None else None


def lineno(meta: Meta | None) -> int | None:
    """Beancount's own line (an `int`, never a bool or a user's number), or None."""
    value: object = None if meta is None else meta.get("lineno")
    return value if type(value) is int else None


type Key = tuple[object, object]
"""Where an entry stands as an identity: its `filename` and `lineno` values as Beancount (or a user's own metadata
line) set them."""


def key(meta: Meta | None) -> Key | None:
    """The entry's place as an identity, or None when its metadata lacks one or holds a value that cannot name it
    (unhashable: only a plugin can put one there)."""
    if not meta or "filename" not in meta or "lineno" not in meta:
        return None
    at: Key = (meta["filename"], meta["lineno"])
    try:
        hash(at)
    except TypeError:
        return None
    return at


def location(meta: Meta | None) -> tuple[str, int] | None:
    """v0.2.2's pair (the module's docstring): the file as text and the line as an `int` (0 when none), or None
    without a file."""
    if not meta or meta.get("filename") is None:
        return None
    return str(meta["filename"]), int(meta.get("lineno") or 0)


def line(meta: Meta) -> int:
    """A parsed entry's line, a user's `lineno:` number included (cut to an `int`)."""
    return int(meta["lineno"])
