"""Pages of a list and their opaque cursor (`design/specs/shared-layer.md` §5 "Paging"; S0228).

A list operation answers `Page[T] = {items, next_cursor, total | null}` in a keyset order (its sort keys, then a stable
row id). The next page is asked for with `next_cursor`, which is **opaque** to every client: it carries the operation's
name, a digest of the filters and sort the page was read with, the mirror generation it was read from, and the last
row's keys and id (`Cursor`). Reading a cursor back (`decode_cursor`) refuses:

- a cursor of another operation or other filters, and any text that is not one of ours (cut, changed, too long, not
  the shape below): `CURSOR_MISMATCH` (not retryable: start again with the same filters);
- a cursor from another generation (the ledger changed since the page was read): `CURSOR_STALE` (retryable: start
  again from the first page).

The text is base64url without padding, of a compact JSON array `[1, op, filters, generation, keys, last_id]`. Its
reading refuses every character outside `A-Z a-z 0-9 - _` (S0228 verifier V2); it accepts non-canonical trailing
padding bits (a last character the encoder never writes), which decode to the same cursor (S0228 round 2, F3). It is not
signed: a client that builds one by hand can only ask for a page after keys of its choosing, which every list binds as
SQL parameters (§5: bound parameters only), so a forged cursor reads nothing a first page with other keys would not.
Stated limit: a cursor decoded against a generation number that the floor reset between sessions (publish.md §3) is
compared by number only, so one from the previous session with the same number reads as current.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, cast

from pydantic import BaseModel, Field

from app.platform.errors import ErrorCode, error

__all__ = [
    "DEFAULT_LIMIT",
    "MAX_CURSOR_CHARS",
    "MAX_LIMIT",
    "Cursor",
    "Page",
    "PageInput",
    "decode_cursor",
    "encode_cursor",
    "filters_digest",
]

FORMAT: Final = 1
ALPHABET: Final = re.compile(r"[A-Za-z0-9_-]+")
"""base64url without padding: any other character (`+`, `/`, `=`, a space, junk) is not one of ours (S0228 V2)."""
MAX_CURSOR_CHARS: Final = 4096
MAX_LIMIT: Final = 1000
DEFAULT_LIMIT: Final = 100

type Key = int | str | None


class Page[T](BaseModel, frozen=True):
    """One page of a list: its rows, the cursor of the next page (None: this is the last) and, when the operation
    counts them, how many rows the whole filter selects (None: not counted)."""

    items: list[T]
    next_cursor: str | None
    total: int | None


class PageInput(BaseModel, frozen=True):
    """The paging fields of a list operation's input (§5): the cursor of the page to read (None: the first) and the
    page size."""

    cursor: str | None = Field(default=None, max_length=MAX_CURSOR_CHARS)
    limit: int = Field(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT)


@dataclass(frozen=True, slots=True)
class Cursor:
    """Where the next page starts: after the row whose sort keys are `keys` and whose stable id is `last_id`."""

    op: str
    filters: str
    generation: int
    keys: tuple[Key, ...]
    last_id: int | str


def filters_digest(filters: Mapping[str, object]) -> str:
    """The digest of the filters and sort a page was read with (without the cursor and the page size): the same
    filters give the same digest, whatever their order."""
    text = json.dumps(dict(filters), sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()[:32]


def encode_cursor(cursor: Cursor) -> str:
    array = [FORMAT, cursor.op, cursor.filters, cursor.generation, list(cursor.keys), cursor.last_id]
    text = json.dumps(array, separators=(",", ":"), ensure_ascii=True)
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def decode_cursor(text: str, *, op: str, filters: str, generation: int) -> Cursor:
    """The cursor `text` names, when it is one of `op`'s for these `filters` and this `generation`; raises
    `CURSOR_MISMATCH` or `CURSOR_STALE` (the module's docstring)."""
    cursor = _parse(text)
    if cursor is None or cursor.op != op or cursor.filters != filters:
        raise error(ErrorCode.CURSOR_MISMATCH)
    if cursor.generation != generation:
        raise error(ErrorCode.CURSOR_STALE)
    return cursor


def _parse(text: str) -> Cursor | None:
    if not 0 < len(text) <= MAX_CURSOR_CHARS or not ALPHABET.fullmatch(text):
        return None
    try:
        raw = base64.b64decode(text.replace("-", "+").replace("_", "/") + "=" * (-len(text) % 4), validate=True)
        value: object = json.loads(raw.decode("ascii"), parse_float=_no_float, parse_constant=_no_float)
    except (binascii.Error, ValueError):  # not base64, not ASCII, not JSON, a float (UnicodeDecodeError is one)
        return None
    if not isinstance(value, list):
        return None
    items = cast("list[object]", value)
    if len(items) != 6:
        return None
    fmt, name, digest, generation, keys, last_id = items
    if not (
        fmt == FORMAT
        and isinstance(name, str)
        and isinstance(digest, str)
        and _int(generation)
        and isinstance(keys, list)
        and all(k is None or isinstance(k, str) or _int(k) for k in cast("list[object]", keys))
        and (isinstance(last_id, str) or _int(last_id))
    ):
        return None
    return Cursor(name, digest, cast("int", generation), tuple(cast("list[Key]", keys)), cast("int | str", last_id))


def _int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _no_float(text: str) -> object:
    raise ValueError(text)  # a cursor holds no float: money is text (INV-06), keys are ints or text
