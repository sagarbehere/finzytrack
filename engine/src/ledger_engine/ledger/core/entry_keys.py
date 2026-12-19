"""Canonical entry keys and error keys: what the write-safety contract compares (ADR-0008 steps 2 and 3; S0116).

- **An entry's key** (step 2) is the text of the parsed entry as Python writes the value (its `repr`), with its
  location (`filename`, `lineno`, of the entry and of each posting) left out and its tags and links in sorted order:
  an entry the splice moved down a line keeps its key, and one whose parse changed in any field (an amount, its
  decimals, a flag, a tag, a metadata line, a payee written as `""` or left out) gets another. Example: `10.50 USD`
  and `10.5 USD` are one number but two keys, since the text the user wrote differs. ADR-0008 names the printer's
  text; the printer writes a payee `""` and no payee alike, so the key is the parsed value itself (ADR-0008's
  implementation note of 2026-11-14, S0116 round 1). What Beancount's parser does not tell apart, no key can: a
  metadata value written `Assets:Foo` or `"Assets:Foo"` (or `USD` and `"USD"`) is the same string; the bytes are
  held by step 2b instead (an untargeted entry's bytes, and a targeted span's text against the plan's).
  **Limit (location metadata):** a user's own `lineno:` or `filename:` metadata line replaces the location the parser
  records, and the key leaves it out, so a `lineno:` line can change Beancount's order of same-date entries (a booked
  lot, the price map's same-day price) with no key changed; a `lineno:` that is not a number makes `Snapshot.parsed`
  and `semantic_diff._lineno` raise (prepare fails closed, `locate` raises; engine-jobs §2; S0161, M1b finance F2).
- **An error's key** (step 3) is its type, its entry and its message, each without locations, so a splice that shifts
  lines does not make an old error new. It is read from the `ledger_errors` rows and the entries they name
  (`mirror.core.rows.error_rows`, `ErrorRows`), the form in which the baseline is published (the published mirror
  generation's `ledger_errors` and `ledger_error_entries`): the candidate's errors are keyed from the same rows. The
  entry is its JSON (`values.json_value`) with every `filename` and `lineno` key of its metadata dropped (the
  printer's text cannot be had from a published row; the JSON keeps every field and every number exactly). The
  message has the locations Beancount puts in a message dropped: the `'filename': ...` and `'lineno': N` of an entry
  or posting printed into it (a booking error prints the posting), and the error's own file followed by `:N`.
  Example: "No position matches ... 'lineno': 7 ..." and the same error one line lower ("... 'lineno': 8 ...") have
  one key. The key is the JSON text `[type, entry, message]` (sorted keys, non-ASCII kept); the preview and the plan
  name it by its SHA-256 (`digest`), and so does this module: `error_digests`, `error_keys` and `new_errors` carry
  digests and never build the text (S1022 D3). Beancount attaches the whole entry to each error about it (k errors
  about one k-posting transaction), so each distinct entry is parsed and its located-free JSON made once, the
  SHA-256 state after `[type, entry, ` is kept per (type, entry), and each error copies it and adds its message:
  the cost of an error is its message, never its entry (the S1021 red team's RT-1).
- Two errors with one key are counted (`error_keys` is a multiset): a second copy of an old error is new.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any, Final, cast

from ledger_engine.kernel import place
from ledger_engine.ledger import beancount_port as port
from ledger_engine.mirror.core import rows
from ledger_engine.mirror.core.rows import Row, Value

LOCATION: Final = frozenset({"filename", "lineno"})
_PRINTED_LINENO: Final = re.compile(r"'lineno': \d+")  # an entry's or posting's metadata printed into a message
_PRINTED_FILENAME: Final = re.compile(r"'filename': '(?:[^'\\]|\\.)*'")


def _meta(meta: Mapping[str, Any] | None) -> dict[str, Any] | None:
    return None if meta is None else {k: v for k, v in meta.items() if k not in LOCATION}


def entry_key(entry: port.Directive) -> str:
    """The entry's canonical key: its parsed value without its location, tags and links sorted."""
    fields: dict[str, Any] = {"meta": _meta(entry.meta)}
    if isinstance(entry, port.Transaction):
        fields["postings"] = [p._replace(meta=_meta(p.meta)) for p in entry.postings]
    for name in ("tags", "links"):
        value: object = getattr(entry, name, None)
        if isinstance(value, frozenset | set):
            fields[name] = tuple(sorted(cast("Iterable[str]", value)))
    return repr(cast("Any", entry)._replace(**fields))


def parse_keys(
    entries: Iterable[port.Directive], forms: Mapping[port.WrittenPlace, port.WrittenPosting]
) -> dict[rows.Spot, rows.Parsed | None]:
    """Each kind (`rows.KEYED`) and place (`place.key`) a directive of the parse `entries` stands at -> what the
    mirror keeps of it: the digest of its key, stored as `transaction_key_digest` for the loaded transaction at that
    place (S0234, BL-0388; protocol v3's `entries` carry the same digest) and as the `key_digest` of the loaded
    `balance`, `pad`, `note` or `document` and the `open_key_digest`, `close_key_digest` of an account (S0322); for a
    transaction also its postings as written (`rows.written`, from the parser's record `forms`,
    `port.recording_written`; S0318); for another kind the account and date its line names (`rows.names`), which a
    loaded entry at the place must name too (`rows.parsed_at`). A place two parsed directives of one kind claim (a
    user's own `lineno:` metadata) maps to None: neither can be named by it."""
    out: dict[rows.Spot, rows.Parsed | None] = {}
    for entry in entries:
        kind = type(entry)
        if kind not in rows.KEYED:
            continue
        at = place.key(entry.meta)
        if at is None:
            continue
        spot = (kind, at)
        postings = rows.written(entry, forms) if isinstance(entry, port.Transaction) else ()
        out[spot] = None if spot in out else rows.Parsed(digest(entry_key(entry)), postings, rows.names(entry))
    return out


def key_of_text(text: str, path: str) -> str | None:
    """The key of the one entry `text` holds, parsed as the file `path` (its name decides a `document` entry's path);
    None when it holds no entry, several, or a parser error."""
    entries, errors, _ = port.parse_string(text.encode(), path)
    return entry_key(entries[0]) if len(entries) == 1 and not errors else None


def _without_location(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _without_location(v) for k, v in value.items() if k not in LOCATION}  # pyright: ignore[reportUnknownVariableType]
    if isinstance(value, list):
        return [_without_location(v) for v in value]  # pyright: ignore[reportUnknownVariableType]
    return value


def message_without_locations(message: str, source_file: str | None) -> str:
    out = _PRINTED_LINENO.sub("'lineno': _", message)
    out = _PRINTED_FILENAME.sub("'filename': _", out)
    if source_file:
        # A function as the replacement: the path is text, never `re.sub`'s template syntax (`\1`, `\x`, `\n` in a
        # file's name, every Windows path; BL-0282, S0133).
        placed = source_file + ":_"
        out = re.sub(re.escape(source_file) + r":\d+", lambda _: placed, out)
    return out


_DUMPS: Final[dict[str, Any]] = {"sort_keys": True, "ensure_ascii": False, "default": str}  # `default`: a Decimal


def error_digests(errors: rows.ErrorRows) -> list[str]:
    """Each `ledger_errors` row's key digest, in the rows' order: the SHA-256 of the JSON text `[type, entry,
    message]`, both without locations (module docstring), made from a state per (type, entry) so each entry is read
    once. An `entry_id` the entries do not hold raises `KeyError` (the store refuses such a file first)."""
    parts: dict[Value, str] = {}  # entry id -> its JSON without locations, as the key's middle
    for entry_id, entry_json in errors.entries:
        parts[entry_id] = json.dumps(_without_location(json.loads(str(entry_json), parse_float=Decimal)), **_DUMPS)
    states: dict[tuple[str, Value], Any] = {}  # (type, entry id) -> the SHA-256 state after "[type, entry, "
    out: list[str] = []
    for _, source_file, _, message, error_type, entry_id in errors.errors:
        kind = str(error_type)
        state = states.get((kind, entry_id))
        if state is None:
            entry = "null" if entry_id is None else parts[entry_id]
            state = hashlib.sha256(f"[{json.dumps(kind, **_DUMPS)}, {entry}, ".encode())
            states[kind, entry_id] = state
        text = message_without_locations(str(message), None if source_file is None else str(source_file))
        one = state.copy()
        one.update(f"{json.dumps(text, **_DUMPS)}]".encode())
        out.append(one.hexdigest())
    return out


def error_keys(errors: rows.ErrorRows) -> Counter[str]:
    """The multiset of the rows' key digests."""
    return Counter(error_digests(errors))


def new_errors(errors: rows.ErrorRows, baseline: Counter[str]) -> list[tuple[str, Row]]:
    """The `ledger_errors` rows (with their key digests) whose key the baseline lacks, as a multiset: of a key's rows,
    the first as many as the baseline has are old, the rest new."""
    left = Counter(baseline)
    out: list[tuple[str, Row]] = []
    for key, row in zip(error_digests(errors), errors.errors, strict=True):
        if left[key] > 0:
            left[key] -= 1
        else:
            out.append((key, row))
    return out


def digest(key: str) -> str:
    """A key's SHA-256, as the preview names an error (its text holds ledger data)."""
    return hashlib.sha256(key.encode()).hexdigest()
